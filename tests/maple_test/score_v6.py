"""Score graded v6 answers: the StatCan section by itself, then the weighted total.

    uv run python -m tests.maple_test grade --version v6        # writes results_v6.json
    uv run python -m tests.maple_test.score_v6                  # prints both tables

Rules fixed before any run (README, "Version 6"):

- Only a fully correct answer scores. Partial and wrong shares are shown beside it.
- A question asked several times scores the mean of its passes.
- A module's score is the mean of its questions. The total weighs the modules by
  `build_key_v6.WEIGHTS`.
- Everyday questions MapleStats once missed (`past_misses`) are shown apart and score nothing.
- A tool with an unanswered question in a module gets no score for it, and no total.
- Ranges are 95% bootstrap intervals over questions. The gap to the leading tool is
  computed on the same questions, which is a sharper test than comparing two ranges.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean
from typing import Any

from tests.maple_test.build_key_v6 import SKILLS, WEIGHTS

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results_v6.json"
SECTION = "statcan"
DRAWS = 4000

Scores = dict[str, dict[str, float]]  # arm -> question id -> share of passes correct


def scores(report: dict[str, Any], outcome: str = "correct") -> Scores:
    passes: dict[str, dict[str, list[bool]]] = defaultdict(lambda: defaultdict(list))
    for row in report["answers"]:
        run = row["run"]
        passes[run["arm"]][run["question_id"]].append(row["grade"]["outcome"] == outcome)
    return {arm: {q: mean(v) for q, v in qs.items()} for arm, qs in passes.items()}


def interval(values: list[float], seed: int = 6) -> tuple[float, float]:
    """95% bootstrap interval of the mean, resampling questions."""
    rng = random.Random(seed)
    means = sorted(mean(rng.choices(values, k=len(values))) for _ in range(DRAWS))
    return means[int(0.025 * DRAWS)], means[int(0.975 * DRAWS) - 1]


def module_scores(
    mine: dict[str, float], questions: list[dict[str, Any]]
) -> dict[str, float | None]:
    out: dict[str, float | None] = {}
    for module in WEIGHTS:
        ids = [q["id"] for q in questions if q["module"] == module]
        out[module] = mean(mine[i] for i in ids) if ids and all(i in mine for i in ids) else None
    return out


def total(modules: dict[str, float | None]) -> float | None:
    if any(modules[m] is None for m in WEIGHTS):
        return None
    return sum(WEIGHTS[m] * (modules[m] or 0.0) for m in WEIGHTS) / sum(WEIGHTS.values())


def _p(x: float | None) -> str:
    return "–" if x is None else f"{x:.1%}"


def render(report: dict[str, Any]) -> str:
    questions = report["questions"]
    right, wrong, part = (scores(report, o) for o in ("correct", "hallucinated", "partial"))
    section = [q for q in questions if q["module"] == SECTION]
    ids = [q["id"] for q in section]
    whole = {a: s for a, s in right.items() if all(i in s for i in ids)}
    order = sorted(whole, key=lambda a: -mean(whole[a][i] for i in ids))
    skills = [s for s in SKILLS if any(q["skill"] == s for q in section)]
    lines = [
        "## StatCan section",
        "",
        f"{len(ids)} questions, all on Statistics Canada.",
        "",
        "| Tool | Correct | 95% range | Gap to first | Partial | Wrong | New questions only |",
        "| :-- | --: | --: | --: | --: | --: | --: |",
    ]
    new = [q["id"] for q in section if q["origin"] == "new"]
    for arm in order:
        s = whole[arm]
        low, high = interval([s[i] for i in ids])
        gap = "–"
        if arm != order[0]:
            diff = [whole[order[0]][i] - s[i] for i in ids]
            g_low, g_high = interval(diff)
            gap = f"{mean(diff) * 100:.1f} ({g_low * 100:.1f} to {g_high * 100:.1f})"
        lines.append(
            f"| {arm} | {_p(mean(s[i] for i in ids))} | {low:.0%} to {high:.0%} | {gap} "
            f"| {_p(mean(part[arm][i] for i in ids))} | {_p(mean(wrong[arm][i] for i in ids))} "
            f"| {_p(mean(s[i] for i in new) if new else None)} |"
        )
    lines += [
        "",
        "### By kind of question",
        "",
        "| Tool | " + " | ".join(skills) + " |",
        "| :-- |" + " --: |" * len(skills),
    ]
    for arm in order:
        cells = [_p(mean(whole[arm][q["id"]] for q in section if q["skill"] == s)) for s in skills]
        lines.append(f"| {arm} | " + " | ".join(cells) + " |")
    missed = [q["id"] for q in questions if q["module"] == "past_misses"]
    if missed:
        lines += [
            "",
            "### Everyday questions MapleStats missed before (not in any score)",
            "",
            "MapleStats was changed with most of these in view, so they show whether it improved,",
            "not how it compares.",
            "",
            "| Tool | Correct |",
            "| :-- | --: |",
        ]
        for arm in order:
            done = [right[arm][i] for i in missed if i in right[arm]]
            lines.append(f"| {arm} | {sum(done):g} of {len(done)} |")
    by_module = {a: module_scores(s, questions) for a, s in right.items()}
    lines += [
        "",
        "## Weighted total",
        "",
        "| Tool | Total | " + " | ".join(f"{m} ({w})" for m, w in WEIGHTS.items()) + " |",
        "| :-- | --: |" + " --: |" * len(WEIGHTS),
    ]
    for arm in sorted(by_module, key=lambda a: -(total(by_module[a]) or -1.0)):
        modules = by_module[arm]
        lines.append(
            f"| {arm} | {_p(total(modules))} | "
            + " | ".join(_p(modules[m]) for m in WEIGHTS)
            + " |"
        )
    left_out = sorted(set(right) - set(whole))
    if left_out:
        lines += ["", "Not every StatCan question answered, so not scored: " + ", ".join(left_out)]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m tests.maple_test.score_v6")
    parser.add_argument("results", nargs="?", type=Path, default=RESULTS)
    args = parser.parse_args()
    sys.stdout.write(render(json.loads(args.results.read_text(encoding="utf-8"))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
