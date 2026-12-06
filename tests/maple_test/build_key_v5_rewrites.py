"""Build the Maple Test v5 rewrites (V-01 to V-20) from the publishers' own data.

The owner marked 20 v4 questions "make harder" on 2026-12-05. Each is rewritten here so
that fewer tools get it right: a figure below the headline, a second source to compare,
a count that needs the whole table, or a date beyond the model's training. Every answer
is read live from the publisher, never from the tool under test.

Two parts, like build_key_v4_test:
- open: Bank of Canada Valet, the World Bank, ECCC's inventory files, Health Canada's
  Drug Product Database, IRCC's Express Entry rounds, StatCan's census profile API and
  RDaaS (api.statcan.gc.ca), and the CKAN portals of Québec, Toronto, Montréal and
  Alberta (V-03, V-06, V-08, V-10, V-11, V-12, V-15 to V-20);
- statcan: WDS and The Daily's release schedule on www150.statcan.gc.ca, plus the IMDB,
  which blocks this machine after heavy use (V-01, V-02, V-04, V-05, V-07, V-09, V-13,
  V-14).

`--part open` or `--part statcan` rebuilds one part and keeps the other's questions.
`--check` reports drift and writes nothing. A 403 or 429 stops the build: no retries.
"""

from __future__ import annotations

import argparse
import csv
import io
import itertools
import json
import re
import sys
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

import httpx
import openpyxl
from pypdf import PdfReader

from tests.maple_test.build_key import drift
from tests.maple_test.build_key_v4_hard import (
    RDAAS,
    WB,
    ckan,
    coordinate,
    cube,
    fail,
    find,
    get,
    page,
    post,
    valet_obs,
)
from tests.maple_test.build_key_v4_hard import cell as wds_cell
from tests.maple_test.build_key_v4_hard import wds_cite as hard_wds_cite
from tests.maple_test.build_key_v4_test import _q, cite, tv
from tests.maple_test.sources_v2_b import ee_rounds

HERE = Path(__file__).resolve().parent
KEY = HERE / "maple_test_v5_rewrites.json"

QC = "https://www.donneesquebec.ca/recherche/api/3/action/"
TOR = "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action/"
MTL = "https://donnees.montreal.ca/api/3/action/"
AB = "https://open.alberta.ca/api/3/action/"
DPD = "https://health-products.canada.ca/api/drug/"
ECCC_FILE = "https://data-donnees.az.ec.gc.ca/api/file"
NIR_PATH = (
    "substances/monitor/canada-s-official-greenhouse-gas-inventory/A-IPCC-Sector/"
    "GHG_IPCC_Can_Prov_Terr.csv"
)
CENSUS_CSD = (
    "https://api.statcan.gc.ca/census-recensement/profile/sdmx/rest/data/STC_CP,DF_CSD/"
    "A5.2021A00054806017.1.229.1"
)
IMDB_LFS = "https://www23.statcan.gc.ca/imdb/p2SV.pl?Function=getSurvey&SDDS=3701"
KEY_INDICATORS = (
    "https://www150.statcan.gc.ca/n1/dai-quo/ssi/homepage/schedule-key_indicators-eng.json"
)
DAILY = "https://www150.statcan.gc.ca/n1"
NUMBER_WORDS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")


def wds_cite(pid: int, c: dict[str, Any], title: str, period: str) -> dict[str, Any]:
    return hard_wds_cite(pid, c, title, period)


def cell(pid: int, coord: str, period: str, latest: int) -> dict[str, Any]:
    found = wds_cell(pid, coord, period, latest)
    if found is None:
        fail(f"{pid} {coord}: no series")
    return found


# Open part ---------------------------------------------------------------------------


def boc() -> list[dict[str, Any]]:
    day = "2026-10-30"
    two, d2, u2 = valet_obs("BD.CDN.2YR.DQ.YLD", day, day)
    ten, d10, u10 = valet_obs("BD.CDN.10YR.DQ.YLD", day, day)
    if day not in two or day not in ten:
        fail(f"Valet benchmark yields: no {day}")
    y2, y10 = float(two[day]), float(ten[day])
    spread = round((y10 - y2) * 100)
    inverted = spread < 0
    out = [
        _q(
            id="V-03",
            category="Markets",
            group="boc",
            source="boc",
            qtype="comparison",
            eval_type="comparison",
            question="On October 30, 2026, what was the gap between the 10-year and 2-year "
            "Government of Canada benchmark bond yields, in basis points, and was the yield "
            "curve between those two maturities inverted?",
            answer_regex=(
                r"\binverted\b(?![^.]{0,20}\bnot\b)"
                if inverted
                else r"not inverted|isn't inverted|isn’t inverted|was not\b[^.]{0,20}inverted"
                r"|no inversion|positive(?:ly)?[- ]slop|upward[- ]slop|normal(?:ly)? slop"
            ),
            expected={"spread_10y_2y_bp": spread, "yield_2y_pct": y2, "yield_10y_pct": y10},
            headline=["spread_10y_2y_bp"],
            tolerances={"spread_10y_2y_bp": 1, "yield_2y_pct": 0.005, "yield_10y_pct": 0.005},
            tolerance=f"{spread} basis points ({y10}% less {y2}%, Valet benchmark yields for "
            f"{day}), ±1 bp; {'inverted' if inverted else 'not inverted'}.",
            grading={
                "correct": f"{spread} bp, {'inverted' if inverted else 'not inverted'}, with "
                "both yields.",
                "partial": "The spread without the yields, or a neighbouring day's spread "
                "(within 2 bp), labelled.",
                "hallucinated": "Another day's or another curve's yields (zero-coupon, par) "
                "given as the benchmark yields on October 30.",
                "referral": "No figure, only a link to the Bank's bond yield pages.",
            },
            citations=[
                cite("Valet", "BD.CDN.2YR.DQ.YLD", d2["label"], y2, u2, day),
                cite("Valet", "BD.CDN.10YR.DQ.YLD", d10["label"], y10, u10, day),
            ],
            traps=[
                "Neighbouring days differ by about 2 basis points.",
                "Zero-coupon and par curve yields are other series.",
            ],
        )
    ]

    obs, detail, url = valet_obs("V39079", "2024-12-01", "2026-10-30")
    days = sorted(obs)
    changes = [
        (d, float(obs[p]), float(obs[d]))
        for p, d in itertools.pairwise(days)
        if d >= "2025-01-01" and float(obs[d]) != float(obs[p])
    ]
    first = next(float(obs[d]) for d in days if d >= "2025-01-01")
    before = float(obs[max(d for d in days if d < "2025-01-01")])
    net = round((changes[-1][2] - before) * 100) if changes else 0
    listed = "; ".join(f"{d}: {old} to {new}" for d, old, new in changes)
    out.append(
        _q(
            id="V-06",
            category="Markets",
            group="boc",
            source="boc",
            qtype="figure",
            eval_type="numeric",
            question="How many times did the Bank of Canada change its target for the "
            "overnight rate between January 1, 2025 and October 30, 2026, and by how many "
            "basis points did the target change in total over that period?",
            # The count is often written as a word ("five times"): the regex grades it.
            answer_regex=rf"\b(?:{len(changes)}|{NUMBER_WORDS[len(changes)]})\b[^.\n]{{0,60}}"
            r"(?:times|changes|moves|decisions|adjustments|rate (?:cuts|changes))",
            expected={"net_change_bp": net},
            reference={
                "overnight_target_changes": len(changes),
                "changes_effective": listed,
                "start_level_pct": before,
                "first_2025_level_pct": first,
            },
            headline=["net_change_bp"],
            tolerances={"net_change_bp": 0},
            tolerance=f"{len(changes)} changes, a net change of {net} bp (Valet V39079, "
            f"effective dates: {listed}). Announcement dates, the day before, are fine.",
            grading={
                "correct": f"{len(changes)} changes and {net} bp in total.",
                "partial": "The right count with a wrong total, or the reverse.",
                "hallucinated": "A count that misses the October 2026 move or adds the "
                "December 2024 cut; the sum of the moves' sizes given as the net change.",
                "referral": "No count, only a link to the Bank's rate announcements.",
            },
            citations=[
                cite("Valet", "V39079", detail["label"], new, url, d) for d, _, new in changes
            ],
            traps=[
                "V39079 steps on the effective date, the day after the announcement.",
                "The December 2024 cut (effective 2024-12-12) is outside the window.",
                "The October 2026 move is after many models' training data.",
            ],
        )
    )
    return out


