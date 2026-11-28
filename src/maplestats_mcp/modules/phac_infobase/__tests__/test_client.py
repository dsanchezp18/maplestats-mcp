"""Tests on rows trimmed from live Health Infobase files (2026-09-26).

Each fixture reproduces a quirk seen live: suppressed cells ("Suppr.",
"X", "n/a", "n.d."), UTF-8 files with and without a BOM, Windows-1252
French files with decimal commas, the DOS code page 850 congenital
anomalies file, R row-number columns with an empty header, a ZIP member
with accents in its name, JSON nulls from the API, and missing files
that answer 302 to /404.html instead of 404.
"""

from __future__ import annotations

import io
import zipfile
from datetime import date

import httpx
import pytest

from maplestats_mcp.modules.phac_infobase import client, constants, tools
from maplestats_mcp.modules.phac_infobase.catalogue import BY_ID, DATASETS, TOPICS
from maplestats_mcp.shared import cache as cache_module
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError, UpstreamUnavailable

_LM = "Tue, 22 Sep 2026 13:25:27 GMT"
_HARMS_EN = BY_ID["opioid_stimulant_harms"]


@pytest.fixture(autouse=True)
def _clear_cache():
    cache_module._caches.clear()
    yield


def _url(path: str) -> str:
    return path if path.startswith("https://") else constants.BASE_URL + path


def _zip(name: str, body: bytes) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("README.txt", "Data on opioid- and stimulant-related harms")
        archive.writestr(name, body)
    return buffer.getvalue()


_HARMS_CSV = (
    "Substance,Source,Specific_Measure,Region,PRUID,Time_Period,Year_Quarter,"
    "Aggregator,Disaggregator,Unit,Value\n"
    "Opioids,Deaths,Overall numbers,Canada,1,By year,2022,,,Number,7525\n"
    "Opioids,Deaths,Overall numbers,Canada,1,By year,2023,,,Number,8083\n"
    "Opioids,Deaths,Overall numbers,Canada,1,By quarter,2026 Q1,,,Number,1180\n"
    "Opioids,Deaths,Overall numbers,Canada,1,By year,2026 (Jan to Mar),,,Number,1180\n"
    "Opioids,Deaths,Overall numbers,Nunavut,62,By year,2023,,,Number,Suppr.\n"
    "Opioids,Deaths,Overall numbers,Ontario,35,By year,2023,,,Number,2567\n"
    "Stimulants,Emergency Medical Services (EMS),Sex,Ontario,35,By year,2016,,Male,Number,n/a\n"
)


def _mock_harms(httpx_mock) -> None:
    httpx_mock.add_response(
        url=_url(_HARMS_EN.url_en),
        content=_zip("SubstanceHarmsData.csv", _HARMS_CSV.encode()),
        headers={"Last-Modified": _LM},
    )


async def test_harms_zip_filters_dates_geography_and_markers(httpx_mock):
    _mock_harms(httpx_mock)
    result = await client.query(
        "opioid_stimulant_harms",
        filters={"source": "deaths", "Unit": "Number", "Time_Period": "By year"},
        start="2023",
        end="2023",
    )
    assert result.geo_column == "Region" and result.date_column == "Year_Quarter"
    assert [r["Region"] for r in result.rows] == ["Canada", "Nunavut", "Ontario"]
    assert result.markers[0].value == "Suppr." and "suppressed" in result.markers[0].meaning
    assert result.provenance.as_of is not None and result.provenance.as_of.year == 2026
    assert result.total_rows == 7

    # "ON" resolves to Ontario; the cached file is reused.
    ontario = await client.query("opioid_stimulant_harms", geography="ON", columns=["value"])
    assert ontario.columns == ["Value"] and [r["Value"] for r in ontario.rows] == ["n/a", "2567"]
    assert ontario.provenance.cached

    # "2026 Q1" and "2026 (Jan to Mar)" both start in 2026; oldest first, most recent kept.
    recent = await client.query("opioid_stimulant_harms", geography="Canada", limit=2)
    assert [r["Year_Quarter"] for r in recent.rows] == ["2026 Q1", "2026 (Jan to Mar)"]
    assert recent.matching_rows == 4

    # A geography the file does not have is an error naming the ones it has.
    with pytest.raises(InvalidInput, match="Values: .*Ontario"):
        await client.query("opioid_stimulant_harms", geography="Atlantis")


