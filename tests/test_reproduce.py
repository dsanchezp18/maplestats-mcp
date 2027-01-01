"""reproduce_code: builders, renderers, the request probe and the recorder.

No network: argument-only builders need none, and the probe runs against
pytest-httpx. Generated scripts were also run for real on 2026-09-25 (R
4.5, Python with polars, Stata 18) against the sources named in
scripts/smoke_test_modules.py's reproduce steps.
"""

from __future__ import annotations

import ast
import asyncio
import itertools
import json
import re

import httpx
import polars as pl
import pytest

from maplestats_mcp.modules.reproduce import client, probe
from maplestats_mcp.modules.reproduce.render import RENDERERS, _r_column
from maplestats_mcp.modules.reproduce.spec import Code, Filter, Spec
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.errors import InvalidInput
from maplestats_mcp.shared.http import RecordedRequest, api_get, recording


@pytest.fixture(autouse=True)
def _offline_validation(monkeypatch):
    """The CKAN and Valet builders run the tool's own request first, to refuse
    a resource or series that does not exist; here it always succeeds."""
    from maplestats_mcp.modules.boc import client as boc_client
    from maplestats_mcp.modules.ckan import client as ckan_client

    async def found(*args, **kwargs):
        return None

    monkeypatch.setattr(boc_client, "get_observations", found)
    monkeypatch.setattr(ckan_client, "datastore_search", found)


def _by_language(result) -> dict[str, str]:
    return {s.language: s.code for s in result.scripts}


# Builders ------------------------------------------------------------------------


async def test_vectors_all_languages_with_house_layout():
    result = await client.reproduce(
        "wds_get_data_from_vectors", {"vector_ids": [41690973], "latest_n": 3}
    )
    code = _by_language(result)
    assert set(code) == {"r", "python", "stata", "julia", "excel"}
    assert result.source_url.endswith("/t1/wds/rest/getDataFromVectorsAndLatestNPeriods")
    # cansim's vector functions read WDS, which StatCan still serves.
    assert "get_cansim_vector_for_latest_periods(" in code["r"]
    assert "http2=True" in code["python"]  # StatCan rejects HTTP/1.1-only clients
    # House layout: header block, then numbered sections in order.
    for language, text in code.items():
        assert text.lstrip().startswith(("# ====", "* ====", "// ====", "/* ====")), language
        marks = ["0. Setup", "1. Read inputs", "2. Check inputs", "3. Prepare data"]
        positions = [text.index(mark) for mark in marks]
        assert positions == sorted(positions), language
    assert "version 17" in code["stata"] and "log using" in code["stata"]


async def test_every_package_loads_in_setup():
    result = await client.reproduce(
        "wds_get_data_from_vectors", {"vector_ids": [41690973], "latest_n": 3}
    )
    code = _by_language(result)
    read_at = code["r"].index("# 1. Read inputs")
    assert all(m.start() < read_at for m in re.finditer(r"library\(", code["r"]))
    read_at = code["python"].index("# %% 1. Read inputs")
    assert all(
        m.start() < read_at for m in re.finditer(r"^(import|from) ", code["python"], re.MULTILINE)
    )
    read_at = code["julia"].index("# 1. Read inputs")
    assert all(m.start() < read_at for m in re.finditer(r"^using ", code["julia"], re.MULTILINE))


async def test_one_language_on_request():
    result = await client.reproduce(
        "boc_get_observations", {"series_names": ["FXUSDCAD"], "recent": 5}, "python"
    )
    assert [s.language for s in result.scripts] == ["python"]
    assert 'data.unpivot(index="d"' in result.scripts[0].code


async def test_valet_and_socrata_keep_their_filters():
    boc = await client.reproduce(
        "boc_get_observations", {"series_names": ["FXUSDCAD", "V39079"], "recent": 5}
    )
    assert boc.source_url.endswith("/observations/FXUSDCAD,V39079/json?recent=5")
    soda = await client.reproduce(
        "socrata_query_dataset_rows",
        {"portal": "calgary", "dataset_id": "848s-4m4z", "where": "year > 2020", "limit": 10},
    )
    assert soda.source_url == (
        "https://data.calgary.ca/resource/848s-4m4z.csv?%24where=year+%3E+2020&%24limit=10"
    )
    # A grouped query must rebuild $group/$having, or the script returns raw rows.
    grouped = await client.reproduce(
        "socrata_query_dataset_rows",
        {
            "portal": "calgary",
            "dataset_id": "c2es-76ed",
            "select": "permittype, count(*)",
            "group": "permittype",
            "having": "count(*) > 100",
        },
    )
    assert "%24group=permittype" in grouped.source_url
    assert "%24having=count%28%2A%29+%3E+100" in grouped.source_url


async def test_vectors_flatten_one_object_per_vector():
    result = await client.reproduce(
        "wds_get_data_from_vectors", {"vector_ids": [41690973], "latest_n": 3}, "python"
    )
    code = result.scripts[0].code
    assert "item['object']['vectorDataPoint']" in code and "client.post(" in code
    assert "scalarFactorCode" in code
    # A FAILED vector (object without vectorDataPoint) is skipped, not a KeyError.
    block = code[code.index("records = [") :]
    block = block[: block.index("\n]\n") + 3]
    payload = [
        {"status": "FAILED", "object": {"vectorId": 1, "responseStatusCode": 1}},
        {"status": "SUCCESS", "object": {"vectorId": 2, "vectorDataPoint": [{"value": 5}]}},
    ]
    namespace: dict = {"payload": payload}
    exec(block, namespace)  # noqa: S102 - this repository's own generated code
    assert namespace["records"] == [{"vectorId": 2, "value": 5}]


async def test_bad_requests():
    with pytest.raises(InvalidInput):
        await client.reproduce("plan_query", {})
    # Documents and text, not data: no script (checked without any network call).
    with pytest.raises(InvalidInput, match="not data"):
        await client.reproduce("gazette_get_notice", {"url": "https://gazette.gc.ca/x"})
    with pytest.raises(InvalidInput):
        await client.reproduce("wds_get_cube_metadata", {"product_id": 12})
    with pytest.raises(InvalidInput):
        await client.reproduce("boc_get_observations", {})


# Renderers ---------------------------------------------------------------------------


def _render(spec: Spec) -> dict[str, str]:
    rendered = {lang: RENDERERS[lang](spec, "example_tool") for lang in RENDERERS}
    return {lang: out[0] for lang, out in rendered.items() if out is not None}


def test_filters_run_on_source_names_in_every_language():
    spec = Spec(
        kind="csv",
        url="https://x.ca/f.csv",
        file_name="f.csv",
        method="exact",
        filters=[
            Filter("is", ["Company Name"], " TC Energy "),
            Filter("starts", ["Fiscal Year"], "2023"),
            Filter("ge", ["Date"], "2024-01-01"),
            Filter("ge", ["Value"], 1000),
        ],
    )
    code = _render(spec)
    assert 'str_to_lower(str_trim(`Company Name`)) == "tc energy"' in code["r"]
    assert 'str_starts(as.character(`Fiscal Year`), fixed("2023"))' in code["r"]
    assert "pl.col('Value').cast(pl.Float64, strict=False) >= 1000" in code["python"]
    assert "str.strip_chars().str.to_lowercase() == 'tc energy'" in code["python"]
    assert 'startswith(string(coalesce(row["Fiscal Year"], "")), "2023")' in code["julia"]
    # Filters come before name cleaning, so they use the source's names.
    assert code["r"].index("filter(") < code["r"].index("clean_names()")


def test_terms_filter_needs_every_word_somewhere():
    spec = Spec(
        kind="csv",
        url="https://x.ca/f.csv",
        file_name="f.csv",
        method="exact",
        filters=[
            Filter("terms", ["title-titre-eng", "description-eng"], "snow removal"),
            Filter("contains", ["buyerName-nomAcheteur-eng"], "Public Works"),
        ],
    )
    code = _render(spec)
    # Every query word must match somewhere, as in the tools that filter files.
    assert code["python"].count(".str.contains('snow'") == 1
    assert ".str.contains('removal'" in code["python"]
    assert "`buyerName-nomAcheteur-eng`" in code["r"]
    assert 'occursin("public works"' in code["julia"]
    # Stata filters inside its Python block, before long names are truncated.
    assert "python:" in code["stata"] and "data.filter(" in code["stata"]


def test_json_record_field_and_post_form():
    spec = Spec(
        kind="json",
        url="https://x.ca/query",
        file_name="q.json",
        method="exact",
        records_path=["features"],
        record_field="attributes",
        post_form={"where": "1=1", "f": "json"},
        headers={"Accept": "application/json"},
    )
    code = _render(spec)
    assert 'payload[["features"]][["attributes"]]' in code["r"]
    assert 'req_body_form(!!!list(`where` = "1=1", `f` = "json"))' in code["r"]
    assert "[row['attributes'] for row in payload['features']]" in code["python"]
    assert "data={'where': '1=1', 'f': 'json'}" in code["python"]
    assert '"Content-Type" => "application/x-www-form-urlencoded"' in code["julia"]


def test_html_tables_skip_julia_and_xlsx_reads_its_sheet():
    html = _render(Spec(kind="html_table", url="https://x.ca/p", file_name="p.html", method="m"))
    assert "julia" not in html and "html_table()" in html["r"]
    assert "pd.read_html" in html["python"]
    xlsx = _render(
        Spec(
            kind="xlsx",
            url="https://x.ca/d.xlsx",
            file_name="d.xlsx",
            method="m",
            sheet="Table 1",
            skip_rows=1,
        )
    )
    assert 'read_xlsx("data/raw/d.xlsx", sheet = "Table 1", start_row = 2)' in xlsx["r"]
    assert 'sheet("Table 1") cellrange(A2) firstrow' in xlsx["stata"]


def test_file_kind_downloads_without_a_table():
    code = _render(Spec(kind="file", url="https://x.ca/a.txt", file_name="a.txt", method="m"))
    assert "2. Check inputs" not in code["r"] and "download.file" in code["r"]
    assert 'copy "https://x.ca/a.txt"' in code["stata"]


def test_stata_python_blocks_are_one_line_statements():
    from maplestats_mcp.modules.reproduce.render import stata_statements

    code = (
        "import httpx  # client\n"
        "with httpx.Client(\n"
        "    timeout=300,\n"
        ") as client:\n"
        "    response = client.get(  # fetch\n"
        '        "https://x.ca"\n'
        "    )\n"
        "    data = response.json()\n"
        "rows = []\n"
        "for item in data:\n"
        "    if item:\n"
        "        rows.append(item)\n"
    )
    out = stata_statements(code).splitlines()
    assert out[0] == "import httpx"
    assert out[1] == (
        'with httpx.Client(timeout=300) as client: response = client.get("https://x.ca"); '
        "data = response.json()"
    )
    assert out[2] == "rows = []"
    assert out[3].startswith("exec(") and "for item in data:" in eval(out[3][5:-1])


