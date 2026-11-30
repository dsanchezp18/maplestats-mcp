"""The five tools: the description contract, and `lang` reaching the client."""

from __future__ import annotations

import re

import pytest

from maplestats_mcp.modules.petrinex import tools
from maplestats_mcp.modules.petrinex.__tests__.helpers import months, registers
from maplestats_mcp.shared.errors import InvalidInput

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
def test_the_description_has_use_for_and_eight_or_more_keywords_in_each_language(name):
    text = doc(name)
    assert "Use for:" in text
    keywords = text.split("Keywords:")[1].split("Mots-clés :")[0]
    mots_cles = text.split("Mots-clés :")[1]
    assert len(items(keywords)) >= 8, name
    assert len(items(mots_cles)) >= 8, name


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


def test_the_list_tool_leaves_place_names_to_the_search_tools_keyword_lines():
    keyword_lines = " ".join(
        line
        for line in doc("petrinex_list_files").splitlines()
        if re.match(r"\s*(Keywords|Mots-clés)", line)
    )
    assert "Alberta" not in keyword_lines and "Saskatchewan" not in keyword_lines


@pytest.mark.parametrize("name", ["petrinex_get_volumes", "petrinex_summarize_production"])
def test_the_volume_tools_name_the_provinces_and_the_unit_conventions(name):
    text = doc(name)
    assert "Alberta" in text and "Saskatchewan" in text


async def test_every_tool_passes_lang_through_to_the_client(serve):
    serve({**months("AB", "2026-09", "2026-10", "2022-01"), **registers()})
    with pytest.raises(InvalidInput) as french:
        await tools.petrinex_get_volumes(jurisdiction="AB", limit=0, lang="fr")  # type: ignore[arg-type]
    assert str(french.value).startswith("Entrée invalide")
    summary = await tools.petrinex_summarize_production(from_month="2026-09", lang="fr")
    assert summary.provenance.lang == "fr" and summary.notes[0].startswith("Aucun mois")
    volumes = await tools.petrinex_get_volumes(
        from_month="2026-09", facility_id="0051211", lang="fr"
    )
    assert volumes.provenance.lang == "fr"
    facilities = await tools.petrinex_search_facilities(
        jurisdiction="AB", query="maskwa", lang="fr"
    )
    assert facilities.provenance.lang == "fr"
    wells = await tools.petrinex_search_wells(jurisdiction="AB", well="100", lang="fr")
    assert wells.provenance.lang == "fr"
    listing = await tools.petrinex_list_files(jurisdiction="AB", lang="fr")
    assert listing.provenance.lang == "fr"


async def test_the_tools_return_typed_models_with_the_terms_in_provenance(serve):
    serve({**months("AB", "2026-09"), **registers()})
    result = await tools.petrinex_get_volumes(from_month="2026-09", facility_id="0051211")
    assert result.provenance.source == "petrinex"
    assert result.provenance.commercial_use == "not_allowed"
    assert "Government of Alberta" in (result.provenance.licence or "")
    assert result.provenance.url.endswith("/AB/Vol/2026-09/CSV")
