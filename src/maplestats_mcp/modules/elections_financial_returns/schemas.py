from __future__ import annotations

from pydantic import BaseModel

from maplestats_mcp.shared.models import Provenance


class ElectionOption(BaseModel):
    id: str
    label: str
    group: str | None = None


class ElectionList(BaseModel):
    act: str
    elections: list[ElectionOption]
    provenance: Provenance


class FilterOption(BaseModel):
    id: str
    label: str


class Candidate(BaseModel):
    client_id: str
    last_name: str
    first_name: str
    party: str
    electoral_district: str


class CandidateSearchResult(BaseModel):
    election_id: str
    candidates: list[Candidate]
    returned_count: int
    total_found: int
    offset: int = 0
    has_more: bool = False
    available_parties: list[FilterOption]
    available_provinces: list[FilterOption]
    provenance: Provenance


class FinancialReturnPart(BaseModel):
    candidate_client_id: str
    election_id: str
    part_code: str
    part_label: str
    return_status: str
    export_header: dict[str, str]
    sections: dict[str, list[dict[str, object]]]
    provenance: Provenance


class Contribution(BaseModel):
    """One row of the contributions register. The source's postal code is never kept.

    date_received is YYYY-MM-DD. fiscal_year_or_event_date is YYYY-MM-DD, or YYYY when the
    register gives only a year; null when it is neither.
    """

    contributor_last_name: str
    contributor_first_name: str
    contributor_middle_initial: str = ""
    city: str
    province: str
    contributor_type: str
    party: str
    recipient: str
    date_received: str | None
    fiscal_year_or_event_date: str | None
    financial_report: str
    return_part: str
    monetary: float | None
    non_monetary: float | None


class ContributionSearchResult(BaseModel):
    criteria: dict[str, str]
    contributions: list[Contribution]
    returned_count: int
    total_matched: int
    matched_after_filters: int
    offset: int = 0
    has_more: bool = False
    provenance: Provenance


class ContributionGroup(BaseModel):
    """The totals are null when the group's rows come from more than one kind of return."""

    key: str
    contributions: int
    monetary_total: float | None
    non_monetary_total: float | None


class ContributionSummary(BaseModel):
    criteria: dict[str, str]
    group_by: str
    groups: list[ContributionGroup]
    group_count: int
    total_matched: int
    rows_covered: int
    # Null when the rows come from more than one kind of return: a party's quarterly and
    # annual returns list the same contribution, so adding them would count it twice.
    monetary_total: float | None
    non_monetary_total: float | None
    first_date: str | None
    last_date: str | None
    financial_reports: list[str]
    provenance: Provenance
