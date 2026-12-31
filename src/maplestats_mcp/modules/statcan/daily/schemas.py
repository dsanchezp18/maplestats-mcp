"""Typed responses for The Daily's Atom feeds and full release archive."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field

from maplestats_mcp.shared.models import Provenance


class DailyRelease(BaseModel):
    title: str
    url: str
    published_at: datetime | None = None
    summary: str | None = None


class DailyReleaseList(BaseModel):
    subject: str
    releases: list[DailyRelease] = Field(default_factory=list)
    returned_count: int
    total_in_feed: int = Field(default=0, description="Releases in the subject's feed.")
    truncated: bool = Field(default=False, description="True when the feed holds more.")
    provenance: Provenance


class DailyArchiveEntry(BaseModel):
    release_date: date
    title: str
    reference_period: str | None = None
    scheduled: bool = Field(
        description="True when the release date is today (Toronto) or later: not yet published."
    )
    url: str | None = Field(
        default=None,
        description="Daily article URL; null for an upcoming release, which has no article yet.",
    )


class ReleaseHistory(BaseModel):
    """When a search finds nothing scheduled: the same release's past dates, as a guide."""

    note: str = Field(
        description="Plain-language summary: no date is announced, when it came out before, "
        "and the estimate below, labelled as one."
    )
    title: str = Field(description="The release title matched in the Daily archive.")
    previous_releases: list[DailyArchiveEntry] = Field(
        default_factory=list, description="Its latest published releases, newest first."
    )
    scheduled_releases: list[DailyArchiveEntry] = Field(
        default_factory=list,
        description="Its releases already on a calendar (other reference periods than the "
        "one asked for), soonest first.",
    )
    typical_gap_days: int | None = Field(
        default=None, description="Median days between those releases (about 365 for annual)."
    )
    estimated_next_date: date | None = Field(
        default=None,
        description="Latest release plus the typical gap. An estimate from past dates, not a "
        "date Statistics Canada announced; never report it as scheduled.",
    )


class DailyArchiveSearchResult(BaseModel):
    query: str
    entries: list[DailyArchiveEntry] = Field(default_factory=list)
    returned_count: int
    total_matched: int
    note: str | None = Field(
        default=None,
        description="Set when no release holds every word of the query: the entries shown "
        "match most of them.",
    )
    provenance: Provenance


class DailyArticleSection(BaseModel):
    heading: str | None = Field(
        default=None, description="Section heading; null for the text before the first heading."
    )
    text: str = Field(description="The section's paragraphs and list items as plain text.")


class DailyArticleLink(BaseModel):
    text: str
    url: str


class DailyArticleTable(BaseModel):
    table_id: str = Field(description="StatCan table number, e.g. '12-10-0011-01'.")
    product_id: int = Field(description="8-digit product id for the wds_ tools, e.g. 12100011.")


class DailyReleaseTableLink(BaseModel):
    number: str | None = Field(default=None, description="The table's label, e.g. 'Table 3'.")
    title: str
    url: str = Field(description="The release's own table page (t003a-eng.htm).")


class DailyArticle(BaseModel):
    url: str = Field(description="The article page that was read (www150.statcan.gc.ca).")
    article_id: str = Field(description="Article id such as 'dq261104a'.")
    title: str
    release_date: date | None = None
    archived: bool = Field(
        default=False,
        description="StatCan marks the page archived: kept for reference, not updated; a "
        "newer release of the same data usually exists.",
    )
    summary: str | None = Field(default=None, description="The page's own one-paragraph summary.")
    sections: list[DailyArticleSection] = Field(default_factory=list)
    charts: list[str] = Field(default_factory=list, description="Chart titles, in page order.")
    tables: list[DailyArticleTable] = Field(
        default_factory=list, description="StatCan tables the article text links to."
    )
    release_tables: list[DailyReleaseTableLink] = Field(
        default_factory=list,
        description="The release's own tables, with the values as first published; read "
        "their rows with statcan_daily_get_release_tables.",
    )
    pdf_url: str | None = Field(default=None, description="The article as a PDF, when linked.")
    tables_page_url: str | None = Field(
        default=None, description="The article's 'Tables' tab: every table of the release."
    )
    related_info_url: str | None = None
    previous_release_url: str | None = None
    links: list[DailyArticleLink] = Field(
        default_factory=list,
        description="Other links in the body: products, related articles, the article's own tables.",
    )
    word_count: int
    provenance: Provenance