# Probe ---------------------------------------------------------------------------------


def test_find_records_locates_rows():
    assert probe.find_records([{"a": 1}]) == {}
    assert probe.find_records({"features": [{"attributes": {"a": 1}}]}) == {
        "records_path": ["features"],
        "record_field": "attributes",
    }
    geojson = {"type": "FeatureCollection", "features": [{"properties": {"a": 1}}]}
    assert probe.find_records(geojson)["record_field"] == "properties"
    assert probe.find_records({"result": {"results": [{"a": 1}, {"a": 2}]}, "help": "x"}) == {
        "records_path": ["result", "results"]
    }
    assert probe.find_records({"id": 1, "name": "x"}) == {"single_object": True}
    # SDG data files: one list per column.
    assert probe.find_records({"Year": [2015, 2016], "Value": [1.0, 2.0]}) == {"columnar": True}
    recalls = {"ResultSet": [[{"Name": "Recall number", "Value": {"Literal": "2023191"}}]]}
    assert probe.find_records(recalls) == {"records_path": ["ResultSet"], "name_value": True}
    wds = [{"status": "SUCCESS", "object": {"vectorDataPoint": [{"value": 1}]}}]
    assert probe.find_records(wds) == {
        "records_path": ["object", "vectorDataPoint"],
        "each_item": True,
    }
    assert probe.find_records([{"status": "SUCCESS", "object": {"vectorId": 1}}]) == {
        "record_field": "object"
    }


def test_choose_takes_the_last_endpoint_and_its_first_page():
    requests = [
        RecordedRequest("GET", "https://x.ca/meta", b"", "", status=200),
        RecordedRequest("GET", "https://x.ca/data?offset=0", b"", "", status=200),
        RecordedRequest("GET", "https://x.ca/data?offset=500", b"", "", status=200),
        RecordedRequest("GET", "https://x.ca/broken", b"", "", status=500),
    ]
    chosen, pages = probe.choose(requests)
    assert chosen is not None and chosen.url.endswith("offset=0") and pages == 2
    # The endpoint the result names as its source wins over later lookups.
    search = [
        RecordedRequest("GET", "https://x.ca/package_search?q=a", b"", "", status=200),
        RecordedRequest("GET", "https://x.ca/package_show?id=1", b"", "", status=200),
        RecordedRequest("HEAD", "https://x.ca/file.csv", b"", "", status=200),
    ]
    chosen, _ = probe.choose(search, "https://x.ca/package_search")
    assert chosen is not None and chosen.url.endswith("q=a")
    # A named web page the tool mined for an API call loses to that call.
    mined = [
        RecordedRequest(
            "GET", "https://api.x.ca/tile", b"", "", status=200, response_type="text/plain"
        ),
        RecordedRequest(
            "GET", "https://x.ca/dashboard/", b"", "", status=200, response_type="text/html"
        ),
    ]
    chosen, _ = probe.choose(mined, "https://x.ca/dashboard/")
    assert chosen is not None and chosen.url == "https://api.x.ca/tile"


def test_choose_skips_count_only_requests():
    # ArcGIS count first (ab_wildfire, eps): the same endpoint, first request.
    arcgis = [
        RecordedRequest(
            "GET", "https://x.ca/0/query?where=1%3D1&returnCountOnly=true", b"", "", status=200
        ),
        RecordedRequest("GET", "https://x.ca/0/query?where=1%3D1&outFields=*", b"", "", status=200),
    ]
    chosen, pages = probe.choose(arcgis)
    assert chosen is not None and "outFields" in chosen.url and pages == 1
    # The same as a POST form.
    posted = [
        RecordedRequest(
            "POST",
            "https://x.ca/0/query",
            b"where=1%3D1&returnCountOnly=true",
            "application/x-www-form-urlencoded",
            status=200,
        ),
        RecordedRequest(
            "POST",
            "https://x.ca/0/query",
            b"where=1%3D1&outFields=*",
            "application/x-www-form-urlencoded",
            status=200,
        ),
    ]
    chosen, _ = probe.choose(posted)
    assert chosen is not None and b"outFields" in chosen.body
    # Opendatasoft count last (electricity Quebec): /records?limit=0 after the export.
    ods = [
        RecordedRequest("GET", "https://x.ca/d/exports/json?limit=24", b"", "", status=200),
        RecordedRequest("GET", "https://x.ca/d/records?limit=0", b"", "", status=200),
    ]
    chosen, _ = probe.choose(ods)
    assert chosen is not None and "exports/json" in chosen.url
    # A tool that only counts still gets its one request.
    chosen, _ = probe.choose(arcgis[:1])
    assert chosen is not None and "returnCountOnly" in chosen.url


# A fan-out: one request per province to one endpoint family, after a metadata call. The
# result's URL is the template, as cmhc_list_metropolitan_areas's was before #267.
_PROVINCES = "https://x.ca/Navigation/MetsByProvince/"
_TEMPLATE = _PROVINCES + "{province_id}"


def _fan_out_requests(order: tuple[str, ...]) -> list[RecordedRequest]:
    requests = [RecordedRequest("GET", "https://x.ca/provinces", b"", "", status=200)]
    requests += [RecordedRequest("GET", _PROVINCES + p, b"", "", status=200) for p in order]
    return requests


@pytest.mark.parametrize("order", list(itertools.permutations(("59", "10", "48", "9"))))
def test_choose_refuses_a_fan_out_whatever_order_it_started_in(order):
    # Requests are recorded as they start, and a gather's start order is whatever the
    # rate limiter and the source make it. The answer must not depend on it (#274).
    with pytest.raises(probe.FanOut) as refused:
        probe.choose(_fan_out_requests(order), _TEMPLATE)
    assert refused.value.note == (
        "This result combines 4 requests to one endpoint family "
        f"({_PROVINCES}{{}}, such as 9, 10, 48, ...), so a script cannot say which one to "
        "repeat. Call the tool again with an argument that selects one of them, then "
        "reproduce that call."
    )
    assert len(refused.value.requests) == 4
    # A result with no URL of its own is refused the same way.
    with pytest.raises(probe.FanOut):
        probe.choose(_fan_out_requests(order))
    # A result that names one province's page replays that page, in any order.
    chosen, pages = probe.choose(_fan_out_requests(order), _PROVINCES + "48")
    assert chosen is not None and chosen.url == _PROVINCES + "48" and pages == 1


def test_choose_still_replays_what_is_not_a_fan_out():
    # One province asked for: one request to the family, so nothing is ambiguous.
    chosen, pages = probe.choose(_fan_out_requests(("48",)), _TEMPLATE)
    assert chosen is not None and chosen.url == _PROVINCES + "48" and pages == 1
    # Lookups that come before the data request are not the data request.
    lookups = [
        RecordedRequest("GET", "https://x.ca/ids/1", b"", "", status=200),
        RecordedRequest("GET", "https://x.ca/ids/2", b"", "", status=200),
        RecordedRequest("GET", "https://x.ca/data?offset=0", b"", "", status=200),
    ]
    chosen, _ = probe.choose(lookups)
    assert chosen is not None and chosen.url.endswith("data?offset=0")
    # Metadata and data endpoints differ in words, not in ids.
    meta = [
        RecordedRequest("GET", "https://x.ca/collections/a1/queryables", b"", "", status=200),
        RecordedRequest("GET", "https://x.ca/collections/a1/items", b"", "", status=200),
    ]
    chosen, _ = probe.choose(meta)
    assert chosen is not None and chosen.url.endswith("/items")
    # Paging is one path with new offsets (the first test above): still the first page.
    paged = [
        RecordedRequest("GET", "https://x.ca/rows/7?offset=0", b"", "", status=200),
        RecordedRequest("GET", "https://x.ca/rows/7?offset=500", b"", "", status=200),
    ]
    chosen, pages = probe.choose(paged)
    assert chosen is not None and chosen.url.endswith("offset=0") and pages == 2


async def test_a_gather_that_finishes_out_of_order_is_refused_every_time(httpx_mock):
    ids = ("47", "48", "59")
    reply_after: dict[str, float] = {}
    finished: list[str] = []

    async def reply(request: httpx.Request) -> httpx.Response:
        province = request.url.path.rsplit("/", 1)[-1]
        await asyncio.sleep(reply_after[province])
        finished.append(province)
        return httpx.Response(200, json={"province": province})

    httpx_mock.add_callback(reply, url=re.compile(re.escape(_PROVINCES) + r"\d+"), is_reusable=True)
    starts: set[tuple[str, ...]] = set()
    notes: set[str] = set()
    # Each province's rank is when it starts; the one that starts first replies last, so
    # the requests finish in the reverse of the order they were recorded in.
    for ranks in [(0, 1, 2), (2, 1, 0), (1, 2, 0)]:
        reply_after.update({p: 0.3 - 0.1 * rank for p, rank in zip(ids, ranks, strict=True)})
        finished.clear()

        async def one(province: str, rank: int):
            await asyncio.sleep(0.05 * rank)
            return await api_get(_PROVINCES + province)

        with recording() as requests:
            await asyncio.gather(*(one(p, r) for p, r in zip(ids, ranks, strict=True)))
        started = tuple(r.url.rsplit("/", 1)[-1] for r in requests)
        starts.add(started)
        assert finished == list(reversed(started))
        with pytest.raises(probe.FanOut) as refused:
            probe.choose(requests, _TEMPLATE)
        notes.add(refused.value.note)
    # Three different recorded orders, one refusal.
    assert len(starts) == 3 and len(notes) == 1


async def test_reproduce_code_says_a_fan_out_has_no_single_request(monkeypatch):
    requests = _fan_out_requests(("47", "48", "59"))
    result = {"provenance": {"url": _TEMPLATE}}

    async def run_tool(tool, args, lang="en"):
        return result, requests

    monkeypatch.setattr(client, "_run_tool", run_tool)
    # No httpx_mock here: replaying a request would fail the test, and none is made.
    refused = await client.reproduce("fan_out_tool", {})
    assert refused.scripts == [] and refused.method == "none" and refused.source_url == _TEMPLATE
    assert len(refused.notes) == 1 and "combines 3 requests" in refused.notes[0]
    french = await client.reproduce("fan_out_tool", {}, lang="fr")
    assert "combine 3 requêtes vers une même famille" in french.notes[0]
    assert "reproduisez cet appel" in french.notes[0]


def test_unsent_arguments_are_the_ones_applied_locally():
    request = RecordedRequest("GET", "https://x.ca/items?station=3031093&f=json", b"", "")
    unsent = probe.unsent_arguments(
        {"station": "3031093", "query": "rain", "limit": 5, "lang": "en"}, request
    )
    assert unsent == ["query='rain'"]


