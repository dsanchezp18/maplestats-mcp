"""Individuals with significant control (ISC) of federal corporations, from ISED's bulk export.

Since 2024-01-22, corporations under the Canada Business Corporations Act (CBCA)
file their individuals with significant control with Corporations Canada. ISED's
API gateway now serves them in bulk, with each corporation's disclosures as
`controlStatements` in Open Ownership's Beneficial Ownership Data Standard
(BODS 0.4) shape. store.py keeps a local snapshot; this module reads one
corporation's statements into typed records.

NOT YET CHECKED LIVE: this module was written from Patrick Little's description
of the export (patlittle.github.io, 2026-12-13) and his explorer's field
mapping, before this project had a key. What a live run must confirm, in
scripts/smoke_test_ised_control.py: the key header's name, gzip versus
Content-Encoding, the four top-level field names, and how a relationship names
its parties. On that last point the explorer says relationships carry
`subject.description` and `interestedParty.description` that it "joins to their
source records", so this parser accepts, in order: a BODS 0.4 recordId string,
a BODS 0.2/0.3 `describedByPersonStatement`, and an unspecified record whose
description matches a person record's id or name or is an ISED no-disclosure
code (NO_INDIVIDUALS, PUBLIC_CORP, ...).

Lookup is by corporation number (or by business number, resolved through the
keyless ised_corporations lookup) only. There is deliberately no search by a
person's name: listing every corporation one individual controls is a profile
of that person, a step beyond the public registry page per corporation.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any, NoReturn

from maplestats_mcp import config
from maplestats_mcp.modules.ised.control import constants, store
from maplestats_mcp.modules.ised.control.schemas import (
    ControlInterest,
    CorporationControl,
    DisclosureNote,
    IndividualWithControl,
)
from maplestats_mcp.shared.envelope import make_provenance, raise_typed
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError
from maplestats_mcp.shared.executor import run_in_pool
from maplestats_mcp.shared.i18n import french_spacing

_TOOL = "ised_control:get_corporation_control"
_REASON_LABELS: dict[str, tuple[str, str]] = {
    reason: (en, fr) for reason, en, fr in constants.NO_DISCLOSURE_REASONS.values()
}


def _raise(exc_cls: type[ValueError], en: str, fr: str, lang: str) -> NoReturn:
    if lang == "fr":
        raise_typed(exc_cls, fr, "fr")
    raise exc_cls(en)


def _record_type(statement: dict[str, Any]) -> str | None:
    kind = statement.get("recordType") or statement.get("statementType")
    if kind in ("person", "personStatement"):
        return "person"
    if kind in ("relationship", "ownershipOrControlStatement"):
        return "relationship"
    if kind in ("entity", "entityStatement"):
        return "entity"
    return None


def _details(statement: dict[str, Any]) -> dict[str, Any]:
    # BODS 0.4 nests a record's fields under recordDetails; 0.2/0.3 had them at the top.
    details = statement.get("recordDetails")
    return details if isinstance(details, dict) else statement


def _person_name(statement: dict[str, Any]) -> str | None:
    names = _details(statement).get("names")
    if isinstance(names, list):
        for item in names:
            if isinstance(item, dict) and item.get("fullName"):
                return str(item["fullName"]).strip()
    return None


def _number(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _interest(raw: dict[str, Any]) -> ControlInterest:
    share_raw = raw.get("share")
    share: dict[str, Any] = share_raw if isinstance(share_raw, dict) else {}
    beneficial = raw.get("beneficialOwnershipOrControl")
    return ControlInterest(
        interest_type=raw.get("type"),
        direct_or_indirect=raw.get("directOrIndirect"),
        details=raw.get("details"),
        beneficial_ownership_or_control=beneficial if isinstance(beneficial, bool) else None,
        share_exact=_number(share.get("exact")),
        share_minimum=_number(share.get("minimum", share.get("exclusiveMinimum"))),
        share_maximum=_number(share.get("maximum", share.get("exclusiveMaximum"))),
        start_date=raw.get("startDate"),
        end_date=raw.get("endDate"),
    )


def _note(code: str | None, reason: str | None, lang: str) -> DisclosureNote:
    known = constants.NO_DISCLOSURE_REASONS.get(code or "")
    if known:
        reason = reason or known[0]
        en, fr = known[1], known[2]
    else:
        en, fr = _REASON_LABELS.get(
            reason or "", ("No named individual", "Aucun particulier nommé")
        )
    label = french_spacing(fr) if lang == "fr" else en
    return DisclosureNote(code=code, reason=reason, label=label)


def parse_statements(
    statements: list[dict[str, Any]], lang: str = "en"
) -> tuple[list[IndividualWithControl], list[DisclosureNote]]:
    """Group a corporation's relationship statements by the individual they name."""
    persons: dict[str, dict[str, Any]] = {}
    by_name: dict[str, str] = {}
    for statement in statements:
        if _record_type(statement) != "person":
            continue
        for key in (statement.get("recordId"), statement.get("statementId")):
            if isinstance(key, str) and key:
                persons[key] = statement
        name = _person_name(statement)
        record_key = statement.get("recordId") or statement.get("statementId")
        if name and isinstance(record_key, str):
            by_name.setdefault(name.casefold(), record_key)

    grouped: dict[str, IndividualWithControl] = {}
    notes: list[DisclosureNote] = []
    for statement in statements:
        if _record_type(statement) != "relationship":
            continue
        details = _details(statement)
        party = details.get("interestedParty")
        person: dict[str, Any] | None = None
        unspecified: dict[str, Any] | None = None
        if isinstance(party, str):
            person = persons.get(party)
        elif isinstance(party, dict):
            ref = party.get("describedByPersonStatement")
            if isinstance(ref, str):
                person = persons.get(ref)
            else:
                unspecified = party
                description = str(party.get("description") or "").strip()
                person = persons.get(description) or persons.get(
                    by_name.get(description.casefold(), "")
                )
        interests = [
            _interest(item) for item in details.get("interests") or [] if isinstance(item, dict)
        ]
        if person is None and unspecified is not None:
            code = str(unspecified.get("description") or "").strip().upper() or None
            reason = unspecified.get("reason")
            if code in constants.NO_DISCLOSURE_REASONS or (reason and not interests):
                notes.append(_note(code, reason, lang))
                continue
        if person is not None:
            key = str(person.get("recordId") or person.get("statementId") or id(person))
            name = _person_name(person)
            person_type = _details(person).get("personType")
        else:
            # A party this parser cannot tie to a person record: kept, unnamed,
            # rather than showing an internal reference as if it were a name.
            key = f"unresolved:{len(grouped)}"
            name, person_type = None, "unspecified"
        entry = grouped.get(key)
        if entry is None:
            entry = IndividualWithControl(name=name, person_type=person_type, current=False)
            grouped[key] = entry
        entry.interests.extend(interests)
        entry.current = any(item.end_date is None for item in entry.interests)
    return list(grouped.values()), notes


