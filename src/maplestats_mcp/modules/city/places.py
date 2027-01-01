"""Turn a city's name into its municipality and its metropolitan area.

Names repeat across Canada (Hamilton is a city and a township in Ontario; eight municipalities
have Richmond in their name), so a guess is never silent: the choice is explained in the
city's note, and a name with no clear answer is refused with the candidates.
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from maplestats_mcp.modules.city import constants
from maplestats_mcp.shared.errors import InvalidInput, NotFound
from maplestats_mcp.shared.fr_typography import lang_error
from maplestats_mcp.shared.i18n import pick
from maplestats_mcp.shared.json_utils import list_or_empty
from maplestats_mcp.shared.place_names import fold_name

Member = dict[str, Any]
_TYPE = re.compile(r"\s*\(([^()]*)\)")
_LARGE = "Census subdivisions with 5,000-plus"


def key(text: str) -> str:
    """A name as compared: no accents, case, dots or hyphens, and Saint written St."""
    plain = fold_name(text).replace(".", "").replace("'", "").replace("\u2019", "")
    plain = re.sub(r"\bsaint\b", "st", plain)
    plain = re.sub(r"\bsainte\b", "ste", plain)
    return " ".join(plain.split())


@dataclass(frozen=True)
class Place:
    """A municipality, CMA or CA as the population tables list it."""

    code: str
    kind: str  # CY, T, RM...; CMA or CA
    province: str  # English; "Ontario/Quebec" for Ottawa - Gatineau
    label: str  # in the call's language, with its type
    short: str  # the label without the type
    names: frozenset[str]  # keys it answers to
    large: bool = True


@dataclass(frozen=True)
class City:
    label: str
    municipality: Place | None
    metro: Place | None
    note: str | None = None


@dataclass
class Directory:
    municipalities: dict[str, Place] = field(default_factory=dict)
    metros: dict[str, Place] = field(default_factory=dict)
    metro_of: dict[str, str] = field(default_factory=dict)  # municipality code -> metro code


def geography(metadata: dict[str, Any]) -> list[Member]:
    """The members of a table's first dimension that are still published."""
    first = min(list_or_empty(metadata, "dimension"), key=lambda d: int(d["dimensionPositionId"]))
    return [m for m in list_or_empty(first, "member") if not int(m.get("terminated") or 0)]


def level(member: Member) -> int | None:
    value = member.get("geoLevel")
    return None if value is None else int(value)


def _split(name: str) -> tuple[str, str, str]:
    """'Hamilton (TP), Ontario' -> ('Hamilton', 'TP', 'Ontario')."""
    head, _, province = name.rpartition(", ")
    types = _TYPE.findall(head)
    return _TYPE.sub("", head).strip(), types[-1] if types else "", province.strip()


def _place(member: Member, code: str, lang: str, large: bool = True) -> Place:
    english, french = str(member["memberNameEn"]), str(member["memberNameFr"])
    name, kind, province = _split(english)
    french_name = _split(french)[0]
    names = set()
    for text in (name, french_name):
        names.add(key(text))
        # "Greater Sudbury / Grand Sudbury", "Kitchener - Cambridge - Waterloo": the
        # spaces matter, "Guelph/Eramosa" and "Grand Falls-Windsor" are one name each.
        names.update(key(part) for part in re.split(r" / | - ", text))
    shown = french if lang == "fr" else english
    return Place(
        code=code,
        kind=kind,
        province=province,
        label=shown,
        short=", ".join(p for p in _split(shown)[::2] if p),
        names=frozenset(names),
        large=large,
    )


