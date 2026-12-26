"""Tests for modules/cihi/client.py, shaped on live 2026-09-23 pages and files."""

from __future__ import annotations

import io
import re

import httpx
import pytest
from openpyxl import Workbook

from maplestats_mcp.modules.cihi import client, constants
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError

_SLUG = "30-day-stroke-in-hospital-mortality"
_EN_PAGE_URL = f"{constants.BASE_URL}{constants.INDICATOR_PATH}{_SLUG}"
_FR_PAGE_URL = f"{constants.BASE_URL}/fr/indicateurs/mortalite-avc"
_EN_FILE = (
    f"{constants.BASE_URL}/sites/default/files/document/data-file/955-{_SLUG}-data-table-en.xlsx"
)
_FR_FILE = _EN_FILE.replace("-en.xlsx", "-fr.xlsx")


def _page(file_url: str, name: str) -> str:
    return f"""<html><head><link hreflang="fr" href="{_FR_PAGE_URL}"></head><body><main>
<h1>{name}</h1>
<div class="view-metadata-summary"><div class="col-12"><div>Risk-adjusted rate of deaths.</div></div>
<ul class="indicator-meta-summary"><li>Data updated: <strong>September 2026</strong></li>
<li>Update frequency: <strong>Every year</strong></li></ul>
<div class="indicator-topics"><ul><li>Acute care </li><li>Health outcomes </li></ul></div></div>
<a href="{file_url}">download the data file</a></main></body></html>"""


def _workbook(header: list[str], rows: list[list[object]]) -> bytes:
    book = Workbook()
    book.create_sheet("Instructions", 0)
    book.remove(book.worksheets[1])
    sheet = book.create_sheet("Table 1")
    sheet.append(["Table 1 30-Day Stroke In-Hospital Mortality"])
    sheet.append([*header, None])
    for row in rows:
        sheet.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


_HEADER = ["Reporting level", "Place or organization", "Time frame", "Risk-adjusted rate"]
_ROWS = [
    ["Province/territory", "Alberta", "2024–2025", 12.1],
    ["Province/territory", "Alberta", "2025–2026", 10.8],
    ["Facility", "University of Alberta Hospital (Alta.)", "2025–2026", 15.9],
    ["Province/territory", "Ontario", "2025–2026", 11.0],
]


async def test_search_pages_library_until_no_new_indicators(httpx_mock):
    page = '<main><a href="/en/indicators/30-day-stroke-in-hospital-mortality">30-Day Stroke In-Hospital Mortality</a><a href="/en/indicators/hospitalized-strokes">Hospitalized Strokes</a></main>'
    httpx_mock.add_response(url=f"{constants.LIBRARY_URL}?page=0", text=page)
    httpx_mock.add_response(url=f"{constants.LIBRARY_URL}?page=1", text=page)
    result = await client.search_indicators("stroke mortality")
    assert [r.slug for r in result.indicators] == [_SLUG]


async def test_get_indicator_reads_facts_and_data_file(httpx_mock):
    httpx_mock.add_response(url=_EN_PAGE_URL, text=_page(_EN_FILE, "30-Day Stroke"))
    detail = await client.get_indicator(_SLUG)
    assert detail.description == "Risk-adjusted rate of deaths."
    assert detail.facts["Data updated"] == "September 2026"
    assert detail.facts["Topics"] == "Acute care, Health outcomes"
    assert detail.data_file_url == _EN_FILE


async def test_get_indicator_data_filters_place_and_columns(httpx_mock):
    httpx_mock.add_response(url=_EN_PAGE_URL, text=_page(_EN_FILE, "30-Day Stroke"))
    httpx_mock.add_response(url=_EN_FILE, content=_workbook(_HEADER, _ROWS))
    data = await client.get_indicator_data(
        _SLUG, place="alberta", filters={"reporting level": "Province/territory"}, limit=1
    )
    assert data.tables == ["Table 1"]
    assert data.columns == _HEADER
    assert data.matching_rows == 2
    assert data.rows == [
        {
            "Reporting level": "Province/territory",
            "Place or organization": "Alberta",
            "Time frame": "2025–2026",
            "Risk-adjusted rate": "10.8",
        }
    ]


