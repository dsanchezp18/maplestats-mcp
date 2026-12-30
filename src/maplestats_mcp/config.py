"""Environment-variable configuration for hosting.

Namespaced MAPLE_* (not MCP_*) so this server can run on the same host
as another MCP server without an env var collision.
"""

from __future__ import annotations

import logging
import os
import re
import tempfile
from pathlib import Path

logger = logging.getLogger("maplestats_mcp.config")

# Getters run on hot paths (the cache reads its byte cap on every store), so a
# bad value is reported once, not on every call.
_warned: set[tuple[str, str]] = set()


def _warn_unparsable(name: str, raw: str, default: float) -> None:
    if (name, raw) not in _warned:
        _warned.add((name, raw))
        logger.warning(
            "%s=%r is not a number; ignoring it and using the default %s.", name, raw, default
        )


def _env_int(name: str, default: int) -> int:
    """An integer environment variable; unset or empty gives the default, junk warns."""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        _warn_unparsable(name, raw, default)
        return default


def _env_float(name: str, default: float) -> float:
    """A numeric environment variable; unset or empty gives the default, junk warns."""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        _warn_unparsable(name, raw, default)
        return default


_SWITCH_ON = frozenset({"1", "true", "yes", "on"})
_SWITCH_OFF = frozenset({"0", "false", "no", "off"})


def _env_switch(name: str, default: bool) -> bool:
    """An on/off variable read strictly, for the settings that guard the server.

    Unset or empty gives the default. Anything that is not one of the documented
    spellings raises, naming the variable: the looser reading (on for 1/true/yes/on,
    off for everything else, or the reverse) turned `MAPLE_REQUIRE_AUTH=required` into
    an open server and `MAPLE_QUERY_SERIES=disabled` into a tool that runs SQL.
    """
    raw = os.environ.get(name, "").strip()
    value = raw.lower()
    if not value:
        return default
    if value in _SWITCH_ON:
        return True
    if value in _SWITCH_OFF:
        return False
    raise ValueError(
        f"{name}={raw!r} is not a recognized setting; "
        "use 1, true, yes or on, or 0, false, no or off."
    )


def get_host() -> str:
    return os.environ.get("MAPLE_HOST", "127.0.0.1")


def get_port() -> int:
    """The HTTP port. An unparsable value raises: falling back to 8000 would bind
    a port the operator did not ask for while health checks probe the one they set."""
    raw = os.environ.get("MAPLE_PORT", "").strip()
    if not raw:
        return 8000
    try:
        return int(raw)
    except ValueError:
        raise ValueError(
            f"MAPLE_PORT={raw!r} is not a port number; set it to an integer."
        ) from None


_serves_http = False


def mark_serving_http() -> None:
    """Record that this process serves HTTP (`uvicorn maplestats_mcp.asgi:app` sets no variable)."""
    global _serves_http
    _serves_http = True


def get_transport() -> str:
    # The ASGI app is HTTP by construction: once asgi.py has marked the process, no
    # variable can make it stdio. MAPLE_TRANSPORT=stdio left in the environment of a
    # `uvicorn maplestats_mcp.asgi:app` process used to be believed, which allowed local
    # exports for remote callers (with MAPLE_EXPORT_DIR set), turned wds_query_series on
    # and left the startup preload off.
    if _serves_http:
        return "http"
    # Local MCP clients launch the package as a stdio subprocess. Hosted
    # deployments set MAPLE_TRANSPORT=http explicitly in their service config.
    # Anything else raises: a misspelling such as "sdtio" must not start an HTTP
    # server while the MCP client waits on stdin.
    raw = os.environ.get("MAPLE_TRANSPORT", "stdio").strip().lower()
    if raw not in {"stdio", "http"}:
        raise ValueError(f"MAPLE_TRANSPORT={raw!r} is not supported; use 'stdio' or 'http'.")
    return raw


def get_export_dir() -> str | None:
    """MAPLE_EXPORT_DIR, or None when unset."""
    raw = os.environ.get("MAPLE_EXPORT_DIR", "").strip()
    return raw or None


