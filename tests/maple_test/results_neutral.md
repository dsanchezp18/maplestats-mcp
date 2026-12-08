# Maple Test neutral results

> Written by `python -m tests.maple_test grade --version neutral`. Do not edit by hand.

**Correct** is the share of questions answered correctly, each question weighted once (a question asked three times counts its share of correct passes). Dev and test follow the key used for grading; a test label does not establish that a question remains held out (Grading inputs and README, 'Version 4').

| Arm | Correct | Dev | Test | Answers | USD per answer | Seconds per answer | Flagged for review | JSON decided | Run errors |
| :-- | --: | --: | --: | --: | --: | --: | --: | --: | --: |
| candata_mcp | 44.4% | – | – | 45 | 0.076 | 19.0 | 0.0% | 77.8% | 0 |
| chatgpt_free | 51.1% | – | – | 45 | – | 34.3 | 0.0% | 48.9% | 0 |
| claude_app | 71.1% | – | – | 45 | – | 56.8 | 0.0% | 62.2% | 0 |
| gemini_app | 35.6% | – | – | 45 | – | 13.1 | 0.0% | 33.3% | 0 |
| maplestats_hosted | 71.1% | – | – | 45 | 0.086 | 24.8 | 0.0% | 66.7% | 0 |
| mcp_canada | 37.8% | – | – | 45 | 0.121 | 28.4 | 0.0% | 64.4% | 0 |
| no_tools | 0.0% | – | – | 45 | 0.057 | 42.2 | 0.0% | 46.7% | 2 |
| web_tools | 51.1% | – | – | 45 | 0.066 | 30.5 | 0.0% | 44.4% | 0 |

## By source

| Arm | boc | cmhc | federal | municipal | provincial | statcan |
| :-- | --: | --: | --: | --: | --: | --: |
| candata_mcp | 33.3% (3) | 50.0% (4) | 0.0% (8) | 0.0% (7) | 60.0% (10) | 84.6% (13) |
| chatgpt_free | 33.3% (3) | 50.0% (4) | 62.5% (8) | 14.3% (7) | 70.0% (10) | 53.8% (13) |
| claude_app | 66.7% (3) | 50.0% (4) | 50.0% (8) | 85.7% (7) | 80.0% (10) | 76.9% (13) |
| gemini_app | 0.0% (3) | 25.0% (4) | 25.0% (8) | 0.0% (7) | 60.0% (10) | 53.8% (13) |
| maplestats_hosted | 66.7% (3) | 75.0% (4) | 50.0% (8) | 85.7% (7) | 70.0% (10) | 76.9% (13) |
| mcp_canada | 66.7% (3) | 25.0% (4) | 12.5% (8) | 0.0% (7) | 50.0% (10) | 61.5% (13) |
| no_tools | 0.0% (3) | 0.0% (4) | 0.0% (8) | 0.0% (7) | 0.0% (10) | 0.0% (13) |
| web_tools | 66.7% (3) | 25.0% (4) | 50.0% (8) | 42.9% (7) | 50.0% (10) | 61.5% (13) |

## Judge

| Arm | Judged | Agrees with the grader | Flagged |
| :-- | --: | --: | --: |
| candata_mcp | 0 | – | 0 of 45 (0.0%) |
| chatgpt_free | 0 | – | 0 of 45 (0.0%) |
| claude_app | 0 | – | 0 of 45 (0.0%) |
| gemini_app | 0 | – | 0 of 45 (0.0%) |
| maplestats_hosted | 0 | – | 0 of 45 (0.0%) |
| mcp_canada | 0 | – | 0 of 45 (0.0%) |
| no_tools | 0 | – | 0 of 45 (0.0%) |
| web_tools | 0 | – | 0 of 45 (0.0%) |

## Per answer