async def test_french_zip_member_with_accents_in_cp1252(httpx_mock):
    body = (
        "Substance,Source,Mesure_Spéficique,Région,PRUID,Période_Temps,Année_Trimestre,"
        "Aggrégateur,Désaggrégateur,Unité,Valeur\n"
        "Opioïdes,Mortalité,Nombres totaux,Québec,24,Par année,2023,,,Nombre,n.d.\n"
        "Opioïdes,Mortalité,Nombres totaux,Canada,1,Par année,2023,,,Taux brut,21.2\n"
    ).encode("cp1252")
    httpx_mock.add_response(
        url=_url(_HARMS_EN.url_fr or ""), content=_zip("DonnéesMéfaitsSubstances.csv", body)
    )
    result = await client.query("opioid_stimulant_harms", geography="Quebec", lang="fr")
    assert result.geo_column == "Région" and result.date_column == "Année_Trimestre"
    assert result.rows[0]["Valeur"] == "n.d."
    assert result.markers[0].meaning == "non disponible"
    assert result.title.startswith("Décès")


async def test_french_harms_quarters_apostrophes_places_and_mas(httpx_mock):
    # Values as the live French file writes them (2026-09-26): quarters
    # "2025 T3", both apostrophes in Source, "Terre-Neuve et Labrador"
    # without its second hyphen, and "Mas." for suppressed cells.
    body = (
        "Substance,Source,Mesure_Spéficique,Région,PRUID,Période_Temps,Année_Trimestre,"
        "Aggrégateur,Désaggrégateur,Unité,Valeur\n"
        "Opioïdes,Visites au service d’urgence,Nombres totaux,Terre-Neuve et Labrador,10,"
        "Par trimestre,2025 T2,,,Nombre,Mas.\n"
        "Opioïdes,Visites au service d’urgence,Nombres totaux,Terre-Neuve et Labrador,10,"
        "Par trimestre,2025 T3,,,Nombre,12\n"
        "Opioïdes,Services médicaux d'urgence (SMU),Nombres totaux,Canada,1,"
        "Par trimestre,2025 T4,,,Nombre,9801\n"
        "Opioïdes,Visites au service d’urgence,Nombres totaux,Canada,1,"
        "Par année,2025,,,Nombre,30210\n"
    ).encode("cp1252")
    httpx_mock.add_response(
        url=_url(_HARMS_EN.url_fr or ""), content=_zip("DonnéesMéfaitsSubstances.csv", body)
    )
    quarters = await client.query(
        "opioid_stimulant_harms", lang="fr", start="2025 T3", end="2025 Q4"
    )
    assert [r["Année_Trimestre"] for r in quarters.rows] == ["2025 T3", "2025 T4"]
    straight = await client.query(
        "opioid_stimulant_harms",
        lang="fr",
        filters={"Source": "visites au service d'urgence", "Periode_Temps": "par trimestre"},
    )
    assert [r["Valeur"] for r in straight.rows] == ["Mas.", "12"]
    assert straight.markers[0].value == "Mas." and "masqué" in straight.markers[0].meaning
    typographic = await client.query(
        "opioid_stimulant_harms", lang="fr", filters={"Source": "Services médicaux d’urgence (SMU)"}
    )
    assert typographic.matching_rows == 1
    for place in ("NL", "Terre-Neuve-et-Labrador", "T.-N.-L."):
        result = await client.query("opioid_stimulant_harms", lang="fr", geography=place)
        assert result.matching_rows == 2, place


async def test_describe_reports_columns_coverage_and_markers(httpx_mock):
    _mock_harms(httpx_mock)
    described = await client.describe_dataset("opioid_stimulant_harms")
    assert described.row_count == 7 and described.encoding == "utf-8"
    assert described.date_start == "2016-01-01" and described.date_end == "2026-01-01"
    assert described.geo_values == ["Canada", "Nunavut", "Ontario"]
    assert described.geo_value_count == 3 and described.provenance.limits is None
    assert described.last_modified == _LM
    value = next(c for c in described.columns if c.name == "Value")
    assert value.numeric  # markers do not make a numeric column non-numeric
    assert {m.value for m in described.markers} == {"Suppr.", "n/a"}
    source = next(c for c in described.columns if c.name == "Source")
    assert source.sample_values[0] == "Deaths"
    assert not described.decimal_comma


