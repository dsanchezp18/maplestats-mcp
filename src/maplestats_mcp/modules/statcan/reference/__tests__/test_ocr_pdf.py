"""statcan_reference_get_section_text reads scanned PDF pages by OCR, within its caps.

The render-and-read step (PDFium and Tesseract) is replaced by canned text, so these
tests need neither; tests/test_shared_ocr_engine.py reads a real scan with the real
engine. The PDFs are hand-built (tests/pdf_builder.py): a page that is one image and
has no text layer, as a scanner writes it.
"""

from __future__ import annotations

import pytest

from maplestats_mcp.modules.statcan.reference import client, scans
from maplestats_mcp.shared import ocr
from tests.pdf_builder import BlankPage, TextPage, build_pdf, scan

URL = "https://www150.statcan.gc.ca/n1/pub/15-203-x/15-203-x1999000-eng.pdf"
ENGINE = ocr.Engine("/usr/bin/tesseract", "5.5", "eng+fra")
PROSE = TextPage(["This page carries more than twenty-five characters of running text."])
TOOL = "statcan_reference:get_section_text"


@pytest.fixture(autouse=True)
def _ocr_off_unless_a_test_turns_it_on(monkeypatch):
    monkeypatch.delenv("MAPLE_OCR", raising=False)
    ocr.reset()


@pytest.fixture
def engine(monkeypatch) -> list[int]:
    """An engine that works: the pages it was asked to read are recorded."""
    monkeypatch.setattr(ocr, "status", lambda lang="en": ocr.Status(ENGINE))
    calls: list[int] = []

    def read(body, number, engine, dpi, wait, memory_mb):
        calls.append(number)
        return ocr._Recognised(
            f"Compte rendu page {number}\n\nElectoral Division Arthur 2,716", 93.2, dpi
        )

    monkeypatch.setattr(ocr, "_read_page", read)
    return calls


def _plain(text: str) -> str:
    return text.replace("\xa0", " ")


async def _read(httpx_mock, pages, **kwargs):
    httpx_mock.add_response(url=URL, content=build_pdf(pages), is_reusable=True)
    return await client.get_section_text(URL, **kwargs)


async def test_more_than_ten_pages_asked_for_reads_ten(httpx_mock, engine):
    result = await _read(httpx_mock, [scan()] * 12, page_selector="1-12")
    assert engine == list(range(1, 11)) and result.ocr_pages == list(range(1, 11))
    assert "pages 11-12 not read, pass pages='11-12'" in (result.provenance.limits or "")


async def test_a_page_section_reads_only_that_page(httpx_mock, engine):
    result = await _read(httpx_mock, [scan()] * 6, section="page=4")
    assert engine == [4] and result.ocr_pages == [4]
    assert "Compte rendu page 4" in result.sections[0].text


async def test_a_bookmark_section_reads_the_scans_it_spans(httpx_mock, engine):
    import io

    from pypdf import PdfWriter

    writer = PdfWriter(clone_from=io.BytesIO(build_pdf([scan()] * 6)))
    writer.add_outline_item(title="Part one", page_number=0)
    writer.add_outline_item(title="Part two", page_number=3)
    out = io.BytesIO()
    writer.write(out)
    httpx_mock.add_response(url=URL, content=out.getvalue(), is_reusable=True)
    result = await client.get_section_text(URL, section="Part two")
    assert engine == [4, 5, 6] and result.ocr_pages == [4, 5, 6]


async def test_a_query_searches_the_text_of_the_pages_read(httpx_mock, engine):
    result = await _read(httpx_mock, [scan()] * 3, query="electoral division arthur")
    assert result.ocr_pages == [1, 2, 3]
    assert result.sections and "Electoral Division Arthur" in result.sections[0].text


async def test_auto_reads_scans_only_and_pages_names_a_page_with_text(httpx_mock, engine):
    result = await _read(httpx_mock, [PROSE, scan(), scan(), BlankPage()])
    assert engine == [2, 3] and result.ocr_pages == [2, 3]
    # The blank page is no scan: counted as without text, not read.
    assert result.pages_without_text == 3
    asked = await client.get_section_text(URL, page_selector="1")
    assert asked.ocr_pages == [] and engine == [2, 3]
    assert "Page 1 has a text layer, so OCR did not read it (ocr='force' reads it anyway)." in (
        asked.provenance.limits or ""
    )


async def test_a_few_scanned_pages_among_text_pages_are_not_read_unasked(httpx_mock, engine):
    # 15-203-X has 5 image pages among 277: reading them first would cost seconds and
    # put chart text in the search.
    result = await _read(httpx_mock, [PROSE] * 6 + [scan()])
    assert engine == [] and result.ocr_pages == [] and result.pages_without_text == 1
    limits = result.provenance.limits or ""
    assert (
        "Page 7 is scanned, too few among the pages with text to be read by OCR unasked: "
        "pass pages='7' to read it."
    ) in limits
    french = await client.get_section_text(URL, lang="fr")
    assert "La page 7 est numérisée, trop peu nombreuses parmi les pages avec texte" in _plain(
        french.provenance.limits or ""
    )
    assert "passez pages='7' pour la lire" in _plain(french.provenance.limits or "")
    # Asked for by number, or by section, it is read.
    by_pages = await client.get_section_text(URL, page_selector="7")
    assert by_pages.ocr_pages == [7]
    by_section = await client.get_section_text(URL, section="page=7")
    assert by_section.ocr_pages == [7] and engine == [7]


