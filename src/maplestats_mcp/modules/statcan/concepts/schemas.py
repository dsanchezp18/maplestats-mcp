"""Typed results of the statcan_concepts_ tools."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from maplestats_mcp.shared.models import Provenance

ConceptKind = Literal["variable", "classification", "statistical_unit"]


class ConceptListing(BaseModel):
    concept_id: str = Field(
        description="Pass to statcan_concepts_get_definition, e.g. 'variable-80680'."
    )
    title: str
    kind: ConceptKind
    subjects: list[str] = Field(default_factory=list)
    url: str


class ConceptSearchResult(BaseModel):
    query: str
    kind: ConceptKind | None = None
    subject: str | None = None
    concepts: list[ConceptListing] = Field(default_factory=list)
    returned_count: int
    total_matched: int
    subjects: list[str] = Field(
        default_factory=list,
        description="Every subject of the list, given when nothing matched.",
    )
    provenance: Provenance


class ConceptSection(BaseModel):
    heading: str = Field(description="The page's own heading, e.g. 'Definition', 'Derivation'.")
    text: str


class ConceptCategory(BaseModel):
    code: str
    name: str
    definition: str | None = None


class ConceptLink(BaseModel):
    title: str
    period: str | None = Field(default=None, description="When it applied, as the page words it.")
    concept_id: str | None = None
    url: str | None = None


class ConceptVersion(BaseModel):
    title: str
    period: str | None = None
    note: str | None = Field(default=None, description="What changed from the version before.")
    url: str | None = Field(default=None, description="The archived version's page, if linked.")


class ConceptDefinition(BaseModel):
    concept_id: str
    kind: ConceptKind
    title: str
    status: str | None = Field(
        default=None, description="e.g. 'This standard was approved ... on July 31, 2026.'"
    )
    description: str | None = Field(
        default=None, description="A classification's introductory text, when it has one."
    )
    sections: list[ConceptSection] = Field(
        default_factory=list,
        description="A variable's or unit's text sections (definition, derivation, standards).",
    )
    categories: list[ConceptCategory] = Field(
        default_factory=list, description="A classification's top-level codes and categories."
    )
    categories_total: int = 0
    classifications: list[ConceptLink] = Field(
        default_factory=list, description="The classifications a variable is published with."
    )
    versions: list[ConceptVersion] = Field(
        default_factory=list, description="This version first, then earlier ones."
    )
    versions_total: int = 0
    date_modified: date | None = None
    url: str = Field(description="The definition's own page: cite it.")
    citation: str
    provenance: Provenance
