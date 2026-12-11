"""Tests for the House of Commons recorded votes against responses saved 2026-11-28.

Every fixture is cut from a live response, byte for byte, with whole elements kept or left
out and none edited:

- votes_45_1_{en,fr}.xml: 7 of the 209 votes of session 45-1 (209 C-28 second reading; 208 a
  ways and means motion; 205 a lost opposition motion; 180 Bill S-210; 103 a private
  member's motion; 94 the tie; 1 the first vote). votes_44_1_en.xml, votes_40_3_en.xml,
  votes_42_1_en.xml (870 to 872 and 1379: 871 has blank totals) and votes_40_1_en.xml (the
  whole feed, one vote) are cuts of those sessions' lists.
- vote_45_1_209_{en,fr}.xml: 8 of the 330 ballots of vote 209, so the House's totals (196
  yeas, 130 nays, 4 paired) are more than these ballots show. vote_44_1_1_en.xml has a member
  surnamed Green (NDP) and two Green Party members; vote_40_3_100_en.xml an "Independent" and an
  "Independent Conservative"; vote_45_1_1_en.xml Chris d'Entremont as a Conservative, before he
  crossed. vote_45_1_94_en.xml.gz is the whole real ballots file of the tied vote (338
  ballots, gzipped), where the totals and the ballots must agree; vote_42_1_871_en.xml is the
  real, empty answer for 42-1 vote 871.
- member_votes_89156_{en,fr}.xml: 8 of Ziad Aboultaif's 208 votes in 45-1;
  member_votes_49344_en.xml 3 of Chris d'Entremont's 209, which carry his current caucus on
  vote 1; member_votes_empty_en.xml is the real answer for person 9 (no vote since 2004).
  member_votes_25524_44_1_en.xml has 2 of Pierre Poilievre's 886 votes in 44-1, whose rows all
  print the riding he holds now (Battle River-Crowfoot, Alberta); vote_44_1_1_poilievre_en.xml
  is his one ballot on 44-1 vote 1 (Carleton, Ontario, where he sat then).
  member_votes_58733_44_1_en.xml has 2 of Justin Trudeau's 784 votes in 44-1, whose rows all
  print Liberal, Papineau, Quebec: the last seat he held (until 2025-04-27), as he is a former
  member.
- votes_menu_{en,fr}.html: the session menu of the votes page, as the page has it (its CRLF
  line ends turned into LF).
"""

from __future__ import annotations

import gzip
import re
from pathlib import Path

import httpx
import pytest

from maplestats_mcp.modules.ourcommons import client, constants, tools, votes
from maplestats_mcp.modules.ourcommons.schemas import MemberVotes
from maplestats_mcp.shared import cache as cache_module
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError, UpstreamUnavailable

_HERE = Path(__file__).parent
BOMB = b"""<?xml version="1.0"?>
<!DOCTYPE lolz [
 <!ENTITY lol "lol">
 <!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">
]>
<lolz>&lol2;</lolz>"""
# The House's answer for a session, vote or person it has nothing for (HTTP 200, no row).
EMPTY_LIST = (
    b'<ArrayOfVote xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
    b'xmlns:xsd="http://www.w3.org/2001/XMLSchema" />'
)
MAINTENANCE = b"<!DOCTYPE html><html><body><p>Down for maintenance<br></body></html>"


def _bytes(name: str) -> bytes:
    return (_HERE / name).read_bytes()


@pytest.fixture(autouse=True)
def _clear_cache():
    cache_module._caches.clear()
    yield


def _menu(httpx_mock, lang="en"):
    httpx_mock.add_response(
        url=constants.VOTES_PAGE.format(lang=lang), content=_bytes(f"votes_menu_{lang}.html")
    )


def _list_url(session, lang="en"):
    return f"{constants.VOTES_URL.format(lang=lang)}?s={session}"


def _ballots_url(session, number, lang="en"):
    parliament, part = session.split("-")
    return constants.VOTE_DETAIL_URL.format(
        lang=lang, parliament=parliament, session=part, number=number
    )


def _member_url(person_id, session, lang="en"):
    return f"{constants.MEMBER_VOTES_URL.format(lang=lang, person_id=person_id)}?s={session}"


def _list(httpx_mock, session="45-1", lang="en", name=None):
    httpx_mock.add_response(
        url=_list_url(session, lang),
        content=_bytes(name or f"votes_{session.replace('-', '_')}_{lang}.xml"),
    )


# ---- the list of votes -----------------------------------------------------------------


async def test_list_the_current_session(httpx_mock):
    _menu(httpx_mock)
    _list(httpx_mock)
    out = await votes.list_votes()
    assert out.session == "45-1" and out.total_matches == 7 and not out.truncated
    assert [v.vote_number for v in out.votes] == [209, 208, 205, 180, 103, 94, 1]
    first = out.votes[0]
    assert (first.subject, first.result, first.bill) == (
        "2nd reading of Bill C-28, An Act to amend the Aeronautics Act and other Acts",
        "Agreed To",
        "C-28",
    )
    assert (first.yeas, first.nays, first.paired) == (196, 130, 4)
    assert first.vote_type == "Legislative Process" and first.session == "45-1"
    assert first.date.isoformat() == "2026-11-26" and first.decided_at.hour == 15
    assert first.url == "https://www.ourcommons.ca/members/en/votes/45/1/209"
    # A motion has no bill number in the feed: empty, not "".
    assert {v.vote_number: v.bill for v in out.votes} == {
        209: "C-28",
        208: None,
        205: None,
        180: "S-210",
        103: None,
        94: None,
        1: None,
    }
    assert [(t.name, t.votes) for t in out.by_result] == [
        ("Agreed To", 5),
        ("Negatived", 1),
        ("Tie", 1),
    ]
    assert {t.name: t.votes for t in out.by_type}["Supply"] == 1
    assert out.provenance.licence and "Speaker's permission" in out.provenance.licence
    assert out.provenance.url == _list_url("45-1")
    assert "7 recorded votes, 2025-05-29 to 2026-11-26" in (out.provenance.freshness or "")


async def test_the_session_menu_names_the_sessions_and_the_current_one(httpx_mock):
    _menu(httpx_mock)
    _list(httpx_mock)
    out = await votes.list_votes()
    menu = out.sessions_available
    assert [s.session for s in menu][:3] == ["45-1", "44-1", "43-2"] and len(menu) == 13
    assert [s.session for s in menu if s.current] == ["45-1"]
    assert menu[-1].session == "38-1" and (menu[-1].parliament, menu[-1].session_number) == (38, 1)
    assert menu[0].label == "45th Parliament, 1st Session (Monday, May 26, 2025 to present)"


async def test_list_in_french_reads_the_french_feed(httpx_mock):
    _menu(httpx_mock, "fr")
    _list(httpx_mock, lang="fr")
    out = await votes.list_votes(lang="fr")
    first = out.votes[0]
    assert first.result == "Adoptée" and first.vote_type == "Processus législatif"
    assert first.subject.startswith("2e lecture du projet de loi C-28, Loi modifiant la Loi sur")
    assert first.url == "https://www.noscommunes.ca/deputes/fr/votes/45/1/209"
    assert {t.name for t in out.by_result} == {"Adoptée", "Rejetée", "Égalité"}
    # The menu text is the House's own French, with its superscripts folded in ("45e", "1re").
    assert out.sessions_available[0].label == (
        "45e législature, 1re session (lundi 26 mai 2025 - présent)"
    )
    assert out.provenance.lang == "fr" and "Autorisation du Président" in (
        out.provenance.licence or ""
    )
    assert out.provenance.url == _list_url("45-1", "fr")


