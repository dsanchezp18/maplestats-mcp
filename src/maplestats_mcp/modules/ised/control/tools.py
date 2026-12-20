"""MCP tools for individuals with significant control of federal corporations."""

from __future__ import annotations

from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp.modules.ised.control import client
from maplestats_mcp.modules.ised.control.schemas import CorporationControl

Lang = Literal["en", "fr"]


@tool
async def ised_control_get_corporation_control(
    corporation_or_business_number: str, lang: Lang = "en", include_bods: bool = False
) -> CorporationControl:
    """Who controls a federal corporation: its individuals with significant control.

    Use for: the beneficial owners a CBCA corporation filed with Corporations
    Canada, given its corporation number or 9-digit business number: each
    individual's name as filed, type of interest (shareholding or other
    control), direct or indirect, held alone, jointly or in concert, the
    reported share range (e.g. 50 to 75%), and start and end dates, plus why a
    corporation names nobody (public corporation, reporting issuer or Crown
    exemption, none identifiable). Set include_bods for the raw Beneficial
    Ownership Data Standard 0.4 statements. Answers come from a bulk snapshot
    whose date is in the result. Looks up one corporation at a time; it cannot
    search by a person's name. For status, addresses or filings use
    ised_corporations_. Keywords: beneficial ownership, beneficial owner,
    individuals with significant control, ISC, who owns, who controls,
    shareholder, ownership structure, BODS, Open Ownership, CBCA, transparency
    register.
    Mots-clés : propriété effective, bénéficiaire effectif, particuliers ayant
    un contrôle important, PCI, qui possède, qui contrôle, actionnaire,
    structure de propriété, registre de transparence, LCSA, Corporations Canada.
    """
    return await client.get_corporation_control(corporation_or_business_number, lang, include_bods)
