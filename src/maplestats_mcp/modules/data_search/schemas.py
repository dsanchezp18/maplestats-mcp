"""Response models of data_search."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from maplestats_mcp.shared.models import Provenance

HitKind = Literal["table", "series", "indicator", "dataset", "file", "tool"]


class DataHit(BaseModel):
    """One table, series, dataset, indicator, file or tool that matches the query."""

    source: str = Field(description="Source key, e.g. 'statcan', 'boc', 'ckan:on'.")
    id: str = Field(description="Its identifier in that source.")
    title: str
    description: str | None = None
    kind: HitKind
    tool: str = Field(description="Tool to run next, through call_tool.")
    arguments: dict[str, Any] = Field(description="Arguments for that tool.")
    needs: list[str] = Field(
        default_factory=list,
        description="Required arguments of that tool which the search cannot fill.",
    )
    period: str | None = Field(default=None, description="Periods covered, when the source says.")
    url: str | None = None
    score: float = Field(description="Ranking score; compare only within one result.")
    also_in: list[str] = Field(
        default_factory=list, description="Other sources that listed the same title."
    )


class SourceIssue(BaseModel):
    """Sources that gave no answer, or were not asked, and why."""

    reason: Literal[
        "failed",
        "timeout",
        "blocked",
        "not_in_query_place",
        "city_portal",
        "disabled",
        "duplicate",
    ]
    sources: list[str]
    detail: str | None = None


class DataSearchResult(BaseModel):
    query: str
    results: list[DataHit]
    total_matches: int = Field(description="Matching rows before the limits.")
    searched: list[str] = Field(description="Sources that returned at least one candidate.")
    empty: list[str] = Field(description="Sources that answered with nothing for this query.")
    failed: list[SourceIssue] = Field(
        default_factory=list, description="Sources that could not answer; results miss them."
    )
    skipped: list[SourceIssue] = Field(default_factory=list, description="Sources not asked.")
    elapsed_seconds: float
    provenance: Provenance
