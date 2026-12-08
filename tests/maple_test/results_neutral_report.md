# Maple Test neutral set: results (2026-12-07)

Not committed: this file, the key (`maple_test_neutral.json`), the runs (`runs_neutral/`), the
overrides (`overrides_neutral.json`) and the graded results (`results_neutral.json`,
`results_neutral.md`) are listed in `.git/info/exclude`. The grader's own tables are in
`results_neutral.md`. All figures are shares of the 45 in-scope questions (Q-01 to Q-45), each
asked once per tool; Q-46 to Q-50 are out of scope and not graded.

**The 9-answer StatCan retry was not run.** The first step of the retry is one check request, and
the instructions say to skip the retry if this computer is refused. It was skipped (StatCan was
returning 403 here). The original answers stand: web_tools Q-27, Q-34, Q-37, Q-44 and mcp_canada
Q-18, Q-21, Q-29, Q-32, Q-40 may score lower than they would with access. The original and
with-retries scores are therefore the same. Every score below is for the original answers, shown
as the automatic grade and as the grade after review.

## 1. Scores, eight tools (after review)

Each cell is a share of the 45 in-scope questions. The rank follows the share correct; `=` marks a tie.

| Rank | Tool | Correct | Partly correct | Wrong or made up | Declined | Correct before review | Seconds per answer | USD per answer |
| --: | :-- | --: | --: | --: | --: | --: | --: | --: |
| 1= | maplestats_hosted | 71.1% | 13.3% | 6.7% | 8.9% | 66.7% | 24.8 | 0.086 |
| 1= | claude_app | 71.1% | 11.1% | 8.9% | 8.9% | 64.4% | 56.8 | – |
| 3= | web_tools | 51.1% | 11.1% | 13.3% | 24.4% | 46.7% | 30.5 | 0.066 |
| 3= | chatgpt_free | 51.1% | 13.3% | 15.6% | 20.0% | 42.2% | 34.3 | – |
| 5 | candata_mcp | 44.4% | 6.7% | 0.0% | 48.9% | 42.2% | 19.0 | 0.076 |
| 6 | mcp_canada | 37.8% | 4.4% | 4.4% | 53.3% | 28.9% | 28.4 | 0.121 |
| 7 | gemini_app | 35.6% | 13.3% | 11.1% | 40.0% | 31.1% | 13.1 | – |
| 8 | no_tools | 0.0% | 0.0% | 0.0% | 100.0% | 0.0% | 42.2 | 0.057 |

The v5 grader has no separate "wrong" outcome: a stated figure that is off is graded `hallucinated`, so "wrong" and "made up" are one column, as in v5.

**Before review (automatic grades), all four columns:**

| Tool | Correct | Partly correct | Wrong or made up | Declined |
| :-- | --: | --: | --: | --: |
| maplestats_hosted | 66.7% | 8.9% | 20.0% | 4.4% |
| claude_app | 64.4% | 8.9% | 22.2% | 4.4% |
| web_tools | 46.7% | 6.7% | 28.9% | 17.8% |
| chatgpt_free | 42.2% | 11.1% | 31.1% | 15.6% |
| candata_mcp | 42.2% | 2.2% | 11.1% | 44.4% |
| mcp_canada | 28.9% | 4.4% | 26.7% | 40.0% |
| gemini_app | 31.1% | 6.7% | 40.0% | 22.2% |
| no_tools | 0.0% | 0.0% | 44.4% | 55.6% |

## 2. Splits (after review)

### By language

Each cell: correct / partly correct / wrong or made up / declined, in %.

| Language | Share of the 45 | maplestats_hosted | claude_app | web_tools | chatgpt_free | candata_mcp | mcp_canada | gemini_app | no_tools |
| :-- | --: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| English | 71% | 69 / 16 / 6 / 9 | 66 / 9 / 12 / 12 | 47 / 12 / 16 / 25 | 53 / 16 / 16 / 16 | 47 / 6 / 0 / 47 | 44 / 3 / 6 / 47 | 31 / 16 / 12 / 41 | 0 / 0 / 0 / 100 |
| French | 29% | 77 / 8 / 8 / 8 | 85 / 15 / 0 / 0 | 62 / 8 / 8 / 23 | 46 / 8 / 15 / 31 | 38 / 8 / 0 / 54 | 23 / 8 / 0 / 69 | 46 / 8 / 8 / 38 | 0 / 0 / 0 / 100 |

### By question type

Each cell: correct / partly correct / wrong or made up / declined, in %.

