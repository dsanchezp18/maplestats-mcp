*! maplestats 0.6.7  Canadian open data from the MapleStats server
*! Author: Daniel Sanchez

program define maplestats
    version 17

    gettoken subcommand rest : 0, parse(" ,")
    if `"`subcommand'"' == "" {
        maplestats_overview
        exit
    }

    * Three letters are enough, as in des for describe.

    local known 0
    foreach name in find table vector boc search describe get plan deflate cite code raw {
        if `"`subcommand'"' == "`name'" ///
            | (strlen(`"`subcommand'"') > 2 & strpos("`name'", `"`subcommand'"') == 1) {
            local subcommand "`name'"
            local known 1
        }
    }
    if !`known' {
        display as error `"maplestats has no subcommand `subcommand'; it has find, table, "' ///
            "vector, boc, search, describe, get, plan, deflate, cite, code and raw." _newline ///
            "To look for data, type maplestats find and what you need; see {help maplestats}"
        exit 198
    }
    maplestats_`subcommand' `macval(rest)'
end

program define maplestats_overview
    display as text _newline "Look for data          " ///
        "{stata maplestats find unemployment rate:maplestats find unemployment rate}"
    display as text "See a table's options  " ///
        "{stata maplestats table 14-10-0287:maplestats table 14-10-0287}"
    display as text "Load series of it      " as input ///
        "maplestats table 14-10-0287, geography(Alberta) labour(Unemployment rate) ///"
    display as input _col(28) "data(Seasonally adjusted) from(2020m1) clear"
    display as text "Add another beside it  " as input ///
        "maplestats boc usd=FXUSDCAD, frequency(monthly) merge"
    display as text "Take out inflation     " as input "maplestats deflate wage, base(2020)"
    display as text "Cite the sources       " as input "maplestats cite"
    display as text "Any other source       " ///
        "{stata maplestats search rent in Toronto:maplestats search rent in Toronto}"
    display as text _newline "Everything else is in {help maplestats}, or in French in " ///
        "{help maplestats_fr}."
end