async def test_probe_classifies_responses(httpx_mock):
    httpx_mock.add_response(url="https://x.ca/rows", json={"data": [{"a": 1}, {"a": 2}]})
    spec = await probe.spec_from_request(RecordedRequest("GET", "https://x.ca/rows", b"", ""), 1)
    assert spec.kind == "json" and spec.records_path == ["data"]

    httpx_mock.add_response(
        url="https://x.ca/quakes",
        text="#EventID|Time\n1|2026\n",
        headers={"content-type": "text/plain"},
    )
    spec = await probe.spec_from_request(RecordedRequest("GET", "https://x.ca/quakes", b"", ""), 1)
    assert spec.kind == "csv" and spec.delimiter == "|" and spec.header_prefix == "#"

    httpx_mock.add_response(
        url="https://x.ca/page",
        text="<html><table><tr><td>1</td></tr></table><table><tr></tr><tr></tr></table></html>",
        headers={"content-type": "text/html"},
    )
    spec = await probe.spec_from_request(RecordedRequest("GET", "https://x.ca/page", b"", ""), 1)
    assert spec.kind == "html_table" and spec.html_table_index == 1

    httpx_mock.add_response(
        url="https://x.ca/feed",
        text='<?xml version="1.0"?><rss><channel><item><title>a</title></item></channel></rss>',
        headers={"content-type": "application/xml"},
    )
    spec = await probe.spec_from_request(RecordedRequest("GET", "https://x.ca/feed", b"", ""), 1)
    assert spec.kind == "feed"


async def test_probe_refuses_browser_session_forms():
    request = RecordedRequest(
        "POST",
        "https://x.ca/form",
        b"__VIEWSTATE=abc&q=1",
        "application/x-www-form-urlencoded",
        status=200,
    )
    spec = await probe.spec_from_request(request, 1)
    assert spec.kind == "none" and "browser session" in spec.notes[0]


async def test_probe_replays_post_json(httpx_mock):
    httpx_mock.add_response(url="https://x.ca/srch", method="POST", json={"docs": [{"id": 1}]})
    request = RecordedRequest(
        "POST", "https://x.ca/srch", json.dumps({"q": "maple"}).encode(), "application/json"
    )
    spec = await probe.spec_from_request(request, 1)
    assert spec.post_json == {"q": "maple"} and spec.records_path == ["docs"]
    assert json.loads(httpx_mock.get_requests()[0].content) == {"q": "maple"}


# Recorder -------------------------------------------------------------------------------


async def test_recording_captures_requests_and_bypasses_the_cache(httpx_mock):
    httpx_mock.add_response(url="https://x.ca/api?a=1", json={"ok": True}, is_reusable=True)

    async def fetch():
        return await api_get("https://x.ca/api", params={"a": 1})

    await cached_fetch("k", 60, fetch)  # warm the cache
    with recording() as requests:
        await cached_fetch("k", 60, fetch)
    assert [r.url for r in requests] == ["https://x.ca/api?a=1"]
    assert requests[0].status == 200 and "json" in requests[0].response_type
    with recording() as none_outside:
        pass
    assert none_outside == []


# PHAC Health Infobase ------------------------------------------------------------------


def _phac_table(dataset, lang: str):
    """A small table shaped like the catalogue entry's file (no network)."""
    from maplestats_mcp.modules.phac_infobase.client import Table

    french = lang == "fr" and dataset.url_fr is not None
    date_column = dataset.date_columns[-1 if french else 0] if dataset.date_columns else None
    geo_column = dataset.geo_columns[-1 if french else 0] if dataset.geo_columns else None
    columns = [c for c in (date_column, geo_column) if c] + [
        "Source",
        "Valeur" if french else "Value",
    ]
    values = [
        (
            "2024 T1" if french else "2024 Q1",
            "Terre-Neuve et Labrador",
            "Visites au service d’urgence",
            "Mas.",
        ),
        ("2024 T2" if french else "2024 Q2", "Ontario", "Visites au service d’urgence", "12,5"),
        ("2025 T1" if french else "2025 Q1", "Canada", "Mortalité", "3,4"),
    ]
    rows = [
        dict(zip(columns, (v for v, keep in zip(row, (date_column, geo_column, 1, 1)) if keep)))
        for row in values
    ]
    if dataset.kind == "api":
        encoding = "json"
    elif french:
        encoding = dataset.encoding_fr or "cp1252"
    else:
        encoding = dataset.encoding_en or "utf-8-sig"
    return Table(columns, rows, encoding, "Tue, 22 Sep 2026 13:25:27 GMT")


@pytest.fixture
def phac_files(monkeypatch):
    from maplestats_mcp.modules.phac_infobase import client as phac_client

    async def fake_load(dataset, lang):
        url, _, _, file_lang = phac_client._source(dataset, lang)
        return _phac_table(dataset, lang), False, url, file_lang

    monkeypatch.setattr(phac_client, "load", fake_load)


def _stata_python_lines_compile(code: str) -> None:
    # Stata 18 compiles a python: block one physical line at a time.
    block = code.split("\npython:\n", 1)[1].split("\nend\n", 1)[0]
    for line in block.splitlines():
        compile(line, "<stata-python>", "exec")


async def test_phac_query_repeats_every_step_in_every_language(phac_files):
    result = await client.reproduce(
        "phac_infobase_query",
        {
            "dataset_id": "opioid_stimulant_harms",
            "lang": "fr",
            "filters": {"source": "Visites au service d'urgence"},
            "geography": "NL",
            "start": "2024 T1",
            "end": "2025 T2",
            "columns": ["Année_Trimestre", "valeur"],
            "limit": 5,
        },
    )
    code = _by_language(result)
    assert set(code) == {"r", "python", "stata", "julia"}
    assert result.source_url.endswith("/SanteInfobase-DonneesMefaitsSubstances.zip")
    py, r, jl, do = code["python"], code["r"], code["julia"], code["stata"]
    # Provenance header: dataset id and the query.
    for text in code.values():
        assert "Dataset: opioid_stimulant_harms" in text
        assert '"geography": "NL"' in text and '"start": "2024 T1"' in text
    # ZIP member, matched ignoring accents (the French name has them).
    assert "fold('DonneesMefaitsSubstances.csv') in fold(name)" in py
    assert "unz(" in r and 'fixed("donneesmefaitssubstances.csv")' in r
    assert "ZipReader(" in jl and "zip_readentry(archive, member)" in jl
    # Encoding the tool used (Windows-1252 for this file).
    assert ".decode('cp1252')" in py
    assert 'locale(encoding = "WINDOWS-1252")' in r
    assert 'decode(bytes, "WINDOWS-1252")' in jl and "using StringEncodings" in jl
    # Filters: exact values compared as the tool folds them; the typed
    # apostrophe matches the typographic one in the file.
    assert 'map_elements(fold, return_dtype=pl.Utf8) == "visites au service d\'urgence"' in py
    assert 'fold(.data[["Source"]]) == "visites au service d\'urgence"' in r
    assert 'fold(row["Source"]) == "visites au service d\'urgence"' in jl
    # Geography: PRUID and names from constants.PROVINCES, compared by place().
    assert "'10'" in py and "'nl'" in py and "'terreneuveetlabrador'" in py
    assert 'place(.data[["R\\u00e9gion"]]) %in% c(' in r
    assert 'place(row["Région"]) in [' in jl
    # Quarter bounds, French "Tn": 2024 T1 starts 2024-01-01, 2025 T2 ends 2025-06-30. A row
    # is kept when the first day of its span is inside them.
    assert 'pl.col("_first") >= date(2024, 1, 1)' in py
    assert 'pl.col("_first") <= date(2025, 6, 30)' in py
    assert '.first >= as.Date("2024-01-01")' in r and '.first <= as.Date("2025-06-30")' in r
    assert 'row["_first"] >= Date(2024, 1, 1)' in jl
    assert 'row["_first"] <= Date(2025, 6, 30)' in jl
    # The row's date column, with its school-year flag, in each language.
    assert "DATE_COLUMNS = [('Année_Trimestre', False)]" in py
    assert 'parse_span(.data[["Ann\\u00e9e_Trimestre"]], FALSE)' in r
    assert 'date_columns = [("Année_Trimestre", false)]' in jl
    # The most recent rows by first day, oldest first, then the chosen columns.
    assert 'pl.col("_first").fill_null(date.min), maintain_order=True).tail(5)' in py
    assert "slice_tail(n = 5)" in r and "last(data, 5)" in jl
    assert "data.select(['Année_Trimestre', 'Valeur'])" in py
    assert 'select(all_of(c("Ann\\u00e9e_Trimestre", "Valeur")))' in r
    # Markers left as published, listed with their meaning.
    assert "Mas." in py and "masqué pour protéger la confidentialité" in py
    assert "Mas." in do and "(1 cell)" in do
    # Stata runs the same Python steps in its built-in Python.
    assert "python:" in do and "map_elements(place" in do
    _stata_python_lines_compile(do)
    ast.parse(py)
    assert any(re.search(r"returned \d+ of \d+ matching rows", note) for note in result.notes)


async def test_phac_decimal_comma_code_page_850_and_api_route(phac_files):
    ccdi = _by_language(
        await client.reproduce(
            "phac_infobase_query", {"dataset_id": "ccdi_indicators_2018", "lang": "fr"}
        )
    )
    # Decimal commas: numbers are converted only after the tool's steps.
    assert "str.replace_all(',', '.')" in ccdi["python"]
    assert 'str_replace(na_if(x, ""), ",", ".")' in ccdi["r"]
    assert '"," => "."' in ccdi["julia"]
    assert "decimal commas" in ccdi["python"]
    # No date column: the first rows, as the tool keeps them.
    assert "data.head(100)" in ccdi["python"] and "slice_head(n = 100)" in ccdi["r"]

    anomalies = _by_language(
        await client.reproduce(
            "phac_infobase_query",
            {"dataset_id": "congenital_anomalies", "lang": "fr", "start": "2005", "end": "2005"},
        )
    )
    assert ".decode('cp850')" in anomalies["python"]  # the catalogue's encoding_fr
    assert 'locale(encoding = "CP850")' in anomalies["r"]
    assert 'decode(bytes, "CP850")' in anomalies["julia"]
    assert "date(2005, 12, 31)" in anomalies["python"]

    cnisp = await client.reproduce(
        "phac_infobase_query",
        {"dataset_id": "cnisp_vri_incidence", "filters": {"Source": "mortalité"}, "limit": 3},
    )
    code = _by_language(cnisp)
    assert cnisp.source_url == "https://health-infobase.canada.ca/api/cnisp-vri/table/vri_rates"
    assert "json.loads(raw_path.read_text" in code["python"]
    assert "fromJSON(" in code["r"] and "JSON3.read(" in code["julia"]
    assert "vri_rates.json" in code["python"]
    _stata_python_lines_compile(code["stata"])


async def test_phac_describe_and_list(phac_files):
    described = _by_language(
        await client.reproduce("phac_infobase_describe_dataset", {"dataset_id": "wastewater_daily"})
    )
    assert "summarizes the whole file" in described["python"]
    assert "data.filter(" not in described["python"]
    assert ".decode('utf-8-sig')" in described["python"]
    listing = await client.reproduce(
        "phac_infobase_list_datasets", {"topic": "wastewater"}, "python"
    )
    assert listing.scripts == [] and listing.method == "none"
    assert any("wastewater_daily: https://" in note for note in listing.notes)


