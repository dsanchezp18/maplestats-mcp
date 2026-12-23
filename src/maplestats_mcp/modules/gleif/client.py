"""HTTP client for GLEIF's LEI API (JSON:API), checked live 2026-12-23.

What the live answers showed:

1. A filter value has its own syntax: a comma means "or", a leading `!`, `<`, `>` or `=` is an
   operator and `..` a range. A name is cleaned of them, or "METRO, INC." would match every
   company with INC in its name.
2. `entity.legalAddress.region` is listed as a field but refused as a filter (HTTP 400);
   `entity.addresses.region` works and matches the legal or the headquarters address.
3. An unknown LEI answers HTTP 404 with an HTML page, not JSON.
4. A record's `relationships` say what is on file for each parent: `lei-record` and
   `relationship-record` when one is named, `reporting-exception` when the entity gave a
   reason instead, or no entry. Following them avoids asking for what would answer 404.
5. `/direct-children` ignores `filter[...]` (seven children came back for a filter that one
   met), so records of natural persons are dropped here instead.
6. Corporations Canada numbers are written "012676-4" (now and then "9818863"). Without the
   hyphen and leading zeros they are the corporation id of ised_corporations_: 15 of 17
   sampled found the same company there, one held a business number and one was unknown.

Natural persons: a SOLE_PROPRIETOR record is a person in business under their own name, so
it is never returned. Street lines (which can hold "c/o" names), associated entities and the
free-text reference of an exception are not returned either.
"""

from __future__ import annotations

import asyncio
import re
import unicodedata
from datetime import date, datetime
from typing import Any
from urllib.parse import urlencode

import httpx

from maplestats_mcp.modules.gleif import constants
from maplestats_mcp.modules.gleif.schemas import (
    Direction,
    EntityDetail,
    EntitySearchResult,
    LeiEntity,
    OtherName,
    OwnershipResult,
    Parent,
    Status,
)
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance, raise_localized
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.http import api_get
from maplestats_mcp.shared.i18n import pick
from maplestats_mcp.shared.json_utils import list_or_empty
from maplestats_mcp.shared.models import Provenance
from maplestats_mcp.shared.rate_limiter import get_limiter

_LIMITER = get_limiter(
    constants.RATE_LIMIT_SOURCE,
    rate=constants.RATE_LIMIT_PER_SECOND,
    capacity=constants.RATE_LIMIT_CAPACITY,
)

_LEI = re.compile(r"[A-Z0-9]{18}[0-9]{2}")
_FEDERAL_NUMBER = re.compile(r"\d{4,8}|\d{5,7}-\d")


async def _get(path: str, params: dict[str, Any] | None, lang: str) -> tuple[Any, bool, str]:
    """(body, whether it was cached, URL) for one API path."""
    url = f"{constants.BASE_URL}/{path}"
    if params:
        url = f"{url}?{urlencode(params)}"

    async def fetch() -> Any:
        await _LIMITER.acquire()
        try:
            body = await api_get(url)
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 404:
                raise_localized(
                    NotFound,
                    f"The LEI data have no record at {url}.",
                    f"Les données LEI n'ont aucune fiche à {url}.",
                    lang,
                )
            if status == 429 or status >= 500:
                raise_localized(
                    UpstreamUnavailable,
                    f"The LEI API answered HTTP {status}. Try again in a minute.",
                    f"L'API des LEI a répondu HTTP {status}. Réessayez dans une minute.",
                    lang,
                )
            raise_localized(
                UpstreamError,
                f"The LEI API refused the request (HTTP {status}): {exc.response.text[:200]}",
                f"L'API des LEI a refusé la requête (HTTP {status}) : {exc.response.text[:200]}",
                lang,
            )
        except httpx.HTTPError:
            raise_localized(
                UpstreamUnavailable,
                "The LEI API did not respond in time. Try again shortly.",
                "L'API des LEI n'a pas répondu à temps. Réessayez sous peu.",
                lang,
            )
        if not isinstance(body, dict) or "data" not in body:
            raise_localized(
                UpstreamError,
                f"The LEI API sent an unexpected answer at {url}.",
                f"L'API des LEI a envoyé une réponse inattendue à {url}.",
                lang,
            )
        return body

    body, cached = await cached_fetch(f"gleif:{url}", constants.CACHE_TTL_SECONDS, fetch)
    return body, cached, url


