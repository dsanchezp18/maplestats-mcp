"""Provincial public-sector salary disclosures: list, search and summarize.

BC and Alberta: files are found through the jurisdiction's CKAN package_show
(never hard-coded resource URLs), downloaded once each through
shared/file_download (host allow-list, size cap, the portal's file bucket shared
with ckan_read_resource) and kept parsed, not as bytes, in the shared response
cache (parsers.YearTable, about 1 MB per BC year; Alberta's one file is 1.2 MB).
Search and summaries run over those tables in process: the catalogues have no
query API for these CSV files.

Ontario's yearly lists are too large for that (25 to 49 MB each), so ontario.py
asks the search service behind ontario.ca's own table instead; this module
hands every Ontario call to it.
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
from maplestats_mcp.shared.i18n import fr_number, normalize_lang, pick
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


def period_for(spec: Jurisdiction, year: int) -> tuple[date, date]:
    """The dates a disclosure year covers: BC's fiscal year, or a calendar year."""
    if spec.year_basis == "calendar":
        return date(year, 1, 1), date(year, 12, 31)
    return period(year)


def year_label(spec: Jurisdiction, year: int) -> str:
    """'FYE2025' for a BC fiscal year, '2025' for a calendar year."""
    return f"FYE{year}" if spec.year_basis == "fiscal_april_march" else str(year)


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


def single_file(package: dict[str, Any], spec: Jurisdiction) -> YearFile | None:
    """The one CSV of a package holding every year (Alberta), on an allowed host."""
    for resource in list_or_empty(package, "resources"):
        if not isinstance(resource, dict):
            continue
        url = str(resource.get("url") or "").strip()
        fmt = str(resource.get("format") or "").lower()
        if fmt == "csv" or url.lower().endswith(".csv"):
            return YearFile(
                fiscal_year=0,
                resource_id=str(resource.get("id") or ""),
                name=str(resource.get("name") or "").strip(),
                url=url,
                last_modified=resource.get("last_modified") or resource.get("created"),
                size=_size(resource.get("size")),
            )
    return None


async def single_catalogue(spec: Jurisdiction, lang: str) -> tuple[YearFile, bool]:
    portal = PORTALS[spec.portal]
    config = CkanConfig(
        source=f"ckan-{spec.portal}",
        base_url=spec.base_url,
        rate_limit_per_second=portal.rate_per_second,
        rate_limit_capacity=portal.rate_capacity,
        timeout=portal.timeout_seconds,
    )

    async def fetch() -> YearFile:
        package = await action(config, "package_show", {"id": spec.dataset_id}, lang=lang)
        found = single_file(package if isinstance(package, dict) else {}, spec)
        if found is None:
            raise_localized(
                UpstreamError,
                f"{spec.dataset_name}: the catalogue lists no CSV file.",
                f"{spec.dataset_name} : le catalogue ne liste aucun fichier CSV.",
                lang,
            )
        return found

    return await cached_fetch(
        f"salary_disclosure:{spec.key}:catalogue", constants.CATALOGUE_TTL, fetch
    )


