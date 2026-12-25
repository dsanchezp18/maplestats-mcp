"""The household inflation page: its calculator agrees with the tool and sends nothing."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "site" / "assets" / "inflation.js"
CASES = json.loads((ROOT / "tests" / "cpi_personal_cases.json").read_text())
_NODE = """
const { personalRate, readAmount } = require(process.argv[1]);
const { cases, amounts } = JSON.parse(require("fs").readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify({
  rates: cases.map((c) => personalRate(c.amounts, c.index)),
  empty: personalRate({ rent: 0 }, { rent: [1, 1] }),
  read: amounts.map(([t, l]) => { const v = readAmount(t, l); return v !== v ? "NaN" : v; }),
}));
"""
AMOUNTS = [
    ("1,234.50", "en", 1234.5),
    ("$80", "en", 80),
    ("1 234,50", "fr", 1234.5),
    ("1\u202f234", "fr", 1234),
    ("1,200", "fr", "NaN"),
    ("1.200", "en", "NaN"),
    ("12,5", "en", "NaN"),
    ("-5", "en", "NaN"),
    ("abc", "en", "NaN"),
    ("", "en", None),
]


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_browser_gives_the_tool_s_figures():
    node = shutil.which("node")
    assert node
    given = {"cases": list(CASES.values()), "amounts": [a[:2] for a in AMOUNTS]}
    result = subprocess.run(
        [node, "-e", _NODE, str(SCRIPT)],
        input=json.dumps(given),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=60,
    )
    out = json.loads(result.stdout)
    for case, got in zip(CASES.values(), out["rates"], strict=True):
        assert got["rate"] == pytest.approx(case["rate"], abs=1e-5)
        assert got["adds"] == pytest.approx(case["adds"], abs=1e-5)
    assert out["empty"] is None
    assert out["read"] == [a[2] for a in AMOUNTS]


def test_the_calculator_sends_and_stores_nothing():
    code = SCRIPT.read_text(encoding="utf-8")
    for word in (
        "fetch(",
        "XMLHttpRequest",
        "sendBeacon",
        "Storage",
        "cookie",
        "history.",
        "location",
    ):
        assert word not in code, word
    # A named field in a form could put an amount in the address.
    page = (ROOT / "site" / "inflation.html").read_text(encoding="utf-8")
    assert "<form" not in page
    builder = (ROOT / "scripts" / "build_site.py").read_text(encoding="utf-8")
    field = re.search(r'<input id="inf-.*?autocomplete="off"', builder, re.DOTALL)
    assert field and " name=" not in field.group(0)
