"""Tests on rows trimmed from the live IRCC files (2026-09-25)."""

from __future__ import annotations

import copy
import io
import threading
from collections.abc import Sequence
from pathlib import Path

import httpx
import openpyxl
import pytest

from maplestats_mcp.modules.ircc.monthly import client, constants
from maplestats_mcp.shared import cache as cache_module
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError

_HERE = Path(__file__).parent
_PR = (_HERE / "pr_pt_immcat.tsv").read_bytes()
_PR_URL = constants.FILE_PREFIX + "ODP-PR-PT_IMMCAT.csv"
_CATALOGUE = {
    "success": True,
    "result": {
        "count": 2,
        "results": [
            {
                "id": "f7e5498e",
                "title": "Permanent Residents – Monthly IRCC Updates",
                "title_translated": {
                    "en": "Permanent Residents – Monthly IRCC Updates",
                    "fr": "Résidents permanents – Mises à jour mensuelles d’IRCC",
                },
                "resources": [
                    {
                        "format": "CSV",
                        "url": _PR_URL,
                        "name": "[rounded - not for calculations]  Canada - PR by province",
                        "name_translated": {"fr": "[arrondi] Canada - RP par province"},
                    },
                    {"format": "XLSX", "url": constants.FILE_PREFIX + "EN_ODP-PR.xlsx"},
                ],
            },
            {
                "id": "01c85d28",
                "title": "(ARCHIVED) Syrian Refugees – Monthly IRCC Updates",
                "resources": [
                    {"format": "CSV", "url": constants.FILE_PREFIX + "ODP-Syrian.csv", "name": "x"}
                ],
            },
        ],
    },
}


_READ_PUBLISHED = client._published_totals


@pytest.fixture(autouse=True)
def no_published_totals(monkeypatch):
    """Most tests are about the CSV rows; those on the published totals restore the reader."""

    async def none():
        return {}

    monkeypatch.setattr(client, "_published_totals", none)


@pytest.fixture
def catalogue(httpx_mock):
    httpx_mock.add_response(
        url=f"{constants.CKAN_SEARCH_URL}?q=title%3A%22Monthly+IRCC+Updates%22&rows=50",
        json=_CATALOGUE,
        is_reusable=True,
    )


@pytest.fixture
def live(httpx_mock, catalogue):
    httpx_mock.add_response(url=_PR_URL, content=_PR, is_reusable=True)


def test_parse_long_table():
    parsed = client.parse_table(_PR)
    assert [d.key for d in parsed.dimensions] == [
        "province_territory",
        "immigration_category_main_category",
    ]
    assert parsed.periods == ["month", "quarter", "year"]
    assert parsed.rows[0].value == 1205 and parsed.rows[0].month == 7
    assert parsed.rows[2].value is None  # '--'
    assert parsed.dimensions[0].fr["Quebec"] == "Québec"


def test_parse_value_column_before_dimensions_and_unpaired_column():
    parsed = client.parse_table((_HERE / "dli.tsv").read_bytes())
    assert [d.key for d in parsed.dimensions] == [
        "dli_province_territory",
        "designated_learning_instituion",
    ]
    assert parsed.dimensions[1].column_fr is None
    assert [r.value for r in parsed.rows] == [10070, None]


def test_parse_comma_file_ignores_copy_columns():
    parsed = client.parse_table((_HERE / "copies.csv").read_bytes())
    assert [d.key for d in parsed.dimensions] == ["age"]
    assert parsed.rows[0].value == 20


def test_lumped_english_label_keeps_rows_and_falls_back_in_french():
    body = (
        b"EN_CENSUS_METROPOLITAN_AREA\tFR_REGION\tTOTAL\n"
        b"Other - Ontario\tWeak metropolitan influenced zone (Ontario)\t5200\n"
        b"Other - Ontario\tModerate metropolitan influenced zone (Ontario)\t4185\n"
    )
    parsed = client.parse_table(body)
    assert [r.value for r in parsed.rows] == [5200, 4185]
    assert parsed.dimensions[0].fr["Other - Ontario"] == "Other - Ontario"


def test_headerless_file_is_reported():
    with pytest.raises(UpstreamError, match="header"):
        client.parse_table((_HERE / "headerless.tsv").read_bytes())


async def test_catalogue_strips_brackets_and_hides_archived(catalogue):
    result = await client.list_tables()
    assert [t.table_id for t in result.tables] == ["ODP-PR-PT_IMMCAT"]
    assert result.tables[0].title == "Canada - PR by province"
    assert result.total_tables == 2
    everything = await client.list_tables(include_archived=True, lang="fr")
    assert everything.tables[-1].archived
    assert everything.tables[0].dataset.startswith("Résidents permanents")


