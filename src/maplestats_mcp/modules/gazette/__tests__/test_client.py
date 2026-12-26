"""Tests for modules/gazette/client.py, shaped on live 2026-09-23 pages."""

from __future__ import annotations

from datetime import date

import pytest

from maplestats_mcp.modules.gazette import client, constants
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError

_FEED = b"""<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>
<item><title>Canada Gazette - Part I, September 12, 2026</title>
<link>https://gazette.gc.ca/rp-pr/p1/2026/2026-09-12/html/index-eng.html</link></item>
<item><title>Canada Gazette - Part I, September 19, 2026</title>
<link>https://gazette.gc.ca/rp-pr/p1/2026/2026-09-19/html/index-eng.html</link></item>
</channel></rss>"""
_ISSUE_URL = "https://gazette.gc.ca/rp-pr/p1/2026/2026-09-19/html/index-eng.html"
_ISSUE = """<main>
<h2>Commissions</h2><a href="./commis-eng.html">Commissions</a>
<h3>Canadian International Trade Tribunal</h3><h4>Appeals</h4>
<a href="./commis-eng.html#cs1">Notice No. HA-2026-015</a>
<h2>Government notices</h2><a href="./notice-avis-eng.html">Government notices</a>
<h3>Privy Council Office</h3>
<a href="./notice-avis-eng.html#ne3">Appointment opportunities</a>
<a href="#fn1">footnote *</a>
</main>"""
_SECTION_PAGE = """<main>
<h2 id="ne2">MAJOR PROJECTS OFFICE</h2><p>Deep geological repository.</p>
<h2 id="ne3">PRIVY COUNCIL OFFICE</h2><h4>Appointment opportunities</h4>
<p>The Government of Canada is committed to appointing qualified people.</p>
<ul><li>Chairperson</li></ul>
<h2 id="ne4">NEXT</h2><p>Not part of the notice.</p>
</main>"""


async def test_list_issues_sorts_newest_first(httpx_mock):
    httpx_mock.add_response(url=constants.FEED_URL.format(part=1, lang="eng"), content=_FEED)
    result = await client.list_issues(1, limit=1)
    assert [i.date for i in result.issues] == [date(2026, 9, 19)]
    assert result.total_in_feed > 1
    assert f"most recent of the {result.total_in_feed} issues" in (result.provenance.limits or "")


async def test_get_issue_groups_notices_and_skips_section_links(httpx_mock):
    httpx_mock.add_response(url=_ISSUE_URL, text=_ISSUE)
    issue = await client.get_issue(1, "2026-09-19")
    assert [(n.section, n.organization, n.act, n.title) for n in issue.notices] == [
        (
            "Commissions",
            "Canadian International Trade Tribunal",
            "Appeals",
            "Notice No. HA-2026-015",
        ),
        ("Government notices", "Privy Council Office", None, "Appointment opportunities"),
    ]
    assert issue.notices[1].url.endswith("/2026-09-19/html/notice-avis-eng.html#ne3")


async def test_get_notice_stops_at_next_anchor(httpx_mock):
    page = "https://gazette.gc.ca/rp-pr/p1/2026/2026-09-19/html/notice-avis-eng.html"
    httpx_mock.add_response(url=page, text=_SECTION_PAGE)
    notice = await client.get_notice(page + "#ne3")
    assert notice.title == "PRIVY COUNCIL OFFICE"
    assert notice.text.splitlines() == [
        "Appointment opportunities",
        "The Government of Canada is committed to appointing qualified people.",
        "Chairperson",
    ]


async def test_validation(httpx_mock):
    with pytest.raises(InvalidInput):
        await client.list_issues(3)
    with pytest.raises(InvalidInput):
        await client.get_issue(1, "September 19")
    with pytest.raises(InvalidInput):
        await client.get_notice("https://example.com/notice.html")
    page = "https://gazette.gc.ca/rp-pr/p1/2026/2026-09-19/html/notice-avis-eng.html"
    httpx_mock.add_response(url=page, text=_SECTION_PAGE)
    with pytest.raises(NotFound):
        await client.get_notice(page + "#ne99")


