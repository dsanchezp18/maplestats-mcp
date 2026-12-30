"""Client for Petrinex's public conventional volumetrics and infrastructure files.

Alberta and Saskatchewan oil and gas, from the documented public-data API (no login; see
constants.py for what was confirmed live on 2026-11-29): monthly volumes by reporting
facility, activity and product (a well, for production), and the nightly infrastructure
registers of facilities and wells. Each file is one download read whole under the shared 40
MB cap and scanned as a stream in the parsing pool; a call reads at most three months of
volumes and stops at a time ceiling, and `complete` and `provenance.limits` say so.

Terms: Petrinex's terms of use (https://www.petrinex.ca/terms) allow the material to be used,
reproduced, stored or transmitted for non-commercial purposes with Crown copyright
acknowledged, and ask for the Government of Alberta's consent first for commercial use. The
owner accepted them for this module; every result says so in provenance.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Callable
from datetime import UTC, date, datetime

from maplestats_mcp import config
from maplestats_mcp.modules.petrinex import constants, files
from maplestats_mcp.modules.petrinex.scan import (
    GROUPS,
    FacilityQuery,
    RowScan,
    Totals,
    VolumeQuery,
    VolumeScan,
    WellQuery,
    clean,
    scan_facilities,
    scan_volumes,
    scan_wells,
)
from maplestats_mcp.modules.petrinex.schemas import (
    FacilityList,
    FacilityRecord,
    FileRead,
    GroupTotal,
    InfraFileEntry,
    MonthRead,
    PetrinexFileList,
    ProductionSummary,
    ProductTotal,
    VolumeCoverage,
    VolumeRow,
    VolumesResult,
    WellList,
    WellRecord,
)
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.executor import run_parse
from maplestats_mcp.shared.fr_typography import fr_or_en, lang_error, truncation_note_lang
from maplestats_mcp.shared.i18n import fr_number
from maplestats_mcp.shared.licences import SOURCE_LICENCES, licence_in
from maplestats_mcp.shared.limits import fit_to_budget, join_limits
from maplestats_mcp.shared.models import Provenance

# Petrinex's terms are kept once, in shared/licences.py (English, and its French text under it).
_TERMS = SOURCE_LICENCES["petrinex"]
_CAVEAT_EN = (
    "Petrinex data are for non-commercial use with Crown copyright (Government of Alberta) "
    "acknowledged; commercial use needs the Government of Alberta's consent "
    "(https://www.petrinex.ca/terms)."
)
_CAVEAT_FR = (
    "Les données de Petrinex sont réservées à un usage non commercial, en mentionnant le "
    "droit d'auteur de la Couronne (gouvernement de l'Alberta) ; un usage commercial exige "
    "son consentement (https://www.petrinex.ca/terms)."
)
_SCOPE_EN = {
    "AB": (
        "Alberta's public volumetric file is conventional volumetrics only: it leaves out oil "
        "sands processing plants and waste plants, withholds facilities Petrinex protects "
        "(terminals, meter stations, pipelines, custom treaters, refineries, experimental "
        "and some gas test or drilling facilities), and masks some well IDs and volumes with "
        "***. Totals are what the public file holds, not Alberta's total production."
    ),
    "SK": (
        "Saskatchewan's public volumetric file leaves out waste plants and withholds the "
        "volumes of facilities Petrinex protects (Petrinex's learning aid lists terminals, "
        "meter stations, pipelines, custom treaters, refineries and storage facilities), and "
        "masks some well IDs and volumes with ***. Totals are what the public file holds, "
        "not Saskatchewan's total production."
    ),
}
_SCOPE_FR = {
    "AB": (
        "Le fichier public de volumétrie de l'Alberta ne couvre que la volumétrie classique : "
        "il exclut les usines de traitement des sables bitumineux et les installations de "
        "traitement des déchets, ne publie pas les volumes des installations que Petrinex "
        "protège (terminaux, stations de mesure, pipelines, traitement à façon, raffineries, "
        "installations expérimentales et certaines installations d'essai ou de forage) et "
        "masque par *** certains identifiants de puits et volumes. Les totaux sont ceux du "
        "fichier public, pas la production totale de l'Alberta."
    ),
    "SK": (
        "Le fichier public de volumétrie de la Saskatchewan exclut les installations de "
        "traitement des déchets et ne publie pas les volumes des installations que Petrinex "
        "protège (son aide-mémoire cite "
        "terminaux, stations de mesure, pipelines, traitement à façon, raffineries et "
        "installations de stockage) et masque par *** certains identifiants de puits et "
        "volumes. Les totaux sont ceux du fichier public, pas la production totale de la "
        "Saskatchewan."
    ),
}

_MONTH = re.compile(r"^(\d{4})[-/]?(\d{1,2})$")
_NON_ALNUM = re.compile(r"[^0-9A-Za-z]")
_UWI = re.compile(r"^([0-9A-Z]{3})(\d{2})(\d{2})(\d{3})(\d{2})W(\d)(\d{2})$")


def _say(lang: str, en: str, fr: str) -> str:
    return fr_or_en(lang, en, fr)


def _num(lang: str, value: int) -> str:
    return fr_number(value) if lang.lower().startswith("fr") else f"{value:,}"


def _today() -> date:
    return datetime.now(UTC).date()


def _clock() -> float:
    """Monotonic seconds; a test replaces it to make a month's read take as long as it likes."""
    return time.monotonic()


def _scan_seconds() -> float:
    """Seconds one call may spend on files: SCAN_MAX_SECONDS, 30 s under the tool timeout."""
    return min(constants.SCAN_MAX_SECONDS, max(5.0, config.get_tool_timeout_seconds() - 30.0))


def _provenance(
    *,
    lang: str,
    url: str,
    schema: str,
    cached: bool,
    as_of: datetime | None = None,
    freshness: tuple[str, str] | None = None,
    coverage: tuple[str, str] | None = None,
    limits: str | None = None,
) -> Provenance:
    """Provenance with Petrinex's terms (licence, commercial_use) and the reuse caveat."""
    provenance = make_provenance(
        source=constants.SOURCE,
        url=url,
        cached=cached,
        schema_name=f"petrinex.{schema}",
        as_of=as_of,
        freshness=_say(lang, *freshness) if freshness else None,
        coverage=_say(lang, *coverage) if coverage else None,
        limits=limits,
        licence=licence_in(_TERMS, lang),
        commercial_use="not_allowed",
        lang=lang,
    )
    provenance.caveats = [_say(lang, _CAVEAT_EN, _CAVEAT_FR)]
    return provenance


# --- arguments -----------------------------------------------------------------------------


def _jurisdiction(value: str, lang: str, *, both: bool = False) -> list[str]:
    """['AB'], ['SK'] or both, from 'AB', 'sk', 'Alberta', 'Saskatchewan' (and 'both')."""
    wanted = (value or "").strip().upper()
    names = {"ALBERTA": "AB", "SASKATCHEWAN": "SK"}
    wanted = names.get(wanted, wanted)
    if wanted in constants.JURISDICTIONS:
        return [wanted]
    if both and wanted in ("BOTH", "ALL", ""):
        return list(constants.JURISDICTIONS)
    raise lang_error(
        InvalidInput,
        lang,
        f"jurisdiction must be 'AB' or 'SK'{' or "both"' if both else ''}; got {value!r}. "
        "Petrinex's public data cover Alberta and Saskatchewan only.",
        f"jurisdiction doit être « AB » ou « SK »{' ou « both »' if both else ''} ; reçu "
        f"{value!r}. Les données publiques de Petrinex ne couvrent que l'Alberta et la "
        "Saskatchewan.",
    )


def _month(value: str, name: str, lang: str) -> str:
    """'YYYY-MM' from '2026-09', '2026/9' or '202609'."""
    match = _MONTH.match((value or "").strip())
    if match is None or not 1 <= int(match.group(2)) <= 12 or int(match.group(1)) < 2000:
        raise lang_error(
            InvalidInput,
            lang,
            f"{name} must be a production month such as '2026-09'; got {value!r}.",
            f"{name} doit être un mois de production comme « 2026-09 » ; reçu {value!r}.",
        )
    return f"{match.group(1)}-{int(match.group(2)):02d}"


def _next_month(month: str) -> str:
    year, number = int(month[:4]), int(month[5:])
    return f"{year + (number == 12)}-{number % 12 + 1:02d}"


def _months_between(first: str, last: str) -> list[str]:
    months = [first]
    while months[-1] < last:
        months.append(_next_month(months[-1]))
    return months


