"""HTTP client for StatCan's Canadian International Merchandise Trade (CIMT) API.

Undocumented web-application API; see constants.py for how it was found,
the quirks confirmed live, and the reconciliation with WDS. Two kinds of
requests go to www150.statcan.gc.ca: the JSON trade methods under
/t1/cimt/rest/ (which need the application's Referer header), and the
static JavaScript code lists next to the application page (commodities,
partners, units), which are parsed here and cached for a week.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx

from maplestats_mcp.modules.statcan.cimt import constants, tariff_names
from maplestats_mcp.modules.statcan.cimt.country_names import COUNTRY_NAMES
from maplestats_mcp.modules.statcan.cimt.schemas import (
    CimtPeriods,
    CommodityMatch,
    CommoditySearchResult,
    PartnerMatch,
    PartnerSearchResult,
    ProvinceBreakdownResult,
    RankedItem,
    SeriesPoint,
    SeriesResult,
    TopCommoditiesResult,
    TopPartnersResult,
    TradeResult,
    TradeRow,
)
from maplestats_mcp.modules.statcan.lang import current_lang, say, use_lang
from maplestats_mcp.shared import path_health
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.concurrency import gather_or_cancel
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import (
    CloudflareChallenge,
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)
from maplestats_mcp.shared.executor import run_parse
from maplestats_mcp.shared.http import api_get, get_raw
from maplestats_mcp.shared.json_utils import list_or_empty
from maplestats_mcp.shared.limits import join_limits
from maplestats_mcp.shared.models import Provenance
from maplestats_mcp.shared.rate_limiter import get_limiter

_LIMITER = get_limiter(
    constants.RATE_LIMIT_SOURCE,
    rate=constants.RATE_LIMIT_PER_SECOND,
    capacity=constants.RATE_LIMIT_CAPACITY,
)
# The static code-list files are counted apart from the REST service (see
# constants.py), so a trade request never waits behind them, nor they behind it.
_CODES_LIMITER = get_limiter(
    constants.CODES_RATE_LIMIT_SOURCE,
    rate=constants.CODES_RATE_LIMIT_PER_SECOND,
    capacity=constants.CODES_RATE_LIMIT_CAPACITY,
)

_CAVEAT = (
    "Undocumented StatCan web-application API (found in the CIMT page's JavaScript); "
    "its methods and code lists may change without notice."
)
_UNIT_NOTE = "Values are Canadian dollars at current prices; quantities use the commodity's unit."
_CAVEAT_FR = (
    "API non documentée d'une application Web de Statistique Canada (trouvée dans le "
    "JavaScript de la page du CICM) ; ses méthodes et ses listes de codes peuvent changer sans "
    "préavis."
)
_UNIT_NOTE_FR = (
    "Les valeurs sont en dollars canadiens courants ; les quantités sont dans l'unité de la "
    "marchandise."
)

_PERIOD = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])(?:-01)?$")
_DIGITS = re.compile(r"^\d+$")

# The code-list files are JavaScript array literals (`var HS10 = [ ... ]`)
# whose objects end with a trailing comma before the closing brace, on its own
# line. Without those commas the array is JSON. The comma is removed only when
# a line break follows it, and a line break cannot occur inside a JSON string,
# so no value is touched. Should a file not parse that way, the regex reader
# below takes over: one object per `{ ... }`, about three times slower (1.1 s
# against 0.35 s for a synthetic 16 MB list shaped like HS10, 2026-11-09).
_TRAILING_COMMA = re.compile(r",(?=[ \t]*\r?\n\s*[}\]])")
_OBJECT = re.compile(r"\{[^{}]*\}")
_FIELD = re.compile(r'"(\w+)"\s*:\s*("(?:[^"\\]|\\.)*"|-?\d+)')

_NO_STATE = constants.ALL_STATES_ID
_WORLD_NAME = {"en": "All countries", "fr": "Tous les pays"}
_CANADA_NAME = {"en": "Canada", "fr": "Canada"}
_ALL_STATES_NAME = {"en": "All states", "fr": "Tous les États"}
_US_ALIASES = {"united states", "usa", "us", "etats unis", "etats unis d amerique"}
# The longest text read as a code (US, USA), not as part of a name.
_CODE_LENGTH = 3
_US_NAME = {"en": "United States of America", "fr": "États-Unis d'Amérique"}


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------


def _validate_lang(lang: str) -> str:
    if lang not in ("en", "fr"):
        raise InvalidInput(f"lang must be one of ('en', 'fr'), got {lang!r}.")
    return lang


def _validate_direction(direction: str) -> str:
    if direction not in constants.TRADE_TYPE:
        raise InvalidInput(
            say(
                f"direction must be 'exports' or 'imports', got {direction!r}.",
                f"direction doit être « exports » ou « imports », reçu {direction!r}.",
            )
        )
    return direction


def _validate_limit(limit: int, maximum: int) -> int:
    if limit < 1 or limit > maximum:
        raise InvalidInput(
            say(
                f"limit must be between 1 and {maximum}, got {limit}.",
                f"limit doit être entre 1 et {maximum}, reçu {limit}.",
            )
        )
    return limit


def _parse_period(value: str, name: str) -> str:
    """'2026-07' or '2026-07-01' -> '2026-07-01'. The service only knows whole months."""
    match = _PERIOD.match(value.strip())
    if not match:
        raise InvalidInput(
            say(
                f"{name} must be a month as YYYY-MM (for example 2026-07), got {value!r}.",
                f"{name} doit être un mois au format AAAA-MM (par exemple 2026-07), reçu {value!r}.",
            )
        )
    return f"{match.group(1)}-{match.group(2)}-01"


def _clean_hs(value: str, *, allow_empty: bool = True) -> str:
    code = value.replace(".", "").replace(" ", "").strip()
    if not code:
        if allow_empty:
            return ""
        raise InvalidInput(say("hs_code is required.", "hs_code est obligatoire."))
    if not _DIGITS.match(code):
        raise InvalidInput(
            say(
                f"hs_code must be digits only, got {value!r}.",
                f"hs_code ne doit contenir que des chiffres, reçu {value!r}.",
            )
        )
    # A one-digit code or an odd length is a 406 upstream (confirmed live).
    if len(code) not in (2, 4, 6, 8, 10):
        raise InvalidInput(
            say(
                f"hs_code must have 2 (chapter), 4 (heading), 6, 8 or 10 digits, got {len(code)}.",
                f"hs_code doit avoir 2 (chapitre), 4 (position), 6, 8 ou 10 chiffres, reçu {len(code)}.",
            )
        )
    return code


def _clean_chapter(value: str) -> str:
    chapter = value.strip()
    if not chapter:
        return ""
    if chapter.isdigit() and len(chapter) == 1:
        chapter = f"0{chapter}"
    if not re.match(r"^\d{2}$", chapter):
        raise InvalidInput(
            say(
                f"hs_chapter must be a 2-digit HS chapter such as '27', got {value!r}.",
                f"hs_chapter doit être un chapitre SH à 2 chiffres comme « 27 », reçu {value!r}.",
            )
        )
    return chapter


def _fold(text: str) -> str:
    """Lower-case, accent-free text for matching names ('Québec' == 'quebec')."""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return re.sub(r"[\s\-–_]+", " ", stripped.casefold()).strip()


def _unit_code(code: str) -> str | None:
    """The code lists use "BLANK" (or nothing) for goods with no quantity unit."""
    return None if code in ("", "BLANK") else code


def _month(code: str) -> str | None:
    """'200201' -> '2002-01'; the open-ended '999912' -> None."""
    if len(code) != 6 or code == "999912" or not code.isdigit():
        return None
    return f"{code[:4]}-{code[4:]}"


# ---------------------------------------------------------------------------
# Upstream access
# ---------------------------------------------------------------------------


def _map_http_error(context: str, exc: httpx.HTTPStatusError) -> Exception:
    status = exc.response.status_code
    if status == 406:
        return InvalidInput(
            say(
                f"{context}: the CIMT service rejected the parameters (HTTP 406). "
                "Check the HS code length and the partner and province codes.",
                f"{context} : le service du CICM a rejeté les paramètres (HTTP 406). Vérifiez la longueur du code SH et les codes de partenaire et de province.",
            )
        )
    if status == 404:
        return UpstreamError(
            say(
                f"{context}: HTTP 404. The CIMT service answers 404 when it no longer accepts "
                "the application's Referer header or has moved; the API is undocumented and "
                "may have changed.",
                f"{context} : HTTP 404. Le service du CICM répond 404 quand il n'accepte plus l'en-tête Referer de l'application ou qu'il a été déplacé ; cette API n'est pas documentée et peut avoir changé.",
            )
        )
    return UpstreamError(
        say(f"{context} returned HTTP {status}.", f"{context} a renvoyé HTTP {status}.")
    )


async def _get_json(context: str, url: str, referer: str) -> Any:
    await _LIMITER.acquire()
    try:
        return await api_get(url, headers={"Referer": referer})
    except httpx.HTTPStatusError as exc:
        raise _map_http_error(context, exc) from exc
    except httpx.HTTPError as exc:
        raise UpstreamUnavailable(
            say(
                f"{context} did not respond in time (already retried by shared/http.py). "
                "Try again shortly.",
                f"{context} n'a pas répondu à temps (nouvelles tentatives déjà faites). Réessayez sous peu.",
            )
        ) from exc


async def _call(path: str, direction: str, ttl: int) -> tuple[Any, bool, str]:
    """GET one CIMT method; returns (json, was_cached, url)."""
    url = f"{constants.BASE_URL}/{path}"
    referer = constants.REFERER_BY_DIRECTION[direction]

    async def fetch() -> Any:
        return await _get_json(f"statcan_cimt:{path.split('/', 1)[0]}", url, referer)

    body, was_cached = await cached_fetch(f"statcan-cimt:{url}", ttl, fetch)
    return body, was_cached, url


def _provenance(
    schema: str,
    url: str,
    *,
    cached: bool,
    latest: str | None = None,
    limits: str | None = None,
) -> Provenance:
    return make_provenance(
        source=constants.RATE_LIMIT_SOURCE,
        url=url,
        cached=cached,
        schema_name=f"statcan_cimt.{schema}",
        as_of=datetime.fromisoformat(latest).replace(tzinfo=UTC) if latest else None,
        freshness=say("monthly, 1988-01 onward", "mensuel, depuis 1988-01"),
        coverage=say(f"{_CAVEAT} {_UNIT_NOTE}", f"{_CAVEAT_FR} {_UNIT_NOTE_FR}"),
        limits=limits,
        lang=current_lang(),
    )


async def get_periods() -> CimtPeriods:
    body, was_cached, url = await _call(
        "getPeriods", "exports", constants.CACHE_TTL_PERIODS_SECONDS
    )
    try:
        first, latest = str(body["start"]), str(body["current"])
    except (KeyError, TypeError) as exc:
        raise UpstreamError(
            say(
                "getPeriods did not return start and current months.",
                "getPeriods n'a pas renvoyé les mois de début et le mois courant.",
            )
        ) from exc
    return CimtPeriods(
        first_period=first[:7],
        latest_period=latest[:7],
        provenance=_provenance("CimtPeriods", url, cached=was_cached, latest=latest),
    )


async def _bounds() -> tuple[str, str]:
    periods = await get_periods()
    return f"{periods.first_period}-01", f"{periods.latest_period}-01"


async def _check_in_range(*periods: tuple[str, str]) -> None:
    """Reject months the service has not published; it answers HTTP 500 for them."""
    first, latest = await _bounds()
    for name, value in periods:
        if value < first or value > latest:
            raise InvalidInput(
                say(
                    f"{name} {value[:7]} is outside the published range {first[:7]} to {latest[:7]}.",
                    f"{name} {value[:7]} est hors de la période publiée, de {first[:7]} à {latest[:7]}.",
                )
            )


async def _resolve_period(period: str) -> str:
    if not period.strip():
        return (await _bounds())[1]
    value = _parse_period(period, "period")
    await _check_in_range(("period", value))
    return value


# ---------------------------------------------------------------------------
# Code lists (static JavaScript files next to the application page)
# ---------------------------------------------------------------------------


def _parse_objects_regex(text: str) -> list[dict[str, str | int]]:
    objects: list[dict[str, str | int]] = []
    for match in _OBJECT.finditer(text):
        fields: dict[str, str | int] = {}
        for key, raw in _FIELD.findall(match.group(0)):
            fields[key] = raw[1:-1] if raw.startswith('"') else int(raw)
        if fields:
            objects.append(fields)
    return objects


def _parse_objects_json(text: str) -> list[dict[str, str | int]] | None:
    """The array read as JSON, or None when the file is not shaped for it."""
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end < start:
        return None
    try:
        data = json.loads(_TRAILING_COMMA.sub("", text[start : end + 1]))
    except ValueError:
        return None
    if not isinstance(data, list):
        return None
    objects: list[dict[str, str | int]] = []
    for item in data:
        if not isinstance(item, dict):
            return None
        # The same fields the regex reader keeps: strings and whole numbers.
        fields: dict[str, str | int] = {
            str(key): value
            for key, value in item.items()
            if isinstance(value, str) or (isinstance(value, int) and not isinstance(value, bool))
        }
        if fields:
            objects.append(fields)
    return objects


def _parse_objects(text: str) -> list[dict[str, str | int]]:
    objects = _parse_objects_json(text)
    return objects if objects is not None else _parse_objects_regex(text)


async def _parse_code_file(content: bytes) -> list[dict[str, str | int]]:
    # The files start with a byte-order mark.
    if len(content) < constants.CODES_THREAD_PARSE_BYTES:
        return _parse_objects(content.decode("utf-8-sig"))
    # Even as JSON the 16 MB HS10 list takes a fraction of a second, which would
    # stall every other request the server is handling; the parsing pool keeps it off
    # the event loop (asyncio.to_thread would use the default executor that DNS
    # lookups share, see shared/executor.py).
    return await run_parse(_parse_objects, content.decode("utf-8-sig"))


async def _fetch_list(name: str) -> list[dict[str, str | int]]:
    url = f"{constants.CODES_BASE_URL}/{name}.js"
    await _CODES_LIMITER.acquire()
    try:
        response = await get_raw(url, timeout=constants.CODES_TIMEOUT_SECONDS)
    except httpx.HTTPStatusError as exc:
        raise UpstreamError(
            say(
                f"statcan_cimt: code list {name}.js returned HTTP {exc.response.status_code}.",
                f"statcan_cimt : la liste de codes {name}.js a renvoyé HTTP {exc.response.status_code}.",
            )
        ) from exc
    except httpx.HTTPError as exc:
        raise UpstreamUnavailable(
            say(
                f"statcan_cimt: code list {name}.js did not respond.",
                f"statcan_cimt : la liste de codes {name}.js n'a pas répondu.",
            )
        ) from exc
    objects = await _parse_code_file(response.content)
    if not objects:
        raise UpstreamError(
            say(
                f"statcan_cimt: code list {name}.js held no entries; the format may have changed.",
                f"statcan_cimt : la liste de codes {name}.js ne contenait aucune entrée ; son format a peut-être changé.",
            )
        )
    return objects


async def _code_list(name: str) -> list[dict[str, str | int]]:
    async def fetch() -> Any:
        # While StatCan's check is challenging /n1/pub/ (seen within path_health's
        # 15 minutes), a list not already cached is not asked for again: every trade call
        # would otherwise send up to five requests the check is known to refuse, and on
        # 2026-11-24 repeated challenged requests from one address were followed by a
        # challenge on all of www150, the Web Data Service included.
        if "pub" in path_health.challenged_now():
            error = CloudflareChallenge(
                say(
                    f"statcan_cimt: code list {name}.js not requested: StatCan's Cloudflare "
                    "check challenged /n1/pub/ within the last 15 minutes.",
                    f"statcan_cimt : liste de codes {name}.js non demandée : la vérification "
                    "Cloudflare de StatCan a bloqué /n1/pub/ dans les 15 dernières minutes.",
                )
            )
            error.host = path_health.WWW150
            raise error
        return await _fetch_list(name)

    body, _ = await cached_fetch(
        f"statcan-cimt:codes:{name}", constants.CACHE_TTL_CODES_SECONDS, fetch
    )
    return body


# A commodity is (code, unit code, English, French, valid from, valid to).
type Commodity = tuple[str, str, str, str, str, str]


async def _commodities(level: str, direction: str) -> list[Commodity]:
    """The commodity list for a level; the HS8 and HS10 lists are national (Canadian) detail."""
    if level == "chapter":
        name = "chaptersF"
    elif level == "heading":
        name = "hs4F"
    elif level == "hs6":
        # The export and import pages load different HS6 lists (hs6F_X and hs6F).
        name = "hs6F_X" if direction == "exports" else "hs6F"
    else:
        name = "hs8F" if direction == "exports" else "hs10F"

    async def build() -> Any:
        entries = await _code_list(name)
        return [
            (
                str(e.get("HS", "")),
                str(e.get("UOM", "")),
                str(e.get("EN", "")),
                str(e.get("FR", "")),
                str(e.get("C_START", "")),
                str(e.get("C_END", "")),
            )
            for e in entries
        ]

    body, _ = await cached_fetch(
        f"statcan-cimt:commodities:{name}", constants.CACHE_TTL_CODES_SECONDS, build
    )
    return body


def _tariff_note(edition: str) -> str:
    return say(
        f"Commodity names come from CBSA's Customs Tariff, edition {edition} "
        "(cbsa_tariff_search), because StatCan's own list could not be loaded: the wording "
        "is the tariff's, codes retired before that edition have no name, and units are "
        "given only for 10-digit import codes.",
        f"Les noms des marchandises viennent du Tarif des douanes de l'ASFC, édition {edition} "
        "(cbsa_tariff_search), parce que la liste de Statistique Canada n'a pas pu être "
        "chargée : le libellé est celui du Tarif, les codes retirés avant cette édition sont "
        "sans nom et les unités ne sont données que pour les codes d'importation à 10 chiffres.",
    )


async def _description_lookup(
    level: str, direction: str, lang: str
) -> tuple[dict[str, tuple[str, str]], bool, str | None]:
    """code -> (description, unit code), whether no names could be had, and a source note.

    When StatCan's list fails, the names come from CBSA's tariff (tariff_names.py) and the
    note says so. With neither, the map is empty rather than an error (a name is not worth
    losing the data), and the caller says so with _names_note.
    """
    try:
        entries = await _commodities(level, direction)
    except (UpstreamError, UpstreamUnavailable):
        stored = await tariff_names.load(level, direction, lang)
        if stored is None:
            return {}, True, None
        return stored[0], False, _tariff_note(stored[1])
    index = 2 if lang == "en" else 3
    return {e[0]: (e[index], e[1]) for e in entries}, False, None


async def _unit_labels(lang: str) -> tuple[dict[str, str], bool]:
    """Unit code -> label, and whether StatCan's list failed (the tariff's units then stand in)."""
    try:
        entries = await _code_list("uom")
    except (UpstreamError, UpstreamUnavailable):
        index = 0 if lang == "en" else 1
        return {code: names[index] for code, names in tariff_names.UNIT_LABELS.items()}, True
    key = "en" if lang == "en" else "fr"
    return {str(e["id"]): str(e.get(key, "")) for e in entries if "id" in e}, False


def _join_words(words: list[str], conjunction: str) -> str:
    if len(words) == 1:
        return words[0]
    return f"{', '.join(words[:-1])} {conjunction} {words[-1]}"


def _names_note(
    *, descriptions: bool = False, units: bool = False, partners: bool = False
) -> str | None:
    """The sentence for a reply whose commodity descriptions, unit labels or partner names
    did not load (each then shows its code, or is left out)."""
    parts = [
        names
        for missing, names in (
            (descriptions, ("commodity descriptions", "descriptions des marchandises")),
            (units, ("unit labels", "libellés d'unité")),
            (partners, ("partner names", "noms des partenaires")),
        )
        if missing
    ]
    if not parts:
        return None
    en = _join_words([e for e, _ in parts], "and")
    fr = _join_words([f for _, f in parts], "et")
    return say(
        f"The {en} could not be loaded from StatCan's code lists (the request failed, or "
        "StatCan's Cloudflare check blocked it), so they are missing from this reply and "
        "codes stand in where there are any; the trade values are unaffected.",
        f"Les {fr} n'ont pas pu être chargés depuis les listes de codes de StatCan (la requête "
        "a échoué, ou la vérification Cloudflare de StatCan l'a bloquée) : ils manquent dans "
        "cette réponse et les codes les remplacent s'il y en a ; les valeurs commerciales ne "
        "sont pas touchées.",
    )


type ListError = UpstreamError | UpstreamUnavailable


async def _optional_list(name: str) -> tuple[list[dict[str, str | int]], ListError | None]:
    """A code list, or no entries and the error when it did not load.

    The lists only name what the trade service returns as codes, so a list that fails
    must not lose the data: since 2026-11-17 StatCan's Cloudflare check blocks scripts
    from /n1/pub/71-607-x, where the lists are, while the REST service still answers.
    """
    try:
        return await _code_list(name), None
    except (UpstreamError, UpstreamUnavailable) as exc:
        return [], exc


def _list_down(exc: ListError, list_en: str, list_fr: str, hint_en: str, hint_fr: str) -> ListError:
    """The error for a name that needs a code list that did not load; same class as exc."""
    error = type(exc)(
        say(
            f"statcan_cimt: the {list_en} list could not be loaded, so names cannot be "
            f"matched. {hint_en} Cause: {exc}",
            f"statcan_cimt : la liste des {list_fr} n'a pas pu être chargée, donc les noms ne "
            f"peuvent pas être reconnus. {hint_fr} Cause : {exc}",
        )
    )
    if isinstance(exc, CloudflareChallenge) and isinstance(error, CloudflareChallenge):
        error.host = exc.host
    return error


def _unique_by_id(entries: list[dict[str, str | int]]) -> list[dict[str, str | int]]:
    """countriesF.js repeats some ids (Virgin Islands, United States appears twice)."""
    return list({int(e["id"]): e for e in entries}.values())


async def _provinces() -> list[dict[str, str | int]]:
    """CIMT's province list, or the same ids and names from constants when it did not load.

    The ids are the SGC province codes, so the fallback names the same provinces.
    """
    entries, failed = await _optional_list("provinces")
    if failed is None:
        return entries
    return [{"id": pid, "en": en, "fr": fr} for pid, (en, fr) in constants.PROVINCE_NAMES.items()]


async def _countries() -> tuple[list[dict[str, str | int]], ListError | None]:
    """CIMT's country list, or the stored names (country_names.py) and the error."""
    entries, failed = await _optional_list("countriesF")
    if failed is None:
        return entries, None
    stored: list[dict[str, str | int]] = [
        {"id": cid, "c_code": iso, "en": en, "fr": fr}
        for cid, (en, fr, iso) in COUNTRY_NAMES.items()
    ]
    return stored, failed


