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
* Find a tool, then see its options
maplestats search "bank of canada exchange rate"
maplestats describe boc_get_observations

* Load its rows; clear replaces unsaved data
maplestats get boc_get_observations, series_names(FXUSDCAD) recent(12) clear
generate date = daily(ref_date, "YMD")
format date %td

* The source: r(citation) after the call, and the notes kept in the .dta file
notes

* Several series: blanks between items, quotes around an item with blanks
maplestats get wds_get_data_from_vectors, vector_ids(2062810 2062811) latest_n(24) clear

* Which tools to call for a question that spans sources
maplestats plan "How has rent in Calgary changed against wages?"

* A do-file that fetches the same data straight from the publisher, for a
* replication package (many need Python; the command lists the packages)
maplestats code boc_get_observations, series_names(FXUSDCAD) recent(12) saving(download_boc.do)

* The whole result, as JSON
maplestats raw boc_get_observations, series_names(FXUSDCAD) recent(12) saving(boc.json)
```

`help maplestats` has every option, the stored results and the return codes. Dates
are loaded as text, as in the other clients. The hosted server limits the requests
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
run the last one by hand before merging a change here.

Every merge to `main` that changes the installed files is a release, so give it a new
version: in `Client.java`, `maplestats.ado` (its first line and each `jars()`),
`maplestats.sthlp` and `maplestats.pkg` (the jar's name, and `Distribution-Date`, which
is what `ado update` compares). A test checks that the versions agree; nothing checks
the date. The jar has the version in its name because Stata keeps a jar open once a
command has used it, and on Windows cannot replace it.
