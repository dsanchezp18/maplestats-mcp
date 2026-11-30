"""Client for the IRB's Refugee Protection Division figures (see constants.py).

What the live sources do, all confirmed 2026-11-28, and how this client answers:

- The yearly tables are HTML edited by hand, separately in each language. Cells carry
  zero-width spaces, no-break or runs of ordinary spaces inside numbers ("34    905"),
  a single "-" or a stray "v" where "--" was meant, and one row a year can lack a cell
  (Morocco 2020 has seven). A cell that is not a number is returned as null with the
  published text in `markers`; a row of the wrong width keeps its label and no counts.
- "--" is a number the IRB withheld: every value under 20 and, where a hidden value could
  be derived from a published total, the next-lowest value too, which can be 20 or more
  (constants.py). It stays a marker and is never 0 or any other number, so a sum over rows
  is given only when every row has a number.
- Country spellings change from year to year and page to page; constants.COUNTRY_LABELS
  ties each to an ISO code, and constants.NON_STATE_LABELS groups the English and French
  labels of the rows that have none (Stateless / Apatride). A filter matches a whole label
  or a code, never part of a name ("Guinea" is not Guinea-Bissau, "Niger" is not Nigeria).
- A year past the last page answers HTTP 404; the index page lists the years that exist.
- The open-data CSVs are Windows-1252, one per snapshot quarter, with "1,921" (English)
  and "1 921" (French) for thousands. Their download links redirect to a signed blob URL.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime
from html.parser import HTMLParser
from typing import Any, NoReturn

import httpx

from maplestats_mcp.modules.ckan import constants as ckan_constants
from maplestats_mcp.modules.irb import constants
from maplestats_mcp.modules.irb.schemas import (
    RpdClaimsYear,
    RpdOutcomeRow,
    RpdOutcomesResult,
    RpdQuartersResult,
    RpdSnapshotFile,
    RpdTotals,
)
from maplestats_mcp.shared import csv_files, file_download
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.ckan import CkanConfig, action, to_bool
from maplestats_mcp.shared.envelope import make_provenance, raise_localized
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.http import get_raw
from maplestats_mcp.shared.i18n import pick
from maplestats_mcp.shared.json_utils import list_or_empty
from maplestats_mcp.shared.licences import OGL_CANADA
from maplestats_mcp.shared.rate_limiter import get_limiter

_LIMITER = get_limiter(
    constants.RATE_LIMIT_SOURCE,
    rate=constants.RATE_LIMIT_PER_SECOND,
    capacity=constants.RATE_LIMIT_CAPACITY,
)
# open.canada.ca is also read by ckan_read_resource, which paces its dataset lookups and its
# downloads of the host with these two buckets (modules/ckan/files.py::_buckets). The
# same keys and rates are used here, taken from the same portal entry, so the two readers
# add up to the host's allowance instead of each spending it. get_limiter keeps the first
# rate it is given for a key, which is why they must agree.
_FEDERAL = ckan_constants.PORTALS["federal"]
_CKAN = CkanConfig(
    source=constants.CKAN_RESOLVE_RATE_LIMIT_SOURCE,
    base_url=constants.CKAN_BASE_URL,
    rate_limit_per_second=1.0 / _FEDERAL.request_interval_seconds,
    rate_limit_capacity=ckan_constants.RESOLVE_BUCKET_CAPACITY,
    timeout=_FEDERAL.timeout_seconds,
)
_FILES = get_limiter(
    constants.CKAN_FILES_RATE_LIMIT_SOURCE,
    rate=1.0 / _FEDERAL.download_delay_seconds,
    capacity=1.0,
)

CLAIM_FIELDS = (
    "referred",
    "accepted",
    "rejected",
    "abandoned",
    "withdrawn_and_other",
    "finalized_total",
    "pending",
)
DECISION_FIELDS = ("positive", "negative", "other")
_OUTCOMES = {"positive": "positive", "negative": "negative", "other": "other", "autre": "other"}

_YEAR_LINK = re.compile(r"(?:RPD|SPR)Stat(\d{4})\.aspx", re.IGNORECASE)
_SLASH_DATE = re.compile(r"(\d{4})/(\d{1,2})/(\d{1,2})")
_MODIFIED = re.compile(r"<time[^>]*>\s*(\d{4}-\d{2}-\d{2})\s*</time>")
_SNAPSHOT = re.compile(r"(\d{4})\s*[QT]\s*([1-4])", re.IGNORECASE)
_SNAPSHOT_ARG = re.compile(r"(\d{4})\s*-?\s*[QT]([1-4])", re.IGNORECASE)
# Zero-width characters the pages scatter through cells and captions.
_INVISIBLE = re.compile("[\u200b\u200c\u200d\ufeff]")

_TERMS_EN = (
    f"Immigration and Refugee Board of Canada terms and conditions ({constants.TERMS_URL_EN}): "
    "non-commercial reproduction is allowed without permission, with due diligence for "
    "accuracy, the title and author, and a statement that it is a copy of the version on "
    "the IRB website, not made in affiliation with or endorsed by the IRB; commercial "
    "redistribution needs the Government of Canada's written permission."
)
_TERMS_FR = (
    "Avis de la Commission de l'immigration et du statut de réfugié du Canada "
    f"({constants.TERMS_URL_FR}) : la reproduction non commerciale est permise sans "
    "autorisation, avec diligence quant à l'exactitude, le titre et l'auteur, et la mention "
    "qu'il s'agit d'une copie de la version du site de la CISR, faite sans affiliation ni "
    "approbation de la CISR ; la redistribution commerciale exige l'autorisation écrite du "
    "gouvernement du Canada."
)


def fold(text: str) -> str:
    """Accents, case and punctuation removed: 'Côte d'Ivoire (Ivory Coast)' -> 'cote d ivoire ivory coast'."""
    decomposed = unicodedata.normalize("NFKD", _INVISIBLE.sub("", text))
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^0-9a-z]+", " ", stripped.casefold()).split())