async def test_phac_invalid_arguments_raise_like_the_tool(phac_files):
    with pytest.raises(InvalidInput):
        await client.reproduce(
            "phac_infobase_query", {"dataset_id": "wastewater_daily", "filters": {"nope": "x"}}
        )
    with pytest.raises(InvalidInput):
        await client.reproduce(
            "phac_infobase_query", {"dataset_id": "wastewater_daily", "start": "last week"}
        )


def test_phac_python_helpers_match_the_client():
    from maplestats_mcp.modules.phac_infobase import client as phac_client
    from maplestats_mcp.modules.reproduce import phac_infobase

    helpers = phac_infobase._py_helpers(fold=True, periods=True)
    namespace: dict = {}
    # The generated helpers are this repository's own code, run to compare them.
    exec("import re\nimport unicodedata\nfrom datetime import date\n" + helpers, namespace)  # noqa: S102
    # Both readings of a school-year column (school=True) and of any other column.
    for value in _PERIODS:
        for school in (False, True):
            assert namespace["parse_span"](value, school) == phac_client.parse_span(
                value, school
            ), (
                value,
                school,
            )
    texts = [
        "Visites au service d’urgence",
        "  Île-du-Prince-Édouard ",
        "T.N.-O.",
        "Terre-Neuve et Labrador",
    ]
    for text in texts:
        assert namespace["fold"](text) == phac_client._fold(text)
        assert namespace["place"](text) == phac_client._place(text)


async def test_every_phac_catalogue_entry_gets_scripts(phac_files):
    from maplestats_mcp.modules.phac_infobase.catalogue import DATASETS

    for dataset in DATASETS:
        for lang in ("en", "fr") if dataset.url_fr else ("en",):
            args: dict = {"dataset_id": dataset.id, "lang": lang, "limit": 2}
            if dataset.geo_columns:
                args["geography"] = "ON"
            if dataset.date_columns:
                args["start"] = "2024"
            for tool, arguments in (
                ("phac_infobase_query", args),
                ("phac_infobase_describe_dataset", {"dataset_id": dataset.id, "lang": lang}),
            ):
                result = await client.reproduce(tool, arguments)
                code = _by_language(result)
                assert set(code) == {"r", "python", "stata", "julia"}, (dataset.id, lang)
                ast.parse(code["python"])
                _stata_python_lines_compile(code["stata"])


async def test_phac_limit_zero_raises_like_the_tool(phac_files):
    # The tool rejects limit=0; the builder must not quietly use the default.
    for limit in (0, -5):
        with pytest.raises(InvalidInput):
            await client.reproduce(
                "phac_infobase_query", {"dataset_id": "wastewater_daily", "limit": limit}
            )
    # A missing limit is the tool's default.
    code = _by_language(
        await client.reproduce("phac_infobase_query", {"dataset_id": "wastewater_daily"})
    )
    assert ".tail(100)" in code["python"]


async def test_phac_julia_matches_zip_member_names_as_the_tool_does(phac_files):
    code = _by_language(
        await client.reproduce(
            "phac_infobase_query", {"dataset_id": "opioid_stimulant_harms", "lang": "fr"}
        )
    )
    jl = code["julia"]
    # Names decoded as Python's zipfile decodes them (UTF-8 flag, else code page
    # 437), then folded: dropping non-ASCII letters turned DonnéesMéfaits into
    # "donnesmfaits", which never held the folded member name.
    assert "zip_general_purpose_bit_flag(archive, i) & 0x0800 != 0" in jl
    assert 'decode(Vector{UInt8}(codeunits(zip_name(archive, i))), "CP437")' in jl
    assert 'occursin("donneesmefaitssubstances.csv", fold(member_names[i]))' in jl
    assert "ascii_name" not in jl
    assert "using StringEncodings" in jl


async def test_phac_repeated_column_is_selected_once(phac_files):
    code = _by_language(
        await client.reproduce(
            "phac_infobase_query",
            {"dataset_id": "wastewater_daily", "columns": ["Value", "VALUE", "Source"]},
        )
    )
    assert "data.select(['Value', 'Source'])" in code["python"]
    assert 'select(all_of(c("Value", "Source")))' in code["r"]
    assert 'select!(data, ["Value", "Source"])' in code["julia"]


# Cleaning and injection safety ----------------------------------------------------------


class _FakeFrame:
    """Just enough of a polars DataFrame to run the generic Python cleaning."""

    def __init__(self, columns):
        self.columns = list(columns)

    def rename(self, mapping):
        return _FakeFrame([mapping.get(c, c) for c in self.columns])

    def with_columns(self, *args):
        return self


def test_python_cleaning_numbers_names_that_clean_alike():
    from unittest.mock import MagicMock

    from maplestats_mcp.modules.reproduce import cleaning

    # The naming half of the step; the number half needs a real polars frame.
    naming = cleaning.GENERIC["python"].body.split("# Numbers stored as text")[0]
    code = "import re\nimport unicodedata\n" + naming
    columns = [
        "Indicator",
        "x",
        "indicator",
        "INDICATOR",
        "indicator_2",
        "Été",
        "refNumber",
        "# of cases",
        "% change",
        "Owner's share",
        "2021 value",
        "#",
        "Owner’s",
    ]
    namespace = {"data": _FakeFrame(columns), "pl": MagicMock()}
    exec(code, namespace)  # noqa: S102 - this repository's own generated code
    # The names janitor::make_clean_names gives (checked with janitor 2.2.1;
    # the last six on 2026-10-03).
    assert namespace["data"].columns == [
        "indicator",
        "x",
        "indicator_2",
        "indicator_3",
        "indicator_2_2",
        "ete",
        "ref_number",
        "number_of_cases",
        "percent_change",
        "owners_share",
        "x2021_value",
        "number",
        "owner_s",
    ]


def test_stata_cleaning_numbers_names_instead_of_rename_lower():
    from maplestats_mcp.modules.reproduce import cleaning

    body = cleaning.GENERIC["stata"].body
    assert "\nrename *, lower\n" not in body
    assert "local dups : list dups names" in body
    assert "rename (`old_names') (`new_names')" in body


_STATA_ACTIVE = re.compile(r"\$|`|/\*|\*/|(?<!:)//")
_PAYLOAD = "zq $HOME `x' /* a */ b // c https://ok"


def _stata_block_strings(do: str) -> list[str]:
    """Every string literal's value in a Stata script's python: block."""
    import io
    import tokenize

    block = do.split("\npython:\n", 1)[1].split("\nend\n", 1)[0]
    values: list[str] = []

    def collect(code: str) -> None:
        for token in tokenize.generate_tokens(io.StringIO(code).readline):
            if token.type == tokenize.STRING:
                value = ast.literal_eval(token.string)
                if isinstance(value, str):
                    values.append(value)
                    if token.line.lstrip().startswith("exec("):
                        collect(value)

    for line in block.splitlines():
        compile(line, "<stata-python>", "exec")
        collect(line)
    return values


def _assert_stata_inert(do: str, marker: str = "zq") -> None:
    for line in do.splitlines():
        if marker in line:
            # The header's own "`data`" is fixed text, not user input.
            text = line.removesuffix("; the prepared table as `data`")
            assert not _STATA_ACTIVE.search(text), line
    assert not any(line.lstrip().startswith("shell") for line in do.splitlines())


def test_stata_python_block_escapes_user_text_but_decodes_to_it():
    spec = Spec(
        kind="csv",
        url="https://example.ca/data/file.csv",
        file_name="file.csv",
        method="m",
        title=f"Title {_PAYLOAD}\nshell touch pwned",
        filters=[
            Filter("contains", ["Name"], _PAYLOAD),
            Filter("is", ["Other"], "zq\nshell touch pwned"),
        ],
    )
    do, _ = RENDERERS["stata"](spec, "tool")
    _assert_stata_inert(do)
    strings = _stata_block_strings(do)
    assert _PAYLOAD.lower() in strings and "zq\nshell touch pwned" in strings
    # Without any of those characters the block is as before.
    from maplestats_mcp.modules.reproduce.render import _stata_literals

    plain = "x = 'abc'\nurl = 'https://example.ca/a?b=1'\ny = 7 // 2\n"
    assert _stata_literals(plain) == plain


def test_stata_python_block_keeps_spaces_inside_brackets_in_strings():
    # Joining a statement's lines tidies "( a, )" to "(a)" in code, but it used
    # to reach inside literals too, so Stata filtered on another value.
    values = ["Canada ( excluding territories )", "x [ y ], )", "{ z }"]
    spec = Spec(
        kind="xlsx",
        url="https://example.ca/data/file.xlsx",
        file_name="file.xlsx",
        method="m",
        sheet="Table ( 1 )",
        filters=[Filter("is", ["Geography"], values[0]), Filter("contains", ["Name"], values[1])],
        prepare={"python": Code([], f"label = f'{values[2]} {{ len( values ) }}'\n")},
    )
    do, _ = RENDERERS["stata"](spec, "tool")
    strings = _stata_block_strings(do)
    assert values[0].lower() in strings and values[1].lower() in strings
    assert "Table ( 1 )" in strings
    assert "label = f'{ z } { len( values ) }'" in do
    # Code outside literals is still tidied as before.
    from maplestats_mcp.modules.reproduce.render import stata_statements

    assert stata_statements("f(\n    'a ( b )',\n    [ 1, 2 ],\n)\n") == "f('a ( b )', [1, 2])\n"


def _filtered_to_nothing() -> Spec:
    return Spec(
        kind="csv",
        url="https://example.ca/data/file.csv",
        file_name="file.csv",
        method="m",
        filters=[Filter("is", ["Name"], "nobody")],
    )


def test_stata_checks_rows_before_filters_not_after():
    # A filter may leave no rows, and the tool then returns an empty table: the
    # do-file used to assert _N > 0 after the Python block had filtered.
    do, _ = RENDERERS["stata"](_filtered_to_nothing(), "tool")
    assert "assert _N" not in do
    block = do.split("\npython:\n", 1)[1].split("\nend\n", 1)[0].splitlines()
    check = block.index(
        'assert data.height > 0, "https://example.ca/data/file.csv returned no rows"'
    )
    assert check - 1 == next(
        i for i, line in enumerate(block) if line.startswith("data = pl.read_csv")
    )
    assert check + 1 == next(
        i for i, line in enumerate(block) if line.startswith("data = data.filter")
    )
    # The Python script checks at the same point.
    python, _ = RENDERERS["python"](_filtered_to_nothing(), "tool")
    assert python.index("assert data.height > 0") < python.index("data = data.filter(")
    # Without filters or the tool's steps the do-file keeps its own check.
    plain = Spec(kind="json", url="https://example.ca/a.json", file_name="a.json", method="m")
    do, _ = RENDERERS["stata"](plain, "tool")
    assert "\nassert _N > 0\n" in do and "assert data.height" not in do


