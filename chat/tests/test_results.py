# ============================================================
# Tests for the data and sources drawn under an answer
# Author: Daniel Sanchez
# Purpose: Check that series, table rows and sources come from tool results
# Inputs:  trimmed copies of real MapleStats tool results
# Outputs: pass/fail
# ============================================================

import json
import random
from types import SimpleNamespace

import pytest

import app as chat_app
import results

# wds_get_data_from_vectors for v3823103, trimmed (shape as served 2026-11-02).
WDS = {
    "series": [
        {
            "product_id": 34100133,
            "coordinate": "125.3.3.0.0.0.0.0.0.0",
            "vector_id": 3823103,
            "context": {
                "table_id": "34-10-0133-01",
                "table_title": "CMHC, average rents for areas with a population of 10,000 and over",
                "table_url": "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3410013301",
                "series_title": "Toronto, Ontario;Row and apartment structures of three units and over;Two bedroom units",
                "unit": "Dollars",
                "scale": "units",
                "frequency": "Annual",
                "geography": "Toronto, Ontario",
                "table_release_time": "2025-12-17T08:30",
                "notes": [
                    "Unit is current (nominal) dollars, not adjusted for inflation."
                ],
            },
            "observations": [
                {
                    "ref_period": "2025-01-01",
                    "value": 2045.0,
                    "status": "normal",
                    "release_time": "2025-12-17T13:30:00Z",
                    "scale_multiplier": 1,
                },
                {
                    "ref_period": "2024-01-01",
                    "value": 1972.0,
                    "status": "normal",
                    "release_time": "2025-02-04T13:30:00Z",
                    "scale_multiplier": 1,
                },
            ],
        }
    ],
    "failed": [],
    "provenance": {
        "source": "statcan-wds",
        "url": "https://www150.statcan.gc.ca/t1/wds/rest/getDataFromVectorsAndLatestNPeriods",
        "caveats": ["These tables republish CMHC's Rental Market Survey..."],
        "licence": "Source: Statistics Canada.",
    },
}

SDMX = {
    "dataflow_id": "DF_11100190",
    "series": [
        {
            "series_key": {"Geography": "17"},
            "vector_id": 96415851,
            "uom_code": "455",
            "context": {"unit": "2024 constant dollars", "table_id": "11-10-0190-01"},
            "observations": [
                {
                    "period": "2024",
                    "value": 82500.0,
                    "status": "data quality: excellent",
                }
            ],
        }
    ],
    "provenance": {
        "source": "statcan-sdmx",
        "url": "https://www150.statcan.gc.ca/t1/wds/sdmx/x",
    },
}


def test_wds_series_come_with_their_citation():
    out = results.collect([("wds_get_data_from_vectors", json.dumps(WDS))])
    (series,) = out["data"]
    assert series["vector_id"] == "v3823103"
    assert series["title"].startswith("Toronto, Ontario · Row and apartment")
    assert series["unit"] == "Dollars" and series["scale"] is None
    assert series["release"] == "2025-12-17"
    assert [p["period"] for p in series["points"]] == ["2024-01-01", "2025-01-01"]
    assert (
        series["points"][1]["value"] == 2045.0 and series["points"][1]["status"] is None
    )
    assert series["caveats"] and series["notes"]
    assert out["sources"][0]["source"] == "statcan-wds"


def test_sdmx_series_and_quality_flags():
    (series,) = results.collect([("sdmx_get_vector_data", SDMX)])["data"]
    assert series["unit"] == "2024 constant dollars"
    assert series["points"] == [
        {"period": "2024", "value": 82500.0, "status": "data quality: excellent"}
    ]


def test_discovery_and_bad_results_add_nothing():
    out = results.collect(
        [
            ("search_tools", '[{"name": "x"}]'),
            ("plan_query", '{"topics": []}'),
            ("wds_get_data_from_vectors", "not json"),
        ]
    )
    assert (out["data"], out["sources"]) == ([], [])


