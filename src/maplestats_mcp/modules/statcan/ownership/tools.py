"""MCP tools for StatCan's Inter-corporate Ownership file."""

from __future__ import annotations

from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp.modules.statcan.lang import use_lang
from maplestats_mcp.modules.statcan.ownership import client, constants
from maplestats_mcp.modules.statcan.ownership.schemas import (
    CorporationSearchResult,
    OwnershipStructure,
)

Lang = Literal["en", "fr"]


@tool
async def statcan_ownership_search_corporations(
    name: str | None = None,
    country_of_control: str | None = None,
    province: str | None = None,
    industry_code: str | None = None,
    limit: int = constants.SEARCH_LIMIT_DEFAULT,
    offset: int = 0,
    lang: Lang = "en",
) -> CorporationSearchResult:
    """Find corporations in Canada with the parent and country that control each one.

    Use for: whether a company is foreign controlled and by which ultimate
    parent, or listing corporations by controlling country (three-letter
    code such as USA), province (code) or industry_code (the file's NAICS
    group). Every word of name must start a word of the corporation's name.
    Gives the corporation_id that statcan_ownership_get_structure needs.
    From StatCan's yearly Inter-corporate Ownership (61-517-X), about 50,000
    corporations in large or foreign-financed groups: one missing here may
    still exist.
    Keywords: inter-corporate ownership, foreign controlled, country of
    control, ultimate parent, who owns, corporate group, company search,
    foreign ownership, holding company.
    Mots-clés : liens de parenté entre sociétés, contrôle étranger, pays de
    contrôle, société mère ultime, à qui appartient, groupe de sociétés,
    recherche d'entreprise, propriété étrangère, société de portefeuille.
    """
    use_lang(lang)
    return await client.search_corporations(
        name, country_of_control, province, industry_code, limit, offset, lang
    )


@tool
async def statcan_ownership_get_structure(
    corporation_id: str,
    direct_only: bool = False,
    limit: int = constants.HOLDINGS_LIMIT_DEFAULT,
    offset: int = 0,
    lang: Lang = "en",
) -> OwnershipStructure:
    """Show a corporation's owners and everything it holds, with percentages of voting rights.

    Use for: a company's shareholders that are corporations, its ultimate
    parent, and its subsidiaries at every level (depth 1 is direct;
    direct_only=true keeps those). Find corporation_id with
    statcan_ownership_search_corporations. A holding with controlled=false
    is a stake, not a subsidiary. A corporation with two owners is listed
    under each, so count distinct corporation_id. From StatCan's yearly
    Inter-corporate Ownership (61-517-X). gleif_get_ownership gives parents
    by LEI, without percentages.
    Keywords: ownership structure, subsidiaries, shareholders, percentage
    owned, parent company, voting rights, corporate tree, holdings, joint
    venture.
    Mots-clés : structure de propriété, filiales, actionnaires, pourcentage
    détenu, société mère, droits de vote, organigramme de sociétés, avoirs,
    coentreprise.
    """
    use_lang(lang)
    return await client.get_structure(corporation_id, direct_only, limit, offset, lang)
