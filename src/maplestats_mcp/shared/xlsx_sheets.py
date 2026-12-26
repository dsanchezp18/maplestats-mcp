"""Read `.xlsx` workbooks sheet by sheet as published text, for agency tables.

Agency workbooks (BC Stats, provincial statistics bureaus) are laid out for
people: title rows above the table, two- and three-row column headers, years
across columns. Nothing here reshapes them; a sheet comes back as rows of
text with a guessed header row, so the caller sees what the agency published.
nl_stats keeps its own copy of the same cell and header logic (it also reads
legacy `.xls`) and is left as is.
"""

from __future__ import annotations

import io
import re
import warnings
import zipfile
from collections.abc import Iterator
from datetime import date, datetime
from typing import Any

from maplestats_mcp.shared.errors import InvalidInput
from maplestats_mcp.shared.executor import check_deadline
from maplestats_mcp.shared.file_download import TooLarge
from maplestats_mcp.shared.fr_typography import call_error
from maplestats_mcp.shared.i18n import fr_number

# A header row is the first of the first rows with this many filled cells.
HEADER_MIN_CELLS = 3
HEADER_SEARCH_ROWS = 30
# Declared sheet sizes above this are formatting, not data (see fix_dimensions).
SUSPICIOUS_SHEET_CELLS = 10_000_000
# Caps on the uncompressed XML a workbook's ZIP declares (check_inflated_size).
# Most readers cap downloads at 40 MB (ab_opendata, bc_stats, ckan); spreadsheet
# XML compresses about 5-10 times, so 400 MB in total admits any workbook those
# caps let through while refusing a ZIP bomb. The parts openpyxl loads whole
# (sharedStrings above all) parse at about 1 MB/s in the worst case (millions
# of one-character strings), so 32 MB keeps that unstoppable load near half the
# 60 s parse budget; the shared strings of ordinary agency tables, mostly
# numbers, run to a few MB, and a whole 20-40 MB workbook passes.
XLSX_MAX_INFLATED_BYTES = 400 * 1024 * 1024
XLSX_MAX_PART_BYTES = 32 * 1024 * 1024
# The members openpyxl parses whole inside load_workbook (plus xl/theme/*).
_WHOLE_PARTS = frozenset({"xl/sharedStrings.xml", "xl/styles.xml", "xl/workbook.xml"})


# In a number format, a quoted or escaped % is only printed; a bare one also multiplies
# the stored number by 100.
_FORMAT_LITERAL = re.compile(r'"[^"]*"|\\.')


def percent_text(value: Any, number_format: str | None) -> str | None:
    """A number Excel shows as a percentage, as shown: 0.147 is "14.7%". Else None.

    The file stores the fraction, so without the sign a rate of 14.7% was read as 0.147
    (Newfoundland and Labrador's tables, 2026-12-25). Digits are the stored ones, less
    floating-point noise.
    """
    if not number_format or "%" not in number_format:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    if "%" not in _FORMAT_LITERAL.sub("", number_format):
        return None
    shown = float(f"{value * 100:.12g}")
    return f"{int(shown) if shown.is_integer() else shown}%"


def sheet_rows(worksheet: Any) -> Iterator[list[Any]]:
    """A read-only sheet's values row by row, percentages as `percent_text` writes them."""
    for row in worksheet.iter_rows():
        yield [
            c.value
            if not isinstance(c.value, int | float)
            else (percent_text(c.value, c.number_format) or c.value)
            for c in row
        ]


def xls_value(book: Any, cell: Any) -> Any:
    """An .xls cell's value, a percentage as `percent_text` writes it.

    Needs a book opened with formatting_info=True.
    """
    if cell.ctype != 2 or cell.xf_index is None:  # 2: xlrd.XL_CELL_NUMBER
        return cell.value
    number_format = book.format_map.get(book.xf_list[cell.xf_index].format_key)
    return percent_text(cell.value, number_format and number_format.format_str) or cell.value


def xls_filled_rows(sheet: Any) -> int:
    """Rows up to the last with content: with formatting_info, formatted blanks count too."""
    for r in range(sheet.nrows - 1, -1, -1):
        if any(kind not in (0, 6) for kind in sheet.row_types(r)):  # empty, blank
            return r + 1
    return 0


