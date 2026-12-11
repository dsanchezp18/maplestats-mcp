"""Recorded votes (divisions) of the House of Commons, from its XML feeds.

Checked live 2026-11-28 (URLs in constants.py):

- One feed lists a session's votes (`ArrayOfVote`), one lists a vote's ballots
  (`ArrayOfVoteParticipant`) and one a member's votes in a session (`ArrayOfMemberVote`).
  Sessions are "parliament-session" (45-1); 13 exist, 38-1 (2004) to 45-1 (2025 to now).
  Vote numbers run from 1 within a session. Dates are Ottawa local time with no zone.
- The feed's session parameter is `s` (`parlSession`, as the open-data page documents it, is
  ignored). Without it the newest session comes back. The page's filters (`fd`, `td`, `r`,
  `bt`) also work in the XML, but one cached feed per session serves every filter here.
- An unknown session, vote number or person id answers HTTP 200 with an empty array, so each
  is checked another way (see constants.py). The ballots feed has no subject, totals or bill:
  those come from the session's list.
- Ballots add up to the list's totals, paired included (checked on every vote of 43-1 and on
  11 more from 38-1 to 45-1; the French ballots count the same). Members absent or not
  voting have no ballot. 42-1 vote 871
  (a "Tie" on Bill C-59) has blank totals and no ballots on the House's own page too.
- The ballots feed carries each member's caucus on the day of the vote ("Conservative" for
  Chris d'Entremont on 45-1 vote 1, "Liberal" on vote 94); the member's own feed prints the
  MOST RECENT caucus, riding and province on every row: the current ones, or the last held by
  a former member (checked live 2026-11-29: all 886 of Pierre Poilievre's rows in 44-1 say
  Battle River-Crowfoot, Alberta, where his 44-1 vote 1 ballot says Carleton, Ontario; all 784
  of Justin Trudeau's say Liberal, Papineau, the seat he held until 2025-04-27). get_member_votes
  names them `current_*`, says a former member's are the last held, and sends the reader to the
  ballot for the day of a vote. Caucus names go beyond the parties: "Independent
  Conservative", "Co-operative Commonwealth Federation" (Erin Weir, 42-1), so a party
  filter matches whole names only, never a name inside another.
- The French feeds carry French subjects, results ("Adoptée"), ballots ("Pour", "Contre",
  "Pairé"), caucuses ("Libéral", "NPD") and provinces; the numbers and flags are the same.
- The sitting number and the motion text are on the House's web page for a vote only.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime

from bs4 import BeautifulSoup

from maplestats_mcp.modules.ourcommons import constants
from maplestats_mcp.modules.ourcommons.client import (
    Groups,
    Lang,
    Node,
    _body,
    _check_lang,
    _fold,
    _int,
    _parsed,
    _text,
    _when,
    get_member_roles,
)
from maplestats_mcp.modules.ourcommons.schemas import (
    MemberVoteRow,
    MemberVotes,
    PartyBallots,
    PositionCounts,
    VoteBallot,
    VoteDetail,
    VoteList,
    VoteSession,
    VoteSummary,
    VoteTally,
)
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import (
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)
from maplestats_mcp.shared.fr_typography import fr_or_en, lang_error
from maplestats_mcp.shared.limits import join_limits

_SESSION = re.compile(r"^\s*(\d{1,2})\s*-\s*(\d{1,2})\s*$")
_BILL = re.compile(
    r"^\s*(?:bill|projet de loi)?\s*([a-z]{1,2})\s*-?\s*(\d{1,4})\s*$", re.IGNORECASE
)
_WORDS = re.compile(r"[^\W_]+")


# ---- reading the feeds -----------------------------------------------------------------


def _feed_error(lang: str, context: str, context_fr: str, what: str, what_fr: str) -> UpstreamError:
    return lang_error(
        UpstreamError,
        lang,
        f"ourcommons: {context} {what}; the feed may have changed.",
        f"ourcommons : {context_fr} {what_fr} ; le fil a peut-être changé.",
    )


def _need_int(node: Node, tag: str, lang: str, context: str, context_fr: str) -> int:
    value = _int(node, tag)
    if value is None:
        raise _feed_error(
            lang, context, context_fr, f"has a row with no {tag}", f"a une ligne sans {tag}"
        )
    return value


def _need_when(node: Node, tag: str, lang: str, context: str, context_fr: str) -> datetime:
    try:
        value = _when(node, tag)
    except ValueError:
        value = None
    if value is None:
        raise _feed_error(
            lang,
            context,
            context_fr,
            f"has a row with no valid {tag}",
            f"a une ligne sans {tag} valide",
        )
    return value


def _opt_count(node: Node, tag: str, lang: str, context: str, context_fr: str) -> int | None:
    """A total the House may leave blank (42-1 vote 871): None, never 0."""
    if not _text(node, tag):
        return None
    return _need_int(node, tag, lang, context, context_fr)


def _bill_code(raw: str) -> str | None:
    """'C-28' from the feed's code; anything else the feed might use is kept as written."""
    raw = raw.strip()
    found = re.fullmatch(r"([A-Za-z]{1,2})-?(\d+)", raw)
    if found:
        return f"{found.group(1).upper()}-{int(found.group(2))}"
    return raw or None


