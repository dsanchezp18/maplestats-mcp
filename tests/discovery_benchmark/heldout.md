# Held-out question set, 2026-12-31 (issue #435)

183 new English and French questions, run once against `search_tools` and `plan_query` as they
are on `main`. No ranker, description or planner term was changed. **Do not tune anything on
these questions**; once something is tuned on them they stop measuring what new questions
would show.

## What the set is

[`heldout.json`](heldout.json), 109 English and 74 French:

| group | n | what it asks |
|---|---:|---|
| the eight Phase 1 categories | 104 | figures and datasets, in everyday wording |
| `contents` | 53 | what is inside the data: table breakdowns (19), PUMF variables (11), open-data columns (10), census characteristics (5), other publishers' sheets and line items (8) |
| `other` | 26 | sources added since Phase 1 (recalls, processing times, salaries, tariffs, charities and others) |

**Limits of the key.**

- One AI session wrote the questions and the accepted tools. **No second reviewer, human or AI,
  has checked them** (`reviewed: false`), and no francophone has read the French.
- The author had read the first line of each tool's description, some full descriptions, and
  parts of `baseline.md` (which lists past misses) before writing. No ranker was run on a
  question before the key was written. This is less blind than the issue asks.
- Accepted tools were checked against the tool catalogue. One error of that kind was found
  after the first run and fixed: four column questions about Calgary, Vancouver and Edmonton
  data accepted `ckan_` tools, which cannot read those portals. `search_tools` R@1 went from
  0.437 to 0.432 and MRR from 0.569 to 0.566; R@5 and R@10 did not move.
- The Phase 1 review added 76 accepted tools and removed 20, and barely moved the overall
  score. A review of this set would probably change single questions.

## Results, new against old

`main` at d382cf83, 552 tools indexed, fastmcp 4.2.6, offline. The old set is in-sample: tool
descriptions and the ranker were reworded and tuned on it.

| | n | R@1 | R@5 | R@10 | MRR |
|---|---:|---:|---:|---:|---:|
| `search_tools`, old | 129 | 0.67 | 0.91 | 0.95 | 0.77 |
| `search_tools`, new, all | 183 | 0.43 | 0.74 | 0.83 | 0.57 |
| `search_tools`, new, the eight old categories | 104 | 0.36 | 0.67 | 0.81 | 0.50 |
| `plan_query`, old | 105 | 0.61 | 0.90 | 0.92 | 0.71 |
| `plan_query`, new, all | 176 | 0.47 | 0.76 | 0.84 | 0.59 |
| `plan_query`, new, the eight old categories | 98 | 0.50 | 0.87 | 0.90 | 0.66 |

By question type (old / new):

| `search_tools` | n | R@1 | R@5 | R@10 | MRR |
|---|---:|---:|---:|---:|---:|
| statcan | 25 / 20 | 0.84 / 0.15 | 0.96 / 0.40 | 0.96 / 0.55 | 0.89 / 0.25 |
| boc | 12 / 10 | 0.75 / 0.40 | 1.00 / 0.90 | 1.00 / 0.90 | 0.83 / 0.62 |
| cmhc | 12 / 10 | 0.58 / 0.30 | 1.00 / 0.70 | 1.00 / 0.70 | 0.77 / 0.45 |
| ckan_federal | 12 / 10 | 0.75 / 0.30 | 0.92 / 0.70 | 0.92 / 0.90 | 0.81 / 0.45 |
| ckan_provincial | 12 / 12 | 0.42 / 0.17 | 0.67 / 0.42 | 0.83 / 0.83 | 0.55 / 0.31 |
| municipal | 16 / 14 | 0.88 / 0.64 | 1.00 / 0.93 | 1.00 / 1.00 | 0.92 / 0.78 |
| multi_source | 20 / 14 | 0.50 / 0.50 | 0.95 / 0.86 | 1.00 / 0.93 | 0.70 / 0.66 |
| ambiguity | 20 / 14 | 0.55 / 0.43 | 0.80 / 0.64 | 0.85 / 0.79 | 0.67 / 0.55 |
| contents | - / 53 | 0.38 | 0.75 | 0.79 | 0.53 |
| other | - / 26 | 0.85 | 0.96 | 0.96 | 0.90 |
| English | 76 / 109 | 0.67 / 0.40 | 0.91 / 0.75 | 0.93 / 0.83 | 0.77 / 0.56 |
| French | 53 / 74 | 0.66 / 0.47 | 0.92 / 0.72 | 0.96 / 0.82 | 0.78 / 0.57 |