program define maplestats_search, rclass
    syntax anything(name=query id="search text" everything) [, lang(string)]

    javacall io.danielstats.maplestats.StataMain search, jars(maplestats_0_6_7.jar)
    return local tools `"`macval(ms_tools)'"'
    return scalar N = `ms_n'
end

* Statistics Canada tables and Bank of Canada series with these words.

program define maplestats_find, rclass
    syntax anything(name=query id="search text" everything) [, lang(string)]

    javacall io.danielstats.maplestats.StataMain find, jars(maplestats_0_6_7.jar)
    return local series `"`macval(ms_series)'"'
    return local tables `"`macval(ms_tables)'"'
    return scalar N = `ms_n'
end

* A Statistics Canada table: shows its dimensions, or loads the series of the members
* typed as options, such as geography(Alberta), through maplestats vector.

program define maplestats_table, rclass
    syntax anything(name=table id="table number") [, members(string asis) names(string) ///
        clear append merge MERGE2(passthru) frame(passthru) wide long allvars rawdates ///
        tsset timevar(passthru) cache(string asis) last(passthru) from(passthru) ///
        to(passthru) transform(passthru) FREQuency(passthru) aggregation(passthru) ///
        index_base(passthru) window(passthru) lang(string) *]

    maplestats_no_empty_merge `macval(0)'

    * With nothing in memory, append is a first load.

    if "`append'" != "" & c(k) == 0 {
        local append
        local clear "clear"
    }
    maplestats_cache `cache'
    local ms_cache `"`s(folder)'"'
    local ms_cache_replace "`s(replace)'"

    local load `clear' `append' `merge' `wide' `long' `allvars' `rawdates' `tsset' ///
        `timevar' `last' `from' `to' `transform' `frequency' `aggregation' `index_base' `window'
    if `"`load'`merge2'`frame'`names'`cache'"' == "" & `"`macval(options)'"' == "" {
        local ms_show "show"
    }
    if "`append'" != "" & "`long'`wide'" == "" {
        maplestats_layout
        local `layout' "`layout'"
        local load `load' `layout'
    }
    local rows = "`long'" != ""
    if `"`macval(members)'"' != "" & `"`load'`merge2'`frame'`names'`macval(options)'"' != "" {
        display as text "(note: members() only lists members; the other options were not used)"
    }
    maplestats_names `names'
    local names "`s(names)'"

    * The same rule as get, before asking the server for anything.

    if c(changed) & "`ms_show'" == "" & `"`macval(members)'"' == "" ///
        & "`clear'`append'`merge'" == "" & `"`merge2'`frame'"' == "" {
        error 4
    }
    javacall io.danielstats.maplestats.StataMain table, jars(maplestats_0_6_7.jar)
    local number `"`macval(ms_table_number)'"'
    if "`ms_vectors'" != "" {
        local vectors `"`macval(ms_vectors)'"'
        local missing = `ms_n_missing'
        local series = cond(`rows', "`ms_vectors'", "`ms_pairs'")
        if `"`cache'"' != "" {
            local cache `"cache(`cache')"'
        }
        if "`lang'" != "" {
            local lang "lang(`lang')"
        }

        * In rows, merge matches on the members that tell the series apart, such as
        * geography, and the values need a name of their own.

        if `rows' {
            local value "`names'"
            if "`merge'" != "" {
                local value = cond(`"`macval(ms_shared)'"' == "", "value", `"`macval(ms_shared)'"')
                local keys `"ms_keys(`macval(ms_varying)')"'
            }
            local value "ms_value(`value')"
        }
        maplestats_vector `series', `load' `merge2' `frame' `cache' `lang' ///
            ms_table(`=cond("`names'" == "", "unnamed", "named")') ///
            `value' `keys'
        return add
        return scalar n_missing = `missing'
        return local vectors "`vectors'"
        return local place `"`macval(ms_place)'"'
    }
    else if "`ms_n'" != "" {
        return scalar N = `ms_n'
    }
    return local dimensions `"`macval(ms_dimensions)'"'
    return local title `"`macval(ms_table_title)'"'
    return local table "`number'"
end

program define maplestats_describe, rclass
    syntax anything(name=tool id="tool name") [, lang(passthru)]

    if ustrregexm(`"`tool'"', "^[0-9][0-9-]{7,12}$") {
        maplestats_table `tool', `lang'
        return add
        exit
    }
    if ustrregexm(`"`tool'"', "^[vV][0-9]+$") {
        display as error "`tool' is a series, not a tool; to see it, type " ///
            "{stata maplestats vector `tool', last(3) clear}"
        exit 198
    }
    local 0 ", `lang'"
    syntax [, lang(string)]
    javacall io.danielstats.maplestats.StataMain describe, jars(maplestats_0_6_7.jar)
    return local required `"`macval(ms_required)'"'
    return local options `"`macval(ms_options)'"'
    return local tool "`tool'"
end

program define maplestats_get, rclass
    syntax anything(name=tool id="tool name") [, clear append merge MERGE2(string asis) ///
        frame(string) wide all allvars rawdates tsset timevar(name) cache(string asis) ///
        ms_ids(string asis) ms_names(string asis) ms_table(string) ///
        ms_value(string) ms_keys(string) ms_period(string) *]

    maplestats_no_empty_merge `macval(0)'

    * With nothing in memory, append is a first load.

    if "`append'" != "" & c(k) == 0 {
        local append
        local clear "clear"
    }

    * The rows go to one place: the data in memory, or beside them.

    local joined = "`append'`merge'" != "" | `"`merge2'"' != ""
    local targets = ("`clear'" != "") + ("`append'" != "") ///
        + ("`merge'" != "" | `"`merge2'"' != "") + (`"`frame'"' != "")
    if `targets' > 1 {
        display as error "choose one of clear, append, merge and frame()"
        exit 198
    }
    if "`tsset'" != "" & `joined' {
        display as error "tsset cannot be combined with append or merge; type it afterwards"
        exit 198
    }

    * The same rule as use: never drop unsaved data without clear.

    if c(changed) & `targets' == 0 {
        error 4
    }
    gettoken frame frame_replace : frame, parse(",")
    local frame = strtrim("`frame'")
    local frame_replace = strtrim(subinstr("`frame_replace'", ",", "", 1))
    if "`frame'" != "" {
        confirm name `frame'
        if !inlist("`frame_replace'", "", "replace") {
            display as error "option frame(): `frame_replace' not allowed"
            exit 198
        }
        if "`frame'" == c(frame) {
            display as error "frame `frame' is the current one; use clear to replace its data"
            exit 198
        }
        capture confirm new frame `frame'
        if _rc & "`frame_replace'" == "" {
            display as error "frame `frame' already exists; add replace: frame(`frame', replace)"
            exit 110
        }
    }
    maplestats_cache `cache'
    local ms_cache `"`s(folder)'"'
    local ms_cache_replace "`s(replace)'"

    * A frame of its own holds the rows until they are complete, so that a call
    * that fails changes nothing.

    local home = c(frame)
    tempname work
    frame create `work'
    frame change `work'
    capture noisily javacall io.danielstats.maplestats.StataMain get, ///
        jars(maplestats_0_6_7.jar)
    local rc = _rc
    if `rc' == 0 {
        quietly compress
        if `"`ms_names'"' != "" {
            capture noisily maplestats_rename, found(`ms_found') names(`ms_names') ids(`ms_ids')
            local rc = _rc
            local ms_found "`s(found)'"
        }
        if `rc' == 0 & !inlist("`ms_value'", "", "value") {
            capture noisily rename value `ms_value'
            local rc = _rc
        }
        if `rc' == 0 & "`append'" != "" {

            * append keeps the labels in memory: the new ones are added to them below.

            tempfile labels
            capture quietly label save vector_id using "`labels'", replace
            local relabel = _rc == 0
            capture label drop vector_id
        }
        if `rc' == 0 & "`ms_found'" != "" {
            local loaded : subinstr local ms_found "." "", word all
            order `ms_time' `loaded'
        }

        * What a later append and code need to know. A series dataset is wide or long.

        if `rc' == 0 & !`joined' {
            if `"`ms_ids'"' != "" {
                char _dta[maplestats_shape] ///
                    `=cond("`wide'" != "" | "`tool'" == "boc_get_observations", "wide", "long")'
            }
            if "`all'" != "" {
                char _dta[maplestats_joined] all
            }
        }
    }

    * Rows that join the data in memory take the name of its time variable.

    gettoken match merge_options : merge2, parse(",")
    gettoken type keys : match
    if "`keys'" != "" {
        capture frame `home': unab keys : `keys'
        local match `type' `keys'
        local clash : list keys & ms_names
        if `rc' == 0 & "`clash'" != "" {
            display as error "option merge(): `clash' is the name of a new series, not its date"
            local rc 198
        }
    }
    if `rc' == 0 & `joined' & "`timevar'" == "" & "`ms_time'" != "" {
        quietly ds
        local new_variables `r(varlist)'
        if "`match'" != "" {
            local lacking : list keys - new_variables
            local dated : list ms_time in keys
            if `: word count `lacking'' == 1 & !`dated' {
                local timevar "`lacking'"
            }
            else if "`lacking'" != "" {
                * The date is not what is missing: it would take the name of the one in memory.

                frame `home': local clock : char _dta[_TStvar]
                if !`dated' {
                    local lacking : list lacking - clock
                }
                display as error "option merge(): the new rows have no variable `lacking'; " ///
                    "they have `new_variables'"
                local rc 111
            }
        }
        else {
            maplestats_unit `ms_time' new_unit
            capture noisily frame `home': maplestats_find_time `ms_time' `new_unit' `merge'
            local rc = _rc
            local timevar "`s(timevar)'"
        }
    }
    if `rc' == 0 {
        if "`timevar'" != "" {
            capture noisily maplestats_timevar "`ms_time'" `timevar'
            local rc = _rc
            local ms_time "`timevar'"
        }
    }
    if `rc' == 0 & "`tsset'" != "" {
        capture noisily maplestats_tsset "`ms_time'" "`ms_panel'"
        local rc = _rc
    }
    if `rc' == 0 & "`merge'" != "" {
        if "`ms_value'" != "" & "`allvars'" == "" {
            keep `ms_time' `ms_keys' `ms_value'
        }
        capture noisily maplestats_one_a_period "`ms_time'" "`ms_keys'"
        local rc = _rc
        if `rc' == 0 & "`ms_keys'" != "" {
            capture noisily frame `home': maplestats_has_keys `ms_keys'
            local rc = _rc
        }
    }
    if `rc' == 0 & `joined' {
        tempfile rows
        quietly save "`rows'"
        quietly ds
        local new_variables `r(varlist)'
        if "`ms_time'" != "" {
            maplestats_unit `ms_time' new_unit
        }
        javacall io.danielstats.maplestats.StataMain sources, jars(maplestats_0_6_7.jar)
        local ms_after `"`macval(ms_sources)'"'
    }
    frame change `home'
    if `rc' == 0 & `joined' & "`ms_time'" != "" {
        capture noisily maplestats_same_unit `ms_time' `new_unit' `append'
        local rc = _rc
    }
    if `rc' == 0 & "`append'" != "" {
        local stop = cond("`ms_table'" == "unnamed", "stop", "")
        capture noisily maplestats_same_series `work' "`stop'" ///
            `new_variables'
        local rc = _rc

        * The variable of the values, whose label append takes from the data in memory.

        local values = cond("`ms_value'" == "", "value", "`ms_value'")
        capture frame `work': local new_label : variable label `values'
    }
    if `rc' == 0 & "`frame'" != "" {
        capture frame drop `frame'
        frame rename `work' `frame'
    }
    else {
        if `rc' == 0 & !`joined' {
            frame copy `work' `home', replace
        }
        frame drop `work'
    }
    if `rc' {
        exit `rc'
    }
    if `joined' {
        javacall io.danielstats.maplestats.StataMain sources, jars(maplestats_0_6_7.jar)
        local ms_before `"`macval(ms_sources)'"'
        if "`append'" != "" {
            append using "`rows'"
            maplestats_one_unit `values' `"`macval(new_label)'"'
            capture confirm numeric variable vector_id, exact
            if _rc == 0 & `relabel' {
                if inlist("`: value label vector_id'", "", "vector_id") {
                    quietly run "`labels'"
                    label values vector_id vector_id
                }
            }
        }
        else if "`merge'" != "" {

            * Each observation in memory gets the values of its period, and keeps its place.

            maplestats_shared "`rows'" "`ms_time' `ms_keys'" "`new_variables'" "plain"
            tempvar found place
            local sorted : sortedby
            quietly generate double `place' = _n
            merge m:1 `ms_time' `ms_keys' using "`rows'", ///
                keep(master match) generate(`found') noreport
            quietly count if `found' == 3
            local matched = r(N)
            return scalar n_unmatched = _N - `matched'
            return scalar n_merged = `matched'
            local by "`ms_time'"
            if "`ms_keys'" != "" {
                local by "`ms_time' and `ms_keys'"
                maplestats_unmatched `found' `ms_keys'
            }
            sort `place'
            drop `found' `place'
            if "`sorted'" != "" {
                sort `sorted', stable
            }
            local shown = cond(`matched' == 0, "error", "text")
            display as `shown' "(merged by `by': `matched' of " _N ///
                " observations have their period in the new rows)"
        }
        else {
            maplestats_shared "`rows'" "`match'" "`new_variables'" `"`merge_options'"'

            * The matches are counted from the variable merge makes: with nogenerate too.

            local rest = ustrregexra(`"`merge_options'"', "^ *,", "")
            local found "_merge"
            local none = ustrregexm(`"`rest'"', "(^|[ ,])nogen[a-z]*")
            if `none' {
                local rest = ustrregexra(`"`rest'"', "(^|[ ,])nogen[a-z]*", " ")
                capture confirm new variable _merge, exact
                if _rc {
                    tempvar found
                }
                local rest `"`rest' generate(`found')"'
            }
            else if ustrregexm(`"`rest'"', "(^|[ ,])gen[a-z]*\( *([^ )]*) *\)") {
                local found = ustrregexs(2)
            }
            capture noisily merge `match' using "`rows'", `rest'
            local merge_rc = _rc

            * assert() that fails leaves the merged data in memory: they have both sources.

            capture confirm variable `found', exact
            if !inlist(`merge_rc', 0, 9) | _rc {
                exit cond(`merge_rc', `merge_rc', 9)
            }
            quietly count if inlist(`found', 3, 4, 5)
            return scalar n_merged = r(N)
            quietly count if inlist(`found', 1, 2)
            return scalar n_unmatched = r(N)
            if `none' {
                drop `found'
            }
        }

        * merge sorts by its own key, and time-series operators need the order of tsset.

        if "`append'" == "" & "`: char _dta[_TStvar]'" != "" {
            capture quietly tsset
        }

        * Only once the rows are in: after a merge that stops, the data are still one call's.

        char _dta[maplestats_joined] `=cond("`append'" != "", "append", "merge")'
        javacall io.danielstats.maplestats.StataMain join, jars(maplestats_0_6_7.jar)
        if "`merge_rc'" == "9" {
            exit 9
        }
    }

    return local cache_file `"`macval(ms_cache_file)'"'
    return local dropped `"`macval(ms_dropped)'"'
    return local panelvar `"`macval(ms_panel)'"'
    return local timevar `"`macval(ms_time)'"'
    return local limits `"`macval(ms_limits)'"'
    return local left_out `"`macval(ms_left_out)'"'
    return local licence `"`macval(ms_licence)'"'
    return local arguments `"`macval(ms_arguments)'"'
    return local citation `"`macval(ms_citation)'"'
    return local tool "`tool'"
    return scalar n_citations = `ms_n_citations'
    return scalar n_failed = `ms_n_failed'
    return scalar n_empty = `ms_n_empty'
    return scalar n_available = `ms_matched'

    * The name in version 0.5.0.

    return scalar n_matched = `ms_matched'
    return scalar k = `ms_k'
    return scalar N = `ms_n'
end

* Stata reads merge() as merge; the parentheses mean something was left out.

program define maplestats_no_empty_merge
    if ustrregexm(`"`macval(0)'"', "[ ,]merge\( *\)") {
        display as error "option merge(): type the variables, or merge without parentheses"
        exit 198
    }
