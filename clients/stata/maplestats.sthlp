{smcl}
{* *! maplestats 0.2.1}{...}
{vieweralsosee "[D] import" "help import"}{...}
{vieweralsosee "[D] notes" "help notes"}{...}
{viewerjumpto "Syntax" "maplestats##syntax"}{...}
{viewerjumpto "Description" "maplestats##description"}{...}
{vieweralsosee "" "--"}{...}
{vieweralsosee "Aide en français" "help maplestats_fr"}{...}
{viewerjumpto "Options" "maplestats##options"}{...}
{viewerjumpto "Remarks" "maplestats##remarks"}{...}
{viewerjumpto "Examples" "maplestats##examples"}{...}
{viewerjumpto "Stored results" "maplestats##results"}{...}
{title:Title}

{phang}
{bf:maplestats} {hline 2} Canadian open data from the MapleStats server


{marker syntax}{...}
{title:Syntax}

{pstd}Find a tool

{p 8 16 2}
{cmd:maplestats search} {cmd:"}{it:what you need}{cmd:"}

{pstd}Show a tool's options

{p 8 16 2}
{cmd:maplestats describe} {it:tool}

{pstd}Load a tool's rows as the dataset in memory

{p 8 16 2}
{cmd:maplestats get} {it:tool} [{cmd:,} {it:get_options} {it:tool_options}]

{pstd}Load Statistics Canada vectors or Bank of Canada series by number or name

{p 8 16 2}
{cmd:maplestats vector} {it:vectors} [{cmd:,} {it:get_options} {it:tool_options}]

{p 8 16 2}
{cmd:maplestats boc} {it:series} [{cmd:,} {it:get_options} {it:tool_options}]

{pstd}Cite the sources of the data in memory

{p 8 16 2}
{cmd:maplestats cite} [{cmd:,} {opt bibtex}
{cmd:saving(}{it:filename}[{cmd:, replace}]{cmd:)}]

{pstd}List the tools for a question that spans sources

{p 8 16 2}
{cmd:maplestats plan} {cmd:"}{it:question}{cmd:"} [{cmd:,} {cmd:lang(en}|{cmd:fr)}]

{pstd}Get a script that fetches the same data from the publisher

{p 8 16 2}
{cmd:maplestats code} {it:tool} [{cmd:,} {opt language(name)}
{cmd:saving(}{it:filename}[{cmd:, replace}]{cmd:)} {it:tool_options}]

{pstd}Get a tool's whole result as JSON

{p 8 16 2}
{cmd:maplestats raw} {it:tool} [{cmd:,}
{cmd:saving(}{it:filename}[{cmd:, replace}]{cmd:)} {it:tool_options}]

{synoptset 28 tabbed}{...}
{synopthdr:get_options}
{synoptline}
{syntab:Where the rows go (choose one)}
{synopt:{opt clear}}replace the data in memory{p_end}
{synopt:{opt append}}add the rows to the data in memory{p_end}
{synopt:{cmd:merge(}{it:type vars}[{cmd:,} {it:opts}]{cmd:)}}merge them with the data in memory{p_end}
{synopt:{cmd:frame(}{it:name}[{cmd:, replace}]{cmd:)}}put them in another frame{p_end}

{syntab:How they look}
{synopt:{opt wide}}one variable per series, one observation per period{p_end}
{synopt:{opt tsset}}declare the time variable, and the panel when there are several series{p_end}
{synopt:{opt timevar(name)}}name the time variable{p_end}
{synopt:{opt allvars}}keep every field, not only the main ones{p_end}
{synopt:{opt rawdates}}keep dates as text{p_end}

{syntab:Running again}
{synopt:{cmd:cache(}{it:folder}[{cmd:, replace}]{cmd:)}}keep the result in a file and reuse it{p_end}
{synoptline}


{marker description}{...}
{title:Description}

{pstd}
{cmd:maplestats} loads Canadian open data into Stata with its citation attached.
The data come from Statistics Canada, the Bank of Canada, CMHC, provincial
agencies and city portals, through the public MapleStats server
({browse "https://maplestats.danielstats.io/"}).

{pstd}
Each source is read by one or more {it:tools}, and each tool has its own options.
Find a tool with {cmd:maplestats search}, see its options with
{cmd:maplestats describe}, and load its rows with {cmd:maplestats get}.

{pstd}
{cmd:maplestats} needs Stata 17 or newer and an internet connection. It uses the
Java that comes with Stata, so there is nothing else to install.


