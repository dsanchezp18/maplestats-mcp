"""The Maple Test archive: built the same every time, checked before it is unpacked.

The run files, the judge's cache, the review queue and the relay logs are a release
asset, not tracked files (tests/maple_test/archive.py). These tests run offline on
small folders of their own: the real archive is never downloaded here.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

from tests.maple_test import __main__ as cli
from tests.maple_test import archive, grade

ROOT = Path(__file__).resolve().parents[1]


def _folder(tmp_path: Path) -> Path:
    here = tmp_path / "maple_test"
    (here / "runs" / "paused").mkdir(parents=True)
    (here / "v4").mkdir()
    (here / "runs" / "b.jsonl").write_bytes(b'{"n": 2}\n')
    (here / "runs" / "a.jsonl").write_bytes(b'{"n": 1}\n')
    (here / "runs" / "paused" / "c.jsonl").write_bytes(b'{"n": 3}\n')
    (here / "v4" / "judge_cache.jsonl").write_bytes(b"{}\n")
    (here / "v4" / "calibration.json").write_bytes(b"{}\n")  # not a member: stays out
    return here


def _pinned(digest: str, members: tuple[str, ...] = archive.ANSWERS.members) -> archive.Archive:
    return archive.Archive("test.tar.gz", digest, members)


def _built(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, bytes, str]:
    here = _folder(tmp_path)
    monkeypatch.setattr(archive, "HERE", here)
    out = tmp_path / "a.tar.gz"
    digest = archive.build(archive.ANSWERS, out)
    return here, out.read_bytes(), digest


def test_the_archive_holds_the_members_sorted_and_nothing_else(tmp_path, monkeypatch):
    _, data, digest = _built(tmp_path, monkeypatch)
    assert digest == hashlib.sha256(data).hexdigest()
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        names = [info.name for info in tar]
        assert {info.mtime for info in tar.getmembers()} == {archive._MTIME}
    assert names == [
        "runs/a.jsonl",
        "runs/b.jsonl",
        "runs/paused/c.jsonl",
        "v4/judge_cache.jsonl",
    ]


def test_the_same_files_make_the_same_bytes(tmp_path, monkeypatch):
    here, first, _ = _built(tmp_path, monkeypatch)
    # A later write of the same content changes the file's time, not the archive.
    (here / "runs" / "a.jsonl").write_bytes(b'{"n": 1}\n')
    again = tmp_path / "again.tar.gz"
    archive.build(archive.ANSWERS, again)
    assert again.read_bytes() == first
    # The gzip header carries no time either.
    assert first[4:8] == b"\x00\x00\x00\x00"


def test_unpacking_gives_the_files_back_byte_for_byte(tmp_path, monkeypatch):
    here, data, digest = _built(tmp_path, monkeypatch)
    into = tmp_path / "fetched"
    assert archive.unpack(_pinned(digest), data, into) == 4
    for name in ("runs/a.jsonl", "runs/b.jsonl", "runs/paused/c.jsonl", "v4/judge_cache.jsonl"):
        assert (into / name).read_bytes() == (here / name).read_bytes()


def test_an_archive_with_another_checksum_is_not_unpacked(tmp_path, monkeypatch):
    _, data, _ = _built(tmp_path, monkeypatch)
    into = tmp_path / "fetched"
    with pytest.raises(SystemExit, match="does not match its pinned checksum"):
        archive.unpack(_pinned("0" * 64), data, into)
    assert not into.exists()


@pytest.mark.parametrize("name", ["../outside.txt", "grade.py", "runs/../../outside.txt"])
def test_a_member_outside_the_archives_folders_is_refused(tmp_path, monkeypatch, name):
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as tar:
        info = tarfile.TarInfo(name)
        info.size = 1
        tar.addfile(info, io.BytesIO(b"x"))
    data = gzip.compress(raw.getvalue(), mtime=0)
    with pytest.raises(SystemExit, match="unexpected member"):
        archive.unpack(_pinned(hashlib.sha256(data).hexdigest()), data, tmp_path / "fetched")
    assert not (tmp_path / "outside.txt").exists()


def test_a_link_in_the_archive_is_refused(tmp_path, monkeypatch):
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as tar:
        info = tarfile.TarInfo("runs/link.jsonl")
        info.type = tarfile.SYMTYPE
        info.linkname = "../../outside.txt"
        tar.addfile(info)
    data = gzip.compress(raw.getvalue(), mtime=0)
    with pytest.raises(SystemExit, match="unexpected member"):
        archive.unpack(_pinned(hashlib.sha256(data).hexdigest()), data, tmp_path / "fetched")


def test_the_results_archive_takes_only_the_four_results_files(tmp_path, monkeypatch):
    here = _folder(tmp_path)
    for name in archive.RESULTS.members:
        (here / name).write_bytes(b'{"answers":[]}\n')
    (here / "results.md").write_bytes(b"# report\n")
    monkeypatch.setattr(archive, "HERE", here)
    out = tmp_path / "r.tar.gz"
    digest = archive.build(archive.RESULTS, out)
    with tarfile.open(out, mode="r:gz") as tar:
        assert tar.getnames() == sorted(archive.RESULTS.members)
    into = tmp_path / "fetched"
    assert archive.unpack(_pinned(digest, archive.RESULTS.members), out.read_bytes(), into) == 4
    assert (into / "results_v2.json").read_bytes() == b'{"answers":[]}\n'
    # A run file has no place in the results archive, even with the right checksum.
    answers = tmp_path / "a.tar.gz"
    wrong = archive.build(archive.ANSWERS, answers)
    with pytest.raises(SystemExit, match="unexpected member"):
        archive.unpack(_pinned(wrong, archive.RESULTS.members), answers.read_bytes(), into)


def test_a_reader_of_a_published_results_file_says_how_to_fetch_it(tmp_path, monkeypatch):
    """calibrate and item_analysis read results*.json, which is no longer in the repository."""
    from tests.maple_test import calibrate, item_analysis

    absent = grade.Suite(
        "v2",
        grade.SUITES["v2"].key,
        tmp_path / "runs_v2",
        grade.SUITES["v2"].overrides,
        tmp_path / "results_v2.json",
        grade.SUITES["v2"].citation_cache,
    )
    monkeypatch.setitem(grade.SUITES, "v2", absent)
    for read in (lambda: calibrate._reviewed("v2"), lambda: item_analysis.rows_for("v2", [])):
        with pytest.raises(SystemExit) as stop:
            read()
        assert "results_v2.json" in str(stop.value)
        assert "scripts/fetch_maple_test_archive.py" in str(stop.value)
    (tmp_path / "results_v2.json").write_text('{"answers": [{"n": 1}]}', encoding="utf-8")
    assert item_analysis.rows_for("v2", []) == [{"n": 1}]
    assert calibrate._reviewed("v2") == {"answers": [{"n": 1}]}


def test_a_command_that_needs_the_archive_says_how_to_fetch_it(tmp_path, monkeypatch, capsys):
    """One sentence naming the fetch command, not a traceback or an empty report."""
    empty = grade.Suite(
        "v2",
        grade.SUITES["v2"].key,
        tmp_path / "runs_v2",
        grade.SUITES["v2"].overrides,
        tmp_path / "results_v2.json",
        grade.SUITES["v2"].citation_cache,
    )
    monkeypatch.setitem(grade.SUITES, "v2", empty)
    for command in (["grade", "--version", "v2"], ["costs", "--version", "v2"]):
        monkeypatch.setattr(sys, "argv", ["maple_test", *command])
        with pytest.raises(SystemExit) as stop:
            cli.main()
        message = str(stop.value)
        assert "scripts/fetch_maple_test_archive.py" in message
        assert archive.RELEASE_TAG in message
    assert not (tmp_path / "results_v2.json").exists()


def test_run_files_are_returned_sorted_when_they_are_there(tmp_path):
    (tmp_path / "b.jsonl").write_text("", encoding="utf-8")
    (tmp_path / "a.jsonl").write_text("", encoding="utf-8")
    assert [p.name for p in archive.run_files(tmp_path)] == ["a.jsonl", "b.jsonl"]


def test_the_pinned_checksum_and_the_release_names_agree():
    for one in archive.ARCHIVES:
        assert len(one.sha256) == 64 and set(one.sha256) <= set("0123456789abcdef")
        assert one.url.endswith(f"/{archive.RELEASE_TAG}/{one.asset}")
    assert len({one.asset for one in archive.ARCHIVES}) == len(archive.ARCHIVES)
    # No file belongs to two archives.
    assert not set(archive.ANSWERS.members) & set(archive.RESULTS.members)
    # release.yml publishes on version tags: the data release must never look like one.
    assert not archive.RELEASE_TAG.startswith("v")


def test_the_archived_paths_are_ignored_and_not_tracked():
    """A fetched archive must not show up as thousands of untracked lines, or be committed."""
    done = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "--", "tests/maple_test"],
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        pytest.skip("not a git checkout")
    tracked = [line.removeprefix("tests/maple_test/") for line in done.stdout.splitlines()]
    members = [m for one in archive.ARCHIVES for m in one.members]
    inside = [
        name for name in tracked if any(name == m or name.startswith(m + "/") for m in members)
    ]
    assert not inside, f"archive files are tracked again: {inside[:5]}"
    ignore = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    for member in members:
        path = f"tests/maple_test/{member}"
        assert path in ignore or f"{path}/" in ignore, f"{path} is not in .gitignore"