def _position(node: Node, lang: str, context: str, context_fr: str) -> str:
    """yea, nay or paired from the feed's own flags, so French labels need no table."""
    flags = (("yea", "IsVoteYea"), ("nay", "IsVoteNay"), ("paired", "IsVotePaired"))
    chosen = [name for name, tag in flags if _text(node, tag).lower() == "true"]
    if len(chosen) == 2 and "paired" in chosen:
        # Live 2026-12-08 (45-1 vote 250): one ballot carried IsVoteNay and IsVotePaired both
        # true, and the ballots still reconciled only with the recorded Yea or Nay. A paired
        # member casts no ballot, so the recorded vote decides and the stray flag is dropped.
        chosen = [name for name in chosen if name != "paired"]
    if len(chosen) != 1:
        raise _feed_error(
            lang,
            context,
            context_fr,
            "has a ballot that is not exactly one of yea, nay or paired",
            "a un vote qui n'est pas exactement pour, contre ou pairé",
        )
    return chosen[0]


def _parse_divisions(root: Node, lang: Lang, context: str, context_fr: str) -> list[VoteSummary]:
    if root.tag != "ArrayOfVote":
        raise _feed_error(
            lang,
            context,
            context_fr,
            f"returned a {root.tag} document, not the list of votes",
            f"a renvoyé un document {root.tag}, pas la liste des votes",
        )
    votes = []
    for node in root.findall("Vote"):
        parliament = _need_int(node, "ParliamentNumber", lang, context, context_fr)
        session = _need_int(node, "SessionNumber", lang, context, context_fr)
        number = _need_int(node, "DecisionDivisionNumber", lang, context, context_fr)
        decided = _need_when(node, "DecisionEventDateTime", lang, context, context_fr)
        votes.append(
            VoteSummary(
                session=f"{parliament}-{session}",
                vote_number=number,
                date=decided.date(),
                decided_at=decided,
                subject=_text(node, "DecisionDivisionSubject"),
                result=_text(node, "DecisionResultName"),
                yeas=_opt_count(node, "DecisionDivisionNumberOfYeas", lang, context, context_fr),
                nays=_opt_count(node, "DecisionDivisionNumberOfNays", lang, context, context_fr),
                paired=_opt_count(
                    node, "DecisionDivisionNumberOfPaired", lang, context, context_fr
                ),
                vote_type=_text(node, "DecisionDivisionDocumentTypeName"),
                bill=_bill_code(_text(node, "BillNumberCode")),
                url=constants.VOTE_PAGE_URL.format(
                    lang=lang, parliament=parliament, session=session, number=number
                ),
            )
        )
    # The feed lists the newest first already; sorting keeps that true if it ever stops.
    votes.sort(key=lambda v: (v.decided_at, v.vote_number), reverse=True)
    return votes


def _parse_ballots(
    root: Node, lang: Lang, context: str, context_fr: str, listed_total: int
) -> list[VoteBallot]:
    if root.tag != "ArrayOfVoteParticipant":
        raise _feed_error(
            lang,
            context,
            context_fr,
            f"returned a {root.tag} document, not a vote's ballots",
            f"a renvoyé un document {root.tag}, pas les votes d'une division",
        )
    ballots = [
        VoteBallot(
            person_id=_need_int(node, "PersonId", lang, context, context_fr),
            first_name=_text(node, "PersonOfficialFirstName"),
            last_name=_text(node, "PersonOfficialLastName"),
            party=_text(node, "CaucusShortName"),
            constituency=_text(node, "ConstituencyName"),
            province=_text(node, "ConstituencyProvinceTerritoryName"),
            vote=_text(node, "VoteValueName"),
            position=_position(node, lang, context, context_fr),
        )
        for node in root.findall("VoteParticipant")
    ]
    if not ballots and listed_total > 0:
        # An empty answer is also what the House gives for any unknown vote, so for a vote its
        # list shows with totals it is a fault to retry later, not an empty vote to cache.
        raise _feed_error(
            lang,
            context,
            context_fr,
            f"has no ballots although the House lists {listed_total} for it",
            f"n'a aucun vote alors que la Chambre en annonce {listed_total}",
        )
    return ballots


@dataclass(frozen=True)
class _MemberFeed:
    """One member's votes in a session, with who the feed says the member is.

    The caucus, riding and province are the member's most recent ones (the current ones, or
    the last held by a former member), printed the same on every row (see the module
    docstring), not those of the session.
    """

    first_name: str | None
    last_name: str | None
    party: str | None
    constituency: str | None
    province: str | None
    rows: list[MemberVoteRow]


