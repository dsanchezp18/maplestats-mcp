"""Render a Spec as a SAS program (Base SAS 9.4M5 or later).

SAS reads delimited text, ZIP archives and Excel workbooks well, and has no
reader for HTML tables, feeds or arbitrary JSON, so those sources, and any
spec whose own steps exist only in other languages, get no SAS program
(`render_sas` returns None and the result's notes say why).

The layout follows the other scripts: a header, then 0. Setup, 1. Read
inputs, 2. Check inputs and 3. Prepare data. The prepared table is
`work.maple_data`. Two things differ from the other languages:

- SAS names are 32 characters, so the program renames every column to
  snake_case (lower case, runs of other characters as one underscore, at
  most 32 characters, duplicates numbered) while it reads, and filters and
  the sort use those names. `sas_name` writes the same rule in Python.
- Delimited files are read with every column as text, as in the other
  languages, so codes keep their form ("000000001", coordinate "2.10"); the
  standard cleaning then converts the columns that are really numbers.

This program has been verified against Base SAS 9.4 (TS1M8) on Windows
(wlatin1 session encoding) and SAS/ACCESS Interface to PC Files (dbms=xlsx).
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlencode

from maplestats_mcp.modules.reproduce import cleaning
from maplestats_mcp.modules.reproduce.render import (
    _LINE_BREAKS,
    _by_hand,
    _join,
    _safe_spec,
    _statcan_zip,
    comment_text,
)
from maplestats_mcp.modules.reproduce.spec import WORD_BREAKS, Filter, Spec, term_groups

DATA = "work.maple_data"
# What may not sit inside a double-quoted SAS string: "&name" and "%name" start
# macro resolution there, and a quote ends the string.
_UNSAFE_DOUBLE_QUOTED = re.compile(r"[&%\"']")
# SAS 9.4 caps _INFILE_ at 32,767 bytes; keeping lrecl=32767 avoids runtime
# errors whenever a DATA step references _infile_ (header count, stop_at_blank).
_LRECL = 32767


def sas_name(column: str) -> str:
    """The column's name as the program's renaming step writes it."""
    name = re.sub(r"[^a-z0-9]+", "_", column.lower()).strip("_") or "x"
    if name[0].isdigit():
        name = "x" + name
    return name[:32]


def _sq(value: Any) -> str:
    """A single-quoted SAS literal: macro triggers stay inert inside single quotes."""
    return "'" + _LINE_BREAKS.sub("", str(value)).replace("'", "''") + "'"


def _is_ascii(text: str) -> bool:
    return all(32 <= ord(ch) <= 126 for ch in text)


def _text_expr(value: Any) -> str:
    """A SAS DATA step string expression safe under both wlatin1 and UTF-8 sessions.

    Pure ASCII values render as plain single-quoted literals. Values containing
    non-ASCII characters (such as French place names like 'québec') use SAS's
    unicode(..., 'esc') function so a UTF-8 .sas file matches transcoded data
    even when SAS runs in a legacy single-byte session encoding like wlatin1.
    """
    cleaned = _LINE_BREAKS.sub("", str(value))
    if _is_ascii(cleaned):
        return _sq(cleaned)
    escaped = "".join(
        ch
        if 32 <= ord(ch) <= 126
        else (f"\\u{ord(ch):04x}" if ord(ch) <= 0xFFFF else f"\\U{ord(ch):08x}")
        for ch in cleaned
    )
    return f"unicode({_sq(escaped)}, 'esc')"


def _delimiter(delimiter: str) -> str:
    return "'09'x" if delimiter == "\t" else _sq(delimiter)


def _comment(text: str) -> str:
    return comment_text(text).replace("*/", "* /")


def _header(spec: Spec, tool: str) -> str:
    rule = "/* " + "=" * 60
    output = {"zip": "the archive's member list", "file": "the downloaded file"}.get(
        spec.kind, f"the prepared table as {DATA}"
    )
    lines = [
        _comment(spec.title or "Reproduce " + tool),
        f"Purpose: Fetch the data behind MapleStats MCP's {_comment(tool)}",
        f"         ({_comment(spec.method)})",
        f"Inputs:  {_comment(spec.url)}",
        *(_comment(line) for line in spec.details),
        f"Outputs: data/raw/{_comment(spec.file_name)}; {output}",
    ]
    return rule + "\n" + "".join(f"   {line}\n" for line in lines) + "   " + "=" * 60 + " */\n"


# Downloads --------------------------------------------------------------------


def _download(spec: Spec, path: str) -> str:
    """PROC HTTP, with the body and headers when the request needs them."""
    method = '"post"' if _needs_post(spec) else '"get"'
    options = f"url={_sq(spec.url)} method={method}"
    headers = dict(spec.headers)
    if spec.post_json is not None:
        headers["Content-Type"] = "application/json"
        options += f" in={_sq(json.dumps(spec.post_json))}"
    elif spec.post_form:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        options += f" in={_sq(urlencode(spec.post_form))}"
    pairs = " ".join(f"{_sq(k)}={_sq(v)}" for k, v in headers.items())
    header_statement = f"    headers {pairs};\n" if pairs else ""
    return (
        f'filename raw_dl "{path}";\n'
        f"proc http {options} out=raw_dl;\n"
        f"{header_statement}"
        "run;\n"
        "filename raw_dl clear;\n\n"
        "data _null_;\n"
        "    length __status $16;\n"
        "    if symexist('sys_prochttp_status_code') then\n"
        "        __status = strip(symget('sys_prochttp_status_code'));\n"
        "    if __status ne '200' then do;\n"
        f"        put 'ERROR: the download from ' {_sq(spec.url)} 'answered HTTP ' __status;\n"
        "        abort cancel;\n"
        "    end;\n"
        "run;\n"
    )


def _download_unless_saved(spec: Spec, path: str, download: str) -> str:
    """Use a ZIP already in data/raw/, else download it; stop unless it starts PK."""
    check = (
        "%let is_zip = 0;\n"
        f"%if %sysfunc(fileexist({path})) %then %do;\n"
        "data _null_;\n"
        f'    infile "{path}" recfm=n;\n'
        "    input head $char2.;\n"
        "    call symputx('is_zip', head = 'PK');\n"
        "    stop;\n"
        "run;\n"
        "%end;\n"
    )
    # Without abort cancel on the HTTP status, so the message below is the one seen.
    request = download.split("data _null_;\n", 1)[0]
    return (
        "/* A ZIP already saved here (by an earlier run, or by you from a web browser)\n"
        "   is used as it is. Delete it to download it again. */\n\n"
        "%macro fetch_zip;\n%local is_zip;\n"
        f"{check}"
        "%if &is_zip. = 0 %then %do;\n"
        f"{request}{check}"
        "%if &is_zip. = 0 %then %do;\n"
        "data _null_;\n"
        f"    put 'ERROR: ' {_sq(_by_hand(spec))};\n"
        "    abort cancel;\n"
        "run;\n"
        "%end;\n%end;\n%mend fetch_zip;\n%fetch_zip;\n"
    )


def _needs_post(spec: Spec) -> bool:
    return spec.post_json is not None or bool(spec.post_form)


# Names -------------------------------------------------------------------------

# Shared column-name cleaning expression (used for both delimited headers and
# Excel variable names): snake_case, at most 32 characters, duplicates numbered
# _2, _3 as janitor numbers them. strip(new) before the second prxchange is
# required because SAS pads fixed-width character variables with spaces, which
# would otherwise keep _+$ from stripping a trailing underscore.
_CLEAN_NAME_BODY = """\
    new = prxchange('s/[^a-z0-9]+/_/', -1, lowcase(strip(header)));
    new = prxchange('s/^_+|_+$//', -1, strip(new));
    if missing(new) then new = 'x';
    if prxmatch('/^[0-9]/', new) then new = cats('x', new);
    candidate = new;
    suffix = 1;
    do while (used.check() = 0);
        suffix + 1;
        tail = cats('_', suffix);
        candidate = cats(substr(new, 1, 32 - length(tail)), tail);
    end;
    rc = used.add();"""

# Builds &renames from work._cols (old: the variable's name now, header: what the
# source calls the column) and applies it to the data in one rename=, which
# allows swaps. Single quotes inside Excel column names (e.g. "Owner's Value")
# are doubled inside the name literal.
_RENAME_STEP = """\
data _null_;
    set work._cols end=last;
    length new candidate $32 tail $12 renames $32767;
    retain renames '';
    if _n_ = 1 then do;
        declare hash used();
        used.defineKey('candidate');
        used.defineDone();
    end;
{prefix}{clean_name}
    if upcase(old) ne upcase(candidate) then
        renames = catx(' ', renames,
            cats("'", tranwrd(strip(old), "'", "''"), "'n=", candidate));
    if last then call symputx('renames', renames);