async def test_describe(live):
    result = await client.describe_table("odp-pr-pt_immcat.csv")
    assert result.first_period == "2025-12" and result.last_period == "2026-07"
    assert result.suppressed_cells == 2
    assert result.dimensions[0].values == ["Alberta", "Quebec"]


async def test_query_rows_are_chronological_and_keep_latest(live):
    result = await client.query_table("ODP-PR-PT_IMMCAT", limit=2)
    assert [r.period for r in result.rows] == ["2026-07", "2026-07"]
    assert result.total_matched == 7


async def test_query_filters_in_french_and_totals_by_year(live):
    result = await client.query_table(
        "ODP-PR-PT_IMMCAT",
        {"province_territory": "Québec"},
        period="year",
        group_by=[],
        lang="fr",
    )
    assert result.applied_filters == {"EN_PROVINCE_TERRITORY": "Quebec"}
    by_year = {r.period: (r.value, r.suppressed_cells) for r in result.rows}
    assert by_year == {"2025": (None, 1), "2026": (900, 1)}


async def test_query_group_and_rank(live):
    result = await client.query_table(
        "ODP-PR-PT_IMMCAT",
        year_from=2026,
        period="quarter",
        group_by=["province_territory"],
        sort="value_desc",
    )
    top = result.rows[0]
    assert (top.period, top.dimensions, top.value, top.cells) == (
        "2026-Q3",
        {"province_territory": "Alberta"},
        1615,
        2,
    )


async def test_bad_inputs(live):
    with pytest.raises(NotFound):
        await client.query_table("ODP-NOPE")
    with pytest.raises(InvalidInput, match="unknown dimension"):
        await client.query_table("ODP-PR-PT_IMMCAT", {"region": "x"})
    with pytest.raises(InvalidInput, match="no value"):
        await client.query_table("ODP-PR-PT_IMMCAT", {"province_territory": "Atlantis"})


async def test_french_errors(live):
    with pytest.raises(NotFound, match="Aucune correspondance trouvée : ircc_monthly : aucun"):
        await client.query_table("ODP-NOPE", lang="fr")
    with pytest.raises(InvalidInput, match="dimension inconnue"):
        await client.query_table("ODP-PR-PT_IMMCAT", {"region": "x"}, lang="fr")
    with pytest.raises(InvalidInput, match="n'a pas de valeur"):
        await client.query_table("ODP-PR-PT_IMMCAT", {"province_territory": "Atlantis"}, lang="fr")
    with pytest.raises(InvalidInput, match="Entrée invalide.*limit doit être"):
        await client.query_table("ODP-PR-PT_IMMCAT", limit=0, lang="fr")
    with pytest.raises(InvalidInput, match="est postérieur à year_to"):
        await client.query_table("ODP-PR-PT_IMMCAT", year_from=2026, year_to=2020, lang="fr")


def test_french_headerless_file_is_reported():
    with pytest.raises(UpstreamError, match="sans ligne d'en-tête"):
        client.parse_table((_HERE / "headerless.tsv").read_bytes(), lang="fr")


async def test_french_note_and_provenance(live):
    result = await client.query_table("ODP-PR-PT_IMMCAT", limit=2, lang="fr")
    assert result.note.startswith("IRCC arrondit")
    assert "(supprimés) ;" in result.note
    assert result.provenance.limits == result.note
    assert result.provenance.freshness is not None
    assert result.provenance.freshness.startswith("mensuelle ; IRCC ajoute")
    catalogue = await client.list_tables(lang="fr")
    assert catalogue.provenance.coverage == "jeux de données archivés exclus"
    assert catalogue.provenance.freshness == "IRCC met à jour les fichiers chaque mois"


async def test_english_note_and_provenance_unchanged(live):
    # limit=3 keeps all of 2026-07's rows; limit=2 would cut through that period, which the
    # note now says (see test_limit_cutting_the_earliest_period_is_said).
    result = await client.query_table("ODP-PR-PT_IMMCAT", limit=3)
    assert result.note == constants.ROUNDING_NOTE
    assert result.provenance.freshness == (
        "monthly; IRCC adds the latest month and may revise earlier ones"
    )