end

* Splits cache(folder) or cache(folder, replace) into s(folder) and s(replace).

program define maplestats_cache, sclass
    sreturn clear
    gettoken folder replace : 0, parse(",")
    local folder `folder'
    if "`folder'" == "," {
        display as error "option cache(): type a folder before the comma"
        exit 198
    }
    local replace = strtrim(subinstr("`replace'", ",", "", 1))
    if !inlist("`replace'", "", "replace") {
        display as error "option cache(): `replace' not allowed"
        exit 198
    }
    sreturn local folder `"`folder'"'
    sreturn local replace "`replace'"
end

* Statistics Canada vectors and Bank of Canada series, without the tool's name: one
* variable per series, dated by the variable date, and declared as time series.

program define maplestats_vector, rclass
    syntax anything(name=series id="vector numbers" equalok) ///
        [, last(numlist integer max=1 >0) from(string) to(string) names(string) ///
        FREQuency(string) TRANSForm(passthru) AGGregation(passthru) all allvars ///
        long wide append *]

    * With nothing in memory, append is a first load.

    if "`append'" != "" & c(k) == 0 {
        local append
        local options "clear `macval(options)'"
    }
    maplestats_series `series', names(`names')
    local ids "`s(ids)'"
    local names "`s(names)'"
    foreach id of local ids {
        if !ustrregexm("`id'", "^[vV]?[0-9]+$") {
            display as error "`id' is not a vector number such as v2062815; to look for a " ///
                "series by its name, type {stata maplestats find `id'}"
            exit 198
        }
    }
    maplestats_frequency `frequency'
    local options `frequency' `transform' `aggregation' `macval(options)'
    maplestats_period, last(`last') from(`from') to(`to')
    local first "`s(from)'"
    local end "`s(to)'"
    local typed "`s(typed)'"
    maplestats_defaults, `append' `macval(options)'
    local defaults "`s(defaults)'"
    local free "`s(free)'"
    if "`last'`first'" == "" & "`s(memory)'" != "" {
        maplestats_memory_range `s(timevar)'
        local first "`s(from)'"
        local end "`s(to)'"
        local typed "`s(typed)'"
    }

    * Without a period, the whole series. Eleven of them from 1976 take about half a minute.

    if "`last'`first'" == "" & "`free'" != "" {
        if `: word count `ids'' > 5 {
            display as text "(loading `: word count `ids'' whole series, which can take a " ///
                "minute or more; from() or last() loads less)"
        }
        maplestats_period, from(.)
        local first "`s(from)'"
        local end "`s(to)'"
        local typed "`s(typed)'"
    }
    local tool "wds_get_data_from_vectors"
    if "`last'" != "" {
        local period "latest_n(`last')"
    }
    if "`first'" != "" {
        local tool "wds_get_data_by_reference_period_range"
        local period "start_ref_period(`first') end_ref_period(`end')"
    }

    * Rows added below others take the shape of the data in memory.

    if "`long'" != "" & "`wide'" != "" {
        display as error "choose one of long and wide"
        exit 198
    }
    if "`append'" != "" & "`long'`wide'" == "" {
        maplestats_layout
        local `layout' "`layout'"
    }
    maplestats_unused, `all' `=cond("`long'" == "", "`allvars'", "")'
    if "`long'" != "" & "`names'" != "" {
        display as error "names such as rate=v2062815 need one variable per series: " ///
            "leave out long, or add wide to append"
        exit 198
    }
    local layout = cond("`long'" == "", "wide", "")
    maplestats_get `tool', vector_ids(`ids') `period' `layout' `append' ///
        `=cond("`long'" == "", "", "`allvars'")' ms_period(`typed') ///
        ms_ids(`ids') ms_names(`names') `defaults' `macval(options)'
    return add
end

program define maplestats_boc, rclass
    syntax anything(name=series id="series names" equalok) ///
        [, last(numlist integer max=1 >0) from(string) to(string) names(string) ///
        FREQuency(string) TRANSForm(passthru) AGGregation(passthru) all allvars append *]

    * With nothing in memory, append is a first load.

    if "`append'" != "" & c(k) == 0 {
        local append
        local options "clear `macval(options)'"
    }
    maplestats_series `series', names(`names')
    local ids "`s(ids)'"
    local names "`s(names)'"
    maplestats_unused, `all' `allvars'
    maplestats_frequency `frequency'
    local options `frequency' `transform' `aggregation' `macval(options)'
    maplestats_period, last(`last') from(`from') to(`to')
    local first "`s(from)'"
    local end "`s(to)'"
    local typed "`s(typed)'"
    maplestats_defaults, `append' `macval(options)'
    local defaults "`s(defaults)'"
    local free "`s(free)'"
    local letter = substr("`s(frequency)'", 1, 1)
    if "`last'`first'" == "" & "`s(memory)'" != "" {
        maplestats_memory_range `s(timevar)'
        local first "`s(from)'"
        local end "`s(to)'"
        local typed "`s(typed)'"
    }

    * The source counts dates. With frequency(), last() counts whole periods instead,
    * up to the last one that is over. Without a period, the whole series.

    if "`first'" == "" & "`free'" != "" & inlist("`letter'", "m", "q", "a") {
        local letter = cond("`letter'" == "a", "y", "`letter'")
        local now = `letter'ofd(daily(c(current_date), "DMY"))
        local first "1800-01-01"
        local typed "all whole periods"
        if "`last'" != "" {
            local first = string(dof`letter'(`now' - `last'), "%tdCCYY-NN-DD")
            local typed "last `last'"
        }
        local end = string(dof`letter'(`now') - 1, "%tdCCYY-NN-DD")
    }
    else if "`last'" != "" {
        local period "recent(`last')"
    }
    else if "`first'" == "" & "`free'" != "" {
        maplestats_period, from(.)
        local first "`s(from)'"
        local end "`s(to)'"
        local typed "`s(typed)'"
    }
    if "`first'" != "" {
        local period "start_date(`first') end_date(`end')"
    }
    maplestats_get boc_get_observations, series_names(`ids') `period' ///
        ms_period(`typed') ms_ids(`ids') ms_names(`names') `append' `defaults' `macval(options)'
    return add
end

* The shape append should give: that of the maplestats data in memory, c_local layout.

program define maplestats_layout
    local layout "long"
    if c(k) > 0 & "`: char _dta[maplestats_shape]'" == "wide" {
        local layout "wide"
    }
    c_local layout "`layout'"
end

* After append, a label that ends with the first rows' unit is wrong for rows in another one.

program define maplestats_one_unit
    args values new
    capture confirm variable `values', exact
    if _rc | "`: char _dta[maplestats_tool]'" == "" | `"`macval(new)'"' == "" {
        exit
    }
    local here : variable label `values'
    foreach side in here new {
        local `side'_unit
        if ustrregexm(`"`macval(`side')'"', "\(([^()]*)\)$") {
            local `side'_unit = ustrregexs(1)
        }
    }
    if `"`here_unit'"' == "" | `"`here_unit'"' == `"`new_unit'"' {
        exit
    }
    label variable `values' `"`=ustrregexrf(`"`macval(here)'"', " ?\([^()]*\)$", "")'"'
    local other = cond(`"`new_unit'"' == "", "other units", `"`new_unit'"')
    capture confirm variable unit, exact
    local where = cond(_rc, "", "; the variable unit says which")
    display as error `"(`values' was in `here_unit', and the new rows are in `other'`where')"'
