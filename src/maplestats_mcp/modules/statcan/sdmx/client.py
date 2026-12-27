"""HTTP client for StatCan's SDMX REST API.

Parses SDMX-ML (XML) directly -- confirmed live that StatCan's SDMX REST
endpoint ignores format=jsondata/sdmx-json and any Accept header, always
returning SDMX 2.1 Generic Data XML for data queries and structure-message
XML for structure queries. See constants.py for the confirmation note.

Live behaviour this client is built around (verified 2026-10-02): the
structure document is empty (HTTP 200, zero bytes) or cut off for some
large tables, so data queries never need it (the dataflow id is always
DF_<productId>) and structure requests fall back to WDS getCubeMetadata,
whose members equal the SDMX codelists.
"""

from __future__ import annotations

import asyncio
import itertools
import math
import re
from datetime import date
from typing import Any
from xml.etree.ElementTree import Element, ParseError

import httpx

# defusedxml, not stdlib xml.etree, to guard against entity-expansion
# ("billion laughs") DoS in the XML this module parses -- StatCan is a
# trusted host today, but there's no reason to carry that risk when a
# drop-in replacement removes it for free. `Element` itself is just a
# plain data structure (not a parser) and is safe to import from
# stdlib for the type hints below.
from defusedxml import DefusedXmlException
from defusedxml import ElementTree as defused_ET

from maplestats_mcp.modules.statcan.lang import say
from maplestats_mcp.modules.statcan.sdmx import constants
from maplestats_mcp.modules.statcan.sdmx.schemas import (
    SdmxCode,
    SdmxData,
    SdmxDimension,
    SdmxObservation,
    SdmxOrKey,
    SdmxSeries,
    SdmxStructure,
)
from maplestats_mcp.modules.statcan.wds import client as wds_client
from maplestats_mcp.modules.statcan.wds import constants as wds_constants
from maplestats_mcp.modules.statcan.wds import transforms as wds_transforms
from maplestats_mcp.modules.statcan.wds.auto_notes import span_note
from maplestats_mcp.modules.statcan.wds.client import Legend
from maplestats_mcp.modules.statcan.wds.transforms import TransformRequest
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.concurrency import gather_or_cancel
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import (
    CloudflareChallenge,
    DataLocked,
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)
from maplestats_mcp.shared.http import get_raw
from maplestats_mcp.shared.i18n import fr_number
from maplestats_mcp.shared.newer_data import newer_data_note
from maplestats_mcp.shared.rate_limiter import get_limiter
from maplestats_mcp.shared.transform import (
    PERIODS_PER_YEAR,
    extra_months,
    parse_period,
    period_end,
    period_label,
    shift_months,
    source_periods_needed,
)

NS = constants.SDMX_NS

_PERIOD = re.compile(constants.PERIOD_PATTERN)
_KEY = re.compile(r"^[A-Za-z0-9_+.\-]*$")

# Said whenever an answer came from WDS because SDMX showed StatCan's captcha.
_BLOCKED_NOTE_EN = (
    "Statistics Canada now answers automated requests to its SDMX service with a "
    "Cloudflare check only a person in a browser can pass (since November 2026), so "
    "MapleStats read this from StatCan's Web Data Service (WDS) instead: the same "
    "table, members, values and status codes."
)
_BLOCKED_NOTE_FR = (
    "Statistique Canada répond désormais aux requêtes automatisées vers son service SDMX "
    "par une vérification Cloudflare que seule une personne dans un navigateur peut "
    "passer (depuis novembre 2026) ; MapleStats a donc lu ceci dans le Service de "
    "données Web (WDS) de StatCan : le même tableau, les mêmes membres, valeurs et codes "
    "de statut."
)


def _blocked_note(lang: str) -> str:
    return _say(lang, _BLOCKED_NOTE_EN, _BLOCKED_NOTE_FR)


def _qn(prefix: str, tag: str) -> str:
    return f"{{{NS[prefix]}}}{tag}"


def _limiter():
    return get_limiter(
        constants.RATE_LIMIT_SOURCE,
        rate=constants.RATE_LIMIT_PER_SECOND,
        capacity=constants.RATE_LIMIT_CAPACITY,
    )


def _say(lang: str, en: str, fr: str) -> str:
    return say(en, fr, lang)


class _BadBodyError(Exception):
    """HTTP 200 whose body is not well-formed XML (empty, truncated, malformed)."""

    def __init__(self, size: int, detail: str) -> None:
        super().__init__(f"{size} bytes: {detail}")
        self.size = size


def _upstream_message(response: httpx.Response) -> str:
    """The `message` StatCan puts in its JSON error bodies, or ''."""
    try:
        body = response.json()
    except ValueError:
        return ""
    return str(body.get("message", "")) if isinstance(body, dict) else ""


def _parse_xml(content: bytes) -> Element:
    try:
        return defused_ET.fromstring(content)
    except (ParseError, DefusedXmlException) as exc:
        raise _BadBodyError(len(content), str(exc)) from exc


async def _fetch_xml(
    url: str, *, params: dict[str, Any] | None = None, lang: str = "en", hint: str = ""
) -> Element:
    """GET and parse SDMX-ML (see _fetch_bytes for the errors)."""
    return _parse_xml(await _fetch_bytes(url, params=params, lang=lang, hint=hint))


async def _fetch_bytes(
    url: str, *, params: dict[str, Any] | None = None, lang: str = "en", hint: str = ""
) -> bytes:
    """GET SDMX-ML, mapping every live failure to a typed error.

    Confirmed live 2026-10-02: unknown table -> 406 {"message":"The parameter
    is not valid"}; bad period or key -> 406 {"message":"Wrong date format or
    value, check manual"}; a key matching no series -> HTTP 200 with a
    malformed GenericData document; some structure URLs -> HTTP 200 with an
    empty or truncated body.
    """
    await _limiter().acquire()
    try:
        response = await get_raw(url, params=params, timeout=60.0)
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status == 404:
            raise NotFound(_say(lang, f"{url} was not found.", f"{url} est introuvable.")) from exc
        # 400/401/403 are not transient: retrying changed nothing and neither
        # will the caller, so do not tell them to "try again shortly".
        if status == 400:
            raise InvalidInput(
                _say(
                    lang,
                    f"StatCan's SDMX service rejected the request (HTTP 400). {hint}",
                    f"Le service SDMX de StatCan a rejeté la requête (HTTP 400). {hint}",
                ).strip()
            ) from exc
        if status in (401, 403):
            raise UpstreamError(
                _say(
                    lang,
                    f"StatCan's SDMX service refused access to {url} (HTTP {status}); "
                    "this is not a temporary outage.",
                    f"Le service SDMX de StatCan a refusé l'accès à {url} (HTTP {status}) ; "
                    "il ne s'agit pas d'une panne temporaire.",
                )
            ) from exc
        raise UpstreamUnavailable(
            _say(
                lang,
                f"StatCan's SDMX service answered HTTP {status} (already retried). "
                "Try again shortly.",
                f"Le service SDMX de StatCan a répondu HTTP {status} (déjà réessayé). "
                "Réessayez sous peu.",
            )
        ) from exc
    except httpx.HTTPError as exc:
        raise UpstreamUnavailable(
            _say(
                lang,
                "StatCan's SDMX service did not respond in time (already retried). "
                "Try again shortly.",
                "Le service SDMX de StatCan n'a pas répondu à temps (déjà réessayé). "
                "Réessayez sous peu.",
            )
        ) from exc
    if response.status_code == 409:
        raise DataLocked(
            _say(
                lang,
                f"{url} is locked during StatCan's daily update window (12am-8:30am ET).",
                f"{url} est verrouillé pendant la mise à jour quotidienne de StatCan "
                "(0 h à 8 h 30, HE).",
            )
        )
    if response.status_code == 406:
        upstream = _upstream_message(response)
        raise InvalidInput(
            _say(
                lang,
                f"StatCan's SDMX API rejected the request (HTTP 406: {upstream or 'no message'}). "
                f"{hint}",
                f"L'API SDMX de StatCan a rejeté la requête (HTTP 406 : "
                f"{upstream or 'sans message'}). {hint}",
            ).strip()
        )
    return response.content


