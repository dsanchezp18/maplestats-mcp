"""Provincial public-sector salary disclosures: list, search and summarize.

Files are found through the jurisdiction's CKAN package_show (never hard-coded
resource URLs), downloaded once each through shared/file_download (host
allow-list, size cap, the portal's file bucket shared with ckan_read_resource)
and kept parsed, not as bytes, in the shared response cache (parsers.YearTable,
about 1 MB per BC year). Search and summaries run over those tables in
process: the catalogue has no query API for these CSV files.
"""

from __future__ import annotations

import asyncio
import re
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import urlparse

import httpx

from maplestats_mcp.modules.ckan.constants import PORTALS
from maplestats_mcp.modules.salary_disclosure import categories, constants, parsers
from maplestats_mcp.modules.salary_disclosure.constants import Jurisdiction
from maplestats_mcp.modules.salary_disclosure.schemas import (
    DisclosureYear,
    GroupBy,
    JurisdictionDisclosure,
    SalaryDisclosureList,
    SalaryGroup,
    SalaryRow,
    SalarySearchResult,
    SalarySummary,
    SortOrder,
)
from maplestats_mcp.shared import file_download
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.ckan import CkanConfig, action, parse_dt
from maplestats_mcp.shared.envelope import make_provenance, raise_localized
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError
from maplestats_mcp.shared.executor import run_parse
from maplestats_mcp.shared.i18n import normalize_lang, pick
from maplestats_mcp.shared.json_utils import list_or_empty
from maplestats_mcp.shared.models import Provenance
from maplestats_mcp.shared.rate_limiter import TokenBucket, get_limiter

# "FYE 2026 Employees ...", "FYE 2024 - Employees ...": the only place the
# catalogue states the year (checked on all 20 BC resources 2026-12-11).
_NAME_YEAR = re.compile(r"\bFYE\s*-?\s*(\d{4})\b", re.IGNORECASE)
# File names as a fallback: fye-2016-employees-..., fye26-other-employees.csv.
_URL_YEAR_LONG = re.compile(r"fye-?(\d{4})", re.IGNORECASE)
_URL_YEAR_SHORT = re.compile(r"fye(\d{2})-", re.IGNORECASE)
_WORD = re.compile(r"[^\W_]+(?:['’.-][^\W_]+)*", re.UNICODE)

# Rows each file held when MapleStats last parsed it, keyed like the parsed
# table (resource id and last-modified stamp), so the list tool can show counts
# without reading any file. A few bytes per year; never stale for its key.
_ROW_COUNTS: dict[str, int] = {}


@dataclass(frozen=True)
class YearFile:
    fiscal_year: int
    resource_id: str
    name: str
    url: str
    last_modified: str | None
    size: int | None

    @property
    def key(self) -> str:
        return f"{self.resource_id}:{self.last_modified or ''}"


def clear_row_counts() -> None:
    _ROW_COUNTS.clear()


# --- jurisdictions, years and the catalogue -------------------------------------------


def _jurisdiction(key: str | None, lang: str) -> Jurisdiction:
    spec = constants.JURISDICTIONS.get((key or "").strip().lower())
    if spec is None:
        known = ", ".join(constants.JURISDICTIONS)
        raise_localized(
            InvalidInput,
            f"Unknown jurisdiction {key!r}; available: {known}.",
            f"administration inconnue {key!r} ; disponibles : {known}.",
            lang,
        )
    return spec


def period(fiscal_year: int) -> tuple[date, date]:
    """FYE N runs April 1 of N-1 to March 31 of N."""
    return date(fiscal_year - 1, 4, 1), date(fiscal_year, 3, 31)


def _year_of(resource: dict[str, Any]) -> int | None:
    name = str(resource.get("name") or "")
    url = str(resource.get("url") or "")
    match = _NAME_YEAR.search(name) or _URL_YEAR_LONG.search(url)
    if match:
        return int(match.group(1))
    short = _URL_YEAR_SHORT.search(url)
    return 2000 + int(short.group(1)) if short else None


