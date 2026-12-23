"""Client for the US Federal Register's public API (federalregister.gov/api/v1).

Checked live on 2026-12-23, no key:

- Search: /documents.json with conditions[term], conditions[type][],
  conditions[agencies][] (slugs), conditions[publication_date][gte|lte], order,
  per_page, page and fields[]. `conditions[term]` searches the full text and stems
  words; a phrase in double quotes must appear as written: `"products of Canada" duties`
  matched 23 presidential documents, the same words unquoted 92.
- `count` stops at 10000. A search with no match has `count: 0` and no `results`
  key; a page past the last has `results: []`.
- An unknown type is ignored by name and matches nothing (so it is a fixed choice
  here); an unknown agency answers 400 {"errors": {"agencies": "invalid value"}}.
- One document: /documents/{number}.json; an unknown number answers 404 with an HTML
  page. Several numbers joined by commas answer a list, so a comma is refused here.
- `correction_of` and `corrections` are API links ending in a document number.
- `disposition_notes` ("Amended by: EO 14226, March 2, 2025") lags: Proclamation 11065
  (2026-18839) had none although Proclamation 11076 had modified the same scope.
- robots.txt disallows /documents/search, not /api/. The site's web pages answered this
  client with a redirect to unblock.federalregister.gov; the API never did. If it starts
  to, that is a refusal: it is reported and not worked around.

Terms: 1 CFR 2.6 ("Any person may reproduce or republish, without restriction, any
material appearing in any regular or special edition of the Federal Register") and the
National Archives' page about the Federal Register, which also calls the website "our
unofficial version" and the GPO's PDF files the edition it distributes.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

import httpx

from maplestats_mcp.modules.us_register import constants
from maplestats_mcp.modules.us_register.schemas import (
    RegisterDocument,
    RegisterDocumentResult,
    RegisterSearch,
)
from maplestats_mcp.shared.arg_checks import check_range
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.fr_typography import fr_or_en, lang_error, truncation_note_lang
from maplestats_mcp.shared.http import api_get
from maplestats_mcp.shared.i18n import fr_number
from maplestats_mcp.shared.json_utils import list_or_empty
from maplestats_mcp.shared.rate_limiter import get_limiter
from maplestats_mcp.shared.upstream_text import (
    clean_detail,
    is_unavailable_status,
    network_error,
    unavailable_status_error,
)

_LIMITER = get_limiter(
    constants.SOURCE,
    rate=constants.RATE_LIMIT_PER_SECOND,
    capacity=constants.RATE_LIMIT_CAPACITY,
)
_CONTEXT = "US Federal Register"
# 2026-22292, C1-2026-04516 (a correction), E8-1234 and 00-111 (older numbering).
_DOCUMENT_NUMBER = re.compile(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+")

_TYPE_LABELS = {
    "Rule": ("Rule", "Règlement (Rule)"),
    "Proposed Rule": ("Proposed rule", "Projet de règlement (Proposed Rule)"),
    "Notice": ("Notice", "Avis (Notice)"),
    "Presidential Document": (
        "Presidential document",
        "Document présidentiel (Presidential Document)",
    ),
    "Proclamation": ("Presidential proclamation", "Proclamation présidentielle (Proclamation)"),
    "Executive Order": ("Executive order", "Décret présidentiel (Executive Order)"),
}


def _notes(lang: str) -> list[str]:
    return [
        fr_or_en(
            lang,
            "These are documents, not tariff rates. A later document may amend, suspend or revoke "
            "an earlier one, so none of them proves what duty applies today.",
            "Il s'agit de documents, et non de taux de droits de douane. Un document ultérieur "
            "peut en modifier, en suspendre ou en révoquer un autre : aucun ne prouve quel droit "
            "s'applique aujourd'hui.",
        ),
        fr_or_en(
            lang,
            "This text is not the official edition of the Federal Register; the PDF linked in "
            "pdf_url is. The legal text is not included here: read it in the PDF.",
            "Ce texte n'est pas l'édition officielle du Federal Register ; le PDF lié dans "
            "pdf_url l'est. Le texte juridique n'est pas repris ici : lisez-le dans le PDF.",
        ),
        fr_or_en(
            lang,
            "Titles and abstracts are published in English only.",
            "Les titres et les résumés sont publiés en anglais seulement.",
        ),
    ]


def _refused(lang: str) -> UpstreamUnavailable:
    return lang_error(
        UpstreamUnavailable,
        lang,
        f"{_CONTEXT}: the site sent this request to its page for blocked automated visits "
        f"({constants.UNBLOCK_HOST}). MapleStats does not try to get past it; a person can "
        "search at https://www.federalregister.gov in a web browser.",
        f"{_CONTEXT} : le site a renvoyé cette requête vers sa page destinée aux visites "
        f"automatisées bloquées ({constants.UNBLOCK_HOST}). MapleStats n'essaie pas de la "
        "contourner ; une personne peut chercher sur https://www.federalregister.gov dans un "
        "navigateur.",
    )


async def _get(url: str, params: dict[str, Any], lang: str) -> tuple[dict[str, Any], bool]:
    """One API answer, cached. A 400 or 404 stays an HTTPStatusError for the caller to word."""

    async def fetch() -> dict[str, Any]:
        await _LIMITER.acquire()
        try:
            data = await api_get(url, params=params)
        except httpx.HTTPStatusError as exc:
            response = exc.response
            if constants.UNBLOCK_HOST in response.headers.get("location", ""):
                raise _refused(lang) from exc
            if response.status_code in (400, 404):
                raise
            detail = clean_detail(response.text)
            if response.status_code >= 500 or is_unavailable_status(response.status_code, detail):
                raise unavailable_status_error(
                    _CONTEXT, response.status_code, detail, lang
                ) from exc
            raise _status_error(response, lang) from exc
        except httpx.HTTPError as exc:
            raise network_error(_CONTEXT, exc, lang) from exc
        if not isinstance(data, dict):
            raise lang_error(
                UpstreamError,
                lang,
                f"{_CONTEXT}: the API's answer is not a JSON object.",
                f"{_CONTEXT} : la réponse de l'API n'est pas un objet JSON.",
            )
        return data

    # The language is not part of the key: the API answers in English only.
    return await cached_fetch(
        f"us_register:{httpx.URL(url, params=params)}", constants.CACHE_TTL_SECONDS, fetch
    )


def _status_error(response: httpx.Response, lang: str) -> UpstreamError:
    detail = clean_detail(response.text)
    return lang_error(
        UpstreamError,
        lang,
        f"{_CONTEXT}: HTTP {response.status_code}: {detail}",
        f"{_CONTEXT} : HTTP {response.status_code} : {detail}",
    )


def _agency_slug(agency: str) -> str:
    """The API's slug for an agency given as a slug, a name or a short name."""
    slug = re.sub(r"[^a-z0-9]+", "-", agency.lower()).strip("-")
    return constants.AGENCY_SHORT_NAMES.get(slug, slug)


