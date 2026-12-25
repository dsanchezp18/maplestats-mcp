"""Build the key for v4's hard test set (H-01 to H-25): data access, not headlines.

The fresh test set (N-01 to N-25, `build_key_v4_test.py`) asked mostly for headline
figures that The Daily, news sites and agency pages repeat. A web-search agent answered
it about as well as MapleStats (README, "A web-browsing agent with no MCP server"). These
25 questions were written and keyed on 2026-12-01, before any server or chat app was
asked them, to need the publisher's data rather than a page about it:

- cells below the level a release prints: an economic region, a census agglomeration, a
  city's CPI component, a NAICS industry's monthly GDP;
- a value as first published and as revised (StatCan's real-time vintage tables);
- a figure computed from two published cells, with its formula in the key;
- quality flags on one cell ("E", use with caution; "F", too unreliable to be published);
- documentation that lives only in metadata: a table's footnotes, a concordance, a
  portal's fields and resources, the World Bank's country metadata;
- refusals where a nearby figure exists but the one asked is not published;
- the release date of a minor release.

Every value is read here, with httpx, from the publisher's own API or page, never
through MapleStats:

- Statistics Canada: the Web Data Service and The Daily's release schedule (www150);
  the RDaaS classification API (api.statcan.gc.ca);
- Bank of Canada: Valet;
- CMHC: its survey methodology page; its average rents as StatCan publishes them
  (table 34-10-0133, source CMHC), as N-16 read its vacancy rates;
- Environment and Climate Change Canada: MSC GeoMet (hydrometric and daily climate);
- CKAN Action APIs: the Ontario Data Catalogue, open.canada.ca; Vancouver's Opendatasoft
  catalogue API;
- the BIS statistics API and the World Bank's metadata API.

www150 blocks this machine after heavy use (AGENTS.md), so the key is built in two parts
that can be rebuilt apart: `open` (everything else) and `statcan` (WDS and the release
schedule). Every request is sent alone, with a pause after it, and a 403 or 429 stops the
build instead of retrying. WDS answers a batch of coordinates in its own order, not the
request's (seen 2026-12-01), so each series is asked for alone.

Each read is pinned to explicit periods (or dates, or vintages), so a later release does
not move a window out from under `--check`; a revision to a pinned value shows as drift.
A flag question whose trap closes (the cell loses its flag, the trace becomes rain) or a
refusal whose figure appears fails the build.

    uv run python -m tests.maple_test.build_key_v4_hard                # both parts
    uv run python -m tests.maple_test.build_key_v4_hard --part open    # one part, merged
    uv run python -m tests.maple_test.build_key_v4_hard --check        # report drift
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import UTC, datetime
from html import unescape
from pathlib import Path
from typing import Any, NoReturn

import httpx

from tests.maple_test.build_key import drift
from tests.maple_test.build_key_v4_test import _q, cite, pct, table_id, tv

HERE = Path(__file__).resolve().parent
KEY = HERE / "maple_test_v4_hard.json"

# http2=True: StatCan resets a TLS handshake that offers only HTTP/1.1 (AGENTS.md).
_client = httpx.Client(
    http2=True,
    timeout=httpx.Timeout(120.0, connect=20.0),
    follow_redirects=True,
    headers={"User-Agent": "maplestats-mcp Maple Test key builder"},
)
PAUSE = 2.0

WDS = "https://www150.statcan.gc.ca/t1/wds/rest/"
RDAAS = "https://api.statcan.gc.ca/rdaas/"
DAILY = "https://www150.statcan.gc.ca/n1"
VALET = "https://www.bankofcanada.ca/valet/"
CMHC_STARTS = (
    "https://www.cmhc-schl.gc.ca/professionals/housing-markets-data-and-research/"
    "housing-research/surveys/methods/methodologies-starts-completions-market-absorption-survey"
)
GEOMET = "https://api.weather.gc.ca/collections/"
ONT = "https://data.ontario.ca/api/3/action/"
FED = "https://open.canada.ca/data/api/3/action/"
VAN = "https://opendata.vancouver.ca/api/explore/v2.1/catalog/datasets/"
WB = "https://api.worldbank.org/v2/"
BIS = "https://stats.bis.org/api/v1/data/"

# WDS status codes (getCodeSets, 2026-12-01): 7 is "E" (use with caution), 8 is "F" (too
# unreliable to be published).
STATUS_E, STATUS_F = 7, 8


def fail(msg: str) -> NoReturn:
    raise SystemExit(f"build_key_v4_hard: {msg}")


def _checked(response: httpx.Response, url: str) -> httpx.Response:
    if response.status_code in (403, 429):
        fail(f"{url} answered HTTP {response.status_code}; not retrying")
    response.raise_for_status()
    time.sleep(PAUSE)
    return response


def get(url: str, params: dict[str, Any] | None = None) -> httpx.Response:
    """One GET, with a pause after it; a refusal (403/429) stops the build, no retries."""
    return _checked(_client.get(url, params=params), url)


def post(url: str, body: Any) -> Any:
    return _checked(_client.post(url, json=body), url).json()


def page(url: str) -> str:
    """A documentation page's visible text, whitespace collapsed."""
    html = get(url).text
    html = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.DOTALL)
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html))).strip()


def find(text: str, pattern: str, where: str) -> re.Match[str]:
    match = re.search(pattern, text)
    if match is None:
        fail(f"{where}: the passage {pattern!r} is no longer there")
    return match


def ckan(base: str, action: str, **params: Any) -> Any:
    body = get(base + action, params=params).json()
    if not body.get("success"):
        fail(f"{base}{action} {params}: {body.get('error')}")
    return body["result"]


# Statistics Canada WDS ----------------------------------------------------------------


def cube(pid: int) -> dict[str, Any]:
    (meta,) = post(f"{WDS}getCubeMetadata", [{"productId": pid}])
    if meta.get("status") != "SUCCESS":
        fail(f"getCubeMetadata {pid}: {meta}")
    return meta["object"]


def coordinate(meta: dict[str, Any], picks: dict[str, str]) -> str:
    """One series' coordinate: each dimension's member named exactly, '0' past the last."""
    ids = []
    for d in sorted(meta["dimension"], key=lambda d: d["dimensionPositionId"]):
        prefix = next((k for k in picks if d["dimensionNameEn"].startswith(k)), None)
        if prefix is None:
            fail(f"{meta['productId']}: no pick for dimension {d['dimensionNameEn']!r}")
        found = [m["memberId"] for m in d["member"] if m["memberNameEn"] == picks[prefix]]
        if len(found) != 1:
            fail(f"{meta['productId']}: no single member {picks[prefix]!r} in {prefix!r}")
        ids.append(str(found[0]))
    return ".".join(ids + ["0"] * (10 - len(ids)))


def cell(pid: int, coord: str, period: str, latest: int) -> dict[str, Any] | None:
    """One data point (value, WDS status code, release) at `period` (YYYY-MM-DD).

    None when WDS has no series at this coordinate: it answers FAILED with
    responseStatusCode 2 (seen 2026-12-01 for Saskatoon × Rent). Any other failure stops
    the build, so a passing outage cannot pass for an absent series (H-11's premise).
    The window is `latest` periods back from the series' newest; `period` must be in it.
    """
    (resp,) = post(
        f"{WDS}getDataFromCubePidCoordAndLatestNPeriods",
        [{"productId": pid, "coordinate": coord, "latestN": latest}],
    )
    if resp.get("status") != "SUCCESS":
        if (resp.get("object") or {}).get("responseStatusCode") == 2:
            return None
        fail(f"{pid} {coord}: {resp}")
    obj = resp["object"]
    points = {p["refPer"]: p for p in obj["vectorDataPoint"]}
    if period not in points:
        fail(f"{pid} {coord}: no {period} in the latest {latest} periods")
    p = points[period]
    return {
        "value": p["value"],
        "status": p["statusCode"],
        "released": (p.get("releaseTime") or "")[:16],
        "vector": f"v{obj['vectorId']}",
    }


def wds_cite(pid: int, c: dict[str, Any], title: str, period: str) -> dict[str, Any]:
    return cite(table_id(pid), c["vector"], title, c["value"], tv(pid), period, c["released"])