def _stored_names_note() -> str:
    return say(
        "Country names come from a list stored in MapleStats (partners with trade in 2023 or "
        "2024, named as in table 12-10-0171-01), because StatCan's own list could not be loaded.",
        "Les noms de pays viennent d'une liste conservée dans MapleStats (partenaires ayant eu "
        "des échanges en 2023 ou en 2024, nommés comme dans le tableau 12-10-0171-01), parce que "
        "la liste de StatCan n'a pas pu être chargée.",
    )


def _country_name(entry: dict[str, str | int], lang: str) -> str:
    return str(entry.get(lang, entry.get("en", "")))


def _province_name(entry: dict[str, str | int], lang: str) -> str:
    # provinces.js writes French names with en dashes (Terre–Neuve–et–Labrador).
    return str(entry.get(lang, "")).replace("–", "-")


def _state_name(entry: dict[str, str | int], lang: str) -> str:
    return str(entry.get(f"label_{lang}", entry.get("label_en", "")))


# ---------------------------------------------------------------------------
# Resolving the caller's partner and province arguments to CIMT identifiers
# ---------------------------------------------------------------------------


def _inside(needle: str, label: str) -> bool:
    """Whether a label contains needle, as a whole word when it is short enough to be a code.

    "KR" is inside "Ukraine", "NZ" inside "Tanzania" and "AE" inside "Israel": a code the
    list lacks must not turn into another country.
    """
    folded = _fold(label)
    if len(needle) <= _CODE_LENGTH:
        return needle in re.split(r"[^\w]+", folded)
    return needle in folded