def _parse_member_votes(root: Node, lang: Lang, context: str, context_fr: str) -> _MemberFeed:
    if root.tag != "ArrayOfMemberVote":
        raise _feed_error(
            lang,
            context,
            context_fr,
            f"returned a {root.tag} document, not a member's votes",
            f"a renvoyé un document {root.tag}, pas les votes d'un député",
        )
    nodes = root.findall("MemberVote")
    rows = []
    for node in nodes:
        parliament = _need_int(node, "ParliamentNumber", lang, context, context_fr)
        session = _need_int(node, "SessionNumber", lang, context, context_fr)
        number = _need_int(node, "DecisionDivisionNumber", lang, context, context_fr)
        decided = _need_when(node, "DecisionEventDateTime", lang, context, context_fr)
        rows.append(
            MemberVoteRow(
                vote_number=number,
                date=decided.date(),
                decided_at=decided,
                subject=_text(node, "DecisionDivisionSubject"),
                result=_text(node, "DecisionResultName"),
                yeas=_opt_count(node, "DecisionDivisionNumberOfYeas", lang, context, context_fr),
                nays=_opt_count(node, "DecisionDivisionNumberOfNays", lang, context, context_fr),
                paired=_opt_count(
                    node, "DecisionDivisionNumberOfPaired", lang, context, context_fr
                ),
                vote_type=_text(node, "DecisionDivisionDocumentTypeName"),
                bill=_bill_code(_text(node, "BillNumberCode")),
                vote=_text(node, "VoteValueName"),
                position=_position(node, lang, context, context_fr),
                url=constants.VOTE_PAGE_URL.format(
                    lang=lang, parliament=parliament, session=session, number=number
                ),
            )
        )
    order = sorted(range(len(rows)), key=lambda i: (rows[i].decided_at, rows[i].vote_number))
    # The newest row names the member; _text of no node is "" and becomes None. The caucus,
    # riding and province on it are the member's most recent ones, the same on every row.
    newest = nodes[order[-1]] if order else None
    return _MemberFeed(
        first_name=_text(newest, "PersonOfficialFirstName") or None,
        last_name=_text(newest, "PersonOfficialLastName") or None,
        party=_text(newest, "CaucusShortName") or None,
        constituency=_text(newest, "ConstituencyName") or None,
        province=_text(newest, "ProvinceTerritoryName") or None,
        rows=[rows[i] for i in reversed(order)],
    )


def _parse_sessions(page: str, lang: Lang) -> list[VoteSession]:
    """The sessions in the votes page's menu (links with data-input="s"), newest first."""
    soup = BeautifulSoup(page, "html.parser")
    found: dict[str, VoteSession] = {}
    for link in soup.select('a[data-input="s"]'):
        value = link.get("data-value")
        match = _SESSION.match(value) if isinstance(value, str) else None
        if match is None:
            continue
        for line_break in link.find_all("br"):
            line_break.replace_with(" ")
        # "45<sup>e</sup>" must read "45e", so tags are removed without a separator.
        label = " ".join(link.get_text("").split())
        parliament, number = int(match.group(1)), int(match.group(2))
        found[f"{parliament}-{number}"] = VoteSession(
            session=f"{parliament}-{number}",
            parliament=parliament,
            session_number=number,
            label=label,
            current=False,
        )
    if not found:
        raise lang_error(
            UpstreamError,
            lang,
            "ourcommons: the votes page lists no sessions; the page may have changed.",
            "ourcommons : la page des votes ne liste aucune session ; la page a peut-être changé.",
        )
    ordered = sorted(found.values(), key=lambda s: (s.parliament, s.session_number), reverse=True)
    ordered[0] = ordered[0].model_copy(update={"current": True})
    return ordered


@dataclass(frozen=True)
class _MenuDown:
    """A failed read of the session menu, kept briefly so the next calls do not repeat it."""

    unavailable: bool
    message: str


class _MenuNotDown(Exception):
    """Raised by the probe that asks the cache whether the menu failed a moment ago."""


async def _menu_not_down() -> _MenuDown:
    raise _MenuNotDown


async def _sessions(lang: Lang) -> tuple[list[VoteSession], bool]:
    url = constants.VOTES_PAGE.format(lang=lang)
    down_key = f"ourcommons:sessions-down:{url}"
    # cached_fetch keeps only what its fetcher returns, so a fetcher that raises is a
    # read-only lookup: a hit is a failure remembered less than a few minutes ago, a miss
    # raises _MenuNotDown and stores nothing.
    try:
        down, _ = await cached_fetch(
            down_key, constants.CACHE_TTL_SESSIONS_FAILED_SECONDS, _menu_not_down
        )
    except _MenuNotDown:
        pass
    else:
        # Without this a menu that hangs costs a full timeout and its retries on every call
        # (about 3 x 60 s) before the session given in full can be read without it.
        raise (UpstreamUnavailable if down.unavailable else UpstreamError)(down.message)

    async def fetch() -> list[VoteSession]:
        try:
            body = await _body(url, "the votes page", lang, "la page des votes")
        except NotFound as exc:
            # _body reads a redirect or 404 as a missing record, which is right for a person id
            # but would tell a caller their own input was wrong when the House moved this page.
            raise lang_error(
                UpstreamError,
                lang,
                "ourcommons: the votes page is not at its address any more; the page may have "
                "moved.",
                "ourcommons : la page des votes n'est plus à son adresse ; elle a peut-être été "
                "déplacée.",
            ) from exc
        # A page that is not the votes page has no menu and raises here, so it is never kept as
        # one; below the failure itself is remembered for a short while.
        return _parse_sessions(body.decode("utf-8", errors="replace"), lang)

    try:
        return await cached_fetch(
            f"ourcommons:sessions:{url}", constants.CACHE_TTL_SESSIONS_SECONDS, fetch
        )
    except (UpstreamError, UpstreamUnavailable) as exc:
        failure = _MenuDown(isinstance(exc, UpstreamUnavailable), str(exc))

        async def remember() -> _MenuDown:
            return failure

        await cached_fetch(down_key, constants.CACHE_TTL_SESSIONS_FAILED_SECONDS, remember)
        raise


async def _divisions(session: str, lang: Lang) -> tuple[list[VoteSummary], bool]:
    context, context_fr = f"the votes of session {session}", f"les votes de la session {session}"
    return await _parsed(
        f"{constants.VOTES_URL.format(lang=lang)}?s={session}",
        context,
        constants.CACHE_TTL_VOTES_SECONDS,
        lang,
        context_fr,
        lambda root: _parse_divisions(root, lang, context, context_fr),
        kind="divisions",
    )