def local_exports_enabled() -> bool:
    """Whether reproduce_workbook may write files: a stdio server with MAPLE_EXPORT_DIR set.

    Opt-in, so that by default every tool is read-only and idempotent and its
    MCP annotations say so. Before 2026-11 a stdio server saved to Downloads by
    default, which made call_tool (the route to every data tool) advertise itself
    as destructive and not read-only.
    """
    return get_transport() == "stdio" and get_export_dir() is not None


def get_auth_token() -> str | None:
    raw = os.environ.get("MAPLE_AUTH_TOKEN", "").strip()
    return raw or None


def get_openai_apps_challenge() -> str | None:
    """Token served at /.well-known/openai-apps-challenge (MAPLE_OPENAI_APPS_CHALLENGE).

    OpenAI's plugin portal checks that the submitter controls the MCP host by
    fetching this path and comparing the body with the token its dashboard
    shows. Unset or blank leaves the route answering 404.
    """
    raw = os.environ.get("MAPLE_OPENAI_APPS_CHALLENGE", "").strip()
    return raw or None


def get_google_connected_apps_token() -> str | None:
    """Token served at /.well-known/google-connected-apps in a JSON array.

    MAPLE_GOOGLE_CONNECTED_APPS_TOKEN holds the token downloaded from Google
    Connected Console. Unset or blank leaves the route answering 404.
    """
    raw = os.environ.get("MAPLE_GOOGLE_CONNECTED_APPS_TOKEN", "").strip()
    return raw or None


