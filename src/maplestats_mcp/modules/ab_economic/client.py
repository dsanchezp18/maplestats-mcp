"""HTTP client for the Alberta Economic Dashboard data API.

See constants.py for the routes and quirks confirmed live. Table names
are checked against the live table list before use, so a caller-supplied
name can never reach a URL path unvalidated.
"""

from __future__ import annotations

import asyncio
import heapq
import re
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, NoReturn
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from maplestats_mcp.modules.ab_economic import constants
from maplestats_mcp.modules.ab_economic.schemas import (
    ColumnInfo,
    Indicator,
    IndicatorList,
    IndicatorSeries,
    PublishedSeries,
    TableData,
    TableFields,
    TableInfo,
    TableList,
)
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance, raise_localized
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.http import NotJsonResponse, api_get, api_get_array, get_raw
from maplestats_mcp.shared.i18n import pick
from maplestats_mcp.shared.limits import fit_to_budget, join_limits, truncation_note
from maplestats_mcp.shared.newer_data import newer_data_note, today
from maplestats_mcp.shared.rate_limiter import get_limiter

_LIMITER = get_limiter(
    constants.RATE_LIMIT_SOURCE,
    rate=constants.RATE_LIMIT_PER_SECOND,
    capacity=constants.RATE_LIMIT_CAPACITY,
)
# A scan holds a key for every row it reads, so only a few run at once; the rest wait.
_SCAN_SLOTS = asyncio.Semaphore(constants.SCAN_SLOTS)
# A StatCan product id at the end of a table name, before an optional "_SQL" or
# "_stage" suffix: JobVacanciesQuaterly_14100398_SQL is table 14-10-0398 (live
# 2026-11-15). Seven-digit endings (MultipleJobHolders_1410004) are truncated upstream
# and could be either of two tables, so they are not read as one.
_PID = re.compile(r"_(\d{8}|\d{10})(?:_(?:SQL|stage))?$", re.IGNORECASE)
# The dashboard's own working tables, not published series (issue #265, list read
# 2026-11-15): its index and lookup tables, "_stage" copies that stopped updating
# and Defence_* project lists. "_SQL" names are left alone: some are the live copy
# of a StatCan table (JobVacanciesQuaterly_14100398_SQL).
_INTERNAL_NAMES = frozenset({"tableindex", "categories", "dimindicatorard", "heatmaptempdata"})
# A newest row older than this many days is reported: REACM_EdmRent ended on
# 2021-01-01 and nothing said so (live 2026-11-15, issue #262). Three years leaves
# room for annual series published with a long lag.
_STALE_AFTER_DAYS = 3 * 365
# Column names can hold spaces: 21 of the 147 published series filter on
# columns such as "NAICS Description" (live 2026-10-03), which the API
# accepts URL-encoded.
_COLUMN = re.compile(r"^[A-Za-z_][A-Za-z0-9_ ]*$")


def _internal(table: str) -> bool:
    lower = table.lower()
    return lower in _INTERNAL_NAMES or lower.startswith("defence_") or lower.endswith("_stage")


def _raise_if_stopped(response: httpx.Response, context: str, lang: str) -> None:
    """Report a site switched off in Azure as an outage.

    Azure answers for a stopped web app with HTTP 403 and its own page, "Error 403 - This
    web app is stopped." (both Alberta hosts, live 2026-12-22): nothing about the request
    was refused. Any other 403 stays an UpstreamError.
    """
    if response.status_code == 403 and "web app is stopped" in response.text.lower():
        raise_localized(
            UpstreamUnavailable,
            f"{context}: the Government of Alberta's site is switched off (HTTP 403, "
            '"This web app is stopped").',
            f"{context} : le site du gouvernement de l'Alberta est arrêté (HTTP 403, "
            "« This web app is stopped »).",
            lang,
        )