# The Part II feed as served 2026-10-03: the Consolidated Index comes first,
# with a pubDate that is not a publication day and no html/index page.
_FEED_P2 = b"""<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>
<link>https://gazette.gc.ca/rss/p2-eng.xml</link>
<item><title>Canada Gazette - Consolidated Index of Statutory Instruments
(January 1, 1955 to June 30, 2026)</title>
<link>https://gazette.gc.ca/rp-pr/p2/2026/2026-06-30-c2/index-eng.html</link>
<pubDate>Tue, 29 Sep 2026 12:00:00 -0400</pubDate></item>
<item><title>Canada Gazette - Part II, September 23, 2026</title>
<link>https://gazette.gc.ca/rp-pr/p2/2026/2026-09-23/html/index-eng.html</link>
<pubDate>Wed, 23 Sep 2026 12:00:00 -0400</pubDate></item>
</channel></rss>"""

# The Canada.ca not-found template, served with HTTP 200 (live 2026-10-03).
_SOFT_404_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Nous ne pouvons trouver cette page Web (Erreur 404) - Thème Canada.ca /
We couldn't find that Web page (Error 404) - Canada.ca theme</title></head>
<body><main><h1>Nous ne pouvons trouver cette page Web (Erreur 404)</h1>
<ul><li><a href="https://www.canada.ca/fr.html">page d'accueil</a></li></ul>
<h1>We couldn't find that Web page (Error 404)</h1>
<ul><li><a href="https://www.canada.ca/en.html">home page</a></li></ul></main></body></html>"""


async def test_feed_skips_items_that_are_not_issues(httpx_mock):
    httpx_mock.add_response(url=constants.FEED_URL.format(part=2, lang="eng"), content=_FEED_P2)
    result = await client.list_issues(2)
    assert [i.date for i in result.issues] == [date(2026, 9, 23)]


async def test_get_issue_default_opens_latest_real_issue(httpx_mock):
    httpx_mock.add_response(url=constants.FEED_URL.format(part=2, lang="eng"), content=_FEED_P2)
    url = "https://gazette.gc.ca/rp-pr/p2/2026/2026-09-23/html/index-eng.html"
    httpx_mock.add_response(url=url, text=_ISSUE)
    issue = await client.get_issue(2)
    assert issue.date == date(2026, 9, 23)
    assert issue.notices


async def test_soft_404_page_is_not_found(httpx_mock):
    missing = "https://gazette.gc.ca/rp-pr/p1/2026/2026-09-24/html/index-eng.html"
    httpx_mock.add_response(url=missing, text=_SOFT_404_PAGE)
    httpx_mock.add_response(url=_YEAR_P1, text=_YEAR_PAGE)
    with pytest.raises(NotFound):
        await client.get_issue(1, "2026-09-24")
    page = "https://gazette.gc.ca/rp-pr/p1/2026/2026-10-03/html/zzz-eng.html"
    httpx_mock.add_response(url=page, text=_SOFT_404_PAGE)
    with pytest.raises(NotFound):
        await client.get_notice(page)


async def test_french_provenance_and_errors(httpx_mock):
    httpx_mock.add_response(url=constants.FEED_URL.format(part=1, lang="fra"), content=_FEED)
    result = await client.list_issues(1, limit=1, lang="fr")
    assert (
        result.provenance.freshness == "Partie I chaque samedi\xa0; Partie II un mercredi sur deux"
    )
    assert "Avis du site Web du gouvernement du Canada" in (result.provenance.licence or "")
    with pytest.raises(InvalidInput, match=r"^Entrée invalide\xa0: part doit valoir 1 ou 2"):
        await client.list_issues(3, lang="fr")
    with pytest.raises(InvalidInput, match="lien gazette.gc.ca"):
        await client.get_notice("https://example.com/x.html", lang="fr")
    page = "https://gazette.gc.ca/rp-pr/p1/2026/2026-09-19/html/notice-avis-fra.html"
    httpx_mock.add_response(url=page, text=_SECTION_PAGE)
    with pytest.raises(NotFound, match="aucun avis #zz sur la page"):
        await client.get_notice(page + "#zz", lang="fr")


async def test_english_messages_are_unchanged():
    with pytest.raises(InvalidInput, match=r"^part must be 1 or 2, got 3\.$"):
        await client.list_issues(3)


async def test_malformed_feed_raises_upstream_error_and_is_not_cached(httpx_mock):
    url = constants.FEED_URL.format(part=1, lang="eng")
    httpx_mock.add_response(url=url, content=b"<rss><channel><item>")
    with pytest.raises(UpstreamError, match="is not valid XML"):
        await client.list_issues(1)
    # The bad body is forgotten, so the next call reads the repaired feed.
    httpx_mock.add_response(url=url, content=_FEED)
    result = await client.list_issues(1)
    assert result.total_in_feed == 2
    httpx_mock.add_response(
        url=constants.FEED_URL.format(part=1, lang="fra"), content=b"not xml at all"
    )
    with pytest.raises(UpstreamError, match="n'est pas un XML valide"):
        await client.list_issues(1, lang="fr")


# The last notice of a section page has no following h2 with an id to stop it, so
# find_all_next() ran on past </main> and read the footer and navigation into the
# notice. A list item or cell that wraps a paragraph was also emitted twice, once whole
# and once as the paragraph, because only consecutive identical lines were dropped; the
# fix that skipped the inner element ran the parts of the wrapper together instead, so
# each inner text element is now its own line.
_NOTICE_PAGE_URL = "https://gazette.gc.ca/rp-pr/p1/2026/2026-09-19/html/notice-avis-eng.html"
_PAGE_WITH_FOOTER = """<html><body><header><h1>Canada Gazette</h1></header><main>
<h1>Government notices</h1>
<h2 id="ne2">FIRST NOTICE</h2><p>First body.</p>
<h2 id="ne3">LAST NOTICE</h2><p>Last body.</p>
<ul><li><p>Item one</p> extra</li></ul>
<table><tr><td><p>Cell one</p> more</td><td>Cell two</td></tr></table>
</main>
<footer><h3>Contact us</h3><p>Departments and agencies</p>
<p>Date modified: 2026-09-19</p></footer></body></html>"""


async def test_last_notice_stops_at_the_end_of_main(httpx_mock):
    httpx_mock.add_response(url=_NOTICE_PAGE_URL, text=_PAGE_WITH_FOOTER)
    notice = await client.get_notice(_NOTICE_PAGE_URL + "#ne3")
    assert notice.title == "LAST NOTICE"
    assert "Contact us" not in notice.text
    assert "Departments and agencies" not in notice.text
    assert "Date modified" not in notice.text
    assert notice.text.splitlines() == [
        "Last body.",
        "Item one",
        "extra",
        "Cell one",
        "more",
        "Cell two",
    ]


async def test_whole_page_text_does_not_repeat_what_a_wrapping_element_holds(httpx_mock):
    httpx_mock.add_response(url=_NOTICE_PAGE_URL, text=_PAGE_WITH_FOOTER)
    notice = await client.get_notice(_NOTICE_PAGE_URL)
    # Only main is read (no footer), and the paragraphs inside the item and the cell
    # are read once, each on its own line, with the wrapper's own text ("extra") apart.
    assert notice.text.splitlines() == [
        "First body.",
        "Last body.",
        "Item one",
        "extra",
        "Cell one",
        "more",
        "Cell two",
    ]


async def test_issue_page_without_notices_is_an_upstream_error_and_not_cached(httpx_mock):
    # A maintenance page served with 200 has no notice links. It used to be returned as
    # an issue with notices=[] and kept for the page TTL.
    maintenance = "<html><body><main><h1>Scheduled maintenance</h1></main></body></html>"
    httpx_mock.add_response(url=_ISSUE_URL, text=maintenance)
    httpx_mock.add_response(url=_ISSUE_URL, text=_ISSUE)
    with pytest.raises(UpstreamError, match="no notice links"):
        await client.get_issue(1, "2026-09-19")
    assert (await client.get_issue(1, "2026-09-19")).notices
    # The French message follows lang.
    fr_url = _ISSUE_URL.replace("-eng.html", "-fra.html")
    httpx_mock.add_response(url=fr_url, text=maintenance)
    with pytest.raises(UpstreamError, match="aucun lien d'avis"):
        await client.get_issue(1, "2026-09-19", lang="fr")


_NESTED_PAGE = (
    '<main><h2 id="ne3">X</h2><ol><li><p>Item one</p><ol><li>(a) sub one</li>'
    "<li>(b) sub two</li></ol></li></ol><table><tr><td><p>Cell para 1</p>"
    "<p>Cell para 2</p></td></tr></table></main>"
)


async def test_nested_text_elements_each_keep_their_own_line(httpx_mock):
    # A wrapper's joined text ran its parts together: "Item one(a) sub one(b) sub two"
    # and "Cell para 1Cell para 2".
    httpx_mock.add_response(url=_NOTICE_PAGE_URL, text=_NESTED_PAGE)
    expected = ["Item one", "(a) sub one", "(b) sub two", "Cell para 1", "Cell para 2"]
    assert (await client.get_notice(_NOTICE_PAGE_URL + "#ne3")).text.splitlines() == expected
    # The same page read whole, with no anchor.
    assert (await client.get_notice(_NOTICE_PAGE_URL)).text.splitlines() == expected


async def test_line_breaks_split_words_but_inline_tags_do_not(httpx_mock):
    page = (
        '<main><h2 id="ne3">X</h2><p>Line one<br>line two</p>'
        "<p>Notice that <strong>ACME</strong>, a corporation, applies.</p></main>"
    )
    httpx_mock.add_response(url=_NOTICE_PAGE_URL, text=page)
    notice = await client.get_notice(_NOTICE_PAGE_URL + "#ne3")
    assert notice.text.splitlines() == [
        "Line one line two",
        "Notice that ACME, a corporation, applies.",
    ]


# Canada.ca (WET) pages put the page-details block inside <main>, after the last
# notice: stopping at </main> removes the footer but not "Date modified".
_WET_PAGE = """<html><body><main property="mainContentOfPage" class="container">
<h2 id="ne2">FIRST NOTICE</h2><p>First body.</p>
<h2 id="ne3">LAST NOTICE</h2><p>Last body.</p>
<section class="pagedetails"><h2 class="wb-inv">Page details</h2>
<div class="row"><div class="col-sm-6"><p>Report a problem on this page</p></div></div>
<dl id="wb-dtmd"><dt>Date modified:</dt><dd><time property="dateModified">2026-09-19</time>
</dd></dl></section></main>
<footer id="wb-info"><h3>Contact us</h3><p>Departments and agencies</p></footer>
</body></html>"""


async def test_wet_page_details_inside_main_are_not_notice_text(httpx_mock):
    httpx_mock.add_response(url=_NOTICE_PAGE_URL, text=_WET_PAGE)
    last = await client.get_notice(_NOTICE_PAGE_URL + "#ne3")
    assert last.text.splitlines() == ["Last body."]
    whole = await client.get_notice(_NOTICE_PAGE_URL)
    assert whole.text.splitlines() == ["First body.", "Last body."]


async def test_an_unchecked_read_does_not_poison_the_checked_issue_fetch(httpx_mock):
    # get_notice given an issue's index page caches it with no check. get_issue, which
    # checks for notice links, must not be served that copy: a maintenance page cached
    # by the first read made get_issue fail for the whole TTL.
    maintenance = "<html><body><main><h1>Scheduled maintenance</h1></main></body></html>"
    httpx_mock.add_response(url=_ISSUE_URL, text=maintenance)
    httpx_mock.add_response(url=_ISSUE_URL, text=_ISSUE)
    await client.get_notice(_ISSUE_URL)
    issue = await client.get_issue(1, "2026-09-19")
    assert issue.notices


# --- extra editions, as served 2026-12-26 -----------------------------------------------

_YEAR_P1 = "https://gazette.gc.ca/rp-pr/p1/2026/index-eng.html"
_YEAR_PAGE = """<main><table>
<tr><td><a href="/rp-pr/p1/2026/2026-12-21-x10/html/extra10-eng.html">extra number 10</a></td>
<td><a href="/rp-pr/p1/2026/2026-12-21-x10/pdf/g1-160x10.pdf">extra number 10 (203KB)</a></td></tr>
<tr><td><a href="/rp-pr/p1/2026/2026-12-19/html/index-eng.html">number 51</a></td></tr>
</table></main>"""
_EXTRA_URL = "https://gazette.gc.ca/rp-pr/p1/2026/2026-12-21-x10/html/extra10-eng.html"
_EXTRA_PAGE = """<main><h1 id="wb-cont">Canada Gazette, Part I, Volume 160, Extra Number 10</h1>
<p>December 21, 2026</p><h2 id="e01">OFFICE OF THE CHIEF ELECTORAL OFFICER</h2>
<h3>CANADA ELECTIONS ACT</h3><h4>Return of members elected at the by-elections</h4>
<p>Notice is hereby given.</p>
<h2 id="rias">EXPLANATORY NOTE</h2><h3>Proposal</h3><h4>Effects</h4></main>"""
_FEED_EXTRAS = b"""<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>
<item><title>Canada Gazette - Part I, extra number 10</title>
<link>https://gazette.gc.ca/rp-pr/p1/2026/2026-12-21-x10/html/extra10-eng.html</link></item>
<item><title>Canada Gazette - 3rd Quarterly Index</title>
<link>https://gazette.gc.ca/rp-pr/p1/2026/indexq3-eng.html</link></item>
<item><title>Canada Gazette - Part I, December 19, 2026</title>
<link>https://gazette.gc.ca/rp-pr/p1/2026/2026-12-19/html/index-eng.html</link></item>
</channel></rss>"""


async def test_extra_editions_are_listed_with_their_number(httpx_mock):
    httpx_mock.add_response(url=constants.FEED_URL.format(part=1, lang="eng"), content=_FEED_EXTRAS)
    result = await client.list_issues(1, limit=1)
    assert [(i.date, i.extra) for i in result.issues] == [(date(2026, 12, 21), 10)]
    assert result.total_in_feed == 2
    assert "2 issues in the feed (1 of them extra editions)" in (result.provenance.limits or "")


async def test_a_part_two_extra_edition_is_one_issue(httpx_mock):
    # One feed item per instrument; the feed writes the folder with and without the hyphen.
    links = ["2025-03-15x2/html/sor-dors107-eng.html", "2025-03-15x2/html/sor-dors108-eng.html"]
    items = "".join(
        f"<item><title>Extra number 2</title><link>https://gazette.gc.ca/rp-pr/p2/2025/{link}"
        "</link></item>"
        for link in links
    )
    feed = f"<rss><channel>{items}</channel></rss>".encode()
    httpx_mock.add_response(url=constants.FEED_URL.format(part=2, lang="eng"), content=feed)
    result = await client.list_issues(2)
    assert [(i.date, i.extra) for i in result.issues] == [(date(2025, 3, 15), 2)]


@pytest.mark.parametrize("issue_date", ["2026-12-21", "2026-12-21-x10"])
async def test_get_issue_opens_an_extra_edition(httpx_mock, issue_date):
    if issue_date == "2026-12-21":
        regular = "https://gazette.gc.ca/rp-pr/p1/2026/2026-12-21/html/index-eng.html"
        httpx_mock.add_response(url=regular, text=_SOFT_404_PAGE)
    httpx_mock.add_response(url=_YEAR_P1, text=_YEAR_PAGE)
    httpx_mock.add_response(url=_EXTRA_URL, text=_EXTRA_PAGE)
    issue = await client.get_issue(1, issue_date)
    assert (issue.date, issue.extra, issue.url) == (date(2026, 12, 21), 10, _EXTRA_URL)
    notice, note = issue.notices
    assert (note.title, note.act) == ("EXPLANATORY NOTE", None)
    assert notice.title == "Return of members elected at the by-elections"
    assert notice.organization == "OFFICE OF THE CHIEF ELECTORAL OFFICER"
    assert notice.act == "CANADA ELECTIONS ACT"
    httpx_mock.add_response(url=_EXTRA_URL, text=_EXTRA_PAGE)
    text = await client.get_notice(notice.url)
    assert "Notice is hereby given." in text.text


async def test_every_instrument_of_a_part_two_extra_is_returned(httpx_mock):
    base = "https://gazette.gc.ca/rp-pr/p2/2025/"
    names = ["2025-03-24-x3/html/si-tr57-eng.html", "2025-03-24-x3/html/si-tr58-eng.html"]
    links = "".join(f'<a href="/rp-pr/p2/2025/{name}">SI</a>' for name in names)
    httpx_mock.add_response(url=base + "index-eng.html", text=f"<main>{links}</main>")
    for name in names:
        page = f"<main><h1>Proclamation {name[-10:-9]}</h1><h2 id='a'>A</h2></main>"
        httpx_mock.add_response(url=base + name, text=page)
    issue = await client.get_issue(2, "2025-03-24-x3")
    assert [n.title for n in issue.notices] == ["Proclamation 7", "Proclamation 8"]
    assert issue.extra == 3 and issue.url == base + "index-eng.html"


async def test_an_extra_number_the_date_does_not_have_is_not_found(httpx_mock):
    httpx_mock.add_response(url=_YEAR_P1, text=_YEAR_PAGE)
    with pytest.raises(NotFound, match="extra edition number 9"):
        await client.get_issue(1, "2026-12-21-x9")


async def test_the_default_issue_is_the_latest_regular_one(httpx_mock):
    httpx_mock.add_response(url=constants.FEED_URL.format(part=1, lang="eng"), content=_FEED_EXTRAS)
    url = "https://gazette.gc.ca/rp-pr/p1/2026/2026-12-19/html/index-eng.html"
    httpx_mock.add_response(url=url, text=_ISSUE)
    issue = await client.get_issue(1)
    assert issue.date == date(2026, 12, 19) and issue.extra is None