# ---- arguments -------------------------------------------------------------------------


def _check_limit(limit: int, maximum: int, lang: str) -> None:
    if not 1 <= limit <= maximum:
        raise lang_error(
            InvalidInput,
            lang,
            f"ourcommons: limit must be 1 to {maximum}.",
            f"ourcommons : limit doit être compris entre 1 et {maximum}.",
        )


def _plain(text: str) -> str:
    """Folded (case, accents), typographic apostrophes made plain, runs of spaces made one.

    A name typed or pasted as "Parti  vert" (two spaces, or a no-break space) is the same
    name; the feed's own values are folded the same way, so both sides agree.
    """
    return " ".join(_fold(text.replace("’", "'").replace("‘", "'")).split())


def _words(text: str) -> list[str]:
    return _WORDS.findall(_plain(text))


def _has_phrase(words: list[str], phrase: list[str]) -> bool:
    size = len(phrase)
    return any(words[i : i + size] == phrase for i in range(len(words) - size + 1))


def _has_all(words: list[str], wanted: list[str]) -> bool:
    """Every wanted word is a whole word of the name, in any order."""
    return all(word in words for word in wanted)


def _exact_group(wanted: str, groups: Groups) -> tuple[str, ...] | None:
    """The folded en and fr values of the group `wanted` names in full, else None.

    Whole values and aliases only: "Conservative" must not reach "Independent Conservative"
    nor "Green" a surname, which a substring match (as list_members has) would.
    """
    key = _plain(wanted)
    for values, aliases in groups:
        folded = tuple(_plain(v) for v in values)
        if key in folded or key in aliases:
            return folded
    return None


def _day(value: str | None, name: str, lang: str) -> date | None:
    if value is None or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        raise lang_error(
            InvalidInput,
            lang,
            f"ourcommons: {name} must be a date like 2026-11-26, got {value!r}.",
            f"ourcommons : {name} doit être une date comme 2026-11-26 ; reçu {value!r}.",
        ) from None


def _check_session_form(session: str, lang: str) -> str:
    match = _SESSION.match(session)
    if match is None:
        raise lang_error(
            InvalidInput,
            lang,
            f"ourcommons: session must look like '45-1' (parliament, hyphen, session), got "
            f"{session!r}.",
            f"ourcommons : session doit avoir la forme « 45-1 » (législature, trait d'union, "
            f"session) ; reçu {session!r}.",
        )
    return f"{int(match.group(1))}-{int(match.group(2))}"


@dataclass(frozen=True)
class _Session:
    """The session a call is about, and what the House's menu says of it."""

    key: str
    # Empty when the menu could not be read (see _resolve_session).
    menu: list[VoteSession]
    # True when nothing was fetched or the menu came from the cache.
    cached: bool
    # True when the menu lists the session, so the House has votes for it. False when the menu
    # does not (it can be hours old) or could not be read: the session's own feed decides.
    listed: bool


async def _resolve_session(session: str | None, lang: Lang) -> _Session:
    """The session asked for, else the current one, with the House's menu of sessions."""
    # A malformed session is refused before any request is made.
    wanted = _check_session_form(session, lang) if session is not None else None
    try:
        menu, cached = await _sessions(lang)
    except (UpstreamError, UpstreamUnavailable):
        if wanted is None:
            raise
        # The menu is an HTML page and the one thing here that can fail while the XML feeds
        # work (its markup changes, or the page is down). A session given in full needs no
        # menu to be read: the feed of that session says whether it has votes, so the call
        # goes on without the names of the other sessions.
        return _Session(wanted, [], True, listed=False)
    if wanted is None:
        return _Session(next(s.session for s in menu if s.current), menu, cached, listed=True)
    return _Session(wanted, menu, cached, listed=wanted in {s.session for s in menu})


def _no_votes_for(session: _Session, lang: str) -> NotFound:
    """NotFound for a session whose own feed is empty and that the menu does not list.

    The House answers an unknown session with an empty array, the same as a listed session
    that has held no vote yet, so the menu is what tells them apart; without it the message
    says what could not be decided.
    """
    if session.menu:
        listed = ", ".join(s.session for s in session.menu)
        return lang_error(
            NotFound,
            lang,
            f"ourcommons: no votes for session {session.key}; sessions with votes: {listed}.",
            f"ourcommons : aucun vote pour la session {session.key} ; sessions avec des votes : "
            f"{listed}.",
        )
    return lang_error(
        NotFound,
        lang,
        f"ourcommons: no votes for session {session.key}; the House's session menu could not be "
        "read, so a session with no vote yet cannot be told from one that does not exist.",
        f"ourcommons : aucun vote pour la session {session.key} ; le menu des sessions de la "
        "Chambre n'a pas pu être lu, donc une session sans vote encore ne se distingue pas "
        "d'une session qui n'existe pas.",
    )


def _menu_note(session: _Session, lang: str) -> str | None:
    """The limits sentence for a call that went on without the session menu."""
    if session.menu:
        return None
    return fr_or_en(
        lang,
        "The House's session menu could not be read, so sessions_available is empty; the "
        "session asked for was read from its own feed.",
        "Le menu des sessions de la Chambre n'a pas pu être lu, donc sessions_available est "
        "vide ; la session demandée a été lue dans son propre fil.",
    )


