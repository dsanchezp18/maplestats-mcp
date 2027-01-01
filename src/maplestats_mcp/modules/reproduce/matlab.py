"""Render a Spec as one script for MATLAB (R2019b or later) and GNU Octave (7 or later).

Octave has no readtable, so the script uses only functions both have: urlwrite,
unzip, fread, native2unicode, regexp and jsondecode. A delimited file is split
into cells with one regular expression, every column as text, then cleaned as
the other languages clean it. `data` ends as a struct of columns; MATLAB turns
it into a table, Octave keeps the struct.

Verified on GNU Octave 8.4.0 (Ubuntu 24.04), 2026-12-31. Not run on MATLAB.
"""

from __future__ import annotations

import re
from typing import Any

from maplestats_mcp.modules.reproduce import cleaning
from maplestats_mcp.modules.reproduce.render import (
    _LINE_BREAKS,
    _join,
    _safe_spec,
    comment_text,
)
from maplestats_mcp.modules.reproduce.spec import WORD_BREAKS, Filter, Spec, term_groups

# A JSON field name both jsondecode implementations leave as it is.
_PLAIN_FIELD = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,62}\Z")


def _lit(value: Any) -> str:
    """A single-quoted literal: no escapes and no interpolation in either language."""
    return "'" + _LINE_BREAKS.sub("", str(value)).replace("'", "''") + "'"


def _cell(values: list[Any]) -> str:
    return "{" + ", ".join(_lit(v) for v in values) + "}"


def _pattern(pattern: str) -> str:
    """PCRE writes a code point as \\x{00a0}."""
    return pattern.replace(r"\u00a0", r"\x{00a0}").replace(r"\u202f", r"\x{202f}")


def _header(spec: Spec, tool: str) -> str:
    output = {"zip": "the unzipped files", "file": "the downloaded file"}.get(
        spec.kind, "the prepared columns as `data`"
    )
    rule = "=" * 60
    lines = [
        rule,
        spec.title or "Reproduce " + tool,
        f"Purpose: Fetch the data behind MapleStats MCP's {tool}",
        f"         ({spec.method})",
        f"Inputs:  {spec.url}",
        *spec.details,
        f"Outputs: data/raw/{spec.file_name}; {output}",
        "Runs in: MATLAB (R2019b or later) and GNU Octave (7 or later)",
        rule,
    ]
    return "".join(f"% {comment_text(line)}\n" for line in lines)


# Reading ----------------------------------------------------------------------

_BYTES = """\
fid = fopen(source_path, 'r');
bytes = fread(fid, Inf, '*uint8')';
fclose(fid);
if numel(bytes) >= 3 && isequal(bytes(1:3), uint8([239 187 191]))
  bytes = bytes(4:end);
end
text = native2unicode(bytes, '{encoding}');
"""


def _delimited(spec: Spec) -> str:
    """Split the file into `header` and `body` cell arrays of text."""
    delimiter = r"\t" if spec.delimiter == "\t" else "\\" + spec.delimiter
    if spec.delimiter.isalnum():
        delimiter = spec.delimiter
    separator = "sprintf('\\t')" if spec.delimiter == "\t" else _lit(spec.delimiter)
    trim = ""
    if spec.skip_rows:
        trim += (
            f"% The file opens with {spec.skip_rows} title line(s) above its header.\n\n"
            f"text = regexprep(text, '^([^\\n]*\\n){{{spec.skip_rows}}}', '', 'once');\n"
        )
    if spec.stop_at_blank:
        trim += (
            "% It ends with notes below a blank line.\n\n"
            "text = regexprep(text, '\\n[ \\t]*\\r?(\\n[\\s\\S]*)?$', sprintf('\\n'), 'once');\n"
        )
    return (
        _BYTES.format(encoding="windows-1252" if spec.encoding == "windows-1252" else "UTF-8")
        + trim
        + "if isempty(text) || text(end) ~= sprintf('\\n')\n  text = [text sprintf('\\n')];\nend\n\n"
        "% One match per cell: a quoted or plain value, then what ends it.\n\n"
        "tokens = regexp(text, "
        f'\'("[^"]*(?:""[^"]*)*"|[^{delimiter}\\r\\n]*)({delimiter}|\\r?\\n)\', \'tokens\');\n'
        "pairs = vertcat(tokens{:});\n"
        f"ends_row = ~strcmp(pairs(:, 2), {separator});\n"
        "row_of = cumsum([1; ends_row(1:end - 1)]);\n"
        "starts = find([true; ends_row(1:end - 1)]);\n"
        "column_of = (1:size(pairs, 1))' - starts(row_of) + 1;\n"
        "width = find(ends_row, 1);\n"
        "keep = column_of <= width;\n"
        "cells = repmat({''}, row_of(end), width);\n"
        "cells(sub2ind(size(cells), row_of(keep), column_of(keep))) = pairs(keep, 1);\n"
        "quoted = strncmp(cells, '\"', 1);\n"
        "cells(quoted) = strrep(regexprep(cells(quoted), '^\"|\"$', ''), '\"\"', '\"');\n"
        "cells = cells(~all(cellfun('isempty', cells), 2), :);\n"
        "header = cells(1, :);\n"
        "body = cells(2:end, :);\n"
    )