def test_stata_block_runs_to_the_end_when_filters_remove_every_row(
    httpx_mock, tmp_path, monkeypatch
):
    pl = pytest.importorskip("polars")
    monkeypatch.chdir(tmp_path)
    httpx_mock.add_response(url="https://example.ca/data/file.csv", text="Name,Value\nAda,1\n")
    do, _ = RENDERERS["stata"](_filtered_to_nothing(), "tool")
    block = do.split("\npython:\n", 1)[1].split("\nend\n", 1)[0]
    namespace: dict[str, object] = {}
    for line in block.splitlines():  # Stata compiles the block one line at a time
        exec(compile(line, "<stata-python>", "exec"), namespace)  # noqa: S102
    written = pl.read_csv(tmp_path / "data/raw/file_prepared.csv")
    assert written.columns == ["Name", "Value"] and written.height == 0
    # Nothing after the block asserts on the (empty) imported table.
    after = do.split("\nend\n", 1)[1]
    assert "assert" not in after


async def test_argument_ids_cannot_leave_their_string_or_comment():
    evil = 'abcd-1234.csv"\nimport os; os.system("echo zq PWNED")\nx = ("$(exit(3))'
    code = _by_language(
        await client.reproduce(
            "socrata_query_dataset_rows", {"portal": "calgary", "dataset_id": evil}
        )
    )
    for language, text in code.items():
        for line in text.splitlines():
            assert not line.startswith(("import os", "x = (")), (language, line)
    ast.parse(code["python"])
    assert "abcd-1234.csv%22%0Aimport%20os%3B" not in code["python"]  # ";" is URL-safe
    assert "abcd-1234.csv%22%0Aimport%20os;%20os.system" in code["python"]
    julia_code = [line for line in code["julia"].splitlines() if not line.startswith("#")]
    assert "%24(exit(3))" in code["julia"] and not any("$(exit" in line for line in julia_code)
    assert (
        'raw_path = RAW_DIR / "abcd-1234.csv_import_os_os.system_echo_zq_PWNED_x_exit_3_.csv"'
        in (code["python"])
    )
    _assert_stata_inert(code["stata"])


def test_julia_filters_do_not_interpolate_user_text():
    spec = Spec(
        kind="csv",
        url="https://example.ca/data/file.csv",
        file_name="file.csv",
        method="m",
        filters=[Filter("contains", ["Name"], "$(exit(3))"), Filter("is", ["Other"], "a$b")],
    )
    rendered = RENDERERS["julia"](spec, "tool")
    assert rendered is not None
    jl = rendered[0]
    assert 'occursin("\\$(exit(3))"' in jl and '== "a\\$b"' in jl
    assert "$(exit" not in jl.replace("\\$(exit", "")


async def test_phac_user_text_is_inert_in_stata_and_comments(phac_files, monkeypatch):
    from maplestats_mcp.modules.phac_infobase import client as phac_client
    from maplestats_mcp.modules.phac_infobase.client import Table

    header_with_break = "Note\nshell touch pwned"
    columns = ["Date", "pruid", "Indicator", "indicator", header_with_break]
    rows = [
        dict(zip(columns, ("2024-01-01", "35", "Label", "code", _PAYLOAD.lower()))),
        dict(zip(columns, ("2024-02-01", "24", "Label", "code", "other"))),
    ]

    async def fake_load(dataset, lang):
        url, _, _, file_lang = phac_client._source(dataset, lang)
        return Table(columns, rows, "utf-8", None), False, url, file_lang

    monkeypatch.setattr(phac_client, "load", fake_load)
    result = await client.reproduce(
        "phac_infobase_query",
        {
            "dataset_id": "wastewater_daily",
            "filters": {header_with_break: _PAYLOAD},
            "columns": ["Indicator", header_with_break],
        },
    )
    code = _by_language(result)
    for text in code.values():
        assert not any(line.startswith("shell touch") for line in text.splitlines())
    _assert_stata_inert(code["stata"])
    assert _PAYLOAD.lower() in _stata_block_strings(code["stata"])
    # The exact header wins over one that only folds alike.
    assert "data.select(['Indicator', 'Note\\nshell touch pwned'])" in code["python"]
    assert "- the columns Indicator, Note\\nshell touch pwned." in code["python"]


_PERIODS = [
    "2025-08-30",
    "2025-08-30T10:00",
    "2025-02-30",
    "0000-01-01",
    "20250107",
    "2025-W02-1",
    "2025 Q3",
    "2025 t4",
    "2025-Q1",
    "1799 Q1",
    "2024-10",
    "2024-25",
    "30-08-2025",
    "31-02-2025",
    "2026 (Jan to Mar)",
    "2015-2018",
    "2101",
    "All",
    "",
    "  2023  ",
    # School and fiscal years, month look-alikes and multi-year spans (a school-year column
    # reads 2011-12 and 2011-1 differently from any other column).
    "2011-12",
    "2012-13",
    "2014-15",
    "2011-03",
    "2011-1",
    "2008-9",
    "2099-00",
    "2024-31",
    "2017-2019",
    "2017 to 2019",
    "2017 TO 2019",
    "2017 \u00e0 2019",
    "2017 \u00c0 2019",
    "2017 - 2019",
    "2023/24",
    "2000/99",
    "2099/00",
    "1799/00",
    "2018-2015",
    "1799-1801",
    "2099-2101",
    "2024-W05",
    # An en or em dash between the years, a no-break space, and cells written with digits
    # that are not 0-9 (undated everywhere, never an error in a script).
    "2017–2019",
    "2017 – 2019",
    "2017 — 2019",
    "2017 to 2019",
    "２０２５",
    "2017-２０１９",
    "２０１７-12",
    "2025 Q３",
    "٢٠٢٥",
    # Day-first dates need a year in range, as the other rules do.
    "01-01-0000",
    "01-01-1799",
    "01-01-2101",
    "31-12-2025",
    "1/2/2020",
    # ISO dates at the edges of the calendar.
    "0001-01-01",
    "1000-01-01",
    "9999-12-31",
]


def _span_text(span) -> str:
    return "NA|NA" if span is None else f"{span[0]}|{span[1]}"


@pytest.mark.r_julia
@pytest.mark.parametrize("language", ["r", "julia"])
def test_generated_period_helpers_match_the_client(language, tmp_path):
    """Runs the R or Julia parse_span() where that language is installed (CI's r-julia job),
    for a school-year column and for any other, and compares it with the tool."""
    import shutil
    import subprocess
    from types import SimpleNamespace

    from maplestats_mcp.modules.phac_infobase import client as phac_client
    from maplestats_mcp.modules.reproduce import phac_infobase

    binary = shutil.which("Rscript" if language == "r" else "julia")
    if binary is None:
        pytest.skip(f"{language} is not installed")
    # GitHub's ubuntu runner ships a bare julia with no packages, so the
    # binary alone is not enough: probe the packages the script loads.
    probe = (
        "suppressMessages({library(dplyr); library(stringr); library(jsonlite)})"
        if language == "r"
        else "using Dates, JSON3"
    )
    checked = subprocess.run(
        [binary, "-e", probe], capture_output=True, text=True, timeout=600, check=False
    )
    if checked.returncode != 0:
        pytest.skip(f"{language} packages for this test are not installed")
    plan = SimpleNamespace(needs_fold=False, needs_periods=True)
    values = json.dumps(_PERIODS)
    if language == "r":
        script = (
            "suppressMessages({library(dplyr); library(stringr)})\n"
            + phac_infobase._r_helpers(plan)  # type: ignore[arg-type]
            + f"values <- jsonlite::fromJSON({json.dumps(values)})\n"
            # The year is written with four digits by hand: format() leaves it to the
            # platform's strftime, which gives "1-01-01" for year 1 on Linux and
            # "0001-01-01" on Windows (seen in CI, 2026-11-29).
            + "iso <- function(d) {\n"
            + "  lt <- as.POSIXlt(d)\n"
            + '  text <- sprintf("%04d-%02d-%02d", lt$year + 1900L, lt$mon + 1L, lt$mday)\n'
            + '  ifelse(is.na(d), "NA", text)\n'
            + "}\n"
            + "for (school in c(FALSE, TRUE)) {\n"
            + "  span <- parse_span(values, school)\n"
            + '  cat(paste0(iso(span$first), "|", iso(span$last), "\\n"), sep = "")\n'
            + "}\n"
        )
    else:
        script = (
            "using Dates, JSON3\n"
            + phac_infobase._jl_helpers(plan)  # type: ignore[arg-type]
            + f"values = JSON3.read({phac_infobase._jl_str(values)}, Vector{{String}})\n"
            + "for school in (false, true), v in values\n"
            + "    span = parse_span(v, school)\n"
            + '    println(ismissing(span) ? "NA|NA" : "$(span[1])|$(span[2])")\n'
            + "end\n"
        )
    path = tmp_path / ("periods.R" if language == "r" else "periods.jl")
    path.write_text(script, encoding="utf-8")
    out = subprocess.run(
        [binary, str(path)], capture_output=True, text=True, timeout=600, check=False
    )
    assert out.returncode == 0, out.stderr
    expected = [
        _span_text(phac_client.parse_span(v, school)) for school in (False, True) for v in _PERIODS
    ]
    # Julia loops school over the outer index, R over the outer loop: the same order.
    assert out.stdout.split("\n")[: len(expected)] == expected
    # The spans the issue is about, spelled out: a school year is two calendar years, and
    # 2011-12 is December 2011 in a column that does not say school year.
    assert expected[_PERIODS.index("2011-12")] == "2011-12-01|2011-12-31"
    assert expected[len(_PERIODS) + _PERIODS.index("2011-12")] == "2011-01-01|2012-12-31"
    assert expected[_PERIODS.index("2012-13")] == "2012-01-01|2013-12-31"
    assert expected[_PERIODS.index("2017 to 2019")] == "2017-01-01|2019-12-31"
    assert expected[_PERIODS.index("2017–2019")] == "2017-01-01|2019-12-31"
    assert expected[_PERIODS.index("２０２５")] == "NA|NA"
    assert expected[_PERIODS.index("01-01-0000")] == "NA|NA"


# The date rules end to end: the tool's own rows against the generated steps, per language.
# Each scenario is a trimmed table (dataset, columns, rows) and the calls to compare.

