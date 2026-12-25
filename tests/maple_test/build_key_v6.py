"""Build the Maple Test v6 key: a StatCan section scored on its own, and a weighted total.

v6 exists because one share of correct answers mixed two things: how well a tool answers
from Statistics Canada, and how many other publishers it covers (README, "Version 6").

- **statcan** (81 questions) is reported by itself, so covering other publishers cannot
  raise it: 71 questions answerable from Statistics Canada's public tables, and 10 on its
  methods, census and release dates (kind "reference").
- **past_misses** (9 questions) are everyday StatCan questions MapleStats once got wrong.
  They are asked and shown on their own line, outside every score: MapleStats was changed
  with most of them in view, so counting them would favour it.
- The other six modules measure breadth. They enter only the weighted total.

Past questions are chosen by rule, not by hand, because their results are known: every
question of the fresh set (N), the v5 rewrites (V), the hard set (H) and the neutral set (Q),
except those a MapleStats change was made for (`IN_SAMPLE` and the keys' own
`in_sample_for`) and the open-ended ones ("What does the data say about ..."), whose rubric
is about completeness. The older questions (C, M, A, T, X, R) are left out: MapleStats was
tuned on them.

New StatCan questions (S) come from `maple_test_v6_new.json`, written by an agent told
nothing about any tool. Each holds the table cells and formula behind its answer, so
`--refresh` recomputes every one from the Web Data Service. That file and the assembled key
stay off GitHub until every tool has answered: some tools search the web.

    uv run python -m tests.maple_test.build_key_v6             # writes maple_test_v6.json
    uv run python -m tests.maple_test.build_key_v6 --refresh   # recompute the new answers first
    uv run python -m tests.maple_test.build_key_v6 --check     # fails if the key is stale
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean
from typing import Any

HERE = Path(__file__).resolve().parent
KEY = HERE / "maple_test_v6.json"
NEW = HERE / "maple_test_v6_new.json"
DECIDED = "2026-12-25"

# Weights of the total, in points out of 100, decided before any tool was asked v6.
# Over half is StatCan, the source most Canadian questions need. The rest follows how
# often analysts turn to each kind of publisher, in steps of five; it is a judgement, so
# the report also prints every module's own score.
WEIGHTS = {
    "statcan": 55,
    "boc": 10,
    "federal": 10,
    "provincial": 10,
    "housing": 5,
    "municipal": 5,
    "international": 5,
}

# Questions a MapleStats change was made for after they were asked, which the older keys do
# not mark: pull request 499 (Q-11, Q-17, Q-27) and pull request 419 (Q-39).
IN_SAMPLE = {"Q-11", "Q-17", "Q-27", "Q-39"}
PAST_SETS = ("N-", "V-", "H-", "Q-")

# Everyday StatCan questions MapleStats missed in a reviewed run of v4, v5 or the neutral set,
# for a reason other than a source outage or a revised key, and that `eligible` leaves out.
# (Q-21, Q-40 and V-15 were missed too, and are in the section already.)
PAST_MISSES = ("A-03", "C-05", "C-16", "M-15", "N-11", "R-03", "Q-08", "Q-27", "Q-39")
# Q-39's published key keeps its first values (README, "Q-39"); v6 asks it with StatCan's
# revision of 2026-12-23.
Q39_VALUES = {
    "quebec_awe": 1300.11,
    "ontario_awe": 1390.25,
    "bc_awe": 1367.42,
    "alberta_awe": 1409.13,
    "quebec_rank": 4,
}

# What a past StatCan table question tests. "everyday" is a single headline-level figure or
# comparison; the next six are analyst work, and the new questions use the same six.
# "reference" is methods, census and release dates, which are not in the data tables.
SKILLS = (
    "everyday",
    "deep_cell",
    "series_calc",
    "ranking",
    "cross_table",
    "quality_revision",
    "trap",
    "reference",
)
PAST_SKILL = {
    **dict.fromkeys(("N-01", "N-02", "N-03", "N-04", "N-05"), "everyday"),
    **dict.fromkeys(("Q-01", "Q-05", "Q-29", "Q-30"), "everyday"),
    **dict.fromkeys(("V-02", "H-02", "H-04", "Q-40"), "deep_cell"),
    **dict.fromkeys(("V-05", "H-10", "Q-15", "Q-18", "Q-21", "Q-31", "Q-33"), "ranking"),
    "V-01": "cross_table",
    **dict.fromkeys(("V-04", "H-01", "H-03", "H-05"), "quality_revision"),
    **dict.fromkeys(("N-06", "N-09", "H-06", "H-11"), "trap"),
}
# New questions wanted per skill: they bring the table questions to 71, 20 of them everyday. The
# first ones of each skill, in the writer's order, that pass every check are taken.
NEW_WANTED = {
    "everyday": 11,
    "deep_cell": 7,
    "series_calc": 7,
    "ranking": 3,
    "cross_table": 6,
    "quality_revision": 4,
    "trap": 4,
}


def module_of(q: dict[str, Any]) -> str:
    return "housing" if q["source"] == "cmhc" else q["source"]


def on_tables(q: dict[str, Any]) -> bool:
    """Whether StatCan's data tables alone answer it, not a methods page or the calendar."""
    tables = {str(c.get("table_id") or "") for c in q["citations"]}
    return any(t[:2].isdigit() for t in tables) and q["qtype"] != "documentation"