run;

%macro apply_renames;
    %if %length(&renames.) > 0 %then %do;
        data {data};
            set {data}(rename=(&renames.));
        run;
    %end;
%mend apply_renames;
%apply_renames;

proc datasets library=work nolist;
    delete _cols;
quit;
"""


def _header_prefix_code(spec: Spec, indent: str = "    ") -> str:
    if not spec.header_prefix:
        return ""
    cleaned = _LINE_BREAKS.sub("", spec.header_prefix)
    length = len(cleaned)
    return (
        f"{indent}if substr(header, 1, {length}) = {_text_expr(cleaned)} then\n"
        f"{indent}    header = substr(header, {length + 1});\n"
    )


def _rename_step(spec: Spec) -> str:
    return _RENAME_STEP.format(
        prefix=_header_prefix_code(spec),
        clean_name=_CLEAN_NAME_BODY,
        data=DATA,
    )


# Reading -----------------------------------------------------------------------


def _na_condition(var: str, values: list[str]) -> str:
    if all(_is_ascii(_LINE_BREAKS.sub("", v)) for v in values):
        listed = ", ".join(_sq(v) for v in values)
        return f"{var} in ({listed})"
    return " or ".join(f"{var} = {_text_expr(v)}" for v in values)


def _encoding(spec: Spec) -> str:
    return "wlatin1" if spec.encoding == "windows-1252" else spec.encoding


def _portable(spec: Spec) -> bool:
    """Whether the program also runs on OpenSAS (free), which has no PROC HTTP,
    ZIP reader or KLOWCASE: a CSV the user saves first, with no text filter."""
    text_filters = {"contains", "terms", "words", "is", "in", "starts"}
    return (
        spec.kind in ("csv", "zip_csv")
        and not _needs_post(spec)
        and not spec.headers
        and not spec.stop_at_blank
        and not any(item.op in text_filters for item in spec.filters)
    )


def _saved_csv(spec: Spec) -> str:
    """Where OpenSAS finds the CSV the user took out of the ZIP."""
    return f"data/raw/{spec.file_name.removesuffix('.zip')}.csv"


def _when_sas(name: str, body: str) -> str:
    """The body, run only by SAS (opensas = 0)."""
    return f"%macro {name};\n%if &opensas. = 0 %then %do;\n{body}%end;\n%mend {name};\n%{name};\n"


_SWITCH = """\
/* SAS: leave 0. OpenSAS (free, no PROC HTTP): download the file in Inputs, save
   it under the name in Outputs, then set 1. */

