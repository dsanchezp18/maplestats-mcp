# ============================================================
# Write the rules that the Stata package shares with the server
# Author: Daniel Sanchez
# Purpose: Copy from src/maplestats_mcp into the jar what the package needs to read a
#          publisher without the server: the tools' listings, the fitness-for-use notes,
#          the licences, the advice after an error and CMHC's fixed texts
# Inputs:  src/maplestats_mcp (run it with the server's environment)
# Outputs: java/rules.json; with --check, only whether it is up to date
# ============================================================

# %% 0. Setup
import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
RULES = HERE / "java" / "rules.json"
sys.path.insert(0, str(HERE.parents[1] / "src"))

from maplestats_mcp.catalogue import read_catalogue
from maplestats_mcp.modules.boc import constants as boc
from maplestats_mcp.modules.cmhc import constants as cmhc
from maplestats_mcp.modules.cmhc.client import get_methodology
from maplestats_mcp.modules.cmhc.methodology import FLAG_MEANINGS
from maplestats_mcp.modules.statcan.wds import constants as wds
from maplestats_mcp.shared import errors, fitness, fitness_rules
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.error_hints import hint_for
from maplestats_mcp.shared.i18n import french_spacing, french_text

TOOLS = [
    "wds_get_cube_metadata",
    "wds_get_data_from_cube_coord",
    "wds_get_data_from_vectors",
    "wds_get_data_by_reference_period_range",
    "boc_get_observations",
    "boc_get_group_observations",
    "cmhc_get_table_data",
    "cmhc_get_table_options",
    "cmhc_list_categories",
    "cmhc_list_provinces",
    "cmhc_list_metropolitan_areas",
    "cmhc_get_methodology",
]
SOURCES = {
    "statcan-wds": wds.BASE_URL,
    "boc": boc.BASE_URL,
    "cmhc": f"{cmhc.BASE_URL}/",
}
SURVEYS = ["rental_market", "starts_completions_absorption"]
ERRORS = {
    "invalid_input": errors.InvalidInput,
    "not_found": errors.NotFound,
    "upstream_error": errors.UpstreamError,
    "upstream_unavailable": errors.UpstreamUnavailable,
    "data_locked": errors.DataLocked,
}

# %% 1. Read the tools' listings
listed = {
    tool["name"]: {
        "name": tool["name"],
        "description": tool["description"],
        "inputSchema": tool["parameters"],
    }
    for module in read_catalogue().values()
    for tool in module["tools"]
}

# %% 2. Collect the rules
rules = {
    "tools": {name: listed[name] for name in TOOLS},
    "fitness": [
        {
            "key": rule.key,
            "en": fitness.note_text(rule, "en"),
            "fr": fitness.note_text(rule, "fr"),
            "tables": list(rule.product_ids),
            "tools": [name for name in TOOLS if rule in fitness.rules_for(name, {})],
        }
        for rule in fitness_rules.RULES
    ],
    "elsewhere": {
        str(table): {
            "members": members,
            "en": f"StatCan publishes {en}",
            "fr": french_text(f"Statistique Canada publie {fr}"),
        }
        for table, (members, en, fr) in wds.UNAVAILABLE_ELSEWHERE.items()
    },
    "sources": {
        f"{source} {lang}": make_provenance(
            source=source, url=url, cached=False, schema_name="", lang=lang
        ).model_dump(include={"licence", "commercial_use", "reproduce"})
        for source, url in SOURCES.items()
        for lang in ("en", "fr")
    },
    "hints": {
        f"{code} {lang}": hint_for(error("x"), lang)
        for code, error in ERRORS.items()
        for lang in ("en", "fr")
    },
    "flags": {
        code: {"en": en, "fr": french_spacing(fr)} for code, (en, fr) in FLAG_MEANINGS.items()
    },
    "methodology": {
        f"{survey} {lang}": get_methodology(survey, lang=lang).model_dump(
            mode="json", exclude={"provenance": {"queried_at"}}
        )
        for survey in SURVEYS
        for lang in ("en", "fr")
    },
}
rules["fitness"] = [rule for rule in rules["fitness"] if rule["tables"] or rule["tools"]]

# %% 3. Write them, or compare
text = json.dumps(rules, ensure_ascii=False, indent=1) + "\n"
if "--check" in sys.argv:
    fresh = RULES.exists() and RULES.read_text(encoding="utf-8") == text
    sys.exit(None if fresh else "java/rules.json is out of date: run clients/stata/rules.py")
RULES.write_text(text, encoding="utf-8", newline="\n")