class _CountingStream(httpx.AsyncByteStream):
    """A body with no Content-Length that counts the chunks the client pulled."""

    def __init__(self, chunks: int, size: int) -> None:
        self.chunks, self.size, self.pulled = chunks, size, 0

    async def __aiter__(self):
        for _ in range(self.chunks):
            self.pulled += 1
            yield b"x" * self.size


async def test_oversized_table_stops_at_the_cap_instead_of_loading_it(
    httpx_mock, catalogue, monkeypatch
):
    monkeypatch.setattr(constants, "MAX_FILE_BYTES", 1_000)
    body = _CountingStream(chunks=50, size=500)
    httpx_mock.add_response(url=_PR_URL, stream=body)
    with pytest.raises(UpstreamError, match="larger than 1,000 bytes"):
        await client.describe_table("ODP-PR-PT_IMMCAT")
    assert body.pulled <= 3


_ODD_TOTALS = (
    b"EN_YEAR\tEN_QUARTER\tEN_MONTH\tEN_PROVINCE_TERRITORY\tTOTAL\n"
    b"2026\tQ3\tJul\tAlberta\t1,205\n"
    b"2026\tQ3\tJul\tQuebec\t<5\n"
    b"2026\tQ3\tJul\tOntario\tn/a\n"
    b"2026\tQ3\tJul\tManitoba\t--\n"
)


def test_an_unreadable_total_cell_is_unknown_not_a_failed_table():
    parsed = client.parse_table(_ODD_TOTALS)
    assert [r.value for r in parsed.rows] == [1205, None, None, None]
    # "--" is IRCC's own suppression mark; "<5" and "n/a" are the odd ones.
    assert parsed.unreadable_cells == 2 and parsed.unreadable_example == "<5"


async def test_unreadable_cells_are_reported_in_the_note(httpx_mock, catalogue):
    httpx_mock.add_response(url=_PR_URL, content=_ODD_TOTALS, is_reusable=True)
    described = await client.describe_table("ODP-PR-PT_IMMCAT")
    assert described.suppressed_cells == 1 and described.unreadable_cells == 2
    assert "2 TOTAL cells were not counts" in described.note and "'<5'" in described.note
    queried = await client.query_table("ODP-PR-PT_IMMCAT", lang="fr")
    assert "2 cellules TOTAL n'étaient pas des nombres" in queried.note


# ------------------------------------------------- incomplete periods, odd period cells, limit

_MONTH_ABBR = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _monthly_tsv(*spans: tuple[int, int, int]) -> bytes:
    """One Alberta row of 100 for each month of every (year, first_month, last_month) span."""
    lines = ["EN_YEAR\tEN_QUARTER\tEN_MONTH\tEN_PROVINCE_TERRITORY\tTOTAL"]
    for year, first, last in spans:
        for month in range(first, last + 1):
            quarter = (month - 1) // 3 + 1
            lines.append(f"{year}\tQ{quarter}\t{_MONTH_ABBR[month - 1]}\tAlberta\t100")
    return ("\n".join(lines) + "\n").encode()


async def test_partial_latest_year_is_flagged_and_the_figures_stay(httpx_mock, catalogue):
    # The year sums the months published so far, so 2026 (Jan-Jul) looked like a sharp
    # drop next to 2025 with nothing saying why. The sums themselves must not change.
    httpx_mock.add_response(url=_PR_URL, content=_monthly_tsv((2025, 1, 12), (2026, 1, 7)))
    result = await client.query_table("ODP-PR-PT_IMMCAT", period="year", group_by=[])
    assert {r.period: r.value for r in result.rows} == {"2025": 1200, "2026": 700}
    assert "2026 has rows for 7 of 12 months (Jan to Jul)" in result.note
    assert "2025 has" not in result.note
    assert "2026 has rows for 7 of 12 months" in (result.provenance.limits or "")


async def test_partial_periods_are_flagged_in_french_and_by_quarter(httpx_mock, catalogue):
    httpx_mock.add_response(url=_PR_URL, content=_monthly_tsv((2024, 10, 12), (2025, 1, 12)))
    first = await client.query_table("ODP-PR-PT_IMMCAT", period="year", group_by=[], lang="fr")
    # The first year of the table starts in October, which is also a partial period.
    assert "2024 a des lignes pour 3 mois sur 12 (oct. à déc.)" in first.note
    assert "2025 a des lignes" not in first.note

    httpx_mock.add_response(url=_PR_URL, content=_monthly_tsv((2026, 1, 7)))
    cache_module._caches.clear()
    quarters = await client.query_table("ODP-PR-PT_IMMCAT", period="quarter", group_by=[])
    assert [(r.period, r.value) for r in quarters.rows] == [
        ("2026-Q1", 300),
        ("2026-Q2", 300),
        ("2026-Q3", 100),
    ]
    assert "2026-Q3 has rows for 1 of 3 months (Jul)" in quarters.note
    assert "2026-Q1" not in quarters.note


