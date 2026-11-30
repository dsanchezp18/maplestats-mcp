"""Tests over rows cut from the councils' real files (fixtures/, cut 2026-11-28).

The CSV fixtures keep the published bytes: FY2025 NSERC is UTF-8 with a BOM, the
2019 NSERC and 2015 SSHRC files are Windows-1252, the 2023 and 2024 SSHRC files
are UTF-8 without one. The two workbooks hold real CIHR rows under the real
sheet names and headers.

The council servers are mocked as IIS answers them (checked live 2026-11-29: 206 with
Content-Range, an ETag and a Last-Modified on every answer, If-Range honoured). `_Served`
logs every range request and `_Activity` counts the requests in flight per host, so the
tests can say that no two requests to one host ever overlap.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import os
import re
import threading
import time
from collections import Counter
from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest

from maplestats_mcp.modules.research_awards import (
    client,
    constants,
    files,
    records,
    store,
    text,
)
from maplestats_mcp.modules.research_awards.tools import (
    research_awards_list_files,
    research_awards_search,
    research_awards_summarize,
)
from maplestats_mcp.shared import cache
from maplestats_mcp.shared.errors import (
    CloudflareChallenge,
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)
from maplestats_mcp.shared.rate_limiter import TokenBucket, get_limiter

FIXTURES = Path(__file__).parent / "fixtures"
CATALOGUE = json.loads((FIXTURES / "catalogue.json").read_text(encoding="utf-8"))
BLOB = "https://opencanada.blob.core.windows.net/opengovprod/resources/x/file.xlsx?sig=abc"

# Portal resource name -> fixture, per council.
FILES = {
    ("nserc", "2025 Awards"): "nserc_awards_fy2025.csv",
    ("nserc", "2025 Co-Applicants"): "nserc_co_applicants_fy2025.csv",
    ("nserc", "2025 Partners"): "nserc_partners_fy2025.csv",
    ("nserc", "2019 Awards"): "nserc_awards_fy2019.csv",
    ("sshrc", "2024 Payments"): "sshrc_awards_fy2024.csv",
    ("sshrc", "2024 Co-Applicants"): "sshrc_co_applicants_fy2024.csv",
    ("sshrc", "2024 Partners"): "sshrc_partners_fy2024.csv",
    ("sshrc", "2023 Payments"): "sshrc_awards_fy2023.csv",
    ("sshrc", "2015 payments"): "sshrc_awards_fy2015.csv",
    ("sshrc", "1998 Partners"): "sshrc_partners_fy1998.csv",
    ("cihr", "CIHR Investments 2025-26"): "cihr_investments_202526.xlsx",
    ("cihr", "CIHR Investments 2026-27 Q2"): "cihr_investments_202627_q2.xlsx",
}


def _url(council: str, name: str) -> str:
    for resource in CATALOGUE[council]["result"]["resources"]:
        if resource["name"].strip() == name:
            return files.normalize_url(resource["url"])
    raise KeyError(name)


NSERC_HOST = "www.nserc-crsng.gc.ca"
SSHRC_HOST = "sshrc-crsh.canada.ca"


class _Activity:
    """Requests in flight per host, from the moment one is received to the end of its body.

    `order` lists which file each request asked for, in the order the requests came.
    """

    def __init__(self) -> None:
        self.active: Counter[str] = Counter()
        self.peak: Counter[str] = Counter()
        self.order: list[str] = []
        # Two event loops in two threads stand in for two server processes below.
        self._guard = threading.Lock()

    def enter(self, host: str, file: str) -> Callable[[], None]:
        with self._guard:
            self.order.append(file)
            self.active[host] += 1
            self.peak[host] = max(self.peak[host], self.active[host])
        released = False

        def leave() -> None:
            nonlocal released
            with self._guard:
                if not released:
                    released = True
                    self.active[host] -= 1

        return leave


class _Body(httpx.AsyncByteStream):
    """An answer's body in small parts; it can end in a dropped connection or never end."""

    def __init__(
        self,
        parts: list[bytes],
        leave: Callable[[], None],
        *,
        fail=False,
        stall=False,
        delay: float = 0.0,
    ):
        self.parts, self.leave, self.fail, self.stall = parts, leave, fail, stall
        self.delay = delay

    async def __aiter__(self):
        try:
            for part in self.parts:
                # Hands control to the other tasks, so a second request to the host would show.
                await asyncio.sleep(self.delay)
                yield part
            if self.fail:
                raise httpx.ReadError("connection reset by peer")
            if self.stall:
                await asyncio.Event().wait()
        finally:
            self.leave()

    async def aclose(self) -> None:
        self.leave()


class _Served:
    """One council file as IIS serves it: ranges, ETag, Last-Modified, If-Match.

    A ranged request whose If-Match (or If-Unmodified-Since) is not the file's version is
    answered 412, as both hosts do (checked live 2026-11-29). `log` holds (first byte, last
    byte, the guard header) of every request, the one-byte probes included.
    """

    def __init__(
        self,
        body: bytes,
        *,
        etag: str | None = '"v1"',
        modified: str | None = "Mon, 23 Nov 2026 17:09:24 GMT",
    ) -> None:
        self.body, self.etag, self.modified = body, etag, modified
        self.log: list[tuple[int, int, str | None]] = []
        # request's first byte -> bytes sent before the connection drops (once)
        self.drop_after: dict[int, int] = {}
        # every request from this byte on drops after this many bytes
        self.drop_always: tuple[int, int] | None = None
        # the first request from this byte on is answered by a body that never ends
        self.stall_from: int | None = None
        self.status: int | None = None
        self.honour_guard = True
        self.ignore_range = False
        self.content_encoding: str | None = None
        # seconds between the parts of a window's body (to give a second reader time to overlap)
        self.delay = 0.0
        # called with (first byte, last byte) of every request before it is answered
        self.before: Callable[[int, int], None] | None = None

    def register(self, httpx_mock, url: str, activity: _Activity) -> None:
        async def answer(request: httpx.Request) -> httpx.Response:
            leave = activity.enter(request.url.host, request.url.path.rsplit("/", 1)[-1])
            found = re.fullmatch(r"bytes=(\d+)-(\d+)", request.headers["range"])
            assert found, request.headers
            start, end = int(found.group(1)), int(found.group(2))
            guard = request.headers.get("if-match") or request.headers.get("if-unmodified-since")
            self.log.append((start, end, guard))
            if self.before is not None:
                self.before(start, end)
            headers = {"Accept-Ranges": "bytes"}
            if self.etag:
                headers["ETag"] = self.etag
            if self.modified:
                headers["Last-Modified"] = self.modified
            if self.content_encoding:
                headers["Content-Encoding"] = self.content_encoding
            if self.status is not None:
                return httpx.Response(self.status, headers=headers, stream=_Body([b"busy"], leave))
            stale = guard is not None and guard not in (self.etag, self.modified)
            if stale and self.honour_guard:
                return httpx.Response(412, headers=headers, stream=_Body([b""], leave))
            if self.ignore_range:
                headers["Content-Length"] = str(len(self.body))
                return httpx.Response(200, headers=headers, stream=_Body([self.body], leave))
            if start >= len(self.body):
                return httpx.Response(416, headers=headers, stream=_Body([b""], leave))
            end = min(end, len(self.body) - 1)
            piece = self.body[start : end + 1]
            cut = self.drop_after.pop(start, None)
            if cut is None and self.drop_always and start >= self.drop_always[0]:
                cut = self.drop_always[1]
            # A one-byte probe is answered whole: only a window can stall.
            stall = self.stall_from is not None and start >= self.stall_from and end > start
            if stall:
                self.stall_from = None
                piece = piece[:0]
            if cut is not None:
                piece = piece[:cut]
            headers["Content-Range"] = f"bytes {start}-{end}/{len(self.body)}"
            headers["Content-Length"] = str(end - start + 1)
            # A delayed body comes in few parts: a timer tick is 15 ms on Windows.
            step = 300 if self.delay else 64
            parts = [piece[i : i + step] for i in range(0, len(piece), step)]
            body = _Body(parts, leave, fail=cut is not None, stall=stall, delay=self.delay)
            return httpx.Response(206, headers=headers, stream=body)

        httpx_mock.add_callback(answer, url=url, is_reusable=True, is_optional=True)


@pytest.fixture(autouse=True)
def _fresh_reads(monkeypatch, tmp_path):
    """A folder of their own for the files, nothing verified, and no real pause between resumes."""
    monkeypatch.setenv("MAPLE_RESEARCH_AWARDS_CACHE_DIR", str(tmp_path / "research_awards"))
    store.reset()
    monkeypatch.setattr(constants, "RESUME_PAUSE_SECONDS", 0.0)
    monkeypatch.setattr(constants, "LOCK_POLL_SECONDS", 0.005)


@pytest.fixture
def activity() -> _Activity:
    return _Activity()


@pytest.fixture
def served() -> dict[str, _Served]:
    return {}


@pytest.fixture
def portal(httpx_mock, served, activity):
    """The three portal records and every fixture file, each served as the live hosts do."""
    for council, dataset in constants.DATASET_IDS.items():
        httpx_mock.add_response(
            url=f"{constants.CKAN_PACKAGE_SHOW}?id={dataset}",
            json=CATALOGUE[council],
            is_reusable=True,
            is_optional=True,
        )
    for (council, name), fixture in FILES.items():
        body = (FIXTURES / fixture).read_bytes()
        url = _url(council, name)
        if council == "cihr":
            # open.canada.ca answers 302 to a signed blob URL.
            blob = BLOB.replace("file.xlsx", fixture)
            httpx_mock.add_response(
                url=url,
                status_code=302,
                headers={"location": blob},
                is_reusable=True,
                is_optional=True,
            )
            httpx_mock.add_response(url=blob, content=body, is_reusable=True, is_optional=True)
        else:
            served[url] = _Served(body)
            served[url].register(httpx_mock, url, activity)
    return httpx_mock


