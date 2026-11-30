from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from maplestats_mcp.shared.models import Provenance

Jurisdiction = Literal["AB", "SK"]


# --- files ---------------------------------------------------------------------------------


class VolumeCoverage(BaseModel):
    """Which production months a jurisdiction's volumetric files cover."""

    jurisdiction: Jurisdiction
    first_month: str | None = Field(
        default=None, description="Oldest month found (YYYY-MM); the window starts in January."
    )
    latest_month: str | None = Field(default=None, description="Newest month published (YYYY-MM).")
    months: int | None = Field(
        default=None, description="Months from first_month to latest_month, inclusive."
    )
    url_pattern: str = Field(description="The URL of one month's file; replace YYYY-MM.")


class InfraFileEntry(BaseModel):
    jurisdiction: Jurisdiction
    name: str = Field(description="The file name in the URL, e.g. 'Facility Infrastructure'.")
    url: str
    title: str
    read_by: str | None = Field(
        default=None, description="The tool of this module that reads it; null when none does."
    )
    notes: str = Field(description="Rows and sizes as observed on the date in `checked_on`.")


class PetrinexFileList(BaseModel):
    volumetrics: list[VolumeCoverage] = Field(default_factory=list)
    infrastructure: list[InfraFileEntry] = Field(default_factory=list)
    window: str = Field(
        description="What the public volumetric files cover: the current production year and "
        "the four before it."
    )
    checked_on: str = Field(description="When the infrastructure sizes and rows were read.")
    terms: str = Field(description="Petrinex's terms of use, in short.")
    notes: list[str] = Field(default_factory=list)
    provenance: Provenance


# --- volumes -------------------------------------------------------------------------------


class MonthRead(BaseModel):
    """One monthly volumetric file read by a call."""

    jurisdiction: Jurisdiction
    month: str = Field(description="Production month, YYYY-MM.")
    url: str
    rows_in_file: int = Field(description="Data rows in the whole file.")
    rows_matched: int = Field(description="Rows that passed every filter.")
    last_submission_date: date | None = Field(
        default=None,
        description="Newest SubmissionDate in the file: when an operator last changed this month.",
    )
    rows_updated_later: int = Field(
        description="Rows whose SubmissionDate is after the month following production: "
        "reported again or amended after the first reporting month."
    )
    first_reporting_month_open: bool = Field(
        description="True while the month after production, when operators first report, "
        "has not ended."
    )
    cached: bool = Field(description="True when the file came from the server's cache.")


class VolumeRow(BaseModel):
    """One row of a monthly volumetric file: a facility's volume of one product for one
    activity, usually from or to one well or facility."""

    jurisdiction: Jurisdiction
    month: str = Field(description="Production month, YYYY-MM.")
    row_kind: Literal["volume", "proration"] = Field(
        description="'volume' has an activity, product and volume; 'proration' is a battery's "
        "proration factor for one product (no volume)."
    )
    facility_id: str = Field(description="Reporting facility, e.g. ABBT0051211.")
    facility_name: str | None = None
    facility_type: str | None = Field(
        default=None,
        description="BT battery, GP gas plant, IF injection or disposal, GS gas gathering...",
    )
    facility_subtype: str | None = Field(
        default=None, description="Facility subtype description as published."
    )
    facility_location: str | None = Field(
        default=None, description="Legal land location of the facility as published."
    )
    operator_id: str | None = Field(
        default=None, description="Operator business associate ID (a string: leading zeros kept)."
    )
    operator_name: str | None = None
    activity: str | None = Field(
        default=None, description="PROD production, REC receipt, DISP disposition, INVCL..."
    )
    product: str | None = Field(default=None, description="GAS, OIL, WATER, COND, C3-MX...")
    unit: str | None = Field(
        default=None,
        description="Unit of volume: e3m3 (thousand cubic metres) for gas, m3 for liquids, "
        "tonnes for sulphur; null where Petrinex states none.",
    )
    from_to_id: str | None = Field(
        default=None,
        description="The well or facility the volume came from or went to (ABWI... is a well's "
        "UWI); '***' where Petrinex masks it.",
    )
    from_to_type: str | None = Field(default=None, description="WI well, BT battery, IF...")
    volume: float | None = Field(
        default=None, description="In `unit`; null when blank or masked (see volume_masked)."
    )
    volume_masked: bool = Field(
        default=False, description="True where Petrinex prints *** instead of the volume."
    )
    energy_gj: float | None = Field(default=None, description="Energy of gas in GJ (AB only).")
    hours: int | None = Field(default=None, description="Hours of production or injection.")
    hours_masked: bool = Field(
        default=False, description="True where Petrinex prints *** (a confidential well)."
    )
    injection_indicator: str | None = Field(
        default=None, description="CCI code: consecutive concurrent injection."
    )
    proration_product: str | None = None
    proration_factor: float | None = None
    heat_mj_per_m3: float | None = Field(
        default=None, description="Wellhead heat value of gas, MJ/m3 (SK only)."
    )
    submission_date: date | None = Field(
        default=None, description="When the operator last updated this row."
    )


