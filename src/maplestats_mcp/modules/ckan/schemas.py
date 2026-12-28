"""Typed responses for the shared CKAN portal family.

One superset shape serves every portal. Fields a portal does not
publish stay `None`/empty; portal-specific metadata (Ontario's access
level, Toronto's refresh rate, Alberta's subject fields, and so on)
goes in `extras`, keyed by the upstream field name, so no portal's
quirks leak into another's typed fields.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from maplestats_mcp.shared.i18n import call_lang, pick
from maplestats_mcp.shared.models import Provenance

# Kept in sync with constants.PORTALS by a unit test -- a Literal is what
# puts the valid portal keys into each tool's JSON schema.
PortalKey = Literal[
    "federal",
    "on",
    "bc",
    "ab",
    "qc",
    "nt",
    "yt",
    "montreal",
    "toronto",
    "regina",
    "niagara",
]


class PortalInfo(BaseModel):
    portal: str
    name: str
    api_url: str
    content_language: str = Field(description="'bilingual', 'en', or 'fr'.")
    has_tags: bool
    has_groups: bool
    has_datastore: bool
    note: str | None = None


class PortalList(BaseModel):
    portals: list[PortalInfo]
    provenance: Provenance


class ResourceInfo(BaseModel):
    id: str
    package_id: str | None = None
    name: str
    description: str | None = None
    format: str | None = None
    url: str | None = None
    size: int | None = None
    resource_type: str | None = None
    language: list[str] = Field(default_factory=list)
    datastore_active: bool | None = Field(
        default=None,
        description="True when rows can be queried with ckan_datastore_search.",
    )
    created: datetime | None = None
    last_modified: datetime | None = None
    metadata_modified: datetime | None = None
    mimetype: str | None = None
    extras: dict[str, Any] = Field(default_factory=dict)


class OrganizationRef(BaseModel):
    id: str
    name: str
    title: str


class PackageSummary(BaseModel):
    id: str
    name: str | None = None
    title: str
    organization_name: str | None = None
    organization_title: str | None = None
    notes_excerpt: str = ""
    license_id: str | None = None
    license_title: str | None = None
    is_open: bool | None = None
    tags: list[str] = Field(default_factory=list)
    groups: list[str] = Field(default_factory=list)
    num_resources: int = 0
    resource_formats: list[str] = Field(default_factory=list)
    update_frequency: str | None = Field(
        default=None,
        description=(
            "How often the portal says the dataset is updated, where it publishes "
            "that (a federal code in plain words)."
        ),
    )
    owner_unit: str | None = Field(
        default=None,
        description=(
            "The division or custodian inside the publisher that owns the dataset, where "
            "the portal names one (Toronto's owner division, Yukon's custodian, Ontario's "
            "maintainer branch)."
        ),
    )
    datastore_resources: int | None = Field(
        default=None,
        description=(
            "How many of its resources have an active DataStore (rows readable with "
            "ckan_datastore_search); 0 means none. None when the portal has no DataStore."
        ),
    )
    metadata_modified: datetime | None = None
    landing_page_url: str


class PackageSearchResult(BaseModel):
    portal: str
    packages: list[PackageSummary]
    total_count: int
    returned_count: int
    start: int
    rows: int
    query: str
    provenance: Provenance


class PackageDetail(BaseModel):
    portal: str
    id: str
    name: str | None = None
    title: str
    notes: str = ""
    organization: OrganizationRef | None = None
    license_id: str | None = None
    license_title: str | None = None
    license_url: str | None = None
    is_open: bool | None = None
    keywords: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    groups: list[str] = Field(default_factory=list)
    metadata_created: datetime | None = None
    metadata_modified: datetime | None = None
    num_resources: int = 0
    resources: list[ResourceInfo]
    extras: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Portal-specific metadata keyed by upstream field name; a coded "
            "`frequency` comes with `frequency_label` in plain words."
        ),
    )
    landing_page_url: str
    provenance: Provenance


class OrganizationSummary(BaseModel):
    id: str | None = None
    name: str
    title: str
    package_count: int = 0


class OrganizationList(BaseModel):
    portal: str
    organizations: list[OrganizationSummary]
    total_count: int
    provenance: Provenance


class OrganizationDetail(BaseModel):
    portal: str
    id: str
    name: str
    title: str
    description: str | None = None
    package_count: int = 0
    image_url: str | None = None
    landing_page_url: str
    provenance: Provenance


class ResourceDetail(BaseModel):
    portal: str
    resource: ResourceInfo
    provenance: Provenance


class LicenseInfo(BaseModel):
    id: str
    title: str
    url: str | None = None
    status: str | None = None
    family: str | None = None
    is_okd_compliant: bool | None = None
    is_osi_compliant: bool | None = None
    od_conformance: str | None = None
    osd_conformance: str | None = None
    domain_content: bool | None = None
    domain_data: bool | None = None
    domain_software: bool | None = None


class LicenseList(BaseModel):
    portal: str
    licenses: list[LicenseInfo]
    provenance: Provenance


class TagList(BaseModel):
    portal: str
    tags: list[str]
    total_count: int
    query: str | None = None
    truncated: bool = False
    provenance: Provenance


class GroupSummary(BaseModel):
    id: str | None = None
    name: str
    title: str
    description: str | None = None
    package_count: int = 0
    landing_page_url: str | None = None


class GroupList(BaseModel):
    portal: str
    groups: list[GroupSummary]
    total_count: int
    provenance: Provenance


class GroupDetail(BaseModel):
    portal: str
    id: str
    name: str
    title: str
    description: str | None = None
    package_count: int = 0
    image_url: str | None = None
    landing_page_url: str | None = None
    provenance: Provenance


class CollectionDetail(BaseModel):
    """One CKAN organization or group: CKAN gives both the same shape."""

    portal: str
    kind: Literal["organization", "group"]
    id: str
    name: str
    title: str
    description: str | None = None
    package_count: int = 0
    image_url: str | None = None
    landing_page_url: str | None = None
    provenance: Provenance


class DatastoreField(BaseModel):
    id: str
    type: str


class DatastoreSearchResult(BaseModel):
    portal: str
    resource_id: str
    records: list[dict[str, Any]]
    fields: list[DatastoreField]
    total_count: int
    returned_count: int
    limit: int
    offset: int
    filters: dict[str, str] | None = None
    query: str | None = None
    provenance: Provenance


ConditionOp = Literal[
    "=", "!=", ">", ">=", "<", "<=", "in", "not_in", "contains", "starts_with", "is_null",
    "not_null",
]  # fmt: skip


class Condition(BaseModel):
    """One row filter of ckan_datastore_aggregate."""

    @model_validator(mode="before")
    @classmethod
    def _read_forms(cls, data: Any) -> Any:
        # "operator" for op was dropped in silence and the condition read as "=": a
        # wrong total rather than an error. Other unknown keys are refused.
        if not isinstance(data, dict):
            return data
        read = dict(data)
        for guess, real in (("operator", "op"), ("field", "column"), ("values", "value")):
            if guess in read and real not in read:
                read[real] = read.pop(guess)
        if unknown := sorted(str(k) for k in read if k not in cls.model_fields):
            raise ValueError(
                pick(
                    call_lang(),
                    f"unknown key {', '.join(unknown)}; a condition is column, op and value",
                    f"clé inconnue {', '.join(unknown)} ; une condition est column, op et value",
                )
            )
        if isinstance(op := read.get("op"), str):
            op = op.strip().lower().replace(" ", "_")
            read["op"] = {
                "==": "=",
                "eq": "=",
                "<>": "!=",
                "ne": "!=",
                "gt": ">",
                "gte": ">=",
                "lt": "<",
                "lte": "<=",
                "like": "contains",
            }.get(op, op)
        return read

    column: str = Field(description="Column name, exactly as the DataStore lists it.")
    op: ConditionOp = Field(
        default="=",
        description="'=' and '!=' compare exactly; '>' '>=' '<' '<=' compare numbers (also "
        "numbers stored as text) or ISO dates; 'in'/'not_in' take a list; 'contains' and "
        "'starts_with' match text without regard to case ('starts_with' with '2025-03' keeps "
        "a month of dates); 'is_null'/'not_null' test for blank cells and take no value.",
    )
    value: str | int | float | list[str | int | float] | None = None


class DatastoreAggregateResult(BaseModel):
    portal: str
    resource_id: str
    group_by: list[str]
    metrics: list[str]
    where: list[Condition]
    groups: list[dict[str, Any]] = Field(
        description="One row per group: the group_by columns, then each metric under its "
        "own name ('count', 'sum:Min Delay')."
    )
    returned_groups: int
    more_groups: bool = Field(description="True when groups beyond `limit` were left out.")
    rows_matched: int | None = Field(
        default=None, description="Rows that passed every condition, when known."
    )
    rows_scanned: int | None = Field(
        default=None, description="Rows read from the portal (scan method only)."
    )
    method: Literal["sql", "scan"] = Field(
        description="'sql': the portal's datastore_search_sql computed the totals; 'scan': "
        "the rows were paged through datastore_search and totalled here."
    )
    sql: str | None = Field(default=None, description="The SELECT sent, for the sql method.")
    skipped_values: dict[str, int] = Field(
        default_factory=dict,
        description="Per metric, non-blank cells that are not numbers and were left out of "
        "a sum, average, minimum or maximum (scan method).",
    )
    provenance: Provenance


class FileSource(BaseModel):
    """Where a file's numbers come from and under what terms they may be reused."""

    portal: str
    resource_id: str
    resource_name: str | None = None
    source_url: str = Field(
        description="The file URL the portal lists for this resource (resolved against the "
        "portal host when it is relative); this is what was downloaded."
    )
    declared_format: str | None = Field(default=None, description="Format as the portal states it.")
    size_bytes: int | None = Field(default=None, description="Size the portal states, if any.")
    last_modified: str | None = Field(
        default=None, description="The resource's last-modified timestamp on the portal."
    )
    dataset_id: str | None = None
    dataset_title: str | None = None
    landing_page: str | None = None
    organization: str | None = None
    licence_id: str | None = None
    licence_title: str | None = None
    licence_url: str | None = None
    licence_status: Literal[
        "open", "non_commercial", "restricted", "not_stated", "unrecognised"
    ] = Field(
        description="'open' only for licences recognised as open (Open Government Licences, "
        "Creative Commons attribution, public domain); anything else carries a warning."
    )
    licence_warning: str | None = Field(
        default=None,
        description="Set whenever the licence is not clearly open: reuse conditions apply.",
    )
    citation: str = Field(description="A source line to carry with any reuse of the numbers.")


