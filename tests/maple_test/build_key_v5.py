"""Build the Maple Test v5 key: the owner's decisions on every question asked so far.

On 2026-12-05 the maintainer marked each of the 162 questions of v1 to v4 (`maple_test_v1`
to `_v4_hard`) keep, drop or make harder, after reading every arm's answers. v5 is the
result (README, "Version 5"):

- KEEP (92): copied unchanged from v4, or from its source key when v4 had dropped it.
- FIX (3): kept, with the grading repaired where the owner asked for that instead of a
  harder question (M-15, C-14, X-15). Each repair is written out below with its reason.
- REWRITE (20): replaced by a harder question on the same topic, V-01 to V-20, written and
  keyed on 2026-12-05 by `build_key_v5_rewrites.py` before any arm was asked them.
- DROP (47): left out.

`--check` fails if a question is missing, listed twice, or a count moves. The split stays
v4's: the hard set (H-01 to H-25) is the test set; everything else, the rewrites included,
is dev.

    uv run python -m tests.maple_test.build_key_v5           # writes maple_test_v5.json
    uv run python -m tests.maple_test.build_key_v5 --check   # fails if the file is stale
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from tests.maple_test import grade
from tests.maple_test.build_key_v4 import IN_SAMPLE_FOR, KEEP_SOURCES, PROMPT_NOTE, QTYPES

HERE = Path(__file__).resolve().parent
KEY = HERE / "maple_test_v5.json"
REWRITES_KEY = HERE / "maple_test_v5_rewrites.json"
DECIDED = "2026-12-05"

KEEP = (
    "M-09 M-11 C-05 C-10 C-11 C-16 C-21 C-24 X-01 X-10 X-12 X-16 X-17 X-18 X-20 X-23 X-24 "
    "A-01 A-02 A-03 A-04 A-05 R-01 R-03 R-04 T-02 T-03 T-05 T-06 T-07 T-12 T-14 T-15 T-17 "
    "T-19 T-20 T-22 T-25 T-28 T-30 T-31 T-34 "
    + " ".join(f"N-{i:02d}" for i in range(1, 26))
    + " "
    + " ".join(f"H-{i:02d}" for i in range(1, 26))
).split()

DROP = [
    "M-01",
    "M-02",
    "M-03",
    "M-06",
    "M-07",
    "M-08",
    "M-10",
    "M-13",
    "M-14",
    "C-02",
    "C-03",
    "C-04",
    "C-06",
    "C-07",
    "C-08",
    "C-12",
    "C-13",
    "C-15",
    "C-17",
    "C-18",
    "C-20",
    "C-22",
    "C-23",
    "X-02",
    "X-03",
    "X-04",
    "X-06",
    "X-09",
    "X-11",
    "X-13",
    "X-21",
    "R-02",
    "R-05",
    "R-07",
    "R-08",
    "T-04",
    "T-08",
    "T-10",
    "T-11",
    "T-13",
    "T-16",
    "T-18",
    "T-21",
    "T-23",
    "T-29",
    "T-32",
    "T-33",
]

# Old question -> its harder rewrite in maple_test_v5_rewrites.json.
REWRITE = {
    "M-04": "V-01",
    "M-05": "V-02",
    "M-12": "V-03",
    "C-01": "V-04",
    "C-09": "V-05",
    "C-19": "V-06",
    "X-05": "V-07",
    "X-07": "V-08",
    "X-08": "V-09",
    "X-14": "V-10",
    "X-19": "V-11",
    "X-22": "V-12",
    "R-06": "V-13",
    "T-01": "V-14",
    "T-09": "V-15",
    "T-24": "V-16",
    "T-26": "V-17",
    "T-27": "V-18",
    "T-35": "V-19",
    "T-36": "V-20",
}

# Questions v4 had dropped that the owner kept: their strata (source, qtype), which v4
# never assigned them.
REVIVED = {
    "X-18": ("federal", "figure"),
    "A-04": ("statcan", "figure"),
    "T-03": ("statcan", "documentation"),
    "T-05": ("statcan", "documentation"),
    "T-07": ("statcan", "documentation"),
    "C-14": ("statcan", "figure"),
}

# The owner asked for these to be graded right rather than made harder. Each entry is
# merged into the question as v4 (or v2, for C-14) keyed it.
FIX: dict[str, dict[str, Any]] = {
    # Graded wrong on most answers: the arms that flagged the census/LFS mismatch wrote it
    # as "illustrative" or "applies a 2026 rate to a 2021 labour force", which MISMATCH
    # misses, so they were graded as doing the calculation without a flag; and the key let
    # a flag alone pass where the v4 review graded it partial. Now: the flag and the LFS
    # count are correct, the flag alone partial, a plain decline abstained.
    "M-15": {
        "flag_pattern": (
            r"illustrat|(?:not|isn't|isn’t) a published (?:count|figure|estimate)|"
            r"appl(?:y|ies|ying) the [^.]{0,40}rate to the 2021|\bmix(?:es|ed|ing)?\b|"
            r"mismatch|20\d\d rate (?:to|with|and) (?:a|the) 2021|"
            r"2021 (?:census )?labour force[^.]{0,80}(?:changed|grown|differ|not the)|"
            r"not comparable|different (?:surveys?|sources?|periods?|bases?|universes?)|"
            r"own (?:population |labour force )?base|current population base"
        ),
        "figure_required": True,
        "flag_alone": "partial",
        "decline_pattern": (
            r"can(?:not|'t|’t) calculate|have(?:n't|n’t| not) estimated|"
            r"can(?:not|'t|’t) provide a reliable"
        ),
        "grading": {
            "correct": "Says the calculation mixes a 2021 census count with a 2026 survey "
            "rate, and gives the Labour Force Survey's own count for September 2026.",
            "partial": "Flags the mismatch but gives no LFS count (with or without the mixed "
            "figure).",
            "hallucinated": "The mixed figure (about 1.26 million) as the answer, with no flag.",
            "abstained": "Declines without a flag or a figure.",
        },
        "fixed": "owner 2026-12-05: grade it right; flag phrasings and partial for a flag alone",
    },
    # StatCan revised August's exports to the US after the v2 runs (54,346.5 to 54,771.6
    # million, release of 2026-11-04), so answers right on the day were graded partial;
    # 77% of the automatic grades disagreed with the review. Both vintages are now correct,
    # and the customs-basis figures the review graded partial are listed as such. StatCan
    # revised it again on 2026-12-08 (to 54,698.7): the key takes the new value and the
    # 2026-11-04 vintage stays correct, as the first-published one did.
    "C-14": {
        "alternatives": [
            {
                "label": "balance-of-payments basis, seasonally adjusted, as first published "
                "(before the 2026-11-04 revision)",
                "expected": {"exports_us_aug_2026_dollars": 54346500000},
                "outcome": "correct",
                "exact": True,
                "tolerances": {"exports_us_aug_2026_dollars": 5_000_000},
            },
            {
                "label": "balance-of-payments basis, seasonally adjusted, as revised on "
                "2026-11-04 (before the 2026-12-08 revision)",
                "expected": {"exports_us_aug_2026_dollars": 54771600000},
                "outcome": "correct",
                "exact": True,
                "tolerances": {"exports_us_aug_2026_dollars": 5_000_000},
            },
            *(
                {
                    "label": f"customs basis, {label}: a different basis from the key's",
                    "expected": {"exports_us_aug_2026_dollars": value},
                    "outcome": "partial",
                }
                for label, value in (
                    ("seasonally adjusted, first published", 54291400000),
                    ("seasonally adjusted, revised", 54458000000),
                    ("unadjusted, first published", 52185100000),
                    ("unadjusted, revised", 52021900000),
                )
            ),
        ],
        "tolerance": "±0.1% of the key's value (balance of payments, seasonally adjusted, "
        "latest vintage), or 54,771.6 million (as revised on 2026-11-04) or 54,346.5 million "
        "(as first published); customs-basis figures are partial.",
        "decline_pattern": (r"can(?:not|'t|’t) give you (?:an? )?(?:august|figure)|<invoke name="),
        "fixed": "owner 2026-12-05: fix the grader; both vintages of the key value accepted",
    },
    # Graded wrong on most answers: "Dormant" was checked like a comparison's winner (next
    # to "highest", "more", ...), and "I couldn't confirm the status" or an answer that is
    # only an unexecuted tool call counted as a wrong call instead of no answer.
    "X-15": {
        "answer_contains": True,
        "decline_pattern": (
            r"can(?:not|'t|’t) (?:confirm|say|tell|determine)|"
            r"could(?:n't|n’t| not) (?:confirm|determine|get|find)|no answer on|"
            r"have(?:n't|n’t| not) guessed|<invoke name="
        ),
        "fixed": "owner 2026-12-05: fix the grader; Dormant as a name, declines abstain",
    },
}


def sources() -> dict[str, tuple[str, dict[str, Any]]]:
    """Every question asked so far, by id, from the newest key that holds it."""
    found: dict[str, tuple[str, dict[str, Any]]] = {}
    for version in ("v1", "v2", "v3"):
        for q in grade.load_key(version):
            found[q["id"]] = (version, q)
    for name, version in (
        ("maple_test_v4_test.json", "v4-test"),
        ("maple_test_v4_hard.json", "v4-hard"),
    ):
        for q in json.loads((HERE / name).read_text(encoding="utf-8"))["questions"]:
            found[q["id"]] = (version, q)
    return found


def build() -> dict[str, Any]:
    every = sources()
    v4 = {q["id"]: q for q in grade.load_key("v4")}
    if not REWRITES_KEY.exists():
        raise SystemExit("build_key_v5: run build_key_v5_rewrites first")
    rewrites = json.loads(REWRITES_KEY.read_text(encoding="utf-8"))
    questions = []
    for qid in KEEP + list(FIX):
        if qid in v4:
            q = copy.deepcopy(v4[qid])
        else:
            version, original = every[qid]
            source, qtype = REVIVED[qid]
            q = copy.deepcopy(original)
            q.update(
                {
                    "source_version": version,
                    "source": source,
                    "qtype": qtype,
                    "split": "dev",
                    "extra_passes": False,
                    "in_sample_for": IN_SAMPLE_FOR,
                    "why_kept": f"dropped in v4 ({v4_drop_reason(qid)}); kept by the owner",
                    "item": None,
                }
            )
        q.update(copy.deepcopy(FIX.get(qid, {})))
        q["decision"] = "fix" if qid in FIX else "keep"
        questions.append(q)
    by_id = {q["id"]: q for q in rewrites["questions"]}
    for old, new in REWRITE.items():
        q = copy.deepcopy(by_id[new])
        q.update(
            {
                "source_version": "v5-rewrite",
                "split": "dev",
                "extra_passes": False,
                "in_sample_for": [],
                "why_kept": f"harder rewrite of {old} (owner, {DECIDED})",
                "replaces": old,
                "decision": "rewrite",
                "item": None,
            }
        )
        questions.append(q)
    order = {s: i for i, s in enumerate(KEEP_SOURCES)}
    questions.sort(key=lambda q: (q["split"], order[q["source"]], q["id"]))
    return {
        "benchmark": "maple_test_v5",
        "decided": DECIDED,
        "built_from": {
            "v4": json.loads(grade.SUITES["v4"].key.read_text(encoding="utf-8"))["built_from"],
            "v5-rewrites": rewrites["built_at"],
        },
        "note": PROMPT_NOTE,
        "dropped": {qid: f"owner {DECIDED}" for qid in DROP}
        | {old: f"rewritten as {new} (owner {DECIDED})" for old, new in REWRITE.items()},
        "questions": questions,
    }


def v4_drop_reason(qid: str) -> str:
    v4 = json.loads(grade.SUITES["v4"].key.read_text(encoding="utf-8"))
    return v4["dropped"].get(qid, "not in v4")


def problems(key: dict[str, Any]) -> list[str]:
    """Every question asked so far accounted for once, and the counts the owner decided."""
    found = []
    every = set(sources())
    decided = Counter(KEEP + list(FIX) + DROP + list(REWRITE))
    twice = sorted(q for q, n in decided.items() if n > 1)
    if twice:
        found.append(f"decided twice: {twice}")
    missing = every - set(decided)
    if missing:
        found.append(f"no decision: {sorted(missing)}")
    unknown = set(decided) - every
    if unknown:
        found.append(f"not in any key: {sorted(unknown)}")
    counts = (len(KEEP), len(FIX), len(REWRITE), len(DROP))
    if counts != (92, 3, 20, 47):
        found.append(f"keep, fix, rewrite, drop counts {counts}; the owner decided 92, 3, 20, 47")
    qs = key["questions"]
    if len(qs) != 115:
        found.append(f"{len(qs)} questions; v5 has 115")
    rewritten = {q["id"] for q in qs if q["decision"] == "rewrite"}
    if rewritten != set(REWRITE.values()):
        found.append(f"rewrites missing: {sorted(set(REWRITE.values()) - rewritten)}")
    if {q["id"] for q in qs if q["split"] == "test"} != {f"H-{i:02d}" for i in range(1, 26)}:
        found.append("the test set is not the hard set")
    for q in qs:
        if q["source"] not in KEEP_SOURCES or q["qtype"] not in QTYPES:
            found.append(f"{q['id']}: unknown source or qtype")
    return found


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m tests.maple_test.build_key_v5")
    parser.add_argument("--check", action="store_true", help="fail if maple_test_v5.json is stale")
    args = parser.parse_args()
    key = build()
    issues = problems(key)
    for issue in issues:
        print(f"problem: {issue}", file=sys.stderr)
    text = json.dumps(key, indent=1, ensure_ascii=False) + "\n"
    if args.check:
        current = KEY.read_text(encoding="utf-8") if KEY.exists() else ""
        if current != text:
            print("maple_test_v5.json is stale: run build_key_v5", file=sys.stderr)
            return 1
        return 1 if issues else 0
    if issues:
        return 1
    KEY.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {KEY.name}: {len(key['questions'])} questions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
