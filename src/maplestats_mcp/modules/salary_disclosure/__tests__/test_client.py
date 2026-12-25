"""Tests over rows cut from the real BC files (fixtures/, cut 2026-12-11).

Each fixture keeps the published bytes of its year: the title block, the header,
the first rows, one row with an en dash where the year has one, and the last
lines (CRLF line ends, Windows-1252 except FYE2025's UTF-8 with a BOM).
package_show.json is the live package with the resources of those years only.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import httpx
import pytest

from maplestats_mcp.modules.salary_disclosure import client, constants, parsers
from maplestats_mcp.modules.salary_disclosure.tools import (
    salary_list_disclosures,
    salary_search,
    salary_summarize,
)
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError

FIXTURES = Path(__file__).parent / "fixtures"
PACKAGE = json.loads((FIXTURES / "package_show.json").read_text(encoding="utf-8"))
YEARS = (2007, 2008, 2010, 2011, 2014, 2015, 2017, 2025, 2026)
PACKAGE_URL = re.compile(r"https://catalogue\.data\.gov\.bc\.ca/api/3/action/package_show\?id=.*")


def _body(year: int) -> bytes:
    return (FIXTURES / f"bc_fye{year}.csv").read_bytes()


def _url(year: int) -> str:
    for resource in PACKAGE["result"]["resources"]:
        if f"FYE {year}" in resource["name"]:
            return resource["url"]
    raise KeyError(year)


@pytest.fixture(autouse=True)
def _fresh_counts():
    client.clear_row_counts()
    yield
    client.clear_row_counts()


def _serve(httpx_mock, package: dict | None = None, years=YEARS) -> None:
    httpx_mock.add_response(url=PACKAGE_URL, json=package or PACKAGE, is_optional=True)
    for year in years:
        httpx_mock.add_response(
            url=_url(year),
            content=_body(year),
            headers={"content-type": "text/csv"},
            is_optional=True,
        )


# --- the parser, year by year ----------------------------------------------------------


def test_fye2007_and_2008_have_names_and_amounts_only():
    t2007 = parsers.parse_bc(_body(2007), 2007)
    assert not t2007.has_titles
    assert set(t2007.titles) == {""}
    assert set(t2007.categories) == {client.categories.CATEGORIES.index("Uncategorized")}
    # " 88,822 " inside quotes, with spaces.
    assert t2007.names[0] == "Aaron,Ian H"
    assert t2007.amounts[0] == 88822.0
    # FYE2008 splits the payment into eight more columns; the first Amount is the total.
    t2008 = parsers.parse_bc(_body(2008), 2008)
    assert not t2008.has_titles
    assert t2008.names[0] == "Zweck Von Zweckenburg,Elizabeth M E"
    assert t2008.amounts[0] == 84266.0


def test_fye2010_drops_the_unnamed_grand_total_row():
    table = parsers.parse_bc(_body(2010), 2010)
    assert table.rows_dropped == 1
    assert max(table.amounts) < 1_000_000


def test_fye2011_names_lose_the_space_after_the_comma_and_show_it_again():
    table = parsers.parse_bc(_body(2011), 2011)
    assert "ZWACK,SHANE" in table.names
    assert parsers.display_name("ZWACK,SHANE") == "ZWACK, SHANE"
    assert parsers.normalize_name("Smith,  Jo, Ann") == "Smith,Jo, Ann"


def test_fye2014_trailing_empty_columns_and_fye2017_without_a_title_block():
    t2014 = parsers.parse_bc(_body(2014), 2014)
    assert t2014.has_titles and t2014.names[0] == "Aaron,Ian Howard"
    assert t2014.titles[0] == "Dir, School District Fin Rpt"
    assert t2014.amounts[0] == 99102.0
    t2017 = parsers.parse_bc(_body(2017), 2017)
    assert t2017.has_titles
    assert t2017.amounts[-1] == 75192.0  # unquoted, no comma


def test_encoding_follows_the_bom():
    t2025 = parsers.parse_bc(_body(2025), 2025)
    t2026 = parsers.parse_bc(_body(2026), 2026)
    assert t2025.encoding == "utf-8" and t2026.encoding == "windows-1252"
    for table in (t2025, t2026):
        assert any("–" in title for title in table.titles), table.fiscal_year
        assert not any(bad in " ".join(table.titles) for bad in ("â€", "Ã", "�"))
    assert t2025.names[0] == "Aaftink,Erica M"  # the BOM is not part of the header or a name


def test_fye2015_title_without_a_year_is_accepted_and_a_wrong_year_is_refused():
    assert len(parsers.parse_bc(_body(2015), 2015)) == 10
    with pytest.raises(parsers.LayoutError, match="title says fiscal year 2026"):
        parsers.parse_bc(_body(2026), 2025)
    with pytest.raises(parsers.LayoutError, match="no header"):
        parsers.parse_bc(b"Other Employees\r\nnothing here\r\n", 2020)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(" 88,822 ", 88822.0), ("$84,265.63 ", 84265.63), ("75192", 75192.0), ("n/a", None)],
)
def test_amounts_are_the_first_number(raw, expected):
    assert parsers.parse_amount(raw) == expected


# --- catalogue -------------------------------------------------------------------------


def test_fiscal_year_comes_from_the_resource_name_then_the_file_name():
    package = {
        "resources": [
            {
                "id": "a",
                "name": "FYE 2024 - Employees",
                "url": "https://x/fye24-other.csv",
                "format": "csv",
            },
            {
                "id": "b",
                "name": "Salaries",
                "url": "https://x/fye-2016-employees.csv",
                "format": "CSV",
            },
            {
                "id": "c",
                "name": "Salaries",
                "url": "https://x/fye19-other-employees.csv",
                "format": "csv",
            },
            {
                "id": "d",
                "name": "Data dictionary",
                "url": "https://x/dictionary.pdf",
                "format": "pdf",
            },
            {"id": "e", "name": "Readme", "url": "https://x/readme.csv", "format": "csv"},
        ]
    }
    assert [(f.fiscal_year, f.resource_id) for f in client.year_files(package)] == [
        (2016, "b"),
        (2019, "c"),
        (2024, "a"),
    ]


async def test_list_shows_every_year_with_row_counts_once_read(httpx_mock):
    _serve(httpx_mock)
    listed = await salary_list_disclosures(jurisdiction="bc")
    bc = listed.jurisdictions[0]
    assert [y.fiscal_year for y in bc.years] == list(YEARS)
    assert bc.first_fiscal_year == 2007 and bc.latest_fiscal_year == 2026
    assert bc.threshold == 75_000
    assert all(y.row_count is None for y in bc.years)
    assert [y.has_position_titles for y in bc.years[:3]] == [False, False, True]
    first = bc.years[0]
    assert str(first.period_start) == "2006-04-01" and str(first.period_end) == "2007-03-31"
    assert "Open Government Licence - British Columbia" in (listed.provenance.licence or "")
    assert listed.provenance.commercial_use == "allowed"
    assert "Uncategorized" in listed.inferred_categories

    await salary_search(fiscal_year=2026)
    again = await salary_list_disclosures(jurisdiction="bc", lang="fr")
    counts = {y.fiscal_year: y.row_count for y in again.jurisdictions[0].years}
    assert counts[2026] == 10 and counts[2025] is None
    assert again.jurisdictions[0].name == "Colombie-Britannique"
    assert "Colombie-Britannique" in (again.provenance.licence or "")


async def test_a_file_off_the_catalogue_host_is_an_upstream_error(httpx_mock):
    package = copy.deepcopy(PACKAGE)
    for resource in package["result"]["resources"]:
        resource["url"] = resource["url"].replace("catalogue.data.gov.bc.ca", "evil.example")
    httpx_mock.add_response(url=PACKAGE_URL, json=package)
    with pytest.raises(UpstreamError, match="evil.example"):
        await salary_search(fiscal_year=2026)


async def test_a_file_whose_title_names_another_year_is_an_upstream_error(httpx_mock):
    httpx_mock.add_response(url=PACKAGE_URL, json=PACKAGE)
    httpx_mock.add_response(url=_url(2025), content=_body(2026))
    with pytest.raises(UpstreamError, match="not laid out as a salary schedule"):
        await salary_search(fiscal_year=2025)


async def test_a_package_with_no_year_files_is_an_upstream_error(httpx_mock):
    httpx_mock.add_response(url=PACKAGE_URL, json={"success": True, "result": {"resources": []}})
    with pytest.raises(UpstreamError, match="no fiscal-year CSV files"):
        await salary_summarize()


# --- search ----------------------------------------------------------------------------


async def test_search_by_name_words_in_any_order_across_years(httpx_mock):
    _serve(httpx_mock)
    result = await salary_search(name="sheena zyp", sort="fiscal_year_asc", include_names=True)
    assert [(r.fiscal_year, r.name, r.amount) for r in result.rows] == [
        (2025, "Zyp, Sheena", 203453.0),
        (2026, "Zyp, Sheena", 203503.0),
    ]
    assert result.rows[0].inferred_category == "Executive/Director"
    assert result.fiscal_years == list(YEARS)
    assert result.filters == {"name": "sheena zyp"}
    # Capitals and the space after the comma in FYE2011 do not matter.
    upper = await salary_search(name="Zwack Shane", fiscal_year=2011, include_names=True)
    assert [r.name for r in upper.rows] == ["ZWACK, SHANE"]


async def test_search_filters_sort_and_pages(httpx_mock):
    _serve(httpx_mock)
    every = await salary_search(fiscal_year=2026, limit=100, include_names=True)
    assert every.total_matches == 10
    amounts = [r.amount for r in every.rows]
    assert amounts == sorted(amounts, reverse=True)

    page = await salary_search(fiscal_year=2026, sort="amount_asc", limit=3, offset=2)
    assert [r.amount for r in page.rows] == sorted(amounts)[2:5]
    assert page.total_matches == 10 and page.offset == 2

    ranged = await salary_search(fiscal_year=2026, min_amount=100_000, max_amount=210_000)
    assert ranged.rows and all(100_000 <= r.amount <= 210_000 for r in ranged.rows)

    titled = await salary_search(position_title="SUPERVISOR service", fiscal_year_from=2025)
    assert titled.rows and all("Supervisor, Service" in r.position_title for r in titled.rows)

    nurses = await salary_search(inferred_category="Nurse", fiscal_year_to=2011)
    assert {r.position_title for r in nurses.rows} == {"TeleNurse"}
    assert {r.fiscal_year for r in nurses.rows} == {2010, 2011}

    by_name = await salary_search(fiscal_year=2007, sort="name", limit=2, include_names=True)
    assert [r.name for r in by_name.rows] == ["Aaron, Ian H", "Abanto, Elaine Marie"]
    assert by_name.rows[0].position_title == ""


async def test_search_provenance_carries_the_caveats(httpx_mock):
    _serve(httpx_mock)
    one = await salary_search(fiscal_year=2026)
    assert one.provenance.url == _url(2026)
    assert one.provenance.source == "salary-disclosure-bc"
    caveats = " ".join(one.provenance.caveats)
    for phrase in (
        "nominal dollars",
        "never been indexed",
        "wds_",
        "inferred_category",
        "not a classification",
        "no ministry",
        "FYE2009",
        "April 1, N-1",
    ):
        assert phrase in caveats, phrase
    several = await salary_search(fiscal_year_from=2025)
    assert "package_show" in several.provenance.url
    french = await salary_search(fiscal_year=2026, lang="fr")
    assert "jamais été indexé" in " ".join(french.provenance.caveats)


@pytest.mark.parametrize(
    ("kwargs", "error", "match"),
    [
        ({"fiscal_year_from": 2020, "fiscal_year_to": 2010}, InvalidInput, "is after"),
        ({"fiscal_year": 2020, "fiscal_year_to": 2021}, InvalidInput, "not both"),
        ({"fiscal_year": 25}, InvalidInput, "fiscal year end"),
        ({"fiscal_year": 1999}, NotFound, "FYE2007 to FYE2026"),
        ({"min_amount": 200_000, "max_amount": 100_000}, InvalidInput, "is after"),
        ({"limit": 0}, InvalidInput, "limit"),
        ({"offset": -1}, InvalidInput, "offset"),
        ({"jurisdiction": "qc"}, InvalidInput, "available: bc, ab, on"),
        ({"employer": "health"}, InvalidInput, "no employer"),
        ({"inferred_category": "Astronaut"}, InvalidInput, "inferred_category"),
    ],
)
async def test_bad_arguments_are_refused(httpx_mock, kwargs, error, match):
    _serve(httpx_mock, years=())
    with pytest.raises(error, match=match):
        await client.search(**kwargs)


async def test_french_errors(httpx_mock):
    _serve(httpx_mock, years=())
    with pytest.raises(InvalidInput, match="est après"):
        await salary_search(fiscal_year_from=2020, fiscal_year_to=2010, lang="fr")


# --- summarize -------------------------------------------------------------------------


async def test_summary_by_year_is_every_year_by_default(httpx_mock):
    _serve(httpx_mock)
    summary = await salary_summarize()
    assert summary.group_by == "fiscal_year"
    assert [g.fiscal_year for g in summary.groups] == list(YEARS)
    t2026 = parsers.parse_bc(_body(2026), 2026)
    g2026 = summary.groups[-1]
    amounts = sorted(t2026.amounts)
    assert g2026.count == len(amounts) == 10
    assert g2026.median == (amounts[4] + amounts[5]) / 2
    assert g2026.max == amounts[-1] and g2026.min == amounts[0]
    assert g2026.total == pytest.approx(sum(amounts))
    assert g2026.mean == pytest.approx(sum(amounts) / 10, abs=0.01)
    assert str(g2026.period_start) == "2025-04-01"
    assert summary.total_count == sum(g.count for g in summary.groups)
    assert summary.threshold == 75_000
    assert "MapleStats" in summary.method

    # A second call is served from the parsed tables, with no new request.
    requests = len(httpx_mock.get_requests())
    again = await salary_summarize()
    assert again.provenance.cached and len(httpx_mock.get_requests()) == requests


async def test_summary_by_category_and_by_both_with_filters(httpx_mock):
    _serve(httpx_mock)
    by_category = await salary_summarize(group_by="inferred_category", fiscal_year=2026)
    counts = [g.count for g in by_category.groups]
    assert counts == sorted(counts, reverse=True)
    assert sum(counts) == 10
    assert all(g.fiscal_year is None and g.inferred_category for g in by_category.groups)

    both = await salary_summarize(
        group_by="fiscal_year_and_category",
        fiscal_year_from=2010,
        fiscal_year_to=2011,
        inferred_category="Nurse",
        lang="fr",
    )
    assert [
        (g.fiscal_year, g.inferred_category, g.category_label, g.count) for g in both.groups
    ] == [
        (2010, "Nurse", "Infirmières et infirmiers", 1),
        (2011, "Nurse", "Infirmières et infirmiers", 1),
    ]
    assert both.filters == {"inferred_category": "Nurse"}
    assert "Calculé par MapleStats" in both.method

    titled = await salary_summarize(position_title="nurse", fiscal_year_to=2008)
    assert titled.groups == [] and titled.total_count == 0


async def test_unknown_jurisdiction_for_the_list(httpx_mock):
    with pytest.raises(InvalidInput, match="Unknown jurisdiction"):
        await salary_list_disclosures(jurisdiction="zz")  # type: ignore[arg-type]


def test_the_bc_entry_reuses_the_ckan_portal():
    assert constants.BC.base_url == "https://catalogue.data.gov.bc.ca/api/3/action/"
    assert constants.BC.dataset_url.endswith(constants.BC.dataset_name)
    assert httpx.URL(_url(2026)).host in constants.BC.file_hosts


# --- names left out, salary bands ------------------------------------------------------


async def test_search_without_names_keeps_the_rows_and_refuses_a_name_filter(httpx_mock):
    _serve(httpx_mock)
    named = await salary_search(fiscal_year=2026, limit=5, include_names=True)
    anonymous = await salary_search(fiscal_year=2026, limit=5)
    assert anonymous.include_names is False and named.include_names is True
    assert all(r.name is None for r in anonymous.rows)
    assert [(r.position_title, r.amount) for r in anonymous.rows] == [
        (r.position_title, r.amount) for r in named.rows
    ]
    with pytest.raises(InvalidInput, match="include_names"):
        await salary_search(name="zyp")
    with pytest.raises(InvalidInput, match="include_names"):
        await salary_search(sort="name")


async def test_salary_bands_start_at_multiples_of_the_width(httpx_mock):
    _serve(httpx_mock)
    t2026 = parsers.parse_bc(_body(2026), 2026)
    summary = await salary_summarize(group_by="salary_band", fiscal_year=2026)
    assert summary.band_width == 10_000
    bands = [(g.band_from, g.band_to, g.count) for g in summary.groups]
    expected: dict[int, int] = {}
    for amount in t2026.amounts:
        start = int(amount // 10_000) * 10_000
        expected[start] = expected.get(start, 0) + 1
    assert bands == [(start, start + 10_000, n) for start, n in sorted(expected.items())]
    assert all(g.fiscal_year is None for g in summary.groups)
    assert sum(g.count for g in summary.groups) == summary.total_count == 10
    for g in summary.groups:
        assert g.band_from is not None and g.band_to is not None
        assert g.band_from <= g.min and g.max < g.band_to

    # Bands start at multiples of the width, not at the 75,000 threshold.
    wide = await salary_summarize(group_by="salary_band", fiscal_year=2026, band_width=100_000)
    assert wide.groups[0].band_from == 0 and wide.groups[0].band_to == 100_000

    by_year = await salary_summarize(
        group_by="fiscal_year_and_salary_band", fiscal_year_from=2025, band_width=25_000
    )
    keys = [(g.fiscal_year, g.band_from) for g in by_year.groups]
    assert keys == sorted(keys) and {k[0] for k in keys} == {2025, 2026}
    assert all((g.band_from or 0) % 25_000 == 0 for g in by_year.groups)
    assert sum(g.count for g in by_year.groups if g.fiscal_year == 2026) == 10

    plain = await salary_summarize(fiscal_year=2026)
    assert plain.band_width is None and plain.groups[0].band_from is None


@pytest.mark.parametrize("width", [999, 100_001, 0])
async def test_band_width_is_checked(httpx_mock, width):
    with pytest.raises(InvalidInput, match="band_width"):
        await salary_summarize(group_by="salary_band", band_width=width)
