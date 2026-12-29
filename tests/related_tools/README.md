# Tests of related tools

Small, reproducible tests of other tools that check official statistics.

## AI4OfficialStats 0.2.0

[`ai4officialstats_test.R`](ai4officialstats_test.R) tests the R package
[AI4OfficialStats](https://github.com/cran/AI4OfficialStats) on Canada's 2025
unemployment rates (Statistics Canada, Table 14-10-0287-01). Run on 2026-12-28:

| Test | Result |
| :-- | :-- |
| Sentence checker, 12 correct monthly figures | 10 or 11 marked `MISMATCH`, depending on the order of the rows |
| Sentence checker, 114 figures taken from another month | 11 or 20 marked `SUPPORTED`, depending on the order of the rows |
| Sentence checker, overall rate given as the youth rate, 12 months | 12 marked `SUPPORTED` |
| Sentence checker, correct youth rate, 12 months | 12 marked `MISMATCH` |
| Structured mode, wrong month or wrong series | All 24 marked `FAIL`; the 12 correct figures marked `PASS` |

The sentence checker is `verify_claim()`. It kept only the year of "June 2025" and
dropped "youth" from the indicator. The structured mode is `audit_stat_ai()`, where
the user supplies the official figure and every field of the claim.

Limits: one indicator, one country and one year. The official values were passed
through `evidence`, so the package's own search and download were not tested.

To run it, install the package and then:

```bash
Rscript tests/related_tools/ai4officialstats_test.R
```
