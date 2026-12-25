"""Record the case-study calls the website shows (site/_data/cases/*.json).

Each case is one or more real calls made through the server's own
call_tool, with the response and the R, Python, Stata and Julia scripts
reproduce_code writes for the first call. The website build reads these
files and never calls an upstream itself, so every chart is dated and
stays as recorded until this script is run again.

A key and its French twin (<key>_fr, the same call with lang="fr") are
always captured together, so both pages show data from the same day.

The PUMF case downloads the 2021 Census individuals file (about 170 MB) on
its first call, so it takes a few minutes.

Usage:
    uv run python scripts/capture_cases.py            # every case
    uv run python scripts/capture_cases.py boc ircc   # some cases
"""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastmcp import Client

from maplestats_mcp.modules.reproduce import client as reproduce
from maplestats_mcp.server import mcp

OUT = Path(__file__).resolve().parent.parent / "site" / "_data" / "cases"

CENSUS_2021_PUMF = (
    "https://www150.statcan.gc.ca/n1/pub/98m0001x/2023001/cen21_ind_98m0001x_part_rec21.zip"
)

# The patent case counts one filing year per call, from 2005 to the year
# before the capture; build_site.py leaves out the years the bulk release
# cannot hold in full yet (see patents_context there).
PATENT_YEARS = range(2005, datetime.now(UTC).year)