def eligible(q: dict[str, Any]) -> bool:
    return (
        q["id"].startswith(PAST_SETS)
        and q["eval_type"] != "out_of_scope"
        and q["qtype"] != "broad_topic"
        and q["id"] not in IN_SAMPLE
        and "maplestats" not in (q.get("in_sample_for") or [])
    )


def past() -> list[dict[str, Any]]:
    out = []
    for name in ("maple_test_v5.json", "maple_test_neutral.json"):
        for q in json.loads((HERE / name).read_text(encoding="utf-8"))["questions"]:
            if not eligible(q):
                continue
            q = copy.deepcopy(q)
            q["module"] = module_of(q)
            if q["module"] == "statcan":
                q["skill"] = PAST_SKILL[q["id"]] if on_tables(q) else "reference"
            q |= {"origin": "past", "split": "test", "extra_passes": False}
            out.append(q)
    return out


def past_misses() -> list[dict[str, Any]]:
    found = {}
    for name in ("maple_test_v5.json", "maple_test_neutral.json"):
        for q in json.loads((HERE / name).read_text(encoding="utf-8"))["questions"]:
            if q["id"] in PAST_MISSES:
                found[q["id"]] = copy.deepcopy(q) | {
                    "module": "past_misses",
                    "skill": "everyday",
                    "origin": "past",
                    "split": "dev",
                    "extra_passes": False,
                }
    q39 = found["Q-39"]
    q39["expected"] = dict(Q39_VALUES)
    q39["answer_regex"] = r"1[,\s\u00a0\u202f]?300(?:[.,]\d\d)?"
    q39["tolerance"] = "Values as revised on 2026-12-23; ±0.50 $. Quebec is lowest of the four."
    q39["grading"] = {"correct": "Plus basse, avec les montants révisés (4e sur 4)."}
    for c in q39["citations"]:
        place = c["series_title"].split(";")[0].lower()
        c["value"] = Q39_VALUES[f"{place}_awe"]
        c["release_or_revision_date"] = "2026-12-23T08:30"
    return [found[i] for i in PAST_MISSES]


def pct(new: float, old: float) -> float:
    return (new / old - 1) * 100


FUNCTIONS = {
    "sum": sum,
    "len": len,
    "min": min,
    "max": max,
    "round": round,
    "abs": abs,
    "sorted": sorted,
    "zip": zip,
    "range": range,
    "mean": mean,
    "pct": pct,
}


def answers(spec: dict[str, Any], values: dict[str, list[float]]) -> dict[str, float]:
    """The spec's formulas over its cells' values (lists in period order)."""
    # One namespace, as globals: a comprehension does not see eval's locals.
    if any("__" in f for f in spec["formulas"].values()):
        raise ValueError(f"{spec['id']}: a formula may only use cells and the listed functions")
    names = {"__builtins__": {}, **FUNCTIONS, **values}
    return {k: float(eval(f, names)) for k, f in spec["formulas"].items()}


def table_id(pid: int) -> str:
    p = f"{pid:08d}"
    return f"{p[:2]}-{p[2:4]}-{p[4:]}-01"


def from_spec(spec: dict[str, Any]) -> dict[str, Any]:
    """A new question in the key's format. `grading` holds the reviewed patterns, if any."""
    citations = [
        {
            "table_id": table_id(c["pid"]),
            "vector_id": f"v{c['vector']}" if c.get("vector") else None,
            "series_title": c["title"],
            "reference_period": c["period_start"]
            if c["period_start"] == c["period_end"]
            else f"{c['period_start']} to {c['period_end']}",
            "value": c["values"][0] if len(c.get("values") or []) == 1 else None,
            "release_or_revision_date": None,
            "url": f"https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid={c['pid']:08d}01",
        }
        for c in spec["cells"].values()
    ]
    return {
        "id": spec["id"],
        "category": spec["subject"],
        "group": "statcan",
        "source": "statcan",
        "qtype": spec["skill"],
        "lang": spec["lang"],
        "question": spec["question"],
        # Only what the question asks for: a figure kept as context is not required.
        "expected": {k: v for k, v in spec["answers"].items() if k in spec["headline"]}
        or {"behaviour": spec["not_published"]},
        "headline": spec["headline"],
        "tolerances": spec["tolerances"],
        "tolerance": spec["units"],
        "citations": citations,
        "traps": spec["traps"],
        "eval_type": "numeric",
        **spec.get("grading", {}),
        "module": "statcan",
        "skill": spec["skill"],
        "origin": "new",
        "split": "test",
        "extra_passes": False,
        "in_sample_for": [],
    }