class UpcomingRelease(BaseModel):
    release_date: date
    title: str
    reference_period: str | None = Field(
        default=None, description="Reference period, e.g. 'September 2026'; null for a study."
    )
    lockup: bool = Field(
        description="True for a release shown to journalists in a lockup before 8:30 a.m. "
        "(the major indicators)."
    )
    contact: str | None = Field(
        default=None, description="StatCan contact for the release, as the page gives it."
    )
    phone: str | None = None


class UpcomingReleasesResult(BaseModel):
    query: str
    period: str = Field(description="The window the page covers, e.g. 'November 2 to 13, 2026'.")
    start_date: date | None = None
    end_date: date | None = None
    releases: list[UpcomingRelease] = Field(default_factory=list)
    returned_count: int
    total_in_window: int
    pdf_url: str | None = Field(default=None, description="The same two-week list as a PDF.")
    annual_schedule_pdf_url: str | None = Field(
        default=None,
        description="StatCan's PDF of the year's planned release dates for the major "
        "economic indicators.",
    )
    annual_schedule_label: str | None = Field(
        default=None, description="The PDF's own label, e.g. '2026-2027 release dates'."
    )
    major_indicators: list[str] = Field(
        default_factory=list,
        description="The major economic releases that annual PDF and the calendar cover.",
    )
    not_scheduled: ReleaseHistory | None = Field(
        default=None,
        description="Set when the query matched no scheduled release: the same release's "
        "past dates and an estimate of the next, which is not an announced date.",
    )
    provenance: Provenance


class ReleaseTable(BaseModel):
    title: str | None = None
    frequency: str | None = None
    table_id: str | None = Field(default=None, description="Table number, e.g. '36-10-0434-01'.")
    product_id: int | None = Field(
        default=None, description="8-digit product id for the wds_ tools, e.g. 36100434."
    )
    legacy_cansim_id: str | None = Field(
        default=None,
        description="Old CANSIM number an article from before 2018 cites, e.g. '379-0031'.",
    )
    url: str | None = None


class ReleaseSurvey(BaseModel):
    sdds: int | None = Field(default=None, description="IMDB survey number (SDDS), e.g. 1301.")
    name: str | None = None
    url: str


class ReleaseProduct(BaseModel):
    catalogue_number: str = Field(description="Catalogue number, e.g. '13-605-X'.")
    title: str | None = None
    url: str


class ReleaseFiles(BaseModel):
    article_id: str
    url: str
    title: str
    release_date: date | None = None
    pdf_url: str | None = Field(default=None, description="The Daily article as a PDF.")
    tables: list[ReleaseTable] = Field(
        default_factory=list, description="Every table of the release (its Tables tab)."
    )
    surveys: list[ReleaseSurvey] = Field(
        default_factory=list, description="Surveys and data sources, with their IMDB pages."
    )
    products: list[ReleaseProduct] = Field(
        default_factory=list, description="Catalogued publications the release links to."
    )
    subjects: list[str] = Field(default_factory=list)
    tables_page_url: str | None = None
    related_info_url: str | None = None
    release_schedule_url: str | None = None
    previous_release_url: str | None = None


class ReleaseFilesResult(BaseModel):
    article: str
    releases: list[ReleaseFiles] = Field(
        default_factory=list,
        description="The release asked for first, then its previous releases, newest first.",
    )
    returned_count: int
    chain_ended: bool = Field(
        description="True when the oldest release returned links no previous release."
    )
    provenance: Provenance


