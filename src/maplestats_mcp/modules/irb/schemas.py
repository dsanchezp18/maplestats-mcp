"""Typed responses for the IRB Refugee Protection Division tools."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from maplestats_mcp.shared.models import Provenance

RpdTable = Literal["claims", "decisions"]


class RpdClaimsYear(BaseModel):
    """One calendar year of the "Claims by Country of Alleged Persecution" tables."""

    year: int
    period: str = Field(
        description="The months the year's table covers, e.g. 'January to September 2026'."
    )
    through_quarter: int | None = Field(
        description="Last calendar quarter the table covers (4 for a finished year)."
    )
    partial_year: bool = Field(
        description="True when the table stops before December: a year to date, not a year."
    )
    pending_as_of: str | None = Field(
        default=None,
        description="Date of the pending count (YYYY-MM-DD), read from the year's page; null "
        "for a year whose page was not opened (irb_list_quarters opens the latest only).",
    )
    page_modified: str | None = Field(
        default=None, description="The page's own 'Date modified' (YYYY-MM-DD), where read."
    )
    url: str


class RpdSnapshotFile(BaseModel):
    """One open-data file: every year from 2013 to its snapshot quarter, cumulative."""

    snapshot: str = Field(description="Snapshot quarter, e.g. '2026Q3'.")
    year: int
    quarter: int
    language: str
    format: str
    revised: bool = Field(description="True for a file the IRB re-issued ('revised').")
    last_modified: str | None = None
    datastore_active: bool = Field(
        description="True when the ckan_ DataStore tools can query the file's rows."
    )
    resource_id: str
    url: str


class RpdQuartersResult(BaseModel):
    claims_years: list[RpdClaimsYear]
    snapshot_files: list[RpdSnapshotFile]
    latest_snapshot: str | None
    dataset_modified: str | None = None
    notes: list[str]
    provenance: Provenance


class RpdOutcomeRow(BaseModel):
    """One country (or the source's Total row) in one calendar year.

    A count is null when the source shows no number: `markers` then holds what it shows
    instead. '--' is a number the IRB withheld: every value under 20 and, where one hidden
    value could be worked out from the total, the next-lowest value too, which can be 20
    or more. A null is never a zero.
    """

    country: str = Field(description="The row's label as published, in the call's language.")
    iso3: str | None = Field(
        default=None, description="ISO 3166-1 alpha-3 code; null for Stateless, Unknown, Total."
    )
    year: int
    referred: int | None = None
    accepted: int | None = None
    rejected: int | None = None
    abandoned: int | None = None
    withdrawn_and_other: int | None = None
    finalized_total: int | None = None
    pending: int | None = None
    positive: int | None = Field(default=None, description="table='decisions' only.")
    negative: int | None = Field(default=None, description="table='decisions' only.")
    other: int | None = Field(default=None, description="table='decisions' only.")
    markers: dict[str, str] = Field(
        default_factory=dict,
        description="Field name -> the text published in place of a number ('--' = a "
        "number the IRB withheld: a value under 20, or one of 20 or more hidden beside it; "
        "anything else is the page's own typo, kept as shown).",
    )
    acceptance_rate_pct: float | None = Field(
        default=None,
        description="See acceptance_rate_formula; null when a count it needs is not published.",
    )


class RpdTotals(BaseModel):
    """Sums over every matching row (not only the rows returned)."""

    rows_summed: int
    covers: str = Field(description="The quarters the sums cover, e.g. '2024 Q1 to 2026 Q3'.")
    partial_years: list[int] = Field(
        description="Years in the sums that are a year to date, not a full year."
    )
    referred: int | None = None
    accepted: int | None = None
    rejected: int | None = None
    abandoned: int | None = None
    withdrawn_and_other: int | None = None
    finalized_total: int | None = None
    pending: int | None = Field(
        default=None, description="A stock, not summed over years: the last year's count."
    )
    pending_as_of: str | None = None
    positive: int | None = None
    negative: int | None = None
    other: int | None = None
    not_summed: list[str] = Field(
        description="Measures left null because a row's value is suppressed or missing."
    )
    acceptance_rate_pct: float | None = None


class RpdOutcomesResult(BaseModel):
    table: RpdTable
    country_query: str | None
    matched_countries: list[str]
    snapshot: str | None = Field(
        default=None, description="table='decisions': the snapshot quarter read."
    )
    years: list[RpdClaimsYear]
    rows: list[RpdOutcomeRow]
    totals: RpdTotals | None
    total_matching: int
    returned_count: int
    truncated: bool
    acceptance_rate_formula: str
    notes: list[str]
    provenance: Provenance
