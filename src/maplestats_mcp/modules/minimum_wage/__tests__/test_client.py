"""Rows below are copied from ESDC's files as read on 2026-12-24, oddities included."""

from __future__ import annotations

import csv
from datetime import date

import pytest

from maplestats_mcp.modules.minimum_wage import client, constants
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError

EN = """jurisdiction,effective_date,wage,note
Federal,1996-07-17,,"Then-current provincial/territorial rates adopted as the federal rate on July 17, 1996."
Federal,2026-04-01,$18.15,
Alberta,1965-01-01,$0.95,"Non-Urban areas. (Existing rate as of January 1, 1965)"
Alberta,1965-01-01,$1.00,"Urban centres over 5,000 population. (Existing rate as of January 1, 1965.)"
Alberta,2018-10-01,$15.00,
Alberta,2019-06-26,$15.00,
British Columbia,2024-06-01,$17.40,
British Columbia,2026-06-01,$17.85,
British Columbia,2026-06-01,$18.25,
Prince Edward Island,2026-10-01,$17.30,
Prince Edward Island,2027-04-01,$17.60,
"""
FR = """jurisdiction,effective_date,wage,note
Fédéral,2026-04-01,"18,15\u00a0$",
Québec,1998-10-01,"6,90\u00a0$",
Québec,2001-02-01,"7,00\u00a0$",
Île-du-Prince-Édouard,2026-10-01,"17,30\u00a0$",
"""


def _records(text: str) -> list[dict]:
    return [{"_id": i, **row} for i, row in enumerate(csv.DictReader(text.splitlines()), 1)]


def _table(language: str) -> str:
    return f"{constants.DATASTORE_SEARCH}?resource_id={language}-id&limit={constants.MAX_ROWS}"


@pytest.fixture(autouse=True)
def upstream(httpx_mock, monkeypatch):
    monkeypatch.setattr(client, "_today", lambda: date(2026, 12, 24))
    resources = [
        {
            "id": f"{x}-id",
            "language": [x],
            "format": "CSV",
            "url": f"https://open.canada.ca/{x}.csv",
        }
        for x in ("en", "fr")
    ]
    httpx_mock.add_response(
        url=f"{constants.CKAN_PACKAGE_SHOW}?id={constants.DATASET_ID}",
        json={"result": {"resources": resources}},
        is_optional=True,
        is_reusable=True,
    )
    for language, text in (("en", EN), ("fr", FR)):
        records = _records(text)
        httpx_mock.add_response(
            url=_table(language),
            json={"result": {"records": records, "total": len(records)}},
            is_optional=True,
        )
    return httpx_mock


async def test_with_no_date_the_rates_are_today_s():
    result = await client.get_rates()
    assert result.on_date == date(2026, 12, 24)
    assert [(r.code, r.wage) for r in result.rates] == [
        ("CA", 18.15),
        ("PE", 17.3),
        ("AB", 15.0),
        ("BC", 18.25),
    ]
    assert all(r.in_force for r in result.rates)
    assert result.rates[1].until == date(2027, 3, 31)
    assert any("federally regulated" in note for note in result.notes)


async def test_a_misdated_rate_moves_to_the_day_it_took_effect():
    # The file has B.C.'s 17.85 on 2026-06-01 next to 18.25; it started on 2025-06-01.
    now = await client.get_rates(["BC"])
    assert [(r.wage, r.conflicting, r.source_url) for r in now.rates] == [(18.25, False, None)]
    assert now.notes == []
    before = await client.get_rates(["BC"], date(2025, 12, 1))
    (rate,) = before.rates
    assert (rate.wage, rate.effective_date) == (17.85, date(2025, 6, 1))
    assert rate.until == date(2026, 5, 31)
    assert rate.source_url and "gov.bc.ca" in rate.source_url
    assert "misdates them: BC 2025-06-01" in before.notes[0]
    earlier = await client.get_rates(["BC"], date(2025, 5, 31))
    assert [r.wage for r in earlier.rates] == [17.4]


def _row(code: str, day: str, wage: float) -> dict:
    return {
        "code": code,
        "jurisdiction": constants.JURISDICTIONS[code][0],
        "effective_date": date.fromisoformat(day),
        "wage": wage,
        "applies_to": None,
    }


