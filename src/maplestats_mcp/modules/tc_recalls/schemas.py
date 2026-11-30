"""Typed responses for Transport Canada's vehicle recall API."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

from maplestats_mcp.shared.models import Provenance


class RecallRow(BaseModel):
    recall_number: str
    manufacturer: str | None = None
    make: str | None = None
    model: str | None = None
    model_year: int | None = None
    recall_date: date | None = None


class RecallSearchResult(BaseModel):
    recalls: list[RecallRow] = Field(
        description="In recall-date order, as `order` says. One entry per recall, model and "
        "model year, so a recall number repeats."
    )
    returned_count: int = Field(description="Entries in `recalls` on this page, not recalls.")
    total_matched: int = Field(
        description="Model-year entries matching the filters, all pages (one per recall, "
        "model and model year, so one recall counts many times: not recalls); a lower bound "
        "when all_rows_read is false."
    )
    distinct_recalls: int | None = Field(
        default=None,
        description="Distinct recall numbers among the entries on this page: the number of "
        "recalls shown, which is at most `returned_count`. Pages overlap (a recall can span "
        "two), so these counts do not add up: see `distinct_recalls_total`.",
    )
    distinct_recalls_total: int | None = Field(
        default=None,
        description="Distinct recall numbers among every matching entry read (all pages): "
        "how many recalls matched. A lower bound when all_rows_read is false.",
    )
    all_rows_read: bool = Field(
        default=True,
        description="False when the search matched more rows than MapleStats reads "
        "(100,000): only the API's oldest rows were read and sorted.",
    )
    has_more: bool = Field(description="True when a later page holds more recalls.")
    order: str = Field(description="'newest' (recall date, newest first) or 'oldest'.")
    page: int
    limit: int
    note: str | None = None
    provenance: Provenance


class AffectedVehicle(BaseModel):
    make: str | None = None
    model: str | None = None
    model_year: int | None = None


class RecallDetail(BaseModel):
    recall_number: str
    manufacturer_recall_number: str | None = None
    recall_date: date | None = None
    category: str | None = None
    system: str | None = None
    notification_type: str | None = None
    units_affected: int | None = None
    description: str | None = Field(
        default=None, description="Issue, safety risk, and corrective action (LF line breaks)."
    )
    affected_vehicles: list[AffectedVehicle]
    provenance: Provenance