def _size(value: object) -> int | None:
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value)
    return None


def year_files(package: dict[str, Any]) -> list[YearFile]:
    """One CSV per fiscal year from a package_show result, oldest first.

    A resource whose year cannot be read is left out; of two for one year, the
    one modified last is kept.
    """
    by_year: dict[int, YearFile] = {}
    for resource in list_or_empty(package, "resources"):
        if not isinstance(resource, dict):
            continue
        fmt = str(resource.get("format") or "").lower()
        url = str(resource.get("url") or "").strip()
        if not url or (fmt and fmt != "csv" and not url.lower().endswith(".csv")):
            continue
        year = _year_of(resource)
        if year is None:
            continue
        entry = YearFile(
            fiscal_year=year,
            resource_id=str(resource.get("id") or ""),
            name=str(resource.get("name") or "").strip(),
            url=url,
            last_modified=resource.get("last_modified") or resource.get("created"),
            size=_size(resource.get("size")),
        )
        kept = by_year.get(year)
        if kept is None or (entry.last_modified or "") > (kept.last_modified or ""):
            by_year[year] = entry
    return [by_year[year] for year in sorted(by_year)]


def _package_url(spec: Jurisdiction) -> str:
    return str(httpx.URL(f"{spec.base_url}package_show", params={"id": spec.dataset_id}))


async def catalogue(spec: Jurisdiction, lang: str) -> tuple[list[YearFile], bool]:
    portal = PORTALS[spec.portal]
    config = CkanConfig(
        # The ckan module's own bucket for this portal, so the two never double its pace.
        source=f"ckan-{spec.portal}",
        base_url=spec.base_url,
        rate_limit_per_second=portal.rate_per_second,
        rate_limit_capacity=portal.rate_capacity,
        timeout=portal.timeout_seconds,
    )

    async def fetch() -> list[YearFile]:
        package = await action(config, "package_show", {"id": spec.dataset_id}, lang=lang)
        files = year_files(package if isinstance(package, dict) else {})
        if not files:
            raise_localized(
                UpstreamError,
                f"{spec.dataset_name}: the catalogue lists no fiscal-year CSV files.",
                f"{spec.dataset_name} : le catalogue ne liste aucun fichier CSV par exercice.",
                lang,
            )
        return files

    return await cached_fetch(
        f"salary_disclosure:{spec.key}:catalogue", constants.CATALOGUE_TTL, fetch
    )


def _file_limiter(spec: Jurisdiction) -> TokenBucket:
    # The bucket ckan_read_resource uses for this portal's files.
    portal = PORTALS[spec.portal]
    return get_limiter(
        f"ckan-files-{spec.portal}", rate=1.0 / portal.download_delay_seconds, capacity=1.0
    )


async def load_year(
    spec: Jurisdiction, entry: YearFile, lang: str
) -> tuple[parsers.YearTable, bool]:
    cache_key = f"salary_disclosure:{spec.key}:{entry.fiscal_year}:{entry.key}"

    async def fetch() -> parsers.YearTable:
        host = urlparse(entry.url).hostname or ""
        if not entry.url.startswith("https://") or host not in spec.file_hosts:
            # The catalogue chose the link, so this is the publisher's change, not bad input.
            raise_localized(
                UpstreamError,
                f"{spec.key} FYE{entry.fiscal_year}: the catalogue links the file on {host}, "
                f"not on {', '.join(spec.file_hosts)}; open {entry.url} in a browser.",
                f"{spec.key} FYE{entry.fiscal_year} : le catalogue place le fichier sur "
                f"{host}, pas sur {', '.join(spec.file_hosts)} ; ouvrez {entry.url} dans un "
                "navigateur.",
                lang,
            )
        downloaded = await file_download.download(
            entry.url,
            allow_host=lambda host: host in spec.file_hosts,
            limiter_for=lambda _host: _file_limiter(spec),
            max_bytes=constants.FILE_MAX_BYTES,
            context=f"salary_disclosure:{spec.key} FYE{entry.fiscal_year}",
            timeout=constants.FILE_TIMEOUT_SECONDS,
        )
        parse = parsers.PARSERS[spec.parser]
        try:
            table = await run_parse(parse, downloaded.body, entry.fiscal_year)
        except parsers.LayoutError as exc:
            raise_localized(
                UpstreamError,
                f"{spec.key} FYE{entry.fiscal_year} ({entry.url}) is not laid out as a salary "
                f"schedule: {exc}.",
                f"{spec.key} FYE{entry.fiscal_year} ({entry.url}) n'a pas la forme d'une "
                f"liste de salaires : {exc}.",
                lang,
            )
        _ROW_COUNTS[cache_key] = len(table)
        return table

    return await cached_fetch(cache_key, constants.YEAR_TTL, fetch)


