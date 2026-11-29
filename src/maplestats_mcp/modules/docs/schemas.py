"""Typed results of the docs_ tools."""

from __future__ import annotations

from pydantic import BaseModel, Field

from maplestats_mcp.shared.documentation import RouteKind
from maplestats_mcp.shared.models import Provenance


class DocsPage(BaseModel):
    """One docs:// page the server serves."""

    uri: str = Field(description="Pass to docs_read_resource as `uri`.")
    description: str | None = None


class DocsPageList(BaseModel):
    pages: list[DocsPage]
    total_count: int
    provenance: Provenance


class DocsPageText(BaseModel):
    uri: str
    text: str = Field(description="The page, as the docs:// resource serves it (Markdown).")
    provenance: Provenance


class DocumentationRoute(BaseModel):
    """One tool that returns part of a source's documentation."""

    kind: RouteKind = Field(
        description=(
            "'definition' (the publisher's wording of a concept), 'method' (how the "
            "figures are made), 'data_dictionary' (columns, dimensions, codes, units) or "
            "'dataset_record' (licence, update cycle, dates)."
        )
    )
    tool: str = Field(description="Run it with call_tool.")
    summary: str = Field(description="What the tool returns, from its own description.")
    arguments: dict[str, str | int] = Field(
        default_factory=dict, description="Arguments to pass as given for this source."
    )


class DataDocumentation(BaseModel):
    """Where to read what a source's figures mean, next to where they came from."""

    asked: str
    module: str = Field(description="The source module the tool belongs to.")
    routes: list[DocumentationRoute] = Field(default_factory=list)
    in_every_result: list[str] = Field(
        description="What each result of this server already carries, to cite with a figure."
    )
    docs_pages: list[str] = Field(
        default_factory=list,
        description="This server's docs:// pages on the source (docs_read_resource).",
    )
    note: str | None = None
    provenance: Provenance
