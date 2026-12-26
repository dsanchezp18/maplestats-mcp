"""Client for the Canada Gazette RSS feeds and issue pages."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date
from urllib.parse import urldefrag, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup, Tag
from bs4.element import NavigableString
from defusedxml import DefusedXmlException, ElementTree

from maplestats_mcp.modules.gazette import constants
from maplestats_mcp.modules.gazette.schemas import (
    Issue,
    IssueList,
    IssueNotices,
    Notice,
    NoticeText,
)
from maplestats_mcp.shared.cache import cached_fetch, forget
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.fr_typography import fr_or_en, lang_error
from maplestats_mcp.shared.http import get_raw
from maplestats_mcp.shared.rate_limiter import get_limiter

_LIMITER = get_limiter(
    constants.RATE_LIMIT_SOURCE,
    rate=constants.RATE_LIMIT_PER_SECOND,
    capacity=constants.RATE_LIMIT_CAPACITY,
)
_TEXT_TAGS = ("h3", "h4", "h5", "p", "li", "td", "th", "dd", "dt")
# An issue's table of contents: /rp-pr/p1/2026/2026-09-26/html/index-eng.html.
# The feeds also carry other items, such as the Consolidated Index of
# Statutory Instruments at /rp-pr/p2/2026/2026-06-30-c2/index-eng.html
# (live 2026-10-03), which are not issues and have no html/index page.
_ISSUE_LINK = re.compile(r"/rp-pr/p[12]/\d{4}/(\d{4}-\d{2}-\d{2})/html/index-(?:eng|fra)\.html$")
# An extra edition: /rp-pr/p1/2026/2026-12-21-x10/html/extra10-eng.html. The feeds also write
# "2025-03-15x2", "p2//2021" and "sor-dors236-eng..html" (live 2026-12-26).
_EXTRA_LINK = re.compile(
    r"/rp-pr/p[12]/+\d{4}/(\d{4}-\d{2}-\d{2})-?x(\d+)/html/[^/]+-(?:eng|fra)\.+html$"
)
_ISSUE_ARGUMENT = re.compile(r"(\d{4}-\d{2}-\d{2})(?:-?x(\d+))?")
# gazette.gc.ca answers a missing page with HTTP 200 and the Canada.ca error
# template, titled "... (Erreur 404) ... / ... (Error 404) ..." (live 2026-10-03).
_SOFT_404 = re.compile(r"<title>[^<]*\((?:Error|Erreur) 404\)", re.IGNORECASE)


def _lang(lang: str) -> str:
    return "fra" if lang == "fr" else "eng"


def _cache_key(url: str) -> str:
    return f"gazette:{url}"


def _part(part: int, lang: str = "en") -> int:
    if part not in (1, 2):
        raise lang_error(
            InvalidInput,
            lang,
            f"part must be 1 or 2, got {part}.",
            f"part doit valoir 1 ou 2 ; reçu {part}.",
        )
    return part


async def _fetch(
    url: str,
    ttl: int,
    lang: str = "en",
    validate: Callable[[bytes], object] | None = None,
) -> tuple[bytes, bool]:
    """The body, cached; `validate` raises for a body that is not the expected page.

    It runs inside the cached fetch, so a page served with 200 that is not the page
    (a maintenance page) is not kept for the TTL. A checked fetch has its own cache
    entry: sharing one with an unchecked read (get_notice on an issue's index page) let
    a page that was never checked be served to the check, and the check then failed on
    the cached copy for the whole TTL.
    """

    async def fetch() -> bytes:
        await _LIMITER.acquire()
        try:
            content = (await get_raw(url, timeout=60.0)).content
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 404:
                raise lang_error(
                    NotFound,
                    lang,
                    f"gazette: nothing published at {url}.",
                    f"gazette : rien n'est publié à {url}.",
                ) from exc
            raise lang_error(
                UpstreamError,
                lang,
                f"gazette: {url} returned HTTP {status}.",
                f"gazette : {url} a renvoyé HTTP {status}.",
            ) from exc
        except httpx.HTTPError as exc:
            raise lang_error(
                UpstreamUnavailable,
                lang,
                f"gazette: {url} did not respond in time.",
                f"gazette : {url} n'a pas répondu à temps.",
            ) from exc
        if _SOFT_404.search(content[:4000].decode("utf-8", "replace")):
            raise lang_error(
                NotFound,
                lang,
                f"gazette: nothing published at {url} (the site's not-found page).",
                f"gazette : rien n'est publié à {url} (page « introuvable » du site).",
            )
        if validate is not None:
            validate(content)
        return content

    key = _cache_key(url) if validate is None else f"{_cache_key(url)}#checked"
    return await cached_fetch(key, ttl, fetch)


def _clean(text: str) -> str:
    return " ".join(text.split())


def _issue_key(link: str) -> tuple[date, int | None] | None:
    """The date of the issue a link opens, and its number when it is an extra edition."""
    path = urlparse(link).path
    regular, extra = _ISSUE_LINK.search(path), _EXTRA_LINK.search(path)
    match = regular or extra
    if match is None:
        return None
    try:
        return date.fromisoformat(match.group(1)), int(extra.group(2)) if extra else None
    except ValueError:
        return None


async def _feed_issues(part: int, lang: str) -> tuple[list[Issue], str, bool]:
    """Every issue of the feed, newest first, with the feed's address and cache state."""
    url = constants.FEED_URL.format(part=part, lang=_lang(lang))
    feed, cached = await _fetch(url, constants.CACHE_TTL_FEED_SECONDS, lang)
    try:
        root = ElementTree.fromstring(feed)
    except (ElementTree.ParseError, DefusedXmlException) as exc:
        # The raw bytes were cached before parsing: drop them so one bad body
        # is not served for the whole feed TTL.
        forget(_cache_key(url))
        raise lang_error(
            UpstreamError,
            lang,
            f"gazette: the feed at {url} is not valid XML.",
            f"gazette : le fil à {url} n'est pas un XML valide.",
        ) from exc
    issues: dict[tuple[date, int | None], Issue] = {}
    for item in root.findall("./channel/item"):
        link = (item.findtext("link") or "").strip()
        # Only issues: the pubDate of another item (the quarterly and
        # Consolidated Indexes) is not a publication day, and get_issue would
        # open a page that does not exist for it.
        key = _issue_key(link)
        if key is None:
            continue
        # A Part II extra edition has one item per instrument, all with the same title.
        issues.setdefault(
            key,
            Issue(
                part=part,
                date=key[0],
                extra=key[1],
                title=_clean(item.findtext("title") or ""),
                url=link,
            ),
        )
    ordered = sorted(issues.values(), key=lambda i: (i.date, i.extra or 0), reverse=True)
    return ordered, url, cached


async def list_issues(
    part: int = 1, *, limit: int = constants.ISSUES_DEFAULT, lang: str = "en"
) -> IssueList:
    _part(part, lang)
    if limit < 1 or limit > constants.ISSUES_MAX:
        raise lang_error(
            InvalidInput,
            lang,
            f"limit must be between 1 and {constants.ISSUES_MAX}, got {limit}.",
            f"limit doit être compris entre 1 et {constants.ISSUES_MAX} ; reçu {limit}.",
        )
    issues, url, cached = await _feed_issues(part, lang)
    shown = issues[:limit]
    extras = sum(issue.extra is not None for issue in issues)
    return IssueList(
        issues=shown,
        total_in_feed=len(issues),
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=url,
            cached=cached,
            schema_name="gazette.IssueList",
            freshness=fr_or_en(
                lang,
                "Part I every Saturday; Part II every second Wednesday",
                "Partie I chaque samedi ; Partie II un mercredi sur deux",
            ),
            limits=fr_or_en(
                lang,
                f"Returned the {len(shown)} most recent of the {len(issues)} issues in the "
                f"feed ({extras} of them extra editions); raise limit for older ones.",
                f"Les {len(shown)} numéros les plus récents sur les {len(issues)} du fil "
                f"(dont {extras} éditions spéciales) sont renvoyés ; augmentez limit pour les "
                "plus anciens.",
            )
            if len(shown) < len(issues)
            else None,
            lang=lang,
        ),
    )