# The file list -----------------------------------------------------------------------


async def test_catalogue_reads_kinds_years_and_fixes_the_listed_links(portal):
    entries, _ = await files.catalogue()
    by_name = {(e.council, e.name_en): e for e in entries}
    assert by_name[("nserc", "2025 Co-Applicants")].kind == "co_applicants"
    assert by_name[("nserc", "2025 Co-Applicants")].url.endswith("/NSERC_FY2025Co-APP.csv")
    payments = by_name[("sshrc", "2015 payments")]
    # Listed as http on the old host with spaces in the name.
    assert payments.url == (
        "https://sshrc-crsh.canada.ca/opendata/Open%20Data_FY%202015-16_Expenditures_Revised_p.csv"
    )
    assert (payments.kind, payments.fiscal_year) == ("awards", 2015)
    assert by_name[("sshrc", "1998 Partners")].url.endswith("SSHRC_Open_Partner(FY_1998).csv")
    quarterly = by_name[("cihr", "CIHR Investments 2026-27 Q2")]
    assert (quarterly.fiscal_year, quarterly.in_year, quarterly.kind) == (2026, True, "workbook")
    assert by_name[("cihr", "ARCHIVE - CIHR Investments 2000-01 to 2022-23")].kind == "archive"
    assert by_name[("cihr", "Metadata (data dictionary)")].kind == "definitions"
    chosen = files.award_entries(entries)
    assert not chosen[("cihr", 2025)].in_year
    assert ("cihr", None) not in chosen


async def test_list_files_reads_sizes_from_a_one_byte_range_and_names_a_listed_404(portal):
    portal.add_response(
        url="https://www.nserc-crsng.gc.ca/opendata/NSERC_FY1992_CO-APP.csv", status_code=404
    )
    portal.add_response(
        url="https://www.nserc-crsng.gc.ca/opendata/NSERC_FY1992_Expenditures.csv",
        status_code=206,
        content=b"\xef",
        headers={
            "Content-Range": "bytes 0-0/12643446",
            "Last-Modified": "Mon, 14 Nov 2022 18:25:17 GMT",
        },
    )
    result = await client.list_files(council="nserc", fiscal_year=1992)
    by_kind = {f.kind: f for f in result.files}
    assert by_kind["awards"].size_bytes == 12643446
    assert by_kind["awards"].fiscal_year_label == "1992-93"
    assert by_kind["co_applicants"].size_bytes is None
    assert any("404" in note for note in result.notes)
    assert "Open Government Licence - Canada" in (result.provenance.licence or "")


async def test_list_files_in_french_uses_the_portal_s_french_names(portal):
    result = await client.list_files(council="cihr", lang="fr")
    assert "Investissements IRSC 2025-26" in {f.name for f in result.files}
    assert result.files[0].in_year and result.files[0].fiscal_year == 2026
    assert result.fiscal_years == {"cihr": "IRSC 2024-25 à 2026-27"}
    sized = next(f for f in result.files if f.fiscal_year == 2025)
    assert sized.size_bytes == 12049168 and sized.read_by_search


async def test_list_files_unknown_year_is_not_found(portal):
    with pytest.raises(NotFound, match="NSERC 1992-93 to 2025-26"):
        await client.list_files(fiscal_year=1980)


# Reading -----------------------------------------------------------------------------


def _split(body: bytes, size: int, url: str = "https://example.test/f.csv"):
    splitter = records.RecordSplitter(url)
    found = []
    for start in range(0, len(body), size):
        found.extend(splitter.feed(body[start : start + size]))
    found.extend(splitter.finish())
    return found


def _records(body: bytes) -> list[bytes]:
    return [raw for _, _, raw in _split(body, len(body))]


def test_the_splitter_keeps_a_quoted_line_break_inside_its_record_whatever_the_block_size():
    body = b'a,b\r\n1,"two\nlines ""quoted"""\r\n2,x\r\n3,y'
    for size in (1, 2, 3, 5, 7, 64, len(body)):
        found = _split(body, size)
        assert [raw for _, _, raw in found] == [
            b"a,b\r\n",
            b'1,"two\nlines ""quoted"""\r\n',
            b"2,x\r\n",
            b"3,y",
        ], size
        # The spans are absolute and inclusive, whatever the blocks.
        assert all(body[first : last + 1] == raw for first, last, raw in found)
    assert records.parse_record(found[1][2]) == ["1", 'two\nlines "quoted"']
    assert _split(b"a\n9", 1) == [(0, 1, b"a\n"), (2, 2, b"9")]
    real = (FIXTURES / "nserc_awards_fy2025.csv").read_bytes()
    assert _split(real, 1000) == _split(real, len(real))


def test_a_file_that_ends_inside_a_quoted_field_is_an_error_not_one_merged_row():
    url = "https://example.test/f.csv"
    body = b'id,txt\n1,"abc\n2,d'
    # A stray opening quote in the last record: everything after it would be one field.
    for size in (1, 4, len(body)):
        with pytest.raises(UpstreamError, match=r"ends inside a quoted field .* byte 7 "):
            _split(body, size, url)
    with pytest.raises(UpstreamError, match="Le fichier n'est pas lu"):
        splitter = records.RecordSplitter(url, "fr")
        list(splitter.feed(body))
        list(splitter.finish())
    # Strict parsing: data that ends inside a quote, or goes on after a closing quote.
    with pytest.raises(UpstreamError, match="not well-formed CSV"):
        records.parse_record(b'1,"abc\r\n', url, 7)
    with pytest.raises(UpstreamError, match="not well-formed CSV"):
        records.parse_record(b'1,"abc"def\r\n', url, 7)


def test_a_stray_double_quote_is_an_error_not_a_row_that_swallows_the_rest():
    url = "https://example.test/f.csv"
    # The quote is in the middle of an unquoted field, so csv reads the merged span as two
    # rows: returning the first would drop the second without a word.
    with pytest.raises(UpstreamError, match=r"byte 100 holds more than one CSV row"):
        records.parse_record(b'1,5" pipe,x\r\n2,y,z\r\n', url, 100)
    assert records.parse_record(b'1,"a\r\nb",x\r\n', url, 0) == ["1", "a\r\nb", "x"]
    assert records.parse_record(b"\r\n", url, 0) == []


def test_a_record_over_the_cap_stops_the_read_at_once_naming_the_byte():
    splitter = records.RecordSplitter("https://example.test/f.csv", limit=100)
    fed = 0
    with pytest.raises(UpstreamError, match=r"starts at byte 0 is longer than 100 bytes"):
        # A field that opens a quote and never closes it: the carry must not grow to the end.
        for block in (b'a,"' + b"x" * 61, *([b"y" * 64] * 50)):
            fed += 1
            list(splitter.feed(block))
    assert fed <= 3


async def test_a_file_read_in_many_small_ranges_gives_the_same_rows(portal, served, monkeypatch):
    entry = await _entry("nserc", 2025)
    body = served[entry.url].body
    whole, _ = await files.load_awards(entry)
    # The probe, then one window that holds the whole fixture.
    assert served[entry.url].log == [(0, 0, None), (0, len(body) - 1, '"v1"')]
    expected = _view(whole)
    cache.forget(f"research_awards:awards:{entry.url}")
    for stored in _stored():
        stored.unlink()
    store.reset()
    served[entry.url].log.clear()
    monkeypatch.setattr(constants, "CHUNK_BYTES", 900)
    pieces, cached = await files.load_awards(entry)
    assert not cached
    # One window after the other, each starting at the byte after the last one written, all
    # guarded by the ETag the probe saw.
    log = served[entry.url].log
    assert log[0] == (0, 0, None)
    assert [(a, b) for a, b, _ in log[1:]] == [
        (start, min(start + 900, len(body)) - 1) for start in range(0, len(body), 900)
    ]
    assert {guard for _, _, guard in log[1:]} == {'"v1"'}
    assert _view(pieces) == expected
    assert pieces.size == len(body) and pieces.path is not None
    assert pieces.path.read_bytes() == body
    assert pieces.last_modified == "2026-11-23T17:09:24+00:00"
    # Only the complete file is kept: no part file is left behind.
    assert [p.name.endswith(".csv") for p in _stored()] == [True]


async def test_a_web_page_served_with_200_is_an_upstream_error_and_is_not_kept(
    httpx_mock, activity
):
    for council, dataset in constants.DATASET_IDS.items():
        httpx_mock.add_response(
            url=f"{constants.CKAN_PACKAGE_SHOW}?id={dataset}", json=CATALOGUE[council]
        )
    url = _url("sshrc", "2024 Payments")
    page = _Served(b"<!DOCTYPE html><html><body>Maintenance</body></html>", etag='"page"')
    page.register(httpx_mock, url, activity)
    with pytest.raises(UpstreamError, match="web page"):
        await client.search(councils=["sshrc"], fiscal_year=2024)
    assert not list(_stored())
    page.body, page.etag = (FIXTURES / "sshrc_awards_fy2024.csv").read_bytes(), '"real"'
    result = await client.search(councils=["sshrc"], fiscal_year=2024)
    assert result.totals.payment_rows == 6


async def test_a_portal_error_envelope_is_not_cached_as_an_empty_file_list(httpx_mock):
    httpx_mock.add_response(
        url=f"{constants.CKAN_PACKAGE_SHOW}?id={constants.DATASET_IDS['nserc']}",
        json={"success": False, "error": {"message": "Not found"}},
    )
    with pytest.raises(UpstreamError, match="no award files"):
        await client.list_files(council="nserc")