def build(
    municipalities: dict[str, Any], metros: dict[str, Any], membership: dict[str, Any], lang: str
) -> Directory:
    directory = Directory()
    members = geography(municipalities)
    large = {int(m["memberId"]) for m in members if str(m["memberNameEn"]).startswith(_LARGE)}
    for m in members:
        if level(m) == constants.GEO_MUNICIPALITY and (code := m.get("classificationCode")):
            directory.municipalities[code] = _place(
                m, code, lang, int(m.get("parentMemberId") or 0) in large
            )
    for m in geography(metros):
        if level(m) in (constants.GEO_CMA, constants.GEO_CA) and (
            code := m.get("classificationCode")
        ):
            directory.metros[code] = _place(m, code, lang)
    nodes = {int(m["memberId"]): m for m in geography(membership)}
    for m in nodes.values():
        if level(m) != constants.GEO_MUNICIPALITY:
            continue
        above = nodes.get(int(m.get("parentMemberId") or 0))
        while above is not None and level(above) not in (constants.GEO_CMA, constants.GEO_CA):
            above = nodes.get(int(above.get("parentMemberId") or 0))
        if above is not None:
            directory.metro_of[str(m["classificationCode"])] = str(above["classificationCode"])
    return directory


def _province(text: str) -> str | None:
    wanted = key(text)
    for name, others in constants.PROVINCES.items():
        if wanted == key(name) or wanted in others:
            return name
    return None


def _listed(places: Iterable[Place], limit: int = 6) -> str:
    return "; ".join(f"{p.label} [{p.code}]" for p in list(places)[:limit])


def _from_municipality(directory: Directory, place: Place, note: str | None = None) -> City:
    metro = directory.metros.get(directory.metro_of.get(place.code, ""))
    return City(place.short, place, metro, note)


def _others(lang: str, places: list[Place]) -> str | None:
    if not places:
        return None
    listed = _listed(places, 4)
    return pick(
        lang,
        f"Other municipalities share the name: {listed}. Pass a code to choose one.",
        f"D'autres municipalités portent ce nom : {listed}. Donnez un code pour en choisir une.",
    )


def find(directory: Directory, asked: str, lang: str) -> City:
    text = " ".join(asked.split())
    if text.isdigit():
        if place := directory.municipalities.get(text):
            return _from_municipality(directory, place)
        if metro := directory.metros.get(text):
            return City(metro.short, None, metro)
        raise lang_error(
            NotFound,
            lang,
            f"No municipality (7 digits) or metropolitan area (3 digits) has code {text}.",
            f"Aucune municipalité (7 chiffres) ni région métropolitaine (3 chiffres) n'a le "
            f"code {text}.",
        )
    province = None
    head, comma, tail = text.rpartition(",")
    if comma and (province := _province(tail)):
        text = head.strip()
    elif comma:
        raise lang_error(
            InvalidInput,
            lang,
            f"{tail.strip()!r} in {asked!r} is not a Canadian province or territory.",
            f"{tail.strip()!r} dans {asked!r} n'est ni une province ni un territoire du Canada.",
        )
    kinds = [k.upper() for k in _TYPE.findall(text)]
    wanted = key(re.sub(r"(?i)^(the )?city of |^ville de ", "", _TYPE.sub("", text)))
    wanted = constants.ALIASES.get(wanted, wanted)

    def matching(places: Iterable[Place]) -> list[Place]:
        return [
            p
            for p in places
            if wanted in p.names and (province is None or province in p.province.split("/"))
        ]

    towns = matching(directory.municipalities.values())
    metros = matching(directory.metros.values())
    if kinds and kinds[-1] in ("CMA", "CA", "RMR", "AR"):
        towns = []
    elif kinds:
        towns, metros = [t for t in towns if t.kind.upper() == kinds[-1]], []
    if len(metros) == 1:
        metro = metros[0]
        inside = [t for t in towns if directory.metro_of.get(t.code) == metro.code]
        others = [t for t in towns if t not in inside[:1]]
        if len(inside) == 1:
            return City(inside[0].short, inside[0], metro, _others(lang, others))
        return City(metro.short, None, metro, _others(lang, towns))
    if len(towns) == 1:
        return _from_municipality(directory, towns[0])
    # Richmond is a city of 200,000 in British Columbia and a village of 3,000 in Quebec.
    large = [t for t in towns if t.large]
    if len(large) == 1:
        others = [t for t in towns if t is not large[0]]
        return _from_municipality(directory, large[0], _others(lang, others))
    if towns or metros:
        listed = _listed([*metros, *towns])
        raise lang_error(
            InvalidInput,
            lang,
            f"{asked!r} could be several places: {listed}. Add the province, or pass the code.",
            f"{asked!r} peut désigner plusieurs endroits : {listed}. Ajoutez la province ou "
            "donnez le code.",
        )
    # "Sudbury" for Greater Sudbury.
    within = [
        m
        for m in directory.metros.values()
        if any(f" {wanted} " in f" {n} " for n in m.names)
        and (province is None or province in m.province.split("/"))
    ]
    if len(within) == 1:
        metro = within[0]
        inside = [
            t
            for t in directory.municipalities.values()
            if directory.metro_of.get(t.code) == metro.code and t.names & metro.names
        ]
        note = pick(
            lang,
            f"{asked!r} was read as {metro.short}.",
            f"{asked!r} a été lu comme {metro.short}.",
        )
        town = inside[0] if len(inside) == 1 else None
        return City((town or metro).short, town, metro, note)
    by_name = {
        n: p
        for p in (*directory.municipalities.values(), *directory.metros.values())
        if province is None or province in p.province.split("/")
        for n in p.names
    }
    close = [by_name[n] for n in difflib.get_close_matches(wanted, list(by_name), 4, 0.75)]
    hint = _listed(dict.fromkeys(close))
    raise lang_error(
        NotFound,
        lang,
        f"No Canadian municipality or metropolitan area is named {asked!r}."
        + (f" The closest: {hint}." if hint else ""),
        f"Aucune municipalité ni région métropolitaine du Canada ne s'appelle {asked!r}."
        + (f" Les plus proches : {hint}." if hint else ""),
    )


