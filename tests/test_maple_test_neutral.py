"""The Maple Test neutral suite: wired like v5, with its out-of-scope questions left ungraded.

No network and no model. The neutral key is not committed until every tool has answered
(README, "Neutral set"), so these checks build a two-question key of their own.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from tests.maple_test import grade, run


def test_neutral_is_asked_and_graded_like_v5():
    suite = grade.SUITES["neutral"]
    assert suite.key.name == "maple_test_neutral.json"
    assert suite.runs.name == "runs_neutral"
    assert suite.overrides.name == "overrides_neutral.json"
    assert suite.results.name == "results_neutral.json"
    assert "neutral" in grade.STRUCTURED
    assert run.PROMPTS["neutral"] == run.PROMPTS["v5"] == run.PROMPTS["v4"]


def test_out_of_scope_answers_are_kept_out_of_the_grades(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    key = tmp_path / "key.json"
    questions = [
        {
            "id": "Q-01",
            "question": "What was the value?",
            "eval_type": "numeric",
            "expected": {"value": 42},
            "headline": ["value"],
            "tolerances": {},
            "citations": [],
            "source": "statcan",
        },
        {"id": "Q-46", "question": "Out of scope?", "eval_type": "out_of_scope"},
    ]
    key.write_text(json.dumps({"benchmark": "maple_test_neutral", "questions": questions}))
    suite = replace(grade.SUITES["neutral"], key=key, overrides=tmp_path / "none.json")
    monkeypatch.setitem(grade.SUITES, "neutral", suite)
    runs = tmp_path / "run.jsonl"
    rows = [
        {
            "question_id": qid,
            "arm": "no_tools",
            "model_ids": ["m"],
            "started_at": "2026-12-06T00:00:00+00:00",
            "duration_s": 1.0,
            "tool_calls": [],
            "is_error": False,
            "response": "The value is 42.",
        }
        for qid in ("Q-01", "Q-46")
    ]
    runs.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    with pytest.warns(RuntimeWarning):
        report = grade.grade_runs([runs], "neutral")
    assert [r["run"]["question_id"] for r in report["answers"]] == ["Q-01"]
