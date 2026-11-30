"""Tests for irb/client.py on fixtures cut from the live pages and files of 2026-11-28.

The quirks they hold: suppressed values ("--"), a stray "v" (Mozambique 2013), a row
with a missing cell (Morocco 2020), French numbers with runs of spaces, year-to-date
tables, country spellings that change between years, Windows-1252 CSVs with quoted
thousands, and an HTTP 200 page that is not the table.
"""

from __future__ import annotations

import inspect
import json
import re
from pathlib import Path

import pytest

from maplestats_mcp.modules import irb
from maplestats_mcp.modules.ckan import files as ckan_files
from maplestats_mcp.modules.ckan.constants import PORTALS
from maplestats_mcp.modules.irb import client, constants, schemas
from maplestats_mcp.modules.irb.tools import irb_get_rpd_outcomes, irb_list_quarters
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.rate_limiter import TokenBucket, get_limiter

FIXTURES = Path(__file__).parent / "fixtures"
INDEX = constants.INDEX_URL_EN
PACKAGE = re.compile(r"https://open\.canada\.ca/data/api/3/action/package_show\?.*")
CSV_EN = re.compile(r"https://open\.canada\.ca/data/dataset/.*/qr7-rpd-open-data-2026-q3-eng\.csv")
CSV_FR = re.compile(r"https://open\.canada\.ca/data/dataset/.*/qr7-rpd-open-data-2026-q3-fra\.csv")
BLOB = re.compile(r"https://opencanada\.blob\.core\.windows\.net/.*")
SUPPRESSION_URL = {"en": constants.SUPPRESSION_URL_EN, "fr": constants.SUPPRESSION_URL_FR}
OUTAGE = "<html><head><title>Service unavailable</title></head><body>Maintenance</body></html>"


def _text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def _plain(text: str) -> str:
    """French typography's no-break spaces as plain ones, so a phrase can be searched for."""
    return text.replace("\u00a0", " ").replace("\u202f", " ")


def _page(httpx_mock, year: int, lang: str = "en", fixture: str | None = None) -> None:
    template = constants.PAGE_URL_EN if lang == "en" else constants.PAGE_URL_FR
    httpx_mock.add_response(
        url=template.format(year=year),
        text=_text(fixture or f"claims_{year}_{lang}.html"),
        headers={"Content-Type": "text/html; charset=utf-8"},
    )


def _index(httpx_mock, lang: str = "en") -> None:
    url = INDEX if lang == "en" else constants.INDEX_URL_FR
    text = _text("index_en.html")
    if lang == "fr":
        text = text.replace("RPDStat", "SPRStat")
    httpx_mock.add_response(url=url, text=text)


def _package(httpx_mock) -> None:
    httpx_mock.add_response(url=PACKAGE, json=json.loads(_text("package_show.json")))


async def test_default_is_the_total_row_of_the_latest_year_named_as_partial(httpx_mock):
    _index(httpx_mock)
    _page(httpx_mock, 2026)
    result = await irb_get_rpd_outcomes()
    assert [r.country for r in result.rows] == ["Total"]
    row = result.rows[0]
    assert (row.referred, row.accepted, row.finalized_total, row.pending) == (
        34905,
        30578,
        82358,
        251880,
    )
    assert row.acceptance_rate_pct == 37.1  # 30,578 / 82,358
    year = result.years[0]
    assert year.partial_year and year.through_quarter == 3
    assert year.period == "January to September 2026" and year.pending_as_of == "2026-09-30"
    assert result.totals is not None
    assert (
        result.totals.covers.startswith("2026 Q1 to 2026 Q3") and "partial" in result.totals.covers
    )
    assert result.totals.partial_years == [2026]
    assert any("partial year" in note for note in result.notes)
    assert "accepted ÷ finalized_total" in result.acceptance_rate_formula
    assert result.provenance.commercial_use == "not_allowed"
    assert result.provenance.as_of is not None and result.provenance.as_of.year == 2026