@dataclass(frozen=True)
class _VoteFilters:
    """The filters a list of votes and a member's votes share, each already checked."""

    start: date | None
    end: date | None
    results: tuple[str, ...]
    phrase: list[str]
    bill: str | None

    def keep(self, subject: str, result: str, bill: str | None, day: date) -> bool:
        return (
            (self.start is None or day >= self.start)
            and (self.end is None or day <= self.end)
            and (not self.results or _plain(result) in self.results)
            and (not self.phrase or _has_phrase(_words(subject), self.phrase))
            and (self.bill is None or bill == self.bill)
        )


def _vote_filters(
    start_date: str | None,
    end_date: str | None,
    result: str | None,
    keyword: str | None,
    bill: str | None,
    lang: str,
) -> _VoteFilters:
    start, end = _day(start_date, "start_date", lang), _day(end_date, "end_date", lang)
    if start and end and start > end:
        raise lang_error(
            InvalidInput,
            lang,
            f"ourcommons: start_date ({start}) is after end_date ({end}).",
            f"ourcommons : start_date ({start}) est postérieur à end_date ({end}).",
        )
    results: tuple[str, ...] = ()
    if result and result.strip():
        found = _exact_group(result, constants.RESULT_GROUPS)
        if found is None:
            raise lang_error(
                InvalidInput,
                lang,
                f"ourcommons: result {result!r} is not a result; use Agreed To (or adopted), "
                "Negatived (or rejected) or Tie.",
                f"ourcommons : result {result!r} n'est pas un résultat ; utilisez Adoptée, "
                "Rejetée ou Égalité.",
            )
        results = found
    phrase: list[str] = []
    if keyword is not None and keyword.strip():
        phrase = _words(keyword)
        if not phrase:
            raise lang_error(
                InvalidInput,
                lang,
                f"ourcommons: keyword {keyword!r} has no word to look for.",
                f"ourcommons : keyword {keyword!r} ne contient aucun mot à chercher.",
            )
    wanted_bill = None
    if bill and bill.strip():
        found_bill = _BILL.match(bill)
        if found_bill is None:
            raise lang_error(
                InvalidInput,
                lang,
                f"ourcommons: bill must look like 'C-28' or 'S-2', got {bill!r}.",
                f"ourcommons : bill doit avoir la forme « C-28 » ou « S-2 » ; reçu {bill!r}.",
            )
        wanted_bill = f"{found_bill.group(1).upper()}-{int(found_bill.group(2))}"
    return _VoteFilters(start, end, results, phrase, wanted_bill)


def _position_filter(position: str | None, lang: str) -> str | None:
    if position is None or not position.strip():
        return None
    key = _plain(position)
    for (values, aliases), canonical in zip(
        constants.POSITION_GROUPS, constants.POSITIONS, strict=True
    ):
        if key == canonical or key in aliases or key in (_plain(v) for v in values):
            return canonical
    raise lang_error(
        InvalidInput,
        lang,
        f"ourcommons: position {position!r} must be yea, nay or paired.",
        f"ourcommons : position {position!r} doit être pour (yea), contre (nay) ou pairé (paired).",
    )


def _tally(names: list[str]) -> list[VoteTally]:
    return [
        VoteTally(name=name, votes=count)
        for name, count in sorted(Counter(names).items(), key=lambda kv: (-kv[1], kv[0]))
    ]


def _counts(positions: list[str]) -> PositionCounts:
    found = Counter(positions)
    return PositionCounts(
        yeas=found["yea"],
        nays=found["nay"],
        paired=found["paired"],
        total=len(positions),
    )


def _span(rows: list[VoteSummary]) -> str:
    """'2025-05-29 to 2026-11-26' over a session's votes (newest first)."""
    return f"{rows[-1].date} to {rows[0].date}" if rows else ""


# ---- tools -----------------------------------------------------------------------------