def _parse_issue(html: str, base_url: str) -> list[Notice]:
    soup = BeautifulSoup(html, "html.parser")
    main = soup.find("main") or soup
    notices: list[Notice] = []
    section = organization = act = None
    for el in main.find_all(["h2", "h3", "h4", "a"]):
        text = _clean(el.get_text())
        if el.name == "h2":
            section, organization, act = text or None, None, None
        elif el.name == "h3":
            organization, act = text or None, None
        elif el.name == "h4":
            act = text or None
        else:
            href = str(el.get("href") or "")
            target, fragment = urldefrag(href)
            # Section headers link to the whole section page; notices carry an anchor
            # (Part I) or point to a single instrument page (Part II).
            if not target.endswith(".html") or href.startswith("#"):
                continue
            if not fragment and text == section:
                continue
            notices.append(
                Notice(
                    title=text,
                    section=section,
                    organization=organization,
                    act=act,
                    url=urljoin(base_url, href),
                )
            )
    return notices


def _issue_notices(page: bytes, url: str, lang: str) -> list[Notice]:
    """The notices of an issue page; an issue page without any is not one.

    The soft-404 template is the only other 200 page recognised on its own. A
    maintenance page has no notice links either, and every issue the live pages
    showed (Part I and Part II) has them, so a page with none is an upstream error
    rather than an empty issue.
    """
    notices = _parse_issue(page.decode("utf-8-sig", "replace"), url)
    if not notices:
        raise lang_error(
            UpstreamError,
            lang,
            f"gazette: no notice links on {url}; the page may be a maintenance page or have "
            "changed.",
            f"gazette : aucun lien d'avis sur {url} ; la page est peut-être une page "
            "d'entretien ou a changé.",
        )
    return notices


