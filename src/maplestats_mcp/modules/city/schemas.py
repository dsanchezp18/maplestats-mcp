from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from maplestats_mcp.shared.models import Provenance

IndicatorKey = Literal[
    "population",
    "median_household_income",
    "median_family_income",
    "rent_two_bedroom",
    "unemployment_rate",
    "crime_severity_index",
]
AreaLevel = Literal["municipality", "metropolitan_area", "police_service"]


class CityAreas(BaseModel):
    """The areas behind one city asked for."""

    city: str = Field(description="The label used in `rows`.")
    municipality: str | None = Field(
        default=None, description="Census subdivision, with its type; null when none has the name."
    )
    municipality_code: str | None = None
    metropolitan_area: str | None = Field(
        default=None,
        description="Census metropolitan area (CMA) or smaller census agglomeration (CA).",
    )
    metropolitan_code: str | None = None
    note: str | None = Field(default=None, description="Another place the name could mean.")


class CityFigure(BaseModel):
    """One published figure for one area, or why there is none."""

    indicator: IndicatorKey
    label: str
    city: str
    area_level: AreaLevel = Field(
        description="What the figure covers. Compare only rows of the same level."
    )
    area: str | None = Field(default=None, description="The area as the source table names it.")
    value: float | None = None
    unit: str
    period: str | None = Field(default=None, description="Year, month or day the value is for.")
    quality: str | None = Field(
        default=None, description="Statistics Canada's flag, e.g. 'use with caution': cite it."
    )
    standard_error: float | None = Field(
        default=None, description="Of a survey estimate, in the value's unit."
    )
    canada: float | None = Field(default=None, description="The same figure for Canada.")
    vs_first: float | None = Field(
        default=None,
        description="Difference from the first city at the same area level and period, in "
        "`vs_first_unit`. Computed by MapleStats.",
    )
    vs_first_unit: Literal["percent", "points"] | None = None
    within_sampling_error: bool | None = Field(
        default=None,
        description="True when vs_first is too small for the survey to tell the two apart "
        "(95%): do not rank them on it.",
    )
    table: str
    vector_id: int | None = Field(default=None, description="Null for census tables.")
    missing: str | None = Field(default=None, description="Why there is no value.")


class CityProfile(BaseModel):
    cities: list[CityAreas]
    rows: list[CityFigure] = Field(description="By indicator and area level, then city.")
    notes: list[str]
    citations: list[str] = Field(description="One per table; `rows.table` says which to cite.")
    provenance: Provenance
