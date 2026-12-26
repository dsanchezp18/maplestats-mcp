"""The Python client's row rule matches reproduce_workbook's, on the recorded responses.

clients/python/src/maplestats/tidy.py ports workbook.rows_and_left_out line
for line (docs/clients.md); the R and Julia clients port the same rule. This
fails when the two Python copies give different rows for a recorded result.
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

from maplestats_mcp.modules.reproduce import workbook

CLIENT = Path(__file__).parents[1] / "clients" / "python"
FIXTURES = CLIENT / "tests" / "fixtures"


def _load_tidy():
    spec = importlib.util.spec_from_file_location(
        "maplestats_client_tidy", CLIENT / "src" / "maplestats" / "tidy.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _payload(name: str):
    text = (FIXTURES / f"{name}.sse").read_text(encoding="utf-8")
    data = next(line[5:] for line in text.splitlines() if line.startswith("data:"))
    result = json.loads(data)["result"]
    return result.get("structuredContent")


def _assert_same_rule(tidy, payload) -> None:
    rows, left_out = tidy.rows_and_left_out(payload)
    # The clients keep `failed` whole; the workbook names it and lists the series in
    # its notes (failed_series).
    named = {k: "[list]" if k == "failed" else v for k, v in left_out.items()}
    assert (rows, named) == workbook.rows_and_left_out(payload)


# The row rule's cases, in one file each client's tests read.
ROW_RULES = json.loads((FIXTURES / "row_rules.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", ROW_RULES)
def test_row_rule_matches_the_workbook(name: str) -> None:
    case = ROW_RULES[name]
    _assert_same_rule(_load_tidy(), case["payload"])
    if "rows" in case:
        assert workbook.rows_from_payload(case["payload"]) == case["rows"]


@pytest.mark.parametrize("name", ["row_rules.json", "computed_values.json"])
def test_every_client_has_the_same_cases(name: str) -> None:
    cases = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    for folder in ("r/tests/testthat/fixtures", "julia/test/fixtures"):
        copy = CLIENT.parent / folder / name
        assert json.loads(copy.read_text(encoding="utf-8")) == cases


def test_each_client_states_one_version() -> None:
    """The version pip or Pkg reads and the one the client sends to the server."""
    for paths in (
        ("python/pyproject.toml", "python/src/maplestats/_version.py"),
        ("r/DESCRIPTION", "r/R/client.R"),
        ("julia/Project.toml", "julia/src/client.jl"),
    ):
        stated = {
            re.findall(
                r"version[\W_]+([0-9]+\.[0-9]+\.[0-9]+)",
                (CLIENT.parent / path).read_text(encoding="utf-8"),
                re.IGNORECASE,
            )[0]
            for path in paths
        }
        assert len(stated) == 1, paths


@pytest.mark.parametrize("name", ["boc", "wds", "plan_query", "reproduce", "search_tools"])
def test_client_rows_match_the_workbook_rows(name: str) -> None:
    tidy = _load_tidy()
    payload = _payload(name)
    _assert_same_rule(tidy, payload)
    assert tidy.provenance(payload) == workbook.payload_provenance(payload)


def test_client_names_match_the_workbook_names() -> None:
    tidy = _load_tidy()
    names = ["context.citation", "values.FXUSDCAD", "refPer", "Année", "a.b", "a_b"]
    assert tidy.clean_names(names) == workbook.clean_names(names)
