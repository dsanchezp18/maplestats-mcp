"""Summary scripts: a whole table downloaded and summarized outside the conversation.

reproduce_code for wds_get_full_table_download returns scripts that keep the members
and periods asked for (download the zip, rebuild through WDS at StatCan's captcha);
reproduce_code(summary=True) ends any R or Python script with a summary. No network: the WDS calls are replaced.
The Python script was also run live on 2026-11-03 against 18-10-0256 and
34-10-0130 (English and French editions).
"""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from maplestats_mcp.modules.reproduce import client, excel, sas, wds_table
from maplestats_mcp.modules.reproduce.builders import full_table_spec, table_member_filters
from maplestats_mcp.modules.reproduce.render import (
    _PY_SUMMARY,
    RENDERERS,
    _jl_filter,
    _py_filter,
    _r_filter,
)
from maplestats_mcp.modules.reproduce.spec import Filter, Spec
from maplestats_mcp.modules.statcan.wds import client as wds_client
from maplestats_mcp.modules.statcan.wds import table_query
from maplestats_mcp.modules.statcan.wds.schemas import CubeDimension, DimensionMember
from maplestats_mcp.shared.errors import InvalidInput, UpstreamUnavailable

_MEASURE = "Measure of core inflation based on a trimmed mean approach, CPI-trim"


def _by_language(result) -> dict[str, str]:
    return {s.language: s.code for s in result.scripts}


async def _full_table(monkeypatch, arguments, cube=None, **options):
    # The builder reads the arguments and, for `members`, the table's metadata: both
    # the tool's run and that read are replaced, so no request leaves the test.
    async def run_tool(name, args, lang="en"):
        return {}, []

    async def metadata(pid):
        if cube is None:
            raise UpstreamUnavailable("no metadata here")
        return cube, True

    monkeypatch.setattr(client, "_run_tool", run_tool)
    monkeypatch.setattr(wds_client, "cube_metadata_raw", metadata)
    return await client.reproduce("wds_get_full_table_download", arguments, **options)


async def test_a_full_table_script_tries_the_file_then_wds(monkeypatch):
    # StatCan's full-table zips answer most networks (cloud hosts and the hosted
    # server, 2026-11-20) but some get its captcha: R, Python and Stata download the
    # zip and rebuild the same rows through WDS only at the captcha. Until 2026-11-20
    # reproduce_code refused full tables. Run live on 2026-11-20 (18-10-0004, English
    # and French, both routes): the same final table either way.
    arguments = {
        "product_id": "18-10-0004-01",
        "members": {"Geography": ["Canada"]},
        "start_period": "2025",
    }
    result = await _full_table(monkeypatch, arguments)
    code = _by_language(result)
    assert set(code) == {"r", "python", "stata", "julia", "sas", "excel"}
    url = "https://www150.statcan.gc.ca/n1/tbl/csv/18100004-eng.zip"
    for language in ("r", "python", "stata"):
        assert url in code[language]
        assert "getDataFromCubePidCoordAndLatestNPeriods" in code[language]
    python = code["python"]
    compile(python, "python", "exec")
    fetch = python.split("def fetch_table", 1)[1]
    assert fetch.index(f"client.get({url!r})") < fetch.index("wds_rebuild(output)")
    assert "MEMBERS = {'Geography': ['Canada']}" in python
    assert "START_PERIOD = '2025'" in python
    assert 'list(dimension = "Geography", keep = c("Canada"))' in code["r"]
    assert "if (wds_captcha(response)) {" in code["r"]
    # Stata runs the same Python, one physical line at a time.
    block = code["stata"].split("python:\n", 1)[1].split("\nend\n", 1)[0]
    for line in filter(str.strip, block.splitlines()):
        compile(line, "stata", "exec")
    assert any("rebuild the same rows" in n for n in result.notes)


async def test_a_french_full_table_script_writes_the_french_edition(monkeypatch):
    arguments = {"product_id": 18100004, "members": {"Géographie": ["Québec"]}, "lang": "fr"}
    result = await _full_table(monkeypatch, arguments, language="r", lang="fr")
    (script,) = result.scripts
    assert "18100004-fra.zip" in script.code
    assert 'table_language <- "fr"' in script.code
    # R literals are ASCII: in a C locale a literal "É" reached R as "<c3><89>".
    settings = script.code.split("# --- Settings", 1)[1].split("# --- End of settings", 1)[0]
    assert 'list(dimension = "G\\u00e9ographie", keep = c("Qu\\u00e9bec"))' in settings
    assert "valeur_normalisee" in script.code
    assert any("vérification anti-robot" in n for n in result.notes)


