from __future__ import annotations

from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp.modules.elections_financial_returns import client, contributions
from maplestats_mcp.modules.elections_financial_returns.schemas import (
    CandidateSearchResult,
    ContributionSearchResult,
    ContributionSummary,
    ElectionList,
    FinancialReturnPart,
)

Act = Literal["after_2019", "2015_2019", "2007_2014", "2004_2006"]
RecipientType = Literal[
    "all",
    "candidates",
    "leadership_contestants",
    "nomination_contestants",
    "registered_associations",
    "registered_parties",
]
ContributorType = Literal[
    "all",
    "individuals",
    "corporations",
    "trade_unions",
    "unincorporated_associations",
    "governments",
]
ContributionType = Literal["all", "monetary", "non_monetary"]


@tool
async def elections_financial_returns_list_elections(
    act: Act = "after_2019", lang: Literal["en", "fr"] = "en"
) -> ElectionList:
    """List general elections and by-elections available for a candidate
    financial-return search under a given Canada Elections Act period.

    act is the Canada Elections Act period: after_2019 (default),
    2015_2019, 2007_2014 or 2004_2006. lang="fr" returns the portal's
    French election labels; the ids are the same in both languages.

    Use for: finding the election_id to pass into
    elections_financial_returns_search_candidates or
    elections_financial_returns_get_financial_return_part; discovering
    recent or upcoming by-elections not yet known by name.
    Keywords: elections canada, election list, by-election, general
    election, candidate, political financing, act period, election id,
    writ, campaign return.
    Mots-clés : Élections Canada, liste des élections, élection partielle,
    élection générale, candidat, financement politique, période de la
    loi, identifiant d'élection, bref, rapport de campagne, don, dons,
    contributions politiques, donateurs, financement des partis.
    """
    return await client.list_elections(act=act, lang=lang)


@tool
async def elections_financial_returns_search_candidates(
    election_id: str,
    act: Act = "after_2019",
    last_name: str = "",
    first_name: str = "",
    party_id: str = "-1",
    province_id: str = "-1",
    district_id: str = "-1",
    return_status: Literal["submitted", "amended"] = "submitted",
    offset: int = 0,
    limit: int = 300,
    lang: Literal["en", "fr"] = "en",
) -> CandidateSearchResult:
    """Search federal election candidates on Elections Canada's Political
    Financing portal, returning each match's client_id, party, and
    electoral district for use with
    elections_financial_returns_get_financial_return_part.

    An unknown election_id is NotFound. The portal returns every match at
    once (about 1,900 candidates in a general election); page with offset
    and limit (at most 300) while has_more is true. lang="fr" returns the
    French party and district names.

    Use for: finding a specific candidate's internal id before pulling
    their campaign financial return; browsing candidates by party or
    province for one election; discovering valid party_id/province_id
    values via the result's available_parties/available_provinces.
    Keywords: elections canada, candidate search, political financing,
    campaign return, client id, party, electoral district, province,
    financial disclosure.
    Mots-clés : Élections Canada, recherche de candidats, financement
    politique, rapport de campagne, identifiant, parti, circonscription,
    province, divulgation financière, don, dons, contributions
    politiques, donateurs, financement des partis.
    """
    return await client.search_candidates(
        election_id,
        act=act,
        last_name=last_name,
        first_name=first_name,
        party_id=party_id,
        province_id=province_id,
        district_id=district_id,
        return_status=return_status,
        offset=offset,
        limit=limit,
        lang=lang,
    )


@tool
async def elections_financial_returns_get_financial_return_part(
    candidate_client_id: str,
    part: str,
    election_id: str,
    act: Act = "after_2019",
    return_status: Literal["submitted", "amended"] = "submitted",
    lang: Literal["en", "fr"] = "en",
) -> FinancialReturnPart:
    """Retrieve one part of a federal election candidate's official
    Complete Financial Return -- declaration, contributions received,
    loans, expenses, transfers, or bank reconciliation.

    part is one of: "1" (Declaration), "2A" (Contributions Received),
    "2B" (Operating Loans), "2C" (Contributions Returned), "2D"
    (Transfers Received), "2E" (Other Cash Inflows), "2F" (Summary of
    Inflows), "3A" (Campaign Expenses), "3B" (Litigation/Personal
    Expenses), "3C" (Summary of Outflows), "4" (Non-Monetary
    Transfers), "5" (Unpaid Loans and Claims), "6" (Bank
    Reconciliation). candidate_client_id comes from
    elections_financial_returns_search_candidates for the same
    election_id; a candidate who did not run in that election is
    NotFound. lang="fr" downloads the French report, whose section and
    field names are French (DONNÉES_DÉTAIL, Nom_de_famille_du_candidat);
    part_label stays English.

    Use for: auditing a candidate's campaign expenses or donors; the
    declared official agent; unpaid claims or loans; bank
    reconciliation totals; any line item from an official candidate
    financial return filed under the Canada Elections Act.
    Keywords: elections canada, campaign finance, financial return,
    candidate expenses, contributions received, official agent,
    election spending, political financing, donor, campaign loan.
    Mots-clés : Élections Canada, financement de campagne, rapport
    financier, dépenses de candidat, contributions reçues, agent
    officiel, dépenses électorales, financement politique, donateur,
    prêt de campagne, don, dons, contributions politiques, donateurs,
    financement des partis.
    """
    return await client.get_financial_return_part(
        candidate_client_id,
        part,
        election_id=election_id,
        act=act,
        return_status=return_status,
        lang=lang,
    )


