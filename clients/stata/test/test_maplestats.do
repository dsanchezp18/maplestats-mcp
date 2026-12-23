* ============================================================
* Test the maplestats command
* Author: Daniel Sanchez
* Purpose: Install the package from its folder and check every subcommand
*          against recorded responses; run it with test/run_stata.py
* Inputs:  The package folder, the replay server's address, a folder for
*          the installed copy (the three arguments)
* Outputs: None; stops at the first check that fails
* ============================================================

version 17
clear all
set more off
args package url plus

* 0. Install as a user would ----

sysdir set PLUS "`plus'"
net install maplestats, from("`package'")
which maplestats
global MAPLESTATS_URL "`url'"

* 1. Rows, types and labels ----

maplestats get boc_get_observations, series_names(FXUSDCAD) recent(12)
return list
assert r(N) == 12 & _N == 12 & r(k) == 3 & c(k) == 3
assert r(tool) == "boc_get_observations"
assert strpos(r(citation), "Source: boc.") == 1
assert `"`r(arguments)'"' == `"{"series_names": ["FXUSDCAD"], "recent": 12}"'
confirm string variable ref_date
confirm numeric variable values_fxusdcad non_numeric
assert !missing(values_fxusdcad) & missing(non_numeric)
assert "`: variable label values_fxusdcad'" == "values.FXUSDCAD"
generate date = daily(ref_date, "YMD")
assert !missing(date)

* 2. The citation stays with a saved dataset ----

tempfile saved
save "`saved'"
use "`saved'", clear
notes
assert strpos("`: char _dta[note1]'", "Source: boc.") == 1
assert "`: char _dta[maplestats_tool]'" == "boc_get_observations"

* 3. Unsaved data are kept without clear, and when a call fails ----

replace date = 0
capture noisily maplestats get boc_get_observations, series_names(FXUSDCAD) recent(3)
assert _rc == 4 & _N == 12
capture noisily maplestats get boc_get_observations, series_names(NOPE_XX) recent(3) clear
assert _rc == 498 & _N == 12
capture noisily maplestats get boc_get_observations, serie(FXUSDCAD) clear
assert _rc == 198 & _N == 12
capture noisily maplestats get no_such_tool, clear
assert _rc == 198 & _N == 12

* 4. Two series, whose shared notes are written back ----

maplestats get wds_get_data_from_vectors, vector_ids(2062810 2062811) latest_n(3) clear
assert _N == 6 & r(n_citations) == 2
assert "`: format context_notes'" == "%24s"
assert !inlist(substr(context_notes, 1, 12), "shared_notes")
assert "`: char _dta[note0]'" != ""

* 5. Search, describe and plan ----

maplestats search "bank of canada exchange rate"
assert r(N) > 0 & strpos(r(tools), "boc_") > 0
maplestats search zzqx
assert r(N) == 0
maplestats describe boc_get_observations
assert strpos(r(options), "series_names") > 0 & r(required) == "series_names"
maplestats describe cgc_exports_query
assert strpos(r(options), "grain") > 0
maplestats plan "Unemployment rate in Alberta"
assert strpos(r(tools), "ab_economic_list_tables") > 0
assert _N == 6

* 6. Scripts and raw results go to files in Stata's working directory ----

local start "`c(pwd)'"
quietly cd "`plus'"
maplestats code boc_get_observations, series_names(FXUSDCAD) recent(3) saving("fetch boc.do")
assert r(filename) == "fetch boc.do" & r(language) == "stata" & r(source_url) != ""
confirm file "fetch boc.do"
capture noisily maplestats code boc_get_observations, series_names(FXUSDCAD) recent(3) ///
    saving("fetch boc.do")
assert _rc == 602
maplestats raw boc_get_observations, series_names(FXUSDCAD) recent(3) ///
    saving("fetch boc.do", replace)
assert fileread("fetch boc.do") != "" & strpos(fileread("fetch boc.do"), "{") == 1
quietly cd "`start'"
maplestats code boc_get_observations, series_names(FXUSDCAD) recent(3)

capture noisily maplestats code boc_get_observations, series_names(FXUSDCAD) language(all)
assert _rc == 198

* A result that is empty or wider than maxvar leaves the data in memory ----

local base = subinstr("`url'", "/mcp", "", 1)
clear
set maxvar 2048
quietly set obs 1
generate kept = 1
global MAPLESTATS_URL "`base'/wide"
capture noisily maplestats get boc_get_observations, series_names(FXUSDCAD) clear
assert _rc == 900 & kept == 1
global MAPLESTATS_URL "`base'/empty"
capture noisily maplestats get boc_get_observations, series_names(FXUSDCAD) clear
assert _rc == 2000 & kept == 1
global MAPLESTATS_URL "`url'"

* Series the server refused are reported, and are never the rows ----

global MAPLESTATS_URL "`base'/refused"
capture noisily maplestats get boc_get_observations, series_names(FXUSDCAD) clear
assert _rc == 498 & kept == 1
global MAPLESTATS_URL "`base'/partial"
maplestats get boc_get_observations, series_names(FXUSDCAD) clear
assert _N == 1 & v == 1 & r(n_failed) == 2 & strpos(r(limits), "cut at 1 row") == 1
notes
assert strpos("`: char _dta[note3]'", "Not returned: vector_id 7") == 1
assert "`: char _dta[note6]'" == "Caution: use with care"
global MAPLESTATS_URL "`url'"

* A file name without a suffix gets one ----

quietly cd "`plus'"
maplestats code boc_get_observations, series_names(FXUSDCAD) recent(3) saving(plain)
assert r(filename) == "plain.do"
confirm file "plain.do"
quietly cd "`start'"

* 7. Wrong commands and an unreachable server ----

capture noisily maplestats
assert _rc == 198
capture noisily maplestats fetch
assert _rc == 198
global MAPLESTATS_URL "http://127.0.0.1:9/mcp"
capture noisily maplestats search rent
assert _rc == 677

display "ALL CHECKS PASSED"
exit, clear STATA
