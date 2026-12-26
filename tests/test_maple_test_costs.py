"""The benchmark's cost check: recorded dollars against tokens at list price."""

from __future__ import annotations

from typing import Any

import pytest

from tests.maple_test import costs


def _row(cost: float, calls: list[str] | None = None) -> dict[str, Any]:
    return {
        "arm": "a",
        "question_id": "Q-1",
        "repeat": 0,
        "requested_model": "claude-sonnet-5-5",
        "tool_calls": calls or [],
        "cost_usd": cost,
        "input_tokens": 8,
        "output_tokens": 790,
        "cache_read_tokens": 12170,
        "cache_creation_tokens": 5041,
    }


def test_a_recorded_cost_matches_its_tokens_at_list_price():
    row = _row(0.029297)
    assert costs.unexplained(row) == pytest.approx(0)
    assert costs.mismatches([row]) == []
    assert costs.summary([row])["a"]["cost_5m"] == pytest.approx(0.029297 - 5041 * 1.5e-6)


def test_only_web_tools_excuse_a_higher_cost_and_nothing_excuses_a_lower_one():
    assert costs.mismatches([_row(0.05)]) != []
    assert costs.mismatches([_row(0.05, ["WebSearch"])]) == []
    assert costs.summary([_row(0.05, ["WebSearch"])])["a"]["other_usd"] == pytest.approx(0.020703)
    assert costs.mismatches([_row(0.01, ["WebSearch"])]) != []
