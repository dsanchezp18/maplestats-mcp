"""Typed response models for the OSFI financial returns."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from maplestats_mcp.shared.models import Provenance

Industry = Literal[
    "banks",
    "trust",
    "loan",
    "foreign_bank_branches",
    "property_casualty",
    "life",
    "fraternal",
    "retail_associations",
]


class ReturnInfo(BaseModel):
    return_id: str = Field(description="Pass to the other osfi_ tools, e.g. 'banks:M4'.")
    industry: str
    code: str
    title: str
    frequency: str = Field(description="'monthly' or 'quarterly' (annual returns included).")
    default_institution: str = Field(description="Industry total used when none is given.")
    first_period: str
    last_period: str | None = Field(default=None, description="Set only for ended returns.")
    url: str = Field(description="The dataset page on open.canada.ca.")


class ReturnList(BaseModel):
    returns: list[ReturnInfo]
    returned_count: int
    provenance: Provenance


class DataPoint(BaseModel):
    data_point: str = Field(description="Data point address, e.g. '0488'.")
    label: str


class DataPointList(BaseModel):
    return_id: str
    institution: str
    ref_date: str = Field(description="The period whose data points are listed.")
    data_points: list[DataPoint]
    total_matched: int
    returned_count: int
    provenance: Provenance


class Observation(BaseModel):
    ref_date: str = Field(description="Month-end date, or fiscal quarter such as '2026-Q3'.")
    institution: str
    data_point: str
    label: str
    value: float | None = Field(description="As published; OSFI states no unit.")
    flag: str | None = Field(
        default=None,
        description="Set on a monthly total whose month has far fewer filers than the month "
        "before: the total is incomplete and must not be compared or cited as final.",
    )


class ReturnData(BaseModel):
    return_id: str
    title: str
    period_basis: str
    rows: list[Observation]
    returned_count: int
    provenance: Provenance
