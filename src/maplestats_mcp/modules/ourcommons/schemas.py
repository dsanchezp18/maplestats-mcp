"""Typed responses for the House of Commons open data module."""

from __future__ import annotations

import datetime as dt
from datetime import date, datetime

from pydantic import BaseModel, Field

from maplestats_mcp.shared.models import Provenance


class Member(BaseModel):
    person_id: int = Field(description="Pass this to ourcommons_get_member_roles.")
    honorific: str | None = None
    first_name: str
    last_name: str
    constituency: str
    province: str
    party: str
    elected: datetime | None = Field(description="Start of the current mandate.")


class MemberList(BaseModel):
    members: list[Member]
    total_members: int = Field(description="Members matching the filters, before the limit.")
    truncated: bool
    provenance: Provenance


class SeatRole(BaseModel):
    constituency: str
    province: str
    party: str
    start: datetime | None
    end: datetime | None


class CaucusRole(BaseModel):
    party: str
    parliament: int | None
    start: datetime | None
    end: datetime | None


class PositionRole(BaseModel):
    title: str
    start: datetime | None
    end: datetime | None


class CommitteeRole(BaseModel):
    committee: str
    role: str
    parliament: int | None
    session: int | None
    start: datetime | None
    end: datetime | None


class AssociationRole(BaseModel):
    organization: str
    role: str
    title: str | None


class ElectionRun(BaseModel):
    election_type: str
    election_date: datetime | None
    constituency: str
    province: str
    party: str
    result: str = Field(description="For example 'Elected', 'Re-Elected', 'Defeated'.")


class MemberRoles(BaseModel):
    person_id: int
    honorific: str | None
    first_name: str
    last_name: str
    seats: list[SeatRole]
    caucus_roles: list[CaucusRole]
    parliamentary_positions: list[PositionRole]
    committee_roles: list[CommitteeRole]
    associations: list[AssociationRole]
    election_history: list[ElectionRun]
    provenance: Provenance


class PartyStanding(BaseModel):
    province: str
    party: str
    seats: int


class PartyTotal(BaseModel):
    party: str
    seats: int = Field(
        description="Computed by MapleStats: the party's seats summed over by_province."
    )


class PartyStandings(BaseModel):
    total_seats: int = Field(
        description="Computed by MapleStats: the sum of every by_province seat count."
    )
    by_party: list[PartyTotal]
    by_province: list[PartyStanding]
    provenance: Provenance


class Minister(BaseModel):
    person_id: int
    order_of_precedence: int
    honorific: str | None
    first_name: str
    last_name: str
    title: str
    province: str
    start: datetime | None
    end: datetime | None


class Ministry(BaseModel):
    ministers: list[Minister]
    provenance: Provenance


class ExpenditureReport(BaseModel):
    fiscal_year: int = Field(description="The year the fiscal year ends: 2027 is 2026-2027.")
    fiscal_year_label: str = Field(description="'2026-2027'.")
    quarter: int = Field(description="1 is April to June, 4 is January to March.")
    period_start: date
    period_end: date
    url: str


class ExpenditureReports(BaseModel):
    total_reports: int
    reports: list[ExpenditureReport] = Field(description="Newest first.")
    provenance: Provenance


class MemberExpenditure(BaseModel):
    name: str = Field(description="'Last, First' as the report writes it, with 'Hon.'.")
    constituency: str
    caucus: str
    salaries: float | None = Field(
        description="Salaries of the member's employees, dollars; None where the report is blank."
    )
    travel: float | None
    hospitality: float | None
    contracts: float | None = Field(
        description="Service contracts, advertising, office leases and operations, gifts, training."
    )
    total: float | None = Field(
        description="Sum of the categories reported; blank ones are left out, not read as 0."
    )


class ExpenditureTotals(BaseModel):
    salaries: float | None
    travel: float | None
    hospitality: float | None
    contracts: float | None
    total: float | None


class MemberExpenditures(BaseModel):
    fiscal_year: int
    quarter: int
    period_start: date
    period_end: date
    members_in_report: int
    total_matches: int
    totals: ExpenditureTotals = Field(description="Sums over every match, before limit.")
    members: list[MemberExpenditure]
    provenance: Provenance


class TravelLine(BaseModel):
    start_date: date | None
    end_date: date | None
    departure: str
    places_visited: str
    purpose: str
    traveller_name: str | None = Field(description="Blank for some designated travellers.")
    traveller_type: str = Field(description="Member, Designated Traveller, Dependant, Employee...")
    transportation: float | None
    accommodation: float | None
    meals_and_incidentals: float | None
    total: float | None = Field(
        description="Negative for a refund or correction of an earlier trip."
    )


class HospitalityLine(BaseModel):
    event_date: date | None
    location: str
    attendees: int | None
    purpose: str
    supplier: str
    amount: float | None = Field(description="This supplier's amount.")
    event_total: float | None = Field(
        description="The event's total; an event paid to several suppliers has one line each."
    )


class ContractLine(BaseModel):
    supplier: str
    description: str
    contract_date: date | None
    total: float | None


class MemberExpenditureDetails(BaseModel):
    name: str
    constituency: str
    caucus: str
    fiscal_year: int
    quarter: int
    period_start: date
    period_end: date
    travel_total: float | None = Field(description="As in the quarter's summary.")
    hospitality_total: float | None
    contracts_total: float | None
    travel: list[TravelLine] | None = Field(description="None when not asked for.")
    hospitality: list[HospitalityLine] | None
    contracts: list[ContractLine] | None
    provenance: Provenance


class VoteSession(BaseModel):
    session: str = Field(
        description="'45-1': the parliament number, a hyphen, the session number. Pass it as "
        "`session`."
    )
    parliament: int
    session_number: int
    label: str = Field(
        description="The House's own text for the session, in the call's language, with its dates."
    )
    current: bool = Field(description="The newest session, the one the House lists first.")


