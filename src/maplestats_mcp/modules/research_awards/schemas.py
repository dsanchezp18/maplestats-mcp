from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from maplestats_mcp.shared.models import Provenance

FileKind = Literal["awards", "co_applicants", "partners", "workbook", "definitions", "archive"]
GroupBy = Literal["council", "institution", "province", "program", "research_area", "fiscal_year"]


class AwardFile(BaseModel):
    council: str = Field(description="nserc, sshrc or cihr.")
    fiscal_year: int | None = Field(
        description="Starting year of the fiscal year (2025 is April 2025 to March 2026)."
    )
    fiscal_year_label: str | None = Field(description="The same fiscal year as '2025-26'.")
    kind: FileKind = Field(
        description="awards (payments), co_applicants, partners, workbook (CIHR: all of these "
        "in one XLSX), definitions (column dictionary), archive (superseded, not read)."
    )
    name: str = Field(description="The file's name on the Open Government Portal.")
    url: str
    format: str
    size_bytes: int | None = Field(
        description="File size; for NSERC and SSHRC it is read only when fiscal_year is given."
    )
    last_modified: str | None = Field(description="When the file or its portal entry last changed.")
    in_year: bool = Field(
        description="True for a CIHR quarterly workbook of a fiscal year still under way: "
        "it lists awards but publishes no amount paid."
    )
    read_by_search: bool = Field(description="Whether research_awards_search reads this file.")


class FilesResult(BaseModel):
    files: list[AwardFile]
    count: int
    fiscal_years: dict[str, str] = Field(
        description="Per council, the range of fiscal years with an awards file."
    )
    notes: list[str]
    provenance: Provenance


class TeamMember(BaseModel):
    name: str
    role: str | None
    institution: str | None
    province: str | None
    country: str | None


class PartnerOrganization(BaseModel):
    organization: str
    organization_type: str | None
    role: str | None
    province: str | None
    country: str | None


class AwardRow(BaseModel):
    council: str
    fiscal_year: int = Field(description="Starting year of the April-to-March fiscal year.")
    fiscal_year_label: str
    award_id: str = Field(
        description="NSERC ApplicationID, SSHRC File_Number (cle before 2020), CIHR "
        "FundingReferenceNumber. The same id recurs in each fiscal year the award was paid."
    )
    recipient: str | None
    institution: str | None
    province: str | None = Field(description="As published (for CIHR, of the institution paid).")
    province_code: str | None = Field(description="Two-letter code when it is a province.")
    program: str | None
    title: str | None
    keywords: str | None
    amount_paid_in_fiscal_year: float | None = Field(
        description="Paid in this fiscal year, nominal dollars: one instalment of a multi-year "
        "award, not its total value. None when the file gives no amount."
    )
    research_area: str | None
    research_area_field: str = Field(description="The council's field research_area is taken from.")
    details: dict[str, str] = Field(description="The council's own other fields, as published.")
    co_applicants: list[TeamMember] | None = None
    partners: list[PartnerOrganization] | None = None
    summary: str | None = None
    source_file: str


class FileRead(BaseModel):
    council: str
    fiscal_year: int
    fiscal_year_label: str
    url: str
    payment_rows: int
    last_modified: str | None
    in_year: bool


class Totals(BaseModel):
    payment_rows: int = Field(description="Rows matched: one per payment line per fiscal year.")
    distinct_awards: int = Field(
        description="Distinct award ids within each council: an award paid in three of the "
        "fiscal years read counts once."
    )
    amount_paid: float = Field(
        description="Sum of the amounts paid in the fiscal years read, nominal dollars."
    )
    rows_without_amount: int = Field(description="Matched rows whose file gives no amount.")


class SearchResult(BaseModel):
    awards: list[AwardRow]
    returned_count: int
    offset: int
    limit: int
    totals: Totals
    amount_definition: str
    files_read: list[FileRead]
    not_published: list[str] = Field(description="Council-years asked for that have no file.")
    provenance: Provenance


class Group(BaseModel):
    key: str
    council: str | None = Field(description="Set when the group belongs to one council.")
    amount_paid: float
    payment_rows: int
    distinct_awards: int
    rows_without_amount: int


class SummaryResult(BaseModel):
    group_by: GroupBy
    groups: list[Group]
    group_count: int = Field(description="Number of groups before the top_n cut.")
    totals: Totals
    amount_definition: str
    files_read: list[FileRead]
    not_published: list[str]
    provenance: Provenance
