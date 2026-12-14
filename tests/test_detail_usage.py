"""The counts that say how results are read: mode, size range, cut results, full after brief."""

from __future__ import annotations

import json

from fastmcp import Client, FastMCP

from maplestats_mcp.shared.detail_usage import (
    BUCKET_NAMES,
    DetailUsage,
    bucket_for,
    call_mode,
)
from maplestats_mcp.shared.response_budget import ResponseBudgetMiddleware
from maplestats_mcp.shared.usage import UsageMiddleware, UsageStats


def test_a_call_tool_call_is_brief_unless_it_asks_for_full() -> None:
    assert call_mode("call_tool", {"name": "x", "arguments": {}}) == "brief"
    assert call_mode("call_tool", {"name": "x", "detail": "full"}) == "full"
    assert call_mode("call_tool", {"name": "x", "detail": "FULL"}) == "full"
    # Clients that cannot pass a top-level argument put it inside the target's arguments.
    assert call_mode("call_tool", {"name": "x", "arguments": {"detail": "full"}}) == "full"
    assert call_mode("call_tool", {"name": "x", "detail": "anything else"}) == "brief"


def test_a_tool_called_by_name_is_direct_unless_it_names_a_detail() -> None:
    assert call_mode("wds_get_cube_metadata", {"product_id": 1}) == "direct"
    assert call_mode("wds_get_cube_metadata", {"detail": "brief"}) == "brief"
    assert call_mode("wds_get_cube_metadata", {"detail": "full"}) == "full"


def test_size_ranges_use_estimated_tokens() -> None:
    assert bucket_for(0) == "under_1k"
    assert bucket_for(999) == "under_1k"
    assert bucket_for(1_000) == "1k_to_5k"
    assert bucket_for(19_999) == "5k_to_20k"
    assert bucket_for(20_000) == "20k_to_50k"
    assert bucket_for(50_000) == "50k_or_more"
    assert bucket_for(5_000_000) == "50k_or_more"


def test_results_are_counted_by_mode_range_client_and_tokens() -> None:
    stats = UsageStats(("calc_rank", "wds_get_cube_metadata"))
    stats.record_result("calc_rank", 4_000, "brief", "claude-code")
    stats.record_result("wds_get_cube_metadata", 160_000, "direct", "mcp-sdk", trimmed=True)
    stats.record_result("wds_get_cube_metadata", 20_000, "full", "claude-code")
    snap = stats.snapshot()["detail_mode"]
    assert snap["by_mode"]["brief"] == {
        "results": 1,
        "tokens_est": 1_000,
        "size_ranges_tokens": {"1k_to_5k": 1},
    }
    assert snap["by_mode"]["direct"]["size_ranges_tokens"] == {"20k_to_50k": 1}
    assert snap["by_mode"]["full"]["tokens_est"] == 5_000
    assert snap["by_tool"]["wds_get_cube_metadata"] == {"direct": 1, "full": 1}
    assert snap["by_client"]["claude-code"] == {"brief": 1, "full": 1}
    assert snap["cut_by_budget"] == {"wds_get_cube_metadata": 1}
    assert sum(sum(day.values()) for day in snap["tokens_by_day"].values()) == 46_000


def test_a_tool_with_no_mode_still_has_its_size_counted() -> None:
    stats = UsageStats(("calc_rank",))
    stats.record_result("calc_rank", 400, None, "claude-code")
    snap = stats.snapshot()
    assert snap["result_size"]["calc_rank"]["results"] == 1
    assert snap["detail_mode"]["by_mode"] == {}


def test_a_label_outside_the_fixed_list_is_never_stored() -> None:
    stats = UsageStats(("calc_rank",))
    stats.record_result("calc_rank", 400, "brief", "someone's private client name")
    assert list(stats.snapshot()["detail_mode"]["by_client"]) == ["other"]


def test_the_counts_survive_a_restart(tmp_path) -> None:
    path = tmp_path / "usage" / "stats.json"
    first = UsageStats(("calc_rank",), path=path)
    first.record_result("calc_rank", 8_000, "brief", "claude-code", trimmed=True)
    assert first.save()
    second = UsageStats(("calc_rank",), path=path)
    snap = second.snapshot()
    assert snap["detail_mode"]["by_mode"]["brief"]["results"] == 1
    assert snap["detail_mode"]["cut_by_budget"] == {"calc_rank": 1}
    assert snap["result_size"]["calc_rank"]["max_chars"] == 8_000
    second.record_result("calc_rank", 12_000, "full", "claude-code")
    assert second.save()
    third = UsageStats(path=path).snapshot()
    assert third["detail_mode"]["by_tool"]["calc_rank"] == {"brief": 1, "full": 1}
    assert third["result_size"]["calc_rank"] == {
        "results": 2,
        "mean_chars": 10_000,
        "max_chars": 12_000,
        "mean_tokens_est": 2_500,
    }


def test_two_processes_saving_to_one_file_add_up(tmp_path) -> None:
    path = tmp_path / "stats.json"
    old = UsageStats(("calc_rank",), path=path)
    new = UsageStats(("calc_rank",), path=path)
    old.record_result("calc_rank", 4_000, "brief", "claude-code")
    new.record_result("calc_rank", 40_000, "brief", "claude-code")
    assert old.save() and new.save()
    snap = UsageStats(path=path).snapshot()
    assert snap["detail_mode"]["by_mode"]["brief"]["results"] == 2
    assert snap["result_size"]["calc_rank"]["max_chars"] == 40_000