async def test_a_listed_award_file_that_answers_404_is_not_found(portal):
    portal.add_response(
        url="https://www.nserc-crsng.gc.ca/opendata/NSERC_FY1992_Expenditures.csv", status_code=404
    )
    with pytest.raises(NotFound, match="HTTP 404"):
        await client.search(councils=["nserc"], fiscal_year=1992)


async def test_a_file_without_the_expected_columns_is_an_upstream_error(portal):
    portal.add_response(
        url="https://www.nserc-crsng.gc.ca/opendata/NSERC_FY1992_Expenditures.csv",
        status_code=206,
        content=b"a,b\r\n1,2\r\n",
        headers={"Content-Range": "bytes 0-9/10", "ETag": '"x"'},
        is_reusable=True,
    )
    with pytest.raises(UpstreamError, match="expected columns"):
        await client.search(councils=["nserc"], fiscal_year=1992)


async def test_a_stray_double_quote_in_a_file_is_an_error_naming_the_file_and_the_byte(
    portal, served
):
    entry = await _entry("nserc", 2025)
    rows = _records(served[entry.url].body)
    index = next(i for i, raw in enumerate(rows) if i and b"Northern lakes" in raw)
    rows[index] = rows[index].replace(b"Northern lakes", b'Northern 5" lakes', 1)
    served[entry.url].body = b"".join(rows)
    # The quote never closes: every row after it used to vanish into one record.
    offset = sum(len(raw) for raw in rows[:index])
    with pytest.raises(
        UpstreamError,
        match=rf"NSERC_FY2025_Expenditures.csv: the file ends inside a quoted field that opens "
        rf"in the record at byte {offset:,} ",
    ):
        await client.search(councils=["nserc"], fiscal_year=2025)


async def test_two_stray_double_quotes_are_an_error_not_a_file_with_rows_missing(portal, served):
    entry = await _entry("nserc", 2025)
    rows = _records(served[entry.url].body)
    index = next(i for i, raw in enumerate(rows) if i and b"Northern lakes" in raw)
    rows[index] = rows[index].replace(b"Northern lakes", b'Northern 5" lakes', 1)
    # A second stray quote two rows on closes the first: the rows between are one span.
    rows[index + 2] = rows[index + 2].replace(b",", b',7"x,', 1)
    served[entry.url].body = b"".join(rows)
    offset = sum(len(raw) for raw in rows[:index])
    # csv reads that span as several rows; returning the first alone would drop the rest.
    with pytest.raises(
        UpstreamError, match=rf"the record at byte {offset:,} holds more than one CSV row"
    ):
        await client.search(councils=["nserc"], fiscal_year=2025)


async def test_a_record_that_never_closes_its_quote_is_an_error_not_the_rest_of_the_file(
    portal, served, monkeypatch
):
    monkeypatch.setattr(constants, "RECORD_MAX_BYTES", 2000)
    entry = await _entry("nserc", 2025)
    rows = _records(served[entry.url].body)
    index = next(i for i, raw in enumerate(rows) if i and b",Northern lakes" in raw)
    rows[index] = rows[index].replace(b",Northern lakes", b',"Northern lakes', 1)
    served[entry.url].body = b"".join(rows)
    offset = sum(len(raw) for raw in rows[:index])
    with pytest.raises(
        UpstreamError,
        match=rf"the record that starts at byte {offset:,} is longer than 2,000 bytes",
    ):
        await client.search(councils=["nserc"], fiscal_year=2025)


async def _entry(council: str, year: int) -> files.Entry:
    entries, _ = await files.catalogue()
    return files.award_entries(entries)[(council, year)]


# NSERC -------------------------------------------------------------------------------


async def test_nserc_rows_carry_the_instalment_paid_and_the_council_s_own_fields(portal):
    result = await client.search(councils=["nserc"], award_id="305407-2017")
    (row,) = result.awards
    assert row.recipient == "Smol, John" and row.institution == "Queen's University"
    assert (row.fiscal_year, row.fiscal_year_label) == (2025, "2025-26")
    assert row.amount_paid_in_fiscal_year == 24000.0
    # Paid in 2025-26 on a 2017 competition: an instalment, not a new award.
    assert row.details["competition_year"] == "2017"
    assert row.research_area == "Evolution and ecology"
    assert row.research_area_field == "ResearchSubjectGroup"
    assert row.details["program_id"] == "RGPNS"
    assert row.province_code == "ON"
    assert "instalment" in result.amount_definition and "April" in result.amount_definition
    assert result.provenance.as_of is not None and result.provenance.as_of.year == 2026


async def test_names_match_whole_words_with_accents_and_case_folded(portal):
    async def count(**filters) -> int:
        return (await client.search(councils=["nserc"], **filters)).totals.payment_rows

    assert await count(recipient="smol") == 3
    assert await count(recipient="John SMOL") == 3
    assert await count(recipient="Smo") == 0
    assert await count(recipient="desy beatrice") == 1
    assert await count(institution="laval") == 1
    assert await count(institution="Lava") == 0
    # "Sherbrooke" must not be found through another institution's name or a title.
    assert await count(institution="universite de sherbrooke") == 1
    assert await count(query="lakes anthropocene") == 2
    assert await count(query="lak anthropocene") == 0
    assert await count(program="RGPIN") == 1
    assert await count(program="alliance grants") == 2
    assert await count(discipline="écologie") == 6
    assert await count(discipline="écolo") == 0


async def test_province_filter_takes_a_code_or_a_name_in_either_language(portal):
    by_code = await client.search(councils=["nserc"], province="QC")
    by_name = await client.search(councils=["nserc"], province="québec")
    assert by_code.totals.payment_rows == by_name.totals.payment_rows == 2
    # A US state is matched on its published name; it has no province code.
    state = await client.search(councils=["nserc"], province="Californie")
    assert [r.province_code for r in state.awards] == [None]
    assert state.awards[0].details["country"] == "UNITED STATES"
    # No province is published for the New Zealand row: nothing is filled in.
    abroad = await client.search(councils=["nserc"], recipient="Désy")
    assert abroad.awards[0].province is None and abroad.awards[0].province_code is None


async def test_two_rows_of_one_award_in_a_year_count_as_one_award(portal):
    result = await client.search(councils=["nserc"], award_id="578783-2023")
    assert result.totals.payment_rows == 2
    assert result.totals.distinct_awards == 1
    assert result.totals.amount_paid == 50000.0
    assert [r.amount_paid_in_fiscal_year for r in result.awards] == [40000.0, 10000.0]


async def test_team_and_summary_are_read_on_request(portal):
    result = await client.search(
        councils=["nserc"], award_id="586753-2023", include_team=True, include_summary=True, limit=5
    )
    (row,) = result.awards
    assert row.partners and len(row.partners) == 6
    assert {p.organization_type for p in row.partners} >= {"Company/Industry"}
    assert row.co_applicants and len(row.co_applicants) == 4
    assert all(m.name and m.institution for m in row.co_applicants)
    assert row.summary and len(row.summary) > 200
    spans = [r.headers["range"] for r in portal.get_requests() if "Expenditures" in str(r.url)]
    # The size probe of the selection, the read's own probe and one window: the summary is
    # read from the file already on disk.
    assert len(spans) == 3
    plain = await client.search(councils=["nserc"], award_id="586753-2023")
    assert plain.awards[0].partners is None and plain.awards[0].summary is None


async def test_summaries_need_a_small_page(portal):
    with pytest.raises(InvalidInput, match="limit to 10"):
        await client.search(councils=["nserc"], include_summary=True)


async def test_windows_1252_year_with_the_older_header(portal):
    result = await client.search(councils=["nserc"], fiscal_year=2019, province="QC")
    assert {r.recipient for r in result.awards} == {"Gagné, Marilyne", "Cloutier, Hélène"}
    row = next(r for r in result.awards if r.award_id == "549203-2019")
    assert (row.title or "").startswith("Exposciences Hydro-Québec")
    # That year's `Keyword` column holds the data source ("NSERC"), not keywords.
    assert row.keywords is None
    assert row.details["instalment_number"] == "1" and row.details["instalments_total"] == "1"
    assert row.program == "NSERC Young Innovators"


# SSHRC -------------------------------------------------------------------------------


async def test_sshrc_dollar_formatted_amounts_are_numbers(portal):
    result = await client.summarize(councils=["sshrc"], fiscal_year=2015)
    assert result.totals.payment_rows == 12
    assert result.totals.rows_without_amount == 0
    assert result.totals.amount_paid == 876107.0
    top = await client.search(councils=["sshrc"], fiscal_year=2015, limit=1)
    assert top.awards[0].amount_paid_in_fiscal_year == 302000.0
    assert top.awards[0].award_id == "65506"  # only `cle` is published before 2020
    assert top.awards[0].research_area_field == "Main discipline"


async def test_a_multi_year_award_is_counted_once_and_its_payments_are_summed(portal):
    result = await client.summarize(
        councils=["sshrc"], fiscal_year=2023, fiscal_year_to=2024, group_by="fiscal_year"
    )
    # 1007-2023-0001 and 895-2018-1000 are paid in both years (the first under two
    # different `cle` values); 430-2024-00843 has two rows in 2024-25.
    # The FY2023 file also holds a row that states fiscal year 2022: it is reported
    # under the year it states, and the result says so.
    assert result.totals.payment_rows == 9
    assert result.totals.distinct_awards == 6
    assert [(g.key, g.payment_rows, g.distinct_awards) for g in result.groups] == [
        ("2024-25", 6, 5),
        ("2023-24", 2, 2),
        ("2022-23", 1, 1),
    ]
    assert "1 rows of the SSHRC 2023-24 file state another fiscal year" in (
        result.provenance.limits or ""
    )
    assert result.totals.amount_paid == round(sum(g.amount_paid for g in result.groups), 2)
    one = await client.search(
        councils=["sshrc"], fiscal_year=2023, fiscal_year_to=2024, award_id="1007-2023-0001"
    )
    assert one.totals.payment_rows == 2 and one.totals.distinct_awards == 1
    assert one.totals.amount_paid == 1499998.0 + 1499997.0
    assert [r.fiscal_year for r in one.awards] == [2024, 2023]
    assert [r.details["cle"] for r in one.awards] == ["20997314", "20997316"]


