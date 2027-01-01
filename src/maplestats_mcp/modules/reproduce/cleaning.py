"""Cleaning appended to every reproduction script, per language.

Each script loads the data into `data` and applies the tool's filters on
the source's own column names. Then: R cleans names (janitor) before the
source-specific step; Python, Stata and Julia run the source-specific
step on the loaded names and clean names in the standard step. The
standard step gives consistent snake_case names, trimmed text, empty
strings as missing and numbers stored as text converted.

Each entry is a spec.Code: imports go to the script's setup section, so
no script loads a package midway (house convention).
"""

from __future__ import annotations

from maplestats_mcp.modules.reproduce.spec import Code

# Columns that hold codes, by their cleaned name: StatCan coordinates
# ("2.1" and "2.10" are different members), vector and product ids, DGUIDs,
# postal codes and FSAs, NAICS, NOC and SGC codes. They stay text, as do
# columns with a leading zero ("01", "000000001"). Checked live 2026-10-03:
# read as numbers, 18-10-0004's 2,139 coordinates collapsed to 2,011.
# Written for every engine (R's ICU, Python re, Julia PCRE, Stata regexm).
CODE_COLUMNS = (
    r"^(coordinate|vector|vector_?id|product_?id|pid|dguid|[a-z0-9_]*_dguid|postal_?code|"
    r"[a-z0-9_]*_postal_code|fsa|[a-z0-9_]*naics[a-z0-9_]*|noc|noc_[a-z0-9_]*|[a-z0-9_]*_noc|"
    r"sgc|sgc_[a-z0-9_]*|[a-z0-9_]*_sgc)$"
)
LEADING_ZERO = r"^-?0[0-9]"
# A "$" in a do-file string could start a global macro, so Stata matches the
# name followed by "|" instead of anchoring with "$".
_STATA_CODE_COLUMNS = CODE_COLUMNS.removesuffix("$") + "[|]"
# Numbers written as text with commas or no-break spaces. A column holding a
# clear decimal comma ("12,5", "0,500", "1 234,5", as French files write them)
# reads every comma as the decimal mark; otherwise commas group thousands
# ("1,006", as CMHC's English CSV exports write it).
DECIMAL_COMMA = (
    r"^-?(0,[0-9]+|[1-9][0-9]*,([0-9]{1,2}|[0-9]{4,})"
    r"|[1-9][0-9]{0,2}([\u00a0\u202f][0-9]{3})+,[0-9]+)$"
)
_HEAD = r"^-?[1-9][0-9]{0,2}"
GROUPED_NUMBER = _HEAD + r"((,[0-9]{3})+|([\u00a0\u202f][0-9]{3})+)([.][0-9]+)?$"
# In a semicolon-delimited file the comma is usually the decimal mark, so a
# comma groups thousands only with a decimal point too, or two separators.
_SEMICOLON_GROUPED = (
    _HEAD + r"((,[0-9]{3})+[.][0-9]+|(,[0-9]{3}){2,}|([\u00a0\u202f][0-9]{3})+([.][0-9]+)?)$"
)
_SPACES = r"[\u00a0\u202f]"
_SEPARATORS = r"[,\u00a0\u202f]"


def _julia(pattern: str) -> str:
    """PCRE writes a code point as \\x{00a0}."""
    return pattern.replace(r"\u00a0", r"\x{00a0}").replace(r"\u202f", r"\x{202f}")


# A "$" in a do-file string could start a global macro, so Stata matches the
# value followed by "|" instead of anchoring with "$".
def _stata(pattern: str) -> str:
    return pattern.removesuffix("$") + "[|]"


def generic(language: str, delimiter: str = ",") -> Code:
    """The generic cleaning step for a file with this delimiter."""
    code = GENERIC[language]
    if delimiter != ";":
        return code
    narrow, wide = _SEMICOLON_GROUPED, GROUPED_NUMBER
    if language == "julia":
        narrow, wide = _julia(narrow), _julia(wide)
    return Code(code.imports, code.body.replace(wide[:-1], narrow[:-1]))


