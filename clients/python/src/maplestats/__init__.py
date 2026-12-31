"""Python client for the MapleStats MCP server: Canadian open data with citations.

import maplestats as ms

cpi = ms.table("18-10-0004").filter(geo="Canada", products="All-items").tail(12)
cpi.collect()     # a polars DataFrame
cpi               # in a notebook or print(), shows the data (runs it once)
cpi.citation      # what to cite
cpi.code("r")     # a script that reads it from Statistics Canada

ms.search, ms.series, ms.query, ms.download, ms.cmhc, ms.alberta and ms.quebec
work the same way; ms.call_tool and ms.get_data are the low-level layer.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Mapping
from typing import Any

import polars as pl

from maplestats import _search, bulk, grammar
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
    "cmhc",
    "default_client",
    "download",
    "get_data",
    "isq",
    "plan_query",
    "quebec",
    "query",
    "reproduce_code",
    "search",
    "search_tools",
    "series",
    "table",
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
    ms.series(), of a "cmhc" row ms.cmhc(), and of an "ab_economic" or "isq"
    table ms.alberta() or ms.quebec(). Sources that did not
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
