"""MCP tools for the US Federal Register: metadata, abstracts and links."""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp.modules.us_register import client, constants
from maplestats_mcp.modules.us_register.schemas import RegisterDocumentResult, RegisterSearch

Lang = Literal["en", "fr"]
DocumentType = Literal["presidential_document", "notice", "proposed_rule", "rule"]


@tool
async def us_register_search(
    query: str | None = None,
    document_type: DocumentType | None = None,
    agency: str | None = None,
    published_from: date | None = None,
    published_to: date | None = None,
    limit: int = constants.LIMIT_DEFAULT,
    page: int = 1,
    lang: Lang = "en",
) -> RegisterSearch:
    """Search the US Federal Register for proclamations, orders, notices and rules.

    Use for: US measures on trade with Canada: presidential proclamations and
    executive orders on tariffs, antidumping and countervailing duty notices.
    Newest first, with the total number of matches and whether the list was cut.
    `query` is English and searches the full text. Double quotes keep a phrase
    together and narrow the search: `"products of Canada" duties` found 23
    presidential documents, the same words unquoted 92. `agency` is a name or
    USTR, CBP, ITA, ITC. Returns titles, abstracts and links, not the legal
    text. These are documents, not duty rates: a later one may amend or
    revoke an earlier one. Titles are in English only.
    Keywords: Federal Register, US tariffs, American tariffs, presidential
    proclamation, executive order, additional duties, section 232, section 301,
    antidumping, countervailing duty, softwood lumber duties, USTR.
    Mots-clés : tarifs américains, droits de douane américains, surtaxe
    américaine, proclamation présidentielle, décret présidentiel américain,
    Maison-Blanche, droits antidumping, droits compensateurs, bois d'œuvre.
    """
    return await client.search(
        query,
        document_type=document_type,
        agency=agency,
        published_from=published_from,
        published_to=published_to,
        limit=limit,
        page=page,
        lang=lang,
    )


@tool
async def us_register_get_document(
    document_number: str, lang: Lang = "en"
) -> RegisterDocumentResult:
    """Get one US Federal Register document's record: abstract, dates, links.

    Use for: the details of a US proclamation, executive order, notice or rule
    found with us_register_search: abstract, agencies, signing, publication and
    effective dates, citation, "Amended by" notes, corrections, docket numbers,
    and links to its page and official PDF. `document_number` looks like
    2026-22292; a proclamation or executive order number is not one. The legal
    text is not returned. The record does not prove what duty applies today:
    a later document may amend or revoke this one.
    Keywords: Federal Register document, document number, FR citation, US
    proclamation, executive order, amended by, effective date, docket, PDF.
    Mots-clés : document du Federal Register, numéro de document, référence,
    proclamation américaine, décret présidentiel, modifié par, date d'entrée en
    vigueur, dossier, PDF officiel.
    """
    return await client.get_document(document_number, lang)
