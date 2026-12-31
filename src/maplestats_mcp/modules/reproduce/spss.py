"""Render a Spec as SPSS syntax that also runs on GNU PSPP (free).

Neither engine reads a URL, so the syntax downloads with curl through HOST
COMMAND. Neither derives a delimited file's variables from its header, so the
syntax writes the rest of itself in two passes, saved under data/raw/:

1. the header line is parsed into snake_case names (64 characters at most),
   and `maple_scan.sps` is written;
2. `maple_scan.sps` reads every column as wide text, measures it, and writes
   `maple_load.sps` (GET DATA with the measured widths) and `maple_clean.sps`
   (the text columns that hold only numbers, converted).

The tool's filters and the sort are ordinary syntax between them. Verified on
GNU PSPP 2.0.0 (Ubuntu 24.04) and IBM SPSS Statistics 25 on Windows,
2026-12-31. PSPP has no XLSX reader, so an Excel source runs on SPSS only.
"""

from __future__ import annotations

from typing import Any

from maplestats_mcp.modules.reproduce.render import (
    _LINE_BREAKS,
    SCRIPT_USER_AGENT,
    _join,
    _safe_spec,
    comment_text,
)
from maplestats_mcp.modules.reproduce.spec import WORD_BREAKS, Filter, Spec, term_groups

# Header columns the syntax can name, the header line's length and the width a
# cell is read at while its column is measured. All are stated in the script.
_MAX_COLUMNS = 200
_HEADER_BYTES = 8000
_CELL_BYTES = 2000
# Words SPSS keeps for itself: a column of that name gets a trailing underscore.
_RESERVED = ("all", "and", "by", "eq", "ge", "gt", "le", "lt", "ne", "not", "or", "to", "with")
_DIGITS = "0123456789"


def spss_name(column: str) -> str:
    """The variable name the header pass gives a column."""
    cleaned = "".join(
        ch if ch in "abcdefghijklmnopqrstuvwxyz0123456789" else " " for ch in column.lower()
    )
    name = "_".join(cleaned.split()) or "x"
    if name[0].isdigit():
        name = "x" + name
    name = name[:56]
    return name + "_" if name in _RESERVED else name


def _lit(value: Any) -> str:
    """A single-quoted SPSS literal."""
    return "'" + _LINE_BREAKS.sub("", str(value)).replace("'", "''") + "'"


def _note(*lines: str) -> str:
    """Comment lines. Neither engine carries /* */ across lines, so each line is
    its own `*` command, ended by its period."""
    return "".join(f"* {comment_text(line).rstrip('.')}.\n" for line in lines)


def _comment(spec: Spec, tool: str) -> str:
    rule = "=" * 60
    lines = [
        spec.title or "Reproduce " + tool,
        f"Purpose: Fetch the data behind MapleStats MCP's {tool}",
        f"         ({spec.method})",
        f"Inputs:  {spec.url}",
        *spec.details,
        f"Outputs: data/raw/{spec.file_name}; the prepared table as the active dataset",
    ]
    return _note(rule, *lines, rule)


def _download(spec: Spec, path: str) -> str:
    """curl, which Windows 10+, macOS and most Linux systems carry."""
    command = (
        "curl --fail --silent --show-error --location --create-dirs "
        f'--user-agent "{SCRIPT_USER_AGENT}" --output "{path}" "{spec.url}"'
    )
    return f"HOST COMMAND=[{_lit(command)}].\n"


def _unzip(path: str) -> str:
    # unzip on Linux and macOS; Windows has no unzip, but its tar reads ZIPs.
    command = f'unzip -o -q "{path}" -d data/raw || tar -xf "{path}" -C data/raw'
    return f"HOST COMMAND=[{_lit(command)}].\n"


def _write(file: str, expression: str) -> str:
    """One generated line: `expression` is a string expression of the current pass."""
    return f"COMPUTE o={expression}.\nWRITE OUTFILE='data/raw/{file}' /o.\n"