def test_a_refetched_series_is_kept_once():
    out = results.collect([("a", WDS), ("b", WDS)])
    assert len(out["data"]) == 1 and len(out["sources"]) == 2


def test_a_non_statcan_result_still_lists_its_source():
    boc = {
        "observations": [],
        "provenance": {
            "source": "boc-valet",
            "url": "https://www.bankofcanada.ca/valet/x",
        },
    }
    out = results.collect([("boc_get_observations", boc)])
    assert out["data"] == [] and out["sources"][0]["source"] == "boc-valet"


def test_anthropic_backend_returns_the_data_it_saw(monkeypatch):
    import asyncio

    from tests.test_app import _fake_anthropic

    use = SimpleNamespace(
        type="mcp_tool_use",
        id="t1",
        name="call_tool",
        input={"name": "wds_get_data_from_vectors", "arguments": {}},
    )
    result = SimpleNamespace(
        type="mcp_tool_result",
        tool_use_id="t1",
        is_error=False,
        content=[SimpleNamespace(type="text", text=json.dumps(WDS))],
    )
    answer = SimpleNamespace(type="text", text="Rent was $2,045.")
    _fake_anthropic(
        monkeypatch,
        [SimpleNamespace(content=[use, result, answer], stop_reason="end_turn")],
    )
    out = asyncio.run(chat_app.ask_anthropic([{"role": "user", "content": "rent?"}]))
    assert out["answer"] == "Rent was $2,045."
    assert out["data"][0]["vector_id"] == "v3823103"
    assert out["sources"][0]["tool"] == "wds_get_data_from_vectors"


def test_bank_of_canada_series_are_charted():
    valet = {
        "series": {
            "V39079": {"label": "Target for the overnight rate", "unit": "Percent"}
        },
        "observations": [
            {"ref_date": "2026-10-30", "values": {"V39079": 2.5}},
            {"ref_date": "2026-10-28", "values": {"V39079": 2.25}},
        ],
        "provenance": {"source": "boc", "url": "https://www.bankofcanada.ca/valet/x"},
    }
    (series,) = results.collect([("boc_get_observations", valet)])["data"]
    assert series["unit"] == "Percent" and series["vector_id"] == "V39079"
    assert [p["value"] for p in series["points"]] == [2.25, 2.5]


# cmhc_get_table_data for Toronto's average rents, trimmed (shape as served 2026-11-03).
CMHC = {
    "table_id": "2.2.11",
    "table_name": "Historical Average Rents by Bedroom Type",
    "geography_name": "Toronto",
    "category_level_1": "Primary Rental Market",
    "category_level_2": "Average Rent ($)",
    "column_field": "2",
    "row_field": "TIMESERIES",
    "columns": ["2 Bedroom", "Total"],
    "rows": [
        {
            "period": "2025 October",
            "values": {
                "2 Bedroom": {"value": 2045.0, "flag": "a"},
                "Total": {"value": 1849.0, "flag": "a"},
            },
        },
        {
            "period": "2019 October",
            "values": {
                "2 Bedroom": {"value": 1563.0, "flag": "a"},
                "Total": {"value": None, "flag": "**"},
            },
        },
    ],
    "notes": ["Source: CMHC Rental Market Survey"],
    "provenance": {
        "source": "cmhc",
        "url": "https://www03.cmhc-schl.gc.ca/hmip-pimh/en/TableMapChart/ExportTable",
    },
}


def test_cmhc_time_series_become_one_series_per_column():
    out = results.collect([("cmhc_get_table_data", CMHC)])
    two_bed, total = out["data"]
    assert two_bed["title"] == "Toronto · Average Rent ($) · 2 Bedroom"
    assert [(p["period"], p["value"]) for p in two_bed["points"]] == [
        ("2019-10-01", 1563.0),
        ("2025-10-01", 2045.0),
    ]
    assert total["points"][0] == {"period": "2019-10-01", "value": None, "status": "**"}
    assert out["sources"][0]["source"] == "cmhc"


