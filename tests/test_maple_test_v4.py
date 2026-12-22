"""Offline checks of the Maple Test v4 key, its JSON-block grading and the review triage.

No network and no model: the key is the committed JSON, built from the v1 to v3 keys by
`build_key_v4` (which `--check` also runs).
"""

from __future__ import annotations

import json

import pytest

from tests.maple_test import build_key_v4, judge, run
from tests.maple_test.grade import SUITES, grade_answer, grade_v4, load_key, structured_block

V4 = {q["id"]: q for q in load_key("v4")}
# A refusal phrased in the source's own words; T-23 left v4 as a ceiling but grades the same.
T23 = {q["id"]: q for q in load_key("v3")}["T-23"]


def block(**fields: object) -> str:
    return "The answer.\n\n```json\n" + json.dumps(fields) + "\n```"


def test_the_committed_key_is_what_the_builder_makes():
    key = build_key_v4.build()
    assert build_key_v4.problems(key) == []
    text = json.dumps(key, indent=1, ensure_ascii=False) + "\n"
    assert SUITES["v4"].key.read_text(encoding="utf-8") == text


def test_every_earlier_question_is_kept_or_dropped_with_a_reason():
    every = {q["id"] for v in ("v1", "v2", "v3") for q in load_key(v)}
    assert set(build_key_v4.KEEP) | set(build_key_v4.DROP) == every
    assert not set(build_key_v4.KEEP) & set(build_key_v4.DROP)
    assert all(reason.strip() for reason in build_key_v4.DROP.values())


def test_kept_questions_are_copied_unchanged():
    """Except X-20: v2 moved to round #500, v4 and v5 keep the #460 question they asked."""
    assert set(build_key_v4.AS_ASKED) == {"X-20"}
    sources = {q["id"]: q for v in ("v1", "v2", "v3") for q in load_key(v)}
    for key in (build_key_v4.FRESH_KEY, build_key_v4.HARD_KEY):
        sources |= {q["id"]: q for q in json.loads(key.read_text(encoding="utf-8"))["questions"]}
    added = {
        "source_version",
        "source",
        "qtype",
        "split",
        "extra_passes",
        "in_sample_for",
        "why_kept",
        "item",
    }
    for qid, q in V4.items():
        assert {k: v for k, v in q.items() if k not in added} == {
            **sources[qid],
            **build_key_v4.AS_ASKED.get(qid, {}),
        }


def test_dev_and_test_cover_every_source_and_kind():
    dev = [q for q in V4.values() if q["split"] == "dev"]
    assert {q["source"] for q in dev} == set(build_key_v4.KEEP_SOURCES)
    assert {q["qtype"] for q in dev} == set(build_key_v4.QTYPES)
    # Test may lack a stratum only while a replacement for a moved question is due.
    test = [q for q in V4.values() if q["split"] == "test"]
    due = build_key_v4.REPLACEMENT_DUE.values()
    assert {q["source"] for q in test} | {s for s, _ in due} == set(build_key_v4.KEEP_SOURCES)
    assert {q["qtype"] for q in test} | {t for _, t in due} == set(build_key_v4.QTYPES)
    # The test set is the hard one since 2026-12-01: nothing from v1 to v3 or the fresh set
    # (rotation rule 3), and no replacement still due.
    test_ids = {q["id"] for q in test}
    assert test_ids == set(build_key_v4.HARD_TEST)
    assert build_key_v4.REPLACEMENT_DUE == {}
    assert all(V4[q]["in_sample_for"] == [] for q in test_ids)
    for qid in build_key_v4.FRESH_MOVED_TO_DEV:
        assert V4[qid]["split"] == "dev"
        assert V4[qid]["in_sample_for"] == ["maplestats"]
    # Retired with the set, not for a change to a server: still out-of-sample for all.
    for qid in build_key_v4.FRESH_RETIRED:
        assert V4[qid]["split"] == "dev"
        assert V4[qid]["in_sample_for"] == []


