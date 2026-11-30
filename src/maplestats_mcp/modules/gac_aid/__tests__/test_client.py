"""The gac_aid client against activities cut from the live files (read 2026-11-28).

Each fixture is the real file's root element around a handful of whole activities: a
project split over five regions with one of GAC's own seven-digit sector codes
(P006742001), one whose start and only transaction are dated 1900-01-01 and whose
partner has no name (P017998001), a Haiti project with a negative disbursement
(D000121001), one in Nigeria and one in Niger (the word test), one split 50/50 between
Cameroon and Haiti (P013108001), a UNICEF appeal over twelve countries (P010810001), and
a closed project with eleven countries, regions at 0 % and a GAC policy marker
(M013696001). The quirks the files do not have today (no percentages, a value that is
not a number, an outage page) are made by editing those bytes in the test.
"""

from __future__ import annotations

import asyncio
import re
from collections import Counter
from pathlib import Path

import httpx
import pytest

from maplestats_mcp.modules.gac_aid import client, constants, parse, tools
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError
from maplestats_mcp.shared.limits import DEFAULT_MAX_BYTES

FIXTURES = Path(__file__).parent / "fixtures"
ANY_FILE = re.compile(r"https://w05\.international\.gc\.ca/projectbrowser-banqueprojets/.*")
BOMB = b"""<?xml version="1.0"?>
<!DOCTYPE lolz [
 <!ENTITY lol "lol">
 <!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">
]>
<iati-activities version="2.03"><iati-activity>&lol2;</iati-activity></iati-activities>"""
OUTAGE = (
    b"<!DOCTYPE html><html><head><title>Maintenance</title></head><body>Back soon</body></html>"
)

# Sums over the eleven fixture activities, added up by hand from the files.
HAITI_COMMITMENT = 19_694_477.91 + 9_998_938.0 * 0.5 + 45_000_000.0 * 0.0445
HAITI_DISBURSEMENT = 19_504_600.0 + 3_267_571.0 * 0.5 + 45_000_000.0 * 0.0445
# The three Haiti projects in full, whatever their share of Haiti.
HAITI_WHOLE_COMMITMENT = 19_694_477.91 + 9_998_938.0 + 45_000_000.0
HAITI_WHOLE_DISBURSEMENT = 19_504_600.0 + 3_267_571.0 + 45_000_000.0
ALL_COMMITMENT = (
    4_500_000.0
    + 466_026.0
    + 19_694_477.91
    + 8_764_523.0
    + 5_000_000.0
    + 9_998_938.0
    + 45_000_000.0
    + 5_000_000.01
    + 3_590_000.0
    + 28_000.0
    + 300_000.0
)
ALL_DISBURSEMENT = (
    19_504_600.0 + 5_000_000.0 + 3_267_571.0 + 45_000_000.0 + 5_000_000.0 + 3_590_000.0 + 28_000.0
) + 300_000.0


def body(key: str) -> bytes:
    return (FIXTURES / f"status_{key}.xml").read_bytes()


class Server:
    """What the host serves in a test: the six files by key, or an override."""

    def __init__(self) -> None:
        self.blobs: dict[str, bytes | int] = {key: body(key) for key in constants.FILES}
        self.requests: Counter[str] = Counter()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        key = request.url.path.rsplit("_", 1)[-1].removesuffix(".xml")
        self.requests[key] += 1
        blob = self.blobs.get(key, 404)
        if isinstance(blob, int):
            return httpx.Response(blob, content=b"<html>error</html>")
        return httpx.Response(200, headers={"content-type": "text/xml"}, content=blob)


@pytest.fixture
def server(httpx_mock) -> Server:
    served = Server()
    httpx_mock.add_callback(served, url=ANY_FILE, is_reusable=True, is_optional=True)
    return served


class Gauge:
    """The host's view of the downloads: how many were open at the same moment."""

    def __init__(self) -> None:
        self.open = 0
        self.most = 0
        self.served = 0

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.open += 1
        self.served += 1
        self.most = max(self.most, self.open)
        # Many turns of the loop, so that a second download that is allowed to start
        # reaches the host while this one is still open. No real time passes.
        for _ in range(200):
            await asyncio.sleep(0)
        self.open -= 1
        key = request.url.path.rsplit("_", 1)[-1].removesuffix(".xml")
        return httpx.Response(200, headers={"content-type": "text/xml"}, content=body(key))


@pytest.fixture
def gauge(httpx_mock) -> Gauge:
    counted = Gauge()
    httpx_mock.add_callback(counted, url=ANY_FILE, is_reusable=True, is_optional=True)
    return counted


# --- parsing ---------------------------------------------------------------------------


def test_parse_reads_an_activity_as_published():
    parsed = parse.parse_file(body("4"), "4")
    assert parsed["version"] == "2.03" and parsed["generated"] == "2026-11-27T00:00:00-05:00"
    (record,) = parsed["activities"]
    assert record["id"] == "CA-3-M013696001" and record["status"] == "4"
    assert record["title"] == (
        "Forest Carbon Partnership Facility - Carbon Fund",
        "Fonds de partenariat pour le carbone forestier - Fonds de carbone",
    )
    assert (record["start"], record["end_planned"], record["end_actual"]) == (
        "2012-03-30",
        "2025-12-31",
        "2025-10-20",
    )
    assert len(record["countries"]) == 11 and ("ID", 9.1) in record["countries"]
    assert ("298", 0.0, "1") in record["regions"]
    assert record["sectors"] == [("31210", 100.0, "1")]
    # One commitment and one disbursement, both on 2012-03-30: January to March, so the
    # fiscal year before. They stay two cells and are never merged.
    assert record["transactions"] == {
        ("2", "CAD", 2012, True): (5000000.01, 1, "2012-03-30", "2012-03-30"),
        ("3", "CAD", 2012, True): (5000000.0, 1, "2012-03-30", "2012-03-30"),
    }
    english, french, results = parse.texts(record)
    assert english.startswith("This project represents") and "Banque mondiale" in french
    assert len(results) == 2 and results[0][0] == "Results achieved"
    assert " carbone forestier " in parse.search_text(record)


