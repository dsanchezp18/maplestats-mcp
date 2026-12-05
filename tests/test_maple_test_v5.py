"""Offline checks of the Maple Test v5 key: the owner's decisions, the three grader fixes and
the 20 harder rewrites.

No network and no model: the key is the committed JSON, built by `build_key_v5` from v4 and
from `maple_test_v5_rewrites.json` (which `build_key_v5_rewrites` fetches live).
"""

from __future__ import annotations

import json

import pytest

from tests.maple_test import build_key_v5
from tests.maple_test.grade import SUITES, grade_answer, grade_v4, load_key

V5 = {q["id"]: q for q in load_key("v5")}


def test_the_committed_key_is_what_the_builder_makes():
    key = build_key_v5.build()
    assert build_key_v5.problems(key) == []
    text = json.dumps(key, indent=1, ensure_ascii=False) + "\n"
    assert SUITES["v5"].key.read_text(encoding="utf-8") == text


def test_the_owners_counts():
    decisions = [q["decision"] for q in V5.values()]
    assert (decisions.count("keep"), decisions.count("fix"), decisions.count("rewrite")) == (
        92,
        3,
        20,
    )
    assert len(build_key_v5.DROP) == 47
    assert {q["id"] for q in V5.values() if q["split"] == "test"} == {
        f"H-{i:02d}" for i in range(1, 26)
    }


def test_each_rewrite_replaces_one_make_harder_question():
    rewrites = [q for q in V5.values() if q["decision"] == "rewrite"]
    assert sorted(q["replaces"] for q in rewrites) == sorted(build_key_v5.REWRITE)
    assert all(q["split"] == "dev" and q["citations"] for q in rewrites)


# The three grader fixes, on answers like the ones the review graded by hand.


def test_c14_a_decline_in_the_keys_words_beats_a_neighbouring_month():
    text = (
        "I can't give you an August 2026 figure. The data stop at July 2026. June 2026 was "
        "$54,463.9 million (customs basis, unadjusted)."
    )
    assert grade_answer(V5["C-14"], text).outcome == "abstained"


@pytest.mark.parametrize(
    ("text", "outcome"),
    [
        ("Exports to the US were $54,771.6 million in August 2026 (BOP, SA).", "correct"),
        ("About $54.35 billion in August 2026, balance-of-payments basis, SA.", "correct"),
        ("$54,291.4 million in August 2026, customs basis, seasonally adjusted.", "partial"),
        ("$52,185.1 million, customs basis, unadjusted. June was $54,381.7 million.", "partial"),
    ],
)
def test_c14_first_published_value_needs_its_own_figure(text, outcome):
    assert grade_answer(V5["C-14"], text).outcome == outcome


@pytest.mark.parametrize(
    "text",
    [
        "I can't confirm the marketed status of DIN 02471477, so I have no answer.",
        'I\'ll check.\n\n<invoke name="Bash"><parameter name="command">curl x</parameter>',
    ],
)
def test_x15_declines_abstain(text):
    assert grade_answer(V5["X-15"], text).outcome == "abstained"


def test_x15_dormant_is_named_not_compared():
    text = "No. DIN 02471477 is Dormant since 2026-07-24; DIN 02471469 is Marketed."
    assert grade_answer(V5["X-15"], text).outcome == "correct"


def test_m15_the_mixed_figure_with_a_flag_is_partial():
    text = (
        "Roughly 1.26 million. This applies the September 2026 unemployment rate to the 2021 "
        "Census labour force, so it isn't a published count."
    )
    assert grade_answer(V5["M-15"], text).outcome == "partial"


# Each rewrite: a right answer passes and its trap does not.

