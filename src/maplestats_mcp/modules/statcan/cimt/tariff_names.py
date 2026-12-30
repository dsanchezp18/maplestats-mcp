"""HS names from CBSA's Customs Tariff, for when StatCan's code lists are blocked.

StatCan's Cloudflare check covers /n1/pub/71-607-x, where CIMT's commodity lists are.
The Customs Tariff (cbsa_tariff_search) is another publisher's copy of the same
nomenclature, checked live 2026-12-30 (edition 2026-2): its heading (4-digit) and
subheading (6-digit) rows are the international HS, and its 10-digit classification
numbers are the ones imports are reported under, with their unit of measure. It has no
chapter titles, and export HS8 codes are a different national list, so neither is named.
"""

from __future__ import annotations

from typing import Any

from maplestats_mcp.modules.cbsa_tariff import client as tariff
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.errors import NotFound, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.executor import run_parse

# The tariff's unit abbreviations; a code not listed here is given without a label.
UNIT_LABELS: dict[str, tuple[str, str]] = {
    "DZN": ("Dozen", "Douzaine"),
    "GRM": ("Gram", "Gramme"),
    "KGM": ("Kilogram", "Kilogramme"),
    "LTR": ("Litre", "Litre"),
    "MTK": ("Square metre", "Mètre carré"),
    "MTQ": ("Cubic metre", "Mètre cube"),
    "MTR": ("Metre", "Mètre"),
    "NMB": ("Number", "Nombre"),
    "PAR": ("Pair", "Paire"),
    "TNE": ("Metric tonne", "Tonne métrique"),
}

type Names = dict[str, tuple[str, str]]  # code -> (description, unit code or "")


def covers(level: str, direction: str) -> bool:
    return level in ("heading", "hs6") or (level == "national" and direction == "imports")


def build_names(rows: list[dict[str, Any]], level: str) -> Names:
    """Names by code from tariff rows of (digits, description, uom)."""
    # A description's later paragraphs are tariff notes, not the name of the goods.
    text = {
        str(r["digits"]): str(r["description"]).split("\n\n")[0].strip().rstrip(".: ") for r in rows
    }
    units = {str(r["digits"]): str(r["uom"] or "") for r in rows}
    if level == "heading":
        return {d: (t, "") for d, t in text.items() if len(d) == 4}

    def hs6_name(code: str) -> str:
        # A one-dash group (5 digits) then the subheading; a subheading with no split of
        # its own is only listed as tariff item XXXXXX00.
        own = text.get(code) or text.get(f"{code}00", "")
        group = text.get(code[:5], "")
        if not own:
            return ""
        # The heading leads: "Non-monetary: Other unwrought forms" does not say gold.
        parts = (text.get(code[:4], ""), group if code[5] != "0" else "", own)
        return ": ".join(p for p in parts if p)

    if level == "hs6":
        codes = {d[:6] for d in text if len(d) >= 6}
        return {c: (name, "") for c in codes if (name := hs6_name(c))}
    out: Names = {}
    for digits, own in text.items():
        if len(digits) != 10:
            continue
        parts = [hs6_name(digits[:6]), text.get(digits[:8], ""), own]
        # "Other" alone says nothing, so the parents lead; repeats are dropped.
        joined: list[str] = []
        for part in parts:
            if part and (not joined or not joined[-1].endswith(part)):
                joined.append(part)
        out[digits] = (": ".join(joined), units[digits])
    return out


async def load(level: str, direction: str, lang: str) -> tuple[Names, str] | None:
    """(names, tariff edition), or None when the tariff does not cover the level or fails."""
    if not covers(level, direction):
        return None
    try:
        edition = await tariff.resolve_edition("latest", lang)

        async def fetch() -> Names:
            path, _ = await tariff.local_table(edition, lang)
            rows = await run_parse(
                tariff._query, path, "select digits, description, uom from {table}", []
            )
            return build_names(rows, level)

        names, _ = await cached_fetch(
            f"statcan-cimt:tariff-names:{edition.edition}:{level}:{lang}", 24 * 60 * 60, fetch
        )
    except (NotFound, UpstreamError, UpstreamUnavailable):
        return None
    return names, edition.edition
