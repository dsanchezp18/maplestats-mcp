"""Typed results of the gac_aid tools."""

from __future__ import annotations

from pydantic import BaseModel, Field

from maplestats_mcp.shared.models import Provenance

_COMMITMENT = (
    "Outgoing commitments (IATI transaction type 2), summed. Never added to disbursements."
)
_DISBURSEMENT = (
    "Disbursements (IATI transaction type 3), summed net of negative entries. Never added to "
    "commitments."
)


class GacAidFile(BaseModel):
    """One IATI activity file a result was read from."""

    key: str = Field(description="The file's key in its name: 2, 3, 4, 4a, 4b or 4c.")
    url: str
    status_code: str = Field(description="The IATI activity-status code of every project in it.")
    status: str
    generated: str | None = Field(description="The file's own generated-datetime.")
    projects: int


class GacAidShare(BaseModel):
    """A recipient country or region, or a sector, with its share of the project."""

    kind: str = Field(description="'country', 'region' or 'sector'.")
    code: str = Field(
        description="ISO 3166-1 alpha-2 country code, DAC region code or DAC purpose code."
    )
    name: str | None = Field(description="The code's label; null for a code with no label.")
    percentage: float | None = Field(
        description="The percentage GAC reports for it; null when the file gives none."
    )
    commitment: float | None = Field(
        default=None,
        description="Project commitments times this share (see share_percent).",
    )
    disbursement: float | None = Field(
        default=None,
        description="Project disbursements times this share (see share_percent).",
    )
    share_percent: float | None = Field(
        default=None,
        description=(
            "The share used to attribute amounts: the reported percentage, or an equal part "
            "when the project gives no percentages."
        ),
    )


class GacAidOrganisation(BaseModel):
    role_code: str
    role: str = Field(description="Funding, Extending or Implementing (the executing partner).")
    name: str | None
    ref: str | None = Field(description="The organisation's IATI identifier, when given.")
    type_code: str | None
    type: str | None
    crs_channel_code: str | None = None


class GacAidProjectRow(BaseModel):
    project_number: str = Field(description="GAC's project number, e.g. P006742001.")
    iati_identifier: str
    title: str
    status_code: str | None
    status: str | None
    start_date: str | None = Field(description="Actual start date; null when unknown.")
    end_date_planned: str | None
    end_date_actual: str | None
    executing_partner: str | None
    recipients: list[GacAidShare] = Field(
        description="Countries and regions, largest share first (the first few)."
    )
    recipient_count: int
    sectors: list[GacAidShare] = Field(description="Sectors, largest share first (the first few).")
    sector_count: int
    currency: str | None
    total_commitment: float = Field(description=_COMMITMENT + " The whole project, all years.")
    total_disbursement: float = Field(description=_DISBURSEMENT + " The whole project, all years.")
    filter_share_percent: float | None = Field(
        default=None,
        description=(
            "With a country, region or sector filter: the share of the project that falls "
            "under the filter (the percentages multiplied)."
        ),
    )
    attributed_commitment: float | None = Field(
        default=None, description="total_commitment times filter_share_percent."
    )
    attributed_disbursement: float | None = Field(
        default=None, description="total_disbursement times filter_share_percent."
    )
    snippet: str | None = Field(default=None, description="The start of the description.")
    url: str = Field(description="The project's page in GAC's Project Browser.")


class GacAidTotals(BaseModel):
    """Totals over the matching projects, meaning the same in both tools that return them.

    commitment and disbursement count every matching project in full, whatever share of it
    a country, region or sector filter keeps; attributed_commitment and
    attributed_disbursement count only that share.
    """

    projects: int = Field(
        description="Matching projects. In gac_aid_summarize with year_from or year_to, only "
        "those with a commitment or disbursement dated in those years."
    )
    currency: str
    commitment: float = Field(
        description=(
            "Outgoing commitments (IATI transaction type 2) of every matching project in "
            "full: all years in gac_aid_search_projects, the transactions dated in "
            "year_from to year_to in gac_aid_summarize when a window is set. Not reduced "
            "by a country, region or sector filter (see attributed_commitment). Never "
            "added to disbursements."
        )
    )
    disbursement: float = Field(
        description=(
            "Disbursements (IATI transaction type 3, net of negative entries) of every "
            "matching project in full, over the same years as commitment. Not reduced by a "
            "country, region or sector filter (see attributed_disbursement). Never added "
            "to commitments."
        )
    )
    attributed_commitment: float | None = Field(
        default=None,
        description="With a country, region or sector filter: commitments times each "
        "project's share under the filter, over the same years as commitment. Null without "
        "such a filter, when commitment is already the whole figure. In "
        "gac_aid_summarize it is what the rows' commitments add up to.",
    )
    attributed_disbursement: float | None = Field(
        default=None,
        description="With a country, region or sector filter: disbursements times each "
        "project's share under the filter, over the same years as disbursement. Null "
        "without such a filter. In gac_aid_summarize it is what the rows' disbursements "
        "add up to.",
    )