async def load_years(
    spec: Jurisdiction, entries: Sequence[YearFile], lang: str
) -> tuple[list[parsers.YearTable], bool]:
    """Parsed tables for `entries` (in order), and whether every one was cached."""
    gate = asyncio.Semaphore(constants.LOAD_CONCURRENCY)

    async def one(entry: YearFile) -> tuple[parsers.YearTable, bool]:
        async with gate:
            return await load_year(spec, entry, lang)

    loaded = await asyncio.gather(*(one(entry) for entry in entries))
    return [table for table, _ in loaded], all(cached for _, cached in loaded)


def select_years(
    files: Sequence[YearFile],
    fiscal_year: int | None,
    fiscal_year_from: int | None,
    fiscal_year_to: int | None,
    lang: str,
) -> list[YearFile]:
    """The files for the years asked (every year when none is given)."""
    first, last = files[0].fiscal_year, files[-1].fiscal_year
    if fiscal_year is not None and (fiscal_year_from is not None or fiscal_year_to is not None):
        raise_localized(
            InvalidInput,
            "Give fiscal_year, or fiscal_year_from/fiscal_year_to, not both.",
            "donnez fiscal_year, ou fiscal_year_from/fiscal_year_to, pas les deux.",
            lang,
        )
    low = fiscal_year if fiscal_year is not None else fiscal_year_from
    high = fiscal_year if fiscal_year is not None else fiscal_year_to
    for value in (low, high):
        if value is not None and not 1900 <= value <= 2200:
            raise_localized(
                InvalidInput,
                f"Fiscal year {value} is not a year: give the fiscal year end, e.g. {last} "
                f"for April {last - 1} to March {last}.",
                f"l'exercice {value} n'est pas une année : donnez l'année de fin d'exercice, "
                f"p. ex. {last} pour avril {last - 1} à mars {last}.",
                lang,
            )
    if low is not None and high is not None and low > high:
        raise_localized(
            InvalidInput,
            f"fiscal_year_from {low} is after fiscal_year_to {high}.",
            f"fiscal_year_from {low} est après fiscal_year_to {high}.",
            lang,
        )
    low = first if low is None else low
    high = last if high is None else high
    chosen = [f for f in files if low <= f.fiscal_year <= high]
    if not chosen:
        raise_localized(
            NotFound,
            f"No file for FYE{low}-FYE{high}; published years are FYE{first} to FYE{last} "
            f"(FYE N runs April N-1 to March N).",
            f"aucun fichier pour FYE{low}-FYE{high} ; les exercices publiés vont de "
            f"FYE{first} à FYE{last} (FYE N : avril N-1 à mars N).",
            lang,
        )
    return chosen


# --- provenance ------------------------------------------------------------------------


