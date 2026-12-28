"""Brief results: the same answer in fewer tokens, unless the caller asks for detail='full'.

In the Maple Test (2026-11-03) MapleStats cost the most per question of every
server, USD 0.116, because each result carried, for every series and every
observation, the whole of what a reader might ever want: a JSON object per
observation with a dozen decoded codes, a licence paragraph, a member list
that repeats the series title, the reproduce hint. A model reads all of that
on every call.

`shape()` rewrites a tool's structured result in one of three ways:

- **brief** (the default): keeps what an answer needs to be right and citable:
  values, periods, units and scale, geography and members (the series title),
  the citation line, status and quality flags that differ from "normal", every
  caveat and limit in provenance (seasonal adjustment, revisions, "newer data
  exist", what was cut), the source URL, the licence's name and link (its whole
  text when they are not at its head) and whether commercial use is allowed. It
  drops what repeats or what only a script needs: queried_at, cached,
  schema_name, freshness prose that does not qualify the values, the
  reproduce hint (said once, in `detail`), per-observation codes
  (decimals, status_code, ...), default flags ("normal", "none", "public"),
  empty fields, and members or titles the citation or series title already
  states. A list of more than CSV_MIN_ROWS flat rows becomes one CSV text
  block ({"format": "csv", "rows": n, "csv": "header\\nrow..."}).
  Since 2026-11-20 a brief result also: states once, in `<list>_common`, what
  every item of a list shares (a series' table, unit, period range, and its
  citation with a "v{vector_id}" slot when only the vector differs); writes a SQL
  result's rows as CSV; gives fitness-for-use notes in their short form
  (fitness_rules.BRIEF_NOTES); keeps one language of a bilingual pair; and in a
  CSV block leaves out empty columns, states a one-value column once (`same`) and
  a label column that spells out a code column as a map (`labels`), and writes
  1703.0 as 1703. Twelve live calls (LFS, CPI, SQL, metadata, Eurostat, Bank of
  Canada) went from 122,348 to 72,157 characters. `expand_tables()` undoes all of
  it, and chat/results.py keeps a copy of that reader (tests/test_brief.py checks
  they agree).
- **table** (2026-12-28): every field and the whole provenance, as in full, with
  long row lists written as the same CSV blocks and shared fields stated once.
  Nothing is left out but null fields; `expand_tables()` reads it back. Full
  results were about a quarter of all results and two thirds of the estimated
  tokens (/stats), mostly the field names and default codes repeated on every
  observation.
- **full**: today's result, field for field, except that a note, caveat or
  licence repeated in several items of one list is stated once in
  `shared_notes` and each item says "shared_notes[i]" (every mode does this).
  Kept as row objects because the client libraries read it.

Brief and table only change what the model reads. The tools, their output schemas and
everything reproduce_code and reproduce_workbook read are unchanged: those
call with detail='full', and `expand_tables()` turns CSV blocks back into rows
for code that reads results (the chat demo, the Maple Test replay).
"""

from __future__ import annotations

import copy
import csv
import functools
import io
import json
import re
from collections.abc import Mapping
from typing import Any, Literal

from maplestats_mcp.shared.i18n import normalize_lang, pick

Detail = Literal["brief", "full", "table"]
DEFAULT_DETAIL: Detail = "brief"

# A list of rows longer than this is written as CSV in a brief result; a short one
# stays JSON, which reads as clearly and costs about the same.
CSV_MIN_ROWS = 6

# Tools whose results are already shaped for the reader, or are read by code:
# they keep their own format. search_tools and plan_query return text and plans;
# check_answer returns problems; reproduce_* return scripts and files.
EXEMPT_TOOLS = frozenset(
    {
        "search_tools",
        "call_tool",
        "plan_query",
        "check_answer",
        "reproduce_code",
        "reproduce_workbook",
    }
)

# Catalogue and metadata tools: what a model reads to pick a table, dataset or
# release before fetching values. The search tools among them used to keep their
# own format with every search tool (ckan_search_datasets answered 4,596 characters
# brief and 4,595 full in the 2026-11 Maple Test), and the rest got only the generic
# rules. A brief result of these also keeps one language of a bilingual pair, cuts
# long notes to their first sentence, drops per-item tags and codes, states a value
# every item of a list shares once, and lists the first members of a long dimension
# with its count (see _metadata).
METADATA_TOOLS = frozenset(
    {
        "wds_get_cube_metadata",
        "wds_search_cubes",
        "ckan_search_datasets",
        "ckan_get_dataset",
        "ckan_get_resource",
        "ckan_describe_resource",
        "ckan_get_organization_or_group",
        "ckan_list_organizations",
        "ckan_list_groups",
        "ckan_list_tags",
        "ckan_list_licenses",
        "statcan_census_profile_search_geography",
        "statcan_census_profile_search_characteristic",
        "statcan_geo_list_services",
        "statcan_geo_list_spatial_layers",
        "statcan_geo_get_layer_detail",
        "statcan_geo_get_spatial_layer_detail",
        "statcan_daily_get_release_calendar",
    }
)
# A dimension with more members than this lists its first _MEMBERS_SHOWN in a brief
# result, unless the call asked for members (_MEMBER_ARGUMENTS).
MEMBERS_KEPT = 30
_MEMBERS_SHOWN = 10
_MEMBER_ARGUMENTS = ("dimension", "member_query", "member_limit", "member_offset")
# A wds_get_cube_metadata call with one of these looks up members of a table, nearly always
# one already described: its footnotes (half the result) are left out, and the result says so.
_MEMBER_LOOKUP = ("dimension", "member_query", "member_offset")
# A note or description longer than this is cut to its first sentence.
_LONG_TEXT_CHARS = 200
_LONG_TEXT_KEYS = frozenset(
    {"notes", "notes_excerpt", "description", "text", "text_en", "text_fr", "abstract"}
)
# Per-item fields a list of catalogue entries drops: tags and topic groups (a search
# result's title says what it is) and the ids of footnotes with the same text.
_ITEM_DROPPED = frozenset({"tags", "groups", "same_text_ids"})
# StatCan subject and survey codes: numbers a reader does not act on.
_CODES_DROPPED = frozenset({"subject_codes", "survey_codes"})
# A machine name dropped when its display twin is there (an organization's slug).
_TWINS = {"organization_name": "organization_title", "license_id": "license_title"}
# Item flags that restate the usual case.
_ITEM_DEFAULTS: dict[str, tuple[Any, ...]] = {
    "archived": (False,),
    "real_time": (False,),
    "has_uom": (False,),
}
# A list with at least this many items states a value they all share once.
_COMMON_MIN_ITEMS = 3
_SENTENCE = re.compile(r"^(.+?[.!?])(?:\s|$)", re.DOTALL)
# CKAN notes are often HTML (<p>, <br>); a brief note is plain text.
_HTML_TAG = re.compile(r"<[^<>]{1,200}>")