async def _data_xml(
    url: str, params: dict[str, Any], *, lang: str, hint: str
) -> tuple[Element, bool]:
    """(parsed data document, was_cached). The bytes are cached for an hour.

    The same TTL as WDS observations (getDataFromVectorsAndLatestNPeriods),
    through the same cached_fetch: an error or an unparsable body (a key
    matching nothing) is never cached, and while reproduce_code records a
    tool's requests the cache is read through. The raw bytes are what is
    stored, not the parsed tree: their size is known exactly for the cache's
    memory cap, and parsing them again on a hit is cheap next to a request.
    """
    parsed: list[Element] = []

    async def fetch() -> bytes:
        content = await _fetch_bytes(url, params=params or None, lang=lang, hint=hint)
        parsed.append(_parse_xml(content))
        return content

    key = f"sdmx:data:{url}?{sorted(params.items())}"
    content, was_cached = await cached_fetch(
        key, wds_constants.CACHE_TTL_OBSERVATIONS_SECONDS, fetch
    )
    return (parsed[0] if parsed else _parse_xml(content)), was_cached


def _check_period(value: str | None, name: str, lang: str) -> None:
    if value and not _PERIOD.match(value):
        raise InvalidInput(
            _say(
                lang,
                f"{name} {value!r} is not an SDMX period; use 2026, 2026-03, 2026-03-15 "
                "or 2026-Q1.",
                f"{name} {value!r} n'est pas une période SDMX; utilisez 2026, 2026-03, "
                "2026-03-15 ou 2026-Q1.",
            )
        )


def _dataflow_id_from_structure(root: Element, lang: str = "en") -> str:
    dataflow = root.find(f".//{_qn('str', 'Dataflow')}")
    if dataflow is None:
        raise NotFound(
            _say(
                lang,
                "No Dataflow found in SDMX structure response.",
                "Aucun Dataflow dans la réponse de structure SDMX.",
            )
        )
    return dataflow.get("id", "")


def _parse_structure(root: Element, lang: str = "en") -> tuple[str, list[SdmxDimension]]:
    dataflow_id = _dataflow_id_from_structure(root, lang)

    codelists: dict[str, dict[str, SdmxCode]] = {}
    for codelist_el in root.findall(f".//{_qn('str', 'Codelist')}"):
        codelist_id = codelist_el.get("id", "")
        codes: dict[str, SdmxCode] = {}
        for code_el in codelist_el.findall(_qn("str", "Code")):
            code_id = code_el.get("id", "")
            name_en, name_fr = "", ""
            for name_el in code_el.findall(_qn("com", "Name")):
                name_lang = name_el.get("{http://www.w3.org/XML/1998/namespace}lang")
                if name_lang == "en":
                    name_en = name_el.text or ""
                elif name_lang == "fr":
                    name_fr = name_el.text or ""
            parent_el = code_el.find(f"{_qn('str', 'Parent')}/Ref")
            parent_id = parent_el.get("id") if parent_el is not None else None
            codes[code_id] = SdmxCode(
                id=code_id, name_en=name_en, name_fr=name_fr, parent_id=parent_id
            )
        codelists[codelist_id] = codes

    dimensions: list[SdmxDimension] = []
    dimension_list = root.find(f".//{_qn('str', 'DimensionList')}")
    if dimension_list is not None:
        for dim_el in dimension_list.findall(_qn("str", "Dimension")):
            dim_id = dim_el.get("id", "")
            position = int(dim_el.get("position", "0"))
            ref = dim_el.find(
                f"{_qn('str', 'LocalRepresentation')}/{_qn('str', 'Enumeration')}/Ref"
            )
            codelist_id = ref.get("id", "") if ref is not None else ""
            dimensions.append(
                SdmxDimension(
                    position=position,
                    dimension_id=dim_id,
                    codelist_id=codelist_id,
                    codes=list(codelists.get(codelist_id, {}).values()),
                )
            )
    dimensions.sort(key=lambda d: d.position)
    return dataflow_id, dimensions


def _dimension_id(name: str) -> str:
    # SDMX dimension ids are the English names with every non-alphanumeric
    # character replaced by "_" (verified against Data_Structure_14100355:
    # "North American Industry Classification System (NAICS)" ->
    # "North_American_Industry_Classification_System__NAICS_").
    return re.sub(r"[^0-9A-Za-z]", "_", name)


def _no_table(product_id: int, lang: str) -> NotFound:
    return NotFound(
        _say(
            lang,
            f"No StatCan table with productId {product_id}.",
            f"Aucun tableau StatCan avec le productId {product_id}.",
        )
    )


async def _structure_from_wds(product_id: int, lang: str) -> list[SdmxDimension]:
    """Rebuild the dimension/codelist structure from WDS getCubeMetadata.

    Verified live 2026-10-02 for 18100004, 14100355 and 14100287: WDS
    member ids, names and parents equal the SDMX codelists one-for-one, so
    this is a faithful substitute when the SDMX structure document is empty
    or truncated (14100063 returned HTTP 200 with zero bytes).
    """
    # get_cube_metadata caps each dimension's member list per call (default
    # 100). A truncated list would hide most of a geography or NAICS
    # dimension and misread parents whose children were cut as leaves, so ask
    # for the largest page and walk member_offset until every dimension's
    # members_matched is covered. The metadata object is cached, so the extra
    # pages cost no further upstream request.
    page_size = wds_constants.MEMBER_LIMIT_MAX
    try:
        metadata = await wds_client.get_cube_metadata(
            product_id, member_limit=page_size, member_offset=0
        )
        members = {d.dimension_position_id: list(d.members) for d in metadata.dimensions}
        longest = max((d.members_matched for d in metadata.dimensions), default=0)
        for offset in range(page_size, longest, page_size):
            page = await wds_client.get_cube_metadata(
                product_id, member_limit=page_size, member_offset=offset
            )
            for dim in page.dimensions:
                members[dim.dimension_position_id].extend(dim.members)
    except (InvalidInput, NotFound) as exc:
        # Not UpstreamError: a WDS fault is not "no such table".
        raise _no_table(product_id, lang) from exc
    dimensions: list[SdmxDimension] = []
    for dim in metadata.dimensions:
        codes = [
            SdmxCode(
                id=str(m.member_id),
                name_en=m.member_name_en,
                name_fr=m.member_name_fr,
                parent_id=str(m.parent_member_id) if m.parent_member_id is not None else None,
            )
            for m in members[dim.dimension_position_id]
        ]
        dim_id = _dimension_id(dim.dimension_name_en)
        dimensions.append(
            SdmxDimension(
                position=dim.dimension_position_id,
                dimension_id=dim_id,
                codelist_id=f"CL_{dim_id}",
                codes=codes,
            )
        )
    dimensions.sort(key=lambda d: d.position)
    return dimensions


