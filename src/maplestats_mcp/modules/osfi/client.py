"""OSFI financial returns over the open.canada.ca DataStore API (never whole files)."""

from __future__ import annotations

import calendar
import hashlib
import json
import re
import unicodedata
from datetime import UTC, date, datetime
from typing import Any, NoReturn
from urllib.parse import urlencode

from maplestats_mcp.modules.osfi import constants
from maplestats_mcp.modules.osfi.constants import INDUSTRIES, RETURNS, Return
from maplestats_mcp.modules.osfi.schemas import (
    DataPoint,
    DataPointList,
    Observation,
    ReturnData,
    ReturnInfo,
    ReturnList,
)
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.ckan import CkanConfig, action
from maplestats_mcp.shared.envelope import make_provenance, raise_localized
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError

_CONFIG = CkanConfig(
    source=constants.RATE_LIMIT_SOURCE,
    base_url=constants.BASE_URL,
    rate_limit_per_second=constants.RATE_LIMIT_PER_SECOND,
    rate_limit_capacity=constants.RATE_LIMIT_CAPACITY,
    timeout=constants.REQUEST_TIMEOUT_SECONDS,
)

_UNIT = {
    "en": "Values are as OSFI publishes them: its data files, data dictionaries and user "
    "manuals state no unit (labels say % for ratios).",
    "fr": "Les valeurs sont telles que le BSIF les publie : ses fichiers, dictionnaires de "
    "données et manuels n'indiquent aucune unité (les libellés indiquent % pour les ratios).",
}
_FRESHNESS = {
    "monthly": {
        "en": "Monthly, published about the 15th; filings with October or December "
        "year-ends arrive on different schedules.",
        "fr": "Mensuel, publié vers le 15 ; les calendriers diffèrent selon la fin "
        "d'exercice (octobre ou décembre).",
    },
    "quarterly": {
        "en": "Quarterly, published about three weeks after filing is due.",
        "fr": "Trimestriel, publié environ trois semaines après l'échéance de dépôt.",
    },
}
# Seen on 2026-12-30: the Total All Banks assets of 2026-11 were 0.5% of 2026-10, because
# most large banks had not reported that month yet. The file does not flag it.
_PARTIAL = {
    "en": "The newest month of an industry total can be far too small: institutions "
    "report on different schedules. Compare it with the month before before quoting it.",
    "fr": "Le dernier mois d'un total sectoriel peut être beaucoup trop faible : les "
    "institutions déclarent selon des calendriers différents. Comparez-le au mois "
    "précédent avant de le citer.",
}
_TOTALS = {
    "banks": {
        "en": "Industry totals leave out banks that are subsidiaries of other banks.",
        "fr": "Les totaux excluent les banques filiales d'autres banques.",
    },
    "life": {
        "en": "Insurers moved to IFRS 17 in fiscal 2023 (earlier periods are IFRS 4); "
        "Canadian and foreign company totals are separate.",
        "fr": "Les assureurs sont passés à IFRS 17 à l'exercice 2023 (IFRS 4 avant) ; les "
        "totaux des sociétés canadiennes et étrangères sont distincts.",
    },
    "property_casualty": {
        "en": "Insurers moved to IFRS 17 in fiscal 2023 (earlier periods are IFRS 4); "
        "Canadian, foreign and mortgage insurer totals are separate.",
        "fr": "Les assureurs sont passés à IFRS 17 à l'exercice 2023 (IFRS 4 avant) ; les "
        "totaux canadiens, étrangers et hypothécaires sont distincts.",
    },
}


def _fail(exc: type[ValueError], en: str, fr: str, lang: str) -> NoReturn:
    raise_localized(exc, f"osfi: {en}", f"BSIF : {fr}", lang)


def get_return(return_id: str, lang: str = "en") -> Return:
    industry, _, code = str(return_id).strip().partition(":")
    found = RETURNS.get(f"{industry.lower()}:{code.upper()}")
    if found is None:
        _fail(
            InvalidInput,
            f"unknown return_id '{return_id}'. Use one from osfi_list_returns, e.g. banks:M4.",
            f"return_id inconnu : « {return_id} ». Voir osfi_list_returns, p. ex. banks:M4.",
            lang,
        )
    return found


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _title(r: Return, lang: str) -> str:
    industry = INDUSTRIES[r.industry]
    if lang == "fr":
        return f"{industry.name_fr} : {r.code}, {r.title_fr}"
    return f"{industry.name_en}: {r.code}, {r.title_en}"


