"""Modules retired because their publisher closed the source.

A retired module is not registered, listed, catalogued, planned or counted. Its code,
tests and smoke steps stay, so deleting its entry here (and rebuilding
tool_catalogue.json) re-enables it.
"""

from __future__ import annotations

# Module folder (also its tools' name prefix) -> the date and why.
RETIRED_MODULES: dict[str, str] = {
    "cwfis": (
        "Retired 2026-12-30: Natural Resources Canada closed the Canadian Wildland Fire "
        "Information System's site as a cyber safety measure (HTTP 403 and 502)."
    ),
}


def is_retired(tool: str) -> bool:
    return tool.startswith(tuple(f"{module}_" for module in RETIRED_MODULES))