async def test_complete_periods_and_the_finest_grain_add_no_note(httpx_mock, catalogue):
    httpx_mock.add_response(url=_PR_URL, content=_monthly_tsv((2025, 1, 12), (2026, 1, 7)))
    by_month = await client.query_table("ODP-PR-PT_IMMCAT")
    assert by_month.note == constants.ROUNDING_NOTE
    full_years = await client.query_table("ODP-PR-PT_IMMCAT", period="year", year_to=2025)
    assert full_years.note == constants.ROUNDING_NOTE


async def test_year_of_a_quarterly_table_is_flagged_by_quarters(httpx_mock, catalogue):
    body = (
        b"EN_YEAR\tEN_QUARTER\tEN_PROVINCE_TERRITORY\tTOTAL\n"
        b"2025\tQ1\tAlberta\t10\n2025\tQ2\tAlberta\t10\n2025\tQ3\tAlberta\t10\n"
        b"2025\tQ4\tAlberta\t10\n2026\tQ1\tAlberta\t10\n2026\tQ2\tAlberta\t10\n"
    )
    httpx_mock.add_response(url=_PR_URL, content=body)
    result = await client.query_table("ODP-PR-PT_IMMCAT", period="year", group_by=[])
    assert "2026 has rows for 2 of 4 quarters (Q1 to Q2)" in result.note


def test_month_and_quarter_cells_in_other_spellings_are_read():
    months = ["January", "Février", "Sept.", "août", "juil.", "mai", "7", "Dec"]
    quarters = ["Q1 2024", "T2", "q3", "Quarter 4", "2024-Q1", "Q1", "Q2", "Q3"]
    body = "EN_YEAR\tEN_QUARTER\tEN_MONTH\tTOTAL\n" + "".join(
        f"2024\t{q}\t{m}\t5\n" for q, m in zip(quarters, months, strict=True)
    )
    parsed = client.parse_table(body.encode())
    assert [r.month for r in parsed.rows] == [1, 2, 9, 8, 7, 5, 7, 12]
    assert [r.quarter for r in parsed.rows] == [1, 2, 3, 4, 1, 1, 2, 3]
    assert all(not r.unread_time for r in parsed.rows)

    quarter_only = "EN_YEAR\tEN_QUARTER\tTOTAL\n" + "".join(
        f"2024\t{q}\t5\n" for q in ("Q1 2024", "T2", "q3", "Quarter 4", "2024-Q1")
    )
    assert [r.quarter for r in client.parse_table(quarter_only.encode()).rows] == [1, 2, 3, 4, 1]


def test_a_quarter_written_right_after_the_year_is_read():
    # "2024Q1" fell into the unread-period row because a digit before the Q was refused;
    # a letter before it still is ("Dept2" is not a T2).
    for text, quarter in (("2024Q1", 1), ("2024q3", 3), ("2025T2", 2), ("2024Quarter 4", 4)):
        assert client._quarter_of(text) == quarter, text
    assert client._quarter_of("Dept2") is None
    assert client._quarter_of("Q12") is None
    assert client._quarter_of("Q1 2024") == 1


async def test_unreadable_periods_are_counted_not_pooled_silently(httpx_mock, catalogue):
    body = (
        b"EN_YEAR\tEN_QUARTER\tEN_MONTH\tEN_PROVINCE_TERRITORY\tTOTAL\n"
        b"2026\tQ1\tJan\tAlberta\t100\n"
        b"2026\tQ1\tSmarch\tAlberta\t40\n"
        b"2026\tQ1\tFlop\tAlberta\t60\n"
    )
    httpx_mock.add_response(url=_PR_URL, content=body, is_reusable=True)
    result = await client.query_table("ODP-PR-PT_IMMCAT", group_by=[])
    # The pooled row stays (figures unchanged), and the note says what it holds.
    assert {r.period: r.value for r in result.rows} == {None: 100, "2026-01": 100}
    assert "2 matched rows have no readable period (for example 'Smarch')" in result.note
    french = await client.query_table("ODP-PR-PT_IMMCAT", group_by=[], lang="fr")
    assert "2 lignes retenues n'ont pas de période lisible (par exemple 'Smarch')" in french.note
    # Rows a filter drops are not counted.
    other = await client.query_table(
        "ODP-PR-PT_IMMCAT", {"province_territory": "Alberta"}, year_from=2027, group_by=[]
    )
    assert "no readable period" not in other.note


