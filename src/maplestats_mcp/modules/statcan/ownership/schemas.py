"""Typed responses for StatCan's Inter-corporate Ownership file."""

from __future__ import annotations

from pydantic import BaseModel, Field

from maplestats_mcp.shared.models import Provenance


class EntityRef(BaseModel):
    corporation_id: str
    name: str | None = None


class Corporation(EntityRef):
    entity_type: str | None = Field(default=None, description="StatCan's legal entity type.")
    industry_code: str | None = Field(
        default=None, description="NAICS group of this file; 99 has no label at StatCan."
    )
    industry: str | None = None
    province: str | None = Field(
        default=None, description="Province or state of residence, as coded in the file."
    )
    country_of_residence: str | None = Field(default=None, description="Three-letter code.")
    country_of_control: str | None = Field(
        default=None, description="Three-letter code of the country that controls it."
    )
    controlling_parent: EntityRef | None = Field(
        default=None,
        description="Top of the enterprise that controls it; itself when it is the top. Null "
        "when every row says the listing enterprise does not control it.",
    )


class CorporationSearchResult(BaseModel):
    corporations: list[Corporation]
    total_matched: int
    returned_count: int
    offset: int
    limit: int
    page_url: str
    provenance: Provenance


class Owner(EntityRef):
    percent: float | None = Field(
        default=None, description="Percentage of voting rights held directly."
    )
    controls: bool | None = Field(
        default=None,
        description="False when StatCan marks the corporation as not controlled by this owner's "
        "enterprise. Null for an investor, for which the file does not say.",
    )
    enterprise: EntityRef | None = Field(
        default=None, description="Top of the enterprise this owner belongs to."
    )
    investor: bool = Field(
        default=False,
        description="True for an investor in the top of an enterprise, outside the group.",
    )
    note: str | None = Field(default=None, description="Meaning of StatCan's comment code.")


class Holding(EntityRef):
    percent: float | None = Field(
        default=None, description="Percentage of voting rights its direct owner holds."
    )
    depth: int = Field(description="1 is held directly, 2 through one corporation, and so on.")
    owned_by: EntityRef | None = Field(default=None, description="Its direct owner.")
    controlled: bool = Field(
        description="False when StatCan marks it as not controlled by this enterprise."
    )
    country_of_residence: str | None = None
    note: str | None = None


class OwnershipStructure(BaseModel):
    corporation: Corporation
    owners: list[Owner] = Field(description="Direct owners. Empty at the top of an enterprise.")
    holdings: list[Holding] = Field(description="What it holds, directly and through others.")
    total_holdings: int
    returned_holdings: int
    offset: int
    limit: int
    page_url: str
    provenance: Provenance