{marker options}{...}
{title:Options}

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
{opt append} adds the rows below the data in memory, as {helpb append} does.
{cmd:merge(}{it:type varlist}[{cmd:,} {it:options}]{cmd:)} merges them as
{helpb merge} does, without the {cmd:using} part:
{cmd:merge(1:1 month, keep(match) nogenerate)}. The new rows' time variable must
have the name yours has; {opt timevar()} gives it that name. The command stops when
one counts months and the other quarters. {cmd:merge()} keeps the values in memory for
a variable both have, so add {opt wide}, which names each series' variable.

{phang}
{cmd:frame(}{it:name}[{cmd:, replace}]{cmd:)} puts the rows in a new
{help frames:frame} and leaves the current one as it is.

{phang}
{opt wide} gives one variable per series ({cmd:v2062810}) and one observation per
period. The label says what sets each series apart, and the full title is in the
variable's {help notes}. Values with a quality flag, such as use with caution, are
listed and kept in the notes.

{phang}
{opt tsset} types {helpb tsset} for you. A panel variable that is text is encoded
first, as {it:name}{cmd:_no}.

{phang}
{cmd:cache(}{it:folder}[{cmd:, replace}]{cmd:)} saves the result in {it:folder} and
reads it from there the next time you type the same tool with the same options, so
the do-file runs without a connection and gives the same numbers. {cmd:replace}
fetches it again. {cmd:global MAPLESTATS_CACHE} {it:folder} does this for every
{cmd:get}. Each server has its own results. A saved result does not change when the publisher revises the data.

{phang}
{opt bibtex} writes {cmd:maplestats cite} as BibTeX entries.

{phang}
{opt language(name)} is the script's language: {cmd:stata} (the default),
{cmd:r}, {cmd:python}, {cmd:julia}, {cmd:sas} or {cmd:excel}.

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
{bf:Rows.} The longest list in the result becomes the observations. When a tool
returns several series, each observation of each series is one row and carries
the series' own fields. For Statistics Canada series, only the main ones are kept;
{cmd:r(dropped)} names the others and {opt allvars} keeps them. A series the server could not return is named in red and
in the {help notes}; {cmd:r(n_failed)} counts them. Variable names are cleaned to lower case with
underscores. Labels give the series' title and unit where the server has them, and
otherwise the server's name for the field.

{pstd}
{bf:Computed values.} With {cmd:transform()} or {cmd:frequency()}, {cmd:value} holds
what MapleStats computed and {cmd:level} the level it came from. The notes give the
formula. {cmd:maplestats raw} also has the published values.

{pstd}
{bf:Types.} Numbers are numeric, true and false are 1 and 0, and everything else
is a string. Days, months, quarters and years become Stata dates ({cmd:%td},
{cmd:%tm}, {cmd:%tq}, {cmd:%ty}) when every value of a variable is one. Fiscal years
such as 2025-26 and times of day stay strings. A variable with no value on any row is
numeric missing.

{pstd}
{bf:Citations.} The source is in {cmd:r(citation)} and in the dataset's
{help notes}, which {cmd:save} keeps in the {cmd:.dta} file. Read them with
{cmd:notes}, or as a list for a paper with {cmd:maplestats cite}, which also covers
rows you appended or merged.

{pstd}
{bf:Replication packages.} {cmd:maplestats get} needs the MapleStats server to be
up. For a replication package, either include the folder of {cmd:cache()}, or use
{cmd:maplestats code}, which writes a do-file that goes straight to the publisher. Many of these do-files read the data with
Stata's Python integration, and need Python with the packages the command lists
({cmd:r(packages)}); see {helpb python}. They start with {cmd:clear all}, and some
variable names differ from those of {cmd:maplestats get}.

{pstd}
{bf:Limits.} Tools return a limited number of rows or periods unless you ask for
more; when a result was cut, the command says so and stores it in
{cmd:r(limits)}. The server also refuses a caller that sends too many requests in a
minute. Ask for many series in one call instead of looping over them.

{pstd}
{bf:Settings.} To use your own MapleStats server, set {cmd:global MAPLESTATS_URL}
to its address and, if it needs one, {cmd:global MAPLESTATS_TOKEN} to its token.
Environment variables with the same names also work, and keep a token out of your
logs. Your Stata proxy settings ({helpb netio}) apply; a proxy password and a token
cannot be used together.

{pstd}
{bf:Privacy.} Your search text, tool names and options go to the MapleStats server,
which passes what it needs to the publisher. The data in memory are never sent. The
options are also saved in the dataset's notes and characteristics, so check
{cmd:notes} before you share a file. See
{browse "https://maplestats.danielstats.io/privacy.html"}.

