"""Client for StatCan's survey directory and IMDB survey metadata.

Confirmed live 2026-09-21. The survey directory's listing page needs
the same browser-shaped session as the Reference/Analysis catalogues
(`modules/statcan/reference`) before it renders its ~899 survey links
-- a bare request without first visiting the page renders none,
confirmed live. This module keeps its own small `httpx.AsyncClient`
(the same pattern as `modules/statcan/reference/client.py`, not a
shared instance -- these are two independent modules) with
`follow_redirects=True`, warming up the session once per language
before its first real fetch.

IMDB itself needs no such warm-up (a bare request returns the full
survey page directly, confirmed live) -- only the directory listing
does.
"""

from __future__ import annotations

import asyncio
import re
import unicodedata
from collections.abc import Callable, Sequence
from typing import Any

import httpx
from bs4 import BeautifulSoup, Tag

from maplestats_mcp.modules.statcan.lang import current_lang, say, use_lang
from maplestats_mcp.modules.statcan.reference.constants import REFERER
from maplestats_mcp.modules.statcan.surveys import constants
from maplestats_mcp.modules.statcan.surveys.schemas import (
    RdcHolding,
    RdcSearchResult,
    RtraDataset,
    RtraSearchResult,
    SurveyLink,
    SurveyListing,
    SurveyListResult,
    SurveyMetadata,
    SurveyMethodology,
)
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.executor import run_parse
from maplestats_mcp.shared.http import get_raw, new_client, raise_if_cloudflare_challenge
from maplestats_mcp.shared.rate_limiter import get_limiter
from maplestats_mcp.shared.retrying import RETRY_STATUSES, get_with_retry

_LIMITER = get_limiter(
    constants.RATE_LIMIT_SOURCE,
    rate=constants.RATE_LIMIT_PER_SECOND,
    capacity=constants.RATE_LIMIT_CAPACITY,
)

# Every request sends a Referer: see statcan/reference/constants.py, REFERER.
_client = new_client(follow_redirects=True, headers={"Referer": REFERER})
# StatCan's own 404 page, where IMDB redirects an unknown survey id.
_NOT_FOUND_PAGE = "srvmsg404"
_warmed_list_langs: set[str] = set()


async def _get(url: str, **kwargs: Any) -> httpx.Response:
    """get_with_retry, with Cloudflare's bot challenge raised as CloudflareChallenge.

    www150 (the survey directory) has answered every automated request with the
    challenge (HTTP 403, Cf-Mitigated: challenge; seen live 2026-11-17). As a bare
    403 it became UpstreamError, so search_surveys never fell back to IMDB's index
    on www23, which still answers; CloudflareChallenge is an UpstreamUnavailable,
    the fallback's trigger.
    """
    response = await get_with_retry(_client, url, **kwargs)
    raise_if_cloudflare_challenge(response)
    return response


def _list_url(lang: str) -> str:
    return constants.SURVEY_LIST_URL_FR if lang == "fr" else constants.SURVEY_LIST_URL_EN


def _imdb_url(lang: str) -> str:
    return constants.IMDB_BASE_URL_FR if lang == "fr" else constants.IMDB_BASE_URL_EN


async def _warm_up_list(lang: str, *, force: bool = False) -> None:
    if lang in _warmed_list_langs and not force:
        return
    response = await _get(_list_url(lang))
    response.raise_for_status()
    _warmed_list_langs.add(lang)


def _directory_listings(html: str) -> list[SurveyListing]:
    soup = BeautifulSoup(html, "html.parser")
    found: list[SurveyListing] = []
    for link in soup.select("ul.ndm-surveys-az li a"):
        href_attr = link.get("href")
        href = href_attr if isinstance(href_attr, str) else ""
        segment = href.rstrip("/").rsplit("/", 1)[-1]
        if segment.isdigit():
            found.append(SurveyListing(survey_id=int(segment), name=link.get_text(strip=True)))
    return found


_SDDS = re.compile(r"[?&](?:amp;)?SDDS=(\d+)")


def _imdb_index_listings(html: str) -> list[SurveyListing]:
    soup = BeautifulSoup(html, "html.parser")
    found: list[SurveyListing] = []
    for link in soup.find_all("a", href=True):
        href = link.get("href")
        match = _SDDS.search(href if isinstance(href, str) else "")
        name = link.get_text(" ", strip=True)
        if match and name:
            found.append(SurveyListing(survey_id=int(match.group(1)), name=name))
    return found


