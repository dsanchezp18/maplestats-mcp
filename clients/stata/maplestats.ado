*! maplestats 0.6.20  Canadian open data with their citation
*! Author: Daniel Sanchez

program define maplestats
    version 17

    maplestats_language `macval(0)'
    gettoken subcommand rest : 0, parse(" ,")
    if inlist(`"`subcommand'"', "", ",") {
        maplestats_overview
        exit
    }

    * Three letters are enough, as in des for describe.

    local known 0
    foreach name in find table series download vector boc search describe get plan deflate ///
        cite code raw pumf {
        if `"`subcommand'"' == "`name'" ///
            | (strlen(`"`subcommand'"') > 2 & strpos("`name'", `"`subcommand'"') == 1) {
            local subcommand "`name'"
            local known 1
        }
    }
    if !`known' {
        maplestats_say error ///
            `"maplestats has no subcommand `subcommand'; it has search, find, table, series, download, describe, get, plan, deflate, cite, code, raw, pumf, vector and boc. To look for data, type maplestats find and what you need; see {help maplestats}"' ///
            `"maplestats n'a pas de sous-commande `subcommand' ; il a search, find, table, series, download, describe, get, plan, deflate, cite, code, raw, pumf, vector et boc. Pour chercher des données, tapez maplestats find et ce qu'il vous faut ; voir {help maplestats_fr}"'
        
        exit 198
    }
    if "`subcommand'" == "series" {
        local subcommand "timeseries"
    }
    maplestats_`subcommand' `macval(rest)'
end

* The language of the command's own messages: lang(), else the setting MAPLESTATS_LANG.

program define maplestats_language
    local said
    if ustrregexm(`" `macval(0)'"', `"[ ,]lang\( *"?([A-Za-z]+)"? *\)"') {
        local said = ustrregexs(1)
    }
    if !inlist(strlower("`said'"), "en", "fr") {
        local said `"$MAPLESTATS_LANG"'
        if `"`said'"' == "" {
            local said : environment MAPLESTATS_LANG
        }
    }
    global MAPLESTATS__FR = strlower(`"`said'"') == "fr"
end

* One of two texts, by that language.

program define maplestats_say
    args style english french
    if "$MAPLESTATS__FR" == "1" {
        display as `style' `"`macval(french)'"'
    }
    else {
        display as `style' `"`macval(english)'"'
    }
end

program define maplestats_overview
    if "$MAPLESTATS__FR" == "1" {
        display as text _newline "Chercher des données  " ///
            "{stata maplestats find unemployment rate, lang(fr):maplestats find unemployment rate, lang(fr)}"
        display as text "Les options d'un tableau  " ///
            "{stata maplestats table 14-10-0287, lang(fr):maplestats table 14-10-0287, lang(fr)}"
        display as text "Charger des séries    " as input ///
            "maplestats series v2062815, from(2020m1) lang(fr) clear"
        display as text "Un tableau entier     " as input ///
            "maplestats download 18-10-0004, geography(Alberta) latest(24) lang(fr) clear"
        display as text "Microdonnées         " as input "maplestats pumf lfs, year(2024) lang(fr) clear"
        display as text "Retirer l'inflation   " as input "maplestats deflate wage, base(2020) lang(fr)"
        display as text "Citer les sources     " as input "maplestats cite, lang(fr)"
        display as text "Toute autre source    " ///
            "{stata maplestats search loyer Toronto, lang(fr):maplestats search loyer Toronto, lang(fr)}"
        display as text _newline "Tout le reste est dans {help maplestats_fr}."
        exit
    }
    display as text _newline "Look for data          " ///
        "{stata maplestats find unemployment rate:maplestats find unemployment rate}"
    display as text "See a table's options  " ///
        "{stata maplestats table 14-10-0287:maplestats table 14-10-0287}"
    display as text "Load series of it      " as input ///
        "maplestats table 14-10-0287, geography(Alberta) labour(Unemployment rate) ///"
    display as input _col(28) "data(Seasonally adjusted) from(2020m1) clear"
    display as text "Or series by number    " as input "maplestats series v2062815 v2062811, latest(24)"
    display as text "A whole table, sliced  " as input ///
        "maplestats download 18-10-0004, geography(Alberta) products(All-items) latest(24) clear"
    display as text "Add another beside it  " as input ///
        "maplestats boc usd=FXUSDCAD, frequency(monthly) merge"
    display as text "Microdata              " as input "maplestats pumf lfs, year(2024) clear"
    display as text "Take out inflation     " as input "maplestats deflate wage, base(2020)"
    display as text "Cite the sources       " as input "maplestats cite"
    display as text "Any other source       " ///
        "{stata maplestats search rent in Toronto:maplestats search rent in Toronto}"
    display as text _newline "Everything else is in {help maplestats}, or in French in " ///
        "{help maplestats_fr}."
end

program define maplestats_search, rclass
    syntax anything(name=query id="search text" everything) [, lang(string)]

    javacall io.danielstats.maplestats.StataMain search, jars(maplestats_0_6_20.jar)
    return local tools `"`macval(ms_tools)'"'
    return scalar N = `ms_n'
end

* Statistics Canada tables and Bank of Canada series with these words.

program define maplestats_find, rclass
    syntax anything(name=query id="search text" everything) [, lang(string)]

    javacall io.danielstats.maplestats.StataMain find, jars(maplestats_0_6_20.jar)
    return local series `"`macval(ms_series)'"'
    return local tables `"`macval(ms_tables)'"'
    return scalar N = `ms_n'
end

* A Statistics Canada table: shows its dimensions, or loads the series of the members
* typed as options, such as geography(Alberta), through maplestats vector.

program define maplestats_table, rclass
    syntax anything(name=table id="table number") [, members(string asis) names(string) ///
        clear append merge MERGE2(passthru) frame(passthru) wide long allvars rawdates ///
        tsset timevar(passthru) cache(string asis) last(passthru) latest(string) from(passthru) ///
        to(passthru) date(passthru) year(passthru) month(passthru) qtr(passthru) transform(passthru) FREQuency(passthru) aggregation(passthru) ///
        index_base(passthru) window(passthru) lang(string) refresh *]

    maplestats_no_empty_merge `macval(0)'
    if "`latest'" != "" {
        maplestats_latest `"`last'"' `latest'
        local last "last(`latest')"
    }

    * No member typed: the whole table, as download loads it.

    local target `clear' `append' `merge' `merge2' `frame'
    local series_only `append' `merge' `merge2' `wide' `long' `rawdates' `timevar' `transform' ///
        `frequency' `aggregation' `index_base' `window' `=cond("`names'" == "", "", "names()")'
    if `"`target'`series_only'`last'`from'`to'`date'`year'`month'`qtr'`allvars'`tsset'`cache'`refresh'"' != "" ///
        & `"`macval(members)'`macval(options)'"' == "" & ustrregexm(`"`table'"', "^[0-9 -]+$") {
        local asked = cond("`lang'" == "", "", ", lang(`lang')")
        local series_only = stritrim(`"`series_only'"')
        if `"`series_only'"' != "" {
            maplestats_say error ///
                `"no members typed, so this is the whole table, which does not take `series_only'. Type members, which {stata maplestats table `table'`asked'} lists, or leave out `series_only' and type clear or frame()"' ///
                `"aucun membre tapé : c'est le tableau entier, qui n'accepte pas `series_only'. Tapez des membres, que {stata maplestats table `table'`asked'} énumère, ou retirez `series_only' et tapez clear ou frame()"'
            exit 198
        }
        if c(changed) & "`clear'`frame'" == "" {
            error 4
        }
        maplestats_say text ///
            "(no members typed, so loading the whole table, one row per series and period; to pick series, see {stata maplestats table `table'`asked'})" ///
            "(aucun membre tapé : chargement du tableau entier, une ligne par série et par période ; pour choisir des séries, voir {stata maplestats table `table'`asked'})"
        maplestats_download `table', `clear' `frame' `last' `from' `to' ///
            `date' `year' `month' `qtr' `allvars' `tsset' `refresh' ///
            `=cond(`"`cache'"' == "", "", `"cache(`cache')"')' `=cond("`lang'" == "", "", "lang(`lang')")'
        return add
        exit
    }
    local options `macval(options)' `refresh'

    * With nothing in memory, append is a first load.

    if "`append'" != "" & c(k) == 0 {
        local append
        local clear "clear"
    }
    maplestats_cache `cache'
    local ms_cache `"`s(folder)'"'
    local ms_cache_replace "`s(replace)'"

    local load `clear' `append' `merge' `wide' `long' `allvars' `rawdates' `tsset' ///
        `timevar' `last' `from' `to' `date' `year' `month' `qtr' `transform' `frequency' `aggregation' `index_base' `window'
    if `"`load'`merge2'`frame'`names'`cache'"' == "" & `"`macval(options)'"' == "" {
        local ms_show "show"
        local ms_changed = c(changed)
    }
    if "`append'" != "" & "`long'`wide'" == "" {
        maplestats_layout
        local `layout' "`layout'"
        local load `load' `layout'
    }
    local rows = "`long'" != ""
    if `"`macval(members)'"' != "" & `"`load'`merge2'`frame'`names'`macval(options)'"' != "" {
        maplestats_say text ///
            `"(note: members() only lists members; the other options were not used)"' ///
            `"(note : members() ne fait que lister les membres ; les autres options n'ont pas servi)"'
    }
    maplestats_names `names'
    local names "`s(names)'"

    * The same rule as get, before asking the server for anything.

    if c(changed) & "`ms_show'" == "" & `"`macval(members)'"' == "" ///
        & "`clear'`append'`merge'" == "" & `"`merge2'`frame'"' == "" {
        error 4
    }
    javacall io.danielstats.maplestats.StataMain table, jars(maplestats_0_6_20.jar)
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
        maplestats_say error ///
            "`tool' is a series, not a tool; to see it, type {stata maplestats vector `tool', last(3) clear}" ///
            "`tool' est une série, pas un outil ; pour la voir, tapez {stata maplestats vector `tool', last(3) lang(fr) clear}"
        exit 198
    }
    local 0 ", `lang'"
    syntax [, lang(string)]
    javacall io.danielstats.maplestats.StataMain describe, jars(maplestats_0_6_20.jar)
    return local required `"`macval(ms_required)'"'
    return local options `"`macval(ms_options)'"'
    return local tool "`tool'"
