from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

from maplestats_mcp.shared.models import Provenance


class MinimumWageRate(BaseModel):
    code: str = Field(
        description="Province or territory code (AB, ON...). CA is the federal jurisdiction: "
        "federally regulated employers, not a national rate."
    )
    jurisdiction: str = Field(description="Name as published.")
    effective_date: date = Field(description="First day of the rate.")
    until: date | None = Field(
        description="Last day before the next published rate for the same people or area, or "
        "for the whole jurisdiction; null for its latest."
    )
    wage: float | None = Field(description="Dollars per hour; null where the file has no figure.")
    applies_to: str | None = Field(
        description="Who or where the rate covers, as published. Null: no restriction stated."
    )
    in_force: bool = Field(description="In force today. False for past and announced rates.")
    conflicting: bool = Field(
        description="The file gives this jurisdiction another rate for the same date with "
        "nothing to tell the two apart. Check the province's own page before quoting it."
    )
    source_url: str | None = Field(
        default=None,
        description="The jurisdiction's own page, for a rate ESDC's file lacks or misdates. "
        "Null: as in the file.",
    )


class MinimumWageRates(BaseModel):
    on_date: date | None = Field(description="The date asked for, when one was.")
    rates: list[MinimumWageRate]
    rates_matched: int
    notes: list[str] = Field(default_factory=list)
    provenance: Provenance