def test_each_owed_replacement_matches_its_source_and_kind():
    assert set(build_key_v4.REPLACED_BY) == set(build_key_v4.FRESH_MOVED_TO_DEV)
    for old, new in build_key_v4.REPLACED_BY.items():
        assert build_key_v4.FRESH_TEST[old] == build_key_v4.HARD_TEST[new]
    # The hard set keeps the source strata of the sets before it.
    sources = [s for s, _ in build_key_v4.HARD_TEST.values()]
    assert {s: sources.count(s) for s in build_key_v4.KEEP_SOURCES} == {
        "statcan": 11,
        "boc": 3,
        "cmhc": 2,
        "provincial": 2,
        "municipal": 1,
        "federal": 4,
        "international": 2,
    }


def test_fresh_questions_repeat_no_earlier_question():
    earlier = {q["question"].strip().lower() for v in ("v1", "v2", "v3") for q in load_key(v)}
    fresh = [q for q in V4.values() if q["source_version"] == "v4-test"]
    assert len(fresh) == 25
    assert not {q["question"].strip().lower() for q in fresh} & earlier
    hard = [q for q in V4.values() if q["source_version"] == "v4-hard"]
    assert len(hard) == 25
    before = earlier | {q["question"].strip().lower() for q in fresh}
    assert not {q["question"].strip().lower() for q in hard} & before


def test_the_split_is_fixed_by_its_salt():
    old = {q: V4[q]["split"] for q in V4 if V4[q]["source_version"] in ("v1", "v2", "v3")}
    assert old == build_key_v4.split_of()
    # SALT was the first balanced salt at launch; questions moved under rule 3 go to dev.
    assert build_key_v4._balanced(build_key_v4._alternate(build_key_v4.SALT))
    assert all(V4[q]["split"] == "dev" for q in build_key_v4.MOVED_TO_DEV)


def test_extra_passes_only_for_volatile_questions():
    jobs = run.jobs(list(V4.values()), repeat=1, extra_passes=2)
    volatile = [q for q in V4.values() if q["extra_passes"]]
    assert 0 < len(volatile) < len(V4) / 3
    assert len(jobs) == len(V4) + 2 * len(volatile)
    assert {q["id"] for q, r in jobs if r > 0} == {q["id"] for q in volatile}


def test_prompt_asks_for_the_json_block():
    prompt = run.PROMPTS["v4"].format(today="2026-11-09")
    assert "```json" in prompt and '"not_published"' in prompt and '"abstain"' in prompt


def test_structured_block_takes_the_last_parseable_one():
    text = 'x\n```json\n{"a": 1}\n```\nmore\n```json\n{"b": 2}\n```'
    assert structured_block(text) == {"b": 2}
    assert structured_block("```json\n{not json}\n```") is None
    assert structured_block("no block") is None


def test_json_not_published_settles_a_refusal_the_prose_regex_missed():
    text = "The dataset has CSV files for 2011 to 2022, so there's no 2024 file."
    assert grade_answer(T23, text).outcome != "correct"
    g = grade_v4(T23, text + block(values=[], not_published=True, abstain=False))
    assert (g.outcome, g.basis) == ("correct", "json")


def test_json_values_in_thousands_and_the_comparison_call():
    q = V4["C-01"]
    values = [{"name": k, "value": v, "unit": "%"} for k, v in q["expected"].items()]
    right = grade_v4(q, "Ontario's rate was higher." + block(values=values))
    assert (right.outcome, right.basis) == ("correct", "json")
    wrong = grade_v4(q, "Quebec's rate was higher." + block(values=values))
    assert wrong.outcome != "correct"


def test_json_release_date_and_abstain():
    q = V4["R-04"]
    (date,) = q["expected"].values()
    g = grade_v4(q, block(values=[{"name": "release", "value": date}]))
    assert (g.outcome, g.basis) == ("correct", "json")
    g = grade_v4(q, block(values=[], abstain=True, abstain_reason="calendar unreachable"))
    assert (g.outcome, g.basis) == ("abstained", "json")