def caveats(spec: Jurisdiction, lang: str) -> list[str]:
    threshold = f"{spec.threshold:,}"
    threshold_fr = f"{spec.threshold:,}".replace(",", " ")
    notes = [
        pick(
            lang,
            f"The ${threshold} listing threshold is fixed in nominal dollars and has never "
            "been indexed: part of the rise in the number listed over the years is pay "
            "growth carrying more people over a fixed bar, not more staff. Adjust with a "
            "consumer price index before comparing years (wds_ tools, table 18-10-0005-01 for "
            "annual CPI by province).",
            f"Le seuil de {threshold_fr} $ est fixé en dollars courants et n'a jamais été "
            "indexé : une partie de la hausse du nombre de personnes listées tient à la "
            "croissance des salaires qui fait franchir un seuil fixe, pas à plus d'effectifs. "
            "Ajustez avec un indice des prix à la consommation avant de comparer les années "
            "(outils wds_, tableau 18-10-0005-01 pour l'IPC annuel par province).",
        ),
        pick(
            lang,
            "inferred_category is MapleStats' own grouping from keywords in the position "
            "title (ordered rules, first match wins), not a classification the government "
            "publishes; titles are free text and often abbreviated, and about 8% of titled "
            "rows match no rule ('Uncategorized').",
            "inferred_category est un regroupement fait par MapleStats à partir de mots du "
            "titre de poste (règles ordonnées, la première qui s'applique l'emporte), pas une "
            "classification publiée par le gouvernement ; les titres sont libres et souvent "
            "abrégés, et environ 8 % des lignes avec titre ne correspondent à aucune règle "
            "(« Uncategorized »).",
        ),
        pick(
            lang,
            "The files have no ministry or department field, and no person identifier: one "
            "name can be two people, and a person's name can be written differently from "
            "year to year.",
            "Les fichiers n'ont aucun champ de ministère ou d'organisme, ni d'identifiant de "
            "personne : un même nom peut désigner deux personnes, et le nom d'une personne "
            "peut s'écrire autrement d'une année à l'autre.",
        ),
        pick(
            lang,
            "A fiscal year FYE N runs April 1, N-1 to March 31, N. Amounts are gross salary "
            "paid in that year as published, in nominal dollars; anyone paid less than the "
            "threshold is not listed, so these are not total payroll or headcount.",
            "Un exercice FYE N va du 1er avril N-1 au 31 mars N. Les montants sont le salaire "
            "brut versé pendant l'exercice, tel que publié, en dollars courants ; les "
            "personnes payées sous le seuil ne sont pas listées : ce n'est ni la masse "
            "salariale ni l'effectif total.",
        ),
    ]
    if spec.titles_from is not None:
        notes.append(
            pick(
                lang,
                f"Files before FYE{spec.titles_from} have names and amounts only, no position "
                "titles, so every row of those years is 'Uncategorized' and a title filter "
                "matches none of them.",
                f"Les fichiers antérieurs à FYE{spec.titles_from} n'ont que les noms et les "
                "montants, sans titre de poste : toutes leurs lignes sont « Uncategorized » "
                "et un filtre sur le titre n'en retient aucune.",
            )
        )
    if spec.key == "bc":
        notes.append(
            pick(
                lang,
                "BC lists employees paid from the Consolidated Revenue Fund (the Public "
                "Accounts' 'Other Employees' schedule: core government ministries and "
                "offices). Crown corporations, health authorities, school districts and "
                "post-secondary institutions publish their own lists, not included here.",
                "La C.-B. liste les employés payés sur le Trésor (annexe « Other Employees » "
                "des comptes publics : ministères et bureaux du gouvernement central). Les "
                "sociétés d'État, régies de santé, districts scolaires et établissements "
                "postsecondaires publient leurs propres listes, absentes ici.",
            )
        )
    return notes


def _as_of(files: Sequence[YearFile]) -> datetime | None:
    stamps = [parse_dt(f.last_modified) for f in files if f.last_modified]
    stamps = [s if s.tzinfo else s.replace(tzinfo=UTC) for s in stamps if s is not None]
    return max(stamps) if stamps else None


