"""MCP tools for House of Commons open data."""

from __future__ import annotations

from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp.modules.ourcommons import client, constants, expenditures, votes
from maplestats_mcp.modules.ourcommons.schemas import (
    ExpenditureReports,
    MemberExpenditureDetails,
    MemberExpenditures,
    MemberList,
    MemberRoles,
    MemberVotes,
    Ministry,
    PartyStandings,
    VoteDetail,
    VoteList,
)

Lang = Literal["en", "fr"]


@tool
async def ourcommons_list_members(
    province: str | None = None,
    party: str | None = None,
    constituency: str | None = None,
    name: str | None = None,
    limit: int = constants.MEMBERS_LIMIT_DEFAULT,
    lang: Lang = "en",
) -> MemberList:
    """List current Members of Parliament from the House of Commons, filtered by place, party or name.

    Use for: finding who represents a riding, all MPs of a party or province,
    or an MP's person id (needed by ourcommons_get_member_roles). Filters are
    accent-insensitive substring matches: `province` (e.g. Alberta, British
    Columbia or Colombie-Britannique, or a code such as BC),
    `party` (Liberal/Libéral, Conservative/Conservateur, Bloc Québécois,
    NDP/NPD, Green Party/Parti vert), `constituency` and `name`. Province
    and party work in English or French with either lang; results show the
    names in the feed's language. The official feed of sitting members.
    Keywords: Member of Parliament, MP, riding, constituency, House of Commons,
    party, caucus, representative, federal, who represents, ourcommons.
    Mots-clés : député, députée, circonscription, Chambre des communes, parti,
    caucus, représentant, fédéral, qui représente, ourcommons.
    """
    return await client.list_members(
        province=province,
        party=party,
        constituency=constituency,
        name=name,
        limit=limit,
        lang=lang,
    )


@tool
async def ourcommons_get_member_roles(person_id: int, lang: Lang = "en") -> MemberRoles:
    """Get one Member of Parliament's full record: seats, caucus, committees, positions and elections.

    Use for: an MP's career on the House of Commons record: every seat held
    with dates, party changes, parliamentary positions (Speaker, secretary,
    critic), committee memberships, parliamentary associations, and the
    election candidate history with results (Elected, Re-Elected, Defeated).
    `person_id` comes from ourcommons_list_members (or the id in a member's
    ourcommons.ca page address); former members work too, with history from
    the 1990s.
    Keywords: MP career, member roles, committee membership, election history,
    caucus, parliamentary secretary, Speaker, re-elected, defeated, person id.
    Mots-clés : carrière d'un député, rôles, comités, historique électoral,
    caucus, secrétaire parlementaire, président de la Chambre, réélu, défait.
    """
    return await client.get_member_roles(person_id=person_id, lang=lang)


@tool
async def ourcommons_get_party_standings(lang: Lang = "en") -> PartyStandings:
    """Get current party standings in the House of Commons, by party and by province or territory.

    Use for: seats held now by each party (Liberal, Conservative, Bloc,
    NDP, Green, independents), and how each province or territory's seats
    split between parties. Vacant seats appear as party 'Vacant'.
    Keywords: party standings, seats, House of Commons, current, Liberal,
    Conservative, majority, minority, province, distribution of seats.
    Mots-clés : répartition des sièges, partis, Chambre des communes, actuel,
    libéral, conservateur, majorité, minorité, province.
    """
    return await client.get_party_standings(lang=lang)


@tool
async def ourcommons_get_ministry(lang: Lang = "en") -> Ministry:
    """Get the current Ministry (federal Cabinet) in order of precedence, with titles and start dates.

    Use for: who is Prime Minister and which minister holds which portfolio
    now, with the date each took office and their province.
    Keywords: Cabinet, Ministry, ministers, Prime Minister, portfolio, order
    of precedence, federal government, minister of finance.
    Mots-clés : Conseil des ministres, ministère, ministres, premier ministre,
    portefeuille, ordre de préséance, gouvernement fédéral, ministre des Finances.
    """
    return await client.get_ministry(lang=lang)