def _get_data(spec: Spec, source: str) -> list[str]:
    delimiter = "\\t" if spec.delimiter == "\t" else spec.delimiter
    return [
        f"GET DATA /TYPE=TXT /FILE='{source}' /ENCODING='UTF8'",
        f"  /ARRANGEMENT=DELIMITED /DELIMITERS='{delimiter}' /QUALIFIER='\"'",
        f"  /FIRSTCASE={spec.skip_rows + 2} /VARIABLES=",
    ]


def _number(index: str) -> str:
    return f"LTRIM(STRING({index},F6.0))"


def _header_pass(spec: Spec, source: str) -> str:
    """Parse the header line into names and write maple_scan.sps."""
    delimiter = "STRING(9,PIB1)" if spec.delimiter == "\t" else _lit(spec.delimiter)
    skip = f" SKIP={spec.skip_rows}" if spec.skip_rows else ""
    reserved = " ".join(f" {word} " for word in _RESERVED)
    scan = "maple_scan.sps"
    out = [
        _note(
            "Pass 1: the header line becomes variable names (snake_case; accented",
            f"letters become underscores). Up to {_MAX_COLUMNS} columns and a header of",
            f"{_HEADER_BYTES} bytes",
        ),
        f"DATA LIST FILE='{source}' ENCODING='UTF8' FIXED RECORDS=1{skip}",
        f"  /line 1-{_HEADER_BYTES} (A).",
        "SELECT IF ($CASENUM = 1).",
        f"VECTOR nm({_MAX_COLUMNS}, A64).",
        "STRING o (A600) / #ch (A1) / #cur #cand (A64) / #used (A20000).",
        "COMPUTE #quoted=0.",
        "COMPUTE #gap=0.",
        "COMPUTE n=0.",
        "COMPUTE #len=LENGTH(RTRIM(line)).",
        "LOOP #i=1 TO #len+1.",
        "  COMPUTE #ch=' '.",
        "  IF (#i <= #len) #ch=SUBSTR(line,#i,1).",
        "  DO IF #ch='\"'.",
        "    COMPUTE #quoted=1-#quoted.",
        f"  ELSE IF (#i > #len) OR (#ch={delimiter} AND #quoted=0).",
        "    IF (#cur='') #cur='x'.",
        f"    IF (INDEX('{_DIGITS}',SUBSTR(#cur,1,1)) > 0) #cur=CONCAT('x',RTRIM(#cur)).",
        f"    IF (INDEX({_lit(reserved)},CONCAT(' ',RTRIM(#cur),' ')) > 0)",
        "      #cur=CONCAT(RTRIM(#cur),'_').",
        "    COMPUTE #cand=#cur.",
        "    COMPUTE #k=1.",
        "    LOOP IF INDEX(#used,CONCAT(' ',RTRIM(#cand),' ')) > 0.",
        "      COMPUTE #k=#k+1.",
        "      COMPUTE #cand=CONCAT(RTRIM(#cur),'_',LTRIM(STRING(#k,F4.0))).",
        "    END LOOP.",
        "    COMPUTE #used=CONCAT(RTRIM(#used),' ',RTRIM(#cand),' ').",
        "    COMPUTE n=n+1.",
        f"    IF (n <= {_MAX_COLUMNS}) nm(n)=#cand.",
        "    COMPUTE #cur=''.",
        "    COMPUTE #gap=0.",
        "  ELSE.",
        "    COMPUTE #ch=LOWER(#ch).",
        f"    DO IF INDEX('abcdefghijklmnopqrstuvwxyz{_DIGITS}',#ch) > 0 AND #ch <> ' '.",
        "      IF (#gap=1 AND #cur <> '') #cur=CONCAT(RTRIM(#cur),'_').",
        "      COMPUTE #cur=CONCAT(RTRIM(#cur),#ch).",
        "      COMPUTE #gap=0.",
        "    ELSE.",
        "      COMPUTE #gap=1.",
        "    END IF.",
        "  END IF.",
        "END LOOP.",
        f"COMPUTE n=MIN(n,{_MAX_COLUMNS}).\n",
        _note("Write pass 2: read every column wide, measure it and find the numbers"),
    ]
    text = "\n".join(out) + "\n"
    for line in _get_data(spec, source):
        text += _write(scan, _lit(line))
    text += "LOOP #i=1 TO n.\n"
    text += _write(scan, f"CONCAT('  c',{_number('#i')},' A{_CELL_BYTES}')")
    text += "END LOOP.\n" + _write(scan, "'.'")

    # cleaning.CODE_COLUMNS spelled out (neither engine has regular expressions).
    # Per column: its length, and for a column not named like a code, whether a
    # value is not a number (bad), starts with a zero (zero) and its decimals.
    stripped = "r"
    for digit in _DIGITS:
        stripped = f"REPLACE({stripped},'{digit}','')"
    is_code = (
        "INDEX(' coordinate vector vector_id vectorid product_id productid pid dguid "
        "postal_code fsa noc sgc ',CONCAT(' ',RTRIM(nm(#i)),' ')) > 0 "
        "OR INDEX(nm(#i),'naics') > 0 OR INDEX(nm(#i),'noc_') = 1 OR INDEX(nm(#i),'sgc_') = 1 "
        "OR INDEX(CONCAT(RTRIM(nm(#i)),' '),'_dguid ') > 0 "
        "OR INDEX(CONCAT(RTRIM(nm(#i)),' '),'_postal_code ') > 0 "
        "OR INDEX(CONCAT(RTRIM(nm(#i)),' '),'_noc ') > 0 "
        "OR INDEX(CONCAT(RTRIM(nm(#i)),' '),'_sgc ') > 0"
    )
    text += _write(scan, "'STRING t r (A40).'")
    text += f"VECTOR code({_MAX_COLUMNS}, F1).\nLOOP #i=1 TO n.\nCOMPUTE code(#i)={is_code}.\n"
    column = _number("#i")
    for parts in (
        ("'NUMERIC l',J,' b',J,' z',J,' d',J,' (F8.0).'",),
        ("'COMPUTE l',J,'=LENGTH(RTRIM(c',J,')).'",),
    ):
        text += _write(scan, f"CONCAT({parts[0].replace('J', column)})")
    for parts in (
        "'COMPUTE t=LTRIM(c',J,').'",
        "'IF (SUBSTR(t,1,1)=''-'') t=SUBSTR(t,2).'",
        f"'COMPUTE z',J,'=(SUBSTR(t,1,1)=''0'' AND INDEX(''{_DIGITS}'',SUBSTR(t,2,1))>0).'",
        "'COMPUTE d',J,'=0.'",
        "'IF (INDEX(t,''.'')>0) d',J,'=LENGTH(RTRIM(t))-INDEX(t,''.'').'",
        "'COMPUTE r=t.'",
        _lit(f"COMPUTE r={stripped}."),
        "'COMPUTE b',J,'=((r<>'''' AND r<>''.'') OR t=''.'' OR l',J,'>40).'",
    ):
        text += _write(scan, f"CONCAT({parts.replace('J', column)},'')")
    text += "END LOOP.\n"

    text += _write(scan, "'AGGREGATE /OUTFILE=*'")
    text += "LOOP #i=1 TO n.\n"
    for letter in "lbzd":
        text += _write(scan, f"CONCAT('  /m{letter}',{column},'=MAX({letter}',{column},')')")
    text += "END LOOP.\n" + _write(scan, "'.'")
    text += _write(scan, "'STRING o (A600).'")

    # Pass 2's own writers: the GET DATA with measured widths.
    for line in _get_data(spec, source):
        text += _write(scan, _lit(f"COMPUTE o={_lit(line)}."))
        text += _write(scan, _lit("WRITE OUTFILE='data/raw/maple_load.sps' /o."))
    text += "LOOP #i=1 TO n.\n"
    text += _write(
        scan,
        "CONCAT('COMPUTE o=CONCAT(''  ',RTRIM(nm(#i)),' A'',LTRIM(STRING(MAX(ml',"
        f"{column},',1),F6.0))).')",
    )
    text += _write(scan, _lit("WRITE OUTFILE='data/raw/maple_load.sps' /o."))
    text += "END LOOP.\n"
    text += _write(scan, _lit("COMPUTE o='.'."))
    text += _write(scan, _lit("WRITE OUTFILE='data/raw/maple_load.sps' /o."))
    # A column whose longest cell fills the wide read was cut: say so when loading.
    text += "LOOP #i=1 TO n.\n"
    text += _write(
        scan,
        f"CONCAT('DO IF ml',{_number('#i')},'>={_CELL_BYTES}.')",
    )
    text += _write(
        scan,
        "CONCAT('COMPUTE o=''ECHO \"WARNING: cells of ',RTRIM(nm(#i)),"
        f"' are cut at {_CELL_BYTES} bytes.\".''.')",
    )
    text += _write(scan, _lit("WRITE OUTFILE='data/raw/maple_load.sps' /o."))
    text += _write(scan, _lit("END IF."))
    text += "END LOOP.\n"
    if spec.na_values:
        text += "LOOP #i=1 TO n.\n"
        for value in spec.na_values:
            line = f"IF (c={_lit(value)}) c=''."
            head, middle, tail = line.split("c", 1)[0], f"={_lit(value)}) ", "=''."
            statement = (
                f"CONCAT({_lit(head)},RTRIM(nm(#i)),{_lit(middle)},RTRIM(nm(#i)),{_lit(tail)})"
            )
            text += f"COMPUTE o={statement}.\n"
            text += "COMPUTE o=CONCAT('COMPUTE o=''',RTRIM(REPLACE(o,'''','''''')),'''.').\n"
            text += f"WRITE OUTFILE='data/raw/{scan}' /o.\n"
            text += _write(scan, _lit("WRITE OUTFILE='data/raw/maple_load.sps' /o."))
        text += "END LOOP.\n"

    # Conversions: a column with a value, all numbers, none with a leading zero.
    def per_numeric(make: str) -> str:
        block = "LOOP #i=1 TO n.\nDO IF code(#i)=0.\n"
        block += _write(
            scan,
            f"CONCAT('DO IF ml',{column},'>0 AND mb',{column},'=0 AND mz',{column},'=0.')",
        )
        block += make
        block += _write(scan, _lit("END IF."))
        return block + "END IF.\nEND LOOP.\n"

    def into_clean(expression: str) -> str:
        """Pass 2 code that writes one line of maple_clean.sps, quoted twice."""
        return (
            f"COMPUTE o={expression}.\n"
            "COMPUTE o=CONCAT('COMPUTE o=''',RTRIM(REPLACE(o,'''','''''')),'''.').\n"
            f"WRITE OUTFILE='data/raw/{scan}' /o.\n"
            + _write(scan, _lit("WRITE OUTFILE='data/raw/maple_clean.sps' /o."))
        )

    # A comment line first, so maple_clean.sps exists when nothing converts.
    text += _write(scan, _lit("COMPUTE o='* Numbers stored as text, converted.'."))
    text += _write(scan, _lit("WRITE OUTFILE='data/raw/maple_clean.sps' /o."))
    # The format's width and decimals are known only in pass 2.
    make = _write(
        scan,
        "CONCAT('COMPUTE o=CONCAT(''NUMERIC t__',"
        f"{column},' (F40.'',LTRIM(STRING(MIN(md',{column},',16),F2.0)),'').'').')",
    )
    make += _write(scan, _lit("WRITE OUTFILE='data/raw/maple_clean.sps' /o."))
    make += into_clean(f"CONCAT('COMPUTE t__',{column},'=NUMBER(RTRIM(',RTRIM(nm(#i)),'),F40).')")
    text += per_numeric(make)
    text += _write(scan, _lit("COMPUTE o='EXECUTE.'."))
    text += _write(scan, _lit("WRITE OUTFILE='data/raw/maple_clean.sps' /o."))
    text += per_numeric(
        into_clean("CONCAT('DELETE VARIABLES ',RTRIM(nm(#i)),'.')")
        + into_clean(f"CONCAT('RENAME VARIABLES (t__',{column},'=',RTRIM(nm(#i)),').')")
    )
    text += _write(scan, "'EXECUTE.'")
    return text + "EXECUTE.\n"


