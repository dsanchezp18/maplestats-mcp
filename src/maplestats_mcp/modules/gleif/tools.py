"""MCP tools for Legal Entity Identifiers of Canadian companies (data from GLEIF)."""

from __future__ import annotations

from typing import Annotated, Literal

from fastmcp.tools import tool
from pydantic import Field

from maplestats_mcp.modules.gleif import client, constants
from maplestats_mcp.modules.gleif.schemas import (
    Direction,
    EntityDetail,
    EntitySearchResult,
    OwnershipResult,
    Status,
)

Lang = Literal["en", "fr"]


@tool
async def gleif_search_entities(
    name: str | None = None,
    registration_number: str | None = None,
    province: str | None = None,
    status: Status = "all",
    limit: Annotated[int, Field(ge=1, le=constants.MAX_SEARCH_LIMIT)] = 10,
    page: Annotated[int, Field(ge=1)] = 1,
    lang: Lang = "en",
) -> EntitySearchResult:
    """Find a Canadian company's Legal Entity Identifier (LEI) by name or registry number.

    Use for: getting the LEI that gleif_get_ownership needs to list parents and
    subsidiaries, or finding a federal corporation number from a company name
    (federal_corporation_id goes to ised_corporations_get_corporation). Every word
    of `name` must match; accents are ignored. `registration_number` is the number in
    a federal or provincial business registry (126764 and 012676-4 are the same).
    `province` is a code or name and matches the legal or head office address.
    `status`: all, issued, lapsed (not renewed, may be out of date) or retired.

    Only entities with an LEI appear, mostly companies and funds in financial
    markets: a company missing here may still exist. Sole proprietors are left out.
    Public GLEIF data (CC0); MapleStats is independent of GLEIF.
    Keywords: LEI, legal entity identifier, company name search, find a company,
    GLEIF, business registry number, corporation number by name, issuer, fund.
    Mots-clés : LEI, identifiant d'entité juridique, recherche d'entreprise par nom,
    trouver une société, GLEIF, numéro de registre des entreprises, numéro de société,
    émetteur, fonds.
    """
    return await client.search_entities(
        name, registration_number, province, status, limit, page, lang
    )


@tool
async def gleif_get_entity(lei: str, lang: Lang = "en") -> EntityDetail:
    """Read one Legal Entity Identifier (LEI) record by its 20-character code.

    Use for: checking who an LEI belongs to and whether it is current: legal, trading
    and previous names, registry and registry number, legal jurisdiction, city of the
    legal address and head office, registration status, renewal date, and the LEI that
    succeeded it after a merger. Works for a foreign LEI too, such as a parent's. Find
    the code with gleif_search_entities; for parents and subsidiaries use
    gleif_get_ownership.

    A lapsed LEI was not renewed, so its record may be out of date. Records of sole
    proprietors are not returned. Public GLEIF data (CC0); MapleStats is independent
    of GLEIF.
    Keywords: LEI lookup, LEI code, legal entity identifier record, LEI status, lapsed
    LEI, LEI renewal date, previous legal name, trading name, successor entity.
    Mots-clés : fiche LEI, code LEI, identifiant d'entité juridique, statut du LEI, LEI
    échu, date de renouvellement du LEI, ancienne dénomination sociale, nom commercial,
    entité remplaçante.
    """
    return await client.get_entity(lei, lang)


@tool
async def gleif_get_ownership(
    lei: str,
    direction: Direction = "parents",
    limit: Annotated[int, Field(ge=1, le=constants.MAX_CHILDREN_LIMIT)] = 25,
    lang: Lang = "en",
) -> OwnershipResult:
    """List a company's parent companies or its subsidiaries, by LEI.

    Use for: which company a Canadian firm belongs to (direction="parents": the direct
    and the ultimate parent, foreign ones included) and which companies it holds
    (direction="children": direct subsidiaries, up to `limit`, with the total). Find the
    LEI with gleif_search_entities first.

    "Parent" means the company that consolidates the entity in its financial statements,
    not share ownership: no shareholders or percentages. An entity that names no parent
    gives a reason, returned as exception_code with its meaning (NO_KNOWN_PERSON: no
    known person controls it, such as a widely held company); never read it as "no
    owner". Only entities with an LEI appear, so a list of subsidiaries is partial.
    Individuals are never named. Public GLEIF data (CC0); MapleStats is independent of
    GLEIF.
    Keywords: parent company, subsidiaries, ultimate parent, corporate ownership, who
    owns this company, corporate group, corporate structure, foreign parent, holding
    company.
    Mots-clés : société mère, filiales, société mère ultime, propriété des entreprises, à
    qui appartient cette entreprise, groupe de sociétés, structure du groupe, société mère
    étrangère, société de portefeuille.
    """
    return await client.get_ownership(lei, direction, limit, lang)
