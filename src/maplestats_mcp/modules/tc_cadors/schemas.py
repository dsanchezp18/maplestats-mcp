"""Typed responses for Transport Canada's CADORS open files."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field

from maplestats_mcp.shared.models import Provenance


class FileCoverage(BaseModel):
    """What the occurrence file this result was built from holds."""

    occurrences_in_file: int = Field(description="Rows of the whole occurrence file.")
    earliest_date: date | None = None
    latest_date: date | None = None
    file_last_modified: datetime | None = Field(
        default=None, description="The occurrence file's Last-Modified (UTC)."
    )
    files_last_modified: dict[str, datetime] = Field(
        default_factory=dict,
        description="Last-Modified (UTC) of every file the result used, by file (occurrence, "
        "aircraft, aircraft_event, occurrence_event, category): all of one daily build.",
    )
    incomplete_from: str | None = Field(
        default=None,
        description="First month (YYYY-MM) of the newest run of months holding far fewer "
        "occurrences than the same months a year earlier: those months are essentially "
        "missing from the files.",
    )
    whole_file_read: bool = Field(
        default=True,
        description="Always true: a result is built only from files downloaded to their last byte.",
    )


class Occurrence(BaseModel):
    cadors_number: str
    occurrence_type: str | None = Field(default=None, description="Incident or Accident.")
    occurrence_date: date | None = Field(
        default=None,
        description="As published beside the UTC time; the file does not state its zone.",
    )
    time_utc: str | None = Field(default=None, description="HH:MM, UTC (the file's 'HHMM Z').")
    day_or_night: str | None = Field(default=None, description="'Day' or 'Night', English only.")
    fatalities: int | None = None
    injuries: int | None = None
    aerodrome_id: str | None = Field(
        default=None, description="ICAO or Transport Canada identifier, e.g. CYYZ."
    )
    aerodrome_name: str | None = None
    location: str | None = None
    province: str | None = Field(default=None, description="Province, territory or foreign state.")
    region: str | None = Field(default=None, description="Transport Canada region.")
    country: str | None = None
    world_area: str | None = None
    occurrence_class: str | None = None
    tsb_occurrence_number: str | None = Field(
        default=None, description="Transportation Safety Board number, when one is recorded."
    )
    aor_number: str | None = Field(default=None, description="NAV CANADA occurrence report.")


class MatchedValues(BaseModel):
    """The published values a text filter matched, most frequent first."""

    filter: str
    values: list[str]
    distinct_values: int
    not_included: list[str] = Field(
        default_factory=list,
        description="Other values holding the same words, left out because a value matched "
        "the filter as a whole name. Only operator does this; make and model match whole "
        "words with no exact-name rule.",
    )


class OccurrenceSearchResult(BaseModel):
    occurrences: list[Occurrence] = Field(description="In date and time order, as `order` says.")
    returned_count: int
    total_matched: int = Field(description="Distinct CADORS numbers matching every filter.")
    has_more: bool
    order: str
    page: int
    limit: int
    matched: list[MatchedValues] = Field(default_factory=list)
    coverage: FileCoverage
    caveat: str
    note: str | None = None
    provenance: Provenance


class Aircraft(BaseModel):
    aircraft_number: int | None = Field(default=None, description="CADORS's own aircraft key.")
    registration: str | None = Field(
        default=None, description="Canadian mark as published, without the C- prefix (GJZT)."
    )
    foreign_registration: str | None = None
    flight_number: str | None = None
    flight_rule: str | None = None
    category: str | None = None
    registration_country: str | None = None
    make: str | None = None
    model: str | None = None
    year_built: int | None = None
    homebuilt: bool | None = None
    engine_make: str | None = None
    engine_model: str | None = None
    engine_type: str | None = None
    gear_type: str | None = None
    phase_of_flight: str | None = None
    damage: str | None = None
    operator: str | None = None
    operator_type: str | None = None
    operation_sector: str | None = Field(
        default=None, description="Canadian Aviation Regulations subpart (705, 703...) or a label."
    )
    owner: str | None = None
    events: list[str] = Field(
        default_factory=list, description="This aircraft's events, in the file's sequence."
    )


class OccurrenceDetail(BaseModel):
    occurrence: Occurrence
    categories: list[str]
    events: list[str] = Field(description="Events recorded for the occurrence, not one aircraft.")
    aircraft: list[Aircraft]
    files_last_modified: dict[str, datetime] = Field(
        default_factory=dict,
        description="Last-Modified (UTC) of every file the record was joined from, by file: "
        "all of one daily build.",
    )
    caveat: str
    note: str | None = None
    provenance: Provenance


class CountGroup(BaseModel):
    key: str = Field(description="Year, YYYY-MM, aerodrome identifier, or the published name.")
    label: str | None = None
    occurrences: int = Field(description="Distinct CADORS numbers in the group.")


class OccurrenceCountResult(BaseModel):
    group_by: str
    groups: list[CountGroup]
    total_occurrences: int = Field(description="Distinct CADORS numbers matching every filter.")
    groups_total: int
    occurrences_in_groups_not_shown: int | None = Field(
        default=None,
        description="Null for event_type and category, where an occurrence sits in several groups.",
    )
    occurrences_without_group: int = Field(
        default=0, description="Matching occurrences with no event or category row."
    )
    matched: list[MatchedValues] = Field(default_factory=list)
    coverage: FileCoverage
    caveat: str
    note: str | None = None
    provenance: Provenance