def _raise_for(exc: httpx.HTTPStatusError, context: str, lang: str = "en") -> NoReturn:
    _raise_if_stopped(exc.response, context, lang)
    status = exc.response.status_code
    detail = exc.response.text[:200].strip()
    if status == 404:
        raise_localized(NotFound, f"{context}: not found.", f"{context} : introuvable.", lang)
    if status == 400:
        raise_localized(
            InvalidInput,
            f"{context}: {detail or 'rejected the request'}.",
            f"{context} : {detail or 'requête refusée'}.",
            lang,
        )
    # A 429 or 5xx left after the shared retries is an outage, not an answer about the
    # request: the caller can try again.
    if status == 429 or status >= 500:
        raise_localized(
            UpstreamUnavailable,
            f"{context} returned HTTP {status}: {detail} Try again shortly.",
            f"{context} a répondu par une erreur HTTP {status} : {detail} Réessayez sous peu.",
            lang,
        )
    raise_localized(
        UpstreamError,
        f"{context} returned HTTP {status}: {detail}",
        f"{context} a répondu par une erreur HTTP {status} : {detail}",
        lang,
    )


def _unexpected(path: str, body: Any, expected: tuple[str, str], lang: str) -> NoReturn:
    """A 200 whose JSON is not the shape the route returns (an error object, an empty list).

    Raised inside each cached fetch, because cached_fetch stores whatever the fetch
    returns: the object would be served for the whole TTL (24 h for the catalogues) and
    then crash with an untyped AttributeError where it is read.
    """
    shown = repr(body)[:150]
    raise_localized(
        UpstreamError,
        f"ab_economic:{path} returned {shown}, expected {expected[0]}.",
        f"ab_economic:{path} a renvoyé {shown} au lieu de {expected[1]}.",
        lang,
    )


async def _get(path: str, params: dict[str, Any] | None = None, lang: str = "en") -> Any:
    await _LIMITER.acquire()
    context = f"ab_economic:{path.split('?')[0]}"
    try:
        return await api_get(f"{constants.BASE_URL}/{path}", params=params, timeout=60.0)
    except httpx.HTTPStatusError as exc:
        _raise_for(exc, context, lang)
    except httpx.HTTPError:
        raise_localized(
            UpstreamUnavailable,
            f"{context} did not respond in time. Try again shortly.",
            f"{context} n'a pas répondu à temps. Réessayez sous peu.",
            lang,
        )


async def _table_names(lang: str = "en") -> tuple[list[str], bool]:
    async def fetch() -> list[dict[str, Any]]:
        raw = await _get("api/chart-editor/data-tables", lang=lang)
        # The live list has 260 tables, so an empty one is a degraded answer as well.
        if not isinstance(raw, list) or not raw or not all(isinstance(t, dict) for t in raw):
            _unexpected(
                "api/chart-editor/data-tables",
                raw,
                ("a non-empty list of tables", "une liste non vide de tableaux"),
                lang,
            )
        return raw

    raw, cached = await cached_fetch(
        "ab-economic:tables", constants.CACHE_TTL_CATALOGUE_SECONDS, fetch
    )
    return [t["tableName"] for t in raw if t.get("tableName")], cached


async def _resolve_table(table: str, lang: str = "en") -> str:
    names, _ = await _table_names(lang)
    by_lower = {n.lower(): n for n in names}
    match = by_lower.get(table.strip().lower())
    if match is None:
        raise_localized(
            NotFound,
            f"No Alberta Economic Dashboard table {table!r}. Use ab_economic_list_tables.",
            f"aucun tableau {table!r} dans le tableau de bord économique de l'Alberta "
            "(Alberta Economic Dashboard). Utilisez ab_economic_list_tables.",
            lang,
        )
    return match


def _pid(table: str) -> str | None:
    found = _PID.search(table)
    return found.group(1) if found else None


async def list_tables(query: str | None = None, lang: str = "en") -> TableList:
    names, cached = await _table_names(lang)
    needle = (query or "").strip().lower()
    matches = [n for n in names if not needle or needle in n.lower() or needle == _pid(n)]
    # Published tables first, the dashboard's working tables after them.
    matches.sort(key=_internal)
    return TableList(
        tables=[TableInfo(table=n, statcan_pid=_pid(n), internal=_internal(n)) for n in matches],
        total_count=len(matches),
        query=query,
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=f"{constants.BASE_URL}/api/chart-editor/data-tables",
            cached=cached,
            schema_name="ab_economic.TableList",
            freshness=pick(
                lang,
                "table list cached 24h",
                "liste des tableaux conservée en cache 24 h",
            ),
            coverage=pick(
                lang,
                "",
                "Noms de tableaux, de colonnes et d'indicateurs tels que publiés par le tableau de bord, en anglais seulement.",
            )
            or None,
            lang=lang,
        ),
    )


