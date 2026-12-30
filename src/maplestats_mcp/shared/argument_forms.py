"""Argument values written another way than the tool's schema asks, read as what they are.

invalid_input was over half of the hosted server's errors in the week to 2026-12-24 (901
of 1,660). /stats keeps no arguments, so which ones failed is not known, but the schemas
refused forms this server itself uses elsewhere: a citation says "Vector v41690973" and
wds_get_series_info wants 41690973; wds_ tools take a table number as a whole number and
calc_ tools only as text; one coordinate had to come in a list of one.

Each reading below changes the form of a value and never what it says, so nothing is
reported. A value that could mean two things is left for validation to refuse:

- "v41690973" for a parameter that takes whole numbers only and is named for vectors;
- a single value where only a list is accepted, or one member name where
  wds_query_table's `members` wants a list of them;
- a whole number where only text is accepted, for the names in _NUMBERS_AS_TEXT. A
  tariff item or an occupation code is refused as a number: 0401 can only arrive as
  401, which is another product (review of 2026-12-25);
- a list sent as text, '["FXUSDCAD"]'.

shared/argument_aliases.py is the same idea for argument names.
"""

from __future__ import annotations

import json
import re
from calendar import monthrange
from collections.abc import Mapping
from datetime import date
from typing import Any

from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext

_VECTOR = re.compile(r"[vV](\d{1,12})")
# Text parameters whose codes never start with a zero, so a number says the same.
_NUMBERS_AS_TEXT = frozenset(
    {
        "product_id",
        "characteristic_codes",
        "geography_codes",
        "geography_id",
        "draw_number",
        "election_id",
        "province_id",
    }
)


def vector_number(value: Any) -> Any:
    """41690973 for "v41690973" (or "V..."); any other value as it is."""
    if isinstance(value, str) and (match := _VECTOR.fullmatch(value.strip())):
        return int(match[1])
    return value


def _is_whole(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _options(schema: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """The alternatives a parameter accepts, less null."""
    options = schema.get("anyOf") or [schema]
    return [option for option in options if option.get("type") != "null"]


def read_form(name: str, schema: Mapping[str, Any], value: Any) -> Any:
    """`value` in the form `schema` accepts, when it is only the form that differs."""
    options = _options(schema)
    types = {option.get("type") for option in options}
    # A $ref or an untyped alternative: the model behind it reads its own forms.
    if None in types or value is None or len(options) != 1:
        return value
    option = options[0]
    kind = option["type"]
    if kind == "integer" and "vector" in name:
        return vector_number(value)
    if kind == "string" and name in _NUMBERS_AS_TEXT and "enum" not in option and _is_whole(value):
        return str(value)
    if kind == "array":
        item = option.get("items") or {}
        if item.get("type") not in ("string", "integer"):
            return value
        if isinstance(value, str) and value.lstrip().startswith("["):
            try:
                value = json.loads(value)
            except ValueError:
                return value
        if _is_whole(value) or isinstance(value, str):
            # "a, b" may be two values or one name with a comma in it.
            if isinstance(value, str) and ("," in value or not value.strip()):
                return value
            value = [value]
        if isinstance(value, list):
            return [read_form(name, item, entry) for entry in value]
        return value
    if kind == "object" and isinstance(value, dict):
        inner = option.get("additionalProperties")
        if isinstance(inner, dict) and inner.get("type") == "array":
            # {"Geography": "Alberta"}: a member name may hold a comma, and is one name.
            # Elsewhere (a microdata filter's codes) "24,35" is two values: left to refuse.
            return {
                key: [v] if isinstance(v, str) and (name == "members" or "," not in v) else v
                for key, v in value.items()
            }
    return value


def read_forms(parameters: Mapping[str, Any], arguments: dict[str, Any]) -> dict[str, Any]:
    """`arguments` with every value read_form changes; the same object when none is."""
    properties = parameters.get("properties") or {}
    changed = {
        name: read
        for name, value in arguments.items()
        if name in properties
        and (read := read_form(name, properties[name], value)) is not value
        and read != value
    }
    return {**arguments, **changed} if changed else arguments


def read_tool_forms(tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Read source-specific values only where their meaning is established."""
    changed: dict[str, Any] = {}
    if tool in {"boc_get_observations", "boc_get_group_observations"}:
        for name in ("start_date", "end_date"):
            value = arguments.get(name)
            if not isinstance(value, str) or not re.fullmatch(r"\d{4}(?:-\d{2})?", value):
                continue
            parts = value.split("-")
            year = int(parts[0])
            month = int(parts[1]) if len(parts) == 2 else (1 if name == "start_date" else 12)
            try:
                day = 1 if name == "start_date" else monthrange(year, month)[1]
                changed[name] = date(year, month, day).isoformat()
            except ValueError:
                continue
    if tool.startswith("ckan_"):
        portal = arguments.get("portal")
        aliases = {
            "ontario": "on",
            "british columbia": "bc",
            "alberta": "ab",
            "quebec": "qc",
            "northwest territories": "nt",
        }
        if isinstance(portal, str) and portal.strip().casefold() in aliases:
            changed["portal"] = aliases[portal.strip().casefold()]
    return {**arguments, **changed} if changed else arguments


class ArgumentFormMiddleware(Middleware):
    """Read each tool's arguments with read_forms before they are validated.

    A call through call_tool passes here twice: call_tool's own arguments have nothing to
    read, and its target's are read on the inner call.
    """

    async def on_call_tool(self, context: MiddlewareContext, call_next: CallNext) -> Any:
        message = context.message
        arguments = getattr(message, "arguments", None)
        server = context.fastmcp_context.fastmcp if context.fastmcp_context else None
        if server is None or not arguments:
            return await call_next(context)
        tool = await server.get_tool(message.name)
        if tool is None:
            return await call_next(context)
        read = read_forms(tool.parameters, arguments)
        read = read_tool_forms(tool.name, read)
        if read is arguments:
            return await call_next(context)
        return await call_next(context.copy(message=message.model_copy(update={"arguments": read})))
