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

tempfile log

* Stops unless one of the dataset's notes, which can have quotes, holds this text

program define noted
    args text
    local found 0
    forvalues i = 1/`: char _dta[note0]' {
        local note : char _dta[note`i']
        local found = `found' + (strpos(`"`macval(note)'"', "`text'") > 0)
    }
    assert `found' == 1
end

* 1. Find a table and load its series by the names of their members ----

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
assert _N == 48 & whole[1] == 20200101 & whole[48] == 20231201 & "`r(limits)'" == ""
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

* One place for every row is said when another variable has that place, and long would stop

quietly log using said, text name(said) replace
maplestats table 99-10-0001, geo(Alberta) products(Food) names(every) merge
quietly log close said
assert strpos(fileread("said.log"), "(every row gets the values of Alberta") & !missing(every)
drop every
capture noisily maplestats table 99-10-0001, geo(_all) products(Food) long names(x) merge
assert _rc == 111 & _N == 96

* What a person types first: abbreviations, numbers, dates, and rows in the same shape

maplestats table 99-10-0001, geo(AB) products(1) last(3) clear
assert r(vectors) == "v1211"
maplestats table 99-10-0001, geo(2 3) products(1) names(p1-p2) last(3) clear
assert r(vectors) == "v1211 v1311" & c(k) == 3 & !missing(p1, p2)
maplestats tab 99-10-0001, geo(all) products(1) last(3) clear
assert wordcount(r(vectors)) == 3
capture noisily maplestats table 99-10-0001, geo(Alberta Ontario) products(1) clear
assert _rc == 198
capture noisily maplestats table 99-10-0001, geo(lbert) products(1) clear
assert _rc == 198
capture noisily maplestats table 99-10-0001 geo(Alberta), products(1) clear
assert _rc == 198
capture noisily maplestats table 99-10-0001, start(2020) products(1) clear
assert _rc == 198
maplestats table 99-10-0001, geo(Alberta) products(1) from(2020) to(2020) names(p) clear
maplestats table 99-10-0001, geo(Alberta) products(1) from(2021) to(2021) names(p) append
assert _N == 24 & c(k) == 2 & !missing(p)
maplestats vector p=v1211, from(tm(2022m1)) to(2022/12/31) append
assert _N == 36 & c(k) == 2 & !missing(p)
maplestats vector v1211 v1311, names(q1-q2) freq(m) last(3) allvars clear
assert !missing(q1, q2) & c(k) == 3
capture noisily maplestats vector v1211, names(a b) clear
assert _rc == 198
capture noisily maplestats vector v1211, from(1750) clear
assert _rc == 198
capture noisily maplestats vector v1211, lang(francais) clear
assert _rc == 198
capture noisily maplestats vector v1211, recnt(3) clear
assert _rc == 198
maplestats vector v1211, last(3) clear
generate province = "Alberta"
capture noisily maplestats table 99-10-0001, geo(_all) products(Food) last(3) long ///
    merge(m:1 date province)
assert _rc == 111 & _N == 48 & c(k) == 3
maplestats vector v1311, last(2) merge(1:1 date)
assert r(n_merged) == 48 & r(n_unmatched) == 0
maplestats
maplestats describe 99-10-0001
assert r(table) == "99-10-0001-01"

* A second place is never stacked under the first without a word