class GacAidSearchResult(BaseModel):
    total_matches: int
    returned_count: int
    offset: int
    next_offset: int | None
    filters: dict[str, str] = Field(description="How each filter was read.")
    totals: GacAidTotals = Field(description="Over every matching project, not only this page.")
    projects: list[GacAidProjectRow]
    notes: list[str]
    files: list[GacAidFile]
    provenance: Provenance


class GacAidYearAmount(BaseModel):
    year: str = Field(description="Fiscal year '2023-2024' (April to March) or calendar '2023'.")
    year_basis: str = Field(description="'fiscal' (April 1 to March 31) or 'calendar'.")
    transaction_type_code: str
    transaction_type: str
    amount: float
    currency: str | None
    value_date_from: str | None = Field(description="Earliest value date summed.")
    value_date_to: str | None = Field(description="Latest value date summed.")
    transactions: int


class GacAidBudget(BaseModel):
    kind: str = Field(description="Original budget, revised budget or planned disbursement.")
    period_start: str | None
    period_end: str | None
    amount: float
    currency: str | None
    value_date: str | None


class GacAidMarker(BaseModel):
    code: str
    name: str | None
    vocabulary: str = Field(description="'1' OECD DAC policy marker, '99' GAC's own.")
    significance_code: str | None
    significance: str | None


class GacAidResultText(BaseModel):
    title: str | None
    text: str | None


class GacAidLocation(BaseModel):
    latitude: float | None
    longitude: float | None
    geonames_id: str | None


class GacAidProject(BaseModel):
    project_number: str
    iati_identifier: str
    title: str
    description: str | None
    status_code: str | None
    status: str | None
    humanitarian: bool
    start_date: str | None
    end_date_planned: str | None
    end_date_actual: str | None
    last_updated: str | None
    organisations: list[GacAidOrganisation]
    countries: list[GacAidShare]
    regions: list[GacAidShare]
    sectors: list[GacAidShare]
    policy_markers: list[GacAidMarker]
    collaboration_type: str | None
    finance_type: str | None
    aid_type: str | None
    crs_id: str | None = Field(description="The project's OECD Creditor Reporting System id.")
    currency: str | None
    total_commitment: float = Field(description=_COMMITMENT)
    total_disbursement: float = Field(description=_DISBURSEMENT)
    transactions_by_year: list[GacAidYearAmount]
    budgets: list[GacAidBudget]
    results: list[GacAidResultText]
    locations: list[GacAidLocation]
    url: str
    notes: list[str]
    files: list[GacAidFile]
    provenance: Provenance


class GacAidSummaryRow(BaseModel):
    key: str = Field(description="Country, region or sector code, year, partner or status.")
    label: str | None
    kind: str = Field(
        description=(
            "'country', 'region', 'sector', 'year', 'partner' or 'status'; 'unallocated' for "
            "the part of projects no percentage covers, 'not_stated' for projects that name "
            "none, 'unknown_date' for transactions with no date."
        )
    )
    projects: int = Field(
        description="Projects with a share in this row (a project with several countries or "
        "sectors is counted in each); with year_from or year_to, only those with a "
        "commitment or disbursement dated in the window."
    )
    commitment: float = Field(
        description=_COMMITMENT
        + " Each project's amount times its share in this row; see GacAidSummary.measure."
    )
    disbursement: float = Field(
        description=_DISBURSEMENT
        + " Each project's amount times its share in this row; see GacAidSummary.measure."
    )


class GacAidSummary(BaseModel):
    group_by: str
    year_basis: str
    currency: str
    measure: str = Field(description="Exactly what the two amount columns sum.")
    filters: dict[str, str]
    matching_projects: int = Field(
        description="Projects counted once each. With year_from or year_to, only those with "
        "a commitment or disbursement dated in the window."
    )
    total: GacAidTotals = Field(
        description="Over every matching project, including those of rows cut from this "
        "page. commitment and disbursement are whole projects; under a country, region or "
        "sector filter the rows add up to attributed_commitment and attributed_disbursement "
        "instead."
    )
    total_rows: int
    returned_count: int
    rows: list[GacAidSummaryRow]
    notes: list[str]
    files: list[GacAidFile]
    provenance: Provenance
