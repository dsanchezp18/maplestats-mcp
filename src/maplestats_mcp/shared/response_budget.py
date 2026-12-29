"""One byte budget for every tool result, and fitness-for-use caveats in its provenance.

Modules bound their own rows (shared/limits.py), but each picks its own
cap and some tools had none: a whole-table call could still send
megabytes into a model's context. This middleware is the server-wide
last line. When a result's structured content serialises to more than
MAPLE_RESPONSE_MAX_BYTES (default 200,000), it keeps a prefix of the
largest lists (limits.trim_payload: only list lengths change, so the
result still matches the tool's output schema) and says in
provenance.limits what it cut and how to get the rest. A result within
the budget is returned untouched.

The budget is on what is sent. A brief or table result writes long row lists as
CSV, a fraction of the JSON, so its size is measured after that shaping: until
2026-12-28 the full JSON was measured, and ten series since 1995 kept 718 of
3,830 observations although the CSV form of all of them fit.

The same pass fills provenance.caveats from shared/fitness.py's rules
for the tool and arguments, so every module gets them without a change,
and then shapes the result for the call's `detail` argument (shared/brief.py:
brief by default, "full" for every field). The text content is rebuilt from
the structured content whenever either changes, so the two never disagree.
Calls a tool makes back into the server while it runs (reproduce_code,
reproduce_workbook) are neither trimmed nor shaped: they need every row
and field.
"""

from __future__ import annotations

import copy
import importlib
import logging
from collections.abc import Callable, Mapping, Sequence
from contextvars import ContextVar
from typing import Any

import pydantic_core
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools.base import ToolResult
from mcp.types import TextContent

from maplestats_mcp.shared import cache
from maplestats_mcp.shared.brief import DEFAULT_DETAIL, Detail, normalize_detail, shape
from maplestats_mcp.shared.brief import exempt as brief_exempt
from maplestats_mcp.shared.detail_usage import note_trimmed
from maplestats_mcp.shared.i18n import normalize_lang, pick
from maplestats_mcp.shared.limits import (
    Trimmed,
    join_limits,
    json_size,
    response_max_bytes,
    trim_payload,
)
from maplestats_mcp.shared.validation import call_arguments

logger = logging.getLogger("maplestats_mcp.response_budget")

# True while a budgeted call runs. reproduce_code and reproduce_workbook call the
# server again in-process (the context reaches that inner call); they need every
# row, and the outer call's own result is budgeted on the way out.
_inside_call: ContextVar[bool] = ContextVar("maplestats_budget_inside_call", default=False)

# The argument that picks a brief or full result. No tool takes it: this middleware
# removes it before the tool's arguments are validated.
DETAIL_ARGUMENT = "detail"
# Tools that read `detail` themselves, so this middleware leaves it in their arguments.
_OWN_DETAIL = frozenset({"call_tool", "search_tools"})

# Room left under the budget for the note and caveats added after trimming.
_RESERVE = 2_000

NotesFor = Callable[[str, Mapping[str, Any], str], list[str]]
_notes_for: NotesFor | None = None
_notes_loaded = False


def _fitness_rules() -> NotesFor | None:
    """shared.fitness.notes_for, imported once; None when the module is absent."""
    global _notes_for, _notes_loaded
    if not _notes_loaded:
        _notes_loaded = True
        # Imported by name: the rules module is optional, and a server without it
        # simply adds no caveats.
        try:
            module = importlib.import_module("maplestats_mcp.shared.fitness")
        except ImportError:
            module = None
        _notes_for = getattr(module, "notes_for", None)
    return _notes_for


def caveats_for(tool: str, arguments: Mapping[str, Any], lang: str) -> list[str]:
    """The fitness-for-use notes for this call, [] when no rule applies or none exist."""
    rules = _fitness_rules()
    if rules is None:
        return []
    try:
        return [str(note) for note in rules(tool, arguments, lang) if note]
    except Exception:
        # A broken rule must not fail a data call that otherwise succeeded.
        logger.exception("fitness rules failed for %s", tool)
        return []


def result_product_ids(payload: dict[str, Any]) -> list[int]:
    """StatCan product ids a result states: its own `product_id` and its series'."""
    inner = payload.get("result")
    body: dict[str, Any] = inner if isinstance(inner, dict) else payload
    items = [body, *(s for s in body.get("series", []) or [] if isinstance(s, dict))]
    found = [item.get("product_id") for item in items]
    # SDMX results name the table as dataflow DF_<productId>.
    flow = body.get("dataflow_id")
    if isinstance(flow, str) and flow.startswith("DF_") and flow[3:].isdigit():
        found.append(int(flow[3:]))
    # statcan_indicators names each indicator's table as source_table ("14100287"):
    # without it an LFS headline got no sampling-variability caveat (2026-11-30).
    for item in body.get("indicators", []) or []:
        table = item.get("source_table") if isinstance(item, dict) else None
        if isinstance(table, str) and len(table) == 8 and table.isdigit():
            found.append(int(table))
    return sorted({p for p in found if isinstance(p, int) and not isinstance(p, bool)})


