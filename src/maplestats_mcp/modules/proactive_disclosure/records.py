"""Completed access to information requests, briefing note titles and Question Period notes.

Three more government-wide tables of open.canada.ca, read with client.py's
DataStore helpers. They hold documents, not amounts, so the portal does all the
filtering and there is no value range or summary. constants.py records what the
live checks of 2026-12-31 and 2027-01-01 found.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from maplestats_mcp.modules.proactive_disclosure import client, constants
from maplestats_mcp.modules.proactive_disclosure.constants import DatasetSpec
from maplestats_mcp.modules.proactive_disclosure.schemas import (
    AccessRequestRecord,
    AccessRequestSearchResult,
    BriefingNoteRecord,
    BriefingNoteSearchResult,
    QuestionPeriodNoteRecord,
    QuestionPeriodNoteSearchResult,
)
from maplestats_mcp.shared.ckan import excerpt
from maplestats_mcp.shared.errors import InvalidInput
from maplestats_mcp.shared.i18n import pick
from maplestats_mcp.shared.json_utils import list_or_empty
from maplestats_mcp.shared.models import Provenance

# Months are unpadded text: sorted as text, each of these two groups is in order,
# but the twelve together are not ("9" > "12").
_LATE_MONTHS = ["10", "11", "12"]
_EARLY_MONTHS = [str(n) for n in range(1, 10)]


def _today() -> str:
    return datetime.now(ZoneInfo("America/Toronto")).date().isoformat()


def _check_page(limit: int, offset: int, lang: str) -> None:
    if not 1 <= limit <= constants.SEARCH_LIMIT_MAX or offset < 0:
        client._fail(
            InvalidInput,
            f"limit must be between 1 and {constants.SEARCH_LIMIT_MAX} and offset 0 or more "
            f"(got limit={limit}, offset={offset}).",
            f"limit doit être entre 1 et {constants.SEARCH_LIMIT_MAX} et offset positif ou nul "
            f"(reçu : limit={limit}, offset={offset}).",
            lang,
        )


def _common(
    crit: client.Criteria, department: str | None, owner_org: str | None
) -> client.Criteria:
    if owner_org and owner_org.strip():
        crit.exact("owner_org", "owner_org", owner_org.strip().lower())
    crit.match("department", "owner_org_title", department)
    return crit


def _coded(
    crit: client.Criteria, table: dict[str, str], name: str, value: str | None, lang: str
) -> None:
    code = client._code(table, value, name, lang)
    if code:
        crit.exact(name, name, code, value)


def _page(
    spec: DatasetSpec,
    crit: client.Criteria,
    total: int,
    shown: int,
    limit: int,
    offset: int,
    lang: str,
) -> dict[str, Any]:
    return {
        "total_matched": total,
        "returned_count": shown,
        "offset": offset,
        "limit": limit,
        "filters": crit.shown,
        "dataset_url": client.dataset_url(spec, lang),
        "search_page_url": pick(lang, spec.search_url_en, spec.search_url_fr),
        "resource_id": spec.resource_id,
    }


def _provenance(
    spec: DatasetSpec,
    schema: str,
    cached: bool,
    total: int,
    shown: int,
    offset: int,
    lang: str,
    limits: str | None = None,
) -> Provenance:
    coverage = (
        pick(
            lang,
            f"rows {offset + 1}-{offset + shown} of {total:,} matching",
            f"lignes {offset + 1} à {offset + shown} sur {total} correspondantes",
        )
        if shown
        else pick(lang, f"no rows at offset {offset}", f"aucune ligne à partir de {offset}")
    )
    limits = limits or pick(
        lang,
        f"at most {constants.SEARCH_LIMIT_MAX} rows per call; titles and summaries only, "
        "not the documents",
        f"au plus {constants.SEARCH_LIMIT_MAX} lignes par appel ; titres et sommaires "
        "seulement, pas les documents",
    )
    return client._provenance(spec, schema, cached, lang, coverage, limits)


def access_request_record(row: dict[str, Any], lang: str) -> AccessRequestRecord:
    return AccessRequestRecord(
        request_number=client._text(row.get("request_number")),
        year=client._int(row.get("year")),
        month=client._int(row.get("month")),
        summary=client._in_lang(row, "summary", lang),
        disposition=client._text(row.get("disposition")),
        disposition_label=client._label(constants.DISPOSITIONS, row.get("disposition"), lang),
        pages=client._int(row.get("pages")),
        comments=client._in_lang(row, "comments", lang),
        department=client._department(row, lang),
        source=client._source(constants.ACCESS_REQUESTS, row, lang),
    )


def briefing_note_record(row: dict[str, Any], lang: str) -> BriefingNoteRecord:
    received = client._text(row.get("date_received"))
    return BriefingNoteRecord(
        tracking_number=client._text(row.get("tracking_number")),
        title=client._in_lang(row, "title", lang),
        date_received=received,
        date_after_today=received is not None and received[:10] > _today(),
        addressee=client._text(row.get("addressee")),
        addressee_label=client._label(constants.ADDRESSEES, row.get("addressee"), lang),
        action_required=client._text(row.get("action_required")),
        action_required_label=client._label(
            constants.ACTIONS_REQUIRED, row.get("action_required"), lang
        ),
        originating_sector=client._in_lang(row, "originating_sector", lang),
        additional_information=client._in_lang(row, "additional_information", lang),
        department=client._department(row, lang),
        source=client._source(constants.BRIEFING_NOTES, row, lang),
    )


async def search_access_requests(
    *,
    text: str | None = None,
    department: str | None = None,
    owner_org: str | None = None,
    request_number: str | None = None,
    disposition: str | None = None,
    year: int | None = None,
    month: int | None = None,
    limit: int = constants.SEARCH_LIMIT_DEFAULT,
    offset: int = 0,
    lang: str = "en",
) -> AccessRequestSearchResult:
    spec = constants.ACCESS_REQUESTS
    _check_page(limit, offset, lang)
    this_year = int(_today()[:4])
    if month is not None and not 1 <= month <= 12:
        client._fail(
            InvalidInput,
            f"month must be between 1 and 12, got {month}.",
            f"month doit être entre 1 et 12 (reçu : {month}).",
            lang,
        )
    if year is not None and not constants.ACCESS_FIRST_YEAR <= year <= this_year:
        client._fail(
            InvalidInput,
            f"year must be between {constants.ACCESS_FIRST_YEAR} and {this_year}, got {year}.",
            f"year doit être entre {constants.ACCESS_FIRST_YEAR} et {this_year} (reçu : {year}).",
            lang,
        )
    crit = _common(client.Criteria(), department, owner_org)
    crit.match("text", f"summary_{lang}", text)
    if request_number and request_number.strip():
        crit.exact("request_number", "request_number", request_number.strip())
    _coded(crit, constants.DISPOSITION_ARGS, "disposition", disposition, lang)
    if year is not None:
        crit.exact("year", "year", str(year), year)
    if month is not None:
        crit.exact("month", "month", str(month), month)

    # With one month the portal's order by year is already newest first, so this is the
    # page; otherwise it only gives the total, and the page is read below.
    first, cached = await client._datastore(
        spec,
        {
            **crit.body(),
            "limit": limit if month is not None else 1,
            "offset": offset if month is not None else 0,
            "sort": "year desc, _id desc",
        },
        lang,
    )
    total = int(first.get("total") or 0)
    rows: list[dict[str, Any]] = []
    if month is not None:
        rows = list(list_or_empty(first, "records"))
    elif offset < total:
        # Newest first, one half-year group at a time (see _LATE_MONTHS), stepping
        # over the groups that lie wholly before `offset`.
        years = (
            [year] if year is not None else range(this_year, constants.ACCESS_FIRST_YEAR - 1, -1)
        )
        skip = offset
        for group_year, months in ((y, m) for y in years for m in (_LATE_MONTHS, _EARLY_MONTHS)):
            body = crit.body()
            body["filters"] = {**crit.filters, "year": str(group_year), "month": months}
            result, group_cached = await client._datastore(
                spec,
                {
                    **body,
                    "limit": limit - len(rows),
                    "offset": skip,
                    "sort": "month desc, _id desc",
                },
                lang,
            )
            cached = cached and group_cached
            rows.extend(list_or_empty(result, "records"))
            skip = max(0, skip - int(result.get("total") or 0))
            if len(rows) >= min(limit, total - offset):
                break
    return AccessRequestSearchResult(
        **_page(spec, crit, total, len(rows), limit, offset, lang),
        records=[access_request_record(row, lang) for row in rows],
        provenance=_provenance(
            spec, "AccessRequestSearchResult", cached, total, len(rows), offset, lang
        ),
    )


async def search_briefing_notes(
    *,
    title: str | None = None,
    department: str | None = None,
    owner_org: str | None = None,
    tracking_number: str | None = None,
    addressee: str | None = None,
    action_required: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    limit: int = constants.SEARCH_LIMIT_DEFAULT,
    offset: int = 0,
    lang: str = "en",
) -> BriefingNoteSearchResult:
    spec = constants.BRIEFING_NOTES
    _check_page(limit, offset, lang)
    crit = _common(client.Criteria(), department, owner_org)
    crit.match("title", f"title_{lang}", title)
    if tracking_number and tracking_number.strip():
        crit.exact("tracking_number", "tracking_number", tracking_number.strip())
    _coded(crit, constants.ADDRESSEE_ARGS, "addressee", addressee, lang)
    _coded(crit, constants.ACTION_REQUIRED_ARGS, "action_required", action_required, lang)
    client._date_window(spec, crit, None, date_from, date_to, lang)
    result, cached = await client._datastore(
        spec,
        {
            **crit.body(),
            "limit": limit,
            "offset": offset,
            "sort": "date_received desc nulls last, _id desc",
        },
        lang,
    )
    total = int(result.get("total") or 0)
    rows = list_or_empty(result, "records")
    return BriefingNoteSearchResult(
        **_page(spec, crit, total, len(rows), limit, offset, lang),
        records=[briefing_note_record(row, lang) for row in rows],
        provenance=_provenance(
            spec, "BriefingNoteSearchResult", cached, total, len(rows), offset, lang
        ),
    )


def question_period_note_record(
    row: dict[str, Any], whole: bool, lang: str
) -> QuestionPeriodNoteRecord:
    response = client._in_lang(row, "response", lang)
    shown = response
    if response and not whole:
        shown = excerpt(response, constants.NOTE_EXCERPT_CHARS)
    return QuestionPeriodNoteRecord(
        reference_number=client._text(row.get("reference_number")),
        title=client._in_lang(row, "title", lang),
        date_received=client._text(row.get("date_received")),
        minister=client._text(row.get("minister")),
        question=client._in_lang(row, "question", lang),
        response=shown,
        response_cut=not whole
        and response is not None
        and len(response) > constants.NOTE_EXCERPT_CHARS,
        background=client._in_lang(row, "background", lang) if whole else None,
        additional_information=client._in_lang(row, "additional_information", lang)
        if whole
        else None,
        department=client._department(row, lang),
        source=client._source(constants.QUESTION_PERIOD_NOTES, row, lang),
    )


async def search_question_period_notes(
    *,
    title: str | None = None,
    response: str | None = None,
    department: str | None = None,
    owner_org: str | None = None,
    minister: str | None = None,
    reference_number: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    limit: int = constants.SEARCH_LIMIT_DEFAULT,
    offset: int = 0,
    lang: str = "en",
) -> QuestionPeriodNoteSearchResult:
    spec = constants.QUESTION_PERIOD_NOTES
    _check_page(limit, offset, lang)
    crit = _common(client.Criteria(), department, owner_org)
    crit.match("title", f"title_{lang}", title)
    crit.match("response", f"response_{lang}", response)
    if minister and minister.strip():
        crit.exact("minister", "minister", minister.strip().upper())
    whole = bool(reference_number and reference_number.strip())
    if reference_number and whole:
        crit.exact("reference_number", "reference_number", reference_number.strip())
    client._date_window(spec, crit, None, date_from, date_to, lang)
    result, cached = await client._datastore(
        spec,
        {
            **crit.body(),
            "limit": limit,
            "offset": offset,
            "sort": "date_received desc nulls last, _id desc",
        },
        lang,
    )
    total = int(result.get("total") or 0)
    rows = list_or_empty(result, "records")
    return QuestionPeriodNoteSearchResult(
        **_page(spec, crit, total, len(rows), limit, offset, lang),
        records=[question_period_note_record(row, whole, lang) for row in rows],
        provenance=_provenance(
            spec,
            "QuestionPeriodNoteSearchResult",
            cached,
            total,
            len(rows),
            offset,
            lang,
            limits=pick(
                lang,
                f"at most {constants.SEARCH_LIMIT_MAX} rows per call; notes prepared for a "
                "minister, not what was said in the House; dates as published, a few mistyped",
                f"au plus {constants.SEARCH_LIMIT_MAX} lignes par appel ; notes préparées pour "
                "un ministre, et non les propos tenus à la Chambre ; dates telles que "
                "publiées, dont quelques-unes erronées",
            ),
        ),
    )