async def get_table_fields(table: str, lang: str = "en") -> TableFields:
    name = await _resolve_table(table, lang)

    async def fetch_fields() -> list[dict[str, Any]]:
        fields = await _get(f"api/chart-editor/field-info/{name}", lang=lang)
        if not isinstance(fields, list) or not all(
            isinstance(col, dict) and "columnName" in col for col in fields
        ):
            _unexpected(
                f"api/chart-editor/field-info/{name}",
                fields,
                ("a list of columns", "une liste de colonnes"),
                lang,
            )
        return fields

    async def fetch_info() -> Any:
        return await _get(f"api/chart-editor/indicator-info/{name}", lang=lang)

    fields, cached = await cached_fetch(
        f"ab-economic:fields:{name}", constants.CACHE_TTL_FIELDS_SECONDS, fetch_fields
    )
    info, _ = await cached_fetch(
        f"ab-economic:info:{name}", constants.CACHE_TTL_CATALOGUE_SECONDS, fetch_info
    )
    columns = []
    for col in fields:
        values = [str(v) for v in col.get("values") or []]
        columns.append(
            ColumnInfo(
                name=col["columnName"],
                data_type=col.get("dataType") or "unknown",
                distinct_count=len(values),
                values=values[: constants.FIELD_VALUES_MAX],
                values_truncated=len(values) > constants.FIELD_VALUES_MAX,
            )
        )
    info = info if isinstance(info, dict) else {}
    return TableFields(
        table=name,
        # Upstream misspells this key.
        indicator_name=info.get("indicaorName") or info.get("indicatorName"),
        period=info.get("period"),
        columns=columns,
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=f"{constants.BASE_URL}/api/chart-editor/field-info/{name}",
            cached=cached,
            schema_name="ab_economic.TableFields",
            coverage=pick(
                lang,
                "",
                "Noms de tableaux, de colonnes et d'indicateurs tels que publiés par le tableau de bord, en anglais seulement.",
            )
            or None,
            lang=lang,
        ),
    )


def _parse_date(
    value: str | None, name: str, lang: str = "en", *, last: bool = False
) -> date | None:
    if value is None:
        return None
    try:
        if re.fullmatch(r"\d{4}", value):
            return date(int(value), 12, 31) if last else date(int(value), 1, 1)
        if re.fullmatch(r"\d{4}-\d{2}", value):
            year, month = map(int, value.split("-"))
            return date(year, month, monthrange(year, month)[1] if last else 1)
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise_localized(
            InvalidInput,
            f"{name} must be a year, month or date (YYYY, YYYY-MM or YYYY-MM-DD), got {value!r}.",
            f"{name} doit être une année, un mois ou une date (AAAA, AAAA-MM ou AAAA-MM-JJ) (reçu {value!r}).",
            lang,
        )


def _duplicate_note(repeated: int, conflicting: int, lang: str) -> str | None:
    """Say when rows that share every column but Value repeat, or disagree.

    Live 2026-11-15 (issue #262): REACM_EdmRent and REACM_CgyRent hold two "Overall
    Class A Net Rent (PSF)" rows a year, one near $20 and one near 23 to 69 million,
    and JobVacanciesQuaterly_14100398_SQL repeats rows exactly. Nothing is dropped:
    which row is right is the publisher's to say.
    """
    if not (repeated or conflicting):
        return None
    if conflicting:
        return pick(
            lang,
            f"{conflicting} date and series combinations have more than one row with "
            "different values (every other column the same), so the published table mixes "
            "values that cannot all be right, possibly different units under one label. "
            "Check them against the dashboard page before using them.",
            f"{conflicting} combinaisons de date et de série ont plusieurs lignes aux "
            "valeurs différentes (toutes les autres colonnes identiques) : le tableau publié "
            "mêle des valeurs qui ne peuvent pas toutes être justes, peut-être des unités "
            "différentes sous un même libellé. Vérifiez-les sur la page du tableau de bord "
            "avant de les utiliser.",
        )
    return pick(
        lang,
        f"{repeated} date and series combinations are published twice or more with the "
        "same value; count each once when adding up.",
        f"{repeated} combinaisons de date et de série sont publiées plus d'une fois avec la "
        "même valeur ; ne les comptez qu'une fois dans une somme.",
    )


