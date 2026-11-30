"""Read OEB XML and Excel files as flat records (blocking; run in the parse pool).

XML, as read from all 196 linked XML files on 2026-10-03, comes in three
shapes, all handled by one rule (a record is an element whose children are
all leaves):

- Microsoft Access exports (`<dataroot xmlns:od=...>` then one element per
  row, e.g. `<ED_x0020_2142_x0020_System_x0020_Reliability_x0020_Indicators>`),
  the RRR files. Access escapes characters in names as `_xHHHH_`
  (`_x0020_` space, `_x002C_` comma, `_x0028_` parenthesis) and leaves out an
  element when its value is empty, so the field list is the union over rows.
- Flat report tables (`<BillDataTable><BillDataRow>`, `<PerformanceItemsTable>`,
  `<data>`, `<RS>`; one file puts its rows in the
  `urn:schemas-microsoft-com:xml-analysis:rowset` namespace, which is dropped).
- Nested Oracle-report XML: `<ALL_LICENCES><LIST_G_LICENCE_NUMBER>
  <G_LICENCE_NUMBER>`, `<MODULE2><LIST_G_LINEITEM><G_LINEITEM>`, the open
  applications file.

Parsing is incremental (`iterparse`): each record is removed from its parent
once read, so a 62 MB file never becomes a tree. A DTD is refused (defusedxml).

In nested groups a record carries the leaf fields its enclosing groups wrote
before it (a licence's number and name on each of its sites), see `_inherited`.
"""

from __future__ import annotations

import io
import re
from collections.abc import Iterator
from datetime import date, datetime, time
from typing import Any

from defusedxml.ElementTree import iterparse

from maplestats_mcp.shared.executor import check_deadline
from maplestats_mcp.shared.xlsx_sheets import fix_dimensions, open_workbook

_ESCAPE = re.compile(r"_x([0-9A-Fa-f]{4})_")
_SPACES = re.compile(r"\s+")
_NUMBER = re.compile(r"^-?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$")
_XSD = "http://www.w3.org/2001/XMLSchema"
# Beyond this many digits a whole number is an identifier, not an amount (a
# float holds 15 digits exactly, and json would otherwise round the rest).
MAX_INT_DIGITS = 15
HEADER_SEARCH_ROWS = 30
HEADER_MIN_CELLS = 3

Cell = int | float | str | None


def label(tag: str) -> str:
    """A readable field name: namespace dropped, `_xHHHH_` decoded, `_` as space."""
    local = tag.rsplit("}", 1)[-1]
    decoded = _ESCAPE.sub(lambda m: chr(int(m.group(1), 16)), local)
    return _SPACES.sub(" ", decoded.replace("_", " ")).strip()


def to_cell(text: str | None) -> Cell:
    """Whitespace collapsed; plain numbers become int or float; blank is None."""
    if text is None:
        return None
    value = _SPACES.sub(" ", text).strip()
    if not value:
        return None
    if _NUMBER.match(value):
        digits = value.removeprefix("-")
        # Zero-padded ("000510") or very long digit strings are identifiers
        # (licence, account and postal-style codes); an int would drop the padding.
        if digits.isdigit() and (
            (len(digits) > 1 and digits.startswith("0")) or len(digits) > MAX_INT_DIGITS
        ):
            return value
        number = float(value)
        if "." not in value and "e" not in value.lower() and abs(number) < 2**53:
            return int(value)
        return number
    return value


def _inherited(path: list[Any], own_names: set[str]) -> dict[str, Cell]:
    """The leaf fields written so far inside a record's enclosing groups, outermost first.

    `path` runs from the document root to the record. Each group's own fields (the
    licence number and name of an Oracle `<G_LICENCE>`) sit before its nested list, so
    they have been read when a child record ends; a field written after the children
    cannot be carried (the records have gone by), and the document root's own leaves
    are report parameters, not group data, so the root is not a group here.

    iterparse reads 16 KB at a time and builds the tree of the whole chunk before it
    returns the events, so a parent already holds what follows the open child: the next
    record, started and with no children yet (it looks like an empty leaf), and the
    fields after the nested list. The walk therefore stops at the open child: what
    precedes it is complete, what follows is look-ahead. Which records a chunk edge
    falls inside changed the columns of a flat 5,000-row file for 660 of its rows.

    A field whose name the record already uses keeps the plain name for the record and
    takes its group's tag as a prefix. `own_names` is every field name the records of
    this tag have used so far, so a column does not change meaning between rows of one
    tag; a record that first uses a name later cannot change the rows already returned.
    """
    levels: list[dict[str, Cell]] = []
    taken = set(own_names)
    for parent, open_child in zip(reversed(path[1:-1]), reversed(path[2:]), strict=True):
        fields: dict[str, Cell] = {}
        for child in parent:
            if child is open_child:
                break
            # Before the open child every sibling has ended: records and finished lists
            # were removed, so what remains are leaves (and schema markup, which is not data).
            if len(child) or str(child.tag).startswith("{" + _XSD + "}"):
                continue
            name = label(child.tag)
            if name in taken:
                name = f"{label(parent.tag)} {name}"
            fields[name] = to_cell(child.text)
        taken.update(fields)
        levels.append(fields)
    merged: dict[str, Cell] = {}
    for fields in reversed(levels):
        merged.update(fields)
    return merged