end

program define maplestats_get, rclass
    syntax anything(name=tool id="tool name") [, clear append merge MERGE2(string asis) ///
        frame(string) wide all allvars rawdates tsset timevar(name) cache(string asis) ///
        ms_ids(string asis) ms_names(string asis) ms_table(string) ///
        ms_value(string) ms_keys(string) ms_period(string) ms_keep(string) *]

    maplestats_not_table `"`tool'"' tool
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
        maplestats_say error ///
            `"choose one of clear, append, merge and frame()"' ///
            `"choisissez une seule option parmi clear, append, merge et frame()"'
        exit 198
    }
    if "`tsset'" != "" & `joined' {
        maplestats_say error ///
            `"tsset cannot be combined with append or merge; type it afterwards"' ///
            `"tsset ne va pas avec append ni merge ; tapez-le ensuite"'
        exit 198
    }
    if "`tsset'" != "" & "`rawdates'" != "" {
        maplestats_say error ///
            "choose tsset or rawdates: with rawdates the dates stay text, which tsset does not take" ///
            "choisissez tsset ou rawdates : avec rawdates les dates restent du texte, que tsset n'accepte pas"
        exit 198
    }
    if `"`merge2'"' != "" {
        maplestats_merge_type `merge2'
    }

    * The same rule as use: never drop unsaved data without clear.

    if c(changed) & `targets' == 0 {
        error 4
    }
    gettoken frame frame_replace : frame, parse(",")
    local frame = strtrim("`frame'")
    local frame_replace = strtrim(subinstr("`frame_replace'", ",", "", 1))
    if "`frame'" != "" {
        if `: word count `frame'' > 1 {
            maplestats_say error ///
                "option frame(): type one name; to replace a frame that exists, frame(`: word 1 of `frame'', replace)" ///
                "option frame() : tapez un seul nom ; pour remplacer un frame qui existe, frame(`: word 1 of `frame'', replace)"
            exit 198
        }
        confirm name `frame'
        if !inlist("`frame_replace'", "", "replace") {
            maplestats_say error ///
                `"option frame(): `frame_replace' not allowed"' ///
                `"option frame() : `frame_replace' non permis"'
            exit 198
        }
        if "`frame'" == c(frame) {
            maplestats_say error ///
                `"frame `frame' is the current one; use clear to replace its data"' ///
                `"le frame `frame' est le frame actif ; utilisez clear pour remplacer ses données"'
            exit 198
        }
        capture confirm new frame `frame'
        if _rc & "`frame_replace'" == "" {
            maplestats_say error "frame `frame' already exists; add replace: frame(`frame', replace)" ///
                "le frame `frame' existe déjà ; ajoutez replace : frame(`frame', replace)"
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
        jars(maplestats_0_6_20.jar)
    local rc = _rc
    local reported = `rc' == 0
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
            maplestats_say error ///
                `"option merge(): `clash' is the name of a new series, not its date"' ///
                `"option merge() : `clash' est le nom d'une nouvelle série, pas sa date"'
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
                maplestats_say error ///
                    "option merge(): the new rows have no variable `lacking'; they have `new_variables'" ///
                    "option merge() : les nouvelles lignes n'ont pas de variable `lacking' ; elles ont `new_variables'"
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
    if `rc' == 0 & !`joined' & "`ms_time'" != "" {
        quietly ds
        maplestats_stamp `ms_time' `r(varlist)'
    }
    if `rc' == 0 & `joined' {
        tempfile rows
        quietly save "`rows'"
        quietly ds
        local new_variables `r(varlist)'
        if "`ms_time'" != "" {
            maplestats_unit `ms_time' new_unit
        }
        javacall io.danielstats.maplestats.StataMain sources, jars(maplestats_0_6_20.jar)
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
        local mixed "`s(mixed)'"
        if `rc' == 0 & "`ms_time'" != "" {
            capture noisily maplestats_overlap `work' "`rows'" "`ms_time'" "`=cond("`ms_value'" == "", "value", "`ms_value'")'" ///
                "`new_variables'" "`mixed'"
            local rc = _rc
            local stamped "`s(known)'"
        }

        * The variable of the values, whose label append takes from the data in memory.

        local values = cond("`ms_value'" == "", "value", "`ms_value'")
        capture frame `work': local new_label : variable label `values'
        capture frame `work': local new_real : char `values'[maplestats_real]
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

        * The lines above say what was read, which is not in memory.

        if `reported' & c(k) > 0 {
            maplestats_say text ///
                "(nothing was loaded: the data in memory are as they were)" ///
                "(rien n'a été chargé : les données en mémoire sont restées telles quelles)"
        }
        exit `rc'
    }
    if `joined' {

        * The new series, and the ones known to hold only their own values, are marked below.

        foreach variable of local new_variables {
            capture confirm variable `variable', exact
            if _rc {
                local stamped `stamped' `variable'
            }
        }
        javacall io.danielstats.maplestats.StataMain sources, jars(maplestats_0_6_20.jar)
        local ms_before `"`macval(ms_sources)'"'
        if "`append'" != "" {
            local before = _N
            append using "`rows'"
            foreach variable of local mixed {
                char `variable'[maplestats_mixed] 1
            }
            maplestats_repeated `before' "`ms_time'" "`new_variables'"
            maplestats_one_unit `values' `"`macval(new_label)'"'

            * deflate looks up the vectors in constant dollars in this list.

            if "`new_real'" != "" {
                local real : char `values'[maplestats_real]
                char `values'[maplestats_real] `: list real | new_real'
            }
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
                local by "`ms_time' `=cond("$MAPLESTATS__FR" == "1", "et", "and")' `ms_keys'"
                maplestats_unmatched `found' `ms_keys'
            }
            sort `place'
            drop `found' `place'
            if "`sorted'" != "" {
                sort `sorted', stable
            }
            local shown = cond(`matched' == 0, "error", "text")
            maplestats_say `shown' ///
                "(merged by `by': period found in the new rows for `matched' of `=_N' observations)" ///
                "(fusion par `by' : période trouvée dans les nouvelles lignes pour `matched' des `=_N' observations)"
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

        maplestats_stamp `ms_time' `stamped'
        char _dta[maplestats_joined] `=cond("`append'" != "", "append", "merge")'
        javacall io.danielstats.maplestats.StataMain join, jars(maplestats_0_6_20.jar)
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

* The type and the variables of merge(), before anything is fetched.

program define maplestats_merge_type
    gettoken match options : 0, parse(",")
    gettoken type keys : match
    if !inlist("`type'", "1:1", "m:1", "1:m", "m:m") {
        maplestats_say error ///
            "option merge(): start with 1:1, m:1 or 1:m and then the variables, as in merge(1:1 month)" ///
            "option merge() : commencez par 1:1, m:1 ou 1:m, puis les variables, comme merge(1:1 month)"
        exit 198
    }
    if strtrim("`keys'") == "" {
        maplestats_say error ///
            "option merge(): type the variables after `type', as in merge(`type' month)" ///
            "option merge() : tapez les variables après `type', comme merge(`type' month)"
        exit 198
    }
    if strtrim("`keys'") != "_n" {
        unab keys : `keys'
    }
end

* Stata reads merge() as merge; the parentheses mean something was left out.

program define maplestats_no_empty_merge
    if ustrregexm(`"`macval(0)'"', "[ ,]merge\( *\)") {
        maplestats_say error ///
            `"option merge(): type the variables, or merge without parentheses"' ///
            `"option merge() : tapez les variables, ou merge sans parenthèses"'
        exit 198
    }
end

* Splits cache(folder) or cache(folder, replace) into s(folder) and s(replace).

* clear or frame(): the name of the frame to load into, or nothing for the one in use.

program define maplestats_frame, sclass
    syntax [, clear frame(string)]

    sreturn clear
    if "`clear'" != "" & `"`frame'"' != "" {
        maplestats_say error "choose one of clear and frame()" "choisissez clear ou frame()"
        exit 198
    }
    if c(changed) & "`clear'" == "" & `"`frame'"' == "" {
        error 4
    }
    gettoken frame frame_replace : frame, parse(",")
    local frame = strtrim("`frame'")
    local frame_replace = strtrim(subinstr("`frame_replace'", ",", "", 1))
    if "`frame'" != "" {
        if `: word count `frame'' > 1 {
            maplestats_say error ///
                "option frame(): type one name; to replace a frame that exists, frame(`: word 1 of `frame'', replace)" ///
                "option frame() : tapez un seul nom ; pour remplacer un frame qui existe, frame(`: word 1 of `frame'', replace)"
            exit 198
        }
        confirm name `frame'
        if !inlist("`frame_replace'", "", "replace") | "`frame'" == c(frame) {
            maplestats_say error "option frame(): name another frame, with replace if it exists" ///
                "option frame() : nommez un autre frame, avec replace s'il existe"
            exit 198
        }
        capture confirm new frame `frame'
        if _rc & "`frame_replace'" == "" {
            maplestats_say error "frame `frame' already exists; add replace: frame(`frame', replace)" ///
                "le frame `frame' existe déjà ; ajoutez replace : frame(`frame', replace)"
            exit 110
        }
    }
    sreturn local frame "`frame'"
end

program define maplestats_cache, sclass
    sreturn clear
    gettoken folder replace : 0, parse(",")
    local folder `folder'
    if "`folder'" == "," {
        maplestats_say error ///
            `"option cache(): type a folder before the comma"' ///
            `"option cache() : tapez un dossier avant la virgule"'
        exit 198
    }
    local replace = strtrim(subinstr("`replace'", ",", "", 1))
    if !inlist("`replace'", "", "replace") {
        maplestats_say error ///
            `"option cache(): `replace' not allowed"' ///
            `"option cache() : `replace' non permis"'
        exit 198
    }
    sreturn local folder `"`folder'"'
    sreturn local replace "`replace'"
end

* Statistics Canada vectors and Bank of Canada series, without the tool's name: one
* variable per series, dated by the variable date, and declared as time series.