def _number_of(link: str) -> str:
    return link.rstrip("/").rsplit("/", 1)[-1].partition("?")[0]


def _document(item: dict[str, Any], lang: str) -> RegisterDocument:
    kind = str(item["type"])
    # A subtype without its own label ("Memorandum", "Notice") keeps the general one.
    subtype = item.get("subtype")
    english, french = _TYPE_LABELS.get(subtype or kind) or _TYPE_LABELS.get(kind) or (kind, kind)
    notes = item.get("disposition_notes")
    correction_of = item.get("correction_of")
    return RegisterDocument(
        document_number=item["document_number"],
        title=item["title"],
        document_type=kind,
        type_label=fr_or_en(lang, english, french),
        presidential_number=item.get("presidential_document_number"),
        abstract=item.get("abstract"),
        action=item.get("action"),
        publication_date=item["publication_date"],
        effective_on=item.get("effective_on"),
        signing_date=item.get("signing_date"),
        agencies=[
            agency.get("name") or agency["raw_name"] for agency in list_or_empty(item, "agencies")
        ],
        citation=item.get("citation"),
        amendment_notes="\n".join(notes.splitlines()) if notes else None,
        correction_of=_number_of(correction_of) if correction_of else None,
        corrected_by=[_number_of(link) for link in list_or_empty(item, "corrections")],
        html_url=item["html_url"],
        pdf_url=item.get("pdf_url"),
    )


