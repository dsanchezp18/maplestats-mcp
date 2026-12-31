"""Ask the sources, rank what they return, and say what could not be asked.

Each source has its own deadline. A fetch that passes it is not cancelled: it
goes on in the background, so a catalogue that is slow to download the first
time is cached for the next search instead of being started over every time.
"""

from __future__ import annotations

import asyncio
import functools
import math
import re
import time
from dataclasses import dataclass
from typing import Any

from maplestats_mcp.catalogue import tool_enabled
from maplestats_mcp.modules.data_search.schemas import DataHit, SourceIssue
from maplestats_mcp.modules.data_search.sources import (
    DUPLICATES,
    Candidate,
    Query,
    Source,
    all_sources,
    import_clients,
)
from maplestats_mcp.modules.data_search.terms import term_variants
from maplestats_mcp.shared.duck_worker import clean_error
from maplestats_mcp.shared.errors import (
    CloudflareChallenge,
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)
from maplestats_mcp.shared.search import query_words, tokenize
from maplestats_mcp.shared.search_places import places_in

# Sources asked at once: nearly all have their own host and rate limit. The Hub
# portals share ArcGIS Online, so they queue apart.
CONCURRENCY = 80
HUB_CONCURRENCY = 16
# The two sources most questions are about get twice the wait: their first
# catalogue download of the day is the slowest.
CORE = frozenset({"statcan", "boc"})
# Unfinished fetches kept running for the next search; past this they are cancelled.
BACKGROUND_MAX = 200
# A source that refused automated clients is not asked again for this long.
BLOCKED_SECONDS = 600.0
_REFUSED = re.compile(r"HTTP 403|Cloudflare")
_blocked: dict[tuple[str, str], tuple[float, str]] = {}
DESCRIPTION_CHARS = 240

GROUPS = {
    "statcan": "statcan",
    "federal": "federal",
    "provincial": "provincial",
    "provinces": "provincial",
    "cities": "city",
    "city": "city",
    "international": "international",
    "tools": "tools",
}

_background: dict[tuple[str, str, str], asyncio.Task[list[Candidate]]] = {}


@dataclass
class Outcome:
    source: Source
    rows: list[Candidate]
    reason: str | None = None
    detail: str | None = None


def select(query: str, names: list[str]) -> tuple[list[Source], list[SourceIssue], list[str]]:
    """The sources to ask, those left out and why, and names that match no source."""
    sources = all_sources()
    skipped: list[SourceIssue] = []
    if names:
        chosen: dict[str, Source] = {}
        unknown: list[str] = []
        for name in names:
            wanted = name.strip().lower()
            group = GROUPS.get(wanted)
            found = [
                s
                for s in sources
                if (group and s.group == group)
                or s.key == wanted
                or s.key.startswith(wanted + ":")
                or wanted in s.modules
                or (s.city or "").lower() == wanted
                or (s.province or "").lower() == wanted
            ]
            chosen.update({s.key: s for s in found})
            if not found:
                unknown.append(name)
        return list(chosen.values()), skipped, unknown

    cities, provinces = places_in(query)
    asked: list[Source] = []
    city_portals: list[str] = []
    elsewhere: list[str] = []
    for source in sources:
        if source.city:
            named = source.city in cities
            (asked if named else city_portals).append(source if named else source.key)  # type: ignore[arg-type]
        elif source.province and provinces and source.province not in provinces:
            elsewhere.append(source.key)
        else:
            asked.append(source)
    if city_portals:
        skipped.append(
            SourceIssue(
                reason="city_portal",
                sources=city_portals,
                detail="City and regional portals are asked when the query names the place, "
                'or with source="cities" or a portal key.',
            )
        )
    if elsewhere:
        skipped.append(
            SourceIssue(
                reason="not_in_query_place",
                sources=elsewhere,
                detail="The query names another province.",
            )
        )
    for module, instead in DUPLICATES.items():
        skipped.append(
            SourceIssue(reason="duplicate", sources=[module], detail=f"Listed by {instead}.")
        )
    return asked, skipped, []


def _finished(key: tuple[str, str, str]) -> Any:
    def done(task: asyncio.Task[list[Candidate]]) -> None:
        _background.pop(key, None)
        if not task.cancelled():
            task.exception()  # read, so asyncio does not log it as never retrieved

    return done