program define maplestats_vector, rclass
    syntax anything(name=series id="vector numbers" equalok) ///
        [, last(numlist integer max=1 >0) latest(numlist integer max=1 >0) from(string) to(string) ///
        date(string) year(string) month(string) qtr(string) names(string) FREQuency(string) TRANSForm(passthru) AGGregation(passthru) all allvars ///
        long wide append *]

    if "`latest'" != "" {
        maplestats_latest "`last'" `latest'
        local last "`latest'"
    }

    * With nothing in memory, append is a first load.

    if "`append'" != "" & c(k) == 0 {
        local append
        local options "clear `macval(options)'"
    }
    maplestats_series `series', names(`names')
    local ids "`s(ids)'"
    local names "`s(names)'"
    foreach id of local ids {
        if ustrregexm("`id'", "^[vV]?[0-9]+-[vV]?[0-9]+$") {
            maplestats_say error ///
                "`id': type each vector, with blanks between them" ///
                "`id' : tapez chaque vecteur, séparés par des espaces"
            exit 198
        }
        if !ustrregexm("`id'", "^[vV]?[0-9]+$") {
            maplestats_say error ///
                "`id' is not a vector number such as v2062815; to look for a series by its name, type {stata maplestats find `id'}" ///
                "`id' n'est pas un numéro de vecteur comme v2062815 ; pour chercher une série par son nom, tapez {stata maplestats find `id', lang(fr)}"
            exit 198
        }
    }
    maplestats_frequency `frequency'
    local options `frequency' `transform' `aggregation' `macval(options)'
    maplestats_period, last(`last') from(`from') to(`to') ///
        date(`date') year(`year') month(`month') qtr(`qtr')
    local first "`s(from)'"
    local end "`s(to)'"
    local typed "`s(typed)'"
    local keep `"`s(keep)'"'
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
            maplestats_say text ///
                "(loading `: word count `ids'' whole series, which can take a minute or more; from() or last() loads less)" ///
                "(chargement de `: word count `ids'' séries entières, ce qui peut prendre une minute ou plus ; from() ou last() en chargent moins)"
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
        maplestats_say error ///
            `"choose one of long and wide"' ///
            `"choisissez long ou wide"'
        exit 198
    }
    if "`append'" != "" & "`long'`wide'" == "" {
        maplestats_layout
        local `layout' "`layout'"
    }
    maplestats_unused, `all' `=cond("`long'" == "", "`allvars'", "")'
    if "`long'" != "" & "`names'" != "" {
        maplestats_say error ///
            "names such as rate=v2062815 need one variable per series: leave out long, or add wide to append" ///
            "des noms comme rate=v2062815 demandent une variable par série : retirez long, ou ajoutez wide à append"
        exit 198
    }
    local layout = cond("`long'" == "", "wide", "")
    maplestats_get `tool', vector_ids(`ids') `period' `layout' `append' ///
        `=cond("`long'" == "", "", "`allvars'")' ms_period(`typed') ms_keep(`keep') ///
        ms_ids(`ids') ms_names(`names') `defaults' `macval(options)'
    return add
end

program define maplestats_boc, rclass
    syntax anything(name=series id="series names" equalok) ///
        [, last(numlist integer max=1 >0) latest(numlist integer max=1 >0) from(string) to(string) ///
        date(string) year(string) month(string) qtr(string) names(string) FREQuency(string) TRANSForm(passthru) AGGregation(passthru) all allvars ///
        append long *]

    if "`long'" != "" {
        maplestats_say error ///
            "option long is for maplestats table and vector; boc gives one variable per series" ///
            "l'option long sert à maplestats table et vector ; boc donne une variable par série"
        exit 198
    }
    if "`latest'" != "" {
        maplestats_latest "`last'" `latest'
        local last "`latest'"
    }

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
    maplestats_period, last(`last') from(`from') to(`to') ///
        date(`date') year(`year') month(`month') qtr(`qtr')
    local first "`s(from)'"
    local end "`s(to)'"
    local typed "`s(typed)'"
    local keep `"`s(keep)'"'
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
        ms_period(`typed') ms_keep(`keep') ms_ids(`ids') ms_names(`names') `append' `defaults' `macval(options)'
    return add
end

program define maplestats_latest
    args last latest
    if "`last'" != "" {
        maplestats_say error "choose latest() or last(); they are the same option" ///
            "choisissez latest() ou last() : c'est la même option"
        exit 198
    }
    confirm integer number `latest'
    if `latest' < 1 {
        maplestats_say error "option latest(): type a number of periods, 1 or more" ///
            "option latest() : tapez un nombre de périodes, 1 ou plus"
        exit 198
    }
end

* series is vector for Statistics Canada vector numbers and boc for Bank of Canada names.

program define maplestats_timeseries, rclass
    syntax anything(name=series id="series" equalok) [, *]
    maplestats_series `series'
    local vectors 0
    local bank 0
    foreach id in `s(ids)' {
        if ustrregexm("`id'", "^[vV]?[0-9]+$") {
            local ++vectors
        }
        else {
            local ++bank
        }
    }
    if `vectors' & `bank' {
        maplestats_say error ///
            "series holds Statistics Canada vectors or Bank of Canada series, not both: load one kind, then add the other with merge" ///
            "series reçoit des vecteurs de Statistique Canada ou des séries de la Banque du Canada, pas les deux : chargez les uns, puis ajoutez les autres avec merge"
        exit 198
    }
    local form = cond(`bank', "boc", "vector")
    maplestats_`form' `series', `macval(options)'
    return add
end

* A whole table or a whole result, kept on disk. A StatCan table is read straight from
* Statistics Canada's file, and only the rows asked for are loaded.

program define maplestats_download, rclass
    syntax anything(name=what id="table number or tool name") [using/] [, clear frame(string) ///
        from(string) to(string) last(numlist integer max=1 >0) ///
        date(string) year(string) month(string) qtr(string) ///
        latest(numlist integer max=1 >0) keep(string) allvars tsset cache(string asis) ///
        refresh lang(string) append merge MERGE2(string asis) *]

    maplestats_no_empty_merge `macval(0)'
    if ustrregexm(`"`what'"', "^[vV][0-9]+$") {
        maplestats_say error ///
            "`what' is a vector, not a table: type {stata maplestats vector `what'}" ///
            "`what' est un vecteur, pas un tableau : tapez {stata maplestats vector `what', lang(fr)}"
        exit 198
    }

    if "`latest'" != "" {
        maplestats_latest "`last'" `latest'
        local last "`latest'"
    }
    maplestats_cache `cache'
    local ms_cache `"`s(folder)'"'
    local ms_cache_replace "`s(replace)'"
    if "`refresh'" != "" {
        local ms_cache_replace "replace"
    }
    local ms_default `"`c(sysdir_personal)'maplestats_tables"'

    * A tool's name: get every row once, and keep them.

    if !ustrregexm(`"`what'"', "^[0-9 -]+$") {
        if `"`using'`from'`to'`date'`year'`month'`qtr'`last'`keep'`allvars'`tsset'"' != "" {
            maplestats_say error ///
                "using, the period options, keep(), allvars and tsset are for download with a table number; for a tool, type its own options" ///
                "using, les options de période, keep(), allvars et tsset servent à download avec un numéro de tableau ; pour un outil, tapez ses options"
            exit 198
        }
        if `"`ms_cache'"' == "" {
            local ms_cache `"$MAPLESTATS_CACHE"'
        }
        if `"`ms_cache'"' == "" {
            local ms_cache : environment MAPLESTATS_CACHE
        }
        if `"`ms_cache'"' == "" {
            local ms_cache `"`ms_default'"'
        }
        if "`frame'" != "" {
            local frame `"frame(`frame')"'
        }
        if "`lang'" != "" {
            local lang "lang(`lang')"
        }
        maplestats_get `what', all cache("`ms_cache'"`=cond("`ms_cache_replace'" == "", "", ", replace")') ///
            `clear' `frame' `lang' `append' `merge' ///
            `=cond(`"`merge2'"' == "", "", `"merge(`merge2')"')' `macval(options)'
        return add
        exit
    }
    if "`append'`merge'" != "" | `"`merge2'"' != "" {
        maplestats_say error ///
            "download with a table number does not append or merge: type clear, or frame(new) to keep the data in memory and join the two with append or merge afterwards; maplestats table takes append and merge" ///
            "download avec un numéro de tableau n'accepte ni append ni merge : tapez clear, ou frame(nouveau) pour garder les données en mémoire et joindre les deux ensuite avec append ou merge ; maplestats table accepte append et merge"
        exit 198
    }
    maplestats_frame, `clear' frame(`frame')
    local frame "`s(frame)'"
    maplestats_period, last(`last') from(`from') to(`to') ///
        date(`date') year(`year') month(`month') qtr(`qtr')
    local from "`s(from)'"
    local to "`s(to)'"
    local ms_keep `"`s(keep)'"'

    * The rows load in a frame of their own, which then takes the place of the one asked
    * for, without a second copy of them.

    local home = c(frame)
    tempname work
    frame create `work'
    frame change `work'
    capture noisily javacall io.danielstats.maplestats.StataMain download, ///
        jars(maplestats_0_6_20.jar)
    local rc = _rc
    if `rc' == 0 & "`tsset'" != "" {
        capture noisily maplestats_tsset "`ms_time'" "`ms_panel'"
        local rc = _rc
    }
    if `rc' {
        frame change `home'
        frame drop `work'
        exit `rc'
    }
    if "`frame'" != "" {
        frame change `home'
        capture frame drop `frame'
        frame rename `work' `frame'
    }
    else {
        frame drop `home'
        frame rename `work' `home'
    }
    return local file `"`macval(ms_file)'"'
    return local citation `"`macval(ms_citation)'"'
    return local panelvar `"`macval(ms_panel)'"'
    return local timevar `"`macval(ms_time)'"'
    return local table "`ms_table_number'"
    return scalar k = `ms_k'
    return scalar N = `ms_n'
end

* The shape append should give: that of the maplestats data in memory, c_local layout.

* Public use microdata files: the list of surveys, or the records of one.