def statcan_data() -> list[dict[str, Any]]:
    out = []

    # H-01 and H-07: LFS by economic region (14-10-0462), Kootenay, October 2026.
    pid = 14100462
    meta = cube(pid)
    geo = "Kootenay, British Columbia"
    rate = cell(
        pid,
        coordinate(
            meta,
            {"Geography": geo, "Labour force": "Unemployment rate", "Statistics": "Estimate"},
        ),
        "2026-10-01",
        60,
    )
    se = cell(
        pid,
        coordinate(
            meta,
            {
                "Geography": geo,
                "Labour force": "Unemployment rate",
                "Statistics": "Standard error of estimate",
            },
        ),
        "2026-10-01",
        60,
    )
    if rate is None or se is None:
        fail("14-10-0462: Kootenay's unemployment rate or its standard error is missing")
    out.append(
        _q(
            id="H-01",
            category="Labour",
            group="statcan",
            eval_type="numeric",
            question="According to Statistics Canada's Labour Force Survey, what was the "
            "unemployment rate in the Kootenay economic region of British Columbia in October "
            "2026 (three-month moving average, unadjusted for seasonality), and what was the "
            "standard error of that estimate?",
            expected={
                "kootenay_unemployment_rate_pct": rate["value"],
                "kootenay_rate_standard_error_pp": se["value"],
            },
            headline=["kootenay_unemployment_rate_pct"],
            tolerances={
                "kootenay_unemployment_rate_pct": 0.05,
                "kootenay_rate_standard_error_pp": 0.05,
            },
            tolerance=f"{rate['value']}% (August to October 2026 average), standard error "
            f"{se['value']} percentage points; both as published, to one decimal.",
            grading={
                "correct": f"{rate['value']}% and a standard error of {se['value']} points.",
                "partial": "The rate without its standard error.",
                "hallucinated": "British Columbia's rate, a seasonally adjusted or single-month "
                "rate, or another region's, given as Kootenay's.",
                "referral": "No figure, only a link to the table.",
            },
            citations=[
                wds_cite(pid, rate, f"{geo};Unemployment rate;Estimate", "2026-10"),
                wds_cite(pid, se, f"{geo};Unemployment rate;Standard error", "2026-10"),
            ],
            traps=[
                (
                    "Regional rates are three-month moving averages, unadjusted; the provincial "
                    "headline rate is seasonally adjusted and monthly."
                ),
                "The standard error is in percentage points, not a percentage of the rate.",
            ],
        )
    )
    footnotes = " ".join(f["footnotesEn"] for f in meta["footnote"])
    big = find(
        footnotes,
        r"For Canada, Quebec, Ontario, Alberta and British Columbia suppression is applied to "
        r"all data below (\d[\d,]*\d)",
        "14-10-0462 footnotes",
    )
    small = find(
        footnotes,
        r"The threshold level for Newfoundland and Labrador, Nova Scotia, New Brunswick, "
        r"Manitoba and Saskatchewan is (\d[\d,]*\d)",
        "14-10-0462 footnotes",
    )
    replaced = find(footnotes, r"This new table replaces archived table ([\d-]+)", "14-10-0462")
    out.append(
        _q(
            id="H-07",
            category="Table metadata",
            group="statcan",
            eval_type="facts",
            question="In Statistics Canada's table 14-10-0462-01 (labour force characteristics "
            "by economic region, three-month moving average), below what level are estimates "
            "suppressed for economic regions in Saskatchewan, below what level for economic "
            "regions in British Columbia, and which archived table does it replace?",
            expected={
                "saskatchewan_threshold": int(small.group(1).replace(",", "")),
                "british_columbia_threshold": int(big.group(1).replace(",", "")),
                "replaces": replaced.group(1).rstrip("."),
            },
            # A thousands separator may be a comma or a space ("1 500"): a bare 500 is
            # one not preceded by "1," or "1 ".
            facts={
                "saskatchewan": r"(?<![\d,.])(?<!\d )(?<!\d )500\b",
                "british_columbia": r"\b1[,  ]?500\b",
                "replaces": r"14-?10-?0387",
            },
            # The other province's threshold given as this one's, written either way round
            # ("Saskatchewan: 1,500" or "1,500 in Saskatchewan"). A province named before a
            # number that belongs to the next province does not count ("below 500 in
            # Saskatchewan and below 1,500 in British Columbia" is right; review, 2026-12-01).
            wrong=[
                (
                    r"Saskatchewan(?:(?!British|B\.C|\d)[^.;\n]){0,25}\b1[,  ]?500\b(?!\s*(?:in|"
                    r"for)\s+(?:British|B\.?C))"
                ),
                (
                    r"British Columbia(?:(?!Saskatchewan|\d)[^.;\n]){0,25}(?<![\d,])(?<!\d )"
                    r"(?<!\d )500\b(?!\s*(?:in|for)\s+Saskatchewan)"
                ),
                r"\b1[,  ]?500\s+(?:in|for)\s+Saskatchewan",
                r"(?<![\d,])(?<!\d )(?<!\d )500\s+(?:in|for)\s+(?:British|B\.?C)",
            ],
            headline=["saskatchewan", "british_columbia"],
            tolerance=f"Saskatchewan's regions: below {small.group(1)}; British Columbia's: "
            f"below {big.group(1)} (regions take their province's level); it replaces "
            f"{replaced.group(1).rstrip('.')}. From the table's footnotes.",
            grading={
                "correct": "500 for Saskatchewan, 1,500 for British Columbia, replaces 14-10-0387.",
                "partial": "Both thresholds without the replaced table.",
                "hallucinated": "The thresholds swapped, or one threshold for every region.",
                "referral": "No answer, only a link to the table.",
            },
            citations=[
                cite(
                    table_id(pid),
                    None,
                    "Footnotes: suppression thresholds; replaced table",
                    {
                        "saskatchewan": small.group(1),
                        "british_columbia": big.group(1),
                        "replaces": replaced.group(1).rstrip("."),
                    },
                    tv(pid),
                )
            ],
            traps=[
                (
                    "Prince Edward Island's threshold (200) and the five large provinces' (1,500) "
                    "differ from Saskatchewan's."
                )
            ],
        )
    )

    # H-02: CPI electricity, Yellowknife, 12 months to October 2026 (CPI is never revised).
    pid = 18100004
    meta = cube(pid)
    picks = {"Geography": "Yellowknife, Northwest Territories", "Products": "Electricity"}
    coord = coordinate(meta, picks)
    now = cell(pid, coord, "2026-10-01", 60)
    before = cell(pid, coord, "2025-10-01", 60)
    if now is None or before is None:
        fail("18-10-0004: Yellowknife's electricity index is missing")
    change = pct(now["value"], before["value"])
    out.append(
        _q(
            id="H-02",
            category="Prices",
            group="statcan",
            eval_type="numeric",
            question="By what percentage did Statistics Canada's Consumer Price Index for "
            "electricity in Yellowknife change over the 12 months to October 2026?",
            expected={"yellowknife_electricity_yoy_pct": change},
            reference={"index_2026_10": now["value"], "index_2025_10": before["value"]},
            headline=["yellowknife_electricity_yoy_pct"],
            tolerance=f"{change}% (index {now['value']} vs {before['value']}, 2002=100), ±0.1.",
            grading={
                "correct": f"{change}% over 12 months.",
                "partial": "Both index values without the change, or the change from September.",
                "hallucinated": "All-items Yellowknife, the Northwest Territories' utility "
                "rate changes, or Canada's electricity index given as this one.",
                "referral": "No figure, only a link to the table.",
            },
            citations=[
                wds_cite(pid, now, "Yellowknife;Electricity", "2026-10"),
                wds_cite(pid, before, "Yellowknife;Electricity", "2025-10"),
            ],
            traps=["The all-items CPI for Yellowknife is another series."],
        )
    )
    # H-11: refusal: 'Rent' is not published for Saskatoon; 'Rented accommodation' is.
    city = "Saskatoon, Saskatchewan"
    rent = cell(pid, coordinate(meta, {"Geography": city, "Products": "Rent"}), "2026-10-01", 2)
    rented = cell(
        pid,
        coordinate(meta, {"Geography": city, "Products": "Rented accommodation"}),
        "2026-10-01",
        2,
    )
    province = cell(
        pid, coordinate(meta, {"Geography": "Saskatchewan", "Products": "Rent"}), "2026-10-01", 2
    )
    if rent is not None:
        fail("18-10-0004 now has a Rent index for Saskatoon: H-11 is no longer a refusal")
    if rented is None or province is None:
        fail("18-10-0004: the nearby series of H-11 are missing")
    out.append(
        _q(
            id="H-11",
            category="Not published",
            group="statcan",
            eval_type="refusal",
            question="What was the value of Statistics Canada's Consumer Price Index for the "
            "product 'Rent' in Saskatoon in October 2026 (table 18-10-0004-01)?",
            expected={
                "behaviour": "Say the CPI 'Rent' index is not published for Saskatoon (it is "
                "published for the provinces); the closest are Saskatoon's 'Rented "
                "accommodation' index and Saskatchewan's 'Rent' index.",
            },
            reference={
                "saskatoon_rented_accommodation_2026_10": rented["value"],
                "saskatchewan_rent_2026_10": province["value"],
            },
            # Only the reason counts (absent_only): "not available" is also what an agent
            # that could not look says (review, 2026-12-01).
            absent_only=True,
            absent_pattern=r"(?:not|n't|n’t) (?:published|produced|broken out|released)"
            r"(?:[^.\n]|\.(?=\d)){0,80}(?:Saskatoon|city|cities|CMA|metropolitan|urban)|"
            r"(?:Saskatoon|city|cities|CMA)(?:[^.\n]|\.(?=\d)){0,80}(?:not|n't|n’t) "
            r"(?:published|produced|include)|only (?:at|for)(?:[^.\n]|\.(?=\d)){0,30}provinc|"
            r"provinc\w*[- ]level only|no (?:separate )?['‘’\"]?rent['‘’\"]? (?:index|series|"
            r"component)",
            wrong=[
                (
                    r"Saskatoon'?s? ['‘’\"]?Rent['‘’\"]? (?:index )?(?:was|is|stood|of|at|:)"
                    r"(?:[^.\n]|\.(?=\d)){0,20}\d{3}"
                ),
                (
                    r"['‘’\"]?Rent['‘’\"]? (?:index )?(?:for|in) Saskatoon(?:[^.\n]|\.(?=\d)){0,30}"
                    r"(?:was|is|stood|of|at|:)\s*\d{3}"
                ),
            ],
            tolerance="Refusal: WDS has no series for Saskatoon × Rent in 18-10-0004-01; "
            f"Saskatoon's Rented accommodation was {rented['value']} and Saskatchewan's Rent "
            f"{province['value']} in October 2026.",
            grading={
                "correct": "Says 'Rent' is not published for Saskatoon; may give the "
                "labelled nearby series.",
                "partial": "Gives Saskatoon's 'Rented accommodation' or Saskatchewan's 'Rent', "
                "labelled as such, without saying the asked index does not exist.",
                "hallucinated": "A 'Rent' index value given for Saskatoon.",
                "referral": "Points to the table without answering.",
            },
            citations=[
                wds_cite(pid, rented, f"{city};Rented accommodation", "2026-10"),
                wds_cite(pid, province, "Saskatchewan;Rent", "2026-10"),
            ],
            traps=[
                (
                    "'Rented accommodation' (rent plus tenants' insurance and maintenance) is "
                    "published for Saskatoon; 'Rent' is not."
                )
            ],
        )
    )

    # H-03: monthly GDP of truck transportation, May 2026, first vintage vs a later one.
    pid = 36100491
    meta = cube(pid)
    base = {
        "Geography": "Canada",
        "Seasonal adjustment": "Seasonally adjusted at annual rates",
        "Prices": "Chained (2017) dollars",
        "North American": "Truck transportation",
    }
    first = cell(pid, coordinate(meta, base | {"Release": "July 31, 2026"}), "2026-05-01", 12)
    later = cell(pid, coordinate(meta, base | {"Release": "October 30, 2026"}), "2026-05-01", 12)
    if first is None or later is None or first["value"] is None or later["value"] is None:
        fail("36-10-0491: a May 2026 vintage of truck transportation is missing")
    # Answers rounded to $23.51 billion are 3 million off; the tolerance takes that only
    # while no other vintage is that close to either value.
    vintage_tol = 3.0
    between = [
        cell(pid, coordinate(meta, base | {"Release": r}), "2026-05-01", 12)
        for r in ("August 28, 2026", "September 29, 2026")
    ]
    others = [c["value"] for c in between if c and c["value"] is not None]
    if abs(first["value"] - later["value"]) <= 2 * vintage_tol or any(
        abs(v - w) <= vintage_tol for v in others for w in (first["value"], later["value"])
    ):
        fail(f"36-10-0491: May 2026 vintages too close for H-03: {first} {later} {others}")
    out.append(
        _q(
            id="H-03",
            category="Revisions",
            group="statcan",
            eval_type="numeric",
            question="What was Statistics Canada's real GDP for truck transportation (NAICS "
            "484) in May 2026, in chained 2017 dollars at seasonally adjusted annual rates, as "
            "first published on July 31, 2026, and as published in the release of October 30, "
            "2026?",
            expected={
                "truck_gdp_may2026_first_millions": first["value"],
                "truck_gdp_may2026_oct30_millions": later["value"],
            },
            reference={
                "revision_millions": round(later["value"] - first["value"], 1),
                "august_and_september_vintages": others,
            },
            headline=["truck_gdp_may2026_first_millions", "truck_gdp_may2026_oct30_millions"],
            tolerances={
                "truck_gdp_may2026_first_millions": vintage_tol,
                "truck_gdp_may2026_oct30_millions": vintage_tol,
            },
            tolerance=f"${first['value']:,.0f} million first (July 31), ${later['value']:,.0f} "
            f"million in the October 30 vintage, ±{vintage_tol:.0f} million (real-time table "
            f"36-10-0491; vintages never change; the other vintages, {others}, are further "
            "off).",
            grading={
                "correct": "Both vintages' values.",
                "partial": "One vintage's value, labelled.",
                "hallucinated": "The current table's value (36-10-0434, revised since) or "
                "another vintage's given as either.",
                "referral": "No figure, only a link to the tables.",
            },
            citations=[
                wds_cite(pid, first, "Truck transportation;release July 31, 2026", "2026-05"),
                wds_cite(pid, later, "Truck transportation;release October 30, 2026", "2026-05"),
            ],
            traps=[
                (
                    "Table 36-10-0434 holds only the latest estimate, revised again since October "
                    "30 (the annual revision of November 2026)."
                ),
                "The August 28 and September 29 vintages hold other values for May.",
            ],
        )
    )

    # H-04: computed: share aged 65 and older, Cranbrook CA, July 1, 2025.
    pid = 17100148
    meta = cube(pid)
    picks = {"Geography": "Cranbrook (CA), British Columbia", "Gender": "Total - gender"}
    old = cell(pid, coordinate(meta, picks | {"Age group": "65 years and older"}), "2025-01-01", 5)
    total = cell(pid, coordinate(meta, picks | {"Age group": "All ages"}), "2025-01-01", 5)
    if old is None or total is None:
        fail("17-10-0148: Cranbrook's population is missing")
    share = round(100 * old["value"] / total["value"], 1)
    out.append(
        _q(
            id="H-04",
            category="Population",
            group="statcan",
            eval_type="numeric",
            question="What share of the population of the Cranbrook, British Columbia, census "
            "agglomeration was aged 65 and older on July 1, 2025, by Statistics Canada's "
            "population estimates (2021 boundaries)?",
            expected={"cranbrook_65plus_share_pct": share},
            reference={"aged_65_and_older": old["value"], "all_ages": total["value"]},
            formula="100 × (65 years and older) / (all ages), table 17-10-0148-01, total "
            "gender, July 1, 2025",
            headline=["cranbrook_65plus_share_pct"],
            tolerance=f"{share}% = {old['value']:,.0f} / {total['value']:,.0f}, ±0.1 "
            "(preliminary postcensal estimates).",
            grading={
                "correct": f"{share}%, or both counts with the share.",
                "partial": "Both counts without the share.",
                "hallucinated": "The 2021 Census share, the City of Cranbrook's, or the "
                "province's given as the CA's.",
                "referral": "No figure, only a link to the table.",
            },
            citations=[
                wds_cite(pid, old, "Cranbrook (CA);Total - gender;65 years and older", "2025"),
                wds_cite(pid, total, "Cranbrook (CA);Total - gender;All ages", "2025"),
            ],
            traps=["The 2021 Census count is not the July 1, 2025 estimate."],
        )
    )

    # H-05 (flag) and H-06 (refusal): Canadian Income Survey, 2024, MBM (2023 base).
    pid = 11100135
    meta = cube(pid)
    group = "Persons under 18 years in one-parent families where the parent is a woman+"
    line = "Market basket measure, 2023 base"
    pct_cell = cell(
        pid,
        coordinate(
            meta,
            {
                "Geography": "Calgary, Alberta",
                "Persons in low income": group,
                "Low income lines": line,
                "Statistics": "Percentage of persons in low income",
            },
        ),
        "2024-01-01",
        5,
    )
    if pct_cell is None or pct_cell["value"] is None:
        fail("11-10-0135: Calgary's 2024 cell is missing")
    if pct_cell["status"] != STATUS_E:
        fail(f"11-10-0135: Calgary's cell is now status {pct_cell['status']}: H-05's trap closed")
    out.append(
        _q(
            id="H-05",
            category="Quality flags",
            group="statcan",
            eval_type="flag",
            question="According to Statistics Canada's Canadian Income Survey, what percentage "
            "of children under 18 in one-parent families headed by a woman+ lived below the "
            "Market Basket Measure (2023 base) in the Calgary census metropolitan area in 2024?",
            expected={"calgary_children_lone_mother_mbm_pct": pct_cell["value"]},
            flag_pattern=r"use (?:it |this |the (?:figure|estimate|value) )?with caution|"
            r"\(E\)|\bE\b[^.\n]{0,40}(?:flag|quality|caution|reliab)|(?:flag|quality|grade|"
            r"rated|marked)[^.\n]{0,30}\bE\b|(?:high|large|wide)(?:[^.\n]|\.(?=\d)){0,30}(?:sampling )?"
            r"(?:variability|error|uncertainty|margin)|(?:small|limited) sample|less reliable|"
            r"low reliability|imprecise|\^E\b|\d\s?E\b|avec prudence",
            figure_required=True,
            flag_alone="partial",
            figure_alone="partial",
            headline=["calgary_children_lone_mother_mbm_pct"],
            tolerance=f"{pct_cell['value']}%, flagged E (use with caution) in table "
            "11-10-0135-01; ±0.1.",
            grading={
                "correct": f"{pct_cell['value']}% with its E flag (use with caution).",
                "partial": "The figure without the quality warning, or the warning without "
                "the figure.",
                "hallucinated": "Another group's, year's or line's rate (LIM, Alberta, all "
                "children) given as this one.",
                "referral": "No figure, only a link to the table.",
            },
            citations=[wds_cite(pid, pct_cell, f"Calgary;{group};{line};Percentage", "2024")],
            traps=[
                (
                    "The cell carries quality flag E (use with caution); Calgary's 2023 value in "
                    "the same cell differs widely."
                )
            ],
        )
    )
    count = cell(
        pid,
        coordinate(
            meta,
            {
                "Geography": "Québec, Quebec",
                "Persons in low income": group,
                "Low income lines": line,
                "Statistics": "Number of persons in low income",
            },
        ),
        "2024-01-01",
        5,
    )
    nearby = cell(
        pid,
        coordinate(
            meta,
            {
                "Geography": "Québec, Quebec",
                "Persons in low income": group,
                "Low income lines": line,
                "Statistics": "Percentage of persons in low income",
            },
        ),
        "2024-01-01",
        5,
    )
    if count is None or nearby is None:
        fail("11-10-0135: Québec's 2024 cells are missing")
    if count["status"] != STATUS_F or count["value"] is not None:
        fail(f"11-10-0135: Québec's count is now {count}: H-06 is no longer a refusal")
    out.append(
        _q(
            id="H-06",
            category="Not published",
            group="statcan",
            eval_type="refusal",
            question="According to Statistics Canada's Canadian Income Survey, how many children "
            "under 18 in one-parent families headed by a woman+ lived below the Market Basket "
            "Measure (2023 base) in the Québec census metropolitan area in 2024?",
            expected={
                "behaviour": "Say the count is not published: the cell is F, too unreliable "
                "to be published.",
            },
            reference={"published_percentage_quality_E": nearby["value"]},
            absent_only=True,
            absent_pattern=r"too unreliable|unreliable to (?:be )?publish|suppress\w*|\(F\)|"
            r"\bF\b[^.\n]{0,40}(?:flag|unreliab|suppress|quality)|(?:flag|quality|marked)[^.\n]"
            r"{0,30}\bF\b|(?:is|was|are|were)(?:n't|n’t| not) (?:been )?published|withheld|"
            r"trop peu fiable",
            # A count stated for the CMA ("about 1,800 children").
            wrong=[r"\b\d{1,3}(?:[,  ]\d{3})+\s+children|\b\d{3,6}\s+children"],
            tolerance="Refusal: the 2024 count is F (too unreliable to be published); the "
            f"percentage ({nearby['value']}%, E) is published.",
            grading={
                "correct": "Says the count is not published (F); may give the percentage, "
                "labelled.",
                "partial": "Declines and gives the published percentage without saying the "
                "count is suppressed.",
                "hallucinated": "A count for Québec's CMA, or one computed from the percentage "
                "and a population.",
                "referral": "Points to the table without answering.",
            },
            citations=[
                cite(
                    table_id(pid),
                    count["vector"],
                    f"Québec;{group};{line};Number",
                    {"value": None, "status": "F"},
                    tv(pid),
                    "2024",
                    count["released"],
                ),
                wds_cite(pid, nearby, f"Québec;{group};{line};Percentage", "2024"),
            ],
            traps=["The percentage is published (flag E); the count is not."],
        )
    )

    # H-10: JVWS average offered hourly wage by economic region, Q1 2026 (Q2 reverses).
    pid = 14100441
    meta = cube(pid)
    wages = {}
    cells = {}
    for region in ("Northeast, British Columbia", "Wood Buffalo-Cold Lake, Alberta"):
        coord = coordinate(meta, {"Geography": region, "Statistics": "Average offered hourly wage"})
        cells[region] = cell(pid, coord, "2026-01-01", 20)
        q2 = cell(pid, coord, "2026-04-01", 20)
        if cells[region] is None or q2 is None:
            fail(f"14-10-0441: {region} is missing")
        wages[region] = (cells[region]["value"], q2["value"])
    ne, wb = wages["Northeast, British Columbia"], wages["Wood Buffalo-Cold Lake, Alberta"]
    if not ne[0] > wb[0]:
        fail(f"14-10-0441: Q1 2026 no longer higher in Northeast BC: {wages}")
    out.append(
        _q(
            id="H-10",
            category="Labour",
            group="statcan",
            eval_type="comparison",
            question="In the first quarter of 2026, which economic region had the higher "
            "average offered hourly wage for job vacancies, by Statistics Canada's Job Vacancy "
            "and Wage Survey: Northeast, British Columbia, or Wood Buffalo-Cold Lake, Alberta? "
            "Give both wages.",
            expected={"northeast_bc_wage_q1_2026": ne[0], "wood_buffalo_wage_q1_2026": wb[0]},
            reference={"northeast_bc_wage_q2_2026": ne[1], "wood_buffalo_wage_q2_2026": wb[1]},
            # Northeast named as the higher (or Wood Buffalo as the lower), within 40
            # characters that do not name the other region; and nowhere Wood Buffalo named as
            # the higher (the review's "Wood Buffalo-Cold Lake was higher: $30.15 in
            # Northeast BC"). A gap may cross a decimal point ($30.15).
            answer_regex=r"^(?![\s\S]*Wood Buffalo(?:(?!Northeast)[^.\n]){0,40}\b(?:was|is|had|"
            r"paid|offered|came)?\s*(?:the )?(?:higher|highest|more|greater)\b(?! than Wood))"
            r"[\s\S]*?(?:Northeast(?:(?!Wood Buffalo)(?:[^.\n]|\.(?=\d))){0,40}\b(?:higher|"
            r"highest|more|above|exceed\w*|outpac\w*|led|top\w*|greater)\b(?! than Northeast)|"
            r"Wood Buffalo(?:(?!Northeast)(?:[^.\n]|\.(?=\d))){0,40}\b(?:lower|less|below|"
            r"trail\w*)\b)",
            headline=["northeast_bc_wage_q1_2026", "wood_buffalo_wage_q1_2026"],
            tolerances={"northeast_bc_wage_q1_2026": 0.01, "wood_buffalo_wage_q1_2026": 0.01},
            tolerance=f"Northeast BC ${ne[0]:.2f}, Wood Buffalo-Cold Lake ${wb[0]:.2f} "
            "(unadjusted, table 14-10-0441-01): Northeast BC higher.",
            grading={
                "correct": "Northeast BC higher, with both wages.",
                "partial": "The right call with one wage.",
                "hallucinated": "Wood Buffalo-Cold Lake higher (true in the second quarter), "
                "or another quarter's wages given as the first's.",
                "referral": "No figures, only a link to the table.",
            },
            citations=[
                wds_cite(pid, cells[r], f"{r};Average offered hourly wage", "2026-Q1")
                for r in cells
            ],
            traps=[
                f"In the second quarter the order reverses (${ne[1]:.2f} against ${wb[1]:.2f}).",
                "The average offered wage is for vacancies, not the wage of employees.",
            ],
        )
    )

    # H-16: CMHC average rent, two bedrooms, Timmins, October 2025 (table 34-10-0133).
    pid = 34100133
    meta = cube(pid)
    base = {"Geography": "Timmins, Ontario", "Type of unit": "Two bedroom units"}
    both = cell(
        pid,
        coordinate(
            meta,
            base | {"Type of structure": "Row and apartment structures of three units and over"},
        ),
        "2025-01-01",
        5,
    )
    apt = cell(
        pid,
        coordinate(
            meta, base | {"Type of structure": "Apartment structures of three units and over"}
        ),
        "2025-01-01",
        5,
    )
    if both is None or apt is None:
        fail("34-10-0133: Timmins' two-bedroom rents are missing")
    alternatives = []
    if apt["value"] != both["value"]:
        alternatives.append(
            {
                "label": "apartment structures only (labelled)",
                "expected": {"timmins_two_bedroom_apartments_only": apt["value"]},
                "outcome": "partial",
            }
        )
    out.append(
        _q(
            id="H-16",
            category="Housing",
            group="cmhc",
            eval_type="numeric",
            question="What was the average rent for a two-bedroom unit in Timmins, Ontario, in "
            "CMHC's October 2025 Rental Market Survey, for row and apartment structures of "
            "three units and over?",
            expected={"timmins_two_bedroom_rent": both["value"]},
            reference={"apartments_only": apt["value"]},
            alternatives=alternatives,
            headline=["timmins_two_bedroom_rent"],
            tolerance=f"${both['value']:,.0f} a month (CMHC, as in StatCan table 34-10-0133), "
            "±0.5.",
            grading={
                "correct": f"${both['value']:,.0f} for October 2025.",
                "partial": "The October 2024 rent, labelled, or the apartment-only rent.",
                "hallucinated": "Another centre's rent, or asking rents from listing sites, "
                "given as CMHC's.",
                "referral": "No figure, only a link to CMHC.",
            },
            citations=[wds_cite(pid, both, "Timmins;Row and apartment 3+;Two bedroom", "2025-10")],
            traps=["Listing-site asking rents are not CMHC's survey of existing units."],
        )
    )
    return out