def _extra_notices(page: bytes, url: str, part: int, lang: str) -> list[Notice]:
    """The notices of an extra edition, whose page is their text, not a contents list."""
    soup = BeautifulSoup(page.decode("utf-8-sig", "replace"), "html.parser")
    main = soup.find("main") or soup
    notices: list[Notice] = []
    # Part I: an anchored h2 (organization), then h3 (act) and h4 (title). A Part II page
    # is one instrument, named by its h1. An explanatory note (h2 id "rias") is linked too,
    # since gazette_get_notice stops at it, but its own headings name no notice.
    for el in main.find_all(["h2", "h3", "h4"]) if part == 1 else []:
        text = _clean(el.get_text())
        if el.name == "h2":
            if el.get("id"):
                target = f"{url}#{el['id']}"
                notices.append(
                    Notice(
                        title=text, organization=None if el["id"] == "rias" else text, url=target
                    )
                )
        elif notices and notices[-1].organization is None:
            continue
        elif notices and el.name == "h3" and notices[-1].act is None:
            notices[-1].act = notices[-1].title = text
        elif notices and el.name == "h4":
            named = notices[-1].title not in (notices[-1].act, notices[-1].organization)
            notices[-1].title = f"{notices[-1].title}; {text}" if named else text
    if notices:
        return notices
    heading = main.find("h1")
    title = _clean(heading.get_text()) if isinstance(heading, Tag) else ""
    if not title:
        raise lang_error(
            UpstreamError,
            lang,
            f"gazette: no heading on {url}; the page may be a maintenance page or have changed.",
            f"gazette : aucun titre sur {url} ; la page est peut-être une page d'entretien ou a "
            "changé.",
        )
    return [Notice(title=title, url=url)]