def _stale_note(latest: date | None, lang: str) -> str | None:
    if latest is None or (today() - latest).days <= _STALE_AFTER_DAYS:
        return None
    return pick(
        lang,
        f"The newest row in this table is dated {latest.isoformat()}; the dashboard may no "
        "longer update it. Look for a current source before reporting it as the latest.",
        f"La ligne la plus récente de ce tableau est datée du {latest.isoformat()} ; le "
        "tableau de bord ne le met peut-être plus à jour. Cherchez une source à jour avant "
        "de le présenter comme le plus récent.",
    )


def _row_date(row: dict[str, Any]) -> datetime | None:
    raw = row.get("Date")
    if not isinstance(raw, str):
        return None
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        return None


@dataclass
class _Scan:
    """What get_data keeps of a table read row by row.

    An unfiltered table can be far larger than the server's memory: Unemployment_14100022
    was 1,652,376 rows and 367 MB of JSON (live 2026-12-31), and holding it all ended the
    hosted container. Only the newest rows in range are kept (ROWS_MAX of them, so one
    cached scan answers every `limit`), with the counts.
    """

    start: date | None
    end: date | None
    limit: int
    # A heap of (Date text, position, row): the oldest kept row is the one dropped.
    newest: list[tuple[str, int, dict[str, Any]]] = field(default_factory=list)
    matching: int = 0
    latest: date | None = None
    # Hash of a row's other columns -> hash of its Value, then the keys seen twice.
    seen: dict[int, int] = field(default_factory=dict)
    groups: dict[int, bool] = field(default_factory=dict)

    def add(self, row: dict[str, Any]) -> None:
        when = _row_date(row)
        day = when.date() if when else None
        if day and (self.latest is None or day > self.latest):
            self.latest = day
        if day is None:
            if self.start or self.end:
                return
        elif (self.start and day < self.start) or (self.end and day > self.end):
            return
        self.matching += 1
        entry = (str(row.get("Date") or ""), self.matching, row)
        if len(self.newest) < self.limit:
            heapq.heappush(self.newest, entry)
        else:
            heapq.heappushpop(self.newest, entry)
        if "Value" in row:
            key = hash(frozenset((k, str(v)) for k, v in row.items() if k != "Value"))
            value = hash(repr(row["Value"]))
            first = self.seen.setdefault(key, value)
            if first is not value:
                self.groups[key] = self.groups.get(key, False) or first != value


