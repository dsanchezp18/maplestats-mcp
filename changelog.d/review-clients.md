### Changed

- Python, R and Julia clients: a call with `transform=` or `frequency=` gives the computed
  values as a numeric column, `transformed_value` (`transformed_<code>` for each Bank of Canada
  series), beside the published `value`. They were left as text in the metadata. Values
  combined to a longer period become the rows.
- Chat: **Figure check** compares only the periods an answer is likely to mean (the latest one
  against the one before, a year earlier or the first, and the periods it names), and accepts a
  percentage only from a change, a share or a gap between two percentages. On a long series it
  used to mark almost any wrong percentage as "Computed".
- Chat: `/stats` counts a question whose visitor left before the end as `abandoned`, and its
  tokens count toward the day's budget.

### Fixed

- R client: `ms_get_data()` lost the decimals after the fourth of a number inside a list, and
  `ms_search_tools()` those of a tool's argument limits.
- Python, R and Julia clients: `get_data()` warns when a map layer's result was cut
  (`exceeded_transfer_limit`).
- Julia client: the help and the README show how to pass an argument called `end`.
- Chat: an answer over more than 8 series kept only 8 in the table and in the figure check, with
  no notice. Both now cover the rest, and a line says how many series the chart draws.
- Chat: in French, correct figures in thousands or billions were marked "Introuvable".
- Website: a CI run that finished late for an older commit, or a scheduled rebuild after a
  failed one, could publish the wrong version of the site.