def test_parse_treats_1900_01_01_as_no_date():
    records = {r["id"]: r for r in parse.parse_file(body("2"), "2")["activities"]}
    record = records["CA-3-P017998001"]
    assert record["start"] is None and record["end_planned"] == "2026-07-21"
    assert record["transactions"] == {("2", "CAD", None, False): (466026.0, 1, None, None)}


@pytest.mark.parametrize(
    "bad",
    [
        BOMB,
        OUTAGE,
        b"<iati-activities version='2.03'><iati-activity><iati-identifier>CA-3-X",
        b"<iati-organisations version='2.03'></iati-organisations>",
        b"<iati-activities version='2.03'></iati-activities>",
    ],
    ids=["entity-bomb", "web-page", "cut-off", "other-root", "no-activity"],
)
def test_parse_refuses_anything_that_is_not_an_activity_file(bad):
    with pytest.raises(parse.NotIati):
        parse.parse_file(bad, "2")


def test_parse_counts_a_value_that_is_not_a_number_as_no_value():
    edited = body("4c").replace(b">300000.00</value>", b">NaN</value>", 1)
    assert edited != body("4c")
    parsed = parse.parse_file(edited, "4c")
    assert parsed["bad_values"] == 1
    assert sum(cell[1] for cell in parsed["activities"][0]["transactions"].values()) == 1


def test_fold_keeps_whole_words_and_drops_accents():
    assert parse.fold("L’Œuvre  Léger — santé/éducation") == "l oeuvre leger sante education"


# --- shares ----------------------------------------------------------------------------


def test_shares_use_the_published_percentages():
    shares, apportioned = client._shares([("country", "CM", 50.0), ("country", "HT", 50.0)])
    assert apportioned and shares == {("country", "CM"): 0.5, ("country", "HT"): 0.5}


def test_shares_without_percentages_are_split_equally_and_flagged():
    shares, apportioned = client._shares(
        [("country", "CM", None), ("country", "HT", None), ("region", "298", None)]
    )
    assert not apportioned
    assert shares == pytest.approx({k: 1 / 3 for k in shares}) and len(shares) == 3
    # One recipient with no percentage is the whole project, and nothing to apportion.
    assert client._shares([("country", "HT", None)]) == ({("country", "HT"): 1.0}, True)
    # A missing percentage beside stated ones takes what they leave.
    shares, apportioned = client._shares([("country", "CM", 70.0), ("country", "HT", None)])
    assert not apportioned and shares[("country", "HT")] == pytest.approx(0.3)


# --- search ----------------------------------------------------------------------------


async def test_search_by_country_attributes_by_percentage(server):
    result = await client.search_projects(country="Haïti", sort="commitment")
    assert result.total_matches == 3 and result.filters == {"country": "HT Haiti"}
    assert [p.project_number for p in result.projects] == [
        "D000121001",
        "P013108001",
        "P010810001",
    ]
    shares = {p.project_number: p.filter_share_percent for p in result.projects}
    assert shares == {"D000121001": 100.0, "P013108001": 50.0, "P010810001": 4.45}
    unicef = result.projects[2]
    assert unicef.total_commitment == 45_000_000.0 and unicef.attributed_commitment == 2_002_500.0
    assert unicef.recipient_count == 12 and len(unicef.recipients) == constants.ROW_RECIPIENTS_MAX
    # Whole-project totals and attributed totals are different figures, and commitments
    # and disbursements are reported side by side, never as one sum.
    assert result.totals.commitment == pytest.approx(19_694_477.91 + 9_998_938.0 + 45_000_000.0)
    assert result.totals.attributed_commitment == pytest.approx(HAITI_COMMITMENT, abs=0.01)
    assert result.totals.attributed_disbursement == pytest.approx(HAITI_DISBURSEMENT, abs=0.01)
    assert "must not be added together" in result.notes[0] and "CAD" in result.notes[0]
    assert "multiplied by the percentage" in result.notes[1]
    assert result.provenance.licence and "Open Government Licence - Canada" in (
        result.provenance.licence
    )
    assert result.provenance.as_of is not None and result.provenance.as_of.year == 2026
    assert sum(f.projects for f in result.files) == 11


async def test_a_word_does_not_match_inside_another_word(server):
    niger = await client.search_projects(query="Niger")
    assert [p.project_number for p in niger.projects] == ["P011513001"]
    nigeria = await client.search_projects(query="nigeria")
    numbers = {p.project_number for p in nigeria.projects}
    assert "P010366001" in numbers and "P011513001" not in numbers
    # The country filter reads names the same way: Niger is NE, never Nigeria.
    by_country = await client.search_projects(country="niger")
    assert by_country.filters == {"country": "NE Niger (the)"}
    assert [p.project_number for p in by_country.projects] == ["P011513001"]


async def test_search_in_french_folds_accents_and_answers_in_french(server):
    result = await client.search_projects(query="CARBONE forestier", lang="fr")
    (project,) = result.projects
    assert project.title == "Fonds de partenariat pour le carbone forestier - Fonds de carbone"
    assert project.status == "Fermé" and project.url.endswith("M013696001?Lang=fra")
    assert project.sectors[0].name == "Politique de la sylviculture et gestion administrative"
    assert "ne doivent pas être additionnés" in result.notes[0]
    assert result.provenance.lang == "fr"
    plain = await client.search_projects(query="sante", lang="fr")
    accented = await client.search_projects(query="santé", lang="fr")
    assert plain.total_matches == accented.total_matches > 0


