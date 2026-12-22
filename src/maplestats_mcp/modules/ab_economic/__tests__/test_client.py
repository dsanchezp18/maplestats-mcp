"""Tests for modules/ab_economic/client.py, shaped on live 2026-09-23 responses."""

from __future__ import annotations

import re
from datetime import date
from urllib.parse import parse_qs, urlparse

import pytest

from maplestats_mcp.modules.ab_economic import client, constants
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError, UpstreamUnavailable

_TABLES_URL = f"{constants.BASE_URL}/api/chart-editor/data-tables"
_TABLES = [
    {"tableName": "UnemploymentRates_14100287"},
    {"tableName": "AESO_PowerGen"},
    {"tableName": "CPI_18100004"},
]


def _row(date: str, value: float) -> dict[str, object]:
    return {"Date": f"{date}T00:00:00", "GeoName": "Alberta", "Value": value}


async def test_list_tables(httpx_mock):
    httpx_mock.add_response(url=_TABLES_URL, json=_TABLES)
    result = await client.list_tables("unemployment")
    assert [t.table for t in result.tables] == ["UnemploymentRates_14100287"]
    assert result.tables[0].statcan_pid == "14100287"
    by_pid = await client.list_tables("18100004")
    assert by_pid.tables[0].table == "CPI_18100004"
    assert (await client.list_tables()).tables[1].statcan_pid is None


async def test_get_table_fields_reads_misspelled_indicator_key(httpx_mock):
    httpx_mock.add_response(url=_TABLES_URL, json=_TABLES)
    httpx_mock.add_response(
        url=re.compile(r".*/field-info/UnemploymentRates_14100287$"),
        json=[
            {"columnName": "GeoName", "dataType": "nvarchar", "values": ["Alberta", "Ontario"]},
            {"columnName": "Value", "dataType": "decimal", "values": [str(i) for i in range(150)]},
        ],
    )
    httpx_mock.add_response(
        url=re.compile(r".*/indicator-info/UnemploymentRates_14100287$"),
        json={"indicaorName": "Unemployment Rate", "period": "Monthly"},
    )
    fields = await client.get_table_fields("unemploymentrates_14100287")
    assert fields.indicator_name == "Unemployment Rate"
    assert fields.period == "Monthly"
    assert fields.columns[0].values == ["Alberta", "Ontario"]
    assert fields.columns[1].values_truncated is True
    assert len(fields.columns[1].values) == constants.FIELD_VALUES_MAX


async def test_get_data_passes_filters_and_trims_to_recent(httpx_mock):
    httpx_mock.add_response(url=_TABLES_URL, json=_TABLES)
    httpx_mock.add_response(
        json=[_row("2026-06-01", 7.1), _row("2026-08-01", 7.4), _row("2026-07-01", 7.3)]
    )
    result = await client.get_data(
        "UnemploymentRates_14100287", {"GeoName": "Alberta"}, start_date="2026-07-01", limit=5
    )
    assert [r["Value"] for r in result.rows] == [7.3, 7.4]
    assert result.total_rows == 2
    params = parse_qs(urlparse(str(httpx_mock.get_requests()[-1].url)).query)
    assert params == {"table": ["UnemploymentRates_14100287"], "GeoName": ["Alberta"]}

    httpx_mock.add_response(json=[_row("2026-06-01", 7.1), _row("2026-08-01", 7.4)])
    latest = await client.get_data("UnemploymentRates_14100287", {"Sex": "Both sexes"}, limit=1)
    assert latest.rows[0]["Value"] == 7.4
    assert latest.total_rows == 2


async def test_get_data_validates_inputs(httpx_mock):
    httpx_mock.add_response(url=_TABLES_URL, json=_TABLES)
    with pytest.raises(NotFound):
        await client.get_data("Nope_1")
    with pytest.raises(InvalidInput):
        await client.get_data("CPI_18100004", {"Geo Name; drop": "x"})
    with pytest.raises(InvalidInput):
        await client.get_data("CPI_18100004", limit=0)
    with pytest.raises(InvalidInput):
        await client.get_data("CPI_18100004", start_date="2026-09-01", end_date="2026-01-01")


async def test_filter_named_table_is_refused_instead_of_replacing_the_table(httpx_mock):
    # Nothing is mocked: the filter is refused before any request is sent.
    for column in ("table", "Table", "TABLE"):
        with pytest.raises(InvalidInput, match="reserved"):
            await client.get_data("CPI_18100004", {column: "AESO_PowerGen"})
    with pytest.raises(InvalidInput, match="réservée"):
        await client.get_data("CPI_18100004", {"table": "x"}, lang="fr")
    assert httpx_mock.get_requests() == []


