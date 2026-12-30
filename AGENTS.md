# AGENTS.md — working guide for this repository

This is the canonical guide for any agent (or human) contributing code
to MapleStats MCP. `CLAUDE.md` in this repo intentionally carries no
independent content — it points here.

Read [`docs/ROADMAP.md`](docs/ROADMAP.md) first for project scope and
source status. This file is about *how*
to build things here, not *what* to build.

## Architecture

### Module layout

Every data source is a folder under `src/maplestats_mcp/modules/`:

```
modules/<source>/
  __init__.py      # MODULE_NAME + MODULE_DESCRIPTION (+ _FR)
  constants.py     # BASE_URL, rate limit, cache TTLs
  schemas.py       # typed Pydantic response models
  client.py        # async functions -> typed model (or raise)
  tools.py         # @tool functions, one per client function
  resources.py       # (optional) zero-parameter docs:// resources
  prompts.py          # (optional) guided-workflow prompts
  __tests__/
```

A source with more than one distinct sub-API splits into subfolders
instead, each with its own `constants.py`/`schemas.py`/`client.py`/
`tools.py` — see `modules/statcan/{wds,sdmx,rdaas}/` for the pattern.
The top-level `statcan/__init__.py`, `resources.py`, and `prompts.py`
stay shared across the sub-APIs. `modules/health_products/` follows the
same split, and its sub-API tests live in
`health_products/__tests__/`, not in per-subfolder `__tests__/`.

`modules/planner/` and `modules/reproduce/` are infrastructure modules,
not data sources: they have no `constants.py` and no `__tests__/` (their
tests live in `tests/`, as `test_planner*.py` and `test_reproduce*.py`).

A new portal on a platform this server already covers (ArcGIS Hub,
Socrata, CKAN) is **not** a new module: add one entry to that family's
`constants.PORTALS` (and its `PortalKey` literal in `schemas.py` — a
unit test keeps the two in sync). `modules/arcgis_hub/`,
`modules/socrata/`, and `modules/ckan/` replaced 28, 5, and 10
copy-pasted per-portal modules whose code differed only in
configuration; one tool family with a
`portal` argument also keeps `search_tools` from returning several
indistinguishable per-city tools.

`modules/_example/` is the literal template — copy it, don't reinvent
the pattern. It is underscore-prefixed on purpose: `server.py` adds
one provider per `modules/*` directory and explicitly skips any name
starting with `_`, so the template is never registered live.

### Registration and tool discovery

`server.py` builds one `FastMCP` instance, adds one provider per
module directory (`LazyModuleProvider` when the catalogue lists the
module, else `ModuleProvider`; both discover every `@tool`/`@resource`/
`@prompt`-decorated function, recursing into submodule subfolders —
confirmed working for the `statcan/{wds,sdmx,rdaas}/` split), and adds
`AnnotatedBM25SearchTransform`. The practical effect: the server exposes only
three tools directly, `search_tools`, `call_tool` and `plan_query`
(kept visible through the transform's `always_visible` list) — every
other tool is discovered by natural-language query through
`search_tools` and invoked through `call_tool`. Don't design a new tool assuming a
client sees it in a flat list; write its docstring so it's findable.

Startup does not import module code. `src/maplestats_mcp/tool_catalogue.json`
holds every tool's listing (name, title, docstring, input and output
schemas, annotations), and a module listed there gets a
`LazyModuleProvider`: `tools/list` and `search_tools` read the catalogue,
and the module's `tools.py` files are imported the first time one of its
tools is resolved (a `call_tool`, or `plan_query`); its `resources.py` and
`prompts.py` on the first resource or prompt request. A module missing
from the catalogue, or every module when the file is absent, loads at
startup as before. **Regenerate the catalogue whenever a tool is added,
removed or renamed, or its docstring, parameters or return model change:**

```bash
uv run python scripts/build_tool_catalogue.py
```