async def test_an_ambiguous_country_is_refused_with_the_candidates(server):
    with pytest.raises(InvalidInput, match=r"CD Congo .*CG Congo"):
        await client.search_projects(country="Congo")
    with pytest.raises(InvalidInput, match="no country named"):
        await client.search_projects(country="Atlantis")
    assert not server.requests  # refused before any file is fetched
    result = await client.search_projects(country="cg")
    (project,) = result.projects
    assert project.project_number == "M013696001" and project.filter_share_percent == 9.09
    assert project.attributed_commitment == 454_500.0


async def test_sector_by_code_category_and_name(server):
    exact = await client.search_projects(sector="31210")
    assert [p.project_number for p in exact.projects] == ["M013696001"]
    category = await client.search_projects(sector="122")
    assert {p.project_number for p in category.projects} == {
        "P010366001",
        "P011513001",
        "P013108001",
    }
    shares = {p.project_number: p.filter_share_percent for p in category.projects}
    # Niger: 12240 (35 %) and 12261 (17 %) both start with 122.
    assert shares == {"P010366001": 10.0, "P011513001": 52.0, "P013108001": 60.0}
    named = await client.search_projects(sector="soins de santé de base", lang="fr")
    assert named.filters["sector"].startswith("12220 Soins et services de santé de base")
    assert {p.project_number for p in named.projects} >= {"P010366001", "P013108001"}
    own = await client.search_projects(sector="1520010")
    assert own.filters["sector"] == "1520010 Disarmament of Weapons of Mass Destruction (WMD)"
    assert own.total_matches == 2
    with pytest.raises(InvalidInput, match="not a DAC code"):
        await client.search_projects(sector="12")


async def test_country_and_sector_filters_multiply_and_say_so(server):
    result = await client.search_projects(country="HT", sector="12220")
    (project,) = result.projects
    assert project.project_number == "P013108001"
    assert project.filter_share_percent == pytest.approx(30.0)  # 50 % x 60 %
    assert project.attributed_commitment == pytest.approx(9_998_938.0 * 0.3, abs=0.01)
    assert "two percentages are multiplied" in result.notes[1]


async def test_status_reads_only_that_status_file(server):
    result = await client.search_projects(status="finalisation")
    assert set(server.requests) == {"3"}
    assert [p.project_number for p in result.projects] == ["P010810001"]
    assert result.provenance.url.endswith("dfatd-maecd_activit_status_3.xml")
    closed = await client.search_projects(status="closed")
    assert set(server.requests) == {"3", "4", "4a", "4b", "4c"} and closed.total_matches == 4


async def test_partner_matches_whole_words_of_the_executing_partner(server):
    unicef = await client.search_projects(partner="unicef")
    assert [p.project_number for p in unicef.projects] == ["P010810001"]
    by_ref = await client.search_projects(partner="xm-dac-41122")
    assert [p.project_number for p in by_ref.projects] == ["P010810001"]
    food = await client.search_projects(partner="World Food")
    assert {p.project_number for p in food.projects} == {"P011513001", "M012632001"}
    assert (await client.search_projects(partner="foo")).total_matches == 0
    # The funder is "Canada" on every project: it is not the executing partner.
    assert (await client.search_projects(partner="Canada")).total_matches == 0


async def test_years_and_paging_add_up(server):
    active = await client.search_projects(start_year=2021, end_year=2021)
    assert {p.project_number for p in active.projects} == {
        "P006742001",
        "P010810001",
        "P008577001",
        "M013696001",
    }
    assert "1 project(s) otherwise matching have no usable start" in " ".join(active.notes)
    started = await client.search_projects(start_year=2025, end_year=2025, date_basis="started")
    assert {p.project_number for p in started.projects} == {"P010366001", "P013108001"}
    first = await client.search_projects(limit=5)
    second = await client.search_projects(limit=5, offset=5)
    last = await client.search_projects(limit=5, offset=10)
    assert first.total_matches == 11 and (first.next_offset, second.next_offset) == (5, 10)
    assert last.next_offset is None and last.returned_count == 1
    numbers = [p.project_number for page in (first, second, last) for p in page.projects]
    assert len(set(numbers)) == 11
    # Newest start first; the project with no usable start date comes last.
    assert numbers[-1] == "P017998001"
    assert first.provenance.limits and "Projects 1 to 5 of 11" in first.provenance.limits
    assert first.totals.commitment == pytest.approx(ALL_COMMITMENT, abs=0.01)
    assert first.totals.disbursement == pytest.approx(ALL_DISBURSEMENT, abs=0.01)
    with pytest.raises(InvalidInput):
        await client.search_projects(limit=constants.SEARCH_MAX + 1)


# --- one project -----------------------------------------------------------------------


async def test_get_project_in_french(server):
    project = await client.get_project("ca-3-m013696001", lang="fr")
    assert project.project_number == "M013696001" and project.status == "Fermé"
    assert project.description and project.description.startswith("Ce projet représente")
    roles = {o.role_code: (o.role, o.name) for o in project.organisations}
    assert roles["4"] == ("Mise en œuvre", "Forest Carbon Partnership Facility")
    assert roles["3"][1] == "Agence canadienne de développement international"
    assert len(project.countries) == 11 and len(project.regions) == 5
    congo = next(c for c in project.countries if c.code == "CD")
    assert congo.name == "Congo (la République démocratique du)" and congo.percentage == 9.09
    assert congo.commitment == 454_500.0 and congo.disbursement == 454_500.0
    assert all(r.percentage == 0.0 and r.commitment == 0.0 for r in project.regions)
    own = next(m for m in project.policy_markers if m.vocabulary == "99")
    assert own.name == "Questions touchant les populations autochtones"
    assert [(y.year, y.transaction_type_code, y.amount) for y in project.transactions_by_year] == [
        ("2011-2012", "2", 5000000.01),
        ("2011-2012", "3", 5000000.0),
    ]
    assert project.transactions_by_year[0].transaction_type == "Engagement sortant"
    assert project.transactions_by_year[0].currency == "CAD"
    assert project.transactions_by_year[0].value_date_from == "2012-03-30"
    assert (project.total_commitment, project.total_disbursement) == (5000000.01, 5000000.0)
    assert [b.kind for b in project.budgets] == ["Budget initial", "Budget initial"]
    assert project.results[0].title == "Résultats atteints"
    assert len(project.locations) == 11 and project.locations[0].geonames_id
    assert "exercice financier" in " ".join(project.notes)