CASES: dict[str, list[dict[str, Any]]] = {
    # Statisticians: a weighted share from Census microdata, with standard
    # errors from the file's 16 replicate weights. Ages 25 to 64; only valid
    # education codes, so "not available" and "not applicable" are not counted.
    "pumf": [
        {
            "name": "statcan_pumf_tabulate",
            "arguments": {
                "url": CENSUS_2021_PUMF,
                "rows": ["PR", "HDGREE"],
                "statistic": "share",
                "filters": {
                    "AGEGRP": [str(code) for code in range(9, 17)],
                    "HDGREE": [str(code) for code in range(1, 14)],
                },
            },
        },
    ],
    # Demographers: new permanent residents by intended destination.
    "ircc": [
        {
            "name": "ircc_monthly_query",
            "arguments": {
                "table_id": "ODP-PR-PT_CMA",
                "filters": {"census_metropolitan_area": city},
                "period": "year",
                "year_from": 2015,
            },
        }
        for city in ("Edmonton", "Calgary")
    ],
    # The same two calls in French: IRCC's table labels and the provenance
    # come back in French (a <key>_fr capture replaces <key> on the French page).
    "ircc_fr": [
        {
            "name": "ircc_monthly_query",
            "arguments": {
                "table_id": "ODP-PR-PT_CMA",
                "filters": {"census_metropolitan_area": city},
                "period": "year",
                "year_from": 2015,
                "lang": "fr",
            },
        }
        for city in ("Edmonton", "Calgary")
    ],
    # Urban planners: housing starts by dwelling type, Canada, every month
    # since 1990 (CMHC table 5.6.1, centres of 10,000 people or more). The
    # second call counts CMHC's data categories for the verse.
    "housing": [
        {
            "name": "cmhc_get_table_data",
            "arguments": {
                "category_level_1": "New Housing Construction",
                "category_level_2": "Starts (Actual)",
                "column_field": "1",
                "row_field": "TIMESERIES",
            },
        },
        {"name": "cmhc_list_categories", "arguments": {}},
    ],
    # No housing_fr twin on purpose: in French CMHC resolves this series to a
    # different table (5.7.1, urban and rural areas combined) than the English
    # 5.6.1 (centres of 10,000 people or more), so a French capture would show
    # other numbers under the same chart.
    # Microeconomists: the low-income rate (LIM-AT) by immigrant generation,
    # from the same Census microdata with replicate-weight standard errors.
    # Only valid codes, so "not available" is not counted as either outcome.
    "micro": [
        {
            "name": "statcan_pumf_tabulate",
            "arguments": {
                "url": CENSUS_2021_PUMF,
                "rows": ["GENSTAT", "LOLIMA"],
                "statistic": "share",
                "filters": {"GENSTAT": ["1", "2", "3", "4"], "LOLIMA": ["1", "2"]},
            },
        },
    ],
    # Marketers: every card listed for Alberta in FCAC's Credit Card
    # Comparison Tool (in Canadian dollars; student and secured cards are
    # separate searches there), with its annual fee, purchase rate and rewards.
    "cards": [
        {
            "name": "fcac_search_credit_cards",
            "arguments": {"province": "AB", "limit": 100},
        },
    ],
    # The same call in French: FCAC names its cards in French too, and the
    # French page shows those names (a <key>_fr capture replaces <key> there).
    "cards_fr": [
        {
            "name": "fcac_search_credit_cards",
            "arguments": {"province": "AB", "limit": 100, "lang": "fr"},
        },
    ],
    # The Statistics Canada page (site/statcan.html): the Consumer Price
    # Index, all-items, not seasonally adjusted (table 18-10-0004, vector
    # 41690973), with the scripts reproduce_code writes for it.
    "macro": [
        {
            "name": "wds_get_data_from_vectors",
            "arguments": {"vector_ids": [41690973], "latest_n": 84},
        },
    ],
    # Macroeconomists: the yield curve, the gap between the 10-year and
    # 2-year Government of Canada benchmark bond yields, every business day
    # since 2001 (Bank of Canada Valet).
    "curve": [
        {
            "name": "boc_get_observations",
            "arguments": {
                "series_names": ["BD.CDN.2YR.DQ.YLD", "BD.CDN.10YR.DQ.YLD"],
                "start_date": "2001-01-01",
            },
        },
    ],
    # Scientists: Canadian patent applications in IPC class G06N (computing
    # based on biological models, which is where machine learning is
    # classed), by filing year. The first call counts every patent with a
    # filing date; the rest count G06N one year at a time.
    "patents": [
        {
            "name": "ised_ip_horizons_search_patents",
            "arguments": {"filed_from": "1800-01-01", "limit": 1},
        },
        *(
            {
                "name": "ised_ip_horizons_search_patents",
                "arguments": {
                    "ipc": "G06N",
                    "filed_from": f"{year}-01-01",
                    "filed_to": f"{year}-12-31",
                    "limit": 1,
                },
            }
            for year in PATENT_YEARS
        ),
    ],
    # Analysts: the Bank of Canada's target for the overnight rate.
    "boc": [
        {
            "name": "boc_get_observations",
            "arguments": {"series_names": ["V39079"], "start_date": "2015-01-01"},
        },
    ],
    # The same call in French: the Bank of Canada labels the series in French.
    "boc_fr": [
        {
            "name": "boc_get_observations",
            "arguments": {
                "series_names": ["V39079"],
                "start_date": "2015-01-01",
                "lang": "fr",
            },
        },
    ],
    # The Statistics Canada page walks one series from search to SDMX: find
    # the CPI table, read its dimensions, turn coordinate 2.2 (Canada,
    # all-items) into its vector, then ask SDMX for the same series. The
    # WDS data call itself is the macro case above.
    "statcan": [
        {"name": "wds_search_cubes", "arguments": {"query": "consumer price index", "limit": 5}},
        {"name": "wds_get_cube_metadata", "arguments": {"product_id": 18100004}},
        {
            "name": "wds_get_series_info",
            "arguments": {"product_id": 18100004, "coordinate": "2.2"},
        },
        {
            "name": "sdmx_get_vector_data",
            "arguments": {"vector_id": 41690973, "last_n_observations": 3},
        },
    ],
    # The Pulse page (site/pulse.html): a running read on the Canadian
    # economy. Refreshed before every website build (.github/workflows/pages.yml);
    # "compact" keeps each observation's date and value only, so the file stays
    # small enough to commit.
    "pulse": [
        # Monthly, seasonally adjusted unless noted: unemployment rate and
        # employment (14-10-0287), CPI all-items NSA (18-10-0004), CPI-median
        # and CPI-trim (18-10-0256, already year-over-year), monthly real GDP
        # (36-10-0434), housing starts SAAR (34-10-0158), average hourly wage
        # (14-10-0063, unadjusted, so compared year over year).
        {
            "name": "wds_get_data_from_vectors",
            "arguments": {
                "vector_ids": [
                    2062815,
                    2062811,
                    41690973,
                    108785714,
                ],
                "latest_n": 133,
            },
            "compact": True,
        },
        # Two calls: eight series this long overrun the server's response budget,
        # which then drops their oldest months.
        {
            "name": "wds_get_data_from_vectors",
            "arguments": {
                "vector_ids": [
                    108785715,
                    65201210,
                    52300157,
                    2132579,
                ],
                "latest_n": 133,
            },
            "compact": True,
        },
        # Quarterly real GDP and final domestic demand (36-10-0104).
        {
            "name": "wds_get_data_from_vectors",
            "arguments": {"vector_ids": [62305752, 62305753], "latest_n": 45},
            "compact": True,
        },
        {
            "name": "boc_get_observations",
            "arguments": {"series_names": ["V39079"], "start_date": "2015-01-01"},
            "compact": True,
        },
        # Daily markets since December of the year before last. In the first days of
        # January the latest yields are still last year's, and their change is
        # measured from the close of the year before that.
        {
            "name": "boc_get_observations",
            "arguments": {
                "series_names": [
                    "BD.CDN.2YR.DQ.YLD",
                    "BD.CDN.10YR.DQ.YLD",
                    "BD.CDN.LONG.DQ.YLD",
                    "BD.CDN.RRB.DQ.YLD",
                    "FXUSDCAD",
                ],
                "start_date": f"{datetime.now(UTC).year - 2}-12-01",
            },
            "compact": True,
        },
        {
            "name": "boc_get_observations",
            "arguments": {"series_names": ["M.BCPI"], "recent": 25},
            "compact": True,
        },
        # What comes next, in both languages (the titles come from StatCan).
        *(
            {
                "name": "statcan_daily_get_release_calendar",
                "arguments": {
                    "kind": "key_indicators",
                    "upcoming_only": True,
                    "limit": 8,
                    "lang": lang,
                },
            }
            for lang in ("en", "fr")
        ),
    ],
    # The Pulse page's provinces (site/pulse.html#provinces): the same read,
    # by province. Vector ids by Canada then the ten provinces, east to west
    # (PROVINCIAL_VECTORS in build_site.py holds the same lists, by indicator).
    # One call per indicator so each answer fits the server's response budget.
    "pulse_provincial": [
        # Labour Force Survey, seasonally adjusted (14-10-0287): unemployment
        # rate, then employment.
        {
            "name": "wds_get_data_from_vectors",
            "arguments": {
                "vector_ids": [
                    2062815,
                    2063004,
                    2063193,
                    2063382,
                    2063571,
                    2063760,
                    2063949,
                    2064138,
                    2064327,
                    2064516,
                    2064705,
                ],
                "latest_n": 37,
            },
            "compact": True,
        },
        {
            "name": "wds_get_data_from_vectors",
            "arguments": {
                "vector_ids": [
                    2062811,
                    2063000,
                    2063189,
                    2063378,
                    2063567,
                    2063756,
                    2063945,
                    2064134,
                    2064323,
                    2064512,
                    2064701,
                ],
                "latest_n": 37,
            },
            "compact": True,
        },
        # CPI all-items, not seasonally adjusted (18-10-0004).
        {
            "name": "wds_get_data_from_vectors",
            "arguments": {
                "vector_ids": [
                    41690973,
                    41691244,
                    41691379,
                    41691513,
                    41691648,
                    41691783,
                    41691919,
                    41692055,
                    41692191,
                    41692327,
                    41692462,
                ],
                "latest_n": 49,
            },
            "compact": True,
        },
        # Housing starts, all areas, seasonally adjusted at annual rates (34-10-0158).
        {
            "name": "wds_get_data_from_vectors",
            "arguments": {
                "vector_ids": [
                    52300157,
                    52300159,
                    52300160,
                    52300161,
                    52300162,
                    52300163,
                    52300164,
                    52300166,
                    52300167,
                    52300168,
                    52300169,
                ],
                "latest_n": 37,
            },
            "compact": True,
        },
        # Population estimates, quarterly (17-10-0009).
        {
            "name": "wds_get_data_from_vectors",
            "arguments": {
                "vector_ids": [1, 2, 8, 9, 10, 11, 12, 13, 14, 15, 3],
                "latest_n": 21,
            },
            "compact": True,
        },
        # Average hourly wage rate, all employees, unadjusted (14-10-0063).
        {
            "name": "wds_get_data_from_vectors",
            "arguments": {
                "vector_ids": [
                    2132579,
                    2135999,
                    2139419,
                    2142839,
                    2146259,
                    2149679,
                    2153099,
                    2156519,
                    2159939,
                    2163359,
                    2166779,
                ],
                "latest_n": 49,
            },
            "compact": True,
        },
    ],
    # The Pulse page's territories (site/pulse.html#territories). Statistics
    # Canada publishes them differently from the provinces, so these are other
    # series: Yukon, the Northwest Territories, then Nunavut (TERRITORIAL_VECTORS
    # in build_site.py holds the same lists).
    "pulse_territorial": [
        # Labour Force Survey, three-month moving average, seasonally adjusted
        # (14-10-0292): unemployment rate, then employment.
        {
            "name": "wds_get_data_from_vectors",
            "arguments": {"vector_ids": [46438777, 46438879, 99443852], "latest_n": 37},
            "compact": True,
        },
        {
            "name": "wds_get_data_from_vectors",
            "arguments": {"vector_ids": [46438735, 46438837, 99443822], "latest_n": 37},
            "compact": True,
        },
        # CPI all-items for the three capitals: Whitehorse, Yellowknife and
        # Iqaluit (18-10-0004).
        {
            "name": "wds_get_data_from_vectors",
            "arguments": {"vector_ids": [41692598, 41692722, 41713432], "latest_n": 49},
            "compact": True,
        },
        # Average weekly earnings, all employees, seasonally adjusted (14-10-0223,
        # Survey of Employment, Payrolls and Hours), with Canada first.
        {
            "name": "wds_get_data_from_vectors",
            "arguments": {"vector_ids": [79311153, 79311439, 79311465, 79311491], "latest_n": 49},
            "compact": True,
        },
        # Population estimates, quarterly (17-10-0009).
        {
            "name": "wds_get_data_from_vectors",
            "arguments": {"vector_ids": [4, 6, 7], "latest_n": 21},
            "compact": True,
        },
    ],
    # The household inflation page (site/inflation.html): one estimate per kind of
    # household, with the months since January 2023, the survey year.
    "inflation": [
        *(
            {
                "name": "cpi_personal_index",
                "arguments": {"household": household, "trend_months": 60},
            }
            for household in ("renter", "owner_with_mortgage", "owner_without_mortgage", "all")
        ),
        # The French page's sources and notes.
        {"name": "cpi_personal_index", "arguments": {"household": "all", "lang": "fr"}},
    ],
    # The Payroll page (site/payroll.html): British Columbia's public service
    # pay, FYE2007 to the latest year, with Alberta and Ontario beside it, all
    # through the salary_ tools. Names are
    # never asked for (include_names=False on every search). The calls that
    # depend on these answers, one pair per fiscal year, are PAYROLL_FOLLOW_UPS.
    "payroll": [
        {"name": "salary_summarize", "arguments": {"jurisdiction": "bc"}},
        {
            "name": "salary_summarize",
            "arguments": {"jurisdiction": "bc", "group_by": "fiscal_year_and_category"},
            "compact": True,
        },
        {
            "name": "salary_summarize",
            "arguments": {
                "jurisdiction": "bc",
                "group_by": "fiscal_year_and_salary_band",
                "band_width": 10000,
            },
            "compact": True,
        },
        # British Columbia CPI, all-items, monthly (18-10-0004): averaged over
        # each April-to-March fiscal year to raise the $75,000 bar with prices.
        {
            "name": "wds_get_data_from_vectors",
            "arguments": {"vector_ids": [41692462], "latest_n": 260},
            "compact": True,
        },
        # Alberta (calendar years, ministries) and Ontario (calendar years from
        # 2021, sectors): the same dashboard as British Columbia's, by year,
        # by ministry or sector, and by $10,000 salary band.
        *(
            call
            for province in ("ab", "on")
            for call in (
                {"name": "salary_summarize", "arguments": {"jurisdiction": province}},
                {
                    "name": "salary_summarize",
                    "arguments": {"jurisdiction": province, "group_by": "fiscal_year_and_sector"},
                    "compact": True,
                },
                {
                    "name": "salary_summarize",
                    "arguments": {
                        "jurisdiction": province,
                        "group_by": "fiscal_year_and_salary_band",
                        "band_width": 10000,
                    },
                    "compact": True,
                },
            )
        ),
        # Alberta and Ontario CPI, all-items, annual average (18-10-0005), for
        # their calendar years in dollars of the latest year.
        {
            "name": "wds_get_data_from_vectors",
            "arguments": {"vector_ids": [41694625, 41694217], "latest_n": 12},
            "compact": True,
        },
    ],
    # The home page's worked example: the last three days of the policy
    # rate, shown as its request, response and reproduce_code scripts.
    "policy_rate": [
        {
            "name": "boc_get_observations",
            "arguments": {"series_names": ["V39079"], "recent": 3},
        },
    ],
    # Wealth managers: who puts money into an RRSP. Statistics Canada table
    # 11-10-0044 (built from Canada Revenue Agency tax records): Canada, the
    # last three tax years, for contributors, dollars, the median and the
    # share of dollars by contributor age (members 27 to 32 of dimension 2).
    "rrsp": [
        {
            "name": "wds_get_data_from_cube_coord",
            "arguments": {"product_id": 11100044, "coordinate": f"1.{member}", "latest_n": 3},
        }
        for member in (4, 21, 22, 27, 28, 29, 30, 31, 32)
    ],
    # The home page's prompt card: four plain questions, four different
    # publishers. The credit-card answer is worked out from the "cards" case.
    "prompts": [
        # retail price of ground beef, per kilogram, Canada (coordinate 11.4)
        {
            "name": "wds_get_data_from_cube_coord",
            "arguments": {"product_id": 18100245, "coordinate": "11.4", "latest_n": 3},
        },
        {"name": "ircc_get_latest_express_entry_round", "arguments": {}},
        {"name": "pbo_get_publication", "arguments": {"publication_id": "RP-2627-011-S"}},
    ],
    # The City of Toronto page (site/toronto.html): how many datasets the
    # portal lists, finding RentSafeTO, what its score columns mean (the
    # City's own notes), scores by ward, one neighbourhood beside the city,
    # and short-term rental registrations by ward. Toronto's data are in
    # English only, so there is no French twin.
    "toronto": [
        {"name": "ckan_search_datasets", "arguments": {"portal": "toronto", "rows": 1}},
        {
            "name": "ckan_search_datasets",
            "arguments": {"portal": "toronto", "query": "apartment building evaluation", "rows": 2},
        },
        {
            "name": "ckan_get_dataset_documents",
            "arguments": {
                "portal": "toronto",
                "dataset_id": "apartment-building-evaluation",
                "query": "score",
            },
        },
        {"name": "toronto_summarize_apartment_scores", "arguments": {"group_by": "ward"}},
        {
            "name": "toronto_get_neighbourhood_profile",
            "arguments": {"neighbourhood": "Regent Park", "topic": "core housing need"},
        },
        {"name": "toronto_summarize_short_term_rentals", "arguments": {"group_by": "ward"}},
    ],
    # The counts in the verse: how much each audience can reach.
    "counts": [
        # StatCan's public use microdata files listed on ODESI (Borealis). StatCan's own
        # Data catalogue has answered scripts with a captcha since November 2026.
        {
            "name": "borealis_odesi_search_datasets",
            "arguments": {"query": "", "collection": "pumfs", "limit": 1},
        },
        {"name": "ircc_monthly_list_tables", "arguments": {}},
        {"name": "wds_search_cubes", "arguments": {"lite": True}},
        {"name": "boc_search_series", "arguments": {}},
    ],
}


