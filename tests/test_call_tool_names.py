"""call_tool and tool names a client changed or misspelled (live /stats, 2026-11-06)."""

from __future__ import annotations

from maplestats_mcp.server import _resolve_tool_name

CATALOG = ["wds_get_data_from_vectors", "wds_get_data_from_cube_coord", "boc_get_observations"]


def test_namespace_case_and_separators_resolve_to_the_tool() -> None:
    for name in (
        "maplestats.wds_get_data_from_vectors",
        "StatCan/wds_get_data_from_vectors",
        "maplestats:WDS_GET_DATA_FROM_VECTORS",
        "wds-get-data-from-vectors",
    ):
        assert _resolve_tool_name(name, CATALOG) == "wds_get_data_from_vectors", name