def test_cmhc_cross_tabs_and_french_months():
    cross = {
        **CMHC,
        "row_field": "21",
        "rows": [{**CMHC["rows"][0], "period": "Ontario"}],
    }
    assert results.collect([("cmhc_get_table_data", cross)])["data"] == []
    french = {**CMHC, "rows": [{**CMHC["rows"][0], "period": "2025 octobre"}]}
    points = results.collect([("cmhc_get_table_data", french)])["data"][0]["points"]
    assert points[0]["period"] == "2025-10-01"


# wds_get_data_from_vectors([41690973], latest_n=3, transform="yoy_pct_change"),
# trimmed: the CPI, all-items, Canada (shape of TransformedSeries in
# src/maplestats_mcp/shared/transform.py; the server fetches 15 months so the
# year-earlier level is there, and returns the 3 asked for).
WDS_YOY = {
    "series": [
        {
            "product_id": 18100004,
            "coordinate": "2.2.0.0.0.0.0.0.0.0",
            "vector_id": 41690973,
            "context": {
                "table_id": "18-10-0004-01",
                "table_title": "Consumer Price Index, monthly, not seasonally adjusted",
                "table_url": "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1810000401",
                "series_title": "Canada;All-items",
                "unit": "2002=100",
                "scale": "units",
                "frequency": "Monthly",
                "geography": "Canada",
                "notes": ["Not seasonally adjusted."],
            },
            "observations": [
                {"ref_period": "2026-07-01", "value": 169.9, "status": "normal"},
                {"ref_period": "2026-08-01", "value": 169.8, "status": "normal"},
                {
                    "ref_period": "2026-09-01",
                    "value": 170.0,
                    "status": "normal",
                    "release_time": "2026-10-19T12:30:00Z",
                },
            ],
            "transformed": {
                "requested_transform": "yoy_pct_change",
                "transform": "yoy_pct_change",
                "frequency": "monthly",
                "periods_per_year": 12,
                "source_periods_per_year": 12,
                "aggregation": None,
                "window": None,
                "formula": (
                    "Computed by MapleStats: yoy_pct_change = 100 * (x_t / x_{t-12} - 1), "
                    "t in months (the same period a year earlier, matched by date)"
                ),
                "unit": "percent",
                "notes": [],
                "points": [
                    {
                        "period": "2026-07",
                        "ref_date": "2026-07-01",
                        "level": 169.9,
                        "value": 3.0321406913,
                    },
                    {
                        "period": "2026-08",
                        "ref_date": "2026-08-01",
                        "level": 169.8,
                        "value": 2.7848664649,
                    },
                    {
                        "period": "2026-09",
                        "ref_date": "2026-09-01",
                        "level": 170.0,
                        "value": 3.0927835052,
                    },
                ],
            },
        }
    ],
    "failed": [],
    "provenance": {
        "source": "statcan-wds",
        "url": "https://www150.statcan.gc.ca/t1/wds/rest/getDataFromVectorsAndLatestNPeriods",
        "coverage": "Computed by MapleStats from the published values (see each "
        "series' transformed.formula); 15 periods was fetched so the lag reaches "
        "back far enough, and the 3 requested are returned.",
    },
}


def test_percent_change_is_charted_in_its_own_unit_before_the_levels():
    yoy, levels = results.collect([("wds_get_data_from_vectors", WDS_YOY)])["data"]
    assert yoy["title"] == "Canada · All-items (% change from a year earlier)"
    assert yoy["unit"] == "percent" and yoy["scale"] is None
    assert yoy["vector_id"] == "v41690973"
    assert yoy["table_id"] == "18-10-0004-01"
    assert [(p["period"], round(p["value"], 1)) for p in yoy["points"]] == [
        ("2026-07-01", 3.0),
        ("2026-08-01", 2.8),
        ("2026-09-01", 3.1),
    ]
    assert yoy["notes"][0].startswith("Computed by MapleStats: yoy_pct_change")
    assert "Not seasonally adjusted." in yoy["notes"]
    # The published index stays, as a second series in its own unit.
    assert levels["unit"] == "2002=100"
    assert [p["value"] for p in levels["points"]] == [169.9, 169.8, 170.0]
    assert "companion" not in levels and "transform" not in levels