async def load_single(
    spec: Jurisdiction, lang: str
) -> tuple[list[YearFile], dict[int, parsers.YearTable], bool]:
    """Alberta's one file, parsed into a table per year, and a YearFile per year."""
    entry, catalogue_cached = await single_catalogue(spec, lang)
    cache_key = f"salary_disclosure:{spec.key}:all:{entry.key}"

    async def fetch() -> dict[int, parsers.YearTable]:
        _check_host(spec, entry, lang)
        downloaded = await file_download.download(
            entry.url,
            allow_host=lambda host: host in spec.file_hosts,
            limiter_for=lambda _host: _file_limiter(spec),
            max_bytes=constants.FILE_MAX_BYTES,
            context=f"salary_disclosure:{spec.key}",
            timeout=constants.FILE_TIMEOUT_SECONDS,
        )
        try:
            tables = await run_parse(parsers.parse_ab, downloaded.body)
        except parsers.LayoutError as exc:
            raise_localized(
                UpstreamError,
                f"{spec.key} ({entry.url}) is not laid out as a salary disclosure: {exc}.",
                f"{spec.key} ({entry.url}) n'a pas la forme d'une divulgation de salaires : {exc}.",
                lang,
            )
        for year, table in tables.items():
            _ROW_COUNTS[f"salary_disclosure:{spec.key}:{year}:{entry.key}"] = len(table)
        return tables

    tables, tables_cached = await cached_fetch(cache_key, constants.YEAR_TTL, fetch)
    files = [
        YearFile(
            fiscal_year=year,
            resource_id=entry.resource_id,
            name=entry.name,
            url=entry.url,
            last_modified=entry.last_modified,
            size=entry.size,
        )
        for year in sorted(tables)
    ]
    return files, tables, catalogue_cached and tables_cached


def _check_host(spec: Jurisdiction, entry: YearFile, lang: str) -> None:
    host = urlparse(entry.url).hostname or ""
    if not entry.url.startswith("https://") or host not in spec.file_hosts:
        # The catalogue chose the link, so this is the publisher's change, not bad input.
        label = year_label(spec, entry.fiscal_year) if entry.fiscal_year else ""
        raise_localized(
            UpstreamError,
            f"{spec.key} {label}: the catalogue links the file on {host}, "
            f"not on {', '.join(spec.file_hosts)}; open {entry.url} in a browser.",
            f"{spec.key} {label} : le catalogue place le fichier sur "
            f"{host}, pas sur {', '.join(spec.file_hosts)} ; ouvrez {entry.url} dans un "
            "navigateur.",
            lang,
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
        _check_host(spec, entry, lang)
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
    spec: Jurisdiction | None = None,
) -> list[YearFile]:
    """The files for the years asked (every year when none is given)."""
    first, last = files[0].fiscal_year, files[-1].fiscal_year
    calendar = spec is not None and spec.year_basis == "calendar"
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
        if value is not None and not 1900 <= value <= 2200 and calendar:
            raise_localized(
                InvalidInput,
                f"Year {value} is not a year: give a calendar year, e.g. {last}.",
                f"{value} n'est pas une année : donnez une année civile, p. ex. {last}.",
                lang,
            )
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
    if not chosen and calendar:
        raise_localized(
            NotFound,
            f"No list for {low}-{high}; published years are {first} to {last}.",
            f"aucune liste pour {low}-{high} ; les années publiées vont de {first} à {last}.",
            lang,
        )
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


def _money_fr(value: int) -> str:
    return f"{value:,}".replace(",", " ")


