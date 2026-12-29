"""Coordinates of a table from member names, so one call replaces search, metadata, data.

The rule is that nothing is guessed. A dimension the caller does not name is filled
only when it has one member, one top-level member that reads as a total and holds
every other member ("Total - Gender"), or a headline convention that the table's own
member names leave no doubt about (the LFS dimensions have no parent total):

- industry: "Total, all industries", when the only members beside it are unclassified;
- age: "All ages", or the "N years and over" no other age member starts below;
- "Estimate", when every other member is a measure of its error;
- "Seasonally adjusted", on a monthly table whose other members are only unadjusted
  or trend-cycle.

Every filled choice is reported to the caller, and a named one always wins. Any other
unnamed dimension, and any name that matches two members (two places called the
same), is refused with the choices, all unnamed dimensions at once so that one retry
is enough.
"""

from __future__ import annotations

import itertools
import json
import math
import re
from collections.abc import Mapping, Sequence
from typing import Any

from maplestats_mcp.modules.statcan.wds import client, constants
from maplestats_mcp.shared.errors import InvalidInput
from maplestats_mcp.shared.json_utils import list_or_empty

Members = Mapping[str, str | int | Sequence[str | int]]

_TOTAL = re.compile(r"^(total\b|all[ -]|both )", re.IGNORECASE)
_AGES = re.compile(r"^(?:total, )?(\d+)(?: to \d+)? years?( and over)?$")
_ERROR_MEASURE = re.compile(
    r"standard error|margin of error|confidence interval|coefficient of variation"
)
_ADJUSTMENTS = {"seasonally adjusted", "unadjusted", "not seasonally adjusted", "trend-cycle"}
_MONTHLY = 6
# Choices shown per dimension in a refusal.
_SHOWN = 12


def _dimensions(cube: Mapping[str, Any]) -> list[dict[str, Any]]:
    return sorted(
        list_or_empty(dict(cube), "dimension"), key=lambda d: int(d["dimensionPositionId"])
    )


def _labels(member: Mapping[str, Any]) -> set[str]:
    names = [str(member.get(k) or "").strip() for k in ("memberNameEn", "memberNameFr")]
    if code := str(member.get("classificationCode") or "").strip():
        names += [f"{name} [{code}]" for name in names]
    return {name.lower() for name in names}


def _headline(
    dimension: str, members: Sequence[Mapping[str, Any]], frequency: int
) -> Mapping[str, Any] | None:
    """The member a headline figure uses, when the names leave only one reading."""
    named = {str(m.get("memberNameEn") or "").strip().lower(): m for m in members}
    roots = {n for n, m in named.items() if m.get("parentMemberId") in (None, 0, "")}
    if "total, all industries" in roots and all(
        n.startswith("unclassified") for n in roots - {"total, all industries"}
    ):
        return named["total, all industries"]
    if dimension.lower() in ("age", "age group"):
        if "all ages" in named:
            return named["all ages"]
        ages = {name: _AGES.match(name) for name in named}
        if all(ages.values()):
            youngest = min(int(a[1]) for a in ages.values() if a)
            widest = [n for n, a in ages.items() if a and a[2] and int(a[1]) == youngest]
            if len(widest) == 1:
                return named[widest[0]]
        return None
    if "estimate" in named and all(_ERROR_MEASURE.search(n) for n in named if n != "estimate"):
        return named["estimate"]
    if frequency == _MONTHLY and "seasonally adjusted" in named and set(named) <= _ADJUSTMENTS:
        return named["seasonally adjusted"]
    return None


def _default(members: Sequence[Mapping[str, Any]]) -> Mapping[str, Any] | None:
    """The only member, or the one total every other member sits under."""
    if len(members) == 1:
        return members[0]
    roots = [m for m in members if m.get("parentMemberId") in (None, 0, "")]
    if len(roots) == 1 and _TOTAL.match(str(roots[0].get("memberNameEn") or "")):
        return roots[0]
    return None