_LABEL_TO_ISO = {label: iso for iso, labels in constants.COUNTRY_LABELS.items() for label in labels}
# A row's group: its ISO code for a state, or the key of constants.NON_STATE_LABELS for a row
# the IRB does not tie to one state, so that "Stateless" and "Apatride" are one row to a
# query whichever language the page or the file is in.
_LABEL_TO_GROUP = _LABEL_TO_ISO | {
    label: group for group, labels in constants.NON_STATE_LABELS.items() for label in labels
}
_TOTAL = "total"


def _clean(text: str) -> str:
    return " ".join(_INVISIBLE.sub("", text).replace("\xa0", " ").split())


def parse_count(text: str) -> tuple[int | None, str | None]:
    """(count, None) for a number, (None, marker) for anything else, as published."""
    cleaned = _clean(text)
    digits = re.sub(r"[ ,]", "", cleaned)
    if digits.isdigit():
        return int(digits), None
    return None, cleaned


def _shape_error(what: str, url: str, lang: str) -> NoReturn:
    raise_localized(
        UpstreamError,
        f"The IRB page {url} is not shaped as MapleStats reads it ({what}); it may be an "
        "error or maintenance page. Read the table on the IRB website.",
        f"la page de la CISR {url} n'a pas la forme que MapleStats lit ({what}) ; il peut "
        "s'agir d'une page d'erreur ou de maintenance. Consultez le tableau sur le site de "
        "la CISR.",
        lang,
    )


class _TableReader(HTMLParser):
    """The first <table>: its caption and each row's cell texts."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.caption = ""
        self.rows: list[list[str]] = []
        self._depth = 0
        self._done = False
        self._in_caption = False
        self._cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._done:
            return
        if tag == "table":
            self._depth += 1
        elif self._depth and tag == "caption":
            self._in_caption = True
        elif self._depth and tag == "tr":
            self.rows.append([])
        elif self._depth and tag in ("td", "th") and self.rows:
            self._cell = []

    def handle_endtag(self, tag: str) -> None:
        if self._done:
            return
        if tag == "caption":
            self._in_caption = False
        elif tag in ("td", "th") and self._cell is not None and self.rows:
            self.rows[-1].append(_clean("".join(self._cell)))
            self._cell = None
        elif tag == "table" and self._depth:
            self._depth -= 1
            self._done = self._depth == 0

    def handle_data(self, data: str) -> None:
        if self._in_caption:
            self.caption += data
        if self._cell is not None:
            self._cell.append(data)


@dataclass
class ClaimsPage:
    year: int
    url: str
    caption: str
    pending_as_of: str | None
    modified: str | None
    # (label, seven cell texts) per row, the source's Total row included; a row of the
    # wrong width has an empty cell list.
    rows: list[tuple[str, list[str]]] = field(default_factory=list)

    @property
    def through_quarter(self) -> int | None:
        if self.pending_as_of is None:
            return None
        return (int(self.pending_as_of[5:7]) + 2) // 3

    @property
    def partial(self) -> bool:
        return self.pending_as_of is not None and self.pending_as_of[5:] != "12-31"


def parse_claims_page(text: str, year: int, url: str, lang: str = "en") -> ClaimsPage:
    reader = _TableReader()
    reader.feed(text)
    rows = [r for r in reader.rows if r]
    if len(rows) < 4:
        _shape_error(pick(lang, "no claims table", "aucun tableau des demandes"), url, lang)
    header = " ".join(rows[0])
    body = rows[2:]
    if len(rows[0]) != 4 or len(rows[1]) != 5 or fold(body[0][0]) != _TOTAL:
        _shape_error(
            pick(
                lang,
                "the table's heading rows or its Total row have moved",
                "les lignes d'en-tête du tableau ou sa ligne Total ont changé de place",
            ),
            url,
            lang,
        )
    if len(body[0]) != 8 or any(parse_count(c)[0] is None for c in body[0][1:]):
        _shape_error(
            pick(
                lang,
                "the Total row does not hold seven numbers",
                "la ligne Total ne contient pas sept nombres",
            ),
            url,
            lang,
        )
    as_of = _SLASH_DATE.search(_clean(header).replace(" ", ""))
    modified = _MODIFIED.search(text)
    caption = _clean(reader.caption)
    # The older captions end with the year only ("... - 2019"); the newer ones name the
    # months ("... – January to September 2026"). Keep what follows the last dash.
    period = re.split(r"\s[-–—]\s", caption)[-1].strip() if caption else str(year)
    return ClaimsPage(
        year=year,
        url=url,
        caption=period or str(year),
        pending_as_of=(
            f"{int(as_of.group(1)):04d}-{int(as_of.group(2)):02d}-{int(as_of.group(3)):02d}"
            if as_of
            else None
        ),
        modified=modified.group(1) if modified else None,
        rows=[(r[0], r[1:] if len(r) == 8 else []) for r in body],
    )


async def _download_page(url: str, what: str, lang: str) -> str:
    """`what` names the page for a 404 message and is already in the call's language."""
    await _LIMITER.acquire()
    try:
        response = await get_raw(url, max_bytes=constants.PAGE_MAX_BYTES)
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status == 404:
            raise_localized(
                NotFound,
                f"The IRB publishes no {what} at {url} (HTTP 404). irb_list_quarters lists "
                "the years that exist.",
                f"la CISR ne publie pas de {what} à {url} (HTTP 404). irb_list_quarters "
                "donne les années publiées.",
                lang,
            )
        raise_localized(
            UpstreamUnavailable if status >= 500 else UpstreamError,
            f"irb-cisr.gc.ca returned HTTP {status} for {url}.",
            f"irb-cisr.gc.ca a renvoyé HTTP {status} pour {url}.",
            lang,
        )
    except httpx.HTTPError:
        raise_localized(
            UpstreamUnavailable,
            f"irb-cisr.gc.ca did not answer for {url} after the shared retries. Try again shortly.",
            f"irb-cisr.gc.ca n'a pas répondu pour {url} malgré les nouvelles tentatives. "
            "Réessayez sous peu.",
            lang,
        )
    return response.content.decode("utf-8", errors="replace")