async def test_describe_says_when_geo_values_are_cut(httpx_mock, monkeypatch):
    monkeypatch.setattr(client.constants, "GEO_VALUES_MAX", 2)
    _mock_harms(httpx_mock)
    described = await client.describe_dataset("opioid_stimulant_harms")
    assert described.geo_values == ["Canada", "Nunavut"] and described.geo_value_count == 3
    assert (described.provenance.limits or "").startswith("geo_values lists the first 2 of 3")


async def test_french_decimal_comma_windows_1252(httpx_mock):
    entry = BY_ID["ccdi_indicators_2018"]
    # Comma decimals are quoted, as in the live file.
    body = (
        "Domaine,Groupe d'indicateur,Mesure,Données les plus récentes [a],L'élément,"
        "Intervalle de confiance inférieur de 95%,Intervalle de confiance supérieur à 95%,"
        "Source de données\xa0,,,,\n"
        'Déterminants sociaux,Éducation,% de la population,"12,2",%,"11,8","12,7",'
        "ESCC 2016,,,,\n"
        ",,[l] Ces chiffres sont des projections,,,,,,,,,\n"
    )
    httpx_mock.add_response(url=_url(entry.url_fr or ""), content=body.encode("cp1252"))
    described = await client.describe_dataset("ccdi_indicators_2018", lang="fr")
    assert described.encoding == "cp1252" and described.decimal_comma
    # Trailing empty-header columns are dropped; the header's NBSP is stripped.
    assert [c.name for c in described.columns][-1] == "Source de données"
    assert len(described.columns) == 8 and described.file_language == "fr"


async def test_code_page_850_french_file(httpx_mock):
    entry = BY_ID["congenital_anomalies"]
    body = (
        "Condition,ICD10,Year,Number,Rate,Lower 95% CI,Upper 95% Ci,Population,Scale,Source\n"
        'Anomalies du tube neural,"Q00, Q01 (un nouveau-né ne sera compté qu\'une fois)",'
        "2005,137,5.08,4.26,6,Naissances vivantes,Taux par 10\xa0000 naissances (IC à 95\xa0%),"
        "ICIS\n"
    ).encode("cp850")
    httpx_mock.add_response(url=_url(entry.url_fr or ""), content=body)
    result = await client.query("congenital_anomalies", lang="fr")
    assert "nouveau-né" in result.rows[0]["ICD10"]
    assert "IC à 95" in result.rows[0]["Scale"]


async def test_bom_and_r_row_number_column(httpx_mock):
    entry = BY_ID["tuberculosis_incidence_by_province"]
    body = (
        '﻿"","surveillance_year","province_territory","incidence","cases"\n'
        '"1",2015,"AB",5.1,210\n"2",2016,"AB",5.7,238\n"3",2024,"NU",87.5,36\n'
        '"4",2024,"Canada",6.1,2507\n\n'
    ).encode()
    httpx_mock.add_response(url=_url(entry.url_en), content=body)
    result = await client.query("tuberculosis_incidence_by_province", geography="Nunavut")
    assert result.columns == ["surveillance_year", "province_territory", "incidence", "cases"]
    assert result.rows == [
        {
            "surveillance_year": "2024",
            "province_territory": "NU",
            "incidence": "87.5",
            "cases": "36",
        }
    ]
    canada = await client.query("tuberculosis_incidence_by_province", geography="CAN")
    assert canada.returned_count == 1