async def list_votes(
    session: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    result: str | None = None,
    keyword: str | None = None,
    bill: str | None = None,
    limit: int = constants.VOTES_LIMIT_DEFAULT,
    lang: Lang = "en",
) -> VoteList:
    _check_lang(lang)
    _check_limit(limit, constants.VOTES_LIMIT_MAX, lang)
    filters = _vote_filters(start_date, end_date, result, keyword, bill, lang)
    resolved = await _resolve_session(session, lang)
    key = resolved.key
    rows, cached = await _divisions(key, lang)
    if not rows and not resolved.listed:
        # A session the menu lacks is read from its own feed (the menu can be hours old); an
        # empty array there is the House's answer for a session that does not exist.
        raise _no_votes_for(resolved, lang)
    matches = [v for v in rows if filters.keep(v.subject, v.result, v.bill, v.date)]
    kept = matches[:limit]
    truncated = len(matches) > limit
    narrowed = len(matches) < len(rows)
    if rows:
        newest = rows[0]
        freshness = fr_or_en(
            lang,
            f"Session {key}: {len(rows)} recorded votes, {_span(rows)}; the latest is vote "
            f"{newest.vote_number}. The House updates its feed as votes are held; cached "
            "10 minutes.",
            f"Session {key} : {len(rows)} votes par appel nominal, du {_span(rows)} ; le plus "
            f"récent est le vote {newest.vote_number}. La Chambre met son fil à jour au fil "
            "des votes ; mis en cache 10 minutes.",
        )
    else:
        freshness = fr_or_en(
            lang,
            f"Session {key} has no recorded vote yet.",
            f"La session {key} n'a encore aucun vote par appel nominal.",
        )
    return VoteList(
        session=key,
        votes=kept,
        total_matches=len(matches),
        returned_count=len(kept),
        truncated=truncated,
        by_result=_tally([v.result for v in matches]),
        by_type=_tally([v.vote_type for v in matches]),
        sessions_available=resolved.menu,
        provenance=make_provenance(
            source=constants.PROVENANCE_SOURCE,
            url=f"{constants.VOTES_URL.format(lang=lang)}?s={key}",
            cached=cached and resolved.cached,
            schema_name="ourcommons.VoteList",
            freshness=freshness,
            coverage=fr_or_en(
                lang,
                "Recorded votes (divisions) of one session, from the 38th Parliament (2004). "
                "Questions the House settles without a recorded division are not here. "
                "The sitting number, motion text and sponsor are on the House's page for each "
                "vote, not in its feed."
                + (
                    f" No vote in session {key} matches the filters (the session's votes run "
                    f"{_span(rows)})."
                    if rows and not matches and narrowed
                    else ""
                ),
                "Votes par appel nominal (divisions) d'une session, depuis la 38e législature "
                "(2004). Les questions réglées sans appel nominal n'y sont pas. Le numéro de "
                "séance, le texte de la motion et le parrain sont sur la page de la Chambre "
                "pour chaque vote, pas dans son fil."
                + (
                    f" Aucun vote de la session {key} ne correspond aux filtres (les votes de la "
                    f"session vont du {_span(rows)})."
                    if rows and not matches and narrowed
                    else ""
                ),
            ),
            limits=join_limits(
                fr_or_en(
                    lang,
                    f"Showing the newest {limit} of {len(matches)} matching votes; narrow "
                    "with start_date, end_date, result, keyword or bill, or raise limit (up "
                    f"to {constants.VOTES_LIMIT_MAX}).",
                    f"{limit} votes les plus récents affichés sur {len(matches)} ; affinez avec "
                    "start_date, end_date, result, keyword ou bill, ou augmentez limit (jusqu'à "
                    f"{constants.VOTES_LIMIT_MAX}).",
                )
                if truncated
                else None,
                _menu_note(resolved, lang),
            ),
            lang=lang,
        ),
    )