async def test_limit_cutting_the_earliest_period_is_said(live):
    # 2026-07 has 3 rows, 2026-06 has 2 and 2025-12 has 2; limit=4 keeps one of 2026-06's.
    cut = await client.query_table("ODP-PR-PT_IMMCAT", limit=4)
    assert [r.period for r in cut.rows] == ["2026-06", "2026-07", "2026-07", "2026-07"]
    assert "earliest period shown, 2026-06, lists 1 of its 2 rows" in cut.note
    assert "limit" in cut.note
    whole = await client.query_table("ODP-PR-PT_IMMCAT", limit=5)
    assert "earliest period shown" not in whole.note
    ranked = await client.query_table("ODP-PR-PT_IMMCAT", limit=4, sort="value_desc")
    assert "earliest period shown" not in ranked.note


# ------------------------------------------------- round 2: unread cells beside readable ones


async def test_unread_period_rows_are_one_per_dimension_combination(httpx_mock, catalogue):
    # Every dimension combination gets its own period=None row, so the note must not say
    # the rows are "summed into one row".
    body = (
        b"EN_YEAR\tEN_QUARTER\tEN_MONTH\tEN_PROVINCE_TERRITORY\tTOTAL\n"
        b"2026\tQ1\tJan\tAlberta\t100\n"
        b"2026\tQ1\tSmarch\tAlberta\t40\n"
        b"2026\tQ1\tSmarch\tQuebec\t60\n"
    )
    httpx_mock.add_response(url=_PR_URL, content=body, is_reusable=True)
    result = await client.query_table("ODP-PR-PT_IMMCAT")
    assert [r.period for r in result.rows].count(None) == 2
    assert "they are summed into rows whose period is null" in result.note
    assert "one row whose period" not in result.note
    french = await client.query_table("ODP-PR-PT_IMMCAT", lang="fr")
    assert "dans des lignes dont la période est nulle" in french.note


async def test_unread_month_beside_a_readable_quarter_is_counted_in_a_coarser_period(
    httpx_mock, catalogue
):
    # "Total" is no month, but the row's year and quarter are readable, so it was summed
    # into 2025 (value 10) while the partial note said "1 of 12 months" and nothing counted it.
    body = (
        b"EN_YEAR\tEN_QUARTER\tEN_MONTH\tEN_PROVINCE_TERRITORY\tTOTAL\n"
        b"2025\tQ1\tJanuary\tAlberta\t5\n"
        b"2025\tQ1\tTotal\tAlberta\t5\n"
    )
    httpx_mock.add_response(url=_PR_URL, content=body, is_reusable=True)
    result = await client.query_table("ODP-PR-PT_IMMCAT", period="year", group_by=[])
    assert [(r.period, r.value) for r in result.rows] == [("2025", 10)]
    assert "2025 has rows for 1 of 12 months (Jan)" in result.note
    assert "1 matched row has a month or quarter cell that cannot be read" in result.note
    assert "'Total'" in result.note
    quarter = await client.query_table("ODP-PR-PT_IMMCAT", period="quarter", group_by=[])
    assert "1 matched row has a month or quarter cell that cannot be read" in quarter.note
    french = await client.query_table("ODP-PR-PT_IMMCAT", period="year", group_by=[], lang="fr")
    assert "1 ligne retenue a une cellule de mois ou de trimestre illisible" in french.note
    # At the month grain such a row has no period and is counted by the other note.
    monthly = await client.query_table("ODP-PR-PT_IMMCAT")
    assert "no readable period" in monthly.note
    assert "month or quarter cell" not in monthly.note


def test_quarter_cells_are_read_only_when_the_whole_cell_is_a_quarter():
    # A subtotal-style cell such as "Q1 Total" was read as Q1 because the search found "q1".
    for text, quarter in (
        ("Q1", 1),
        ("Q1 2024", 1),
        ("2024-Q1", 1),
        ("2024Q1", 1),
        ("T2", 2),
        ("Quarter 3", 3),
        ("Trimestre 4", 4),
        ("2025 T2", 2),
        ("q3 - 2024", 3),
    ):
        assert client._quarter_of(text) == quarter, text
    for text in ("Q1 Total", "Total Q1", "T2 subtotal", "Q1 and Q2", "Q12", "Dept2", ""):
        assert client._quarter_of(text) is None, text