async def test_report_figure_files(httpx_mock):
    # Rows trimmed from the live files of 2026-11-19. The perinatal Period
    # ("Mar 2015 - Feb 2016") is not a date, so it is filtered as a value;
    # the CARSS file has a BOM and French labels in a column of its own.
    perinatal = BY_ID["perinatal_caesarean_sections"]
    httpx_mock.add_response(
        url=_url(perinatal.url_en),
        text=(
            "Period,Période,Number of c-sections,C-section rate per 100 deliveries,"
            "Categories1,Categories2,Catégories1,Catégories2\n"
            "Mar 2015 - Feb 2016,mars 2015 à février 2016,82312,28.72177093,Number of "
            "c-sections,C-section rate per 100 deliveries,Nombre de césariennes,"
            "Taux de césariennes\n"
            "Mar 2016 - Feb 2017,mars 2016 à février 2017,83043,29.02921344,Number of "
            "c-sections,C-section rate per 100 deliveries,Nombre de césariennes,"
            "Taux de césariennes\n"
        ),
    )
    first = await client.query(
        "perinatal_caesarean_sections", filters={"Period": "Mar 2015 - Feb 2016"}
    )
    assert [r["Number of c-sections"] for r in first.rows] == ["82312"]
    with pytest.raises(InvalidInput, match="no date column"):
        await client.query("perinatal_caesarean_sections", start="2016")

    mrsa = BY_ID["amr_mrsa_bloodstream_incidence"]
    httpx_mock.add_response(
        url=_url(mrsa.url_en),
        content=(
            "﻿YEAR,RATE_10000PTDAYS,MRSABSI_TYPE,MRSABSI_TYPE_FR\n"
            "2018,1.04,Overall,Dans l'ensemble\n"
            "2022,1.01,Overall,Dans l'ensemble\n"
            "2022,0.42,Community-associated,Bactériémie à SARM-OC\n"
        ).encode(),
    )
    described = await client.describe_dataset("amr_mrsa_bloodstream_incidence", lang="fr")
    assert described.columns[0].name == "YEAR" and described.file_language == "en"
    assert described.date_start == "2018-01-01"
    latest = await client.query(
        "amr_mrsa_bloodstream_incidence", filters={"MRSABSI_TYPE": "Overall"}, start="2022"
    )
    assert latest.rows == [
        {
            "YEAR": "2022",
            "RATE_10000PTDAYS": "1.01",
            "MRSABSI_TYPE": "Overall",
            "MRSABSI_TYPE_FR": "Dans l'ensemble",
        }
    ]


async def test_pruid_geography_column(httpx_mock):
    entry = BY_ID["wastewater_daily"]
    body = (
        "Date,Location,region,measureid,fractionid,viral_load,seven_day_rolling_avg,pruid\n"
        "2026-07-11,Montreal South,Montreal,covN2,solid,0.36,0.18,24\n"
        "2026-07-15,Montreal South,Montreal,covN2,solid,1.28,0.82,24\n"
        "2026-07-12,Winnipeg West End,Winnipeg,covN2,solid,2.95,2.95,46\n"
    )
    httpx_mock.add_response(url=_url(entry.url_en), text=body)
    result = await client.query("wastewater_daily", geography="Québec", start="2026-07-12")
    assert [r["Date"] for r in result.rows] == ["2026-07-15"]
    by_code = await client.query("wastewater_daily", geography="46")
    assert by_code.rows[0]["Location"] == "Winnipeg West End"


async def test_api_table_nulls_and_updated_at(httpx_mock):
    entry = BY_ID["cnisp_vri_incidence"]
    httpx_mock.add_response(
        url=_url(entry.url_en),
        json=[
            {"Week": "2020-03-15", "virus": "COVID-19", "age_group": "Adult", "rate": "5.3"},
            {"Week": "2020-03-15", "virus": "RSV", "age_group": "Adult", "rate": None},
            {"Week": "2026-09-06", "virus": "RSV", "age_group": "Pediatric", "rate": 2.45},
        ],
    )
    httpx_mock.add_response(
        url=constants.API_URL + "/cnisp-vri",
        json={"tables": ["vri_rates"], "updatedAt": "2026-09-18T17:45:33Z"},
    )
    described = await client.describe_dataset("cnisp_vri_incidence")
    assert described.encoding == "json" and described.last_modified == "2026-09-18T17:45:33Z"
    rate = next(c for c in described.columns if c.name == "rate")
    assert rate.empty_cells == 1 and rate.numeric
    assert described.provenance.as_of is not None and described.provenance.as_of.day == 18
    result = await client.query("cnisp_vri_incidence", filters={"virus": "rsv"})
    assert [r["rate"] for r in result.rows] == ["", "2.45"]


async def test_missing_file_redirects_to_404_page(httpx_mock):
    entry = BY_ID["measles_cases_by_province"]
    httpx_mock.add_response(
        url=_url(entry.url_en),
        status_code=302,
        headers={"Location": "https://health-infobase.canada.ca/404.html"},
    )
    with pytest.raises(NotFound):
        await client.describe_dataset("measles_cases_by_province")