end

* Appended values go under a variable of the same name: says so when that is another series.

program define maplestats_same_series
    args work stop
    macro shift 2
    foreach variable in `*' {
        capture confirm variable `variable', exact
        if _rc {
            continue
        }

        * With one row per series and period, only this tells a change from its level.

        local here : char `variable'[maplestats_computed]
        frame `work': local new : char `variable'[maplestats_computed]
        if `"`macval(here)'"' != `"`macval(new)'"' {
            foreach side in here new {
                if `"`macval(`side')'"' == "" {
                    local `side' "as published"
                }
            }
            display as error "the new rows of `variable' are not computed as the ones in memory:"
            display _asis as error `"  in memory: `macval(here)'"'
            display _asis as error `"  new rows:  `macval(new)'"'
        }
        local here : char `variable'[note1]
        frame `work': local new : char `variable'[note1]
        if `"`macval(here)'"' == "" | `"`macval(new)'"' == "" ///
            | `"`macval(here)'"' == `"`macval(new)'"' {
            continue
        }
        display as error "`variable' in memory is another series:"
        display _asis as error `"  in memory: `macval(here)'"'
        display _asis as error `"  new rows:  `macval(new)'"'
        if "`stop'" != "" {
            display as error "add names() to name the new one, merge to put it beside, or load " ///
                "both with long to keep the place in a variable"
            exit 198
        }
        display as error "(added to `variable', as its name says; nothing marks which is which)"
    }
end

* m, month and monthly are one frequency; the option to pass on goes in c_local.