async def _ask(source: Source, query: Query, deadline: float) -> Outcome:
    held = _blocked.get((source.key, query.lang))
    if held is not None and time.monotonic() - held[0] < BLOCKED_SECONDS:
        # The publisher refused a moment ago: not asked again until then.
        return Outcome(source, [], "blocked", held[1])
    key = (source.key, query.text, query.lang)
    task = _background.get(key)
    if task is None:
        task = asyncio.ensure_future(source.fetch(query))
    end = time.monotonic() + deadline
    done, _ = await asyncio.wait({task}, timeout=deadline)
    for attempt in (1, 2):
        if not (done and type(task.exception()).__name__.endswith("ProtocolError")):
            break
        # A dropped HTTP/2 connection, not the publisher's answer: ask again.
        await asyncio.sleep(0.2 * attempt)
        task = asyncio.ensure_future(source.fetch(query))
        done, _ = await asyncio.wait({task}, timeout=max(0.0, end - time.monotonic()))
    if not done:
        if len(_background) < BACKGROUND_MAX:
            _background[key] = task
            task.add_done_callback(_finished(key))
        else:
            task.cancel()
        return Outcome(source, [], "timeout", f"No answer within {deadline:g} s.")
    try:
        return Outcome(source, task.result())
    except CloudflareChallenge as exc:
        outcome = Outcome(source, [], "blocked", _short(exc))
        _blocked[source.key, query.lang] = (time.monotonic(), outcome.detail or "")
        return outcome
    except Exception as exc:  # noqa: BLE001 - one source must never fail the search
        # A publisher refusing automated clients is a block, not an outage.
        if _REFUSED.search(str(exc)):
            _blocked[source.key, query.lang] = (time.monotonic(), _short(exc))
            return Outcome(source, [], "blocked", _short(exc))
        return Outcome(source, [], "failed", _short(exc))


def _short(exc: BaseException) -> str:
    message = f"{type(exc).__name__}: {exc}"
    # MapleStats' own errors are written to be shown; anything else may hold a local path.
    if isinstance(exc, (InvalidInput, NotFound, UpstreamError, UpstreamUnavailable)):
        return message[:200]
    return clean_error(message)[:200]


async def ask_all(sources: list[Source], query: Query, deadline: float) -> list[Outcome]:
    await asyncio.to_thread(import_clients)
    general = asyncio.Semaphore(CONCURRENCY)
    hubs = asyncio.Semaphore(HUB_CONCURRENCY)
    # The whole search ends by then, however many sources are queued.
    end = time.monotonic() + deadline * 2

    async def run(source: Source) -> Outcome:
        gate = hubs if source.key.startswith("arcgis_hub:") else general
        async with gate:
            wait = deadline * 2 if source.key in CORE else deadline
            left = min(wait, end - time.monotonic())
            if left <= 0.5:
                return Outcome(source, [], "timeout", "Not started before the search ended.")
            return await _ask(source, query, left)

    return list(await asyncio.gather(*(run(source) for source in sources)))


# ---- Ranking ----


@functools.lru_cache(maxsize=60_000)
def _words(text: str) -> frozenset[str]:
    """tokenize, once per title: the Bank of Canada alone lists thousands."""
    return frozenset(tokenize(text))


def _match(term: frozenset[str], words: frozenset[str]) -> float:
    if term & words:
        return 1.0
    # "employ" meets "employment", "vacan" meets "vacancy".
    for variant in term:
        if len(variant) >= 5:
            stem = variant[: max(5, len(variant) - 3)]
            if any(word.startswith(stem) for word in words):
                return 0.7
    return 0.0


# A publisher's other name for a series, stated in its description: the Bank of
# Canada's "Target for the overnight rate" is "also called the policy interest rate".
_ALSO_CALLED = re.compile(
    r"\balso (?:called|known as)(?: the)? ([^,.;(]{3,60})"
    r"|\b(?:aussi|également) (?:appelée?|connue? sous le nom de)\s*«\s*([^»]{3,60}?)\s*»",
    re.IGNORECASE,
)


def _other_name(description: str | None) -> frozenset[str]:
    found = _ALSO_CALLED.search(description or "")
    return _words(found[1] or found[2]) if found else frozenset()


def _place_factor(source: Source, cities: set[str], provinces: set[str]) -> float:
    if not (source.province or source.city):
        return 1.0
    if source.city and source.city in cities:
        return 1.5
    if source.province and source.province in provinces:
        return 1.3 if not cities else 1.0
    return 0.5 if provinces else 0.85


