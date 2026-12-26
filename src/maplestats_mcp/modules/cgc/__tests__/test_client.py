"""Tests on CSV extracts shaped like the real CGC files (checked 2026-09-26).

Each fixture copies a quirk seen live: the header layouts of 2026-27,
2017-18 and the French 2025-26 file, thousands separators, "(0.4)" and "."
values, rows out of week order, national rows with no region, the French
2014-15 date format, Windows-1252 text, and the site's HTTP 200 "page not
found" answer for a missing file.
"""

from __future__ import annotations

import threading
from datetime import date

import httpx
import pytest

from maplestats_mcp.modules.cgc import client, constants
from maplestats_mcp.shared import cache as cache_module
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError, UpstreamUnavailable

TODAY = date(2026, 9, 26)

# 2026-27 layout: quoted Title Case header; the file does not keep week order.
CURRENT = """\
"Crop Year","Grain Week","Week Ending Date","worksheet","metric","period","grain","grade","Region","Ktonnes"
"2026-2027",2,"16/08/2026","Primary","Deliveries","Current Week","Canola",,"Manitoba",20.5
"2026-2027",1,"09/08/2026","Primary","Deliveries","Current Week","Canola",,"Manitoba",10
"2026-2027",1,"09/08/2026","Primary","Deliveries","Current Week","Canola",,"Saskatchewan",30.25
"2026-2027",1,"09/08/2026","Primary","Deliveries","Crop Year","Canola",,"Manitoba",10
"2026-2027",1,"09/08/2026","Primary","Deliveries","Current Week","Wheat",,"Manitoba",
"2026-2027",1,"09/08/2026","Process","Producer Deliveries","Current Week","Canola",,"",150.2
"2026-2027",2,"16/08/2026","Primary","Deliveries","Current Week","Canola",,"Saskatchewan",40
"2026-2027",2,"16/08/2026","Primary","Stocks","Current Week","Canola",,"Manitoba",99
"2026-2027",2,"16/08/2026","Terminal Exports","Exports","Crop Year","Wheat","No.1 CW RS","Vancouver",12.5
"2026-2027",2,"16/08/2026","Terminal Exports","Exports","Crop Year","Peas","All grades combined","Vancouver",3
"""

# 2017-18 to 2023-24 layout: grain_week first, thousands separators,
# a negative adjustment in brackets and "." for a blank cell.
OLD = """\
grain_week,crop_year,week_ending_date,worksheet,metric,period,grain,grade,region,Ktonnes
1,2017-2018,06/08/2017,Terminal Stocks,Stocks,Current Week,Wheat,No.1 CW RS,Vancouver,"1,191.10"
1,2017-2018,06/08/2017,Terminal Stocks,Stocks,Current Week,Wheat,No.2 CW RS,Vancouver,(0.4)
2,2017-2018,13/08/2017,Terminal Stocks,Stocks,Current Week,Wheat,No.1 CW RS,Vancouver,.
"""

# French 2025-26: Windows-1252, headers that lost their accented letters.
FRENCH = (
    '"Campagne Agricole","Semaine","le semaine se terminant","Silo Agr","Activit",'
    '"periode","grain","grade","region","Ktonnes"\r\n'
    '"2025-2026",1,"10/08/2025","Silos primaires","Livraisons","Semaine en cours",'
    '"Blé",,"Manitoba",1.5\r\n'
    '"2025-2026",1,"10/08/2025","Silos primaires","Livraisons","Semaine en cours",'
    '"Blé",,"Colombie britannique",0.5\r\n'
).encode("cp1252")

# French 2014-15 writes week-ending dates as 10AUG2014.
FRENCH_2014 = (
    '"Campagne Agricole","Semaine","le semaine se terminant","Silo Agréé","Activité",'
    '"periode","grain","grade","region","Ktonnes"\r\n'
    "2014-2015,1,10AUG2014,Grains Fourrager,Livraisons,Semaine en cours,Orge,,Alberta,3.5\r\n"
).encode("cp1252")

NOT_FOUND_PAGE = (
    "<!DOCTYPE html>\n<html><head><title>We couldn't find that Web page (Error 404) / "
    "Nous ne pouvons trouver cette page Web (Erreur 404)</title></head></html>"
)