program define maplestats_frequency
    local typed = strlower(strtrim(subinstr(`"`0'"', `"""', "", .)))
    if "`typed'" == "" {
        c_local frequency ""
        exit
    }
    if inlist("`typed'", "m", "month", "monthly") {
        local typed "monthly"
    }
    else if inlist("`typed'", "q", "quarter", "quarterly") {
        local typed "quarterly"
    }
    else if inlist("`typed'", "a", "y", "year", "yearly", "annual") {
        local typed "annual"
    }
    c_local frequency "frequency(`typed')"
end

program define maplestats_unused
    syntax [, all allvars]
    if "`all'" != "" {
        display as text "(note: all is for maplestats get; here from() and last() choose " ///
            "the periods)"
    }
    if "`allvars'" != "" {
        display as text "(note: allvars needs long, with maplestats table or vector)"
    }
end

* Names typed as u1-u3 as well as one by one.

program define maplestats_names, sclass
    sreturn clear
    foreach name in `0' {
        local part "([A-Za-z_][A-Za-z0-9_]*?)([0-9]+)"
        if ustrregexm("`name'", "^`part'-`part'$") {
            local stem = ustrregexs(1)
            local first = real(ustrregexs(2))
            local last = real(ustrregexs(4))
            if "`stem'" != ustrregexs(3) | `first' > `last' | `last' - `first' > 300 {
                display as error "`name' is not a range of names such as rate1-rate3"
                exit 198
            }
            local width = strlen(ustrregexs(2))
            forvalues i = `first'/`last' {
                local names `names' `stem'`=substr("0000000000", 1, `width' - strlen("`i'"))'`i'
            }
        }
        else {
            local names `names' `name'
        }
    }
    local twice : list dups names
    if "`twice'" != "" {
        display as error "`twice' is given twice; each series needs a name of its own"
        exit 198
    }
    sreturn local names "`names'"
end

* Splits "rate=v2062815 v2062811" into s(ids) and s(names), with . for no name.

program define maplestats_series, sclass
    syntax anything(name=rest equalok) [, names(string)]
    maplestats_names `names'
    local given "`s(names)'"
    sreturn clear
    local any 0
    local names
    while strtrim(`"`rest'"') != "" {
        gettoken item rest : rest, parse(" =")
        gettoken equal after : rest, parse(" =")
        local name "."
        if "`equal'" == "=" {
            local name `item'
            confirm name `name'
            gettoken item rest : after, parse(" =")
            local any 1
        }
        if inlist(`"`item'"', "", "=") {
            display as error "type a name, an equals sign and a series: rate=v2062815"
            exit 198
        }
        if "`name'" != "." & `: list name in names' {
            display as error "the name `name' is given twice"
            exit 198
        }
        local ids `ids' `item'
        local names `names' `name'
    }
    if "`given'" != "" {
        if `any' {
            display as error "choose rate=series or names()"
            exit 198
        }
        if `: word count `given'' != `: word count `ids'' {
            display as error "option names(): `: word count `given'' names for " ///
                "`: word count `ids'' series"
            exit 198
        }
        confirm names `given'
        local names "`given'"
        local any 1
    }
    sreturn local ids "`ids'"
    if `any' {
        sreturn local names "`names'"
    }
end

* The first day of from() and the last day of to(), as the server reads them.

program define maplestats_period, sclass
    syntax [, last(string) from(string) to(string)]

    sreturn clear
    if "`last'" != "" & "`from'`to'" != "" {
        display as error "choose last() or from() and to()"
        exit 198
    }
    if "`from'`to'" == "" {
        exit
    }

    * A side left open, or typed as a dot, runs to the first or the latest period.

    foreach side in from to {
        local `side' = strtrim("``side''")
        if "``side''" == "." {
            local `side'
        }
    }
    if "`from'" == "" {
        local from "1800-01-01"
    }
    if "`to'" == "" {

        * A projection's last period is decades away.

        local open "from"
        local to "2199-12-31"
    }
    foreach side in from to {
        local text = strlower("``side''")

        * tm(2020m1) is 2020m1, and 2020/01/31 is 2020-01-31.

        if ustrregexm("`text'", "^t[dmqy]\((.*)\)$") {
            local text = strtrim(ustrregexs(1))
        }
        if ustrregexm("`text'", "^[0-9]{4}/") {
            local text : subinstr local text "/" "-", all
        }
        local next = "`side'" == "to"
        local day = .
        if ustrregexm("`text'", "^[0-9]{4}$") {
            local day = mdy(1, 1, `text' + `next') - `next'
        }
        else if ustrregexm("`text'", "^([0-9]{4})[ -]?q([1-4])$") {
            local day = dofq(yq(`=ustrregexs(1)', `=ustrregexs(2)') + `next') - `next'
        }
        else if ustrregexm("`text'", "^([0-9]{4})(m|-)([0-9]{1,2})$") {
            local day = dofm(ym(`=ustrregexs(1)', `=ustrregexs(3)') + `next') - `next'
        }
        else if ustrregexm("`text'", "^[0-9]{4}-[0-9]{1,2}-[0-9]{1,2}$|^[0-9]{8}$") {
            local day = daily("`text'", "YMD")
        }
        else if ustrregexm("`text'", "^[0-9]{4}[ -]?[a-z]+$|^[a-z]+[ -]?[0-9]{4}$") {
            local order = cond(real(substr("`text'", 1, 1)) < ., "YM", "MY")
            local day = dofm(monthly("`text'", "`order'") + `next') - `next'
        }
        else if ustrregexm("`text'", "[a-z]") {
            local day = daily("`text'", "DMY")
        }
        if missing(`day') | `day' < td(01jan1600) {
            display as error "option `side'(): `text' is not a year, quarter, month or day; " ///
                "type 2020, 2020q1, 2020m1 or 2020-01-31"
            exit 198
        }
        if ustrregexm("`text'", "^[0-9]{4}$") & `day' < td(01jan1800) {
            display as error "option `side'(): `text' is read as a year; a Stata date goes " ///
                "in as text, such as 2020m1 or 2020-01-31, and from(.) loads every period"
            exit 198
        }
        local `side'_day = `day'
        sreturn local `side' = string(`day', "%tdCCYY-NN-DD")
    }
    if `from_day' > `to_day' {
        display as error "from() is after to()"
        exit 198
    }
    if "`open'" != "" {
        sreturn local typed "from `s(from)'"
    }
end

* What vector and boc add when the caller's options say nothing else.

program define maplestats_defaults, sclass
    syntax [, append merge MERGE2(string asis) timevar(string) tsset rawdates ///
        frequency(string) *]

    * memory: merge without a period, which then takes the span of the data in memory.

    sreturn clear
    if !ustrregexm(`" `macval(options)'"', " (latest_n|recent[a-z_]*|(start|end)_[a-z_]*)\(") {
        sreturn local free "free"
        sreturn local memory "`merge'"
    }
    sreturn local timevar "`timevar'"
    sreturn local frequency = strlower(strtrim(subinstr(`"`frequency'"', `"""', "", .)))
    local joined = "`append'`merge'" != "" | `"`merge2'"' != ""
    if !`joined' & "`timevar'`rawdates'" == "" {
        local defaults "timevar(date)"
    }
    if !`joined' & "`rawdates'`tsset'" == "" {
        local defaults "`defaults' tsset"
    }
    sreturn local defaults "`defaults'"
end

* Gives each series the name typed for it. A series the server did not return has none.

program define maplestats_rename, sclass
    syntax [, found(string) names(string) ids(string)]
    sreturn clear
    local i 0
    foreach name of local names {
        local variable : word `++i' of `found'
        if "`name'" != "." & "`variable'" == "." {
            display as text "(no variable `name': `: word `i' of `ids'' brought no values)"
        }
        else if "`name'" != "." {
            local old `old' `variable'
            local new `new' `name'
            local variable "`name'"
        }
        local renamed `renamed' `variable'
    }
    if "`old'" != "" {
        rename (`old') (`new')
    }
    sreturn local found "`renamed'"
end

* Puts what a variable counts (%td, %tm, %tq, %ty...) in the caller's local, or nothing.
* Whole numbers that read as years are years, whatever their format.

program define maplestats_unit
    args variable result
    local unit
    capture confirm numeric variable `variable', exact
    if _rc == 0 {
        local format : format `variable'
        local format : subinstr local format "-" ""
        if substr("`format'", 1, 2) == "%d" {
            local unit "%td"
        }
        else if substr("`format'", 1, 2) == "%t" {
            local unit = substr("`format'", 1, 3)
        }
        else {
            quietly count if !missing(`variable')
            local values = r(N)
            quietly count if `variable' == floor(`variable') & inrange(`variable', 1700, 2200)
            local unit = cond(`values' > 0 & r(N) == `values', "%ty", "")
        }
    }
    c_local `result' "`unit'"
end

* The variables with a date format that count the same periods.

program define maplestats_same_period
    args unit result
    quietly ds, has(format %*t* %*d*)
    foreach variable in `r(varlist)' {
        maplestats_unit `variable' has
        if "`has'" == "`unit'" {
            local same `same' `variable'
        }
    }
    c_local `result' "`same'"
end

* The time variable of the data in memory: the one tsset declared, else one named after
* what it is. It must count the same periods as the new rows. Any other is for the user
* to name: a hiring date also counts days.

program define maplestats_find_time, sclass
    args time unit merge
    sreturn clear
    foreach name in `: char _dta[_TStvar]' date `time' day week month quarter year {
        maplestats_unit `name' has
        if "`has'" == "`unit'" {
            sreturn local timevar "`name'"
            exit
        }
    }
    maplestats_same_period `unit' same
    if "`merge'" == "" {
        if "`same'" != "" {
            display as text "(note: the new rows' date is in `time'. To put it in a variable " ///
                "you have, name that one with timevar(): `same')"
            exit
        }

        * Months under quarters would leave two date variables, each half empty.

        quietly ds, has(format %*t* %*d*)
        foreach name in `r(varlist)' `: char _dta[_TStvar]' date day week month quarter year {
            maplestats_unit `name' has
            if "`has'" != "" {
                display as error "option append: the data in memory are dated by `name' (`has'), " ///
                    "and the new rows count other periods (`unit'); load both with the same " ///
                    "frequency, for example with frequency(monthly), or type timevar(`time') to " ///
                    "keep both dates"
                exit 111
            }
        }
        exit
    }
    if "`same'" != "" {
        display as error "option merge: say which variable dates your data, for example " ///
            "timevar(`: word 1 of `same'')"
        exit 111
    }
    local coarser monthly
    foreach name in `: char _dta[_TStvar]' date day week month quarter year {
        maplestats_unit `name' has
        if inlist("`has'", "%tq", "%ty") {
            local coarser = cond("`has'" == "%tq", "quarterly", "annual")
        }
    }
    display as error "option merge: the data in memory have no date variable that counts " ///
        "the same periods (`unit'); load both with the same frequency, for example with " ///
        "frequency(`coarser')"
    exit 111
