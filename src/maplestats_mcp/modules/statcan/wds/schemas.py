"""Typed response models for the StatCan WDS submodule.

Field names verified against live WDS responses fetched this session
(getCubeMetadata, getAllCubesListLite, getDataFromVectorsAndLatestNPeriods,
getCodeSets against productId 18100004 / vectorId 41690973), not guessed
from the user guide prose alone.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from maplestats_mcp.modules.reproduce.schemas import Script
from maplestats_mcp.shared.models import Provenance
from maplestats_mcp.shared.transform import TransformedSeries


class CubeSummary(BaseModel):
    """One row from getAllCubesList/getAllCubesListLite."""

    product_id: int
    cansim_id: str | None = None
    cube_title_en: str
    cube_title_fr: str
    cube_start_date: str
    cube_end_date: str
    release_time: str
    archived: bool
    frequency_code: int
    subject_codes: list[str] = Field(default_factory=list)
    survey_codes: list[str] = Field(default_factory=list)
    dimension_count: int | None = None
    real_time: bool = Field(
        default=False,
        description=(
            "True for StatCan's real-time tables: revision-history (vintage) tables that "
            "keep every past release of a series. They are ordinary WDS tables, read like "
            "any other."
        ),
    )


class CubeSummaryList(BaseModel):
    cubes: list[CubeSummary]
    total_count: int = Field(
        description="Tables matching the query (or all tables) before limit/offset."
    )
    returned_count: int = Field(default=0, description="Tables in `cubes`.")
    offset: int = 0
    provenance: Provenance


class DimensionMember(BaseModel):
    member_id: int
    parent_member_id: int | None
    member_name_en: str
    member_name_fr: str
    classification_code: str | None = None
    geo_level: int | None = None
    terminated: bool = False


class CubeDimension(BaseModel):
    dimension_position_id: int
    dimension_name_en: str
    dimension_name_fr: str
    has_uom: bool
    member_count: int = Field(default=0, description="All members of this dimension.")
    members_matched: int = Field(
        default=0, description="Members matching `member_query` (all when none was given)."
    )
    members: list[DimensionMember] = Field(
        description="The members returned, capped by `member_limit` (see provenance.limits)."
    )


class Footnote(BaseModel):
    """A table-level footnote. Real field names are `footnotesEn`/
    `footnotesFr` (plural) — verified live; a plain string list was the
    wrong shape."""

    footnote_id: int
    text_en: str
    text_fr: str
    same_text_ids: list[int] = Field(
        default_factory=list,
        description=(
            "Other footnote ids with exactly this text, returned once here: WDS repeats one "
            "note under a new id for each member it applies to."
        ),
    )


class CubeMetadata(BaseModel):
    product_id: int
    cansim_id: str | None = None
    cube_title_en: str
    cube_title_fr: str
    cube_start_date: str
    cube_end_date: str
    frequency_code: int
    n_series: int
    n_datapoints: int
    release_time: str = Field(
        description="The table's latest release or revision (WDS releaseTime). A revision "
        "moves it, so it is not when a reference period was first published: "
        "statcan_daily_search_archive gives a release's dates."
    )
    archive_status_en: str
    archive_status_fr: str
    subject_codes: list[str] = Field(default_factory=list)
    survey_codes: list[str] = Field(default_factory=list)
    footnotes: list[Footnote] = Field(default_factory=list)
    footnote_count: int = 0
    dimensions: list[CubeDimension]
    provenance: Provenance


class SeriesInfo(BaseModel):
    product_id: int
    coordinate: str
    vector_id: int
    series_title_en: str | None = None
    series_title_fr: str | None = None
    frequency_code: int | None = None
    scalar_factor_code: int | None = None
    decimals: int | None = None
    terminated: bool | None = None
    member_uom_code: int | None = None
    provenance: Provenance


class ObservationRow(BaseModel):
    """One data point. `value`/`decimals` already reflect StatCan's own
    rounding; `scalar_factor_code` is deliberately NOT applied to `value`
    here — WDS never auto-applies it either. Multiply `value` by
    `scale_multiplier` (10 ** scalar_factor_code) for the scaled figure.
    """

    ref_period: date
    # Left out of the result when None: nearly every series has one-ended periods.
    ref_period_span: str | None = Field(
        default=None,
        exclude_if=lambda span: span is None,
        description=(
            "Only for a period with two ends (July to June, a fiscal or school year): StatCan's "
            "own start/end dates, e.g. '2025-07-01/2026-07-01' for the value whose ref_period "
            "is 2025-01-01. Cite the period as 2025/2026, never as the calendar year."
        ),
    )
    value: float | None
    decimals: int
    scalar_factor_code: int
    scale_multiplier: int = 1
    symbol_code: int
    status_code: int
    security_level_code: int
    release_time: datetime | None = None
    # Decoded from WDS getCodeSets, in the call's language, with StatCan's own
    # wording (the same text statcan_delta's legend gives).
    symbol: str | None = Field(
        default=None,
        description="What symbol_code means, e.g. 'preliminary' or 'revised' ('none' for 0).",
    )
    status: str | None = Field(
        default=None,
        description=(
            "What status_code means, e.g. 'use with caution', 'too unreliable to be "
            "published', 'not available for a specific reference period' ('normal' for 0)."
        ),
    )
    security_level: str | None = Field(
        default=None,
        description="What security_level_code means: 'public', or suppressed for confidentiality.",
    )


class SeriesMember(BaseModel):
    dimension: str = Field(description="The table dimension, e.g. 'Geography'.")
    member: str = Field(
        description="This series' member of that dimension, e.g. 'Toronto, Ontario'."
    )
    member_id: int


class SeriesContext(BaseModel):
    """What a series measures, read from WDS metadata, so a value can be cited
    and checked without another call. In the call's language."""

    citation: str | None = Field(
        default=None,
        description=(
            "Ready to quote beside every value from this series: publisher, table number "
            "and title, vector and release date. Add each value's reference period."
        ),
    )
    table_id: str = Field(description="The table number as StatCan prints it, e.g. 34-10-0133-01.")
    table_title: str | None = None
    table_url: str = Field(description="The table's page on statcan.gc.ca, for a citation.")
    series_title: str | None = Field(
        default=None, description="StatCan's own title: the members, ';'-separated."
    )
    unit: str | None = Field(
        default=None,
        description=(
            "Unit of measure, e.g. 'Dollars' (current dollars), '2024 constant dollars' "
            "(inflation-adjusted), 'Percent', '2002=100' (an index)."
        ),
    )
    scale: str | None = Field(
        default=None,
        description="Scalar factor, e.g. 'units' or 'thousands': multiply by scale_multiplier.",
    )
    frequency: str | None = None
    geography: str | None = Field(
        default=None, description="The Geography member, when the table has one."
    )
    members: list[SeriesMember] = Field(
        default_factory=list, description="Every dimension's member for this series."
    )
    table_release_time: str | None = Field(
        default=None, description="When the table was last released or revised (WDS releaseTime)."
    )
    first_period: date | None = Field(
        default=None,
        description="The table's first reference period. The series itself may start later.",
    )
    last_period: date | None = Field(
        default=None, description="The table's latest reference period."
    )
    notes: list[str] = Field(
        default_factory=list,
        description="How to read the values: the unit's meaning, empty windows, and similar.",
    )