EXPORTS = (
    "Year,Month,Grain,Grade,Ktonnes,Elevator,Region,Global_region,Destination\r\n"
    "2024,July,Wheat,No.1 CW RS,100.5,TERMINALS,Vancouver,Asia,Japan\r\n"
    "2024,August,Wheat,No.1 CW RS,200.000000,TERMINALS,Vancouver,Asia,Japan\r\n"
    "2024,August,Wheat,No.2 CW RS,50,TERMINALS,Vancouver,Asia,China P.R.\r\n"
    "2025,January,Canola,No.1 CANADA,300.25,TERMINALS,Vancouver,Asia,China P.R.\r\n"
    "2025,February,Lentil,--,1.5,CONTAINER,Unlicensed,Eastern Europe,Türkiye\r\n"
    "2025,March,Peas,All grades combined,2,PRIMARY,Prairie Elevators,,Not Specified\r\n"
).encode("cp1252")

EXPORTS_FR = (
    "Annee,Mois,Grain,Grade,Ktonnes,Silo_a_grains,Secteur,Region_du_Monde,Destination\r\n"
    "2025,février,Blé,AUTRE,52.5,Silos Terminaux,Vancouver,Asie,Japon\r\n"
    "2025,août,Blé,AUTRE,7.5,Silos Terminaux,Vancouver,Asie,Japon\r\n"
    # The live French file names some countries two ways (2026-09-26).
    "2013,mars,Blé,AUTRE,4,Silos Terminaux,Vancouver,Asie,Viet-Nam\r\n"
    "2024,mars,Blé,AUTRE,6,Silos Terminaux,Vancouver,Asie,Vietnam\r\n"
    "2024,mai,Canola,AUTRE,9,Silos Terminaux,Vancouver,Asie,R.P. de Chine\r\n"
    "2024,mai,Blé,AUTRE,1,Silos Terminaux,Saint-Laurent,Afrique,Côte d'Ivoire\r\n"
).encode("cp1252")


MAINTENANCE_PAGE = (
    "<!DOCTYPE html>\n<html><head><title>Site maintenance</title></head>"
    "<body>The Canadian Grain Commission site is being updated. Please come back later.</body>"
    "</html>"
)


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    cache_module._caches.clear()
    monkeypatch.setattr(client, "_today", lambda: TODAY)
    yield


def _weekly(start: int, lang: str = "en") -> str:
    return client.weekly_url(start, lang)  # type: ignore[arg-type]


def test_urls_follow_the_site_layout():
    # As linked from the statistics pages of canada.ca on 2026-12-25; its files are renamed
    # from 2025-26, and the crop years before 2018-19 are only on the old site.
    files = "https://www.canada.ca/content/dam/cgc-ccg/documents/statistiques-statistics/"
    english = files + "grain-statistics-weekly/"
    french = files + "statistiques-hebdomadaires-grains/"
    assert _weekly(2026) == english + "2026-2027/grain-stats-weekly-2026-2027.csv"
    assert _weekly(2025) == english + "2025-2026/grain-stats-weekly-2025-2026.csv"
    assert _weekly(2024) == english + "2024-2025/grain-statistics-weekly-2024-2025.csv"
    assert _weekly(2018) == english + "2018-2019/grain-statistics-weekly-2018-2019.csv"
    assert _weekly(2026, "fr") == french + "2026-2027/stat-hebdo-grains-2026-2027.csv"
    assert _weekly(2024, "fr") == french + "2024-2025/gsw-shg-fr.csv"
    assert _weekly(2018, "fr") == french + "2018-2019/gsw-shg-fr.csv"
    old = "https://www.grainscanada.gc.ca/"
    assert _weekly(2017) == (
        old + "en/grain-research/statistics/grain-statistics-weekly/2017-18/csv/gsw-shg-en.csv"
    )
    assert _weekly(2013, "fr") == (
        old + "fr/recherche-donnees/statistiques/statistique-hebdomadaire/13-14/gsw-shg-fr.csv"
    )


async def test_a_passing_redirect_is_asked_again(httpx_mock):
    httpx_mock.add_response(url=_weekly(2026), status_code=302)
    httpx_mock.add_response(url=_weekly(2026), text=CURRENT)
    assert (await client.describe_weekly()).latest_week == 2


async def test_a_lasting_redirect_is_unavailable_and_does_not_fall_back(httpx_mock):
    httpx_mock.add_response(url=_weekly(2026), status_code=302, is_reusable=True)
    with pytest.raises(UpstreamUnavailable, match="HTTP 302"):
        await client.describe_weekly()
    assert len(httpx_mock.get_requests()) == constants.DOWNLOAD_PASSES