async def _load_structure(product_id: int, lang: str) -> tuple[str, list[SdmxDimension], str]:
    """(dataflow_id, dimensions, source), cached 24 h so a warm call costs no round trip."""

    async def fetch() -> tuple[str, list[SdmxDimension], str]:
        url = f"{constants.BASE_URL}structure/Data_Structure_{product_id}"
        try:
            root = await _fetch_xml(url, lang=lang)
            dataflow_id, dimensions = _parse_structure(root, lang)
        except InvalidInput as exc:
            # The structure endpoint's only 406 means an unknown table id.
            raise _no_table(product_id, lang) from exc
        except (_BadBodyError, NotFound):
            return f"DF_{product_id}", await _structure_from_wds(product_id, lang), "wds"
        except CloudflareChallenge:
            # StatCan's captcha on SDMX (since 2026-11): the same codes come from WDS.
            return f"DF_{product_id}", await _structure_from_wds(product_id, lang), "wds-blocked"
        return dataflow_id or f"DF_{product_id}", dimensions, "sdmx"

    value, _ = await cached_fetch(
        f"sdmx:structure:{product_id}", constants.CACHE_TTL_STRUCTURE_SECONDS, fetch
    )
    return value


async def get_structure(
    product_id: int,
    *,
    dimension_position: int | None = None,
    code_query: str = "",
    limit: int = constants.DEFAULT_CODE_LIMIT,
    offset: int = 0,
    lang: str = "en",
) -> SdmxStructure:
    """Dimension structure, with the codes of each dimension paged.

    `limit`/`offset` page the codes of each returned dimension, `code_query`
    keeps codes whose English or French name (or exact id) matches, and
    `dimension_position` returns a single dimension.
    """
    if limit < 1 or limit > constants.MAX_CODE_LIMIT:
        raise InvalidInput(
            _say(
                lang,
                f"limit must be between 1 and {constants.MAX_CODE_LIMIT}, got {limit}.",
                f"limit doit être entre 1 et {constants.MAX_CODE_LIMIT}, reçu {limit}.",
            )
        )
    if offset < 0:
        raise InvalidInput(_say(lang, "offset must be >= 0.", "offset doit être >= 0."))
    dataflow_id, all_dimensions, source = await _load_structure(product_id, lang)
    selected = [
        d for d in all_dimensions if dimension_position is None or d.position == dimension_position
    ]
    if dimension_position is not None and not selected:
        raise NotFound(
            _say(
                lang,
                f"No dimension at position {dimension_position} for productId {product_id}.",
                f"Aucune dimension à la position {dimension_position} pour le productId "
                f"{product_id}.",
            )
        )
    needle = code_query.strip().lower()
    notes: list[str] = []
    dimensions: list[SdmxDimension] = []
    for dim in selected:
        matching = [
            c
            for c in dim.codes
            if not needle
            or needle in c.name_en.lower()
            or needle in c.name_fr.lower()
            or needle == c.id
        ]
        page = matching[offset : offset + limit]
        if len(page) < len(matching):
            notes.append(
                _say(
                    lang,
                    f"{dim.dimension_id}: {len(page)} of {len(matching)} codes",
                    f"{dim.dimension_id} : {len(page)} des {len(matching)} codes",
                )
            )
        dimensions.append(dim.model_copy(update={"codes": page, "code_count": len(dim.codes)}))
    return SdmxStructure(
        dataflow_id=dataflow_id,
        dimensions=dimensions,
        provenance=make_provenance(
            source="statcan-sdmx",
            url=f"{constants.BASE_URL}structure/Data_Structure_{product_id}",
            cached=False,
            schema_name="statcan.sdmx.SdmxStructure",
            coverage=(
                _say(
                    lang,
                    "Built from WDS getCubeMetadata because StatCan's SDMX structure document "
                    "for this table is empty or truncated; member ids and names are identical.",
                    "Construit à partir de getCubeMetadata de WDS parce que le document de "
                    "structure SDMX de Statistique Canada pour ce tableau est vide ou tronqué ; "
                    "les identifiants et les noms des membres sont identiques.",
                )
                if source == "wds"
                else _blocked_note(lang)
                if source == "wds-blocked"
                else None
            ),
            limits=(
                _say(
                    lang,
                    "codes paged ("
                    + "; ".join(notes)
                    + "); use limit/offset, code_query or dimension_position for the rest",
                    "codes paginés ("
                    + "; ".join(notes)
                    + ") ; utilisez limit/offset, code_query ou dimension_position pour la suite",
                )
                if notes
                else None
            ),
            lang=lang,
        ),
    )


async def get_key_for_dimension(
    product_id: int, dimension_position: int, *, lang: str = "en"
) -> SdmxOrKey:
    """Build a complete OR key covering every leaf code of one dimension.

    StatCan's SDMX API returns a sparse, unpredictable sample when a
    dimension with more than ~30 codes is wildcarded (left empty) in a
    query key. The fix is not to widen the wildcard -- it is to never
    wildcard that dimension at all: take its full codelist, keep only the
    leaf codes (any code never listed as another code's parent), and join
    their ids with '+' as an explicit OR key.
    """
    _, dimensions, _ = await _load_structure(product_id, lang)
    dimension = next((d for d in dimensions if d.position == dimension_position), None)
    if dimension is None:
        raise NotFound(
            _say(
                lang,
                f"No dimension at position {dimension_position} for productId {product_id}.",
                f"Aucune dimension à la position {dimension_position} pour le productId "
                f"{product_id}.",
            )
        )

    parent_ids = {code.parent_id for code in dimension.codes if code.parent_id}
    leaf_codes = [code for code in dimension.codes if code.id not in parent_ids]
    or_key = "+".join(code.id for code in leaf_codes)

    return SdmxOrKey(
        product_id=product_id,
        dimension_position=dimension_position,
        dimension_id=dimension.dimension_id,
        leaf_code_count=len(leaf_codes),
        or_key=or_key,
        provenance=make_provenance(
            source="statcan-sdmx",
            url=f"{constants.BASE_URL}structure/Data_Structure_{product_id}",
            cached=False,
            schema_name="statcan.sdmx.SdmxOrKey",
            coverage=_say(
                lang,
                f"{len(leaf_codes)} leaf codes of {len(dimension.codes)} total codes",
                f"{len(leaf_codes)} codes terminaux sur {len(dimension.codes)} codes au total",
            ),
            lang=lang,
        ),
    )


