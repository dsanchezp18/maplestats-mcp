## Submission

This is a new submission.

## R CMD check results

0 errors | 0 warnings | 1 note

* checking CRAN incoming feasibility: "New submission".

## Test environments

* Local: Windows 11, R 4.5.2 (`R CMD check --as-cran`).

## Internet use

The package reads public web services: Statistics Canada, the Bank of Canada and
CMHC directly, and the MapleStats server for other sources. Tests run against recorded
responses and need no network; the one live test is skipped unless
`MAPLESTATS_LIVE=1`. Examples that use the network are wrapped in
`@examplesIf interactive()`; the others only create a client.
`maple_download()` writes only to `tools::R_user_dir("maplestats", "cache")`
or a folder the user gives, when the user calls it. Tests write to a temporary
folder; no example downloads anything outside `interactive()`.