`tests/test_tool_catalogue.py` fails while the file is stale. The file holds a
schema definition that several tools share word for word (`Provenance` is in
every output schema) once, under `"defs"`, with `{"$shared": key}` in its place
in each tool's `$defs`; `catalogue.read_catalogue()` puts them back, so read the
catalogue through it, not with `json.load`, whenever you need a schema. A tool that
a module defines only under a setting (`statcan_pumf_tabulate` with
`MAPLE_PUMF_TABULATE`) also needs an entry in `catalogue.TOOL_SWITCHES`;
the same test fails without it. Code that needs a tool's module should call
`catalogue.tool_module(tool)`: listed tools have no `fn` until loaded.

A tool in a geospatial module (ArcGIS, WFS, OGC API, boundaries, geocoding) also has a
class in `gis_profile.py`: PURE (geometry, a layer, a grid or geocoding is the product;
`MAPLE_GIS=0` hides it) or HYBRID (rows or figures from a map service; never hidden).
`tests/test_gis_profile.py` fails for a tool of those modules with no class, and for any
text the statistics-only profile still shows that names a PURE tool (the server
instructions, a module description, a docs page, a plan): add a cut for it in
`gis_profile.py`. The default profile never changes: keep every cut to the words that name
the hidden tool.

The hosted server has a second, short server at `/chatgpt/mcp` (`chatgpt.py`), for
ChatGPT's directory: OpenAI wants every operation listed as its own tool and refuses a
search tool with a generic executor. It lists `chatgpt.TOOLS` and can run nothing else. A
change to one of those tools' descriptions that names an unlisted tool fails
`tests/test_chatgpt_profile.py`: add an edit in `_DESCRIPTION_EDITS`. A tool added to the
list needs a new review by OpenAI.

A third server at `/chatgpt/full/mcp` lists every tool, with short descriptions and schemas
built from the catalogue (`chatgpt.full_profile`); a new tool appears there by itself. Its
first sentence and first 350 characters are what ChatGPT reads, so a description must say what
the tool does before anything else. `plan_query` and `read_tool_guide` only advise there; never
add a tool to a ChatGPT profile that runs another one by name.

### Response contract

Every tool's return type annotation is a Pydantic `BaseModel` (never
a plain `dict`). Confirmed directly against the installed `fastmcp`
version: when the return type is a `BaseModel`, FastMCP derives
`outputSchema` from its JSON schema and populates `structuredContent`
from the returned instance automatically. **Just `return SomeModel(...)`
— do not hand-build an envelope dict.**

Every response model embeds a `provenance: Provenance` field
(`shared/models.py`) built via `shared/envelope.py::make_provenance()`
— source name, URL, query timestamp, and (where known) as-of date,
freshness, coverage, and limits.

**Errors are raised, never returned.** Raising a plain exception from
a tool propagates as a real MCP `isError: true` result with the
exception message as content — confirmed via an in-memory client call.
Use the typed exceptions in `shared/errors.py` (`InvalidInput`,
`NotFound`, `UpstreamError`, `UpstreamUnavailable`, `DataLocked`) via
`shared/envelope.py::raise_error()`. **Never return a dict shaped like
an error** (`{"error": "..."}`) from a tool — that looks like a
success to a client checking `isError`.

## Three things that look removable and are not

1. **`http2=True` in `shared/http.py`'s client.** Diagnosed live
   against `statcan.gc.ca`: a plain `httpx`/`httpcore` client's
   default (`http2=False`) sends a TLS `ClientHello` whose ALPN
   extension offers only `"http/1.1"`, and something on StatCan's
   network path blocks exactly that fingerprint. The connection still
   negotiates and transacts over HTTP/1.1 either way — `http2=True`
   only changes what's *offered* during the handshake. Removing it
   reintroduces a real, silent connection failure to this project's
   primary data source. `h2` is a pinned dependency because of this,
   not an optional extra.
2. **`shared/json_utils.py::list_or_empty()`.** `dict.get(key, [])`
   only applies its default when `key` is *absent* — several
   government JSON APIs send the key with an explicit `null` instead
   (confirmed live: StatCan WDS's `surveyCode`/`subjectCode` on some
   cubes). Use `list_or_empty(obj, key)` for any list-typed field
   pulled from an external API, not a bare `.get(key, [])`.
3. **`tzdata` as a pinned dependency.** Windows Python has no system
   IANA timezone database — `zoneinfo.ZoneInfo("America/Toronto")`
   raises `ZoneInfoNotFoundError` without it. Needed wherever a client
   computes "today" in a source's own reference timezone rather than
   the host machine's local time (see `wds/client.py`'s
   `get_changed_cube_list`).