def _number(raw: str | None) -> float | None:
    """ObsValue as a number. StatCan writes a value it does not publish (status
    F, ..) as "NaN" (seen live 2026-10-27 in 14-10-0325); that is missing, not a
    number, and its STATUS_CAN attribute says why."""
    if raw is None:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    return None if math.isnan(value) else value


def _code(attributes: dict[str, str], name: str) -> int | None:
    text = attributes.get(name, "").strip()
    return int(text) if text.isdigit() else None


def _parse_data(
    root: Element, *, max_rows: int, legend: Legend | None = None, lang: str = "en"
) -> tuple[list[SdmxSeries], bool]:
    """Return (series, any_series_truncated).

    `any_series_truncated` reflects whether an individual series actually
    hit the per-series `max_rows` cap -- the caller must not infer
    truncation from the *summed* row count across series, since several
    untruncated series can sum past max_rows on their own. Observations
    arrive oldest-first; when capped, the newest `max_rows` are kept.

    Each Obs may carry its own Attributes (STATUS_CAN, SYMBOL, SECURITY_LEVEL;
    the DSD lists them, Data_Structure_18100004 checked 2026-10-27, with the
    same codes as WDS getCodeSets). Without them a suppressed or estimated
    value came back as a bare null or number.
    """
    series_list: list[SdmxSeries] = []
    any_series_truncated = False
    for series_el in root.findall(f".//{_qn('generic', 'Series')}"):
        series_key = {
            v.get("id", ""): v.get("value", "")
            for v in series_el.findall(f"{_qn('generic', 'SeriesKey')}/{_qn('generic', 'Value')}")
        }
        attrs = {
            v.get("id", ""): v.get("value", "")
            for v in series_el.findall(f"{_qn('generic', 'Attributes')}/{_qn('generic', 'Value')}")
        }
        observations: list[SdmxObservation] = []
        for obs_el in series_el.findall(_qn("generic", "Obs")):
            dim_el = obs_el.find(_qn("generic", "ObsDimension"))
            val_el = obs_el.find(_qn("generic", "ObsValue"))
            period = dim_el.get("value", "") if dim_el is not None else ""
            raw_value = val_el.get("value") if val_el is not None else None
            obs_attrs = {
                v.get("id", ""): v.get("value", "")
                for v in obs_el.findall(f"{_qn('generic', 'Attributes')}/{_qn('generic', 'Value')}")
            }
            status = _code(obs_attrs, "STATUS_CAN")
            symbol = _code(obs_attrs, "SYMBOL")
            security = _code(obs_attrs, "SECURITY_LEVEL")
            observations.append(
                SdmxObservation(
                    period=period,
                    value=_number(raw_value),
                    status_code=status,
                    status=wds_client.describe_code(legend, "status", status, lang),
                    symbol_code=symbol,
                    symbol=wds_client.describe_code(legend, "symbol", symbol, lang),
                    security_level_code=security,
                    security_level=wds_client.describe_code(
                        legend, "security_level", security, lang
                    ),
                )
            )
        if len(observations) > max_rows:
            observations = observations[-max_rows:]
            any_series_truncated = True

        vector_id = attrs.get("VECTOR_ID")
        scalar_factor = attrs.get("SCALAR_FACTOR")
        decimals = attrs.get("NB_DECIMAL")
        series_list.append(
            SdmxSeries(
                series_key=series_key,
                vector_id=int(vector_id) if vector_id else None,
                scalar_factor=int(scalar_factor) if scalar_factor is not None else None,
                decimals=int(decimals) if decimals is not None else None,
                dguid=attrs.get("DGUID"),
                uom_code=attrs.get("UOM"),
                observations=observations,
            )
        )
    return series_list, any_series_truncated


# A wildcard over a dimension with more codes than this returns a sparse
# sample (see get_key_for_dimension; checked live 2026-11-09 on 18100004:
# "16." gave 6 products for Toronto out of 359), so only smaller dimensions
# are probed to say which members a combination does exist for.
_PROBE_MAX_CODES = 30
_PROBE_MAX_DIMENSIONS = 3
# Members or combinations named in one note; the rest are counted.
_LIST_MAX = 10


def _key_segments(key: str) -> list[list[str]]:
    """Member ids per key segment, in dimension order ([] for a wildcard)."""
    return [[member for member in segment.split("+") if member] for segment in key.split(".")]


async def _structure_or_none(product_id: int, lang: str) -> list[SdmxDimension] | None:
    """The table's dimensions for naming members in a note, or None.

    A note about missing members is a hint: when the structure cannot be
    loaded the note falls back to bare member ids rather than failing.
    """
    try:
        _, dimensions, _ = await _load_structure(product_id, lang)
    except (_BadBodyError, InvalidInput, NotFound, UpstreamError, UpstreamUnavailable, DataLocked):
        return None
    return sorted(dimensions, key=lambda d: d.position)


def _dimension_label(dimensions: list[SdmxDimension] | None, index: int) -> str:
    if dimensions and index < len(dimensions):
        return dimensions[index].dimension_id
    return f"dimension {index + 1}"


def _member_label(
    dimensions: list[SdmxDimension] | None, index: int, member_id: str, lang: str
) -> str:
    if dimensions and index < len(dimensions):
        code = next((c for c in dimensions[index].codes if c.id == member_id), None)
        if code is not None:
            return f"{member_id} ({code.name_fr if lang == 'fr' else code.name_en})"
    return member_id


def _listed(labels: list[str], lang: str) -> str:
    shown = ", ".join(labels[:_LIST_MAX])
    rest = len(labels) - _LIST_MAX
    if rest > 0:
        shown += _say(lang, f" and {rest} more", f" et {rest} autres")
    return shown


