### Added

- `gac_aid_search_projects`, `gac_aid_get_project` and `gac_aid_summarize`: Global Affairs
  Canada's international assistance projects, from the six IATI 2.03 activity files behind
  its Project Browser (about 8,900 projects under implementation, in finalisation or
  closed; Open Government Licence - Canada). Search by words of the title or description
  in either language, recipient country or region, DAC sector, status, executing partner
  and years; read one project with its budgets and its transactions by fiscal or calendar
  year; total commitments and disbursements by country, sector, year, partner or status.
  Commitments and disbursements are always separate figures in Canadian dollars, and an
  amount attributed to a country, region or sector is the project amount times the
  percentage GAC reports for it, so totals by country or by sector do not double count.
  Under a country, region or sector filter both tools report the same totals:
  `commitment` and `disbursement` count each matching project in full, and
  `attributed_commitment` and `attributed_disbursement` count only the share under the
  filter, which is what the rows of `gac_aid_summarize` add up to.
- A country is read by its whole name, a common alternative (Vietnam, Syria, Laos, Turkey,
  Russia, Ivory Coast, DRC, the West Bank and Gaza, Burma, USA, UK) or the first words of
  its name, in English or French. Words found only inside another name are refused with
  the candidates, and the error points to `region` when the name is one: `country="Africa"`
  is not South Africa. A country or region that no project lists (France, or a code the
  IATI list keeps but GAC never uses) matches nothing and the result says so; with
  `status` set, the note says only that no project of that status lists it. `country`
  and `region` together keep projects that list either, and the `filters` echo says so.
  A five-digit sector such as 15130 includes GAC's own seven-digit codes under it
  (1513010 to 1513030), the echo lists every sector code a name resolved to, and a
  sector code in neither DAC list is refused with the codes that start like it.
- With `year_from` or `year_to`, `gac_aid_summarize` counts a project, in its rows and in
  `matching_projects`, only if it has a commitment or a disbursement dated in those years.
  The count of projects left out for lacking a start or end date covers only projects
  that pass every other filter. `gac_aid_search_projects` pages hold at most 50 projects,
  so a page of French rows stays well inside the response budget. The six files, about
  30 MB gzipped in all, are downloaded one at a time, across calls as well, and only a
  compact index of each is cached after it is parsed as a stream in the parsing pool;
  `gac_aid_get_project` stops reading at the file that holds the project.