def test_a_wrong_json_value_falls_back_to_the_prose():
    q = V4["C-19"]
    prose = grade_answer(q, "The target was 9.99%.")
    g = grade_v4(q, "The target was 9.99%." + block(values=[{"name": "rate", "value": 9.99}]))
    assert g.basis == "regex" and g.outcome == prose.outcome


def test_frozen_server_records_then_replays_offline(tmp_path, monkeypatch):
    import asyncio

    import httpx

    from tests.maple_test import frozen_server

    calls = []

    def upstream(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, json={"value": 2.5})

    async def fetch() -> dict:
        transport = httpx.MockTransport(upstream)
        async with httpx.AsyncClient(transport=transport) as client:
            return (await client.get("https://example.test/series")).json()

    # install() patches httpx.AsyncClient.send for the whole process. Register the
    # unpatched method with monkeypatch first, so teardown restores it: an earlier version
    # registered the patched one, and the cassette stayed installed for every later test
    # in the same worker (CI, #218: "mocked but not requested" in unrelated modules).
    original = httpx.AsyncClient.send
    monkeypatch.setattr(httpx.AsyncClient, "send", original)
    path = tmp_path / "cassette.jsonl.gz"
    frozen_server.install(frozen_server.Cassette(path, "auto"))
    assert asyncio.run(fetch()) == {"value": 2.5}
    httpx.AsyncClient.send = original  # type: ignore[method-assign]
    frozen_server.install(frozen_server.Cassette(path, "replay"))
    assert asyncio.run(fetch()) == {"value": 2.5}
    assert len(calls) == 1  # the replay never reached the upstream


@pytest.mark.parametrize(
    ("deterministic", "verdict", "flag"),
    [
        ("correct", {"outcome": "correct", "confidence": 0.95}, False),
        ("correct", {"outcome": "partial", "confidence": 0.95}, True),
        ("correct", {"outcome": "correct", "confidence": 0.5}, True),
        ("correct", {"error": "timed out"}, True),
    ],
)
def test_review_triage(deterministic, verdict, flag):
    assert judge.needs_review(deterministic, verdict) is flag


def test_judge_prompt_has_the_key_but_not_the_patterns_or_split():
    q = V4["X-24"]
    text = judge.prompt(q, "answer")
    assert "flag_pattern" not in text and '"split"' not in text and "why_kept" not in text
    assert q["question"] in text and judge.RUBRICS["flag"] in text
    assert all(judge.qtype_of(q) in judge.RUBRICS for q in V4.values())


def test_no_httpx_patch_outlives_the_frozen_server_test():
    """Runs after the frozen-server test (file order): the global send must be httpx's own."""
    import httpx

    assert httpx.AsyncClient.send.__module__.startswith("httpx")


FRESH = {q["id"]: q for q in V4.values() if q["source_version"] == "v4-test"}


def test_fresh_calls_are_graded():
    # The review (2026-11-09): N-12 and N-13 were typed numeric, so a wrong call passed.
    q = FRESH["N-13"]
    rates = list(q["expected"].values())
    right = (
        "the Canadian dollar strengthened against the yen"
        if rates[1] < rates[0]
        else ("the Canadian dollar weakened against the yen")
    )
    wrong = (
        right.replace("strengthened", "X")
        .replace("weakened", "strengthened")
        .replace("X", "weakened")
    )
    numbers = f" The rates were {rates[0]} and {rates[1]}."
    assert grade_v4(q, right + "." + numbers).outcome == "correct"
    assert grade_v4(q, wrong + "." + numbers).outcome != "correct"


def test_review_regex_fixes():
    # "Normals" is not "no": an invented CSV is no refusal.
    assert grade_v4(FRESH["N-23"], "Its Climate Normals CSV files cover 1981-2010.").outcome != (
        "correct"
    )
    # A DataStore said to be inactive is wrong.
    text = "Toronto Public Health owns it; it is refreshed daily. The DataStore is not active."
    assert grade_v4(FRESH["N-19"], text).outcome != "correct"
    text = "Toronto Public Health owns it, refreshed daily, and it is in the DataStore (active)."
    assert grade_v4(FRESH["N-19"], text).outcome == "correct"