def _provenance(payload: dict[str, Any]) -> dict[str, Any] | None:
    found = payload.get("provenance")
    if isinstance(found, dict):
        return found
    # A tool whose output schema FastMCP wraps under "result".
    inner = payload.get("result")
    if isinstance(inner, dict) and isinstance(inner.get("provenance"), dict):
        return inner["provenance"]
    return None


def _per_series_note(item: Trimmed, lang: str) -> str:
    """What was kept of a flat table that lists several series one after the other."""
    kept, total = item.kept, item.total
    if lang == "en":
        counts = f"({kept:,} of {total:,} items in `{item.pattern}`)"
        if item.per_series:
            return (
                f"at most the {item.per_series:,} most recent rows of each of the "
                f"{item.series_total:,} series {counts}"
            )
        return (
            f"the latest row of the first {item.series_kept:,} of {item.series_total:,} series "
            f"{counts}; the other {item.series_total - item.series_kept:,} series have no row here"
        )

    def number(n: int | None) -> str:
        return f"{n or 0:,}".replace(",", " ")

    counts = f"({number(kept)} éléments sur {number(total)} de `{item.pattern}`)"
    if item.per_series:
        return (
            f"au plus les {number(item.per_series)} lignes les plus récentes de chacune des "
            f"{number(item.series_total)} séries {counts}"
        )
    return (
        f"la dernière ligne des {number(item.series_kept)} premières séries sur "
        f"{number(item.series_total)} {counts} ; les "
        f"{number(item.series_total - item.series_kept)} autres séries n'ont aucune ligne ici"
    )


def trim_note(trimmed: list[Trimmed], max_bytes: int, tool: str, lang: str) -> str:
    """One sentence on what the budget cut and how to get the rest."""
    parts_en: list[str] = []
    parts_fr: list[str] = []
    for item in trimmed:
        each_en = " (across all of them)" if item.lists > 1 else ""
        each_fr = " (toutes listes confondues)" if item.lists > 1 else ""
        if item.per_series is not None:
            parts_en.append(_per_series_note(item, "en"))
            parts_fr.append(_per_series_note(item, "fr"))
            continue
        which = "most recent" if item.latest else "first"
        parts_en.append(
            f"the {which} {item.kept:,} of {item.total:,} items in `{item.pattern}`{each_en}"
        )
        kept_fr = f"{item.kept:,}".replace(",", " ")
        total_fr = f"{item.total:,}".replace(",", " ")
        items_fr = (
            f"{kept_fr} éléments les plus récents"
            if item.latest
            else f"{kept_fr} premiers éléments"
        )
        parts_fr.append(f"les {items_fr} sur {total_fr} de `{item.pattern}`{each_fr}")
    budget_fr = f"{max_bytes:,}".replace(",", " ")
    return pick(
        lang,
        f"Trimmed to fit MapleStats' {max_bytes:,}-byte response budget: kept "
        + "; ".join(parts_en)
        + ". For the rest, narrow the arguments (fewer series or members, a shorter "
        "period, a filter or a smaller limit), use the source's download tool "
        "(e.g. wds_get_full_table_download for a whole StatCan table), or call "
        f"reproduce_code with tool_name={tool!r} and these arguments for a script that "
        "fetches everything.",
        f"Réponse réduite au budget de {budget_fr} octets de MapleStats : seuls "
        + " ; ".join(parts_fr)
        + " sont conservés. Pour le reste, restreignez les arguments (moins de séries ou "
        "de membres, une période plus courte, un filtre ou une limite plus petite), "
        "utilisez l'outil de téléchargement de la source (par exemple "
        "wds_get_full_table_download pour un tableau entier de Statistique Canada), ou "
        f"appelez reproduce_code avec tool_name={tool!r} et ces arguments pour obtenir un "
        "script qui récupère tout.",
    )


def _sent_bytes(
    result: ToolResult,
    payload: dict[str, Any],
    tool: str,
    detail: Detail,
    arguments: Mapping[str, Any],
) -> int:
    """Bytes of the text `payload` goes out as, once shaped for `detail`."""
    lang = normalize_lang(str(arguments.get("lang", "en")))
    shaped = apply_detail(with_payload(result, payload), tool, detail, lang, arguments)
    block = shaped.content[0]
    return len(block.text.encode()) if isinstance(block, TextContent) else 0