def caveats(spec: Jurisdiction, lang: str) -> list[str]:
    threshold = f"{spec.threshold:,}"
    threshold_fr = _money_fr(spec.threshold)
    notes: list[str] = []
    if spec.thresholds:
        stated = ", ".join(f"{year} ${value:,}" for year, value in spec.thresholds)
        stated_fr = ", ".join(f"{year} : {_money_fr(value)} $" for year, value in spec.thresholds)
        notes.append(
            pick(
                lang,
                f"{spec.name_en} sets its threshold each year (base salary at or above it, or "
                f"a signed severance, puts a person on the list): {stated}; none stated for "
                "earlier years. A change in the number listed mixes pay, staffing and the "
                "threshold's own move.",
                f"L'{spec.name_fr} fixe son seuil chaque année (un salaire de base égal ou "
                f"supérieur, ou une indemnité de départ signée, inscrit la personne) : "
                f"{stated_fr} ; aucun seuil publié pour les années antérieures. L'évolution du "
                "nombre de personnes listées mêle salaires, effectifs et le seuil lui-même.",
            )
        )
    else:
        notes.append(
            pick(
                lang,
                f"The ${threshold} listing threshold is fixed in nominal dollars and has never "
                "been indexed: part of the rise in the number listed over the years is pay "
                "growth carrying more people over a fixed bar, not more staff. Adjust with a "
                "consumer price index before comparing years (wds_ tools, table 18-10-0005-01 "
                "for annual CPI by province).",
                f"Le seuil de {threshold_fr} $ est fixé en dollars courants et n'a jamais été "
                "indexé : une partie de la hausse du nombre de personnes listées tient à la "
                "croissance des salaires qui fait franchir un seuil fixe, pas à plus "
                "d'effectifs. Ajustez avec un indice des prix à la consommation avant de "
                "comparer les années (outils wds_, tableau 18-10-0005-01 pour l'IPC annuel par "
                "province).",
            )
        )
    if spec.backend != "search_api":
        notes.append(
            pick(
                lang,
                "inferred_category is MapleStats' own grouping from keywords in the position "
                "title (ordered rules, first match wins), not a classification the government "
                "publishes; titles are free text and often abbreviated, and about 8% of BC's "
                "titled rows match no rule ('Uncategorized').",
                "inferred_category est un regroupement fait par MapleStats à partir de mots du "
                "titre de poste (règles ordonnées, la première qui s'applique l'emporte), pas "
                "une classification publiée par le gouvernement ; les titres sont libres et "
                "souvent abrégés, et environ 8 % des lignes avec titre de la C.-B. ne "
                "correspondent à aucune règle (« Uncategorized »).",
            )
        )
    if spec.key == "bc":
        notes.append(
            pick(
                lang,
                "The files have no ministry or department field, and no person identifier: "
                "one name can be two people, and a person's name can be written differently "
                "from year to year.",
                "Les fichiers n'ont aucun champ de ministère ou d'organisme, ni d'identifiant "
                "de personne : un même nom peut désigner deux personnes, et le nom d'une "
                "personne peut s'écrire autrement d'une année à l'autre.",
            )
        )
        notes.append(
            pick(
                lang,
                "A fiscal year FYE N runs April 1, N-1 to March 31, N. Amounts are gross "
                "salary paid in that year as published, in nominal dollars; anyone paid less "
                "than the threshold is not listed, so these are not total payroll or headcount.",
                "Un exercice FYE N va du 1er avril N-1 au 31 mars N. Les montants sont le "
                "salaire brut versé pendant l'exercice, tel que publié, en dollars courants ; "
                "les personnes payées sous le seuil ne sont pas listées : ce n'est ni la masse "
                "salariale ni l'effectif total.",
            )
        )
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
    elif spec.key == "ab":
        notes.append(
            pick(
                lang,
                "Alberta's open file has no names (its table on alberta.ca shows them): rows "
                "carry ministry, position title and class, base salary, cash plus non-cash "
                "benefits and severance, by calendar year. The amount is the base salary; a "
                "person listed for a signed severance can have a base salary far below the "
                "threshold.",
                "Le fichier ouvert de l'Alberta n'a pas de noms (son tableau sur alberta.ca "
                "les montre) : les lignes donnent le ministère, le titre et la classe du "
                "poste, le salaire de base, les avantages en espèces et autres, et "
                "l'indemnité de départ, par année civile. Le montant est le salaire de base ; "
                "une personne listée pour une indemnité de départ signée peut avoir un "
                "salaire de base bien sous le seuil.",
            )
        )
        notes.append(
            pick(
                lang,
                "Alberta's list covers the Government of Alberta's own employees (ministries, "
                "deputy ministers, political staff). Agencies, boards, commissions, Alberta "
                "Health Services and post-secondary institutions disclose separately under the "
                "Public Sector Compensation Transparency Act, not included here.",
                "La liste de l'Alberta couvre les employés du gouvernement de l'Alberta "
                "(ministères, sous-ministres, personnel politique). Les organismes, conseils, "
                "commissions, Alberta Health Services et les établissements postsecondaires "
                "divulguent à part en vertu de la Public Sector Compensation Transparency Act, "
                "absents ici.",
            )
        )
    elif spec.key == "on":
        notes.append(
            pick(
                lang,
                "Ontario lists everyone paid $100,000 or more in the calendar year by a public "
                "sector employer under the Public Sector Salary Disclosure Act: ministries, "
                "Crown agencies, hospitals, school boards, universities, colleges, "
                "municipalities, Ontario Power Generation and others. Salary paid includes "
                "overtime, retroactive pay and severance; taxable benefits are separate. Rows "
                "come from the search service behind ontario.ca's own table, years 2021 "
                "onward; 1996-2020 are CSV files on data.ontario.ca, not queried here.",
                "L'Ontario liste toute personne payée 100 000 $ ou plus dans l'année civile "
                "par un employeur du secteur public en vertu de la Loi sur la divulgation des "
                "traitements dans le secteur public : ministères, organismes de la Couronne, "
                "hôpitaux, conseils scolaires, universités, collèges, municipalités, Ontario "
                "Power Generation et autres. Le traitement versé comprend les heures "
                "supplémentaires, la paie rétroactive et les indemnités de départ ; les "
                "avantages imposables sont à part. Les lignes viennent du service de recherche "
                "du tableau d'ontario.ca, années 2021 et suivantes ; 1996-2020 sont des "
                "fichiers CSV sur data.ontario.ca, non interrogés ici.",
            )
        )
        notes.append(
            pick(
                lang,
                "Names are as each employer reported them and there is no person identifier: "
                "one name can be two people, and one person can appear under two employers.",
                "Les noms sont tels que chaque employeur les a déclarés, sans identifiant de "
                "personne : un nom peut désigner deux personnes, et une personne peut figurer "
                "sous deux employeurs.",
            )
        )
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
    return notes


