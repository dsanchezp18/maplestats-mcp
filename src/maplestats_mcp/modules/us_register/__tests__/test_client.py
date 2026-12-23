"""Tests for modules/us_register/client.py on answers recorded live 2026-12-23."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from maplestats_mcp.modules.us_register import client, constants
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError, UpstreamUnavailable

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


async def test_every_result_carries_the_cautions_in_both_languages(httpx_mock):
    httpx_mock.add_response(json=_fixture("search.json"))
    httpx_mock.add_response(json=_fixture("document_2025-02406.json"))
    english = " ".join((await client.search("duties", limit=2)).notes)
    assert "not tariff rates" in english
    assert "may amend, suspend or revoke" in english
    assert "not the official edition" in english
    assert "in English only" in english
    result = await client.get_document("2025-02406", lang="fr")
    french = " ".join(result.notes)
    assert "non de taux de droits de douane" in french
    assert "modifier, en suspendre ou en révoquer" in french
    assert "n'est pas l'édition officielle" in french
    assert "en anglais seulement" in french
    assert result.document.type_label == "Décret présidentiel (Executive Order)"
    assert "sans restriction" in (result.provenance.licence or "")
    assert result.provenance.commercial_use == "allowed"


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


async def test_a_page_past_the_last_is_refused(httpx_mock):
    httpx_mock.add_response(json={**_fixture("search.json"), "results": []})
    with pytest.raises(InvalidInput, match=r"23 matches are 12 page"):
        await client.search("duties", limit=2, page=99)


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"limit": 0}, "limit must be"),
        ({"limit": constants.LIMIT_MAX + 1}, "limit must be"),
        # 333 x 30 = 9,990; page 334 would ask past the 10,000th match (HTTP 400).
        ({"limit": 30, "page": 334}, "between 1 and 333"),
        ({"document_type": "PRESDOCU"}, "document_type must be"),
    ],
)
async def test_bad_arguments_are_refused_before_any_request(arguments, message):
    with pytest.raises(InvalidInput, match=message):
        await client.search("duties", **arguments)


@pytest.mark.parametrize(
    ("given", "slug"),
    [
        ("USTR", "trade-representative-office-of-united-states"),
        ("U.S. Customs and Border Protection", "u-s-customs-and-border-protection"),
        ("International Trade Administration", "international-trade-administration"),
        ("commerce-department", "commerce-department"),
    ],
)
def test_agency_names_become_slugs(given: str, slug: str):
    assert client._agency_slug(given) == slug


async def test_an_unknown_agency_is_invalid_input(httpx_mock):
    httpx_mock.add_response(status_code=400, json=_fixture("bad_agency.json"), is_reusable=True)
    with pytest.raises(InvalidInput, match="not a Federal Register agency"):
        await client.search(agency="nope")
    with pytest.raises(InvalidInput, match="n'est pas un organisme"):
        await client.search(agency="nope", lang="fr")


async def test_document_keeps_amendment_notes(httpx_mock):
    httpx_mock.add_response(json=_fixture("document_2025-02406.json"))
    document = (await client.get_document("2025-02406")).document
    assert document.presidential_number == "14193"
    assert document.type_label == "Executive order"
    assert document.amendment_notes
    assert document.amendment_notes.splitlines()[-1] == "Amended by: EO 14226, March 2, 2025"


async def test_document_lists_cfr_parts_and_dockets(httpx_mock):
    httpx_mock.add_response(json=_fixture("document_2024-29245.json"))
    result = await client.get_document("2024-29245")
    assert result.cfr_references == ["19 CFR 351"]
    assert result.docket_ids == ["Docket No. 241206-0317"]
    assert result.document.effective_on == date(2025, 1, 15)
    assert result.document.action == "Final rule."
    assert "Antidumping" in result.topics


async def test_a_correction_names_the_document_it_corrects(httpx_mock):
    httpx_mock.add_response(json=_fixture("document_C1-2026-04516.json"))
    document = (await client.get_document("C1-2026-04516")).document
    assert document.correction_of == "2026-04516"


@pytest.mark.parametrize("number", ["14193", "2026-18839,2025-03664", "../agencies", ""])
async def test_what_is_not_one_document_number_is_refused(number: str):
    with pytest.raises(InvalidInput, match="us_register_search"):
        await client.get_document(number)


async def test_an_unknown_document_is_not_found(httpx_mock):
    # The API answers with an HTML page, not JSON.
    httpx_mock.add_response(status_code=404, html="<html><title>404 Not Found</title></html>")
    with pytest.raises(NotFound, match="no document 2025-99999"):
        await client.get_document("2025-99999")


async def test_a_redirect_to_the_unblock_page_is_reported_not_followed(httpx_mock):
    httpx_mock.add_response(
        status_code=302, headers={"location": "https://unblock.federalregister.gov/"}
    )
    with pytest.raises(UpstreamUnavailable, match="does not try to get past it"):
        await client.search("duties")
    assert len(httpx_mock.get_requests()) == 1


async def test_upstream_failures_are_typed(httpx_mock):
    httpx_mock.add_response(status_code=503, is_reusable=True)
    with pytest.raises(UpstreamUnavailable, match="HTTP 503"):
        await client.search("duties")


async def test_an_answer_without_a_count_is_an_upstream_error(httpx_mock):
    httpx_mock.add_response(json={"description": "x"})
    with pytest.raises(UpstreamError, match="no count"):
        await client.search("duties")