# Provenance fields a brief result keeps. Dropped: queried_at, cached, lang,
# schema_name, freshness (but see _FRESHNESS_CAUTION) and reproduce (said once, in the
# result's `detail`).
_PROVENANCE_KEPT = (
    "source",
    "url",
    "as_of",
    "coverage",
    "limits",
    "licence",
    "commercial_use",
    "caveats",
    "substituted_for",
)

# Codes StatCan sends beside their decoded text, and display hints: the decoded
# `status`, `symbol` and `security_level` stay when they say something.
_ROW_CODES = frozenset(
    {
        "decimals",
        "scalar_factor_code",
        "symbol_code",
        "status_code",
        "security_level_code",
        "frequency_code",
    }
)
# The codes that change how a value reads (a flag, a suppression, a scale). A row drops
# such a code only when a decoded field says the same in words: statcan_delta_read_table's
# rows carry the codes and no text (their legend is stated once for the table), so
# dropping the codes made a "use with caution" or a thousands-scaled value look like a
# plain number. The decoded field is the code's name without "_code" (status), or that
# with one of the suffixes below (CIPO's status_description), or the scale_multiplier of
# a scalar factor. decimals and frequency_code only shape the display, so they are
# always dropped.
_FLAG_CODES = ("symbol_code", "status_code", "security_level_code", "scalar_factor_code")
_TWIN_SUFFIXES = ("", "_description", "_label", "_name", "_text")
# Not treated as the words of a status code: an `active` flag. LNHPD sends status_code
# (1 active, others not) beside `active`, but the rule is by field name and would then
# also drop the status_code of any row that happens to have an `active` field, with
# nothing in the row to tell that apart; LNHPD's code stays, stated once when every
# row has it.
_EXTRA_TWINS = {"scalar_factor_code": ("scale_multiplier",)}
# What a flag code holds when there is nothing to flag (WDS code sets: 0 is "none",
# "normal", "public" and 10**0). MDALL and ISED IP Horizons write their status codes as
# text, so "0" is read the same way; no other text code is guessed at.
_NEUTRAL_CODES = (0, "0", None)
# Values that only restate the default: dropped from a brief row.
_DEFAULT_FLAGS: dict[str, tuple[Any, ...]] = {
    "status": ("normal", "normale"),
    "symbol": ("none", "aucun"),
    "security_level": ("public",),
    "scale_multiplier": (1,),
    "terminated": (False, 0),
}
# Keys whose None is the value itself (a missing observation), not an empty field.
_VALUE_KEYS = frozenset({"value", "values"})
# Fields that hold notes, caveats or licence text: repeated in several items of one
# list, they are stated once in shared_notes.
_SHARED_KEYS = frozenset(
    {"notes", "note", "caveats", "caveat", "footnotes", "licence", "license", "terms"}
)
# A shorter text is cheaper to repeat than to refer to.
_SHARED_MIN_CHARS = 40
_SHARED_REF = "shared_notes[{i}]"

_JSON_NUMBER = re.compile(r"-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?")
# Freshness text that says how far to trust the values, not only when they are updated:
# some modules state it nowhere else (EPCOR's "unvalidated monitoring data").
_FRESHNESS_CAUTION = re.compile(
    r"\b(?:unvalidated|unverified|not quality-checked|raw data|preliminary|provisional|partial"
    r"|non validées|non vérifiées|données brutes|provisoires?|partielle)\b",
    re.IGNORECASE,
)
# "Name (https://link)" at the head of a licence text: its name and link.
_LICENCE_HEAD = re.compile(r"^(.{3,160}?\(https?://[^)\s]+\))")
# Words by which the head of a licence text names terms, not only the source.
_LICENCE_WORD = re.compile(
    r"licen[cs]e|terms|conditions|creative commons|\bCC[ -]?(?:BY|0)|public domain"
    r"|domaine public|copyright|droits? d'auteur|permission|autorisation|\bavis\b|intellectu",
    re.IGNORECASE,
)
_LINK = re.compile(r"https?://\S+")
_LICENCE_MAX_CHARS = 1000

Scalar = str | int | float | bool | None


def brief_note(lang: str) -> str:
    """The one line a brief result carries instead of the full provenance.

    Kept short: it is read on every call. reproduce_code is named in the server
    instructions and the call_tool description, so this line no longer repeats it.
    """
    return pick(
        lang,
        "brief: detail='table' (else 'full') gives every field and whole caveats.",
        "bref : detail='table' (sinon 'full') donne tous les champs et les mises en garde "
        "entières.",
    )


def normalize_detail(value: Any) -> Detail:
    """'full' or 'table' when asked for it (any case), else the brief default."""
    asked = str(value or "").strip().lower()
    return "full" if asked == "full" else "table" if asked == "table" else "brief"


