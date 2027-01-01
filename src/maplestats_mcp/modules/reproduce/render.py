"""Render a Spec as a complete R, Python, Stata or Julia script.

Every script follows the house layout: a header block, then numbered
sections (0. Setup with every package, 1. Read inputs, 2. Check inputs,
3. Prepare data). Downloads are saved under data/raw/ before reading.
Filters run right after loading, on the source's own column names.
"""

from __future__ import annotations

import ast
import dataclasses
import io
import json
import re
import tokenize
from typing import Any
from urllib.parse import quote, urlencode, urlparse

from maplestats_mcp.modules.reproduce import cleaning
from maplestats_mcp.modules.reproduce.spec import Filter, Spec, term_groups, word_start

_STDLIB = {
    "csv",
    "datetime",
    "io",
    "itertools",
    "json",
    "math",
    "pathlib",
    "re",
    "ssl",
    "sys",
    "time",
    "unicodedata",
    "xml",
    "zipfile",
}


# The "4. Summarize" section (Spec.summary). It prints what an analyst, or an
# assistant running the script, needs to read the table without its rows: the
# shape, each column's distinct values (a few shown), then a few rows of the
# columns that vary. Columns with one value are listed but not repeated in
# every row.
_PY_SUMMARY = """\
# Print a summary to read instead of the rows: the size, each column's
# distinct values (the first few), then the first and last rows of the
# columns that vary.

print(f"{data.height:,} rows x {data.width} columns; download saved as {raw_path}")
varying = []
for column in data.columns:
    if data.schema[column].is_nested():
        print(f"- {column}: nested values")
        continue
    values = data[column].drop_nulls().unique(maintain_order=True)
    if values.len() > 1:
        varying.append(column)
    if values.len() == 0:
        detail = "all missing"
    elif data.schema[column].is_numeric() and values.len() > 5:
        detail = f"{values.min()} to {values.max()}"
    else:
        shown = [str(value)[:100] for value in values.head(5)]
        detail = "; ".join(shown) + ("; ..." if values.len() > 5 else "")
    print(f"- {column} ({values.len():,} distinct): {detail}")

with pl.Config(tbl_rows=20, tbl_cols=-1, fmt_str_lengths=50, tbl_width_chars=200):
    print(data.select(varying or data.columns))
"""
_R_SUMMARY = """\
# Print a summary to read instead of the rows: the size, each column's
# distinct values (the first few), then the first rows of the columns that
# vary.

cat(sprintf("%s rows x %d columns\\n", format(nrow(data), big.mark = ","), ncol(data)))
varying <- character()
for (column in names(data)) {
  values <- unique(na.omit(data[[column]]))
  if (length(values) > 1) varying <- c(varying, column)
  detail <- if (length(values) == 0) {
    "all missing"
  } else if (is.numeric(values) && length(values) > 5) {
    paste(min(values), "to", max(values))
  } else {
    shown <- substr(head(as.character(values), 5), 1, 100)
    paste0(paste(shown, collapse = "; "), if (length(values) > 5) "; ..." else "")
  }
  cat(sprintf("- %s (%s distinct): %s\\n", column, format(length(values), big.mark = ","), detail))
}

print(as_tibble(data[if (length(varying)) varying else names(data)]), n = 20, width = 200)
"""


# User-supplied text (dataset ids, filter values, queries) reaches every
# script. The helpers below keep it inert wherever it lands.
#
# Line breaks would end a comment line and start code in any language.
# NUL too: Python refuses a source file that holds one, even in a comment.
_LINE_BREAKS = re.compile("[\r\n\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029\x00]")
# What Stata's do-file parser acts on even inside strings and comments:
# macro expansion ($name, `name'), block comments (/* */) and line comments
# (//). "://" in a URL is left alone: // starts a comment only after a blank
# or at the start of a line.
_STATA_ACTIVE = re.compile(r"\$|`|/\*|\*/|(?<!:)//")
# RFC 3986 characters a URL may hold as they are, less "$" (Julia string
# interpolation, Stata global macros); everything else is percent-encoded.
_URL_SAFE = "-._~:/?#[]@!&'()*+,;=%"


def _hex_escapes(text: str) -> str:
    return "".join(f"\\x{ord(ch):02x}" for ch in text)


def comment_text(text: str, *, stata: bool = False) -> str:
    """Text safe on one comment line: line breaks written as escapes, and for
    Stata the characters its parser acts on written as \\xNN."""
    text = _LINE_BREAKS.sub(lambda m: repr(m.group())[1:-1], text)
    if stata:
        text = _STATA_ACTIVE.sub(lambda m: _hex_escapes(m.group()), text)
    return text


def safe_url(url: str) -> str:
    """The URL with anything that could leave a string literal percent-encoded."""
    url = quote(url, safe=_URL_SAFE)
    return url.replace("/*", "/%2A").replace("*/", "%2A/")


def safe_file_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name)


def _safe_spec(spec: Spec) -> Spec:
    """The spec with its URL and file name made safe to write into code.

    Several builders put arguments into both as given (a Socrata dataset id,
    a CKAN resource id), and the renderers write them inside string literals.
    """
    url, file_name = safe_url(spec.url), safe_file_name(spec.file_name)
    if url == spec.url and file_name == spec.file_name:
        return spec
    return dataclasses.replace(spec, url=url, file_name=file_name)


def jl_quote(value: Any) -> str:
    """A Julia literal from JSON: JSON escapes are valid Julia, and "$" must not
    interpolate ("$(...)" in a string runs code)."""
    return json.dumps(value).replace("$", "\\$")


def _stata_safe_text(text: str) -> bool:
    return '"' not in text and not _LINE_BREAKS.search(text) and not _STATA_ACTIVE.search(text)


def _header(prefix: str, spec: Spec, tool: str) -> str:
    rule = f"{prefix} {'=' * 60}"
    output = {
        "zip": "the unzipped files",
        "file": "the downloaded file",
    }.get(spec.kind, "the prepared table as `data`")
    if spec.summary and spec.kind not in ("zip", "file"):
        output += ", and a printed summary of it"

    def text(value: str) -> str:
        return comment_text(value, stata=prefix == "*")

    details = "".join(f"{prefix} {text(line)}\n" for line in spec.details)
    return (
        f"{rule}\n"
        f"{prefix} {text(spec.title or 'Reproduce ' + tool)}\n"
        f"{prefix} Purpose: Fetch the data behind MapleStats MCP's {text(tool)}\n"
        f"{prefix}          ({text(spec.method)})\n"
        f"{prefix} Inputs:  {text(spec.url)}\n"
        f"{details}"
        f"{prefix} Outputs: data/raw/{text(spec.file_name)}; {output}\n"
        f"{rule}\n"
    )


def _join(*blocks: str) -> str:
    return "\n".join(block.rstrip("\n") + "\n" for block in blocks if block.strip())


def _quote(value: str) -> str:
    """An R string literal, ASCII only: non-ASCII characters as \\u escapes.

    R reads a script's literals in the session's encoding, so in a C locale (Docker,
    some Linux servers) a literal "Québec" no longer matched the UTF-8 data; an escape
    is UTF-8 in any locale (checked with R 4.3, 2026-11-21). R strings cannot hold a
    NUL, escaped or not.
    """
    text = json.dumps(value.replace("\x00", ""), ensure_ascii=False)
    return "".join(
        ch
        if ord(ch) < 128
        else f"\\u{ord(ch):04x}"
        if ord(ch) <= 0xFFFF
        else f"\\U{{{ord(ch):08x}}}"
        for ch in text
    )


def _r_column(name: str) -> str:
    """A column in dplyr code: `name` in backticks, or .data[["G\\u00c9O"]] when the name
    is not ASCII (a symbol cannot hold an escape, and in a C locale a literal `GÉO`
    named no column: "object 'G\\303\\211O' not found", 2026-11-20). A backtick or a
    backslash would end or change the backticked name, so those are quoted too."""
    plain = name.isascii() and "`" not in name and "\\" not in name
    return f"`{name}`" if plain else f".data[[{_quote(name)}]]"


def _either(tests: list[str], operator: str) -> str:
    """One test as is; alternatives for one term, any of them, in parentheses."""
    return tests[0] if len(tests) == 1 else "(" + operator.join(tests) + ")"


# R ----------------------------------------------------------------------


