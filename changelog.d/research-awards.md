### Added

- Research-council awards (`research_awards_*`, 3 tools): the yearly open-data files of
  NSERC (fiscal years from 1991), SSHRC (from 1998) and CIHR (from 2000), under the Open
  Government Licence - Canada. `research_awards_search` finds who was paid and for what by
  words of the project title or keywords, recipient, institution, province, program,
  research area and amount, with co-applicants, partner organizations and project
  summaries on request; `research_awards_summarize` totals the amounts paid and counts
  distinct awards by council, institution, province, program, research area or fiscal
  year; `research_awards_list_files` lists the files, their years, sizes and dates. Every
  amount is the payment made in one fiscal year (April to March, nominal dollars), an
  instalment of a multi-year award and never its total, and an award paid in several
  years is counted once (SSHRC's files before 2020 carry only a key that can change from
  year to year, and the result says so). NSERC's yearly files (up to 57 MB) are read in 2 MB range
  requests, one request at a time per council server (parallel ranges made the servers
  refuse connections) and paced by a rate limit, into a local folder capped at 512 MB
  (`MAPLE_RESEARCH_AWARDS_CACHE_DIR`; each file at most 320 MB, least recently used
  files removed first); the download resumes from the last byte written after a dropped
  connection, bytes of two versions of a file are never joined (a changed file starts
  again from the first byte), and a read that cannot finish raises an error naming the
  file instead of returning part of it. Several server processes may share the folder:
  operating-system file locks keep to one request in flight per council server and one
  writer per file. The largest NSERC years take about 170 s, past one call's 75 s budget
  (about three calls from a cold folder, two such years about five): the call says how
  far it got and how many more it needs, the bytes stay on disk, and repeating the call
  continues from there. A call reads at most six council-year files, six companion files
  with `include_team`, and the rows of about 160 MB of parsed files as the cache counts
  them (two of the largest NSERC years), reckoned from the sizes the files declare.
