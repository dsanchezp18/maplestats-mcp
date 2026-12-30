"""HTTP client for the StatCan Web Data Service (WDS).

Every method wraps `shared.http.api_get`/`api_post`, respects the
statcan-wds rate limiter, and unwraps WDS's `[{"status": "SUCCESS",
"object": {...}}]` envelope. A 409 response is StatCan's documented
signal that data are locked during its 12am-8:30am ET daily update
window (see constants.py) — this is surfaced as DataLocked, not
retried and not reported as a generic failure, since retrying during
the lock window cannot succeed.

Every table here, including StatCan's "real-time" (revision-history)
tables, is read through WDS on www150. The separate real-time viewer
(/rtdat-oadtr-service/) is never called.
"""

from __future__ import annotations

import asyncio
import difflib
import math
import re
import unicodedata
from calendar import monthrange
from contextvars import ContextVar
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal, NoReturn
from zoneinfo import ZoneInfo

import httpx

from maplestats_mcp.modules.reproduce import wds_table
from maplestats_mcp.modules.reproduce.schemas import Script
from maplestats_mcp.modules.statcan.lang import say
from maplestats_mcp.modules.statcan.wds import constants, fallback_book, title_search
from maplestats_mcp.modules.statcan.wds.schemas import (
    ChangedCubeEntry,
    ChangedCubeList,
    ChangedSeriesEntry,
    ChangedSeriesList,
    CodeSetEntry,
    CodeSets,
    CubeDimension,
    CubeMetadata,
    CubeSummary,
    CubeSummaryList,
    DimensionMember,
    FailedCoordinate,
    FailedVector,
    Footnote,
    FullTableDownloadLink,
    ObservationRow,
    SeriesInfo,
    TableRebuild,
    VectorData,
    VectorDataSet,
    VectorSeries,
)
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import (
    CloudflareChallenge,
    DataLocked,
    InvalidInput,
    NotFound,
    TooLarge,
    UpstreamError,
    UpstreamUnavailable,
)
from maplestats_mcp.shared.http import api_get, api_post, get_raw
from maplestats_mcp.shared.i18n import fr_number
from maplestats_mcp.shared.json_utils import list_or_empty
from maplestats_mcp.shared.limits import join_limits
from maplestats_mcp.shared.models import Provenance
from maplestats_mcp.shared.rate_limiter import get_limiter
from maplestats_mcp.shared.search_places import normalize, places_in

CodeSetCategory = Literal[
    "scalar",
    "frequency",
    "symbol",
    "status",
    "uom",
    "survey",
    "subject",
    "classification_type",
    "security_level",
    "terminated",
]


def _limiter():
    return get_limiter(
        constants.RATE_LIMIT_SOURCE,
        rate=constants.RATE_LIMIT_PER_SECOND,
        capacity=constants.RATE_LIMIT_CAPACITY,
    )


# Error text follows the tool's `lang`. A ContextVar keeps `lang` out of every
# client signature: a tool calls use_lang() once and the raise helpers read it.
_LANG: ContextVar[str] = ContextVar("wds_lang", default="en")


def use_lang(lang: str) -> None:
    _LANG.set("fr" if lang == "fr" else "en")


def _m(en: str, fr: str) -> str:
    return say(en, fr, _LANG.get())


_DASHED_PID = re.compile(r"^\d{2}-\d{2}-\d{4}(?:-\d{2})?$")


def normalize_product_id(value: int | str) -> int:
    """An 8-digit productId from any way a table is written.

    WDS accepts exactly 8 digits (confirmed live 2026-10-02: 1810000401 gets
    HTTP 406 "ProductId value must be 8 numbers long"). StatCan prints table
    numbers as 18-10-0004-01, whose first 8 digits are the productId and whose
    last two are the "simple view" suffix, so dashed numbers and 10-digit ids
    are cut down to 8 here.
    """
    text = str(value).strip()
    digits = text.replace("-", "") if _DASHED_PID.match(text) else text
    if not digits.isdigit() or len(digits) not in (8, 10):
        raise InvalidInput(
            _m(
                f"{value!r} is not a StatCan table number: use the 8-digit productId "
                "(18100004), or 18-10-0004 / 18-10-0004-01.",
                f"{value!r} n'est pas un numéro de tableau de Statistique Canada : utilisez "
                "l'identifiant à 8 chiffres (18100004), ou 18-10-0004 / 18-10-0004-01.",
            )
        )
    return int(digits[:8])


def _upstream_message(exc: httpx.HTTPStatusError) -> str:
    """WDS puts its reason in a JSON `message`; empty for a bare 404."""
    try:
        body = exc.response.json()
    except ValueError:
        return ""
    return str(body.get("message", "")) if isinstance(body, dict) else ""


def _raise_if_locked(exc: httpx.HTTPStatusError, method: str) -> NoReturn:
    """Map a WDS HTTP status to the typed error it means (confirmed live
    2026-10-02: 406 = rejected parameter with a reason, 404 = nothing found,
    409 = lock window, or no release yet today: body "The product is not released yet" on a Sunday evening, 2026-10-04)."""
    status = exc.response.status_code
    reason = _upstream_message(exc)
    if status == 409:
        raise DataLocked(
            _m(
                f"{method} answered HTTP 409" + (f" ({reason})" if reason else "") + ". "
                "StatCan locks it during the 12am-8:30am ET update window and until a "
                "release is out (confirmed live 2026-10-04, a Sunday evening: 'The product "
                "is not released yet'). Retry after 8:30am ET on a release day.",
                f"{method} a répondu HTTP 409" + (f" ({reason})" if reason else "") + ". "
                "Statistique Canada la verrouille pendant la mise à jour quotidienne "
                "(0 h - 8 h 30 HE) et tant qu'aucune diffusion n'est parue (constaté le "
                "2026-10-04, un dimanche soir). Réessayez après 8 h 30 HE un jour de diffusion.",
            )
        ) from exc
    if status == 406:
        raise InvalidInput(
            _m(
                f"{method} rejected the request (HTTP 406): {reason or 'parameter not valid'}.",
                f"{method} a rejeté la requête (HTTP 406) : {reason or 'paramètre non valide'}.",
            )
        ) from exc
    if status == 404:
        raise NotFound(
            _m(
                f"{method}: nothing found" + (f" ({reason})" if reason else "") + ".",
                f"{method} : aucun résultat" + (f" ({reason})" if reason else "") + ".",
            )
        ) from exc
    if status == 429 or status >= 500:
        raise UpstreamUnavailable(
            _m(
                f"{method} failed with HTTP {status} after retries. Try again shortly.",
                f"{method} a échoué (HTTP {status}) après plusieurs essais. Réessayez bientôt.",
            )
        ) from exc
    raise UpstreamError(
        _m(
            f"{method} returned HTTP {status}" + (f": {reason}" if reason else "") + ".",
            f"{method} a renvoyé HTTP {status}" + (f" : {reason}" if reason else "") + ".",
        )
    ) from exc


def _raise_unavailable(method: str, exc: httpx.HTTPError) -> NoReturn:
    """Wrap any non-status httpx failure (timeout, connect error, etc.) as
    the documented UpstreamUnavailable rather than letting a raw httpx
    exception escape once shared/http.py's retry budget is exhausted."""
    raise UpstreamUnavailable(
        _m(
            f"{method} did not respond in time (already retried by "
            "shared/http.py). This endpoint is known to be occasionally "
            "slow; try again shortly.",
            f"{method} n'a pas répondu à temps (déjà réessayée). Ce service est parfois "
            "lent ; réessayez bientôt.",
        )
    ) from exc


async def _post(method: str, body: list[dict[str, Any]] | dict[str, Any]) -> Any:
    await _limiter().acquire()
    url = f"{constants.BASE_URL}{method}"
    try:
        return await api_post(url, json_body=body)
    except httpx.HTTPStatusError as exc:
        _raise_if_locked(exc, method)
    except httpx.HTTPError as exc:
        _raise_unavailable(method, exc)


async def _get(
    method: str,
    path_suffix: str = "",
    params: dict[str, Any] | None = None,
    timeout: float = 30.0,
) -> Any:
    await _limiter().acquire()
    url = f"{constants.BASE_URL}{method}{path_suffix}"
    try:
        return await api_get(url, params=params, timeout=timeout)
    except httpx.HTTPStatusError as exc:
        _raise_if_locked(exc, method)
    except httpx.HTTPError as exc:
        _raise_unavailable(method, exc)


def _unwrap_one(item: dict[str, Any], method: str) -> Any:
    """Unwrap one `{"status": "SUCCESS", "object": ...}` envelope.

    Return type is genuinely `Any`, not `dict` — WDS's `object` field is
    a dict for most methods (e.g. getCubeMetadata) but a list for the
    changed-list methods (getChangedCubeList/getChangedSeriesList),
    confirmed live. Callers annotate the shape they expect.

    Two "not found" shapes, both confirmed live 2026-10-02: status FAILED with
    a text object ("The cube product ID 99999999 does not exist"), and status
    SUCCESS whose object carries a non-zero `responseStatusCode` with
    empty fields (a vector that does not exist, a coordinate outside the table).
    """
    if item.get("status") != "SUCCESS":
        detail = item.get("object")
        text = str(detail)
        if "does not exist" in text or "NOT_AVAILABLE" in text:
            raise NotFound(
                _m(
                    f"{method}: {text}",
                    f"{method} : l'identifiant demandé n'existe pas ou n'est pas disponible "
                    "dans le Service de données Web.",
                )
            )
        raise UpstreamError(
            _m(
                f"{method} returned status={item.get('status')!r}: {detail!r}",
                f"{method} a renvoyé le statut {item.get('status')!r} : {detail!r}",
            )
        )
    obj = item["object"]
    if isinstance(obj, dict) and obj.get("responseStatusCode") not in (None, 0):
        raise NotFound(
            _m(
                f"{method}: no match for the requested identifier "
                f"(responseStatusCode={obj['responseStatusCode']}).",
                f"{method} : aucune correspondance pour l'identifiant demandé "
                f"(responseStatusCode={obj['responseStatusCode']}).",
            )
        )
    return obj


def _pad_coordinate(coordinate: str) -> str:
    coordinate = coordinate.strip()
    # "2,2" is "2.2": a member id has no decimals, so a comma can only separate.
    if "." not in coordinate:
        coordinate = coordinate.replace(",", ".").replace(" ", "")
    parts = coordinate.split(".")
    if len(parts) > constants.COORDINATE_DIMENSIONS:
        raise InvalidInput(
            _m(
                f"Coordinate {coordinate!r} has {len(parts)} dimensions; "
                f"WDS coordinates have at most {constants.COORDINATE_DIMENSIONS}.",
                f"La coordonnée {coordinate!r} compte {len(parts)} dimensions; "
                f"les coordonnées du SDW en comptent au plus {constants.COORDINATE_DIMENSIONS}.",
            )
        )
    for part in parts:
        if not part.isdigit():
            raise InvalidInput(
                _m(
                    f"Coordinate part {part!r} is not numeric in {coordinate!r}",
                    f"La partie {part!r} de la coordonnée {coordinate!r} n'est pas numérique.",
                )
            )
    while len(parts) < constants.COORDINATE_DIMENSIONS:
        parts.append("0")
    return ".".join(parts)