def _r_filter(item: Filter) -> str:
    columns = [_r_column(c) for c in item.columns]
    if item.op == "contains":
        return f"str_detect({columns[0]}, fixed({_quote(str(item.value))}, ignore_case = TRUE))"
    if item.op in ("terms", "words"):
        cells = ", ".join(f'coalesce(as.character({c}), "")' for c in columns)
        haystack = f'str_c({cells}, sep = " ")'
        words = item.op == "words"
        return ",\n    ".join(
            _either(
                [
                    f"str_detect({haystack}, regex({_quote(word_start(t))}, ignore_case = TRUE))"
                    if words
                    else f"str_detect({haystack}, fixed({_quote(t)}, ignore_case = TRUE))"
                    for t in group
                ],
                " | ",
            )
            for group in term_groups(item.value)
        )
    if item.op == "is":
        value = _quote(str(item.value).strip().lower())
        return f"str_to_lower(str_trim({columns[0]})) == {value}"
    if item.op == "in":
        # One value per line: member names run long ("Measure of core inflation ...").
        values = ",\n".join(f"      {_quote(str(v).strip().lower())}" for v in item.value)
        return f"str_to_lower(str_trim({columns[0]})) %in% c(\n{values}\n    )"
    if item.op == "starts":
        return f"str_starts(as.character({columns[0]}), fixed({_quote(str(item.value))}))"
    if item.op in ("since", "until"):
        # The first day of the period: "2019/2020" and "2019" are 2019-01-01.
        day = f'str_sub(str_c(str_remove({columns[0]}, "/.*"), "-01-01"), 1, 10)'
        return f"{day} {'>=' if item.op == 'since' else '<='} {_quote(item.value)}"
    symbol = {"eq": "==", "ge": ">=", "le": "<="}[item.op]
    if isinstance(item.value, int | float) and not isinstance(item.value, bool):
        # Delimited files are read as text, so numbers are compared as numbers.
        return f"suppressWarnings(as.numeric({columns[0]})) {symbol} {item.value}"
    return f"as.character({columns[0]}) {symbol} {_quote(str(item.value))}"


def _r_json(value: Any) -> str:
    """An R literal for a JSON body (lists and named lists)."""
    if isinstance(value, dict):
        return "list(" + ", ".join(f"`{k}` = {_r_json(v)}" for k, v in value.items()) + ")"
    if isinstance(value, list):
        return "list(" + ", ".join(_r_json(v) for v in value) + ")"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if value is None:
        return "NULL"
    if isinstance(value, int | float):
        return str(value)
    return _quote(str(value))


def _needs_request(spec: Spec) -> bool:
    return bool(spec.post_json is not None or spec.post_form or spec.headers)


def _statcan_file(spec: Spec) -> bool:
    """A plain GET of a Statistics Canada file, which StatCan may answer with its captcha.

    Since November 2026 StatCan answers some automated requests with a Cloudflare
    check only a person in a browser can pass. reproduce_code writes no script for
    the services it blocks (shared/challenge_notes.py); for the files that still
    download (PUMF and LODE zips, the Delta File), the script stops with a plain
    message if StatCan starts answering with the captcha, instead of failing later
    on a "bad zip" built from the captcha page.
    """
    host = urlparse(spec.url).hostname or ""
    return (host == "statcan.gc.ca" or host.endswith(".statcan.gc.ca")) and not _needs_request(spec)


_CAPTCHA_MESSAGE = (
    "Statistics Canada answered with its captcha instead of the file: since November 2026 "
    "it blocks some automated downloads, and a script cannot pass the check."
)


def _statcan_zip(spec: Spec) -> bool:
    """A StatCan ZIP whose file is what the script delivers (a PUMF, say).

    StatCan refuses some scripted downloads (Stata's own copy gets r(679),
    2026-12-31, issue #569) and some of its .zip addresses have answered 200 with
    a web page. These scripts use a ZIP already saved under data/raw/, so a person
    can download it in a browser, and accept only a file that starts with "PK".
    Full-table ZIPs (zip_csv) are not reused: StatCan updates them under one name.
    """
    return spec.kind == "zip" and _statcan_file(spec)


# The survey's issue page, for a PUMF catalogue number such as 71M0001X.
_PUMF_ISSUE = re.compile(r"/pub/(\d{2}m\d{4}x)/(\d{7})/", re.IGNORECASE)


def _by_hand(spec: Spec) -> str:
    """What the script says when it did not get the ZIP."""
    found = _PUMF_ISSUE.search(spec.url)
    page = (
        f"https://www150.statcan.gc.ca/n1/pub/{found[1]}/{found[1]}{found[2]}-eng.htm"
        if found
        else spec.url
    )
    return (
        "Statistics Canada did not give the script this ZIP: it refuses some scripted "
        f"downloads, and some addresses answer with a web page. Open {page} in a web "
        f"browser, download {spec.url.rsplit('/', 1)[-1]}, save it as "
        f"data/raw/{spec.file_name} and run this script again."
    )


_REUSE_COMMENT = (
    "A ZIP already saved here (by an earlier run, or by you from a web browser)",
    "is used as it is. Delete it to download it again.",
)


def _reuse_comment(prefix: str) -> str:
    return "".join(f"{prefix} {line}\n" for line in _REUSE_COMMENT) + "\n"


def _r_download(spec: Spec, path: str) -> str:
    """download.file for a plain GET; httr2 when the request needs a body or headers."""
    if _statcan_zip(spec):
        return (
            f"{_reuse_comment('#')}"
            "is_zip <- function(file) {\n"
            '  file.exists(file) && identical(readBin(file, "raw", 2), charToRaw("PK"))\n'
            "}\n"
            f'if (!is_zip("{path}")) {{\n'
            f'  try(download.file({_quote(spec.url)}, "{path}", mode = "wb"))\n'
            f'  if (!is_zip("{path}")) stop({_quote(_by_hand(spec))}, call. = FALSE)\n'
            "}\n"
        )
    if _statcan_file(spec):
        return (
            "tryCatch(\n"
            f'  download.file({_quote(spec.url)}, "{path}", mode = "wb"),\n'
            f"  error = function(e) stop({_quote(_CAPTCHA_MESSAGE + ' ')}, conditionMessage(e), "
            "call. = FALSE)\n"
            ")\n"
        )
    if not _needs_request(spec):
        return f'download.file({_quote(spec.url)}, "{path}", mode = "wb")\n'
    request = f"request({_quote(spec.url)})"
    for name, value in spec.headers.items():
        request += f" |>\n  req_headers(`{name}` = {_quote(value)})"
    if spec.post_json is not None:
        request += f" |>\n  req_body_json({_r_json(spec.post_json)}, auto_unbox = TRUE)"
    if spec.post_form:
        request += f" |>\n  req_body_form(!!!{_r_json(spec.post_form)})"
    return f'{request} |>\n  req_perform(path = "{path}")\n'


def _trim_comment(prefix: str, spec: Spec) -> str:
    """Why a delimited file is cut before reading (title lines, trailing notes)."""
    parts = []
    if spec.skip_rows:
        parts.append(f"opens with {spec.skip_rows} title line(s) above its header")
    if spec.stop_at_blank:
        parts.append("ends with notes below a blank line")
    return f"{prefix} The file {' and '.join(parts)}; read the table between.\n\n"


