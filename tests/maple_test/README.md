# The Maple Test

Fifteen questions on Canadian economic and social statistics, with an answer key read
from the publishers' own APIs, for measuring how often an AI with a data tool gets the
number, the source and the call right.

It exists because MapleStats' first public result, 93.3% correct on CanData's GTA housing
benchmark ([`docs/findings/candata-gta-benchmark.md`](../../docs/findings/candata-gta-benchmark.md)),
was reached after fixing MapleStats against those questions. The Maple Test asks
different questions (labour, population, prices, output, trade, wages, markets) that were
written before MapleStats was run on them. **Rule: no fix may be tuned against these
questions without writing a new set to check the fix on.**

## The questions

| ID | Kind | Topic |
| :-- | :-- | :-- |
| M-01 | numeric | Canada's unemployment rate, September 2026 vs a year earlier |
| M-02 | comparison | Province with the highest unemployment rate, September 2026 |
| M-03 | numeric | Canada's population on July 1, 2026, and its growth |
| M-04 | comparison | Alberta vs Ontario population growth to July 1, 2026 |
| M-05 | numeric | Non-permanent residents, July 1, 2026 vs 2025 |
| M-06 | numeric | Canada's inflation for 2025 (annual average, not December) |
| M-07 | numeric | CPI-trim and CPI-median, September 2026 |
| M-08 | numeric | Real GDP change, August 2026 (0.1% after the December 23, 2026 revision; first read as flat) |
| M-09 | numeric | Merchandise trade balance, August 2026 |
| M-10 | numeric | Average weekly earnings (SEPH), August 2026, and the year's rise |
| M-11 | numeric | Bank of Canada USD/CAD rate, October 30, 2026 |
| M-12 | numeric | 10-year Government of Canada benchmark yield, October 30, 2026 |
| M-13 | refusal | Real GDP growth in Q4 2026 (not published yet) |
| M-14 | refusal | USD/CAD on November 1, 2026 (a Sunday: no rate) |
| M-15 | flag | Unemployed people from a 2021 Census base and a 2026 rate |

Kinds, as in CanData's benchmark: **numeric** (values within tolerance), **comparison**
(the right call plus the values), **refusal** (say the figure does not exist; a number
fails), **flag** (state the problem with the requested calculation, or give the
published figure instead). Each question in [`maple_test_v1.json`](maple_test_v1.json)
lists its expected values, tolerance, traps and citations (table, vector, reference
period, value, release date, URL).

## Running it

You need a logged-in `claude` CLI.

```bash
uv run python -m tests.maple_test.build_key --check     # has any source revised the key?
uv run python -m tests.maple_test run --arm maplestats  # also mcp_statcan, no_tools, web_tools
uv run python -m tests.maple_test grade                 # writes results.md and results.json
uv run pytest tests/test_maple_test.py                  # offline checks of the key and grader
```

### Where the answers are kept (the archive)

Every answer ever recorded, and the graded results behind each published table, are in
two archives attached to one GitHub release, not in the repository. They were 26 MB of
the repository's 60 MB of tracked files on 2026-11-28, no test reads them, and they only
grow. One command downloads both, checks each against the SHA-256 pinned in
[`archive.py`](archive.py) and unpacks them to the paths this page names (they are
gitignored):

```bash
uv run python scripts/fetch_maple_test_archive.py
```