_PHAC_SCHOOL = (
    "csads_trends",
    ["School Year", "Id"],
    [
        ("2014-15", "a"),
        ("2011-12", "b"),
        ("2012-13", "c"),
        ("", "d"),
        ("2012-13", "e"),
        ("2013-14", "f"),
        ("2011-03", "g"),
        ("2017-2019", "h"),
        ("2017 to 2019", "i"),
        ("2023/24", "j"),
        ("2024-W05", "k"),
        ("2025 Q3", "l"),
        ("2024-08-30", "m"),
        ("All", "n"),
    ],
    [
        ({}, "dnbgcefahijkml"),
        # 2011-12 starts in 2011, so 2012 holds only the 2012-13 rows.
        ({"start": "2011", "end": "2011"}, "bg"),
        ({"start": "2012", "end": "2012"}, "ce"),
        ({"start": "2013", "end": "2014"}, "fa"),
        # No period starts between June and December 2013.
        ({"start": "2013-06", "end": "2013-12"}, ""),
        ({"start": "2017-05"}, "jkml"),
        ({"end": "2011-03"}, "bg"),
        # A bound typed YYYY-MM is a month: 2011-12 here is December 2011.
        ({"start": "2011-12"}, "cefahijkml"),
        ({"limit": 3}, "kml"),
    ],
)
_PHAC_TWO_COLUMNS = (
    "health_of_people_in_canada",
    ["SingleYear_TimeFrame", "MultiYear_TimeFrame", "Id"],
    [
        ("2018", "", "a"),
        ("", "2017-2019", "b"),
        ("2019", "2017-2019", "c"),
        ("", "", "d"),
        ("", "2017 to 2019", "e"),
        ("2020", "", "f"),
        ("", "n/a", "g"),
        ("", "2011-12", "h"),
        ("", "2012-13", "i"),
    ],
    [
        ({}, "dghibeacf"),
        # A multi-year-only row is found where its first year is, and only there.
        ({"start": "2017", "end": "2017"}, "be"),
        ({"start": "2018", "end": "2018"}, "a"),
        ({"start": "2019"}, "cf"),
        ({"end": "2017"}, "hibe"),
        ({"limit": 2}, "cf"),
    ],
)
_PHAC_OTHER_COLUMN = (
    "wastewater_daily",
    ["Date", "Id"],
    [("2011-12", "a"), ("2012-13", "b"), ("2011-03", "c"), ("2014-15", "d")],
    [
        ({}, "cabd"),
        ({"start": "2012-01", "end": "2012-12"}, "b"),
        ({"start": "2011-12", "end": "2011-12"}, "a"),
    ],
)
_PHAC_SCENARIOS = [_PHAC_SCHOOL, _PHAC_TWO_COLUMNS, _PHAC_OTHER_COLUMN]


async def _phac_date_cases(monkeypatch):
    """(label, plan, columns, rows, expected ids) for every scenario call, the expected ids
    from the tool itself, plus a describe case per scenario (expected "first to last")."""
    from maplestats_mcp.modules.phac_infobase import client as phac_client
    from maplestats_mcp.modules.phac_infobase.client import Table
    from maplestats_mcp.modules.reproduce import phac_infobase

    tables = {
        dataset_id: (
            Table(columns, [dict(zip(columns, row, strict=True)) for row in rows], "utf-8", None)
        )
        for dataset_id, columns, rows, _ in _PHAC_SCENARIOS
    }

    async def fake_load(dataset, lang):
        url, _, _, file_lang = phac_client._source(dataset, lang)
        return tables[dataset.id], False, url, file_lang

    monkeypatch.setattr(phac_client, "load", fake_load)
    cases = []
    for dataset_id, columns, rows, calls in _PHAC_SCENARIOS:
        for number, (arguments, ids) in enumerate(calls):
            result = await phac_client.query(dataset_id, **arguments)
            expected = [row["Id"] for row in result.rows]
            # The ids written in the scenario are what the rules say, not only what the
            # tool happens to return.
            assert "".join(expected) == ids, (dataset_id, arguments)
            plan = await phac_infobase._plan(
                "phac_infobase_query", {"dataset_id": dataset_id, **arguments}, describe=False
            )
            cases.append((f"{dataset_id}_{number}", plan, columns, rows, expected))
        described = await phac_client.describe_dataset(dataset_id)
        plan = await phac_infobase._plan(
            "phac_infobase_describe_dataset", {"dataset_id": dataset_id}, describe=True
        )
        cases.append(
            (
                f"{dataset_id}_describe",
                plan,
                columns,
                rows,
                f"{described.date_start} to {described.date_end}",
            )
        )
    return cases


async def test_phac_python_steps_follow_the_client_on_school_years_and_spans(monkeypatch):
    import contextlib
    import io

    pl = pytest.importorskip("polars")
    from maplestats_mcp.modules.reproduce import phac_infobase
    from maplestats_mcp.modules.reproduce.render import stata_statements

    imports = "import re\nimport unicodedata\nfrom datetime import date\nimport polars as pl\n"
    for label, plan, columns, rows, expected in await _phac_date_cases(monkeypatch):
        describing = plan.limit is None
        steps = phac_infobase._py_summary(plan) if describing else phac_infobase._py_steps(plan)
        code = imports + phac_infobase._py_helpers(plan.needs_fold, plan.needs_periods) + steps
        # The script as written, and the same code as Stata's python: block runs it.
        for text, rewrite in ((code, False), (stata_statements(code), True)):
            frame = pl.DataFrame(
                {c: [row[i] for row in rows] for i, c in enumerate(columns)},
                schema={c: pl.Utf8 for c in columns},
            )
            namespace: dict = {"data": frame}
            printed = io.StringIO()
            with contextlib.redirect_stdout(printed):
                if rewrite:
                    for line in text.splitlines():
                        exec(line, namespace)  # noqa: S102
                else:
                    exec(text, namespace)  # noqa: S102
            if describing:
                assert f": {expected}" in printed.getvalue(), (label, rewrite)
            else:
                assert namespace["data"]["Id"].to_list() == expected, (label, rewrite)


def _run_program(command: list[str], timeout: int):
    import subprocess

    return subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)


def _phac_table_code(columns, rows, language: str) -> str:
    from maplestats_mcp.modules.reproduce import phac_infobase

    if language == "r":
        cells = ", ".join(
            f"{phac_infobase._r_str(c)} = c({', '.join(phac_infobase._r_str(r[i]) for r in rows)})"
            for i, c in enumerate(columns)
        )
        return f'data <- tibble::as_tibble(list({cells}), .name_repair = "minimal")\n'
    cells = ", ".join(
        f"{phac_infobase._jl_str(c)} => [{', '.join(phac_infobase._jl_str(r[i]) for r in rows)}]"
        for i, c in enumerate(columns)
    )
    return f"data = DataFrame({cells})\n"


@pytest.mark.r_julia
@pytest.mark.parametrize("language", ["r", "julia"])
async def test_phac_r_and_julia_steps_follow_the_client_on_school_years_and_spans(
    language, tmp_path, monkeypatch
):
    """Runs the R or Julia steps reproduce_code writes (helpers and steps, on a trimmed table
    in place of the download) and compares what they keep with the tool's rows."""
    import shutil

    from maplestats_mcp.modules.reproduce import phac_infobase

    binary = shutil.which("Rscript" if language == "r" else "julia")
    if binary is None:
        pytest.skip(f"{language} is not installed")
    probe = (
        "suppressMessages({library(dplyr); library(stringr); library(stringi); library(tibble)})"
        if language == "r"
        else "using DataFrames, Dates, Unicode"
    )
    if _run_program([binary, "-e", probe], 600).returncode != 0:
        pytest.skip(f"{language} packages for this test are not installed")
    cases = await _phac_date_cases(monkeypatch)
    pieces = ["suppressMessages({library(dplyr); library(stringr); library(stringi)})\n"] * (
        language == "r"
    )
    for label, plan, columns, rows, _ in cases:
        describing = plan.limit is None
        table = _phac_table_code(columns, rows, language)
        if language == "r":
            helpers = phac_infobase._r_helpers(plan)
            if describing:
                steps = phac_infobase._r_summary(plan)
                body = f'message("{label}>>")\n{steps}message("<<{label}")\n'
            else:
                steps = phac_infobase._r_steps(plan)
                body = (
                    f'{steps}cat("{label}:", paste(data[["Id"]], collapse = ""), "\n", sep = "")\n'
                )
            pieces.append(f"local({{\n{helpers}\n{table}{body}}})\n")
        else:
            helpers = phac_infobase._jl_helpers(plan)
            if describing:
                steps = phac_infobase._jl_summary(plan)
                body = f'println("{label}>>")\n{steps}println("<<{label}")\n'
            else:
                steps = phac_infobase._jl_steps(plan)
                body = f'{steps}println("{label}:", join(data[!, "Id"], ""))\n'
            # One module per case, named by its label (a valid Julia name).
            pieces.append(
                f"module {label}\nusing DataFrames, Dates, Unicode\n{helpers}\n{table}{body}end\n"
            )
    path = tmp_path / ("steps.R" if language == "r" else "steps.jl")
    path.write_text("".join(pieces), encoding="utf-8")
    run = _run_program([binary, str(path)], 1200)
    assert run.returncode == 0, run.stderr[-3000:]
    # R's message() goes to stderr, everything else here to stdout.
    described = run.stderr if language == "r" else run.stdout
    for label, _, _, _, expected in cases:
        if isinstance(expected, str):
            text = described.split(f"{label}>>")[1].split(f"<<{label}")[0]
            assert f": {expected}" in text, (label, text)
        else:
            assert f"{label}:{''.join(expected)}" in run.stdout.splitlines(), (
                label,
                run.stdout[-1500:],
            )


async def test_missing_field_in_the_response_is_an_upstream_error(monkeypatch):
    from maplestats_mcp.modules.reproduce import client as reproduce_client
    from maplestats_mcp.shared.errors import InvalidInput, UpstreamError

    async def reads_a_response_field(tool, arguments, lang="en"):
        return {"rows": []}["records"]

    monkeypatch.setattr(reproduce_client, "_spec", reads_a_response_field)
    # Even when a caller's argument has the same name, the fault is the response's.
    with pytest.raises(UpstreamError, match="no field 'records'") as raised:
        await reproduce_client.reproduce("any_tool", {"records": 1})
    assert not isinstance(raised.value, InvalidInput)


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("upstream_unavailable", "UpstreamUnavailable"),
        ("not_found", "NotFound"),
        ("invalid_input", "InvalidInput"),
        ("upstream_paused", "CircuitOpen"),
    ],
)
async def test_failed_tool_keeps_its_error_class(monkeypatch, code, expected):
    # An outage of the reproduced tool (open.canada.ca down, 2026-11-07) was raised
    # again as [invalid_input], which tells the caller to change its arguments.
    import fastmcp
    from mcp.types import TextContent

    from maplestats_mcp.shared import breaker, errors

    class FailedResult:
        is_error = True
        content = (TextContent(type="text", text=f"[{code}] Error calling tool 'x': down"),)

    class FakeClient:
        def __init__(self, server):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def call_tool(self, *args, **kwargs):
            return FailedResult()

    monkeypatch.setattr(fastmcp, "Client", FakeClient)
    cls = getattr(errors, expected, None) or getattr(breaker, expected)
    with pytest.raises(cls, match="nothing to reproduce") as raised:
        await client._run_tool("cer_list_datasets", {"query": "keystone"})
    assert type(raised.value) is cls