class ReleaseCalendarEntry(BaseModel):
    release_date: date
    kind: str = Field(
        description="'key_indicator' (Daily release), 'product' (catalogue), or "
        "'daily_release' (any Daily release, from the full archive; history only)."
    )
    title: str
    reference_period: str | None = Field(
        default=None, description="Reference period of an indicator release, e.g. 'August 2026'."
    )
    catalogue_number: str | None = Field(
        default=None, description="Product id such as '62-013-X2026004' (products only)."
    )
    scheduled: bool = Field(
        description="True when the release date is today or later (not yet published)."
    )
    url: str | None = Field(
        default=None,
        description="Daily article or catalogue page; empty until a release is published.",
    )


class ReleaseCalendarResult(BaseModel):
    query: str
    kind: str
    upcoming_only: bool
    entries: list[ReleaseCalendarEntry] = Field(default_factory=list)
    returned_count: int
    total_matched: int
    today: date = Field(description="Today in Toronto, the reference date for 'upcoming'.")
    latest_scheduled_date: date | None = Field(
        default=None, description="Last date in the schedule file, i.e. how far ahead it reaches."
    )
    not_scheduled: ReleaseHistory | None = Field(
        default=None,
        description="Set when the query matched no scheduled release: the same release's "
        "past dates and an estimate of the next, which is not an announced date.",
    )
    provenance: Provenance


class ReleaseTableRow(BaseModel):
    group: str | None = Field(
        default=None,
        description="The heading row above, with no values of its own (e.g. 'Alberta' in a "
        "table by province).",
    )
    parents: list[str] = Field(
        default_factory=list,
        description="The indented rows this one sits under, outermost first (e.g. "
        "['Population', 'Labour force'] for 'Employment').",
    )
    row: str = Field(description="The row label as published.")
    column: str = Field(description="The column heading, e.g. 'January 2018'.")
    unit: str | None = Field(
        default=None, description="Unit of the column, e.g. 'thousands (except rates)'."
    )
    value_text: str = Field(
        description="The cell as published ('-5.9', '3,447.3', '7,0', '...', 'x'); a minus "
        "is written '-'."
    )
    value: float | None = Field(
        default=None, description="The cell as a number; null for a symbol such as '...'."
    )
    note_refs: list[str] = Field(
        default_factory=list,
        description="Footnote numbers attached to the cell, row or column (see the table's notes).",
    )


class ReleaseTableData(BaseModel):
    number: str | None = Field(default=None, description="The table's label, e.g. 'Table 3'.")
    title: str
    url: str
    csv_url: str | None = Field(default=None, description="The same table as CSV, when linked.")
    units: list[str] = Field(default_factory=list, description="Units used, in column order.")
    columns: list[str] = Field(default_factory=list)
    notes: list[str] = Field(
        default_factory=list, description="Symbol legend, footnotes, notes and sources."
    )
    total_rows: int = Field(description="Cells with a value that match the search.")
    returned_count: int
    rows: list[ReleaseTableRow] = Field(default_factory=list)


class ReleaseTablesResult(BaseModel):
    article_id: str
    article_url: str
    title: str | None = None
    release_date: date | None = None
    available_tables: list[DailyReleaseTableLink] = Field(
        default_factory=list, description="Every table of the release, read or not."
    )
    tables: list[ReleaseTableData] = Field(
        default_factory=list, description="The tables read, in page order, with their rows."
    )
    total_rows: int
    returned_count: int
    truncated: bool = Field(default=False, description="True when rows past `limit` were left out.")
    note: str | None = None
    provenance: Provenance


class ChartTable(BaseModel):
    number: int = Field(description="Chart number or position on the page; pass as `table`.")
    title: str
    url: str
    columns: list[str] = Field(default_factory=list)
    rows: list[list[str]] | None = Field(
        default=None,
        description="Cells as published (symbols such as x or .. kept). Null in a listing: "
        "ask again with `table`.",
    )
    row_count: int | None = None
    notes: list[str] = Field(default_factory=list, description="Footnotes and sources.")


class ChartTables(BaseModel):
    url: str
    title: str
    citation: str
    tables: list[ChartTable]
    provenance: Provenance