async def test_suppressed_values_stay_markers_and_block_the_sum(httpx_mock):
    _index(httpx_mock)
    _page(httpx_mock, 2025)
    _page(httpx_mock, 2026)
    result = await client.get_rpd_outcomes("Afghanistan", year_from=2025, year_to=2026)
    by_year = {r.year: r for r in result.rows}
    assert by_year[2026].rejected is None and by_year[2026].markers == {
        "rejected": "--",
        "abandoned": "--",
    }
    assert by_year[2026].accepted == 280 and by_year[2026].acceptance_rate_pct == 66.5
    assert by_year[2025].markers == {"abandoned": "--", "withdrawn_and_other": "--"}
    totals = result.totals
    assert totals is not None
    assert totals.accepted == 1668 and totals.finalized_total == 1900
    assert totals.rejected is None and totals.abandoned is None
    assert totals.not_summed == ["rejected", "abandoned", "withdrawn_and_other"]
    assert totals.pending == 1131 and totals.pending_as_of == "2026-09-30"
    assert totals.covers.startswith("2025 Q1 to 2026 Q3")
    assert "never as 0" in result.notes[0]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("Guinea", ["Guinea"]),
        ("guinée", ["Guinea"]),
        ("GIN", ["Guinea"]),
        ("gn", ["Guinea"]),
        ("Niger", ["Niger"]),
        ("NGA", ["Nigeria"]),
        ("COD", ["Congo, Democratic Republic of the"]),
        ("stateless", ["Stateless"]),
        ("(Blank)", ["(Blank)"]),
    ],
)
async def test_a_country_filter_matches_a_whole_label_or_a_code(httpx_mock, query, expected):
    _index(httpx_mock)
    _page(httpx_mock, 2026)
    result = await client.get_rpd_outcomes(query, year=2026)
    assert result.matched_countries == expected


async def test_part_of_a_name_is_not_found_and_gets_the_close_labels(httpx_mock):
    _index(httpx_mock)
    _page(httpx_mock, 2026)
    with pytest.raises(NotFound) as partial:
        await client.get_rpd_outcomes("Congo", year=2026)
    assert "Congo, Democratic Republic of the" in str(partial.value)
    with pytest.raises(NotFound):
        await client.get_rpd_outcomes("Atlantis", year=2026)


async def test_spellings_that_change_between_years_are_one_country(httpx_mock):
    _index(httpx_mock)
    for year in range(2013, 2027):
        fixture = {2013: "claims_2013_en.html", 2020: "claims_2020_en.html"}.get(
            year, "claims_2026_en.html" if year == 2026 else "claims_2025_en.html"
        )
        _page(httpx_mock, year, fixture=fixture)
    result = await client.get_rpd_outcomes("COD", year_from=2013)
    assert result.matched_countries == [
        "Congo, Democratic Republic of the",
        "Congo, Democratic Republic of the (Zaire)",
    ]
    assert [r.year for r in result.rows] == [2013, 2026]


async def test_a_stray_cell_and_a_short_row_are_not_numbers(httpx_mock):
    _index(httpx_mock)
    _page(httpx_mock, 2013)
    stray = await client.get_rpd_outcomes("Mozambique", year=2013)
    assert stray.rows[0].rejected is None and stray.rows[0].markers["rejected"] == "v"
    assert stray.rows[0].markers["referred"] == "--"
    _page(httpx_mock, 2020)
    short = await client.get_rpd_outcomes("Morocco", year=2020)
    row = short.rows[0]
    assert row.referred is None and row.pending is None and "row" in row.markers
    assert any("incomplete" in note for note in short.notes)
    assert short.totals is not None and short.totals.referred is None


async def test_french_page_keeps_its_own_labels_and_spaced_numbers(httpx_mock):
    _index(httpx_mock, "fr")
    _page(httpx_mock, 2026, "fr")
    result = await client.get_rpd_outcomes("Haiti", lang="fr")
    row = result.rows[0]
    assert row.country == "Haïti" and row.iso3 == "HTI"
    assert (row.referred, row.accepted, row.pending) == (3538, 3882, 26205)
    assert result.years[0].period == "janvier à septembre 2026"
    assert result.totals is not None and "année partielle" in result.totals.covers
    assert result.provenance.licence is not None and "CISR" in result.provenance.licence
    with pytest.raises(InvalidInput) as error:
        await client.get_rpd_outcomes(year=2010, lang="fr")
    assert str(error.value).startswith("Entrée invalide")