def test_percent_change_of_a_rate_from_sdmx_is_in_points():
    sdmx = {
        "dataflow_id": "DF_14100287",
        "series": [
            {
                "series_key": {"Geography": "1"},
                "vector_id": 2062815,
                "context": {
                    "unit": "Percentage",
                    "series_title": "Canada;Unemployment rate",
                },
                "observations": [
                    {"period": "2026-08", "value": 6.4},
                    {"period": "2026-09", "value": 6.5},
                ],
                "transformed": {
                    "requested_transform": "pct_change",
                    "transform": "diff",
                    "frequency": "monthly",
                    "formula": "Computed by MapleStats: diff = x_t - x_{t-1}, t in months",
                    "unit": "percentage points",
                    "notes": ["The series is a percentage or rate: change in points."],
                    "points": [
                        {
                            "period": "2026-08",
                            "ref_date": "2026-08-01",
                            "level": 6.4,
                            "value": -0.1,
                        },
                        {
                            "period": "2026-09",
                            "ref_date": "2026-09-01",
                            "level": 6.5,
                            "value": 0.1,
                        },
                    ],
                },
            }
        ],
        "provenance": {"source": "statcan-sdmx", "url": "https://x/sdmx"},
    }
    diff, level = results.collect([("sdmx_get_data", sdmx)])["data"]
    assert diff["unit"] == "percentage points"
    assert diff["title"].endswith("(change from previous period)")
    assert diff["notes"][:2] == [
        "Computed by MapleStats: diff = x_t - x_{t-1}, t in months",
        "The series is a percentage or rate: change in points.",
    ]
    assert [p["value"] for p in diff["points"]] == [-0.1, 0.1]
    assert level["unit"] == "Percentage"


def _yoy_series(vector):
    item = json.loads(json.dumps(WDS_YOY["series"][0]))
    item["vector_id"] = vector
    return item


def test_levels_give_way_to_computed_series_under_max_series():
    some = {**WDS_YOY, "series": [_yoy_series(v) for v in range(1, 6)]}
    out = results.collect([("wds_get_data_from_vectors", some)])
    data = [s for s in out["data"] if not s.get("table_only")]
    assert len(data) == results.MAX_SERIES
    computed = [s for s in data if s["unit"] == "percent"]
    assert len(computed) == 5  # every computed series, and levels while room is left
    many = {**WDS_YOY, "series": [_yoy_series(v) for v in range(1, 9)]}
    out = results.collect([("wds_get_data_from_vectors", many)])
    data = [s for s in out["data"] if not s.get("table_only")]
    assert len(data) == results.MAX_SERIES
    assert all(s["unit"] == "percent" for s in data)


def test_a_transform_without_values_keeps_the_levels_only():
    item = _yoy_series(41690973)
    for point in item["transformed"]["points"]:
        point["value"] = None
    (series,) = results.collect([("w", {**WDS_YOY, "series": [item]})])["data"]
    assert series["unit"] == "2002=100"


def test_bank_of_canada_transformed_series_are_charted():
    valet = {
        "series": {"V41690973": {"label": "CPI", "unit": "Index"}},
        "observations": [{"ref_date": "2026-09-01", "values": {"V41690973": 170.0}}],
        "transformed": {
            "V41690973": {
                "transform": "yoy_pct_change",
                "formula": "Computed by MapleStats: yoy_pct_change = ...",
                "unit": "percent",
                "points": [
                    {"period": "2026-09", "ref_date": "2026-09-01", "value": 3.09}
                ],
            }
        },
        "provenance": {"source": "boc", "url": "https://www.bankofcanada.ca/valet/x"},
    }
    yoy, level = results.collect([("boc_get_observations", valet)])["data"]
    assert yoy["unit"] == "percent" and yoy["points"][0]["value"] == 3.09
    assert level["unit"] == "Index"