async def test_a_quarter_subtotal_cell_is_not_added_to_the_quarter(httpx_mock, catalogue):
    body = (
        b"EN_YEAR\tEN_QUARTER\tEN_PROVINCE_TERRITORY\tTOTAL\n"
        b"2025\tQ1\tAlberta\t10\n"
        b"2025\tQ1 Total\tAlberta\t10\n"
    )
    httpx_mock.add_response(url=_PR_URL, content=body, is_reusable=True)
    result = await client.query_table("ODP-PR-PT_IMMCAT", period="quarter", group_by=[])
    assert {r.period: r.value for r in result.rows} == {"2025-Q1": 10, None: 10}


async def test_many_partial_periods_list_the_newest_first_and_always_include_it(
    httpx_mock, catalogue
):
    # Eight partial years: the list kept the earliest five and cut the latest, the ones a
    # reader asks about.
    spans = tuple((year, 1, 6) for year in range(2015, 2023))
    httpx_mock.add_response(url=_PR_URL, content=_monthly_tsv(*spans), is_reusable=True)
    result = await client.query_table("ODP-PR-PT_IMMCAT", period="year", group_by=[])
    note = result.note
    assert note.index("2022 has rows for 6 of 12 months") < note.index("2021 has rows for")
    assert "2018 has rows for" in note and "2017 has rows for" not in note
    assert "3 earlier periods not listed" in note
    french = await client.query_table("ODP-PR-PT_IMMCAT", period="year", group_by=[], lang="fr")
    assert "3 périodes antérieures non listées" in french.note
    assert "2022 a des lignes pour 6 mois sur 12 (janv. à juin)" in french.note


async def test_partial_note_does_not_claim_the_months_are_missing(httpx_mock, catalogue):
    httpx_mock.add_response(url=_PR_URL, content=_monthly_tsv((2025, 1, 12), (2026, 1, 7)))
    result = await client.query_table("ODP-PR-PT_IMMCAT", period="year", group_by=[])
    # A month with no rows may be a true zero the publisher leaves out.
    assert "unless IRCC omits months with no counts" in result.note
    assert "missing" not in result.note


# --- permits held on December 31 (XLSX, one file per language) ----------------
# Laid out as the live files of 2026-12-25; the study-permit figures are theirs.


def _workbook(rows: Sequence[Sequence[str | None]]) -> bytes:
    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None
    for row in rows:
        sheet.append(list(row))
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


_LEVELS_EN = _workbook(
    [
        ["Canada - Study permit holders with a valid permit on December 31st", None, None, None],
        ["", None, None, None],
        ["Province/territory and study level", None, "2023", "2024"],
        ["", "Secondary or less", "55,040", "60,135"],
        [None, "Post Secondary", "453,625", "397,765"],
        ["Ontario Total", None, "540,105", "482,100"],
        ["", "Secondary or less", "55", "--"],
        [None, "Post Secondary", "30", "30"],
        ["Yukon Total", None, "85", "35"],
        ["Province / Territory not stated", None, "10,540", "12,290"],
        ["Total", None, "1,037,165", "996,375"],
        ["Notes: values between 0 and 5 are shown as --", None, None, None],
    ]
)
_LEVELS_FR = _workbook(
    [
        ["Canada - Titulaires de permis d'études en date du 31 décembre", None, None, None],
        ["", None, None, None],
        ["Province / territoire et niveau études", None, "2023", "2024"],
        ["", "Secondaire ou moins", "  55 040", "  60 135"],
        [None, "Postsecondaire", "  453 625", "  397 765"],
        ["Ontario total", None, "  540 105", "  482 100"],
        ["", "Secondaire ou moins", "  55", "--"],
        [None, "Postsecondaire", "  30", "  30"],
        ["Yukon total", None, "  85", "  35"],
        ["Province / territoire non déclaré", None, "  10 540", "  12 290"],
        ["Total", None, "  1 037 165", "  996 375"],
    ]
)
_LEVELS = "ODP_annual-TR-Study-IS_PT_study_level_year_end"


@pytest.fixture
def year_end(httpx_mock):
    catalogue = copy.deepcopy(_CATALOGUE)
    catalogue["result"]["results"][0]["resources"] += [
        {"format": "XLSX", "url": f"{constants.FILE_PREFIX}EN_{_LEVELS}.xlsx", "name": "Dec 31"},
        {"format": "XLSX", "url": f"{constants.FILE_PREFIX}FR_{_LEVELS}.xlsx", "name": "Dec 31"},
    ]
    httpx_mock.add_response(
        url=f"{constants.CKAN_SEARCH_URL}?q=title%3A%22Monthly+IRCC+Updates%22&rows=50",
        json=catalogue,
    )
    for prefix, body in (("EN", _LEVELS_EN), ("FR", _LEVELS_FR)):
        httpx_mock.add_response(
            url=f"{constants.FILE_PREFIX}{prefix}_{_LEVELS}.xlsx", content=body, is_optional=True
        )