async def test_sshrc_team_is_linked_by_cle_and_french_fields_are_the_file_s_own(portal):
    result = await client.search(
        councils=["sshrc"], fiscal_year=2024, award_id="895-2018-1000", include_team=True, lang="fr"
    )
    (row,) = result.awards
    assert row.research_area == "Travail social"
    assert row.program == "Subventions de partenariat"
    assert row.co_applicants and len(row.co_applicants) == 3
    assert row.partners and row.partners[0].organization_type == "Gouvernement"
    assert row.summary is None
    assert "versement" in result.amount_definition
    assert result.provenance.lang == "fr"


async def test_a_partner_file_that_says_no_data_gives_no_rows(portal):
    url = _url("sshrc", "1998 Partners")
    local = await store.ensure(url, store.new_deadline(), "en")
    assert files.parse_csv_team(local, url, "en") == []


# CIHR --------------------------------------------------------------------------------


async def test_cihr_amount_is_the_fiscal_year_payment_and_totals_stay_apart(portal):
    result = await client.search(councils=["cihr"], recipient="nemer")
    (row,) = result.awards
    assert row.award_id == "148379_1" and row.recipient == "Nemer, Mona"
    assert row.amount_paid_in_fiscal_year == 427201.0
    assert row.details["total_amount_awarded"] == "5544166.00"
    assert row.details["total_amount_paid_to_date"] == "4262763.00"
    assert result.totals.amount_paid == 427201.0
    # The province comes from the workbook's own Institutions sheet.
    assert (row.institution, row.province_code) == ("University of Ottawa", "ON")
    assert row.research_area == "Circulatory and Respiratory Health"
    assert row.research_area_field == "PrimaryInstitute"
    assert row.details["funding_end_date"] == "2029-03-31"


async def test_cihr_award_moved_between_institutions_counts_once(portal):
    result = await client.search(councils=["cihr"], award_id="183669_1")
    assert result.totals.payment_rows == 2 and result.totals.distinct_awards == 1
    assert result.totals.amount_paid == 96422.0


async def test_cihr_in_french_with_team_partners_and_abstract(portal):
    result = await client.search(
        councils=["cihr"],
        award_id="148912_1",
        include_team=True,
        include_summary=True,
        limit=2,
        lang="fr",
    )
    (row,) = result.awards
    assert row.program == "Subvention Projet"
    assert row.research_area == "Cancer"
    assert row.summary and row.summary.startswith("Studies have shown that radiotherapy")
    assert row.co_applicants and {m.role for m in row.co_applicants} <= {
        "Co-chercheur",
        "Chercheur principal qui parraine",
        "Chercheur principal",
    }
    assert row.partners == []
    partnered = await client.search(councils=["cihr"], award_id="173662_1", include_team=True)
    assert [p.organization for p in partnered.awards[0].partners or []] == [
        "Breakthrough T1D Canada (Ontario)"
    ]


async def test_default_year_is_the_latest_full_year_not_the_quarterly_workbook(portal):
    result = await client.summarize(councils=["cihr"])
    assert [(f.fiscal_year, f.in_year) for f in result.files_read] == [(2025, False)]
    in_year = await client.summarize(councils=["cihr"], fiscal_year=2026)
    assert in_year.files_read[0].in_year
    # The quarterly workbook publishes no amount paid: not zero, absent.
    assert in_year.totals.rows_without_amount == in_year.totals.payment_rows == 2
    assert in_year.totals.amount_paid == 0
    assert "no amount paid" in (in_year.provenance.limits or "")
    rows = await client.search(councils=["cihr"], fiscal_year=2026)
    assert all(r.amount_paid_in_fiscal_year is None for r in rows.awards)


# Scope, paging, summaries ------------------------------------------------------------


async def test_a_search_over_too_many_years_is_refused_with_how_to_narrow(portal):
    with pytest.raises(InvalidInput, match="at most 6") as error:
        await client.search(fiscal_year=2015, fiscal_year_to=2025)
    assert "one council" in str(error.value)
    assert not [r for r in portal.get_requests() if "opendata" in str(r.url)]
    with pytest.raises(InvalidInput, match="au plus 6"):
        await client.search(fiscal_year=2015, fiscal_year_to=2025, lang="fr")


async def test_years_without_a_file_are_named_and_none_at_all_is_not_found(portal):
    result = await client.search(councils=["sshrc", "cihr"], fiscal_year=2025)
    assert result.not_published == ["SSHRC 2025-26"]
    assert "SSHRC 2025-26" in (result.provenance.limits or "")
    assert {r.council for r in result.awards} == {"cihr"}
    with pytest.raises(NotFound, match="SSHRC 1998-99 to 2024-25"):
        await client.search(councils=["sshrc"], fiscal_year=2025)


async def test_bad_arguments(portal):
    with pytest.raises(InvalidInput, match="Unknown council"):
        await client.search(councils=["nih"])
    with pytest.raises(InvalidInput, match="fiscal_year_to"):
        await client.search(fiscal_year_to=2024)
    with pytest.raises(InvalidInput, match="min_amount"):
        await client.search(min_amount=10, max_amount=1)
    with pytest.raises(InvalidInput, match="no letter or digit"):
        await client.search(recipient=" - ")
    with pytest.raises(InvalidInput, match="limit"):
        await client.search(limit=500)
    with pytest.raises(InvalidInput, match="Conseil inconnu"):
        await client.search(councils=["nih"], lang="fr")


async def test_an_unknown_award_id_is_an_empty_result_with_zero_totals(portal):
    result = await client.search(councils=["nserc"], award_id="000000-0000")
    assert result.awards == [] and result.totals.payment_rows == 0
    assert result.totals.distinct_awards == 0 and result.totals.amount_paid == 0


async def test_paging_is_newest_first_and_says_what_was_cut(portal):
    first = await client.search(limit=4)
    assert [r.fiscal_year for r in first.awards] == [2025] * 4
    assert first.awards[0].amount_paid_in_fiscal_year == 2916667.0
    total = first.totals.payment_rows
    assert total == 10 + 6 + 6
    assert f"rows 1 to 4 of {total}" in (first.provenance.limits or "")
    last = await client.search(limit=4, offset=total - 2)
    assert last.returned_count == 2 and {r.fiscal_year for r in last.awards} == {2024}
    assert "next page" not in (last.provenance.limits or "")
    amounts = await client.search(councils=["nserc"], min_amount=100000, max_amount=200000)
    assert sorted(r.amount_paid_in_fiscal_year or 0 for r in amounts.awards) == [108000.0, 197592.0]


async def test_summarize_groups_add_up_and_keep_councils_lists_apart(portal):
    by_council = await client.summarize()
    assert {g.key for g in by_council.groups} == {"NSERC", "SSHRC", "CIHR"}
    assert sum(g.payment_rows for g in by_council.groups) == by_council.totals.payment_rows
    assert round(sum(g.amount_paid for g in by_council.groups), 2) == by_council.totals.amount_paid
    assert sum(g.distinct_awards for g in by_council.groups) == by_council.totals.distinct_awards
    by_program = await client.summarize(group_by="program", top_n=3)
    assert by_program.group_count > 3 and len(by_program.groups) == 3
    assert all(g.key.split(":")[0] in ("NSERC", "SSHRC", "CIHR") for g in by_program.groups)
    assert "top 3 of" in (by_program.provenance.limits or "")
    amounts = [g.amount_paid for g in by_program.groups]
    assert amounts == sorted(amounts, reverse=True)
    by_province = await client.summarize(group_by="province", councils=["nserc"], lang="fr")
    keys = {g.key for g in by_province.groups}
    assert {"Québec", "Ontario", "Nouvelle-Écosse", "Californie", "(non précisé)"} <= keys
    assert all(g.council == "nserc" for g in by_province.groups)


# Sequential, resumable reads from disk -----------------------------------------------
#
# The councils' servers refused connections when several ranges were read at once, so a
# file is read one request at a time into the local folder, and a read that cannot finish
# raises and keeps its bytes for the next call.


def _stored() -> list[Path]:
    """The files of the folder that hold data: its lock files are left out."""
    root = store.cache_dir()
    if not root.exists():
        return []
    return sorted(p for p in root.iterdir() if not p.name.endswith(".lock"))


def _view(loaded: files.Loaded) -> list[tuple]:
    return [(a.award_id, a.amount, a.title, a.locator) for a in loaded.awards]


def _replacement(body: bytes) -> bytes:
    """Another version of a file: three rows fewer, so every offset after the header moves."""
    rows = _records(body)
    return rows[0] + b"".join(rows[4:])


async def _undisturbed(entry: files.Entry, served: dict[str, _Served]) -> list[tuple]:
    """The rows of a read with no fault, after which the folder, cache and log are empty again."""
    loaded, _ = await files.load_awards(entry)
    cache.forget(f"research_awards:awards:{entry.url}")
    for stored in _stored():
        stored.unlink()
    store.reset()
    served[entry.url].log.clear()
    return _view(loaded)