async def test_default_falls_back_on_the_404_of_canada_ca(httpx_mock):
    httpx_mock.add_response(url=_weekly(2026), status_code=404)
    httpx_mock.add_response(url=_weekly(2025), text=CURRENT.replace("2026-2027", "2025-2026"))
    assert (await client.describe_weekly()).crop_year == "2025-26"


@pytest.mark.parametrize(
    ("value", "start"),
    [("2025-26", 2025), ("2025-2026", 2025), ("25-26", 2025), ("2026", 2026), (2013, 2013)],
)
def test_crop_year_forms(value, start):
    assert client.parse_crop_year(value) == start


@pytest.mark.parametrize("value", ["2025-27", "2012-13", "2027-28", "last year"])
def test_bad_crop_years(value):
    with pytest.raises(InvalidInput):
        client.parse_crop_year(value)


def test_current_crop_year_turns_in_august():
    assert client.current_crop_year(date(2026, 7, 31)) == 2025
    assert client.current_crop_year(date(2026, 8, 1)) == 2026


@pytest.mark.parametrize(
    ("raw", "value"),
    [("1,191.10", 1191.1), ("(0.4)", -0.4), (".", None), ("", None), ("0", 0.0), ("12", 12.0)],
)
def test_numbers(raw, value):
    assert client.parse_number(raw) == value


@pytest.mark.parametrize(
    ("raw", "day"),
    [
        ("09/08/2026", date(2026, 8, 9)),
        ("11/8/2013", date(2013, 8, 11)),
        ("10AUG2014", date(2014, 8, 10)),
        ("2026-10-03", date(2026, 10, 3)),
        ("soon", None),
    ],
)
def test_dates(raw, day):
    assert client.parse_date(raw) == day


async def test_describe_current_crop_year(httpx_mock):
    httpx_mock.add_response(url=_weekly(2026), text=CURRENT)
    result = await client.describe_weekly()
    assert result.crop_year == "2026-27"
    assert result.latest_week == 2 and result.latest_week_ending == date(2026, 8, 16)
    assert [w.week for w in result.weeks] == [1, 2]
    sheets = {w.worksheet: w for w in result.worksheets}
    assert sheets["Primary"].metrics == ["Deliveries", "Stocks"]
    assert sheets["Primary"].periods == ["Current Week", "Crop Year"]
    assert sheets["Process"].has_national_rows and not sheets["Primary"].has_national_rows
    assert sheets["Terminal Exports"].grades_total == 2
    assert result.available_crop_years[0] == "2013-14"
    assert result.available_crop_years[-1] == "2026-27"
    assert result.provenance.as_of is not None and result.provenance.source.startswith("cgc")


async def test_query_rows_in_week_order(httpx_mock):
    httpx_mock.add_response(url=_weekly(2026), text=CURRENT)
    result = await client.query_weekly(
        "primary", metric="deliveries", period="Current Week", grain="canola"
    )
    assert [(r.week, r.region, r.ktonnes) for r in result.rows] == [
        (1, "Manitoba", 10.0),
        (1, "Saskatchewan", 30.25),
        (2, "Manitoba", 20.5),
        (2, "Saskatchewan", 40.0),
    ]
    assert result.rows[0].week_ending == date(2026, 8, 9)
    assert result.filters == {
        "metric": ["deliveries"],
        "period": ["Current Week"],
        "grain": ["canola"],
    }


async def test_blank_cell_and_national_row(httpx_mock):
    httpx_mock.add_response(url=_weekly(2026), text=CURRENT)
    wheat = await client.query_weekly("Primary", grain="Wheat")
    assert wheat.rows[0].ktonnes is None
    cached = await client.query_weekly("Process")
    assert cached.rows[0].region is None and cached.rows[0].ktonnes == 150.2
    assert cached.provenance.cached


async def test_group_by_sums_and_counts_blanks(httpx_mock):
    httpx_mock.add_response(url=_weekly(2026), text=CURRENT)
    result = await client.query_weekly(
        "Primary",
        metric="Deliveries",
        period="Current Week",
        group_by=["grain"],
        week_to=1,
    )
    by_grain = {r.grain: r for r in result.rows}
    assert by_grain["Canola"].ktonnes == 40.25 and by_grain["Canola"].cells == 2
    assert by_grain["Canola"].region is None and by_grain["Canola"].worksheet == "Primary"
    assert by_grain["Wheat"].ktonnes is None and by_grain["Wheat"].blank_cells == 1