def as_of(files: Sequence[YearFile]) -> datetime | None:
    stamps = [parse_dt(f.last_modified) for f in files if f.last_modified]
    stamps = [s if s.tzinfo else s.replace(tzinfo=UTC) for s in stamps if s is not None]
    return max(stamps) if stamps else None


def coverage(spec: Jurisdiction, years: Sequence[int], lang: str) -> str:
    first, last = years[0], years[-1]
    name = spec.name_fr if lang == "fr" else spec.name_en
    bar = spec.threshold_for(last)
    if spec.year_basis == "calendar" and bar is None:
        return pick(
            lang,
            f"{name}, calendar years {first} to {last}; people paid at or above the threshold "
            f"the publisher set (it does not state the {last} one).",
            f"{name}, années civiles {first} à {last} ; personnes payées au moins le seuil fixé "
            f"par l'éditeur (celui de {last} n'est pas publié).",
        )
    if spec.year_basis == "calendar" and bar is not None:
        return pick(
            lang,
            f"{name}, calendar years {first} to {last}; people paid ${bar:,} or more "
            f"(the {last} threshold).",
            f"{name}, années civiles {first} à {last} ; personnes payées {_money_fr(bar)} $ "
            f"ou plus (seuil de {last}).",
        )
    start, _ = period(first)
    _, end = period(last)
    return pick(
        lang,
        f"{name}, FYE{first} to FYE{last} (April {start.year} to March {end.year}); "
        f"employees paid ${spec.threshold:,} or more.",
        f"{name}, FYE{first} à FYE{last} (avril {start.year} à mars {end.year}) ; "
        f"employés payés {_money_fr(spec.threshold)} $ ou plus.",
    )


def package_url(spec: Jurisdiction) -> str:
    if spec.backend == "search_api":
        return spec.files_index_url or spec.dataset_url
    return _package_url(spec)