def test_saving_twice_does_not_count_twice(tmp_path) -> None:
    path = tmp_path / "stats.json"
    stats = UsageStats(("calc_rank",), path=path)
    stats.record_result("calc_rank", 4_000, "brief", "claude-code")
    assert stats.save() and stats.save()
    assert UsageStats(path=path).snapshot()["detail_mode"]["by_mode"]["brief"]["results"] == 1


def test_a_file_from_before_these_counts_still_loads(tmp_path) -> None:
    path = tmp_path / "stats.json"
    old = UsageStats(("calc_rank",), path=path)
    old.record("calc_rank", True)
    assert old.save()
    body = json.loads(path.read_text(encoding="utf-8"))
    body.pop("detail_usage")
    path.write_text(json.dumps(body), encoding="utf-8")
    snap = UsageStats(("calc_rank",), path=path).snapshot()
    assert snap["calls"] == 1 and snap["detail_mode"]["by_mode"] == {}


def test_a_bad_section_is_ignored_and_the_file_is_not_set_aside(tmp_path) -> None:
    path = tmp_path / "stats.json"
    old = UsageStats(("calc_rank",), path=path)
    old.record("calc_rank", True)
    assert old.save()
    body = json.loads(path.read_text(encoding="utf-8"))
    body["detail_usage"] = {"by_tool": {"calc_rank": {"brief": "many"}}, "sizes": 3}
    path.write_text(json.dumps(body), encoding="utf-8")
    snap = UsageStats(("calc_rank",), path=path).snapshot()
    assert snap["calls"] == 1 and snap["detail_mode"]["by_mode"] == {}
    assert not path.with_name(path.name + ".bad").exists()


def test_every_range_has_a_name_in_the_saved_form() -> None:
    usage = DetailUsage()
    usage.record("calc_rank", "brief", None, 4 * 60_000, False)
    assert set(usage.totals.to_json()["buckets"]["brief"]) <= set(BUCKET_NAMES)


async def test_a_direct_call_is_counted_as_direct_with_its_size_and_cut() -> None:
    stats = UsageStats(("toy_rows",))
    server = FastMCP("t")
    server.add_middleware(UsageMiddleware(stats))
    server.add_middleware(ResponseBudgetMiddleware(max_bytes=10_000))

    @server.tool
    async def toy_rows() -> dict:
        return {"rows": [{"value": "x" * 40} for _ in range(2_000)], "provenance": {}}

    async with Client(server) as client:
        await client.call_tool("toy_rows", {})
    snap = stats.snapshot()["detail_mode"]
    assert snap["by_tool"] == {"toy_rows": {"direct": 1}}
    assert snap["cut_by_budget"] == {"toy_rows": 1}
    assert list(snap["by_mode"]["direct"]["size_ranges_tokens"]) == ["1k_to_5k"]


async def test_a_result_within_the_budget_is_not_counted_as_cut() -> None:
    stats = UsageStats(("toy_small",))
    server = FastMCP("t")
    server.add_middleware(UsageMiddleware(stats))
    server.add_middleware(ResponseBudgetMiddleware(max_bytes=200_000))

    @server.tool
    async def toy_small() -> dict:
        return {"rows": [{"value": "x"}], "provenance": {}}

    async with Client(server) as client:
        await client.call_tool("toy_small", {})
    assert stats.snapshot()["detail_mode"]["cut_by_budget"] == {}


async def test_a_tool_with_its_own_format_has_no_mode() -> None:
    stats = UsageStats(("toy_search_things",))
    server = FastMCP("t")
    server.add_middleware(UsageMiddleware(stats))

    @server.tool
    async def toy_search_things() -> dict:
        return {"rows": []}

    async with Client(server) as client:
        await client.call_tool("toy_search_things", {})
    snap = stats.snapshot()
    assert snap["detail_mode"]["by_mode"] == {}
    assert snap["result_size"]["toy_search_things"]["results"] == 1


def test_the_share_of_full_calls_is_worked_out_per_tool() -> None:
    usage = DetailUsage()
    for _ in range(3):
        usage.record("tool_a", "brief", None, 400, False)
    for _ in range(2):
        usage.record("tool_a", "full", None, 4_000, False)
    for _ in range(10):
        usage.record("tool_b", "brief", None, 400, False)
    for _ in range(9):
        usage.record("tool_c", "direct", None, 400, False)
    usage.record("tool_d", "full", None, 400, False)
    share = usage.snapshot()["full_share_by_tool"]
    # Below five gateway calls a tool is not reported; direct calls cannot choose.
    assert share == {
        "tool_a": {"gateway_calls": 5, "full": 2, "share": 0.4},
        "tool_b": {"gateway_calls": 10, "full": 0, "share": 0.0},
    }


def test_nothing_that_tells_callers_apart_is_recorded(tmp_path) -> None:
    path = tmp_path / "stats.json"
    stats = UsageStats(("tool_a",), path=path)
    stats.record_result("tool_a", 400, "brief", "claude-code")
    stats.record_result("tool_a", 400, "full", "claude-code")
    assert stats.save()
    saved = json.loads(path.read_text(encoding="utf-8"))["detail_usage"]
    assert set(saved) == {
        "by_tool",
        "by_client",
        "buckets",
        "tokens",
        "token_days",
        "trimmed",
        "sizes",
    }
