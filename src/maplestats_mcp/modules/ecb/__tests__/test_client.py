"""Tests for ecb/client.py, shaped on live answers from 2026-11-07: SDMX-ML 2.1
structures with English and other names, code lists cut by an "Allowed"
content constraint, csvdata with a KEY column and series attributes, 400 for a
key of the wrong length and 404 for no data."""

from __future__ import annotations

import re
import threading

import pytest

from maplestats_mcp.modules.ecb import client, constants
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError

BASE = "https://data-api.ecb.europa.eu/service/"
CATALOGUE = re.compile(re.escape(BASE + "dataflow/ECB") + r"$")
STRUCTURE = re.compile(re.escape(BASE + "dataflow/ECB/EXR") + r"\?.*")
DATA = re.compile(re.escape(BASE + "data/EXR/") + r".*")

_NS = (
    'xmlns:mes="http://www.sdmx.org/resources/sdmxml/schemas/v2_1/message" '
    'xmlns:str="http://www.sdmx.org/resources/sdmxml/schemas/v2_1/structure" '
    'xmlns:com="http://www.sdmx.org/resources/sdmxml/schemas/v2_1/common"'
)

_CATALOGUE = f"""<?xml version='1.0' encoding='UTF-8'?><mes:Structure {_NS}><mes:Structures>
<str:Dataflows>
<str:Dataflow id="EXR" agencyID="ECB" version="1.0"><com:Name xml:lang="en">Exchange Rates</com:Name>
<str:Structure><Ref id="ECB_EXR1" agencyID="ECB" version="1.0" class="DataStructure"/></str:Structure></str:Dataflow>
<str:Dataflow id="ZZZ" agencyID="ECB" version="1.0"><com:Name xml:lang="de">Etwas</com:Name>
<str:Structure><Ref id="ECB_ZZZ" agencyID="ECB" version="1.0" class="DataStructure"/></str:Structure></str:Dataflow>
</str:Dataflows></mes:Structures></mes:Structure>"""


def _codelist(cl: str, codes: list[tuple[str, str]]) -> str:
    items = "".join(
        f'<str:Code id="{c}"><com:Name xml:lang="en">{n}</com:Name></str:Code>' for c, n in codes
    )
    return f'<str:Codelist id="{cl}" agencyID="ECB" version="1.0">{items}</str:Codelist>'


def _dim(dim: str, position: int, cl: str) -> str:
    return (
        f'<str:Dimension id="{dim}" position="{position}">'
        f'<str:ConceptIdentity><Ref id="{dim}" class="Concept"/></str:ConceptIdentity>'
        f'<str:LocalRepresentation><str:Enumeration><Ref id="{cl}" class="Codelist"/>'
        "</str:Enumeration></str:LocalRepresentation></str:Dimension>"
    )


_STRUCTURE = f"""<?xml version='1.0' encoding='UTF-8'?><mes:Structure {_NS}><mes:Structures>
<str:Codelists>
{_codelist("CL_FREQ", [("D", "Daily"), ("M", "Monthly")])}
{_codelist("CL_CURRENCY", [("CAD", "Canadian dollar"), ("USD", "US dollar"), ("EUR", "Euro"), ("XXX", "Unused")])}
{_codelist("CL_EXR_TYPE", [("SP00", "Spot")])}
{_codelist("CL_EXR_SUFFIX", [("A", "Average or standardised measure for given frequency")])}
{_codelist("CL_UNIT", [("CAD", "Canadian dollar"), ("PCPA", "Percent per annum")])}
{_codelist("CL_UNIT_MULT", [("0", "Units"), ("6", "Millions")])}
</str:Codelists>
<str:Concepts><str:ConceptScheme id="ECB_CONCEPTS">
<str:Concept id="CURRENCY"><com:Name xml:lang="en">Currency</com:Name></str:Concept>
</str:ConceptScheme></str:Concepts>
<str:DataStructures><str:DataStructure id="ECB_EXR1" agencyID="ECB" version="1.0">
<str:DataStructureComponents><str:DimensionList>
{_dim("FREQ", 1, "CL_FREQ")}{_dim("CURRENCY", 2, "CL_CURRENCY")}
{_dim("CURRENCY_DENOM", 3, "CL_CURRENCY")}{_dim("EXR_TYPE", 4, "CL_EXR_TYPE")}
{_dim("EXR_SUFFIX", 5, "CL_EXR_SUFFIX")}
<str:TimeDimension id="TIME_PERIOD" position="6"/>
</str:DimensionList></str:DataStructureComponents></str:DataStructure></str:DataStructures>
<str:Constraints><str:ContentConstraint id="EXR_CONSTRAINTS" type="Allowed">
<str:ConstraintAttachment><str:Dataflow><Ref id="EXR" class="Dataflow"/></str:Dataflow></str:ConstraintAttachment>
<str:CubeRegion include="true"><com:KeyValue id="CURRENCY"><com:Value>CAD</com:Value><com:Value>USD</com:Value></com:KeyValue></str:CubeRegion>
</str:ContentConstraint></str:Constraints>
</mes:Structures></mes:Structure>"""