def test_brief_results_with_csv_rows_are_charted():
    """The server's default (brief) result: rows as CSV, release only in the citation."""
    brief = {
        "series": [
            {
                "vector_id": 2062815,
                "context": {
                    "citation": "Statistics Canada. Table 14-10-0287-01, Labour force "
                    "characteristics. Vector v2062815. Released 2026-11-06.",
                    "table_id": "14-10-0287-01",
                    "series_title": "Canada;Unemployment rate",
                    "unit": "Percent",
                },
                "observations": {
                    "format": "csv",
                    "rows": 6,
                    "csv": "ref_period,value,status\n"
                    + "".join(f"2026-0{m}-01,6.{m},\n" for m in range(1, 6))
                    + "2026-06-01,,use with caution\n",
                },
            }
        ],
        "provenance": {
            "source": "statcan-wds",
            "url": "https://www150.statcan.gc.ca/x",
        },
    }
    raw = json.dumps(brief)
    (series,) = results.collect([("wds_get_data_from_vectors", raw)])["data"]
    assert [p["value"] for p in series["points"]] == [6.1, 6.2, 6.3, 6.4, 6.5, None]
    assert series["points"][-1]["status"] == "use with caution"
    assert series["release"] == "2026-11-06"


def test_brief_valet_rows_nest_their_values_again():
    rows = "ref_date,values.FXUSDCAD\n" + "".join(
        f"2026-10-{d:02d},1.3{d}\n" for d in range(1, 8)
    )
    brief = {
        "series": {"FXUSDCAD": {"label": "USD/CAD"}},
        "observations": {
            "format": "csv",
            "rows": 7,
            "columns": [["ref_date"], ["values", "FXUSDCAD"]],
            "csv": rows,
        },
        "provenance": {"source": "boc", "url": "https://www.bankofcanada.ca/valet/x"},
    }
    (series,) = results.collect([("boc_get_observations", brief)])["data"]
    assert len(series["points"]) == 7 and series["points"][0]["value"] == 1.31


# wds_query_table for table 17-10-0009-01, trimmed: a short result is a list of
# lists next to `columns`, a longer (brief) one a CSV block.
QUERY_TABLE = {
    "sql": "SELECT geography, ref_period, value FROM obs",
    "columns": ["geography", "ref_period", "value"],
    "column_types": ["VARCHAR", "DATE", "DOUBLE"],
    "rows": [
        ["Alberta", "2025-07-01", 5000000.0],
        ["Alberta", "2026-07-01", 5101050.0],
        ["British Columbia", "2025-07-01", 5600000.0],
        ["British Columbia", "2026-07-01", 5710598.0],
    ],
    "row_count": 4,
    "truncated": False,
    "product_id": 17100009,
    "table_id": "17-10-0009-01",
    "table_title": "Population estimates, quarterly",
    "citation": "Statistics Canada, Table 17-10-0009-01. Released 2026-09-23.",
    "dimension_columns": {"Geography": "geography"},
    "warnings": ["Values are preliminary."],
    "provenance": {
        "source": "statcan",
        "url": "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1710000901",
    },
}


def test_query_table_periods_become_one_series_per_place():
    out = results.collect([("wds_query_table", QUERY_TABLE)])
    alberta, bc = out["data"]
    assert alberta["title"] == "Alberta"
    assert alberta["table_id"] == "17-10-0009-01"
    assert alberta["release"] == "2026-09-23"
    assert [(p["period"], p["value"]) for p in bc["points"]] == [
        ("2025-07-01", 5600000.0),
        ("2026-07-01", 5710598.0),
    ]
    assert out["sources"][0]["source"] == "statcan"


def test_query_table_brief_csv_block_is_charted_too():
    brief = {
        **QUERY_TABLE,
        "rows": {
            "format": "csv",
            "rows": 4,
            "csv": "geography,ref_period,value\n"
            "Alberta,2025-07-01,5000000\nAlberta,2026-07-01,5101050\n"
            "British Columbia,2025-07-01,5600000\nBritish Columbia,2026-07-01,5710598\n",
        },
    }
    titles = [s["title"] for s in results.collect([("wds_query_table", brief)])["data"]]
    assert titles == ["Alberta", "British Columbia"]


