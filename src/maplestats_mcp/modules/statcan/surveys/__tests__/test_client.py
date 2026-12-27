from __future__ import annotations

import re
import threading

import pytest

from maplestats_mcp.modules.statcan.surveys import client, constants
from maplestats_mcp.modules.statcan.surveys.schemas import SurveyListing
from maplestats_mcp.shared import cache as cache_module
from maplestats_mcp.shared.errors import (
    CloudflareChallenge,
    UpstreamError,
)


@pytest.fixture(autouse=True)
def _clear_state():
    cache_module._caches.clear()
    client._warmed_list_langs.clear()
    yield


_LIST_HTML = """
<html><body>
<h2 id="topic_a">A</h2>
<ul class="ndm-surveys-az">
<li><a href="/n1/en/surveys/3326">A One Day Snapshot in Canada's Correctional Facilities</a></li>
<li><a href="/n1/en/surveys/5108">Aboriginal Children's Survey</a></li>
</ul>
</body></html>
"""

_METADATA_HTML = """
<html><body>
<h1 id="wb-cont">Aboriginal Children's Survey (ACS)</h1>
<div class="row"><div class="col-md-3"><p><strong>Status:</strong></p></div><div class="col-md-9"><p>Inactive</p></div></div>
<div class="row"><div class="col-md-3"><p><strong>Frequency:</strong></p></div><div class="col-md-9"><p>One Time</p></div></div>
<div class="row"><div class="col-md-3"><p><strong>Record number:</strong></p></div><div class="col-md-9"><p>5108</p></div></div>
<h3 id="a1">Description</h3>
<p>The Aboriginal Children's Survey was designed to provide a picture of early development.</p>
<h4>Subjects</h4>
<ul>
<li>Child development and behaviour</li>
<li>Indigenous peoples</li>
</ul>
</body></html>
"""


async def test_search_surveys_parses_listing(httpx_mock):
    httpx_mock.add_response(url=constants.SURVEY_LIST_URL_EN, html="<html></html>")
    httpx_mock.add_response(url=constants.SURVEY_LIST_URL_EN, html=_LIST_HTML)
    result = await client.search_surveys()
    assert result.total_matched == 2
    assert result.surveys[1].survey_id == 5108
    assert result.surveys[1].name == "Aboriginal Children's Survey"


async def test_the_directory_is_parsed_once_for_several_searches(httpx_mock, monkeypatch):
    parsed: list[str] = []
    real = client._directory_listings

    def parse(html):
        parsed.append(threading.current_thread().name)
        return real(html)

    monkeypatch.setattr(client, "_directory_listings", parse)
    httpx_mock.add_response(url=constants.SURVEY_LIST_URL_EN, html="<html></html>")
    httpx_mock.add_response(url=constants.SURVEY_LIST_URL_EN, html=_LIST_HTML)
    assert (await client.search_surveys()).total_matched == 2
    assert (await client.search_surveys("aboriginal")).total_matched == 1
    assert len(parsed) == 1 and parsed[0].startswith("maple-parse")


async def test_search_surveys_filters_by_query(httpx_mock):
    httpx_mock.add_response(url=constants.SURVEY_LIST_URL_EN, html="<html></html>")
    httpx_mock.add_response(url=constants.SURVEY_LIST_URL_EN, html=_LIST_HTML)
    result = await client.search_surveys("aboriginal")
    assert result.total_matched == 1
    assert result.surveys[0].survey_id == 5108


# Names as the live directory listed them on 2026-11-09, ids included.
_DIRECTORY = [
    (2751, "Coastwise Shipping Survey"),
    (2301, "Consumer Price Index"),
    (4428, "Employment Insurance Coverage Survey"),
    (2318, "Industrial Product Price Index"),
    (3701, "Labour Force Survey"),
    (2306, "Raw Materials Price Index"),
    (2612, "Survey of Employment, Payrolls and Hours"),
    (5435, "Sector-based Producer Price Indexes (SPPI)"),
]


def _listings(rows):
    return [SurveyListing(survey_id=i, name=n) for i, n in rows]


@pytest.mark.parametrize(
    ("query", "survey_id"),
    [
        ("IPPI", 2318),
        ("ippi survey", 2318),
        ("RMPI", 2306),
        ("LFS", 3701),
        ("Labour Force Survey (LFS)", 3701),
        ("EICS", 4428),
        ("Employment Insurance Coverage Survey (EICS)", 4428),
        ("SEPH", 2612),
        ("CPI", 2301),
        ("SPPI", 5435),
        ("payroll", 2612),
        ("raw materials price index", 2306),
    ],
)
def test_surveys_match_by_acronym_and_whole_words(query, survey_id):
    matched = client._match_surveys(_listings(_DIRECTORY), query)
    assert matched[0].survey_id == survey_id, [s.name for s in matched]


