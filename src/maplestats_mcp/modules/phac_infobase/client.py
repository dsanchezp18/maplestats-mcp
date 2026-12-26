"""Client for PHAC Health Infobase data files.

Datasets come from the curated catalogue in catalogue.py, so a caller
names a dataset id, never a URL. Each file is downloaded once per cache
window, decoded (see constants.py for the encodings met live), parsed
into rows of strings and filtered here. Values are returned exactly as
published, including suppression markers such as "Suppr." or "X", which
are reported alongside the rows rather than silently dropped.

Periods. A date cell is read by parse_span() as a span, its first and last day,
and reproduce_code's scripts (reproduce/phac_infobase.py) read it by the same rules:

- YYYY-MM-DD and DD-MM-YYYY (year 1800 to 2100): that day; YYYY-MM: that month;
  YYYY Qn or YYYY Tn: that quarter; YYYY: that year. Digits are 0-9 only: a cell
  written with full-width or other Unicode digits has no date.
- YYYY-YYYY, YYYY to YYYY, YYYY à YYYY (also with an en or em dash) and YYYY/YY:
  1 January of the first year to 31 December of the last (2017-2019, 2023/24).
- YYYY-NN where NN is the last two digits of YYYY+1 (2012-13, 2014-15) is a school or
  fiscal year, 1 January YYYY to 31 December YYYY+1, when NN cannot be a month (13 and
  up) or when the date column is named like a school or fiscal year (School Year,
  Fiscal Year, Année scolaire, Exercice, ignoring case and accents). In any other
  column 2011-12 stays December 2011, since nothing in the cell says otherwise, and
  so does every YYYY-NN with NN from 1 to 12.
- Any other text that begins with a year ("2026 (Jan to Mar)", "2024-W05"): that
  year. No year: no date.

A row takes the span of the first date column of its catalogue entry, in catalogue
order, whose cell is not blank and parses (health_of_people_in_canada lists a single
year column and then a multi-year one). start and end keep a row when the first day of
its span is inside them, so a period that starts in the range is kept whole and one that
starts before it is not (a school or multi-year period is dated by its first day); a
bound typed YYYY-MM is always a month. Rows are ordered by the first day of the span,
rows without a date first and ties in file order, and the most recent `limit` come back.
describe_dataset's date_start and date_end are the earliest and latest first days.
"""

from __future__ import annotations

import csv
import io
import json
import re
import unicodedata
import zipfile
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

import httpx
from tenacity import retry, retry_if_exception, stop_after_attempt

from maplestats_mcp.modules.phac_infobase import constants
from maplestats_mcp.modules.phac_infobase.catalogue import BY_ID, DATASETS, TOPICS, Dataset
from maplestats_mcp.modules.phac_infobase.schemas import (
    ColumnSummary,
    DatasetDescription,
    DatasetList,
    DatasetSummary,
    Marker,
    QueryResult,
    TopicCount,
)
from maplestats_mcp.shared.arg_checks import format_choices
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.executor import run_parse
from maplestats_mcp.shared.fr_typography import fr_or_en, lang_error
from maplestats_mcp.shared.http import (
    counted_once,
    is_retryable,
    new_client,
    raise_if_cloudflare_challenge,
    request_headers,
    wait_honouring_retry_after,
)
from maplestats_mcp.shared.limits import join_limits
from maplestats_mcp.shared.rate_limiter import get_limiter

_LIMITER = get_limiter(
    constants.RATE_LIMIT_SOURCE,
    rate=constants.RATE_LIMIT_PER_SECOND,
    capacity=constants.RATE_LIMIT_CAPACITY,
)
_SOURCE = "phac-infobase"
_REDIRECTS = frozenset({301, 302, 303, 307, 308})
# Streamed by a client of its own because the Last-Modified header is part of the
# answer (shared/file_download.py does not return it) and a missing file is a
# redirect to /404.html that must not be followed.
_client = new_client(timeout=120.0, follow_redirects=False)
# French files write quarters "2025 T3" (trimestre); English ones "2025 Q3".
# Period patterns write [0-9], not \d: \d also matches full-width and other Unicode digits,
# which Python's int() reads but R's as.integer() and Julia's parse(Int, ...) do not, so
# such a cell would be a date here and an NA or an error in a script.
_ISO_DATE = re.compile(r"^([0-9]{4})-([0-9]{2})-([0-9]{2})")
_QUARTER = re.compile(r"^([0-9]{4})\s*-?\s*[QT]([1-4])\b", re.IGNORECASE)
_DAY_FIRST = re.compile(r"^([0-9]{1,2})[-/]([0-9]{1,2})[-/]([0-9]{4})$")
_YEAR_MONTH = re.compile(r"^([0-9]{4})-([0-9]{1,2})$")
# \xe0 is "à" and \u2013 and \u2014 the en and em dash, written as escapes so the scripts'
# R, Julia and Stata copies stay ASCII.
_MULTI_YEAR = re.compile(r"^([0-9]{4})\s*(?:-|\u2013|\u2014|to|\xe0)\s*([0-9]{4})$", re.IGNORECASE)
_YEAR_SUFFIX = re.compile(r"^([0-9]{4})/([0-9]{2})$")
# Date columns that hold school or fiscal years, as _fold() writes their names.
_YEAR_SPAN_COLUMNS = ("school year", "fiscal year", "annee scolaire", "exercice")
_YEAR = re.compile(r"^([0-9]{4})(?![0-9])")
_NUMBER = re.compile(r"^[-+]?\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?%?$")
_DECIMAL_COMMA = re.compile(r"^-?\d+,\d+$")
_BOUND = re.compile(r"\d{4}(?:-(?:0[1-9]|1[0-2])(?:-\d{2})?)?|\d{4}\s*[QT][1-4]", re.IGNORECASE)