async def test_all_countries_are_cut_to_the_limit_and_say_so(httpx_mock):
    _index(httpx_mock)
    _page(httpx_mock, 2026)
    result = await client.get_rpd_outcomes("all", limit=3)
    assert result.total_matching == 9 and result.returned_count == 3 and result.truncated
    assert "Total" not in [r.country for r in result.rows]
    assert result.totals is None
    assert result.provenance.limits is not None and "3 of 9" in result.provenance.limits


async def test_a_page_that_is_not_the_table_is_an_upstream_error_and_is_not_cached(httpx_mock):
    _index(httpx_mock)
    url = constants.PAGE_URL_EN.format(year=2026)
    httpx_mock.add_response(url=url, text=OUTAGE)
    with pytest.raises(UpstreamError):
        await client.get_rpd_outcomes()
    _page(httpx_mock, 2026)
    assert (await client.get_rpd_outcomes()).rows[0].referred == 34905


async def test_http_errors_are_typed(httpx_mock):
    httpx_mock.add_response(url=INDEX, status_code=503, is_reusable=True)
    with pytest.raises(UpstreamUnavailable):
        await client.get_rpd_outcomes()


async def test_year_past_the_last_table_is_invalid_without_a_request_for_it(httpx_mock):
    _index(httpx_mock)
    with pytest.raises(InvalidInput) as error:
        await client.get_rpd_outcomes(year=2030)
    assert "between 2013 and 2026" in str(error.value)
    with pytest.raises(InvalidInput):
        await client.get_rpd_outcomes(year=2025, year_from=2024)
    with pytest.raises(InvalidInput):
        await client.get_rpd_outcomes(snapshot="2026Q1")


async def test_list_quarters_names_the_partial_year_and_the_snapshot_files(httpx_mock):
    _index(httpx_mock)
    _page(httpx_mock, 2026)
    _package(httpx_mock)
    result = await irb_list_quarters()
    assert [y.year for y in result.claims_years] == list(range(2013, 2027))
    assert not result.claims_years[-2].partial_year
    last = result.claims_years[-1]
    assert last.partial_year and last.through_quarter == 3 and last.page_modified == "2026-11-18"
    assert result.latest_snapshot == "2026Q3" and result.dataset_modified == "2026-11-15"
    # The data dictionary resource is not a snapshot file.
    assert len(result.snapshot_files) == 12
    assert {f.snapshot for f in result.snapshot_files} == {"2025Q4", "2026Q2", "2026Q3"}
    french_csv = next(
        f
        for f in result.snapshot_files
        if f.snapshot == "2026Q3" and f.format == "CSV" and f.language == "fr"
    )
    assert french_csv.datastore_active and french_csv.last_modified == "2026-11-13"
    assert french_csv.url.startswith("https://open.canada.ca/data/dataset/")
    assert any(f.revised for f in result.snapshot_files if f.snapshot == "2025Q4")
    assert result.provenance.commercial_use == "varies"


async def test_a_package_without_quarterly_files_is_not_cached(httpx_mock):
    _index(httpx_mock)
    _page(httpx_mock, 2026)
    httpx_mock.add_response(
        url=PACKAGE, json={"help": "", "success": True, "result": {"resources": None}}
    )
    with pytest.raises(UpstreamError):
        await client.list_quarters()
    _package(httpx_mock)
    assert (await client.list_quarters()).latest_snapshot == "2026Q3"