async def get_data(
    table: str,
    filters: dict[str, str] | None = None,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = constants.ROWS_DEFAULT,
    lang: str = "en",
) -> TableData:
    """Rows of one table, filtered upstream by column values.

    Date bounds are inclusive and applied client-side; the most recent
    `limit` matching rows are returned, oldest first.
    """
    if limit < 1 or limit > constants.ROWS_MAX:
        raise_localized(
            InvalidInput,
            f"limit must be between 1 and {constants.ROWS_MAX}, got {limit}.",
            f"limit doit être compris entre 1 et {constants.ROWS_MAX} (reçu {limit}).",
            lang,
        )
    filters = dict(filters or {})
    for column in filters:
        if not _COLUMN.match(column):
            raise_localized(
                InvalidInput,
                f"Filter column {column!r} is not a valid column name.",
                f"la colonne de filtre {column!r} n'est pas un nom de colonne valide.",
                lang,
            )
        # The API selects the table with the query parameter `table`, so a
        # column of that name cannot be filtered: merged into the request it
        # replaced the validated table name while the result still reported the
        # validated one. Refused rather than dropped, so the caller is told;
        # matched case-insensitively because the server's parameter matching
        # was not checked.
        if column.strip().lower() == "table":
            raise_localized(
                InvalidInput,
                f"Filter column {column!r} is reserved: the data API uses 'table' to "
                "choose the table, so a column with that name cannot be filtered.",
                f"la colonne de filtre {column!r} est réservée : l'API de données utilise "
                "'table' pour choisir le tableau, une colonne de ce nom ne peut donc pas "
                "servir de filtre.",
                lang,
            )
    start = _parse_date(start_date, "start_date", lang)
    end = _parse_date(end_date, "end_date", lang, last=True)
    if start and end and start > end:
        raise_localized(
            InvalidInput,
            f"start_date {start} is after end_date {end}.",
            f"start_date {start} est postérieure à end_date {end}.",
            lang,
        )
    name = await _resolve_table(table, lang)
    params = {"table": name, **filters}

    def add(scan: _Scan, row: Any) -> None:
        if isinstance(row, dict):
            scan.add(row)

    async def fetch() -> _Scan:
        await _LIMITER.acquire()
        context = "ab_economic:data"
        try:
            async with _SCAN_SLOTS:
                scan = await api_get_array(
                    f"{constants.BASE_URL}/data",
                    params=params,
                    start=lambda: _Scan(start, end, constants.ROWS_MAX),
                    add=add,
                    timeout=60.0,
                )
                # Only the counts are read from here on, and `seen` can hold millions
                # of keys: freed before the slot goes to the next scan.
                scan.seen.clear()
        except httpx.HTTPStatusError as exc:
            _raise_for(exc, context, lang)
        except NotJsonResponse as exc:
            # Raised inside cached_fetch, so an error object is not kept for the TTL.
            _unexpected("data", exc.body_start, ("a list", "une liste"), lang)
        except httpx.HTTPError:
            raise_localized(
                UpstreamUnavailable,
                f"{context} did not respond in time. Try again shortly.",
                f"{context} n'a pas répondu à temps. Réessayez sous peu.",
                lang,
            )
        return scan

    scan, cached = await cached_fetch(
        f"ab-economic:data:{sorted(params.items())}:{start}:{end}",
        constants.CACHE_TTL_DATA_SECONDS,
        fetch,
    )
    # Newest rows first into the byte budget, then back to oldest first.
    newest = sorted(scan.newest, reverse=True)[:limit]
    kept = fit_to_budget([row for _, _, row in newest])[::-1]
    dates = [d for r in kept if (d := _row_date(r))]
    # The upstream table is the whole series, so its newest row is known
    # without another request (see shared/newer_data).
    latest = scan.latest
    conflicting = sum(scan.groups.values())
    duplicates = _duplicate_note(len(scan.groups) - conflicting, conflicting, lang)
    caveats = [note for note in (_stale_note(latest, lang), duplicates) if note is not None]
    newer = newer_data_note(
        requested_end=end,
        latest=latest,
        latest_args="limit sans end_date" if lang == "fr" else "limit with no end_date",
        lang=lang,
    )
    result = TableData(
        table=name,
        filters=filters,
        rows=kept,
        total_rows=scan.matching,
        returned_count=len(kept),
        first_date=min(dates) if dates else None,
        last_date=max(dates) if dates else None,
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=str(httpx.URL(f"{constants.BASE_URL}/data", params=params)),
            cached=cached,
            schema_name="ab_economic.TableData",
            coverage=pick(
                lang,
                f"{len(kept)} most recent of {scan.matching} matching rows",
                f"les {len(kept)} lignes les plus récentes sur {scan.matching} correspondantes ; "
                "noms de colonnes et valeurs textuelles en anglais, comme à la source",
            ),
            limits=join_limits(
                newer,
                truncation_note(
                    returned=len(kept),
                    total=scan.matching,
                    unit="matching rows",
                    order="latest",
                    how_to_get_more="filter to one series, set start_date/end_date, or raise "
                    f"limit (max {constants.ROWS_MAX}; responses are capped near 200 KB)",
                )
                if lang != "fr"
                else (
                    f"{len(kept)} lignes renvoyées sur {scan.matching}, les plus récentes ; "
                    "pour en obtenir d'autres, filtrez sur une seule série, indiquez "
                    f"start_date/end_date ou augmentez limit (max. {constants.ROWS_MAX} ; "
                    "réponses plafonnées vers 200 Ko)"
                    if len(kept) < scan.matching
                    else None
                ),
                pick(
                    lang,
                    "dates are filtered here, after the upstream returns the filtered table",
                    "les dates sont filtrées ici, après que la source a renvoyé le tableau filtré",
                )
                if start or end
                else None,
            ),
            lang=lang,
        ),
    )
    if caveats:
        result.provenance = result.provenance.model_copy(
            update={"caveats": [*result.provenance.caveats, *caveats]}
        )
    return result