async def _imdb_index(lang: str) -> tuple[list[SurveyListing], bool]:
    """Every survey in IMDB's alphabetical index (one page per letter), for when the
    directory is down. A letter with no page (404) is skipped."""
    template = constants.IMDB_INDEX_URL_FR if lang == "fr" else constants.IMDB_INDEX_URL_EN

    async def page(letter: str) -> list[SurveyListing]:
        await _LIMITER.acquire()
        response = await _get(template.format(letter=letter))
        if response.status_code == 404:
            return []
        response.raise_for_status()
        return _imdb_index_listings(response.text)

    async def fetch() -> list[SurveyListing]:
        try:
            pages = await asyncio.gather(*(page(x) for x in constants.IMDB_INDEX_LETTERS))
        except httpx.HTTPError as exc:
            raise UpstreamUnavailable(
                say(
                    "statcan_surveys:search_surveys: StatCan's survey directory is down and "
                    "IMDB's alphabetical index did not answer either. Try again later.",
                    "statcan_surveys:search_surveys : le répertoire des enquêtes de Statistique "
                    "Canada est indisponible et l'index alphabétique de la BMDI n'a pas répondu "
                    "non plus. Réessayez plus tard.",
                )
            ) from exc
        unique = {s.survey_id: s for listing in pages for s in listing}
        if not unique:
            # Raised inside fetch, so an empty index is never cached for a day.
            raise UpstreamError(
                say(
                    "statcan_surveys:search_surveys: IMDB's alphabetical index listed no "
                    "surveys; its layout may have changed.",
                    "statcan_surveys:search_surveys : l'index alphabétique de la BMDI "
                    "n'a énuméré aucune enquête ; sa mise en page a peut-être changé.",
                )
            )
        return sorted(unique.values(), key=lambda s: s.name.casefold())

    return await cached_fetch(
        f"statcan-surveys:imdb-index:{lang}", constants.CACHE_TTL_LIST_SECONDS, fetch
    )


async def search_surveys(
    query: str = "", *, lang: str = "en", limit: int = constants.SEARCH_LIMIT_DEFAULT
) -> SurveyListResult:
    """Search StatCan's A-Z survey and statistical program directory."""
    use_lang(lang)
    if lang not in ("en", "fr"):
        raise InvalidInput(
            f"statcan_surveys:search_surveys: lang must be one of ('en', 'fr'), got {lang!r}."
        )
    if limit < 1 or limit > constants.SEARCH_LIMIT_MAX:
        raise InvalidInput(
            say(
                f"statcan_surveys:search_surveys: limit must be between 1 and "
                f"{constants.SEARCH_LIMIT_MAX}, got {limit}.",
                f"statcan_surveys:search_surveys : limit doit être entre 1 et {constants.SEARCH_LIMIT_MAX}, reçu {limit}.",
            )
        )
    url = _list_url(lang)

    async def fetch() -> list[SurveyListing]:
        await _LIMITER.acquire()
        try:
            await _warm_up_list(lang)
            response = await _get(url)
            response.raise_for_status()
            if surveys := await run_parse(_directory_listings, response.text):
                return surveys

            # An empty directory means the session cookie expired (the page
            # renders no links without one): re-warm once rather than cache
            # "no surveys" for the whole TTL.
            await _warm_up_list(lang, force=True)
            response = await _get(url)
            response.raise_for_status()
            surveys = await run_parse(_directory_listings, response.text)
            if not surveys:
                _warmed_list_langs.discard(lang)
                raise UpstreamError(
                    say(
                        "statcan_surveys:search_surveys: the directory rendered no surveys even "
                        "after refreshing its session. Try again shortly.",
                        "statcan_surveys:search_surveys : le répertoire n'a affiché aucune enquête, même après le renouvellement de sa session. Réessayez sous peu.",
                    )
                )
            return surveys
        except (httpx.HTTPStatusError, httpx.TooManyRedirects) as exc:
            # Since 2026-10-29 the directory answers 404 (a browser loops on
            # redirects instead) while StatCan's own pages still link it: an
            # outage on their side, not a moved page (see reference/client.py).
            if isinstance(exc, httpx.TooManyRedirects) or exc.response.status_code == 404:
                raise UpstreamUnavailable(
                    say(
                        f"statcan_surveys:search_surveys: StatCan's survey directory {url} is "
                        "unavailable (HTTP 404 or a redirect loop on StatCan's side). Try "
                        "again later; statcan_surveys_get_survey_metadata still reads a "
                        "survey whose id you know.",
                        f"statcan_surveys:search_surveys : le répertoire des enquêtes de "
                        f"Statistique Canada {url} est indisponible (HTTP 404 ou boucle de "
                        "redirection du côté de Statistique Canada). Réessayez plus tard ; "
                        "statcan_surveys_get_survey_metadata lit toujours une enquête dont "
                        "vous connaissez l'identifiant.",
                    )
                ) from exc
            status = exc.response.status_code
            raise UpstreamError(
                say(
                    f"statcan_surveys:search_surveys returned HTTP {status}.",
                    f"statcan_surveys:search_surveys a renvoyé HTTP {status}.",
                )
            ) from exc
        except httpx.HTTPError as exc:
            raise UpstreamUnavailable(
                say(
                    "statcan_surveys:search_surveys did not respond in time. Try again shortly.",
                    "statcan_surveys:search_surveys n'a pas répondu à temps. Réessayez sous peu.",
                )
            ) from exc

    cache_key = f"statcan-surveys:list:{lang}"
    source_url, limits = url, None
    try:
        all_surveys, was_cached = await cached_fetch(
            cache_key, constants.CACHE_TTL_LIST_SECONDS, fetch
        )
    except UpstreamUnavailable:
        # The directory is down (HTTP 404 since 2026-10-29): list from IMDB's alphabetical
        # index instead, which links the same survey ids.
        all_surveys, was_cached = await _imdb_index(lang)
        source_url = (
            constants.IMDB_INDEX_URL_FR if lang == "fr" else constants.IMDB_INDEX_URL_EN
        ).format(letter="a")
        limits = say(
            "StatCan's survey directory is down; these surveys come from IMDB's alphabetical "
            "index (one page per letter), which lists the same ids. Names are in IMDB's "
            "order, for example 'Accessible Print Materials, Survey on'.",
            "Le répertoire des enquêtes de Statistique Canada est indisponible ; ces enquêtes "
            "viennent de l'index alphabétique de la BMDI (une page par lettre), qui donne les "
            "mêmes identifiants. Les noms suivent l'ordre de la BMDI, par exemple "
            "« Accessibilité dans les organisations du secteur public, Enquête sur l' ».",
        )

    matched = _match_surveys(all_surveys, query) if query.strip() else all_surveys

    page = matched[:limit]
    return SurveyListResult(
        query=query,
        surveys=page,
        returned_count=len(page),
        total_matched=len(matched),
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=source_url,
            cached=was_cached,
            schema_name="statcan_surveys.SurveyListResult",
            coverage=say(
                "query matches the survey's name (whole words, accents ignored) or its "
                "acronym, e.g. IPPI, LFS, EICS",
                "query cherche le nom de l'enquête (mots entiers, sans tenir compte des "
                "accents) ou son acronyme, p. ex. IPPI, EPA, ECAE",
                lang,
            )
            if query.strip()
            else None,
            limits=limits,
            lang=lang,
        ),
    )