_HEADER = (
    "KEY,FREQ,CURRENCY,CURRENCY_DENOM,EXR_TYPE,EXR_SUFFIX,TIME_PERIOD,OBS_VALUE,OBS_STATUS,"
    "TITLE,TITLE_COMPL,UNIT,UNIT_MULT\n"
)
_DATA = _HEADER + (
    "EXR.D.CAD.EUR.SP00.A,D,CAD,EUR,SP00,A,2026-11-05,1.5675,A,Canadian dollar/Euro ECB "
    'reference exchange rate,"ECB reference exchange rate, Canadian dollar/Euro, 2.15 pm (C.E.T.)",'
    "CAD,0\n"
    "EXR.D.CAD.EUR.SP00.A,D,CAD,EUR,SP00,A,2026-11-04,1.5701,A,Canadian dollar/Euro ECB "
    'reference exchange rate,"ECB reference exchange rate, Canadian dollar/Euro, 2.15 pm (C.E.T.)",'
    "CAD,0\n"
    "EXR.D.CAD.EUR.SP00.A,D,CAD,EUR,SP00,A,2026-11-06,NaN,A,Canadian dollar/Euro ECB "
    'reference exchange rate,"ECB reference exchange rate, Canadian dollar/Euro, 2.15 pm (C.E.T.)",'
    "CAD,0\n"
)
_NODATA = _HEADER + (
    "EXR.D.CAD.EUR.SP00.A,D,CAD,EUR,SP00,A,,,,Canadian dollar/Euro ECB reference exchange "
    "rate,,CAD,0\n"
    "EXR.D.USD.EUR.SP00.A,D,USD,EUR,SP00,A,,,,US dollar/Euro ECB reference exchange rate,,USD,0\n"
)


@pytest.fixture
def exr(httpx_mock):
    httpx_mock.add_response(url=CATALOGUE, text=_CATALOGUE, is_optional=True)
    httpx_mock.add_response(url=STRUCTURE, text=_STRUCTURE, is_optional=True)


async def test_indicator_rows_sorted_with_canadian_pair(exr, httpx_mock):
    httpx_mock.add_response(url=DATA, text=_DATA)
    result = await client.get_indicator("eur_cad", last_n=5)
    assert [(r.date, r.value) for r in result.rows] == [
        ("2026-11-04", 1.5701),
        ("2026-11-05", 1.5675),
    ]
    row = result.rows[0]
    assert (row.series_id, row.unit, row.frequency) == (
        "EXR.D.CAD.EUR.SP00.A",
        "CAD per EUR",
        "Daily",
    )
    assert "FXEURCAD" in (result.compare_with_canada or "")
    assert result.series[0].key == "D.CAD.EUR.SP00.A"
    assert "format=csvdata" in result.csv_url
    assert "ECB statistics" in (result.provenance.licence or "")
    request = httpx_mock.get_requests(url=DATA)[0]
    assert request.url.params["lastNObservations"] == "5"


async def test_describe_keeps_allowed_codes_and_filters(exr):
    structure = await client.describe_dataset("exr")
    assert structure.key_template == "FREQ.CURRENCY.CURRENCY_DENOM.EXR_TYPE.EXR_SUFFIX"
    currency = structure.dimensions[1]
    assert currency.name == "Currency"
    assert [c.id for c in currency.codes] == ["CAD", "USD"]
    # A dimension the constraint does not name keeps its whole code list.
    assert [c.id for c in structure.dimensions[2].codes] == ["CAD", "USD", "EUR", "XXX"]
    canadian = await client.describe_dataset("EXR", code_query="canadian")
    assert [c.id for c in canadian.dimensions[1].codes] == ["CAD"]
    assert structure.example_key == "D.CAD.EUR.SP00.A"


