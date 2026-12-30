"""Client for StatCan's standard definitions: variables, classifications and
statistical units, listed on www.statcan.gc.ca and defined in IMDB (www23).

Neither host is behind the Cloudflare check that www150's catalogue and
publication pages have answered since November 2026 (checked live 2026-11-29),
so these pages are the route to StatCan's own wording of a concept while the
guides read by statcan/reference are blocked. See constants.py for the page
layouts and their quirks.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, date, datetime
from typing import Any

import httpx
from bs4 import BeautifulSoup, Tag

from maplestats_mcp.modules.statcan.concepts import constants
from maplestats_mcp.modules.statcan.concepts.schemas import (
    ConceptCategory,
    ConceptDefinition,
    ConceptLink,
    ConceptListing,
    ConceptSearchResult,
    ConceptSection,
    ConceptVersion,
)
from maplestats_mcp.modules.statcan.lang import current_lang, say, use_lang
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.http import new_client, raise_if_cloudflare_challenge
from maplestats_mcp.shared.rate_limiter import get_limiter
from maplestats_mcp.shared.retrying import RETRY_STATUSES, get_with_retry

_LIMITER = get_limiter(
    constants.RATE_LIMIT_SOURCE,
    rate=constants.RATE_LIMIT_PER_SECOND,
    capacity=constants.RATE_LIMIT_CAPACITY,
)

_client = new_client(follow_redirects=True)
# StatCan's own 404 page, where IMDB redirects an unknown id (it answers 503).
_NOT_FOUND_PAGE = "srvmsg404"

# An IMDB link to a variable, a statistical unit or a classification. The script
# name is lower case in a few links of the list, and "&" is "&amp;" in raw HTML.
_LINK = re.compile(
    r"imdb/p3(var|vd)(?:_f)?\.pl\?Function=(DEC|Unit|getVD)&(?:amp;)?(?:Id|TVD)=(\d+)",
    re.IGNORECASE,
)
_CONCEPT_ID = re.compile(r"^(variable|classification|statistical_unit|unit)[-:_ ]?(\d+)$")
_LEVELS = re.compile(r"[?&](?:amp;)?MLV=(\d+)")

_KIND_LABELS = {
    "variable": ("variable", "variable"),
    "classification": ("classification", "classification"),
    "statistical_unit": ("statistical unit", "unité statistique"),
}


def _context(tool: str) -> str:
    return f"statcan_concepts:{tool}"


def _clean(text: str) -> str:
    text = " ".join(text.replace("\xa0", " ").split())
    # get_text(" ") leaves a space between an inline tag and the full stop after it.
    return re.sub(r" ([.,)])", r"\1", text)


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold().replace("œ", "oe"))
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _attr(tag: Tag, name: str) -> str:
    value = tag.get(name)
    return value if isinstance(value, str) else ""


def _classes(tag: Tag) -> list[str]:
    value = tag.get("class")
    return [str(v) for v in value] if isinstance(value, list) else []


def _decode(response: httpx.Response) -> str:
    """A page's text. IMDB's French pages are windows-1252 sent with no charset
    (checked 2026-11-29), which httpx reads as UTF-8 with U+FFFD for every accent."""
    try:
        return response.content.decode("utf-8")
    except UnicodeDecodeError:
        return response.content.decode("cp1252", errors="replace")


def _link_identity(href: str) -> tuple[str, int] | None:
    match = _LINK.search(href)
    if match is None:
        return None
    script, function, number = match.group(1).lower(), match.group(2).lower(), int(match.group(3))
    if script == "vd":
        return "classification", number
    return ("statistical_unit" if function == "unit" else "variable"), number


def _concept_id(kind: str, number: int) -> str:
    return f"{kind}-{number}"


def _page_url(kind: str, number: int, lang: str) -> str:
    script, function, parameter = constants.KINDS[kind]
    suffix = "_f" if lang == "fr" else ""
    return f"{constants.IMDB_BASE}/{script}{suffix}.pl?Function={function}&{parameter}={number}"


def _check_lang(tool: str, lang: str) -> None:
    if lang not in ("en", "fr"):
        raise InvalidInput(f"{_context(tool)}: lang must be one of ('en', 'fr'), got {lang!r}.")


async def _fetch(url: str, tool: str, ttl: int, missing: str | None = None) -> tuple[str, bool]:
    """A page's HTML, cached. `missing` is the NotFound message for IMDB's unknown-id page."""

    async def fetch() -> str:
        await _LIMITER.acquire()
        try:
            # The unknown-id page answers 503 (statcan/surveys saw 500 before
            # 2026-10-29): a deterministic answer, so it is not retried.
            response = await get_with_retry(
                _client, url, retry_statuses=RETRY_STATUSES - {500, 503}
            )
            if response.status_code in (500, 503) and _NOT_FOUND_PAGE not in str(response.url):
                response = await get_with_retry(_client, url)
        except httpx.HTTPError as exc:
            raise UpstreamUnavailable(
                say(
                    f"{_context(tool)}: {url} did not respond in time. Try again shortly.",
                    f"{_context(tool)} : {url} n'a pas répondu à temps. Réessayez sous peu.",
                )
            ) from exc
        raise_if_cloudflare_challenge(response)
        # Judged here, not after cached_fetch, which stores whatever fetch() returns.
        if response.status_code != 200 and _NOT_FOUND_PAGE in str(response.url):
            raise NotFound(
                missing
                or say(
                    f"{_context(tool)}: {url} was not found.",
                    f"{_context(tool)} : {url} est introuvable.",
                )
            )
        if response.status_code != 200:
            raise UpstreamError(
                say(
                    f"{_context(tool)}: {url} returned HTTP {response.status_code}.",
                    f"{_context(tool)} : {url} a renvoyé HTTP {response.status_code}.",
                )
            )
        return _decode(response)

    return await cached_fetch(f"statcan-concepts:page:{url}", ttl, fetch)


# --- The list ------------------------------------------------------------------


def _parse_list(html: str) -> list[ConceptListing]:
    soup = BeautifulSoup(html, "html.parser")
    found: list[ConceptListing] = []
    for row in soup.select("table tr"):
        cells = row.find_all("td", recursive=False)
        if len(cells) < 2:
            continue
        link = cells[0].find("a", href=True)
        if not isinstance(link, Tag):
            continue
        identity = _link_identity(_attr(link, "href"))
        title = _clean(link.get_text(" ", strip=True))
        if identity is None or not title:
            continue
        kind, number = identity
        subjects = [s for s in (_clean(p) for p in cells[1].get_text(" ").split(";")) if s]
        found.append(
            ConceptListing(
                concept_id=_concept_id(kind, number),
                title=title,
                kind=kind,  # type: ignore[arg-type]
                subjects=subjects,
                url=_attr(link, "href").replace("&amp;", "&"),
            )
        )
    return found


def _rank(listing: ConceptListing, words: list[str], folded_query: str) -> int | None:
    """3 for the title itself, 2 for a title starting with the query, 1 for every word
    in the title, 0 for words found only with the subjects; None for no match."""
    title = _fold(listing.title)
    if title == folded_query:
        return 3
    if title.startswith(folded_query):
        return 2
    if all(word in title for word in words):
        return 1
    haystack = f"{title} {_fold(' '.join(listing.subjects))}"
    return 0 if all(word in haystack for word in words) else None


# Endings cut when a word matches nothing: StatCan titles say "Employed person" and
# "Employee", not "employment". Longest first; the stem keeps at least four letters.
_SUFFIXES = ("ments", "ations", "ment", "ation", "ings", "ing", "ers", "ees", "er", "ed", "es", "s")


def _stem(word: str) -> str:
    for suffix in _SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


async def search(
    query: str = "",
    *,
    kind: str | None = None,
    subject: str | None = None,
    limit: int = constants.SEARCH_LIMIT_DEFAULT,
    offset: int = 0,
    lang: str = "en",
) -> ConceptSearchResult:
    """StatCan's standard variables, classifications and statistical units whose title
    (or subject) holds every word of `query`; all of them with an empty query."""
    tool = "search"
    use_lang(lang)
    _check_lang(tool, lang)
    if kind is not None and kind not in constants.KINDS:
        raise InvalidInput(
            say(
                f"{_context(tool)}: kind must be one of {sorted(constants.KINDS)}, got {kind!r}.",
                f"{_context(tool)} : kind doit être l'un de {sorted(constants.KINDS)}, "
                f"reçu {kind!r}.",
            )
        )
    if limit < 1 or limit > constants.SEARCH_LIMIT_MAX or offset < 0:
        raise InvalidInput(
            say(
                f"{_context(tool)}: limit must be between 1 and {constants.SEARCH_LIMIT_MAX} "
                f"and offset 0 or more, got limit={limit}, offset={offset}.",
                f"{_context(tool)} : limit doit être entre 1 et {constants.SEARCH_LIMIT_MAX} "
                f"et offset au moins 0, reçu limit={limit}, offset={offset}.",
            )
        )
    url = constants.LIST_URL_FR if lang == "fr" else constants.LIST_URL_EN
    html, was_cached = await _fetch(url, tool, constants.CACHE_TTL_LIST_SECONDS)
    listings = _parse_list(html)
    if not listings:
        # A page with no rows is a changed layout or an error page served with 200,
        # never "StatCan has no standards".
        raise UpstreamError(
            say(
                f"{_context(tool)}: {url} listed no concepts; its layout may have changed.",
                f"{_context(tool)} : {url} n'a listé aucun concept ; sa mise en page a "
                "peut-être changé.",
            )
        )
    total_listed = len(listings)

    matched = listings
    if kind is not None:
        matched = [x for x in matched if x.kind == kind]
    if subject and subject.strip():
        wanted = _fold(subject.strip())
        matched = [x for x in matched if any(wanted in _fold(s) for s in x.subjects)]
    folded_query = " ".join(_fold(query).split())
    stemmed: str | None = None
    if folded_query:
        words = folded_query.split()
        ranked = [(rank, x) for x in matched if (rank := _rank(x, words, folded_query)) is not None]
        stems = [_stem(word) for word in words]
        if not ranked and stems != words:
            stemmed = " ".join(stems)
            ranked = [(rank, x) for x in matched if (rank := _rank(x, stems, stemmed)) is not None]
        ranked.sort(key=lambda pair: (-pair[0], len(pair[1].title), pair[1].title))
        matched = [x for _, x in ranked]

    page = matched[offset : offset + limit]
    every_subject = sorted({s for x in listings for s in x.subjects}) if not matched else []
    coverage = say(
        f"The {total_listed} standard variables, classifications and statistical units "
        "Statistics Canada lists; a concept defined only for one survey is in that survey's "
        "IMDB record (statcan_surveys_get_survey_metadata) or its guide.",
        f"Les {total_listed} variables, classifications et unités statistiques normalisées "
        "que liste Statistique Canada ; un concept propre à une enquête se trouve dans la "
        "fiche BMDI de l'enquête (statcan_surveys_get_survey_metadata) ou dans son guide.",
    )
    limits = None
    if len(matched) > offset + len(page):
        limits = say(
            f"{len(page)} of {len(matched)} matches from offset {offset}; pass "
            f"offset={offset + len(page)} for the next ones.",
            f"{len(page)} des {len(matched)} résultats à partir de offset {offset} ; passez "
            f"offset={offset + len(page)} pour les suivants.",
        )
    if stemmed is not None and matched:
        note = say(
            f"Nothing matched {query!r}; these match the word stems {stemmed!r}.",
            f"Rien ne correspondait à {query!r} ; voici les résultats pour les radicaux "
            f"{stemmed!r}.",
        )
        limits = f"{note} {limits}" if limits else note
    return ConceptSearchResult(
        query=query,
        kind=kind,  # type: ignore[arg-type]
        subject=subject,
        concepts=page,
        returned_count=len(page),
        total_matched=len(matched),
        subjects=every_subject,
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=url,
            cached=was_cached,
            schema_name="statcan_concepts.ConceptSearchResult",
            coverage=coverage,
            limits=limits,
            lang=current_lang(),
        ),
    )


# --- One definition --------------------------------------------------------------


def _resolve(concept: str, tool: str) -> tuple[str, int]:
    text = concept.strip()
    match = _CONCEPT_ID.match(text.lower())
    if match is not None:
        kind = "statistical_unit" if match.group(1) == "unit" else match.group(1)
        return kind, int(match.group(2))
    identity = _link_identity(text)
    if identity is not None:
        return identity
    raise InvalidInput(
        say(
            f"{_context(tool)}: concept must be a concept_id from statcan_concepts_search "
            f"('variable-80680', 'classification-1323783', 'statistical_unit-32746') or "
            f"an IMDB page URL, got {concept!r}.",
            f"{_context(tool)} : concept doit être un concept_id de statcan_concepts_search "
            f"(« variable-80680 », « classification-1323783 », « statistical_unit-32746 ») "
            f"ou l'URL d'une page de la BMDI, reçu {concept!r}.",
        )
    )


def _block_text(tag: Tag) -> str:
    if tag.name in ("ul", "ol"):
        items = [_clean(li.get_text(" ", strip=True)) for li in tag.find_all("li")]
        return "\n".join(f"- {item}" for item in items if item)
    if tag.name == "table":
        rows = [
            " | ".join(_clean(c.get_text(" ", strip=True)) for c in row.find_all(["th", "td"]))
            for row in tag.find_all("tr")
        ]
        return "\n".join(row for row in rows if row)
    return _clean(tag.get_text(" ", strip=True))


def _blocks_after(heading: Tag) -> list[Tag]:
    """The elements between a heading and the next heading of its level."""
    found: list[Tag] = []
    for sibling in heading.next_siblings:
        if isinstance(sibling, Tag):
            if sibling.name == heading.name:
                break
            found.append(sibling)
    return found


def _status(soup: BeautifulSoup) -> str | None:
    paragraph = soup.find("p", class_="status")
    if not isinstance(paragraph, Tag):
        return None
    text = _clean(paragraph.get_text(" ", strip=True))
    # "Status: This standard ..." / "Statut : Cette norme ...".
    return text.split(":", 1)[1].strip() if ":" in text else text or None


def _date_modified(soup: BeautifulSoup) -> date | None:
    stamp = soup.find("time")
    if not isinstance(stamp, Tag):
        return None
    try:
        return date.fromisoformat(stamp.get_text(strip=True))
    except ValueError:
        return None


def _period(item: Tag) -> str | None:
    span = item.find("span", class_="date-small")
    return (_clean(span.get_text(" ", strip=True)) or None) if isinstance(span, Tag) else None


def _concept_links(blocks: list[Tag]) -> list[ConceptLink]:
    links: list[ConceptLink] = []
    for block in blocks:
        for item in block.find_all("li"):
            anchor = item.find("a", href=True)
            if not isinstance(anchor, Tag):
                continue
            href = _attr(anchor, "href").replace("&amp;", "&")
            identity = _link_identity(href)
            links.append(
                ConceptLink(
                    title=_clean(anchor.get_text(" ", strip=True)),
                    period=_period(item),
                    concept_id=_concept_id(*identity) if identity else None,
                    url=href,
                )
            )
    return links


def _versions(blocks: list[Tag]) -> list[ConceptVersion]:
    versions: list[ConceptVersion] = []
    for block in blocks:
        if block.name != "ul":
            continue
        for item in block.find_all("li", recursive=False):
            strong = item.find("strong")
            title = _clean(strong.get_text(" ", strip=True)) if isinstance(strong, Tag) else ""
            if not title:
                continue
            notes = [
                _clean(p.get_text(" ", strip=True)) for p in item.find_all("p", recursive=False)
            ]
            # A linked title is an archived version's own page; the current one has no link.
            anchor = next(
                (
                    c
                    for c in item.children
                    if isinstance(c, Tag) and c.name == "a" and c.get("href")
                ),
                None,
            )
            versions.append(
                ConceptVersion(
                    title=title,
                    period=_period(item),
                    note=" ".join(n for n in notes if n) or None,
                    url=_attr(anchor, "href").replace("&amp;", "&") if anchor else None,
                )
            )
    return versions


def _categories(soup: BeautifulSoup) -> list[ConceptCategory]:
    table = soup.find("table")
    if not isinstance(table, Tag):
        return []
    found: list[ConceptCategory] = []
    body = table.find("tbody")
    for row in (body if isinstance(body, Tag) else table).find_all("tr"):
        code_cell = row.find("th")
        name_cell = row.find("td")
        if not isinstance(code_cell, Tag) or not isinstance(name_cell, Tag):
            continue
        # A multi-level classification repeats the category's name inside the code
        # cell, in a screen-reader span ("01.<span class="wb-inv">Agricultural...").
        for hidden in code_cell.find_all("span", class_="wb-inv"):
            hidden.decompose()
        code = _clean(code_cell.get_text(" ", strip=True))
        name = _clean(name_cell.get_text(" ", strip=True))
        if code and name:
            found.append(ConceptCategory(code=code, name=name))
    return found


def _category_definitions(html: str) -> dict[str, str]:
    """code -> definition, from a classification's "Display definitions" page: one
    h2 per category ("1 - In core housing need") with its paragraphs below."""
    soup = BeautifulSoup(html, "html.parser")
    found: dict[str, str] = {}
    for heading in soup.find_all("h2"):
        if not any(name.startswith("bg-def") for name in _classes(heading)):
            continue
        code = _clean(heading.get_text(" ", strip=True)).split(" - ", 1)[0].strip()
        text = "\n".join(t for t in (_block_text(b) for b in _blocks_after(heading)) if t)
        if code and text:
            found[code] = text
    return found


def _description(soup: BeautifulSoup) -> str | None:
    body = soup.find("div", class_="panel-body")
    if not isinstance(body, Tag):
        return None
    parts: list[str] = []
    for child in body.children:
        if not isinstance(child, Tag):
            continue
        if child.name == "h2":
            break
        if child.name == "p" and "status" not in _classes(child):
            parts.append(_clean(child.get_text(" ", strip=True)))
    return " ".join(p for p in parts if p) or None


def _is(heading: str, *starts: str) -> bool:
    return _fold(heading).startswith(starts)


async def get_definition(concept: str, *, lang: str = "en") -> ConceptDefinition:
    """One standard's page: a variable's or unit's definition and history, or a
    classification's codes, categories and (for a one-level classification) their
    definitions."""
    tool = "get_definition"
    use_lang(lang)
    _check_lang(tool, lang)
    kind, number = _resolve(concept, tool)
    concept_id = _concept_id(kind, number)
    url = _page_url(kind, number, lang)
    missing = say(
        f"{_context(tool)}: no {_KIND_LABELS[kind][0]} with id {number}; "
        "statcan_concepts_search lists the ids.",
        f"{_context(tool)} : aucune {_KIND_LABELS[kind][1]} avec l'identifiant {number} ; "
        "statcan_concepts_search liste les identifiants.",
    )
    html, was_cached = await _fetch(url, tool, constants.CACHE_TTL_PAGE_SECONDS, missing)
    soup = BeautifulSoup(html, "html.parser")
    main = soup.find("main")
    scope: Any = main if isinstance(main, Tag) else soup
    heading = scope.find("h1")
    title = _clean(heading.get_text(" ", strip=True)) if isinstance(heading, Tag) else ""
    if not title:
        raise UpstreamError(
            say(
                f"{_context(tool)}: {url} has no title; its layout may have changed.",
                f"{_context(tool)} : {url} n'a pas de titre ; sa mise en page a peut-être changé.",
            )
        )

    sections: list[ConceptSection] = []
    classifications: list[ConceptLink] = []
    versions: list[ConceptVersion] = []
    categories: list[ConceptCategory] = []
    description: str | None = None
    notes: list[str] = []

    if kind == "classification":
        description = _description(scope)
        categories = _categories(scope)
        definitions_link = scope.find("a", href=re.compile(r"[?&](?:amp;)?D=1\b"))
        levels = None
        href = ""
        if isinstance(definitions_link, Tag):
            href = _attr(definitions_link, "href").replace("&amp;", "&")
            found = _LEVELS.search(href)
            levels = int(found.group(1)) if found else None
        if href and levels == 1 and _link_identity(href) == (kind, number):
            definitions_html, _ = await _fetch(href, tool, constants.CACHE_TTL_PAGE_SECONDS)
            by_code = _category_definitions(definitions_html)
            categories = [
                c.model_copy(update={"definition": by_code.get(c.code)}) for c in categories
            ]
        elif levels is not None and levels > 1:
            notes.append(
                say(
                    f"Top level only: this classification has {levels} levels, and their "
                    "categories and definitions are not read here. The standard "
                    "classifications (NAICS, NOC, CIP, SGC) are in the rdaas_ tools.",
                    f"Premier niveau seulement : cette classification a {levels} niveaux, "
                    "dont les catégories et les définitions ne sont pas lues ici. Les "
                    "classifications normalisées (SCIAN, CNP, CPE, CGT) sont dans les outils "
                    "rdaas_.",
                )
            )
    else:
        for h2 in scope.find_all("h2"):
            name = _clean(h2.get_text(" ", strip=True))
            blocks = _blocks_after(h2)
            if _fold(name) == "classifications":
                classifications = _concept_links(blocks)
            elif _is(name, "relation to previous", "rapport avec la version"):
                versions = _versions(blocks)
            else:
                text = "\n".join(t for t in (_block_text(b) for b in blocks) if t)
                if name and text:
                    sections.append(ConceptSection(heading=name, text=text))

    categories_total = len(categories)
    if categories_total > constants.CATEGORIES_MAX:
        categories = categories[: constants.CATEGORIES_MAX]
        notes.append(
            say(
                f"First {constants.CATEGORIES_MAX} of {categories_total} categories.",
                f"Les {constants.CATEGORIES_MAX} premières des {categories_total} catégories.",
            )
        )
    versions_total = len(versions)
    if versions_total > constants.VERSIONS_MAX:
        versions = versions[: constants.VERSIONS_MAX]
        notes.append(
            say(
                f"The {constants.VERSIONS_MAX} latest of {versions_total} versions.",
                f"Les {constants.VERSIONS_MAX} plus récentes des {versions_total} versions.",
            )
        )

    modified = _date_modified(soup)
    label = say(*_KIND_LABELS[kind])
    stamp = say(f", page modified {modified}", f", page modifiée le {modified}") if modified else ""
    citation = say(
        f'Statistics Canada, "{title}" ({label}), {url}{stamp}.',
        f"Statistique Canada, « {title} » ({label}), {url}{stamp}.",
    )
    return ConceptDefinition(
        concept_id=concept_id,
        kind=kind,  # type: ignore[arg-type]
        title=title,
        status=_status(scope),
        description=description,
        sections=sections,
        categories=categories,
        categories_total=categories_total,
        classifications=classifications,
        versions=versions,
        versions_total=versions_total,
        date_modified=modified,
        url=url,
        citation=citation,
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=url,
            cached=was_cached,
            schema_name="statcan_concepts.ConceptDefinition",
            as_of=datetime(modified.year, modified.month, modified.day, tzinfo=UTC)
            if modified
            else None,
            limits=" ".join(notes) or None,
            lang=current_lang(),
        ),
    )