def _r_read(spec: Spec) -> tuple[list[str], str]:
    path = f"data/raw/{spec.file_name}"
    na = (
        ', na = c("", "NA", ' + ", ".join(_quote(v) for v in spec.na_values) + ")"
        if spec.na_values
        else ""
    )
    # Every column is read as text: guessing at read time turns codes into
    # numbers ("000000001" -> 1, coordinate "2.10" -> 2.1); the standard
    # cleaning converts the columns that are really numbers.
    read_args = (
        f"delim = {_quote(spec.delimiter)}{na},\n  col_types = cols(.default = col_character())"
    )
    lines_locale = ""
    if spec.encoding != "utf-8":
        # read_lines re-encodes to UTF-8, so only a read of the file itself needs it.
        lines_locale = f", locale = locale(encoding = {_quote(spec.encoding)})"
        if not (spec.skip_rows or spec.stop_at_blank):
            read_args += lines_locale
    download = _r_download(spec, path)
    fetch_packages = ["httr2"] if _needs_request(spec) else []
    if spec.kind == "csv" and (spec.skip_rows or spec.stop_at_blank):
        stop = (
            'lines <- lines[seq_len(match(TRUE, str_trim(lines) == "", nomatch = length(lines) + 1) - 1)]\n'
            if spec.stop_at_blank
            else ""
        )
        read = (
            f"{_trim_comment('#', spec)}"
            f'lines <- read_lines("{path}", skip = {spec.skip_rows}{lines_locale})\n'
            f"{stop}"
            f'data <- read_delim(I(str_c(lines, collapse = "\\n")), {read_args})\n'
        )
        return ["readr", "stringr", *fetch_packages], f"{download}\n{read}"
    if spec.kind == "csv":
        read = f'data <- read_delim("{path}", {read_args})\n'
        return ["readr", *fetch_packages], f"{download}\n{read}"
    if spec.kind == "file":
        return fetch_packages, download
    if spec.kind in ("zip", "zip_csv"):
        folder = f"data/raw/{spec.file_name.removesuffix('.zip')}"
        # zip::unzip, namespaced because base R's utils::unzip shares the name,
        # reads the non-UTF-8 member names in StatCan PUMF ZIPs that base R
        # rejects ("invalid multibyte string", 2026-09-25).
        code = (
            f"{download}"
            f'zip::unzip("{path}", exdir = "{folder}")\n'
            + ("\n" if _statcan_zip(spec) else f'file.remove("{path}")\n\n')
            + f'data_files <- list.files("{folder}", full.names = TRUE, recursive = TRUE)\n'
        )
        if spec.kind == "zip":
            return ["zip", *fetch_packages], code
        if spec.member_pattern:
            pick = (
                "data_files <- data_files[\n"
                f"  str_detect(basename(data_files), fixed({_quote(spec.member_pattern)}))\n"
                "]\n"
            )
        else:
            pick = (
                "\n# The ZIP may also hold a metadata file; read the data file.\n\n"
                'data_files <- data_files[str_detect(data_files, "[.](csv|txt)$")]\n'
                'data_files <- data_files[!str_detect(str_to_lower(data_files), "metadata")]\n'
            )
        read = f"data <- read_delim(data_files[1], {read_args})\n"
        return ["readr", "stringr", "zip", *fetch_packages], f"{code}{pick}{read}"
    if spec.kind == "xlsx":
        sheet = f", sheet = {_quote(spec.sheet)}" if spec.sheet else ""
        start = f", start_row = {spec.skip_rows + 1}" if spec.skip_rows else ""
        read = f'data <- read_xlsx("{path}"{sheet}{start})\n'
        return ["openxlsx2", *fetch_packages], f"{download}\n{read}"
    if spec.kind == "json":
        request = f"response <- request({_quote(spec.url)})"
        for name, value in spec.headers.items():
            request += f" |>\n  req_headers(`{name}` = {_quote(value)})"
        if spec.post_json is not None:
            request += f" |>\n  req_body_json({_r_json(spec.post_json)}, auto_unbox = TRUE)"
        if spec.post_form:
            request += f" |>\n  req_body_form(!!!{_r_json(spec.post_form)})"
        request += " |>\n  req_perform()\n"
        save = f'\nwriteLines(resp_body_string(response), "{path}")\n\n'
        packages = ["httr2", "jsonlite", "tibble"]
        if spec.single_object:
            body = (
                "# One record: nested fields become dotted column names in one row.\n\n"
                f'payload <- fromJSON("{path}")\n'
                "data <- as_tibble(as.list(unlist(payload)))\n"
            )
        elif spec.columnar:
            body = f'payload <- fromJSON("{path}")\ndata <- as_tibble(payload)\n'
        elif spec.records_dict:
            packages.append("dplyr")
            walk = "".join(f"[[{_quote(k)}]]" for k in spec.records_path)
            body = (
                "# Records keyed by name: one row each, the name in `key`.\n\n"
                f'payload <- fromJSON("{path}", flatten = TRUE)\n'
                f'data <- bind_rows(payload{walk}, .id = "key")\n'
            )
        elif spec.name_value:
            packages += ["dplyr", "purrr"]
            walk = "".join(f"[[{_quote(k)}]]" for k in spec.records_path)
            body = (
                "# Each row is a list of {Name, Value: {Literal}} cells.\n\n"
                f'payload <- fromJSON("{path}", simplifyVector = FALSE)\n'
                f"data <- payload{walk} |>\n"
                "  map(\\(row) set_names(\n"
                "    map(row, \\(cell) cell$Value$Literal %||% NA),\n"
                '    map_chr(row, "Name")\n'
                "  )) |>\n"
                "  bind_rows()\n"
            )
        elif spec.each_item:
            packages += ["dplyr", "purrr"]
            parent = "".join(f"[[{_quote(k)}]]" for k in spec.records_path[:-1])
            last = _quote(spec.records_path[-1])
            body = (
                "# One object per requested item; its rows also get the item's own\n"
                "# fields (for WDS: vectorId, productId, coordinate).\n\n"
                f'payload <- fromJSON("{path}", simplifyVector = FALSE)\n'
                "data <- payload |>\n"
                "  map(\\(item) {\n"
                f"    parent <- item{parent}\n"
                "    # An item the source could not serve (a WDS FAILED vector) has no rows.\n\n"
                f"    if (!is.list(parent) || is.null(parent[[{last}]])) return(NULL)\n"
                "    scalars <- keep(parent, \\(value) length(value) == 1 && !is.list(value))\n"
                f"    parent[[{last}]] |>\n"
                "      map(\\(row) {\n"
                "        row <- compact(row)\n"
                "        as_tibble(c(scalars[setdiff(names(scalars), names(row))], row))\n"
                "      }) |>\n"
                "      list_rbind()\n"
                "  }) |>\n"
                "  list_rbind()\n"
            )
        elif spec.record_field:
            keys = [*spec.records_path, *spec.record_field.split(".")]
            walk = "".join(f"[[{_quote(k)}]]" for k in keys)
            table = f"payload{walk}"
            if "." in spec.record_field:
                # Objects inside the fields (a point, say) become dotted columns.
                table = f"jsonlite::flatten({table})"
            body = f'payload <- fromJSON("{path}")\ndata <- as_tibble({table})\n'
        else:
            walk = "".join(f"[[{_quote(k)}]]" for k in spec.records_path)
            body = (
                f'payload <- fromJSON("{path}", flatten = TRUE)\ndata <- as_tibble(payload{walk})\n'
            )
        return packages, request + save + body
    if spec.kind == "sdmx":
        return (
            ["httr2", "purrr", "tibble", "xml2"],
            (
                f"request({_quote(spec.url)}) |>\n"
                f'  req_perform(path = "{path}")\n\n'
                "# SDMX-ML: each Series holds its key and attributes as <Value id= value=/>,\n"
                "# then one Obs per period. One row per observation. local-name() finds\n"
                "# the elements whatever their namespace prefix (generic:, message:).\n\n"
                f'document <- read_xml("{path}")\n'
                "id_values <- \\(node, path) {\n"
                "  values <- xml_find_all(node, path)\n"
                '  set_names(as.list(xml_attr(values, "value")), xml_attr(values, "id"))\n'
                "}\n"
                "data <- xml_find_all(document, \"//*[local-name()='Series']\") |>\n"
                "  map(\\(series) {\n"
                "    series_fields <- c(\n"
                "      id_values(series, \"./*[local-name()='SeriesKey']/*[local-name()='Value']\"),\n"
                "      id_values(series, \"./*[local-name()='Attributes']/*[local-name()='Value']\")\n"
                "    )\n"
                "    xml_find_all(series, \"./*[local-name()='Obs']\") |>\n"
                "      map(\\(obs) as_tibble(c(\n"
                "        series_fields,\n"
                "        id_values(obs, \"./*[local-name()='Attributes']/*[local-name()='Value']\"),\n"
                "        list(\n"
                "          TIME_PERIOD = xml_attr(\n"
                '            xml_find_first(obs, "./*[local-name()=\'ObsDimension\']"), "value"\n'
                "          ),\n"
                "          OBS_VALUE = xml_attr(\n"
                '            xml_find_first(obs, "./*[local-name()=\'ObsValue\']"), "value"\n'
                "          )\n"
                "        )\n"
                "      ))) |>\n"
                "      list_rbind()\n"
                "  }) |>\n"
                "  list_rbind()\n"
            ),
        )
    if spec.kind == "html_table":
        return (
            ["rvest", "xml2"],
            (
                f"page <- read_html({_quote(spec.url)})\n"
                f'write_html(page, "{path}")\n\n'
                'tables <- page |>\n  html_elements("table") |>\n  html_table()\n'
                f"data <- tables[[{spec.html_table_index + 1}]]\n"
            ),
        )
    if spec.kind == "feed":
        return (
            ["dplyr", "tibble", "xml2", *fetch_packages],
            (
                f"{download}\n"
                f'feed <- read_xml("{path}")\n'
                "xml_ns_strip(feed)\n"
                'entries <- xml_find_all(feed, "//item | //entry")\n'
                'links <- xml_find_first(entries, "./link")\n\n'
                "# RSS puts the link in the text, Atom in an href attribute.\n\n"
                "data <- tibble(\n"
                '  title = xml_text(xml_find_first(entries, "./title")),\n'
                '  link = coalesce(na_if(xml_text(links), ""), xml_attr(links, "href")),\n'
                '  date = xml_text(xml_find_first(entries, "./pubDate | ./updated | ./published"))\n'
                ")\n"
            ),
        )
    return [], download