# Exam agents had to guess survey ids on 2026-11-09: the directory names a survey
# in full ("Industrial Product Price Index"), so "IPPI" found only "Coastwise
# Shipping Survey" (a substring of "shipping") and "EICS" or "LFS" found nothing.
# Names are now matched by whole words and by the acronym built from their
# initials, which gives StatCan's own acronyms (IPPI, RMPI, LFS, SEPH, EICS; in
# French IPPI, IPMB, EPA, ECAE), checked against the live directory that day.
_NAME_STOPWORDS = frozenset(
    [
        "of",
        "and",
        "the",
        "on",
        "for",
        "in",
        "to",
        "a",
        "an",
        "at",
        "by",
        "de",
        "des",
        "du",
        "la",
        "le",
        "les",
        "sur",
        "et",
        "au",
        "aux",
        "en",
        "pour",
        "d",
        "l",
    ]
)
# Words that name the kind of thing, not which survey: dropped when nothing
# holds every word, so "IPPI survey" still finds the Industrial Product Price Index.
_GENERIC_WORDS = frozenset(
    [
        "survey",
        "surveys",
        "enquete",
        "enquetes",
        "program",
        "programme",
        "statistics",
        "statistique",
        "statistiques",
        "statcan",
        "canada",
        "id",
        "number",
        "numero",
        "imdb",
        "bmdi",
        "sdds",
    ]
)
_PARENTHESES = re.compile(r"\([^)]*\)")
_INVERTED_TAIL = re.compile(r"\b(survey|enquete|census|recensement|program|programme)\b")


def _name_words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", _fold(text))


def _acronyms(name: str) -> set[str]:
    """The initials of a survey name's words, without "of", "and", "sur"...;
    also of the name turned the right way round when IMDB's index lists it as
    "Accessible Print Materials, Survey on"."""
    plain = _PARENTHESES.sub(" ", name)
    forms = [plain]
    head, _, tail = plain.rpartition(",")
    if head and _INVERTED_TAIL.search(_fold(tail)) and len(tail.split()) <= 4:
        forms.append(f"{tail} {head}")
    found = set()
    for form in forms:
        initials = "".join(w[0] for w in _name_words(form) if w not in _NAME_STOPWORDS)
        if len(initials) >= 2:
            found.add(initials)
    return found


def _has_words(words: list[str], name_words: list[str]) -> bool:
    # Each query word starts a word of the name: "payroll" finds "Payrolls".
    return all(any(n.startswith(w) for n in name_words) for w in words)