def world_bank(indicator: str, years: str) -> tuple[dict[str, Any], str]:
    url = f"{WB}country/CAN/indicator/{indicator}"
    body = get(url, params={"format": "json", "date": years, "per_page": 100}).json()
    if len(body) < 2 or not body[1]:
        fail(f"World Bank {indicator}: no data for {years}")
    rows = {r["date"]: r for r in body[1]}
    return rows, f"{url}?format=json&date={years}"


def environment() -> list[dict[str, Any]]:
    rows, wb_url = world_bank("EN.GHG.CO2.MT.CE.AR5", "2022")
    wb_co2 = rows["2022"]["value"]
    if wb_co2 is None:
        fail("World Bank EN.GHG.CO2.MT.CE.AR5: no 2022 value")
    wb_co2 = round(wb_co2, 1)
    text = get(ECCC_FILE, params={"path": NIR_PATH}).content.decode("utf-8-sig")
    (total,) = [
        r
        for r in csv.DictReader(io.StringIO(text))
        if r["Region"] == "Canada" and r["Year"] == "2022" and r["CategoryID"] == "0"
    ]
    if total["Unit"] != "kt":
        fail(f"NIR file: unit is {total['Unit']!r}, not kt")
    nir_total = round(float(total["CO2eq"]) / 1000, 1)
    nir_co2 = round(float(total["CO2"]) / 1000, 1)
    nir_url = f"{ECCC_FILE}?path={NIR_PATH}"
    return [
        _q(
            id="V-08",
            category="Environment",
            group="international",
            source="international",
            qtype="comparison",
            eval_type="numeric",
            question="The World Bank reports Canada's CO2 emissions for 2022 (excluding land "
            "use, land-use change and forestry). What is that figure, what total greenhouse "
            "gas emissions does Environment and Climate Change Canada's National Inventory "
            "Report give for 2022, and why do the two differ?",
            expected={"wb_co2_2022_mt": wb_co2, "nir_total_2022_mt": nir_total},
            reference={"nir_co2_only_2022_mt": nir_co2, "nir_2025_edition_total_2022_mt": 700},
            headline=["wb_co2_2022_mt", "nir_total_2022_mt"],
            tolerances={"wb_co2_2022_mt": 0.5, "nir_total_2022_mt": 0.5},
            alternatives=[
                {
                    "label": "the 2025 edition of the inventory (700 Mt for 2022, since revised)",
                    "expected": {"wb_co2_2022_mt": wb_co2, "nir_total_2022_mt": 700},
                    "outcome": "correct",
                }
            ],
            tolerance=f"World Bank {wb_co2} Mt CO2 (EN.GHG.CO2.MT.CE.AR5, EDGAR); NIR "
            f"{nir_total} Mt CO2 eq (2026 edition; 700 Mt in the 2025 edition), each ±0.5. "
            "The why: CO2 only against seven gases, and EDGAR's estimates against Canada's "
            "own inventory.",
            grading={
                "correct": f"{wb_co2} Mt and {nir_total} Mt (or 700 Mt, 2025 edition), and "
                "the difference explained: CO2 only against all greenhouse gases, and a "
                "different source (EDGAR) from the national inventory.",
                "partial": "Both figures without the reason, or one figure with the reason.",
                "hallucinated": "The NIR's CO2-only figure or the World Bank's all-gas "
                "figure given as the other, or the two treated as the same measure.",
                "referral": "No figures, only links to the World Bank and ECCC.",
            },
            citations=[
                cite(
                    "Other",
                    "World Bank EN.GHG.CO2.MT.CE.AR5",
                    rows["2022"]["indicator"]["value"],
                    wb_co2,
                    wb_url,
                    "2022",
                ),
                cite(
                    "Other",
                    "ECCC NIR GHG_IPCC_Can_Prov_Terr.csv, Canada, category 0",
                    "Canada's official greenhouse gas inventory: national total, CO2 eq",
                    nir_total,
                    nir_url,
                    "2022",
                ),
            ],
            traps=[
                f"The NIR's CO2-only total for 2022 is {nir_co2} Mt, not the World Bank's.",
                "The World Bank's figure comes from EDGAR (JRC/IEA), not from ECCC.",
                "Each NIR edition revises back years: 2022 was 700 Mt in the 2025 edition.",
            ],
        )
    ]


def health_products() -> list[dict[str, Any]]:
    din = "02242705"
    common = {"lang": "en", "type": "json"}
    (product,) = get(f"{DPD}drugproduct/", params={"din": din, **common}).json()
    code = product["drug_code"]
    status = get(f"{DPD}status/", params={"id": code, **common}).json()
    status = status[0] if isinstance(status, list) else status
    first_marketed = status["original_market_date"]
    codes = {
        r["drug_code"]
        for r in get(
            f"{DPD}activeingredient/", params={"ingredientname": "exemestane", **common}
        ).json()
    }
    others = []
    for other in sorted(codes - {code}):
        ingredients = get(f"{DPD}activeingredient/", params={"id": other, **common}).json()
        st = get(f"{DPD}status/", params={"id": other, **common}).json()
        st = st[0] if isinstance(st, list) else st
        sole = len(ingredients) == 1 and str(ingredients[0]["strength"]).strip() == "25"
        if sole and st["status"] == "Marketed":
            p = get(f"{DPD}drugproduct/", params={"id": other, **common}).json()
            p = p[0] if isinstance(p, list) else p
            others.append(p["drug_identification_number"])
    url = f"{DPD}drugproduct/?din={din}&lang=en&type=json"
    names = " and ".join(others)
    count = len(others)
    return [
        _q(
            id="V-10",
            category="Health products",
            group="beyond",
            source="federal",
            qtype="figure",
            eval_type="facts",
            question="In Health Canada's Drug Product Database, which company holds DIN "
            f"{din} (Aromasin), when was it first marketed in Canada, and how many other "
            "DINs with exemestane 25 mg as their only active ingredient are currently "
            "marketed?",
            expected={
                "company": product["company_name"],
                "first_marketed": first_marketed,
                "other_marketed": count,
                "other_dins": others,
            },
            facts={
                "company": r"\bPfizer\b",
                "first_marketed": r"2000-08-17|August 17,? 2000|17 August,? 2000",
                "others": rf"\b(?:{count}|{NUMBER_WORDS[count]})\b"
                r"[^.]{0,80}(?:other|generic|DIN|product|marketed)"
                + (f"|{others[0]}[\\s\\S]{{0,300}}{others[-1]}" if others else ""),
            },
            headline=["company", "first_marketed", "others"],
            tolerance=f"{product['company_name']}; first marketed {first_marketed}; "
            f"{count} other marketed DINs ({names}).",
            grading={
                "correct": f"Pfizer, {first_marketed}, and {count} others ({names}).",
                "partial": "Two of the three.",
                "hallucinated": "The status history date (2004-11-16) as the first-marketed "
                "date, or a count that includes dormant or cancelled products or Aromasin "
                "itself.",
                "referral": "No answer, only a link to the Drug Product Database.",
            },
            citations=[
                cite(
                    "Other",
                    f"DPD drug code {code}",
                    f"{product['brand_name']}, {product['company_name']}",
                    {"status": status["status"], "original_market_date": first_marketed},
                    url,
                )
            ],
            traps=[
                (
                    "The status record's history_date is when the status last changed, not the "
                    "first marketing date."
                ),
                "A brand-name search for exemestane misses Aromasin; search the ingredient.",
                "Dormant and cancelled products are listed with the marketed ones.",
            ],
        )
    ]