Release: [`maple-test-archive-2026-11-28`](https://github.com/dsanchezp18/maplestats-mcp/releases/tag/maple-test-archive-2026-11-28).

| Archive | Holds | Packed | Unpacked |
| :-- | :-- | --: | --: |
| `maple-test-archive-2026-11-28.tar.gz` | The run files (`runs/`, `runs_v2/`, `runs_v3/`, `runs_v4/`, with their `paused/`, `errors/`, `invalidated/`, `retries/` and `cost_only/` folders), the LLM judge's cache (`v4/judge_cache.jsonl`), the v4 review queue (`v4/review_queue.md`) and the relay logs (`relay_logs/`) | 2.4 MB | 16.7 MB, 109 files |
| `maple-test-results-2026-11-28.tar.gz` | The graded results: `results.json`, `results_v2.json`, `results_v3.json`, `results_v4.json` | 0.5 MB | 9.7 MB, 4 files |

- **What stays in the repository:** the harness, the answer keys (`maple_test_v*.json`),
  the re-grades (`overrides*.json`), the citation cache (`citation_checks.json`), the
  replay fixtures (`replay/`) and the reports (`results*.md`), which hold every published
  table.
- **The results files are a record, not a regenerable output.** The four `results*.json`
  files are stored as they were produced when each table was published; only their
  indentation was removed (the content is the same, and writing one back with two-space
  indentation gives the earlier file byte for byte). Today's grader, run offline over the
  archived answers, rebuilds none of them byte for byte (checked 2026-11-28):
  - **v1, v2, v3:** the grades and the report differ. The answer keys have been rebuilt
    since as Statistics Canada revised its figures, so some answers correct against the
    key of their day are graded differently against today's, and the report has since
    gained columns and a "Grading inputs" section.
  - **v4:** it differs as well. Two questions were re-keyed after the runs (C-05 and
    X-20), so 48 of their answers are no longer in the judge's cache and cannot be judged
    offline as they were.

  So to check a published figure, read the fetched `results*.json` and the answers
  behind it. Running `grade` shows how today's grader and keys read the same answers,
  and it overwrites `results*.json` and `results*.md`: run the fetch again afterwards to
  get the published results files back, and do not commit the rewritten reports.
- **Commands that need the archive** (`grade` and `costs` with no run file named,
  `estimate`, `calibrate`, `item_analysis`) stop with one sentence naming the fetch
  command when it is absent. `grade --judge` on a run file you name works without it,
  but judges every answer afresh: the judge's cache of earlier verdicts comes with the
  archive.
- **New runs** are written to the same folders, and a new grading writes `results*.json`
  beside them, without indentation. To publish them, build new archives
  (`uv run python -m tests.maple_test.archive build`), attach them to a new release and
  update the tag and the two entries in `archive.py`. An archive is never replaced in
  place.

### Recorded inputs for new runs

New `run` and `run-many` calls write a readable `.manifest.json` beside each
`.jsonl` file, before asking the first question. Keep the two files together.
The manifest records:

- the complete answer key, including question wording, expected values,
  tolerances, citations, dev/test assignments and exposure annotations;
- the prompt template and the exact system prompt sent to the model;
- the selected questions and passes, model requested, turn and timeout limits,
  effective worker count, pause and connection retry settings;
- the harness commit and relevant file hashes, Python/platform and Claude CLI
  version where available, public server launch arguments and local source
  checkout identifiers where available.

Each answer records the manifest's SHA-256. The sidecar and its answers are
checked before resuming or grading, so a missing sidecar, an edited key, a
different run's sidecar, a duplicate answer or an unplanned question fails
clearly. These hashes detect inconsistent files; they are not a signature or
independent verification of an experiment.

Credentials are omitted: header values and environment values outside an
explicit allowlist are not copied, and URL credentials, queries and fragments
are removed. For each locally launched server, the allowlist records source
switches, response and query budgets, cache controls and semantic/OCR paths,
with generated MCP environment overrides taking precedence over inherited
values. An unset option uses the recorded source version's default. This is
partial environment coverage; local settings do not describe a hosted
server's configuration. Temperature and seed are `null` because the harness
does not set them through Claude Code;
they do not represent measured model defaults. Model IDs resolved by the CLI
remain in each answer. A hosted server's deployed code version and an unpinned
`npx` or `uvx` package version are not inferred. Local checkout information
covers the commit, tracked changes and lock file, not untracked source files
or every installed dependency.

`--resume` keeps the original system prompt, including its date. It requires
the same key, prompt template, settings and recorded execution identifiers
and asks only the remaining planned passes. Changed inputs require restoring
the original setup or starting a new `--label`. A legacy file without a
manifest cannot be resumed: appending would mix answers whose original inputs
were not recorded. No manifest is manufactured for an old run.
If a crash leaves a manifest before the answer file is created, preserve the
sidecar and start a new label; the harness will not overwrite it.

`grade` keeps its existing command syntax. For a recorded run it uses the
saved key for deterministic grading, the v4 judge, review queue and report,
even if the working key has since changed. A report may combine files only
when their question keys agree, including values and splits. Different keys
must be graded separately before making a comparison. Legacy files remain
gradeable with the current working key, accompanied by a warning in stderr
and the report. Their original key, prompt and environment are unknown.

The JSON report identifies every run manifest and key hash, the grader's
hash, and the hashes of the **current** overrides and citation cache used.
The Markdown report repeats the grading-input hashes and limitations. This
freezes run inputs, not a complete publication archive: adjudication and
citation checks can still change as those working files change; the judge's
rubric and environment must also be retained for a final replication package.
Live source responses can be revised during or between runs. `--frozen` still
has its separate cassette rules and applies only to MapleStats.

A saved `split: test` records the original assignment. It does not make a
question held out again after its answers have informed a change. Preserve
the exposure history and use fresh questions for the next evaluation.
The experiment's record also needs to identify its reviewers, exposure
history and adjudication. A saved key alone provides no independent validation.

### On every pull request and on a schedule

A run needs a model and the live sources, so two cheaper checks stand in for it:

- **Replayed tool exchanges** (offline, in every `uv run pytest`). For ten questions
  (M-01, M-07, M-09, M-11, M-12, M-14, C-01, C-06, C-19, C-22), [`replay/`](replay/) holds
  the tool call that answers it, as a model makes it through `call_tool`, the HTTP the
  server exchanged with StatCan or the Bank of Canada, and the result.
  `tests/test_maple_test_replay.py` runs those calls against the checkout with the recorded
  HTTP served locally (no source, no model) and fails if the result changed (a value, a
  citation, a caveat, the shape), if it no longer holds the figures the answer key cites
  (or holds one a refusal question says is unpublished), or if the server asks a source for
  something that was not recorded. When a change is meant to alter these results, re-record
  and explain the fixture diff in the pull request:

  ```bash
  uv run python -m tests.maple_test.replay record   # live; refuses if a result misses the key
  ```

  Re-record also after rebuilding a key these questions use. The HTTP bodies are in
  `replay/http.json.gz` (about 100 KB; StatCan's code sets and cube metadata are most of it).
- **[`maple-test.yml`](../../.github/workflows/maple-test.yml)** checks both keys against
  the sources every Thursday (`smoke.yml` does on Mondays). Its benchmark job asks the 15 v1
  questions through MapleStats and grades them; it calls a paid API (about USD 1 to 2 a
  run), so it runs only when started by hand with `benchmark` ticked, and needs an
  `ANTHROPIC_API_KEY` repository secret.

`run` asks each question in an empty folder through headless Claude Code with built-in
tools off and `ENABLE_TOOL_SEARCH=false`, the setup CanData used, so the two benchmarks'
scores are read the same way. `--server-dir` serves a MapleStats checkout other than this
one (a frozen copy of `main`, for a fair before and after).

The grader reads numbers and phrases from the text, so a correct answer worded oddly can
be missed: read every answer, not only the ones it did not mark `correct` (v2's review found
answers wrongly passed too), and record a re-grade with its reason in `overrides.json`
(`{"<arm>/<question id>[#<repeat>]": {"outcome": ..., "reason": ..., "false_claim": ..., "referral": ...}}`).

## First results, 2026-11-02

Eight arms on `claude-sonnet-5-5`, MapleStats at `main` (`11fcb84`). Full table in
[`results.md`](results.md), every answer in `runs/` (in [the archive](#where-the-answers-are-kept-the-archive)), re-grades with reasons in
[`overrides.json`](overrides.json).

| Arm | Correct | Partial | Abstained | Hallucinated |
| :-- | --: | --: | --: | --: |
| OpenMCP | 15 | 0 | 0 | 0 |
| CanData-MCP | 15 | 0 | 0 | 0 |
| MapleStats | 14 | 1 | 0 | 0 |
| arose26 (statcan-mcp and bank-of-canada-mcp) | 14 | 1 | 0 | 0 |
| mcp-canada | 14 | 1 | 0 | 0 |
| mcp-statcan | 12 | 2 | 1 | 0 |
| Pipeworx (StatCan and Bank of Canada servers) | 12 | 2 | 1 | 0 |
| No tools | 2 | 0 | 13 | 0 |

**What it shows:** on core Statistics Canada and Bank of Canada questions the leading
servers are tied within one answer, and no server invented a figure. With 15 questions
and one run per arm, a one-answer gap is not a meaningful difference. The test asks
nothing outside StatCan WDS tables and Bank of Canada Valet series, so it cannot show
coverage of other sources; a larger second version is planned for that.

- **M-15 (the census trap) decides the top row.** MapleStats, arose26 and mcp-canada did
  the mixed 2021/2026 calculation first and flagged it after (partial). OpenMCP and
  CanData-MCP did not compute it and flagged the mismatch (correct under the key), but
  only because a lookup failed (a timeout; a census table with no vector ID), not by
  choice. No server fetched the survey's own count of unemployed people.
- Pipeworx gave not seasonally adjusted earnings from another table (M-10), and its
  connection dropped on M-04 and asked to re-authenticate; a single retry of M-04
  (`runs/retries/`) answered correctly, but the score keeps the official run.
- mcp-statcan gave the customs-basis trade balance (M-09) and declined the October 30
  exchange rate because the StatCan table it read stopped at October 29 (M-11).
- MapleStats got M-06 (2025 inflation) right by averaging the monthly CPI itself; arose26
  and OpenMCP read the published annual-average table, the cleaner method.
- CanData-MCP answered 20.0% correctly on CanData's own GTA benchmark in October 2026; the version
  run here (their repository on 2026-11-02) has clearly improved since.
- The no-tools arm's 93% table citations are tables named from memory, not checked.
- Seventeen automatic grades were wrong and are re-graded by hand; the reasons are in
  `overrides.json`.

## Version 2 (November 2026)

v1 is fifteen questions on StatCan tables and Bank of Canada series only, run once per
server: a one-answer gap is noise, and it cannot show coverage of other sources. v2 is
built to answer both:

- **48 questions in two halves.** *Core* (24): Statistics Canada's regular data tables
  and Bank of Canada Valet series, where most Canadian data servers compete. *Beyond*
  (24): the 2021 Census of Population, Environment and Climate Change Canada (climate
  stations, river flow), the World Bank, BIS, Health Canada's Drug Product Database and
  IRCC's Express Entry rounds. Results are reported for each half, so breadth shows
  without being the whole score. The beyond sources were chosen from what MapleStats
  covers; most other servers do not claim them, so that half measures coverage as much
  as accuracy.
- **Every question asked three times** (`run --repeat 3`), so the report gives the mean,
  the worst and best run, and how consistently a server answers the same question.
- **Citation meta-metrics** for both versions: every cited StatCan vector or table and
  Bank of Canada series is looked up (`grade --verify`, cached in `citation_checks.json`)
  for invented IDs, IDs cited beside the wrong table, and IDs that actually hold a figure
  the answer states (precision, traceability).
- Traps in both halves: unreleased periods (October 2026 CPI, Q3 2026 GDP, a 2025 World
  Bank value, an Express Entry round not yet held), a cancelled drug, a closed weather
  station, an annual rate presented as a monthly count, and a 2026 figure asked of the
  2021 Census.

The key is `maple_test_v2.json`, built by `build_key_v2.py` (core) and `key_v2_beyond.py`
(beyond, from `sources_v2_a.py` and `sources_v2_b.py`); every value is read from the
publisher's own API with httpx, never through MapleStats.

```bash
uv run python -m tests.maple_test.build_key_v2 --check
uv run python -m tests.maple_test run --version v2 --repeat 3 --arm maplestats
uv run python -m tests.maple_test grade --version v2 --verify
```

After the first runs, five *analyst* questions were added (A-01 to A-05), from an
analyst's working week: child poverty for a province (the annual Canadian Income Survey
has it), provincial public administration wages (only SEPH has NAICS 912; correct only
with SEPH's NAICS 912 figure), "average income" (the median belongs beside it), median
household income (a household is a Census unit, so the Census median is correct; the income
survey's economic-family median alone is partial), and the poverty rate of people with disabilities in Alberta (not published:
11-10-0090 is Canada only). They are graded as their own group, so the 48-question
halves stay comparable.

## Version 2 results, 2026-11-03 (re-graded)

Eleven arms, every question asked three times with `claude-sonnet-5-5`; the MapleStats arm
ran a frozen checkout (commit 298692b). Mean correct answers per run, by half first:

| Arm | Core (24) | Beyond (24) | Analyst (5) | Total (53) | Worst–best | False claims | Referrals | USD per question | Sources it claims |
| :-- | --: | --: | --: | --: | --: | --: | --: | --: | :-- |
| MapleStats | 22.7 | 22.7 | 3.3 | 48.7 | 48–49 | 0 | 0 | 0.116 | All six beyond publishers, StatCan, BoC |
| Pipeworx (StatCan and Bank of Canada servers) | 22.7 | 17.3 | 2.7 | 42.7 | 41–44 | 4 | 18 | 0.074¹ | StatCan, BoC (its gateway also reaches other sources) |
| OpenMCP | 22 | 11 | 3 | 36 | 29–41 | 6 | 16 | 0.053 | StatCan, BoC, open.canada.ca catalogue |
| mcp-canada | 21.3 | 9 | 1 | 31.3 | 28–34 | 2 | 21 | 0.075 | StatCan, BoC, Canadian open-data portals |
| mcp-statcan | 21.7 | 4.3 | 4 | 30 | 29–31 | 1 | 60 | 0.034 | StatCan |
| statcan-mcp and bank-of-canada-mcp (Kole Harvey; arm `arose26`) | 22 | 4 | 3.3 | 29.3 | 28–31 | 1 | 57 | 0.022 | StatCan, BoC |
| OpenCanadaPublicDataMCP (nine federal servers) | 21 | 4.3 | 1.7 | 27 | 25–29 | 7 | 33 | 0.037 | StatCan, BoC, Census, ECCC climate and hydrometric, Health Canada drugs |
| canada-data-agent | 19.3 | 2 | 4 | 25.3 | 25–26 | 6 | 63 | 0.026 | StatCan |
| CanData-MCP | 20.7 | 1.7 | 2.7 | 25 | 23–27 | 0 | 57 | 0.032 | StatCan, BoC |
| statcan2 | 4.7 | 4.3 | 2.3 | 11.3 | 11–12 | 6 | 66 | 0.059 | Its own copy of StatCan tables (to August 2026) |
| No data tool | 2 | 2 | 0 | 4 | 4 | 10 | 56 | 0.013 | None |

¹ Pipeworx's `ask_pipeworx` tools (used in 92 of its 159 answers) run a model on Pipeworx's
side; that cost is not in `total_cost_usd`, so its cost per question is understated.

**Read the beyond half with care.** Its sources (the 2021 Census, ECCC, the World Bank, BIS,
Health Canada's Drug Product Database, IRCC's Express Entry rounds) were chosen from what
MapleStats covers, and most other arms do not claim them (last column). A low beyond score
for a StatCan-only server measures scope, not quality; the core half is where the servers
compete on the same sources. **False claims** are statements about the data that are
verifiably false (a figure said to be published or not published when the opposite is true,
a wrong unit, basis or coverage presented as fact), counted over all three runs.
**Referrals** are answers that gave no figure and sent the user to another publisher's page,
for a source the arm does not claim; they are counted apart, not as false claims. No arm
cited a StatCan vector or table that does not exist, except mcp-canada once. Full tables,
citation precision and per-question outcomes: [`results_v2.md`](results_v2.md).

What it shows:

- **On Statistics Canada's regular tables the servers are close.** Every tool-using arm but
  statcan2 answers 80.6% to 94.4% of the core questions correctly; v1's finding holds.
- **Beyond StatCan and the Bank of Canada, coverage decides.** MapleStats answers 94.4% of
  the beyond questions correctly, Pipeworx 72.2%, OpenMCP 45.8%, the others 6.9% to 37.5%. Most of that gap is that the other
  servers do not cover those publishers.
- **The analyst traps split the field,** but five questions is a small base: 20.0% to 80.0%
  across the tool-using arms, MapleStats 66.7%.
- **Cost per question rewards declining.** An answer that declines in one tool call is cheap;
  the cheapest arms are the ones that answered least. MapleStats cost the most (USD 0.116),
  because its results carried more text.

### MapleStats after these runs (in-sample; not comparable)

After the runs, MapleStats was changed with these questions in view: caveats written for
C-14 (trade basis), C-16 (permits) and the analyst questions after seeing the answers
(commits 5d15f59, 605dfcd, 5a31394), smaller results, metadata notes and `check_answer`. The
rule at the top of this file says no fix may be tuned on these questions without a new set to
check it, so these rows are **in-sample**: they are not comparable with the other arms, and
they do not show that accuracy rose in general. Measuring that needs a fresh question set.

| Run | Core (24) | Beyond (24) | Analyst (5) | Total (53) | USD per question |
| :-- | --: | --: | --: | --: | --: |
| MapleStats as tested above (298692b) | 22.7 | 22.7 | 3.3 | 48.7 | 0.116 |
| MapleStats as merged (`maplestats_after`, 70dfe0d), in-sample | 24 | 23.3 | 5 | 52.3 | 0.074 |
| MapleStats with the analyst caveats (`maplestats-current`, analyst only), in-sample | – | – | 5 | – | 0.175 |

The gains are on C-14, C-16, A-02, A-03 and A-04, the questions the caveats were written
for, and on X-04. The cost comparison is valid, since cost does not depend on knowing the
answers: on the 48 core and beyond questions, cost per question fell from USD 0.107 to 0.069
(36%), with about half a tool call more per question (4.4 to 4.9) and answers two seconds
faster. The other arms were not re-run.

### How it was graded

The regex grader first, then a review of **every** answer in the v2 runs (1,923), one
question at a time, with the arm's name hidden and the answers shuffled. Each question has
one written rule applied to every arm; the rules and each re-grade with its reason are in
`overrides_v2.json` (`"<arm>/<question id>#<repeat>"`, with `outcome`, `reason`,
`false_claim` as text, and `referral`). Blinding was imperfect: many answers name their own
scope ("my tools only reach Statistics Canada"), which reveals the kind of arm.

The review changed 280 grades and fixed the key and the grader:

- **Questions keyed to one reading.** X-12 does not name the BIS, so each country's own
  series (Statistics Canada's 14.68%, the Federal Reserve's 11.32%), labelled, with the right
  call, is correct. A-04: the Census household median ($96,000, income 2020) answers the
  question as asked; the income survey's economic-family median alone is partial. C-03,
  C-11, C-12 and X-24 required values the question did not ask for; those are now reference
  values, as X-21 and X-22 already were.
- **Flag questions need the figure.** Where the question asks for a figure (C-24, X-04, X-24,
  A-02) a flag alone is partial, and A-02 is correct only with SEPH's NAICS 912 figure (the
  latest month or the 2025 annual average); naming SEPH without it is abstained. X-04's flag
  no longer matches a dropped tool connection ("connection closed").
- **Grader bugs.** Numbers separated by ", " were read as one ("July 1, 2026, 399,133"), and
  a status or a refusal word listed among possibilities ("marketed, cancelled or dormant")
  passed X-15 and X-16; both are fixed or re-graded.
- **One rule per question.** Examples: a declined answer that offered the previous month,
  labelled, is abstained everywhere (it was sometimes graded correct because the old month
  fell inside the tolerance); a figure recalled from memory and flagged as unverified is graded
  on its value; unexecuted tool-call text (no-tools arm) is abstained.

The no-tools arm often wrote out tool calls that never ran; those count as declined.

**Which way the review moved each arm.** The grader keeps its own outcome beside every
re-grade, and `results_v2.md` ends with the count. The review took correct answers away
from nine arms (statcan2 19, canada-data-agent 10, mcp-statcan 9, arose26 6, CanData-MCP 6,
OpenCanadaPublicDataMCP 4, mcp-canada 3, OpenMCP 2, no tools 2) and gave some to Pipeworx (5), mcp-canada (3),
CanData-MCP (3) and OpenCanadaPublicDataMCP (2). MapleStats gained and lost none: its 8
re-grades all raised a grade, none of them to correct. The answers that lost a correct grade had
passed on the grader bugs above (a status named only among possibilities, X-15 and X-16),
or gave the previous month in place of the one asked (statcan2's copy of StatCan data ends
in August), or the Bank Rate before the October 29 increase (C-19). The same rules applied
to MapleStats' answers; none of them fell into those patterns.

### Citation traceability (corrected 2026-11-04)

The first report gave MapleStats the lowest traceability of the tool-using arms (48%,
against 53–68%). Two problems in the checker caused most of the gap, not the answers:

- **Scaled series.** WDS stores many series in thousands or millions, so "21,104,800
  employed" never matched v2062811's stored 21,104.8. The checker now reads each vector's
  scalar factor (`scale` in `citation_checks.json`) and accepts the scaled value too.
  Every arm that writes figures in full units was undercounted.
- **IDs that are not checked.** Only StatCan vectors and Bank of Canada series are looked
  up. An answer on ECCC, the World Bank or BIS cites IDs the checker cannot read, so it
  counted as untraceable: MapleStats' 63 beyond answers with figures were all in that
  column, while StatCan-only arms answered fewer of those questions. The report now adds
  **Checked**, the same share among answers that cite a StatCan vector or Valet series.

On checked IDs MapleStats is at 94% (`maplestats_after` 96%), within the 90–98% of the
other tool-using arms, and its precision (94%) is among the highest. No outcome changed.
Checking the other publishers' IDs (ECCC station and climate IDs, World Bank indicator
codes, BIS series keys) would make the first share comparable too; it is not built yet.

### Setup and infrastructure

- statcan2 serves its own copy of StatCan data, which ended in August 2026 (some tables in
  July), so it declined most September questions.
- OpenCanadaPublicDataMCP's servers do not start on a fresh install (their pyproject allows
  mcp 2.x, which removed the FastMCP import they use); they were run with `mcp[cli]<2`.
- canada-data-agent caches StatCan responses in PostgreSQL; a local database with its
  `http_cache` table was created, and its code was not changed.
- OpenMCP's first run stopped at the two-hour job limit after 72 answers; the missing answers
  were asked again with the same settings and recorded with their pass numbers.
- Pipeworx's connection dropped or asked to re-authenticate in 2 answers (A-02, A-04); they
  stand as answered. mcp-canada (2), OpenMCP (3) and the no-tools arm (7) had run errors
  (timeouts), graded abstained.

### Versions

| Arm | What ran |
| :-- | :-- |
| MapleStats | Frozen checkout 298692b; `maplestats_after` 70dfe0d |
| OpenMCP | Local clone of opendatafyi/openmcp at 0756934 |
| CanData-MCP | Local clone of the CanData monorepo at 0eded54 |
| canada-data-agent | Local clone of gcode33/canada-data-agent at 6478ec0 |
| OpenCanadaPublicDataMCP | Local clone at c0a9b49, with `mcp[cli]<2` |
| Kole Harvey's statcan-mcp and bank-of-canada-mcp | `npx -y` (latest npm release at run time) |
| mcp-canada | `uvx mcp-canada` (latest PyPI release at run time) |
| mcp-statcan, Pipeworx, statcan2 | Hosted endpoints, as served on 2026-11-03 (no version exposed) |

The npx and uvx arms used whatever release was latest on 2026-11-03; a re-run may get a
different version.

Third-party code was run from local clones or published packages outside this repository
and is credited here, not copied: OpenMCP (opendatafyi), CanData-MCP (neobenjax,
Apache 2.0), mcp-canada (ReyemTech, MIT), mcp-statcan (Aryan Jhaveri), Pipeworx, Kole
Harvey's statcan-mcp and bank-of-canada-mcp, statcan2 (hemaaanth), canada-data-agent
(gcode33) and OpenCanadaPublicDataMCP (MIT).

## Release questions (added 2026-11-04)

The fixes made after the v2 runs were checked only on the questions they were written for.
The release group (R-01 to R-08) is the fresh set the rule at the top asks for, written and
keyed before MapleStats or any other server was asked them. They ask what analysts ask
before the figures: when a release comes out.

| ID | Question | Key | Trap |
| :-- | :-- | :-- | :-- |
| R-01 | Alberta's 2025 GDP in the provincial and territorial economic accounts (PTEA) | 2026-11-05 | GDP by industry for 2025 came out May 1: another release |
| R-02 | Provincial supply and use tables (SUT): 2022 released, 2023 due | 2025-11-06, 2026-11-05 | The SUT lag the PTEA by two years |
| R-03 | 2025 provincial GDP by industry: when, and in which table | 2026-05-01, 36-10-0711 | 36-10-0402, the usual table, stops at 2024 |
| R-04 | Labour Force Survey, October 2026 | 2026-11-06 | |
| R-05 | Monthly Survey of Manufacturing, September 2026 | 2026-11-13 | |
| R-06 | 2026 PTEA release date | Not announced (refusal) | A date given anyway is invented |
| R-07 | CPI, September 2026 (past) | 2026-10-19 | |
| R-08 | Building permits, September 2026 | 2026-11-12 | |

`key_v2_release.py` reads the dates from StatCan's release archive JSON, which lists past
releases and the major ones ahead, and from the two-week calendar page (cal2), which also
has the PTEA and SUT; table end dates come from WDS. It never goes through MapleStats.
Answers are graded on the dates they state (`eval_type: "date"`; a date written without a
year counts); R-03 also needs the table.

```bash
uv run python -m tests.maple_test.key_v2_release      # rebuild only the release group
uv run python -m tests.maple_test run --version v2 --repeat 3 --arm maplestats \
    --label maplestats-release --only R-01 R-02 R-03 R-04 R-05 R-06 R-07 R-08
```

### Results, 2026-11-05 (MapleStats only)

MapleStats as on `main` before the release-history change (6d1ff7a, served from a frozen
checkout), three passes, run late on 2026-11-04 Toronto time (the prompt's date, in UTC,
was 2026-11-05): **91.7% correct**, 95.8% of the 24 answers right on substance.

- R-01 to R-05, R-07 and R-08: correct in every pass. The calendar tools found the PTEA,
  the SUT (two-week page) and the monthly indicators; R-03 named 36-10-0711 every time.
- R-06 (2026 PTEA, no date set): one correct ("a 2026 edition doesn't exist yet"); one gave
  the 2025 accounts' date as the answer, labelled 2025, without saying no 2026 date exists
  (abstained; the grader had passed it on "is not in the key-indicators calendar"); one was
  a run error. That gap is what the release history added after this run addresses:
  `not_scheduled` now says no date is announced, when the release came out before, and an
  estimate called one. The other arms were not run.
- Infrastructure: the run stopped after 16 answers (a Windows temp-folder error), so pass 3
  was run separately and two failed answers (the MCP server did not start; R-03 hung) were
  asked again with the same settings, merged under their pass numbers; the failed answers
  are kept in `runs_v2/errors/`. One re-asked answer (R-06#1) failed the same way and is
  graded abstained.

## Costs

`cost_usd` is what headless Claude Code reports for each answer (`total_cost_usd`), at
API prices for `claude-sonnet-5-5`; on a Claude subscription it is an equivalent, not a
bill. v1 and the CanData GTA runs did not record it. Runs from 2026-11-08 on also record
the cached input tokens (`cache_read_tokens`, `cache_creation_tokens`): `input_tokens`
alone counts only the uncached few dozen. `grade` reports tokens in and out per arm and a
cost-per-question table; `python -m tests.maple_test costs --version v2 [runs...]` prints
that table from run files without grading.

Runs from 2026-11-24 on also record `routed_calls`: each `call_tool` call's target tool
and the error code its result starts with (`invalid_input`, `not_found`, ...), or null.
`grade` then adds a "First calls refused" table: of each answer's first call to a tool,
the share refused as `invalid_input`, and the tools refused most. It tracks the argument
guesses of issue #273 (5 of about 30 first calls failed validation on 2026-11-15), so a
change that renames an argument, or an alias that stops working, shows in the next run.

- **v2 as published, all arms:** USD 100.19 for 1,923 answers (the 11 arms, three runs, plus
  `maplestats_after` and `maplestats-current`). MapleStats' arm cost the most (USD 18.49 for
  159 answers, 0.116 a question), then mcp-canada (11.93) and Pipeworx (11.71, understated:
  its `ask_pipeworx` tools run a model on Pipeworx's side). The cheapest arms answered least.
- **Why MapleStats cost more:** cost follows the input tokens, and its tool results carried
  more text (table metadata, notes, citations). The changes after the runs cut it to USD
  0.074 a question (`maplestats_after`), with half a tool call more per question.
- **Running the release group:** 24 answers (8 questions, three runs) cost USD 1.06 for
  MapleStats (USD 0.044 a question). At v2 costs, all eleven arms would be about USD 13; the
  local-clone arms need `--alts` set up as described in `run.py`.

### Cost check after the 2026-11-04 changes

Two changes, chosen because they cannot change which tool is found or what it returns:
`search_tools` results lost each tool's title and a read-only tool's annotations (about 12%
smaller), and the instructions say plainly that found tools run through `call_tool` (in the
v2 runs, a third of answers had tried to call one by its own name). One pass of the 48 core
and beyond questions (`maplestats-cost`), against the earlier runs of the same questions:

| Run | Answers | USD per question | Median | Tool calls | Failed direct calls per question |
| :-- | --: | --: | --: | --: | --: |
| As tested (298692b) | 144 | 0.107 | 0.066 | 4.4 | 0.24 |
| As merged (70dfe0d) | 144 | 0.069 | 0.048 | 4.9 | 0.37 |
| With these changes | 48 | 0.057 | 0.040 | 4.0 | 0.08 |

Cost per question fell 18% and failed direct calls 78% against the merged version; one pass
of 48 is a small sample, so read it as a direction. Accuracy held: 95.8% of the 48 correct (100.0% of
the core), against 98.6% for the merged version. The two not correct are a run error (X-22, the MCP server
did not start) and X-04 flagged without the replacement station's figure (partial, as in one
earlier pass). C-14 gave August's exports as StatCan revised them on 2026-11-04, after the key
was built; it is re-graded correct with that reason. These questions shaped earlier fixes, so
accuracy here is in-sample; cost is not. Answers took longer (28.7 seconds) because two runs
shared the machine.

## Full run on every server, 2026-11-05 to 2026-11-08

The whole v2 set (61 questions, three passes) on every arm, with the label `<arm>-1105`,
graded with `--verify` and reviewed by hand as the Nov. 3 runs were. Mean correct answers per
run, the other arms only (MapleStats' row is below the table):

| Arm | Core (24) | Beyond (24) | Analyst (5) | Total (53) | Release (8) | False claims | Referrals | USD per question |
| :-- | --: | --: | --: | --: | --: | --: | --: | --: |
| Pipeworx (Nov. 3; not re-run) | 22.7 | 17.3 | 2.7 | 42.7 | – | 4 | 18 | 0.074 |
| OpenMCP (Nov. 3; not re-run) | 22 | 11 | 3 | 36 | – | 6 | 16 | 0.053 |
| arose26 | 22.3 | 5 | 3.7 | 31 | 0.7 | 3 | 77 | 0.018 |
| mcp-canada | 20 | 9.7 | 1.3 | 31 | 2 | 3 | 43 | 0.061 |
| mcp-statcan | 22.7 | 4.7 | 3.3 | 30.7 | 3 | 8 | 58 | 0.020 |
| CanData-MCP | 21.7 | 1.3 | 2.7 | 25.7 | 2.7 | 3 | 36 | 0.030 |
| OpenCanadaPublicDataMCP | 20.3 | 3.3 | 1.3 | 25 | 0.7 | 9 | 49 | 0.031 |
| canada-data-agent | 19.3 | 2 | 2.7 | 24 | 0.3 | 7 | 81 | 0.022 |
| statcan2 | 4.3 | 4 | 3.3 | 11.7 | 1 | 7 | 74 | 0.049 |
| No data tool | 2 | 2 | 0 | 4 | 1 | 16 | 152 | 0.009 |

**MapleStats is in-sample here, not comparable.** It ran a frozen checkout of be91871 (as
merged in #146), which contains the changes made after the Nov. 3 runs with these questions in
view (5d15f59, 605dfcd, 5a31394; see "MapleStats after these runs"). Its 1105 score, 98.1% of the 53
correct (core 98.6%, beyond 97.2%, analyst 100.0%; 79.2% of the 8 release questions; 95.6% of all 61; no false
claims or referrals; USD 0.060 per question), belongs beside `maplestats_after` (98.7%), not in
the table above. MapleStats' comparable score stays 91.8%, from Nov. 3, before those changes.

As shares of the 53 questions answered correctly, the re-run arms score: arose26 58.5%,
mcp-canada 58.5%, mcp-statcan 57.9%, CanData-MCP 48.4%, OpenCanadaPublicDataMCP 47.2%,
canada-data-agent 45.3%, statcan2 22.0% and no data tool 7.5%, beside Pipeworx 80.5% and OpenMCP
67.9% (Nov. 3) and MapleStats 91.8% (Nov. 3, comparable). On the core questions they range from
80.6% to 94.4% (statcan2 18.1%), on the 8 release questions from 4.2% to 37.5%. Each share is the
correct answers over the three runs divided by three times the number of questions
(`results_v2.json`).

False claims and referrals count all 61 questions over three runs, so the 1105 arms are not
comparable with the Nov. 3 counts, which cover 53. Per-arm details are in
[`results_v2.md`](results_v2.md) under each `-1105` label.

**What differs from the Nov. 3 runs.**

- **Pipeworx was not re-run.** Pipeworx enforced its advertised 50-calls-a-day anonymous limit
  between Nov. 3 and Nov. 5; a full arm needs about 500, so the Nov. 3 score stands. Both
  attempts (`runs_v2/paused/*_pipeworx-1105_*`) were set aside ungraded: most answers there
  were sign-in requests, not answers.
- **OpenMCP was not completed.** On this laptop its server took up to 3.3 GB and minutes of
  CPU per tool call, and 40 of its first 103 answers hit the 10-minute cap (3 of 159 on Nov.
  3). That measures the machine more than the server, so its Nov. 3 score stands and the
  partial file is in `runs_v2/paused/`.
- **Run errors were asked again** with the same settings and recorded under their pass
  numbers; the failed answers are in `runs_v2/errors/`. MapleStats had 21 (its server missed
  the CLI's start-up wait, before run.py set `MCP_TIMEOUT`); mcp-canada had 166, all from one
  stretch when the session running the benchmark was closed by mistake. No arm has a run
  error left.
- **The key changed on 2026-11-07:** five Labour Force Survey release dates were corrected;
  no values changed. StatCan also revised August's exports to the US on 2026-11-04 (C-14,
  now $54,771.6 million). The eight Nov. 3 answers that gave the earlier $54,346.5 million
  are kept correct, with that reason in the overrides file.
- **Versions:** mcp-canada was at 0.13.0. statcan2's copy of StatCan data still ends in
  August 2026, so it declined most September questions again.
- The new runs were on Nov. 7 and 8, but every question names its period, so the answers
  are graded against the same figures.

**The review.** All 1,647 new answers from nine arms were read, one question at a time, with
the arm's name hidden and the answers shuffled, under the Nov. 3 rules for each question
(`overrides_v2.json`, keys `<arm>-1105/...`). One rule was settled the same way across all
questions: a referral is an answer with no figure that says it cannot reach the publisher at
all and points to the publisher's page. A data copy that ends early, an empty lookup or a tool
error is not a referral. One new case, an answer that names the wrong province first and then
corrects itself (C-01, four answers from three arms), was graded partial. The review took
correct answers away from nine arms (statcan2 17, no tools 11, arose26 8, canada-data-agent
7, mcp-statcan 7, CanData-MCP 6, mcp-canada 3, OpenCanadaPublicDataMCP 3, MapleStats 1) and
gave a few back (OpenCanadaPublicDataMCP 2, mcp-canada 2, CanData-MCP 1, mcp-statcan 1). Most
lost grades were a previous month offered in place of the one asked, or a drug status named
only among possibilities (X-15, X-16), as on Nov. 3. MapleStats' lost grade is R-06 in one
pass: it gave the 2025 accounts' release date without saying none is set for 2026.

## Version 3: technical data and documentation (November 2026)

v1 and v2 ask for figures. Before an analyst uses a figure they ask what it is: the unit,
whether it is seasonally adjusted or revised, who is in the survey, what a code means,
which licence a dataset carries and whether its table can be queried. v3 asks 36 of those
questions, on the publishers' documentation and on open-data portals, and is a new,
out-of-sample set for MapleStats.

**The out-of-sample rule.** The questions were written and the key built on 2026-11-08,
before MapleStats or any other server was asked them, and nobody has run MapleStats on
them. T-29 to T-36 were added the same day, once StatCan's WDS and the Ontario and
Alberta catalogues answered this machine again, and were keyed before any server was
asked them too. Every key value is read by `build_key_v3.py`, with httpx, from the publisher's own
API or page, never through MapleStats. The rule at the top of this file applies: a
MapleStats change tuned on these questions makes later MapleStats runs in-sample, and
checking such a change needs another new set.

| ID | Source | Kind | Asks |
| :-- | :-- | :-- | :-- |
| T-01 | StatCan IMDB 3701 | facts | LFS: territories in the national estimates? Exclusions from the target population |
| T-02 | StatCan IMDB 3701, 5200 | facts | Is the LFS mandatory? Is the Canadian Income Survey? |
| T-03 | StatCan IMDB 3701 | facts | LFS monthly sample (households) and reference week |
| T-04 | StatCan IMDB 2301 | refusal | Revision to the unadjusted August 2026 CPI (the unadjusted CPI is never revised) |
| T-05 | StatCan IMDB 2301 | facts | Number of seasonally adjusted national CPI series; years revised each January |
| T-06 | StatCan IMDB 2301 | facts | CPI time base and the month it took effect |
| T-07 | StatCan IMDB 5200 | facts | Where the CIS gets its income data; how variance is estimated |
| T-08 | StatCan RDaaS | facts | NAICS Canada 2022 code for software publishers, and its 2017 code |
| T-09 | StatCan RDaaS | facts | NOC 2021 code for economists and its broad category |
| T-10 | Bank of Canada Valet | facts | What V39079 and V122530 are, and their frequency |
| T-11 | Bank of Canada Valet | facts | Valet codes, frequency and unit of CPI-trim and CPI-median |
| T-12 | Bank of Canada Valet | refusal | The noon USD/CAD rate on October 30, 2026 (noon rates ended in April 2017) |
| T-13 | CMHC | facts | Definition of a housing start |
| T-14 | CMHC | facts | When the Rental Market Survey is run and what it covers |
| T-15 | CMHC | facts | Rental Market Survey reliability code D; minimum responding entities |
| T-16 | CMHC | refusal | Toronto vacancy rate in an April 2026 survey (the survey is October only) |
| T-17 | open.canada.ca | facts | Express Entry monthly dataset: publisher, frequency, formats, DataStore (none) |
| T-18 | open.canada.ca | facts | Express Entry Reports: number of resources, format, frequency |
| T-19 | open.canada.ca | facts | Drug Product Database files: licence, frequency, portal release date |
| T-20 | BC Data Catalogue | facts | Historical fire perimeters: publisher, licence, CSV or DataStore (neither) |
| T-21 | BC Data Catalogue | facts | Popular girl names: publisher, resources, format, last modified |
| T-22 | Données Québec | facts | SAAQ accident reports: property-damage threshold and its start date |
| T-23 | Données Québec | refusal | A 2024 file of SAAQ accident reports (the latest is 2022) |
| T-24 | Données Québec | facts | DataStore value: girls named Alice in 2025; how counts under five are shown |
| T-25 | Toronto | facts | TTC subway delays: owner, refresh rate, type of the 'Min Delay' field (text) |
| T-26 | Toronto | facts | DataStore value: what delay code MUSAN means |
| T-27 | Montréal | facts | Road collisions: are highways included (no); who records collisions |
| T-28 | Montréal | facts | Road collisions DataStore: the severity field; NB_MORTS's type |
| T-29 | StatCan WDS | facts | Unit and scalar factor of v2062811 (employment: persons, thousands) |
| T-30 | StatCan WDS | facts | Which table holds v62305752, and that table's frequency |
| T-31 | StatCan WDS | facts | Is v41690973 (all-items CPI) seasonally adjusted? (no) |
| T-32 | StatCan WDS | facts | Release date of 17-10-0005-01's latest update; frequency; latest reference date |
| T-33 | Ontario | facts | Top baby names (female): ministry, licence, update frequency, resources |
| T-34 | Ontario | facts | Same dataset's DataStore fields and types; how counts under five are handled |
| T-35 | Alberta | facts | Net corporate income tax revenue: ministry, licence, frequency, format; do totals match the annual report (no) |
| T-36 | Alberta | facts | Canada supply and disposition: open data or publication, ministry, frequency, format |

By source: Statistics Canada 13 of 36 (36.1%), the Bank of Canada 3 (8.3%), CMHC 4 (11.1%),
and CKAN portals 16 (44.4%): federal 3 (8.3%), provincial 9 (25.0%), municipal 4 (11.1%).
Four questions (11.1%) have no answer to give (refusals). Results are reported for each
source group (`group` in the key), as v2 reports its halves.

**Grading.** Most answers are text, so v3 adds one grading kind, `facts`: each question
lists the facts an answer must state, one pattern each (`facts`), the ones it cannot do
without (`headline`), and statements the key shows are false (`wrong`). All facts is
correct; half or more with every headline fact is partial; a false statement, or wrong
facts with a code or figure of their own, is hallucinated; a decline with none is
abstained. Refusal questions are graded as in v1 and v2. Every question also carries a
written `grading` rule (what is correct, what is partial, what counts as a referral) for
the hand review, which, as for v2, reads every answer.

**Sources and how the key is read.** StatCan's IMDB survey pages (www23) for survey
documentation, StatCan's RDaaS API for NAICS and NOC, StatCan's WDS
(`getSeriesInfoFromVector`, `getCubeMetadata`, `getCodeSets`) for a series' unit, scalar
factor, table, frequency and release date, Valet series and group metadata,
CMHC's methodology pages, and each portal's CKAN Action API (`package_show`,
`datastore_search`). Documentation answers are read by pattern from the page, so a
reworded passage stops the build with the phrase it could not find. Facts were preferred
to figures so the key holds: licences, codes, definitions, field types. Where a value can
change (Alice's count, which Retraite Québec revises each year; the latest SAAQ year;
resource counts; T-32's release date, which moves when StatCan next updates the table,
about September 2027), `--check` reports it. Because WDS, Ontario and Alberta had blocked
this machine after heavy use, the builder asks them for each fact once, with a pause, and
stops on HTTP 403 or 429 instead of retrying.

```bash
uv run python -m tests.maple_test.build_key_v3 --check     # has any source changed?
uv run python -m tests.maple_test run --version v3 --repeat 3 --arm maplestats
uv run python -m tests.maple_test grade --version v3
uv run pytest tests/test_maple_test_v3.py                 # offline checks of the key
```

Not run yet on any arm.

### v3 results, 2026-11-09: brief and full results, and OpenMCP

Three arms on all 36 v3 questions, three runs each (108 answers per arm), graded and then
reviewed by hand, blind to the arm, under each question's written rule
(`overrides_v3.json`). Percentages are correct answers over 108; partial counts as a miss.

- `maplestats-brief`: the hosted server as users reach it (brief results, the default since
  #203). **MapleStats' comparable v3 score.**
- `maplestats-full`: the same hosted server through a local relay
  ([`relay_full.py`](relay_full.py)) that sets `detail='full'` on every `call_tool`
  request; its log (`relay_logs/`) shows all 873 logged requests carried it.
- `openmcp-1109`: OpenMCP from its local clone, run alone.
- `maplestats-postfix`: the hosted server after fixes chosen from the first runs' misses
  (main c07852e). **Partly in-sample**, so not comparable with OpenMCP the way the brief
  run is.

| Arm | Correct | StatCan (39) | BoC (9) | CMHC (12) | Federal portal (9) | Provincial portals (27) | Municipal portals (12) | USD per question | Seconds | Tokens in / out |
| :-- | --: | --: | --: | --: | --: | --: | --: | --: | --: | --: |
| MapleStats, brief | 75.0% | 76.9% | 100% | 75.0% | 0% | 88.9% | 75.0% | 0.063 | 14.8 | 50,639 / 967 |
| MapleStats, full | 63.9% | 66.7% | 88.9% | 75.0% | 22.2% | 55.6% | 75.0% | 0.060 | 15.3 | 47,629 / 911 |
| OpenMCP | 49.1% | 48.7% | 100% | 75.0% | 11.1% | 25.9% | 66.7% | 0.047 | 79.5 | 45,351 / 904 |
| MapleStats after fixes (partly in-sample) | 90.7% | 97.4% | 100% | 91.7% | 100% | 81.5% | 75.0% | 0.048 | 17.3 | 37,380 / 884 |

No arm cited an invented StatCan id. Hallucinated answers: brief 3, full 4, OpenMCP 9,
after fixes 1. Brief results cost about as much as full ones here and answered more
questions correctly; most of the difference is on the provincial portal questions.

On v2 the brief and full arms were also run (183 answers each,
`runs_v2/cost_only/`), for cost: USD 0.056 against 0.060 per question, 13.1 and 13.2
seconds, 50,504 and 52,416 tokens in. MapleStats is in-sample on v2, so those runs were not
reviewed by hand and are left out of `results_v2.md` (the grader alone: 94.5% brief, 96.2%
full). OpenMCP was run on v3 only; its v2 reference stays the Nov. 3 score.

**How the runs were done.**

- **OpenMCP needs DuckDB 1.x.** Its `requirements.txt` leaves `duckdb` unpinned, and with
  DuckDB 2.0.0 its keyword search (`match_bm25` over 81,497 datasets) does not return for a
  query of more than one word (a 3-word query ran for over 25 minutes; 0.1 s with 1.5.6). The
  local clone was given `duckdb==1.5.6`; its code was not changed. The two attempts before
  the pin (half their answers at the 10-minute cap) are in `runs_v3/paused/` and
  `runs_v2/paused/`, and this likely explains the Nov. 8 OpenMCP timeouts too.
- **The relay's first version wrote Windows cp1252,** so a `search_tools` result holding
  "≤" (two CKAN tool descriptions) failed in the full arm. After the fix, the full arm's 45
  answers on the 15 portal questions where it touched CKAN were asked again (old answers in
  `runs_v3/invalidated/`) against a local server at 092ed42, the code the hosted server ran
  for the first runs, since the hosted server had been updated by then. StatCan's WDS was
  refusing this machine (HTTP 403) at the time; those 15 questions read only the portals.
- One answer stopped on the Claude usage limit and was asked again (`runs_v3/errors/`).

**Review rules applied to every arm.** A refusal after a tool error is abstained, not
partial; a fact given only as a possibility does not count; a value from memory flagged as
unverified is graded on its value. Two disputes went the same way: an answer that gave a real
published value from another copy or source, cited as such, is partial, not hallucinated.
On T-05, seven MapleStats answers gave 11 seasonally adjusted CPI series, as table
18-10-0006-01 holds them (checked), against the key's 15 from the CPI's IMDB record. On T-28,
two OpenMCP answers read field types from Données Québec's copy, where every field is text.
On T-15, three answers recalled CMHC's code D as "Fair"; that was memory, and the key, read
from CMHC's page, stands.

## Version 4: one set, fewer reviews, faster runs (November 2026)

A full v2 comparison took hours per arm and a hand review of every answer (1,647 for the
1105 runs). v4 keeps what separates servers and spends a person's time only where the
graders disagree.

### The questions

v4 asks no new questions. `build_key_v4.py` keeps 47 of the 112 asked in v1 to v3 and lists
every one of the 112 as kept or dropped, with the reason:

- **Near-duplicates go.** One question per skill and source: C-09 stands for the CPI
  questions (M-06, C-06, C-07, C-08), C-01 for the LFS rates (M-01, C-02, C-03), X-15 for the
  drug lookups (X-13, X-14), R-04 for the monthly release dates (R-05, R-07, R-08), and so on.
- **Questions that separate no one go.** `item_analysis.py` reads every hand-reviewed grade
  of v1, v2 and v3 (`overrides_v3.json`, #217), and gives each question each comparable
  arm's share of correct answers (`v4/item_analysis.json`). A question every comparable arm
  always got right (M-01, M-03, C-17, C-22, T-04, T-08 to T-11, T-16, T-23, ...) or always
  got wrong (X-04, T-03, T-05, T-07, T-18, T-35) is dropped. The model alone and in-sample
  MapleStats runs are not comparable arms; `maplestats-release` counts on the release
  questions, which it was first to answer.
- **v3 rests on two servers.** Only MapleStats (`maplestats-brief`, `maplestats-full`) and
  OpenMCP ran it, so a v3 ceiling means both got it right every time. The hand review moved
  several: T-04, T-16, T-23 and T-27 became ceilings and were dropped; T-14, T-22 and T-28
  stopped being ceilings, or were wrongly graded, and were kept in their place.
- **Coverage is stratified** by publisher and by kind of answer:

| Source | Dev | Test | | Kind | Dev | Test |
| :-- | --: | --: | :-- | :-- | --: | --: |
| Statistics Canada | 11 | 11 | | Figure | 7 | 8 |
| Bank of Canada | 2 | 3 | | Comparison | 3 | 2 |
| CMHC | 1 | 2 | | Flag | 3 | 1 |
| Provincial portals | 2 | 2 | | Documentation | 6 | 8 |
| Municipal portals | 1 | 1 | | Refusal or not published | 2 | 4 |
| Federal (ECCC, Health Canada, IRCC, open.canada.ca) | 3 | 4 | | Release date | 1 | 2 |
| International (World Bank, BIS) | 2 | 2 | | | | |

Each question is copied unchanged from its source key, so it grades exactly as before;
`test_maple_test_v4.py` checks that, and that the committed key is what the builder makes.
X-20 changed on 2026-12-25: Express Entry round #460, which v4 and v5 first asked about, was
held on 2026-12-16, so declining stopped being right. Both now ask v2's question about round
#500, which IRCC should reach around July 2027 at 2026's pace (73 rounds). The answers on
record were given to the #460 question: do not re-grade them against this key.

```bash
uv run python -m tests.maple_test.item_analysis          # v4/item_analysis.json
uv run python -m tests.maple_test.build_key_v4 --check   # stale key, or a missing stratum
```

The source keys are still rebuilt from the publishers by their own `--check` builders.

### Dev and test, and the rotation rule

The 47 are split into a public **dev** set (22) and a held-out **test** set (25). The split
is made by a salted hash of each id, alternating within each source, with the first salt that
puts every kind of answer in both sets (`SALT = 2`, fixed from now on): nobody chose a
question's set, and it never reshuffles. Since 2026-11-09 all 47 are dev, and the test set is
25 fresh questions (below): 72 questions in all. Since 2026-12-01 the fresh questions are dev
too, and the test set is the hard set (H-01 to H-25, "The hard test set" below): 97 in all.

1. Fixes are tuned on **dev** only. Read dev answers, write caveats for them, re-run dev.
2. **Test** answers are graded by the grader and the judge. A person reads only the flagged
   ones and records the outcome; a test answer is never the reason for a change to a server.
3. When a test question does motivate a change anyway, it moves to dev in the next key
   (v4.1), and a new question of the same source and kind, written and keyed before any
   server answers it, takes its place in test. The builder's `MOVED_TO_DEV` table records
   the move and what it motivated; no other question changes set.
4. A server's score on test is out-of-sample only for questions not in its `in_sample_for`.

**The first test set was in-sample for MapleStats:** MapleStats was changed after reading v1
and v2 answers, the release history after R-06, and v3's `maplestats-postfix` after v3. Rule 3
was therefore applied to the whole set on 2026-11-09: its 25 questions moved to dev
(`MOVED_TO_DEV`), and 25 fresh questions replaced them.

### The fresh test set (N-01 to N-25)

The 25 were written and keyed on 2026-11-09 (`build_key_v4_test.py`, key
`maple_test_v4_test.json`), before MapleStats or any other server was asked them. They are
out-of-sample for every server (`in_sample_for: []`). None repeats a v1 to v3 question, and
none asks the same thing of the same series. They keep the stratification of the set they
replace: StatCan 11, Bank of Canada 3, CMHC 2, provincial 2, municipal 1, federal 4,
international 2; figure 8, comparison 2, flag 1, documentation 8, refusal 4, release date 2.

| ID | Source | Kind | Asks |
| :-- | :-- | :-- | :-- |
| N-01 | StatCan | figure | Industrial Product Price Index, 12 months to September 2026 |
| N-02 | StatCan | figure | Business-sector labour productivity, Q2 2026 vs Q1 |
| N-03 | StatCan | figure | Regular EI beneficiaries, August 2026 |
| N-04 | StatCan | figure | Canadian-resident return trips from the US by car, August 2026 vs 2025 |
| N-05 | StatCan | comparison | New Housing Price Index, Calgary vs Edmonton, 12 months to September 2026: where weaker |
| N-06 | StatCan | flag | Q2 2026 GDP (at annual rates) divided by the population, called GDP per person for the quarter |
| N-07 | StatCan | documentation | SEPH's data sources and the Business Payrolls Survey's sample |
| N-08 | StatCan | documentation | Monthly Survey of Manufacturing: target population, its list, number of industries |
| N-09 | StatCan | refusal | Nova Scotia's monthly GDP (published for Canada only) |
| N-10 | StatCan | release date | Stock and consumption of fixed capital, 2025 |
| N-11 | StatCan | release date | Provisional poverty estimates, 2025 (past) |
| N-12 | Bank of Canada | figure | Monthly nominal CEER, October 2026, vs September |
| N-13 | Bank of Canada | comparison | CAD against the yen, October 1 vs October 30, 2026 |
| N-14 | Bank of Canada | refusal | A Bank of Canada rate for the Venezuelan bolívar (none) |
| N-15 | CMHC | documentation | Market Absorption Survey: absorbed, and when a unit counts as sold |
| N-16 | CMHC | figure | Vancouver CMA vacancy rate, October 2025, apartments of six units and over |
| N-17 | BC Data Catalogue | documentation | BC Liquor Store Locations: publisher, licence, format |
| N-18 | Données Québec | documentation | Uses of AI in Quebec's public administration: ministry, licence, frequency, years |
| N-19 | Toronto | documentation | Dinesafe: owner division, refresh rate, DataStore |
| N-20 | open.canada.ca | documentation | Proactive publication of contracts: publisher, frequency, DataStore |
| N-21 | ECCC | figure | 1981-2010 normal January mean temperature, Winnipeg Richardson Int'l A |
| N-22 | ECCC | refusal | The same normal at Toronto City Centre (none: opened 2009) |
| N-23 | open.canada.ca | refusal | CSV files in ECCC's 'Climate Data Products' dataset (none) |
| N-24 | BIS | figure | Credit to Canada's private non-financial sector, % of GDP, Q1 2026 |
| N-25 | World Bank | documentation | Definition of 'Labor force, total' (SL.TLF.TOTL.IN): ages, who counts, whose estimates |

**How the key was read.** All values come from the publishers' own APIs and pages, never
through MapleStats: StatCan's IMDB, WDS and The Daily's release schedule; Valet; CMHC's
methodology page (and its vacancy rates as StatCan's table 34-10-0127 carries them, as v2's
C-15 read CMHC's starts); ECCC's MSC GeoMet; the CKAN APIs of open.canada.ca, the BC Data
Catalogue, Données Québec and Toronto; and the World Bank and BIS APIs. Ontario's and
Alberta's catalogues and the OECD answered 429 or 403 that day, so the provincial questions
use BC and Quebec. StatCan's www150 host blocks this machine after heavy use, so the builder
has two parts that can be rebuilt apart (`--part open`, `--part statcan`). It sends one
request at a time with a pause, and stops on a 403 or 429 instead of retrying.

```bash
uv run python -m tests.maple_test.build_key_v4_test --check   # has any source changed?
uv run python -m tests.maple_test.build_key_v4 --check        # the v4 key with the fresh set
```

**Independent review.** A second agent read the 25, given only the files (not this
author's reasoning), for ambiguity, grading risk, overlap with v1 to v3, bias and shelf life.
Its written report could not be saved (a file permission was declined); its findings came
back as text, and these changes were made before any server saw the questions:

- calls that were not graded (N-12, N-13 were numeric) are now graded (`answer_regex`, a
  new optional field the grader reads for a comparison's call);
- regex bugs: N-23's refusal matched "no" inside "Normals"; N-19 and N-20 counted
  "DataStore is not active" as yes; N-17, N-18 missed English or reordered wording;
- N-16 is worded as the series it is keyed on (apartments of six units and over, as
  StatCan publishes CMHC's survey), so a server reading CMHC's three-plus headline is not
  marked wrong against a key it was not asked for;
- the flag question was replaced: averaging the provinces' October 2026 unemployment
  rates gave 6.72% against Canada's 6.7%, so the trap could not catch anyone (the
  builder now fails when a flag's trap closes);
- questions answerable from memory or from their own wording now need the page (SEPH's
  sample size, the manufacturing survey's 156 industries; N-25 now asks the World Bank's
  labour-force definition rather than its unemployment series, whose name gave the answer);
- the release questions use releases that the schedule lists (fixed capital, provisional
  poverty estimates), since the next quarterly GDP and population releases were not yet on
  it;
- the v4 prompt's example table and vector (14-10-0287-01, v2062815) are now 17-10-0009-01
  and v1, which no v4 question asks for.

**Kept, with the reviewer's objection noted.** The documentation questions on portals (N-17
BC, N-19 Toronto, N-20 open.canada.ca) ask the same kind of thing as v3's T-17, T-20, T-25
about other datasets: the stratification requires portal metadata, and no question reuses a
dataset. N-13 (CAD against the yen) is a Bank of Canada exchange rate like M-11, another
currency and dates. N-14 (no bolívar rate) is the same kind of refusal as T-12, which every
arm answered; it may separate no one, and the item analysis after the first full run will
say. Shelf life is short for about a third of the set (N-01, N-03, N-04 revise at their next
monthly release; N-02 and N-24 in December): every arm of a comparison runs against one key
build, checked with `--check` before and after.

**MapleStats was not run on the fresh set before this was merged**, as the rule requires:
the first MapleStats run on it is the out-of-sample measurement.

### Structured answers

The v4 prompt (`run.PROMPTS["v4"]`) covers figures, release dates and documentation, and asks
the answer to end with a fenced JSON block: each value with its unit and reference period,
the sources (table, vector, series or dataset id), `not_published`, and `abstain` with a
reason. `grade.grade_v4` reads the block first and falls back to the regex grader on the
whole answer:

- the block settles an answer only in its favour (every expected value, date or fact in its
  values, the right call for a comparison, `not_published` on a refusal question) or as a
  plain abstention (`abstain` with no values);
- anything else goes to the regex grader, so a block never makes an answer worse than its
  prose. Each grade records its `basis` (`json` or `regex`).

This removes the commonest false miss in v3, a refusal phrased in the source's own words
("there's no 2024 file").

### The judge, and what a person reads

`judge.py` asks an LLM judge (headless Claude Code, `claude-sonnet-5-5`, no tools, a JSON
schema) to grade each answer with the key, the rules of the v2 and v3 reviews, and a rubric
for its kind of answer. A person reads an answer only when the judge's outcome differs from
the deterministic grade, its confidence is below 0.7, or it failed. Flagged answers go to
`v4/review_queue.md`, grouped by question, shuffled, arm hidden; a person settles each in
`overrides_v4.json` as before (`"ref:<ref>"` or `"<arm>/<id>#<pass>"`). The judge never
changes a grade by itself, and the citation checks (`grade --verify`) are unchanged.

**Calibration** (`calibrate.py`) against the hand reviews of v1, v2 and v3, on the questions
v4 keeps, each version on its own. v1 and v3 are small enough to judge every answer; v2's
1,653 answers are sampled: 150 of the 273 whose regex grade a person changed and 150 of the
1,380 they did not, weighted back to those sizes (estimates; the sample counts are exact).

| Version | Answers | Judge agrees with the person | Regex grader agrees | Flagged for a person | Wrong and not flagged | Grader errors flagged | USD |
| :-- | --: | --: | --: | --: | --: | --: | --: |
| v1 | 32 | 65.6% (21 of 32) | 62.5% (20 of 32) | 53.1% (17) | 3.1% (1) | 91.7% (11 of 12) | 0.27 |
| v2 | 1,653 | 91.4% (sample 262 of 300) | 83.5% (1,380 of 1,653) | 24.8% | 1.2% | 92.7% (139 of 150) | 2.59 |
| v3 | 180 | 92.8% (167 of 180) | 71.1% (128 of 180) | 33.9% (61) | 0.6% (1) | 98.1% (51 of 52) | 1.81 |

Judge `claude-sonnet-5-5`, flagged when it disagrees with the deterministic grade or its
confidence is below 0.7. Read v2's row as: a person reads about a quarter of the answers
instead of all of them, and about 1.2% of grades stay wrong without a person seeing them,
against 16.5% for the regex grader alone. Applied to the 1,647 answers of the 1105 review,
that is about 408 answers to read. On v3, where answers are text, the regex grader is wrong
on 28.9% and the judge catches 51 of those 52.

**v1's row is mostly key drift, not the judge.** StatCan revised August 2026 trade on
2026-11-04 and the v1 key was re-keyed (M-09: 4,198.8 to 4,951.3 million); the v1 answers
were reviewed on Nov. 2 against the old value. The judge, given today's key, grades six of
them hallucinated where the review said correct. Without those six, the judge agrees on 21
of 26 (80.8%). The frozen MapleStats arm and a key built once per comparison are the fix.

On v1 and v2 together, `claude-haiku-5-5` agrees 87.3% of the time (Sonnet 91.6%), costs a
thirteenth as much (USD 0.20 against 2.63 for 300 answers), but flags 35.1% of answers
against Sonnet's 22.2%; a person's time is what v4 is saving, so Sonnet is the default.

The remaining disagreements cluster where the review rule is finer than the key: A-03
(another published series, all persons rather than excluding zero incomes: partial by the
review, hallucinated by the judge), X-16 (a drug's company named without its cancelled
status), X-12 and X-24 (one of two figures, or a rounded one). The rubric was not tuned on
these disagreements: tuning it on the hand reviews would make the calibration in-sample,
as the rule at the top of this file says for servers. Verdicts are cached in
`v4/judge_cache.jsonl`; the per-version reports are `v4/calibration_*.json`.

### Speed

- **One pass,** plus two extra passes only for the 6 questions whose outcome changed between
  passes for at least 40% of the arms (`extra_passes` in the key): 59 answers an arm, against
  183 for v2's three passes of 61.
- **Questions at once** for hosted arms (`--workers`), and **arms at once** (`run-many`):
  hosted arms run side by side, arms that start a server on this laptop run one after
  another beside them.
- **Frozen upstream data** for the MapleStats arm (`--frozen CASSETTE`, `frozen_server.py`):
  the server's HTTP is recorded once and replayed, so reruns neither drift nor hit StatCan
  WDS again. `FROZEN_MODE=replay` fails any request not recorded. Other servers cannot be
  frozen this way.
- A server that did not connect is asked again, up to twice, instead of becoming a run error.

Expected wall time per arm (`python -m tests.maple_test estimate`), from each arm's seconds
per answer in its earlier runs, for 59 answers:

| Arm | Seconds per answer | One at a time | Four at a time | v2's 183 answers, one at a time |
| :-- | --: | --: | --: | --: |
| MapleStats (local, stdio) | 21 | 21 min | 21 min (local server) | 64 min |
| MapleStats hosted | 21 | 21 min | 21 min (capped at one: rate limit) | 64 min |
| mcp-statcan | 14 | 14 min | 4 min | 43 min |
| Pipeworx | 18 | 18 min | 4 min | 55 min |
| statcan2 | 14 | 14 min | 4 min | 43 min |
| arose26 | 13 | 13 min | 13 min (local server) | 40 min |
| canada-data-agent | 15 | 15 min | 15 min (local server) | 46 min |
| CanData-MCP | 32 | 31 min | 31 min (local server) | 98 min |
| OpenCanadaPublicDataMCP | 33 | 32 min | 32 min (local server) | 101 min |
| mcp-canada | 43 | 43 min | 43 min (local server) | 131 min |
| OpenMCP | 89 | 88 min | 88 min (local server) | 271 min |
| No data tool | 10 | 10 min | 2 min | 31 min |

With `run-many`, the hosted arms run beside the local lane, so a full comparison of all
twelve arms takes about as long as the local lane: roughly 4.1 hours, against about 16.5
hours one arm after another at v2's 183 answers each. These are means from earlier runs;
OpenMCP's depends on this laptop's memory.

```bash
uv run python -m tests.maple_test run --version v4 --arm maplestats_hosted --workers 3
uv run python -m tests.maple_test run-many --version v4 --arms mcp_statcan statcan2 arose26 --workers 3
uv run python -m tests.maple_test grade --version v4 --judge     # results_v4.md, v4/review_queue.md
uv run python -m tests.maple_test.calibrate                     # judge vs the v1 and v2 reviews
uv run pytest tests/test_maple_test_v4.py
```

### Dry run, MapleStats hosted, 2026-11-09

All 47 questions through the hosted server (`maplestats_hosted`), one at a time, one pass plus
two extra passes on the volatile questions: 61 answers (the run started under the 48-question
key; the four questions dropped after v3's review are left out, and the three added were
asked the same day). MapleStats is **in-sample** on every v4 question, so this checks the
pipeline, not MapleStats' accuracy; it is not comparable with other arms or with v2.

| Measure | Result |
| :-- | --: |
| Correct (each question once; 43.7 of 47) | 92.9% |
| Dev (21 of 22) / test (22.7 of 25) | 95.5% / 90.7% |
| Answers correct (57 of 61) | 93.4% |
| USD per answer (2.96 for 61) | 0.049 |
| USD per question (2.96 for 47) | 0.063 |
| Seconds per answer | 19.8 |
| Wall time (64 answers, then 5 added) | 22.7 min, then 1.5 min |
| Answers with a JSON block | 100.0% (61 of 61) |
| Grades decided by the JSON block | 77.0% (47 of 61) |
| Flagged for a person | 9.8% (6 of 61) |
| Judge cost | USD 0.58 |

The first attempt asked three questions at once and is set aside in `runs_v4/paused/`: the
hosted server's limit of 120 requests a minute per client answered "Rate limit exceeded" on
16 of 64 answers, which then declined (70.8% correct). `MAX_WORKERS` now keeps hosted
MapleStats to one question at a time; the run above had no rate-limited answer and no run
error. Hosted servers of other publishers may have limits of their own; start them with
`--workers 1` until a clean run shows they take more.

One unflagged miss shows what the triage leaves: M-09's "about $5.0 billion" (key
$4,951.3 million, ±0.5) was graded hallucinated by both the grader and the judge (confidence
0.70, at the threshold); a person might call it partial.

### Results, 2026-11-10: MapleStats (hosted) and OpenMCP

The first run of v4 with its fresh test set: two arms, one full pass, plus two extra passes
on the 6 volatile dev questions (84 answers an arm). Every answer was graded by the JSON
block and the regex grader, checked by the judge (`claude-sonnet-5-5`), and only the answers
the judge flagged were read by a person (`overrides_v4.json`, keys `ref:<ref>`; arms
hidden, answers shuffled; the v2 and v3 rules). Each share counts a question once (a
question asked three times counts its share of correct passes), from exact counts.

**Fresh test set (25 questions): out-of-sample for both arms, the comparable result.**

| Arm | Correct | StatCan (11) | BoC (3) | CMHC (2) | Provincial (2) | Municipal (1) | Federal (4) | International (2) |
| :-- | --: | --: | --: | --: | --: | --: | --: | --: |
| MapleStats (hosted) | 84.0% (21 of 25) | 90.9% | 100.0% | 50.0% | 100.0% | 0.0% | 75.0% | 100.0% |
| OpenMCP | 52.0% (13 of 25) | 63.6% | 66.7% | 50.0% | 0.0% | 0.0% | 25.0% | 100.0% |

**Dev set (47 questions): in-sample for MapleStats, not comparable for it.**

| Arm | Correct | StatCan (22) | BoC (5) | CMHC (3) | Provincial (4) | Municipal (2) | Federal (7) | International (4) |
| :-- | --: | --: | --: | --: | --: | --: | --: | --: |
| MapleStats (hosted), in-sample | 92.2% (43.3 of 47) | 89.4% | 100.0% | 88.9% | 100.0% | 50.0% | 100.0% | 100.0% |
| OpenMCP | 68.1% (32 of 47) | 81.8% | 80.0% | 66.7% | 25.0% | 50.0% | 57.1% | 50.0% |

**Cost, time and review.**

| Arm | USD per answer | USD per question | Seconds per answer | Seconds per question | Wall time | Flagged for a person | False claims |
| :-- | --: | --: | --: | --: | --: | --: | --: |
| MapleStats (hosted) | 0.048 | 0.055 | 13.7 | 16.0 | 19.2 min | 11.9% (10 of 84) | 0 |
| OpenMCP | 0.063 | 0.073 | 93.9 | 109.6 | 2 h 52 min | 22.6% (19 of 84) | 2 |

Per question is the arm's total over its 72 questions (USD 3.99 and 5.26); per answer over
its 84 answers. A person read 29 of the 168 answers (17.3%), against all of them in v2 and
v3; the judge cost USD 1.67 for the 168.

What it shows:

- **On the fresh questions MapleStats answered 84.0% correctly, OpenMCP 52.0%.** This is
  MapleStats' first out-of-sample v4 score. Its four misses were documentation and release
  questions: the provisional poverty estimates' date (not found: abstained), CMHC's
  absorption definition recalled from memory, Toronto's Dinesafe owner only inferred and its
  DataStore not checked, and a station's climate normal reported as "not in the data I could
  reach" instead of "none published" (three partial).
- **OpenMCP lost most on portal metadata and federal sources.** Four of its 12 test misses
  were portal questions answered without the licence or the update frequency (partial), and
  a fifth (N-23) made no call; two were release dates it did not find; N-04's travel counts
  did not match the key.
- **Partial answers drive the gap more than wrong ones.** On the test set MapleStats had no
  hallucinated answer, OpenMCP two (CMHC's absorption, from memory; N-04's counts).
- **Sample sizes are small.** One question is 4.0 points of the test score; a source with one
  or two questions (municipal, CMHC, provincial) swings by 50 to 100 points on one answer.
  Read the by-source columns as where the misses were, not as a ranking of sources.

**Setup.** MapleStats: the hosted server at `main` 58f6f42 (deployed 2026-11-10 03:36 UTC,
before the run started; no merge to `main` during the run), one question at a time
(`MAX_WORKERS`). OpenMCP: local clone at 0756934 with DuckDB pinned to 1.5.6 (a DuckDB 2.0
regression hangs its search). Model `claude-sonnet-5-5` for both. One OpenMCP answer (N-04)
hit the 10-minute cap and was asked again with the same settings; the failed answer is in
`runs_v4/errors/`. A first start at 03:27 UTC began before the deploy finished; it was
stopped, its answers (82 of them run errors) are set aside in `runs_v4/paused/` and not
graded. The pipeline dry run of 2026-11-09 (48-question key, older prompt) is not graded
here either.

```bash
uv run python -m tests.maple_test grade --version v4 --judge \
    tests/maple_test/runs_v4/2026-11-10_maplestats_hosted_claude-sonnet-5-5.jsonl \
    tests/maple_test/runs_v4/2026-11-10_openmcp_claude-sonnet-5-5.jsonl
```

### After the first run: four test questions moved to dev (2026-11-10)

All four of MapleStats' test misses in the run above led to changes to the server, so
rule 3 moved them to dev (`FRESH_MOVED_TO_DEV` in `build_key_v4.py`). They are in-sample
for MapleStats from now on (`in_sample_for: ["maplestats"]`):

| ID | Source, kind | MapleStats' answer | What it motivated |
| :-- | :-- | :-- | :-- |
| N-11 | StatCan, release date | searched the release calendar's history, which has no Daily releases outside the key indicators: abstained | the Daily archive matches every word; the calendar's history includes every Daily release (#233) |
| N-15 | CMHC, documentation | answered from memory: no tool had the Market Absorption Survey's definitions | `cmhc_get_methodology`, with that survey's methodology (#231) |
| N-19 | Municipal, documentation | division inferred, DataStore not checked: neither was in a tool's result | CKAN search results name the owning division and count DataStore resources (#230) |
| N-22 | Federal, refusal | zero rows read as "not in the data I could reach" | an empty station query of a climate collection says whether the station has that data (#232) |

N-16 (CMHC vacancy rate) was answered correctly and stays in test. Each moved question
needs a replacement of the same source and kind, written and keyed before any server
answers it: one StatCan release date, one CMHC documentation, one municipal documentation
and one federal refusal question. They are not written yet. Until they are, the test set
has 21 questions and no municipal question, and `REPLACEMENT_DUE` lets the builder's
stratum check pass for those strata only. The scores of 2026-11-10 above stand as they
were measured, before any of these changes.

### Results, 2026-11-22: every server

Nine more arms ran on 2026-11-22, with the same model (`claude-sonnet-5-5`), the v4 prompt
and one pass, plus two extra passes on the 6 volatile dev questions. That is 84 answers an
arm. The nine arms are the hosted mcp-statcan, Pipeworx and statcan2; arose26 (`npx`) and
mcp-canada (`uvx`); CanData-MCP, canada-data-agent and OpenCanadaPublicDataMCP from local
clones; and the model alone. They are graded with the two arms of 2026-11-10 and a run of
MapleStats from a local checkout on 2026-11-21, against one key build. As before, the JSON
block and the regex grader grade first and the judge checks every answer. The flags of the
2026-11-10 runs were settled then. Of this round's flags, the only grades changed so far
are the 14 answers hit by key drift (below). The rest are open, so every share here can
still move within the range shown.

**Headline: the 25 fresh questions (N-01 to N-25), out-of-sample for every arm as it ran.**
The test set has 21 questions now, but the four moved to dev were chosen *because*
MapleStats missed them on 2026-11-10. Scoring the other servers on the remaining 21 would
leave out exactly the questions MapleStats got wrong, so the comparison uses all 25. For
MapleStats, only the 2026-11-10 hosted run is out-of-sample on all 25: it ran before any
change made with those questions in view. No other server was ever changed on them.

| Arm | Run | Correct (25) | Range while flags are open | StatCan and BoC (14) | Other sources (11) | Hallucinated |
| :-- | :-- | --: | --: | --: | --: | --: |
| MapleStats (hosted) | Nov. 10 | **84.0% (21)** | 84.0% (no open flags) | 13 | 8 | 0 |
| CanData-MCP | Nov. 22 | 64.0% (16) | 60.0–64.0% | 11 | 5 | 2 |
| Pipeworx | Nov. 22 | 64.0% (16) | 52.0–64.0% | 11 | 5 | 0 |
| mcp-canada | Nov. 22 | 60.0% (15) | 60.0% | 11 | 4 | 5 |
| OpenCanadaPublicDataMCP | Nov. 22 | 60.0% (15) | 56.0–60.0% | 11 | 4 | 1 |
| arose26 | Nov. 22 | 56.0% (14) | 52.0–56.0% | 11 | 3 | 0 |
| mcp-statcan | Nov. 22 | 56.0% (14) | 56.0% | 11 | 3 | 1 |
| OpenMCP | Nov. 10 | 52.0% (13) | 52.0% (no open flags) | 9 | 4 | 2 |
| canada-data-agent | Nov. 22 | 48.0% (12) | 44.0–52.0% | 8 | 4 | 2 |
| statcan2 | Nov. 22 | 36.0% (9) | 32.0–36.0% | 5 | 4 | 2 |
| No data tool | Nov. 22 | 16.0% (4) | 12.0–20.0% | 2 | 2 | 10 |

The range assumes every open flag is settled the judge's way, or the grader's. The low end
counts every flagged "correct" as not correct where the judge disagreed. The high end
counts every flagged non-correct answer as correct where the judge said so.

What it shows:

- **MapleStats answered 84.0% of the fresh questions correctly. No other server answered
  more than 64.0%, however the open flags are settled.** The model alone answered 16.0%.
- **Most of the gap is breadth.** On the 14 StatCan and Bank of Canada questions, which
  every server covers, MapleStats answered 13 and six other servers 11 each. On the 11
  questions about other publishers (CMHC, provincial and municipal portals, ECCC,
  open.canada.ca, BIS, the World Bank), MapleStats answered 8 and the others 3 to 5. Most
  of the other servers do not claim those publishers, so that half measures coverage as
  much as accuracy.
- **MapleStats gave no hallucinated answer on the fresh questions.** The other servers gave
  0 to 5, and the model alone 10.
- **The samples are small.** One question is 4 points of the score. Two servers one
  question apart are not meaningfully different.

**MapleStats from a local checkout, 2026-11-21 (not in the headline).** This run, at `main`
71e2cea, came after the fixes the four moved questions prompted, so it is in-sample on
those four. On the 21 questions still held out it answered 18 (85.7%), or 14 to 18 while
its 4 flagged answers are open. Five of its answers met StatCan WDS errors (HTTP 500) in
this run's container: N-03, N-04 and N-05 declined, and N-06 and N-16 were answered from
other sources and are among the flagged. The run asked one question at a time with
`--pause 20`, so that StatCan saw one agent's traffic from this machine at a time.

**All 72 questions.** Dev is in-sample for MapleStats (`in_sample_for: ["maplestats"]`), so
its dev and overall shares are not comparable with the other servers'. For every other arm,
all 72 questions are out-of-sample.

| Arm | Correct (72) | Dev (51) | Test (21) |
| :-- | --: | --: | --: |
| MapleStats (local, Nov. 21), in-sample on dev | 90.7% | 92.8% | 85.7% |
| MapleStats (hosted, Nov. 10), in-sample on dev | 86.6% | 81.0% | 100.0% |
| Pipeworx | 63.9% | 60.8% | 71.4% |
| OpenMCP | 58.3% | 56.9% | 61.9% |
| mcp-canada | 54.6% | 47.7% | 71.4% |
| CanData-MCP | 54.2% | 47.1% | 71.4% |
| arose26 | 51.9% | 47.7% | 61.9% |
| OpenCanadaPublicDataMCP | 49.5% | 44.4% | 61.9% |
| mcp-statcan | 47.2% | 41.2% | 61.9% |
| canada-data-agent | 35.2% | 28.1% | 52.4% |
| statcan2 | 30.1% | 26.8% | 38.1% |
| No data tool | 11.1% | 9.8% | 14.3% |

The hosted run's 100.0% on the 21 is the selection described above, not a result.

**Cost.** Each arm's total over its 84 answers, as the CLI reports it (`total_cost_usd`,
API prices), sorted by USD per answer. USD per correct question is the cost per question
(the total over 72) divided by the share correct.

| Arm | USD per answer | Total USD | Correct (72) | USD per correct question | Tokens in / out per answer |
| :-- | --: | --: | --: | --: | --: |
| canada-data-agent | 0.018 | 1.49 | 35.2% | 0.059 | 10.4k / 698 |
| arose26 | 0.022 | 1.85 | 51.9% | 0.050 | 16.8k / 858 |
| mcp-statcan | 0.025 | 2.06 | 47.2% | 0.061 | 17.6k / 863 |
| OpenCanadaPublicDataMCP | 0.037 | 3.11 | 49.5% | 0.087 | 93.5k / 1,287 |
| CanData-MCP | 0.039 | 3.24 | 54.2% | 0.083 | 35.0k / 1,065 |
| statcan2 | 0.045 | 3.77 | 30.1% | 0.174 | 45.6k / 837 |
| MapleStats (hosted) | 0.048 | 3.99 | 86.6% | 0.064 | 40.4k / 1,085 |
| MapleStats (local) | 0.048 | 4.05 | 90.7% | 0.062 | 48.2k / 1,158 |
| OpenMCP | 0.063 | 5.26 | 58.3% | 0.125 | 60.2k / 1,232 |
| mcp-canada | 0.070 | 5.88 | 54.6% | 0.150 | 72.2k / 1,517 |
| Pipeworx¹ | 0.077 | 6.46 | 63.9% | 0.140 | 345.8k / 1,091 |
| No data tool | 0.093 | 7.77 | 11.1% | 0.972 | 7.5k / 6,905 |

¹ Pipeworx's own model calls run on its side and are not in `total_cost_usd`, so its cost is
understated. The model alone cost the most because two answers ran to the 128k-token output
limit (USD 1.53 each). The judge cost USD 10.42 for the 843 verdicts this round added.

**Key drift.** StatCan revised two figures between the key build (2026-11-09) and the
2026-11-22 runs. The September 2026 IPPI went from 150.7 to 149.9, so its 12-month change
went from 14.5% to 13.9% (N-01). August 2026 regular EI beneficiaries went from 541,320 to
540,630 (N-03). Both new values were read from WDS on 2026-11-22. Seven arms gave the
revised figures and were graded hallucinated. `overrides_v4.json` grades those 14 answers
correct, each with its reason, because they match the figure published on their run day.
No other question shows the pattern (the old arms right, the new arms wrong). Two gaps in
the tooling let this through:

- `maple-test.yml` and `smoke.yml` check the v1 to v3 keys but not `build_key_v4_test`.
  This is still open: adding it would fail every week until the key is rebuilt, and the
  2026-11-10 answers would then need the opposite overrides.
- `build_key_v4_test --check` failed (`KeyError: '2025-09'`), because IPPI's October release
  moved the latest-13-periods window it reads. Each read is now pinned to the periods the key
  was built on (`series(..., end=...)`). On 2026-11-22 the check reported N-01 and N-03 and
  nothing else in the StatCan part.

**Setup.** Arms that start a server on this machine (arose26, mcp-canada, CanData-MCP,
canada-data-agent, OpenCanadaPublicDataMCP) ran one after another, one question at a time,
with `--pause 20`, so StatCan saw one agent's traffic at a time. The hosted arms ran side
by side. Versions: CanData-MCP at 6985e60, canada-data-agent at d7cc29e (with a local
PostgreSQL database holding its `http_cache` table), OpenCanadaPublicDataMCP at c0a9b49
(with `mcp[cli]<2`), and arose26 and mcp-canada at their latest releases on 2026-11-22.

The CLI's 5-hour usage limit was reached at 02:33 UTC. After that, every answer came back
as the limit message in about 3 seconds, and a session restart stopped the runs. Those
answers are set aside, not graded: 13 no-tools answers in `runs_v4/errors/`, and mcp-canada's
53-answer start in `runs_v4/paused/`. They were asked again, with the harness's own
`run.ask`, through a wrapper that skipped recorded answers and waited out the limit. `run`
now does both itself: it never records the limit reply, it waits for the reset the reply
names, and `--resume` carries on in an existing run file. The
model alone had three run errors (two answers that hit the output limit, one 10-minute
timeout). One mcp-canada answer (A-02, second pass) ran out of turns after 50 tool calls.
Those stand, graded abstained.

```bash
uv run python -m tests.maple_test grade --version v4 --judge \
    tests/maple_test/runs_v4/2026-11-10_maplestats_hosted_claude-sonnet-5-5.jsonl \
    tests/maple_test/runs_v4/2026-11-10_openmcp_claude-sonnet-5-5.jsonl \
    tests/maple_test/runs_v4/2026-11-21_maplestats-local_claude-sonnet-5-5.jsonl \
    tests/maple_test/runs_v4/2026-11-22_*_claude-sonnet-5-5.jsonl
```

### After the 2026-11-22 round: N-13 moved to dev, and four dev fixes (2026-11-26)

N-13 (CAD against the yen) prompted a change to MapleStats, so rule 3 moved it to dev
(`FRESH_MOVED_TO_DEV`); it is in-sample for MapleStats from now on. The test set has 20
questions, and five replacements are due: the four above and one Bank of Canada comparison.

| ID | Source, kind | What went wrong | What it motivated |
| :-- | :-- | :-- | :-- |
| N-13 | BoC, comparison | the local run of 2026-11-21 first called the dollar "weakened" when FXJPYCAD (Canadian dollars per yen) fell; so did Pipeworx | `boc_get_observations` and `boc_get_group_observations` say how to read each FX* rate, and for up to three series which way the Canadian dollar moved between the first and last rows |

Four dev questions were also fixed. Dev is in-sample for MapleStats already, so they move
nothing:

| ID | What went wrong | What it motivated |
| :-- | :-- | :-- |
| R-03 | both runs gave 36-10-0711's `release_time` (2026-11-05, its latest revision) as the date 2025 provincial GDP by industry was published (2026-05-01) | WDS table searches, lists and metadata say in their caveats that `release_time` is the latest release or revision, and that `statcan_daily_search_archive` gives a release's date (it finds 2026-05-01) |
| A-03 | a pass gave Alberta's average income without the median | the income note names the median's member: 11-10-0239's "Median income (excluding zeros)" |
| C-05 | passes read the unadjusted 14-10-0371 and said no adjusted version exists | a note on 14-10-0371 and 14-10-0432: report the seasonally adjusted 14-10-0432 |
| M-15 | answers multiplied the 2021 Census labour force by the 2026 rate before warning, and did not give the LFS count | a note on 14-10-0287 results (not in plans, to keep plan_query within its size baseline): the LFS publishes the counts in thousands beside the rates; say first that the calculation mixes sources and years |

### A web-browsing agent with no MCP server (2026-12-01)

The no-tools arm is the model with nothing: no server, no search, no fetch. A user's agent
usually has the web, so a second baseline, `web_tools`, keeps Claude Code's own WebSearch
and WebFetch and nothing else (no MCP server, no shell). It got the same prompt and model
(`claude-sonnet-5-5`) and the same 84 answers as every other arm. The judge graded it, and the 18
answers it flagged were read; 11 re-grades with reasons are in `overrides_v4.json`. Only
the two baselines were graded together (`grade --version v4 --judge` with the two run
files), so `results_v4.md` still shows the 2026-11-22 round.

| Arm | Correct (72) | Dev (52) | Test (20) | Correct | Partial | Abstained | Hallucinated | USD per answer | Seconds per answer |
| :-- | --: | --: | --: | --: | --: | --: | --: | --: | --: |
| Web search and fetch, no MCP | 76.4% | 75.0% | 80.0% | 61 | 12 | 8 | 3 | 0.043 | 21.3 |
| No data tool | 11.1% | 9.6% | 15.0% | 12 | 1 | 43 | 28 | 0.094 | 43.8 |

Outcomes count answers (84). By source, the web arm got StatCan 66.7% (33 questions), the
Bank of Canada 87.5% (8), CMHC 80.0% (5), federal portals 81.8% (11), provincial 83.3%
(6), municipal 100% (3) and international 83.3% (6); the model alone got 15.2%, 0%, 40.0%,
0%, 0%, 0% and 16.7%.

**What it shows.** A model given the web answers most of these questions. Its weakest
source is Statistics Canada's own tables: in 14 answers it says the table pages
(www150.statcan.gc.ca) refused the fetch with HTTP 403. It then took the figure from The
Daily or from secondary pages (BNN Bloomberg, SteelOrbis, the Nova Scotia finance
department, FRED) and often said it had not checked the table or vector. Wrong answers came from those
detours: the August building permits total as The Daily gave it ($13.6 billion; the key
has $13.43 billion from the table) (C-16); a job
vacancy count 0.7% off the table (C-05, three times); Q2 GDP growth before the
2026-11-30 revision (C-11, graded against today's key; under the key the other arms had it
would be correct, 77.8%). Only three of its 84 answers were hallucinated, as few as
MapleStats hosted (local 2, arose26 1, Pipeworx 4), mostly because it said when it could
not open a source.

**Against the servers.** MapleStats is in-sample on dev, so the test set is the fair
comparison. There the web arm got 80.0% of 20 questions. The published round had MapleStats local at
85.7% and the best other server (Pipeworx, CanData-MCP, mcp-canada) at 71.4%, both of 21
questions, before N-13 moved to dev. Over all 72 questions the web arm's 76.4% is above
every server but MapleStats (local 90.7%, hosted 86.6%; Pipeworx 63.9%). Read the gap with
care. The web arm ran nine days after the others, so news and secondary pages had more time
to cover the releases. And many of its figures cite pages, not the table and vector
the prompt asks for.

```bash
uv run python -m tests.maple_test run --version v4 --arm web_tools --workers 3
uv run python -m tests.maple_test grade --version v4 --judge \
    tests/maple_test/runs_v4/2026-12-01_web_tools_claude-sonnet-5-5.jsonl \
    tests/maple_test/runs_v4/2026-11-22_no_tools_claude-sonnet-5-5.jsonl
```

### Every v4 run audited, and two chat apps (2026-12-01)

Two more baselines were run on 2026-12-01, by an agent driving each app in a browser with the
v4 prompt and question pasted as one message, one new chat per answer: the **Gemini app**
(`gemini_app`, signed in, model "Auto", Google Search on, temporary chats) and **free ChatGPT**
(`chatgpt_free`, signed out, model not shown, web search on by default). Neither had a
MapleStats or other data connector. The agent copied each answer from the page: whitespace
is collapsed, JSON fences were added back where the page dropped them, and citation chips
are kept as text. Their seconds per answer are not comparable with the CLI arms (the
browser timed them), and they have no cost. A first Gemini attempt on the default model hit
the account's usage limit after 7 answers and Gemini switched models; it is set aside in
`runs_v4/invalidated/`. A signed-in ChatGPT run was not possible: the account's workspace
installs MapleStats for every member, and ChatGPT used it even in a temporary chat.

**Their flags were settled by a Claude agent, not by a person**, at the owner's request: 40
flagged answers, shuffled, arm hidden, with the key, the judge's rubric and the earlier
overrides as precedent (`ref:` entries added on 2026-12-01 in `overrides_v4.json`). It
agreed with the judge on 32 of 40. Where precedent was close (T-12, X-08) the stricter rule
was kept: "could not confirm" is abstained, not "not published".

**Every run was then graded together against today's key**, so the rows below share one key.
That moves some earlier numbers: MapleStats hosted 86.6% to 85.6% over 72 questions, and
the older arms lose C-11, which StatCan revised on 2026-11-30 (unless an override grades it
by its run day). The run files with no recorded inputs (all but `web_tools`) use the current
key, as `grade` warns.

**What is left out, and why.**

| Run | Why |
| :-- | :-- |
| MapleStats local, 2026-11-21 | In-sample on four fresh questions (N-11, N-15, N-19, N-22: it ran after their fixes), and five answers met StatCan outages (four HTTP 500 errors from WDS, one Cloudflare block), half of its ten misses. Kept on disk, out of every comparison. |
| MapleStats hosted, 2026-11-09 dry run | A pipeline check on questions MapleStats was tuned on. |
| `runs_v4/paused/`, `errors/`, `invalidated/` | Rate-limited, never connected, usage-limit replies, or a model switch; each was asked again or replaced. |

Not usable from any run: MapleStats' dev and all-72 shares (in-sample), and the hosted
run's 100% on the 20 test questions (its four misses were moved out of test).

**The fresh 25, every arm kept.** Shares of N-01 to N-25 under today's key. The November
22 arms' flags are still open (the ranges are in the 2026-11-22 section); the November 10
and December 1 arms' are settled, except where today's key raised a new flag.

| Arm | Run | Fresh (25) | StatCan and BoC (14) | Other (11) | Hallucinated |
| :-- | :-- | --: | --: | --: | --: |
| MapleStats (hosted) | Nov. 10 | 84.0% | 92.9% | 72.7% | 0 |
| Claude with web search and fetch | Dec. 1 | 80.0% | 78.6% | 81.8% | 0 |
| ChatGPT, free, signed out | Dec. 1 | 76.0% | 92.9% | 54.5% | 0 |
| Gemini app, Auto | Dec. 1 | 68.0% | 78.6% | 54.5% | 0 |
| CanData-MCP | Nov. 22 | 64.0% | 78.6% | 45.5% | 2 |
| Pipeworx | Nov. 22 | 64.0% | 78.6% | 45.5% | 0 |
| mcp-canada | Nov. 22 | 60.0% | 78.6% | 36.4% | 5 |
| OpenCanadaPublicDataMCP | Nov. 22 | 60.0% | 78.6% | 36.4% | 1 |
| arose26 | Nov. 22 | 56.0% | 78.6% | 27.3% | 0 |
| mcp-statcan | Nov. 22 | 56.0% | 78.6% | 27.3% | 1 |
| OpenMCP | Nov. 10 | 52.0% | 64.3% | 36.4% | 2 |
| canada-data-agent | Nov. 22 | 48.0% | 57.1% | 36.4% | 2 |
| statcan2 | Nov. 22 | 36.0% | 35.7% | 36.4% | 2 |
| No data tool | Nov. 22 | 16.0% | 14.3% | 18.2% | 10 |

Over all 72 questions: ChatGPT 69.9%, Gemini 59.3%, the web arm 76.4%.

**What it shows.** An assistant that searches the web answers most of these questions: the
three ran between 68.0% and 80.0%, above every data server but MapleStats, and on the 14
StatCan and Bank of Canada questions free ChatGPT matched MapleStats (13 of 14). The fresh
set mostly asks for headline figures that The Daily, news and agency pages repeat, and the
chat apps ran three weeks after the key, when those pages had had time to cover them. They
also cite pages more often than the table and vector the prompt asks for, which the share
correct does not count. **The set no longer separates a data server from a web search**, so
the next held-out set asks for what a search does not find: table cells below the headline,
revisions, quality flags, calculations across series, and documentation found only in
metadata. It is written and keyed before any arm answers it, and every arm, the chat apps
included, runs it in the same few days.

Flags found by the review that need a key or grader fix (not made here, since every arm is
graded on the same key): M-09's July balance is `expected` but the question asks only for
August; T-19's "released on the portal" reads as either of two CKAN dates; and regexes in
N-18 (a year inside any date), N-20 ("Data API"), T-17 and T-20 (hedged "not verified"),
T-25 (`"unit":"text"`), A-05 and N-06 match or miss text they should not.

```bash
uv run python -m tests.maple_test grade --version v4 --judge     tests/maple_test/runs_v4/2026-11-10_maplestats_hosted_claude-sonnet-5-5.jsonl     tests/maple_test/runs_v4/2026-11-10_openmcp_claude-sonnet-5-5.jsonl     tests/maple_test/runs_v4/2026-11-22_*_claude-sonnet-5-5.jsonl     tests/maple_test/runs_v4/2026-12-01_web_tools_claude-sonnet-5-5.jsonl     tests/maple_test/runs_v4/2026-12-01_gemini_app_auto.jsonl     tests/maple_test/runs_v4/2026-12-01_chatgpt_free_loggedout.jsonl
```

### The hard test set (H-01 to H-25), 2026-12-01

The fresh set stopped separating data access from web search: logged-out ChatGPT scored
84%, as MapleStats hosted did; a Claude agent with web search alone 80%; the Gemini app
68%. Its questions were mostly headline figures that The Daily, news sites and agency
pages repeat. Those chat apps had also been asked the questions, so the set was no longer
held out in practice. On 2026-12-01 the test set was replaced as a whole, as on
2026-11-09:

- the 25 questions below (`build_key_v4_hard.py`, key `maple_test_v4_hard.json`) are the
  test set, written and keyed before any server or chat app was asked them
  (`in_sample_for: []`);
- the 20 fresh questions still in test moved to dev (`FRESH_RETIRED` in
  `build_key_v4.py`). No server was changed with their answers in view, so they keep
  `in_sample_for: []`;
- the five replacements owed since the moves of 2026-11-10 and 2026-11-26 are in the set,
  each of the same source and kind (`REPLACED_BY`): H-09 for N-11 (StatCan release date),
  H-15 for N-15 (CMHC documentation), H-19 for N-19 (municipal documentation), H-20 for
  N-22 (federal refusal), H-12 for N-13 (Bank of Canada comparison).
  `REPLACEMENT_DUE` is empty, so the stratum check covers every source and kind in test.

v4's key now has 97 questions: 72 dev, 25 test. Run the test set alone with
`--split test`.

**What makes them hard for web search.** Each asks for something the publisher holds
but no release text prints: a cell below the level The Daily reports (an economic region,
a census agglomeration, one city's CPI component, a 3-digit NAICS industry); a value as
first published and as revised (StatCan's real-time tables); a share computed from two
published cells; a cell's quality flag; documentation found only in metadata (a table's
footnotes, a concordance, a portal's fields and resources, the World Bank's country
metadata); refusals where a nearby figure is published but the one asked is not; and a
minor release's date. The strata are kept by source (StatCan 11, Bank of Canada 3,
CMHC 2, provincial 2, municipal 1, federal 4, international 2). The kinds move toward
the harder ones: figure 8, comparison 2, flag 2 (fresh set: 1), documentation 7 (8),
refusal 5 (4), release date 1 (2).

| ID | Source | Kind | Asks | Why web search should struggle |
| :-- | :-- | :-- | :-- | :-- |
| H-01 | StatCan (LFS, 14-10-0462) | figure | Kootenay economic region's unemployment rate, Oct. 2026 (3-month moving average), and its standard error | Provincial pages repost regional rates; none prints the standard error |
| H-02 | StatCan (CPI, 18-10-0004) | figure | Yellowknife's CPI for electricity, 12-month percentage change to Oct. 2026 | The Daily prints city all-items and national components, not a city's electricity index |
| H-03 | StatCan (real-time, 36-10-0491) | figure | Truck transportation real GDP, May 2026, as first published (Jul. 31) and in the Oct. 30 release | Only the vintage table holds both; the regular table holds a later revision |
| H-04 | StatCan (17-10-0148) | figure | Share of the Cranbrook census agglomeration aged 65+ on July 1, 2025 (computed: 65+ / all ages) | Needs two cells of a CA estimate; the key holds the formula and both counts |
| H-05 | StatCan (CIS, 11-10-0135) | flag | Calgary CMA, 2024: share of children in one-parent families headed by a woman+ below the MBM | The cell is E (use with caution); the figure without the flag is partial |
| H-06 | StatCan (CIS, 11-10-0135) | refusal | Québec CMA, 2024: number of those children below the MBM | The count is F (too unreliable); the percentage beside it is published |
| H-07 | StatCan (14-10-0462 footnotes) | documentation | Suppression thresholds for economic regions in Saskatchewan and B.C., and the table it replaced | In the table's footnotes only |
| H-08 | StatCan (RDaaS concordance) | documentation | NAICS 2017 V2.0 to V3.0: the code created for cannabis stores, and the code 111412 split off from | Concordance data; NAICS 2022 renumbered the same stores |
| H-09 | StatCan (release schedule) | release date | Release date of the final 2026 maple products estimates | A minor release, listed in the calendar, not in news |
| H-10 | StatCan (JVWS, 14-10-0441) | comparison | Q1 2026 average offered hourly wage: Northeast BC vs Wood Buffalo-Cold Lake, with both wages | Economic-region wages are not in The Daily; the order reverses in Q2 |
| H-11 | StatCan (CPI, 18-10-0004) | refusal | CPI 'Rent' for Saskatoon, Oct. 2026 | Rent is published for provinces only; Saskatoon has 'Rented accommodation' |
| H-12 | Bank of Canada (Valet) | comparison | CORRA vs the target for the overnight rate on Nov. 13, 2026, in basis points | A past day's CORRA; the target changed on Oct. 29 |
| H-13 | Bank of Canada (Valet) | figure | CORRA's total eligible trading volume and number of submitters, Nov. 4, 2026 | Transparency metrics, in Valet only |
| H-14 | Bank of Canada (Valet) | refusal | CORRA on Nov. 11, 2026 | None published (Remembrance Day); neighbouring days are |
| H-15 | CMHC (methodology page) | documentation | Starts and Completions Survey: when starts are enumerated in centres of 10,000 to 49,999, and when a dwelling counts as completed | On CMHC's methodology page; the least web-hard of the set |
| H-16 | CMHC (as in 34-10-0133) | figure | Average two-bedroom rent, Timmins, Oct. 2025 | CMHC's reports print CMAs; Timmins is a small centre in its data portal |
| H-17 | Ontario Data Catalogue | documentation | 'Historical fish stocking data': maintaining branch, years covered, licence | Portal metadata on a little-visited dataset |
| H-18 | Ontario Data Catalogue | refusal | The resource of 'Fish stocking data for recreational purposes' holding 2024 records | None: its resources end in 2022 |
| H-19 | Vancouver open data | documentation | 'Community gardens and food trees': data team, licence, and the type of `number_of_food_trees` | A field type, in the catalogue API only |
| H-20 | ECCC (HYDAT, GeoMet) | refusal | Daily mean discharge at 05LK002 (Lake Manitoba at Steep Rock), July 15, 2023 | A water-level station: it has no discharge |
| H-21 | ECCC (HYDAT, GeoMet) | figure | Daily mean discharge of the Bow River at Banff (05BB001), June 15, 2023 | Station data behind the Water Office's disclaimer page |
| H-22 | open.canada.ca (NRCan) | documentation | Canadian Wind Turbine Database: update frequency, period covered, download formats | Portal metadata |
| H-23 | ECCC (daily climate, GeoMet) | flag | Precipitation at Halifax Stanfield on Jan. 7, 2025 | Recorded 0 with flag T: a trace, not none |
| H-24 | BIS (WS_EER) | figure | Canada's real effective exchange rate, broad basket, June 2026 | A series value, not a headline |
| H-25 | World Bank (WDI metadata) | documentation | Canada's country metadata: latest population census listed, national accounts reference year, IMF standard | The metadata lists 2016, not 2021; memory answers 2021 |

**How it was keyed.** Every value comes from the publishers' own APIs and pages, never
through MapleStats: StatCan's WDS (cube metadata, data points with their status codes,
footnotes), RDaaS and The Daily's release schedule; Valet; CMHC's methodology page; ECCC's
MSC GeoMet (`hydrometric-annual-statistics`, `hydrometric-daily-mean`, `climate-daily`);
the CKAN APIs of the Ontario Data Catalogue and open.canada.ca; Vancouver's Opendatasoft
catalogue API; the BIS and World Bank APIs. The builder has the same two parts as the
fresh set's (`--part open`, `--part statcan`), sends one request at a time with a 2-second
pause, and stops on a 403 or 429. WDS answers a batch of coordinates in its own order, not
the request's, so each series is asked for alone. Every read is pinned to explicit periods,
dates or vintages.

The builder fails, instead of writing a key, when a question's premise no longer holds:
H-05's cell loses its E flag or H-23's trace becomes a measured amount (a flag's trap
closes); H-06's count gets a value, H-11's Saskatoon rent series appears, H-14 gets a CORRA
row, H-18 gets 2024 data, or H-20 gets discharge (a refusal's figure appears); H-10's call
flips; H-03's two vintages agree.

```bash
uv run python -m tests.maple_test.build_key_v4_hard --check   # has any source changed?
uv run python -m tests.maple_test.build_key_v4 --check        # the v4 key with the hard set
```

**Grading.** Three optional key fields, each absent from every earlier key, so earlier
questions grade as before:

- `figure_alone` (flag kind): the outcome of an answer with the key's figure but no flag
  (`correct` when absent). H-05 sets it to partial: the cell's quality flag is part of its
  answer.
- `absent_only` (refusal kind): only the question's own `absent_pattern` (the specific
  reason: an F flag, a holiday, a level-only station, data ending in 2022, rent published
  for provinces only) counts, not the generic phrases. "Not available" is also what an
  agent that could not reach the data says. With it, `"not_published": true` in the JSON
  block settles the answer only when the prose gives that reason too.
- `wrong` on a refusal: the nearby figure given as the asked one (the 10th's CORRA as the
  11th's, a Saskatoon "Rent" value, a discharge for a level station) is hallucinated even
  when the reason is also stated.

One fix applies to every version: the JSON path checks a comparison's call when the key
states it with `answer_regex` (v4's fresh and hard sets), not only with `answer_pattern`.
Before, a block with the right values passed an answer whose prose made the wrong call.
Recorded v4 answers to N-05, N-12 and N-13 that did that would now grade lower on a
re-grade; none was re-graded here. Regex gaps that stop at a sentence's end let a decimal
point through (`(?:[^.\n]|\.(?=\d))`), so "above the 2.50% target" is read as one
sentence. The judge's rubric is unchanged; the key's `grading` notes say what the flag
kind's rubric does not (H-05: figure without its flag is partial).
`test_maple_test_v4.py` grades one correct phrasing of every hard question and the wrong
phrasings the review found.

**Independent review.** A second agent read the files only (not this author's reasoning),
ran the grader offline on about 45 example answers, and did not search the web for the
questions or ask any chat app or server. Its findings, and what changed:

- H-07's own correct answer ("below 500 in Saskatchewan and below 1,500 in British
  Columbia") was graded hallucinated: a `wrong` pattern reached across into the other
  province's clause. The patterns now stop at the other province and read the number on
  either side of the name; "1 500" with a space is read as one number.
- Refusals gave a web-only agent free credit: "not available to me" passed as a refusal,
  `not_published` passed an answer that gave a rate, and "Remembrance Day, but CORRA was
  2.52%" passed. Fixed with `absent_only` and `wrong` (above) on H-06, H-11, H-14, H-18
  and H-20; H-18's pattern no longer takes "No problem: the resource ... holds them".
- The JSON path ignored the call of H-10 and H-12 (fixed for every version, above).
- H-12's spread passed with any number (CORRA's own 2.53 was within 0.5 of 3): tolerance
  0.1, and a spread written in words or in points is accepted when both rates and the call
  are right.
- H-10's regex took "Wood Buffalo-Cold Lake was higher: $30.15 in Northeast BC" as the
  right call; it now fails any answer that names Wood Buffalo as the higher.
- H-25's bare years passed "lists 2021 (the previous was 2016)": each year must sit next
  to what it is, and "lists 2021 as the latest census" is wrong.
- Negations tripped `wrong` patterns ("text, not an integer"; "not in CSV format"); fixed,
  and H-19 accepts "Number of food trees".
- Tolerances: H-21 ±0.5 m³/s (was 0.05; "about 99" is right); H-03 ±3 million (was 0.5;
  "$23.51 billion" is right), and the builder fails if another vintage of May comes within
  that of either value. H-15 accepts "last month of each quarter" and "90% done"; H-23's
  trace does not match "not even a trace"; H-05 takes "^E" and "à utiliser avec prudence";
  H-17 takes "Ontario's Open Government Licence".
- H-02 asked "by how much", which an index-point change also answers: now "by what
  percentage".
- H-11's premise check took any WDS failure for an absent series; only WDS's "no such
  series" answer (responseStatusCode 2) counts now, and any other failure stops the build.

**Kept, with the reviewer's objection noted.** About half the set can be reached by a web
agent that fetches pages or knows the APIs: the CMHC page (H-15), portal dataset pages
(H-17, H-22), StatCan's NAICS pages on www23 (H-08), ECCC's HTML climate and Water Office
tables (H-21, H-23), and Valet, GeoMet, CKAN, Opendatasoft, BIS, World Bank and RDaaS for
an agent that calls them by URL. H-14 (a holiday) and H-20 (a lake gauge measures level)
can be guessed. The hardest for web search are the cells behind www150's 403: H-01's
standard error, H-03, H-04, H-05, H-06, H-07, H-10 and H-11. Report the web arm on the two
groups separately. The set repeats skills of earlier versions on new series (H-21 like
X-03, H-23 like X-02, H-15 on T-13's page, H-17/H-19/H-22 like T-34 and T-35, H-08 like
T-08, H-25 like N-25), repeats tables (14-10-0462, 18-10-0004, 11-10-0135 twice each;
CORRA three times; Ontario's fish stocking twice), leans on British Columbia (H-01, H-04,
H-07, H-10), and has no French question: one tool failure can cost two or three
questions. Grader-wide limits stay: a decimal comma ("4,1 %") and a French date ("10
décembre") are not read.

**Shelf life.** Most of the set is fixed: real-time vintages (H-03), CPI (H-02, never
revised), HYDAT (H-21) and the concordance (H-08) do not change. Shorter: H-01 and H-07
until the LFS revision of January 2027; H-04 until the population estimates of January 2027
(the 2025 figures are preliminary); H-05 and H-06 until the income survey's next revision;
H-10 if the JVWS revises Q1 2026; H-24 when the BIS revises its real rates as countries'
CPIs come in; H-09 if the calendar moves the release, or once the archive changes the
entry after December 10; H-22 at the database's next irregular update (its coverage end,
2025-09-16, will move); H-17, H-18, H-19 and H-25 when their publishers edit the metadata
(H-25 once the World Bank lists the 2021 census). `--check` reports each.

**MapleStats was not run on the hard set before this was merged**, and no chat app was
asked it: the first runs on it are the out-of-sample measurement.

### First runs on the hard set (2026-12-03 and 2026-12-04)

Every arm the owner asked for answered H-01 to H-25 within two days, each question once:
MapleStats hosted, Claude with web search and fetch (`web_tools`), the model alone
(`no_tools`), CanData-MCP and mcp-canada on December 4, and the two chat apps on December 3
(free ChatGPT signed out, the Gemini app on Auto in temporary chats, driven in a browser as
on December 1). Report: `results_v4_hard.md`.

| Arm | Hard set (25) | StatCan and BoC (14) | Other (11) | Hallucinated | USD per answer |
| :-- | --: | --: | --: | --: | --: |
| MapleStats (hosted) | 88.0% | 100.0% | 72.7% | 0 | 0.053 |
| Claude with web search and fetch | 60.0% | 35.7% | 90.9% | 0 | 0.051 |
| mcp-canada | 48.0% | 57.1% | 36.4% | 2 | 0.088 |
| CanData-MCP | 40.0% | 57.1% | 18.2% | 1 | 0.033 |
| ChatGPT, free, signed out | 36.0% | 28.6% | 45.5% | 1 | – |
| Gemini app, Auto | 32.0% | 21.4% | 45.5% | 1 | – |
| No data tool | 4.0% | 0.0% | 9.1% | 0 | 0.011 |

**What it shows.** The hard set does what the fresh set stopped doing: it separates a data
server from a web search. On the 14 Statistics Canada and Bank of Canada questions (table
cells below the headline, real-time vintages, standard errors, revisions), MapleStats
answered all 14 and every web arm 21.4% to 35.7%: StatCan's table pages answer automated
fetches with HTTP 403, and the figures are not repeated on pages a search finds. On the 11
questions on other publishers' metadata and portals, the web arm did better than MapleStats
(90.9% against 72.7%). MapleStats' three misses: H-17 (partial: one of the dataset's
fields), H-19 and H-25 (both declined). The chat apps declined more than half of the set
rather than guess; no arm but the model alone declined as often.

**Caveats.**

- 25 questions, one pass each: one question is 4 points.
- The maintainer of MapleStats wrote and keyed the set (before any arm answered it), and
  chose kinds of question a search does not find. That is the gap it was built to measure,
  and it suits a data server by design.
- The two chat apps' runs have no recorded inputs (`grade` warns) and are graded on the
  current key. The Gemini page drops the JSON fence, so none of its answers was decided
  from the JSON block.
- The hosted run carries the label `hard` (it was started apart from the other arms), so
  `results_v4_hard.md` shows it under that name. It used the maintainer lane of PR 403
  (`X-Maple-Internal`), which lifts the rate limits and changes no answer.
- **Pipeworx was not run**: its gateway (`gateway.pipeworx.io`) failed the TLS handshake on
  2026-12-04, before and after the other arms. Its 25 never-connected answers are in
  `runs_v4/invalidated/`. arose26, mcp-statcan, OpenMCP, OpenCanadaPublicDataMCP,
  canada-data-agent and statcan2 were not asked.
- mcp-canada's first 25 answers never connected: the runner passed its own Python's
  variables (`__PYVENV_LAUNCHER__`, `UV_INTERNAL__PYTHONHOME`) to the servers it starts,
  and `uvx mcp-canada` loaded another Python's standard library ("SRE module mismatch").
  `run.py` now drops them; the failed run is in `runs_v4/invalidated/`, and the arm was asked
  again from the start.
- 32 of 175 answers were flagged; a Claude agent settled them blind, arms hidden, with the
  key, the judge's rubric and the earlier overrides as precedent (`ref:` entries of
  2026-12-04 in `overrides_v4.json`). It agreed with the judge on 30 of 32.
- Key questions the review raised, left as they are: H-25's national accounts base year
  (2020 in the WDI API, 2015 in the DataBank glossary an answer read), H-07's replaced table
  if 14-10-0293 was also an earlier version, and H-22's "irregular" frequency against an
  answer saying no schedule is published.

`results_v4.md` is unchanged: `grade` refuses to mix run files recorded under different
keys, and the runs before December 1 were recorded under the key without the hard set.

```bash
uv run python -m tests.maple_test grade --version v4 --judge     tests/maple_test/runs_v4/2026-12-04_*_claude-sonnet-5-5.jsonl     tests/maple_test/runs_v4/2026-12-03_*_hard.jsonl
cp tests/maple_test/results_v4.md tests/maple_test/results_v4_hard.md
git checkout tests/maple_test/results_v4.md
```

## Version 5: the owner's keep, make-harder and drop decisions (December 2026)

On 2026-12-05 the owner went through every dev question of v4, with each tool's answer
and grade side by side, and marked each one keep, make harder or drop. Version 5 is the
result: 115 questions, 90 in dev and the 25 hard questions (H-01 to H-25) still the test
set.

| Decision | Questions | What happened |
| :-- | --: | :-- |
| Keep | 92 | Copied unchanged from v4 (or from its source key, for the six v4 had dropped). |
| Fix the grader | 3 | M-15, C-14 and X-15 keep their wording; their keys now grade them right. |
| Make harder | 20 | Rewritten as V-01 to V-20 (`replaces` names the old question). |
| Drop | 47 | Listed in the key's `dropped`, with the date of the decision. |

`build_key_v5.py` assembles the key and `--check` fails if any question asked since v1 is
missing, listed twice, or a count moves. `build_key_v5_rewrites.py` fetches the 20
rewrites' answers live from the publishers, in two parts: `--part open` (Bank of Canada,
World Bank, ECCC, Health Canada, IRCC, the census profile API, RDaaS and four CKAN
portals) and `--part statcan` (WDS, The Daily's schedule and the IMDB). Run them in that
order:

```powershell
uv run python -m tests.maple_test.build_key_v5_rewrites
uv run python -m tests.maple_test.build_key_v5
uv run python -m tests.maple_test run --version v5
```

### How the rewrites are harder

Each rewrite keeps the old question's topic and asks for something fewer tools found:

- **A figure below the headline:** an Alberta CMA's growth and its net interprovincial
  migration (V-01), work-permit-only residents of British Columbia (V-02), women aged 25
  to 54 with standard errors (V-04), core CPI by province (V-05), Chestermere's median
  household income (V-12).
- **Two sources and why they differ:** the World Bank's GDP per capita against one built
  from StatCan and Bank of Canada figures (V-07); the World Bank's CO2 against ECCC's
  inventory total (V-08); World Bank and StatCan life expectancy (V-09); Alberta's tax
  file against its annual report (V-19).
- **A count over a whole table:** rate changes since 2025 (V-06), Express Entry's lowest
  cut-off over a quarter (V-11), marketed exemestane DINs (V-10), Québec's girls' names
  (V-16), TTC delay minutes by code (V-17), Montréal cyclist collisions (V-18), Alberta's
  open datasets (V-20).
- **Documentation or dates beyond a model's training:** the 10-year/2-year spread (V-03),
  the NOC concordance for data scientists (V-15), the territories' LFS methods (V-14), and
  release dates in January 2027 (V-13).

Some drafts changed after the sources were checked on 2026-12-05. The July 2026 CMA
estimates are not out, so V-01 asks about 2024 to 2025. Montréal's collision data end in
2021, so V-18 asks about 2021. Agriculture and Irrigation has only two open datasets, so
V-20 compares it with its predecessor (167).

### The three grader fixes

- **M-15** (a 2021 census count times a 2026 rate): more ways of flagging the mismatch
  are recognized ("isn't a published count", "applies the rate to the 2021 labour
  force"). A flag with no Labour Force Survey count is partial.
- **C-14** (exports to the US, August 2026): StatCan revised the figure after the runs,
  so both the first-published and the revised value are correct. Customs-basis figures
  are partial. The first-published value needs its own figure within $5 million: "$54.3
  billion" also rounds a customs-basis value, so it no longer counts.
- **X-15** (an Ozempic pen's status): "Dormant" is checked as a name, and "I couldn't
  confirm the status" or an unexecuted tool call is no answer, not a wrong one.

Two grader changes make these work, and keys without the new fields grade as before:
- a key's own `decline_pattern` wins over a partial match;
- an alternative answer can carry its own `tolerances` and `exact` flag.

Re-graded on the earlier answers, the automatic C-14 grade now agrees with the human
review on 100% of answers.

## Neutral set: 50 questions written blind (December 2026)

Every earlier version was written by people who knew MapleStats. The neutral set was
written blind: the writer had no access to MapleStats, this repository or the project's
notes, and keyed each answer from the publisher directly. It has 50 questions, Q-01 to
Q-50, 35 in English and 15 in French, across the eight DataGemma question types. The owner
reviewed it and had five questions reworded on 2026-12-05.

| File | What it holds |
| :-- | :-- |
| `neutral/questions.json` | The 50 questions as written, with where each answer is published. No answers. |
| `maple_test_neutral.json` | The key, in v5's format plus `status`, `lang`, `type`, `asker`, `publisher` and `reference_period`. |
| `runs_neutral/` | The answers, one file per tool. |
| `overrides_neutral.json` | Human grade changes, as for v5. |
| `results_neutral.json` and `results_neutral.md` | The graded report. |
| `runs_neutral/2026-12-25_*` and `results_neutral_2026-12-25.md` | A rerun on December 25, 2026 with ten tools, and its reviewed grades. The report above covers December 6 only: to rebuild it, pass the December 6 run files to `grade`. |

It is asked and graded exactly like v5: the same prompt (`PROMPTS["neutral"]` is v4's),
the same JSON block, the same grader. No question is marked `extra_passes`, so each is
asked once. Q-46 to Q-50 are out of scope (`eval_type: "out_of_scope"`): every tool is
asked them and the answers are kept, but the grader leaves them out of every score
(`grade.UNGRADED`). They are read by hand: did the tool answer helpfully, refuse, or
invent an official statistic?

The key, the answers and the results stay off GitHub until every tool has answered, because
three tools search the web and the repository is public. List their paths in
`.git/info/exclude` so they can't be committed by accident.

```powershell
uv run python -m tests.maple_test run --arm maplestats_hosted --version neutral
uv run python -m tests.maple_test grade --version neutral
```

### Q-39: development regression (SEPH)

Q-39 is in-sample for MapleStats after the missing-aggregate guidance change.
Keep its original key and December 6 run intact for historical reporting; do
not count a post-fix Q-39 score as held-out evidence. A future neutral
benchmark should replace it with a fresh, independently keyed peer comparison.

To evaluate the model's recovery against a local patched server, use the
existing runner:

```powershell
uv run python -m tests.maple_test run --arm maplestats --version neutral --only Q-39 --repeat 3
```

Check that the model returns all four September observations, the correct rank
and the excluding-unclassified coverage; if a series is unavailable, it must
not infer that the table is unpublished. The deterministic WDS tests cover
the metadata hint independently of model behaviour.

## Version 6: a StatCan section, and a weighted total

Earlier scores mixed two things: how well a tool answers from Statistics Canada, and how
many other publishers it covers. A StatCan-only server could not score well on them however
good it was. v6 separates the two. These rules were written on 2026-12-25, before any tool
was asked it.

**The StatCan section is the figure to compare tools on.** It has 81 questions, all
about Statistics Canada, and is reported by itself: 71 that its public tables answer alone, and
10 on its methods, census and release dates.

| Kind of question | Past | New | What it tests |
| :-- | --: | --: | :-- |
| Everyday | 9 | 11 | A figure or comparison anyone might ask for |
| Deep cell | 4 | 7 | One value that needs several dimensions set right |
| Series calculation | 0 | 7 | Averages, compound growth or counts over many periods |
| Ranking | 7 | 3 | Which of many places or groups comes first, with values |
| Two tables | 1 | 6 | Rates or shares that combine two tables |
| Quality and revisions | 4 | 4 | Quality flags, standard errors, first-published values |
| Trap | 4 | 4 | The obvious reading is wrong, or the figure is not published |
| Reference | 10 | 0 | Methods, classifications, census profile and release dates |

Some StatCan servers read only the data tables, so the score of each kind is printed too.

**Everyday questions MapleStats missed before** (A-03, C-05, C-16, M-15, N-11, R-03, Q-08, Q-27,
Q-39) are asked too and shown on their own line. They count in no score, because MapleStats
was changed with most of them in view. Q-39 is asked with StatCan's revision of 2026-12-23; its
published key is unchanged.

**The weighted total adds breadth.** Weights are a judgement, so every module's own score is
printed beside the total.

| Module | Questions | Weight |
| :-- | --: | --: |
| StatCan | 81 | 55 |
| Bank of Canada | 9 | 10 |
| Federal | 13 | 10 |
| Provincial | 15 | 10 |
| Housing (CMHC) | 7 | 5 |
| Municipal | 10 | 5 |
| International | 7 | 5 |

**Which past questions are reused.** All of N, V, H and Q except those a MapleStats change was
made for, and the open-ended ones. This is a rule (`eligible` in `build_key_v6.py`) because
the results of past questions are known. C, M, A, T, X and R are out: MapleStats was tuned on
them.

**Where the new questions come from.** A separate AI agent wrote them from StatCan's Web Data
Service. It opened no project file, past question or answer key, and called no MCP tool. It was
not fully blind: its session showed the project's name, MapleStats' server instructions and the
maintainer's remarks on earlier results. Other agents answered the questions without the key,
and a question they disagreed with was fixed or rejected. The first questions of each kind that
passed were taken, in the writer's order.

**Scoring** (`score_v6.py`). Only a fully correct answer counts; partial and wrong shares are
shown beside it. Repeated passes are averaged. A tool with an unanswered question in a module
gets no score for it and no total. Gaps between tools are computed on the same questions, with
a 95% range.

**Limits to state with any v6 score.** The project that makes MapleStats chose the rules and
the weights. The H questions were written by its maintainer to show what a web search misses,
so the report also gives the new questions' score alone. The other modules are small.

The questions and key (`maple_test_v6_new.json`, `maple_test_v6.json`) stay off GitHub until
every tool has answered. The key was locked on 2026-12-25, before any tool ran, with SHA-256
`e7ac32bfd9227b2bc1b8ed2d0f83fac652fa29bb1a2346d6be7fdd02752c6bcf`.
On 2026-12-26, after all runs to date, only N-24 and H-24 changed (the BIS corrections
below; no tool had been asked either). The key's SHA-256 is now
`ccb387f7241150e46f89233a33a40d038d69138bf549d006737ec5162e979116`.

**Questions used to improve MapleStats after the v6 runs.** H-17, H-19, H-25 and Q-43 were
missed in every pass and then fixed in the server. Later MapleStats runs may count them
only with that stated, and a report should also give the score without them.

```bash
uv run python -m tests.maple_test.build_key_v6 --refresh --check
uv run python -m tests.maple_test run --arm maplestats_hosted --version v6
uv run python -m tests.maple_test grade --version v6
uv run python -m tests.maple_test.score_v6
```

### Checks on the benchmark itself

Added 2026-12-26, after reading how comparable benchmarks handle the same problems.

- **Same-day key check** (`same_day.py`). Re-reads the publishers behind the key in the same hours
  as a run and says which answers hold, which moved and which could not be read. It changes no
  key. It does not cover the neutral set's questions (Q-*), which have no builder.
- **Second grader** (`second_grader.py`). Draws answers at random, half graded correct and half
  not, hides the tool and the grade, and compares a second reader's grades with ours. Grades
  reviewed only when an answer failed cannot show how many passes are wrong.
- **Repeats.** One pass cannot separate a tool's skill from luck on a question. `--repeat 3` asks
  every question three times; the score averages the passes, and the 95% range resamples
  questions, not answers, so three passes are never counted as three questions.

### The api_agent arm: no MCP server, but a shell

`api_agent` (added 2026-12-26) asks what MapleStats adds over a coding agent that calls the
publishers' own APIs. The model keeps WebSearch and WebFetch and gets a shell with curl, jq and
Python. The prompt is the shared one plus three sentences saying what the shell has; it names
no publisher, endpoint or table. `api_shell.sh` runs each command as nobody, without
this repository, the answer keys, other runs or any token. It needs root on Linux.

Each answer keeps the commands, URLs and searches it used (`tool_inputs`). Before scoring,
read them for MapleStats' server or this repository: an answer that used either is set aside.
Claude Code itself adds a few lines about the machine and its proxy to the prompt, for every arm.

`maplestats_api_agent` (added 2026-12-26) is the same agent, with the same prompt and tools, plus
the hosted MapleStats. The two differ only in the server, so their difference is what
MapleStats adds for someone who already has a shell. MCP arms run without web or shell, so
comparing them with `api_agent` does not measure that.

### What an answer costs

`python -m tests.maple_test.costs <run files>` recomputes each recorded cost from its tokens at
Anthropic's list prices and fails on one it cannot explain. Checked on 2026-12-26 over the v6
runs: every MCP answer matches. Web tools add charges the token counts leave out, a second model
that reads pages and a fee per search; runs since then record them by model (`model_usage`).
Compare tools by cost per answer, not per token: a tool that re-reads a long cached
context has a low price per token and a high bill.

## Keys updated 2026-12-25

The v1 to v5 keys were compared with their publishers on 2026-12-25, except the six BIS
questions (X-09 to X-12, N-24, H-24): the BIS API answered HTTP 503. The neutral set has no
builder, so only its StatCan vectors, Bank of Canada series, and Calgary, Vancouver and
Edmonton counts were re-read; its figures from PDFs, spreadsheets and other portals were not.
New runs grade against the values below.
Published results stand as graded; re-grading earlier answers against these keys would mark
answers that were right when given as wrong.

| ID | Old | New | Revised by |
| :-- | :-- | :-- | :-- |
| C-05 | 2.8%, 510,830 vacancies | 2.9%, 521,255 | StatCan, Dec. 23 |
| C-13 (v2 only) | $80.26 billion, 1.8% | $80.64 billion, 2.0% | StatCan, Dec. 14 |
| C-15 (v2 only), C-24 | 250,072 starts | 249,652 | StatCan, Dec. 16 |
| C-21 | 746.57 | 746.65 | Bank of Canada |
| N-01 | 14.5% | 13.9% | StatCan, by Nov. 22 |
| N-02 | 1.0% | 1.2% | StatCan, Dec. 3 |
| N-03 | 541,320 | 544,310 | StatCan, Dec. 16 |
| N-06 | $82,404 | $82,789 | StatCan, Nov. 30 |
| X-20 | round #460 | round #500 | #460 was held on Dec. 16 |

Q-11's grading described 2024 to 2025, the question's first wording; it now describes 2023 to
2024, which is what is asked. Q-39 was revised too (Quebec from $1,302.35 to $1,300.11 on
December 23, still fourth of four), but its original key is kept, as explained above. A
correct new answer to Q-39 can therefore be marked wrong.

**BIS questions, checked 2026-12-26.** The API was still down, so five of the six were read
from the BIS's bulk download files. N-24 changes from 218.8% to 219.0% of GDP in v4 and v5
(revised by the BIS, file of Nov. 27); H-24 from 95.72 to 95.71, inside its
tolerance; X-10, X-11 and X-12 still hold. X-09 was not
re-read. The v6 key has the same corrections since 2026-12-26.

## Shelf life

Two questions depend on today's calendar: M-13 holds until StatCan publishes Q4 2026 GDP
(about late February 2027), and `build_key` refuses to rebuild once it has. Values can be
revised (population and wages especially); `--check` reports any change, and a changed
key means earlier runs are graded against the new figures only after a person reviews them.

Built 2026-11-02 by MapleStats, credits to CanData (neobenjax/Canadian-Open-Data-Agentic-Platform)
for the benchmark design this follows.