def _page_url(year: int, lang: str) -> str:
    return pick(lang, constants.PAGE_URL_EN, constants.PAGE_URL_FR).format(year=year)


async def _claims_years(lang: str) -> tuple[list[int], bool]:
    """The years that have a claims table, from the links of the statistics index page."""
    url = pick(lang, constants.INDEX_URL_EN, constants.INDEX_URL_FR)

    async def fetch() -> list[int]:
        text = await _download_page(
            url, pick(lang, "statistics index", "page d'index des statistiques"), lang
        )
        years = sorted({int(y) for y in _YEAR_LINK.findall(text)})
        if not years or years[0] != constants.FIRST_YEAR:
            _shape_error(
                pick(
                    lang,
                    "no links to the yearly tables",
                    "aucun lien vers les tableaux annuels",
                ),
                url,
                lang,
            )
        return years

    return await cached_fetch(f"irb:index:{lang}", constants.CACHE_TTL_SECONDS, fetch)


async def _claims_page(year: int, lang: str) -> tuple[ClaimsPage, bool]:
    url = _page_url(year, lang)

    async def fetch() -> ClaimsPage:
        text = await _download_page(
            url,
            pick(lang, f"claims table for {year}", f"tableau des demandes de {year}"),
            lang,
        )
        return parse_claims_page(text, year, url, lang)

    return await cached_fetch(f"irb:claims:{lang}:{year}", constants.CACHE_TTL_SECONDS, fetch)


def _year_entry(page: ClaimsPage) -> RpdClaimsYear:
    return RpdClaimsYear(
        year=page.year,
        period=page.caption,
        through_quarter=page.through_quarter,
        partial_year=page.partial,
        pending_as_of=page.pending_as_of,
        page_modified=page.modified,
        url=page.url,
    )


# ---- open-data files (CKAN) ----


async def _snapshot_files(lang: str) -> tuple[tuple[list[RpdSnapshotFile], str | None], bool]:
    async def fetch() -> tuple[list[RpdSnapshotFile], str | None]:
        package = await action(_CKAN, "package_show", {"id": constants.DATASET_ID}, lang=lang)
        files: list[RpdSnapshotFile] = []
        for resource in list_or_empty(package, "resources") if isinstance(package, dict) else []:
            name = str(resource.get("name") or "")
            match = _SNAPSHOT.search(name)
            file_format = str(resource.get("format") or "").upper()
            url = str(resource.get("url") or "")
            if match is None or file_format not in ("CSV", "XLSX") or not url:
                continue  # the data dictionary (its link answered 404 on 2026-11-28)
            if url.startswith("/"):
                url = constants.PORTAL_ORIGIN + url
            languages = list_or_empty(resource, "language")
            files.append(
                RpdSnapshotFile(
                    snapshot=f"{match.group(1)}Q{match.group(2)}",
                    year=int(match.group(1)),
                    quarter=int(match.group(2)),
                    language=str(languages[0]) if languages else "",
                    format=file_format,
                    revised="revised" in url.lower(),
                    last_modified=(str(resource.get("last_modified") or "")[:10] or None),
                    datastore_active=to_bool(resource.get("datastore_active")),
                    resource_id=str(resource.get("id") or ""),
                    url=url,
                )
            )
        # An envelope with no quarterly file is not the dataset: never cache it.
        if not any(f.format == "CSV" for f in files):
            raise_localized(
                UpstreamError,
                f"open.canada.ca listed no quarterly CSV for dataset {constants.DATASET_ID}.",
                "open.canada.ca n'a listé aucun CSV trimestriel pour le jeu de données "
                f"{constants.DATASET_ID}.",
                lang,
            )
        files.sort(key=lambda f: (f.year, f.quarter, f.format, f.language))
        modified = str(package.get("metadata_modified") or "")[:10] or None
        return files, modified

    return await cached_fetch("irb:ckan:files", constants.CACHE_TTL_SECONDS, fetch)