{pstd}
{bf:Updating.} Type {cmd:ado update maplestats, update}. New tools and data sources
need no update: the command reads them from the server.

{pstd}
{bf:Return codes.} 4: unsaved data in memory, and no {cmd:clear}. 110: the frame
exists, and no {cmd:replace}. 198: an option is wrong or missing. 498: the tool
reported an error, and the message says how to fix the call. 602: the file exists,
and no {cmd:replace}. 603: the file could not be read or written. 677: the server
could not be reached or refused the request. 900: the result has more variables than
{helpb maxvar} allows. 2000: the tool found nothing, and the data in memory are kept.


{marker examples}{...}
{title:Examples}

{phang}{cmd:. maplestats search "bank of canada exchange rate"}{p_end}
{phang}{cmd:. maplestats describe boc_get_observations}{p_end}

{pstd}The last 12 daily US dollar rates{p_end}
{phang}{cmd:. maplestats get boc_get_observations, series_names(FXUSDCAD) recent(12) clear}{p_end}
{phang}{cmd:. notes}{p_end}

{pstd}Two Statistics Canada series as a monthly panel{p_end}
{phang}{cmd:. maplestats vector v2062810 v2062811, latest_n(24) tsset clear}{p_end}

{pstd}The same with one variable per series, then the unemployment rate beside them{p_end}
{phang}{cmd:. maplestats vector v2062810 v2062811, latest_n(24) wide timevar(month) clear}{p_end}
{phang}{cmd:. maplestats vector v2062815, latest_n(24) wide timevar(month) merge(1:1 month, nogenerate)}{p_end}
{phang}{cmd:. maplestats cite, bibtex saving(sources)}{p_end}

{pstd}Rates in a frame of their own, kept in a folder for the next run{p_end}
{phang}{cmd:. maplestats boc FXUSDCAD, recent(250) tsset frame(rates) cache(data)}{p_end}

{pstd}A do-file that fetches the same rates from the Bank of Canada{p_end}
{phang}{cmd:. maplestats code boc_get_observations, series_names(FXUSDCAD) recent(12) saving(download_boc.do)}{p_end}


{marker results}{...}
{title:Stored results}

{pstd}{cmd:maplestats get}, {cmd:vector} and {cmd:boc} store the following in {cmd:r()}:

{synoptset 20 tabbed}{...}
{p2col 5 20 24 2: Scalars}{p_end}
{synopt:{cmd:r(N)}}number of observations{p_end}
{synopt:{cmd:r(k)}}number of variables{p_end}
{synopt:{cmd:r(n_citations)}}number of citations{p_end}
{synopt:{cmd:r(n_failed)}}number of series the server could not return{p_end}

{p2col 5 20 24 2: Macros}{p_end}
{synopt:{cmd:r(tool)}}the tool{p_end}
{synopt:{cmd:r(arguments)}}its arguments, as JSON{p_end}
{synopt:{cmd:r(citation)}}the citations, separated by semicolons (the first 100){p_end}
{synopt:{cmd:r(timevar)}}the time variable, when there is one{p_end}
{synopt:{cmd:r(panelvar)}}the variable that names the series, when there are several{p_end}
{synopt:{cmd:r(dropped)}}fields left out without {opt allvars}{p_end}
{synopt:{cmd:r(cache_file)}}the file {opt cache()} uses{p_end}
{synopt:{cmd:r(limits)}}how the result was cut, when it was{p_end}
{synopt:{cmd:r(licence)}}the data licence, when the source states one{p_end}
{synopt:{cmd:r(left_out)}}fields of the result beside the rows, as JSON{p_end}

{pstd}
{cmd:maplestats search} stores {cmd:r(N)} and {cmd:r(tools)}, and
{cmd:maplestats plan} stores {cmd:r(tools)}. {cmd:maplestats describe} stores
{cmd:r(tool)}, {cmd:r(options)} and {cmd:r(required)}. {cmd:maplestats code}
stores {cmd:r(tool)}, {cmd:r(language)}, {cmd:r(source_url)}, {cmd:r(method)},
{cmd:r(packages)} and {cmd:r(filename)}. {cmd:maplestats raw} stores
{cmd:r(tool)} and {cmd:r(filename)}.


{title:Author}

{pstd}
Daniel Sanchez{break}
{browse "https://github.com/dsanchezp18/maplestats-mcp"}

{pstd}
MIT licence. Questions and problems:
{browse "https://github.com/dsanchezp18/maplestats-mcp/issues"}

{pstd}
MapleStats returns official data for information only. It is not affiliated with
Statistics Canada or any other publisher.