async def test_list_filters_by_bill_in_any_spelling(httpx_mock):
    _menu(httpx_mock)
    _list(httpx_mock)
    for spelling in ("C-28", "c28", "c-028", " Bill C-28 "):
        out = await votes.list_votes(bill=spelling)
        assert [v.vote_number for v in out.votes] == [209], spelling
    assert [v.vote_number for v in (await votes.list_votes(bill="S-210")).votes] == [180]
    assert (await votes.list_votes(bill="C-2")).total_matches == 0
    with pytest.raises(InvalidInput, match="'C-28' or 'S-2'"):
        await votes.list_votes(bill="the budget bill")


async def test_list_filters_by_result_in_both_languages(httpx_mock):
    _menu(httpx_mock)
    _list(httpx_mock)
    ids = lambda out: [v.vote_number for v in out.votes]
    assert ids(await votes.list_votes(result="negatived")) == [205]
    assert ids(await votes.list_votes(result="Rejetée")) == [205]
    assert ids(await votes.list_votes(result="defeated")) == [205]
    assert ids(await votes.list_votes(result="Tie")) == [94]
    assert ids(await votes.list_votes(result="égalité")) == [94]
    assert ids(await votes.list_votes(result="adopted")) == [209, 208, 180, 103, 1]
    with pytest.raises(InvalidInput, match="not a result"):
        await votes.list_votes(result="maybe")


async def test_keyword_is_whole_words_ignoring_case_and_accents(httpx_mock):
    _menu(httpx_mock, "fr")
    _list(httpx_mock, lang="fr")
    ids = lambda out: [v.vote_number for v in out.votes]
    # "l'aéronautique" holds the word "aéronautique"; the keyword has no accent and a
    # different case.
    assert ids(await votes.list_votes(keyword="AERONAUTIQUE", lang="fr")) == [209]
    assert ids(await votes.list_votes(keyword="projet de loi C-28", lang="fr")) == [209]
    # Part of a word is not the word: "lecture" is a word of the subject, "lect" is not.
    assert ids(await votes.list_votes(keyword="lecture", lang="fr")) == [209, 180]
    assert ids(await votes.list_votes(keyword="lect", lang="fr")) == []
    with pytest.raises(InvalidInput, match="ne contient aucun mot"):
        await votes.list_votes(keyword="--", lang="fr")
    with pytest.raises(InvalidInput, match="no word to look for"):
        await votes.list_votes(keyword="--")


async def test_keyword_phrase_must_be_whole_words_in_order(httpx_mock):
    _menu(httpx_mock)
    _list(httpx_mock)
    ids = lambda out: [v.vote_number for v in out.votes]
    assert ids(await votes.list_votes(keyword="public accounts")) == [94]
    assert ids(await votes.list_votes(keyword="accounts public")) == []
    # "Account" is not "Accounts".
    assert ids(await votes.list_votes(keyword="account")) == []
    assert ids(await votes.list_votes(keyword="ways and means")) == [208]


async def test_list_filters_by_date_range_inclusively(httpx_mock):
    _menu(httpx_mock)
    _list(httpx_mock)
    ids = lambda out: [v.vote_number for v in out.votes]
    assert ids(await votes.list_votes(start_date="2026-11-25", end_date="2026-11-26")) == [
        209,
        208,
        205,
    ]
    assert ids(await votes.list_votes(end_date="2025-05-29")) == [1]
    empty = await votes.list_votes(start_date="2020-01-01", end_date="2020-02-01")
    assert empty.total_matches == 0
    assert "No vote in session 45-1 matches" in (empty.provenance.coverage or "")
    assert "2025-05-29 to 2026-11-26" in (empty.provenance.coverage or "")
    with pytest.raises(InvalidInput, match="after end_date"):
        await votes.list_votes(start_date="2026-12-01", end_date="2026-11-01")
    with pytest.raises(InvalidInput, match="date like 2026-11-26"):
        await votes.list_votes(start_date="yesterday")


async def test_limit_cuts_the_list_and_says_how_to_narrow(httpx_mock):
    _menu(httpx_mock)
    _list(httpx_mock)
    out = await votes.list_votes(limit=2)
    assert [v.vote_number for v in out.votes] == [209, 208]
    assert (out.total_matches, out.returned_count, out.truncated) == (7, 2, True)
    # The tallies cover every match, not the two rows.
    assert sum(t.votes for t in out.by_result) == 7
    assert "newest 2 of 7" in (out.provenance.limits or "")
    assert "narrow with start_date, end_date, result, keyword or bill" in (
        out.provenance.limits or ""
    )
    for bad in (0, constants.VOTES_LIMIT_MAX + 1):
        with pytest.raises(InvalidInput, match="limit must be 1 to 300"):
            await votes.list_votes(limit=bad)


async def test_an_older_session_is_read_from_its_own_feed(httpx_mock):
    _menu(httpx_mock)
    _list(httpx_mock, "40-1", name="votes_40_1_en.xml")
    out = await votes.list_votes(session="40-1")
    assert out.session == "40-1" and out.total_matches == 1
    only = out.votes[0]
    assert (only.vote_number, only.result, only.bill, only.yeas) == (1, "Negatived", None, 48)
    assert only.date.isoformat() == "2008-11-24"


async def test_a_listed_session_without_votes_is_an_empty_list_not_an_error(httpx_mock):
    # The House answers an unknown session with the same empty array (see the next test),
    # so a session in its menu with no vote yet (a new one) is told apart by the menu.
    _menu(httpx_mock)
    httpx_mock.add_response(url=_list_url("45-1"), content=EMPTY_LIST)
    out = await votes.list_votes()
    assert out.total_matches == 0 and out.votes == [] and out.by_result == []
    assert "no recorded vote yet" in (out.provenance.freshness or "")


async def test_an_unknown_session_is_not_found_and_names_the_sessions_with_votes(httpx_mock):
    # Live 2026-11-28: ?s=99-9, ?s=44-2 and ?s=garbage all answered 200 with the empty array.
    # A session the menu does not list is asked of its own feed (the menu can be hours old);
    # an empty array there is what makes it NotFound, and the menu supplies the names.
    httpx_mock.add_response(
        url=constants.VOTES_PAGE.format(lang="en"), content=_bytes("votes_menu_en.html")
    )
    httpx_mock.add_response(
        url=constants.VOTES_PAGE.format(lang="fr"), content=_bytes("votes_menu_fr.html")
    )
    for session, lang in (("99-9", "en"), ("44-2", "en"), ("99-9", "fr")):
        httpx_mock.add_response(url=_list_url(session, lang), content=EMPTY_LIST)
    with pytest.raises(NotFound, match=r"session 99-9; sessions with votes: 45-1, 44-1, 43-2"):
        await votes.list_votes(session="99-9")
    with pytest.raises(NotFound, match="session 44-2"):
        await votes.list_votes(session="44-2")
    with pytest.raises(NotFound, match="aucun vote pour la session 99-9"):
        await votes.list_votes(session="99-9", lang="fr")


async def test_a_malformed_session_is_refused_before_any_request(httpx_mock):
    for bad in ("abc", "45", "45-", "45th-1st", "100-1"):
        with pytest.raises(InvalidInput, match="'45-1'"):
            await votes.list_votes(session=bad)
    # French typography puts no-break spaces inside the guillemets; the form is what matters.
    with pytest.raises(InvalidInput, match="doit avoir la forme"):
        await votes.get_vote("x", 1, lang="fr")
    assert httpx_mock.get_requests() == []


async def test_session_spelling_is_normalised(httpx_mock):
    _menu(httpx_mock)
    _list(httpx_mock, "40-1", name="votes_40_1_en.xml")
    assert (await votes.list_votes(session=" 40 - 01 ")).session == "40-1"


async def test_a_second_identical_call_is_served_from_the_cache(httpx_mock):
    _menu(httpx_mock)
    _list(httpx_mock)
    first = await votes.list_votes(limit=3)
    again = await votes.list_votes(limit=1, bill="C-28")
    assert not first.provenance.cached and again.provenance.cached
    assert len(httpx_mock.get_requests()) == 2