def _pick(
    value: str,
    kind: str,
    candidates: list[tuple[int, list[str]]],
    names: dict[int, str],
) -> int:
    """Find the one candidate whose id, code or name equals (or uniquely contains) value."""
    needle = _fold(value)
    if value.strip().isdigit() and int(value) in names:
        return int(value)
    # The list has no plain "United States" (it is "United States of America"), and
    # Virgin Islands appears twice, so a name alone would be ambiguous.
    if kind == "country" and needle in _US_ALIASES:
        return constants.US_ID
    if kind == "country" and needle == "uk":
        return constants.UK_ID
    exact = list(
        dict.fromkeys(cid for cid, labels in candidates if needle in {_fold(x) for x in labels})
    )
    if len(exact) == 1:
        return exact[0]
    partial = list(
        dict.fromkeys(cid for cid, labels in candidates if any(_inside(needle, x) for x in labels))
    )
    if len(exact) == 0 and len(partial) == 1:
        return partial[0]
    options = exact or partial
    if not options:
        raise NotFound(
            say(
                f"No {kind} matches {value!r}. Search with cimt_search_partners.",
                f"Aucun {kind} ne correspond à {value!r}. Cherchez avec cimt_search_partners.",
            )
        )
    shown = ", ".join(f"{names[c]} ({c})" for c in options[:6])
    raise InvalidInput(
        say(
            f"{kind} {value!r} is ambiguous: {shown}. Pass the numeric code.",
            f"{kind} {value!r} est ambigu : {shown}. Passez le code numérique.",
        )
    )