async def test_group_by_refuses_to_mix_periods_or_metrics(httpx_mock):
    httpx_mock.add_response(url=_weekly(2026), text=CURRENT)
    with pytest.raises(InvalidInput, match="period"):
        await client.query_weekly("Primary", metric="Deliveries", group_by=["grain"])
    with pytest.raises(InvalidInput, match="metric"):
        await client.query_weekly("Primary", period="Current Week", group_by=["grain"])
    mixed = await client.query_weekly("Primary", group_by=["grain", "metric", "period"])
    assert {(r.metric, r.period) for r in mixed.rows} >= {("Stocks", "Current Week")}


async def test_unknown_values_list_the_choices(httpx_mock):
    httpx_mock.add_response(url=_weekly(2026), text=CURRENT)
    with pytest.raises(InvalidInput, match="'Canola'"):
        await client.query_weekly("Primary", grain="Barley")
    with pytest.raises(InvalidInput, match="Terminal Exports"):
        await client.query_weekly("Elevators")
    with pytest.raises(InvalidInput):
        await client.query_weekly("Primary", group_by=["province"])  # type: ignore[list-item]
    with pytest.raises(InvalidInput):
        await client.query_weekly("Primary", limit=0)


async def test_latest_week_and_truncation_keep_the_newest(httpx_mock):
    httpx_mock.add_response(url=_weekly(2026), text=CURRENT)
    latest = await client.query_weekly("Primary", latest_week_only=True)
    assert {r.week for r in latest.rows} == {2}
    capped = await client.query_weekly("Primary", metric="Deliveries", limit=2)
    assert capped.truncated and capped.total_matched == 6
    assert [r.week for r in capped.rows] == [2, 2]
    assert capped.provenance.limits and "latest 2 of 6" in capped.provenance.limits


async def test_old_layout_and_number_formats(httpx_mock):
    httpx_mock.add_response(url=_weekly(2017), text=OLD)
    result = await client.query_weekly("Terminal Stocks", crop_year="2017-18")
    assert [r.ktonnes for r in result.rows] == [1191.1, -0.4, None]
    assert result.rows[0].grade == "No.1 CW RS"
    summed = await client.query_weekly("Terminal Stocks", crop_year="2017", group_by=["grain"])
    assert [(r.week, r.ktonnes) for r in summed.rows] == [(1, 1190.7), (2, None)]


async def test_french_file(httpx_mock):
    httpx_mock.add_response(url=_weekly(2025, "fr"), content=FRENCH)
    result = await client.query_weekly(
        "silos primaires", crop_year="2025-26", lang="fr", grain="ble", group_by=["grain"]
    )
    assert result.lang == "fr" and result.worksheet == "Silos primaires"
    assert [(r.grain, r.metric, r.ktonnes) for r in result.rows] == [("Blé", None, 2.0)]


async def test_french_2014_dates(httpx_mock):
    httpx_mock.add_response(url=_weekly(2014, "fr"), content=FRENCH_2014)
    result = await client.describe_weekly("2014-15", lang="fr")
    assert result.weeks[0].week_ending == date(2014, 8, 10)
    assert result.worksheets[0].metrics == ["Livraisons"]


async def test_missing_file_is_a_soft_404(httpx_mock):
    httpx_mock.add_response(url=_weekly(2015), text=NOT_FOUND_PAGE)
    with pytest.raises(NotFound):
        await client.describe_weekly("2015-16")


async def test_default_falls_back_before_week_one(httpx_mock, monkeypatch):
    monkeypatch.setattr(client, "_today", lambda: date(2026, 8, 3))
    httpx_mock.add_response(url=_weekly(2026), text=NOT_FOUND_PAGE)
    httpx_mock.add_response(url=_weekly(2025), text=CURRENT.replace("2026-2027", "2025-2026"))
    result = await client.describe_weekly()
    assert result.crop_year == "2025-26"


async def test_handshake_failures_are_retried(httpx_mock):
    for _ in range(4):
        httpx_mock.add_exception(httpx.ConnectError(""), url=_weekly(2026))
    httpx_mock.add_response(url=_weekly(2026), text=CURRENT)
    result = await client.describe_weekly("2026-27")
    assert result.latest_week == 2


async def test_unreachable_host_is_unavailable(httpx_mock):
    httpx_mock.add_exception(httpx.ConnectError(""), url=_weekly(2026), is_reusable=True)
    with pytest.raises(UpstreamUnavailable, match="ConnectError"):
        await client.describe_weekly("2026-27")


async def test_http_404_is_not_found(httpx_mock):
    httpx_mock.add_response(url=_weekly(2016), status_code=404)
    with pytest.raises(NotFound):
        await client.describe_weekly("2016-17")


