"""Client for StatCan's Inter-corporate Ownership file: one CSV, read whole and indexed."""

from __future__ import annotations

import csv
import io
import re
from typing import NamedTuple

from maplestats_mcp.modules.statcan.ownership import constants
from maplestats_mcp.modules.statcan.ownership.schemas import (
    Corporation,
    CorporationSearchResult,
    EntityRef,
    Holding,
    Owner,
    OwnershipStructure,
)
from maplestats_mcp.shared import csv_files, file_download
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance, raise_localized
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError
from maplestats_mcp.shared.executor import run_parse
from maplestats_mcp.shared.i18n import pick
from maplestats_mcp.shared.limits import join_limits
from maplestats_mcp.shared.models import Provenance
from maplestats_mcp.shared.newer_data import today
from maplestats_mcp.shared.place_names import fold_name, with_elisions, without_apostrophes
from maplestats_mcp.shared.rate_limiter import get_limiter

_LIMITER = get_limiter(
    constants.SOURCE,
    rate=constants.RATE_LIMIT_PER_SECOND,
    capacity=constants.RATE_LIMIT_CAPACITY,
)
_NOT_WORD = re.compile(r"[^\w ]+")


class Row(NamedTuple):
    id: str
    top: str  # PID
    industry: str
    control: str
    residence: str
    province: str
    type: str
    name: str
    percent: float
    investor: bool
    comment: str
    level: int
    structure: str
    owner: int  # index of the direct owner's row; -1 when the structure has none
    key: str  # the name, as _words() compares it


class Ownership(NamedTuple):
    rows: list[Row]
    by_id: dict[str, list[int]]
    tops: dict[str, int]  # the level 1 row of each structure
    investors: dict[str, list[int]]  # the level 0 rows of each structure: owners of its top


def _key(text: str) -> str:
    """Words without case, accents or punctuation ("S.A." is "sa"), each led by a space."""
    plain = with_elisions(fold_name(text).replace(".", ""))
    return " " + " ".join(_NOT_WORD.sub(" ", plain).split())


def _words(text: str) -> list[str]:
    """The words asked for, as they start a word of _key()."""
    plain = _NOT_WORD.sub(" ", without_apostrophes(fold_name(text).replace(".", "")))
    return [f" {word}" for word in plain.split()]


def parse(body: bytes) -> Ownership:
    """Every row, with the row of its direct owner worked out from the levels."""
    reader = csv.reader(io.StringIO(csv_files.decode(body)))
    header = [cell.split("(")[0].strip().upper() for cell in next(reader, [])]
    missing = [name for name in constants.COLUMNS if name not in header]
    if missing:
        raise UpstreamError(
            f"statcan_ownership: {constants.FILE_URL} no longer has the columns {missing}."
        )
    at = [header.index(name) for name in constants.COLUMNS]
    seen: dict[str, str] = {}  # one copy of each repeated code and name
    rows: list[Row] = []
    by_id: dict[str, list[int]] = {}
    tops: dict[str, int] = {}
    investors: dict[str, list[int]] = {}
    structure = ""
    last: dict[int, int] = {}  # the latest row at each level of the current structure
    for cells in reader:
        if not cells:
            continue
        try:
            values = [seen.setdefault(v, v) for v in (cells[i].strip() for i in at)]
            level, percent = int(values[11]), float(values[8] or 0)
        except (IndexError, ValueError) as exc:
            raise UpstreamError(
                f"statcan_ownership: row {len(rows) + 2} of {constants.FILE_URL} is not in the "
                "expected layout."
            ) from exc
        if values[12] != structure:
            structure, last = values[12], {}
        if level == 0:
            # An investor in the structure's top. StatCan puts these rows anywhere in the
            # structure, so they take no part in the tree.
            investors.setdefault(structure, []).append(len(rows))
        else:
            for deeper in [n for n in last if n >= level]:
                del last[deeper]
            last[level] = len(rows)
            if level == 1:
                tops[structure] = len(rows)
        comment = "" if values[10] == "NULL" else values[10]
        rows.append(
            Row(
                id=values[0],
                top=values[1],
                industry=values[2],
                control=values[3],
                residence=values[4],
                province=values[5],
                type=values[6],
                name=values[7],
                percent=percent,
                investor=values[9] == "I",
                comment=comment,
                level=level,
                structure=structure,
                owner=last.get(level - 1, -1) if level > 1 else -1,
                key=_key(values[7]),
            )
        )
        by_id.setdefault(values[0], []).append(len(rows) - 1)
    if not rows:
        raise UpstreamError(f"statcan_ownership: {constants.FILE_URL} has no rows.")
    return Ownership(rows, by_id, tops, investors)