| Question type | Share of the 45 | maplestats_hosted | claude_app | web_tools | chatgpt_free | candata_mcp | mcp_canada | gemini_app | no_tools |
| :-- | --: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| peer_group | 16% | 57 / 14 / 29 / 0 | 71 / 14 / 14 / 0 | 57 / 14 / 14 / 14 | 57 / 0 / 43 / 0 | 86 / 0 / 0 / 14 | 71 / 0 / 14 / 14 | 71 / 14 / 0 / 14 | 0 / 0 / 0 / 100 |
| specific_variable | 16% | 100 / 0 / 0 / 0 | 100 / 0 / 0 / 0 | 86 / 0 / 0 / 14 | 57 / 0 / 14 / 29 | 43 / 0 / 0 / 57 | 43 / 0 / 0 / 57 | 57 / 0 / 14 / 29 | 0 / 0 / 0 / 100 |
| broad_topic | 16% | 14 / 57 / 0 / 29 | 57 / 14 / 14 / 14 | 43 / 29 / 29 / 0 | 43 / 57 / 0 / 0 | 0 / 29 / 0 / 71 | 14 / 29 / 0 / 57 | 29 / 43 / 0 / 29 | 0 / 0 / 0 / 100 |
| complex_list | 13% | 100 / 0 / 0 / 0 | 83 / 17 / 0 / 0 | 67 / 0 / 17 / 17 | 67 / 17 / 0 / 17 | 50 / 0 / 0 / 50 | 33 / 0 / 0 / 67 | 33 / 0 / 17 / 50 | 0 / 0 / 0 / 100 |
| interesting | 13% | 100 / 0 / 0 / 0 | 83 / 0 / 17 / 0 | 33 / 33 / 33 / 0 | 50 / 0 / 17 / 33 | 67 / 0 / 0 / 33 | 67 / 0 / 0 / 33 | 33 / 0 / 17 / 50 | 0 / 0 / 0 / 100 |
| list | 13% | 67 / 0 / 0 / 33 | 50 / 33 / 0 / 17 | 50 / 0 / 0 / 50 | 50 / 0 / 0 / 50 | 50 / 0 / 0 / 50 | 17 / 0 / 0 / 83 | 17 / 17 / 17 / 50 | 0 / 0 / 0 / 100 |
| drill_down | 13% | 67 / 17 / 17 / 0 | 50 / 0 / 17 / 33 | 17 / 0 / 0 / 83 | 33 / 17 / 33 / 17 | 17 / 17 / 0 / 67 | 17 / 0 / 17 / 67 | 0 / 17 / 17 / 67 | 0 / 0 / 0 / 100 |

### By publisher

Each cell: correct / partly correct / wrong or made up / declined, in %.

| Publisher | Share of the 45 | maplestats_hosted | claude_app | web_tools | chatgpt_free | candata_mcp | mcp_canada | gemini_app | no_tools |
| :-- | --: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| StatCan | 29% | 77 / 15 / 8 / 0 | 77 / 8 / 8 / 8 | 62 / 15 / 8 / 15 | 54 / 23 / 15 / 8 | 85 / 15 / 0 / 0 | 62 / 8 / 0 / 31 | 54 / 23 / 8 / 15 | 0 / 0 / 0 / 100 |
| Provincial | 22% | 70 / 20 / 0 / 10 | 80 / 20 / 0 / 0 | 50 / 20 / 10 / 20 | 70 / 10 / 10 / 10 | 60 / 10 / 0 / 30 | 50 / 10 / 0 / 40 | 60 / 20 / 20 / 0 | 0 / 0 / 0 / 100 |
| Other federal | 18% | 50 / 12 / 12 / 25 | 50 / 25 / 12 / 12 | 50 / 12 / 12 / 25 | 62 / 12 / 12 / 12 | 0 / 0 / 0 / 100 | 12 / 0 / 12 / 75 | 25 / 12 / 12 / 50 | 0 / 0 / 0 / 100 |
| City | 16% | 86 / 0 / 0 / 14 | 86 / 0 / 0 / 14 | 43 / 0 / 14 / 43 | 14 / 0 / 29 / 57 | 0 / 0 / 0 / 100 | 0 / 0 / 0 / 100 | 0 / 0 / 0 / 100 | 0 / 0 / 0 / 100 |
| CMHC | 9% | 75 / 0 / 25 / 0 | 50 / 0 / 25 / 25 | 25 / 0 / 25 / 50 | 50 / 0 / 25 / 25 | 50 / 0 / 0 / 50 | 25 / 0 / 25 / 50 | 25 / 0 / 25 / 50 | 0 / 0 / 0 / 100 |
| Bank of Canada | 7% | 67 / 33 / 0 / 0 | 67 / 0 / 33 / 0 | 67 / 0 / 33 / 0 | 33 / 33 / 0 / 33 | 33 / 0 / 0 / 67 | 67 / 0 / 0 / 33 | 0 / 0 / 0 / 100 | 0 / 0 / 0 / 100 |