async def test_get_project_by_calendar_year_and_net_disbursements(server):
    fiscal = await client.get_project("D000121001")
    calendar = await client.get_project("D000121001", year_basis="calendar")
    assert fiscal.transactions_by_year[0].year == "2013-2014"  # committed 2014-03-31
    assert calendar.transactions_by_year[0].year == "2014"
    assert fiscal.total_disbursement == 19_504_600.0 == calendar.total_disbursement
    assert sum(y.transactions for y in fiscal.transactions_by_year) == 11
    assert "April 1 to March 31" in " ".join(fiscal.notes)
    assert "calendar year" in " ".join(calendar.notes)


async def test_get_project_unknown_and_malformed(server):
    with pytest.raises(NotFound, match="no project P999999999 among the 11"):
        await client.get_project("P999999999")
    with pytest.raises(InvalidInput, match="project number"):
        await client.get_project("12")
    with pytest.raises(NotFound, match="Aucune correspondance trouvée"):
        await client.get_project("P999999999", lang="fr")


# --- totals ----------------------------------------------------------------------------


async def test_summary_by_country_adds_up_to_the_total(server):
    summary = await client.summarize(group_by="country", limit=constants.SUMMARY_MAX)
    assert summary.matching_projects == 11 and summary.total_rows == summary.returned_count
    assert summary.total.commitment == pytest.approx(ALL_COMMITMENT, abs=0.01)
    assert summary.total.disbursement == pytest.approx(ALL_DISBURSEMENT, abs=0.01)
    assert sum(r.commitment for r in summary.rows) == pytest.approx(ALL_COMMITMENT, abs=0.5)
    assert sum(r.disbursement for r in summary.rows) == pytest.approx(ALL_DISBURSEMENT, abs=0.5)
    rows = {(r.kind, r.key): r for r in summary.rows}
    haiti = rows[("country", "HT")]
    assert haiti.label == "Haiti" and haiti.projects == 3
    assert haiti.commitment == pytest.approx(HAITI_COMMITMENT, abs=0.01)
    assert haiti.disbursement == pytest.approx(HAITI_DISBURSEMENT, abs=0.01)
    # P006742001 is split over five regions and no country: 20 % of 4.5 M each.
    assert rows[("region", "889")].commitment == 900_000.0
    assert "never added together" in summary.measure and "percentages" in summary.measure
    assert any("kind 'region'" in note for note in summary.notes)


async def test_summary_by_sector_under_a_country_filter(server):
    summary = await client.summarize(group_by="sector", country="HT")
    # The rows add up to the share under the filter; commitment is the whole projects.
    assert summary.total.attributed_commitment == pytest.approx(HAITI_COMMITMENT, abs=0.01)
    assert summary.total.commitment == pytest.approx(HAITI_WHOLE_COMMITMENT, abs=0.01)
    assert sum(r.commitment for r in summary.rows) == pytest.approx(HAITI_COMMITMENT, abs=0.05)
    rows = {r.key: r for r in summary.rows}
    # 12220 is 60 % of the half of P013108001 that is Haiti's.
    assert rows["12220"].commitment == pytest.approx(9_998_938.0 * 0.5 * 0.6, abs=0.01)
    assert rows["12220"].label == "Basic health care"
    only = await client.summarize(group_by="country", country="HT")
    assert [(r.key, r.projects) for r in only.rows] == [("HT", 3)]


async def test_summary_by_year_fiscal_calendar_and_undated(server):
    fiscal = await client.summarize(group_by="year")
    rows = {r.key: r for r in fiscal.rows}
    assert fiscal.rows[-1].kind == "unknown_date" and fiscal.rows[-1].commitment == 466_026.0
    assert fiscal.rows[0].key == "2026-2027"
    # 2022-01-12 and 2023-01-27 (UNICEF) and 2023-03-30 (Niger) are fiscal 2021-2022 and
    # 2022-2023; 2022-12-22 is fiscal 2022-2023.
    assert rows["2022-2023"].disbursement == 10_000_000.0 + 25_000_000.0 + 5_000_000.0
    assert rows["2021-2022"].disbursement == 10_000_000.0
    assert rows["2021-2022"].commitment == 45_000_000.0
    calendar = await client.summarize(group_by="year", year_basis="calendar")
    by_year = {r.key: r for r in calendar.rows}
    assert by_year["2022"].disbursement == 20_000_000.0
    assert by_year["2023"].disbursement == 30_000_000.0
    assert sum(r.disbursement for r in calendar.rows) == pytest.approx(ALL_DISBURSEMENT, abs=0.1)
    window = await client.summarize(group_by="status", year_from=2022, year_to=2022)
    assert window.total.disbursement == 40_000_000.0 and window.total.commitment == 5_000_000.0
    assert "fiscal years 2022-2023 to 2022-2023" in window.filters["transaction_years"]
    assert any("1 transaction(s) with no usable date" in note for note in window.notes)
    with pytest.raises(InvalidInput, match="year_from"):
        await client.summarize(year_from=2025, year_to=2020)