async def _call(client: Client, name: str, arguments: dict[str, Any]) -> Any:
    # Full results: call_tool answers brief by default, and the site reads the
    # full shape (provenance.queried_at, observations as a list of objects).
    result = await client.call_tool(
        "call_tool", {"name": name, "arguments": arguments, "detail": "full"}
    )
    data = result.structured_content or {}
    return data.get("result", data)


def _trim(name: str, arguments: dict[str, Any], response: Any) -> Any:
    """Keep what the page uses and the provenance; drop bulky lists it does not."""
    if name == "salary_search":
        # The rows (never with names); the summary call before it keeps the caveats.
        provenance = {
            k: response["provenance"][k] for k in ("source", "url", "queried_at", "as_of")
        }
        kept = ("fiscal_years", "total_matches", "include_names", "rows")
        return {**{k: response[k] for k in kept}, "provenance": provenance}
    if name in ("wds_search_cubes", "boc_search_series") and "query" not in arguments:
        return {"total_count": response["total_count"], "provenance": response["provenance"]}
    if name == "ircc_monthly_list_tables":
        return {
            "returned_count": response["returned_count"],
            "total_tables": response["total_tables"],
            "provenance": response["provenance"],
        }
    if name == "ckan_search_datasets" and not arguments.get("query"):
        return {"total_count": response["total_count"], "provenance": response["provenance"]}
    if name == "borealis_odesi_search_datasets":
        return {"total_matched": response["total_matched"], "provenance": response["provenance"]}
    if name == "cmhc_list_categories":
        return {"total_count": response["total_count"], "provenance": response["provenance"]}
    if name == "ised_ip_horizons_search_patents":
        # release_date is the bulk release the count comes from; the site
        # uses it to tell complete filing years from ones still filling in.
        keep = ("total_matched", "release_date", "provenance")
        return {k: response[k] for k in keep}
    if name == "statcan_pumf_list_files":
        return {"file_count": len(response["files"]), "provenance": response["provenance"]}
    if name == "wds_get_cube_metadata":
        # About 185 kB in full, mostly member names and footnote text: keep
        # each dimension's first members and counts.
        dimensions = [
            {
                **{k: v for k, v in dim.items() if k != "members"},
                "member_count": len(dim["members"]),
                "members": dim["members"][:5],
            }
            for dim in response["dimensions"]
        ]
        kept = {k: v for k, v in response.items() if k not in ("dimensions", "footnotes")}
        return {**kept, "footnote_count": len(response["footnotes"]), "dimensions": dimensions}
    if name == "ircc_get_latest_express_entry_round":
        rnd = {k: v for k, v in response["round"].items() if k != "crs_distribution"}
        return {**{k: v for k, v in response.items() if k != "round"}, "round": rnd}
    if name == "pbo_get_publication":
        # The fiscal outlook's summary table is all the page quotes. Found by its column:
        # it was Table 2 in June 2026 and Table 3 in October.
        tables = [t for t in response["tables"] if "Budgetary balance" in t["columns"]]
        return {**{k: v for k, v in response.items() if k != "tables"}, "tables": tables}
    return response