class FileSheet(BaseModel):
    name: str
    rows: int | None = Field(default=None, description="Row count the file declares.")
    columns: int | None = None
    header_row: int | None = Field(
        default=None, description="Guessed 1-based header row; null when none looks like one."
    )
    header_row_candidates: list[int] = Field(
        default_factory=list,
        description="1-based rows near the top that look like column names (three or more "
        "filled cells, mostly text); pass one as `header_row` if the guess is wrong.",
    )
    column_names: list[str] = Field(default_factory=list)
    preview: list[list[str]] = Field(
        default_factory=list, description="The first rows after the header, as published."
    )


class FileStructure(BaseModel):
    source: FileSource
    format: str = Field(description="Real format sniffed from the file's bytes.")
    file_bytes: int = Field(description="Bytes downloaded.")
    datastore_active: bool | None = Field(
        default=None,
        description="True when the portal also serves this resource as DataStore rows; "
        "ckan_datastore_search then reads it without the file.",
    )
    sheets: list[FileSheet]
    total_sheets: int
    truncated: bool
    members: list[str] = Field(
        default_factory=list,
        description="CSV and Excel files inside a ZIP resource; pass one as `member`.",
    )
    provenance: Provenance


class SheetSize(BaseModel):
    name: str
    rows: int | None = None
    columns: int | None = None