def _slug(name: str) -> str:
    override = constants.SLUG_OVERRIDES.get(name)
    return override or re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _page_url(name: str) -> str:
    return constants.INDICATOR_PAGE_URL.format(slug=_slug(name))


def _parse_api_links(html: str) -> list[PublishedSeries]:
    """Every `data?table=...` link on an indicator page, deduplicated."""
    soup = BeautifulSoup(html, "html.parser")
    series: list[PublishedSeries] = []
    seen: set[str] = set()
    for link in soup.find_all("a", href=True):
        href = str(link["href"])
        parsed = urlparse(href)
        if parsed.netloc != urlparse(constants.BASE_URL).netloc or parsed.path != "/data":
            continue
        params = dict(parse_qsl(parsed.query))
        table = params.pop("table", None)
        if not table or href in seen:
            continue
        seen.add(href)
        series.append(
            PublishedSeries(
                name=" ".join(link.get_text().split()) or table,
                table=table,
                filters=params,
                api_url=href,
            )
        )
    return series


async def get_indicator_series(indicator: str, lang: str = "en") -> IndicatorSeries:
    """The published API links behind one Key Indicators page."""
    catalogue = await list_indicators(lang)
    wanted = indicator.strip().lower()
    match = next(
        (i for i in catalogue.indicators if wanted in (i.name.lower(), _slug(i.name))),
        None,
    )
    name = match.name if match else indicator.strip()
    url = match.page_url if match else _page_url(name)
    if not name:
        raise_localized(
            InvalidInput,
            "indicator must not be empty.",
            "indicator ne doit pas être vide.",
            lang,
        )

    async def fetch() -> str:
        await _LIMITER.acquire()
        try:
            try:
                response = await get_raw(url, timeout=60.0)
            except httpx.HTTPStatusError as exc:
                # A renamed page answers 301 to its new address (wells-drilled
                # moved to new-wells-drilled); follow one same-site redirect.
                target = exc.response.headers.get("location", "")
                moved = urljoin(url, target)
                if exc.response.status_code not in (301, 302, 308) or (
                    urlparse(moved).netloc != urlparse(url).netloc
                ):
                    raise
                await _LIMITER.acquire()
                response = await get_raw(moved, timeout=60.0)
        except httpx.HTTPStatusError as exc:
            _raise_if_stopped(exc.response, f"ab_economic: {url}", lang)
            status = exc.response.status_code
            if status == 404:
                raise_localized(
                    NotFound,
                    f"No Alberta Economic Dashboard page for {indicator!r}. "
                    "Use ab_economic_list_indicators.",
                    f"aucune page du tableau de bord économique de l'Alberta pour {indicator!r}. "
                    "Utilisez ab_economic_list_indicators.",
                    lang,
                )
            if status == 429 or status >= 500:
                raise_localized(
                    UpstreamUnavailable,
                    f"ab_economic: {url} returned HTTP {status}; try again shortly.",
                    f"ab_economic : {url} a répondu par une erreur HTTP {status} ; réessayez "
                    "sous peu.",
                    lang,
                )
            raise_localized(
                UpstreamError,
                f"ab_economic: {url} returned HTTP {status}.",
                f"ab_economic : {url} a répondu par une erreur HTTP {status}.",
                lang,
            )
        except httpx.HTTPError:
            raise_localized(
                UpstreamUnavailable,
                f"ab_economic: {url} did not respond in time.",
                f"ab_economic : {url} n'a pas répondu à temps.",
                lang,
            )
        # A page with no API links and no known table is not kept: an interim or
        # maintenance page answered with HTTP 200 would otherwise make the indicator
        # unreadable for the whole 24 h TTL. The live pages carry their links (the
        # ones that do not are in TABLE_FALLBACKS), so this is read again next call.
        # A name that is not in the catalogue is not an indicator, so it stays NotFound.
        if not _parse_api_links(response.text) and name not in constants.TABLE_FALLBACKS:
            if match is None:
                raise_localized(
                    NotFound,
                    f"The {name!r} page publishes no API links; use ab_economic_list_tables "
                    "instead.",
                    f"la page {name!r} ne publie aucun lien d'API ; utilisez plutôt "
                    "ab_economic_list_tables.",
                    lang,
                )
            raise_localized(
                UpstreamError,
                f"The {name!r} page published no API links (the dashboard may be showing an "
                "interim page); try again shortly, or use ab_economic_list_tables.",
                f"la page {name!r} n'a publié aucun lien d'API (le tableau de bord affiche "
                "peut-être une page provisoire) ; réessayez sous peu, ou utilisez "
                "ab_economic_list_tables.",
                lang,
            )
        return response.text

    html, cached = await cached_fetch(
        f"ab-economic:page:{url}", constants.CACHE_TTL_CATALOGUE_SECONDS, fetch
    )
    series = _parse_api_links(html)
    note = None
    fallback = constants.TABLE_FALLBACKS.get(name)
    if not series and fallback:
        table, column, values = fallback
        series = [
            PublishedSeries(
                name=f"{name}: {value}",
                table=table,
                filters={column: value},
                api_url=f"{constants.BASE_URL}/data?{urlencode({'table': table, column: value})}",
            )
            for value in values
        ]
        note = pick(
            lang,
            f"The {name!r} page lists no API links; these series come from the data API "
            f"table {table!r} that holds the chart's figures.",
            f"La page {name!r} ne liste aucun lien d'API ; ces séries viennent du tableau "
            f"{table!r} de l'API de données, qui contient les chiffres du graphique.",
        )
    # Reached only when the cached page belongs to a name with a table fallback and this
    # call spelled the name another way (the cache is keyed by page address).
    if not series:
        raise_localized(
            NotFound,
            f"The {name!r} page publishes no API links; use ab_economic_list_tables instead.",
            f"la page {name!r} ne publie aucun lien d'API ; utilisez plutôt "
            "ab_economic_list_tables.",
            lang,
        )
    return IndicatorSeries(
        indicator=name,
        page_url=url,
        series=series,
        note=note,
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=url,
            cached=cached,
            schema_name="ab_economic.IndicatorSeries",
            coverage=pick(
                lang,
                "",
                "Noms de tableaux, de colonnes et d'indicateurs tels que publiés par le tableau de bord, en anglais seulement.",
            )
            or None,
            lang=lang,
        ),
    )


