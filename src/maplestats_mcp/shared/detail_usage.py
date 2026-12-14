"""How results are read: brief or full, how large, how often cut, and how often brief fell short.

Added 2026-12-14 to answer a question /stats could not: do models choose the brief or
the full format sensibly, and do the large results reach the callers who need the brief
format. Everything here is a count under a fixed label, like the rest of shared/usage.py,
and never holds arguments, query text, result content, or a session identifier.

- **Mode** of a call: `brief` or `full` (the `detail` argument of call_tool, brief when
  omitted) or `direct` (a tool called by its own name, which answers in full because a client
  that lists the tool checks the result against its output schema; see
  response_budget._take_detail). A direct call that names `detail` counts under that value.
- **Result size** in estimated tokens, in five fixed ranges, by mode.
- **Tokens delivered** per mode, in total and per UTC day.
- **Cut results**: calls whose result the response budget trimmed, by tool.
- **Full after brief**: calls with detail=full to a tool the same session called in brief
  within WINDOW_SECONDS. The sign that the brief result did not give a model what it needed.
  The session is matched in memory only, from a hash that is never exposed or saved, in a
  bounded table. Under protocol 2026-07-28 every request is its own connection and gets a
  new session id, so this signal is zero for those clients; `sessions` says how often a call
  came from a session already seen, which tells whether the signal can work at all.
- **Result sizes per tool** (calls, characters, the largest), saved with the rest so a
  restart does not empty them.

The counts are kept in the usage file beside the per-tool counts (shared/usage.py): each save
adds what this process counted since its last save to what the file holds. A file written
before this module has no such section, and an unreadable section is ignored, never a reason
to set the whole file aside.
"""

from __future__ import annotations

import hashlib
import time
from collections import Counter, OrderedDict
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from maplestats_mcp.shared.brief import estimated_tokens, normalize_detail

# Mode of a call: the call_tool `detail` argument, or a tool called by its own name.
MODES = ("brief", "full", "direct")
MODE_DIRECT = "direct"

# Result size ranges, in estimated tokens: (label, exclusive upper bound; None = no bound).
BUCKETS: tuple[tuple[str, int | None], ...] = (
    ("under_1k", 1_000),
    ("1k_to_5k", 5_000),
    ("5k_to_20k", 20_000),
    ("20k_to_50k", 50_000),
    ("50k_or_more", None),
)
BUCKET_NAMES = tuple(label for label, _ in BUCKETS)

# A full call to the same tool within this many seconds of a brief call by the same
# session counts as "full after brief".
WINDOW_SECONDS = 120
# Sessions remembered at once; the oldest is forgotten first.
MAX_REMEMBERED = 5_000
# Days of tokens delivered kept in the file.
TOKEN_DAYS = 90

_TOKEN_DAYS_FORMAT = "%Y-%m-%d"

# The call being counted, so the response budget can say it cut the result. Set by
# UsageMiddleware around each call; tasks inherit it, and the dict is shared.
_call_note: ContextVar[dict[str, bool] | None] = ContextVar("maplestats_call_note", default=None)


def watch_call() -> tuple[dict[str, bool], Any]:
    """Start noting events of one call; returns the note and the token for `end_call`."""
    note: dict[str, bool] = {}
    return note, _call_note.set(note)


def end_call(token: Any) -> None:
    _call_note.reset(token)


def note_trimmed() -> None:
    """Say that the response budget cut the result of the call being counted."""
    note = _call_note.get()
    if note is not None:
        note["trimmed"] = True


def bucket_for(tokens: int) -> str:
    """The size range an estimate of `tokens` falls in."""
    for label, bound in BUCKETS:
        if bound is None or tokens < bound:
            return label
    return BUCKET_NAMES[-1]  # unreachable: the last range has no bound


def call_mode(called: str, arguments: dict[str, Any]) -> str:
    """The mode of a call: call_tool's `detail` (brief when absent), or direct.

    `called` is the name the client sent, `arguments` its arguments. For call_tool the
    detail can sit at the top level or, as clients that cannot pass it do, inside the
    target's `arguments`.
    """
    if called == "call_tool":
        detail = arguments.get("detail")
        inner = arguments.get("arguments")
        if detail is None and isinstance(inner, dict):
            detail = inner.get("detail")
        return normalize_detail(detail)
    if "detail" in arguments:
        return normalize_detail(arguments["detail"])
    return MODE_DIRECT


