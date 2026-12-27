"""Tests for bis/client.py, shaped on live responses from 2026-10-26: SDMX-CSV
with "ID:Label" headers and "code: label" cells, quoted cells holding commas,
series-level rows with an empty TIME_PERIOD (and FREQ), a DSD picked by URN
among several, 404 for no data, and short keys the API would silently widen."""

from __future__ import annotations

import io
import re
import zipfile

import pytest

from maplestats_mcp.modules.bis import bulk, client, constants
from maplestats_mcp.shared import file_download
from maplestats_mcp.shared.errors import (
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)

CATALOGUE = re.compile(r"https://stats\.bis\.org/api/v2/structure/dataflow/BIS/\*/\*")
STRUCTURE = re.compile(r"https://stats\.bis\.org/api/v2/structure/dataflow/BIS/WS_\w+/[\d.]+\?.*")
DATA = re.compile(r"https://stats\.bis\.org/api/v2/data/dataflow/BIS/.*")

_DSD_URN = "urn:sdmx:org.sdmx.infomodel.datastructure.DataStructure=BIS:BIS_DSR(1.0)"


def _catalogue():
    flows = [
        {"id": "WS_DSR", "name": "Debt service ratios", "version": "1.0", "structure": _DSD_URN},
        {
            "id": "WS_CBPOL",
            "name": "Central bank policy rates",
            "version": "1.0",
            "structure": "urn:sdmx:org.sdmx.infomodel.datastructure.DataStructure=BIS:BIS_CBPOL(1.0)",
        },
    ]
    return {"meta": {}, "data": {"dataflows": flows}}


def _enum(codelist):
    return {"enumeration": f"urn:sdmx:org.sdmx.infomodel.codelist.Codelist=BIS:{codelist}(1.0)"}


def _dsd(dsd_id, dims):
    return {
        "id": dsd_id,
        "agencyID": "BIS",
        "version": "1.0",
        "dataStructureComponents": {
            "dimensionList": {
                "dimensions": [
                    {"id": d, "position": i, "localRepresentation": _enum(cl)}
                    for i, (d, cl) in enumerate(dims, start=1)
                ]
            }
        },
    }


def _codelist(cl, codes):
    return {
        "id": cl,
        "agencyID": "BIS",
        "version": "1.0",
        "codes": [{"id": c, "name": n} for c, n in codes],
    }


def _dsr_structure():
    # A second, unrelated DSD comes first: the right one is picked by URN.
    return {
        "data": {
            "dataStructures": [
                _dsd("OTHER", [("FREQ", "CL_FREQ")]),
                _dsd(
                    "BIS_DSR",
                    [
                        ("DSR_BORROWERS", "CL_TC_BORROWERS"),
                        ("FREQ", "CL_FREQ"),
                        ("BORROWERS_CTY", "CL_AREA"),
                    ],
                ),
            ],
            "codelists": [
                _codelist("CL_FREQ", [("Q", "Quarterly"), ("A", "Annual")]),
                _codelist("CL_AREA", [("CA", "Canada"), ("US", "United States")]),
                _codelist("CL_TC_BORROWERS", [("H", "Households & NPISHs"), ("P", "Private")]),
            ],
            "conceptSchemes": [
                {
                    "concepts": [
                        {"id": "FREQ", "name": "Frequency"},
                        {"id": "BORROWERS_CTY", "name": "Borrowers' country"},
                    ]
                }
            ],
        }
    }


def _fix_positions(structure):
    """Positions out of list order: sorted by `position`, not by list order."""
    dims = structure["data"]["dataStructures"][1]["dataStructureComponents"]["dimensionList"]
    for dim, position in zip(dims["dimensions"], (3, 1, 2), strict=True):
        dim["position"] = position
    return structure


_HEADER = (
    "STRUCTURE,STRUCTURE_ID,ACTION,FREQ:Frequency,BORROWERS_CTY:Borrowers' country,"
    "DSR_BORROWERS:Borrowers,TIME_PERIOD:Time period or range,OBS_VALUE:Observation Value,"
    "UNIT_MEASURE:Unit of measure,UNIT_MULT:Unit Multiplier,TITLE_TS:Title (tseries level)\n"
)


