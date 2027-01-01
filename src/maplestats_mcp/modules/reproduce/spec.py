"""What a reproduction script fetches, how to read it, and what to keep.

A Spec is language-neutral: render.py, sas.py, spss.py and matlab.py turn it into R,
Python, Stata, Julia, SAS, SPSS and MATLAB/Octave. Filters name columns as the
source file spells them and run right after loading, before any renaming, so
the same filter works in every language whatever each one's name cleaning
produces.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

Kind = Literal[
    "csv",  # delimited text (see Spec.delimiter)
    "zip_csv",  # a ZIP holding a delimited data file
    "zip",  # a ZIP whose contents the user picks
    "xlsx",
    "json",
    "sdmx",  # SDMX-ML GenericData (StatCan's SDMX service): one row per observation
    "html_table",
    "feed",  # RSS or Atom
    "file",  # downloaded as is (fixed-width text, SDMX-ML, GTFS-RT); notes say how to read it
    "none",  # nothing a script can fetch; notes say why
]

Op = Literal["contains", "terms", "words", "is", "in", "starts", "eq", "ge", "le", "since", "until"]


@dataclass
class Filter:
    """Keep rows where `columns` satisfy `op` against `value`.

    contains: the text appears in the first column (case-insensitive).
    terms: every word of the text appears somewhere in the columns. The value
      may instead be a list of terms, each a text or a list of alternative
      texts (any one appearing satisfies the term).
    words: like terms, but a text must start a word ("rent" is not in "current").
    is: the first column equals the text, ignoring case and outer spaces.
    in: the same, for any of a list of texts (a table's members, say).
    starts: the first column starts with the text.
    eq, ge, le: compare the first column with a number or ISO date text.
    since, until: the first day of the first column's period (StatCan's REF_DATE: 2020,
      2020-01, 2020-01-15, or 2019/2020 by its first side) against an ISO date. As text,
      "2019/2020" sorted after "2019-12-31" and "2018" before "2018-01".
    """

    op: Op
    columns: list[str]
    value: Any


def term_groups(value: Any) -> list[list[str]]:
    """A terms filter's value as lower-case alternatives per term, blanks dropped,
    so an all-blank value gives no term (and no filter) rather than an empty one."""
    items = value.split() if isinstance(value, str) else value
    groups = []
    for item in items:
        forms = [item] if isinstance(item, str) else list(item)
        kept = [form.strip().lower() for form in forms if form.strip()]
        if kept:
            groups.append(kept)
    return groups


def word_start(text: str) -> str:
    """A regular expression for the text at the start of a word, in the syntax that
    ICU (R), PCRE (Julia) and Rust (polars) share."""
    return r"(^|[^\p{L}_])" + re.sub(r"([\\.^$*+?()\[\]{}|])", r"\\\1", text)


# What stands between words, for the languages whose filter has no such expression.
WORD_BREAKS = "-/()[],.;:'"


@dataclass
class Code:
    """Language-specific code: packages or import lines, then the body."""

    imports: list[str]
    body: str


@dataclass
class Spec:
    kind: Kind
    url: str
    file_name: str
    method: str
    title: str = ""
    delimiter: str = ","
    # A delimited file's encoding: "utf-8", or "windows-1252" (CMHC's French CSV).
    encoding: str = "utf-8"
    # Literal cell text meaning missing (IP Horizons writes "NULL").
    na_values: list[str] = field(default_factory=list)
    # A header row starting with this is stripped of it (FDSN's "#EventID").
    header_prefix: str = ""
    # JSON: where the rows sit, whether each item holds its own rows (WDS
    # vectors), and a per-row sub-object to unwrap (ArcGIS "attributes",
    # GeoJSON "properties").
    records_path: list[str] = field(default_factory=list)
    each_item: bool = False
    record_field: str = ""
    single_object: bool = False
    # {"col": [...], ...}: one list per column (StatCan's SDG data files).
    columnar: bool = False
    # [[{"Name": col, "Value": {"Literal": v}}, ...], ...] (Transport Canada).
    name_value: bool = False
    # {"FXUSDCAD": {...}, "V39079": {...}}: records keyed by name (Valet lists).
    records_dict: bool = False
    post_json: Any = None
    post_form: dict[str, str] | None = None
    headers: dict[str, str] = field(default_factory=dict)
    # zip_csv: the data file's name must contain this (default: the first
    # CSV that is not metadata).
    member_pattern: str = ""
    html_table_index: int = 0
    # xlsx and csv: the sheet to read and how many rows sit above its header
    # (CMHC's CSV exports start with title lines).
    sheet: str = ""
    skip_rows: int = 0
    # csv: the data end at the first blank line; notes follow it (CMHC).
    stop_at_blank: bool = False
    filters: list[Filter] = field(default_factory=list)
    sort_by: str = ""
    sort_descending: bool = False
    # Whole retrieval code per language, replacing the generic loader.
    native: dict[str, Code] = field(default_factory=dict)
    # The native code reads the same source as the generic loader and only adds a
    # fallback (a StatCan full table's WDS rebuild at the captcha), so a language
    # without native code (Power Query) still gets the generic loader.
    native_fallback: bool = False
    # The tool's own steps per language, run in "3. Prepare data" after the
    # filters and before name cleaning (Stata's "python" steps run inside
    # its Python block; its "stata" code runs after the import).
    prepare: dict[str, Code] = field(default_factory=dict)
    # Extra header lines: provenance such as the dataset id and query.
    details: list[str] = field(default_factory=list)
    languages: tuple[str, ...] = ("r", "python", "stata", "julia", "sas", "spss", "matlab", "excel")
    notes: list[str] = field(default_factory=list)
    source: str = ""  # key into cleaning.SPECIFIC
    # R and Python only: end with "4. Summarize", which prints the table's
    # shape, each column's distinct values and a few rows instead of leaving
    # the whole frame to print. An assistant runs the script and reads that,
    # so a large table never passes through its context.
    summary: bool = False
