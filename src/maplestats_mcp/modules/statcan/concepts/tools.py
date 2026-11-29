"""MCP tools for StatCan's standard definitions (variables, classifications, units)."""

from __future__ import annotations

from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp.modules.statcan.concepts import client, constants
from maplestats_mcp.modules.statcan.concepts.schemas import (
    ConceptDefinition,
    ConceptKind,
    ConceptSearchResult,
)
from maplestats_mcp.modules.statcan.lang import use_lang


@tool
async def statcan_concepts_search(
    query: str = "",
    lang: Literal["en", "fr"] = "en",
    kind: ConceptKind | None = None,
    subject: str | None = None,
    limit: int = constants.SEARCH_LIMIT_DEFAULT,
    offset: int = 0,
) -> ConceptSearchResult:
    """Find a Statistics Canada standard definition: a variable, classification or unit.

    Use for: looking up what a term in a StatCan table or census profile
    means, before quoting a figure: "tenure", "core housing need", "census
    family", "low income", "visible minority", "class of worker", "household",
    "mother tongue". Searches the titles of StatCan's 424 standard variables,
    classifications and statistical units (its "Classifications, variables
    and statistical units" list); kind= keeps one type and subject= one
    subject ("Housing", "Labour"). Each result has a concept_id to pass to
    statcan_concepts_get_definition for the official wording. An empty query
    lists them all (limit, offset). These pages still answer while StatCan's
    catalogue and guides (statcan_reference_) are behind its captcha. Not
    here: a concept defined for one survey only (statcan_surveys_get_survey_metadata)
    and the codes of NAICS, NOC or geography (rdaas_).
    Keywords: StatCan, definition, concept, variable, statistical unit,
    classification, glossary, meaning of a term, census dictionary, what
    does it mean, standard, metadata, IMDB.
    Mots-clés : Statistique Canada, définition, concept, variable, unité
    statistique, classification, glossaire, signification d'un terme,
    dictionnaire du recensement, que veut dire, norme, métadonnées, BMDI.
    """
    use_lang(lang)
    return await client.search(
        query, kind=kind, subject=subject, limit=limit, offset=offset, lang=lang
    )


@tool
async def statcan_concepts_get_definition(
    concept: str,
    lang: Literal["en", "fr"] = "en",
) -> ConceptDefinition:
    """Read Statistics Canada's official definition of a variable, classification or unit.

    Use for: the exact wording to quote and cite next to a figure, in place
    of a definition from memory. concept is a concept_id from
    statcan_concepts_search ("variable-80680" for tenure of private
    household, "classification-1323783" for core housing need,
    "statistical_unit-32746" for census family) or the URL of a
    www23.statcan.gc.ca/imdb page. A variable or unit returns its sections
    (definition, derivation, conformity to international standards), the
    classifications it is published with, and its earlier versions with what
    changed and when. A classification returns its codes and categories,
    with each category's definition when it has one level. The result gives
    the approval status, the date the page was modified and a citation line.
    Larger classifications (NAICS, NOC, CIP) show their top level only: read
    them with rdaas_.
    Keywords: StatCan, official definition, variable definition, derivation,
    categories, codes, standard, concept history, previous version, cite a
    definition, census concept, IMDB.
    Mots-clés : Statistique Canada, définition officielle, définition d'une
    variable, dérivation, catégories, codes, norme, historique du concept,
    version antérieure, citer une définition, concept du recensement, BMDI.
    """
    use_lang(lang)
    return await client.get_definition(concept, lang=lang)