class VectorSeries(BaseModel):
    product_id: int
    coordinate: str
    vector_id: int
    context: SeriesContext | None = Field(
        default=None,
        description=(
            "Table number, title and page URL, series title, unit, members (geography "
            "included) and reading notes. Null only when WDS metadata could not be read."
        ),
    )
    observations: list[ObservationRow] = Field(
        description="Values as published (unscaled), for the requested window."
    )
    transformed: TransformedSeries | None = Field(
        default=None,
        description=(
            "Only with `transform` or `frequency`: values computed by MapleStats from "
            "`observations`, with the formula and unit. `observations` stay as published."
        ),
    )


class FailedCoordinate(BaseModel):
    product_id: int
    coordinate: str
    reason: str


class VectorData(VectorSeries):
    """One table coordinate's series; with several coordinates, `series` holds them all."""

    series: list[VectorSeries] | None = Field(
        default=None,
        description=(
            "Only when several coordinates were asked for: one series per coordinate that "
            "returned data, in the order asked. The top-level product_id, coordinate and "
            "vector_id then name the first of them, and the top-level observations are empty."
        ),
    )
    failed: list[FailedCoordinate] = Field(
        default_factory=list,
        description="Coordinates WDS could not serve, each with the reason; the others came back.",
    )
    provenance: Provenance