async def _resolve_country(partner: str, lang: str) -> tuple[int, str]:
    if not partner.strip() or _fold(partner) in {"world", "all", "all countries", "monde"}:
        return constants.WORLD_ID, _WORLD_NAME[lang]
    entries, failed = await _countries()
    names = {int(e["id"]): _country_name(e, lang) for e in entries}
    candidates = [
        (int(e["id"]), [str(e.get("c_code", "")), str(e.get("en", "")), str(e.get("fr", ""))])
        for e in entries
    ]
    if failed is None:
        code = _pick(partner, "country", candidates, names)
        return code, names[code]
    # The stored names, then any code: one they lack is still a code the service knows.
    if partner.strip().isdigit():
        return int(partner), names.get(int(partner), partner.strip())
    try:
        code = _pick(partner, "country", candidates, names)
    except NotFound:
        raise _list_down(
            failed,
            "trading-partner country",
            "pays partenaires",
            "Pass the numeric CIMT country code (9 is the United States), 'US', or leave "
            "partner blank for all countries.",
            "Passez le code numérique de pays du CICM (9 pour les États-Unis), « US », ou "
            "laissez partner vide pour tous les pays.",
        ) from failed
    return code, names[code]


async def _resolve_state(us_state: str, lang: str) -> tuple[int, str]:
    if not us_state.strip():
        return _NO_STATE, _ALL_STATES_NAME[lang]
    entries, failed = await _optional_list("states_codr")
    if failed is not None:
        if us_state.strip().isdigit():
            return int(us_state), us_state.strip()
        raise _list_down(
            failed,
            "US state",
            "États américains",
            "Pass the numeric CIMT state code, or leave us_state blank.",
            "Passez le code numérique d'État du CICM, ou laissez us_state vide.",
        ) from failed
    names = {int(e["id"]): _state_name(e, lang) for e in entries}
    candidates = [
        (int(e["id"]), [str(e.get("label_en", "")), str(e.get("label_fr", ""))]) for e in entries
    ]
    code = _pick(us_state, "US state", candidates, names)
    return code, names[code]


async def _resolve_province(province: str, lang: str) -> tuple[int, str]:
    if not province.strip() or _fold(province) in {"canada", "all"}:
        return constants.CANADA_ID, _CANADA_NAME[lang]
    entries = await _provinces()
    names = {int(e["id"]): _province_name(e, lang) for e in entries}
    abbreviation = constants.PROVINCE_ABBREVIATIONS.get(province.strip().upper())
    if abbreviation is not None:
        if abbreviation not in names:
            # The abbreviation table is ours; the province list is CIMT's. A
            # code missing from it means CIMT renumbered or dropped one.
            raise UpstreamError(
                say(
                    f"CIMT's province list no longer has id {abbreviation} (for {province!r}); "
                    "the province code list changed. Search with cimt_search_partners.",
                    f"La liste des provinces du CICM n'a plus l'identifiant {abbreviation} "
                    f"(pour {province!r}) ; la liste des codes de province a changé. Cherchez "
                    "avec cimt_search_partners.",
                )
            )
        return abbreviation, names[abbreviation]
    candidates = [(int(e["id"]), [str(e.get("en", "")), str(e.get("fr", ""))]) for e in entries]
    code = _pick(province, "province", candidates, names)
    return code, names[code]