# ---- what a bad answer is ----------------------------------------------------------------


async def test_a_200_that_is_not_xml_is_an_upstream_error_and_is_not_cached(httpx_mock):
    _menu(httpx_mock)
    httpx_mock.add_response(url=_list_url("45-1"), content=MAINTENANCE)
    _list(httpx_mock)
    with pytest.raises(UpstreamError, match="returned no XML") as caught:
        await votes.list_votes()
    assert not isinstance(caught.value, NotFound)
    # The maintenance page was not kept: the next call asks again and gets the votes.
    assert (await votes.list_votes()).total_matches == 7


async def test_xml_that_is_not_the_votes_list_is_an_upstream_error(httpx_mock):
    _menu(httpx_mock)
    httpx_mock.add_response(url=_list_url("45-1"), content=_bytes("members_en.xml"))
    with pytest.raises(
        UpstreamError, match="ArrayOfMemberOfParliament document, not the list of votes"
    ):
        await votes.list_votes()


async def test_a_vote_row_without_a_number_is_an_upstream_error(httpx_mock):
    _menu(httpx_mock)
    body = _bytes("votes_40_1_en.xml").replace(
        b"<DecisionDivisionNumber>1</DecisionDivisionNumber>", b"<DecisionDivisionNumber />"
    )
    httpx_mock.add_response(url=_list_url("40-1"), content=body)
    with pytest.raises(UpstreamError, match="no DecisionDivisionNumber"):
        await votes.list_votes(session="40-1")


async def test_xml_with_entity_declarations_is_refused_not_expanded(httpx_mock):
    _menu(httpx_mock)
    httpx_mock.add_response(url=_list_url("45-1"), content=BOMB)
    httpx_mock.add_response(url=_ballots_url("45-1", 209), content=BOMB)
    httpx_mock.add_response(url=_member_url(89156, "45-1"), content=BOMB)
    with pytest.raises(UpstreamError, match="returned no XML"):
        await votes.list_votes()
    _list(httpx_mock)
    with pytest.raises(UpstreamError, match="returned no XML") as caught:
        await votes.get_vote("45-1", 209)
    assert not isinstance(caught.value, NotFound)
    with pytest.raises(UpstreamError, match="returned no XML"):
        await votes.get_member_votes(89156)


async def test_http_errors_are_typed(httpx_mock):
    _menu(httpx_mock)
    # 403 is what the House gave this project's network on 2026-10-10: an upstream fault.
    httpx_mock.add_response(url=_list_url("45-1"), status_code=403, text="blocked")
    with pytest.raises(UpstreamError, match="HTTP 403"):
        await votes.list_votes()
    httpx_mock.add_response(url=_list_url("44-1"), status_code=302, headers={"location": "/error"})
    with pytest.raises(NotFound):
        await votes.list_votes(session="44-1")


async def test_a_votes_page_without_the_session_menu_is_an_upstream_error(httpx_mock):
    httpx_mock.add_response(url=constants.VOTES_PAGE.format(lang="en"), content=MAINTENANCE)
    httpx_mock.add_response(
        url=constants.VOTES_PAGE.format(lang="en"), content=_bytes("votes_menu_en.html")
    )
    _list(httpx_mock)
    with pytest.raises(UpstreamError, match="lists no sessions"):
        await votes.list_votes()
    # The failure is remembered for a couple of minutes, so a second call is refused from
    # memory (no new request) instead of asking a page that is down again.
    with pytest.raises(UpstreamError, match="lists no sessions"):
        await votes.list_votes()
    assert len(httpx_mock.get_requests()) == 1
    # Once that memory is gone the page is asked again, and its menu is read and kept.
    cache_module._caches.clear()
    assert (await votes.list_votes()).session == "45-1"


_MENU_FAULTS = {
    # The votes page is HTML; each of these can happen while the XML feeds keep working.
    "http-403": lambda mock, url: mock.add_response(
        url=url, status_code=403, text="blocked", is_reusable=True
    ),
    "page-moved": lambda mock, url: mock.add_response(
        url=url, status_code=404, text="gone", is_reusable=True
    ),
    "no-menu-in-page": lambda mock, url: mock.add_response(
        url=url, content=MAINTENANCE, is_reusable=True
    ),
    "timeout": lambda mock, url: mock.add_exception(
        httpx.ReadTimeout("slow"), url=url, is_reusable=True
    ),
}


@pytest.mark.parametrize("fault", _MENU_FAULTS)
async def test_a_session_given_in_full_is_read_when_the_session_menu_cannot_be_read(
    httpx_mock, fault
):
    # An explicit session needs no menu: its own feed says whether it has votes, so a menu
    # that fails must not fail the call. Each tool goes on without it.
    _MENU_FAULTS[fault](httpx_mock, constants.VOTES_PAGE.format(lang="en"))
    _list(httpx_mock)
    httpx_mock.add_response(url=_ballots_url("45-1", 209), content=_bytes("vote_45_1_209_en.xml"))
    httpx_mock.add_response(
        url=_member_url(89156, "45-1"), content=_bytes("member_votes_89156_en.xml")
    )
    out = await votes.list_votes(session="45-1")
    assert out.session == "45-1" and out.total_matches == 7 and out.sessions_available == []
    assert "session menu could not be read" in (out.provenance.limits or "")
    detail = await votes.get_vote("45-1", 209)
    assert detail.ballots_published == 8 and detail.provenance.limits is not None
    member = await votes.get_member_votes(89156, session=" 45 - 1 ")
    assert (member.session, member.votes_recorded) == ("45-1", 8)

    # A session that does not exist is still NotFound, with what could not be decided.
    httpx_mock.add_response(url=_list_url("99-9"), content=EMPTY_LIST)
    httpx_mock.add_response(
        url=_member_url(89156, "99-9"), content=_bytes("member_votes_empty_en.xml")
    )
    for call in (
        votes.list_votes(session="99-9"),
        votes.get_vote("99-9", 1),
        votes.get_member_votes(89156, session="99-9"),
    ):
        with pytest.raises(NotFound, match="no votes for session 99-9; the House's session menu"):
            await call
    assert not any("roles" in str(r.url) for r in httpx_mock.get_requests())


async def test_the_session_menu_failing_is_said_in_french_too(httpx_mock):
    httpx_mock.add_response(
        url=constants.VOTES_PAGE.format(lang="fr"), status_code=403, text="blocked"
    )
    _list(httpx_mock, lang="fr")
    out = await votes.list_votes(session="45-1", lang="fr")
    assert out.total_matches == 7 and out.sessions_available == []
    assert "menu des sessions de la Chambre n'a pas pu être lu" in (out.provenance.limits or "")


@pytest.mark.parametrize("fault", ["http-403", "timeout"])
async def test_a_menu_that_failed_is_not_asked_again_for_a_few_minutes(httpx_mock, fault):
    # A page that hangs costs 3 attempts of up to 60 s: every call during the outage paid that
    # before reading the session it was given in full without the menu.
    page = constants.VOTES_PAGE.format(lang="en")
    _MENU_FAULTS[fault](httpx_mock, page)
    _list(httpx_mock)
    httpx_mock.add_response(url=_ballots_url("45-1", 209), content=_bytes("vote_45_1_209_en.xml"))
    httpx_mock.add_response(
        url=_member_url(89156, "45-1"), content=_bytes("member_votes_89156_en.xml")
    )

    def menu_requests() -> int:
        return sum(str(request.url) == page for request in httpx_mock.get_requests())

    await votes.list_votes(session="45-1")
    asked = menu_requests()
    assert asked >= 1
    await votes.get_vote("45-1", 209)
    await votes.get_member_votes(89156, session="45-1")
    with pytest.raises((UpstreamError, UpstreamUnavailable)):
        await votes.list_votes()
    assert menu_requests() == asked


