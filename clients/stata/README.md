# maplestats (Stata)

A Stata command for the hosted [MapleStats MCP](https://maplestats.danielstats.io/)
server: Canadian open data from Statistics Canada, the Bank of Canada, CMHC,
provincial agencies and city portals, loaded as the dataset in memory with the
citation in its notes. It needs Stata 17 or newer and nothing else: it calls the
server through the Java that Stata ships. Design:
[`docs/clients.md`](../../docs/clients.md#stata).

Not on SSC yet. Install from GitHub:

```stata
net install maplestats, from("https://raw.githubusercontent.com/dsanchezp18/maplestats-mcp/main/clients/stata")
```

## Use

```stata
* Find a table, see what it is made of, and load a series by its members' names
maplestats find unemployment rate
maplestats table 14-10-0287
maplestats table 14-10-0287, geography(Alberta) labour(Unemployment rate) data(Seasonally adjusted) from(2020m1) clear

* The same vectors or Bank series, told apart by their codes
maplestats series v2062815 v2062811, latest(24) clear

* A whole StatCan table: downloaded once, kept, and only the rows asked for loaded
maplestats download 18-10-0004, geography("Alberta" "Ontario") products(All-items) latest(24) clear
* After a captcha, download the zip in a browser and:
maplestats download 18-10-0004 using "18100004-eng.zip", geography(Alberta) clear

* Every page of a tool's result (CMHC, a provincial file), kept for the next run
maplestats download cmhc_get_table_data, category_level_1(Primary Rental Market) ///
    category_level_2(Vacancy Rate (%)) column_field(2) row_field(TIMESERIES) clear

* Any other source: find a tool, then see its options
maplestats search "bank of canada exchange rate"
maplestats describe boc_get_observations

* Load its rows; clear replaces unsaved data
maplestats get boc_get_observations, series_names(FXUSDCAD) recent(12) clear

* The source: r(citation) after the call, and the notes kept in the .dta file
notes

* Unemployment since 2020, then the monthly average US dollar rate beside it
maplestats vector unrate=v2062815, from(2020m1) clear
maplestats boc usd=FXUSDCAD, from(2020m1) frequency(monthly) merge

* One row per series and period, or a frame of its own
maplestats vector v2062810 v2062811, last(24) long clear
maplestats boc FXUSDCAD, last(250) frame(rates)

* A panel of provinces, with each province's consumer prices beside it
maplestats table 14-10-0287, geography(_all) labour(Unemployment rate) data(Seasonally adjusted) from(2015m1) long names(unrate) clear
maplestats table 18-10-0004, geography(_all) products(All-items) long names(cpi) merge

* A variable in dollars, in the dollars of 2020, by each province's price index
maplestats table 14-10-0064, geography(_all) wages(Average hourly wage rate) type(Both full) naics(Total) ///
    age(15 years and over) from(2010) long names(wage) clear
maplestats deflate wage, base(2020) by(geography)

* Every row, when a tool returns only the first ones
maplestats get toronto_get_neighbourhood_profile, neighbourhood(Regent Park) all clear

* The sources, for a paper
maplestats cite, bibtex saving(sources)

* Keep the result in a folder, so the do-file runs again without the server
maplestats boc FXUSDCAD, last(250) cache(data) clear

* Which tools to call for a question that spans sources
maplestats plan "How has rent in Calgary changed against wages?"

* A do-file that fetches the same data straight from the publisher, for a
* replication package (many need Python; the command lists the packages)
maplestats code boc_get_observations, series_names(FXUSDCAD) recent(12) saving(download_boc.do)

* The whole result, as JSON
maplestats raw boc_get_observations, series_names(FXUSDCAD) recent(12) saving(boc.json)
```

`help maplestats` has every option, the stored results and the return codes
(`help maplestats_fr` in French), and `db maplestats` opens a dialog box. Dates load
as Stata dates; `rawdates` keeps them as text. The hosted server limits the requests
a caller may send in a minute, so ask for many series in one call instead of
looping over them.

## Update

```stata
ado update maplestats, update
```

New tools and sources need no update: the command reads them from the server.

## Settings

| Setting | Default |
|---|---|
| `global MAPLESTATS_URL`, or the environment variable | `https://mcp.maplestats.danielstats.io/mcp` |
| `global MAPLESTATS_CACHE`, or the environment variable | none (a folder that keeps every result, as `cache()` does) |
| `global MAPLESTATS_LANG`, or the environment variable | `en` (`fr` for French) |
| `global MAPLESTATS_TOKEN`, or the environment variable | none (only a self-hosted server with `MAPLE_AUTH_TOKEN` needs one) |

Stata's own proxy settings (`help netio`) apply.

## Develop

`maplestats.ado` parses the command and `java/` does the work, compiled into
`maplestats_<version>.jar`. Rebuild and commit the jar after a change to `java/`; CI
fails when it is stale. Set `STATA_DIR` to the folder Stata is installed in.

```bash
python clients/stata/build.py                      # needs Stata, for its JDK and sfi-api.jar
python -m unittest discover clients/stata/test     # needs a JDK (JAVA_HOME), not Stata
python clients/stata/test/run_stata.py             # runs the command in Stata; --log prints it
```

No test reaches the network: `test/replay_server.py` answers with the responses
recorded for the Python client (`clients/python/tests/fixtures`). CI has no Stata, so
run the last one by hand before merging a change here. Its last lines are the verdict on
each test file: read both.

Every merge to `main` that changes the installed files is a release, so give it a new
version: in `Client.java`, `maplestats.ado` (its first line and each `jars()`),
`maplestats.sthlp` and `maplestats.pkg` (the jar's name, and `Distribution-Date`, which
is what `ado update` compares). A test checks that the versions agree; nothing checks
the date. The jar has the version in its name because Stata keeps a jar open once a
command has used it, and on Windows cannot replace it.