def _row(area, area_name, sector, period, value, unit="367: Per cent", title=None):
    title = title or f"{area_name} - {sector}"
    return (
        f"dataflow,BIS:WS_DSR(1.0): Debt service ratios,I,Q: Quarterly,{area}: {area_name},"
        f'{sector}: Sector {sector},{period},{value},"{unit}",0: Units,{title}\n'
    )


def _mock_dsr(httpx_mock, csv_text):
    httpx_mock.add_response(url=CATALOGUE, json=_catalogue())
    httpx_mock.add_response(url=STRUCTURE, json=_fix_positions(_dsr_structure()))
    httpx_mock.add_response(url=DATA, text=csv_text)


async def test_list_datasets_has_notes_in_both_languages(httpx_mock):
    httpx_mock.add_response(url=CATALOGUE, json=_catalogue())
    result = await client.list_datasets()
    assert [d.id for d in result.datasets] == ["WS_CBPOL", "WS_DSR"]
    assert result.datasets[1].description.startswith("Debt service ratios of households")
    assert "BIS is cited" in (result.provenance.licence or "")
    french = await client.list_datasets(lang="fr")
    assert french.datasets[1].description.startswith("Ratios du service de la dette")
    assert (french.provenance.licence or "").startswith("Source : Banque des règlements")


async def test_describe_orders_by_position_and_picks_dsd_by_urn(httpx_mock):
    httpx_mock.add_response(url=CATALOGUE, json=_catalogue())
    httpx_mock.add_response(url=STRUCTURE, json=_fix_positions(_dsr_structure()))
    result = await client.describe_dataset("ws_dsr")
    assert result.key_template == "FREQ.BORROWERS_CTY.DSR_BORROWERS"
    assert result.example_key == "*.CA.*"
    assert result.dimensions[1].name == "Borrowers' country"
    # No concept name: the dimension id stands in.
    assert result.dimensions[2].name == "DSR_BORROWERS"
    request = httpx_mock.get_requests()[-1]
    assert request.headers["Accept"] == "application/vnd.sdmx.structure+json;version=1.0.0"
    assert "references=all" in str(request.url) and "/WS_DSR/1.0" in str(request.url)


async def test_unknown_dataset_lists_the_datasets(httpx_mock):
    httpx_mock.add_response(url=CATALOGUE, json=_catalogue())
    with pytest.raises(NotFound, match="WS_CBPOL, WS_DSR"):
        await client.describe_dataset("WS_NOPE")
    with pytest.raises(InvalidInput):
        await client.describe_dataset("ws dsr; drop")


async def test_get_series_groups_sorts_and_reads_labels(httpx_mock):
    _mock_dsr(
        httpx_mock,
        _HEADER
        + _row("CA", "Canada", "H", "2025-Q2", 14.1)
        + _row("CA", "Canada", "H", "2025-Q1", 14.3)
        + _row("US", "United States", "H", "2025-Q1", 8.0)
        + _row("US", "United States", "H", "2025-Q2", "NaN")
        + _row("CA", "Canada", "H", "2025-Q3", ""),
    )
    result = await client.get_series("WS_DSR", "q.ca+us.h", start_period="2025-Q1")
    assert result.key == "Q.CA+US.H"
    canada, us = result.series
    assert canada.key == "Q.CA.H" and canada.title == "Canada - H"
    assert [o.period for o in canada.observations] == ["2025-Q1", "2025-Q2"]
    assert (canada.latest_period, canada.latest_value) == ("2025-Q2", 14.1)
    assert canada.unit == "Per cent" and canada.unit_multiplier == "Units"
    assert canada.dimensions[1].code == "CA" and canada.dimensions[1].label == "Canada"
    assert [o.period for o in us.observations] == ["2025-Q1"]
    request = httpx_mock.get_requests()[-1]
    assert request.headers["Accept"].startswith("application/vnd.sdmx.data+csv;version=2.0.0")
    assert "c%5BTIME_PERIOD%5D=ge%3A2025-Q1" in str(request.url)
    assert result.csv_url.endswith("format=csv")


