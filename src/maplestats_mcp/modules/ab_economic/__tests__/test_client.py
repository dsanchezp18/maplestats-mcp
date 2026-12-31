"""Tests for modules/ab_economic/client.py, shaped on live 2026-09-23 responses."""

from __future__ import annotations

import json
import re
from datetime import date
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from pytest_httpx import IteratorStream

from maplestats_mcp.modules.ab_economic import client, constants
from maplestats_mcp.shared.errors import NotFound, UpstreamError, UpstreamUnavailable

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


async def test_get_data_reads_the_table_as_a_stream(httpx_mock, monkeypatch):
    # An unfiltered table can outgrow the server's memory, so it is never read whole.
    def whole_body(self):
        raise AssertionError("the table was read whole")

    httpx_mock.add_response(url=_TABLES_URL, json=_TABLES)
    await client.list_tables()
    monkeypatch.setattr(httpx.Response, "json", whole_body)
    rows = [_row("2026-07-01", 1), _row("2026-08-01", 2), _row("2026-08-01", 3)]
    body = json.dumps(rows).encode()
    chunks = [body[i : i + 7] for i in range(0, len(body), 7)]
    httpx_mock.add_response(stream=IteratorStream(chunks))
    result = await client.get_data("AESO_PowerGen", limit=2)
    assert [r["Value"] for r in result.rows] == [2, 3]
    assert result.total_rows == 3
    assert any("different values" in c for c in result.provenance.caveats)


async def test_get_data_accepts_year_and_month_bounds(httpx_mock):
    httpx_mock.add_response(url=_TABLES_URL, json=_TABLES)
    httpx_mock.add_response(
        json=[_row("2023-12-31", 1), _row("2024-02-29", 2), _row("2024-03-01", 3)]
    )
    result = await client.get_data(
        "UnemploymentRates_14100287", start_date="2024", end_date="2024-02"
    )
    assert [row["Value"] for row in result.rows] == [2]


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


@pytest.mark.parametrize("bad", [{"message": "Updating"}, {"data": []}, []])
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


async def test_other_error_statuses_stay_upstream_errors(httpx_mock):
    httpx_mock.add_response(url=_TABLES_URL, status_code=403, text="Forbidden")
    with pytest.raises(UpstreamError) as raised:
        await client.list_tables()
    assert not isinstance(raised.value, UpstreamUnavailable)


async def test_calls_differing_only_in_limit_share_one_scan(httpx_mock):
    httpx_mock.add_response(url=_TABLES_URL, json=_TABLES)
    httpx_mock.add_response(json=[_row("2026-07-01", 1), _row("2026-08-01", 2)])
    one = await client.get_data("AESO_PowerGen", limit=1)
    two = await client.get_data("AESO_PowerGen", limit=2)
    assert [r["Value"] for r in one.rows] == [2]
    assert [r["Value"] for r in two.rows] == [1, 2]