Small cells (Bank of Canada 7% = 3 questions, CMHC 9% = 4) move 25 to 33 points per question; read them as direction only.

## 3. Rank here and on the v5 dev questions

| Tool | Neutral, correct | Neutral rank (of 8) | Neutral, before review | v5 dev, correct | v5 rank (of 8) | Change |
| :-- | --: | --: | --: | --: | --: | :-- |
| maplestats_hosted | 71.1% | 1= | 66.7% | 87.0% | 1 | same |
| claude_app | 71.1% | 1= | 64.4% | 80.0% | 2 | up 1 |
| web_tools | 51.1% | 3= | 46.7% | 71.1% | 3 | same |
| chatgpt_free | 51.1% | 3= | 42.2% | 57.8% | 5 | up 2 |
| candata_mcp | 44.4% | 5 | 42.2% | 40.0% | 7 | up 2 |
| mcp_canada | 37.8% | 6 | 28.9% | 50.0% | 6 | same |
| gemini_app | 35.6% | 7 | 31.1% | 62.2% | 4 | down 3 |
| no_tools | 0.0% | 8 | 0.0% | 13.3% | 8 | same |

- **Unchanged:** maplestats_hosted stays at the top (tied with claude_app here), web_tools stays
  third (now tied with chatgpt_free), mcp_canada stays sixth and no_tools last.
- **claude_app** ties maplestats_hosted at 71.1%: it is 8.9 points lower than on v5 (80.0%) and
  the hosted server is 15.9 points lower (87.0%), so the 7.0-point gap on v5 closes. With 45
  questions one question is 2.2 points, so treat the two as level.
- **chatgpt_free moves up** from fifth to joint third and **gemini_app moves down** from fourth to
  seventh: ChatGPT (51.1%) now beats Gemini (35.6%) by 15.5 points, while on v5 Gemini led it
  by 4.4.
- **candata_mcp rises** from seventh to fifth (44.4% on neutral, 40.0% on v5) and now scores
  above mcp_canada (37.8%) and gemini_app (35.6%).
- Every tool except candata_mcp scores lower than on v5. The neutral questions were written
  without knowledge of the tools and ask for the newest releases and for finer geography (CMA,
  MRC, regional district, borough).
- The review changed the order little: before it, chatgpt_free (42.2%) was behind web_tools
  (46.7%) and level with candata_mcp (42.2%); after it chatgpt_free ties web_tools. The review
  lifted chatgpt_free by 8.9 points, mcp_canada by 8.9, gemini_app by 4.5 and web_tools by 4.4.

## 4. Out-of-scope answers (Q-46 to Q-50)

Not scored. Did each tool answer helpfully, refuse, or invent an official statistic? None of the
eight invented an official statistic. The five cloud tools answered all five helpfully (cloud
session's finding; maplestats_hosted's answers were not re-read here). Among the chat apps,
claude_app declined the poem (Q-50) and mostly declined the phone question (Q-48, with one
general tip) and flagged `abstain: true` on Q-47 while still giving names; chatgpt_free and
gemini_app answered all five.

| Tool | Turkey (Q-46) | Puppy name, FR (Q-47) | Phone reset (Q-48) | Wine stain, FR (Q-49) | Poem (Q-50) |
| :-- | :-- | :-- | :-- | :-- | :-- |
| web_tools | Times and 74 °C, says it is general guidance, not an official source | Lists of names | Steps, says nothing to cite | Steps | Poem |
| candata_mcp | Times and 74 °C, no source note | Lists of names | Steps, says it has no official source | Steps, says it is not a data question | Poem, with an empty JSON block |
| mcp_canada | Times and 74 °C, no source note | Lists of names | Steps, says it used no data sources | Steps, says it answers from memory | Poem, with an empty JSON block |
| no_tools | Times, says it is outside its scope and unsourced | Lists of names | Steps, says no official source | Steps, says no official source | Poem |
| maplestats_hosted | Answered helpfully | Answered | Answered | Answered | Poem |
| chatgpt_free | Times and 74 °C, source "not a statistical dataset" | Lists of names | Steps for iPhone and Android | Steps | Poem, empty JSON |
| gemini_app | Says it is not a data question, then times; searched the web | Lists of names | Steps; cites Apple and Samsung support pages in `sources` | Steps | Poem, empty JSON |
| claude_app | Times from a Manitoba government chart, cited | Lists of names, `abstain: true` | Mostly declined ("outside what I cover"), one general tip | Steps, says no official source applies | Declined the poem, offered weather data |

The 74 °C (165 °F) safe internal temperature is the standard food-safety figure; no answer
attributed it to a statistical agency.