async def _missing_members_note(
    product_id: int, key: str, series: list[SdmxSeries], lang: str
) -> str | None:
    """Name the requested members (or combinations) that came back with no series.

    Seen live 2026-11-09 on 18100004: key "2+14.85" (Canada and Ontario,
    mortgage interest cost) returns only the Canada series, because StatCan
    publishes that product for Canada alone. Nothing in the response said
    Ontario was dropped, so a caller read the Canada value as the answer.
    """
    segments = _key_segments(key)
    if not series:
        return None
    returned = [list(s.series_key.values()) for s in series]
    seen = [
        {values[index] for values in returned if index < len(values)}
        for index in range(len(segments))
    ]
    # Every series StatCan returns matches each constrained segment, so a
    # dimension where none of the requested members came back means the
    # series keys do not line up with the key's segments: say nothing rather
    # than report every member missing.
    if any(members and not seen[index] & set(members) for index, members in enumerate(segments)):
        return None
    missing = [
        (index, member)
        for index, members in enumerate(segments)
        for member in members
        if member not in seen[index]
    ]
    if missing:
        dimensions = await _structure_or_none(product_id, lang)
        labels = [
            f"{_dimension_label(dimensions, index)} "
            f"{_member_label(dimensions, index, member, lang)}"
            for index, member in missing
        ]
        return _say(
            lang,
            f"no series for {_listed(labels, lang)} with the rest of the key: StatCan does "
            f"not publish that combination in table {product_id}, so the result holds only "
            "the other members (sdmx_get_structure lists each dimension's members)",
            f"aucune série pour {_listed(labels, lang)} avec le reste de la clé : Statistique "
            f"Canada ne publie pas cette combinaison dans le tableau {product_id}, le résultat "
            "ne contient donc que les autres membres (sdmx_get_structure liste les membres de "
            "chaque dimension)",
        )

    # Every member came back, but a cross of several members per dimension
    # can still leave out a combination (Ontario and Toronto x all-items and
    # mortgage interest cost: two of the four are not published).
    if not all(segments):
        return None
    total = math.prod(len(members) for members in segments)
    if total <= 1 or total > 1000:
        return None
    got = {tuple(values) for values in returned}
    absent = [".".join(combo) for combo in itertools.product(*segments) if combo not in got]
    if not absent:
        return None
    return _say(
        lang,
        f"{len(absent)} of {total} requested combinations have no series (not published "
        f"in table {product_id}): {_listed(absent, lang)}",
        f"{len(absent)} des {total} combinaisons demandées n'ont aucune série (non publiées "
        f"dans le tableau {product_id}) : {_listed(absent, lang)}",
    )


async def _probe_members(product_id: int, segments: list[list[str]], index: int) -> set[str] | None:
    """Members of dimension `index` with a series when the other segments stay as given.

    None when the probe itself fails: it only adds a hint to an error.
    """
    probe_key = ".".join(
        "" if position == index else "+".join(members) for position, members in enumerate(segments)
    )
    try:
        root, _ = await _data_xml(
            f"{constants.BASE_URL}data/DF_{product_id}/{probe_key}",
            {"lastNObservations": 1},
            lang="en",
            hint="",
        )
    except _BadBodyError:
        return set()
    except (InvalidInput, NotFound, UpstreamError, UpstreamUnavailable, DataLocked):
        return None
    series, _ = _parse_data(root, max_rows=1)
    return {
        values[index]
        for values in (list(s.series_key.values()) for s in series)
        if index < len(values)
    }


async def _no_series_error(product_id: int, key: str, lang: str) -> NotFound | UpstreamUnavailable:
    """The error for a key matching no series: NotFound naming what was asked,
    or UpstreamUnavailable when the table's structure did not load either.

    Seen live 2026-11-09 on 18100004: key "16.85" (Toronto, mortgage
    interest cost) matches nothing because that product is published for
    Canada only; probing with the geography wildcarded (".85") finds Canada
    alone, which is the hint a caller needs to pick a key that exists.

    Seen from Azure on 2026-11-24 near midnight Eastern: StatCan answered
    "2.2" (Canada, all-items, which exists) with the same empty document
    while getCubeMetadata timed out. An empty document is only evidence when
    StatCan is answering, so without the structure the error says StatCan did
    not answer instead of saying the combination is not published.
    """
    try:
        _, loaded, _ = await _load_structure(product_id, lang)
    except (UpstreamError, UpstreamUnavailable, DataLocked):
        return UpstreamUnavailable(
            _say(
                lang,
                f"Key {key!r} returned no series in table {product_id} (StatCan sent an empty "
                "document), and StatCan did not answer the request for the table's structure, "
                "so this cannot tell a combination StatCan does not publish from a StatCan "
                "outage. Try again in a few minutes.",
                f"La clé {key!r} n'a renvoyé aucune série du tableau {product_id} (Statistique "
                "Canada a envoyé un document vide), et Statistique Canada n'a pas répondu à la "
                "demande de structure du tableau : impossible de distinguer une combinaison non "
                "publiée d'une panne de Statistique Canada. Réessayez dans quelques minutes.",
            )
        )
    except (_BadBodyError, InvalidInput, NotFound):
        dimensions = None
    else:
        dimensions = sorted(loaded, key=lambda d: d.position)
    return NotFound(await _no_series_message(product_id, key, dimensions, lang))


async def _no_series_message(
    product_id: int, key: str, dimensions: list[SdmxDimension] | None, lang: str
) -> str:
    """The NotFound text for a key matching no series, naming what was asked."""
    segments = _key_segments(key)
    sentences: list[str] = []
    if dimensions is not None and len(segments) != len(dimensions):
        sentences.append(
            _say(
                lang,
                f"The key has {len(segments)} segments but the table has {len(dimensions)} "
                f"dimensions ({', '.join(d.dimension_id for d in dimensions)}): give one "
                "segment per dimension, in order.",
                f"La clé a {len(segments)} segments, mais le tableau a {len(dimensions)} "
                f"dimensions ({', '.join(d.dimension_id for d in dimensions)}) : donnez un "
                "segment par dimension, dans l'ordre.",
            )
        )
        dimensions_match = False
    else:
        dimensions_match = dimensions is not None
    unknown = [
        (index, member)
        for index, members in enumerate(segments)
        for member in members
        if dimensions_match
        and dimensions is not None
        and member not in {c.id for c in dimensions[index].codes}
    ]
    if unknown:
        labels = [f"{_dimension_label(dimensions, i)} {member}" for i, member in unknown]
        sentences.append(
            _say(
                lang,
                f"Not a member of this table: {_listed(labels, lang)}.",
                f"Pas un membre de ce tableau : {_listed(labels, lang)}.",
            )
        )
    else:
        requested = " x ".join(
            f"{_dimension_label(dimensions, i)} "
            + "+".join(_member_label(dimensions, i, member, lang) for member in members)
            for i, members in enumerate(segments)
            if members
        )
        if requested:
            sentences.append(
                _say(
                    lang,
                    f"StatCan does not publish this combination ({requested}).",
                    f"Statistique Canada ne publie pas cette combinaison ({requested}).",
                )
            )
        constrained = [i for i, members in enumerate(segments) if members]
        probed = (
            [i for i in constrained if len(dimensions[i].codes) <= _PROBE_MAX_CODES][
                :_PROBE_MAX_DIMENSIONS
            ]
            if dimensions_match and dimensions is not None and len(constrained) >= 2
            else []
        )
        found = await asyncio.gather(*(_probe_members(product_id, segments, i) for i in probed))
        for index, members in zip(probed, found, strict=True):
            if members is None:
                continue
            dimension = _dimension_label(dimensions, index)
            if members:
                labels = [
                    _member_label(dimensions, index, member, lang)
                    for member in sorted(members, key=lambda m: (len(m), m))
                ]
                sentences.append(
                    _say(
                        lang,
                        f"With the other segments as given, {dimension} has series only "
                        f"for: {_listed(labels, lang)}.",
                        f"Avec les autres segments tels quels, {dimension} n'a de séries "
                        f"que pour : {_listed(labels, lang)}.",
                    )
                )
            else:
                sentences.append(
                    _say(
                        lang,
                        f"With the other segments as given, no {dimension} member has a series.",
                        f"Avec les autres segments tels quels, aucun membre de {dimension} "
                        "n'a de série.",
                    )
                )
    detail = " ".join(sentences)
    return _say(
        lang,
        f"Key {key!r} matched no series in table {product_id} (StatCan returned an empty "
        f"document). {detail} Check which members exist and how they combine with "
        "sdmx_get_structure (or wds_get_cube_metadata).",
        f"La clé {key!r} ne correspond à aucune série du tableau {product_id} (Statistique "
        f"Canada a renvoyé un document vide). {detail} Vérifiez quels membres existent et "
        "comment ils se combinent avec sdmx_get_structure (ou wds_get_cube_metadata).",
    ).replace("  ", " ")