async def test_columns_pick_and_blank_columns_drop(httpx_mock):
    # Live rows have 33 columns, many blank for a given indicator.
    header = [*_HEADER, "Level 2 breakdown", "Comparison"]
    rows = [[*r, None, None] for r in _ROWS]
    httpx_mock.add_response(url=_EN_PAGE_URL, text=_page(_EN_FILE, "30-Day Stroke"))
    httpx_mock.add_response(url=_EN_FILE, content=_workbook(header, rows))
    data = await client.get_indicator_data(_SLUG, place="Ontario")
    assert data.columns == _HEADER
    assert data.empty_columns == ["Level 2 breakdown", "Comparison"]
    picked = await client.get_indicator_data(
        _SLUG, place="Ontario", columns=["time frame", "Risk-adjusted rate"]
    )
    assert picked.rows == [{"Time frame": "2025–2026", "Risk-adjusted rate": "11"}]
    with pytest.raises(InvalidInput, match="Unknown column"):
        await client.get_indicator_data(_SLUG, columns=["Nope"])


async def test_french_data_follows_hreflang(httpx_mock):
    httpx_mock.add_response(url=_EN_PAGE_URL, text=_page(_EN_FILE, "30-Day Stroke"))
    httpx_mock.add_response(url=_FR_PAGE_URL, text=_page(_FR_FILE, "Mortalité AVC"))
    french_header = ["Niveau de déclaration", "Lieu ou organisme", "Période", "Taux"]
    httpx_mock.add_response(url=_FR_FILE, content=_workbook(french_header, _ROWS))
    data = await client.get_indicator_data(_SLUG, place="Ontario", lang="fr")
    assert data.rows[0]["Lieu ou organisme"] == "Ontario"


def _by_place_rows() -> list[list[object]]:
    # The live tables are ordered by place, then by time frame: the end of the
    # file is the last place's rows, whatever the newest time frame is.
    return [
        ["Province/territory", place, frame, rate]
        for place, rate in (("Alberta", 10.0), ("Ontario", 11.0), ("Yukon", 12.0))
        for frame in ("2022–2023", "2023–2024", "2024–2025")
    ]


async def test_latest_rows_are_the_newest_time_frame_not_the_end_of_the_file(httpx_mock):
    httpx_mock.add_response(url=_EN_PAGE_URL, text=_page(_EN_FILE, "30-Day Stroke"))
    httpx_mock.add_response(url=_EN_FILE, content=_workbook(_HEADER, _by_place_rows()))
    data = await client.get_indicator_data(_SLUG, limit=3)
    # Before: the last three rows were Yukon's three time frames.
    assert [(r["Place or organization"], r["Time frame"]) for r in data.rows] == [
        ("Alberta", "2024–2025"),
        ("Ontario", "2024–2025"),
        ("Yukon", "2024–2025"),
    ]
    assert data.matching_rows == 9 and data.returned_count == 3
    assert data.provenance.coverage == "newest 3 of 9 matching rows"
    # A request that fits keeps every row, in file order.
    everything = await client.get_indicator_data(_SLUG, limit=20)
    assert [r["Time frame"] for r in everything.rows][:3] == ["2022–2023", "2023–2024", "2024–2025"]
    assert everything.returned_count == 9


async def test_latest_rows_follow_the_french_period_column(httpx_mock):
    httpx_mock.add_response(url=_EN_PAGE_URL, text=_page(_EN_FILE, "30-Day Stroke"))
    httpx_mock.add_response(url=_FR_PAGE_URL, text=_page(_FR_FILE, "Mortalité AVC"))
    french_header = ["Niveau de déclaration", "Lieu ou organisme", "Période", "Taux"]
    httpx_mock.add_response(url=_FR_FILE, content=_workbook(french_header, _by_place_rows()))
    data = await client.get_indicator_data(_SLUG, limit=2, lang="fr")
    # Three places share the newest time frame: a limit of two keeps the first two in
    # the file (it kept the last two, an arbitrary end of the alphabet).
    assert [(r["Lieu ou organisme"], r["Période"]) for r in data.rows] == [
        ("Alberta", "2024–2025"),
        ("Ontario", "2024–2025"),
    ]
    assert data.provenance.coverage == "2 lignes les plus récentes sur 9 correspondantes"


def _quarter_rows(frames: tuple[str, ...]) -> list[list[object]]:
    return [
        ["Province/territory", place, frame, rate]
        for place, rate in (("Alberta", 10.0), ("Ontario", 11.0), ("Yukon", 12.0))
        for frame in frames
    ]