class FailedVector(BaseModel):
    vector_id: int
    reason: str


class VectorDataSet(BaseModel):
    """Several series from one call, one provenance for all of them. Vectors
    WDS could not serve are listed in `failed` instead of failing the call."""

    series: list[VectorSeries]
    failed: list[FailedVector] = Field(default_factory=list)
    provenance: Provenance


QueryCell = str | int | float | bool | None


class QuerySeries(BaseModel):
    """One series loaded into the `obs` table of wds_query_series."""

    vector_id: int
    product_id: int
    coordinate: str
    observation_count: int = Field(description="Rows this series put in `obs`.")
    citation: str = Field(
        description=(
            "Ready to quote beside any figure computed from this series: publisher, table, "
            "vector. Add the reference period the figure covers."
        )
    )
    context: SeriesContext | None = Field(
        default=None,
        description="Table, title, unit, members and reading notes; null if metadata failed.",
    )


class SeriesQueryResult(BaseModel):
    """The result of one read-only SQL query over fetched WDS observations."""

    sql: str = Field(description="The SQL as run against the table `obs`.")
    columns: list[str] = Field(description="Result column names, in order.")
    column_types: list[str] = Field(description="DuckDB type of each result column.")
    rows: list[list[QueryCell]] = Field(
        description="Result rows (dates as YYYY-MM-DD), at most the row cap in provenance.limits."
    )
    row_count: int = Field(description="Rows in `rows`.")
    truncated: bool = Field(description="True when the query returned more rows than the cap.")
    input_rows: int = Field(description="Observations loaded into `obs` before the query ran.")
    series: list[QuerySeries]
    failed: list[FailedVector] = Field(
        default_factory=list, description="Vectors WDS could not serve; they are not in `obs`."
    )
    warnings: list[str] = Field(
        default_factory=list,
        description="What the query does with the numbers that is easy to misread, measured "
        "on the data (nulls skipped, E/F values, an unweighted average of rates, a sum of "
        "rates, values in thousands): say these with the result.",
    )
    provenance: Provenance


class TableQueryResult(BaseModel):
    """The result of one read-only SQL query over a slice of a whole StatCan table."""

    sql: str = Field(description="The SQL as run against the table `obs`.")
    columns: list[str] = Field(description="Result column names, in order.")
    column_types: list[str] = Field(description="DuckDB type of each result column.")
    rows: list[list[QueryCell]] = Field(
        description="Result rows (dates as YYYY-MM-DD), at most the row cap in provenance.limits."
    )
    row_count: int = Field(description="Rows in `rows`.")
    truncated: bool = Field(description="True when the query returned more rows than the cap.")
    input_rows: int = Field(description="Rows of the table loaded into `obs` (the slice).")
    rows_read: int = Field(description="Rows of the table read to find the slice.")
    product_id: int
    table_id: str
    table_title: str
    citation: str = Field(description="Quote it with the result, with the reference periods used.")
    dimension_columns: dict[str, str] = Field(
        description="Each table dimension and the `obs` column that holds its member names."
    )
    source: str = Field(
        description="'full-table file' (StatCan's CSV, read as it downloads) or 'WDS by "
        "coordinate' (when the file answered with StatCan's captcha)."
    )
    warnings: list[str] = Field(
        default_factory=list,
        description="What the query does with the numbers that is easy to misread, measured "
        "on the data: say these with the result.",
    )
    provenance: Provenance