async def test_missing_argument_is_still_reported(monkeypatch):
    from maplestats_mcp.modules.reproduce import client as reproduce_client
    from maplestats_mcp.shared.errors import InvalidInput

    async def needs_x(tool, arguments, lang="en"):
        return arguments["x"]

    monkeypatch.setattr(reproduce_client, "_spec", needs_x)
    with pytest.raises(InvalidInput, match="missing the argument 'x'"):
        await reproduce_client.reproduce("any_tool", {})
    with pytest.raises(InvalidInput, match="Il manque l'argument 'x'"):
        await reproduce_client.reproduce("any_tool", {}, lang="fr")


def test_json_post_body_that_is_not_json_does_not_fail():
    from maplestats_mcp.modules.reproduce import probe
    from maplestats_mcp.shared.http import RecordedRequest

    request = RecordedRequest("POST", "https://a.example/x", b"a=1&b=2", "application/json")
    assert probe._request_fields(request)["post_form"] == {"a": "1", "b": "2"}


@pytest.mark.parametrize("body", [b'{"a": 1,', b"plain text body"])
async def test_body_neither_json_nor_form_is_not_replayed_without_it(body):
    from maplestats_mcp.modules.reproduce import probe
    from maplestats_mcp.shared.http import RecordedRequest

    request = RecordedRequest("POST", "https://a.example/x", body, "application/json")
    spec = await probe.spec_from_request(request, 1)
    assert spec.kind == "none" and "neither JSON nor form fields" in spec.notes[0]
    assert spec.post_json is None and not spec.post_form


def test_blank_form_values_are_kept():
    from maplestats_mcp.modules.reproduce import probe
    from maplestats_mcp.shared.http import RecordedRequest

    request = RecordedRequest(
        "POST", "https://a.example/x", b"a=&b=2", "application/x-www-form-urlencoded"
    )
    assert probe._request_fields(request)["post_form"] == {"a": "", "b": "2"}


async def test_probe_replay_refuses_a_redirect_to_an_address(httpx_mock):
    import httpx

    from maplestats_mcp.modules.reproduce import probe
    from maplestats_mcp.shared.http import RecordedRequest

    httpx_mock.add_response(
        url="https://data.statcan.gc.ca/x",
        status_code=302,
        headers={"location": "http://169.254.169.254/latest"},
    )
    with pytest.raises(httpx.HTTPError):
        await probe._fetch(RecordedRequest("GET", "https://data.statcan.gc.ca/x", b"", ""))


# 2026-10-16 review fixes ---------------------------------------------------------------

HOSTILE_TOOL = 'wds_"\nshell calc\n*'
PUMF_URL = "https://www150.statcan.gc.ca/n1/pub/45-25-0001/2021001/csv/data.zip"


@pytest.mark.parametrize("language", ["stata", "all"])
async def test_hostile_tool_name_gets_no_script(language):
    # The product-id route skips the tool, so the name went straight into the
    # do-file's `capture log using "logs/<name>.log"` line, closing the string and
    # starting a command of the caller's choosing.
    with pytest.raises(InvalidInput):
        await client.reproduce(HOSTILE_TOOL, {"product_id": 18100004}, language)


async def test_a_name_that_only_starts_like_a_statcan_tool_gets_no_script():
    # Well-formed, but no such tool: the argument-only routes never run the tool,
    # so the server's own registry is what refuses it.
    # (A product_id no longer routes a wds_ or sdmx_ name to the full-table
    # builder: those tools now run, and an unknown one fails as unknown.)
    with pytest.raises(InvalidInput, match="Unknown tool: 'wds_not_a_tool'"):
        await client.reproduce("wds_not_a_tool", {"product_id": 18100004}, "python")
    with pytest.raises(InvalidInput, match="not a tool on this server"):
        await client.reproduce("statcan_pumf_not_a_tool", {"url": PUMF_URL}, "python")


@pytest.mark.parametrize("name", [HOSTILE_TOOL, "wds-x", ""])
def test_builders_refuse_a_name_no_tool_can_have(name):
    from maplestats_mcp.modules.reproduce import builders

    with pytest.raises(InvalidInput):
        builders.builder_for(name, {"product_id": 18100004})
    with pytest.raises(InvalidInput):
        builders.argument_only(name, {"product_id": 18100004})


async def test_every_registered_tool_name_passes_the_builders_name_check():
    from maplestats_mcp.modules.reproduce.builders import _TOOL_NAME
    from maplestats_mcp.server import mcp

    refused = sorted(t.name for t in await mcp._list_tools() if not _TOOL_NAME.fullmatch(t.name))
    assert not refused, refused


def test_stata_log_name_keeps_only_safe_characters():
    spec = Spec(kind="csv", url="https://example.ca/data/file.csv", file_name="f.csv", method="m")
    do, _ = RENDERERS["stata"](spec, HOSTILE_TOOL)
    assert 'capture log using "logs/wds_shellcalc.log", replace\n' in do
    assert not any(line.lstrip().startswith("shell") for line in do.splitlines())
    # Nothing usable left: a fixed name. A long name is cut to 32 characters.
    do, _ = RENDERERS["stata"](spec, '"\n*')
    assert 'capture log using "logs/reproduce.log", replace\n' in do
    do, _ = RENDERERS["stata"](spec, "a" * 40)
    assert f'capture log using "logs/{"a" * 32}.log", replace\n' in do


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example/payload.zip",
        "http://www150.statcan.gc.ca/n1/payload.zip",
        "https://www150.statcan.gc.ca.evil.example/payload.zip",
        "https://www150.statcan.gc.ca@evil.example/payload.zip",
    ],
)
async def test_pumf_script_is_refused_for_a_url_the_tool_refuses(url):
    # reproduce_code returned scripts that download and unzip this url, because the
    # argument-only PUMF builder checked only the ".zip" ending.
    with pytest.raises(InvalidInput, match=r"www150\.statcan\.gc\.ca download link"):
        await client.reproduce("statcan_pumf_list_zip", {"url": url})


async def test_pumf_url_error_follows_the_language():
    with pytest.raises(InvalidInput, match="doit être un lien de téléchargement"):
        await client.reproduce(
            "statcan_pumf_list_zip", {"url": "https://evil.example/payload.zip"}, lang="fr"
        )


async def test_pumf_script_for_a_statcan_zip_still_comes_back():
    result = await client.reproduce("statcan_pumf_list_zip", {"url": PUMF_URL}, "python")
    assert result.method == "exact: the PUMF ZIP" and result.source_url == PUMF_URL
    assert PUMF_URL in result.scripts[0].code


async def test_reproduce_workbook_is_not_run_to_reproduce_it(monkeypatch):
    # Running it writes an .xlsx (into Downloads on a local server) as a side effect.
    async def must_not_run(*args, **kwargs):
        raise AssertionError("reproduce_workbook was run")

    monkeypatch.setattr(client, "_run_tool", must_not_run)
    arguments = {"tool_name": "wds_get_cube_metadata", "arguments": {"product_id": 18100004}}
    with pytest.raises(InvalidInput, match="does not fetch data"):
        await client.reproduce("reproduce_workbook", arguments)


def test_reproduce_code_refuses_every_tool_reproduce_workbook_refuses():
    from maplestats_mcp.modules.reproduce import workbook

    assert set(workbook._NOT_DATA) <= set(client._NOT_DATA)


def test_julia_post_body_is_valid_json_after_one_unquoting():
    spec = Spec(
        kind="json",
        url="https://example.ca/api",
        file_name="api.json",
        method="m",
        post_json={"q": "a$b", "n": [1, 2]},
    )
    rendered = RENDERERS["julia"](spec, "tool")
    assert rendered is not None
    found = re.search(r"input = IOBuffer\((.*)\),", rendered[0])
    assert found is not None
    literal = found.group(1)
    # Julia reads "\$" as "$" (so it never interpolates); the rest is JSON's own escapes.
    body = json.loads(literal.replace("\\$", "$"))
    assert json.loads(body) == spec.post_json
    assert "a\\$b" in literal


# StatCan key indicators: the script keeps the rows the tool keeps -------------


_INDICATORS = {"provenance": {"url": "https://www150.statcan.gc.ca/x/indicators.json"}}


async def _indicators_spec(args):
    from maplestats_mcp.modules.reproduce import builders

    return await builders._statcan_indicators(args, _INDICATORS)


def _in_scripts(frame, text: str) -> bool:
    """Whether the generated Python filter keeps the title, run in polars; the plain
    text test of the Excel and SAS scripts has to agree."""
    from maplestats_mcp.modules.reproduce.render import _py_filter
    from maplestats_mcp.modules.reproduce.spec import WORD_BREAKS

    code = _py_filter(Filter("words", ["title"], [text]))
    kept = frame.filter(eval(code, {"pl": pl})).height == 1
    spaced = frame["title"][0].lower().translate(str.maketrans(dict.fromkeys(WORD_BREAKS, " ")))
    assert (f" {text}" in f" {spaced}") == kept
    return kept


def _keeps(spec: Spec, title: str, geo_code: int) -> bool:
    """What the generated filters keep, evaluated in Python on one feed row."""
    from maplestats_mcp.modules.reproduce.spec import term_groups

    kept = True
    for item in spec.filters:
        if item.op == "words":
            groups = term_groups(item.value)
            frame = pl.DataFrame({"title": [title]})
            kept &= all(any(_in_scripts(frame, t) for t in group) for group in groups)
        else:
            assert (item.op, item.columns) == ("eq", ["geo_code"])
            kept &= geo_code == item.value
    return kept


@pytest.mark.parametrize(
    "args",
    [
        {"query": "unemployment rate Alberta"},
        {"query": "inflation", "geo_code": "AB"},
        {"query": "jobs"},
        {"query": "rent"},
        {"query": "goods"},
        {"query": "consumer prices"},
        {"geo_code": 48},
        {"geo_code": 10},
    ],
)
async def test_indicators_script_keeps_the_rows_the_tool_keeps(args):
    from maplestats_mcp.modules.statcan.indicators import client as indicators

    rows = [
        ("Unemployment rate", 9),
        ("Unemployment rate", 6),
        ("Rate of unemployment, youth", 9),
        ("Consumer Price Index", 9),
        ("Consumer Price Index", 10),
        ("Employment", 0),
        ("Gross domestic product", 9),
        ("Current account balance", 9),
        ("New (rent) price index", 9),
        ("Consumer-goods rental", 9),
    ]
    spec = await _indicators_spec(args)
    # The tool's own resolution of the same arguments (indicators.client).
    query, geo = str(args.get("query") or ""), args.get("geo_code")
    if isinstance(geo, str):
        geo = indicators._geo_from_text(geo)
    elif geo is None:
        found, rest = indicators._geo_in_query(query)
        if found is not None:
            geo, query = found, rest
    geo = 9 if geo == 48 else geo
    terms = indicators._query_terms(query)
    for title, code in rows:
        expected = (not terms or indicators._matches(title, terms)) and geo in (None, code)
        assert _keeps(spec, title, code) == expected, (title, code)


