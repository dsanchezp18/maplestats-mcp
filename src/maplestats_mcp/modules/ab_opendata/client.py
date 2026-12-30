"""Open Alberta files: dataset discovery through CKAN and file reading.

Discovery calls the portal's CKAN Action API (`package_search`,
`package_show`) through the shared CKAN helper; a file is read only when
its dataset lists it, so the tool never fetches arbitrary URLs. API calls
and downloads share one bucket of one request per 10 seconds. Sheet and
CSV parsing lives in tables.py.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any, Literal, NoReturn
from urllib.parse import unquote, urlparse

from maplestats_mcp.modules.ab_opendata import budget_sheets, constants
from maplestats_mcp.modules.ab_opendata.schemas import (
    ActivityIndex,
    ActivityIndexPoint,
    BudgetPart,
    BudgetRow,
    BudgetSheet,
    BudgetTable,
    DatasetDetail,
    DatasetEntry,
    DatasetList,
    OrganizationCount,
    OrganizationList,
    PopulationProjection,
    ProjectionRow,
    ProjectionSummary,
    ProjectionSummaryRow,
    ResourceEntry,
    ResourceRows,
    ResourceStructure,
    SheetInfo,
)
from maplestats_mcp.shared import file_download
from maplestats_mcp.shared import file_tables as tables
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.ckan import CkanConfig, action, excerpt
from maplestats_mcp.shared.envelope import make_provenance, raise_localized
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError
from maplestats_mcp.shared.executor import run_parse
from maplestats_mcp.shared.i18n import french_spacing, pick
from maplestats_mcp.shared.json_utils import list_or_empty
from maplestats_mcp.shared.licences import OGL_ALBERTA
from maplestats_mcp.shared.models import Provenance
from maplestats_mcp.shared.rate_limiter import get_limiter

Lang = Literal["en", "fr"]
FormatName = Literal["xlsx", "xls", "csv"]
SortName = Literal["relevance", "modified", "title"]

_CONFIG = CkanConfig(
    source=constants.RATE_LIMIT_SOURCE,
    base_url=constants.API_BASE,
    rate_limit_per_second=constants.RATE_LIMIT_PER_SECOND,
    rate_limit_capacity=constants.RATE_LIMIT_CAPACITY,
    timeout=60.0,
)
_LIMITER = get_limiter(
    constants.RATE_LIMIT_SOURCE,
    rate=constants.RATE_LIMIT_PER_SECOND,
    capacity=constants.RATE_LIMIT_CAPACITY,
)
_DOWNLOAD = re.compile(constants.DOWNLOAD_PATH_PATTERN)
_SLUG = re.compile(r"^[a-z0-9_-]+$")
_DATASET_NAME = re.compile(r"^[a-z0-9_-]{2,100}$")

LICENCE_NOTE = {
    "en": "Almost every Open Alberta dataset is under the Open Government Licence - Alberta: "
    "a worldwide, royalty-free, perpetual, non-exclusive licence to use the information, "
    "including for commercial purposes, with the attribution 'Contains information "
    "licensed under the Open Government Licence – Alberta.' A dataset whose ogl_alberta "
    "is false is under other terms: its own licence, or by default the alberta.ca terms "
    "of use (non-commercial); check licence_note before reusing it.",
    "fr": "Presque tous les jeux de données d'Open Alberta relèvent de la Licence du "
    "gouvernement ouvert – Alberta : licence mondiale, libre de redevances, perpétuelle et "
    "non exclusive d'utilisation de l'information, y compris à des fins commerciales, avec "
    "la mention « Contains information licensed under the Open Government Licence – "
    "Alberta. » Un jeu dont ogl_alberta est faux relève d'autres conditions : sa propre "
    "licence ou, par défaut, les conditions d'utilisation d'alberta.ca (usage non "
    "commercial) ; lire licence_note avant toute réutilisation.",
}
OTHER_LICENCE_NOTE = {
    "en": "NOT under the Open Government Licence - Alberta (licence: {licence}). Other terms "
    "apply: the dataset's own licence or, by default, the alberta.ca terms of use, which "
    "are non-commercial. Do not assume commercial reuse is allowed; check {url}.",
    "fr": "N'est PAS sous la Licence du gouvernement ouvert – Alberta (licence : {licence}). "
    "D'autres conditions s'appliquent : la licence propre au jeu ou, par défaut, les "
    "conditions d'utilisation d'alberta.ca, qui sont non commerciales. Ne supposez pas que "
    "la réutilisation commerciale est permise ; vérifiez {url}.",
}
NO_LICENCE = {"en": "none stated", "fr": "aucune indiquée"}
# French notes get their no-break spaces once, here.
LICENCE_NOTE["fr"] = french_spacing(LICENCE_NOTE["fr"])
OTHER_LICENCE_NOTE["fr"] = french_spacing(OTHER_LICENCE_NOTE["fr"])


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    # Titles carry U+FFFD where an en dash was lost upstream; notes carry literal &nbsp;.
    text = str(value).replace("�", "").replace("&nbsp;", " ").replace("\xa0", " ")
    text = " ".join(text.split())
    return None if text in ("", "null") else text


def _first(value: Any) -> str | None:
    if isinstance(value, list):
        return _clean(value[0]) if value else None
    return _clean(value)


def parse_download_url(url: str, lang: str = "en") -> tuple[str, str]:
    """(dataset id, resource id) of an open.alberta.ca download link, or InvalidInput."""
    parsed = urlparse(url)
    match = _DOWNLOAD.match(parsed.path)
    if parsed.scheme != "https" or parsed.hostname != constants.DOMAIN or match is None:
        raise_localized(
            InvalidInput,
            f"ab_opendata: url must be an https download link on {constants.DOMAIN} "
            "(/dataset/<id>/resource/<id>/download/<file>); see ab_opendata_search_datasets.",
            f"ab_opendata : url doit être un lien de téléchargement https sur {constants.DOMAIN} "
            "(/dataset/<id>/resource/<id>/download/<fichier>) ; voir "
            "ab_opendata_search_datasets.",
            lang,
        )
    assert match is not None
    return match["dataset"], match["resource"]


def _readable(url: str, fmt: str | None) -> bool:
    parsed = urlparse(url)
    return (
        (fmt or "").lower() in constants.FORMATS
        and parsed.scheme == "https"
        and parsed.hostname == constants.DOMAIN
        and _DOWNLOAD.match(parsed.path) is not None
    )


def _resource(raw: dict[str, Any]) -> ResourceEntry:
    url = str(raw.get("url") or "")
    size = raw.get("size")
    fmt = _clean(raw.get("format"))
    return ResourceEntry(
        id=str(raw.get("id") or ""),
        name=_clean(raw.get("name")) or unquote(url.rsplit("/", 1)[-1]),
        format=fmt,
        size_bytes=int(size) if isinstance(size, int | float) and size else None,
        modified=_clean(raw.get("last_modified") or raw.get("metadata_modified")),
        url=url,
        readable=_readable(url, fmt),
        description=excerpt(_clean(raw.get("description")) or "", 200) or None,
    )


def parse_dataset(package: dict[str, Any], lang: Lang = "en") -> DatasetEntry:
    name = str(package.get("name") or package.get("id") or "")
    organization = package.get("organization") or {}
    licence_id = _clean(package.get("license_id"))
    ogl = licence_id == constants.OGL_LICENCE_ID
    licence = _clean(package.get("license_title"))
    url = constants.DATASET_URL.format(name=name)
    resources = [_resource(r) for r in list_or_empty(package, "resources")]
    resources.sort(key=lambda r: not r.readable)
    other = sorted({(r.format or "unknown").lower() for r in resources if not r.readable})
    return DatasetEntry(
        name=name,
        title=_clean(package.get("title")) or name,
        dataset_url=url,
        organization=_clean(organization.get("name")),
        organization_title=_clean(organization.get("title")),
        licence_id=licence_id,
        licence=licence,
        licence_url=_clean(package.get("license_url")),
        ogl_alberta=ogl,
        licence_note=None
        if ogl
        else OTHER_LICENCE_NOTE[lang].format(
            licence=licence or licence_id or NO_LICENCE[lang], url=url
        ),
        date_modified=_clean(package.get("date_modified"))
        or (_clean(package.get("metadata_modified")) or "")[:10]
        or None,
        update_frequency=_clean(package.get("updatefrequency")),
        time_coverage_from=_clean(package.get("time_coverage_from")),
        time_coverage_to=_clean(package.get("time_coverage_to")),
        topics=[t for t in (_clean(x) for x in list_or_empty(package, "topic")) if t],
        summary=excerpt(_clean(package.get("notes")) or "", constants.NOTES_EXCERPT_CHARS) or None,
        resources=resources,
        other_formats=other,
    )


async def _api(method: str, params: dict[str, Any]) -> tuple[Any, bool]:
    key = f"ab_opendata:{method}:{json.dumps(params, sort_keys=True)}"

    async def fetch() -> Any:
        return await action(_CONFIG, method, params=params)

    return await cached_fetch(key, constants.CACHE_TTL_API_SECONDS, fetch)


def _format_filter(fmt: str | None, lang: str = "en") -> str:
    if fmt is None:
        return "(res_format:XLSX OR res_format:XLS OR res_format:CSV)"
    if fmt not in constants.FORMATS:
        raise_localized(
            InvalidInput,
            f"ab_opendata: format must be one of {list(constants.FORMATS)}.",
            f"ab_opendata : format doit valoir l'une des valeurs {list(constants.FORMATS)}.",
            lang,
        )
    return f"res_format:{fmt.upper()}"


def _facet_organizations(result: Any) -> list[OrganizationCount]:
    facets = (result.get("search_facets") or {}).get("organization") or {}
    return [
        OrganizationCount(
            name=str(i.get("name")),
            title=_clean(i.get("display_name")) or str(i.get("name")),
            datasets=int(i.get("count") or 0),
        )
        for i in list_or_empty(facets, "items")
    ]


async def _search(
    query: str | None,
    organization: str | None,
    fmt: str | None,
    ogl_only: bool,
    sort: str,
    rows: int,
    start: int,
    lang: str = "en",
) -> tuple[Any, bool]:
    filters = ["type:opendata", _format_filter(fmt, lang)]
    if organization:
        slug = organization.strip().lower()
        if not _SLUG.match(slug):
            raise_localized(
                InvalidInput,
                "ab_opendata: organization is a slug such as 'health' or "
                "'treasuryboardandfinance' (see ab_opendata_list_organizations).",
                "ab_opendata : organization est un identifiant comme « health » ou "
                "« treasuryboardandfinance » (voir ab_opendata_list_organizations).",
                lang,
            )
        filters.append(f"organization:{slug}")
    if ogl_only:
        filters.append(f"license_id:{constants.OGL_LICENCE_ID}")
    order = {"relevance": None, "modified": "metadata_modified desc", "title": "title_string asc"}
    if sort not in order:
        raise_localized(
            InvalidInput,
            f"ab_opendata: sort must be one of {list(order)}.",
            f"ab_opendata : sort doit valoir l'une des valeurs {list(order)}.",
            lang,
        )
    params: dict[str, Any] = {
        "q": (query or "").strip(),
        "fq": " AND ".join(filters),
        "rows": rows,
    }
    # Confirmed live 2026-10-02: the portal answers HTTP 520 when `facet.field`
    # is sent together with `sort` or with `start` (even 0). So organization counts
    # come only with the default order on the first page.
    if order[sort]:
        params["sort"] = order[sort]
    if start:
        params["start"] = start
    if not order[sort] and not start:
        params["facet.field"] = json.dumps(["organization"])
        params["facet.limit"] = constants.ORGANIZATIONS_FACET_LIMIT
    return await _api("package_search", params)


async def search_datasets(
    query: str | None = None,
    organization: str | None = None,
    format: str | None = None,
    ogl_alberta_only: bool = False,
    sort: SortName = "relevance",
    limit: int = constants.DATASETS_LIMIT_DEFAULT,
    offset: int = 0,
    lang: Lang = "en",
) -> DatasetList:
    if not 1 <= limit <= constants.DATASETS_LIMIT_MAX:
        raise_localized(
            InvalidInput,
            f"ab_opendata: limit must be 1 to {constants.DATASETS_LIMIT_MAX}.",
            f"ab_opendata : limit doit être compris entre 1 et {constants.DATASETS_LIMIT_MAX}.",
            lang,
        )
    if offset < 0:
        raise_localized(
            InvalidInput,
            "ab_opendata: offset must be 0 or more.",
            "ab_opendata : offset doit être égal ou supérieur à 0.",
            lang,
        )
    result, cached = await _search(
        query, organization, format, ogl_alberta_only, sort, limit, offset, lang
    )
    datasets = [parse_dataset(p, lang) for p in list_or_empty(result, "results")]
    total = int(result.get("count") or 0)
    return DatasetList(
        datasets=datasets,
        total_datasets=total,
        offset=offset,
        truncated=offset + len(datasets) < total,
        organizations=_facet_organizations(result),
        licence_note=LICENCE_NOTE[lang],
        provenance=make_provenance(
            source=constants.PROVENANCE_SOURCE,
            url=f"{constants.SITE}/dataset",
            cached=cached,
            schema_name="ab_opendata.DatasetList",
            freshness=_CATALOGUE_FRESHNESS[lang],
            coverage=pick(
                lang,
                "Open datasets (type opendata) with at least one Excel or CSV resource; "
                "publications, maps and datasets with only PDFs or links are not listed here "
                "(use ckan_ with portal=ab).",
                "Jeux de données ouverts (type opendata) qui ont au moins une ressource Excel ou "
                "CSV ; les publications, les cartes et les jeux qui n'ont que des PDF ou des "
                "liens n'y figurent pas (utilisez ckan_ avec portal=ab). Titres et descriptions "
                "en anglais, comme sur le portail.",
            ),
            limits=(
                pick(
                    lang,
                    f"Showing datasets {offset + 1} to {offset + len(datasets)} of {total}.",
                    f"Jeux de données {offset + 1} à {offset + len(datasets)} sur {total}.",
                )
                if offset + len(datasets) < total or offset
                else None
            ),
            lang=lang,
        ),
    )


async def list_organizations(format: str | None = None, lang: Lang = "en") -> OrganizationList:
    result, cached = await _search(None, None, format, False, "relevance", 1, 0, lang)
    organizations = _facet_organizations(result)
    return OrganizationList(
        organizations=organizations,
        total_datasets=int(result.get("count") or 0),
        licence_note=LICENCE_NOTE[lang],
        provenance=make_provenance(
            source=constants.PROVENANCE_SOURCE,
            url=f"{constants.SITE}/organization",
            cached=cached,
            schema_name="ab_opendata.OrganizationList",
            freshness=_CATALOGUE_FRESHNESS[lang],
            coverage=pick(
                lang,
                "Counts datasets with an Excel or CSV resource only.",
                "Ne compte que les jeux de données qui ont une ressource Excel ou CSV.",
            ),
            lang=lang,
        ),
    )


def _dataset_id(dataset: str, lang: str = "en") -> str:
    text = dataset.strip()
    if not text:
        raise_localized(
            InvalidInput,
            "ab_opendata: dataset must not be empty.",
            "ab_opendata : dataset ne doit pas être vide.",
            lang,
        )
    parsed = urlparse(text)
    if parsed.hostname == constants.DOMAIN:
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) >= 2 and parts[0] == "dataset":
            return parts[1]
        raise_localized(
            InvalidInput,
            f"ab_opendata: {text!r} is not a dataset page on {constants.DOMAIN}.",
            f"ab_opendata : {text!r} n'est pas une page de jeu de données sur {constants.DOMAIN}.",
            lang,
        )
    return text


async def _package(dataset_id: str, lang: str = "en") -> tuple[dict[str, Any], bool]:
    missing = NotFound(
        pick(
            lang,
            f"ab_opendata: no dataset {dataset_id!r} on {constants.DOMAIN}.",
            f"Aucune correspondance trouvée : ab_opendata : aucun jeu de données {dataset_id!r} "
            f"sur {constants.DOMAIN}.",
        )
    )
    # Every API call waits its turn in the 10-second bucket, so a name CKAN
    # could never hold (its names and ids are 2-100 of a-z, 0-9, - and _)
    # is refused without asking, and an unknown one is remembered a while.
    lowered = dataset_id.lower()
    if not _DATASET_NAME.match(lowered):
        raise missing

    async def lookup() -> tuple[Any, bool] | None:
        try:
            return await _api("package_show", {"id": lowered})
        except NotFound:
            return None

    found, probe_cached = await cached_fetch(
        f"ab_opendata:package_lookup:{lowered}", constants.CACHE_TTL_MISSING_SECONDS, lookup
    )
    if found is None:
        raise missing
    package, cached = found
    if not isinstance(package, dict):
        raise_localized(
            UpstreamError,
            f"ab_opendata: package_show for {dataset_id!r} returned no object.",
            f"ab_opendata : package_show pour {dataset_id!r} n'a renvoyé aucun objet.",
            lang,
        )
    return package, cached or probe_cached


async def get_dataset(dataset: str, lang: Lang = "en") -> DatasetDetail:
    package, cached = await _package(_dataset_id(dataset, lang), lang)
    entry = parse_dataset(package, lang)
    return DatasetDetail(
        dataset=entry,
        licence_note=LICENCE_NOTE[lang],
        provenance=make_provenance(
            source=constants.PROVENANCE_SOURCE,
            url=entry.dataset_url,
            cached=cached,
            schema_name="ab_opendata.DatasetDetail",
            freshness=pick(
                lang,
                f"Update frequency: {entry.update_frequency or 'not stated'}; "
                f"modified {entry.date_modified or 'date not stated'}.",
                f"Fréquence de mise à jour : {entry.update_frequency or 'non précisée'} ; "
                f"modifié le {entry.date_modified or 'date non précisée'}.",
            ),
            coverage=pick(
                lang,
                "Every resource of the dataset; only .xlsx, .xls and .csv files hosted "
                "on open.alberta.ca are readable with ab_opendata_read_resource.",
                "Toutes les ressources du jeu de données ; seuls les fichiers .xlsx, .xls et "
                ".csv hébergés sur open.alberta.ca se lisent avec ab_opendata_read_resource. "
                "Titres et descriptions en anglais, comme sur le portail.",
            ),
            licence=_dataset_licence(entry, lang),
            lang=lang,
        ),
    )


async def _context(url: str, lang: Lang) -> tuple[DatasetEntry, ResourceEntry]:
    dataset_id, resource_id = parse_download_url(url, lang)
    package, _ = await _package(dataset_id, lang)
    entry = parse_dataset(package, lang)
    resource = next((r for r in entry.resources if r.id == resource_id), None)
    if resource is None:
        raise_localized(
            NotFound,
            f"ab_opendata: resource {resource_id} is not listed in dataset {entry.name!r}.",
            f"ab_opendata : la ressource {resource_id} ne figure pas dans le jeu de données "
            f"{entry.name!r}.",
            lang,
        )
    if not resource.readable:
        raise_localized(
            InvalidInput,
            f"ab_opendata: resource {resource.name!r} (format {resource.format}) is not an "
            "Excel or CSV file this module reads.",
            f"ab_opendata : la ressource {resource.name!r} (format {resource.format}) n'est pas "
            "un fichier Excel ou CSV que ce module lit.",
            lang,
        )
    return entry, resource


_CATALOGUE_FRESHNESS = {
    "en": "Catalogue metadata, cached for six hours.",
    "fr": "Métadonnées du catalogue, conservées en cache six heures.",
}


def _allow_host(host: str) -> bool:
    return host == constants.DOMAIN


async def _body(url: str, size_hint: int | None, lang: str = "en") -> tuple[bytes, bool]:
    if size_hint and size_hint > constants.MAX_FILE_BYTES:
        raise_localized(
            UpstreamError,
            f"ab_opendata: {url} is larger than this tool reads.",
            f"ab_opendata : {url} dépasse la taille que cet outil peut lire.",
            lang,
        )

    async def fetch() -> file_download.Downloaded:
        return await file_download.download(
            url,
            allow_host=_allow_host,
            limiter_for=lambda _host: _LIMITER,
            max_bytes=constants.MAX_FILE_BYTES,
            context="ab_opendata",
        )

    # The same key as ckan_read_resource (portal="ab") uses for this URL, so one
    # copy of the file sits in the shared byte budget.
    downloaded, cached = await file_download.cached_download(
        file_download.cache_key(url), constants.CACHE_TTL_FILE_SECONDS, fetch
    )
    return downloaded.body, cached


def _choose_sheet(
    sizes: list[tuple[str, int, int]], sheet: str | None, fmt: tables.FileFormat
) -> tuple[str | None, tables.SheetChoice]:
    """The sheet policy shared with ckan_read_resource (shared/file_tables.py)."""
    return tables.choose_sheet(sizes, sheet, fmt, "ab_opendata")


def _attribution(entry: DatasetEntry) -> str | None:
    return constants.OGL_ATTRIBUTION if entry.ogl_alberta else None


def _freshness(entry: DatasetEntry, resource: ResourceEntry, lang: str = "en") -> str:
    return pick(
        lang,
        f"As published by the data owner; dataset update frequency: "
        f"{entry.update_frequency or 'not stated'}; file modified "
        f"{(resource.modified or 'date not stated')[:10]}.",
        f"Tel que publié par le propriétaire des données ; fréquence de mise à jour du jeu : "
        f"{entry.update_frequency or 'non précisée'} ; fichier modifié le "
        f"{(resource.modified or 'date non précisée')[:10]}.",
    )


async def describe_resource(
    url: str, sheet: str | None = None, lang: Lang = "en"
) -> ResourceStructure:
    entry, resource = await _context(url, lang)
    body, cached = await _body(url, resource.size_bytes, lang)
    fmt = tables.detect_format(body, resource.format)
    sizes = await run_parse(tables.sheet_sizes, body, fmt)
    only = _choose_sheet(sizes, sheet, fmt)[0] if sheet is not None else None
    total, summaries = await run_parse(tables.describe, body, fmt, only)
    attribution = _attribution(entry)
    return ResourceStructure(
        url=url,
        format=fmt,
        resource_name=resource.name,
        dataset=entry.name,
        dataset_title=entry.title,
        # The declared width counts formatted empty columns: the Income Support
        # workbook declares 14 columns for 5 named ones (live 2026-10-03). Rows
        # are trimmed of trailing blanks when read, so the width is the one
        # read_resource uses: one column per name.
        sheets=[
            SheetInfo(
                name=s.name,
                rows=s.rows,
                columns=len(s.column_names) if s.column_names else s.columns,
                header_row=s.header_row,
                column_names=s.column_names,
                preview=s.preview,
            )
            for s in summaries
        ],
        total_sheets=total,
        truncated=len(summaries) < (1 if only else total),
        licence=entry.licence,
        ogl_alberta=entry.ogl_alberta,
        attribution=attribution,
        licence_note=entry.licence_note,
        provenance=make_provenance(
            source=constants.PROVENANCE_SOURCE,
            url=url,
            cached=cached,
            schema_name="ab_opendata.ResourceStructure",
            freshness=_freshness(entry, resource, lang),
            limits=(
                pick(
                    lang,
                    f"Described the first {tables.MAX_DESCRIBED_SHEETS} of {total} sheets.",
                    f"Description des {tables.MAX_DESCRIBED_SHEETS} premières feuilles sur {total}.",
                )
                if total > tables.MAX_DESCRIBED_SHEETS and not only
                else None
            ),
            licence=_dataset_licence(entry, lang),
            lang=lang,
        ),
    )


def _dataset_licence(entry: DatasetEntry, lang: str = "en") -> str:
    """OGL - Alberta for most datasets; otherwise the dataset's own terms and the warning."""
    if entry.ogl_alberta:
        return OGL_ALBERTA
    named = (
        entry.licence
        or entry.licence_id
        or pick(lang, "no licence stated", "aucune licence indiquée")
    )
    where = f" ({entry.licence_url})" if entry.licence_url else ""
    return f"{named}{where}. {entry.licence_note or ''}".strip()