@pytest.mark.parametrize(
    ("fault", "error"),
    [
        ("http-403", UpstreamError),
        ("page-moved", UpstreamError),
        ("no-menu-in-page", UpstreamError),
        ("timeout", UpstreamUnavailable),
    ],
)
async def test_without_a_session_a_menu_that_cannot_be_read_is_an_upstream_fault(
    httpx_mock, fault, error
):
    # The current session is only known from the menu, so there is nothing to fall back on.
    # A page that moved is the House's fault, not a record the caller named that is missing.
    _MENU_FAULTS[fault](httpx_mock, constants.VOTES_PAGE.format(lang="en"))
    with pytest.raises(error) as caught:
        await votes.list_votes()
    assert type(caught.value) is error and not isinstance(caught.value, NotFound)


async def test_a_session_the_cached_menu_lacks_is_read_from_its_own_feed(httpx_mock):
    # The menu is cached for hours, so a session that began since is not in it yet; its feed
    # has the votes, and refusing it would be wrong.
    stale = re.sub(
        r'<li role="none">\s*<a[^>]*data-value="45-1".*?</a>\s*</li>',
        "",
        _bytes("votes_menu_en.html").decode("utf-8"),
        flags=re.DOTALL,
    )
    assert 'data-value="45-1"' not in stale and 'data-value="44-1"' in stale
    httpx_mock.add_response(url=constants.VOTES_PAGE.format(lang="en"), content=stale.encode())
    _list(httpx_mock)
    httpx_mock.add_response(
        url=_member_url(89156, "45-1"), content=_bytes("member_votes_89156_en.xml")
    )
    out = await votes.list_votes(session="45-1")
    assert out.session == "45-1" and out.total_matches == 7
    assert "45-1" not in [s.session for s in out.sessions_available]
    assert out.provenance.limits is None
    member = await votes.get_member_votes(89156, session="45-1")
    assert member.votes_recorded == 8


# ---- one vote with its ballots -----------------------------------------------------------


def _vote_209(httpx_mock, lang="en"):
    _menu(httpx_mock, lang)
    _list(httpx_mock, lang=lang)
    httpx_mock.add_response(
        url=_ballots_url("45-1", 209, lang), content=_bytes(f"vote_45_1_209_{lang}.xml")
    )


async def test_get_vote_with_ballots_and_counts_by_party(httpx_mock):
    _vote_209(httpx_mock)
    out = await votes.get_vote("45-1", 209)
    assert (out.session, out.vote_number, out.result, out.bill) == (
        "45-1",
        209,
        "Agreed To",
        "C-28",
    )
    assert out.subject.startswith("2nd reading of Bill C-28")
    assert (out.yeas, out.nays, out.paired) == (196, 130, 4)
    assert out.ballots_published == 8 and out.matching.total == 8
    assert [(b.last_name, b.party, b.province, b.vote, b.position) for b in out.ballots[:2]] == [
        ("Aboultaif", "Conservative", "Alberta", "Nay", "nay"),
        ("Acan", "Liberal", "Ontario", "Yea", "yea"),
    ]
    assert out.ballots[0].constituency == "Edmonton Manning" and out.ballots[0].person_id == 89156
    table = {p.party: (p.yeas, p.nays, p.paired, p.total) for p in out.by_party}
    assert table == {
        "Conservative": (0, 2, 1, 3),
        "Liberal": (1, 0, 1, 2),
        "Bloc Québécois": (1, 0, 0, 1),
        "NDP": (1, 0, 0, 1),
        "Green Party": (1, 0, 0, 1),
    }
    # The table is by party, the biggest first, and counts every ballot.
    assert out.by_party[0].party == "Conservative"
    assert sum(p.total for p in out.by_party) == out.ballots_published
    assert out.url == "https://www.ourcommons.ca/members/en/votes/45/1/209"
    assert out.provenance.url == _ballots_url("45-1", 209)
    assert out.provenance.licence and "Speaker's permission" in out.provenance.licence
    assert "Only members who voted" in (out.provenance.coverage or "")


async def test_totals_that_differ_from_the_ballots_are_said_not_hidden(httpx_mock):
    # The fixture keeps 8 of 330 ballots, so the House's totals are not the ballots' counts.
    _vote_209(httpx_mock)
    out = await votes.get_vote("45-1", 209)
    assert "differ from its 8 ballots" in (out.provenance.limits or "")
    assert (out.matching.yeas, out.matching.nays, out.matching.paired) == (4, 2, 2)


async def test_party_filter_matches_whole_names_in_either_language(httpx_mock):
    _vote_209(httpx_mock)
    names = lambda out: [b.last_name for b in out.ballots]
    assert names(await votes.get_vote("45-1", 209, party="Conservative")) == [
        "Aboultaif",
        "Aitchison",
        "Bailey",
    ]
    assert names(await votes.get_vote("45-1", 209, party="conservateur")) == [
        "Aboultaif",
        "Aitchison",
        "Bailey",
    ]
    assert names(await votes.get_vote("45-1", 209, party="CPC"))[0] == "Aboultaif"
    # "Green" is the Green Party's usual short name; "Parti vert" is its French one.
    assert names(await votes.get_vote("45-1", 209, party="Green")) == ["May"]
    assert names(await votes.get_vote("45-1", 209, party="parti vert")) == ["May"]
    assert names(await votes.get_vote("45-1", 209, party="New Democratic Party")) == ["Davies"]
    # Accents and case are folded, so a name typed without them is the same name.
    assert names(await votes.get_vote("45-1", 209, party="bloc quebecois")) == ["Barsalou-Duval"]
    assert names(await votes.get_vote("45-1", 209, party="Bloc Québécois")) == ["Barsalou-Duval"]
    # A party none of the vote's ballots belongs to is refused, not an empty list (see
    # test_a_party_that_matches_no_caucus_of_the_vote_is_invalid_input).
    with pytest.raises(InvalidInput, match="Progressive Conservative"):
        await votes.get_vote("45-1", 209, party="Progressive Conservative")


async def test_party_filter_takes_the_short_names_people_use_in_both_languages(httpx_mock):
    # "Bloc" returned no ballot: the caucus is "Bloc Québécois" and a whole-name match never
    # reaches part of a name, so the short names are aliases of their caucus. The feed's own
    # language does not matter either: "Liberals" and "libéraux" both reach the French feed's
    # "Libéral" and the English feed's "Liberal".
    _vote_209(httpx_mock)
    _vote_209(httpx_mock, "fr")
    names = lambda out: [b.last_name for b in out.ballots]
    conservatives = ["Aboultaif", "Aitchison", "Bailey"]
    liberals = ["Acan", "Champagne"]
    by_short_name = {
        "Bloc": ["Barsalou-Duval"],
        "bq": ["Barsalou-Duval"],
        "Bloquistes": ["Barsalou-Duval"],
        "Conservatives": conservatives,
        "conservateurs": conservatives,
        "Conservative Party of Canada": conservatives,
        "Liberals": liberals,
        "libéraux": liberals,
        "Parti libéral du Canada": liberals,
        "NDP": ["Davies"],
        "NPD": ["Davies"],
        "New Democrats": ["Davies"],
        "néo-démocrates": ["Davies"],
        "Greens": ["May"],
        "Verts": ["May"],
        "Green Party of Canada": ["May"],
        "Parti vert du Canada": ["May"],
    }
    for lang in ("en", "fr"):
        for spelling, expected in by_short_name.items():
            out = await votes.get_vote("45-1", 209, party=spelling, lang=lang)
            assert names(out) == expected, (lang, spelling)

    httpx_mock.add_response(
        url=constants.VOTES_URL.format(lang="en") + "?s=40-3", content=_bytes("votes_40_3_en.xml")
    )
    httpx_mock.add_response(url=_ballots_url("40-3", 100), content=_bytes("vote_40_3_100_en.xml"))
    for spelling in ("Independents", "indépendants", "indépendante", "Ind"):
        out = await votes.get_vote("40-3", 100, party=spelling)
        assert names(out) == ["Arthur"], spelling