def _load(text: Any) -> list[dict[str, Any]]:
    if text is None:
        return []
    value = json.loads(text) if isinstance(text, str) else text
    if isinstance(value, dict):
        value = [value]
    if not isinstance(value, list):
        raise UpstreamError(f"{_TOOL}: controlStatements is not a list.")
    return [item for item in value if isinstance(item, dict)]


async def _corporation_number(query: str, lang: str) -> str:
    digits = "".join(ch for ch in query if ch.isdigit())
    if not query.strip() or not digits or any(ch.isalpha() for ch in query):
        _raise(
            InvalidInput,
            f"{_TOOL}: give a corporation number (e.g. 1057759-6) or a 9-digit business "
            f"number, got {query!r}. There is no search by name.",
            f"{_TOOL} : indiquez un numéro de société (p. ex. 1057759-6) ou un numéro "
            f"d'entreprise à 9 chiffres, reçu {query!r}. Il n'y a pas de recherche par nom.",
            lang,
        )
    if len(digits) == 9 and "-" not in query:
        # Corporation numbers have at most 8 digits; nine is a business number,
        # which the keyless lookup turns into the corporation's id.
        from maplestats_mcp.modules.ised.corporations import client as corporations

        detail = await corporations.get_corporation(digits, lang)
        digits = detail.corporation_id
    return digits.lstrip("0") or "0"


async def get_corporation_control(
    corporation_or_business_number: str, lang: str = "en", include_bods: bool = False
) -> CorporationControl:
    """The individuals with significant control a federal corporation has filed."""
    number = await _corporation_number(corporation_or_business_number, lang)
    had_snapshot = store.latest_snapshot() is not None
    snapshot = await store.local_snapshot()
    row = await run_in_pool(store.find, snapshot, number)
    if row is None:
        _raise(
            NotFound,
            f"{_TOOL}: corporation {number} is not in the bulk export of "
            f"{store.snapshot_date(snapshot)}.",
            f"{_TOOL} : la société {number} ne figure pas dans l'exportation en vrac du "
            f"{store.snapshot_date(snapshot)}.",
            lang,
        )
    statements = _load(row["statements"])
    individuals, notes = parse_statements(statements, lang)
    taken = store.snapshot_date(snapshot)
    days = config.get_ised_control_refresh_days()
    if lang == "fr":
        freshness = f"Exportation en vrac téléchargée le {taken}; renouvelée après {days:g} jours."
        limits = (
            "Les noms sont tels que déclarés : un même nom peut désigner des personnes "
            "différentes. Les détentions indirectes ne nomment pas les entités "
            "intermédiaires. Seules les sociétés régies par la LCSA déclarent ces "
            "particuliers (depuis le 22 janvier 2024, au dépôt du rapport annuel)."
        )
    else:
        freshness = f"Bulk export downloaded {taken}; refreshed after {days:g} days."
        limits = (
            "Names are as filed: one name can belong to different people. Indirect "
            "holdings do not name the intermediate entities. Only CBCA business "
            "corporations file these individuals (since 2024-01-22, with the annual return)."
        )
    return CorporationControl(
        corporation_number=number,
        legal_name=row["legal_name"],
        legislation=row["legislation"],
        snapshot_date=taken,
        individuals=individuals,
        notes=notes,
        bods_statements=statements if include_bods else None,
        registry_url=f"{constants.REGISTRY_PAGE_URL}{number}",
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=constants.BULK_URL,
            cached=had_snapshot,
            schema_name="ised_control.CorporationControl",
            as_of=datetime.fromisoformat(taken).replace(tzinfo=UTC),
            freshness=french_spacing(freshness) if lang == "fr" else freshness,
            limits=french_spacing(limits) if lang == "fr" else limits,
            lang=lang,
        ),
    )
