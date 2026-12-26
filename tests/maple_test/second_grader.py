"""Measure how often the grades are wrong, with a second reader who sees neither tool nor grade.

    uv run python -m tests.maple_test.second_grader sample --size 120 --seed 1 --out DIR
    uv run python -m tests.maple_test.second_grader compare DIR

`sample` draws answers at random from the graded v6 runs, equally from those graded correct and
those not, because reviewing only the failures cannot find a wrong pass. It writes
`packet.json` (question, key, answer: nothing about the tool or the grade) and `answers.json`
(who said what, which the reader must not open). The reader writes `second.json`,
{"1": "correct", ...}. `compare` gives the agreement on "correct or not", weighted back to all
answers, and lists every disagreement for a person to settle.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
from math import sqrt
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results_v6.json"
OUTCOMES = ("correct", "partial", "hallucinated", "abstained", "referral")
# Names that would tell the reader which tool answered.
_TOOLS = re.compile(
    r"maple\s?stats|open\s?mcp|can\s?data|pipeworx|statcan2|mcp[-_ ]?canada|mcp[-_ ]?statcan|arose26",
    re.IGNORECASE,
)


def wilson(hits: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson interval for a share."""
    if n == 0:
        return 0.0, 1.0
    p, d = hits / n, 1 + z * z / n
    middle, half = p + z * z / (2 * n), z * sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (middle - half) / d), min(1.0, (middle + half) / d)


def draw(rows: list[dict[str, Any]], size: int, seed: int) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    passed = [r for r in rows if r["grade"]["outcome"] == "correct"]
    failed = [r for r in rows if r["grade"]["outcome"] != "correct"]
    picked = [r for g in (passed, failed) for r in rng.sample(g, min(size // 2, len(g)))]
    rng.shuffle(picked)
    return picked


def compare(
    drawn: dict[str, dict[str, Any]], second: dict[str, str], totals: dict[str, int]
) -> dict[str, Any]:
    """Agreement on correct-or-not within each stratum, and over all answers."""
    out: dict[str, Any] = {"disagreements": []}
    overall = 0.0
    for stratum in ("correct", "not correct"):
        ids = [i for i, r in drawn.items() if (r["outcome"] == "correct") == (stratum == "correct")]
        agree = [i for i in ids if (second[i] == "correct") == (stratum == "correct")]
        out[stratum] = {
            "read": len(ids),
            "agree": len(agree),
            "range": wilson(len(agree), len(ids)),
        }
        overall += totals[stratum] * (len(agree) / len(ids) if ids else 1.0)
        out["disagreements"] += [
            {"id": i, **drawn[i], "second": second[i]} for i in ids if i not in agree
        ]
    out["agreement_all"] = overall / sum(totals.values())
    return out


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m tests.maple_test.second_grader")
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("sample")
    s.add_argument("--size", type=int, default=120)
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("--out", type=Path, required=True)
    s.add_argument("--results", type=Path, default=RESULTS)
    c = sub.add_parser("compare")
    c.add_argument("folder", type=Path)
    args = parser.parse_args()
    if args.command == "compare":
        saved = json.loads((args.folder / "answers.json").read_text(encoding="utf-8"))
        second = json.loads((args.folder / "second.json").read_text(encoding="utf-8"))
        bad = sorted(set(saved["drawn"]) ^ set(second)) + [
            i for i, o in second.items() if o not in OUTCOMES
        ]
        if bad:
            raise SystemExit(f"second.json is missing or has unknown entries: {bad}")
        print(json.dumps(compare(saved["drawn"], second, saved["totals"]), indent=1))
        return 0
    report = json.loads(args.results.read_text(encoding="utf-8"))
    questions = {q["id"]: q for q in report["questions"]}
    rows = report["answers"]
    args.out.mkdir(parents=True)
    packet, drawn = [], {}
    for n, row in enumerate(draw(rows, args.size, args.seed), start=1):
        run = row["run"]
        q = questions[run["question_id"]]
        packet.append(
            {
                "n": str(n),
                "question": q["question"],
                "key": {k: q.get(k) for k in ("expected", "tolerance", "grading", "traps")},
                "answer": _TOOLS.sub("[tool]", run["response"]),
            }
        )
        drawn[str(n)] = {
            "arm": run["arm"],
            "question_id": run["question_id"],
            "outcome": row["grade"]["outcome"],
        }
    passed = sum(r["grade"]["outcome"] == "correct" for r in rows)
    totals = {"correct": passed, "not correct": len(rows) - passed}
    for name, content in (("packet", packet), ("answers", {"drawn": drawn, "totals": totals})):
        text = json.dumps(content, indent=1, ensure_ascii=False) + "\n"
        (args.out / f"{name}.json").write_text(text, encoding="utf-8")
    print(f"{len(packet)} answers in {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
