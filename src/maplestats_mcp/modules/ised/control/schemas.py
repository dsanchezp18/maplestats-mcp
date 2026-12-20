"""Typed responses for individuals with significant control of federal corporations."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from maplestats_mcp.shared.models import Provenance


class ControlInterest(BaseModel):
    """One interest of an individual in a corporation, as BODS 0.4 records it."""

    interest_type: str | None = Field(
        None, description="BODS interest type, e.g. shareholding or otherInfluenceOrControl."
    )
    direct_or_indirect: str | None = None
    details: str | None = Field(
        None, description="ISED wording: INDIVIDUALLY, JOINTLY, IN_CONCERT or UNKNOWN."
    )
    beneficial_ownership_or_control: bool | None = None
    share_exact: float | None = None
    share_minimum: float | None = Field(None, description="Lower bound of the reported share, %.")
    share_maximum: float | None = Field(None, description="Upper bound of the reported share, %.")
    start_date: str | None = None
    end_date: str | None = None


class IndividualWithControl(BaseModel):
    name: str | None = Field(None, description="Name as filed; none for an anonymous record.")
    person_type: str | None = Field(None, description="knownPerson, anonymousPerson, ...")
    current: bool = Field(description="True when at least one interest has no end date.")
    interests: list[ControlInterest] = Field(default_factory=list)


class DisclosureNote(BaseModel):
    """Why a corporation names no individual (exemption, none identified, ...)."""

    code: str | None = Field(None, description="ISED's code, e.g. NO_INDIVIDUALS, PUBLIC_CORP.")
    reason: str | None = Field(None, description="BODS 0.4 unspecified-record reason.")
    label: str


class CorporationControl(BaseModel):
    corporation_number: str
    legal_name: str | None = None
    legislation: str | None = None
    snapshot_date: str = Field(description="Date the bulk export was downloaded (UTC).")
    individuals: list[IndividualWithControl] = Field(default_factory=list)
    notes: list[DisclosureNote] = Field(default_factory=list)
    bods_statements: list[dict[str, Any]] | None = Field(
        None, description="The corporation's raw controlStatements, when include_bods is true."
    )
    registry_url: str
    provenance: Provenance
