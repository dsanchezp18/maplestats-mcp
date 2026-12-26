"""Re-read the publishers behind the v6 key on the day of a run, and record the result.

    uv run python -m tests.maple_test.same_day            # writes runs_v6/<date>_key_check.json

A tool that gives a figure revised after the key was locked is marked wrong for being right.
Run this in the same hours as the tools: it says which keys still hold, which moved, and which
publishers could not be read. It changes no key: a person decides that before grading.

Not covered: the neutral set's questions (Q-*), which have no builder.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
TIMEOUT_S = 300
# Each builder's parts are checked apart, so one publisher's outage hides only its own part.
CHECKS: dict[str, tuple[str, ...]] = {
    "new StatCan questions": ("build_key_v6", "--refresh", "--check"),
    "N and V, StatCan": ("build_key_v4_test", "--check", "--part", "statcan"),
    "N and V, other publishers": ("build_key_v4_test", "--check", "--part", "open"),
    "H, StatCan": ("build_key_v4_hard", "--check", "--part", "statcan"),
    "H, other publishers": ("build_key_v4_hard", "--check", "--part", "open"),
}
_UNREAD = re.compile(r"httpx\.\w+: .*|SystemExit.*|TimeoutError.*")


def verdict(code: int, stdout: str, stderr: str) -> dict[str, Any]:
    """`holds`, `moved` (with what changed) or `not read` (with why) for one check."""
    lines = [line for line in stdout.splitlines() if line.strip()]
    if "Traceback" in stderr or (code != 0 and not lines):
        why = _UNREAD.findall(stderr) or stderr.strip().splitlines()[-1:]
        return {"state": "not read", "why": why[-1] if why else f"exit {code}"}
    if any(line in ("no drift", "no new answer changed") for line in lines):
        return {"state": "holds"}
    return {"state": "moved", "changes": lines}


def check(name: str) -> dict[str, Any]:
    module, *args = CHECKS[name]
    try:
        done = subprocess.run(
            [sys.executable, "-m", f"tests.maple_test.{module}", *args],
            capture_output=True,
            encoding="utf-8",
            cwd=HERE.parents[1],
            timeout=TIMEOUT_S,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"state": "not read", "why": f"no answer in {TIMEOUT_S} s"}
    return verdict(done.returncode, done.stdout, done.stderr)


def main() -> int:
    started = datetime.now(UTC)
    with ThreadPoolExecutor(3) as pool:
        found = dict(zip(CHECKS, pool.map(check, CHECKS), strict=True))
    out = HERE / "runs_v6" / f"{started:%Y-%m-%dT%H%M}_key_check.json"
    out.parent.mkdir(exist_ok=True)
    record = {"checked_at": started.isoformat(timespec="seconds"), "checks": found}
    out.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for name, result in found.items():
        print(f"{name}: {result['state']}")
        for line in result.get("changes", [result["why"]] if "why" in result else []):
            print(f"  {line}")
    return int(any(r["state"] == "moved" for r in found.values()))


if __name__ == "__main__":
    sys.exit(main())