def _coded_cube():
    """Shaped as 13-10-0785 and 13-10-0761: a first dimension that is a geography under
    another name, a header that ends with a space, members with a classification code."""

    def member(mid, en, fr, code):
        return {
            "memberId": mid,
            "memberNameEn": en,
            "memberNameFr": fr,
            "classificationCode": code,
            "memberUomCode": None,
            "vintage": None,
            "geoLevel": None,
            "terminated": 0,
        }

    def dimension(position, en, fr, members):
        return {
            "dimensionPositionId": position,
            "dimensionNameEn": en,
            "dimensionNameFr": fr,
            "hasUom": False,
            "member": members,
        }

    place, place_fr = "Geography, place of occurrence", "Géographie, lieu de survenue"
    colon = member(1, "Colon and rectum", "Côlon et rectum", "C18.0-C18.9, C19.9")
    stages = [member(1, "Stage I", "Stade I", None), member(2, "Stage II", "Stade II", None)]
    return {
        "dimension": [
            dimension(1, place, place_fr, [member(1, "Canada", "Canada", "11124")]),
            dimension(2, "Cancer", "Cancer", [colon]),
            dimension(3, "Stage at diagnosis ", "Stade au moment du diagnostic", stages),
        ]
    }


_CODED_FILE = {
    "GEO": ["Canada"] * 3,
    "Cancer": ["Colon and rectum [C18.0-C18.9, C19.9]"] * 2 + ["Lung [C34]"],
    "Stage at diagnosis ": ["Stage I", "Stage II", "Stage I"],
    "VALUE": ["1", "2", "3"],
}


@pytest.mark.parametrize(
    "members",
    [
        {"Cancer": ["Colon and rectum"], "Stage at diagnosis": ["Stage I"]},
        {"cancer": ["Colon and rectum [C18.0-C18.9, C19.9]"], "Stage at diagnosis ": ["1"]},
        {"Geography, place of occurrence": ["Canada"], "Cancer": ["1"],
         "Stade au moment du diagnostic": ["Stade I"]},
    ],
)  # fmt: skip
def test_members_match_the_files_own_spelling(members):
    # Kept 0 of 599,040 rows of 13-10-0761 until 2026-12-26, and "Stage at diagnosis"
    # stopped on a column that is not there: the header is "Stage at diagnosis ".
    pl = pytest.importorskip("polars")
    filters = table_member_filters(members, None, None, "en", _coded_cube())
    data = pl.DataFrame(_CODED_FILE)
    for item in filters:
        data = data.filter(eval(_py_filter(item), {"pl": pl}))
    assert data["VALUE"].to_list() == ["1"]


def test_members_in_the_french_file():
    members = {"Geography, place of occurrence": ["Canada"], "Cancer": ["Colon and rectum"]}
    place, cancer = table_member_filters(members, None, None, "fr", _coded_cube())
    assert (place.columns, place.value) == (["GÉO"], ["Canada"])
    assert "Côlon et rectum [C18.0-C18.9, C19.9]" in cancer.value


async def test_a_full_table_script_uses_the_metadata_for_its_members(monkeypatch):
    arguments = {"product_id": 13100761, "members": {"Cancer": ["Colon and rectum"]}}
    result = await _full_table(monkeypatch, arguments, cube=_coded_cube())
    for language, code in _by_language(result).items():
        assert "[c18.0-c18.9, c19.9]" in code.lower(), language
    assert not any("could not be read" in n for n in result.notes)
    # Without the metadata the name is used as written, and the notes say so.
    result = await _full_table(monkeypatch, arguments)
    assert any("could not be read" in n for n in result.notes)
    with pytest.raises(InvalidInput, match="no dimension"):
        await _full_table(
            monkeypatch, {**arguments, "members": {"Sex": ["Males"]}}, cube=_coded_cube()
        )