class ProductTotal(BaseModel):
    """The sum of one activity's volumes of one product over the rows matched, in its own unit.

    Activities are never added to one another (production, receipts and dispositions describe
    the same volumes moving), and the inventories, which are stocks, are never added across
    months: each of those has its own entry per month.
    """

    activity: str | None = Field(
        default=None, description="PROD, REC, DISP, INVCL...; each activity is its own total."
    )
    activity_name: str | None = None
    month: str | None = Field(
        default=None,
        description="Production month (YYYY-MM), set only for inventory activities (opening "
        "and closing stocks), which are listed month by month and never added across months.",
    )
    product: str
    product_name: str | None = None
    unit: str | None = None
    volume: float = Field(description="Sum of the numeric volumes, in `unit`.")
    energy_gj: float | None = Field(default=None, description="Sum of energy in GJ, where any.")
    rows: int = Field(description="Rows matched, blank and masked ones included.")
    masked_rows: int = Field(description="Rows whose volume is masked (***): not in the sum.")


class VolumesResult(BaseModel):
    jurisdiction: Jurisdiction
    filters: dict[str, str] = Field(default_factory=dict)
    months: list[MonthRead] = Field(default_factory=list)
    rows: list[VolumeRow] = Field(default_factory=list)
    rows_matched: int
    rows_returned: int
    totals: list[ProductTotal] = Field(
        default_factory=list,
        description="Totals by activity and product over every matched row, not only the "
        "returned ones; the most numerous first, as many as fit the response.",
    )
    complete: bool = Field(
        description="True when every month asked for was read; False when a month is not "
        "published yet (named in notes). A call that cannot read every month in time is "
        "refused, never returned in part."
    )
    notes: list[str] = Field(default_factory=list)
    provenance: Provenance


class GroupTotal(BaseModel):
    group: str = Field(description="The operator ID, facility ID, product, activity or type.")
    group_name: str | None = Field(
        default=None, description="Operator or facility name, or the code's meaning."
    )
    product: str
    product_name: str | None = None
    unit: str | None = None
    volume: float = Field(description="Sum of the numeric volumes, in `unit`.")
    energy_gj: float | None = None
    rows: int
    masked_rows: int


class ProductionSummary(BaseModel):
    jurisdiction: Jurisdiction
    group_by: str
    activity: str | None = Field(
        description="The activity summed (PROD by default); null when every activity is."
    )
    filters: dict[str, str] = Field(default_factory=dict)
    months: list[MonthRead] = Field(default_factory=list)
    groups: list[GroupTotal] = Field(default_factory=list)
    groups_total: int = Field(description="Groups before the limit; one per group and product.")
    totals: list[ProductTotal] = Field(
        default_factory=list,
        description="Totals by activity and product over every matched row, the most numerous "
        "first, as many as fit the response.",
    )
    complete: bool
    notes: list[str] = Field(default_factory=list)
    provenance: Provenance


