"""Typed responses for StatCan PUMF tools."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from maplestats_mcp.shared.models import Provenance


class PumfProduct(BaseModel):
    catalogue_number: str | None = None
    title: str
    url: str
    release_date: str | None = None
    description: str | None = None


class PumfSearchResult(BaseModel):
    query: str
    products: list[PumfProduct]
    total_matched: int
    provenance: Provenance


class PumfFile(BaseModel):
    label: str = Field(description="Link text on StatCan's page, e.g. 'Individuals file, 2021'.")
    url: str = Field(description="Direct ZIP download; pass to statcan_pumf_get_codebook.")
    page_url: str


class PumfFileList(BaseModel):
    catalogue_number: str
    files: list[PumfFile]
    pages_read: list[str]
    provenance: Provenance


class ZipEntry(BaseModel):
    name: str
    size_bytes: int


class ZipContents(BaseModel):
    url: str
    archive_bytes: int
    entries: list[ZipEntry]
    codebook_files: list[str] = Field(description="Entries statcan_pumf_get_codebook can read.")
    provenance: Provenance


class ValueLabel(BaseModel):
    code: str
    label: str


class PumfVariable(BaseModel):
    name: str
    label: str | None = None
    position: int | None = Field(
        default=None, description="1-based start column, fixed-width files."
    )
    width: int | None = None
    implied_decimals: int = Field(
        default=0,
        description="Decimals the file leaves out: 2 means 2345 stands for 23.45. "
        "statcan_pumf_tabulate's means are already divided.",
    )
    values: list[ValueLabel] = Field(description="Value labels; truncated past 60.")
    values_truncated: bool = False


class Codebook(BaseModel):
    url: str
    source_files: list[str] = Field(description="Codebook files inside the ZIP this was read from.")
    variables: list[PumfVariable]
    total_variables: int
    matched_variables: int
    weight_variables: list[str] = Field(
        description="Likely survey weights (final and bootstrap/replicate). Use them: unweighted "
        "PUMF counts are not population estimates."
    )
    provenance: Provenance


class TableGroup(BaseModel):
    variable: str
    code: str
    label: str | None = None


class TableCell(BaseModel):
    groups: list[TableGroup]
    estimate: float | None = Field(
        description="Weighted total, mean, percent share, median or quantile, per `statistic`."
    )
    standard_error: float | None = Field(
        default=None,
        description="From the survey's documented variance method, if any: replicate weights "
        "shipped with the file, or the LFS guide's calibrated Poisson bootstrap.",
    )
    cv: float | None = Field(
        default=None, description="Coefficient of variation (SE / estimate), as a fraction."
    )
    quality: Literal["acceptable", "marginal", "unacceptable"] | None = Field(
        default=None,
        description="The user guide's release band for this cell, from its respondents and CV "
        "(LFS: Table 5); null where the guide's rule has not been verified.",
    )
    weighted_count: float | None = Field(
        default=None,
        description="Weighted number of people (or households) behind the estimate; with a "
        "value variable, those with a value.",
    )
    unweighted_n: int = Field(description="Respondents in the cell (sample, not population).")
    low_count: bool


class WeightedTable(BaseModel):
    url: str
    data_file: str
    statistic: str
    weight: str
    value_variable: str | None = None
    filters: dict[str, list[str]]
    cells: list[TableCell]
    truncated: bool
    unweighted_n: int
    weighted_total: float
    variance_method: str | None = Field(
        default=None, description="How standard errors were computed, citing the user guide."
    )
    notes: list[str]
    provenance: Provenance