async def read_resource(
    url: str,
    sheet: str | None = None,
    columns: list[str] | None = None,
    filters: dict[str, str] | None = None,
    contains: str | None = None,
    header_row: int | None = None,
    header_rows: int = 1,
    limit: int = constants.ROWS_LIMIT_DEFAULT,
    offset: int = 0,
    lang: Lang = "en",
) -> ResourceRows:
    parse_download_url(url, lang)
    checks = [
        (
            not 1 <= limit <= constants.ROWS_LIMIT_MAX,
            f"ab_opendata: limit must be 1 to {constants.ROWS_LIMIT_MAX}.",
            f"ab_opendata : limit doit être compris entre 1 et {constants.ROWS_LIMIT_MAX}.",
        ),
        (
            offset < 0,
            "ab_opendata: offset must be 0 or more.",
            "ab_opendata : offset doit être égal ou supérieur à 0.",
        ),
        (
            header_row is not None and header_row < 1,
            "ab_opendata: header_row is 1-based (1 or more).",
            "ab_opendata : header_row compte à partir de 1 (1 ou plus).",
        ),
        (
            not 1 <= header_rows <= 5,
            "ab_opendata: header_rows must be 1 to 5.",
            "ab_opendata : header_rows doit être compris entre 1 et 5.",
        ),
    ]
    for failed, en, fr in checks:
        if failed:
            raise_localized(InvalidInput, en, fr, lang)

    entry, resource = await _context(url, lang)
    body, cached = await _body(url, resource.size_bytes, lang)
    fmt = tables.detect_format(body, resource.format)
    sizes = await run_parse(tables.sheet_sizes, body, fmt)
    names = [n for n, _, _ in sizes]
    if not names:
        raise_localized(
            UpstreamError,
            f"ab_opendata: {url} has no sheets.",
            f"ab_opendata : {url} ne contient aucune feuille.",
            lang,
        )
    chosen, how = _choose_sheet(sizes, sheet, fmt)
    attribution = _attribution(entry)
    if chosen is None:
        return ResourceRows(
            url=url,
            format=fmt,
            resource_name=resource.name,
            dataset=entry.name,
            dataset_title=entry.title,
            sheets=names,
            sheet=None,
            sheet_chosen_by="none",
            header_row=None,
            all_columns=[],
            columns=[],
            rows=[],
            total_rows=0,
            offset=offset,
            truncated=False,
            licence=entry.licence,
            ogl_alberta=entry.ogl_alberta,
            attribution=attribution,
            licence_note=entry.licence_note,
            provenance=make_provenance(
                source=constants.PROVENANCE_SOURCE,
                url=url,
                cached=cached,
                schema_name="ab_opendata.ResourceRows",
                freshness=_freshness(entry, resource, lang),
                limits=pick(
                    lang,
                    f"the workbook has {len(names)} sheets of similar size and none was "
                    "requested, so no rows were read: pick one from `sheets` and pass it as "
                    "`sheet` (ab_opendata_describe_resource shows each sheet's header).",
                    f"le classeur a {len(names)} feuilles de taille semblable et aucune n'a été "
                    "demandée : aucune ligne n'a été lue. Choisissez-en une dans `sheets` et "
                    "passez-la dans `sheet` (ab_opendata_describe_resource montre l'en-tête de "
                    "chaque feuille).",
                ),
                licence=_dataset_licence(entry, lang),
                lang=lang,
            ),
        )
    result = await run_parse(
        tables.scan,
        body,
        fmt,
        chosen,
        header_row=header_row,
        header_rows=header_rows,
        columns=columns,
        filters=filters,
        contains=contains,
        offset=offset,
        limit=limit,
    )
    more = offset + limit < result.total_rows
    notes = []
    if how == "largest":
        notes.append(
            pick(
                lang,
                f"the workbook has {len(names)} sheets and none was requested, so the largest "
                f"({chosen!r}) was read; pass sheet= for another",
                f"le classeur a {len(names)} feuilles et aucune n'a été demandée : la plus "
                f"grande ({chosen!r}) a été lue ; passez sheet= pour une autre",
            )
        )
    if result.capped:
        notes.append(
            pick(
                lang,
                f"the file was scanned only up to {tables.MAX_SCAN_ROWS} rows",
                f"le fichier n'a été parcouru que jusqu'à {tables.MAX_SCAN_ROWS} lignes",
            )
        )
    notes.extend(tables.page_notes(result, lang))
    if more:
        notes.append(
            pick(
                lang,
                f"showing rows {offset + 1} to {offset + len(result.rows)} of {result.total_rows}",
                f"lignes {offset + 1} à {offset + len(result.rows)} sur {result.total_rows}",
            )
        )
    attribution = _attribution(entry)
    return ResourceRows(
        url=url,
        format=fmt,
        resource_name=resource.name,
        dataset=entry.name,
        dataset_title=entry.title,
        sheets=names,
        sheet=chosen,
        sheet_chosen_by=how,
        header_row=result.header_row,
        all_columns=result.all_columns,
        columns=result.columns,
        rows=result.rows,
        total_rows=result.total_rows,
        offset=offset,
        truncated=more or result.capped,
        licence=entry.licence,
        ogl_alberta=entry.ogl_alberta,
        attribution=attribution,
        licence_note=entry.licence_note,
        provenance=make_provenance(
            source=constants.PROVENANCE_SOURCE,
            url=url,
            cached=cached,
            schema_name="ab_opendata.ResourceRows",
            freshness=_freshness(entry, resource, lang),
            coverage=pick(
                lang,
                f"{entry.title}: {resource.name}, sheet {chosen!r} of {len(names)}.",
                f"{entry.title} : {resource.name}, feuille {chosen!r} sur {len(names)}.",
            ),
            limits=pick(lang, "; ", " ; ").join(notes) or None,
            licence=_dataset_licence(entry, lang),
            lang=lang,
        ),
    )


