"""Find data with the server's data_search tool, one search over every source."""

from __future__ import annotations

import json
import re
import unicodedata
import warnings
from collections.abc import Iterable
from typing import Any

import polars as pl

from maplestats.client import Client

# Source names this package took before data_search, as the server calls them.
# Only these lower-case spellings: "Alberta" asks every source of the province.
_ALIASES = {"alberta": "ab_economic", "quebec": "isq"}

# data_search ranks text matches, and the label of the policy rate (V39079) does
# not say "policy rate": it is put first when that is what was asked.
_POLICY_RATE = re.compile(
    "policy rate|overnight rate|target rate|taux directeur|financement a un jour"
)
_POLICY_TITLES = {
    "en": "Target for the overnight rate (business daily)",
    "fr": "Taux cible du financement à un jour (quotidien ouvrable)",
}

_SCHEMA = {
    "source": pl.String,
    "id": pl.String,
    "title": pl.String,
    "description": pl.String,
    "kind": pl.String,
    "tool": pl.String,
    "arguments": pl.String,
    "needs": pl.List(pl.String),
    "period": pl.String,
    "url": pl.String,
    "score": pl.Float64,
    "also_in": pl.List(pl.String),
}


class SearchResults(pl.DataFrame):
    """The rows of ms.search(), with what the search could not cover.

    failed and skipped hold one dict (source, reason, detail) per source that
    gave no answer or was not asked; total_matches counts the matches before the
    limits. A polars operation returns a frame without them.
    """

    failed: list[dict[str, str | None]]
    skipped: list[dict[str, str | None]]
    total_matches: int


def search(
    client: Client,
    words: str,
    source: str | Iterable[str] | None,
    limit: int,
    lang: str,
    per_source: int | None,
    timeout_seconds: float | None,
) -> SearchResults:
    given = None
    if source is not None:
        given = [source] if isinstance(source, str) else list(source)
    asked = None if given is None else [_ALIASES.get(s, s) for s in given]

    # A named source may fill the whole result, as a search of it did before.
    if per_source is None and asked is not None:
        per_source = limit
    arguments: dict[str, Any] = {"query": words, "limit": limit, "lang": lang}
    optional = {
        "source": asked,
        "per_source": per_source,
        "timeout_seconds": timeout_seconds,
    }
    arguments |= {k: v for k, v in optional.items() if v is not None}
    result = client.call_tool("data_search", **arguments)

    rows = [dict(hit) for hit in result["results"]]
    # ms.cmhc() takes the category and table names, not the server's joined id.
    for row in rows:
        if row["source"] == "cmhc":
            row["id"] = row["arguments"]["category_level_2"]
            row["category"] = row["arguments"]["category_level_1"]

    # "statcan" is also a group and "cmhc" covers its Excel tables: the rows whose
    # id starts a query go first.
    if asked is not None and len(asked) == 1:
        field, value = (
            ("kind", "table") if asked[0] == "ab_economic" else ("source", asked[0])
        )
        rows.sort(key=lambda row: row[field] != value)

    plain = unicodedata.normalize("NFKD", words).encode("ascii", "ignore")
    text = " ".join(plain.decode().lower().split())
    if (asked is None or "boc" in asked) and _POLICY_RATE.search(text):
        target = {
            "source": "boc",
            "id": "V39079",
            "title": _POLICY_TITLES[lang],
            "kind": "series",
            "tool": "boc_get_observations",
            "arguments": {"series_names": ["V39079"], "recent": 12},
            "needs": [],
            "also_in": [],
        }
        rows = [target] + [
            r for r in rows if (r["source"], r["id"]) != ("boc", "V39079")
        ]
    rows = rows[:limit]

    # A struct column would merge the tools' argument names: JSON text instead,
    # which ms.query() reads back.
    for row in rows:
        row["arguments"] = json.dumps(row["arguments"], ensure_ascii=False)
    schema = dict(_SCHEMA)
    if any("category" in row for row in rows):
        schema["category"] = pl.String
    found = SearchResults(
        {name: [row.get(name) for row in rows] for name in schema}, schema=schema
    )

    issues = {
        name: [
            {"source": key, "reason": entry["reason"], "detail": entry.get("detail")}
            for entry in result.get(name) or []
            for key in entry["sources"]
        ]
        for name in ("failed", "skipped")
    }
    found.failed, found.skipped = issues["failed"], issues["skipped"]
    found.total_matches = result["total_matches"]
    if found.failed:
        named = ", ".join(f"{i['source']} ({i['reason']})" for i in found.failed)
        warnings.warn(
            f"data_search: no answer from {named}, so results may miss them. "
            "See .failed on the result.",
            stacklevel=3,
        )
    return found