def _compact(name: str, response: Any) -> Any:
    """Observations as [date, value] pairs; the citation and labels kept."""
    if name == "wds_get_data_from_vectors":
        keep = ("citation", "table_id", "table_url", "series_title", "unit", "frequency")
        series = [
            {
                "vector_id": s["vector_id"],
                "context": {k: s["context"].get(k) for k in keep},
                "observations": [[o["ref_period"], o["value"]] for o in s["observations"]],
            }
            for s in response["series"]
        ]
        return {"series": series, "provenance": response["provenance"]}
    if name == "boc_get_observations":
        names = list(response["series"])
        points: dict[str, list[list[Any]]] = {n: [] for n in names}
        for obs in sorted(response["observations"], key=lambda o: o["ref_date"]):
            for n, value in obs["values"].items():
                if value is not None:
                    points[n].append([obs["ref_date"], value])
        series = {
            n: {"label": response["series"][n]["label"], "observations": points[n]} for n in names
        }
        return {"series": series, "provenance": response["provenance"]}
    if name == "salary_summarize":
        # Each group as one row; the first, uncompacted call keeps the caveats.
        keys = ("fiscal_year", "inferred_category", "category_label", "band_from", "sector")
        stats = ("count", "total", "median", "mean", "max")
        rows = [[g[k] for k in (*keys, *stats)] for g in response["groups"]]
        kept = ("group_by", "band_width", "fiscal_years", "total_count", "total_amount")
        provenance = {
            k: response["provenance"][k] for k in ("source", "url", "queried_at", "as_of")
        }
        return {
            **{k: response[k] for k in kept},
            "columns": [*keys, *stats],
            "rows": rows,
            "provenance": provenance,
        }
    raise ValueError(f"no compact form for {name}")


