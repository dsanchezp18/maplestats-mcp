"""statcan_concepts_: the list page and IMDB's definition pages.

The HTML below is cut from the live pages read on 2026-11-29 (same tags,
classes and entities), so the quirks are the real ones: "&amp;" in links, a
lower-case script name, numeric entities for punctuation, a windows-1252
French page sent with no charset, the screen-reader span inside a code cell,
and the 503 of StatCan's 404 page.
"""

from __future__ import annotations

import pytest

from maplestats_mcp.modules.statcan.concepts import client, constants
from maplestats_mcp.shared import cache as cache_module
from maplestats_mcp.shared.errors import (
    CloudflareChallenge,
    InvalidInput,
    NotFound,
    UpstreamError,
)

IMDB = constants.IMDB_BASE


@pytest.fixture(autouse=True)
def _clear_state():
    cache_module._caches.clear()
    yield


_LIST_HTML = f"""
<html><body><main>
<table class="table wb-tables" id="dataset-filter1">
<thead><tr class="active"><th scope="row"><p>Title</p></th><th><p>Subject</p></th><th><p>Type</p></th></tr></thead>
<tbody>
<tr><td><p><a href="{IMDB}/p3VD.pl?Function=getVD&amp;TVD=1323783">Core housing need</a></p></td><td><p>Housing</p></td><td><p>Classification</p></td></tr>
<tr><td><p><a href="{IMDB}/p3Var.pl?Function=DEC&amp;Id=80680">Tenure of private household</a></p></td><td><p>Housing</p></td><td><p>Variable</p></td></tr>
<tr><td><p><a href="{IMDB}/p3vd.pl?Function=getVD&amp;TVD=299389">Status of tenure of household</a></p></td><td><p>Housing</p></td><td><p>Classification</p></td></tr>
<tr><td><p><a href="{IMDB}/p3Var.pl?Function=Unit&amp;Id=78253">Private household</a></p></td><td><p>Families, households and marital status; Housing</p></td><td><p>Statistical unit</p></td></tr>
<tr><td><p><a href="{IMDB}/p3Var.pl?Function=DEC&amp;Id=85205">Year of immigration of immigrant</a></p></td><td><p>Immigration and ethnocultural diversity</p></td><td><p>Variable</p></td></tr>
</tbody></table>
</main></body></html>
"""

_VARIABLE_HTML = f"""
<html><body><main role="main">
<h1 property="name" id="wb-cont">Tenure of private household</h1>
<div class="panel panel-default"><div class="panel-body">
<p class="status"><strong>Status: </strong>This standard was approved as a departmental standard on May 17, 2010.</p>
<h2 class="bg-lgt-h2">Definition</h2>
<p><strong>Tenure</strong> refers to whether the household owns or rents their private dwelling&#46;</p><p><strong>Private household</strong> refers to a person or group of persons who occupy the same dwelling&#46;</p><h2 class="bg-lgt-h2">Classifications</h2>
<ul><li><a href="{IMDB}/p3VD.pl?Function=getVD&TVD=1584151">Variant of status of tenure of household</a><span class="date-small"> February 10&#44; 2026 to current</span></li></ul>
<h2 class="bg-lgt-h2">Relation to previous version </h2>
<ul class="list-unstyled">
<li><strong class="normal">Tenure of private household</strong><span class="date-small"> May 17&#44; 2010 to current</span>
<p>One of the category names has been modified&#46;</p>
</li>
<li><a href="{IMDB}/p3Var.pl?Function=DECI&amp;Id=31999"><strong class="normal">Tenure</strong></a><span class="date-small"> July 15&#44; 1998 to May 16&#44; 2010</span>
<p>This was the departmental standard&#46;</p>
<ul class="list-unstyled mrgn-lft-lg"><li class="list-group-item">Format: <a href="//www.statcan.gc.ca/eng/concepts/definitions/previous/tenure">ARCHIVED - HTML</a></li></ul>
</li>
</ul>
</div></div>
<div class="pagedetails"><dl id="wb-dtmd"><dt>Date modified:&#32;</dt><dd><time property="dateModified">
2026-05-07
</time></dd></dl></div>
</main></body></html>
"""

_DEFINITIONS_LINK = f"{IMDB}/p3VD.pl?Function=getVD&TVD=1323783&CVD=1323783&CLV=0&MLV=1&D=1"