def _info(r: Return, lang: str) -> ReturnInfo:
    return ReturnInfo(
        return_id=r.return_id,
        industry=r.industry,
        code=r.code,
        title=_title(r, lang),
        frequency="monthly" if r.monthly else "quarterly",
        default_institution=r.total[1],
        first_period=r.first_period,
        last_period=r.last_period,
        url=constants.DATASET_PAGE.format(lang=lang, id=INDUSTRIES[r.industry].dataset_id),
    )


async def list_returns(
    industry: str | None = None, query: str | None = None, lang: str = "en"
) -> ReturnList:
    words = _fold(query or "").split()
    rows = []
    for r in RETURNS.values():
        if industry and r.industry != industry:
            continue
        ind = INDUSTRIES[r.industry]
        haystack = _fold(f"{r.return_id} {ind.name_en} {ind.name_fr} {r.title_en} {r.title_fr}")
        if all(word in haystack for word in words):
            rows.append(_info(r, lang))
    return ReturnList(
        returns=rows,
        returned_count=len(rows),
        provenance=make_provenance(
            source="osfi",
            url="https://open.canada.ca/data/en/organization/osfi-bsif",
            cached=True,
            schema_name="osfi.ReturnList",
            limits=_UNIT[lang],
            lang=lang,
        ),
    )


# ---- DataStore ----


async def _datastore(r: Return, body: dict[str, Any], lang: str) -> tuple[dict[str, Any], bool]:
    payload = {"resource_id": r.resource_id, **body}
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()

    async def fetch() -> Any:
        return await action(_CONFIG, "datastore_search", json_body=payload, lang=lang)

    result, cached = await cached_fetch(f"osfi:{digest}", constants.CACHE_TTL_SECONDS, fetch)
    if not isinstance(result, dict) or not isinstance(result.get("records"), list):
        _fail(
            UpstreamError,
            f"datastore_search on {r.return_id} returned no records list.",
            f"datastore_search sur {r.return_id} n'a renvoyé aucune liste de lignes.",
            lang,
        )
    return result, cached


def _url(r: Return, filters: dict[str, Any]) -> str:
    query = {"resource_id": r.resource_id, "filters": json.dumps(filters, ensure_ascii=False)}
    url = f"{constants.BASE_URL}datastore_search?{urlencode(query)}"
    # A long date range makes a URL no client accepts; it was sent as a POST body.
    if len(url) > 2000:
        return f"{constants.BASE_URL}datastore_search?resource_id={r.resource_id}"
    return url


# ---- Periods ----


def _period_column(r: Return) -> str:
    return constants.PERIOD_COLUMN_MONTHLY if r.monthly else constants.PERIOD_COLUMN_QUARTERLY


def _newest_first(r: Return) -> str:
    if r.monthly:
        return f'"{constants.PERIOD_COLUMN_MONTHLY}" desc'
    return f'"{constants.YEAR_COLUMN_QUARTERLY}" desc, "{constants.PERIOD_COLUMN_QUARTERLY}" desc'


def _ref_date(r: Return, raw: str) -> str:
    """'Q3 - 2026' -> '2026-Q3'; month-end dates are already ISO."""
    if r.monthly:
        return raw
    quarter, _, year = raw.partition(" - ")
    return f"{year}-{quarter}"


def _index(r: Return, text: str, end: bool, lang: str) -> int:
    """A period as a count of months or quarters since year 0; a bare year spans it all."""
    per_year = 12 if r.monthly else 4
    pattern = r"(\d{4})(?:-(\d{1,2})(?:-\d{2})?)?" if r.monthly else r"(\d{4})(?:-[Qq]([1-4]))?"
    match = re.fullmatch(pattern, text.strip())
    part = int(match.group(2)) if match and match.group(2) else None
    if not match or (part is not None and not 1 <= part <= per_year):
        example = "2024 or 2024-03" if r.monthly else "2024 or 2024-Q3 (fiscal quarter)"
        _fail(
            InvalidInput,
            f"'{text}' is not a period of {r.return_id}; use {example}.",
            f"« {text} » n'est pas une période de {r.return_id} ; utilisez 2024, "
            f"{'2024-03' if r.monthly else '2024-Q3 (trimestre d’exercice)'}.",
            lang,
        )
    part = part or (per_year if end else 1)
    return int(match.group(1)) * per_year + part - 1