@tool
async def ourcommons_list_expenditure_reports(lang: Lang = "en") -> ExpenditureReports:
    """List the House of Commons' quarterly Members' Expenditures Reports, newest first.

    Each report covers one fiscal quarter (fiscal_year 2027 is 2026-2027; quarter 1 is
    April to June). The reports run from 2020-2021 Q2; pass fiscal_year and quarter to
    ourcommons_get_member_expenditures or ourcommons_get_member_expenditure_details.
    Use for: which periods of MP spending are published, the latest quarter available.
    Keywords: MP expenses, Members' Expenditures Report, House of Commons, proactive
    disclosure, quarterly report, member spending, office budget, fiscal year.
    Mots-clés : dépenses des députés, Rapport sur les dépenses des membres, Chambre des
    communes, divulgation proactive, rapport trimestriel, budget de bureau, exercice
    financier, frais des députés.
    """
    return await expenditures.list_expenditure_reports(lang=lang)


@tool
async def ourcommons_get_member_expenditures(
    fiscal_year: int | None = None,
    quarter: int | None = None,
    name: str | None = None,
    constituency: str | None = None,
    caucus: str | None = None,
    sort_by: Literal["total", "salaries", "travel", "hospitality", "contracts", "name"] = "total",
    limit: int = constants.EXPENDITURES_LIMIT_DEFAULT,
    lang: Lang = "en",
) -> MemberExpenditures:
    """MPs' spending in one quarter from the House of Commons Members' Expenditures
    Report: salaries of staff, travel, hospitality and contracts (leases, advertising,
    office operations), in dollars, per member, with totals over the matches.

    Leave fiscal_year and quarter out for the latest report (fiscal_year 2027 is
    2026-2027, quarter 1 is April to June). Filters are accent-insensitive substrings:
    name ("Last, First"), constituency, caucus (Liberal, Conservative, Bloc Québécois,
    NDP, Green, Independent, in English or French). sort_by orders largest first (name
    alphabetically). One quarter per call, no year-to-date. limit is 1-500.
    Use for: which MPs spent most on travel, an MP's office spending, spending by party,
    comparing members' budgets.
    Keywords: MP expenses, member spending, travel expenses, hospitality, contracts,
    office budget, House of Commons, proactive disclosure, Members' Expenditures Report,
    MP salaries.
    Mots-clés : dépenses des députés, frais de déplacement, frais d'accueil, contrats,
    budget de bureau, Chambre des communes, divulgation proactive, salaires du personnel,
    dépenses par parti.
    """
    return await expenditures.get_member_expenditures(
        fiscal_year, quarter, name, constituency, caucus, sort_by, limit, lang
    )


@tool
async def ourcommons_get_member_expenditure_details(
    name: str,
    constituency: str | None = None,
    fiscal_year: int | None = None,
    quarter: int | None = None,
    categories: list[Literal["travel", "hospitality", "contract"]] | None = None,
    lang: Lang = "en",
) -> MemberExpenditureDetails:
    """One MP's itemized expenses in one quarter: every trip (dates, from, places
    visited, purpose, traveller, transport, lodging, meals), hospitality event
    (date, place, attendees, purpose, supplier) and contract (supplier, description,
    date), with the category totals from the quarter's summary.

    name is a substring of "Last, First" that must match one member; add
    constituency when it matches several. Leave fiscal_year and quarter out for the
    latest report. categories picks travel, hospitality and/or contract (default all).
    Travel lines can predate the quarter (late claims) or be negative (corrections).
    Use for: where an MP travelled, who an MP paid for office rent or advertising,
    checking a member's hospitality spending.
    Keywords: MP travel expenses, itemized expenses, hospitality, suppliers, contracts,
    office lease, House of Commons, proactive disclosure, member spending, trips.
    Mots-clés : frais de déplacement d'un député, dépenses détaillées, frais d'accueil,
    fournisseurs, contrats, bail de bureau, Chambre des communes, divulgation proactive,
    voyages.
    """
    return await expenditures.get_member_expenditure_details(
        name, constituency, fiscal_year, quarter, list(categories) if categories else None, lang
    )


