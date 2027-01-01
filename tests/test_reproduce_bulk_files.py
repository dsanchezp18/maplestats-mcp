"""reproduce_code refuses tools that answer from whole bulk files before running them."""

import pytest

from maplestats_mcp.modules.reproduce import client
from maplestats_mcp.shared.errors import InvalidInput


@pytest.mark.parametrize(
    "tool",
    [
        "petrinex_get_volumes",
        "gac_aid_summarize",
        "research_awards_search",
        "public_accounts_search_transfer_payments",
        "statcan_ownership_get_structure",
    ],
)
async def test_bulk_file_tools_are_refused_before_anything_runs(tool, monkeypatch):
    async def must_not_run(*_args, **_kwargs):
        raise AssertionError("the tool was run")

    monkeypatch.setattr(client, "_spec", must_not_run)
    with pytest.raises(InvalidInput, match="bulk files"):
        await client.reproduce(tool, {}, "python", "en")


async def test_a_file_matched_by_the_module_is_refused_with_its_own_reason(monkeypatch):
    async def must_not_run(*_args, **_kwargs):
        raise AssertionError("the tool was run")

    monkeypatch.setattr(client, "_spec", must_not_run)
    with pytest.raises(InvalidInput, match="its own matching"):
        await client.reproduce("gac_sanctions_search", {"query": "Lukoil"}, "python", "en")