def test_a_missing_rate_is_added_and_ends_the_one_before():
    rows = [_row("SK", "2022-10-01", 13.0), _row("SK", "2024-10-01", 15.0)]
    rows.append(_row("SK", "2025-10-01", 15.35))
    rates = client._with_ends(client.correct_rates(rows), date(2026, 12, 24))
    assert [(str(r.effective_date), r.wage, r.in_force) for r in rates] == [
        ("2022-10-01", 13.0, False),
        ("2023-10-01", 14.0, False),
        ("2024-10-01", 15.0, False),
        ("2025-10-01", 15.35, False),
        ("2026-10-01", 15.7, True),
    ]
    assert rates[3].until == date(2026, 9, 30)


def test_the_file_wins_once_it_has_the_date():
    rows = [_row("SK", "2023-10-01", 14.0), _row("SK", "2026-10-01", 15.7)]
    assert client.correct_rates(rows) == rows
    fixed = [_row("BC", "2025-06-01", 17.85), _row("BC", "2026-06-01", 18.25)]
    assert client.correct_rates(fixed) == fixed


def _grouped(code: str, rows: list[tuple[str, float, str | None]]) -> list:
    records = [_row(code, day, wage) | {"applies_to": note} for day, wage, note in rows]
    return client._with_ends(records, date(2026, 12, 24))


def _on(rates: list, day: str) -> list[float]:
    asked = date.fromisoformat(day)
    return [
        r.wage for r in rates if r.effective_date <= asked and (r.until is None or asked <= r.until)
    ]


@pytest.mark.parametrize(("men", "women"), [("Men.", "Women."), ("Hommes.", "Femmes.")])
def test_a_rate_ends_only_when_its_own_group_s_changes(men, women):
    # Prince Edward Island's rows, 1966 to 1974, in both files.
    rates = _grouped(
        "PE",
        [
            ("1966-04-16", 1.10, men),
            ("1968-07-01", 0.80, women),
            ("1969-01-01", 0.85, women),
            ("1969-07-01", 0.95, women),
            ("1969-09-01", 1.25, men),
            ("1972-07-01", 1.10, women),
            ("1973-07-01", 1.30, women),
            ("1973-07-01", 1.40, men),
            ("1974-01-01", 1.65, None),
        ],
    )
    assert _on(rates, "1969-08-01") == [1.10, 0.95]
    assert _on(rates, "1970-01-01") == [0.95, 1.25]
    assert rates[0].until == date(1969, 8, 31)
    assert _on(rates, "1974-01-01") == [1.65]


def test_a_zone_s_new_rate_leaves_the_other_zones_alone():
    rates = _grouped(
        "ON",
        [
            ("1965-01-01", 0.90, "Northern Ontario Zone. Existing rate as of January 1, 1965."),
            ("1965-01-01", 0.95, "Women. Southern Ontario Zone."),
            ("1965-01-01", 1.00, "Men. Southern Ontario Zone."),
            ("1965-03-30", 1.00, "Women. Southern Ontario Zone"),
            ("1965-12-27", 1.00, "Northern Ontario Zone."),
            ("1969-01-01", 1.30, None),
        ],
    )
    assert _on(rates, "1965-06-01") == [0.90, 1.00, 1.00]
    assert [r.applies_to for r in rates if r.until == date(1968, 12, 31)] == [
        "Men. Southern Ontario Zone.",
        "Women. Southern Ontario Zone",
        "Northern Ontario Zone.",
    ]
    assert _on(rates, "1969-01-01") == [1.30]
    # A note on age or on "all regions" does not make a separate group.
    alberta = _grouped(
        "AB",
        [
            ("1965-01-01", 0.95, "Non-Urban areas. (Existing rate as of January 1, 1965)"),
            ("1965-01-01", 1.00, "Urban centres over 5,000 population."),
            ("1966-07-01", 1.00, "Applicable in all regions of the province."),
            ("1967-08-01", 1.15, "Employees 16 years of age or older."),
        ],
    )
    assert _on(alberta, "1966-01-01") == [0.95, 1.00]
    assert _on(alberta, "1967-01-01") == [1.00]
    assert _on(alberta, "1968-01-01") == [1.15]