class FileRows(BaseModel):
    source: FileSource
    read_via: Literal["file", "datastore"] = Field(
        description="'datastore' when the portal's DataStore answered, else the downloaded file."
    )
    format: str = Field(description="Real format sniffed from the file ('datastore' for rows).")
    sheets: list[SheetSize] = Field(
        description="Every sheet with its declared size (one 'csv' entry for a CSV)."
    )
    sheet: str | None = Field(description="The sheet read (null for DataStore rows).")
    sheet_chosen_by: Literal["request", "largest", "only", "datastore", "none"] = Field(
        description="'request': the sheet asked for. 'largest': no sheet was given and one "
        "holds at least 80% of the workbook's cells, so it was read. 'none': a workbook "
        "with several comparable sheets and no `sheet` given returns the sheet list and "
        "dimensions with no rows; pass `sheet`. 'only': a CSV or one-sheet workbook."
    )
    header_row: int | None = Field(
        description="1-based row holding the column names: the one requested, else guessed; "
        "null when none looks like a header (columns are then column_1, column_2...)."
    )
    all_columns: list[str]
    columns: list[str] = Field(description="The columns returned.")
    rows: list[dict[str, str]] = Field(
        description="Rows as published (text), keyed by column name. Cells are cut at 500 "
        "characters; provenance.limits names the columns where that happened."
    )
    total_rows: int = Field(description="Rows that matched, before offset and limit.")
    offset: int
    truncated: bool
    members: list[str] = Field(
        default_factory=list,
        description="CSV and Excel files inside a ZIP resource; pass one as `member`.",
    )
    provenance: Provenance