class Counts:
    """The counts this module keeps, in the shape they are saved in."""

    def __init__(self) -> None:
        self.modes: Counter[tuple[str, str]] = Counter()  # (tool, mode)
        self.client_modes: Counter[tuple[str, str]] = Counter()  # (client label, mode)
        self.buckets: Counter[tuple[str, str]] = Counter()  # (mode, size range)
        self.tokens: Counter[str] = Counter()  # mode: estimated tokens delivered
        self.token_days: dict[str, Counter[str]] = {}  # UTC day: mode: tokens
        self.trimmed: Counter[str] = Counter()  # tool: results cut by the budget
        self.full_after_brief: Counter[str] = Counter()  # tool
        self.sizes: dict[str, list[int]] = {}  # tool: [results, characters, largest]
        # "calls" with a session id, "repeats" of those from a session already seen.
        self.sessions: Counter[str] = Counter()

    def empty(self) -> bool:
        return not (
            self.modes
            or self.client_modes
            or self.buckets
            or self.tokens
            or self.token_days
            or self.trimmed
            or self.full_after_brief
            or self.sizes
            or self.sessions
        )

    def add(self, other: Counts) -> None:
        """Add `other`'s counts to these; the largest result is the larger of the two."""
        self.modes.update(other.modes)
        self.client_modes.update(other.client_modes)
        self.buckets.update(other.buckets)
        self.tokens.update(other.tokens)
        for day, counts in other.token_days.items():
            self.token_days.setdefault(day, Counter()).update(counts)
        self._drop_old_days()
        self.trimmed.update(other.trimmed)
        self.full_after_brief.update(other.full_after_brief)
        self.sessions.update(other.sessions)
        for tool, (results, chars, largest) in other.sizes.items():
            mine = self.sizes.setdefault(tool, [0, 0, 0])
            mine[0] += results
            mine[1] += chars
            mine[2] = max(mine[2], largest)

    def _drop_old_days(self) -> None:
        for day in sorted(self.token_days)[:-TOKEN_DAYS]:
            del self.token_days[day]

    def to_json(self) -> dict[str, Any]:
        def nested(counter: Counter[tuple[str, str]]) -> dict[str, dict[str, int]]:
            out: dict[str, dict[str, int]] = {}
            for (first, second), count in sorted(counter.items()):
                out.setdefault(first, {})[second] = count
            return out

        return {
            "by_tool": nested(self.modes),
            "by_client": nested(self.client_modes),
            "buckets": nested(self.buckets),
            "tokens": dict(sorted(self.tokens.items())),
            "token_days": {
                day: dict(sorted(c.items())) for day, c in sorted(self.token_days.items())
            },
            "trimmed": dict(sorted(self.trimmed.items())),
            "full_after_brief": dict(sorted(self.full_after_brief.items())),
            "sizes": {tool: list(row) for tool, row in sorted(self.sizes.items())},
            "sessions": dict(sorted(self.sessions.items())),
        }

    @classmethod
    def from_json(cls, body: Any) -> Counts:
        """Read a saved section; an empty set of counts when it is missing or not valid."""
        counts = cls()
        try:
            if not isinstance(body, dict):
                return cls()
            for tool, modes in body.get("by_tool", {}).items():
                for mode, n in modes.items():
                    if mode in MODES:
                        counts.modes[(str(tool), mode)] = _count(n)
            for label, modes in body.get("by_client", {}).items():
                for mode, n in modes.items():
                    if mode in MODES:
                        counts.client_modes[(str(label), mode)] = _count(n)
            for mode, ranges in body.get("buckets", {}).items():
                for label, n in ranges.items():
                    if mode in MODES and label in BUCKET_NAMES:
                        counts.buckets[(mode, label)] = _count(n)
            for mode, n in body.get("tokens", {}).items():
                if mode in MODES:
                    counts.tokens[mode] = _count(n)
            for day, modes in body.get("token_days", {}).items():
                datetime.strptime(day, _TOKEN_DAYS_FORMAT)
                counts.token_days[day] = Counter(
                    {mode: _count(n) for mode, n in modes.items() if mode in MODES}
                )
            for tool, n in body.get("trimmed", {}).items():
                counts.trimmed[str(tool)] = _count(n)
            for tool, n in body.get("full_after_brief", {}).items():
                counts.full_after_brief[str(tool)] = _count(n)
            for key, n in body.get("sessions", {}).items():
                if key in ("calls", "repeats"):
                    counts.sessions[key] = _count(n)
            for tool, row in body.get("sizes", {}).items():
                results, chars, largest = row
                counts.sizes[str(tool)] = [_count(results), _count(chars), _count(largest)]
        except (ValueError, TypeError, KeyError, AttributeError):
            return cls()
        return counts


def _session_key(session: str) -> str:
    """A short hash of the session id: what the in-memory tables hold, never the id."""
    return hashlib.blake2b(session.encode(), digest_size=8).hexdigest()


def _count(value: Any) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"not a count: {value!r}")
    return value