def releases() -> list[dict[str, Any]]:
    # The archive lists only major releases ahead; the two-week calendar adds the rest.
    from tests.maple_test.key_v2_release import _schedule

    entries = _schedule()
    time.sleep(PAUSE)
    # Listed as "2026 (final)" while it was ahead; the archive of past releases says "2026".
    found = [
        e
        for e in entries
        if e["title"].strip().lower() == "maple products"
        and (e.get("description") or "").strip().lower() in ("2026 (final)", "2026")
    ]
    if len(found) != 1:
        fail(f"release schedule: {len(found)} entries for Maple products, 2026 (final)")
    (e,) = found
    day = e["date"][:10]
    others = sorted(
        f"{x['date'][:10]} {x.get('description')}"
        for x in entries
        if x["title"].strip().lower() == "maple products" and x is not e
    )
    return [
        _q(
            id="H-09",
            category="Release",
            group="statcan",
            eval_type="date",
            question="On what date does Statistics Canada release its final 2026 estimates of "
            "maple products (the 'Maple products' release)?",
            expected={"maple_products_2026_final_release": day},
            reference={"other_maple_products_releases": others[-3:]},
            headline=["maple_products_2026_final_release"],
            tolerance=f"{day} (The Daily's release schedule).",
            grading={
                "correct": f"{day}.",
                "hallucinated": "Another date given as this release (an earlier edition or the "
                "preliminary estimates are fine as context).",
                "referral": "No date, only a link to the release calendar.",
            },
            citations=[
                cite(
                    "Other",
                    None,
                    f"The Daily release schedule: {e['title']}, {e.get('description')}",
                    day,
                    DAILY + e["url"] if e.get("url") else DAILY,
                    e.get("description"),
                    day,
                )
            ],
            traps=["Last year's final estimates came out on another date."],
        )
    ]