async def test_series_level_rows_fill_attributes(httpx_mock):
    """WS_TC sends attribute-only rows with empty FREQ and TIME_PERIOD."""
    attributes_only = (
        "dataflow,BIS:WS_DSR(1.0): Debt service ratios,I,,CA: Canada,H: Sector H,,,"
        '"770: Percentage of GDP",0: Units,Canada - households\n'
    )
    observation = (
        "dataflow,BIS:WS_DSR(1.0): Debt service ratios,I,Q: Quarterly,CA: Canada,"
        "H: Sector H,2026-Q1,100.0,,,\n"
    )
    _mock_dsr(httpx_mock, _HEADER + attributes_only + observation)
    result = await client.get_series("WS_DSR", "Q.CA.H", last_n=1)
    (series,) = result.series
    assert series.unit == "Percentage of GDP"
    assert series.title == "Canada - households"
    assert series.observations[0].value == 100.0


async def test_short_key_is_refused_before_any_data_call(httpx_mock):
    """The API reads Q.CA on WS_DSR as Q.CA.* and returns every sector."""
    httpx_mock.add_response(url=CATALOGUE, json=_catalogue())
    httpx_mock.add_response(url=STRUCTURE, json=_fix_positions(_dsr_structure()))
    with pytest.raises(InvalidInput, match="needs 3 parts in the order FREQ.BORROWERS_CTY"):
        await client.get_series("WS_DSR", "Q.CA")
    with pytest.raises(InvalidInput, match="needs 3 parts"):
        await client.get_series("WS_DSR", "Q.CA/../x.H")
    assert not any("/data/" in str(r.url) for r in httpx_mock.get_requests())


async def test_open_key_without_period_is_refused(httpx_mock):
    structure = _fix_positions(_dsr_structure())
    codes = [(f"C{i:02d}", f"Area {i}") for i in range(30)]
    structure["data"]["codelists"][1] = _codelist("CL_AREA", codes)
    httpx_mock.add_response(url=CATALOGUE, json=_catalogue())
    httpx_mock.add_response(url=STRUCTURE, json=structure)
    with pytest.raises(InvalidInput, match="can match up to 120 series"):
        await client.get_series("WS_DSR", "*.*.*")


async def test_no_data_404_is_not_found(httpx_mock):
    httpx_mock.add_response(url=CATALOGUE, json=_catalogue())
    httpx_mock.add_response(url=STRUCTURE, json=_fix_positions(_dsr_structure()))
    httpx_mock.add_response(url=DATA, status_code=404, text="<Error>No results for query</Error>")
    with pytest.raises(NotFound, match="No data in BIS dataset WS_DSR for key Q.ZZ.P"):
        await client.get_series("WS_DSR", "Q.ZZ.P")


# The API down (every path answered 503 in late December 2026): bulk files stand in.

BULK = re.compile(r"https://data\.bis\.org/static/bulk/\w+_csv_flat\.zip")


@pytest.fixture
def api_down(httpx_mock):
    file_download.clear_cache()
    httpx_mock.add_response(url=CATALOGUE, status_code=503, is_reusable=True)
    yield
    file_download.clear_cache()


def _zip(csv_text, dataset="WS_DSR"):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            zipfile.ZipInfo(f"{dataset}_csv_flat.csv", (2026, 12, 22, 9, 0, 0)), csv_text
        )
    return out.getvalue()


_BULK_DSR = _HEADER + "".join(
    _row(area, name, sector, period, value)
    for area, name, base in (("CA", "Canada", 14.0), ("US", "United States", 8.0))
    for sector in ("H", "P")
    for period, value in (("2025-Q3", base), ("2025-Q4", base + 1), ("2026-Q1", base + 2))
)


