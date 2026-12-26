"""The shell steps of two workflows, run here with stand-ins for GitHub and the scripts."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
BASH = shutil.which("bash")


def _bash_finds_git() -> bool:
    # On Windows `bash` may be WSL's, which sees neither this PATH nor these folders.
    if BASH is None or shutil.which("git") is None:
        return False
    probe = [BASH, "-c", 'git --version && [ -d "$PROBE" ]']
    env = {**os.environ, "PROBE": ROOT.as_posix()}
    return subprocess.run(probe, env=env, capture_output=True, check=False).returncode == 0


pytestmark = pytest.mark.skipif(not _bash_finds_git(), reason="needs bash with git")


def _step(workflow: str, job: str, name: str) -> str:
    text = (ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
    steps = yaml.safe_load(text)["jobs"][job]["steps"]
    return next(step["run"] for step in steps if step.get("name") == name)


def _run(script: str, folder: Path, *options: str, **env: str) -> subprocess.CompletedProcess[str]:
    assert BASH is not None
    path = folder / "step.sh"
    path.write_text(script, encoding="utf-8", newline="\n")
    return subprocess.run(
        [BASH, *options, path.as_posix()],
        cwd=folder,
        env={**os.environ, **env},
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )


def _git(folder: Path, *args: str) -> str:
    who = ["-c", "user.name=t", "-c", "user.email=t@example.test", "-c", "commit.gpgsign=false"]
    ran = subprocess.run(
        ["git", *who, *args], cwd=folder, capture_output=True, text=True, check=True
    )
    return ran.stdout.strip()


@pytest.fixture
def commits(tmp_path: Path) -> list[str]:
    """Three commits of main, oldest first, with the last one checked out."""
    _git(tmp_path, "init", "-q")
    for n in range(3):
        _git(tmp_path, "commit", "-q", "--allow-empty", "-m", f"commit {n}")
    return _git(tmp_path, "rev-list", "--reverse", "HEAD").split()


@pytest.mark.parametrize("last_good", [True, False], ids=["last good capture", "committed files"])
@pytest.mark.parametrize("usable", [True, False], ids=["usable", "breaks the build"])
def test_a_failed_pulse_capture_keeps_the_fresh_inflation_file(tmp_path, last_good, usable):
    cases = tmp_path / "site" / "_data" / "cases"
    names = ["pulse", "pulse_provincial", "pulse_territorial", "inflation"]
    for folder, text in [(cases, "committed"), (tmp_path / ".pulse-last-good", "last good")]:
        if folder == cases or last_good:
            folder.mkdir(parents=True)
            for name in names:
                (folder / f"{name}.json").write_text(text, encoding="utf-8")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "site")
    _git(tmp_path, "commit", "-q", "-m", "cases")

    # Pulse fails after it wrote one file; the build publishes the files it finds.
    stand_in = f"""uv() {{
  case "$*" in
    *"capture_cases.py inflation") printf fresh > site/_data/cases/inflation.json ;;
    *capture_cases.py*) printf broken > site/_data/cases/pulse.json; return 1 ;;
    *) {"true" if usable else "! grep -q fresh site/_data/cases/inflation.json"} || return 1
       mkdir -p build/site && cp site/_data/cases/*.json build/site/ ;;
  esac
}}
"""
    script = _step(
        "pages.yml", "build", "Build the site (with fresh Pulse data when the sources answer)"
    )
    output = tmp_path / "output"
    ran = _run(stand_in + script, tmp_path, "-e", GITHUB_OUTPUT=output.as_posix())
    assert ran.returncode == 0, ran.stderr
    built = {name: (tmp_path / "build/site" / f"{name}.json").read_text() for name in names}
    pulse = "last good" if last_good and usable else "committed"
    inflation = "fresh" if usable else "committed"
    assert built == dict.fromkeys(names[:3], pulse) | {"inflation": inflation}
    assert output.read_text(encoding="utf-8") == "pulse=stale\n"


# GitHub lists runs newest first, so a re-run for an older commit can come first.
@pytest.mark.parametrize(
    ("passed", "built"),
    [([2, 1, 0], 2), ([0, 2, 1], 2), ([1, 0], 1), ([0], 0)],
    ids=["tip passed", "older commit finished last", "tip failed", "only the first"],
)
def test_the_site_is_built_from_the_newest_commit_that_passed_ci(tmp_path, commits, passed, built):
    listed = " ".join(commits[n] for n in passed)
    script = _step("pages.yml", "build", "Use the newest commit that passed CI")
    script = f"gh() {{ printf '%s\\n' {listed}; }}\n{script}"
    ran = _run(script, tmp_path, "-e", RUNNER_TEMP=tmp_path.as_posix(), GH_REPO="o/r")
    assert ran.returncode == 0, ran.stderr
    assert _git(tmp_path, "rev-parse", "HEAD") == commits[built]


@pytest.mark.parametrize("gh", ["return 1", "printf '%s\\n' " + "0" * 40, "true"])
def test_the_site_stays_as_it_is_when_no_commit_can_be_chosen(tmp_path, commits, gh):
    script = _step("pages.yml", "build", "Use the newest commit that passed CI")
    script = f"gh() {{ {gh}; }}\n{script}"
    ran = _run(script, tmp_path, "-e", RUNNER_TEMP=tmp_path.as_posix(), GH_REPO="o/r")
    assert ran.returncode != 0
    assert _git(tmp_path, "rev-parse", "HEAD") == commits[2]


@pytest.mark.parametrize(
    ("first", "second", "status"),
    [(0, 0, 0), (75, 0, 0), (1, 0, 0), (1, 1, 1), (1, 75, 1)],
    ids=["pass", "outage", "passes on retry", "fails twice", "fails, then an outage"],
)
def test_a_smoke_failure_is_kept_when_its_retry_meets_an_outage(tmp_path, first, second, status):
    script = _step("smoke.yml", "smoke", "Run ${{ matrix.script }}")
    script = script.replace("${{ matrix.script }}", "smoke_test_x")
    stand_ins = f"""sleep() {{ :; }}
uv() {{
  if [ -f tried ]; then code={second}; else code={first}; touch tried; fi
  case $code in 1) echo "FAIL: wrong value" ;; 75) echo "SKIP: source down" ;; esac
  return $code
}}
"""
    summary = tmp_path / "summary.md"
    summary.touch()
    ran = _run(
        stand_ins + script, tmp_path, "-o", "pipefail", GITHUB_STEP_SUMMARY=summary.as_posix()
    )
    assert ran.returncode == status, ran.stderr
    assert ("SKIPPED" in summary.read_text(encoding="utf-8")) is (first == 75)
    if first == 1:  # the summary's tail shows what failed
        assert "FAIL: wrong value" in (tmp_path / "smoke.log").read_text(encoding="utf-8")