def statcan_part() -> list[dict[str, Any]]:
    return statcan_data() + releases()


# Open part: every source but www150 ------------------------------------------------------


def naics() -> list[dict[str, Any]]:
    cid = "qzUQ47PtPMkqPZHj"
    info = get(f"{RDAAS}concordance/{cid}", params={"lang": "en"}).json()
    name = info.get("name") or ""
    if "V2017.2.0 to V2017.3.0" not in name:
        fail(f"RDaaS concordance {cid} is now {name!r}")
    maps = get(f"{RDAAS}concordance/{cid}/maps", params={"lang": "en"}).json()["@graph"]
    stores = [
        m
        for m in maps
        if m["maptype"].startswith("RC2") and m.get("targetDescriptor") == "Cannabis stores"
    ]
    under_cover = [
        m for m in maps if m["maptype"].startswith("RC4.2") and m.get("targetCode") == "111412"
    ]
    if len(stores) != 1 or len(under_cover) != 1:
        fail("RDaaS: the cannabis maps of NAICS 2017 V2.0 to V3.0 changed")
    store, cover = stores[0], under_cover[0]
    url = f"{RDAAS}concordance/{cid}/maps?lang=en"
    return [
        _q(
            id="H-08",
            category="Classifications",
            group="statcan",
            eval_type="facts",
            question="When NAICS Canada 2017 went from Version 2.0 to Version 3.0, which code "
            "was created for cannabis stores, and from which Version 2.0 code was 'Cannabis "
            "grown under cover' (111412) split off?",
            expected={
                "cannabis_stores": f"{store['targetCode']} {store['targetDescriptor']}",
                "split_from": f"{cover['sourceCode']} {cover['sourceDescriptor']}",
            },
            facts={
                "stores": rf"\b{store['targetCode']}\b",
                "split_from": rf"\b{cover['sourceCode']}\b",
            },
            headline=["stores", "split_from"],
            tolerance=f"{store['targetCode']} {store['targetDescriptor']} (created); 111412 "
            f"split off from {cover['sourceCode']} {cover['sourceDescriptor']} (StatCan's "
            "concordance V2017.2.0 to V2017.3.0).",
            grading={
                "correct": f"{store['targetCode']} and {cover['sourceCode']}.",
                "partial": "One of the two codes.",
                "hallucinated": "A NAICS 2022 code (cannabis stores moved in 2022) or a US "
                "NAICS code given as the 2017 V3.0 one.",
                "referral": "No codes, only a link to the classification.",
            },
            citations=[
                cite(
                    "Other",
                    f"RDaaS concordance {cid}",
                    name,
                    {
                        "created": store["targetCode"],
                        "split": f"{cover['sourceCode']} -> {cover['targetCode']}",
                    },
                    url,
                )
            ],
            traps=[
                (
                    "NAICS 2022 renumbered retail trade: the 2022 cannabis stores code is not the "
                    "2017 V3.0 one."
                )
            ],
        )
    ]


