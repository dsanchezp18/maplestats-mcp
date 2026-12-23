"""Reads sema-lmes.xml into plain records.

Checked live 2026-12-23 on the file of 2026-12-14 (5,830 records):

- `<data-set>` holds `<record>` elements, each a flat list of text elements with bilingual
  names (`Country-Pays`, `LastName-NomDeFamille`, ...). An element is left out when the
  record has no value; there are no attributes and nothing is nested.
- No field says what a record is. A record with `ShipIMONumber` is a ship (731, all under
  Russia's Schedule 1.1), any other with `EntityOrShip` an entity (1,542), the rest people
  (3,557). None has both an entity name and a person's name.
- `Country-Pays` is the regulation, not a nationality: 'Russia / Russie', 'Ukraine', but
  also 'Hamas Terrorist Attacks / Attaques terroristes du Hamas'. One record has
  'Moldova ' with a trailing space beside 40 'Moldova'.
- `TitleOrShipType` is 'English | French', with line breaks and stray spaces inside, or one
  text for both ('Brigadier').
- 149 people have no last name (or a blank one) and their whole name in `GivenName`.
- Dates of listing are all YYYY-MM-DD. Dates of birth are dates, years, or text ('1963 or
  1964', 'born in the early 1970s', 'Sep-99'), so they are returned as published.
- Fields carry no-break spaces, line breaks and padding ('9999999 ' IMO numbers).
"""

from __future__ import annotations

import re
from typing import Any

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import ParseError, fromstring

from maplestats_mcp.modules.gac_sanctions import match

# A record as a plain dict of strings and tuples, so shared/cache.py can size it.
Record = dict[str, Any]
_FIELDS = {
    "Country": "country",
    "LastName": "last",
    "GivenName": "given",
    "EntityOrShip": "entity",
    "Aliases": "aliases",
    "TitleOrShipType": "title",
    "ShipIMONumber": "imo",
    "DateOfBirthOrShipBuildDate": "date",
    "Schedule": "schedule",
    "Item": "item",
    "DateOfListing": "listed",
}
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


class NotTheList(ValueError):
    """The body is not a readable copy of the list (a web page, cut-off XML, a DTD)."""


def _clean(text: str | None) -> str:
    return " ".join((text or "").split())


def _bilingual(text: str, separator: str) -> tuple[str, str]:
    """(English, French) of 'English / French'; the same text twice when there is one."""
    english, _, french = text.partition(separator)
    return english.strip(), french.strip() or english.strip()


def _record(element: Any) -> Record | None:
    values = dict.fromkeys(_FIELDS.values(), "")
    for child in element:
        field = _FIELDS.get(str(child.tag).split("-")[0])
        if field:
            values[field] = _clean(child.text)
    person = ", ".join(part for part in (values["last"], values["given"]) if part)
    name = values["entity"] or person
    if not name or not values["country"]:
        return None
    if values["imo"]:
        kind = "ship"
    elif values["entity"]:
        # A ship GAC lists before it has an IMO number would still carry a ship type.
        kind = "ship" if values["title"] else "entity"
    else:
        kind = "person"
    variants = (
        match.entity_variants(values["entity"])
        if values["entity"]
        else match.person_variants(values["last"], values["given"])
    )
    return {
        "name": name,
        "kind": kind,
        "country": _bilingual(values["country"], " / "),
        "title": _bilingual(values["title"], "|"),
        "aliases": values["aliases"],
        "imo": re.sub(r"\D", "", values["imo"]),
        "date": values["date"],
        "schedule": values["schedule"],
        "item": values["item"],
        "listed": values["listed"] if _ISO_DATE.fullmatch(values["listed"]) else "",
        "variants": variants + match.alias_variants(values["aliases"], person=kind == "person"),
    }


def parse_list(body: bytes) -> list[Record]:
    """Every record with a name and a regulation, in the file's order."""
    try:
        root = fromstring(body)
    except (ParseError, DefusedXmlException) as exc:
        raise NotTheList(type(exc).__name__) from exc
    if root.tag != "data-set":
        raise NotTheList(f"root element <{root.tag}>")
    elements = root.findall("record")
    records = [record for record in map(_record, elements) if record]
    # A renamed field would leave records without a name: a search over what is left would
    # answer "no match" for people who are on the list.
    if not records or len(records) < 0.99 * len(elements):
        raise NotTheList(f"{len(records)} of {len(elements)} records have a name")
    return records