def _walk(keys: list[str]) -> str:
    return "".join(f".{k}" for k in keys)


def _json(spec: Spec) -> str:
    """Records to `header` and `body` cell arrays of text, like a delimited file."""
    out = _BYTES.format(encoding="UTF-8") + "payload = jsondecode(text);\n"
    if spec.each_item:
        parent, last = _walk(spec.records_path[:-1]), spec.records_path[-1]
        out += (
            "\n% One object per requested item; its rows also get the item's own fields.\n\n"
            "if isstruct(payload)\n  payload = num2cell(payload);\nend\n"
            "records = {};\n"
            "for i = 1:numel(payload)\n"
            f"  parent = payload{{i}}{parent};\n"
            f"  if ~isstruct(parent) || ~isfield(parent, '{last}')\n    continue\n  end\n"
            f"  rows = parent.{last};\n"
            "  if isstruct(rows)\n    rows = num2cell(rows);\n  end\n"
            "  names = fieldnames(parent);\n"
            "  for j = 1:numel(rows)\n"
            "    record = rows{j};\n"
            "    for k = 1:numel(names)\n"
            "      value = parent.(names{k});\n"
            "      if ~isstruct(value) && ~iscell(value) && ~isfield(record, names{k}) ...\n"
            "          && (ischar(value) || isscalar(value))\n"
            "        record.(names{k}) = value;\n"
            "      end\n"
            "    end\n"
            "    records{end + 1} = record;\n"
            "  end\n"
            "end\n"
        )
    else:
        out += (
            f"records = payload{_walk(spec.records_path)};\n"
            "if isstruct(records)\n  records = num2cell(records);\nend\n"
        )
        if spec.record_field:
            out += (
                f"records = cellfun(@(r) r.{spec.record_field}, records, 'UniformOutput', false);\n"
            )
    return out + (
        "\nheader = {};\n"
        "for i = 1:numel(records)\n"
        "  header = [header, setdiff(fieldnames(records{i})', header, 'stable')];\n"
        "end\n"
        "body = repmat({''}, numel(records), numel(header));\n"
        "for i = 1:numel(records)\n"
        "  for k = find(isfield(records{i}, header))\n"
        "    value = records{i}.(header{k});\n"
        "    if ischar(value)\n"
        "      body{i, k} = value;\n"
        "    elseif (isnumeric(value) || islogical(value)) && isscalar(value)\n"
        "      body{i, k} = sprintf('%.15g', value);\n"
        "    elseif ~isempty(value)\n"
        "      body{i, k} = jsonencode(value);\n"
        "    end\n"
        "  end\n"
        "end\n"
    )


# Filters ----------------------------------------------------------------------


def _either(tests: list[str]) -> str:
    return tests[0] if len(tests) == 1 else "(" + " | ...\n    ".join(tests) + ")"


def _found(haystack: str, text: str) -> str:
    return f"~cellfun('isempty', strfind({haystack}, {_lit(text)}))"