async def test_decisions_file_reads_windows_1252_thousands_and_markers(httpx_mock):
    _package(httpx_mock)
    httpx_mock.add_response(
        url=CSV_EN,
        content=(FIXTURES / "decisions_2026q3_en.csv").read_bytes(),
        headers={"Content-Type": "text/csv"},
    )
    result = await client.get_rpd_outcomes("HTI", year_from=2024, table="decisions")
    assert result.snapshot == "2026Q3"
    assert [(r.year, r.positive, r.negative, r.other) for r in result.rows] == [
        (2024, 2214, 982, 457),
        (2025, 4511, 1274, 796),
        (2026, 3882, 774, 2001),
    ]
    assert result.rows[0].acceptance_rate_pct == 60.6
    assert result.years[-1].partial_year and result.years[-1].through_quarter == 3
    assert not result.years[0].partial_year
    assert result.totals is not None and result.totals.positive == 10607
    assert result.provenance.commercial_use == "allowed"

    small = await client.get_rpd_outcomes("Guinea-Bissau", year=2026, table="decisions")
    row = small.rows[0]
    assert row.positive is None and "positive" not in row.markers  # no row in the file
    assert row.negative is None and row.markers == {"negative": "--", "other": "--"}
    assert row.acceptance_rate_pct is None
    assert small.matched_countries == ["Guinea-Bissau"]

    with pytest.raises(NotFound):
        await client.get_rpd_outcomes("Haiti", table="decisions", snapshot="2019Q4")
    with pytest.raises(InvalidInput):
        await client.get_rpd_outcomes(table="decisions")


async def test_french_decisions_file_and_a_web_page_in_place_of_the_csv(httpx_mock):
    _package(httpx_mock)
    httpx_mock.add_response(url=CSV_FR, text=OUTAGE)
    with pytest.raises(UpstreamError):
        await client.get_rpd_outcomes("Haïti", table="decisions", lang="fr")
    httpx_mock.add_response(url=CSV_FR, content=(FIXTURES / "decisions_2026q3_fr.csv").read_bytes())
    result = await client.get_rpd_outcomes("Haïti", year=2025, table="decisions", lang="fr")
    assert result.rows[0].country == "Haïti"
    assert (result.rows[0].positive, result.rows[0].negative) == (4511, 1274)


def test_parse_count_keeps_what_is_not_a_number():
    assert client.parse_count("34    905") == (34905, None)
    assert client.parse_count("107 \u200b802") == (107802, None)
    assert client.parse_count("1,921") == (1921, None)
    assert client.parse_count("--") == (None, "--")
    assert client.parse_count("-") == (None, "-")
    assert client.parse_count("0") == (0, None)


def test_docstrings_have_the_discovery_lines():
    for tool in (irb_list_quarters, irb_get_rpd_outcomes):
        doc = tool.__doc__ or ""
        assert "Use for:" in doc and "Keywords:" in doc and "Mots-clés :" in doc
        assert "ircc_" in (irb_get_rpd_outcomes.__doc__ or "")


# ---- review fixes ----


async def test_claims_tables_are_the_default_and_every_result_states_its_terms(httpx_mock):
    assert inspect.signature(irb_get_rpd_outcomes).parameters["table"].default == "claims"
    for lang in ("en", "fr"):
        _index(httpx_mock, lang)
        _page(httpx_mock, 2026, lang)
    english = await irb_get_rpd_outcomes()
    french = await irb_get_rpd_outcomes(lang="fr")
    # Only irb-cisr.gc.ca answers a default call: no CKAN lookup, no file.
    assert {r.url.host for r in httpx_mock.get_requests()} == {"www.irb-cisr.gc.ca"}
    assert english.table == french.table == "claims"
    terms_en = english.provenance.licence or ""
    assert constants.TERMS_URL_EN in terms_en and "non-commercial" in terms_en
    assert "commercial redistribution needs" in terms_en
    terms_fr = french.provenance.licence or ""
    assert constants.TERMS_URL_FR in terms_fr and "non commerciale" in terms_fr
    assert english.provenance.commercial_use == french.provenance.commercial_use == "not_allowed"


async def test_decisions_and_the_listing_state_the_licence_of_each_source(httpx_mock):
    _package(httpx_mock)
    _index(httpx_mock)
    _page(httpx_mock, 2026)
    for url, name in ((CSV_EN, "decisions_2026q3_en.csv"), (CSV_FR, "decisions_2026q3_fr.csv")):
        httpx_mock.add_response(url=url, content=(FIXTURES / name).read_bytes())
    english = await client.get_rpd_outcomes("HTI", year=2025, table="decisions")
    french = await client.get_rpd_outcomes("HTI", year=2025, table="decisions", lang="fr")
    assert "Open Government Licence - Canada" in (english.provenance.licence or "")
    assert english.provenance.commercial_use == french.provenance.commercial_use == "allowed"
    assert "Licence du gouvernement ouvert" in (french.provenance.licence or "")
    listing = (await client.list_quarters()).provenance
    # The listing spans both sources, so it names both sets of terms.
    assert "Open Government Licence - Canada" in (listing.licence or "")
    assert constants.TERMS_URL_EN in (listing.licence or "") and listing.commercial_use == "varies"