end

* The first and last day the data in memory cover, for merge without a period.

program define maplestats_memory_range, sclass
    args timevar
    sreturn clear

    * Which of them the new rows match depends on what they count, not known yet: the span
    * of all of them has the periods of each.

    local names "`timevar'"
    if "`timevar'" == "" {
        local names `: char _dta[_TStvar]' date day week month quarter year
    }
    local from .
    local to .
    foreach name of local names {
        maplestats_unit `name' unit
        if inlist("`unit'", "%td", "%tw", "%tm", "%tq", "%th", "%ty") {
            quietly summarize `name', meanonly
            if r(N) > 0 {
                local letter = substr("`unit'", 3, 1)
                local first = r(min)
                local end = r(max)
                if "`letter'" != "d" {
                    local first = dof`letter'(`first')
                    local end = dof`letter'(`end' + 1) - 1
                }
                local from = min(`from', `first')
                local to = max(`to', `end')
            }
        }
    }
    if `from' < . {
        sreturn local from = string(`from', "%tdCCYY-NN-DD")
        sreturn local to = string(`to', "%tdCCYY-NN-DD")
    }
end

* merge without a varlist needs one row per period to bring.

program define maplestats_one_a_period
    args time keys
    if "`time'" == "" {
        display as error "option merge: the rows have no date variable; type merge(type varlist)"
        exit 198
    }
    capture isid `time' `keys'
    if _rc {
        display as error "option merge: several of the new rows share a date; add wide, " ///
            "or type merge(type varlist)"
        exit 459
    }
end

* A panel is matched on its members too, by the names the table gives them.

program define maplestats_has_keys
    foreach key in `0' {
        capture confirm string variable `key', exact
        if _rc {
            display as error "option merge: with long, the data in memory need a text variable " ///
                "`key' with the names the table uses; rename yours, or make it with decode"
            exit 111
        }
    }
end

* Names in memory that no new row has: a different spelling, or a place the table lacks.

program define maplestats_unmatched
    gettoken found keys : 0
    foreach key of local keys {
        tempvar any
        quietly bysort `key' (`found'): generate byte `any' = `found'[_N] == 3
        quietly levelsof `key' if !`any', local(lacking) clean separate(", ")
        if `"`lacking'"' != "" {
            display as error `"(no new rows for `key': `macval(lacking)')"'
        }
        drop `any'
    }
end

* Months and quarters are both counts since 1960: joined, one would read as the other.

program define maplestats_same_unit
    args time new append
    capture confirm variable `time', exact
    if _rc {
        exit
    }
    maplestats_unit `time' old
    if "`old'" != "`new'" {
        maplestats_same_period `new' same
        local old = cond("`old'" == "", "not a date", "`old'")
        local fix "load both with the same frequency, for example with frequency(monthly)"
        if "`same'" != "" {
            local fix "name the variable to use with timevar(): `same'"
        }
        display as error "variable `time' is `old' in the data in memory and `new' in the " ///
            "new rows; `fix'"
        exit 198
    }

    * A daily value is not a month's.

    if "`append'" == "" & "`new'" == "%td" {
        quietly count if !missing(`time')
        local dated = r(N)
        quietly count if day(`time') == 1
        if r(N) == `dated' & `dated' > 1 {
            display as text "(note: every `time' in memory is the first day of a month, and " ///
                "gets that day's value. For monthly values, make a monthly variable with " ///
                "mofd() and add frequency(monthly))"
        }
    }
end

* merge keeps the values in memory for a variable both datasets have.

