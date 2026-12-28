"""Argument names a model often guesses, read as the real ones before a tool validates them.

Tools name the same idea differently (`series_names` on boc_get_observations,
`noc` on jobbank_get_wages, `rows` on ckan_search_datasets), and the first call
from a model that has not read the schema fails validation (issue #273: 5 of
about 30 first calls in one review session). The error names the field and
gives the schema, so each cost one more round trip, but a smaller model may
not recover.

call_tool reads a guessed name as the real one for the few cases below, and the
result says so (a caveat in its provenance), so the next call can use the real
name. Deliberately narrow:

- the table is per tool, never a global rename, and no tool's published
  signature changes (the latest-periods spellings of _LATEST_NAMES apply only to
  a tool that has exactly one of them);
- an alias is read only when the tool has no parameter of that name and does
  have the real one, so a tool that later gains a `limit` keeps it;
- a caller's own argument is never overridden: when both names are given
  nothing is mapped and validation reports them as it always did;
- a tool that is not in the table is untouched.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from typing import Any

from maplestats_mcp.shared.i18n import pick


@dataclass(frozen=True)
class Alias:
    """The real parameter a guessed name stands for."""

    real: str
    # The real parameter takes a list and the guess is often one bare string.
    as_list: bool = False


@dataclass(frozen=True)
class Mapped:
    """One alias read as its real argument in one call."""

    alias: str
    real: str
    wrapped: bool

    def note(self, lang: str | None) -> str:
        """The sentence that tells the caller which name to use next time."""
        en = f"Argument `{self.alias}` was read as `{self.real}`"
        fr = f"L'argument `{self.alias}` a été lu comme `{self.real}`"
        if self.wrapped:
            en += " (a single value was put in a list)"
            fr += " (une valeur unique a été placée dans une liste)"
        return pick(
            lang,
            f"{en}; use `{self.real}` next time. MapleStats reads only a few common "
            "alternative names, not every one.",
            f"{fr} ; utilisez `{self.real}` la prochaine fois. MapleStats ne reconnaît "
            "que quelques noms alternatifs courants, pas tous.",
        )


# Tool name -> guessed argument name -> the real one. Each entry was a real first-call
# failure (issue #273), or is the name this server's own results give the value; add one only for a guess that means exactly the real argument.
# `series` is the name of boc_get_observations' output field, `noc_code` of
# jobbank_get_wages', and `limit` is the row count on most other tools.
ARGUMENT_ALIASES: dict[str, dict[str, Alias]] = {
    "boc_get_observations": {"series": Alias("series_names", as_list=True)},
    "jobbank_get_wages": {"noc_code": Alias("noc")},
    "ckan_search_datasets": {"limit": Alias("rows")},
    # Not measured guesses: `table_id` and `vector_id` are what results call the value a
    # caller passes on, and the census search tools return one code each.
    "wds_get_cube_metadata": {"table_id": Alias("product_id")},
    "wds_get_data_from_cube_coord": {"table_id": Alias("product_id")},
    "wds_get_series_info": {"table_id": Alias("product_id")},
    "wds_get_data_from_vectors": {"vector_id": Alias("vector_ids", as_list=True)},
    "wds_query_table": {"table_id": Alias("product_id")},
    "calc_count_changes": {"start_date": Alias("start"), "end_date": Alias("end")},
    "ircc_monthly_query": {"dataset": Alias("table_id")},
    "phac_infobase_query": {"dataset": Alias("dataset_id")},
    "statcan_census_profile_get_data": {
        "geography_code": Alias("geography_codes", as_list=True),
        "characteristic_code": Alias("characteristic_codes", as_list=True),
    },
}


# "How many of the newest periods" is spelled four ways across the publishers' own APIs,
# which the tools keep; the server instructions name three of them together.
_LATEST_NAMES = ("latest_n", "last_n", "last_n_observations", "recent", "last")
_LATEST_GUESSES = ("periods", "n_periods", "last_n_periods", "latest")


def _latest_aliases(parameters: Collection[str], arguments: dict[str, Any]) -> dict[str, Alias]:
    """Another spelling of a tool's latest-periods argument, when it has exactly one."""
    real = [name for name in _LATEST_NAMES if name in parameters]
    if len(real) != 1:
        return {}
    return {
        name: Alias(real[0])
        for name in (*_LATEST_NAMES, *_LATEST_GUESSES)
        if name not in parameters and isinstance(arguments.get(name), int)
    }


def apply_aliases(
    tool: str, parameters: Collection[str], arguments: dict[str, Any] | None
) -> tuple[dict[str, Any] | None, list[Mapped]]:
    """`arguments` with the aliases of `tool` read as real names, and what was mapped.

    `parameters` are the tool's real parameter names. Returns `arguments` itself
    and no mappings when nothing applies; otherwise a new dict, in which a mapped
    argument keeps the position of the alias it replaces.
    """
    if not arguments:
        return arguments, []
    table = {**_latest_aliases(parameters, arguments), **ARGUMENT_ALIASES.get(tool, {})}
    # One coordinate list sent to the argument that takes one.
    if "coordinates" in parameters and isinstance(arguments.get("coordinate"), list):
        table["coordinate"] = Alias("coordinates")
    if not table:
        return arguments, []
    renames = {
        alias: spec
        for alias, spec in table.items()
        if alias in arguments
        and spec.real not in arguments
        and (alias not in parameters or alias == "coordinate")
        and spec.real in parameters
    }
    if not renames:
        return arguments, []
    mapped: list[Mapped] = []
    result: dict[str, Any] = {}
    for key, value in arguments.items():
        spec = renames.get(key)
        if spec is None:
            result[key] = value
            continue
        wrapped = spec.as_list and isinstance(value, str)
        result[spec.real] = [value] if wrapped else value
        mapped.append(Mapped(alias=key, real=spec.real, wrapped=wrapped))
    return result, mapped