async def test_search_series_lists_titles(exr, httpx_mock):
    httpx_mock.add_response(url=DATA, text=_NODATA)
    found = await client.search_series("EXR", "D..EUR.SP00.A", query="canadian")
    assert [s.key for s in found.series] == ["D.CAD.EUR.SP00.A"]
    request = httpx_mock.get_requests(url=DATA)[0]
    assert request.url.params["detail"] == "nodata"


async def test_key_checks_and_errors(exr, httpx_mock):
    with pytest.raises(InvalidInput):
        await client.get_series("EXR", "D.CAD.EUR")
    with pytest.raises(InvalidInput):
        await client.get_series("EXR", "D.CAD.EUR.SP00.A", start_period="May 2024")
    httpx_mock.add_response(url=DATA, status_code=404, text="No results found.")
    with pytest.raises(NotFound):
        await client.get_series("EXR", "D.ZZZ.EUR.SP00.A", last_n=1)
    with pytest.raises(NotFound):
        await client.describe_dataset("NOPE")
    with pytest.raises(InvalidInput):
        await client.get_indicator("gdp")


async def test_list_datasets_english_name_and_query(exr):
    listed = await client.list_datasets()
    assert [d.id for d in listed.datasets] == ["EXR", "ZZZ"]
    assert listed.datasets[1].name == "Etwas"
    found = await client.list_datasets(query="exchange", lang="fr")
    assert [d.id for d in found.datasets] == ["EXR"]
    assert found.datasets[0].description and "euro" in found.datasets[0].description


# ---- Review fixes, 2026-11 ----------------------------------------------------------


_GATEWAY_PAGE = (
    "<!DOCTYPE html>\n<html><head><title>Service unavailable</title></head>\n"
    "<body><h1>Service unavailable</h1></body></html>\n"
)


@pytest.mark.parametrize(
    "bad_body",
    [
        pytest.param(_GATEWAY_PAGE, id="html-page"),
        pytest.param("", id="empty-body"),
        pytest.param("<html></html>", id="one-line-html"),
        pytest.param("MESSAGE,CODE\nNo data,404\n", id="csv-of-another-shape"),
    ],
)
async def test_a_200_answer_that_is_not_csvdata_is_not_series_data(exr, httpx_mock, bad_body):
    """An HTML page with HTTP 200 parsed to rows with KEY '': ecb_search_series then listed
    SeriesInfo(key='') as real series (cached 24 h) and ecb_get_series said "no values"
    (cached 2 h). Now it is an upstream error, and nothing is cached."""
    httpx_mock.add_response(url=DATA, text=bad_body)
    with pytest.raises(UpstreamError, match="not CSV data"):
        await client.search_series("EXR", "D..EUR.SP00.A")
    httpx_mock.add_response(url=DATA, text=_NODATA)
    found = await client.search_series("EXR", "D..EUR.SP00.A")
    assert [s.key for s in found.series] == ["D.CAD.EUR.SP00.A", "D.USD.EUR.SP00.A"]
    assert found.provenance.cached is False


@pytest.mark.parametrize("bad_body", [_GATEWAY_PAGE, ""], ids=["html-page", "empty-body"])
async def test_get_series_on_a_200_page_is_an_upstream_error_not_no_data(exr, httpx_mock, bad_body):
    httpx_mock.add_response(url=DATA, text=bad_body)
    with pytest.raises(UpstreamError, match="not CSV data"):
        await client.get_series("EXR", "D.CAD.EUR.SP00.A", last_n=2)
    httpx_mock.add_response(url=DATA, text=_DATA)
    result = await client.get_series("EXR", "D.CAD.EUR.SP00.A", last_n=2)
    assert [r.date for r in result.rows] == ["2026-11-04", "2026-11-05"]
    assert result.provenance.cached is False


async def test_csvdata_refusal_is_in_french(exr, httpx_mock):
    httpx_mock.add_response(url=DATA, text=_GATEWAY_PAGE)
    with pytest.raises(UpstreamError, match="autre chose que des données CSV"):
        await client.get_series("EXR", "D.CAD.EUR.SP00.A", last_n=2, lang="fr")


