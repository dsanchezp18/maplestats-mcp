"""MCP tools for Canada's consolidated autonomous sanctions list."""

from __future__ import annotations

from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp.modules.gac_sanctions import client, constants
from maplestats_mcp.modules.gac_sanctions.schemas import (
    Kind,
    SanctionsSearchResult,
    SanctionsSummary,
)

Lang = Literal["en", "fr"]


@tool
async def gac_sanctions_search(
    query: str | None = None,
    country: str | None = None,
    kind: Kind | None = None,
    imo_number: str | None = None,
    listed_from: str | None = None,
    listed_to: str | None = None,
    limit: int = constants.SEARCH_DEFAULT,
    offset: int = 0,
    lang: Lang = "en",
) -> SanctionsSearchResult:
    """Search the consolidated Canadian autonomous sanctions list (Global Affairs Canada):
    people, entities and ships listed in sanctions regulations.

    query: a name or alias in any word order or script, accents optional. Each result's
    `match` says how it matched; similar_spelling is a different, nearly alike name.
    country: the regulation (Russia, Iran, Myanmar, 'Magnitsky'), not a nationality.
    kind: person, entity or ship. imo_number: a ship's seven digits.
    listed_from/listed_to: YYYY, YYYY-MM or YYYY-MM-DD. No query lists the newest first.
    The list has no force of law and may lag the regulations. It leaves out UN lists and
    Criminal Code terrorist entities. A similar name is not an identification, and no match
    does not mean a person is not sanctioned elsewhere: say so with the answer.
    Use for: is a company, ship or person on the sanctions list; who was listed recently.
    Keywords: sanctions list, sanctioned person, sanctioned company, sanctions screening,
    Special Economic Measures Act, SEMA, Magnitsky, asset freeze, listed entity, oligarch,
    shadow fleet, vessel IMO number, consolidated list.
    Mots-clés : liste des sanctions, personne sanctionnée, entreprise sanctionnée, sanctions
    économiques, Loi sur les mesures économiques spéciales, LMES, Magnitski, gel des avoirs,
    entité inscrite, navire sanctionné, numéro OMI, liste consolidée, flotte fantôme.
    """
    return await client.search(
        query=query,
        country=country,
        kind=kind,
        imo_number=imo_number,
        listed_from=listed_from,
        listed_to=listed_to,
        limit=limit,
        offset=offset,
        lang=lang,
    )


@tool
async def gac_sanctions_summarize(
    group_by: Literal["country", "kind", "year"] = "country",
    country: str | None = None,
    kind: Kind | None = None,
    lang: Lang = "en",
) -> SanctionsSummary:
    """Count the listings in the consolidated Canadian autonomous sanctions list (Global
    Affairs Canada) by regulation, kind or year of listing.

    group_by: country (the regulation, such as Russia or Iran), kind (person, entity, ship)
    or year of listing; every row splits its count into people, entities and ships. country
    and kind narrow the count. These are names listed now: a name since removed is not
    counted, and a person under two regulations counts twice. The list has no force of law
    and may lag the regulations; UN lists and Criminal Code terrorist entities are not in it.
    Use for: how many people, companies and ships are sanctioned, under which regulations,
    and how many current listings date from each year.
    Keywords: number of sanctions, sanctions by country, how many sanctioned, sanctions
    statistics, Russia sanctions count, sanctioned ships, sanctioned entities, listings per
    year, Special Economic Measures Act, SEMA.
    Mots-clés : nombre de sanctions, sanctions par pays, combien de personnes sanctionnées,
    statistiques sur les sanctions, sanctions contre la Russie, navires sanctionnés, entités
    sanctionnées, inscriptions par année, mesures économiques spéciales, LMES.
    """
    return await client.summarize(group_by=group_by, country=country, kind=kind, lang=lang)