async def test_two_calls_never_read_one_host_at_once(portal, activity, monkeypatch):
    monkeypatch.setattr(constants, "CHUNK_BYTES", 900)
    results = await asyncio.gather(
        client.search(councils=["nserc"], fiscal_year=2025),
        client.search(councils=["nserc"], fiscal_year=2019),
        client.search(councils=["sshrc"], fiscal_year=2024),
    )
    assert all(r.totals.payment_rows for r in results)
    assert activity.peak[NSERC_HOST] == 1
    assert activity.peak[SSHRC_HOST] == 1
    assert not any(activity.active.values())


async def test_the_overlap_check_sees_reads_that_are_not_serialized(portal, activity, monkeypatch):
    # Without the host's turn the same two reads do overlap: the check above can fail.
    @asynccontextmanager
    async def no_turn(url, deadline, lang):
        yield

    monkeypatch.setattr(store, "host_turn", no_turn)
    monkeypatch.setattr(constants, "CHUNK_BYTES", 900)
    await asyncio.gather(
        client.search(councils=["nserc"], fiscal_year=2025),
        client.search(councils=["nserc"], fiscal_year=2019),
    )
    assert activity.peak[NSERC_HOST] == 2


async def test_calls_take_turns_between_windows_not_between_files(portal, activity, monkeypatch):
    monkeypatch.setattr(constants, "CHUNK_BYTES", 900)
    await asyncio.gather(
        client.search(councils=["nserc"], fiscal_year=2025),
        client.search(councils=["nserc"], fiscal_year=2019),
    )
    nserc = [name for name in activity.order if name.startswith(("NSERC_FY2025", "nserc_grt"))]
    switches = sum(1 for before, after in itertools.pairwise(nserc) if before != after)
    # The host's turn is taken per window: a second file's windows do not wait for the whole
    # of the first. Held for a whole file, the two reads would switch once.
    assert switches >= 4
    assert activity.peak[NSERC_HOST] == 1


async def test_two_calls_for_one_file_download_it_once(portal, served, monkeypatch):
    monkeypatch.setattr(constants, "CHUNK_BYTES", 900)
    entry = await _entry("nserc", 2025)
    deadline = store.new_deadline()
    first, second = await asyncio.gather(
        store.ensure(entry.url, deadline, "en"), store.ensure(entry.url, deadline, "en")
    )
    assert first == second and first.path.read_bytes() == served[entry.url].body
    # Two writers would corrupt one part file: the windows are one run, none twice.
    windows = [(a, b) for a, b, guard in served[entry.url].log if guard]
    size = len(served[entry.url].body)
    assert windows == [(s, min(s + 900, size) - 1) for s in range(0, size, 900)]


async def test_every_request_waits_for_its_hosts_token_bucket(portal, served, monkeypatch):
    waited: list[TokenBucket] = []

    async def acquire(self: TokenBucket) -> None:
        waited.append(self)

    monkeypatch.setattr(TokenBucket, "acquire", acquire)
    monkeypatch.setattr(constants, "CHUNK_BYTES", 900)
    await client.search(councils=["nserc"], fiscal_year=2025, include_summary=True, limit=2)
    bucket = get_limiter(f"{constants.FILES_LIMITER}:{NSERC_HOST}")
    requests = served[_url("nserc", "2025 Awards")].log
    # The probe and every window: one wait each, on this host's bucket.
    assert len(requests) > 4
    assert sum(1 for b in waited if b is bucket) == len(requests)


async def test_a_dropped_connection_resumes_at_the_last_byte_written(portal, served, monkeypatch):
    monkeypatch.setattr(constants, "CHUNK_BYTES", 4000)
    entry = await _entry("nserc", 2025)
    expected = await _undisturbed(entry, served)
    served[entry.url].drop_after[4000] = 1000
    loaded, _ = await files.load_awards(entry)
    # The second window dropped after 1,000 bytes: the next request starts at byte 5,000.
    assert served[entry.url].log == [
        (0, 0, None),
        (0, 3999, '"v1"'),
        (4000, 7999, '"v1"'),
        (5000, 8999, '"v1"'),
        (9000, 12999, '"v1"'),
        (13000, 15602, '"v1"'),
    ]
    # Same rows, same byte spans, and the file on disk is the file served.
    assert _view(loaded) == expected
    assert loaded.path is not None and loaded.path.read_bytes() == served[entry.url].body


async def test_a_link_that_drops_every_few_hundred_bytes_still_finishes(
    portal, served, monkeypatch
):
    monkeypatch.setattr(constants, "CHUNK_BYTES", 4000)
    entry = await _entry("nserc", 2025)
    expected = await _undisturbed(entry, served)
    # Every window drops after 700 bytes, far more drops than MAX_RESUMES: each one gained
    # bytes, so none counts against it.
    served[entry.url].drop_always = (0, 700)
    loaded, _ = await files.load_awards(entry)
    assert len(served[entry.url].log) > constants.MAX_RESUMES * 3
    assert _view(loaded) == expected


@pytest.mark.parametrize("honour_guard", [True, False])
async def test_a_file_replaced_mid_read_starts_again_and_is_never_joined(
    portal, served, monkeypatch, honour_guard
):
    monkeypatch.setattr(constants, "CHUNK_BYTES", 4000)
    entry = await _entry("nserc", 2025)
    here = served[entry.url]
    old, new = here.body, _replacement(here.body)
    here.body, here.etag = new, '"v2"'
    expected = await _undisturbed(entry, served)
    here.body, here.etag = old, '"v1"'
    here.honour_guard = honour_guard

    def replace_file(first: int, last: int) -> None:
        if first == 4000 and here.etag == '"v1"':
            here.body, here.etag = new, '"v2"'

    here.before = replace_file
    loaded, _ = await files.load_awards(entry)
    # The guarded window is answered 412 (or, from a server that ignores the guard, with
    # the new version's ETag): the file is asked about again and read from byte 0.
    assert here.log[:7] == [
        (0, 0, None),
        (0, 3999, '"v1"'),
        (4000, 7999, '"v1"'),
        (0, 0, None),
        (0, 3999, '"v2"'),
        (4000, 7999, '"v2"'),
        (8000, 11999, '"v2"'),
    ]
    assert _view(loaded) == expected
    assert loaded.path is not None and loaded.path.read_bytes() == new
    # Nothing of the old version stays on disk.
    assert [p.name.endswith(".csv") for p in _stored()] == [True]


async def test_a_server_that_ignores_the_guard_cannot_slip_in_a_replacement_of_the_same_size(
    portal, served, monkeypatch
):
    monkeypatch.setattr(constants, "CHUNK_BYTES", 4000)
    entry = await _entry("nserc", 2025)
    here = served[entry.url]
    # The last row changes and the size does not: only the answer's ETag tells the versions
    # apart, and the bytes of the first window are not joined to the second version's.
    new = here.body[:-6] + b"ZZZZ" + here.body[-2:]
    here.honour_guard = False

    def replace_file(first: int, last: int) -> None:
        if first == 4000 and here.etag == '"v1"':
            here.body, here.etag = new, '"v2"'

    here.before = replace_file
    loaded, _ = await files.load_awards(entry)
    assert loaded.path is not None and loaded.path.read_bytes() == new
    assert here.log[:4] == [(0, 0, None), (0, 3999, '"v1"'), (4000, 7999, '"v1"'), (0, 0, None)]


async def test_a_file_that_never_stops_changing_raises_and_keeps_no_complete_file(
    portal, served, monkeypatch
):
    monkeypatch.setattr(constants, "CHUNK_BYTES", 4000)
    entry = await _entry("nserc", 2025)
    here = served[entry.url]
    versions = iter(range(2, 100))

    def churn(first: int, last: int) -> None:
        if first == 4000:
            here.etag = f'"v{next(versions)}"'

    here.before = churn
    with pytest.raises(
        UpstreamUnavailable, match=r"NSERC_FY2025_Expenditures\.csv changed 3 times"
    ):
        await files.load_awards(entry)
    assert not list(store.cache_dir().glob("*.csv"))


async def test_a_file_with_no_validator_is_refused_and_nothing_is_kept(portal, served):
    entry = await _entry("nserc", 2025)
    # Neither ETag nor Last-Modified: a partial could not be told from another version's.
    served[entry.url].etag = served[entry.url].modified = None
    with pytest.raises(UpstreamError, match="did not state an ETag or a Last-Modified"):
        await client.search(councils=["nserc"], fiscal_year=2025)
    assert len(served[entry.url].log) == 2
    assert not _stored()


async def test_a_read_that_keeps_failing_raises_naming_the_file_and_keeps_its_bytes(
    portal, served, monkeypatch
):
    monkeypatch.setattr(constants, "CHUNK_BYTES", 4000)
    entry = await _entry("nserc", 2025)
    expected = await _undisturbed(entry, served)
    here = served[entry.url]
    here.drop_always = (4000, 0)
    with pytest.raises(
        UpstreamUnavailable,
        match=r"The read of \S+NSERC_FY2025_Expenditures\.csv broke off at 0\.0 of 0\.0 MB",
    ) as failed:
        await client.search(councils=["nserc"], fiscal_year=2025)
    assert "Nothing is returned from part of a file" in str(failed.value)
    # The probe, the first window, then the second one dropped with nothing gained, again
    # and again until MAX_RESUMES was passed.
    assert len(here.log) == 3 + constants.MAX_RESUMES + 1
    assert [p.stat().st_size for p in store.cache_dir().glob("*.csv.part")] == [4000]
    assert not list(store.cache_dir().glob("*.csv"))
    # The next call resumes at byte 4,000 and reaches the end.
    here.drop_always = None
    here.log.clear()
    loaded, cached = await files.load_awards(entry)
    assert not cached
    assert here.log[:2] == [(0, 0, None), (4000, 7999, '"v1"')]
    assert _view(loaded) == expected
    assert not list(store.cache_dir().glob("*.part"))