async def test_unknown_column_400_is_invalid_input(httpx_mock):
    httpx_mock.add_response(url=_TABLES_URL, json=_TABLES)
    httpx_mock.add_response(status_code=400, text="Invalid column name ")
    with pytest.raises(InvalidInput, match="Invalid column"):
        await client.get_data("CPI_18100004", {"Bogus": "x"})


async def test_list_indicators_flattens_topics(httpx_mock):
    httpx_mock.add_response(
        json={
            "data": [
                {
                    "name": "Agriculture",
                    "indicators": [
                        {"name": "Farm Cash Receipts", "updatedAt": "2026-08-31T14:11:30.1298585"}
                    ],
                },
                {"name": "Jobs", "indicators": [{"name": "Unemployment Rate", "updatedAt": None}]},
            ]
        }
    )
    result = await client.list_indicators()
    assert result.topics == ["Agriculture", "Jobs"]
    assert result.indicators[0].topic == "Agriculture"
    assert result.indicators[1].updated_at is None


_PAGE = """<html><body><h2>API Keys</h2>
<a href="https://api.economicdata.alberta.ca/data?table=UnemploymentRates_14100287&amp;geoname=alberta&amp;sex=both%20sexes">Unemployment rate in Alberta</a>
<a href="https://api.economicdata.alberta.ca/data?table=UnemploymentRatesIndustry_14100022&amp;geoname=alberta">Unemployment rate by Industry</a>
<a href="https://api.economicdata.alberta.ca/data?table=UnemploymentRates_14100287&amp;geoname=alberta&amp;sex=both%20sexes">duplicate</a>
<a href="https://www.alberta.ca/jobs">Jobs</a>
</body></html>"""
_CATALOGUE = {
    "data": [{"name": "Jobs", "indicators": [{"name": "Unemployment Rate", "updatedAt": None}]}]
}


async def test_indicator_series_parses_published_api_links(httpx_mock):
    httpx_mock.add_response(url=re.compile(r".*/api/tile-data/dashboard/.*"), json=_CATALOGUE)
    httpx_mock.add_response(
        url="https://economicdashboard.alberta.ca/dashboard/unemployment-rate/", text=_PAGE
    )
    result = await client.get_indicator_series("unemployment rate")
    assert result.indicator == "Unemployment Rate"
    assert [s.name for s in result.series] == [
        "Unemployment rate in Alberta",
        "Unemployment rate by Industry",
    ]
    assert result.series[0].table == "UnemploymentRates_14100287"
    assert result.series[0].filters == {"geoname": "alberta", "sex": "both sexes"}


async def test_indicator_page_without_links_is_an_upstream_error_and_not_cached(httpx_mock):
    # A 200 interim page used to be cached for 24 h and answered NotFound all that time.
    httpx_mock.add_response(url=re.compile(r".*/api/tile-data/dashboard/.*"), json=_CATALOGUE)
    page_url = "https://economicdashboard.alberta.ca/dashboard/unemployment-rate/"
    httpx_mock.add_response(url=page_url, text="<html><body>no links</body></html>")
    with pytest.raises(UpstreamError, match="no API links"):
        await client.get_indicator_series("Unemployment Rate")
    # The page was not stored: the next call reads it again and finds the links.
    httpx_mock.add_response(url=page_url, text=_PAGE)
    result = await client.get_indicator_series("Unemployment Rate")
    assert len(result.series) == 2


async def test_a_linkless_page_of_a_name_that_is_not_an_indicator_is_not_found(httpx_mock):
    # Only an indicator of the catalogue can be a page that is down for a while; any other
    # name with a page that publishes no links is not an indicator at all.
    httpx_mock.add_response(url=re.compile(r".*/api/tile-data/dashboard/.*"), json=_CATALOGUE)
    httpx_mock.add_response(
        url="https://economicdashboard.alberta.ca/dashboard/no-such-indicator/",
        text="<html><body>coming soon</body></html>",
        is_reusable=True,
    )
    with pytest.raises(NotFound, match="no API links"):
        await client.get_indicator_series("No Such Indicator")
    with pytest.raises(NotFound, match="aucun lien d'API"):
        await client.get_indicator_series("No Such Indicator", lang="fr")