%let opensas = 0;
%let file_encoding = encoding="{encoding}";

%macro engine;
    %if &opensas. = 1 %then %let file_encoding = ;
%mend engine;
%engine;
"""

# OpenSAS has no column= pointer: the same widths from each line's cells.
_MEASURE_SCAN = """\
data work._lens;
    {infile} firstobs={first_row} end=__eof;
    array __max{{&ncols.}} _temporary_;
    input;
    do __i = 1 to &ncols.;
        __w = lengthn(scan(_infile_, __i, {delimiter}, 'mq'));
        if __w > __max{{__i}} then __max{{__i}} = __w;
    end;
    if __eof then do;
        do column = 1 to &ncols.;
            max_len = min(max(__max{{column}}, 1), 32767);
            output;
        end;
    end;
    keep column max_len;
run;
"""


def _read_text(spec: Spec, source: str, first_row: int) -> str:
    """Read a delimited file as text with measured per-column lengths.

    Pass 1 reads the header row and cleans each column name into work._cols.
    Pass 2 scans the data rows in O(1) per cell (using INFILE's column= pointer
    and a $1 dummy variable) to measure each column's maximum width without
    allocating $32767 buffers per column.
    Pass 3 reads every column as text directly into its cleaned SAS name.
    """
    delimiter = _delimiter(spec.delimiter)
    portable = _portable(spec)
    encoding = "&file_encoding." if portable else f'encoding="{_encoding(spec)}"'
    infile = f"infile {source} dsd delimiter={delimiter} truncover lrecl={_LRECL} {encoding}"
    join = ""
    if spec.delimiter != "\t":
        join = (
            "/* A quoted cell may hold a line break: lines are joined, with a space,\n"
            "   until the quotes pair up. */\n\n"
            "filename rows temp;\n"
            "data _null_;\n"
            f"    infile {source} truncover lrecl={_LRECL} {encoding};\n"
            f"    file rows lrecl={_LRECL} {encoding};\n"
            "    input;\n"
            "    put _infile_ @;\n"
            """    quotes + countc(_infile_, '"');\n"""
            "    if mod(quotes, 2) = 0 then put;\n"
            "    else put ' ' @;\n"
            "run;\n\n"
        )
        infile = f"infile rows dsd delimiter={delimiter} truncover lrecl={_LRECL} {encoding}"
    prefix = _header_prefix_code(spec, indent="        ")
    clean_name_indented = "\n".join("    " + line for line in _CLEAN_NAME_BODY.splitlines())
    if spec.stop_at_blank:
        scan_body = (
            "    input @;\n"
            "    if lengthn(strip(_infile_)) = 0 then do;\n"
            "        link emit;\n"
            "        stop;\n"
            "    end;\n"
            "    do __i = 1 to &ncols.;\n"
            "        __p1 = __col;\n"
            "        input __skip :$1. @;\n"
            "        __w = min(__col, __linelen + 1) - __p1;\n"
            "        if __w > __max{__i} then __max{__i} = __w;\n"
            "    end;\n"
            "    if __eof then link emit;\n"
            "    return;\n"
            "emit:\n"
            "    do column = 1 to &ncols.;\n"
            "        max_len = min(max(__max{column}, 1), 32767);\n"
            "        output;\n"
            "    end;\n"
            "    return;\n"
        )
        blank_stop = (
            "    input @;\n    if lengthn(strip(_infile_)) = 0 then stop;\n    input &col_names.;\n"
        )
    else:
        scan_body = (
            "    input @;\n"
            "    do __i = 1 to &ncols.;\n"
            "        __p1 = __col;\n"
            "        input __skip :$1. @;\n"
            "        __w = min(__col, __linelen + 1) - __p1;\n"
            "        if __w > __max{__i} then __max{__i} = __w;\n"
            "    end;\n"
            "    if __eof then do;\n"
            "        do column = 1 to &ncols.;\n"
            "            max_len = min(max(__max{column}, 1), 32767);\n"
            "            output;\n"
            "        end;\n"
            "    end;\n"
        )
        blank_stop = "    input &col_names.;\n"
    missing = ""
    if spec.na_values:
        cond = _na_condition("__cells{__i}", spec.na_values)
        missing = (
            "    array __cells{*} _character_;\n"
            "    do __i = 1 to dim(__cells);\n"
            f"        if {cond} then __cells{{__i}} = '';\n"
            "    end;\n"
            "    drop __i;\n"
        )
    notes = ""
    if spec.skip_rows or spec.stop_at_blank:
        parts = []
        if spec.skip_rows:
            parts.append(f"opens with {spec.skip_rows} title line(s) above its header")
        if spec.stop_at_blank:
            parts.append("ends with notes below a blank line")
        notes = f"/* The file {' and '.join(parts)}; read the table between. */\n\n"
    measure = (
        "data work._lens;\n"
        f"    {infile} firstobs={first_row + 1} end=__eof column=__col length=__linelen;\n"
        "    length __skip $1;\n"
        "    array __max{&ncols.} _temporary_;\n"
        f"{scan_body}"
        "    keep column max_len;\n"
        "run;\n"
    )
    if portable:
        scanned = _MEASURE_SCAN.format(infile=infile, first_row=first_row + 1, delimiter=delimiter)
        measure = (
            "%macro measure;\n%if &opensas. = 0 %then %do;\n"
            f"{measure}%end;\n%else %do;\n{scanned}%end;\n%mend measure;\n%measure;\n"
        )
    return (
        f"{notes}"
        f"{join}"
        "/* The header line gives the number of columns and their cleaned SAS names\n"
        "   (snake_case, at most 32 characters; accented letters become underscores). */\n\n"
        "data _null_;\n"
        f"    {infile} firstobs={first_row} obs={first_row};\n"
        "    input;\n"
        f"    call symputx('ncols', countw(_infile_, {delimiter}, 'mq'));\n"
        "run;\n\n"
        "data work._cols;\n"
        f"    {infile} firstobs={first_row} obs={first_row};\n"
        "    length header $1000 new candidate $32 tail $12;\n"
        "    declare hash used();\n"
        "    used.defineKey('candidate');\n"
        "    used.defineDone();\n"
        "    do column = 1 to &ncols.;\n"
        "        input header :$1000. @;\n"
        f"{prefix}"
        f"{clean_name_indented}\n"
        "        output;\n"
        "    end;\n"
        "    keep column candidate;\n"
        "    rename candidate=name;\n"
        "run;\n\n"
        "/* Measure each column's width before reading so SAS allocates compact buffers. */\n\n"
        f"{measure}\n"
        "data _null_;\n"
        "    merge work._cols work._lens end=__last;\n"
        "    by column;\n"
        "    length __lengths __names $32767;\n"
        "    retain __lengths __names '';\n"
        "    __lengths = catx(' ', __lengths, name, cats('$', coalesce(max_len, 1)));\n"
        "    __names = catx(' ', __names, name);\n"
        "    if __last then do;\n"
        "        call symputx('col_lengths', __lengths);\n"
        "        call symputx('col_names', __names);\n"
        "    end;\n"
        "run;\n\n"
        "/* Every column is read as text; a line over 32,767 characters is cut. */\n\n"
        f"data {DATA};\n"
        f"    {infile} firstobs={first_row + 1};\n"
        "    length &col_lengths.;\n"
        f"{blank_stop}"
        f"{missing}"
        "run;\n\n"
        "proc datasets library=work nolist;\n"
        "    delete _cols _lens;\n"
        "quit;\n"
    )


def _read_xlsx(spec: Spec, path: str) -> str:
    sheet = _sq(spec.sheet) if spec.sheet else ""
    if spec.skip_rows:
        # ":0" tells SAS/ACCESS to read from the start cell through the last used
        # column and row (unlike ":XFD1048576", which creates 16,384 empty columns).
        target = f'range="{spec.sheet}$A{spec.skip_rows + 1}:0"'
        where = f"    {target};\n"
    else:
        where = f"    sheet={_sq(spec.sheet)};\n" if sheet else ""
    return (
        "/* Column headers are kept as written (validvarname=any), then renamed. */\n\n"
        f'proc import datafile="{path}" out={DATA} dbms=xlsx replace;\n'
        f"{where}"
        "    getnames=yes;\n"
        "run;\n\n"
        "proc contents data=" + DATA + " out=work._cols(keep=name varnum "
        "rename=(name=old varnum=column)) noprint;\n"
        "run;\n\n"
        "data work._cols;\n"
        "    set work._cols;\n"
        "    header = old;\n"
        "run;\n\n"
        "proc sort data=work._cols;\n"
        "    by column;\n"
        "run;\n\n"
        f"{_rename_step(spec)}"
    )


def _zip_member(spec: Spec, path: str) -> str:
    """List a ZIP's members; for zip_csv, pick the data file and extract it to
    a temp file so plain-file INFILE auto-strips any UTF-8 BOM cleanly."""
    pick = ""
    if spec.kind == "zip_csv":
        test = (
            f"index(member, {_text_expr(spec.member_pattern)}) > 0"
            if spec.member_pattern
            else "lowcase(scan(member, -1, '.')) in ('csv', 'txt') and "
            "index(lowcase(member), 'metadata') = 0"
        )
        pick = (
            "\n/* The ZIP may also hold a metadata file; extract the data file to a temp\n"
            "   file so INFILE strips any UTF-8 BOM without transcoding warnings. */\n\n"
            "%let member = ;\n"
            "proc sql noprint outobs=1;\n"
            f"    select member into :member trimmed from work._members where {test};\n"
            "quit;\n\n"
            "data _null_;\n"
            "    if missing(symget('member')) then do;\n"
            f"        put 'ERROR: no data file found in ' {_sq(spec.url)};\n"
            "        abort cancel;\n"
            "    end;\n"
            "run;\n\n"
            "filename zipin clear;\n"
            f'filename zipmem zip "{path}" member="&member.";\n'
            "filename raw_csv temp;\n"
            "data _null_;\n"
            "    if fcopy('zipmem', 'raw_csv') ne 0 then do;\n"
            f"        put 'ERROR: could not extract ' \"&member.\" ' from ' {_sq(spec.url)};\n"
            "        abort cancel;\n"
            "    end;\n"
            "run;\n"
            "filename zipmem clear;\n\n"
            "proc datasets library=work nolist;\n"
            "    delete _members;\n"
            "quit;\n"
        )
    return (
        f'filename zipin zip "{path}";\n\n'
        "data work._members;\n"
        "    length member $500;\n"
        "    fid = dopen('zipin');\n"
        "    do i = 1 to dnum(fid);\n"
        "        member = dread(fid, i);\n"
        "        output;\n"
        "    end;\n"
        "    rc = dclose(fid);\n"
        "    keep member;\n"
        "run;\n"
        f"{pick}"
    )


# Filters ----------------------------------------------------------------------


def _text(column: str, spec: Spec) -> str:
    """The column's cell as text. Excel numbers are numeric variables: vvalue
    gives their displayed text, as the other languages read them."""
    name = sas_name(column)
    return f"strip(vvalue({name}))" if spec.kind == "xlsx" else name


def _either(tests: list[str], operator: str) -> str:
    return tests[0] if len(tests) == 1 else "(" + operator.join(tests) + ")"


def _filter(item: Filter, spec: Spec) -> list[str]:
    cells = [_text(c, spec) for c in item.columns]
    first = cells[0]
    if item.op == "contains":
        return [f"index(klowcase({first}), {_text_expr(str(item.value).lower())}) > 0"]
    if item.op in ("terms", "words"):
        haystack = "klowcase(catx(' ', " + ", ".join(cells) + "))"
        before = ""
        if item.op == "words":
            before = " "
            haystack = (
                f"' ' || translate({haystack}, {_sq(' ' * len(WORD_BREAKS))}, {_sq(WORD_BREAKS)})"
            )
        return [
            _either([f"index({haystack}, {_text_expr(before + t)}) > 0" for t in group], " or ")
            for group in term_groups(item.value)
        ]
    if item.op == "is":
        return [f"klowcase(strip({first})) = {_text_expr(str(item.value).strip().lower())}"]
    if item.op == "in":
        cleaned = [str(v).strip().lower() for v in item.value]
        if all(_is_ascii(_LINE_BREAKS.sub("", v)) for v in cleaned):
            values = ", ".join(_sq(v) for v in cleaned)
            return [f"klowcase(strip({first})) in ({values})"]
        # SAS DATA step IN (...) only accepts constant literals, not unicode() calls.
        return [_either([f"klowcase(strip({first})) = {_text_expr(v)}" for v in cleaned], " or ")]
    if item.op == "starts":
        return [f"{first} =: {_text_expr(item.value)}"]
    if item.op in ("since", "until"):
        # The first day of the period: "2019/2020" and "2019" are 2019-01-01.
        day = f"substr(cats(scan({first}, 1, '/'), '-01-01'), 1, 10)"
        return [f"{day} {'>=' if item.op == 'since' else '<='} {_text_expr(item.value)}"]
    symbol = {"eq": "=", "ge": ">=", "le": "<="}[item.op]
    if isinstance(item.value, int | float) and not isinstance(item.value, bool):
        # A missing number is smaller than every number in SAS: leave it out.
        number = f"input({first}, ?? best32.)"
        return [f"not missing({number}) and {number} {symbol} {item.value}"]
    return [f"not missing({first}) and {first} {symbol} {_text_expr(item.value)}"]


def _filters(spec: Spec) -> str:
    conditions = [c for f in spec.filters for c in _filter(f, spec)]
    if not conditions:
        return ""
    joined = " and\n        ".join(f"({c})" for c in conditions)
    return (
        "/* Keep the rows the MapleStats tool kept. */\n\n"
        f"data {DATA};\n"
        f"    set {DATA};\n"
        f"    if {joined};\n"
        "run;\n"
    )


# Cleaning ---------------------------------------------------------------------

_CLEAN = """\
/* Standard cleaning: trimmed text, and numbers stored as text converted. Empty
   text is already missing in SAS. Codes stay text as the source wrote them:
   columns named like one (coordinate, vector_id, dguid, NAICS, postal code) and
   columns with a leading zero (01, 000000001). A converted column moves to the
   end of the table. */