async def test_a_server_that_answers_503_to_windows_is_retried_then_unavailable(
    portal, served, monkeypatch
):
    monkeypatch.setattr(constants, "CHUNK_BYTES", 4000)
    entry = await _entry("nserc", 2025)
    here = served[entry.url]
    here.before = lambda first, last: setattr(here, "status", 503 if last > first else None)
    with pytest.raises(UpstreamUnavailable, match=r"could not be resumed \(HTTP 503\)"):
        await client.search(councils=["nserc"], fiscal_year=2025)
    # The breaker counts the read once, so it does not open before the resumes are used up.
    assert len(here.log) == 2 + constants.MAX_RESUMES + 1


async def test_a_server_that_answers_503_to_the_probe_is_unavailable(portal, served):
    entry = await _entry("nserc", 2025)
    served[entry.url].status = 503
    with pytest.raises(UpstreamUnavailable, match=r"NSERC_FY2025_Expenditures\.csv did not answer"):
        await client.search(councils=["nserc"], fiscal_year=2025)
    assert len(served[entry.url].log) == 3


async def test_a_bot_challenge_is_not_retried(portal, cloudflare_challenge):
    url = "https://www.nserc-crsng.gc.ca/opendata/NSERC_FY1992_Expenditures.csv"
    portal.add_response(url=url, **cloudflare_challenge)
    with pytest.raises(CloudflareChallenge):
        await client.search(councils=["nserc"], fiscal_year=1992)
    assert len([r for r in portal.get_requests() if str(r.url) == url]) == 1


async def test_a_206_with_a_content_encoding_is_refused(portal, served, monkeypatch):
    monkeypatch.setattr(constants, "CHUNK_BYTES", 4000)
    entry = await _entry("nserc", 2025)
    here = served[entry.url]
    # Offsets of a compressed copy are not offsets of the file.
    here.before = lambda first, last: setattr(
        here, "content_encoding", "gzip" if last > first else None
    )
    with pytest.raises(UpstreamError, match="Content-Encoding 'gzip'"):
        await client.search(councils=["nserc"], fiscal_year=2025)
    assert not list(store.cache_dir().glob("*.part"))


async def test_a_call_that_runs_out_of_time_names_the_file_and_the_next_call_continues(
    portal, served, activity, monkeypatch
):
    monkeypatch.setattr(constants, "CHUNK_BYTES", 4000)
    entry = await _entry("nserc", 2025)
    expected = await _undisturbed(entry, served)
    here = served[entry.url]
    # The third window never answers; the call's time ends while it waits.
    here.stall_from = 8000
    monkeypatch.setattr(constants, "LOAD_MAX_SECONDS", 0.3)
    with pytest.raises(
        UpstreamUnavailable,
        match=r"Read 0\.0 of 0\.0 MB of https://\S+/NSERC_FY2025_Expenditures\.csv in the 0 s",
    ) as stopped:
        await client.search(councils=["nserc"], fiscal_year=2025)
    assert "repeat the call and the read resumes from there" in str(stopped.value)
    # Two windows are on disk, byte for byte.
    (part,) = store.cache_dir().glob("*.csv.part")
    assert part.read_bytes() == here.body[:8000]
    # The cancelled request was released, and its host is free for the next read.
    assert not any(activity.active.values())
    monkeypatch.setattr(constants, "LOAD_MAX_SECONDS", 75.0)
    here.log.clear()
    loaded, cached = await files.load_awards(entry)
    assert not cached
    assert here.log[:2] == [(0, 0, None), (8000, 11999, '"v1"')]
    assert _view(loaded) == expected


async def test_what_a_call_wrote_of_a_replaced_file_is_not_used_by_the_next_call(
    portal, served, monkeypatch
):
    monkeypatch.setattr(constants, "CHUNK_BYTES", 4000)
    entry = await _entry("nserc", 2025)
    here = served[entry.url]
    old, new = here.body, _replacement(here.body)
    here.body, here.etag = new, '"v2"'
    expected = await _undisturbed(entry, served)
    here.body, here.etag = old, '"v1"'
    here.stall_from = 8000
    monkeypatch.setattr(constants, "LOAD_MAX_SECONDS", 0.3)
    with pytest.raises(UpstreamUnavailable):
        await client.search(councils=["nserc"], fiscal_year=2025)
    assert len(list(store.cache_dir().glob("*.csv.part"))) == 1
    # The council replaced the file before the call was repeated.
    here.body, here.etag = new, '"v2"'
    monkeypatch.setattr(constants, "LOAD_MAX_SECONDS", 75.0)
    here.log.clear()
    loaded, _ = await files.load_awards(entry)
    assert _view(loaded) == expected
    assert {guard for _, _, guard in here.log} == {None, '"v2"'}
    assert (0, 3999, '"v2"') in here.log
    assert [p.name.endswith(".csv") for p in _stored()] == [True]


async def test_a_call_waiting_for_a_busy_host_gives_up_and_says_so(portal, served, monkeypatch):
    monkeypatch.setattr(constants, "HOST_WAIT_SECONDS", 0.2)
    busy = await _entry("nserc", 2025)
    served[busy.url].stall_from = 0
    holder = asyncio.create_task(client.search(councils=["nserc"], fiscal_year=2025))
    async with asyncio.timeout(5):
        while len(served[busy.url].log) < 3:
            await asyncio.sleep(0.01)
    with pytest.raises(UpstreamUnavailable, match=rf"Another call is still reading {NSERC_HOST}"):
        await client.search(councils=["nserc"], fiscal_year=2019)
    # A list of files does not fail whole when a host is busy: the sizes it could not ask for
    # are left empty, with a note.
    listing = await client.list_files(council="nserc", fiscal_year=2025)
    by_kind = {f.kind: f for f in listing.files}
    # The awards file's size was read before the other call took the host (it is kept six
    # hours); the two companion files could not be asked and have no size.
    assert by_kind["co_applicants"].size_bytes is None and by_kind["partners"].size_bytes is None
    assert any("could not be asked for its size" in note for note in listing.notes)
    holder.cancel()
    await asyncio.gather(holder, return_exceptions=True)


async def test_a_file_that_disappears_mid_read_is_not_found(portal, served, monkeypatch):
    monkeypatch.setattr(constants, "CHUNK_BYTES", 4000)
    entry = await _entry("nserc", 2025)
    here = served[entry.url]
    here.before = lambda first, last: setattr(here, "status", 404 if first == 4000 else None)
    with pytest.raises(NotFound, match="HTTP 404"):
        await files.load_awards(entry)


async def test_when_one_council_fails_the_others_stop_reading(portal, served, activity):
    nserc = await _entry("nserc", 2025)
    sshrc = await _entry("sshrc", 2024)
    served[nserc.url].status = 404
    served[sshrc.url].stall_from = 0
    deadline = store.new_deadline()
    with pytest.raises(NotFound):
        await client._load([nserc, sshrc], "en", deadline)
    await asyncio.sleep(0.05)
    # The stalled SSHRC read was cancelled with the call, not left reading its server.
    assert not any(activity.active.values())
    assert activity.peak[SSHRC_HOST] == 1


async def test_summaries_come_from_the_file_on_disk_without_a_request(portal, served):
    result = await client.search(
        councils=["nserc"], fiscal_year=2025, include_summary=True, limit=5
    )
    # The probe and one window: the five summaries are bytes of the file already written.
    awards = served[_url("nserc", "2025 Awards")]
    assert awards.log == [(0, 0, None), (0, 0, None), (0, len(awards.body) - 1, '"v1"')]
    assert sum(1 for r in result.awards if r.summary) >= 1


async def test_a_file_removed_after_it_was_read_is_noticed_when_a_summary_is_fetched(
    portal, served
):
    await client.search(councils=["nserc"], fiscal_year=2025)
    for stored in store.cache_dir().glob("*.csv"):
        stored.unlink()
    with pytest.raises(UpstreamError, match="changed since it was read"):
        await client.search(councils=["nserc"], fiscal_year=2025, include_summary=True, limit=1)
    # The rows' byte spans were stale, so the next search reads the file again.
    again = await client.search(councils=["nserc"], fiscal_year=2025)
    assert not again.provenance.cached


async def test_a_server_that_ignores_range_is_read_when_the_file_fits_one_window(
    portal, served, monkeypatch
):
    entry = await _entry("nserc", 2025)
    served[entry.url].ignore_range = True
    result = await client.search(councils=["nserc"], fiscal_year=2025)
    assert result.totals.payment_rows == 10
    cache.forget(f"research_awards:awards:{entry.url}")
    for stored in _stored():
        stored.unlink()
    store.reset()
    # With smaller windows the whole file would be sent for every request: refused.
    monkeypatch.setattr(constants, "CHUNK_BYTES", 4000)
    with pytest.raises(UpstreamError, match="did not honour a range request"):
        await client.search(councils=["nserc"], fiscal_year=2025)


async def test_the_folder_is_kept_under_its_cap_least_recently_used_first(portal, monkeypatch):
    monkeypatch.setattr(constants, "STORE_MAX_BYTES", 20000)
    await client.search(councils=["nserc"], fiscal_year=2025)
    (first,) = _stored()
    os.utime(first, (1_700_000_000, 1_700_000_000))
    # 15,603 bytes held, 6,796 more: over 20,000, so the file used longest ago goes.
    await client.search(councils=["sshrc"], fiscal_year=2015)
    kept = [p.name for p in _stored()]
    assert len(kept) == 1 and kept[0].startswith("Open_Data_FY_2015-16")


async def test_a_file_over_the_per_file_cap_is_refused_before_it_is_downloaded(
    portal, served, monkeypatch
):
    monkeypatch.setattr(constants, "FILE_MAX_BYTES", 1000)
    entry = await _entry("nserc", 2025)
    with pytest.raises(UpstreamError, match="is larger than"):
        await client.search(councils=["nserc"], fiscal_year=2025)
    assert len(served[entry.url].log) == 2
    assert not _stored()