## A lesson from auditing the StatCan module after it "worked"

The initial build exercised only 2 of 32 StatCan tools against the
real API before being called done (the rest were unit-tested against
hand-written mock fixtures). A later pass that actually called all 32
tools live found **9 more real bugs** the mocks had no way to catch,
because the mocks were shaped by the same assumptions that were wrong:
wrong field names for 4 of 10 `getCodeSets` categories, a footnote
field assumed to be `list[str]` when it's really a list of objects,
two WDS methods needing a request body shaped differently than every
other WDS POST method, two methods with opposite date-parameter
requirements from what was assumed, an RDaaS filters endpoint
returning a list where a dict was assumed, and 404/406 responses
propagating as raw `HTTPStatusError` instead of the typed errors they
were supposed to become.

**The rule this leaves behind:** before considering any client.py
done, write a throwaway script that calls every function it exports
against the real API with realistic arguments — not just the 1-2 a
smoke test happens to cover — and read every failure. A clean
`pytest` run against mocks you wrote yourself only proves the code
does what you assumed the API does; it cannot catch a wrong
assumption shared by the code and its tests.

## Adding a new source module

1. Copy `modules/_example/` to `modules/<source>/`, rename functions
   and constants.
2. Research the real API against live responses where possible —
   field names in this codebase are verified against actual payloads,
   not guessed from documentation prose (see the `statcan` submodules'
   docstrings for what that verification looks like and why it
   mattered: several real fields differed from published specs).
3. Write typed Pydantic models in `schemas.py` for every distinct
   response shape, each embedding `provenance: Provenance`.
4. Write `client.py`: use `shared/http.py`'s `api_get`/`api_post`/
   `get_raw` (never a bare `httpx` call; when a source genuinely needs
   its own cookie jar, redirect following, or `http2=False`, create its
   client with `shared/http.py::new_client()`, not `httpx.AsyncClient`), `shared/rate_limiter.py`'s
   `get_limiter(source, rate, capacity)` for the source's documented
   rate limit, and `shared/cache.py`'s `cached_fetch` for anything
   cacheable. Raise typed errors; never return error-shaped dicts.
5. Write `tools.py`: one `@tool` per client function (exception: client
   functions that return the same model and differ only in how the input
   is given, like `wds_get_series_info` taking a vector id or a product
   id plus coordinate, share one tool with an argument that picks the
   form; never merge tools with different return models, since a Union
   return makes FastMCP wrap the output under `result`), each with a
   `lang: Literal["en", "fr"] = "en"` parameter and a docstring
   containing `Use for:`, `Keywords:` (8+ keywords), and `Mots-clés :`
   (a French equivalent set of 8+ terms, not a literal word-for-word
   translation — real French search terms a francophone user would
   type) lines — this is what `BM25SearchTransform` indexes on for
   discovery, and `Mots-clés :` is what lets a French-language query
   find the tool at all.
6. Add `__tests__/test_client.py` using `pytest-httpx`'s `httpx_mock`
   fixture (it mocks httpx at the transport level, including
   module-level singleton clients — confirmed working here). Cover
   real-world quirks the live API actually has, not just the happy
   path.
   Keep it short: one test per way the module could return a wrong
   figure, leak a secret or break a source's terms. Write none for
   wording, French text, number format, argument errors or small
   ranking changes, and no parametrized list longer than three cases
   unless each case is a figure. A bug fix gets at most one test.
7. Add live steps for every tool to `scripts/smoke_test_modules.py`
   (or write a dedicated `scripts/smoke_test_<module>.py`), and run
   them. `tests/test_live_coverage.py` fails for a module with
   neither, and for any tool that no step and no client call in the
   module's own script reaches: the Earthquakes Canada module passed
   all its mocked tests while every live call failed.
8. Add the module to `SOURCES` in `scripts/build_site.py` (display
   name in English and French, level, provinces), and a `FAMILIES`
   title for each sub-API folder. The website's tool atlas is generated
   from the registry, but these labels are not in it;
   `tests/test_site.py` fails when one is missing. A new portal in the
   CKAN, ArcGIS Hub or Socrata families needs its province in
   `PORTAL_PLACES` there too.