async def test_a_full_table_summary_comes_in_r_and_python(monkeypatch):
    result = await _full_table(monkeypatch, {"product_id": "18-10-0256-01"}, summary=True)
    assert {s.language for s in result.scripts} == {"r", "python"}
    assert all("Summarize" in s.code for s in result.scripts)


@pytest.mark.parametrize(
    "members, period",
    [
        (["Canada"], None),  # not a mapping
        ({"Geography": []}, None),
        ({"Geography": [""]}, None),
        ({"Geo`graphy": ["Canada"]}, None),  # would leave R's backticks
        (None, "January 2025"),
    ],
)
def test_bad_members_or_periods_are_refused(members, period):
    with pytest.raises(InvalidInput):
        full_table_spec(18100256, "en", members, period)


def test_in_filter_in_julia_and_excel():
    spec = Spec(
        kind="csv",
        url="https://x.ca/f.csv",
        file_name="f.csv",
        method="exact",
        filters=[Filter("in", ["GEO"], ["Canada", " Ontario "])],
    )
    julia, _ = RENDERERS["julia"](spec, "t")  # type: ignore[misc]
    assert 'lowercase(strip(string(coalesce(row["GEO"], "")))) in ("canada", "ontario",)' in julia
    from maplestats_mcp.modules.reproduce.excel import render_excel

    rendered = render_excel(spec, "t")
    assert rendered is not None
    assert 'List.Contains({"canada", "ontario"}' in rendered[0]


def test_python_summary_prints_a_summary_not_the_rows():
    pl = pytest.importorskip("polars")
    data = pl.DataFrame(
        {
            "ref_date": [f"2025-{m:02d}" for m in range(1, 13)] * 2,
            "geo": ["Canada"] * 24,
            "measure": ["a"] * 12 + ["b"] * 12,
            "value": [float(v) for v in range(24)],
            "status": [None] * 24,
        }
    )
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        exec(_PY_SUMMARY, {"pl": pl, "data": data, "raw_path": "data/raw/x.zip"})  # noqa: S102
    text = out.getvalue()
    assert text.startswith("24 rows x 5 columns; download saved as data/raw/x.zip")
    assert "- geo (1 distinct): Canada" in text
    assert "- value (24 distinct): 0.0 to 23.0" in text
    assert "- status (0 distinct): all missing" in text
    # The row printout leaves out the columns with one value.
    table = text.split("shape:")[1]
    assert "measure" in table and "geo" not in table


# wds_get_full_table_download ----------------------------------------------------


def _metadata(member_count: int | None = None):
    geography = CubeDimension(
        dimension_position_id=1,
        dimension_name_en="Geography",
        dimension_name_fr="Géographie",
        has_uom=False,
        member_count=member_count or 2,
        members=[
            DimensionMember(
                member_id=1,
                parent_member_id=None,
                member_name_en="Montreal, Quebec",
                member_name_fr="Montréal, Québec",
            ),
            DimensionMember(
                member_id=2,
                parent_member_id=None,
                member_name_en="Barrie, Ontario",
                member_name_fr="Barrie, Ontario",
            ),
        ],
    )
    return SimpleNamespace(dimensions=[geography])


@pytest.mark.parametrize(
    ("end", "bound"),
    [("2025", "2025-12-31"), ("2025-03", "2025-03-31"), ("2025-03-15", "2025-03-15")],
)
def test_end_period_keeps_the_whole_last_period(end, bound):
    # "2025-03" > "2025" as text: an end of 2025 must keep 2025's months.
    spec = full_table_spec("18-10-0256-01", "en", None, None, end)
    (last,) = [f for f in spec.filters if f.op == "until"]
    assert last.value == bound