def _day(value: str | None) -> date | None:
    return datetime.fromisoformat(value).date() if value else None


def _total(body: dict[str, Any]) -> int:
    return int(((body.get("meta") or {}).get("pagination") or {}).get("total") or 0)


def _is_person(record: dict[str, Any]) -> bool:
    return record["attributes"]["entity"].get("category") == constants.SOLE_PROPRIETOR


def _entity(record: dict[str, Any], lang: str) -> LeiEntity:
    attributes = record["attributes"]
    entity = attributes["entity"]
    registration = attributes.get("registration") or {}
    address = entity.get("legalAddress") or {}
    registry_code = (entity.get("registeredAt") or {}).get("id")
    number = entity.get("registeredAs")
    names = constants.REGISTRIES.get(registry_code or "")
    federal_id = None
    if registry_code == constants.FEDERAL_REGISTRY and number and _FEDERAL_NUMBER.fullmatch(number):
        federal_id = number.replace("-", "").lstrip("0")
    status = registration.get("status")
    return LeiEntity(
        lei=attributes["lei"],
        legal_name=entity["legalName"]["name"],
        registration_status=status,
        lapsed=status == "LAPSED",
        last_updated=_day(registration.get("lastUpdateDate")),
        entity_status=entity.get("status"),
        category=entity.get("category"),
        city=address.get("city"),
        region=address.get("region"),
        country=address.get("country"),
        registry_code=registry_code,
        registry=pick(lang, *names) if names else None,
        registry_number=number,
        federal_corporation_id=federal_id,
    )


def _notes(lang: str, *entities: LeiEntity) -> list[str]:
    """What every result must say, plus the lapsed warning when it applies."""
    notes = [
        pick(
            lang,
            "Only entities that hold a Legal Entity Identifier (LEI) appear. Many companies "
            "have none, so absence here does not mean a company does not exist.",
            "Seules les entités qui détiennent un identifiant d'entité juridique (LEI) "
            "figurent ici. Beaucoup de sociétés n'en ont pas : l'absence d'une société ne "
            "veut pas dire qu'elle n'existe pas.",
        ),
        pick(
            lang,
            "'Parent' means the company that consolidates the entity in its financial "
            "statements (accounting consolidation), not share ownership: shareholders and "
            "percentages are not in these data.",
            "« Société mère » désigne la société qui consolide l'entité dans ses états "
            "financiers (consolidation comptable), pas la propriété des actions : ces données "
            "ne contiennent ni actionnaires ni pourcentages.",
        ),
    ]
    # A brief result cuts the licence to its first line, so independence is said here too.
    notes.append(
        pick(
            lang,
            "The data are GLEIF's; MapleStats is independent of GLEIF, and these notes are its "
            "own.",
            "Les données sont celles de la GLEIF ; MapleStats est indépendant de la GLEIF, et "
            "ces notes sont les siennes.",
        )
    )
    lapsed = sum(entity.lapsed for entity in entities)
    if lapsed:
        notes.append(
            pick(
                lang,
                f"{lapsed} of the {len(entities)} LEIs shown lapsed (not renewed): their "
                "records may be out of date.",
                f"LEI échus (non renouvelés) parmi les {len(entities)} affichés : {lapsed}. "
                "Leurs fiches peuvent être périmées.",
            )
        )
    return notes


def _provenance(body: dict[str, Any], url: str, cached: bool, schema: str, lang: str) -> Provenance:
    published = ((body.get("meta") or {}).get("goldenCopy") or {}).get("publishDate")
    return make_provenance(
        source=constants.SOURCE,
        url=url,
        cached=cached,
        schema_name=f"gleif.{schema}",
        as_of=datetime.fromisoformat(published) if published else None,
        freshness=pick(
            lang,
            "Updated daily; each record is as its entity last reported it.",
            "Mise à jour quotidienne ; chaque fiche est telle que l'entité l'a déclarée.",
        ),
        lang=lang,
    )