async def test_year_end_tables_are_listed_once_and_other_workbooks_are_not(year_end):
    found = await client.list_tables("year_end")
    assert [t.table_id for t in found.tables] == [_LEVELS]
    assert (await client.list_tables()).returned_count == 2


async def test_year_end_total_is_the_published_one_not_a_sum(year_end):
    result = await client.query_table(_LEVELS, {"province_territory": "Ontario"}, group_by=[])
    # The parts shown here add up to 508,665 for 2023.
    assert [(r.period, r.value, r.cells) for r in result.rows] == [
        ("2023", 540_105, 1),
        ("2024", 482_100, 1),
    ]
    assert "December 31" in result.note
    canada = await client.query_table(f"EN_{_LEVELS}.xlsx", year_from=2024, group_by=[])
    assert [r.value for r in canada.rows] == [996_375]


async def test_year_end_breakdown_without_a_published_total_sums_the_provinces(year_end):
    result = await client.query_table(_LEVELS, year_from=2024, group_by=["study_level"])
    assert {r.dimensions["study_level"]: (r.value, r.suppressed_cells) for r in result.rows} == {
        "Secondary or less": (60_135, 1),
        "Post Secondary": (397_795, 0),
        "Total": (996_375, 0),
    }


async def test_year_end_in_french(year_end):
    result = await client.query_table(
        _LEVELS, {"study_level": "Postsecondaire"}, year_from=2024, lang="fr"
    )
    assert [(r.dimensions["province_territory"], r.value) for r in result.rows] == [
        ("Ontario", 397_765),
        ("Yukon", 30),
    ]
    assert "31 décembre" in result.note


def test_year_end_subtotals_name_their_group():
    rows = [
        ["Province/territory and program", None, None, None, "2023", "2024"],
        ["", "", "", "NAFTA", "90", "0"],
        [None, None, None, "CUSMA", "0", "25"],
        [None, None, "Canada-International", None, "90", "25"],
        [None, None, "Other Agreements", None, "5", "0"],
        [None, "Agreements", None, None, "95", "25"],
        [None, "", "Vulnerable workers", None, "0", "15"],
        [None, "Vulnerable workers", None, None, "0", "15"],
        ["Nunavut Total", None, None, None, "95", "40"],
    ]
    parsed = client.parse_year_end(_workbook(rows), _workbook(rows))
    assert [r.labels[1] for r in parsed.rows if r.year == 2024] == [
        "Agreements > Canada-International > NAFTA",
        "Agreements > Canada-International > CUSMA",
        "Agreements > Canada-International",
        "Agreements > Other Agreements",
        "Agreements",
        "Vulnerable workers > Vulnerable workers",
        "Vulnerable workers",
        "Total",
    ]
    assert {r.labels[0] for r in parsed.rows} == {"Nunavut"}


def test_year_end_country_names_are_paired_by_counts_not_by_position():
    head = ["2023", "2024"]
    english = [
        ["Country of Citizenship", *head],
        ["Albania", "745", "810"],
        ["Andorra", "0", "0"],
        ["Aruba", "0", "0"],
        ["Germany", "2,000", "1,995"],
        ["South Africa", "1,465", "1,390"],
        ["Total unique persons", "4,210", "4,195"],
    ]
    french = [
        ["Pays de citoyenneté", *head],
        ["Afrique du Sud", "  1 465", "  1 390"],
        ["Albanie", "  745", "  810"],
        ["Allemagne", "  2 000", "  1 995"],
        ["Andorre", "0", "0"],
        ["Aruba", "0", "0"],
        ["Total", "  4 210", "  4 195"],
    ]
    parsed = client.parse_year_end(_workbook(english), _workbook(french))
    names = parsed.dimensions[0].fr
    assert names["South Africa"] == "Afrique du Sud" and names["Germany"] == "Allemagne"
    # Two rows of zeros cannot be told apart, so they keep their English names.
    assert "Andorra" not in names and "Aruba" not in names


def test_year_end_workbook_with_another_layout_is_reported():
    odd = _workbook([["Something", "else"], ["a", "1"]])
    with pytest.raises(UpstreamError, match="not laid out as expected"):
        client.parse_year_end(odd, odd)


