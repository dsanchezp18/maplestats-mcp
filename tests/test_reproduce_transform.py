"""reproduce_code for calls with `transform` or `frequency`.

The scripts must fetch the same levels as the tool, reaching back as far as
it did for the lag, and apply the same formula. The generated Python was
run live on 2026-10-27 for eight calls (WDS vectors, coordinate and range,
SDMX key and vector, Valet daily and monthly) and matched the tool's values;
here the offline checks: routing, the request, and the code each language gets.
"""

from __future__ import annotations

import shutil
import subprocess
from datetime import date, timedelta
from typing import Any

import pytest

from maplestats_mcp.modules.reproduce import builders, client
from maplestats_mcp.modules.reproduce.render import RENDERERS, stata_statements
from maplestats_mcp.shared.errors import InvalidInput


def _computed(transform: str, applied: str | None = None, ppy: int | None = 12) -> dict[str, Any]:
    return {
        "requested_transform": transform,
        "transform": applied or transform,
        "source_periods_per_year": ppy,
        "formula": f"Computed by MapleStats: {transform} = 100 * (x_t / x_{{t-12}} - 1)",
        "points": [],
    }


WDS_RESULT = {
    "series": [
        {"vector_id": 41690973, "transformed": _computed("yoy_pct_change")},
        {"vector_id": 2062815, "transformed": _computed("yoy_pct_change", "yoy_diff")},
    ]
}
ARGS = {"vector_ids": [41690973, 2062815], "latest_n": 3, "transform": "yoy_pct_change"}


def test_routing_with_and_without_a_transform():
    assert builders.argument_only("wds_get_data_from_vectors", {"vector_ids": [1]})
    assert not builders.argument_only("wds_get_data_from_vectors", ARGS)
    plain = {"product_id": 18100004, "coordinate": "2.2"}
    # Without a transform too: the vectors through WDS, not the full-table zip that
    # StatCan blocks for scripts since November 2026.
    assert builders.builder_for("wds_get_data_from_cube_coord", plain) is builders._cube_coord
    assert (
        builders.builder_for("wds_get_data_from_cube_coord", {**plain, "transform": "diff"})
        is builders._cube_coord
    )
    assert (
        builders.builder_for("wds_get_data_by_reference_period_range", {"vector_ids": [1]}) is None
    )
    with pytest.raises(InvalidInput):
        builders.transform_request({"transform": "growth"})


async def test_vector_script_fetches_the_lag_and_applies_the_formula():
    spec = await builders._vectors(ARGS, WDS_RESULT)
    # 3 months plus the 12 before them, as the tool asked WDS.
    assert spec.post_json == [
        {"vectorId": 41690973, "latestN": 15},
        {"vectorId": 2062815, "latestN": 15},
    ]
    assert "excel" not in spec.languages
    assert spec.native == {} and spec.source == ""
    assert any("Power Query" in note for note in spec.notes)
    code = {lang: RENDERERS[lang](spec, "wds_get_data_from_vectors") for lang in RENDERERS}
    assert all(out is not None for out in code.values())
    python = code["python"][0]
    assert "STEP_MONTHS = {'41690973': 1, '2062815': 1}" in python
    assert "RATE_SERIES = ['2062815']" in python
    assert "LATEST_N = 3" in python
    compile(python, "script.py", "exec")
    r = code["r"][0]
    assert 'rate_series <- c("2062815")' in r and "get_cansim" not in r
    julia = code["julia"][0]
    assert 'rate_series = Set{String}(["2062815"])' in julia
    # Stata runs the step in its Python block, one statement per line.
    block = stata_statements(spec.prepare["python"].body)
    compile(block, "stata_block.py", "exec")