@dataclass
class Table:
    columns: list[str]
    rows: list[dict[str, str]]
    encoding: str
    last_modified: str | None


# Catalogue helpers ----------------------------------------------------------


def _fold(text: str) -> str:
    """Lower-case, accent-free, single-spaced text for matching.

    The French opioid file mixes apostrophes within one column (live
    2026-09-26: "Visites au service d’urgence" next to "Services médicaux
    d'urgence"), so the typographic one becomes "'"; otherwise a filter
    typed with either misses half the values.
    """
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(stripped.lower().split())


def _absolute(path: str) -> str:
    return path if path.startswith("https://") else constants.BASE_URL + path


def _dataset(dataset_id: str, lang: str = "en") -> Dataset:
    found = BY_ID.get(dataset_id.strip().lower())
    if found is None:
        ids = ", ".join(d.id for d in DATASETS[:6])
        raise lang_error(
            NotFound,
            lang,
            f"No Health Infobase dataset {dataset_id!r}. Use phac_infobase_list_datasets; "
            f"ids include {ids}, ...",
            f"aucun jeu de données {dataset_id!r} dans l'Infobase santé. Utilisez "
            f"phac_infobase_list_datasets ; identifiants possibles : {ids}, ...",
        )
    return found


def _source(dataset: Dataset, lang: str) -> tuple[str, str | None, str | None, str]:
    """(url, zip member, encoding override, file language) for `lang`."""
    if lang == "fr" and dataset.url_fr:
        return _absolute(dataset.url_fr), dataset.member_fr, dataset.encoding_fr, "fr"
    return _absolute(dataset.url_en), dataset.member_en, dataset.encoding_en, "en"


def _text(dataset: Dataset, lang: str) -> tuple[str, str, str | None]:
    if lang == "fr":
        return dataset.title_fr, dataset.description_fr, dataset.notes_fr
    return dataset.title_en, dataset.description_en, dataset.notes_en


def _dashboard(dataset: Dataset, lang: str) -> str:
    if lang == "fr" and dataset.dashboard_fr:
        return dataset.dashboard_fr
    return _absolute(dataset.dashboard_en)


def _frequency(dataset: Dataset, lang: str) -> str:
    english, french = constants.FREQUENCIES[dataset.frequency]
    return french if lang == "fr" else english


# Download and parse -----------------------------------------------------------


def _check_host(url: str, lang: str = "en") -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in constants.ALLOWED_HOSTS:
        raise lang_error(
            UpstreamError,
            lang,
            f"phac_infobase: refusing to fetch {url} (unexpected host).",
            f"phac_infobase : téléchargement de {url} refusé (hôte inattendu).",
        )


class _TooLarge(Exception):
    """The file passed the byte cap while it was being read."""


@dataclass(frozen=True)
class _Hop:
    """One answer: the body and Last-Modified, or the Location of a redirect."""

    content: bytes
    last_modified: str | None
    redirect: str | None


async def _error_answer(response: httpx.Response) -> httpx.Response:
    """A copy of an error answer with at most 4 KB of its body, enough for the status
    and Cloudflare checks without reading a whole error page into memory."""
    head = b""
    async for chunk in response.aiter_bytes():
        head += chunk
        if len(head) >= 4096:
            break
    keep = {
        k: v for k, v in response.headers.items() if k.lower() in ("cf-mitigated", "retry-after")
    }
    return httpx.Response(
        response.status_code, headers=keep, content=head[:4096], request=response.request
    )


@counted_once
@retry(
    retry=retry_if_exception(is_retryable),
    stop=stop_after_attempt(3),
    wait=wait_honouring_retry_after,
    reraise=True,
)
async def _read(url: str, max_bytes: int) -> _Hop:
    """GET one URL without following redirects; the body is refused past `max_bytes`."""
    async with _client.stream("GET", url, headers=request_headers(url, None)) as response:
        location = response.headers.get("location")
        if response.status_code in _REDIRECTS and location:
            return _Hop(b"", None, str(response.url.join(location)))
        if not response.is_success:
            answer = await _error_answer(response)
            raise_if_cloudflare_challenge(answer)
            answer.raise_for_status()
        declared = response.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > max_bytes:
            raise _TooLarge
        chunks: list[bytes] = []
        total = 0
        async for chunk in response.aiter_bytes():
            total += len(chunk)
            if total > max_bytes:
                raise _TooLarge
            chunks.append(chunk)
        return _Hop(b"".join(chunks), response.headers.get("last-modified"), None)


