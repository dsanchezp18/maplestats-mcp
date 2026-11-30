"""Typed response models for the WHO Global Health Observatory module.

Field names of the API's rows, read live on 2026-11-29: `IndicatorCode`, `SpatialDimType`
(COUNTRY, REGION, WORLDBANKINCOMEGROUP or GLOBAL), `SpatialDim`, `TimeDimType` (always YEAR
in 300 indicators sampled), `TimeDim` (the year, the last one of a span), `Dim1`/`Dim2`/
`Dim3` with their `...Type` (a dimension such as SEX or AGEGROUP, and a value code),
`DataSourceDim`, `Value` (the published text), `NumericValue`, `Low`, `High` (an
estimate's bounds, never rows of their own), `Comments`, `Date` (when WHO last updated the
row), `TimeDimensionValue` ("2018-2019" for a span). The models carry labels, not bare
codes, with the codes beside them where a caller needs them to filter.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from maplestats_mcp.shared.models import Provenance

PlaceKind = Literal["country", "region", "income_group", "global"]
Order = Literal["desc", "asc"]


class IndicatorSummary(BaseModel):
    code: str = Field(description="WHO indicator code, e.g. WHOSIS_000001.")
    name: str = Field(description="WHO's indicator name (English).")


class IndicatorSearchResult(BaseModel):
    query: str
    indicators: list[IndicatorSummary]
    total_matches: int
    ignored_words: list[str] = Field(
        default_factory=list,
        description="Query words that appear in no indicator name, so were not required.",
    )
    notes: list[str] = Field(default_factory=list)
    provenance: Provenance


class Place(BaseModel):
    code: str = Field(description="ISO3 country code, WHO region code, WB_ income group or GLOBAL.")
    name: str
    kind: PlaceKind
    who_region: str | None = Field(default=None, description="WHO region of a country.")


class Observation(BaseModel):
    year: int = Field(description="Reference year; the last year when WHO's period spans several.")
    period: str | None = Field(
        default=None, description="WHO's period when it is not one calendar year, e.g. 2018-2019."
    )
    value: float | None = Field(
        default=None,
        description=(
            "WHO's numeric value, full precision. Null when WHO publishes no number "
            "(Yes, No, a dash, a text answer, a number held only as text): read value_text."
        ),
    )
    value_text: str | None = Field(
        default=None,
        description=(
            "WHO's published text for the value, e.g. '80.5 [80.3-80.7]' or 'Yes'. A bound "
            "written '>98' keeps its sign here, which `high` cannot."
        ),
    )
    low: float | None = Field(default=None, description="Lower bound of WHO's estimate.")
    high: float | None = Field(default=None, description="Upper bound of WHO's estimate.")
    sex: str | None = Field(default=None, description="Sex label when the row is split by sex.")
    breakdown: str | None = Field(
        default=None,
        description="Other breakdowns as 'Dimension: label; ...', e.g. 'Age Group: 18+ years'.",
    )
    comment: str | None = Field(default=None, description="WHO's comment on this row, if any.")
    projection: bool = Field(
        default=False,
        description=(
            "True when WHO marks the row as a projection in its comment, or its year is after "
            "the current year: an estimate of the future, not an observation."
        ),
    )
    data_source: str | None = Field(default=None, description="WHO's data source label, if any.")


class DimensionValue(BaseModel):
    code: str
    label: str
    parent: str | None = Field(default=None, description="Parent value label (a country's region).")


class Dimension(BaseModel):
    code: str = Field(description="WHO dimension code, e.g. SEX or AGEGROUP.")
    name: str
    values: list[DimensionValue] = Field(default_factory=list)


class IndicatorSeries(BaseModel):
    indicator_code: str
    indicator_name: str
    place: Place
    observations: list[Observation] = Field(description="Oldest year first.")
    returned_count: int
    latest_year: int | None = Field(
        default=None,
        description=(
            "The latest observed year WHO has for this place and breakdown (projections "
            "excluded), whether or not it is among the observations returned; null when "
            "every row is a projection."
        ),
    )
    projected_years: list[int] = Field(
        default_factory=list,
        description=(
            "Years WHO publishes only as projections for this place and breakdown, whether "
            "or not they are among the observations returned."
        ),
    )
    dimensions: list[Dimension] = Field(
        default_factory=list,
        description="Breakdowns this indicator has for the place, with the values that occur.",
    )
    citation: str = Field(description="Quote it with the values (WHO's attribution format).")
    notes: list[str] = Field(default_factory=list)
    provenance: Provenance


class PlaceValue(BaseModel):
    rank: int | None = Field(
        default=None,
        description=(
            "1 = first in the comparison's `order` (highest value when desc, lowest when "
            "asc), among the countries ranked that year."
        ),
    )
    place: Place
    year: int | None = Field(description="The year this value is for.")
    period: str | None = None
    value: float | None = None
    value_text: str | None = None
    low: float | None = None
    high: float | None = None
    comment: str | None = None
    projection: bool = Field(
        default=False,
        description=(
            "True when this value is a WHO projection (its comment says so, or its year is "
            "after the current year), not an observation."
        ),
    )
    note: str | None = Field(default=None, description="Why this place is not ranked, if so.")


class CountryComparison(BaseModel):
    indicator_code: str
    indicator_name: str
    reference_year: int = Field(description="The one year every ranked value is for.")
    breakdown: str = Field(description="The breakdown compared, e.g. 'Sex: Both sexes'.")
    order: Order = Field(
        description=(
            "How the countries are ranked: desc = rank 1 is the highest value, asc = rank 1 "
            "is the lowest. Which end is better depends on the indicator."
        )
    )
    ranked: list[PlaceValue] = Field(
        description="In rank order (see `order`); every value is for reference_year."
    )
    reference_values: list[PlaceValue] = Field(
        default_factory=list,
        description="Regions, income groups or the world asked for, same year, never ranked.",
    )
    not_ranked: list[PlaceValue] = Field(
        default_factory=list,
        description=(
            "Countries left out of the ranking, each with a note: no value for reference_year "
            "(their latest year is shown), only text, or only a projection."
        ),
    )
    canada_rank: int | None = None
    ranked_countries: int
    citation: str
    notes: list[str] = Field(default_factory=list)
    provenance: Provenance


class DimensionList(BaseModel):
    indicator: str | None = None
    dimension: str | None = None
    dimensions: list[Dimension] = Field(
        default_factory=list, description="Dimension types, without values."
    )
    values: list[DimensionValue] = Field(default_factory=list)
    total: int
    notes: list[str] = Field(default_factory=list)
    provenance: Provenance