GENERIC: dict[str, Code] = {
    "r": Code(
        ["dplyr", "purrr", "readr", "stringr"],
        (
            "# Standard cleaning: trimmed text, empty strings as missing, and numbers\n"
            "# stored as text converted to numbers. Codes stay text as the source\n"
            "# wrote them: columns named like one (coordinate, vector_id, dguid, NAICS,\n"
            "# postal code) and columns with a leading zero (01, 000000001).\n\n"
            f'code_columns <- "{CODE_COLUMNS}"\n'
            "data <- data |>\n"
            '  mutate(across(where(is.character), \\(x) na_if(str_trim(x), "")))\n'
            "keep_text <- names(data)[\n"
            "  str_detect(names(data), code_columns) |\n"
            "    map_lgl(\n"
            "      data,\n"
            f'      \\(column) is.character(column) && any(str_detect(column, "{LEADING_ZERO}"), na.rm = TRUE)\n'
            "    )\n"
            "]\n"
            "data <- data |>\n"
            "  mutate(\n"
            "    across(any_of(keep_text), \\(x) if (is.list(x)) x else as.character(x)),\n"
            "    across(where(is.character) & !any_of(keep_text), \\(x) {\n"
            f'      plain <- if (any(str_detect(x, "{DECIMAL_COMMA}"), na.rm = TRUE)) {{\n'
            f'        x |> str_remove_all("{_SPACES}") |> str_replace(",", ".")\n'
            "      } else {\n"
            f'        if_else(str_detect(x, "{GROUPED_NUMBER}"), str_remove_all(x, "{_SEPARATORS}"), x)\n'
            "      }\n"
            "      # A comma left over is neither mark, so the column stays text.\n\n"
            '      if (any(str_detect(plain, ","), na.rm = TRUE)) return(x)\n'
            "      parsed <- parse_guess(plain)\n"
            "      if (is.character(parsed)) x else parsed\n"
            "    })\n"
            "  )\n"
        ),
    ),
    "python": Code(
        ["import re", "import unicodedata"],
        (
            "# Standard cleaning: snake_case names as janitor's clean_names() gives them\n"
            "# in R (PÉRIODE -> periode, referenceNumber -> reference_number, # -> number,\n"
            "# % -> percent, apostrophes dropped, a leading digit prefixed with x),\n"
            "# trimmed text, empty strings as missing. Names that clean alike are\n"
            "# numbered as janitor numbers them (Indicator, indicator -> indicator,\n"
            "# indicator_2).\n\n"
            "clean_names = [\n"
            "    re.sub(\n"
            '        r"[^0-9a-z]+",\n'
            '        "_",\n'
            "        re.sub(\n"
            '            r"([a-z0-9])([A-Z])",\n'
            '            r"\\1_\\2",\n'
            '            "".join(\n'
            '                " " if unicodedata.category(ch)[0] in "PS" and not ch.isascii() else ch\n'
            '                for ch in unicodedata.normalize("NFKD", column.replace("\'", ""))\n'
            "            )\n"
            '            .replace("#", " number ")\n'
            '            .replace("%", " percent ")\n'
            '            .encode("ascii", "ignore")\n'
            "            .decode(),\n"
            "        ).lower(),\n"
            '    ).strip("_")\n'
            '    or "x"\n'
            "    for column in data.columns\n"
            "]\n"
            'clean_names = [f"x{name}" if name[0].isdigit() else name for name in clean_names]\n'
            "while len(set(clean_names)) < len(clean_names):\n"
            "    name_counts = {}\n"
            "    numbered = []\n"
            "    for name in clean_names:\n"
            "        name_counts[name] = name_counts.get(name, 0) + 1\n"
            "        count = name_counts[name]\n"
            '        numbered.append(name if count == 1 else f"{name}_{count}")\n'
            "    clean_names = numbered\n"
            "data = data.rename(dict(zip(data.columns, clean_names)))\n"
            'data = data.with_columns(pl.col(pl.Utf8).str.strip_chars().replace("", None))\n\n'
            "# Numbers stored as text become numbers: thousands separators removed\n"
            "# (1,006) or a decimal comma read (12,5). Codes stay text as the source\n"
            "# wrote them: columns named like one (coordinate, vector_id, dguid,\n"
            "# NAICS, postal code) and columns with a leading zero (01, 000000001).\n\n"
            f'code_columns = re.compile(r"{CODE_COLUMNS}")\n'
            f'grouped_number = r"{GROUPED_NUMBER}"\n'
            f'decimal_comma = r"{DECIMAL_COMMA}"\n'
            "for column in data.columns:\n"
            "    dtype = data.schema[column]\n"
            "    if code_columns.search(column) and not dtype.is_nested():\n"
            "        data = data.with_columns(pl.col(column).cast(pl.Utf8))\n"
            "        continue\n"
            "    if dtype != pl.Utf8 or data[column].null_count() == data.height:\n"
            "        continue\n"
            "    if data[column].str.contains(decimal_comma).any():\n"
            f'        plain = data[column].str.replace_all(r"{_SPACES}", "")\n'
            '        plain = plain.str.replace(",", ".", literal=True)\n'
            "    else:\n"
            "        plain = data.select(\n"
            "            pl.when(pl.col(column).str.contains(grouped_number))\n"
            f'            .then(pl.col(column).str.replace_all(r"{_SEPARATORS}", ""))\n'
            "            .otherwise(pl.col(column))\n"
            "        ).to_series()\n"
            "    numbers = plain.cast(pl.Float64, strict=False)\n"
            f'    leading_zero = data[column].str.contains(r"{LEADING_ZERO}").any()\n'
            "    if numbers.null_count() > data[column].null_count() or leading_zero:\n"
            "        continue\n"
            "    whole = plain.cast(pl.Int64, strict=False)\n"
            "    data = data.with_columns(whole if whole.null_count() == numbers.null_count() else numbers)\n"
        ),
    ),
    "stata": Code(
        [],
        (
            "* Standard cleaning: lower-case names, trimmed text, and numbers stored as\n"
            "* text converted (destring leaves genuinely non-numeric text alone). Codes\n"
            "* stay text as the source wrote them: variables named like one (coordinate,\n"
            "* vectorid, dguid, NAICS, postal code) and ones with a leading zero (01).\n"
            "* rename *, lower stops at a clash (Indicator next to indicator), so names\n"
            "* that lower-case alike are numbered as janitor numbers them (indicator,\n"
            "* indicator_2), then renamed in one group rename, which allows swaps.\n\n"
            "local names\n"
            "foreach var of varlist _all {\n"
            "    local names `names' `=strlower(\"`var'\")'\n"
            "}\n"
            "local dups : list dups names\n"
            'while "`dups\'" != "" {\n'
            "    local numbered\n"
            "    local before\n"
            "    foreach name of local names {\n"
            "        local count 1\n"
            "        foreach earlier of local before {\n"
            '            if "`earlier\'" == "`name\'" local ++count\n'
            "        }\n"
            "        local before `before' `name'\n"
            "        if `count' > 1 {\n"
            '            local name = substr("`name\'", 1, 32 - strlen("_`count\'")) + "_`count\'"\n'
            "        }\n"
            "        local numbered `numbered' `name'\n"
            "    }\n"
            "    local names `numbered'\n"
            "    local dups : list dups names\n"
            "}\n"
            "local old_names\n"
            "local new_names\n"
            "local i 0\n"
            "foreach var of varlist _all {\n"
            "    local ++i\n"
            "    local name : word `i' of `names'\n"
            '    if "`name\'" != "`var\'" {\n'
            "        local old_names `old_names' `var'\n"
            "        local new_names `new_names' `name'\n"
            "    }\n"
            "}\n"
            'if "`old_names\'" != "" {\n'
            "    rename (`old_names') (`new_names')\n"
            "}\n"
            "quietly ds, has(type string)\n"
            "local text_vars `r(varlist)'\n"
            "foreach var of local text_vars {\n"
            "    replace `var' = strtrim(`var')\n"
            f'    if regexm("`var\'|", "{_STATA_CODE_COLUMNS}") continue\n'
            f'    quietly count if regexm(`var\', "{LEADING_ZERO}")\n'
            "    if r(N) > 0 continue\n"
            "    tempvar plain\n"
            "    generate `plain' = `var'\n"
            f"""    quietly count if ustrregexm(`plain' + "|", "{_stata(DECIMAL_COMMA)}")\n"""
            "    if r(N) > 0 {\n"
            f"""        replace `plain' = subinstr(ustrregexra(`plain', "{_SPACES}", ""), ",", ".", .)\n"""
            "    }\n"
            "    else {\n"
            f"""        replace `plain' = ustrregexra(`plain', "{_SEPARATORS}", "") if ustrregexm(`plain' + "|", "{_stata(GROUPED_NUMBER)}")\n"""
            "    }\n"
            "    quietly count if `plain' != \"\" & missing(real(`plain'))\n"
            "    if r(N) == 0 replace `var' = `plain'\n"
            "    drop `plain'\n"
            "    destring `var', replace\n"
            "}\n"
        ),
    ),
    "julia": Code(
        ["DataFrames", "TidierData"],
        (
            "# Standard cleaning: snake_case names, trimmed text, empty strings as missing.\n\n"
            "data = @chain data begin\n    @clean_names\nend\n"
            "data = mapcols(\n"
            "    col -> eltype(col) <: Union{Missing, AbstractString} ?\n"
            "        [ismissing(x) || isempty(strip(x)) ? missing : strip(x) for x in col] : col,\n"
            "    data,\n"
            ")\n\n"
            "# Numbers stored as text become numbers. Codes stay text as the source\n"
            "# wrote them: columns named like one (coordinate, vector_id, dguid, NAICS,\n"
            "# postal code) and columns with a leading zero (01, 000000001).\n\n"
            f'code_columns = r"{CODE_COLUMNS}"\n'
            "for name in names(data)\n"
            "    column = data[!, name]\n"
            "    if occursin(code_columns, name)\n"
            "        data[!, name] = [ismissing(x) ? missing : string(x) for x in column]\n"
            "        continue\n"
            "    end\n"
            "    eltype(column) <: Union{Missing, AbstractString} || continue\n"
            "    values = collect(skipmissing(column))\n"
            f'    (isempty(values) || any(v -> occursin(r"{LEADING_ZERO}", v), values)) && continue\n'
            "    # Thousands separators are removed (1,006) or a decimal comma read\n"
            "    # (12,5) before parsing.\n\n"
            f'    comma = any(v -> occursin(r"{_julia(DECIMAL_COMMA)}", v), values)\n'
            "    plain(v) = comma ?\n"
            f'        replace(replace(v, r"{_julia(_SPACES)}" => ""), "," => "."; count = 1) :\n'
            f'        occursin(r"{_julia(GROUPED_NUMBER)}", v) ? replace(v, r"{_julia(_SEPARATORS)}" => "") : v\n'
            "    any(v -> isnothing(tryparse(Float64, plain(v))), values) && continue\n"
            "    whole = all(v -> !isnothing(tryparse(Int, plain(v))), values)\n"
            "    data[!, name] = [\n"
            "        ismissing(x) ? missing : parse(whole ? Int : Float64, plain(x)) for x in column\n"
            "    ]\n"
            "end\n"
        ),
    ),
}

