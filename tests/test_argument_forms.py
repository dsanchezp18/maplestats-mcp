"""Values sent in another form than the schema asks (shared/argument_forms.py)."""

from __future__ import annotations

from typing import Any

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError

from maplestats_mcp.modules.calc.schemas import SeriesRef
from maplestats_mcp.server import mcp
from maplestats_mcp.shared.argument_forms import ArgumentFormMiddleware, read_forms
from maplestats_mcp.shared.validation import TextLengthMiddleware


async def _read(tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    tool = await mcp.get_tool(tool_name)
    assert tool is not None
    return read_forms(tool.parameters, arguments)


@pytest.mark.parametrize(
    ("tool", "sent", "read"),
    [
        ("wds_get_series_info", {"vector_id": "v41690973"}, {"vector_id": 41690973}),
        ("wds_get_data_from_vectors", {"vector_ids": "V41690973"}, {"vector_ids": [41690973]}),
        ("wds_get_data_from_vectors", {"vector_ids": 41690973}, {"vector_ids": [41690973]}),
        (
            "wds_get_data_from_vectors",
            {"vector_ids": ["v41690973", 2062815]},
            {"vector_ids": [41690973, 2062815]},
        ),
        (
            "wds_get_data_from_cube_coord",
            {"product_id": 14100287, "coordinates": "10.7.1.1.1.1"},
            {"product_id": 14100287, "coordinates": ["10.7.1.1.1.1"]},
        ),
        (
            "statcan_census_profile_get_data",
            {"geography_codes": "2021A000248", "characteristic_codes": [1, "2"]},
            {"geography_codes": ["2021A000248"], "characteristic_codes": ["1", "2"]},
        ),
        ("boc_get_observations", {"series_names": "FXUSDCAD"}, {"series_names": ["FXUSDCAD"]}),
        ("cmhc_get_table_data", {"geography_id": 2270}, {"geography_id": "2270"}),
        ("calc_rank", {"product_id": 14100287}, {"product_id": "14100287"}),
        ("boc_get_observations", {"series_names": '["FXUSDCAD"]'}, {"series_names": ["FXUSDCAD"]}),
        (
            "wds_get_data_from_vectors",
            {"vector_ids": '["v41690973", 2062815]'},
            {"vector_ids": [41690973, 2062815]},
        ),
        (
            "wds_query_table",
            {"members": {"Geography": "Alberta", "Sex": ["Total"]}},
            {"members": {"Geography": ["Alberta"], "Sex": ["Total"]}},
        ),
    ],
)
async def test_the_same_value_in_another_form(tool, sent, read):
    assert await _read(tool, sent) == read


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        # Two values, or one name with a comma: not for this code to say.
        ("boc_get_observations", {"series_names": "FXUSDCAD, FXEURCAD"}),
        # 0401 (dairy) can only arrive as 401, which is rubber: refused, not converted.
        ("cbsa_tariff_lookup", {"tariff_item": 401}),
        ("rdaas_get_concordance_maps", {"concordance_id": "x", "code": 111}),
        # Two codes, or a broken list.
        ("statcan_pumf_tabulate", {"filters": {"PROV": "24,35"}}),
        ("boc_get_observations", {"series_names": '["FXUSDCAD"'}),
        ("boc_get_observations", {"series_names": ["FXUSDCAD"], "recent": 3}),
        ("wds_get_series_info", {"vector_id": "CPI"}),
        ("wds_get_series_info", {"vector_id": None}),
        # Not a parameter, a wrong choice, a true/false: validation says so.
        ("boc_get_series", {"nonsense": "v1"}),
        ("boc_get_observations", {"series_names": ["X"], "frequency": 12}),
        ("cmhc_get_table_data", {"geography_id": True}),
    ],
)
async def test_what_is_right_or_unclear_is_left_alone(tool, arguments):
    assert await _read(tool, arguments) is arguments


async def test_the_middleware_reads_a_call_by_name():
    server = FastMCP("t")
    server.add_middleware(ArgumentFormMiddleware())

    @server.tool
    def echo(vector_ids: list[int], geography_codes: list[str]) -> dict[str, Any]:
        return {"vector_ids": vector_ids, "codes": geography_codes}

    async with Client(server) as client:
        result = await client.call_tool("echo", {"vector_ids": "v12", "geography_codes": 7})
    assert result.structured_content == {"vector_ids": [12], "codes": ["7"]}


async def test_a_text_past_the_limit_is_refused_at_any_depth():
    server = FastMCP("t")
    server.add_middleware(TextLengthMiddleware())

    @server.tool
    def echo(figures: list[dict[str, str]]) -> int:
        return len(figures)

    async with Client(server) as client:
        assert (await client.call_tool("echo", {"figures": [{"a": "x" * 10_000}]})).data == 1
        with pytest.raises(ToolError, match=r"figures\.a holds 10,001 characters"):
            await client.call_tool("echo", {"figures": [{"a": "x" * 10_001}]})
    assert any(isinstance(m, TextLengthMiddleware) for m in mcp.middleware)


async def test_the_shipped_server_uses_it():
    assert any(isinstance(m, ArgumentFormMiddleware) for m in mcp.middleware)


@pytest.mark.parametrize(
    ("sent", "read"),
    [
        ({"vector_id": "v41690973"}, {"vector_id": 41690973}),
        ({"vector": "v41690973"}, {"vector_id": 41690973}),
        (
            {"product_id": 14100287, "coordinate": "1.7"},
            {"product_id": "14100287", "coordinate": "1.7"},
        ),
        (
            {"table_id": "14-10-0287", "coordinate": "1.7"},
            {"product_id": "14-10-0287", "coordinate": "1.7"},
        ),
        ({"boc_series": "V39079"}, {"boc_series": "V39079"}),
    ],
)
def test_a_calc_series_reads_the_same_forms(sent, read):
    assert SeriesRef.model_validate(sent).model_dump(exclude_none=True) == read


def test_a_number_is_read_as_a_draw_number():
    schema = {"properties": {"draw_number": {"anyOf": [{"type": "string"}, {"type": "null"}]}}}
    assert read_forms(schema, {"draw_number": 330}) == {"draw_number": "330"}