async def test_reference_range_and_sdmx_requests_start_earlier():
    args = {
        "vector_ids": [41690973],
        "start_ref_period": "2026-07",
        "end_ref_period": "2026-09",
        "transform": "pct_change",
    }
    result = {"series": [{"vector_id": 41690973, "transformed": _computed("pct_change")}]}
    spec = await builders._reference_range(args, result)
    assert "startRefPeriod=2026-06-01" in spec.url and "endReferencePeriod=2026-09-30" in spec.url
    assert "WINDOW_START = date.fromisoformat('2026-07-01')" in spec.prepare["python"].body

    args = {
        "product_id": 18100004,
        "key": "2.2",
        "start_period": "2024-01",
        "end_period": "2025-12",
        "transform": "yoy_pct_change",
        "frequency": "annual",
    }
    result = {"series": [{"vector_id": 41690973, "transformed": _computed("yoy_pct_change")}]}
    spec = await builders._sdmx_data(args, result)
    # One year for the lag and one more so the first year is whole.
    assert spec.url.endswith("?startPeriod=2022-01&endPeriod=2025-12")
    assert "FREQUENCY_MONTHS = 12" in spec.prepare["python"].body


@pytest.mark.parametrize("end", ["2024", "2024-03", "2024-Q2", "2024-03-15"])
async def test_sdmx_script_window_end_matches_the_tools_window(end):
    from maplestats_mcp.modules.statcan.sdmx.client import _end

    args = {
        "product_id": 18100004,
        "key": "2.2",
        "start_period": "2023-01",
        "end_period": end,
        "transform": "yoy_pct_change",
    }
    result = {"series": [{"vector_id": 41690973, "transformed": _computed("yoy_pct_change")}]}
    spec = await builders._sdmx_data(args, result)
    tool_end = _end(end)
    assert tool_end is not None
    # The tool keeps the whole last period (end_period=2024 runs through 2024-12), so
    # the script must stop on the same day, not on the period's first day.
    assert f"WINDOW_END = date.fromisoformat('{tool_end.isoformat()}')" in (
        spec.prepare["python"].body
    )


async def test_valet_script_uses_the_window_the_tool_returned():
    args = {"series_names": ["V41690973"], "recent": 3, "transform": "yoy_pct_change"}
    result = {
        "observations": [
            {"ref_date": d, "values": {}} for d in ("2026-07-01", "2026-08-01", "2026-09-01")
        ],
        "transformed": {"V41690973": _computed("yoy_pct_change")},
    }
    spec = await builders._boc(args, result)
    assert spec.url.endswith("/V41690973/json?start_date=2025-07-01&end_date=2026-09-01")
    assert any("recent window" in note for note in spec.notes)
    assert 'pl.col("d").str.to_date()' in spec.prepare["python"].body


async def test_reproduce_says_why_there_is_no_excel_query(monkeypatch):
    async def run_tool(tool, args, lang="en"):
        return WDS_RESULT, []

    monkeypatch.setattr(client, "_run_tool", run_tool)
    result = await client.reproduce("wds_get_data_from_vectors", ARGS)
    assert {s.language for s in result.scripts} == {"r", "python", "stata", "julia"}
    assert any("Power Query cannot apply the transform" in note for note in result.notes)
    french = await client.reproduce("wds_get_data_from_vectors", ARGS, lang="fr")
    assert any("Power Query ne peut pas appliquer" in note for note in french.notes)