def _match_surveys(surveys: list[SurveyListing], query: str) -> list[SurveyListing]:
    """Acronym matches first, then the query as a phrase, then every word of it."""
    words = _name_words(query)
    if not words:
        return []
    joined = "".join(words)
    phrase = re.compile(rf"(?<![a-z0-9]){re.escape(' '.join(words))}")
    indexed = [(s, _name_words(s.name), _acronyms(s.name)) for s in surveys]
    by_acronym = [s for s, _, acronyms in indexed if joined in acronyms]
    by_phrase = [s for s, names, _ in indexed if phrase.search(" ".join(names))]
    by_words = [s for s, names, acronyms in indexed if _has_words(words, [*names, *acronyms])]
    if not (by_acronym or by_phrase or by_words):
        specific = [w for w in words if w not in _GENERIC_WORDS]
        if specific and specific != words:
            return _match_surveys(surveys, " ".join(specific))
    return list({id(s): s for s in [*by_acronym, *by_phrase, *by_words]}.values())


def _section_text(soup: BeautifulSoup, heading_id: str) -> str | None:
    heading = soup.find(id=heading_id)
    if heading is None:
        return None
    sibling = heading.find_next_sibling("p")
    return sibling.get_text(strip=True) if sibling is not None else None


def _row_value(soup: BeautifulSoup, *labels: str) -> str | None:
    # The French record says "Statut :" and "Fréquence :", so each field has two labels.
    wanted = [_fold(label) for label in labels]
    for row in soup.select("div.row"):
        cols = row.find_all("div", recursive=False)
        if len(cols) < 2:
            continue
        if any(label in _fold(cols[0].get_text(strip=True)) for label in wanted):
            return cols[1].get_text(strip=True) or None
    return None


# --- Methodology sections of an IMDB record ----------------------------------
#
# Checked live 2026-11-09 (LFS 3701 in English and French, CPI 2301, Census 3901,
# Death database 3233): under <h3 id="a2"> "Data sources and methodology" each
# section is an <h4> followed by sibling <p> blocks (paragraphs inside one <p> are
# separated by <br><br>), and "Data accuracy" is <h3 id="a3"> with the same shape.
# The text is HTML-escaped character by character (&#44; for a comma).

_BREAK = "\x00"
_HEADING_KEYS = {
    heading: key
    for key, headings in constants.IMDB_SECTION_HEADINGS.items()
    for heading in headings
}
_SENTENCE_END = re.compile(r"(?<=[.!?;:])\s+")
# A number that is not a year: "65,000", "1 in 4", "100 000".
_COUNT = re.compile(r"\b(?!(?:19|20)\d\d\b)\d[\d,   ]*\b")
_SAMPLE_WORD = re.compile(r"\bsample|[ée]chantillon", re.IGNORECASE)
_DESIGN_LINE = re.compile(r"^(This is a |This survey is a |Il s'agit d'|Cette enqu[êe]te est )")
_METHODS_LINE = re.compile(r"^(Data are |Les donn[ée]es sont )")
_RESPONSE_WORDS = (("mandatory", "voluntary"), ("obligatoire", "volontaire"))


def _heading_key(tag: Tag) -> str | None:
    text = _fold(tag.get_text(" ", strip=True)).replace("’", "'").rstrip(" :")
    return _HEADING_KEYS.get(" ".join(text.split()))


def _block_text(tag: Tag) -> str:
    """One block's text, its <br> line breaks kept and other whitespace collapsed."""
    if tag.name in ("ul", "ol"):
        items = [_clean(li.get_text(" ", strip=True)) for li in tag.find_all("li")]
        return "\n".join(f"- {item}" for item in items if item)
    for br in tag.find_all("br"):
        br.replace_with(_BREAK)
    lines = [" ".join(line.split()) for line in tag.get_text().split(_BREAK)]
    # Two <br> in a row mark a paragraph: keep one blank line between paragraphs.
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _methodology_sections(soup: BeautifulSoup) -> dict[str, str]:
    """Every methodology section's full text, by section name (first heading wins)."""
    sections: dict[str, str] = {}
    for heading in soup.find_all(["h3", "h4"]):
        if not isinstance(heading, Tag):
            continue
        key = _heading_key(heading)
        if key is None or key in sections:
            continue
        blocks: list[str] = []
        for sibling in heading.find_next_siblings():
            if not isinstance(sibling, Tag) or sibling.name in ("h1", "h2", "h3", "h4"):
                break
            if sibling.name in ("p", "ul", "ol", "div", "table"):
                text = _block_text(sibling)
                if text:
                    blocks.append(text)
        if blocks:
            sections[key] = "\n\n".join(blocks)
    return sections