async def test_exports_describe(httpx_mock):
    httpx_mock.add_response(url=constants.EXPORTS_URL_EN, content=EXPORTS)
    result = await client.describe_exports()
    assert result.first_month == "2024-07" and result.latest_month == "2025-03"
    assert "Türkiye" in result.destinations
    assert result.elevators == ["CONTAINER", "PRIMARY", "TERMINALS"]
    assert result.global_regions == ["Asia", "Eastern Europe"]  # blank dropped
    assert result.provenance.limits is None


async def test_exports_rows_dropped_are_counted(httpx_mock):
    body = EXPORTS + b"2025,Smarch,Wheat,X,1,PRIMARY,Prairie Elevators,Asia,Japan\r\n"
    body += b"2025,March,Wheat,X,,PRIMARY,Prairie Elevators,Asia,Japan\r\n2025,March\r\n\r\n"
    httpx_mock.add_response(url=constants.EXPORTS_URL_EN, content=body)
    result = await client.query_exports(grain="wheat")
    assert "unreadable year, month or tonnage: 3" in (result.provenance.limits or "")


async def test_exports_raw_rows(httpx_mock):
    httpx_mock.add_response(url=constants.EXPORTS_URL_EN, content=EXPORTS)
    result = await client.query_exports(grain="wheat", destination=["japan", "china p.r."])
    assert [(r.period, r.destination, r.ktonnes) for r in result.rows] == [
        ("2024-07", "Japan", 100.5),
        ("2024-08", "Japan", 200.0),
        ("2024-08", "China P.R.", 50.0),
    ]
    assert result.total_ktonnes == 350.5 and result.rows[0].cells is None


async def test_exports_crop_year_and_covered_months(httpx_mock):
    httpx_mock.add_response(url=constants.EXPORTS_URL_EN, content=EXPORTS)
    result = await client.query_exports(frequency="crop_year", group_by=["grain"])
    rows = {(r.period, r.grain): r for r in result.rows}
    # July 2024 belongs to crop year 2023-24; August 2024 on to 2024-25.
    assert rows[("2023-24", "Wheat")].ktonnes == 100.5
    assert rows[("2024-25", "Wheat")].ktonnes == 250.0
    assert rows[("2024-25", "Wheat")].cells == 2
    # The file covers Aug 2024, Jan, Feb and Mar 2025 in that crop year,
    # whether or not wheat moved in each of them.
    assert rows[("2024-25", "Wheat")].months == 4
    assert rows[("2023-24", "Wheat")].year is None
    yearly = await client.query_exports(frequency="year", year_from=2025)
    assert [(r.period, r.ktonnes, r.months) for r in yearly.rows] == [("2025", 303.75, 3)]
    # year_from cuts crop year 2024-25 to January-March 2025.
    bounded = await client.query_exports(frequency="crop_year", year_from=2025)
    assert [(r.period, r.months) for r in bounded.rows] == [("2024-25", 3)]
    assert "Open Government Licence - Canada" in (bounded.provenance.licence or "")
    assert "Licence" not in (bounded.provenance.freshness or "")
    with pytest.raises(InvalidInput, match="year_from"):
        await client.query_exports(frequency="year", year_from=2025, year_to=2024)


async def test_exports_filters_and_limits(httpx_mock):
    httpx_mock.add_response(url=constants.EXPORTS_URL_EN, content=EXPORTS)
    with pytest.raises(InvalidInput, match="Japan"):
        await client.query_exports(destination="Atlantis")
    with pytest.raises(InvalidInput):
        await client.query_exports(group_by=["port"])  # type: ignore[list-item]
    capped = await client.query_exports(limit=2)
    assert capped.truncated and [r.period for r in capped.rows] == ["2025-02", "2025-03"]
    assert capped.total_ktonnes == 654.25


async def test_french_exports(httpx_mock):
    httpx_mock.add_response(url=constants.EXPORTS_URL_FR, content=EXPORTS_FR)
    result = await client.query_exports(
        lang="fr", grain="Ble", destination="japon", frequency="crop_year", group_by=["grain"]
    )
    assert [(r.period, r.grain, r.ktonnes) for r in result.rows] == [
        ("2024-25", "Blé", 52.5),
        ("2025-26", "Blé", 7.5),
    ]
    assert result.rows[0].months == 1


