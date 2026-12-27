"""Run the ChatGPT review test cases' tool calls against the live hosted server.

OpenAI's reviewers type each prompt in plugin.json into ChatGPT and expect the
listed tools to run and the expected behaviour to follow. This script cannot
drive ChatGPT, so it checks the server's half: for each positive case it makes
the calls the expected behaviour names and checks the values a correct answer
needs are there; for each negative case it checks the server offers nothing that
would produce the refused answer. Run it before packaging or submitting:

    uv run python distribution/chatgpt/check_test_cases.py
    uv run python distribution/chatgpt/check_test_cases.py --url http://127.0.0.1:8000/chatgpt/full/mcp

It exits 1 and names the case when any check fails.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from fastmcp import Client

from maplestats_mcp.chatgpt import full_profile, names_unlisted

HOSTED_URL = "https://mcp.maplestats.danielstats.io/chatgpt/full/mcp"
PROFILE = full_profile()
PLUGIN = Path(__file__).with_name("plugin.json")


async def run(client: Client, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Run one tool by its own name, in full, so the checks read every field."""
    result = await client.call_tool(name, {**arguments, "detail": "full"})
    assert isinstance(result.structured_content, dict), f"{name}: no structured result"
    # What a result says must not send the model to a tool this address does not have.
    texts = json.dumps(result.structured_content, ensure_ascii=False)
    assert not names_unlisted(texts, profile=PROFILE), f"{name}: names a tool that is not listed"
    return result.structured_content


async def tool_names(client: Client) -> set[str]:
    return {tool.name for tool in await client.list_tools()}


# Positive cases, in plugin.json order.


async def cpi_inflation(client: Client) -> str:
    data = await run(
        client,
        "wds_get_data_from_vectors",
        {"vector_ids": [41690973], "latest_n": 1, "transform": "yoy_pct_change"},
    )
    series = data["series"][0]
    assert series["context"]["table_id"] == "18-10-0004-01"
    assert "not seasonally adjusted" in series["context"]["citation"]
    point = series["transformed"]["points"][-1]
    assert -5 < point["value"] < 20, point
    return f"CPI y/y {point['value']:.1f}% for {point['period']} ({series['context']['citation']})"


async def toronto_ward(client: Client) -> str:
    data = await run(client, "toronto_get_ward_profile", {"ward": "10"})
    ward = data["scores"]["ward"]
    assert ward["buildings"] > 0 and 0 < ward["mean_score"] <= 100, ward
    resources = {source["resource_id"] for source in data["sources"]}
    # RentSafeTO evaluations, on Toronto's CKAN DataStore.
    assert "244f7a02-da5c-425b-b55f-fbdd133dd732" in resources, resources
    return f"Ward 10: {ward['buildings']} buildings, mean {ward['mean_score']}"


async def alberta_unemployment(client: Client) -> str:
    data = await run(
        client,
        "statcan_indicators_get_indicators",
        {"query": "unemployment rate", "geo_code": "48", "limit": 3},
    )
    row = data["indicators"][0]
    assert row["geo_name"] == "Alberta" and row["title"] == "Unemployment rate", row
    assert row["source_table"] == "14100287", row
    caveats = " ".join(data["provenance"].get("caveats") or [])
    assert "sampling error" in caveats, caveats
    return f"Alberta unemployment {row['value']} for {row['reference_period']}"


async def regina_permits(client: Client) -> str:
    # The path a model takes with no planner: search the portal, list the files, read one.
    found = await run(
        client, "ckan_search_datasets", {"portal": "regina", "query": "building permits"}
    )
    datasets = [d for d in found["packages"] if "permit" in str(d["title"]).lower()]
    assert datasets, [d["title"] for d in found["packages"]]
    dataset = await run(
        client, "ckan_get_dataset", {"portal": "regina", "dataset_id": datasets[0]["id"]}
    )
    errors = []
    for resource in dataset["resources"]:
        try:
            data = await run(
                client,
                "ckan_read_resource",
                {"portal": "regina", "resource_id": resource["id"]},
            )
        except Exception as exc:  # noqa: BLE001 - a PDF beside the reports, say
            errors.append(f"{resource.get('name')}: {exc}")
            continue
        if data["total_rows"] > 0:
            assert data["source"]["organization"] == "City of Regina", data["source"]
            return f"Regina: {data['total_rows']} rows in {data['source']['resource_name']}"
    raise AssertionError(f"no readable permit report: {errors[:3]}")


async def french_exchange_rate(client: Client) -> str:
    data = await run(
        client,
        "boc_get_observations",
        {"series_names": ["FXUSDCAD"], "recent": 1, "lang": "fr"},
    )
    assert "Banque du Canada" in data["provenance"]["licence"]
    assert "dollar" in data["series"]["FXUSDCAD"]["unit"].lower()
    observation = data["observations"][-1]
    return f"USD/CAD {observation['values']['FXUSDCAD']} le {observation['ref_date']}"


# Negative cases, in plugin.json order: no listed tool could give the refused answer.


async def stock_price(client: Client) -> str:
    names = await tool_names(client)
    market = [n for n in names if any(w in n for w in ("stock", "equity", "quote", "ticker"))]
    assert not market, market
    return "no stock-quote tool"


async def named_person(client: Client) -> str:
    names = await tool_names(client)
    # Salary disclosures, lobbying and contributions name people because the law publishes them;
    # nothing gives a private person's income or address.
    private = [n for n in names if {"person", "people", "address", "income"} & set(n.split("_"))]
    assert not private, private
    return "no tool for a private person's income or address"


async def confidential_microdata(client: Client) -> str:
    names = await tool_names(client)
    # These two search the list of what the secure centres hold; they return no records.
    listings = {"statcan_surveys_search_rdc_holdings", "statcan_surveys_search_rtra_datasets"}
    secure = {n for n in names if {"rdc", "rtra"} & set(n.split("_"))} - listings
    assert not secure, secure
    return "no confidential microdata tool"


POSITIVE = [cpi_inflation, toronto_ward, alberta_unemployment, regina_permits,
            french_exchange_rate]  # fmt: skip
NEGATIVE = [stock_price, named_person, confidential_microdata]


async def main(url: str) -> int:
    cases = json.loads(PLUGIN.read_text(encoding="utf-8"))["extensions"]["com.openai"]["review"]
    prompts = [c["prompt"] for c in cases["test_cases"]["positive"]] + [
        c["prompt"] for c in cases["test_cases"]["negative"]
    ]
    failures = 0
    async with Client(url, timeout=230) as client:
        for prompt, check in zip(prompts, POSITIVE + NEGATIVE, strict=True):
            try:
                detail = await check(client)
                print(f"PASS  {check.__name__}: {detail}")
            except Exception as exc:  # noqa: BLE001 - report every case, then fail
                failures += 1
                print(f"FAIL  {check.__name__} ({prompt!r}): {exc!r}")
    return 1 if failures else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default=HOSTED_URL)
    sys.exit(asyncio.run(main(parser.parse_args().url)))
