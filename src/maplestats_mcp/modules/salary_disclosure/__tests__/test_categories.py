"""The role rules, ported from payroll-explorer's category_rules.csv, keep their meaning.

The pinned titles are the ones payroll-explorer's tests/check_data.R pins, so a
change to a rule cannot silently move them; the rest cover rule order, the one
case-sensitive rule and the look-behind.
"""

from __future__ import annotations

import pytest

from maplestats_mcp.modules.salary_disclosure import categories

PINNED = {
    "Crown Counsel": "Legal & Tribunals",
    "Vice-Chair": "Legal & Tribunals",
    "Registered Nurse": "Nurse",
    "TeleNurse": "Nurse",
    "Full Stack Developer": "Software Development & IT",
    "Senior Program Developer": "Program Delivery",
    "Senior Policy Analyst": "Policy/Advisory",
    "Correctional Supervisor": "Manager/Supervisor",
    "Conservation Officer": "Corrections & Custody",
    "Planning Forester": "Forester/Natural Resources",
    "Public Ed and Online Comm Off": "Uncategorized",
    "Sr. Advisor, Modern. Advisory": "Policy/Advisory",
    "ED, Indigenous Relations": "Executive/Director",
}


@pytest.mark.parametrize(("title", "expected"), PINNED.items())
def test_titles_pinned_by_the_reference_checks(title, expected):
    assert categories.classify(title) == expected


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        # Job level wins over the profession named after it.
        ("Director, Nursing Practice", "Executive/Director"),
        ("Mgr, Business Process Mgmt", "Manager/Supervisor"),
        ("Dir, School District Fin Rpt", "Executive/Director"),
        # \bED\b is the one case-sensitive rule: "Ed" (education) is not an executive.
        ("ED Carbon Neutral Govt & Outre", "Executive/Director"),
        ("Public Ed Officer", "Uncategorized"),
        # The look-behind keeps "Program Developer" out of IT.
        ("Application Developer", "Software Development & IT"),
        ("Program Developer", "Program Delivery"),
        ("Vice–Chair", "Legal & Tribunals"),  # en dash, as FYE2015 writes it
        ("Member", "Legal & Tribunals"),
        ("Board Member", "Uncategorized"),
        ("Project Assessment Officer", "Regulatory & Licensing"),
        ("Senior Economist", "Economics"),
        ("", "Uncategorized"),
    ],
)
def test_rule_order_case_and_lookbehind(title, expected):
    assert categories.classify(title) == expected


def test_every_rule_names_a_listed_category_and_every_category_has_a_french_label():
    assert {category for category, _ in categories.RULES} | {"Uncategorized"} == set(
        categories.CATEGORIES
    )
    assert set(categories.LABELS_FR) == set(categories.CATEGORIES)
    assert len(categories.RULES) == 41
    assert categories.label("Nurse", "fr") == "Infirmières et infirmiers"
    assert categories.label("Nurse", "en") == "Nurse"