async def search(
    query: str | None = None,
    *,
    document_type: str | None = None,
    agency: str | None = None,
    published_from: date | None = None,
    published_to: date | None = None,
    limit: int = constants.LIMIT_DEFAULT,
    page: int = 1,
    lang: str = "en",
) -> RegisterSearch:
    check_range(published_from, published_to, "published_from", "published_to")
    if not 1 <= limit <= constants.LIMIT_MAX:
        raise lang_error(
            InvalidInput,
            lang,
            f"limit must be between 1 and {constants.LIMIT_MAX}, got {limit}.",
            f"limit doit être compris entre 1 et {constants.LIMIT_MAX} ; reçu {limit}.",
        )
    last_page = constants.API_MATCH_CAP // limit
    if not 1 <= page <= last_page:
        raise lang_error(
            InvalidInput,
            lang,
            f"page must be between 1 and {last_page} with limit={limit}: the source serves the "
            f"first {constants.API_MATCH_CAP:,} matches only. Narrow the search or the dates.",
            f"page doit être compris entre 1 et {last_page} avec limit={limit} : la source ne "
            f"donne que les {fr_number(constants.API_MATCH_CAP)} premiers résultats. Précisez la "
            "recherche ou les dates.",
        )
    params: dict[str, Any] = {
        "order": "newest",
        "per_page": limit,
        "page": page,
        "fields[]": list(constants.SUMMARY_FIELDS),
    }
    if query and query.strip():
        params["conditions[term]"] = query.strip()
    if document_type:
        if document_type not in constants.TYPE_CODES:
            choices = ", ".join(constants.TYPE_CODES)
            raise lang_error(
                InvalidInput,
                lang,
                f"document_type must be one of {choices}, got {document_type!r}.",
                f"document_type doit être l'une des valeurs {choices} ; reçu {document_type!r}.",
            )
        params["conditions[type][]"] = constants.TYPE_CODES[document_type]
    if agency and agency.strip():
        params["conditions[agencies][]"] = _agency_slug(agency)
    if published_from:
        params["conditions[publication_date][gte]"] = published_from.isoformat()
    if published_to:
        params["conditions[publication_date][lte]"] = published_to.isoformat()

    try:
        data, cached = await _get(constants.SEARCH_URL, params, lang)
    except httpx.HTTPStatusError as exc:
        if agency and "agencies" in exc.response.text:
            raise lang_error(
                InvalidInput,
                lang,
                f"agency {agency!r} is not a Federal Register agency. Use the full name as in a "
                "result's `agencies` (e.g. 'International Trade Administration'), its slug, or "
                "USTR, CBP, ITA, ITC, BIS, DHS, USDA.",
                f"agency {agency!r} n'est pas un organisme du Federal Register. Utilisez le nom "
                "complet en anglais, comme dans `agencies` d'un résultat (p. ex. "
                "« International Trade Administration »), son identifiant, ou USTR, CBP, ITA, "
                "ITC, BIS, DHS, USDA.",
            ) from exc
        raise _status_error(exc.response, lang) from exc

    total = data.get("count")
    if not isinstance(total, int):
        raise lang_error(
            UpstreamError,
            lang,
            f"{_CONTEXT}: the search answer has no count.",
            f"{_CONTEXT} : la réponse à la recherche n'a pas de total.",
        )
    documents = [_document(item, lang) for item in list_or_empty(data, "results")]
    if total and not documents:
        pages = -(-total // limit)
        raise lang_error(
            InvalidInput,
            lang,
            f"page {page} is past the last page: {total} matches are {pages} page(s) of {limit}.",
            f"page {page} dépasse la dernière page : {total} résultats font {pages} page(s) de "
            f"{limit}.",
        )
    capped = total >= constants.API_MATCH_CAP
    truncated = capped or len(documents) < total
    notes = _notes(lang)
    if not documents:
        notes.append(
            fr_or_en(
                lang,
                "No match: the search reads English text, and a phrase in double quotes must "
                "appear exactly. Try fewer words, no quotes or no filters before concluding that "
                "nothing was published.",
                "Aucun résultat : la recherche porte sur un texte en anglais, et une expression "
                "entre guillemets droits doit y figurer telle quelle. Essayez moins de mots, sans "
                "guillemets ou sans filtres avant de conclure que rien n'a été publié.",
            )
        )
    first = (page - 1) * limit + 1
    last = first + len(documents) - 1
    limits = None
    if truncated and page == 1:
        limits = truncation_note_lang(
            lang,
            returned=len(documents),
            total=None if capped else total,
            unit="matching documents",
            unit_fr="documents trouvés",
            order="latest",
            how_to_get_more="use page or raise limit for older ones",
            how_to_get_more_fr="utilisez page ou augmentez limit pour les plus anciens",
        )
    elif truncated:
        limits = fr_or_en(
            lang,
            f"Matches {first:,} to {last:,} of {total:,}, newest first.",
            f"Résultats {fr_number(first)} à {fr_number(last)} sur {fr_number(total)}, du plus "
            "récent au plus ancien.",
        )
    if capped:
        limits = f"{limits} " + fr_or_en(
            lang,
            f"The source stops counting at {constants.API_MATCH_CAP:,}, so the total is a minimum.",
            f"La source cesse de compter à {fr_number(constants.API_MATCH_CAP)} : le total est un "
            "minimum.",
        )
    return RegisterSearch(
        documents=documents,
        total_matches=total,
        total_is_minimum=capped,
        page=page,
        truncated=truncated,
        notes=notes,
        provenance=make_provenance(
            source=constants.SOURCE,
            url=str(httpx.URL(constants.SEARCH_URL, params=params)),
            cached=cached,
            schema_name="us_register.RegisterSearch",
            freshness=_freshness(lang),
            limits=limits,
            lang=lang,
        ),
    )


def _freshness(lang: str) -> str:
    return fr_or_en(
        lang,
        "a new issue each US federal business day",
        "un nouveau numéro chaque jour ouvrable de l'administration fédérale américaine",
    )


async def get_document(document_number: str, lang: str = "en") -> RegisterDocumentResult:
    number = document_number.strip()
    if not _DOCUMENT_NUMBER.fullmatch(number):
        raise lang_error(
            InvalidInput,
            lang,
            f"document_number must be one Federal Register number such as 2026-22292, got "
            f"{document_number!r}. A proclamation or executive order number is not one: search "
            "for it with us_register_search.",
            "document_number doit être un seul numéro du Federal Register, comme 2026-22292 ; "
            f"reçu {document_number!r}. Le numéro d'une proclamation ou d'un décret présidentiel "
            "n'en est pas un : cherchez-le avec us_register_search.",
        )
    url = constants.DOCUMENT_URL.format(number=number)
    params = {"fields[]": list(constants.DOCUMENT_FIELDS)}
    try:
        item, cached = await _get(url, params, lang)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise lang_error(
                NotFound,
                lang,
                f"{_CONTEXT}: no document {number}. Find its number with us_register_search.",
                f"{_CONTEXT} : aucun document {number}. Trouvez son numéro avec "
                "us_register_search.",
            ) from exc
        raise _status_error(exc.response, lang) from exc
    return RegisterDocumentResult(
        document=_document(item, lang),
        page_length=item.get("page_length"),
        docket_ids=list_or_empty(item, "docket_ids"),
        cfr_references=[
            f"{ref['title']} CFR {ref['part']}" if ref.get("part") else f"{ref['title']} CFR"
            for ref in list_or_empty(item, "cfr_references")
        ],
        comments_close_on=item.get("comments_close_on"),
        topics=list_or_empty(item, "topics"),
        notes=_notes(lang),
        provenance=make_provenance(
            source=constants.SOURCE,
            url=url,
            cached=cached,
            schema_name="us_register.RegisterDocumentResult",
            freshness=_freshness(lang),
            lang=lang,
        ),
    )