async def _load() -> tuple[Ownership, bool]:
    async def fetch() -> Ownership:
        downloaded = await file_download.download(
            constants.FILE_URL,
            allow_host=lambda host: host == constants.ALLOWED_HOST,
            limiter_for=lambda _host: _LIMITER,
            max_bytes=constants.MAX_FILE_BYTES,
            context="statcan_ownership",
        )
        return await run_parse(parse, downloaded.body)

    return await cached_fetch(
        f"statcan-ownership:{constants.FILE_URL}", constants.CACHE_TTL_SECONDS, fetch
    )


def _label(table: dict[str, tuple[str, str]], code: str, lang: str) -> str | None:
    names = table.get(code)
    return pick(lang, *names) if names else None


def _note(comment: str, lang: str) -> str | None:
    """The meaning of a comment code; of each part of a joined one ("D-SIE")."""
    parts = [_label(constants.COMMENTS, part, lang) or part for part in comment.split("-") if part]
    return "; ".join(parts) or None


def _ref(data: Ownership, corporation_id: str) -> EntityRef:
    found = data.by_id.get(corporation_id)
    return EntityRef(
        corporation_id=corporation_id, name=data.rows[found[0]].name if found else None
    )


def _controlling(data: Ownership, corporation_id: str) -> Row | None:
    """The row that says who controls it: one not marked as controlled by another enterprise."""
    rows = [data.rows[i] for i in data.by_id[corporation_id]]
    return next((r for r in rows if r.comment not in constants.NOT_CONTROLLED), None)


def _corporation(data: Ownership, corporation_id: str, lang: str) -> Corporation:
    controlling = _controlling(data, corporation_id)
    row = controlling or data.rows[data.by_id[corporation_id][0]]
    return Corporation(
        corporation_id=corporation_id,
        name=row.name or None,
        entity_type=_label(constants.ENTITY_TYPES, row.type, lang) or row.type or None,
        industry_code=row.industry or None,
        industry=_label(constants.INDUSTRIES, row.industry, lang),
        province=row.province or None,
        country_of_residence=row.residence or None,
        country_of_control=row.control or None,
        controlling_parent=_ref(data, controlling.top) if controlling else None,
    )


def _check_page(limit: int, maximum: int, offset: int, lang: str) -> None:
    if not 1 <= limit <= maximum or offset < 0:
        raise_localized(
            InvalidInput,
            f"limit must be between 1 and {maximum} and offset 0 or more "
            f"(got limit={limit}, offset={offset}).",
            f"limit doit être entre 1 et {maximum} et offset positif ou nul "
            f"(reçu : limit={limit}, offset={offset}).",
            lang,
        )