def _labelled_value(soup: BeautifulSoup, *labels: str) -> str | None:
    """The text after a <strong> label such as "Reference period:"."""
    for strong in soup.find_all("strong"):
        label = _fold(strong.get_text(" ", strip=True)).rstrip(" :")
        parent = strong.parent
        if label in labels and isinstance(parent, Tag):
            value = _clean(parent.get_text(" ", strip=True))[len(_clean(strong.get_text())) :]
            return value.lstrip(" :") or None
    return None


def _response(data_sources: str | None) -> str | None:
    if not data_sources:
        return None
    text = data_sources.casefold()
    for words in _RESPONSE_WORDS:
        found = [word for word in words if re.search(rf"\b{word}\b", text)]
        if len(found) == 1:
            return found[0]
    return None


def _matching_lines(text: str | None, pattern: re.Pattern[str]) -> list[str]:
    return [line for line in (text or "").splitlines() if pattern.match(line.strip())]


def _sample_size(sampling: str | None) -> list[str]:
    sentences = _SENTENCE_END.split(sampling or "")
    return [
        s.strip()
        for s in sentences
        if _SAMPLE_WORD.search(s) and _COUNT.search(s) and not _DESIGN_LINE.match(s.strip())
    ][:3]


def _shorten(text: str, limit: int) -> tuple[str, bool]:
    """`text` cut to about `limit` characters at a sentence end, and whether it was cut."""
    if len(text) <= limit:
        return text, False
    head = text[:limit]
    ends = [m.end() for m in re.finditer(r"[.!?;:](?=\s)", head)]
    cut = ends[-1] if ends and ends[-1] >= limit // 2 else head.rfind(" ")
    return head[: cut if cut > 0 else limit].rstrip() + " [...]", True


def _parse_survey_metadata(
    html: str,
    survey_id: int,
    url: str,
    was_cached: bool,
    sections: list[str] | None = None,
) -> SurveyMetadata:
    soup = BeautifulSoup(html, "html.parser")
    heading = soup.find("h1") or soup.find(id="wb-cont")
    name = heading.get_text(strip=True) if heading is not None else ""

    status = _row_value(soup, "Status", "Statut")
    frequency = _row_value(soup, "Frequency", "Fréquence")
    description = _section_text(soup, "a1")

    # Parsed before the block texts below rewrite <br> tags in the tree.
    reference_period = _labelled_value(soup, "reference period", "periode de reference")
    collection_period = _labelled_value(soup, "collection period", "periode de collecte")
    found = _methodology_sections(soup)
    design = _matching_lines(found.get("sampling"), _DESIGN_LINE)
    methods = _matching_lines(found.get("data_sources"), _METHODS_LINE)

    # A `section` argument returns those sections whole; without it, every section
    # is shortened so that one call stays a few thousand tokens.
    trimmed: list[str] = []
    kept: dict[str, str] = {}
    for key, text in found.items():
        if sections is not None:
            if key in sections:
                kept[key] = text
            continue
        kept[key], was_cut = _shorten(text, constants.IMDB_SECTION_CHARS)
        if was_cut:
            trimmed.append(key)
    limits = None
    if trimmed:
        limits = say(
            f"Sections shortened to about {constants.IMDB_SECTION_CHARS} characters: "
            f"{', '.join(trimmed)}. Pass section=[...] with their names for the full text.",
            f"Sections raccourcies à environ {constants.IMDB_SECTION_CHARS} caractères : "
            f"{', '.join(trimmed)}. Passez section=[...] avec leurs noms pour le texte complet.",
        )

    subjects: list[str] = []
    subjects_heading = None
    for h4 in soup.find_all("h4"):
        if h4.get_text(strip=True).lower() in ("subjects", "sujets"):
            subjects_heading = h4
            break
    if subjects_heading is not None:
        subjects_list = subjects_heading.find_next_sibling("ul")
        if isinstance(subjects_list, Tag):
            subjects = [li.get_text(strip=True) for li in subjects_list.find_all("li")]

    return SurveyMetadata(
        survey_id=survey_id,
        name=name,
        status=status,
        frequency=frequency,
        description=description,
        subjects=subjects,
        reference_period=reference_period,
        collection_period=collection_period,
        response=_response(found.get("data_sources")),
        collection_methods=methods[0] if methods else None,
        survey_design=" ".join(design) or None,
        sample_size=_sample_size(found.get("sampling")),
        methodology=SurveyMethodology(**kept),
        trimmed_sections=trimmed,
        detail_url=url,
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=url,
            cached=was_cached,
            schema_name="statcan_surveys.SurveyMetadata",
            limits=limits,
            lang=current_lang(),
        ),
    )