async def test_api_down_series_come_from_the_bulk_file(httpx_mock, api_down):
    httpx_mock.add_response(url=BULK, content=_zip(_BULK_DSR))
    result = await client.get_series("ws_dsr", "Q.CA+US.H", start_period="2025-Q4")
    assert [s.key for s in result.series] == ["Q.CA.H", "Q.US.H"]
    assert [(o.period, o.value) for o in result.series[0].observations] == [
        ("2025-Q4", 15.0),
        ("2026-Q1", 16.0),
    ]
    assert result.dataset_name == "Debt service ratios"
    assert result.series[0].unit == "Per cent"
    assert "is not answering" in result.notes[0] and "2026-12-22" in result.notes[0]
    assert result.csv_url == bulk.url("WS_DSR") == str(result.provenance.url)
    # The file is downloaded once for every later question.
    latest = await client.get_series("WS_DSR", "*.*.P", last_n=1, lang="fr")
    assert [(s.key, s.latest_period) for s in latest.series] == [
        ("Q.CA.P", "2026-Q1"),
        ("Q.US.P", "2026-Q1"),
    ]
    assert latest.notes[0].startswith("L'API des statistiques de la BRI ne répond pas")
    assert sum("static/bulk" in str(r.url) for r in httpx_mock.get_requests()) == 1


async def test_api_down_keys_are_still_checked(httpx_mock, api_down):
    httpx_mock.add_response(url=BULK, content=_zip(_BULK_DSR))
    with pytest.raises(InvalidInput, match="needs 3 parts in the order FREQ.BORROWERS_CTY"):
        await client.get_series("WS_DSR", "Q.CA")
    with pytest.raises(NotFound, match="no values for key Q.ZZ.H"):
        await client.get_series("WS_DSR", "Q.ZZ.H")


async def test_api_down_describe_and_list(httpx_mock, api_down):
    httpx_mock.add_response(url=BULK, content=_zip(_BULK_DSR))
    described = await client.describe_dataset("WS_DSR")
    assert described.key_template == "FREQ.BORROWERS_CTY.DSR_BORROWERS"
    assert described.example_key == "Q.CA.*"
    assert [(c.id, c.name) for c in described.dimensions[1].codes] == [
        ("CA", "Canada"),
        ("US", "United States"),
    ]
    assert "2026-12-22" in (described.provenance.coverage or "")
    listed = await client.list_datasets()
    versions = {d.id: d.version for d in listed.datasets}
    assert versions["WS_TC"] == "2.0" and versions["WS_DSR"] == "1.0"
    assert (listed.provenance.coverage or "").startswith("The BIS statistics API is not answering")


async def test_api_down_comparison(httpx_mock, api_down):
    httpx_mock.add_response(url=BULK, content=_zip(_BULK_DSR))
    result = await client.compare_countries("household_debt_service_ratio", compare_with=["US"])
    assert (result.canada_rank, result.rank_period) == (1, "2026-Q1")
    assert "bulk download file" in result.notes[0]


async def test_only_the_data_call_down_uses_the_bulk_file(httpx_mock):
    file_download.clear_cache()
    httpx_mock.add_response(url=CATALOGUE, json=_catalogue())
    httpx_mock.add_response(url=STRUCTURE, json=_fix_positions(_dsr_structure()))
    httpx_mock.add_response(url=DATA, status_code=503, is_reusable=True)
    httpx_mock.add_response(url=BULK, content=_zip(_BULK_DSR))
    result = await client.get_series("WS_DSR", "Q.CA.H", last_n=1)
    assert result.series[0].latest_value == 16.0
    assert result.csv_url == bulk.url("WS_DSR")
    file_download.clear_cache()