@tool
async def ourcommons_list_votes(
    session: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    result: str | None = None,
    keyword: str | None = None,
    bill: str | None = None,
    limit: int = constants.VOTES_LIMIT_DEFAULT,
    lang: Lang = "en",
) -> VoteList:
    """List the House of Commons' recorded votes (divisions) of one session, newest first.

    Use for: which votes a session held, those on a bill (bill like 'C-28'), on a word of
    the subject (whole words, any case or accent), in a date range (YYYY-MM-DD) or with a
    result (Agreed To, Negatived, Tie), each with yeas, nays, paired and bill number, and
    the tally by result and type of business. session is parliament-session such as '45-1'
    (default the newest; 38-1, 2004, onward; sessions_available lists them). limit is 1-300.
    Pass session and vote_number to ourcommons_get_vote for each member's ballot, or use
    ourcommons_get_member_votes for one member's record.
    Keywords: House of Commons vote, recorded division, yeas and nays, vote on a bill, second
    reading, third reading, confidence vote, Agreed To, Negatived, how many votes.
    Mots-clés : vote à la Chambre des communes, vote par appel nominal, division, pour et
    contre, vote sur un projet de loi, deuxième lecture, troisième lecture, vote de confiance,
    adoptée, rejetée.
    """
    return await votes.list_votes(
        session=session,
        start_date=start_date,
        end_date=end_date,
        result=result,
        keyword=keyword,
        bill=bill,
        limit=limit,
        lang=lang,
    )


@tool
async def ourcommons_get_vote(
    session: str,
    vote_number: int,
    party: str | None = None,
    province: str | None = None,
    position: str | None = None,
    name: str | None = None,
    limit: int = constants.BALLOTS_LIMIT_MAX,
    lang: Lang = "en",
) -> VoteDetail:
    """Get how every MP voted on one House of Commons vote, with the count of each party.

    Use for: each member's yea, nay or paired on one division with party, riding and
    province, plus the totals, result, bill number and by_party table. session ('45-1') and
    vote_number come together from ourcommons_list_votes; a number not in that session is
    NotFound. Filters: party (whole names or short ones in either language: Conservative,
    Liberal, Bloc, NDP, Green, Independent; a name that is no caucus is refused, listing
    the caucuses on the vote; a known party with no ballot gives an empty list), province (name or code such as AB), position
    (yea, nay, paired) and member name. Party is the caucus on the day of the vote. Members
    absent or not voting have no ballot.
    Keywords: how MPs voted, MP ballot, party vote, yea nay paired, caucus split, free vote,
    who voted against, riding, division number, Conservative, Liberal.
    Mots-clés : comment les députés ont voté, vote par député, vote d'un parti, pour contre
    pairé, caucus, vote libre, qui a voté contre, circonscription, numéro de vote, libéral.
    """
    return await votes.get_vote(
        session=session,
        vote_number=vote_number,
        party=party,
        province=province,
        position=position,
        name=name,
        limit=limit,
        lang=lang,
    )


@tool
async def ourcommons_get_member_votes(
    person_id: int,
    session: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    position: str | None = None,
    result: str | None = None,
    keyword: str | None = None,
    bill: str | None = None,
    limit: int = constants.VOTES_LIMIT_DEFAULT,
    lang: Lang = "en",
) -> MemberVotes:
    """Get one MP's recorded votes in one session: yea, nay or paired on each division.

    Use for: how an MP voted on a bill (bill 'C-28'), on a word of the subject, within
    dates, only the nays or only the yeas, with the count of each. person_id comes from
    ourcommons_list_members; former members work from the 38th Parliament (2004). One
    session per call (default the newest, '45-1' form); votes the member missed are not
    listed. current_party, current_constituency and current_province are the member's most
    recent (current, or last held for a former member), not those of the session:
    ourcommons_get_vote has the party and riding on the day of a vote. limit is 1-300.
    Keywords: MP voting record, how did my MP vote, voting history, yea, nay, paired, bill
    vote, attendance, House of Commons, member votes.
    Mots-clés : bilan de vote d'un député, comment mon député a voté, historique de vote,
    pour, contre, pairé, vote sur un projet de loi, présence, Chambre des communes.
    """
    return await votes.get_member_votes(
        person_id=person_id,
        session=session,
        start_date=start_date,
        end_date=end_date,
        position=position,
        result=result,
        keyword=keyword,
        bill=bill,
        limit=limit,
        lang=lang,
    )