async def test_a_party_that_matches_no_caucus_of_the_vote_is_invalid_input(httpx_mock):
    # An empty ballot list for a misspelt or unlisted party reads as "nobody of that party
    # voted", so the error names the caucuses the vote does have, biggest first.
    _vote_209(httpx_mock)
    _vote_209(httpx_mock, "fr")
    present = "Conservative, Liberal, Bloc Québécois, Green Party, NDP"
    for wrong in ("Progressive Conservative", "Blok", "Rhinoceros"):
        with pytest.raises(InvalidInput, match=rf"party '{wrong}' matches no caucus") as caught:
            await votes.get_vote("45-1", 209, party=wrong)
        assert f"caucuses on it: {present}." in str(caught.value)
    with pytest.raises(
        InvalidInput, match=r"caucus présents\s*:\s*Conservateur, Libéral, Bloc"
    ) as fr:
        await votes.get_vote("45-1", 209, party="Blok", lang="fr")
    assert "Bloc Québécois, NPD, Parti vert" in str(fr.value)

    # A party the House does know with no ballot on the vote (it had no seat then, was absent
    # or did not vote) is not a bad input: an empty list, with a note saying who did vote.
    httpx_mock.add_response(
        url=constants.VOTES_URL.format(lang="en") + "?s=40-3", content=_bytes("votes_40_3_en.xml")
    )
    httpx_mock.add_response(url=_ballots_url("40-3", 100), content=_bytes("vote_40_3_100_en.xml"))
    green = await votes.get_vote("40-3", 100, party="Green")
    assert green.ballots == [] and green.matching.total == 0 and green.ballots_published == 3
    assert "No member of 'Green' has a ballot on this vote" in (green.provenance.limits or "")
    assert "caucuses on it: Conservative, Independent, Independent Conservative" in (
        green.provenance.limits or ""
    )
    assert [p.party for p in green.by_party] == [
        "Conservative",
        "Independent",
        "Independent Conservative",
    ]
    absent = await votes.get_vote("45-1", 209, party="Independents")
    assert absent.ballots == [] and "No member of 'Independents'" in (
        absent.provenance.limits or ""
    )
    in_french = await votes.get_vote("45-1", 209, party="Indépendant", lang="fr")
    assert in_french.ballots == []
    assert re.search(
        r"Aucun député de .Indépendant. n'a de vote sur cette division.*caucus présents\s*:\s*"
        r"Conservateur, Libéral, Bloc Québécois, NPD, Parti vert",
        in_french.provenance.limits or "",
    )

    # The check is on the party alone: other filters that leave no ballot are an empty list,
    # and a vote the House publishes no ballots for has no caucus to name.
    bloc_nay = await votes.get_vote("45-1", 209, party="Bloc", position="nay")
    assert bloc_nay.ballots == [] and bloc_nay.matching.total == 0
    assert sum(p.total for p in bloc_nay.by_party) == 8
    httpx_mock.add_response(url=_list_url("42-1"), content=_bytes("votes_42_1_en.xml"))
    httpx_mock.add_response(url=_ballots_url("42-1", 871), content=_bytes("vote_42_1_871_en.xml"))
    none_published = await votes.get_vote("42-1", 871, party="Bloc")
    assert none_published.ballots == [] and none_published.by_party == []


async def test_names_are_matched_with_runs_of_spaces_collapsed(httpx_mock):
    # "Parti  vert" (two spaces) or a no-break space pasted from a page is the same name.
    assert votes._plain("  Parti \u00a0 vert\t") == "parti vert"
    _vote_209(httpx_mock)
    _vote_209(httpx_mock, "fr")
    names = lambda out: [b.last_name for b in out.ballots]
    for spelling in ("Green  Party", "green\u00a0party", " Green \t Party "):
        assert names(await votes.get_vote("45-1", 209, party=spelling)) == ["May"], spelling
    assert names(await votes.get_vote("45-1", 209, party="Parti  vert", lang="fr")) == ["May"]
    assert names(await votes.get_vote("45-1", 209, party="Bloc  Québécois")) == ["Barsalou-Duval"]
    assert names(await votes.get_vote("45-1", 209, province="British  Columbia")) == [
        "Davies",
        "May",
    ]
    listed = await votes.list_votes(result="Agreed  To")
    assert [v.vote_number for v in listed.votes] == [209, 208, 180, 103, 1]


async def test_a_party_name_never_matches_inside_another_partys(httpx_mock):
    # Real caucus names: 40-3 vote 100 has an "Independent" (Arthur) and an "Independent
    # Conservative" (Guergis); 44-1 vote 1 has Matthew Green (NDP) and two Green Party members.
    _menu(httpx_mock)
    httpx_mock.add_response(
        url=constants.VOTES_URL.format(lang="en") + "?s=40-3", content=_bytes("votes_40_3_en.xml")
    )
    httpx_mock.add_response(url=_ballots_url("40-3", 100), content=_bytes("vote_40_3_100_en.xml"))
    names = lambda out: [b.last_name for b in out.ballots]
    assert names(await votes.get_vote("40-3", 100, party="Independent")) == ["Arthur"]
    assert names(await votes.get_vote("40-3", 100, party="Independent Conservative")) == ["Guergis"]
    # "Conservative" is the party; "Independent Conservative" is another caucus.
    assert names(await votes.get_vote("40-3", 100, party="Conservative")) == ["Verner"]

    httpx_mock.add_response(
        url=constants.VOTES_URL.format(lang="en") + "?s=44-1", content=_bytes("votes_44_1_en.xml")
    )
    httpx_mock.add_response(url=_ballots_url("44-1", 1), content=_bytes("vote_44_1_1_en.xml"))
    # Matthew Green sits in the NDP: the Green Party filter must not find him.
    assert names(await votes.get_vote("44-1", 1, party="Green")) == ["May", "Morrice"]
    assert names(await votes.get_vote("44-1", 1, party="Green Party")) == ["May", "Morrice"]
    assert names(await votes.get_vote("44-1", 1, party="NDP")) == ["Green"]
    # The name filter is for people: whole words of "First Last", and not the party's.
    assert names(await votes.get_vote("44-1", 1, name="green")) == ["Green"]
    assert names(await votes.get_vote("44-1", 1, name="Matthew GREEN")) == ["Green"]
    assert names(await votes.get_vote("44-1", 1, name="gree")) == []
    assert names(await votes.get_vote("44-1", 1, name="liz may")) == []
    assert names(await votes.get_vote("44-1", 1, name="elizabeth may")) == ["May"]


async def test_province_filter_takes_names_codes_and_either_language(httpx_mock):
    _vote_209(httpx_mock)
    names = lambda out: [b.last_name for b in out.ballots]
    for spelling in ("AB", "ab", "Alberta", "ALBERTA"):
        assert names(await votes.get_vote("45-1", 209, province=spelling)) == [
            "Aboultaif",
            "Bailey",
        ]
    for spelling in ("QC", "Quebec", "Québec"):
        assert names(await votes.get_vote("45-1", 209, province=spelling)) == [
            "Barsalou-Duval",
            "Champagne",
        ]
    # A British Columbia member, by the English or French name or the code.
    for spelling in ("BC", "British Columbia", "Colombie-Britannique"):
        assert names(await votes.get_vote("45-1", 209, province=spelling)) == ["Davies", "May"]
    # Not a substring: "on" is Ontario, so Ontario's code does not reach "Newfoundland ..." nor
    # does "Brit" reach British Columbia.
    with pytest.raises(InvalidInput, match="not a province or territory"):
        await votes.get_vote("45-1", 209, province="Brit")
    with pytest.raises(InvalidInput, match="two-letter code"):
        await votes.get_vote("45-1", 209, province="Atlantis")


