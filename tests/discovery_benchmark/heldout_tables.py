# ============================================================
# Held-out set: is the right StatCan table found, not only the right tool?
# Author: Daniel Sanchez
# Purpose: Ask data_search and wds_search_cubes (live) for the 19 held-out
#     questions that name a StatCan table breakdown, with the topic words a
#     client would pass, and record the table numbers each returns in order.
# Inputs:  tests/discovery_benchmark/heldout.json; live StatCan and portals
# Outputs: heldout_tables.json beside this file (top 10 per question); scores on stdout
# ============================================================
"""`uv run python -m tests.discovery_benchmark.heldout_tables` (needs the network)."""

from __future__ import annotations

import asyncio
import csv
import io
import json
from pathlib import Path

from fastmcp import Client

from maplestats_mcp.server import mcp

HERE = Path(__file__).parent

# Written before either tool was run, one string per question, given to both tools.
TOPIC_WORDS = {
    "contents-en-01": "unemployment by immigrant status",
    "contents-en-02": "employment by Indigenous group",
    "contents-en-03": "consumer price index child care",
    "contents-en-04": "police-reported crime by violation",
    "contents-en-05": "causes of death",
    "contents-en-06": "population estimates by age and sex",
    "contents-en-07": "housing starts by dwelling type",
    "contents-en-08": "income by family type",
    "contents-en-09": "low income seniors children",
    "contents-en-10": "wages by industry part-time",
    "contents-en-11": "tuition fees by field of study",
    "contents-en-12": "electricity generation by type",
    "contents-fr-01": "chômage selon le statut d'immigrant",
    "contents-fr-02": "emploi selon le groupe autochtone",
    "contents-fr-03": "crimes par type d'infraction",
    "contents-fr-04": "causes de décès",
    "contents-fr-05": "salaire horaire par industrie temps partiel",
    "contents-fr-06": "revenu selon le type de famille",
    "contents-fr-07": "production d'électricité par type",
}


# Judged after the run, from the dimensions of every StatCan table either tool put in
# its top five (one AI session's judgement). A question's tables answer it as asked.
IMMIGRANT = {"14100083", "98100309"}
INDIGENOUS = {"14100365", "14100469", "14100104", "41100051", "41100052"}
CRIME = {"35100177"}  # 35100212/213 cover violent crime only: not counted
DEATHS = {"13100394", "13100141", "13100142", "13100143", "13100144", "13100145"}
WAGES = {"14100064"}
FAMILY = {f"111000{n}" for n in ("09", "12", "13", "14", "17", "22")} | {"11100190", "11100191"}
RELEVANT = {
    "contents-en-01": IMMIGRANT,
    "contents-en-02": INDIGENOUS,
    "contents-en-03": {"18100004", "18100005", "18100006"},
    "contents-en-04": CRIME,
    "contents-en-05": DEATHS,
    "contents-en-06": {"17100005"},
    "contents-en-07": {"34100135", "34100137", "34100148", "34100152"},
    "contents-en-08": FAMILY,
    "contents-en-09": {"11100135"},
    "contents-en-10": WAGES,
    "contents-en-11": {f"3710{n}" for n in ("0003", "0004", "0005", "0006", "0120", "0222")},
    "contents-en-12": {"25100015"},
    "contents-fr-01": IMMIGRANT,
    "contents-fr-02": INDIGENOUS,
    "contents-fr-03": CRIME,
    "contents-fr-04": DEATHS,
    "contents-fr-05": WAGES,
    "contents-fr-06": FAMILY,
    "contents-fr-07": {"25100015"},
}
# A portal copy of a table counts when its title starts like the table's (English or French
# title as the federal CKAN portal lists it).
MIRROR_TITLES = {
    "14100083": "Labour force characteristics by immigrant status",
    "14100104": "Employment by Indigenous group and occupation",
    "14100365": "Labour force characteristics by region and detailed Indigenous group",
    "17100005": "Population estimates on July 1st, by age and sex",
    "11100135": "Low income statistics by age",
    "14100064": "Employee wages by industry",
    "35100177": "Incident-based crime statistics",
}


def top_hits(body: dict) -> list[dict]:
    """The first ten rows of either tool's result, as source, id and title."""
    rows = body.get("results") or body.get("cubes") or []
    if isinstance(rows, dict):  # call_tool sends six or more rows as CSV text
        rows = list(csv.DictReader(io.StringIO(rows["csv"].lstrip("\ufeff"))))
    return [
        {
            "source": row.get("source", "statcan"),
            "id": str(row.get("id") or row.get("product_id")),
            "title": row.get("title") or row.get("title_en") or "",
        }
        for row in rows[:10]
    ]


def rank_of(question: str, hits: list[dict]) -> int | None:
    wanted = RELEVANT[question]
    titles = tuple(MIRROR_TITLES[t] for t in wanted if t in MIRROR_TITLES)
    for position, hit in enumerate(hits, start=1):
        if hit["id"] in wanted or (titles and hit["title"].startswith(titles)):
            return position
    return None


def score(records: list[dict]) -> None:
    for name in ("data_search", "wds_search_cubes"):
        ranks = [rank_of(r["id"], r[name]) for r in records]
        recall = [sum(bool(x) and x <= k for x in ranks) / len(ranks) for k in (1, 5, 10)]
        mrr = sum(1 / x for x in ranks if x) / len(ranks)
        missed = [r["id"] for r, x in zip(records, ranks, strict=True) if not x or x > 5]
        print(
            f"{name}: n={len(ranks)} R@1={recall[0]:.2f} R@5={recall[1]:.2f} "
            f"R@10={recall[2]:.2f} MRR={mrr:.2f} missed@5={missed}"
        )


async def ask(client: Client, name: str, arguments: dict) -> dict:
    result = await client.call_tool("call_tool", {"name": name, "arguments": arguments})
    body = result.structured_content or {}
    return body.get("result", body)


async def main() -> None:
    rows = json.loads((HERE / "heldout.json").read_text(encoding="utf-8"))
    out = []
    async with Client(mcp) as client:
        for row in rows:
            words = TOPIC_WORDS.get(row["id"])
            if words is None:
                continue
            record = {"id": row["id"], "lang": row["lang"], "words": words}
            calls = {
                "data_search": {"query": words, "lang": row["lang"], "timeout_seconds": 30},
                "wds_search_cubes": {"query": words, "lang": row["lang"]},
            }
            for name, arguments in calls.items():
                try:
                    record[name] = top_hits(await ask(client, name, arguments))
                except Exception as exc:  # noqa: BLE001 - a failed call finds nothing
                    record[name] = []
                    record[f"{name}_error"] = str(exc)[:200]
            out.append(record)
    (HERE / "heldout_tables.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    score(out)


if __name__ == "__main__":
    asyncio.run(main())
