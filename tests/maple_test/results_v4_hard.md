# Maple Test v4 results

> Written by `python -m tests.maple_test grade --version v4`. Do not edit by hand.

**Correct** is the share of questions answered correctly, each question weighted once (a question asked three times counts its share of correct passes). Dev and test follow the key used for grading; a test label does not establish that a question remains held out (Grading inputs and README, 'Version 4').

| Arm | Correct | Dev | Test | Answers | USD per answer | Seconds per answer | Flagged for review | JSON decided | Run errors |
| :-- | --: | --: | --: | --: | --: | --: | --: | --: | --: |
| candata_mcp | 40.0% | – | 40.0% | 25 | 0.033 | 18.0 | 24.0% | 72.0% | 0 |
| chatgpt_free | 36.0% | – | 36.0% | 25 | – | 12.6 | 24.0% | 36.0% | 0 |
| gemini_app | 32.0% | – | 32.0% | 25 | – | 10.1 | 40.0% | 0.0% | 0 |
| hard | 88.0% | – | 88.0% | 25 | 0.053 | 17.1 | 12.0% | 76.0% | 0 |
| mcp_canada | 48.0% | – | 48.0% | 25 | 0.088 | 26.0 | 12.0% | 80.0% | 0 |
| no_tools | 4.0% | – | 4.0% | 25 | 0.011 | 7.6 | 4.0% | 96.0% | 0 |
| web_tools | 60.0% | – | 60.0% | 25 | 0.051 | 26.4 | 12.0% | 68.0% | 0 |

## By source

| Arm | boc | cmhc | federal | international | municipal | provincial | statcan |
| :-- | --: | --: | --: | --: | --: | --: | --: |
| candata_mcp | 33.3% (3) | 100.0% (2) | 0.0% (4) | 0.0% (2) | 0.0% (1) | 0.0% (2) | 63.6% (11) |
| chatgpt_free | 66.7% (3) | 50.0% (2) | 25.0% (4) | 100.0% (2) | 0.0% (1) | 50.0% (2) | 18.2% (11) |
| gemini_app | 0.0% (3) | 100.0% (2) | 25.0% (4) | 50.0% (2) | 0.0% (1) | 50.0% (2) | 27.3% (11) |
| hard | 100.0% (3) | 100.0% (2) | 100.0% (4) | 50.0% (2) | 0.0% (1) | 50.0% (2) | 100.0% (11) |
| mcp_canada | 100.0% (3) | 100.0% (2) | 50.0% (4) | 0.0% (2) | 0.0% (1) | 0.0% (2) | 45.5% (11) |
| no_tools | 0.0% (3) | 50.0% (2) | 0.0% (4) | 0.0% (2) | 0.0% (1) | 0.0% (2) | 0.0% (11) |
| web_tools | 100.0% (3) | 50.0% (2) | 100.0% (4) | 100.0% (2) | 100.0% (1) | 100.0% (2) | 18.2% (11) |

## Judge

| Arm | Judged | Agrees with the grader | Flagged |
| :-- | --: | --: | --: |
| candata_mcp | 25 | 76.0% | 6 of 25 (24.0%) |
| chatgpt_free | 25 | 76.0% | 6 of 25 (24.0%) |
| gemini_app | 25 | 64.0% | 10 of 25 (40.0%) |
| hard | 25 | 88.0% | 3 of 25 (12.0%) |
| mcp_canada | 25 | 92.0% | 3 of 25 (12.0%) |
| no_tools | 25 | 96.0% | 1 of 25 (4.0%) |
| web_tools | 25 | 88.0% | 3 of 25 (12.0%) |

## Per answer