async def test_the_four_quarters_of_a_year_do_not_tie(httpx_mock):
    # "2024 Q1" to "2024 Q4" all read as 2024, so the newest rows were the last places'
    # rows of the whole year (Yukon Q3 and Q4), not the fourth quarter.
    frames = ("2023 Q4", "2024 Q1", "2024 Q2", "2024 Q3", "2024 Q4")
    httpx_mock.add_response(url=_EN_PAGE_URL, text=_page(_EN_FILE, "30-Day Stroke"))
    httpx_mock.add_response(url=_EN_FILE, content=_workbook(_HEADER, _quarter_rows(frames)))
    data = await client.get_indicator_data(_SLUG, limit=3)
    assert [(r["Place or organization"], r["Time frame"]) for r in data.rows] == [
        ("Alberta", "2024 Q4"),
        ("Ontario", "2024 Q4"),
        ("Yukon", "2024 Q4"),
    ]


async def test_a_limit_inside_the_newest_quarter_keeps_its_first_rows_in_file_order(httpx_mock):
    frames = ("Q4 2023", "Q1 2024", "Q2 2024")
    httpx_mock.add_response(url=_EN_PAGE_URL, text=_page(_EN_FILE, "30-Day Stroke"))
    httpx_mock.add_response(url=_EN_FILE, content=_workbook(_HEADER, _quarter_rows(frames)))
    data = await client.get_indicator_data(_SLUG, limit=2)
    assert [(r["Place or organization"], r["Time frame"]) for r in data.rows] == [
        ("Alberta", "Q2 2024"),
        ("Ontario", "Q2 2024"),
    ]
    assert data.returned_count == 2 and data.matching_rows == 9


async def test_months_in_english_and_french_order_within_a_year(httpx_mock):
    # French files say "T3 2024" and "mars 2024"; both read in order.
    header = ["Reporting level", "Place or organization", "Période", "Rate"]
    frames = ("décembre 2023", "mars 2024", "juin 2024", "T4 2024")
    rows = [["Province/territory", "Alberta", frame, 1.0] for frame in reversed(frames)]
    httpx_mock.add_response(url=_EN_PAGE_URL, text=_page(_EN_FILE, "30-Day Stroke"))
    httpx_mock.add_response(url=_EN_FILE, content=_workbook(header, rows))
    data = await client.get_indicator_data(_SLUG, limit=2)
    assert [r["Période"] for r in data.rows] == ["T4 2024", "juin 2024"]


@pytest.mark.parametrize(
    ("older", "newer"),
    [
        ("2023–2024", "2024–2025"),
        ("2023-2024", "2024-2025"),
        ("2023–24", "2024–25"),
        ("Not applicable", "2019"),
        ("2024 Q1", "2024 Q2"),
        ("Q3 2024", "Q4 2024"),
        ("2024Q1", "2024Q4"),
        ("2023–2024 Q4", "2024–2025 Q1"),
        ("T2 2024", "T3 2024"),
        ("March 2024", "April 2024"),
        ("mars 2024", "décembre 2024"),
        ("April 2023 to March 2024", "May 2023 to April 2024"),
        ("2024", "2024 Q1"),
        ("décembre 2023", "janvier 2024"),
    ],
)
def test_period_key_orders_every_time_frame_format(older, newer):
    assert client._period_key(older) < client._period_key(newer)


def test_period_key_reads_years_quarters_and_months():
    assert client._period_key("2024–2025") == (2025, 2024, 0)
    assert client._period_key("2024-2025") == (2025, 2024, 0)
    assert client._period_key("2024–25") == (2024, 2024, 0)
    assert client._period_key("2024 Q3") == (2024, 2024, 3)
    assert client._period_key("April 2023 to March 2024") == (2024, 2023, 3)
    assert client._period_key("Not applicable") == (0, 0, 0)
    assert client._period_key("") == (0, 0, 0)


def test_period_key_reads_a_month_only_beside_a_year():
    # "may" and "mar" in a note name no month; "Mar 31, 2024" and "janv. 2024" do.
    assert client._period_key("Results may vary 2024") == (2024, 2024, 0)
    assert client._period_key("2024 (data as of Mar 31)") == (2024, 2024, 0)
    assert client._period_key("As of Mar 31, 2024") == (2024, 2024, 3)
    assert client._period_key("janv. 2024") == (2024, 2024, 1)
    assert client._period_key("2024 mars") == (2024, 2024, 3)