async def _resolve_partner_pair(
    partner: str, us_state: str, lang: str
) -> tuple[int, str, int, str]:
    """Country and US state ids. A state implies the United States."""
    country_id, country_name = await _resolve_country(partner, lang)
    state_id, state_name = await _resolve_state(us_state, lang)
    if state_id != _NO_STATE:
        if not partner.strip():
            country_id, country_name = await _resolve_country("US", lang)
        if country_id != constants.US_ID:
            raise InvalidInput(
                say(
                    "us_state can only be used with the United States as partner.",
                    "us_state ne s'utilise qu'avec les États-Unis comme partenaire.",
                )
            )
    return country_id, country_name, state_id, state_name


# ---------------------------------------------------------------------------
# Searching code lists
# ---------------------------------------------------------------------------


def _matches(query: str, haystack: str) -> bool:
    return all(token in haystack for token in _fold(query).split())


async def search_commodities(
    query: str = "",
    *,
    direction: str = "exports",
    level: str = "hs6",
    lang: str = "en",
    limit: int = constants.SEARCH_LIMIT_DEFAULT,
) -> CommoditySearchResult:
    """Search HS commodity codes by code prefix or by words in either language."""
    use_lang(lang)
    lang = _validate_lang(lang)
    direction = _validate_direction(direction)
    _validate_limit(limit, constants.SEARCH_LIMIT_MAX)
    if level not in ("chapter", "heading", "hs6", "national"):
        raise InvalidInput(
            say(
                f"level must be chapter, heading, hs6 or national, got {level!r}.",
                f"level doit être chapter, heading, hs6 ou national, reçu {level!r}.",
            )
        )

    tariff_note: str | None = None
    try:
        entries = await _commodities(level, direction)
    except (UpstreamError, UpstreamUnavailable) as exc:
        stored = await tariff_names.load(level, direction, lang)
        if stored is None:
            raise _list_down(
                exc,
                "HS commodity",
                "marchandises SH",
                "cbsa_tariff_search finds HS codes and their descriptions; the other cimt_ "
                "tools still take a code (hs_code).",
                "cbsa_tariff_search trouve les codes SH et leurs descriptions ; les autres "
                "outils cimt_ acceptent toujours un code (hs_code).",
            ) from exc
        tariff_note = _tariff_note(stored[1])
        # One language is loaded, so the same wording fills both columns.
        entries = [(code, unit, name, name, "", "") for code, (name, unit) in stored[0].items()]
    units, units_failed = await _unit_labels(lang)
    text_index = 2 if lang == "en" else 3
    needle = query.strip().replace(".", "")
    by_code = bool(needle) and needle.isdigit()
    found = [
        e
        for e in entries
        if not needle
        or (e[0].startswith(needle) if by_code else _matches(needle, _fold(f"{e[2]} {e[3]}")))
    ]
    # An exact code first, then codes still in use before retired ones, then code order.
    found.sort(key=lambda e: (e[0] != needle, _month(e[5]) is not None, e[0]))
    matches = [
        CommodityMatch(
            code=e[0],
            level=level,
            description=e[text_index],
            unit_code=_unit_code(e[1]),
            unit=units.get(e[1]) or None,
            valid_from=_month(e[4]),
            valid_to=_month(e[5]),
        )
        for e in found[:limit]
    ]
    return CommoditySearchResult(
        query=query,
        direction=direction,
        level=level,
        commodities=matches,
        returned_count=len(matches),
        total_matched=len(found),
        provenance=_provenance(
            "CommoditySearchResult",
            f"{constants.CODES_BASE_URL}/{'exp' if direction == 'exports' else 'imp'}-eng.htm",
            cached=True,
            limits=join_limits(
                say(
                    f"Showing up to {limit} of {len(found)} matching codes.",
                    f"Jusqu'à {limit} des {len(found)} codes correspondants affichés.",
                ),
                tariff_note,
                _names_note(
                    units=units_failed and any(m.unit_code and not m.unit for m in matches)
                ),
            ),
        ),
    )


async def search_partners(
    query: str = "",
    *,
    kind: str = "country",
    lang: str = "en",
    limit: int = constants.SEARCH_LIMIT_DEFAULT,
) -> PartnerSearchResult:
    """Search trading-partner countries, US states or Canadian provinces by name or code."""
    use_lang(lang)
    lang = _validate_lang(lang)
    _validate_limit(limit, constants.SEARCH_LIMIT_MAX)
    if kind not in ("country", "us_state", "province"):
        raise InvalidInput(
            say(
                f"kind must be country, us_state or province, got {kind!r}.",
                f"kind doit être country, us_state ou province, reçu {kind!r}.",
            )
        )

    rows: list[PartnerMatch] = []
    stored_note: str | None = None
    if kind == "country":
        rows.append(PartnerMatch(kind=kind, code=constants.WORLD_ID, name=_WORLD_NAME[lang]))
        countries, failed = await _countries()
        if failed is not None:
            stored_note = _stored_names_note()
        for e in _unique_by_id(countries):
            rows.append(
                PartnerMatch(
                    kind=kind,
                    code=int(e["id"]),
                    iso_code=str(e.get("c_code", "")) or None,
                    name=_country_name(e, lang),
                    valid_from=_month(str(e.get("c_start", ""))),
                    valid_to=_month(str(e.get("c_end", ""))),
                )
            )
    elif kind == "us_state":
        states, failed = await _optional_list("states_codr")
        if failed is not None:
            raise _list_down(
                failed,
                "US state",
                "États américains",
                "cimt_get_top_partners with view='us_state' lists the largest states by code.",
                "cimt_get_top_partners avec view='us_state' donne les principaux États par code.",
            ) from failed
        for e in states:
            rows.append(PartnerMatch(kind=kind, code=int(e["id"]), name=_state_name(e, lang)))
    else:
        rows.append(PartnerMatch(kind=kind, code=constants.CANADA_ID, name=_CANADA_NAME[lang]))
        abbreviations = {v: k for k, v in constants.PROVINCE_ABBREVIATIONS.items()}
        for e in await _provinces():
            rows.append(
                PartnerMatch(
                    kind=kind,
                    code=int(e["id"]),
                    iso_code=abbreviations.get(int(e["id"])),
                    name=_province_name(e, lang),
                )
            )

    needle = _fold(query)
    if kind == "country" and needle == "uk":
        needle = "gb"  # its ISO code; "uk" alone is found only inside "Ukraine"
    found = [
        r
        for r in rows
        if not needle
        or needle == str(r.code)
        or needle == _fold(r.iso_code or "")
        or _matches(needle, _fold(f"{r.name} {r.iso_code or ''}"))
    ]
    # An exact id or code ("AB", "553") ahead of names that merely contain it.
    found.sort(key=lambda r: not (needle and needle in (str(r.code), _fold(r.iso_code or ""))))
    shown = found[:limit]
    return PartnerSearchResult(
        query=query,
        kind=kind,
        partners=shown,
        returned_count=len(shown),
        total_matched=len(found),
        provenance=_provenance(
            "PartnerSearchResult",
            f"{constants.CODES_BASE_URL}/countriesF.js",
            cached=True,
            limits=join_limits(
                say(
                    f"Showing up to {limit} of {len(found)} matches.",
                    f"Jusqu'à {limit} des {len(found)} correspondances affichées.",
                ),
                stored_note,
            ),
        ),
    )


