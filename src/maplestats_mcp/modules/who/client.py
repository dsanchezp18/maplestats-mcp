"""Client for the WHO Global Health Observatory (GHO) OData API.

Checked live on 2026-11-29 (plain requests and the shared client, no key, no cookie):

- **Not deprecated, no documented successor.** The GHO OData API page
  (who.int/data/gho/info/gho-odata-api) is current and lists `ghoapi.azureedge.net/api` with
  worked examples; its only mention of a "new data portal" is a feedback form for the new
  GHO portal. data.who.int ("WHO Data" or Datadot) is a portal still being built ("WHO is
  building a new home for health data ... While data products and resources are migrated
  you can find more at www.who.int/data"); it publishes one CSV per indicator from blob
  storage and documents no API (`/api`, `/developers` answer HTTP 404). So this module
  reads the OData API. WHO may "modify or discontinue ... any means of accessing" its data
  without notice (data terms), so the live smoke script is the early warning.
- `GET /api/Indicator` lists 3,093 indicators (code, English name, `Language` always EN;
  `Language eq 'FR'` answers an empty list, so there is no French content) in 414 KB
  (1.9 s). Names carry HTML entities ("kg/m&#xb2;"), double spaces, and 156 `*_ARCHIVED`
  twins whose data stop around 2018. `/api/DIMENSION` lists 202 dimension types (code,
  title); `/api/DIMENSION/{code}/DimensionValues` lists a dimension's values (code, title,
  parent) and takes `$filter` (`Code in (...)`, `contains(tolower(Title),'x')`), `$top`,
  `$count` and `$orderby`; an unknown dimension answers HTTP 200 with an empty list, and
  DATASOURCE alone is 1.35 MB, so labels are read by code, never whole. `/api/Region`
  answered HTTP 200 with a body cut off after `"value":[` (not valid JSON), which is why
  every body is validated before it is cached. `/api/$metadata` is 12 MB (not read).
- `GET /api/{IndicatorCode}` is an entity set per indicator (case-insensitive path); an
  unknown code answers HTTP 404 with an empty body. A row has `Id`, `IndicatorCode`,
  `SpatialDimType` (COUNTRY, REGION, WORLDBANKINCOMEGROUP, GLOBAL), `SpatialDim`,
  `ParentLocation(Code)` (the WHO region), `TimeDimType` (YEAR), `TimeDim`, `Dim1`..`Dim3`
  with `Dim1Type`..`Dim3Type`, `DataSourceDim(Type)`, `Value` (text), `NumericValue`,
  `Low`, `High`, `Comments`, `Date`, `TimeDimensionValue`, `TimeDimensionBegin/End`.
  SEX is Dim1 in 1,291 sampled rows and Dim2 in 6; a few indicators mix a row with no
  breakdown and rows split by sex (SA_0000001443).
- OData options that work: `$filter` (`SpatialDim eq 'CAN'`, `SpatialDim in ('CAN','USA')`,
  `TimeDim ge 2015`, `Dim1 eq 'SEX_BTSX'`, `Dim2 eq null`, `and`/`or`; case-insensitive
  codes), `$select`, `$orderby`, `$skip`, `$count=true` (`@odata.count`). A call with no
  `$top` returns every matching row unpaged, with no `@odata.nextLink` (WHOSIS_000001: 14,112
  rows, 8.4 MB, 3.8 s); an explicit `$top` above 1000 is HTTP 400. An unknown country
  answers HTTP 200 with an empty list; an unknown property is HTTP 400 with an OData error
  whose `innererror` carries a stack trace (never shown).
- Values, from 300 indicators sampled (2,777 Canada rows; 115 indicators, 38%, have no row
  for Canada at all): `NumericValue` is null for 872 rows because the answer is text (Yes,
  No, a dash, "Not available") or a number WHO keeps only as text ("4", "200"); `Value` is
  the rounded display text ("100" beside NumericValue 99.5999), with bounds written
  "80.5 [80.3-80.7]", "37 000 [31 000 - 42 000]" or "86 [72 - >98]" (`High` 98: the sign is
  lost in the number). `Low` and `High` are always both present or both null and bracket
  `NumericValue`. 24 rows have neither value nor text. `Comments` carry projections ("This
  is a projection", 2030 rows), subnational scope and data notes. `TimeDimensionValue` is
  "2018-2019" for a span (TimeDim 2019). Several rows can share a country, year and
  breakdown when two data sources report it (CaseCS: two for each year). Nothing non-finite
  was seen (NumericValue is an Edm.Decimal), but it is handled.
- No rate limit, no rate-limit header; eight parallel calls and 300 sequential calls at about
  one a second all answered HTTP 200. Calls took 0.6 to 3 s (a page of 1,000 rows 2.5 s).
"""

from __future__ import annotations

import html
import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal
from urllib.parse import quote

import httpx

from maplestats_mcp.modules.who import constants
from maplestats_mcp.modules.who.schemas import (
    CountryComparison,
    Dimension,
    DimensionList,
    DimensionValue,
    IndicatorSearchResult,
    IndicatorSeries,
    IndicatorSummary,
    Observation,
    Order,
    Place,
    PlaceKind,
    PlaceValue,
)
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.fr_typography import lang_error, truncation_note_lang
from maplestats_mcp.shared.http import api_get
from maplestats_mcp.shared.i18n import fr_number, french_spacing, normalize_lang, pick
from maplestats_mcp.shared.limits import (
    fit_to_budget,
    response_max_bytes,
)
from maplestats_mcp.shared.rate_limiter import get_limiter
from maplestats_mcp.shared.search import tokenize
from maplestats_mcp.shared.upstream_text import clean_detail, network_error

Sex = Literal["both", "male", "female"]

_CODE = re.compile(r"[A-Za-z0-9_.\-]{1,100}")
# Words people add to a question that no indicator name needs.
_QUERY_STOP = frozenset(
    {"of", "the", "in", "at", "by", "for", "to", "an", "and", "on", "with", "from", "per", "is"}
)
_TOTAL_WORDS = frozenset({"total", "all", "both sexes", "overall"})
_SLOTS = (1, 2, 3)
_MAX_VALUES_LISTED = 40
_MAX_OPTIONS_IN_ERROR = 12


def _lang(lang: str) -> str:
    return normalize_lang(lang)


def _say(lang: str, en: str, fr: str) -> str:
    return pick(lang, en, fr)


def _err[E: Exception](exc_cls: type[E], lang: str, en: str, fr: str) -> E:
    return lang_error(exc_cls, lang, en, fr)


def _licence(lang: str) -> str:
    return french_spacing(constants.LICENCE_FR) if lang == "fr" else constants.LICENCE


def _n(lang: str, value: int) -> str:
    """A whole number with the thousands separator of the language: 3,093 or 3 093."""
    return fr_number(value) if lang == "fr" else f"{value:,}"


def _this_year() -> int:
    """The current year (a function so tests can fix it)."""
    return datetime.now(UTC).year


# ------------------------------------------------------------------ text and numbers


def _clean(value: Any) -> str | None:
    """A label or comment: HTML entities decoded, whitespace collapsed, None when empty."""
    if value is None:
        return None
    text = " ".join(html.unescape(str(value)).split())
    return text or None


def _finite(value: Any) -> float | None:
    """The number in an API value, or None when it is not a finite one.

    float() reads "NaN", "inf" and "-Infinity", and Python's JSON reader accepts the NaN
    and Infinity literals, so such a value would become a real observation. A string that
    is not a number ("Yes", "n/a") is no value either, never an error. A bool is not a
    number here.
    """
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def normalise(text: str) -> str:
    """Lower case, accents removed, every run of other characters one space."""
    folded = unicodedata.normalize("NFKD", text.casefold())
    plain = "".join(ch for ch in folded if not unicodedata.combining(ch))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", plain).split())