async def get_vote(
    session: str,
    vote_number: int,
    party: str | None = None,
    province: str | None = None,
    position: str | None = None,
    name: str | None = None,
    limit: int = constants.BALLOTS_LIMIT_MAX,
    lang: Lang = "en",
) -> VoteDetail:
    _check_lang(lang)
    _check_limit(limit, constants.BALLOTS_LIMIT_MAX, lang)
    if vote_number < 1:
        raise lang_error(
            InvalidInput,
            lang,
            "ourcommons: vote_number must be a positive integer.",
            "ourcommons : vote_number doit être un entier positif.",
        )
    provinces: tuple[str, ...] = ()
    if province and province.strip():
        found = _exact_group(province, constants.PROVINCE_GROUPS)
        if found is None:
            raise lang_error(
                InvalidInput,
                lang,
                f"ourcommons: province {province!r} is not a province or territory; use its "
                "name or a two-letter code (AB, BC, MB, NB, NL, NS, NT, NU, ON, PE, QC, SK, YT).",
                f"ourcommons : province {province!r} n'est pas une province ou un territoire ; "
                "utilisez son nom ou un code à deux lettres (AB, BC, MB, NB, NL, NS, NT, NU, "
                "ON, PE, QC, SK, YT).",
            )
        provinces = found
    parties: tuple[str, ...] = ()
    party_recognised = False
    if party and party.strip():
        group = _exact_group(party, constants.PARTY_GROUPS)
        party_recognised = group is not None
        # A name that is not a party or a short name of one is still tried as a whole caucus
        # name ("Independent Conservative", "Co-operative Commonwealth Federation").
        parties = group or (_plain(party),)
    wanted_position = _position_filter(position, lang)
    name_words = _words(name) if name and name.strip() else []
    if name and name.strip() and not name_words:
        raise lang_error(
            InvalidInput,
            lang,
            f"ourcommons: name {name!r} has no word to look for.",
            f"ourcommons : name {name!r} ne contient aucun mot à chercher.",
        )

    resolved = await _resolve_session(session, lang)
    key = resolved.key
    rows, rows_cached = await _divisions(key, lang)
    if not rows and not resolved.listed:
        raise _no_votes_for(resolved, lang)
    listed = next((v for v in rows if v.vote_number == vote_number), None)
    if listed is None:
        reach = f"votes 1 to {max(v.vote_number for v in rows)}" if rows else "no votes yet"
        reach_fr = f"votes 1 à {max(v.vote_number for v in rows)}" if rows else "aucun vote encore"
        raise lang_error(
            NotFound,
            lang,
            f"ourcommons: session {key} has no vote {vote_number} ({reach}).",
            f"ourcommons : la session {key} n'a pas de vote {vote_number} ({reach_fr}).",
        )

    parliament, session_number = key.split("-")
    context = f"vote {vote_number} of session {key}"
    context_fr = f"le vote {vote_number} de la session {key}"
    listed_total = sum(n or 0 for n in (listed.yeas, listed.nays, listed.paired))
    url = constants.VOTE_DETAIL_URL.format(
        lang=lang, parliament=parliament, session=session_number, number=vote_number
    )
    ballots, ballots_cached = await _parsed(
        url,
        context,
        constants.CACHE_TTL_VOTE_BALLOTS_SECONDS,
        lang,
        context_fr,
        lambda root: _parse_ballots(root, lang, context, context_fr, listed_total),
        kind="ballots",
    )

    by_party: dict[str, list[str]] = {}
    for ballot in ballots:
        by_party.setdefault(ballot.party, []).append(ballot.position)
    table = [
        PartyBallots(party=party_name, **_counts(positions).model_dump())
        for party_name, positions in by_party.items()
    ]
    table.sort(key=lambda row: (-row.total, row.party))

    present = ", ".join(row.party for row in table)
    party_absent = bool(parties and ballots) and not any(
        _plain(ballot.party) in parties for ballot in ballots
    )
    if party_absent and not party_recognised:
        # An empty list for a name that is no caucus would read as "nobody of that party
        # voted", which is what a misspelt name gives too; the caucuses the vote does have
        # say which. A party the House does know is different: it may simply have no member
        # voting (absent, or none elected then), so that is an empty list with a note below.
        raise lang_error(
            InvalidInput,
            lang,
            f"ourcommons: party {party!r} matches no caucus with a ballot on this vote; "
            f"caucuses on it: {present}. Party matches whole names (Conservative, Liberal, "
            "Bloc, NDP, Green and Independent also work, in English or French).",
            f"ourcommons : party {party!r} ne correspond à aucun caucus ayant un vote sur cette "
            f"division ; caucus présents : {present}. Party correspond à des noms entiers "
            "(Conservateur, Libéral, Bloc, NPD, Vert et Indépendant fonctionnent aussi, en "
            "français ou en anglais).",
        )

    def passes(ballot: VoteBallot) -> bool:
        return (
            (not parties or _plain(ballot.party) in parties)
            and (not provinces or _plain(ballot.province) in provinces)
            and (wanted_position is None or ballot.position == wanted_position)
            and (
                not name_words
                or _has_all(_words(f"{ballot.first_name} {ballot.last_name}"), name_words)
            )
        )

    matching = [b for b in ballots if passes(b)]
    kept = matching[:limit]
    truncated = len(matching) > limit
    filtered = bool(parties or provinces or wanted_position or name_words)

    seen = _counts([b.position for b in ballots])
    notes: list[str | None] = []
    if truncated:
        notes.append(
            fr_or_en(
                lang,
                f"Showing the first {limit} of {len(matching)} matching ballots; narrow with "
                "party, province, position or name.",
                f"{limit} premiers votes affichés sur {len(matching)} ; affinez avec party, "
                "province, position ou name.",
            )
        )
    if party_absent:
        notes.append(
            fr_or_en(
                lang,
                f"No member of {party!r} has a ballot on this vote (absent, not voting, or "
                f"no seat then); caucuses on it: {present}.",
                f"Aucun député de {party!r} n'a de vote sur cette division (absent, ne "
                f"votant pas, ou sans siège alors) ; caucus présents : {present}.",
            )
        )
    if not ballots:
        notes.append(
            fr_or_en(
                lang,
                "The House publishes no ballots and no totals for this vote.",
                "La Chambre ne publie ni vote par député ni totaux pour ce vote.",
            )
        )
    elif (listed.yeas, listed.nays, listed.paired) != (seen.yeas, seen.nays, seen.paired):
        notes.append(
            fr_or_en(
                lang,
                f"The House's totals ({listed.yeas} yeas, {listed.nays} nays, {listed.paired} "
                f"paired) differ from its {len(ballots)} ballots ({seen.yeas}, {seen.nays}, "
                f"{seen.paired}); by_party and matching count the ballots.",
                f"Les totaux de la Chambre ({listed.yeas} pour, {listed.nays} contre, "
                f"{listed.paired} pairés) diffèrent de ses {len(ballots)} votes ({seen.yeas}, "
                f"{seen.nays}, {seen.paired}) ; by_party et matching comptent les votes.",
            )
        )
    return VoteDetail(
        session=key,
        vote_number=vote_number,
        date=listed.date,
        decided_at=listed.decided_at,
        subject=listed.subject,
        result=listed.result,
        vote_type=listed.vote_type,
        bill=listed.bill,
        yeas=listed.yeas,
        nays=listed.nays,
        paired=listed.paired,
        ballots_published=len(ballots),
        matching=_counts([b.position for b in matching]),
        by_party=table,
        ballots=kept,
        truncated=truncated,
        url=listed.url,
        provenance=make_provenance(
            source=constants.PROVENANCE_SOURCE,
            url=url,
            cached=ballots_cached and rows_cached and resolved.cached,
            schema_name="ourcommons.VoteDetail",
            freshness=fr_or_en(
                lang,
                "Ballots do not change once a vote is recorded; cached 1 hour.",
                "Les votes par député ne changent plus une fois la division consignée ; mis en "
                "cache 1 heure.",
            ),
            coverage=fr_or_en(
                lang,
                "Only members who voted or were paired have a ballot: members absent, or who "
                "do not vote (the Speaker, except to break a tie), are not listed. Subject, "
                "totals, result and bill number come from the session's list of votes."
                + (
                    " Filters apply to ballots; by_party always counts them all."
                    if filtered
                    else ""
                ),
                "Seuls les députés qui ont voté ou été pairés ont un vote : les absents, ou "
                "ceux qui ne votent pas (le Président, sauf pour départager), n'y sont pas. "
                "Le sujet, les totaux, le résultat et le numéro du projet de loi viennent de la "
                "liste des votes de la session."
                + (
                    " Les filtres portent sur les votes ; by_party les compte toujours tous."
                    if filtered
                    else ""
                ),
            ),
            limits=join_limits(*notes),
            lang=lang,
        ),
    )