def render_r(spec: Spec, tool: str) -> tuple[str, list[str]]:
    spec = _safe_spec(spec)
    native = spec.native.get("r")
    packages, read = (list(native.imports), native.body) if native else _r_read(spec)
    prepare: list[str] = []
    if spec.header_prefix:
        packages.append("stringr")
        prepare.append(
            f"# Drop the {spec.header_prefix!r} that marks the header row.\n\n"
            "data <- data |>\n"
            f'  rename_with(\\(name) str_remove(name, "^{spec.header_prefix}"))\n'
        )
    r_conditions = [c for c in map(_r_filter, spec.filters) if c]
    if r_conditions:
        packages += ["dplyr", "stringr"]
        conditions = ",\n    ".join(r_conditions)
        prepare.append(
            "# Keep the rows the MapleStats tool kept.\n\n"
            f"data <- data |>\n  filter(\n    {conditions}\n  )\n"
        )
    if "r" in spec.prepare:
        packages += spec.prepare["r"].imports
        prepare.append(spec.prepare["r"].body)
    if spec.sort_by:
        packages.append("dplyr")
        column = _r_column(spec.sort_by)
        keys = [f"suppressWarnings(as.numeric({column}))", column]
        if spec.sort_descending:
            keys = [f"desc({key})" for key in keys]
        prepare.append(
            "# Numbers sort as numbers, other text as text (columns are read as text).\n\n"
            f"data <- data |>\n  arrange({', '.join(keys)})\n"
        )
    if spec.kind not in ("zip", "file"):
        packages.append("janitor")
        if spec.summary:
            packages.append("tibble")
        prepare.append("data <- data |>\n  clean_names()\n")
        source = spec.source
        if native and source == "statcan_vectors":
            source = "statcan_vectors_cansim"
        specific = cleaning.specific("r", source)
        if specific:
            packages += specific.imports
            prepare.append(specific.body)
        packages += cleaning.generic("r", spec.delimiter).imports
        prepare.append(cleaning.generic("r", spec.delimiter).body)
    # zip is called as zip::unzip, not attached, so it does not mask utils::unzip.
    libraries = "".join(f"library({p})\n" for p in sorted(set(packages)) if p != "zip")
    setup = _join(
        "# 0. Setup ----\n",
        libraries,
        'dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)\n',
    )
    sections = [_header("#", spec, tool), setup, "# 1. Read inputs ----\n", read]
    if spec.kind not in ("zip", "file"):
        check = f"stopifnot({_quote(spec.url + ' returned no rows')} = nrow(data) > 0)\n"
        sections += ["# 2. Check inputs ----\n", check, "# 3. Prepare data ----\n", *prepare]
        if spec.summary:
            sections += ["# 4. Summarize ----\n", _R_SUMMARY]
    return _join(*sections), sorted(set(packages))


# Python -------------------------------------------------------------------


def _py_filter(item: Filter) -> str:
    if item.op == "contains":
        return (
            f"pl.col({item.columns[0]!r}).cast(pl.Utf8).str.to_lowercase()"
            f".str.contains({str(item.value).lower()!r}, literal=True)"
        )
    if item.op in ("terms", "words"):
        parts = ", ".join(f'pl.col({c!r}).cast(pl.Utf8).fill_null("")' for c in item.columns)
        haystack = f'pl.concat_str([{parts}], separator=" ").str.to_lowercase()'
        words = item.op == "words"
        return ",\n    ".join(
            _either(
                [
                    f"{haystack}.str.contains({word_start(t)!r})"
                    if words
                    else f"{haystack}.str.contains({t!r}, literal=True)"
                    for t in group
                ],
                " | ",
            )
            for group in term_groups(item.value)
        )
    if item.op == "is":
        return (
            f"pl.col({item.columns[0]!r}).cast(pl.Utf8).str.strip_chars().str.to_lowercase()"
            f" == {str(item.value).strip().lower()!r}"
        )
    if item.op == "in":
        # One value per line: member names run long ("Measure of core inflation ...").
        values = "".join(f"            {str(v).strip().lower()!r},\n" for v in item.value)
        return (
            f"pl.col({item.columns[0]!r}).cast(pl.Utf8).str.strip_chars().str.to_lowercase()"
            f".is_in(\n        [\n{values}        ]\n    )"
        )
    if item.op == "starts":
        return f"pl.col({item.columns[0]!r}).cast(pl.Utf8).str.starts_with({str(item.value)!r})"
    if item.op in ("since", "until"):
        # The first day of the period: "2019/2020" and "2019" are 2019-01-01.
        first = f'pl.col({item.columns[0]!r}).str.replace("/.*", "")'
        symbol = ">=" if item.op == "since" else "<="
        return f'({first} + "-01-01").str.slice(0, 10) {symbol} {item.value!r}'
    symbol = {"eq": "==", "ge": ">=", "le": "<="}[item.op]
    column = f"pl.col({item.columns[0]!r})"
    if isinstance(item.value, int | float):
        column += ".cast(pl.Float64, strict=False)"
    else:
        column += ".cast(pl.Utf8)"
    return f"{column} {symbol} {item.value!r}"


# What a generated script tells a server it is: MapleStats' own name and address, the
# same as the CFIA scripts (reproduce/cfia.py). Scripts never pose as a web browser.
SCRIPT_USER_AGENT = (
    "MapleStats MCP reproduction script (https://github.com/dsanchezp18/maplestats-mcp)"
)

# NOT USED. Kept only as a record, for the project owner to decide on later.
# Until 2026-11-18 the Python scripts sent this browser-like User-Agent, added
# because some government file servers answer 403 to httpx's default one. Since
# Statistics Canada began blocking automated clients with a captcha (November
# 2026), the owner asked that no code look like an attempt to get past such a
# block, so scripts send SCRIPT_USER_AGENT instead. If a server is found that
# refuses SCRIPT_USER_AGENT but accepts this, record it here before deciding.
_RETIRED_BROWSER_LIKE_USER_AGENT = "Mozilla/5.0 (compatible; research script)"


def _py_fetch(spec: Spec) -> str:
    # http2=True is required: StatCan drops TLS connections from clients that
    # offer only HTTP/1.1 (see shared/http.py), so a plain httpx.get fails there.
    headers = f", headers={spec.headers!r}" if spec.headers else ""
    if spec.post_json is not None:
        call = f"client.post({spec.url!r}, json={spec.post_json!r}{headers})"
    elif spec.post_form:
        call = f"client.post({spec.url!r}, data={spec.post_form!r}{headers})"
    else:
        call = f"client.get({spec.url!r}{headers})"
    # Some government file servers answer 403 to httpx's default User-Agent, so the
    # script names itself (see SCRIPT_USER_AGENT).
    if _statcan_zip(spec):
        return (
            f"{_reuse_comment('#')}"
            'if not (raw_path.exists() and raw_path.read_bytes()[:2] == b"PK"):\n'
            "    try:\n"
            "        with httpx.Client(\n"
            "            http2=True,\n"
            "            follow_redirects=True,\n"
            "            timeout=300,\n"
            f'            headers={{"User-Agent": "{SCRIPT_USER_AGENT}"}},\n'
            "        ) as client:\n"
            f"            response = {call}\n"
            "        response.raise_for_status()\n"
            "    except httpx.HTTPError as problem:\n"
            f"        raise RuntimeError({_by_hand(spec)!r}) from problem\n"
            '    if not response.content.startswith(b"PK"):\n'
            f"        raise RuntimeError({_by_hand(spec)!r})\n"
            "    raw_path.write_bytes(response.content)\n"
        )
    return (
        "with httpx.Client(\n"
        "    http2=True,\n"
        "    follow_redirects=True,\n"
        "    timeout=300,\n"
        f'    headers={{"User-Agent": "{SCRIPT_USER_AGENT}"}},\n'
        ") as client:\n"
        f"    response = {call}\n"
        + (
            # Checked before writing, so the captcha page is never saved as the file.
            'if response.headers.get("cf-mitigated", "").lower() == "challenge":\n'
            f"    raise RuntimeError({_CAPTCHA_MESSAGE!r})\n"
            "response.raise_for_status()\n"
            "raw_path.write_bytes(response.content)\n"
            if _statcan_file(spec)
            else "response.raise_for_status()\nraw_path.write_bytes(response.content)\n"
        )
    )


def _py_encoding(spec: Spec) -> str:
    return "cp1252" if spec.encoding == "windows-1252" else spec.encoding


