"""Ontario's sunshine list through ontario.ca's search service.

on_pssdfiles.json is the live index of yearly files, on_search.json a live
answer to a title search over 2024-2025 and on_summary_year.json a live
per-year aggregation (all read 2026-12-11). The sector and band answers below
are cut down from live ones to a few buckets, in the service's own shape.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from maplestats_mcp.modules.salary_disclosure import ontario
from maplestats_mcp.modules.salary_disclosure.tools import (
    salary_list_disclosures,
    salary_search,
    salary_summarize,
)
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError

FIXTURES = Path(__file__).parent / "fixtures"
FILES = json.loads((FIXTURES / "on_pssdfiles.json").read_text(encoding="utf-8"))
SEARCH = json.loads((FIXTURES / "on_search.json").read_text(encoding="utf-8"))
BY_YEAR = json.loads((FIXTURES / "on_summary_year.json").read_text(encoding="utf-8"))
FILES_URL = "https://www.ontario.ca/public-sector-salary-disclosure_artifacts/pssdfiles.json"
SEARCH_URL = re.compile(r"https://www\.ontario\.ca/es_pssd_[^/]+/_search\?.*")


def _stats(count: int, total: float, low: float, high: float, median: float) -> dict:
    return {
        "s": {"count": count, "min": low, "max": high, "avg": total / count, "sum": total},
        "p": {"values": {"50.0": median}},
    }


def _sent(httpx_mock) -> list[tuple[list[int], dict]]:
    """(years, query) of every search request sent."""
    out = []
    for request in httpx_mock.get_requests():
        url = urlparse(str(request.url))
        if not url.path.endswith("/_search"):
            continue
        years = [int(y) for y in re.findall(r"es_pssd_(\d{4})_", url.path)]
        out.append((years, json.loads(parse_qs(url.query)["source"][0])))
    return out


def test_files_index_keeps_indexed_years_only():
    files = ontario.files_from_index(FILES)
    assert [f.fiscal_year for f in files] == [2021, 2022, 2023, 2024, 2025]
    latest = files[-1]
    assert latest.url.startswith(
        "https://www.ontario.ca/public-sector-salary-disclosure_artifacts/"
    )
    assert latest.url.endswith(".csv")
    assert latest.last_modified == "2026-03-23"


def test_filters_become_service_clauses():
    clauses = ontario.es_filters(
        name="Greg Meredith", position_title="deputy minister", min_amount=200_000
    )
    assert clauses[0]["multi_match"]["fields"] == ["Last Name.folded", "First Name.folded"]
    assert clauses[0]["multi_match"]["operator"] == "and"
    assert clauses[1] == {
        "match": {"Job Title.folded": {"query": "deputy minister", "operator": "and"}}
    }
    assert clauses[2] == {"range": {"Salary": {"gte": 200_000}}}


async def test_search_returns_rows_with_sector_employer_and_benefits(httpx_mock):
    httpx_mock.add_response(url=FILES_URL, json=FILES)
    httpx_mock.add_response(url=SEARCH_URL, json=SEARCH)
    found = await salary_search(
        include_names=True,
        jurisdiction="on",
        position_title="deputy minister",
        fiscal_year_from=2024,
        limit=3,
    )
    assert found.total_matches == SEARCH["hits"]["total"]["value"]
    first = found.rows[0]
    source = SEARCH["hits"]["hits"][0]["_source"]
    assert first.amount == float(source["Salary"])
    assert first.name == f"{source['Last Name']}, {source['First Name']}"
    assert first.employer == source["Employer"] and first.sector == source["Sector"]
    assert first.benefits == float(source["Benefits"])
    assert first.fiscal_year == 2025
    years, sent = _sent(httpx_mock)[0]
    assert years == [2024, 2025]
    assert sent["size"] == 3 and sent["from"] == 0 and sent["track_total_hits"] is True
    assert sent["sort"][0] == {"Salary": "desc"}
    assert found.provenance.commercial_use == "not_allowed"
    assert "Public Sector Salary Disclosure Act" in (found.provenance.licence or "")


async def test_search_can_leave_names_out(httpx_mock):
    httpx_mock.add_response(url=FILES_URL, json=FILES)
    httpx_mock.add_response(url=SEARCH_URL, json=SEARCH)
    found = await salary_search(jurisdiction="on", include_names=False, fiscal_year=2025)
    assert all(r.name is None for r in found.rows)


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"sort": "name"}, "cannot sort by name"),
        ({"inferred_category": "Legal"}, "inferred_category"),
        ({"offset": 9_990, "limit": 20}, "10,000"),
    ],
)
async def test_searches_the_service_cannot_answer_are_refused(httpx_mock, kwargs, match):
    with pytest.raises(InvalidInput, match=match):
        await salary_search(jurisdiction="on", include_names=True, **kwargs)


async def test_a_year_without_an_index_is_not_found(httpx_mock):
    httpx_mock.add_response(url=FILES_URL, json=FILES)
    with pytest.raises(NotFound, match="2021 to 2025"):
        await salary_search(jurisdiction="on", fiscal_year=2015)


async def test_summarize_by_year_reads_the_per_index_buckets(httpx_mock):
    httpx_mock.add_response(url=FILES_URL, json=FILES)
    httpx_mock.add_response(url=SEARCH_URL, json=BY_YEAR)
    summary = await salary_summarize(jurisdiction="on", fiscal_year_from=2024)
    assert [g.fiscal_year for g in summary.groups] == [2024, 2025]
    buckets = {b["key"]: b for b in BY_YEAR["aggregations"]["y"]["buckets"]}
    latest = buckets["es_pssd_2025_compendium_en"]
    group = summary.groups[1]
    assert group.count == latest["s"]["count"]
    assert group.median == round(latest["p"]["values"]["50.0"], 2)
    assert str(group.period_start) == "2025-01-01"
    assert summary.total_count == BY_YEAR["aggregations"]["all"]["count"]
    assert summary.threshold == 100_000
    assert "estimate" in summary.method
    _, sent = _sent(httpx_mock)[0]
    assert sent["size"] == 0 and sent["aggs"]["y"]["terms"]["field"] == "_index"


async def test_summarize_by_sector_sends_one_phrase_per_sector(httpx_mock):
    httpx_mock.add_response(url=FILES_URL, json=FILES)
    answer = {
        "hits": {"total": {"value": 3000, "relation": "eq"}, "hits": []},
        "aggregations": {
            "all": {"count": 3000, "min": 100000.0, "max": 900000.0, "sum": 4.0e8},
            "g": {
                "buckets": {
                    "School Boards": {
                        "doc_count": 2000,
                        **_stats(2000, 2.5e8, 100000.0, 300000.0, 118000.0),
                    },
                    "Universities": {
                        "doc_count": 1000,
                        **_stats(1000, 1.5e8, 100000.0, 900000.6796875, 140000.0),
                    },
                    "Colleges": {
                        "doc_count": 0,
                        "s": {"count": 0},
                        "p": {"values": {"50.0": None}},
                    },
                }
            },
        },
    }
    httpx_mock.add_response(url=SEARCH_URL, json=answer)
    summary = await salary_summarize(
        jurisdiction="on", group_by="sector", fiscal_year=2025, employer="toronto"
    )
    assert [(g.sector, g.count) for g in summary.groups] == [
        ("School Boards", 2000),
        ("Universities", 1000),
    ]
    assert summary.groups[1].max == 900000.68
    _, sent = _sent(httpx_mock)[0]
    phrases = sent["aggs"]["g"]["filters"]["filters"]
    assert phrases["Seconded employees"] == {"match_phrase": {"Sector": "Seconded"}}
    assert sent["query"]["bool"]["filter"] == [
        {"match": {"Employer.folded": {"query": "toronto", "operator": "and"}}}
    ]


async def test_summarize_by_year_and_band_nests_a_histogram(httpx_mock):
    httpx_mock.add_response(url=FILES_URL, json=FILES)
    answer = {
        "hits": {"total": {"value": 30, "relation": "eq"}, "hits": []},
        "aggregations": {
            "all": {"count": 30, "min": 300000.0, "max": 650000.0, "sum": 1.2e7},
            "y": {
                "buckets": [
                    {
                        "key": "es_pssd_2025_compendium_en",
                        "doc_count": 30,
                        "g": {
                            "buckets": [
                                {
                                    "key": 300000.0,
                                    "doc_count": 25,
                                    **_stats(25, 8.0e6, 300000.0, 399000.0, 320000.0),
                                },
                                {
                                    "key": 600000.0,
                                    "doc_count": 5,
                                    **_stats(5, 4.0e6, 600000.0, 650000.0, 610000.0),
                                },
                            ]
                        },
                    }
                ]
            },
        },
    }
    httpx_mock.add_response(url=SEARCH_URL, json=answer)
    summary = await salary_summarize(
        jurisdiction="on",
        group_by="fiscal_year_and_salary_band",
        band_width=100_000,
        min_amount=300_000,
        fiscal_year=2025,
    )
    assert [(g.fiscal_year, g.band_from, g.band_to) for g in summary.groups] == [
        (2025, 300_000, 400_000),
        (2025, 600_000, 700_000),
    ]
    _, sent = _sent(httpx_mock)[0]
    assert sent["aggs"]["y"]["aggs"]["g"]["histogram"]["interval"] == 100_000


async def test_category_groupings_are_refused(httpx_mock):
    with pytest.raises(InvalidInput, match="inferred_category"):
        await salary_summarize(jurisdiction="on", group_by="inferred_category")


async def test_a_service_error_is_an_upstream_error(httpx_mock):
    httpx_mock.add_response(url=FILES_URL, json=FILES)
    httpx_mock.add_response(
        url=SEARCH_URL,
        status_code=404,
        json={
            "error": {
                "root_cause": [{"type": "index_not_found_exception", "reason": "no such index [x]"}]
            },
            "status": 404,
        },
    )
    with pytest.raises(UpstreamError, match="no such index"):
        await salary_summarize(jurisdiction="on", fiscal_year=2025)


async def test_list_counts_rows_per_year_in_one_request(httpx_mock):
    httpx_mock.add_response(url=FILES_URL, json=FILES)
    answer = {
        "hits": {"total": {"value": 10, "relation": "eq"}, "hits": []},
        "aggregations": {
            "y": {
                "buckets": [
                    {"key": f"es_pssd_{year}_compendium_en", "doc_count": 1000 + year}
                    for year in range(2021, 2026)
                ]
            }
        },
    }
    httpx_mock.add_response(url=SEARCH_URL, json=answer)
    listed = await salary_list_disclosures(jurisdiction="on", lang="fr")
    entry = listed.jurisdictions[0]
    assert {y.fiscal_year: y.row_count for y in entry.years}[2025] == 3025
    assert entry.year_basis == "calendar"
    assert "Seconded employees" in entry.sectors
    assert entry.dataset_url == "https://www.ontario.ca/page/public-sector-salary-disclosure"
    assert "Imprimeur du Roi" in (listed.provenance.licence or "")
    assert len(_sent(httpx_mock)) == 1