# StatCan's "real-time data tables" (www.statcan.gc.ca/en/dai/btd/rct, 19 of them
# checked 2026-10-02) are ordinary WDS tables whose titles say so: "Historical
# (real-time) releases of ...", "Vintages of releases of ...", plus the Real-time
# Local Business Condition Index. Reading the flag off the title keeps new
# real-time tables flagged without a list to maintain.
_REAL_TIME = re.compile(r"real[- ]time|vintages? of releases", re.IGNORECASE)


# A table's releaseTime moves with every release or revision, so it is not when a
# reference period was first published. In the Maple Test (R-03, 2026-11-10 and
# 2026-11-21) both MapleStats answers gave 36-10-0711's releaseTime, 2026-11-05, as the
# date 2025 provincial GDP by industry came out; The Daily published it on 2026-05-01, and
# statcan_daily_search_archive finds that release (checked 2026-11-26). The schema says so,
# but a model reads the result, not the schema, so the result says it too.
def _with_release_time_note(provenance: Provenance) -> Provenance:
    note = _m(
        "release_time is a table's latest release or revision, not when a reference period "
        "was first published: statcan_daily_search_archive gives a release's date.",
        "release_time est la dernière diffusion ou révision du tableau, pas la date où une "
        "période de référence a d'abord été publiée : statcan_daily_search_archive donne la "
        "date d'une diffusion.",
    )
    return provenance.model_copy(update={"caveats": [*provenance.caveats, note]})


def _cube_summary_from_json(obj: dict[str, Any]) -> CubeSummary:
    return CubeSummary(
        product_id=int(obj["productId"]),
        cansim_id=obj.get("cansimId") or None,
        cube_title_en=obj["cubeTitleEn"],
        cube_title_fr=obj["cubeTitleFr"],
        cube_start_date=obj["cubeStartDate"],
        cube_end_date=obj["cubeEndDate"],
        release_time=obj["releaseTime"],
        archived=str(obj.get("archived", obj.get("archiveStatusCode", "0"))) not in {"0", "2"},
        frequency_code=int(obj["frequencyCode"]),
        subject_codes=list_or_empty(obj, "subjectCode"),
        survey_codes=list_or_empty(obj, "surveyCode"),
        dimension_count=obj.get("dimensionCount"),
        real_time=bool(_REAL_TIME.search(obj["cubeTitleEn"])),
    )


# The parsed inventory and its folded titles, per method, for the raw list they
# came from. Building ~8,000 CubeSummary models and NFKD-folding ~16,000 titles
# took about 245 ms per wds_search_cubes (hosted p50, 2026-11-08), blocking the
# event loop; the raw list only changes when cached_fetch refetches it (an hour),
# so both are rebuilt only when a different list object comes back. The memo
# holds the raw list itself, so its identity cannot be reused by another object.
_parsed_inventory: dict[str, tuple[Any, list[CubeSummary], list[str]]] = {}
# A table whose data stopped more than this many years ago lists after the current ones.
_ENDED_AFTER_YEARS = 3


async def _inventory(lite: bool) -> tuple[str, bool, list[CubeSummary], list[str]]:
    """(method, was_cached, parsed cubes, title_search haystack per cube)."""
    method = "getAllCubesListLite" if lite else "getAllCubesList"
    cache_key = f"wds:{method}"

    async def fetch() -> list[dict[str, Any]]:
        return await _get(method, timeout=constants.CUBES_LIST_TIMEOUT_SECONDS)

    data, was_cached = await cached_fetch(cache_key, constants.CACHE_TTL_CUBES_LIST_SECONDS, fetch)
    memo = _parsed_inventory.get(method)
    if memo is None or memo[0] is not data:
        cubes = [_cube_summary_from_json(obj) for obj in data]
        titles = [
            title_search.haystack(_fold(c.cube_title_en), _fold(c.cube_title_fr)) for c in cubes
        ]
        memo = (data, cubes, titles)
        _parsed_inventory[method] = memo
    return method, was_cached, memo[1], memo[2]


async def get_all_cubes_list(*, lite: bool = True) -> CubeSummaryList:
    method, was_cached, cubes, _ = await _inventory(lite)
    return CubeSummaryList(
        cubes=list(cubes),
        total_count=len(cubes),
        returned_count=len(cubes),
        provenance=_with_release_time_note(
            make_provenance(
                source="statcan-wds",
                url=f"{constants.BASE_URL}{method}",
                cached=was_cached,
                schema_name="statcan.wds.CubeSummaryList",
                freshness=_m("daily at 8:30am ET", "chaque jour à 8 h 30, HE"),
                lang=_LANG.get(),
            )
        ),
    )


