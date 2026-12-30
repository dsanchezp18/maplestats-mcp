"""The data_search tool."""

from __future__ import annotations

import time
from typing import Annotated, Literal

from fastmcp.tools import tool
from pydantic import Field

from maplestats_mcp.catalogue import tool_enabled
from maplestats_mcp.modules.data_search import engine
from maplestats_mcp.modules.data_search.schemas import DataSearchResult, SourceIssue
from maplestats_mcp.modules.data_search.sources import Query, all_sources
from maplestats_mcp.shared.envelope import make_provenance, raise_localized
from maplestats_mcp.shared.errors import InvalidInput

LIMIT_MAX = 100
QUERY_CHARS = 200


@tool
async def data_search(
    query: Annotated[str, "Topic words, English or French, with a place if it matters."],
    source: Annotated[
        str | list[str] | None,
        "Ask only these: a source key ('statcan', 'boc', 'ckan:on'), a family ('ckan', "
        "'socrata'), a place ('Ottawa', 'Alberta') or a group: statcan, federal, "
        "provincial, cities, international, tools.",
    ] = None,
    lang: Literal["en", "fr"] = "en",
    limit: Annotated[int, Field(ge=1, le=LIMIT_MAX)] = 20,
    per_source: Annotated[
        int | None,
        Field(ge=1, le=LIMIT_MAX),
        "Most rows from one source (default 5; no limit when one source is asked).",
    ] = None,
    timeout_seconds: Annotated[float, Field(ge=2, le=40)] = 10,
) -> DataSearchResult:
    """Find which dataset, table or series holds something, across all sources at once.

    Returns ranked rows from Statistics Canada, the Bank of Canada, CMHC, federal,
    provincial and international catalogues and open-data portals: each with the
    tool and arguments to run next, and the sources that failed or were skipped.

    Use for: finding data when the publisher is unknown, or comparing what several
    publishers have. To find a tool rather than a dataset, use search_tools.
    Keywords: find data, search catalogues, which dataset, all sources, discover
    series, open data discovery, cross-portal search, who publishes.
    Mots-clés : chercher des données, recherche dans les catalogues, quel jeu de
    données, toutes les sources, découvrir des séries, données ouvertes, plusieurs
    portails, qui publie.
    """
    text = " ".join(query.split())[:QUERY_CHARS]
    if not text:
        raise_localized(
            InvalidInput,
            "query needs at least one word, e.g. 'building permits Ottawa'.",
            "query doit contenir au moins un mot, p. ex. « permis de construire Ottawa ».",
            lang,
        )
    names = [source] if isinstance(source, str) else list(source or [])
    sources, skipped, unknown = engine.select(text, names)
    if unknown:
        known = ", ".join(s.key for s in all_sources() if s.group != "city")
        raise_localized(
            InvalidInput,
            f"unknown source {', '.join(unknown)}. Use a group (statcan, federal, provincial, "
            f"cities, international, tools), a city name, or one of: {known}.",
            f"source inconnue : {', '.join(unknown)}. Utilisez un groupe (statcan, federal, "
            f"provincial, cities, international, tools), une ville, ou : {known}.",
            lang,
        )
    off = [s.key for s in sources if s.group != "tools" and not tool_enabled(s.tool)]
    if off:
        sources = [s for s in sources if s.key not in off]
        skipped.append(SourceIssue(reason="disabled", sources=off))

    started = time.monotonic()
    outcomes = await engine.ask_all(sources, Query(text, lang), timeout_seconds)
    only_one = len(sources) == 1
    hits, total = engine.rank(text, outcomes, limit, per_source or (None if only_one else 5))
    failed: dict[tuple[str, str | None], list[str]] = {}
    for outcome in outcomes:
        if outcome.reason:
            failed.setdefault((outcome.reason, outcome.detail), []).append(outcome.source.key)
    return DataSearchResult(
        query=text,
        results=hits,
        total_matches=total,
        searched=[o.source.key for o in outcomes if o.rows],
        empty=[o.source.key for o in outcomes if not o.rows and not o.reason],
        failed=[
            SourceIssue(reason=reason, sources=keys, detail=detail)  # type: ignore[arg-type]
            for (reason, detail), keys in failed.items()
        ],
        skipped=skipped,
        elapsed_seconds=round(time.monotonic() - started, 2),
        provenance=make_provenance(
            source="maplestats-data-search",
            url="https://maplestats.danielstats.io/",
            cached=False,
            schema_name="data_search.DataSearchResult",
            limits=_note(lang),
            lang=lang,
        ),
    )


def _note(lang: str) -> str:
    if lang == "fr":
        return (
            "Recherche dans les titres et descriptions des catalogues, pas dans les données ; "
            "chaque portail renvoie au plus 10 résultats. La licence de chaque source "
            "accompagne le résultat de l'outil indiqué."
        )
    return (
        "Searches catalogue titles and descriptions, not the data itself; each portal returns "
        "at most 10 of its own hits. Each source's licence comes with the result of the tool "
        "named."
    )