# A REF_DATE with two ends and a bound longer than REF_DATE's own form were compared as
# text until 2026-12-26: "2019/2020" > "2019-12-31" left the last school year of
# 37-10-0018 out, and "2018" < "2018-01" the first year. The scripts now keep the rows
# wds_query_table keeps.
_WINDOWS = pytest.mark.parametrize(
    "start, end, kept",
    [
        ("2018", "2019", ["2018/2019", "2019/2020", "2018", "2019", "2019-04/2020-03", "2019-12"]),
        ("2018-01", "2019-12", ["2018/2019", "2019/2020", "2018", "2019", "2019-04/2020-03",
                                "2019-12"]),
        ("2019-04", None, ["2019-04/2020-03", "2020/2021", "2020", "2019-12", "2020-01-15"]),
        (None, "2018-06-30", ["2017/2018", "2018/2019", "2018"]),
    ],
)  # fmt: skip
_REF_DATES = [
    "2017/2018", "2018/2019", "2019/2020", "2020/2021", "2018", "2019", "2020",
    "2019-04/2020-03", "2019-12", "2020-01-15",
]  # fmt: skip


def _kept_by_wds_query_table(start, end):
    first, last = table_query._bounds(start, end)
    return [
        p for p in _REF_DATES if table_query._in_window(table_query._ref_period(p), first, last)
    ]


@_WINDOWS
def test_the_files_filter_keeps_the_periods_wds_query_table_keeps(start, end, kept):
    pl = pytest.importorskip("polars")
    assert sorted(kept) == sorted(_kept_by_wds_query_table(start, end))
    data = pl.DataFrame({"REF_DATE": _REF_DATES})
    for item in table_member_filters(None, start, end, "en"):
        data = data.filter(eval(_py_filter(item), {"pl": pl}))
    assert data["REF_DATE"].to_list() == _kept_by_wds_query_table(start, end)


@pytest.mark.r_julia
@_WINDOWS
@pytest.mark.parametrize("language", ["r", "julia"])
def test_the_r_and_julia_filters_keep_the_periods_wds_query_table_keeps(
    language, start, end, kept, tmp_path
):
    binary = shutil.which("Rscript" if language == "r" else "julia")
    if binary is None:
        pytest.skip(f"{language} is not installed")
    filters = table_member_filters(None, start, end, "en")
    dates = ", ".join(f'"{p}"' for p in _REF_DATES)
    if language == "r":
        script = (
            "library(dplyr)\nlibrary(stringr)\n"
            f"data <- tibble(REF_DATE = c({dates})) |>\n"
            f"  filter({', '.join(map(_r_filter, filters))})\n"
            'cat(data$REF_DATE, sep = "\\n")\n'
        )
    else:
        script = (
            f'rows = [Dict("REF_DATE" => p) for p in [{dates}]]\n'
            f"filter!(row -> {' && '.join(map(_jl_filter, filters))}, rows)\n"
            'foreach(row -> println(row["REF_DATE"]), rows)\n'
        )
    path = tmp_path / ("keep.R" if language == "r" else "keep.jl")
    path.write_text(script, encoding="utf-8")
    run = subprocess.run(
        [binary, str(path)], check=False, capture_output=True, text=True, timeout=600
    )
    assert run.returncode == 0, run.stderr[-3000:]
    assert run.stdout.split() == _kept_by_wds_query_table(start, end)


def test_the_sas_and_power_query_filters_compare_the_periods_first_day():
    (since, until) = table_member_filters(None, "2018-01", "2019", "en")
    spec = full_table_spec("37-10-0018-01", "en")
    day = "substr(cats(scan(ref_date, 1, '/'), '-01-01'), 1, 10)"
    assert sas._filter(since, spec) == [f"{day} >= '2018-01-01'"]
    assert sas._filter(until, spec) == [f"{day} <= '2019-12-31'"]
    day = (
        'Text.Start(Text.BeforeDelimiter(AsText(Record.Field(_, "REF_DATE")), "/") & "-01-01", 10)'
    )
    assert excel._filter(since) == f'{day} >= "2018-01-01"'
    assert excel._filter(until) == f'{day} <= "2019-12-31"'


_R_WRITE = """
library(jsonlite)
input <- fromJSON({input}, simplifyVector = FALSE)
table_language <- "en"
start_period <- input$start
end_period <- input$end
answers <- list(list(combo = input$dimensions[[1]]$member, series = input$series))
wds_write({output}, list(frequencyCode = input$code), input$codes, input$dimensions, answers)
"""