def exempt(tool: str) -> bool:
    """Whether `tool` keeps its own format (see EXEMPT_TOOLS; any search tool too,
    except the catalogue searches in METADATA_TOOLS)."""
    return tool in EXEMPT_TOOLS or ("search" in tool and tool not in METADATA_TOOLS)


def shape(
    payload: dict[str, Any],
    detail: Detail,
    lang: str = "en",
    wrapped: bool = False,
    tool: str = "",
    arguments: Mapping[str, Any] | None = None,
) -> dict[str, Any] | None:
    """The result to send for `detail`, or None when it is `payload` unchanged.

    `payload` is a tool's structured content; `wrapped` when FastMCP wrapped a
    non-object result as {"result": ...}. It is not modified. `tool` and the call's
    `arguments` pick the catalogue rules (METADATA_TOOLS) of a brief result.
    """
    out = copy.deepcopy(payload)
    changed = share_repeated_notes(out)
    if detail == "table":
        body: Any = out.get("result") if wrapped else out
        body = _state_common_once(_tabulate(_point_features(body)))
        out = {**out, "result": body} if wrapped else body
        changed = True
    elif detail == "brief":
        cut: set[str] = set()
        if tool in METADATA_TOOLS:
            out = _brief_metadata(out, lang, wrapped, arguments or {}, cut)
        out = _brief(out, lang, wrapped, cut)
        changed = True
    return out if changed else None


# ---- table -------------------------------------------------------------------------


def _tabulate(node: Any) -> Any:
    """`node` with every long list of flat rows as a CSV block, nothing else changed."""
    if isinstance(node, list):
        items = [_tabulate(v) for v in node]
        return _compact_list(items) if items and isinstance(items[0], dict) else items
    if not isinstance(node, dict):
        return node
    return {k: v if k == "provenance" else _tabulate(v) for k, v in node.items()}


def _point_features(body: Any) -> Any:
    """`body` with its GeoJSON point features ready to tabulate.

    A coordinates list keeps a row out of a CSV block, so 100 weather observations went
    out as 100 JSON objects (ECCC, about 40,000 characters brief; 2026-12-28). A point is
    written as lon and lat, and a property that only repeats the feature's id is dropped.
    """
    if not isinstance(body, dict):
        return body
    for value in body.values():
        if not isinstance(value, list):
            continue
        for item in value:
            if not isinstance(item, dict) or not isinstance(item.get("properties"), dict):
                continue
            geometry = item.get("geometry")
            if isinstance(geometry, dict) and geometry.get("type") == "Point":
                point = geometry.get("coordinates")
                if isinstance(point, list) and len(point) in (2, 3):
                    item["geometry"] = dict(zip(("lon", "lat", "elev"), point, strict=False))
            item["properties"] = {
                k: v
                for k, v in item["properties"].items()
                if not (k.lower() in ("id", "identifier") and v == item.get("id"))
            }
    return body


# ---- shared notes (both modes) -----------------------------------------------------


def share_repeated_notes(payload: dict[str, Any]) -> bool:
    """State once the notes repeated across items of a list; True when any were.

    A note (or caveat, footnote, licence) that two or more items of the same list
    carry moves to payload["shared_notes"]; each item then holds "shared_notes[i]"
    in its place, so the item's field keeps its type.
    """
    shared: list[str] = list(payload.get("shared_notes") or [])
    found = False

    def visit(node: Any, depth: int) -> None:
        nonlocal found
        if depth > 6:
            return
        if isinstance(node, dict):
            for key, value in node.items():
                if key != "provenance":
                    visit(value, depth + 1)
        elif isinstance(node, list):
            items = [item for item in node if isinstance(item, dict)]
            if len(items) >= 2:
                found = _share_in(items, shared) or found
            for item in node:
                visit(item, depth + 1)

    visit(payload, 0)
    if found:
        payload["shared_notes"] = shared
    return found


def _note_holders(item: dict[str, Any]) -> list[dict[str, Any]]:
    """The item and its nested dicts one level down (a series' `context`)."""
    return [item, *(v for k, v in item.items() if isinstance(v, dict) and k != "provenance")]