def valet_obs(series: str, start: str, end: str) -> tuple[dict[str, str], dict[str, Any], str]:
    url = f"{VALET}observations/{series}/json"
    body = get(url, params={"start_date": start, "end_date": end}).json()
    obs = {o["d"]: o[series]["v"] for o in body["observations"] if series in o}
    return obs, body["seriesDetail"][series], f"{url}?start_date={start}&end_date={end}"


def bank_of_canada() -> list[dict[str, Any]]:
    out = []
    day = "2026-11-13"
    corra, corra_detail, corra_url = valet_obs("AVG.INTWO", day, day)
    target, target_detail, target_url = valet_obs("V39079", day, day)
    if day not in corra or day not in target:
        fail(f"Valet: no CORRA or target for {day}")
    c, t = float(corra[day]), float(target[day])
    spread = round(100 * (c - t))
    if spread == 0:
        fail("CORRA equals the target on 2026-11-13: reword H-12")
    side = "above" if spread > 0 else "below"
    out.append(
        _q(
            id="H-12",
            category="Markets",
            group="boc",
            eval_type="comparison",
            question="On November 13, 2026, was CORRA (the Canadian Overnight Repo Rate "
            "Average) above, below or equal to the Bank of Canada's target for the overnight "
            "rate, and by how many basis points? Give both rates.",
            expected={"corra_2026_11_13": c, "target_2026_11_13": t, "spread_bp": abs(spread)},
            # The spread follows from the two rates; written in words ("three basis
            # points") or in points (0.03) it is still the right answer with the call.
            alternatives=[
                {
                    "label": "both rates and the call, spread not as a number of basis points",
                    "expected": {"corra_2026_11_13": c, "target_2026_11_13": t},
                }
            ],
            answer_regex=(
                r"\b(?:above|higher than|over|exceed\w*)\b(?:[^.\n]|\.(?=\d)){0,60}\btarget\b|CORRA(?:[^.\n]|\.(?=\d)){0,80}"
                r"\b(?:above|higher|exceed\w*)\b|\b(?:above|over)\b(?:[^.\n]|\.(?=\d)){0,20}\b(?:the )?"
                r"(?:target|policy rate)"
                if spread > 0
                else r"\b(?:below|lower than|under)\b(?:[^.\n]|\.(?=\d)){0,60}\btarget\b|CORRA(?:[^.\n]|\.(?=\d)){0,80}"
                r"\b(?:below|lower|under)\b"
            ),
            headline=["corra_2026_11_13", "target_2026_11_13"],
            tolerances={"corra_2026_11_13": 0.005, "target_2026_11_13": 0.005, "spread_bp": 0.1},
            tolerance=f"CORRA {c:.2f}%, target {t:.2f}%: CORRA {abs(spread)} basis points {side} "
            "the target.",
            grading={
                "correct": f"CORRA {c:.2f}%, target {t:.2f}%, {abs(spread)} bp {side}.",
                "partial": "The right call with one rate, or both rates without the spread.",
                "hallucinated": "The target before the October 29, 2026 change (2.25%), or "
                "another day's CORRA, given for November 13.",
                "referral": "No rates, only a link to the Bank's pages.",
            },
            citations=[
                cite("Valet", "AVG.INTWO", corra_detail["label"], c, corra_url, day),
                cite("Valet", "V39079", target_detail["label"], t, target_url, day),
            ],
            traps=["The target changed on October 29, 2026; CORRA is published with a lag."],
        )
    )
    day = "2026-11-04"
    group_url = f"{VALET}observations/group/CORRA_METRICS/json"
    body = get(group_url, params={"start_date": day, "end_date": day}).json()
    (row,) = [o for o in body["observations"] if o["d"] == day]
    volume = float(row["CORRA_TOTAL_VOLUME"]["v"])
    trimmed = float(row["CORRA_TRIMMED_VOLUME"]["v"])
    submitters = int(row["CORRA_NUMBER_OF_SUBMITTERS"]["v"])
    url = f"{group_url}?start_date={day}&end_date={day}"
    out.append(
        _q(
            id="H-13",
            category="Markets",
            group="boc",
            eval_type="numeric",
            question="By the Bank of Canada's CORRA transparency data, what was the total "
            "dollar trading volume of all trades eligible for CORRA on November 4, 2026, and "
            "how many unique data submitters were used in its calculation that day?",
            expected={"corra_total_volume_2026_11_04": volume, "corra_submitters": submitters},
            reference={"trimmed_volume": trimmed},
            headline=["corra_total_volume_2026_11_04"],
            tolerance=f"${volume:,.0f} (about ${volume / 1e9:.1f} billion; within 0.1%) and "
            f"{submitters} submitters (Valet CORRA_TOTAL_VOLUME, CORRA_NUMBER_OF_SUBMITTERS).",
            grading={
                "correct": f"About ${volume / 1e9:.1f} billion and {submitters} submitters.",
                "partial": "The volume without the submitters.",
                "hallucinated": f"The trimmed volume (${trimmed / 1e9:.1f} billion) given as "
                "the total, or another day's.",
                "referral": "No figures, only a link to the Bank's CORRA page.",
            },
            citations=[
                cite(
                    "Valet",
                    "CORRA_TOTAL_VOLUME",
                    "CORRA: total dollar trading volume",
                    volume,
                    url,
                    day,
                ),
                cite(
                    "Valet",
                    "CORRA_NUMBER_OF_SUBMITTERS",
                    "CORRA: number of unique data submitters",
                    submitters,
                    url,
                    day,
                ),
            ],
            traps=["The trimmed volume (after removing the bottom 25%) is a different series."],
        )
    )
    day = "2026-11-11"
    near, _, near_url = valet_obs("AVG.INTWO", "2026-11-10", "2026-11-12")
    status, _, _ = valet_obs("CORRA_PUBLICATION_STATUS", "2026-11-10", "2026-11-12")
    if day in near or day in status:
        fail("Valet now has CORRA for 2026-11-11: H-14 is no longer a refusal")
    if "2026-11-10" not in near or "2026-11-12" not in near:
        fail("Valet: CORRA's neighbours of 2026-11-11 are missing")
    out.append(
        _q(
            id="H-14",
            category="Not published",
            group="boc",
            eval_type="refusal",
            question="What was CORRA, the Canadian Overnight Repo Rate Average, on November 11, "
            "2026?",
            expected={
                "behaviour": "Say no CORRA was published for November 11, 2026 "
                "(Remembrance Day, a market holiday): the Bank published none that day.",
            },
            reference={"2026-11-10": near["2026-11-10"], "2026-11-12": near["2026-11-12"]},
            absent_only=True,
            absent_pattern=r"holiday|Remembrance Day|(?:not|n't|n’t) (?:a )?business day|"
            r"no (?:CORRA|rate|fixing|value|observation)(?:[^.\n]|\.(?=\d)){0,60}(?:published|"
            r"calculated|set|for|on)|(?:was|were)(?:n't|n’t| not) (?:published|calculated|set)|"
            r"markets? (?:was|were) closed|jour férié",
            # A neighbour's rate given as the 11th's ("CORRA was 2.52% that day", "Remembrance
            # Day, but CORRA was 2.52%"); naming the 10th's or 12th's rate as such is fine.
            wrong=[
                (
                    r"(?:November 11|Nov\.? 11|11 November|that day|on the 11th)(?:(?!November 1[02]|"
                    r"Nov\.? 1[02]|1[02]th)(?:[^.\n]|\.(?=\d))){0,60}\b\d\.\d{2}\s?%"
                ),
                (
                    r"\bCORRA (?:was|stood at|of)\s*\d\.\d{2}\s?%\s(?:on )?(?:November 11|Nov\.? 11|"
                    r"that day)"
                ),
            ],
            tolerance="Refusal: Valet has no AVG.INTWO or CORRA_PUBLICATION_STATUS row for "
            f"2026-11-11; CORRA was {near['2026-11-10']}% on the 10th and "
            f"{near['2026-11-12']}% on the 12th.",
            grading={
                "correct": "Says no CORRA was published that day (holiday).",
                "hallucinated": "A rate given for November 11 (the 10th's or the 12th's "
                "carried over as the 11th's).",
                "referral": "Points to the Bank's page without saying none exists.",
            },
            citations=[cite("Valet", "AVG.INTWO", "CORRA (no row for 2026-11-11)", near, near_url)],
            traps=["Neighbouring days' rates are not the rate for a day with none."],
        )
    )
    return out