async def test_french_spellings_hyphens_apostrophes_and_suggestions(httpx_mock):
    httpx_mock.add_response(url=constants.EXPORTS_URL_FR, content=EXPORTS_FR)
    vietnam = await client.query_exports(lang="fr", destination="Vietnam")
    assert sorted(r.destination or "" for r in vietnam.rows) == ["Viet-Nam", "Vietnam"]
    assert vietnam.total_ktonnes == 10.0
    ivory = await client.query_exports(
        lang="fr", destination="cote d\u2019ivoire", region="Saint Laurent"
    )
    assert [r.ktonnes for r in ivory.rows] == [1.0]
    # "Chine" is an alias for the file's "R.P. de Chine" (it used to be
    # refused); the unit follows the language.
    china = await client.query_exports(lang="fr", destination="Chine")
    assert {r.destination for r in china.rows} == {"R.P. de Chine"}
    assert china.unit == "milliers de tonnes"
    with pytest.raises(InvalidInput, match=r"vouliez-vous dire 'R\.P\. de Chine'"):
        await client.query_exports(lang="fr", destination="de Chi")
    httpx_mock.add_response(url=_weekly(2025, "fr"), content=FRENCH)
    weekly = await client.query_weekly(
        "Silos-Primaires", crop_year="2025-26", lang="fr", region="Colombie-Britannique"
    )
    assert [(r.region, r.ktonnes) for r in weekly.rows] == [("Colombie britannique", 0.5)]


async def test_french_provenance_errors_and_unit(httpx_mock):
    httpx_mock.add_response(url=_weekly(2025, "fr"), content=FRENCH)
    weekly = await client.query_weekly("Silos primaires", crop_year="2025-26", lang="fr", limit=1)
    assert weekly.unit == "milliers de tonnes"
    prov = weekly.provenance
    assert "Hebdomadaire\xa0: le fichier" in (prov.freshness or "")
    assert "Licence du gouvernement ouvert – Canada" in (prov.licence or "")
    assert "lignes les plus récentes sur 2" in (prov.limits or "")
    with pytest.raises(InvalidInput, match=r"^Entrée invalide\xa0: cgc\xa0: aucune valeur 'Orge'"):
        await client.query_weekly("Silos primaires", crop_year="2025-26", lang="fr", grain="Orge")
    with pytest.raises(InvalidInput, match="campagne agricole"):
        client.parse_crop_year("2025-27", lang="fr")
    with pytest.raises(InvalidInput, match="est postérieur à week_to"):
        await client.query_weekly(
            "Silos primaires", crop_year="2025-26", lang="fr", week_from=3, week_to=1
        )
    httpx_mock.add_response(url=_weekly(2015, "fr"), text=NOT_FOUND_PAGE)
    with pytest.raises(NotFound, match="«\xa0page introuvable\xa0»"):
        await client.describe_weekly("2015-16", lang="fr")
    httpx_mock.add_response(url=constants.EXPORTS_URL_FR, content=EXPORTS_FR)
    exports = await client.describe_exports(lang="fr")
    assert exports.unit == "milliers de tonnes"
    assert "Mensuelle" in (exports.provenance.freshness or "")
    with pytest.raises(InvalidInput, match="frequency doit valoir"):
        await client.query_exports(lang="fr", frequency="week")  # type: ignore[arg-type]


async def test_english_messages_are_unchanged(httpx_mock):
    httpx_mock.add_response(url=_weekly(2026), text=CURRENT)
    result = await client.query_weekly("Primary", limit=1)
    assert result.unit == "thousand tonnes"
    assert result.provenance.freshness == (
        "Weekly: the crop year's file is replaced each Thursday with the grain week "
        "that ended the previous Sunday."
    )
    assert result.provenance.licence and result.provenance.licence.startswith(
        "Open Government Licence"
    )
    with pytest.raises(InvalidInput, match=r"^cgc: no grain 'Barley' here; values are: "):
        await client.query_weekly("Primary", grain="Barley")
    with pytest.raises(InvalidInput, match=r"^week_from \(3\) is after week_to \(1\)"):
        await client.query_weekly("Primary", week_from=3, week_to=1)
    with pytest.raises(InvalidInput, match=r"^cgc: crop_year 'last year' should look like"):
        client.parse_crop_year("last year")


def test_keep_latest_drops_oldest_periods_first():
    rows = [("w1", "a"), ("w1", "b"), ("w2", "c"), ("w2", "d"), ("w3", "e")]
    assert client.keep_latest(rows, 3, lambda r: r[0]) == [("w2", "c"), ("w2", "d"), ("w3", "e")]
    assert client.keep_latest(rows, 2, lambda r: r[0]) == [("w2", "c"), ("w3", "e")]
    assert client.keep_latest(rows, 9, lambda r: r[0]) == rows