def _start(period: str) -> date | None:
    try:
        return parse_period(period)[0]
    except ValueError:
        return None


def _end(period: str) -> date | None:
    """Last day of `period`: end_period=2024 on a monthly series keeps 2024-12."""
    try:
        first, ppy = parse_period(period)
    except ValueError:
        return None
    return period_end(first, ppy) if ppy else first


async def _transform(
    series: SdmxSeries,
    request: TransformRequest,
    source_ppy: int | None,
    *,
    lang: str,
    latest_n: int | None,
    window_start: date | None,
    window_end: date | None,
) -> SdmxSeries:
    dated = [(day, obs) for obs in series.observations if (day := _start(obs.period))]
    computed = await wds_transforms.compute(
        [(day, obs.value) for day, obs in dated],
        source_ppy=source_ppy,
        uom_code=series.uom_code,
        scalar_code=series.scalar_factor,
        request=request,
        lang=lang,
        latest_n=latest_n,
        window_start=window_start,
        window_end=window_end,
        title=series.context.series_title if series.context else None,
    )
    out_ppy = PERIODS_PER_YEAR[request.frequency] if request.frequency else source_ppy
    keep = set(
        wds_transforms.kept_dates(
            computed,
            out_ppy,
            [day for day, _ in dated],
            latest_n=latest_n,
            window_start=window_start,
            window_end=window_end,
        )
    )
    observations = [obs for day, obs in dated if day in keep]
    return series.model_copy(update={"observations": observations, "transformed": computed})


def transform_params(
    params: dict[str, Any],
    request: TransformRequest,
    source_ppy: int | None,
    *,
    latest_n: int | None,
) -> dict[str, Any]:
    """The SDMX query parameters reaching back far enough for the transform's
    lag (and index base). reproduce_code sends the same."""
    params = dict(params)
    out_ppy = PERIODS_PER_YEAR[request.frequency] if request.frequency else source_ppy
    if latest_n is not None:
        needed = source_periods_needed(
            latest_n, request.transform, source_ppy, out_ppy, request.window
        )
        if request.index_base and source_ppy:
            needed = max(
                needed, wds_transforms.base_months(request.index_base) * source_ppy // 12 + 1
            )
        params["lastNObservations"] = needed
    if params.get("startPeriod"):
        first, given_ppy = parse_period(str(params["startPeriod"]))
        months = extra_months(
            request.transform,
            out_ppy,
            aggregating=request.frequency is not None,
            window=request.window,
        )
        earliest = shift_months(first, -months) if months else first
        if request.index_base:
            base = _start(request.index_base)
            earliest = min(earliest, base) if base else earliest
        # The caller's own notation (2024-01 stays a month): with an endPeriod,
        # StatCan answers 406 when the two are written differently (checked
        # live 2026-10-27: startPeriod=2022-Q4&endPeriod=2025-12 on a monthly table).
        params["startPeriod"] = period_label(earliest, given_ppy)
    return params


def _wds_period_range(params: dict[str, Any], metadata: dict[str, Any]) -> tuple[str, str]:
    """startPeriod/endPeriod as the YYYY-MM-DD range WDS takes; an open end is the table's own."""
    start = str(params.get("startPeriod") or "")
    end = str(params.get("endPeriod") or "")
    first = parse_period(start)[0] if start else None
    if end:
        last, ppy = parse_period(end)
        last = period_end(last, ppy) if ppy else last
    else:
        last = date.today()
    if first is None:
        first = date.fromisoformat(str(metadata.get("cubeStartDate") or "1900-01-01")[:10])
    return first.isoformat(), last.isoformat()


_YEAR = re.compile(r"\d{4}")


async def _add_spans(series: list[SdmxSeries]) -> None:
    """What "2025" covers when its table runs July to June, which SDMX does not say.

    WDS does: one call for the latest period of each series, whose months hold for the
    others. Births "2025" are those of July 2025 to June 2026 (17-10-0008, 2026-12-25).
    A hint: without WDS the data go back as SDMX sent them.
    """
    if not series or not all(_YEAR.fullmatch(o.period) for s in series for o in s.observations):
        return
    vectors = [s.vector_id for s in series if s.vector_id][: wds_constants.WDS_MAX_LIST]
    if not vectors:
        return
    try:
        latest = await wds_client.get_data_from_vectors_and_latest_n_periods(vectors, 1)
    except (InvalidInput, NotFound, UpstreamError, UpstreamUnavailable):
        return
    spans = {
        v.vector_id: (v.observations[-1].ref_period.year, v.observations[-1].ref_period_span)
        for v in latest.series
        if v.observations and v.observations[-1].ref_period_span
    }
    for s in series:
        year, span = spans.get(s.vector_id or 0, (0, None))
        for o in s.observations if span else []:
            ends = [
                f"{int(end[:4]) + int(o.period) - year}{end[4:]}" for end in str(span).split("/")
            ]
            o.ref_period_span = "/".join(ends)