def _fold(text: str) -> str:
    """Lower-case without accents, so 'chomage' finds 'chômage'."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


# Words that carry no topic in a natural-language query ("monthly unemployment
# rate for Alberta"); a table title rarely contains them, so requiring them
# would make most phrased queries return nothing.
_STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "by",
        "for",
        "from",
        "in",
        "of",
        "on",
        "or",
        "the",
        "to",
        "with",
        "de",
        "du",
        "des",
        "la",
        "le",
        "les",
        "et",
        "en",
        "au",
        "aux",
        "pour",
        "par",
        "sur",
    ]
)


def _tier(cube: CubeSummary, oldest: int) -> int:
    """Where a table lists among equals: `oldest` is the first year that counts as current."""
    if cube.archived:
        return title_search.ARCHIVED
    ended = str(cube.cube_end_date)[:4]
    return title_search.ENDED if ended.isdigit() and int(ended) < oldest else title_search.CURRENT


def _table_number_key(query: str) -> str | None:
    """The digits of a table number or PID if `query` is one, else None."""
    text = query.strip()
    if _DASHED_PID.match(text) or (text.isdigit() and len(text) in (8, 10)):
        return text.replace("-", "")[:8]
    return None


async def search_cubes(
    query: str | None = None,
    *,
    limit: int = constants.SEARCH_LIMIT_DEFAULT,
    offset: int = 0,
    lite: bool = True,
) -> CubeSummaryList:
    """Search the cached table inventory, or page through all of it.

    A query that is a table number (18-10-0004, 18-10-0004-01), an 8- or
    10-digit PID or an old CANSIM number (326-0020) finds that table. Any
    other query is matched with the English and French titles (title_search);
    when no title holds every word, the closest ones are returned and the
    shortfall is stated in provenance.coverage.
    """
    if limit < 1 or limit > constants.SEARCH_LIMIT_MAX:
        raise InvalidInput(
            _m(
                f"limit must be between 1 and {constants.SEARCH_LIMIT_MAX}, got {limit}.",
                f"limit doit être entre 1 et {constants.SEARCH_LIMIT_MAX}, reçu {limit}.",
            )
        )
    if offset < 0:
        raise InvalidInput(_m("offset must be 0 or more.", "offset doit être 0 ou plus."))
    method, was_cached, cubes, haystacks = await _inventory(lite)
    note: str | None = None
    if query is not None and query.strip():
        number = _table_number_key(query)
        cansim = re.sub(r"[^0-9]", "", query)
        if number is not None:
            matches = [c for c in cubes if str(c.product_id) == number]
        elif re.fullmatch(r"\d{3}-\d{4}", query.strip()):
            matches = [c for c in cubes if c.cansim_id and re.sub(r"\D", "", c.cansim_id) == cansim]
        else:
            cities, provinces = places_in(query)
            oldest = datetime.now(UTC).year - _ENDED_AFTER_YEARS
            found = title_search.match_titles(
                _fold(query),
                haystacks,
                [_tier(cube, oldest) for cube in cubes],
                stopwords=_STOPWORDS,
                place_names=[normalize(place) for place in cities | provinces],
            )
            matches = [cubes[i] for i in found.order]
            if found.matched < found.words and matches:
                note = _m(
                    f"no table title contains all {found.words} words; showing the closest "
                    f"titles first, and the first one matches {found.matched} of them.",
                    f"aucun titre de tableau ne contient les {found.words} mots ; voici d'abord "
                    f"les titres les plus proches, et le premier en contient {found.matched}.",
                )
            if found.places and matches:
                named = ", ".join(found.places)
                note = join_limits(
                    note,
                    _m(
                        f"titles were not required to name the place ({named}): it is usually a "
                        "member of the geography dimension. Open the table with "
                        "wds_get_cube_metadata to check that it is there.",
                        f"le lieu ({named}) n'était pas exigé dans les titres : c'est en général "
                        "un membre de la dimension géographique. Ouvrez le tableau avec "
                        "wds_get_cube_metadata pour vérifier qu'il y est.",
                    ),
                )
    else:
        matches = cubes
    page = matches[offset : offset + limit]
    capped = len(matches) > offset + len(page)
    limits = (
        _m(
            f"showing {len(page)} of {len(matches)} tables from offset {offset}; "
            "raise offset to see the rest",
            f"{len(page)} des {len(matches)} tableaux à partir de l'offset {offset} ; "
            "augmentez offset pour voir la suite",
        )
        if capped
        else None
    )
    return CubeSummaryList(
        cubes=page,
        total_count=len(matches),
        returned_count=len(page),
        offset=offset,
        provenance=_with_release_time_note(
            make_provenance(
                source="statcan-wds",
                url=f"{constants.BASE_URL}{method}",
                cached=was_cached,
                schema_name="statcan.wds.CubeSummaryList",
                freshness=_m("daily at 8:30am ET", "chaque jour à 8 h 30, HE"),
                coverage=note
                or _m(f"{len(cubes)} tables searched", f"{len(cubes)} tableaux parcourus"),
                limits=limits,
                lang=_LANG.get(),
            )
        ),
    )


def _members_for(
    dim: dict[str, Any], *, member_query: str | None, member_limit: int, member_offset: int
) -> tuple[list[DimensionMember], int, int]:
    """(members returned, members in the dimension, members matching the query)."""
    raw = list_or_empty(dim, "member")
    words = _fold(member_query).split() if member_query else []
    if words:
        matched = [
            m
            for m in raw
            if all(w in f"{_fold(m['memberNameEn'])} {_fold(m['memberNameFr'])}" for w in words)
        ]
    else:
        matched = raw
    page = matched[member_offset : member_offset + member_limit]
    members = [
        DimensionMember(
            member_id=int(m["memberId"]),
            parent_member_id=m.get("parentMemberId"),
            member_name_en=m["memberNameEn"],
            member_name_fr=m["memberNameFr"],
            classification_code=m.get("classificationCode"),
            geo_level=m.get("geoLevel"),
            terminated=bool(int(m.get("terminated", 0) or 0)),
        )
        for m in page
    ]
    return members, len(raw), len(matched)


async def cube_metadata_raw(pid: int) -> tuple[dict[str, Any], bool]:
    """The whole getCubeMetadata object (every member of every dimension), cached."""

    async def fetch() -> dict[str, Any]:
        items = await _post("getCubeMetadata", [{"productId": pid}])
        return _unwrap_one(items[0], "getCubeMetadata")

    return await cached_fetch(
        f"wds:getCubeMetadata:{pid}", constants.CACHE_TTL_CUBE_METADATA_SECONDS, fetch
    )


def _dimension_position(name: str, dimensions: list[dict[str, Any]]) -> int | None:
    """The position of the dimension `name` gives: a number as text, or its English or
    French name, whatever the case. None when no single dimension has it."""
    text = name.strip()
    if text.isdecimal():
        return int(text)
    found = [
        int(d["dimensionPositionId"])
        for d in dimensions
        if text.casefold()
        in (str(d.get(k) or "").strip().casefold() for k in ("dimensionNameEn", "dimensionNameFr"))
    ]
    return found[0] if text and len(found) == 1 else None


async def get_cube_metadata(
    product_id: int | str,
    *,
    dimension: int | str | None = None,
    member_query: str | None = None,
    member_limit: int = constants.MEMBER_LIMIT_DEFAULT,
    member_offset: int = 0,
    footnote_limit: int = constants.FOOTNOTE_LIMIT_DEFAULT,
) -> CubeMetadata:
    """Table metadata. Member lists and footnotes are capped (a census table's
    metadata runs past 1 MB); provenance.limits says what was cut."""
    pid = normalize_product_id(product_id)
    if member_limit < 1 or member_limit > constants.MEMBER_LIMIT_MAX:
        raise InvalidInput(
            _m(
                f"member_limit must be between 1 and {constants.MEMBER_LIMIT_MAX}.",
                f"member_limit doit être entre 1 et {constants.MEMBER_LIMIT_MAX}.",
            )
        )
    if member_offset < 0 or footnote_limit < 0:
        raise InvalidInput(
            _m(
                "member_offset and footnote_limit must be 0 or more.",
                "member_offset et footnote_limit doivent être 0 ou plus.",
            )
        )
    obj, was_cached = await cube_metadata_raw(pid)

    all_dimensions = list_or_empty(obj, "dimension")
    asked = dimension
    if isinstance(dimension, str):
        dimension = _dimension_position(dimension, all_dimensions)
    if asked is not None and not any(
        int(d["dimensionPositionId"]) == dimension for d in all_dimensions
    ):
        listed = ", ".join(
            f"{int(d['dimensionPositionId'])} ({d[_m('dimensionNameEn', 'dimensionNameFr')]})"
            for d in all_dimensions
        )
        raise InvalidInput(
            _m(
                f"Table {pid} has no dimension {asked}; its dimensions are {listed}.",
                f"Le tableau {pid} n'a pas de dimension {asked}; ses dimensions : {listed}.",
            )
        )
    # Imported here: table_query imports this module.
    from maplestats_mcp.modules.statcan.wds import query, table_query

    taken = {column for column, _, _ in query.OBS_COLUMNS}
    sql_columns: dict[int, str] = {}
    for dim in sorted(all_dimensions, key=lambda d: int(d["dimensionPositionId"])):
        column = table_query.dimension_column(str(dim.get("dimensionNameEn") or ""), taken)
        taken.add(column)
        # The first dimension is obs's own `geography` column.
        sql_columns[int(dim["dimensionPositionId"])] = column if sql_columns else "geography"
    dimensions: list[CubeDimension] = []
    cut: list[str] = []
    for dim in all_dimensions:
        position = int(dim["dimensionPositionId"])
        if dimension is not None and position != dimension:
            members, total, matched = [], len(list_or_empty(dim, "member")), 0
        else:
            members, total, matched = _members_for(
                dim,
                member_query=member_query,
                member_limit=member_limit,
                member_offset=member_offset,
            )
            if matched > member_offset + len(members):
                cut.append(
                    _m(
                        f"dimension {position}: {len(members)} of {matched} members",
                        f"dimension {position} : {len(members)} des {matched} membres",
                    )
                )
        dimensions.append(
            CubeDimension(
                dimension_position_id=position,
                dimension_name_en=dim["dimensionNameEn"],
                dimension_name_fr=dim["dimensionNameFr"],
                sql_column=sql_columns[position],
                has_uom=bool(dim.get("hasUom")),
                member_count=total,
                members_matched=matched,
                members=members,
            )
        )

    all_footnotes = list_or_empty(obj, "footnote")
    # WDS repeats one note under a new id for each member it applies to (the CPI
    # table 18-10-0004 lists the same 1.6 KB note 17 times, checked 2026-11-03),
    # and the ids are all a caller could tell them apart by. Each text comes back
    # once, with the other ids, and the cap counts distinct texts.
    distinct: dict[tuple[str, str], Footnote] = {}
    for fn in all_footnotes:
        key = (fn.get("footnotesEn", ""), fn.get("footnotesFr", ""))
        if key in distinct:
            distinct[key].same_text_ids.append(int(fn["footnoteId"]))
        else:
            distinct[key] = Footnote(
                footnote_id=int(fn["footnoteId"]), text_en=key[0], text_fr=key[1]
            )
    footnotes = list(distinct.values())[:footnote_limit]
    limit_notes = list(cut)
    if len(distinct) > footnote_limit:
        limit_notes.append(
            _m(
                f"footnotes: {footnote_limit} of {len(distinct)} distinct texts",
                f"notes de bas de page : {footnote_limit} des {len(distinct)} textes distincts",
            )
        )
    limits = (
        _m(
            "truncated (" + "; ".join(limit_notes) + "); use dimension, member_query, "
            "member_limit/member_offset and footnote_limit to see more",
            "tronqué (" + "; ".join(limit_notes) + ") ; utilisez dimension, member_query, "
            "member_limit/member_offset et footnote_limit pour en voir plus",
        )
        if limit_notes
        else None
    )

    return CubeMetadata(
        product_id=int(obj["productId"]),
        cansim_id=obj.get("cansimId") or None,
        cube_title_en=obj["cubeTitleEn"],
        cube_title_fr=obj["cubeTitleFr"],
        cube_start_date=obj["cubeStartDate"],
        cube_end_date=obj["cubeEndDate"],
        frequency_code=int(obj["frequencyCode"]),
        n_series=int(obj["nbSeriesCube"]),
        n_datapoints=int(obj["nbDatapointsCube"]),
        release_time=obj["releaseTime"],
        archive_status_en=obj.get("archiveStatusEn", ""),
        archive_status_fr=obj.get("archiveStatusFr", ""),
        subject_codes=list_or_empty(obj, "subjectCode"),
        survey_codes=list_or_empty(obj, "surveyCode"),
        footnotes=footnotes,
        footnote_count=len(all_footnotes),
        dimensions=dimensions,
        provenance=_with_release_time_note(
            make_provenance(
                source="statcan-wds",
                url=f"{constants.BASE_URL}getCubeMetadata",
                cached=was_cached,
                schema_name="statcan.wds.CubeMetadata",
                limits=limits,
                lang=_LANG.get(),
            )
        ),
    )


def _member_ids(dimension: dict[str, Any], fr: bool) -> str:
    """A dimension's first member ids with their names, to pick one without another call."""
    key = "memberNameFr" if fr else "memberNameEn"
    members = list_or_empty(dimension, "member")
    listed = ", ".join(f"{m['memberId']}={m.get(key)}" for m in members[:8])
    return f"{listed}, ..." if len(members) > 8 else listed


async def explain_missing_coordinate(pid: int, coordinate: str, method: str) -> NoReturn:
    """Raise why a table has no series at `coordinate`, and what to call instead.

    WDS answers a coordinate with no series with a bare status FAILED or a
    non-zero responseStatusCode (confirmed live 2026-11-02 for 18-10-0004,
    Toronto x Mortgage interest cost: responseStatusCode 2). An agent reading
    only that cannot tell a typo from a series StatCan does not publish, and in
    a public benchmark it hedged instead of saying the series does not exist.
    """
    try:
        cube, _ = await cube_metadata_raw(pid)
    except NotFound:
        raise NotFound(
            _m(
                f"{method}: table {pid} does not exist in WDS. Fix: find the table with "
                "wds_search_cubes(query='<topic words>') and use its product_id.",
                f"{method} : le tableau {pid} n'existe pas dans le SDW. Solution : trouvez le "
                "tableau avec wds_search_cubes(query='<mots du sujet>') et utilisez son "
                "product_id.",
            )
        ) from None
    except (UpstreamError, UpstreamUnavailable, DataLocked):
        cube = None
    if cube is None:
        raise NotFound(
            _m(
                f"{method}: table {pid} has no series at coordinate {coordinate}. "
                f"Fix: list the members with wds_get_cube_metadata(product_id={pid}) and "
                "build the coordinate from their member ids, one per dimension in order.",
                f"{method} : le tableau {pid} n'a pas de série à la coordonnée {coordinate}. "
                f"Solution : listez les membres avec wds_get_cube_metadata(product_id={pid}) "
                "et formez la coordonnée avec leurs identifiants, une dimension à la fois.",
            )
        )
    fr = _LANG.get() == "fr"
    ids = coordinate.split(".")
    labels: list[str] = []
    count = len(list_or_empty(cube, "dimension"))
    if any(part not in ("", "0") for part in ids[count:]):
        shorter = ".".join(ids[:count])
        raise InvalidInput(
            _m(
                f"{method}: table {pid} has {count} dimensions, and the coordinate names more. "
                f"Fix: use {shorter}, one member id per dimension in order.",
                f"{method} : le tableau {pid} a {count} dimensions, et la coordonnée en nomme "
                f"davantage. Solution : utilisez {shorter}, un identifiant de membre par "
                "dimension, dans l'ordre.",
            )
        )
    for dim in list_or_empty(cube, "dimension"):
        position = int(dim["dimensionPositionId"])
        dim_name = dim.get("dimensionNameFr" if fr else "dimensionNameEn") or ""
        raw = ids[position - 1] if position <= len(ids) else "0"
        members = {int(m["memberId"]): m for m in list_or_empty(dim, "member")}
        member = members.get(int(raw)) if raw.isdigit() else None
        if member is None:
            if raw == "0" and all(part == "0" for part in ids[position - 1 :]):
                order = ", ".join(
                    str(d.get("dimensionNameFr" if fr else "dimensionNameEn") or "")
                    for d in list_or_empty(cube, "dimension")
                )
                raise InvalidInput(
                    _m(
                        f"{method}: table {pid} has {count} dimensions ({order}) and the "
                        f"coordinate gives only {position - 1}. Fix: give one member id for "
                        "each, in that order; dimension "
                        f"{position}: {_member_ids(dim, fr)}.",
                        f"{method} : le tableau {pid} a {count} dimensions ({order}) et la "
                        f"coordonnée n'en donne que {position - 1}. Solution : donnez un "
                        "identifiant de membre pour chacune, dans cet ordre ; dimension "
                        f"{position} : {_member_ids(dim, fr)}.",
                    )
                )
            raise InvalidInput(
                _m(
                    f"{method}: dimension {position} ({dim_name}) of table {pid} has no member "
                    f"{raw}; it has {len(members)} members: {_member_ids(dim, fr)}. Fix: "
                    "call wds_get_cube_metadata("
                    f"product_id={pid}, dimension={position}, member_query='<words>') and use "
                    "a member_id it returns.",
                    f"{method} : la dimension {position} ({dim_name}) du tableau {pid} n'a pas "
                    f"de membre {raw} ; elle en compte {len(members)} : "
                    f"{_member_ids(dim, fr)}. Solution : appelez "
                    f"wds_get_cube_metadata(product_id={pid}, dimension={position}, "
                    "member_query='<mots>') et utilisez un member_id renvoyé.",
                )
            )
        name = member.get("memberNameFr" if fr else "memberNameEn") or raw
        labels.append(f"{dim_name} = {name}")
    raise NotFound(
        _m(
            f"{method}: Statistics Canada does not publish a series for this combination in "
            f"table {pid}: {'; '.join(labels)}. Every member exists, but not every "
            "combination of members is published (city CPI, for one, has only a few "
            "components). Do not estimate it. Fix: report that this series is not "
            "published, and offer the nearest published one, such as a broader geography "
            "(the province or Canada) or a parent member, found with wds_get_cube_metadata("
            f"product_id={pid}).",
            f"{method} : Statistique Canada ne publie pas de série pour cette combinaison dans "
            f"le tableau {pid} : {' ; '.join(labels)}. Chaque membre existe, mais toutes les "
            "combinaisons ne sont pas publiées (l'IPC des villes, par exemple, n'a que "
            "quelques composantes). N'en estimez pas la valeur. Solution : indiquez que cette "
            "série n'est pas publiée et proposez la plus proche qui l'est, par exemple une "
            "géographie plus large (la province ou le Canada) ou un membre parent, trouvé avec "
            f"wds_get_cube_metadata(product_id={pid}).",
        )
    )


