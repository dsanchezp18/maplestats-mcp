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


async def test_search_pages_and_lists_subjects_when_nothing_matches(httpx_mock):
    httpx_mock.add_response(url=constants.LIST_URL_EN, html=_LIST_HTML)
    page = await client.search(limit=2, offset=2)
    assert page.returned_count == 2 and page.total_matched == 5
    assert "offset=4" in (page.provenance.limits or "")
    nothing = await client.search("zzzz")
    assert nothing.total_matched == 0
    assert "Housing" in nothing.subjects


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


async def test_a_query_that_matches_nothing_is_retried_on_word_stems(httpx_mock):
    httpx_mock.add_response(url=constants.LIST_URL_EN, html=_LIST_HTML)
    result = await client.search("immigrants")
    assert [c.concept_id for c in result.concepts] == ["variable-85205"]
    assert "word stems" in (result.provenance.limits or "")