def xml_records(body: bytes) -> Iterator[tuple[str, dict[str, Cell]]]:
    """(record tag, record) for every record element in document order."""
    stack: list[Any] = []
    # Per open element: whether a record was read inside it. Records are
    # removed once read, so without this an emptied <LIST_G_...> would look
    # like a field and its parent like a one-field record.
    holds: list[bool] = []
    own_names: dict[str, set[str]] = {}
    skip = 0
    count = 0
    for event, elem in iterparse(io.BytesIO(body), events=("start", "end"), forbid_dtd=True):
        if event == "start":
            stack.append(elem)
            holds.append(False)
            if str(elem.tag).startswith("{" + _XSD + "}"):
                skip += 1
            continue
        stack.pop()
        container = holds.pop()
        if str(elem.tag).startswith("{" + _XSD + "}"):
            skip -= 1
            continue
        if container:
            if holds:
                holds[-1] = True
            # Removed like a record, so a finished (now empty) list is not mistaken for
            # a leaf field of its group when the next child record collects them.
            if stack:
                stack[-1].remove(elem)
            continue
        if skip or len(elem) == 0 or any(len(child) for child in elem):
            continue
        record = {label(child.tag): to_cell(child.text) for child in elem}
        tag = label(elem.tag)
        names = own_names.setdefault(tag, set())
        names.update(record)
        if stack:
            record = {**_inherited([*stack, elem], names), **record}
            stack[-1].remove(elem)
            holds[-1] = True
        else:
            elem.clear()
        count += 1
        if count % 500 == 0:
            check_deadline()
        yield tag, record


def _xlsx_cell(value: Any) -> Cell:
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return int(value) if isinstance(value, float) and value.is_integer() else value
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time() == time(0) else value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    return to_cell(str(value))


def xlsx_sheets(body: bytes) -> list[str]:
    workbook = open_workbook(body)
    try:
        return list(workbook.sheetnames)
    finally:
        workbook.close()


def xlsx_records(body: bytes, sheet: str) -> Iterator[dict[str, Cell]]:
    """Rows of one sheet as records keyed by its header row.

    The header is the first of the first 30 rows with three filled cells: the
    rates databases put a title and a note above it, the yearbook and RPP
    workbooks start with it. Header text has line breaks collapsed
    ('Off-Peak price \\n(¢ per kWh)'); a blank or repeated header becomes
    'column N'. Rows with no value at all are skipped.
    """
    workbook = open_workbook(body)
    try:
        worksheet = workbook[sheet]
        # A sheet declaring just A1 yields no rows at all (confirmed live on other
        # agencies' workbooks), so this read reported a whole file as empty.
        fix_dimensions(worksheet)
        rows = worksheet.iter_rows(values_only=True)
        header: list[str] | None = None
        for index, raw in enumerate(rows):
            cells = [_xlsx_cell(c) for c in raw]
            if header is None:
                if sum(1 for c in cells if c is not None) >= HEADER_MIN_CELLS:
                    header = _header(cells)
                elif index >= HEADER_SEARCH_ROWS:
                    return
                continue
            if all(c is None for c in cells):
                continue
            if index % 500 == 0:
                check_deadline()
            yield {name: cells[i] if i < len(cells) else None for i, name in enumerate(header)}
    finally:
        workbook.close()


def _header(cells: list[Cell]) -> list[str]:
    last = max(i for i, c in enumerate(cells) if c is not None)
    names: list[str] = []
    for i, cell in enumerate(cells[: last + 1]):
        name = _SPACES.sub(" ", str(cell)).strip() if cell is not None else ""
        if not name or name in names:
            name = f"column {i + 1}"
        names.append(name)
    return names