def provenance_for(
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
        url=url or (files[0].url if len(files) == 1 else package_url(spec)),
        cached=cached,
        schema_name=f"salary_disclosure.{schema}",
        as_of=as_of(files),
        freshness=spec.freshness_fr if lang == "fr" else spec.freshness_en,
        coverage=coverage(spec, [f.fiscal_year for f in files], lang),
        licence=spec.licence,
        lang=lang,
    )
    provenance.caveats = caveats(spec, lang)
    return provenance


def filters_of(**values: str | float | None) -> dict[str, str | int | float]:
    return {key: value for key, value in values.items() if value is not None and value != ""}


def fields_of(spec: Jurisdiction) -> list[str]:
    if spec.key == "ab":
        return [
            "fiscal_year",
            "employer",
            "position_title",
            "position_class",
            "amount",
            "benefits",
            "severance",
        ]
    if spec.key == "on":
        return ["fiscal_year", "sector", "name", "employer", "position_title", "amount", "benefits"]
    return ["fiscal_year", "name", "position_title", "amount"]


def entry_for(spec: Jurisdiction, years: list[DisclosureYear], lang: str) -> JurisdictionDisclosure:
    return JurisdictionDisclosure(
        jurisdiction=spec.key,  # type: ignore[arg-type]
        name=spec.name_fr if lang == "fr" else spec.name_en,
        publisher=spec.publisher_fr if lang == "fr" else spec.publisher_en,
        dataset_title=spec.title_fr if lang == "fr" else spec.title_en,
        dataset_url=spec.dataset_url,
        threshold=spec.threshold,
        first_fiscal_year=years[0].fiscal_year,
        latest_fiscal_year=years[-1].fiscal_year,
        year_basis=spec.year_basis,
        has_names=spec.has_names,
        sectors=[label for label, _ in spec.sectors],
        fields=fields_of(spec),
        licence=spec.licence,
        years=years,
    )


# --- list ------------------------------------------------------------------------------


async def _year_files(spec: Jurisdiction, lang: str) -> tuple[list[YearFile], bool]:
    if spec.backend == "single_file":
        files, _, cached = await load_single(spec, lang)
        return files, cached
    return await catalogue(spec, lang)


async def list_disclosures(
    jurisdiction: str | None = None, *, lang: str = "en"
) -> SalaryDisclosureList:
    from maplestats_mcp.modules.salary_disclosure import ontario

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
        if spec.backend == "search_api":
            files, cached = await ontario.year_files(spec, lang)
            counts, counts_cached = await ontario.row_counts(spec, files, lang)
            cached = cached and counts_cached
        else:
            files, cached = await _year_files(spec, lang)
            counts = {}
            for f in files:
                key = f"salary_disclosure:{spec.key}:{f.fiscal_year}:{f.key}"
                if key in _ROW_COUNTS:
                    counts[f.fiscal_year] = _ROW_COUNTS[key]
        all_cached = all_cached and cached
        last_files = files
        years = []
        for f in files:
            start, end = period_for(spec, f.fiscal_year)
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
                    row_count=counts.get(f.fiscal_year),
                    threshold=spec.threshold_for(f.fiscal_year) if spec.thresholds else None,
                )
            )
        entries.append(entry_for(spec, years, lang))
    spec = specs[-1]
    return SalaryDisclosureList(
        jurisdictions=entries,
        inferred_categories=list(categories.CATEGORIES),
        provenance=provenance_for(
            spec,
            last_files,
            cached=all_cached,
            schema="SalaryDisclosureList",
            lang=lang,
            url=package_url(spec),
        ),
    )


# --- search ----------------------------------------------------------------------------


def _words(text: str | None) -> list[str]:
    return [w.casefold() for w in _WORD.findall(text or "")]


def check_amounts(min_amount: float | None, max_amount: float | None, lang: str) -> None:
    if min_amount is not None and max_amount is not None and min_amount > max_amount:
        raise_localized(
            InvalidInput,
            f"min_amount {min_amount:,.0f} is after max_amount {max_amount:,.0f}.",
            f"min_amount {fr_number(min_amount)} est après max_amount {fr_number(max_amount)}.",
            lang,
        )