class DetailUsage:
    """The totals (what the file holds plus this process) and what is not saved yet."""

    def __init__(self) -> None:
        self.totals = Counts()
        self.pending = Counts()
        # (session hash, tool) -> when that session last made a brief call to the tool.
        self._brief_calls: OrderedDict[tuple[str, str], float] = OrderedDict()
        self._seen_sessions: OrderedDict[str, None] = OrderedDict()

    def record(
        self,
        tool: str,
        mode: str | None,
        client: str | None,
        chars: int,
        trimmed: bool,
        session: str | None = None,
        now: float | None = None,
    ) -> None:
        """Count one successful result: its size always, its mode when the tool has one."""
        tokens = estimated_tokens(chars)
        key = None if session is None else _session_key(session)
        repeat = key is not None and self._remember_session(key)
        for counts in (self.totals, self.pending):
            row = counts.sizes.setdefault(tool, [0, 0, 0])
            row[0] += 1
            row[1] += chars
            row[2] = max(row[2], chars)
            if key is not None:
                counts.sessions["calls"] += 1
                counts.sessions["repeats"] += repeat
            if mode is None:
                continue
            counts.modes[(tool, mode)] += 1
            if client is not None:
                counts.client_modes[(client, mode)] += 1
            counts.buckets[(mode, bucket_for(tokens))] += 1
            counts.tokens[mode] += tokens
            day = datetime.now(UTC).strftime(_TOKEN_DAYS_FORMAT)
            counts.token_days.setdefault(day, Counter())[mode] += tokens
            counts._drop_old_days()
            if trimmed:
                counts.trimmed[tool] += 1
        if mode is not None and key is not None:
            self._watch_brief(tool, mode, key, time.monotonic() if now is None else now)

    def _remember_session(self, key: str) -> bool:
        """Remember a session; True when it was already remembered (the oldest is forgotten)."""
        seen = key in self._seen_sessions
        self._seen_sessions[key] = None
        self._seen_sessions.move_to_end(key)
        while len(self._seen_sessions) > MAX_REMEMBERED:
            self._seen_sessions.popitem(last=False)
        return seen

    def _watch_brief(self, tool: str, mode: str, key: str, now: float) -> None:
        """Remember a brief call; count a full call that follows one within the window."""
        if mode not in ("brief", "full"):
            return
        pair = (key, tool)
        if mode == "brief":
            self._brief_calls[pair] = now
            self._brief_calls.move_to_end(pair)
            while len(self._brief_calls) > MAX_REMEMBERED:
                self._brief_calls.popitem(last=False)
            return
        earlier = self._brief_calls.pop(pair, None)
        if earlier is not None and now - earlier <= WINDOW_SECONDS:
            self.totals.full_after_brief[tool] += 1
            self.pending.full_after_brief[tool] += 1

    def merged_with(self, saved: Counts | None) -> Counts:
        """The file's counts plus what is pending: the new totals once they are written."""
        merged = Counts()
        if saved is not None:
            merged.add(saved)
        merged.add(self.pending)
        return merged

    def saved(self, totals: Counts) -> None:
        """The counts were written: `totals` is what the file holds, nothing is pending."""
        self.totals = totals
        self.pending = Counts()

    def snapshot(self, top: int = 30) -> dict[str, Any]:
        """What /stats reports about modes, sizes, cut results and full-after-brief."""
        totals = self.totals
        by_tool: dict[str, dict[str, int]] = {}
        for (tool, mode), count in totals.modes.items():
            by_tool.setdefault(tool, {})[mode] = count
        busiest = sorted(by_tool.items(), key=lambda item: -sum(item[1].values()))[:top]
        by_client: dict[str, dict[str, int]] = {}
        for (label, mode), count in totals.client_modes.items():
            by_client.setdefault(label, {})[mode] = count
        by_mode = {
            mode: {
                "results": sum(totals.buckets[(mode, label)] for label in BUCKET_NAMES),
                "tokens_est": totals.tokens.get(mode, 0),
                "size_ranges_tokens": {
                    label: totals.buckets[(mode, label)]
                    for label in BUCKET_NAMES
                    if totals.buckets.get((mode, label))
                },
            }
            for mode in MODES
            if any(totals.buckets.get((mode, label)) for label in BUCKET_NAMES)
        }
        return {
            "note": (
                "How results were read, by mode: brief and full are call_tool's detail "
                "argument (brief when omitted); direct is a tool called by its own name, "
                "which answers in full. Counts only, saved with the call counts."
            ),
            "by_mode": by_mode,
            "by_tool": {tool: modes for tool, modes in busiest},
            "by_client": {label: modes for label, modes in sorted(by_client.items())},
            "tokens_by_day": {
                day: dict(counts) for day, counts in sorted(totals.token_days.items())[-30:]
            },
            "cut_by_budget": dict(totals.trimmed.most_common()),
            "full_after_brief": {
                "window_seconds": WINDOW_SECONDS,
                "total": sum(totals.full_after_brief.values()),
                "by_tool": dict(totals.full_after_brief.most_common()),
                "calls_with_session": totals.sessions.get("calls", 0),
                "calls_from_a_session_seen_before": totals.sessions.get("repeats", 0),
            },
        }
