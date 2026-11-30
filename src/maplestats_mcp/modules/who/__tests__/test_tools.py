"""Tests for who/tools.py: descriptions, typed returns and `lang` reaching the client.

The description rules are the ones tests/test_tool_descriptions.py applies to foreign
sources ("who" is added to its FOREIGN list with the shared entries): a foreign tool
points to Canadian tools by prefix, never by agency name, and says "Canada" at most twice,
so it does not pull Canadian questions away from the Canadian tools.
"""

from __future__ import annotations

import inspect
import re
import typing

import pytest
from pydantic import BaseModel

from maplestats_mcp.modules.who import tools
from maplestats_mcp.modules.who.__tests__.fake_gho import FakeGho
from maplestats_mcp.shared.errors import InvalidInput, NotFound

TOOLS = {
    "who_search_indicators": tools.who_search_indicators,
    "who_get_indicator": tools.who_get_indicator,
    "who_compare_countries": tools.who_compare_countries,
    "who_list_dimensions": tools.who_list_dimensions,
}
_CANADA = re.compile(r"\bCanad(?:a|ian|ien|ienne|iens|iennes)\b|\bloonie\b", re.IGNORECASE)
_AGENCY = re.compile(
    r"Bank of Canada|Banque du Canada|Statistics Canada|Statistique Canada|\bStatCan\b|\bValet\b",
    re.IGNORECASE,
)


@pytest.fixture
def fake(httpx_mock) -> FakeGho:
    server = FakeGho()
    httpx_mock.add_callback(server, is_reusable=True, is_optional=True)
    return server


def _doc(name: str) -> str:
    return inspect.cleandoc(TOOLS[name].__doc__ or "")


def _terms(doc: str, label: str, stop: str) -> list[str]:
    match = re.search(label + r"\s*(.*?)" + stop, doc, re.DOTALL)
    assert match, f"no {label} line"
    return [t.strip() for t in " ".join(match.group(1).split()).rstrip(".").split(",") if t.strip()]


@pytest.mark.parametrize("name", TOOLS)
def test_docstrings_have_use_for_and_at_least_eight_keywords_in_each_language(name):
    doc = _doc(name)
    assert "Use for:" in doc
    assert len(_terms(doc, "Keywords:", r"(?=Mots-clés)")) >= 8
    assert len(_terms(doc, r"Mots-clés\s*:", r"\Z")) >= 8


@pytest.mark.parametrize("name", TOOLS)
def test_a_foreign_source_says_canada_at_most_twice_and_never_names_an_agency(name):
    doc = _doc(name)
    assert len(_CANADA.findall(doc)) <= 2, _CANADA.findall(doc)
    assert not _AGENCY.findall(doc)
    # Close to the catalogue's average description length (about 160 words); never twice it.
    assert len(doc.split()) <= 200


@pytest.mark.parametrize("name", TOOLS)
def test_every_description_carries_a_terms_line_with_who_terms(name):
    # As petrinex and bcer do: the data terms are in the description a client reads, not
    # only in provenance.licence once the data are fetched.
    match = re.search(r"Terms:(.*?)(?=Keywords:)", _doc(name), re.DOTALL)
    assert match, "no Terms: line before Keywords:"
    terms = " ".join(match.group(1).split())
    assert "WHO's data terms" in terms and "public health purposes" in terms
    assert "not commercial" in terms and "withdraw access" in terms


@pytest.mark.parametrize(
    "name", ["who_search_indicators", "who_get_indicator", "who_compare_countries"]
)
def test_the_tools_point_to_canadian_tools_by_prefix(name):
    doc = _doc(name)
    assert "phac_infobase_" in doc and "wds_" in doc


@pytest.mark.parametrize("name", TOOLS)
def test_every_tool_takes_lang_and_returns_a_typed_model(name):
    function = TOOLS[name]
    parameters = inspect.signature(function).parameters
    assert "lang" in parameters and parameters["lang"].default == "en"
    returned = typing.get_type_hints(function)["return"]
    assert issubclass(returned, BaseModel)
    assert "provenance" in returned.model_fields


def test_the_module_descriptions_state_the_terms_in_both_languages():
    from maplestats_mcp.modules import who

    assert "public health purposes" in who.MODULE_DESCRIPTION
    assert "provenance.licence" in who.MODULE_DESCRIPTION
    assert "fins de santé publique" in who.MODULE_DESCRIPTION_FR
    assert "provenance.licence" in who.MODULE_DESCRIPTION_FR
    assert who.MODULE_NAME == "who"


async def test_lang_reaches_the_client_for_errors_and_provenance(fake):
    with pytest.raises(NotFound, match="^Aucune correspondance"):
        await tools.who_get_indicator("NOT_AN_INDICATOR", lang="fr")
    with pytest.raises(NotFound, match="^'NOT_AN_INDICATOR' is not a WHO"):
        await tools.who_get_indicator("NOT_AN_INDICATOR")
    found = await tools.who_search_indicators("life expectancy", lang="fr")
    assert found.provenance.lang == "fr"
    english = await tools.who_search_indicators("life expectancy")
    assert english.provenance.lang == "en"
    assert english.provenance.licence != found.provenance.licence


def test_the_projection_and_order_arguments_are_on_the_tools():
    parameters = inspect.signature(tools.who_get_indicator).parameters
    assert parameters["include_projections"].default is False
    assert inspect.signature(tools.who_compare_countries).parameters["order"].default == "desc"
    assert "include_projections" in _doc("who_get_indicator")
    assert "`order`" in _doc("who_compare_countries")


async def test_the_projection_and_order_arguments_reach_the_client(fake):
    observed = await tools.who_get_indicator("M_Est_tob_curr", most_recent=1, sex="both")
    assert [o.year for o in observed.observations] == [2023] and observed.latest_year == 2023
    projected = await tools.who_get_indicator(
        "M_Est_tob_curr", most_recent=1, sex="both", include_projections=True
    )
    assert [o.year for o in projected.observations] == [2030]
    lowest = await tools.who_compare_countries("WHOSIS_000001", ["USA"], order="asc")
    assert lowest.order == "asc" and lowest.canada_rank == 2


async def test_each_tool_runs_end_to_end(fake):
    series = await tools.who_get_indicator("WHOSIS_000001", most_recent=1, sex="both")
    assert series.observations[0].value == 81.4
    comparison = await tools.who_compare_countries("WHOSIS_000001", ["USA"])
    assert comparison.reference_year == 2023 and comparison.canada_rank == 1
    dimensions = await tools.who_list_dimensions(dimension="SEX")
    assert dimensions.total == 4
    with pytest.raises(InvalidInput):
        await tools.who_compare_countries("WHOSIS_000001", ["Canada"])