def check_paging(limit: int, offset: int, lang: str) -> None:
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


def check_category(inferred_category: str | None, lang: str) -> None:
    if inferred_category is not None and inferred_category not in categories.CATEGORIES:
        raise_localized(
            InvalidInput,
            f"Unknown inferred_category {inferred_category!r}.",
            f"inferred_category inconnue {inferred_category!r}.",
            lang,
        )


def _refuse_employer(spec: Jurisdiction, lang: str) -> None:
    raise_localized(
        InvalidInput,
        f"{spec.name_en}'s files have no employer or ministry field: leave out employer and "
        "the sector groupings, or use 'ab' or 'on'.",
        f"les fichiers de la {spec.name_fr} n'ont pas de champ d'employeur ou de ministère : "
        "omettez employer et les regroupements par secteur, ou utilisez 'ab' ou 'on'.",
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
    employer: str | None = None,
) -> list[tuple[parsers.YearTable, int]]:
    """(table, row index) of every row passing every filter, in file order."""
    name_words = _words(name)
    title_words = _words(position_title)
    employer_words = _words(employer)
    category_index = (
        categories.CATEGORIES.index(inferred_category) if inferred_category is not None else None
    )
    out: list[tuple[parsers.YearTable, int]] = []
    for table in tables:
        amounts = table.amounts
        lowered: dict[str, str] = {}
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
                low = lowered.get(title)
                if low is None:
                    low = lowered[title] = title.casefold()
                if not all(w in low for w in title_words):
                    continue
            if employer_words:
                where = table.employers[i] if table.employers is not None else ""
                low = lowered.get(where)
                if low is None:
                    low = lowered[where] = where.casefold()
                if not all(w in low for w in employer_words):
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
        name=parsers.display_name(table.names[i]) if include_names and table.has_names else None,
        position_title=table.titles[i],
        inferred_category=categories.CATEGORIES[table.categories[i]],  # type: ignore[arg-type]
        amount=table.amounts[i],
        employer=table.employers[i] if table.employers is not None else None,
        position_class=table.classes[i] if table.classes is not None else None,
        benefits=table.benefits[i] if table.benefits is not None else None,
        severance=table.severance[i] if table.severance is not None else None,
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


async def _tables(
    spec: Jurisdiction,
    fiscal_year: int | None,
    fiscal_year_from: int | None,
    fiscal_year_to: int | None,
    lang: str,
) -> tuple[list[YearFile], list[parsers.YearTable], bool]:
    """The years asked, their parsed tables, and whether every read was cached."""
    if spec.backend == "single_file":
        files, by_year, cached = await load_single(spec, lang)
        chosen = select_years(files, fiscal_year, fiscal_year_from, fiscal_year_to, lang, spec)
        return chosen, [by_year[f.fiscal_year] for f in chosen], cached
    files, catalogue_cached = await catalogue(spec, lang)
    chosen = select_years(files, fiscal_year, fiscal_year_from, fiscal_year_to, lang, spec)
    tables, tables_cached = await load_years(spec, chosen, lang)
    return chosen, tables, catalogue_cached and tables_cached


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
    employer: str | None = None,
    lang: str = "en",
) -> SalarySearchResult:
    from maplestats_mcp.modules.salary_disclosure import ontario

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
    if not spec.has_names and (name or sort == "name"):
        raise_localized(
            InvalidInput,
            f"{spec.name_en}'s published file has no names: leave out name and sort='name'.",
            f"le fichier publié de l'{spec.name_fr} n'a pas de noms : omettez name et sort='name'.",
            lang,
        )
    check_paging(limit, offset, lang)
    check_category(inferred_category, lang)
    check_amounts(min_amount, max_amount, lang)
    if spec.backend == "search_api":
        return await ontario.search(
            spec,
            fiscal_year=fiscal_year,
            fiscal_year_from=fiscal_year_from,
            fiscal_year_to=fiscal_year_to,
            name=name,
            position_title=position_title,
            inferred_category=inferred_category,
            min_amount=min_amount,
            max_amount=max_amount,
            sort=sort,
            limit=limit,
            offset=offset,
            include_names=include_names,
            employer=employer,
            lang=lang,
        )
    if employer and spec.key == "bc":
        _refuse_employer(spec, lang)
    chosen, tables, cached = await _tables(
        spec, fiscal_year, fiscal_year_from, fiscal_year_to, lang
    )
    hits = _matching(
        tables,
        name=name,
        position_title=position_title,
        inferred_category=inferred_category,
        min_amount=min_amount,
        max_amount=max_amount,
        employer=employer,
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
        include_names=include_names and spec.has_names,
        filters=filters_of(
            name=name,
            position_title=position_title,
            inferred_category=inferred_category,
            min_amount=min_amount,
            max_amount=max_amount,
            employer=employer,
        ),
        dataset_url=spec.dataset_url,
        provenance=provenance_for(
            spec, chosen, cached=cached, schema="SalarySearchResult", lang=lang
        ),
    )


