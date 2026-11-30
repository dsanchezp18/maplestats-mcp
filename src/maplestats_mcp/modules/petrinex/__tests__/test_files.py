"""The nested zip and what is refused: bodies the live API could serve with HTTP 200."""

from __future__ import annotations

import asyncio
import io
import zipfile

import pytest

from maplestats_mcp.modules.petrinex import constants, files
from maplestats_mcp.modules.petrinex.__tests__.helpers import build_download, fixture, months
from maplestats_mcp.modules.petrinex.files import check_download, infra_url, open_csv, volume_url
from maplestats_mcp.shared import csv_files, file_download
from maplestats_mcp.shared.errors import TooLarge, UpstreamError

CONTEXT = "petrinex AB"


def ab_download() -> bytes:
    return build_download("Vol_2026-09-AB", fixture("ab_vol_2026-09.csv"))


def test_urls_follow_the_documented_pattern():
    # https://www.petrinex.gov.ab.ca/publicdata/API/Files/{Jurisdiction}/{Vol|Infra}/{name}/CSV
    assert volume_url("SK", "2026-09") == (
        "https://www.petrinex.gov.ab.ca/publicdata/API/Files/SK/Vol/2026-09/CSV"
    )
    assert infra_url("AB", "Facility Infrastructure") == (
        "https://www.petrinex.gov.ab.ca/publicdata/API/Files/AB/Infra/Facility%20Infrastructure/CSV"
    )


def test_the_file_cap_is_the_shared_one_and_has_not_been_raised():
    assert constants.FILE_MAX_BYTES == csv_files.MAX_FILE_BYTES == 40 * 1024 * 1024


def test_open_csv_reads_the_zip_inside_the_zip():
    with open_csv(ab_download(), CONTEXT) as rows:
        everything = list(rows)
    header, data = everything[0], everything[1:]
    assert header == list(constants.VOLUME_COLUMNS)
    # 25 real rows, then the blank line every real file ends with.
    assert len(data) == 26
    assert data[-1] == []
    assert data[0][3] == "ABBT0051211"


def test_check_download_accepts_a_real_layout():
    check_download(ab_download(), CONTEXT, constants.VOLUME_COLUMNS)


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"<!DOCTYPE html><html><body>Server Error 404</body></html>",
        b'{"Message":"Requested resource doesn\'t exist."}',
    ],
    ids=["empty", "web page", "json message"],
)
def test_a_body_that_is_not_a_zip_is_an_upstream_error(body):
    with pytest.raises(UpstreamError):
        check_download(body, CONTEXT, constants.VOLUME_COLUMNS)


def test_a_truncated_download_is_an_upstream_error():
    body = ab_download()
    with pytest.raises(UpstreamError, match="complete Petrinex zip"):
        check_download(body[: len(body) // 2], CONTEXT, constants.VOLUME_COLUMNS)


def test_a_zip_without_the_inner_csv_zip_is_an_upstream_error():
    flat = io.BytesIO()
    with zipfile.ZipFile(flat, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("Vol_2026-09-AB.CSV", fixture("ab_vol_2026-09.csv"))
    with pytest.raises(UpstreamError, match="expected one .csv.zip member"):
        check_download(flat.getvalue(), CONTEXT, constants.VOLUME_COLUMNS)


def test_a_header_missing_a_column_this_module_reads_is_named():
    text = fixture("ab_vol_2026-09.csv").replace("ProrationFactor,", "", 1)
    body = build_download("Vol_2026-09-AB", text)
    with pytest.raises(UpstreamError, match="ProrationFactor"):
        check_download(body, CONTEXT, constants.VOLUME_COLUMNS)


def test_text_that_is_not_utf8_is_an_upstream_error():
    # The real files decode strictly as UTF-8; a change of encoding must not turn names into
    # garbage quietly.
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "Vol.CSV", "ProductionMonth,OperatorName\r\n2026-09,CAF\xc9\r\n".encode("latin-1")
        )
    outer = io.BytesIO()
    with zipfile.ZipFile(outer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("Vol.csv.zip", inner.getvalue())
    with pytest.raises(UpstreamError, match="not UTF-8"):
        check_download(outer.getvalue(), CONTEXT, ("ProductionMonth",))


def test_a_file_that_inflates_past_the_ceiling_is_refused_not_read(monkeypatch):
    monkeypatch.setattr(constants, "MAX_INFLATED_BYTES", 2_000)
    with pytest.raises(TooLarge, match="inflates past"), open_csv(ab_download(), CONTEXT) as rows:
        list(rows)


def test_an_inner_archive_over_the_file_cap_is_refused(monkeypatch):
    monkeypatch.setattr(constants, "FILE_MAX_BYTES", 1_000)
    with pytest.raises(TooLarge, match="inner archive"):
        check_download(ab_download(), CONTEXT, constants.VOLUME_COLUMNS)


# --- one request to the host at a time -----------------------------------------------------
# The limiter only spaces the starts of requests; a download outlasts the spacing, so two
# calls in flight used to hold two large downloads on Petrinex's host at once.


async def test_a_probe_and_a_download_wait_while_another_request_holds_the_host(serve):
    server = serve(months("AB", "2026-10", "2026-09"))
    async with files.host_lock():
        probe = asyncio.create_task(files.month_exists("AB", "2026-10", context=CONTEXT))
        download = asyncio.create_task(
            files.fetch_file(volume_url("AB", "2026-09"), constants.VOLUME_COLUMNS, context=CONTEXT)
        )
        await asyncio.sleep(0.05)
        assert server.requests == []
        assert not probe.done()
        assert not download.done()
    assert await probe is True
    _, cached = await download
    assert cached is False
    assert sorted(server.requests) == ["AB/Vol/2026-09/CSV", "AB/Vol/2026-10/CSV"]


async def test_two_downloads_started_together_never_overlap(monkeypatch):
    running = 0
    peak = 0

    async def slow_download(url, **_kwargs):
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0.02)
        running -= 1
        return file_download.Downloaded(
            body=ab_download(), final_url=url, content_type="application/x-zip-compressed"
        )

    monkeypatch.setattr(file_download, "download", slow_download)
    results = await asyncio.gather(
        *(
            files.fetch_file(volume_url(code, "2026-09"), constants.VOLUME_COLUMNS, context=CONTEXT)
            for code in ("AB", "SK")
        )
    )
    assert peak == 1
    assert [cached for _, cached in results] == [False, False]
