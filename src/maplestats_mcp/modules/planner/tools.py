"""plan_query: a multi-source plan for one Canadian public-data question."""

from __future__ import annotations

from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp.modules.planner import client
from maplestats_mcp.modules.planner.schemas import QueryPlan

# The planner reads at most this much of a question. It runs on the event loop, and its
# time grows faster than the length (0.2 s at 10k characters, 13.5 s at 400k, minutes at
# 1 MB, timed 2026-11-06): one oversized question under the 2 MB body cap stalled every
# request on the server, /health included. A real question is a sentence or two.
MAX_QUESTION_CHARS = 2_000


@tool
async def plan_query(question: str, lang: Literal["en", "fr"] = "en") -> QueryPlan:
    """Plan how to answer a question about Canadian data from several official
    sources.

    Use for: a question that may need more than one source, e.g. "How have
    rents and interest rates moved in Calgary since 2020?". Returns the
    topics, the tools to call for each in order, local portals and caveats on
    combining them; offline. Pass each step's `call` to call_tool with its
    tool. A `blocked: true` step hit StatCan's bot check in the last 15
    minutes: use the route listed before it. For one known StatCan table call
    wds_get_data_from_cube_coord(members=...) instead; for one other need,
    search_tools. lang='fr' answers in French.
    Keywords: plan, which data source, where to find, combine sources,
    question, research, Canada data.
    Mots-clés : planifier, quelle source de données, où trouver, combiner des
    sources, question, recherche, données canadiennes.
    """
    question = question[:MAX_QUESTION_CHARS]
    # lang defaults to "en", so a client that forgets lang='fr' on a French
    # question would get an English plan (one did); the question decides then.
    if lang == "en" and client.looks_french(question):
        lang = "fr"
    return client.plan(question, lang)