program define maplestats_shared
    args rows match new options
    if ustrregexm(`"`options'"', "[ ,]update") {
        exit
    }
    foreach variable of local new {
        local key : list variable in match
        capture confirm variable `variable', exact
        if !_rc & !`key' {
            local shared `shared' `variable'
        }
    }
    if "`shared'" == "" {
        exit
    }
    if `"`options'"' == "plain" & "`: list new - match'" == "`shared'" {
        display as error "option merge: `shared' is already in memory, and merge keeps its " ///
            "values; name the new series, as in rate=FXUSDCAD"
        exit 110
    }
    display as text "(note: in both datasets, and merge keeps the ones in memory: " ///
        "`shared'. Name the new ones, as in rate=FXUSDCAD)"

    * merge would give the notes of the new series to the values it keeps.

    tempname new_rows
    frame create `new_rows'
    frame `new_rows' {
        quietly use "`rows'"
        foreach variable of local shared {
            foreach name in `: char `variable'[]' {
                char `variable'[`name']
            }
        }
        quietly save "`rows'", replace
    }
    frame drop `new_rows'
end

program define maplestats_timevar
    args found name
    if "`found'" == "" {
        display as error "option timevar(): the rows have no date variable"
        exit 198
    }
    if "`found'" != "`name'" {
        rename `found' `name'
        label variable `name' ""
    }
end

program define maplestats_tsset
    args time panel
    if "`time'" == "" {
        display as error "option tsset: the rows have no date variable"
        exit 198
    }
    if "`panel'" != "" {
        capture confirm numeric variable `panel'
        if _rc {
            encode `panel', generate(`panel'_no)
            local panel "`panel'_no"
        }
    }
    capture noisily tsset `panel' `time'
    if _rc == 451 {
        display as error "several rows share a date: load them without tsset, then " ///
            "tsset with the variable that tells them apart"
    }
    exit _rc
end

* Values in the dollars of one period, by the monthly Consumer Price Index, all items.