async def test_summary_by_partner_and_status(server):
    partners = await client.summarize(group_by="partner", sort="projects")
    rows = {r.key: r for r in partners.rows}
    assert rows["THE UNITED NATIONS WORLD FOOD"].projects == 2
    unnamed = rows["not_stated"]
    assert unnamed.kind == "not_stated" and unnamed.projects == 2
    assert sum(r.projects for r in partners.rows) == 11
    status = await client.summarize(group_by="status", lang="fr")
    assert {r.key: (r.label, r.projects) for r in status.rows} == {
        "2": ("Actif", 6),
        "3": ("Finalisation", 1),
        "4": ("Fermé", 4),
    }
    paged = await client.summarize(group_by="partner", limit=3)
    assert paged.returned_count == 3 and paged.total_rows == len(partners.rows)
    assert paged.provenance.limits and "Rows 1 to 3 of" in paged.provenance.limits
    assert paged.total.commitment == pytest.approx(ALL_COMMITMENT, abs=0.01)


async def test_a_project_without_percentages_is_split_equally_and_reported(server):
    edited = (
        body("2")
        .replace(
            b'<recipient-country percentage="50.00" code="CM" />',
            b'<recipient-country code="CM" />',
        )
        .replace(
            b'<recipient-country percentage="50.00" code="HT" />',
            b'<recipient-country code="HT" />',
        )
    )
    assert edited.count(b'<recipient-country code="') == 2
    server.blobs["2"] = edited
    summary = await client.summarize(group_by="country", country="HT")
    assert summary.total.attributed_commitment == pytest.approx(HAITI_COMMITMENT, abs=0.01)
    assert any(
        "1 project(s) list several" in note and "equal parts" in note for note in summary.notes
    )
    project = await client.get_project("P013108001")
    haiti = next(c for c in project.countries if c.code == "HT")
    assert haiti.percentage is None and haiti.share_percent == 50.0
    assert any("did not apportion" in note for note in project.notes)


# --- the files -------------------------------------------------------------------------


async def test_files_are_parsed_in_the_pool_and_the_index_is_cached(server, monkeypatch):
    pooled: list[object] = []
    real = client.run_parse

    async def run_parse(func, /, *args, **kwargs):
        pooled.append(func)
        return await real(func, *args, **kwargs)

    monkeypatch.setattr(client, "run_parse", run_parse)
    first = await client.search_projects(limit=1)
    assert not first.provenance.cached and pooled == [parse.parse_file] * 6
    assert server.requests == Counter(dict.fromkeys(constants.FILES, 1))
    second = await client.summarize(group_by="status")
    assert second.provenance.cached and len(pooled) == 6
    assert server.requests == Counter(dict.fromkeys(constants.FILES, 1))


@pytest.mark.parametrize("page", [OUTAGE, BOMB], ids=["outage-page", "entity-bomb"])
async def test_a_body_that_is_not_an_activity_file_is_an_error_and_is_not_cached(server, page):
    server.blobs["3"] = page
    with pytest.raises(UpstreamError, match="did not return an IATI activity file"):
        await client.search_projects(status="finalisation")
    server.blobs["3"] = body("3")
    result = await client.search_projects(status="finalisation")
    assert result.total_matches == 1 and server.requests["3"] == 2


async def test_a_missing_file_is_an_upstream_fault_not_a_missing_record(server):
    server.blobs["4c"] = 404
    # M012632001 is in file 4c; a project in an earlier file is found before 4c is read.
    with pytest.raises(UpstreamError, match="may have renamed") as caught:
        await client.get_project("M012632001")
    assert not isinstance(caught.value, NotFound)
    with pytest.raises(UpstreamError, match="a peut-être renommé"):
        await client.get_project("M012632001", lang="fr")
    assert (await client.get_project("M013696001")).project_number == "M013696001"


async def test_an_older_iati_version_is_refused(server):
    server.blobs["3"] = body("3").replace(b'version="2.03"', b'version="1.05"', 1)
    with pytest.raises(UpstreamError, match=r"IATI version 1\.05"):
        await client.search_projects(status="finalisation")


def test_every_code_in_the_fixtures_has_a_label_in_both_tables():
    tables = client._codes()
    assert tables["sector_gac"]["1520010"][1] == "Désarmement des armes de destruction massive"
    for key in constants.FILES:
        for record in parse.parse_file(body(key), key)["activities"]:
            for code, _ in record["countries"]:
                assert client._label("country", code, "en") and client._label("country", code, "fr")
            for code, _, _ in record["sectors"]:
                assert client._label("sector", code, "fr"), code


# --- reading a country, region or sector -------------------------------------------------


def test_a_word_inside_another_name_is_not_a_country_and_the_region_is_pointed_to():
    # Read live on 2026-11-28: country="Africa" answered South Africa (129 projects) and
    # country="America" the United States, the only names that held the word.
    with pytest.raises(InvalidInput) as africa:
        client._resolve_place("Africa", "country", "en")
    message = str(africa.value)
    assert "no country named 'Africa'" in message and "ZA South Africa" in message
    assert "use region with 298 Africa, regional" in message
    with pytest.raises(InvalidInput, match=r"US United States of America .*498 America, regional"):
        client._resolve_place("America", "country", "en")
    with pytest.raises(InvalidInput, match=r"utilisez region avec 798 Asie, régional"):
        client._resolve_place("Asie", "country", "fr")
    # The words that start a name, and a whole name, still name it.
    assert client._resolve_place("Papua", "country", "en") == ["PG"]
    assert client._resolve_place("South Africa", "country", "en") == ["ZA"]
    assert client._resolve_place("Afrique du Sud", "country", "fr") == ["ZA"]
    # Words found only inside a name are refused, however few names hold them.
    with pytest.raises(InvalidInput, match="PG Papua New Guinea"):
        client._resolve_place("New Guinea", "country", "en")