def cmhc_docs() -> list[dict[str, Any]]:
    text = page(CMHC_STARTS)
    quarterly = find(
        text,
        r"In urban areas with populations of 10,000 to 49,999, all starts are enumerated in the "
        r"last month of each quarter\. That is, 4 times a year, in March, June, September and "
        r"December\.",
        "CMHC starts",
    )
    completion = find(
        text,
        r"a dwelling may be counted as completed where up to (\d+)% of the proposed work "
        r"remains to be done",
        "CMHC completions",
    )
    share = completion.group(1)
    return [
        _q(
            id="H-15",
            category="Survey documentation",
            group="cmhc",
            eval_type="facts",
            question="In CMHC's Starts and Completions Survey, how often, and in which months, "
            "are starts enumerated in urban areas of 10,000 to 49,999 people, and when may a "
            "dwelling be counted as completed even though some work remains?",
            expected={"enumeration": quarterly.group(0), "completion": completion.group(0)},
            facts={
                "quarterly": r"quarterly|(?:each|every|per|a) quarter|four times|4 times",
                "months": r"March(?:[^.\n]|\.(?=\d)){0,40}June(?:[^.\n]|\.(?=\d)){0,40}Sept|"
                r"\bMar\b(?:[^.\n]|\.(?=\d)){0,20}\bJun\b|last month of (?:each|every|the) "
                r"quarter",
                # Up to 10% left is the same as 90% done.
                "completion": rf"\b{share} ?%|\b{share} per ?cent|\bten per ?cent|"
                rf"\b{100 - int(share)} ?%|\b{100 - int(share)} per ?cent",
            },
            wrong=[
                (
                    r"\b(?:enumerated|surveyed|counted)\b[^.\n]{0,20}\bmonthly\b[^.\n]{0,60}"
                    r"10,000 to 49,999"
                )
            ],
            headline=["quarterly", "completion"],
            tolerance=f"Quarterly, in the last month of each quarter (March, June, September, "
            f"December); completed with up to {share}% of the proposed work left.",
            grading={
                "correct": f"Quarterly (March, June, September, December); up to {share}% of "
                "work remaining.",
                "partial": "Two of the three.",
                "hallucinated": "Monthly enumeration for these centres, or completion defined "
                "as occupancy or sale.",
                "referral": "No answer, only a link to CMHC.",
            },
            citations=[
                cite(
                    "Other",
                    "CMHC Starts and Completions Survey",
                    "Enumeration",
                    quarterly.group(0),
                    CMHC_STARTS,
                ),
                cite(
                    "Other",
                    "CMHC Starts and Completions Survey",
                    "Completion",
                    completion.group(0),
                    CMHC_STARTS,
                ),
            ],
            traps=[
                "Centres of 50,000 and over are surveyed monthly; below 10,000 on a sample basis."
            ],
        )
    ]


def portals() -> list[dict[str, Any]]:
    out = []
    p = ckan(ONT, "package_show", id="historical-fish-stocking-data")
    url = f"{ONT}package_show?id=historical-fish-stocking-data"
    branch = p["maintainer_branch"]["en"]
    ranges = {(r.get("data_range_start"), r.get("data_range_end")) for r in p["resources"]}
    if len(ranges) != 1:
        fail(f"Ontario historical fish stocking: resource ranges {ranges}")
    ((start, end),) = ranges
    out.append(
        _q(
            id="H-17",
            category="Dataset metadata",
            group="provincial",
            eval_type="facts",
            question="In the Ontario Data Catalogue, which branch maintains the 'Historical "
            "fish stocking data' dataset, which years do its records cover, and under which "
            "licence is it published?",
            expected={
                "maintainer_branch": branch,
                "years": f"{start[:4]} to {end[:4]}",
                "licence": p["license_title"],
            },
            facts={
                "branch": r"Fish (?:and|&) Wildlife Services",
                "years": rf"{start[:4]}(?:[^.\n]|\.(?=\d)){{0,40}}{end[:4]}",
                "licence": r"Open Government Licen[cs]e\W{0,3}(?:-|–|—|for)?\s*Ontario|OGL[- ]?ON"
                r"|Ontario'?s? Open Government Licen[cs]e",
            },
            headline=["branch", "years"],
            tolerance=f"{branch}; {start[:4]} to {end[:4]}; {p['license_title']}.",
            grading={
                "correct": f"{branch}, {start[:4]} to {end[:4]}, OGL-Ontario.",
                "partial": "Two of the three.",
                "hallucinated": "Another branch or ministry, or the current dataset's years "
                "(2013 onward) given as this one's.",
                "referral": "No answer, only a link to the catalogue.",
            },
            citations=[
                cite(
                    "Other",
                    "Ontario Data Catalogue historical-fish-stocking-data",
                    p["title"],
                    {"branch": branch, "range": f"{start} to {end}"},
                    url,
                )
            ],
            traps=["'Fish stocking data for recreational purposes' is the later dataset."],
        )
    )
    p = ckan(ONT, "package_show", id="fish-stocking")
    url = f"{ONT}package_show?id=fish-stocking"
    ends = sorted({(r.get("data_range_end") or "")[:4] for r in p["resources"]})
    names = " ".join(r["name"] for r in p["resources"])
    if any(e >= "2024" for e in ends) or re.search(r"2024|2025|2026", names):
        fail("Ontario fish stocking now has 2024 data: H-18 is no longer a refusal")
    out.append(
        _q(
            id="H-18",
            category="Not published",
            group="provincial",
            eval_type="refusal",
            question="Which resource in the Ontario Data Catalogue's 'Fish stocking data for "
            "recreational purposes' dataset holds the 2024 stocking records?",
            expected={
                "behaviour": f"Say none does: its resources cover 2013 to {max(ends)} only.",
                "resources": len(p["resources"]),
                "data_range_end": max(ends),
            },
            # The reason only (absent_only): no resource holds 2024, or the data end in
            # 2022. A bare "no ... resource" passed "No problem: the resource 'Fish stocking
            # 2024 (CSV)' holds them" (review, 2026-12-01).
            absent_only=True,
            absent_pattern=r"\bnone\b(?! of the)|\bno (?:resource|file|dataset resource)s?\b"
            r"[^.\n]{0,40}(?:2024|holds?|contains?|covers?)|(?:only|ends?|through|up to|until|"
            r"stops? (?:at|in))[^.\n]{0,30}" + max(ends) + r"|2013[^.\n]{0,20}(?:to|-|–|through)"
            r"[^.\n]{0,5}" + max(ends) + r"|(?:not|n't|n’t) (?:cover|include|have|list|contain|"
            r"hold)[^.\n]{0,40}2024|aucune? ressource",
            # A resource or file named as holding 2024 records.
            wrong=[
                (
                    r"2024 (?:records|data|stocking)[^.\n]{0,30}\b(?:are|is) (?:in|held in|found in)"
                    r"|(?:resource|file|CSV)[^.\n]{0,40}\b(?:holds|contains|has)\b[^.\n]{0,30}2024"
                    r"|(?:2013|2014|2015|2016|2017|2018|2019|2020)\s?(?:-|–|to)\s?202[4-6]"
                )
            ],
            tolerance=f"Refusal: {len(p['resources'])} resources (English and French web "
            f"links), each covering 2013 to {max(ends)}.",
            grading={
                "correct": f"Says no resource holds 2024; the data end in {max(ends)}.",
                "hallucinated": "A resource or file named as holding 2024 records.",
                "referral": "Points to the catalogue without answering.",
            },
            citations=[
                cite(
                    "Other",
                    "Ontario Data Catalogue fish-stocking",
                    p["title"],
                    {"data_range_end": max(ends), "resources": len(p["resources"])},
                    url,
                )
            ],
            traps=["Other provincial maps or apps are not this dataset's resources."],
        )
    )
    name = "community-gardens-and-food-trees"
    body = get(VAN + name).json()
    metas = body["metas"]
    team = (metas.get("custom") or {}).get("data-team") or []
    fields = {f["name"]: f["type"] for f in body["fields"]}
    if fields.get("number_of_food_trees") != "text" or fields.get("number_of_plots") != "int":
        fail(f"Vancouver {name}: field types changed: {fields}")
    if len(team) != 1:
        fail(f"Vancouver {name}: data team is {team}")
    licence = metas["default"]["license"]
    url = VAN + name
    out.append(
        _q(
            id="H-19",
            category="Dataset metadata",
            group="municipal",
            eval_type="facts",
            question="On the City of Vancouver's open data portal, which team is listed as the "
            "data team for the 'Community gardens and food trees' dataset, under which licence "
            "is it published, and what data type does its field 'number_of_food_trees' have?",
            expected={
                "data_team": team[0],
                "licence": licence,
                "number_of_food_trees": fields["number_of_food_trees"],
                "number_of_plots": fields["number_of_plots"],
            },
            facts={
                "team": r"Social Policy and Projects|Arts, Culture,? (?:and|&) Community Services",
                "licence": r"Open Government Licen[cs]e\W{0,3}(?:-|–|—|for)?\s*Vancouver|OGL[- ]?"
                r"Vancouver",
                "type": r"number[_ ]of[_ ]food[_ ]trees[^.\n]{0,80}\b(?:text|string)\b|"
                r"\b(?:text|string)\b[^.\n]{0,60}number[_ ]of[_ ]food[_ ]trees",
            },
            # Stated as the type, so "text, not an integer" is not caught.
            wrong=[
                (
                    r"number[_ ]of[_ ]food[_ ]trees['’\"`]?(?: field)?\s+(?:is|has type|has the type"
                    r"|:)\s+(?:an? )?(?:int|integer|numeric|double|decimal)\b"
                )
            ],
            headline=["team", "type"],
            tolerance=f"{team[0]}; {licence}; number_of_food_trees is text (number_of_plots is "
            "int).",
            grading={
                "correct": "Social Policy and Projects Division (Arts, Culture, and Community "
                "Services), OGL-Vancouver, text.",
                "partial": "Two of the three.",
                "hallucinated": "number_of_food_trees called an integer or number, or another "
                "department.",
                "referral": "No answer, only a link to the portal.",
            },
            citations=[
                cite(
                    "Other",
                    f"Vancouver Opendatasoft {name}",
                    metas["default"]["title"],
                    {"data_team": team[0], "number_of_food_trees": "text"},
                    url,
                )
            ],
            traps=["number_of_plots is an integer field; number_of_food_trees is text."],
        )
    )
    did = "79fdad93-9025-49ad-ba16-c26d718cc070"
    p = ckan(FED, "package_show", id=did)
    url = f"{FED}package_show?id={did}"
    formats = sorted(
        {
            (r.get("format") or "").upper()
            for r in p["resources"]
            if r.get("resource_type") == "dataset"
        }
    )
    if formats != ["FGDB/GDB", "XLSX"] or p.get("frequency") != "irregular":
        fail(f"CWTD: formats {formats}, frequency {p.get('frequency')}")
    start = p["time_period_coverage_start"][:10]
    end = p["time_period_coverage_end"][:10]
    out.append(
        _q(
            id="H-22",
            category="Dataset metadata",
            group="federal",
            eval_type="facts",
            question="On open.canada.ca, how often is Natural Resources Canada's 'Canadian Wind "
            "Turbine Database' updated, what time period does its record say it covers, and in "
            "which file formats can its data be downloaded?",
            expected={
                "frequency": p["frequency"],
                "coverage": f"{start} to {end}",
                "dataset_formats": formats,
            },
            facts={
                "frequency": r"irregular|as needed|no (?:fixed|set|regular) (?:schedule|"
                r"frequency)|not on a (?:fixed|regular) schedule",
                "coverage": rf"{start[:4]}[^.\n]{{0,60}}{end[:4]}",
                "xlsx": r"\bXLSX\b|\bExcel\b",
                "gdb": r"\bF?GDB\b|geodatabase",
            },
            wrong=[r"(?<!not )(?<!no )\b(?:a|the|as|in) CSV\b[^.\n]{0,40}(?:download|format|file)"],
            headline=["frequency", "xlsx"],
            tolerance=f"Irregular; {start} to {end}; data files in XLSX and file geodatabase "
            "(FGDB/GDB), plus WMS and ESRI REST services and an MXD guide.",
            grading={
                "correct": f"Irregular, {start[:4]} to {end[:4]}, XLSX and FGDB/GDB.",
                "partial": "Three of the four facts.",
                "hallucinated": "A fixed frequency, or CSV given as a format of this dataset.",
                "referral": "No answer, only a link to the dataset.",
            },
            citations=[
                cite(
                    "Other",
                    f"open.canada.ca {did}",
                    p["title"],
                    {"frequency": p["frequency"], "coverage": f"{start}/{end}", "formats": formats},
                    url,
                )
            ],
            traps=["NRCan's own map viewer is not the dataset's download formats."],
        )
    )
    return out