async def _extra_issue(part: int, when: date, extra: int | None, lang: str) -> IssueNotices | None:
    """The extra editions of a date (one of them when `extra` is given), or None."""
    year_url = constants.YEAR_URL.format(part=part, year=when.year, lang=_lang(lang))
    try:
        page, cached = await _fetch(year_url, constants.CACHE_TTL_FEED_SECONDS, lang)
    except NotFound:
        return None
    soup = BeautifulSoup(page.decode("utf-8-sig", "replace"), "html.parser")
    pages: dict[str, int] = {}
    for link in soup.find_all("a", href=True):
        url = urljoin(year_url, str(link["href"]))
        found = _issue_key(url)
        if found and found[0] == when and found[1] is not None and extra in (None, found[1]):
            pages[url] = found[1]
    if not pages:
        return None
    notices: list[Notice] = []
    for url in pages:
        body, page_cached = await _fetch(
            url,
            constants.CACHE_TTL_PAGE_SECONDS,
            lang,
            validate=lambda content, url=url: _extra_notices(content, url, part, lang),
        )
        cached = cached and page_cached
        notices += _extra_notices(body, url, part, lang)
    numbers = set(pages.values())
    address = next(iter(pages)) if len(pages) == 1 else year_url
    return IssueNotices(
        part=part,
        date=when,
        extra=numbers.pop() if len(numbers) == 1 else None,
        url=address,
        notices=notices,
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=address,
            cached=cached,
            schema_name="gazette.IssueNotices",
            lang=lang,
        ),
    )


async def get_issue(part: int = 1, issue_date: str | None = None, lang: str = "en") -> IssueNotices:
    _part(part, lang)
    if issue_date:
        try:
            match = _ISSUE_ARGUMENT.fullmatch(issue_date.strip())
            if match is None:
                raise ValueError(issue_date)
            when = date.fromisoformat(match.group(1))
        except ValueError as exc:
            raise lang_error(
                InvalidInput,
                lang,
                "issue_date must be YYYY-MM-DD, with -x and the number for an extra edition "
                f"(2026-12-21-x10), got {issue_date!r}.",
                "issue_date doit être au format AAAA-MM-JJ, suivi de -x et du numéro pour une "
                f"édition spéciale (2026-12-21-x10) ; reçu {issue_date!r}.",
            ) from exc
        if match.group(2):
            number = int(match.group(2))
            edition = await _extra_issue(part, when, number, lang)
            if edition is None:
                raise lang_error(
                    NotFound,
                    lang,
                    f"gazette: no extra edition number {number} of Part {part} on {when}.",
                    f"gazette : aucune édition spéciale numéro {number} de la Partie {part} le "
                    f"{when}.",
                )
            return edition
    else:
        issues, _, _ = await _feed_issues(part, lang)
        latest = next((issue for issue in issues if issue.extra is None), None)
        if latest is None:
            raise lang_error(
                NotFound,
                lang,
                f"gazette: no Part {part} issues in the feed.",
                f"gazette : aucun numéro de la Partie {part} dans le fil.",
            )
        when = latest.date
    url = constants.ISSUE_URL.format(
        part=part, year=when.year, date=when.isoformat(), lang=_lang(lang)
    )
    try:
        page, cached = await _fetch(
            url,
            constants.CACHE_TTL_PAGE_SECONDS,
            lang,
            validate=lambda body: _issue_notices(body, url, lang),
        )
    except NotFound:
        edition = await _extra_issue(part, when, None, lang) if issue_date else None
        if edition is None:
            raise
        return edition
    return IssueNotices(
        part=part,
        date=when,
        url=url,
        notices=_issue_notices(page, url, lang),
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=url,
            cached=cached,
            schema_name="gazette.IssueNotices",
            lang=lang,
        ),
    )


def _own_lines(el: Tag) -> list[str]:
    """The lines of one text element, in order.

    An element with no text element inside it is one line. One that wraps others (a
    list item holding a paragraph and a sub-list, a cell holding two paragraphs) gives
    each inner text element its own line, and any text of its own between them
    ("(a) sub one" stays apart from "Item one"). Joining the whole element's text, as
    this used to, ran the parts together: "Item one(a) sub one" and "Cell para 1Cell
    para 2". Inline tags (a strong, a link) are joined without a space, so a comma after
    one stays attached; a line break becomes a space in _notice_text.
    """
    lines: list[str] = []
    own: list[str] = []

    def flush() -> None:
        text = _clean("".join(own))
        own.clear()
        if text:
            lines.append(text)

    for child in el.children:
        if isinstance(child, Tag) and (child.name in _TEXT_TAGS or child.find(_TEXT_TAGS)):
            flush()
            lines.extend(_own_lines(child))
        elif isinstance(child, Tag):
            own.append(child.get_text())
        elif type(child) is NavigableString:
            own.append(str(child))
    flush()
    return lines


