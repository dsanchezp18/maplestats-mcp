"""Live smoke test for the House of Commons open data module."""

from __future__ import annotations

import asyncio
import os
import sys

import httpx

from maplestats_mcp.modules.ourcommons import client, expenditures, votes
from maplestats_mcp.shared.errors import InvalidInput, NotFound
from maplestats_mcp.shared.http import new_client


async def blocked_on_ci() -> bool:
    """True on a GitHub runner that ourcommons.ca answers with HTTP 403 (seen 2026-10-04).

    The same request succeeds from other networks, so this is a block on the
    runner's address range, not a fault in the module. Never skips off CI.
    """
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return False
    async with httpx.AsyncClient(timeout=30) as http:
        response = await http.get("https://www.ourcommons.ca/members/en/search/xml")
    return response.status_code == 403


async def recorded_votes() -> int:
    """Recorded votes: the House's totals must equal the ballots, in both languages.

    Checks the feeds against themselves (a vote's totals in the session list against the
    ballots file, a member's ballot against the vote's), so it needs no figure that goes
    stale when a new vote is held.
    """
    failures = 0
    listing = await votes.list_votes(limit=300)
    current = [s for s in listing.sessions_available if s.current]
    print(
        f"OK: list_votes -> session {listing.session}, {listing.total_matches} votes, "
        f"{len(listing.sessions_available)} sessions"
    )
    failures += not (
        len(current) == 1
        and current[0].session == listing.session
        and listing.total_matches >= 100
        and len(listing.sessions_available) >= 13
        and listing.votes[0].vote_number == max(v.vote_number for v in listing.votes)
        and sum(t.votes for t in listing.by_result) == listing.total_matches
    )

    latest = next(v for v in listing.votes if v.yeas is not None)
    for lang in ("en", "fr"):
        detail = await votes.get_vote(listing.session, latest.vote_number, lang=lang)
        counted = (detail.matching.yeas, detail.matching.nays, detail.matching.paired)
        # The House counted one 45-1 vote 250 ballot as both Nay and Paired, so its paired total
        # can exceed the ballots by one; yeas and nays must still match exactly.
        ok = (
            counted[:2] == (detail.yeas, detail.nays)
            and detail.paired is not None
            and 0 <= detail.paired - counted[2] <= 1
            and detail.ballots_published == sum(counted)
            and sum(p.total for p in detail.by_party) == detail.ballots_published
            and len(detail.ballots) == detail.ballots_published
            and (detail.provenance.limits is None or detail.paired != counted[2])
        )
        print(f"{'OK' if ok else 'FAIL'}: vote {latest.vote_number} ({lang}) -> {counted}")
        failures += not ok
    biggest = detail.by_party[0].party
    one_party = await votes.get_vote(listing.session, latest.vote_number, party=biggest, lang="fr")
    ok = one_party.ballots and {b.party for b in one_party.ballots} == {biggest}
    print(f"{'OK' if ok else 'FAIL'}: only {biggest} ballots with a party filter")
    failures += not ok

    # The same member's ballot in the vote's file and in the member's own feed.
    ballot = detail.ballots[0]
    member = await votes.get_member_votes(ballot.person_id, session=listing.session, limit=300)
    row = next((v for v in member.votes if v.vote_number == latest.vote_number), None)
    ok = (
        row is not None
        and row.position == ballot.position
        and member.votes_recorded > 0
        and member.current_party is not None
        and member.current_constituency is not None
    )
    print(
        f"{'OK' if ok else 'FAIL'}: {ballot.last_name} -> {member.votes_recorded} votes, same ballot"
    )
    failures += not ok

    old = await votes.list_votes(session="44-1", result="Negatived", limit=300)
    first_old = await votes.get_vote("44-1", 1)
    ok = (
        old.total_matches > 100
        and {v.result for v in old.votes} == {"Negatived"}
        and (first_old.yeas, first_old.nays, first_old.paired)
        == (first_old.matching.yeas, first_old.matching.nays, first_old.matching.paired)
    )
    print(f"{'OK' if ok else 'FAIL'}: 44-1 -> {old.total_matches} negatived, vote 1 adds up")
    failures += not ok
    # Short names reach their caucus in either language, and a name no caucus answers to is
    # refused with the caucuses the vote has (it used to give an empty list).
    bloc = await votes.get_vote("44-1", 1, party="Bloc")
    liberals = await votes.get_vote("44-1", 1, party="libéraux", lang="fr")
    ok = (
        bloc.ballots
        and {b.party for b in bloc.ballots} == {"Bloc Québécois"}
        and liberals.ballots
        and {b.party for b in liberals.ballots} == {"Libéral"}
    )
    print(f"{'OK' if ok else 'FAIL'}: party short names -> {len(bloc.ballots)} Bloc ballots")
    failures += not ok
    # A party the House knows that had no seat then is an empty list with a note, not an error.
    greens = await votes.get_vote("38-1", 1, party="Green")
    ok = not greens.ballots and "caucuses on it" in (greens.provenance.limits or "")
    print(f"{'OK' if ok else 'FAIL'}: a known party with no ballot (38-1 vote 1) -> empty list")
    failures += not ok
    try:
        await votes.get_vote("44-1", 1, party="Progressive Conservative")
        print("FAIL: a party no caucus answers to did not raise")
        failures += 1
    except InvalidInput as exc:
        ok = "Bloc Québécois" in str(exc)
        print(
            f"{'OK' if ok else 'FAIL'}: an unmatched party raises InvalidInput naming the caucuses"
        )
        failures += not ok

    # A member's own feed prints the current riding on every row; the ballot has the one held
    # on the day (Pierre Poilievre sat for Carleton in 44-1 and holds another riding now).
    carleton = (await votes.get_vote("44-1", 1, name="Poilievre")).ballots
    poilievre = await votes.get_member_votes(25524, session="44-1", limit=1)
    ok = (
        len(carleton) == 1
        and carleton[0].constituency == "Carleton"
        and poilievre.votes_recorded > 500
        and poilievre.current_constituency
    )
    print(
        f"{'OK' if ok else 'FAIL'}: 44-1 ballot says Carleton, feed says {poilievre.current_constituency}"
    )
    failures += not ok
    french = await votes.list_votes(result="Adoptée", lang="fr", limit=300)
    ok = french.total_matches > 0 and {v.result for v in french.votes} == {"Adoptée"}
    print(f"{'OK' if ok else 'FAIL'}: French list -> {french.total_matches} adoptées")
    failures += not ok

    # The House answers an unknown session, vote or person with an empty 200, so each is
    # checked another way; a former member before 2004 has an empty list, not an error.
    for what, call in (
        ("session", votes.list_votes(session="99-9")),
        ("vote", votes.get_vote(listing.session, 99999)),
        ("person", votes.get_member_votes(99999999)),
    ):
        try:
            await call
            print(f"FAIL: an unknown {what} did not raise")
            failures += 1
        except NotFound:
            print(f"OK: an unknown {what} raises NotFound")
    baker = await votes.get_member_votes(9)
    ok = baker.last_name == "Baker" and baker.votes_recorded == 0
    print(f"{'OK' if ok else 'FAIL'}: a member with no vote since 2004 -> empty list")
    failures += not ok
    return failures


