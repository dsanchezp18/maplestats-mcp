"""What an answer costs, checked against the published token prices.

    uv run python -m tests.maple_test.costs tests/maple_test/runs_v6/*.jsonl

The CLI reports a cost per answer. This recomputes it from the recorded tokens, so that a
wrong price or a missing charge shows, and splits it into what was written to the prompt
cache, read from it, and written by the model. An arm without web tools must match to the
cent fraction; for the others the difference is what a second model spent reading pages
plus the fee per search. Cost depends on the CLI's caching: it writes to the 1-hour cache at
twice the input price. `cost_5m` restates the total with 5-minute writes, as a caller of
the API could choose, assuming the same cache hits.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path
from typing import Any

# US dollars per million tokens, https://platform.claude.com/docs/en/about-claude/pricing,
# read 2026-12-26: new input, 1-hour cache write, 5-minute cache write, cache read, output.
PRICES = {
    "claude-sonnet-5-5": {"input": 2.0, "write": 4.0, "write_5m": 2.5, "read": 0.1, "output": 10.0}
}
FIELDS = {
    "input": "input_tokens",
    "write": "cache_creation_tokens",
    "read": "cache_read_tokens",
    "output": "output_tokens",
}
# Tools that can make an answer cost more than its recorded tokens explain. Web tools: see
# above. The shell: when a background command ends after the answer, the CLI takes another
# turn, and its token counts then cover only that turn (two of 447 answers on 2026-12-26),
# while its cost covers both.
EXTRA_TOOLS = frozenset({"WebFetch", "WebSearch", "Bash"})


def parts(row: dict[str, Any]) -> dict[str, float]:
    """The dollars one answer's own tokens cost at list price, by kind of token."""
    price = PRICES[row["requested_model"]]
    return {kind: (row[name] or 0) * price[kind] / 1e6 for kind, name in FIELDS.items()}


def unexplained(row: dict[str, Any]) -> float:
    """Recorded cost less what the answering model's tokens explain."""
    return row["cost_usd"] - sum(parts(row).values())


def summary(rows: Iterable[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """Per arm, the average answer's tokens and dollars."""
    arms: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row.get("cost_usd") is not None and row.get("output_tokens") is not None:
            arms[row["arm"]].append(row)
    out = {}
    for arm, items in arms.items():
        n = len(items)
        tokens = {k: sum(r[name] or 0 for r in items) / n for k, name in FIELDS.items()}
        dollars = {k: sum(parts(r)[k] for r in items) / n for k in FIELDS}
        cost = sum(r["cost_usd"] for r in items) / n
        price = PRICES[items[0]["requested_model"]]
        out[arm] = {
            "answers": n,
            **{f"{k}_tokens": v for k, v in tokens.items()},
            **{f"{k}_usd": v for k, v in dollars.items()},
            "other_usd": sum(unexplained(r) for r in items) / n,
            "cost": cost,
            "cost_5m": cost - tokens["write"] * (price["write"] - price["write_5m"]) / 1e6,
            "usd_per_million_tokens": cost / sum(tokens.values()) * 1e6,
        }
    return out


def mismatches(rows: Iterable[dict[str, Any]], tolerance: float = 1e-6) -> list[str]:
    """Answers whose recorded cost the list prices do not explain and EXTRA_TOOLS do not excuse."""
    return [
        f"{r['arm']} {r['question_id']}#{r['repeat']}: {unexplained(r):+.6f}"
        for r in rows
        if r.get("cost_usd") is not None
        and r.get("output_tokens") is not None
        and abs(unexplained(r)) > tolerance
        and not (unexplained(r) > 0 and EXTRA_TOOLS & set(r["tool_calls"]))
    ]


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m tests.maple_test.costs")
    parser.add_argument("runs", nargs="+", type=Path)
    args = parser.parse_args()
    rows = [json.loads(line) for path in args.runs for line in path.read_text("utf-8").splitlines()]
    print("| Arm | Answers | Written to cache | Read from cache | Output | Other $ | $ per answer")
    for arm, s in sorted(summary(rows).items(), key=lambda kv: kv[1]["cost"]):
        print(
            f"| {arm} | {s['answers']:.0f} | {s['write_tokens']:,.0f} (${s['write_usd']:.4f})"
            f" | {s['read_tokens']:,.0f} (${s['read_usd']:.4f})"
            f" | {s['output_tokens']:,.0f} (${s['output_usd']:.4f})"
            f" | {s['other_usd']:.4f} | {s['cost']:.4f} (5-minute cache: {s['cost_5m']:.4f})"
        )
    bad = mismatches(rows)
    print("\n".join(bad) or "every cost matches the list prices")
    return int(bool(bad))


if __name__ == "__main__":
    sys.exit(main())