def chosen(specs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The first questions of each skill, in the writer's order, not rejected in review."""
    left = Counter(NEW_WANTED)
    out = []
    for spec in specs:
        if spec.get("rejected") or left[spec["skill"]] <= 0:
            continue
        left[spec["skill"]] -= 1
        out.append(from_spec(spec))
    return out


def build(specs: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "benchmark": "maple_test_v6",
        "decided": DECIDED,
        "weights": WEIGHTS,
        "questions": past() + chosen(specs) + past_misses(),
    }


def problems(key: dict[str, Any]) -> list[str]:
    found = []
    qs = key["questions"]
    twice = [i for i, n in Counter(q["id"] for q in qs).items() if n > 1]
    if twice:
        found.append(f"listed twice: {twice}")
    if sum(key["weights"].values()) != 100:
        found.append("the weights do not add up to 100")
    if {q["module"] for q in qs} - {"past_misses"} != set(key["weights"]):
        found.append("a module has no question or no weight")
    section = [q for q in qs if q["module"] == "statcan"]
    tables = [q for q in section if q["skill"] != "reference"]
    if (len(section), len(tables)) != (81, 71):
        found.append(f"{len(section)} StatCan questions, {len(tables)} on tables; v6 has 81, 71")
    new = Counter(q["skill"] for q in section if q["origin"] == "new")
    if new != Counter(NEW_WANTED):
        found.append(f"new questions by skill {dict(new)}; wanted {NEW_WANTED}")
    for q in tables:
        if any(not str(c["table_id"])[:2].isdigit() for c in q["citations"]):
            found.append(f"{q['id']}: cites something other than a StatCan table")
    return found


def fetch(spec: dict[str, Any]) -> dict[str, list[float]]:
    """Each cell's values, read from the Web Data Service by coordinate."""
    from datetime import date

    from tests.maple_test.build_key import _post

    out = {}
    for name, c in spec["cells"].items():
        months = (date.today() - date.fromisoformat(c["period_start"])).days // 28 + 2
        body = [{"productId": c["pid"], "coordinate": c["coordinate"], "latestN": months}]
        (reply,) = _post("getDataFromCubePidCoordAndLatestNPeriods", body)
        if reply["status"] != "SUCCESS":
            raise SystemExit(f"{spec['id']} {name}: {reply}")
        series = reply["object"]
        if c.get("vector") and series["vectorId"] != c["vector"]:
            raise SystemExit(f"{spec['id']} {name}: coordinate is v{series['vectorId']}")
        out[name] = [
            p["value"]
            for p in sorted(series["vectorDataPoint"], key=lambda p: p["refPer"])
            if c["period_start"] <= p["refPer"] <= c["period_end"]
        ]
    return out


def refresh(specs: list[dict[str, Any]]) -> list[str]:
    """Recompute each new answer from fresh data; returns what changed."""
    changed = []
    kept = [spec for spec in specs if not spec.get("rejected")]
    with ThreadPoolExecutor(4) as pool:
        fetched = list(pool.map(fetch, kept))
    for spec, values in zip(kept, fetched, strict=True):
        for name, series in values.items():
            spec["cells"][name]["values"] = series
        now = answers(spec, values)
        if now != spec["answers"]:
            changed.append(f"{spec['id']}: {spec['answers']} -> {now}")
            spec["answers"] = now
    return changed


def write(path: Path, content: Any) -> None:
    text = json.dumps(content, indent=1, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m tests.maple_test.build_key_v6")
    parser.add_argument("--check", action="store_true", help="fail if maple_test_v6.json is stale")
    parser.add_argument("--refresh", action="store_true", help="recompute the new answers from WDS")
    args = parser.parse_args()
    specs = json.loads(NEW.read_text(encoding="utf-8"))
    if args.refresh:
        print("\n".join(refresh(specs)) or "no new answer changed")
        if not args.check:
            write(NEW, specs)
    key = build(specs)
    issues = problems(key)
    for issue in issues:
        print(f"problem: {issue}", file=sys.stderr)
    if issues:
        return 1
    if args.check:
        current = json.loads(KEY.read_text(encoding="utf-8")) if KEY.exists() else None
        return int(current != key)
    write(KEY, key)
    print({m: sum(q["module"] == m for q in key["questions"]) for m in WEIGHTS})
    return 0


if __name__ == "__main__":
    sys.exit(main())