async def _get(url: str, lang: str = "en", max_bytes: int | None = None) -> _Hop:
    """GET with manual redirects, every hop on an allowed host: a missing file answers
    302 to /404.html. The body is streamed and refused past `max_bytes`
    (constants.MAX_FILE_BYTES unless a smaller cap is given)."""
    cap = constants.MAX_FILE_BYTES if max_bytes is None else max_bytes
    current = url
    for _ in range(constants.MAX_REDIRECTS + 1):
        _check_host(current, lang)
        await _LIMITER.acquire()
        try:
            hop = await _read(current, cap)
        except _TooLarge as exc:
            raise lang_error(
                UpstreamError,
                lang,
                f"phac_infobase: {url} is larger than this tool reads.",
                f"phac_infobase : {url} dépasse la taille que cet outil lit.",
            ) from exc
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 404:
                raise lang_error(
                    NotFound,
                    lang,
                    f"phac_infobase: no file at {url}.",
                    f"phac_infobase : aucun fichier à {url}.",
                ) from exc
            raise lang_error(
                UpstreamError,
                lang,
                f"phac_infobase: {url} returned HTTP {status}.",
                f"phac_infobase : {url} a répondu HTTP {status}.",
            ) from exc
        except httpx.HTTPError as exc:
            # health.canada.ca is served by several nodes, and one presented another
            # site's certificate on 2026-10-20: say so rather than call it a timeout.
            if "CERTIFICATE_VERIFY_FAILED" in str(exc):
                raise lang_error(
                    UpstreamUnavailable,
                    lang,
                    f"phac_infobase: {url} failed TLS certificate verification; "
                    "the server may be misconfigured. Try again later.",
                    f"phac_infobase : {url} a échoué à la vérification du certificat TLS ; "
                    "le serveur est peut-être mal configuré. Réessayez plus tard.",
                ) from exc
            raise lang_error(
                UpstreamUnavailable,
                lang,
                f"phac_infobase: {url} did not respond in time ({type(exc).__name__}).",
                f"phac_infobase : {url} n'a pas répondu à temps ({type(exc).__name__}).",
            ) from exc
        if hop.redirect is None:
            return hop
        if urlparse(hop.redirect).path == constants.NOT_FOUND_PAGE:
            raise lang_error(
                NotFound,
                lang,
                f"phac_infobase: no file at {url} (moved or removed).",
                f"phac_infobase : aucun fichier à {url} (déplacé ou retiré).",
            )
        current = hop.redirect
    raise lang_error(
        UpstreamError,
        lang,
        f"phac_infobase: {url} redirected too many times.",
        f"phac_infobase : {url} a fait trop de redirections.",
    )


def _decode(body: bytes, encoding: str | None) -> tuple[str, str]:
    if encoding:
        try:
            return body.decode(encoding), encoding
        except UnicodeDecodeError:
            pass  # a stray byte must not lose the file: read it as the fallbacks below do
    try:
        text = body.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            return body.decode("cp1252"), "cp1252"
        except UnicodeDecodeError:  # cp1252 leaves 0x81, 0x8d, 0x8f, 0x90 and 0x9d undefined
            return body.decode("latin-1"), "latin-1"
    return text, "utf-8-sig" if body.startswith(b"\xef\xbb\xbf") else "utf-8"


def _unique(names: list[str]) -> list[str]:
    seen: Counter[str] = Counter()
    out = []
    for name in names:
        seen[name] += 1
        out.append(name if seen[name] == 1 else f"{name}_{seen[name]}")
    return out


def parse_csv(
    body: bytes, encoding: str | None, url: str, lang: str = "en"
) -> tuple[list[str], list[dict[str, str]], str]:
    text, used = _decode(body, encoding)
    if text.lstrip()[:15].lower().startswith(("<!doctype", "<html")):
        # HTTP 200 with a page in place of the file is an outage or a challenge page: a
        # missing file redirects to /404.html (NotFound, in _get), so this is not "no such file".
        raise lang_error(
            UpstreamError,
            lang,
            f"phac_infobase: {url} returned a web page, not a CSV file; the site may be down "
            "or showing a notice. Try again later.",
            f"phac_infobase : {url} a renvoyé une page Web, pas un fichier CSV ; le site est "
            "peut-être en panne ou affiche un avis. Réessayez plus tard.",
        )
    reader = csv.reader(io.StringIO(text))
    try:
        header = next(reader, None)
    except csv.Error as exc:
        raise _malformed_csv(url, exc, lang) from exc
    if not header:
        raise lang_error(
            UpstreamError,
            lang,
            f"phac_infobase: {url} is empty.",
            f"phac_infobase : {url} est vide.",
        )
    names = [h.strip() for h in header]
    # Columns with an empty header are row numbers written by R (the
    # tuberculosis files) or trailing blank columns (the 2018 CCDI and the
    # French positive mental health file, which has hundreds): drop them.
    keep = [i for i, name in enumerate(names) if name]
    unique = _unique([names[i] for i in keep])
    rows = []
    try:
        for record in reader:
            if not any(cell.strip() for cell in record):
                continue
            rows.append(
                {
                    unique[j]: (record[i].strip() if i < len(record) else "")
                    for j, i in enumerate(keep)
                }
            )
    except csv.Error as exc:
        raise _malformed_csv(url, exc, lang) from exc
    return unique, rows, used