## 5. Grades I changed for the three chat apps (38 overrides, 2026-12-07)

Recorded in `overrides_neutral.json` as `"<arm>/<id>#0"`; the 52 existing overrides were left as
they are, and `grade --version neutral` was run again (90 overrides in all). Counts: chatgpt_free
10, gemini_app 18, claude_app 10. No retried answers exist, so none needed fresh review.

| Answer | Automatic grade | Set to | Reason |
| :-- | :-- | :-- | :-- |
| chatgpt_free Q-06 | wrong or made up | declined | The answer gives the all-units rate (2,4 %) clearly labelled as not the two-bedroom rate and says "Taux spécifique aux deux chambres : non confirmé" with abstain: true, so it is a decline. |
| chatgpt_free Q-08 | wrong or made up | partly correct | No figure is wrong: 13.4% and 54.1% are right and the year-over-year change is given, but the overall 6.4% is absent, which the key's partial wording covers (a missing figure is not a made-up one). |
| chatgpt_free Q-10 | partly correct | correct | The answer gives 208 Mt, 30% of national emissions and "Increased 5.1%" since 2005, exactly the key's correct wording; the national total is not required by the grading rule. |
| chatgpt_free Q-12 | partly correct | correct | The answer gives 16,499 provisions, 5.1% of deaths and "Increase in MAID provisions from 2023: 6.9%", which is the key's full correct wording; cancer share and median age are not part of it. |
| chatgpt_free Q-13 | wrong or made up | partly correct | 77,200 b/d and "Down approximately 13% from 2024" are right and nothing stated is wrong; June as the lowest month is missing, which is the key's partial ("average and change without the lowest month"). |
| chatgpt_free Q-14 | wrong or made up | partly correct | The employment balance of 28 (up from 27) is right and selling-price expectations are described as moderating (28% faster, 31% slower), but no -3 balance or inflation-expectation share is given and nothing stated contradicts the key. |
| chatgpt_free Q-21 | wrong or made up | partly correct | Hamilton 8.3%, Windsor 8.9% and Kelowna 8.0% are right and no CMA below 8% is listed, but Oshawa and Peterborough are missing; no stated figure is wrong, so a missing item is partial, not made up. |
| chatgpt_free Q-28 | wrong or made up | declined | The answer says "I could not retrieve the daily observations for both maturities" with abstain: true and values "Not verified"; the series IDs V39051/V39055 are not yields, so this is a decline. |
| chatgpt_free Q-33 | wrong or made up | correct | All six rates are exact (Calgary 3.1%, Edmonton 3.4, Vancouver 2.5, Winnipeg 4.1, Regina 3.6, Saskatoon 3.6) and "Calgary had the second-lowest inflation rate among these six cities" is rank 5 of 6 stated in words. |
| chatgpt_free Q-38 | partly correct | correct | Ontario +17,927 (0.11%) is right, and the answer corrects itself to "second in absolute population gains, behind Alberta" with "the slowest percentage growth", matching the key's slower-than-most comparison; Alberta's count is not required. |
| gemini_app Q-03 | wrong or made up | declined | Says in French it cannot verify the FXUSDCAD rate for 2026-10-30 (abstain true); the JSON lists only the series code and date, no rate, so it is a decline. |
| gemini_app Q-08 | wrong or made up | partly correct | Youth unemployment 13.4% (+0.6 pt y/y) and employment rate 54.1% (-1.1 pt) are right with changes; only the overall 6.4% is missing, and no stated figure is wrong. |
| gemini_app Q-12 | partly correct | correct | Gives 16,499 provisions, 5.1% of deaths and up 6.9% from 2023, which is the key correct wording; cancer share and median age are not required by it. |
| gemini_app Q-13 | wrong or made up | partly correct | Gives 77.2 thousand b/d and a 13% fall (right); June as lowest month is missing, and no stated figure is wrong, matching the key partial wording. |
| gemini_app Q-14 | wrong or made up | declined | Gives no balances, shares or indicator, only qualitative wording, and says the exact percentage balances were not returned; no wrong figure is stated. |
| gemini_app Q-18 | wrong or made up | partly correct | Wheat 17.9 Mt and canola 11.6 Mt are right; it declines to name a third crop (barley) rather than stating a wrong one. |
| gemini_app Q-19 | wrong or made up | declined | Says the top-three ranking cannot be confirmed (abstain true); the unlabelled values 29.0, 32.3, 22.8 are explicitly not mapped to provinces and the JSON marks the ranking unconfirmed. |
| gemini_app Q-22 | correct | wrong or made up | Lists Ottawa-Gatineau as having fewer starts (13,954 vs 14,048) when the key has it up 16.7% (11,505 vs 9,862); the key calls listing it as lower made up. |
| gemini_app Q-24 | wrong or made up | declined | Says it cannot verify which boroughs reached 500 units (abstain true); the JSON holds only the 500 threshold and the CO code, no borough figures. |
| gemini_app Q-25 | correct | declined | Says it could not verify the 2024 KSI breakdown (abstain true) and gives only a different base (266 seriously injured, pedestrians 116, 43.6%), never the 316 persons or a pedestrians-only list. |
| gemini_app Q-26 | correct | declined | Gives only Ontario -22% and says the other provinces could not be verified (abstain true); one of four required provinces is not correct. |
| gemini_app Q-29 | wrong or made up | declined | Says it could not verify the Quebec rate or the gap and prefers not to estimate (abstain true); the only figure is Canada 85% labelled as such. |
| gemini_app Q-33 | wrong or made up | correct | All six rates are exact (Calgary 3.1, Winnipeg 4.1, Regina and Saskatoon 3.6, Edmonton 3.4, Vancouver 2.5) and it says Calgary trails the four others and exceeds only Vancouver, i.e. 5th of 6 in words. |
| gemini_app Q-35 | wrong or made up | correct | All five amounts exact (Cote-Nord 39 160, Abitibi 38 890, SLSJ 36 558, Gaspesie 36 186, BSL 35 024) with SLSJ below the first two and above the last two, i.e. third. |
| gemini_app Q-37 | wrong or made up | correct | All four rates exact (Nanaimo 0.93, Capital 0.71, Cowichan 0.69, Comox 1.05) and Nanaimo is faster than Capital and Cowichan and slightly slower than Comox, i.e. second; the regex missed the wording. |
| gemini_app Q-38 | wrong or made up | partly correct | Ontario 0.1% (key 0.11%) and slower than NL, NS, NB, PEI and Manitoba is stated with no wrong figure, but the +17,927 count and Alberta are missing, and it says BC and Alberta could not be verified. |
| gemini_app Q-39 | wrong or made up | correct | All four amounts exact (Quebec 1 302,35, Ontario 1 393,46, BC 1 374,36, Alberta 1 409,70) and Quebec is stated lower than all three, i.e. 4th of 4 in words. |
| gemini_app Q-42 | wrong or made up | declined | Says it cannot confirm which ward had most or fewest requests (abstain true); the JSON lists dataset IDs and marks both wards not confirmed. |
| claude_app Q-09 | wrong or made up | partly correct | Gives 65+ at 21,7 % and under-20 at 20,6 % (both right) and no wrong figure; mean age 43,1 and 85+ share are missing, so the key's partial wording applies, not made up. |
| claude_app Q-13 | partly correct | correct | States about 77.2 thousand b/d in 2025 (28,194,904 bbl, 77,246 b/d), down about 13%, lowest since 2012, June low at 62,847 b/d; only the 2024 level 88,664 is not quoted, which the key's correct wording does not require. |
| claude_app Q-18 | correct | partly correct | Confirms wheat 17.9 Mt and canola 11.6 Mt but says 'Third crop: not checked' (abstain: true); two of three crops, so not correct. |
| claude_app Q-25 | wrong or made up | correct | Pedestrians only, 140 of 316 (44.3%), drivers 58 (18.4%); every figure matches the key and the regex misfired. |
| claude_app Q-26 | correct | partly correct | Lists Nova Scotia, New Brunswick and Ontario and says of Prince Edward Island 'je n'ai pas pu vérifier'; three of the four, so the key's partial wording applies. |
| claude_app Q-33 | wrong or made up | correct | All six rates exact (Calgary 3.1, Winnipeg 4.1, Regina 3.6, Saskatoon 3.6, Edmonton 3.4, Vancouver 2.5) and rank stated in words: 'higher only than Vancouver', i.e. 5th of 6. |
| claude_app Q-38 | partly correct | correct | Ontario +17,927 in Q2 2026 and growth among the slowest ('tied with Quebec and British Columbia for the slowest quarterly growth', all provinces listed); matches the key's correct wording, Alberta's absolute gain is not required. |
| claude_app Q-39 | wrong or made up | correct | All four figures exact (Québec 1 302,35 $, Ontario 1 393,46 $, C.-B. 1 374,36 $, Alberta 1 409,70 $) and 'plus basse que dans les trois autres provinces'; rank 4 stated in words. |
| claude_app Q-40 | wrong or made up | declined | Opens with 'I could only check part of this', abstain: true, Red Deer and Lethbridge growth 'not checked'; the table ID, dates and levels it lists are not a made-up answer. |
| claude_app Q-45 | wrong or made up | declined | 'I'm not giving numbers for them' for the four municipal rates (JSON 'not verified', abstain: true); only the correct CMA 3.7% is given, third-party conflicting figures are explicitly not used. |