# ---------------------------------------------------------------------------
# Trade data
# ---------------------------------------------------------------------------


def _check_hs_for_level(hs_code: str, hs_level: str, direction: str) -> None:
    if hs_level not in ("hs6", "national"):
        raise InvalidInput(
            say(
                f"hs_level must be 'hs6' or 'national', got {hs_level!r}.",
                f"hs_level doit être « hs6 » ou « national », reçu {hs_level!r}.",
            )
        )
    # The service matches a code by prefix only at the level the flag selects;
    # a longer code returns no rows (confirmed live), so say so up front.
    longest = 6 if hs_level == "hs6" else (8 if direction == "exports" else 10)
    if len(hs_code) > longest:
        hint = "pass hs_level='national'" if hs_level == "hs6" else "use a shorter code"
        raise InvalidInput(
            say(
                f"A {len(hs_code)}-digit code does not match at hs_level={hs_level!r} for "
                f"{direction}: {hint}.",
                f"Un code à {len(hs_code)} chiffres ne correspond pas à hs_level={hs_level!r} pour {direction} : {hint}.",
            )
        )


def _months_in_year(year: str, latest: str) -> int:
    """Months an annualized row sums: every published month of its year. The service ignores
    the months asked for (checked 2026-12-26: 2025-04 to 2025-12, 2025-01 to 2025-10 and
    2025-01 to 2025-12 give the same 2025), so only the latest year can be part of a year."""
    return int(latest[5:7]) if year == latest[:4] else 12


def _annualized_note(start: str, end: str, latest: str) -> str | None:
    """What an annualized row sums, when it is not the whole years asked for."""
    notes: list[str | None] = []
    months = _months_in_year(end[:4], latest)
    if months < 12:
        notes.append(
            say(
                f"{end[:4]} is a part-year total: {latest[:4]}-01 to {latest[:7]}, {months} of 12 "
                "months. Do not compare it with a whole year.",
                f"{end[:4]} est un total partiel : {latest[:4]}-01 à {latest[:7]}, {months} mois "
                "sur 12. Ne le comparez pas à une année complète.",
            )
        )
    if start[5:7] != "01" or (end[5:7] != "12" and end != latest):
        notes.append(
            say(
                "annualize sums every published month of each year, whatever the months in "
                "from_period and to_period; for part of a year, leave it out and add the months.",
                "annualize additionne tous les mois publiés de chaque année, quels que soient les "
                "mois de from_period et to_period ; pour une partie d'année, omettez-le et "
                "additionnez les mois.",
            )
        )
    return join_limits(*notes)


def _province_path(province_ids: list[int]) -> str:
    return f"({','.join(str(i) for i in province_ids)})"


async def get_trade(
    direction: str,
    from_period: str,
    to_period: str,
    *,
    hs_code: str = "",
    partner: str = "",
    us_state: str = "",
    provinces: list[str] | None = None,
    hs_level: str = "hs6",
    annualize: bool = False,
    limit: int = constants.ROWS_DEFAULT,
    lang: str = "en",
) -> TradeResult:
    """Merchandise trade rows by month (or calendar year), commodity, partner and province."""
    use_lang(lang)
    lang = _validate_lang(lang)
    direction = _validate_direction(direction)
    _validate_limit(limit, constants.ROWS_MAX)
    hs = _clean_hs(hs_code)
    _check_hs_for_level(hs, hs_level, direction)
    start = _parse_period(from_period, "from_period")
    end = _parse_period(to_period, "to_period")
    if start > end:
        raise InvalidInput(
            say(
                f"from_period {start[:7]} is after to_period {end[:7]}.",
                f"from_period {start[:7]} est après to_period {end[:7]}.",
            )
        )

    async def report() -> tuple[Any, bool, str]:
        await _check_in_range(("from_period", start), ("to_period", end))
        country_id, _, state_id, _ = await _resolve_partner_pair(partner, us_state, lang)
        province_ids = [(await _resolve_province(p, lang))[0] for p in (provinces or [])]
        # (1, 35) returns Canada only (confirmed live), so a list with 1 is just Canada.
        if constants.CANADA_ID in province_ids or not province_ids:
            province_ids = [constants.CANADA_ID]
        province_ids = sorted(set(province_ids))

        path = "/".join(
            [
                "getReport",
                _province_path(province_ids),
                str(country_id),
                str(state_id),
                hs or "0",
                "1" if hs_level == "hs6" else "0",
                str(limit),
                str(constants.TRADE_TYPE[direction]),
                "1" if annualize else "0",
                start,
                end,
            ]
        )
        return await _call(path, direction, constants.CACHE_TTL_DATA_SECONDS)

    # The code lists that name the rows load while the periods and the trade
    # rows are fetched: they have their own rate limit, and resolving the
    # partner or province waits on the same in-flight list rather than asking
    # twice. The largest list starts first.
    (
        (body, was_cached, url),
        (descriptions, descriptions_failed, tariff_note),
        (country_list, countries_failed),
        (state_list, states_failed),
        province_list,
        (units, units_failed),
    ) = await gather_or_cancel(
        report(),
        _description_lookup("hs6" if hs_level == "hs6" else "national", direction, lang),
        _countries(),
        _optional_list("states_codr"),
        _provinces(),
        _unit_labels(lang),
    )
    raw_rows = list_or_empty(body, "trade")
    total = int(body.get("count") or len(raw_rows))
    _, latest = await _bounds()  # cached: report() has just read it

    countries = {int(e["id"]): _country_name(e, lang) for e in country_list}
    states = {int(e["id"]): _state_name(e, lang) for e in state_list}
    province_names = {int(e["id"]): _province_name(e, lang) for e in province_list}
    province_names[constants.CANADA_ID] = _CANADA_NAME[lang]
    countries[constants.WORLD_ID] = _WORLD_NAME[lang]
    # Named even when the country list did not load: most rows are the United States.
    countries.setdefault(constants.US_ID, _US_NAME[lang])

    rows: list[TradeRow] = []
    for r in raw_rows:
        code = str(r["H"])
        description, unit_code = descriptions.get(code, (None, ""))
        state = int(r["S"])
        rows.append(
            TradeRow(
                period=str(r["T"])[:4] if annualize else str(r["T"])[:7],
                months_covered=_months_in_year(str(r["T"])[:4], latest) if annualize else None,
                hs_code=code,
                hs_description=description,
                partner_code=int(r["C"]),
                partner=countries.get(int(r["C"]), str(r["C"])),
                us_state_code=None if state == _NO_STATE else state,
                us_state=None if state == _NO_STATE else states.get(state, str(state)),
                province_code=int(r["P"]),
                province=province_names.get(int(r["P"]), str(r["P"])),
                value_cad=float(r["V"]),
                quantity=float(r["Q"]) if r.get("Q") is not None else None,
                unit_code=_unit_code(unit_code),
                unit=units.get(unit_code) or None,
            )
        )
    rows.sort(key=lambda row: (row.period, -row.value_cad))
    truncated = total > len(rows)
    return TradeResult(
        direction=direction,
        hs_level=hs_level,
        annualized=annualize,
        from_period=start[:7],
        to_period=end[:7],
        rows=rows,
        returned_count=len(rows),
        total_count=total,
        truncated=truncated,
        returned_value_cad=sum(row.value_cad for row in rows),
        provenance=_provenance(
            "TradeResult",
            url,
            cached=was_cached,
            latest=end,
            limits=join_limits(
                say(
                    f"Row limit {limit}; the query matches {total} rows, so the rows returned are "
                    "an arbitrary subset. Narrow the commodity, partner, province or period.",
                    f"Limite de {limit} lignes ; la requête correspond à {total} lignes, donc les "
                    "lignes renvoyées en sont un sous-ensemble arbitraire. Précisez la "
                    "marchandise, le partenaire, la province ou la période.",
                )
                if truncated
                else say(
                    f"Row limit {limit}; not reached.",
                    f"Limite de {limit} lignes ; non atteinte.",
                ),
                _annualized_note(start, end, latest) if annualize else None,
                tariff_note,
                _names_note(
                    descriptions=descriptions_failed,
                    units=units_failed and any(not r.unit for r in rows),
                    partners=(
                        countries_failed is not None
                        and any(row.partner_code not in countries for row in rows)
                    )
                    or (states_failed is not None and any(r.us_state_code for r in rows)),
                ),
                _stored_names_note() if countries_failed is not None else None,
            ),
        ),
    )