async def test_a_lone_group_rate_says_the_others_are_not_in_the_file(monkeypatch):
    # The Northwest Territories, 1991 to 2003: only the rate far from the highways is given.
    remote = "Employees 16 years of age or older in areas distant from the highway system"
    rows = [
        _row("NT", "1986-04-01", 5.0),
        _row("NT", "1991-04-01", 7.0) | {"applies_to": remote},
        _row("NT", "2003-12-28", 8.25),
    ]

    async def load(lang):
        return rows, "https://open.canada.ca/en.csv", False

    monkeypatch.setattr(client, "_load", load)
    result = await client.get_rates(["NT"], date(1995, 1, 1))
    assert [r.wage for r in result.rates] == [7.0]
    assert "only this group's rate" in result.notes[0]
    assert (await client.get_rates(["NT"], date(1990, 1, 1))).notes == []


async def test_two_rates_for_one_date_are_both_given_and_marked(monkeypatch):
    # As the file is, without the correction: what a new pair would look like.
    monkeypatch.setattr(constants, "CORRECTIONS", ())
    result = await client.get_rates(["BC"])
    assert [r.wage for r in result.rates] == [17.85, 18.25]
    assert [r.conflicting for r in result.rates] == [True, True]
    (note,) = result.notes
    assert "$17.85 and $18.25 for the same date" in note
    before = await client.get_rates(["BC"], date(2025, 12, 1))
    assert [r.wage for r in before.rates] == [17.4]
    assert "may have ended before 2026-05-31" in before.notes[0]


async def test_rates_told_apart_by_their_note_do_not_conflict():
    result = await client.get_rates(["alberta"], date(1965, 6, 1))
    assert [(r.wage, r.conflicting) for r in result.rates] == [(0.95, False), (1.0, False)]
    assert result.rates[1].applies_to and result.rates[1].applies_to.startswith("Urban centres")
    assert result.notes == []


async def test_changes_between_dates_include_announced_ones():
    result = await client.get_rates(start_date=date(2026, 10, 1), end_date=date(2028, 1, 1))
    assert [(r.code, r.wage, r.in_force) for r in result.rates] == [
        ("PE", 17.3, True),
        ("PE", 17.6, False),
    ]


async def test_a_rate_with_no_figure_is_null():
    result = await client.get_rates(["federal"], date(2000, 1, 1))
    assert result.rates[0].wage is None
    assert result.rates[0].applies_to


async def test_french_file_and_names():
    result = await client.get_rates(["quebec"], date(2000, 1, 1), lang="fr")
    assert [(r.jurisdiction, r.wage) for r in result.rates] == [("Québec", 6.9)]
    assert "Licence du gouvernement ouvert" in (result.provenance.licence or "")


async def test_a_long_answer_says_it_was_cut():
    result = await client.get_rates(start_date=date(1965, 1, 1), limit=2)
    assert len(result.rates) == 2 and result.rates_matched == 12
    assert "First 2 of 12" in (result.provenance.limits or "")


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"jurisdictions": ["Texas"]}, "not a province"),
        ({"on_date": date(2020, 1, 1), "end_date": date(2021, 1, 1)}, "not both"),
        ({"start_date": date(2021, 1, 1), "end_date": date(2020, 1, 1)}, "is after"),
        ({"limit": 0}, "limit must be"),
    ],
)
async def test_bad_arguments(arguments, message):
    with pytest.raises(InvalidInput, match=message):
        await client.get_rates(**arguments)


async def test_before_the_file_starts():
    with pytest.raises(NotFound, match="starts on 1965-01-01"):
        await client.get_rates(on_date=date(1950, 1, 1))


@pytest.mark.parametrize(
    "text",
    [
        "province,date,rate\nAlberta,2020-01-01,$15\n",
        "jurisdiction,effective_date,wage,note\nAlberta,June 2020,$15.00,\n",
        "jurisdiction,effective_date,wage,note\nAlberta,2020-01-01,fifteen,\n",
        "jurisdiction,effective_date,wage,note\nAtlantis,2020-01-01,$15.00,\n",
        "",
    ],
)
def test_a_changed_file_is_an_error_not_a_guess(text):
    with pytest.raises(UpstreamError, match="changed"):
        client.parse_rates(_records(text), "en")