async def test_filter_columns_with_spaces_are_sent(httpx_mock):
    # Live 2026-10-03: the Investment (Annual) - Construction page publishes
    # filters on "NAICS Description", which the column check used to refuse.
    httpx_mock.add_response(url=_TABLES_URL, json=[{"tableName": "Investment_34100035"}])
    httpx_mock.add_response(json=[_row("2025-01-01", 1.0)])
    await client.get_data(
        "Investment_34100035", {"GeoName": "Alberta", "NAICS Description": "All Industries"}
    )
    params = parse_qs(urlparse(str(httpx_mock.get_requests()[-1].url)).query)
    assert params["NAICS Description"] == ["All Industries"]


async def test_renamed_indicator_page_redirect_is_followed(httpx_mock):
    # Live: /dashboard/wells-drilled/ answers 301 to /dashboard/new-wells-drilled/.
    catalogue = {"data": [{"name": "Energy", "indicators": [{"name": "Rig Count X"}]}]}
    httpx_mock.add_response(url=re.compile(r".*/api/tile-data/dashboard/.*"), json=catalogue)
    httpx_mock.add_response(
        url="https://economicdashboard.alberta.ca/dashboard/rig-count-x/",
        status_code=301,
        headers={"location": "https://economicdashboard.alberta.ca/dashboard/new-rig-count/"},
    )
    httpx_mock.add_response(
        url="https://economicdashboard.alberta.ca/dashboard/new-rig-count/", text=_PAGE
    )
    result = await client.get_indicator_series("Rig Count X")
    assert len(result.series) == 2


async def test_page_without_links_uses_the_known_table(httpx_mock):
    catalogue = {"data": [{"name": "Energy", "indicators": [{"name": "Active Drilling Rigs"}]}]}
    httpx_mock.add_response(url=re.compile(r".*/api/tile-data/dashboard/.*"), json=catalogue)
    httpx_mock.add_response(text="<html><body>chart only</body></html>")
    result = await client.get_indicator_series("Active Drilling Rigs")
    assert result.series[0].table == "RigActivity"
    assert result.series[0].filters == {"Type": "Active"}
    assert result.note is not None


def test_slug_overrides_match_live_pages():
    assert client._slug("Merchandise Exports") == "international-merchandise-exports"
    assert client._slug("Service Exports") == "international-service-exports"
    assert client._slug("Wells Drilled") == "new-wells-drilled"


# French (lang="fr"): errors, notes, provenance text and licence; English unchanged.


async def test_french_data_provenance_and_licence(httpx_mock):
    httpx_mock.add_response(url=_TABLES_URL, json=_TABLES)
    httpx_mock.add_response(json=[_row("2026-06-01", 7.1), _row("2026-08-01", 7.4)])
    result = await client.get_data("UnemploymentRates_14100287", limit=1, lang="fr")
    assert (result.provenance.coverage or "").startswith(
        "les 1 lignes les plus récentes sur 2 correspondantes"
    )
    assert "augmentez limit" in (result.provenance.limits or "")
    assert "Licence du gouvernement ouvert – Alberta" in (result.provenance.licence or "")


async def test_english_data_provenance_unchanged(httpx_mock):
    httpx_mock.add_response(url=_TABLES_URL, json=_TABLES)
    httpx_mock.add_response(json=[_row("2026-06-01", 7.1), _row("2026-08-01", 7.4)])
    result = await client.get_data("UnemploymentRates_14100287", limit=1)
    assert result.provenance.coverage == "1 most recent of 2 matching rows"
    assert (result.provenance.licence or "").startswith("Open Government Licence - Alberta")


async def test_french_errors(httpx_mock):
    with pytest.raises(InvalidInput, match="doit être une date ISO"):
        await client.get_data("x", start_date="2026/01/01", lang="fr")
    httpx_mock.add_response(url=_TABLES_URL, json=_TABLES)
    with pytest.raises(NotFound, match="tableau de bord économique de l'Alberta"):
        await client.get_data("NoSuchTable", lang="fr")


def _rent(date: str, value: float, kind: str = "Commercial") -> dict[str, object]:
    # Shaped on live REACM_EdmRent rows, 2026-11-15.
    return {
        "Date": f"{date}T00:00:00",
        "GeoID": "4811061",
        "GeoName": "Edmonton",
        "Type": kind,
        "Indicator": 'Overall Class "A" Net Rent (PSF)',
        "Value": value,
    }


