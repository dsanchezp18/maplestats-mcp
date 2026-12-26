"""Alberta's salary and severance disclosure, over rows cut from the live file.

fixtures/ab_salary_disclosure.csv keeps the published header, byte-order mark
and CRLF line ends of alberta-salary-disclosure.csv (read 2026-12-11) with the
first eight rows of each year 2019-2024 and up to two rows with a severance;
ab_package_show.json is the live package.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from maplestats_mcp.modules.salary_disclosure import client, parsers
from maplestats_mcp.modules.salary_disclosure.tools import (
    salary_list_disclosures,
    salary_search,
    salary_summarize,
)
from maplestats_mcp.shared.errors import InvalidInput, UpstreamError

FIXTURES = Path(__file__).parent / "fixtures"
PACKAGE = json.loads((FIXTURES / "ab_package_show.json").read_text(encoding="utf-8"))
BODY = (FIXTURES / "ab_salary_disclosure.csv").read_bytes()
PACKAGE_URL = re.compile(r"https://open\.alberta\.ca/api/3/action/package_show\?id=.*")
FILE_URL = "https://salaries.dataservices.alberta.ca/files/alberta-salary-disclosure.csv"


@pytest.fixture(autouse=True)
def _fresh_counts():
    client.clear_row_counts()
    yield
    client.clear_row_counts()


def _serve(httpx_mock, package: dict | None = None) -> None:
    httpx_mock.add_response(url=PACKAGE_URL, json=package or PACKAGE, is_optional=True)
    httpx_mock.add_response(
        url=FILE_URL,
        content=BODY,
        headers={"content-type": "application/octet-stream"},
        is_optional=True,
    )


def test_parse_splits_the_file_by_year():
    tables = parsers.parse_ab(BODY)
    assert sorted(tables) == [2019, 2020, 2021, 2022, 2023, 2024]
    first = tables[2024]
    assert first.has_names is False and first.names[0] == ""
    assert first.employers is not None and first.employers[0] == "Advanced Education"
    assert first.titles[0] == "ADM, Programs, Engagement and Innovation"
    assert first.classes is not None
    assert first.classes[0] == "Management Assistant Deputy Minister"
    assert first.amounts[0] == 239456.61
    # Cash (0) plus non-cash (57,660.55) benefits.
    assert first.benefits is not None and first.benefits[0] == 57660.55
    assert first.encoding == "utf-8"


def test_parse_keeps_severance_rows_with_a_low_base_salary():
    tables = parsers.parse_ab(BODY)
    severed = [
        (year, t.amounts[i], t.severance[i])
        for year, t in tables.items()
        for i in range(len(t))
        if t.severance is not None and t.severance[i] > 0
    ]
    assert severed, "the fixture keeps rows with a severance"


def test_parse_refuses_a_file_without_the_columns():
    with pytest.raises(parsers.LayoutError, match="BaseSalary"):
        parsers.parse_ab(b"Ministry,Year,PositionTitle\r\nJustice,2024,Crown Prosecutor\r\n")


async def test_list_gives_calendar_years_thresholds_and_no_names(httpx_mock):
    _serve(httpx_mock)
    listed = await salary_list_disclosures(jurisdiction="ab")
    ab = listed.jurisdictions[0]
    assert ab.year_basis == "calendar" and ab.has_names is False
    assert [y.fiscal_year for y in ab.years] == [2019, 2020, 2021, 2022, 2023, 2024]
    thresholds = {y.fiscal_year: y.threshold for y in ab.years}
    assert thresholds[2019] is None and thresholds[2024] == 130_042
    assert str(ab.years[0].period_start) == "2019-01-01"
    assert all(y.file_url == FILE_URL for y in ab.years)
    assert ab.years[-1].row_count is not None
    assert "Open Government Licence - Alberta" in (listed.provenance.licence or "")
    assert listed.provenance.commercial_use == "allowed"
    assert any("no names" in c for c in listed.provenance.caveats or [])


async def test_search_filters_by_ministry_and_has_no_names(httpx_mock):
    _serve(httpx_mock)
    found = await salary_search(jurisdiction="ab", employer="advanced education", limit=100)
    assert found.total_matches > 0
    assert all(r.employer == "Advanced Education" for r in found.rows)
    assert all(r.name is None for r in found.rows)
    assert found.include_names is False
    assert found.rows == sorted(found.rows, key=lambda r: -r.amount)
    assert found.rows[0].position_class


async def test_a_name_search_is_refused_for_alberta(httpx_mock):
    _serve(httpx_mock)
    with pytest.raises(InvalidInput, match="no names"):
        await client.search("ab", name="Smith")
    with pytest.raises(InvalidInput, match="no names"):
        await client.search("ab", sort="name")


async def test_summarize_by_year_uses_calendar_years_and_the_year_threshold(httpx_mock):
    _serve(httpx_mock)
    summary = await salary_summarize(jurisdiction="ab", fiscal_year_from=2023)
    assert [g.fiscal_year for g in summary.groups] == [2023, 2024]
    assert str(summary.groups[0].period_end) == "2023-12-31"
    assert summary.threshold == 130_042
    assert summary.total_count == sum(g.count for g in summary.groups)


async def test_a_year_without_a_stated_threshold_has_none(httpx_mock):
    """Until 2026-12-25 a 2020 summary gave the 2025 threshold, 133,813."""
    _serve(httpx_mock)
    summary = await salary_summarize(jurisdiction="ab", fiscal_year_from=2019, fiscal_year_to=2020)
    assert summary.threshold is None
    assert "does not state the 2020 one" in str(summary.provenance.coverage)
    assert "133,813 or more" not in str(summary.provenance)


async def test_summarize_by_sector_groups_ministries(httpx_mock):
    _serve(httpx_mock)
    summary = await salary_summarize(jurisdiction="ab", group_by="sector", fiscal_year=2024)
    assert summary.groups and all(g.sector for g in summary.groups)
    assert summary.groups == sorted(summary.groups, key=lambda g: (-g.count, g.sector or ""))
    assert sum(g.count for g in summary.groups) == summary.total_count


async def test_a_year_outside_the_file_is_not_found(httpx_mock):
    _serve(httpx_mock)
    with pytest.raises(Exception, match="2019 to 2024"):
        await client.search("ab", fiscal_year=2010)


async def test_a_file_off_the_allowed_host_is_an_upstream_error(httpx_mock):
    package = json.loads(json.dumps(PACKAGE))
    for resource in package["result"]["resources"]:
        resource["url"] = resource["url"].replace("salaries.dataservices.alberta.ca", "x.example")
    httpx_mock.add_response(url=PACKAGE_URL, json=package)
    with pytest.raises(UpstreamError, match="x.example"):
        await client.search("ab")


async def test_bc_refuses_employer_and_sector_grouping(httpx_mock):
    with pytest.raises(InvalidInput, match="no employer"):
        await client.summarize("bc", group_by="sector")
