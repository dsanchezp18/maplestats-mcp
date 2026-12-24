"""Tests for crea/client.py, shaped around the zip naming confirmed live
2026-10-03 (see the module docstring): short and full month spellings,
404 for a missing month, and no request other than HEAD.
"""

from __future__ import annotations

from datetime import date

import httpx
import pytest

from maplestats_mcp.modules.crea import client

_SEPT = "https://www.crea.ca/files/mls-hpi-data/MLS_HPI_Sept_2026.zip"
_SEPTEMBER = "https://www.crea.ca/files/mls-hpi-data/MLS_HPI_September_2026.zip"
_APR = "https://www.crea.ca/files/mls-hpi-data/MLS_HPI_Apr_2026.zip"
_APRIL = "https://www.crea.ca/files/mls-hpi-data/MLS_HPI_April_2026.zip"
_SEPT_HYPHENS = "https://www.crea.ca/files/mls-hpi-data/MLS_HPI-Sept-2026.zip"
_SEPTEMBER_HYPHENS = "https://www.crea.ca/files/mls-hpi-data/MLS_HPI-September-2026.zip"
_SEPT_DAY_FR = "https://www.crea.ca/files/mls-hpi-data/IPP_MLS_SEPT15-FR.zip"
_NOV_HYPHENS = "https://www.crea.ca/files/mls-hpi-data/MLS_HPI-Nov-2026.zip"


def test_release_month_waits_for_the_mid_month_release():
    assert client.release_month(date(2026, 10, 3)) == (2026, 9)
    assert client.release_month(date(2026, 10, 19)) == (2026, 9)
    assert client.release_month(date(2026, 10, 20)) == (2026, 10)
    assert client.release_month(date(2026, 1, 5)) == (2025, 12)


def test_candidate_urls_try_short_then_full_spelling():
    assert client.candidate_urls(2026, 9) == [
        _SEPT,
        _SEPTEMBER,
        _SEPT_HYPHENS,
        _SEPTEMBER_HYPHENS,
    ]
    # May has one spelling, so one HEAD per separator.
    assert client.candidate_urls(2026, 5) == [
        "https://www.crea.ca/files/mls-hpi-data/MLS_HPI_May_2026.zip",
        "https://www.crea.ca/files/mls-hpi-data/MLS_HPI-May-2026.zip",
    ]


async def test_confirmed_zip_returns_links_and_terms_without_values(httpx_mock):
    httpx_mock.add_response(
        method="HEAD",
        url=_SEPT,
        headers={"Content-Length": "3204582", "Last-Modified": "Mon, 14 Sep 2026 22:15:52 GMT"},
    )
    result = await client.get_hpi_links(today=date(2026, 10, 3))
    assert result.release_month == "2026-09"
    assert result.zip_confirmed is True
    assert result.zip_url == _SEPT
    assert result.download_from == _SEPT
    assert result.zip_size_bytes == 3204582
    assert result.attribution == (
        "Source: The Canadian Real Estate Association (CREA), MLS® Home Price Index"
    )
    assert {page.key for page in result.pages} >= {"hpi_tool", "national_statistics", "terms"}
    assert [alt.table_id for alt in result.open_alternatives][:2] == [
        "18-10-0205-01",
        "46-10-0030-01",
    ]
    assert "written consent" in (result.provenance.limits or "")
    assert result.provenance.url == _SEPT
    # Only the one HEAD: the zip is never downloaded and no stats page is fetched.
    requests = httpx_mock.get_requests()
    assert [(r.method, str(r.url)) for r in requests] == [("HEAD", _SEPT)]


async def test_full_month_spelling_is_tried_after_a_404(httpx_mock):
    httpx_mock.add_response(method="HEAD", url=_APR, status_code=404)
    httpx_mock.add_response(method="HEAD", url=_APRIL, headers={"Content-Length": "10"})
    result = await client.get_hpi_links(today=date(2026, 5, 2))
    assert result.zip_url == _APRIL
    assert result.zip_confirmed is True