def _ranked(
    items: list[dict[str, Any]],
    key: str,
    names: Callable[[str], str],
    total: float | None,
) -> list[RankedItem]:
    ranked: list[RankedItem] = []
    for position, item in enumerate(items, start=1):
        value = float(item["V"])
        code = str(item[key])
        ranked.append(
            RankedItem(
                rank=position,
                code=code,
                name=names(code),
                value_cad=value,
                share_of_total=value / total if total else None,
            )
        )
    return ranked


async def get_top_partners(
    direction: str,
    *,
    period: str = "",
    hs_chapter: str = "",
    province: str = "",
    view: str = "country",
    lang: str = "en",
) -> TopPartnersResult:
    """The 15 largest partners (countries, or US states) for one month."""
    use_lang(lang)
    lang = _validate_lang(lang)
    direction = _validate_direction(direction)
    if view not in ("country", "us_state"):
        raise InvalidInput(
            say(
                f"view must be 'country' or 'us_state', got {view!r}.",
                f"view doit être « country » ou « us_state », reçu {view!r}.",
            )
        )
    chapter = _clean_chapter(hs_chapter)
    country_id = constants.WORLD_ID if view == "country" else constants.US_ID

    async def top() -> tuple[str, str, tuple[Any, bool, str]]:
        refper = await _resolve_period(period)
        province_id, province_name = await _resolve_province(province, lang)
        path = "/".join(
            [
                "getTopPartners",
                refper,
                str(province_id),
                str(country_id),
                str(_NO_STATE),
                chapter or "0",
                "0" if view == "country" else "1",
                str(constants.TRADE_TYPE[direction]),
            ]
        )
        return refper, province_name, await _call(path, direction, constants.CACHE_TTL_DATA_SECONDS)

    # Only the list that names this view's partners, loaded alongside the data.
    (
        (refper, province_name, (body, was_cached, url)),
        (names, names_failed),
    ) = await gather_or_cancel(
        top(), _countries() if view == "country" else _optional_list("states_codr")
    )
    name_of = _country_name if view == "country" else _state_name
    lookup = {str(e["id"]): name_of(e, lang) for e in names}
    if view == "country":
        lookup.setdefault(str(constants.US_ID), _US_NAME[lang])
    total = float(body.get("total") or 0)
    items = _ranked(list_or_empty(body, "trade"), "C", lambda c: lookup.get(c, c), total)
    return TopPartnersResult(
        direction=direction,
        period=refper[:7],
        view=view,
        hs_chapter=chapter or None,
        province=province_name,
        total_value_cad=total,
        partners=items,
        returned_count=len(items),
        provenance=_provenance(
            "TopPartnersResult",
            url,
            cached=was_cached,
            latest=refper,
            limits=join_limits(
                say(
                    "The service returns its 15 largest partners only.",
                    "Le service ne renvoie que ses 15 plus grands partenaires.",
                ),
                _names_note(
                    partners=names_failed is not None and any(p.code not in lookup for p in items)
                ),
                _stored_names_note() if names_failed is not None and view == "country" else None,
            ),
        ),
    )


async def get_top_commodities(
    direction: str,
    *,
    period: str = "",
    hs_chapter: str = "",
    province: str = "",
    partner: str = "",
    us_state: str = "",
    hs_level: str = "hs6",
    lang: str = "en",
) -> TopCommoditiesResult:
    """The largest commodities for one month, optionally within a chapter, partner or province."""
    use_lang(lang)
    lang = _validate_lang(lang)
    direction = _validate_direction(direction)
    if hs_level not in ("hs6", "national"):
        raise InvalidInput(
            say(
                f"hs_level must be 'hs6' or 'national', got {hs_level!r}.",
                f"hs_level doit être « hs6 » ou « national », reçu {hs_level!r}.",
            )
        )
    chapter = _clean_chapter(hs_chapter)

    async def top() -> tuple[str, str, str, int, str, tuple[Any, bool, str]]:
        refper = await _resolve_period(period)
        province_id, province_name = await _resolve_province(province, lang)
        country_id, country_name, state_id, state_name = await _resolve_partner_pair(
            partner, us_state, lang
        )
        path = "/".join(
            [
                "getTopCommodities",
                refper,
                str(province_id),
                str(country_id),
                str(state_id),
                chapter or "0",
                "1" if hs_level == "hs6" else "0",
                str(constants.TRADE_TYPE[direction]),
            ]
        )
        fetched = await _call(path, direction, constants.CACHE_TTL_DATA_SECONDS)
        return refper, province_name, country_name, state_id, state_name, fetched

    # The commodity names load alongside the data (see get_trade).
    (
        (refper, province_name, country_name, state_id, state_name, (body, was_cached, url)),
        (descriptions, descriptions_failed, tariff_note),
    ) = await gather_or_cancel(
        top(), _description_lookup("hs6" if hs_level == "hs6" else "national", direction, lang)
    )
    items = _ranked(
        list_or_empty(body, "trade"), "H", lambda c: descriptions.get(c, (c, ""))[0], None
    )
    # Shares need the total of every commodity, which the service does not send.
    return TopCommoditiesResult(
        direction=direction,
        period=refper[:7],
        hs_level=hs_level,
        hs_chapter=chapter or None,
        province=province_name,
        partner=state_name if state_id != _NO_STATE else country_name,
        commodities=items,
        returned_count=len(items),
        provenance=_provenance(
            "TopCommoditiesResult",
            url,
            cached=was_cached,
            latest=refper,
            limits=join_limits(
                say(
                    "The service returns its largest commodities only (about 25).",
                    "Le service ne renvoie que ses principales marchandises (environ 25).",
                ),
                tariff_note,
                # Each commodity's name then falls back to its code.
                _names_note(descriptions=descriptions_failed),
            ),
        ),
    )


