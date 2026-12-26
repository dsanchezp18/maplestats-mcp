"""The v6 benchmark's own quality checks: same-day keys and the second grader."""

from __future__ import annotations

import pytest

from tests.maple_test import same_day, second_grader


@pytest.mark.parametrize(
    ("code", "out", "err", "state"),
    [
        (0, "no drift\n", "", "holds"),
        # build_key_v6 also exits 1 when an older question's key differs from the saved one.
        (1, "no new answer changed\n", "", "holds"),
        (1, "N-24: 218.8 -> 219.0\n", "", "moved"),
        (1, "", "Traceback ...\nhttpx.HTTPStatusError: Server error '503'\n", "not read"),
        (1, "", "", "not read"),
    ],
)
def test_same_day_tells_a_moved_key_from_an_unread_one(code, out, err, state):
    assert same_day.verdict(code, out, err)["state"] == state


def _rows(correct: int, wrong: int):
    return [
        {"run": {"arm": "a", "question_id": str(i)}, "grade": {"outcome": o}}
        for i, o in enumerate(["correct"] * correct + ["partial"] * wrong)
    ]


def test_the_sample_takes_passes_and_failures_equally():
    picked = second_grader.draw(_rows(90, 30), 40, seed=1)
    assert sum(r["grade"]["outcome"] == "correct" for r in picked) == 20 and len(picked) == 40
    assert picked == second_grader.draw(_rows(90, 30), 40, seed=1)


def test_agreement_is_weighted_back_to_all_answers():
    drawn = {
        str(i): {"arm": "a", "question_id": "Q", "outcome": o}
        for i, o in enumerate(["correct"] * 10 + ["partial"] * 10)
    }
    second = {i: r["outcome"] for i, r in drawn.items()}
    second["0"] = "partial"  # a wrong pass
    second["10"] = "abstained"  # still not correct, so no disagreement
    found = second_grader.compare(drawn, second, {"correct": 90, "not correct": 10})
    assert found["agreement_all"] == pytest.approx(0.91)
    assert [d["id"] for d in found["disagreements"]] == ["0"]


def test_tool_names_are_hidden_from_the_second_reader():
    text = "MapleStats and mcp-canada agree with Statistics Canada."
    assert second_grader._TOOLS.sub("[tool]", text) == (
        "[tool] and [tool] agree with Statistics Canada."
    )


def test_wilson_range_brackets_the_share():
    low, high = second_grader.wilson(57, 60)
    assert low < 0.95 < high < 1.0