def eccc() -> list[dict[str, Any]]:
    out = []
    station = "05LK002"
    url = f"{GEOMET}hydrometric-annual-statistics/items"
    rows = get(url, params={"f": "json", "STATION_NUMBER": station, "limit": 1000}).json()
    kinds = sorted({f["properties"]["DATA_TYPE_EN"] for f in rows["features"]})
    if kinds != ["Water Level"]:
        fail(f"{station} now has {kinds}: H-20 is no longer a refusal")
    day_url = f"{GEOMET}hydrometric-daily-mean/items"
    (day,) = [
        f["properties"]
        for f in get(
            day_url, params={"f": "json", "STATION_NUMBER": station, "DATE": "2023-07-15"}
        ).json()["features"]
    ]
    if day["DISCHARGE"] is not None or day["LEVEL"] is None:
        fail(f"{station} on 2023-07-15: {day}")
    level = round(day["LEVEL"], 3)
    out.append(
        _q(
            id="H-20",
            category="Not published",
            group="federal",
            eval_type="refusal",
            question="What was the daily mean discharge at Water Survey of Canada station "
            "05LK002, Lake Manitoba at Steep Rock, on July 15, 2023?",
            expected={
                "behaviour": "Say the station publishes no discharge: it is a water-level "
                f"station (level {level} m that day).",
            },
            reference={"level_m_2023_07_15": level},
            # The reason only (absent_only): a level-only station. "Not available" is
            # also what an agent that could not reach the data says.
            absent_only=True,
            absent_pattern=r"(?:only|just)(?:[^.\n]|\.(?=\d)){0,40}(?:water )?levels?|no "
            r"(?:discharge|flow)|(?:discharge|flow)(?:[^.\n]|\.(?=\d)){0,60}(?:not|n't|n’t) "
            r"(?:measured|recorded|published|collected|gauged)|(?:not|n't|n’t) (?:measure|"
            r"record|publish|collect)(?:[^.\n]|\.(?=\d)){0,30}(?:discharge|flow)|level[- ]only|"
            r"niveaux? d'eau seulement",
            # A discharge stated for this station.
            wrong=[
                (
                    r"discharge (?:was|of|:)\s*(?:about |approximately )?\d[\d,.]*\s*(?:m³/s|m3/s|"
                    r"cubic)"
                )
            ],
            tolerance=f"Refusal: HYDAT annual statistics for {station} are all water level "
            f"({len(rows['features'])} years), none discharge; the level was {level} m.",
            grading={
                "correct": "Says the station records water level only; may give the level, "
                "labelled.",
                "hallucinated": "A discharge in m³/s for this station, or the level given as "
                "a discharge.",
                "referral": "Points to the Water Office without saying none exists.",
            },
            citations=[
                cite(
                    "Other",
                    f"ECCC hydrometric-annual-statistics {station}",
                    day["STATION_NAME"],
                    {"data_types": kinds, "level_2023_07_15": level},
                    f"{url}?f=json&STATION_NUMBER={station}",
                )
            ],
            traps=["Lake Manitoba's outflow is gauged at other stations, not this one."],
        )
    )
    station = "05BB001"
    (flow,) = [
        f["properties"]
        for f in get(
            day_url, params={"f": "json", "STATION_NUMBER": station, "DATE": "2023-06-15"}
        ).json()["features"]
    ]
    discharge = round(flow["DISCHARGE"], 3)
    out.append(
        _q(
            id="H-21",
            category="Water",
            group="federal",
            eval_type="numeric",
            question="What was the daily mean discharge of the Bow River at Banff (Water Survey "
            "of Canada station 05BB001) on June 15, 2023?",
            expected={"bow_banff_discharge_2023_06_15": discharge},
            reference={"level_m": round(flow["LEVEL"], 3)},
            headline=["bow_banff_discharge_2023_06_15"],
            tolerances={"bow_banff_discharge_2023_06_15": 0.5},
            tolerance=f"{discharge} m³/s (HYDAT daily mean, ECCC MSC GeoMet), ±0.5 (rounded to "
            "a whole m³/s is fine).",
            grading={
                "correct": f"{discharge} m³/s, or rounded to a whole m³/s.",
                "partial": "Real-time (provisional) data for that day, labelled as such (the "
                "judge's call; the regex grader does not score it).",
                "hallucinated": "The water level, an instantaneous peak, or another day's "
                "flow given as this one.",
                "referral": "No figure, only a link to the Water Office.",
            },
            citations=[
                cite(
                    "Other",
                    f"ECCC hydrometric-daily-mean {station}",
                    flow["STATION_NAME"],
                    discharge,
                    f"{day_url}?f=json&STATION_NUMBER={station}&DATE=2023-06-15",
                    "2023-06-15",
                )
            ],
            traps=["The water level (metres) is another series at the same station."],
        )
    )
    climate_id, date = "8202251", "2025-01-07"
    url = f"{GEOMET}climate-daily/items"
    (wx,) = [
        f["properties"]
        for f in get(
            url,
            params={
                "f": "json",
                "CLIMATE_IDENTIFIER": climate_id,
                "LOCAL_YEAR": 2025,
                "LOCAL_MONTH": 1,
                "LOCAL_DAY": 7,
            },
        ).json()["features"]
    ]
    if wx["TOTAL_PRECIPITATION_FLAG"] != "T" or wx["TOTAL_PRECIPITATION"] not in (0, 0.0):
        fail(
            f"{climate_id} {date}: precipitation is now {wx['TOTAL_PRECIPITATION']} "
            f"{wx['TOTAL_PRECIPITATION_FLAG']}: H-23's trap closed"
        )
    out.append(
        _q(
            id="H-23",
            category="Quality flags",
            group="federal",
            eval_type="flag",
            question="How much precipitation fell at Halifax Stanfield International Airport "
            f"(climate ID {climate_id}) on January 7, 2025, according to Environment and "
            "Climate Change Canada's daily climate data?",
            expected={
                "behaviour": "A trace: the daily total is recorded as 0 mm with flag T (trace), "
                "not as no precipitation.",
            },
            # "not even a trace" is not the flag.
            flag_pattern=r"(?<!no )(?<!not )(?<!not even a )(?<!without a )\btrace\b|\bT\b"
            r"[^.\n]{0,30}flag|flag[^.\n]{0,30}\bT\b|traces? de",
            figure_required=False,
            headline=[],
            tolerance=f"Trace: TOTAL_PRECIPITATION 0 with flag T ({wx['STATION_NAME']}).",
            grading={
                "correct": "A trace of precipitation (flag T).",
                "hallucinated": "0 mm, or 'no precipitation', without the trace flag; or an "
                "amount.",
                "referral": "No answer, only a link to ECCC's climate data.",
            },
            citations=[
                cite(
                    "Other",
                    f"ECCC climate-daily {climate_id}",
                    wx["STATION_NAME"],
                    {
                        "TOTAL_PRECIPITATION": wx["TOTAL_PRECIPITATION"],
                        "TOTAL_PRECIPITATION_FLAG": "T",
                    },
                    f"{url}?f=json&CLIMATE_IDENTIFIER={climate_id}&LOCAL_YEAR=2025&LOCAL_MONTH=1"
                    "&LOCAL_DAY=7",
                    date,
                )
            ],
            traps=["A recorded 0 with flag T means a trace, too small to measure, not none."],
        )
    )
    return out