class CodeSetEntry(BaseModel):
    code: int
    # Nullable: uom code 0 ("no unit") legitimately has no description in
    # either language — confirmed live, not a parsing failure.
    description_en: str | None
    description_fr: str | None


class CodeSets(BaseModel):
    counts: dict[str, int] = Field(
        default_factory=dict, description="Total entries per category before `limit`."
    )
    scalar: list[CodeSetEntry]
    frequency: list[CodeSetEntry]
    symbol: list[CodeSetEntry]
    status: list[CodeSetEntry]
    uom: list[CodeSetEntry]
    survey: list[CodeSetEntry]
    subject: list[CodeSetEntry]
    classification_type: list[CodeSetEntry]
    security_level: list[CodeSetEntry]
    terminated: list[CodeSetEntry]
    provenance: Provenance


class ChangedCubeEntry(BaseModel):
    product_id: int
    release_time: str


class ChangedCubeList(BaseModel):
    cubes: list[ChangedCubeEntry]
    provenance: Provenance


class ChangedSeriesEntry(BaseModel):
    product_id: int
    coordinate: str
    vector_id: int
    release_time: str


class ChangedSeriesList(BaseModel):
    series: list[ChangedSeriesEntry]
    provenance: Provenance


LeafFlag = Literal["total_name", "special_aggregate", "outside_main_hierarchy"]


class LeafMember(BaseModel):
    """A member that is no other member's parent, in the call's language."""

    member_id: int
    member_name: str
    parent_member_id: int | None = None
    parent_name: str | None = None
    classification_code: str | None = None
    geo_level: int | None = Field(
        default=None,
        description="StatCan's geographic level (0 Canada, 2 province or territory, 503 CMA...).",
    )
    unit: str | None = Field(default=None, description="The member's unit of measure, if any.")
    terminated: bool = Field(
        default=False, description="StatCan no longer updates this member's series."
    )
    flags: list[LeafFlag] = Field(
        default_factory=list,
        description=(
            "Why this leaf may still double-count: total_name (named like a total: 'Total', "
            "'All ...', 'Canada'), special_aggregate (a StatCan T-coded aggregate such as "
            "'Goods-producing industries'), outside_main_hierarchy (not under the top-level "
            "member holding most leaves, e.g. CPI 'All-items excluding food')."
        ),
    )


class TopLevelMember(BaseModel):
    member_id: int
    member_name: str
    leaf_count: int = Field(description="Leaves under it (itself, when it has no children).")


class LeafMembers(BaseModel):
    """The lowest-level members of one dimension: the set to sum or rank over."""

    product_id: int
    dimension_position: int
    dimension_name: str
    member_count: int = Field(description="All members of the dimension.")
    under_member_id: int | None = None
    parent_count: int = Field(
        description="Members left out because they are a parent (a total or subtotal) in scope."
    )
    leaf_count: int = Field(description="Leaves in scope matching member_query, flagged included.")
    flagged_count: int = Field(description="Leaves among them that carry a flag.")
    selected_count: int = Field(
        description="Leaves in member_ids before limit/offset (flagged ones only with "
        "include_flagged)."
    )
    leaves: list[LeafMember] = Field(description="The selected leaves (this page).")
    flagged_leaves: list[LeafMember] = Field(
        default_factory=list,
        description="Leaves set aside because a flag says they may double-count; empty with "
        "include_flagged.",
    )
    member_ids: list[int] = Field(description="The ids of `leaves`, in metadata order.")
    member_ids_csv: str = Field(description="member_ids joined with commas.")
    sdmx_key_fragment: str = Field(
        description="member_ids joined with '+': the OR segment for this dimension in an "
        "sdmx_get_data key."
    )
    sdmx_key: str = Field(
        description="A full sdmx_get_data key with this dimension filled and the others empty "
        "(wildcards): fill them with one member id each before calling."
    )
    example_coordinates: list[str] = Field(
        default_factory=list,
        description="wds_get_data_from_cube_coord coordinates for the first leaves, with every "
        "other dimension at its first top-level member (usually its total).",
    )
    top_level_members: list[TopLevelMember] = Field(
        default_factory=list,
        description="The dimension's top-level members and their leaf counts: pick one as "
        "under_member_id to keep a single hierarchy.",
    )
    geo_levels: dict[str, int] = Field(
        default_factory=dict,
        description="Selected leaves per geoLevel, for a geography dimension.",
    )
    notes: list[str] = Field(default_factory=list)
    provenance: Provenance