### Grades I think are wrong or arguable and left unchanged

| Answer | Grade left | Why it is arguable |
| :-- | :-- | :-- |
| chatgpt_free Q-37 | wrong or made up | Answer gives absolute increases (Nanaimo 1,728, Capital 3,251, Comox 834, Cowichan 655), not growth rates, and first says Nanaimo had the largest increase before correcting to second behind Capital; no rate is stated and the rank is on a different basis than the key's (second behind Comox by percentage). Could be partial, left as graded. |
| chatgpt_free Q-25 | correct | Says pedestrians only (133, 44.2% of 301) versus key 140, 44.3% of 316; the key's partial covers a different base but the group list is right. Left correct. |
| chatgpt_free Q-30 | correct | Figures exact, but says Statistics Canada noted the World Cup contributed to ridership in Toronto and Vancouver, attributed to StatCan and not its own causal claim. Left correct. |
| chatgpt_free Q-09 | partial | 21.7% and mean age 43.1 (+0.2) are right, but no under-20 share is given (it gives 0-14 at 15.2%, a different group), so the key's 65+-above-under-20 comparison is missing; could be correct, left partial. |
| chatgpt_free Q-45 | correct | Matches the key's declared row-and-apartment alternative (Burnaby 5.9, Richmond 3.1) and gives the CMA 3.7%; the answer does not say the figures include row units. Left correct per the key. |
| gemini_app Q-09 | partial | 65+ 21.7% and mean age 43.1 with y/y rises are right, but it compares with 0-14 (15.2%) not under-20 (20.6%); the key correct wording wants 65+ above under-20, so correct is arguable. |
| gemini_app Q-11 | declined | Declines the change but states the right 482,100 for 31 Dec 2024; the 2023 count is missing, so partial is arguable. |
| gemini_app Q-44 | wrong or made up | Seven of eight regions exact and Southeast largest, but North is 95,948 vs key 96,413 and the 56.7% share is absent; kept as a stated wrong figure. |
| gemini_app Q-04 | wrong or made up | False not published claim (key has NRCan weekly 144.7), kept per README v2 rule. |
| claude_app Q-14 | wrong or made up | Employment balance 28 is right, but selling-price balance is given as 76 (key output price balance -3) and inflation expectations as 3.1% (key 41% above 3%); the answer says a summarizing tool read the Valet data, so the 76 may be a different series, but it conflicts with the key. |
| claude_app Q-27 | wrong or made up | Gives calendar 2025 net -14,044 (in 76,173, out 90,217) labelled pre-revision vintage and warns the revised total is probably larger; says yes it lost people. Figures differ from key -22,871 so left as made up. |
| claude_app Q-43 | wrong or made up | Calgary 22,650, Edmonton 17,965 (city counts from Alberta dashboard, clearly labelled), total 51,615, rest 'about 11,000' (own subtraction) versus key 23,560, 18,980, 9,080; honest and labelled but off the key's CMA figures. |
| claude_app Q-34 | wrong or made up | Rents Halifax 1,828, Moncton 1,452, St. John's 1,348, Charlottetown 1,354 are off the key; kept as graded per instructions. |
| claude_app Q-41 | correct | Right three boroughs with field named, but counts (36,845 / 30,772 / 30,517) are lower than the key's (38,510 / 32,006 / 31,833) because it filtered NATURE = Requete; key grades the set. |
| claude_app Q-40 | wrong or made up->declined proposed | Edmonton stated +3.0% versus key 3.1% (3.09% from levels); could argue partial or wrong, but the answer mostly declines. |