def _series_info(obj: dict[str, Any], method: str) -> SeriesInfo:
    terminated = obj.get("terminated")
    fallback_book.learn(int(obj["productId"]), obj["coordinate"], int(obj["vectorId"]))
    return SeriesInfo(
        product_id=int(obj["productId"]),
        coordinate=obj["coordinate"],
        vector_id=int(obj["vectorId"]),
        series_title_en=obj.get("SeriesTitleEn"),
        series_title_fr=obj.get("SeriesTitleFr"),
        frequency_code=obj.get("frequencyCode"),
        scalar_factor_code=obj.get("scalarFactorCode"),
        decimals=obj.get("decimals"),
        terminated=None if terminated is None else bool(int(terminated)),
        member_uom_code=obj.get("memberUomCode"),
        provenance=make_provenance(
            source="statcan-wds",
            url=f"{constants.BASE_URL}{method}",
            cached=False,
            schema_name="statcan.wds.SeriesInfo",
            lang=_LANG.get(),
        ),
    )


async def get_series_info_from_cube_pid_coord(product_id: int | str, coordinate: str) -> SeriesInfo:
    pid = normalize_product_id(product_id)
    coordinate = _pad_coordinate(coordinate)
    items = await _post(
        "getSeriesInfoFromCubePidCoord", [{"productId": pid, "coordinate": coordinate}]
    )
    try:
        obj = _unwrap_one(items[0], "getSeriesInfoFromCubePidCoord")
    except (NotFound, UpstreamError):
        await explain_missing_coordinate(pid, coordinate, "getSeriesInfoFromCubePidCoord")
    return _series_info(obj, "getSeriesInfoFromCubePidCoord")


def _check_vector_ids(vector_ids: list[int]) -> None:
    if not vector_ids:
        raise InvalidInput(_m("vector_ids must not be empty.", "vector_ids ne doit pas être vide."))
    if len(vector_ids) > constants.WDS_MAX_LIST:
        raise InvalidInput(
            _m(
                f"WDS takes at most {constants.WDS_MAX_LIST} vectors per call, got "
                f"{len(vector_ids)}; split them into several calls, or use "
                "wds_get_full_table_download for a whole table.",
                f"le WDS accepte au plus {constants.WDS_MAX_LIST} vecteurs par appel, reçu "
                f"{len(vector_ids)} ; répartissez-les sur plusieurs appels, ou utilisez "
                "wds_get_full_table_download pour un tableau entier.",
            )
        )
    bad = [v for v in vector_ids if not 0 < v <= constants.MAX_VECTOR_ID]
    if bad:
        raise InvalidInput(
            _m(
                f"Vector ids are positive numbers below {constants.MAX_VECTOR_ID:,}; got "
                f"{bad[:5]}. Write v41690973 as 41690973.",
                f"les identifiants de vecteur sont des nombres positifs inférieurs à "
                f"{fr_number(constants.MAX_VECTOR_ID)} ; reçu {bad[:5]}. Écrivez v41690973 ainsi : "
                "41690973.",
            )
        )


async def get_series_info_from_vector(vector_id: int) -> SeriesInfo:
    _check_vector_ids([vector_id])
    method = "getSeriesInfoFromVector"

    async def fetch() -> list[dict[str, Any]]:
        return await _post(method, [{"vectorId": vector_id}])

    # Cached under the same key as context._series_info_raw for one vector, so a
    # transform's lookup and the context that follows make one request, not two
    # (a yoy_pct_change call asked for it twice, and again on every repeat).
    items, _ = await cached_fetch(
        f"wds:{method}:{[vector_id]}", constants.CACHE_TTL_CUBE_METADATA_SECONDS, fetch
    )
    obj = _unwrap_one(items[0], method)
    return _series_info(obj, "getSeriesInfoFromVector")


# Code -> (English, French) description, per observation code family.
Legend = dict[str, dict[int, tuple[str | None, str | None]]]

# getCodeSets keys for the three codes every observation carries (field names
# checked live 2026-10-27; symbolCode and statusCode come as strings there).
_LEGEND_FIELDS = {
    "symbol": ("symbol", "symbolCode", "symbolDescEn", "symbolDescFr"),
    "status": ("status", "statusCode", "statusDescEn", "statusDescFr"),
    "security_level": (
        "securityLevel",
        "securityLevelCode",
        "securityLevelDescEn",
        "securityLevelDescFr",
    ),
}


async def _code_sets_raw() -> tuple[dict[str, Any], bool]:
    async def fetch() -> dict[str, Any]:
        return _unwrap_one(await _get("getCodeSets"), "getCodeSets")

    return await cached_fetch("wds:getCodeSets", constants.CACHE_TTL_CODE_SETS_SECONDS, fetch)


async def observation_legend() -> Legend | None:
    """What each symbol, status and security-level code means, from getCodeSets
    (cached 7 days). None when getCodeSets cannot be read: the observations
    still come back, with the codes undecoded and a note saying why, since a
    missing description is no reason to withhold the data."""
    try:
        obj, _ = await _code_sets_raw()
    except (UpstreamUnavailable, UpstreamError, DataLocked, NotFound):
        return None
    legend: Legend = {}
    for family, (key, code_field, en_field, fr_field) in _LEGEND_FIELDS.items():
        legend[family] = {
            int(e[code_field]): (e.get(en_field), e.get(fr_field))
            for e in list_or_empty(obj, key)
            if str(e.get(code_field, "")).strip().isdigit()
        }
    return legend


def describe_code(
    legend: Legend | None, family: str, code: int | None, lang: str | None = None
) -> str | None:
    """The code's description in the call's language (English when French is empty)."""
    if legend is None or code is None:
        return None
    en, fr = legend.get(family, {}).get(code, (None, None))
    return (fr or en) if (lang or _LANG.get()) == "fr" else en


def legend_note(legend: Legend | None) -> str | None:
    if legend is not None:
        return None
    return _m(
        "symbol, status and security-level codes are not decoded: getCodeSets did not answer "
        "(wds_get_code_sets decodes them)",
        "les codes de symbole, de statut et de niveau de sécurité ne sont pas décodés : "
        "getCodeSets n'a pas répondu (wds_get_code_sets les décode)",
    )


def _span(dp: dict[str, Any]) -> str | None:
    """A two-ended reference period as "start/end", None for an ordinary one.

    WDS dates July 2025 to June 2026 as refPer 2025-01-01 and refPer2 2026-01-01; only
    refPerRaw and refPerRaw2 (2025-07-01, 2026-07-01) keep the month (17-10-0008 and
    17-10-0151, checked live 2026-12-25). refPerRaw alone is not used: on a one-ended
    period it can be the last month of a quarter (17-10-0020), not its start. Without the
    span, "2025" in 17-10-0021 was read as July 2024 to June 2025.
    """
    if not dp.get("refPer2"):
        return None
    start = dp.get("refPerRaw") or dp.get("refPer")
    end = dp.get("refPerRaw2") or dp["refPer2"]
    return f"{str(start)[:10]}/{str(end)[:10]}"


def _observation_from_json(dp: dict[str, Any], legend: Legend | None = None) -> ObservationRow:
    ref_period_raw = dp.get("refPer") or dp.get("refPerRaw")
    if not ref_period_raw:
        raise UpstreamError(
            _m(
                f"Observation is missing refPer/refPerRaw: {dp!r}",
                f"Il manque refPer/refPerRaw dans l'observation : {dp!r}",
            )
        )
    release_time = dp.get("releaseTime")
    # `.get(key, 0)` only applies its default when the key is absent —
    # WDS sends these as explicit JSON null on some cubes (the same
    # quirk `terminated` below and json_utils.list_or_empty() guard
    # against), so `or 0` is needed to catch the present-but-null case
    # too; otherwise int(None) raises an unhandled TypeError.
    scalar = int(dp.get("scalarFactorCode", 0) or 0)
    symbol = int(dp.get("symbolCode", 0) or 0)
    status = int(dp.get("statusCode", 0) or 0)
    security = int(dp.get("securityLevelCode", 0) or 0)
    return ObservationRow(
        ref_period=date.fromisoformat(ref_period_raw),
        ref_period_span=_span(dp),
        value=dp.get("value"),
        decimals=int(dp.get("decimals", 0) or 0),
        scalar_factor_code=scalar,
        scale_multiplier=10**scalar,
        symbol_code=symbol,
        status_code=status,
        security_level_code=security,
        release_time=_release_time_utc(release_time) if release_time else None,
        symbol=describe_code(legend, "symbol", symbol),
        status=describe_code(legend, "status", status),
        security_level=describe_code(legend, "security_level", security),
    )


# WDS sends releaseTime without a zone ("2026-09-14T08:30"). It is Ottawa
# local time: StatCan publishes at 8:30 a.m. Eastern, and getAllCubesListLite
# reports the same release as "2026-09-14T12:30:00Z" (confirmed live against
# table 18-10-0004). Stamping it UTC put every release four or five hours
# early, so a zone-less value is read in America/Toronto and converted; a
# value that already carries a zone is kept as sent.
_WDS_ZONE = ZoneInfo("America/Toronto")


