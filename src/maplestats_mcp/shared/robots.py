"""Whether a host's robots.txt lets this server fetch one URL (RFC 9309).

For a link a caller hands in, which no module's review of the source covered.
urllib.robotparser ignores `*` and `$` in a rule, so the matching is done here.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

import httpx

from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.errors import TooLarge, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.http import get_raw

AGENT = "maplestats-mcp"


def allows(text: str, path: str) -> bool:
    """The longest rule that matches `path`, in the group naming AGENT or else `*`."""
    groups: dict[str, list[tuple[bool, str]]] = {}
    names: list[str] = []
    in_rules = False
    for line in text.splitlines():
        key, sep, value = line.split("#")[0].strip().partition(":")
        key, value = key.strip().lower(), value.strip()
        if not sep:
            continue
        if key == "user-agent":
            if in_rules:
                names, in_rules = [], False
            names.append(value.lower())
            groups.setdefault(value.lower(), [])
        elif key in ("allow", "disallow"):
            in_rules = True
            if value:
                for name in names:
                    groups[name].append((key == "allow", value))
    rules = groups.get(AGENT, groups.get("*", []))
    best = (0, True)
    for allow, rule in rules:
        pattern = re.escape(rule).replace(r"\*", ".*")
        if pattern.endswith(r"\$"):
            pattern = pattern[:-2] + "$"
        if re.match(pattern, path):
            best = max(best, (len(rule), allow))
    return best[1]


async def may_fetch(url: str) -> bool:
    """False when robots.txt disallows `url`, or cannot be read (a 5xx or a bot check)."""
    parts = urlsplit(url)
    address = f"{parts.scheme}://{parts.netloc}/robots.txt"

    async def fetch() -> str | None:
        try:
            response = await get_raw(address, max_bytes=512 * 1024)
        except httpx.HTTPStatusError as exc:
            # No robots.txt (any 4xx) means no rule.
            return "" if exc.response.status_code < 500 else None
        except (httpx.HTTPError, TooLarge, UpstreamError, UpstreamUnavailable):
            return None
        return response.text

    text, _ = await cached_fetch(f"robots:{address}", 24 * 3600, fetch)
    path = parts.path + (f"?{parts.query}" if parts.query else "")
    return text is not None and allows(text, path or "/")
