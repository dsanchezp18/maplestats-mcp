"""Typed responses for the US Federal Register."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

from maplestats_mcp.shared.models import Provenance


class RegisterDocument(BaseModel):
    document_number: str = Field(description="Pass to us_register_get_document.")
    title: str = Field(description="As published, in English.")
    document_type: str = Field(
        description="Rule, Proposed Rule, Notice or Presidential Document, as published."
    )
    type_label: str = Field(
        description="The type in the call's language, narrowed for a presidential document "
        "(proclamation, executive order)."
    )
    presidential_number: str | None = Field(
        default=None, description="Proclamation or executive order number."
    )
    abstract: str | None = Field(
        default=None,
        description="The publisher's summary, in English; presidential documents have none.",
    )
    action: str | None = Field(default=None, description="The agency's label, e.g. 'Final rule.'")
    publication_date: date
    effective_on: date | None = Field(
        default=None,
        description="Null when the publisher records none; the document may still state one.",
    )
    signing_date: date | None = None
    agencies: list[str] = Field(description="Agency names; `agency` accepts them.")
    citation: str | None = Field(default=None, description="Volume and page, e.g. '91 FR 68861'.")
    amendment_notes: str | None = Field(
        default=None,
        description="The publisher's 'See', 'Amends', 'Amended by' notes. Null does not mean "
        "unamended: recent documents often have none yet.",
    )
    correction_of: str | None = Field(
        default=None, description="Number of the document this one corrects."
    )
    corrected_by: list[str] = Field(
        default_factory=list, description="Numbers of later documents that correct this one."
    )
    html_url: str = Field(description="The document's web page (unofficial edition).")
    pdf_url: str | None = Field(default=None, description="The official edition, a PDF.")


class RegisterSearch(BaseModel):
    documents: list[RegisterDocument] = Field(description="Newest publication date first.")
    total_matches: int = Field(description="Documents that match, before `limit`.")
    total_is_minimum: bool = Field(
        description="True when the source stopped counting (at 10,000): there may be more."
    )
    page: int
    truncated: bool = Field(description="True when matches exist that are not on this page.")
    notes: list[str] = Field(description="Say these with the result.")
    provenance: Provenance


class RegisterDocumentResult(BaseModel):
    document: RegisterDocument
    page_length: int | None = Field(default=None, description="Pages in the printed edition.")
    docket_ids: list[str] = Field(default_factory=list)
    cfr_references: list[str] = Field(
        default_factory=list, description="Code of Federal Regulations parts, e.g. '19 CFR 351'."
    )
    comments_close_on: date | None = None
    topics: list[str] = Field(default_factory=list)
    notes: list[str] = Field(description="Say these with the result.")
    provenance: Provenance