def _release_time_utc(raw: str) -> datetime:
    parsed = datetime.fromisoformat(raw)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_WDS_ZONE)
    return parsed.astimezone(UTC)


def _series_from_json(obj: dict[str, Any], legend: Legend | None = None) -> VectorSeries:
    # Remembered for the fallback (fallback_book.py): with WDS blocked, nothing else says
    # which table a vector is in. Reads only; the result is unchanged.
    fallback_book.learn(int(obj["productId"]), obj["coordinate"], int(obj["vectorId"]))
    return VectorSeries(
        product_id=int(obj["productId"]),
        coordinate=obj["coordinate"],
        vector_id=int(obj["vectorId"]),
        observations=[
            _observation_from_json(dp, legend) for dp in list_or_empty(obj, "vectorDataPoint")
        ],
    )


def _vector_data_from_json(
    obj: dict[str, Any], *, source_url: str, cached: bool, legend: Legend | None = None
) -> VectorData:
    series = _series_from_json(obj, legend)
    return VectorData(
        **series.model_dump(),
        provenance=make_provenance(
            source="statcan-wds",
            url=source_url,
            cached=cached,
            schema_name="statcan.wds.VectorData",
            limits=legend_note(legend),
            lang=_LANG.get(),
        ),
    )


def _vector_data_set(
    items: list[dict[str, Any]],
    vector_ids: list[int],
    *,
    method: str,
    cached: bool,
    legend: Legend | None = None,
) -> VectorDataSet:
    """Keep the vectors WDS served and list the ones it could not.

    A batch is one HTTP call but one envelope per vector: confirmed live
    2026-10-02, [41690973, 999999999] gives SUCCESS for the first and FAILED
    (responseStatusCode 3) for the second, so one bad id must not fail the rest.
    Items come back in request order, but the cached copy is shared by every
    ordering of the same ids, so a failed envelope is labelled with the
    `vectorId` it echoes (confirmed live for FAILED envelopes), and only falls
    back to its position in this call's list when it carries none. For the same
    reason the series are put back in this call's order.
    """
    series: list[VectorSeries] = []
    failed: list[FailedVector] = []
    for position, item in enumerate(items):
        try:
            series.append(_series_from_json(_unwrap_one(item, method), legend))
        except (NotFound, UpstreamError) as exc:
            detail = item.get("object")
            echoed = detail.get("vectorId") if isinstance(detail, dict) else None
            if isinstance(echoed, int) and not isinstance(echoed, bool) and echoed > 0:
                vector_id = echoed
            else:
                vector_id = vector_ids[position] if position < len(vector_ids) else 0
            code = detail.get("responseStatusCode") if isinstance(detail, dict) else None
            reason = (
                f"no data for this vector (WDS responseStatusCode {code})"
                if code is not None
                else str(exc)
            )
            failed.append(FailedVector(vector_id=vector_id, reason=reason))
    place = {vector_id: n for n, vector_id in enumerate(vector_ids)}
    series.sort(key=lambda s: place.get(s.vector_id, len(place)))
    if not series and failed:
        raise NotFound(
            _m(
                f"{method}: none of the vectors {[f.vector_id for f in failed]} returned data "
                f"({failed[0].reason}).",
                f"{method} : aucun des vecteurs {[f.vector_id for f in failed]} n'a de données "
                f"({failed[0].reason}).",
            )
        )
    limits = [
        _m(
            f"{len(failed)} vector(s) returned no data, see `failed`",
            f"{len(failed)} vecteur(s) sans données, voir `failed`",
        )
        if failed
        else None,
        legend_note(legend),
    ]
    return VectorDataSet(
        series=series,
        failed=failed,
        provenance=make_provenance(
            source="statcan-wds",
            url=f"{constants.BASE_URL}{method}",
            cached=cached,
            schema_name="statcan.wds.VectorDataSet",
            limits="; ".join(n for n in limits if n) or None,
            lang=_LANG.get(),
        ),
    )


async def get_data_from_vectors_and_latest_n_periods(
    vector_ids: list[int], latest_n: int
) -> VectorDataSet:
    _check_vector_ids(vector_ids)
    vector_ids = list(dict.fromkeys(vector_ids))  # a repeated id would double its rows
    if latest_n < 1:
        raise InvalidInput(_m("latest_n must be 1 or more.", "latest_n doit être 1 ou plus."))
    if latest_n > constants.QUERY_MAX_LATEST_N or (
        len(vector_ids) * latest_n > constants.INLINE_MAX_OBSERVATIONS
    ):
        raise InvalidInput(
            _m(
                f"latest_n={latest_n} for {len(vector_ids)} vectors is too much to return "
                f"inline (at most {constants.QUERY_MAX_LATEST_N} periods and "
                f"{constants.INLINE_MAX_OBSERVATIONS:,} observations per call); ask for fewer "
                "periods or vectors, or use wds_get_full_table_download.",
                f"latest_n={latest_n} pour {len(vector_ids)} vecteurs dépasse ce qui peut être "
                f"renvoyé directement (au plus {constants.QUERY_MAX_LATEST_N} périodes et "
                f"{fr_number(constants.INLINE_MAX_OBSERVATIONS)} observations par appel) ; "
                "demandez moins de périodes ou de vecteurs, ou utilisez "
                "wds_get_full_table_download.",
            )
        )
    method = "getDataFromVectorsAndLatestNPeriods"
    cache_key = f"wds:{method}:{sorted(vector_ids)}:{latest_n}"

    async def fetch() -> list[dict[str, Any]]:
        body = [{"vectorId": v, "latestN": latest_n} for v in vector_ids]
        return await _post(method, body)

    # The data and the code legend do not depend on each other; asked together
    # they cost one round trip to StatCan instead of two.
    (items, was_cached), legend = await asyncio.gather(
        cached_fetch(cache_key, constants.CACHE_TTL_OBSERVATIONS_SECONDS, fetch),
        observation_legend(),
    )
    return _vector_data_set(items, vector_ids, method=method, cached=was_cached, legend=legend)


def check_coordinates(coordinates: list[str], latest_n: int) -> list[str]:
    """The coordinates padded to ten dimensions, in order and without repeats.

    One coordinate keeps the old rules (no inline cap on latest_n). Several are
    one POST, so they take the vector tool's limits: at most WDS_MAX_LIST pairs
    (WDS answers HTTP 416 past 300) and INLINE_MAX_OBSERVATIONS observations.
    """
    if not coordinates:
        raise InvalidInput(_m("Pass at least one coordinate.", "Indiquez au moins une coordonnée."))
    if latest_n < 1:
        raise InvalidInput(_m("latest_n must be 1 or more.", "latest_n doit être 1 ou plus."))
    padded = list(dict.fromkeys(_pad_coordinate(c) for c in coordinates))
    if len(padded) > constants.WDS_MAX_LIST:
        raise InvalidInput(
            _m(
                f"WDS takes at most {constants.WDS_MAX_LIST} coordinates per call, got "
                f"{len(padded)}; split them into several calls, or use "
                "wds_get_full_table_download for a whole table.",
                f"le WDS accepte au plus {constants.WDS_MAX_LIST} coordonnées par appel, reçu "
                f"{len(padded)} ; répartissez-les sur plusieurs appels, ou utilisez "
                "wds_get_full_table_download pour un tableau entier.",
            )
        )
    if len(padded) > 1 and (
        latest_n > constants.QUERY_MAX_LATEST_N
        or len(padded) * latest_n > constants.INLINE_MAX_OBSERVATIONS
    ):
        raise InvalidInput(
            _m(
                f"latest_n={latest_n} for {len(padded)} coordinates is too much to return "
                f"inline (at most {constants.QUERY_MAX_LATEST_N} periods and "
                f"{constants.INLINE_MAX_OBSERVATIONS:,} observations per call); ask for fewer "
                "periods or coordinates, or use wds_get_full_table_download.",
                f"latest_n={latest_n} pour {len(padded)} coordonnées dépasse ce qui peut être "
                f"renvoyé directement (au plus {constants.QUERY_MAX_LATEST_N} périodes et "
                f"{fr_number(constants.INLINE_MAX_OBSERVATIONS)} observations par appel) ; "
                "demandez moins de périodes ou de coordonnées, ou utilisez "
                "wds_get_full_table_download.",
            )
        )
    return padded


async def get_data_from_cube_pid_coords_and_latest_n_periods(
    product_id: int | str, coordinates: list[str], latest_n: int
) -> VectorData:
    """Latest N periods for one or more coordinates of a table, in one POST.

    WDS takes a list of productId/coordinate pairs and answers one envelope per
    pair, so one coordinate it cannot serve must not fail the rest (the same
    rule as getDataFromVectorsAndLatestNPeriods). The raw reply is cached an
    hour under the sorted coordinates, like the vector data, and the pairs are
    sent in that sorted order, so whichever order a caller uses shares one entry.
    A served envelope is matched to its coordinate by the coordinate it
    echoes (padded to ten dimensions, as in every fixture recorded live), or by
    its position when the echo is missing; a coordinate with no served envelope
    is explained from the table's metadata (explain_missing_coordinate).
    """
    pid = normalize_product_id(product_id)
    asked = check_coordinates(coordinates, latest_n)
    ordered = sorted(asked)
    method = "getDataFromCubePidCoordAndLatestNPeriods"
    cache_key = f"wds:{method}:{pid}:{ordered}:{latest_n}"

    async def fetch() -> list[dict[str, Any]]:
        body = [{"productId": pid, "coordinate": c, "latestN": latest_n} for c in ordered]
        return await _post(method, body)

    (items, was_cached), legend = await asyncio.gather(
        cached_fetch(cache_key, constants.CACHE_TTL_OBSERVATIONS_SECONDS, fetch),
        observation_legend(),
    )
    served: dict[str, dict[str, Any]] = {}
    for position, item in enumerate(items):
        try:
            obj = _unwrap_one(item, method)
        except (NotFound, UpstreamError):
            continue  # explained below, from the table's cached metadata
        echoed = str(obj.get("coordinate") or "")
        key = _pad_coordinate(echoed) if echoed else ""
        if key not in asked and position < len(ordered):
            key = ordered[position]
        served[key] = obj
    failed: list[FailedCoordinate] = []
    for coordinate in asked:
        if coordinate in served:
            continue
        try:
            await explain_missing_coordinate(pid, coordinate, method)
        except (NotFound, InvalidInput) as exc:
            if len(asked) == 1:
                raise
            failed.append(FailedCoordinate(product_id=pid, coordinate=coordinate, reason=str(exc)))
    if not served:
        raise NotFound(
            _m(
                f"{method}: none of the coordinates of table {pid} returned data. "
                + "; ".join(f.reason for f in failed[:3]),
                f"{method} : aucune coordonnée du tableau {pid} n'a de données. "
                + " ; ".join(f.reason for f in failed[:3]),
            )
        )
    series = [_series_from_json(served[c], legend) for c in asked if c in served]
    limits = [
        _m(
            f"{len(failed)} coordinate(s) returned no data, see `failed`",
            f"{len(failed)} coordonnée(s) sans données, voir `failed`",
        )
        if failed
        else None,
        legend_note(legend),
    ]
    first = series[0]
    return VectorData(
        product_id=first.product_id,
        coordinate=first.coordinate,
        vector_id=first.vector_id,
        observations=first.observations if len(asked) == 1 else [],
        series=series if len(asked) > 1 else None,
        failed=failed,
        provenance=make_provenance(
            source="statcan-wds",
            url=f"{constants.BASE_URL}{method}",
            cached=was_cached,
            schema_name="statcan.wds.VectorData",
            limits="; ".join(n for n in limits if n) or None,
            lang=_LANG.get(),
        ),
    )