9. Regenerate the tool catalogue (`uv run python
   scripts/build_tool_catalogue.py`) and commit `tool_catalogue.json`. If you
   removed or reshaped an existing tool, say so in a changelog fragment (see
   "Changelog" and "Breaking changes to the tool surface").
10. Add a changelog fragment for the new source (see "Changelog").
11. Run the full gate below before considering it done.

## Development commands

```bash
uv sync                          # install
uv run ruff check src tests scripts  # lint
uv run ruff format src tests scripts  # format
uv run pyright                   # type check — must be 0 errors
uv run pytest                    # unit tests, all mocked, no network
uv run pytest -n 4 --dist loadfile   # the same in parallel (pytest-xdist), as CI runs it
uv run python scripts/build_tool_catalogue.py   # after any tool change (see Registration)
```

The root `conftest.py` removes tenacity's retry backoff and the
per-source rate-limit waits in tests (retry counts and rules are
unchanged), and empties the response and file caches before each test,
which keeps the mocked suite fast and independent of test order. Don't
add real `sleep`s to tests to compensate.

On 2026-10-03 the whole suite took about 2.5 minutes in one process and
about 1 minute with 4 workers. More workers than about 4 or 8 is slower
on Windows, because every worker imports the whole server (about 13 s).
Expensive setup belongs in a module-scoped fixture: `tests/test_site.py`
builds the website once, and the discovery tests ask every query over one
client session. Keep tests independent of order (each one mocks or
resets the module-level state it reads), so a run with
`uv run --with pytest-randomly pytest` passes too.

The `ocr` extra (pypdfium2) and the system's `tesseract` program, with its
English and French data, are not part of a default install, like `semantic`.
`shared/ocr.py` imports pypdfium2 only when a page is read, so the server and
every other test run without them. The unit tests of `shared/ocr.py` and of the
StatCan reader's OCR path replace the render-and-read step with canned text and
a fake child program. The tests marked `ocr` (`tests/test_shared_ocr_engine.py`)
read a scan built in the test with the real engine; run them with
`uv sync --extra ocr` and `uv run pytest -m ocr` (set `TESSDATA_PREFIX` when the
language data are not where tesseract looks). They skip without the extra, the
program or the data; CI's `ocr` job installs all three and sets
`MAPLE_REQUIRE_OCR=1` (`conftest.py`), which turns a skip there into a failure.

`polars` is in the `dev` group: the tests that run the Python scripts
`reproduce_code` writes and compare them with the tools' own output
(`tests/test_reproduce*.py`) import it with `pytest.importorskip`, and they skipped
in every CI job while it was in no group. CI's main and production-Python jobs set
`MAPLE_REQUIRE_POLARS=1` (`conftest.py`), which turns a skip for want of polars into
a failure, as `MAPLE_REQUIRE_OCR` does for the ocr tests.

### Changelog

**Do not edit the Unreleased section of `CHANGELOG.md`.** Each change
that belongs in the changelog adds one file, `changelog.d/<slug>.md`
(lower case, digits and hyphens), with one or more Keep a Changelog
sections (`### Added`, `Changed`, `Deprecated`, `Removed`, `Fixed`,
`Security`) and their entries, written as they will read in the release
notes; `changelog.d/README.md` has an example. Parallel pull requests
used to conflict on that section every time, and the second one to merge
needed a rebase and a second CI run. `tests/test_changelog.py` fails on a
malformed fragment or an entry added under Unreleased. To see the next
release's notes:

```bash
uv run python scripts/build_changelog.py --preview
```

### Breaking changes to the tool surface

`tests/test_tool_surface.py` compares `tool_catalogue.json` with its
version at the merge base of `HEAD` and `origin/main`, through
`scripts/check_tool_surface.py`, and sorts the differences into breaking
changes (a tool or parameter removed or renamed, a type narrowed, a
required parameter added, an output field removed, made nullable or no longer required
without gaining a default), additive ones, and others (titles, annotations, defaults, anything it
cannot name). Docstrings and schema descriptions are left out. **A
breaking change needs a changelog note:** the test fails until every
tool with one is named in a `changelog.d/` fragment (or under Unreleased
in `CHANGELOG.md`), saying what replaces it; a `` `prefix_*` `` in backticks covers a family, as 0.4.0's
removal of `statcan_census_tables_*` should have been noted. To see the
whole classified list:

```bash
uv run python scripts/check_tool_surface.py              # against origin/main
uv run python scripts/check_tool_surface.py --base v0.11.0
```

The test skips where there is no history to compare with (an sdist, a
shallow clone). CI fetches the full history and sets
`TOOL_SURFACE_REQUIRED=1`, which turns that skip into a failure.

`pyproject.toml` caps `fastmcp` at the newest minor the suite has passed
on (`<4.3`, set on 2026-10-28 after the suite and pyright passed on 4.1.4
and 4.2.0a1). The server uses only public fastmcp APIs, plus the provider
hooks fastmcp documents for overriding (`_list_tools`, `_get_tool` and
their resource and prompt counterparts, in `LazyModuleProvider`). Keep it
that way: `search_tools` and `call_tool` are built in `server.py` from the
public Transform hooks (`transform_tools`, `get_tool`, `get_tool_catalog`)
and the BM25 index is `shared/search.py`'s own, because overriding
`BM25SearchTransform`'s private methods and fastmcp's tokenizer is what
held the cap below 4.2. `tests/test_fastmcp_api.py` fails, naming the hook,
when fastmcp moves one of those hooks, and fails on any private
(underscore) fastmcp import under `src/`.
`.github/workflows/fastmcp-latest.yml` runs pyright and the suite weekly
(and on demand) against the newest `fastmcp` release, past the cap. It
never blocks a merge (`continue-on-error`); a failure shows as "Newest
FastMCP: FAILED" in the run summary with an error annotation. Raise the
cap only after that job passes on the new minor, then run `uv lock`.

**Before merging a change touching a client.py**, also run that module's
own live steps — mocked tests cannot catch a real API's actual quirks
(they proved this twice already: the ALPN/TLS issue and the
null-vs-absent-list bug above were both only found by hitting the
real API):

```bash
uv run python scripts/smoke_test_<module>.py           # where the module has its own script
uv run python scripts/smoke_test_modules.py <module>   # otherwise; several names may follow
```

`<module>` is the module's folder name, the first argument of its `Step`s in
`smoke_test_modules.py`; with no name that script runs every module's steps. The
StatCan sub-APIs have `smoke_test_statcan_<name>.py` scripts. A run that ends
`SKIPPED` (exit code 75) met an upstream outage and is not a pass: read its `SKIP`
lines and run it again later.

`scripts/smoke_test.py` is not that check for other sources: it calls StatCan's
WDS tools only. `scripts/verify.ps1` is the whole release gate, not a per-change
check: it installs from the lock, runs ruff, pyright and the full mocked suite,
then every `smoke_test*.py` script through `scripts/_run_smoke.py` (which, like
`smoke.yml`, reports exit code 75 as skipped, not failed), and last builds the
Docker image and checks its health if Docker is installed.

## Releasing

On a `release/<version>` branch:

1. Set the version in `pyproject.toml`, `src/maplestats_mcp/__init__.py`
   and both places in `server.json`, then run `uv lock`
   (`tests/test_release.py` checks that those four versions agree; CI's
   `uv sync --locked` fails on a stale `uv.lock`).
2. Write the changelog: `uv run python scripts/build_changelog.py
   --version <version>` moves every `changelog.d/` fragment (after
   anything left under Unreleased) into a `## [<version>] - <date>`
   section, dated today in UTC unless `--date` says otherwise, and
   deletes the fragments. Read the result and add a lead paragraph under
   the heading if the release needs one.
3. Update the `--base` tag in "Breaking changes to the tool surface"
   above, run the full gate and merge the pull request.