async def test_position_and_name_filters_and_their_counts(httpx_mock):
    _vote_209(httpx_mock)
    paired = await votes.get_vote("45-1", 209, position="paired")
    assert [b.last_name for b in paired.ballots] == ["Bailey", "Champagne"]
    assert (paired.matching.paired, paired.matching.total) == (2, 2)
    assert [b.last_name for b in (await votes.get_vote("45-1", 209, position="Nay")).ballots] == [
        "Aboultaif",
        "Aitchison",
    ]
    for spelling in ("yea", "yes", "Pour"):
        assert (await votes.get_vote("45-1", 209, position=spelling)).matching.yeas == 4
    both = await votes.get_vote("45-1", 209, party="Conservative", position="nay")
    assert [b.last_name for b in both.ballots] == ["Aboultaif", "Aitchison"]
    assert both.matching.model_dump() == {"yeas": 0, "nays": 2, "paired": 0, "total": 2}
    # by_party still counts every ballot when filters apply, and the note says so.
    assert sum(p.total for p in both.by_party) == both.ballots_published == 8
    assert "by_party always counts them all" in (both.provenance.coverage or "")
    with pytest.raises(InvalidInput, match="yea, nay or paired"):
        await votes.get_vote("45-1", 209, position="abstain")


async def test_the_ballot_limit_cuts_and_the_counts_say_how_many(httpx_mock):
    _vote_209(httpx_mock)
    out = await votes.get_vote("45-1", 209, limit=3)
    assert len(out.ballots) == 3 and out.truncated and out.matching.total == 8
    assert "first 3 of 8 matching ballots" in (out.provenance.limits or "")
    assert "narrow with party, province, position or name" in (out.provenance.limits or "")
    with pytest.raises(InvalidInput, match="limit must be 1 to 400"):
        await votes.get_vote("45-1", 209, limit=401)


async def test_get_vote_in_french(httpx_mock):
    _vote_209(httpx_mock, "fr")
    out = await votes.get_vote("45-1", 209, lang="fr", party="NPD", province="British Columbia")
    assert [(b.last_name, b.party, b.province, b.vote, b.position) for b in out.ballots] == [
        ("Davies", "NPD", "Colombie-Britannique", "Pour", "yea")
    ]
    assert out.result == "Adoptée" and out.vote_type == "Processus législatif"
    # Labels are the French feed's; the canonical position comes from the House's own flags.
    everyone = await votes.get_vote("45-1", 209, lang="fr", position="pairé")
    assert [(b.last_name, b.vote, b.position) for b in everyone.ballots] == [
        ("Bailey", "Pairé", "paired"),
        ("Champagne", "Pairé", "paired"),
    ]
    assert {p.party for p in everyone.by_party} == {
        "Conservateur",
        "Libéral",
        "Bloc Québécois",
        "NPD",
        "Parti vert",
    }
    assert out.provenance.url == _ballots_url("45-1", 209, "fr")


async def test_every_ballot_of_the_tied_vote_adds_up_to_the_houses_totals(httpx_mock):
    _menu(httpx_mock)
    _list(httpx_mock)
    httpx_mock.add_response(
        url=_ballots_url("45-1", 94),
        content=gzip.decompress(_bytes("vote_45_1_94_en.xml.gz")),
    )
    out = await votes.get_vote("45-1", 94)
    assert out.result == "Tie" and (out.yeas, out.nays, out.paired) == (164, 164, 10)
    assert out.ballots_published == 338 and len(out.ballots) == 338 and not out.truncated
    assert out.matching.model_dump() == {"yeas": 164, "nays": 164, "paired": 10, "total": 338}
    assert (out.matching.yeas, out.matching.nays, out.matching.paired) == (
        out.yeas,
        out.nays,
        out.paired,
    )
    assert out.provenance.limits is None
    assert sum(p.yeas for p in out.by_party) == 164
    assert sum(p.nays for p in out.by_party) == 164
    assert sum(p.paired for p in out.by_party) == 10
    # One ballot per member.
    assert len({b.person_id for b in out.ballots}) == 338
    # Filtered, the counts follow the filter and by_party does not.
    cut = await votes.get_vote("45-1", 94, party="Conservative", limit=5)
    assert cut.matching.total > 5 and len(cut.ballots) == 5 and cut.truncated
    assert cut.matching.yeas + cut.matching.nays + cut.matching.paired == cut.matching.total
    assert sum(p.total for p in cut.by_party) == 338


async def test_a_vote_the_house_gives_no_totals_or_ballots_for(httpx_mock):
    # 42-1 vote 871 (a "Tie" on Bill C-59): blank totals in the list, an empty ballots file,
    # and the same blanks on the House's own page. It is a listed vote, so not NotFound.
    _menu(httpx_mock)
    httpx_mock.add_response(url=_list_url("42-1"), content=_bytes("votes_42_1_en.xml"))
    httpx_mock.add_response(url=_ballots_url("42-1", 871), content=_bytes("vote_42_1_871_en.xml"))
    out = await votes.get_vote("42-1", 871)
    assert (out.yeas, out.nays, out.paired) == (None, None, None)
    assert out.ballots == [] and out.ballots_published == 0 and out.by_party == []
    assert out.result == "Tie" and out.bill == "C-59"
    assert "publishes no ballots and no totals" in (out.provenance.limits or "")
    # The list shows the same blanks as None, not 0.
    listed = await votes.list_votes(session="42-1")
    blank = next(v for v in listed.votes if v.vote_number == 871)
    assert (blank.yeas, blank.nays, blank.paired) == (None, None, None)
    assert next(v for v in listed.votes if v.vote_number == 870).yeas == 171


async def test_no_ballots_for_a_vote_with_totals_is_an_upstream_error_and_not_cached(httpx_mock):
    # The same empty answer is what any unknown vote gets, so for a vote listed with
    # totals it is a fault, and must not be kept.
    _menu(httpx_mock)
    _list(httpx_mock)
    httpx_mock.add_response(url=_ballots_url("45-1", 209), content=_bytes("vote_42_1_871_en.xml"))
    httpx_mock.add_response(url=_ballots_url("45-1", 209), content=_bytes("vote_45_1_209_en.xml"))
    with pytest.raises(UpstreamError, match="no ballots although the House lists 330") as caught:
        await votes.get_vote("45-1", 209)
    assert not isinstance(caught.value, NotFound)
    assert (await votes.get_vote("45-1", 209)).ballots_published == 8


async def test_the_ballots_url_giving_another_document_is_an_upstream_error(httpx_mock):
    _menu(httpx_mock)
    _list(httpx_mock)
    httpx_mock.add_response(url=_ballots_url("45-1", 209), content=_bytes("votes_45_1_en.xml"))
    with pytest.raises(UpstreamError, match="ArrayOfVote document, not a vote's ballots"):
        await votes.get_vote("45-1", 209)


async def test_a_ballot_with_two_positions_is_an_upstream_error(httpx_mock):
    _menu(httpx_mock)
    _list(httpx_mock)
    body = _bytes("vote_45_1_209_en.xml").replace(
        b"<IsVoteYea>false</IsVoteYea>", b"<IsVoteYea>true</IsVoteYea>", 1
    )
    httpx_mock.add_response(url=_ballots_url("45-1", 209), content=body)
    with pytest.raises(UpstreamError, match="not exactly one of yea, nay or paired"):
        await votes.get_vote("45-1", 209)


async def test_a_stray_paired_flag_on_a_recorded_vote_is_dropped(httpx_mock):
    # Live 2026-12-08, 45-1 vote 250: a Nay ballot also had IsVotePaired true.
    _menu(httpx_mock)
    _list(httpx_mock)
    body = _bytes("vote_45_1_209_en.xml")
    flagged = body.replace(
        b"<IsVotePaired>false</IsVotePaired>", b"<IsVotePaired>true</IsVotePaired>", 1
    )
    assert flagged != body
    httpx_mock.add_response(url=_ballots_url("45-1", 209), content=flagged)
    detail = await votes.get_vote("45-1", 209)
    assert detail.ballots[0].position == "nay"


