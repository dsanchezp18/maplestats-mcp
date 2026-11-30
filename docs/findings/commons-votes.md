# House of Commons recorded votes

Checked live 2026-11-28 and 2026-11-29. Built as three tools in the `ourcommons_`
module: `ourcommons_list_votes`, `ourcommons_get_vote` and
`ourcommons_get_member_votes`. Recorded votes are in scope by the owner's decision of
2026-11-28. LEGISinfo bills are not.

## Where the data are

The House publishes its votes as XML. English is on www.ourcommons.ca under
`/members/en/` and French on www.noscommunes.ca under `/deputes/fr/`. The old
`/members/fr/` path answers a 404 page.

| Feed | Path (English) | Holds |
|---|---|---|
| Session list | `votes/xml?s=45-1` | Every vote of one session. Without `s` it gives the newest session. The open-data page documents `parlSession=`, but that parameter is ignored and always returns the newest session. |
| One vote | `votes/{parliament}/{session}/{number}/xml` | One ballot per member who voted, with the party, riding and province held **on the day of the vote**. |
| One member | `{person id}/votes/xml?s=45-1` | One member's votes in one session. Every row carries the member's **most recent** caucus, riding and province (the current ones, or the last held for a former member). |
| Session menu | `votes` (HTML) | The session menu lists every session the feeds have: 13 on 2026-11-28, from 38-1 (2004) to 45-1. The first entry is the current session. |

robots.txt disallows only `/Embed/`, `/ErrorPage/`, `/ParlDataWidgets/`,
`/PublicationSearch/` and `/Search/`. The votes feed answered HTTP 403 from the
development machine on 2026-10-10. It answered 200 again by 2026-11-28. Requests go
through the module's shared limiter at 2 a second.

## Quirks that shaped the tools

- **Unknown ids give an empty 200, not a 404.** An unknown session, vote number or
  person id answers HTTP 200 with an empty array. The tools check a session against the
  menu. A vote number is checked against the session's own list, and a person id
  against the member list, so a mistake is reported as `NotFound`.
- **The member feed shows today's affiliation on old votes.** All 886 of Pierre
  Poilievre's 44-1 rows say Battle River—Crowfoot, Alberta. His ballot on 44-1 vote 1
  says Carleton, Ontario. `ourcommons_get_member_votes` therefore names these fields
  `current_party`, `current_constituency` and `current_province` (for a former member,
  the last seat held: Justin Trudeau's 44-1 rows say Liberal, Papineau), and its coverage text
  points to `ourcommons_get_vote` for the affiliation on the day. Reading the true
  affiliation for every row would take one ballots file per vote (886 requests for that
  session), so the member tool does not do it.
- **Party names.** Filters take a caucus's whole name or a short name in either
  language (Bloc, BQ, NDP, NPD, Liberals, libéraux, Green, Verts, Independents). A
  filter never matches a name inside another one: "Conservative" does not find
  "Independent Conservative". A name that is no caucus is refused with `InvalidInput`
  listing the caucuses that voted; a known party with no ballot on the vote gives an
  empty list and a note naming the caucuses present.
- **Session menu failures.** When the HTML menu cannot be read and a full session id
  was given, that session's feed is read directly. If no session was given, the call
  fails as an upstream error. A failed menu read is remembered for two minutes.
- **Totals reconcile.** The yeas, nays and paired in the session list equal the counts
  of ballots in each vote file. This was checked on every vote of 43-1 and on 11 more
  votes from 38-1 to 45-1.

## Terms

House of Commons open data, under the House's terms (see `HOUSE_OF_COMMONS_TERMS` in
`shared/licences.py`).