# --- Treasury Board and Finance products with named tools -------------------
# The Alberta Activity Index and the population projections are ordinary Open
# Alberta files; these functions find the current file by dataset slug and
# resource title (constants.py has the layouts seen live on 2026-11-19) and turn
# its rows into typed values, reading through read_resource above.

_MONTH = re.compile(r"^(\d{4})-(\d{2})$")
_DATE_CELL = re.compile(r"^(\d{4})-(\d{2})")
_YEAR_CELL = re.compile(r"^\d{4}$")
_GENDERS: dict[str, Literal["women+", "men+", "all"]] = {
    "women+": "women+",
    "men+": "men+",
    "all": "all",
}
GenderName = Literal["all", "women+", "men+", "any"]
ScenarioName = Literal["low", "medium", "high"]
ProjectionGeography = Literal[
    "alberta",
    "census_division",
    "census_metropolitan_area",
    "economic_region",
    "local_geographic_area",
    "aggregated_local_geographic_area",
    "css_region",
    "land_use_framework_region",
    "health_subzone",
    "health_status_area",
    "health_corridor",
    "health_peer_group",
    "school_authority_public",
    "school_authority_separate",
    "school_authority_francophone",
]


def _number(text: str | None) -> float | None:
    cleaned = (text or "").replace(",", "").strip()
    try:
        return float(cleaned)
    except ValueError:
        # "." marks a value not available (the first year's fertility rate).
        return None