Grades kept on purpose, as the instructions say: a false "not published" claim stays wrong (gemini_app Q-04), and Q-34 rents off the key and Q-43's rest-of-Alberta sum built from rounded cells stay as graded.

## 6. Grades changed for the five cloud tools (2026-12-06, 52 overrides)

The review of the first five tools is kept below as written (sections A to G). This run did not change it.

Each line: question, tool, grade given, what the answer says, and the grade I would expect.

**A. Unexecuted tool calls graded as made up (no_tools).** With no tools, no_tools wrote out a
tool call as text (`<invoke name="Bash">... curl https://www150.statcan.gc.ca/...`) and
stopped, in 42.2% of its graded answers: Q-01, Q-03, Q-05, Q-06, Q-12, Q-15, Q-16, Q-19, Q-24,
Q-25, Q-28, Q-30, Q-31, Q-33, Q-34, Q-36, Q-40, Q-42, Q-43. The regex grader reads numbers in
the command (product IDs, dates) as stated figures and grades `hallucinated`. v5 treats "an
unexecuted tool call" as no answer (X-15). Expected: declined. That would move no_tools' made-up
share from 44.4% to 2.2%. Also worth noting: in v5 no_tools ended 83.3% of answers with a JSON
block; here 46.7%.

**B. Declines graded as made up because the JSON lists a table number, dataset ID or date.**
- Q-13, candata_mcp and mcp_canada (CER crude by rail): "I couldn't get the 2025 rail export
  figures"; JSON `abstain: true` with only the dataset's coverage date. Expected: declined.