def test_the_module_description_and_the_docstrings_state_the_terms():
    assert "non-commercial" in irb.MODULE_DESCRIPTION
    assert "Open Government Licence" in irb.MODULE_DESCRIPTION
    assert "non commerciale" in irb.MODULE_DESCRIPTION_FR
    assert "Licence du gouvernement ouvert" in irb.MODULE_DESCRIPTION_FR
    for tool in (irb_list_quarters, irb_get_rpd_outcomes):
        doc = " ".join((tool.__doc__ or "").split())
        assert "non-commercial" in doc and "Open Government Licence" in doc
    assert 'table="claims"' in (irb_get_rpd_outcomes.__doc__ or "")


@pytest.mark.parametrize("lang", ["en", "fr"])
async def test_the_suppression_note_says_a_dash_is_not_always_under_20(httpx_mock, lang):
    _index(httpx_mock, lang)
    _page(httpx_mock, 2026, lang)
    note = _plain((await client.get_rpd_outcomes(year=2026, lang=lang)).notes[0])
    assert SUPPRESSION_URL[lang] in note
    assert ("20 or more" if lang == "en" else "20 ou plus") in note
    assert ("never as 0" if lang == "en" else "jamais comme 0") in note
    # The earlier wording defined the marker as a value under 20.
    assert "is a value under" not in note and "est une valeur inférieure" not in note


async def test_a_dash_can_hide_a_count_of_20_or_more_and_is_never_a_number(httpx_mock):
    _index(httpx_mock)
    _page(httpx_mock, 2026)
    rows = (await client.get_rpd_outcomes("all", year=2026)).rows
    hidden_20_or_more = []
    for row in rows:
        blanks = [name for name, marker in row.markers.items() if marker == "--"]
        # A marker is never a number, whatever the cell may hide.
        assert all(getattr(row, name) is None for name in blanks)
        parts = [row.accepted, row.rejected, row.abandoned, row.withdrawn_and_other]
        if row.finalized_total is None or not blanks or "referred" in blanks:
            continue
        # The blanks are among the four outcomes: what the shown ones leave out of the total
        # is what they hide, and two values under 20 cannot hide more than 38.
        left = row.finalized_total - sum(p for p in parts if p is not None)
        if left > (constants.SUPPRESSION_THRESHOLD - 1) * len(blanks):
            hidden_20_or_more.append(row.country)
    assert hidden_20_or_more == ["Afghanistan", "Guinea"]


def test_no_text_calls_a_dash_a_value_under_20():
    texts = {
        "module description": irb.MODULE_DESCRIPTION,
        "module description fr": irb.MODULE_DESCRIPTION_FR,
        "get docstring": irb_get_rpd_outcomes.__doc__ or "",
        "list docstring": irb_list_quarters.__doc__ or "",
        "row docstring": schemas.RpdOutcomeRow.__doc__ or "",
        "markers": schemas.RpdOutcomeRow.model_fields["markers"].description or "",
        "client docstring": client.__doc__ or "",
        "constants docstring": constants.__doc__ or "",
    }
    for name, text in texts.items():
        flat = " ".join(text.split())
        if re.search(r"under 20|inférieures? à 20", flat):
            assert "20 or more" in flat or "20 ou plus" in flat, name


