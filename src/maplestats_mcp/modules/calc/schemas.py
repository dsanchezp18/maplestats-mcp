"""Typed inputs and results of the calc_ tools."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from maplestats_mcp.shared.argument_forms import vector_number
from maplestats_mcp.shared.i18n import call_lang, pick
from maplestats_mcp.shared.models import Provenance


# One published series: a StatCan vector, a StatCan table and coordinate, or a
# Bank of Canada Valet series (exactly one form). No class docstring on purpose:
# Pydantic would make it the schema's description, which tool_catalogue.json
# inlines into each parameter and the live tool's $ref does not, so search_tools
# and the discovery benchmark's second index would rank the calc_ tools apart.
class SeriesRef(BaseModel):
    vector_id: int | None = Field(
        default=None, description="StatCan vector id (v41690973 is 41690973)."
    )
    product_id: str | None = Field(
        default=None, description="StatCan table (14-10-0287 or 14100287), with coordinate."
    )
    coordinate: str | None = Field(
        default=None, description="Member ids of the table's series, e.g. '10.7.1.1.1.1'."
    )
    boc_series: str | None = Field(
        default=None, description="Bank of Canada Valet series name, e.g. 'V39079' or 'FXUSDCAD'."
    )

    @model_validator(mode="before")
    @classmethod
    def _read_forms(cls, data: Any) -> Any:
        # The forms the wds_ tools and the citations use: "v41690973", a table number as a
        # whole number. An unknown key was dropped in silence, and the call then failed for
        # having no series at all, which named neither the key nor the accepted ones.
        # A bare id: a whole number is a StatCan vector, a name that is not "v123" a
        # Bank of Canada series. "V39079" could be either, so it is asked for.
        if isinstance(data, int) and not isinstance(data, bool):
            data = {"vector_id": data}
        if isinstance(data, str):
            text = data.strip()
            if text.isdigit():
                data = {"vector_id": int(text)}
            elif re.fullmatch(r"(FX|AVG)\w+", text):
                data = {"boc_series": text}
            else:
                raise ValueError(
                    pick(
                        call_lang(),
                        f'write {{"vector_id": 41690973}} for a StatCan vector or '
                        f'{{"boc_series": "{text[:30]}"}} for a Bank of Canada series',
                        f'écrivez {{"vector_id": 41690973}} pour un vecteur de Statistique '
                        f'Canada ou {{"boc_series": "{text[:30]}"}} pour une série de la '
                        "Banque du Canada",
                    )
                )
        if not isinstance(data, dict):
            return data
        read = dict(data)
        for guess, real in (("vector", "vector_id"), ("table_id", "product_id")):
            if guess in read and real not in read:
                read[real] = read.pop(guess)
        unknown = sorted(str(key) for key in read if key not in cls.model_fields)
        if unknown:
            raise ValueError(
                pick(
                    call_lang(),
                    f"unknown key {', '.join(unknown)}; a series is vector_id, or product_id with "
                    "coordinate, or boc_series",
                    f"clé inconnue {', '.join(unknown)} ; une série est vector_id, ou product_id "
                    "avec coordinate, ou boc_series",
                )
            )
        if "vector_id" in read:
            read["vector_id"] = vector_number(read["vector_id"])
        if isinstance(read.get("product_id"), int):
            read["product_id"] = str(read["product_id"])
        return read


class SeriesValue(BaseModel):
    period: str = Field(description="2026-09 (month), 2026-Q3, 2026, or a date for daily data.")
    value: float | None = Field(
        description="In full units: the published value times its scale factor. Null if missing."
    )
    status: str | None = Field(
        default=None,
        description=(
            "StatCan's quality flag on this value in its own words, e.g. 'use with caution'; "
            "null when unflagged or from the Bank of Canada. Quote it with the value."
        ),
    )


class InputSeries(BaseModel):
    """A series a calculation read, with what is needed to cite it."""

    source: Literal["statcan", "boc"]
    id: str = Field(description="v41690973 for a StatCan vector, the Valet name for the Bank.")
    label: str | None = Field(default=None, description="The publisher's series title.")
    geography: str | None = Field(default=None, description="The Geography member, if any.")
    citation: str = Field(
        description=(
            "Ready to quote beside the result: publisher, table or series, vector, release or "
            "retrieval date. Add the reference periods used (values_used)."
        )
    )
    table_id: str | None = Field(
        default=None, description="StatCan table number, e.g. 14-10-0287-01."
    )
    url: str = Field(description="The table's page, or the Valet series' observations URL.")
    unit: str | None = Field(default=None, description="Unit of measure as published.")
    scale: str | None = Field(
        default=None, description="StatCan scalar factor as published, e.g. 'thousands'."
    )
    scale_multiplier: float = Field(
        default=1.0, description="Applied to every published value before the calculation."
    )
    frequency: str = Field(description="Frequency as published (monthly, quarterly, daily...).")
    periods_per_year: int | None = Field(
        default=None, description="12, 4, 1...; null for daily, weekly or irregular series."
    )
    release: str | None = Field(
        default=None, description="Release date of the newest value read (StatCan), YYYY-MM-DD."
    )
    values_used: list[SeriesValue] = Field(
        default_factory=list, description="The values the calculation used, in full units."
    )


class RatioPoint(BaseModel):
    period: str
    numerator: float | None
    denominator: float | None
    value: float | None = Field(description="Computed with `formula`; null if an input is missing.")


class RatioResult(BaseModel):
    numerator: InputSeries
    denominator: InputSeries
    frequency: str = Field(description="Frequency of the points, after any aggregation.")
    aggregation: str | None = Field(
        default=None,
        description="How published values were combined into each period, if they were; both "
        "ways when the numerator and the denominator differ.",
    )
    multiplier: float
    formula: str = Field(description="Exactly how each value was computed.")
    unit: str = Field(description="Unit of `value`.")
    points: list[RatioPoint]
    notes: list[str] = Field(default_factory=list)
    provenance: Provenance


class RankEntry(BaseModel):
    rank: int | None = Field(
        description="1 is the highest (or lowest with order='ascending'); ties share a rank. "
        "Null when the series has no value for the period."
    )
    label: str = Field(description="The place (Geography member) or the series title.")
    value: float | None
    series: InputSeries


class RankResult(BaseModel):
    period: str = Field(description="The period ranked.")
    order: str
    frequency: str
    aggregation: str | None = None
    unit: str = Field(
        description="Unit of every value ranked (they all share it), in full units: the "
        "scale words of a StatCan unit ('in thousands') are dropped, since values are scaled."
    )
    formula: str
    entries: list[RankEntry] = Field(description="Ranked first, then those with no value.")
    total: RankEntry | None = Field(
        default=None,
        description="The member that contains the others (Canada, for provinces), not ranked.",
    )
    notes: list[str] = Field(default_factory=list)
    provenance: Provenance


class GrowthResult(BaseModel):
    series: InputSeries
    start_period: str
    end_period: str
    start_value: float
    end_value: float
    years: float = Field(
        description="Years between the two periods (periods apart / periods per year)."
    )
    cagr_percent: float = Field(description="Compound annual growth rate, percent a year.")
    total_change_percent: float = Field(description="Change from start to end, percent.")
    frequency: str
    aggregation: str | None = None
    formula: str
    notes: list[str] = Field(default_factory=list)
    provenance: Provenance


class ChangeEvent(BaseModel):
    period: str = Field(description="The period (or date) whose value differs from the one before.")
    previous: float
    value: float
    change: float = Field(description="value - previous, in `change_unit`.")
    status: str | None = Field(
        default=None,
        description="StatCan's quality flag on `value` in its own words; null when unflagged.",
    )


class ChangeCountResult(BaseModel):
    series: InputSeries
    start: str
    end: str
    changes: int = Field(
        description="Number of changes of at least `threshold` (in `change_unit`) in the window."
    )
    increases: int
    decreases: int
    threshold: float = Field(
        description="Smallest change counted, in `change_unit` (full units, not the published "
        "thousands or millions): a change of exactly this size counts."
    )
    change_unit: str = Field(
        description="Unit of each change and of `threshold`: the series' unit in full units, "
        "percentage points for a rate."
    )
    baseline: SeriesValue | None = Field(
        default=None,
        description="The last value before the window, against which its first value is compared.",
    )
    events: list[ChangeEvent]
    formula: str
    notes: list[str] = Field(default_factory=list)
    provenance: Provenance


class SeriesSummary(BaseModel):
    series: InputSeries
    frequency: str
    periods: int = Field(description="Periods in the window with a value.")
    without_value: int = Field(default=0, description="Periods with no value, left out.")
    first: SeriesValue
    last: SeriesValue
    minimum: SeriesValue
    maximum: SeriesValue
    mean: float
    change: float = Field(description="last - first, in `change_unit`.")
    change_percent: float | None = Field(
        default=None,
        description="Change from first to last, percent; null for a rate (see `change`, in "
        "percentage points) or a first value of zero or less.",
    )
    change_unit: str


class SummaryResult(BaseModel):
    summaries: list[SeriesSummary]
    aggregation: str | None = None
    formula: str
    notes: list[str] = Field(default_factory=list)
    provenance: Provenance


class DeflatedPoint(BaseModel):
    period: str
    value: float | None = Field(description="As published, in full units.")
    price_index: float | None = Field(
        description="Average of the price index over the whole period; null if not all published."
    )
    real_value: float | None = Field(
        description="value × base_index ÷ price_index; null when either is missing."
    )
    status: str | None = Field(
        default=None, description="StatCan's quality flag on `value`; null when unflagged."
    )


class DeflatedSeries(BaseModel):
    series: InputSeries
    basis: Literal["current_dollars", "real", "percent", "index", "not_money", "unknown"] = Field(
        description="What the unit and titles say the published values are. Anything but "
        "current_dollars has a sentence in `warnings`."
    )
    unit: str = Field(description="Unit of `real_value`.")
    points: list[DeflatedPoint]


class DeflateResult(BaseModel):
    warnings: list[str] = Field(
        default_factory=list,
        description="Why a deflated series may be wrong to use (already real, not money, unit "
        "unknown, fiscal years). Tell the user.",
    )
    base: str = Field(description="The period whose prices the real values are in.")
    base_index: float = Field(description="Average of the price index over the base.")
    price_index: InputSeries
    deflated: list[DeflatedSeries]
    formula: str
    notes: list[str] = Field(default_factory=list)
    provenance: Provenance
