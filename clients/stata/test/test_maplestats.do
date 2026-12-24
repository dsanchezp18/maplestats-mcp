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
assert r(N) == 12 & _N == 12 & r(k) == 2 & c(k) == 2
assert r(tool) == "boc_get_observations"
assert strpos(r(citation), "Source: boc.") == 1
assert `"`r(arguments)'"' == `"{"series_names": ["FXUSDCAD"], "recent": 12}"'
assert r(timevar) == "ref_date" & "`r(panelvar)'" == "" & r(dropped) == "non_numeric"
assert "`: format ref_date'" == "%td" & !missing(fxusdcad)
assert ref_date[1] == td(09nov2026)
assert "`: variable label fxusdcad'" == "USD/CAD (Canadian dollars per US dollar)"
maplestats get boc_get_observations, series_names(FXUSDCAD) recent(12) rawdates allvars clear
confirm string variable ref_date
assert c(k) == 3 & missing(non_numeric)

* 2. The citation stays with a saved dataset ----

tempfile saved
save "`saved'"
use "`saved'", clear
notes
assert strpos("`: char _dta[note1]'", "Source: boc.") == 1
assert "`: char _dta[maplestats_tool]'" == "boc_get_observations"

* 3. Unsaved data are kept without clear, and when a call fails ----

generate mine = 0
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
assert _N == 6 & r(n_citations) == 2 & c(k) == 10 & r(panelvar) == "vector_id"
assert "`: format ref_period'" == "%tm" & ref_period[1] == tm(2026m8)
assert "`: variable label value'" == "Value (Persons, thousands)"
maplestats get wds_get_data_from_vectors, vector_ids(2062810 2062811) latest_n(3) clear allvars
assert c(k) > 20 & "`: format notes'" == "%24s"
assert !inlist(substr(notes, 1, 12), "shared_notes")
assert "`: char _dta[note0]'" != ""

* 5. Shortcuts, tsset, wide, and data beside the ones in memory ----

maplestats vector v2062810 v2062811, last(3) long timevar(month) clear
assert r(tool) == "wds_get_data_from_vectors" & r(timevar) == "month"
quietly tsset
assert r(panelvar) == "vector_id" & r(timevar) == "month"
maplestats boc FXUSDCAD, last(12) clear
assert _N == 12 & date[1] < date[12] & r(timevar) == "date"
maplestats vector 2062810 2062811, last(3) clear
assert _N == 3 & c(k) == 3 & v2062810[1] == 21913.4 & "`: format date'" == "%tm"
assert "`: variable label v2062811'" == "Employment (Persons, thousands)"
assert strpos("`: char v2062811[note1]'", "Canada;Employment;") == 1
capture noisily maplestats boc FXUSDCAD, recent(3) append merge(1:1 ref_date)
assert _rc == 198

