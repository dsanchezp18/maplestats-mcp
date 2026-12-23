"""Typed responses for the GLEIF LEI module."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from maplestats_mcp.shared.models import Provenance

Status = Literal["all", "issued", "lapsed", "retired"]
Direction = Literal["parents", "children"]


class LeiEntity(BaseModel):
    lei: str
    legal_name: str
    registration_status: str | None = Field(
        default=None,
        description="LEI registration: ISSUED, LAPSED (not renewed), RETIRED, DUPLICATE, etc.",
    )
    lapsed: bool = Field(
        default=False,
        description="True when the LEI was not renewed: the record may be out of date.",
    )
    last_updated: date | None = None
    entity_status: str | None = Field(
        default=None, description="ACTIVE or INACTIVE: the entity itself, not its LEI."
    )
    category: str | None = Field(default=None, description="GENERAL, FUND, BRANCH, etc.")
    city: str | None = Field(default=None, description="City of the legal address.")
    region: str | None = Field(default=None, description="ISO region of the legal address.")
    country: str | None = None
    registry_code: str | None = Field(
        default=None, description="Business registry, as an RA code of the LEI system."
    )
    registry: str | None = Field(
        default=None, description="Name of a Canadian registry; null for a foreign one."
    )
    registry_number: str | None = None
    federal_corporation_id: str | None = Field(
        default=None,
        description=(
            "The federal corporation number as ised_corporations_get_corporation takes it, "
            "worked out by MapleStats from registry_number when the registry is Corporations "
            "Canada. Compare the names: a few numbers are unknown there."
        ),
    )


class EntitySearchResult(BaseModel):
    entities: list[LeiEntity]
    total_matches: int
    page: int
    notes: list[str] = Field(default_factory=list)
    provenance: Provenance


class OtherName(BaseModel):
    name: str
    name_type: str | None = Field(
        default=None,
        description="TRADING_OR_OPERATING_NAME, PREVIOUS_LEGAL_NAME, etc.",
    )


class EntityDetail(BaseModel):
    entity: LeiEntity
    other_names: list[OtherName] = Field(default_factory=list)
    jurisdiction: str | None = Field(default=None, description="Legal jurisdiction, e.g. CA-ON.")
    legal_form_code: str | None = Field(default=None, description="ISO 20275 legal form code.")
    headquarters_city: str | None = None
    headquarters_region: str | None = None
    headquarters_country: str | None = None
    created: date | None = Field(default=None, description="Creation date, as reported.")
    first_registered: date | None = Field(default=None, description="When the LEI was issued.")
    next_renewal: date | None = None
    corroboration: str | None = Field(
        default=None,
        description="FULLY_CORROBORATED, PARTIALLY_CORROBORATED or ENTITY_SUPPLIED_ONLY.",
    )
    successor_leis: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    provenance: Provenance


class Parent(BaseModel):
    level: Literal["direct", "ultimate"]
    answer: Literal["parent", "exception", "not_reported", "withheld"] = Field(
        description=(
            "parent: a consolidating parent is named. exception: the entity gave a reason for "
            "naming none. not_reported: neither is on file. withheld: the parent is a person."
        )
    )
    entity: LeiEntity | None = None
    exception_code: str | None = None
    exception_meaning: str | None = None
    relationship_status: str | None = Field(default=None, description="ACTIVE or INACTIVE.")
    relationship_registration: str | None = Field(
        default=None,
        description="PUBLISHED, or LAPSED when the relationship record was not renewed.",
    )
    relationship_updated: date | None = None
    corroboration: str | None = None


class OwnershipResult(BaseModel):
    entity: LeiEntity
    direction: Direction
    parents: list[Parent] = Field(default_factory=list)
    children: list[LeiEntity] = Field(default_factory=list)
    children_total: int | None = Field(
        default=None, description="Entities that name this one as direct parent."
    )
    ultimate_children_total: int | None = Field(
        default=None,
        description=(
            "Entities that name this one as ultimate parent. Reported separately from the "
            "direct parent, so it can be smaller or larger than children_total; do not add them."
        ),
    )
    notes: list[str] = Field(default_factory=list)
    provenance: Provenance