def _texts(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [v for v in value if isinstance(v, str)]
    return []


def _share_in(items: list[dict[str, Any]], shared: list[str]) -> bool:
    counts: dict[str, int] = {}
    for item in items:
        seen: set[str] = set()
        for holder in _note_holders(item):
            for key in _SHARED_KEYS.intersection(holder):
                seen.update(t for t in _texts(holder[key]) if len(t) >= _SHARED_MIN_CHARS)
        for text in seen:
            counts[text] = counts.get(text, 0) + 1
    repeated = {text for text, n in counts.items() if n >= 2}
    if not repeated:
        return False
    for text in sorted(repeated, key=list(counts).index):
        if text not in shared:
            shared.append(text)
    ref = {text: _SHARED_REF.format(i=shared.index(text)) for text in repeated}
    for item in items:
        for holder in _note_holders(item):
            for key in _SHARED_KEYS.intersection(holder):
                value = holder[key]
                if isinstance(value, str) and value in ref:
                    holder[key] = ref[value]
                elif isinstance(value, list):
                    holder[key] = [ref.get(v, v) if isinstance(v, str) else v for v in value]
    return True


# ---- brief --------------------------------------------------------------------------


def _brief(
    payload: dict[str, Any], lang: str, wrapped: bool, cut: set[str] | None = None
) -> dict[str, Any]:
    body: Any = payload.get("result") if wrapped else payload
    body = _point_features(_short_caveats(body))
    body = _one_language(body, normalize_lang(lang))
    if isinstance(body, dict):
        body = _query_rows_as_csv(body)
    body = _clean(body)
    body = _state_common_once(body)
    if isinstance(body, dict):
        body["detail"] = " ".join(
            [brief_note(lang), *(_cut_note(c, lang) for c in sorted(cut or ()))]
        )
    return {**payload, "result": body} if wrapped else body


@functools.cache
def _caveat_shorts() -> dict[str, str]:
    # Imported here: fitness is not needed to read a brief result back.
    from maplestats_mcp.shared.fitness import short_notes

    return short_notes()


def _short_caveats(node: Any) -> Any:
    """`node` with each fitness-for-use note in its short form (fitness_rules.BRIEF_NOTES).

    The same two or three notes come with every call on a table, and the long forms
    ran to 800 characters each (lfs-vs-seph): a conversation about the LFS read them
    on every call. The short form keeps the instruction; detail='full' has the rest.
    """
    if isinstance(node, str):
        return _caveat_shorts().get(node, node)
    if isinstance(node, dict):
        return {k: _short_caveats(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_short_caveats(v) for v in node]
    return node


# A figure sent as text, as Socrata and CSV rows do ("1,204", "12.5%", "1 204").
_FIGURE_TEXT = re.compile(r"[-+]?\d[\d,.\s]*%?")


def _figure_pairs(rows: list[Any]) -> frozenset[str]:
    """The stems of the x_en / x_fr pairs that hold a number or a true/false in any row.

    Those are two measures (English and French pupils), not a text and its
    translation. Decided for the whole list, so that a suppressed cell ("x") of such
    a column is kept as well.
    """
    return frozenset(
        key[:-3]
        for row in rows
        if isinstance(row, dict)
        for key, value in row.items()
        if key.endswith(("_en", "_fr", "_EN", "_FR"))
        and (
            isinstance(value, int | float)
            or (isinstance(value, str) and _FIGURE_TEXT.fullmatch(value.strip()))
        )
    )


def _superseded(node: Mapping[str, Any], key: str, lang: str, figures: frozenset[str]) -> bool:
    """Whether `key` is the other language of a bilingual pair (title_en / title_fr)
    whose `lang` side has something to say, so that `key` is redundant.

    A pair with nothing on the `lang` side keeps the other one: StatCan sends a null
    French title for a table it has not translated, and dropping the English one left
    the answer with no title at all. The empty side is dropped later with the other
    empty fields; the key's suffix says which language the fallback is in.
    `figures` holds the pairs that are not translations (_figure_pairs).
    """
    other = "_fr" if lang == "en" else "_en"
    suffix = key[-3:]
    if suffix not in (other, other.upper()) or key[:-3] in figures:
        return False
    wanted = key[:-3] + (f"_{lang}".upper() if suffix.isupper() else f"_{lang}")
    return wanted in node and (not _empty(node[wanted]) or _empty(node[key]))


def _one_language(node: Any, lang: str, figures: frozenset[str] | None = None) -> Any:
    """`node` keeping one language of each bilingual pair (title_en / title_fr).

    The catalogue tools did this already (see _metadata); data results such as
    wds_get_series_info sent both titles too.
    """
    if isinstance(node, list):
        pairs = _figure_pairs(node)
        return [_one_language(v, lang, pairs) for v in node]
    if not isinstance(node, dict):
        return node
    pairs = _figure_pairs([node]) if figures is None else figures
    return {
        key: value if key == "provenance" else _one_language(value, lang)
        for key, value in node.items()
        if not _superseded(node, key, lang, pairs)
    }


def _query_rows_as_csv(body: dict[str, Any]) -> dict[str, Any]:
    """A SQL result's rows (lists, with a `columns` header) as one CSV block;
    `column_types` and a `row_count` the block's own count states are dropped. Short
    results stay lists, which cost less.

    The block is written here, not by _clean, whose row rules drop codes and default
    flags: the caller's SELECT asked for these columns.
    """
    columns, rows = body.get("columns"), body.get("rows")
    if (
        not isinstance(columns, list)
        or not all(isinstance(c, str) for c in columns)
        or len(set(columns)) != len(columns)
        or not isinstance(rows, list)
        or len(rows) < CSV_MIN_ROWS
        or not all(isinstance(r, list) and len(r) == len(columns) for r in rows)
    ):
        return body
    block = _compact_list([dict(zip(columns, row, strict=True)) for row in rows])
    if not is_csv_block(block):
        return body
    out = {k: v for k, v in body.items() if k not in ("columns", "column_types")}
    out["rows"] = block
    if out.get("row_count") == len(rows):
        del out["row_count"]
    return out


# ---- brief, fields every item of a list shares --------------------------------------

_COMMON_SUFFIX = "_common"
# Placeholder for an item's vector id in a citation stated once for a list of series.
_VECTOR_SLOT = "v{vector_id}"


def _same_everywhere(values: list[Any]) -> bool:
    first = values[0]
    if isinstance(first, dict) or first in (None, ""):
        return False
    if isinstance(first, list) and not all(not isinstance(v, dict | list) for v in first):
        return False
    return all(v == first for v in values[1:])


def _template_citations(items: list[dict[str, Any]]) -> None:
    """Write each series' citation with "v{vector_id}" when that is all that differs.

    A StatCan citation names the table, its title, the vector and the release; for
    five series of one table only the vector differs, and the citation was the
    longest field of each. Said once with the slot, each series' own is its
    `vector_id` put in the slot (restore_common does it for code).
    """
    ids = [item.get("vector_id") for item in items]
    if not all(isinstance(i, int) and not isinstance(i, bool) and i > 0 for i in ids):
        return
    holders: list[tuple[str, ...]] = [("citation",)]
    holders += [(k, "citation") for k, v in items[0].items() if isinstance(v, dict)]
    for path in holders:
        texts = []
        for item in items:
            node: Any = item
            for key in path[:-1]:
                node = node.get(key) if isinstance(node, dict) else None
            texts.append(node.get(path[-1]) if isinstance(node, dict) else None)
        if not all(isinstance(t, str) for t in texts):
            continue
        slotted = [t.replace(f"v{i}", _VECTOR_SLOT) for t, i in zip(texts, ids, strict=True)]
        if all(f"v{i}" in t for t, i in zip(texts, ids, strict=True)) and _same_everywhere(slotted):
            for item, text in zip(items, slotted, strict=True):
                node = item
                for key in path[:-1]:
                    node = node[key]
                node[path[-1]] = text


def _common_fields(items: list[Any]) -> dict[str, Any]:
    """Fields every item holds with one value (top level, and one level into a nested
    object such as a series' `context`), removed from the items.

    Five LFS series read the same table id, table URL, unit, scale, frequency and
    period range five times. Values (`value`, `values`) always stay in each item.
    """
    if len(items) < 2 or not all(isinstance(i, dict) for i in items):
        return {}
    _template_citations(items)
    common: dict[str, Any] = {}
    first = items[0]
    for key, value in first.items():
        if key in _VALUE_KEYS or not all(key in item for item in items):
            continue
        values = [item[key] for item in items]
        if isinstance(value, dict):
            # A CSV block stays whole: its rows are the item's own.
            if not all(isinstance(v, dict) and not is_csv_block(v) for v in values):
                continue
            nested = {
                k: v
                for k, v in value.items()
                if k not in _VALUE_KEYS
                and all(k in other for other in values)
                and _same_everywhere([other[k] for other in values])
            }
            if nested:
                common[key] = nested
        elif _same_everywhere(values):
            common[key] = value
    if not common:
        return {}
    rest = [_without_common(item, common) for item in items]
    # Items left with nothing of their own were identical: leave them whole.
    if any(not r for r in rest):
        for item in items:
            filled = _fill_slots(item, item.get("vector_id"))
            item.clear()
            item.update(filled)
        return {}
    for item, remaining in zip(items, rest, strict=True):
        item.clear()
        item.update(remaining)
    return common


def _without_common(item: dict[str, Any], common: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in item.items():
        shared = common.get(key)
        if isinstance(shared, dict) and isinstance(value, dict):
            inner = {k: v for k, v in value.items() if k not in shared}
            if inner:
                out[key] = inner
        elif key not in common:
            out[key] = value
    return out


def _state_common_once(node: Any) -> Any:
    """`node` with what every item of a list shares stated once, in `<list>_common`
    placed just before the list."""
    if isinstance(node, list):
        return [_state_common_once(v) for v in node]
    if not isinstance(node, dict) or is_csv_block(node):
        return node
    out: dict[str, Any] = {}
    for key, value in node.items():
        if key == "provenance":
            out[key] = value
            continue
        value = _state_common_once(value)
        name = f"{key}{_COMMON_SUFFIX}"
        if isinstance(value, list) and name not in node:
            common = _common_fields(value)
            if common:
                out[name] = common
        out[key] = value
    return out


def _fill_slots(value: Any, vector_id: Any) -> Any:
    if isinstance(value, str) and _VECTOR_SLOT in value and isinstance(vector_id, int):
        return value.replace(_VECTOR_SLOT, f"v{vector_id}")
    if isinstance(value, dict):
        return {k: _fill_slots(v, vector_id) for k, v in value.items()}
    return value


def restore_common(node: Any) -> Any:
    """`node` with every `<list>_common` merged back into the items of its list."""
    if isinstance(node, list):
        return [restore_common(v) for v in node]
    if not isinstance(node, dict):
        return node
    out = {k: restore_common(v) for k, v in node.items()}
    for key in [k for k in out if k.endswith(_COMMON_SUFFIX)]:
        base = key[: -len(_COMMON_SUFFIX)]
        common, items = out[key], out.get(base)
        if not isinstance(common, dict) or not isinstance(items, list):
            continue
        merged = []
        for item in items:
            if not isinstance(item, dict):
                merged.append(item)
                continue
            whole = dict(item)
            for name, shared in common.items():
                shared = _fill_slots(shared, item.get("vector_id"))
                if isinstance(shared, dict) and isinstance(whole.get(name), dict):
                    whole[name] = {**shared, **whole[name]}
                elif name not in whole:
                    whole[name] = shared
            merged.append(whole)
        out[base] = merged
        del out[key]
    return out


# ---- brief, catalogue and metadata tools --------------------------------------------


def _cut_note(kind: str, lang: str) -> str:
    """One short sentence on what a brief catalogue result shortened, and how to get it."""
    if kind == "members":
        return pick(
            lang,
            f"Dimensions over {MEMBERS_KEPT} members list {_MEMBERS_SHOWN}: use dimension= and "
            "member_query=.",
            f"Les dimensions de plus de {MEMBERS_KEPT} membres en montrent {_MEMBERS_SHOWN} : "
            "utilisez dimension= et member_query=.",
        )
    if kind == "footnotes":
        return pick(
            lang,
            "Footnotes (`footnote_count`) omitted from this member lookup: read them "
            "(footnote_limit=10) before using the data.",
            "Notes (`footnote_count`) omises de cette recherche de membres : lisez-les "
            "(footnote_limit=10) avant d'utiliser les données.",
        )
    return pick(
        lang,
        "Notes ending '...' are cut.",
        "Les notes finissant par « ... » sont coupées.",
    )


def _brief_metadata(
    payload: dict[str, Any],
    lang: str,
    wrapped: bool,
    arguments: Mapping[str, Any],
    cut: set[str],
) -> dict[str, Any]:
    body: Any = payload.get("result") if wrapped else payload
    # A call that names a dimension, searches members or pages through them wants those
    # members; provenance.limits already counts the page the tool returned.
    keep_members = any(arguments.get(k) not in (None, "") for k in _MEMBER_ARGUMENTS)
    if (
        isinstance(body, dict)
        and body.get("footnotes")
        and "dimensions" in body
        and "footnote_limit" not in arguments
        and any(arguments.get(k) not in (None, "", 0) for k in _MEMBER_LOOKUP)
    ):
        body = {k: v for k, v in body.items() if k != "footnotes"}
        cut.add("footnotes")
    body = _metadata(body, normalize_lang(lang), keep_members, cut)
    return {**payload, "result": body} if wrapped else body


def _short_text(text: str) -> tuple[str, bool]:
    """`text` on one line without HTML tags, cut to its first sentence when longer than
    _LONG_TEXT_CHARS, and whether it was cut ("..." ends a cut text)."""
    flat = " ".join(_HTML_TAG.sub(" ", text).split())
    if len(flat) <= _LONG_TEXT_CHARS:
        return flat, False
    first = _SENTENCE.match(flat)
    if first and len(first.group(1)) <= _LONG_TEXT_CHARS:
        return first.group(1) + " ...", True
    return flat[: _LONG_TEXT_CHARS - 3].rstrip() + "...", True


def _metadata(
    node: Any,
    lang: str,
    keep_members: bool,
    cut: set[str],
    in_rows: bool = False,
    figures: frozenset[str] | None = None,
) -> Any:
    """`node` with the catalogue rules of a brief result applied (see METADATA_TOOLS)."""
    if isinstance(node, list):
        rows = bool(node) and all(isinstance(v, dict) for v in node)
        pairs = _figure_pairs(node)
        items = [_metadata(v, lang, keep_members, cut, in_rows=rows, figures=pairs) for v in node]
        return items
    if not isinstance(node, dict):
        return node
    if figures is None:
        figures = _figure_pairs([node])
    out: dict[str, Any] = {}
    for key, value in node.items():
        if key == "provenance":
            out[key] = value
            continue
        # One language of a bilingual pair (cube_title_en / cube_title_fr).
        if _superseded(node, key, lang, figures):
            continue
        if key in _CODES_DROPPED or (in_rows and key in _ITEM_DROPPED):
            continue
        if key in _TWINS and node.get(_TWINS[key]):
            continue
        if in_rows and key in _ITEM_DEFAULTS and value in _ITEM_DEFAULTS[key]:
            continue
        # The usual state of a table, in a sentence; only an archived one needs saying.
        if key == "archive_status_en" and str(value).startswith("CURRENT"):
            continue
        # A table's release day is what picks it; the time of day is on every row.
        if in_rows and key == "release_time" and "product_id" in node and isinstance(value, str):
            value = value[:10]
        # A slug that only repeats the id (open.canada.ca names datasets by their id).
        if key == "name" and value is not None and value == node.get("id"):
            continue
        # Every member matched: the count already says it.
        if key == "members_matched" and value == node.get("member_count"):
            continue
        if key in _LONG_TEXT_KEYS and isinstance(value, str):
            value, was_cut = _short_text(value)
            if was_cut:
                cut.add("notes")
        if in_rows and isinstance(value, list) and value and all(isinstance(v, str) for v in value):
            # A short list of codes or formats in a row, as one cell ("CSV; XML").
            value = "; ".join(value)
        out[key] = _metadata(value, lang, keep_members, cut)
    _cap_members(out, keep_members, cut)
    for key, value in list(out.items()):
        if key != "provenance" and isinstance(value, list):
            common = _common_values(value)
            if common:
                out[f"{key}_common"] = common
    return out


def _cap_members(dimension: dict[str, Any], keep_members: bool, cut: set[str]) -> None:
    """The first members of a long dimension, with how many there are."""
    members = dimension.get("members")
    if keep_members or not isinstance(members, list) or len(members) <= MEMBERS_KEPT:
        return
    dimension["members"] = members[:_MEMBERS_SHOWN]
    dimension["members_shown"] = _MEMBERS_SHOWN
    cut.add("members")


def _common_values(items: list[Any]) -> dict[str, Any]:
    """Scalar fields every item of `items` holds with one value, removed from each item."""
    if len(items) < _COMMON_MIN_ITEMS or not all(isinstance(i, dict) for i in items):
        return {}
    first = items[0]
    common = {
        key: value
        for key, value in first.items()
        if not isinstance(value, dict | list)
        and value not in (None, "")
        and key not in _VALUE_KEYS
        and key not in _ROW_CODES
        and value not in _DEFAULT_FLAGS.get(key, ())
        and value not in _ITEM_DEFAULTS.get(key, ())
        and all(key in item and item[key] == value for item in items[1:])
    }
    # Items that would be left empty are identical; they stay as they are.
    if any(set(item) <= set(common) for item in items):
        return {}
    for item in items:
        for key in common:
            del item[key]
    return common


def licence_id(text: str) -> str:
    """A licence's name and link, without the attribution and conditions after them.

    The whole text when its head names no terms ("Source: Eurostat (https://...)", "Two
    statements apply."), or names them without the link the text gives further on.
    """
    text = text.strip()
    head = _LICENCE_HEAD.match(text)
    first = head.group(1) if head else re.split(r"(?<=[.;])\s", text, maxsplit=1)[0]
    named = _LICENCE_WORD.search(_LINK.sub("", first)) is not None
    if not named or (_LINK.search(text) and not _LINK.search(first)):
        return text if len(text) <= _LICENCE_MAX_CHARS else text[: _LICENCE_MAX_CHARS - 3] + "..."
    return first if head or len(first) <= 200 else first[:197] + "..."


def _brief_provenance(provenance: dict[str, Any]) -> dict[str, Any]:
    kept = {
        k: provenance.get(k) for k in _PROVENANCE_KEPT if provenance.get(k) not in (None, "", [])
    }
    freshness = provenance.get("freshness")
    if isinstance(freshness, str) and _FRESHNESS_CAUTION.search(freshness):
        kept["freshness"] = freshness
    licence = kept.get("licence")
    if isinstance(licence, str):
        kept["licence"] = licence_id(licence)
    return kept


def _empty(value: Any) -> bool:
    return value is None or value == "" or value == [] or value == {}


def _decoded(row: Mapping[str, Any], code: str) -> bool:
    """Whether `row` says what flag code `code` means in words (see _FLAG_CODES)."""
    stem = code.removesuffix("_code")
    twins = [stem + suffix for suffix in _TWIN_SUFFIXES] + list(_EXTRA_TWINS.get(code, ()))
    return any(not _empty(row.get(name)) for name in twins)


def _undecoded_codes(rows: list[dict[str, Any]]) -> frozenset[str]:
    """The flag codes a list of rows must keep: those some row holds with a value that
    flags or scales something and no decoded field of that row says it.

    Decided on the rows' own data, for the whole list, so that a column is either there
    for every row without a twin or nowhere: a flagged row then reads against rows
    that say 0, not against silence. A code that is neutral on every such row is
    dropped as before, since nothing is hidden.
    """
    keep: set[str] = set()
    for row in rows:
        for code in _FLAG_CODES:
            if code in row and row[code] not in _NEUTRAL_CODES and not _decoded(row, code):
                keep.add(code)
    return frozenset(keep)


def _clean(
    node: Any, key: str = "", in_rows: bool = False, keep: frozenset[str] = frozenset()
) -> Any:
    """`node` without the fields a brief result drops, its long row lists as CSV.

    `key` is the field `node` is the value of; `in_rows` is true for the items of
    a list of objects; `keep` holds the flag codes (_FLAG_CODES) the list must keep.
    """
    if isinstance(node, list):
        rows = all(isinstance(v, dict) for v in node) and bool(node)
        kept = _undecoded_codes(node) if rows else frozenset()
        cleaned = [_clean(v, key, in_rows=rows, keep=kept) for v in node]
        return _compact_list(cleaned) if rows else cleaned
    if not isinstance(node, dict) or is_csv_block(node):
        return node
    node = _without_restated(node)
    out: dict[str, Any] = {}
    for k, v in node.items():
        if k == "provenance" and isinstance(v, dict):
            out[k] = _brief_provenance(v)
            continue
        if in_rows and k in _ROW_CODES and not (k in keep and not _decoded(node, k)):
            continue
        if in_rows and k in _DEFAULT_FLAGS and v in _DEFAULT_FLAGS[k]:
            continue
        # A StatCan observation's release time: the series' citation states the
        # table's release, and a script that needs each revision's date asks for full.
        if in_rows and key == "observations" and k == "release_time":
            continue
        if _empty(v) and k not in _VALUE_KEYS:
            continue
        # "Nothing was cut" is the usual case; a cut says so in provenance.limits.
        if k == "truncated" and v is False:
            continue
        if k.endswith("_date") and isinstance(v, str):
            v = _date_only(v)
        out[k] = _clean(v, k)
    return out


# StatCan writes a date as midnight Eastern in UTC ("1995-01-01T05:00:00Z").
_MIDNIGHT = re.compile(r"^(\d{4}-\d{2}-\d{2})T0[045]:00(?::00(?:\.0+)?)?(?:Z|[+-]00:00)?$")


def _date_only(text: str) -> str:
    """A `*_date` field's date without a midnight time; any other text as it is."""
    match = _MIDNIGHT.match(text)
    return match.group(1) if match else text


def _without_restated(node: dict[str, Any]) -> dict[str, Any]:
    """`node` without what another of its fields already says.

    A StatCan series' `members` are its `series_title` split on ";", and its table
    title and release time are in its `citation`.
    """
    item = dict(node)
    citation = item.get("citation")
    if isinstance(citation, str):
        title = item.get("table_title")
        if isinstance(title, str) and title in citation:
            del item["table_title"]
        released = item.get("table_release_time")
        if isinstance(released, str) and released[:10] in citation:
            del item["table_release_time"]
    # A SQL result's series state their citation beside their context's copy: the
    # copy stays, so the context's own rules (title and release in the citation) apply.
    context = item.get("context")
    if (
        isinstance(citation, str)
        and isinstance(context, dict)
        and context.get("citation") == citation
    ):
        del item["citation"]
    members = item.get("members")
    series_title = item.get("series_title")
    if isinstance(members, list) and isinstance(series_title, str):
        names = [m.get("member") for m in members if isinstance(m, dict)]
        if all(isinstance(n, str) and n in series_title for n in names):
            del item["members"]
    return item


def _cell(value: Scalar) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
        # 1703.0 reads as 1703: the same number, two characters fewer in every cell.
        return str(int(value))
    if isinstance(value, int | float):
        return json.dumps(value)
    return str(value)


Path = tuple[str, ...]
# Nested objects in a row are flattened this many levels deep (a CMHC row's
# values -> Single -> value); a row nested deeper, or holding a list, stays JSON.
_MAX_ROW_DEPTH = 3


def _flat(row: dict[str, Any], prefix: Path = ()) -> dict[Path, Scalar] | None:
    """The row's values by their path of keys; None if it holds a list or nests deeper."""
    flat: dict[Path, Scalar] = {}
    for key, value in row.items():
        path = (*prefix, str(key))
        if isinstance(value, dict):
            if len(path) >= _MAX_ROW_DEPTH:
                return None
            inner = _flat(value, path)
            if inner is None:
                return None
            flat.update(inner)
        elif isinstance(value, list):
            return None
        else:
            flat[path] = value
    return flat


def _compact_list(rows: list[Any]) -> Any:
    """A long list of flat rows as one CSV block; anything else as it was.

    The header names a nested value by its keys joined with "."; `columns` lists each
    column's keys only when a key itself holds a dot (Valet's "BD.CDN.10YR.DQ.YLD"),
    since otherwise splitting the header on "." gives them. Columns no row fills are
    left out. When no key holds a dot, the block also states once:

    - `same`: a column with one value in every row (Eurostat's freq, a single unit);
    - `labels`: a label column that only spells out a code column (geo_label for geo,
      geo_name for geo_code), as {"of": code column, "values": {code: label}}.
    """
    if len(rows) < CSV_MIN_ROWS or not all(isinstance(r, dict) for r in rows):
        return rows
    flat = [_flat(r) for r in rows]
    if any(f is None for f in flat):
        return rows
    filled: list[dict[Path, Scalar]] = [f for f in flat if f is not None]
    columns: dict[Path, None] = {}
    for f in filled:
        columns.update(dict.fromkeys(f))
    columns = {
        c: None
        for c in columns
        if c[-1] in _VALUE_KEYS or any(f.get(c) not in (None, "") for f in filled)
    }
    if not columns:
        return rows
    dotted = any("." in key for c in columns for key in c)
    same: dict[str, Scalar] = {}
    labels: dict[str, dict[str, Any]] = {}
    if not dotted:
        same = _same_columns(filled, columns)
        labels = _label_columns(filled, [c for c in columns if ".".join(c) not in same])
    kept = [c for c in columns if ".".join(c) not in same and ".".join(c) not in labels]
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow([".".join(c) for c in kept])
    for f in filled:
        writer.writerow([_cell(f.get(c)) for c in kept])
    block: dict[str, Any] = {"format": "csv", "rows": len(rows)}
    if dotted:
        block["columns"] = [list(c) for c in kept]
    if same:
        block["same"] = same
    if labels:
        block["labels"] = labels
    block["csv"] = buffer.getvalue()
    return block


_LABEL_SUFFIXES = ("_label", "_name", "_title")
_CODE_SUFFIXES = ("", "_code", "_id")


def _same_columns(
    rows: list[dict[Path, Scalar]], columns: Mapping[Path, None]
) -> dict[str, Scalar]:
    """Columns other than values that hold one non-empty value in every row."""
    same: dict[str, Scalar] = {}
    for c in columns:
        if c[-1] in _VALUE_KEYS:
            continue
        first = rows[0].get(c)
        if first not in (None, "") and all(r.get(c) == first for r in rows[1:]):
            same[".".join(c)] = first
    # A block whose every column is the same would hold no rows of its own.
    return {} if len(same) == len(columns) else same


def _label_columns(
    rows: list[dict[Path, Scalar]], columns: list[Path]
) -> dict[str, dict[str, Any]]:
    """Label columns that spell out a code column, as code-to-label maps.

    Kept only when the map is at most half as long as the rows, so it saves text.
    """
    names = {".".join(c): c for c in columns}
    labels: dict[str, dict[str, Any]] = {}
    for name, column in names.items():
        if column[-1] in _VALUE_KEYS:
            continue
        stem = next((name[: -len(s)] for s in _LABEL_SUFFIXES if name.endswith(s)), None)
        if not stem:
            continue
        code = next(
            (stem + s for s in _CODE_SUFFIXES if stem + s in names and stem + s != name), None
        )
        if code is None or code in labels:
            continue
        mapping: dict[str, Scalar] = {}
        for row in rows:
            key, label = _cell(row.get(names[code])), row.get(column)
            if key == "" or mapping.setdefault(key, label) != label:
                break
        else:
            if len(mapping) * 2 <= len(rows):
                labels[name] = {"of": code, "values": mapping}
    return labels


# ---- reading a brief result back ---------------------------------------------------


def _parse_cell(text: str) -> Scalar:
    if text == "":
        return None
    if _JSON_NUMBER.fullmatch(text):
        return json.loads(text)
    if text in ("true", "false"):
        return text == "true"
    return text


def csv_rows(block: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The rows of one CSV block: numbers as numbers, nested values nested again.

    An empty cell is left out of its row, except a `value`, which is null.
    """
    reader = csv.reader(io.StringIO(str(block.get("csv", ""))))
    header = next(reader, [])
    listed = block.get("columns")
    paths: list[Path] = (
        [tuple(str(k) for k in c) for c in listed]
        if isinstance(listed, list) and len(listed) == len(header)
        else [tuple(name.split(".")) for name in header]
    )
    same_block, labels_block = block.get("same"), block.get("labels")
    same: Mapping[str, Any] = same_block if isinstance(same_block, Mapping) else {}
    labels: Mapping[str, Any] = labels_block if isinstance(labels_block, Mapping) else {}
    rows = []
    for record in reader:
        row: dict[str, Any] = {}
        texts = dict(zip(header, record, strict=False))
        cells: list[tuple[Path, Scalar]] = [
            (path, _parse_cell(text)) for path, text in zip(paths, record, strict=False)
        ]
        for name, spec in labels.items():
            if isinstance(spec, dict) and isinstance(spec.get("values"), dict):
                label = spec["values"].get(texts.get(str(spec.get("of")), ""))
                cells.append((tuple(name.split(".")), label))
        cells += [(tuple(name.split(".")), value) for name, value in same.items()]
        for path, value in cells:
            node = row
            for key in path[:-1]:
                node = node.setdefault(key, {})
            if value is not None or path[-1] in _VALUE_KEYS:
                node[path[-1]] = value
        rows.append(row)
    return rows


def is_csv_block(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and value.get("format") == "csv"
        and isinstance(value.get("csv"), str)
    )


def expand_tables(node: Any) -> Any:
    """`node` with every CSV block turned back into a list of row objects, and every
    `<list>_common` merged back into its list's items."""
    if is_csv_block(node):
        return csv_rows(node)
    if isinstance(node, dict):
        node = restore_common(node)
        return {k: expand_tables(v) for k, v in node.items()}
    if isinstance(node, list):
        return [expand_tables(v) for v in node]
    return node


def estimated_tokens(chars: int) -> int:
    """About four characters per token for JSON and CSV in English and French."""
    return (chars + 3) // 4
