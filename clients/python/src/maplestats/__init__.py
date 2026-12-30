"""Python client for the MapleStats MCP server: Canadian open data with citations.

import maplestats as ms

cpi = ms.table("18-10-0004").filter(geo="Canada", products="All-items").tail(12)
cpi.collect()     # a polars DataFrame
cpi               # in a notebook or print(), shows the data (runs it once)
cpi.citation      # what to cite
cpi.code("r")     # a script that reads it from Statistics Canada

ms.search, ms.series, ms.query, ms.download, ms.cmhc, ms.alberta and ms.isq
work the same way; ms.call_tool and ms.get_data are the low-level layer.
"""

from __future__ import annotations

import os
import warnings
from collections.abc import Iterable
from typing import Any

import polars as pl

from maplestats import bulk, grammar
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
    source: str = "statcan",
    limit: int = 20,
    lang: str = "en",
    client: Client | None = None,
) -> pl.DataFrame:
    """Find StatCan tables (source="statcan") or Bank of Canada series ("boc").

    Best match first. The `id` column feeds ms.table() or ms.series(). To search
    the server's tools instead, use ms.search_tools().
    """
    if source not in ("statcan", "boc"):
        raise MapleStatsError(f'source is "statcan" or "boc", not {source!r}.')
    statcan = source == "statcan"
    # A search stops at `limit` by design, so that warning says nothing new.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        found = (
            (client or default_client())
            .get_data(
                "wds_search_cubes" if statcan else "boc_search_series",
                query=words,
                limit=limit,
                lang=lang,
            )
            .data
        )
    key = "product_id" if statcan else "name"
    # With no match the result has counts and no rows of tables or series.
    if key not in found.columns:
        return pl.DataFrame(schema={"id": pl.String, "title": pl.String})
    title = f"cube_title_{lang}" if statcan else "label"
    first = [pl.col(key).alias("id"), pl.col(title).alias("title")]
    return found.select(*first, pl.all())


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


def query(tool: str, /, *, client: Client | None = None, **arguments: Any) -> Query:
    """Any tool of the server as a query; filter() applies to its rows."""
    return grammar.ToolQuery(tool, arguments, client or default_client())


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
    category: str,
    table: str,
    by: str = "Bedroom Type",
    over: str = "Historical Time Periods",
    lang: str = "en",
    client: Client | None = None,
    **arguments: Any,
) -> grammar.CmhcQuery:
    """A CMHC housing table, one row per period and `by` value.

        ms.cmhc("Primary Rental Market", "Vacancy Rate (%)").filter(
            geo="Toronto", dwelling_type="Apartment"
        ).tail(5)

    by and over are CMHC's labels (cmhc_get_table_options lists them); `over`
    other than history gives one edition broken down (tail() and between() do
    not apply; pass year= and month= for a past one). filter() takes geo,
    province or metro (Canada when none), dwelling_type, season, and the `by`
    column. Other arguments of cmhc_get_table_data pass through.
    """
    arguments = {
        "category_level_1": category,
        "category_level_2": table,
        "column_field": by,
        "row_field": over,
    } | arguments
    return grammar.CmhcQuery(arguments, by, over, client or default_client(), lang)


def alberta(
    table: str, lang: str = "en", client: Client | None = None
) -> grammar.AlbertaQuery:
    """An Alberta Economic Dashboard table (find one with ab_economic_list_tables).

    ms.alberta("UnemploymentRates_14100287").filter(
        geo="Alberta", sex="Both sexes", age="15 years and over"
    ).tail(12)
    """
    return grammar.AlbertaQuery({"table": table}, client or default_client(), lang)


def isq(table: str, lang: str = "fr", client: Client | None = None) -> grammar.IsqQuery:
    """An Institut de la statistique du Québec table (find one with isq_search_tables).

    The table is read whole; filter() then applies to its rows.
    """
    return grammar.IsqQuery({"table": table}, client or default_client(), lang)