_REBUILD_BOUNDS = pytest.mark.parametrize(
    "code, periods, start, end, kept",
    [
        # An end of "2025" keeps 2025's months, as the zip route's filter does.
        (6, ["2024-12", "2025-01", "2025-12", "2026-01"], None, "2025", ["2025-01", "2025-12"]),
        (1, ["2025-03-15", "2025-03-31", "2025-04-01"], None, "2025-03", ["2025-03-15"]),
        # 2020 starts before 2020-06, so the zip route drops the year too.
        (12, ["2020", "2021"], "2020-06", None, ["2021"]),
        # A school year is kept by its first side, and a month bound covers a year.
        (
            12,
            ["2017/2018", "2018/2019", "2019/2020", "2020/2021"],
            "2018",
            "2019",
            ["2018/2019", "2019/2020"],
        ),
        (12, ["2017", "2018", "2019", "2020"], "2018-01", "2019-12", ["2018", "2019"]),
    ],
)
_REBUILD_CODES = {"uom": [], "scalar": [], "status": [], "symbol": [], "securityLevel": []}


def _rebuild_input(periods):
    """(dimensions, series): a one-member table with one point per period."""
    member = {"memberId": 1, "memberNameEn": "All", "memberUomCode": None, "terminated": 0}
    member |= {"vintage": None, "geoLevel": None, "classificationCode": None}
    dimensions = [
        {"dimensionNameEn": "Item", "dimensionPositionId": 1, "hasUom": False, "member": [member]}
    ]
    full = {4: "-01-01", 7: "-01", 10: ""}
    points = [
        {
            "refPer": p + full[len(p)] if "/" not in p else f"{p[:4]}-07-01",
            "refPer2": f"{p[5:]}-06-30" if "/" in p else None,
            "releaseTime": "2026-01-20T08:30",
            "value": 1,
            "decimals": 0,
            "scalarFactorCode": 0,
            "statusCode": 0,
            "symbolCode": 0,
        }
        for p in periods
    ]
    return dimensions, {"coordinate": "1.0.0", "vectorId": 1, "vectorDataPoint": points}


def _assert_kept_as_by_the_filter(output, periods, start, end, kept):
    lines = output.read_text(encoding="utf-8-sig").splitlines()[1:]
    rebuilt = [line.split(",")[0].strip('"') for line in lines]
    pl = pytest.importorskip("polars")
    by_filter = pl.DataFrame({"REF_DATE": periods})
    for item in table_member_filters(None, start, end, "en"):
        by_filter = by_filter.filter(eval(_py_filter(item), {"pl": pl}))
    assert rebuilt == by_filter["REF_DATE"].to_list()
    assert set(kept) <= set(rebuilt)


@_REBUILD_BOUNDS
def test_the_wds_rebuild_keeps_the_periods_the_files_filter_keeps(
    tmp_path, code, periods, start, end, kept
):
    namespace: dict = {
        "START_PERIOD": start,
        "END_PERIOD": end,
        "LANG": "en",
        "PRODUCT_ID": 1,
        "MEMBERS": {},
        "MAX_CALLS": 1,
    }
    exec("\n".join(wds_table.PY_IMPORTS) + "\n" + wds_table._PY_FUNCTIONS, namespace)  # noqa: S102
    dimensions, series = _rebuild_input(periods)
    output = tmp_path / "table.csv"
    answers = [(tuple(dimensions[0]["member"]), series)]
    namespace["wds_write"](output, {"frequencyCode": code}, _REBUILD_CODES, dimensions, answers)
    _assert_kept_as_by_the_filter(output, periods, start, end, kept)


