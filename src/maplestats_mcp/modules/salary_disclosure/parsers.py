"""Salary disclosure files -> one compact table per fiscal year.

British Columbia ("bc") is ported from payroll-explorer's data-raw/prep_data.R
and checked against all 20 live files on 2026-12-11 (201,486 rows, the R
parser's count, year by year). What the files look like:

- A block of title rows comes before the real header ("Other Employees",
  "Salary for the Fiscal Year Ended March 31, 2026", "(Employees with a gross
  salary of $75,000 or more)", an empty row), four or five lines; FYE2017,
  FYE2018 and FYE2021 start with the header itself. The header is the first
  line matching `^"?Name"?,`.
- FYE2007 and FYE2008 have no Position Title column: their header is
  "Name, Amount" (FYE2008 also has the payment split into eight more
  columns; the first Amount is the one the other years publish). Every other
  year is Name, Position Title, Amount (FYE2010 calls it "Rounded").
- FYE2014 has ~200 trailing empty columns; FYE2010 ends with an unnamed
  grand-total row (",,574,199,249.00"); a few years end with empty rows. Rows
  with an empty name or amount are dropped, which removes all of these.
- Amounts are text: " 88,822 ", "84,266 ", "75192", "203,453". The first
  number in the field is the amount, commas removed (readr's parse_number).
- Encoding: FYE2025 is UTF-8 with a byte-order mark; every other year is
  Windows-1252 (its en dashes and the source's own "¿" are bytes that are not
  valid UTF-8), so the BOM decides.
- Names are "Last,First" or "Last, First" (FYE2011 is in capitals with a
  space). Stored without the space after the first comma; shown as
  "Last, First". One FYE2007 name has no comma at all and is kept as is.
- FYE2015's title line reads "Fiscal Year Ended March 31, " with no year, so
  the year from the catalogue is checked against the title only where the
  title has one.
"""

from __future__ import annotations

import csv
import io
import re
from array import array
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from maplestats_mcp.modules.salary_disclosure import categories

_BOM: Final = b"\xef\xbb\xbf"
_HEADER: Final = re.compile(r'^"?Name"?,')
_TITLE_YEAR: Final = re.compile(r"Fiscal Year Ended March 31,\s*(\d{4})")
_NUMBER: Final = re.compile(r"-?\d[\d,]*(?:\.\d+)?|-?\.\d+")
_NAME_SPACE: Final = re.compile(r",\s+")
_CATEGORY_INDEX: Final = {name: i for i, name in enumerate(categories.CATEGORIES)}


class LayoutError(ValueError):
    """The file is not laid out as a salary schedule (no header, wrong year)."""


@dataclass(frozen=True)
class YearTable:
    """One fiscal year's rows, column by column.

    Columns rather than one object per row: all 20 BC years take about 22 MB
    this way (measured with tracemalloc), and the repeated titles are stored
    once per year.
    """

    fiscal_year: int
    names: tuple[str, ...]
    titles: tuple[str, ...]
    # Index into categories.CATEGORIES, one byte per row.
    categories: bytes
    amounts: array
    has_titles: bool
    encoding: str
    rows_dropped: int

    def __len__(self) -> int:
        return len(self.names)


def decode(body: bytes) -> tuple[str, str]:
    """(text, encoding name): UTF-8 when the file starts with a BOM, else Windows-1252."""
    if body.startswith(_BOM):
        return body[len(_BOM) :].decode("utf-8", errors="replace"), "utf-8"
    return body.decode("cp1252", errors="replace"), "windows-1252"


def parse_amount(text: str) -> float | None:
    """The first number in `text`, grouping commas removed; None when there is none."""
    match = _NUMBER.search(text)
    if match is None:
        return None
    try:
        return float(match.group().replace(",", ""))
    except ValueError:
        return None


def normalize_name(name: str) -> str:
    """'Last, First' -> 'Last,First' (only the first comma), as stored."""
    return _NAME_SPACE.sub(",", name, count=1)


def display_name(name: str) -> str:
    """'Last,First' -> 'Last, First', as shown."""
    return name.replace(",", ", ", 1)


def parse_bc(body: bytes, fiscal_year: int) -> YearTable:
    """Parse one BC "Other Employees" salary CSV; see the module docstring."""
    text, encoding = decode(body)
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    header_at = next((i for i, line in enumerate(lines) if _HEADER.match(line)), None)
    if header_at is None:
        raise LayoutError("no header row starting with 'Name,'")
    for line in lines[:header_at]:
        stated = _TITLE_YEAR.search(line)
        if stated and int(stated.group(1)) != fiscal_year:
            raise LayoutError(
                f"the file's title says fiscal year {stated.group(1)}, "
                f"the catalogue says FYE{fiscal_year}"
            )
    has_titles = "position" in lines[header_at].lower()
    amount_at = 2 if has_titles else 1

    names: list[str] = []
    titles: list[str] = []
    cats = bytearray()
    amounts = array("d")
    seen_titles: dict[str, str] = {}
    category_of: dict[str, int] = {}
    dropped = 0
    # Re-joined and read as one CSV so a quoted field spanning lines stays whole.
    reader = csv.reader(io.StringIO("\n".join(lines[header_at + 1 :])))
    for fields in reader:
        if not fields:
            continue
        name = fields[0].strip()
        title = fields[1].strip() if has_titles and len(fields) > 1 else ""
        raw_amount = fields[amount_at].strip() if len(fields) > amount_at else ""
        if not name or not raw_amount:
            if any(f.strip() for f in fields):
                dropped += 1
            continue
        amount = parse_amount(raw_amount)
        if amount is None:
            dropped += 1
            continue
        title = seen_titles.setdefault(title, title)
        index = category_of.get(title)
        if index is None:
            index = _CATEGORY_INDEX[categories.classify(title)]
            category_of[title] = index
        names.append(normalize_name(name))
        titles.append(title)
        cats.append(index)
        amounts.append(amount)
    if not names:
        raise LayoutError("no rows with a name and an amount under the header")
    return YearTable(
        fiscal_year=fiscal_year,
        names=tuple(names),
        titles=tuple(titles),
        categories=bytes(cats),
        amounts=amounts,
        has_titles=has_titles,
        encoding=encoding,
        rows_dropped=dropped,
    )


PARSERS: Final[dict[str, Callable[[bytes, int], YearTable]]] = {"bc": parse_bc}