async def test_positive_and_negative_decisions_are_accepted_and_rejected_and_only_other_differs(
    httpx_mock,
):
    _index(httpx_mock)
    _page(httpx_mock, 2025)
    _package(httpx_mock)
    httpx_mock.add_response(url=CSV_EN, content=(FIXTURES / "decisions_2026q3_en.csv").read_bytes())
    for country, accepted, rejected in (("Haiti", 4511, 1274), ("Afghanistan", 1388, 67)):
        claims = (await client.get_rpd_outcomes(country, year=2025)).rows[0]
        decisions = (await client.get_rpd_outcomes(country, year=2025, table="decisions")).rows[0]
        assert (claims.accepted, claims.rejected) == (accepted, rejected)
        assert (decisions.positive, decisions.negative) == (accepted, rejected)
    haiti_claims = (await client.get_rpd_outcomes("Haiti", year=2025)).rows[0]
    haiti_decisions = (await client.get_rpd_outcomes("Haiti", year=2025, table="decisions")).rows[0]
    assert haiti_claims.abandoned is not None and haiti_claims.withdrawn_and_other is not None
    assert haiti_decisions.other == 796
    assert haiti_decisions.other != haiti_claims.abandoned + haiti_claims.withdrawn_and_other


@pytest.mark.parametrize(
    ("lang", "outcomes_says", "quarters_says", "only_other"),
    [
        (
            "en",
            "Positive is the claims tables' accepted and negative is their rejected",
            "other is not",
            "Only other differs",
        ),
        (
            "fr",
            "Positive correspond aux demandes accueillies",
            "« autre » n'est pas",
            "Seule « autre » diffère",
        ),
    ],
)
async def test_the_notes_do_not_say_decisions_fail_to_reconcile_with_claims(
    httpx_mock, lang, outcomes_says, quarters_says, only_other
):
    _package(httpx_mock)
    _index(httpx_mock, lang)
    _page(httpx_mock, 2026, lang)
    httpx_mock.add_response(
        url=CSV_EN if lang == "en" else CSV_FR,
        content=(FIXTURES / f"decisions_2026q3_{lang}.csv").read_bytes(),
    )
    decisions = await client.get_rpd_outcomes("Haiti", table="decisions", lang=lang)
    outcomes_notes = [_plain(note) for note in decisions.notes]
    quarters_notes = [_plain(note) for note in (await client.list_quarters(lang)).notes]
    everything = " ".join(outcomes_notes + quarters_notes)
    assert "reconcile" not in everything and "concordent pas" not in everything
    assert any(outcomes_says in note for note in outcomes_notes)
    assert any(only_other in note for note in outcomes_notes)
    assert any(quarters_says in note for note in quarters_notes)


async def test_the_open_canada_lookup_and_download_share_the_ckan_buckets(httpx_mock, monkeypatch):
    acquired: list[TokenBucket] = []

    async def acquire(self: TokenBucket) -> None:
        acquired.append(self)

    monkeypatch.setattr(TokenBucket, "acquire", acquire)
    _package(httpx_mock)
    # The download link answers 302 to a signed blob URL, so the file takes two hops.
    httpx_mock.add_response(
        url=CSV_EN,
        status_code=302,
        headers={"Location": "https://opencanada.blob.core.windows.net/x/eng.csv?sig=1"},
    )
    httpx_mock.add_response(url=BLOB, content=(FIXTURES / "decisions_2026q3_en.csv").read_bytes())
    await client.get_rpd_outcomes("HTI", year=2025, table="decisions")
    # What ckan_read_resource paces its own lookups and downloads of this host with.
    config, files = ckan_files._buckets("federal", PORTALS["federal"])
    resolve = get_limiter(
        config.source, rate=config.rate_limit_per_second, capacity=config.rate_limit_capacity
    )
    assert client._CKAN == config
    assert acquired == [resolve, files, files]
    assert client._LIMITER not in acquired


@pytest.mark.parametrize(
    ("english", "french"),
    [
        ("Stateless", "Apatride"),
        ("Unknown", "Inconnu"),
        ("(Blank)", "(Blanc)"),
        ("England", "Angleterre"),
        ("Northern Ireland", "Irlande du Nord"),
        ("Northern Ireland", "Irelande du Nord"),
        ("UK - Brit. protected person", "R.-U. - Protégé britannique"),
        ("Nevis", "Île Nièves"),
        ("Yugoslavia", "Yougoslavie"),
    ],
)
def test_a_row_without_a_state_has_one_group_for_its_english_and_french_labels(english, french):
    group, _ = client._resolve_country(english)
    assert group is not None and client._resolve_country(french)[0] == group
    # A group of its own: no ISO code, and none of the states' labels.
    assert group not in constants.COUNTRY_LABELS
    assert client._LABEL_TO_ISO.get(client.fold(english)) is None


