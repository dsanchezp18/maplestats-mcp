"""Client behaviour with the upstream mocked at the transport level."""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

import httpx
import pytest
from pytest_httpx import HTTPXMock

from maplestats_mcp.modules.statcan.lode import client, constants, files
from maplestats_mcp.modules.statcan.lode.__tests__.test_pages_geometry import LANDING, PRODUCT
from maplestats_mcp.modules.statcan.lode.__tests__.test_reader import make_geojson
from maplestats_mcp.modules.statcan.lode.schemas import LodeFile
from maplestats_mcp.shared import cache
from maplestats_mcp.shared.errors import CloudflareChallenge, InvalidInput, NotFound, UpstreamError

ZIP_URL = "https://www150.statcan.gc.ca/n1/pub/46-26-0002/2022001/202606.zip"


@pytest.fixture(autouse=True)
def _isolate(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    cache._caches.clear()
    monkeypatch.setenv("MAPLE_LODE_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.delenv("MAPLE_LODE_MAX_DOWNLOAD_MB", raising=False)


def _file(name: str, provinces: list[str] | None = None, label: str = "") -> LodeFile:
    return LodeFile(
        label=label or name,
        url=f"https://www150.statcan.gc.ca/n1/pub/x/{name}",
        filename=name,
        format="zip",
        provinces=provinces or [],
        queryable=True,
    )


def test_parse_dictionary_handles_both_header_styles() -> None:
    odef = "field_name,data_type,description\nunique_id,string,Unique school identifier\n"
    remote = (
        "Field name,Description,Field type\nPruid,Uniquely identifies a province,Geographic code\n"
    )
    first = client.parse_dictionary(odef)[0]
    assert (first.name, first.type, first.description) == (
        "unique_id",
        "string",
        "Unique school identifier",
    )
    second = client.parse_dictionary(remote)[0]
    assert (second.type, second.description) == (
        "Geographic code",
        "Uniquely identifies a province",
    )


async def test_list_databases_reads_landing_and_product_pages(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(url=constants.LANDING_URL["en"], text=LANDING)
    for db in constants.DATABASES:
        if db.key != "odhf":
            httpx_mock.add_response(
                url=db.page_en, text="<p>Release date: June 26, 2026</p>", is_optional=True
            )
    result = await client.list_databases("en")
    odhf = next(d for d in result.databases if d.key == "odhf")
    assert odhf.latest_release == "2026-09-24"
    assert [r.version for r in odhf.releases] == ["Version 2.0", "Version 1.1"]
    assert odhf.licence == constants.OGL
    nar = next(d for d in result.databases if d.key == "nar")
    assert nar.latest_release == "2026-06-26"
    assert not nar.queryable
    assert len(result.databases) == len(constants.DATABASES)


async def test_list_files_with_sizes_from_head(httpx_mock: HTTPXMock) -> None:
    page = constants.BY_KEY["odhf"].page_en
    httpx_mock.add_response(url=page, text=PRODUCT)
    httpx_mock.add_response(
        method="HEAD",
        url="https://www150.statcan.gc.ca/n1/pub/13-26-0001/2020001/zip/odhf_v2_geojson.zip",
        headers={"content-length": "2292416", "last-modified": "Thu, 24 Sep 2026 12:30:41 GMT"},
    )
    result = await client.list_files("odhf")
    assert result.release_date == "2026-09-24"
    assert result.files[0].size_bytes == 2292416
    assert result.files[0].format == "geojson"
    assert result.files[0].queryable
    assert result.max_download_bytes == 300_000_000


# A product page that states its release date but links no ZIP: StatCan moved the files.
NO_ZIP_PAGE = "<p>Release date: June 26, 2026</p>"


MAINTENANCE = (
    "<html><body><h1>Service unavailable</h1>"
    "<p>This site is down for maintenance. Please try again later.</p></body></html>"
)


@pytest.mark.parametrize(
    ("status", "body"),
    [
        (409, NO_ZIP_PAGE),  # get_raw hands 406 and 409 back unraised
        (406, PRODUCT),
        (200, MAINTENANCE),
        (200, ""),
    ],
)
async def test_a_page_that_is_not_the_lode_page_is_an_upstream_error_and_is_not_cached(
    httpx_mock: HTTPXMock, status: int, body: str
) -> None:
    page = constants.BY_KEY["odhf"].page_en
    httpx_mock.add_response(url=page, status_code=status, text=body)
    with pytest.raises(UpstreamError):
        await client.list_files("odhf", sizes=False)
    # Nothing was cached for the day: the next call reads the page again.
    httpx_mock.add_response(url=page, text=PRODUCT)
    result = await client.list_files("odhf", sizes=False)
    assert result.files[0].filename == "odhf_v2_geojson.zip"


async def test_one_database_page_that_is_not_a_lode_page_does_not_fail_the_listing(
    httpx_mock: HTTPXMock,
) -> None:
    # The landing page lists ODHF; the databases it lacks are read from their own pages.
    # One of those pages (here the NAR's) answers a maintenance page: that database is
    # listed without releases and the call says so, instead of failing for all of them.
    httpx_mock.add_response(url=constants.LANDING_URL["en"], text=LANDING)
    nar_page = constants.BY_KEY["nar"].page_en
    httpx_mock.add_response(url=nar_page, text=MAINTENANCE)
    for db in constants.DATABASES:
        if db.key not in ("odhf", "nar"):
            httpx_mock.add_response(
                url=db.page_en, text="<p>Release date: June 26, 2026</p>", is_optional=True
            )
    result = await client.list_databases("en")
    assert len(result.databases) == len(constants.DATABASES)
    nar = next(d for d in result.databases if d.key == "nar")
    assert nar.releases == [] and nar.latest_release is None
    others = [d for d in result.databases if d.key not in ("odhf", "nar")]
    assert others and all(d.latest_release == "2026-06-26" for d in others)
    assert "nar" in (result.provenance.limits or "")
    assert "not a LODE product page" in (result.provenance.limits or "")
    # The refused page was not kept: the next call asks for it again and finds the release.
    httpx_mock.add_response(url=nar_page, text="<p>Release date: July 2, 2026</p>")
    again = await client.list_databases("en")
    assert next(d for d in again.databases if d.key == "nar").latest_release == "2026-07-02"
    assert "not a LODE product page" not in (again.provenance.limits or "")


# A real product page that links no ZIP and writes its release another way, with StatCan's
# own footer: the files moved, but this is not an error or maintenance page.
FRAMED_PAGE = "<h1>The ODHF</h1><p>Released in September 2026.</p><p>Date modified: 2026-09-24</p>"


async def test_a_framed_product_page_without_a_zip_link_is_still_not_found(
    httpx_mock: HTTPXMock,
) -> None:
    httpx_mock.add_response(url=constants.BY_KEY["odhf"].page_en, text=FRAMED_PAGE)
    with pytest.raises(NotFound, match="No ZIP downloads found"):
        await client.list_files("odhf", sizes=False)


async def test_a_framed_database_page_without_a_release_date_is_listed_without_one(
    httpx_mock: HTTPXMock,
) -> None:
    httpx_mock.add_response(url=constants.LANDING_URL["en"], text=LANDING)
    httpx_mock.add_response(url=constants.BY_KEY["nar"].page_en, text=FRAMED_PAGE)
    for db in constants.DATABASES:
        if db.key not in ("odhf", "nar"):
            httpx_mock.add_response(url=db.page_en, text=NO_ZIP_PAGE, is_optional=True)
    result = await client.list_databases("en")
    nar = next(d for d in result.databases if d.key == "nar")
    assert nar.releases == [] and nar.latest_release is None
    # The page is StatCan's, so the call does not say it was refused.
    assert "not a LODE product page" not in (result.provenance.limits or "")


def _zip_bytes(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def _serve_ranges(httpx_mock: HTTPXMock, url: str, blob: bytes) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            return httpx.Response(200, headers={"content-length": str(len(blob))})
        match = re.match(r"bytes=(\d+)-(\d+)", request.headers["range"])
        assert match
        start, end = int(match.group(1)), int(match.group(2))
        part = blob[start : end + 1]
        headers = {"content-range": f"bytes {start}-{start + len(part) - 1}/{len(blob)}"}
        return httpx.Response(206, content=part, headers=headers)

    httpx_mock.add_callback(respond, url=url, is_reusable=True)


async def test_preview_stops_at_the_scan_cap_and_drops_the_cut_line(httpx_mock: HTTPXMock) -> None:
    body = "".join(f"{i:07d},{'x' * 40}\n" for i in range(200_000))
    blob = _zip_bytes({"big.csv": ("id,pad\n" + body).encode()})
    # Stored compressed size is small, so shrink the cap below it.
    _serve_ranges(httpx_mock, ZIP_URL, blob)
    members, _, _ = await client._members(ZIP_URL)
    chunks, read, complete = await files.stream_member(ZIP_URL, members[0], 20_000)
    assert not complete
    assert read == 20_000
    header, rows, _ = files.read_rows(chunks, complete, {}, 10**9)
    assert header == ["id", "pad"]
    assert rows[-1]["pad"] == "x" * 40  # a half-read last line is not returned


async def test_local_member_downloads_once_and_reuses(
    httpx_mock: HTTPXMock, tmp_path: Path
) -> None:
    geojson = make_geojson(tmp_path / "p.geojson")
    url = "https://www150.statcan.gc.ca/n1/pub/13-26-0001/2020001/zip/odhf_v2_geojson.zip"
    httpx_mock.add_response(url=url, content=_zip_bytes({"odhf_v2.geojson": geojson.read_bytes()}))
    path, fresh = await files.local_member(url, "odhf_v2.geojson")
    assert fresh
    assert path.read_bytes() == geojson.read_bytes()
    again, fresh_again = await files.local_member(url, "odhf_v2.geojson")
    assert again == path
    assert not fresh_again


def test_check_url_only_allows_statcan_zips() -> None:
    assert files.check_url(ZIP_URL) == ZIP_URL
    for bad in (
        "http://www150.statcan.gc.ca/a.zip",
        "https://evil.example/a.zip",
        ZIP_URL[:-4] + ".csv",
    ):
        with pytest.raises(InvalidInput):
            files.check_url(bad)


async def test_query_reads_the_new_rows_when_the_zip_is_replaced_at_the_same_url(
    httpx_mock: HTTPXMock,
) -> None:
    # The unpacked copy used to be keyed by URL and member name alone, so a release
    # published under the same link was never read once the first was cached.
    page = constants.BY_KEY["odef"].page_en
    httpx_mock.add_response(
        url=page, text='<a href="2022001/ODEF_v3.0.zip">ODEF</a>', is_reusable=True
    )
    url = "https://www150.statcan.gc.ca/n1/pub/37-26-0001/2022001/ODEF_v3.0.zip"
    served = {"blob": _zip_bytes({"odef.csv": b"name\nold school\n"})}

    def respond(request: httpx.Request) -> httpx.Response:
        blob = served["blob"]
        if request.method == "HEAD":
            return httpx.Response(200, headers={"content-length": str(len(blob))})
        if "range" not in request.headers:
            return httpx.Response(200, content=blob)
        match = re.match(r"bytes=(\d+)-(\d+)", request.headers["range"])
        assert match
        start, end = int(match.group(1)), int(match.group(2))
        part = blob[start : end + 1]
        headers = {"content-range": f"bytes {start}-{start + len(part) - 1}/{len(blob)}"}
        return httpx.Response(206, content=part, headers=headers)

    httpx_mock.add_callback(respond, url=url, is_reusable=True)
    first = await client.query("odef")
    assert [r["name"] for r in first.records] == ["old school"]
    assert first.downloaded

    again = await client.query("odef")
    assert not again.downloaded  # the same archive is read from disk

    served["blob"] = _zip_bytes({"odef.csv": b"name\nnew school\nsecond new school\n"})
    cache._caches.clear()  # the day's cache of the page and the archive listing has run out
    rebuilt = await client.query("odef")
    assert [r["name"] for r in rebuilt.records] == ["new school", "second new school"]
    assert rebuilt.downloaded


async def test_a_challenged_product_page_uses_only_the_stored_zip_addresses(
    httpx_mock: HTTPXMock,
) -> None:
    challenge = {"status_code": 403, "headers": {"cf-mitigated": "challenge"}}
    httpx_mock.add_response(url=constants.BY_KEY["odhf"].page_en, **challenge)
    listed = await client.list_files("odhf", sizes=False)
    assert [f.url for f in listed.files] == [u for u, _ in constants.FALLBACK_FILES["odhf"]]
    assert "bot check" in (listed.provenance.limits or "")
    # A database with no verified address stays blocked rather than guessed at.
    httpx_mock.add_response(url=constants.BY_KEY["odb"].page_en, **challenge)
    with pytest.raises(CloudflareChallenge):
        await client.list_files("odb", sizes=False)
