"""A stand-in for the Azure host of the CADORS files, for the tests of tc_cadors.

Serves the five fixture files (rows cut from the live files of 2026-11-28) the way the
host does, checked live 2026-11-29: HEAD with Content-Length, ETag and Last-Modified;
`Range: bytes=N-` answered 206 with a Content-Range; `If-Match` with the file's ETag
answered 206 and with any other value 412. The body is streamed in small pieces so that
two overlapping downloads show up in `max_active`.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import httpx

from maplestats_mcp.modules.tc_cadors import constants

FIXTURES = Path(__file__).parent / "fixtures"
FILES = {
    constants.OCCURRENCE.url: "occurrence.csv",
    constants.AIRCRAFT.url: "aircraft.csv",
    constants.AIRCRAFT_EVENT.url: "aircraft_event.csv",
    constants.OCCURRENCE_EVENT.url: "occurrence_event.csv",
    constants.CATEGORY.url: "category.csv",
}
KEYS = {file.url: file.key for file in constants.ALL_FILES}
DAY_ONE = "Sat, 28 Nov 2026 12:54:52 GMT"
DAY_TWO = "Sun, 29 Nov 2026 12:54:45 GMT"


def occurrence_row(
    number: str, day: str = "", clock: str = "", province: str = "", province_fr: str = ""
) -> bytes:
    """An occurrence record with nothing else filled in, as the file writes one."""
    fields = [number, "Incident", "Incident", day, clock, "", "0E-18", "0E-18", *[""] * 15]
    fields[11], fields[12] = province, province_fr
    return (",".join(fields) + "\n").encode()


class _Body(httpx.AsyncByteStream):
    def __init__(self, host: Host, url: str, data: bytes, drop_after: int | None) -> None:
        self.host, self.url, self.data, self.drop_after = host, url, data, drop_after

    async def __aiter__(self) -> AsyncIterator[bytes]:
        host = self.host
        host.active += 1
        host.max_active = max(host.max_active, host.active)
        try:
            sent = 0
            for start in range(0, len(self.data), 500):
                piece = self.data[start : start + 500]
                if self.drop_after is not None and sent + len(piece) > self.drop_after:
                    yield piece[: self.drop_after - sent]
                    raise httpx.ReadError("connection dropped")
                sent += len(piece)
                host.on_bytes(self.url, sent)
                yield piece
                await asyncio.sleep(host.piece_delay)
        finally:
            host.active -= 1

    async def aclose(self) -> None:
        return None


class Host:
    """The five files with HEAD, byte ranges, If-Match and what a test needs to see."""

    def __init__(self) -> None:
        self.bodies = {url: (FIXTURES / name).read_bytes() for url, name in FILES.items()}
        self.etags = dict.fromkeys(self.bodies, '"0x1"')
        self.modified = dict.fromkeys(self.bodies, DAY_ONE)
        # (method, file key, Range header, If-Match header, status), in arrival order.
        self.log: list[tuple[str, str, str | None, str | None, int]] = []
        self.active = 0
        self.max_active = 0
        self.generation = 1
        # True: every request fails to connect, as when the host is down.
        self.down = False
        # True: a ranged request is answered 200 with the whole file, as a server that
        # does not support ranges would.
        self.ignore_range = False
        # Added to the first byte a 206 states in its Content-Range (a host that answers a
        # range other than the one asked for).
        self.range_shift = 0
        # Seconds between the pieces of a body (0 only yields to other tasks).
        self.piece_delay = 0.0
        # Bytes a GET sends beyond the size its HEAD declared.
        self.extra_bytes = 0
        # url -> bytes after which the next ranged answer drops the connection (once).
        self.drop_after: dict[str, int] = {}
        self.on_bytes: Callable[[str, int], None] = lambda url, sent: None
        self.on_request: Callable[[str, str], None] = lambda method, url: None

    def roll_over(self, body_edits: dict[str, bytes] | None = None) -> None:
        """The daily rebuild: every file gets a new ETag and a Last-Modified a day later."""
        self.generation += 1
        for url, key in KEYS.items():
            self.etags[url] = f'"0x{self.generation}-{key}"'
            self.modified[url] = DAY_TWO
        self.bodies.update(body_edits or {})

    def requests(self, method: str = "GET") -> list[tuple[str, str | None]]:
        return [(key, rng) for m, key, rng, _, _ in self.log if m == method]

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        key = KEYS[url]
        self.on_request(request.method, url)
        body = self.bodies[url]
        if self.down:
            raise httpx.ConnectError("host is down", request=request)
        headers = {
            "etag": self.etags[url],
            "last-modified": self.modified[url],
            "accept-ranges": "bytes",
        }
        if request.method == "HEAD":
            self.log.append(("HEAD", key, None, None, 200))
            return httpx.Response(200, headers={**headers, "content-length": str(len(body))})
        wanted = request.headers.get("range")
        match = re.fullmatch(r"bytes=(\d+)-(\d*)", wanted or "")
        match_etag = request.headers.get("if-match")
        if match_etag is not None and match_etag != self.etags[url]:
            self.log.append(("GET", key, wanted, match_etag, 412))
            return httpx.Response(412, text="ConditionNotMet")
        sent = body + b"x" * self.extra_bytes
        start = 0 if self.ignore_range or not match else int(match.group(1))
        end = int(match.group(2)) if match and match.group(2) else len(sent) - 1
        part = sent[start : end + 1]
        status = 200 if self.ignore_range else 206
        self.log.append(("GET", key, wanted, match_etag, status))
        headers["content-length"] = str(len(part))
        if status == 206:
            first = start + self.range_shift
            headers["content-range"] = f"bytes {first}-{first + len(part) - 1}/{len(body)}"
        return httpx.Response(
            status,
            headers=headers,
            stream=_Body(self, url, part, self.drop_after.pop(url, None)),
        )
