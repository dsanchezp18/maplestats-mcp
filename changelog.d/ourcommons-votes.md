### Added

- House of Commons recorded votes in the `ourcommons_` module, from the House's own XML
  feeds in English and French (the votes feed answered HTTP 403 from the development
  machine on 2026-10-10 and answers again; checked live 2026-11-29).
  `ourcommons_list_votes` lists a session's recorded votes (divisions), newest first,
  with yeas, nays, paired, result, type of business and the bill number, filtered by
  date range, result, whole words of the subject and bill, with the session's tally by
  result and type and the 13 sessions the House has (38-1, 2004, to 45-1).
  `ourcommons_get_vote` gives one vote's ballot for every member with the party, riding
  and province they held on the day of the vote, a table of each party's yeas, nays and
  paired, and filters by party, province, position and name; the totals equal the
  ballots (checked on every vote of 43-1 and on 11 more from 38-1 to 45-1).
  `ourcommons_get_member_votes` gives one member's votes in a session, filtered the same
  way, with the counts.
- Party filters take a caucus's whole name or a short one, in either language
  (`Bloc`, `Liberals`, `libéraux`, `NDP`, `NPD`, `néo-démocrates`, `Green`, `Verts`,
  `Independents`), and never reach a name inside another: "Conservative" does not find
  "Independent Conservative" and "Green" never a surname, and runs of spaces in a name
  count as one. A name that is no caucus (a misspelt or unlisted one) is refused with
  `InvalidInput` listing the caucuses the vote has, instead of an empty list that reads
  as "nobody of that party voted"; a party the House does know that has no ballot on the
  vote (no seat then, absent) is an empty list with a note naming the caucuses that did
  vote. Province filters take names and two-letter codes.
- `ourcommons_get_member_votes` names the member's caucus, riding and province
  `current_party`, `current_constituency` and `current_province`: the House's feed for a
  member prints the most recent ones on every row (the current ones, or the last held for
  a former member), so a member who changed caucus or riding shows the new one on earlier
  votes too (checked live 2026-11-29: Pierre Poilievre's 886 votes in 44-1 all say Battle
  River-Crowfoot, Alberta, where his ballot on 44-1 vote 1 says Carleton, Ontario; Justin
  Trudeau's 784 say Liberal, Papineau, the seat he held until 2025-04-27).
  `provenance.coverage` says so and points to `ourcommons_get_vote`, whose ballots carry
  the party and riding on the day of the vote.
- A session given in full (`'45-1'`) no longer needs the House's HTML session menu: when
  that page cannot be read (down, moved, or its markup changed) the session's own feed is
  read directly and `provenance.limits` says `sessions_available` is empty (a menu that
  failed is not asked again for 2 minutes, so a page that hangs does not slow every call);
  a session the menu does not list yet (the menu is cached for hours) is read the same
  way. An unknown
  session, vote or member is `NotFound` even though the House answers each with an empty
  200; without a session, a menu that cannot be read is an upstream error (a moved page
  included, not `NotFound`). A page that is not XML is an upstream error and is not
  cached. House of Commons terms (the Speaker's permission, no commercial use) in
  `provenance.licence`. Not covered: bills and their status (LEGISinfo), the sitting number
  and the motion text (on the House's web page for each vote, not in its feed).