async def test_a_header_with_no_rows_is_still_an_answer_with_no_values(exr, httpx_mock):
    # A well-formed csvdata answer with a header and no observations is what it was:
    # no values for the key and periods asked for.
    httpx_mock.add_response(url=DATA, text=_HEADER)
    with pytest.raises(NotFound, match="no values"):
        await client.get_series("EXR", "D.CAD.EUR.SP00.A", last_n=2)
    httpx_mock.add_response(url=DATA, text=_HEADER)
    listed = await client.search_series("EXR", "D..EUR.SP00.A")
    assert listed.series == [] and listed.notes


def _big_structure(extra_codes: list[tuple[str, str]]) -> str:
    """The EXR structure with a longer CL_CURRENCY (CURRENCY_DENOM has no constraint)."""
    original = _codelist(
        "CL_CURRENCY",
        [("CAD", "Canadian dollar"), ("USD", "US dollar"), ("EUR", "Euro"), ("XXX", "Unused")],
    )
    longer = _codelist(
        "CL_CURRENCY",
        [("CAD", "Canadian dollar"), ("USD", "US dollar"), ("EUR", "Euro"), *extra_codes],
    )
    assert original in _STRUCTURE
    return _STRUCTURE.replace(original, longer)


async def test_code_query_finds_codes_past_the_cap_and_the_cap_stays(httpx_mock):
    """The cached structure kept only the first 300 codes of a dimension, so a code_query
    for a valid code at position 301 or later found nothing. The cap on what is returned
    is unchanged; it now applies to the matches."""
    cap = constants.MAX_CODES_PER_DIMENSION
    filler = [(f"F{i:03d}", f"Filler currency {i}") for i in range(cap + 49)]
    codes = [*filler, ("ZZZ", "Zorro dollar")]
    httpx_mock.add_response(url=CATALOGUE, text=_CATALOGUE)
    httpx_mock.add_response(url=STRUCTURE, text=_big_structure(codes))

    plain = await client.describe_dataset("EXR")
    denom = plain.dimensions[2]
    assert denom.id == "CURRENCY_DENOM"
    # Three leading codes plus the 350 above; the first 300 are listed.
    assert denom.total_codes == len(codes) + 3
    assert len(denom.codes) == cap and denom.truncated is True
    assert "ZZZ" not in {c.id for c in denom.codes}

    found = (await client.describe_dataset("EXR", code_query="zorro")).dimensions[2]
    assert [c.id for c in found.codes] == ["ZZZ"]
    # What matched fits within the cap, so nothing it matched is left out.
    assert (found.total_codes, found.truncated) == (denom.total_codes, False)

    broad = (await client.describe_dataset("EXR", code_query="currency")).dimensions[2]
    assert len(broad.codes) == cap and broad.truncated is True


async def test_status_flags_reach_the_rows(exr, httpx_mock):
    """The csvdata answer carries OBS_STATUS (A normal, E estimated, F forecast, P
    provisional); the rows dropped it, so a provisional or estimated value looked final."""
    text = _HEADER + (
        "EXR.D.CAD.EUR.SP00.A,D,CAD,EUR,SP00,A,2026-11-03,1.5600,E,Canadian dollar/Euro,"
        "Long title,CAD,0\n"
        "EXR.D.CAD.EUR.SP00.A,D,CAD,EUR,SP00,A,2026-11-04,1.5701,A,Canadian dollar/Euro,"
        "Long title,CAD,0\n"
        "EXR.D.CAD.EUR.SP00.A,D,CAD,EUR,SP00,A,2026-11-05,1.5675,,Canadian dollar/Euro,"
        "Long title,CAD,0\n"
    )
    httpx_mock.add_response(url=DATA, text=text)
    result = await client.get_series("EXR", "D.CAD.EUR.SP00.A", last_n=3)
    # "A" (normal value) is kept as the ECB sends it; an empty cell is no status.
    assert [(r.date, r.status) for r in result.rows] == [
        ("2026-11-03", "E"),
        ("2026-11-04", "A"),
        ("2026-11-05", None),
    ]
    indicator = await client.get_indicator("eur_cad", last_n=3)
    assert [r.status for r in indicator.rows] == ["E", "A", None]


