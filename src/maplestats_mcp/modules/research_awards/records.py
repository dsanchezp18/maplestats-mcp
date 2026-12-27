"""CSV records cut from the bytes of a file on disk, each with its byte span.

The councils' files hold line breaks inside quoted fields (summaries, a few institution
names), so a record ends at a line break only when the quotes before it are balanced (a
quote inside a field is doubled, so the parity holds). A stray double quote breaks that: an
odd number of quotes opens a "record" that runs to the next stray quote, or to the end of
the file. Two guards keep that from passing as data:

- a record longer than constants.RECORD_MAX_BYTES raises UpstreamError naming the file and
  the byte where it starts, instead of growing (and being rescanned) until the file ends;
- a record whose bytes hold more than one CSV row raises it too: the csv module treats a
  quote in the middle of a field as text, so a merged span reads as several rows, and
  returning only its first would drop the rest of the file without a word.

The quote parity and the scan position are kept between blocks: every byte is scanned once.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterator
from pathlib import Path

from maplestats_mcp.modules.research_awards import constants
from maplestats_mcp.shared import csv_files
from maplestats_mcp.shared.envelope import raise_localized
from maplestats_mcp.shared.errors import UpstreamError
from maplestats_mcp.shared.i18n import fr_number

# (first byte, last byte inclusive, the record's bytes)
Record = tuple[int, int, bytes]


class RecordSplitter:
    """Cuts a CSV byte stream, fed in blocks, into records with their byte spans."""

    def __init__(self, url: str, lang: str = "en", limit: int | None = None) -> None:
        self.url = url
        self.lang = lang
        self.limit = limit if limit is not None else constants.RECORD_MAX_BYTES
        self._buffer = b""
        # Absolute offset of _buffer[0], the start of the current record in the buffer, how
        # far the buffer has been scanned, and whether the quotes so far in the record are odd.
        self._base = 0
        self._start = 0
        self._scan = 0
        self._odd = False

    def feed(self, block: bytes) -> Iterator[Record]:
        """The records a block completes; exhaust it before the next block is fed."""
        self._buffer = self._buffer[self._start :] + block
        self._base += self._start
        self._scan -= self._start
        self._start = 0
        buffer = self._buffer
        while True:
            newline = buffer.find(b"\n", self._scan)
            if newline < 0:
                # The unfinished line is counted now, so the next block does not rescan it.
                self._odd ^= bool(buffer.count(b'"', self._scan) & 1)
                self._scan = len(buffer)
                break
            self._odd ^= bool(buffer.count(b'"', self._scan, newline) & 1)
            self._scan = newline + 1
            if not self._odd:
                first = self._base + self._start
                yield first, self._base + newline, buffer[self._start : newline + 1]
                self._start = newline + 1
        if len(buffer) - self._start > self.limit:
            raise_localized(
                UpstreamError,
                f"{self.url}: the record that starts at byte {self._base + self._start:,} is "
                f"longer than {self.limit:,} bytes; a stray double quote may have merged the "
                "rest of the file into it. The file is not read.",
                f"{self.url} : l'enregistrement qui commence à l'octet "
                f"{fr_number(self._base + self._start)} dépasse {fr_number(self.limit)} octets ; "
                "un guillemet isolé a peut-être fondu la suite du fichier en un seul. Le fichier "
                "n'est pas lu.",
                self.lang,
            )

    def finish(self) -> Iterator[Record]:
        """The last record, when the file does not end with a line break.

        A file that ends with a quote still open raises: the rest of it would pass as one
        field of one row (`1,"abc` and every row after it).
        """
        first = self._base + self._start
        if self._odd:
            raise_localized(
                UpstreamError,
                f"{self.url}: the file ends inside a quoted field that opens in the record at "
                f"byte {first:,} (a stray double quote). The file is not read.",
                f"{self.url} : le fichier se termine dans un champ entre guillemets ouvert dans "
                f"l'enregistrement à l'octet {fr_number(first)} (un guillemet isolé). Le fichier "
                "n'est pas lu.",
                self.lang,
            )
        rest = self._buffer[self._start :]
        if rest.strip():
            yield first, first + len(rest) - 1, rest
            self._buffer, self._start = b"", 0


def iter_records(path: Path, url: str, lang: str = "en") -> Iterator[Record]:
    """Every record of a CSV file on disk, read in blocks, in file order."""
    splitter = RecordSplitter(url, lang)
    with path.open("rb") as handle:
        while block := handle.read(constants.PARSE_BLOCK_BYTES):
            yield from splitter.feed(block)
    yield from splitter.finish()


def parse_record(raw: bytes, url: str = "", offset: int = 0, lang: str = "en") -> list[str]:
    """The fields of one record (UTF-8 with or without BOM, else Windows-1252).

    A record that reads as more than one CSV row is an error, never its first row alone.
    """
    # strict: a quote after a field's closing quote, or data that ends inside one, is an error.
    reader = csv.reader(io.StringIO(csv_files.decode(raw), newline=""), strict=True)
    try:
        fields = next(reader, [])
        extra = next(reader, None)
    except csv.Error as exc:
        raise_localized(
            UpstreamError,
            f"{url}: the record at byte {offset:,} is not well-formed CSV ({exc}).",
            f"{url} : l'enregistrement à l'octet {fr_number(offset)} n'est pas du CSV valide "
            f"({exc}).",
            lang,
        )
    if extra is not None:
        raise_localized(
            UpstreamError,
            f"{url}: the record at byte {offset:,} holds more than one CSV row; a stray double "
            "quote may have merged the rows after it. The file is not read.",
            f"{url} : l'enregistrement à l'octet {fr_number(offset)} contient plus d'une ligne CSV "
            "; un guillemet isolé a peut-être fondu les lignes suivantes. Le fichier n'est pas "
            "lu.",
            lang,
        )
    return fields
