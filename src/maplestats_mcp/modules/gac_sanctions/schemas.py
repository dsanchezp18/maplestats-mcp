"""Typed results of the gac_sanctions tools."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from maplestats_mcp.shared.models import Provenance

Kind = Literal["person", "entity", "ship"]
MatchType = Literal[
    "imo_number", "exact", "same_words", "all_words", "name_within_query", "similar_spelling"
]


class SanctionsListing(BaseModel):
    """One record of the list, with nothing added from any other source."""

    name: str = Field(
        description="As published. A person is 'Last name, Given names', or the given names "
        "alone where the file has no last name."
    )
    kind: Kind
    match: MatchType | None = Field(
        default=None,
        description=(
            "How the record matched the query; null without one. imo_number: the same IMO "
            "number. exact: the same words in the same order, capitals, accents and "
            "punctuation aside. same_words: the same words in another order. all_words: every "
            "word of the query, and the record has more. name_within_query: the whole "
            "published name, and the query has more. similar_spelling: NOT the same name, only "
            "one spelled nearly alike."
        ),
    )
    matched_on: Literal["name", "alias", "imo_number"] | None = None
    matched_text: str | None = Field(
        default=None,
        description="The published name, alias or number that matched. An alias is cut from the "
        "published text at its separators, which are not regular: read `aliases` too.",
    )
    listed_under: str = Field(
        description="The regulation the record is listed under, usually named for a country. "
        "Not a nationality."
    )
    schedule: str | None = Field(description="Schedule and part of the regulation.")
    item: str | None = Field(description="Item number in the schedule.")
    listed_on: str | None = Field(description="Date of listing, YYYY-MM-DD.")
    aliases: str | None = Field(
        description="The aliases as published, in one text (other spellings and scripts)."
    )
    date_of_birth: str | None = Field(
        description="As published for a person: a date, a year, or a text such as '1963 or 1964'."
    )
    title: str | None = Field(description="A person's title, when the file gives one.")
    ship_type: str | None
    ship_imo_number: str | None
    ship_build_date: str | None


class MatchCounts(BaseModel):
    """Matching records by how they matched, over every page."""

    imo_number: int = 0
    exact: int = 0
    same_words: int = 0
    all_words: int = 0
    name_within_query: int = 0
    similar_spelling: int = 0


class SanctionsSearchResult(BaseModel):
    listings: list[SanctionsListing] = Field(
        description="Closest matches first, then newest listing first."
    )
    total_matches: int = Field(
        description="Every record that fits the filters, similar spellings included."
    )
    returned_count: int
    offset: int
    match_counts: MatchCounts | None = Field(
        default=None, description="total_matches by kind of match; null without a query."
    )
    records_in_file: int
    latest_listing_date: str | None = Field(description="Newest date of listing in the file.")
    notes: list[str] = Field(description="What the list is and is not. Pass these on.")
    provenance: Provenance


class SanctionsCount(BaseModel):
    group: str = Field(description="The regulation, kind or year of listing.")
    listings: int
    persons: int
    entities: int
    ships: int
    latest_listing_date: str | None


class SanctionsSummary(BaseModel):
    group_by: Literal["country", "kind", "year"]
    rows: list[SanctionsCount]
    total_listings: int = Field(description="Listings counted; the rows add up to it.")
    persons: int
    entities: int
    ships: int
    records_in_file: int
    latest_listing_date: str | None = Field(description="Newest date of listing in the file.")
    notes: list[str] = Field(description="What the list is and is not. Pass these on.")
    provenance: Provenance