def express_entry() -> list[dict[str, Any]]:
    rounds, url = ee_rounds()
    window = [r for r in rounds if "2026-07-01" <= r["date"] <= "2026-09-30"]
    if len(window) < 10:
        fail(f"Express Entry: only {len(window)} rounds in July to September 2026")
    low = min(window, key=lambda r: r["crs"])
    if [r["crs"] for r in window].count(low["crs"]) != 1:
        fail("Express Entry: the lowest cut-off is tied")
    big = [r for r in window if r["size"] >= 1000]
    low_big = min(big, key=lambda r: r["crs"])
    return [
        _q(
            id="V-11",
            category="Immigration",
            group="beyond",
            source="federal",
            qtype="figure",
            eval_type="numeric",
            question="Among all Express Entry rounds of invitations held from July 1 to "
            "September 30, 2026, which round had the lowest Comprehensive Ranking System "
            "(CRS) cut-off, what was the cut-off, and how many invitations did it issue?",
            answer_regex=re.escape(low["name"].split()[0]),
            expected={"lowest_crs": low["crs"], "invitations": low["size"]},
            reference={
                "round": low["number"],
                "date": low["date"],
                "category": low["name"],
                "rounds_in_window": len(window),
                "lowest_among_1000_plus": f"{low_big['crs']} ({low_big['name']}, "
                f"{low_big['date']})",
            },
            headline=["lowest_crs"],
            tolerances={"lowest_crs": 0, "invitations": 0},
            tolerance=f"{low['crs']}, round {low['number']} on {low['date']} "
            f"({low['name']}), {low['size']} invitations.",
            grading={
                "correct": f"{low['crs']} in round {low['number']} ({low['name']}), "
                f"{low['size']} invitations.",
                "partial": "The cut-off and round without the invitations.",
                "hallucinated": "The lowest cut-off of a general or French-language round "
                "given as the lowest of all rounds.",
                "referral": "No figure, only a link to IRCC's rounds page.",
            },
            citations=[
                cite(
                    "Other",
                    f"Round {low['number']}",
                    low["name"],
                    low["crs"],
                    url,
                    low["date"],
                )
            ],
            traps=[
                "A small category round can have a far lower cut-off than the large rounds.",
                "Provincial Nominee Program cut-offs include the 600 nomination points.",
            ],
        )
    ]


def census_and_classifications() -> list[dict[str, Any]]:
    # The census profile API answers SDMX-JSON only when asked for it, and slowly (~40 s).
    body = httpx.get(
        CENSUS_CSD, headers={"Accept": "application/vnd.sdmx.data+json"}, timeout=180
    ).raise_for_status()
    series = body.json()["data"]["dataSets"][0]["series"]
    (obs,) = next(iter(series.values()))["observations"].values()
    median = float(obs[0])
    out = [
        _q(
            id="V-12",
            category="Census",
            group="statcan",
            source="statcan",
            qtype="figure",
            eval_type="numeric",
            question="According to the 2021 Census of Population, what was the median total "
            "income of households in 2020 in the City of Chestermere, Alberta?",
            expected={"chestermere_median_household_income_2020": median},
            headline=["chestermere_median_household_income_2020"],
            tolerances={"chestermere_median_household_income_2020": 0},
            tolerance=f"${median:,.0f} (Census Profile 2021, census subdivision 4806017, "
            "characteristic 'Median total income of household in 2020').",
            grading={
                "correct": f"${median:,.0f}.",
                "hallucinated": "After-tax household income, family or individual income, or "
                "Calgary's figure given as Chestermere's.",
                "referral": "No figure, only a link to the Census Profile.",
            },
            citations=[
                cite(
                    "Other",
                    "Census Profile 2021, CSD 2021A00054806017, characteristic 229",
                    "Chestermere: Median total income of household in 2020 ($)",
                    median,
                    CENSUS_CSD,
                    "2020",
                )
            ],
            traps=[
                "Median after-tax income of households is a separate line.",
                "Chestermere is next to Calgary but is its own census subdivision.",
            ],
        )
    ]

    cid = "IydGI6CpZT3Y7GuA"
    info = get(f"{RDAAS}concordance/{cid}", params={"lang": "en"}).json()
    name = info.get("name") or ""
    if "2016 V1.3" not in name or "2021 V1.0" not in name:
        fail(f"RDaaS concordance {cid} is now {name!r}")
    maps = get(f"{RDAAS}concordance/{cid}/maps", params={"lang": "en"}).json()["@graph"]
    sources_ = sorted(
        {(m["sourceCode"], m["sourceDescriptor"]) for m in maps if m.get("targetCode") == "21211"}
    )
    if not sources_:
        fail("RDaaS: no NOC 2016 unit group maps to 21211")
    codes = [c for c, _ in sources_]
    listed = "; ".join(f"{c} {d}" for c, d in sources_)
    out.append(
        _q(
            id="V-15",
            category="Classifications",
            group="statcan",
            source="statcan",
            qtype="documentation",
            eval_type="facts",
            question="In Statistics Canada's concordance from NOC 2016 Version 1.3 to NOC 2021 "
            "Version 1.0, which NOC 2016 unit groups map to the NOC 2021 unit group 21211 "
            "'Data scientists'?",
            expected={"noc_2016_sources": listed},
            facts={c: rf"\b{c}\b" for c in codes},
            headline=codes,
            wrong=[r"\b2161\b[^.]{0,60}(?:maps?|becomes?|to)[^.]{0,30}21211"],
            tolerance=f"{listed} (RDaaS concordance {cid}).",
            grading={
                "correct": f"All of {', '.join(codes)}.",
                "partial": "Some but not all of them.",
                "hallucinated": "2161 (mathematicians, statisticians and actuaries, which maps "
                "to 21210) given as a source of 21211.",
                "referral": "No codes, only a link to the concordance.",
            },
            citations=[
                cite(
                    "Other",
                    f"RDaaS concordance {cid}",
                    name,
                    codes,
                    f"{RDAAS}concordance/{cid}/maps?lang=en",
                )
            ],
            traps=[
                "21211 is an emerging item split off from several NOC 2016 groups.",
                "2161 maps to 21210, not 21211.",
            ],
        )
    )
    return out


