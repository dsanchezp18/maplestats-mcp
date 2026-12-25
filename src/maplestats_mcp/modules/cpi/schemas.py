"""Inputs and results of the cpi_ tool."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from maplestats_mcp.shared.models import Provenance

CategoryKey = Literal[
    "groceries",
    "restaurants",
    "rent",
    "mortgage_interest",
    "home_replacement",
    "property_tax",
    "home_insurance",
    "home_repairs",
    "other_owner_costs",
    "utilities",
    "household_operations",
    "furnishings",
    "clothing",
    "private_transport",
    "public_transport",
    "health_care",
    "personal_care",
    "recreation",
    "education_reading",
    "alcohol_tobacco_cannabis",
]
Household = Literal["all", "renter", "owner_with_mortgage", "owner_without_mortgage"]


# No docstring on purpose: Pydantic would put it in the parameter's schema (see calc).
class SpendingItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: CategoryKey
    amount: float = Field(
        description="What the household spends on it now, in dollars. Every amount for the "
        "same length of time (all per month, or all per year)."
    )


class CategoryResult(BaseModel):
    category: str
    label: str
    share_percent: float = Field(description="Share of the spending counted, at latest prices.")
    amount: float = Field(
        description="At the latest month's prices: as given, or dollars a year per household."
    )
    change_percent: float = Field(description="12-month change of this category's price index.")
    contribution_points: float = Field(description="Points added to the rate; they add up to it.")
    index_year_ago: float
    index_latest: float
    vector_id: int


class TrendPoint(BaseModel):
    period: str = Field(description="YYYY-MM.")
    estimate_percent: float
    official_percent: float
    high_interest_percent: float | None = Field(
        default=None, description="The estimate if more of each mortgage payment were interest."
    )


class PersonalInflation(BaseModel):
    period: str = Field(description="Latest CPI month, YYYY-MM.")
    year_ago: str
    who: str
    estimate_percent: float = Field(description="12-month change of this spending's cost.")
    official_percent: float = Field(description="Statistics Canada's all-items CPI, Canada.")
    difference_points: float
    reading: Literal["higher", "lower", "about_the_same"] = Field(
        description="about_the_same: under 0.5 points, the method's largest error since 2023."
    )
    survey_year: str | None = Field(default=None, description="Year of the purchases.")
    interest_share_percent: float | None = Field(
        default=None, description="Part of a mortgage payment counted as interest."
    )
    high_interest_share_percent: float | None = Field(
        default=None, description="The part in the national accounts, for high_interest_percent."
    )
    categories: list[CategoryResult]
    trend: list[TrendPoint] = Field(description="Same spending, earlier months.")
    not_entered: list[str] = Field(description="Categories counted as zero.")
    formula: str
    notes: list[str]
    citations: list[str]
    provenance: Provenance
