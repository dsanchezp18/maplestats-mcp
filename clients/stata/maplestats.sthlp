{smcl}
{* *! maplestats 0.6.20}{...}
{vieweralsosee "[D] import" "help import"}{...}
{vieweralsosee "[D] notes" "help notes"}{...}
{viewerjumpto "Quick start" "maplestats##quick"}{...}
{viewerjumpto "Syntax" "maplestats##syntax"}{...}
{viewerjumpto "Description" "maplestats##description"}{...}
{vieweralsosee "" "--"}{...}
{vieweralsosee "Aide en français" "help maplestats_fr"}{...}
{viewerjumpto "Options" "maplestats##options"}{...}
{viewerjumpto "Microdata: maplestats pumf" "maplestats##pumf"}{...}
{viewerjumpto "Remarks" "maplestats##remarks"}{...}
{viewerjumpto "Examples" "maplestats##examples"}{...}
{viewerjumpto "Stored results" "maplestats##results"}{...}
{title:Title}

{phang}
{bf:maplestats} {hline 2} Canadian open data with their citation


{marker quick}{...}
{title:Quick start}

{pstd}Look for data by what they are{p_end}
{phang}{stata `"maplestats find unemployment rate"':. maplestats find unemployment rate}{p_end}

{pstd}See what table 14-10-0287 is made of{p_end}
{phang}{stata `"maplestats table 14-10-0287"':. maplestats table 14-10-0287}{p_end}

{pstd}Load a series of it by the names of its members{p_end}
{phang}{cmd:. maplestats table 14-10-0287, geography(Alberta) labour(Unemployment rate) data(Seasonally adjusted) from(2020m1) clear}{p_end}

{pstd}Add the monthly average exchange rate beside it{p_end}
{phang}{cmd:. maplestats boc usd=FXUSDCAD, from(2020m1) frequency(monthly) merge}{p_end}

{pstd}Cite both{p_end}
{phang}{cmd:. maplestats cite}{p_end}

{pstd}Or take a whole table from Statistics Canada, and load only the rows you want{p_end}
{phang}{cmd:. maplestats download 18-10-0004, geography(Alberta) products(All-items) latest(24) clear}{p_end}


{marker syntax}{...}
{title:Syntax}

{pstd}{bf:Find data}

{pstd}Look for Statistics Canada tables and Bank of Canada series

{p 8 16 2}
{cmd:maplestats find} {it:words} [{cmd:,} {cmd:lang(en}|{cmd:fr)}]

{pstd}Show the dimensions of a Statistics Canada table, or every member of one

{p 8 16 2}
{cmd:maplestats table} {it:number} [{cmd:,} {cmd:members(}{it:dimension} [{it:words}]{cmd:)}]

{pstd}{bf:Load time series}

{pstd}From a Statistics Canada table, by the names of its members

{p 8 16 2}
{cmd:maplestats table} {it:number}{cmd:,} {it:dimension}{cmd:(}{it:member}{cmd:)} [...]
[{cmd:names(}{it:newvarlist}{cmd:)} {it:series_options} {it:get_options}]

{pstd}Statistics Canada vectors or Bank of Canada series, by their codes

{p 8 16 2}
{cmd:maplestats vector} [{it:newvar}{cmd:=}]{it:vector} [[{it:newvar}{cmd:=}]{it:vector} ...]
[{cmd:,} {it:series_options} {it:get_options} {it:tool_options}]

{p 8 16 2}
{cmd:maplestats boc} [{it:newvar}{cmd:=}]{it:series} [[{it:newvar}{cmd:=}]{it:series} ...]
[{cmd:,} {it:series_options} {it:get_options} {it:tool_options}]

{pstd}Either kind of series, by its code; the command tells vectors from Bank names

{p 8 16 2}
{cmd:maplestats series} [{it:newvar}{cmd:=}]{it:vector_or_series} [...]
[{cmd:,} {it:series_options} {it:get_options} {it:tool_options}]

{pstd}{bf:Load a whole table or a whole result}

{p 8 16 2}
{cmd:maplestats table} {it:number}{cmd:, clear}

{p 8 16 2}
{cmd:maplestats download} {it:table_number} [{cmd:using} {it:file.zip}]
[{cmd:,} {it:dimension}{cmd:(}{it:members}{cmd:)} [...] {opt latest(#)} {opt from(date)} {opt to(date)}
{opt date(date)} {opt year(numlist)} {opt month(numlist)} {opt qtr(numlist)}
{opt keep(names)} {opt allvars} {opt tsset} {opt clear} {cmd:frame(}{it:name}[{cmd:, replace}]{cmd:)}
{cmd:cache(}{it:folder}[{cmd:, replace}]{cmd:)} {opt refresh} {cmd:lang(en}|{cmd:fr)}]

{p 8 16 2}
{cmd:maplestats download} {it:tool} [{cmd:,} {opt clear} {opt append} {opt merge}[{cmd:(}{it:...}{cmd:)}] {cmd:frame(}{it:name}[{cmd:, replace}]{cmd:)}
{cmd:cache(}{it:folder}[{cmd:, replace}]{cmd:)} {opt refresh} {it:tool_options}]

{pstd}{bf:Load public use microdata files}

{pstd}List the surveys, look for one, show its releases, or show its variables without loading it

{p 8 16 2}
{cmd:maplestats pumf} [{cmd:search} {it:words} | {cmd:list} {it:survey} | {cmd:describe} {it:survey}]

{pstd}Load the records of a survey, labelled; without a date, the latest release

{p 8 16 2}
{cmd:maplestats pumf} {it:survey} [{it:if}] [{cmd:using} {it:file}]
[{cmd:,} {opt year(numlist)} {opt month(numlist)} {opt date(date)} {opt from(date)} {opt to(date)}
{opt latest(#)} {opt file(name)} {opt keep(names)} {opt repweights} {opt svyset} {opt nolabel} {opt clear}
{cmd:frame(}{it:name}[{cmd:, replace}]{cmd:)} {cmd:cache(}{it:folder}[{cmd:, replace}]{cmd:)} {opt refresh}
{cmd:lang(en}|{cmd:fr)}]

{pstd}{bf:Load from any other source}

{pstd}Find a tool, show its options, and load its rows

{p 8 16 2}
{cmd:maplestats search} {it:what you need} [{cmd:,} {cmd:lang(en}|{cmd:fr)}]

{p 8 16 2}
{cmd:maplestats describe} {it:tool} [{cmd:,} {cmd:lang(en}|{cmd:fr)}]

{p 8 16 2}
{cmd:maplestats get} {it:tool} [{cmd:,} {it:get_options} {it:tool_options}]

{pstd}List the tools for a question that spans sources

{p 8 16 2}
{cmd:maplestats plan} {cmd:"}{it:question}{cmd:"} [{cmd:,} {cmd:lang(en}|{cmd:fr)}]

{pstd}{bf:Constant dollars}

{pstd}Take inflation out of variables in memory

{p 8 16 2}
{cmd:maplestats deflate} {it:varlist} {ifin}{cmd:,} {opt base(date)}
[{opt gen:erate(newvarlist)} {opt geography(name)} {opt by(varname)}
{opt timevar(varname)} {opt cache(folder)} {cmd:lang(en}|{cmd:fr)}]

{pstd}{bf:Cite and reproduce}

{pstd}Cite the sources of the data in memory

{p 8 16 2}
{cmd:maplestats cite} [{cmd:,} {opt bibtex}
{cmd:saving(}{it:filename}[{cmd:, replace}]{cmd:)} {cmd:lang(en}|{cmd:fr)}]

{pstd}Get a script that fetches the same data from the publisher

{p 8 16 2}
{cmd:maplestats code} [{it:tool}] [{cmd:,} {opt script(name)}
{cmd:saving(}{it:filename}[{cmd:, replace}]{cmd:)} {it:tool_options}]

{pstd}Get a tool's whole result as JSON

{p 8 16 2}
{cmd:maplestats raw} {it:tool} [{cmd:,}
{cmd:saving(}{it:filename}[{cmd:, replace}]{cmd:)} {it:tool_options}]

{synoptset 28 tabbed}{...}
{synopthdr:series_options}
{synoptline}
{synopt:{opt latest(#)}}the latest {it:#} periods; {opt last(#)} is the same{p_end}
{synopt:{opt from(date)}}the first period: {cmd:2020}, {cmd:2020q1}, {cmd:2020m1} or {cmd:2020-01-31}{p_end}
{synopt:{opt to(date)}}the last period; the latest when left out{p_end}
{synopt:{opt date(date)}}one period, as {opt from()} and {opt to()} with the same date{p_end}
{synopt:{opt year(numlist)}}whole years: {cmd:2024}, {cmd:2020/2024} or {cmd:2019 2024}{p_end}
{synopt:{opt month(numlist)}}with {opt year()}, only these months: {cmd:11} or {cmd:1/6}{p_end}
{synopt:{opt qtr(numlist)}}with {opt year()}, only these quarters, 1 to 4{p_end}
{synopt:{opt freq:uency(name)}}{cmd:monthly}, {cmd:quarterly} or {cmd:annual}, or {cmd:m}, {cmd:q}, {cmd:a}{p_end}
{synopt:{opt long}}one row per series and period ({cmd:table} and {cmd:vector}){p_end}
{synoptline}

{synopthdr:get_options}
{synoptline}
{syntab:Where the rows go (choose one)}
{synopt:{opt clear}}replace the data in memory{p_end}
{synopt:{opt append}}add the rows to the data in memory{p_end}
{synopt:{opt merge}}add them to the observations in memory, by date{p_end}
{synopt:{cmd:merge(}{it:type vars}[{cmd:,} {it:opts}]{cmd:)}}merge them as {helpb merge} does{p_end}
{synopt:{cmd:frame(}{it:name}[{cmd:, replace}]{cmd:)}}put them in another frame{p_end}

{syntab:Which rows}
{synopt:{opt all}}every row that matches, when the tool returned only some ({cmd:get} only){p_end}

{syntab:How they look}
{synopt:{opt wide}}one variable per series, one observation per period; {cmd:vector} and {cmd:boc} do this{p_end}
{synopt:{opt tsset}}declare the time variable, and the panel when there are several series; {cmd:vector} and {cmd:boc} do this{p_end}
{synopt:{opt timevar(name)}}name the time variable{p_end}
{synopt:{opt allvars}}keep every field, not only the main ones; with {cmd:vector}, add {opt long}{p_end}
{synopt:{opt rawdates}}keep dates as text{p_end}

{syntab:Running again}
{synopt:{cmd:cache(}{it:folder}[{cmd:, replace}]{cmd:)}}keep the result in a file and reuse it{p_end}
{synoptline}


{marker description}{...}
{title:Description}

{pstd}
{cmd:maplestats} loads Canadian open data into Stata with its citation attached.
The data come from Statistics Canada, the Bank of Canada, CMHC, provincial
agencies and city portals.

{marker server}{...}
{pstd}
{bf:Which commands need the MapleStats server.} Statistics Canada, Bank of Canada and CMHC
housing data come straight from the publisher, so these work when the server is down:
{cmd:table}, {cmd:download} with a table number, {cmd:vector}, {cmd:boc}, {cmd:series},
{opt merge}, {cmd:deflate} and {cmd:cite}, and {cmd:get}, {cmd:download}, {cmd:describe} and {cmd:raw}
with the tools that {cmd:table}, {cmd:vector} and {cmd:boc} use, and with {cmd:cmhc_get_table_data},
{cmd:cmhc_get_table_options}, {cmd:cmhc_list_categories},
{cmd:cmhc_list_provinces}, {cmd:cmhc_list_metropolitan_areas} or {cmd:cmhc_get_methodology}.
These need the public MapleStats server ({browse "https://maplestats.danielstats.io/"}):
{cmd:find}, {cmd:search}, {cmd:plan}, {cmd:code}, and {cmd:get}, {cmd:download}, {cmd:describe} and
{cmd:raw} with any other tool, including those of CMHC's Excel files ({cmd:cmhc_dt_} tools)
and of every other source.

{pstd}
For Statistics Canada and the Bank of Canada, {cmd:maplestats find} looks for data by
name, {cmd:maplestats table} loads series from a table by the names of its members, and
{cmd:maplestats vector} and {cmd:maplestats boc} load series by their codes.

{pstd}
Every other source is read by one or more {it:tools}, and each tool has its own options.
Find a tool with {cmd:maplestats search}, see its options with
{cmd:maplestats describe}, and load its rows with {cmd:maplestats get}.

{pstd}
{cmd:maplestats} needs Stata 17 or newer and an internet connection. It was tested on
Stata 18 for Windows. It uses the
Java that comes with Stata, so there is nothing else to install.


{marker download}{...}
{title:maplestats download}

{pstd}
With a table number, {cmd:download} gets the file that Statistics Canada publishes for the whole
table, keeps it in a folder, and reads only the rows and variables you ask for into Stata. The file
is read one row at a time, so the rows left out take no memory; a table of millions of rows can be
filtered on a laptop. The folder is {cmd:cache()}, else {cmd:MAPLESTATS_CACHE}, else
{cmd:maplestats_tables} in your PERSONAL ado folder. The file is used again until you add
{opt refresh} (or {cmd:cache(}{it:folder}{cmd:, replace)}); the command says its date.

{pstd}
Choose members with the same options as {cmd:maplestats table}, such as
{cmd:geography("Alberta" "Ontario")}. A dimension you do not name keeps {it:every} member (unlike
{cmd:table}, which takes the total). {opt latest(#)} keeps the latest # periods among the rows chosen.
The variables are {cmd:date}, one per dimension, {cmd:vector_id}, {cmd:value}, {cmd:unit}, {cmd:scale}
and {cmd:status}; {opt allvars} adds the other columns of the file, and {opt keep(names)} keeps only those named, which saves memory. {cmd:download} with a table number takes {opt clear} or
{opt frame()}, not {opt append} or {opt merge}: {cmd:maplestats table} takes those. Values are as published: {cmd:scale} says if they are in thousands,
and so on. {cmd:status} holds the quality flags ({cmd:E} use with caution, {cmd:F} too unreliable,
{cmd:x} confidential, {cmd:..} not available). {opt tsset} declares the panel; it needs dates, so it
stops on a table whose periods stay text, such as fiscal years.

{pstd}
Statistics Canada answers some networks with a captcha, a check that only a person in a browser can
pass. The command does not get around it: it says so and prints the file's address. Download the
file in your browser, then type {cmd:maplestats download} {it:number} {cmd:using} {it:file.zip}.
Put {it:file.zip} in quotes if its path has blanks.

{pstd}
With a tool's name instead, such as {cmd:cmhc_get_table_data} or {cmd:ckan_read_resource},
{cmd:download} is {cmd:maplestats get} with {opt all} and {opt cache()}: it reads every page the tool
gives (at most 60 calls, so a very large file is not complete, and the command says how many rows are
missing) and keeps them, so the next run does not fetch them again.


{marker pumf}{...}
{title:maplestats pumf}

{pstd}
{cmd:maplestats pumf} loads a survey's public use microdata file from Statistics Canada, or from its
deposit in Borealis: one observation per person, household or trip, with the variable and value
labels of the file's own codebook. {cmd:maplestats pumf} alone lists the surveys by short name:
{cmd:lfs} is the Labour Force Survey, {cmd:cis} the Canadian Income Survey, {cmd:census} the census.
It also names surveys that it cannot load yet.

{pstd}
Without a date the latest release loads, and the command that loads that same release later is
printed. {opt year(2019/2022)} loads several releases, one below the other, with their {cmd:date};
with the monthly {cmd:lfs}, {cmd:year(2020/2024) month(3 9)} loads each March and September.
{opt latest(#)} loads the last #. The weights are not rescaled: each release adds up to its whole
population. The command says which codes have other labels in another release, and which variables
some releases lack.

{pstd}
{opt keep(names)} loads only those variables, and may hold {cmd:*} and {cmd:?}; the main weight, the
identifiers and the survey date always load. {opt file(name)} chooses another file of the survey, such
as {cmd:file(hierarchical)} of the census. {opt repweights} loads the replicate weights too.
{opt svyset} declares the weight, and with {opt repweights} the replicate weights of a survey whose
guide maplestats has checked; otherwise it says that standard errors leave out the design.
{opt nolabel} leaves out value labels.

{pstd}
Codes for no answer, such as 99.6 for valid skip, load as the numbers they are: the command names the
amounts that hold them and shows the {helpb mvdecode} that makes them missing.

{pstd}
The files are kept in {cmd:maplestats_tables} of your PERSONAL folder, or in {opt cache(folder)};
{opt refresh} downloads them again. Some are large: {opt keep()} makes the 2021 census much faster. If
the publisher answers with a captcha, download the file in your browser and type
{cmd:maplestats pumf} {it:survey} {cmd:using} {it:file}{cmd:, year(}{it:year}{cmd:)}.


{marker options}{...}
{title:Options}

{phang}
{it:dimension}{cmd:(}{it:member}{cmd:)} chooses the members of a table's dimension.
{cmd:maplestats table} {it:number} shows both. Type a member's name, a part of it that no
other member has, starting at a word, its number, or a province's postal abbreviation:
{cmd:geography(Alberta)}, {cmd:data(Seasonally)}, {cmd:geography(10)}, {cmd:geography(AB)}.
For several, put quotes around each, or type their numbers:
{cmd:geography("Alberta" "Ontario")}, {cmd:geography(10 7)}. {cmd:_all} takes every member. A dimension can be
shortened too, as in {cmd:geo(Alberta)}. A dimension you leave out takes its total, and
the command says which member that is; if it has no total, the command asks you to choose.
One call loads up to 300 series.
With no dimension at all, {cmd:maplestats table} {it:number}{cmd:, clear} loads the
whole table, one row per series and period, as {cmd:maplestats download} {it:number}{cmd:, clear} does.
It then takes the options for periods, {opt frame()}, {opt allvars}, {opt tsset}, {opt cache()} and
{opt refresh}. Options about single series, such as {opt merge}, {opt append}, {opt names()}, {opt wide} and
{opt frequency()}, need members.

{phang}
{cmd:names(}{it:newvarlist}{cmd:)} names the variables of {cmd:maplestats table},
{cmd:vector} and {cmd:boc}, one for each series: {cmd:names(ab on)} or {cmd:names(rate1-rate3)}.
Without it those of a table are named after the members that differ. With {opt long},
{cmd:maplestats table} takes one name, for the variable that holds the values.

{phang}
{cmd:members(}{it:dimension} [{it:words}]{cmd:)} lists every member of a dimension, or
those with the words: {cmd:members(products gas)}.

{phang}
{it:tool_options} are the tool's own arguments, written as Stata options:
{cmd:series_names(FXUSDCAD) recent(12)}. Type a list with blanks between its
items, and put quotes around an item that contains blanks:
{cmd:geographies("British Columbia" Alberta)}. If
{cmd:maplestats describe} says an option takes a string or a list, put quotes
around every item: {cmd:province("Alberta" "New Brunswick")}. Type a true or false option as
{cmd:option(true)}, {cmd:option(false)}, or {cmd:option} alone for true. A few
tools take a JSON object or list, which you type as JSON.

{phang}
{opt clear} lets the new rows replace unsaved data in memory. If the call fails,
the data in memory are kept.

{phang}
{opt all} loads every row that matches. Many tools return a first page, such as 50 rows of
2,383, and the command says so in red. With {opt all} it asks for larger pages, one after
another, up to 60. A tool without pages gives what fits in one answer, and the command says
how many rows are missing. If the source fails before the last page, the command stops
instead of giving some of the rows.

{phang}
{it:newvar}{cmd:=} names a series' variable: {cmd:unrate=v2062815}. Without a name it
is called {cmd:v2062815}, or {cmd:fxusdcad} for a Bank of Canada series.

{phang}
{opt last(#)}, {opt from(date)} and {opt to(date)} choose the periods. A year, quarter
or month in {opt from()} starts on its first day, and in {opt to()} ends on its last.
A dot leaves a side open: {cmd:from(.)} loads every period there is. {cmd:tm(2020m1)} and
{cmd:2020/01/31} work too.
Without them the whole series loads, or with {opt merge} the periods of the data in
memory. Many whole series can take a minute or more. With {cmd:frequency()}, {cmd:maplestats boc} counts whole months, quarters
or years, up to the last one that is over.

{phang}
{opt year()}, with {opt month()} or {opt qtr()} if you want part of each year, chooses periods by the
calendar: {cmd:year(2020/2024) month(11)} keeps five Novembers. Use either these, or {opt date()}, or
{opt from()} and {opt to()}, or {opt latest()}. {opt month()} needs monthly or more frequent data, and {opt qtr()}
quarterly or more frequent; {opt qtr()} keeps every month or day of its quarters.

{phang}
{opt merge} gives each observation in memory the value of its period, and adds no
observations; it works for a time series and for a panel. Without {opt last()} or
{opt from()} it asks for the periods the data in memory cover. It matches on the time
variable {helpb tsset} declared, else on one called {cmd:date}, {cmd:day}, {cmd:week},
{cmd:month}, {cmd:quarter} or {cmd:year}, if it counts the same periods as the new rows;
{opt timevar(name)} chooses another, such as the month variable of daily data. The command
says which variable it used and how many observations have their period. If the data
already have a variable of the new one's name, it stops: name the new series.

{phang}
{opt long merge}, with {cmd:maplestats table}, adds a panel to a panel: it matches on the
date and on the dimensions with several members, such as {cmd:geography}, or with one that
the data in memory have among others. The data in
memory need a text variable of the same name, with the names the table uses; the command
lists the ones it has no rows for, and stops when your variable with the member typed has
another name; without {opt long} it warns that every row gets the same values. The new
variable is called what {opt names()} says, or
after the member typed.

{phang}
{cmd:merge(}{it:type varlist}[{cmd:,} {it:options}]{cmd:)} merges as
{helpb merge} does, without the {cmd:using} part:
{cmd:merge(1:1 month, keep(match) nogenerate)}. The new rows' time variable takes the
name you type there. A numeric {cmd:year} need not have a date format. Both forms stop when one side counts months and the other quarters
or days: load both with the same frequency, for example with {cmd:frequency(monthly)}.
They keep the values in memory for a variable both have. Without {opt last()} or {opt from()},
{cmd:merge()} loads the whole series, and the periods that the data in memory lack come as new
observations, unless you type {cmd:keep(master match)}; {opt merge} without parentheses asks only
for the periods in memory. If {cmd:assert()} fails, the
merged data stay in memory, as with {helpb merge}.

{phang}
{opt append} adds the rows below the data in memory, as {helpb append} does.
They take the shape of the data in memory, one variable per series or one row per series and
period; {opt wide} and {opt long} choose. Give a series the same name to continue it. If the
data in memory are dated and the new rows count other periods, such as quarters under months,
the command stops; {opt timevar(name)} puts the new dates in a variable of their own.
With no data in memory, it loads them as {opt clear} does, so a loop can start with it.
Periods that the same series already has in memory are left out, and the values in memory
stay: the command says how many, and how many of them the publisher has since changed. A
period that has no value of the series in memory takes the new one, if the data are a plain
time series: no panel, no repeated period and no variable of your own. Otherwise it is added
as a new row. In a
variable that holds several series, or with rows of other sources, nothing is left out, and
the command says when rows or dates repeat. Nor is anything left out of a variable per series
whose values changed since {cmd:maplestats} loaded them, for example with Stata's own
{helpb append} or {helpb drop}: it may hold another series, and the command says so.
It says so too when the values of {opt long} data changed.

{phang}
{cmd:frame(}{it:name}[{cmd:, replace}]{cmd:)} puts the rows in a new
{help frames:frame} and leaves the current one as it is.

{phang}
{opt wide} gives one variable per series ({cmd:v2062810}) and one observation per
period. The label says what sets each series apart, and the full title is in the
variable's {help notes}. Values with a quality flag, such as use with caution, are
listed and kept in the notes.

{phang}
{opt long} keeps one observation per series and period, with the series' title, unit
and quality flags as variables. With {cmd:maplestats table}, the vector numbers have the
members' names as value labels, so graphs and tables show those.

{phang}
{opt tsset} types {helpb tsset} for you. A panel variable that is text is encoded
first, as {it:name}{cmd:_no}.

{phang}
{cmd:cache(}{it:folder}[{cmd:, replace}]{cmd:)} saves the result in {it:folder} and
reads it from there the next time you type the same tool with the same options, so
the do-file runs without a connection and gives the same numbers. {cmd:replace}
fetches it again. {cmd:global MAPLESTATS_CACHE} {it:folder} does this for every
{cmd:get}. Each server has its own results. A saved result does not change when the publisher revises the data.
A result with a series missing is not saved, so the next run asks for it again.

{phang}
{opt base(date)} is the year, quarter or month whose dollars {cmd:maplestats deflate}
gives: {cmd:2020}, {cmd:2020q1} or {cmd:2020m1}; {cmd:2020h1} is a half-year. Each value is multiplied by the average
all-items Consumer Price Index of the base (table 18-10-0004, not seasonally adjusted) and
divided by the average of its own period: the month, quarter, half-year or year that the
value covers, as the source says, even when the dates count days; a day or a week takes the
index of its month, and the value of a series published every few years that of its year.
You decide what to deflate: {cmd:deflate} never refuses a variable for what it
measures, and it is up to you to name amounts in current Canadian dollars. It prints a
warning, kept in the notes of the new variable, when the source's unit, members or table
title say that the series is already in constant dollars or a volume, or is not an amount
of money (a percentage, an index, a count, a ratio), when the variable's name ends in
{cmd:_real}, and when the unit is unknown, as for variables that maplestats did not load
from Statistics Canada or the Bank of Canada. These warnings are not exhaustive: amounts in
US dollars, as in table 10-10-0127, get none. {cmd:deflate} stops on a variable that holds
series of different frequencies; use {cmd:if} to keep to one. The values of a fiscal or academic year are
divided by the index of the calendar year of their date, with a warning. The new
variables are called {it:varname}{cmd:_real}, or what {opt generate()} says. The index is
Canada's, unless {opt geography()} names another place of the table or {opt by()} gives a
text variable with the place of each observation; the command says when the values are for
another place than Canada. A period without a whole index, such as the current year, is
missing, and the command names them. It stops when that leaves no value at all. The date is the variable {helpb tsset} declared, else the
first of {cmd:date}, {cmd:day}, {cmd:month}, {cmd:quarter} and {cmd:year} with a date
format; {opt timevar(name)} chooses another, and the command says which one it used.

{phang}
{opt bibtex} writes {cmd:maplestats cite} as BibTeX entries.

{phang}
{opt script(name)} is the language of the script of {cmd:maplestats code}, which without a
tool's name fetches the data in memory again, if one call loaded them: {cmd:stata} (the default),
{cmd:r}, {cmd:python}, {cmd:julia}, {cmd:sas} or {cmd:excel}. It does not make the variables
of {cmd:maplestats deflate}, and the command says so.

{phang}
{cmd:saving(}{it:filename}[{cmd:, replace}]{cmd:)} writes the script or the JSON
to a file instead of the Results window.

{phang}
{cmd:lang(en}|{cmd:fr)} asks for English or French text, from the data and from the
command. Every tool takes it. {cmd:global MAPLESTATS_LANG fr} makes French the
default.


{marker remarks}{...}
{title:Remarks}

{pstd}
{bf:Rows.} The list of rows the result names, or else its longest list, becomes the observations.
A message in red says when an amount is repeated on several rows. When a tool
returns several series, each observation of each series is one row and carries
the series' own fields. For Statistics Canada series, only the main ones are kept;
{cmd:r(dropped)} names the others and {opt allvars} keeps them. A series that could not be read is named in red and
in the {help notes}; {cmd:r(n_failed)} counts them. Variable names are cleaned to lower case with
underscores. Labels give the series' title and unit where the source has them, and
otherwise the name of the field.

{pstd}
{bf:Computed values.} With {cmd:transform()} or {cmd:frequency()}, {cmd:value} holds
what MapleStats computed and {cmd:level} the level it came from. {cmd:transform()} takes
{cmd:diff}, {cmd:pct_change}, {cmd:yoy_diff}, {cmd:yoy_pct_change}, {cmd:annualized_pct_change},
{cmd:index} (with {cmd:index_base(2020)}) or {cmd:moving_average} (with {cmd:window(3)}).
{cmd:frequency()} takes {cmd:monthly}, {cmd:quarterly} or {cmd:annual}, and {cmd:aggregation()}
says how: {cmd:average}, {cmd:sum} or {cmd:end_of_period}. They also work with
{cmd:maplestats table}. The notes give the formula. {cmd:maplestats raw} also has the published values.

{pstd}
{bf:Types.} Numbers are numeric, true and false are 1 and 0, and everything else
is a string. Days, months, quarters and years become Stata dates ({cmd:%td},
{cmd:%tm}, {cmd:%tq}, {cmd:%th}, {cmd:%ty}) when every value of a variable is one. Fiscal years
such as 2025-26 and times of day stay strings. {cmd:maplestats vector} and
{cmd:maplestats boc} call the time variable {cmd:date}, whatever it counts, unless
{opt timevar()} names it. A variable with no value on any row is
numeric missing.

{pstd}
{bf:Citations.} The source is in {cmd:r(citation)} and in the dataset's
{help notes}, which {cmd:save} keeps in the {cmd:.dta} file. Read them with
{cmd:notes}, or as a list for a paper with {cmd:maplestats cite}, which also covers
rows you appended or merged.

{pstd}
{bf:Replication packages.} Some commands need the MapleStats server to be up
(see {help maplestats##server:which ones}), and publishers revise their data. For a replication package, either include the folder of {cmd:cache()}, or use
{cmd:maplestats code}, which writes a do-file that goes straight to the publisher. Many of these do-files read the data with
Stata's Python integration, and need Python with the packages the command lists
({cmd:r(packages)}); see {helpb python}. They start with {cmd:clear all}, and some
variable names differ from those of {cmd:maplestats get}.

{pstd}
{bf:Limits.} Tools return a limited number of rows or periods unless you ask for more.
When a result was cut, the command says so in red and stores it in {cmd:r(limits)}; the
oldest periods are the ones left out. A line that starts with Note, such as one on periods
after the ones you asked for, is not about missing rows. {cmd:maplestats table} and {cmd:maplestats vector}
ask for a long result in parts, so theirs come whole; with {cmd:transform()} or
{cmd:frequency()}, one very long series can still be cut. The server refuses a caller that
sends too many requests in a minute: ask for many series in one call instead of looping
over them. Requests to the publishers keep to a set pace, so many calls in a row can wait a
few seconds.

{pstd}
{bf:Settings.} To use your own MapleStats server, set {cmd:global MAPLESTATS_URL}
to its address and, if it needs one, {cmd:global MAPLESTATS_TOKEN} to its token.
Environment variables with the same names also work, and keep a token out of your
logs. Your Stata proxy settings ({helpb netio}) apply; a proxy password and a token
cannot be used together.

{pstd}
{bf:Privacy.} For Statistics Canada, Bank of Canada and CMHC housing data, the command sends the
publisher the table, series, place and period you ask for, and nothing to MapleStats. With the commands
that {help maplestats##server:need the server}, your search text, tool names and options go to the
MapleStats server, which passes what it needs to the publisher. The values and rows of the data in memory
are never sent; when {cmd:merge} has no period, or with {cmd:deflate}, their first and
last dates are sent as the period to fetch. The options are also saved in the dataset's notes and characteristics, so check
{cmd:notes} before you share a file. See
{browse "https://maplestats.danielstats.io/privacy.html"}.

{pstd}
{bf:Updating.} Type {cmd:ado update maplestats, update}. New tools and data sources
on the server need no update.

{pstd}
{bf:Return codes.} 4: unsaved data in memory, and no {cmd:clear}. 109: {opt tsset} found
periods that are text, such as fiscal years. 110: the frame exists, and no {cmd:replace}. 111:
{opt merge} found no time variable in memory that counts the same periods. 198: an option is
wrong or missing. 459: several rows share a date. 498: the tool
reported an error, and the message says how to fix the call. 602: the file exists,
and no {cmd:replace}. 603: the file could not be read or written. 677: the server or the
publisher could not be reached, or the server refused the request. 900: the result has more variables than
{helpb maxvar} allows. 2000: the tool found nothing, and the data in memory are kept.


{marker examples}{...}
{title:Examples}

{pstd}Consumer prices: find the item, then load it beside the total{p_end}
{phang}{stata `"maplestats find consumer price index"':. maplestats find consumer price index}{p_end}
{phang}{stata `"maplestats table 18-10-0004, members(products gas)"':. maplestats table 18-10-0004, members(products gas)}{p_end}
{phang}{cmd:. maplestats table 18-10-0004, geography(Canada) products("All-items" "Gasoline") names(cpi gas) from(2015m1) clear}{p_end}

{pstd}Unemployment in every province, as a panel{p_end}
{phang}{cmd:. maplestats table 14-10-0287, geography(_all) labour(Unemployment rate) data(Seasonally adjusted) from(2015m1) long clear}{p_end}

{pstd}Add each province's consumer prices to that panel{p_end}
{phang}{cmd:. maplestats table 18-10-0004, geography(_all) products(All-items) long names(cpi) merge}{p_end}

{pstd}Hourly wages by province, in 2020 dollars{p_end}
{phang}{cmd:. maplestats table 14-10-0064, geography(_all) wages(Average hourly wage rate) type(Both full) naics(Total) age(15 years and over) from(2010) long names(wage) clear}{p_end}
{phang}{cmd:. maplestats deflate wage, base(2020) by(geography)}{p_end}

{pstd}The same with codes: unemployment, then the monthly average US dollar rate beside it{p_end}
{phang}{cmd:. maplestats vector unrate=v2062815, from(2020m1) clear}{p_end}
{phang}{cmd:. maplestats boc usd=FXUSDCAD, from(2020m1) frequency(monthly) merge}{p_end}
{phang}{cmd:. tsline unrate}{p_end}
{phang}{cmd:. maplestats cite, bibtex saving(sources)}{p_end}

{pstd}Another source: find its tool and see the options{p_end}
{phang}{stata `"maplestats search average rent in Calgary"':. maplestats search average rent in Calgary}{p_end}
{phang}{stata `"maplestats describe boc_get_observations"':. maplestats describe boc_get_observations}{p_end}

{pstd}Rates in a frame of their own, kept in a folder for the next run{p_end}
{phang}{cmd:. maplestats boc FXUSDCAD, last(250) frame(rates) cache(data)}{p_end}

{pstd}A whole table from Statistics Canada, filtered to two provinces, from 2024 on{p_end}
{phang}{cmd:. maplestats download 18-10-0004, geography("Alberta" "Ontario") products(All-items) from(2024) clear}{p_end}

{pstd}Rows of a CMHC table and of a provincial file, kept for the next run{p_end}
{phang}{cmd:. maplestats download cmhc_get_table_data, category_level_1(Primary Rental Market) category_level_2(Vacancy Rate (%)) column_field(2) row_field(TIMESERIES) clear}{p_end}
{phang}{stata `"maplestats search Saskatchewan statistics files"':. maplestats search Saskatchewan statistics files}{p_end}

{pstd}The Labour Force Survey's records: two months, and the unemployed by province{p_end}
{phang}{cmd:. maplestats pumf lfs, year(2024) month(3 9) keep(lfsstat prov) clear}{p_end}
{phang}{cmd:. tabulate prov lfsstat [iw=finalwt]}{p_end}

{pstd}A do-file that fetches the same rates from the Bank of Canada{p_end}
{phang}{cmd:. maplestats code boc_get_observations, series_names(FXUSDCAD) recent(12) saving(download_boc.do)}{p_end}


{marker results}{...}
{title:Stored results}

{pstd}{cmd:maplestats get}, {cmd:vector} and {cmd:boc} store the following in {cmd:r()}:

{synoptset 20 tabbed}{...}
{p2col 5 20 24 2: Scalars}{p_end}
{synopt:{cmd:r(N)}}number of observations loaded, before any merge{p_end}
{synopt:{cmd:r(k)}}number of variables{p_end}
{synopt:{cmd:r(n_citations)}}number of citations{p_end}
{synopt:{cmd:r(n_available)}}number of rows the source has for the call; more than were loaded when some are missing{p_end}
{synopt:{cmd:r(n_matched)}}the same number, under its name in version 0.5.0{p_end}
{synopt:{cmd:r(n_merged)}}with {opt merge}, observations that found their period{p_end}
{synopt:{cmd:r(n_unmatched)}}with {opt merge}, observations that did not{p_end}
{synopt:{cmd:r(n_failed)}}number of series that could not be read{p_end}
{synopt:{cmd:r(n_empty)}}number of series without a value for the periods asked for{p_end}

{p2col 5 20 24 2: Macros}{p_end}
{synopt:{cmd:r(tool)}}the tool{p_end}
{synopt:{cmd:r(arguments)}}its arguments, as JSON{p_end}
{synopt:{cmd:r(citation)}}the citations, separated by semicolons (the first 100){p_end}
{synopt:{cmd:r(timevar)}}the time variable, when there is one{p_end}
{synopt:{cmd:r(panelvar)}}the variable that names the series, when there are several{p_end}
{synopt:{cmd:r(dropped)}}fields left out without {opt allvars}{p_end}
{synopt:{cmd:r(cache_file)}}the file {opt cache()} uses{p_end}
{synopt:{cmd:r(limits)}}how the result was cut; empty when it is whole{p_end}
{synopt:{cmd:r(licence)}}the data licence, when the source states one{p_end}
{synopt:{cmd:r(left_out)}}fields of the result beside the rows, as JSON{p_end}

{pstd}
{cmd:maplestats download} with a table number stores {cmd:r(N)}, {cmd:r(k)}, {cmd:r(table)},
{cmd:r(citation)}, {cmd:r(timevar)}, {cmd:r(panelvar)} and {cmd:r(file)}, the file it read.

{pstd}
{cmd:maplestats pumf} stores {cmd:r(N)}, {cmd:r(releases)}, {cmd:r(weight)}, {cmd:r(citation)},
{cmd:r(file)} and {cmd:r(command)}, which loads the same releases again. Its lists store
{cmd:r(surveys)}.

{pstd}
{cmd:maplestats table} adds {cmd:r(table)}, {cmd:r(title)}, {cmd:r(dimensions)},
{cmd:r(vectors)} and {cmd:r(n_missing)}, the number of member combinations the table has
no series for, and {cmd:r(place)}, the member of the table's first dimension, most often the
geography, of the first series. {cmd:maplestats find} stores {cmd:r(N)}, {cmd:r(tables)} and
{cmd:r(series)}. {cmd:maplestats deflate} stores {cmd:r(varlist)}, {cmd:r(base)},
{cmd:r(geography)} and {cmd:r(timevar)}.

{pstd}
{cmd:maplestats search} stores {cmd:r(N)} and {cmd:r(tools)}, and
{cmd:maplestats plan} stores {cmd:r(tools)}. {cmd:maplestats describe} stores
{cmd:r(tool)}, {cmd:r(options)} and {cmd:r(required)}. {cmd:maplestats code}
stores {cmd:r(tool)}, {cmd:r(language)}, {cmd:r(source_url)}, {cmd:r(method)},
{cmd:r(packages)} and {cmd:r(filename)}. {cmd:maplestats raw} stores
{cmd:r(tool)} and {cmd:r(filename)}.


{title:Website}

{pstd}
{browse "https://maplestats.danielstats.io/stata.html"}


{title:Author}

{pstd}
Daniel Sanchez Pazmino{break}
{browse "mailto:dsanchezp998@gmail.com":dsanchezp998@gmail.com}{break}
{browse "https://github.com/dsanchezp18/maplestats-mcp"}

{pstd}
MIT licence. Questions and problems:
{browse "https://github.com/dsanchezp18/maplestats-mcp/issues"}

{pstd}
MapleStats returns official data for information only. It is not affiliated with
Statistics Canada or any other publisher.