program define maplestats_pumf, rclass
    gettoken survey rest : 0, parse(" ,")
    if `"`survey'"' == "," {
        local survey
        local rest `"`macval(0)'"'
    }
    if inlist(`"`survey'"', "", "search", "list", "describe") {
        gettoken words options : rest, parse(",")
        if `"`words'"' == "," {
            local words
            local options `"`rest'"'
        }
        local words = strtrim(`"`words'"')
        local 0 `"`options'"'
        syntax [, lang(string)]
        if inlist("`survey'", "search", "describe") & `"`words'"' == "" {
            maplestats_say error "type maplestats pumf `survey' and `=cond("`survey'" == "search", "a word, such as income", "a survey, such as lfs")'" ///
                "tapez maplestats pumf `survey' et `=cond("`survey'" == "search", "un mot, comme revenu", "une enquête, comme lfs")'"
            exit 198
        }
        local action "`survey'"
        javacall io.danielstats.maplestats.PumfCommands show, jars(maplestats_0_6_20.jar)
        return local surveys "`ms_surveys'"
        exit
    }

    local 0 `"`macval(rest)'"'

    * The condition is set aside before syntax, which would look for its variables
    * in the data in memory and not in the file.

    _parse comma ms_left ms_right : 0
    local ms_cond
    local ms_using
    while `"`macval(ms_left)'"' != "" {
        gettoken word ms_left : ms_left, parse(" ") bind quotes
        if `"`macval(word)'"' == "using" {
            local ms_using `"using `macval(ms_left)'"'
            local ms_left
        }
        else {
            local ms_cond `"`macval(ms_cond)' `macval(word)'"'
        }
    }
    gettoken word : ms_cond
    if !inlist(`"`macval(word)'"', "", "if") {
        maplestats_say error "type the survey, then if, using and the options: maplestats pumf lfs if prov==35, clear" ///
            "tapez l'enquête, puis if, using et les options : maplestats pumf lfs if prov==35, clear"
        exit 198
    }
    local 0 `"`macval(ms_using)' `macval(ms_right)'"'
    syntax [using/] [, date(string) year(string) month(string) from(string) to(string) ///
        last(numlist integer max=1 >0) latest(numlist integer max=1 >0) file(string) keep(string) ///
        repweights svyset nolabel clear frame(string) cache(string asis) refresh lang(string)]

    if "`latest'" != "" {
        maplestats_latest "`last'" `latest'
    }
    else {
        local latest "`last'"
    }
    if "`latest'" != "" & "`date'`year'`month'`from'`to'" != "" {
        maplestats_say error "choose latest() or the periods: date(), or year() with month()" ///
            "choisissez latest() ou les périodes : date(), ou year() avec month()"
        exit 198
    }
    maplestats_cache `cache'
    local ms_cache `"`s(folder)'"'
    local ms_cache_replace "`s(replace)'`refresh'"
    local ms_default `"`c(sysdir_personal)'maplestats_tables"'
    maplestats_frame, `clear' frame(`frame')
    local frame "`s(frame)'"
    maplestats_period, from(`from') to(`to') date(`date') year(`year') month(`month')
    local from "`s(from)'"
    local to "`s(to)'"
    local ms_keep `"`s(keep)'"'

    * The variables that if uses load too, to be there when it runs.

    local if = strtrim(`"`macval(ms_cond)'"')
    local ms_if
    local ms_ifwords
    if `"`if'"' != "" {
        local ms_if `" `macval(if)'"'
        local ms_ifwords = ustrregexra(ustrregexra(`"`macval(if)'"', `""[^"]*""', " "), "[^A-Za-z0-9_]+", " ")
    }
    tempfile ms_temp
    javacall io.danielstats.maplestats.PumfCommands plan, jars(maplestats_0_6_20.jar)

    * Each release loads in a frame of its own, latest first, and is kept on disk until all are in.

    local home = c(frame)
    tempname work
    frame create `work'
    frame change `work'
    capture noisily {
        local ms_first
        forvalues ms_i = 1/`ms_parts' {
            foreach name in dta drop reweight replicates date {
                local ms_`name'
            }
            drop _all
            label drop _all
            javacall io.danielstats.maplestats.PumfCommands load, jars(maplestats_0_6_20.jar)
            if `"`ms_dta'"' != "" {
                quietly use `"`ms_dta'"', clear
                quietly rename *, lower

                * A plain save must not write over the file kept for the next run.

                global S_FN
            }
            javacall io.danielstats.maplestats.PumfCommands loaded, jars(maplestats_0_6_20.jar)
            if "`ms_reweight'" != "" {
                quietly rename `ms_reweight' `ms_weight'
            }
            if "`ms_drop'" != "" {
                quietly drop `ms_drop'
            }
            if `"`if'"' != "" {
                quietly keep `if'
            }
            quietly order `ms_date'
            if `ms_i' == 1 {
                local ms_time "`ms_date'"
                local ms_first "`ms_replicates'"
            }
            if `ms_parts' > 1 {
                tempfile part`ms_i'
                quietly save "`part`ms_i''"
                local ms_saved `"`ms_saved' "`part`ms_i''""'
            }
        }
        local ms_replicates "`ms_first'"
        if `ms_parts' > 1 {

            * A variable that is text in one release and numbers in another becomes
            * numbers when every one of its values is a number.

            local ms_numbers
            local ms_labelled
            forvalues ms_i = 1/`ms_parts' {
                quietly use "`part`ms_i''", clear
                quietly ds, has(type numeric)
                local ms_here "`r(varlist)'"
                local ms_numbers : list ms_numbers | ms_here
                foreach name of local ms_here {
                    local ms_label : value label `name'
                    if "`ms_label'" != "" & !`: list name in ms_labelled' {
                        local ms_labelled `ms_labelled' `name'
                        local ms_label_`name' `ms_label'
                    }
                }
            }
            forvalues ms_i = 1/`ms_parts' {
                quietly use "`part`ms_i''", clear
                quietly ds, has(type string)
                local ms_here "`r(varlist)'"
                local ms_here : list ms_here & ms_numbers
                if "`ms_here'" != "" {
                    quietly destring `ms_here', replace
                    quietly save "`part`ms_i''", replace
                }
            }
            drop _all
            label drop _all
            capture append using `ms_saved'
            if _rc == 106 {
                maplestats_say error ///
                    "a variable is text in one release and numbers in another: choose the variables with keep(), or load the releases one by one in frames" ///
                    "une variable est du texte dans une version et des nombres dans une autre : choisissez les variables avec keep(), ou chargez les versions une à une dans des frames"
            }
            if _rc {
                exit _rc
            }
            foreach name of local ms_labelled {
                capture confirm numeric variable `name'
                if !_rc & "`: value label `name''" == "" {
                    label values `name' `ms_label_`name''
                }
            }
            sort `ms_time', stable
        }
        if _N == 0 {
            error 2000
        }
        javacall io.danielstats.maplestats.PumfCommands finish, jars(maplestats_0_6_20.jar)
        local ms_n = _N
        if "`svyset'" != "" {
            if "`repweights'" != "" & `"`ms_variance'"' != "" {
                quietly svyset [pw=`ms_weight'], `ms_variance'
                maplestats_say text ///
                    "(svyset with the replicate weights as `ms_guide' says)" ///
                    "(svyset avec les poids de répliques comme le dit `ms_guide')"
            }
            else {
                quietly svyset [pw=`ms_weight']
                maplestats_say text ///
                    "(svyset with the weight only: estimates are right, and their standard errors leave out the survey's design; its user guide says how to compute them)" ///
                    "(svyset avec le poids seulement : les estimations sont justes, et leurs erreurs types ignorent le plan de sondage ; le guide de l'enquête dit comment les calculer)"
            }
        }
    }
    local rc = _rc
    if `rc' {
        frame change `home'
        frame drop `work'
        exit `rc'
    }
    if "`frame'" != "" {
        frame change `home'
        capture frame drop `frame'
        frame rename `work' `frame'
    }
    else {
        frame drop `home'
        frame rename `work' `home'
    }
    return local file `"`macval(ms_file)'"'
    return local citation `"`macval(ms_citation)'"'
    return local command `"`macval(ms_command)'"'
    return local weight "`ms_weight'"
    return scalar releases = `ms_parts'
    return scalar N = `ms_n'
end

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
    local other = cond(`"`new_unit'"' == "", cond("$MAPLESTATS__FR" == "1", "d'autres unités", "other units"), `"`new_unit'"')
    capture confirm variable unit, exact
    local where = cond(_rc, "", cond("$MAPLESTATS__FR" == "1", " ; la variable unit dit laquelle", "; the variable unit says which"))
    local message = cond("$MAPLESTATS__FR" == "1", ///
        `"(`values' était en `macval(here_unit)', et les nouvelles lignes sont en `macval(other)'`where')"', ///
        `"(`values' was in `macval(here_unit)', and the new rows are in `macval(other)'`where')"')
    display as error `"`macval(message)'"'
end

* Appended values go under a variable of the same name: says so when that is another series.

program define maplestats_same_series, sclass
    args work stop
    macro shift 2
    sreturn clear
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
                    local `side' = cond("$MAPLESTATS__FR" == "1", "telles que publiées", "as published")
                }
            }
            maplestats_say error ///
                "the new rows of `variable' are not computed as the ones in memory:" ///
                "les nouvelles lignes de `variable' ne sont pas calculées comme celles en mémoire :"
            maplestats_both `"`macval(here)'"' `"`macval(new)'"'
            local mixed `mixed' `variable'
        }
        local here : char `variable'[note1]
        frame `work': local new : char `variable'[note1]

        * Two tables can give their series the same title, and one series has it in two languages.

        local here_id : char `variable'[maplestats_series]
        frame `work': local new_id : char `variable'[maplestats_series]
        if `"`macval(here_id)'"' != "" {
            if `"`macval(here_id)'"' == `"`macval(new_id)'"' {
                continue
            }
            if `"`macval(here)'"' == `"`macval(new)'"' {
                local here `"`macval(here_id)': `macval(here)'"'
                local new `"`macval(new_id)': `macval(new)'"'
            }
        }
        if `"`macval(here)'"' == "" | `"`macval(new)'"' == "" ///
            | `"`macval(here)'"' == `"`macval(new)'"' {
            continue
        }
        gettoken here_code : here_id
        gettoken new_code : new_id
        if `"`here_code'"' != "" & `"`here_code'"' == `"`new_code'"' {
            maplestats_say error ///
                "`variable' in memory is the same series, computed another way:" ///
                "`variable' en mémoire est la même série, calculée autrement :"
        }
        else {
            maplestats_say error ///
                `"`variable' in memory is another series:"' ///
                `"`variable' en mémoire est une autre série :"'
        }
        maplestats_both `"`macval(here)'"' `"`macval(new)'"'
        if "`stop'" != "" {
            maplestats_say error ///
                "add names() to name the new one, merge to put it beside, or load both with long to keep the place in a variable" ///
                "ajoutez names() pour nommer la nouvelle, merge pour la mettre à côté, ou chargez les deux avec long pour garder le lieu dans une variable"
            exit 198
        }
        maplestats_say error ///
            "(added to `variable', as its name says; nothing marks which is which)" ///
            "(ajoutée à `variable', comme son nom le dit ; rien n'indique laquelle est laquelle)"
        local mixed `mixed' `variable'
    }
    sreturn local mixed "`mixed'"
end

* Leaves out of the new rows the periods that the same series has in memory, and says so:
* the values in memory stay. A variable that holds several series cannot tell whose a row is,
* nor can one whose values are not those that maplestats loaded: Stata's own append may have
* put another series there. s(known) names the variables whose values are known.

program define maplestats_overlap, sclass
    sreturn clear
    args work rows time values new mixed
    capture confirm variable `time', exact
    if _rc {
        exit
    }
    local keys "`time'"
    local series : list new - keys
    capture confirm numeric variable vector_id, exact
    local long = _rc == 0
    frame `work': capture confirm numeric variable vector_id, exact
    local long = `long' & _rc == 0
    if `long' {
        local keys "vector_id `time'"
        local series "`values'"
    }

    * Only a plain time series has its empty periods filled. A panel, a repeated period or a
    * variable of the user's may mean that the row belongs to another unit: it gets new rows.

    local panel : char _dta[_TSpanel]
    local plain = "`panel'" == "" | (`long' & "`panel'" == "vector_id")
    foreach variable of varlist _all {
        if `: list variable in keys' {
            continue
        }
        if `long' {
            capture frame `work': confirm variable `variable', exact
            local plain = `plain' & _rc == 0
        }
        else if `"`: char `variable'[maplestats_series]'`: char `variable'[maplestats_basis]'"' == "" {
            local plain 0
        }
    }

    * With one row per series and period, a filled value brings its own flags.

    local flags
    if `long' & `plain' {
        foreach variable in symbol status security_level symbol_code status_code ///
            security_level_code release_time {
            foreach kind in string numeric {
                capture confirm `kind' variable `variable', exact
                if _rc == 0 {
                    capture frame `work': confirm `kind' variable `variable', exact
                    if _rc == 0 {
                        local flags `flags' `variable'
                    }
                }
            }
        }
    }
    local cut 0
    local filled 0
    local unsure 0
    local revised 0
    local changed

    * With one row per series and period, one variable holds the values of every series.

    local altered 0
    local stamp
    capture confirm numeric variable `values', exact
    if _rc == 0 {
        local one : char `values'[maplestats_series]
        if "`one'" == "" {
            local stamp : char `values'[maplestats_held]
        }
    }
    if "`stamp'" != "" {
        maplestats_signature `time' `values'
        local altered = "`stamp'" != "`s(signature)'"
        if !`altered' {
            local known "`values'"
        }
    }
    foreach variable of local series {
        capture confirm numeric variable `variable', exact
        if _rc | `: list variable in mixed' {
            continue
        }
        if "`: char `variable'[maplestats_mixed]'" != "" {
            continue
        }
        if !`long' {
            local here : char `variable'[maplestats_series]
            frame `work': local there : char `variable'[maplestats_series]
            if `"`macval(here)'"' == "" | `"`macval(here)'"' != `"`macval(there)'"' {
                continue
            }
        }
        local sure 1
        if !`long' {
            maplestats_signature `time' `variable'
            local stamp : char `variable'[maplestats_held]
            local sure = "`stamp'" != "" & "`stamp'" == "`s(signature)'"
        }
        if `sure' & !`long' {
            local known `known' `variable'
        }
        tempname held
        tempfile periods
        tempvar has old tag one fill
        tempfile fills

        * A value stored as float is compared as one.

        local differs "reldif(`variable', `old') > 1e-12"
        if "`: type `variable''" == "float" {
            local differs "float(`variable') != `old'"
        }
        quietly frame put `keys' `variable', into(`held')
        frame `held' {
            quietly drop if missing(`time')
            quietly count
            local dated = r(N)
            quietly generate byte `has' = !missing(`variable')
            if `dated' == 0 {
                quietly set obs 1
            }
            generate byte `one' = 1
            collapse (max) `has' (firstnm) `old' = `variable' (sum) `one', by(`keys')
            quietly count if `one' > 1
            local single = r(N) == 0
            quietly save "`periods'", emptyok
        }
        frame drop `held'
        frame `work' {
            tempvar place
            quietly generate double `place' = _n
            quietly merge m:1 `keys' using "`periods'", keep(master match) ///
                generate(`tag') noreport nolabel nonotes
            quietly generate byte `fill' = `tag' == 3 & `has' == 0 & !missing(`variable') & ///
                `sure' & `plain' & `single'
            quietly replace `tag' = `tag' == 3 & (`has' == 1 | missing(`variable'))
            quietly count if `fill'
            local gaps = r(N)
            if `gaps' > 0 {
                local filled = `filled' + `gaps'
                preserve
                quietly keep if `fill'
                keep `keys' `variable' `flags'
                rename `variable' `fill'
                forvalues i = 1/`: word count `flags'' {
                    rename `: word `i' of `flags'' `fill'_`i'
                }
                quietly save "`fills'"
                restore
            }
            quietly count if `tag' & (`sure' | !missing(`variable'))
            if !`sure' {
                local unsure = `unsure' + r(N)
                quietly count if !missing(`variable')
                if r(N) > 0 & "`stamp'" != "" {
                    local changed `changed' `variable'
                }
            }
            else if r(N) + `gaps' > 0 {
                local cut = `cut' + r(N)
                quietly count if `tag' & !missing(`variable', `old') & `differs'
                local revised = `revised' + r(N)
                quietly replace `tag' = 1 if `fill'
                quietly replace `variable' = . if `tag'

                * A row goes once none of its series is new.

                if !`long' {
                    foreach other of local series {
                        quietly replace `tag' = 0 if !missing(`other')
                    }
                }
                quietly drop if `tag'
            }
            sort `place'
            drop `has' `old' `tag' `place' `one' `fill'
        }

        * A period in memory without a value of this series takes the new one: no second row.

        if `gaps' > 0 {
            tempvar row
            quietly generate double `row' = _n
            quietly merge m:1 `keys' using "`fills'", keep(master match) nogenerate noreport nolabel nonotes

            * Stata would make an integer variable a float, which loses digits.

            if inlist("`: type `variable''", "byte", "int", "long") {
                quietly recast double `variable'
            }
            quietly replace `variable' = `fill' if !missing(`fill')
            forvalues i = 1/`: word count `flags'' {
                quietly replace `: word `i' of `flags'' = `fill'_`i' if !missing(`fill')
                drop `fill'_`i'
            }
            sort `row'
            drop `row' `fill'
        }
    }
    if `altered' {
        capture frame `work': quietly count if !missing(`values')
        if _rc == 0 & r(N) + `filled' > 0 {
            local changed "`values'"
        }
    }
    sreturn clear
    sreturn local known "`known'"
    if `unsure' > 0 {
        maplestats_say error ///
            "(added, though their period is already in memory: `unsure' of the new values. The data in memory changed since maplestats loaded them, so they may hold another series. Look for repeated periods with {help duplicates})" ///
            "(ajoutées, même si leur période est déjà en mémoire : `unsure' des nouvelles valeurs. Les données en mémoire ont changé depuis que maplestats les a chargées, et peuvent contenir une autre série. Cherchez les périodes répétées avec {help duplicates})"
    }
    else if "`changed'" != "" {
        maplestats_say error ///
            "(values or periods changed in memory since maplestats loaded them: `changed'. The new values are added as published, so they may not be comparable with the ones in memory)" ///
            "(valeurs ou périodes modifiées en mémoire depuis que maplestats les a chargées : `changed'. Les nouvelles valeurs sont ajoutées telles que publiées, et peuvent ne pas être comparables avec celles en mémoire)"
    }
    if `cut' + `filled' == 0 {
        exit
    }
    frame `work': quietly save "`rows'", replace emptyok
    if `filled' > 0 {
        maplestats_say text ///
            "(missing in memory for the same series and period, so filled in: `filled' of the new values)" ///
            "(manquantes en mémoire pour les mêmes série et période, donc remplies : `filled' des nouvelles valeurs)"
    }
    if `cut' == 0 {
        exit
    }
    maplestats_say text ///
        "(already in memory for the same series and period, so left out: `cut' of the new values)" ///
        "(déjà en mémoire pour les mêmes série et période, donc laissées de côté : `cut' des nouvelles valeurs)"
    if `revised' > 0 {
        maplestats_say error ///
            "(different from the values in memory, which stay: `revised' of those left out. After a revision, load the series again with clear to have the new ones)" ///
            "(différentes des valeurs en mémoire, qui restent : `revised' de celles laissées de côté. Après une révision, rechargez la série avec clear pour avoir les nouvelles)"
    }