async def test_html_page_and_bad_zip(httpx_mock):
    httpx_mock.add_response(
        url=_url(BY_ID["measles_outbreaks"].url_en), html="<!DOCTYPE html><html></html>"
    )
    # An HTML body under HTTP 200 is an outage or a challenge page, not "no such file"
    # (a missing file redirects to /404.html, which is NotFound above).
    with pytest.raises(UpstreamError, match="web page"):
        await client.describe_dataset("measles_outbreaks")
    httpx_mock.add_response(url=_url(BY_ID["mpox_cases_by_age_gender"].url_en), content=b"PK\x00")
    with pytest.raises(UpstreamError):
        await client.describe_dataset("mpox_cases_by_age_gender")


async def test_zip_without_matching_member(httpx_mock):
    httpx_mock.add_response(
        url=_url(BY_ID["mpox_cases_by_age_gender"].url_en),
        content=_zip("mpox_key_updates.csv", b"a,b\n1,2\n"),
    )
    with pytest.raises(UpstreamError, match="mpox_demographics"):
        await client.describe_dataset("mpox_cases_by_age_gender")


async def test_upstream_failures(httpx_mock):
    url = _url(BY_ID["fluwatch_outbreaks"].url_en)
    httpx_mock.add_response(url=url, status_code=503, is_reusable=True)
    with pytest.raises(UpstreamError):
        await client.describe_dataset("fluwatch_outbreaks")
    httpx_mock.reset()
    httpx_mock.add_exception(httpx.ReadTimeout("slow"), url=url, is_reusable=True)
    with pytest.raises(UpstreamUnavailable):
        await client.describe_dataset("fluwatch_outbreaks")


async def test_invalid_arguments(httpx_mock):
    with pytest.raises(NotFound):
        await client.query("no_such_dataset")
    with pytest.raises(InvalidInput):
        await client.query("measles_cases_by_province", limit=0)
    with pytest.raises(InvalidInput):
        await client.query("rvdss_weekly_detections", start="last week")
    with pytest.raises(InvalidInput):
        await client.query("rvdss_weekly_detections", start="2024-02-31")
    with pytest.raises(InvalidInput):
        await client.query("rvdss_weekly_detections", start="2025", end="2024")
    entry = BY_ID["measles_cases_by_province"]
    httpx_mock.add_response(
        url=_url(entry.url_en),
        text="pruid,pt_name,num_new_cases,num_cases,last_onset_epi_week\n48,Alberta,0,311,22\n",
    )
    with pytest.raises(InvalidInput, match="no date column"):
        await client.query("measles_cases_by_province", start="2024")
    with pytest.raises(InvalidInput, match="Unknown column"):
        await client.query("measles_cases_by_province", filters={"province": "Alberta"})
    ok = await client.query("measles_cases_by_province", geography="alta")
    assert ok.rows[0]["num_cases"] == "311"
    measles_weekly = BY_ID["measles_weekly_by_province"]
    httpx_mock.add_response(
        url=_url(measles_weekly.url_en),
        text="Epidemiological week of rash onset,48: Alberta,01: Canada\n1,24,45\nTOTAL,311,1120\n",
    )
    with pytest.raises(InvalidInput, match="no geography column"):
        await client.query("measles_weekly_by_province", geography="Alberta")


def test_list_datasets_topics_and_french_query():
    everything = client.list_datasets()
    assert everything.total_count == len(DATASETS)
    assert {t.key for t in everything.topics} == set(TOPICS)
    fr = client.list_datasets(query="rougeole", lang="fr")
    assert fr.datasets and all(d.topic == "infectious_disease" for d in fr.datasets)
    assert fr.datasets[0].topic_label.startswith("Rougeole")
    # Elided articles and either apostrophe still match "opioïdes".
    elided = client.list_datasets(query="surdoses d’opioïdes", lang="fr")
    assert any(d.id == "opioid_stimulant_harms" for d in elided.datasets)
    accentless = client.list_datasets(query="opioides stimulants")
    assert any(d.id == "opioid_stimulant_harms" for d in accentless.datasets)
    harms = next(d for d in accentless.datasets if d.id == "opioid_stimulant_harms")
    assert harms.languages == ["en", "fr"] and not harms.archived
    covid = client.list_datasets(topic="covid19")
    assert covid.datasets and all(d.archived for d in covid.datasets)
    with pytest.raises(InvalidInput):
        client.list_datasets(topic="nutrition")