async def get_data_from_cube_pid_coord_and_latest_n_periods(
    product_id: int | str, coordinate: str, latest_n: int
) -> VectorData:
    return await get_data_from_cube_pid_coords_and_latest_n_periods(
        product_id, [coordinate], latest_n
    )


_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$")
_MONTH = re.compile(r"^\d{4}-\d{2}$")


def _release_datetime(value: str, name: str, *, end: bool) -> str:
    """`YYYY-MM-DDTHH:MM`; a bare date is widened to the start or end of that day.

    WDS answers a bare date with HTTP 406 "Wrong date format" (confirmed live
    2026-10-02), so the format is checked here with a message that says so.
    """
    text = value.strip()
    if _DATE.match(text):
        text = f"{text}T{'23:59' if end else '00:00'}"
    if not _DATETIME.match(text):
        raise InvalidInput(
            _m(
                f"{name} must be YYYY-MM-DDTHH:MM (e.g. 2024-01-01T08:30) or YYYY-MM-DD, "
                f"got {value!r}.",
                f"{name} doit être AAAA-MM-JJTHH:MM (p. ex. 2024-01-01T08:30) ou AAAA-MM-JJ, "
                f"reçu {value!r}.",
            )
        )
    try:
        datetime.fromisoformat(text)
    except ValueError as exc:
        raise InvalidInput(
            _m(
                f"{name} is not a real date-time: {value!r}.",
                f"{name} n'est pas valide : {value!r}.",
            )
        ) from exc
    return text


def _ref_period(value: str, name: str, *, end: bool) -> str:
    """`YYYY-MM-DD`; a `YYYY-MM` month is widened to its first or last day."""
    text = value.strip()
    if _MONTH.match(text):
        year, month = int(text[:4]), int(text[5:])
        if not 1 <= month <= 12:
            raise InvalidInput(
                _m(f"{name} has no month {month}: {value!r}.", f"{name} : mois invalide {value!r}.")
            )
        day = monthrange(year, month)[1] if end else 1
        text = f"{text}-{day:02d}"
    if not _DATE.match(text):
        raise InvalidInput(
            _m(
                f"{name} must be YYYY-MM-DD (or YYYY-MM), got {value!r}.",
                f"{name} doit être AAAA-MM-JJ (ou AAAA-MM), reçu {value!r}.",
            )
        )
    try:
        date.fromisoformat(text)
    except ValueError as exc:
        raise InvalidInput(
            _m(f"{name} is not a real date: {value!r}.", f"{name} n'est pas valide : {value!r}.")
        ) from exc
    return text


async def get_bulk_vector_data_by_range(
    vector_ids: list[int], start_release_datetime: str, end_release_datetime: str
) -> VectorDataSet:
    """`start_release_datetime`/`end_release_datetime` are full
    `YYYY-MM-DDTHH:MM` (a bare date is widened to that day). Unlike every
    other WDS POST method, this one's body is a single flat object, not a
    one-item list — confirmed live; wrapping it in a list also produces a 406.
    """
    method = "getBulkVectorDataByRange"
    _check_vector_ids(vector_ids)
    vector_ids = list(dict.fromkeys(vector_ids))  # a repeated id would double its rows
    start = _release_datetime(start_release_datetime, "start_release_datetime", end=False)
    end = _release_datetime(end_release_datetime, "end_release_datetime", end=True)
    body = {
        "vectorIds": [str(v) for v in vector_ids],
        "startDataPointReleaseDate": start,
        "endDataPointReleaseDate": end,
    }
    items = await _post(method, body)
    return _vector_data_set(
        items, vector_ids, method=method, cached=False, legend=await observation_legend()
    )


def check_ref_range(start_ref_period: str, end_ref_period: str) -> None:
    """Refuse a reversed range: WDS answers it with SUCCESS and no observations.

    For the tools whose caller gives both ends. The SDMX and calc_ tools fill an open end
    with today, so a start in the future would be told to swap dates nobody passed.
    """
    start = _ref_period(start_ref_period, "start_ref_period", end=False)
    end = _ref_period(end_ref_period, "end_ref_period", end=True)
    if start > end:
        raise InvalidInput(
            _m(
                f"start_ref_period ({start}) is after end_ref_period ({end}); swap them.",
                f"start_ref_period ({start}) est postérieure à end_ref_period ({end}) ; "
                "inversez-les.",
            )
        )


async def get_data_from_vector_by_reference_period_range(
    vector_ids: list[int], start_ref_period: str, end_ref_period: str
) -> VectorDataSet:
    """`start_ref_period`/`end_ref_period` are `YYYY-MM-DD`; WDS rejects
    `YYYY-MM` with HTTP 406, so a month is widened to its first/last day."""
    method = "getDataFromVectorByReferencePeriodRange"
    _check_vector_ids(vector_ids)
    vector_ids = list(dict.fromkeys(vector_ids))  # a repeated id would double its rows
    params = {
        "vectorIds": ",".join(str(v) for v in vector_ids),
        "startRefPeriod": _ref_period(start_ref_period, "start_ref_period", end=False),
        "endReferencePeriod": _ref_period(end_ref_period, "end_ref_period", end=True),
    }
    data = await _get(method, params=params)
    return _vector_data_set(
        data, vector_ids, method=method, cached=False, legend=await observation_legend()
    )


async def get_changed_series_list() -> ChangedSeriesList:
    """Unlike getChangedCubeList, WDS documents this method as never
    accepting a date parameter — it always reflects today's changes."""
    method = "getChangedSeriesList"
    try:
        data = await _get(method)
    except DataLocked as exc:
        raise DataLocked(
            _m(
                f"{method}: StatCan has no release out today (HTTP 409: a non-release day, or "
                "before 8:30am ET). This list only ever covers today. For the tables that "
                "changed on an earlier day, call wds_get_changed_cube_list (with no date it "
                "gives the last release day, or pass date=YYYY-MM-DD).",
                f"{method} : Statistique Canada n'a rien diffusé aujourd'hui (HTTP 409 : jour "
                "sans diffusion, ou avant 8 h 30 HE). Cette liste ne porte que sur aujourd'hui. "
                "Pour les tableaux modifiés un jour antérieur, appelez "
                "wds_get_changed_cube_list (sans date, elle donne le dernier jour de diffusion ; "
                "sinon date=AAAA-MM-JJ).",
            )
        ) from exc
    # Confirmed live: the response is ONE {"status", "object"} envelope
    # whose "object" is the list of entries — not one envelope per
    # entry, which is the shape getBulkVectorDataByRange etc. use.
    entries_raw: list[dict[str, Any]] = (
        _unwrap_one(data, method) if isinstance(data, dict) else data
    )
    # `or` rather than a `.get` default: WDS sends explicit JSON null on some
    # payloads (see _observation_from_json), and int(None) raises TypeError.
    entries = [
        ChangedSeriesEntry(
            product_id=int(obj["productId"]),
            coordinate=obj.get("coordinate") or "",
            vector_id=int(obj.get("vectorId") or 0),
            release_time=obj.get("releaseTime") or "",
        )
        for obj in entries_raw
    ]
    return ChangedSeriesList(
        series=entries,
        provenance=make_provenance(
            source="statcan-wds",
            url=f"{constants.BASE_URL}{method}",
            cached=False,
            schema_name="statcan.wds.ChangedSeriesList",
            lang=_LANG.get(),
        ),
    )


async def get_changed_cube_list(date_str: str | None = None) -> ChangedCubeList:
    """Unlike getChangedSeriesList, WDS requires an explicit date here —
    a bare call with no date returns HTTP 404, not "today" by default.
    Defaults to today's date in Eastern Time (WDS's own reference
    timezone) client-side when none is given. The date must be YYYY-MM-DD:
    a DD/MM/YYYY path is a bare 404 upstream (confirmed live 2026-10-02)."""
    method = "getChangedCubeList"
    defaulted = date_str is None
    today = datetime.now(ZoneInfo("America/Toronto")).date()
    if date_str is None:
        date_str = today.isoformat()
    elif not _DATE.match(date_str.strip()):
        raise InvalidInput(
            _m(
                f"date must be YYYY-MM-DD, got {date_str!r}.",
                f"date doit être AAAA-MM-JJ, reçu {date_str!r}.",
            )
        )
    else:
        date_str = _ref_period(date_str, "date", end=False)
    note: str | None = None
    data: Any = None
    try:
        data = await _get(method, path_suffix=f"/{date_str}")
    except DataLocked:
        # WDS answers 409 for a day with no release (weekend, holiday, or today before
        # 8:30am ET; confirmed live 2026-12-30). Only an unspecified date may move back:
        # a date the caller named is never swapped for another.
        if not defaulted:
            raise
        # Ten days clears the longest holiday break between releases.
        for back in range(1, 11):
            date_str = (today - timedelta(days=back)).isoformat()
            try:
                data = await _get(method, path_suffix=f"/{date_str}")
                break
            except DataLocked:
                if back == 10:
                    raise
        note = _m(
            f"No release today ({today.isoformat()}): these are the tables of the last "
            f"release day, {date_str}.",
            f"Aucune diffusion aujourd'hui ({today.isoformat()}) : voici les tableaux du "
            f"dernier jour de diffusion, le {date_str}.",
        )
    # Same envelope shape as getChangedSeriesList — see its comment above.
    entries_raw: list[dict[str, Any]] = (
        _unwrap_one(data, method) if isinstance(data, dict) else data
    )
    entries = [
        ChangedCubeEntry(
            product_id=int(obj["productId"]), release_time=obj.get("releaseTime") or ""
        )
        for obj in entries_raw
    ]
    return ChangedCubeList(
        release_date=date_str,
        cubes=entries,
        provenance=make_provenance(
            source="statcan-wds",
            url=f"{constants.BASE_URL}{method}",
            cached=False,
            schema_name="statcan.wds.ChangedCubeList",
            limits=note,
            lang=_LANG.get(),
        ),
    )


async def get_changed_series_data_from_vector(vector_id: int) -> VectorData:
    """Newly changed points for one vector. WDS answers HTTP 404 "No changed
    data found" for a vector that did not change today: that is NotFound."""
    _check_vector_ids([vector_id])
    items = await _post("getChangedSeriesDataFromVector", [{"vectorId": vector_id}])
    obj = _unwrap_one(items[0], "getChangedSeriesDataFromVector")
    data = _vector_data_from_json(
        obj,
        source_url=f"{constants.BASE_URL}getChangedSeriesDataFromVector",
        cached=False,
        legend=await observation_legend(),
    )
    if data.vector_id != vector_id:
        raise UpstreamError(
            _m(
                f"getChangedSeriesDataFromVector returned vector {data.vector_id} for {vector_id}.",
                f"getChangedSeriesDataFromVector a renvoyé le vecteur {data.vector_id} "
                f"au lieu du vecteur {vector_id}.",
            )
        )
    return data