def _provenance(schema: str, cached: bool, lang: str, note: str | None = None) -> Provenance:
    newer = None
    if today() >= constants.NEXT_EDITION_EXPECTED:
        newer = pick(
            lang,
            f"This is the {constants.EDITION} edition; a newer one may be published: see the page",
            f"Il s'agit de l'édition {constants.EDITION} ; une plus récente est peut-être "
            "parue : voir la page",
        )
    return make_provenance(
        source=constants.SOURCE,
        url=constants.FILE_URL,
        cached=cached,
        schema_name=f"statcan_ownership.{schema}",
        coverage=pick(
            lang,
            f"Inter-corporate Ownership, {constants.EDITION} (61-517-X), about 50,000 corporations",
            f"Liens de parenté entre sociétés, {constants.EDITION} (61-517-X), environ 50 000 "
            "sociétés",
        ),
        freshness=pick(
            lang,
            f"yearly; released {constants.RELEASED}",
            f"annuel ; publié le {constants.RELEASED}",
        ),
        limits=join_limits(
            note,
            newer,
            pick(
                lang,
                "Covers large groups and corporations with sizeable foreign debt or equity, so a "
                "corporation missing here may still exist and have owners. Percentages are voting "
                "rights. StatCan warns that the data may contain inaccuracies",
                "Porte sur les grands groupes et les sociétés ayant une dette ou des capitaux "
                "étrangers importants ; une société absente peut donc exister et avoir des "
                "propriétaires. Les pourcentages sont des droits de vote. Statistique Canada "
                "prévient que les données peuvent contenir des inexactitudes",
            ),
        ),
        lang=lang,
    )


def _page_url(lang: str) -> str:
    return constants.PAGE_URL_FR if lang == "fr" else constants.PAGE_URL


async def search_corporations(
    name: str | None = None,
    country_of_control: str | None = None,
    province: str | None = None,
    industry_code: str | None = None,
    limit: int = constants.SEARCH_LIMIT_DEFAULT,
    offset: int = 0,
    lang: str = "en",
) -> CorporationSearchResult:
    _check_page(limit, constants.SEARCH_LIMIT_MAX, offset, lang)
    words = _words(name or "")
    wanted = {
        "control": (country_of_control or "").strip().upper(),
        "province": (province or "").strip().upper(),
        "industry": (industry_code or "").strip().upper(),
    }
    if not words and not any(wanted.values()):
        raise_localized(
            InvalidInput,
            "Give a name, country_of_control, province or industry_code.",
            "indiquez name, country_of_control, province ou industry_code.",
            lang,
        )
    data, cached = await _load()
    for field, code in wanted.items():
        codes = {getattr(row, field) for row in data.rows} if code else set()
        if code and code not in codes:
            listed = ", ".join(sorted(c for c in codes if c))
            raise_localized(
                InvalidInput,
                f"No corporation has the {field} code {code!r}; codes are {listed}.",
                f"aucune société n'a le code {code!r} ({field}) ; les codes sont {listed}.",
                lang,
            )
    found: list[tuple[int, str, str]] = []
    phrase = "".join(words)
    for corporation_id, indexes in data.by_id.items():
        row = _controlling(data, corporation_id) or data.rows[indexes[0]]
        if all(word in row.key for word in words) and all(
            not code or getattr(row, field) == code for field, code in wanted.items()
        ):
            # Names that start with the words asked for come first.
            found.append((0 if row.key.startswith(phrase) else 1, row.key, corporation_id))
    found.sort()
    page = found[offset : offset + limit]
    return CorporationSearchResult(
        corporations=[_corporation(data, corporation_id, lang) for _, _, corporation_id in page],
        total_matched=len(found),
        returned_count=len(page),
        offset=offset,
        limit=limit,
        page_url=_page_url(lang),
        provenance=_provenance("CorporationSearchResult", cached, lang),
    )


def _owners(data: Ownership, corporation_id: str, lang: str) -> list[Owner]:
    owners: dict[tuple[str, str], Owner] = {}
    for index in data.by_id[corporation_id]:
        row = data.rows[index]
        if row.owner >= 0:
            owner = data.rows[row.owner]
            owners[owner.id, row.structure] = Owner(
                corporation_id=owner.id,
                name=owner.name or None,
                percent=row.percent,
                controls=row.comment not in constants.NOT_CONTROLLED,
                enterprise=_ref(data, row.top),
                note=_note(row.comment, lang),
            )
        elif row.level == 1:
            for at in data.investors.get(row.structure, []):
                investor = data.rows[at]
                owners[investor.id, row.structure] = Owner(
                    corporation_id=investor.id,
                    name=investor.name or None,
                    percent=investor.percent,
                    enterprise=_ref(data, investor.top),
                    investor=True,
                    note=_note(investor.comment, lang),
                )
    return sorted(owners.values(), key=lambda o: -(o.percent or 0))