async def test_a_country_filter_that_names_a_region_is_refused_before_any_file_is_read(server):
    with pytest.raises(InvalidInput, match="use region with 298"):
        await client.search_projects(country="Africa")
    with pytest.raises(InvalidInput, match="use region with 298"):
        await client.summarize(country="Africa")
    assert not server.requests


def test_a_region_is_read_by_its_name_without_regional():
    for name, code in (
        ("Africa", "298"),
        ("Afrique", "298"),
        ("Asia", "798"),
        ("Africa, regional", "298"),
        ("Eastern Africa", "1027"),
        ("Caribbean", "1031"),
    ):
        assert client._resolve_place(name, "region", "en") == [code], name
    assert client._resolve_place("298", "region", "en") == ["298"]
    with pytest.raises(InvalidInput, match="use country with HT Haiti"):
        client._resolve_place("Haiti", "region", "en")
    # "Central" starts the names of two regions: refused with the list, not guessed.
    with pytest.raises(InvalidInput, match=r"fits 2 entries .*Central America.*Central Asia"):
        client._resolve_place("Central", "region", "en")


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("Vietnam", "VN"),
        ("Viet Nam", "VN"),
        ("Syria", "SY"),
        ("Syrie", "SY"),
        ("Laos", "LA"),
        ("Turkey", "TR"),
        ("Turquie", "TR"),
        ("Russia", "RU"),
        ("Russie", "RU"),
        ("Ivory Coast", "CI"),
        ("Côte d'Ivoire", "CI"),
        ("DRC", "CD"),
        ("DR Congo", "CD"),
        ("Democratic Republic of the Congo", "CD"),
        ("République démocratique du Congo", "CD"),
        ("Republic of the Congo", "CG"),
        ("West Bank and Gaza", "PS"),
        ("Gaza", "PS"),
        ("Cisjordanie et bande de Gaza", "PS"),
        ("Palestine", "PS"),
        ("United States", "US"),
        ("USA", "US"),
        ("États-Unis", "US"),
        ("UK", "GB"),
        ("South Korea", "KR"),
        ("North Korea", "KP"),
    ],
)
def test_common_country_names_that_the_code_list_spells_differently_are_read(name, code):
    # Each of these was refused on 2026-11-28 ("no country named 'Vietnam'"), or, for
    # United States, fitted both the United States and its minor outlying islands.
    assert client._resolve_place(name, "country", "en") == [code]


def test_aliases_are_folded_and_lead_to_a_listed_country():
    countries = client._codes()["country"]
    for alias, code in constants.COUNTRY_ALIASES.items():
        assert parse.fold(alias) == alias and code in countries, alias
    # A name that fits two countries is still asked about, not guessed.
    for name in ("Korea", "Congo"):
        with pytest.raises(InvalidInput, match="fits 2 entries"):
            client._resolve_place(name, "country", "en")


def test_withdrawn_country_codes_are_not_offered_and_their_names_lead_to_the_successor():
    countries = client._codes()["country"]
    # None of these is used by a GAC project (read on 2026-11-28); AN, used by two, stays.
    assert not {"BU", "CS", "NT", "TP", "YU", "ZR"} & set(countries) and "AN" in countries
    for name, code in (
        ("Burma", "MM"),
        ("Birmanie", "MM"),
        ("Zaire", "CD"),
        ("East Timor", "TL"),
        ("Timor oriental", "TL"),
    ):
        assert client._resolve_place(name, "country", "en") == [code], name
    with pytest.raises(InvalidInput, match="use region with 88"):
        client._resolve_place("Yugoslavia", "country", "en")


async def test_a_country_that_no_project_lists_says_so(server):
    # Burma resolved to the withdrawn code BU: 0 projects and no word of why.
    burma = await client.search_projects(country="Burma")
    assert burma.filters == {"country": "MM Myanmar"} and burma.total_matches == 0
    assert any("No project in the files read lists MM Myanmar" in note for note in burma.notes)
    france = await client.summarize(country="France", lang="fr")
    assert any("Aucun projet des fichiers lus n'indique FR France" in n for n in france.notes)
    region = await client.search_projects(region="Caribbean")
    assert any("1031 Caribbean, regional" in note for note in region.notes)
    # A country that has projects, but none under the other filters, is not that case.
    haiti = await client.search_projects(country="HT", query="nothing of the kind")
    assert haiti.total_matches == 0
    assert not any("No project in the files read" in note for note in haiti.notes)
    assert not any(
        "No project in the files read" in note
        for note in (await client.search_projects(country="HT")).notes
    )


async def test_a_five_digit_sector_includes_gacs_seven_digit_codes(server):
    # GAC splits 15130 (Legal and judicial development) into 1513010, 1513020 and 1513030:
    # sector=15130 missed every project that carries only a seven-digit code ($124.0 M of
    # disbursements on 2026-11-28). The first fixture project's sector is made 1513010.
    edited = body("2").replace(b'code="1520010"', b'code="1513010"', 1)
    assert edited != body("2")
    server.blobs["2"] = edited
    five = await client.search_projects(sector="15130")
    assert [p.project_number for p in five.projects] == ["P006742001"]
    assert five.projects[0].filter_share_percent == 100.0
    assert five.filters["sector"] == (
        "15130 Legal and judicial development, 1513010 Fight against transnational "
        "organised crime, 1513020 Countering violent extremism, 1513030 Cyber security"
    )
    seven = await client.search_projects(sector="1513010")
    assert [p.project_number for p in seven.projects] == ["P006742001"]
    rows = await client.summarize(group_by="sector", sector="15130")
    assert [(r.key, r.projects) for r in rows.rows] == [("1513010", 1)]
    # A seven-digit code is still only itself, and a category still takes every code under it.
    assert (await client.search_projects(sector="1513020")).total_matches == 0
    # (the Nigeria, Niger and Cameroon-Haiti projects carry 15160, 15170 and 15180).
    assert (await client.search_projects(sector="151")).total_matches == 4