def _bounded(value: int, low: int, high: int, name: str, lang: str) -> int:
    if not low <= value <= high:
        raise lang_error(
            InvalidInput,
            lang,
            f"{name} must be between {low} and {high}; got {value}.",
            f"{name} doit être compris entre {low} et {high} ; reçu {value}.",
        )
    return value


def _text(value: str | None) -> str | None:
    return value.strip() if value and value.strip() else None


def _facility_id(value: str | None, lang: str = "en") -> str | None:
    """Upper case without spaces: 'abbt0051211', 'BT0051211' and '0051211' all end a facility ID.

    Shorter than the 7-character identifier ('51211') is refused: it ends the IDs of many
    facilities, and a total over them would merge their volumes without a word.
    """
    text = _NON_ALNUM.sub("", value or "").upper()
    if text and len(text) < constants.FACILITY_ID_MIN_CHARS:
        raise lang_error(
            InvalidInput,
            lang,
            f"facility_id {value!r} is too short to name a facility: give its full "
            f"{constants.FACILITY_ID_MIN_CHARS}-character identifier ('0051211') or its ID with "
            "type and province ('BT0051211', 'ABBT0051211'). To search by name, use "
            "facility_name (volumes) or query (petrinex_search_facilities).",
            f"facility_id {value!r} est trop court pour désigner une installation : donnez son "
            f"identifiant complet de {constants.FACILITY_ID_MIN_CHARS} caractères "
            "(« 0051211 ») ou son ID avec le type et la province (« BT0051211 », "
            "« ABBT0051211 »). Pour chercher par nom, utilisez facility_name (volumes) ou "
            "query (petrinex_search_facilities).",
        )
    return text or None


def _one_facility(ids: set[str], given: str | None, lang: str) -> None:
    """Refuse a facility_id that matched several facilities: rows and totals would merge them.

    Checked live 2026-11-29: 1,814 Alberta identifiers are shared by two IDs (0040001 is both
    ABBT0040001 and ABCS0040001).
    """
    if len(ids) < 2:
        return
    listed = sorted(ids)
    shown = ", ".join(listed[: constants.FACILITY_ID_LIST_MAX])
    more = len(listed) - constants.FACILITY_ID_LIST_MAX
    shown_fr = shown
    if more > 0:
        shown += f" and {more} more"
        shown_fr += f" et {more} autres"
    raise lang_error(
        InvalidInput,
        lang,
        f"facility_id {given!r} matches {len(ids)} different facilities ({shown}), so their "
        f"rows and totals would be merged. Give the full ID with province and type, e.g. "
        f"{listed[0]!r}.",
        f"facility_id {given!r} correspond à {len(ids)} installations différentes "
        f"({shown_fr}) ; leurs lignes et totaux seraient donc fusionnés. Donnez l'ID complet "
        f"avec la province et le type, par exemple {listed[0]!r}.",
    )


def _well_id(value: str | None) -> str | None:
    """A UWI as the files write it: '100/02-06-065-03W4/00' is '100020606503W400'."""
    text = _NON_ALNUM.sub("", value or "").upper()
    for prefix in ("ABWI", "SKWI"):
        text = text.removeprefix(prefix)
    return text or None


def _product(value: str | None) -> str | None:
    text = (value or "").strip()
    if not text:
        return None
    return constants.PRODUCT_ALIASES.get(text.lower(), text.upper())