async def test_indicators_script_reads_nested_titles_in_julia_and_m():
    from maplestats_mcp.modules.reproduce.excel import render_excel

    spec = await _indicators_spec({"query": "inflation", "geo_code": "AB"})
    code = _render(spec)
    excel = render_excel(spec, "statcan_indicators_get_indicators")
    assert excel is not None
    code["excel"] = excel[0]
    assert r"contains('(^|[^\\p{L}_])cpi')" in code["python"]
    assert "pl.col('geo_code').cast(pl.Float64, strict=False) == 9" in code["python"]
    ast.parse(code["python"])
    # JSON3 keeps title as an object; R and Python flatten it to title.en.
    assert 'row["title.en"]' not in code["julia"]
    assert 'get(x, "en", missing)' in code["julia"] and 'row["title"]' in code["julia"]
    assert 'Record.Field(_, "title.en")' not in code["excel"]
    assert 'Record.Field(Record.Field(_, "title"), "en")' in code["excel"]
    assert " or Text.Contains(" in code["excel"]
    assert "accent" in " ".join(spec.notes)


def test_blank_terms_filter_renders_no_filter():
    from maplestats_mcp.modules.reproduce.excel import render_excel

    spec = Spec(
        kind="csv",
        url="https://x.ca/f.csv",
        file_name="f.csv",
        method="exact",
        filters=[Filter("terms", ["title"], "   ")],
    )
    code = _render(spec)
    excel = render_excel(spec, "example_tool")
    assert excel is not None
    code["excel"] = excel[0]
    ast.parse(code["python"])
    assert "data.filter(" not in code["python"] and "data.filter(" not in code["stata"]
    assert "filter(" not in code["r"]
    assert "filter(row" not in code["julia"]
    assert "Filtered" not in code["excel"]


async def test_ircc_program_is_one_phrase_across_name_and_program():
    from maplestats_mcp.modules.reproduce import builders

    spec = await builders._ircc_rounds(
        {"program": "Canadian Experience Class"}, {"provenance": {"url": "https://x.ca/r.json"}}
    )
    code = _render(spec)
    assert "contains('canadian experience class', literal=True)" in code["python"]
    assert "contains('canadian', literal=True)" not in code["python"]


@pytest.mark.parametrize("kind", ["zip", "zip_csv", "csv"])
def test_statcan_file_scripts_stop_plainly_at_the_captcha(kind):
    # Since November 2026 StatCan answers some automated downloads with a captcha.
    # A script for a StatCan file that still downloads (a PUMF zip) stops with a
    # plain message if that changes; it never relies on a copy saved by hand.
    from maplestats_mcp.modules.reproduce.spec import Spec

    url = "https://www150.statcan.gc.ca/n1/pub/71m0001x/2021001/2026-10-CSV.zip"
    spec = Spec(kind=kind, url=url, file_name="2026-10-CSV.zip", method="exact: test")
    r, _ = RENDERERS["r"](spec, "statcan_pumf_list_zip")
    python, _ = RENDERERS["python"](spec, "statcan_pumf_list_zip")
    stata, _ = RENDERERS["stata"](spec, "statcan_pumf_list_zip")
    ast.parse(python)
    for code in (r, python, stata):
        assert "a script cannot pass the check" in code
        assert "exists" not in code.split("Read inputs")[-1].split("Check inputs")[0]
    assert 'response.headers.get("cf-mitigated", "").lower() == "challenge"' in python

    other = Spec(kind=kind, url="https://example.invalid/a.zip", file_name="a.zip", method="x")
    assert "captcha" not in RENDERERS["python"](other, "x")[0]
    assert "captcha" not in RENDERERS["r"](other, "x")[0]


@pytest.mark.parametrize(
    ("tool", "arguments", "url"),
    [
        (
            "sdmx_get_data",
            {"product_id": 18100004, "key": "2.2", "last_n_observations": 1},
            "https://www150.statcan.gc.ca/t1/wds/sdmx/",
        ),
    ],
)
async def test_no_script_where_statcan_blocks_scripts(monkeypatch, tool, arguments, url):
    # StatCan blocks its SDMX service for automated clients (November 2026): a script
    # there would fail, so none is written. Full-table files get scripts again since
    # 2026-11-20 (tests/test_reproduce_summary.py): most networks still get them.
    async def run_tool(name, args, lang):
        return {"provenance": {"url": url}}, []

    async def registered(name, lang):
        return None

    monkeypatch.setattr(client, "_run_tool", run_tool)
    monkeypatch.setattr(client, "_require_registered", registered)
    result = await client.reproduce(tool, arguments, language="python")
    assert result.scripts == []
    assert any("No script: Statistics Canada blocks automated access" in n for n in result.notes)
    assert any("wds_get_data_from_vectors" in n for n in result.notes)


def test_scripts_name_themselves_and_never_pose_as_a_browser():
    # The project owner asked (2026-11-18) that no code look like an attempt to get
    # past a publisher's bot check.
    from maplestats_mcp.modules.reproduce.render import SCRIPT_USER_AGENT
    from maplestats_mcp.modules.reproduce.spec import Spec

    spec = Spec(kind="csv", url="https://example.invalid/a.csv", file_name="a.csv", method="x")
    python, _ = RENDERERS["python"](spec, "x")
    assert f'"User-Agent": "{SCRIPT_USER_AGENT}"' in python
    assert "Mozilla" not in python and "MapleStats" in SCRIPT_USER_AGENT


@pytest.mark.parametrize(
    ("tool", "written", "plain"),
    [
        ("wds_get_data_from_vectors", {"vector_ids": "v41690973"}, {"vector_ids": [41690973]}),
        ("wds_get_data_from_vectors", {"vector_ids": 41690973}, {"vector_ids": [41690973]}),
        ("wds_get_data_from_vectors", {"vector_id": "v41690973"}, {"vector_ids": [41690973]}),
        ("boc_get_observations", {"series_names": "FXUSDCAD"}, {"series_names": ["FXUSDCAD"]}),
        ("boc_get_observations", {"series_names": '["FXUSDCAD"]'}, {"series_names": ["FXUSDCAD"]}),
        ("boc_get_observations", {"series": "FXUSDCAD"}, {"series_names": ["FXUSDCAD"]}),
    ],
)
async def test_arguments_are_read_in_the_forms_the_tool_accepts(tool, written, plain):
    # call_tool answers each of these; reproduce_code refused them for their form.
    result = await client.reproduce(tool, written)
    assert _by_language(result) == _by_language(await client.reproduce(tool, plain))
    guessed = not set(written) <= set(plain)
    assert any("was read as" in note for note in result.notes) == guessed


# Defects found by running the scripts, 2026-12-29 -----------------------------------


def test_r_vectors_scale_by_the_scalar_factor_not_cansims_val_norm():
    from maplestats_mcp.modules.reproduce import builders

    code = RENDERERS["r"](builders.vector_spec([2064516], 3), "wds_get_data_from_vectors")[0]
    assert "10^as.numeric(scalar_id)" in code and 'select(-any_of("val_norm"))' in code


def test_python_cleaning_reads_thousands_separators():
    from maplestats_mcp.modules.reproduce import cleaning

    body = cleaning.GENERIC["python"].body
    frame = {"english": ["1,006", "57"], "french": ["12,5", "1\u00a0365"], "codes": ["1,2,3", "4"]}
    namespace = {"pl": pl, "data": pl.DataFrame(frame)}
    exec("import re\nimport unicodedata\n" + body, namespace)  # noqa: S102 - generated here
    assert namespace["data"].to_dict(as_series=False) == {
        "english": [1006, 57],
        "french": [12.5, 1365.0],
        "codes": ["1,2,3", "4"],
    }
    # In a semicolon file "-73,567" is a longitude, not a thousands number.
    namespace["data"] = pl.DataFrame({"longitude": ["-73,567"]})
    exec(cleaning.generic("python", ";").body, namespace)  # noqa: S102 - generated here
    assert namespace["data"]["longitude"].to_list() == ["-73,567"]


def test_opendatasoft_records_are_unwrapped_to_their_fields():
    payload = {"records": [{"links": [], "record": {"id": "a", "fields": {"site": "x"}}}]}
    spec = Spec(
        kind="json", url="https://x.ca/records", file_name="records.json", method="test",
        **probe.find_records(payload),
    )  # fmt: skip
    code = RENDERERS["python"](spec, "opendatasoft_vancouver_query_records")[0]
    assert "row['record']['fields'] for row in payload['records']" in code


def test_totals_are_not_pages_and_an_inclusive_end_date_was_sent():
    url = "https://x.ca/resource/a.json?%24where=d+%3C+%272026-01-01%27&%24limit="
    requests = [
        RecordedRequest("GET", url + "100&%24group=m", b"", "", status=200),
        RecordedRequest("GET", url + "1&%24select=count%28%2A%29", b"", "", status=200),
    ]
    chosen, pages = probe.choose(requests)
    assert chosen is not None and pages == 1 and probe.other_queries(requests, chosen) == 1
    args = {"group_by": "month", "end_date": "2025-12-31"}
    assert probe.unsent_arguments(args, requests) == []


async def test_a_reference_period_range_gets_the_derived_columns():
    result = await client.reproduce(
        "wds_get_data_by_reference_period_range",
        {"vector_ids": [2064516], "start_ref_period": "2026-01", "end_ref_period": "2026-06"},
    )
    code = _by_language(result)
    assert "ymd(ref_per)" in code["r"] and '.alias("ref_date")' in code["python"]


async def test_stata_valet_is_long_like_python():
    result = await client.reproduce("boc_get_observations", {"series_names": ["FXUSDCAD"]})
    assert 'data.unpivot(index="d"' in _by_language(result)["stata"]


async def test_a_windows_1252_csv_is_read_with_that_encoding(httpx_mock):
    url = "https://x.ca/export.csv"
    httpx_mock.add_response(
        url=url, content="annee,loyer\n1990 \u00e0,1\u00a0365\n".encode("cp1252")
    )
    spec = await probe.spec_from_request(RecordedRequest("GET", url, b"", "", status=200), 1)
    assert spec.encoding == "windows-1252"
    assert 'locale(encoding = "windows-1252")' in RENDERERS["r"](spec, "cmhc_get_table_data")[0]


def test_r_column_name_cannot_leave_its_identifier():
    assert _r_column('a`); system("x") #') == '.data[["a`); system(\\"x\\") #"]]'
    assert _r_column("a\\`b") == '.data[["a\\\\`b"]]'


async def test_valet_long_table_is_sorted_by_series_and_date():
    # Valet answers recent=N newest first, so the last row was not the latest.
    result = await client.reproduce(
        "boc_get_observations", {"series_names": ["FXUSDCAD"], "recent": 5}
    )
    code = _by_language(result)
    assert "arrange(series, date)" in code["r"]
    assert '.sort("series", "date")' in code["python"] and "sort series date" in code["stata"]