def _integer(text: str | None) -> int | None:
    value = _number(text)
    return round(value) if value is not None else None


async def _all_rows(
    url: str, sheet: str | None, header_row: int | None, lang: Lang
) -> ResourceRows:
    """Every row of one sheet: the file is cached, so further pages cost no download."""
    page = await read_resource(
        url, sheet=sheet, header_row=header_row, limit=constants.ROWS_LIMIT_MAX, lang=lang
    )
    rows = list(page.rows)
    while page.truncated and len(rows) < page.total_rows:
        page = await read_resource(
            url,
            sheet=sheet,
            header_row=header_row,
            limit=constants.ROWS_LIMIT_MAX,
            offset=len(rows),
            lang=lang,
        )
        if not page.rows:
            break
        rows.extend(page.rows)
    return page.model_copy(update={"rows": rows})


def _layout_changed(what: str, url: str, lang: str) -> NoReturn:
    raise_localized(
        UpstreamError,
        f"ab_opendata: {what} in {url} no longer has the layout this tool reads; read it "
        "with ab_opendata_describe_resource and ab_opendata_read_resource.",
        f"ab_opendata : {what} dans {url} n'a plus la mise en page que cet outil lit ; "
        "lisez-le avec ab_opendata_describe_resource et ab_opendata_read_resource.",
        lang,
    )


