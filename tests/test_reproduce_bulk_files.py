"""reproduce_code refuses tools that answer from whole bulk files before running them."""

import pytest

from maplestats_mcp.modules.reproduce import client
from maplestats_mcp.shared.errors import InvalidInput


@pytest.mark.parametrize(
    "tool",
    [
        "petrinex_get_volumes",
        "tc_cadors_search_occurrences",
        "gac_aid_summarize",
        "research_awards_search",
    ],
)
async def test_bulk_file_tools_are_refused_before_anything_runs(tool, monkeypatch):
    async def must_not_run(*_args, **_kwargs):
        raise AssertionError("the tool was run")

    monkeypatch.setattr(client, "_spec", must_not_run)
    with pytest.raises(InvalidInput, match="bulk files"):
        await client.reproduce(tool, {}, "python", "en")