# --- summarize -------------------------------------------------------------------------


def make_group(
    spec: Jurisdiction,
    lang: str,
    *,
    count: int,
    total: float,
    median: float,
    low: float,
    high: float,
    fiscal_year: int | None = None,
    category: str | None = None,
    band_from: int | None = None,
    band_width: int | None = None,
    sector: str | None = None,
) -> SalaryGroup:
    start, end = period_for(spec, fiscal_year) if fiscal_year is not None else (None, None)
    return SalaryGroup(
        fiscal_year=fiscal_year,
        period_start=start,
        period_end=end,
        inferred_category=category,  # type: ignore[arg-type]
        category_label=categories.label(category, lang) if category is not None else None,
        band_from=band_from,
        band_to=band_from + band_width if band_from is not None and band_width else None,
        sector=sector,
        count=count,
        total=round(total, 2),
        median=round(median, 2),
        mean=round(total / count, 2) if count else 0.0,
        min=low,
        max=high,
    )


def sort_groups(groups: list[SalaryGroup], group_by: str) -> None:
    if group_by == "inferred_category":
        groups.sort(key=lambda g: (-g.count, g.inferred_category or ""))
    elif group_by == "fiscal_year_and_category":
        groups.sort(key=lambda g: (g.fiscal_year or 0, -g.count, g.inferred_category or ""))
    elif group_by == "sector":
        groups.sort(key=lambda g: (-g.count, g.sector or ""))
    elif group_by == "fiscal_year_and_sector":
        groups.sort(key=lambda g: (g.fiscal_year or 0, -g.count, g.sector or ""))
    else:  # by year, by band, or both: in order
        groups.sort(key=lambda g: (g.fiscal_year or 0, g.band_from or 0))


def check_band_width(band_width: int, lang: str) -> None:
    if not constants.BAND_WIDTH_MIN <= band_width <= constants.BAND_WIDTH_MAX:
        raise_localized(
            InvalidInput,
            f"band_width must be {constants.BAND_WIDTH_MIN:,} to {constants.BAND_WIDTH_MAX:,}.",
            f"band_width doit être entre {constants.BAND_WIDTH_MIN} et {constants.BAND_WIDTH_MAX}.",
            lang,
        )