def _title_key(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", title.casefold())


def rank(
    query: str, outcomes: list[Outcome], limit: int, per_source: int | None
) -> tuple[list[DataHit], int]:
    """The best `limit` rows over every source, at most `per_source` from each."""
    terms = term_variants(query)
    cities, provinces = places_in(query)
    words = query_words(query)
    pool: list[tuple[Source, int, Candidate, list[frozenset[str]], frozenset[str]]] = []
    for outcome in outcomes:
        for position, row in enumerate(outcome.rows):
            if not tool_enabled(row.tool):  # retired or switched off
                continue
            names = [_words(row.title), _other_name(row.description), *map(_words, row.aliases)]
            body = _words(f"{row.description or ''} {row.keywords}")
            pool.append((outcome.source, position, row, names, body))
    if not pool:
        return [], 0
    # A word few rows hold tells more than one most rows hold.
    weights = []
    for term in terms:
        holding = sum(1 for _, _, _, names, body in pool if term & body.union(*names))
        weights.append(math.log(1 + len(pool) / (1 + holding)))
    total = sum(weights) or 1.0

    scored: list[tuple[float, Source, Candidate]] = []
    for source, position, row, names, body in pool:
        matched = 0.0
        for term, weight in zip(terms, weights, strict=True):
            in_title = max(_match(term, name) for name in names)
            matched += weight * (in_title or 0.45 * _match(term, body))
        coverage = matched / total
        if source.upstream:
            # The source's own search found it, perhaps on text it does not send.
            coverage = max(coverage, 0.05)
        elif coverage < 0.3:
            continue
        precision = max(
            sum(1 for w in name if any(w in t for t in terms)) / max(len(name), 1) for name in names
        )
        score = coverage + 0.25 * precision
        if source.upstream:
            # The order of a search means something; the order of a listing does not.
            score += 0.15 / (1 + position)
        score *= _place_factor(source, cities, provinces)
        if source.foreign and not words & source.foreign:
            score *= 0.6
        if source.group == "statcan":
            score *= 1.15
        if source.group == "tools":
            score *= 0.7
        if row.frozen:
            score *= 0.8
        scored.append((score, source, row))
    # A table listed by both StatCan's table search and its SDMX flows is shown as
    # the table, which keeps the product id and the wds_ tools, at the better score.
    copies: dict[str, float] = {}
    for score, source, row in scored:
        if source.key.startswith("sdmx:"):
            key = _title_key(row.title)
            copies[key] = max(score, copies.get(key, 0.0))
    scored = [
        (max(score, copies.get(_title_key(row.title), 0.0)), source, row)
        if source.key == "statcan"
        else (score, source, row)
        for score, source, row in scored
    ]
    scored.sort(key=lambda item: (-item[0], item[1].key != "statcan"))

    hits: list[DataHit] = []
    by_title: dict[str, DataHit] = {}
    used: dict[str, int] = {}
    repeats: dict[tuple[str, str], int] = {}
    for score, source, row in scored:
        title_key = _title_key(row.title)
        earlier = by_title.get(title_key)
        if earlier is not None and earlier.source != source.key:
            if source.key not in earlier.also_in:
                earlier.also_in.append(source.key)
            continue
        if len(hits) >= limit or (per_source and used.get(source.key, 0) >= per_source):
            continue
        # One source's vintages of one title: two are enough to show there are more.
        same = repeats.get((source.key, title_key), 0)
        if same >= 2:
            continue
        repeats[(source.key, title_key)] = same + 1
        used[source.key] = used.get(source.key, 0) + 1
        hit = _hit(source, row, score)
        hits.append(hit)
        by_title.setdefault(title_key, hit)
    return hits, len(scored)


def _hit(source: Source, row: Candidate, score: float) -> DataHit:
    description = " ".join((row.description or "").split())
    if len(description) > DESCRIPTION_CHARS:
        description = description[: DESCRIPTION_CHARS - 3].rstrip() + "..."
    return DataHit(
        source=source.key,
        id=row.id,
        title=" ".join(row.title.split()),
        description=description or None,
        kind=row.kind,  # type: ignore[arg-type]
        tool=row.tool,
        arguments=row.arguments,
        needs=[name for name in _required(row.tool) if name not in row.arguments],
        period=row.period,
        url=row.url,
        score=round(score, 3),
    )


_REQUIRED: dict[str, tuple[str, ...]] = {}


def _required(tool: str) -> tuple[str, ...]:
    if not _REQUIRED:
        from maplestats_mcp.catalogue import read_catalogue

        for entry in (read_catalogue() or {}).values():
            for item in entry["tools"]:
                _REQUIRED[item["name"]] = tuple(item["parameters"].get("required", []))
    return _REQUIRED.get(tool, ())