%macro clean_data;
    %local text_columns convert_rename convert_assign convert_drop;
    %let convert_rename = ;
    proc sql noprint;
        select count(*) into :text_columns trimmed from dictionary.columns
        where libname = 'WORK' and memname = 'MAPLE_DATA' and type = 'char';
    quit;
    %if &text_columns. > 0 %then %do;
        data {data};
            set {data};
            array __text{{*}} _character_;
            do __i = 1 to dim(__text);
                __text{{__i}} = strip(__text{{__i}});
            end;
            drop __i;
        run;

        data _null_;
            set {data} end=__last;
            array __text{{*}} _character_;
            array __seen{{&text_columns.}} _temporary_;
            array __bad{{&text_columns.}} _temporary_;
            array __zero{{&text_columns.}} _temporary_;
            length __rename __assign __drop $32767 __name $32;
            retain __rename __assign __drop '' __k 0 __code_re __zero_re;
            if _n_ = 1 then do;
                __code_re = prxparse('/{code_columns}/');
                __zero_re = prxparse('/{leading_zero}/');
            end;
            do __i = 1 to dim(__text);
                if not __bad{{__i}} and not missing(__text{{__i}}) then do;
                    __seen{{__i}} = 1;
                    /* best32. reads only 32 characters: longer text is not a number. */
                    if lengthn(__text{{__i}}) > 32 or missing(input(__text{{__i}}, ?? best32.))
                        then __bad{{__i}} = 1;
                    else if prxmatch(__zero_re, __text{{__i}}) then __zero{{__i}} = 1;
                end;
            end;
            if __last then do;
                do __i = 1 to dim(__text);
                    __name = vname(__text{{__i}});
                    if __seen{{__i}} and not __bad{{__i}} and not __zero{{__i}}
                        and not prxmatch(__code_re, lowcase(strip(__name))) then do;
                        __k + 1;
                        __rename = catx(' ', __rename, cats(__name, '=__t', __k));
                        __assign = catx(' ', __assign,
                            cats(__name, '=input(__t', __k, ', best32.);'));
                        __drop = catx(' ', __drop, cats('__t', __k));
                    end;
                end;
                call symputx('convert_rename', __rename);
                call symputx('convert_assign', __assign);
                call symputx('convert_drop', __drop);
            end;
        run;

        %if %length(&convert_rename.) > 0 %then %do;
            data {data};
                set {data}(rename=(&convert_rename.));
                &convert_assign.
                drop &convert_drop.;
            run;
        %end;
    %end;
