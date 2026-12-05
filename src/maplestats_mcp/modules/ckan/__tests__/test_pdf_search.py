"""ckan_search_pdf: find a phrase in a PDF resource and return the lines around it.

The fixture holds the text of pages 9 and 14 of the Government of Alberta 2025-26
annual report as pypdf extracted it from the live file on 2026-12-05 (a summary page
and a ten-year table); the test writes those lines into a small PDF, so the search
runs over a real PDF without the 275 KB of fonts the original pages carry.
"""

from __future__ import annotations

import io
import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from maplestats_mcp.modules.ckan import pdf_search
from maplestats_mcp.shared.errors import InvalidInput

_LINES = json.loads(
    (Path(__file__).parent / "fixtures" / "ab_annual_report_2025_26_lines.json").read_text(
        encoding="utf-8"
    )
)["pages"]
RES = "3d001693-e3c4-47ac-824c-604440df2eb0"
PKG = "7714457c-7527-443a-a7db-dd8c1c8ead86"
URL = (
    f"https://open.alberta.ca/dataset/{PKG}/resource/{RES}/download/goa-annual-report-2025-2026.pdf"
)


def _ok(result: object) -> dict[str, object]:
    return {"success": True, "result": result}


def _escape(text: str) -> bytes:
    raw = text.encode("cp1252", errors="replace")
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _pdf(pages: Sequence[Sequence[str]]) -> bytes:
    """A PDF writing each line as its own text object, one page per list."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    kids = []
    for lines in pages:
        text = b"".join(
            b"BT /F1 7 Tf 20 %d Td (%s) Tj ET\n" % (1180 - 12 * i, _escape(line))
            for i, line in enumerate(lines)
        )
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(text), text))
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 900 1200] "
            b"/Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>" % len(objects)
        )
        kids.append(b"%d 0 R" % len(objects))
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(kids), len(kids))
    body = io.BytesIO()
    body.write(b"%PDF-1.4\n")
    offsets = []
    for number, obj in enumerate(objects, start=1):
        offsets.append(body.tell())
        body.write(b"%d 0 obj\n%s\nendobj\n" % (number, obj))
    xref = body.tell()
    body.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        body.write(b"%010d 00000 n \n" % offset)
    body.write(b"trailer\n<< /Size %d /Root 1 0 R >>\n" % (len(objects) + 1))
    body.write(b"startxref\n%d\n%%%%EOF\n" % xref)
    return body.getvalue()


def _mock(httpx_mock, body: bytes, fmt: str = "PDF") -> None:
    resource: dict[str, Any] = {
        "id": RES,
        "package_id": PKG,
        "name": "Government of Alberta 2025-26 Annual Report",
        "format": fmt,
        "url": URL,
        "size": len(body),
    }
    package = {
        "id": PKG,
        "name": "2291-6431",
        "title": "Government of Alberta annual report",
        "organization": {
            "id": "o",
            "name": "treasury-board-and-finance",
            "title": "Treasury Board and Finance",
        },
        "license_id": "OGL-AB",
        "license_title": "Open Government Licence - Alberta",
        "resources": [resource],
    }
    httpx_mock.add_response(url=re.compile(r".*/action/resource_show\?.*"), json=_ok(resource))
    httpx_mock.add_response(url=re.compile(r".*/action/package_show\?.*"), json=_ok(package))
    httpx_mock.add_response(url=URL, content=body, headers={"Content-Length": str(len(body))})


async def test_a_table_row_comes_back_with_its_figures(httpx_mock):
    # A blank third page stands for a scanned page with no text layer.
    _mock(httpx_mock, _pdf([*_LINES, []]))
    result = await pdf_search.search_pdf("ab", RES, "TOTAL REVENUE", context_lines=1)
    assert result.pages_total == 3
    assert result.pages_searched == 3
    assert result.pages_without_text == [3]
    pages = [h.page for h in result.hits]
    assert 1 in pages and 2 in pages
    joined = [" ".join(h.lines) for h in result.hits]
    assert any("Total Revenue was $79.8 billion" in j for j in joined)
    assert any("Total revenue 74,138 79,750 82,464" in j for j in joined)
    assert all(h.url == f"{URL}#page={h.page}" for h in result.hits)
    assert result.source.licence_title == "Open Government Licence - Alberta"
    assert result.provenance.limits and "no text layer" in result.provenance.limits


async def test_a_phrase_split_over_two_lines_and_a_page_range(httpx_mock):
    _mock(httpx_mock, _pdf(_LINES))
    first = _LINES[0]
    at = next(i for i, line in enumerate(first) if line.startswith("$5.6 billion increase"))
    # The end of one line and the start of the next, written as one phrase.
    phrase = " ".join(first[at].split()[-2:] + first[at + 1].split()[:2])
    result = await pdf_search.search_pdf("ab", RES, phrase, pages="1", context_lines=0)
    assert result.pages_searched == 1
    assert [h.lines for h in result.hits] == [first[at : at + 2]]


async def test_limit_and_argument_checks(httpx_mock):
    _mock(httpx_mock, _pdf(_LINES))
    result = await pdf_search.search_pdf("ab", RES, "revenue", limit=1)
    assert len(result.hits) == 1
    assert result.more_hits is True
    assert result.total_hits > 1
    with pytest.raises(InvalidInput):
        await pdf_search.search_pdf("ab", RES, "x")
    with pytest.raises(InvalidInput):
        await pdf_search.search_pdf("ab", RES, "revenue", pages="5-2")
    with pytest.raises(InvalidInput):
        await pdf_search.search_pdf("ab", RES, "revenue", context_lines=11)


async def test_a_file_that_is_not_a_pdf_is_refused(httpx_mock):
    _mock(httpx_mock, b"Year,Revenue\n2025,79750\n", fmt="CSV")
    with pytest.raises(InvalidInput, match="not a PDF"):
        await pdf_search.search_pdf("ab", RES, "revenue")


def test_folding_ignores_case_accents_and_spaces():
    assert pdf_search.fold("  Recettes  TOTALES\névaluées ") == "recettes totales evaluees"
    assert pdf_search.parse_pages("1-3, 7") == [(1, 3), (7, 7)]
    assert pdf_search.parse_pages(None) is None