async def test_a_table_without_a_period_column_keeps_the_file_order(httpx_mock):
    header = ["Reporting level", "Place or organization", "Risk-adjusted rate"]
    rows = [["Province/territory", place, rate] for place, rate in (("A", 1), ("B", 2), ("C", 3))]
    httpx_mock.add_response(url=_EN_PAGE_URL, text=_page(_EN_FILE, "30-Day Stroke"))
    httpx_mock.add_response(url=_EN_FILE, content=_workbook(header, rows))
    data = await client.get_indicator_data(_SLUG, limit=2)
    assert [r["Place or organization"] for r in data.rows] == ["B", "C"]
    assert data.provenance.coverage == "last 2 of 3 matching rows"


async def test_input_validation(httpx_mock):
    with pytest.raises(InvalidInput):
        await client.get_indicator("../../etc")
    with pytest.raises(InvalidInput):
        await client.get_indicator_data(_SLUG, limit=0)
    httpx_mock.add_response(url=_EN_PAGE_URL, text=_page(_EN_FILE, "30-Day Stroke"))
    httpx_mock.add_response(url=_EN_FILE, content=_workbook(_HEADER, _ROWS))
    with pytest.raises(InvalidInput, match="Unknown column"):
        await client.get_indicator_data(_SLUG, filters={"Bogus": "x"})
    with pytest.raises(InvalidInput, match="Unknown table"):
        await client.get_indicator_data(_SLUG, table="Table 9")


async def test_missing_data_file_is_not_found(httpx_mock):
    httpx_mock.add_response(
        url=re.compile(re.escape(_EN_PAGE_URL)), text="<main><h1>No file</h1></main>"
    )
    with pytest.raises(NotFound, match="no downloadable data table"):
        await client.get_indicator_data(_SLUG)


# The French library and the sitemap that pairs it with the English one,
# shaped on live 2026-10-03 responses: a sitemap index (with a byte-order
# mark), then a child sitemap whose <url> entries carry both hreflang
# alternates.
_FR_SLUG = "mortalite-a-lhopital-dans-les-30-jours-accident-vasculaire-cerebral"
_FR_LIBRARY = f"""<main>
<h3 class="c-card__title"><a href="/fr/indicateurs/{_FR_SLUG}" hreflang="fr">Mortalité à
 l'hôpital dans les 30 jours, accident vasculaire cérébral</a></h3>
<h3 class="c-card__title"><a href="/fr/indicateurs/reserve-aux-francophones" hreflang="fr">Hôpitaux
 réservés</a></h3></main>"""
_EN_LIBRARY = f"""<main>
<h3><a href="/en/indicators/{_SLUG}" hreflang="en">30-Day Stroke In-Hospital Mortality</a></h3>
<h3><a href="/en/indicators/english-only-hospital-stays" hreflang="en">English-Only Hospital
 Stays</a></h3></main>"""
_SITEMAP_INDEX = """\N{ZERO WIDTH NO-BREAK SPACE}<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
 <sitemap><loc>https://www.cihi.ca/sitemap.xml?page=1</loc></sitemap>
</sitemapindex>"""
_SITEMAP_PAGE = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
 xmlns:xhtml="http://www.w3.org/1999/xhtml">
 <url>
  <loc>https://www.cihi.ca/en/indicators/{_SLUG}</loc>
  <xhtml:link rel="alternate" hreflang="en" href="https://www.cihi.ca/en/indicators/{_SLUG}"/>
  <xhtml:link rel="alternate" hreflang="fr" href="https://www.cihi.ca/fr/indicateurs/{_FR_SLUG}"/>
 </url>
 <url>
  <loc>https://www.cihi.ca/fr/indicateurs/{_FR_SLUG}</loc>
  <xhtml:link rel="alternate" hreflang="en" href="https://www.cihi.ca/en/indicators/{_SLUG}"/>
  <xhtml:link rel="alternate" hreflang="fr" href="https://www.cihi.ca/fr/indicateurs/{_FR_SLUG}"/>
 </url>
 <url>
  <loc>https://www.cihi.ca/en/about-cihi</loc>
  <xhtml:link rel="alternate" hreflang="en" href="https://www.cihi.ca/en/about-cihi"/>
  <xhtml:link rel="alternate" hreflang="fr" href="https://www.cihi.ca/fr/a-propos-de-licis"/>
 </url>