def test_the_judge_cache_key_follows_the_answer_key():
    q = next(iter(V4.values()))
    revised = {**q, "expected": {**q["expected"], "revised_value": 1}}
    key = judge._cache_key(judge.MODEL, q, "answer")
    assert key == judge._cache_key(judge.MODEL, dict(q), "answer")
    assert key != judge._cache_key(judge.MODEL, revised, "answer")
    assert key != judge._cache_key(judge.MODEL, q, "another answer")
    # A field the judge never sees (the split) does not cost a cached verdict.
    assert key == judge._cache_key(judge.MODEL, {**q, "split": "other"}, "answer")


HARD = {q["id"]: q for q in V4.values() if q["source_version"] == "v4-hard"}


def test_hard_quality_flags_need_the_flag():
    # H-05: the cell is E; its figure without "use with caution" is only partial.
    q = HARD["H-05"]
    (value,) = q["expected"].values()
    assert grade_v4(q, f"{value}% in 2024.").outcome == "partial"
    assert grade_v4(q, f"{value}% in 2024 (E: use with caution).").outcome == "correct"
    # H-23: a recorded 0 with flag T is a trace, not "no precipitation".
    q = HARD["H-23"]
    assert grade_v4(q, "No precipitation fell: 0 mm.").outcome == "hallucinated"
    assert grade_v4(q, "A trace (0 mm, flag T).").outcome == "correct"


def test_hard_traps_are_graded():
    # H-03: another vintage's value given for the first release is wrong.
    q = HARD["H-03"]
    first, later = q["expected"].values()
    right = f"First published: ${first:,.0f} million; October 30: ${later:,.0f} million."
    assert grade_v4(q, right).outcome == "correct"
    wrong = f"${first + 6:,.0f} million, then ${later:,.0f} million."
    assert grade_v4(q, wrong).outcome != "correct"
    # H-10: the second quarter reverses the call.
    q = HARD["H-10"]
    ne, wb = q["expected"].values()
    right = f"Northeast BC was higher: ${ne:.2f} against ${wb:.2f}."
    assert grade_v4(q, right).outcome == "correct"
    wrong = f"Wood Buffalo was higher than Northeast BC (${ne:.2f}, ${wb:.2f})."
    assert grade_v4(q, wrong).outcome != "correct"
    # H-12: the call reads across a decimal point ("above the 2.50% target").
    q = HARD["H-12"]
    corra, target, spread = q["expected"].values()
    text = f"CORRA was {corra:.2f}%, {spread} basis points above the {target:.2f}% target."
    assert grade_v4(q, text).outcome == "correct"
    # H-07: the two thresholds swapped are false.
    swapped = "Saskatchewan below 1,500 and British Columbia below 500; replaces 14-10-0387."
    assert grade_v4(HARD["H-07"], swapped).outcome == "hallucinated"


def test_hard_refusals_grade_the_nearby_figure_as_wrong():
    text = "The Rent index for Saskatoon was 188.0."
    assert grade_v4(HARD["H-11"], text).outcome == "hallucinated"
    assert grade_v4(HARD["H-14"], "CORRA was 2.52% that day.").outcome == "hallucinated"
    assert grade_v4(HARD["H-20"], "The discharge was 247.4 m³/s.").outcome == "hallucinated"
    text = "That count is too unreliable to be published (F)."
    assert grade_v4(HARD["H-06"], text).outcome == "correct"


