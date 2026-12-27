"""Tests for modules/us_register/client.py on answers recorded live 2026-12-23."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from maplestats_mcp.modules.us_register import client
from maplestats_mcp.shared.errors import InvalidInput, UpstreamError, UpstreamUnavailable

FIXTURES = Path(__file__).parent / "fixtures"


def _fixture(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


async def test_search_sends_the_filters_and_reports_the_total(httpx_mock):
    httpx_mock.add_response(json=_fixture("search.json"))
    result = await client.search(
        '"products of Canada" duties',
        document_type="presidential_document",
        agency="Executive Office of the President",
        published_from=date(2025, 1, 1),
        published_to=date(2026, 12, 23),
        limit=2,
    )
    sent = httpx_mock.get_requests()[0].url.params
    assert sent["conditions[term]"] == '"products of Canada" duties'
    assert sent["conditions[type][]"] == "PRESDOCU"
    assert sent["conditions[agencies][]"] == "executive-office-of-the-president"
    assert sent["conditions[publication_date][gte]"] == "2025-01-01"
    assert sent["conditions[publication_date][lte]"] == "2026-12-23"
    assert (sent["order"], sent["per_page"], sent["page"]) == ("newest", "2", "1")
    # Passages of the legal text and links to it are never asked for.
    asked = sent.get_list("fields[]")
    assert not {f for f in asked if "excerpt" in f or "full_text" in f or "raw_text" in f}

    assert result.total_matches == 23
    assert result.truncated and not result.total_is_minimum
    assert "most recent 2 of 23" in (result.provenance.limits or "")
    first = result.documents[0]
    assert first.document_number == "2026-22292"
    assert first.document_type == "Presidential Document"
    assert first.type_label == "Presidential proclamation"
    assert first.presidential_number == "11076"
    assert first.abstract is None
    assert first.agencies == ["Executive Office of the President"]
    assert first.pdf_url and first.pdf_url.startswith("https://www.govinfo.gov/")
    assert result.provenance.commercial_use == "allowed"
    assert "1 CFR 2.6" in (result.provenance.licence or "")


async def test_no_match_has_no_results_key(httpx_mock):
    body = _fixture("search_empty.json")
    assert "results" not in body
    httpx_mock.add_response(json=body)
    result = await client.search("zzzqqqxx")
    assert result.documents == []
    assert result.total_matches == 0
    assert not result.truncated
    assert result.provenance.limits is None
    assert "No match" in result.notes[-1]


async def test_a_capped_count_is_a_minimum(httpx_mock):
    httpx_mock.add_response(json={**_fixture("search.json"), "count": 10_000}, is_reusable=True)
    result = await client.search("canada", limit=2)
    assert result.total_is_minimum and result.truncated
    assert "stops counting at 10,000" in (result.provenance.limits or "")
    french = await client.search("canada", limit=2, page=3, lang="fr")
    limits = (french.provenance.limits or "").replace("\u00a0", " ")
    assert "Résultats 5 à 6 sur 10 000" in limits
    assert "le total est un minimum" in limits


@pytest.mark.parametrize(
    ("given", "slug"),
    [
        ("USTR", "trade-representative-office-of-united-states"),
        ("International Trade Administration", "international-trade-administration"),
        ("commerce-department", "commerce-department"),
    ],
)
def test_agency_names_become_slugs(given: str, slug: str):
    assert client._agency_slug(given) == slug


async def test_document_lists_cfr_parts_and_dockets(httpx_mock):
    httpx_mock.add_response(json=_fixture("document_2024-29245.json"))
    result = await client.get_document("2024-29245")
    assert result.cfr_references == ["19 CFR 351"]
    assert result.docket_ids == ["Docket No. 241206-0317"]
    assert result.document.effective_on == date(2025, 1, 15)
    assert result.document.action == "Final rule."
    assert "Antidumping" in result.topics


@pytest.mark.parametrize("number", ["14193", "../agencies", ""])
async def test_what_is_not_one_document_number_is_refused(number: str):
    with pytest.raises(InvalidInput, match="us_register_search"):
        await client.get_document(number)


async def test_a_redirect_to_the_unblock_page_is_reported_not_followed(httpx_mock):
    httpx_mock.add_response(
        status_code=302, headers={"location": "https://unblock.federalregister.gov/"}
    )
    with pytest.raises(UpstreamUnavailable, match="does not try to get past it"):
        await client.search("duties")
    assert len(httpx_mock.get_requests()) == 1


async def test_an_answer_without_a_count_is_an_upstream_error(httpx_mock):
    httpx_mock.add_response(json={"description": "x"})
    with pytest.raises(UpstreamError, match="no count"):
        await client.search("duties")