# Runs before the standard step, so names are as the loader leaves them:
# R already snake_case (clean_names ran first), Stata as import delimited
# names them, Python and Julia as in the source file.
SPECIFIC: dict[str, dict[str, Code]] = {
    "statcan_table": {
        # No filter on the scaled value: suppressed cells (x, F, ..) have a missing
        # value, and the tool and the other languages keep those rows with their
        # flags. Until 2026-11-20 the R comment said cansim added val_norm, but R
        # reads StatCan's CSV itself since cansim's get_cansim() was dropped
        # (2026-11-18), so nothing added it.
        "r": Code(
            ["dplyr"],
            (
                "# value is in the unit named by scalar_factor; scalar_id is its power of ten.\n"
                "# Suppressed cells keep a missing value; status and symbol say why.\n\n"
                "data <- data |>\n"
                "  mutate(value_normalized = as.numeric(value) * 10^as.numeric(scalar_id))\n"
            ),
        ),
        "python": Code(
            [],
            (
                "# VALUE is in the unit named by SCALAR_FACTOR; SCALAR_ID is its power of ten.\n\n"
                "data = data.with_columns(\n"
                "    (\n"
                '        pl.col("VALUE").cast(pl.Float64, strict=False)\n'
                '        * 10.0 ** pl.col("SCALAR_ID").cast(pl.Int64, strict=False)\n'
                '    ).alias("VALUE_NORMALIZED")\n'
                ")\n"
            ),
        ),
        "stata": Code(
            [],
            (
                "* value is in the unit named by scalar_factor; scalar_id is its power of ten.\n\n"
                "* Variables come in as text (codes keep their form); real() reads numbers.\n\n"
                "generate double value_normalized = real(value) * 10^real(scalar_id)\n"
            ),
        ),
        "julia": Code(
            [],
            (
                "# VALUE is in the unit named by SCALAR_FACTOR; SCALAR_ID is its power of ten.\n\n"
                "# Columns are read as text (codes keep their form), so numbers are parsed.\n\n"
                "data.VALUE_NORMALIZED = [\n"
                '    something(tryparse(Float64, coalesce(v, "")), missing) *\n'
                '    10.0^something(tryparse(Int, coalesce(s, "")), missing)\n'
                "    for (v, s) in zip(data.VALUE, data.SCALAR_ID)\n"
                "]\n"
            ),
        ),
    },
    "statcan_vectors": {
        # The WDS JSON read directly (a reference-period request).
        "r": Code(
            ["dplyr", "lubridate"],
            (
                "# scalar_factor_code is the value's power of ten; ref_per is the reference date.\n\n"
                "data <- data |>\n"
                "  mutate(\n"
                "    value_normalized = as.numeric(value) * 10^as.numeric(scalar_factor_code),\n"
                "    ref_date = ymd(ref_per)\n"
                "  )\n"
            ),
        ),
        "python": Code(
            [],
            (
                "# scalarFactorCode is the value's power of ten; refPer is the reference date.\n\n"
                "data = data.with_columns(\n"
                '    (pl.col("value") * 10 ** pl.col("scalarFactorCode")).alias("value_normalized"),\n'
                '    pl.col("refPer").str.to_date(strict=False).alias("ref_date"),\n'
                ")\n"
            ),
        ),
        "stata": Code(
            [],
            (
                "* scalarfactorcode is the value's power of ten.\n\n"
                "generate double value_normalized = real(value) * 10^real(scalarfactorcode)\n"
                'generate ref_date = date(refper, "YMD")\n'
                "format ref_date %td\n"
            ),
        ),
        "julia": Code(
            [],
            (
                "# scalarFactorCode is the value's power of ten.\n\n"
                "data.value_normalized = data.value .* 10.0 .^ data.scalarFactorCode\n"
            ),
        ),
    },
    # R's latest-N script loads the vectors with cansim. Its val_norm also
    # divides percentages by 100 (7% became 0.07), unlike the other languages.
    "statcan_vectors_cansim": {
        "r": Code(
            ["dplyr"],
            (
                "# value is in the unit of the series; scalar_id is its power of ten. cansim's\n"
                "# val_norm is dropped: it also divides percentages by 100 (7% becomes 0.07).\n\n"
                "data <- data |>\n"
                "  mutate(value_normalized = as.numeric(value) * 10^as.numeric(scalar_id)) |>\n"
                '  select(-any_of("val_norm"))\n'
            ),
        ),
    },
    "valet": {
        "r": Code(
            ["dplyr", "lubridate", "stringr", "tidyr"],
            (
                "# Valet nests each series as <series>.v; make one row per date and series.\n\n"
                "data <- data |>\n"
                '  pivot_longer(-d, names_to = "series", values_to = "value") |>\n'
                "  mutate(\n"
                '    series = str_remove(series, "_v$") |> str_to_upper(),\n'
                "    value = as.numeric(value),\n"
                "    date = ymd(d)\n"
                "  ) |>\n"
                "  select(date, series, value) |>\n"
                "  arrange(series, date)\n"
            ),
        ),
        "python": Code(
            [],
            (
                "# Valet nests each series as <series>.v; make one row per date and series.\n\n"
                'data = data.unpivot(index="d", variable_name="series", value_name="value")\n'
                "data = data.with_columns(\n"
                '    pl.col("d").str.to_date().alias("date"),\n'
                '    pl.col("series").str.replace(r"\\.v$", ""),\n'
                '    pl.col("value").cast(pl.Float64, strict=False),\n'
                ').select("date", "series", "value").sort("series", "date")\n'
            ),
        ),
        # The Python block has already made one row per date and series.
        "stata": Code(
            [],
            (
                "* One row per date and series, as in R and Python.\n\n"
                'generate day = date(date, "YMD")\n'
                "format day %td\n"
                "drop date\n"
                "rename day date\n"
                "order date series value\n"
                "sort series date\n"
            ),
        ),
        "julia": Code(
            ["DataFrames", "Dates"],
            (
                "# Valet nests each series as {v: value}; make one row per date and series.\n\n"
                'data = stack(data, Not("d"); variable_name = "series", value_name = "cell")\n'
                "data.value = [\n"
                "    ismissing(cell) ? missing :\n"
                '        something(tryparse(Float64, string(get(cell, :v, ""))), missing)\n'
                "    for cell in data.cell\n"
                "]\n"
                "data.date = Date.(data.d)\n"
                'data = select(data, "date", "series", "value")\n'
                'sort!(data, ["series", "date"])\n'
            ),
        ),
    },
}