def test_generated_python_matches_the_tool_offline():
    pl = pytest.importorskip("polars")
    from maplestats_mcp.shared.transform import transform_series

    plan = builders._Plan(
        builders.TransformRequest("yoy_pct_change"), "wds", {"1": 1}, [], "", latest_n=3
    )
    months = [(2025 + (m - 1) // 12, (m - 1) % 12 + 1) for m in range(1, 16)]
    levels = [100 + i * 0.7 for i in range(15)]
    data = pl.DataFrame(
        {
            "vectorId": [1] * 15,
            "refPer": [f"{y}-{m:02d}-01" for y, m in months],
            "value": levels,
        }
    )
    code = builders._python_transform(plan)
    namespace = {"data": data, "pl": pl}
    exec("\n".join(code.imports) + "\n" + code.body, namespace)  # noqa: S102
    expected = transform_series(
        [(date(y, m, 1), v) for (y, m), v in zip(months, levels, strict=True)],
        source_ppy=12,
        transform="yoy_pct_change",
        latest_n=3,
    )
    assert namespace["data"]["value"].to_list() == pytest.approx([p.value for p in expected.points])


def test_window_is_read_and_checked():
    request = builders.transform_request({"transform": "moving_average", "window": 3})
    assert request is not None and request.window == 3
    for bad in (
        {"transform": "moving_average"},
        {"transform": "level", "window": 3},
        {"transform": "index", "index_base": "2020", "window": 3},
    ):
        with pytest.raises(InvalidInput, match="window"):
            builders.transform_request(bad)
    smoothed = builders.transform_request({"transform": "yoy_pct_change", "window": 36})
    assert smoothed is not None and smoothed.window == 36
    with pytest.raises(InvalidInput, match="whole number"):
        builders.transform_request({"transform": "moving_average", "window": "3"})


async def test_moving_average_script_fetches_the_window_and_every_language_has_it():
    args = {
        "vector_ids": [2062815],
        "latest_n": 3,
        "transform": "moving_average",
        "window": 3,
        "frequency": "annual",
    }
    computed = {
        **_computed("moving_average"),
        "formula": "Computed by MapleStats: moving_average_3 = mean(x_{t-2}, x_{t-1}, x_t)",
    }
    spec = await builders._vectors(
        args, {"series": [{"vector_id": 2062815, "transformed": computed}]}
    )
    # 3 years plus the 2 before them, in months, and 11 for a year still running.
    assert spec.post_json == [{"vectorId": 2062815, "latestN": 5 * 12 + 11}]
    assert spec.title.endswith("(moving_average 3, annual average)")
    code = {lang: RENDERERS[lang](spec, "wds_get_data_from_vectors") for lang in RENDERERS}
    python = code["python"][0]
    assert "WINDOW = 3" in python and "moving_average_3 = mean(x_{t-2}, x_{t-1}, x_t)" in python
    compile(python, "script.py", "exec")
    assert "ma_window <- 3L" in code["r"][0] and "moving_average = rowMeans(" in code["r"][0]
    assert "ma_window = 3" in code["julia"][0]
    compile(stata_statements(spec.prepare["python"].body), "stata_block.py", "exec")


@pytest.mark.parametrize("frequency", [None, "annual"])
def test_generated_python_moving_average_matches_the_tool_offline(frequency):
    pl = pytest.importorskip("polars")
    from maplestats_mcp.shared.transform import transform_series

    request = builders.TransformRequest("moving_average", frequency, window=3)
    plan = builders._Plan(request, "wds", {"1": 1}, [], "", latest_n=4)
    months = [(2019 + (m - 1) // 12, (m - 1) % 12 + 1) for m in range(1, 85)]
    levels: list[float | None] = [5 + (i % 7) * 0.3 for i in range(84)]
    levels[79] = None  # 2025-08 has no value
    del months[70], levels[70]  # and 2024-11 no row
    data = pl.DataFrame(
        {
            "vectorId": [1] * len(months),
            "refPer": [f"{y}-{m:02d}-01" for y, m in months],
            "value": levels,
        }
    )
    code = builders._python_transform(plan)
    namespace = {"data": data, "pl": pl}
    exec("\n".join(code.imports) + "\n" + code.body, namespace)  # noqa: S102
    expected = transform_series(
        [(date(y, m, 1), v) for (y, m), v in zip(months, levels, strict=True)],
        source_ppy=12,
        transform="moving_average",
        frequency=frequency,
        window=3,
        latest_n=4,
    )
    got = namespace["data"]["value"].to_list()
    assert len(got) == 4
    want = [p.value for p in expected.points]
    assert [v is None for v in got] == [v is None for v in want]
    assert any(v is not None for v in want) and any(v is None for v in want)
    assert [v for v in got if v is not None] == pytest.approx([v for v in want if v is not None])


async def test_smoothed_change_script_fetches_lag_and_window_in_every_language():
    args = {
        "vector_ids": [41690973],
        "latest_n": 3,
        "transform": "yoy_pct_change",
        "window": 3,
        "frequency": "annual",
    }
    formula = (
        "Computed by MapleStats: moving average over 3 years of yoy_pct_change = "
        "mean(y_{t-2}, y_{t-1}, y_t), y_t = 100 * (x_t / x_{t-1} - 1)"
    )
    computed = {**_computed("yoy_pct_change"), "formula": formula, "window": 3}
    spec = await builders._vectors(
        args, {"series": [{"vector_id": 41690973, "transformed": computed}]}
    )
    # 3 years, 1 before them for the yoy lag, 2 for the window, in months, and
    # 11 for a year still running.
    assert spec.post_json == [{"vectorId": 41690973, "latestN": (3 + 1 + 2) * 12 + 11}]
    assert spec.title.endswith("(yoy_pct_change, moving average 3, annual average)")
    code = {lang: RENDERERS[lang](spec, "wds_get_data_from_vectors") for lang in RENDERERS}
    python = code["python"][0]
    assert "WINDOW = 3" in python and 'if WINDOW and applied != "moving_average":' in python
    assert "moving average over 3 years of yoy_pct_change" in python
    compile(python, "script.py", "exec")
    r = code["r"][0]
    assert 'if (!is.na(ma_window) && applied != "moving_average")' in r
    julia = code["julia"][0]
    assert 'if ma_window !== nothing && applied != "moving_average"' in julia
    compile(stata_statements(spec.prepare["python"].body), "stata_block.py", "exec")


@pytest.mark.parametrize(
    ("transform", "frequency", "window", "rate"),
    [
        ("yoy_pct_change", "annual", 3, False),
        ("yoy_pct_change", None, 6, False),
        ("diff", None, 2, False),
        ("pct_change", "quarterly", 2, True),
        ("annualized_pct_change", None, 3, False),
    ],
)
def test_generated_python_smoothed_change_matches_the_tool_offline(
    transform, frequency, window, rate
):
    pl = pytest.importorskip("polars")
    from maplestats_mcp.shared.transform import transform_series

    request = builders.TransformRequest(transform, frequency, window=window)
    plan = builders._Plan(request, "wds", {"1": 1}, ["1"] if rate else [], "", latest_n=10)
    months = [(2019 + (m - 1) // 12, (m - 1) % 12 + 1) for m in range(1, 85)]
    levels: list[float | None] = [100 + i * 0.4 + (i % 5) * 0.9 for i in range(84)]
    levels[60] = None  # 2024-01 has no value
    del months[50], levels[50]  # and 2023-03 no row
    data = pl.DataFrame(
        {
            "vectorId": [1] * len(months),
            "refPer": [f"{y}-{m:02d}-01" for y, m in months],
            "value": levels,
        }
    )
    code = builders._python_transform(plan)
    namespace = {"data": data, "pl": pl}
    exec("\n".join(code.imports) + "\n" + code.body, namespace)  # noqa: S102
    expected = transform_series(
        [(date(y, m, 1), v) for (y, m), v in zip(months, levels, strict=True)],
        source_ppy=12,
        transform=transform,
        frequency=frequency,
        window=window,
        rate_unit=rate,
        latest_n=10,
    )
    got = namespace["data"]["value"].to_list()
    want = [p.value for p in expected.points]
    assert len(got) == len(want) and want
    assert [v is None for v in got] == [v is None for v in want]
    assert any(v is not None for v in want)
    assert [v for v in got if v is not None] == pytest.approx([v for v in want if v is not None])


@pytest.mark.parametrize(
    ("transform", "frequency", "latest_n", "gap"),
    [
        ("pct_change", None, 5, False),
        ("level", "annual", 1, False),
        ("yoy_diff", "annual", 2, False),
        ("level", "annual", 1, True),
    ],
)
def test_generated_python_matches_the_tool_on_negative_levels_and_a_running_year(
    transform, frequency, latest_n, gap
):
    pl = pytest.importorskip("polars")
    from maplestats_mcp.shared.transform import transform_series

    plan = builders._Plan(
        builders.TransformRequest(transform, frequency), "wds", {"1": 1}, [], "", latest_n=latest_n
    )
    # Monthly through 2026-10, the last months negative: the scripts leave a percent
    # change from a negative level null and, like the tool, count latest_n over
    # complete years only.
    months = [(2024 + i // 12, i % 12 + 1) for i in range(34)]
    levels = [50.0 - 3 * i for i in range(34)]
    if gap:  # 2025-06 has no row: 2025 is incomplete but not running, and stays null
        del months[17], levels[17]
    data = pl.DataFrame(
        {
            "vectorId": [1] * len(months),
            "refPer": [f"{y}-{m:02d}-01" for y, m in months],
            "value": levels,
        }
    )
    code = builders._python_transform(plan)
    namespace = {"data": data, "pl": pl}
    exec("\n".join(code.imports) + "\n" + code.body, namespace)  # noqa: S102
    expected = transform_series(
        [(date(y, m, 1), v) for (y, m), v in zip(months, levels, strict=True)],
        source_ppy=12,
        transform=transform,
        frequency=frequency,
        latest_n=latest_n,
    )
    got = namespace["data"]
    want = [p.value for p in expected.points]
    if frequency:
        assert got["period"].to_list()[-1] == date(2025, 1, 1)  # not the running 2026
        assert (got["value"].to_list()[-1] is None) == gap
    else:
        assert got["value"].to_list() == [None] * latest_n  # every base is negative
    assert got["period"].to_list() == [p.ref_date for p in expected.points]
    assert [v is None for v in got["value"].to_list()] == [v is None for v in want]
    assert [v for v in got["value"].to_list() if v is not None] == pytest.approx(
        [v for v in want if v is not None]
    )


def _uneven_series() -> dict[str, list[tuple[date, float | None]]]:
    """Weekly and daily series whose periods are complete, cut short, holed or missing a value."""
    weeks = [date(2023, 1, 4) + timedelta(weeks=i) for i in range(104)]
    assert weeks[-1] == date(2024, 12, 25)  # six days from the year's end, like V80691335's
    weekly: list[tuple[date, float | None]] = [(day, 4.0 + i * 0.01) for i, day in enumerate(weeks)]
    days = [date(2024, 1, 2) + timedelta(days=i) for i in range(364)]
    daily: list[tuple[date, float | None]] = [
        (day, 1.0 + i * 0.001) for i, day in enumerate(days) if day.weekday() < 5
    ]
    missing = [(day, None if day == date(2024, 5, 15) else level) for day, level in daily]
    return {
        "1": list(weekly),
        "2": [p for p in weekly if not date(2024, 3, 1) < p[0] < date(2024, 4, 20)],
        "3": list(daily),
        "4": missing,
        "5": [p for p in daily if p[0] < date(2024, 11, 20)],
        "6": weekly[:1],
    }


_UNEVEN = pytest.mark.parametrize(
    ("frequency", "aggregation"),
    [("annual", "average"), ("monthly", "average"), ("quarterly", "sum"), ("annual", "sum")],
)


def _uneven_plan(frequency: Any, aggregation: Any) -> tuple[Any, list[tuple[str, str, Any]]]:
    """The plan of a script, and the tool's own (series, period, value) rows."""
    from maplestats_mcp.shared.transform import transform_series

    series = _uneven_series()
    request = builders.TransformRequest("level", frequency, aggregation)
    plan = builders._Plan(request, "wds", dict.fromkeys(series, 0), [], "", latest_n=50)
    expected = []
    for name, points in series.items():
        computed = transform_series(
            points,
            source_ppy=None,
            transform="level",
            frequency=frequency,
            aggregation=aggregation,
            latest_n=50,
        )
        expected += [(name, p.ref_date.isoformat(), p.value) for p in computed.points]
    assert any(v is None for _, _, v in expected) and any(v for _, _, v in expected)
    return plan, expected


def _assert_same_rows(got: list[tuple[str, str, Any]], expected: list[tuple[str, str, Any]]):
    assert [row[:2] for row in got] == [row[:2] for row in expected]
    for (name, period, value), (_, _, want) in zip(got, expected, strict=True):
        assert (value is None) == (want is None), (name, period, value, want)
        assert value is None or value == pytest.approx(want), (name, period)


@_UNEVEN
def test_generated_python_treats_edges_holes_and_gaps_as_the_tool(frequency, aggregation):
    # Until 2026-12-26 the scripts lost the last year of a weekly series (V80691335's 2024,
    # 6.7265 in the tool) and gave a figure for a period with a hole, which the tool leaves out.
    pl = pytest.importorskip("polars")
    plan, expected = _uneven_plan(frequency, aggregation)
    rows = [(int(n), d.isoformat(), v) for n, points in _uneven_series().items() for d, v in points]
    data = pl.DataFrame(rows, schema=["vectorId", "refPer", "value"], orient="row")
    code = builders._python_transform(plan)
    namespace = {"data": data, "pl": pl}
    exec("\n".join(code.imports) + "\n" + code.body, namespace)  # noqa: S102
    got = namespace["data"].select("series", pl.col("period").cast(pl.Utf8), "value").rows()
    _assert_same_rows(got, expected)


@pytest.mark.r_julia
@_UNEVEN
@pytest.mark.parametrize("language", ["r", "julia"])
def test_generated_r_and_julia_treat_edges_holes_and_gaps_as_the_tool(
    language, frequency, aggregation, tmp_path
):
    binary = shutil.which("Rscript" if language == "r" else "julia")
    if binary is None:
        pytest.skip(f"{language} is not installed")
    plan, expected = _uneven_plan(frequency, aggregation)
    points = [(n, d, v) for n, series in _uneven_series().items() for d, v in series]
    ids = ", ".join(n for n, _, _ in points)
    days = ", ".join(f'"{d}"' for _, d, _ in points)
    absent = "NA" if language == "r" else "missing"
    levels = ", ".join(absent if v is None else repr(v) for _, _, v in points)
    if language == "r":
        code = builders._r_transform(plan)
        script = (
            "".join(f"library({p})\n" for p in code.imports)
            + f"data <- tibble(vectorId = c({ids}), refPer = c({days}), value = c({levels}))\n"
            + code.body
            + 'cat(paste(data$series, data$period, sprintf("%.10f", data$value)), sep = "\\n")\n'
        )
    else:
        code = builders._julia_transform(plan)
        script = (
            f"using {', '.join(code.imports)}\n"
            f"data = DataFrame(vectorId = [{ids}], refPer = [{days}], value = [{levels}])\n"
            + code.body
            + "for row in eachrow(data)\n"
            '    println(row.series, " ", row.period, " ", ismissing(row.value) ? "NA" : row.value)\n'
            "end\n"
        )
    path = tmp_path / ("steps.R" if language == "r" else "steps.jl")
    path.write_text(script, encoding="utf-8")
    run = subprocess.run(
        [binary, str(path)], check=False, capture_output=True, text=True, timeout=600
    )
    assert run.returncode == 0, run.stderr[-3000:]
    got = [line.split() for line in run.stdout.splitlines()]
    _assert_same_rows([(n, d, None if v == "NA" else float(v)) for n, d, v in got], expected)


@pytest.mark.r_julia
@pytest.mark.parametrize(("base", "expected"), [("2024-01", [100, 120, 90]), ("2020", [None] * 3)])
def test_the_r_index_is_one_value_per_period(base, expected, tmp_path):
    # ifelse() on the one-value test of the base gave the first period's index to every
    # row until 2026-12-26.
    rscript = shutil.which("Rscript")
    if rscript is None:
        pytest.skip("R is not installed")
    request = builders.TransformRequest("index", None, "average", index_base=base)
    plan = builders._Plan(request, "wds", {"1": 1}, [], "", latest_n=3)
    code = builders._r_transform(plan)
    script = (
        "".join(f"library({p})\n" for p in code.imports)
        + 'data <- tibble(vectorId = 1, refPer = c("2024-01-01", "2024-02-01", "2024-03-01"),\n'
        "  value = c(50, 60, 45))\n" + code.body + 'cat(data$value, sep = "\\n")\n'
    )
    path = tmp_path / "index.R"
    path.write_text(script, encoding="utf-8")
    run = subprocess.run(
        [rscript, str(path)], check=False, capture_output=True, text=True, timeout=120
    )
    assert run.returncode == 0, run.stderr[-3000:]
    got = [None if v == "NA" else float(v) for v in run.stdout.split()]
    # No value in the base period: no index, as in the tool.
    assert got == expected
