"""The texts that the Stata package shares with the server (clients/stata/rules.py)."""

import subprocess
import sys
from pathlib import Path

RULES = Path(__file__).parents[1] / "clients" / "stata" / "rules.py"


def test_stata_rules_are_up_to_date() -> None:
    check = subprocess.run(
        [sys.executable, str(RULES), "--check"], check=False, capture_output=True, text=True
    )
    assert check.returncode == 0, check.stderr