async def test_a_download_nobody_continued_is_removed(portal):
    root = store.cache_dir()
    root.mkdir(parents=True)
    forgotten = root / "old-aaaaaaaa__20200101T000000__0123456789.csv.part"
    forgotten.write_bytes(b"x" * 10)
    os.utime(forgotten, (1_600_000_000, 1_600_000_000))
    await client.search(councils=["sshrc"], fiscal_year=2024)
    assert not forgotten.exists()


# Time and wording -------------------------------------------------------------------


def test_the_budget_stays_30_seconds_under_the_tool_timeout(monkeypatch):
    assert store.budget_seconds() == constants.LOAD_MAX_SECONDS == 75.0
    monkeypatch.setenv("MAPLE_TOOL_TIMEOUT_SECONDS", "60")
    assert store.budget_seconds() == 30.0
    monkeypatch.setenv("MAPLE_TOOL_TIMEOUT_SECONDS", "20")
    assert store.budget_seconds() == 1.0


async def test_the_catalogue_wait_is_bounded_by_the_call_deadline(httpx_mock, monkeypatch):
    monkeypatch.setattr(constants, "LOAD_MAX_SECONDS", 0.3)

    async def hang(request: httpx.Request) -> httpx.Response:
        await asyncio.Event().wait()
        raise AssertionError("unreachable")

    httpx_mock.add_callback(hang, is_reusable=True, is_optional=True)
    started = time.monotonic()
    with pytest.raises(UpstreamUnavailable, match="open.canada.ca did not answer"):
        await client.search(councils=["nserc"])
    assert time.monotonic() - started < 5


async def test_one_deadline_covers_the_team_files_too(portal, served, monkeypatch):
    monkeypatch.setattr(constants, "LOAD_MAX_SECONDS", 1.0)
    served[_url("nserc", "2025 Co-Applicants")].stall_from = 0
    started = time.monotonic()
    with pytest.raises(UpstreamUnavailable, match=r"NSERC_FY2025Co-APP\.csv"):
        await client.search(councils=["nserc"], fiscal_year=2025, include_team=True)
    # The awards file took its share; the stalled team file ran out of what was left.
    assert time.monotonic() - started < 4


async def test_a_call_sets_one_deadline_and_passes_it_down(portal, monkeypatch):
    made: list[float] = []
    real = store.new_deadline

    def counting() -> float:
        made.append(real())
        return made[-1]

    monkeypatch.setattr(store, "new_deadline", counting)
    await client.search(
        councils=["nserc", "cihr"],
        fiscal_year=2025,
        include_team=True,
        include_summary=True,
        limit=2,
    )
    assert len(made) == 1
    await client.summarize(councils=["sshrc", "cihr"], fiscal_year=2025)
    assert len(made) == 2
    await client.list_files(council="sshrc", fiscal_year=2024)
    assert len(made) == 3


async def test_a_search_over_more_parsed_rows_than_a_call_holds_is_refused(portal, monkeypatch):
    # The two NSERC fixtures declare 15,603 and 2,900 bytes: 25.9 KB of parsed rows at 1.4.
    monkeypatch.setattr(constants, "MAX_PARSED_BYTES_PER_CALL", 20_000)
    with pytest.raises(InvalidInput, match=r"would hold about \d+ MB of parsed rows in memory"):
        await client.search(councils=["nserc"], fiscal_year=2019, fiscal_year_to=2025)
    with pytest.raises(InvalidInput, match="garderait environ"):
        await client.search(councils=["nserc"], fiscal_year=2019, fiscal_year_to=2025, lang="fr")
    # Nothing was read: only the one-byte probes that give the sizes.
    asked = [r.headers["range"] for r in portal.get_requests() if "opendata" in str(r.url)]
    assert set(asked) == {"bytes=0-0"}
    # The limit counts bytes, not years: one small file of the same call is fine.
    result = await client.search(councils=["nserc"], fiscal_year=2019)
    assert result.totals.payment_rows


async def test_a_search_with_team_files_over_the_limit_is_refused(portal, monkeypatch):
    # Each NSERC or SSHRC year read with include_team is two more downloads.
    monkeypatch.setattr(constants, "MAX_TEAM_FILES_PER_CALL", 2)
    with pytest.raises(InvalidInput, match=r"include_team reads two more files .* \(4 for this"):
        await client.search(
            councils=["nserc", "sshrc"], fiscal_year=2024, fiscal_year_to=2025, include_team=True
        )
    with pytest.raises(InvalidInput, match="include_team lit deux fichiers de plus"):
        await client.search(
            councils=["nserc", "sshrc"],
            fiscal_year=2024,
            fiscal_year_to=2025,
            include_team=True,
            lang="fr",
        )
    # CIHR's team is in its workbook: no extra file, no refusal.
    result = await client.search(councils=["cihr"], include_team=True, limit=2)
    assert result.awards


async def test_a_404_for_a_team_file_is_not_kept_as_no_file(portal, served):
    co_applicants = served[_url("nserc", "2025 Co-Applicants")]
    co_applicants.status = 404
    asked = {"councils": ["nserc"], "award_id": "586753-2023", "include_team": True}
    first = await client.search(**asked)
    assert first.awards[0].co_applicants is None
    assert "No file for co_applicants of NSERC 2025-26" in (first.provenance.limits or "")
    # The file answers again: the 404 was not kept for twelve hours.
    co_applicants.status = None
    second = await client.search(**asked)
    assert second.awards[0].co_applicants


async def test_the_truncation_note_says_what_the_groups_are_ranked_by(portal):
    years = await client.summarize(
        councils=["sshrc"], fiscal_year=2023, fiscal_year_to=2024, group_by="fiscal_year", top_n=1
    )
    assert [g.key for g in years.groups] == ["2024-25"]
    assert "the newest 1 of 3 fiscal years" in (years.provenance.limits or "")
    assert "by amount paid" not in (years.provenance.limits or "")
    programs = await client.summarize(
        councils=["sshrc"], fiscal_year=2024, group_by="program", top_n=1
    )
    assert "the top 1 of" in (programs.provenance.limits or "")
    assert "groups by amount paid" in (programs.provenance.limits or "")
    in_french = await client.summarize(
        councils=["sshrc"],
        fiscal_year=2023,
        fiscal_year_to=2024,
        group_by="fiscal_year",
        top_n=1,
        lang="fr",
    )
    assert "l'exercice le plus récent sur 3" in (in_french.provenance.limits or "")


# Several server processes, one folder -----------------------------------------------
#
# Every stdio MCP client starts a server of its own, and they all share the cache folder.
# Two threads, each with an event loop of its own, stand in for two processes: they share no
# asyncio lock, and the operating-system locks conflict between them as between processes.


async def _in_another_loop(coro):
    return await asyncio.to_thread(asyncio.run, coro)


def test_the_operating_system_lock_is_exclusive_between_two_openings_of_a_file(tmp_path):
    first = store._OsLock(tmp_path / "x.lock")
    second = store._OsLock(tmp_path / "x.lock")
    assert first.try_acquire() is True
    assert second.try_acquire() is False
    first.release()
    assert second.try_acquire() is True
    second.release()


async def test_two_server_processes_never_read_one_host_at_once(
    portal, served, activity, monkeypatch
):
    monkeypatch.setattr(constants, "CHUNK_BYTES", 900)
    first, second = await _entry("nserc", 2025), await _entry("nserc", 2019)
    served[first.url].delay = served[second.url].delay = 0.002
    deadline = store.new_deadline()
    await asyncio.gather(
        _in_another_loop(store.ensure(first.url, deadline, "en")),
        _in_another_loop(store.ensure(second.url, deadline, "en")),
    )
    # Each process has its own host lock in memory: only the one on disk keeps the host to
    # one request at a time.
    assert activity.peak[NSERC_HOST] == 1
    assert not any(activity.active.values())
    assert [p.name.endswith(".csv") for p in _stored()] == [True, True]


async def test_the_cross_process_check_can_fail(portal, served, activity, monkeypatch):
    # Without the operating-system lock, the same two readers do overlap on the host.
    monkeypatch.setattr(store, "_try_lock", lambda fd: True)
    monkeypatch.setattr(constants, "CHUNK_BYTES", 900)
    first, second = await _entry("nserc", 2025), await _entry("nserc", 2019)
    served[first.url].delay = served[second.url].delay = 0.002
    deadline = store.new_deadline()
    await asyncio.gather(
        _in_another_loop(store.ensure(first.url, deadline, "en")),
        _in_another_loop(store.ensure(second.url, deadline, "en")),
    )
    assert activity.peak[NSERC_HOST] == 2


async def test_two_server_processes_download_one_file_once(portal, served, monkeypatch):
    monkeypatch.setattr(constants, "CHUNK_BYTES", 900)
    entry = await _entry("nserc", 2025)
    here = served[entry.url]
    here.delay = 0.002
    deadline = store.new_deadline()
    first, second = await asyncio.gather(
        _in_another_loop(store.ensure(entry.url, deadline, "en")),
        _in_another_loop(store.ensure(entry.url, deadline, "en")),
    )
    assert first == second
    # Appends from two writers would interleave in one part file and be kept as complete
    # (the size is right): the second waits for the first and finds the file finished.
    assert first.path.read_bytes() == here.body
    windows = [(a, b) for a, b, guard in here.log if guard]
    assert windows == [(s, min(s + 900, len(here.body)) - 1) for s in range(0, len(here.body), 900)]


# Which year's companion files, and how much a call may take on ----------------------