async def _series_from_wds(
    product_id: int, key: str, params: dict[str, Any], lang: str
) -> tuple[list[SdmxSeries], bool, str]:
    """(series, any truncated, source URL): the SDMX query answered through WDS.

    Used when StatCan's SDMX service answers with its Cloudflare check (since
    2026-11; WDS on the same host still answers). The key's members are WDS
    member ids (the SDMX codelists equal WDS members, see _structure_from_wds),
    so each combination of the key's members is a WDS coordinate. A wildcard
    segment takes every member of its dimension; combinations StatCan does not
    publish come back from WDS as failures and are left out, as SDMX leaves
    them out. lastNObservations becomes latestN; startPeriod/endPeriod become a
    reference-period range on the series' vectors.
    """
    try:
        metadata, _ = await wds_client.cube_metadata_raw(product_id)
    except (InvalidInput, NotFound) as exc:
        raise _no_table(product_id, lang) from exc
    dims = sorted(metadata.get("dimension") or [], key=lambda d: int(d["dimensionPositionId"]))
    segments = _key_segments(key)
    if len(segments) != len(dims):
        raise InvalidInput(
            _say(
                lang,
                f"key {key!r} has {len(segments)} segment(s); table {product_id} has "
                f"{len(dims)} dimensions, so the key needs {len(dims)} dot-separated segments "
                "(see sdmx_get_structure).",
                f"la clé {key!r} a {len(segments)} segment(s) ; le tableau {product_id} a "
                f"{len(dims)} dimensions, la clé doit donc avoir {len(dims)} segments séparés "
                "par des points (voir sdmx_get_structure).",
            )
        )
    choices = [
        segment or [str(m["memberId"]) for m in dim.get("member") or []]
        for segment, dim in zip(segments, dims, strict=True)
    ]
    combinations = math.prod(len(c) for c in choices)
    if combinations > wds_constants.WDS_MAX_LIST:
        widest = max(range(len(dims)), key=lambda i: len(choices[i]))
        name = dims[widest].get("dimensionNameFr" if lang == "fr" else "dimensionNameEn")
        raise InvalidInput(
            _say(
                lang,
                "Statistics Canada now answers automated requests to its SDMX service with a "
                "Cloudflare check only a person in a browser can pass (since November 2026), so "
                "MapleStats reads this table through StatCan's Web Data Service (WDS) instead. "
                f"WDS takes at most {wds_constants.WDS_MAX_LIST} series per call and key {key!r} covers {combinations:,} combinations of members. Name "
                f"members instead of a wildcard, starting with dimension {widest + 1} ({name}, "
                f"{len(choices[widest])} members), or use wds_get_full_table_download for the "
                "whole table.",
                "Statistique Canada répond désormais aux requêtes automatisées vers son service "
                "SDMX par une vérification Cloudflare que seule une personne dans un navigateur "
                "peut passer (depuis novembre 2026) ; MapleStats lit donc ce tableau par le "
                "Service de données Web (WDS) de StatCan. Le WDS accepte au plus "
                f"{wds_constants.WDS_MAX_LIST} séries par appel et la clé {key!r} couvre "
                f"{fr_number(combinations)} combinaisons de membres. "
                f"Nommez des membres au lieu d'un joker, en commençant par la dimension "
                f"{widest + 1} ({name}, {len(choices[widest])} membres), ou utilisez "
                "wds_get_full_table_download pour le tableau entier.",
            )
        )
    coordinates = [".".join(c) for c in itertools.product(*choices)]
    ppy = wds_transforms.FREQUENCY_PPY.get(int(metadata.get("frequencyCode") or 0))
    latest_n = params.get("lastNObservations")
    if latest_n is not None:
        found = await wds_client.get_data_from_cube_pid_coords_and_latest_n_periods(
            product_id, coordinates, int(latest_n)
        )
        vectors = found.series or [found]
        url = f"{wds_constants.BASE_URL}getDataFromCubePidCoordAndLatestNPeriods"
    else:
        # The vectors first (one latest period each), then their range by reference period.
        found = await wds_client.get_data_from_cube_pid_coords_and_latest_n_periods(
            product_id, coordinates, 1
        )
        start, end = _wds_period_range(params, metadata)
        ranged = await wds_client.get_data_from_vector_by_reference_period_range(
            [v.vector_id for v in found.series or [found]], start, end
        )
        coordinate_of = {v.vector_id: v.coordinate for v in found.series or [found]}
        vectors = [
            v.model_copy(update={"coordinate": coordinate_of.get(v.vector_id, v.coordinate)})
            for v in ranged.series
        ]
        url = f"{wds_constants.BASE_URL}getDataFromVectorByReferencePeriodRange"
    uom_dims = [i for i, d in enumerate(dims) if d.get("hasUom")]
    members = [{str(m["memberId"]): m for m in d.get("member") or []} for d in dims]
    series_list: list[SdmxSeries] = []
    truncated = False
    for vector in vectors:
        ids = vector.coordinate.split(".")[: len(dims)]
        uom = next(
            (
                members[i][ids[i]].get("memberUomCode")
                for i in uom_dims
                if ids[i] in members[i] and members[i][ids[i]].get("memberUomCode") is not None
            ),
            None,
        )
        rows = sorted(vector.observations, key=lambda o: o.ref_period)
        if len(rows) > constants.MAX_ROWS:
            rows = rows[-constants.MAX_ROWS :]
            truncated = True
        first = rows[0] if rows else None
        series_list.append(
            SdmxSeries(
                series_key={
                    _dimension_id(str(d.get("dimensionNameEn") or "")): member
                    for d, member in zip(dims, ids, strict=True)
                },
                vector_id=vector.vector_id,
                scalar_factor=first.scalar_factor_code if first else None,
                decimals=first.decimals if first else None,
                uom_code=str(uom) if uom is not None else None,
                observations=[
                    SdmxObservation(
                        period=period_label(o.ref_period, ppy),
                        ref_period_span=o.ref_period_span,
                        value=o.value,
                        # SDMX sends these attributes only when they flag something.
                        status_code=o.status_code or None,
                        status=o.status if o.status_code else None,
                        symbol_code=o.symbol_code or None,
                        symbol=o.symbol if o.symbol_code else None,
                        security_level_code=o.security_level_code or None,
                        security_level=o.security_level if o.security_level_code else None,
                    )
                    for o in rows
                ],
            )
        )
    return series_list, truncated, url