def _malformed_csv(url: str, exc: csv.Error, lang: str) -> UpstreamError:
    # A quote left open turns the rest of the file into one field, which then passes the
    # field-size limit; csv.Error is not a ValueError, so it would be an untyped failure.
    return lang_error(
        UpstreamError,
        lang,
        f"phac_infobase: {url} is not well-formed CSV ({exc}); a quote may be left open.",
        f"phac_infobase : {url} n'est pas un CSV bien formé ({exc}) ; un guillemet est "
        "peut-être resté ouvert.",
    )


def zip_member(body: bytes, pattern: str | None, url: str, lang: str = "en") -> bytes:
    try:
        archive = zipfile.ZipFile(io.BytesIO(body))
    except zipfile.BadZipFile as exc:
        raise lang_error(
            UpstreamError,
            lang,
            f"phac_infobase: {url} is not a readable ZIP file.",
            f"phac_infobase : {url} n'est pas un fichier ZIP lisible.",
        ) from exc
    members = [i for i in archive.infolist() if i.filename.lower().endswith(".csv")]
    if pattern:
        # Accent-insensitive: the French opioid member is DonnéesMéfaitsSubstances.csv.
        members = [i for i in members if _fold(pattern) in _fold(i.filename)]
    if not members:
        raise lang_error(
            UpstreamError,
            lang,
            f"phac_infobase: {url} has no CSV member matching {pattern!r}.",
            f"phac_infobase : {url} ne contient aucun fichier CSV correspondant à {pattern!r}.",
        )
    if members[0].file_size > constants.MAX_FILE_BYTES:
        raise lang_error(
            UpstreamError,
            lang,
            f"phac_infobase: {url} unpacks to more than this tool reads.",
            f"phac_infobase : {url} décompressé dépasse la taille que cet outil lit.",
        )
    try:
        return archive.read(members[0])
    except (zipfile.BadZipFile, OSError) as exc:
        # zipfile stops at the size the header declares and checks the CRC, so a
        # corrupt member fails here rather than inflating past the cap.
        raise lang_error(
            UpstreamError,
            lang,
            f"phac_infobase: {url} has a damaged ZIP member ({exc}).",
            f"phac_infobase : {url} contient un fichier ZIP endommagé ({exc}).",
        ) from exc


def parse_api(body: bytes, url: str, lang: str = "en") -> tuple[list[str], list[dict[str, str]]]:
    try:
        data = json.loads(body)
    except ValueError as exc:
        raise lang_error(
            UpstreamError,
            lang,
            f"phac_infobase: {url} did not return JSON.",
            f"phac_infobase : {url} n'a pas renvoyé de JSON.",
        ) from exc
    if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
        raise lang_error(
            UpstreamError,
            lang,
            f"phac_infobase: {url} did not return a list of records.",
            f"phac_infobase : {url} n'a pas renvoyé une liste d'enregistrements.",
        )
    columns: list[str] = []
    for record in data:
        columns.extend(k for k in record if k not in columns)
    # The API sends JSON null for empty cells (confirmed on vri_rates).
    rows = [{c: "" if r.get(c) is None else str(r.get(c)).strip() for c in columns} for r in data]
    return columns, rows


async def _api_updated_at(url: str) -> str | None:
    """The database's updatedAt from /api/<database> (e.g. 2026-09-18T17:45:33Z)."""
    parts = urlparse(url).path.split("/")
    if len(parts) < 3:
        return None
    try:
        response = await _get(f"{constants.API_URL}/{parts[2]}", max_bytes=constants.MAX_META_BYTES)
        value = json.loads(response.content).get("updatedAt")
    except (NotFound, UpstreamError, UpstreamUnavailable, ValueError, AttributeError):
        return None
    return str(value) if value else None


async def load(dataset: Dataset, lang: str) -> tuple[Table, bool, str, str]:
    """(table, was_cached, url, file language) for one catalogue entry."""
    url, member, encoding, file_lang = _source(dataset, lang)

    async def fetch() -> Table:
        response = await _get(url, lang)
        body = response.content
        if dataset.kind == "api":
            columns, rows = await run_parse(parse_api, body, url, lang)
            return Table(columns, rows, "json", await _api_updated_at(url))

        def parse() -> tuple[list[str], list[dict[str, str]], str]:
            raw = zip_member(body, member, url, lang) if dataset.kind == "zip" else body
            return parse_csv(raw, encoding, url, lang)

        # The 20 MB survey files take about a second to parse; keep it off
        # the event loop so other requests are not stalled.
        columns, rows, used = await run_parse(parse)
        return Table(columns, rows, used, response.last_modified)

    table, cached = await cached_fetch(
        f"phac_infobase:{url}#{member or ''}", constants.CACHE_TTL_FILE_SECONDS, fetch
    )
    return table, cached, url, file_lang