def _raw_periods(r: Return, start: str | None, end: str | None, lang: str) -> list[str]:
    """Every period from start to end, spelled as the file spells it."""
    per_year = 12 if r.monthly else 4
    first = _index(r, r.first_period, False, lang)
    # Fiscal years run ahead of the calendar year.
    last = _index(r, r.last_period or str(date.today().year + 1), True, lang)
    lo = max(first, _index(r, start, False, lang)) if start else first
    hi = min(last, _index(r, end, True, lang)) if end else last
    if lo > hi:
        _fail(
            NotFound,
            f"{r.return_id} has no periods in that range (data from {r.first_period}"
            f"{' to ' + r.last_period if r.last_period else ''}).",
            f"{r.return_id} n'a aucune période dans cet intervalle (données à partir de "
            f"{r.first_period}{' jusqu’à ' + r.last_period if r.last_period else ''}).",
            lang,
        )
    out = []
    for i in range(lo, hi + 1):
        year, part = divmod(i, per_year)
        if r.monthly:
            out.append(f"{year}-{part + 1:02d}-{calendar.monthrange(year, part + 1)[1]:02d}")
        else:
            out.append(f"Q{part + 1} - {year}")
    return out


# ---- Institutions ----


def _institution_filter(r: Return, institution: str | None) -> dict[str, str]:
    name = (institution or "").strip()
    if not name:
        return {"Id": r.total[0]}
    if name.isdigit():
        return {"Id": name}
    if name.casefold() == r.total[1].casefold():
        return {"Id": r.total[0]}
    return {INDUSTRIES[r.industry].institution_column: name}


async def _resolve_institution(
    r: Return, name: str, base: dict[str, Any], lang: str
) -> dict[str, str]:
    """The Id behind a name the exact filter missed, or an error naming close ones."""
    industry = INDUSTRIES[r.industry]
    columns = (industry.institution_column, industry.institution_column_fr)
    found: dict[str, tuple[str, str]] = {}
    for column in columns:
        result, _ = await _datastore(
            r,
            {
                "q": {column: name},
                "filters": base,
                "fields": ["Id", *columns],
                "sort": _newest_first(r),
                "limit": constants.MAX_ROWS,
            },
            lang,
        )
        for row in result["records"]:
            found.setdefault(row["Id"], (row[columns[0]], row[columns[1]]))
        if found:
            break
    for ident, names in found.items():
        if _fold(name) in (_fold(n) for n in names):
            return {"Id": ident}
    close = "; ".join(f"{names[0]} (Id {ident})" for ident, names in list(found.items())[:10])
    _fail(
        NotFound,
        f"no institution '{name}' reports this in {r.return_id}."
        + (f" Close names: {close}." if close else " Use institution='all' to see who does."),
        f"aucune institution « {name} » ne déclare ceci dans {r.return_id}."
        + (
            f" Noms proches : {close}."
            if close
            else " Utilisez institution='all' pour voir lesquelles le font."
        ),
        lang,
    )


# ---- Tools ----