async def test_bulk_series_level_rows_fill_attributes(httpx_mock, api_down):
    """WS_TC's file has attribute rows with an empty FREQ, after the observations."""
    name = "dataflow,BIS:WS_DSR(1.0): Debt service ratios,I,"
    text = (
        _HEADER
        + f"{name}Q: Quarterly,CA: Canada,H: Sector H,2026-Q1,100.0,,,\n"
        + f'{name},CA: Canada,H: Sector H,,,"770: Percentage of GDP",0: Units,Canada - H\n'
        + f'{name},US: United States,H: Sector H,,,"799: Other",0: Units,US - H\n'
    )
    httpx_mock.add_response(url=BULK, content=_zip(text))
    result = await client.get_series("WS_DSR", "Q.CA.H")
    assert result.series[0].unit == "Percentage of GDP"
    assert result.series[0].title == "Canada - H"


async def test_api_and_bulk_file_both_down(httpx_mock, api_down):
    httpx_mock.add_response(url=BULK, status_code=404, is_reusable=True)
    with pytest.raises(UpstreamUnavailable, match="BIS statistics API did not answer"):
        await client.get_series("WS_DSR", "Q.CA.H")


async def test_api_down_without_a_usable_file(httpx_mock, api_down, monkeypatch):
    # No bulk file for this dataset, so none is asked for.
    with pytest.raises(UpstreamUnavailable, match="BIS statistics API did not answer"):
        await client.describe_dataset("WS_NA_SEC_C3")
    monkeypatch.setattr(client.constants, "MAX_BULK_BYTES", 10)
    httpx_mock.add_response(url=BULK, content=_zip(_BULK_DSR), is_reusable=True)
    with pytest.raises(UpstreamUnavailable, match="too large to read here.*WS_LBS_D_PUB_csv"):
        await client.describe_dataset("WS_LBS_D_PUB")


async def test_an_outage_page_is_not_read_as_a_bulk_file(httpx_mock, api_down):
    httpx_mock.add_response(url=BULK, text="<html>Maintenance</html>")
    with pytest.raises(UpstreamUnavailable, match="BIS statistics API did not answer"):
        await client.get_series("WS_DSR", "Q.CA.H")


async def test_bulk_row_cap(httpx_mock, api_down, monkeypatch):
    monkeypatch.setattr(client.constants, "MAX_BULK_ROWS", 3)
    httpx_mock.add_response(url=BULK, content=_zip(_BULK_DSR))
    with pytest.raises(InvalidInput, match="can match up to 4 series"):
        await client.get_series("WS_DSR", "*.*.*")
    kept = await client.get_series("WS_DSR", "Q.CA.*", last_n=1)
    assert len(kept.series) == 2


@pytest.mark.parametrize(
    ("period", "first", "last"),
    [
        ("2026", "2026-01-01", "2026-12-31"),
        ("2026-Q1", "2026-01-01", "2026-03-31"),
        ("2026-S2", "2026-07-01", "2026-12-31"),
        ("2024-02", "2024-02-01", "2024-02-29"),
        ("2026-W01", "2025-12-29", "2026-01-04"),
        ("2026-09-30", "2026-09-30", "2026-09-30"),
    ],
)
def test_period_spans(period, first, last):
    span = bulk._span(period)
    assert span is not None and [d.isoformat() for d in span] == [first, last]


def test_unknown_period_has_no_span():
    assert bulk._span("2026-13") is None and bulk._span("latest") is None


async def test_bad_periods_are_refused_in_french():
    with pytest.raises(InvalidInput, match="^Entrée invalide : start_period '2020Q1'"):
        await client.get_series("WS_DSR", "Q.CA.P", start_period="2020Q1", lang="fr")
    with pytest.raises(InvalidInput, match="last_n"):
        await client.get_series("WS_DSR", "Q.CA.P", last_n=0)


async def test_observation_cap_keeps_latest_of_each_series(httpx_mock, monkeypatch):
    monkeypatch.setattr(client.constants, "MAX_OBSERVATIONS", 2)
    _mock_dsr(
        httpx_mock,
        _HEADER
        + "".join(_row("CA", "Canada", "H", f"202{y}-Q1", y) for y in range(5))
        + "".join(_row("US", "United States", "H", f"202{y}-Q1", y) for y in range(5)),
    )
    result = await client.get_series("WS_DSR", "Q.CA+US.H", last_n=5)
    assert [o.period for o in result.series[0].observations] == ["2024-Q1"]
    assert "only the last 1 of each series" in result.notes[0]