# Filters ----------------------------------------------------------------------


def _either(tests: list[str], operator: str) -> str:
    return tests[0] if len(tests) == 1 else "(" + f"\n    {operator} ".join(tests) + ")"


def _filter(item: Filter, number: int) -> str:
    cells = [spss_name(c) for c in item.columns]
    first = cells[0]
    if item.op == "contains":
        return f"SELECT IF INDEX(LOWER({first}),{_lit(str(item.value).lower())}) > 0.\n"
    if item.op in ("terms", "words"):
        parts = ",' ',".join(f"RTRIM({c})" for c in cells)
        haystack = f"LOWER(CONCAT(' ',{parts}))"
        before = ""
        if item.op == "words":
            before = " "
            for mark in WORD_BREAKS:
                haystack = f"REPLACE({haystack},{_lit(mark)},' ')"
        name = f"words{number}_"
        return (
            f"STRING {name} (A32767).\nCOMPUTE {name}={haystack}.\n"
            + "".join(
                f"SELECT IF {_either([f'INDEX({name},{_lit(before + t)}) > 0' for t in group], 'OR')}.\n"
                for group in term_groups(item.value)
            )
            + f"EXECUTE.\nDELETE VARIABLES {name}.\n"
        )
    if item.op == "is":
        return (
            f"SELECT IF LOWER(LTRIM(RTRIM({first}))) = {_lit(str(item.value).strip().lower())}.\n"
        )
    if item.op == "in":
        value = f"LOWER(LTRIM(RTRIM({first})))"
        tests = [f"{value} = {_lit(str(v).strip().lower())}" for v in item.value]
        return f"SELECT IF {_either(tests, 'OR')}.\n"
    if item.op == "starts":
        return f"SELECT IF INDEX({first},{_lit(item.value)}) = 1.\n"
    if item.op in ("since", "until"):
        # The first day of the period: "2019/2020" and "2019" are 2019-01-01.
        name = f"day{number}_"
        symbol = ">=" if item.op == "since" else "<="
        return (
            f"STRING {name} (A40).\nCOMPUTE {name}={first}.\n"
            f"IF (INDEX({name},'/') > 0) {name}=SUBSTR({name},1,INDEX({name},'/')-1).\n"
            f"COMPUTE {name}=SUBSTR(CONCAT(RTRIM({name}),'-01-01'),1,10).\n"
            f"SELECT IF {name} {symbol} {_lit(item.value)}.\n"
            f"EXECUTE.\nDELETE VARIABLES {name}.\n"
        )
    symbol = {"eq": "=", "ge": ">=", "le": "<="}[item.op]
    if isinstance(item.value, int | float) and not isinstance(item.value, bool):
        return f"SELECT IF NUMBER(RTRIM({first}),F40) {symbol} {item.value}.\n"
    return f"SELECT IF {first} <> '' AND {first} {symbol} {_lit(item.value)}.\n"