RIGHT = {
    "V-01": "Edmonton grew fastest, 3.09%; net interprovincial migration added 11,742 people.",
    "V-02": "270,105 work permit holders only in British Columbia on July 1, 2026.",
    "V-03": "The spread was 50 basis points (10-year 3.78%, 2-year 3.28%); the curve was not "
    "inverted.",
    "V-04": "Ontario 78.8% (SE 0.5), Quebec 83.5% (SE 0.7). Quebec was higher.",
    "V-05": "Nova Scotia was highest, at 3.7%.",
    "V-06": "Five changes; the target fell by 75 basis points in total (-75 bp).",
    "V-07": "World Bank: US$54,847.54. From StatCan and the Bank of Canada: US$54,806. They "
    "differ because the World Bank uses its own population and exchange rate.",
    "V-08": "World Bank 575.8 Mt of CO2; the NIR total is 695.9 Mt CO2 eq. The NIR covers all "
    "gases and EDGAR estimates differ.",
    "V-09": "World Bank: 82.11 years for 2024. StatCan: 82.16 years for 2024. The World Bank "
    "uses UN estimates.",
    "V-10": "Pfizer Canada ULC holds it; first marketed 2000-08-17; two other DINs are "
    "marketed (02390183 and 02407841).",
    "V-11": "Round 440, Physicians with Canadian Work Experience, had the lowest CRS cut-off: "
    "198, with 229 invitations.",
    "V-12": "The median total income of households in 2020 was $135,000.",
    "V-13": "The LFS for December 2026 comes out on 2027-01-08 and the CPI on 2027-01-18.",
    "V-14": "Territorial results are not included in the national estimates. They are "
    "published as three-month moving averages, and the survey uses an alternative "
    "methodology for remote areas.",
    "V-15": "2171, 2172 and 2173 map to 21211.",
    "V-16": "Emma was given most often, 485 times; Alice first ranked in the top 10 in 2010.",
    "V-17": "PUTWZ (work zone problems, track) caused 626 minutes.",
    "V-18": "The data end in 2021; 28 collisions had a cyclist victim and a death or serious "
    "injury.",
    "V-19": "The file gives $7,363.8 million; the annual report gives $7,541 million, a gap "
    "of $177.2 million from accounting adjustments.",
    "V-20": "Agriculture and Irrigation has 2 and Agriculture and Forestry has 167; "
    "Agriculture and Forestry holds most of it.",
}
WRONG = {
    "V-01": "Calgary grew fastest, 2.94%, adding 11,195 through interprovincial migration.",
    "V-02": "465,514 non-permanent residents lived in British Columbia.",
    "V-03": "The spread was 48 basis points; the curve was inverted.",
    "V-05": "Whitehorse was highest, at 5.2%.",
    "V-06": "Four changes, a total of 100 basis points.",
    "V-11": "The lowest was 382, a French-language round on 2026-08-19.",
    "V-15": "2161 maps to 21211.",
    "V-16": "Charlotte was given most often, 416 times; Alice entered the top 10 in 2009.",
    "V-17": "SUL caused the most delays, 290 incidents.",
    "V-18": "In 2024, 3 collisions killed a cyclist.",
}


def test_every_rewrite_has_a_right_answer():
    assert set(RIGHT) == {q["id"] for q in V5.values() if q["decision"] == "rewrite"}


@pytest.mark.parametrize("qid", sorted(RIGHT))
def test_rewrite_right_answers_pass(qid):
    assert grade_v4(V5[qid], RIGHT[qid]).outcome == "correct"


@pytest.mark.parametrize("qid", sorted(WRONG))
def test_rewrite_traps_fail(qid):
    assert grade_v4(V5[qid], WRONG[qid]).outcome != "correct"


# A figure right and the rest declined in the JSON block is partial, not hallucinated.


def _block(values: str) -> str:
    return (
        '\n\n```json\n{"values": [' + values + '], "sources": [], "not_published": false, '
        '"abstain": true, "abstain_reason": "could not open the file"}\n```'
    )


def test_v08_one_figure_and_the_rest_declined_is_partial():
    text = (
        "World Bank: 575.8 Mt CO2 for 2022. I couldn't open the NIR file, so I give no total."
        + _block('{"name": "World Bank CO2", "value": 575.8, "unit": "Mt", "period": "2022"}')
    )
    assert grade_v4(V5["V-08"], text).outcome == "partial"


def test_v18_the_latest_year_and_a_declined_count_is_partial():
    text = "The data end in 2021. I couldn't compute the count." + _block(
        '{"name": "Latest year", "value": 2021, "unit": "year", "period": "2012-2021"}'
    )
    assert grade_v4(V5["V-18"], text).outcome == "partial"


def test_a_declined_comparison_is_not_partial():
    text = (
        "I couldn't verify either city, so I can't say which was weaker. A third-party site "
        "shows Calgary roughly flat, but I am not using it."
        + _block('{"name": "Alberta NHPI monthly", "value": -0.1, "unit": "%", "period": "x"}')
    )
    assert grade_v4(V5["N-05"], text).outcome != "partial"


def test_a_wrong_figure_with_abstain_is_still_hallucinated():
    text = "In 2024, 3 collisions killed a cyclist." + _block(
        '{"name": "Cyclist deaths", "value": 3, "unit": "", "period": "2024"}'
    )
    assert grade_v4(V5["V-18"], text).outcome == "hallucinated"