def _date(value: str | None) -> date | None:
    text = (value or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _float(value: str | None) -> float | None:
    text = (value or "").strip()
    if not text or text == constants.MASK:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _flag(value: str | None) -> bool | None:
    return {"Y": True, "N": False}.get((value or "").strip().upper())


# --- which months --------------------------------------------------------------------------


async def _latest_month(jurisdiction: str, lang: str) -> tuple[str, bool]:
    """The newest published month: the first that exists, from last month back four months.

    A production month is published after it ends (checked 2026-11-29: 2026-10 was there and
    2026-11 was not), so the search starts at last month. Cached for a few hours.
    """

    async def fetch() -> str:
        month = _today().strftime("%Y-%m")
        for _ in range(5):
            month = _previous_month(month)
            if await files.month_exists(jurisdiction, month, context=_context(jurisdiction)):
                return month
        raise lang_error(
            NotFound,
            lang,
            f"petrinex: no volumetric file found for {jurisdiction} in the last five months; "
            f"see {constants.PUBLIC_DATA_URL}.",
            f"petrinex : aucun fichier de volumétrie trouvé pour {jurisdiction} dans les cinq "
            f"derniers mois ; voir {constants.PUBLIC_DATA_URL}.",
        )

    return await cached_fetch(f"petrinex:latest:{jurisdiction}", constants.PROBE_TTL_SECONDS, fetch)


def _previous_month(month: str) -> str:
    year, number = int(month[:4]), int(month[5:])
    return f"{year - (number == 1)}-{(number - 2) % 12 + 1:02d}"


def _context(jurisdiction: str) -> str:
    return f"petrinex {jurisdiction}"


async def _first_month(jurisdiction: str, latest: str, lang: str) -> str | None:
    """The oldest month: January of the year four before the newest month's, else the next."""

    async def fetch() -> str | None:
        year = int(latest[:4]) - 4
        for start in (f"{year}-01", f"{year + 1}-01"):
            if await files.month_exists(jurisdiction, start, context=_context(jurisdiction)):
                return start
        return None

    return (
        await cached_fetch(
            f"petrinex:first:{jurisdiction}:{latest[:4]}", constants.PROBE_TTL_SECONDS, fetch
        )
    )[0]


async def list_files(*, jurisdiction: str = "both", lang: str = "en") -> PetrinexFileList:
    chosen = _jurisdiction(jurisdiction, lang, both=True)
    coverage: list[VolumeCoverage] = []
    entries: list[InfraFileEntry] = []
    all_cached = True
    for code in chosen:
        latest, cached = await _latest_month(code, lang)
        first = await _first_month(code, latest, lang)
        all_cached = all_cached and cached
        coverage.append(
            VolumeCoverage(
                jurisdiction=code,  # type: ignore[arg-type]
                first_month=first,
                latest_month=latest,
                months=len(_months_between(first, latest)) if first else None,
                url_pattern=files.volume_url(code, "YYYY-MM"),
            )
        )
        for info in constants.INFRA_FILES:
            entries.append(
                InfraFileEntry(
                    jurisdiction=code,  # type: ignore[arg-type]
                    name=info.name,
                    url=files.infra_url(code, info.name),
                    title=_say(lang, info.title_en, info.title_fr),
                    read_by=info.read_by,
                    notes=_say(lang, info.note_en[code], info.note_fr[code]),
                )
            )
    notes = [
        _say(
            lang,
            "Every file is one download (a zip of a zip of a CSV; no range requests, no HEAD), "
            "read whole, so each call costs one download per file; volumetric months are "
            "never final (see the notes of the volume tools).",
            "Chaque fichier est un seul téléchargement (un zip d'un zip d'un CSV ; ni requêtes "
            "de plage ni HEAD), lu en entier : chaque appel coûte un téléchargement par "
            "fichier ; les mois de volumétrie ne sont jamais définitifs (voir les notes des "
            "outils de volumes).",
        ),
        _say(
            lang,
            "Not read by any tool: the AB-only NGL and marketable gas volumes by month "
            f"({constants.API_BASE}/AB/NGL/YYYY-MM/CSV, 3.3 MB zipped for 2026-09), XML copies "
            "of every file, and the static code reports under petrinex.gov.ab.ca/bbreports. "
            "British Columbia and Manitoba have code reports only, no volumes.",
            "Non lus par un outil : les volumes de LGN et de gaz commercialisable de l'AB seule "
            f"par mois ({constants.API_BASE}/AB/NGL/AAAA-MM/CSV, 3,3 Mo zippés pour 2026-09), "
            "les copies XML de chaque fichier et les rapports de codes statiques sous "
            "petrinex.gov.ab.ca/bbreports. La Colombie-Britannique et le Manitoba n'ont que "
            "des rapports de codes, aucun volume.",
        ),
    ]
    return PetrinexFileList(
        volumetrics=coverage,
        infrastructure=entries,
        window=_say(
            lang,
            "Volumetric files cover the current production year and the four before it "
            "(on 2026-11-29: 2022-01 answered, 2021-12 did not). Earlier years are not "
            "published here; Alberta's are available from the AER on request, for a fee.",
            "Les fichiers de volumétrie couvrent l'année de production en cours et les quatre "
            "précédentes (au 2026-11-29 : 2022-01 répondait, 2021-12 non). Les années "
            "antérieures ne sont pas publiées ici ; celles de l'Alberta sont offertes par "
            "l'AER sur demande, moyennant des frais.",
        ),
        checked_on=constants.CHECKED_ON,
        terms=licence_in(_TERMS, lang),
        notes=notes,
        provenance=_provenance(
            lang=lang,
            url=constants.PUBLIC_DATA_URL,
            schema="PetrinexFileList",
            cached=all_cached,
            freshness=(
                (
                    "The latest month is looked up live (a status check on the file, kept for "
                    "three hours); infrastructure sizes were read on 2026-11-29."
                ),
                (
                    "Le dernier mois est cherché en direct (un contrôle d'état du fichier, "
                    "gardé trois heures) ; les tailles des fichiers d'infrastructure datent "
                    "du 2026-11-29."
                ),
            ),
            coverage=(
                "Alberta and Saskatchewan public data from Petrinex's documented API; no login.",
                (
                    "Données publiques de l'Alberta et de la Saskatchewan de l'API documentée "
                    "de Petrinex ; sans connexion."
                ),
            ),
        ),
    )


# --- reading months ------------------------------------------------------------------------


async def _months_to_read(
    jurisdiction: str, first: str | None, last: str | None, lang: str
) -> list[str]:
    if first is None and last is None:
        latest, _ = await _latest_month(jurisdiction, lang)
        return [latest]
    start = _month(first, "from_month", lang) if first else None
    end = _month(last, "to_month", lang) if last else None
    if start is None:
        start = end
    if end is None:
        end = start
    assert start is not None and end is not None
    if start > end:
        raise lang_error(
            InvalidInput,
            lang,
            f"from_month {start} is after to_month {end}; swap them.",
            f"from_month {start} est postérieur à to_month {end} ; inversez-les.",
        )
    months = _months_between(start, end)
    if len(months) > constants.MAX_MONTHS:
        raise lang_error(
            InvalidInput,
            lang,
            f"{len(months)} months asked; one call reads at most {constants.MAX_MONTHS} (each "
            "is a download of 3 to 8 MB and half a million rows). Ask for a shorter range and "
            "repeat it for the rest.",
            f"{len(months)} mois demandés ; un appel en lit {constants.MAX_MONTHS} au plus "
            "(chacun est un téléchargement de 3 à 8 Mo et un demi-million de lignes). "
            "Demandez une période plus courte et répétez pour le reste.",
        )
    return months


def _reporting_open(month: str) -> bool:
    """True while the month after production, when operators first report, is running."""
    return _next_month(month) >= _today().strftime("%Y-%m")


class _MonthResult:
    def __init__(self, month: str, url: str, scan: VolumeScan, cached: bool) -> None:
        self.month = month
        self.url = url
        self.scan = scan
        self.cached = cached


def _too_slow(
    lang: str, jurisdiction: str, months: list[str], index: int, done: int, elapsed: float
) -> InvalidInput:
    """The refusal of a request that cannot finish in time: nothing is returned in part."""
    ceiling = _scan_seconds()
    return lang_error(
        InvalidInput,
        lang,
        f"{len(months)} months of {jurisdiction} volumes cannot be read within this "
        f"server's {ceiling:.0f}-second limit on one call: {done} month(s) took "
        f"{elapsed:.0f} s and {', '.join(months[index:])} were not read, so nothing is "
        "returned rather than totals over part of the period. Ask for at most "
        f"{done} month(s) per call; the files already read are kept for two "
        "hours, so repeating the call is faster. Filters do not shorten the read: "
        "each month's file is read whole.",
        f"{len(months)} mois de volumes de {jurisdiction} ne peuvent pas être lus dans "
        f"la limite de {ceiling:.0f} secondes de ce serveur par appel : {done} "
        f"mois ont pris {elapsed:.0f} s et {', '.join(months[index:])} n'ont pas été "
        "lus ; rien n'est donc renvoyé plutôt que des totaux sur une partie de la "
        f"période. Demandez au plus {done} mois par appel ; les fichiers déjà lus "
        "sont gardés deux heures, la répétition de l'appel sera donc plus rapide. Les "
        "filtres n'abrègent pas la lecture : le fichier de chaque mois est lu en "
        "entier.",
    )


async def _scan[**P, T](url: str, scanner: Callable[P, T], *args: P.args, **kwargs: P.kwargs) -> T:
    """Run a scanner in the parsing pool; a file whose zip proves damaged is dropped from the
    cache first, so the next call downloads it again instead of reading the same bad copy for
    two hours (the header check at download time cannot see damage further in)."""
    try:
        return await run_parse(scanner, *args, **kwargs)
    except files.CorruptDownload:
        files.forget(url)
        raise


async def _read_volume_months(
    jurisdiction: str, months: list[str], query: VolumeQuery, lang: str
) -> tuple[list[_MonthResult], list[str]]:
    """Read each month in turn, and refuse a request that cannot finish in time.

    Returns the months read and the months not published (a 404). Each download is bounded
    by the time left on the call, the first included: one that runs past it is cut off. Before
    each month after the first, the time the months read so far took, plus a quarter, is
    projected over the next one: if that would pass the ceiling, nothing is returned and
    InvalidInput says how many months fit. A result is never totals over part of the period
    asked for, apart from months Petrinex has not published, which are named in the result.
    Raises NotFound when none could be read.
    """
    started = _clock()
    ceiling = _scan_seconds()
    done: list[_MonthResult] = []
    missing: list[str] = []
    for index, month in enumerate(months):
        elapsed = _clock() - started
        left = ceiling - elapsed
        if done and (left <= 0 or elapsed + 1.25 * elapsed / len(done) > ceiling):
            raise _too_slow(lang, jurisdiction, months, index, len(done), elapsed)
        url = files.volume_url(jurisdiction, month)
        try:
            body, cached = await asyncio.wait_for(
                files.fetch_file(
                    url,
                    constants.VOLUME_COLUMNS,
                    context=_context(jurisdiction),
                    timeout=min(120.0, max(1.0, left)),
                ),
                timeout=max(left, 1.0),
            )
        except NotFound:
            missing.append(month)
            continue
        except TimeoutError:
            if done:
                raise _too_slow(
                    lang, jurisdiction, months, index, len(done), _clock() - started
                ) from None
            raise lang_error(
                UpstreamUnavailable,
                lang,
                f"{_context(jurisdiction)}: the file for {month} did not finish downloading "
                f"within this server's {ceiling:.0f}-second limit on one call; try again.",
                f"{_context(jurisdiction)} : le fichier de {month} n'a pas fini de se "
                f"télécharger dans la limite de {ceiling:.0f} secondes de ce serveur par "
                "appel ; réessayez.",
            ) from None
        scan = await _scan(
            url, scan_volumes, body, _context(jurisdiction), _next_month(month), query
        )
        done.append(_MonthResult(month, url, scan, cached))
    if not done and missing:
        raise lang_error(
            NotFound,
            lang,
            f"Petrinex has no volumetric file for {jurisdiction} {', '.join(missing)}. The "
            "public files cover the current production year and the four before it, up to "
            "last month's production at most; petrinex_list_files gives the months now "
            "available.",
            f"Petrinex n'a aucun fichier de volumétrie pour {jurisdiction} "
            f"{', '.join(missing)}. Les fichiers publics couvrent l'année de production en "
            "cours et les quatre précédentes, au plus jusqu'à la production du mois dernier ; "
            "petrinex_list_files donne les mois offerts actuellement.",
        )
    return done, missing


def _month_reads(jurisdiction: str, done: list[_MonthResult]) -> list[MonthRead]:
    return [
        MonthRead(
            jurisdiction=jurisdiction,  # type: ignore[arg-type]
            month=item.month,
            url=item.url,
            rows_in_file=item.scan.rows_in_file,
            rows_matched=item.scan.rows_matched,
            last_submission_date=_date(item.scan.last_submission),
            rows_updated_later=item.scan.updated_later,
            first_reporting_month_open=_reporting_open(item.month),
            cached=item.cached,
        )
        for item in done
    ]


def _add(target: Totals, total: Totals) -> None:
    target.rows += total.rows
    target.volume += total.volume
    target.masked += total.masked
    if total.has_energy:
        target.energy += total.energy
        target.has_energy = True


def _product_totals(done: list[_MonthResult]) -> list[ProductTotal]:
    """Totals by activity and product over the months read.

    An activity's volumes are added across months, except the inventories (opening and
    closing stocks: constants.STOCK_ACTIVITIES), which are listed month by month, since a
    stock added across months counts the same oil twice. Activities are never added to one
    another: production, receipts and dispositions describe the same volumes moving.
    """
    merged: dict[tuple[str, str, str | None], Totals] = {}
    for item in done:
        for (activity, product), total in item.scan.totals.items():
            month = item.month if activity in constants.STOCK_ACTIVITIES else None
            _add(merged.setdefault((activity, product, month), Totals()), total)
    rows = [
        ProductTotal(
            activity=activity,
            activity_name=constants.ACTIVITIES.get(activity),
            month=month,
            product=product,
            product_name=constants.PRODUCTS.get(product, (None, None))[1],
            unit=constants.PRODUCTS.get(product, (None, None))[0],
            volume=round(total.volume, 3),
            energy_gj=round(total.energy, 3) if total.has_energy else None,
            rows=total.rows,
            masked_rows=total.masked,
        )
        for (activity, product, month), total in merged.items()
    ]
    return sorted(rows, key=lambda t: (-t.rows, t.activity or "", t.product, t.month or ""))


def _totals_for_response(
    done: list[_MonthResult], lang: str
) -> tuple[list[ProductTotal], str | None]:
    """The totals that fit their share of the response, and a limit note when some did not."""
    every = _product_totals(done)
    shown = fit_to_budget(every, max_bytes=constants.TOTALS_RESPONSE_BYTES)
    if len(shown) == len(every):
        return shown, None
    return shown, _say(
        lang,
        f"Totals: {len(shown):,} of {len(every):,} (activity, product) totals fit the "
        "response, those with the most rows first; filter by activity, product or facility "
        "to see the rest.",
        f"Totaux : {_num(lang, len(shown))} totaux (activité, produit) sur "
        f"{_num(lang, len(every))} tiennent dans la réponse, ceux qui ont le plus de lignes "
        "d'abord ; filtrez par activité, produit ou installation pour voir le reste.",
    )


def _stock_note(lang: str, done: list[_MonthResult]) -> list[str]:
    """Says inventories are listed per month, when more than one month was read with any."""
    if len(done) < 2 or not any(
        activity in constants.STOCK_ACTIVITIES for item in done for activity, _ in item.scan.totals
    ):
        return []
    return [
        _say(
            lang,
            "Opening and closing inventories (INVOP, INVCL and their load-fluid and storage "
            "variants) are stocks, so they are listed one month at a time (month is set) and "
            "never added across months.",
            "Les inventaires d'ouverture et de clôture (INVOP, INVCL et leurs variantes de "
            "fluide de charge et de stockage) sont des stocks : ils sont listés mois par mois "
            "(month est renseigné) et jamais additionnés d'un mois à l'autre.",
        )
    ]


def _filters(**values: str | bool | None) -> dict[str, str]:
    """The filters the call used, as text (a true flag is 'true'; unset ones are left out)."""
    return {
        key: "true" if value is True else str(value)
        for key, value in values.items()
        if value not in (None, "", False)
    }


def _amendment_notes(lang: str, done: list[_MonthResult]) -> list[str]:
    """Plainly: no month is final, with the numbers of the files read."""
    total = sum(item.scan.rows_in_file for item in done)
    later = sum(item.scan.updated_later for item in done)
    newest = max((item.scan.last_submission or "" for item in done), default="")
    share = f"{100 * later / total:.1f}" if total else "0"
    notes = [
        _say(
            lang,
            "No month is final: Petrinex gives no closing date, operators can amend a "
            "production month after reporting it, and each row's submission date is its last "
            f"update. In the {len(done)} file(s) read, {later:,} of {total:,} rows ({share}%) "
            f"were last updated after the month following production, the newest on {newest}. "
            "The file for January 2022 still had rows last updated in October 2026 when "
            "checked on 2026-11-29. Treat recent months as provisional and read them again "
            "later.",
            "Aucun mois n'est définitif : Petrinex n'indique aucune date de clôture, les "
            "exploitants peuvent modifier un mois de production après l'avoir déclaré, et la "
            "date de soumission de chaque ligne est sa dernière mise à jour. Dans "
            f"{len(done)} fichier(s) lu(s), "
            f"{fr_number(later)} lignes sur {fr_number(total)} ({share.replace('.', ',')} %) "
            f"ont été mises à jour après le mois suivant la production, la plus récente le "
            f"{newest}. Le fichier de janvier 2022 contenait encore des lignes mises à jour "
            "en octobre 2026 au contrôle du 2026-11-29. Considérez les mois récents comme "
            "provisoires et relisez-les plus tard.",
        )
    ]
    open_months = [item.month for item in done if _reporting_open(item.month)]
    if open_months:
        notes.append(
            _say(
                lang,
                f"{', '.join(open_months)}: a recent month (the month after production has "
                "not ended): amendments are expected, so the figures will change.",
                f"{', '.join(open_months)} : un mois récent (le mois suivant la production "
                "n'est pas terminé) : des modifications sont attendues, les chiffres vont "
                "donc changer.",
            )
        )
    return notes


def _units_note(lang: str) -> str:
    return _say(
        lang,
        "Units: gas (GAS, CO2, N2, ACGAS...) in e3m3 (thousand cubic metres), liquids (OIL, "
        "WATER, COND, NGL mixes...) in m3, sulphur in tonnes; a few newer products have no "
        "unit in Petrinex's learning aid (unit is null). Energy is in GJ (Alberta gas rows). "
        "Volumes of different products are never added together.",
        "Unités : gaz (GAS, CO2, N2, ACGAS...) en e3m3 (milliers de mètres cubes), liquides "
        "(OIL, WATER, COND, mélanges de LGN...) en m3, soufre en tonnes ; quelques produits "
        "récents n'ont aucune unité dans l'aide-mémoire de Petrinex (unit est null). "
        "L'énergie est en GJ (lignes de gaz de l'Alberta). Les volumes de produits "
        "différents ne sont jamais additionnés.",
    )


# Checked live 2026-11-29 on Alberta 2026-10: gas summed over every activity was 119,245,959
# e3m3 against 12,271,694 e3m3 of production (activity PROD), because receipts, dispositions,
# fuel, flare and the rest report the same gas again at each facility it passes through.
_ALL_ACTIVITIES_EN = (
    "Each group adds every activity of the matched rows. Production, receipts, dispositions, "
    "inventories and the other activities describe the same volumes moving between "
    "facilities, so a group over several activities counts them more than once (the totals "
    "are listed per activity and do not). Filter activity (PROD for production at "
    "batteries) for a group that means something."
)
_ALL_ACTIVITIES_FR = (
    "Chaque groupe additionne toutes les activités des lignes retenues. Production, "
    "réceptions, dispositions, inventaires et les autres activités décrivent les mêmes "
    "volumes qui circulent entre installations : un groupe sur plusieurs activités les "
    "compte donc plus d'une fois (les totaux sont listés par activité et ne le font pas). "
    "Filtrez activity (PROD pour la production aux batteries) pour obtenir un groupe "
    "significatif."
)
_RANK_EN = (
    "Each row is one group and one product, ranked by volume in that product's own unit, so "
    "a water row can outrank an oil row and gas (e3m3) is ranked against liquids (m3). Pass "
    "product ('oil', 'gas') to rank groups on one product."
)
_RANK_FR = (
    "Chaque ligne est un groupe et un produit, classée selon le volume dans l'unité propre "
    "au produit : une ligne d'eau peut devancer une ligne de pétrole, et le gaz (e3m3) est "
    "classé avec les liquides (m3). Indiquez product (« oil », « gas ») pour classer les "
    "groupes sur un seul produit."
)


def _read_note(lang: str, done: list[_MonthResult], missing: list[str]) -> str:
    """What was read, in one sentence: the months, and any asked for that are not published."""
    months = ", ".join(item.month for item in done)
    unpublished = ", ".join(missing)
    return _say(
        lang,
        f"Read in full: {months}"
        + (
            f". Not published (HTTP 404), so not read and not in any total: {unpublished}"
            if missing
            else ""
        )
        + ".",
        f"Lus en entier : {months}"
        + (
            f". Non publiés (HTTP 404), donc non lus et absents de tout total : {unpublished}"
            if missing
            else ""
        )
        + ".",
    )


def _no_match_note(lang: str, done: list[_MonthResult], query: VolumeQuery) -> str:
    products: dict[str, int] = {}
    activities: dict[str, int] = {}
    for item in done:
        for key, count in item.scan.products_seen.items():
            products[key] = products.get(key, 0) + count
        for key, count in item.scan.activities_seen.items():
            activities[key] = activities.get(key, 0) + count
    top_products = ", ".join(sorted(k for k in products if k)[:40])
    top_activities = ", ".join(sorted(k for k in activities if k))
    return _say(
        lang,
        "No row matched. Facility, operator and well filters match text as published "
        f"(operator: a business associate ID or part of the name). Products in the files read: "
        f"{top_products}. Activities: {top_activities}.",
        "Aucune ligne ne correspond. Les filtres d'installation, d'exploitant et de puits "
        "comparent le texte tel que publié (exploitant : un identifiant d'associé d'affaires "
        f"ou une partie du nom). Produits des fichiers lus : {top_products}. Activités : "
        f"{top_activities}.",
    )


def _scan_notes(lang: str, done: list[_MonthResult], jurisdiction: str) -> list[str]:
    masked = sum(t.masked for item in done for t in item.scan.totals.values())
    blank = sum(item.scan.blank_volume_rows for item in done)
    unparsed = sum(item.scan.unparsed_volume_rows for item in done)
    no_product = sum(item.scan.rows_without_product for item in done)
    notes = [_say(lang, _SCOPE_EN[jurisdiction], _SCOPE_FR[jurisdiction])]
    if no_product:
        notes.append(
            _say(
                lang,
                f"{no_product:,} matched rows have no product (a shut-in well has an activity "
                "and a well but no product or volume); they are listed but not in any total.",
                f"{fr_number(no_product)} lignes retenues n'ont aucun produit (un puits fermé a "
                "une activité et un puits mais ni produit ni volume) ; elles sont listées mais "
                "ne figurent dans aucun total.",
            )
        )
    if masked or blank:
        notes.append(
            _say(
                lang,
                f"Of the matched volume rows, {masked:,} have a masked volume (***, not "
                f"summed) and {blank:,} a blank one (not reported, as for shut-in wells); "
                "neither is counted as zero.",
                f"Parmi les lignes de volume retenues, {fr_number(masked)} ont un volume "
                f"masqué (***, non additionné) et {fr_number(blank)} un volume vide (non "
                "déclaré, comme pour les puits fermés) ; aucune n'est comptée comme zéro.",
            )
        )
    if unparsed:
        notes.append(
            _say(
                lang,
                f"{unparsed:,} matched rows had a volume that is neither a number nor the "
                "mask and were left out of the sums.",
                f"{fr_number(unparsed)} lignes retenues avaient un volume ni numérique ni "
                "masqué et n'ont pas été additionnées.",
            )
        )
    return notes


# --- get_volumes ---------------------------------------------------------------------------


def _volume_row(jurisdiction: str, month: str, cells: list[str], ix: dict[str, int]) -> VolumeRow:
    def get(name: str) -> str:
        return cells[ix[name]]

    activity = clean(get("ActivityID"))
    product = clean(get("ProductID"))
    volume = get("Volume").strip()
    hours = get("Hours").strip()
    unit = constants.PRODUCTS.get(product or "", (None, None))[0] if product else None
    return VolumeRow(
        jurisdiction=jurisdiction,  # type: ignore[arg-type]
        month=get("ProductionMonth").strip() or month,
        row_kind="volume" if activity else "proration",
        facility_id=get("ReportingFacilityID").strip(),
        facility_name=clean(get("ReportingFacilityName")),
        facility_type=clean(get("ReportingFacilityType")),
        facility_subtype=clean(get("ReportingFacilitySubTypeDesc")),
        facility_location=clean(get("ReportingFacilityLocation")),
        operator_id=clean(get("OperatorBAID")),
        operator_name=clean(get("OperatorName")),
        activity=activity,
        product=product,
        unit=unit,
        from_to_id=clean(get("FromToID")),
        from_to_type=clean(get("FromToIDType")),
        volume=_float(volume) if activity else None,
        volume_masked=bool(activity) and volume == constants.MASK,
        energy_gj=_float(get("Energy")),
        hours=int(h) if (h := _float(hours)) is not None else None,
        hours_masked=hours == constants.MASK,
        injection_indicator=clean(get("CCICode")),
        proration_product=clean(get("ProrationProduct")),
        proration_factor=_float(get("ProrationFactor")),
        heat_mj_per_m3=_float(get("Heat")),
        submission_date=_date(get("SubmissionDate")),
    )


def _volume_query(
    *,
    facility_id: str | None,
    facility_name: str | None,
    facility_type: str | None,
    operator: str | None,
    product: str | None,
    activity: str | None,
    well: str | None,
    location: str | None,
    include_proration: bool = False,
    row_limit: int = 0,
    group_by: str | None = None,
    skip_stocks: bool = False,
    lang: str = "en",
) -> VolumeQuery:
    name = _text(facility_name)
    op = _text(operator)
    where = _text(location)
    return VolumeQuery(
        facility_id=_facility_id(facility_id, lang),
        facility_name=name.lower() if name else None,
        facility_type=(_text(facility_type) or "").upper() or None,
        operator=op,
        product=_product(product),
        activity=(_text(activity) or "").upper() or None,
        well=_well_id(well),
        location=where.upper() if where else None,
        include_proration=include_proration,
        row_limit=row_limit,
        group_by=group_by,
        skip_stocks=skip_stocks,
    )


def _as_of(done: list[_MonthResult]) -> datetime | None:
    newest = max((item.scan.last_submission or "" for item in done), default="")
    day = _date(newest)
    return datetime(day.year, day.month, day.day, tzinfo=UTC) if day else None


_FRESH = (
    (
        "Monthly files, published after AER's volumetric reporting deadline and regenerated "
        "when a facility's confidentiality or a UWI changes; kept for two hours here."
    ),
    (
        "Fichiers mensuels, publiés après l'échéance de déclaration volumétrique de l'AER et "
        "régénérés quand la confidentialité d'une installation ou un UWI change ; gardés "
        "deux heures ici."
    ),
)


async def get_volumes(
    *,
    jurisdiction: str = "AB",
    from_month: str | None = None,
    to_month: str | None = None,
    facility_id: str | None = None,
    facility_name: str | None = None,
    facility_type: str | None = None,
    operator: str | None = None,
    product: str | None = None,
    activity: str | None = None,
    well: str | None = None,
    location: str | None = None,
    include_proration: bool = False,
    limit: int = constants.ROWS_DEFAULT,
    lang: str = "en",
) -> VolumesResult:
    code = _jurisdiction(jurisdiction, lang)[0]
    _bounded(limit, 1, constants.ROWS_MAX, "limit", lang)
    _facility_id(facility_id, lang)  # refused here, before any request
    months = await _months_to_read(code, from_month, to_month, lang)
    per_month = max(1, limit // len(months))
    query = _volume_query(
        facility_id=facility_id,
        facility_name=facility_name,
        facility_type=facility_type,
        operator=operator,
        product=product,
        activity=activity,
        well=well,
        location=location,
        include_proration=include_proration,
        row_limit=per_month,
        lang=lang,
    )
    done, missing = await _read_volume_months(code, months, query, lang)
    _one_facility(set().union(*(item.scan.facility_ids for item in done)), facility_id, lang)

    rows, cut_note = _fit_fairly(
        [
            [_volume_row(code, item.month, cells, item.scan.columns) for cells in item.scan.kept]
            for item in done
        ],
        [item.month for item in done],
        limit,
        lang,
    )
    totals, totals_note = _totals_for_response(done, lang)
    matched = sum(item.scan.rows_matched for item in done)
    notes = _amendment_notes(lang, done) + _scan_notes(lang, done, code)
    notes.append(_units_note(lang))
    notes.extend(_stock_note(lang, done))
    proration = sum(item.scan.proration_rows for item in done)
    if proration and not include_proration:
        notes.append(
            _say(
                lang,
                f"{proration:,} rows of the files read are batteries' proration factors (no "
                "activity, no volume); include_proration=true returns them.",
                f"{fr_number(proration)} lignes des fichiers lus sont des facteurs de "
                "répartition de batteries (sans activité ni volume) ; include_proration=true "
                "les renvoie.",
            )
        )
    if matched == 0:
        notes.append(_no_match_note(lang, done, query))
    notes.append(_read_note(lang, done, missing))
    complete = not missing
    limit_note = truncation_note_lang(
        lang,
        returned=len(rows),
        total=matched,
        order="first",
        how_to_get_more="narrow the filters or the months, or use petrinex_summarize_production "
        "for totals",
        how_to_get_more_fr="restreignez les filtres ou les mois, ou utilisez "
        "petrinex_summarize_production pour les totaux",
    )
    return VolumesResult(
        jurisdiction=code,  # type: ignore[arg-type]
        filters=_filters(
            from_month=from_month,
            to_month=to_month,
            facility_id=facility_id,
            facility_name=facility_name,
            facility_type=facility_type,
            operator=operator,
            product=product,
            activity=activity,
            well=well,
            location=location,
            include_proration=include_proration,
        ),
        months=_month_reads(code, done),
        rows=rows,
        rows_matched=matched,
        rows_returned=len(rows),
        totals=totals,
        complete=complete,
        notes=notes,
        provenance=_provenance(
            lang=lang,
            url=done[0].url,
            schema="VolumesResult",
            cached=all(item.cached for item in done),
            as_of=_as_of(done),
            freshness=_FRESH,
            coverage=(
                f"{code} conventional volumetrics for {', '.join(i.month for i in done)}.",
                (
                    f"Volumétrie classique de la province {code} pour "
                    f"{', '.join(i.month for i in done)}."
                ),
            ),
            limits=join_limits(
                limit_note,
                cut_note,
                totals_note,
                _say(
                    lang,
                    f"{len(done)} file(s) read whole, one download each.",
                    f"{len(done)} fichier(s) lu(s) en entier, un téléchargement chacun.",
                ),
            ),
        ),
    )


# --- summarize_production ------------------------------------------------------------------


async def summarize_production(
    *,
    jurisdiction: str = "AB",
    from_month: str | None = None,
    to_month: str | None = None,
    group_by: str = "product",
    activity: str | None = "PROD",
    facility_id: str | None = None,
    facility_name: str | None = None,
    facility_type: str | None = None,
    operator: str | None = None,
    product: str | None = None,
    well: str | None = None,
    location: str | None = None,
    limit: int = constants.GROUPS_DEFAULT,
    lang: str = "en",
) -> ProductionSummary:
    code = _jurisdiction(jurisdiction, lang)[0]
    _bounded(limit, 1, constants.GROUPS_MAX, "limit", lang)
    _facility_id(facility_id, lang)  # refused here, before any request
    by = (group_by or "").strip().lower()
    if by not in GROUPS:
        raise lang_error(
            InvalidInput,
            lang,
            f"group_by must be one of {list(GROUPS)}; got {group_by!r}.",
            f"group_by doit être l'un de {list(GROUPS)} ; reçu {group_by!r}.",
        )
    every_activity = (activity or "").strip().upper() in ("", "ALL", "ANY", "*")
    months = await _months_to_read(code, from_month, to_month, lang)
    query = _volume_query(
        facility_id=facility_id,
        facility_name=facility_name,
        facility_type=facility_type,
        operator=operator,
        product=product,
        activity=None if every_activity else activity,
        well=well,
        location=location,
        group_by=by,
        skip_stocks=len(months) > 1,
        lang=lang,
    )
    done, missing = await _read_volume_months(code, months, query, lang)
    _one_facility(set().union(*(item.scan.facility_ids for item in done)), facility_id, lang)

    merged: dict[tuple[str, str], Totals] = {}
    names: dict[str, str | None] = {}
    for item in done:
        for key, total in item.scan.groups.items():
            _add(merged.setdefault(key, Totals()), total)
        for key, name in item.scan.group_names.items():
            names.setdefault(key, name)
    ranked = sorted(merged.items(), key=lambda kv: (-kv[1].volume, kv[0]))
    groups = [
        GroupTotal(
            group=key,
            group_name=names.get(key),
            product=product_code,
            product_name=constants.PRODUCTS.get(product_code, (None, None))[1],
            unit=constants.PRODUCTS.get(product_code, (None, None))[0],
            volume=round(total.volume, 3),
            energy_gj=round(total.energy, 3) if total.has_energy else None,
            rows=total.rows,
            masked_rows=total.masked,
        )
        for (key, product_code), total in ranked[:limit]
    ]
    matched = sum(item.scan.rows_matched for item in done)
    totals, totals_note = _totals_for_response(done, lang)
    notes = _amendment_notes(lang, done) + _scan_notes(lang, done, code)
    notes.append(_units_note(lang))
    notes.extend(_stock_note(lang, done))
    skipped = sum(item.scan.stock_rows_skipped for item in done)
    if skipped:
        notes.append(
            _say(
                lang,
                f"{skipped:,} matched inventory rows (opening and closing stocks) are left out "
                "of the groups because more than one month was read and a stock is never "
                "added across months; read one month to rank them.",
                f"{fr_number(skipped)} lignes d'inventaire retenues (stocks d'ouverture et de "
                "clôture) sont exclues des groupes parce que plusieurs mois ont été lus et "
                "qu'un stock ne s'additionne jamais d'un mois à l'autre ; lisez un seul mois "
                "pour les classer.",
            )
        )
    if matched and every_activity and by != "activity":
        notes.append(_say(lang, _ALL_ACTIVITIES_EN, _ALL_ACTIVITIES_FR))
    if by != "product" and not (product or "").strip():
        notes.append(_say(lang, _RANK_EN, _RANK_FR))
    if not every_activity and (activity or "").strip().upper() == "PROD":
        notes.append(
            _say(
                lang,
                "activity PROD is production reported by batteries and gathering systems; "
                "receipts, dispositions, inventories and gas plant processing describe the "
                "same volumes moving between facilities and are not added to it. Pass "
                "activity='ALL' to sum every activity (rarely meaningful).",
                "L'activité PROD est la production déclarée par les batteries et les réseaux "
                "de collecte ; réceptions, dispositions, inventaires et traitement en usine "
                "décrivent les mêmes volumes qui circulent entre installations et ne s'y "
                "ajoutent pas. Passez activity='ALL' pour additionner toutes les activités "
                "(rarement utile).",
            )
        )
    if matched == 0:
        notes.append(_no_match_note(lang, done, query))
    notes.append(_read_note(lang, done, missing))
    limit_note = truncation_note_lang(
        lang,
        returned=len(groups),
        total=len(ranked),
        unit="groups",
        unit_fr="groupes",
        order="top",
        how_to_get_more="raise limit or add filters",
        how_to_get_more_fr="augmentez limit ou ajoutez des filtres",
    )
    return ProductionSummary(
        jurisdiction=code,  # type: ignore[arg-type]
        group_by=by,
        activity=None if every_activity else (activity or "").strip().upper(),
        filters=_filters(
            from_month=from_month,
            to_month=to_month,
            facility_id=facility_id,
            facility_name=facility_name,
            facility_type=facility_type,
            operator=operator,
            product=product,
            well=well,
            location=location,
        ),
        months=_month_reads(code, done),
        groups=groups,
        groups_total=len(ranked),
        totals=totals,
        complete=not missing,
        notes=notes,
        provenance=_provenance(
            lang=lang,
            url=done[0].url,
            schema="ProductionSummary",
            cached=all(item.cached for item in done),
            as_of=_as_of(done),
            freshness=_FRESH,
            coverage=(
                f"{code} conventional volumetrics for {', '.join(i.month for i in done)}.",
                (
                    f"Volumétrie classique de la province {code} pour "
                    f"{', '.join(i.month for i in done)}."
                ),
            ),
            limits=join_limits(
                limit_note,
                totals_note,
                _say(
                    lang,
                    f"{len(done)} file(s) read whole, one download each.",
                    f"{len(done)} fichier(s) lu(s) en entier, un téléchargement chacun.",
                ),
            ),
        ),
    )


# --- infrastructure ------------------------------------------------------------------------

_FRESH_INFRA = (
    "Rebuilt nightly by Petrinex and available the next morning; kept for two hours here.",
    "Reconstruit chaque nuit par Petrinex et offert le lendemain matin ; gardé deux heures ici.",
)
_SCOPE_EN_INFRA = (
    "The current state of every facility in Petrinex's register on the file date (the file "
    "has no date of its own; it is rebuilt nightly). Alberta waste locations are not in it. "
    "Facility, licence and operator fields are as published; 25 of the file's 43 columns are "
    "returned."
)
_SCOPE_FR_INFRA = (
    "L'état actuel de chaque installation du registre de Petrinex à la date du fichier (le "
    "fichier n'a pas de date propre ; il est reconstruit chaque nuit). Les sites de déchets "
    "de l'Alberta n'y figurent pas. Les champs d'installation, de licence et d'exploitant "
    "sont tels que publiés ; 25 des 43 colonnes du fichier sont renvoyées."
)


def _shares(available: list[int], limit: int) -> list[int]:
    """How many rows each group gives to a limit shared evenly between them.

    A group with fewer rows than its share gives the rest to the others, so the limit is used
    whenever the rows exist. Without this, the first province's rows filled the limit and the
    second's never appeared (live 2026-11-29: 25 Alberta facilities, no Saskatchewan one, for
    jurisdiction "both").
    """
    shares = [0] * len(available)
    open_ = [i for i, count in enumerate(available) if count > 0]
    left = limit
    while left > 0 and open_:
        each = max(1, left // len(open_))
        for i in list(open_):
            take = min(each, available[i] - shares[i], left)
            shares[i] += take
            left -= take
            if shares[i] == available[i]:
                open_.remove(i)
    return shares


def _fit_fairly[T](
    groups: list[list[T]], names: list[str], limit: int, lang: str
) -> tuple[list[T], str | None]:
    """Up to `limit` rows shared evenly between the groups (provinces or months), cut to the
    rows budget so that the cut falls on every group alike.

    fit_to_budget keeps a prefix, which with the groups one after the other would cut the
    last province or the later months first. The rows are put in rounds (one of each group in
    turn) before the cut and come back group by group. The note, when the budget cut any
    row, says how many each group kept of its share.
    """
    chosen = [rows[:n] for rows, n in zip(groups, _shares([len(g) for g in groups], limit))]
    rounds: list[tuple[int, T]] = []
    for position in range(max((len(rows) for rows in chosen), default=0)):
        rounds.extend((i, rows[position]) for i, rows in enumerate(chosen) if position < len(rows))
    kept = fit_to_budget([row for _, row in rounds], max_bytes=constants.ROWS_RESPONSE_BYTES)
    counts = [0] * len(chosen)
    for i, _ in rounds[: len(kept)]:
        counts[i] += 1
    rows = [row for group, n in zip(chosen, counts) for row in group[:n]]
    if len(rows) == sum(len(group) for group in chosen):
        return rows, None
    detail = ", ".join(
        f"{name} {_num(lang, n)} of {_num(lang, len(group))}"
        for name, n, group in zip(names, counts, chosen)
    )
    return rows, _say(
        lang,
        f"The response size limit cut the rows: kept {detail} (each group is cut alike).",
        f"La limite de taille de la réponse a coupé des lignes : conservé "
        f"{detail.replace(' of ', ' sur ')} (chaque groupe est coupé de la même façon).",
    )


def _shared_limit_note(lang: str, provinces: int, matched: int, limit: int) -> list[str]:
    """Says the limit is shared when two provinces were read and the rows were cut."""
    if provinces < 2 or matched <= limit:
        return []
    return [
        _say(
            lang,
            "With both provinces the limit is shared between them, each giving its first rows; "
            "jurisdiction 'AB' or 'SK' reads one province and returns up to the whole limit "
            "from it.",
            "Avec les deux provinces, la limite est partagée entre elles, chacune donnant ses "
            "premières lignes ; jurisdiction « AB » ou « SK » ne lit qu'une province et en "
            "renvoie jusqu'à la limite entière.",
        )
    ]


# One register read for one jurisdiction: (code, url, scan, cached).
type InfraRead = tuple[str, str, RowScan, bool]


async def _read_infra[Q](
    codes: list[str],
    name: str,
    required: tuple[str, ...],
    scanner: Callable[[bytes, str, Q], RowScan],
    query: Q,
    lang: str,
) -> list[InfraRead]:
    """Download and scan one register for each jurisdiction, one after the other."""
    done: list[InfraRead] = []
    for code in codes:
        url = files.infra_url(code, name)
        try:
            body, cached = await files.fetch_file(
                url, required, context=_context(code), timeout=120.0
            )
        except NotFound as exc:
            raise lang_error(
                UpstreamError,
                lang,
                f"petrinex {code}: {url} answered 404, so the {name} file is not where "
                "Petrinex's documentation puts it; the API may have changed.",
                f"petrinex {code} : {url} a répondu 404 ; le fichier {name} n'est donc pas où "
                "la documentation de Petrinex le place ; l'API a peut-être changé.",
            ) from exc
        scan = await _scan(url, scanner, body, _context(code), query)
        done.append((code, url, scan, cached))
    return done


def _file_reads(done: list[InfraRead], name: str) -> list[FileRead]:
    return [
        FileRead(
            jurisdiction=code,  # type: ignore[arg-type]
            name=name,
            url=url,
            rows_in_file=scan.rows_in_file,
            cached=cached,
        )
        for code, url, scan, cached in done
    ]


def _cell(row: dict[str, str], key: str) -> str | None:
    return clean(row.get(key, ""))


def _facility_record(code: str, row: dict[str, str]) -> FacilityRecord:
    kind = _cell(row, "FacilityType")
    return FacilityRecord(
        jurisdiction=code,  # type: ignore[arg-type]
        facility_id=row.get("FacilityID", "").strip(),
        facility_type=kind,
        facility_type_name=constants.FACILITY_TYPES.get(kind or ""),
        subtype=_cell(row, "FacilitySubType"),
        subtype_description=_cell(row, "FacilitySubTypeDesc"),
        name=_cell(row, "FacilityName"),
        location=_cell(row, "FacilityLocation"),
        operational_status=_cell(row, "FacilityOperationalStatus"),
        operational_status_date=_date(row.get("FacilityOperationalStatusDate")),
        start_date=_date(row.get("FacilityStartDate")),
        licence_type=_cell(row, "LicenceType"),
        licence_number=_cell(row, "LicenceNumber"),
        licence_status=_cell(row, "FacilityLicenceStatus"),
        licence_issue_date=_date(row.get("LicenceIssueDate")),
        licensee_id=_cell(row, "LicenseeBAID"),
        licensee_name=_cell(row, "LicenseeName"),
        operator_id=_cell(row, "OperatorBAID"),
        operator_name=_cell(row, "OperatorName"),
        operator_start_date=_date(row.get("OperatorStartDate")),
        experimental_confidential=_flag(row.get("ExperimentalConfidential")),
        orphan_well_flag=_flag(row.get("OrphanWellFlg")),
        tier_aggregate_id=_cell(row, "TierAggregateID"),
        tier_aggregate_person_responsible=_cell(row, "TierAggregatePR"),
        max_approved_raw_gas_rate=_float(row.get("MaxApprovedRawGasRate")),
        max_approved_sulphur_inlet_rate=_float(row.get("MaxApprovedSulphurInletRate")),
    )


async def search_facilities(
    *,
    jurisdiction: str = "both",
    query: str | None = None,
    facility_id: str | None = None,
    facility_type: str | None = None,
    operator: str | None = None,
    status: str | None = None,
    location: str | None = None,
    limit: int = constants.SEARCH_DEFAULT,
    lang: str = "en",
) -> FacilityList:
    codes = _jurisdiction(jurisdiction, lang, both=True)
    _bounded(limit, 1, constants.SEARCH_MAX, "limit", lang)
    name = _text(query)
    op = _text(operator)
    where = _text(location)
    q = FacilityQuery(
        name=name.lower() if name else None,
        facility_id=_facility_id(facility_id, lang),
        facility_type=(_text(facility_type) or "").upper() or None,
        operator=op,
        status=(_text(status) or "").upper() or None,
        location=where.upper() if where else None,
        row_limit=limit,
    )
    done = await _read_infra(
        codes, constants.FACILITY_FILE, constants.FACILITY_COLUMNS, scan_facilities, q, lang
    )
    rows, cut_note = _fit_fairly(
        [[_facility_record(code, row) for row in scan.kept] for code, _u, scan, _k in done],
        [code for code, _u, _s, _k in done],
        limit,
        lang,
    )
    matched = sum(scan.rows_matched for _c, _u, scan, _k in done)
    notes = [
        _say(lang, _SCOPE_EN_INFRA, _SCOPE_FR_INFRA),
        *_shared_limit_note(lang, len(done), matched, limit),
    ]
    if matched == 0:
        types: dict[str, int] = {}
        statuses: dict[str, int] = {}
        for _c, _u, scan, _k in done:
            for key, count in scan.seen.get("FacilityType", {}).items():
                types[key] = types.get(key, 0) + count
            for key, count in scan.seen.get("FacilityOperationalStatus", {}).items():
                statuses[key] = statuses.get(key, 0) + count
        notes.append(
            _say(
                lang,
                "No facility matched. query matches part of the name, operator an ID or part "
                f"of a name, facility_id the end of the ID. Types in the files: "
                f"{', '.join(sorted(k for k in types if k))}; operational statuses: "
                f"{', '.join(sorted(k for k in statuses if k))}.",
                "Aucune installation ne correspond. query cherche une partie du nom, operator "
                "un identifiant ou une partie du nom, facility_id la fin de l'identifiant. "
                f"Types des fichiers : {', '.join(sorted(k for k in types if k))} ; statuts "
                f"opérationnels : {', '.join(sorted(k for k in statuses if k))}.",
            )
        )
    limit_note = truncation_note_lang(
        lang,
        returned=len(rows),
        total=matched,
        order="first",
        how_to_get_more="add filters or raise limit",
        how_to_get_more_fr="ajoutez des filtres ou augmentez limit",
    )
    return FacilityList(
        filters=_filters(
            query=query,
            facility_id=facility_id,
            facility_type=facility_type,
            operator=operator,
            status=status,
            location=location,
        ),
        rows=rows,
        rows_matched=matched,
        rows_returned=len(rows),
        files=_file_reads(done, constants.FACILITY_FILE),
        notes=notes,
        provenance=_provenance(
            lang=lang,
            url=done[0][1],
            schema="FacilityList",
            cached=all(cached for _c, _u, _s, cached in done),
            freshness=_FRESH_INFRA,
            limits=join_limits(
                limit_note,
                cut_note,
                _say(
                    lang,
                    f"{len(done)} file(s) read whole, one download each.",
                    f"{len(done)} fichier(s) lu(s) en entier, un téléchargement chacun.",
                ),
            ),
        ),
    )


def _uwi(identifier: str | None) -> str | None:
    """'100/01-01-008-16W4/00' from '100010100816W400'; None when it is not that shape."""
    match = _UWI.match((identifier or "").strip().upper())
    if match is None:
        return None
    a, b, c, d, e, f, g = match.groups()
    return f"{a}/{b}-{c}-{d}-{e}W{f}/{g}"


def _well_record(code: str, row: dict[str, str]) -> WellRecord:
    identifier = _cell(row, "WellIdentifier")
    return WellRecord(
        jurisdiction=code,  # type: ignore[arg-type]
        well_id=row.get("WellID", "").strip(),
        uwi=_uwi(identifier),
        well_name=_cell(row, "WellName"),
        legal_subdivision=_cell(row, "WellLegalSubdivision"),
        section=_cell(row, "WellSection"),
        township=_cell(row, "WellTownship"),
        range=_cell(row, "WellRange"),
        meridian=_cell(row, "WellMeridian"),
        status_fluid=_cell(row, "WellStatusFluid"),
        status_mode=_cell(row, "WellStatusMode"),
        status_type=_cell(row, "WellStatusType"),
        status_structure=_cell(row, "WellStatusStructure"),
        status_start_date=_date(row.get("WellStatusStartDate")),
        facility_id=_cell(row, "LinkedFacilityID"),
        facility_type=_cell(row, "LinkedFacilityType"),
        facility_name=_cell(row, "LinkedFacilityName"),
        facility_subtype=_cell(row, "LinkedFacilitySubTypeDesc"),
        linked_start_date=_date(row.get("LinkedStartDate")),
        operator_id=_cell(row, "LinkedFacilityOperatorBAID"),
        operator_name=_cell(row, "LinkedFacilityOperatorName"),
    )


async def search_wells(
    *,
    jurisdiction: str = "both",
    well: str | None = None,
    query: str | None = None,
    facility_id: str | None = None,
    operator: str | None = None,
    status_fluid: str | None = None,
    status_mode: str | None = None,
    limit: int = constants.SEARCH_DEFAULT,
    lang: str = "en",
) -> WellList:
    codes = _jurisdiction(jurisdiction, lang, both=True)
    _bounded(limit, 1, constants.SEARCH_MAX, "limit", lang)
    name = _text(query)
    op = _text(operator)
    if name and codes == ["SK"]:
        raise lang_error(
            InvalidInput,
            lang,
            "query matches the well name, and Saskatchewan's file leaves it blank: search SK "
            "by operator, facility_id or well (the UWI).",
            "query cherche dans le nom du puits, vide dans le fichier de la Saskatchewan : "
            "cherchez en SK par operator, facility_id ou well (l'UWI).",
        )
    q = WellQuery(
        well=_well_id(well),
        name=name.lower() if name else None,
        facility_id=_facility_id(facility_id, lang),
        operator=op,
        fluid=(_text(status_fluid) or "").upper() or None,
        mode=(_text(status_mode) or "").upper() or None,
        row_limit=limit,
    )
    done = await _read_infra(
        codes, constants.WELL_LINK_FILE, constants.WELL_LINK_COLUMNS, scan_wells, q, lang
    )
    _one_facility(set().union(*(scan.ids for _c, _u, scan, _k in done)), facility_id, lang)
    rows, cut_note = _fit_fairly(
        [[_well_record(code, row) for row in scan.kept] for code, _u, scan, _k in done],
        [code for code, _u, _s, _k in done],
        limit,
        lang,
    )
    matched = sum(scan.rows_matched for _c, _u, scan, _k in done)
    distinct: set[str] = set()
    for _c, _u, scan, _k in done:
        distinct |= scan.distinct
    notes = [
        _say(
            lang,
            "One row per well and linked facility, so a well can appear on several rows; "
            "rows_matched counts rows and wells_matched distinct wells. Status fields are "
            "Petrinex's well status (fluid, mode, type, structure) as published. Only "
            "Alberta's file gives a well name (Saskatchewan's column is blank). Petrinex's "
            "fuller well file (spud and drilling dates, depths, field and pool, licensee) is "
            "not read: Alberta's is 66.8 MB zipped, over this server's 40 MB file cap (see "
            "petrinex_list_files).",
            "Une ligne par puits et installation liée : un puits peut figurer sur plusieurs "
            "lignes ; rows_matched compte les lignes et wells_matched les puits distincts. "
            "Les champs de statut sont ceux de Petrinex (fluide, mode, type, structure) tels "
            "que publiés. Seul le fichier de l'Alberta donne un nom de puits (la colonne de la "
            "Saskatchewan est vide). Le fichier détaillé des puits de Petrinex (dates de "
            "forage, profondeurs, champ et réservoir, titulaire) n'est pas lu : celui de "
            "l'Alberta fait 66,8 Mo zippés, au-delà de la limite de 40 Mo de ce serveur (voir "
            "petrinex_list_files).",
        ),
        *_shared_limit_note(lang, len(done), matched, limit),
    ]
    if matched == 0:
        fluids: dict[str, int] = {}
        modes: dict[str, int] = {}
        for _c, _u, scan, _k in done:
            for key, count in scan.seen.get("WellStatusFluid", {}).items():
                fluids[key] = fluids.get(key, 0) + count
            for key, count in scan.seen.get("WellStatusMode", {}).items():
                modes[key] = modes.get(key, 0) + count
        notes.append(
            _say(
                lang,
                "No well matched. query searches Alberta's well names only; otherwise use "
                "operator, facility_id or well. well is a UWI ('100/01-01-008-16W4/00', or its start) or "
                "the file's digits; facility_id the end of a facility ID. Status fluids in "
                f"the files: {', '.join(sorted(k for k in fluids if k))}; modes: "
                f"{', '.join(sorted(k for k in modes if k))}.",
                "Aucun puits ne correspond. query ne cherche que dans les noms de puits de "
                "l'Alberta ; sinon, utilisez operator, facility_id ou well. well est un UWI (« 100/01-01-008-16W4/00 », ou "
                "son début) ou les chiffres du fichier ; facility_id la fin d'un identifiant "
                f"d'installation. Fluides de statut des fichiers : "
                f"{', '.join(sorted(k for k in fluids if k))} ; modes : "
                f"{', '.join(sorted(k for k in modes if k))}.",
            )
        )
    limit_note = truncation_note_lang(
        lang,
        returned=len(rows),
        total=matched,
        order="first",
        how_to_get_more="add filters or raise limit",
        how_to_get_more_fr="ajoutez des filtres ou augmentez limit",
    )
    return WellList(
        filters=_filters(
            jurisdiction=jurisdiction if jurisdiction not in ("both",) else None,
            well=well,
            query=query,
            facility_id=facility_id,
            operator=operator,
            status_fluid=status_fluid,
            status_mode=status_mode,
        ),
        rows=rows,
        rows_matched=matched,
        wells_matched=len(distinct),
        rows_returned=len(rows),
        files=_file_reads(done, constants.WELL_LINK_FILE),
        notes=notes,
        provenance=_provenance(
            lang=lang,
            url=done[0][1],
            schema="WellList",
            cached=all(cached for _c, _u, _s, cached in done),
            freshness=_FRESH_INFRA,
            limits=join_limits(
                limit_note,
                cut_note,
                _say(
                    lang,
                    f"{len(done)} file(s) read whole, one download each.",
                    f"{len(done)} fichier(s) lu(s) en entier, un téléchargement chacun.",
                ),
            ),
        ),
    )