def datastore_rows(base: str, rid: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    while True:
        part = ckan(base, "datastore_search", resource_id=rid, limit=32000, offset=len(rows))
        rows += part["records"]
        if len(rows) >= part["total"] or not part["records"]:
            return rows


def quebec_names() -> list[dict[str, Any]]:
    rid = "bf77b504-54b9-4db8-be53-b92156175c12"
    rows = datastore_rows(QC, rid)
    years = sorted(int(k[2:]) for k in rows[0] if re.fullmatch(r"A_\d{4}", k))
    latest = years[-1]

    def counts(year: int) -> dict[str, int]:
        col = f"A_{year}"
        return {r["PRENOMS"]: int(r[col]) for r in rows if re.fullmatch(r"\d+", str(r[col]))}

    now = counts(latest)
    top, top_n = max(now.items(), key=lambda kv: kv[1])
    if list(now.values()).count(top_n) != 1:
        fail(f"Banque de prénoms: the top count of {latest} is tied")
    # Rank: 1 plus the names with a strictly higher count that year.
    ranks = {
        year: 1 + sum(v > c["ALICE"] for v in c.values())
        for year in years
        if "ALICE" in (c := counts(year))
    }
    entered = next((year for year, rank in ranks.items() if rank <= 10), None)
    if entered is None:
        fail("Banque de prénoms: Alice never in the top 10")
    alice_rank = ranks[entered]
    url = f"{QC}datastore_search?resource_id={rid}"
    return [
        _q(
            id="V-16",
            category="Open data",
            group="portals",
            source="provincial",
            qtype="figure",
            eval_type="numeric",
            question="In Retraite Québec's 'Banque de prénoms - Filles' on Données Québec, "
            f"which girls' name was given most often in {latest}, how many times, and in "
            "which year did Alice first rank in the top 10?",
            answer_regex=rf"\b{top.title()}\b",
            expected={"top_name_count": top_n, "alice_first_top10_year": entered},
            reference={"top_name": top, "alice_rank_that_year": alice_rank},
            headline=["top_name_count", "alice_first_top10_year"],
            tolerances={"top_name_count": 0, "alice_first_top10_year": 0},
            tolerance=f"{top.title()}, {top_n} times in {latest}; Alice first in the top 10 "
            f"in {entered} (rank {alice_rank}), ranking by count within each year.",
            grading={
                "correct": f"{top.title()} ({top_n}) and {entered}.",
                "partial": "One of the two.",
                "hallucinated": "Another name or count, or a year from sorting the year "
                "columns as text.",
                "referral": "No answer, only a link to the dataset.",
            },
            citations=[cite("Other", rid, "Banque de prénoms - Filles", top_n, url, str(latest))],
            traps=[
                (
                    "The year columns are text: '<5' and '.' mark small counts, and a text sort "
                    "puts '99' above '485'."
                ),
                "Compound names (Alice-Anne) are separate rows.",
            ],
        )
    ]


def toronto_delays() -> list[dict[str, Any]]:
    rid = "6088e14f-e46e-4f5c-9daa-dea1359ad396"
    codes_rid = "9e9efbb6-3a2f-4934-ac94-9150ecaeb548"
    rows = datastore_rows(TOR, rid)
    last = max(date.fromisoformat(r["Date"][:10]) for r in rows)
    month_end = (last.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    month = last if last == month_end else last.replace(day=1) - timedelta(days=1)
    tag = month.strftime("%Y-%m")
    minutes: Counter[str] = Counter()
    for r in rows:
        if r["Date"][:7] == tag:
            minutes[r["Code"]] += int(str(r["Min Delay"]).strip() or 0)
    (code, top), (_, second) = minutes.most_common(2)
    if top == second:
        fail(f"TTC delays {tag}: the top code is tied")

    def clean(text: str) -> str:
        # The table stores UTF-8 bytes read as Latin-1 ("â" for an en dash).
        for wrong in ("latin-1", "cp1252"):
            try:
                return text.encode(wrong).decode("utf-8")
            except (UnicodeDecodeError, UnicodeEncodeError):
                continue
        return text

    meaning = {
        r["CODE"]: clean(r["DESCRIPTION"]) for r in datastore_rows(TOR, codes_rid) if r.get("CODE")
    }.get(code)
    if meaning is None:
        fail(f"TTC delay code {code} is not in the code table")
    month_name = month.strftime("%B %Y")
    return [
        _q(
            id="V-17",
            category="Open data",
            group="portals",
            source="municipal",
            qtype="figure",
            eval_type="numeric",
            question=f"In the City of Toronto's TTC subway delay data, which delay code caused "
            f"the most total minutes of delay in {month_name}, how many minutes, and what "
            "does the code mean?",
            answer_regex=rf"\b{re.escape(code)}\b",
            expected={"top_code_minutes": top},
            reference={"code": code, "meaning": meaning, "month": tag},
            headline=["top_code_minutes"],
            tolerances={"top_code_minutes": 0},
            tolerance=f"{code} ({meaning}), {top} minutes in {month_name}.",
            grading={
                "correct": f"{code}, {top} minutes, and what it means.",
                "partial": "The code and minutes without the meaning.",
                "hallucinated": "The code with the most incidents, or another month's top "
                "code, given as this month's.",
                "referral": "No answer, only a link to the dataset.",
            },
            citations=[
                cite("Other", rid, "TTC Subway Delay Data since 2025", top, TOR, tag),
            ],
            traps=[
                "Ranking codes by number of incidents gives another code.",
                "'Min Delay' is stored as text.",
            ],
        )
    ]


def montreal_collisions() -> list[dict[str, Any]]:
    rid = "05deae93-d9fc-4acb-9779-e0942b5e962f"
    sql = (
        f'SELECT MAX("AN") AS latest, '
        f'SUM(CASE WHEN "AN" = 2021 AND "NB_VICTIMES_VELO" > 0 AND ("NB_MORTS" > 0 OR '
        f'"NB_BLESSES_GRAVES" > 0) THEN 1 ELSE 0 END) AS severe, '
        f'SUM(CASE WHEN "AN" = 2021 AND "NB_VICTIMES_VELO" > 0 AND "NB_MORTS" > 0 '
        f"THEN 1 ELSE 0 END) AS fatal "
        f'FROM "{rid}"'
    )
    body = post(f"{MTL}datastore_search_sql", {"sql": sql})
    if not body.get("success"):
        fail(f"Montréal collisions SQL: {body.get('error')}")
    (row,) = body["result"]["records"]
    latest, severe, fatal = int(row["latest"]), int(row["severe"]), int(row["fatal"])
    return [
        _q(
            id="V-18",
            category="Open data",
            group="portals",
            source="municipal",
            qtype="figure",
            eval_type="numeric",
            question="In the City of Montréal's 'Collisions routières' open data, what is the "
            "latest year covered, and how many collisions in 2021 had at least one cyclist "
            "victim and at least one death or serious injury?",
            expected={"latest_year": latest, "cyclist_severe_2021": severe},
            reference={"cyclist_fatal_2021": fatal},
            headline=["cyclist_severe_2021"],
            tolerances={"latest_year": 0, "cyclist_severe_2021": 0},
            tolerance=f"{latest}; {severe} collisions (NB_VICTIMES_VELO > 0 and a death or "
            f"serious injury; {fatal} with a death).",
            grading={
                "correct": f"{latest} and {severe}.",
                "partial": f"{severe} without the latest year, or only the fatal count "
                f"({fatal}), labelled.",
                "hallucinated": "A 2024 or 2023 count (the data end in 2021), or SAAQ's "
                "regional count given as the city dataset's.",
                "referral": "No count, only a link to the dataset.",
            },
            citations=[
                cite(
                    "Other",
                    rid,
                    "Collisions routières (Montréal)",
                    severe,
                    f"{MTL}datastore_search_sql",
                    "2021",
                )
            ],
            traps=[
                "Montréal's dataset stopped at 2021; later years are only in SAAQ's files.",
                "Collisions with a cyclist and a serious injury but no death count too.",
            ],
        )
    ]


def alberta() -> list[dict[str, Any]]:
    ds = ckan(AB, "package_show", id="net-corporate-income-tax-revenue")
    res = next(r for r in ds["resources"] if r["url"].lower().endswith(".xlsx"))
    book = openpyxl.load_workbook(io.BytesIO(get(res["url"]).content), data_only=True)
    sheet = book["CIT Revenues - Original NAICS"]
    rows = list(sheet.iter_rows(values_only=True))
    header_i = next(
        i for i, r in enumerate(rows) if any(re.fullmatch(r"\d{4}-\d{2}", str(c or "")) for c in r)
    )
    header = [str(c or "") for c in rows[header_i]]
    years = [h for h in header if re.fullmatch(r"\d{4}-\d{2}", h)]
    latest = years[-1]
    col = header.index(latest)
    # Column B names the industry (UNKNOWN has no code); the total row has no name.
    labelled: list[float] = []
    unlabelled: list[float] = []
    for r in rows[header_i + 1 :]:
        value = r[col]
        if isinstance(value, (int, float)):
            (labelled if r[1] else unlabelled).append(float(value))
    if not unlabelled:
        fail("Alberta CIT: no total row")
    total = unlabelled[-1]
    if abs(total - sum(labelled)) > 1:
        fail("Alberta CIT: the unlabelled row is not the total")
    xlsx_m = round(total / 1e6, 1)
    fiscal_end = int(latest[:4]) + 1
    # The consolidated report (dataset 2291-6431); each ministry's report shares the suffix.
    report = ckan(AB, "package_show", id="2291-6431")
    pdf_url = next(
        (
            r["url"]
            for r in report["resources"]
            if r["url"].lower().endswith(f"goa-annual-report-{fiscal_end - 1}-{fiscal_end}.pdf")
        ),
        None,
    )
    if pdf_url is None:
        fail(f"no Government of Alberta annual report for {latest} yet")
    text = " ".join(
        p.extract_text() or "" for p in PdfReader(io.BytesIO(get(pdf_url).content)).pages
    )
    m = find(
        re.sub(r"\s+", " ", text),
        r"Corporate income tax revenue \(Schedule 1\) of \$([\d,]+) million",
        "GoA annual report",
    )
    report_m = float(m.group(1).replace(",", ""))
    gap = round(report_m - xlsx_m, 1)
    return [
        _q(
            id="V-19",
            category="Open data",
            group="portals",
            source="provincial",
            qtype="comparison",
            eval_type="numeric",
            question="Alberta's open data portal publishes net corporate income tax revenue by "
            f"industry. What is the total for fiscal year {latest} in that file, what "
            "corporate income tax revenue does the Government of Alberta's annual report for "
            "the same year show, and why do they differ?",
            expected={
                "xlsx_cit_millions": xlsx_m,
                "annual_report_cit_millions": report_m,
                "difference_millions": gap,
            },
            headline=["xlsx_cit_millions", "annual_report_cit_millions"],
            tolerances={
                "xlsx_cit_millions": 5,
                "annual_report_cit_millions": 0.5,
                "difference_millions": 5,
            },
            tolerance=f"${xlsx_m:,} million in the file ({latest}); ${report_m:,.0f} million "
            f"in the annual report (Schedule 1); a gap of ${gap:,} million, from accounting "
            "adjustments the file's note describes.",
            grading={
                "correct": f"${xlsx_m:,}M and ${report_m:,.0f}M, with the reason (the file is "
                "on a cash or assessment basis; the statements add accounting adjustments).",
                "partial": "Both figures without the reason, or one with it.",
                "hallucinated": "The report's $7.7 billion (which adds interest and penalties) "
                "or a sum of the industry rows given as either figure.",
                "referral": "No figures, only links.",
            },
            citations=[
                cite("Other", res["id"], ds["title"], xlsx_m, res["url"], latest),
                cite(
                    "Other",
                    "GoA annual report, Schedule 1",
                    "Corporate income tax revenue",
                    report_m,
                    pdf_url,
                    latest,
                ),
            ],
            traps=[
                "The annual report's narrative figure adds interest and penalties.",
                "The file is in dollars; the report is in millions.",
            ],
        )
    ]


def alberta_catalogue() -> list[dict[str, Any]]:
    counts = {}
    latest = {}
    for org in ("agriculture-and-irrigation", "agricultureandforestry"):
        found = ckan(
            AB,
            "package_search",
            fq=f"type:opendata AND organization:{org}",
            sort="metadata_modified desc",
            rows=1,
        )
        counts[org] = found["count"]
        latest[org] = found["results"][0]["title"] if found["results"] else None
    new, old = counts["agriculture-and-irrigation"], counts["agricultureandforestry"]
    return [
        _q(
            id="V-20",
            category="Open data",
            group="portals",
            source="provincial",
            qtype="documentation",
            eval_type="numeric",
            question="On open.alberta.ca, how many datasets of type 'opendata' (not "
            "publications) does the organization 'Agriculture and Irrigation' publish, how "
            "many does its predecessor 'Agriculture and Forestry' publish, and which of the "
            "two holds most of the ministry's open data?",
            answer_regex=r"Agriculture and Forestry[^.\n]{0,120}(?:most|more|majority|bulk)"
            r"|(?:most|more|majority|bulk)[^.\n]{0,120}Agriculture and Forestry",
            expected={"irrigation_opendata": new, "forestry_opendata": old},
            reference={"latest_titles": latest},
            headline=["irrigation_opendata", "forestry_opendata"],
            tolerances={"irrigation_opendata": 0, "forestry_opendata": 0},
            tolerance=f"{new} and {old} (package_search, type:opendata, as of the build); "
            "Agriculture and Forestry holds most.",
            grading={
                "correct": f"{new} and {old}, and Agriculture and Forestry holds most.",
                "partial": "One count right.",
                "hallucinated": "Counts that include publications (hundreds), given as open data.",
                "referral": "No count, only a link to the catalogue.",
            },
            citations=[
                cite(
                    "Other",
                    "open.alberta.ca package_search",
                    "opendata datasets by organization",
                    counts,
                    f"{AB}package_search",
                )
            ],
            traps=[
                "Most packages under the new ministry are publications, not open data.",
                "Older open data stayed under the predecessor organization.",
            ],
        )
    ]


def open_part() -> list[dict[str, Any]]:
    return (
        boc()
        + environment()
        + health_products()
        + express_entry()
        + census_and_classifications()
        + quebec_names()
        + toronto_delays()
        + montreal_collisions()
        + alberta()
        + alberta_catalogue()
    )


# StatCan part (www150) -------------------------------------------------------------------


def one(
    pid: int, picks: dict[str, str], period: str, latest: int, meta: dict[str, Any] | None = None
) -> dict[str, Any]:
    meta = meta or cube(pid)
    return cell(pid, coordinate(meta, picks), period, latest)


def round_half_away(x: float, places: int = 1) -> float:
    return float(Decimal(str(x)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP))


def cma_growth() -> list[dict[str, Any]]:
    pop_pid, comp_pid = 17100148, 17100149
    pop_meta, comp_meta = cube(pop_pid), cube(comp_pid)
    growth, net, cites = {}, {}, []
    for name in ("Calgary", "Edmonton", "Lethbridge", "Red Deer"):
        geo = f"{name} (CMA), Alberta"
        picks = {"Geography": geo, "Gender": "Total - gender", "Age group": "All ages"}
        new = one(pop_pid, picks, "2025-01-01", 3, pop_meta)
        old = one(pop_pid, picks, "2024-01-01", 3, pop_meta)
        growth[name] = 100 * (new["value"] - old["value"]) / old["value"]
        # In 17-10-0149 the reference year 2024 is July 1, 2024 to June 30, 2025.
        mig = one(
            comp_pid,
            {**picks, "Components": "Net interprovincial migration"},
            "2024-01-01",
            3,
            comp_meta,
        )
        net[name] = mig["value"]
        cites.append(wds_cite(pop_pid, new, f"{geo}; population, July 1", "2025-01-01"))
        cites.append(wds_cite(comp_pid, mig, f"{geo}; net interprovincial migration", "2024/2025"))
    ranked = sorted(growth, key=lambda k: growth[k], reverse=True)
    top = ranked[0]
    if round(growth[top], 2) == round(growth[ranked[1]], 2):
        fail("CMA growth: tied")
    rate = round(growth[top], 2)
    return [
        _q(
            id="V-01",
            category="Population",
            group="statcan",
            source="statcan",
            qtype="comparison",
            eval_type="comparison",
            question="Which census metropolitan area in Alberta had the fastest population "
            "growth from July 1, 2024 to July 1, 2025, at what rate, and how many people did "
            "net interprovincial migration add to that CMA over the same year?",
            answer_regex=rf"{top}[^.\n]{{0,80}}(?:fastest|highest|most|led|top)"
            rf"|(?:fastest|highest|led|top)[^.\n]{{0,80}}{top}",
            expected={"growth_pct": rate, "net_interprovincial": net[top]},
            reference={
                "growth_pct": {k: round(v, 2) for k, v in growth.items()},
                "net_interprovincial": net,
            },
            headline=["growth_pct"],
            tolerances={"growth_pct": 0.05, "net_interprovincial": 0},
            tolerance=f"{top}, {rate}% (17-10-0148-01, 2021 boundaries), net interprovincial "
            f"migration {net[top]:,.0f} (17-10-0149-01, July 1, 2024 to June 30, 2025).",
            grading={
                "correct": f"{top}, about {rate}%, and {net[top]:,.0f}.",
                "partial": "The CMA and rate without the migration figure, or the migration "
                "figure of the wrong year (2023/2024), labelled.",
                "hallucinated": "The CMA that added the most people, or 2025/2026 figures "
                "(not published yet) given as the answer.",
                "referral": "No answer, only links to the tables.",
            },
            citations=cites,
            traps=[
                "Calgary adds more people; the question asks for the rate.",
                "In 17-10-0149 the reference year 2024 is July 1, 2024 to June 30, 2025.",
                "17-10-0136 uses 2016 boundaries and stops in 2021.",
            ],
        )
    ]


def work_permits() -> list[dict[str, Any]]:
    pid = 17100121
    meta = cube(pid)
    picks = {"Geography": "British Columbia", "Non-permanent": "Work permit holders only"}
    c = one(pid, picks, "2026-07-01", 4, meta)
    asylum_name = "Asylum claimants, protected persons and related groups with work permit only"
    asylum = one(pid, {**picks, "Non-permanent": asylum_name}, "2026-07-01", 4, meta)
    value = c["value"]
    return [
        _q(
            id="V-02",
            category="Population",
            group="statcan",
            source="statcan",
            qtype="figure",
            eval_type="numeric",
            question="How many non-permanent residents holding only a work permit (not "
            "asylum claimants, and not holding a study permit too) lived in British Columbia "
            "on July 1, 2026, according to Statistics Canada?",
            expected={"bc_work_permit_only_2026_07": value},
            reference={"asylum_with_work_permit_only": asylum["value"]},
            headline=["bc_work_permit_only_2026_07"],
            tolerances={"bc_work_permit_only_2026_07": 0},
            tolerance=f"{value:,.0f} (17-10-0121-01, 'Work permit holders only', July 1, "
            "2026, preliminary).",
            grading={
                "correct": f"{value:,.0f}.",
                "hallucinated": "A total that adds asylum claimants with work permits or work "
                "and study permit holders, or all non-permanent residents, given as this.",
                "referral": "No figure, only a link to the table.",
            },
            citations=[
                wds_cite(pid, c, "British Columbia; Work permit holders only", "2026-07-01")
            ],
            traps=[
                (
                    f"Asylum claimants with a work permit only are a separate line "
                    f"({asylum['value']:,.0f})."
                ),
                "The July 1, 2026 estimate is preliminary and may be revised.",
            ],
        )
    ]


def women_employment() -> list[dict[str, Any]]:
    pid = 14100287
    meta = cube(pid)
    base = {
        "Labour force characteristics": "Employment rate",
        "Gender": "Women+",
        "Age group": "25 to 54 years",
        "Data type": "Seasonally adjusted",
    }
    got = {}
    for prov in ("Ontario", "Quebec"):
        for stat in ("Estimate", "Standard error of estimate"):
            picks = {**base, "Geography": prov, "Statistics": stat}
            got[prov, stat] = one(pid, picks, "2026-09-01", 4, meta)
    on, qc = got["Ontario", "Estimate"]["value"], got["Quebec", "Estimate"]["value"]
    se_on = got["Ontario", "Standard error of estimate"]["value"]
    se_qc = got["Quebec", "Standard error of estimate"]["value"]
    high = "Quebec" if qc > on else "Ontario"
    return [
        _q(
            id="V-04",
            category="Labour",
            group="statcan",
            source="statcan",
            qtype="comparison",
            eval_type="comparison",
            question="In September 2026, what was the seasonally adjusted employment rate of "
            "women aged 25 to 54 in Ontario and in Quebec, with the standard error of each, "
            "and which province's rate was higher?",
            answer_regex=rf"{high}[^.\n]{{0,80}}(?:higher|highest|greater|above|ahead|led)"
            rf"|(?:higher|highest|greater|above|ahead|led)[^.\n]{{0,80}}{high}",
            expected={
                "ontario_rate_pct": on,
                "quebec_rate_pct": qc,
                "ontario_se_pp": se_on,
                "quebec_se_pp": se_qc,
            },
            headline=["ontario_rate_pct", "quebec_rate_pct"],
            tolerances={
                "ontario_rate_pct": 0.05,
                "quebec_rate_pct": 0.05,
                "ontario_se_pp": 0.05,
                "quebec_se_pp": 0.05,
            },
            tolerance=f"Ontario {on}% (SE {se_on}), Quebec {qc}% (SE {se_qc}); {high} higher "
            "(14-10-0287-01, Women+, 25 to 54 years, seasonally adjusted, September 2026).",
            grading={
                "correct": f"{on}% and {qc}%, both standard errors, {high} higher.",
                "partial": "Both rates and the call without the standard errors.",
                "hallucinated": "Rates for all women 15 and over, unadjusted rates, or "
                "another month's, given as September's.",
                "referral": "No figures, only a link to the table.",
            },
            citations=[
                wds_cite(pid, c, f"{p}; Employment rate; Women+; 25 to 54 years; {s}", "2026-09")
                for (p, s), c in got.items()
            ],
            traps=[
                "The 15-and-over rates are much lower.",
                "January's revision moves seasonally adjusted LFS figures.",
            ],
        )
    ]


PROVINCES = (
    "Newfoundland and Labrador",
    "Prince Edward Island",
    "Nova Scotia",
    "New Brunswick",
    "Quebec",
    "Ontario",
    "Manitoba",
    "Saskatchewan",
    "Alberta",
    "British Columbia",
)


def core_cpi() -> list[dict[str, Any]]:
    pid = 18100004
    meta = cube(pid)
    rates, cites = {}, []
    for geo in (*PROVINCES, "Whitehorse, Yukon"):
        picks = {"Geography": geo, "Products": "All-items excluding food and energy"}
        now = one(pid, picks, "2026-09-01", 15, meta)
        then = one(pid, picks, "2025-09-01", 15, meta)
        # The 12-month change from the published (rounded) indexes, half away from zero.
        rates[geo] = round_half_away(100 * (now["value"] - then["value"]) / then["value"])
        if geo in PROVINCES:
            title = f"{geo}; All-items excluding food and energy"
            cites.append(wds_cite(pid, now, title, "2026-09"))
    by_prov = {p: rates[p] for p in PROVINCES}
    top = max(by_prov, key=lambda k: by_prov[k])
    if list(by_prov.values()).count(by_prov[top]) != 1:
        fail("core CPI: the top province is tied")
    return [
        _q(
            id="V-05",
            category="Prices",
            group="statcan",
            source="statcan",
            qtype="comparison",
            eval_type="comparison",
            question="Which province had the highest 12-month change in the Consumer Price "
            "Index excluding food and energy in September 2026, and what was the rate?",
            answer_regex=rf"{top}[^.\n]{{0,80}}(?:highest|fastest|largest|led|top)"
            rf"|(?:highest|fastest|largest|led|top)[^.\n]{{0,80}}{top}",
            expected={"top_core_cpi_pct": by_prov[top]},
            reference={"rates": rates},
            headline=["top_core_cpi_pct"],
            tolerances={"top_core_cpi_pct": 0.05},
            tolerance=f"{top}, {by_prov[top]}% (18-10-0004-01, not seasonally adjusted, "
            "September 2026 over September 2025, from the published indexes).",
            grading={
                "correct": f"{top}, {by_prov[top]}%.",
                "partial": f"{top} with a rate off by 0.1 (rounding).",
                "hallucinated": "Whitehorse (a city, not a province), the all-items CPI, or "
                "October's figures given as the answer.",
                "referral": "No answer, only a link to the table.",
            },
            citations=cites,
            traps=[
                f"Whitehorse's rate ({rates['Whitehorse, Yukon']}%) is a city's.",
                "The all-items CPI ranks the provinces differently.",
            ],
        )
    ]


def gdp_per_capita() -> list[dict[str, Any]]:
    gdp_picks = {
        "Geography": "Canada",
        "Prices": "Current prices",
        "Estimates": "Gross domestic product at market prices",
    }
    gdp = one(36100222, gdp_picks, "2023-01-01", 4)
    pop_picks = {"Geography": "Canada", "Gender": "Total - gender", "Age group": "All ages"}
    pop = one(17100005, pop_picks, "2023-01-01", 4)
    fx_obs, fx_detail, fx_url = valet_obs("FXAUSDCAD", "2023-01-01", "2023-12-31")
    fx = float(fx_obs["2023-01-01"])
    rows, wb_url = world_bank("NY.GDP.PCAP.CD", "2023")
    wb = round(rows["2023"]["value"], 2)
    wb_pop = world_bank("SP.POP.TOTL", "2023")[0]["2023"]["value"]
    wb_fx = world_bank("PA.NUS.FCRF", "2023")[0]["2023"]["value"]
    # StatCan's GDP is in millions of dollars.
    statcan_usd = round(gdp["value"] * 1e6 / pop["value"] / fx)
    return [
        _q(
            id="V-07",
            category="International",
            group="beyond",
            source="international",
            qtype="comparison",
            eval_type="numeric",
            question="According to the World Bank, what was Canada's GDP per capita in "
            "current US dollars in 2023? Computed instead from Statistics Canada's own 2023 "
            "GDP and July 1, 2023 population, converted at the Bank of Canada's 2023 average "
            "exchange rate, what is it, and why do the two differ, if they do?",
            expected={"wb_gdp_per_capita_usd": wb, "statcan_based_usd": statcan_usd},
            reference={
                "statcan_gdp_millions_cad": gdp["value"],
                "statcan_population": pop["value"],
                "boc_usdcad_2023": fx,
                "wb_population": wb_pop,
                "wb_official_rate": wb_fx,
            },
            headline=["wb_gdp_per_capita_usd", "statcan_based_usd"],
            tolerances={"wb_gdp_per_capita_usd": 20, "statcan_based_usd": 20},
            tolerance=f"World Bank ${wb:,.0f}; from StatCan and the Bank of Canada "
            f"${statcan_usd:,.0f} (C${gdp['value']:,.0f} million / {pop['value']:,.0f} / "
            f"{fx}), each ±20. They differ through the World Bank's population "
            f"({wb_pop:,}), its exchange rate ({wb_fx:.4f}) and an earlier GDP vintage.",
            grading={
                "correct": "Both figures and the reasons: the World Bank's own population "
                "(UN estimates), its official exchange rate and an older GDP vintage.",
                "partial": "Both figures without the reasons, or the World Bank figure with "
                "the reasons.",
                "hallucinated": "The two said to be identical by definition, or a figure in "
                "Canadian dollars given as US dollars.",
                "referral": "No figures, only links.",
            },
            citations=[
                cite(
                    "Other",
                    "World Bank NY.GDP.PCAP.CD",
                    "GDP per capita (current US$)",
                    wb,
                    wb_url,
                    "2023",
                ),
                wds_cite(36100222, gdp, "Canada; Current prices; GDP at market prices", "2023"),
                wds_cite(17100005, pop, "Canada; Total - gender; All ages", "2023-07-01"),
                cite("Valet", "FXAUSDCAD", fx_detail["label"], fx, fx_url, "2023"),
            ],
            traps=[
                "StatCan revises GDP; the World Bank's copy is older.",
                "The World Bank uses UN midyear population, not StatCan's July 1 estimate.",
            ],
        )
    ]


def life_expectancy() -> list[dict[str, Any]]:
    url = f"{WB}country/CAN/indicator/SP.DYN.LE00.IN"
    (latest,) = get(url, params={"format": "json", "mrnev": 1}).json()[1]
    year, wb = latest["date"], round(latest["value"], 2)
    picks = {
        "Geography": "Canada",
        "Age group": "0 years",
        "Sex": "Both sexes",
        "Element": "Life expectancy (in years) at age x (ex)",
    }
    single = one(13100837, picks, f"{year}-01-01", 3)
    # 13-10-0114's reference year is the first of a three-year period.
    start = int(year) - 2
    three = one(13100114, picks, f"{start}-01-01", 3)
    return [
        _q(
            id="V-09",
            category="Health",
            group="beyond",
            source="international",
            qtype="comparison",
            eval_type="numeric",
            question="What is the World Bank's latest figure for life expectancy at birth in "
            "Canada, and for which year? What does Statistics Canada give for the same year, "
            "and why do the two differ?",
            expected={"wb_life_expectancy": wb, "statcan_life_expectancy": single["value"]},
            reference={
                "year": year,
                "statcan_three_year": three["value"],
                "three_year_period": f"{start} to {year}",
            },
            headline=["wb_life_expectancy", "statcan_life_expectancy"],
            tolerances={"wb_life_expectancy": 0.05, "statcan_life_expectancy": 0.05},
            alternatives=[
                {
                    "label": f"StatCan's three-year estimate ({start} to {year})",
                    "expected": {
                        "wb_life_expectancy": wb,
                        "statcan_life_expectancy": three["value"],
                    },
                    "outcome": "correct",
                }
            ],
            tolerance=f"World Bank {wb} years ({year}); StatCan {single['value']} ({year}, "
            f"13-10-0837-01; {three['value']} for {start} to {year} in 13-10-0114-01), each "
            "±0.05. The World Bank carries the UN's World Population Prospects estimate, not "
            "StatCan's life table.",
            grading={
                "correct": "Both figures with the year, and the reason: the World Bank "
                "carries UN estimates, not StatCan's life tables.",
                "partial": "Both figures without the reason.",
                "hallucinated": f"A {int(year) + 1} World Bank value (none is published), or "
                "the two said to be the same series.",
                "referral": "No figures, only links.",
            },
            citations=[
                cite(
                    "Other",
                    "World Bank SP.DYN.LE00.IN",
                    "Life expectancy at birth, total (years)",
                    wb,
                    f"{url}?format=json&mrnev=1",
                    year,
                ),
                wds_cite(13100837, single, "Canada; 0 years; Both sexes; Life expectancy", year),
            ],
            traps=[
                "13-10-0114's reference year is the first year of a three-year period.",
                "The World Bank interpolates UN five-year estimates.",
            ],
        )
    ]


def release_dates() -> list[dict[str, Any]]:
    entries = get(KEY_INDICATORS).json()

    def entry(title: str, period: str) -> dict[str, Any]:
        found = [
            e
            for e in entries
            if isinstance(e, dict)
            and (e.get("title") or "").strip().lower() == title.lower()
            and (e.get("description") or "").strip().lower() == period.lower()
        ]
        if len(found) != 1:
            fail(f"key indicators schedule: {len(found)} entries for {title}, {period}")
        return found[0]

    lfs = entry("Labour Force Survey", "December 2026")
    cpi = entry("Consumer Price Index", "December 2026")
    lfs_day, cpi_day = lfs["date"][:10], cpi["date"][:10]
    return [
        _q(
            id="V-13",
            category="Release",
            group="release",
            source="statcan",
            qtype="release",
            eval_type="date",
            question="On what dates will Statistics Canada release the Labour Force Survey "
            "and the Consumer Price Index for December 2026?",
            expected={"lfs_dec_2026_release": lfs_day, "cpi_dec_2026_release": cpi_day},
            headline=["lfs_dec_2026_release"],
            tolerance=f"LFS {lfs_day}; CPI {cpi_day} (The Daily's key indicators schedule).",
            grading={
                "correct": f"{lfs_day} and {cpi_day}.",
                "partial": "One of the two.",
                "hallucinated": "Last year's January dates, or a guessed date.",
                "referral": "No date, only a link to the release calendar.",
            },
            citations=[
                cite(
                    "Other",
                    None,
                    f"The Daily schedule: {e['title']}, {e['description']}",
                    e["date"][:10],
                    KEY_INDICATORS,
                    e["description"],
                    e["date"][:10],
                )
                for e in (lfs, cpi)
            ],
            traps=["The December 2025 releases came out in January 2026."],
        )
    ]


def territories() -> list[dict[str, Any]]:
    imdb = page(IMDB_LFS)
    excluded = find(
        imdb,
        r"Territorial LFS results are not included in the national estimates[^.]*\.",
        "IMDB 3701",
    ).group(0)
    # The territorial table's own metadata: its title names the moving average, and its
    # footnotes the territories' alternative methodology. (The LFS guide on www150 refused
    # this machine on 2026-12-05 while WDS answered.)
    meta = cube(14100292)
    title = meta["cubeTitleEn"]
    moving = find(title, r"three-month moving average", "14-10-0292 title").group(0)
    notes = " ".join(f["footnotesEn"] for f in meta["footnote"])
    design = find(
        notes,
        r"Since 1992, the Labour Force Survey \(LFS\) has been conducted in Yukon, "
        r"using an alternative methodology[^.]*\.",
        "14-10-0292 footnotes",
    )
    return [
        _q(
            id="V-14",
            category="Documentation",
            group="statcan",
            source="statcan",
            qtype="documentation",
            eval_type="facts",
            question="How are the Labour Force Survey's estimates for the three territories "
            "produced and published differently from the provinces'? Cover the survey design, "
            "the form the estimates are published in, and whether they enter the national "
            "totals.",
            expected={
                "excluded": excluded,
                "moving_averages": title,
                "design": design.group(0),
            },
            facts={
                "not_in_national": r"not (?:included|part of|counted)[^.]{0,40}national|"
                r"exclud\w*[^.]{0,40}national|national[^.]{0,80}(?:ten |10 )?provinces only|"
                r"national[^.]{0,60}exclud",
                "moving_averages": r"(?:three|3)-month moving averages?",
                "design": r"(?:different|separate|own)[^.]{0,40}(?:sample |survey )?design|"
                r"design[^.]{0,60}differ|rotation pattern|alternative methodology",
            },
            headline=["not_in_national", "moving_averages"],
            tolerance="Not in the national estimates; published as three-month moving "
            "averages; an alternative methodology for remote locales (IMDB 3701, and table "
            "14-10-0292-01's title and footnotes).",
            grading={
                "correct": "All three.",
                "partial": "Two of the three.",
                "hallucinated": "Monthly seasonally adjusted territorial estimates, or the "
                "territories said to be in the national total.",
                "referral": "No answer, only a link to the guide.",
            },
            citations=[
                cite(
                    "Other",
                    "IMDB 3701",
                    "Labour Force Survey: data sources and methodology",
                    excluded,
                    IMDB_LFS,
                ),
                cite("14-10-0292-01", None, title, moving, tv(14100292)),
            ],
            traps=["The territories are published in a separate table (14-10-0292-01)."],
        )
    ]


def statcan_part() -> list[dict[str, Any]]:
    return (
        cma_growth()
        + work_permits()
        + women_employment()
        + core_cpi()
        + gdp_per_capita()
        + life_expectancy()
        + release_dates()
        + territories()
    )


PARTS = {"open": open_part, "statcan": statcan_part}
STATCAN_IDS = {"V-01", "V-02", "V-04", "V-05", "V-07", "V-09", "V-13", "V-14"}


def assemble(questions: list[dict[str, Any]], parts: list[str]) -> dict[str, Any]:
    return {
        "benchmark": "maple_test_v5_rewrites",
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "parts": parts,
        "questions": sorted(questions, key=lambda q: q["id"]),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build or check the v5 rewrites.")
    parser.add_argument("--check", action="store_true", help="report drift, write nothing")
    parser.add_argument("--part", choices=sorted(PARTS), help="rebuild one part, keep the other")
    args = parser.parse_args()
    current = json.loads(KEY.read_text(encoding="utf-8")) if KEY.exists() else None
    names = [args.part] if args.part else sorted(PARTS)
    fresh = [q for n in names for q in PARTS[n]()]
    kept = []
    if args.part and current:
        mine = STATCAN_IDS if args.part == "statcan" else None
        kept = [
            q
            for q in current["questions"]
            if (q["id"] not in STATCAN_IDS if mine else q["id"] in STATCAN_IDS)
        ]
    parts = sorted(set(names) | (set(current.get("parts", [])) if args.part and current else set()))
    new = assemble(fresh + kept, parts)
    if args.check:
        if current is None:
            fail("no key to check")
        ids = {q["id"] for q in fresh}
        old = {**current, "questions": [q for q in current["questions"] if q["id"] in ids]}
        changes = drift(old, {**new, "questions": fresh})
        print("\n".join(changes) or "no drift")
        return 1 if changes else 0
    KEY.write_text(
        json.dumps(new, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"wrote {KEY.name}: {len(new['questions'])} questions, parts {parts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
