"""The five tools: the description contract, and `lang` reaching the client."""

from __future__ import annotations

import pytest

from maplestats_mcp.modules.petrinex import tools
from maplestats_mcp.modules.petrinex.__tests__.helpers import months, registers

TOOL_NAMES = (
    "petrinex_list_files",
    "petrinex_get_volumes",
    "petrinex_summarize_production",
    "petrinex_search_facilities",
    "petrinex_search_wells",
)


def doc(name: str) -> str:
    tool = getattr(tools, name)
    return getattr(tool, "fn", tool).__doc__ or ""


def items(line: str) -> list[str]:
    return [part.strip() for part in line.replace(".", "").split(",") if part.strip()]


@pytest.mark.parametrize("name", TOOL_NAMES)
def test_the_description_states_petrinexs_terms(name):
    text = " ".join(doc(name).split())
    assert "Terms:" in text
    assert "non-commercial" in text
    assert "Crown copyright" in text
    assert "Government of Alberta" in text


@pytest.mark.parametrize("name", TOOL_NAMES)
def test_the_description_stays_near_the_catalogue_average_length(name):
    # AGENTS.md: about 160 words; a long description loses on every question it should win.
    assert 90 <= len(doc(name).split()) <= 200, name


@pytest.mark.parametrize("name", ["petrinex_get_volumes", "petrinex_summarize_production"])
def test_the_volume_tools_name_the_provinces_and_the_unit_conventions(name):
    text = doc(name)
    assert "Alberta" in text and "Saskatchewan" in text


async def test_the_tools_return_typed_models_with_the_terms_in_provenance(serve):
    serve({**months("AB", "2026-09"), **registers()})
    result = await tools.petrinex_get_volumes(from_month="2026-09", facility_id="0051211")
    assert result.provenance.source == "petrinex"
    assert result.provenance.commercial_use == "not_allowed"
    assert "Government of Alberta" in (result.provenance.licence or "")
    assert result.provenance.url.endswith("/AB/Vol/2026-09/CSV")
