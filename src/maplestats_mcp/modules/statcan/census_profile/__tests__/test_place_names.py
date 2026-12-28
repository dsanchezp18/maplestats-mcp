import pytest

from maplestats_mcp.modules.statcan.census_profile import client
from maplestats_mcp.shared.errors import InvalidInput


async def test_a_place_name_resolves_only_when_one_geography_has_it(monkeypatch):
    async def codes(codelist_id, lang="en"):
        return [
            {"code": "2021A00051102022", "name": "Kingston"},
            {"code": "2021A00053510010", "name": "Kingston"},
        ], False

    monkeypatch.setattr(client, "_fetch_codelist", codes)
    with pytest.raises(InvalidInput, match="ambiguous"):
        await client._resolve_name("Kingston", None, "en")
    assert (await client._resolve_name("Kingston, ON", None, "en"))[0] == "2021A00053510010"