def py_read(spec: Spec) -> tuple[list[str], str]:
    imports = ["from pathlib import Path", "import httpx", "import polars as pl"]
    null = f", null_values={spec.na_values!r}" if spec.na_values else ""
    # infer_schema=False reads every column as text, so codes keep their
    # form ("000000001", coordinate "2.10"); the standard cleaning converts
    # the columns that are really numbers.
    read_args = f"separator={spec.delimiter!r}, infer_schema=False{null}"
    fetch = _py_fetch(spec)
    if spec.kind == "csv" and (spec.skip_rows or spec.stop_at_blank):
        imports.append("import io")
        stop = (
            "lines = lines[: next((i for i, line in enumerate(lines) if not line.strip()), len(lines))]\n"
            if spec.stop_at_blank
            else ""
        )
        return imports, (
            f"{fetch}\n"
            f"{_trim_comment('#', spec)}"
            f'lines = raw_path.read_text(encoding="{_py_encoding(spec)}", errors="replace").splitlines()[{spec.skip_rows}:]\n'
            f"{stop}"
            f'data = pl.read_csv(io.StringIO("\\n".join(lines)), {read_args})\n'
        )
    if spec.kind == "csv" and spec.encoding != "utf-8":
        imports.append("import io")
        text = f'raw_path.read_text(encoding="{_py_encoding(spec)}", errors="replace")'
        return imports, f"{fetch}\ndata = pl.read_csv(io.StringIO({text}), {read_args})\n"
    if spec.kind == "csv":
        return imports, f"{fetch}\ndata = pl.read_csv(raw_path, {read_args})\n"
    if spec.kind == "sdmx":
        imports.append("import xml.etree.ElementTree as ET")
        return imports, (
            f"{fetch}\n"
            "# SDMX-ML: each Series holds its key and attributes as <Value id= value=/>,\n"
            "# then one Obs per period. One row per observation.\n\n"
            "root = ET.fromstring(raw_path.read_bytes())\n"
            "records = [\n"
            "    {\n"
            '        **{v.get("id"): v.get("value") for v in series.findall("{*}SeriesKey/{*}Value")},\n'
            '        **{v.get("id"): v.get("value") for v in series.findall("{*}Attributes/{*}Value")},\n'
            '        **{v.get("id"): v.get("value") for v in obs.findall("{*}Attributes/{*}Value")},\n'
            '        **{"TIME_PERIOD": v.get("value") for v in obs.findall("{*}ObsDimension")},\n'
            '        **{"OBS_VALUE": v.get("value") for v in obs.findall("{*}ObsValue")},\n'
            "    }\n"
            '    for series in root.findall(".//{*}Series")\n'
            '    for obs in series.findall("{*}Obs")\n'
            "]\n"
            "data = pl.DataFrame(records, infer_schema_length=None)\n"
        )
    if spec.kind in ("zip", "zip_csv"):
        imports.append("import zipfile")
        if spec.kind == "zip":
            return imports, (
                f"{fetch}\n"
                "with zipfile.ZipFile(raw_path) as archive:\n"
                "    archive.extractall(RAW_DIR / raw_path.stem)\n"
            )
        pick = (
            f"if {spec.member_pattern!r} in n"
            if spec.member_pattern
            else 'if n.lower().endswith((".csv", ".txt")) and "metadata" not in n.lower()'
        )
        return imports, (
            f"{fetch}\n"
            "# The ZIP may also hold a metadata file; read the data file.\n\n"
            "with zipfile.ZipFile(raw_path) as archive:\n"
            f"    data_name = next(n for n in archive.namelist() {pick})\n"
            "    archive.extract(data_name, RAW_DIR)\n\n"
            f"data = pl.read_csv(RAW_DIR / data_name, {read_args})\n"
        )
    if spec.kind == "xlsx":
        sheet = f", sheet_name={spec.sheet!r}" if spec.sheet else ""
        header = f', read_options={{"header_row": {spec.skip_rows}}}' if spec.skip_rows else ""
        return imports, f"{fetch}\ndata = pl.read_excel(raw_path{sheet}{header})\n"
    if spec.kind == "json":
        imports.append("import json")
        payload = 'payload = json.loads(raw_path.read_text(encoding="utf-8"))\n'
        walk = "".join(f"[{k!r}]" for k in spec.records_path)
        if spec.single_object:
            records = (
                "# One record: nested fields become dotted column names in one row.\n\n"
                "records = [payload]\n"
            )
        elif spec.records_dict:
            records = (
                "# Records keyed by name: one row each, the name in `key`.\n\n"
                f'records = [{{"key": key, **value}} for key, value in payload{walk}.items()]\n'
            )
        elif spec.columnar:
            return imports, f"{fetch}\n{payload}data = pl.DataFrame(payload, strict=False)\n"
        elif spec.name_value:
            records = (
                "# Each row is a list of {Name, Value: {Literal}} cells.\n\n"
                "records = [\n"
                '    {cell["Name"]: (cell.get("Value") or {}).get("Literal") for cell in row}\n'
                f"    for row in payload{walk}\n"
                "]\n"
            )
        elif spec.each_item:
            parent = "".join(f"[{k!r}]" for k in spec.records_path[:-1])
            records = (
                "# One object per requested item; its rows also get the item's own\n"
                "# fields (for WDS: vectorId, productId, coordinate).\n\n"
                "records = [\n"
                "    {\n"
                f"        **{{\n"
                f"            key: value\n"
                f"            for key, value in item{parent}.items()\n"
                "            if not isinstance(value, (dict, list))\n"
                "        },\n"
                "        **row,\n"
                "    }\n"
                "    for item in payload\n"
                "    # An item the source could not serve (a WDS FAILED vector) has no rows.\n"
                f"    if isinstance(item{parent}, dict) and {spec.records_path[-1]!r} in item{parent}\n"
                f"    for row in item{walk}\n"
                "]\n"
            )
        elif spec.record_field:
            keys = "".join(f"[{k!r}]" for k in spec.record_field.split("."))
            records = f"records = [row{keys} for row in payload{walk}]\n"
        else:
            records = f"records = payload{walk}\n"
        # Some sources mix types within a field (census profile values).
        normalize = "data = pl.json_normalize(records, strict=False)\n"
        return imports, f"{fetch}\n{payload}{records}{normalize}"
    if spec.kind == "html_table":
        imports += ["import io", "import pandas as pd"]
        return imports, (
            f"{fetch}\n"
            "# polars has no HTML reader; pandas parses the page's tables once.\n\n"
            "tables = pd.read_html(io.StringIO(response.text))\n"
            f"data = pl.from_pandas(tables[{spec.html_table_index}])\n"
        )
    if spec.kind == "feed":
        imports.append("import xml.etree.ElementTree as ET")
        return imports, (
            f"{fetch}\n"
            "# RSS items and Atom entries become one row each; Atom puts the link in href.\n\n"
            "root = ET.fromstring(response.content)\n"
            "rows = []\n"
            "for entry in root.iter():\n"
            '    if entry.tag.rsplit("}", 1)[-1] not in ("item", "entry"):\n'
            "        continue\n"
            '    fields = {child.tag.rsplit("}", 1)[-1]: child for child in entry}\n'
            '    link = fields.get("link")\n'
            '    dates = [fields[k].text for k in ("pubDate", "updated", "published") if k in fields]\n'
            "    rows.append(\n"
            "        {\n"
            '            "title": fields["title"].text if "title" in fields else None,\n'
            '            "link": (link.text or link.get("href")) if link is not None else None,\n'
            '            "date": dates[0] if dates else None,\n'
            "        }\n"
            "    )\n"
            "data = pl.DataFrame(rows)\n"
        )
    return imports, fetch


def py_prepare(spec: Spec) -> list[str]:
    """Header fix, filters and sort, shared by the Python and Stata scripts."""
    blocks: list[str] = []
    if spec.header_prefix:
        blocks.append(
            f"# Drop the {spec.header_prefix!r} that marks the header row.\n\n"
            f"data = data.rename(lambda name: name.removeprefix({spec.header_prefix!r}))\n"
        )
    py_conditions = [c for c in map(_py_filter, spec.filters) if c]
    if py_conditions:
        conditions = ",\n    ".join(py_conditions)
        blocks.append(
            "# Keep the rows the MapleStats tool kept.\n\n"
            f"data = data.filter(\n    {conditions},\n)\n"
        )
    if "python" in spec.prepare:
        blocks.append(spec.prepare["python"].body)
    if spec.sort_by:
        column = f"pl.col({spec.sort_by!r})"
        blocks.append(
            "# Numbers sort as numbers, other text as text (columns are read as text).\n\n"
            "data = data.sort(\n"
            f"    [{column}.cast(pl.Float64, strict=False), {column}.cast(pl.Utf8)],\n"
            f"    descending={spec.sort_descending},\n"
            "    nulls_last=True,\n"
            ")\n"
        )
    return blocks


def _py_imports(lines: list[str]) -> str:
    unique = sorted(set(lines), key=lambda line: (line.startswith("from"), line))
    stdlib = [line for line in unique if line.split()[1].split(".")[0] in _STDLIB]
    third = [line for line in unique if line not in stdlib]
    return _join("\n".join(stdlib), "\n".join(third))


def py_packages(imports: list[str], spec: Spec) -> list[str]:
    names = {
        "httpx": "httpx[http2]",
        "polars": "polars",
        "pandas": "pandas",
        "certifi": "certifi",
        "bs4": "beautifulsoup4",
    }
    packages = {names[line.split()[1]] for line in imports if line.split()[1] in names}
    if "pandas" in packages:
        packages |= {"lxml", "pyarrow"}
    if spec.kind == "xlsx":
        packages.add("fastexcel")  # polars' Excel reader
    return sorted(packages)


def _py_loaded(spec: Spec) -> tuple[list[str], str]:
    native = spec.native.get("python")
    return (list(native.imports), native.body) if native else py_read(spec)


def render_python(spec: Spec, tool: str) -> tuple[str, list[str]]:
    spec = _safe_spec(spec)
    imports, read = _py_loaded(spec)
    imports += spec.prepare["python"].imports if "python" in spec.prepare else []
    packages = py_packages(imports, spec)
    prepare = py_prepare(spec)
    if spec.kind not in ("zip", "file"):
        specific = cleaning.specific("python", spec.source)
        if specific:
            imports += specific.imports
            prepare.append(specific.body)
        imports += cleaning.generic("python", spec.delimiter).imports
        prepare.append(cleaning.generic("python", spec.delimiter).body)
    setup = _join(
        "# %% 0. Setup\n",
        _py_imports(imports),
        'RAW_DIR = Path("data/raw")\n'
        "RAW_DIR.mkdir(parents=True, exist_ok=True)\n"
        f'raw_path = RAW_DIR / "{spec.file_name}"\n',
    )
    sections = [_header("#", spec, tool), setup, "# %% 1. Read inputs\n", read]
    if spec.kind not in ("zip", "file"):
        check = f"assert data.height > 0, {json.dumps(spec.url + ' returned no rows')}\n"
        sections += ["# %% 2. Check inputs\n", check, "# %% 3. Prepare data\n", *prepare]
        if spec.summary:
            sections += ["# %% 4. Summarize\n", _PY_SUMMARY]
    return _join(*sections), packages