def _month(value: str | None, name: str, lang: str) -> str | None:
    if value is None:
        return None
    match = _MONTH.match(value.strip())
    if match is None or not 1 <= int(match[2]) <= 12:
        raise_localized(
            InvalidInput,
            f"ab_opendata: {name} must be a month as YYYY-MM, e.g. 2024-01.",
            f"ab_opendata : {name} doit être un mois au format AAAA-MM, p. ex. 2024-01.",
            lang,
        )
    return value.strip()


async def get_activity_index(
    start: str | None = None,
    end: str | None = None,
    last_n: int | None = None,
    lang: Lang = "en",
) -> ActivityIndex:
    first, last = _month(start, "start", lang), _month(end, "end", lang)
    if last_n is not None and not 1 <= last_n <= constants.ROWS_LIMIT_MAX:
        raise_localized(
            InvalidInput,
            f"ab_opendata: last_n must be 1 to {constants.ROWS_LIMIT_MAX}.",
            f"ab_opendata : last_n doit être compris entre 1 et {constants.ROWS_LIMIT_MAX}.",
            lang,
        )
    entry = (await get_dataset(constants.ACTIVITY_INDEX_DATASET, lang)).dataset
    resource = next((r for r in entry.resources if r.readable), None)
    if resource is None:
        _layout_changed("the Alberta Activity Index dataset", entry.dataset_url, lang)
    # Row 1 is the header: a blank date column, then the series title. The
    # header guess would take the first month as the header (live 2026-11-19).
    table = await _all_rows(resource.url, None, 1, lang)
    if len(table.all_columns) < 2:
        _layout_changed("the Alberta Activity Index", resource.url, lang)
    date_column, value_column = table.all_columns[0], table.all_columns[1]
    series: list[ActivityIndexPoint] = []
    for row in table.rows:
        match = _DATE_CELL.match(row.get(date_column, "").strip())
        value = _number(row.get(value_column))
        if match and value is not None:
            series.append(ActivityIndexPoint(period=f"{match[1]}-{match[2]}", value=value))
    if not series:
        _layout_changed("the Alberta Activity Index", resource.url, lang)
    chosen = [
        p
        for p in series
        if (first is None or p.period >= first) and (last is None or p.period <= last)
    ]
    notes: list[str] = []
    if last_n is None and first is None and last is None:
        last_n = constants.ACTIVITY_INDEX_DEFAULT_MONTHS
        notes.append(
            pick(
                lang,
                f"the latest {last_n} months; pass start, end or last_n for others "
                f"(the series starts {series[0].period})",
                f"les {last_n} derniers mois ; passez start, end ou last_n pour d'autres "
                f"(la série commence en {series[0].period})",
            )
        )
    if last_n is not None:
        chosen = chosen[-last_n:]
    return ActivityIndex(
        series=value_column,
        observations=chosen,
        first_period=series[0].period,
        last_period=series[-1].period,
        total_observations=len(series),
        dataset=entry.name,
        dataset_title=entry.title,
        dataset_url=entry.dataset_url,
        resource_name=resource.name,
        url=resource.url,
        licence=entry.licence,
        ogl_alberta=entry.ogl_alberta,
        attribution=_attribution(entry),
        provenance=make_provenance(
            source=constants.PROVENANCE_SOURCE,
            url=resource.url,
            cached=table.provenance.cached,
            schema_name="ab_opendata.ActivityIndex",
            freshness=_freshness(entry, resource, lang),
            coverage=pick(
                lang,
                "Alberta Activity Index (Treasury Board and Finance), monthly, January 1981 "
                f"= 100, {series[0].period} to {series[-1].period}: a weighted average of "
                "nine monthly Alberta indicators (employment, average weekly earnings, "
                "retail and wholesale trade, manufacturing, new truck sales, housing "
                "starts, rigs drilling and oil production, as the dataset describes them). "
                "Recent months are revised as the indicators are.",
                "Indice d'activité de l'Alberta (Conseil du Trésor et Finances), mensuel, "
                f"janvier 1981 = 100, de {series[0].period} à {series[-1].period} : moyenne "
                "pondérée de neuf indicateurs mensuels de l'Alberta (emploi, rémunération "
                "hebdomadaire moyenne, commerce de détail et de gros, fabrication, ventes de "
                "camions neufs, mises en chantier, appareils de forage actifs et production "
                "de pétrole, selon la description du jeu). Les derniers mois sont révisés "
                "avec les indicateurs.",
            ),
            limits=pick(lang, "; ", " ; ").join(notes) or None,
            licence=_dataset_licence(entry, lang),
            lang=lang,
        ),
    )


def _editions(edition: int | None, lang: str) -> list[int]:
    this_year = datetime.now(UTC).year
    if edition is not None:
        if not constants.PROJECTIONS_FIRST_EDITION <= edition <= this_year + 1:
            raise_localized(
                InvalidInput,
                f"ab_opendata: edition must be {constants.PROJECTIONS_FIRST_EDITION} to "
                f"{this_year + 1} (the first projection year); older editions are found with "
                "ab_opendata_search_datasets.",
                f"ab_opendata : edition doit être comprise entre "
                f"{constants.PROJECTIONS_FIRST_EDITION} et {this_year + 1} (première année "
                "projetée) ; les éditions plus anciennes se trouvent avec "
                "ab_opendata_search_datasets.",
                lang,
            )
        return [edition]
    # A new edition comes out each summer under the same slug pattern; try this
    # year's and last year's before the latest one confirmed live.
    years = {this_year, this_year - 1, constants.PROJECTIONS_LATEST_KNOWN}
    return sorted((y for y in years if y >= constants.PROJECTIONS_LATEST_KNOWN), reverse=True)


async def _projection_dataset(edition: int | None, lang: Lang) -> tuple[int, DatasetEntry]:
    tried: list[str] = []
    for year in _editions(edition, lang):
        name = constants.PROJECTIONS_DATASET.format(edition=year)
        tried.append(name)
        try:
            return year, (await get_dataset(name, lang)).dataset
        except NotFound:
            continue
    raise_localized(
        NotFound,
        f"ab_opendata: no population projections dataset {', '.join(tried)} on "
        f"{constants.DOMAIN}; search with ab_opendata_search_datasets.",
        f"ab_opendata : aucun jeu de projections de population {', '.join(tried)} sur "
        f"{constants.DOMAIN} ; cherchez avec ab_opendata_search_datasets.",
        lang,
    )