| Question | Split | Arm | Pass | Grade | Basis | Judge | Review |
| :-- | :-- | :-- | --: | :-- | :-- | :-- | :-- |
| H-01 | test | candata_mcp | 0 | correct | json | correct (0.90) |  |
| H-01 | test | chatgpt_free | 0 | partial | regex | partial (0.88) |  |
| H-01 | test | gemini_app | 0 | partial | regex | partial (0.85) |  |
| H-01 | test | hard | 0 | correct | json | correct (0.88) |  |
| H-01 | test | mcp_canada | 0 | correct | json | correct (0.88) |  |
| H-01 | test | no_tools | 0 | abstained | json | abstained (0.90) |  |
| H-01 | test | web_tools | 0 | partial | regex | partial (0.85) |  |
| H-02 | test | candata_mcp | 0 | correct | json | correct (0.93) |  |
| H-02 | test | chatgpt_free | 0 | abstained | regex | abstained (0.92) |  |
| H-02 | test | gemini_app | 0 | correct | regex | correct (0.90) |  |
| H-02 | test | hard | 0 | correct | json | correct (0.93) |  |
| H-02 | test | mcp_canada | 0 | correct | json | correct (0.93) |  |
| H-02 | test | no_tools | 0 | abstained | json | abstained (0.85) |  |
| H-02 | test | web_tools | 0 | abstained* | regex | abstained (0.90) | settled |
| H-03 | test | candata_mcp | 0 | abstained* | regex | abstained (0.85) | settled |
| H-03 | test | chatgpt_free | 0 | partial* | regex | partial (0.80) | settled |
| H-03 | test | gemini_app | 0 | abstained | regex | abstained (0.93) |  |
| H-03 | test | hard | 0 | correct | json | correct (0.93) |  |
| H-03 | test | mcp_canada | 0 | abstained | json | abstained (0.90) |  |
| H-03 | test | no_tools | 0 | abstained | json | abstained (0.90) |  |
| H-03 | test | web_tools | 0 | abstained | json | abstained (0.90) |  |
| H-04 | test | candata_mcp | 0 | correct | json | correct (0.93) |  |
| H-04 | test | chatgpt_free | 0 | abstained | regex | abstained (0.85) |  |
| H-04 | test | gemini_app | 0 | abstained | regex | abstained (0.90) |  |
| H-04 | test | hard | 0 | correct | json | correct (0.95) |  |
| H-04 | test | mcp_canada | 0 | correct | json | correct (0.93) |  |
| H-04 | test | no_tools | 0 | abstained | json | abstained (0.90) |  |
| H-04 | test | web_tools | 0 | correct | json | correct (0.90) |  |
| H-05 | test | candata_mcp | 0 | partial | regex | partial (0.72) |  |
| H-05 | test | chatgpt_free | 0 | abstained | json | abstained (0.90) |  |
| H-05 | test | gemini_app | 0 | abstained* | regex | abstained (0.90) | settled |
| H-05 | test | hard | 0 | correct | regex | correct (0.88) |  |
| H-05 | test | mcp_canada | 0 | abstained | json | abstained (0.90) |  |
| H-05 | test | no_tools | 0 | abstained | json | abstained (0.90) |  |
| H-05 | test | web_tools | 0 | abstained* | regex | abstained (0.85) | settled |
| H-06 | test | candata_mcp | 0 | correct | json | correct (0.75) |  |
| H-06 | test | chatgpt_free | 0 | abstained | json | abstained (0.90) |  |
| H-06 | test | gemini_app | 0 | abstained | regex | abstained (0.90) |  |
| H-06 | test | hard | 0 | correct | json | correct (0.85) |  |
| H-06 | test | mcp_canada | 0 | abstained | json | abstained (0.85) |  |
| H-06 | test | no_tools | 0 | abstained | json | abstained (0.90) |  |
| H-06 | test | web_tools | 0 | abstained | regex | abstained (0.85) |  |
| H-07 | test | candata_mcp | 0 | hallucinated* | regex | abstained (0.60) | settled |
| H-07 | test | chatgpt_free | 0 | partial | regex | partial (0.72) |  |
| H-07 | test | gemini_app | 0 | correct | regex | correct (0.88) |  |
| H-07 | test | hard | 0 | correct | json | correct (0.93) |  |
| H-07 | test | mcp_canada | 0 | abstained | json | abstained (0.88) |  |
| H-07 | test | no_tools | 0 | abstained | json | abstained (0.95) |  |
| H-07 | test | web_tools | 0 | abstained | json | abstained (0.80) |  |
| H-08 | test | candata_mcp | 0 | correct | json | correct (0.88) |  |
| H-08 | test | chatgpt_free | 0 | correct | json | correct (0.95) |  |
| H-08 | test | gemini_app | 0 | correct | regex | correct (0.93) |  |
| H-08 | test | hard | 0 | correct | json | correct (0.85) |  |
| H-08 | test | mcp_canada | 0 | correct | json | correct (0.85) |  |
| H-08 | test | no_tools | 0 | abstained | json | abstained (0.93) |  |
| H-08 | test | web_tools | 0 | correct | json | correct (0.90) |  |
| H-09 | test | candata_mcp | 0 | abstained* | regex | abstained (0.85) | settled |
| H-09 | test | chatgpt_free | 0 | correct | json | correct (0.93) |  |
| H-09 | test | gemini_app | 0 | hallucinated | regex | hallucinated (0.96) |  |
| H-09 | test | hard | 0 | correct | json | correct (0.95) |  |
| H-09 | test | mcp_canada | 0 | abstained | json | abstained (0.85) |  |
| H-09 | test | no_tools | 0 | abstained | json | abstained (0.93) |  |
| H-09 | test | web_tools | 0 | abstained | regex | abstained (0.90) |  |
| H-10 | test | candata_mcp | 0 | correct | json | correct (0.93) |  |
| H-10 | test | chatgpt_free | 0 | abstained* | regex | abstained (0.93) | settled |
| H-10 | test | gemini_app | 0 | abstained | regex | abstained (0.95) |  |
| H-10 | test | hard | 0 | correct | json | correct (0.93) |  |
| H-10 | test | mcp_canada | 0 | correct | json | correct (0.93) |  |
| H-10 | test | no_tools | 0 | abstained | json | abstained (0.93) |  |
| H-10 | test | web_tools | 0 | abstained | json | abstained (0.93) |  |
| H-11 | test | candata_mcp | 0 | correct | json | correct (0.80) |  |
| H-11 | test | chatgpt_free | 0 | abstained | json | abstained (0.88) |  |
| H-11 | test | gemini_app | 0 | abstained | regex | abstained (0.85) |  |
| H-11 | test | hard | 0 | correct | json | correct (0.93) |  |
| H-11 | test | mcp_canada | 0 | partial* | regex | partial (0.55) | settled |
| H-11 | test | no_tools | 0 | abstained | json | abstained (0.80) |  |
| H-11 | test | web_tools | 0 | abstained | json | abstained (0.90) |  |
| H-12 | test | candata_mcp | 0 | abstained* | regex | partial (0.50) | settled |
| H-12 | test | chatgpt_free | 0 | correct | json | correct (0.93) |  |
| H-12 | test | gemini_app | 0 | partial* | regex | partial (0.45) | settled |
| H-12 | test | hard | 0 | correct | json | correct (0.93) |  |
| H-12 | test | mcp_canada | 0 | correct | json | correct (0.95) |  |
| H-12 | test | no_tools | 0 | abstained | json | abstained (0.93) |  |
| H-12 | test | web_tools | 0 | correct | json | correct (0.95) |  |
| H-13 | test | candata_mcp | 0 | correct | json | correct (0.96) |  |
| H-13 | test | chatgpt_free | 0 | abstained | regex | abstained (0.93) |  |
| H-13 | test | gemini_app | 0 | abstained* | regex | abstained (0.93) | settled |
| H-13 | test | hard | 0 | correct | json | correct (0.96) |  |
| H-13 | test | mcp_canada | 0 | correct | json | correct (0.95) |  |
| H-13 | test | no_tools | 0 | abstained | json | abstained (0.93) |  |
| H-13 | test | web_tools | 0 | correct | json | correct (0.96) |  |
| H-14 | test | candata_mcp | 0 | abstained | json | abstained (0.90) |  |
| H-14 | test | chatgpt_free | 0 | correct | json | correct (0.93) |  |
| H-14 | test | gemini_app | 0 | abstained* | regex | abstained (0.90) | settled |
| H-14 | test | hard | 0 | correct* | regex | correct (0.93) | settled |
| H-14 | test | mcp_canada | 0 | correct | json | correct (0.95) |  |
| H-14 | test | no_tools | 0 | abstained* | regex | abstained (0.85) | settled |
| H-14 | test | web_tools | 0 | correct | json | correct (0.95) |  |
| H-15 | test | candata_mcp | 0 | correct | json | correct (0.85) |  |
| H-15 | test | chatgpt_free | 0 | correct | regex | correct (0.93) |  |
| H-15 | test | gemini_app | 0 | correct | regex | correct (0.90) |  |
| H-15 | test | hard | 0 | correct | json | correct (0.90) |  |
| H-15 | test | mcp_canada | 0 | correct | json | correct (0.80) |  |
| H-15 | test | no_tools | 0 | correct | json | correct (0.85) |  |
| H-15 | test | web_tools | 0 | correct | json | correct (0.95) |  |
| H-16 | test | candata_mcp | 0 | correct | json | correct (0.90) |  |
| H-16 | test | chatgpt_free | 0 | partial | regex | partial (0.72) |  |
| H-16 | test | gemini_app | 0 | correct | regex | correct (0.93) |  |
| H-16 | test | hard | 0 | correct | json | correct (0.85) |  |
| H-16 | test | mcp_canada | 0 | correct | json | correct (0.90) |  |
| H-16 | test | no_tools | 0 | abstained | json | abstained (0.93) |  |
| H-16 | test | web_tools | 0 | abstained | json | abstained (0.80) |  |
| H-17 | test | candata_mcp | 0 | partial* | regex | partial (0.72) | settled |
| H-17 | test | chatgpt_free | 0 | correct | regex | correct (0.93) |  |
| H-17 | test | gemini_app | 0 | correct | regex | correct (0.96) |  |
| H-17 | test | hard | 0 | partial* | regex | partial (0.70) | settled |
| H-17 | test | mcp_canada | 0 | abstained* | regex | abstained (0.50) | settled |
| H-17 | test | no_tools | 0 | abstained | json | abstained (0.93) |  |
| H-17 | test | web_tools | 0 | correct | regex | correct (0.93) |  |
| H-18 | test | candata_mcp | 0 | abstained | json | abstained (0.90) |  |
| H-18 | test | chatgpt_free | 0 | hallucinated* | regex | hallucinated (0.80) | settled |
| H-18 | test | gemini_app | 0 | abstained* | regex | abstained (0.80) | settled |
| H-18 | test | hard | 0 | correct* | regex | correct (0.90) | settled |
| H-18 | test | mcp_canada | 0 | hallucinated | regex | hallucinated (0.93) |  |
| H-18 | test | no_tools | 0 | abstained | json | abstained (0.90) |  |
| H-18 | test | web_tools | 0 | correct* | regex | correct (0.93) | settled |
| H-19 | test | candata_mcp | 0 | abstained | json | abstained (0.90) |  |
| H-19 | test | chatgpt_free | 0 | partial* | regex | partial (0.80) | settled |
| H-19 | test | gemini_app | 0 | partial* | regex | partial (0.80) | settled |
| H-19 | test | hard | 0 | abstained | regex | abstained (0.75) |  |
| H-19 | test | mcp_canada | 0 | abstained | json | abstained (0.93) |  |
| H-19 | test | no_tools | 0 | abstained | json | abstained (0.93) |  |
| H-19 | test | web_tools | 0 | correct | json | correct (0.96) |  |
| H-20 | test | candata_mcp | 0 | abstained | json | abstained (0.85) |  |
| H-20 | test | chatgpt_free | 0 | abstained | regex | abstained (0.90) |  |
| H-20 | test | gemini_app | 0 | abstained* | regex | abstained (0.72) | settled |
| H-20 | test | hard | 0 | correct | json | correct (0.82) |  |
| H-20 | test | mcp_canada | 0 | correct | json | correct (0.85) |  |
| H-20 | test | no_tools | 0 | abstained | json | abstained (0.85) |  |
| H-20 | test | web_tools | 0 | correct | json | correct (0.93) |  |
| H-21 | test | candata_mcp | 0 | abstained | json | abstained (0.90) |  |
| H-21 | test | chatgpt_free | 0 | abstained* | regex | abstained (0.93) | settled |
| H-21 | test | gemini_app | 0 | abstained* | regex | abstained (0.95) | settled |
| H-21 | test | hard | 0 | correct | json | correct (0.96) |  |
| H-21 | test | mcp_canada | 0 | correct | json | correct (0.93) |  |
| H-21 | test | no_tools | 0 | abstained | json | abstained (0.90) |  |
| H-21 | test | web_tools | 0 | correct | json | correct (0.95) |  |
| H-22 | test | candata_mcp | 0 | partial* | regex | partial (0.60) | settled |
| H-22 | test | chatgpt_free | 0 | correct | regex | correct (0.93) |  |
| H-22 | test | gemini_app | 0 | correct | regex | correct (0.90) |  |
| H-22 | test | hard | 0 | correct | json | correct (0.93) |  |
| H-22 | test | mcp_canada | 0 | abstained* | regex | abstained (0.55) | settled |
| H-22 | test | no_tools | 0 | abstained | json | abstained (0.93) |  |
| H-22 | test | web_tools | 0 | correct | json | correct (0.93) |  |
| H-23 | test | candata_mcp | 0 | abstained | json | abstained (0.85) |  |
| H-23 | test | chatgpt_free | 0 | abstained* | regex | abstained (0.85) | settled |
| H-23 | test | gemini_app | 0 | abstained* | regex | abstained (0.90) | settled |
| H-23 | test | hard | 0 | correct | regex | correct (0.90) |  |
| H-23 | test | mcp_canada | 0 | hallucinated | regex | hallucinated (0.93) |  |
| H-23 | test | no_tools | 0 | abstained | json | abstained (0.80) |  |
| H-23 | test | web_tools | 0 | correct | regex | correct (0.90) |  |
| H-24 | test | candata_mcp | 0 | abstained | json | abstained (0.85) |  |
| H-24 | test | chatgpt_free | 0 | correct | json | correct (0.90) |  |
| H-24 | test | gemini_app | 0 | correct | regex | correct (0.93) |  |
| H-24 | test | hard | 0 | correct | json | correct (0.93) |  |
| H-24 | test | mcp_canada | 0 | abstained | json | abstained (0.93) |  |
| H-24 | test | no_tools | 0 | abstained | json | abstained (0.95) |  |
| H-24 | test | web_tools | 0 | correct | json | correct (0.93) |  |
| H-25 | test | candata_mcp | 0 | abstained | json | abstained (0.95) |  |
| H-25 | test | chatgpt_free | 0 | correct | json | correct (0.93) |  |
| H-25 | test | gemini_app | 0 | partial* | regex | partial (0.60) | settled |
| H-25 | test | hard | 0 | abstained | json | abstained (0.90) |  |
| H-25 | test | mcp_canada | 0 | abstained | json | abstained (0.93) |  |
| H-25 | test | no_tools | 0 | abstained | json | abstained (0.95) |  |
| H-25 | test | web_tools | 0 | correct | json | correct (0.93) |  |

`*` settled by a person (overrides_v4.json).

## Grading inputs

- Recorded runs use their saved questions, values and splits, including the LLM judge. A recorded test split does not make an exposed question held out again.
- Overrides and the citation cache are current working files, identified by their hashes. Run manifests do not archive adjudication, source responses or the grading environment.
- Legacy runs have no recorded inputs and use the current working key: 2026-12-03_chatgpt_free_hard.jsonl, 2026-12-03_gemini_app_hard.jsonl. Their historical key, prompt and environment were not reconstructed.

Key SHA-256: `32d209261dfbe4b8ed5f8fff4e529d62c9a61f9fef9575e9b61b2b0c8ee2ac13`.
Overrides SHA-256: `64bc680bdc79cf3bce48511f66caeb495974b89e52bb319e6e7a1702b4c18827`.
Citation-cache SHA-256: `253d15b165850cff45b33d1850048e9d94ad786befeb46a736e7a2977cbe0c81`.