# Values: periods, geography, markers ----------------------------------------


def _valid(year: int) -> bool:
    return 1800 <= year <= 2100


def parse_span(value: str, year_span: bool = False) -> tuple[date, date] | None:
    """First and last day of a period cell (see "Periods" above); None without a year.

    `year_span` says the column holds school or fiscal years, so 2011-12 is the two
    years. The first rule that gives a valid span wins: a value that matches a rule but
    fails it (2018-2015, 2025-02-30, a year before 1800) goes on to the next one.
    """
    text = value.strip()
    if not text:
        return None
    # An explicit YYYY-MM-DD, not date.fromisoformat: since Python 3.11 that
    # also takes 20250107 and ISO weeks (2025-W02-1), which the R and Julia
    # scripts reproduce_code writes do not read the same way.
    if match := _ISO_DATE.match(text):
        try:
            day = date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            pass
        else:
            return day, day
    if match := _QUARTER.match(text):
        year = int(match.group(1))
        if _valid(year):
            first_month = 3 * int(match.group(2)) - 2
            return date(year, first_month, 1), _month_end(year, first_month + 2)
    if match := _MULTI_YEAR.match(text):
        first_year, last_year = int(match.group(1)), int(match.group(2))
        if _valid(first_year) and _valid(last_year) and first_year <= last_year:
            return date(first_year, 1, 1), date(last_year, 12, 31)
    if match := _YEAR_SUFFIX.match(text):
        first_year = int(match.group(1))
        last_year = first_year - first_year % 100 + int(match.group(2))
        if last_year < first_year:
            last_year += 100
        if _valid(first_year) and _valid(last_year):
            return date(first_year, 1, 1), date(last_year, 12, 31)
    if (match := _YEAR_MONTH.match(text)) and _valid(int(match.group(1))):
        year, number = int(match.group(1)), int(match.group(2))
        # "2012-13" is no month: only months 1-12 count, so a successor suffix means
        # two years; "2011-12" is the two years only where the column says so.
        if number == (year + 1) % 100 and (year_span or not 1 <= number <= 12):
            return date(year, 1, 1), date(year + 1, 12, 31)
        if 1 <= number <= 12:
            return date(year, number, 1), _month_end(year, number)
    if (match := _DAY_FIRST.match(text)) and _valid(int(match.group(3))):
        try:
            day = date(int(match.group(3)), int(match.group(2)), int(match.group(1)))
        except ValueError:
            pass
        else:
            return day, day
    if (match := _YEAR.match(text)) and _valid(int(match.group(1))):
        year = int(match.group(1))
        return date(year, 1, 1), date(year, 12, 31)
    return None


def parse_period(value: str) -> date | None:
    """First day of a period cell. start and end bounds are read with this, so a bound
    typed YYYY-MM is always a month."""
    span = parse_span(value)
    return span[0] if span else None


def _year_span_column(name: str) -> bool:
    folded = _fold(name)
    return any(words in folded for words in _YEAR_SPAN_COLUMNS)


def _date_columns(columns: list[str], candidates: tuple[str, ...]) -> list[tuple[str, bool]]:
    """The catalogue entry's date columns that the file has, in catalogue order, each
    with whether it holds school or fiscal years."""
    found: list[str] = []
    for candidate in candidates:
        name = _first_present(columns, (candidate,))
        if name is not None and name not in found:
            found.append(name)
    return [(name, _year_span_column(name)) for name in found]


def _row_span(
    row: dict[str, str], date_columns: list[tuple[str, bool]]
) -> tuple[date, date] | None:
    """The row's span: that of the first date column whose cell is not blank and parses."""
    for name, year_span in date_columns:
        span = parse_span(row.get(name, ""), year_span)
        if span:
            return span
    return None


def _bound(value: str | None, name: str, *, end: bool, lang: str = "en") -> date | None:
    if value is None or not value.strip():
        return None
    text = value.strip()
    start = parse_period(text) if _BOUND.fullmatch(text) else None
    if start is not None and len(text) == 10:
        try:
            date.fromisoformat(text)
        except ValueError:
            start = None
    if start is None:
        raise lang_error(
            InvalidInput,
            lang,
            f"{name} must be YYYY, YYYY-MM, YYYY-MM-DD or YYYY Qn (or Tn), got {value!r}.",
            f"{name} doit être au format AAAA, AAAA-MM, AAAA-MM-JJ ou AAAA Tn (ou Qn) ; reçu "
            f"{value!r}.",
        )
    if not end:
        return start
    if re.fullmatch(r"\d{4}", text):
        return date(start.year, 12, 31)
    if match := _QUARTER.match(text):
        last_month = 3 * int(match.group(2))
        return _month_end(start.year, last_month)
    if _YEAR_MONTH.match(text):
        return _month_end(start.year, start.month)
    return start