| `plan_query` | n | R@1 | R@5 | R@10 | MRR |
|---|---:|---:|---:|---:|---:|
| statcan | 18 / 18 | 0.17 / 0.33 | 0.56 / 0.83 | 0.61 / 0.83 | 0.31 / 0.56 |
| boc | 8 / 10 | 1.00 / 0.70 | 1.00 / 0.80 | 1.00 / 0.80 | 1.00 / 0.73 |
| cmhc | 6 / 8 | 1.00 / 0.88 | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 0.94 |
| ckan_federal | 5 / 8 | 0.40 / 0.00 | 0.80 / 0.75 | 0.80 / 0.88 | 0.60 / 0.36 |
| ckan_provincial | 12 / 12 | 0.42 / 0.33 | 0.83 / 0.83 | 1.00 / 1.00 | 0.57 / 0.54 |
| municipal | 16 / 14 | 0.94 / 0.71 | 1.00 / 0.86 | 1.00 / 0.86 | 0.95 / 0.78 |
| multi_source | 20 / 14 | 0.55 / 0.29 | 1.00 / 0.86 | 1.00 / 0.86 | 0.71 / 0.50 |
| ambiguity | 20 / 14 | 0.70 / 0.79 | 1.00 / 1.00 | 1.00 / 1.00 | 0.81 / 0.86 |
| contents | - / 53 | 0.32 | 0.60 | 0.77 | 0.45 |
| other | - / 25 | 0.64 | 0.68 | 0.72 | 0.66 |
| English | 60 / 105 | 0.62 / 0.44 | 0.88 / 0.74 | 0.92 / 0.82 | 0.71 / 0.57 |
| French | 45 / 71 | 0.60 / 0.51 | 0.91 / 0.79 | 0.93 / 0.86 | 0.72 / 0.63 |

`contents` by kind:

| | n | `search_tools` R@5 | MRR | `plan_query` R@5 | MRR |
|---|---:|---:|---:|---:|---:|
| table breakdown | 19 | 0.42 | 0.25 | 0.89 | 0.60 |
| PUMF variable | 11 | 1.00 | 0.64 | 0.45 | 0.36 |
| open-data columns | 10 | 0.90 | 0.68 | 0.50 | 0.39 |
| census characteristic | 5 | 0.80 | 0.57 | 0.40 | 0.21 |
| other publisher | 8 | 1.00 | 0.85 | 0.38 | 0.41 |

Counting `data_search` as an accepted answer, or not, changes no R@5: `search_tools` puts it in
the top five for 1 of the 183 questions.

## Is the right table found?

The scores above are about tools. Phase 3 is about tables and variables, so the 19 table
breakdown questions were also put, as short topic words, to the two searches that exist today:
`data_search` (added 2026-12-30, after the Phase 3 note was written) and `wds_search_cubes`.
Live calls; [`heldout_tables.py`](heldout_tables.py) holds the words, the judgement of which
tables answer, and the scoring, and [`heldout_tables.json`](heldout_tables.json) the hits.

| n = 19 | R@1 | R@5 | R@10 | MRR |
|---|---:|---:|---:|---:|
| `data_search` | 0.63 | 0.68 | 0.74 | 0.65 |
| `wds_search_cubes` | 0.53 | 0.68 | 0.68 | 0.57 |

Both miss, in the top five, police-reported crime by type of violation (table 35-10-0177,
titled "Incident-based crime statistics"), low income of seniors against children (11-10-0135)
and part-time wages by industry (14-10-0064), each asked in English and, for two of the three,
in French. In the last two the wanted words are member names inside a dimension, not words of
the title: that is the case a dimension index would fix.

The topic words and the relevance judgement are the author's; the judgement was made after
seeing the hits, from each table's dimensions. 19 questions is a small sample.

## Recommendation: do not build Phase 3 as scoped

Phase 3 as proposed (an offline index of datasets and variables behind a new
`discover_datasets` tool) is not justified by this set.

1. **The tool it proposes now mostly exists.** `data_search` already searches the catalogues of
   every source and returns the call that reads each hit. On the table breakdown questions it
   finds an answering table in the top five as often as StatCan's own title search, and ranks
   it higher.
2. **The larger loss is before any index.** On unseen everyday StatCan questions `search_tools`
   has an accepted tool in the top five 40% of the time (retail sales, farms, births and
   manufacturing sales return unrelated tools). A dataset index does not change which tools
   `search_tools` returns, and `search_tools` returned `data_search` in the top five for 1
   question in 183, although the server instructions name it for "which table" questions. A
   new `discover_datasets` tool would face the same problem.
3. **The gap Phase 3 targets is real but narrow.** Table breakdowns named only by a dimension
   or member were missed by both searches. A smaller step would answer it: add StatCan
   dimension and member names to what `data_search` ranks, with no new tool, and measure it on
   the Phase 1 questions plus a table answer key.

Not measured here: whether the right PUMF file, portal dataset, census characteristic or CMHC
table is found once the right tool is chosen. Phase 3's case for PUMF variables is therefore
neither supported nor ruled out.

Routing fixes for the StatCan misses are a separate piece of work. If they are made, choose
them on the Phase 1 questions and judge them on this set once; do not edit descriptions to
win these questions.

## Run it

```bash
uv run python -m tests.discovery_benchmark --queries tests/discovery_benchmark/heldout.json
uv run python -m tests.discovery_benchmark.heldout_tables   # live, needs the network
```

[`heldout_results.json`](heldout_results.json) is the recorded run (every question's top ten
and plan).