def cell_text(value: Any) -> str:
    """One cell as text: whole floats lose the `.0`, dates are ISO, blanks are ''."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() and abs(value) < 1e15 else repr(value)
    if isinstance(value, datetime):
        return value.isoformat(sep=" ") if value.time() else value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return " ".join(str(value).split())


def trim_rows(rows: list[list[str]]) -> list[list[str]]:
    """Drop trailing empty rows and columns, and pad every row to one width."""
    while rows and not any(rows[-1]):
        rows.pop()
    width = max((max((i for i, c in enumerate(r) if c), default=-1) + 1 for r in rows), default=0)
    return [r[:width] + [""] * (width - len(r[:width])) for r in rows]


def check_inflated_size(body: bytes) -> None:
    """Refuse a workbook whose ZIP members declare more XML than is safe to load.

    The download caps bound compressed bytes only, and openpyxl reads the
    shared strings (and styles, workbook) parts whole inside load_workbook,
    before any row, so no parse deadline check fires and the worker thread
    cannot be stopped. A reviewer's 88 KB file with a 34 MB sharedStrings
    part (2,000,000 strings) held a worker for 36 s. Declared sizes are a
    real bound: zipfile stops reading a member at its declared size.
    """
    try:
        members = zipfile.ZipFile(io.BytesIO(body)).infolist()
    except zipfile.BadZipFile:
        return  # Not a ZIP; openpyxl raises its own error for that.
    total = sum(m.file_size for m in members)
    # Worksheets stream row by row under the deadline, and media, embeddings and
    # pivot caches are never parsed, so only the parts openpyxl loads whole get
    # the tight per-member cap. The total cap still covers every member.
    whole = [m for m in members if m.filename in _WHOLE_PARTS or m.filename.startswith("xl/theme/")]
    biggest = max(whole, key=lambda m: m.file_size, default=None)
    if total > XLSX_MAX_INFLATED_BYTES or (
        biggest is not None and biggest.file_size > XLSX_MAX_PART_BYTES
    ):
        part = f" ({biggest.filename}: {biggest.file_size:,} bytes)" if biggest else ""
        part_fr = (
            f" ({biggest.filename} : {fr_number(biggest.file_size)} octets)" if biggest else ""
        )
        raise call_error(
            TooLarge,
            f"the workbook unpacks to {total:,} bytes of XML{part}, over this server's "
            f"limit of {XLSX_MAX_INFLATED_BYTES:,} in total and {XLSX_MAX_PART_BYTES:,} "
            "for one shared part. Download the file from the portal and open it locally, "
            "or pick a CSV version of the same table if the portal has one.",
            f"le classeur se décompresse en {fr_number(total)} octets de XML{part_fr}, au-delà "
            f"de la limite du serveur ({fr_number(XLSX_MAX_INFLATED_BYTES)} au total et "
            f"{fr_number(XLSX_MAX_PART_BYTES)} pour une partie partagée). Téléchargez le fichier "
            "depuis le portail et ouvrez-le localement, ou prenez une version CSV du même "
            "tableau si le portail en a une.",
        )


def open_workbook(body: bytes) -> Any:
    """A read-only, values-only openpyxl workbook over the file's bytes."""
    # openpyxl takes ~0.7 s to import, so it loads on first use.
    from openpyxl import load_workbook

    check_inflated_size(body)
    with warnings.catch_warnings():
        # Agency workbooks carry print-area names openpyxl cannot set; harmless for reading.
        warnings.simplefilter("ignore", UserWarning)
        return load_workbook(io.BytesIO(body), read_only=True, data_only=True)


def fix_dimensions(sheet: Any) -> None:
    """Re-read a sheet whose declared <dimension> cannot be trusted.

    Two writer bugs, both confirmed live:

    - a lone A1 on a full sheet, so openpyxl yields one row;
    - an inflated range from formatted blank cells: the NWT traffic workbook
      declares 65,536 rows by 16,217 columns for about 9,800 rows of 109, and
      openpyxl pads every row to the declared width, so one pass took 250 s
      (7.5 s once the dimensions were reset).

    Resetting is not free: a sheet with millions of styled empty rows (a 3.8 MB
    workbook of 30 real rows) takes 10 s per pass, so ordinary dimensions are
    kept.
    """
    rows, columns = sheet.max_row or 0, sheet.max_column or 0
    if (rows <= 1 and columns <= 1) or rows * columns > SUSPICIOUS_SHEET_CELLS:
        sheet.reset_dimensions()


def sheet_dimensions(body: bytes) -> list[tuple[str, int | None, int | None]]:
    """Sheet names with the row and column counts the file declares (None if absent)."""
    workbook = open_workbook(body)
    try:
        return [(ws.title, ws.max_row, ws.max_column) for ws in workbook.worksheets]
    finally:
        workbook.close()


def read_sheet(body: bytes, sheet: str, max_rows: int) -> tuple[list[list[str]], bool]:
    """Rows of one sheet as text, capped at `max_rows`; the flag says rows were cut."""
    workbook = open_workbook(body)
    try:
        if sheet not in workbook.sheetnames:
            raise call_error(
                InvalidInput,
                f"No sheet {sheet!r}; sheets are {workbook.sheetnames}.",
                f"Aucune feuille {sheet!r} ; les feuilles sont {workbook.sheetnames}.",
            )
        rows: list[list[str]] = []
        capped = False
        worksheet = workbook[sheet]
        fix_dimensions(worksheet)
        for raw in sheet_rows(worksheet):
            if len(rows) >= max_rows:
                capped = True
                break
            if len(rows) % 100 == 0:
                check_deadline()
            rows.append([cell_text(c) for c in raw])
        return trim_rows(rows), capped
    finally:
        workbook.close()


def guess_header(rows: list[list[str]]) -> int | None:
    """0-based index of the first row with at least three filled cells."""
    for index, row in enumerate(rows[:HEADER_SEARCH_ROWS]):
        if sum(1 for cell in row if cell) >= HEADER_MIN_CELLS:
            return index
    return None