program define maplestats_deflate, rclass
    syntax varlist(numeric) [if] [in], base(string) [GENerate(string) geography(string asis) ///
        by(varname string) TIMEvar(varname numeric) cache(passthru) lang(passthru)]

    if `"`geography'"' != "" & "`by'" != "" {
        display as error "choose geography() or by()"
        exit 198
    }
    if "`generate'" == "" {
        foreach variable of local varlist {
            local generate `generate' `=usubstr("`variable'", 1, 27)'_real
        }
    }
    maplestats_names `generate'
    local generate "`s(names)'"
    confirm new variable `generate'
    marksample touse, novarlist
    if `: word count `generate'' != `: word count `varlist'' {
        display as error "option generate(): type one name for each variable"
        exit 198
    }

    * The base is a year, a quarter or a month.

    if strtrim("`base'") == "." {
        display as error "option base(): type a year, a quarter or a month, such as 2020 or 2020m1"
        exit 198
    }
    * Its own message: the user typed base(), not from().

    capture maplestats_period, from(`base') to(`base')
    if _rc {
        display as error "option base(): type a year, a quarter or a month, such as 2020 or 2020m1"
        exit 198
    }
    local base_first = daily("`s(from)'", "YMD")
    local base_last = daily("`s(to)'", "YMD")
    if `base_first' == `base_last' {
        display as error "option base(): type a year, a quarter or a month, such as 2020 or 2020m1"
        exit 198
    }

    * What dates the values, and the span they cover.

    local candidates "`timevar'"
    if "`timevar'" == "" {
        local candidates date day month quarter year
        local declared : char _dta[_TStvar]
        capture confirm variable `declared', exact
        if _rc == 0 & "`declared'" != "" {
            local candidates "`declared'"
        }
    }
    local time
    foreach name of local candidates {
        maplestats_unit `name' unit
        if "`time'" == "" & inlist("`unit'", "%td", "%tm", "%tq", "%ty") {
            local time "`name'"
            local letter = substr("`unit'", 3, 1)
        }
    }
    if "`time'" == "" {
        if "`timevar'`declared'" != "" {
            display as error "variable `candidates' does not count days, months, quarters or " ///
                "years; name one that does with timevar()"
            exit 111
        }
        display as error "the data in memory have no variable of days, months, quarters or " ///
            "years; name it with timevar()"
        exit 111
    }
    maplestats_memory_range `time'
    if "`s(from)'" == "" {
        display as error "variable `time' has no dates"
        exit 2000
    }
    local first = min(dofm(mofd(daily("`s(from)'", "YMD"))), `base_first')
    local last = max(daily("`s(to)'", "YMD"), `base_last')
    local until "to(`=string(`last', "%tdCCYY-NN-DD")')"
    if "`s(typed)'" != "" {
        local until
    }
    * Kept as typed, so that two quoted places are two places.

    local place `"`geography'"'
    if `"`place'"' == "" {
        local place "Canada"
    }
    if "`by'" != "" {
        local place "_all"
    }
    tempname cpi
    quietly maplestats_table 18-10-0004, geography(`macval(place)') products(All-items) long ///
        from(`=string(`first', "%tdCCYY-NN-DD")') `until' ///
        frame(`cpi') `cache' `lang'
    local places : word 1 of `r(dimensions)'
    local place `"`r(place)'"'
    if "`by'" == "" & `: word count `r(vectors)'' > 1 {
        display as error "option geography(): type one place, or by() for the place of each " ///
            "observation"
        exit 198
    }

    * The average index of each whole period and of the base.

    tempvar period link ratio index at_base index_base known known_base
    local months = cond("`letter'" == "y", 12, cond("`letter'" == "q", 3, 1))
    local base_months = mofd(`base_last') - mofd(`base_first') + 1
    frame `cpi' {
        javacall io.danielstats.maplestats.StataMain sources, jars(maplestats_0_6_7.jar)
        local ms_after `"`macval(ms_sources)'"'
        local read "`ms_read'"
        local french = "`ms_lang'" == "fr"
        if "`read'" == "" {
            local read = string(daily(c(current_date), "DMY"), "%tdCCYY-NN-DD")
        }

        * Only these names of ours, so that by() can have any name.

        tempvar month cpi_value
        rename (date value) (`month' `cpi_value')
        keep `month' `cpi_value' `=cond("`by'" == "", "", "`places'")'
        if !inlist("`by'", "", "`places'") {
            rename `places' `by'
        }
        quietly {
            generate `period' = `month'
            if inlist("`letter'", "q", "y") {
                replace `period' = `letter'ofd(dofm(`month'))
            }
            generate double `at_base' = `cpi_value' ///
                if inrange(dofm(`month'), `base_first', `base_last')
            bysort `by' `period' (`month'): egen double `index' = mean(`cpi_value')
            by `by' `period': egen `known' = count(`cpi_value')
            sort `by' `month'
            if "`by'" == "" {
                egen double `index_base' = mean(`at_base')
                egen `known_base' = count(`at_base')
            }
            else {
                by `by': egen double `index_base' = mean(`at_base')
                by `by': egen `known_base' = count(`at_base')
            }
            summarize `known_base', meanonly
            local found = r(max)
            keep if `known' == `months' & `known_base' == `base_months'
            generate double `ratio' = `index_base' / `index'
            bysort `by' `period': keep if _n == 1
        }
    }
    if `found' < `base_months' {
        display as error "option base(): the Consumer Price Index does not cover all of `base'"
        exit 459
    }

    quietly {
        generate `period' = `time'
        if "`letter'" == "d" {
            replace `period' = mofd(`time')
        }
        frlink m:1 `by' `period', frame(`cpi') generate(`link')
        tempvar factor
        frget `factor' = `ratio', from(`link')
    }
    local where = cond("`by'" == "", "`place'", "by `by'")
    local lieu = cond("`by'" == "", "`place'", "selon `by'")
    local i 0
    foreach variable of local varlist {
        local new : word `++i' of `generate'
        quietly generate double `new' = `variable' * `factor' if `touse'
        format `: format `variable'' `new'
        local label : variable label `variable'
        if `"`macval(label)'"' == "" {
            local label "`variable'"
        }

        * Of a unit that ends the label, such as (Current dollars, millions), the scale stays.

        local suffix " (`base' dollars)"
        local unit "\(([Cc]urrent |[A-Za-z]+ of (current )?)?[Dd]ollars( courants)?([^()]*)\)$"
        if ustrregexm(`"`macval(label)'"', " *`unit'") {
            local before = cond(inlist(ustrregexs(1), "Current ", "current "), "", ustrregexs(1))
            local suffix " (`=subinstr("`before'", "current ", "", 1)'`base' dollars`=ustrregexs(4)')"
            local scale = ustrregexs(4)
            local label = ustrregexrf(`"`macval(label)'"', " *`unit'", "")
        }
        else {
            local scale
        }
        if `french' {
            local suffix " (dollars de `base'`scale')"
        }
        local room = 80 - ustrlen("`suffix'")
        local label = usubstr(`"`macval(label)'"', 1, `room')
        label variable `new' `"`macval(label)'`suffix'"'
        quietly count if !missing(`variable') & `touse'
        local known = r(N)
        quietly count if !missing(`new')
        local shown = cond(r(N) < `known', "error", "text")
        if `french' {
            notes `new': `variable' en dollars de `base' : multiplié par l'Indice des prix à la ///
                consommation moyen de `base' et divisé par celui de chaque période. Ensemble, ///
                `lieu', non désaisonnalisé, Statistique Canada, tableau 18-10-0004-01, ///
                consulté le `read'.
            display as `shown' "(`new' : `variable' en dollars de `base', selon l'IPC " ///
                "d'ensemble, `lieu', d'après `time'; " r(N) " valeurs sur `known')"
        }
        else {
            notes `new': `variable' in `base' dollars: multiplied by the average Consumer ///
                Price Index of `base' and divided by that of each period. All-items, `where', ///
                not seasonally adjusted, Statistics Canada table 18-10-0004-01, read `read'.
            display as `shown' "(`new': `variable' in `base' dollars, by the all-items CPI, " ///
                "`where', matched on `time'; " r(N) " of `known' values)"
        }
    }
    if "`by'" != "" {
        quietly levelsof `by' if missing(`link') & `touse', local(lacking) clean separate(", ")
        if `"`lacking'"' != "" {
            local what = cond(`french', "certaines périodes sans indice pour", ///
                "some periods without an index for")
            display as error `"(`what' `by': `macval(lacking)')"'
        }
    }
    drop `period' `link' `factor'

    * maplestats code says that its script does not make these.

    char _dta[maplestats_deflated] `: char _dta[maplestats_deflated]' `generate'
    javacall io.danielstats.maplestats.StataMain sources, jars(maplestats_0_6_7.jar)
    local ms_before `"`macval(ms_sources)'"'
    javacall io.danielstats.maplestats.StataMain join, jars(maplestats_0_6_7.jar)

    return local geography `"`macval(where)'"'
    return local base "`base'"
    return local timevar "`time'"
    return local varlist "`generate'"
end

program define maplestats_plan, rclass
    syntax anything(name=query id="question" everything) [, lang(string)]

    javacall io.danielstats.maplestats.StataMain plan, jars(maplestats_0_6_7.jar)
    return local tools `"`macval(ms_tools)'"'
end

program define maplestats_code, rclass
    syntax [anything(name=tool id="tool name")] ///
        [, script(string) language(string) saving(string asis) replace *]

    * Without a tool, the script fetches the data in memory. language() is the older name
    * of script().

    if "`tool'" == "" & ustrregexm(`"`macval(options)'"', "^ *lang\(([A-Za-z]*)\) *$") {
        local lang = ustrregexs(1)
        local options
    }
    if "`tool'" == "" & `"`macval(options)'"' != "" {
        display as error "type the tool's name before its options, or no options for a script " ///
            "that fetches the data in memory"
        exit 198
    }
    if "`script'" != "" {
        local language = strlower("`script'")
    }
    local ms_script "`language'"
    if "`language'" == "" {
        local language "stata"
    }
    if "`language'" == "all" {
        display as error "option script(): name one language"
        exit 198
    }
    local r "R"
    local python "py"
    local julia "jl"
    local excel "pq"
    local sas "sas"
    local stata "do"
    maplestats_filename, saving(`saving') `replace' suffix(``language'')
    local filename `"`s(filename)'"'

    javacall io.danielstats.maplestats.StataMain code, jars(maplestats_0_6_7.jar)
    return local filename `"`filename'"'
    return local packages `"`macval(ms_packages)'"'
    return local method `"`macval(ms_method)'"'
    return local source_url `"`macval(ms_source_url)'"'
    return local language "`language'"
    return local tool "`tool'"
end

* The sources of the data in memory, for a paper.

program define maplestats_cite, rclass
    syntax [, bibtex saving(string asis) replace lang(string)]

    local suffix = cond("`bibtex'" == "", "txt", "bib")
    maplestats_filename, saving(`saving') `replace' suffix(`suffix')
    local filename `"`s(filename)'"'

    javacall io.danielstats.maplestats.StataMain cite, jars(maplestats_0_6_7.jar)
    return local filename `"`filename'"'
    return scalar N = `ms_n'
end

program define maplestats_raw, rclass
    syntax anything(name=tool id="tool name") [, saving(string asis) replace *]

    maplestats_filename, saving(`saving') `replace' suffix(json)
    local filename `"`s(filename)'"'

    javacall io.danielstats.maplestats.StataMain raw, jars(maplestats_0_6_7.jar)
    return local filename `"`filename'"'
    return local tool "`tool'"
end

* Reads saving(filename) or saving(filename, replace), adds the suffix to a name
* without one, and stops if the file exists.

program define maplestats_filename, sclass
    syntax [, saving(string asis) replace suffix(string)]

    sreturn clear
    if `"`saving'"' == "" {
        exit
    }
    gettoken filename suboption : saving, parse(",")
    local filename `filename'
    local suboption = strtrim(subinstr(`"`suboption'"', ",", "", 1))
    if !inlist("`suboption'", "", "replace") {
        display as error "option saving(): `suboption' not allowed"
        exit 198
    }
    if "`suffix'" != "" & !ustrregexm(`"`filename'"', "\.[^./\\]*$") {
        local filename `"`filename'.`suffix'"'
    }
    if "`replace'`suboption'" == "" {
        confirm new file `"`filename'"'
    }
    sreturn local filename `"`filename'"'
end