async def get_member_votes(
    person_id: int,
    session: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    position: str | None = None,
    result: str | None = None,
    keyword: str | None = None,
    bill: str | None = None,
    limit: int = constants.VOTES_LIMIT_DEFAULT,
    lang: Lang = "en",
) -> MemberVotes:
    _check_lang(lang)
    _check_limit(limit, constants.VOTES_LIMIT_MAX, lang)
    if person_id < 1:
        raise lang_error(
            InvalidInput,
            lang,
            "ourcommons: person_id must be a positive integer.",
            "ourcommons : person_id doit être un entier positif.",
        )
    filters = _vote_filters(start_date, end_date, result, keyword, bill, lang)
    wanted_position = _position_filter(position, lang)
    resolved = await _resolve_session(session, lang)
    key = resolved.key

    context = f"the votes of person id {person_id} in session {key}"
    context_fr = f"les votes de l'identifiant de personne {person_id} dans la session {key}"
    url = f"{constants.MEMBER_VOTES_URL.format(lang=lang, person_id=person_id)}?s={key}"
    feed, cached = await _parsed(
        url,
        context,
        constants.CACHE_TTL_VOTES_SECONDS,
        lang,
        context_fr,
        lambda root: _parse_member_votes(root, lang, context, context_fr),
        kind="member-votes",
    )

    first_name, last_name = feed.first_name, feed.last_name
    notes: list[str | None] = []
    if not feed.rows:
        if not resolved.listed:
            # The House answers an unknown session with the same empty array as a member with no
            # vote in a real one, so a session the menu lacks is told apart by its own list.
            divisions, _ = await _divisions(key, lang)
            if not divisions:
                raise _no_votes_for(resolved, lang)
        # The House answers an unknown person id with an empty list, as it does a member with
        # no vote in the session, so the roles feed (a redirect for an unknown id) decides:
        # NotFound for an id that is nobody's, an empty list for a member with no ballot.
        roles = await get_member_roles(person_id, lang)
        first_name, last_name = roles.first_name, roles.last_name
        notes.append(
            fr_or_en(
                lang,
                f"This member has no recorded vote in session {key}; the feed starts with the "
                "38th Parliament (2004), and a member who joined later, left earlier or only "
                "presided has none here.",
                f"Ce député n'a aucun vote par appel nominal dans la session {key} ; le fil "
                "commence à la 38e législature (2004), et un député arrivé plus tard, parti "
                "plus tôt ou qui a seulement présidé n'en a pas ici.",
            )
        )

    matches = [
        row
        for row in feed.rows
        if filters.keep(row.subject, row.result, row.bill, row.date)
        and (wanted_position is None or row.position == wanted_position)
    ]
    kept = matches[:limit]
    truncated = len(matches) > limit
    if truncated:
        notes.append(
            fr_or_en(
                lang,
                f"Showing the newest {limit} of {len(matches)} matching votes; narrow with "
                "start_date, end_date, position, result, keyword or bill, or raise limit (up "
                f"to {constants.VOTES_LIMIT_MAX}).",
                f"{limit} votes les plus récents affichés sur {len(matches)} ; affinez avec "
                "start_date, end_date, position, result, keyword ou bill, ou augmentez limit "
                f"(jusqu'à {constants.VOTES_LIMIT_MAX}).",
            )
        )
    return MemberVotes(
        person_id=person_id,
        first_name=first_name or "",
        last_name=last_name or "",
        current_party=feed.party,
        current_constituency=feed.constituency,
        current_province=feed.province,
        session=key,
        votes_recorded=len(feed.rows),
        matching=_counts([row.position for row in matches]),
        votes=kept,
        truncated=truncated,
        provenance=make_provenance(
            source=constants.PROVENANCE_SOURCE,
            url=url,
            cached=cached and resolved.cached,
            schema_name="ourcommons.MemberVotes",
            freshness=fr_or_en(
                lang,
                "The House updates a member's votes as votes are held; cached 10 minutes.",
                "La Chambre met à jour les votes d'un député au fil des votes ; mis en cache "
                "10 minutes.",
            ),
            coverage=fr_or_en(
                lang,
                "One session per call, and only votes where the member has a ballot (yea, nay "
                "or paired): a vote the member missed is not listed, and the feed does not say "
                "whether the member held the seat then. `current_party`, `current_constituency` "
                "and `current_province` are the member's most recent caucus, riding and province "
                "(the current ones, or the last held for a former member), which the feed prints "
                "on every row: a member who has since changed caucus or riding shows the new one "
                "on earlier votes too. For the party and riding on the day of a vote, call "
                "ourcommons_get_vote with its session, vote_number and name.",
                "Une session par appel, et seulement les votes où le député a un vote (pour, "
                "contre ou pairé) : un vote manqué n'est pas listé, et le fil ne dit pas si le "
                "député occupait le siège à ce moment. `current_party`, `current_constituency` "
                "et `current_province` sont le caucus, la circonscription et la province les "
                "plus récents du député (les actuels, ou les derniers détenus pour un ancien "
                "député), que le fil affiche sur chaque ligne : un député qui a depuis changé de "
                "caucus ou de circonscription montre le nouveau aussi sur ses votes antérieurs. "
                "Pour le parti et la circonscription le jour d'un vote, appelez "
                "ourcommons_get_vote avec sa session, son vote_number et son name.",
            ),
            limits=join_limits(*notes),
            lang=lang,
        ),
    )