def parse_decisions_csv(body: bytes, url: str, lang: str = "en") -> list[tuple[str, int, str, str]]:
    """(country label, year, outcome field, published total) per row of an open-data CSV."""
    text = csv_files.decode(body)
    rows = list(csv.reader(io.StringIO(text))) if not text.lstrip().startswith("<") else []
    parsed: list[tuple[str, int, str, str]] = []
    for row in rows[1:]:
        if len(row) != 4 or not row[1].strip().isdigit():
            continue
        outcome = _OUTCOMES.get(fold(row[2]))
        if outcome is not None:
            parsed.append((_clean(row[0]), int(row[1]), outcome, row[3]))
    if not rows or len(rows[0]) != 4 or not parsed:
        raise_localized(
            UpstreamError,
            f"{url} is not the IRB decisions CSV MapleStats reads (four columns: country, "
            "year, outcome, total); it may be an error page.",
            f"{url} n'est pas le CSV des décisions de la CISR que MapleStats lit (quatre "
            "colonnes : pays, année, résultat, total) ; il peut s'agir d'une page d'erreur.",
            lang,
        )
    return parsed


async def _decision_rows(
    file: RpdSnapshotFile, lang: str
) -> tuple[list[tuple[str, int, str, str]], bool]:
    async def fetch() -> list[tuple[str, int, str, str]]:
        downloaded = await file_download.download(
            file.url,
            allow_host=lambda host: host in constants.FILE_HOSTS,
            limiter_for=lambda _host: _FILES,
            max_bytes=constants.FILE_MAX_BYTES,
            context="irb decisions file",
        )
        return parse_decisions_csv(downloaded.body, file.url, lang)

    return await cached_fetch(f"irb:csv:{file.url}", constants.CACHE_TTL_SECONDS, fetch)


# ---- tools ----


def _suppression_note(lang: str) -> str:
    under = constants.SUPPRESSION_THRESHOLD
    return pick(
        lang,
        f"'--' means the IRB published no number for the cell. It replaces every value under "
        f"{under} and, where a hidden value could be worked out from the total, the "
        f"next-lowest value too, which can be {under} or more ({constants.SUPPRESSION_URL_EN}). "
        f"A '--' is therefore not 'under {under}': it is returned as null with '--' in "
        "markers, never as 0 or any other number, and components may not add up to the "
        "total shown.",
        f"« -- » signifie que la CISR n'a publié aucun nombre pour la cellule. Il remplace "
        f"toute valeur inférieure à {under} et, lorsqu'une valeur masquée pourrait se "
        "déduire du total, la valeur la plus basse suivante, qui peut être de "
        f"{under} ou plus ({constants.SUPPRESSION_URL_FR}). Un « -- » n'est donc pas "
        f"« inférieur à {under} » : il est renvoyé nul, avec « -- » dans markers, jamais "
        "comme 0 ni comme un autre nombre, et la somme des composantes peut différer du total.",
    )