def test_query_table_without_periods_is_left_to_the_other_tabs():
    ranking = {
        **QUERY_TABLE,
        "columns": ["geography", "value"],
        "rows": [["Alberta", 5101050.0], ["British Columbia", 5710598.0]],
    }
    assert results.collect([("wds_query_table", ranking)])["data"] == []


# ---- Figure check ----

CPI_SERIES = [
    {
        "title": "CPI",
        "scale": None,
        "points": [
            {"period": "2024-11", "value": 160.1},
            {"period": "2025-11", "value": 164.0},
            {"period": "2026-11", "value": 167.9},
        ],
    },
    {
        "title": "Population",
        "scale": "thousands",
        "points": [{"period": "2025", "value": 41500.0}],
    },
]


def _statuses(answer, lang="en"):
    return {
        f["text"]: f["status"] for f in results.check_figures(answer, CPI_SERIES, lang)
    }


def test_a_returned_value_is_found_with_its_series_and_period():
    figures = results.check_figures("The index reached 167.9.", CPI_SERIES)
    assert figures == [{"text": "167.9", "status": "match", "detail": "CPI, 2026-11"}]


def test_a_scaled_value_is_found_through_its_word():
    assert _statuses("Population is 41.5 million.") == {"41.5 million": "match"}


def test_a_change_between_two_values_is_computed_with_its_formula():
    figures = results.check_figures("Prices rose 2.4% in a year.", CPI_SERIES)
    assert figures[0]["status"] == "computed"
    # Two year-on-year changes round to 2.4; either formula is a valid derivation.
    assert "x 100" in figures[0]["detail"] and "2025-11" in figures[0]["detail"]


def test_a_figure_no_calculation_reaches_is_not_found():
    assert _statuses("Prices rose 4.8%.") == {"4.8%": "not_found"}


def test_table_numbers_vectors_periods_years_and_small_counts_are_not_figures():
    answer = "Table 18-10-0004-01, v41690973, 2026-11, in 2025, across 7 provinces."
    assert results.check_figures(answer, CPI_SERIES) == []


def test_an_integer_is_found_or_not_found_never_computed():
    statuses = _statuses("About 99 jobs and a 5% rise.")
    assert statuses["99"] == "not_found"
    assert statuses["5%"] == "not_found"


def test_french_notation_is_read():
    statuses = _statuses(
        "L'inflation est de 2,4 % et la population de 41,5 millions.", "fr"
    )
    assert statuses == {"2,4 %": "computed", "41,5 millions": "match"}


def test_no_series_means_nothing_to_check():
    assert results.check_figures("Unemployment is 6.5%.", []) == []


def _monthly(n, title="CPI", unit="2002=100", start=130.0):
    rng = random.Random(42)
    points, value = [], start
    for i in range(n):
        value += 0.25 + rng.uniform(-0.4, 0.4)
        period = f"{2016 + i // 12}-{i % 12 + 1:02d}-01"
        points.append({"period": period, "value": round(value, 1)})
    return {"title": title, "unit": unit, "scale": None, "points": points}


@pytest.mark.parametrize("months", [13, 25, 60, 120])
def test_wrong_percentages_on_a_long_series_are_not_found(months):
    """Every pair of 60 months was tried until 2026-12-26: 90 wrong figures of 90 were
    marked computed, with a formula."""
    data = [_monthly(months)]
    stated = [f"{n / 10}%" for n in range(1, 100) if n % 10]
    computed = [
        text
        for text in stated
        if results.check_figures(f"Prices rose {text}.", data)[0]["status"]
        == "computed"
    ]
    assert len(computed) <= 3  # month over month, year over year, since the first