@pytest.fixture
def _today(monkeypatch):
    monkeypatch.setattr(client, "today", lambda: date(2026, 11, 15))


async def test_conflicting_rows_and_a_stale_table_are_reported(httpx_mock, _today):
    """Issue #262: two rents a year, one in the millions, and no row after 2021."""
    httpx_mock.add_response(url=_TABLES_URL, json=[{"tableName": "REACM_EdmRent"}])
    httpx_mock.add_response(
        json=[
            _rent("2020-01-01", 19.86),
            _rent("2020-01-01", 26082146.0),
            _rent("2021-01-01", 19.76),
            _rent("2021-01-01", 26082146.0, "Residential"),
        ]
    )
    result = await client.get_data("REACM_EdmRent")
    assert result.returned_count == 4  # nothing is dropped
    caveats = result.provenance.caveats
    assert any("2021-01-01" in c and "may no longer update" in c for c in caveats)
    assert any(
        c.startswith("1 date and series combinations have more than one row") for c in caveats
    )


async def test_exact_repeats_are_reported_and_a_current_table_is_not_stale(httpx_mock, _today):
    httpx_mock.add_response(url=_TABLES_URL, json=_TABLES)
    httpx_mock.add_response(json=[_row("2026-04-01", 1.9), _row("2026-04-01", 1.9)])
    result = await client.get_data("UnemploymentRates_14100287")
    (note,) = result.provenance.caveats
    assert note.startswith("1 date and series combinations are published twice or more")
    httpx_mock.add_response(json=[_row("2026-05-01", 1.9), _row("2026-04-01", 1.9)])
    clean = await client.get_data("UnemploymentRates_14100287", {"GeoName": "Alberta"})
    assert clean.provenance.caveats == []


def test_statcan_pid_is_read_before_a_suffix_but_not_from_seven_digits():
    assert client._pid("JobVacanciesQuaterly_14100398_SQL") == "14100398"
    assert client._pid("LabourForceCMA_14100380_stage") == "14100380"
    assert client._pid("FemaleIndustry_1410002301") == "1410002301"
    assert client._pid("MultipleJobHolders_1410004") is None
    assert client._pid("Tourism_AllVisitorsLand_2410057_SQL") is None
    assert client._pid("AESO_PowerGen") is None


async def test_working_tables_are_marked_and_listed_last(httpx_mock):
    # Issue #265: the dashboard's index, lookup, "_stage" and Defence_* tables.
    working = ["TableIndex", "Defence_Projects", "RigCount_stage", "HeatMapTempData"]
    httpx_mock.add_response(
        url=_TABLES_URL,
        json=[
            {"tableName": n}
            for n in [*working[:2], *[t["tableName"] for t in _TABLES], *working[2:]]
        ]
        + [{"tableName": "JobVacanciesQuaterly_14100398_SQL"}],
    )
    tables = (await client.list_tables()).tables
    assert [t.table for t in tables if t.internal] == working
    assert all(t.internal for t in tables[-len(working) :])
    # A "_SQL" table can be the live copy of a StatCan table: not marked.
    sql = next(t for t in tables if t.table.endswith("_SQL"))
    assert (sql.internal, sql.statcan_pid) == (False, "14100398")


# A 200 whose JSON is not the shape the route returns was cached for the whole TTL (24 h
# for the two catalogues) and then crashed with an untyped AttributeError where it was read.


@pytest.mark.parametrize(
    "bad", [{"message": "Service is being updated"}, [], ["UnemploymentRates_14100287"]]
)
async def test_a_wrong_table_list_is_an_upstream_error_and_not_cached(httpx_mock, bad):
    httpx_mock.add_response(url=_TABLES_URL, json=bad)
    with pytest.raises(UpstreamError, match="expected a non-empty list of tables"):
        await client.list_tables()
    # Not stored: the next call reads the list again.
    httpx_mock.add_response(url=_TABLES_URL, json=_TABLES)
    assert (await client.list_tables()).total_count == 3


async def test_a_wrong_table_list_is_an_upstream_error_in_french(httpx_mock):
    httpx_mock.add_response(url=_TABLES_URL, json={"message": "maintenance"})
    with pytest.raises(UpstreamError, match="une liste non vide de tableaux"):
        await client.list_tables(lang="fr")