# French full tables (checked 2026-09-24 on 18100004-fra): same columns in
# French, e.g. VALEUR and IDENTIFICATEUR SCALAIRE (valeur and
# identificateur_scalaire after R's clean_names). Stata turns these accented,
# spaced headers into generic names, so its French version skips the scaling step.
SPECIFIC["statcan_table_fr"] = {
    "r": Code(
        ["dplyr"],
        (
            "# valeur est dans l'unité de facteur_scalaire; identificateur_scalaire en est\n"
            "# la puissance de dix.\n\n"
            "data <- data |>\n"
            "  mutate(\n"
            "    valeur_normalisee = as.numeric(valeur) * 10^as.numeric(identificateur_scalaire)\n"
            "  )\n"
        ),
    ),
    "python": Code(
        [],
        (
            "# VALEUR est dans l'unité de FACTEUR SCALAIRE; IDENTIFICATEUR SCALAIRE en est\n"
            "# la puissance de dix.\n\n"
            "data = data.with_columns(\n"
            "    (\n"
            '        pl.col("VALEUR").cast(pl.Float64, strict=False)\n'
            '        * 10.0 ** pl.col("IDENTIFICATEUR SCALAIRE").cast(pl.Int64, strict=False)\n'
            '    ).alias("VALEUR_NORMALISEE")\n'
            ")\n"
        ),
    ),
    "julia": Code(
        [],
        (
            "# VALEUR est dans l'unité de FACTEUR SCALAIRE; IDENTIFICATEUR SCALAIRE en est\n"
            "# la puissance de dix.\n\n"
            "data.VALEUR_NORMALISEE = [\n"
            '    something(tryparse(Float64, coalesce(v, "")), missing) *\n'
            '    10.0^something(tryparse(Int, coalesce(s, "")), missing)\n'
            '    for (v, s) in zip(data.VALEUR, data[!, "IDENTIFICATEUR SCALAIRE"])\n'
            "]\n"
        ),
    ),
}


def specific(language: str, source: str) -> Code | None:
    return SPECIFIC.get(source, {}).get(language)
