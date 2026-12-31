"""Typed exceptions every module raises instead of returning a fake-success dict.

Raised from a tool (directly, or with a bilingual message through
envelope.raise_error), each becomes an MCP `isError: true` result whose
text is the exception message; the class tells the reader whether to fix
the arguments, try another query, or retry later. A bare ValueError (including json.JSONDecodeError and
pydantic.ValidationError, which subclass it) is treated as UpstreamError,
not InvalidInput — the caller's input was fine, the upstream response was
not shaped as documented.
"""

from __future__ import annotations


class InvalidInput(ValueError):
    """The caller supplied an argument this tool cannot act on."""


class NotFound(ValueError):
    """The upstream source has no record matching the request."""


class UpstreamError(ValueError):
    """The upstream API responded, but not in the documented shape."""


class UpstreamUnavailable(ValueError):
    """The upstream API is temporarily unreachable (network/5xx/timeout)."""


class TooLarge(UpstreamError):
    """A file or response is over the reader's byte cap (declared, or found while reading).

    Defined here so shared/http.py (`get_raw(max_bytes=...)`) and shared/file_download.py
    raise the same class; `file_download.TooLarge` is this class.
    """


class CloudflareChallenge(UpstreamUnavailable):
    """The host answered with a Cloudflare bot challenge, which only a browser can pass.

    A kind of UpstreamUnavailable (so callers handling that keep working);
    modules catch this one to add where else the same data can be had.
    MapleStats never tries to defeat the challenge. `host` is the host that
    challenged, when the raiser knows it (shared/http.py does).
    """

    host: str = ""


class PublisherBlock(UpstreamUnavailable):
    """The publisher's own front end refuses this server's requests.

    Not a Cloudflare challenge, but the same kind of thing: an outage from here, which
    MapleStats never tries to get around. `host` is the host that refused.
    """

    host: str = ""


class ModuleUnavailable(RuntimeError):
    """A tool's module failed to import on this server: a fault of the deployment.

    Not a ValueError, so the caller is not told to fix the arguments.
    """


class DataLocked(ValueError):
    """StatCan's WDS returns HTTP 409 during its 12am-8:30am ET update window.

    This is not a transient failure worth retrying — it is a documented,
    scheduled maintenance signal. Callers should be told when data will be
    available again, not shown a generic upstream error.
    """