def _add_text(el: Tag, lines: list[str], covered: set[int]) -> None:
    """Append the lines of `el`, a text element, unless it is already covered.

    `covered` holds the elements already read, whose inner elements are part of their
    lines, and the parts of the page that are not notice text (see _notice_text): an
    element that is one of them or inside one is skipped, so no text is read twice.
    """
    if el.name not in _TEXT_TAGS or id(el) in covered:
        return
    if any(id(parent) in covered for parent in el.parents):
        return
    covered.add(id(el))
    for text in _own_lines(el):
        if not lines or lines[-1] != text:
            lines.append(text)


def _notice_text(soup: BeautifulSoup, fragment: str, lang: str = "en") -> tuple[str | None, str]:
    for br in soup.find_all("br"):
        br.replace_with(" ")
    # Canada.ca pages (WET) end <main> with a page-details block ("Report a problem on
    # this page", "Date modified: ..."), inside <main>, so stopping at </main> keeps the
    # footer out but not that block. Marking it covered skips all of it.
    covered = {
        id(el) for el in [*soup.find_all(class_="pagedetails"), *soup.find_all(id="wb-dtmd")]
    }
    if not fragment:
        main = soup.find("main") or soup
        heading = main.find("h1")
        lines: list[str] = []
        for el in main.find_all(_TEXT_TAGS):
            _add_text(el, lines, covered)
        return (_clean(heading.get_text()) if isinstance(heading, Tag) else None, "\n".join(lines))
    anchor = soup.find(id=fragment)
    if not isinstance(anchor, Tag):
        raise lang_error(
            NotFound,
            lang,
            f"gazette: no notice #{fragment} on the page.",
            f"gazette : aucun avis #{fragment} sur la page.",
        )
    main = soup.find("main")
    # find_all_next() runs to the end of the document: past </main> it would read the
    # footer and navigation ("Contact us", "Date modified") into the last notice.
    scope = main if isinstance(main, Tag) and any(p is main for p in anchor.parents) else None
    lines = []
    for el in anchor.find_all_next():
        if scope is not None and not any(p is scope for p in el.parents):
            break
        if el is not anchor and el.get("id") and el.name in ("h2", "h3") and lines:
            break
        _add_text(el, lines, covered)
    return _clean(anchor.get_text()) or None, "\n".join(lines)


async def get_notice(url: str, lang: str = "en") -> NoticeText:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in constants.ALLOWED_HOSTS:
        raise lang_error(
            InvalidInput,
            lang,
            "url must be a gazette.gc.ca link from gazette_get_issue.",
            "url doit être un lien gazette.gc.ca tiré de gazette_get_issue.",
        )
    page, fragment = urldefrag(url)
    body, cached = await _fetch(page, constants.CACHE_TTL_PAGE_SECONDS, lang)
    html = body.decode("utf-8-sig", "replace")
    title, text = _notice_text(BeautifulSoup(html, "html.parser"), fragment, lang)
    truncated = len(text) > constants.NOTICE_TEXT_MAX
    return NoticeText(
        url=url,
        title=title,
        text=text[: constants.NOTICE_TEXT_MAX],
        truncated=truncated,
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=url,
            cached=cached,
            schema_name="gazette.NoticeText",
            # The text is in the language of the linked page, whatever lang is.
            limits=fr_or_en(
                lang,
                "unofficial text extract; the published Gazette is authoritative",
                "extrait non officiel du texte ; seule la Gazette publiée fait foi. Le texte est "
                "dans la langue de la page liée (-fra.html pour le français)",
            ),
            lang=lang,
        ),
    )