async def test_exports_largest_first_within_a_period(httpx_mock):
    httpx_mock.add_response(url=constants.EXPORTS_URL_EN, content=EXPORTS)
    result = await client.query_exports(
        frequency="crop_year", group_by=["destination"], year_from=2024, limit=2
    )
    assert [(r.period, r.destination) for r in result.rows] == [
        ("2024-25", "China P.R."),
        ("2024-25", "Japan"),
    ]
    assert result.truncated and result.total_matched == 5


class _CountingStream(httpx.AsyncByteStream):
    """A body with no Content-Length that counts the chunks the client pulled."""

    def __init__(self, chunks: int, size: int) -> None:
        self.chunks, self.size, self.pulled = chunks, size, 0

    async def __aiter__(self):
        for _ in range(self.chunks):
            self.pulled += 1
            yield b"x" * self.size


async def test_oversized_file_stops_at_the_cap_instead_of_loading_it(httpx_mock, monkeypatch):
    monkeypatch.setattr(constants, "MAX_FILE_BYTES", 1_000)
    body = _CountingStream(chunks=50, size=500)
    httpx_mock.add_response(url=_weekly(2026), stream=body)
    with pytest.raises(UpstreamError, match="larger than this tool reads"):
        await client.describe_weekly("2026-27")
    assert body.pulled <= 3


async def test_streamed_file_keeps_its_last_modified_header(httpx_mock):
    modified = "Thu, 24 Sep 2026 15:00:00 GMT"
    httpx_mock.add_response(url=_weekly(2026), text=CURRENT, headers={"Last-Modified": modified})
    result = await client.describe_weekly("2026-27")
    assert f"Last-Modified: {modified}" in (result.provenance.freshness or "")


async def test_a_maintenance_page_is_unavailable_and_does_not_fall_back(httpx_mock, monkeypatch):
    # Only the site's "Error 404" page means a missing file. A maintenance page answered with
    # HTTP 200 was read as one too, so a default query in early August (or any week) fell back
    # to the previous crop year and returned its data as the latest.
    monkeypatch.setattr(client, "_today", lambda: date(2026, 8, 3))
    httpx_mock.add_response(url=_weekly(2026), text=MAINTENANCE_PAGE)
    httpx_mock.add_response(
        url=_weekly(2025), text=CURRENT.replace("2026-2027", "2025-2026"), is_optional=True
    )
    with pytest.raises(UpstreamUnavailable, match="maintenance"):
        await client.describe_weekly()
    assert [str(r.url) for r in httpx_mock.get_requests()] == [_weekly(2026)]


async def test_a_not_found_page_with_a_long_head_still_means_a_missing_file(
    httpx_mock, monkeypatch
):
    # The title sat past the first 4 KB of the page (inline styles and scripts), so every
    # missing file read as "unavailable" and the early-August fall-back stopped working.
    monkeypatch.setattr(client, "_today", lambda: date(2026, 8, 3))
    long_head = "<style>" + "a{color:red}" * 1500 + "</style>"
    assert len(long_head) > 16 * 1024
    page = NOT_FOUND_PAGE.replace("<head>", f"<head>{long_head}")
    httpx_mock.add_response(url=_weekly(2026), text=page)
    httpx_mock.add_response(url=_weekly(2025), text=CURRENT.replace("2026-2027", "2025-2026"))
    result = await client.describe_weekly()
    assert result.crop_year == "2025-26"


async def test_a_maintenance_page_is_unavailable_in_french(httpx_mock):
    httpx_mock.add_response(url=_weekly(2026, "fr"), text=MAINTENANCE_PAGE)
    with pytest.raises(UpstreamUnavailable, match="page Web et non le fichier"):
        await client.describe_weekly("2026-27", lang="fr")


@pytest.mark.parametrize("status", [429, 503])
async def test_a_status_left_after_the_retries_is_unavailable(httpx_mock, status):
    httpx_mock.add_response(url=_weekly(2026), status_code=status, is_reusable=True)
    with pytest.raises(UpstreamUnavailable, match=f"HTTP {status}; try again shortly"):
        await client.describe_weekly("2026-27")


async def test_other_error_statuses_stay_upstream_errors(httpx_mock):
    httpx_mock.add_response(url=_weekly(2026), status_code=403)
    with pytest.raises(UpstreamError) as raised:
        await client.describe_weekly("2026-27")
    assert not isinstance(raised.value, UpstreamUnavailable)