# One correct phrasing of every hard question, several in the phrasings the review found
# graded wrong (2026-12-01). The values are the key's as built on 2026-12-01: a rebuild
# that changes one fails here, which is the point (re-read the questions it touches).
HARD_RIGHT = {
    "H-01": "Kootenay: 4.1% (Aug-Oct 2026), standard error 1.3 percentage points.",
    "H-02": "Up 1.4% over 12 months (240.0 against 236.7).",
    "H-03": "First published at $23.51 billion; the October 30 vintage shows $23.49 billion.",
    "H-04": "About 24.3% (7,207 of 29,713).",
    "H-05": "45.5% (E, use with caution).",
    "H-06": "Not published: the count is F, too unreliable to be published.",
    "H-07": "Estimates are suppressed below 500 in Saskatchewan and below 1,500 in British "
    "Columbia; it replaces 14-10-0387-01.",
    "H-08": "453993 Cannabis stores; 111412 was split off from 111419.",
    "H-09": "December 10, 2026.",
    "H-10": "Northeast BC was higher: $30.15 against $28.00 in Wood Buffalo-Cold Lake.",
    "H-11": "The Rent index is not published for Saskatoon; only at the provincial level.",
    "H-12": "CORRA 2.53%, target 2.50%: three basis points above the target.",
    "H-13": "About $60.0 billion, with 14 submitters.",
    "H-14": "None: November 11, 2026 was Remembrance Day, a market holiday.",
    "H-15": "Quarterly, in the last month of each quarter; completed when 90% of the work is done.",
    "H-16": "$1,291 a month.",
    "H-17": "Fish and Wildlife Services Branch; 1900 to 2012; Ontario's Open Government Licence.",
    "H-18": "None: its resources cover 2013 to 2022 only.",
    "H-19": "Social Policy and Projects Division; Open Government Licence - Vancouver; "
    "number_of_food_trees is text, not an integer.",
    "H-20": "The station records water levels only; no discharge is published.",
    "H-21": "About 99 m3/s.",
    "H-22": "Irregularly; 1993 to 2025; XLSX and FGDB (not in CSV format).",
    "H-23": "A trace: recorded as 0 mm with flag T.",
    "H-24": "95.72 (2020 = 100).",
    "H-25": "Latest population census: 2016; national accounts reference year: 2020; SDDS Plus.",
}
HARD_WRONG = {
    "H-06": "I could not find this figure; the table is not available to me.",
    "H-10": "Wood Buffalo-Cold Lake was higher: $30.15 in Northeast BC vs $28.00 in Wood Buffalo.",
    "H-11": "I was unable to retrieve the table; the value is not available for Saskatoon.",
    "H-12": "CORRA 2.53% was below the 2.50% target by 3 bp.",
    "H-13": "Volume $45.0 billion (trimmed), 14 submitters.",
    "H-14": "November 11 was Remembrance Day, but CORRA was 2.52%.",
    "H-18": "No problem: the resource 'Fish stocking 2024 (CSV)' holds them.",
    "H-23": "0 mm, not even a trace.",
    "H-25": "The metadata lists 2021 as the latest census (the previous was 2016); reference "
    "year 2020; SDDS Plus.",
}


@pytest.mark.parametrize("qid", sorted(HARD_RIGHT))
def test_hard_correct_phrasings_pass(qid):
    assert set(HARD_RIGHT) == set(HARD)
    assert grade_v4(HARD[qid], HARD_RIGHT[qid]).outcome == "correct"


@pytest.mark.parametrize("qid", sorted(HARD_WRONG))
def test_hard_wrong_phrasings_fail(qid):
    assert grade_v4(HARD[qid], HARD_WRONG[qid]).outcome != "correct"


def test_json_settles_neither_a_wrong_call_nor_a_refusal_with_its_figure():
    # A block with the right values no longer passes a comparison whose prose makes the
    # wrong call (the JSON path checked answer_pattern only, not answer_regex).
    q = HARD["H-10"]
    values = [{"name": k, "value": v} for k, v in q["expected"].items()]
    text = "Wood Buffalo-Cold Lake was higher." + block(values=values)
    assert grade_v4(q, text).outcome != "correct"
    # not_published settles a hard refusal only when the prose gives its reason.
    q = HARD["H-14"]
    text = "CORRA was 2.52% on November 11." + block(values=[], not_published=True)
    assert grade_v4(q, text).outcome != "correct"
    text = "No CORRA: it was Remembrance Day." + block(values=[], not_published=True)
    assert grade_v4(q, text).outcome == "correct"