# --- infrastructure ------------------------------------------------------------------------


class FileRead(BaseModel):
    jurisdiction: Jurisdiction
    name: str
    url: str
    rows_in_file: int
    cached: bool


class FacilityRecord(BaseModel):
    jurisdiction: Jurisdiction
    facility_id: str = Field(description="e.g. ABBT0051211: province, type, identifier.")
    facility_type: str | None = None
    facility_type_name: str | None = None
    subtype: str | None = None
    subtype_description: str | None = None
    name: str | None = None
    location: str | None = Field(default=None, description="Legal land location as published.")
    operational_status: str | None = None
    operational_status_date: date | None = None
    start_date: date | None = Field(
        default=None, description="Production period the facility's current record starts."
    )
    licence_type: str | None = None
    licence_number: str | None = None
    licence_status: str | None = None
    licence_issue_date: date | None = None
    licensee_id: str | None = None
    licensee_name: str | None = None
    operator_id: str | None = Field(default=None, description="Current operator ID.")
    operator_name: str | None = None
    operator_start_date: date | None = None
    experimental_confidential: bool | None = Field(
        default=None, description="AB only: the facility is experimental confidential."
    )
    orphan_well_flag: bool | None = Field(
        default=None,
        description="AB only: the licence is designated to the Orphan Well Association.",
    )
    tier_aggregate_id: str | None = Field(
        default=None, description="AB only: TIER aggregate facility ID (Alberta Environment)."
    )
    tier_aggregate_person_responsible: str | None = None
    max_approved_raw_gas_rate: float | None = Field(
        default=None,
        description="AB gas plants: approved maximum raw gas feed, in thousand cubic metres "
        "as Petrinex states it (no period is given).",
    )
    max_approved_sulphur_inlet_rate: float | None = Field(
        default=None, description="AB gas plants: approved maximum inlet sulphur, tonnes per day."
    )


class FacilityList(BaseModel):
    filters: dict[str, str] = Field(default_factory=dict)
    rows: list[FacilityRecord] = Field(default_factory=list)
    rows_matched: int
    rows_returned: int
    files: list[FileRead] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    provenance: Provenance


class WellRecord(BaseModel):
    """One well and one facility it reports to (a well can have several rows)."""

    jurisdiction: Jurisdiction
    well_id: str = Field(description="e.g. ABWI100010100816W400: province, WI, UWI digits.")
    uwi: str | None = Field(
        default=None, description="Unique well identifier, e.g. 100/01-01-008-16W4/00."
    )
    well_name: str | None = Field(default=None, description="AB only: SK's file leaves it blank.")
    legal_subdivision: str | None = None
    section: str | None = None
    township: str | None = None
    range: str | None = None
    meridian: str | None = None
    status_fluid: str | None = Field(default=None, description="CR-OIL, CR-BIT, GAS, WATER, OIL...")
    status_mode: str | None = Field(default=None, description="FLOW, PUMP, SUSP, ACTIVE...")
    status_type: str | None = None
    status_structure: str | None = None
    status_start_date: date | None = None
    facility_id: str | None = Field(default=None, description="The facility the well reports to.")
    facility_type: str | None = None
    facility_name: str | None = None
    facility_subtype: str | None = None
    linked_start_date: date | None = None
    operator_id: str | None = Field(default=None, description="Operator of the linked facility.")
    operator_name: str | None = None


class WellList(BaseModel):
    filters: dict[str, str] = Field(default_factory=dict)
    rows: list[WellRecord] = Field(default_factory=list)
    rows_matched: int
    wells_matched: int = Field(description="Distinct wells among the matched rows.")
    rows_returned: int
    files: list[FileRead] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    provenance: Provenance