class TableRebuild(BaseModel):
    """What rebuilding a table through WDS takes."""

    series_in_table: int = Field(description="Series in the whole table (nbSeriesCube).")
    combinations: int = Field(
        description="Member combinations the script asks for; WDS answers only the published "
        "ones, so this is at least the number of series kept."
    )
    periods_per_series: int = Field(description="Periods asked for per series (latestN).")
    wds_calls: int = Field(description="WDS calls the script makes (about one a second).")
    within_limit: bool = Field(
        description="False when wds_calls is over the limit: keep fewer members or a later "
        "start_period."
    )


class FullTableDownloadLink(BaseModel):
    product_id: int
    format: str  # "csv" or "sdmx"
    language: str  # "en" or "fr"
    download_url: str
    file_check: Literal["downloadable", "blocked", "not_checked"] = Field(
        default="not_checked",
        description="What StatCan answered when MapleStats asked for the file's first bytes just "
        "now: 'downloadable' (the file came back), 'blocked' (StatCan's captcha, which only a "
        "person in a web browser can pass) or 'not_checked'. The file answers scripts from "
        "most networks; reproduce_code's scripts rebuild the table through WDS where it gets "
        "the captcha.",
    )
    notes: list[str] = Field(
        default_factory=list,
        description="Whether scripts get the file, and how the table is rebuilt through WDS "
        "where they do not. Pass these on to the user.",
    )
    rebuild: TableRebuild | None = Field(
        default=None,
        description="CSV only: the size of rebuilding the table (or the members and periods "
        "asked for) through WDS, which StatCan still serves to scripts.",
    )
    scripts: list[Script] = Field(
        default_factory=list,
        description="CSV only, and only when the rebuild is within its limit: a Python script "
        "that rebuilds the table through WDS and writes the CSV StatCan publishes (same columns, "
        "order and values) to data/raw/. Offer it; run it only if the user agrees.",
    )
    provenance: Provenance


def apply_scalar_factor(value: float, scalar_factor_code: int) -> float:
    """Apply the x10^n multiplier WDS documents but never auto-applies.

    scalarFactorCode 0=units,1=tens,2=hundreds,3=thousands,4=tens of
    thousands,5=hundreds of thousands,6=millions, per getCodeSets'
    `scalar` entries — this maps code -> power of ten directly rather
    than requiring a getCodeSets round trip for the common cases.
    """
    return value * (10**scalar_factor_code)


class VintageSeries(BaseModel):
    """A series as it stood in one past release, read from StatCan's real-time table."""

    as_of: date = Field(description="The date asked for.")
    release_date: date = Field(
        description="The release whose values are returned: the latest one on or before as_of."
    )
    release_member_id: int
    product_id: int = Field(description="The regular table the series was asked for in.")
    coordinate: str
    real_time_product_id: int
    real_time_coordinate: str = Field(description="The same series in the real-time table.")
    real_time_vector_id: int | None = None
    earliest_release: date
    latest_release: date
    observations: list[ObservationRow] = Field(
        description=(
            "Values as published in that release, unscaled as in every WDS tool. "
            "release_time is when the real-time table loaded the row, not the original release."
        )
    )
    notes: list[str] = Field(default_factory=list)
    provenance: Provenance
