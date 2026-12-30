"""Typed responses for the Open Alberta file reader."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from maplestats_mcp.shared.models import Provenance


class ResourceEntry(BaseModel):
    id: str
    name: str = Field(description="The publisher's title for the file.")
    format: str | None = Field(default=None, description="Format as the portal states it.")
    size_bytes: int | None = None
    modified: str | None = Field(default=None, description="Resource last-modified timestamp.")
    url: str = Field(description="Pass this to ab_opendata_describe_resource or _read_resource.")
    readable: bool = Field(
        description="True for an .xlsx, .xls or .csv file hosted on open.alberta.ca. Links to "
        "other sites, maps, PDFs and services are listed but not read by this module."
    )
    description: str | None = None


class OrganizationCount(BaseModel):
    name: str = Field(description="Organization slug; pass it as `organization`.")
    title: str
    datasets: int = Field(description="Datasets matching the current search.")


class DatasetEntry(BaseModel):
    name: str = Field(description="Dataset slug; usable with ab_opendata_get_dataset.")
    title: str
    dataset_url: str
    organization: str | None = Field(default=None, description="Organization slug.")
    organization_title: str | None = None
    licence_id: str | None = None
    licence: str | None = None
    licence_url: str | None = None
    ogl_alberta: bool = Field(
        description="True when the dataset is under the Open Government Licence - Alberta."
    )
    licence_note: str | None = Field(
        default=None,
        description="Set only when the dataset is NOT under the Open Government Licence - "
        "Alberta: other terms apply.",
    )
    date_modified: str | None = Field(
        default=None, description="Date the publisher last modified the dataset."
    )
    update_frequency: str | None = None
    time_coverage_from: str | None = None
    time_coverage_to: str | None = None
    topics: list[str] = Field(default_factory=list)
    summary: str | None = Field(default=None, description="Start of the dataset description.")
    resources: list[ResourceEntry] = Field(
        description="Readable files first (Excel and CSV); `other_formats` names the rest."
    )
    other_formats: list[str] = Field(
        default_factory=list, description="Formats of resources this module does not read."
    )


class DatasetList(BaseModel):
    datasets: list[DatasetEntry]
    total_datasets: int
    offset: int
    truncated: bool
    organizations: list[OrganizationCount] = Field(
        description="Organizations among all matches, to narrow with `organization`; empty "
        "when `sort` is modified or title or `offset` is above 0 (the portal fails on counts plus sort or start)."
    )
    licence_note: str
    provenance: Provenance


class OrganizationList(BaseModel):
    organizations: list[OrganizationCount]
    total_datasets: int
    licence_note: str
    provenance: Provenance


class DatasetDetail(BaseModel):
    dataset: DatasetEntry
    licence_note: str
    provenance: Provenance


class SheetInfo(BaseModel):
    name: str
    rows: int | None = Field(default=None, description="Row count the file declares.")
    columns: int | None = Field(
        default=None,
        description="Columns holding data at the top of the sheet (one per column_names "
        "entry); trailing empty columns the file declares are not counted.",
    )
    header_row: int | None = Field(
        default=None, description="Guessed 1-based header row; null when none looks like one."
    )
    column_names: list[str] = Field(default_factory=list)
    preview: list[list[str]] = Field(
        default_factory=list, description="The first rows after the header, as published."
    )


class ResourceStructure(BaseModel):
    url: str
    format: str
    resource_name: str | None = None
    dataset: str
    dataset_title: str
    sheets: list[SheetInfo]
    total_sheets: int
    truncated: bool
    licence: str | None = None
    ogl_alberta: bool
    attribution: str | None = None
    licence_note: str | None = None
    provenance: Provenance


class ResourceRows(BaseModel):
    url: str
    format: str
    resource_name: str | None = None
    dataset: str
    dataset_title: str
    sheets: list[str] = Field(description="Every sheet name (one entry, 'csv', for a CSV).")
    sheet: str | None = Field(
        description="The sheet read; null when the workbook has several comparable sheets "
        "and none was requested (no rows are read: pass one of `sheets` as `sheet`)."
    )
    sheet_chosen_by: Literal["request", "largest", "only", "none"] = Field(
        default="only",
        description="How the sheet was picked: requested, the dominant largest sheet, the "
        "only sheet, or none (choose one).",
    )
    header_row: int | None = Field(
        description="1-based row holding the column names: the one requested, else guessed; "
        "null when none looks like a header (columns are then column_1, column_2...)."
    )
    all_columns: list[str]
    columns: list[str] = Field(description="The columns returned.")
    rows: list[dict[str, str]] = Field(
        description="Rows as published (text), keyed by column name."
    )
    total_rows: int = Field(description="Rows that matched, before offset and limit.")
    offset: int
    truncated: bool
    licence: str | None = None
    ogl_alberta: bool
    attribution: str | None = Field(
        default=None,
        description="Statement to carry with any reuse; null when the dataset is not under "
        "the Open Government Licence - Alberta.",
    )
    licence_note: str | None = None
    provenance: Provenance


class ActivityIndexPoint(BaseModel):
    period: str = Field(description="Month, YYYY-MM.")
    value: float = Field(description="Index level, January 1981 = 100.")


class ActivityIndex(BaseModel):
    series: str = Field(description="The series title as published.")
    observations: list[ActivityIndexPoint] = Field(description="Oldest first.")
    first_period: str = Field(description="First month the published series has.")
    last_period: str = Field(description="Latest month the published series has.")
    total_observations: int = Field(description="Months in the published series.")
    dataset: str
    dataset_title: str
    dataset_url: str
    resource_name: str | None = None
    url: str = Field(description="The file read; ab_opendata_read_resource reads it as published.")
    licence: str | None = None
    ogl_alberta: bool
    attribution: str | None = Field(
        default=None, description="Statement to carry with any reuse of the figures."
    )
    provenance: Provenance


class ProjectionRow(BaseModel):
    year: int = Field(description="Population on July 1 of this year.")
    gender: Literal["women+", "men+", "all"]
    projected: bool = Field(
        description="True from the edition's first projection year; earlier years are "
        "Statistics Canada estimates."
    )
    total: int | None
    ages: dict[str, int | None] | None = Field(
        default=None,
        description="Population by single year of age (0 to the open-ended last group), "
        "when ages=true was asked.",
    )


class PopulationProjection(BaseModel):
    edition: int = Field(description="First projection year of the edition read.")
    geography: str
    scenario: Literal["low", "medium", "high"]
    area: str | None = Field(
        description="The area read (a sheet of the geography's workbook); null for Alberta, "
        "and null when no area was given (then `areas` lists them and no rows are read)."
    )
    areas: list[str] = Field(
        description="Every area of this geography's workbook; empty for Alberta."
    )
    rows: list[ProjectionRow]
    dataset: str
    dataset_title: str
    dataset_url: str
    resource_name: str | None = None
    url: str = Field(description="The file read; ab_opendata_read_resource reads it as published.")
    licence: str | None = None
    ogl_alberta: bool
    attribution: str | None = None
    provenance: Provenance


class ProjectionSummaryRow(BaseModel):
    year: int = Field(description="Population on July 1 of this year.")
    period: str | None = Field(
        default=None, description="July-to-June period of the components, e.g. 2025-26."
    )
    projected: bool
    population: int | None = None
    percent_change: float | None = None
    men_per_100_women: float | None = None
    average_age: float | None = None
    child_dependency_ratio: float | None = Field(
        default=None, description="Population aged 0-14 per 100 aged 15-64."
    )
    elderly_dependency_ratio: float | None = Field(
        default=None, description="Population aged 65 and older per 100 aged 15-64."
    )
    total_fertility_rate: float | None = None
    median_age_at_death: float | None = None
    births: int | None = None
    deaths: int | None = None
    immigrants: int | None = None
    net_emigrants: int | None = None
    net_non_permanent_residents: int | None = None
    net_interprovincial: int | None = None
    total_net_migration: int | None = None


class BudgetPart(BaseModel):
    part: str = Field(description="Pass as `part`, e.g. 'economic outlook', 'revenue'.")
    fiscal_plan: str = Field(description="The plan's years as the resource names them.")
    resource_name: str
    url: str = Field(description="The workbook; ab_opendata_read_resource reads it as published.")


class BudgetSheet(BaseModel):
    table: str = Field(description="Sheet name; pass as `table`.")
    title: str | None = Field(default=None, description="The sheet's first title line.")


class BudgetRow(BaseModel):
    label: str | None = Field(description="Line item as published (footnote letters kept).")
    section: str | None = Field(
        default=None, description="The heading the line sits under, e.g. 'Expense'."
    )
    values: dict[str, float | int | str] = Field(
        description="Figures by column name (header rows joined, e.g. '2026-27 Estimate'); "
        "blank cells are left out, text such as 'n/a' is kept."
    )


class BudgetTable(BaseModel):
    edition: int = Field(description="Budget year: the fiscal plan's first year (2026 = 2026-27).")
    editions: list[int] = Field(description="Budget years found in the dataset read.")
    fiscal_plan: str | None = None
    part: str | None = Field(description="The workbook read; null when only parts are listed.")
    parts: list[BudgetPart] = Field(description="Every workbook of this budget.")
    table: str | None = Field(description="The sheet read; null when only tables are listed.")
    tables: list[BudgetSheet] = Field(
        description="Visible sheets of the part's workbook (empty when no part was given)."
    )
    title: str | None = None
    title_lines: list[str] = Field(
        default_factory=list, description="Title and units lines above the table."
    )
    label_header: str | None = Field(
        default=None, description="Header of the label column, e.g. 'Year', when there is one."
    )
    columns: list[str] = Field(default_factory=list)
    rows: list[BudgetRow] = Field(default_factory=list)
    total_rows: int = Field(default=0, description="Rows matching `contains`, before the cap.")
    notes: list[str] = Field(default_factory=list, description="Footnotes under the table.")
    dataset: str
    dataset_title: str
    dataset_url: str
    url: str | None = Field(default=None, description="The workbook read.")
    licence: str | None = None
    ogl_alberta: bool
    attribution: str | None = None
    provenance: Provenance


class ProjectionSummary(BaseModel):
    edition: int
    scenario: Literal["medium"] = "medium"
    rows: list[ProjectionSummaryRow]
    dataset: str
    dataset_title: str
    dataset_url: str
    resource_name: str | None = None
    url: str
    licence: str | None = None
    ogl_alberta: bool
    attribution: str | None = None
    provenance: Provenance