generate mine = _n
maplestats vector 2062815, latest_n(12) merge(1:1 date, keep(match) nogenerate)
assert _N == 3 & !missing(v2062815) & mine == _n & c(frame) == "default"
maplestats cite
assert r(N) == 3
maplestats cite, bibtex saving(`plus'/sources)
assert strpos(fileread("`plus'/sources.bib"), "@misc{statcan_v2062810,") == 1
capture noisily maplestats vector 2062815, latest_n(12) merge(1:1 nothing)
assert _rc & _N == 3 & c(frame) == "default"
quietly frame dir
assert wordcount("`r(frames)'") == 1

maplestats vector 2062815, latest_n(3) long clear
maplestats vector 2062810 2062811, latest_n(3) append
assert _N == 9 & "`: format date'" == "%tm"
maplestats cite
assert r(N) == 3
maplestats boc FXUSDCAD, recent(3) frame(rates)
assert _N == 9 & c(frame) == "default"
frame rates: assert _N == 3
capture noisily maplestats boc FXUSDCAD, recent(12) frame(rates)
assert _rc == 110
capture noisily maplestats boc NOPE_XX, recent(3) frame(rates, replace)
assert _rc == 498
frame rates: assert _N == 3
maplestats boc FXUSDCAD, recent(12) frame(rates, replace)
frame rates: assert _N == 12
frame drop rates

* Names, periods, and merge by the time variable of the data in memory ----

maplestats vector labour=2062810 jobs = v2062811, from(2026m7) to(2026q3) clear
assert r(tool) == "wds_get_data_by_reference_period_range"
assert _N == 3 & c(k) == 3 & jobs[1] < labour[1]
assert "`: variable label jobs'" == "Employment (Persons, thousands)"
rename date month
tsset month
maplestats vector unrate=v2062815, last(12) merge
assert _N == 3 & c(k) == 4 & !missing(unrate) & "`: char _dta[_TStvar]'" == "month"
maplestats cite
assert r(N) == 3

* A panel gets each period's value on every row, and no new rows.

keep month
expand 2
bysort month: generate firm = _n
tsset, clear
maplestats vector unrate=v2062815, last(12) merge
assert _N == 6 & !missing(unrate)
rename month period
maplestats vector rate=v2062815, last(12) merge(m:1 period, keep(master match))
assert _N == 6 & rate == unrate & _merge == 3

* What cannot be merged stops, and keeps the data.

capture noisily maplestats vector 2062810 2062811, last(3) long merge timevar(period)
assert _rc == 459 & _N == 6
capture noisily maplestats boc usd=FXUSDCAD, last(12) merge
assert _rc == 111 & _N == 6 & c(k) == 5
generate day = td(09nov2026)
format day %td
maplestats boc usd=FXUSDCAD, from(20260701) to(30sep2026) merge
assert _N == 6 & !missing(usd)

foreach options in "last(3) from(2020)" "to(2020)" "from(2020m13)" "from(2021) to(2020)" ///
    "last(0)" "last(3) long wide" {
    capture noisily maplestats vector 2062815, `options' clear
    assert _rc & _N == 6
}
foreach series in "a=v2062815 a=v2062810" "a=" "=v2062815" "2a=v2062815" {
    capture noisily maplestats vector `series', last(3) clear
    assert inlist(_rc, 7, 198) & _N == 6
}
capture noisily maplestats vector a=v2062815, last(3) long clear
assert _rc == 198 & _N == 6

* merge without a period asks for the span of the data in memory, on made-up series.

clear
set obs 24
generate firm = cond(_n > 12, 2, 1)
bysort firm: generate month = tm(2021m1) + _n - 1
format month %-tm
tsset firm month
maplestats vector rate=v1001, merge
assert strpos(`"`r(arguments)'"', "2021-01-01") & strpos(`"`r(arguments)'"', "2021-12-31")
assert _N == 24 & rate == year(dofm(month)) * 10000 + month(dofm(month)) * 100 + 1
generate change = D.rate
capture noisily maplestats vector month=v1001, merge(m:1 month)
assert _rc == 198 & _N == 24
capture noisily maplestats vector q=v2001, merge
assert _rc == 111 & _N == 24
capture noisily maplestats vector q=v2001, merge()
assert _rc == 198 & _N == 24

* A plain numeric year is a year; another date variable is never used unasked.

clear
set obs 4
generate firm = _n
generate founded = 2019 + _n
format founded %ty
capture noisily maplestats vector gdp=v3001, merge
assert _rc == 111 & _N == 4
generate year = 2021
maplestats vector gdp=v3001, merge
assert gdp == 20210101
maplestats vector gdp2=v3001, merge(m:1 year, keep(match) nogenerate)
assert gdp2 == gdp & _N == 4

* Daily data can take a monthly series by a month variable.

clear
set obs 60
generate date = td(01jan2020) + _n - 1
format date %d
generate month = mofd(date)
format month %tm
tsset date
capture noisily maplestats vector rate=v1001, merge timevar(date)
assert _rc == 198 & _N == 60
maplestats vector rate=v1001, merge timevar(month)
assert rate[1] == 20200101 & rate[60] == 20200201
maplestats boc b=MADEB a=MADEA, clear
unab order : _all
assert "`order'" == "date b a"

* With frequency(), last() counts whole months, not dates.

local now = mofd(daily(c(current_date), "DMY"))
maplestats boc MADEA, last(24) frequency(monthly) clear
assert date[1] == dofm(`now' - 24) & date[2] == dofm(`now') - 1
maplestats boc MADEA, from(2020jan) to(feb2020) clear
assert date[_N] == td(28feb2020)
foreach date in "1/2/2020" "0101-01-01" "99999999" {
    capture noisily maplestats boc MADEA, from(`date') clear
    assert _rc == 198
}
maplestats desc boc_get_observations
maplestats vector 2062815, last(3) rawdates clear
confirm string variable ref_period

* A step that fails after the rows arrive keeps the data, and units never mix ----

sysuse auto, clear
quietly replace price = 1
capture noisily maplestats boc FXUSDCAD, recent(3) clear timevar(fxusdcad)
assert _rc == 110 & _N == 74 & price[1] == 1
clear
quietly set obs 1
generate date = tq(2026q1)
format date %tq
capture noisily maplestats get wds_get_data_from_vectors, vector_ids(2062815) latest_n(3) ///
    timevar(date) append
assert _rc == 198 & _N == 1
capture noisily maplestats boc FXUSDCAD, recent(3) cache(, replace) clear
assert _rc == 198

* merge says which variables it does not bring ----

maplestats boc FXUSDCAD, recent(3) clear
maplestats boc FXUSDCAD, recent(12) merge(1:1 date)
assert _N == 12
maplestats cite
assert r(N) >= 1

* A cached call reads its file, not the server; another server has its own ----

maplestats boc FXUSDCAD, recent(12) cache("`plus'/my cache") clear
local file `"`r(cache_file)'"'
tempfile edited
filefilter `"`file'"' "`edited'", from("1.4123") to("1.9999")
assert r(occurrences) >= 1
copy "`edited'" `"`file'"', replace
maplestats boc FXUSDCAD, recent(12) cache("`plus'/my cache") clear
assert _N == 12 & fxusdcad[_N] == 1.9999
global MAPLESTATS_CACHE "`plus'/my cache"
maplestats boc FXUSDCAD, recent(12) clear
assert fxusdcad[_N] == 1.9999
global MAPLESTATS_CACHE
maplestats boc FXUSDCAD, recent(12) cache("`plus'/my cache", replace) clear
assert fxusdcad[_N] == 1.4123
global MAPLESTATS_URL "http://127.0.0.1:9/mcp"
capture noisily maplestats boc FXUSDCAD, recent(12) cache("`plus'/my cache") clear
assert _rc == 677 & _N == 12
global MAPLESTATS_URL "`url'"

* 6. Search, describe and plan ----

maplestats get wds_get_data_from_vectors, vector_ids(2062810 2062811) latest_n(3) clear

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

* 7. Scripts and raw results go to files in Stata's working directory ----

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

* A result with some of the rows says so, and all loads the rest ----

maplestats get dfo_landings_get_landings, clear
assert _N == 3 & r(n_matched) == 7
maplestats get dfo_landings_get_landings, all clear
assert _N == 7 & r(n_matched) == 7
maplestats get toronto_get_neighbourhood_profile, neighbourhood(x) clear
assert _N == 3 & r(n_matched) == 250
maplestats get toronto_get_neighbourhood_profile, neighbourhood(x) all clear
assert _N == 250 & r(n_matched) == 250 & n == _n - 1

* A file name without a suffix gets one ----

quietly cd "`plus'"
maplestats code boc_get_observations, series_names(FXUSDCAD) recent(3) saving(plain)
assert r(filename) == "plain.do"
confirm file "plain.do"
quietly cd "`start'"

* 7b. Find a table and load its series by the names of their members ----

maplestats find prices
assert r(N) == 2 & r(tables) == "99-10-0001-01" & r(series) == "MADE1"
maplestats find nothing
assert r(N) == 0
sysuse auto, clear
maplestats table 99100001
assert r(table) == "99-10-0001-01" & r(title) == "Made-up prices" & _N == 74
assert r(dimensions) == "geography products statistics"
maplestats table 99-10-0001, members(products food)
assert r(N) == 2 & _N == 74

* A single series, then several with a name each

maplestats table 99-10-0001, geography(Alberta) products(Food) from(2020m1) to(2020m6) clear
assert _N == 6 & r(vectors) == "v1221" & r(table) == "99-10-0001-01" & food[1] == 20200101
assert "`: format date'" == "%tm"
maplestats table 99-10-0001, geo("Alberta" "Ontario") products(1) names(ab on) last(3) clear
assert !missing(ab, on) & c(k) == 3

* A series the table lacks is named and counted; the others load

maplestats table 99-10-0001, geo(_all) products(1) stat(2) clear
assert r(n_missing) == 1 & r(vectors) == "v1112 v1212" & c(k) == 3

* A result too long for one answer comes whole, in parts

maplestats table 99-10-0001, geo(_all) products(1) from(2020m1) to(2023m12) long clear
assert _N == 144 & "`r(limits)'" == "" & geography[1] == "Canada"
bysort geography: assert _N == 48
maplestats vector whole=v1901, from(2020) to(2023) clear
assert _N == 48 & whole[1] == 20200101 & whole[48] == 20231201 & r(limits) == "Newer data exist."
maplestats get wds_get_data_by_reference_period_range, vector_ids(1901) ///
    start_ref_period(2020-01) end_ref_period(2023-12-31) clear
assert _N == 48
maplestats vector whole=v1901, last(30) clear
assert _N == 30 & whole[30] == 20231201 & whole[1] == 20210701
maplestats vector unit=v1111, clear
maplestats table 99-10-0001, geo(Ontario) products(Food) merge
assert _N == 48 & !missing(food)

* A panel: the series have names, and merge matches on them as well as on the date

maplestats table 99-10-0001, geo(Alberta "Ontario") products(1) last(3) long names(cpi) clear
assert _N == 96 & !missing(cpi) & "`: label (vector_id) 1211'" == "Alberta"
maplestats table 99-10-0001, geo(_all) products(Food) long merge
assert _N == 96 & !missing(food) & c(k) == 8
replace geography = "Nowhere" if geography == "Alberta"
maplestats table 99-10-0001, geo(_all) products(Food) long names(food2) merge
assert _N == 96 & missing(food2) == (geography == "Nowhere")
replace geography = "Alberta" if geography == "Nowhere"

* One place goes to its own rows, or to every row when the data have no such place

tsset, clear
sort date geography
generate row = _n
maplestats table 99-10-0001, geo(Alberta) products(Food) long names(own) merge
assert missing(own) == (geography != "Alberta") & row == _n
maplestats table 99-10-0001, geo(Canada) products(Food) long names(national) merge
assert !missing(national) & row == _n
drop row own national
rename geography place
capture noisily maplestats table 99-10-0001, geo(_all) products(Food) long names(x) merge
assert _rc == 111 & _N == 96

* Appended rows bring the names of their vectors

maplestats table 99-10-0001, geo("Alberta" "Ontario") products(1) last(3) long clear
maplestats table 99-10-0001, geo("Alberta" "Ontario") products(Food) last(3) append
assert "`: label (vector_id) 1211'" == "Alberta" & "`: label (vector_id) 1221'" == "Alberta"

* Constant dollars: the made-up index is each month's date

clear
set obs 24
generate month = tm(2021m1) + _n - 1
format month %tm
generate wage = 100
maplestats deflate wage, base(2021m1)
assert wage_real[1] == 100 & reldif(wage_real[24], 100 * 20210101 / 20221201) < 1e-12
assert r(varlist) == "wage_real" & "`: variable label wage_real'" == "wage (2021m1 dollars)"
label variable wage `"Pay, "gross""'
maplestats deflate wage, base(2021m1) generate(pay)
assert `"`: variable label pay'"' == `"Pay, "gross" (2021m1 dollars)"'
drop pay
generate geography = cond(_n > 12, "Alberta", "Nowhere")
maplestats deflate wage, base(2020) by(geography) generate(real)
assert missing(real) == (geography == "Nowhere") & _N == 24 & c(k) == 5
rename geography lieu
replace lieu = "Alberta (fr)" if lieu == "Alberta"
maplestats deflate wage, base(2020) by(lieu) generate(vrai) lang(fr)
assert vrai == real
rename lieu geography
foreach name in unit value index {
    rename geography `name'
    maplestats deflate wage, base(2020) by(`name') generate(again) lang(fr)
    assert again == real
    drop again
    rename `name' geography
}
maplestats deflate wage, base(2020) geography(1) generate(coded) lang(en)
assert strpos("`: char coded[note1]'", "All-items, Canada,")
drop coded
generate week = _n
format week %tw
tsset week
capture noisily maplestats deflate wage, base(2020) generate(never)
assert _rc == 111
tsset, clear
drop week
generate quarter = qofd(dofm(month))
format quarter %tq
maplestats deflate wage, base(2021q1) timevar(quarter) generate(q)
assert reldif(q[1], 100) < 1e-12 & q[1] == q[3]
generate year = 2021
maplestats deflate wage, base(2021) timevar(year) generate(y)
assert reldif(y[1], 100) < 1e-12
foreach options in "base(2019)" "base(2020-01-31)" "base(2020) generate(wage)" ///
    "base(2020) geography(_all)" "base(2020) geography(Canada) by(geography)" "base(2020) generate(a b)" {
    capture noisily maplestats deflate wage, `options'
    assert _rc & _N == 24
}
quietly frame dir
assert wordcount("`r(frames)'") == 1
maplestats vector unit=v1111, clear
maplestats table 99-10-0001, geo(Ontario) products(Food) merge

* Data are kept when an option is wrong

capture noisily maplestats table 99-10-0001, geography(Alberta) clear
assert _rc == 198 & _N == 48
capture noisily maplestats table 99-10-0001, geography(Quebec) products(1) clear
assert _rc == 198 & _N == 48
capture noisily maplestats table 99-10-0001, geo(_all) products(1) names(a b c) long clear
assert _rc == 198 & _N == 48
capture noisily maplestats table 99-10-0001, geo(1) products(1) merge()
assert _rc == 198 & _N == 48
replace food = 0
capture noisily maplestats table 99-10-0001, geo(1) products(1)
assert _rc == 4 & _N == 48
capture noisily maplestats vector unemployment, clear
assert _rc == 198 & _N == 48

* 8. Wrong commands and an unreachable server ----

capture noisily maplestats
assert _rc == 198
capture noisily maplestats fetch
assert _rc == 198
global MAPLESTATS_URL "http://127.0.0.1:9/mcp"
capture noisily maplestats search rent
assert _rc == 677

global MAPLESTATS_LANG "fr"
capture noisily maplestats search rent
assert _rc == 677

display "ALL CHECKS PASSED"
exit, clear STATA