async def test_the_team_of_a_row_is_looked_for_in_the_files_of_the_year_it_was_read_from(
    portal, served
):
    entry = await _entry("sshrc", 2023)
    loaded, _ = await files.load_awards(entry)
    # The FY2023 file holds a row that states fiscal year 2022: its source file is 2023's.
    assert any(a.fiscal_year == 2022 for a in loaded.awards)
    assert {a.file_year for a in loaded.awards} == {2023}
    result = await client.search(councils=["sshrc"], fiscal_year=2023, include_team=True, limit=50)
    assert any(r.fiscal_year == 2022 for r in result.awards)
    notes = result.provenance.limits or ""
    assert "of SSHRC 2023-24: those lists are null" in notes
    assert "SSHRC 2022-23: those lists" not in notes
    asked = [str(r.url) for r in portal.get_requests()]
    assert not any("2022" in url for url in asked if "PARTNER" in url or "CO-APP" in url)


async def test_a_team_for_a_year_with_no_cihr_workbook_is_not_found_not_a_key_error(portal):
    entries, _ = await files.catalogue()
    with pytest.raises(NotFound, match="No CIHR workbook is listed for 1990-91"):
        await files.load_team("cihr", 1990, entries, "en", store.new_deadline())


# Time ------------------------------------------------------------------------------


def test_the_out_of_time_message_counts_the_calls_a_read_still_needs_in_both_languages():
    url = "https://example.test/f.csv"
    # 31.9 MB left at 330 KB/s in calls of 75 s (24.75 MB each): two more calls.
    with pytest.raises(UpstreamUnavailable) as english:
        store.out_of_time(url, "en", 24_700_000, 56_600_000)
    assert "Read 24.7 of 56.6 MB of" in str(english.value)
    assert "about 2 more calls of that length" in str(english.value)
    with pytest.raises(UpstreamUnavailable) as french:
        store.out_of_time(url, "fr", 24_700_000, 56_600_000)
    spoken = str(french.value).replace("\u202f", " ").replace("\xa0", " ")
    assert "24,7 sur 56,6 Mo de" in spoken and "environ 2 appels de cette durée" in spoken
    with pytest.raises(UpstreamUnavailable, match=r"about 1 more call of that length"):
        store.out_of_time(url, "en", 56_000_000, 56_600_000)
    with pytest.raises(UpstreamUnavailable, match=r"about 3 calls of 75 s from a cold start"):
        store.out_of_time(url, "en")
    assert store._mb(24_700_000) == "24.7" and store._mb(24_700_000, "fr") == "24,7"


def test_parsing_may_run_to_the_tool_timeout_less_a_margin():
    # A call's reading ends 75 s after it began; the tool timeout (120 s) ends 45 s later.
    assert store.parse_deadline(100.0) == 100.0 + 45.0 - constants.PARSE_MARGIN_SECONDS


async def test_parsing_ends_before_the_tool_timeout(portal, monkeypatch):
    async def slow(func, *args):
        await asyncio.sleep(10)

    monkeypatch.setattr(files, "run_parse", slow)
    monkeypatch.setattr(store, "parse_deadline", lambda deadline: time.monotonic() + 0.2)
    started = time.monotonic()
    with pytest.raises(
        UpstreamUnavailable,
        match=r"Reading the rows of \S+NSERC_FY2025_Expenditures\.csv was still under way",
    ):
        await client.search(councils=["nserc"], fiscal_year=2025)
    assert time.monotonic() - started < 3
    # The file is on disk: repeating the call parses it without a new download.
    assert [p.name.endswith(".csv") for p in _stored()] == [True]


async def test_a_wait_cut_short_by_the_calls_own_time_does_not_blame_another_call(
    portal, served, monkeypatch
):
    busy = await _entry("nserc", 2025)
    served[busy.url].stall_from = 0
    holder = asyncio.create_task(client.search(councils=["nserc"], fiscal_year=2025))
    async with asyncio.timeout(5):
        while len(served[busy.url].log) < 3:
            await asyncio.sleep(0.01)
    # Another call holds the host, and this call's own time (0.3 s) is shorter than the
    # wait for a turn (30 s): the time ran out, nobody is blamed.
    monkeypatch.setattr(constants, "LOAD_MAX_SECONDS", 0.3)
    with pytest.raises(UpstreamUnavailable, match="ran out before") as waited:
        await client.search(councils=["nserc"], fiscal_year=2019)
    assert "Another call" not in str(waited.value)
    holder.cancel()
    await asyncio.gather(holder, return_exceptions=True)


# Files in the folder ---------------------------------------------------------------


async def test_a_200_to_a_later_window_is_not_a_changed_file(portal, served, monkeypatch):
    monkeypatch.setattr(constants, "CHUNK_BYTES", 4000)
    entry = await _entry("nserc", 2025)
    here = served[entry.url]
    # From the second window on, the server sends the whole file with a 200: it ignores the
    # range. That is not a file that changed, and it is not asked about again and again.
    here.before = lambda first, last: setattr(here, "ignore_range", first > 0)
    with pytest.raises(UpstreamError, match="did not honour a range request") as caught:
        await client.search(councils=["nserc"], fiscal_year=2025)
    assert "changed" not in str(caught.value)
    assert len(here.log) == 4


async def test_a_file_that_cannot_be_removed_does_not_fail_the_read(portal, served, monkeypatch):
    entry = await _entry("nserc", 2025)
    root = store.cache_dir()
    root.mkdir(parents=True)
    stem = store._stem(entry.url)
    stale_part = root / f"{stem}__20200101T000000__0123456789.csv.part"
    superseded = root / f"{stem}__20190101T000000__aaaaaaaaaa.csv"
    stale_part.write_bytes(b"x" * 10)
    superseded.write_bytes(b"y" * 10)
    real_unlink = Path.unlink

    def in_use(self, *args, **kwargs):
        # Windows: a file a reader holds open cannot be removed.
        if self.name.endswith((".part", ".csv")):
            raise PermissionError(13, "The process cannot access the file")
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", in_use)
    loaded, _ = await files.load_awards(entry)
    assert loaded.path is not None and loaded.path.read_bytes() == served[entry.url].body
    assert stale_part.exists() and superseded.exists()


async def test_pruning_leaves_a_download_another_call_is_writing(portal, served, monkeypatch):
    monkeypatch.setattr(constants, "CHUNK_BYTES", 4000)
    big = await _entry("nserc", 2025)
    other = await _entry("sshrc", 2024)
    served[big.url].stall_from = 4000
    holder = asyncio.create_task(store.ensure(big.url, store.new_deadline(), "en"))
    async with asyncio.timeout(5):
        while len(served[big.url].log) < 3:
            await asyncio.sleep(0.01)
    (part,) = store.cache_dir().glob("*.csv.part")
    assert part.stat().st_size == 4000
    # The download looks idle and the folder is over its cap: both would remove it.
    os.utime(part, (1_600_000_000, 1_600_000_000))
    monkeypatch.setattr(constants, "STORE_MAX_BYTES", 100)
    await store.ensure(other.url, store.new_deadline(), "en")
    assert part.exists() and part.stat().st_size == 4000
    holder.cancel()
    await asyncio.gather(holder, return_exceptions=True)


async def test_a_summary_read_marks_its_file_as_in_use(portal):
    await client.search(councils=["nserc"], fiscal_year=2025)
    (csv_file,) = [p for p in _stored() if p.name.endswith(".csv")]
    os.utime(csv_file, (1_600_000_000, 1_600_000_000))
    await client.search(councils=["nserc"], fiscal_year=2025, include_summary=True, limit=1)
    assert csv_file.stat().st_mtime > time.time() - 60


# Helpers and tools -------------------------------------------------------------------


def test_amounts_years_and_provinces():
    assert text.amount(" $302,000.00 ") == 302000.0
    assert text.amount("24000.0") == 24000.0
    assert text.amount("(1,250)") == -1250.0
    assert text.amount("NA") is None and text.amount("") is None and text.amount("NaN") is None
    assert text.amount(None) is None and text.amount("inf") is None
    assert text.year("202526") == 2025 and text.year("2025.0") == 2025 and text.year("x") is None
    assert text.fiscal_label(1999) == "1999-00"
    assert text.province_code("YK") == "YT"
    assert text.province_code("Terre-Neuve et Labrador") == "NL"
    assert text.province_code("Other in Canada") is None
    assert text.clean("No title - Aucun titre") == "" and text.clean(" a\n b ") == "a b"


async def test_tools_pass_their_arguments_and_language_through(portal):
    listed = await research_awards_list_files(council="sshrc", lang="fr")
    assert listed.provenance.lang == "fr" and listed.count == 9
    found = await research_awards_search(councils=["sshrc"], query="housing", lang="fr")
    assert found.totals.payment_rows == 2
    assert found.provenance.source == "research_awards"
    summary = await research_awards_summarize(group_by="institution", councils=["sshrc"])
    assert summary.groups[0].key == "Université de Montréal"
    with pytest.raises(InvalidInput, match="Entrée invalide"):
        await research_awards_search(recipient="?", lang="fr")


@pytest.mark.parametrize(
    "tool", [research_awards_list_files, research_awards_search, research_awards_summarize]
)
def test_docstrings_have_use_for_and_bilingual_keywords(tool):
    doc = tool.__doc__ or ""
    assert "Use for:" in doc and "Keywords:" in doc and "Mots-clés :" in doc
    keywords = doc.split("Keywords:")[1].split("Mots-clés :")[0]
    assert len([k for k in keywords.replace(".", "").split(",") if k.strip()]) >= 8
    mots = doc.split("Mots-clés :")[1]
    assert len([k for k in mots.replace(".", "").split(",") if k.strip()]) >= 8
    assert len(doc.split()) <= 215