async def test_an_unknown_vote_number_is_not_found_from_the_sessions_own_list(httpx_mock):
    # Live 2026-11-28: /votes/45/1/9999/xml, /votes/99/1/1/xml and /votes/45/9/1/xml all
    # answered 200 with an empty array, so only the session's list says a vote is not there.
    _menu(httpx_mock, "fr")
    _menu(httpx_mock)
    _list(httpx_mock)
    _list(httpx_mock, lang="fr")
    httpx_mock.add_response(url=_list_url("99-1"), content=EMPTY_LIST)
    with pytest.raises(NotFound, match=r"session 45-1 has no vote 9999 \(votes 1 to 209\)"):
        await votes.get_vote("45-1", 9999)
    with pytest.raises(NotFound, match=r"la session 45-1 n'a pas de vote 9999 \(votes 1 à 209\)"):
        await votes.get_vote("45-1", 9999, lang="fr")
    with pytest.raises(NotFound, match="no votes for session 99-1"):
        await votes.get_vote("99-1", 1)
    with pytest.raises(InvalidInput, match="vote_number must be a positive integer"):
        await votes.get_vote("45-1", 0)
    # Only the menus and the lists were read: no ballots file for a vote that is not there.
    assert not any("/9999/" in str(r.url) for r in httpx_mock.get_requests())


async def test_the_vote_header_comes_from_the_list_and_the_party_from_the_day_of_the_vote(
    httpx_mock,
):
    # d'Entremont sat as a Conservative on 45-1 vote 1; his own feed prints the Liberal caucus
    # he joined later on every row, including vote 1 (checked live 2026-11-28).
    _menu(httpx_mock)
    _list(httpx_mock)
    httpx_mock.add_response(url=_ballots_url("45-1", 1), content=_bytes("vote_45_1_1_en.xml"))
    httpx_mock.add_response(
        url=_member_url(49344, "45-1"), content=_bytes("member_votes_49344_en.xml")
    )
    vote = await votes.get_vote("45-1", 1)
    assert [(b.last_name, b.party) for b in vote.ballots] == [
        ("Aboultaif", "Conservative"),
        ("Acan", "Liberal"),
        ("d'Entremont", "Conservative"),
    ]
    assert vote.subject.startswith("Address in Reply") and vote.bill is None
    member = await votes.get_member_votes(49344)
    assert member.current_party == "Liberal"
    assert {v.vote_number for v in member.votes} == {209, 94, 1}
    assert "current" in (member.provenance.coverage or "")
    # The name filter reads the apostrophe the way people type it.
    assert [b.last_name for b in (await votes.get_vote("45-1", 1, name="d’Entremont")).ballots] == [
        "d'Entremont"
    ]


async def test_a_members_current_riding_is_not_the_riding_of_the_session_asked_about(httpx_mock):
    # Checked live 2026-11-29: all 886 of Pierre Poilievre's rows in 44-1 print Battle
    # River-Crowfoot, Alberta (the riding he holds now); his ballot on 44-1 vote 1 says
    # Carleton, Ontario, where he sat then. The member's feed gives only the current values,
    # so they are named current_* and the ballot is where the riding on the day is read.
    _menu(httpx_mock)
    httpx_mock.add_response(url=_list_url("44-1"), content=_bytes("votes_44_1_en.xml"))
    httpx_mock.add_response(
        url=_ballots_url("44-1", 1), content=_bytes("vote_44_1_1_poilievre_en.xml")
    )
    httpx_mock.add_response(
        url=_member_url(25524, "44-1"), content=_bytes("member_votes_25524_44_1_en.xml")
    )
    member = await votes.get_member_votes(25524, session="44-1")
    assert (member.first_name, member.last_name, member.session) == ("Pierre", "Poilievre", "44-1")
    assert (member.current_party, member.current_constituency, member.current_province) == (
        "Conservative",
        "Battle River—Crowfoot",
        "Alberta",
    )
    assert [v.vote_number for v in member.votes] == [2, 1]
    # No field is left whose name reads as the session's party, riding or province.
    assert not {"party", "constituency", "province"} & set(member.model_dump())
    coverage = member.provenance.coverage or ""
    assert "shows the new one on earlier votes too" in coverage
    assert "day of a vote, call ourcommons_get_vote" in coverage

    ballot = (await votes.get_vote("44-1", 1, name="Poilievre")).ballots[0]
    assert (ballot.constituency, ballot.province, ballot.party) == (
        "Carleton",
        "Ontario",
        "Conservative",
    )


async def test_a_former_members_current_fields_are_the_last_seat_held(httpx_mock):
    # Checked live 2026-11-29: all 784 of Justin Trudeau's 44-1 rows print Liberal, Papineau,
    # Quebec, the seat he held until 2025-04-27 and holds no longer. "Current" would be wrong
    # for him, so the fields, the coverage and the tool say "most recent".
    _menu(httpx_mock)
    httpx_mock.add_response(
        url=_member_url(58733, "44-1"), content=_bytes("member_votes_58733_44_1_en.xml")
    )
    out = await votes.get_member_votes(58733, session="44-1")
    assert (out.first_name, out.last_name) == ("Justin", "Trudeau")
    assert (out.current_party, out.current_constituency, out.current_province) == (
        "Liberal",
        "Papineau",
        "Quebec",
    )
    assert "last held for a former member" in (out.provenance.coverage or "")
    for name in ("current_party", "current_constituency", "current_province"):
        description = MemberVotes.model_fields[name].description or ""
        assert "MOST RECENT" in description or "most recent" in description, name
    for name in ("current_party", "current_constituency"):
        assert "former member" in (MemberVotes.model_fields[name].description or ""), name
    assert "last held for a former member" in " ".join(
        (tools.ourcommons_get_member_votes.__doc__ or "").split()
    )


# ---- one member's votes ------------------------------------------------------------------


def _member(httpx_mock, lang="en", session="45-1"):
    _menu(httpx_mock, lang)
    httpx_mock.add_response(
        url=_member_url(89156, session, lang), content=_bytes(f"member_votes_89156_{lang}.xml")
    )


async def test_a_members_votes_newest_first_with_their_counts(httpx_mock):
    _member(httpx_mock)
    out = await votes.get_member_votes(89156)
    assert (out.person_id, out.first_name, out.last_name) == (89156, "Ziad", "Aboultaif")
    assert (out.current_party, out.current_constituency, out.current_province, out.session) == (
        "Conservative",
        "Edmonton Manning",
        "Alberta",
        "45-1",
    )
    assert [v.vote_number for v in out.votes] == [209, 208, 207, 206, 205, 204, 94, 1]
    assert out.votes_recorded == 8 and not out.truncated
    assert out.matching.model_dump() == {"yeas": 4, "nays": 4, "paired": 0, "total": 8}
    first = out.votes[0]
    assert (first.vote, first.position, first.result, first.bill) == (
        "Nay",
        "nay",
        "Agreed To",
        "C-28",
    )
    assert (first.yeas, first.nays, first.paired) == (196, 130, 4)
    assert first.url == "https://www.ourcommons.ca/members/en/votes/45/1/209"
    assert out.provenance.url == _member_url(89156, "45-1")
    assert out.provenance.licence and "Speaker's permission" in out.provenance.licence
    assert "a vote the member missed is not listed" in (out.provenance.coverage or "")