_CLASSIFICATION_HTML = f"""
<html><body><main role="main">
<h1 property="name" id="wb-cont">Classification of core housing need</h1>
<div class="panel panel-default"><div class="panel-body">
<p class="status"><strong>Status: </strong>This standard was approved as a departmental standard on August 25, 2021.</p>
<h2 class="mrgn-tp-0">Classification structure</h2>
<div class="mrgn-bttm-md hidden-print"><a class="btn btn-info btn-sm" href="{IMDB}/p3VD.pl?Function=getVD&amp;TVD=1323783&amp;CVD=1323783&amp;CLV=0&amp;MLV=1&amp;D=1">Display definitions</a></div>
<table class="table table-bordered">
<thead><tr><th scope="col" id="un_1">Code</th><th scope="col" id="un_2">Category</th></tr></thead>
<tbody>
<tr><th id="un_3" headers="un_1">1</th><td headers="un_3 un_2">In core housing need</td></tr>
<tr><th id="un_4" headers="un_1">2</th><td headers="un_4 un_2">Not in core housing need</td></tr>
</tbody></table>
</div></div>
<time property="dateModified">2021-11-01</time>
</main></body></html>
"""

_CATEGORY_DEFINITIONS_HTML = """
<html><body><main role="main">
<h1 id="wb-cont">Classification of core housing need</h1>
<h2 class="bg-def-1">1 - In core housing need</h2>
<p>This category includes private households whose housing falls below a threshold&#46;</p>
<h2 class="bg-def-1">2 - Not in core housing need</h2>
<p>This category includes private households that are not in core housing need&#46;</p>
</main></body></html>
"""

_MULTI_LEVEL_HTML = f"""
<html><body><main role="main">
<h1 id="wb-cont">Classification of Instructional Programs (CIP) Canada 2021 Version 1.0</h1>
<div class="panel-body">
<p class="status"><strong>Status: </strong>This standard was approved on December 14th, 2021.</p>
<p>It is used to classify instructional programs according to field of study.</p>
<h2 class="mrgn-tp-0">Classification structure</h2>
<a class="btn btn-info btn-sm" href="{IMDB}/p3VD.pl?Function=getVD&amp;TVD=1420413&amp;CVD=1420414&amp;CLV=0&amp;MLV=3&amp;D=1">Display definitions</a>
<table><thead><tr><th>Code</th><th>Series</th></tr></thead><tbody>
<tr><th><a href="{IMDB}/p3VD.pl?Function=getVD&amp;TVD=1420413&amp;CPV=01.">01.<span class="wb-inv">Agricultural sciences</span></a></th><td>Agricultural sciences</td></tr>
</tbody></table>
</div>
</main></body></html>
"""

_NOT_FOUND = "https://www.statcan.gc.ca/error-erreur/stc_srvmsg404.html"


async def test_search_reads_kinds_and_subjects_from_the_list(httpx_mock):
    httpx_mock.add_response(url=constants.LIST_URL_EN, html=_LIST_HTML)
    result = await client.search()
    assert result.total_matched == 5
    by_id = {c.concept_id: c for c in result.concepts}
    assert by_id["classification-1323783"].kind == "classification"
    # A lower-case script name (p3vd.pl) is still a classification.
    assert by_id["classification-299389"].title == "Status of tenure of household"
    assert by_id["statistical_unit-78253"].subjects == [
        "Families, households and marital status",
        "Housing",
    ]
    assert by_id["variable-80680"].url == f"{IMDB}/p3Var.pl?Function=DEC&Id=80680"
    assert "5 standard variables" in (result.provenance.coverage or "")


async def test_search_ranks_titles_before_subjects_and_filters(httpx_mock):
    httpx_mock.add_response(url=constants.LIST_URL_EN, html=_LIST_HTML)
    result = await client.search("tenure")
    assert [c.concept_id for c in result.concepts] == ["variable-80680", "classification-299389"]
    # "housing" is in one title and in other rows' subjects only: the title comes first.
    housing = await client.search("housing")
    assert housing.concepts[0].concept_id == "classification-1323783"
    assert housing.total_matched == 4
    units = await client.search(kind="statistical_unit")
    assert [c.concept_id for c in units.concepts] == ["statistical_unit-78253"]
    by_subject = await client.search(subject="immigration")
    assert [c.concept_id for c in by_subject.concepts] == ["variable-85205"]


async def test_search_pages_and_lists_subjects_when_nothing_matches(httpx_mock):
    httpx_mock.add_response(url=constants.LIST_URL_EN, html=_LIST_HTML)
    page = await client.search(limit=2, offset=2)
    assert page.returned_count == 2 and page.total_matched == 5
    assert "offset=4" in (page.provenance.limits or "")
    nothing = await client.search("zzzz")
    assert nothing.total_matched == 0
    assert "Housing" in nothing.subjects


async def test_search_refuses_bad_arguments_and_an_empty_list(httpx_mock):
    with pytest.raises(InvalidInput):
        await client.search(kind="survey")
    with pytest.raises(InvalidInput):
        await client.search(limit=0)
    httpx_mock.add_response(
        url=constants.LIST_URL_EN, html="<html><body><p>Sorry</p></body></html>"
    )
    with pytest.raises(UpstreamError):
        await client.search()