class DictionaryField(BaseModel):
    name: str
    type: str
    label: str | None = None
    description: str | None = Field(
        default=None, description="The publisher's own note on the field (DataStore `info.notes`)."
    )


class DataDictionary(BaseModel):
    resource_ids: list[str] = Field(
        description="The DataStore resources with this field list (one, or several sharing it)."
    )
    resource_names: list[str]
    fields: list[DictionaryField]
    fields_total: int = Field(description="Fields in the resource before `query` or the cap.")


class DocumentLink(BaseModel):
    title: str
    url: str
    kind: str = Field(
        description="'information page' (the dataset's own page about it), 'linked in the "
        "description', or 'documentation file' (a readme, data dictionary, methodology or "
        "guide attached to the dataset)."
    )
    format: str | None = None


class DatasetDocuments(BaseModel):
    portal: str
    dataset_id: str
    title: str
    landing_page_url: str
    description: str = Field(description="The dataset's description, as published.")
    about: dict[str, Any] = Field(
        default_factory=dict,
        description="The portal's own documentation fields for the dataset, such as limitations, "
        "collection method, refresh rate, owner and information page.",
    )
    data_dictionary: list[DataDictionary] = Field(
        default_factory=list,
        description="What each column means, from the DataStore's field notes.",
    )
    documents: list[DocumentLink] = Field(
        default_factory=list,
        description="Pages and files that document the dataset, listed but not opened.",
    )
    notes: list[str] = Field(default_factory=list)
    provenance: Provenance


class PdfHit(BaseModel):
    page: int = Field(description="1-based page number in the PDF.")
    lines: list[str] = Field(
        description="The matching line(s) with up to `context_lines` lines before and after, "
        "as extracted (a table row comes out as one line, its cells separated by spaces)."
    )
    url: str = Field(description="The PDF link opened at this page (#page=N).")


class PdfSearchResult(BaseModel):
    source: FileSource
    phrase: str
    pages_total: int
    pages_searched: int = Field(description="Pages whose text was searched.")
    pages_without_text: list[int] = Field(
        default_factory=list,
        description="Searched pages with no text layer (scans or images), not searchable.",
    )
    hits: list[PdfHit]
    total_hits: int = Field(description="Matching passages found, before `limit`.")
    more_hits: bool
    provenance: Provenance