def test_the_labels_of_rows_without_a_state_are_not_those_of_a_state():
    states = {label for labels in constants.COUNTRY_LABELS.values() for label in labels}
    groups = [label for labels in constants.NON_STATE_LABELS.values() for label in labels]
    assert not states & set(groups) and len(groups) == len(set(groups))


@pytest.mark.parametrize(
    ("query", "lang", "expected"),
    [
        ("Apatride", "en", ["Stateless"]),
        ("stateless", "fr", ["Apatride"]),
        ("(Blanc)", "en", ["(Blank)"]),
        ("(Blank)", "fr", ["(Blanc)"]),
        ("Stateless", "en", ["Stateless"]),
        ("Apatride", "fr", ["Apatride"]),
    ],
)
async def test_a_claims_row_without_a_state_matches_in_both_languages(
    httpx_mock, query, lang, expected
):
    _index(httpx_mock, lang)
    _page(httpx_mock, 2026, lang)
    result = await client.get_rpd_outcomes(query, year=2026, lang=lang)
    assert result.matched_countries == expected
    assert result.rows[0].iso3 is None


@pytest.mark.parametrize(
    ("query", "lang", "expected"),
    [("Inconnu", "en", ["Unknown"]), ("Unknown", "fr", ["Inconnu"])],
)
async def test_a_decisions_row_without_a_state_matches_in_both_languages(
    httpx_mock, query, lang, expected
):
    _package(httpx_mock)
    httpx_mock.add_response(
        url=CSV_EN if lang == "en" else CSV_FR,
        content=(FIXTURES / f"decisions_2026q3_{lang}.csv").read_bytes(),
    )
    result = await client.get_rpd_outcomes(query, year=2025, table="decisions", lang=lang)
    assert result.matched_countries == expected
    assert result.rows[0].other == 125


# ---- second review ----


@pytest.mark.parametrize("lang", ["en", "fr"])
async def test_decisions_provenance_covers_every_decision_since_2013_not_the_claims(
    httpx_mock, lang
):
    _index(httpx_mock, lang)
    _page(httpx_mock, 2026, lang)
    _package(httpx_mock)
    httpx_mock.add_response(
        url=CSV_EN if lang == "en" else CSV_FR,
        content=(FIXTURES / f"decisions_2026q3_{lang}.csv").read_bytes(),
    )
    claims = await client.get_rpd_outcomes(year=2026, lang=lang)
    decisions = await client.get_rpd_outcomes("HTI", year=2025, table="decisions", lang=lang)
    listing = await client.list_quarters(lang)
    since = "since 2013" if lang == "en" else "depuis 2013"
    claims_start = (
        "Claims referred to the Refugee Protection Division on or after"
        if lang == "en"
        else "Demandes déférées à la Section de la protection des réfugiés à compter"
    )
    claims_coverage = _plain(claims.provenance.coverage or "")
    decisions_coverage = _plain(decisions.provenance.coverage or "")
    assert claims_coverage.startswith(claims_start)
    # The files hold every decision since 2013, up to the snapshot, not the claims' scope.
    assert not decisions_coverage.startswith(claims_start)
    assert since in decisions_coverage and "2026Q3" in decisions_coverage
    # The listing names both sources' scopes.
    assert since in _plain(listing.provenance.coverage or "")


async def test_each_table_passes_its_commercial_use_class_explicitly(httpx_mock, monkeypatch):
    seen: list[dict] = []
    real = client.make_provenance

    def spy(**kwargs):
        seen.append(kwargs)
        return real(**kwargs)

    monkeypatch.setattr(client, "make_provenance", spy)
    _index(httpx_mock)
    _page(httpx_mock, 2026)
    _package(httpx_mock)
    httpx_mock.add_response(url=CSV_EN, content=(FIXTURES / "decisions_2026q3_en.csv").read_bytes())
    await client.get_rpd_outcomes(year=2026)
    await client.get_rpd_outcomes("HTI", year=2025, table="decisions")
    # Not left to the shared licence table to infer from the licence text.
    assert [call["commercial_use"] for call in seen] == ["not_allowed", "allowed"]