def summary_threshold(spec: Jurisdiction, years: Sequence[int]) -> int | None:
    """The last year's own threshold; until 2026-12-25 Alberta's 2020 carried 2025's."""
    return spec.threshold_for(years[-1])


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
    employer: str | None = None,
    lang: str = "en",
) -> SalarySummary:
    from maplestats_mcp.modules.salary_disclosure import ontario

    lang = normalize_lang(lang)
    spec = _jurisdiction(jurisdiction, lang)
    check_band_width(band_width, lang)
    check_category(inferred_category, lang)
    check_amounts(min_amount, max_amount, lang)
    if spec.backend == "search_api":
        return await ontario.summarize(
            spec,
            group_by=group_by,
            fiscal_year=fiscal_year,
            fiscal_year_from=fiscal_year_from,
            fiscal_year_to=fiscal_year_to,
            position_title=position_title,
            inferred_category=inferred_category,
            min_amount=min_amount,
            max_amount=max_amount,
            band_width=band_width,
            employer=employer,
            lang=lang,
        )
    by_sector = group_by in ("sector", "fiscal_year_and_sector")
    if spec.key == "bc" and (employer or by_sector):
        _refuse_employer(spec, lang)
    chosen, tables, cached = await _tables(
        spec, fiscal_year, fiscal_year_from, fiscal_year_to, lang
    )

    by_year = group_by in (
        "fiscal_year",
        "fiscal_year_and_category",
        "fiscal_year_and_salary_band",
        "fiscal_year_and_sector",
    )
    by_category = group_by in ("inferred_category", "fiscal_year_and_category")
    by_band = group_by in ("salary_band", "fiscal_year_and_salary_band")
    buckets: dict[tuple[int | None, str | None, int | None, str | None], list[float]] = {}
    total_count = 0
    total_amount = 0.0
    unfiltered = (
        position_title is None
        and inferred_category is None
        and min_amount is None
        and max_amount is None
        and not employer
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
                    employer=employer,
                )
            ]
        for i in rows:
            amount = table.amounts[i]
            year = table.fiscal_year if by_year else None
            category = categories.CATEGORIES[table.categories[i]] if by_category else None
            # Bands start at multiples of band_width: 75,000 is in 70,000-80,000.
            band = int(amount // band_width) * band_width if by_band else None
            # Alberta's "sector" is its ministry, the only grouping of employers it has.
            sector = table.employers[i] if by_sector and table.employers is not None else None
            buckets.setdefault((year, category, band, sector), []).append(amount)
            total_count += 1
            total_amount += amount

    groups = [
        make_group(
            spec,
            lang,
            count=len(amounts),
            total=sum(amounts),
            median=statistics.median(amounts),
            low=min(amounts),
            high=max(amounts),
            fiscal_year=year,
            category=category,
            band_from=band,
            band_width=band_width if by_band else None,
            sector=sector,
        )
        for (year, category, band, sector), amounts in buckets.items()
    ]
    sort_groups(groups, group_by)

    method = pick(
        lang,
        f"Computed by MapleStats from every row of the {len(chosen)} published year(s): "
        "count, sum, median, mean, minimum and maximum of the amounts in each group "
        "(salary bands run from band_from up to, not including, band_to). "
        "Categories are inferred from position titles by MapleStats, not published.",
        f"Calculé par MapleStats à partir de toutes les lignes des {len(chosen)} années "
        "publiées : nombre, somme, médiane, moyenne, minimum et maximum des montants de "
        "chaque groupe (une tranche va de band_from inclus à band_to exclu). Les catégories "
        "sont déduites des titres de poste par MapleStats, et non publiées.",
    )
    years = [f.fiscal_year for f in chosen]
    return SalarySummary(
        jurisdiction=spec.key,  # type: ignore[arg-type]
        group_by=group_by,
        fiscal_years=years,
        threshold=summary_threshold(spec, years),
        groups=groups,
        total_count=total_count,
        total_amount=round(total_amount, 2),
        band_width=band_width if by_band else None,
        filters=filters_of(
            position_title=position_title,
            inferred_category=inferred_category,
            min_amount=min_amount,
            max_amount=max_amount,
            employer=employer,
        ),
        dataset_url=spec.dataset_url,
        method=method,
        provenance=provenance_for(spec, chosen, cached=cached, schema="SalarySummary", lang=lang),
    )