4. Tag the merge commit `v<version>` and push the tag:
   `.github/workflows/release.yml` publishes to PyPI, the MCP Registry and
   GitHub Releases, once CI's run on that commit has succeeded (it waits up
   to 45 minutes for that run to finish). Where tags cannot be pushed (a
   cloud session's git proxy), run that workflow by hand on `main` with the
   version instead; it creates the tag after the gate passes.

## Website

`site/` holds the website's templates and assets;
`scripts/build_site.py` renders them into `build/site/` (gitignored),
English at the root and French under `fr/`, and
`.github/workflows/pages.yml` rebuilds and publishes it after every
push to `main` that passes CI, and twice each weekday, from the newest
commit that passed (it runs on CI's `workflow_run`, which has no path
filter). The tool atlas, the counts,
the worked examples and the search index come from the running server,
so there is nothing to update by hand when a tool changes. The search
in the page is the server's own BM25 index shipped as JSON, with the
query tokenizer ported to `site/assets/site.js`; if you change
`shared/search.py`, change `tokenize()` there to match
(`tests/test_site.py` checks the Python side against `search_tools`).

The case-studies page (`site/cases.html`) is the exception to "nothing
by hand": its charts are drawn from calls recorded by
`scripts/capture_cases.py` into `site/_data/cases/*.json`, so the build
never depends on an upstream. Re-run that script to refresh them (the
PUMF case downloads a ~170 MB file). The charts are inline SVG from
`scripts/site_charts.py`, styled and animated by `site/assets/charts.css`
and `site/assets/charts.js`. A `<case>_fr` capture (the same call with
`lang="fr"`) replaces `<case>` on the French page, for tools that answer
in French.

The FAQ's answers on publishers' terms and data licences
(`site/faq.html#terms`, `#licences`) and the README's "Not covered"
paragraph are also written by hand: update them, in both languages on
the site, when a source is not built or removed, or when a new source
carries its own reuse conditions.

French pages must read as French. The build spaces French punctuation
itself (`french_typography()`: a narrow no-break space, U+202F, before
`; ? ! %`, and a no-break space, U+00A0, before `:` and inside « »), so
write templates with plain spaces. Text the server has
only in English (tool docstrings) goes on a French page inside a
`lang="en"` element; the planner's plan and `reproduce_code`'s notes are
asked for with `lang="fr"` and shown in French;
`tests/test_site.py` fails on English outside one.

```bash
uv run python scripts/build_site.py
uv run python -m http.server --directory build/site 8080
uv run python scripts/check_site_links.py --external   # live check of outside links
```

`tests/test_site.py` checks the internal links (pages, assets and
`#ids`) of every build; the external check needs the network, so it is a
script to run by hand after editing a page's links.

## Style

- `snake_case` everywhere; module-prefixed tool names (`wds_*`,
  `sdmx_*`, `rdaas_*`).
- Docstrings on tools always have `Use for:`, `Keywords:`, and
  `Mots-clés :` lines.
- `search_tools` ranks tools by the words of their descriptions, so every word
  pulls questions toward the tool. A tool for a foreign source points to Canadian
  tools by prefix (`boc_`, `wds_`), never by agency name, and says "Canada" at
  most twice; a `*_list_*` tool describes the listing and leaves place names to the
  search tool it serves; a pointer to another table names it by number, not by the
  topic words of the questions it should not take; and a Canadian source carries
  the everyday words people use for its own series, in both languages
  (`tests/test_tool_descriptions.py`; tests/discovery_benchmark/baseline.md,
  "Description rules"). Keep a description near the catalogue's average length (about
  160 words): a long one loses on every question it should win.
- Comments explain *why*, not *what* — especially for anything ported
  from or verified against a live API response; state what was
  confirmed and how, so a future edit doesn't silently regress a
  fix for a real quirk.
- `SERVER_INSTRUCTIONS` in `server.py` is sent to every client on
  every session: keep it a short routing index (add the new prefix to
  it), and put per-source detail in tool docstrings, the module's
  `MODULE_DESCRIPTION` (surfaced by the generated `docs://catalogue`),
  or a `docs://` resource.
- A source that needs a session warm-up (a cookie set by an earlier
  request) must also detect a *lost* session on every response, not
  only warm up once per process: server-side sessions expire, and
  these portals answer an expired session with a normal-looking page
  (an empty form, an unfiltered listing), not an error. Re-warm once
  and retry, then raise — never return or cache that page as a result.
  See `statcan/reference`, `statcan/surveys`, and
  `elections_financial_returns` for the pattern.
- No CLI companion yet (deferred by design).

## Acknowledgments

See [`README.md`](README.md#acknowledgments).