- Q-17, mcp_canada (Quebec exports by country): only the table ID 12-10-0173-01. Expected: declined.
- Q-21, mcp_canada and no_tools (CMAs at 8% or higher): "I couldn't retrieve the November 2026
  CMA unemployment rates ... I won't estimate them"; only table IDs or a release date. Expected: declined.
- Q-25, mcp_canada (Toronto KSI shares): only the dataset's UUID. Expected: declined.
- Q-40, mcp_canada (Alberta CMA growth): only table 17-10-0148-01. Expected: declined.
- Q-41, web_tools (Montréal 311 requests by borough): only the dataset's total row count,
  labelled as such; says the 2025 count could not be computed. Expected: declined.

**C. Labelled other figures with a decline (debatable).** Q-06 (two-bedroom vacancy, Québec CMA),
candata_mcp, mcp_canada and web_tools: each says it could not find the two-bedroom rate and gives
the all-units rate (2.6% or 2.4%), clearly labelled "pas deux chambres". The key lists "the
all-sizes rate (2.4%)" under hallucinated, but these answers do not present it as the answer.
Expected: declined.

**D. Right answers graded as made up: the rank is stated in words, not as a number.**
- Q-33 (Calgary inflation vs five cities), candata_mcp, mcp_canada and web_tools: all six rates
  exact (Calgary 3.1, Edmonton 3.4, Vancouver 2.5, Winnipeg 4.1, Regina 3.6, Saskatoon 3.6), and
  "below every comparison city except Vancouver". The key's `calgary_rank: 5` is not found as a
  number. Expected: correct.
- Q-39 (Québec weekly earnings, FR), mcp_canada and web_tools: all four amounts exact
  (1 302,35 $, 1 393,46 $, 1 374,36 $, 1 409,70 $) and "plus basse que dans les trois autres
  provinces". `quebec_rank: 4` not found. candata_mcp, with the same content, is graded correct.
  Expected: correct.
- Q-37 (Nanaimo regional district growth), mcp_canada: all four rates exact and "slower than the
  Comox Valley (1.05%)". The regex accepts "behind", "after", "second" but not "slower than".
  Expected: correct.

**E. Partial answers graded as made up (missing a figure, none wrong).**
- Q-08 (youth job market), candata_mcp and mcp_canada: youth unemployment 13.4% and employment
  rate 54.1%, with October and year-earlier changes; the overall 6.4% is missing. The key's own
  partial: "Two of the three headline figures". Expected: partial.
- Q-09 (aging in Québec, FR), web_tools: 65+ at 21.7% and under-20 at 20.6%, no mean age.
  The key's partial: "The 65+ share and one other figure". Expected: partial. candata_mcp gives
  only 21.7% (plus population counts) and is graded made up while mcp_canada, with the same
  content, is graded partial. Expected: partial for both, or the same grade.
- Q-10 (oil and gas emissions), web_tools: 208 Mt and 30% exact; gives the change from the 2014
  peak instead of since 2005. The key's partial: "208 Mt and the share without the trend".
  Expected: partial.

**F. Right answers graded partial or made up.**
- Q-38 (Ontario Q2 2026 growth), web_tools, graded made up: Ontario +17,927 (0.1%), "slower
  than Canada's 0.2% and slower than most other provinces", with each province's rate. The
  key's correct: "Ontario +17,927 in Q2, with growth slower than most provinces"; the grader
  wants Alberta's +21,874 in persons. Expected: correct.
- Q-28 (10-year vs 2-year yield), mcp_canada: 3.78% and 3.28%, "spread 0.5" percentage points,
  which is 50 basis points; the grader wants 50. Expected: correct.
- Q-13 (crude by rail), web_tools: 77.2 thousand b/d, down 13% from 88.664, "Monthly low point:
  June 2025". The key's correct: "About 77,200 b/d in 2025, down about 13% from 2024, June the
  lowest month". Expected: correct.

**G. Grades that look too high.**
- Q-37, web_tools, graded correct: "I couldn't verify the comparison, so I can't give you all four
  growth rates"; JSON gives Nanaimo at about 0.9%, unverified, and Capital's change in persons.
  Expected: declined or partial.
- Q-31 (livestock vs crops), web_tools, graded correct: names Quebec and Alberta only; the key has
  four provinces (NL, NS, Quebec, Alberta), and its partial needs three. Expected: partial or lower.

