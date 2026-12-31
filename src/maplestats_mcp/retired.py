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

# What to use instead, in English and French: said to a caller that still asks.
_CWFIS_EN = (
    "for Alberta fires use ab_wildfire_get_fires or ab_wildfire_get_fire_danger, for "
    "British Columbia bcgw_get_active_wildfires, for past seasons by province "
    "nfd_list_tables. No tool gives the national situation."
)
_CWFIS_FR = (
    "pour les feux en Alberta, ab_wildfire_get_fires ou ab_wildfire_get_fire_danger ; en "
    "Colombie-Britannique, bcgw_get_active_wildfires ; pour les saisons passées par "
    "province, nfd_list_tables. Aucun outil ne donne la situation nationale."
)
RETIRED_REPLACEMENTS: dict[str, tuple[str, str]] = {"cwfis": (_CWFIS_EN, _CWFIS_FR)}


def retirement_message(tool: str) -> tuple[str, str]:
    """Why a retired module's tool is gone and what replaces it, in English and French."""
    module = next(m for m in RETIRED_MODULES if tool.startswith(f"{m}_"))
    english, french = RETIRED_REPLACEMENTS[module]
    closed = "a été retiré le 2026-12-30 : la source est fermée aux clients automatisés."
    return (
        f"{tool} was retired. {RETIRED_MODULES[module]} Fix: do not retry; {english}",
        f"{tool} {closed} Solution : ne réessayez pas ; {french}",
    )


def is_retired(tool: str) -> bool:
    return tool.startswith(tuple(f"{module}_" for module in RETIRED_MODULES))