async def test_the_sector_echo_lists_every_code_it_resolved(server):
    # "health" keeps 23 codes; the echo named eight and said "and 15 more".
    result = await client.search_projects(sector="health")
    codes, _ = client._resolve_sector("health", "en")
    echoed = re.findall(r"(?:^|, )(\d{5,7}) ", result.filters["sector"])
    assert len(codes) > 8 and echoed == codes
    assert "more" not in result.filters["sector"]
    french = await client.search_projects(sector="santé", lang="fr")
    assert " autres" not in french.filters["sector"]


# --- amounts, counts and totals ------------------------------------------------------------


async def test_a_year_window_counts_only_projects_with_a_transaction_in_it(server):
    # Fiscal 2013-2014 holds a single transaction of the eleven projects: the commitment of
    # 2014-03-31 of D000121001. Every project was counted before, beside the windowed amount
    # (live, country=UA in 2023: 315 projects, 61 of them with a transaction that year).
    window = await client.summarize(group_by="country", year_from=2013, year_to=2013)
    assert window.matching_projects == window.total.projects == 1
    assert [(r.key, r.projects) for r in window.rows] == [("HT", 1)]
    assert window.total.commitment == 19_694_477.91 and window.total.disbursement == 0.0
    assert (
        "counted only if it has a commitment or a disbursement"
        in (window.filters["transaction_years"])
    )
    # Fiscal 2022-2023: two projects (UNICEF, and Niger's 2023-03-30 and 2023-03-31).
    status = await client.summarize(group_by="status", year_from=2022, year_to=2022)
    assert status.matching_projects == 2
    assert {r.key: r.projects for r in status.rows} == {"2": 1, "3": 1}
    ranked = await client.summarize(
        group_by="country", year_from=2022, year_to=2022, sort="projects"
    )
    assert {r.projects for r in ranked.rows} == {1} and ranked.matching_projects == 2
    # Without a window every matching project counts, as before.
    assert (await client.summarize(group_by="status")).matching_projects == 11
    # Under a filter, only that country's projects in the window.
    haiti = await client.summarize(group_by="year", country="HT", year_from=2013, year_to=2013)
    assert haiti.matching_projects == 1 and [(r.key, r.projects) for r in haiti.rows] == [
        ("2013-2014", 1)
    ]


async def test_totals_mean_the_same_in_search_and_summarize(server):
    # Live, Haiti: search reported 4,448.4 M of disbursements and summarize 1,836.9 M under
    # the one field name, the first for whole projects and the second for Haiti's share.
    found = await client.search_projects(country="HT")
    summed = await client.summarize(group_by="country", country="HT")
    for name in (
        "projects",
        "commitment",
        "disbursement",
        "attributed_commitment",
        "attributed_disbursement",
    ):
        assert getattr(summed.total, name) == pytest.approx(getattr(found.totals, name), abs=0.01)
    assert summed.total.commitment == pytest.approx(HAITI_WHOLE_COMMITMENT, abs=0.01)
    assert summed.total.disbursement == pytest.approx(HAITI_WHOLE_DISBURSEMENT, abs=0.01)
    assert summed.total.attributed_commitment == pytest.approx(HAITI_COMMITMENT, abs=0.01)
    assert summed.total.attributed_disbursement == pytest.approx(HAITI_DISBURSEMENT, abs=0.01)
    # The rows add up to the attributed totals, whatever they group by.
    assert sum(r.commitment for r in summed.rows) == pytest.approx(HAITI_COMMITMENT, abs=0.01)
    by_year = await client.summarize(group_by="year", country="HT")
    assert sum(r.disbursement for r in by_year.rows) == pytest.approx(HAITI_DISBURSEMENT, abs=0.05)
    assert any("add up to total.attributed_commitment" in note for note in summed.notes)
    # A sector filter works the same way, and a window keeps both fields over its years.
    sector = await client.summarize(group_by="country", sector="122")
    assert sector.total.attributed_commitment is not None
    assert sector.total.commitment > sector.total.attributed_commitment
    assert sum(r.commitment for r in sector.rows) == pytest.approx(
        sector.total.attributed_commitment, abs=0.05
    )
    windowed = await client.summarize(
        group_by="country", country="HT", year_from=2013, year_to=2013
    )
    assert windowed.total.commitment == 19_694_477.91 == windowed.total.attributed_commitment
    # Without a filter nothing is attributed: the rows add up to the whole figures.
    plain = await client.summarize(group_by="country")
    assert plain.total.attributed_commitment is None and plain.total.attributed_disbursement is None
    assert sum(r.commitment for r in plain.rows) == pytest.approx(plain.total.commitment, abs=0.5)
    assert not any("add up to total.attributed" in note for note in plain.notes)


async def test_a_full_page_of_french_rows_stays_well_inside_the_response_budget(server):
    # 100 Haiti rows were 167 KB in English and 173 KB in French of the 200,000-byte budget
    # (shared/limits.py). The largest fixture row, French, repeated for a full page must
    # leave at least half of it.
    page = await client.search_projects(limit=11, lang="fr")
    biggest = max(len(row.model_dump_json().encode()) for row in page.projects)
    assert biggest * constants.SEARCH_MAX <= DEFAULT_MAX_BYTES // 2
    assert constants.SEARCH_DEFAULT <= constants.SEARCH_MAX


# --- reading the host ----------------------------------------------------------------------


async def test_the_files_are_downloaded_one_at_a_time(gauge):
    # Three at once before: six whole files from a government host, three side by side.
    result = await client.search_projects(limit=1)
    assert result.total_matches == 11 and gauge.served == 6
    assert gauge.most == 1