def _dt(day: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(day).replace(tzinfo=UTC) if day else None
    except ValueError:
        return None


async def list_quarters(lang: str = "en") -> RpdQuartersResult:
    years, _ = await _claims_years(lang)
    latest, cached_page = await _claims_page(years[-1], lang)
    (files, dataset_modified), cached_files = await _snapshot_files(lang)
    # Only the last year's page is opened, so the earlier years' pending dates are not read
    # and stay null (their tables end in December, as the index lists them).
    claims_years = [
        RpdClaimsYear(
            year=y,
            period=pick(lang, f"January to December {y}", f"janvier à décembre {y}"),
            through_quarter=4,
            partial_year=False,
            url=_page_url(y, lang),
        )
        for y in years[:-1]
    ] + [_year_entry(latest)]
    snapshots = sorted({(f.year, f.quarter) for f in files})
    notes = [
        pick(
            lang,
            "The IRB publishes calendar-year counts, not single quarters. The last year in "
            "claims_years is a year to date when partial_year is true; each snapshot file "
            "is cumulative from 2013 to its quarter, so a quarter alone is the difference "
            "between two snapshots, which the IRB does not publish and which suppressed "
            "values prevent for small countries.",
            "La CISR publie des nombres par année civile, non par trimestre. La dernière "
            "année de claims_years est une année à ce jour lorsque partial_year est vrai ; "
            "chaque fichier est cumulatif de 2013 à son trimestre : un trimestre seul est "
            "l'écart entre deux fichiers, que la CISR ne publie pas et que les valeurs "
            "supprimées empêchent pour les petits pays.",
        ),
        pick(
            lang,
            "Snapshots exist for the fourth quarter of 2020 to 2025 and for each quarter "
            "from 2026 Q1; the year-end files were re-issued ('revised') on 2026-06-02. "
            "The yearly tables count claims (referred, finalized, pending); the files "
            "count decisions: positive and negative are the tables' accepted and rejected, "
            "and other is not abandoned + withdrawn and other.",
            "Il existe des fichiers pour le quatrième trimestre de 2020 à 2025 et pour "
            "chaque trimestre depuis 2026 T1 ; ceux de fin d'année ont été republiés "
            "(« revised ») le 2026-06-02. Les tableaux annuels comptent des demandes "
            "(déférées, réglées, en instance) ; les fichiers comptent des décisions : "
            "positive et négative sont les demandes accueillies et rejetées des tableaux, "
            "et « autre » n'est pas désistements + retraits ou autres.",
        ),
        _suppression_note(lang),
    ]
    return RpdQuartersResult(
        claims_years=claims_years,
        snapshot_files=files,
        latest_snapshot=f"{snapshots[-1][0]}Q{snapshots[-1][1]}" if snapshots else None,
        dataset_modified=dataset_modified,
        notes=notes,
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=pick(lang, constants.DATASET_PAGE_EN, constants.DATASET_PAGE_FR),
            cached=cached_page and cached_files,
            schema_name="irb.RpdQuartersResult",
            as_of=_dt(dataset_modified),
            freshness=pick(
                lang,
                "Quarterly: the IRB adds a snapshot file and updates the current year's "
                "table about six weeks after a quarter ends.",
                "Trimestrielle : la CISR ajoute un fichier et met à jour le tableau de "
                "l'année en cours environ six semaines après la fin d'un trimestre.",
            ),
            coverage=pick(
                lang,
                f"Claims referred on or after 2012-12-15; calendar years {years[0]} to "
                f"{years[-1]}. Earlier claims are no longer published. The decision files "
                "hold every decision rendered since 2013, cumulative to each snapshot quarter.",
                f"Demandes déférées à compter du 2012-12-15 ; années civiles {years[0]} à "
                f"{years[-1]}. Les demandes antérieures ne sont plus publiées. Les fichiers de "
                "décisions comptent toutes les décisions rendues depuis 2013, cumulatives "
                "jusqu'à chaque trimestre de publication.",
            ),
            licence=pick(
                lang,
                f"{OGL_CANADA} That licence covers the open-data files; the yearly tables "
                f"on irb-cisr.gc.ca fall under the {_TERMS_EN}",
                "Licence du gouvernement ouvert - Canada pour les fichiers de données "
                "ouvertes (https://ouvert.canada.ca/fr/licence-du-gouvernement-ouvert-canada) ; "
                f"les tableaux annuels d'irb-cisr.gc.ca relèvent de l'{_TERMS_FR}",
            ),
            commercial_use="varies",
            lang=lang,
        ),
    )


def _resolve_country(query: str) -> tuple[str | None, str]:
    """(group or None, folded query): the ISO3 code of a state, or the key of
    constants.NON_STATE_LABELS for a row without one. Codes are tried before names."""
    folded = fold(query)
    code = query.strip().upper()
    if code in constants.COUNTRY_LABELS:
        return code, folded
    if code in constants.ISO2_TO_ISO3:
        return constants.ISO2_TO_ISO3[code], folded
    return _LABEL_TO_GROUP.get(folded), folded


def _years_wanted(
    year: int | None, year_from: int | None, year_to: int | None, available: list[int], lang: str
) -> list[int]:
    if year is not None and (year_from is not None or year_to is not None):
        raise_localized(
            InvalidInput,
            "Give year, or year_from and year_to, not both.",
            "Donnez year, ou year_from et year_to, pas les deux.",
            lang,
        )
    first, last = available[0], available[-1]
    if year is None and year_from is None and year_to is None:
        return [last]
    low = year if year is not None else (year_from if year_from is not None else first)
    high = year if year is not None else (year_to if year_to is not None else last)
    if low > high or low < first or high > last:
        raise_localized(
            InvalidInput,
            f"Years must lie between {first} and {last}, the first not after the last "
            f"(got {low} to {high}).",
            f"Les années doivent être comprises entre {first} et {last}, la première "
            f"n'étant pas après la dernière (reçu : {low} à {high}).",
            lang,
        )
    return [y for y in available if low <= y <= high]


def _rate(numerator: int | None, denominator: int | None) -> float | None:
    if numerator is None or not denominator:
        return None
    return round(100 * numerator / denominator, 1)