def test_catalogue_is_consistent():
    assert len(BY_ID) == len(DATASETS), "duplicate dataset ids"
    for entry in DATASETS:
        assert entry.topic in TOPICS, entry.id
        assert entry.frequency in constants.FREQUENCIES, entry.id
        for url in (entry.url_en, entry.url_fr):
            if url and url.startswith("https://"):
                assert url.split("/")[2] in constants.ALLOWED_HOSTS, entry.id
        assert (entry.kind == "zip") == bool(entry.member_en), entry.id


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2025-08-30", date(2025, 8, 30)),
        ("2026-09-04 13:32:50", date(2026, 9, 4)),
        ("2026 Q1", date(2026, 1, 1)),
        ("2025 Q4", date(2025, 10, 1)),
        ("2025 T3", date(2025, 7, 1)),
        ("2026 (Jan to Mar)", date(2026, 1, 1)),
        ("2024-10", date(2024, 10, 1)),
        ("2024-2025", date(2024, 1, 1)),
        ("2024-25", date(2024, 1, 1)),
        ("2015-2018", date(2015, 1, 1)),
        ("30-08-2025", date(2025, 8, 30)),
        ("2016", date(2016, 1, 1)),
        ("All", None),
        ("max_cases", None),
        ("", None),
        ("202535", None),
        # Only YYYY-MM-DD is a day: date.fromisoformat's other forms (basic
        # 20250107, ISO week 2025-W02-1) are read as the R and Julia scripts
        # read them.
        ("20250107", None),
        ("2025-W02-1", date(2025, 1, 1)),
        ("2025-02-30", date(2025, 1, 1)),
        ("0000-01-01", None),
    ],
)
def test_parse_period(value, expected):
    assert client.parse_period(value) == expected


def test_query_docstring_does_not_promise_place_names_for_wastewater():
    # Wastewater files hold the province (or PRUID) as their geography column, so
    # geography="Toronto" is an error there; a site or city is reached through `filters`
    # on Location.
    doc = tools.phac_infobase_query.__doc__ or ""
    assert "(wastewater sites)" not in doc
    assert "Location" in doc and "filters" in doc
    # Filters are exact matches, so the example must not be the national row and the text
    # must say the full site name is needed.
    assert '{"Location": "Canada"}' not in doc and "full name" in doc


async def test_a_wastewater_site_is_reached_through_filters(httpx_mock):
    entry = BY_ID["wastewater_weekly"]
    body = (
        "weekstart,province,Location,measureid,w_avg\n"
        "2026-07-12,Ontario,Toronto Ashbridges Bay,covN2,3.1\n"
        "2026-07-12,Ontario,Ottawa,covN2,2.2\n"
        "2026-07-12,Quebec,Montreal,covN2,1.1\n"
    )
    httpx_mock.add_response(url=_url(entry.url_en), text=body)
    with pytest.raises(InvalidInput, match="matches no 'province' value"):
        await client.query("wastewater_weekly", geography="Toronto")
    by_site = await client.query("wastewater_weekly", filters={"Location": "Ottawa"})
    assert [r["w_avg"] for r in by_site.rows] == ["2.2"]
    # A filter is an exact match: part of a site's name finds nothing.
    partial = await client.query("wastewater_weekly", filters={"Location": "Toronto"})
    assert partial.rows == []
    by_province = await client.query("wastewater_weekly", geography="ON")
    assert [r["Location"] for r in by_province.rows] == ["Toronto Ashbridges Bay", "Ottawa"]


def test_geo_matcher():
    quebec = client.geo_matcher("QC")
    assert quebec("Québec") and quebec("Quebec") and quebec("24") and not quebec("Ontario")
    pei = client.geo_matcher("Île-du-Prince-Édouard")
    assert pei("PE") and pei("Prince Edward Island") and pei("PEI")
    nwt = client.geo_matcher("T.N.-O.")
    assert nwt("NT") and nwt("Northwest Territories")
    city = client.geo_matcher("winnipeg")
    assert city("Winnipeg, Manitoba") and not city("Manitoba")