end

* The dates and values of a variable, whatever the order of the rows, in s(signature): "" when
* it has no values. The last name is the variable.

program define maplestats_signature, sclass
    sreturn clear
    local variable : word `: word count `0'' of `0'
    tempname held
    quietly frame put `0', into(`held')
    frame `held' {
        quietly drop if missing(`variable')
        if _N > 0 {
            capture quietly recast double `0'
            sort `0'
            quietly _datasignature, nonames
            sreturn local signature "`r(datasignature)'"
        }
    }
    frame drop `held'
end

* Marks the values of each series that maplestats loaded, for a later append to know them.

program define maplestats_stamp
    gettoken time variables : 0
    capture confirm variable `time', exact
    if _rc {
        exit
    }
    foreach variable of local variables {
        capture confirm numeric variable `variable', exact
        if _rc == 0 & !inlist("`variable'", "`time'", "vector_id") & ///
            `"`: char `variable'[maplestats_series]'`: char `variable'[maplestats_basis]'`: char `variable'[maplestats_rows]'"' != "" {
            maplestats_signature `time' `variable'
            char `variable'[maplestats_held] `s(signature)'
        }
    }
end

* After append: rows that are twice in the data, or dates that now repeat.

program define maplestats_repeated
    args before time new
    tempvar added place same
    quietly generate byte `added' = _n > `before'
    quietly generate double `place' = _n

    * by does not take long text (strL): those rows are not compared.

    capture bysort `new' (`added'): generate byte `same' = `added' & !`added'[1]
    if _rc == 0 {
        quietly count if `same'
        if r(N) > 0 {
            maplestats_say error ///
                "(the same as rows already in memory: `r(N)' of the new rows; {help duplicates:duplicates drop} removes the repeated rows)" ///
                "(identiques à des lignes déjà en mémoire : `r(N)' des nouvelles lignes ; {help duplicates:duplicates drop} retire les lignes répétées)"
        }
    }
    sort `place'
    if "`time'" != "" & "`time'" == "`: char _dta[_TStvar]'" {
        capture isid `: char _dta[_TSpanel]' `time', missok
        if _rc == 459 {
            maplestats_say text ///
                "(note: some dates are now on several rows, so {help tsset} does not take the data as they are; merge puts a series beside the others)" ///
                "(note : des dates sont maintenant sur plusieurs lignes, et {help tsset} n'accepte plus les données telles quelles ; merge met une série à côté des autres)"
        }
    }
    sort `place'
    drop `added' `place'
    capture drop `same'
end

program define maplestats_both
    if "$MAPLESTATS__FR" == "1" {
        display _asis as error `"  en mémoire : `macval(1)'"'
        display _asis as error `"  nouvelles :  `macval(2)'"'
    }
    else {
        display _asis as error `"  in memory: `macval(1)'"'
        display _asis as error `"  new rows:  `macval(2)'"'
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
        maplestats_say text ///
            `"(note: all is for maplestats get; here from() and last() choose the periods)"' ///
            `"(note : all sert à maplestats get ; ici, from() et last() choisissent les périodes)"'
    }
    if "`allvars'" != "" {
        maplestats_say text ///
            `"(note: allvars needs long, with maplestats table or vector)"' ///
            `"(note : allvars demande long, avec maplestats table ou vector)"'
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
                maplestats_say error ///
                    `"`name' is not a range of names such as rate1-rate3"' ///
                    `"`name' n'est pas une suite de noms comme rate1-rate3"'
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
        maplestats_say error ///
            `"`twice' is given twice; each series needs a name of its own"' ///
            `"`twice' est donné deux fois ; chaque série doit avoir son nom"'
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
            maplestats_say error ///
                `"type a name, an equals sign and a series: rate=v2062815"' ///
                `"tapez un nom, un signe égal et une série : rate=v2062815"'
            exit 198
        }
        if "`name'" != "." & `: list name in names' {
            maplestats_say error ///
                `"the name `name' is given twice"' ///
                `"le nom `name' est donné deux fois"'
            exit 198
        }
        maplestats_not_table `"`item'"'
        local ids `ids' `item'
        local names `names' `name'
    }
    if "`given'" != "" {
        if `any' {
            maplestats_say error ///
                "name the series once: with rate=series, or with names()" ///
                "nommez les séries une seule fois : avec rate=série, ou avec names()"
            exit 198
        }
        if `: word count `given'' != `: word count `ids'' {
            maplestats_say error ///
                "option names(): type one name for each series (names: `: word count `given''; series: `: word count `ids'')" ///
                "option names() : tapez un nom par série (noms : `: word count `given'' ; séries : `: word count `ids'')"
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

* A table number where a series or a tool goes. Without hyphens it may be a vector.

program define maplestats_not_table
    args typed tool
    if ustrregexm(`"`typed'"', "^[0-9]{2}-[0-9]{2}-[0-9]{4}(-[0-9]{2})?$") ///
        | ("`tool'" != "" & ustrregexm(`"`typed'"', "^[0-9]{8}([0-9]{2})?$")) {
        maplestats_say error ///
            "`typed' is a table: type {stata maplestats table `typed'}" ///
            "`typed' est un tableau : tapez {stata maplestats table `typed', lang(fr)}"
        exit 198
    }
end

* The first day of from() and the last day of to(), as the server reads them.

program define maplestats_period, sclass
    syntax [, last(string) from(string) to(string) date(string) year(string) month(string) qtr(string)]

    sreturn clear

    * date() is one period. year() with month() or qtr() is a range, of which Java keeps the
    * periods named.

    if "`date'" != "" {
        if "`last'`from'`to'`year'`month'`qtr'" != "" | strtrim("`date'") == "." {
            maplestats_say error ///
                "option date(): type one period, such as 2020m1, without last(), from(), to(), year(), month() or qtr()" ///
                "option date() : tapez une période, comme 2020m1, sans last(), from(), to(), year(), month() ni qtr()"
            exit 198
        }
        local from "`date'"
        local to "`date'"
    }
    if "`year'`month'`qtr'" != "" {
        if "`last'`from'`to'" != "" {
            maplestats_say error ///
                "choose year(), with month() or qtr(), or from() and to(), or last()" ///
                "choisissez year(), avec month() ou qtr(), ou from() et to(), ou last()"
            exit 198
        }
        if "`year'" == "" {
            maplestats_say error "month() and qtr() need year(): year(2020/2024) month(11)" ///
                "month() et qtr() demandent year() : year(2020/2024) month(11)"
            exit 198
        }
        if "`month'" != "" & "`qtr'" != "" {
            maplestats_say error ///
                "choose month() or qtr(), not both: year(2020/2024) month(11)" ///
                "choisissez month() ou qtr(), pas les deux : year(2020/2024) month(11)"
            exit 198
        }
        local typed_options
        foreach option in year month qtr {
            if "``option''" != "" {
                local low = cond("`option'" == "year", 1800, 1)
                local high = cond("`option'" == "year", 2199, cond("`option'" == "month", 12, 4))
                capture numlist "``option''", integer range(>=`low' <=`high') sort
                if _rc {
                    maplestats_say error ///
                        "option `option'(): type whole numbers from `low' to `high', such as `=cond("`option'" == "year", "2020/2024", "1/3")'" ///
                        "option `option'() : tapez des nombres entiers de `low' à `high', comme `=cond("`option'" == "year", "2020/2024", "1/3")'"
                    exit 198
                }
                local typed_options `typed_options' `option'(`=strtrim("``option''")')
                local `option' `r(numlist)'
            }
        }
        local from : word 1 of `year'
        local to : word `: word count `year'' of `year'
        local which = cond("`month'" != "", "month", cond("`qtr'" != "", "qtr", ""))
        foreach quarter of local qtr {
            local month `month' `=3 * `quarter' - 2' `=3 * `quarter' - 1' `=3 * `quarter''
        }
        if "`which'" != "" | `: list sizeof year' <= `to' - `from' {
            local keep "`year'|`month'|`which'|`typed_options'"
        }
    }
    if "`last'" != "" & "`from'`to'" != "" {
        maplestats_say error ///
            `"choose last() or from() and to()"' ///
            `"choisissez last(), ou from() et to()"'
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
            maplestats_say error ///
                "option `=cond("`date'" == "", "`side'", "date")'(): `text' is not a year, quarter, month or day; type 2020, 2020q1, 2020m1 or 2020-01-31" ///
                "option `=cond("`date'" == "", "`side'", "date")'() : `text' n'est pas une année, un trimestre, un mois ni un jour ; tapez 2020, 2020q1, 2020m1 ou 2020-01-31"
            exit 198
        }
        if ustrregexm("`text'", "^[0-9]{4}$") & `day' < td(01jan1800) {
            maplestats_say error ///
                "option `side'(): `text' is read as a year; a Stata date goes in as text, such as 2020m1 or 2020-01-31, and from(.) loads every period" ///
                "option `side'() : `text' est lu comme une année ; une date Stata se tape en texte, comme 2020m1 ou 2020-01-31, et from(.) charge toutes les périodes"
            exit 198
        }
        local `side'_day = `day'
        sreturn local `side' = string(`day', "%tdCCYY-NN-DD")
    }
    if `from_day' > `to_day' {
        maplestats_say error ///
            `"from() is after to()"' ///
            `"from() est après to()"'
        exit 198
    }
    if "`open'" != "" {
        sreturn local typed "from `s(from)'"
    }
    sreturn local keep `"`keep'"'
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
            maplestats_say text ///
                "(no variable `name': `: word `i' of `ids'' brought no values)" ///
                "(pas de variable `name' : `: word `i' of `ids'' n'a apporté aucune valeur)"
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
            maplestats_say text ///
                "(note: the new rows' date is in `time'. To put it in a variable you have, name that one with timevar(): `same')" ///
                "(note : la date des nouvelles lignes est dans `time'. Pour la mettre dans une de vos variables, nommez-la avec timevar() : `same')"
            exit
        }

        * Months under quarters would leave two date variables, each half empty.

        quietly ds, has(format %*t* %*d*)
        foreach name in `r(varlist)' `: char _dta[_TStvar]' date day week month quarter year {
            maplestats_unit `name' has
            if "`has'" != "" {
                maplestats_say error ///
                    "option append: the data in memory are dated by `name' (`has'), and the new rows count other periods (`unit'); load both with the same frequency, for example with frequency(monthly), or type timevar(`time') to keep both dates" ///
                    "option append : les données en mémoire sont datées par `name' (`has'), et les nouvelles lignes comptent d'autres périodes (`unit') ; chargez les deux à la même fréquence, par exemple avec frequency(monthly), ou tapez timevar(`time') pour garder les deux dates"
                exit 111
            }
        }
        exit
    }
    if "`same'" != "" {
        maplestats_say error ///
            "option merge: say which variable dates your data, for example timevar(`: word 1 of `same'')" ///
            "option merge : dites quelle variable date vos données, par exemple timevar(`: word 1 of `same'')"
        exit 111
    }
    local coarser monthly
    foreach name in `: char _dta[_TStvar]' date day week month quarter year {
        maplestats_unit `name' has
        if inlist("`has'", "%tq", "%ty") {
            local coarser = cond("`has'" == "%tq", "quarterly", "annual")
        }
    }
    maplestats_say error ///
        "option merge: the data in memory have no date variable that counts the same periods (`unit'); load both with the same frequency, for example with frequency(`coarser')" ///
        "option merge : aucune variable de date en mémoire ne compte les mêmes périodes (`unit') ; chargez les deux à la même fréquence, par exemple avec frequency(`coarser')"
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
        maplestats_say error ///
            `"option merge: the rows have no date variable; type merge(type varlist)"' ///
            `"option merge : les lignes n'ont pas de variable de date ; tapez merge(type varlist)"'
        exit 198
    }
    capture isid `time' `keys'
    if _rc {
        maplestats_say error ///
            "option merge: several of the new rows share a date; add wide, or type merge(type varlist)" ///
            "option merge : plusieurs nouvelles lignes ont la même date ; ajoutez wide, ou tapez merge(type varlist)"
        exit 459
    }