def _coverage(spec: Jurisdiction, files: Sequence[YearFile], lang: str) -> str:
    first, last = files[0].fiscal_year, files[-1].fiscal_year
    start, _ = period(first)
    _, end = period(last)
    name = spec.name_fr if lang == "fr" else spec.name_en
    threshold_fr = f"{spec.threshold:,}".replace(",", " ")
    return pick(
        lang,
        f"{name}, FYE{first} to FYE{last} (April {start.year} to March {end.year}); "
        f"employees paid ${spec.threshold:,} or more.",
        f"{name}, FYE{first} à FYE{last} (avril {start.year} à mars {end.year}) ; "
        f"employés payés {threshold_fr} $ ou plus.",
    )


def _provenance(
    spec: Jurisdiction,
    files: Sequence[YearFile],
    *,
    cached: bool,
    schema: str,
    lang: str,
    url: str | None = None,
) -> Provenance:
    provenance = make_provenance(
        source=f"salary-disclosure-{spec.key}",
        url=url or (files[0].url if len(files) == 1 else _package_url(spec)),
        cached=cached,
        schema_name=f"salary_disclosure.{schema}",
        as_of=_as_of(files),
        freshness=spec.freshness_fr if lang == "fr" else spec.freshness_en,
        coverage=_coverage(spec, files, lang),
        licence=spec.licence,
        lang=lang,
    )
    provenance.caveats = caveats(spec, lang)
    return provenance


def _filters(**values: str | float | None) -> dict[str, str | int | float]:
    return {key: value for key, value in values.items() if value is not None and value != ""}


# --- list ------------------------------------------------------------------------------


async def list_disclosures(
    jurisdiction: str | None = None, *, lang: str = "en"
) -> SalaryDisclosureList:
    lang = normalize_lang(lang)
    specs = (
        [_jurisdiction(jurisdiction, lang)]
        if jurisdiction
        else list(constants.JURISDICTIONS.values())
    )
    entries: list[JurisdictionDisclosure] = []
    all_cached = True
    last_files: list[YearFile] = []
    for spec in specs:
        files, cached = await catalogue(spec, lang)
        all_cached = all_cached and cached
        last_files = files
        years = []
        for f in files:
            start, end = period(f.fiscal_year)
            count_key = f"salary_disclosure:{spec.key}:{f.fiscal_year}:{f.key}"
            years.append(
                DisclosureYear(
                    fiscal_year=f.fiscal_year,
                    period_start=start,
                    period_end=end,
                    resource_name=f.name,
                    resource_id=f.resource_id,
                    file_url=f.url,
                    last_modified=f.last_modified,
                    size_bytes=f.size,
                    has_position_titles=spec.titles_from is None
                    or f.fiscal_year >= spec.titles_from,
                    row_count=_ROW_COUNTS.get(count_key),
                )
            )
        fields = ["fiscal_year", "name", "position_title", "amount"]
        entries.append(
            JurisdictionDisclosure(
                jurisdiction=spec.key,  # type: ignore[arg-type]
                name=spec.name_fr if lang == "fr" else spec.name_en,
                publisher=spec.publisher_fr if lang == "fr" else spec.publisher_en,
                dataset_title=spec.title_fr if lang == "fr" else spec.title_en,
                dataset_url=spec.dataset_url,
                threshold=spec.threshold,
                first_fiscal_year=files[0].fiscal_year,
                latest_fiscal_year=files[-1].fiscal_year,
                fields=fields,
                licence=spec.licence,
                years=years,
            )
        )
    spec = specs[-1]
    return SalaryDisclosureList(
        jurisdictions=entries,
        inferred_categories=list(categories.CATEGORIES),
        provenance=_provenance(
            spec,
            last_files,
            cached=all_cached,
            schema="SalaryDisclosureList",
            lang=lang,
            url=_package_url(spec),
        ),
    )


# --- search ----------------------------------------------------------------------------


def _words(text: str | None) -> list[str]:
    return [w.casefold() for w in _WORD.findall(text or "")]