async def search_data_points(
    return_id: str,
    query: str | None = None,
    institution: str | None = None,
    period: str | None = None,
    limit: int = constants.SEARCH_LIMIT_DEFAULT,
    lang: str = "en",
) -> DataPointList:
    r = get_return(return_id, lang)
    if not 1 <= limit <= constants.SEARCH_LIMIT_MAX:
        _fail(
            InvalidInput,
            f"limit must be 1 to {constants.SEARCH_LIMIT_MAX}.",
            f"limit doit être de 1 à {constants.SEARCH_LIMIT_MAX}.",
            lang,
        )
    who = _institution_filter(r, institution)
    column = _period_column(r)
    name_column = INDUSTRIES[r.industry].institution_column
    if lang == "fr":
        name_column = INDUSTRIES[r.industry].institution_column_fr

    async def newest(filters: dict[str, Any]) -> list[dict[str, Any]]:
        if period:
            filters = {**filters, column: _raw_periods(r, period, period, lang)}
        result, _ = await _datastore(
            r,
            {"filters": filters, "fields": [column], "sort": _newest_first(r), "limit": 1},
            lang,
        )
        return result["records"]

    head = await newest(who)
    if not head and institution:
        who = await _resolve_institution(r, institution, {}, lang)
        head = await newest(who)
    if not head:
        _fail(
            NotFound,
            f"{r.return_id} has no rows for that institution and period.",
            f"{r.return_id} n'a aucune ligne pour cette institution et cette période.",
            lang,
        )
    raw = head[0][column]
    label_column = constants.LABEL_COLUMN_FR if lang == "fr" else constants.LABEL_COLUMN
    filters = {**who, column: raw}
    labels: dict[str, str] = {}
    name = institution or r.total[1]
    cached = True
    for page in range(constants.SNAPSHOT_MAX_PAGES):
        result, hit = await _datastore(
            r,
            {
                "filters": filters,
                "fields": ["_id", constants.ADDRESS_COLUMN, label_column, name_column],
                "sort": "_id",
                "limit": constants.MAX_ROWS,
                "offset": page * constants.MAX_ROWS,
            },
            lang,
        )
        cached = cached and hit
        for row in result["records"]:
            labels[row[constants.ADDRESS_COLUMN]] = row[label_column]
            name = row[name_column]
        total = int(result.get("total") or 0)
        if (page + 1) * constants.MAX_ROWS >= total:
            break
    else:
        _fail(
            UpstreamError,
            f"one period of {r.return_id} has more rows than this tool reads.",
            f"une période de {r.return_id} dépasse le nombre de lignes lues.",
            lang,
        )
    words = _fold(query or "").split()
    matched = [
        DataPoint(data_point=address, label=label)
        for address, label in sorted(labels.items())
        if all(word in _fold(f"{address} {label}") for word in words)
    ]
    shown = matched[:limit]
    return DataPointList(
        return_id=r.return_id,
        institution=name,
        ref_date=_ref_date(r, raw),
        data_points=shown,
        total_matched=len(matched),
        returned_count=len(shown),
        provenance=make_provenance(
            source="osfi",
            url=_url(r, filters),
            cached=cached,
            schema_name="osfi.DataPointList",
            coverage=(
                f"Data points {name} reported for {_ref_date(r, raw)}; retired ones need an "
                "earlier period."
                if lang == "en"
                else f"Points de données déclarés par {name} pour {_ref_date(r, raw)} ; les "
                "points retirés exigent une période antérieure."
            ),
            limits=f"{len(shown)} / {len(matched)}",
            lang=lang,
        ),
    )


def _is_total(row: Observation) -> bool:
    return row.institution.casefold().startswith("total")


async def _flag_incomplete(r: Return, rows: list[Observation], lang: str) -> None:
    """Flag the newest month's totals when many of the month before's filers are missing.

    Seen live 2026-12-31: banks:M4 had 7 filers of 52 for 2026-11-30, and the total for
    cash deposits was 3.3 million against 435 million a month earlier. The test is per data
    point, and only where at least constants.MIN_FILERS reported it the month before, so a line few
    institutions use is not flagged when one of them has nothing to report.
    """
    totals = [row for row in rows if _is_total(row)]
    if not totals:
        return
    newest = max(row.ref_date for row in totals)
    year, month = int(newest[:4]), int(newest[5:7])
    year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    previous = f"{year}-{month:02d}-{calendar.monthrange(year, month)[1]:02d}"
    points = sorted({row.data_point for row in totals if row.ref_date == newest})
    column = _period_column(r)
    name_column = INDUSTRIES[r.industry].institution_column
    result, _ = await _datastore(
        r,
        {
            "filters": {constants.ADDRESS_COLUMN: points, column: [newest, previous]},
            "fields": [column, constants.ADDRESS_COLUMN, name_column],
            "limit": constants.MAX_ROWS,
        },
        lang,
    )
    # Too many rows to count in one call: the rows go unflagged, the general note stays.
    if int(result.get("total") or 0) > len(result["records"]):
        return
    filers: dict[tuple[str, str], int] = {}
    for record in result["records"]:
        if not record[name_column].casefold().startswith("total"):
            key = (record[column], record[constants.ADDRESS_COLUMN])
            filers[key] = filers.get(key, 0) + 1
    for row in totals:
        now = filers.get((newest, row.data_point), 0)
        before = filers.get((previous, row.data_point), 0)
        if (
            row.ref_date == newest
            and before >= constants.MIN_FILERS
            and now < before * constants.FILER_SHARE
        ):
            row.flag = (
                f"incomplete: {now} institutions reported this line, {before} the month before"
                if lang == "en"
                else f"incomplet : {now} institutions ont déclaré ce poste, contre {before} "
                "le mois précédent"
            )