def test_an_acronym_no_longer_matches_inside_a_word():
    # "IPPI" used to find only "Coastwise Shipping Survey" (shIPPIng).
    matched = client._match_surveys(_listings(_DIRECTORY), "IPPI")
    assert [s.survey_id for s in matched] == [2318]


def test_an_inverted_imdb_index_name_keeps_its_acronym():
    assert "sapm" in client._acronyms("Accessible Print Materials, Survey on")


async def test_search_surveys_fr_uses_fr_url(httpx_mock):
    httpx_mock.add_response(url=constants.SURVEY_LIST_URL_FR, html="<html></html>")
    httpx_mock.add_response(url=constants.SURVEY_LIST_URL_FR, html=_LIST_HTML)
    await client.search_surveys(lang="fr")


async def test_get_survey_metadata_parses_fields(httpx_mock):
    url = f"{constants.IMDB_BASE_URL_EN}?Function=getSurvey&SDDS=5108"
    httpx_mock.add_response(url=url, html=_METADATA_HTML)
    result = await client.get_survey_metadata(5108)
    assert result.name == "Aboriginal Children's Survey (ACS)"
    assert result.status == "Inactive"
    assert result.frequency == "One Time"
    assert result.description == (
        "The Aboriginal Children's Survey was designed to provide a picture of early development."
    )
    assert result.subjects == ["Child development and behaviour", "Indigenous peoples"]
    assert result.detail_url == url


_IMDB_INDEX_L = """
<ul>
<li><a href="https://www23.statcan.gc.ca/imdb/p2SV.pl?Function=getSurvey&amp;SDDS=3701">Labour Force Survey (LFS)</a></li>
<li><a href="https://www23.statcan.gc.ca/imdb/p2SV.pl?Function=getSurvey&amp;SDDS=4400">Persons Not in the Labour Force, Survey of</a></li>
<li><a href="https://www23.statcan.gc.ca/imdb-bmdi/pub/index-eng.htm">Alphabetical list</a></li>
</ul>
"""


async def test_search_surveys_falls_back_to_the_imdb_index_when_the_directory_is_down(
    httpx_mock,
):
    # Live 2026-11-03: the directory answers 404 (since 2026-10-29) while IMDB's
    # alphabetical index lists the same ids, one page per letter.
    httpx_mock.add_response(url=constants.SURVEY_LIST_URL_EN, status_code=404)
    httpx_mock.add_response(url=constants.IMDB_INDEX_URL_EN.format(letter="l"), text=_IMDB_INDEX_L)
    httpx_mock.add_response(
        url=re.compile(r".*/imdb-bmdi/pub/index[a-km-z]-eng\.htm"),
        status_code=404,
        is_reusable=True,
    )
    result = await client.search_surveys("labour")
    assert [(s.survey_id, s.name) for s in result.surveys] == [
        (3701, "Labour Force Survey (LFS)"),
        (4400, "Persons Not in the Labour Force, Survey of"),
    ]
    assert "imdb-bmdi" in result.provenance.url
    assert "down" in (result.provenance.limits or "")


async def test_get_survey_metadata_genuine_500_becomes_upstream_error(httpx_mock):
    url = f"{constants.IMDB_BASE_URL_EN}?Function=getSurvey&SDDS=5108"
    httpx_mock.add_response(url=url, status_code=500)
    with pytest.raises(UpstreamError):
        await client.get_survey_metadata(5108)


_CHALLENGE = {"status_code": 403, "headers": {"cf-mitigated": "challenge", "server": "cloudflare"}}


async def test_search_surveys_falls_back_to_the_imdb_index_behind_a_cloudflare_challenge(
    httpx_mock,
):
    # Live 2026-11-17: www150 (the directory) answers every request with Cloudflare's
    # challenge while www23 (IMDB) answers. As a bare 403 it raised UpstreamError and
    # the fallback never ran; as CloudflareChallenge (an UpstreamUnavailable) it does.
    httpx_mock.add_response(url=constants.SURVEY_LIST_URL_EN, html="Just a moment...", **_CHALLENGE)
    httpx_mock.add_response(url=constants.IMDB_INDEX_URL_EN.format(letter="l"), text=_IMDB_INDEX_L)
    httpx_mock.add_response(
        url=re.compile(r".*/imdb-bmdi/pub/index[a-km-z]-eng\.htm"),
        status_code=404,
        is_reusable=True,
    )
    result = await client.search_surveys("labour")
    assert [s.survey_id for s in result.surveys] == [3701, 4400]
    assert "imdb-bmdi" in result.provenance.url


async def test_get_survey_metadata_behind_a_cloudflare_challenge_is_unavailable(httpx_mock):
    url = f"{constants.IMDB_BASE_URL_EN}?Function=getSurvey&SDDS=5108"
    httpx_mock.add_response(url=url, html="Just a moment...", **_CHALLENGE)
    with pytest.raises(CloudflareChallenge):
        await client.get_survey_metadata(5108)