def test_the_usual_comparisons_and_the_named_periods_are_computed():
    data = [_monthly(60)]
    values = {p["period"][:7]: p["value"] for p in data[0]["points"]}

    def change(later, earlier):
        return f"{(values[later] / values[earlier] - 1) * 100:.2f}"

    for later, earlier, words in (
        ("2020-12", "2020-11", "Prices moved {}% in the month."),
        ("2020-12", "2019-12", "Prices rose {}% over the year."),
        ("2020-12", "2016-01", "Prices rose {}% since the first month."),
        ("2019-11", "2017-08", "From August 2017 to November 2019 they rose {}%."),
        ("2019-11", "2019-03", "Between March and November 2019 they rose {}%."),
        ("2019-11", "2017-08", "D'août 2017 à novembre 2019, la hausse est de {}%."),
        ("2019-07", "2018-07", "In Q3 2019 the annual rate was {}%."),
    ):
        answer = words.format(change(later, earlier))
        (figure,) = results.check_figures(answer, data)
        assert figure["status"] == "computed", answer
        assert f"{later}-01 vs {earlier}-01" in figure["detail"]
    # The same change is not in the data for an answer that names neither period.
    assert (
        results.check_figures(f"They rose {change('2019-11', '2017-08')}%.", data)[0][
            "status"
        ]
        == "not_found"
    )


def test_the_operation_matches_the_unit():
    data = [
        {
            "title": "Index",
            "unit": "2002=100",
            "points": [
                {"period": "2025", "value": 160.0},
                {"period": "2026", "value": 164.5},
            ],
        }
    ]
    assert results.check_figures("It rose 4.5 points.", data)[0]["status"] == "computed"
    assert results.check_figures("It rose 4.5%.", data)[0]["status"] == "not_found"
    assert (
        results.check_figures("It rose 4.5 percent.", data)[0]["status"] == "not_found"
    )
    assert results.check_figures("It rose 2.8%.", data)[0]["status"] == "computed"
    data[0]["unit"] = "Percent"  # the gap between two rates is often written with a %
    assert results.check_figures("It rose 4.5%.", data)[0]["status"] == "computed"


JOBS = [
    {
        "title": "Employment",
        "unit": "Persons",
        "scale": "thousands",
        "points": [
            {"period": "2026-10-01", "value": 21012.3},
            {"period": "2026-11-01", "value": 21046.1},
        ],
    }
]


@pytest.mark.parametrize(
    ("answer", "lang", "status"),
    [
        ("Employment rose by 33,800 in November 2026.", "en", "computed"),
        ("Employment rose by 33.8 thousand.", "en", "computed"),
        ("L'emploi a augmenté de 33 800 en novembre 2026.", "fr", "computed"),
        ("L'emploi a augmenté de 33,8 mille.", "fr", "computed"),
        ("Employment rose by 34 thousand.", "en", "computed"),
        ("Employment rose by 35 thousand.", "en", "not_found"),
        ("Employment was 21,046,100.", "en", "match"),
        ("Employment rose by 35,100.", "en", "not_found"),
        ("Employment rose by 33,900.", "en", "not_found"),
        ("Employment rose by 34.8 thousand.", "en", "not_found"),
        ("Employment rose by 33,800%.", "en", "not_found"),
        ("Employment rose by 34.", "en", "not_found"),
    ],
)
def test_a_change_in_a_count_published_in_thousands_is_computed(answer, lang, status):
    figure = results.check_figures(answer, JOBS, lang)[0]
    assert figure["status"] == status
    if status == "computed":
        assert figure["detail"] == (
            "(21046.1 - 21012.3) x 1000 (2026-11-01 vs 2026-10-01)"
        )


def test_a_gap_between_two_rates_is_not_a_count():
    data = [{**JOBS[0], "unit": "Percent"}]
    figures = results.check_figures("It rose by 33,800.", data)
    assert figures[0]["status"] == "not_found"