async def test_a_members_votes_are_filtered_like_the_list(httpx_mock):
    _member(httpx_mock)
    ids = lambda out: [v.vote_number for v in out.votes]
    assert ids(await votes.get_member_votes(89156, position="nay")) == [209, 208, 207, 204]
    assert ids(await votes.get_member_votes(89156, position="yes")) == [206, 205, 94, 1]
    assert ids(await votes.get_member_votes(89156, bill="c28")) == [209]
    assert ids(await votes.get_member_votes(89156, keyword="ways and means")) == [208]
    assert ids(await votes.get_member_votes(89156, result="tie")) == [94]
    assert ids(await votes.get_member_votes(89156, start_date="2026-11-25")) == [
        209,
        208,
        207,
        206,
        205,
    ]
    nays = await votes.get_member_votes(89156, position="nay", end_date="2026-11-25")
    assert ids(nays) == [208, 207, 204] and nays.votes_recorded == 8
    assert nays.matching.model_dump() == {"yeas": 0, "nays": 3, "paired": 0, "total": 3}
    with pytest.raises(InvalidInput, match="yea, nay or paired"):
        await votes.get_member_votes(89156, position="maybe")


async def test_a_members_votes_limit_says_how_many_there_were(httpx_mock):
    _member(httpx_mock)
    out = await votes.get_member_votes(89156, limit=3)
    assert [v.vote_number for v in out.votes] == [209, 208, 207] and out.truncated
    assert out.matching.total == 8
    assert "newest 3 of 8 matching votes" in (out.provenance.limits or "")
    with pytest.raises(InvalidInput, match="limit must be 1 to 300"):
        await votes.get_member_votes(89156, limit=0)
    with pytest.raises(InvalidInput, match="person_id must be a positive integer"):
        await votes.get_member_votes(0)


async def test_a_members_votes_in_french_and_in_another_session(httpx_mock):
    _member(httpx_mock, "fr")
    out = await votes.get_member_votes(89156, lang="fr", position="contre")
    assert [(v.vote, v.position, v.result) for v in out.votes][:2] == [
        ("Contre", "nay", "Adoptée"),
        ("Contre", "nay", "Adoptée"),
    ]
    assert out.current_party == "Conservateur"
    assert out.votes[0].subject.startswith("2e lecture du projet")
    assert out.provenance.url == _member_url(89156, "45-1", "fr")

    _menu(httpx_mock)
    httpx_mock.add_response(
        url=_member_url(89156, "44-1"), content=_bytes("member_votes_89156_en.xml")
    )
    assert (await votes.get_member_votes(89156, session="44-1")).session == "44-1"


async def test_a_member_with_no_vote_is_an_empty_list_and_an_unknown_id_is_not_found(httpx_mock):
    # Live 2026-11-28: person 9 (Baker, 1997 to 2002) and person 99999999 both answer the votes
    # feed with an empty array; the roles feed (302 for an id that is nobody's) tells them apart.
    _menu(httpx_mock)
    httpx_mock.add_response(url=_member_url(9, "45-1"), content=_bytes("member_votes_empty_en.xml"))
    httpx_mock.add_response(
        url=constants.ROLES_URL.format(lang="en", person_id=9), content=_bytes("roles_9.xml")
    )
    out = await votes.get_member_votes(9)
    assert (out.first_name, out.last_name) == ("George", "Baker")
    assert out.votes == [] and out.votes_recorded == 0 and out.matching.total == 0
    assert (out.current_party, out.current_constituency, out.current_province) == (None,) * 3
    assert "no recorded vote in session 45-1" in (out.provenance.limits or "")

    httpx_mock.add_response(
        url=_member_url(99999999, "45-1"), content=_bytes("member_votes_empty_en.xml")
    )
    httpx_mock.add_response(
        url=constants.ROLES_URL.format(lang="en", person_id=99999999),
        status_code=302,
        headers={"location": "/error"},
    )
    with pytest.raises(NotFound, match="person id 99999999 not found"):
        await votes.get_member_votes(99999999)


async def test_a_members_unknown_session_is_not_found(httpx_mock):
    # The menu does not list 99-9, so the member's feed is read (empty, as for any unknown
    # session) and then the session's own list (empty): only then is the session NotFound.
    _menu(httpx_mock)
    httpx_mock.add_response(
        url=_member_url(89156, "99-9"), content=_bytes("member_votes_empty_en.xml")
    )
    httpx_mock.add_response(url=_list_url("99-9"), content=EMPTY_LIST)
    with pytest.raises(NotFound, match="no votes for session 99-9"):
        await votes.get_member_votes(89156, session="99-9")
    assert not any("roles" in str(r.url) for r in httpx_mock.get_requests())


async def test_a_member_feed_that_is_another_document_is_an_upstream_error(httpx_mock):
    _menu(httpx_mock)
    httpx_mock.add_response(url=_member_url(89156, "45-1"), content=_bytes("votes_45_1_en.xml"))
    with pytest.raises(UpstreamError, match="ArrayOfVote document, not a member's votes"):
        await votes.get_member_votes(89156)


# ---- helpers and tools -------------------------------------------------------------------


def test_bill_codes_are_normalised_and_odd_ones_kept():
    assert votes._bill_code("C-28") == "C-28"
    assert votes._bill_code(" c-028 ") == "C-28"
    assert votes._bill_code("S-210") == "S-210"
    assert votes._bill_code("") is None and votes._bill_code("   ") is None
    assert votes._bill_code("M-16/2") == "M-16/2"


def test_exact_group_matches_whole_values_and_aliases_only():
    parties = constants.PARTY_GROUPS
    assert votes._exact_group("Conservative", parties) == ("conservative", "conservateur")
    assert votes._exact_group("Parti Conservateur", parties) == ("conservative", "conservateur")
    assert votes._exact_group("Independent", parties) == ("independent", "independant")
    assert votes._exact_group("Independent Conservative", parties) is None
    assert votes._exact_group("Progressive Conservative", parties) is None
    assert votes._exact_group("Cons", parties) is None
    assert votes._exact_group("Green", parties) == ("green party", "parti vert")


async def test_the_tools_pass_their_arguments_through(httpx_mock):
    _menu(httpx_mock)
    _list(httpx_mock)
    out = await tools.ourcommons_list_votes(bill="S-210", limit=5)
    assert [v.vote_number for v in out.votes] == [180]
    httpx_mock.add_response(url=_ballots_url("45-1", 209), content=_bytes("vote_45_1_209_en.xml"))
    detail = await tools.ourcommons_get_vote("45-1", 209, party="NDP")
    assert [b.last_name for b in detail.ballots] == ["Davies"]
    httpx_mock.add_response(
        url=_member_url(89156, "45-1"), content=_bytes("member_votes_89156_en.xml")
    )
    member = await tools.ourcommons_get_member_votes(89156, position="paired")
    assert member.votes == []


def test_the_vote_tools_carry_the_discovery_lines():
    for name in ("ourcommons_list_votes", "ourcommons_get_vote", "ourcommons_get_member_votes"):
        doc = getattr(tools, name).__doc__ or ""
        assert "Use for:" in doc, name
        keywords = doc.split("Keywords:")[1].split("Mots-clés :")[0]
        mots = doc.split("Mots-clés :")[1]
        assert len([k for k in keywords.split(",") if k.strip()]) >= 8, name
        assert len([k for k in mots.split(",") if k.strip()]) >= 8, name
        # A House tool must not draw the Senate's questions.
        assert "senate" not in doc.lower() and "sénat" not in doc.lower(), name


async def test_the_shared_xml_reader_still_returns_the_element_tree(httpx_mock):
    # votes.py reads through client._parsed; the older readers keep their behaviour.
    url = constants.MEMBERS_URL.format(lang="en")
    httpx_mock.add_response(url=url, content=_bytes("members_en.xml"))
    root, cached = await client._xml(url, "the member list", 60)
    assert root.tag == "ArrayOfMemberOfParliament" and not cached
    again, cached = await client._xml(url, "the member list", 60)
    assert again is root and cached