end

* A panel is matched on its members too, by the names the table gives them.

program define maplestats_has_keys
    foreach key in `0' {
        capture confirm string variable `key', exact
        if _rc {
            maplestats_say error ///
                "option merge: with long, the data in memory need a text variable `key' with the names the table uses; rename yours, or make it with decode" ///
                "option merge : avec long, les données en mémoire doivent avoir une variable texte `key' avec les noms du tableau ; renommez la vôtre, ou créez-la avec decode"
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
            local message = cond("$MAPLESTATS__FR" == "1", "aucune nouvelle ligne pour", "no new rows for")
            local colon = cond("$MAPLESTATS__FR" == "1", " :", ":")
            display as error `"(`message' `key'`colon' `macval(lacking)')"'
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
        local old = cond("`old'" == "", cond("$MAPLESTATS__FR" == "1", "pas une date", "not a date"), "`old'")
        local fix = cond("$MAPLESTATS__FR" == "1", ///
            "chargez les deux à la même fréquence, par exemple avec frequency(monthly)", ///
            "load both with the same frequency, for example with frequency(monthly)")
        if "`same'" != "" {
            local fix = cond("$MAPLESTATS__FR" == "1", ///
                "nommez la variable à utiliser avec timevar() : `same'", ///
                "name the variable to use with timevar(): `same'")
        }
        maplestats_say error ///
            "variable `time' is `old' in the data in memory and `new' in the new rows; `fix'" ///
            "la variable `time' est `old' dans les données en mémoire et `new' dans les nouvelles lignes ; `fix'"
        exit 198
    }

    * A daily value is not a month's.

    if "`append'" == "" & "`new'" == "%td" {
        quietly count if !missing(`time')
        local dated = r(N)
        quietly count if day(`time') == 1
        if r(N) == `dated' & `dated' > 1 {
            maplestats_say text ///
                "(note: every `time' in memory is the first day of a month, and gets that day's value. For monthly values, make a monthly variable with mofd() and add frequency(monthly))" ///
                "(note : chaque `time' en mémoire est le premier jour d'un mois, et reçoit la valeur de ce jour. Pour des valeurs mensuelles, créez une variable mensuelle avec mofd() et ajoutez frequency(monthly))"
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
        maplestats_say error ///
            "option merge: `shared' is already in memory, and merge keeps its values; name the new series, as in rate=FXUSDCAD" ///
            "option merge : `shared' est déjà en mémoire, et merge garde ses valeurs ; nommez la nouvelle série, comme rate=FXUSDCAD"
        exit 110
    }
    maplestats_say text ///
        "(note: in both datasets, and merge keeps the ones in memory: `shared'. Name the new ones, as in rate=FXUSDCAD)" ///
        "(note : présentes dans les deux fichiers, et merge garde celles en mémoire : `shared'. Nommez les nouvelles, comme rate=FXUSDCAD)"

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
        maplestats_say error ///
            `"option timevar(): the rows have no date variable"' ///
            `"option timevar() : les lignes n'ont pas de variable de date"'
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
        maplestats_say error ///
            `"option tsset: the rows have no date variable"' ///
            `"option tsset : les lignes n'ont pas de variable de date"'
        exit 198
    }

    * Fiscal years such as 2025-26 stay text, which tsset does not take.

    capture confirm string variable `time'
    if !_rc {
        local first = `time'[1]
        maplestats_say error ///
            `"option tsset: `time' is text, such as `first' (a fiscal year, for instance), which tsset does not take; load the rows without tsset, then make a number of it, such as generate year = real(substr(`time', 1, 4))"' ///
            `"option tsset : `time' est du texte, comme `first' (un exercice financier, par exemple), que tsset n'accepte pas ; chargez les lignes sans tsset, puis faites-en un nombre, par exemple generate annee = real(substr(`time', 1, 4))"'
        exit 109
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
        maplestats_say error ///
            "several rows share a date: load them without tsset, then tsset with the variable that tells them apart" ///
            "plusieurs lignes ont la même date : chargez-les sans tsset, puis faites tsset avec la variable qui les distingue"
    }
    exit _rc
end

* Values in the dollars of one period, by the monthly Consumer Price Index, all items.

program define maplestats_deflate, rclass
    syntax varlist(numeric) [if] [in], base(string) [GENerate(string) geography(string asis) ///
        by(varname string) TIMEvar(varname numeric) cache(passthru) lang(passthru)]

    if `"`geography'"' != "" & "`by'" != "" {
        maplestats_say error ///
            `"choose geography() or by()"' ///
            `"choisissez geography() ou by()"'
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
        maplestats_say error ///
            `"option generate(): type one name for each variable"' ///
            `"option generate() : tapez un nom pour chaque variable"'
        exit 198
    }

    * The base is a year, a half-year, a quarter or a month.

    if strtrim("`base'") == "." {
        maplestats_say error "option base(): type a year, a half-year, a quarter or a month, such as 2020, 2020h1 or 2020m1" ///
            "option base() : tapez une année, un semestre, un trimestre ou un mois, comme 2020, 2020h1 ou 2020m1"
        exit 198
    }
    * Its own message: the user typed base(), not from().

    local half = ustrregexm(strlower(strtrim("`base'")), "^([0-9]{4})[ -]?[hs]([12])$")
    if `half' {
        local half_year = ustrregexs(1)
        local half_end = 6 * real(ustrregexs(2))
        local base "`half_year'h`=`half_end' / 6'"
        capture maplestats_period, from(`half_year'm`=`half_end' - 5') to(`half_year'm`half_end')
    }
    else {
        capture maplestats_period, from(`base') to(`base')
    }
    if _rc {
        maplestats_say error "option base(): type a year, a half-year, a quarter or a month, such as 2020, 2020h1 or 2020m1" ///
            "option base() : tapez une année, un semestre, un trimestre ou un mois, comme 2020, 2020h1 ou 2020m1"
        exit 198
    }
    local base_first = daily("`s(from)'", "YMD")
    local base_last = daily("`s(to)'", "YMD")
    if `base_first' == `base_last' {
        maplestats_say error "option base(): type a year, a half-year, a quarter or a month, such as 2020, 2020h1 or 2020m1" ///
            "option base() : tapez une année, un semestre, un trimestre ou un mois, comme 2020, 2020h1 ou 2020m1"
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
        if "`time'" == "" & inlist("`unit'", "%td", "%tm", "%tq", "%th", "%ty") {
            local time "`name'"
            local letter = substr("`unit'", 3, 1)
        }
    }
    if "`time'" == "" {
        if "`timevar'`declared'" != "" {
            maplestats_say error ///
                "variable `candidates' does not count days, months, quarters or years; name one that does with timevar()" ///
                "la variable `candidates' ne compte ni des jours, ni des mois, ni des trimestres, ni des années ; nommez-en une avec timevar()"
            exit 111
        }
        maplestats_say error ///
            "the data in memory have no variable of days, months, quarters or years; name it with timevar()" ///
            "les données en mémoire n'ont pas de variable de jours, de mois, de trimestres ni d'années ; nommez-la avec timevar()"
        exit 111
    }

    * The months each value covers, and warnings on what is known not to be in current
    * dollars: the user decides what to deflate.

    javacall io.danielstats.maplestats.StataMain basis, jars(maplestats_0_6_20.jar)
    local dated = cond("`letter'" == "y", 12, cond("`letter'" == "h", 6, cond("`letter'" == "q", 3, 1)))
    local spans
    local longest 1
    foreach span of local ms_spans {
        local span = max(`span', `dated')
        local spans `spans' `span'
        local longest = max(`longest', `span')
    }
    maplestats_memory_range `time'
    if "`s(from)'" == "" {
        maplestats_say error ///
            `"variable `time' has no dates"' ///
            `"la variable `time' n'a aucune date"'
        exit 2000
    }

    * Whole periods of the longest kind, from the first date to the last.

    local first = floor(mofd(daily("`s(from)'", "YMD")) / `longest') * `longest'
    local last = (floor(mofd(daily("`s(to)'", "YMD")) / `longest') + 1) * `longest'
    local first = min(dofm(`first'), `base_first')
    local last = max(dofm(`last') - 1, `base_last')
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
        maplestats_say error ///
            "option geography(): type one place, or by() for the place of each observation" ///
            "option geography() : tapez un seul lieu, ou by() pour le lieu de chaque observation"
        exit 198
    }

    * The monthly index and the average of the base.

    tempvar month cpi_value at_base index_base known_base
    local base_months = mofd(`base_last') - mofd(`base_first') + 1
    frame `cpi' {
        javacall io.danielstats.maplestats.StataMain sources, jars(maplestats_0_6_20.jar)
        local ms_after `"`macval(ms_sources)'"'
        local read "`ms_read'"
        local french = "`ms_lang'" == "fr"
        if "`read'" == "" {
            local read = string(daily(c(current_date), "DMY"), "%tdCCYY-NN-DD")
        }

        * Only these names of ours, so that by() can have any name.

        rename (date value) (`month' `cpi_value')
        keep `month' `cpi_value' `=cond("`by'" == "", "", "`places'")'
        if !inlist("`by'", "", "`places'") {
            rename `places' `by'
        }
        quietly {
            generate double `at_base' = `cpi_value' ///
                if inrange(dofm(`month'), `base_first', `base_last')
            if "`by'" == "" {
                egen double `index_base' = mean(`at_base')
                egen `known_base' = count(`at_base')
            }
            else {
                bysort `by': egen double `index_base' = mean(`at_base')
                by `by': egen `known_base' = count(`at_base')
            }
            summarize `known_base', meanonly
            local found = r(max)
        }
    }
    if `found' < `base_months' {
        maplestats_say error ///
            `"option base(): the Consumer Price Index does not cover all of `base'"' ///
            `"option base() : l'indice des prix à la consommation ne couvre pas toute la période `base'"'
        exit 459
    }
    local where = cond("`by'" == "", "`place'", "by `by'")
    local lieu = cond("`by'" == "", "`place'", "selon `by'")
    local monthly = cond("`letter'" == "d", "mofd(`time')", cond("`letter'" == "m", "`time'", ///
        cond("`letter'" == "y", "(`time' - 1960) * 12", "`time' * `dated'")))
    local lacking
    local deflated 0
    local held 0
    local i 0
    foreach variable of local varlist {
        local new : word `++i' of `generate'
        local span : word `i' of `spans'
        local two : word `i' of `ms_two_ends'

        * The average index of each whole period of this length.

        tempname block
        tempvar period link ratio index known factor
        frame copy `cpi' `block'
        frame `block' {
            quietly {
                generate `period' = floor(`month' / `span')
                bysort `by' `period': egen double `index' = mean(`cpi_value')
                by `by' `period': egen `known' = count(`cpi_value')
                keep if `known' == `span' & `known_base' == `base_months'
                generate double `ratio' = `index_base' / `index'
                bysort `by' `period': keep if _n == 1
            }
        }
        quietly {
            generate `period' = floor(`monthly' / `span')
            frlink m:1 `by' `period', frame(`block') generate(`link')
            frget `factor' = `ratio', from(`link')
            generate double `new' = `variable' * `factor' if `touse'
        }
        if "`by'" != "" {
            quietly levelsof `by' if missing(`link') & `touse', local(without)
            local lacking : list lacking | without
        }
        drop `period' `link' `factor'
        frame drop `block'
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

        * Any other unit that ends the label stays whole, such as (Dollars, millions, diff).

        local tail
        if "`scale'" == "" & ustrregexm(`"`macval(label)'"', " \([^()]*\)$") {
            local tail = ustrregexs(0)
            local label = ustrregexrf(`"`macval(label)'"', " \([^()]*\)$", "")
        }
        local room = 80 - ustrlen(`"`macval(tail)'`suffix'"')
        local label = usubstr(`"`macval(label)'"', 1, `room')
        label variable `new' `"`macval(label)'`macval(tail)'`suffix'"'
        quietly count if !missing(`variable') & `touse'
        local known = r(N)
        if `"`macval(ms_warning`i')'"' != "" {
            display as error `"`=cond(`french', "Attention :", "Warning:")' `macval(ms_warning`i')'"'
        }
        quietly count if !missing(`new')
        local shown = cond(r(N) < `known', "error", "text")
        local deflated = `deflated' + r(N)
        local held = `held' + `known'
        local told = r(N) > 0 | `: word count `varlist'' > 1

        * The dates whose whole period has no index: with by(), its places are named below.

        local unmatched
        if r(N) < `known' & "`by'" == "" {
            quietly summarize `time' if `touse' & !missing(`variable') & missing(`new')
            local unmatched = strtrim(string(r(min), "`: format `time''"))
            if r(max) > r(min) {
                local unmatched "`unmatched' - `=strtrim(string(r(max), "`: format `time''"))'"
            }
            quietly count if !missing(`new')
        }
        if `"`macval(ms_place`i')'"' == "" | `"`geography'`by'"' != "" {
            local ms_place`i'
        }
        if `french' {
            notes `new': `variable' en dollars de `base' : multiplié par l'Indice des prix à la ///
                consommation moyen de `base' et divisé par celui de chaque période. Ensemble, ///
                `lieu', non désaisonnalisé, Statistique Canada, tableau 18-10-0004-01, ///
                consulté le `read'.
            if `two' {
                local warning "`new' : les périodes de `variable' ont deux bornes (exercice ou année scolaire) ; l'IPC utilisé est celui de l'année civile de la date."
                notes `new': `warning'
                display as error "`warning'"
            }
            if `"`macval(ms_warning`i')'"' != "" {
                notes `new': Attention : `ms_warning`i''
            }
            if `told' display as `shown' "(`new' : `variable' en dollars de `base', selon l'IPC " ///
                "d'ensemble, `lieu', d'après `time'; " r(N) " valeurs sur `known')"
            if "`unmatched'" != "" & `told' {
                display as error "(`new' est manquant là où l'IPC ne couvre pas toute la période : `unmatched')"
            }
            if `"`macval(ms_place`i')'"' != "" {
                local warning `"`variable' porte sur `macval(ms_place`i')', déflaté avec l'IPC du Canada. Pour celui de ce lieu, ajoutez geography() ou by()."'
                notes `new': `macval(warning)'
                display as text `"(`macval(warning)')"'
            }
        }
        else {
            notes `new': `variable' in `base' dollars: multiplied by the average Consumer ///
                Price Index of `base' and divided by that of each period. All-items, `where', ///
                not seasonally adjusted, Statistics Canada table 18-10-0004-01, read `read'.
            if `two' {
                local warning "`new': the periods of `variable' have two ends (a fiscal or academic year); the CPI used is that of the calendar year of the date."
                notes `new': `warning'
                display as error "`warning'"
            }
            if `"`macval(ms_warning`i')'"' != "" {
                notes `new': Warning: `ms_warning`i''
            }
            if `told' display as `shown' "(`new': `variable' in `base' dollars, by the all-items CPI, " ///
                "`where', matched on `time'; " r(N) " of `known' values)"
            if "`unmatched'" != "" & `told' {
                display as error "(`new' is missing where the CPI does not cover the whole period: `unmatched')"
            }
            if `"`macval(ms_place`i')'"' != "" {
                local warning `"`variable' is for `macval(ms_place`i')', deflated with Canada's CPI. For that place's own, add geography() or by()."'
                notes `new': `macval(warning)'
                display as text `"(`macval(warning)')"'
            }
        }
    }
    if "`by'" != "" {
        local named
        local comma
        foreach name of local lacking {
            local named `"`macval(named)'`comma'`macval(name)'"'
            local comma ", "
        }
        if `"`macval(named)'"' != "" {
            local what = cond(`french', "certaines périodes sans indice pour", ///
                "some periods without an index for")
            local colon = cond(`french', " :", ":")
            display as error `"(`what' `by'`colon' `macval(named)')"'
        }
    }

    * No new variable without a single value.

    if `deflated' == 0 {
        drop `generate'
        if `held' == 0 {
            maplestats_say error "`varlist': no values to deflate" "`varlist' : aucune valeur à déflater"
            exit 2000
        }
        local dates = cond("`unmatched'" == "", "", " (`unmatched')")
        maplestats_say error ///
            "the Consumer Price Index does not cover the whole period of any value of `varlist'`dates'" ///
            "l'indice des prix à la consommation ne couvre la période entière d'aucune valeur de `varlist'`dates'"
        exit 459
    }

    foreach new of local generate {
        char `new'[maplestats_basis] 0|real|0|0|
    }

    * maplestats code says that its script does not make these.

    char _dta[maplestats_deflated] `: char _dta[maplestats_deflated]' `generate'
    javacall io.danielstats.maplestats.StataMain sources, jars(maplestats_0_6_20.jar)
    local ms_before `"`macval(ms_sources)'"'
    javacall io.danielstats.maplestats.StataMain join, jars(maplestats_0_6_20.jar)

    return local geography `"`macval(where)'"'
    return local base "`base'"
    return local timevar "`time'"
    return local varlist "`generate'"
end

program define maplestats_plan, rclass
    syntax anything(name=query id="question" everything) [, lang(string)]

    javacall io.danielstats.maplestats.StataMain plan, jars(maplestats_0_6_20.jar)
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
        maplestats_say error ///
            "type the tool's name before its options, or no options for a script that fetches the data in memory" ///
            "tapez le nom de l'outil avant ses options, ou aucune option pour un script qui obtient les données en mémoire"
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
        maplestats_say error ///
            `"option script(): name one language"' ///
            `"option script() : nommez un seul langage"'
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

    * A public use microdata file comes from its publisher, by this command itself.

    if "`tool'" == "" & `"`: char _dta[maplestats_tool]'"' == "pumf" {
        maplestats_say error ///
            "the command in the dataset's notes loads these data again; there is no script of them in another language" ///
            "la commande dans les notes des données les charge de nouveau ; il n'y en a pas de script dans un autre langage"
        notes _dta
        exit 198
    }

    javacall io.danielstats.maplestats.StataMain code, jars(maplestats_0_6_20.jar)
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

    javacall io.danielstats.maplestats.StataMain cite, jars(maplestats_0_6_20.jar)
    return local filename `"`filename'"'
    return scalar N = `ms_n'
end

program define maplestats_raw, rclass
    syntax anything(name=tool id="tool name") [, saving(string asis) replace *]

    maplestats_filename, saving(`saving') `replace' suffix(json)
    local filename `"`s(filename)'"'

    javacall io.danielstats.maplestats.StataMain raw, jars(maplestats_0_6_20.jar)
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
        maplestats_say error ///
            `"option saving(): `suboption' not allowed"' ///
            `"option saving() : `suboption' non permis"'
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