%mend clean_data;
%clean_data;
"""


def _clean() -> str:
    return _CLEAN.format(
        data=DATA,
        code_columns=cleaning.CODE_COLUMNS,
        leading_zero=cleaning.LEADING_ZERO,
    )


def _sort(spec: Spec) -> str:
    if not spec.sort_by:
        return ""
    direction = "descending " if spec.sort_descending else ""
    return (
        "/* Sorted after the cleaning, so numbers sort as numbers. */\n\n"
        f"proc sort data={DATA};\n"
        f"    by {direction}{sas_name(spec.sort_by)};\n"
        "run;\n"
    )


# Render -------------------------------------------------------------------------


def _supported(spec: Spec) -> bool:
    """Whether SAS can fetch and read this spec, with every step it needs."""
    if spec.kind not in ("csv", "zip_csv", "zip", "xlsx", "file"):
        return False
    # A Python read or step means the generic read below is not enough for this
    # source (R's cansim call alone does not); Power Query is skipped on the same test.
    # Native steps that only rebuild the rows when the zip is blocked (native_fallback)
    # do not count: SAS, like Power Query, reads the zip alone.
    python_native = "python" in spec.native and not spec.native_fallback
    if "sas" not in spec.native and (python_native or "python" in spec.prepare):
        return False
    if "sas" not in spec.prepare and "python" in spec.prepare:
        return False
    if spec.kind == "xlsx":
        if spec.sheet and _UNSAFE_DOUBLE_QUOTED.search(spec.sheet):
            return False
        # A range needs the sheet's name.
        if spec.skip_rows and not spec.sheet:
            return False
    return True


def render_sas(spec: Spec, tool: str) -> tuple[str, list[str]] | None:
    spec = _safe_spec(spec)
    if not _supported(spec):
        return None
    path = f"data/raw/{spec.file_name}"
    packages = ["Base SAS 9.4M5 or later (PROC HTTP, hash objects)"]
    download = _download(spec, path)
    if _statcan_zip(spec):
        download = _download_unless_saved(spec, path, download)
    if spec.kind == "csv":
        read = download + "\n" + _read_text(spec, '"' + path + '"', spec.skip_rows + 1)
    elif spec.kind == "zip_csv":
        read = (
            download
            + "\n"
            + _zip_member(spec, path)
            + "\n"
            + _read_text(spec, "raw_csv", spec.skip_rows + 1)
            + "\nfilename raw_csv clear;\n"
        )
    elif spec.kind == "zip":
        read = (
            download
            + "\n/* SAS reads a ZIP's members directly (filename ZIP); the member list is in\n"
            "   work._members. Read the data file you need with infile zipin('<member>'). */\n\n"
            + _zip_member(spec, path)
        )
    elif spec.kind == "xlsx":
        packages.append("SAS/ACCESS Interface to PC Files (PROC IMPORT dbms=xlsx)")
        read = download + "\n" + _read_xlsx(spec, path)
    else:
        read = download
    setup = _join(
        "/* 0. Setup */\n",
        "options validvarname=any compress=yes;\n\n"
        "data _null_;\n"
        '    if not fileexist("data") then rc = dcreate("data", ".");\n'
        '    if not fileexist("data/raw") then rc = dcreate("raw", "data");\n'
        "run;\n",
    )
    if _portable(spec):
        options, mkdirs = setup.split("data _null_;\n", 1)
        setup = _join(
            options.rstrip() + "\n",
            _SWITCH.format(encoding=_encoding(spec)),
            _when_sas("folders", "data _null_;\n" + mkdirs),
        )
        if spec.kind == "csv":
            read = read.replace(download, _when_sas("download", download), 1)
        else:
            unzip = download + "\n" + _zip_member(spec, path)
            read = read.replace(
                unzip,
                "%macro download;\n%global member;\n%if &opensas. = 0 %then %do;\n"
                f"{unzip}%end;\n%else %do;\n"
                "/* OpenSAS reads no ZIP: extract the data CSV and save it under this name. */\n\n"
                f'filename raw_csv "{_saved_csv(spec)}";\n'
                "%end;\n%mend download;\n%download;\n",
                1,
            )
        packages.append("or OpenSAS with opensas = 1 and the file saved first")
    sections = [_header(spec, tool), setup, "/* 1. Read inputs */\n", read]
    if spec.kind not in ("zip", "file"):
        check = (
            "proc sql noprint;\n"
            f"    select count(*) into :row_count trimmed from {DATA};\n"
            "quit;\n\n"
            "data _null_;\n"
            "    if &row_count. = 0 then do;\n"
            f"        put 'ERROR: ' {_sq(spec.url)} ' returned no rows';\n"
            "        abort cancel;\n"
            "    end;\n"
            "run;\n"
        )
        if _portable(spec):
            check = _when_sas("check_rows", check)
        sections += [
            "/* 2. Check inputs */\n",
            check,
            "/* 3. Prepare data */\n",
            _filters(spec),
            _clean(),
            _sort(spec),
        ]
    return _join(*sections), packages
