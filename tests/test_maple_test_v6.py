"""Offline checks of Maple Test v6: which past questions it reuses, how new answers are
computed, and how the StatCan section and the weighted total are scored.

No network and no model. The assembled key is not committed until every tool has answered
(README, "Version 6"), so the scoring checks use a small key of their own.
"""

from __future__ import annotations

from collections import Counter

import pytest

from tests.maple_test import build_key_v6 as v6
from tests.maple_test import grade, run, score_v6

PAST = {q["id"]: q for q in v6.past()}


def test_v6_is_asked_and_graded_like_v5():
    assert "v6" in grade.STRUCTURED
    assert run.PROMPTS["v6"] == run.PROMPTS["v5"]


def test_past_questions_follow_the_rule():
    assert not set(PAST) & v6.IN_SAMPLE
    assert not any("maplestats" in (q.get("in_sample_for") or []) for q in PAST.values())
    assert {i[:2] for i in PAST} == set(v6.PAST_SETS)
    assert all(q["qtype"] != "broad_topic" for q in PAST.values())


def test_the_statcan_section_is_only_statcan_and_mostly_tables():
    section = {i: q for i, q in PAST.items() if q["module"] == "statcan"}
    tables = {i: q for i, q in section.items() if q["skill"] != "reference"}
    assert all(q["source"] == "statcan" for q in section.values())
    assert set(tables) == set(v6.PAST_SKILL)
    assert len(tables) + sum(v6.NEW_WANTED.values()) == 71
    assert len(section) - len(tables) == 10
    for q in tables.values():
        assert all(c["table_id"][:2].isdigit() for c in q["citations"])


def test_weights_cover_every_module_and_add_up():
    assert sum(v6.WEIGHTS.values()) == 100
    assert {q["module"] for q in PAST.values()} == set(v6.WEIGHTS)


def test_past_misses_are_asked_but_score_nothing():
    misses = {q["id"]: q for q in v6.past_misses()}
    assert not set(misses) & set(PAST)
    assert all(q["source"] == "statcan" for q in misses.values())
    assert "past_misses" not in v6.WEIGHTS
    text = "Plus basse : 1 300,11 $, contre 1 409,13 $, 1 390,25 $ et 1 367,42 $ (4e sur 4)."
    assert grade.grade_v4(misses["Q-39"], text).outcome == "correct"


def _spec(i: int, skill: str, **more):
    return {
        "id": f"S-{i:02d}",
        "skill": skill,
        "subject": "Labour",
        "lang": "en",
        "question": "How much did it grow?",
        "cells": {
            "a": {
                "pid": 14100023,
                "coordinate": "1.1.0.0.0.0.0.0.0.0",
                "vector": 1,
                "period_start": "2020-01-01",
                "period_end": "2022-01-01",
                "title": "A series",
            }
        },
        "formulas": {
            "growth_pct": "round(pct(a[-1], a[0]), 1)",
            "above": "len([x for x in a if x > a[0]])",
        },
        "answers": {"growth_pct": 21.0, "above": 2.0},
        "headline": ["growth_pct"],
        "tolerances": {"growth_pct": 0.1},
        "units": "percent",
        "traps": [],
        "not_published": False,
        **more,
    }


def test_new_answers_are_computed_from_their_cells():
    spec = _spec(1, "series_calc")
    assert v6.answers(spec, {"a": [100.0, 110.0, 121.0]}) == {"growth_pct": 21.0, "above": 2.0}
    q = v6.from_spec(spec)
    assert q["citations"][0]["table_id"] == "14-10-0023-01"
    assert grade.grade_v4(q, "It grew 21.0%, above the start in 2 years.").outcome == "correct"


def test_a_rejected_question_is_replaced_by_the_next_of_its_skill():
    specs = [_spec(i, "trap") for i in range(1, 7)]
    specs[0]["rejected"] = "two readings"
    assert [q["id"] for q in v6.chosen(specs)] == ["S-02", "S-03", "S-04", "S-05"]


def _report(outcomes: dict[str, dict[str, list[str]]]):
    questions = [{"id": m, "module": m, "skill": "trap", "origin": "new"} for m in v6.WEIGHTS]
    questions.append({"id": "past", "module": "statcan", "skill": "trap", "origin": "past"})
    return {
        "questions": questions,
        "answers": [
            {"run": {"arm": arm, "question_id": q}, "grade": {"outcome": o}}
            for arm, qs in outcomes.items()
            for q, os in qs.items()
            for o in os
        ],
    }


def test_the_total_weighs_modules_and_averages_passes():
    everything = {key: ["abstained"] for key in [*v6.WEIGHTS, "past"]}
    report = _report({"tool": {**everything, "statcan": ["correct", "partial"]}})
    modules = score_v6.module_scores(score_v6.scores(report)["tool"], report["questions"])
    # One of the section's two questions right in half its passes: 25% of 55 points.
    assert modules["statcan"] == pytest.approx(0.25)
    assert score_v6.total(modules) == pytest.approx(0.1375)


def test_an_unfinished_module_gives_no_total():
    report = _report(
        {
            "tool": {"statcan": ["correct"], "past": ["correct"]},
            "half": {"past": ["correct"]},
        }
    )
    modules = score_v6.module_scores(score_v6.scores(report)["tool"], report["questions"])
    assert modules["statcan"] == 1.0
    assert score_v6.total(modules) is None
    text = score_v6.render(report)
    assert "| tool | 100.0% |" in text
    assert "not scored: half" in text


def test_the_committed_key_is_what_the_builder_makes():
    if not v6.NEW.exists():
        pytest.skip("the v6 questions stay off GitHub until every tool has answered")
    import json

    key = v6.build(json.loads(v6.NEW.read_text(encoding="utf-8")))
    assert v6.problems(key) == []
    assert json.loads(v6.KEY.read_text(encoding="utf-8")) == key
    assert Counter(q["module"] for q in key["questions"])["statcan"] == 81