@pytest.mark.parametrize(
    ("answer", "lang", "figures"),
    [
        (
            (
                "Released December 11, 2026 ([table](https://www150.statcan.gc.ca/t1/tbl1/"
                "en/tv.action?pid=1410028701)): the index (2002=100) reached 167.9."
            ),
            "en",
            ["167.9"],
        ),
        ("Released on December 11. The index was 167.9.", "en", ["167.9"]),
        ("Released 11 December 2026: 167.9.", "en", ["167.9"]),
        (
            (
                "Publié le 15 décembre 2026 ([tableau](https://www150.statcan.gc.ca/t1/tbl1/"
                "fr/tv.action?pid=1410028701)) : l'indice (2002=100) était de 167,9."
            ),
            "fr",
            ["167,9"],
        ),
        # A figure beside a month is still a figure.
        ("In November 33,800 people found work.", "en", ["33,800"]),
        ("In November 12% were out of work.", "en", ["12%"]),
        ("In December 11 provinces and territories saw it rise.", "en", ["11"]),
        ("It reached 167.9 December 2026.", "en", ["167.9"]),
        ("In 2026, 100 people were asked.", "en", ["100"]),
        ("The price index (201612=100) was 167.9.", "en", ["167.9"]),
    ],
)
def test_dates_links_and_index_bases_are_not_figures(answer, lang, figures):
    checked = results.check_figures(answer, CPI_SERIES, lang)
    assert [f["text"] for f in checked] == figures


def test_the_check_tries_a_few_pairs_of_long_series():
    data = [_monthly(120, f"Place {i}") for i in range(8)]
    # 14,280 ordered pairs per series were tried and written out until 2026-12-26.
    assert len(results._pairs(data, "Prices rose 77.7%.")) < 100


def test_french_scales_are_read():
    """The server writes the scale in the language of the call: milliers, unités."""
    item = {
        "vector_id": 2062811,
        "context": {"unit": "Personnes en milliers", "scale": "milliers"},
        "observations": [
            {"ref_period": "2026-11-01", "value": 21124.0, "scale_multiplier": 1000}
        ],
    }
    answer = "L'emploi était de 21,1 millions (21 124 000) en novembre 2026."
    brief = json.loads(json.dumps(item))
    del brief["observations"][0]["scale_multiplier"]  # a brief result has the word only
    for shape in (item, brief):
        payload = {"series": [shape], "provenance": {"source": "s", "url": "u"}}
        data = results.collect([("wds_get_data_from_vectors", payload)])["returned"]
        figures = results.check_figures(answer, data, "fr")
        assert [f["status"] for f in figures] == ["match", "match"]
    item["context"]["scale"] = "unités"
    payload = {"series": [item], "provenance": {"source": "s", "url": "u"}}
    (series,) = results.collect([("wds_get_data_from_vectors", payload)])["data"]
    assert series["scale"] is None


def _provinces(count, points=1):
    return {
        "series": [
            {
                "vector_id": 100 + i,
                "context": {"series_title": f"Place {i}", "unit": "Percent"},
                "observations": [
                    {"ref_period": f"{1500 + p}", "value": 20.1 + i}
                    for p in range(points)
                ],
            }
            for i in range(count)
        ],
        "provenance": {"source": "statcan-wds", "url": "https://example.test"},
    }


def test_series_past_the_chart_stay_in_the_table_and_the_check():
    out = results.collect([("wds_get_data_from_vectors", _provinces(10))])
    drawn = [s["title"] for s in out["data"] if not s.get("table_only")]
    assert drawn == [f"Place {i}" for i in range(2, 10)]
    assert [s["title"] for s in out["data"][8:]] == ["Place 0", "Place 1"]
    assert out["series_total"] == len(out["returned"]) == 10
    figures = results.check_figures("The rate was 20.1%.", out["returned"])
    assert figures[0]["status"] == "match"


def test_the_table_holds_no_more_points_than_a_full_chart():
    payload = _provinces(12, points=results.MAX_POINTS)
    out = results.collect([("wds_get_data_from_vectors", payload)])
    assert len(out["data"]) == results.MAX_SERIES
    assert out["series_total"] == 12  # the page says that four are missing