</urlset>"""


def _mock_pairing(httpx_mock) -> None:
    httpx_mock.add_response(url=constants.SITEMAP_URL, text=_SITEMAP_INDEX)
    httpx_mock.add_response(url=f"{constants.SITEMAP_URL}?page=1", text=_SITEMAP_PAGE)


async def test_french_search_reads_french_names_and_pairs_english_slugs(httpx_mock):
    for page in (0, 1):
        httpx_mock.add_response(url=f"{constants.FR_LIBRARY_URL}?page={page}", text=_FR_LIBRARY)
        httpx_mock.add_response(url=f"{constants.LIBRARY_URL}?page={page}", text=_EN_LIBRARY)
    _mock_pairing(httpx_mock)
    # Articles and the apostrophe are ignored; accents and case do not matter.
    result = await client.search_indicators("mortalite a l'HOPITAL accident vasculaire", "fr")
    assert [(r.slug, r.english_slug) for r in result.indicators] == [(_FR_SLUG, _SLUG)]
    assert result.indicators[0].name.startswith("Mortalité à l'hôpital")
    assert result.indicators[0].url.endswith(f"/fr/indicateurs/{_FR_SLUG}")
    # A plural matches the singular name; an indicator with no French page
    # is listed by its English name, and one with no English twin says so.
    plural = await client.search_indicators("hôpitaux", "fr")
    assert {r.slug for r in plural.indicators} == {_FR_SLUG, "reserve-aux-francophones"}
    english_only = await client.search_indicators("hospital stays", "fr")
    assert [r.english_slug for r in english_only.indicators] == ["english-only-hospital-stays"]
    assert "Aucune page en français" in (english_only.indicators[0].note or "")
    assert "1 indicateur(s) sans page en français" in (english_only.note or "")
    assert english_only.provenance.freshness == (
        "listes d'indicateurs mises en cache 7 jours, appariement anglais-français 1 jour"
    )
    assert (english_only.provenance.licence or "").startswith("Conditions d'utilisation de l'ICIS")
    french_only = await client.search_indicators("réservés", "fr")
    assert french_only.indicators[0].english_slug is None
    assert "aucune page en anglais" in (french_only.indicators[0].note or "")


async def test_french_slug_works_in_either_language(httpx_mock):
    french_url = f"{constants.BASE_URL}{constants.FR_INDICATOR_PATH}{_FR_SLUG}"
    httpx_mock.add_response(
        url=f"{constants.BASE_URL}{constants.INDICATOR_PATH}{_FR_SLUG}", status_code=404
    )
    _mock_pairing(httpx_mock)
    httpx_mock.add_response(url=_EN_PAGE_URL, text=_page(_EN_FILE, "30-Day Stroke"))
    httpx_mock.add_response(url=french_url, text=_page(_FR_FILE, "Mortalité AVC"))
    english = await client.get_indicator(_FR_SLUG)
    assert (english.slug, english.french_slug, english.name) == (_SLUG, _FR_SLUG, "30-Day Stroke")
    assert english.data_file_url == _EN_FILE
    french = await client.get_indicator(french_url, lang="fr")
    assert (french.slug, french.name, french.data_file_url) == (_SLUG, "Mortalité AVC", _FR_FILE)
    assert french.facts["Thèmes"] == "Acute care, Health outcomes"


async def test_unknown_slug_in_both_libraries_is_not_found(httpx_mock):
    for path in (constants.INDICATOR_PATH, constants.FR_INDICATOR_PATH):
        httpx_mock.add_response(url=f"{constants.BASE_URL}{path}nope-nope", status_code=404)
    _mock_pairing(httpx_mock)
    with pytest.raises(NotFound, match="English or French library"):
        await client.get_indicator("nope-nope")
    for path in (constants.INDICATOR_PATH, constants.FR_INDICATOR_PATH):
        httpx_mock.add_response(url=f"{constants.BASE_URL}{path}nope-nope", status_code=404)
    with pytest.raises(NotFound, match=r"^Aucune correspondance trouvée\xa0: cihi\xa0: aucun"):
        await client.get_indicator("nope-nope", lang="fr")
    with pytest.raises(InvalidInput, match="identifiant"):
        await client.get_indicator("Not a slug!", lang="fr")


# A library page without indicator links (a redesign, or an error page served
# with 200) is an upstream fault: [] was cached for 7 days and every search
# then reported "0 matches".


async def test_library_without_indicator_links_raises_and_is_not_cached(httpx_mock):
    httpx_mock.add_response(
        url=f"{constants.LIBRARY_URL}?page=0", text="<html><main><p>Maintenance</p></main></html>"
    )
    with pytest.raises(UpstreamError, match="lists no indicators"):
        await client.search_indicators("stroke")
    page = '<main><a href="/en/indicators/hospitalized-strokes">Hospitalized Strokes</a></main>'
    httpx_mock.add_response(url=f"{constants.LIBRARY_URL}?page=0", text=page)
    httpx_mock.add_response(url=f"{constants.LIBRARY_URL}?page=1", text=page)
    result = await client.search_indicators("stroke")
    assert [r.slug for r in result.indicators] == ["hospitalized-strokes"]


async def test_french_library_without_indicator_links_raises(httpx_mock):
    httpx_mock.add_response(
        url=f"{constants.FR_LIBRARY_URL}?page=0", text="<html><main></main></html>"
    )
    with pytest.raises(UpstreamError, match="ne liste aucun indicateur"):
        await client._library("fr")


# The data workbook is read only up to the cap. The first body declares no
# Content-Length and never ends, so a reader that buffers it would not return.


class _EndlessBody(httpx.AsyncByteStream):
    def __init__(self, chunk: int = 1024) -> None:
        self.chunk = chunk
        self.sent = 0

    async def __aiter__(self):
        while True:
            self.sent += self.chunk
            yield b"x" * self.chunk


async def test_data_file_over_the_cap_stops_the_read(httpx_mock, monkeypatch):
    monkeypatch.setattr(constants, "MAX_FILE_BYTES", 10_000)
    body = _EndlessBody()
    httpx_mock.add_response(url=_EN_PAGE_URL, text=_page(_EN_FILE, "30-Day Stroke"))
    httpx_mock.add_response(url=_EN_FILE, stream=body)
    with pytest.raises(UpstreamError, match="larger than 10,000 bytes"):
        await client.get_indicator_data(_SLUG)
    assert body.sent < 10_000 + 4 * body.chunk


async def test_data_file_declared_over_the_cap_is_refused_unread(httpx_mock, monkeypatch):
    monkeypatch.setattr(constants, "MAX_FILE_BYTES", 10_000)
    httpx_mock.add_response(url=_EN_PAGE_URL, text=_page(_EN_FILE, "30-Day Stroke"))
    httpx_mock.add_response(url=_EN_FILE, content=b"x" * 20_000)
    with pytest.raises(UpstreamError, match="is 20,000 bytes"):
        await client.get_indicator_data(_SLUG)


def test_parse_workbook_refuses_an_oversized_part_before_loading():
    import zipfile

    from maplestats_mcp.shared.file_download import TooLarge
    from maplestats_mcp.shared.xlsx_sheets import XLSX_MAX_PART_BYTES

    wb = Workbook()
    wb.create_sheet("Table 1")
    buffer = io.BytesIO()
    wb.save(buffer)
    out = io.BytesIO()
    with zipfile.ZipFile(buffer) as source, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as t:
        for item in source.infolist():
            if item.filename != "xl/sharedStrings.xml":
                t.writestr(item, source.read(item))
        t.writestr("xl/sharedStrings.xml", b" " * (XLSX_MAX_PART_BYTES + 1))
    with pytest.raises(TooLarge, match="sharedStrings"):
        client._parse_workbook(out.getvalue())


async def test_malformed_sitemap_raises_upstream_error(httpx_mock):
    httpx_mock.add_response(url=constants.SITEMAP_URL, text="<sitemapindex><sitemap>")
    with pytest.raises(UpstreamError, match="is not valid XML"):
        await client._pairing()
    # A child sitemap that fails is reported the same way, in French here.
    httpx_mock.add_response(url=constants.SITEMAP_URL, text=_SITEMAP_INDEX)
    httpx_mock.add_response(url=f"{constants.SITEMAP_URL}?page=1", text="<urlset>")
    with pytest.raises(UpstreamError, match="le plan du site"):
        await client._pairing("fr")


async def test_place_and_filters_match_without_accents(httpx_mock):
    """place="Quebec" matched no row where the table writes Québec, with no hint why."""
    rows = [
        ["Province/territory", "Québec", "2025–2026", 9.9],
        ["Facility", "Montréal", "2025–2026", 8.8],
        ["Province/territory", "Ontario", "2025–2026", 11.0],
    ]
    httpx_mock.add_response(url=_EN_PAGE_URL, text=_page(_EN_FILE, "30-Day Stroke"))
    httpx_mock.add_response(url=_EN_FILE, content=_workbook(_HEADER, rows))
    for place, published in (("Quebec", "Québec"), ("MONTREAL", "Montréal"), ("Québec", "Québec")):
        data = await client.get_indicator_data(_SLUG, place=place)
        assert [r["Place or organization"] for r in data.rows] == [published]
    exact = await client.get_indicator_data(_SLUG, filters={"Place or organization": "quebec"})
    assert exact.matching_rows == 1