async def list_indicators(lang: str = "en") -> IndicatorList:
    path = f"api/tile-data/dashboard/{constants.KEY_INDICATORS_CODE}"

    async def fetch() -> dict[str, Any]:
        body = await _get(path, lang=lang)
        data = body.get("data") if isinstance(body, dict) else None
        # The live catalogue has 11 topics; every topic and indicator is read by name below.
        if not (
            isinstance(data, list)
            and data
            and all(
                isinstance(topic, dict)
                and isinstance(topic.get("name"), str)
                and all(
                    isinstance(ind, dict) and isinstance(ind.get("name"), str)
                    for ind in topic.get("indicators") or []
                )
                for topic in data
            )
        ):
            _unexpected(
                path,
                body,
                ("an object with a non-empty list of topics", "un objet avec une liste de thèmes"),
                lang,
            )
        return body

    body, cached = await cached_fetch(
        "ab-economic:indicators", constants.CACHE_TTL_CATALOGUE_SECONDS, fetch
    )
    topics = body["data"]
    indicators = [
        Indicator(
            name=ind["name"],
            topic=topic["name"],
            updated_at=datetime.fromisoformat(ind["updatedAt"]) if ind.get("updatedAt") else None,
            page_url=_page_url(ind["name"]),
        )
        for topic in topics
        for ind in topic.get("indicators") or []
    ]
    return IndicatorList(
        indicators=indicators,
        topics=[t["name"] for t in topics],
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=constants.DASHBOARD_URL,
            cached=cached,
            schema_name="ab_economic.IndicatorList",
            freshness=pick(lang, "catalogue cached 24h", "catalogue conservé en cache 24 h"),
            coverage=pick(
                lang,
                "",
                "Noms de tableaux, de colonnes et d'indicateurs tels que publiés par le tableau de bord, en anglais seulement.",
            )
            or None,
            lang=lang,
        ),
    )