def _filter(item: Filter) -> str:
    cells = [f"column({_lit(c)})" for c in item.columns]
    first = cells[0]
    if item.op == "contains":
        return f"keep = keep & {_found(f'lower({first})', str(item.value).lower())};\n"
    if item.op in ("terms", "words"):
        joined = cells[0]
        if len(cells) > 1:
            joined = "strcat(" + ", {' '}, ".join(cells) + ")"
        before = ""
        out = f"haystack = lower({joined});\n"
        if item.op == "words":
            before = " "
            marks = "".join("\\" + mark for mark in WORD_BREAKS)
            out += f"haystack = strcat({{' '}}, regexprep(haystack, {_lit('[' + marks + ']')}, ' '));\n"
        for group in term_groups(item.value):
            out += f"keep = keep & {_either([_found('haystack', before + t) for t in group])};\n"
        return out
    if item.op == "is":
        value = str(item.value).strip().lower()
        return f"keep = keep & strcmp(lower(strtrim({first})), {_lit(value)});\n"
    if item.op == "in":
        values = ", ...\n    ".join(_lit(str(v).strip().lower()) for v in item.value)
        return f"keep = keep & ismember(lower(strtrim({first})), {{ ...\n    {values}}});\n"
    if item.op == "starts":
        return f"keep = keep & strncmp({first}, {_lit(item.value)}, numel({_lit(item.value)}));\n"
    symbol = {"eq": "==", "ge": ">=", "le": "<=", "since": ">=", "until": "<="}[item.op]
    if item.op in ("since", "until"):
        # The first day of the period, as the number yyyymmdd: "2019" is 20190101.
        day = f"regexprep(strcat(regexprep({first}, '/.*', ''), '-01-01'), '^(.{{10}}).*', '$1')"
        number = str(item.value).replace("-", "")[:8]
        return f"keep = keep & str2double(strrep({day}, '-', '')) {symbol} {number};\n"
    if isinstance(item.value, int | float) and not isinstance(item.value, bool):
        return f"keep = keep & str2double({first}) {symbol} {item.value};\n"
    value = _lit(item.value)
    if item.op == "eq":
        return f"keep = keep & strcmp({first}, {value});\n"
    order = f"{{{value}, s}}" if item.op == "ge" else f"{{s, {value}}}"
    return f"keep = keep & cellfun(@(s) ~isempty(s) && issorted({order}), {first});\n"


# Cleaning ---------------------------------------------------------------------

_CLEAN = """\
% Standard cleaning: snake_case names (accented letters become underscores),
% trimmed text, and numbers stored as text converted (thousands separators
% removed, or a decimal comma read). Codes stay text as the source wrote them:
% columns named like one (coordinate, vector_id, dguid, NAICS, postal code) and
% columns with a leading zero (01, 000000001). An empty cell is '' in a text
% column and NaN in a numeric one.

data = struct();
for i = 1:numel(header)
  name = regexprep(header{{i}}, '([a-z0-9])([A-Z])', '$1_$2');
  name = regexprep(lower(name), '[^a-z0-9]+', '_');
  name = regexprep(name, '^_+|_+$', '');
  if isempty(name)
    name = 'x';
  end
  if any(name(1) == '0123456789') || iskeyword(name)
    name = ['x' name];
  end
  name = name(1:min(numel(name), 60));
  candidate = name;
  suffix = 1;
  while isfield(data, candidate)
    suffix = suffix + 1;
    candidate = sprintf('%s_%d', name, suffix);
  end
  values = strtrim(body(:, i));
  present = values(~cellfun('isempty', values));
  if ~isempty(present) && isempty(regexp(candidate, '{code_columns}', 'once')) ...
      && all(cellfun('isempty', regexp(present, '{leading_zero}', 'once')))
    plain = values;
    if any(~cellfun('isempty', regexp(present, '{decimal_comma}', 'once')))
      plain = strrep(regexprep(plain, '{spaces}', ''), ',', '.');
    else
      grouped = ~cellfun('isempty', regexp(plain, '{grouped}', 'once'));
      plain(grouped) = regexprep(plain(grouped), '{separators}', '');
    end
    number = '^-?([0-9]+[.]?[0-9]*|[.][0-9]+)([eE][+-]?[0-9]+)?$';
    checked = plain(~cellfun('isempty', values));
    if ~any(cellfun('isempty', regexp(checked, number, 'once')))
      values = str2double(plain);
    end
  end
  data.(candidate) = values;
end
"""


def _clean(spec: Spec) -> str:
    grouped = cleaning.GROUPED_NUMBER
    if spec.delimiter == ";":
        grouped = cleaning._SEMICOLON_GROUPED
    return _CLEAN.format(
        code_columns=cleaning.CODE_COLUMNS,
        leading_zero=cleaning.LEADING_ZERO,
        decimal_comma=_pattern(cleaning.DECIMAL_COMMA),
        spaces=_pattern(cleaning._SPACES),
        grouped=_pattern(grouped),
        separators=_pattern(cleaning._SEPARATORS),
    )


_DERIVED = {
    "statcan_table": ("VALUE", "SCALAR_ID", "value_normalized"),
    "statcan_table_fr": ("VALEUR", "IDENTIFICATEUR SCALAIRE", "valeur_normalisee"),
    "statcan_vectors": ("value", "scalarFactorCode", "value_normalized"),
}


def _derived(spec: Spec) -> str:
    if spec.source not in _DERIVED:
        return ""
    value, scalar, name = _DERIVED[spec.source]
    # A vector's reference date, under the name the other languages give it.
    date = "data.ref_date = column('refPer');\n" if spec.source == "statcan_vectors" else ""
    return date + (
        f"% {value} is in the unit of its scalar factor; {scalar} is that power of ten.\n\n"
        f"data.{name} = str2double(column({_lit(value)})) .* 10 .^ str2double(column({_lit(scalar)}));\n"
    )