# Stata ----------------------------------------------------------------------


def _stata_literals(code: str) -> str:
    """Python code whose string literals hold nothing Stata's parser acts on.

    Stata reads a `python:` block through its do-file parser, so a filter
    value holding "$x", a backtick, "/*", "*/" or " // " could expand a macro
    or open a comment there. Each such character is written as a \\xNN
    escape inside the literal, so Python still decodes the same value.
    Literals without them are left exactly as they are.
    """
    if not _STATA_ACTIVE.search(code):
        return code
    starts = [0]
    for line in code.splitlines(keepends=True):
        starts.append(starts[-1] + len(line))

    def offset(position: tuple[int, int]) -> int:
        return starts[position[0] - 1] + position[1]

    edits: list[tuple[int, int, str]] = []
    raw_fstring = False
    for token in tokenize.generate_tokens(io.StringIO(code).readline):
        if token.type == tokenize.FSTRING_START:
            raw_fstring = "r" in token.string.lower()
        if token.type == tokenize.STRING and _STATA_ACTIVE.search(token.string):
            value = ast.literal_eval(token.string)
            text = _STATA_ACTIVE.sub(lambda m: _hex_escapes(m.group()), repr(value))
            edits.append((offset(token.start), offset(token.end), text))
        elif token.type == tokenize.FSTRING_MIDDLE and not raw_fstring:
            start, end = offset(token.start), offset(token.end)
            middle = code[start:end]
            if _STATA_ACTIVE.search(middle):
                edits.append(
                    (start, end, _STATA_ACTIVE.sub(lambda m: _hex_escapes(m.group()), middle))
                )
    for start, end, text in reversed(edits):
        code = code[:start] + text + code[end:]
    return code


def _string_spans(statement: str) -> list[tuple[int, int]]:
    """Where the string literals (whole f-strings included) sit in a one-line statement."""
    spans: list[tuple[int, int]] = []
    depth, start = 0, 0
    try:
        for token in tokenize.generate_tokens(io.StringIO(statement).readline):
            if token.type == tokenize.FSTRING_START:
                if depth == 0:
                    start = token.start[1]
                depth += 1
            elif token.type == tokenize.FSTRING_END:
                depth -= 1
                if depth == 0:
                    spans.append((start, token.end[1]))
            elif token.type == tokenize.STRING and depth == 0:
                spans.append((token.start[1], token.end[1]))
    except (tokenize.TokenError, SyntaxError):
        return []
    return spans


def _tidy_brackets(statement: str) -> str:
    """Drop the spaces that joining a statement's lines leaves inside brackets
    ("f( a, )" -> "f(a)"), outside its string literals: a filter value such as
    "Canada ( excluding territories )" must reach Python as written."""
    if not re.search(r"[(\[{] |,? [)\]}]", statement):
        return statement
    out: list[str] = []
    last = 0
    for start, end in [*_string_spans(statement), (len(statement), len(statement))]:
        code = re.sub(r"([(\[{]) ", r"\1", statement[last:start])
        out.append(re.sub(r",? ([)\]}])", r"\1", code) + statement[start:end])
        last = end
    return "".join(out)


def stata_statements(code: str) -> str:
    """Python rewritten for a Stata `python:` block.

    Stata 18 in batch mode compiles the block one physical line at a time
    (checked 2026-09-25): a call split over lines, and even a two-line `for`
    or `with` block, is a SyntaxError. So each statement becomes one line;
    a block whose body is plain statements becomes `header: a; b`; a block
    with nested blocks runs through exec() on one line.
    """
    code = _stata_literals(code)
    lines = code.splitlines(keepends=True)
    comments: dict[int, int] = {}
    statements: list[str] = []
    start: int | None = None
    for token in tokenize.generate_tokens(io.StringIO(code).readline):
        if token.type == tokenize.COMMENT:
            comments[token.start[0]] = token.start[1]
            continue
        if token.type in (tokenize.NL, tokenize.INDENT, tokenize.DEDENT):
            continue
        if start is None and token.type not in (tokenize.NEWLINE, tokenize.ENDMARKER):
            start = token.start[0]
        if token.type == tokenize.NEWLINE and start is not None:
            parts = [
                lines[row - 1][: comments.get(row, len(lines[row - 1]))]
                for row in range(start, token.end[0] + 1)
            ]
            indent = parts[0][: len(parts[0]) - len(parts[0].lstrip())]
            joined = _tidy_brackets(" ".join(part.strip() for part in parts))
            statements.append(indent + joined)
            start = None
    chunks: list[list[str]] = []
    for statement in statements:
        if statement.startswith((" ", "\t")) and chunks:
            chunks[-1].append(statement)
        else:
            chunks.append([statement])
    out: list[str] = []
    for chunk in chunks:
        body = [line.strip() for line in chunk[1:]]
        depths = {len(line) - len(line.lstrip()) for line in chunk[1:]}
        if len(chunk) == 1:
            out.append(chunk[0])
        elif len(depths) == 1 and not any(line.endswith(":") for line in body):
            out.append(f"{chunk[0]} {'; '.join(body)}")
        else:
            out.append(f"exec({chr(10).join(chunk) + chr(10)!r})")
    return "\n".join(out) + "\n"


def _stata_checks_in_python(spec: Spec) -> bool:
    """Whether the Python block checks the rows, right after the read.

    Filters and the tool's own steps may leave no rows, and the tool then
    returns an empty table, so Stata must not assert after them: the block
    checks the download before them instead, as the Python script does.
    Without them the do-file keeps its own check after the import.
    """
    return spec.kind not in ("zip", "file") and bool(spec.filters or "python" in spec.prepare)


def _stata_python_block(spec: Spec, csv_name: str) -> tuple[str, list[str]]:
    imports, read = _py_loaded(spec)
    # Valet's one-column-per-series table is made long here, as in Python.
    valet = cleaning.specific("python", spec.source) if spec.source == "valet" else None
    imports += spec.prepare["python"].imports if "python" in spec.prepare else []
    packages = py_packages(imports, spec)
    # CSV has no nested values: lists and records go to Stata as JSON text.
    flatten = (
        "nested = [name for name, dtype in data.schema.items() if dtype.is_nested()]\n"
        "data = data.with_columns(\n"
        "    pl.col(name).map_elements(\n"
        "        lambda value: json.dumps(\n"
        "            value.to_list() if isinstance(value, pl.Series) else value, default=str\n"
        "        ),\n"
        "        return_dtype=pl.Utf8,\n"
        "    )\n"
        "    for name in nested\n"
        ")\n"
    )
    table = (
        []
        if spec.kind in ("zip", "file")
        else [
            *(
                [f"assert data.height > 0, {json.dumps(spec.url + ' returned no rows')}\n"]
                if _stata_checks_in_python(spec)
                else []
            ),
            *py_prepare(spec),
            *([valet.body] if valet else []),
            flatten,
            f'data.write_csv(RAW_DIR / "{csv_name}")\n',
        ]
    )
    body = _join(
        _py_imports([*imports, "import json"]),
        f'RAW_DIR = Path("data/raw")\nRAW_DIR.mkdir(parents=True, exist_ok=True)\n'
        f'raw_path = RAW_DIR / "{spec.file_name}"\n',
        read,
        *table,
    )
    return f"python:\n{stata_statements(body)}end\n", packages


# stringcols(_all): every column comes in as text, so codes keep their form
# ("000000001", coordinate "2.10"); the standard cleaning destrings the rest.
# bindquote(strict) and maxquotedrows(unlimited): a quoted cell holding line
# breaks stays one cell (an Ottawa ArcGIS layer gave 18 rows for 10 without).
_STATA_IMPORT = (
    'clear varnames(1) encoding("utf-8") stringcols(_all) bindquote(strict) '
    "maxquotedrows(unlimited)"
)


def _stata_import(spec: Spec) -> str:
    return _STATA_IMPORT.replace('encoding("utf-8")', f'encoding("{spec.encoding}")')


def _stata_import_command(source: str, options: str) -> str:
    """import delimited, again without maxquotedrows() where that option is
    refused (OpenDTA, a free do-file engine)."""
    plain = options.replace(" maxquotedrows(unlimited)", "")
    return (
        f"capture import delimited {source}, {options}\n"
        "if _rc {\n"
        f"    import delimited {source}, {plain}\n"
        "}\n"
    )