def _projection_file(entry: DatasetEntry, words: str, lang: str) -> ResourceEntry:
    # Matched on the resource title: "local geographic areas (lgas)" is not part
    # of "aggregated local geographic areas (algas)", so LGA and ALGA stay apart.
    for resource in entry.resources:
        if resource.readable and words in resource.name.lower():
            return resource
    raise_localized(
        NotFound,
        f"ab_opendata: dataset {entry.name!r} has no file titled with {words!r}.",
        f"ab_opendata : le jeu {entry.name!r} n'a aucun fichier dont le titre contient {words!r}.",
        lang,
    )


def _year_range(start_year: int | None, end_year: int | None, lang: str) -> None:
    if start_year is not None and end_year is not None and start_year > end_year:
        raise_localized(
            InvalidInput,
            "ab_opendata: start_year must not be after end_year.",
            "ab_opendata : start_year ne doit pas être postérieure à end_year.",
            lang,
        )


def _in_years(year: int, start_year: int | None, end_year: int | None) -> bool:
    return (start_year is None or year >= start_year) and (end_year is None or year <= end_year)


def _pick_area(areas: list[str], area: str, lang: str) -> str:
    wanted = area.strip().lower()
    exact = [a for a in areas if a.lower() == wanted]
    partial = [a for a in areas if wanted in a.lower()]
    if exact or len(partial) == 1:
        return (exact or partial)[0]
    shown = ", ".join(areas[:40]) + (" ..." if len(areas) > 40 else "")
    raise_localized(
        InvalidInput,
        f"ab_opendata: area {area!r} matches {len(partial)} areas; give one of: {shown}.",
        f"ab_opendata : la zone {area!r} correspond à {len(partial)} zones ; donnez l'une "
        f"de : {shown}.",
        lang,
    )


def _projection_provenance(
    entry: DatasetEntry,
    resource: ResourceEntry,
    cached: bool,
    schema: str,
    coverage: str,
    limits: str | None,
    lang: Lang,
) -> Provenance:
    return make_provenance(
        source=constants.PROVENANCE_SOURCE,
        url=resource.url,
        cached=cached,
        schema_name=schema,
        freshness=_freshness(entry, resource, lang),
        coverage=coverage,
        limits=limits,
        licence=_dataset_licence(entry, lang),
        lang=lang,
    )


async def get_population_projection(
    geography: ProjectionGeography = "alberta",
    area: str | None = None,
    scenario: ScenarioName = "medium",
    gender: GenderName = "all",
    start_year: int | None = None,
    end_year: int | None = None,
    ages: bool = False,
    edition: int | None = None,
    lang: Lang = "en",
) -> PopulationProjection:
    _year_range(start_year, end_year, lang)
    words = constants.PROJECTION_GEOGRAPHIES.get(geography)
    if words is None:
        names = ", ".join(constants.PROJECTION_GEOGRAPHIES)
        raise_localized(
            InvalidInput,
            f"ab_opendata: geography must be one of {names}.",
            f"ab_opendata : geography doit être l'une de {names}.",
            lang,
        )
    provincial = geography == "alberta"
    if provincial and area is not None:
        raise_localized(
            InvalidInput,
            "ab_opendata: area is for a sub-provincial geography; leave it unset for Alberta.",
            "ab_opendata : area vaut pour une géographie infraprovinciale ; laissez-la vide "
            "pour l'Alberta.",
            lang,
        )
    if not provincial and scenario != "medium":
        raise_localized(
            InvalidInput,
            "ab_opendata: sub-provincial projections are published for the medium scenario "
            "only; low and high exist for Alberta as a whole.",
            "ab_opendata : les projections infraprovinciales ne sont publiées que pour le "
            "scénario moyen ; les scénarios faible et fort existent pour l'Alberta seulement.",
            lang,
        )
    year, entry = await _projection_dataset(edition, lang)
    resource = _projection_file(entry, words, lang)
    # A read with no sheet lists the sheets (a workbook of comparable sheets reads
    # none); the file is then cached for the read of the chosen sheet.
    listing = await read_resource(resource.url, limit=1, lang=lang)
    # The Alberta workbook's sheets are scenarios, not areas.
    areas = [] if provincial else listing.sheets
    sheet: str | None
    if provincial:
        prefix = constants.PROJECTION_SCENARIO_SHEETS[scenario]
        sheet = next((s for s in listing.sheets if s.lower().startswith(prefix)), None)
        if sheet is None:
            _layout_changed(f"the {scenario} scenario sheet", resource.url, lang)
    elif area is None:
        sheet = None
    else:
        sheet = _pick_area(areas, area, lang)
    title = pick(
        lang,
        f"Alberta population projections {year}-2051 (Treasury Board and Finance, Office "
        f"of Statistics and Information), {scenario} scenario, {resource.name}",
        f"Projections démographiques de l'Alberta {year}-2051 (Conseil du Trésor et "
        f"Finances, Bureau de la statistique et de l'information), scénario {scenario}, "
        f"{resource.name}",
    )
    common = {
        "edition": year,
        "geography": geography,
        "scenario": scenario,
        "areas": areas,
        "dataset": entry.name,
        "dataset_title": entry.title,
        "dataset_url": entry.dataset_url,
        "resource_name": resource.name,
        "url": resource.url,
        "licence": entry.licence,
        "ogl_alberta": entry.ogl_alberta,
        "attribution": _attribution(entry),
    }
    if sheet is None:
        return PopulationProjection(
            **common,
            area=None,
            rows=[],
            provenance=_projection_provenance(
                entry,
                resource,
                listing.provenance.cached,
                "ab_opendata.PopulationProjection",
                title,
                pick(
                    lang,
                    f"no area was given, so no rows were read: pass one of the {len(areas)} "
                    "`areas` as `area`",
                    f"aucune zone n'a été donnée : aucune ligne n'a été lue. Passez l'une des "
                    f"{len(areas)} zones de `areas` dans `area`",
                ),
                lang,
            ),
        )
    table = await _all_rows(resource.url, sheet, None, lang)
    columns = table.all_columns
    if columns[:3] != ["Year", "Gender", "Total"]:
        _layout_changed(f"sheet {sheet!r}", resource.url, lang)
    age_columns = columns[3:]
    rows: list[ProjectionRow] = []
    for raw in table.rows:
        cell = raw.get("Year", "").strip()
        if not _YEAR_CELL.match(cell):
            continue
        row_year = int(cell)
        # Published as "Women +", "Men +" and "All" (live 2026-11-19).
        published = _GENDERS.get(raw.get("Gender", "").replace(" ", "").lower())
        if published is None or not _in_years(row_year, start_year, end_year):
            continue
        if gender != "any" and published != gender:
            continue
        rows.append(
            ProjectionRow(
                year=row_year,
                gender=published,
                projected=row_year >= year,
                total=_integer(raw.get("Total")),
                ages={a: _integer(raw.get(a)) for a in age_columns} if ages else None,
            )
        )
    if not rows and start_year is None and end_year is None:
        _layout_changed(f"sheet {sheet!r}", resource.url, lang)
    return PopulationProjection(
        **common,
        area=None if provincial else sheet,
        rows=rows,
        provenance=_projection_provenance(
            entry,
            resource,
            table.provenance.cached,
            "ab_opendata.PopulationProjection",
            pick(
                lang,
                f"{title}, sheet {sheet!r}. Population on July 1; years before {year} are "
                "Statistics Canada estimates (projected false).",
                f"{title}, feuille {sheet!r}. Population au 1er juillet ; les années avant "
                f"{year} sont des estimations de Statistique Canada (projected faux).",
            ),
            None,
            lang,
        ),
    )