def _sections_argument(section: str | Sequence[str] | None) -> list[str] | None:
    if section is None:
        return None
    names = [section] if isinstance(section, str) else list(section)
    names = [name.strip().lower() for name in names if name.strip()]
    unknown = [name for name in names if name not in constants.IMDB_SECTION_HEADINGS]
    if unknown:
        valid = ", ".join(constants.IMDB_SECTION_HEADINGS)
        raise InvalidInput(
            say(
                f"statcan_surveys:get_survey_metadata: unknown section {unknown[0]!r}; "
                f"use one or more of: {valid}.",
                f"statcan_surveys:get_survey_metadata : section inconnue {unknown[0]!r} ; "
                f"utilisez une ou plusieurs de : {valid}.",
            )
        )
    return names or None


async def get_survey_metadata(
    survey_id: int, *, lang: str = "en", section: str | Sequence[str] | None = None
) -> SurveyMetadata:
    """Fetch a survey's IMDB record: status, frequency, description, subjects, and its
    methodology sections (all of them shortened, or the named ones in full)."""
    use_lang(lang)
    if lang not in ("en", "fr"):
        raise InvalidInput(
            f"statcan_surveys:get_survey_metadata: lang must be one of ('en', 'fr'), got {lang!r}."
        )
    sections = _sections_argument(section)
    url = f"{_imdb_url(lang)}?Function=getSurvey&SDDS={survey_id}"

    async def fetch() -> httpx.Response:
        await _LIMITER.acquire()
        try:
            # The unknown-survey page answers 500 or 503 (see below): no retry
            # until we know the redirect did not end there.
            response = await _get(url, retry_statuses=RETRY_STATUSES - {500, 503})
            if response.status_code == 503 and _NOT_FOUND_PAGE not in str(response.url):
                response = await _get(url, retry_statuses=RETRY_STATUSES - {500})
        except httpx.HTTPError as exc:
            raise UpstreamUnavailable(
                say(
                    "statcan_surveys:get_survey_metadata did not respond in time. Try again shortly.",
                    "statcan_surveys:get_survey_metadata n'a pas répondu à temps. Réessayez sous peu.",
                )
            ) from exc
        # Judge the status here, not after cached_fetch: get_with_retry hands
        # back the last response even when it is still a 5xx, and cached_fetch
        # stores whatever fetch() returns, so a single 503 blip would otherwise
        # make every call for this survey fail for the whole 24 h TTL.
        #
        # An unknown SDDS number redirects through
        # .../error-erreur/stc_srvmsg404.html -- StatCan's own dedicated
        # 404 page -- which itself answers HTTP 500 due to a broken
        # redirect chain on their end (confirmed live: 302 -> 301 -> 500,
        # reproduced identically with a raw curl). Since 2026-10-29 that page
        # answers 503 instead, while StatCan's other pages answer 200. Either
        # way this is IMDB's deterministic "no such survey" signal, not a
        # generic upstream failure, so it is treated as NotFound rather than
        # UpstreamError.
        if response.status_code != 200 and _NOT_FOUND_PAGE in str(response.url):
            raise NotFound(
                say(
                    f"statcan_surveys:get_survey_metadata: no survey found for id {survey_id}.",
                    f"statcan_surveys:get_survey_metadata : aucune enquête trouvée pour l'identifiant {survey_id}.",
                )
            )
        if response.status_code != 200:
            raise UpstreamError(
                say(
                    f"statcan_surveys:get_survey_metadata returned HTTP {response.status_code}.",
                    f"statcan_surveys:get_survey_metadata a renvoyé HTTP {response.status_code}.",
                )
            )
        return response

    cache_key = f"statcan-surveys:metadata:{lang}:{survey_id}"
    response, was_cached = await cached_fetch(
        cache_key, constants.CACHE_TTL_METADATA_SECONDS, fetch
    )
    return _parse_survey_metadata(response.text, survey_id, url, was_cached, sections)


# --- Microdata holdings: Research Data Centres (RDC) and RTRA ---------------
#
# Checked live 2026-10-02. Both pages are server-rendered tables:
# - RDC: one table, 352 rows (record number | survey, with its cycles as a
#   list | acronym). 194 distinct record numbers: 8006 is a generic bucket
#   shared by about a hundred holdings, a cell can hold several numbers
#   separated by <br> and some hold "N/A"; the acronym cell is a <p> in some
#   rows and a <ul> in others; 84 rows have no link at all; the link case
#   varies (p2SV.pl and p2sv.pl).
# - RTRA: 70 <details> blocks (one per survey, under h2 sections such as
#   "Social data"), each with a "Survey details" link list and one table per
#   dataset, captioned with the cycle. 332 tables, 357 dataset rows. Links
#   use either SDDS= (a survey record) or Id= (one cycle's instance id).