def metro_members(members: Iterable[Member]) -> dict[str, Member]:
    """A table's CMAs and CAs by 3-digit code, and its stand-alone municipalities by 7-digit one.

    The tables write the codes differently: St. John's is "001", "1" in the Labour Force
    Survey and "10001" (province, then CMA) in the crime table. A province's own code ("10")
    must not pass for a CMA's ("010" is Grand Falls-Windsor), so the level is checked too.
    """
    found: dict[str, Member] = {}
    parts: dict[str, Member] = {}
    for m in members:
        code, at = str(m.get("classificationCode") or ""), level(m)
        if at in (constants.GEO_CMA, constants.GEO_CA):
            found[code.zfill(3)] = m
        elif at == constants.GEO_UCR_CMA:
            # 24505 and 35505 are the Quebec and Ontario parts of 505.
            (found if len(code) == 3 else parts).setdefault(code[-3:], m)
        elif at == constants.GEO_MUNICIPALITY and len(code) == 7:
            found[code] = m
    return {**parts, **found}


def police_members(members: Iterable[Member], town: Place) -> list[Member]:
    """The police services that serve this municipality alone, by name: no code links them.

    "Peel Region (Mississauga/Brampton)" and "Waterloo Region (Kitchener)" cover several
    municipalities and are left out. The Ontario Provincial Police lists one municipality per
    contract ("Oxford (Tillsonburg)"), so there the name in parentheses counts.
    """
    names = set(town.names)
    names |= {
        f"{n} {w}" for n in town.names for w in constants.POLICE_TYPE_WORDS.get(town.kind, ())
    }
    found = []
    for m in members:
        name = str(m["memberNameEn"])
        code = str(m.get("classificationCode") or "")
        if level(m) != constants.GEO_POLICE or code[:2] != town.code[:2]:
            continue
        if ", municipal" not in name:
            continue
        head = name.split(", ")[0]
        inner = re.search(r"\(([^()/]+)\)\s*$", head)
        if key(head) in names or (
            inner and "Ontario Provincial Police" in name and key(inner[1]) in names
        ):
            found.append(m)
    return found