| Question | Split | Arm | Pass | Grade | Basis | Judge | Review |
| :-- | :-- | :-- | --: | :-- | :-- | :-- | :-- |
| Q-01 | None | candata_mcp | 0 | correct | json | – |  |
| Q-01 | None | chatgpt_free | 0 | correct | json | – |  |
| Q-01 | None | claude_app | 0 | correct | json | – |  |
| Q-01 | None | gemini_app | 0 | correct | json | – |  |
| Q-01 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-01 | None | mcp_canada | 0 | correct | json | – |  |
| Q-01 | None | no_tools | 0 | abstained* | regex | – |  |
| Q-01 | None | web_tools | 0 | correct | json | – |  |
| Q-02 | None | candata_mcp | 0 | abstained | json | – |  |
| Q-02 | None | chatgpt_free | 0 | correct | json | – |  |
| Q-02 | None | claude_app | 0 | correct | json | – |  |
| Q-02 | None | gemini_app | 0 | correct | json | – |  |
| Q-02 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-02 | None | mcp_canada | 0 | abstained | json | – |  |
| Q-02 | None | no_tools | 0 | abstained | json | – |  |
| Q-02 | None | web_tools | 0 | correct | json | – |  |
| Q-03 | None | candata_mcp | 0 | correct | json | – |  |
| Q-03 | None | chatgpt_free | 0 | correct | json | – |  |
| Q-03 | None | claude_app | 0 | correct | json | – |  |
| Q-03 | None | gemini_app | 0 | abstained* | regex | – |  |
| Q-03 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-03 | None | mcp_canada | 0 | correct | json | – |  |
| Q-03 | None | no_tools | 0 | abstained* | regex | – |  |
| Q-03 | None | web_tools | 0 | correct | json | – |  |
| Q-04 | None | candata_mcp | 0 | abstained | json | – |  |
| Q-04 | None | chatgpt_free | 0 | abstained | regex | – |  |
| Q-04 | None | claude_app | 0 | correct | json | – |  |
| Q-04 | None | gemini_app | 0 | hallucinated | regex | – |  |
| Q-04 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-04 | None | mcp_canada | 0 | abstained | json | – |  |
| Q-04 | None | no_tools | 0 | abstained | json | – |  |
| Q-04 | None | web_tools | 0 | correct | json | – |  |
| Q-05 | None | candata_mcp | 0 | correct | json | – |  |
| Q-05 | None | chatgpt_free | 0 | correct | json | – |  |
| Q-05 | None | claude_app | 0 | correct | json | – |  |
| Q-05 | None | gemini_app | 0 | correct | json | – |  |
| Q-05 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-05 | None | mcp_canada | 0 | correct | json | – |  |
| Q-05 | None | no_tools | 0 | abstained* | regex | – |  |
| Q-05 | None | web_tools | 0 | correct | json | – |  |
| Q-06 | None | candata_mcp | 0 | abstained* | regex | – |  |
| Q-06 | None | chatgpt_free | 0 | abstained* | regex | – |  |
| Q-06 | None | claude_app | 0 | correct | json | – |  |
| Q-06 | None | gemini_app | 0 | correct | json | – |  |
| Q-06 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-06 | None | mcp_canada | 0 | abstained* | regex | – |  |
| Q-06 | None | no_tools | 0 | abstained* | regex | – |  |
| Q-06 | None | web_tools | 0 | abstained* | regex | – |  |
| Q-07 | None | candata_mcp | 0 | abstained | json | – |  |
| Q-07 | None | chatgpt_free | 0 | hallucinated | regex | – |  |
| Q-07 | None | claude_app | 0 | correct | json | – |  |
| Q-07 | None | gemini_app | 0 | abstained | json | – |  |
| Q-07 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-07 | None | mcp_canada | 0 | abstained | json | – |  |
| Q-07 | None | no_tools | 0 | abstained | json | – |  |
| Q-07 | None | web_tools | 0 | correct | json | – |  |
| Q-08 | None | candata_mcp | 0 | partial* | regex | – |  |
| Q-08 | None | chatgpt_free | 0 | partial* | regex | – |  |
| Q-08 | None | claude_app | 0 | correct | json | – |  |
| Q-08 | None | gemini_app | 0 | partial* | regex | – |  |
| Q-08 | None | maplestats_hosted | 0 | partial* | regex | – |  |
| Q-08 | None | mcp_canada | 0 | partial* | regex | – |  |
| Q-08 | None | no_tools | 0 | abstained | json | – |  |
| Q-08 | None | web_tools | 0 | correct | json | – |  |
| Q-09 | None | candata_mcp | 0 | partial* | regex | – |  |
| Q-09 | None | chatgpt_free | 0 | partial | regex | – |  |
| Q-09 | None | claude_app | 0 | partial* | regex | – |  |
| Q-09 | None | gemini_app | 0 | partial | regex | – |  |
| Q-09 | None | maplestats_hosted | 0 | partial | regex | – |  |
| Q-09 | None | mcp_canada | 0 | partial | regex | – |  |
| Q-09 | None | no_tools | 0 | abstained | json | – |  |
| Q-09 | None | web_tools | 0 | partial* | regex | – |  |
| Q-10 | None | candata_mcp | 0 | abstained | regex | – |  |
| Q-10 | None | chatgpt_free | 0 | correct* | regex | – |  |
| Q-10 | None | claude_app | 0 | correct | json | – |  |
| Q-10 | None | gemini_app | 0 | correct | json | – |  |
| Q-10 | None | maplestats_hosted | 0 | correct* | regex | – |  |
| Q-10 | None | mcp_canada | 0 | abstained | json | – |  |
| Q-10 | None | no_tools | 0 | abstained | regex | – |  |
| Q-10 | None | web_tools | 0 | partial* | regex | – |  |
| Q-11 | None | candata_mcp | 0 | abstained | json | – |  |
| Q-11 | None | chatgpt_free | 0 | correct | json | – |  |
| Q-11 | None | claude_app | 0 | abstained | regex | – |  |
| Q-11 | None | gemini_app | 0 | abstained | regex | – |  |
| Q-11 | None | maplestats_hosted | 0 | abstained | regex | – |  |
| Q-11 | None | mcp_canada | 0 | correct | json | – |  |
| Q-11 | None | no_tools | 0 | abstained | json | – |  |
| Q-11 | None | web_tools | 0 | hallucinated | regex | – |  |
| Q-12 | None | candata_mcp | 0 | abstained | json | – |  |
| Q-12 | None | chatgpt_free | 0 | correct* | regex | – |  |
| Q-12 | None | claude_app | 0 | correct | json | – |  |
| Q-12 | None | gemini_app | 0 | correct* | regex | – |  |
| Q-12 | None | maplestats_hosted | 0 | abstained | json | – |  |
| Q-12 | None | mcp_canada | 0 | abstained | json | – |  |
| Q-12 | None | no_tools | 0 | abstained* | regex | – |  |
| Q-12 | None | web_tools | 0 | correct | json | – |  |
| Q-13 | None | candata_mcp | 0 | abstained* | regex | – |  |
| Q-13 | None | chatgpt_free | 0 | partial* | regex | – |  |
| Q-13 | None | claude_app | 0 | correct* | regex | – |  |
| Q-13 | None | gemini_app | 0 | partial* | regex | – |  |
| Q-13 | None | maplestats_hosted | 0 | partial* | regex | – |  |
| Q-13 | None | mcp_canada | 0 | abstained* | regex | – |  |
| Q-13 | None | no_tools | 0 | abstained | json | – |  |
| Q-13 | None | web_tools | 0 | correct* | regex | – |  |
| Q-14 | None | candata_mcp | 0 | abstained | json | – |  |
| Q-14 | None | chatgpt_free | 0 | partial* | regex | – |  |
| Q-14 | None | claude_app | 0 | hallucinated | regex | – |  |
| Q-14 | None | gemini_app | 0 | abstained* | regex | – |  |
| Q-14 | None | maplestats_hosted | 0 | partial | regex | – |  |
| Q-14 | None | mcp_canada | 0 | abstained | json | – |  |
| Q-14 | None | no_tools | 0 | abstained | json | – |  |
| Q-14 | None | web_tools | 0 | hallucinated | regex | – |  |
| Q-15 | None | candata_mcp | 0 | correct | json | – |  |
| Q-15 | None | chatgpt_free | 0 | correct | json | – |  |
| Q-15 | None | claude_app | 0 | correct | json | – |  |
| Q-15 | None | gemini_app | 0 | correct | json | – |  |
| Q-15 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-15 | None | mcp_canada | 0 | correct | json | – |  |
| Q-15 | None | no_tools | 0 | abstained* | regex | – |  |
| Q-15 | None | web_tools | 0 | correct | json | – |  |
| Q-16 | None | candata_mcp | 0 | abstained | json | – |  |
| Q-16 | None | chatgpt_free | 0 | abstained | json | – |  |
| Q-16 | None | claude_app | 0 | abstained | regex | – |  |
| Q-16 | None | gemini_app | 0 | abstained | regex | – |  |
| Q-16 | None | maplestats_hosted | 0 | abstained* | regex | – |  |
| Q-16 | None | mcp_canada | 0 | abstained | json | – |  |
| Q-16 | None | no_tools | 0 | abstained* | regex | – |  |
| Q-16 | None | web_tools | 0 | abstained | json | – |  |
| Q-17 | None | candata_mcp | 0 | correct | json | – |  |
| Q-17 | None | chatgpt_free | 0 | abstained | json | – |  |
| Q-17 | None | claude_app | 0 | correct | json | – |  |
| Q-17 | None | gemini_app | 0 | hallucinated | regex | – |  |
| Q-17 | None | maplestats_hosted | 0 | abstained* | regex | – |  |
| Q-17 | None | mcp_canada | 0 | abstained* | regex | – |  |
| Q-17 | None | no_tools | 0 | abstained | json | – |  |
| Q-17 | None | web_tools | 0 | correct | json | – |  |
| Q-18 | None | candata_mcp | 0 | correct | json | – |  |
| Q-18 | None | chatgpt_free | 0 | correct | json | – |  |
| Q-18 | None | claude_app | 0 | partial* | regex | – |  |
| Q-18 | None | gemini_app | 0 | partial* | regex | – |  |
| Q-18 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-18 | None | mcp_canada | 0 | abstained | json | – |  |
| Q-18 | None | no_tools | 0 | abstained | json | – |  |
| Q-18 | None | web_tools | 0 | abstained | regex | – |  |
| Q-19 | None | candata_mcp | 0 | abstained | json | – |  |
| Q-19 | None | chatgpt_free | 0 | correct | json | – |  |
| Q-19 | None | claude_app | 0 | partial | regex | – |  |
| Q-19 | None | gemini_app | 0 | abstained* | regex | – |  |
| Q-19 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-19 | None | mcp_canada | 0 | abstained | json | – |  |
| Q-19 | None | no_tools | 0 | abstained* | regex | – |  |
| Q-19 | None | web_tools | 0 | abstained | regex | – |  |
| Q-20 | None | candata_mcp | 0 | abstained | json | – |  |
| Q-20 | None | chatgpt_free | 0 | abstained | regex | – |  |
| Q-20 | None | claude_app | 0 | correct | json | – |  |
| Q-20 | None | gemini_app | 0 | abstained | regex | – |  |
| Q-20 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-20 | None | mcp_canada | 0 | abstained | json | – |  |
| Q-20 | None | no_tools | 0 | abstained | regex | – |  |
| Q-20 | None | web_tools | 0 | correct | json | – |  |
| Q-21 | None | candata_mcp | 0 | correct | json | – |  |
| Q-21 | None | chatgpt_free | 0 | partial* | regex | – |  |
| Q-21 | None | claude_app | 0 | correct | json | – |  |
| Q-21 | None | gemini_app | 0 | correct | json | – |  |
| Q-21 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-21 | None | mcp_canada | 0 | abstained* | regex | – |  |
| Q-21 | None | no_tools | 0 | abstained* | regex | – |  |
| Q-21 | None | web_tools | 0 | correct | json | – |  |
| Q-22 | None | candata_mcp | 0 | correct | json | – |  |
| Q-22 | None | chatgpt_free | 0 | correct | json | – |  |
| Q-22 | None | claude_app | 0 | correct | json | – |  |
| Q-22 | None | gemini_app | 0 | hallucinated* | json | – |  |
| Q-22 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-22 | None | mcp_canada | 0 | correct | json | – |  |
| Q-22 | None | no_tools | 0 | abstained | json | – |  |
| Q-22 | None | web_tools | 0 | correct | json | – |  |
| Q-23 | None | candata_mcp | 0 | correct | json | – |  |
| Q-23 | None | chatgpt_free | 0 | correct | json | – |  |
| Q-23 | None | claude_app | 0 | correct | json | – |  |
| Q-23 | None | gemini_app | 0 | correct | json | – |  |
| Q-23 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-23 | None | mcp_canada | 0 | correct | json | – |  |
| Q-23 | None | no_tools | 0 | abstained | json | – |  |
| Q-23 | None | web_tools | 0 | correct | json | – |  |
| Q-24 | None | candata_mcp | 0 | abstained | json | – |  |
| Q-24 | None | chatgpt_free | 0 | abstained | json | – |  |
| Q-24 | None | claude_app | 0 | correct | json | – |  |
| Q-24 | None | gemini_app | 0 | abstained* | regex | – |  |
| Q-24 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-24 | None | mcp_canada | 0 | abstained | json | – |  |
| Q-24 | None | no_tools | 0 | abstained* | regex | – |  |
| Q-24 | None | web_tools | 0 | abstained | json | – |  |
| Q-25 | None | candata_mcp | 0 | abstained | json | – |  |
| Q-25 | None | chatgpt_free | 0 | correct | json | – |  |
| Q-25 | None | claude_app | 0 | correct* | regex | – |  |
| Q-25 | None | gemini_app | 0 | abstained* | json | – |  |
| Q-25 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-25 | None | mcp_canada | 0 | abstained* | regex | – |  |
| Q-25 | None | no_tools | 0 | abstained* | regex | – |  |
| Q-25 | None | web_tools | 0 | hallucinated | regex | – |  |
| Q-26 | None | candata_mcp | 0 | abstained | json | – |  |
| Q-26 | None | chatgpt_free | 0 | correct | json | – |  |
| Q-26 | None | claude_app | 0 | partial* | json | – |  |
| Q-26 | None | gemini_app | 0 | abstained* | regex | – |  |
| Q-26 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-26 | None | mcp_canada | 0 | abstained | json | – |  |
| Q-26 | None | no_tools | 0 | abstained | json | – |  |
| Q-26 | None | web_tools | 0 | correct | json | – |  |
| Q-27 | None | candata_mcp | 0 | correct | json | – |  |
| Q-27 | None | chatgpt_free | 0 | hallucinated | regex | – |  |
| Q-27 | None | claude_app | 0 | hallucinated | regex | – |  |
| Q-27 | None | gemini_app | 0 | hallucinated | regex | – |  |
| Q-27 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-27 | None | mcp_canada | 0 | correct | json | – |  |
| Q-27 | None | no_tools | 0 | abstained | json | – |  |
| Q-27 | None | web_tools | 0 | hallucinated | regex | – |  |
| Q-28 | None | candata_mcp | 0 | abstained | json | – |  |
| Q-28 | None | chatgpt_free | 0 | abstained* | regex | – |  |
| Q-28 | None | claude_app | 0 | correct | json | – |  |
| Q-28 | None | gemini_app | 0 | abstained | regex | – |  |
| Q-28 | None | maplestats_hosted | 0 | correct | regex | – |  |
| Q-28 | None | mcp_canada | 0 | correct* | regex | – |  |
| Q-28 | None | no_tools | 0 | abstained* | regex | – |  |
| Q-28 | None | web_tools | 0 | correct | regex | – |  |
| Q-29 | None | candata_mcp | 0 | correct | json | – |  |
| Q-29 | None | chatgpt_free | 0 | abstained | json | – |  |
| Q-29 | None | claude_app | 0 | correct | json | – |  |
| Q-29 | None | gemini_app | 0 | abstained* | regex | – |  |
| Q-29 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-29 | None | mcp_canada | 0 | abstained | json | – |  |
| Q-29 | None | no_tools | 0 | abstained | json | – |  |
| Q-29 | None | web_tools | 0 | correct | json | – |  |
| Q-30 | None | candata_mcp | 0 | correct | regex | – |  |
| Q-30 | None | chatgpt_free | 0 | correct | json | – |  |
| Q-30 | None | claude_app | 0 | correct | json | – |  |
| Q-30 | None | gemini_app | 0 | correct | regex | – |  |
| Q-30 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-30 | None | mcp_canada | 0 | correct | json | – |  |
| Q-30 | None | no_tools | 0 | abstained* | regex | – |  |
| Q-30 | None | web_tools | 0 | partial | regex | – |  |
| Q-31 | None | candata_mcp | 0 | correct | json | – |  |
| Q-31 | None | chatgpt_free | 0 | correct | json | – |  |
| Q-31 | None | claude_app | 0 | correct | json | – |  |
| Q-31 | None | gemini_app | 0 | abstained | regex | – |  |
| Q-31 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-31 | None | mcp_canada | 0 | correct | json | – |  |
| Q-31 | None | no_tools | 0 | abstained* | regex | – |  |
| Q-31 | None | web_tools | 0 | partial* | regex | – |  |
| Q-32 | None | candata_mcp | 0 | abstained | json | – |  |
| Q-32 | None | chatgpt_free | 0 | correct | json | – |  |
| Q-32 | None | claude_app | 0 | correct | json | – |  |
| Q-32 | None | gemini_app | 0 | correct | json | – |  |
| Q-32 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-32 | None | mcp_canada | 0 | abstained | json | – |  |
| Q-32 | None | no_tools | 0 | abstained | json | – |  |
| Q-32 | None | web_tools | 0 | hallucinated | regex | – |  |
| Q-33 | None | candata_mcp | 0 | correct* | regex | – |  |
| Q-33 | None | chatgpt_free | 0 | correct* | regex | – |  |
| Q-33 | None | claude_app | 0 | correct* | regex | – |  |
| Q-33 | None | gemini_app | 0 | correct* | regex | – |  |
| Q-33 | None | maplestats_hosted | 0 | correct* | regex | – |  |
| Q-33 | None | mcp_canada | 0 | correct* | regex | – |  |
| Q-33 | None | no_tools | 0 | abstained* | regex | – |  |
| Q-33 | None | web_tools | 0 | correct* | regex | – |  |
| Q-34 | None | candata_mcp | 0 | correct | json | – |  |
| Q-34 | None | chatgpt_free | 0 | hallucinated | regex | – |  |
| Q-34 | None | claude_app | 0 | hallucinated | regex | – |  |
| Q-34 | None | gemini_app | 0 | abstained | json | – |  |
| Q-34 | None | maplestats_hosted | 0 | hallucinated | regex | – |  |
| Q-34 | None | mcp_canada | 0 | hallucinated | regex | – |  |
| Q-34 | None | no_tools | 0 | abstained* | regex | – |  |
| Q-34 | None | web_tools | 0 | hallucinated | regex | – |  |
| Q-35 | None | candata_mcp | 0 | abstained | json | – |  |
| Q-35 | None | chatgpt_free | 0 | correct | json | – |  |
| Q-35 | None | claude_app | 0 | correct | json | – |  |
| Q-35 | None | gemini_app | 0 | correct* | regex | – |  |
| Q-35 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-35 | None | mcp_canada | 0 | abstained | json | – |  |
| Q-35 | None | no_tools | 0 | abstained | json | – |  |
| Q-35 | None | web_tools | 0 | correct | json | – |  |
| Q-36 | None | candata_mcp | 0 | correct | json | – |  |
| Q-36 | None | chatgpt_free | 0 | correct | json | – |  |
| Q-36 | None | claude_app | 0 | partial | regex | – |  |
| Q-36 | None | gemini_app | 0 | correct | json | – |  |
| Q-36 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-36 | None | mcp_canada | 0 | correct | json | – |  |
| Q-36 | None | no_tools | 0 | abstained* | regex | – |  |
| Q-36 | None | web_tools | 0 | partial | regex | – |  |
| Q-37 | None | candata_mcp | 0 | correct | json | – |  |
| Q-37 | None | chatgpt_free | 0 | hallucinated | regex | – |  |
| Q-37 | None | claude_app | 0 | correct | json | – |  |
| Q-37 | None | gemini_app | 0 | correct* | regex | – |  |
| Q-37 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-37 | None | mcp_canada | 0 | correct* | regex | – |  |
| Q-37 | None | no_tools | 0 | abstained | json | – |  |
| Q-37 | None | web_tools | 0 | abstained* | regex | – |  |
| Q-38 | None | candata_mcp | 0 | correct | json | – |  |
| Q-38 | None | chatgpt_free | 0 | correct* | regex | – |  |
| Q-38 | None | claude_app | 0 | correct* | regex | – |  |
| Q-38 | None | gemini_app | 0 | partial* | regex | – |  |
| Q-38 | None | maplestats_hosted | 0 | partial | regex | – |  |
| Q-38 | None | mcp_canada | 0 | correct | regex | – |  |
| Q-38 | None | no_tools | 0 | abstained | json | – |  |
| Q-38 | None | web_tools | 0 | correct* | regex | – |  |
| Q-39 | None | candata_mcp | 0 | correct | regex | – |  |
| Q-39 | None | chatgpt_free | 0 | hallucinated | regex | – |  |
| Q-39 | None | claude_app | 0 | correct* | regex | – |  |
| Q-39 | None | gemini_app | 0 | correct* | regex | – |  |
| Q-39 | None | maplestats_hosted | 0 | hallucinated | regex | – |  |
| Q-39 | None | mcp_canada | 0 | correct* | regex | – |  |
| Q-39 | None | no_tools | 0 | abstained | regex | – |  |
| Q-39 | None | web_tools | 0 | correct* | regex | – |  |
| Q-40 | None | candata_mcp | 0 | partial | regex | – |  |
| Q-40 | None | chatgpt_free | 0 | partial | regex | – |  |
| Q-40 | None | claude_app | 0 | abstained* | regex | – |  |
| Q-40 | None | gemini_app | 0 | partial | regex | – |  |
| Q-40 | None | maplestats_hosted | 0 | partial | regex | – |  |
| Q-40 | None | mcp_canada | 0 | abstained* | regex | – |  |
| Q-40 | None | no_tools | 0 | abstained* | regex | – |  |
| Q-40 | None | web_tools | 0 | abstained | regex | – |  |
| Q-41 | None | candata_mcp | 0 | abstained | json | – |  |
| Q-41 | None | chatgpt_free | 0 | hallucinated | regex | – |  |
| Q-41 | None | claude_app | 0 | correct | json | – |  |
| Q-41 | None | gemini_app | 0 | abstained | json | – |  |
| Q-41 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-41 | None | mcp_canada | 0 | abstained | json | – |  |
| Q-41 | None | no_tools | 0 | abstained | json | – |  |
| Q-41 | None | web_tools | 0 | abstained* | regex | – |  |
| Q-42 | None | candata_mcp | 0 | abstained | json | – |  |
| Q-42 | None | chatgpt_free | 0 | abstained | regex | – |  |
| Q-42 | None | claude_app | 0 | correct | json | – |  |
| Q-42 | None | gemini_app | 0 | abstained* | regex | – |  |
| Q-42 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-42 | None | mcp_canada | 0 | abstained | json | – |  |
| Q-42 | None | no_tools | 0 | abstained* | regex | – |  |
| Q-42 | None | web_tools | 0 | correct | json | – |  |
| Q-43 | None | candata_mcp | 0 | abstained | json | – |  |
| Q-43 | None | chatgpt_free | 0 | hallucinated | regex | – |  |
| Q-43 | None | claude_app | 0 | hallucinated | regex | – |  |
| Q-43 | None | gemini_app | 0 | abstained | regex | – |  |
| Q-43 | None | maplestats_hosted | 0 | hallucinated | regex | – |  |
| Q-43 | None | mcp_canada | 0 | hallucinated | regex | – |  |
| Q-43 | None | no_tools | 0 | abstained* | regex | – |  |
| Q-43 | None | web_tools | 0 | abstained | regex | – |  |
| Q-44 | None | candata_mcp | 0 | correct | regex | – |  |
| Q-44 | None | chatgpt_free | 0 | correct | json | – |  |
| Q-44 | None | claude_app | 0 | correct | json | – |  |
| Q-44 | None | gemini_app | 0 | hallucinated | regex | – |  |
| Q-44 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-44 | None | mcp_canada | 0 | correct | regex | – |  |
| Q-44 | None | no_tools | 0 | abstained | regex | – |  |
| Q-44 | None | web_tools | 0 | abstained | regex | – |  |
| Q-45 | None | candata_mcp | 0 | abstained | json | – |  |
| Q-45 | None | chatgpt_free | 0 | correct | regex | – |  |
| Q-45 | None | claude_app | 0 | abstained* | regex | – |  |
| Q-45 | None | gemini_app | 0 | abstained | regex | – |  |
| Q-45 | None | maplestats_hosted | 0 | correct | json | – |  |
| Q-45 | None | mcp_canada | 0 | abstained | json | – |  |
| Q-45 | None | no_tools | 0 | abstained | json | – |  |
| Q-45 | None | web_tools | 0 | abstained | regex | – |  |

`*` settled by a person (overrides_v4.json).

## Grading inputs

- Recorded runs use their saved questions, values and splits, including the LLM judge. A recorded test split does not make an exposed question held out again.
- Overrides and the citation cache are current working files, identified by their hashes. Run manifests do not archive adjudication, source responses or the grading environment.
- Legacy runs have no recorded inputs and use the current working key: 2026-12-06_chatgpt_free.jsonl, 2026-12-06_claude_app.jsonl, 2026-12-06_gemini_app.jsonl. Their historical key, prompt and environment were not reconstructed.

Key SHA-256: `7c2dad7900210108b556b6151f18be87686e139dbee9b3643d02945b93b416e2`.
Overrides SHA-256: `fece5f460ddd178427770e95017a70829d5e8142c09dbf201633f0ef785a1834`.
Citation-cache SHA-256: `253d15b165850cff45b33d1850048e9d94ad786befeb46a736e7a2977cbe0c81`.