async def get_data(
    return_id: str,
    data_point: str | list[str],
    institution: str | None = None,
    start: str | None = None,
    end: str | None = None,
    latest_n: int | None = None,
    lang: str = "en",
) -> ReturnData:
    r = get_return(return_id, lang)
    points = [data_point] if isinstance(data_point, str) else list(data_point)
    points = [p.strip() for p in points if p.strip()]
    if not 1 <= len(points) <= constants.MAX_DATA_POINTS:
        _fail(
            InvalidInput,
            f"give 1 to {constants.MAX_DATA_POINTS} data points (see osfi_search_data_points).",
            f"indiquez de 1 à {constants.MAX_DATA_POINTS} points de données "
            "(voir osfi_search_data_points).",
            lang,
        )
    if latest_n is not None and (latest_n < 1 or start or end):
        _fail(
            InvalidInput,
            "latest_n must be 1 or more, and replaces start and end.",
            "latest_n doit valoir 1 ou plus et remplace start et end.",
            lang,
        )
    column = _period_column(r)
    base: dict[str, Any] = {constants.ADDRESS_COLUMN: points}
    if start or end:
        base[column] = _raw_periods(r, start, end, lang)
    everyone = (institution or "").strip().casefold() == "all"
    who = {} if everyone else _institution_filter(r, institution)
    industry = INDUSTRIES[r.industry]
    name_column = industry.institution_column_fr if lang == "fr" else industry.institution_column
    label_column = constants.LABEL_COLUMN_FR if lang == "fr" else constants.LABEL_COLUMN
    body: dict[str, Any] = {
        "fields": [
            column,
            name_column,
            constants.ADDRESS_COLUMN,
            label_column,
            constants.VALUE_COLUMN,
        ],
        "sort": _newest_first(r),
        "limit": constants.MAX_ROWS,
    }

    filters = {**base, **who}
    result, cached = await _datastore(r, {**body, "filters": filters}, lang)
    if not result["records"] and institution and not everyone:
        who = await _resolve_institution(r, institution, base, lang)
        filters = {**base, **who}
        result, cached = await _datastore(r, {**body, "filters": filters}, lang)
    records = result["records"]
    total = int(result.get("total") or 0)
    if not records:
        _fail(
            NotFound,
            f"no rows in {r.return_id} for data point(s) {', '.join(points)} in that range. "
            "Check the address with osfi_search_data_points.",
            f"aucune ligne dans {r.return_id} pour les points {', '.join(points)} dans cet "
            "intervalle. Vérifiez l'adresse avec osfi_search_data_points.",
            lang,
        )
    complete = total <= len(records)
    if latest_n is not None:
        periods = list(dict.fromkeys(row[column] for row in records))
        # The newest n periods are whole only if an older row was read, or all were.
        complete = complete or len(periods) > latest_n
        kept = set(periods[:latest_n])
        records = [row for row in records if row[column] in kept]
    if not complete:
        _fail(
            InvalidInput,
            f"{total:,} rows match, more than the {constants.MAX_ROWS:,} one call returns. "
            "Narrow with latest_n, start/end, one institution or fewer data points.",
            f"{total} lignes correspondent, plus que les {constants.MAX_ROWS} d'un appel. "
            "Précisez latest_n, start/end, une institution ou moins de points.",
            lang,
        )
    rows = [
        Observation(
            ref_date=_ref_date(r, row[column]),
            institution=row[name_column],
            data_point=row[constants.ADDRESS_COLUMN],
            label=row[label_column],
            value=float(text) if (text := (row[constants.VALUE_COLUMN] or "").strip()) else None,
        )
        for row in records
    ]
    rows.sort(key=lambda o: (o.ref_date, o.institution, o.data_point))
    if r.monthly:
        await _flag_incomplete(r, rows, lang)
    notes = [_PARTIAL[lang]] if r.monthly else []
    notes.append(_UNIT[lang])
    if r.industry in _TOTALS:
        notes.append(_TOTALS[r.industry][lang])
    if r.monthly:
        basis = "calendar month end" if lang == "en" else "fin de mois civil"
    else:
        basis = (
            "fiscal quarter of each institution (year-ends differ, so the newest quarter "
            "of a total can be incomplete)"
            if lang == "en"
            else "trimestre d'exercice de chaque institution (les fins d'exercice diffèrent ; "
            "le dernier trimestre d'un total peut être incomplet)"
        )
    frequency = "monthly" if r.monthly else "quarterly"
    return ReturnData(
        return_id=r.return_id,
        title=_title(r, lang),
        period_basis=basis,
        rows=rows,
        returned_count=len(rows),
        provenance=make_provenance(
            source="osfi",
            url=_url(r, filters),
            cached=cached,
            schema_name="osfi.ReturnData",
            as_of=(
                datetime.fromisoformat(rows[-1].ref_date).replace(tzinfo=UTC) if r.monthly else None
            ),
            freshness=_FRESHNESS[frequency][lang],
            coverage=" ".join(notes),
            limits=f"<= {constants.MAX_ROWS} rows per call",
            lang=lang,
        ),
    )