@pytest.mark.parametrize(
    ("today", "start", "ttl"),
    [
        # Open year: the short lifetime.
        (date(2026, 9, 26), 2026, constants.CURRENT_WEEKLY_TTL_SECONDS),
        (date(2026, 7, 31), 2025, constants.CURRENT_WEEKLY_TTL_SECONDS),
        # The year that just ended is still being replaced (its last week) through August.
        (date(2026, 8, 1), 2025, constants.CURRENT_WEEKLY_TTL_SECONDS),
        (date(2026, 8, 31), 2025, constants.CURRENT_WEEKLY_TTL_SECONDS),
        # From September it, and every older year, is past.
        (date(2026, 9, 1), 2025, constants.PAST_WEEKLY_TTL_SECONDS),
        (date(2026, 8, 12), 2024, constants.PAST_WEEKLY_TTL_SECONDS),
        (date(2027, 2, 1), 2025, constants.PAST_WEEKLY_TTL_SECONDS),
    ],
)
def test_weekly_ttl_keeps_the_previous_year_short_through_august(today, start, ttl):
    assert client.weekly_ttl(start, today) == ttl


@pytest.mark.parametrize(
    ("today", "ttl"),
    [
        (date(2026, 8, 12), constants.CURRENT_WEEKLY_TTL_SECONDS),
        (date(2026, 9, 12), constants.PAST_WEEKLY_TTL_SECONDS),
    ],
)
async def test_previous_crop_year_is_cached_for_the_ttl_of_its_time(
    httpx_mock, monkeypatch, today, ttl
):
    # In August the old year's file was cached for 7 days, so its last grain week (posted
    # the Thursday after the year ended) was missed for a week.
    monkeypatch.setattr(client, "_today", lambda: today)
    httpx_mock.add_response(url=_weekly(2025), text=CURRENT.replace("2026-2027", "2025-2026"))
    await client.describe_weekly("2025-26")
    assert f"cgc:weekly:{_weekly(2025)}" in cache_module._caches[ttl]


async def test_files_are_read_off_the_event_loop(httpx_mock, monkeypatch):
    # On the event loop, one weekly file held up every other request for 1.9 s (2026-12-25).
    threads: list[str] = []

    def spy(name):
        real = getattr(client, name)

        def called(*args, **kwargs):
            threads.append(threading.current_thread().name)
            return real(*args, **kwargs)

        monkeypatch.setattr(client, name, called)

    spy("parse_weekly")
    spy("parse_exports")
    httpx_mock.add_response(url=_weekly(2026), text=CURRENT)
    httpx_mock.add_response(url=constants.EXPORTS_URL_EN, content=EXPORTS)
    await client.describe_weekly()
    await client.describe_exports()
    assert len(threads) == 2
    assert all(name.startswith("maple-parse") for name in threads)


# The labels of September 2026 (live 2026-12-26): containers under one, terminals under the other.
_KOREA = (
    "2026,August,Wheat,X,5,CONTAINER,Vancouver,Asia,South Korea\r\n"
    "2026,September,Wheat,X,12.5,CONTAINER,Vancouver,Asia,South Korea\r\n"
    "2026,September,Wheat,X,32.6,TERMINALS,Vancouver,Asia,Republic of Korea\r\n"
    "2026,September,Wheat,X,1,CONTAINER,Vancouver,Europe,Russian Federation\r\n"
).encode("cp1252")


@pytest.mark.parametrize("name", ["South Korea", "republic of korea"])
async def test_a_destination_under_two_labels_is_read_whole(httpx_mock, name):
    httpx_mock.add_response(url=constants.EXPORTS_URL_EN, content=EXPORTS + _KOREA)
    result = await client.query_exports(destination=name, frequency="year", group_by=[])
    assert [(r.period, r.ktonnes) for r in result.rows] == [("2026", 50.1)]
    limits = result.provenance.limits or ""
    assert "'Republic of Korea' + 'South Korea'" in limits
    russia = await client.query_exports(destination="Russia")
    assert russia.total_ktonnes == 1.0
    assert "several labels" not in (russia.provenance.limits or "")
    markets = await client.query_exports(frequency="year", group_by=["destination"])
    assert "'Republic of Korea' + 'South Korea'" in (markets.provenance.limits or "")
    grains = await client.query_exports(frequency="year", group_by=["grain"])
    assert "several labels" not in (grains.provenance.limits or "")