def _derived(spec: Spec) -> str:
    """The source's own step: StatCan's value in units, from its scalar factor."""
    columns = {
        "statcan_table": ("value", "scalar_id", "value_normalized"),
        "statcan_table_fr": ("valeur", "identificateur_scalaire", "valeur_normalisee"),
    }.get(spec.source)
    if not columns:
        return ""
    value, scalar, name = columns
    return (
        _note(f"{value} is in the unit of the scalar factor; {scalar} is its power of ten") + "\n"
        f"NUMERIC {name} (F40.6).\n"
        f"IF ({value} <> '') {name}=NUMBER(RTRIM({value}),F40) * 10**NUMBER(RTRIM({scalar}),F40).\n"
    )


def _sort(spec: Spec) -> str:
    if not spec.sort_by:
        return ""
    order = "D" if spec.sort_descending else "A"
    return (
        _note("Sorted after the cleaning, so numbers sort as numbers") + "\n"
        f"SORT CASES BY {spss_name(spec.sort_by)} ({order}).\n"
    )


# Render -------------------------------------------------------------------------


def _member(spec: Spec) -> str | None:
    """The data file of a ZIP, which the syntax cannot find by listing it: known
    for StatCan's full tables ({pid}.csv)."""
    if spec.source.startswith("statcan_table"):
        return spec.file_name.split("-")[0] + ".csv"
    return None