async def get_changed_series_data_from_cube_pid_coord(
    product_id: int | str, coordinate: str
) -> VectorData:
    """Resolve the coordinate to its vector first, then ask for that vector.

    getChangedSeriesDataFromCubePidCoord matches the coordinate in whichever
    table changed today, not in the table asked for: confirmed live
    2026-10-02, {"productId": 18100004, "coordinate": "2.2"} returned vector
    74740 of table 23100066. Going through the vector endpoint, and checking
    the table that comes back, cannot return another table's series.
    """
    pid = normalize_product_id(product_id)
    info = await get_series_info_from_cube_pid_coord(pid, coordinate)
    data = await get_changed_series_data_from_vector(info.vector_id)
    if data.product_id != pid:
        raise UpstreamError(
            _m(
                f"getChangedSeriesDataFromVector returned table {data.product_id} for a series of "
                f"table {pid}.",
                f"getChangedSeriesDataFromVector a renvoyé le tableau {data.product_id} pour une "
                f"série du tableau {pid}.",
            )
        )
    return data


async def _require_known_table(pid: int) -> None:
    """WDS hands out a download URL for any number, existing or not (confirmed
    live 2026-10-02: 99999999 gets a link that 404s), so check the inventory."""
    # Lazy import: the delta module imports this one's schemas.
    from maplestats_mcp.modules.statcan.delta.realtime import BULK_ONLY_PRODUCT_IDS

    # Three real-time tables are absent from the inventory and from
    # getCubeMetadata but their full-table zips exist (checked 2026-11-14).
    if pid in BULK_ONLY_PRODUCT_IDS:
        return
    inventory = await get_all_cubes_list(lite=True)
    if not any(c.product_id == pid for c in inventory.cubes):
        raise NotFound(
            _m(
                f"No StatCan table has productId {pid}.",
                f"Aucun tableau de Statistique Canada n'a l'identifiant {pid}.",
            )
        )


def _download_url(body: Any, method: str) -> str:
    """The link inside a download method's envelope; a FAILED one raises.

    Without the status check a FAILED envelope's error text was returned as
    the download URL.
    """
    return str(_unwrap_one(body, method)) if isinstance(body, dict) else str(body)


# StatCan announced on 2026-11-16 that it would stop serving full-table files to
# automated clients; on 2026-11-18 the {cansim} maintainer reported them behind its
# Cloudflare captcha, while from cloud hosts and the hosted MapleStats server they
# still downloaded (statcan_check_access, 2026-11-20). Which networks are blocked
# differs, so each link is checked when given, and reproduce_code's scripts download
# the file first and rebuild the table through WDS only at the captcha.
_BLOCKED_FILES = (
    (
        "Statistics Canada serves download_url to scripts from most networks, but since "
        "November 2026 answers some with a captcha (a Cloudflare check that only a person in "
        "a web browser can pass). reproduce_code's R, Python and Stata scripts for this table "
        "download the file and, at the captcha, rebuild the same rows through WDS."
    ),
    (
        "Statistique Canada sert download_url aux scripts depuis la plupart des réseaux, mais "
        "depuis novembre 2026 en bloque certains par une vérification anti-robot (un contrôle "
        "Cloudflare que seule une personne dans un navigateur peut passer). Les scripts R, "
        "Python et Stata de reproduce_code pour ce tableau téléchargent le fichier et, devant "
        "la vérification, reconstruisent les mêmes lignes par le WDS."
    ),
)
_FILE_NOTES = {
    "blocked": (
        (
            "Just now this link answered MapleStats with the captcha, not the file: open it in "
            "a browser, or use a script, which rebuilds the table through WDS."
        ),
        (
            "À l'instant, ce lien a répondu à MapleStats par la vérification, et non par le "
            "fichier : ouvrez-le dans un navigateur, ou utilisez un script, qui reconstruit le "
            "tableau par le WDS."
        ),
    ),
    "downloadable": (
        (
            "Just now this link served the file to MapleStats; that can differ by network "
            "and change without notice."
        ),
        (
            "À l'instant, ce lien servait le fichier à MapleStats ; cela peut varier selon le "
            "réseau et changer sans préavis."
        ),
    ),
}
# REF_DATE's forms: a year, a year and month, or a date.
_PERIOD = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")


async def check_file(url: str) -> Literal["downloadable", "blocked", "not_checked"]:
    """Whether StatCan serves `url` to a script now: its first bytes, or its captcha.

    A Range request reads four bytes; a server that ignores Range and declares the
    whole file is stopped by max_bytes before the body is read (TooLarge), which
    still means the file was served. Anything else leaves the link unchecked.
    """
    try:
        response = await get_raw(
            url, headers={"Range": "bytes=0-3"}, timeout=20.0, max_bytes=64 * 1024
        )
    except CloudflareChallenge:
        return "blocked"
    except TooLarge:
        return "downloadable"
    except (httpx.HTTPError, UpstreamError, UpstreamUnavailable):
        return "not_checked"
    return "downloadable" if response.content[:2] == b"PK" else "not_checked"


def _file_notes(check: str) -> list[str]:
    note = _FILE_NOTES.get(check)
    return [_m(*_BLOCKED_FILES), *([_m(*note)] if note else [])]


def _rebuild_notes(rebuild: TableRebuild | None, lang: str) -> list[str]:
    """What the WDS rebuild script does, or why the table is too big for one."""
    if rebuild is None:
        return [
            _m(
                "WDS has no metadata for this table (it is published as a file only), so it "
                "cannot be rebuilt through WDS.",
                "Le WDS n'a pas de métadonnées pour ce tableau (publié seulement en fichier) ; il "
                "ne peut donc pas être reconstruit par le WDS.",
            )
        ]
    if not rebuild.within_limit:
        return [
            _m(
                f"Rebuilding this through WDS would take about {rebuild.wds_calls:,} calls, over "
                f"the limit of {wds_table.MAX_CALLS:,}, so no script is given: pass members "
                "(dimension -> member names, see wds_get_cube_metadata) or a later start_period "
                "to keep part of the table.",
                f"Reconstruire ceci par le WDS demanderait environ {fr_number(rebuild.wds_calls)} "
                f"appels, au-delà de la limite de {fr_number(wds_table.MAX_CALLS)} ; aucun script "
                "n'est donc fourni : passez members (dimension -> noms de membres, voir "
                "wds_get_cube_metadata) ou une start_period plus récente pour garder une partie "
                "du tableau.",
            )
        ]
    return [
        _m(
            "The Python script in `scripts` rebuilds the same CSV through WDS, for a network "
            "where the file gets the captcha: same columns, order and values as StatCan's file, "
            "in the edition asked for (checked byte for byte in English and French on "
            "2026-11-18 and 2026-11-20). It asks for "
            f"{rebuild.combinations:,} member combinations in about {rebuild.wds_calls:,} WDS "
            "calls; WDS answers only the series StatCan publishes. reproduce_code writes R, "
            "Python and Stata scripts that try the file first. The idea comes from "
            "vrraiv/sixfigures.",
            "Le script Python de `scripts` reconstruit le même CSV par le WDS, pour un réseau "
            "où le fichier reçoit la vérification : mêmes colonnes, ordre et valeurs que le "
            "fichier de StatCan, dans l'édition demandée (vérifié octet par octet en anglais et "
            "en français les 2026-11-18 et 2026-11-20). Il demande "
            f"{fr_number(rebuild.combinations)} combinaisons de membres en environ "
            f"{fr_number(rebuild.wds_calls)} appels au WDS ; le WDS ne répond que pour les séries "
            "que StatCan publie. reproduce_code écrit des scripts R, Python et Stata qui essaient "
            "d'abord le fichier. L'idée vient de vrraiv/sixfigures.",
        )
    ]


def _spelling(text: Any) -> str:
    """A name with case, accents and punctuation set aside: "All-items" is "all items"."""
    return " ".join(re.sub(r"[^0-9a-z]+", " ", _fold(str(text))).split())


def _dimension_named(asked: str, dimensions: list[dict[str, Any]]) -> str | None:
    """The English name of the one dimension `asked` means, when it is not written exactly."""
    wanted = _spelling(asked)
    names = [
        (str(d.get("dimensionNameEn") or ""), _spelling(d.get("dimensionNameFr") or ""))
        for d in dimensions
    ]
    if wanted == "geo":
        return names[0][0]
    # StatCan renamed "Sex" to "Gender" in its tables; callers use both.
    other = {"sex": "gender", "gender": "sex", "sexe": "genre", "genre": "sexe"}.get(wanted)
    for test in (
        lambda n: wanted in (_spelling(n[0]), n[1]) or other in (_spelling(n[0]), n[1]),
        lambda n: any(x.startswith(f"{wanted} ") for x in (_spelling(n[0]), n[1])),
    ):
        found = [n[0] for n in names if wanted and test(n)]
        if len(found) == 1:
            return found[0]
    return None


def canonical_members(
    cube: dict[str, Any], members: dict[str, list[str]] | None
) -> dict[str, list[str]] | None:
    """`members` with near spellings of dimension and member names written as the table does.

    Only a unique match that differs in case, accents or punctuation (or a dimension's
    unique first word) is rewritten; anything else stays for _kept_members to refuse.
    """
    if not members:
        return members
    dimensions = sorted(
        list_or_empty(cube, "dimension"), key=lambda d: int(d["dimensionPositionId"])
    )
    out: dict[str, list[str]] = {}
    for key, asked in members.items():
        lowered = str(key).strip().lower()
        dimension = next(
            (
                d
                for d in dimensions
                if lowered
                in {
                    str(d.get(k) or "").strip().lower()
                    for k in ("dimensionNameEn", "dimensionNameFr")
                }
            ),
            None,
        )
        if dimension is None:
            name = _dimension_named(key, dimensions) if dimensions else None
            dimension = next((d for d in dimensions if d.get("dimensionNameEn") == name), None)
            if dimension is None:
                out[key] = asked
                continue
            key = str(name)
        every = list_or_empty(dimension, "member")
        exact = {
            str(m.get(k) or "").strip().lower()
            for m in every
            for k in ("memberNameEn", "memberNameFr", "memberId")
        }
        values = []
        for value in asked:
            text = str(value).strip().lower()
            if text not in exact:
                near = {
                    str(m.get("memberNameEn"))
                    for m in every
                    if _spelling(value)
                    in (_spelling(m.get("memberNameEn")), _spelling(m.get("memberNameFr")))
                }
                if len(near) == 1:
                    value = near.pop()
            values.append(value)
        out[key] = [*out.get(key, []), *values]
    return out