@pytest.mark.parametrize("lang", ["en", "fr"])
async def test_a_missing_page_404_is_in_the_call_language(httpx_mock, lang):
    page = constants.PAGE_URL_EN if lang == "en" else constants.PAGE_URL_FR
    _index(httpx_mock, lang)
    httpx_mock.add_response(url=page.format(year=2026), status_code=404)
    with pytest.raises(NotFound) as error:
        await client.get_rpd_outcomes(lang=lang)
    message = _plain(str(error.value))
    if lang == "en":
        assert "claims table for 2026" in message
    else:
        assert "tableau des demandes de 2026" in message and "claims table" not in message


@pytest.mark.parametrize("lang", ["en", "fr"])
async def test_a_missing_index_404_is_in_the_call_language(httpx_mock, lang):
    url = constants.INDEX_URL_EN if lang == "en" else constants.INDEX_URL_FR
    httpx_mock.add_response(url=url, status_code=404)
    with pytest.raises(NotFound) as error:
        await client.get_rpd_outcomes(lang=lang)
    message = _plain(str(error.value))
    if lang == "en":
        assert "statistics index" in message
    else:
        assert "page d'index des statistiques" in message and "statistics index" not in message


FR_PAGE = _text("claims_2026_fr.html")
SHAPES = [
    (OUTAGE, "no claims table", "aucun tableau des demandes"),
    (
        FR_PAGE.replace("<b>Total</b>", "<b>Somme</b>"),
        "heading rows or its Total row have moved",
        "ligne Total ont changé de place",
    ),
    (
        FR_PAGE.replace("34    905", "n/d"),
        "does not hold seven numbers",
        "ne contient pas sept nombres",
    ),
]


@pytest.mark.parametrize("lang", ["en", "fr"])
@pytest.mark.parametrize(("html", "english", "french"), SHAPES)
def test_a_page_shape_error_is_in_the_call_language(html, english, french, lang):
    with pytest.raises(UpstreamError) as error:
        client.parse_claims_page(html, 2026, "https://example.org/page", lang)
    message = _plain(str(error.value))
    assert (english if lang == "en" else french) in message
    assert (french if lang == "en" else english) not in message


@pytest.mark.parametrize("lang", ["en", "fr"])
async def test_an_index_without_links_is_a_shape_error_in_the_call_language(httpx_mock, lang):
    url = constants.INDEX_URL_EN if lang == "en" else constants.INDEX_URL_FR
    httpx_mock.add_response(url=url, text="<html><body>No tables here.</body></html>")
    with pytest.raises(UpstreamError) as error:
        await client.get_rpd_outcomes(lang=lang)
    message = _plain(str(error.value))
    expected = "no links to the yearly tables" if lang == "en" else "aucun lien vers les tableaux"
    assert expected in message
    assert ("aucun lien" if lang == "en" else "no links to") not in message


@pytest.mark.parametrize("lang", ["en", "fr"])
async def test_the_incomplete_row_marker_and_its_note_are_in_the_call_language(httpx_mock, lang):
    _index(httpx_mock, lang)
    # The short Morocco row of the 2020 page; the page's own language does not matter here.
    _page(httpx_mock, 2020, lang, fixture="claims_2020_en.html")
    result = await client.get_rpd_outcomes("Morocco", year=2020, lang=lang)
    marker = _plain(result.rows[0].markers["row"])
    notes = _plain(" ".join(result.notes))
    if lang == "en":
        assert marker.startswith("incomplete row on the page")
        assert "marked 'incomplete'" in notes
    else:
        assert marker.startswith("ligne incomplète sur la page")
        assert "incomplete row" not in marker
        assert "marquée « incomplète »" in notes


async def test_the_listing_reads_only_the_latest_pending_date(httpx_mock):
    _index(httpx_mock)
    _page(httpx_mock, 2026)
    _package(httpx_mock)
    result = await client.list_quarters()
    # Earlier years' pages are not opened, so no pending date is claimed for them.
    assert all(year.pending_as_of is None for year in result.claims_years[:-1])
    assert result.claims_years[-1].pending_as_of == "2026-09-30"