def _claims_row(label: str, cells: list[str], year: int, lang: str) -> RpdOutcomeRow:
    values: dict[str, Any] = {}
    markers: dict[str, str] = {}
    if not cells:
        markers["row"] = pick(
            lang,
            "incomplete row on the page: its cells cannot be assigned",
            "ligne incomplète sur la page : ses cellules ne peuvent pas être attribuées",
        )
    for name, cell in zip(CLAIM_FIELDS, cells, strict=False):
        count, marker = parse_count(cell)
        values[name] = count
        if marker is not None:
            markers[name] = marker
    return RpdOutcomeRow(
        country=label,
        iso3=_LABEL_TO_ISO.get(fold(label)),
        year=year,
        markers=markers,
        acceptance_rate_pct=_rate(values.get("accepted"), values.get("finalized_total")),
        **values,
    )


def _matches(row: RpdOutcomeRow, group: str | None, folded: str) -> bool:
    label = fold(row.country)
    return (group is not None and _LABEL_TO_GROUP.get(label) == group) or label == folded


def _totals(
    rows: list[RpdOutcomeRow], years: list[RpdClaimsYear], table: str, lang: str
) -> RpdTotals | None:
    if not rows:
        return None
    fields = CLAIM_FIELDS[:-1] if table == "claims" else DECISION_FIELDS
    sums: dict[str, int | None] = {}
    not_summed: list[str] = []
    for name in fields:
        cells = [getattr(r, name) for r in rows]
        if any(c is None for c in cells):
            sums[name] = None
            not_summed.append(name)
        else:
            sums[name] = sum(cells)
    last = years[-1]
    pending: int | None = None
    if table == "claims":
        latest = [r.pending for r in rows if r.year == last.year]
        if latest and all(p is not None for p in latest):
            pending = sum(p for p in latest if p is not None)
        else:
            not_summed.append("pending")
    if table == "claims":
        rate = _rate(sums["accepted"], sums["finalized_total"])
    else:
        decided = None if not_summed else sum(v for v in sums.values() if v is not None)
        rate = _rate(sums["positive"], decided)
    quarter = last.through_quarter or 4
    partial = [y.year for y in years if y.partial_year]
    covers = pick(
        lang,
        f"{years[0].year} Q1 to {last.year} Q{quarter}",
        f"{years[0].year} T1 à {last.year} T{quarter}",
    )
    if partial:
        covers += pick(
            lang,
            f" ({', '.join(map(str, partial))} is a partial year: {last.period})",
            f" ({', '.join(map(str, partial))} est une année partielle : {last.period})",
        )
    return RpdTotals(
        rows_summed=len(rows),
        covers=covers,
        partial_years=partial,
        pending=pending,
        pending_as_of=last.pending_as_of if table == "claims" else None,
        not_summed=not_summed,
        acceptance_rate_pct=rate,
        **sums,
    )


def _suggestions(folded: str, labels: list[str]) -> list[str]:
    words = set(folded.split())
    return sorted({label for label in labels if words and words <= set(fold(label).split())})[:8]


async def _decisions_table(
    snapshot: str | None, years_arg: tuple[int | None, int | None, int | None], lang: str
) -> tuple[list[RpdOutcomeRow], list[RpdClaimsYear], RpdSnapshotFile, bool]:
    (files, _), cached_files = await _snapshot_files(lang)
    csvs = [f for f in files if f.format == "CSV"]
    quarters = sorted({(f.year, f.quarter) for f in csvs})
    wanted = quarters[-1]
    if snapshot is not None:
        match = _SNAPSHOT_ARG.fullmatch(snapshot.strip())
        wanted = (int(match.group(1)), int(match.group(2))) if match else (0, 0)
        if wanted not in quarters:
            listed = ", ".join(f"{y}Q{q}" for y, q in quarters)
            raise_localized(
                InvalidInput if match is None else NotFound,
                f"No decisions file for snapshot {snapshot!r}; the snapshots are: {listed}.",
                f"Aucun fichier de décisions pour {snapshot!r} ; les trimestres publiés "
                f"sont : {listed}.",
                lang,
            )
    in_quarter = [f for f in csvs if (f.year, f.quarter) == wanted]
    file = next((f for f in in_quarter if f.language == lang), in_quarter[0])
    parsed, cached_rows = await _decision_rows(file, lang)
    available = sorted({year for _, year, _, _ in parsed})
    years = _years_wanted(*years_arg, available, lang)
    grouped: dict[tuple[int, str], RpdOutcomeRow] = {}
    for label, year, outcome, total in parsed:
        if year not in years:
            continue
        row = grouped.setdefault(
            (year, label),
            RpdOutcomeRow(country=label, iso3=_LABEL_TO_ISO.get(fold(label)), year=year),
        )
        count, marker = parse_count(total)
        setattr(row, outcome, count)
        if marker is not None:
            row.markers[outcome] = marker
    for row in grouped.values():
        parts = [row.positive, row.negative, row.other]
        if all(p is not None for p in parts):
            row.acceptance_rate_pct = _rate(row.positive, sum(p for p in parts if p is not None))
    entries = [
        RpdClaimsYear(
            year=y,
            period=pick(
                lang,
                f"January to {('March', 'June', 'September', 'December')[q - 1]} {y}",
                f"janvier à {('mars', 'juin', 'septembre', 'décembre')[q - 1]} {y}",
            ),
            through_quarter=q,
            partial_year=q < 4,
            url=file.url,
        )
        for y in years
        for q in [file.quarter if y == file.year else 4]
    ]
    return list(grouped.values()), entries, file, cached_files and cached_rows