async def get_province_breakdown(
    direction: str,
    *,
    period: str = "",
    hs_chapter: str = "",
    partner: str = "",
    us_state: str = "",
    lang: str = "en",
) -> ProvinceBreakdownResult:
    """Trade by province for one month. Exports: province of origin. Imports: of clearance."""
    use_lang(lang)
    lang = _validate_lang(lang)
    direction = _validate_direction(direction)
    chapter = _clean_chapter(hs_chapter)

    async def breakdown() -> tuple[str, str, int, str, tuple[Any, bool, str]]:
        refper = await _resolve_period(period)
        country_id, country_name, state_id, state_name = await _resolve_partner_pair(
            partner, us_state, lang
        )
        path = "/".join(
            [
                "getProvinces",
                refper,
                str(country_id),
                str(state_id),
                chapter or "0",
                str(constants.TRADE_TYPE[direction]),
            ]
        )
        fetched = await _call(path, direction, constants.CACHE_TTL_DATA_SECONDS)
        return refper, country_name, state_id, state_name, fetched

    # The province names load alongside the data (see get_trade).
    (
        (refper, country_name, state_id, state_name, (body, was_cached, url)),
        province_list,
    ) = await gather_or_cancel(breakdown(), _provinces())
    names = {str(e["id"]): _province_name(e, lang) for e in province_list}
    domestic = float(body.get("domestic") or 0)
    reexports = float(body.get("reexports") or 0)
    items = _ranked(
        list_or_empty(body, "trade"), "P", lambda c: names.get(c, c), domestic + reexports
    )
    return ProvinceBreakdownResult(
        direction=direction,
        period=refper[:7],
        partner=state_name if state_id != _NO_STATE else country_name,
        hs_chapter=chapter or None,
        domestic_value_cad=domestic,
        reexport_value_cad=reexports,
        provinces=items,
        returned_count=len(items),
        provenance=_provenance(
            "ProvinceBreakdownResult",
            url,
            cached=was_cached,
            latest=refper,
            limits=say(
                "Province values are exports domestic plus re-exports shipped from the province.",
                "Les valeurs provinciales sont les exportations de produits canadiens plus les "
                "réexportations expédiées depuis la province.",
            )
            if direction == "exports"
            else say(
                "Province values are imports by province of clearance (where they cleared "
                "customs), not of final use: provinces with ports, border crossings or "
                "warehouses are overstated.",
                "Les valeurs provinciales sont les importations selon la province de dédouanement, "
                "et non d'utilisation finale : les provinces qui ont des ports, des postes "
                "frontaliers ou des entrepôts sont surestimées.",
            ),
        ),
    )


async def get_series(
    direction: str,
    hs_code: str,
    *,
    period: str = "",
    partner: str = "",
    us_state: str = "",
    province: str = "",
    lang: str = "en",
) -> SeriesResult:
    """A five-year monthly series ending at `period`, for a chapter or one commodity."""
    use_lang(lang)
    lang = _validate_lang(lang)
    direction = _validate_direction(direction)
    hs = _clean_hs(hs_code, allow_empty=False)
    if len(hs) == 4:
        raise InvalidInput(
            say(
                "hs_code must be a 2-digit chapter or a 6-, 8- or 10-digit commodity; "
                "the service has no 4-digit series.",
                "hs_code doit être un chapitre à 2 chiffres ou une marchandise à 6, 8 ou 10 chiffres ; le service n'a aucune série à 4 chiffres.",
            )
        )
    if len(hs) == 2:
        method = "getChapterChart"
    else:
        method = "getCommodityChart"

    async def chart() -> tuple[str, str, str, int, str, tuple[Any, bool, str]]:
        refper = await _resolve_period(period)
        province_id, province_name = await _resolve_province(province, lang)
        country_id, country_name, state_id, state_name = await _resolve_partner_pair(
            partner, us_state, lang
        )
        path = "/".join(
            [
                method,
                refper,
                str(province_id),
                str(country_id),
                str(state_id),
                hs,
                str(constants.TRADE_TYPE[direction]),
            ]
        )
        fetched = await _call(path, direction, constants.CACHE_TTL_DATA_SECONDS)
        return refper, province_name, country_name, state_id, state_name, fetched

    # A commodity's unit comes from its code list and the unit labels; both
    # load alongside the data (see get_trade). A chapter series has no unit.
    names_failed = units_failed = False
    tariff_note: str | None = None
    descriptions: dict[str, tuple[str, str]] = {}
    labels: dict[str, str] = {}
    if method == "getCommodityChart":
        level = "hs6" if len(hs) == 6 else "national"
        (
            (refper, province_name, country_name, state_id, state_name, fetched),
            (descriptions, names_failed, tariff_note),
            (labels, units_failed),
        ) = await gather_or_cancel(
            chart(), _description_lookup(level, direction, lang), _unit_labels(lang)
        )
    else:
        refper, province_name, country_name, state_id, state_name, fetched = await chart()
    body, was_cached, url = fetched
    measures = constants.ESTIMATE_MEASURES[direction]
    points: list[SeriesPoint] = []
    for item in list_or_empty(body, "chart"):
        if method == "getChapterChart":
            points.append(
                SeriesPoint(period=str(item["T"])[:7], measure="value", value=float(item["V"]))
            )
        else:
            flag = int(item["E"])
            points.append(
                SeriesPoint(
                    period=str(item["R"])[:7],
                    measure=measures.get(flag, f"estimate_{flag}"),
                    value=float(item["V"]),
                )
            )
    points.sort(key=lambda p: (p.period, p.measure))
    _, unit_code = descriptions.get(hs, ("", ""))
    unit = labels.get(unit_code) if unit_code else None
    # A failed list matters only when the commodity has a unit left unnamed. The tariff
    # gives units for 10-digit imports only, so other stored units stay unknown.
    units_failed = units_failed and not unit and (bool(unit_code) or tariff_note is not None)
    return SeriesResult(
        direction=direction,
        hs_code=hs,
        partner=state_name if state_id != _NO_STATE else country_name,
        province=province_name,
        from_period=points[0].period if points else refper[:7],
        to_period=points[-1].period if points else refper[:7],
        unit=unit,
        points=points,
        returned_count=len(points),
        provenance=_provenance(
            "SeriesResult",
            url,
            cached=was_cached,
            latest=refper,
            limits=join_limits(
                say(
                    "Five years of months ending at the requested period. Exports: total exports "
                    "are domestic_value plus reexport_value.",
                    "Cinq ans de mois se terminant à la période demandée. Exportations : le total "
                    "des exportations est domestic_value plus reexport_value.",
                )
                if direction == "exports" and method == "getCommodityChart"
                else say(
                    "Five years of months ending at the requested period.",
                    "Cinq ans de mois se terminant à la période demandée.",
                ),
                # The unit comes from the commodity list, so a failed list loses it too.
                tariff_note,
                _names_note(units=names_failed or units_failed),
            ),
        ),
    )