class VoteTally(BaseModel):
    name: str = Field(description="A result or a vote type, as the House names it.")
    votes: int


class VoteSummary(BaseModel):
    session: str = Field(description="'45-1'.")
    vote_number: int = Field(
        description="The House's vote (division) number, counted from 1 within the session. "
        "Pass it with `session` to ourcommons_get_vote."
    )
    date: dt.date
    decided_at: dt.datetime = Field(
        description="When the vote was decided, Ottawa local time as the feed gives it (no "
        "time zone)."
    )
    subject: str = Field(description="What the House voted on, as the feed words it.")
    result: str = Field(
        description="'Agreed To', 'Negatived' or 'Tie' ('Adoptée', 'Rejetée', 'Égalité')."
    )
    yeas: int | None = Field(description="None where the House leaves the total blank.")
    nays: int | None
    paired: int | None = Field(
        description="Members paired (one from each side agreeing to stay away); not a yea or a nay."
    )
    vote_type: str = Field(
        description="The House's type of business: Legislative Process, Supply, Report Stage, "
        "Ways and means, Private Members' Motions, Routine Proceedings, Other..."
    )
    bill: str | None = Field(
        description="The bill number the vote relates to ('C-28'), None for a vote on a motion."
    )
    url: str = Field(description="The House's page for this vote.")


class VoteList(BaseModel):
    session: str = Field(description="The session listed: the one asked for, else the current one.")
    votes: list[VoteSummary] = Field(description="Newest first.")
    total_matches: int = Field(description="Votes matching the filters, before the limit.")
    returned_count: int
    truncated: bool
    by_result: list[VoteTally] = Field(
        description="Computed by MapleStats: the matching votes by result, before the limit."
    )
    by_type: list[VoteTally] = Field(
        description="Computed by MapleStats: the matching votes by type of business, before "
        "the limit."
    )
    sessions_available: list[VoteSession] = Field(description="Newest first.")
    provenance: Provenance


class VoteBallot(BaseModel):
    person_id: int = Field(description="The House's person id, as in ourcommons_list_members.")
    first_name: str
    last_name: str
    party: str = Field(
        description="The member's caucus when the vote was held, as the House names it."
    )
    constituency: str
    province: str
    vote: str = Field(description="The House's label: Yea, Nay or Paired (Pour, Contre, Pairé).")
    position: str = Field(description="yea, nay or paired, from the House's own flags.")


class PositionCounts(BaseModel):
    yeas: int
    nays: int
    paired: int
    total: int = Field(description="yeas + nays + paired.")


class PartyBallots(PositionCounts):
    party: str


class VoteDetail(BaseModel):
    session: str
    vote_number: int
    date: dt.date
    decided_at: dt.datetime = Field(description="Ottawa local time, no time zone.")
    subject: str
    result: str
    vote_type: str
    bill: str | None
    yeas: int | None = Field(description="The House's total for this vote; None where blank.")
    nays: int | None
    paired: int | None
    ballots_published: int = Field(
        description="Computed by MapleStats: the ballots the House publishes for this vote, "
        "before any filter. Members absent or not voting have none."
    )
    matching: PositionCounts = Field(
        description="Computed by MapleStats: the ballots that pass the filters, before the limit. "
        "With no filter it equals ballots_published."
    )
    by_party: list[PartyBallots] = Field(
        description="Computed by MapleStats: every published ballot by caucus, before any filter."
    )
    ballots: list[VoteBallot] = Field(description="The matching ballots, in the House's order.")
    truncated: bool = Field(description="True when `limit` cut the matching ballots.")
    url: str = Field(description="The House's page for this vote.")
    provenance: Provenance


class MemberVoteRow(BaseModel):
    vote_number: int
    date: dt.date
    decided_at: dt.datetime = Field(description="Ottawa local time, no time zone.")
    subject: str
    result: str
    yeas: int | None
    nays: int | None
    paired: int | None
    vote_type: str
    bill: str | None
    vote: str = Field(description="The member's ballot as the House labels it.")
    position: str = Field(description="yea, nay or paired.")
    url: str


class MemberVotes(BaseModel):
    person_id: int
    first_name: str
    last_name: str
    current_party: str | None = Field(
        description="The member's MOST RECENT caucus, as the House's feed for this member prints "
        "it on every row: the current one, or the last one held for a former member (who holds "
        "no seat now). It is not the caucus the member sat in during `session`: a member who "
        "has since changed caucus shows the new one on every earlier vote too. The `party` of "
        "that member's ballot in ourcommons_get_vote (pass session, vote_number and name) is the "
        "caucus on the day of the vote. None when the member has no vote in the session."
    )
    current_constituency: str | None = Field(
        description="The member's MOST RECENT riding, as the feed prints it on every row: the "
        "current one, or the last held for a former member. A member who has since won another "
        "riding shows the new one on votes cast for the old one. The `constituency` of the "
        "ballot in ourcommons_get_vote is the riding on the day of the vote. None when the "
        "member has no vote in the session."
    )
    current_province: str | None = Field(
        description="The province or territory of current_constituency (the member's most "
        "recent one), not necessarily the one held when `session` voted. None when the member "
        "has no vote in the session."
    )
    session: str
    votes_recorded: int = Field(
        description="Votes in the session where the member has a ballot, before any filter."
    )
    matching: PositionCounts = Field(
        description="Computed by MapleStats: the member's ballots that pass the filters, "
        "before the limit."
    )
    votes: list[MemberVoteRow] = Field(description="Newest first.")
    truncated: bool
    provenance: Provenance