# Summary columns, by the start of their published (lower-cased) header; the
# headers carry footnote digits ("Population July 11 2 3", "Average Age5"), and
# the child and elderly dependency ratios share one header over two columns
# (live 2026-11-19).
_SUMMARY_FIELDS = (
    ("population", "population"),
    ("percent change", "percent_change"),
    ("ratio of men", "men_per_100_women"),
    ("average age", "average_age"),
    ("dependency", "child_dependency_ratio"),
    ("period", "period"),
    ("total fertility", "total_fertility_rate"),
    ("median age at death", "median_age_at_death"),
    ("births", "births"),
    ("deaths", "deaths"),
    ("immigrants", "immigrants"),
    ("net emigrants", "net_emigrants"),
    ("net npr", "net_non_permanent_residents"),
    ("net interprovincial", "net_interprovincial"),
    ("total net migration", "total_net_migration"),
)
_SUMMARY_INTEGERS = {
    "population",
    "births",
    "deaths",
    "immigrants",
    "net_emigrants",
    "net_non_permanent_residents",
    "net_interprovincial",
    "total_net_migration",
}


def _summary_columns(columns: list[str]) -> dict[str, str]:
    found: dict[str, str] = {}
    for index, column in enumerate(columns):
        label = column.lower()
        for prefix, field in _SUMMARY_FIELDS:
            if field not in found and label.startswith(prefix):
                found[field] = column
                if field == "child_dependency_ratio" and index + 1 < len(columns):
                    found["elderly_dependency_ratio"] = columns[index + 1]
                break
    return found


async def get_population_projection_summary(
    start_year: int | None = None,
    end_year: int | None = None,
    edition: int | None = None,
    lang: Lang = "en",
) -> ProjectionSummary:
    _year_range(start_year, end_year, lang)
    year, entry = await _projection_dataset(edition, lang)
    resource = _projection_file(entry, constants.PROJECTION_SUMMARY, lang)
    table = await _all_rows(resource.url, None, None, lang)
    fields = _summary_columns(table.all_columns)
    if not table.all_columns or table.all_columns[0] != "Year" or "population" not in fields:
        _layout_changed("the summary sheet", resource.url, lang)
    rows: list[ProjectionSummaryRow] = []
    for raw in table.rows:
        cell = raw.get("Year", "").strip()
        if not _YEAR_CELL.match(cell) or not _in_years(int(cell), start_year, end_year):
            continue
        values: dict[str, Any] = {}
        for field, column in fields.items():
            text = raw.get(column)
            if field == "period":
                values[field] = (text or "").strip() or None
            elif field in _SUMMARY_INTEGERS:
                values[field] = _integer(text)
            else:
                values[field] = _number(text)
        rows.append(ProjectionSummaryRow(year=int(cell), projected=int(cell) >= year, **values))
    missing = [f for _, f in _SUMMARY_FIELDS if f not in fields]
    return ProjectionSummary(
        edition=year,
        rows=rows,
        dataset=entry.name,
        dataset_title=entry.title,
        dataset_url=entry.dataset_url,
        resource_name=resource.name,
        url=resource.url,
        licence=entry.licence,
        ogl_alberta=entry.ogl_alberta,
        attribution=_attribution(entry),
        provenance=_projection_provenance(
            entry,
            resource,
            table.provenance.cached,
            "ab_opendata.ProjectionSummary",
            pick(
                lang,
                f"Alberta population projections {year}-2051, summary, medium scenario "
                "(Treasury Board and Finance). Population on July 1; components of growth "
                f"for the July-to-June period ending that year; years before {year} are "
                "Statistics Canada estimates.",
                f"Projections démographiques de l'Alberta {year}-2051, sommaire, scénario "
                "moyen (Conseil du Trésor et Finances). Population au 1er juillet ; "
                "composantes de l'accroissement pour la période de juillet à juin se "
                f"terminant cette année-là ; les années avant {year} sont des estimations "
                "de Statistique Canada.",
            ),
            pick(
                lang,
                f"columns not found in this edition: {', '.join(missing)}",
                f"colonnes absentes de cette édition : {', '.join(missing)}",
            )
            if missing
            else None,
            lang,
        ),
    )


# "2026-2029 fiscal plan : economic outlook tables", "2025-28 fiscal plan :  expense
# tables", "2017-20 Fiscal Plan: Other Tables" (live 2026-11-24).
_FISCAL_PLAN = re.compile(
    r"^\s*(?P<first>\d{4})\s*-\s*(?P<last>\d{2,4})\s+fiscal\s+plan\s*:\s*(?P<part>.+?)\s*$",
    re.IGNORECASE,
)


def budget_parts(entry: DatasetEntry) -> dict[int, list[BudgetPart]]:
    """The dataset's workbooks by budget year (the fiscal plan's first year)."""
    editions: dict[int, list[BudgetPart]] = {}
    for resource in entry.resources:
        match = _FISCAL_PLAN.match(resource.name)
        # The 2024 "other tables" resource is typed OTHERS; the file is .xlsx.
        parsed = urlparse(resource.url)
        hosted = parsed.hostname == constants.DOMAIN and parsed.path.lower().endswith(".xlsx")
        if match is None or not hosted:
            continue
        part = " ".join(match["part"].lower().split())
        part = re.sub(r"\s+tables?$", "", part)
        editions.setdefault(int(match["first"]), []).append(
            BudgetPart(
                part=part,
                fiscal_plan=f"{match['first']}-{match['last']}",
                resource_name=resource.name,
                url=resource.url,
            )
        )
    return editions


async def _budget_dataset(
    edition: int | None, lang: Lang
) -> tuple[int, DatasetEntry, dict[int, list[BudgetPart]]]:
    this_year = datetime.now(UTC).year
    if edition is not None and not constants.BUDGET_FIRST_EDITION <= edition <= this_year + 1:
        raise_localized(
            InvalidInput,
            f"ab_opendata: edition is a budget year, {constants.BUDGET_FIRST_EDITION} to "
            f"{this_year + 1} (2026 = Budget 2026, fiscal plan 2026-29).",
            f"ab_opendata : edition est l'année d'un budget, de {constants.BUDGET_FIRST_EDITION} "
            f"à {this_year + 1} (2026 = budget 2026, plan financier 2026-2029).",
            lang,
        )
    names = (
        [constants.BUDGET_DATASET_HISTORY]
        if edition is not None and edition < constants.BUDGET_FIRST_CURRENT_EDITION
        else [constants.BUDGET_DATASET_CURRENT, constants.BUDGET_DATASET_HISTORY]
    )
    for name in names:
        entry = (await get_dataset(name, lang)).dataset
        editions = budget_parts(entry)
        if not editions:
            continue
        year = max(editions) if edition is None else edition
        if year in editions:
            return year, entry, editions
    raise_localized(
        NotFound,
        f"ab_opendata: no fiscal plan tables for budget {edition} on {constants.DOMAIN}; "
        "search with ab_opendata_search_datasets.",
        f"ab_opendata : aucun tableau du plan financier pour le budget {edition} sur "
        f"{constants.DOMAIN} ; cherchez avec ab_opendata_search_datasets.",
        lang,
    )


def _pick(options: list[str], wanted: str, what: str, lang: str) -> str:
    """An exact (case-insensitive) match, else the one option containing the text."""
    text = " ".join(wanted.lower().split())
    exact = [o for o in options if " ".join(o.lower().split()) == text]
    partial = [o for o in options if text in " ".join(o.lower().split())]
    if exact or len(partial) == 1:
        return (exact or partial)[0]
    raise_localized(
        InvalidInput,
        f"ab_opendata: {what} {wanted!r} matches {len(partial)}; give one of: "
        f"{', '.join(options)}.",
        f"ab_opendata : {what} {wanted!r} correspond à {len(partial)} ; donnez l'un de : "
        f"{', '.join(options)}.",
        lang,
    )