def get_usage_stats_enabled() -> bool:
    """Whether tool calls are counted (names and outcomes only) and /stats is served."""
    raw = os.environ.get("MAPLE_USAGE_STATS", "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def get_internal_token() -> str | None:
    """Secret that marks the maintainer's own calls in the usage counts (MAPLE_INTERNAL_TOKEN).

    A client that sends it in an `X-Maple-Internal` header is counted under the
    label `internal`, so /stats can be read without it. The token is compared and
    never stored or logged. Unset or blank labels nothing internal.
    """
    raw = os.environ.get("MAPLE_INTERNAL_TOKEN", "").strip()
    return raw or None


def get_usage_stats_file() -> Path | None:
    """JSON file the /stats counts are kept in across restarts (MAPLE_USAGE_STATS_FILE).

    Unset keeps them in memory only. A hosted deployment points it at a
    persistent volume (the Azure app's file share at /data).
    """
    raw = os.environ.get("MAPLE_USAGE_STATS_FILE", "").strip()
    return Path(raw) if raw else None


def get_goatcounter_url() -> str | None:
    """GoatCounter site that receives the tool-call counts (MAPLE_GOATCOUNTER_URL).

    Off unless both this and MAPLE_GOATCOUNTER_TOKEN are set. Only https is
    accepted, since the token travels in a header.
    """
    raw = os.environ.get("MAPLE_GOATCOUNTER_URL", "").strip().rstrip("/")
    return raw if raw.startswith("https://") else None


def get_goatcounter_token() -> str | None:
    raw = os.environ.get("MAPLE_GOATCOUNTER_TOKEN", "").strip()
    return raw or None


def get_commit() -> str | None:
    """The commit this server was built from, for /health; None when run from a checkout.

    The image carries MAPLE_COMMIT (Dockerfile). Render builds the image itself and names
    the commit at run time in RENDER_GIT_COMMIT.
    """
    for name in ("MAPLE_COMMIT", "RENDER_GIT_COMMIT"):
        commit = os.environ.get(name, "").strip()
        if commit:
            return commit
    return None


def get_instance_name() -> str:
    """Label for this deployment in the forwarded counts ("azure", "render")."""
    raw = os.environ.get("MAPLE_INSTANCE_NAME", "").strip().lower()
    return re.sub(r"[^a-z0-9-]", "", raw)[:32] or "server"


def get_require_auth() -> bool:
    """Whether the server refuses to start without MAPLE_AUTH_TOKEN (MAPLE_REQUIRE_AUTH, default off).

    Read strictly: an unrecognized value stops the server instead of starting it open.
    """
    return _env_switch("MAPLE_REQUIRE_AUTH", False)


def get_max_concurrent_requests() -> int:
    value = _env_int("MAPLE_MAX_CONCURRENT_REQUESTS", 12)
    return min(256, max(1, value))


def get_admin_concurrent_requests() -> int:
    """Slots kept for the maintainer's calls (MAPLE_ADMIN_CONCURRENT_REQUESTS, default 4).

    Only used when MAPLE_INTERNAL_TOKEN is set: calls carrying it skip the rate limits
    and take these slots instead of the public ones (shared/security.py).
    """
    value = _env_int("MAPLE_ADMIN_CONCURRENT_REQUESTS", 4)
    return min(64, max(1, value))


def get_max_requests_per_client() -> int:
    """Requests one client may hold in flight; 0 (the default) means no cap
    beyond MAPLE_MAX_CONCURRENT_REQUESTS. Off by default because Claude's
    connectors and the chat demo reach a public instance from shared
    addresses, where one bucket can be many people."""
    value = _env_int("MAPLE_MAX_REQUESTS_PER_CLIENT", 0)
    return min(256, max(0, value))


def get_rate_limit_requests() -> int:
    """Requests one client may make per window (MAPLE_RATE_LIMIT_REQUESTS, default 120).

    Exactly 0 means no limit (shared/security.py), the documented way to turn it off.
    A negative or non-numeric value raises rather than being read as 0 or the default,
    since a typo must not switch the limit off.
    """
    raw = os.environ.get("MAPLE_RATE_LIMIT_REQUESTS", "").strip()
    if not raw:
        return 120
    message = (
        f"MAPLE_RATE_LIMIT_REQUESTS={raw!r} is not a request count; "
        "set a whole number from 0 (no limit) to 10000."
    )
    try:
        value = int(raw)
    except ValueError:
        raise ValueError(message) from None
    if value < 0:
        raise ValueError(message)
    return min(10_000, value)


def get_rate_limit_window_seconds() -> float:
    value = _env_float("MAPLE_RATE_LIMIT_WINDOW_SECONDS", 60.0)
    return min(3600.0, max(1.0, value))


def get_cache_max_entries() -> int:
    """Max entries per TTL bucket in shared/cache.py's process-local cache.

    Some cache keys encode an unbounded combination of caller input
    (e.g. WDS's getDataFromVectorsAndLatestNPeriods keys off the full
    list of vector IDs in one request) rather than a small, self-limiting
    resource id — without a cap, a long-running hosted instance's cache
    grows with usage diversity, not with time.
    """
    value = _env_int("MAPLE_CACHE_MAX_ENTRIES", 2000)
    return max(1, value)


def get_cache_max_bytes() -> int:
    """Cap on the estimated memory of shared/cache.py's entries, all buckets together.

    MAPLE_CACHE_MAX_MB, default 128: a quarter of a 512 MB free hosting
    instance, leaving room for the interpreter, parsing and file downloads.
    """
    value = _env_float("MAPLE_CACHE_MAX_MB", 128.0)
    return int(max(1.0, value) * 1024**2)


def get_last_good_max_bytes() -> int:
    """Cap on the "last good copy" store of shared/cache.py (MAPLE_LAST_GOOD_MB, default 32).

    It keeps each cached result past its TTL, so a refresh a publisher answers
    with its bot check can serve the last copy, labelled with its date. 0 turns it off.
    """
    value = _env_float("MAPLE_LAST_GOOD_MB", 32.0)
    return int(max(0.0, value) * 1024**2)


def get_tool_timeout_seconds() -> float:
    """Longest a single tool call may run before it fails with a clear error.

    Retries in shared/http.py can stack three 60-second attempts; a call
    that never answers leaves some MCP clients waiting on a dead request
    and eventually dropping the connection.
    """
    value = _env_float("MAPLE_TOOL_TIMEOUT_SECONDS", 120.0)
    return min(1800.0, max(5.0, value))


def get_breaker_enabled() -> bool:
    """Whether shared/breaker.py stops calling an upstream host after repeated failures.

    MAPLE_BREAKER=0 turns it off: every request is sent, however often its
    host failed just before.
    """
    raw = os.environ.get("MAPLE_BREAKER", "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def get_statcan_fallback_enabled() -> bool:
    """Whether a blocked StatCan WDS tool answers from another official source.

    MAPLE_STATCAN_FALLBACK=0 (or off, false, no) turns it off: a WDS tool whose host
    (www150.statcan.gc.ca) is paused or challenged fails with its own error, as
    before. On by default: the substitute is always labelled (see shared/substitution.py).
    """
    raw = os.environ.get("MAPLE_STATCAN_FALLBACK", "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def get_breaker_failures() -> int:
    """Failures in a row, within the window, that open a host's breaker (MAPLE_BREAKER_FAILURES)."""
    value = _env_int("MAPLE_BREAKER_FAILURES", 5)
    return min(100, max(1, value))


def get_breaker_window_seconds() -> float:
    """How recent those failures must be (MAPLE_BREAKER_WINDOW_SECONDS, default 300).

    A call to a host that times out takes about 95 s (three 30 s attempts and
    their backoff) and counts once, so a shorter window would rarely see five
    of them from one caller.
    """
    value = _env_float("MAPLE_BREAKER_WINDOW_SECONDS", 300.0)
    return min(3600.0, max(1.0, value))


def get_breaker_cooldown_seconds() -> float:
    """How long an open breaker refuses requests before one probe is let through.

    MAPLE_BREAKER_COOLDOWN_SECONDS, default 60: long enough to spare callers
    the full timeout while a host is down, short enough that a host which
    comes back is used again within a minute.
    """
    value = _env_float("MAPLE_BREAKER_COOLDOWN_SECONDS", 60.0)
    return min(3600.0, max(1.0, value))


def get_parse_workers() -> int:
    """Threads in shared/executor.py's file-parsing pool.

    Kept small: parsing is CPU-bound and the free hosting tier has a
    fraction of one CPU, so more threads only add memory.
    """
    value = _env_int("MAPLE_PARSE_WORKERS", 4)
    return min(32, max(1, value))


def get_parse_timeout_seconds() -> float:
    """Wall-clock budget for one file parse, including the wait for a worker."""
    value = _env_float("MAPLE_PARSE_TIMEOUT_SECONDS", 60.0)
    return min(1800.0, max(1.0, value))


def get_pumf_cache_dir() -> Path:
    """Where PUMF data files are downloaded and extracted for tabulation.

    Defaults to the system temp folder. A hosted deployment should point it
    at a persistent volume, or every restart re-downloads the files (the
    Census 2021 individuals ZIP alone is 182 MB).
    """
    raw = os.environ.get("MAPLE_PUMF_CACHE_DIR", "").strip()
    return Path(raw) if raw else Path(tempfile.gettempdir()) / "maplestats-mcp" / "pumf"


def get_pumf_tabulate_enabled() -> bool:
    """Whether statcan_pumf_tabulate is offered.

    A small hosted instance sets MAPLE_PUMF_TABULATE=0 (the Render backup does): the
    tool downloads whole PUMF ZIPs (30 to 534 MB) into a disk that free hosts lose on
    every restart. Search, ZIP listings and codebooks need no disk and stay on. Read
    strictly: an unrecognized value stops the server instead of leaving the tool on.
    """
    return _env_switch("MAPLE_PUMF_TABULATE", True)


def get_statcan_reference_enabled() -> bool:
    """Whether the statcan_reference_ tools are offered (MAPLE_STATCAN_REFERENCE, off).

    Retired on 2026-12-30: StatCan's Cloudflare check blocks its catalogue and
    publication pages (HTML and PDF) for every automated client, from an ordinary
    machine as much as from the hosted server, so all five tools always failed. The code
    stays; set the variable to 1 (or make this default on) once the pages answer again.
    """
    return _env_switch("MAPLE_STATCAN_REFERENCE", False)


def get_query_series_enabled() -> bool:
    """Whether wds_query_series is offered.

    DuckDB's memory limit does not cover scalar functions that build large lists or
    strings, so one query (`SELECT len(range(1000000000))`) could exhaust a small
    instance's memory, and the time limit does not interrupt a single long operator.
    Each query now runs in its own process whose address space is capped
    (MAPLE_QUERY_MEMORY_MB, shared/duck_sandbox.py). The Render backup (512 MB) still
    sets MAPLE_QUERY_SERIES=0 (render.yaml); the Azure endpoint (2 GiB) sets it to 1
    (docker.yml). Local installs keep it on. Read strictly: an unrecognized value stops
    the server instead of leaving the tool on.
    """
    # Off by default when serving HTTP, so a hosted server is safe even if its
    # service settings never pick up MAPLE_QUERY_SERIES; on for local (stdio) use.
    return _env_switch("MAPLE_QUERY_SERIES", get_transport() != "http")


def get_gis_enabled() -> bool:
    """Whether the 13 pure geospatial tools are offered (MAPLE_GIS, on by default).

    `0`, `false`, `no` or `off` runs a statistics-only profile from the same install: the
    tools whose product is geometry, a layer, a grid or a geocoding result (listed in
    `gis_profile.PURE_GIS_TOOLS`) leave search, planning and listing. The tools that serve
    rows or figures from a GIS endpoint (ArcGIS Hub, ECCC observations, the Alberta and
    CWFIS fire-point tools) stay either way. Nothing is hidden unless this is set.
    """
    raw = os.environ.get("MAPLE_GIS", "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def get_preload_enabled() -> bool:
    """Whether the server imports every module and builds the search index at startup.

    On by default when serving HTTP: the hosted server otherwise imported a module
    on the event loop during its first call, which held every other request (the
    first StatCan call after a start took 12.7 s against 0.09 s after, measured
    2026-11-09). Preloading runs before the port opens, so the platform's probes
    keep traffic away until it is done. Off by default on stdio, where a desktop
    client waits for the server to start.
    """
    default = "1" if get_transport() == "http" else "0"
    raw = os.environ.get("MAPLE_PRELOAD", default).strip().lower()
    return raw not in {"0", "false", "no", "off"}


def get_pumf_max_concurrent() -> int:
    """Microdata tabulations that may run at once (MAPLE_PUMF_MAX_CONCURRENT, default 2).

    One adds about 400 MB (Census 2021 individuals, 16 replicate weights, measured
    2026-11-07), so two fit beside the server in the hosted 2 GiB. The others wait for
    a free thread inside their tool timeout.
    """
    value = _env_int("MAPLE_PUMF_MAX_CONCURRENT", 2)
    return min(16, max(1, value))


def get_pumf_cache_max_bytes() -> int:
    """Cap on the PUMF cache; the least recently used files are removed past it."""
    value = _env_float("MAPLE_PUMF_CACHE_MAX_GB", 5.0)
    return int(max(0.5, value) * 1024**3)


def get_delta_max_scan_bytes() -> int:
    """Compressed bytes one statcan_delta_read_table call may stream.

    Measured 2026-10-03 from a home connection: about 2.5 MB/s per range
    request and 5 to 7 MB/s with two or three in flight, so 400 MB fits the
    scan's time ceiling. A host with a faster link can raise it.
    """
    value = _env_float("MAPLE_DELTA_MAX_SCAN_MB", 400.0)
    return int(min(4096.0, max(1.0, value)) * 1024 * 1024)


def get_delta_max_scan_seconds() -> float:
    """Seconds one Delta scan may run, kept 30 s under the tool timeout."""
    value = _env_float("MAPLE_DELTA_MAX_SCAN_SECONDS", 75.0)
    # Never above the tool timeout minus 30 s, even when that leaves less than
    # the 5 s floor (a tool timeout set near its own minimum).
    return min(max(5.0, value), max(1.0, get_tool_timeout_seconds() - 30.0))


def get_arcgis_linked_file_max_bytes() -> int:
    """Cap for an ArcGIS Hub Document Link (MAPLE_ARCGIS_LINKED_FILE_MAX_MIB, default 32)."""
    value = _env_int("MAPLE_ARCGIS_LINKED_FILE_MAX_MIB", 32)
    return min(64, max(1, value)) * 1024 * 1024


def get_arcgis_file_cache_dir() -> Path:
    """Where large ArcGIS Hub CSV tables are kept as Parquet (MAPLE_ARCGIS_FILE_CACHE_DIR).

    Ottawa's 311 files (about 60 MB of CSV) are parsed once and stored here so
    that each page is a DuckDB query, not a fresh parse. A hosted deployment
    should point this at a persistent volume.
    """
    raw = os.environ.get("MAPLE_ARCGIS_FILE_CACHE_DIR", "").strip()
    return Path(raw) if raw else Path(tempfile.gettempdir()) / "maplestats-mcp" / "arcgis_files"


def get_arcgis_file_cache_max_bytes() -> int:
    """Cap on that cache (MAPLE_ARCGIS_FILE_CACHE_MAX_MB, default 500); least recently used first."""
    value = _env_float("MAPLE_ARCGIS_FILE_CACHE_MAX_MB", 500.0)
    return int(max(50.0, value) * 1024**2)


def get_delta_index_dir() -> Path | None:
    """Where Delta File scan indexes (resume points) are saved; None keeps them in memory.

    Defaults to the system temp folder; "off" disables the disk copy.
    """
    raw = os.environ.get("MAPLE_DELTA_INDEX_DIR", "").strip()
    if raw.lower() in {"0", "off", "false", "no"}:
        return None
    return Path(raw) if raw else Path(tempfile.gettempdir()) / "maplestats-mcp" / "delta"


def get_duckdb_memory_limit() -> str | None:
    """DuckDB's memory limit for queries over downloaded files, e.g. "256MB"; None sets none.

    Beyond the limit DuckDB spills to the temporary folder instead of growing: a
    small hosted instance sets it, a laptop leaves it unset.
    """
    raw = os.environ.get("MAPLE_DUCKDB_MEMORY_LIMIT", "").strip()
    return raw or None


def get_duckdb_temp_dir() -> Path:
    """The folder under which DuckDB spills past its memory limit.

    DuckDB's default is `.tmp` in the working directory, which in the Docker
    image is /app, owned by root, so spills failed there. Each connection gets
    its own subfolder (shared/duck.py).
    """
    raw = os.environ.get("MAPLE_DUCKDB_TEMP_DIR", "").strip()
    return Path(raw) if raw else Path(tempfile.gettempdir()) / "maplestats-duckdb"


def get_duckdb_temp_max_bytes() -> int:
    """Disk one DuckDB connection may spill to (MAPLE_DUCKDB_TEMP_MAX_GB, default 1)."""
    value = _env_float("MAPLE_DUCKDB_TEMP_MAX_GB", 1.0)
    return int(min(1024.0, max(0.1, value)) * 1024**3)


def get_query_memory_mb() -> int:
    """Memory one wds_query_series query may use, in MB (MAPLE_QUERY_MEMORY_MB, default 256).

    The query runs in its own process whose address space is capped at its size
    after loading `obs` plus this (Linux); DuckDB's memory_limit there is half of it.
    """
    value = _env_int("MAPLE_QUERY_MEMORY_MB", 256)
    return min(8192, max(64, value))


def get_query_max_concurrent() -> int:
    """wds_query_series processes that may run at once (MAPLE_QUERY_MAX_CONCURRENT, default 2).

    Each may use MAPLE_QUERY_MEMORY_MB on top of about 70 MB of its own; the
    others wait for a free one inside their tool timeout.
    """
    value = _env_int("MAPLE_QUERY_MAX_CONCURRENT", 2)
    return min(64, max(1, value))


def get_ocr_enabled() -> bool:
    """Whether pages of a scanned PDF may be read by OCR (MAPLE_OCR, default off).

    Off unless set to 1, true, yes or on: reading a page starts the system's tesseract
    program and uses about 125 MB for a second or two, so each deployment chooses
    (the Azure server turns it on, the 512 MB Render backup leaves it off). It also needs
    the `ocr` extra (pypdfium2) and the tesseract program; shared/ocr.status() says
    which is missing.
    """
    raw = os.environ.get("MAPLE_OCR", "0").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def get_ocr_memory_mb() -> int:
    """Address space the tesseract child may use, in MB (MAPLE_OCR_MEMORY_MB, default 1024).

    Enforced on Linux only (RLIMIT_AS, set by a launcher that then runs tesseract); 0 or
    less turns the cap off, and anything else is held to 256 to 8192.
    """
    value = _env_int("MAPLE_OCR_MEMORY_MB", 1024)
    return 0 if value <= 0 else min(8192, max(256, value))


def get_ip_horizons_cache_dir() -> Path:
    """Where CIPO IP Horizons patent tables are kept as Parquet for queries.

    Files are fetched only when a patent lookup or search needs them. A
    hosted deployment should point this at a persistent volume, or every
    restart downloads them again (the patent IPC table alone is 740 MB).
    """
    raw = os.environ.get("MAPLE_IP_HORIZONS_CACHE_DIR", "").strip()
    return Path(raw) if raw else Path(tempfile.gettempdir()) / "maplestats-mcp" / "ip_horizons"


def get_ip_horizons_cache_max_bytes() -> int:
    """Cap on the IP Horizons cache; the least recently used files are removed past it."""
    value = _env_float("MAPLE_IP_HORIZONS_CACHE_MAX_GB", 3.0)
    return int(max(0.5, value) * 1024**3)


def get_lode_cache_dir() -> Path:
    """Where StatCan open-database (LODE) archives are unpacked.

    A hosted deployment should point it at a persistent volume, or every
    restart downloads them again.
    """
    raw = os.environ.get("MAPLE_LODE_CACHE_DIR", "").strip()
    return Path(raw) if raw else Path(tempfile.gettempdir()) / "maplestats-mcp" / "lode"


def get_lode_cache_max_bytes() -> int:
    """Cap on the LODE cache (MAPLE_LODE_CACHE_MAX_GB, default 3); least recently used files go first."""
    value = _env_float("MAPLE_LODE_CACHE_MAX_GB", 3.0)
    return int(max(0.5, value) * 1024**3)


def get_cbsa_tariff_cache_dir() -> Path:
    """Where Customs Tariff editions are kept as Parquet (a few MB each).

    Each edition is read from CBSA's Access file once; a hosted deployment
    should point this at a persistent volume, or every restart reads them
    again (about 6 s and 70 MB of memory per edition).
    """
    raw = os.environ.get("MAPLE_CBSA_TARIFF_CACHE_DIR", "").strip()
    return Path(raw) if raw else Path(tempfile.gettempdir()) / "maplestats-mcp" / "cbsa_tariff"


def get_on_fir_cache_dir() -> Path:
    """Where Ontario Financial Information Return years are kept as Parquet.

    Each year is about 10 MB to download and 3 MB as Parquet. A hosted
    deployment should point this at a persistent volume, or every restart
    downloads them again.
    """
    raw = os.environ.get("MAPLE_ON_FIR_CACHE_DIR", "").strip()
    return Path(raw) if raw else Path(tempfile.gettempdir()) / "maplestats-mcp" / "on_fir"


def get_on_fir_cache_max_bytes() -> int:
    """Cap on the FIR cache (MAPLE_ON_FIR_CACHE_MAX_MB, default 500); least recently used years go first."""
    value = _env_float("MAPLE_ON_FIR_CACHE_MAX_MB", 500.0)
    return int(max(50.0, value) * 1024**2)


def get_tc_cadors_cache_dir() -> Path:
    """Where Transport Canada's CADORS files are kept as Parquet (about 21 MB a build).

    The five files are downloaded once a day when Transport Canada rewrites them. A hosted
    deployment should point this at a persistent volume, or every restart downloads about
    270 MB again.
    """
    raw = os.environ.get("MAPLE_TC_CADORS_CACHE_DIR", "").strip()
    return Path(raw) if raw else Path(tempfile.gettempdir()) / "maplestats-mcp" / "tc_cadors"


def get_elections_cache_dir() -> Path | None:
    """Where the candidate file is kept between runs (MAPLE_ELECTIONS_CACHE_DIR; "off": nowhere)."""
    raw = os.environ.get("MAPLE_ELECTIONS_CACHE_DIR", "").strip()
    if raw.lower() in {"0", "off", "false", "no"}:
        return None
    return Path(raw) if raw else Path(tempfile.gettempdir()) / "maplestats-mcp" / "elections"


def get_research_awards_cache_dir() -> Path:
    """Where the NSERC, SSHRC and CIHR award files are kept while and after they are read.

    The largest NSERC year is about 57 MB and takes two calls to read; the folder is capped
    at 512 MB. A hosted deployment should point this at a persistent volume.
    """
    raw = os.environ.get("MAPLE_RESEARCH_AWARDS_CACHE_DIR", "").strip()
    return Path(raw) if raw else Path(tempfile.gettempdir()) / "maplestats-mcp" / "research_awards"


def get_census_cache_dir() -> Path | None:
    """Where the census profile's values are kept between restarts (one small file).

    Defaults to the system temp folder; "off" keeps them in memory only. A hosted
    deployment points it at a persistent volume (/data/census on the Azure share), or
    every restart starts the store empty and the 35 s census calls come back. The size
    is fixed in the module (statcan/census_profile/constants.py: 8 MB), not a setting.
    """
    raw = os.environ.get("MAPLE_CENSUS_CACHE_DIR", "").strip()
    if raw.lower() in {"0", "off", "false", "no"}:
        return None
    return Path(raw) if raw else Path(tempfile.gettempdir()) / "maplestats-mcp" / "census_profile"


def get_lode_max_download_bytes(default_mb: float) -> int:
    """Largest LODE archive one call may download (MAPLE_LODE_MAX_DOWNLOAD_MB; 0 turns downloads off)."""
    value = _env_float("MAPLE_LODE_MAX_DOWNLOAD_MB", float(default_mb))
    return int(max(0.0, value) * 1_000_000)


DEFAULT_ALLOWED_ORIGINS = (
    "https://maplestats.danielstats.io",
    "http://localhost:*",
    "https://localhost:*",
    "http://127.0.0.1:*",
    "https://127.0.0.1:*",
    "http://[::1]:*",
    "https://[::1]:*",
)


def get_allowed_origins() -> tuple[str, ...]:
    """Browser origins allowed to call /mcp (CORS and Origin validation).

    MAPLE_ALLOWED_ORIGINS is a comma-separated list that replaces the
    defaults: the project website plus localhost on any port. Entries may
    use a port wildcard (`http://localhost:*`), a subdomain wildcard
    (`https://*.office.com`, needed for an Office add-in task pane), or
    `*` for any origin. Requests that send no Origin header (desktop
    clients, scripts) are allowed whatever this says.
    """
    raw = os.environ.get("MAPLE_ALLOWED_ORIGINS", "").strip()
    if not raw:
        return DEFAULT_ALLOWED_ORIGINS
    return tuple(entry.strip() for entry in raw.split(",") if entry.strip())


def get_trust_proxy_headers() -> bool:
    raw = os.environ.get("MAPLE_TRUST_PROXY_HEADERS", "0").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def get_client_ip_header() -> str | None:
    """Header the outermost proxy sets to the client's own address, e.g. "CF-Connecting-IP".

    Used for the per-client rate limit when MAPLE_TRUST_PROXY_HEADERS is on. Set it only
    when every request passes through that proxy; unset by default.
    """
    raw = os.environ.get("MAPLE_CLIENT_IP_HEADER", "").strip()
    if not raw:
        return None
    if not re.fullmatch(r"[A-Za-z0-9-]+", raw):
        raise ValueError(f"MAPLE_CLIENT_IP_HEADER={raw!r} is not a header name.")
    return raw


def get_trusted_proxy_hops() -> int:
    """How many trusted reverse proxies append to X-Forwarded-For (MAPLE_TRUSTED_PROXY_HOPS, default 1)."""
    value = _env_int("MAPLE_TRUSTED_PROXY_HOPS", 1)
    return min(10, max(1, value))


def get_ssl_certfile() -> str | None:
    raw = os.environ.get("MAPLE_SSL_CERTFILE", "").strip()
    return raw or None


def get_ssl_keyfile() -> str | None:
    raw = os.environ.get("MAPLE_SSL_KEYFILE", "").strip()
    return raw or None