async def _microdata_products(client: Client, name: str, arguments: dict[str, Any]) -> Any:
    """Page through the Data catalogue and count distinct microdata products."""
    products: dict[str, str] = {}
    first: dict[str, Any] = {}
    page = 0
    while True:
        response = await _call(client, name, {**arguments, "page": page})
        first = first or response
        documents = response["documents"]
        for doc in documents:
            if "microd" in (doc.get("category") or "").lower() and doc.get("catalogue_number"):
                products[doc["catalogue_number"]] = doc["title"]
        if len(documents) < arguments["count"]:
            break
        page += 1
    return {"product_count": len(products), "pages": page + 1, "provenance": first["provenance"]}


async def _record(client: Client, call: dict[str, Any], with_scripts: bool) -> dict[str, Any]:
    name, arguments = call["name"], call["arguments"]
    if call.get("all_pages"):
        response = await _microdata_products(client, name, arguments)
    elif call.get("compact"):
        response = _compact(name, await _call(client, name, arguments))
    else:
        response = _trim(name, arguments, await _call(client, name, arguments))
    record: dict[str, Any] = {"name": name, "arguments": arguments, "response": response}
    if with_scripts:
        code = await reproduce.reproduce(name, arguments, "all")
        record["scripts"] = {s.language: s.code for s in code.scripts}
        record["script_notes"] = list(code.notes)
    return record