def _supported(spec: Spec) -> bool:
    if spec.kind not in ("csv", "zip_csv", "zip", "xlsx", "file"):
        return False
    if spec.post_json is not None or spec.post_form or spec.headers or spec.stop_at_blank:
        return False
    python_native = "python" in spec.native and not spec.native_fallback
    if python_native or "python" in spec.prepare:
        return False
    if spec.header_prefix.strip("#"):
        return False
    # No encoding name for a Windows-1252 file is accepted by both engines' GET
    # DATA (SPSS 25 refuses 'Windows-1252', 'cp1252' and '1252', 2026-12-31).
    if spec.encoding != "utf-8":
        return False
    if spec.kind == "zip_csv":
        return _member(spec) is not None
    # SPSS names an Excel sheet's variables by its own rule, and has no open-ended
    # cell range for a header below title rows (SPSS 25 hung on A2:XFD1048576).
    if spec.kind == "xlsx":
        return not (spec.filters or spec.sort_by or spec.skip_rows)
    return True


def render_spss(spec: Spec, tool: str) -> tuple[str, list[str]] | None:
    spec = _safe_spec(spec)
    if not _supported(spec):
        return None
    path = f"data/raw/{spec.file_name}"
    engine = "IBM SPSS Statistics" if spec.kind == "xlsx" else "IBM SPSS Statistics or GNU PSPP"
    packages = [f"{engine}, and curl on the system path"]
    setup = (
        _note("0. Setup")
        + "\n"
        + _note(
            "Run from your project folder (in SPSS, CD to it first). HOST runs curl,",
            "which downloads into data/raw/",
        )
        + "\n"
        "SET LOCALE='UTF-8'.\nSET DECIMAL=DOT.\n"
    )
    read = _note("1. Read inputs") + "\n" + _download(spec, path)
    sections = [_comment(spec, tool), setup]
    if spec.kind in ("zip", "file"):
        if spec.kind == "zip":
            read += _unzip(path)
        sections.append(read)
    elif spec.kind == "xlsx":
        sheet = f" /SHEET=NAME {_lit(spec.sheet)}" if spec.sheet else ""
        read += (
            "\n" + _note("SPSS only: PSPP has no XLSX reader. Variable names are SPSS's own") + "\n"
            f"GET DATA /TYPE=XLSX /FILE='{path}'{sheet} /CELLRANGE=FULL /READNAMES=ON.\nEXECUTE.\n"
        )
        sections.append(read)
    else:
        source = path
        if spec.kind == "zip_csv":
            read += _unzip(path)
            source = f"data/raw/{_member(spec)}"
        read += (
            "\n"
            + _note("Quoted cells that hold a line break are not read by either engine")
            + "\n"
            + _header_pass(spec, source)
            + "\n"
            + _note(
                f"Pass 2: cells over {_CELL_BYTES} bytes are cut; raise the width in pass 1",
                "if a column needs more",
            )
            + "\n"
            "INSERT FILE='data/raw/maple_scan.sps' ENCODING='UTF8'.\n"
            "INSERT FILE='data/raw/maple_load.sps' ENCODING='UTF8'.\n"
        )
        prepare = "".join(_filter(item, i) for i, item in enumerate(spec.filters, 1))
        if prepare:
            prepare = _note("Keep the rows the MapleStats tool kept") + "\n" + prepare
        sections += [
            read,
            _note("3. Prepare data"),
            prepare,
            _derived(spec),
            "INSERT FILE='data/raw/maple_clean.sps' ENCODING='UTF8'.\nEXECUTE.\n",
            _sort(spec),
            "EXECUTE.\n",
        ]
    return _join(*sections), packages