def _clean(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold().replace("œ", "oe"))
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _matches(words: list[str], haystack: str) -> bool:
    folded = _fold(haystack)
    return all(word in folded for word in words)


def _check_lang_and_limit(tool: str, lang: str, limit: int) -> None:
    if lang not in ("en", "fr"):
        raise InvalidInput(
            f"statcan_surveys:{tool}: lang must be one of ('en', 'fr'), got {lang!r}."
        )
    if limit < 1 or limit > constants.SEARCH_LIMIT_MAX:
        raise InvalidInput(
            say(
                f"statcan_surveys:{tool}: limit must be between 1 and "
                f"{constants.SEARCH_LIMIT_MAX}, got {limit}.",
                f"statcan_surveys:{tool} : limit doit être entre 1 et {constants.SEARCH_LIMIT_MAX}, reçu {limit}.",
            )
        )


async def _fetch_listing[T](
    url: str, tool: str, cache_key: str, parse: Callable[[str], list[T]], empty: tuple[str, str]
) -> tuple[list[T], bool]:
    """The rows `parse` reads in the page. The rows are cached, not the page: parsing the
    RDC page on each search held the server for about 2 s. A page with no row (a maintenance
    notice) raises `empty` inside the fetch, so it is never cached."""

    async def fetch() -> list[T]:
        await _LIMITER.acquire()
        try:
            response = await get_raw(url, timeout=60.0)
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            raise UpstreamError(
                say(
                    f"statcan_surveys:{tool} returned HTTP {status}.",
                    f"statcan_surveys:{tool} a renvoyé HTTP {status}.",
                )
            ) from exc
        except httpx.HTTPError as exc:
            raise UpstreamUnavailable(
                say(
                    f"statcan_surveys:{tool} did not respond in time. Try again shortly.",
                    f"statcan_surveys:{tool} n'a pas répondu à temps. Réessayez sous peu.",
                )
            ) from exc
        rows = await run_parse(parse, response.content.decode("utf-8", errors="replace"))
        if not rows:
            raise UpstreamError(say(*empty))
        return rows

    return await cached_fetch(cache_key, constants.CACHE_TTL_HOLDINGS_SECONDS, fetch)


def _record_numbers(cell: Tag) -> list[int]:
    # <br>-separated numbers in one <p>; "N/A" entries are skipped.
    tokens = cell.get_text("|", strip=True).split("|")
    return [int(token) for token in tokens if token.isdecimal()]


def _parse_rdc(html: str) -> list[RdcHolding]:
    soup = BeautifulSoup(html, "html.parser")
    holdings: list[RdcHolding] = []
    for row in soup.find_all("tr"):
        record_cell = row.find("th", attrs={"scope": "row"})
        cells = row.find_all("td", recursive=False)
        if not isinstance(record_cell, Tag) or len(cells) < 2:
            continue
        name_paragraph = cells[0].find("p")
        if not isinstance(name_paragraph, Tag):
            continue
        link = name_paragraph.find("a")
        href = link.get("href") if isinstance(link, Tag) else None
        acronym = _clean(cells[1].get_text(" ", strip=True))
        holdings.append(
            RdcHolding(
                record_numbers=_record_numbers(record_cell),
                name=_clean(name_paragraph.get_text(" ", strip=True)),
                acronym=acronym or None,
                cycles=[_clean(li.get_text(" ", strip=True)) for li in cells[0].find_all("li")],
                detail_url=href if isinstance(href, str) else None,
            )
        )
    return holdings


async def search_rdc_holdings(
    query: str = "", *, lang: str = "en", limit: int = constants.SEARCH_LIMIT_DEFAULT
) -> RdcSearchResult:
    """Search the datasets available at StatCan's Research Data Centres."""
    use_lang(lang)
    _check_lang_and_limit("search_rdc_holdings", lang, limit)
    url = constants.RDC_URL_FR if lang == "fr" else constants.RDC_URL_EN
    holdings, was_cached = await _fetch_listing(
        url,
        "search_rdc_holdings",
        f"statcan-surveys:rdc:{lang}",
        _parse_rdc,
        (
            (
                "statcan_surveys:search_rdc_holdings: the page rendered no table rows. "
                "Try again shortly."
            ),
            "statcan_surveys:search_rdc_holdings : la page n'a affiché aucune ligne de tableau. Réessayez sous peu.",
        ),
    )
    words = re.findall(r"\w+", _fold(query))
    matched = [
        h
        for h in holdings
        if _matches(
            words,
            f"{h.name} {h.acronym or ''} {' '.join(h.cycles)} "
            f"{' '.join(str(n) for n in h.record_numbers)}",
        )
    ]
    page = matched[:limit]
    return RdcSearchResult(
        query=query,
        holdings=page,
        returned_count=len(page),
        total_matched=len(matched),
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=url,
            cached=was_cached,
            schema_name="statcan_surveys.RdcSearchResult",
            limits=say(
                "A holdings list, not data: RDC access needs an approved project and security "
                "clearance. Record number 8006 is a generic bucket, not one survey.",
                "Une liste des fonds, pas des données : l'accès aux CDR exige un projet approuvé "
                "et une habilitation de sécurité. Le numéro d'enregistrement 8006 est une "
                "catégorie générale, pas une enquête.",
                lang,
            ),
            lang=lang,
        ),
    )