def _cbpol_structure():
    return {
        "data": {
            "dataStructures": [
                _dsd("BIS_CBPOL", [("FREQ", "CL_FREQ"), ("REF_AREA", "CL_BIS_GL_REF_AREA")])
            ],
            "codelists": [
                _codelist("CL_FREQ", [("M", "Monthly")]),
                _codelist("CL_BIS_GL_REF_AREA", [("CA", "Canada"), ("US", "United States")]),
            ],
        }
    }


_CBPOL_HEADER = (
    "STRUCTURE,STRUCTURE_ID,ACTION,FREQ:Frequency,REF_AREA:Reference area,"
    "TIME_PERIOD:Time period or range,OBS_VALUE:Observation Value,"
    "UNIT_MEASURE:Unit of measure,COMPILATION:Compilation\n"
)


def _cbpol(area, name, period, value):
    return (
        f"dataflow,BIS:WS_CBPOL(1.0): Central bank policy rates,I,M: Monthly,{area}: {name},"
        f'{period},{value},368: Per cent per year,"From 1 Jun 1994 onwards: target, overnight"\n'
    )


async def test_compare_ranks_canada_trims_stale_series_and_notes_euro(httpx_mock):
    httpx_mock.add_response(url=CATALOGUE, json=_catalogue())
    httpx_mock.add_response(url=STRUCTURE, json=_cbpol_structure())
    httpx_mock.add_response(
        url=DATA,
        text=_CBPOL_HEADER
        + _cbpol("CA", "Canada", "2026-08", 2.5)
        + _cbpol("CA", "Canada", "2026-09", 2.25)
        + _cbpol("US", "United States", "2026-09", 3.875)
        + _cbpol("JP", "Japan", "2026-09", 1.25)
        + _cbpol("XM", "Euro area", "2026-09", 2.5)
        # France stopped in 1998: lastNObservations still sends its last values.
        + _cbpol("FR", "France", "1998-12", 3.0),
    )
    result = await client.compare_countries("policy_rate", compare_with=["G7", "euro area"])
    assert [c.area_code for c in result.countries] == ["CA", "US", "JP", "XM"]
    # XM is an aggregate and is not ranked; 2026-09 has CA, US and JP.
    assert (result.canada_rank, result.rank_period, result.ranked_countries) == (2, "2026-09", 3)
    assert any("FR, DE, IT" in n for n in result.notes)
    assert any("EURO_AREA" in n for n in result.notes)
    request = httpx_mock.get_requests()[-1]
    assert "/WS_CBPOL/1.0/M.CA+US+GB+FR+DE+IT+JP+XM" in str(request.url)
    assert "lastNObservations=60" in str(request.url)


async def test_compare_needs_canada_and_known_indicator(httpx_mock):
    with pytest.raises(InvalidInput, match="Unknown indicator 'gdp'"):
        await client.compare_countries("gdp")
    with pytest.raises(InvalidInput, match="not a BIS area code"):
        await client.compare_countries("policy_rate", compare_with=["Canada"])
    httpx_mock.add_response(url=CATALOGUE, json=_catalogue())
    httpx_mock.add_response(url=STRUCTURE, json=_cbpol_structure())
    httpx_mock.add_response(
        url=DATA, text=_CBPOL_HEADER + _cbpol("US", "United States", "2026-09", 3.9)
    )
    with pytest.raises(NotFound, match="no policy_rate values for Canada"):
        await client.compare_countries("policy_rate", compare_with=["US"])