def _when(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


# ------------------------------------------------------------------------------ HTTP


def _url(path: str, **options: str) -> str:
    """URL of an entity set with OData options written as WHO's own examples write them.

    Checked live: `$filter` and the others as literal names, spaces as %20, and the quote
    marks, parentheses and commas of the filter syntax unescaped, are accepted. Values
    here are WHO codes checked against a list, integers, or words of one letter-and-digit
    token each, never free text.
    """
    url = constants.BASE_URL + quote(path, safe="/")
    if options:
        url += "?" + "&".join(f"{k}={quote(v, safe=chr(39) + '(),$')}" for k, v in options.items())
    return url


def _and(*parts: str | None) -> str | None:
    return " and ".join(part for part in parts if part) or None


def _error_text(response: httpx.Response) -> str:
    try:
        body = response.json()
        message = body["error"]["message"]
    except (ValueError, KeyError, TypeError):
        return clean_detail(response.text, 160)
    return clean_detail(str(message), 160)


async def _get(
    url: str,
    lang: str,
    *,
    timeout: float = constants.TIMEOUT_SECONDS,
    missing: tuple[str, str] | None = None,
) -> Any:
    """GET one URL through the shared client, with WHO's failures as typed errors.

    `missing` is the (English, French) NotFound message for an HTTP 404, which is how an
    unknown indicator code answers (empty body).
    """
    await get_limiter(
        constants.RATE_LIMIT_SOURCE,
        rate=constants.RATE_LIMIT_PER_SECOND,
        capacity=constants.RATE_LIMIT_CAPACITY,
    ).acquire()
    try:
        return await api_get(url, timeout=timeout)
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status == 404 and missing is not None:
            raise _err(NotFound, lang, *missing) from exc
        if status >= 500 or status == 429:
            raise _err(
                UpstreamUnavailable,
                lang,
                f"The WHO GHO API answered HTTP {status} ({url}). Try again shortly.",
                f"l'API GHO de l'OMS a répondu HTTP {status} ({url}). Réessayez sous peu.",
            ) from exc
        detail = _error_text(exc.response)
        raise _err(
            UpstreamError,
            lang,
            f"The WHO GHO API answered HTTP {status} for {url}: {detail}",
            f"l'API GHO de l'OMS a répondu HTTP {status} pour {url} : {detail}",
        ) from exc
    except httpx.HTTPError as exc:
        # A 200 answer that is not JSON (a cut-off body, a web page, an empty answer) lands
        # here as a DecodingError and becomes an UpstreamError that is never cached.
        raise network_error("The WHO GHO API", exc, lang) from exc


def _values(payload: Any, what: str, lang: str) -> list[dict[str, Any]]:
    """The `value` list of an OData answer, or an UpstreamError for anything else."""
    if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
        detail = clean_detail(str(payload["error"].get("message") or ""), 160)
        raise _err(
            UpstreamError,
            lang,
            f"{what}: WHO answered with an error: {detail}",
            f"{what} : l'OMS a répondu par une erreur : {detail}",
        )
    value = payload.get("value") if isinstance(payload, dict) else None
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise _err(
            UpstreamError,
            lang,
            f"{what}: unexpected response shape from the WHO GHO API.",
            f"{what} : forme de réponse inattendue de l'API GHO de l'OMS.",
        )
    return value


# ------------------------------------------------------------------------ catalogue


@dataclass(frozen=True)
class _Indicator:
    code: str
    name: str
    name_words: frozenset[str]
    code_words: frozenset[str]


async def _catalogue(lang: str) -> tuple[list[_Indicator], int, bool]:
    """Every live indicator (code, name, search words), the archived ones counted apart."""
    url = _url("Indicator")

    async def fetch() -> tuple[list[_Indicator], int]:
        payload = await _get(url, lang, timeout=constants.CATALOGUE_TIMEOUT_SECONDS)
        rows = _values(payload, "WHO indicator list", lang)
        found: list[_Indicator] = []
        archived = 0
        for row in rows:
            code, name = _clean(row.get("IndicatorCode")), _clean(row.get("IndicatorName"))
            if not code or not name:
                continue
            if code.upper().endswith("_ARCHIVED"):
                archived += 1
                continue
            found.append(
                _Indicator(
                    code,
                    name,
                    frozenset(tokenize(name)),
                    frozenset(tokenize(code.replace("_", " ").replace(".", " "))),
                )
            )
        if not found:
            raise _err(
                UpstreamError,
                lang,
                "The WHO indicator list came back empty.",
                "la liste des indicateurs de l'OMS est revenue vide.",
            )
        return found, archived

    (found, archived), cached = await cached_fetch(
        f"who:catalogue:{url}", constants.CACHE_TTL_CATALOGUE_SECONDS, fetch
    )
    return found, archived, cached


async def _indicator(indicator: str, lang: str) -> tuple[str, str]:
    """WHO's code (as WHO writes its case) and name for an indicator code, or NotFound."""
    code = indicator.strip()
    if not _CODE.fullmatch(code):
        raise _err(
            InvalidInput,
            lang,
            f"{indicator!r} is not a WHO indicator code (letters, digits, _ . - only, e.g. "
            "WHOSIS_000001). Find one with who_search_indicators.",
            f"{indicator!r} n'est pas un code d'indicateur de l'OMS (lettres, chiffres, _ . - "
            "seulement, p. ex. WHOSIS_000001). Trouvez-en un avec who_search_indicators.",
        )
    url = _url("Indicator", **{"$filter": f"IndicatorCode eq '{code}'"})

    async def fetch() -> tuple[str, str]:
        rows = _values(await _get(url, lang), f"WHO indicator {code}", lang)
        for row in rows:
            found, name = _clean(row.get("IndicatorCode")), _clean(row.get("IndicatorName"))
            if found and name:
                return found, name
        raise _err(
            NotFound,
            lang,
            f"{indicator!r} is not a WHO Global Health Observatory indicator code. Find one "
            "with who_search_indicators (e.g. WHOSIS_000001 for life expectancy at birth).",
            f"{indicator!r} n'est pas un code d'indicateur de l'Observatoire mondial de la "
            "santé de l'OMS. Trouvez-en un avec who_search_indicators (p. ex. WHOSIS_000001 "
            "pour l'espérance de vie à la naissance).",
        )

    (found, name), _ = await cached_fetch(
        f"who:indicator:{url}", constants.CACHE_TTL_CATALOGUE_SECONDS, fetch
    )
    return found, name


# ----------------------------------------------------------------------- dimensions


async def _dimension_types(lang: str) -> tuple[dict[str, str], bool]:
    """Dimension code -> title, from /api/DIMENSION, and whether it came from the cache."""
    url = _url("DIMENSION")

    async def fetch() -> dict[str, str]:
        rows = _values(await _get(url, lang), "WHO dimension list", lang)
        types = {
            code: _clean(row.get("Title")) or code
            for row in rows
            if (code := _clean(row.get("Code")))
        }
        if not types:
            raise _err(
                UpstreamError,
                lang,
                "The WHO dimension list came back empty.",
                "la liste des dimensions de l'OMS est revenue vide.",
            )
        return types

    types, cached = await cached_fetch(
        f"who:dimensions:{url}", constants.CACHE_TTL_DIMENSIONS_SECONDS, fetch
    )
    return types, cached


async def _dimension_values(
    dimension: str, codes: list[str], lang: str
) -> dict[str, DimensionValue]:
    """Labels of the given value codes of one dimension (read by code: DATASOURCE alone is
    1.35 MB)."""
    wanted = sorted(set(codes))
    found: dict[str, DimensionValue] = {}
    for start in range(0, len(wanted), 50):
        chunk = wanted[start : start + 50]
        listed = ",".join(f"'{code}'" for code in chunk)
        url = _url(f"DIMENSION/{dimension}/DimensionValues", **{"$filter": f"Code in ({listed})"})

        async def fetch(url: str = url) -> list[DimensionValue]:
            rows = _values(await _get(url, lang), f"WHO dimension {dimension}", lang)
            return [
                DimensionValue(
                    code=code,
                    label=_clean(row.get("Title")) or code,
                    parent=_clean(row.get("ParentTitle")),
                )
                for row in rows
                if (code := _clean(row.get("Code")))
            ]

        values, _ = await cached_fetch(
            f"who:dimvalues:{url}", constants.CACHE_TTL_DIMENSIONS_SECONDS, fetch
        )
        found.update({value.code: value for value in values})
    return found


async def _countries(lang: str) -> list[DimensionValue]:
    """Every WHO country, territory or area (234 on 2026-11-29): code, name, WHO region."""
    url = _url("DIMENSION/COUNTRY/DimensionValues")

    async def fetch() -> list[DimensionValue]:
        rows = _values(await _get(url, lang), "WHO country list", lang)
        countries = [
            DimensionValue(
                code=code,
                label=_clean(row.get("Title")) or code,
                parent=_clean(row.get("ParentTitle")),
            )
            for row in rows
            if (code := _clean(row.get("Code")))
        ]
        if not countries:
            raise _err(
                UpstreamError,
                lang,
                "The WHO country list came back empty.",
                "la liste des pays de l'OMS est revenue vide.",
            )
        return countries

    countries, _ = await cached_fetch(
        f"who:countries:{url}", constants.CACHE_TTL_DIMENSIONS_SECONDS, fetch
    )
    return countries


def _value_models(rows: list[dict[str, Any]]) -> list[DimensionValue]:
    """DimensionValues rows as models (code, label, parent), rows without a code left out."""
    return [
        DimensionValue(
            code=code,
            label=_clean(row.get("Title")) or code,
            parent=_clean(row.get("ParentTitle")),
        )
        for row in rows
        if (code := _clean(row.get("Code")))
    ]


def _value_matches(value: DimensionValue, dimension: str, words: list[str]) -> bool:
    """Whether every query word is in the label or in the code, accents and punctuation
    folded. A code counts without its dimension's own prefix ("SEX_MLE" as "mle"), so the
    dimension's name does not match every value, and a code pasted whole ("SEX_MLE") has
    its leading dimension word dropped the same way."""
    prefix = normalise(dimension).split()
    if len(words) > len(prefix) and words[: len(prefix)] == prefix:
        words = words[len(prefix) :]
    tail = normalise(value.code.removeprefix(f"{dimension}_"))
    return all(word in f"{normalise(value.label)} {tail}" for word in words)


def _region_place(code: str) -> Place:
    return Place(code=code, name=constants.WHO_REGIONS[code], kind="region")


def _income_place(code: str) -> Place:
    return Place(code=code, name=constants.INCOME_GROUPS[code], kind="income_group")


def _global_place() -> Place:
    return Place(code=constants.GLOBAL_CODE, name="Global", kind="global")


def _group_places() -> dict[str, Place]:
    """Regions, income groups and the world, by normalised name and by code."""
    places: dict[str, Place] = {}
    for code in constants.WHO_REGIONS:
        place = _region_place(code)
        places[normalise(code)] = places[normalise(place.name)] = place
    for code in constants.INCOME_GROUPS:
        place = _income_place(code)
        places[normalise(code)] = places[normalise(place.name)] = place
        places[normalise(place.name.replace("-", " ") + " countries")] = place
    places[normalise(constants.GLOBAL_CODE)] = _global_place()
    return places


def _canada() -> Place:
    return Place(code=constants.CANADA, name="Canada", kind="country", who_region="Americas")


def _country_place(country: DimensionValue) -> Place:
    return Place(code=country.code, name=country.label, kind="country", who_region=country.parent)


async def _resolve_place(text: str, lang: str) -> Place:
    """A WHO country (ISO3 code or name), region, income group or the world."""
    raw = text.strip()
    key = normalise(raw)
    if not key:
        raise _err(
            InvalidInput,
            lang,
            "A place must not be empty (e.g. CAN, USA, 'United Kingdom', AMR, GLOBAL).",
            "un lieu ne doit pas être vide (p. ex. CAN, USA, 'United Kingdom', AMR, GLOBAL).",
        )
    if raw.upper() == constants.CANADA or key == "canada":
        return _canada()
    groups = _group_places()
    if key in groups:
        return groups[key]
    countries = await _countries(lang)
    by_code = {country.code.upper(): country for country in countries}
    if key in constants.AMBIGUOUS_PLACES:
        names = "; ".join(
            f"{place.name} ({place.code})"
            for code in constants.AMBIGUOUS_PLACES[key]
            if (
                place := groups.get(normalise(code))
                or (_country_place(by_code[code]) if code in by_code else None)
            )
        )
        raise _err(
            InvalidInput,
            lang,
            f"{text!r} matches several WHO places: {names}. Use the ISO3 or region code.",
            f"{text!r} correspond à plusieurs lieux de l'OMS : {names}. Utilisez le code ISO3 "
            "ou le code de région.",
        )
    alias = constants.PLACE_ALIASES.get(key)
    if alias == constants.GLOBAL_CODE:
        return _global_place()
    if alias is not None and alias in by_code:
        return _country_place(by_code[alias])
    if raw.upper() in by_code:
        return _country_place(by_code[raw.upper()])
    exact = [c for c in countries if normalise(c.label) == key]
    if len(exact) == 1:
        return _country_place(exact[0])
    words = set(key.split())
    close = [c for c in countries if words <= set(normalise(c.label).split())]
    if len(close) == 1:
        return _country_place(close[0])
    if close:
        names = "; ".join(f"{c.label} ({c.code})" for c in close[:8])
        raise _err(
            InvalidInput,
            lang,
            f"{text!r} matches several WHO places: {names}. Use the ISO3 code.",
            f"{text!r} correspond à plusieurs lieux de l'OMS : {names}. Utilisez le code ISO3.",
        )
    raise _err(
        InvalidInput,
        lang,
        f"{text!r} is not a WHO country, region or income group. Give an ISO3 code (CAN, USA, "
        "GBR) or a country name, a WHO region code (AFR, AMR, EMR, EUR, SEAR, WPR), an "
        "income group (WB_HI, WB_UMI, WB_LMI, WB_LI) or GLOBAL; who_list_dimensions with "
        "dimension='COUNTRY' lists the countries.",
        f"{text!r} n'est ni un pays, ni une région, ni un groupe de revenu de l'OMS. Donnez "
        "un code ISO3 (CAN, USA, GBR) ou un nom de pays, un code de région de l'OMS (AFR, "
        "AMR, EMR, EUR, SEAR, WPR), un groupe de revenu (WB_HI, WB_UMI, WB_LMI, WB_LI) ou "
        "GLOBAL ; who_list_dimensions avec dimension='COUNTRY' liste les pays.",
    )


# ----------------------------------------------------------------------------- rows


@dataclass(frozen=True)
class _Row:
    place: str
    place_type: str
    region: str | None
    year: int
    period: str | None
    value: float | None
    text: str | None
    low: float | None
    high: float | None
    slots: tuple[tuple[int, str, str], ...]
    source: str | None
    comment: str | None
    updated: datetime | None

    @property
    def has_value(self) -> bool:
        return self.value is not None or self.text is not None

    @property
    def cell(self) -> tuple[tuple[int, str, str], ...]:
        return self.slots

    @property
    def key(self) -> frozenset[tuple[str, str]]:
        """Its breakdown values without the Dim slot each sits in: SEX is Dim2, not Dim1, in
        a few rows, and the same combination in another slot is still that combination."""
        return frozenset((kind, code) for _, kind, code in self.slots)


# WHO marks a projection only in the row's comment, always as the sentence "This is a
# projection." (all 3,000 rows of M_Est_tob_curr, M_Est_smk_curr and M_Est_cig_curr, checked
# live 2026-11-29; no other indicator sampled had one). The sentence is matched whole, so
# "This is not a projection" and "Projections are available" are not projections.
_PROJECTION_SENTENCE = re.compile(r"\bthis is a projection\b", re.IGNORECASE)


def _is_projection(row: _Row) -> bool:
    return bool(row.comment and _PROJECTION_SENTENCE.search(row.comment))


def _is_observed(row: _Row) -> bool:
    """A row that is no projection and whose year is not after this one: a year later than
    the current one cannot be an observation, whatever its comment says."""
    return not _is_projection(row) and row.year <= _this_year()


def _parse(raw: dict[str, Any]) -> _Row | None:
    """One API row, or None when it has no year or place (never seen on 2026-11-29)."""
    year = raw.get("TimeDim")
    place = _clean(raw.get("SpatialDim"))
    if isinstance(year, bool) or not isinstance(year, int) or not place:
        return None
    slots: list[tuple[int, str, str]] = []
    for index in _SLOTS:
        kind, code = _clean(raw.get(f"Dim{index}Type")), _clean(raw.get(f"Dim{index}"))
        if kind and code:
            slots.append((index, kind, code))
    span = _clean(raw.get("TimeDimensionValue"))
    value = raw.get("Value")
    text = str(value).strip() if value is not None else ""
    low, high = _finite(raw.get("Low")), _finite(raw.get("High"))
    return _Row(
        place=place,
        place_type=_clean(raw.get("SpatialDimType")) or "",
        region=_clean(raw.get("ParentLocation")),
        year=year,
        period=span if span and span != str(year) else None,
        value=_finite(raw.get("NumericValue")),
        text=text or None,
        # WHO's bounds always come in a pair around the number; a lone one is not an estimate.
        low=low if low is not None and high is not None else None,
        high=high if low is not None and high is not None else None,
        slots=tuple(slots),
        source=_clean(raw.get("DataSourceDim")),
        comment=_clean(raw.get("Comments")),
        updated=_when(raw.get("Date")),
    )


# What a refused request can be narrowed with, by caller: only get_indicator has
# start_year/end_year; compare_countries has year and the places it asks for.
_NARROW_SERIES = (
    "Narrow it with start_year and end_year.",
    "Restreignez avec start_year et end_year.",
)
_NARROW_PEERS = (
    "Narrow it with year or a shorter countries list.",
    "Restreignez avec year ou une liste countries plus courte.",
)


async def _rows(
    code: str,
    expression: str | None,
    lang: str,
    narrow: tuple[str, str] = _NARROW_SERIES,
) -> tuple[list[_Row], str, bool]:
    """Every row of an indicator matching the filter, read in pages of 1,000.

    Returns the rows, the URL of the unpaged query (what a reader can open), and whether
    the answer came from the cache. More than MAX_ROWS matching rows is refused, never cut;
    `narrow` is the (English, French) sentence saying how the caller's request can be cut.
    """
    options = {"$filter": expression} if expression else {}
    url = _url(code, **options)
    missing = (
        (
            f"{code!r} is not a WHO Global Health Observatory indicator code. Find one with "
            "who_search_indicators."
        ),
        (
            f"{code!r} n'est pas un code d'indicateur de l'Observatoire mondial de la santé de "
            "l'OMS. Trouvez-en un avec who_search_indicators."
        ),
    )

    async def fetch() -> list[_Row]:
        raw: list[dict[str, Any]] = []
        total = 0
        page = 0
        while True:
            paging = {"$orderby": "Id", "$top": str(constants.PAGE_ROWS)}
            paging["$skip"] = str(page * constants.PAGE_ROWS)
            if page == 0:
                paging["$count"] = "true"
            payload = await _get(_url(code, **options, **paging), lang, missing=missing)
            raw += _values(payload, f"WHO indicator {code}", lang)
            if page == 0:
                count = payload.get("@odata.count") if isinstance(payload, dict) else None
                if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                    raise _err(
                        UpstreamError,
                        lang,
                        f"WHO indicator {code}: the answer carries no row count.",
                        f"indicateur {code} de l'OMS : la réponse n'indique pas le nombre de "
                        "lignes.",
                    )
                total = count
                if total > constants.MAX_ROWS:
                    # The French number gets its own thousands separator: a blanket
                    # replace of "," would also eat the commas of the sentence.
                    raise _err(
                        InvalidInput,
                        lang,
                        f"{code} has {_n(lang, total)} rows for this request, more than the "
                        f"{_n(lang, constants.MAX_ROWS)} this tool reads. {narrow[0]}",
                        f"{code} compte {_n(lang, total)} lignes pour cette requête, plus que "
                        f"les {_n(lang, constants.MAX_ROWS)} que cet outil lit. {narrow[1]}",
                    )
            page += 1
            if page * constants.PAGE_ROWS >= total:
                break
        if len(raw) != total:
            raise _err(
                UpstreamError,
                lang,
                f"WHO indicator {code}: read {_n(lang, len(raw))} of {_n(lang, total)} rows.",
                f"indicateur {code} de l'OMS : {_n(lang, len(raw))} lignes lues sur "
                f"{_n(lang, total)}.",
            )
        return [row for item in raw if (row := _parse(item)) is not None]

    rows, cached = await cached_fetch(f"who:rows:{url}", constants.CACHE_TTL_DATA_SECONDS, fetch)
    return rows, url, cached


# ------------------------------------------------------------------ labels and cells


@dataclass
class _Labels:
    """Names of dimension types and labels of their values, for the rows read."""

    names: dict[str, str]
    values: dict[tuple[str, str], DimensionValue]

    def type_name(self, kind: str) -> str:
        return self.names.get(kind, kind)

    def label(self, kind: str, code: str) -> str:
        found = self.values.get((kind, code))
        return found.label if found else code


async def _labels(rows: list[_Row], lang: str) -> _Labels:
    codes: dict[str, set[str]] = {}
    for row in rows:
        for _, kind, code in row.slots:
            codes.setdefault(kind, set()).add(code)
        if row.source:
            codes.setdefault("DATASOURCE", set()).add(row.source)
    names = (await _dimension_types(lang))[0] if codes else {}
    values: dict[tuple[str, str], DimensionValue] = {}
    for kind, kind_codes in sorted(codes.items()):
        found = await _dimension_values(kind, sorted(kind_codes), lang)
        values.update({(kind, code): value for code, value in found.items()})
    return _Labels(names, values)


def _sex_of(cell: tuple[tuple[int, str, str], ...]) -> str | None:
    return next((code for _, kind, code in cell if kind == constants.SEX_DIMENSION), None)


def _describe(row: _Row, labels: _Labels) -> tuple[str | None, str | None]:
    """The sex label and the other breakdowns of a row, as 'Dimension: label' text."""
    sex = None
    others: list[str] = []
    for _, kind, code in row.slots:
        label = labels.label(kind, code)
        if kind == constants.SEX_DIMENSION:
            sex = label
        else:
            others.append(f"{labels.type_name(kind)}: {label}")
    return sex, "; ".join(others) or None


def _observation(row: _Row, labels: _Labels) -> Observation:
    sex, breakdown = _describe(row, labels)
    return Observation(
        year=row.year,
        period=row.period,
        value=row.value,
        value_text=row.text,
        low=row.low,
        high=row.high,
        sex=sex,
        breakdown=breakdown,
        comment=row.comment,
        projection=not _is_observed(row),
        data_source=labels.label("DATASOURCE", row.source) if row.source else None,
    )


def _listed(options: list[str]) -> str:
    shown = ", ".join(options[:_MAX_OPTIONS_IN_ERROR])
    more = len(options) - _MAX_OPTIONS_IN_ERROR
    return shown + (f", ... ({more} more)" if more > 0 else "")


def _dimension_info(rows: list[_Row], labels: _Labels) -> tuple[list[Dimension], bool]:
    """The breakdowns present in `rows`, each with the values that occur."""
    present: dict[str, dict[str, None]] = {}
    for row in rows:
        for _, kind, code in row.slots:
            present.setdefault(kind, {})[code] = None
    cut = False
    dimensions: list[Dimension] = []
    for kind, codes in present.items():
        ordered = sorted(codes, key=lambda code: labels.label(kind, code))
        if len(ordered) > _MAX_VALUES_LISTED:
            cut = True
        dimensions.append(
            Dimension(
                code=kind,
                name=labels.type_name(kind),
                values=[
                    DimensionValue(code=code, label=labels.label(kind, code))
                    for code in ordered[:_MAX_VALUES_LISTED]
                ],
            )
        )
    return dimensions, cut


def _match_value(kind: str, wanted: str, options: dict[str, str], lang: str) -> str:
    """The code among `options` (code -> label) that `wanted` names, or an InvalidInput."""
    key = normalise(wanted)
    for code, label in options.items():
        if wanted.strip().casefold() == code.casefold() or key == normalise(label):
            return code
    words = set(key.split())
    close = [
        code for code, label in options.items() if words and words <= set(normalise(label).split())
    ]
    if len(close) == 1:
        return close[0]
    listed = _listed([f"{label} ({code})" for code, label in options.items()])
    if close:
        raise _err(
            InvalidInput,
            lang,
            f"{wanted!r} matches several {kind} values; use the code. Values: {listed}.",
            f"{wanted!r} correspond à plusieurs valeurs de {kind} ; utilisez le code. "
            f"Valeurs : {listed}.",
        )
    raise _err(
        InvalidInput,
        lang,
        f"{wanted!r} is not a {kind} value of this indicator. Values: {listed}.",
        f"{wanted!r} n'est pas une valeur de {kind} de cet indicateur. Valeurs : {listed}.",
    )


def _filter_cells(
    cells: list[tuple[tuple[int, str, str], ...]],
    labels: _Labels,
    sex: Sex | None,
    breakdown: dict[str, str] | None,
    lang: str,
) -> list[tuple[tuple[int, str, str], ...]]:
    """The cells (one combination of breakdown values each) that `sex` and `breakdown` name."""
    kept = list(cells)
    if sex is not None:
        wanted = constants.SEX_CODES[sex]
        sexes = {_sex_of(cell) for cell in kept} - {None}
        if not sexes:
            raise _err(
                InvalidInput,
                lang,
                "This indicator has no breakdown by sex; leave sex out.",
                "Cet indicateur n'a pas de ventilation par sexe ; omettez sex.",
            )
        if wanted not in sexes:
            have = _listed(sorted(labels.label(constants.SEX_DIMENSION, c or "") for c in sexes))
            raise _err(
                InvalidInput,
                lang,
                f"This indicator has no {sex!r} row for this place. Sexes available: {have}.",
                f"Cet indicateur n'a pas de ligne {sex!r} pour ce lieu. Sexes disponibles : "
                f"{have}.",
            )
        kept = [cell for cell in kept if _sex_of(cell) == wanted]
    for name, wanted_value in (breakdown or {}).items():
        types = {kind for cell in kept for _, kind, _ in cell if kind != constants.SEX_DIMENSION}
        kind = next(
            (
                t
                for t in sorted(types)
                if name.strip().casefold() == t.casefold()
                or normalise(name) == normalise(labels.type_name(t))
            ),
            None,
        )
        if kind is None:
            have = _listed(sorted(f"{labels.type_name(t)} ({t})" for t in types)) or "none"
            raise _err(
                InvalidInput,
                lang,
                f"{name!r} is not a breakdown of this indicator. Breakdowns: {have}. Sex has "
                "its own argument.",
                f"{name!r} n'est pas une ventilation de cet indicateur. Ventilations : {have}. "
                "Le sexe a son propre argument.",
            )
        options = {
            code: labels.label(kind, code) for cell in kept for _, k, code in cell if k == kind
        }
        code = _match_value(kind, wanted_value, options, lang)
        kept = [cell for cell in kept if any(k == kind and c == code for _, k, c in cell)]
    return kept


def _is_total(kind: str, code: str, labels: _Labels) -> bool:
    label = normalise(labels.label(kind, code))
    return code.upper().endswith(("_TOTL", "_TOTAL")) or label in _TOTAL_WORDS


def _choose_cell(
    rows: list[_Row],
    labels: _Labels,
    sex: Sex | None,
    breakdown: dict[str, str] | None,
    lang: str,
) -> tuple[tuple[tuple[int, str, str], ...], bool]:
    """The one breakdown combination to compare, and whether rows with no sex split were
    set aside for it: what was asked, else the total.

    With no `sex`, a row for both sexes (or with no sex split) is the default. For a
    dimension left unspecified that has several values, the one value that is a total
    ("Total", "_TOTL") is taken; any other ambiguity is an error that lists the choices,
    since ranking countries on an arbitrary age group would mislead.
    """
    # One cell per combination of values, whichever slots hold them.
    by_key = {row.key: row.cell for row in rows if row.has_value}
    cells = sorted(by_key.values())
    if sex is None and any(_sex_of(cell) for cell in cells):
        both = [cell for cell in cells if _sex_of(cell) in (None, constants.SEX_CODES["both"])]
        cells = both or cells
    cells = _filter_cells(cells, labels, sex, breakdown, lang)
    # An indicator can have a row with no breakdown beside rows split by sex (SA_0000001443
    # for Canada: 2002 has none, 2004 has all three). Both are "the total", so the choice
    # was not one the caller could make: the both-sexes rows are taken, and the caller is
    # told, instead of an error that lists one lone choice.
    set_aside = False
    if sex is None:
        both_sexes = [cell for cell in cells if _sex_of(cell) == constants.SEX_CODES["both"]]
        if both_sexes and len(both_sexes) < len(cells):
            cells, set_aside = both_sexes, True
    named = {normalise(name) for name in (breakdown or {})}
    kinds = {kind for cell in cells for _, kind, _ in cell}
    for kind in sorted(kinds - {constants.SEX_DIMENSION}):
        if normalise(kind) in named or normalise(labels.type_name(kind)) in named:
            continue
        codes = {code for cell in cells for _, k, code in cell if k == kind}
        totals = [code for code in codes if _is_total(kind, code, labels)]
        if len(codes) > 1 and len(totals) == 1:
            cells = [
                cell for cell in cells if any(k == kind and c == totals[0] for _, k, c in cell)
            ]
    if len(cells) == 1:
        return cells[0], set_aside
    if not cells:
        raise _err(
            InvalidInput,
            lang,
            "No row of this indicator matches that breakdown.",
            "Aucune ligne de cet indicateur ne correspond à cette ventilation.",
        )
    varying: list[str] = []
    for kind in sorted({kind for cell in cells for _, kind, _ in cell}):
        codes = sorted({code for cell in cells for _, k, code in cell if k == kind})
        if len(codes) > 1 or any(kind not in {k for _, k, _ in cell} for cell in cells):
            options = _listed([f"{labels.label(kind, code)} ({code})" for code in codes])
            varying.append(f"{labels.type_name(kind)} ({kind}): {options}")
    raise _err(
        InvalidInput,
        lang,
        "This indicator has several breakdowns, so a comparison needs one. Pass breakdown "
        "(e.g. {'AGEGROUP': 'AGEGROUP_YEARS18-PLUS'}) or sex. Choices: "
        + " | ".join(varying)
        + ".",
        "Cet indicateur a plusieurs ventilations ; une comparaison en exige une. Passez "
        "breakdown (p. ex. {'AGEGROUP': 'AGEGROUP_YEARS18-PLUS'}) ou sex. Choix : "
        + " | ".join(varying)
        + ".",
    )


def _cell_text(cell: tuple[tuple[int, str, str], ...], labels: _Labels) -> str:
    parts = [f"{labels.type_name(kind)}: {labels.label(kind, code)}" for _, kind, code in cell]
    return "; ".join(parts) or "no breakdown"


# ------------------------------------------------------------------ provenance, text


def _citation(name: str, code: str, as_of: datetime | None, lang: str) -> str:
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    year = f" {as_of.year}," if as_of else ""
    return _say(
        lang,
        f"WHO, {name} [{code}], Global Health Observatory,{year} accessed {today}. Underlying "
        "data provided by the countries concerned (WHO's GHO metadata names each source).",
        f"OMS, {name} [{code}], Observatoire mondial de la santé,{year} consulté le {today}. "
        "Données sous-jacentes fournies par les pays concernés (les métadonnées de l'OMS "
        "nomment chaque source).",
    )


def _provenance(
    schema: str,
    url: str,
    cached: bool,
    as_of: datetime | None,
    lang: str,
    *,
    limits: str | None = None,
    extra_coverage: str | None = None,
):
    base = _say(
        lang,
        "WHO's labels (indicators, dimensions, countries) and comments are in English only. "
        "Rows WHO lists with no value are left out.",
        "Les libellés de l'OMS (indicateurs, dimensions, pays) et ses commentaires sont "
        "uniquement en anglais. Les lignes que l'OMS publie sans valeur sont omises.",
    )
    return make_provenance(
        source=constants.SOURCE,
        url=url,
        cached=cached,
        schema_name=f"who.{schema}",
        as_of=as_of,
        freshness=_say(
            lang,
            "WHO revises its series a few times a year; as_of is the newest update date WHO "
            "gives a row in this result.",
            "L'OMS révise ses séries quelques fois par année ; as_of est la date de mise à jour "
            "la plus récente que l'OMS donne à une ligne de ce résultat.",
        ),
        coverage=" ".join(part for part in (base, extra_coverage) if part),
        limits=limits,
        licence=_licence(lang),
        commercial_use="not_allowed",
        lang=lang,
    )


def _newest(rows: list[_Row]) -> datetime | None:
    dates = [row.updated for row in rows if row.updated is not None]
    return max(dates) if dates else None


# ------------------------------------------------------------------------- search


async def search_indicators(query: str, limit: int = 25, lang: str = "en") -> IndicatorSearchResult:
    lang = _lang(lang)
    asked = [word for word in tokenize(query) if word not in _QUERY_STOP]
    if not asked:
        raise _err(
            InvalidInput,
            lang,
            "Give words to search for, e.g. 'life expectancy' or 'tobacco use'.",
            "donnez des mots à chercher, p. ex. 'life expectancy' ou 'tobacco use'.",
        )
    if limit < 1:
        raise _err(InvalidInput, lang, "limit must be at least 1.", "limit doit valoir au moins 1.")
    limit = min(limit, constants.MAX_SEARCH_RESULTS)
    indicators, archived, cached = await _catalogue(lang)

    ignored = [
        word
        for word in dict.fromkeys(asked)
        if not any(word in i.name_words or word in i.code_words for i in indicators)
    ]
    required = [word for word in dict.fromkeys(asked) if word not in ignored]
    scored: list[tuple[int, int, str, _Indicator]] = []
    exact = query.strip().upper()
    for indicator in indicators:
        if not required:
            break
        if not all(w in indicator.name_words or w in indicator.code_words for w in required):
            continue
        in_name = sum(1 for w in required if w in indicator.name_words)
        first = 0 if indicator.code.upper() == exact else 1
        scored.append((first, -in_name, f"{len(indicator.name):04d}{indicator.name}", indicator))
    scored.sort(key=lambda item: item[:3])
    matches = [item[3] for item in scored]
    listed = [IndicatorSummary(code=i.code, name=i.name) for i in matches[:limit]]

    notes: list[str] = []
    if ignored:
        notes.append(
            _say(
                lang,
                f"No indicator name contains {', '.join(ignored)}, so those words were not "
                "required (WHO's names are English and name health measures, not places).",
                f"Aucun nom d'indicateur ne contient {', '.join(ignored)} ; ces mots n'ont "
                "donc pas été exigés (les noms de l'OMS sont en anglais et désignent des mesures de santé, "
                "non des lieux).",
            )
        )
    if not listed:
        notes.append(
            _say(
                lang,
                "No indicator contains every word. WHO's names are English: try fewer or different words (WHO's own "
                "terms: 'mortality', 'prevalence', 'age-standardized', 'per 100 000').",
                "Aucun indicateur ne contient tous les mots. Les noms de l'OMS sont en anglais : "
                "essayez moins de mots ou d'autres mots (termes de l'OMS : 'mortality', "
                "'prevalence', 'age-standardized', 'per 100 000').",
            )
        )
    limits = truncation_note_lang(
        lang, returned=len(listed), total=len(matches), unit="matches", unit_fr="résultats"
    )
    return IndicatorSearchResult(
        query=query,
        indicators=listed,
        total_matches=len(matches),
        ignored_words=ignored,
        notes=notes,
        provenance=_provenance(
            "IndicatorSearchResult",
            _url("Indicator"),
            cached,
            None,
            lang,
            limits=limits,
            extra_coverage=_say(
                lang,
                f"{_n(lang, len(indicators))} live indicators searched; {archived} archived ones "
                "(codes ending _ARCHIVED, last updated years ago) are left out but can still "
                "be fetched by code. Every word must appear in the name or code.",
                f"{_n(lang, len(indicators))} indicateurs actifs interrogés ; {archived} indicateurs "
                "archivés (codes se terminant par _ARCHIVED, mis à jour il y a des années) "
                "sont omis mais restent accessibles par code. Chaque mot doit figurer dans le "
                "nom ou le code.",
            ),
        ),
    )


# -------------------------------------------------------------------- get_indicator


def _validate_years(
    start_year: int | None, end_year: int | None, most_recent: int | None, lang: str
) -> None:
    if most_recent is not None and (start_year is not None or end_year is not None):
        raise _err(
            InvalidInput,
            lang,
            "Use most_recent or start_year/end_year, not both.",
            "utilisez most_recent ou start_year/end_year, pas les deux.",
        )
    if most_recent is not None and not 1 <= most_recent <= 200:
        raise _err(
            InvalidInput,
            lang,
            "most_recent must be between 1 and 200 years.",
            "most_recent doit être compris entre 1 et 200 ans.",
        )
    for name, year in (("start_year", start_year), ("end_year", end_year)):
        if year is not None and not 1900 <= year <= 2100:
            raise _err(
                InvalidInput,
                lang,
                f"{name} must be a four-digit year, got {year}.",
                f"{name} doit être une année à quatre chiffres, reçu {year}.",
            )
    if start_year is not None and end_year is not None and start_year > end_year:
        raise _err(
            InvalidInput,
            lang,
            f"start_year ({start_year}) is after end_year ({end_year}); swap them.",
            f"start_year ({start_year}) est postérieur à end_year ({end_year}) ; inversez-les.",
        )


def _years_filter(start_year: int | None, end_year: int | None) -> str | None:
    return _and(
        f"TimeDim ge {start_year}" if start_year is not None else None,
        f"TimeDim le {end_year}" if end_year is not None else None,
    )


def _period_text(start_year: int | None, end_year: int | None, lang: str) -> str:
    """ " between 2015 and 2020", " from 2015 on", " up to 2020" or " in 2015", as asked."""
    if start_year is None and end_year is None:
        return ""
    if start_year is None:
        return _say(lang, f" up to {end_year}", f" jusqu'en {end_year}")
    if end_year is None:
        return _say(lang, f" from {start_year} on", f" à partir de {start_year}")
    if start_year == end_year:
        return _say(lang, f" in {start_year}", f" en {start_year}")
    return _say(lang, f" between {start_year} and {end_year}", f" entre {start_year} et {end_year}")


async def get_indicator(
    indicator: str,
    country: str = constants.CANADA,
    start_year: int | None = None,
    end_year: int | None = None,
    most_recent: int | None = None,
    sex: Sex | None = None,
    breakdown: dict[str, str] | None = None,
    include_projections: bool = False,
    lang: str = "en",
) -> IndicatorSeries:
    lang = _lang(lang)
    _validate_years(start_year, end_year, most_recent, lang)
    code, name = await _indicator(indicator, lang)
    place = await _resolve_place(country, lang)
    expression = _and(f"SpatialDim eq '{place.code}'", _years_filter(start_year, end_year))
    rows, url, cached = await _rows(code, expression, lang)
    if not rows:
        raise _err(
            NotFound,
            lang,
            f"WHO has no value for {code} ({name}) for {place.name}"
            f"{_period_text(start_year, end_year, lang)}. About a third of WHO indicators have "
            "no row for a given country; try another indicator, a wider period or another place.",
            f"L'OMS n'a aucune valeur pour {code} ({name}) pour {place.name}"
            f"{_period_text(start_year, end_year, lang)}. Environ le tiers des indicateurs de "
            "l'OMS n'ont aucune ligne pour un pays donné ; essayez un autre indicateur, une "
            "période plus large ou un autre lieu.",
        )
    with_value = [row for row in rows if row.has_value]
    labels = await _labels(rows, lang)
    dimensions, values_cut = _dimension_info(with_value, labels)

    cells = sorted({row.cell for row in with_value})
    kept_cells = set(_filter_cells(cells, labels, sex, breakdown, lang))
    chosen = [row for row in with_value if row.cell in kept_cells]
    # WHO's projections (2024, 2025 and 2030 beside observed 2022 and 2023 for
    # M_Est_tob_curr) would be "the most recent" years, and 2030 the latest figure. The
    # latest year is the latest observed one, and most_recent counts observed years unless
    # include_projections says otherwise. Projected years are named apart.
    latest_observed = max((row.year for row in chosen if _is_observed(row)), default=None)
    projected_years = sorted({row.year for row in chosen if not _is_observed(row)})
    if most_recent is not None:
        counted = chosen if include_projections else [row for row in chosen if _is_observed(row)]
        if chosen and not counted:
            raise _err(
                NotFound,
                lang,
                f"WHO publishes only projections for {code} ({name}) for {place.name} "
                f"({', '.join(str(y) for y in projected_years)}), no observation; pass "
                "include_projections=true to read them.",
                f"L'OMS ne publie que des projections pour {code} ({name}) pour {place.name} "
                f"({', '.join(str(y) for y in projected_years)}), aucune observation ; passez "
                "include_projections=true pour les lire.",
            )
        recent = set(sorted({row.year for row in counted})[-most_recent:])
        chosen = [row for row in counted if row.year in recent]
    if not chosen:
        raise _err(
            NotFound,
            lang,
            f"WHO lists {code} ({name}) for {place.name}, but with no value"
            f"{_period_text(start_year, end_year, lang)}.",
            f"L'OMS liste {code} ({name}) pour {place.name}, mais sans valeur"
            f"{_period_text(start_year, end_year, lang)}.",
        )
    observations = [_observation(row, labels) for row in chosen]
    observations.sort(key=lambda o: (o.year, o.sex or "", o.breakdown or "", o.data_source or ""))
    # Room under the server's budget for dimensions, notes and provenance.
    budget = max(5_000, response_max_bytes() - 25_000)
    # Newest rows first through the budget, so a long series keeps its latest years.
    kept = fit_to_budget(observations[::-1], max_bytes=budget)[::-1]
    limits = truncation_note_lang(
        lang,
        returned=len(kept),
        total=len(observations),
        unit="rows",
        unit_fr="lignes",
        order="latest",
        how_to_get_more="narrow with start_year/end_year, most_recent, sex or breakdown",
        how_to_get_more_fr="restreignez avec start_year/end_year, most_recent, sex ou breakdown",
    )

    notes: list[str] = []
    empty = len(rows) - len(with_value)
    if empty:
        notes.append(
            _say(
                lang,
                f"WHO lists {empty} more row(s) for this place with no value; they are left out.",
                f"L'OMS liste {empty} autre(s) ligne(s) sans valeur pour ce lieu ; elles sont "
                "omises.",
            )
        )
    if any(o.value is None for o in kept):
        notes.append(
            _say(
                lang,
                "Some rows have no numeric value: WHO publishes text for them (Yes, No, a dash, "
                "or a number held as text); read value_text.",
                "Certaines lignes n'ont pas de valeur numérique : l'OMS y publie du texte (Yes, "
                "No, un tiret ou un nombre conservé comme texte) ; lisez value_text.",
            )
        )
    shown_projected = ", ".join(str(y) for y in sorted({o.year for o in kept if o.projection}))
    if shown_projected:
        notes.append(
            _say(
                lang,
                f"The rows for {shown_projected} are projections (projection is true; see "
                "comment), not observations.",
                f"Les lignes de {shown_projected} sont des projections (projection est vrai ; "
                "voir comment), non des observations.",
            )
        )
    if most_recent is not None and not include_projections and projected_years:
        # Every projected row is left out here, also one in a year that has an observed row
        # too (two data sources), so every projected year is named.
        years_out = ", ".join(str(y) for y in projected_years)
        notes.append(
            _say(
                lang,
                f"WHO's projected rows for {years_out} were not counted by most_recent; "
                "latest_year is the latest observed year. Pass include_projections=true to "
                "count them.",
                f"Les lignes projetées de l'OMS pour {years_out} n'ont pas été comptées par "
                "most_recent ; latest_year est la dernière année observée. Passez "
                "include_projections=true pour les compter.",
            )
        )
    if values_cut:
        notes.append(
            _say(
                lang,
                f"Only the first {_MAX_VALUES_LISTED} values of a long dimension are listed; "
                "who_list_dimensions gives them all.",
                f"Seules les {_MAX_VALUES_LISTED} premières valeurs d'une longue dimension sont "
                "listées ; who_list_dimensions les donne toutes.",
            )
        )
    as_of = _newest(chosen)
    return IndicatorSeries(
        indicator_code=code,
        indicator_name=name,
        place=place.model_copy(
            update={"who_region": next((r.region for r in rows if r.region), None)}
        )
        if place.kind == "country"
        else place,
        observations=kept,
        returned_count=len(kept),
        latest_year=latest_observed,
        projected_years=projected_years,
        dimensions=dimensions,
        citation=_citation(name, code, as_of, lang),
        notes=notes,
        provenance=_provenance("IndicatorSeries", url, cached, as_of, lang, limits=limits),
    )


# --------------------------------------------------------------- compare_countries


async def _expand_places(countries: list[str] | None, lang: str) -> list[Place]:
    """Canada first, then each requested place once. Groups ("G7", "OECD", "PEERS") expand."""
    requested = list(countries) if countries else list(constants.DEFAULT_PEERS)
    places: dict[str, Place] = {constants.CANADA: _canada()}
    for item in requested:
        key = item.strip().upper().replace(" ", "_").replace("-", "_")
        for entry in constants.GROUP_ALIASES.get(key, (item,)):
            place = await _resolve_place(entry, lang)
            places.setdefault(place.code, place)
    if len(places) < 2:
        raise _err(
            InvalidInput,
            lang,
            "Name at least one place besides Canada, or leave countries out for the default "
            "peers (G7 plus Australia, Netherlands, New Zealand, Norway, Sweden, Switzerland).",
            "Nommez au moins un lieu en plus du Canada, ou omettez countries pour les pairs par "
            "défaut (G7 plus Australie, Pays-Bas, Nouvelle-Zélande, Norvège, Suède, Suisse).",
        )
    if len(places) > constants.MAX_PLACES:
        raise _err(
            InvalidInput,
            lang,
            f"At most {constants.MAX_PLACES} places can be compared at once; got {len(places)}.",
            f"Au plus {constants.MAX_PLACES} lieux peuvent être comparés à la fois ; reçu "
            f"{len(places)}.",
        )
    return list(places.values())


def _cell_key(cell: tuple[tuple[int, str, str], ...]) -> frozenset[tuple[str, str]]:
    return frozenset((kind, code) for _, kind, code in cell)


def _standin_key(
    cell: tuple[tuple[int, str, str], ...], sex: Sex | None
) -> frozenset[tuple[str, str]] | None:
    """The breakdown of an unsplit total, when the cell compared is the both-sexes one.

    A peer with no row split by sex (only a total) has no both-sexes row to compare, so its
    row with no sex split, same other breakdowns, stands in for it. None when the cell is
    for one sex, or has no sex at all.
    """
    both = (constants.SEX_DIMENSION, constants.SEX_CODES["both"])
    key = _cell_key(cell)
    return key - {both} if sex in (None, "both") and both in key else None


def _key_filter(key: frozenset[tuple[str, str]]) -> tuple[str, int]:
    """Server-side filter for the rows that hold every value of `key`, and its node count.

    Each value may sit in any of the three Dim slots: SEX is Dim1 in nearly every row and
    Dim2 in a few (checked live on 2026-11-29, 6 of 1,297 rows sampled), and a filter that
    fixes the slot loses such a place. That filter also keeps rows with further breakdowns;
    the caller keeps the rows whose values are exactly `key` (_Row.key). A key with no
    value is the rows with no breakdown at all. The node count is WHO's: a comparison is 3
    nodes, `and` and `or` one each (see constants.MAX_FILTER_NODES).
    """
    if not key:
        return "(" + " and ".join(f"Dim{i} eq null" for i in _SLOTS) + ")", 11
    clauses = [
        "(" + " or ".join(f"Dim{i} eq '{code}'" for i in _SLOTS) + ")" for _, code in sorted(key)
    ]
    return "(" + " and ".join(clauses) + ")", 11 * len(clauses) + len(clauses) - 1


def _peer_filter(
    codes: list[str],
    key: frozenset[tuple[str, str]],
    standin: frozenset[tuple[str, str]] | None,
    year: int | None,
) -> tuple[str, bool]:
    """The filter for the peers' rows, and whether the stand-in breakdown is in it.

    WHO refuses a filter of more than 100 nodes (HTTP 400, "node count limit of '100'";
    checked live 2026-11-29: six groups of three comparisons over 12 places passed, seven
    failed). The stand-in for an unsplit total goes first when the places, the breakdown
    and the year do not fit, which only a three-way breakdown over some thirty places does;
    the caller says so.
    """
    listed = ",".join(f"'{code}'" for code in codes)
    # The `in` (2 plus its items), the `and` after it and, with a year, `TimeDim eq N` and
    # its `and`.
    fixed = 2 + len(codes) + 1 + (4 if year is not None else 0)
    wanted, nodes = _key_filter(key)
    used = False
    if standin is not None:
        extra, extra_nodes = _key_filter(standin)
        if fixed + nodes + extra_nodes + 1 <= constants.MAX_FILTER_NODES:
            wanted, used = f"({wanted} or {extra})", True
    parts = [f"SpatialDim in ({listed})", wanted]
    if year is not None:
        parts.append(f"TimeDim eq {year}")
    return " and ".join(parts), used


def _latest_per_key(
    rows: list[_Row], exact: frozenset[tuple[str, str]] | None = None
) -> tuple[dict[tuple[str, int], _Row], int]:
    """One row per place and year, and the count of years where WHO's sources disagreed.

    Of several rows for one place and year the preferred is, in order: one with the
    breakdown `exact` (not a stand-in for it), an observation rather than a projection (a
    projection updated later must not replace what was observed), then the row WHO updated
    last. Only rows equally preferred count as sources that disagree.
    """
    groups: dict[tuple[str, int], list[_Row]] = {}
    for row in rows:
        groups.setdefault((row.place, row.year), []).append(row)
    oldest = datetime.min.replace(tzinfo=UTC)

    def standing(row: _Row) -> tuple[bool, bool]:
        return exact is None or row.key == exact, _is_observed(row)

    best: dict[tuple[str, int], _Row] = {}
    disagree = 0
    for key, group in groups.items():
        top = max(standing(row) for row in group)
        peers = [row for row in group if standing(row) == top]
        best[key] = max(peers, key=lambda row: row.updated or oldest)
        if len({row.value for row in peers}) > 1:
            disagree += 1
    return best, disagree


def _place_value(place: Place, row: _Row | None, rank: int | None, note: str | None) -> PlaceValue:
    return PlaceValue(
        rank=rank,
        place=place,
        year=row.year if row else None,
        period=row.period if row else None,
        value=row.value if row else None,
        value_text=row.text if row else None,
        low=row.low if row else None,
        high=row.high if row else None,
        comment=row.comment if row else None,
        projection=row is not None and not _is_observed(row),
        note=note,
    )


def _unranked(
    place: Place,
    reference: int,
    usable: dict[int, _Row],
    numeric: dict[int, _Row],
    texts: dict[int, _Row],
    year_only: bool,
    lang: str,
) -> PlaceValue:
    """Why a place has no rank, with the row that explains it.

    `usable` are the numbers the ranking could have used (observations, unless a year was
    asked for), `numeric` every row WHO gives a number for, `texts` the rows that are text
    only ("Yes", "No data"); a number beyond `usable` is a projection. With `year_only`
    the places were read for the reference year alone, so nothing is known of other years.
    """
    projected = {y: row for y, row in numeric.items() if y not in usable}
    if reference in projected:
        return _place_value(
            place,
            projected[reference],
            None,
            _say(
                lang,
                f"Its {reference} value is a WHO projection, not an observation; pass year to "
                "rank projections.",
                f"Sa valeur de {reference} est une projection de l'OMS, non une observation ; "
                "passez year pour classer des projections.",
            ),
        )
    if reference in texts:
        row = texts[reference]
        return _place_value(
            place,
            row,
            None,
            _say(
                lang,
                f"WHO publishes only text for {reference} ({row.text}), not a number.",
                f"L'OMS ne publie que du texte pour {reference} ({row.text}), non un nombre.",
            ),
        )
    if usable:
        latest = max(usable)
        return _place_value(
            place,
            usable[latest],
            None,
            _say(
                lang,
                f"No value for {reference}; its latest is {latest}.",
                f"Aucune valeur pour {reference} ; la plus récente est {latest}.",
            ),
        )
    if projected:
        latest = max(projected)
        return _place_value(
            place,
            projected[latest],
            None,
            _say(
                lang,
                f"WHO has only projections for this place (latest {latest}), no observation.",
                f"L'OMS n'a que des projections pour ce lieu (la plus récente : {latest}), "
                "aucune observation.",
            ),
        )
    if texts:
        row = texts[max(texts)]
        return _place_value(
            place,
            row,
            None,
            _say(
                lang,
                f"WHO publishes only text values for this breakdown ({row.text}, {row.year}), "
                "not a number.",
                f"L'OMS ne publie que des valeurs textuelles pour cette ventilation "
                f"({row.text}, {row.year}), non un nombre.",
            ),
        )
    if year_only:
        return _place_value(
            place,
            None,
            None,
            _say(
                lang,
                f"WHO has no value for {reference} for this breakdown.",
                f"L'OMS n'a aucune valeur pour {reference} pour cette ventilation.",
            ),
        )
    return _place_value(
        place,
        None,
        None,
        _say(
            lang,
            "WHO has no value for this breakdown.",
            "L'OMS n'a aucune valeur pour cette ventilation.",
        ),
    )


async def compare_countries(
    indicator: str,
    countries: list[str] | None = None,
    year: int | None = None,
    sex: Sex | None = None,
    breakdown: dict[str, str] | None = None,
    order: Order = "desc",
    lang: str = "en",
) -> CountryComparison:
    lang = _lang(lang)
    if year is not None and not 1900 <= year <= 2100:
        raise _err(
            InvalidInput,
            lang,
            f"year must be a four-digit year, got {year}.",
            f"year doit être une année à quatre chiffres, reçu {year}.",
        )
    if order not in ("desc", "asc"):
        raise _err(
            InvalidInput,
            lang,
            f"order must be 'desc' or 'asc', got {order!r}.",
            f"order doit valoir 'desc' ou 'asc', reçu {order!r}.",
        )
    code, name = await _indicator(indicator, lang)
    places = await _expand_places(countries, lang)

    home_rows, home_url, home_cached = await _rows(
        code, f"SpatialDim eq '{constants.CANADA}'", lang, _NARROW_PEERS
    )
    if not any(row.has_value for row in home_rows):
        raise _err(
            NotFound,
            lang,
            f"WHO has no value for {code} ({name}) for Canada, so there is nothing to put the "
            "other places beside. Try another indicator; who_get_indicator reads any other "
            "country.",
            f"L'OMS n'a aucune valeur pour {code} ({name}) pour le Canada ; il n'y a donc rien "
            "à comparer. Essayez un autre indicateur ; who_get_indicator lit n'importe quel "
            "autre pays.",
        )
    labels = await _labels(home_rows, lang)
    cell, set_aside = _choose_cell(home_rows, labels, sex, breakdown, lang)
    cell_key = _cell_key(cell)
    # A peer with only an unsplit total (no row by sex) has no both-sexes row; its total
    # stands in, for the peers only (Canada's cell was chosen from Canada's own rows).
    standin = _standin_key(cell, sex)

    others = [place for place in places if place.code != constants.CANADA]
    # With a year asked for, only that year is read: forty places over every year can pass
    # the row cap that one year does not.
    peer_filter, standin_sent = _peer_filter(
        [place.code for place in others], cell_key, standin, year
    )
    peer_rows, peer_url, peer_cached = await _rows(code, peer_filter, lang, _NARROW_PEERS)
    standin_dropped = standin is not None and not standin_sent
    if not standin_sent:
        standin = None
    wanted = {place.code for place in places}
    pool = [
        row
        for row in [*home_rows, *peer_rows]
        if row.place in wanted
        and row.has_value
        and (
            row.key == cell_key
            or (standin is not None and row.place != constants.CANADA and row.key == standin)
        )
    ]
    pool_labels = await _labels(pool, lang)
    by_key, disagreements = _latest_per_key(pool, cell_key)

    countries_list = [place for place in places if place.kind == "country"]
    aggregates = [place for place in places if place.kind != "country"]

    def rows_of(place: Place, *, numeric: bool) -> dict[int, _Row]:
        return {
            y: row
            for (code_, y), row in by_key.items()
            if code_ == place.code and (row.value is not None) == numeric
        }

    numbers = {place.code: rows_of(place, numeric=True) for place in places}
    texts = {place.code: rows_of(place, numeric=False) for place in places}
    canada_numbers = numbers[constants.CANADA]
    if not canada_numbers:
        raise _err(
            NotFound,
            lang,
            f"WHO publishes only text, not a number, for {code} ({name}) for Canada, so it "
            "cannot be ranked. who_get_indicator shows the published text.",
            f"L'OMS ne publie que du texte, non un nombre, pour {code} ({name}) pour le Canada ; "
            "le classement est impossible. who_get_indicator montre le texte publié.",
        )
    # Without a year, only observations are ranked: a projected value beside observed ones
    # is not comparable (France, Japan and the United Kingdom carried 2023 projections for
    # M_Est_tob_curr while Canada's 2023 was observed). A year asked for is ranked as it
    # stands, projections flagged. When every value Canada has is a projection, nothing
    # observed can be used, and the projections all are.
    observed_only = year is None and any(_is_observed(row) for row in canada_numbers.values())
    series = {
        code_: {y: row for y, row in years.items() if not observed_only or _is_observed(row)}
        for code_, years in numbers.items()
    }
    canada_years = series[constants.CANADA]
    reporting = [place for place in countries_list if series[place.code]]
    notes: list[str] = []
    if year is not None:
        if year not in canada_years:
            near = sorted(canada_years, key=lambda y: (abs(y - year), y))[:8]
            raise _err(
                NotFound,
                lang,
                f"WHO has no value for {code} ({name}) for Canada in {year}. Years available: "
                f"{', '.join(str(y) for y in sorted(near))}.",
                f"L'OMS n'a aucune valeur pour {code} ({name}) pour le Canada en {year}. Années "
                f"disponibles : {', '.join(str(y) for y in sorted(near))}.",
            )
        reference = year
    else:
        threshold = math.ceil(0.8 * len(reporting))

        def coverage(y: int) -> int:
            return sum(1 for place in reporting if y in series[place.code])

        enough = [y for y in canada_years if coverage(y) >= threshold]
        reference = max(enough) if enough else max(canada_years, key=lambda y: (coverage(y), y))
        newest = max(canada_years)
        projected = sorted(y for y in canada_numbers if y not in canada_years)
        if projected:
            years_text = ", ".join(str(y) for y in projected)
            notes.append(
                _say(
                    lang,
                    f"Canada's values for {years_text} are WHO projections, not observations, "
                    "so they were not used; pass year to rank one of them.",
                    f"Les valeurs du Canada pour {years_text} sont des projections de l'OMS, non "
                    "des observations, et n'ont donc pas été utilisées ; passez year pour en "
                    "classer une.",
                )
            )
        value_en, value_fr = (
            ("an observed value", "une valeur observée")
            if observed_only
            else ("a value", "une valeur")
        )
        held, of = coverage(reference), len(reporting)
        later_en = f" Canada's own latest year is {newest}." if newest != reference else ""
        later_fr = f" La dernière année du Canada est {newest}." if newest != reference else ""
        if enough:
            notes.append(
                _say(
                    lang,
                    f"Reference year {reference}: the latest year in which Canada and at least "
                    f"80% of the countries that report this indicator have {value_en} "
                    f"({held} of {of})." + later_en,
                    f"Année de référence {reference} : la dernière année où le Canada et au moins "
                    f"80 % des pays qui déclarent cet indicateur ont {value_fr} ({held} sur "
                    f"{of})." + later_fr,
                )
            )
        else:
            # No year clears the bar, so the one with the most values stands in; the note
            # must not claim that it cleared it.
            notes.append(
                _say(
                    lang,
                    f"No year reaches 80% of the {of} countries that report this indicator; "
                    f"{reference} has the most values ({held} of {of}), so it is the "
                    "reference year." + later_en,
                    f"Aucune année n'atteint 80 % des {of} pays qui déclarent cet indicateur ; "
                    f"{reference} compte le plus de valeurs ({held} sur {of}) et sert donc "
                    "d'année de référence." + later_fr,
                )
            )
        age = _this_year() - reference
        if age > constants.OLD_REFERENCE_YEARS and reference == newest:
            # Canada's own series ends here: the cause is not other countries reporting late.
            notes.append(
                _say(
                    lang,
                    f"The reference year {reference} is Canada's own latest year, {age} years "
                    f"before {_this_year()}: WHO has no more recent value for Canada, so these "
                    "figures are dated.",
                    f"L'année de référence {reference} est la dernière année du Canada, "
                    f"{age} ans avant {_this_year()} : l'OMS n'a pas de valeur plus récente "
                    "pour le Canada ; ces chiffres sont donc datés.",
                )
            )
        elif age > constants.OLD_REFERENCE_YEARS:
            notes.append(
                _say(
                    lang,
                    f"The reference year {reference} is {age} years before {_this_year()}: WHO "
                    "has no more recent year in which enough of these countries report, so "
                    "these figures are dated.",
                    f"L'année de référence {reference} précède {_this_year()} de {age} ans : "
                    "l'OMS n'a pas d'année plus récente où assez de ces pays déclarent ; ces "
                    "chiffres sont donc datés.",
                )
            )
    if standin_dropped:
        notes.append(
            _say(
                lang,
                "Too many places for this indicator's breakdowns for WHO's filter limit to "
                "also read unsplit totals: a place with only a total has no value here.",
                "Trop de lieux pour les ventilations de cet indicateur pour que la limite de "
                "filtre de l'OMS permette de lire aussi les totaux non ventilés : un lieu qui "
                "n'a qu'un total n'a aucune valeur ici.",
            )
        )
    if set_aside:
        notes.append(
            _say(
                lang,
                "Some rows have no sex split beside rows split by sex; the rows for both "
                "sexes were compared.",
                "Certaines lignes n'ont aucune ventilation par sexe, à côté de lignes "
                "ventilées par sexe ; les lignes pour les deux sexes ont été comparées.",
            )
        )

    at_year = {
        place.code: series[place.code][reference]
        for place in countries_list
        if reference in series[place.code]
    }
    descending = order == "desc"

    def ahead(value: float, other: float) -> bool:
        return value > other if descending else value < other

    ranking = sorted(
        (place for place in countries_list if place.code in at_year),
        key=lambda place: (
            (-1 if descending else 1) * (at_year[place.code].value or 0.0),
            place.name,
        ),
    )
    ranked: list[PlaceValue] = []
    for place in ranking:
        row = at_year[place.code]
        beaten = sum(1 for other in at_year.values() if ahead(other.value or 0.0, row.value or 0.0))
        ranked.append(_place_value(place, row, 1 + beaten, None))

    def unranked(place: Place) -> PlaceValue:
        # Peers are read for the asked year alone, so their other years are not known;
        # Canada's rows (all years) are what the year is checked against.
        return _unranked(
            place,
            reference,
            series[place.code],
            numbers[place.code],
            texts[place.code],
            year is not None and place.code != constants.CANADA,
            lang,
        )

    not_ranked = [unranked(place) for place in countries_list if place.code not in at_year]
    reference_values = [
        _place_value(place, series[place.code][reference], None, None)
        if reference in series[place.code]
        else unranked(place)
        for place in aggregates
    ]
    canada_rank = next((v.rank for v in ranked if v.place.code == constants.CANADA), None)

    first_en, first_fr = (
        ("highest", "la plus élevée") if descending else ("lowest", "la plus basse")
    )
    flip, flip_en, flip_fr = (
        ("asc", "lowest", "la plus basse") if descending else ("desc", "highest", "la plus élevée")
    )
    notes.append(
        _say(
            lang,
            f"Rank 1 is the {first_en} value (order='{order}'), not necessarily the best "
            f"outcome. Pass order='{flip}' to rank the {flip_en} first. Ties share a rank.",
            f"Le rang 1 est la valeur {first_fr} (order='{order}'), pas nécessairement le "
            f"meilleur résultat. Passez order='{flip}' pour classer d'abord la valeur "
            f"{flip_fr}. Les égalités partagent un rang.",
        )
    )
    if any(v.value_text and "[" in v.value_text for v in ranked):
        notes.append(
            _say(
                lang,
                "Values are WHO estimates with bounds (low, high): countries whose bounds "
                "overlap are not clearly different.",
                "Les valeurs sont des estimations de l'OMS avec bornes (low, high) : les pays "
                "dont les bornes se chevauchent ne diffèrent pas nettement.",
            )
        )
    standins = [
        v.place.name
        for v in [*ranked, *reference_values, *not_ranked]
        if v.year is not None and by_key[(v.place.code, v.year)].key != cell_key
    ]
    if standins:
        names = _listed(standins)
        notes.append(
            _say(
                lang,
                f"No row for both sexes for {names}: the row WHO gives with no sex split "
                "stands in for it.",
                f"Aucune ligne pour les deux sexes pour {names} : la ligne que l'OMS donne sans "
                "ventilation par sexe en tient lieu.",
            )
        )
    projected_names = [v.place.name for v in [*ranked, *reference_values] if v.projection]
    if projected_names and all(v.projection for v in ranked):
        notes.append(
            _say(
                lang,
                f"Every value for {reference} is a WHO projection, not an observation "
                "(projection is true).",
                f"Toutes les valeurs de {reference} sont des projections de l'OMS, non des "
                "observations (projection est vrai).",
            )
        )
    elif projected_names:
        names = _listed(projected_names)
        notes.append(
            _say(
                lang,
                f"WHO projections, not observations (projection is true), are ranked beside "
                f"observed values for {reference}: {names}.",
                f"Des projections de l'OMS, non des observations (projection est vrai), sont "
                f"classées à côté de valeurs observées pour {reference} : {names}.",
            )
        )
    if disagreements:
        notes.append(
            _say(
                lang,
                f"For {disagreements} country-year(s), two WHO data sources gave different "
                "values; the row WHO updated last is used.",
                f"Pour {disagreements} couple(s) pays-année, deux sources de données de l'OMS "
                "donnaient des valeurs différentes ; la ligne mise à jour en dernier est utilisée.",
            )
        )
    as_of = _newest(pool)
    return CountryComparison(
        indicator_code=code,
        indicator_name=name,
        reference_year=reference,
        breakdown=_cell_text(cell, pool_labels),
        order=order,
        ranked=ranked,
        reference_values=reference_values,
        not_ranked=not_ranked,
        canada_rank=canada_rank,
        ranked_countries=len(ranked),
        citation=_citation(name, code, as_of, lang),
        notes=notes,
        provenance=_provenance(
            "CountryComparison",
            peer_url,
            home_cached and peer_cached,
            as_of,
            lang,
            extra_coverage=_say(
                lang,
                f"Canada's rows come from {home_url}.",
                f"Les lignes du Canada viennent de {home_url}.",
            ),
        ),
    )


# ---------------------------------------------------------------- list_dimensions


async def list_dimensions(
    indicator: str | None = None,
    dimension: str | None = None,
    query: str | None = None,
    limit: int = 50,
    lang: str = "en",
) -> DimensionList:
    lang = _lang(lang)
    if not 1 <= limit <= constants.MAX_LISTED_DIMENSION_VALUES:
        raise _err(
            InvalidInput,
            lang,
            f"limit must be between 1 and {constants.MAX_LISTED_DIMENSION_VALUES}.",
            f"limit doit être compris entre 1 et {constants.MAX_LISTED_DIMENSION_VALUES}.",
        )
    words = tokenize(query) if query else []
    types, types_cached = await _dimension_types(lang)
    notes: list[str] = []

    if dimension is not None:
        key = normalise(dimension)
        by_code = {code.casefold(): code for code in types}
        resolved = by_code.get(dimension.strip().casefold())
        if resolved is None:
            exact = [c for c, title in types.items() if normalise(title) == key]
            close = [
                c
                for c, title in types.items()
                if key and set(key.split()) <= set(normalise(title).split())
            ]
            resolved = exact[0] if len(exact) == 1 else (close[0] if len(close) == 1 else None)
        if resolved is None:
            raise _err(
                InvalidInput,
                lang,
                f"{dimension!r} is not a WHO dimension. Call who_list_dimensions with no "
                "dimension (and a query) to list them.",
                f"{dimension!r} n'est pas une dimension de l'OMS. Appelez who_list_dimensions "
                "sans dimension (avec query) pour les lister.",
            )
        # WHO's contains(tolower(Title), 'x') compares accents exactly: 'turkiye' finds
        # nothing in "Türkiye" (checked live 2026-11-29), and 'turk' would list Turkmenistan
        # without it. So a query is matched here, on labels with accents and punctuation
        # folded like the query's words, over the whole dimension (read once, cached). With
        # no query, WHO pages the answer ($top), so a long dimension is never read whole.
        value_words = normalise(query).split() if query else []
        if value_words:
            url = _url(f"DIMENSION/{resolved}/DimensionValues", **{"$orderby": "Code"})

            async def fetch_all() -> list[DimensionValue]:
                rows = _values(await _get(url, lang), f"WHO dimension {resolved}", lang)
                return _value_models(rows)

            everything, cached = await cached_fetch(
                f"who:dimvalues-all:{url}", constants.CACHE_TTL_DIMENSIONS_SECONDS, fetch_all
            )
            matched = [
                value for value in everything if _value_matches(value, resolved, value_words)
            ]
            found, total = matched[:limit], len(matched)
        else:
            url = _url(
                f"DIMENSION/{resolved}/DimensionValues",
                **{"$count": "true", "$top": str(limit), "$orderby": "Code"},
            )

            async def fetch() -> tuple[list[DimensionValue], int]:
                payload = await _get(url, lang)
                rows = _values(payload, f"WHO dimension {resolved}", lang)
                count = payload.get("@odata.count") if isinstance(payload, dict) else None
                if isinstance(count, bool) or not isinstance(count, int):
                    count = len(rows)
                return _value_models(rows), count

            (found, total), cached = await cached_fetch(
                f"who:dimlist:{url}", constants.CACHE_TTL_DIMENSIONS_SECONDS, fetch
            )
        if not found:
            raise _err(
                NotFound,
                lang,
                f"No value of dimension {resolved} ({types[resolved]}) matches {query!r}.",
                f"Aucune valeur de la dimension {resolved} ({types[resolved]}) ne correspond "
                f"à {query!r}.",
            )
        notes.append(
            _say(
                lang,
                "Pass a value's code (or its label) in breakdown to who_get_indicator or "
                "who_compare_countries, keyed by this dimension's code.",
                "Passez le code (ou le libellé) d'une valeur dans breakdown à who_get_indicator "
                "ou who_compare_countries, avec le code de cette dimension comme clé.",
            )
        )
        return DimensionList(
            dimension=resolved,
            dimensions=[Dimension(code=resolved, name=types[resolved])],
            values=found,
            total=total,
            notes=notes,
            provenance=_provenance(
                "DimensionList",
                url,
                # The answer also rests on the dimension list that named the dimension.
                cached and types_cached,
                None,
                lang,
                limits=truncation_note_lang(
                    lang,
                    returned=len(found),
                    total=total,
                    unit="values",
                    unit_fr="valeurs",
                    how_to_get_more="add words to query",
                    how_to_get_more_fr="ajoutez des mots à query",
                ),
            ),
        )

    if indicator is not None:
        code, name = await _indicator(indicator, lang)
        url = _url("IndicatorDimension", **{"$filter": f"IndicatorCode eq '{code}'"})

        async def fetch_for() -> list[Dimension]:
            rows = _values(await _get(url, lang), f"WHO indicator {code}", lang)
            return [
                Dimension(code=kind, name=_clean(row.get("DimensionName")) or kind)
                for row in rows
                if (kind := _clean(row.get("Dimension")))
                and kind not in constants.LOCATION_DIMENSIONS
            ]

        listed_for, cached = await cached_fetch(
            f"who:indimensions:{url}", constants.CACHE_TTL_DIMENSIONS_SECONDS, fetch_for
        )
        listed_for = sorted(listed_for, key=lambda d: d.code)
        notes.append(
            _say(
                lang,
                f"{code} ({name}): "
                + (
                    "breakdowns listed; place and year are always available."
                    if listed_for
                    else "no breakdown beyond place and year."
                )
                + " who_get_indicator shows the values that occur for a place.",
                f"{code} ({name}) : "
                + (
                    "ventilations listées ; le lieu et l'année sont toujours disponibles."
                    if listed_for
                    else "aucune ventilation au-delà du lieu et de l'année."
                )
                + " who_get_indicator montre les valeurs présentes pour un lieu.",
            )
        )
        return DimensionList(
            indicator=code,
            dimensions=listed_for,
            total=len(listed_for),
            notes=notes,
            provenance=_provenance("DimensionList", url, cached, None, lang),
        )

    matches = [
        Dimension(code=code, name=title)
        for code, title in sorted(types.items())
        if all(
            word in tokenize(code.replace("_", " ")) or word in tokenize(title) for word in words
        )
    ]
    shown = matches[:limit]
    if not shown:
        raise _err(
            NotFound,
            lang,
            f"No WHO dimension matches {query!r}.",
            f"Aucune dimension de l'OMS ne correspond à {query!r}.",
        )
    return DimensionList(
        dimensions=shown,
        total=len(matches),
        notes=[
            _say(
                lang,
                "Pass a dimension's code as `dimension` to list its values.",
                "Passez le code d'une dimension comme `dimension` pour lister ses valeurs.",
            )
        ],
        provenance=_provenance(
            "DimensionList",
            _url("DIMENSION"),
            types_cached,
            None,
            lang,
            limits=truncation_note_lang(
                lang,
                returned=len(shown),
                total=len(matches),
                unit="dimensions",
                unit_fr="dimensions",
                how_to_get_more="add words to query or raise limit",
                how_to_get_more_fr="ajoutez des mots à query ou augmentez limit",
            ),
        ),
    )


__all__ = [
    "PlaceKind",
    "compare_countries",
    "get_indicator",
    "list_dimensions",
    "normalise",
    "search_indicators",
]