def _survey_link(anchor: Tag) -> SurveyLink | None:
    href = anchor.get("href")
    if not isinstance(href, str):
        return None
    sdds = re.search(r"SDDS=(\d+)", href)
    instance = re.search(r"[?&]Id=(\d+)", href)
    return SurveyLink(
        name=_clean(anchor.get_text(" ", strip=True)),
        url=href,
        sdds_id=int(sdds.group(1)) if sdds else None,
        instance_id=int(instance.group(1)) if instance else None,
    )


def _parse_rtra(html: str) -> list[RtraDataset]:
    soup = BeautifulSoup(html, "html.parser")
    datasets: list[RtraDataset] = []
    for details in soup.find_all("details"):
        summary = details.find("summary")
        if not isinstance(summary, Tag):
            continue
        heading = details.find_previous("h2")
        category = _clean(heading.get_text(" ", strip=True)) if isinstance(heading, Tag) else None
        links: list[SurveyLink] = []
        link_list = details.find("ul")
        if isinstance(link_list, Tag):
            for anchor in link_list.find_all("a"):
                link = _survey_link(anchor)
                if link is not None:
                    links.append(link)
        for table in details.find_all("table"):
            caption = table.find("caption")
            label = _clean(caption.get_text(" ", strip=True)) if isinstance(caption, Tag) else None
            for row in table.find_all("tr"):
                cells = row.find_all(["th", "td"], recursive=False)
                # The header row has only <th> cells; data rows have <td>.
                if len(cells) < 5 or not row.find("td"):
                    continue
                texts = [_clean(cell.get_text(" ", strip=True)) for cell in cells]
                datasets.append(
                    RtraDataset(
                        category=category,
                        survey=_clean(summary.get_text(" ", strip=True)),
                        table_label=label,
                        tag_name=texts[0],
                        dataset_name=texts[1] or None,
                        rounding_base=int(texts[2]) if texts[2].isdecimal() else None,
                        weight_name=texts[3] or None,
                        deleted_variables=texts[4].split(),
                        survey_links=links,
                    )
                )
    return datasets


async def search_rtra_datasets(
    query: str = "",
    *,
    lang: str = "en",
    deleted_variable: str | None = None,
    limit: int = constants.SEARCH_LIMIT_DEFAULT,
) -> RtraSearchResult:
    """Search the datasets StatCan offers through Real Time Remote Access (RTRA)."""
    use_lang(lang)
    _check_lang_and_limit("search_rtra_datasets", lang, limit)
    url = constants.RTRA_URL_FR if lang == "fr" else constants.RTRA_URL_EN
    datasets, was_cached = await _fetch_listing(
        url,
        "search_rtra_datasets",
        f"statcan-surveys:rtra:{lang}",
        _parse_rtra,
        (
            (
                "statcan_surveys:search_rtra_datasets: the page rendered no dataset tables. "
                "Try again shortly."
            ),
            "statcan_surveys:search_rtra_datasets : la page n'a affiché aucun tableau d'ensembles de données. Réessayez sous peu.",
        ),
    )
    words = re.findall(r"\w+", _fold(query))
    wanted = deleted_variable.strip().upper() if deleted_variable else None
    matched = [
        d
        for d in datasets
        if _matches(
            words,
            f"{d.category or ''} {d.survey} {d.table_label or ''} {d.tag_name} "
            f"{d.dataset_name or ''} {d.weight_name or ''}",
        )
        and (wanted is None or wanted in (v.upper() for v in d.deleted_variables))
    ]
    page = matched[:limit]
    return RtraSearchResult(
        query=query,
        datasets=page,
        returned_count=len(page),
        total_matched=len(matched),
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=url,
            cached=was_cached,
            schema_name="statcan_surveys.RtraSearchResult",
            limits=say(
                "A list of RTRA datasets and their disclosure settings, not the data: RTRA "
                "runs on StatCan's server for registered users and returns rounded counts.",
                "Une liste des ensembles de données de l'ADTR et de leurs paramètres de contrôle "
                "de la divulgation, pas les données : le Système d'accès à distance en temps réel "
                "s'exécute sur le serveur de Statistique Canada pour les abonnés et renvoie des "
                "comptes arrondis.",
                lang,
            ),
            lang=lang,
        ),
    )