def _trim(
    payload: dict[str, Any], max_bytes: int, budget: int, tool: str, lang: str
) -> list[Trimmed]:
    """Trim `payload` in place to `budget` bytes of JSON and say so in its provenance.

    The note names `max_bytes`, the budget on what is sent.
    """
    trimmed = trim_payload(payload, budget, reserve=_RESERVE)
    provenance = _provenance(payload)
    if trimmed and provenance is not None:
        note = trim_note(trimmed, max_bytes, tool, lang)
        provenance["limits"] = join_limits(provenance.get("limits"), note)
    return trimmed


def _trim_as_sent(
    result: ToolResult,
    payload: dict[str, Any],
    max_bytes: int,
    tool: str,
    detail: Detail,
    arguments: Mapping[str, Any],
) -> tuple[dict[str, Any], list[Trimmed]]:
    """`payload` cut only as far as its brief or table form needs to fit `max_bytes`.

    The rows are cut from the full payload (so the note counts them), to a JSON
    size scaled by how much smaller the shaped form is. A scale that does not get
    there falls back to `max_bytes` of JSON, the cut a full result gets.
    """
    sent = _sent_bytes(result, payload, tool, detail, arguments)
    if sent <= max_bytes:
        return payload, []
    lang = normalize_lang(str(arguments.get("lang", "en")))
    target = max_bytes - _RESERVE
    budget = json_size(payload)
    for _ in range(3):
        budget = max(max_bytes, int(budget * target / sent * 0.98))
        if budget == max_bytes:
            break
        trial = copy.deepcopy(payload)
        trimmed = _trim(trial, max_bytes, budget, tool, lang)
        sent = _sent_bytes(result, trial, tool, detail, arguments)
        if sent <= target:
            return trial, trimmed
    return payload, _trim(payload, max_bytes, max_bytes, tool, lang)


def apply_budget(
    result: ToolResult,
    tool: str,
    arguments: Mapping[str, Any],
    max_bytes: int,
    detail: Detail = "full",
) -> ToolResult:
    """`result` with its caveats filled and its lists trimmed to `max_bytes`.

    `detail` is the shape the result goes out in (apply_detail, run after this):
    the budget is on that form. Returns `result` itself when nothing changes. Only a result whose
    content is the one text block FastMCP writes from the structured
    content is changed; anything else (an error, an image, a tool that
    builds its own content) passes through.
    """
    payload = result.structured_content
    if result.is_error or not isinstance(payload, dict):
        return result
    if len(result.content) != 1 or not isinstance(result.content[0], TextContent):
        return result
    lang = normalize_lang(str(arguments.get("lang", "en")))
    provenance = _provenance(payload)
    changed = False
    if provenance is not None:
        # A call by vector id names no table, so the result's own product ids
        # count too: without them wds_get_data_from_vectors got no table caveats.
        found = result_product_ids(payload)
        lookup = {**arguments, "_result_product_ids": found} if found else arguments
        notes = caveats_for(tool, lookup, lang)
        if notes:
            existing = provenance.get("caveats")
            current = [str(n) for n in existing] if isinstance(existing, list) else []
            provenance["caveats"] = list(dict.fromkeys([*current, *notes]))
            changed = True
    # The text block is the structured content serialised; its length is the
    # cheap first check, so a result within budget is never walked.
    if len(result.content[0].text.encode()) > max_bytes:
        if detail == "full" or brief_exempt(tool):
            trimmed = _trim(payload, max_bytes, max_bytes, tool, lang)
        else:
            payload, trimmed = _trim_as_sent(result, payload, max_bytes, tool, detail, arguments)
        if trimmed:
            changed = True
            note_trimmed()
            logger.info("trimmed %s to %d bytes: %s", tool, max_bytes, trimmed)
    if not changed:
        return result
    return with_payload(result, payload)


def with_payload(result: ToolResult, payload: dict[str, Any]) -> ToolResult:
    """`result` with `payload` as its structured content, and its text rebuilt from it."""
    # A wrapped result's text block is the bare value, not the {"result": ...} envelope.
    wrapped = ((result.meta or {}).get("fastmcp") or {}).get("wrap_result")
    body = payload.get("result") if wrapped else payload
    text = pydantic_core.to_json(body, fallback=str).decode()
    return ToolResult(
        content=[TextContent(type="text", text=text)],
        structured_content=payload,
        meta=result.meta,
    )