async def test_calls_for_different_files_never_hold_two_downloads_on_the_host(gauge):
    # The limiter only paces starts: without one lock for the host, three tool calls that
    # want different files would each hold a download open.
    await asyncio.gather(
        client.search_projects(status="implementation"),
        client.search_projects(status="closed"),
        client.summarize(group_by="status", status="finalisation"),
    )
    assert gauge.served == 6 and gauge.most == 1


async def test_a_failed_file_stops_the_reads_of_the_rest(server):
    server.blobs["2"] = 404
    with pytest.raises(UpstreamError, match="may have renamed"):
        await client.search_projects()
    assert set(server.requests) == {"2"}


# --- second review: counts, notes and refusals ------------------------------------------


async def test_undated_projects_are_counted_only_if_they_pass_every_other_filter(server):
    # P017998001 (Syria) has no start date. It failed the query "Niger" but was counted
    # as "otherwise matching" because the date test ran before the text test.
    niger = await client.search_projects(query="Niger", start_year=2021, end_year=2021)
    assert niger.total_matches == 0
    assert not any("otherwise matching" in note for note in niger.notes)
    # A project that does pass the query and the country is still counted.
    syria = await client.search_projects(query="Syria", start_year=2021, end_year=2021)
    assert syria.total_matches == 0
    assert any("1 project(s) otherwise matching" in note for note in syria.notes)
    by_country = await client.search_projects(country="SY", start_year=2021, end_year=2021)
    assert any("1 project(s) otherwise matching" in note for note in by_country.notes)
    summary = await client.summarize(query="Niger", start_year=2021, end_year=2021)
    assert not any("otherwise matching" in note for note in summary.notes)


async def test_a_place_note_with_a_status_says_what_was_read(server):
    # Iraq (IQ) is in a closed project only: reading the implementation file alone, the
    # note must not claim that GAC's projects do not use the code.
    implementation = await client.search_projects(country="IQ", status="implementation")
    assert implementation.total_matches == 0
    (note,) = [n for n in implementation.notes if "IQ Iraq" in n]
    assert "with status Implementation" in note and "do not use" not in note
    assert "another status may list it" in note
    french = await client.summarize(country="IQ", status="implementation", lang="fr")
    assert any("à l'état Actif" in n and "IQ Iraq" in n for n in french.notes)
    # Over every file the code is listed and there is no note; a code no file lists keeps
    # the whole-files wording.
    assert not any("IQ Iraq" in n for n in (await client.search_projects(country="IQ")).notes)
    closed = await client.search_projects(country="IQ", status="closed")
    assert closed.total_matches == 1 and not any("IQ Iraq" in n for n in closed.notes)
    france = await client.search_projects(country="FR")
    assert any("do not use it" in n for n in france.notes)


async def test_get_project_reads_files_one_at_a_time_and_stops_at_the_one_it_wants(server):
    # A project in file 2 needs one download, not six; one in file 4 needs three (2, 3, 4).
    first = await client.get_project("P006742001")
    assert first.project_number == "P006742001" and set(server.requests) == {"2"}
    assert not first.provenance.cached
    later = await client.get_project("M013696001")
    assert later.provenance.cached is False and set(server.requests) == {"2", "3", "4"}
    again = await client.get_project("M013696001")
    assert again.provenance.cached and server.requests == Counter({"2": 1, "3": 1, "4": 1})
    # An unknown project has to read them all, and still says how many it looked through.
    with pytest.raises(NotFound, match="among the 11"):
        await client.get_project("P999999999")
    assert set(server.requests) == set(constants.FILES)


async def test_get_project_downloads_one_file_at_a_time_on_a_cold_cache(gauge):
    await client.get_project("M012632001")
    assert gauge.served == 6 and gauge.most == 1


async def test_country_and_region_together_say_they_are_alternatives(server):
    both = await client.search_projects(country="HT", region="Africa")
    # Haiti's three projects, and the two that list region 298 (one of them at 0 %).
    assert both.total_matches == 5
    assert both.filters["country"] == "HT Haiti"
    assert both.filters["region"] == "298 Africa, regional"
    assert "list the country or the region (or both)" in both.filters["country_or_region"]
    french = await client.summarize(country="HT", region="Africa", lang="fr")
    assert "le pays ou la région (ou les deux)" in french.filters["country_or_region"]
    # One of the two alone has no such line.
    assert "country_or_region" not in (await client.search_projects(country="HT")).filters
    assert "country_or_region" not in (await client.search_projects(region="Africa")).filters
    # The tool's own description says so too.
    assert "both together keep projects that list either" in " ".join(
        (tools.gac_aid_search_projects.__doc__ or "").split()
    )


@pytest.mark.parametrize(
    ("code", "listed"),
    [
        ("15139", "15130 Legal and judicial development"),
        ("1513099", "1513010 Fight against transnational organised crime"),
        ("99999", None),
        ("999", None),
    ],
)
async def test_a_sector_code_in_neither_list_is_refused_with_a_hint(server, code, listed):
    with pytest.raises(InvalidInput, match="matches no project") as refused:
        await client.search_projects(sector=code)
    with pytest.raises(InvalidInput, match="matches no project"):
        await client.summarize(sector=code)
    message = str(refused.value)
    assert (listed in message) if listed else ("Try words of a sector's name" in message)
    assert not server.requests  # refused before any file is read
    with pytest.raises(InvalidInput, match="ne correspond à aucun projet"):
        await client.search_projects(sector=code, lang="fr")


async def test_known_sector_codes_are_still_accepted(server):
    # Five digits, GAC's seven, its own five-digit codes and a category: all in the lists.
    for code in ("12220", "1520010", "15296", "122"):
        assert (await client.search_projects(sector=code, limit=1)).filters["sector"]
    # Every code that a fixture project carries is in the lists, so none is refused.
    for key in constants.FILES:
        for record in parse.parse_file(body(key), key)["activities"]:
            for sector, _, _ in record["sectors"]:
                client._resolve_sector(sector, "en")