def _check_amounts(min_amount: float | None, max_amount: float | None, lang: str) -> None:
    if min_amount is not None and max_amount is not None and min_amount > max_amount:
        raise_localized(
            InvalidInput,
            f"min_amount {min_amount:,.0f} is after max_amount {max_amount:,.0f}.",
            f"min_amount {min_amount:,.0f} est après max_amount {max_amount:,.0f}.",
            lang,
        )


def _matching(
    tables: Sequence[parsers.YearTable],
    *,
    name: str | None = None,
    position_title: str | None = None,
    inferred_category: str | None = None,
    min_amount: float | None = None,
    max_amount: float | None = None,
) -> list[tuple[parsers.YearTable, int]]:
    """(table, row index) of every row passing every filter, in file order."""
    name_words = _words(name)
    title_words = _words(position_title)
    category_index = (
        categories.CATEGORIES.index(inferred_category) if inferred_category is not None else None
    )
    out: list[tuple[parsers.YearTable, int]] = []
    for table in tables:
        amounts = table.amounts
        lowered_titles: dict[str, str] = {}
        for i in range(len(table)):
            if category_index is not None and table.categories[i] != category_index:
                continue
            amount = amounts[i]
            if min_amount is not None and amount < min_amount:
                continue
            if max_amount is not None and amount > max_amount:
                continue
            if title_words:
                title = table.titles[i]
                low = lowered_titles.get(title)
                if low is None:
                    low = lowered_titles[title] = title.casefold()
                if not all(w in low for w in title_words):
                    continue
            if name_words:
                haystack = table.names[i].casefold().replace(",", " ")
                if not all(w in haystack for w in name_words):
                    continue
            out.append((table, i))
    return out


def _row(table: parsers.YearTable, i: int, include_names: bool = True) -> SalaryRow:
    return SalaryRow(
        fiscal_year=table.fiscal_year,
        name=parsers.display_name(table.names[i]) if include_names else None,
        position_title=table.titles[i],
        inferred_category=categories.CATEGORIES[table.categories[i]],  # type: ignore[arg-type]
        amount=table.amounts[i],
    )


def _sort(hits: list[tuple[parsers.YearTable, int]], sort: str) -> None:
    if sort == "amount_desc":
        hits.sort(key=lambda h: (-h[0].amounts[h[1]], -h[0].fiscal_year, h[0].names[h[1]]))
    elif sort == "amount_asc":
        hits.sort(key=lambda h: (h[0].amounts[h[1]], -h[0].fiscal_year, h[0].names[h[1]]))
    elif sort == "name":
        hits.sort(key=lambda h: (h[0].names[h[1]].casefold(), h[0].fiscal_year))
    elif sort == "fiscal_year_desc":
        hits.sort(key=lambda h: (-h[0].fiscal_year, -h[0].amounts[h[1]]))
    else:  # fiscal_year_asc
        hits.sort(key=lambda h: (h[0].fiscal_year, -h[0].amounts[h[1]]))