def _plain(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.strip().casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _province_code(province: str, lang: str) -> str:
    wanted = _plain(province).removeprefix("ca-")
    for code, names in constants.PROVINCES.items():
        if wanted == code.lower() or wanted in names:
            return code
    codes = ", ".join(constants.PROVINCES)
    raise_localized(
        InvalidInput,
        f"province {province!r} is not known. Use one of: {codes}.",
        f"province {province!r} est inconnue. Utilisez l'un de ces codes : {codes}.",
        lang,
    )


def _name_filter(name: str) -> str:
    """`name` without the characters the API reads as operators."""
    words = re.sub(r"\.{2,}|,", " ", name).split()
    return " ".join(words).lstrip("!<>= ")


def _number_filter(number: str) -> str:
    """The spellings of a registry number, joined by the API's "or".

    ised_corporations_ gives a federal number as 126764; the LEI data hold "012676-4".
    """
    cleaned = re.sub(r"[^0-9A-Za-z -]", "", number).strip(" -")
    spellings = [cleaned]
    if re.fullmatch(r"\d{4,8}", cleaned):
        padded = cleaned.zfill(7)
        spellings.append(f"{padded[:-1]}-{padded[-1]}")
    return ",".join(spellings)


def _clean_lei(lei: str, lang: str) -> str:
    code = lei.strip().upper()
    if not _LEI.fullmatch(code):
        raise_localized(
            InvalidInput,
            f"lei must be a 20-character Legal Entity Identifier, got {lei!r}. Find it with "
            "gleif_search_entities.",
            f"lei doit être un identifiant d'entité juridique de 20 caractères, reçu {lei!r}. "
            "Trouvez-le avec gleif_search_entities.",
            lang,
        )
    return code


async def search_entities(
    name: str | None = None,
    registration_number: str | None = None,
    province: str | None = None,
    status: Status = "all",
    limit: int = 10,
    page: int = 1,
    lang: str = "en",
) -> EntitySearchResult:
    """Entities with a Canadian legal address, by name, registry number or province."""
    wanted_name = _name_filter(name or "")
    wanted_number = _number_filter(registration_number or "")
    # A name or number holding only punctuation would silently drop its filter.
    emptied = (name and not wanted_name) or (registration_number and not wanted_number)
    if emptied or not (wanted_name or wanted_number or province):
        raise_localized(
            InvalidInput,
            "Give a name, a registration_number or a province.",
            "Donnez un nom (name), un numéro de registre (registration_number) ou une "
            "province (province).",
            lang,
        )
    if not 1 <= limit <= constants.MAX_SEARCH_LIMIT or page < 1:
        raise_localized(
            InvalidInput,
            f"limit must be 1 to {constants.MAX_SEARCH_LIMIT} and page 1 or more.",
            f"limit doit être de 1 à {constants.MAX_SEARCH_LIMIT} et page d'au moins 1.",
            lang,
        )
    if page * limit > constants.MAX_RESULT_WINDOW:
        raise_localized(
            InvalidInput,
            f"The source serves only the first {constants.MAX_RESULT_WINDOW} matches (page x "
            "limit). Narrow the search.",
            f"La source ne sert que les {constants.MAX_RESULT_WINDOW} premiers résultats "
            "(page x limit). Précisez la recherche.",
            lang,
        )
    params: dict[str, Any] = {
        "filter[entity.legalAddress.country]": "CA",
        "filter[entity.category]": f"!{constants.SOLE_PROPRIETOR}",
    }
    if wanted_name:
        params["filter[entity.names]"] = wanted_name
    if wanted_number:
        params["filter[entity.registeredAs]"] = wanted_number
    if province:
        params["filter[entity.addresses.region]"] = f"CA-{_province_code(province, lang)}"
    if status != "all":
        params["filter[registration.status]"] = status.upper()
    params |= {"page[size]": limit, "page[number]": page}

    body, cached, url = await _get("lei-records", params, lang)
    entities = [
        _entity(record, lang) for record in list_or_empty(body, "data") if not _is_person(record)
    ]
    total = _total(body)
    notes = _notes(lang, *entities)
    if page * limit < total:
        notes.append(
            pick(
                lang,
                f"{len(entities)} of {total} matches shown; ask for page={page + 1} for more.",
                f"{len(entities)} résultats sur {total} affichés ; demandez page={page + 1} "
                "pour la suite.",
            )
        )
    return EntitySearchResult(
        entities=entities,
        total_matches=total,
        page=page,
        notes=notes,
        provenance=_provenance(body, url, cached, "EntitySearchResult", lang),
    )


async def _record(lei: str, lang: str) -> tuple[dict[str, Any], bool, str]:
    """One LEI's answer; refused when it identifies a natural person."""
    body, cached, url = await _get(f"lei-records/{_clean_lei(lei, lang)}", None, lang)
    if _is_person(body["data"]):
        raise_localized(
            NotFound,
            "This LEI belongs to a sole proprietor, a natural person: MapleStats does not "
            "return records of individuals.",
            "Ce LEI appartient à un entrepreneur individuel, une personne physique : "
            "MapleStats ne renvoie pas les fiches de particuliers.",
            lang,
        )
    return body, cached, url


async def get_entity(lei: str, lang: str = "en") -> EntityDetail:
    """One LEI's record, Canadian or not (a parent can be foreign)."""
    body, cached, url = await _record(lei, lang)
    attributes = body["data"]["attributes"]
    raw = attributes["entity"]
    registration = attributes.get("registration") or {}
    headquarters = raw.get("headquartersAddress") or {}
    entity = _entity(body["data"], lang)
    successors = [s["lei"] for s in list_or_empty(raw, "successorEntities") if s.get("lei")]
    notes = _notes(lang, entity)
    if successors:
        notes.append(
            pick(
                lang,
                "This entity was succeeded by another: read successor_leis for current data.",
                "Une autre entité a succédé à celle-ci : consultez successor_leis pour les "
                "données à jour.",
            )
        )
    return EntityDetail(
        entity=entity,
        other_names=[
            OtherName(name=other["name"], name_type=other.get("type"))
            for other in list_or_empty(raw, "otherNames")
        ],
        jurisdiction=raw.get("jurisdiction"),
        legal_form_code=(raw.get("legalForm") or {}).get("id"),
        headquarters_city=headquarters.get("city"),
        headquarters_region=headquarters.get("region"),
        headquarters_country=headquarters.get("country"),
        created=_day(raw.get("creationDate")),
        first_registered=_day(registration.get("initialRegistrationDate")),
        next_renewal=_day(registration.get("nextRenewalDate")),
        corroboration=registration.get("corroborationLevel"),
        successor_leis=successors,
        notes=notes,
        provenance=_provenance(body, url, cached, "EntityDetail", lang),
    )


async def _parent(record: dict[str, Any], level: str, lang: str) -> Parent:
    """The direct or ultimate parent on file, or the reason the entity gave for none."""
    lei = record["id"]
    on_file = ((record.get("relationships") or {}).get(f"{level}-parent") or {}).get("links") or {}
    if "lei-record" in on_file:
        (relation, _, _), (parent, _, _) = await asyncio.gather(
            _get(f"lei-records/{lei}/{level}-parent-relationship", None, lang),
            _get(f"lei-records/{lei}/{level}-parent", None, lang),
        )
        attributes = relation["data"]["attributes"]
        registration = attributes.get("registration") or {}
        person = _is_person(parent["data"])
        return Parent.model_validate(
            {
                "level": level,
                "answer": "withheld" if person else "parent",
                "entity": None if person else _entity(parent["data"], lang),
                "relationship_status": attributes["relationship"].get("status"),
                "relationship_registration": registration.get("status"),
                "relationship_updated": _day(registration.get("lastUpdateDate")),
                "corroboration": registration.get("corroborationLevel"),
            }
        )
    if "reporting-exception" in on_file:
        body, _, _ = await _get(f"lei-records/{lei}/{level}-parent-reporting-exception", None, lang)
        code = body["data"]["attributes"].get("reason") or "UNKNOWN"
        meaning = constants.EXCEPTIONS.get(
            code,
            (
                "The entity gave a reason for naming no parent that MapleStats does not know.",
                (
                    "L'entité a donné, pour ne nommer aucune société mère, un motif que MapleStats "
                    "ne connaît pas."
                ),
            ),
        )
        return Parent.model_validate(
            {
                "level": level,
                "answer": "exception",
                "exception_code": code,
                "exception_meaning": pick(lang, *meaning),
            }
        )
    return Parent.model_validate({"level": level, "answer": "not_reported"})


async def get_ownership(
    lei: str, direction: Direction = "parents", limit: int = 25, lang: str = "en"
) -> OwnershipResult:
    """An entity's direct and ultimate parents, or its direct children."""
    if not 1 <= limit <= constants.MAX_CHILDREN_LIMIT:
        raise_localized(
            InvalidInput,
            f"limit must be 1 to {constants.MAX_CHILDREN_LIMIT}.",
            f"limit doit être de 1 à {constants.MAX_CHILDREN_LIMIT}.",
            lang,
        )
    body, cached, url = await _record(lei, lang)
    record = body["data"]
    entity = _entity(record, lang)
    if direction == "parents":
        parents = await asyncio.gather(
            _parent(record, "direct", lang), _parent(record, "ultimate", lang)
        )
        notes = _notes(lang, entity, *(p.entity for p in parents if p.entity))
        if any(p.answer != "parent" for p in parents):
            notes.append(
                pick(
                    lang,
                    "No parent named is not the same as no owner: read exception_code and "
                    "exception_meaning. The entity reports the reason itself.",
                    "L'absence de société mère nommée ne veut pas dire absence de "
                    "propriétaire : lisez exception_code et exception_meaning. C'est l'entité "
                    "qui déclare le motif.",
                )
            )
        return OwnershipResult(
            entity=entity,
            direction=direction,
            parents=list(parents),
            notes=notes,
            provenance=_provenance(body, url, cached, "OwnershipResult", lang),
        )

    relationships = record.get("relationships") or {}
    children: list[LeiEntity] = []
    withheld = total = ultimate_total = 0
    if "direct-children" in relationships:
        body, cached, url = await _get(
            f"lei-records/{record['id']}/direct-children",
            {"page[size]": limit, "page[number]": 1},
            lang,
        )
        rows = list_or_empty(body, "data")
        children = [_entity(row, lang) for row in rows if not _is_person(row)]
        withheld = len(rows) - len(children)
        total = _total(body)
    if "ultimate-children" in relationships:
        ultimate, _, _ = await _get(
            f"lei-records/{record['id']}/ultimate-children",
            {"page[size]": 1, "page[number]": 1},
            lang,
        )
        ultimate_total = _total(ultimate)
    notes = _notes(lang, entity, *children)
    if not total:
        notes.append(
            pick(
                lang,
                "No entity with an LEI names this one as its direct parent. It may still have "
                "subsidiaries without an LEI, or ones that did not report it.",
                "Aucune entité ayant un LEI ne nomme celle-ci comme société mère directe. Elle "
                "peut avoir des filiales sans LEI ou qui ne l'ont pas déclarée.",
            )
        )
    if withheld:
        notes.append(
            pick(
                lang,
                f"{withheld} record(s) of sole proprietors, natural persons, are left out.",
                f"Fiches d'entrepreneurs individuels, des personnes physiques, omises : "
                f"{withheld}.",
            )
        )
    if total > limit:
        notes.append(
            pick(
                lang,
                f"The first {limit} of {total} direct children are read; raise limit (at most "
                f"{constants.MAX_CHILDREN_LIMIT}) for more.",
                f"Seules les {limit} premières des {total} filiales directes sont lues ; "
                f"augmentez limit (au plus {constants.MAX_CHILDREN_LIMIT}) pour la suite.",
            )
        )
    return OwnershipResult(
        entity=entity,
        direction=direction,
        children=children,
        children_total=total,
        ultimate_children_total=ultimate_total,
        notes=notes,
        provenance=_provenance(body, url, cached, "OwnershipResult", lang),
    )