async def main() -> int:
    if await blocked_on_ci():
        print("SKIP: ourcommons.ca answers HTTP 403 to this GitHub runner")
        return 0
    failures = 0
    async with new_client():
        members = await client.list_members(limit=400)
        print(f"OK: list_members -> {members.total_members} sitting members")
        if not 300 <= members.total_members <= 343:
            print("FAIL: expected 300 to 343 sitting members")
            failures += 1

        standings = await client.get_party_standings()
        sitting = sum(t.seats for t in standings.by_party if t.party != "Vacant")
        print(f"OK: party standings -> {standings.total_seats} seats, {sitting} filled")
        if standings.total_seats < 338 or sitting != members.total_members:
            print("FAIL: standings do not match the member list")
            failures += 1

        roles = await client.get_member_roles(members.members[0].person_id)
        if not roles.seats or not roles.election_history:
            print("FAIL: member roles have no seat or election history")
            failures += 1
        else:
            print(f"OK: roles of {roles.last_name} -> {len(roles.election_history)} elections")

        former = await client.get_member_roles(9, lang="fr")
        if former.last_name != "Baker" or len(former.seats) < 2:
            print("FAIL: former member 9 did not come back as Baker with two seats")
            failures += 1
        else:
            print("OK: a former member's history (French feed)")

        ministry = await client.get_ministry()
        if not ministry.ministers or ministry.ministers[0].title != "Prime Minister":
            print("FAIL: the Ministry does not start with the Prime Minister")
            failures += 1
        else:
            print(f"OK: Ministry -> {len(ministry.ministers)} ministers")

        # Members' expenditure reports: the top spender's detail CSVs must add up
        # to the quarter's summary, in English and in French.
        reports = await expenditures.list_expenditure_reports()
        latest = reports.reports[0]
        print(f"OK: {reports.total_reports} reports, latest {latest.fiscal_year} Q{latest.quarter}")
        failures += reports.total_reports < 20
        summary = await expenditures.get_member_expenditures(limit=500)
        print(f"OK: summary -> {summary.members_in_report} members, {summary.totals.total} $")
        failures += not 300 <= summary.members_in_report <= 500
        ndp = await expenditures.get_member_expenditures(caucus="NPD", limit=500, lang="fr")
        print(f"OK: NDP members in the French report -> {ndp.total_matches}")
        failures += ndp.total_matches == 0
        top = summary.members[0]
        for lang in ("en", "fr"):
            detail = await expenditures.get_member_expenditure_details(
                top.name, top.constituency, lang=lang
            )
            sums = (
                round(sum(t.total or 0.0 for t in detail.travel or []), 2),
                round(sum(h.amount or 0.0 for h in detail.hospitality or []), 2),
                round(sum(c.total or 0.0 for c in detail.contracts or []), 2),
            )
            expected = (top.travel, top.hospitality, top.contracts)
            ok = all(abs(a - (b or 0.0)) < 0.01 for a, b in zip(sums, expected, strict=True))
            print(f"{'OK' if ok else 'FAIL'}: {top.name} ({lang}) {sums} vs summary {expected}")
            failures += not ok
        try:
            await expenditures.get_member_expenditures(fiscal_year=2019, quarter=1)
            print("FAIL: a quarter before the reports did not raise")
            failures += 1
        except NotFound:
            print("OK: an unknown quarter raises NotFound")

        failures += await recorded_votes()
    print("OURCOMMONS SMOKE TEST", "FAILED" if failures else "PASSED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
