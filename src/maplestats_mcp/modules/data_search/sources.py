"""The catalogues data_search reads, one adapter each.

Every adapter calls the source module's own client function, so rate limits,
caching, the circuit breaker, publisher blocks and size caps are the module's.
Nothing here opens a connection of its own. A source either searches upstream
(portals and search APIs: `upstream=True`, the query is sent in the catalogue's
language) or lists a catalogue the module caches, which engine.py filters.
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib
import inspect
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from maplestats_mcp.modules.data_search.terms import upstream_query
from maplestats_mcp.shared.search_places import CITY_NAMES, normalize

# Rows asked of a source that searches upstream: enough to re-rank, small to send.
UPSTREAM_ROWS = 10


@dataclass(frozen=True)
class Query:
    text: str
    lang: str


@dataclass
class Candidate:
    """A row before ranking. `keywords` are matched but not shown."""

    id: str
    title: str
    tool: str
    arguments: dict[str, Any]
    kind: str = "dataset"
    description: str | None = None
    keywords: str = ""
    # Other names people use for this row, matched like its title.
    aliases: tuple[str, ...] = ()
    period: str | None = None
    url: str | None = None
    # No longer updated (an archived table, a publication's chart): ranked below.
    frozen: bool = False


@dataclass(frozen=True)
class Source:
    key: str
    group: str  # statcan, federal, provincial, city, international, tools
    fetch: Callable[[Query], Awaitable[list[Candidate]]]
    # A fetch tool of the source: the source is left out when the server has it switched off.
    tool: str
    modules: tuple[str, ...] = ()
    province: str | None = None
    city: str | None = None
    foreign: frozenset[str] = field(default_factory=frozenset)
    upstream: bool = False


def client(path: str) -> Any:
    """modules/<path>/client.py, imported only when it is searched."""
    return importlib.import_module(f"maplestats_mcp.modules.{path}.client")


# The clients the adapters call, imported before any deadline starts: a first
# import of this many modules takes seconds and would count against the sources.
CLIENTS = (
    "statcan.wds",
    "statcan.pumf",
    "statcan.surveys",
    "statcan.census_profile",
    "statcan.cimt",
    "statcan.sdmx_spaces",
    "statcan.lode",
    "statcan.geosuite",
    "boc",
    "cmhc",
    "cmhc.data_tables",
    "isq",
    "ab_economic",
    "bc_stats",
    "mb_stats",
    "sk_stats",
    "nl_stats",
    "nwt_stats",
    "on_fir",
    "nl_opendata",
    "ckan",
    "arcgis_hub",
    "socrata",
    "opendatasoft_vancouver",
    "aer",
    "bcer",
    "petrinex",
    "oeb",
    "cihi",
    "cihi.workforce",
    "cra_tax_stats",
    "dfo_landings",
    "eccc",
    "eccc.coverages",
    "eccc_datamart",
    "finance_canada",
    "gc_infobase",
    "ircc.monthly",
    "ircc.processing",
    "jobbank",
    "nfd",
    "nrcan_energy_use",
    "osfi",
    "phac_infobase",
    "pmprb",
    "research_awards",
    "proactive_disclosure",
    "telecom_prices",
    "borealis",
    "abs",
    "eurostat",
    "oecd",
    "imf",
    "ilo",
    "worldbank",
    "who",
    "ons",
    "fed",
    "ecb",
    "bis",
)


def import_clients() -> None:
    for path in CLIENTS:
        # A module that cannot be imported is reported by its own source when asked.
        with contextlib.suppress(Exception):
            client(path)


def _span(first: Any, last: Any) -> str | None:
    if not first and not last:
        return None
    return f"{str(first or '')[:10]} to {str(last or '')[:10]}".strip()


def _text(*parts: Any) -> str:
    out: list[str] = []
    for part in parts:
        if isinstance(part, (list, tuple)):
            out.extend(str(item) for item in part if item)
        elif part:
            out.append(str(part))
    return " ".join(out)


def listed(
    path: str,
    call: Callable[[Any, Query], Awaitable[Any]],
    attr: str,
    row: Callable[[Any, Query, Any], Candidate | None],
) -> Callable[[Query], Awaitable[list[Candidate]]]:
    """An adapter from a client call, the list its result holds, and a row builder."""

    async def fetch(query: Query) -> list[Candidate]:
        result = await call(client(path), query)
        rows = (row(item, query, result) for item in getattr(result, attr))
        return [candidate for candidate in rows if candidate is not None]

    return fetch


# ---- Statistics Canada and the Bank of Canada ----


def _cube(cube: Any, q: Query, _: Any) -> Candidate:
    title = (cube.cube_title_fr if q.lang == "fr" else cube.cube_title_en) or cube.cube_title_en
    other = cube.cube_title_en if q.lang == "fr" else cube.cube_title_fr
    return Candidate(
        str(cube.product_id),
        title,
        "wds_get_cube_metadata",
        {"product_id": cube.product_id},
        kind="table",
        description="Archived table." if cube.archived else None,
        frozen=cube.archived,
        keywords=_text(other),
        period=_span(cube.cube_start_date, cube.cube_end_date),
    )


# The Labour Force Survey's headline tables are titled "Labour force
# characteristics": no word of "unemployment rate" is in the title that answers it.
_LFS_QUESTION = re.compile(
    r"unemployment(?! insurance)|(?<!assurance )(?<!assurance-)chomage"
    r"|employment rate|participation rate|taux d emploi|taux d activite"
)
_LFS_TABLES = ("14-10-0287", "14-10-0017")
_LFS_NAMES = (
    "unemployment rate",
    "employment rate",
    "participation rate",
    "taux de chômage",
    "taux d'emploi",
    "taux d'activité",
)


async def statcan_tables(q: Query) -> list[Candidate]:
    # Its own title search reads both languages and leaves place names to the table.
    wds = client("statcan.wds")
    rows: list[Candidate] = []
    if _LFS_QUESTION.search(normalize(q.text)):
        for number in _LFS_TABLES:
            found = await wds.search_cubes(number, limit=1)
            for cube in found.cubes:
                row = _cube(cube, q, found)
                row.aliases = _LFS_NAMES
                rows.append(row)
    result = await wds.search_cubes(q.text, limit=15)
    listed_ids = {row.id for row in rows}
    return rows + [
        _cube(cube, q, result) for cube in result.cubes if str(cube.product_id) not in listed_ids
    ]


# The Bank publishes each chart of a report or speech as its own series, dated in
# the name (SAN_FONT20250113_C4_S1, FSR_2022_C1A_S3, MPR_2026M10_ACM_DECOMP).
_BOC_CHART = re.compile(r"20\d{6}|20\d\dM\d\d|_20\d\d_")


def _series(item: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        item.name,
        item.label,
        "boc_get_observations",
        {"series_names": [item.name], "recent": 12},
        kind="series",
        description=item.description,
        period=f"to {item.last_observation}" if item.last_observation else None,
        frozen=bool(_BOC_CHART.search(item.name)),
    )


def _group(item: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        item.name,
        item.label,
        "boc_get_group_observations",
        {"group_name": item.name, "recent": 12},
        kind="table",
        description=item.description,
        frozen=bool(_BOC_CHART.search(item.name)),
    )


async def boc(q: Query) -> list[Candidate]:
    module = client("boc")
    series, groups = await asyncio.gather(module.list_series(q.lang), module.list_groups(q.lang))
    return [_series(s, q, None) for s in series.series] + [
        _group(g, q, None) for g in groups.groups
    ]


def _pumf(product: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        product.catalogue_number,
        product.title,
        "statcan_pumf_list_files",
        {"catalogue_number": product.catalogue_number},
        description=product.description,
        keywords="microdata PUMF microdonnees",
        url=product.url,
    )


async def statcan_pumf(q: Query) -> list[Candidate]:
    words = upstream_query(q.text, q.lang)
    result = await client("statcan.pumf").search(words, lang=q.lang, limit=UPSTREAM_ROWS)
    if any(not product.catalogue_number for product in result.products):
        # StatCan's search is closed and the module answered from ODESI's deposits,
        # which have no catalogue number: list them by their Borealis identifier.
        deposits = await client("borealis").search_odesi_datasets(
            words, collection="pumfs", limit=UPSTREAM_ROWS, lang=q.lang
        )
        return [_odesi(d, q, deposits) for d in deposits.datasets]
    return [_pumf(product, q, result) for product in result.products]


def _survey(item: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        str(item.survey_id),
        item.name,
        "statcan_surveys_get_survey_metadata",
        {"survey_id": item.survey_id},
        keywords="survey enquete",
    )


def _characteristic(item: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        str(item.code),
        item.name,
        "statcan_census_profile_get_data",
        {"characteristic_codes": [item.code]},
        kind="indicator",
        keywords="census recensement 2021 profile",
        period="2021",
    )


def _commodity(item: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        item.code,
        item.description,
        "cimt_get_series",
        {"direction": "exports", "hs_code": item.code},
        kind="series",
        keywords="trade commodity exports imports commerce marchandise HS",
    )


async def statcan_trade(q: Query) -> list[Candidate]:
    result = await client("statcan.cimt").search_commodities(
        upstream_query(q.text, q.lang), lang=q.lang, limit=UPSTREAM_ROWS
    )
    return [_commodity(item, q, result) for item in result.commodities]


def _sdmx_space(space: str) -> Callable[[Query], Awaitable[list[Candidate]]]:
    async def fetch(q: Query) -> list[Candidate]:
        result = await client("statcan.sdmx_spaces").search_flows(
            space, upstream_query(q.text, "en"), limit=UPSTREAM_ROWS, lang=q.lang
        )
        return [
            Candidate(
                hit.flow,
                hit.name,
                "sdmx_space_get_structure",
                {"flow": hit.flow, "space": space},
                kind="table",
                description=hit.description,
                keywords=_text(hit.dimensions),
            )
            for hit in result.flows
        ]

    return fetch


def _lode(db: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        db.key,
        db.title,
        "statcan_lode_list_files",
        {"database": db.key},
        description=db.description,
        keywords=_text(db.group),
        url=db.page_url,
    )


def _geosuite(table: Any, q: Query, result: Any) -> Candidate:
    return Candidate(
        table.table,
        table.title,
        "statcan_geosuite_describe_table",
        {"year": result.year, "table": table.table},
        kind="table",
        keywords="census geography GeoSuite geographie",
        url=table.url,
    )


# ---- Housing ----


async def cmhc(q: Query) -> list[Candidate]:
    result = await client("cmhc").list_categories(lang=q.lang)
    rental = "Logements locatifs" if q.lang == "fr" else "Rental housing"
    return [
        Candidate(
            f"{c.category_level_1}/{c.category_level_2}",
            f"{c.category_level_1}: {c.category_level_2}",
            "cmhc_get_table_options",
            {"category_level_1": c.category_level_1, "category_level_2": c.category_level_2},
            kind="table",
            keywords="housing CMHC logement SCHL",
            # CMHC's "Primary Rental Market" is the general rental stock; without this name
            # a French question on "logements locatifs" ranked seniors' housing first.
            aliases=(f"{rental}: {c.category_level_2}",)
            if c.category_level_1 in ("Primary Rental Market", "Marché locatif primaire")
            else (),
        )
        for c in result.categories
    ]


async def cmhc_data_tables(q: Query) -> list[Candidate]:
    module = client("cmhc.data_tables")
    constants = importlib.import_module("maplestats_mcp.modules.cmhc.data_tables.constants")
    results = await asyncio.gather(
        *(module.list_tables(category, lang=q.lang) for category in constants.KNOWN_CATEGORIES)
    )
    return [
        Candidate(
            t.slug,
            t.title,
            "cmhc_dt_get_table",
            {"category": t.category, "slug": t.slug},
            kind="table",
            keywords=_text("housing logement", t.category, t.english_slug),
        )
        for result in results
        for t in result.tables
    ]


# ---- Provinces and territories ----


async def isq(q: Query) -> list[Candidate]:
    result = await client("isq").search_tables(
        upstream_query(q.text, "both"), lang=q.lang, limit=UPSTREAM_ROWS
    )
    return [
        Candidate(str(t.table), t.title, "isq_get_table", {"table": t.table}, "table", url=t.url)
        for t in result.tables
    ]


async def ab_economic(q: Query) -> list[Candidate]:
    module = client("ab_economic")
    tables = await module.list_tables(None, q.lang)
    indicators = await module.list_indicators(q.lang)
    return [
        Candidate(
            t.table,
            t.table.replace("_", " "),
            "ab_economic_get_data",
            {"table": t.table},
            kind="table",
            keywords=_text("Alberta economy", t.statcan_pid),
        )
        for t in tables.tables
    ] + [
        Candidate(
            i.name,
            i.name,
            "ab_economic_get_indicator_series",
            {"indicator": i.name},
            kind="indicator",
            keywords=_text("Alberta", i.topic),
            url=i.page_url,
        )
        for i in indicators.indicators
    ]


def _file(tool: str, province: str) -> Callable[[Any, Query, Any], Candidate]:
    def row(f: Any, q: Query, _: Any) -> Candidate:
        key = {"url": f.url}
        if tool == "sk_stats_read_file":
            key = {"format_id": f.format_id}
        context = " - ".join(
            str(part)
            for part in (
                getattr(f, "dataset_title", None),
                getattr(f, "product", None),
                getattr(f, "topic", None),
                getattr(f, "section", None),
                getattr(f, "report_type", None),
                getattr(f, "context", None),
            )
            if part
        )
        return Candidate(
            str(key.get("format_id") or f.url),
            f.title,
            tool,
            key,
            kind="file",
            description=context or None,
            keywords=_text(province, getattr(f, "indicators", None)),
            url=f.url if hasattr(f, "url") else None,
        )

    return row


def _files(path: str, tool: str, province: str, limit: int) -> Callable[..., Any]:
    async def fetch(q: Query) -> list[Candidate]:
        # These clients page their file list; read page by page up to four pages.
        module, out = client(path), []
        row = _file(tool, province)
        for page in range(4):
            result = await module.list_files(limit=limit, offset=page * limit)
            out += [row(f, q, result) for f in result.files]
            if len(result.files) < limit:
                break
        return out

    return fetch


async def nwt_stats(q: Query) -> list[Candidate]:
    result = await client("nwt_stats").search_files(
        upstream_query(q.text, "en"), limit=UPSTREAM_ROWS, lang=q.lang
    )
    row = _file("nwt_stats_read_file", "Northwest Territories")
    return [row(f, q, result) for f in result.files]


async def mb_indicators(q: Query) -> list[Candidate]:
    result = await client("mb_stats").list_indicators(lang=q.lang)
    return [
        Candidate(
            str(i.id),
            i.title,
            "mb_stats_list_files",
            {"indicator": i.id},
            kind="indicator",
            description=i.summary,
            keywords=_text("Manitoba", i.category, i.subcategory),
            period=i.reference_period,
            url=i.page_url,
        )
        for i in result.indicators
    ]


def _on_line(line: Any, q: Query, result: Any) -> Candidate:
    return Candidate(
        line.slc,
        _text(line.schedule_name, "-", line.line_desc, "-", line.column_desc),
        "on_fir_compare",
        {"slc": line.slc},
        kind="series",
        keywords="Ontario municipal finance municipalite",
        period=str(result.year),
    )


async def on_fir(q: Query) -> list[Candidate]:
    result = await client("on_fir").search_lines(
        upstream_query(q.text, "en"), limit=UPSTREAM_ROWS, lang=q.lang
    )
    return [_on_line(line, q, result) for line in result.lines]


async def nl_opendata(q: Query) -> list[Candidate]:
    result = await client("nl_opendata").search_datasets(
        upstream_query(q.text, "en"), limit=UPSTREAM_ROWS, lang=q.lang
    )
    return [
        Candidate(
            str(d.id),
            d.title,
            "nl_opendata_get_dataset",
            {"dataset_id": str(d.id)},
            keywords=_text(d.publisher),
            url=d.landing_page_url,
        )
        for d in result.datasets
    ]


def _ckan(
    portal: str, language: str, fq: str | None = None
) -> Callable[[Query], Awaitable[list[Candidate]]]:
    async def fetch(q: Query) -> list[Candidate]:
        wanted = q.lang if language == "bilingual" else language
        result = await client("ckan").search_datasets(
            portal, upstream_query(q.text, wanted), fq=fq, rows=UPSTREAM_ROWS, lang=q.lang
        )
        return [
            Candidate(
                p.name or p.id,
                p.title or p.name,
                "ckan_get_dataset",
                {"portal": portal, "dataset_id": p.name or p.id},
                description=p.notes_excerpt,
                keywords=_text(p.tags, p.organization_title, p.resource_formats),
                url=p.landing_page_url,
            )
            for p in result.packages
        ]

    return fetch


def _arcgis(portal: str, bilingual: bool) -> Callable[[Query], Awaitable[list[Candidate]]]:
    async def fetch(q: Query) -> list[Candidate]:
        language = q.lang if bilingual else "en"
        result = await client("arcgis_hub").search_datasets(
            portal, upstream_query(q.text, language), limit=UPSTREAM_ROWS, lang=q.lang
        )
        return [
            Candidate(
                i.id,
                i.title,
                "arcgis_hub_get_dataset",
                {"portal": portal, "item_id": i.id},
                description=i.description_excerpt,
                keywords=_text(i.tags, i.categories, i.owner),
                url=i.landing_page_url,
            )
            for i in result.items
        ]

    return fetch


def _socrata(portal: str) -> Callable[[Query], Awaitable[list[Candidate]]]:
    async def fetch(q: Query) -> list[Candidate]:
        result = await client("socrata").search_datasets(
            portal, upstream_query(q.text, "en"), limit=UPSTREAM_ROWS, lang=q.lang
        )
        return [
            Candidate(
                d.id,
                d.name,
                "socrata_get_dataset",
                {"portal": portal, "dataset_id": d.id},
                description=d.description_excerpt,
                keywords=_text(d.category, d.tags),
                url=d.landing_page_url or d.permalink,
            )
            for d in result.datasets
        ]

    return fetch


async def vancouver(q: Query) -> list[Candidate]:
    result = await client("opendatasoft_vancouver").search_datasets(
        upstream_query(q.text, "en"), limit=UPSTREAM_ROWS, lang=q.lang
    )
    return [
        Candidate(
            d.id,
            d.title,
            "opendatasoft_vancouver_get_dataset",
            {"dataset_id": d.id},
            description=d.description_excerpt,
            keywords=_text(d.theme, d.keyword),
            url=d.landing_page_url,
        )
        for d in result.datasets
    ]


# ---- Federal departments ----


def _cihi(i: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        i.slug,
        i.name,
        "cihi_get_indicator_data",
        {"indicator": i.slug},
        kind="indicator",
        keywords=_text("health sante", i.english_slug),
        url=i.url,
    )


def _workbook(w: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        w.id,
        w.title,
        "cihi_workforce_list_tables",
        {"workbook": w.id},
        description=w.description,
        keywords=_text("health workforce main-d'oeuvre sante", w.topic),
        url=w.url,
    )


async def cra_tax(q: Query) -> list[Candidate]:
    module = client("cra_tax_stats")
    result = await module.list_tables("t1_final", None, q.lang)
    year = max(e.tax_year for e in result.editions)
    return [
        Candidate(
            str(table),
            str(title),
            "cra_tax_stats_get_t1_table",
            {"tax_year": year, "table": int(table)},
            kind="table",
            keywords="income tax return T1 impot revenu declaration",
            period=f"tax year {year}",
        )
        for table, title in result.table_titles.items()
    ]


def _landing(t: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        str(t.fishery),
        t.title,
        "dfo_landings_get_landings",
        {"fishery": t.fishery},
        kind="table",
        keywords="fisheries landings peche debarquements",
        period=_span(t.first_year, t.last_year),
        url=t.dataset_url,
    )


def _collection(tool: str) -> Callable[[Any, Query, Any], Candidate]:
    def row(c: Any, q: Query, _: Any) -> Candidate:
        return Candidate(
            c.id,
            c.title,
            tool,
            {"collection_id": c.id},
            description=getattr(c, "description", None),
            keywords=_text(
                "weather climate meteo climat",
                getattr(c, "keywords", None),
                getattr(c, "variables", None),
                getattr(c, "family", None),
            ),
        )

    return row


async def eccc_climate(q: Query) -> list[Candidate]:
    result = await client("eccc.coverages").search_coverages(
        upstream_query(q.text, "en"), limit=UPSTREAM_ROWS, lang=q.lang
    )
    row = _collection("eccc_coverages_describe")
    return [row(c, q, result) for c in result.collections]


async def eccc_datamart(q: Query) -> list[Candidate]:
    result = await client("eccc_datamart").search(
        upstream_query(q.text, "en"), limit=UPSTREAM_ROWS, lang=q.lang
    )
    return [
        Candidate(
            h.path,
            h.title or h.path,
            "eccc_datamart_browse",
            {"path": h.path},
            kind="dataset",
            keywords=_text("environment environnement", h.topic, h.other_title, h.path),
            url=h.browse_url,
        )
        for h in result.hits
    ]


def _frt(t: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        str(t.number),
        t.title,
        "finance_frt_get_table",
        {"table": t.number},
        kind="table",
        description=t.part,
        keywords=_text("fiscal reference tables finances budget debt deficit", t.columns),
        period=_span(t.first_row, t.last_row),
    )


def _infobase(f: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        f.resource_id,
        f.name,
        "gc_infobase_query",
        {"resource_id": f.resource_id},
        kind="table",
        description=f.description,
        keywords="federal government spending FTE depenses effectifs",
        url=f.url,
    )


def _ircc(t: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        t.table_id,
        t.title,
        "ircc_monthly_query",
        # One total per year: every table answers that in full.
        {"table_id": t.table_id, "group_by": [], "period": "year"},
        kind="table",
        keywords=_text("immigration IRCC permits", t.dataset),
        url=t.csv_url,
    )


async def jobbank(q: Query) -> list[Candidate]:
    result = await client("jobbank").search_occupations(
        upstream_query(q.text, q.lang), UPSTREAM_ROWS, None, q.lang
    )
    return [
        Candidate(
            str(m.noc_code),
            (m.title_fr if q.lang == "fr" else m.title_en) or m.title_en,
            "jobbank_get_wages",
            {"noc": str(m.noc_code)},
            kind="series",
            keywords="wages occupation salaire profession NOC CNP",
            period=m.reference_period,
        )
        for m in result.matches
    ]


def _nfd(t: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        t.table_id,
        t.title,
        "nfd_describe_table",
        {"table_id": t.table_id},
        kind="table",
        keywords=_text("forest forestry foret", t.section),
        url=t.csv_url,
    )


async def nrcan_energy_use(q: Query) -> list[Candidate]:
    module = client("nrcan_energy_use")
    products = await module.list_products(q.lang)
    # The survey tables; the Comprehensive database is listed per sector and place.
    results = [await module.list_tables(p.product, lang=q.lang) for p in products.surveys]
    return [
        Candidate(
            t.table_key,
            t.title,
            "nrcan_energy_use_get_table",
            {"table_key": t.table_key},
            kind="table",
            keywords="energy use efficiency consommation d'energie",
        )
        for result in results
        for t in result.tables
    ]


def _oeb(d: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        d.slug,
        d.title,
        "oeb_describe_dataset",
        {"dataset": d.slug},
        description=d.description,
        keywords="Ontario Energy Board utilities electricity natural gas",
        url=d.page_url,
    )


def _phac(d: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        d.id,
        d.title,
        "phac_infobase_describe_dataset",
        {"dataset_id": d.id},
        description=d.description,
        keywords=_text("public health sante publique", d.topic_label),
        url=d.dashboard_url or d.file_url,
    )


def _pmprb(t: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        f"{t.year}/{t.index}",
        _text(t.label, t.subtitle),
        "pmprb_get_report_table",
        {"year": t.year, "table": str(t.index)},
        kind="table",
        keywords=_text("patented medicine drug prices medicaments brevetes", t.section, t.columns),
        period=str(t.year),
    )


async def pmprb(q: Query) -> list[Candidate]:
    module = client("pmprb")
    listing = await module.list_report_tables(lang=q.lang)
    year = max(report.year for report in listing.reports)
    result = await module.list_report_tables(year, lang=q.lang)
    return [_pmprb(t, q, result) for t in result.tables]


def _osfi(r: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        r.return_id,
        r.title,
        "osfi_search_data_points",
        # All its data points: the default 50 would be a cut list.
        {"return_id": r.return_id, "limit": 1000},
        kind="table",
        keywords=_text("osfi bsif financial return bank insurer releve financier", r.return_id),
        period=_span(r.first_period, r.last_period or "present"),
        url=r.url,
        frozen=r.last_period is not None,
    )


def _awards(f: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        f.name,
        f"{f.council.upper()} research awards {f.fiscal_year_label}",
        "research_awards_search",
        {"councils": [f.council], "fiscal_year": f.fiscal_year},
        kind="file",
        keywords="research grants funding subventions recherche",
        period=f.fiscal_year_label,
        url=f.url,
    )


def _disclosure(d: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        d.dataset,
        d.title,
        f"disclosure_search_{d.dataset}",
        {},
        keywords="proactive disclosure contracts grants travel hospitality divulgation contrats",
        url=d.dataset_url,
    )


async def telecom(q: Query) -> list[Candidate]:
    module = client("telecom_prices")
    constants = importlib.import_module("maplestats_mcp.modules.telecom_prices.constants")
    results = await asyncio.gather(
        *(module.list_market_tables(sector, lang=q.lang) for sector in constants.SECTORS)
    )
    return [
        Candidate(
            t.table_id,
            t.title or t.label,
            "telecom_get_market_table",
            {"table": t.table_id, "sector": result.sector},
            kind="table",
            keywords=_text("telecom mobile internet CRTC", result.sector, t.label),
            url=result.dataset_url,
        )
        for result in results
        for t in result.tables
    ]


def _aer(t: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        str(t.table),
        t.title,
        "aer_st98_get_table",
        {"table": t.table},
        kind="table",
        keywords=_text("Alberta energy oil gas reserves outlook petrole", t.heading, t.series),
        period=_span(t.first_year, t.last_year),
    )


def _bcer(f: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        f.name,
        f.title or f.name,
        "bcer_list_files",
        {},
        kind="file",
        keywords="British Columbia Energy Regulator oil gas wells petroleum",
        url=f.url,
    )


def _petrinex(f: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        f"{f.jurisdiction}/{f.name}",
        f.title or f.name,
        "petrinex_list_files",
        {"jurisdiction": f.jurisdiction},
        kind="file",
        keywords="oil gas wells facilities volumes Alberta Saskatchewan petrole",
        url=f.url,
    )


def _odesi(d: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        d.persistent_id,
        d.title,
        "borealis_odesi_get_dataset",
        {"persistent_id": d.persistent_id},
        description=d.description,
        keywords=_text(d.keywords, d.producers, d.collection),
        url=d.url,
    )


async def borealis(q: Query) -> list[Candidate]:
    result = await client("borealis").search_odesi_datasets(
        upstream_query(q.text, "en"), limit=UPSTREAM_ROWS, lang=q.lang
    )
    return [_odesi(d, q, result) for d in result.datasets]


def _application(t: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        t.type_id,
        t.label,
        "ircc_processing_get_time",
        {"application_type": t.type_id},
        kind="series",
        keywords=_text("immigration processing time delai de traitement", t.category_label),
    )


# ---- International ----


def _catalogue(
    path: str,
    tool: str,
    argument: str = "dataset",
    identifier: str = "id",
    name: str = "name",
    keywords: str = "",
    attr: str = "datasets",
) -> Callable[[Query], Awaitable[list[Candidate]]]:
    """An English-language search or catalogue with an id, a name and a fetch tool."""

    async def fetch(q: Query) -> list[Candidate]:
        module = client(path)
        text = upstream_query(q.text, "en")
        if attr == "indicators":
            result = await module.search_indicators(text, limit=UPSTREAM_ROWS, lang=q.lang)
        else:
            result = await module.search_datasets(text, limit=UPSTREAM_ROWS, lang=q.lang)
        return [
            Candidate(
                str(getattr(item, identifier)),
                getattr(item, name),
                tool,
                {argument: str(getattr(item, identifier))},
                kind="indicator" if attr == "indicators" else "dataset",
                description=getattr(item, "description", None),
                keywords=keywords,
                period=_span(getattr(item, "data_start", None), getattr(item, "data_end", None)),
            )
            for item in getattr(result, attr)
        ]

    return fetch


def _ecb(d: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        d.id,
        d.name,
        "ecb_describe_dataset",
        {"dataset": d.id},
        description=d.description,
        keywords="euro area European Central Bank",
    )


def _bis(d: Any, q: Query, _: Any) -> Candidate:
    return Candidate(
        d.id,
        d.name,
        "bis_describe_dataset",
        {"dataset": d.id},
        description=d.description,
        keywords="Bank for International Settlements",
    )


async def ons(q: Query) -> list[Candidate]:
    result = await client("ons").search_series(
        upstream_query(q.text, "en"), limit=UPSTREAM_ROWS, lang=q.lang
    )
    return [
        Candidate(
            s.series_id,
            s.title,
            "ons_get_series",
            {"series_id": s.series_id, "dataset": s.dataset},
            kind="series",
            keywords="United Kingdom UK ONS",
            url=s.url,
        )
        for s in result.series
    ]


async def fed(q: Query) -> list[Candidate]:
    result = await client("fed").search_series(
        upstream_query(q.text, "en"), limit=UPSTREAM_ROWS, lang=q.lang
    )
    return [
        Candidate(
            s.series_id,
            s.description,
            "fed_get_series",
            {"release": s.release, "series": s.series_id},
            kind="series",
            description=s.long_description,
            keywords="United States Federal Reserve US",
            period=_span(s.first_date, s.last_date),
        )
        for s in result.series
    ]


# ---- The registry ----


def _plain(
    path: str, function: str, *args: Any, lang: bool = True, **kwargs: Any
) -> Callable[[Any, Query], Awaitable[Any]]:
    """`client.<function>(*args, lang=query.lang, **kwargs)`."""

    async def call(module: Any, q: Query) -> Any:
        extra = {"lang": q.lang} if lang else {}
        result = getattr(module, function)(*args, **kwargs, **extra)
        return await result if inspect.isawaitable(result) else result

    return call


def _national() -> list[Source]:
    def one(
        key: str,
        path: str,
        function: str,
        attr: str,
        row: Callable[[Any, Query, Any], Candidate | None],
        tool: str,
        *args: Any,
        group: str = "federal",
        **kwargs: Any,
    ) -> Source:
        call = _plain(path, function, *args, **kwargs)
        module = (path.split(".")[0],)
        return Source(key, group, listed(path, call, attr, row), tool, module)

    stat = "statcan"
    return [
        Source(
            "statcan",
            stat,
            statcan_tables,
            "wds_get_cube_metadata",
            ("statcan",),
            upstream=True,
        ),
        Source(
            "statcan_trade", stat, statcan_trade, "cimt_get_series", ("statcan",), upstream=True
        ),
        Source("sdmx:ccei", stat, _sdmx_space("ccei"), "sdmx_space_get_data", upstream=True),
        Source(
            "sdmx:stcshared", stat, _sdmx_space("stcshared"), "sdmx_space_get_data", upstream=True
        ),
        Source(
            "statcan_pumf",
            stat,
            statcan_pumf,
            "statcan_pumf_list_files",
            ("statcan",),
            upstream=True,
        ),
        one(
            "statcan_surveys",
            "statcan.surveys",
            "search_surveys",
            "surveys",
            _survey,
            "statcan_surveys_get_survey_metadata",
            "",
            group=stat,
            limit=300,
        ),
        one(
            "statcan_census",
            "statcan.census_profile",
            "search_characteristic",
            "matches",
            _characteristic,
            "statcan_census_profile_get_data",
            "",
            group=stat,
            limit=200,
        ),
        one(
            "statcan_lode",
            "statcan.lode",
            "list_databases",
            "databases",
            _lode,
            "statcan_lode_list_files",
            group=stat,
        ),
        one(
            "statcan_geosuite",
            "statcan.geosuite",
            "list_tables",
            "tables",
            _geosuite,
            "statcan_geosuite_describe_table",
            2021,
            group=stat,
        ),
        Source("boc", "federal", boc, "boc_get_observations", ("boc",)),
        Source("cmhc", "federal", cmhc, "cmhc_get_table_data", ("cmhc",)),
        Source("cmhc_tables", "federal", cmhc_data_tables, "cmhc_dt_get_table", ("cmhc",)),
        Source(
            "ckan:federal",
            "federal",
            _ckan("federal", "bilingual"),
            "ckan_get_dataset",
            ("ckan",),
            upstream=True,
        ),
        Source(
            "cer",
            "federal",
            _ckan("federal", "bilingual", "organization:cer-rec"),
            "cer_query_file",
            ("cer",),
            upstream=True,
        ),
        one(
            "cihi", "cihi", "search_indicators", "indicators", _cihi, "cihi_get_indicator_data", ""
        ),
        one(
            "cihi_workforce",
            "cihi.workforce",
            "list_workbooks",
            "workbooks",
            _workbook,
            "cihi_workforce_get_table",
        ),
        Source("cra_tax", "federal", cra_tax, "cra_tax_stats_get_t1_table", ("cra_tax_stats",)),
        one(
            "dfo_landings",
            "dfo_landings",
            "list_tables",
            "tables",
            _landing,
            "dfo_landings_get_landings",
        ),
        one(
            "eccc",
            "eccc",
            "list_collections",
            "collections",
            _collection("eccc_get_collection"),
            "eccc_query_items",
        ),
        Source(
            "eccc_climate",
            "federal",
            eccc_climate,
            "eccc_coverages_get_data",
            ("eccc",),
            upstream=True,
        ),
        Source(
            "eccc_datamart",
            "federal",
            eccc_datamart,
            "eccc_datamart_read_file",
            ("eccc_datamart",),
            upstream=True,
        ),
        one(
            "finance_frt",
            "finance_canada",
            "list_frt_tables",
            "tables",
            _frt,
            "finance_frt_get_table",
        ),
        one(
            "gc_infobase",
            "gc_infobase",
            "list_files",
            "files",
            _infobase,
            "gc_infobase_query",
            None,
        ),
        one("ircc_monthly", "ircc.monthly", "list_tables", "tables", _ircc, "ircc_monthly_query"),
        one(
            "ircc_processing",
            "ircc.processing",
            "list_application_types",
            "types",
            _application,
            "ircc_processing_get_time",
            None,
        ),
        Source("jobbank", "federal", jobbank, "jobbank_get_wages", ("jobbank",), upstream=True),
        one("nfd", "nfd", "list_tables", "tables", _nfd, "nfd_query_table"),
        Source(
            "nrcan_energy_use",
            "federal",
            nrcan_energy_use,
            "nrcan_energy_use_get_table",
            ("nrcan_energy_use",),
        ),
        one("osfi", "osfi", "list_returns", "returns", _osfi, "osfi_get_data"),
        one("phac", "phac_infobase", "list_datasets", "datasets", _phac, "phac_infobase_query"),
        Source("pmprb", "federal", pmprb, "pmprb_get_report_table", ("pmprb",)),
        one(
            "research_awards",
            "research_awards",
            "list_files",
            "files",
            _awards,
            "research_awards_search",
        ),
        one(
            "disclosure",
            "proactive_disclosure",
            "list_datasets",
            "datasets",
            _disclosure,
            "disclosure_search_contracts",
        ),
        Source("telecom", "federal", telecom, "telecom_get_market_table", ("telecom_prices",)),
        Source(
            "borealis",
            "federal",
            borealis,
            "borealis_odesi_get_dataset",
            ("borealis",),
            upstream=True,
        ),
    ]


def _provincial() -> list[Source]:
    ckan_constants = importlib.import_module("maplestats_mcp.modules.ckan.constants")
    p = "provincial"
    out = [
        Source("isq", p, isq, "isq_get_table", ("isq",), province="Quebec", upstream=True),
        Source(
            "ab_economic",
            p,
            ab_economic,
            "ab_economic_get_data",
            ("ab_economic",),
            province="Alberta",
        ),
        Source(
            "bc_stats",
            p,
            _files("bc_stats", "bc_stats_read_file", "British Columbia", 200),
            "bc_stats_read_file",
            ("bc_stats",),
            province="British Columbia",
        ),
        Source(
            "mb_stats", p, mb_indicators, "mb_stats_read_file", ("mb_stats",), province="Manitoba"
        ),
        Source(
            "mb_stats_files",
            p,
            _files("mb_stats", "mb_stats_read_file", "Manitoba", 200),
            "mb_stats_read_file",
            ("mb_stats",),
            province="Manitoba",
        ),
        Source(
            "sk_stats",
            p,
            _files("sk_stats", "sk_stats_read_file", "Saskatchewan", 200),
            "sk_stats_read_file",
            ("sk_stats",),
            province="Saskatchewan",
        ),
        Source(
            "nl_stats",
            p,
            _files("nl_stats", "nl_stats_read_file", "Newfoundland and Labrador", 200),
            "nl_stats_read_file",
            ("nl_stats",),
            province="Newfoundland and Labrador",
        ),
        Source(
            "nwt_stats",
            p,
            nwt_stats,
            "nwt_stats_read_file",
            ("nwt_stats",),
            province="Northwest Territories",
            upstream=True,
        ),
        Source(
            "nl_opendata",
            p,
            nl_opendata,
            "nl_opendata_get_dataset",
            ("nl_opendata",),
            province="Newfoundland and Labrador",
            upstream=True,
        ),
        Source(
            "on_fir", p, on_fir, "on_fir_compare", ("on_fir",), province="Ontario", upstream=True
        ),
        Source(
            "aer",
            p,
            listed("aer", _plain("aer", "list_st98_tables"), "tables", _aer),
            "aer_st98_get_table",
            ("aer",),
            province="Alberta",
        ),
        Source(
            "bcer",
            p,
            listed("bcer", _plain("bcer", "list_files"), "files", _bcer),
            "bcer_list_files",
            ("bcer",),
            province="British Columbia",
        ),
        Source(
            "petrinex",
            p,
            listed("petrinex", _plain("petrinex", "list_files"), "infrastructure", _petrinex),
            "petrinex_get_volumes",
            ("petrinex",),
            province="Alberta",
        ),
        Source(
            "oeb",
            p,
            listed("oeb", _plain("oeb", "list_datasets"), "datasets", _oeb),
            "oeb_query_dataset",
            ("oeb",),
            province="Ontario",
        ),
    ]
    provinces = {
        "on": "Ontario",
        "bc": "British Columbia",
        "ab": "Alberta",
        "qc": "Quebec",
        "nt": "Northwest Territories",
    }
    for key, province in provinces.items():
        language = ckan_constants.PORTALS[key].content_language
        out.append(
            Source(
                f"ckan:{key}",
                p,
                _ckan(key, language),
                "ckan_get_dataset",
                ("ckan",),
                province=province,
                upstream=True,
            )
        )
    for key, province in (("ns", "Nova Scotia"), ("nb", "New Brunswick")):
        out.append(
            Source(
                f"socrata:{key}",
                p,
                _socrata(key),
                "socrata_get_dataset",
                ("socrata",),
                province=province,
                upstream=True,
            )
        )
    return out


# Provincial and territorial ArcGIS Hub sites; every other Hub portal is a city's
# or a regional body's, asked only when the query names its place.
HUB_PROVINCES: dict[str, str | None] = {
    "mb": "Manitoba",
    "sk": "Saskatchewan",
    "pe": "Prince Edward Island",
    "nl_geohub": "Newfoundland and Labrador",
    "nl_water": "Newfoundland and Labrador",
    "ontario_geohub": "Ontario",
    "alberta_geological_survey": "Alberta",
    "ntgs": "Northwest Territories",
    "ntgs_datahub": "Northwest Territories",
    "bc_energy_regulator": "British Columbia",
    "parks_canada": None,
}
# Portals named for more than their city: the city label each also answers for.
PORTAL_CITIES: dict[str, str] = {
    "toronto_police": "Toronto",
    "ottawa_police": "Ottawa",
    "metro_vancouver": "Vancouver",
    "niagara": "Niagara Region",
    "conservation_halton": "Halton Region",
    "emrb": "Edmonton",
    "grande_prairie_county": "Grande Prairie",
}


def _city_of(key: str) -> str:
    """The place a city portal answers for, as search_places names it."""
    if key in PORTAL_CITIES:
        return PORTAL_CITIES[key]
    plain = key.replace("_", " ")
    if plain in CITY_NAMES:
        return CITY_NAMES[plain][0]
    return plain.title()


def _cities() -> list[Source]:
    hub_constants = importlib.import_module("maplestats_mcp.modules.arcgis_hub.constants")
    out = [
        Source(
            "opendatasoft_vancouver",
            "city",
            vancouver,
            "opendatasoft_vancouver_query_records",
            ("opendatasoft_vancouver",),
            province="British Columbia",
            city="Vancouver",
            upstream=True,
        ),
    ]
    for key, province in (
        ("calgary", "Alberta"),
        ("edmonton", "Alberta"),
        ("winnipeg", "Manitoba"),
    ):
        out.append(
            Source(
                f"socrata:{key}",
                "city",
                _socrata(key),
                "socrata_get_dataset",
                ("socrata",),
                province=province,
                city=_city_of(key),
                upstream=True,
            )
        )
    ckan_constants = importlib.import_module("maplestats_mcp.modules.ckan.constants")
    for key, province in (
        ("toronto", "Ontario"),
        ("montreal", "Quebec"),
        ("regina", "Saskatchewan"),
        ("niagara", "Ontario"),
    ):
        language = ckan_constants.PORTALS[key].content_language
        out.append(
            Source(
                f"ckan:{key}",
                "city",
                _ckan(key, language),
                "ckan_get_dataset",
                ("ckan",),
                province=province,
                city=_city_of(key),
                upstream=True,
            )
        )
    for key, portal in hub_constants.PORTALS.items():
        adapter = _arcgis(key, portal.bilingual_content)
        if key in HUB_PROVINCES:
            out.append(
                Source(
                    f"arcgis_hub:{key}",
                    "provincial",
                    adapter,
                    "arcgis_hub_get_dataset",
                    ("arcgis_hub",),
                    province=HUB_PROVINCES[key],
                    upstream=True,
                )
            )
        else:
            out.append(
                Source(
                    f"arcgis_hub:{key}",
                    "city",
                    adapter,
                    "arcgis_hub_get_dataset",
                    ("arcgis_hub",),
                    city=_city_of(key),
                    upstream=True,
                )
            )
    return out


def _international() -> list[Source]:
    us = frozenset({"us", "usa", "fed", "federal", "reserve", "united", "state", "etat", "unis"})
    uk = frozenset({"uk", "ons", "britain", "british", "kingdom", "royaume", "uni"})
    euro = frozenset(
        {"euro", "europe", "european", "eu", "eurozone", "europeen", "ecb", "eurostat"}
    )
    australia = frozenset({"australia", "australian", "australie", "abs"})
    any_ = frozenset(
        {
            "world",
            "international",
            "global",
            "countries",
            "country",
            "oecd",
            "mondial",
            "monde",
            "pays",
            "ocde",
        }
    )

    def one(key: str, fetch: Any, tool: str, foreign: frozenset[str]) -> Source:
        return Source(key, "international", fetch, tool, (key,), foreign=foreign, upstream=True)

    return [
        one("abs", _catalogue("abs", "abs_describe_dataset"), "abs_get_data", australia),
        one(
            "eurostat",
            _catalogue("eurostat", "eurostat_describe_dataset", identifier="code", name="title"),
            "eurostat_get_data",
            euro,
        ),
        one("oecd", _catalogue("oecd", "oecd_describe_dataset"), "oecd_get_data", any_),
        one("imf", _catalogue("imf", "imf_describe_dataset"), "imf_get_data", any_),
        one("ilo", _catalogue("ilo", "ilo_describe_dataset"), "ilo_get_data", any_),
        one(
            "worldbank",
            _catalogue("worldbank", "worldbank_get_canada_series", "indicator", attr="indicators"),
            "worldbank_get_canada_series",
            any_,
        ),
        one(
            "who",
            _catalogue(
                "who", "who_get_indicator", "indicator", identifier="code", attr="indicators"
            ),
            "who_get_indicator",
            any_,
        ),
        one("ons", ons, "ons_get_series", uk),
        one("fed", fed, "fed_get_series", us),
        Source(
            "ecb",
            "international",
            listed("ecb", _plain("ecb", "list_datasets"), "datasets", _ecb),
            "ecb_get_series",
            ("ecb",),
            foreign=euro,
        ),
        Source(
            "bis",
            "international",
            listed("bis", _plain("bis", "list_datasets"), "datasets", _bis),
            "bis_get_series",
            ("bis",),
            foreign=any_,
        ),
    ]


# Modules with no data of their own to list: infrastructure, or a second view of another.
NOT_DATA = frozenset(
    {"planner", "docs", "feedback", "reproduce", "calc", "answer_check", "data_search"}
)
# Sources left out because another source lists the same catalogue.
DUPLICATES = {"ab_opendata": "ckan:ab"}


def _tool_rows() -> Callable[[Query], Awaitable[list[Candidate]]]:
    """One row per data tool of every module with no catalogue above (record searches,
    single series such as the CMHC-free feeds), so no source module is left out."""

    async def fetch(q: Query) -> list[Candidate]:
        from maplestats_mcp.catalogue import read_catalogue, tool_enabled
        from maplestats_mcp.shared.search import brief_description

        covered = {m for source in catalogue_sources() for m in source.modules}
        covered |= NOT_DATA | set(DUPLICATES)
        rows: list[Candidate] = []
        for module, entry in (read_catalogue() or {}).items():
            if module in covered:
                continue
            for tool in entry["tools"]:
                if not tool_enabled(tool["name"]):
                    continue
                text = tool.get("description") or ""
                title = tool.get("title") or tool["name"].replace("_", " ").capitalize()
                rows.append(
                    Candidate(
                        tool["name"],
                        title,
                        tool["name"],
                        {},
                        kind="tool",
                        description=brief_description(text),
                        keywords=text,
                    )
                )
        return rows

    return fetch


_SOURCES: list[Source] = []


def catalogue_sources() -> list[Source]:
    """Every source with a catalogue, built once."""
    if not _SOURCES:
        _SOURCES.extend([*_national(), *_provincial(), *_cities(), *_international()])
    return _SOURCES


def all_sources() -> list[Source]:
    return [*catalogue_sources(), Source("tools", "tools", _tool_rows(), "search_tools")]