async def get_rpd_outcomes(
    country: str | None = None,
    year: int | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    table: str = "claims",
    snapshot: str | None = None,
    limit: int = constants.ROWS_DEFAULT,
    lang: str = "en",
) -> RpdOutcomesResult:
    if table not in ("claims", "decisions"):
        raise_localized(
            InvalidInput,
            f"table must be 'claims' or 'decisions', got {table!r}.",
            f"table doit être « claims » ou « decisions » (reçu : {table!r}).",
            lang,
        )
    if not 1 <= limit <= constants.ROWS_MAX:
        raise_localized(
            InvalidInput,
            f"limit must be between 1 and {constants.ROWS_MAX}, got {limit}.",
            f"limit doit être entre 1 et {constants.ROWS_MAX} (reçu : {limit}).",
            lang,
        )
    if snapshot is not None and table == "claims":
        raise_localized(
            InvalidInput,
            "snapshot applies to table='decisions' only: the yearly claims tables exist in "
            "their latest state alone (the current year to date).",
            "snapshot ne vaut que pour table='decisions' : les tableaux annuels des demandes "
            "n'existent que dans leur dernier état (l'année en cours à ce jour).",
            lang,
        )
    query = country.strip() if country else None
    every = query is not None and fold(query) in ("all", "tous", "toutes") or query == "*"
    if table == "decisions" and query is None:
        raise_localized(
            InvalidInput,
            "table='decisions' has no Total row: name a country, or country='all'.",
            "table='decisions' n'a pas de ligne Total : nommez un pays, ou country='all'.",
            lang,
        )

    file: RpdSnapshotFile | None = None
    if table == "claims":
        available, _ = await _claims_years(lang)
        wanted = _years_wanted(year, year_from, year_to, available, lang)
        pages: list[ClaimsPage] = []
        was_cached = True
        for y in wanted:
            page, cached = await _claims_page(y, lang)
            pages.append(page)
            was_cached = was_cached and cached
        years = [_year_entry(p) for p in pages]
        rows = [_claims_row(label, cells, p.year, lang) for p in pages for label, cells in p.rows]
    else:
        rows, years, file, was_cached = await _decisions_table(
            snapshot, (year, year_from, year_to), lang
        )

    is_total = [fold(r.country) == _TOTAL for r in rows]
    if query is None:
        matching = [r for r, total in zip(rows, is_total, strict=True) if total]
    elif every:
        matching = [r for r, total in zip(rows, is_total, strict=True) if not total]
    else:
        group, folded = _resolve_country(query)
        matching = [
            r
            for r, total in zip(rows, is_total, strict=True)
            if not total and _matches(r, group, folded)
        ]
        if not matching:
            near = _suggestions(folded, [r.country for r in rows])
            hint = f" Close labels: {'; '.join(near)}." if near else ""
            hint_fr = f" Libellés proches : {'; '.join(near)}." if near else ""
            raise_localized(
                NotFound,
                f"No row for country {query!r} in {years[0].year} to {years[-1].year}. Give "
                "the label as published (English or French) or an ISO 3166 code; "
                f"country='all' lists every row.{hint}",
                f"Aucune ligne pour le pays {query!r} de {years[0].year} à "
                f"{years[-1].year}. Donnez le libellé publié (français ou anglais) ou un "
                f"code ISO 3166 ; country='all' liste toutes les lignes.{hint_fr}",
                lang,
            )
    matching.sort(key=lambda r: (r.year, fold(r.country)))
    page_rows = matching[:limit]
    truncated = len(matching) > len(page_rows)

    notes = [_suppression_note(lang)]
    if table == "claims":
        notes.append(
            pick(
                lang,
                "Claims finalized in a year may have been referred in an earlier one; "
                "pending is the stock at the year's pending_as_of date. The country is the "
                "first one the claimant named as the country of alleged persecution, as "
                "recorded by the officer, and its spelling changes between years.",
                "Les demandes réglées dans une année ont pu être déférées dans une année "
                "antérieure ; en instance est l'effectif à la date pending_as_of. Le pays "
                "est le premier que le demandeur a présenté comme pays de persécution, tel "
                "que consigné par l'agent, et sa graphie change d'une année à l'autre.",
            )
        )
    else:
        notes.append(
            pick(
                lang,
                "Decisions (positive, negative, other) from the open-data file of the "
                "snapshot shown, cumulative since 2013. Positive is the claims tables' "
                "accepted and negative is their rejected: from 2020 the two agree to within "
                "a few cases, while for 2013 to 2019 they differ widely (the file counts "
                "every decision rendered since 2013, the tables only claims referred on or "
                "after 2012-12-15). Only other differs: it is not abandoned + withdrawn and "
                "other. An outcome with no row in the file is null, not zero.",
                "Décisions (positive, négative, autre) du fichier ouvert du trimestre "
                "indiqué, cumulatif depuis 2013. Positive correspond aux demandes "
                "accueillies des tableaux annuels et négative à leurs demandes rejetées : à "
                "partir de 2020, elles concordent à quelques cas près, alors que pour 2013 à "
                "2019 l'écart est grand (le fichier compte toutes les décisions rendues "
                "depuis 2013, les tableaux seulement les demandes déférées à compter du "
                "2012-12-15). Seule « autre » diffère : ce n'est pas désistements + retraits "
                "ou autres. Un résultat sans ligne dans le fichier est nul, non zéro.",
            )
        )
    partial = [y for y in years if y.partial_year]
    if partial:
        notes.append(
            pick(
                lang,
                f"{partial[-1].year} is a partial year ({partial[-1].period}): do not set "
                "it beside a full year as if it were one.",
                f"{partial[-1].year} est une année partielle ({partial[-1].period}) : ne la "
                "comparez pas à une année complète comme si elle en était une.",
            )
        )
    if any("row" in r.markers for r in page_rows):
        notes.append(
            pick(
                lang,
                "A row marked 'incomplete' lacks a cell on the IRB page, so its numbers "
                "cannot be assigned to columns; read it on the page.",
                "Une ligne marquée « incomplète » a une cellule manquante sur la page de "
                "la CISR : ses nombres ne peuvent être attribués aux colonnes ; "
                "consultez la page.",
            )
        )
    limits = None
    if truncated:
        limits = pick(
            lang,
            f"{len(page_rows)} of {len(matching)} matching rows returned (limit={limit}, "
            f"maximum {constants.ROWS_MAX}), oldest year first; totals cover all "
            f"{len(matching)}. Narrow the years or name a country.",
            f"{len(page_rows)} lignes renvoyées sur {len(matching)} (limit={limit}, maximum "
            f"{constants.ROWS_MAX}), de l'année la plus ancienne à la plus récente ; les "
            f"totaux couvrent les {len(matching)}. Réduisez les années ou nommez un pays.",
        )
    formula = (
        pick(
            lang,
            "accepted ÷ finalized_total × 100, where the IRB's total finalized is accepted "
            "+ rejected + abandoned + withdrawn and other; computed by MapleStats, not "
            "published by the IRB, and only when both counts are published.",
            "accepted ÷ finalized_total × 100, le total réglé de la CISR étant accueillies "
            "+ rejetées + désistements + retraits ou autres ; calculé par MapleStats, non "
            "publié par la CISR, et seulement lorsque les deux nombres sont publiés.",
        )
        if table == "claims"
        else pick(
            lang,
            "positive ÷ (positive + negative + other) × 100; computed by MapleStats, not "
            "published by the IRB, and only when all three counts are published.",
            "positive ÷ (positive + negative + other) × 100 ; calculé par MapleStats, non "
            "publié par la CISR, et seulement lorsque les trois nombres sont publiés.",
        )
    )
    last = years[-1]
    return RpdOutcomesResult(
        table="claims" if table == "claims" else "decisions",
        country_query=query,
        matched_countries=sorted({r.country for r in matching}),
        snapshot=file.snapshot if file else None,
        years=years,
        rows=page_rows,
        totals=None if every else _totals(matching, years, table, lang),
        total_matching=len(matching),
        returned_count=len(page_rows),
        truncated=truncated,
        acceptance_rate_formula=formula,
        notes=notes,
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=last.url,
            cached=was_cached,
            schema_name="irb.RpdOutcomesResult",
            as_of=_dt(file.last_modified if file else last.page_modified),
            freshness=pick(
                lang,
                "Updated by the IRB about six weeks after each quarter ends.",
                "Mis à jour par la CISR environ six semaines après la fin de chaque trimestre.",
            ),
            coverage=(
                pick(
                    lang,
                    "Claims referred to the Refugee Protection Division on or after "
                    "2012-12-15, by calendar year from 2013; no single-quarter counts are "
                    "published.",
                    "Demandes déférées à la Section de la protection des réfugiés à compter "
                    "du 2012-12-15, par année civile depuis 2013 ; aucun nombre par "
                    "trimestre n'est publié.",
                )
                if file is None
                else pick(
                    lang,
                    "Every decision rendered by the Refugee Protection Division since 2013 "
                    f"(not only claims referred from 2012-12-15), by calendar year, "
                    f"cumulative to snapshot {file.snapshot}; no single-quarter counts are "
                    "published.",
                    "Toutes les décisions rendues par la Section de la protection des "
                    "réfugiés depuis 2013 (et non seulement les demandes déférées à compter "
                    f"du 2012-12-15), par année civile, cumulatives jusqu'au trimestre "
                    f"{file.snapshot} ; aucun nombre par trimestre n'est publié.",
                )
            ),
            limits=limits,
            licence=(pick(lang, _TERMS_EN, _TERMS_FR) if table == "claims" else OGL_CANADA),
            commercial_use="not_allowed" if table == "claims" else "allowed",
            lang=lang,
        ),
    )