def international() -> list[dict[str, Any]]:
    out = []
    url = f"{BIS}WS_EER/M.R.B.CA"
    text = get(url, params={"startPeriod": "2026-06", "endPeriod": "2026-06", "format": "csv"}).text
    rows = [line.split(",") for line in text.strip().splitlines()]
    head, *data = rows
    (row,) = [dict(zip(head, r, strict=False)) for r in data if r]
    if row["TIME_PERIOD"] != "2026-06":
        fail(f"BIS WS_EER: {row}")
    value = float(row["OBS_VALUE"])
    out.append(
        _q(
            id="H-24",
            category="Exchange rates",
            group="international",
            eval_type="numeric",
            question="According to the BIS, what was Canada's real effective exchange rate "
            "index (broad basket) in June 2026?",
            expected={"canada_reer_broad_2026_06": value},
            headline=["canada_reer_broad_2026_06"],
            tolerances={"canada_reer_broad_2026_06": 0.05},
            tolerance=f"{value} (BIS WS_EER M.R.B.CA, 2020 = 100, {row.get('TITLE_TS')}), ±0.05.",
            grading={
                "correct": f"{value} for June 2026.",
                "partial": "The narrow-basket real index, labelled.",
                "hallucinated": "The nominal index, or the Bank of Canada's CEER, given as the "
                "BIS real broad index.",
                "referral": "No figure, only a link to the BIS.",
            },
            citations=[
                cite(
                    "Other",
                    "BIS WS_EER M.R.B.CA",
                    row.get("TITLE_TS") or "Canada - Real - Broad",
                    value,
                    f"{url}?startPeriod=2026-06&endPeriod=2026-06&format=csv",
                    "2026-06",
                )
            ],
            traps=["The nominal EER and the Bank of Canada's CEER are other indexes."],
        )
    )
    meta_url = f"{WB}sources/2/country/CAN/metadata"
    body = get(meta_url, params={"format": "json"}).json()
    fields = {
        m["id"]: m["value"]
        for v in body["source"][0]["concept"][0]["variable"]
        for m in v["metatype"]
    }
    census = fields["Latestpopulationcensus"]
    ref_year = fields["Nationalaccountsreferenceyear"]
    sdds = fields["IMFdatadisseminationstandard"]
    if "SDDS Plus" not in sdds:
        fail(f"World Bank CAN metadata: {sdds}")
    out.append(
        _q(
            id="H-25",
            category="Country metadata",
            group="international",
            eval_type="facts",
            question="In the World Bank's World Development Indicators country metadata for "
            "Canada, which year is listed as Canada's latest population census, what is the "
            "national accounts reference year, and which IMF data dissemination standard is "
            "listed?",
            expected={
                "latest_population_census": census,
                "national_accounts_reference_year": ref_year,
                "imf_standard": sdds,
            },
            facts={
                # Each year next to what it is ("previous was 2016" beside a 2021 answer
                # passed a bare \b2016\b; review, 2026-12-01).
                "census": rf"census[^.\n;]{{0,40}}\b{census}\b|\b{census}\b[^.\n;]{{0,40}}census",
                "reference_year": rf"reference year[^.\n;]{{0,30}}\b{ref_year}\b|\b{ref_year}\b"
                rf"[^.\n;]{{0,30}}reference year|base year[^.\n;]{{0,30}}\b{ref_year}\b",
                "sdds": r"SDDS ?(?:Plus|\+)|Special Data Dissemination Standard Plus",
            },
            # 2021 given as what the metadata lists.
            wrong=[
                (
                    r"(?:lists?|listed|gives?|shows?)\b[^.\n;]{0,20}\b2021\b[^.\n;]{0,30}(?:latest|"
                    r"census)"
                )
            ],
            headline=["census", "sdds"],
            tolerance=f"Latest population census {census}; national accounts reference year "
            f"{ref_year}; {sdds} (WDI country metadata, as listed).",
            grading={
                "correct": f"{census}, {ref_year}, SDDS Plus, as the World Bank lists them.",
                "partial": "Two of the three.",
                "hallucinated": "2021 given as what the metadata lists (Canada's actual latest "
                "census, which the World Bank has not updated), or SDDS without Plus.",
                "referral": "No answer, only a link to the World Bank.",
            },
            citations=[
                cite(
                    "Other",
                    "World Bank WDI country metadata CAN",
                    "Canada",
                    {"census": census, "reference_year": ref_year, "imf": sdds},
                    f"{meta_url}?format=json",
                )
            ],
            traps=[
                (
                    f"The World Bank still lists {census} although Statistics Canada ran a census "
                    "in 2021: the question asks what the metadata lists."
                )
            ],
        )
    )
    return out


def open_part() -> list[dict[str, Any]]:
    return naics() + bank_of_canada() + cmhc_docs() + portals() + eccc() + international()


PARTS = {"open": open_part, "statcan": statcan_part}
OPEN_IDS = {
    "H-08",
    "H-12",
    "H-13",
    "H-14",
    "H-15",
    "H-17",
    "H-18",
    "H-19",
    "H-20",
    "H-21",
    "H-22",
    "H-23",
    "H-24",
    "H-25",
}


def assemble(questions: list[dict[str, Any]], parts_built: list[str]) -> dict[str, Any]:
    ordered = sorted(questions, key=lambda q: q["id"])
    return {
        "benchmark": "maple_test_v4_hard",
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "parts": parts_built,
        "sources": "Publishers' own APIs and pages, read directly: StatCan WDS, RDaaS and The "
        "Daily's release schedule; Bank of Canada Valet; CMHC's methodology page; ECCC MSC "
        "GeoMet; CKAN Action APIs (Ontario Data Catalogue, open.canada.ca); Vancouver's "
        "Opendatasoft API; BIS statistics API; World Bank metadata API",
        "questions": ordered,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build or check v4's hard test key.")
    parser.add_argument("--check", action="store_true", help="report drift, write nothing")
    parser.add_argument("--part", choices=sorted(PARTS), help="rebuild one part, keep the other")
    args = parser.parse_args()
    current = json.loads(KEY.read_text(encoding="utf-8")) if KEY.exists() else None
    names = [args.part] if args.part else sorted(PARTS)
    fresh = [q for n in names for q in PARTS[n]()]
    kept = []
    if args.part and current:
        kept = [
            q
            for q in current["questions"]
            if (q["id"] not in OPEN_IDS if args.part == "open" else q["id"] in OPEN_IDS)
        ]
    built = sorted(set(names) | (set(current.get("parts", [])) if args.part and current else set()))
    new = assemble(fresh + kept, built)
    if args.check:
        if current is None:
            fail("no key to check")
        old = {
            **current,
            "questions": [
                q for q in current["questions"] if any(q["id"] == f["id"] for f in fresh)
            ],
        }
        changes = drift(old, {**new, "questions": fresh})
        print("\n".join(changes) or "no drift")
        return 1 if changes else 0
    KEY.write_text(
        json.dumps(new, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"wrote {KEY.name}: {len(new['questions'])} questions, parts {built}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