def _month_end(year: int, month: int) -> date:
    if month == 12:
        return date(year, 12, 31)
    return date.fromordinal(date(year, month + 1, 1).toordinal() - 1)


def _place(text: str) -> str:
    """A place name folded for comparison, ignoring periods, hyphens and spaces.

    The French opioid file writes "Terre-Neuve et Labrador" where the
    official name is "Terre-Neuve-et-Labrador" (live 2026-09-26), so
    hyphens and spaces must not count.
    """
    return re.sub(r"[.\s-]", "", _fold(text))


def _province(query: str) -> str | None:
    """PRUID for a province or territory named, abbreviated or coded."""
    wanted = _place(query)
    for pruid, (english, french, abbreviations) in constants.PROVINCES.items():
        names = {pruid, _place(english), _place(french)}
        names |= {_place(a) for a in abbreviations}
        if wanted in names:
            return pruid
    return None


def geo_matcher(query: str) -> Callable[[str], bool]:
    """Match a geography cell against a province name (English or French),
    abbreviation or PRUID; any other text matches as a substring."""
    pruid = _province(query)
    if pruid is None:
        needle = _fold(query)
        return lambda cell: needle in _fold(cell)
    english, french, abbreviations = constants.PROVINCES[pruid]
    accepted = {pruid, _place(english), _place(french)}
    accepted |= {_place(a) for a in abbreviations}
    return lambda cell: _place(cell) in accepted


def _resolve(columns: list[str], name: str, lang: str = "en") -> str:
    """The header `name` means: the exact header first, then one equal once folded.

    The exact match wins because two headers can fold alike: the CSUS files
    have both Indicator (the label) and indicator (a code), live 2026-09-27.
    """
    if name in columns:
        return name
    by_fold = {_fold(c): c for c in columns}
    found = by_fold.get(_fold(name))
    if found is None:
        raise lang_error(
            InvalidInput,
            lang,
            f"Unknown column {name!r}; columns are {columns}.",
            f"colonne inconnue {name!r} ; les colonnes sont {columns}.",
        )
    return found


def _first_present(columns: list[str], candidates: tuple[str, ...]) -> str | None:
    by_fold = {_fold(c): c for c in columns}
    for candidate in candidates:
        if candidate in columns:
            return candidate
        if _fold(candidate) in by_fold:
            return by_fold[_fold(candidate)]
    return None


def _markers(rows: list[dict[str, str]], lang: str) -> list[Marker]:
    counts: Counter[str] = Counter(
        v for row in rows for v in row.values() if v in constants.MARKERS
    )
    index = 1 if lang == "fr" else 0
    return [
        Marker(value=value, meaning=constants.MARKERS[value][index], count=count)
        for value, count in counts.most_common()
    ]


def _decimal_comma(rows: list[dict[str, str]], file_lang: str) -> bool:
    if file_lang != "fr":
        return False
    return any(_DECIMAL_COMMA.match(v) for row in rows for v in row.values())


def _as_of(last_modified: str | None) -> datetime | None:
    if not last_modified:
        return None
    try:
        return parsedate_to_datetime(last_modified)
    except (TypeError, ValueError):
        pass
    try:
        parsed = datetime.fromisoformat(last_modified)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


# Tools ------------------------------------------------------------------------


def _summary(dataset: Dataset, lang: str) -> DatasetSummary:
    title, description, _ = _text(dataset, lang)
    url, _, _, _ = _source(dataset, lang)
    labels = TOPICS[dataset.topic]
    return DatasetSummary(
        id=dataset.id,
        title=title,
        topic=dataset.topic,
        topic_label=labels[1] if lang == "fr" else labels[0],
        description=description,
        frequency=_frequency(dataset, lang),
        archived=dataset.frequency == "archived",
        languages=["en", "fr"] if dataset.url_fr else ["en"],
        file_url=url,
        dashboard_url=_dashboard(dataset, lang),
    )