async def search(
    jurisdiction: str = "bc",
    *,
    fiscal_year: int | None = None,
    fiscal_year_from: int | None = None,
    fiscal_year_to: int | None = None,
    name: str | None = None,
    position_title: str | None = None,
    inferred_category: str | None = None,
    min_amount: float | None = None,
    max_amount: float | None = None,
    sort: SortOrder = "amount_desc",
    limit: int = constants.SEARCH_LIMIT_DEFAULT,
    offset: int = 0,
    include_names: bool = True,
    lang: str = "en",
) -> SalarySearchResult:
    lang = normalize_lang(lang)
    spec = _jurisdiction(jurisdiction, lang)
    if not include_names and name:
        raise_localized(
            InvalidInput,
            "A name filter needs include_names=true: rows without names cannot be searched "
            "by name.",
            "un filtre name exige include_names=true : des lignes sans nom ne peuvent pas être "
            "cherchées par nom.",
            lang,
        )
    if not include_names and sort == "name":
        raise_localized(
            InvalidInput,
            "sort='name' needs include_names=true.",
            "sort='name' exige include_names=true.",
            lang,
        )
    if not 1 <= limit <= constants.SEARCH_LIMIT_MAX:
        raise_localized(
            InvalidInput,
            f"limit must be 1 to {constants.SEARCH_LIMIT_MAX}.",
            f"limit doit être entre 1 et {constants.SEARCH_LIMIT_MAX}.",
            lang,
        )
    if offset < 0:
        raise_localized(
            InvalidInput, "offset must be 0 or more.", "offset doit être 0 ou plus.", lang
        )
    if inferred_category is not None and inferred_category not in categories.CATEGORIES:
        raise_localized(
            InvalidInput,
            f"Unknown inferred_category {inferred_category!r}.",
            f"inferred_category inconnue {inferred_category!r}.",
            lang,
        )
    _check_amounts(min_amount, max_amount, lang)
    files, catalogue_cached = await catalogue(spec, lang)
    chosen = select_years(files, fiscal_year, fiscal_year_from, fiscal_year_to, lang)
    tables, tables_cached = await load_years(spec, chosen, lang)
    hits = _matching(
        tables,
        name=name,
        position_title=position_title,
        inferred_category=inferred_category,
        min_amount=min_amount,
        max_amount=max_amount,
    )
    _sort(hits, sort)
    page = hits[offset : offset + limit]
    return SalarySearchResult(
        jurisdiction=spec.key,  # type: ignore[arg-type]
        fiscal_years=[f.fiscal_year for f in chosen],
        total_matches=len(hits),
        offset=offset,
        limit=limit,
        sort=sort,
        rows=[_row(table, i, include_names) for table, i in page],
        include_names=include_names,
        filters=_filters(
            name=name,
            position_title=position_title,
            inferred_category=inferred_category,
            min_amount=min_amount,
            max_amount=max_amount,
        ),
        dataset_url=spec.dataset_url,
        provenance=_provenance(
            spec,
            chosen,
            cached=catalogue_cached and tables_cached,
            schema="SalarySearchResult",
            lang=lang,
        ),
    )


# --- summarize -------------------------------------------------------------------------


def _group(
    amounts: list[float],
    lang: str,
    fiscal_year: int | None = None,
    category: str | None = None,
    band_from: int | None = None,
    band_width: int | None = None,
) -> SalaryGroup:
    start, end = period(fiscal_year) if fiscal_year is not None else (None, None)
    total = sum(amounts)
    return SalaryGroup(
        fiscal_year=fiscal_year,
        period_start=start,
        period_end=end,
        inferred_category=category,  # type: ignore[arg-type]
        category_label=categories.label(category, lang) if category is not None else None,
        band_from=band_from,
        band_to=band_from + band_width if band_from is not None and band_width else None,
        count=len(amounts),
        total=round(total, 2),
        median=statistics.median(amounts),
        mean=round(total / len(amounts), 2),
        min=min(amounts),
        max=max(amounts),
    )