def add_caveats(result: ToolResult, notes: Sequence[str]) -> ToolResult:
    """`result` with `notes` added to its provenance caveats, after the ones already there.

    For a note about the call itself (call_tool read an alias as the real argument)
    rather than the data. Like apply_budget, only a result whose content is the one
    text block FastMCP writes from the structured content, and that has a provenance
    block, is changed (the text is rebuilt from it); anything else passes through.
    """
    payload = result.structured_content
    if not notes or result.is_error or not isinstance(payload, dict):
        return result
    if len(result.content) != 1 or not isinstance(result.content[0], TextContent):
        return result
    provenance = _provenance(payload)
    if provenance is None:
        return result
    existing = provenance.get("caveats")
    current = [str(n) for n in existing] if isinstance(existing, list) else []
    provenance["caveats"] = list(dict.fromkeys([*current, *notes]))
    return with_payload(result, payload)


def with_detail(arguments: Mapping[str, Any] | None, detail: str | None) -> dict[str, Any]:
    """The arguments call_tool passes on, with the `detail` the result is shaped for.

    call_tool's own `detail` wins, then one the caller put inside `arguments`, then
    the brief default.
    """
    passed = dict(arguments or {})
    if detail is not None:
        passed[DETAIL_ARGUMENT] = detail
    else:
        passed.setdefault(DETAIL_ARGUMENT, DEFAULT_DETAIL)
    return passed


def _take_detail(context: MiddlewareContext) -> tuple[MiddlewareContext, Detail]:
    """The call without its `detail` argument (no tool takes one), and that detail.

    Brief is the default through call_tool, which every model call goes through
    (server.py adds it). A tool called directly by name answers in full unless asked:
    a client that lists the tool checks the result against its output schema, which
    a brief result (CSV text in place of a list) does not match.
    """
    message = context.message
    arguments = getattr(message, "arguments", None)
    if not isinstance(arguments, dict) or DETAIL_ARGUMENT not in arguments:
        return context, "full"
    rest = {k: v for k, v in arguments.items() if k != DETAIL_ARGUMENT}
    detail = normalize_detail(arguments[DETAIL_ARGUMENT])
    return context.copy(message=message.model_copy(update={"arguments": rest})), detail


def apply_detail(
    result: ToolResult,
    tool: str,
    detail: Detail,
    lang: str,
    arguments: Mapping[str, Any] | None = None,
) -> ToolResult:
    """`result` shaped for `detail` (shared/brief.py); itself when nothing changes.

    Like apply_budget, only a result whose content is the one text block FastMCP
    writes from the structured content is shaped, and the text is rebuilt from the
    shaped content so the two agree.
    """
    payload = result.structured_content
    if result.is_error or not isinstance(payload, dict) or brief_exempt(tool):
        return result
    if len(result.content) != 1 or not isinstance(result.content[0], TextContent):
        return result
    wrapped = bool(((result.meta or {}).get("fastmcp") or {}).get("wrap_result"))
    shaped = shape(payload, detail, lang, wrapped=wrapped, tool=tool, arguments=arguments)
    if shaped is None:
        return result
    return with_payload(result, shaped)


class ResponseBudgetMiddleware(Middleware):
    """Trim every tool result to the response budget, add its fitness caveats, and
    shape it for the call's `detail` (brief by default)."""

    def __init__(self, max_bytes: int | None = None) -> None:
        self.max_bytes = max_bytes if max_bytes is not None else response_max_bytes()

    async def on_call_tool(self, context: MiddlewareContext, call_next: CallNext) -> Any:
        # The call_tool meta-tool runs its target through this middleware again;
        # the target's own pass does the work, once. call_tool takes `detail` itself
        # and passes it on in the target's arguments (server.py). search_tools takes
        # its own `detail` (a one-line or a full definition of each tool found).
        if getattr(context.message, "name", None) in _OWN_DETAIL:
            return await call_next(context)
        context, detail = _take_detail(context)
        if _inside_call.get():
            return await call_next(context)
        token = _inside_call.set(True)
        try:
            with cache.watching_last_good() as last_good:
                result = await call_next(context)
        finally:
            _inside_call.reset(token)
        if not isinstance(result, ToolResult):
            return result
        tool, arguments = call_arguments(context)
        budgeted = apply_budget(result, tool, arguments, self.max_bytes, detail)
        lang = normalize_lang(str(arguments.get("lang", "en")))
        if last_good:
            # A refresh met a bot check and the cache served its last good copy.
            budgeted = add_caveats(budgeted, [cache.last_good_note(last_good, lang)])
        return apply_detail(budgeted, tool, detail, lang, arguments)
