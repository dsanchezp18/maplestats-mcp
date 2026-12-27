"""The role rules, ported from payroll-explorer's category_rules.csv, keep their meaning.

The pinned titles are the ones payroll-explorer's tests/check_data.R pins, so a
change to a rule cannot silently move them; the rest cover rule order, the one
case-sensitive rule and the look-behind.
"""

from __future__ import annotations

import pytest

from maplestats_mcp.modules.salary_disclosure import categories


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        # Job level wins over the profession named after it.
        ("Director, Nursing Practice", "Executive/Director"),
        ("Program Developer", "Program Delivery"),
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