async def summarize(
    jurisdiction: str = "bc",
    *,
    group_by: GroupBy = "fiscal_year",
    fiscal_year: int | None = None,
    fiscal_year_from: int | None = None,
    fiscal_year_to: int | None = None,
    position_title: str | None = None,
    inferred_category: str | None = None,
    min_amount: float | None = None,
    max_amount: float | None = None,
    band_width: int = constants.BAND_WIDTH_DEFAULT,
    lang: str = "en",
) -> SalarySummary:
    lang = normalize_lang(lang)
    spec = _jurisdiction(jurisdiction, lang)
    if not constants.BAND_WIDTH_MIN <= band_width <= constants.BAND_WIDTH_MAX:
        raise_localized(
            InvalidInput,
            f"band_width must be {constants.BAND_WIDTH_MIN:,} to {constants.BAND_WIDTH_MAX:,}.",
            f"band_width doit être entre {constants.BAND_WIDTH_MIN} et {constants.BAND_WIDTH_MAX}.",
            lang,
        )
    if inferred_category is not None and inferred_category not in categories.CATEGORIES:
        raise_localized(
            InvalidInput,
            f"Unknown inferred_category {inferred_category!r}.",
            f"inferred_category inconnue {inferred_category!r}.",
            lang,
        )
    _check_amounts(min_amount, max_amount, lang)
    files, catalogue_cached = await catalogue(spec, lang)
    chosen = select_years(files, fiscal_year, fiscal_year_from, fiscal_year_to, lang)
    tables, tables_cached = await load_years(spec, chosen, lang)

    by_year = group_by in ("fiscal_year", "fiscal_year_and_category", "fiscal_year_and_salary_band")
    by_category = group_by in ("inferred_category", "fiscal_year_and_category")
    by_band = group_by in ("salary_band", "fiscal_year_and_salary_band")
    buckets: dict[tuple[int | None, str | None, int | None], list[float]] = {}
    total_count = 0
    total_amount = 0.0
    unfiltered = (
        position_title is None
        and inferred_category is None
        and min_amount is None
        and max_amount is None
    )
    for table in tables:
        if unfiltered:
            rows: Sequence[int] = range(len(table))
        else:
            rows = [
                i
                for _, i in _matching(
                    [table],
                    position_title=position_title,
                    inferred_category=inferred_category,
                    min_amount=min_amount,
                    max_amount=max_amount,
                )
            ]
        for i in rows:
            amount = table.amounts[i]
            year = table.fiscal_year if by_year else None
            category = categories.CATEGORIES[table.categories[i]] if by_category else None
            # Bands start at multiples of band_width: 75,000 is in 70,000-80,000.
            band = int(amount // band_width) * band_width if by_band else None
            buckets.setdefault((year, category, band), []).append(amount)
            total_count += 1
            total_amount += amount

    groups = [
        _group(amounts, lang, year, category, band, band_width if by_band else None)
        for (year, category, band), amounts in buckets.items()
    ]
    if group_by == "inferred_category":
        groups.sort(key=lambda g: (-g.count, g.inferred_category or ""))
    elif group_by == "fiscal_year_and_category":
        groups.sort(key=lambda g: (g.fiscal_year or 0, -g.count, g.inferred_category or ""))
    else:  # by year, by band, or both: in order
        groups.sort(key=lambda g: (g.fiscal_year or 0, g.band_from or 0))

    method = pick(
        lang,
        f"Computed by MapleStats from every row of the {len(chosen)} published file(s): "
        "count, sum, median, mean, minimum and maximum of the amounts in each group "
        "(salary bands run from band_from up to, not including, band_to). "
        "Categories are inferred from position titles by MapleStats, not published.",
        f"Calculé par MapleStats à partir de toutes les lignes des {len(chosen)} fichiers "
        "publiés : nombre, somme, médiane, moyenne, minimum et maximum des montants de "
        "chaque groupe (une tranche va de band_from inclus à band_to exclu). Les catégories sont déduites des titres de poste par MapleStats, et "
        "non publiées.",
    )
    return SalarySummary(
        jurisdiction=spec.key,  # type: ignore[arg-type]
        group_by=group_by,
        fiscal_years=[f.fiscal_year for f in chosen],
        threshold=spec.threshold,
        groups=groups,
        total_count=total_count,
        total_amount=round(total_amount, 2),
        band_width=band_width if by_band else None,
        filters=_filters(
            position_title=position_title,
            inferred_category=inferred_category,
            min_amount=min_amount,
            max_amount=max_amount,
        ),
        dataset_url=spec.dataset_url,
        method=method,
        provenance=_provenance(
            spec,
            chosen,
            cached=catalogue_cached and tables_cached,
            schema="SalarySummary",
            lang=lang,
        ),
    )