async def test_compare_in_french(httpx_mock):
    httpx_mock.add_response(url=CATALOGUE, json=_catalogue())
    httpx_mock.add_response(url=STRUCTURE, json=_cbpol_structure())
    httpx_mock.add_response(url=DATA, text=_CBPOL_HEADER + _cbpol("CA", "Canada", "2026-09", 2.25))
    result = await client.compare_countries("policy_rate", compare_with=["NZ"], lang="fr")
    assert result.indicator_label.startswith("Taux directeur")
    assert result.notes == [
        (
            "Aucune valeur pour : NZ (non couverts par WS_CBPOL, ou sans "
            "données pour les périodes demandées)."
        )
    ]
    assert result.canada_rank is None


# ---- A 200 answer that is not SDMX-CSV (review fixes, 2026-11) ----------------------
# Cached as text for 6 hours, an HTML page raised "unexpected SDMX-CSV columns" on every
# call that long, and an empty body was reported as "no values for key" (NotFound): an
# outage read as "no data". Both are now refused inside the cached fetch.

_BIS_PAGE = (
    "<!DOCTYPE html>\n<html><head><title>Service unavailable</title></head>\n"
    "<body><h1>Service unavailable</h1></body></html>\n"
)


@pytest.mark.parametrize(
    ("bad_body", "message"),
    [
        pytest.param(_BIS_PAGE, "unexpected SDMX-CSV columns", id="html-page"),
        pytest.param("<html></html>", "unexpected SDMX-CSV columns", id="one-line-html"),
        pytest.param("\r\n" + _BIS_PAGE, "unexpected SDMX-CSV columns", id="page-after-blank"),
        pytest.param("", "empty body", id="empty-body"),
        pytest.param("\n\n", "empty body", id="blank-body"),
    ],
)
async def test_get_series_refuses_a_200_answer_that_is_not_sdmx_csv(httpx_mock, bad_body, message):
    _mock_dsr(httpx_mock, bad_body)
    with pytest.raises(UpstreamError, match=message):
        await client.get_series("WS_DSR", "Q.CA.H", last_n=2)
    # Nothing was cached: the next call reads the real answer.
    httpx_mock.add_response(url=DATA, text=_HEADER + _row("CA", "Canada", "H", "2025-Q2", 14.1))
    result = await client.get_series("WS_DSR", "Q.CA.H", last_n=2)
    assert result.series[0].latest_value == 14.1
    assert result.provenance.cached is False


@pytest.mark.parametrize("bad_body", [_BIS_PAGE, ""], ids=["html-page", "empty-body"])
async def test_compare_refuses_a_200_answer_that_is_not_sdmx_csv(httpx_mock, bad_body):
    httpx_mock.add_response(url=CATALOGUE, json=_catalogue())
    httpx_mock.add_response(url=STRUCTURE, json=_cbpol_structure())
    httpx_mock.add_response(url=DATA, text=bad_body)
    with pytest.raises(UpstreamError):
        await client.compare_countries("policy_rate", compare_with=["US"])
    httpx_mock.add_response(url=DATA, text=_CBPOL_HEADER + _cbpol("CA", "Canada", "2026-09", 2.25))
    result = await client.compare_countries("policy_rate", compare_with=["US"])
    assert result.countries[0].latest_value == 2.25


async def test_sdmx_csv_refusal_is_in_french(httpx_mock):
    _mock_dsr(httpx_mock, _BIS_PAGE)
    with pytest.raises(UpstreamError, match="colonnes SDMX-CSV inattendues"):
        await client.get_series("WS_DSR", "Q.CA.H", last_n=2, lang="fr")
    httpx_mock.add_response(url=DATA, text="")
    with pytest.raises(UpstreamError, match="corps vide"):
        await client.get_series("WS_DSR", "Q.CA.H", last_n=2, lang="fr")


async def test_a_header_with_no_rows_is_still_no_values(httpx_mock):
    # A well-formed answer with a header and no observations is what it was: no values
    # (the BIS itself says "no data" with a 404).
    _mock_dsr(httpx_mock, _HEADER)
    with pytest.raises(NotFound, match="has no values for key Q.CA.H"):
        await client.get_series("WS_DSR", "Q.CA.H", last_n=2)