def _member_hint(dimension: dict[str, Any], missing: list[str]) -> tuple[str, str]:
    """What to write instead of `missing`: the closest names, or all of a short dimension's."""
    every = list_or_empty(dimension, "member")
    names = [str(m.get("memberNameEn") or "") for m in every]
    if len(names) <= 15:
        listed = ", ".join(repr(n) for n in names)
        return f"Its members: {listed}.", f"Ses membres : {listed}."
    spelled = {_spelling(n): n for n in names}
    close: list[str] = []
    for value in missing[:3]:
        wanted = _spelling(value)
        inside = sorted((s for s in spelled if wanted and wanted in s), key=len)[:4]
        near = difflib.get_close_matches(wanted, spelled, n=3, cutoff=0.6)
        close += [spelled[s] for s in [*inside, *near]]
    if not close and missing:
        # The rarest word of the name asked for ("rent" in "rent index"), longest first.
        for word in sorted(_spelling(missing[0]).split(), key=len, reverse=True):
            found = [n for s, n in spelled.items() if len(word) > 3 and word in s.split()]
            if found:
                close = sorted(found, key=len)[:5]
                break
    listed = ", ".join(repr(n) for n in dict.fromkeys(close))
    start_en = f"Closest names: {listed}. " if listed else ""
    start_fr = f"Noms les plus proches : {listed}. " if listed else ""
    return (
        f"{start_en}wds_get_cube_metadata(member_query=...) lists the others.",
        f"{start_fr}wds_get_cube_metadata(member_query=...) énumère les autres.",
    )


def _kept_members(
    cube: dict[str, Any], members: dict[str, list[str]] | None
) -> list[list[dict[str, Any]]]:
    """Each dimension's members that `members` keeps (all, for a dimension it does not name)."""
    members = canonical_members(cube, members)
    dimensions = sorted(
        list_or_empty(cube, "dimension"), key=lambda d: int(d["dimensionPositionId"])
    )
    names = [str(d.get("dimensionNameEn") or "") for d in dimensions]
    # A dimension or member may be named in English or French, as the script accepts.
    french = [str(d.get("dimensionNameFr") or "") for d in dimensions]
    wanted = {str(k).strip().lower(): v for k, v in (members or {}).items()}
    unknown = set(wanted) - {n.strip().lower() for n in [*names, *french]}
    if unknown:
        raise InvalidInput(
            _m(
                f"members: the table has no dimension {sorted(unknown)}. Its dimensions: "
                f"{', '.join(names)}.",
                f"members : le tableau n'a pas de dimension {sorted(unknown)}. Ses dimensions : "
                f"{', '.join(names)}.",
            )
        )
    kept: list[list[dict[str, Any]]] = []
    for dimension, name, name_fr in zip(dimensions, names, french, strict=True):
        every = list_or_empty(dimension, "member")
        asked_for = wanted.get(name.strip().lower()) or wanted.get(name_fr.strip().lower())
        if not asked_for:
            kept.append(every)
            continue
        asked = {str(a).strip().lower() for a in asked_for}

        def labels(member: dict[str, Any]) -> set[str]:
            spelled = [str(member.get(k) or "").strip() for k in ("memberNameEn", "memberNameFr")]
            # The table's CSV and web page write "Manufacturing [31-33]".
            if code := str(member.get("classificationCode") or "").strip():
                spelled += [f"{name} [{code}]" for name in spelled]
            return {name.lower() for name in spelled} | {str(member.get("memberId"))}

        found = [m for m in every if labels(m) & asked]
        matched = set().union(*(labels(m) for m in found))
        missing = sorted(asked - matched)
        if missing:
            hint_en, hint_fr = _member_hint(dimension, missing)
            raise InvalidInput(
                _m(
                    f"members: {missing} not in {name!r}. {hint_en}",
                    f"members : {missing} absent de {name!r}. {hint_fr}",
                )
            )
        kept.append(found)
    return kept


async def _rebuild(
    pid: int,
    members: dict[str, list[str]] | None,
    start_period: str | None,
    end_period: str | None,
    lang: str = "en",
) -> tuple[TableRebuild | None, list[Script]]:
    """The size of a WDS rebuild and, within the limit, its script (in `lang`'s edition)."""
    for name, value in (("start_period", start_period), ("end_period", end_period)):
        if value is not None and not _PERIOD.match(value):
            raise InvalidInput(
                _m(
                    f"{name} must look like 2020, 2020-01 or 2020-01-15 (REF_DATE's form), "
                    f"got {value!r}.",
                    f"{name} doit ressembler à 2020, 2020-01 ou 2020-01-15 (forme de REF_DATE), "
                    f"reçu {value!r}.",
                )
            )
    try:
        cube, _ = await cube_metadata_raw(pid)
    except NotFound:
        # A bulk-only table (16-10-0118) has no WDS metadata, so no rebuild.
        return None, []
    # The script matches names itself, so it gets the table's own spellings.
    members = canonical_members(cube, members)
    kept = _kept_members(cube, members)
    combinations = math.prod(len(k) for k in kept)
    latest_n = wds_table.periods_to_ask(cube, start_period)
    calls = wds_table.wds_calls(combinations, latest_n)
    rebuild = TableRebuild(
        series_in_table=int(cube.get("nbSeriesCube") or 0),
        combinations=combinations,
        periods_per_series=latest_n,
        wds_calls=calls,
        within_limit=calls <= wds_table.MAX_CALLS,
    )
    if not rebuild.within_limit:
        return rebuild, []
    code = wds_table.rebuild_script(pid, members, start_period, end_period, lang=lang)
    return rebuild, [Script(language="python", code=code, packages=["httpx[http2]"])]


async def get_full_table_download_csv(
    product_id: int | str,
    lang: str = "en",
    members: dict[str, list[str]] | None = None,
    start_period: str | None = None,
    end_period: str | None = None,
) -> FullTableDownloadLink:
    method = "getFullTableDownloadCSV"
    pid = normalize_product_id(product_id)
    await _require_known_table(pid)
    # Built before the link request, so bad members or periods fail without it.
    rebuild, scripts = await _rebuild(pid, members, start_period, end_period, lang)
    data = await _get(method, path_suffix=f"/{pid}/{lang}")
    download_url = _download_url(data, method)
    check = await check_file(download_url)
    return FullTableDownloadLink(
        product_id=pid,
        format="csv",
        language=lang,
        download_url=download_url,
        file_check=check,
        notes=[*_file_notes(check), *_rebuild_notes(rebuild, lang)],
        rebuild=rebuild,
        scripts=scripts,
        provenance=make_provenance(
            source="statcan-wds",
            url=f"{constants.BASE_URL}{method}/{pid}/{lang}",
            cached=False,
            schema_name="statcan.wds.FullTableDownloadLink",
            lang=lang,
        ),
    )


async def get_full_table_download_sdmx(product_id: int | str) -> FullTableDownloadLink:
    """Unlike getFullTableDownloadCSV, this method takes no lang segment —
    the SDMX file it links to is bilingual (English/French in the same
    document), so `language` below reflects that rather than a caller
    choice."""
    method = "getFullTableDownloadSDMX"
    pid = normalize_product_id(product_id)
    await _require_known_table(pid)
    data = await _get(method, path_suffix=f"/{pid}")
    download_url = _download_url(data, method)
    check = await check_file(download_url)
    return FullTableDownloadLink(
        product_id=pid,
        format="sdmx",
        language="en+fr",
        download_url=download_url,
        file_check=check,
        notes=_file_notes(check),
        provenance=make_provenance(
            source="statcan-wds",
            url=f"{constants.BASE_URL}{method}/{pid}",
            cached=False,
            schema_name="statcan.wds.FullTableDownloadLink",
            lang=_LANG.get(),
        ),
    )


async def get_code_sets(
    *,
    category: CodeSetCategory | None = None,
    query: str | None = None,
    limit: int = constants.CODE_SET_LIMIT_DEFAULT,
) -> CodeSets:
    """Code-set descriptions, optionally one category and/or filtered by
    description text. The full response is ~300 kB (subject, survey and
    terminated lists are long), so each category is capped at `limit`
    entries and provenance.limits says what was cut."""
    if limit < 1:
        raise InvalidInput(_m("limit must be 1 or more.", "limit doit être 1 ou plus."))
    obj, was_cached = await _code_sets_raw()
    words = _fold(query).split() if query else []
    counts: dict[str, int] = {}
    cut: list[str] = []

    def entries(
        name: str, key: str, code_field: str, en_field: str, fr_field: str
    ) -> list[CodeSetEntry]:
        raw = list_or_empty(obj, key)
        counts[name] = len(raw)
        if category is not None and category != name:
            return []
        found = [
            CodeSetEntry(
                code=int(e[code_field]),
                description_en=e.get(en_field),
                description_fr=e.get(fr_field),
            )
            for e in raw
        ]
        if words:
            found = [
                e
                for e in found
                if all(
                    w in _fold(f"{e.description_en or ''} {e.description_fr or ''}") for w in words
                )
            ]
        if len(found) > limit:
            cut.append(_m(f"{name}: {limit} of {len(found)}", f"{name} : {limit} sur {len(found)}"))
        return found[:limit]

    # Field names below are verified against a live getCodeSets response,
    # not guessed — several differ from the pattern the other categories
    # use (no "Desc" infix for survey/subject/classificationType; a
    # completely different key set for terminated).
    result = CodeSets(
        counts=counts,
        scalar=entries(
            "scalar", "scalar", "scalarFactorCode", "scalarFactorDescEn", "scalarFactorDescFr"
        ),
        frequency=entries(
            "frequency", "frequency", "frequencyCode", "frequencyDescEn", "frequencyDescFr"
        ),
        symbol=entries("symbol", "symbol", "symbolCode", "symbolDescEn", "symbolDescFr"),
        status=entries("status", "status", "statusCode", "statusDescEn", "statusDescFr"),
        uom=entries("uom", "uom", "memberUomCode", "memberUomEn", "memberUomFr"),
        survey=entries("survey", "survey", "surveyCode", "surveyEn", "surveyFr"),
        subject=entries("subject", "subject", "subjectCode", "subjectEn", "subjectFr"),
        classification_type=entries(
            "classification_type",
            "classificationType",
            "classificationTypeCode",
            "classificationTypeEn",
            "classificationTypeFr",
        ),
        security_level=entries(
            "security_level",
            "securityLevel",
            "securityLevelCode",
            "securityLevelDescEn",
            "securityLevelDescFr",
        ),
        terminated=entries("terminated", "terminated", "codeId", "codeTextEn", "codeTextFr"),
        provenance=make_provenance(
            source="statcan-wds",
            url=f"{constants.BASE_URL}getCodeSets",
            cached=was_cached,
            schema_name="statcan.wds.CodeSets",
            limits=(
                _m(
                    "capped per category (" + "; ".join(cut) + "); raise limit or narrow with "
                    "category/query",
                    "plafonné par catégorie (" + "; ".join(cut) + ") ; augmentez limit ou "
                    "précisez avec category/query",
                )
                if cut
                else None
            ),
            lang=_LANG.get(),
        ),
    )
    return result