def render_stata(spec: Spec, tool: str) -> tuple[str, list[str]]:
    spec = _safe_spec(spec)
    path = f"data/raw/{spec.file_name}"
    delimiters = "" if spec.delimiter == "," else f' delimiters("{spec.delimiter}")'
    simple = not (
        spec.filters
        or "python" in spec.native
        or "python" in spec.prepare
        or spec.na_values
        or spec.sort_by
        or spec.stop_at_blank
        or (spec.kind == "csv" and spec.skip_rows)
        or _needs_request(spec)
        or "statcan.gc.ca" in spec.url
        # A sheet name Stata's parser would act on goes through Python instead.
        or not _stata_safe_text(spec.sheet)
    )
    packages: list[str] = []
    if spec.kind == "csv" and simple:
        read = f'copy "{spec.url}" "{path}", replace\n' + _stata_import_command(
            f'"{path}"', _stata_import(spec) + delimiters
        )
    elif spec.kind == "zip_csv" and simple:
        folder = f"data/raw/{spec.file_name.removesuffix('.zip')}"
        read = (
            f'local folder "{folder}"\n'
            f'copy "{spec.url}" "{path}", replace\n'
            'capture mkdir "`folder\'"\n\n'
            "* unzipfile extracts into the working directory; tar (Windows 10+, macOS,\n"
            "* Linux) extracts into the folder without a cd.\n\n"
            f'shell tar -xf "{path}" -C "`folder\'"\n\n'
            "* The ZIP may also hold a metadata CSV; read the data file.\n\n"
            'local csv_files : dir "`folder\'" files "*.csv"\n'
            "foreach file of local csv_files {\n"
            '    if strpos(lower("`file\'"), "metadata") == 0 {\n'
            "        local data_csv `file'\n"
            "    }\n"
            "}\n" + _stata_import_command("\"`folder'/`data_csv'\"", _STATA_IMPORT + delimiters)
        )
    elif spec.kind == "zip" and simple:
        folder = f"data/raw/{spec.file_name.removesuffix('.zip')}"
        read = (
            f'copy "{spec.url}" "{path}", replace\n'
            f'capture mkdir "{folder}"\n'
            f'shell tar -xf "{path}" -C "{folder}"\n'
        )
    elif spec.kind == "file" and simple:
        read = f'copy "{spec.url}" "{path}", replace\n'
    elif spec.kind == "xlsx" and simple:
        sheet = f' sheet("{spec.sheet}")' if spec.sheet else ""
        cells = f" cellrange(A{spec.skip_rows + 1})" if spec.skip_rows else ""
        read = (
            f'copy "{spec.url}" "{path}", replace\n'
            f'import excel "{path}",{sheet}{cells} firstrow clear\n'
        )
    else:
        # Short: Stata cannot open paths past Windows' 260-character limit.
        csv_name = f"{spec.file_name.rsplit('.', 1)[0][:24]}_prepared.csv"
        block, python_packages = _stata_python_block(spec, csv_name)
        read = (
            "* Stata reads no JSON or HTML and truncates long column names, so its\n"
            "* built-in Python (Stata 16+) fetches, filters and writes a CSV. Point\n"
            "* Stata at a Python with these packages first: python set exec <path>.\n\n"
            + block
            + (
                ""
                if spec.kind in ("zip", "file")
                else "\n" + _stata_import_command(f'"data/raw/{csv_name}"', _STATA_IMPORT)
            )
        )
        packages.append("python: " + ", ".join(python_packages))
    prepare: list[str] = []
    if "stata" in spec.prepare and spec.kind not in ("zip", "file"):
        prepare.append(spec.prepare["stata"].body)
    if spec.kind not in ("zip", "file"):
        specific = cleaning.specific("stata", spec.source)
        if specific:
            prepare.append(specific.body)
        prepare.append(cleaning.generic("stata", spec.delimiter).body)
    # The log name sits inside a string literal, so it keeps only characters that
    # cannot close it or start a macro; reproduce_code also refuses tool names the
    # server does not register, but this line must not depend on that.
    log_name = re.sub(r"[^A-Za-z0-9_]", "", tool)[:32] or "reproduce"
    setup = _join(
        "version 17\nclear all\nset more off\n",
        "* 0. Setup\n",
        'capture mkdir "logs"\n'
        "capture log close\n"
        f'capture log using "logs/{log_name}.log", replace\n'
        'capture mkdir "data"\n'
        'capture mkdir "data/raw"\n',
    )
    sections = [_header("*", spec, tool), setup, "* 1. Read inputs\n", read]
    if spec.kind not in ("zip", "file"):
        check = (
            "* The Python block checked the download for rows before its filters and\n"
            "* steps, which may leave none (the tool then returns an empty table).\n"
            if _stata_checks_in_python(spec)
            else "assert _N > 0\n"
        )
        sections += ["* 2. Check inputs\n", check, "* 3. Prepare data\n", *prepare]
    sections.append("capture log close\n")
    return _join(*sections), packages


# Julia -----------------------------------------------------------------------


def _jl_filter(item: Filter, nested: bool = False) -> str:
    def field(column: str) -> str:
        # R and Python flatten JSON to dotted names ("title.en"); Julia's records
        # keep the nested object, so walk into it instead.
        if not nested or "." not in column:
            return f"row[{jl_quote(column)}]"
        first, *rest = column.split(".")
        found = f"row[{jl_quote(first)}]"
        for key in rest:
            found = (
                f"(x -> x isa AbstractDict ? get(x, {jl_quote(key)}, missing) : missing)({found})"
            )
        return found

    def cell(column: str) -> str:
        # coalesce first: string(missing) is the text "missing".
        return f'string(coalesce({field(column)}, ""))'

    if item.op == "contains":
        needle = jl_quote(str(item.value).lower())
        return f"occursin({needle}, lowercase({cell(item.columns[0])}))"
    if item.op in ("terms", "words"):
        haystack = f'lowercase(join([{", ".join(cell(c) for c in item.columns)}], " "))'
        return " &&\n        ".join(
            _either(
                [
                    f"occursin(Regex({jl_quote(word_start(t))}), {haystack})"
                    if item.op == "words"
                    else f"occursin({jl_quote(t)}, {haystack})"
                    for t in group
                ],
                " || ",
            )
            for group in term_groups(item.value)
        )
    if item.op == "is":
        value = jl_quote(str(item.value).strip().lower())
        return f"lowercase(strip({cell(item.columns[0])})) == {value}"
    if item.op == "in":
        values = ", ".join(jl_quote(str(v).strip().lower()) for v in item.value)
        return f"lowercase(strip({cell(item.columns[0])})) in ({values},)"
    if item.op == "starts":
        return f"startswith({cell(item.columns[0])}, {jl_quote(str(item.value))})"
    if item.op in ("since", "until"):
        # The first day of the period: "2019/2020" and "2019" are 2019-01-01.
        day = f'first(first(split({cell(item.columns[0])}, "/")) * "-01-01", 10)'
        return f"{day} {'>=' if item.op == 'since' else '<='} {jl_quote(item.value)}"
    symbol = {"eq": "==", "ge": ">=", "le": "<="}[item.op]
    column = f"row[{jl_quote(item.columns[0])}]"
    if isinstance(item.value, int | float) and not isinstance(item.value, bool):
        # Delimited files are read as text, so numbers are parsed to compare.
        number = f"something(tryparse(Float64, string({column})), NaN)"
        return f"!ismissing({column}) && {number} {symbol} {item.value}"
    return f"!ismissing({column}) && string({column}) {symbol} {jl_quote(str(item.value))}"


def _jl_request(spec: Spec, path: str) -> str:
    """Downloads.download for a plain GET; Downloads.request with a body or headers."""
    if not _needs_request(spec):
        return f'Downloads.download({jl_quote(spec.url)}, "{path}")\n'
    headers = dict(spec.headers)
    body = ""
    if spec.post_json is not None:
        headers["Content-Type"] = "application/json"
        # One quoting step: the JSON text is the literal's content, so a "$" in it
        # is escaped for Julia once and the body Julia sends is still valid JSON.
        body = f', method = "POST", input = IOBuffer({jl_quote(json.dumps(spec.post_json))})'
    elif spec.post_form:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        body = f', method = "POST", input = IOBuffer({jl_quote(urlencode(spec.post_form))})'
    pairs = ", ".join(f"{jl_quote(k)} => {jl_quote(v)}" for k, v in headers.items())
    return (
        f"Downloads.request(\n    {jl_quote(spec.url)};\n    headers = [{pairs}]{body},\n"
        f'    output = "{path}",\n)\n'
    )