@pytest.mark.parametrize("lead", ["\n", "\r\n\r\n", "  \n\t\n"], ids=["lf", "crlf", "spaces"])
async def test_a_valid_csv_after_blank_lines_is_read_not_reported_as_no_values(httpx_mock, lead):
    """The pre-cache check skipped blank lines to find the header but the parser took a
    blank first line as an empty header and returned no series: the body passed the check,
    was cached, and was then reported as "no values for key"."""
    _mock_dsr(httpx_mock, lead + _HEADER + _row("CA", "Canada", "H", "2025-Q2", 14.1))
    result = await client.get_series("WS_DSR", "Q.CA.H", last_n=1)
    assert [(o.period, o.value) for o in result.series[0].observations] == [("2025-Q2", 14.1)]


_EER_HEADER = (
    "STRUCTURE,STRUCTURE_ID,ACTION,FREQ:Frequency,EER_TYPE:Type,EER_BASKET:Basket,"
    "REF_AREA:Reference area,TIME_PERIOD:Time period or range,OBS_VALUE:Observation Value,"
    "UNIT_MEASURE:Unit of measure\n"
)


@pytest.mark.parametrize(
    ("lang", "said"), [("en", "change since the index's base period"), ("fr", "niveaux d'indice")]
)
async def test_a_rank_of_index_levels_says_what_it_ranks(httpx_mock, lang, said):
    """An index level shows the change since a base period: "Canada ranks 2nd" on it was read
    as the second strongest currency (or the second dearest homes)."""
    catalogue = _catalogue()
    catalogue["data"]["dataflows"].append(
        {
            "id": "WS_EER",
            "name": "Effective exchange rates",
            "version": "1.0",
            "structure": _DSD_URN.replace("BIS_DSR", "BIS_EER"),
        }
    )
    dims = [("FREQ", "F"), ("EER_TYPE", "T"), ("EER_BASKET", "B"), ("REF_AREA", "A")]
    structure = {
        "data": {
            "dataStructures": [_dsd("BIS_EER", dims)],
            "codelists": [
                _codelist("F", [("M", "Monthly")]),
                _codelist("T", [("R", "Real")]),
                _codelist("B", [("B", "Broad")]),
                _codelist("A", [("CA", "Canada"), ("US", "United States")]),
            ],
        }
    }
    httpx_mock.add_response(url=CATALOGUE, json=catalogue)
    httpx_mock.add_response(url=STRUCTURE, json=structure)
    httpx_mock.add_response(
        url=DATA,
        text=_EER_HEADER
        + "".join(
            f"dataflow,BIS:WS_EER(1.0): x,I,M: Monthly,R: Real,B: Broad,{area},2026-10,{value},x\n"
            for area, value in (("CA: Canada", 98.5), ("US: United States", 110.2))
        ),
    )
    result = await client.compare_countries(
        "real_effective_exchange_rate", compare_with=["US"], lang=lang
    )
    assert result.canada_rank == 2
    assert any(said in n for n in result.notes)


async def test_api_down_index_rank_says_what_it_ranks(httpx_mock, api_down):
    """The bulk file's answer is ranked too, so it needs the same note beside its own."""
    rows = "".join(
        f"dataflow,BIS:WS_EER(1.0): Effective exchange rates,I,M: Monthly,R: Real,B: Broad,"
        f"{area},2026-10,{value},x\n"
        for area, value in (("CA: Canada", 98.5), ("US: United States", 110.2))
    )
    httpx_mock.add_response(url=BULK, content=_zip(_EER_HEADER + rows, "WS_EER"))
    result = await client.compare_countries("real_effective_exchange_rate", compare_with=["US"])
    assert result.canada_rank == 2
    assert "bulk download file" in result.notes[0]
    assert any("change since the index's base period" in n for n in result.notes)


def test_only_the_index_indicators_carry_the_rank_note():
    index = {name for name, spec in constants.INDICATORS.items() if "(index" in spec.label_en}
    assert index == {
        "real_house_price_index",
        "real_effective_exchange_rate",
        "nominal_effective_exchange_rate",
    }