async def test_tables_are_read_and_summed_off_the_event_loop(live, monkeypatch):
    # On the event loop, one query of a 177,700-row table held up every other request
    # for about 4 s (2026-12-25).
    threads: list[str] = []

    def spy(name):
        real = getattr(client, name)

        def called(*args, **kwargs):
            threads.append(threading.current_thread().name)
            return real(*args, **kwargs)

        monkeypatch.setattr(client, name, called)

    for name in ("parse_table", "_describe", "_query"):
        spy(name)
    await client.describe_table("ODP-PR-PT_IMMCAT")
    await client.query_table("ODP-PR-PT_IMMCAT", limit=2)
    assert len(threads) == 3
    assert all(name.startswith("maple-parse") for name in threads)


# Laid out as EN_ODP-PR-Gender.xlsx on 2026-12-26: the year stands over its first month,
# and '2015 Total' in the quarter row.
_PUBLISHED = _workbook(
    [
        ["Canada - Admissions of Permanent Residents by Province/Territory and Gender"],
        [""],
        ["Province/Territory and Gender", None, "2015", None, None, None, None, "2016"],
        [None, None, "Q1", None, None, None, "2015 Total", "Q1"],
        [None, None, "Jan", "Feb", "Mar", "Q1 Total", None, "Jan"],
        ["", "Female", "1,000", "1,300", "1,200", "3,500", "3,500", "9"],
        ["Alberta Total", None, "1,900", "2,645", "2,500", "7,045", "7,045", "--"],
        ["Quebec - Total", None, "2,090", "2,920", "3,000", "8,010", "8,010", "15"],
        ["Total", None, "12,910", "16,440", "21,770", "51,120", "51,120", "20"],
        ["Source: IRCC, October 31, 2026"],
    ]
)


def test_published_totals_are_read_by_place_and_period():
    totals = client.parse_published_totals(_PUBLISHED)
    assert totals[("Alberta", "2015")] == 7045
    assert totals[("Quebec", "2015-Q1")] == 8010
    assert totals[("Canada", "2015-02")] == 16440
    assert totals[("Alberta", "2016-01")] is None
    assert {place for place, _ in totals} == {"Alberta", "Quebec", "Canada"}


def test_a_published_workbook_with_another_layout_gives_no_totals():
    assert client.parse_published_totals(_workbook([["Title"], ["Alberta Total", "5"]])) == {}


async def test_a_permanent_resident_answer_carries_ircc_own_totals(
    httpx_mock, catalogue, monkeypatch
):
    """Summed from the CSV, Alberta in 2025 was 51,515 against IRCC's 51,620 (2026-12-26)."""
    monkeypatch.setattr(client, "_published_totals", _READ_PUBLISHED)
    header = "EN_YEAR\tEN_QUARTER\tEN_MONTH\tEN_PROVINCE_TERRITORY\tFR_PROVINCE_TERRITOIRE\tTOTAL\n"
    rows = "2015\tQ1\tJan\tAlberta\tAlberta\t1,890\n2015\tQ1\tJan\tQuebec\tQuébec\t2,080\n"
    httpx_mock.add_response(url=_PR_URL, content=(header + rows).encode(), is_reusable=True)
    httpx_mock.add_response(url=constants.PUBLISHED_TOTALS_URL, content=_PUBLISHED)
    one = await client.query_table(
        "ODP-PR-PT_IMMCAT", {"province_territory": "Alberta"}, period="year", group_by=[]
    )
    assert [(t.period, t.place, t.value) for t in one.published_totals] == [
        ("2015", "Alberta", 7045)
    ]
    assert one.published_totals_url == constants.PUBLISHED_TOTALS_URL
    assert "published total minus the parts" in one.note
    each = await client.query_table("ODP-PR-PT_IMMCAT", period="month", lang="fr")
    assert [(t.place, t.value) for t in each.published_totals] == [
        ("Canada", 12910),
        ("Alberta", 1900),
        ("Québec", 2090),
    ]
    assert "total publié moins les parties" in each.note


async def test_rows_are_still_given_when_the_published_totals_cannot_be_read(live, monkeypatch):
    async def down():
        raise UpstreamError("down")

    monkeypatch.setattr(client, "_published_totals", down)
    result = await client.query_table("ODP-PR-PT_IMMCAT", period="year", group_by=[])
    assert result.rows
    assert result.published_totals == []
    assert "could not be read" in result.note