def _query_word(word: str) -> str:
    """A query word as a substring that finds its singular and plural forms.

    An elided article is dropped ("d'opioides" -> "opioides") and a plural
    cut to the stem its singular shares ("surdoses" -> "surdose",
    "animaux" -> "anima"), as recalls._query_word does.
    """
    word = re.sub(r"^(?:[cdjlmnst]|qu)'", "", word)
    if len(word) > 4 and word.endswith("aux"):
        return word[:-2]
    if len(word) > 4 and word.endswith(("eux", "oux")):
        return word[:-1]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def list_datasets(
    topic: str | None = None, query: str | None = None, lang: str = "en"
) -> DatasetList:
    wanted_topic = (topic or "").strip().lower()
    if wanted_topic and wanted_topic not in TOPICS:
        raise lang_error(
            InvalidInput,
            lang,
            f"Unknown topic {topic!r}; topics are {sorted(TOPICS)}.",
            f"thème inconnu {topic!r} ; les thèmes sont {sorted(TOPICS)}.",
        )
    words = [w for w in (_query_word(w) for w in _fold(query or "").split()) if w]
    matches = []
    for dataset in DATASETS:
        if wanted_topic and dataset.topic != wanted_topic:
            continue
        haystack = _fold(
            " ".join(
                [
                    dataset.id.replace("_", " "),
                    dataset.title_en,
                    dataset.title_fr,
                    dataset.description_en,
                    dataset.description_fr,
                    *TOPICS[dataset.topic],
                ]
            )
        )
        if all(word in haystack for word in words):
            matches.append(_summary(dataset, lang))
    counts = Counter(d.topic for d in DATASETS)
    index = 1 if lang == "fr" else 0
    return DatasetList(
        datasets=matches,
        topics=[
            TopicCount(key=key, label=labels[index], datasets=counts[key])
            for key, labels in TOPICS.items()
        ],
        total_count=len(matches),
        provenance=make_provenance(
            source=_SOURCE,
            url=constants.BASE_URL,
            cached=False,
            schema_name="phac_infobase.DatasetList",
            coverage=fr_or_en(
                lang,
                f"{len(matches)} of {len(DATASETS)} curated Health Infobase files; dashboards "
                "without downloadable files (CCDSS, current CCDI) are not listed",
                f"{len(matches)} des {len(DATASETS)} fichiers retenus de l'Infobase santé ; les "
                "tableaux de bord sans fichier téléchargeable (SCSMC, IMCC actuels) ne sont pas "
                "listés",
            ),
            lang=lang,
        ),
    )


def _column_summary(name: str, rows: list[dict[str, str]]) -> ColumnSummary:
    values = Counter(row.get(name, "") for row in rows)
    empty = values.pop("", 0)
    real = [v for v in values if v not in constants.MARKERS]
    return ColumnSummary(
        name=name,
        distinct_values=len(values),
        empty_cells=empty,
        sample_values=[v for v, _ in values.most_common(constants.SAMPLE_VALUES)],
        numeric=bool(real) and all(_NUMBER.match(v) for v in real),
    )


def _english_file_note(lang: str, file_lang: str) -> str | None:
    """French note when PHAC publishes no French file for the dataset (English read)."""
    if lang != "fr" or file_lang == "fr":
        return None
    return fr_or_en(
        lang,
        "",
        "L'ASPC ne publie pas de fichier français pour ce jeu de données : les noms de colonnes "
        "et les valeurs proviennent du fichier anglais, tels que publiés.",
    )


async def describe_dataset(dataset_id: str, lang: str = "en") -> DatasetDescription:
    dataset = _dataset(dataset_id, lang)
    table, cached, url, file_lang = await load(dataset, lang)
    title, description, notes = _text(dataset, lang)
    date_columns = _date_columns(table.columns, dataset.date_columns)
    date_column = date_columns[0][0] if date_columns else None
    geo_column = _first_present(table.columns, dataset.geo_columns)
    dates = sorted(span[0] for span in (_row_span(r, date_columns) for r in table.rows) if span)
    geo_values = (
        list(dict.fromkeys(r.get(geo_column, "") for r in table.rows if r.get(geo_column)))
        if geo_column
        else []
    )
    return DatasetDescription(
        id=dataset.id,
        title=title,
        topic=dataset.topic,
        description=description,
        notes=notes,
        frequency=_frequency(dataset, lang),
        file_url=url,
        file_language=file_lang,
        dashboard_url=_dashboard(dataset, lang),
        last_modified=table.last_modified,
        encoding=table.encoding,
        row_count=len(table.rows),
        columns=[_column_summary(c, table.rows) for c in table.columns],
        date_column=date_column,
        date_start=dates[0].isoformat() if dates else None,
        date_end=dates[-1].isoformat() if dates else None,
        geo_column=geo_column,
        geo_values=geo_values[: constants.GEO_VALUES_MAX],
        geo_value_count=len(geo_values),
        markers=_markers(table.rows, lang),
        decimal_comma=_decimal_comma(table.rows, file_lang),
        provenance=make_provenance(
            source=_SOURCE,
            url=url,
            cached=cached,
            schema_name="phac_infobase.DatasetDescription",
            as_of=_as_of(table.last_modified),
            freshness=_frequency(dataset, lang),
            limits=join_limits(
                fr_or_en(
                    lang,
                    f"geo_values lists the first {constants.GEO_VALUES_MAX} of "
                    f"{len(geo_values)} places; filter query() by geography for the others",
                    f"geo_values liste les {constants.GEO_VALUES_MAX} premiers lieux sur "
                    f"{len(geo_values)} ; filtrez query() par geography pour les autres",
                )
                if len(geo_values) > constants.GEO_VALUES_MAX
                else None,
                _english_file_note(lang, file_lang),
            ),
            lang=lang,
        ),
    )