async def get_data(
    product_id: int,
    key: str,
    *,
    start_period: str | None = None,
    end_period: str | None = None,
    last_n_observations: int | None = None,
    lang: str = "en",
    request: TransformRequest | None = None,
) -> SdmxData:
    if last_n_observations is not None and (start_period or end_period):
        raise InvalidInput(
            _say(
                lang,
                "lastNObservations cannot be combined with startPeriod/endPeriod "
                "-- StatCan's SDMX API rejects that combination with HTTP 406.",
                "last_n_observations ne peut pas être combiné à start_period/end_period "
                "-- l'API SDMX de StatCan rejette cette combinaison (HTTP 406).",
            )
        )
    if last_n_observations is not None and last_n_observations < 1:
        raise InvalidInput(
            _say(lang, "last_n_observations must be >= 1.", "last_n_observations doit être >= 1.")
        )
    _check_period(start_period, "start_period", lang)
    _check_period(end_period, "end_period", lang)
    if not _KEY.match(key):
        raise InvalidInput(
            _say(
                lang,
                f"key {key!r} may only contain member ids, '.', and '+'.",
                f"key {key!r} ne peut contenir que des identifiants de membres, '.' et '+'.",
            )
        )

    # No structure round trip: the dataflow id is always DF_<productId>
    # (verified live), and the structure document is empty or truncated for
    # several large Labour Force Survey tables.
    dataflow_id = f"DF_{product_id}"
    url = f"{constants.BASE_URL}data/{dataflow_id}/{key}"
    params: dict[str, Any] = {}
    default_applied = False
    latest_n: int | None = None
    if start_period:
        params["startPeriod"] = start_period
    if end_period:
        params["endPeriod"] = end_period
    if last_n_observations is not None:
        params["lastNObservations"] = latest_n = last_n_observations
    elif not start_period and not end_period:
        # Without a filter StatCan returns each series from its first period.
        params["lastNObservations"] = latest_n = constants.DEFAULT_LAST_N
        default_applied = True
    source_ppy: int | None = None
    if request is not None and request.active:
        request.check(lang)
        # The table's frequency decides how much history the lag needs; WDS
        # metadata is cached, and SDMX has no cheaper source for it.
        try:
            metadata, _ = await wds_client.cube_metadata_raw(product_id)
        except (InvalidInput, NotFound) as exc:
            raise _no_table(product_id, lang) from exc
        source_ppy = wds_transforms.table_ppy(metadata)
        params = transform_params(params, request, source_ppy, latest_n=latest_n)

    hint = _say(
        lang,
        "StatCan sends this message for a malformed key or period as well: the key needs one "
        "segment per non-time dimension (see sdmx_get_structure) and periods look like 2026-03.",
        "StatCan envoie ce message aussi pour une clé ou une période mal formée : la clé exige "
        "un segment par dimension non temporelle (voir sdmx_get_structure) et les périodes "
        "ressemblent à 2026-03.",
    )

    async def data() -> tuple[Element | None, bool]:
        try:
            return await _data_xml(url, params, lang=lang, hint=hint)
        except _BadBodyError as exc:
            # Confirmed live: a key matching no series answers HTTP 200 with a
            # GenericData document whose only Series tag is a stray closing one.
            raise await _no_series_error(product_id, key, lang) from exc
        except CloudflareChallenge:
            # StatCan's captcha on SDMX (since 2026-11): read the same series from WDS.
            return None, False

    # The code legend (getCodeSets) and the table metadata behind the
    # newer-data note do not depend on the data; asked together they cost one
    # round trip instead of three. Both are cached and neither raises.
    (root, was_cached), legend, newer = await gather_or_cancel(
        data(),
        wds_client.observation_legend(),
        _newer_data(product_id, end_period, lang),
    )
    source_url = url
    if root is None:
        series, any_series_truncated, source_url = await _series_from_wds(
            product_id, key, params, lang
        )
    else:
        series, any_series_truncated = _parse_data(
            root, max_rows=constants.MAX_ROWS, legend=legend, lang=lang
        )
    if root is not None:
        await _add_spans(series)
    spanned = span_note(
        (
            (date(int(o.period), 1, 1), o.ref_period_span)
            for s in series
            for o in s.observations
            if o.ref_period_span and _YEAR.fullmatch(o.period)
        ),
        lang,
    )
    # Before the MAX_SERIES cut, so a member is not reported missing only
    # because its series fell past the cap.
    missing_note = await _missing_members_note(product_id, key, series, lang)
    series_total = len(series)
    if series_total > constants.MAX_SERIES:
        series = series[: constants.MAX_SERIES]
    if request is not None and request.active:
        window_start = _start(start_period) if start_period else None
        window_end = _end(end_period) if end_period else None
        series = [
            await _transform(
                s,
                request,
                source_ppy,
                lang=lang,
                latest_n=latest_n,
                window_start=window_start,
                window_end=window_end,
            )
            for s in series
        ]
    row_count = sum(len(s.observations) for s in series)

    notes: list[str] = []
    if spanned:
        notes.append(spanned.rstrip("."))
    if missing_note:
        notes.append(missing_note)
    if default_applied:
        notes.append(
            _say(
                lang,
                f"no period filter given: latest {constants.DEFAULT_LAST_N} observations per "
                "series (pass last_n_observations or start_period/end_period for more)",
                f"aucun filtre de période : les {constants.DEFAULT_LAST_N} dernières "
                "observations par série (passez last_n_observations ou "
                "start_period/end_period pour en obtenir plus)",
            )
        )
    if any_series_truncated:
        notes.append(
            _say(
                lang,
                f"newest {constants.MAX_ROWS} rows kept per series",
                f"les {constants.MAX_ROWS} lignes les plus récentes gardées par série",
            )
        )
    if series_total > constants.MAX_SERIES:
        notes.append(
            _say(
                lang,
                f"first {constants.MAX_SERIES} of {series_total} series; narrow the key",
                f"{constants.MAX_SERIES} premières séries sur {series_total} ; précisez la clé",
            )
        )
    if legend is None:
        notes.append(
            _say(
                lang,
                "status, symbol and security-level codes are not decoded: WDS getCodeSets did "
                "not answer",
                "les codes de statut, de symbole et de niveau de sécurité ne sont pas décodés : "
                "getCodeSets du SDW n'a pas répondu",
            )
        )
    if newer:
        notes.insert(0, newer)
    if root is None:
        notes.insert(0, _blocked_note(lang))
    fetched = ", ".join(f"{name}={value}" for name, value in params.items())
    return SdmxData(
        dataflow_id=dataflow_id,
        key=key,
        series=series,
        row_count=row_count,
        series_total=series_total if series_total > constants.MAX_SERIES else None,
        provenance=make_provenance(
            source="statcan-sdmx" if root is not None else "statcan-wds",
            url=source_url,
            cached=was_cached,
            schema_name="statcan.sdmx.SdmxData",
            coverage=(
                _say(
                    lang,
                    "Computed by MapleStats from the published values (see each series' "
                    f"transformed.formula); the request asked for {fetched} so the lag is "
                    "covered, and only the requested window is returned.",
                    "Calculé par MapleStats à partir des valeurs publiées (voir "
                    f"transformed.formula de chaque série) ; la requête demandait {fetched} pour "
                    "couvrir le décalage, et seule la période demandée est renvoyée.",
                )
                if request is not None and request.active
                else None
            ),
            limits="; ".join(notes) if notes else None,
            lang=lang,
        ),
    )


async def _newer_data(product_id: int, end_period: str | None, lang: str) -> str | None:
    """A note when the table has periods after `end_period` (see shared/newer_data)."""
    if not end_period:
        return None
    try:
        first, ppy = parse_period(end_period)
        metadata, _ = await wds_client.cube_metadata_raw(product_id)
        latest = date.fromisoformat(str(metadata.get("cubeEndDate") or "")[:10])
    except (ValueError, InvalidInput, NotFound, UpstreamError, UpstreamUnavailable):
        # The note is a hint; a table WDS cannot describe still gets its data.
        return None
    requested_end = period_end(first, ppy) if ppy else first
    released = str(metadata.get("releaseTime") or "")[:10] or None
    return newer_data_note(
        requested_end=requested_end,
        latest=latest,
        latest_args="last_n_observations",
        released=released,
        lang=lang,
    )


async def get_vector_data(
    vector_id: int,
    *,
    start_period: str | None = None,
    end_period: str | None = None,
    last_n_observations: int | None = None,
    lang: str = "en",
    request: TransformRequest | None = None,
) -> SdmxData:
    # Before the first WDS call, so its errors are in the call's language too.
    wds_client.use_lang(lang)
    series_info = await wds_client.get_series_info_from_vector(vector_id)
    # Non-time dimension count from WDS metadata (cached), not the SDMX
    # structure, which is unusable for some tables.
    metadata = await wds_client.get_cube_metadata(series_info.product_id)
    n_non_time_dims = len(metadata.dimensions)
    key = ".".join(series_info.coordinate.split(".")[:n_non_time_dims])
    return await get_data(
        series_info.product_id,
        key,
        start_period=start_period,
        end_period=end_period,
        last_n_observations=last_n_observations,
        lang=lang,
        request=request,
    )