async def test_force_reads_a_page_that_has_text_and_replaces_its_text(httpx_mock, engine):
    result = await _read(httpx_mock, [PROSE, scan()], ocr="force", page_selector="1")
    assert engine == [1] and result.ocr_pages == [1]
    text = result.sections[0].text
    # The page's title is its first line as extracted; its body is the OCR text.
    body = text.split("\n\n", 1)[1]
    assert "Compte rendu page 1" in body and "running text" not in body
    # Page 2 was not asked for and is still an image.
    assert "[Page 2 has no text layer" in text


async def test_force_without_pages_reads_the_first_five(httpx_mock, engine):
    result = await _read(httpx_mock, [PROSE] * 7, ocr="force")
    assert engine == [1, 2, 3, 4, 5] and result.ocr_pages == [1, 2, 3, 4, 5]
    assert "pages 6-7 not read, pass pages='6-7'" in (result.provenance.limits or "")


async def test_a_text_pdf_is_not_read_by_ocr(httpx_mock, engine):
    result = await _read(httpx_mock, [PROSE, PROSE])
    assert engine == [] and result.ocr_pages == [] and result.provenance.caveats == []


async def test_get_publication_points_to_ocr_for_scanned_pages(httpx_mock):
    httpx_mock.add_response(url=URL, content=build_pdf([scan(), PROSE]))
    result = await client.get_publication(URL)
    assert (
        "statcan_reference_get_section_text(publication, section='page=N') reads scanned pages"
        in (result.provenance.limits or "")
    )


# --- scans.py on its own ---------------------------------------------------------------


async def _scan_two_pages(
    monkeypatch, *, spent: float, lang: str, stop_at: int | None = None, in_page: bool = True
):
    monkeypatch.setattr(ocr, "status", lambda lang="en": ocr.Status(ENGINE))

    def read(body, number, engine, dpi, wait, memory_mb):
        if number == stop_at:
            # The budget ended while this page was being read, or (in_page False) before
            # the work on it began.
            raise ocr._Stop("time", in_page=in_page)
        return ocr._Recognised(f"Compte rendu page {number}", 90.0, dpi)

    monkeypatch.setattr(ocr, "_read_page", read)
    pdf_bytes = build_pdf([scan(), scan()])
    document = client.pdf.extract(pdf_bytes, URL, max_pages=400, max_chars=10**6, seconds=60.0)

    async def body() -> bytes:
        return pdf_bytes

    return await scans.read_scans(
        document,
        URL,
        body,
        mode="auto",
        selected=None,
        scope=None,
        spent=spent,
        lang=lang,
        context=TOOL,
    )


async def test_ocr_that_runs_out_of_time_inside_the_first_page_does_not_say_it_never_started(
    monkeypatch,
):
    # The budget ends while page 1 is being read: OCR did start, and read nothing.
    result = await _scan_two_pages(monkeypatch, spent=0.0, lang="en", stop_at=1)
    assert result.ocr_pages == []
    note = result.limits[0]
    assert "did not start" not in note
    assert "page 1" in note and "40 s" in note and "ran out" in note
    assert "pages=" in note
    # No page was read, so nothing came from the cache.
    assert result.cached is False


async def test_a_budget_gone_before_the_first_page_began_does_not_say_it_was_reading_it(
    monkeypatch,
):
    # The wait for the engine used the time: page 1 was never drawn or read.
    result = await _scan_two_pages(monkeypatch, spent=0.0, lang="en", stop_at=1, in_page=False)
    assert result.ocr_pages == []
    note = result.limits[0]
    assert "while it was reading" not in note and "did not start" not in note
    assert "ran out before it could start reading page 1" in note
    assert "40 s" in note and "pages=" in note
    assert result.cached is False


async def test_ocr_that_never_starts_for_want_of_time_is_not_a_cached_answer(monkeypatch):
    # The time was spent before OCR began (45 s of 40 s): the wording stays as it was.
    result = await _scan_two_pages(monkeypatch, spent=45.0, lang="en")
    assert "OCR did not start: reading the PDF's text used the 40 s allowed." in result.limits[0]
    assert result.cached is False
    french = await _scan_two_pages(monkeypatch, spent=45.0, lang="fr")
    assert "n'a pas démarré" in french.limits[0]


def test_page_numbers_of_a_section():
    document = client.pdf.extract(
        build_pdf([PROSE, scan(), PROSE]), URL, max_pages=400, max_chars=10**6, seconds=60.0
    )
    assert scans.section_pages(document.page.blocks) == [1, 2, 3]
    heading = next(h for h in document.page.headings if h.anchor == "page=2")
    blocks = client.pages.section_blocks(document.page, heading)
    assert scans.section_pages(blocks) == [2]