@pytest.mark.parametrize("lead", ["\n", "\r\n\r\n", "  \n"], ids=["lf", "crlf", "spaces"])
async def test_csvdata_after_blank_lines_is_read(exr, httpx_mock, lead):
    """DictReader takes a blank first line as an empty header, so a valid body that began
    with one was refused as "not CSV data" for want of a KEY column."""
    httpx_mock.add_response(url=DATA, text=lead + _DATA)
    result = await client.get_series("EXR", "D.CAD.EUR.SP00.A", last_n=2)
    assert [r.date for r in result.rows] == ["2026-11-04", "2026-11-05"]


async def test_stored_codes_are_bounded_and_the_note_says_what_was_searched(
    httpx_mock, monkeypatch
):
    """The cached structure keeps the codes of every dimension, and a dimension with no
    content constraint keeps its whole code list (tens of thousands of codes on some
    datasets), for a day. Past MAX_STORED_CODES_PER_DIMENSION it keeps the first ones, and
    a code_query says it searched only those, so `truncated` and the note stay honest."""
    monkeypatch.setattr(constants, "MAX_STORED_CODES_PER_DIMENSION", 320)
    filler = [(f"F{i:03d}", f"Filler currency {i}") for i in range(349)]
    codes = [*filler, ("ZZZ", "Zorro dollar")]
    httpx_mock.add_response(url=CATALOGUE, text=_CATALOGUE)
    httpx_mock.add_response(url=STRUCTURE, text=_big_structure(codes))

    # A code inside the stored part is found, and the answer still says the search was cut.
    inside = await client.describe_dataset("EXR", code_query="filler currency 310")
    denom = inside.dimensions[2]
    assert [c.id for c in denom.codes] == ["F310"]
    assert denom.total_codes == len(codes) + 3 and denom.truncated is True
    assert "CURRENCY_DENOM" in (inside.provenance.limits or "")
    assert "first 320 of 353" in (inside.provenance.limits or "")

    # A code past it is not found, and the note says why.
    past = await client.describe_dataset("EXR", code_query="zorro")
    assert past.dimensions[2].codes == [] and past.dimensions[2].truncated is True
    assert "first 320 of 353" in (past.provenance.limits or "")

    # No code_query: the 300 listed are all within what was stored, so no note.
    plain = await client.describe_dataset("EXR")
    assert len(plain.dimensions[2].codes) == constants.MAX_CODES_PER_DIMENSION
    assert plain.provenance.limits is None

    french = await client.describe_dataset("EXR", code_query="zorro", lang="fr")
    assert "320 premiers codes sur 353" in (french.provenance.limits or "")


_KR_HEADER = (
    "KEY,FREQ,REF_AREA,CURRENCY,PROVIDER_FM,INSTRUMENT_FM,PROVIDER_FM_ID,DATA_TYPE_FM,"
    "TIME_PERIOD,OBS_VALUE,OBS_STATUS\n"
)
# Read from the ECB on 2026-12-26: the last changes of the deposit facility rate to June 2024.
_DFR = _KR_HEADER + "".join(
    f"FM.B.U2.EUR.4F.KR.DFR.LEV,B,U2,EUR,4F,KR,DFR,LEV,{day},{value},A\n"
    for day, value in (("2023-08-02", 3.75), ("2023-09-20", 4), ("2024-06-12", 3.75))
)
FM_DATA = re.compile(re.escape(BASE + "data/FM/") + r".*")


@pytest.fixture
def fm(monkeypatch):
    async def dataflow(dataset, lang):
        return "FM", {"name": "Financial market data", "structure": "ECB_FMD2"}

    async def structure(fid, info, lang):
        dims = [{"id": f"D{i}", "name": f"D{i}", "codes": [], "total": 0} for i in range(7)]
        found = client._Structure(dimensions=dims)
        found.labels = {"CL_FREQ": {}, "CL_UNIT": {}, "CL_UNIT_MULT": {}}
        return found, False

    monkeypatch.setattr(client, "_dataflow", dataflow)
    monkeypatch.setattr(client, "_structure", structure)