maplestats table 99-10-0001, geo(Alberta) products(Food) last(3) clear
local n = _N
capture noisily maplestats table 99-10-0001, geo(Ontario) products(Food) last(3) append
assert _rc == 198 & _N == `n'
capture noisily maplestats code
assert _rc == 0 | _rc == 498
maplestats table 99-10-0001, geo(Ontario) products(Food) last(3) names(on) append
assert _N == 2 * `n' & missing(on[1]) & !missing(on[_N])
capture noisily maplestats code
assert _rc == 198
maplestats table 99-10-0001, geo(1 2) products(Food) last(2) long names(cpi) clear
local n = _N
keep date geography cpi
maplestats table 99-10-0001, geo(3) products(Food) last(2) names(cpi) append
assert _N > `n' & !missing(geography) & !missing(cpi)
clear
quietly set obs 1
generate date = tm(2020m1)
format date %tm
maplestats vector v1211, merge
assert "`: char _dta[maplestats_shape]'" == ""
maplestats table 99-10-0001, geo(1/3) products(Food) last(2) names(u01-u03) clear
assert !missing(u01, u02, u03)
foreach options in "geo(3/1) products(Food)" "geo(1 2) products(Food) names(a a)" {
    capture noisily maplestats table 99-10-0001, `options' last(2) clear
    assert _rc == 198
}

* Without a period, the whole series

maplestats vector v1211, clear
assert strpos(r(arguments), "1800-01-01") > 0

* Without a tool, code writes a script for the data in memory

maplestats boc FXUSDCAD, last(3) clear
maplestats code, script(stata) saving("`plus'/last", replace)
assert r(language) == "stata" & r(tool) == "boc_get_observations"

* The script does not make the deflated variables, and says so

capture noisily maplestats deflate fxusdcad, base(2021)
assert _rc == 459 & c(k) == 2
quietly replace date = td(15jan2021) + _n
maplestats deflate fxusdcad, base(2021)
log using "`log'", text replace name(said)
maplestats code, script(stata) saving("`plus'/last", replace)
log close said
assert strpos(fileread("`log'"), "does not make fxusdcad_real") > 0
drop fxusdcad_real

* A merge or an append that stops leaves the data of one call, so code still works

quietly tostring fxusdcad, replace force
capture noisily maplestats boc fxusdcad=FXUSDCAD, last(3) append
assert _rc == 106 & _N == 3 & "`: char _dta[maplestats_joined]'" == ""
quietly replace date = date[1]
capture noisily maplestats boc usd=FXUSDCAD, last(3) merge(1:1 date)
assert _rc == 459 & _N == 3 & "`: char _dta[maplestats_joined]'" == ""
maplestats code, script(stata) saving("`plus'/last", replace)
assert r(tool) == "boc_get_observations"

* A cached call up to the latest period is named by what was typed, not by today's date

maplestats vector v1211, from(2020) cache("`plus'/dated") clear
scalar saved = fileread(r(cache_file))
assert strpos(saved, "from 2020-01-01") > 0
assert strpos(saved, "end_ref_period") == strrpos(saved, "end_ref_period")

assert strpos(saved, "2199-12-31") > 0

* merge asks for every period in memory, later ones included: a projection has them

clear
set obs 2
generate year = cond(_n == 1, 2020, 2060)
format year %ty
maplestats vector v3001, merge timevar(year) cache("`plus'/future")
scalar saved = fileread(r(cache_file))
assert strpos(saved, "2060-12-31") > 0

* A geography made with encode cannot be matched: long merge stops instead of giving every
* place the same values

maplestats table 99-10-0001, geo("Alberta" "Ontario") products(1) last(3) long clear
rename geography place
encode place, generate(geography)
local before = _N
capture noisily maplestats table 99-10-0001, geo("Alberta") products(Food) names(food) long merge
assert _rc == 111 & _N == `before'

* Appended rows bring the names of their vectors

maplestats table 99-10-0001, geo("Alberta" "Ontario") products(1) last(3) long clear
maplestats table 99-10-0001, geo("Alberta" "Ontario") products(Food) last(3) append
assert "`: label (vector_id) 1211'" == "Alberta" & "`: label (vector_id) 1221'" == "Alberta"

* A series without values in the period is named, and the others load

maplestats table 99-10-0001, geo("Alberta" "Ontario") products(3) names(ab on) ///
    from(2020) to(2020) clear
assert _N == 12 & c(k) == 2 & r(n_empty) == 1 & r(n_failed) == 0
noted "No values for these periods: v1331 T1331. This series has values from 2023."
capture noisily maplestats vector v1331, from(2020) to(2020) clear
assert _rc == 2000 & _N == 12

* Long merge skips it as well, and says which of the values it brings have a quality flag

maplestats table 99-10-0001, geo("Alberta" "Ontario") products(1) from(2020) to(2020) ///
    long names(cpi) clear
maplestats table 99-10-0001, geo("Alberta" "Ontario") products(3) from(2020) to(2020) ///
    long names(stores) merge
assert _N == 24 & missing(stores) == (geography == "Ontario")
noted "Quality flag, v1231: use with caution (2020-01-01, "

* Bank series that do not state a frequency are monthly when their dates are

maplestats boc tb=MADEMA, last(6) clear
assert "`: format date'" == "%tm" & _N == 6
quietly generate change = D.tb
assert !missing(change[2])
maplestats boc tb=MADEMA br=MADEMB, last(6) clear
assert "`: format date'" == "%tm" & date[1] == tm(2020m1)
maplestats boc rate=MADEA, last(6) clear
assert "`: format date'" == "%td"

* Rows of another frequency are not put under the ones in memory

maplestats vector rate=v1111, from(2020m1) to(2020m2) clear
capture noisily maplestats vector rate=v2111, from(2020m1) to(2020m6) append
assert _rc == 111 & _N == 2 & c(k) == 2
maplestats vector q=v2111, from(2020m1) to(2020m6) append timevar(quarter)
assert _N == 4 & "`: format quarter'" == "%tq" & missing(date[3])

* Computed values are not the published ones, nor are they missing any period

maplestats vector cpi=v1901, from(2020) to(2021) clear
log using "`log'", text replace name(said)
maplestats vector cpi=v1901, from(2022) to(2023) transform(diff) append
log close said
scalar said = fileread("`log'")
assert strpos(said, "cpi in memory is the same series, computed another way") & strpos(said, "diff = x_t")
assert _N == 48
maplestats vector cpi=v1901, transform(diff) clear
assert _N == 48 & cpi == 1 & strpos("`r(limits)'", "Trimmed") == 0
maplestats vector v1111, from(2020) to(2020) long clear
log using "`log'", text replace name(said)
maplestats vector v1111, from(2021) to(2021) transform(diff) append
log close said
assert strpos(fileread("`log'"), "in memory: as published") & _N == 24

* The label says which transform made the values

maplestats vector cpi=v1901 change=v1902, from(2020) to(2020) transform(diff) clear
assert "`: variable label change'" == "T1902 (Percent, diff)"

* Values computed from ones to use with caution say so

maplestats vector change=v1131, from(2020) to(2020) transform(diff) clear
noted "Quality flag on the published values, v1131: use with caution (2020-01-01, "

* A quarterly series whose frequency the source calls occasional counts quarters

maplestats vector pop=v2771, from(2020) to(2021) clear
assert _N == 8 & "`: format date'" == "%tq"
capture noisily maplestats vector rate=v1111, last(3) merge
assert _rc == 111

* merge without dates asks for the periods of every date variable

clear
quietly set obs 4
generate year = 2019 + _n
generate date = td(15mar2020)
format date %td
maplestats vector rate=v3111, merge
assert r(n_merged) == 4 & !missing(rate)

* With nothing in memory, append is a first load, so later sources share its dates

clear
maplestats vector cpi=v1111, from(2020m1) to(2020m3) append
assert _N == 3 & "`: format date'" == "%tm" & "`: char _dta[_TStvar]'" == "date"
assert "`: char _dta[maplestats_joined]'" == ""
maplestats boc tb=MADEMB, last(6) append
assert _N == 9 & c(k) == 3 & !missing(date)
clear
maplestats boc tb=MADEMB, last(6) append
assert _N == 6 & c(k) == 2 & "`: char _dta[_TStvar]'" == "date"
clear
maplestats table 99-10-0001, geo(Alberta) products(1) last(3) names(p) append
assert c(k) == 2 & "`: format date'" == "%tm"
clear
maplestats get boc_get_observations, series_names(MADEMB) recent(3) append
assert _N == 6

* merge keeps a variable of the same name, and gives it nothing of the new series

clear
quietly set obs 3
generate date = tm(2020m1) + _n - 1
format date %tm
generate rate = 5
capture noisily maplestats vector rate=v1121, from(2020m1) to(2020m3) merge
assert _rc == 110 & _N == 3 & c(k) == 2 & `"`: char rate[]'"' == ""
maplestats vector rate=v1121 other=v1131, from(2020m1) to(2020m3) merge
assert rate == 5 & !missing(other) & `"`: char rate[]'"' == ""
drop other

* merge() counts the matches whatever becomes of _merge, and keeps new rows whole

maplestats vector rate=v1121, from(2020m2) to(2020m5) merge(1:1 date, nogenerate)
assert r(n_merged) == 2 & r(n_unmatched) == 3 & _N == 5 & c(k) == 2
assert rate == 5 if date <= tm(2020m3)
assert !missing(rate) & rate != 5 if date > tm(2020m3)
maplestats vector a=v1111, from(2020m1) to(2020m4) merge(1:1 date, gen(mm))
assert r(n_merged) == 4 & r(n_unmatched) == 1 & mm[5] == 1
generate _merge = 1
maplestats vector b=v1111, from(2020m1) to(2020m4) merge(1:1 date, keep(match) nogen)
assert r(n_merged) == 4 & r(n_unmatched) == 0 & _merge == 1 & c(k) == 6

* When assert() fails, the merged data stay, and so do both sources

maplestats vector 2062810 2062811, last(3) clear
capture noisily maplestats vector 2062815, last(12) merge(1:1 date, assert(match))
assert _rc == 9 & _N == 12 & "`: char _dta[maplestats_joined]'" == "merge"
log using "`log'", text replace name(said)
maplestats cite
log close said
assert strpos(fileread("`log'"), "2062815") > 0

* An outage is not a series the table lacks, and its answer is not kept

log using "`log'", text replace name(said)
maplestats table 99-10-0001, geo("Canada" "Alberta") products(3) stat(2) last(3) ///
    cache("`plus'/outage") clear
assert r(n_missing) == 1
log close said
assert strpos(fileread("`log'"), "Not returned: Alberta") > 0
assert strpos(fileread("`log'"), "unavailable") > 0
local kept : dir "`plus'/outage" files "wds_get_data_from_cube_coord*"
assert `"`kept'"' == ""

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
foreach pair in "Pay (Current dollars)|Pay (2021m1 dollars)" ///
    "Pay (Dollars, millions)|Pay (2021m1 dollars, millions)" ///
    "Pay (Persons)|Pay (Persons) (2021m1 dollars)" {
    gettoken before after : pair, parse("|")
    label variable wage "`before'"
    maplestats deflate wage, base(2021m1) generate(pay)
    assert "`: variable label pay'" == substr("`after'", 2, .)
    drop pay
}
label variable wage ""

* A name too long for _real is cut to the 32 characters Stata allows

generate a2345678901234567890123456789012 = 100
maplestats deflate a2345678901234567890123456789012, base(2021m1)
assert r(varlist) == "a23456789012345678901234567_real"
assert reldif(a23456789012345678901234567_real, wage_real) < 1e-12
drop a2345*
generate geography = cond(_n > 12, "Alberta", "Nowhere")
maplestats deflate wage, base(2020) by(geography) generate(real)
assert missing(real) == (geography == "Nowhere") & _N == 24 & c(k) == 5
rename geography lieu
replace lieu = "Alberta (fr)" if lieu == "Alberta"
maplestats deflate wage, base(2020) by(lieu) generate(vrai) lang(fr)
assert vrai == real
assert "`: variable label vrai'" == "wage (dollars de 2020)"
assert strpos("`: char vrai[note1]'", "Statistique Canada, tableau 18-10-0004-01, consulté le 20")
rename lieu geography
foreach name in unit value index {
    rename geography `name'
    maplestats deflate wage, base(2020) by(`name') generate(again) lang(fr)
    assert again == real
    drop again
    rename `name' geography
}
maplestats deflate wage if _n > 1, base(2020) geography(1) generate(coded) lang(en)
assert missing(coded) == (_n == 1)
assert strpos("`: char coded[note1]'", "All-items, Canada,")
assert strpos("`: char coded[note1]'", ", read 20")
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
maplestats deflate wage, base(2021h2) generate(half)
maplestats deflate wage, base(2021-S2) generate(half2)
assert half == half2 & inrange(half[9], 99, 101)
drop half half2
preserve
generate none = .
capture noisily maplestats deflate none, base(2021)
assert _rc == 2000
confirm new variable none_real
restore
foreach options in "base(2019)" "base(2020-01-31)" "base(2020) generate(wage)" ///
    "base(2020) geography(_all)" "base(2020) geography(Canada) by(geography)" ///
    "base(2020) generate(a b)" "base(.)" {
    capture noisily maplestats deflate wage, `options'
    assert _rc & _N == 24
}
quietly frame dir
assert wordcount("`r(frames)'") == 1
maplestats vector unit=v1111, clear
maplestats table 99-10-0001, geo(Ontario) products(Food) merge

* After a merge, each variable keeps its own unit: Food is in dollars, All-items in percent

foreach order in "1 2" "2 1" {
    gettoken first second : order
    maplestats table 99-10-0001, geo(_all) products(`first') long names(p`first') clear
    maplestats table 99-10-0001, geo(_all) products(`second') long names(p`=strtrim("`second'")') merge
    maplestats deflate p2, base(2020) by(geography)
    assert strpos("`: char p2_real[note2]'", "Warning") == 0
    maplestats deflate p1, base(2020) by(geography)
    assert strpos("`: char p1_real[note2]'", "Warning: p1 is not an amount of money") == 1
}
maplestats vector unit=v1111, clear
maplestats table 99-10-0001, geo(Ontario) products(Food) merge

* append never doubles the periods of a series, and keeps the values in memory

maplestats vector p=v1211, from(2022) to(2022m3) clear
maplestats vector p=v1211, from(2022) to(2022m5) append
maplestats vector p=v1211, from(2022) to(2022m6) append
quietly tsset
assert _N == 6 & !missing(p)

* A period without a value in memory takes the new one, in its own row

maplestats vector p=v1211, from(2022) to(2022m2) clear
maplestats vector q=v1311, from(2022) to(2022m4) merge
quietly set obs 4
replace date = tm(2022m1) + _n - 1
maplestats vector p=v1211, from(2022) to(2022m5) append
assert _N == 5 & !missing(p)
assert "`: type p'" == "double"

* In stacked data the empty rows are another unit's: new rows, and nothing filled

maplestats vector p=v1211, from(2022) to(2022m2) clear
generate id = 1
quietly set obs 5
quietly replace id = 2 in 3/5
quietly replace date = tm(2022m1) + _n - 2 in 3/5
maplestats vector p=v1211, from(2022) to(2022m4) append
assert _N == 7
assert missing(p) if id == 2

* Nor does it leave out periods that Stata's own append filled with another series

tempfile other
maplestats vector p=v1311, from(2022m4) to(2022m6) clear
quietly save "`other'"
maplestats vector p=v1211, from(2022) to(2022m3) clear
append using "`other'"
maplestats vector p=v1211, from(2022m4) to(2022m6) append
assert _N == 9 & !missing(p)
maplestats vector v1211, from(2022) to(2022m2) long clear
maplestats vector v1211 v1311, from(2022) to(2022m3) append
quietly isid vector_id date
assert _N == 6

* A change to the values of long data is said, with no period in common

quietly replace value = value / 100
quietly log using said, text name(said) replace
maplestats vector v1211, from(2022m4) to(2022m4) append
quietly log close said
assert strpos(fileread("said.log"), "(values or periods changed in memory") & _N == 7
quietly drop in 7
capture noisily maplestats download 99-10-0001, append
assert _rc == 198 & _N == 6
maplestats vector unit=v1111, clear
maplestats table 99-10-0001, geo(Ontario) products(Food) merge

* With no member, table reads the file of the whole table, here one kept in the folder

tempname csv
file open `csv' using 99100001.csv, write text replace
file write `csv' "REF_DATE,GEO,DGUID,Products,Statistics,UOM,UOM_ID,SCALAR_FACTOR,SCALAR_ID,VECTOR,COORDINATE,VALUE,STATUS,SYMBOL,TERMINATED,DECIMALS" _n
file write `csv' "2024-01,Alberta,,All-items,Estimate,Index,1,units,0,v1211,2.1.1,1.5,,,,1" _n
file write `csv' "2024-01,Ontario,,All-items,Estimate,Index,1,units,0,v1311,3.1.1,2.5,,,,1" _n
file close `csv'
quietly zipfile 99100001.csv, saving(statcan_99100001-eng.zip, replace)
preserve
maplestats table 99-10-0001, cache(.) clear
assert _N == 2 & r(N) == 2 & value[2] == 2.5
restore

* year() with month() keeps only those months of the years

preserve
maplestats vector whole=v1901, year(2020 2022) month(11) clear
assert _N == 2 & r(N) == 2 & date[1] == tm(2020m11) & date[2] == tm(2022m11)
restore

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

display "ALL CHECKS PASSED"
exit, clear STATA