async def test_variable_definition_sections_classifications_and_versions(httpx_mock):
    url = f"{IMDB}/p3Var.pl?Function=DEC&Id=80680"
    httpx_mock.add_response(url=url, html=_VARIABLE_HTML)
    result = await client.get_definition("variable-80680")
    assert result.title == "Tenure of private household"
    assert result.status == (
        "This standard was approved as a departmental standard on May 17, 2010."
    )
    assert [s.heading for s in result.sections] == ["Definition"]
    assert result.sections[0].text.startswith(
        "Tenure refers to whether the household owns or rents their private dwelling.\n"
    )
    assert result.classifications[0].concept_id == "classification-1584151"
    assert result.classifications[0].period == "February 10, 2026 to current"
    assert [v.title for v in result.versions] == ["Tenure of private household", "Tenure"]
    assert result.versions[0].url is None
    assert result.versions[1].url == f"{IMDB}/p3Var.pl?Function=DECI&Id=31999"
    assert result.versions[1].note == "This was the departmental standard."
    assert str(result.date_modified) == "2026-05-07"
    assert result.url == url and url in result.citation
    assert result.provenance.as_of is not None


async def test_one_level_classification_gets_category_definitions(httpx_mock):
    httpx_mock.add_response(
        url=f"{IMDB}/p3VD.pl?Function=getVD&TVD=1323783", html=_CLASSIFICATION_HTML
    )
    httpx_mock.add_response(url=_DEFINITIONS_LINK, html=_CATEGORY_DEFINITIONS_HTML)
    # The page's own URL is accepted in place of the concept_id.
    result = await client.get_definition(f"{IMDB}/p3VD.pl?Function=getVD&TVD=1323783")
    assert result.concept_id == "classification-1323783"
    assert [(c.code, c.name) for c in result.categories] == [
        ("1", "In core housing need"),
        ("2", "Not in core housing need"),
    ]
    assert result.categories[1].definition == (
        "This category includes private households that are not in core housing need."
    )
    assert result.provenance.limits is None


async def test_multi_level_classification_gives_the_top_level_and_says_so(httpx_mock):
    httpx_mock.add_response(
        url=f"{IMDB}/p3VD.pl?Function=getVD&TVD=1420413", html=_MULTI_LEVEL_HTML
    )
    result = await client.get_definition("classification-1420413")
    # The name repeated in the code cell's screen-reader span is not part of the code.
    assert [(c.code, c.name) for c in result.categories] == [("01.", "Agricultural sciences")]
    assert result.categories[0].definition is None
    assert result.description == (
        "It is used to classify instructional programs according to field of study."
    )
    assert "3 levels" in (result.provenance.limits or "")
    assert "rdaas_" in (result.provenance.limits or "")


async def test_french_page_in_windows_1252_keeps_its_accents(httpx_mock):
    page = (
        '<html><body><main><h1 id="wb-cont">Logement privé</h1>'
        '<p class="status"><strong>Statut : </strong>Cette norme a été approuvée.</p>'
        '<h2 class="bg-lgt-h2">Définition</h2><p>Désigne un ensemble de pièces.</p>'
        "</main></body></html>"
    )
    httpx_mock.add_response(
        url=f"{IMDB}/p3Var_f.pl?Function=Unit&Id=78252",
        content=page.encode("cp1252"),
        headers={"content-type": "text/html"},
    )
    result = await client.get_definition("unit-78252", lang="fr")
    assert result.concept_id == "statistical_unit-78252"
    assert result.title == "Logement privé"
    assert result.status == "Cette norme a été approuvée."
    assert result.sections[0].heading == "Définition"
    # say() spaces French punctuation with no-break spaces, so match the words only.
    assert result.citation.startswith("Statistique Canada, «")
    assert "Logement privé" in result.citation and "(unité statistique)" in result.citation


async def test_unknown_id_is_not_found_and_is_not_cached(httpx_mock):
    url = f"{IMDB}/p3Var.pl?Function=DEC&Id=999999999"
    for _ in range(2):
        httpx_mock.add_response(url=url, status_code=302, headers={"location": _NOT_FOUND})
        httpx_mock.add_response(url=_NOT_FOUND, status_code=503, html="<html></html>")
    for _ in range(2):
        with pytest.raises(NotFound, match="no variable with id 999999999"):
            await client.get_definition("variable-999999999")


async def test_a_title_is_not_a_concept_id():
    with pytest.raises(InvalidInput, match="statcan_concepts_search"):
        await client.get_definition("tenure")
    with pytest.raises(InvalidInput):
        await client.get_definition("variable-80680", lang="es")


async def test_cloudflare_challenge_is_reported_as_the_block_it_is(httpx_mock):
    httpx_mock.add_response(
        url=constants.LIST_URL_EN,
        status_code=403,
        headers={"cf-mitigated": "challenge", "content-type": "text/html"},
        html="<html><title>Just a moment...</title></html>",
    )
    with pytest.raises(CloudflareChallenge):
        await client.search("tenure")