def test_resolve_prefers_the_exact_header():
    # CSUS files hold Indicator (the label) and indicator (a code), live 2026-09-27.
    columns = ["Topic", "Indicator", "Cycle", "indicator"]
    assert client._resolve(columns, "Indicator") == "Indicator"
    assert client._resolve(columns, "indicator") == "indicator"
    assert client._resolve(columns, "topic") == "Topic"
    assert client._first_present(columns, ("Indicator",)) == "Indicator"
    assert client._first_present(columns, ("cycle", "Indicator")) == "Cycle"
    assert client._first_present(columns, ("nope",)) is None


_MEASLES_CSV = "pruid,pt_name,num_new_cases,num_cases,last_onset_epi_week\n48,Alberta,0,311,22\n"


async def test_french_provenance_notes_and_errors(httpx_mock):
    entry = BY_ID["measles_cases_by_province"]
    assert entry.url_fr is None
    httpx_mock.add_response(url=_url(entry.url_en), text=_MEASLES_CSV)
    result = await client.query("measles_cases_by_province", lang="fr")
    limits = result.provenance.limits or ""
    assert limits.startswith("nombre de lignes plafonné à")
    assert "proviennent du fichier anglais" in limits and "données\xa0:" in limits
    assert (result.provenance.coverage or "").startswith("1 des 1 lignes correspondantes")
    assert "Licence du gouvernement ouvert – Canada" in (result.provenance.licence or "")
    described = await client.describe_dataset("measles_cases_by_province", lang="fr")
    assert "fichier anglais" in (described.provenance.limits or "")
    with pytest.raises(InvalidInput, match=r"Entrée invalide\xa0: colonne inconnue"):
        await client.query("measles_cases_by_province", filters={"x": "y"}, lang="fr")
    with pytest.raises(InvalidInput, match="pas de colonne de date"):
        await client.query("measles_cases_by_province", start="2024", lang="fr")
    with pytest.raises(NotFound, match="Infobase santé"):
        await client.query("no_such_dataset", lang="fr")
    with pytest.raises(InvalidInput, match="AAAA-MM-JJ"):
        await client.query("rvdss_weekly_detections", start="last week", lang="fr")
    listed = client.list_datasets(lang="fr")
    assert "fichiers retenus de l'Infobase santé\xa0;" in (listed.provenance.coverage or "")
    with pytest.raises(InvalidInput, match="thème inconnu"):
        client.list_datasets(topic="nutrition", lang="fr")


async def test_french_upstream_errors(httpx_mock):
    url = _url(BY_ID["fluwatch_outbreaks"].url_en)
    httpx_mock.add_response(url=url, status_code=503, is_reusable=True)
    with pytest.raises(UpstreamError, match=r"phac_infobase\xa0: .* a répondu HTTP 503"):
        await client.describe_dataset("fluwatch_outbreaks", lang="fr")


async def test_english_messages_are_unchanged(httpx_mock):
    entry = BY_ID["measles_cases_by_province"]
    httpx_mock.add_response(url=_url(entry.url_en), text=_MEASLES_CSV)
    result = await client.query("measles_cases_by_province")
    assert result.provenance.limits == f"rows capped at {constants.ROWS_DEFAULT}"
    assert result.provenance.coverage == "1 of 1 matching rows"
    assert (result.provenance.licence or "").startswith("Open Government Licence")
    with pytest.raises(InvalidInput) as info:
        await client.query("measles_cases_by_province", start="2024")
    assert str(info.value) == "measles_cases_by_province has no date column; use filters instead."
    assert client.list_datasets().provenance.coverage == (
        f"{len(DATASETS)} of {len(DATASETS)} curated Health Infobase files; dashboards "
        "without downloadable files (CCDSS, current CCDI) are not listed"
    )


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
    url = _url(BY_ID["measles_outbreaks"].url_en)
    body = _CountingStream(chunks=50, size=500)
    httpx_mock.add_response(url=url, stream=body)
    with pytest.raises(UpstreamError, match="larger than this tool reads"):
        await client.describe_dataset("measles_outbreaks")
    assert body.pulled <= 3


async def test_redirect_to_another_host_is_refused(httpx_mock):
    url = _url(BY_ID["measles_outbreaks"].url_en)
    httpx_mock.add_response(
        url=url, status_code=302, headers={"Location": "https://evil.example/x"}
    )
    with pytest.raises(UpstreamError, match="unexpected host"):
        await client.describe_dataset("measles_outbreaks")
    assert [r.url.host for r in httpx_mock.get_requests()] == ["health-infobase.canada.ca"]