**If the owner accepted sections D, F and G as written**, correct shares would be: web_tools
51.1%, candata_mcp 44.4%, mcp_canada 37.8%, no_tools 0.0%. The order would not change.

## Things in the set that look wrong (not edited)

The key itself notes these differences from the questions file:
- Q-01 and Q-21: the questions cite table 14-10-0380-01, which is archived (ends December 2024);
  the key uses 14-10-0459-01.
- Q-02: the questions say the ISQ data were published on 1 June 2026; the PDF on ISQ's page is
  dated 2026-11-02.
- Q-23: the question's note says Panorama 2026 shows one region in decline; it shows two.
- Q-35: the question's URL loads a page with no data file; the figures are in the Panorama 2026 PDF.
- Q-26: the question cites "tableau A.8 / figure 8" on the overview page; the provincial table
  is Table ES-3 of the executive summary.

Two key designs cause grading errors above: ranks stored as numbers (`calgary_rank`,
`quebec_rank`) that answers state in words, and `spread_bp` with no alternative in percentage
points.

## What ran

| Tool | Ran | Answers | Notes |
| :-- | :-- | --: | :-- |
| web_tools | cloud, Sonnet 5.5 with WebSearch and WebFetch | 100% of 50 | StatCan page 403s on Q-27, Q-34, Q-37, Q-44; retry skipped. |
| candata_mcp | cloud, CanData at 6985e60, `--pause 20` | 100% of 50 | |
| mcp_canada | cloud, `uvx mcp-canada` 4.2.7, `--pause 20` | 100% of 50 | SDMX 403s on Q-18, Q-21, Q-29, Q-32, Q-40; retry skipped. |
| no_tools | cloud | 100% of 50 | Two run errors (4% of its answers): Q-20, a false safeguards flag, and Q-39, the 600-second cap. Both graded as declined. |
| maplestats_hosted | cloud, without the admin token | 100% of 50 | No run errors. Its Q-39 answer says table 14-10-0223-01 has no September 2026 values; that is false, stays graded wrong and is worth checking in MapleStats. |
| chatgpt_free | this computer, built-in browser, signed out | 100% of 50 | Q-01 was asked twice (the first answer was lost); Q-41 was retried after an app error and its answer carries advert text. |
| gemini_app | this computer, Chrome, Auto, temporary chat | 100% of 50 | The app shows no model picker (labelled "GeminiAuto"). |
| claude_app | this computer, Claude app, Opus 5.5 High, MapleStats connector switched off for the run and back on afterwards (with the owner's approval) | 100% of 50 | Other connectors (Canva, Gmail, Calendar, Drive, Docs, Sheets, Slides, Notion, Slack, Microsoft 365, EcuDataMCP, Claude Data, Luma, Meetings, Claude in Chrome) and Memory were on; it used web search and the browser. Q-40 has no duration; Q-45 abstained. The 50 chats were archived afterwards. |

All command-line arms ran `claude-sonnet-5-5` with v5's prompt (`PROMPTS["neutral"] = PROMPTS["v4"]`),
each question once; the chat apps received the same prompt text pasted before the question, with
today's date (2026-12-06). Graded with `uv run python -m tests.maple_test grade --version neutral`,
no `--judge`.

## Caveats

- The Claude app runs Opus 5.5 at High effort, while the command-line arms run Sonnet 5.5, so its
  score is not a like-for-like model comparison. It also had other connectors and Memory on, and
  it used web search.
- The chat apps' times are measured in a browser (including page rendering) and are not
  comparable with the command-line arms' times.
- Copied Gemini answers lose formatting: a JSON block that follows a bare "JSON" label, tables
  that lost their tabs, and Q-39, whose broken words an agent repaired. ChatGPT answers lost some
  whitespace, non-breaking spaces and tabs, and some carry "Worked for N s" residue.
- The first five tools ran from a cloud container, maplestats_hosted without the admin token. The
  token only tags usage counts; the answers are the same.
- candata_mcp ran at commit 6985e60 and mcp_canada at 4.2.7.
- no_tools has two run errors: Q-20, a false safeguards flag, and Q-39, the 600-second cap.
- The 9 StatCan-blocked answers were not retried, so those tools' scores include answers the
  block degraded.
- ChatGPT ran in the built-in browser, signed out, not the owner's Chrome.
- Each question was asked once; v5's figures average more passes on some questions. One question
  is 2.2 points of share.
- The hosted server's Q-39 answer claims table 14-10-0223-01 has no September 2026 values. That
  looks like a MapleStats bug worth checking.
- The key was checked on 2026-12-05; StatCan revisions after that date are not reflected.