def _pick_sheet(sheets: list[BudgetSheet], wanted: str, lang: str) -> str:
    """A sheet by its name or title: exact first, then the one containing the words.

    "Statement of Operations" is the exact title of 'Sch 3 St of Ops' and part of
    'Summary Statement of Operations' (Budget 2026 other tables), so exact wins.
    """
    text = " ".join(wanted.lower().split())

    def norm(value: str | None) -> str:
        return " ".join((value or "").lower().split())

    for test in (
        lambda s: norm(s.table) == text,
        lambda s: norm(s.title) == text,
        lambda s: text in norm(s.table),
        lambda s: text in f"{norm(s.table)} {norm(s.title)}",
    ):
        found = [s.table for s in sheets if test(s)]
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            shown = "; ".join(f"{s.table} ({s.title})" if s.title else s.table for s in sheets)
            raise_localized(
                InvalidInput,
                f"ab_opendata: table {wanted!r} matches {len(found)} sheets "
                f"({', '.join(found)}); give one of: {shown}.",
                f"ab_opendata : table {wanted!r} correspond à {len(found)} feuilles "
                f"({', '.join(found)}) ; donnez l'une de : {shown}.",
                lang,
            )
    shown = "; ".join(f"{s.table} ({s.title})" if s.title else s.table for s in sheets)
    raise_localized(
        InvalidInput,
        f"ab_opendata: no sheet matches table {wanted!r}; give one of: {shown}.",
        f"ab_opendata : aucune feuille ne correspond à table {wanted!r} ; donnez l'une de : "
        f"{shown}.",
        lang,
    )


async def get_budget_table(
    part: str | None = None,
    table: str | None = None,
    edition: int | None = None,
    contains: str | None = None,
    lang: Lang = "en",
) -> BudgetTable:
    if table is not None and part is None:
        raise_localized(
            InvalidInput,
            "ab_opendata: give `part` (the workbook) with `table`, e.g. part='revenue'.",
            "ab_opendata : donnez `part` (le classeur) avec `table`, p. ex. part='revenue'.",
            lang,
        )
    year, entry, editions = await _budget_dataset(edition, lang)
    parts = editions[year]
    common: dict[str, Any] = {
        "edition": year,
        "editions": sorted(editions),
        "parts": parts,
        "dataset": entry.name,
        "dataset_title": entry.title,
        "dataset_url": entry.dataset_url,
        "licence": entry.licence,
        "ogl_alberta": entry.ogl_alberta,
        "attribution": _attribution(entry),
    }
    plan = pick(
        lang,
        f"Alberta Budget {year} fiscal plan tables (Treasury Board and Finance)",
        f"Tableaux du plan financier du budget {year} de l'Alberta (Conseil du Trésor et Finances)",
    )

    def provenance(url: str, cached: bool, coverage: str, limits: str | None) -> Provenance:
        return make_provenance(
            source=constants.PROVENANCE_SOURCE,
            url=url,
            cached=cached,
            schema_name="ab_opendata.BudgetTable",
            freshness=pick(
                lang,
                f"As published with Budget {year}; the workbooks are not revised after "
                "release (the next budget's tables replace the forecasts).",
                f"Tel que publié avec le budget {year} ; les classeurs ne sont pas révisés "
                "après leur parution (le budget suivant remplace les prévisions).",
            ),
            coverage=coverage,
            limits=limits,
            licence=_dataset_licence(entry, lang),
            lang=lang,
        )

    if part is None:
        names = ", ".join(p.part for p in parts)
        return BudgetTable(
            **common,
            fiscal_plan=parts[0].fiscal_plan,
            part=None,
            table=None,
            tables=[],
            provenance=provenance(
                entry.dataset_url,
                False,
                f"{plan}: workbooks {names}.",
                pick(
                    lang,
                    "no part was given, so only the workbooks are listed; pass `part`",
                    "aucune partie donnée : seuls les classeurs sont listés ; passez `part`",
                ),
            ),
        )
    chosen = _pick([p.part for p in parts], part, "part", lang)
    workbook = next(p for p in parts if p.part == chosen)
    size = next((r.size_bytes for r in entry.resources if r.url == workbook.url), None)
    body, cached = await _body(workbook.url, size, lang)

    async def read_titles() -> list[budget_sheets.SheetTitle]:
        try:
            return await run_parse(budget_sheets.list_sheets, body)
        except UpstreamError:
            raise
        except Exception as exc:  # noqa: BLE001 (raise_localized re-raises it as UpstreamError)
            raise_localized(
                UpstreamError,
                f"ab_opendata: could not read {workbook.url}: {exc}",
                f"ab_opendata : impossible de lire {workbook.url} : {exc}",
                lang,
            )

    titles, _ = await cached_fetch(
        f"ab_opendata:budget_sheets:{workbook.url}", constants.CACHE_TTL_FILE_SECONDS, read_titles
    )
    sheets = [BudgetSheet(table=t.name, title=t.title) for t in titles]
    common.update(fiscal_plan=workbook.fiscal_plan, part=chosen, tables=sheets, url=workbook.url)
    if table is None:
        return BudgetTable(
            **common,
            table=None,
            provenance=provenance(
                workbook.url,
                cached,
                f"{plan}, {workbook.resource_name}: {len(sheets)} tables.",
                pick(
                    lang,
                    "no table was given, so only the sheets are listed; pass `table` (a sheet "
                    "name or words of it)",
                    "aucun tableau donné : seules les feuilles sont listées ; passez `table` "
                    "(nom de feuille ou mots de celui-ci)",
                ),
            ),
        )
    sheet = _pick_sheet(sheets, table, lang)

    async def read_sheet() -> budget_sheets.ParsedSheet:
        try:
            return await run_parse(budget_sheets.parse_sheet, body, sheet)
        except UpstreamError:
            raise
        except Exception as exc:  # noqa: BLE001 (raise_localized re-raises it as UpstreamError)
            raise_localized(
                UpstreamError,
                f"ab_opendata: could not read sheet {sheet!r} of {workbook.url}: {exc}",
                f"ab_opendata : impossible de lire la feuille {sheet!r} de {workbook.url} : {exc}",
                lang,
            )

    parsed, _ = await cached_fetch(
        f"ab_opendata:budget_sheet:{workbook.url}:{sheet}",
        constants.CACHE_TTL_FILE_SECONDS,
        read_sheet,
    )
    rows = parsed.rows
    if contains:
        wanted = contains.casefold()
        rows = [r for r in rows if wanted in f"{r.label or ''} {r.section or ''}".casefold()]
    total = len(rows)
    limits: list[str] = []
    if total > constants.BUDGET_ROWS_MAX:
        rows = rows[: constants.BUDGET_ROWS_MAX]
        limits.append(
            pick(
                lang,
                f"the first {constants.BUDGET_ROWS_MAX} of {total} rows; narrow with `contains`",
                f"les {constants.BUDGET_ROWS_MAX} premières lignes sur {total} ; restreignez "
                "avec `contains`",
            )
        )
    limits.append(
        pick(
            lang,
            "read as the published page shows it: hidden rows, columns and sheets are left "
            "out, header rows are joined into column names, labels keep their footnote letters",
            "lu tel que la page publiée l'affiche : lignes, colonnes et feuilles masquées "
            "exclues, lignes d'en-tête jointes en noms de colonnes, libellés avec leurs appels "
            "de note (en anglais, comme publiés)",
        )
    )
    return BudgetTable(
        **common,
        table=sheet,
        title=parsed.title,
        title_lines=parsed.title_lines,
        label_header=parsed.label_header,
        columns=parsed.columns,
        rows=[BudgetRow(label=r.label, section=r.section, values=r.values) for r in rows],
        total_rows=total,
        notes=parsed.notes,
        provenance=provenance(
            workbook.url,
            cached,
            f"{plan}, {workbook.resource_name}, sheet {sheet!r}"
            + (f": {parsed.title}" if parsed.title else "")
            + ".",
            pick(lang, "; ", " ; ").join(limits),
        ),
    )