@pytest.mark.parametrize(
    ("start", "end", "last_n", "expected"),
    [
        # Between two changes: the rate set on 2023-09-20 held throughout.
        ("2024-01", "2024-05", None, ["2023-09-20"]),
        # A window with a change also says which rate it began with.
        ("2024", None, None, ["2023-09-20", "2024-06-12"]),
        ("2024", None, 1, ["2024-06-12"]),
        # A change on the first day is the rate in force that day.
        ("2023-09-20", None, None, ["2023-09-20", "2024-06-12"]),
        # Week 30 begins on 22 July: the June change is the rate in force, not a later one.
        ("2024-W30", None, None, ["2024-06-12"]),
        # Before the first row there is nothing to carry.
        ("2023", None, 2, ["2023-09-20", "2024-06-12"]),
    ],
)
async def test_key_rate_window_begins_with_the_rate_in_force(
    fm, httpx_mock, start, end, last_n, expected
):
    """The series has a row only on the day a rate changes. January to May 2024 has none, and
    the ECB's empty answer was reported as an outage of its portal."""
    text = _DFR if end is None else _DFR.replace(_DFR.splitlines(True)[-1], "")
    httpx_mock.add_response(url=FM_DATA, text=text)
    result = await client.get_indicator(
        "deposit_facility_rate", start_period=start, end_period=end, last_n=last_n
    )
    assert [r.date for r in result.rows] == expected
    sent = httpx_mock.get_requests(url=FM_DATA)[0].url.params
    assert "startPeriod" not in sent and sent.get("endPeriod") == end
    info = result.series[0]
    assert (info.first_period, info.observations) == (expected[0], len(expected))
    carried = any("in force when the period began" in n for n in result.notes)
    assert carried is (expected[0] < client._period_start(start))


def test_week_periods_run_from_monday_to_sunday():
    assert client._period_start("2024-W30") == "2024-07-22"
    assert client._period_end("2024-W30") == "2024-07-28"
    assert client._period_start("2025-W01") == "2024-12-30"


async def test_key_rate_note_is_in_french(fm, httpx_mock):
    httpx_mock.add_response(url=FM_DATA, text=_DFR)
    result = await client.get_indicator("deposit_facility_rate", start_period="2024", lang="fr")
    assert any("taux en vigueur au début de la période" in n for n in result.notes)


async def test_key_rate_window_in_the_future_or_reversed_is_no_data(fm, httpx_mock):
    with pytest.raises(NotFound, match="in the future"):
        await client.get_indicator("deposit_facility_rate", start_period="2999")
    httpx_mock.add_response(url=FM_DATA, text="", headers={"content-type": "text/csv"})
    with pytest.raises(NotFound, match="no values"):
        await client.get_indicator(
            "deposit_facility_rate", start_period="2024-05", end_period="2024-Q1"
        )


async def test_an_empty_csv_answer_to_a_window_is_no_values_not_an_outage(exr, httpx_mock):
    """Live 2026-12-26, a window without observations is HTTP 200, text/csv, no body."""
    httpx_mock.add_response(url=DATA, text="", headers={"content-type": "text/csv"})
    with pytest.raises(NotFound, match="no values"):
        await client.get_series(
            "EXR", "D.CAD.EUR.SP00.A", start_period="2026-11-07", end_period="2026-11-08"
        )
    # The same body with no window asked for is still an outage.
    httpx_mock.add_response(url=DATA, text="", headers={"content-type": "text/csv"})
    with pytest.raises(UpstreamError, match="not CSV data"):
        await client.get_series("EXR", "D.CAD.EUR.SP00.A", last_n=2)


async def test_structure_is_parsed_off_the_event_loop(httpx_mock, monkeypatch):
    """FM's structure is 23 MB; parsed in the coroutine it held every other request."""
    parse, threads = client.parse_structure, []

    def recording(*args):
        threads.append(threading.current_thread().name)
        return parse(*args)

    monkeypatch.setattr(client, "parse_structure", recording)
    httpx_mock.add_response(url=CATALOGUE, text=_CATALOGUE)
    httpx_mock.add_response(url=STRUCTURE, text="<not-closed>")
    with pytest.raises(UpstreamError, match="not readable XML"):
        await client.describe_dataset("EXR")
    httpx_mock.add_response(url=STRUCTURE, text=_STRUCTURE)
    assert (await client.describe_dataset("EXR")).id == "EXR"
    assert len(threads) == 2 and all(name.startswith("maple-parse") for name in threads)
