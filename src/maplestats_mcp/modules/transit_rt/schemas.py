from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from maplestats_mcp.shared.models import Provenance

# Kept in step with constants.SYSTEMS by a unit test.
SystemKey = Literal["calgary", "grt", "durham", "halifax", "kingston"]


class SystemInfo(BaseModel):
    system: str = Field(description="The key to pass as `system`.")
    name: str
    city: str
    province: str
    timezone: str = Field(description="IANA zone every time of this system is given in.")
    feeds: list[str] = Field(description="Feed kinds published: vehicles, trip_updates, alerts.")
    source_page: str = Field(description="The publisher's page that links the feeds.")
    licence_name: str
    licence_url: str
    notes: str | None = Field(description="What this agency's feeds leave out or do differently.")


class SystemList(BaseModel):
    total: int
    systems: list[SystemInfo]
    provenance: Provenance


class VehiclePosition(BaseModel):
    vehicle_id: str | None
    vehicle_label: str | None = Field(description="The number painted on the vehicle, if given.")
    route_id: str | None = Field(
        description="As in the feed; None for a vehicle with no trip (not in service)."
    )
    trip_id: str | None
    trip_status: str | None = Field(description="SCHEDULED, ADDED, CANCELED, ...; None if no trip.")
    direction_id: int | None
    start_date: str | None = Field(
        description="YYYYMMDD. Some vehicle feeds give the calendar date, not the service date."
    )
    start_time: str | None = Field(description="Scheduled trip start, HH:MM:SS local.")
    latitude: float | None = Field(description="None when the feed has no GPS fix (0, 0).")
    longitude: float | None
    bearing: float | None
    speed_kmh: float | None
    stop_id: str | None
    current_stop_sequence: int | None
    current_status: str | None = Field(description="STOPPED_AT, IN_TRANSIT_TO, INCOMING_AT.")
    occupancy_status: str | None = Field(
        description="EMPTY, MANY_SEATS_AVAILABLE, FEW_SEATS_AVAILABLE, STANDING_ROOM_ONLY, ..."
    )
    congestion_level: str | None
    timestamp: datetime | None = Field(description="When the position was measured, local time.")


class VehiclePositions(BaseModel):
    system: str
    system_name: str
    timezone: str
    feed_timestamp: datetime | None
    total_matches: int
    without_trip: int = Field(description="Matches with no trip: vehicles not in service.")
    vehicles: list[VehiclePosition]
    provenance: Provenance


class StopTimePrediction(BaseModel):
    route_id: str | None = Field(
        description="None for Halifax's detoured trips, which the feed gives without a route."
    )
    trip_id: str | None
    vehicle_id: str | None = Field(description="The vehicle assigned, where the feed says.")
    trip_status: str | None = Field(description="CANCELED means the vehicle will not run.")
    start_date: str | None = Field(description="Service date of the trip, YYYYMMDD.")
    start_time: str | None
    stop_id: str | None
    stop_sequence: int | None
    stop_status: str | None = Field(
        description="SCHEDULED, SKIPPED (the vehicle will not serve this stop) or NO_DATA."
    )
    event: str | None = Field(
        description="departure, or arrival at a trip's last stop; None for a stop with no time."
    )
    predicted_time: datetime | None = Field(description="In the agency's own time zone.")
    scheduled_time: datetime | None = Field(description="Only where the feed gives it.")
    delay_seconds: int | None = Field(description="Positive is late. None when not published.")
    delay_source: str | None = Field(
        description="'feed' (the delay field) or 'scheduled_time' (time minus scheduled_time)."
    )
    uncertainty_seconds: int | None


class StopTimePredictions(BaseModel):
    system: str
    system_name: str
    timezone: str
    feed_timestamp: datetime | None
    total_matches: int
    cancelled_trips: int = Field(description="Cancelled trips among the matches.")
    predictions: list[StopTimePrediction]
    provenance: Provenance


class AlertPeriod(BaseModel):
    start: datetime | None = Field(description="None when the period has no start.")
    end: datetime | None = Field(description="None when the period is open-ended.")


class ServiceAlert(BaseModel):
    alert_id: str
    header: str | None = Field(description="None where the agency leaves it empty.")
    description: str | None = Field(description="Plain text; HTML markup is removed.")
    language: str | None = Field(description="Language tag of the text, as the feed gives it.")
    cause: str | None
    effect: str | None
    severity: str | None
    route_ids: list[str]
    stop_ids: list[str]
    active_from: datetime | None = Field(
        description="Earliest start over active_periods; None if any period has no start."
    )
    active_until: datetime | None = Field(
        description="Latest end over active_periods; None if any period is open-ended."
    )
    active_periods: list[AlertPeriod] = Field(default_factory=list)


class ServiceAlerts(BaseModel):
    system: str
    system_name: str
    timezone: str
    feed_timestamp: datetime | None
    total_matches: int
    alerts: list[ServiceAlert]
    provenance: Provenance
