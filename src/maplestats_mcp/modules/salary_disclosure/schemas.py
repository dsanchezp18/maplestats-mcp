"""Typed responses for the provincial salary disclosure tools."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from maplestats_mcp.modules.salary_disclosure.categories import InferredCategory
from maplestats_mcp.modules.salary_disclosure.constants import JurisdictionKey
from maplestats_mcp.shared.models import Provenance

SortOrder = Literal["amount_desc", "amount_asc", "name", "fiscal_year_desc", "fiscal_year_asc"]
GroupBy = Literal[
    "fiscal_year",
    "inferred_category",
    "fiscal_year_and_category",
    "salary_band",
    "fiscal_year_and_salary_band",
]

_CATEGORY_NOTE = (
    "Inferred by MapleStats from keywords in the position title (ordered rules, first "
    "match wins); not published by the government. 'Uncategorized' when no rule matches "
    "or the year has no titles."
)


class DisclosureYear(BaseModel):
    fiscal_year: int = Field(description="Fiscal year end: FYE N runs April 1, N-1 to March 31, N.")
    period_start: date
    period_end: date
    resource_name: str = Field(description="The file's name in the catalogue, as published.")
    resource_id: str
    file_url: str = Field(description="The CSV file, to download or cite.")
    last_modified: str | None = Field(default=None, description="When the file was last replaced.")
    size_bytes: int | None = Field(default=None, description="File size the catalogue states.")
    has_position_titles: bool = Field(
        description="False for years published with names and amounts only (BC FYE2007-2008)."
    )
    row_count: int | None = Field(
        default=None,
        description=(
            "Employees listed, once MapleStats has read the file (null before that; "
            "salary_summarize counts every year)."
        ),
    )


class JurisdictionDisclosure(BaseModel):
    jurisdiction: JurisdictionKey
    name: str = Field(description="The province, in the call's language.")
    publisher: str
    dataset_title: str
    dataset_url: str = Field(description="The catalogue page to cite.")
    threshold: int = Field(
        description=(
            "Pay at or above which a person is listed, in nominal dollars, never indexed to "
            "inflation."
        )
    )
    first_fiscal_year: int
    latest_fiscal_year: int
    fields: list[str] = Field(description="What each row carries.")
    licence: str
    years: list[DisclosureYear]


class SalaryDisclosureList(BaseModel):
    jurisdictions: list[JurisdictionDisclosure]
    inferred_categories: list[str] = Field(description=f"The categories used. {_CATEGORY_NOTE}")
    provenance: Provenance


class SalaryRow(BaseModel):
    fiscal_year: int = Field(description="Fiscal year end (FYE N: April N-1 to March N).")
    name: str | None = Field(
        description="As published, shown 'Last, First'; null when include_names=false."
    )
    position_title: str = Field(description="As published (often abbreviated); '' when none.")
    inferred_category: InferredCategory = Field(description=_CATEGORY_NOTE)
    amount: float = Field(description="Gross salary paid in the fiscal year, CAD, as published.")


class SalarySearchResult(BaseModel):
    jurisdiction: JurisdictionKey
    fiscal_years: list[int] = Field(description="The fiscal years searched.")
    total_matches: int = Field(description="Rows matching every filter, before paging.")
    offset: int
    limit: int
    sort: SortOrder
    include_names: bool = Field(description="False when names were left out of the rows.")
    rows: list[SalaryRow]
    filters: dict[str, str | int | float] = Field(default_factory=dict)
    dataset_url: str
    provenance: Provenance


class SalaryGroup(BaseModel):
    fiscal_year: int | None = Field(default=None, description="Set when grouped by fiscal year.")
    period_start: date | None = None
    period_end: date | None = None
    inferred_category: InferredCategory | None = Field(
        default=None, description=f"Set when grouped by category. {_CATEGORY_NOTE}"
    )
    category_label: str | None = Field(
        default=None, description="The category's name in the call's language."
    )
    band_from: int | None = Field(
        default=None,
        description="Set when grouped by salary band: the band's lower bound, CAD (included).",
    )
    band_to: int | None = Field(
        default=None, description="The band's upper bound, CAD (not included)."
    )
    count: int = Field(description="Employees listed (rows).")
    total: float = Field(description="Sum of their pay, CAD.")
    median: float
    mean: float
    min: float
    max: float


class SalarySummary(BaseModel):
    jurisdiction: JurisdictionKey
    group_by: GroupBy
    fiscal_years: list[int] = Field(description="The fiscal years summarized.")
    threshold: int = Field(description="Listing threshold in nominal dollars (never indexed).")
    band_width: int | None = Field(
        default=None, description="Width of each salary band, CAD (band groupings only)."
    )
    groups: list[SalaryGroup]
    total_count: int
    total_amount: float
    filters: dict[str, str | int | float] = Field(default_factory=dict)
    dataset_url: str
    method: str = Field(description="How the figures were computed.")
    provenance: Provenance