def _sort(spec: Spec) -> str:
    column = spec.sort_by or ("d" if spec.source == "valet" else "")
    if not column:
        return ""
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", column)
    name = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    direction = "descend" if spec.sort_descending else "ascend"
    flip = "  order = flipud(order);\n" if spec.sort_descending else ""
    return (
        "% Sorted after the cleaning, so numbers sort as numbers.\n\n"
        f"if isnumeric(data.{name})\n"
        f"  [~, order] = sort(data.{name}, '{direction}');\n"
        "else\n"
        f"  [~, order] = sort(data.{name});\n"
        f"{flip}"
        "end\n"
        "names = fieldnames(data);\n"
        "for i = 1:numel(names)\n"
        "  data.(names{i}) = data.(names{i})(order);\n"
        "end\n"
    )


# Render -------------------------------------------------------------------------


def _supported(spec: Spec) -> bool:
    if spec.kind not in ("csv", "zip_csv", "zip", "file", "json"):
        return False
    if spec.post_json is not None or spec.post_form or spec.headers:
        return False
    python_native = "python" in spec.native and not spec.native_fallback
    if python_native or "python" in spec.prepare:
        return False
    if spec.kind == "json":
        if spec.single_object or spec.columnar or spec.name_value or spec.records_dict:
            return False
        # jsondecode renames other fields, and MATLAB and Octave rename differently.
        names = [*spec.records_path, *([spec.record_field] if spec.record_field else [])]
        names += [c for item in spec.filters for c in item.columns]
        return all(_PLAIN_FIELD.match(name) for name in names)
    return True


def render_matlab(spec: Spec, tool: str) -> tuple[str, list[str]] | None:
    spec = _safe_spec(spec)
    if not _supported(spec):
        return None
    path = f"data/raw/{spec.file_name}"
    packages = ["MATLAB (R2019b or later) or GNU Octave (7 or later); no toolboxes"]
    setup = "%% 0. Setup\n\nif ~exist('data/raw', 'dir')\n  mkdir('data/raw');\nend\n"
    read = (
        f"%% 1. Read inputs\n\nsource_path = {_lit(path)};\n"
        f"urlwrite({_lit(spec.url)}, source_path);\n"
    )
    folder = f"data/raw/{spec.file_name.removesuffix('.zip')}"
    if spec.kind in ("zip", "zip_csv"):
        read += f"unzip(source_path, {_lit(folder)});\n"
    if spec.kind in ("zip", "file"):
        return _join(_header(spec, tool), setup, read), packages
    if spec.kind == "zip_csv":
        test = (
            _found("names", spec.member_pattern)
            if spec.member_pattern
            else "~cellfun('isempty', regexpi(names, '[.](csv|txt)$', 'once')) ...\n"
            "    & cellfun('isempty', strfind(lower(names), 'metadata'))"
        )
        read += (
            "\n% The ZIP may also hold a metadata file; read the data file.\n\n"
            f"listing = dir({_lit(folder)});\n"
            "names = {listing.name};\n"
            f"names = names({test});\n"
            f"source_path = fullfile({_lit(folder)}, names{{1}});\n"
        )
    read += _json(spec) if spec.kind == "json" else _delimited(spec)
    prepare = ""
    if spec.na_values:
        prepare += f"body(ismember(body, {_cell(spec.na_values)})) = {{''}};\n"
    if spec.header_prefix:
        cleaned = re.escape(_LINE_BREAKS.sub("", spec.header_prefix))
        prepare += f"header = regexprep(header, {_lit('^' + cleaned)}, '');\n"
    if spec.filters or spec.source in _DERIVED:
        prepare += "column = @(name) body(:, strcmp(header, name));\n"
    if spec.filters:
        prepare += (
            "\n% Keep the rows the MapleStats tool kept.\n\n"
            "keep = true(size(body, 1), 1);\n"
            + "".join(_filter(item) for item in spec.filters)
            + "body = body(keep, :);\n"
            "column = @(name) body(:, strcmp(header, name));\n"
        )
    last = (
        "% MATLAB gets a table; Octave keeps the struct of columns.\n\n"
        "if exist('struct2table')\n  data = struct2table(data);\nend\n"
    )
    return (
        _join(
            _header(spec, tool),
            setup,
            read,
            "%% 3. Prepare data\n\n" + prepare,
            _clean(spec),
            _derived(spec),
            _sort(spec),
            last,
        ),
        packages,
    )