def _choices(position: int, name: str, members: Sequence[Mapping[str, Any]]) -> str:
    ordered = sorted(members, key=lambda m: m.get("parentMemberId") is not None)
    shown = ", ".join(
        json.dumps(str(m.get("memberNameEn")), ensure_ascii=False) for m in ordered[:_SHOWN]
    )
    more = (
        f", ... ({len(members)} members; wds_get_cube_metadata(dimension={position}, "
        "member_query=...) finds the others)"
        if len(members) > _SHOWN
        else ""
    )
    return f"{name}: {shown}{more}"


async def coordinates_for(pid: int, members: Members) -> tuple[list[str], list[str]]:
    """(coordinates asked for, "Dimension = member" for each one filled for the caller)."""
    cube, _ = await client.cube_metadata_raw(pid)
    asked = {
        str(key): [str(v) for v in (value if isinstance(value, list | tuple) else [value])]
        for key, value in members.items()
    }
    asked = client.canonical_members(cube, {k: v for k, v in asked.items() if v}) or {}
    # Refuses an unknown dimension or member, with the closest names.
    client._kept_members(cube, asked)
    by_name = {str(k).strip().lower(): v for k, v in asked.items()}

    chosen: list[list[str]] = []
    defaulted: list[str] = []
    unresolved: list[str] = []
    for dimension in _dimensions(cube):
        position = int(dimension["dimensionPositionId"])
        name = str(dimension.get("dimensionNameEn") or "")
        every = list_or_empty(dimension, "member")
        values = by_name.get(name.strip().lower()) or by_name.get(
            str(dimension.get("dimensionNameFr") or "").strip().lower()
        )
        if not values:
            total = _default(every) or _headline(name, every, int(cube.get("frequencyCode") or 0))
            if total is None:
                unresolved.append(_choices(position, name, every))
                chosen.append([])
                continue
            chosen.append([str(total["memberId"])])
            if len(every) > 1:
                french = dimension.get("dimensionNameFr") or name
                member = total.get("memberNameEn")
                defaulted.append(
                    client._m(
                        f"{name} = {member}",
                        f"{french} = {total.get('memberNameFr') or member}",
                    )
                )
            continue
        ids: list[str] = []
        for value in values:
            text = value.strip().lower()
            found = [m for m in every if text in _labels(m)] or [
                m for m in every if text == str(m.get("memberId"))
            ]
            if len(found) > 1:
                parents = {m.get("memberId"): m.get("memberNameEn") for m in every}
                listed = "; ".join(
                    f"member id {m['memberId']} (under {parents.get(m.get('parentMemberId'))})"
                    for m in found[:_SHOWN]
                )
                raise InvalidInput(
                    client._m(
                        f"members: {value!r} names {len(found)} members of {name!r}: {listed}. "
                        "Fix: pass the member id instead of the name.",
                        f"members : {value!r} désigne {len(found)} membres de {name!r} : "
                        f"{listed}. Solution : passez l'identifiant du membre au lieu du nom.",
                    )
                )
            ids.extend(str(m["memberId"]) for m in found)
        chosen.append(list(dict.fromkeys(ids)))

    if unresolved:
        listed = " | ".join(unresolved)
        raise InvalidInput(
            client._m(
                f"Table {pid} needs one member named for: {listed}. Fix: add each to "
                '`members` ({"<dimension>": "<member>"}); nothing was guessed.',
                f"Le tableau {pid} exige un membre nommé pour : {listed}. Solution : ajoutez "
                'chacun à `members` ({"<dimension>": "<membre>"}) ; rien n\'a été deviné.',
            )
        )
    count = math.prod(len(c) for c in chosen)
    if count > constants.WDS_MAX_LIST:
        raise InvalidInput(
            client._m(
                f"members asks for {count} series; one call takes {constants.WDS_MAX_LIST}. "
                "Fix: name fewer members, or use wds_query_table.",
                f"members demande {count} séries ; un appel en accepte {constants.WDS_MAX_LIST}. "
                "Solution : nommez moins de membres ou utilisez wds_query_table.",
            )
        )
    return [".".join(combo) for combo in itertools.product(*chosen)], defaulted
