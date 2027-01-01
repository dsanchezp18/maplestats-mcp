"""Python client for the MapleStats MCP server: Canadian open data with citations.

import maplestats as ms

cpi = ms.table("18-10-0004").filter(geo="Canada", products="All-items").tail(12)
cpi.collect()     # a polars DataFrame
cpi               # in a notebook or print(), shows the data (runs it once)
cpi.citation      # what to cite
cpi.code("r")     # a script that reads it from Statistics Canada

ms.search, ms.series, ms.query, ms.download, ms.cmhc, ms.alberta, ms.quebec,
ms.osfi, ms.ircc, ms.crtc, ms.trade, ms.census, ms.climate, ms.worldbank and ms.oecd
work the same way; ms.call_tool and ms.get_data are the low-level layer.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Mapping
from typing import Any

import polars as pl

from maplestats import _search, bulk, grammar, research
from maplestats._version import __version__
from maplestats.client import (
    DEFAULT_URL,
    Client,
    MapleStatsError,
    RateLimited,
    Result,
)
from maplestats.grammar import Query

__all__ = [
    "DEFAULT_URL",
    "Client",
    "MapleStatsError",
    "Query",
    "RateLimited",
    "Result",
    "__version__",
    "alberta",
    "call_tool",
    "census",
    "climate",
    "cmhc",
    "crtc",
    "default_client",
    "download",
    "get_data",
    "ircc",
    "isq",
    "oecd",
    "osfi",
    "plan_query",
    "quebec",
    "query",
    "reproduce_code",
    "search",
    "search_tools",
    "series",
    "table",
    "trade",
    "worldbank",
]

_default: Client | None = None


def default_client() -> Client:
    """The client the module-level functions use, created on first use."""
    global _default
    if _default is None:
        _default = Client()
    return _default


def search_tools(query: str, client: Client | None = None, detail: str = "full") -> Any:
    """See Client.search_tools."""
    return (client or default_client()).search_tools(query, detail)


def plan_query(question: str, lang: str = "en", client: Client | None = None) -> Any:
    """See Client.plan_query."""
    return (client or default_client()).plan_query(question, lang)


def call_tool(tool: str, /, *, client: Client | None = None, **arguments: Any) -> Any:
    """See Client.call_tool."""
    return (client or default_client()).call_tool(tool, **arguments)


def get_data(tool: str, /, *, client: Client | None = None, **arguments: Any) -> Result:
    """See Client.get_data."""
    return (client or default_client()).get_data(tool, **arguments)


def reproduce_code(
    tool: str,
    arguments: dict[str, Any],
    language: str = "python",
    lang: str = "en",
    client: Client | None = None,
) -> Any:
    """See Client.reproduce_code."""
    return (client or default_client()).reproduce_code(tool, arguments, language, lang)


# The grammar --------------------------------------------------------------


def search(
    words: str,
    source: str | Iterable[str] | None = None,
    limit: int = 20,
    lang: str = "en",
    client: Client | None = None,
    per_source: int | None = None,
    timeout_seconds: float | None = None,
) -> _search.SearchResults:
    """Find data across every source: tables, series, datasets, indicators.

        found = ms.search("building permits Ottawa")
        found.failed                      # sources that did not answer
        ms.query(found.row(0, named=True)).collect()

    Best match first, with columns source, id, title, description, kind, tool,
    arguments (JSON text), needs (arguments the search could not fill), period,
    url, score and also_in. source is one or more of a source key ("statcan"
    tables, "boc", "cmhc", "eurostat", "ckan:on"), a family ("ckan", "socrata",
    "arcgis_hub", "sdmx"), a city or province name, or a group ("statcan",
    "federal", "provincial", "cities", "international", "tools"); "alberta" is
    the Alberta Economic Dashboard and "quebec" the Institut de la statistique
    du Québec. None searches all. With one source named, its own rows come first.

    The id of a "statcan" table feeds ms.table(), of a "boc" series
    ms.series(), of a "cmhc" row ms.cmhc(), of an "ab_economic" or "isq"
    table ms.alberta() or ms.quebec(), and of an "osfi", "ircc_monthly" or
    "telecom" row ms.osfi(), ms.ircc() or ms.crtc(). Sources that did not
    answer raise one warning and are listed in .failed. limit is at most 100;
    per_source caps the rows of one source (5 over all sources, limit when
    source is given); timeout_seconds (2 to 40) is each source's deadline. To
    search the server's tools instead, use ms.search_tools().
    """
    return _search.search(
        client or default_client(),
        words,
        source,
        limit,
        lang,
        per_source,
        timeout_seconds,
    )


def table(
    number: str | int,
    lang: str = "en",
    client: Client | None = None,
    **computations: Any,
) -> grammar.TableQuery:
    """A Statistics Canada table, by number ("18-10-0004") or product id.

    Pick members with filter(), a span with tail() or between(), then collect():

        ms.table("18-10-0004").filter(geo="Canada", products="All-items").tail(12)

    Names are dimension names in full or their first words, `geo` for the
    geography; "all" is every member, geo="provinces" the ten provinces, and a
    member that does not exist is an error. A dimension left out gets its total
    or headline member, or the error lists every one still missing. Steps apply
    in the order written. Without tail() or between() the whole history comes
    back; at most 300 series a query. The period column is ref_date. The server
    computes `transform` ("diff", "pct_change",
    "yoy_pct_change", "index", "moving_average", ...), `frequency`,
    `aggregation`, `window` and `index_base` into transformed_value.
    """
    return grammar.table_query(number, client or default_client(), lang, computations)


def series(
    names: str | int | Iterable[str | int],
    source: str | None = None,
    lang: str = "en",
    client: Client | None = None,
    **computations: Any,
) -> grammar.SeriesQuery | grammar.VectorQuery:
    """Bank of Canada series ("FXUSDCAD") or StatCan vectors ("v41690973").

    source is "boc" or "statcan"; by default numbers and names like "v41690973"
    are StatCan vectors and anything else a Bank of Canada series. Without tail()
    or between() the whole history comes back; at most 300 series a query. The
    period column is ref_date. The computations are those of ms.table().
    """
    return grammar.series_query(
        names, source, client or default_client(), lang, computations
    )


def query(
    tool: str | Mapping[str, Any] | pl.DataFrame,
    /,
    *,
    client: Client | None = None,
    **arguments: Any,
) -> Query:
    """Any tool of the server as a query; filter() applies to its rows.

    A row of ms.search() (found.row(0, named=True) or found[0]) carries its tool
    and arguments and can be given instead of a tool name; keyword arguments are
    added, for those it lists in needs.
    """
    if isinstance(tool, pl.DataFrame):
        if tool.height != 1:
            raise MapleStatsError("Give one row of ms.search(), such as found[0].")
        tool = tool.row(0, named=True)
    if isinstance(tool, str):
        name = tool
    else:
        name = str(tool["tool"])
        arguments = json.loads(tool["arguments"]) | arguments
    return grammar.ToolQuery(name, arguments, client or default_client())


def download(
    number: str | int,
    lang: str = "en",
    zip: str | os.PathLike[str] | None = None,
    refresh: bool = False,
    cache: str | os.PathLike[str] | None = None,
    client: Client | None = None,
) -> pl.LazyFrame:
    """A whole StatCan table as a polars LazyFrame, downloaded once.

    The file is kept as Parquet in `cache` (MAPLESTATS_CACHE, else the user's
    cache folder); refresh=True downloads it again. Columns are named as in
    ms.table() (ref_date as a date, geography, the dimensions, value, unit,
    scale, vector_id, ...). StatCan answers some networks with a
    bot check: then download the zip in a browser and pass its path as `zip`.
    """
    return bulk.download(number, client or default_client(), lang, zip, refresh, cache)


def cmhc(
    series: str,
    survey: str | None = None,
    dimension: str | None = None,
    breakdown: str = "Historical Time Periods",
    geography: str = "Canada",
    year: int | None = None,
    month: int | None = None,
    filters: Mapping[str, str] | None = None,
    lang: str = "en",
    client: Client | None = None,
) -> grammar.CmhcQuery:
    """A CMHC housing table, one row per period and category.

        ms.cmhc("Vacancy Rate", geography="Toronto").filter(
            dwelling_type="Apartment", bedroom_type="Total"
        ).tail(5)

    series is a CMHC series ("Vacancy Rate", "Average Rent", "Starts") or the id
    of a "cmhc" row of ms.search() ("Primary Rental Market/Vacancy Rate (%)").
    survey is "Rms" (primary rental market), "Srms" (secondary), "Scss" (starts
    and completions), "Seniors" or the portal's own name; None finds it from the
    series. dimension is the column breakdown ("Bedroom Type"; None takes the
    first one the table offers) and breakdown the row one: "Historical Time
    Periods", or for example "Provinces" (then tail() and between() do not
    apply; year= and month= pick a past edition). geography is "Canada", a
    province or a metropolitan area by name; filters are the table's own
    filters. filter() also takes geo, province or metro (several places),
    dwelling_type, season and the dimension's column.
    """
    asked = {
        "series": series,
        "survey": survey,
        "dimension": dimension,
        "breakdown": breakdown,
        "geography": geography,
        "year": year,
        "month": month,
        "filters": dict(filters) if filters else None,
    }
    asked = {name: value for name, value in asked.items() if value is not None}
    return grammar.CmhcQuery(asked, client or default_client(), lang)


def osfi(
    return_id: str,
    data_point: str | Iterable[str] | None = None,
    institution: str | None = None,
    lang: str = "en",
    client: Client | None = None,
) -> grammar.OsfiQuery:
    """An OSFI financial return of banks or insurers: rows by period,
    institution and data point. OSFI publishes some periods twice under
    different labels (banks:M4 in late 2017); a query warns when it has them.

    With institution="all", tail(n) keeps the n latest periods of each
    institution, closed ones too; the history is read a year a request, which
    takes about a minute.

        ms.osfi("banks:M4", data_point="0488").tail(12)

    return_id is such as "banks:M4", or the id of an "osfi" row of ms.search().
    Find a data point's address with ms.query("osfi_search_data_points",
    return_id="banks:M4", query="total assets"). institution is a name or OSFI
    Id, or "all"; None is the industry total. filter() also takes data_point and
    institution. OSFI's files state no unit, and the newest month of a total can
    be badly incomplete: each query warns of both. Monthly returns give ref_date
    as a date; quarterly returns have fiscal quarters only ("2026-Q1").
    """
    arguments = {
        "return_id": return_id,
        "data_point": data_point
        if data_point is None
        else grammar._as_list(data_point),
        "institution": institution,
    }
    arguments = {name: v for name, v in arguments.items() if v is not None}
    return grammar.OsfiQuery(arguments, client or default_client(), lang)


def ircc(
    table: str,
    group_by: str | Iterable[str] | None = None,
    period: str | None = None,
    filters: Mapping[str, str] | None = None,
    lang: str = "en",
    client: Client | None = None,
) -> grammar.IrccQuery:
    """An IRCC monthly immigration table, one row per period and group.

        ms.ircc("ODP-PR-PT_IMMCAT", group_by=[], period="year").filter(
            province_territory="Alberta"
        ).between("2020")

    table is an IRCC table id, or the id of an "ircc_monthly" row of
    ms.search(). group_by are the dimensions to keep, the others being summed
    over ([] gives one total per period, None keeps all); period is "month",
    "quarter" or "year" (None: the table's finest). A filter() with one value on
    a dimension, and between(), are done by the server. IRCC suppresses counts
    from 1 to 4: value counts them as 0 and suppressed_cells says how many.
    ref_date is the first day of the month, quarter or year.

    One reply holds a few hundred rows (about 600) and a query reads older ones
    a whole year at a time, so a single year must fit in one reply. With a table
    of many dimensions, give group_by, a filter() on a dimension or
    period="year"; a year alone may still be too big. The year-end (December 31)
    tables hold "Total" rows beside their parts: filter them out before summing,
    or drop that dimension with group_by, so IRCC's own total is used.
    """
    arguments = {
        "table": table,
        "group_by": group_by if group_by is None else grammar._as_list(group_by),
        "period": period,
        "filters": dict(filters) if filters else None,
    }
    arguments = {name: v for name, v in arguments.items() if v is not None}
    return grammar.IrccQuery(arguments, client or default_client(), lang)


def crtc(
    table: str,
    sector: str | None = None,
    series: str | None = None,
    lang: str = "en",
    client: Client | None = None,
) -> grammar.CrtcQuery:
    """A CRTC mobile or fixed Internet sector table, one row per year and series.

        ms.crtc("MB-F12").tail(5)

    table is a tab such as "MB-F12", or the id of a "telecom" row of
    ms.search(). sector is "mobile" or "internet"; None reads it from the tab's
    name (N- tabs are Internet). series keeps the rows whose label holds these
    words. ref_date is 1 January of the year.
    """
    arguments = {"table": table, "sector": sector, "series": series}
    arguments = {name: v for name, v in arguments.items() if v is not None}
    return grammar.CrtcQuery(arguments, client or default_client(), lang)


def trade(
    direction: str,
    hs_code: str | Iterable[str] | None = None,
    partner: str | None = None,
    province: str | Iterable[str] | None = None,
    hs_level: str = "hs6",
    period: str = "month",
    lang: str = "en",
    client: Client | None = None,
) -> research.TradeQuery:
    """Canada's merchandise trade by HS code (Statistics Canada's CIMT database).

        ms.trade("imports", "870323", partner="MX").tail(12)

    direction is "imports" or "exports". Values are customs basis, not
    seasonally adjusted, current Canadian dollars; for headline totals use
    ms.table("12-10-0011"). hs_code is 2 (chapter), 4, 6, 8 or 10 digits and
    matches by prefix. partner is a country name or two-letter code (None: all
    countries together). province is the province of origin (exports) or of
    clearance (imports), "provinces" for each one, None for Canada. period="year"
    sums calendar years (months_covered says how many months are published). A
    month with no trade has no row, and tail(n) keeps the latest n published
    months or years. Long spans are read in several requests. CIMT is a web
    application's service, not a published API: StatCan may block it or its code
    lists, and the error or warning then says so. There is no .code() for it.
    """
    if direction not in ("imports", "exports"):
        raise MapleStatsError(
            f'direction is "imports" or "exports", not {direction!r}.'
        )
    if period not in ("month", "year"):
        raise MapleStatsError(f'period is "month" or "year", not {period!r}.')
    arguments = {
        "direction": direction,
        "hs_code": hs_code,
        "partner": partner,
        "province": province,
        "hs_level": hs_level,
        "period": period,
    }
    return research.TradeQuery(arguments, client or default_client(), lang)


def census(
    characteristic: str | int | Iterable[str | int] | None = None,
    geography: str | Iterable[str] | None = None,
    level: str | None = None,
    gender: str = "total",
    statistic: str = "counts",
    lang: str = "en",
    client: Client | None = None,
) -> research.CensusQuery:
    """2021 Census Profile values, one row per geography and characteristic.

        ms.census([1, 243], ["Calgary", "Edmonton"])

    characteristic numbers come from
    ms.query("statcan_census_profile_search_characteristic", query=...).
    geography is a place name such as "Calgary" (read as the city: give
    level="census_metro_areas" for the metro area) or a DGUID. gender is
    "total", "men" or "women" and statistic "counts" or "rate". StatCan rounds
    values randomly; a pair the profile does not publish is missing, and a
    warning says so. Censuses before 2021 are not covered here: StatCan blocks
    scripted downloads of them.
    """
    arguments = {
        "characteristic": characteristic,
        "geography": geography,
        "level": level,
        "gender": gender,
        "statistic": statistic,
    }
    return research.CensusQuery(arguments, client or default_client(), lang)


def climate(
    station: str | Iterable[str],
    frequency: str = "daily",
    lang: str = "en",
    client: Client | None = None,
) -> research.ClimateQuery:
    """Weather station records from Environment and Climate Change Canada.

        ms.climate("3031092").between("2026-01", "2026-03")

    station is a climate identifier ("3031092" is Calgary International); find
    one with ms.query("eccc_query_items", collection_id="climate-stations",
    bbox=[-114.2, 50.9, -113.9, 51.2]). frequency is "daily" or "monthly".
    Temperatures are in degrees Celsius, precip and rain in mm, snow in cm; the
    _flag columns carry ECCC's marks.
    """
    if frequency not in ("daily", "monthly"):
        raise MapleStatsError(f'frequency is "daily" or "monthly", not {frequency!r}.')
    arguments = {
        "station": [str(s) for s in grammar._as_list(station)],
        "frequency": frequency,
    }
    return research.ClimateQuery(arguments, client or default_client(), lang)


def worldbank(
    indicator: str,
    compare: str | Iterable[str] | None = None,
    lang: str = "en",
    client: Client | None = None,
) -> research.WorldBankQuery:
    """A World Development Indicators series, annual, for Canada and others.

        ms.worldbank("NY.GDP.PCAP.PP.KD", compare="G7").between("2015")

    The indicator column holds the series' name, which states its unit.

    compare holds ISO3 codes of OECD members, "G7" or "OECD" (the World Bank's
    aggregate); filter(country_code=[...]) adds countries too.
    """
    arguments = {"indicator": indicator, "compare": compare}
    return research.WorldBankQuery(arguments, client or default_client(), lang)


def oecd(
    indicator: str,
    compare: str | Iterable[str] | None = None,
    lang: str = "en",
    client: Client | None = None,
) -> research.OecdQuery:
    """One OECD indicator for Canada and others.

        ms.oecd("unemployment_rate", compare=["USA", "GBR"]).between("2015")

    indicator is a name such as "unemployment_rate", "inflation",
    "real_gdp_growth" or "gdp_per_capita" (see ms.search_tools("oecd compare")).
    Economic Outlook indicators include projections for years not yet over; a
    warning says so. The OECD limits downloads per hour.
    """
    arguments = {"indicator": indicator, "compare": compare}
    return research.OecdQuery(arguments, client or default_client(), lang)


def alberta(
    table: str, lang: str = "en", client: Client | None = None
) -> grammar.AlbertaQuery:
    """An Alberta Economic Dashboard table (find one with ab_economic_list_tables).

    ms.alberta("UnemploymentRates_14100287").filter(
        geo="Alberta", sex="Both sexes", age="15 years and over"
    ).tail(12)
    """
    return grammar.AlbertaQuery({"table": table}, client or default_client(), lang)


def quebec(
    table: str, lang: str = "fr", client: Client | None = None
) -> grammar.IsqQuery:
    """An Institut de la statistique du Québec table (find one with isq_search_tables).

    The table is read whole; filter() then applies to its rows.
    """
    return grammar.IsqQuery({"table": table}, client or default_client(), lang)


# The first name of quebec().
isq = quebec