def _wants_scripts(key: str, n: int, call: dict[str, Any]) -> bool:
    """A case's first call has scripts."""
    return n == 0 and key not in ("counts", "inflation", "prompts", "toronto")


def _payroll_follow_ups(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The Payroll page's calls that depend on the first answers.

    For each B.C. fiscal year: how many people earned at least $75,000 of FYE2007
    money raised by British Columbia's CPI (that year's April-to-March average
    over FYE2007's), and the year's top salary with its title but no name; the
    same top salary for each Alberta and Ontario year. The
    latest year's search keeps its first page, which the page shows without
    JavaScript. Last, the latest year's totals by category in French, for the
    categories' French labels.
    """
    years = calls[0]["response"]["fiscal_years"]
    latest = max(years)
    others = {
        c["arguments"]["jurisdiction"]: c["response"]["fiscal_years"]
        for c in calls
        if c["name"] == "salary_summarize"
        and c["arguments"].get("jurisdiction") != "bc"
        and "group_by" not in c["arguments"]
    }
    cpi = next(
        c
        for c in calls
        if c["name"] == "wds_get_data_from_vectors" and 41692462 in c["arguments"]["vector_ids"]
    )
    monthly = {o[0][:7]: o[1] for o in cpi["response"]["series"][0]["observations"] if o[1]}

    def fiscal_cpi(year: int) -> float:
        months = [f"{year - 1}-{m:02d}" for m in range(4, 13)] + [
            f"{year}-{m:02d}" for m in range(1, 4)
        ]
        return sum(monthly[m] for m in months) / 12

    base = fiscal_cpi(min(years))
    follow: list[dict[str, Any]] = []
    for year in years:
        bar = round(75000 * fiscal_cpi(year) / base)
        follow.append(
            {
                "name": "salary_summarize",
                "arguments": {"jurisdiction": "bc", "fiscal_year": year, "min_amount": bar},
                "compact": True,
            }
        )
    for year in years:
        follow.append(
            {
                "name": "salary_search",
                "arguments": {
                    "jurisdiction": "bc",
                    "fiscal_year": year,
                    "limit": 25 if year == latest else 1,
                    "include_names": False,
                },
            }
        )
    # Each other province's top salary by year, its title and employer only;
    # the latest year keeps its first page, shown when the live search fails.
    for province, province_years in others.items():
        for year in province_years:
            follow.append(
                {
                    "name": "salary_search",
                    "arguments": {
                        "jurisdiction": province,
                        "fiscal_year": year,
                        "limit": 25 if year == max(province_years) else 1,
                        "include_names": False,
                    },
                }
            )
    # Ontario's $100,000 bar has not moved since 1996: how many people earned
    # at least $100,000 of 2021 raised by Ontario's CPI (annual average).
    annual = next(
        c
        for c in calls
        if c["name"] == "wds_get_data_from_vectors" and 41694217 in c["arguments"]["vector_ids"]
    )
    ontario = next(
        {o[0][:4]: o[1] for o in series["observations"]}
        for series in annual["response"]["series"]
        if series["vector_id"] == 41694217
    )
    on_years = others["on"]
    for year in on_years:
        if str(year) not in ontario:
            continue
        follow.append(
            {
                "name": "salary_summarize",
                "arguments": {
                    "jurisdiction": "on",
                    "fiscal_year": year,
                    "min_amount": round(100000 * ontario[str(year)] / ontario[str(min(on_years))]),
                },
                "compact": True,
            }
        )
    follow.append(
        {
            "name": "salary_summarize",
            "arguments": {
                "jurisdiction": "bc",
                "group_by": "inferred_category",
                "fiscal_year": latest,
                "lang": "fr",
            },
            "compact": True,
        }
    )
    return follow


# Cases with calls built from their own first answers.
FOLLOW_UPS = {"payroll": _payroll_follow_ups}


async def capture(key: str) -> Path:
    async with Client(mcp) as client:
        calls = [
            await _record(client, call, with_scripts=_wants_scripts(key, n, call))
            for n, call in enumerate(CASES[key])
        ]
        if key in FOLLOW_UPS:
            for call in FOLLOW_UPS[key](calls):
                calls.append(await _record(client, call, with_scripts=False))
    record = {"captured": datetime.now(UTC).date().isoformat(), "calls": calls}
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{key}.json"
    path.write_text(
        json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
    )
    return path


def with_twins(keys: list[str]) -> list[str]:
    """`keys` with each one's French twin (or English original), once each, in order."""
    out: list[str] = []
    for key in keys:
        base = key.removesuffix("_fr")
        for twin in (base, f"{base}_fr"):
            if twin in CASES and twin not in out:
                out.append(twin)
    return out


async def main(keys: list[str]) -> None:
    for key in with_twins(keys):
        print(f"captured {await capture(key)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("cases", nargs="*", choices=list(CASES), help="default: every case")
    args = parser.parse_args()
    asyncio.run(main(args.cases or list(CASES)))