def _holdings(data: Ownership, corporation_id: str, lang: str) -> list[Holding]:
    """Every row below this corporation's own, and the tops it is an investor in."""
    holdings: list[Holding] = []
    seen: set[int] = set()

    def add(row: Row, depth: int) -> None:
        owner = data.rows[row.owner] if row.owner >= 0 else None
        holdings.append(
            Holding(
                corporation_id=row.id,
                name=row.name or None,
                percent=row.percent,
                depth=depth,
                owned_by=EntityRef(corporation_id=owner.id, name=owner.name or None)
                if owner
                else None,
                controlled=row.comment not in constants.NOT_CONTROLLED,
                country_of_residence=row.residence or None,
                note=_note(row.comment, lang),
            )
        )

    for index in data.by_id[corporation_id]:
        own = data.rows[index]
        if own.investor:
            top = data.rows[data.tops[own.structure]] if own.structure in data.tops else None
            if top:
                holdings.append(
                    Holding(
                        corporation_id=top.id,
                        name=top.name or None,
                        percent=own.percent,
                        depth=1,
                        owned_by=EntityRef(corporation_id=own.id, name=own.name or None),
                        controlled=False,
                        country_of_residence=top.residence or None,
                        note=pick(
                            lang,
                            "held as an investor; the file does not say it controls it",
                            "détenue à titre d'investisseur ; le fichier n'indique pas de contrôle",
                        ),
                    )
                )
            continue
        for below in range(index + 1, len(data.rows)):
            row = data.rows[below]
            if row.structure != own.structure:
                break
            if row.investor:
                continue
            if row.level <= own.level:
                break
            if below not in seen:
                seen.add(below)
                add(row, row.level - own.level)
    holdings.sort(key=lambda h: h.depth)
    return holdings


async def get_structure(
    corporation_id: str,
    direct_only: bool = False,
    limit: int = constants.HOLDINGS_LIMIT_DEFAULT,
    offset: int = 0,
    lang: str = "en",
) -> OwnershipStructure:
    _check_page(limit, constants.HOLDINGS_LIMIT_MAX, offset, lang)
    data, cached = await _load()
    wanted = corporation_id.strip()
    if wanted not in data.by_id:
        raise_localized(
            NotFound,
            f"No corporation_id {corporation_id!r} in the file. Find it by name with "
            "statcan_ownership_search_corporations.",
            f"aucun corporation_id {corporation_id!r} dans le fichier. Trouvez-le par le nom "
            "avec statcan_ownership_search_corporations.",
            lang,
        )
    holdings = _holdings(data, wanted, lang)
    if direct_only:
        holdings = [h for h in holdings if h.depth == 1]
    page = holdings[offset : offset + limit]
    missing = None
    if any(row.level > 1 and row.owner < 0 for row in (data.rows[i] for i in data.by_id[wanted])):
        missing = pick(
            lang,
            "The file skips a level above this corporation, so a direct owner is missing from "
            "owners",
            "Le fichier saute un niveau au-dessus de cette société ; il manque donc un "
            "propriétaire direct dans owners",
        )
    return OwnershipStructure(
        corporation=_corporation(data, wanted, lang),
        owners=_owners(data, wanted, lang),
        holdings=page,
        total_holdings=len(holdings),
        returned_holdings=len(page),
        offset=offset,
        limit=limit,
        page_url=_page_url(lang),
        provenance=_provenance("OwnershipStructure", cached, lang, missing),
    )