async def query(
    dataset_id: str,
    *,
    filters: dict[str, str] | None = None,
    geography: str | None = None,
    start: str | None = None,
    end: str | None = None,
    columns: list[str] | None = None,
    limit: int = constants.ROWS_DEFAULT,
    lang: str = "en",
) -> QueryResult:
    """Rows of one dataset; the most recent `limit` when it has a date column."""
    if limit < 1 or limit > constants.ROWS_MAX:
        raise lang_error(
            InvalidInput,
            lang,
            f"limit must be between 1 and {constants.ROWS_MAX}, got {limit}.",
            f"limit doit être compris entre 1 et {constants.ROWS_MAX} ; reçu {limit}.",
        )
    start_date = _bound(start, "start", end=False, lang=lang)
    end_date = _bound(end, "end", end=True, lang=lang)
    if start_date and end_date and start_date > end_date:
        raise lang_error(
            InvalidInput,
            lang,
            f"start {start!r} is after end {end!r}.",
            f"start ({start!r}) est postérieur à end ({end!r}).",
        )
    dataset = _dataset(dataset_id, lang)
    table, cached, url, file_lang = await load(dataset, lang)
    title, _, _ = _text(dataset, lang)

    wanted = [(_resolve(table.columns, k, lang), _fold(v)) for k, v in (filters or {}).items()]
    for (column, folded), value in zip(wanted, (filters or {}).values(), strict=True):
        # A value the column never holds ("Female" for "Females") came back as an empty
        # success, as an unknown geography did; list the values it has.
        if table.rows and not any(_fold(r.get(column, "")) == folded for r in table.rows):
            values = format_choices(sorted({r.get(column, "") for r in table.rows} - {""}))
            raise lang_error(
                InvalidInput,
                lang,
                f"filter value {value!r} matches no {column!r} value in {dataset.id}. "
                f"Values: {values}.",
                f"la valeur de filtre {value!r} ne correspond à aucune valeur de {column!r} dans "
                f"{dataset.id}. Valeurs : {values}.",
            )
    matching = [r for r in table.rows if all(_fold(r.get(c, "")) == v for c, v in wanted)]

    geo_column = _first_present(table.columns, dataset.geo_columns)
    if geography and geography.strip():
        if geo_column is None:
            raise lang_error(
                InvalidInput,
                lang,
                f"{dataset.id} has no geography column; filter a column instead. "
                f"Columns are {table.columns}.",
                f"{dataset.id} n'a pas de colonne géographique ; filtrez plutôt une colonne. "
                f"Les colonnes sont {table.columns}.",
            )
        matches_geo = geo_matcher(geography)
        before = matching
        matching = [r for r in matching if matches_geo(r.get(geo_column, ""))]
        if before and not matching:
            # A geography the file does not have matched nothing and came
            # back as an empty success; list the ones it has.
            places = sorted({r.get(geo_column, "") for r in table.rows} - {""})
            raise lang_error(
                InvalidInput,
                lang,
                f"geography {geography!r} matches no {geo_column!r} value in {dataset.id}. "
                f"Values: {format_choices(places)}.",
                f"geography {geography!r} ne correspond à aucune valeur de {geo_column!r} dans "
                f"{dataset.id}. Valeurs : {format_choices(places)}.",
            )

    date_columns = _date_columns(table.columns, dataset.date_columns)
    date_column = date_columns[0][0] if date_columns else None
    if (start_date or end_date) and date_column is None:
        raise lang_error(
            InvalidInput,
            lang,
            f"{dataset.id} has no date column; use filters instead.",
            f"{dataset.id} n'a pas de colonne de date ; utilisez plutôt des filtres.",
        )
    if date_column:
        dated = [(_row_span(r, date_columns), r) for r in matching]
        if start_date or end_date:
            dated = [
                (span, r)
                for span, r in dated
                if span
                and (start_date is None or span[0] >= start_date)
                and (end_date is None or span[0] <= end_date)
            ]
        dated.sort(key=lambda pair: pair[0][0] if pair[0] else date.min)
        matching = [r for _, r in dated]
        kept = matching[-limit:]
    else:
        kept = matching[:limit]

    chosen = [_resolve(table.columns, c, lang) for c in columns] if columns else table.columns
    rows = [{c: r.get(c, "") for c in chosen} for r in kept]
    return QueryResult(
        id=dataset.id,
        title=title,
        file_url=url,
        columns=chosen,
        rows=rows,
        total_rows=len(table.rows),
        matching_rows=len(matching),
        returned_count=len(rows),
        date_column=date_column,
        geo_column=geo_column,
        markers=_markers(rows, lang),
        decimal_comma=_decimal_comma(rows, file_lang),
        provenance=make_provenance(
            source=_SOURCE,
            url=url,
            cached=cached,
            schema_name="phac_infobase.QueryResult",
            as_of=_as_of(table.last_modified),
            freshness=_frequency(dataset, lang),
            coverage=fr_or_en(
                lang,
                f"{len(rows)} of {len(matching)} matching rows"
                + (" (the most recent, oldest first)" if date_column else ""),
                f"{len(rows)} des {len(matching)} lignes correspondantes"
                + (" (les plus récentes, dans l'ordre chronologique)" if date_column else ""),
            ),
            limits=fr_or_en(
                lang,
                f"rows capped at {limit}",
                join_limits(
                    f"nombre de lignes plafonné à {limit}", _english_file_note(lang, file_lang)
                )
                or "",
            ),
            lang=lang,
        ),
    )