async def test_missing_zip_falls_back_to_the_hpi_tool_page(httpx_mock):
    httpx_mock.add_response(method="HEAD", url=_SEPT, status_code=404)
    httpx_mock.add_response(method="HEAD", url=_SEPTEMBER, status_code=404)
    httpx_mock.add_response(method="HEAD", url=_SEPT_HYPHENS, status_code=404)
    httpx_mock.add_response(method="HEAD", url=_SEPTEMBER_HYPHENS, status_code=404)
    httpx_mock.add_response(method="HEAD", url=_SEPT_DAY_FR, status_code=404)
    result = await client.get_hpi_links(today=date(2026, 10, 3), lang="fr")
    assert result.zip_url is None
    assert result.zip_confirmed is False and result.zip_check == "not_found"
    assert (result.provenance.limits or "").startswith("Aucun fichier zip")
    assert "essayez-loutil-ipp-mls" in result.download_from
    assert result.attribution.startswith("Source : l'Association canadienne de l'immeuble")
    assert result.provenance.url == result.download_from
    assert "seulement ; publier" in (result.provenance.limits or "")
    assert result.terms_summary[0].startswith("Usage privé et non commercial :")
    assert "par RMR ; pas" in result.open_alternatives[0].measure


async def test_network_failure_falls_back_instead_of_raising(httpx_mock):
    httpx_mock.add_exception(httpx.ConnectTimeout("timed out"), method="HEAD", url=_SEPT)
    httpx_mock.add_exception(httpx.ConnectTimeout("timed out"), method="HEAD", url=_SEPT)
    httpx_mock.add_exception(httpx.ConnectTimeout("timed out"), method="HEAD", url=_SEPT)
    result = await client.get_hpi_links(today=date(2026, 10, 3))
    assert result.zip_confirmed is False and result.zip_check == "failed"
    assert result.download_from.endswith("/hpi-tool/")
    assert "check for the 2026-09 zip failed (no answer)" in (result.provenance.limits or "")


async def test_a_refused_check_is_not_cached_as_no_zip(httpx_mock):
    # A 403 is not "no zip this month": it is named, and the next call checks again.
    httpx_mock.add_response(method="HEAD", url=_SEPT, status_code=403)
    first = await client.get_hpi_links(today=date(2026, 10, 3))
    assert first.zip_check == "failed" and "(HTTP 403)" in (first.provenance.limits or "")
    httpx_mock.add_response(method="HEAD", url=_SEPT)
    second = await client.get_hpi_links(today=date(2026, 10, 3))
    assert second.zip_check == "found" and second.provenance.cached is False


async def test_result_is_cached_for_the_release_month(httpx_mock):
    httpx_mock.add_response(method="HEAD", url=_SEPT)
    first = await client.get_hpi_links(today=date(2026, 10, 3))
    second = await client.get_hpi_links(today=date(2026, 10, 4))
    assert first.provenance.cached is False
    assert second.provenance.cached is True
    assert len(httpx_mock.get_requests()) == 1


async def test_hyphenated_name_from_november_2026(httpx_mock):
    for url in (
        "https://www.crea.ca/files/mls-hpi-data/MLS_HPI_Nov_2026.zip",
        "https://www.crea.ca/files/mls-hpi-data/MLS_HPI_November_2026.zip",
    ):
        httpx_mock.add_response(method="HEAD", url=url, status_code=404)
    httpx_mock.add_response(method="HEAD", url=_NOV_HYPHENS, headers={"Content-Length": "10"})
    result = await client.get_hpi_links(today=date(2026, 11, 24))
    assert result.zip_url == _NOV_HYPHENS and result.zip_confirmed


@pytest.mark.parametrize(
    ("lang", "name"), [("en", "MLS_HPI_DEC15-EN.zip"), ("fr", "IPP_MLS_DEC15-FR.zip")]
)
@pytest.mark.parametrize(("year", "found"), [(2026, True), (2027, False)])
async def test_december_2026_name_has_no_year(httpx_mock, lang, name, year, found):
    # Without a year in the name, next December's check must not take this file.
    for url in client.candidate_urls(year, 12):
        httpx_mock.add_response(method="HEAD", url=url, status_code=404)
    dated = f"https://www.crea.ca/files/mls-hpi-data/{name}"
    httpx_mock.add_response(
        method="HEAD", url=dated, headers={"Last-Modified": "Mon, 14 Dec 2026 21:28:07 GMT"}
    )
    result = await client.get_hpi_links(today=date(year, 12, 23), lang=lang)
    assert result.zip_url == (dated if found else None)
    assert result.zip_check == ("found" if found else "not_found")