@tool
async def elections_financial_returns_search_contributions(
    recipient_type: RecipientType = "all",
    party: str = "",
    recipient_last_name: str = "",
    recipient_first_name: str = "",
    recipient_contains: str = "",
    contributor_last_name: str = "",
    contributor_first_name: str = "",
    province: str = "",
    contributor_type: ContributorType = "all",
    contribution_type: ContributionType = "all",
    amount_min: float | None = None,
    amount_max: float | None = None,
    date_from: str = "",
    date_to: str = "",
    return_status: Literal["submitted", "amended"] = "submitted",
    offset: int = 0,
    limit: int = 50,
    lang: Literal["en", "fr"] = "en",
) -> ContributionSearchResult:
    """Search Elections Canada's public register of political contributions
    as each recipient filed it: contributions to a federal party, candidate,
    riding association, leadership or nomination contestant, with amount,
    date and the contributor's name, city and province as filed, newest first.

    A row is one filed contribution, not a person's record: a name can
    belong to several people and one person can appear under several
    spellings. Give contributor_last_name, recipient_last_name (candidates
    and contestants only) or both date_from and date_to (YYYY-MM-DD). A
    contributor name also needs recipient_last_name, party or both dates; the
    dates span at most 366 days unless recipient_last_name or party is given.
    party is a name in English or French, or the portal's id; province is the
    contributor's two-letter code; recipient_contains keeps recipients whose
    name has those words after the search (a riding in an association's
    name: the form has no riding field). Names match whole words, a last name
    against the last name. A search over 10,000 contributions is
    InvalidInput: narrow it. Page with offset and limit (at most 200). Postal
    codes are never returned.

    Use for: contributions to one candidate, association or party in a
    period; large or corporate contributions; the contributions filed under
    a name at one recipient or in one period.
    Keywords: political donations, contributions, donors, contributor,
    who gave, party financing, riding association, leadership contest,
    campaign donation, fundraising.
    Mots-clés : dons politiques, contributions, donateurs, donateur, qui a
    donné, financement des partis, association de circonscription, course
    à la direction, don de campagne, collecte de fonds.
    """
    return await contributions.search_contributions(
        recipient_type=recipient_type,
        party=party,
        recipient_last_name=recipient_last_name,
        recipient_first_name=recipient_first_name,
        recipient_contains=recipient_contains,
        contributor_last_name=contributor_last_name,
        contributor_first_name=contributor_first_name,
        province=province,
        contributor_type=contributor_type,
        contribution_type=contribution_type,
        amount_min=amount_min,
        amount_max=amount_max,
        date_from=date_from,
        date_to=date_to,
        return_status=return_status,
        offset=offset,
        limit=limit,
        lang=lang,
    )


@tool
async def elections_financial_returns_summarize_contributions(
    group_by: Literal[
        "recipient", "party", "year", "province", "contributor_type", "financial_report"
    ] = "recipient",
    recipient_type: RecipientType = "all",
    party: str = "",
    recipient_last_name: str = "",
    recipient_first_name: str = "",
    recipient_contains: str = "",
    contributor_last_name: str = "",
    contributor_first_name: str = "",
    province: str = "",
    contributor_type: ContributorType = "all",
    contribution_type: ContributionType = "all",
    amount_min: float | None = None,
    amount_max: float | None = None,
    date_from: str = "",
    date_to: str = "",
    return_status: Literal["submitted", "amended"] = "submitted",
    limit: int = 50,
    lang: Literal["en", "fr"] = "en",
) -> ContributionSummary:
    """Total the political contributions one search of Elections Canada's
    public register matches, as recipients filed them: dollars and number of
    contributions by recipient, party, year, contributor province,
    contributor type or financial report.

    Takes the criteria and rules of
    elections_financial_returns_search_contributions. Sums come only from
    rows read; rows_covered and total_matched say how many, and a search over
    10,000 contributions is InvalidInput, not a partial sum. A total for a
    name adds the filings under that name, not one person's donations. A
    party's quarterly and annual returns list the same contribution, so
    totals are null where rows come from more than one kind of return:
    group_by="financial_report" gives each return's own. limit caps the
    groups shown (at most 200).

    Use for: how much a party, candidate or riding association recorded in
    a period; contributions by province or by year; the total filed under a
    name at one recipient.
    Keywords: total donations, fundraising totals, amount raised,
    contributions by party, donations by province, total by contributor
    name, political financing, sum of contributions, money raised.
    Mots-clés : total des dons, sommes recueillies, montant amassé,
    contributions par parti, dons par province, total par nom de donateur,
    financement politique, somme des contributions, argent recueilli.
    """
    return await contributions.summarize_contributions(
        group_by=group_by,
        recipient_type=recipient_type,
        party=party,
        recipient_last_name=recipient_last_name,
        recipient_first_name=recipient_first_name,
        recipient_contains=recipient_contains,
        contributor_last_name=contributor_last_name,
        contributor_first_name=contributor_first_name,
        province=province,
        contributor_type=contributor_type,
        contribution_type=contribution_type,
        amount_min=amount_min,
        amount_max=amount_max,
        date_from=date_from,
        date_to=date_to,
        return_status=return_status,
        limit=limit,
        lang=lang,
    )