@pytest.mark.r_julia
@_REBUILD_BOUNDS
def test_the_r_rebuild_keeps_the_periods_the_files_filter_keeps(
    tmp_path, code, periods, start, end, kept
):
    rscript = shutil.which("Rscript")
    if rscript is None:
        pytest.skip("R is not installed")
    dimensions, series = _rebuild_input(periods)
    fixture = tmp_path / "input.json"
    fixture.write_text(
        json.dumps(
            {
                "start": start,
                "end": end,
                "code": code,
                "codes": _REBUILD_CODES,
                "dimensions": dimensions,
                "series": series,
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "table.csv"
    probe = tmp_path / "probe.R"
    probe.write_text(
        wds_table._R_FUNCTIONS
        + _R_WRITE.format(
            input=json.dumps(fixture.as_posix()), output=json.dumps(output.as_posix())
        ),
        encoding="utf-8",
    )
    run = subprocess.run(
        [rscript, str(probe)], check=False, capture_output=True, text=True, timeout=120
    )
    assert run.returncode == 0, run.stderr
    _assert_kept_as_by_the_filter(output, periods, start, end, kept)


# StatCan's own lines for two tables (files read 2026-12-26): the first dimension is GEO
# whatever its name, and the other dimensions' members carry their code.
_LAYOUTS = pytest.mark.parametrize(
    "first, second, line",
    [
        (
            ("Geography, province of origin", "Canada", {"vintage": 2016, "geoLevel": 0,
                                                         "classificationCode": "11124"}),
            ("Industry", "All industries", {"classificationCode": "T001"}),
            '"Canada","2016A000011124","All industries [T001]"',
        ),
        (
            ("Province of study", "Alberta", {}),
            ("Geography, province of destination", "Canada", {}),
            '"Alberta","","Canada"',
        ),
    ],
)  # fmt: skip


def _layout_input(first, second):
    dimensions = [
        {
            "dimensionNameEn": name,
            "dimensionPositionId": i + 1,
            "hasUom": False,
            "member": [
                {"memberId": 1, "memberNameEn": member, "memberUomCode": None, "terminated": 0}
                | {"vintage": None, "geoLevel": None, "classificationCode": None}
                | extra
            ],
        }
        for i, (name, member, extra) in enumerate((first, second))
    ]
    _, series = _rebuild_input(["2025"])
    return dimensions, {**series, "coordinate": "1.1.0"}


def _assert_layout(output, second, line):
    header, row = output.read_text(encoding="utf-8-sig").splitlines()
    assert header.startswith(f'"REF_DATE","GEO","DGUID","{second[0]}","UOM"')
    assert row.startswith(f'"2025",{line},')


@_LAYOUTS
def test_the_wds_rebuild_writes_the_files_geography_and_codes(tmp_path, first, second, line):
    namespace: dict = {
        "START_PERIOD": None,
        "END_PERIOD": None,
        "LANG": "en",
        "PRODUCT_ID": 1,
        "MEMBERS": {second[0]: [f"{second[1]} [T001]", second[1]]},
        "MAX_CALLS": 1,
    }
    exec("\n".join(wds_table.PY_IMPORTS) + "\n" + wds_table._PY_FUNCTIONS, namespace)  # noqa: S102
    dimensions, series = _layout_input(first, second)
    assert namespace["wds_keep"](dimensions[1]) == dimensions[1]["member"]
    answers = [(tuple(d["member"][0] for d in dimensions), series)]
    output = tmp_path / "table.csv"
    namespace["wds_write"](output, {"frequencyCode": 12}, _REBUILD_CODES, dimensions, answers)
    _assert_layout(output, second, line)


@pytest.mark.r_julia
@_LAYOUTS
def test_the_r_rebuild_writes_the_files_geography_and_codes(tmp_path, first, second, line):
    rscript = shutil.which("Rscript")
    if rscript is None:
        pytest.skip("R is not installed")
    dimensions, series = _layout_input(first, second)
    fixture = tmp_path / "input.json"
    given = {"code": 12, "codes": _REBUILD_CODES, "dimensions": dimensions, "series": series}
    fixture.write_text(json.dumps(given), encoding="utf-8")
    output = tmp_path / "table.csv"
    write = _R_WRITE.replace(
        "combo = input$dimensions[[1]]$member",
        "combo = lapply(input$dimensions, \\(d) d$member[[1]])",
    ).format(input=json.dumps(fixture.as_posix()), output=json.dumps(output.as_posix()))
    probe = tmp_path / "probe.R"
    probe.write_text(wds_table._R_FUNCTIONS + write, encoding="utf-8")
    run = subprocess.run(
        [rscript, str(probe)], check=False, capture_output=True, text=True, timeout=120
    )
    assert run.returncode == 0, run.stderr
    _assert_layout(output, second, line)


async def test_the_sdmx_file_has_no_script(monkeypatch):
    # The scripts used to download the CSV zip, a different file from the link returned.
    with pytest.raises(InvalidInput, match="SDMX"):
        await _full_table(monkeypatch, {"product_id": 18100004, "format": "sdmx"})