@pytest.mark.parametrize("bad", [{"message": "Updating"}, {"data": None}, {"data": []}, []])
async def test_a_wrong_indicator_catalogue_is_an_upstream_error_and_not_cached(httpx_mock, bad):
    url = re.compile(r".*/api/tile-data/dashboard/.*")
    httpx_mock.add_response(url=url, json=bad)
    with pytest.raises(UpstreamError, match="expected an object with a non-empty list of topics"):
        await client.list_indicators()
    httpx_mock.add_response(url=url, json=_CATALOGUE)
    assert (await client.list_indicators()).topics == ["Jobs"]


async def test_wrong_field_info_is_an_upstream_error_and_not_cached(httpx_mock):
    httpx_mock.add_response(url=_TABLES_URL, json=_TABLES)
    fields_url = re.compile(r".*/field-info/UnemploymentRates_14100287$")
    httpx_mock.add_response(url=fields_url, json={"message": "Updating"})
    with pytest.raises(UpstreamError, match="expected a list of columns"):
        await client.get_table_fields("UnemploymentRates_14100287")
    httpx_mock.add_response(url=fields_url, json=[{"columnName": "GeoName", "values": ["Alberta"]}])
    httpx_mock.add_response(url=re.compile(r".*/indicator-info/.*"), json={})
    fields = await client.get_table_fields("UnemploymentRates_14100287")
    assert [c.name for c in fields.columns] == ["GeoName"]


async def test_a_data_error_object_is_not_cached(httpx_mock):
    httpx_mock.add_response(url=_TABLES_URL, json=_TABLES)
    httpx_mock.add_response(json={"message": "Updating"})
    with pytest.raises(UpstreamError, match="returned dict, expected a list"):
        await client.get_data("UnemploymentRates_14100287")
    # The error object was not kept for the hour: the next call reads the table again.
    httpx_mock.add_response(json=[_row("2026-08-01", 7.4)])
    assert (await client.get_data("UnemploymentRates_14100287")).returned_count == 1


@pytest.mark.parametrize("status", [429, 503])
async def test_a_status_left_after_the_retries_is_unavailable(httpx_mock, status):
    httpx_mock.add_response(url=_TABLES_URL, status_code=status, text="Busy", is_reusable=True)
    with pytest.raises(UpstreamUnavailable, match=f"HTTP {status}: Busy Try again shortly"):
        await client.list_tables()
    with pytest.raises(UpstreamUnavailable, match="Réessayez sous peu"):
        await client.list_tables(lang="fr")


async def test_other_error_statuses_stay_upstream_errors(httpx_mock):
    httpx_mock.add_response(url=_TABLES_URL, status_code=403, text="Forbidden")
    with pytest.raises(UpstreamError) as raised:
        await client.list_tables()
    assert not isinstance(raised.value, UpstreamUnavailable)


async def test_an_indicator_page_status_left_after_the_retries_is_unavailable(httpx_mock):
    httpx_mock.add_response(url=re.compile(r".*/api/tile-data/dashboard/.*"), json=_CATALOGUE)
    httpx_mock.add_response(
        url="https://economicdashboard.alberta.ca/dashboard/unemployment-rate/",
        status_code=503,
        is_reusable=True,
    )
    with pytest.raises(UpstreamUnavailable, match="HTTP 503; try again shortly"):
        await client.get_indicator_series("Unemployment Rate")


# Azure's page for a stopped web app, from both Alberta hosts (live 2026-12-22).
_STOPPED = (
    "<!DOCTYPE html><html><head><title>Web App - Unavailable</title></head><body>"
    '<h1 id="unavailable">Error 403 - This web app is stopped.</h1></body></html>'
)


@pytest.mark.parametrize("lang, message", [("en", "switched off"), ("fr", "est arrêté")])
async def test_a_stopped_site_is_an_outage(httpx_mock, lang, message):
    httpx_mock.add_response(url=_TABLES_URL, status_code=403, text=_STOPPED)
    with pytest.raises(UpstreamUnavailable, match=message):
        await client.list_tables(lang=lang)


async def test_a_stopped_indicator_page_is_an_outage(httpx_mock):
    httpx_mock.add_response(url=re.compile(r".*/api/tile-data/dashboard/.*"), json=_CATALOGUE)
    httpx_mock.add_response(
        url="https://economicdashboard.alberta.ca/dashboard/unemployment-rate/",
        status_code=403,
        text=_STOPPED,
    )
    with pytest.raises(UpstreamUnavailable, match="switched off"):
        await client.get_indicator_series("Unemployment Rate")