def _jl_read(spec: Spec) -> tuple[list[str], str] | None:
    path = f"data/raw/{spec.file_name}"
    download = _jl_request(spec, path)
    if _statcan_zip(spec):
        download = (
            f"{_reuse_comment('#')}"
            'is_zip(file) = isfile(file) && read(file, 2) == b"PK"\n'
            f'if !is_zip("{path}")\n'
            "    try\n"
            f"        {download}"
            "    catch problem\n"
            '        @warn "The download failed" problem\n'
            "    end\n"
            f'    is_zip("{path}") || error({jl_quote(_by_hand(spec))})\n'
            "end\n"
        )
    missing = f", missingstring = {jl_quote(['', *spec.na_values])}" if spec.na_values else ""
    delim = f", delim = {jl_quote(spec.delimiter)}" if spec.delimiter != "," else ""
    # types = String reads every column as text, so codes keep their form
    # ("000000001", coordinate "2.10"); the standard cleaning converts the
    # columns that are really numbers. CSV.jl is what TidierFiles reads with.
    csv_args = f"DataFrame{delim}, types = String{missing}"
    # StringEncodings decodes a file that is not UTF-8 (CMHC's French CSV).
    encoded = spec.encoding != "utf-8"
    decoders = ["StringEncodings"] if encoded else []
    whole = f'read("{path}", String, enc"{spec.encoding}")'
    if spec.kind == "csv" and (spec.skip_rows or spec.stop_at_blank):
        stop = (
            "stop = something(findfirst(line -> isempty(strip(line)), lines), length(lines) + 1)\n"
            "lines = lines[1:(stop - 1)]\n"
            if spec.stop_at_blank
            else ""
        )
        lines = f'split({whole}, r"\\r?\\n")' if encoded else f'readlines("{path}")'
        return ["CSV", "DataFrames", "Downloads", *decoders], (
            f"{download}\n{_trim_comment('#', spec)}"
            f"lines = {lines}[({spec.skip_rows} + 1):end]\n"
            f"{stop}"
            f'data = CSV.read(IOBuffer(join(lines, "\\n")), {csv_args})\n'
        )
    if spec.kind == "csv":
        source = f"IOBuffer({whole})" if encoded else f'"{path}"'
        read = f"data = CSV.read({source}, {csv_args})\n"
        return ["CSV", "DataFrames", "Downloads"], download + read
    if spec.kind == "sdmx":
        return ["DataFrames", "Downloads", "EzXML", "Tables"], (
            download
            + "\n# SDMX-ML: each Series holds its key and attributes as <Value id= value=/>,\n"
            "# then one Obs per period. One row per observation.\n\n"
            f'document = readxml("{path}")\n'
            "records = Dict{String, Any}[]\n"
            "for series in findall(\"//*[local-name()='Series']\", document)\n"
            "    fields = Dict{String, Any}()\n"
            '    for part in ("SeriesKey", "Attributes")\n'
            "        for value in findall(\"./*[local-name()='$part']/*[local-name()='Value']\", series)\n"
            '            fields[value["id"]] = value["value"]\n'
            "        end\n"
            "    end\n"
            "    for obs in findall(\"./*[local-name()='Obs']\", series)\n"
            "        row = copy(fields)\n"
            "        for value in findall(\"./*[local-name()='Attributes']/*[local-name()='Value']\", obs)\n"
            '            row[value["id"]] = value["value"]\n'
            "        end\n"
            '        for (tag, column) in (("ObsDimension", "TIME_PERIOD"), ("ObsValue", "OBS_VALUE"))\n'
            "            node = findfirst(\"./*[local-name()='$tag']\", obs)\n"
            '            row[column] = node === nothing ? missing : node["value"]\n'
            "        end\n"
            "        push!(records, row)\n"
            "    end\n"
            "end\n"
            "data = DataFrame(Tables.dictrowtable(records))\n"
        )
    if spec.kind == "zip_csv":
        test = (
            f"occursin({jl_quote(spec.member_pattern)}, f.name)"
            if spec.member_pattern
            else (
                '(endswith(lowercase(f.name), ".csv") || endswith(lowercase(f.name), ".txt")) &&\n'
                '    !occursin("metadata", lowercase(f.name))'
            )
        )
        return ["CSV", "DataFrames", "Downloads", "ZipFile"], (
            f"{download}"
            f'archive = ZipFile.Reader("{path}")\n\n'
            "# The ZIP may also hold a metadata file; read the data file.\n\n"
            f"data_file = first(f for f in archive.files if {test})\n"
            'write("data/raw/table.csv", read(data_file))\n'
            "close(archive)\n"
            f'data = CSV.read("data/raw/table.csv", {csv_args})\n'
        )
    if spec.kind in ("zip", "file"):
        return ["Downloads"], download
    if spec.kind == "xlsx":
        sheet = f", sheet = {jl_quote(spec.sheet)}" if spec.sheet else ""
        skip = f", skip = {spec.skip_rows}" if spec.skip_rows else ""
        return ["Downloads", "TidierFiles"], f'{download}data = read_xlsx("{path}"{sheet}{skip})\n'
    if spec.kind == "json":
        fetch = download
        walk = "".join(f"[{jl_quote(k)}]" for k in spec.records_path)
        payload = f'payload = JSON3.read(read("{path}", String))\n'
        if spec.columnar:
            return ["DataFrames", "Downloads", "JSON3"], (
                fetch
                + payload
                + "data = DataFrame(Dict(String(k) => collect(v) for (k, v) in payload))\n"
            )
        if spec.name_value:
            records = (
                "records = [\n"
                '    Dict(c["Name"] => get(c["Value"], "Literal", missing) for c in row)\n'
                f"    for row in payload{walk}\n"
                "]\n"
            )
        elif spec.records_dict:
            records = f'records = [merge(Dict("key" => String(k)), Dict(v)) for (k, v) in payload{walk}]\n'
        elif spec.single_object:
            records = (
                "records = [\n"
                "    Dict(k => v for (k, v) in payload if !(v isa JSON3.Object || v isa JSON3.Array)),\n"
                "]\n"
            )
        elif spec.each_item:
            parent = "".join(f"[{jl_quote(k)}]" for k in spec.records_path[:-1])
            last = jl_quote(spec.records_path[-1])
            records = (
                "# One object per requested item; its rows also get the item's own\n"
                "# fields (for WDS: vectorId, productId, coordinate).\n\n"
                "records = [\n"
                "    merge(\n"
                f"        Dict(k => v for (k, v) in item{parent} if !(v isa JSON3.Object || v isa JSON3.Array)),\n"
                "        Dict(row),\n"
                "    )\n"
                "    # An item the source could not serve (a WDS FAILED vector) has no rows.\n"
                "    for item in filter(\n"
                f"        i -> i{parent} isa JSON3.Object && haskey(i{parent}, {last}),\n"
                "        payload,\n"
                "    )\n"
                f"    for row in item{parent}[{last}]\n"
                "]\n"
            )
        elif spec.record_field:
            keys = "".join(f"[{jl_quote(k)}]" for k in spec.record_field.split("."))
            records = f"records = [row{keys} for row in payload{walk}]\n"
        else:
            records = f"records = payload{walk}\n"
        # JSON null reads as nothing; DataFrames and the cleaning expect missing.
        to_missing = "data = mapcols(col -> [x === nothing ? missing : x for x in col], data)\n"
        return ["DataFrames", "Downloads", "JSON3", "Tables"], (
            fetch
            + payload
            + records
            + "data = DataFrame(Tables.dictrowtable(records))\n"
            + to_missing
        )
    return None  # HTML tables and feeds: no maintained Julia reader to rely on


def render_julia(spec: Spec, tool: str) -> tuple[str, list[str]] | None:
    spec = _safe_spec(spec)
    native = spec.native.get("julia")
    loaded = (list(native.imports), native.body) if native else _jl_read(spec)
    if loaded is None:
        return None
    packages, read = loaded
    prepare: list[str] = []
    if spec.header_prefix:
        prepare.append(
            f'rename!(data, names(data) .=> replace.(names(data), r"^{spec.header_prefix}" => ""))\n'
        )
    nested = spec.kind == "json"
    jl_conditions = [c for c in (_jl_filter(f, nested) for f in spec.filters) if c]
    if jl_conditions:
        packages.append("DataFrames")
        conditions = " &&\n        ".join(f"({c})" for c in jl_conditions)
        prepare.append(
            "# Keep the rows the MapleStats tool kept.\n\n"
            f"data = filter(row -> begin\n        {conditions}\n    end, data)\n"
        )
    if "julia" in spec.prepare:
        packages += spec.prepare["julia"].imports
        prepare.append(spec.prepare["julia"].body)
    if spec.sort_by:
        rev = str(spec.sort_descending).lower()
        column = jl_quote(spec.sort_by)
        prepare.append(
            "# Numbers sort as numbers, other text as text (columns are read as text).\n\n"
            "numeric_sort = all(\n"
            f"    v -> ismissing(v) || tryparse(Float64, string(v)) !== nothing, data[!, {column}]\n"
            ")\n"
            "sort!(\n"
            "    data,\n"
            f"    {column};\n"
            f"    rev = {rev},\n"
            "    by = v -> numeric_sort && !ismissing(v) ? parse(Float64, string(v)) : v,\n"
            ")\n"
        )
    if spec.kind not in ("zip", "file"):
        specific = cleaning.specific("julia", spec.source)
        if specific:
            packages += specific.imports
            prepare.append(specific.body)
        packages += cleaning.generic("julia", spec.delimiter).imports
        prepare.append(cleaning.generic("julia", spec.delimiter).body)
    usings = "".join(f"using {p}\n" for p in sorted(set(packages)))
    setup = _join("# 0. Setup\n", usings, 'mkpath("data/raw")\n')
    sections = [_header("#", spec, tool), setup, "# 1. Read inputs\n", read]
    if spec.kind not in ("zip", "file"):
        check = f"@assert nrow(data) > 0 {jl_quote(spec.url + ' returned no rows')}\n"
        sections += ["# 2. Check inputs\n", check, "# 3. Prepare data\n", *prepare]
    return _join(*sections), sorted(set(packages))


RENDERERS = {"r": render_r, "python": render_python, "stata": render_stata, "julia": render_julia}
