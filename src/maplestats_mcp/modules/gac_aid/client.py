"""Client for Global Affairs Canada's IATI activity files (the Project Browser's data).

Checked live 2026-11-28 (see parse.py for the elements of an activity):

- six files, IATI 2.03, UTF-8 with a byte-order mark, `text/xml`, 9.6 to 29.7 MB, gzipped
  by the host to about a third; `Last-Modified` the day before, `generated-datetime` on
  the root. Each holds one activity status: 2 implementation (1,855), 3 finalisation
  (815), 4 closed (four files split by end date, 6,226). No identifier is in two files.
- A path that does not exist answers HTTP 404 with an IIS error page; the host has no
  robots.txt. An outage page with HTTP 200 would not parse as `iati-activities`: it is
  raised as an upstream error and never cached.

How amounts are read, and why:

- Commitments (transaction type 2) and disbursements (type 3) are different measures of
  the same money and are never added together; every figure names its type.
- Every amount is in the activity's default currency (CAD on all 8,896) at the
  transaction's value date, which equals the transaction date on every transaction.
  Amounts in another currency would be left out of the sums and counted in a note.
- A project's recipient countries and regions carry percentages that together add up to
  100, and so do its sectors. The amount attributed to one country, region or sector is
  the project amount times its percentage, so totals by country or by sector add up to
  the total and count nothing twice. A project that lists several without percentages
  (none today) is split in equal parts and the result says so.
- A year is the fiscal year (April 1 to March 31) of the transaction date by default, or
  the calendar year; transactions GAC dates 1900-01-01 (52) have no year. With a year
  window a project is counted only if it has a commitment or disbursement dated in it:
  the project filters (country, sector, dates) say which projects match, the window says
  which of their transactions are summed, and a project with none is no project of it.
- Totals mean the same in both tools: `commitment` and `disbursement` are the matching
  projects in full, and `attributed_*` the share under a country, region or sector filter
  (what the rows of a summary add up to).
"""

from __future__ import annotations

import asyncio
import json
import re
import weakref
from collections.abc import Iterable
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any, NamedTuple

from maplestats_mcp.modules.gac_aid import constants, parse
from maplestats_mcp.modules.gac_aid.schemas import (
    GacAidBudget,
    GacAidFile,
    GacAidLocation,
    GacAidMarker,
    GacAidOrganisation,
    GacAidProject,
    GacAidProjectRow,
    GacAidResultText,
    GacAidSearchResult,
    GacAidShare,
    GacAidSummary,
    GacAidSummaryRow,
    GacAidTotals,
    GacAidYearAmount,
)
from maplestats_mcp.shared import file_download
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance, raise_localized
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError
from maplestats_mcp.shared.executor import run_parse
from maplestats_mcp.shared.i18n import pick
from maplestats_mcp.shared.licences import OGL_CANADA
from maplestats_mcp.shared.limits import join_limits
from maplestats_mcp.shared.models import Provenance
from maplestats_mcp.shared.rate_limiter import get_limiter

_LIMITER = get_limiter(
    constants.SOURCE,
    rate=constants.RATE_LIMIT_PER_SECOND,
    capacity=constants.RATE_LIMIT_CAPACITY,
)
_PARENS = re.compile(r"\([^)]*\)")
_REGIONAL = re.compile(r",\s*r[eé]gional\s*$", re.IGNORECASE)
_PROJECT_NUMBER = re.compile(r"[A-Z][A-Z0-9]{5,14}")
COMMITMENT = "2"
DISBURSEMENT = "3"
CURRENCY = "CAD"

_HOST_LOCKS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = (
    weakref.WeakKeyDictionary()
)

Record = parse.Record
Shares = dict[tuple[str, str], float]


# Code tables -------------------------------------------------------------------------


@cache
def _codes() -> dict[str, dict[str, list[str | None]]]:
    """IATI codelist names (English, French), shipped because the files carry no
    narrative for a country, region, sector or DAC policy marker (checked 2026-11-28)."""
    text = (Path(__file__).parent / "codes.json").read_text(encoding="utf-8")
    tables = json.loads(text)
    tables.pop("_source", None)
    return tables


def _label(table: str, code: str | None, lang: str) -> str | None:
    """The code's name in `lang`, the English name where the codelist has no French."""
    if not code:
        return None
    names = _codes()[table].get(code)
    if names is None and table == "sector":
        names = _codes()["sector_gac"].get(code)
    if names is None:
        return None
    return (names[1] if lang == "fr" else None) or names[0]


def _file_url(key: str) -> str:
    return f"{constants.BASE_URL}/dfatd-maecd_activit_status_{key}.xml"


# Loading -----------------------------------------------------------------------------


def _host_lock() -> asyncio.Lock:
    """The lock every download from the GAC host holds: the host sees one file at a time.

    The limiter paces when a request starts (two a second), but a 30 MB download lasts far
    longer, so without this lock two tool calls that want different files would hold two
    downloads on the host at once. One lock per event loop: an asyncio.Lock binds to the
    loop that first has to wait on it, and one shared by the test suite's separate loops
    would fail there.
    """
    loop = asyncio.get_running_loop()
    lock = _HOST_LOCKS.get(loop)
    if lock is None:
        lock = _HOST_LOCKS[loop] = asyncio.Lock()
    return lock


async def _load_file(key: str, lang: str) -> tuple[dict[str, Any], bool]:
    """One file's compact index, cached; the XML itself is dropped once parsed."""
    url = _file_url(key)

    async def fetch() -> dict[str, Any]:
        try:
            # Only the download holds the lock: parsing runs in the pool and does not
            # touch the host, so the next caller can start its download meanwhile.
            async with _host_lock():
                downloaded = await file_download.download(
                    url,
                    allow_host=lambda host: host == constants.HOST,
                    limiter_for=lambda _host: _LIMITER,
                    max_bytes=constants.MAX_FILE_BYTES,
                    context=constants.SOURCE,
                    timeout=constants.DOWNLOAD_TIMEOUT_SECONDS,
                )
        except NotFound:
            # The six names are fixed here: a 404 means GAC renamed or regrouped its
            # files, not that the caller asked for something that does not exist.
            raise_localized(
                UpstreamError,
                f"gac_aid: {url} is gone (HTTP 404); Global Affairs Canada may have renamed "
                f"its IATI files. The current list is at {constants.REGISTRY_URL}.",
                f"gac_aid : {url} n'existe plus (HTTP 404) ; Affaires mondiales Canada a "
                f"peut-être renommé ses fichiers IITA. La liste à jour se trouve à "
                f"{constants.REGISTRY_URL}.",
                lang,
            )
        try:
            parsed = await run_parse(parse.parse_file, downloaded.body, key)
        except parse.NotIati as exc:
            raise_localized(
                UpstreamError,
                f"gac_aid: {url} did not return an IATI activity file ({exc}); nothing was "
                "kept. Try again shortly.",
                f"gac_aid : {url} n'a pas renvoyé un fichier d'activités IITA ({exc}) ; rien "
                "n'a été conservé. Réessayez sous peu.",
                lang,
            )
        version = str(parsed.get("version") or "")
        if not version.startswith("2."):
            # IATI 1.x keeps its text outside `narrative` elements: reading it with this
            # parser would give projects with no titles.
            raise_localized(
                UpstreamError,
                f"gac_aid: {url} is IATI version {version or 'unstated'}, not 2.x; this "
                "reader does not know that layout.",
                f"gac_aid : {url} est en version IITA {version or 'non indiquée'}, et non "
                "2.x ; ce lecteur ne connaît pas cette structure.",
                lang,
            )
        return parsed

    return await cached_fetch(f"gac_aid:file:{key}", constants.CACHE_TTL_SECONDS, fetch)


async def _load(keys: Iterable[str], lang: str) -> tuple[list[dict[str, Any]], bool]:
    """The files' indexes, fetched one after the other, and whether all came from the cache.

    Sequential on purpose (owner rule for large files on a government host): a failure on
    one file also stops the reads of the rest. Single flight in cached_fetch joins two
    calls that want the same file; the host lock keeps calls that want different files
    from downloading side by side.
    """
    results = [await _load_file(key, lang) for key in keys]
    return [parsed for parsed, _ in results], all(was_cached for _, was_cached in results)


def _status_label(status: str | None, lang: str) -> str | None:
    """The name of the status a call asked for, None when it read every file."""
    code = constants.STATUS_NAMES.get(status or "")
    return None if code is None else _label("status", code, lang)


def _keys_for(status: str | None) -> list[str]:
    code = constants.STATUS_NAMES.get(status or "")
    return [key for key, held in constants.FILES.items() if code is None or held == code]


# Amounts and shares ------------------------------------------------------------------


def _fiscal_start(year: int, jan_mar: bool) -> int:
    return year - 1 if jan_mar else year


def _year_of(year: int | None, jan_mar: bool, basis: str) -> int | None:
    if year is None:
        return None
    return _fiscal_start(year, jan_mar) if basis == "fiscal" else year


def _year_label(year: int | None, basis: str, lang: str) -> str:
    if year is None:
        return pick(lang, "unknown date", "date inconnue")
    return f"{year}-{year + 1}" if basis == "fiscal" else str(year)


class _Amounts(NamedTuple):
    """What _totals read from one record."""

    commitment: float
    disbursement: float
    foreign: int  # transactions in another currency, left out of the sums
    undated: int  # undated transactions a year window leaves out
    used: int  # commitment and disbursement transactions in CAD that were summed


def _totals(
    record: Record,
    basis: str = "fiscal",
    year_from: int | None = None,
    year_to: int | None = None,
) -> _Amounts:
    """A record's commitments and disbursements in CAD, within the year window."""
    commitment = disbursement = 0.0
    foreign = undated = used = 0
    windowed = year_from is not None or year_to is not None
    for (kind, currency, year, jan_mar), cell in record["transactions"].items():
        if kind not in (COMMITMENT, DISBURSEMENT):
            continue
        if currency != CURRENCY:
            foreign += cell[1]
            continue
        if windowed:
            in_basis = _year_of(year, jan_mar, basis)
            if in_basis is None:
                undated += cell[1]
                continue
            if (year_from is not None and in_basis < year_from) or (
                year_to is not None and in_basis > year_to
            ):
                continue
        used += cell[1]
        if kind == COMMITMENT:
            commitment += cell[0]
        else:
            disbursement += cell[0]
    return _Amounts(commitment, disbursement, foreign, undated, used)


def _shares(items: list[tuple[str, str, float | None]]) -> tuple[Shares, bool]:
    """Each (kind, code)'s fraction of the project, and whether GAC apportioned it.

    With a percentage on every item the fractions are the published ones. Items without
    one share what the others leave (all of it when none has a percentage) in equal
    parts, and the project is reported as not apportioned unless it has a single item.
    """
    if not items:
        return {}, True
    stated = sum(pct for _, _, pct in items if pct is not None)
    missing = [item for item in items if item[2] is None]
    apportioned = not missing or len(items) == 1
    each = max(0.0, 100.0 - stated) / len(missing) if missing else 0.0
    shares: Shares = {}
    for kind, code, pct in items:
        key = (kind, code)
        shares[key] = shares.get(key, 0.0) + (each if pct is None else pct) / 100.0
    return shares, apportioned


def _geo_items(record: Record) -> list[tuple[str, str, float | None]]:
    return [("country", code, pct) for code, pct in record["countries"]] + [
        ("region", code, pct) for code, pct, _ in record["regions"]
    ]


def _sector_items(record: Record) -> list[tuple[str, str, float | None]]:
    return [("sector", code, pct) for code, pct, _ in record["sectors"]]


def _partner(record: Record) -> tuple[Any, ...] | None:
    """The implementing organisation (role 4): one per activity in the files."""
    for org in record["orgs"]:
        if org[0] == "4":
            return org
    return None


def _number(record: Record) -> str:
    return record["id"].removeprefix("CA-3-")


def _money(value: float) -> float:
    return round(value, 2)


# Reading filters ---------------------------------------------------------------------


def _words(text: str) -> list[str]:
    return parse.fold(text).split()


def _has_words(words: list[str], folded: str) -> bool:
    padded = f" {folded} "
    return all(f" {word} " in padded for word in words)


def _listed(table: str, codes: list[str], lang: str, shown: int = 12) -> str:
    """'HT Haiti; NE Niger (the)': the entries of a code list, for an error message."""
    return "; ".join(f"{code} {_label(table, code, lang)}" for code in sorted(codes)[:shown])


def _match_place(wanted: str, table: str) -> tuple[list[str], list[str]]:
    """(codes the folded text names, codes whose names only contain its words).

    A name is named by the whole of one of its labels (with a parenthesis, or the
    ', regional' of a region, left out), by an alias, or, when none does, by its first
    words ('Papua' for Papua New Guinea). Words found somewhere inside a name are not a
    match: 'Africa' is inside 'South Africa' and 'America' inside 'United States of
    America' (checked 2026-11-28: country=Africa answered with South Africa).
    """
    words = wanted.split()
    exact: list[str] = []
    starts: list[str] = []
    inside: list[str] = []
    for code, labels in _codes()[table].items():
        folded = [parse.fold(label) for label in labels if label]
        short = [
            parse.fold(_REGIONAL.sub("", _PARENS.sub(" ", label))) for label in labels if label
        ]
        if wanted in folded or wanted in short:
            exact.append(code)
        elif any(f"{text} ".startswith(f"{wanted} ") for text in folded + short):
            starts.append(code)
        elif any(_has_words(words, text) for text in folded):
            inside.append(code)
    alias = constants.COUNTRY_ALIASES.get(wanted) if table == "country" else None
    if exact:
        return exact, inside
    if alias is not None:
        return [alias], inside
    return starts, inside


def _resolve_place(value: str, table: str, lang: str) -> list[str]:
    """Codes of the country (or region) named by a code or a name: the whole name, an
    alias, or its first words. A name that fits several is refused with the list, and so
    are words that only sit inside another name: nothing is guessed."""
    names = _codes()[table]
    raw = value.strip()
    if table == "country" and re.fullmatch(r"[A-Za-z]{2}", raw) and raw.upper() in names:
        return [raw.upper()]
    if table == "region" and raw in names:
        return [raw]
    words = _words(raw)
    param = "country" if table == "country" else "region"
    if not words:
        raise_localized(
            InvalidInput,
            f"{param} must be a name or a code, got {value!r}.",
            f"{param} doit être un nom ou un code (reçu : {value!r}).",
            lang,
        )
    wanted = " ".join(words)
    found, inside = _match_place(wanted, table)
    if len(found) == 1:
        return found
    if not found:
        # The other list is where an unmatched name often belongs: Africa is a region,
        # Haiti a country. Say so, with the code to pass.
        other_table = "region" if table == "country" else "country"
        other_param = other_table
        other_found, other_inside = _match_place(wanted, other_table)
        elsewhere = other_found or other_inside
        near = ""
        near_fr = ""
        if inside:
            near = (
                f" Names that only contain these words are not matched: "
                f"{_listed(table, inside, lang)}. Pass the exact name or the code if one of "
                "them is meant."
            )
            near_fr = (
                f" Les noms qui ne font que contenir ces mots ne sont pas retenus : "
                f"{_listed(table, inside, lang)}. Donnez le nom exact ou le code si l'un "
                "d'eux est visé."
            )
        hint = ""
        hint_fr = ""
        if elsewhere:
            hint = (
                f" {value!r} fits the {other_param} list: use {other_param} with "
                f"{_listed(other_table, elsewhere, lang, 5)}."
            )
            hint_fr = (
                f" {value!r} correspond à la liste {other_param} : utilisez {other_param} avec "
                f"{_listed(other_table, elsewhere, lang, 5)}."
            )
        elif table == "country":
            hint = " For a region (Africa, regional; Asia, regional...) use region."
            hint_fr = " Pour une région (Afrique, régional ; Asie, régional...), utilisez region."
        else:
            hint = " For one country use country."
            hint_fr = " Pour un seul pays, utilisez country."
        raise_localized(
            InvalidInput,
            f"{param}: no {param} named {value!r} in the IATI code list.{near}{hint} Give a "
            "name in English or French, or its code.",
            f"{param} : aucun nom ne correspond à {value!r} dans la liste de codes "
            f"IITA.{near_fr}{hint_fr} Donnez un nom en français ou en anglais, ou son code.",
            lang,
        )
    listed = _listed(table, found, lang)
    raise_localized(
        InvalidInput,
        f"{param}: {value!r} fits {len(found)} entries ({listed}). Pass the code of one.",
        f"{param} : {value!r} correspond à {len(found)} entrées ({listed}). Donnez le code "
        "de l'une d'elles.",
        lang,
    )


def _with_subcodes(codes: list[str]) -> list[str]:
    """The codes and, for each five-digit one, GAC's seven-digit codes that extend it.

    GAC splits some DAC purposes into codes of its own (1513010, 1513020 and 1513030 under
    15130, Legal and judicial development): a project that carries only the seven-digit
    code is still in the five-digit sector (checked 2026-11-28: 15130 alone matched 198
    projects, and with its three GAC codes 300).
    """
    own = _codes()["sector_gac"]
    extra = {
        sub
        for code in codes
        if len(code) == 5
        for sub in own
        if len(sub) == 7 and sub.startswith(code)
    }
    return sorted(set(codes) | extra)


def _resolve_sector(value: str, lang: str) -> tuple[list[str], str | None]:
    """(sector codes, three-digit category prefix or None) for a DAC code or a name.

    A five-digit code is one sector and GAC's seven-digit codes that extend it; a
    seven-digit code is one sector; three digits are a DAC category (every code that
    starts with them); a name keeps every sector whose English or French name, or whose
    category's name, has all its words.
    """
    raw = value.strip()
    tables = _codes()
    if raw.isdigit():
        if len(raw) in (3, 5, 7):
            known = set(tables["sector"]) | set(tables["sector_gac"])
            if len(raw) == 3:
                unknown = not any(code.startswith(raw) for code in known)
            else:
                unknown = raw not in known
            # A code in neither list matches no project (every live code was checked
            # against these lists on 2026-11-28): refused with the codes that start the
            # same way, not answered with an empty result that reads as "no aid".
            if unknown:
                near: list[str] = []
                for length in (5, 4, 3):
                    near = sorted(code for code in known if code.startswith(raw[:length]))
                    if near:
                        break
                listed = "; ".join(f"{code} {_label('sector', code, lang)}" for code in near[:10])
                hint = (
                    f" Codes that start the same way: {listed}."
                    if listed
                    else " Try words of a sector's name (health, education, agriculture)."
                )
                hint_fr = (
                    f" Codes commençant de la même façon : {listed}."
                    if listed
                    else " Essayez des mots du nom d'un secteur (santé, éducation, agriculture)."
                )
                raise_localized(
                    InvalidInput,
                    f"sector: no DAC purpose code (five digits) and no GAC code of its own "
                    f"(seven digits) is or starts with {value!r}, so it matches no "
                    f"project.{hint}",
                    f"sector : aucun code-objet du CAD (cinq chiffres) ni code propre à AMC "
                    f"(sept chiffres) n'est {value!r} ni ne commence par ces chiffres : il ne "
                    f"correspond à aucun projet.{hint_fr}",
                    lang,
                )
            if len(raw) == 3:
                return [], raw
            return _with_subcodes([raw]), None
        raise_localized(
            InvalidInput,
            f"sector: {value!r} is not a DAC code. Give five digits (12220), the three "
            "digits of a category (122) or words of a sector's name.",
            f"sector : {value!r} n'est pas un code du CAD. Donnez cinq chiffres (12220), "
            "les trois chiffres d'une catégorie (122) ou des mots du nom d'un secteur.",
            lang,
        )
    words = _words(raw)
    categories = {
        code
        for code, labels in tables["sector_category"].items()
        if words and any(_has_words(words, parse.fold(label)) for label in labels if label)
    }
    found = [
        code
        for table in ("sector", "sector_gac")
        for code, labels in tables[table].items()
        if words
        and (
            code[:3] in categories
            or any(_has_words(words, parse.fold(label)) for label in labels if label)
        )
    ]
    if not found:
        raise_localized(
            InvalidInput,
            f"sector: no DAC sector or category name has the words {value!r}. Try one "
            "word (health, education, agriculture) or a DAC code.",
            f"sector : aucun secteur ni catégorie du CAD ne contient les mots {value!r}. "
            "Essayez un seul mot (santé, éducation, agriculture) ou un code du CAD.",
            lang,
        )
    return _with_subcodes(found), None


class _Filter:
    """The project filters of one call, read once, with how each was understood."""

    def __init__(
        self,
        *,
        query: str | None,
        country: str | None,
        region: str | None,
        sector: str | None,
        partner: str | None,
        start_year: int | None,
        end_year: int | None,
        date_basis: str,
        lang: str,
    ) -> None:
        self.lang = lang
        self.echo: dict[str, str] = {}
        self.words = _words(query) if query and query.strip() else []
        if query and query.strip() and not self.words:
            raise_localized(
                InvalidInput,
                f"query has no letters or digits to search for: {query!r}.",
                f"query ne contient ni lettre ni chiffre à chercher : {query!r}.",
                lang,
            )
        if self.words:
            self.echo["query"] = pick(
                lang,
                f"every word of {' '.join(self.words)!r}, as whole words, in the English or "
                "French title or description",
                f"tous les mots de {' '.join(self.words)!r}, en mots entiers, dans le titre "
                "ou la description en français ou en anglais",
            )
        self.geo: set[tuple[str, str]] = set()
        if country and country.strip():
            codes = _resolve_place(country, "country", lang)
            self.geo.update(("country", code) for code in codes)
            self.echo["country"] = f"{codes[0]} {_label('country', codes[0], lang)}"
        if region and region.strip():
            codes = _resolve_place(region, "region", lang)
            self.geo.update(("region", code) for code in codes)
            self.echo["region"] = f"{codes[0]} {_label('region', codes[0], lang)}"
        self.has_geo = bool(self.geo)
        if "country" in self.echo and "region" in self.echo:
            # The two filters are alternatives, not both required: a project that lists
            # the country or the region is kept, and the share counted is the sum of the
            # two. Said here because the combination reads as an intersection.
            self.echo["country_or_region"] = pick(
                lang,
                "country and region together keep the projects that list the country or the "
                "region (or both), not only those that list both; the share counted for a "
                "project is the sum of its two shares",
                "country et region ensemble retiennent les projets qui indiquent le pays ou "
                "la région (ou les deux), et non seulement ceux qui indiquent les deux ; la "
                "part comptée d'un projet est la somme de ses deux parts",
            )
        self.sector_codes: set[str] = set()
        self.sector_prefix: str | None = None
        self.has_sector = bool(sector and sector.strip())
        if sector and self.has_sector:
            codes, prefix = _resolve_sector(sector, lang)
            self.sector_codes = set(codes)
            self.sector_prefix = prefix
            if prefix:
                name = _label("sector_category", prefix, lang)
                self.echo["sector"] = pick(
                    lang,
                    f"DAC category {prefix} ({name}): every code that starts with {prefix}",
                    f"catégorie {prefix} du CAD ({name}) : tous les codes commençant par {prefix}",
                )
            else:
                unnamed = pick(
                    lang, "(no label in the DAC list)", "(sans libellé dans la liste du CAD)"
                )
                # Every code the filter keeps, however many: a name such as "health" keeps
                # 23, and a list cut at eight hid which sectors a total covered.
                self.echo["sector"] = ", ".join(
                    f"{code} {_label('sector', code, lang) or unnamed}" for code in codes
                )
        self.partner_words: list[str] = []
        self.partner_ref: str | None = None
        if partner and partner.strip():
            self.partner_ref = partner.strip().upper()
            self.partner_words = _words(partner)
            self.echo["partner"] = pick(
                lang,
                f"executing partner (implementing organisation) whose name has every word "
                f"of {partner.strip()!r}, or whose IATI identifier is exactly that",
                f"partenaire d'exécution (organisme de mise en œuvre) dont le nom contient "
                f"tous les mots de {partner.strip()!r}, ou dont l'identifiant IITA est "
                "exactement celui-là",
            )
        for name, year in (("start_year", start_year), ("end_year", end_year)):
            if year is not None and not 1900 < year < 2200:
                raise_localized(
                    InvalidInput,
                    f"{name} must be a four-digit year, got {year}.",
                    f"{name} doit être une année à quatre chiffres (reçu : {year}).",
                    lang,
                )
        if start_year is not None and end_year is not None and start_year > end_year:
            raise_localized(
                InvalidInput,
                f"start_year ({start_year}) is after end_year ({end_year}).",
                f"start_year ({start_year}) est postérieur à end_year ({end_year}).",
                lang,
            )
        self.start_year = start_year
        self.end_year = end_year
        self.date_basis = date_basis
        self.undated = 0
        if start_year is not None or end_year is not None:
            span = f"{start_year or '...'} - {end_year or '...'}"
            self.echo["years"] = {
                "active": pick(
                    lang,
                    f"projects whose start-to-end period overlaps calendar years {span} (end: "
                    "the actual end date, else the planned one)",
                    f"projets dont la période du début à la fin chevauche les années civiles "
                    f"{span} (fin : date de fin réelle, sinon prévue)",
                ),
                "started": pick(
                    lang,
                    f"projects whose start date falls in calendar years {span}",
                    f"projets dont la date de début tombe dans les années civiles {span}",
                ),
                "ended": pick(
                    lang,
                    f"projects whose end date (actual, else planned) falls in calendar "
                    f"years {span}",
                    f"projets dont la date de fin (réelle, sinon prévue) tombe dans les "
                    f"années civiles {span}",
                ),
            }[date_basis]

    def _sector_match(self, code: str) -> bool:
        if self.sector_prefix is not None:
            return code.startswith(self.sector_prefix)
        return code in self.sector_codes

    def _dates_match(self, record: Record) -> bool | None:
        """Whether the project's dates meet the year filter; None when it lacks a date the
        filter needs (the caller counts those, once every other filter has kept it)."""
        if self.start_year is None and self.end_year is None:
            return True
        start = record["start"]
        end = record["end_actual"] or record["end_planned"]
        low = f"{self.start_year}-01-01" if self.start_year is not None else "0000"
        high = f"{self.end_year}-12-31" if self.end_year is not None else "9999"
        if self.date_basis == "started":
            wanted = [start]
        elif self.date_basis == "ended":
            wanted = [end]
        else:
            wanted = [start, end]
        if any(day is None for day in wanted):
            return None
        if self.date_basis == "active":
            return bool(start <= high and end >= low)
        return bool(low <= wanted[0] <= high)

    def factors(self, record: Record) -> tuple[float, float, Shares, Shares, bool, bool] | None:
        """None when the record fails a filter; else (geo factor, sector factor, geo
        shares, sector shares, geo apportioned, sectors apportioned). The text search
        runs last: it inflates the record's words."""
        geo, geo_ok = _shares(_geo_items(record))
        geo_factor = 1.0
        if self.has_geo:
            if not any(key in geo for key in self.geo):
                return None
            geo_factor = sum(share for key, share in geo.items() if key in self.geo)
        sectors, sectors_ok = _shares(_sector_items(record))
        sector_factor = 1.0
        if self.has_sector:
            matching = [share for (_, code), share in sectors.items() if self._sector_match(code)]
            if not matching:
                return None
            sector_factor = sum(matching)
        if self.partner_ref is not None:
            org = _partner(record)
            if org is None:
                return None
            names = parse.fold(f"{org[3]} {org[4]}")
            by_ref = (org[1] or "").upper() == self.partner_ref
            by_name = bool(self.partner_words) and _has_words(self.partner_words, names)
            if not (by_ref or by_name):
                return None
        dated = self._dates_match(record)
        if dated is False:
            return None
        if self.words:
            text = parse.search_text(record)
            if not all(f" {word} " in text for word in self.words):
                return None
        if dated is None:
            # Counted only here, after the project passed every other filter: the note
            # says "otherwise matching", and a project that fails the query, the country
            # or the partner is not one (the query used to come after this count).
            self.undated += 1
            return None
        return geo_factor, sector_factor, geo, sectors, geo_ok, sectors_ok

    def restricts_shares(self) -> bool:
        return self.has_geo or self.has_sector

    def unlisted_places(self, loaded: list[dict[str, Any]], lang: str) -> list[str]:
        """The countries and regions of the filter that no project in the files lists.

        A code in the IATI list is not a country GAC has funded (France, Austria): such a
        filter matches nothing, and the caller should be told why rather than left with
        an empty result that reads as "no aid".
        """
        if not self.has_geo:
            return []
        seen = {
            (kind, code)
            for parsed in loaded
            for record in parsed["activities"]
            for kind, code, _ in _geo_items(record)
        }
        return [f"{code} {_label(kind, code, lang)}" for kind, code in sorted(self.geo - seen)]

    def geo_keys(self, shares: Shares) -> Shares:
        """The recipients a by-country breakdown shows: the filter's, or all of them."""
        return {k: v for k, v in shares.items() if not self.has_geo or k in self.geo}

    def sector_keys(self, shares: Shares) -> Shares:
        return {k: v for k, v in shares.items() if not self.has_sector or self._sector_match(k[1])}


# Notes and provenance ----------------------------------------------------------------


def _files(loaded: list[dict[str, Any]], lang: str) -> list[GacAidFile]:
    return [
        GacAidFile(
            key=parsed["key"],
            url=_file_url(parsed["key"]),
            status_code=constants.FILES[parsed["key"]],
            status=_label("status", constants.FILES[parsed["key"]], lang) or "",
            generated=parsed.get("generated"),
            projects=len(parsed["activities"]),
        )
        for parsed in loaded
    ]


def _as_of(loaded: list[dict[str, Any]]) -> datetime | None:
    stamps = []
    for parsed in loaded:
        try:
            stamps.append(datetime.fromisoformat(str(parsed.get("generated"))))
        except ValueError:
            continue
    return min(stamps) if stamps and all(s.tzinfo for s in stamps) else None


def _amount_note(lang: str) -> str:
    return pick(
        lang,
        "Commitments (IATI transaction type 2, outgoing commitment) and disbursements "
        "(type 3) are separate measures and must not be added together. Amounts are "
        "Canadian dollars (CAD) as published at each transaction's value date, which is "
        "its transaction date; they are not adjusted for inflation. Disbursements are net: "
        "negative entries (refunds, corrections) are subtracted.",
        "Les engagements (transaction IITA de type 2, engagement sortant) et les "
        "décaissements (type 3) sont des mesures distinctes et ne doivent pas être "
        "additionnés. Les montants sont en dollars canadiens (CAD) tels que publiés, à la "
        "date de valeur de chaque transaction, qui est sa date de transaction ; ils ne sont "
        "pas corrigés de l'inflation. Les décaissements sont nets : les écritures négatives "
        "(remboursements, corrections) sont soustraites.",
    )


def _share_note(lang: str, both: bool) -> str:
    text = pick(
        lang,
        "An amount attributed to a country, region or sector is the project amount "
        "multiplied by the percentage Global Affairs Canada reports for it. A project's "
        "country and region percentages together add up to 100, as do its sector "
        "percentages, so totals by country or by sector count nothing twice.",
        "Un montant attribué à un pays, à une région ou à un secteur est le montant du "
        "projet multiplié par le pourcentage qu'Affaires mondiales Canada déclare. Les "
        "pourcentages des pays et des régions d'un projet totalisent 100, comme ceux de ses "
        "secteurs : les totaux par pays ou par secteur ne comptent donc rien en double.",
    )
    if both:
        text += " " + pick(
            lang,
            "Where a place and a sector are combined, the two percentages are multiplied: "
            "this assumes each sector is spread over the project's countries in the same "
            "proportions, which the files do not state.",
            "Lorsqu'un lieu et un secteur sont combinés, les deux pourcentages sont "
            "multipliés : cela suppose que chaque secteur se répartit entre les pays du "
            "projet dans les mêmes proportions, ce que les fichiers ne précisent pas.",
        )
    return text


def _year_note(basis: str, lang: str) -> str:
    if basis == "fiscal":
        return pick(
            lang,
            "A year is the Government of Canada fiscal year, April 1 to March 31, of the "
            "transaction date, named by both calendar years (2023-2024).",
            "Une année est l'exercice financier du gouvernement du Canada, du 1er avril au "
            "31 mars, de la date de transaction, désigné par ses deux années civiles "
            "(2023-2024).",
        )
    return pick(
        lang,
        "A year is the calendar year of the transaction date, not the fiscal year.",
        "Une année est l'année civile de la date de transaction, et non l'exercice financier.",
    )


def _quality_notes(
    loaded: list[dict[str, Any]],
    lang: str,
    *,
    unapportioned: int = 0,
    foreign: int = 0,
    undated_transactions: int = 0,
    undated_projects: int = 0,
    unlisted_places: list[str] | None = None,
    only_status: str | None = None,
) -> list[str]:
    notes: list[str] = []
    if unlisted_places and only_status:
        # Only the files of one status were read, so the code may well be used by the
        # projects of another status: say what was read, not that GAC never uses it.
        listed = ", ".join(unlisted_places)
        notes.append(
            pick(
                lang,
                f"No project with status {only_status} lists {listed} as a recipient, so the "
                "filter matches nothing among them; projects of another status may list it "
                "(leave status out to read all six files).",
                f"Aucun projet à l'état {only_status} n'indique {listed} comme bénéficiaire : "
                "le filtre ne correspond donc à rien parmi eux ; des projets d'un autre état "
                "peuvent l'indiquer (omettez status pour lire les six fichiers).",
            )
        )
    elif unlisted_places:
        listed = ", ".join(unlisted_places)
        notes.append(
            pick(
                lang,
                f"No project in the files read lists {listed} as a recipient: the code is in "
                "the IATI code list but Global Affairs Canada's projects do not use it, so "
                "the filter matches nothing.",
                f"Aucun projet des fichiers lus n'indique {listed} comme bénéficiaire : le "
                "code figure dans la liste de codes IITA mais les projets d'Affaires mondiales "
                "Canada ne l'utilisent pas ; le filtre ne correspond donc à rien.",
            )
        )
    if unapportioned:
        notes.append(
            pick(
                lang,
                f"{unapportioned} project(s) list several countries, regions or sectors "
                "without a percentage for each: Global Affairs Canada did not apportion "
                "them, and their amounts are split here in equal parts among the entries "
                "that have no percentage.",
                f"{unapportioned} projet(s) énumèrent plusieurs pays, régions ou secteurs "
                "sans pourcentage pour chacun : Affaires mondiales Canada ne les a pas "
                "répartis, et leurs montants sont ici divisés en parts égales entre les "
                "entrées sans pourcentage.",
            )
        )
    if foreign:
        notes.append(
            pick(
                lang,
                f"{foreign} transaction(s) in a currency other than CAD are left out of the sums.",
                f"{foreign} transaction(s) dans une devise autre que le CAD sont exclues "
                "des sommes.",
            )
        )
    if undated_transactions:
        notes.append(
            pick(
                lang,
                f"{undated_transactions} transaction(s) with no usable date (published as "
                "1900-01-01) fall in no year and are left out of a year range.",
                f"{undated_transactions} transaction(s) sans date utilisable (publiée "
                "comme 1900-01-01) n'appartiennent à aucune année et sont exclues d'une "
                "plage d'années.",
            )
        )
    if undated_projects:
        notes.append(
            pick(
                lang,
                f"{undated_projects} project(s) otherwise matching have no usable start or "
                "end date and are left out by the year filter.",
                f"{undated_projects} projet(s) par ailleurs retenus n'ont pas de date de "
                "début ou de fin utilisable et sont exclus par le filtre d'années.",
            )
        )
    differs = sum(int(parsed.get("value_date_differs", 0)) for parsed in loaded)
    if differs:
        notes.append(
            pick(
                lang,
                f"{differs} transaction(s) in these files have a value date that differs "
                "from the transaction date; years here follow the transaction date.",
                f"{differs} transaction(s) de ces fichiers ont une date de valeur différente "
                "de la date de transaction ; les années suivent ici la date de transaction.",
            )
        )
    bad = sum(int(parsed.get("bad_values", 0)) for parsed in loaded)
    if bad:
        notes.append(
            pick(
                lang,
                f"{bad} transaction or budget value(s) in these files are not numbers and "
                "count as no value.",
                f"{bad} valeur(s) de transaction ou de budget de ces fichiers ne sont pas des "
                "nombres et ne comptent pas.",
            )
        )
    return notes


def _provenance(
    loaded: list[dict[str, Any]],
    cached: bool,
    schema_name: str,
    lang: str,
    *,
    whole: bool,
    limits: str | None = None,
) -> Provenance:
    url = (
        _file_url(loaded[0]["key"])
        if len(loaded) == 1
        else pick(lang, constants.RECORD_URL, constants.RECORD_URL_FR)
    )
    coverage = pick(
        lang,
        "Global Affairs Canada's international assistance projects as published in its "
        "IATI activity files (the Project Browser's data): under implementation, in "
        "finalisation and closed. Projects in the pipeline, cancelled or suspended are not "
        "published, and other federal organisations' aid is not in these files."
        + ("" if whole else " This call read only the files of the status asked for."),
        "Projets d'aide internationale d'Affaires mondiales Canada publiés dans ses "
        "fichiers d'activités IITA (les données de la Banque de projets) : en cours de mise "
        "en œuvre, en finalisation et clos. Les projets en préparation, annulés ou "
        "suspendus ne sont pas publiés, et l'aide d'autres organisations fédérales n'est "
        "pas dans ces fichiers."
        + ("" if whole else " Cet appel n'a lu que les fichiers de l'état demandé."),
    )
    return make_provenance(
        source=constants.SOURCE,
        url=url,
        cached=cached,
        schema_name=schema_name,
        as_of=_as_of(loaded),
        freshness=pick(
            lang,
            "Files rebuilt daily by Global Affairs Canada; held here for six hours.",
            "Fichiers reconstruits chaque jour par Affaires mondiales Canada ; conservés "
            "ici six heures.",
        ),
        coverage=coverage,
        limits=limits,
        licence=OGL_CANADA,
        lang=lang,
    )


# Building rows -----------------------------------------------------------------------


def _share_models(
    shares: Shares,
    published: list[tuple[str, str, float | None]],
    lang: str,
    *,
    commitment: float | None = None,
    disbursement: float | None = None,
    limit: int | None = None,
) -> list[GacAidShare]:
    stated: dict[tuple[str, str], float | None] = {}
    for kind, code, pct in published:
        key = (kind, code)
        before = stated.get(key)
        stated[key] = pct if before is None else before + (pct or 0.0)
    ordered = sorted(shares.items(), key=lambda item: (-item[1], item[0]))
    return [
        GacAidShare(
            kind=kind,
            code=code,
            name=_label(kind, code, lang),
            percentage=stated.get((kind, code)),
            share_percent=round(share * 100.0, 4),
            commitment=None if commitment is None else _money(commitment * share),
            disbursement=None if disbursement is None else _money(disbursement * share),
        )
        for (kind, code), share in ordered[:limit]
    ]


def _title(record: Record, lang: str) -> str:
    english, french = record["title"]
    return (french if lang == "fr" else english) or english or french or _number(record)


def _org_name(org: tuple[Any, ...] | None, lang: str) -> str | None:
    if org is None:
        return None
    return (org[4] if lang == "fr" else org[3]) or org[3] or org[4] or None


def _project_url(record: Record, lang: str) -> str:
    return constants.PROJECT_PAGE.format(
        number=_number(record), lang="fra" if lang == "fr" else "eng"
    )


def _snippet(record: Record, lang: str) -> str | None:
    english, french, _ = parse.texts(record)
    text = (french if lang == "fr" else english) or english or french
    if not text:
        return None
    limit = constants.DESCRIPTION_SNIPPET_CHARS
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "..."


def _validate_page(limit: int, offset: int, maximum: int, lang: str) -> None:
    if not 1 <= limit <= maximum:
        raise_localized(
            InvalidInput,
            f"limit must be between 1 and {maximum}, got {limit}.",
            f"limit doit être compris entre 1 et {maximum} (reçu : {limit}).",
            lang,
        )
    if offset < 0:
        raise_localized(
            InvalidInput,
            f"offset must be 0 or more, got {offset}.",
            f"offset doit être 0 ou plus (reçu : {offset}).",
            lang,
        )


def _row_key(key: str, kind: str, label: str | None) -> str:
    """The code a summary row is known by: the place or sector code, or the year's name."""
    if kind in ("country", "region", "sector"):
        return key.split(":", 1)[1]
    return str(label) if kind in ("year", "partner") and label else key


# Tools' functions --------------------------------------------------------------------


async def search_projects(
    *,
    query: str | None = None,
    country: str | None = None,
    region: str | None = None,
    sector: str | None = None,
    status: str | None = None,
    partner: str | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
    date_basis: str = "active",
    sort: str = "newest",
    limit: int = constants.SEARCH_DEFAULT,
    offset: int = 0,
    lang: str = "en",
) -> GacAidSearchResult:
    _validate_page(limit, offset, constants.SEARCH_MAX, lang)
    chosen = _Filter(
        query=query,
        country=country,
        region=region,
        sector=sector,
        partner=partner,
        start_year=start_year,
        end_year=end_year,
        date_basis=date_basis,
        lang=lang,
    )
    if status:
        chosen.echo["status"] = (
            f"{constants.STATUS_NAMES[status]} "
            f"{_label('status', constants.STATUS_NAMES[status], lang)}"
        )
    loaded, cached = await _load(_keys_for(status), lang)
    restricted = chosen.restricts_shares()
    matches: list[tuple[Record, float, float, float]] = []
    unapportioned = foreign = 0
    for parsed in loaded:
        for record in parsed["activities"]:
            found = chosen.factors(record)
            if found is None:
                continue
            geo_factor, sector_factor, _, _, geo_ok, sectors_ok = found
            amounts = _totals(record)
            commitment, disbursement = amounts.commitment, amounts.disbursement
            foreign += amounts.foreign
            if restricted and not (
                (geo_ok or not chosen.has_geo) and (sectors_ok or not chosen.has_sector)
            ):
                unapportioned += 1
            matches.append((record, geo_factor * sector_factor, commitment, disbursement))
    if sort == "commitment":
        matches.sort(key=lambda m: (-m[2] * m[1], m[0]["id"]))
    elif sort == "disbursement":
        matches.sort(key=lambda m: (-m[3] * m[1], m[0]["id"]))
    else:
        # Newest start date first; a project with no usable start date goes last.
        matches.sort(key=lambda m: m[0]["id"])
        matches.sort(key=lambda m: m[0]["start"] or "", reverse=True)
    page = matches[offset : offset + limit]
    rows = []
    for record, factor, commitment, disbursement in page:
        geo, _ = _shares(_geo_items(record))
        sectors, _ = _shares(_sector_items(record))
        rows.append(
            GacAidProjectRow(
                project_number=_number(record),
                iati_identifier=record["id"],
                title=_title(record, lang),
                status_code=record["status"],
                status=_label("status", record["status"], lang),
                start_date=record["start"],
                end_date_planned=record["end_planned"],
                end_date_actual=record["end_actual"],
                executing_partner=_org_name(_partner(record), lang),
                recipients=_share_models(
                    geo, _geo_items(record), lang, limit=constants.ROW_RECIPIENTS_MAX
                ),
                recipient_count=len(geo),
                sectors=_share_models(
                    sectors, _sector_items(record), lang, limit=constants.ROW_SECTORS_MAX
                ),
                sector_count=len(sectors),
                currency=record["currency"],
                total_commitment=_money(commitment),
                total_disbursement=_money(disbursement),
                filter_share_percent=round(factor * 100.0, 4) if restricted else None,
                attributed_commitment=_money(commitment * factor) if restricted else None,
                attributed_disbursement=_money(disbursement * factor) if restricted else None,
                snippet=_snippet(record, lang),
                url=_project_url(record, lang),
            )
        )
    totals = GacAidTotals(
        projects=len(matches),
        currency=CURRENCY,
        commitment=_money(sum(m[2] for m in matches)),
        disbursement=_money(sum(m[3] for m in matches)),
        attributed_commitment=_money(sum(m[2] * m[1] for m in matches)) if restricted else None,
        attributed_disbursement=_money(sum(m[3] * m[1] for m in matches)) if restricted else None,
    )
    notes = [_amount_note(lang)]
    if restricted:
        notes.append(_share_note(lang, chosen.has_geo and chosen.has_sector))
    notes.extend(
        _quality_notes(
            loaded,
            lang,
            unapportioned=unapportioned,
            foreign=foreign,
            undated_projects=chosen.undated,
            unlisted_places=chosen.unlisted_places(loaded, lang),
            only_status=_status_label(status, lang),
        )
    )
    end = offset + len(rows)
    limits = (
        pick(
            lang,
            f"Projects {offset + 1} to {end} of {len(matches)}; pass offset={end} for the "
            "next page. totals cover all of them.",
            f"Projets {offset + 1} à {end} sur {len(matches)} ; passez offset={end} pour la "
            "page suivante. totals les couvre tous.",
        )
        if end < len(matches)
        else None
    )
    return GacAidSearchResult(
        total_matches=len(matches),
        returned_count=len(rows),
        offset=offset,
        next_offset=end if end < len(matches) else None,
        filters=chosen.echo,
        totals=totals,
        projects=rows,
        notes=notes,
        files=_files(loaded, lang),
        provenance=_provenance(
            loaded, cached, "gac_aid.GacAidSearchResult", lang, whole=not status, limits=limits
        ),
    )


def normalize_project_id(raw: str, lang: str = "en") -> str:
    """'P006742001', 'p006742001' or 'CA-3-P006742001' as the files' identifier."""
    cleaned = re.sub(r"\s+", "", raw).upper()
    number = cleaned.removeprefix("CA-3-")
    if not _PROJECT_NUMBER.fullmatch(number):
        raise_localized(
            InvalidInput,
            f"project_id must be a Global Affairs Canada project number such as P006742001 "
            f"(or its IATI identifier CA-3-P006742001), got {raw!r}. Find one with "
            "gac_aid_search_projects.",
            f"project_id doit être un numéro de projet d'Affaires mondiales Canada, comme "
            f"P006742001 (ou son identifiant IITA CA-3-P006742001) ; reçu : {raw!r}. "
            "Trouvez-en un avec gac_aid_search_projects.",
            lang,
        )
    return f"CA-3-{number}"


async def get_project(
    project_id: str, *, year_basis: str = "fiscal", lang: str = "en"
) -> GacAidProject:
    identifier = normalize_project_id(project_id, lang)
    record: Record | None = None
    source: dict[str, Any] | None = None
    loaded: list[dict[str, Any]] = []
    cached = True
    # One file at a time, stopping at the one that holds the project: no identifier is in
    # two files, and a cold cache would otherwise download all six (30 MB gzipped) to
    # look up a single project that sits in the first.
    for key in constants.FILES:
        parsed, was_cached = await _load_file(key, lang)
        loaded.append(parsed)
        cached = cached and was_cached
        record = next((c for c in parsed["activities"] if c["id"] == identifier), None)
        if record is not None:
            source = parsed
            break
    if record is None or source is None:
        total = sum(len(parsed["activities"]) for parsed in loaded)
        raise_localized(
            NotFound,
            f"gac_aid: no project {identifier.removeprefix('CA-3-')} among the {total} in "
            "Global Affairs Canada's IATI files (projects in the pipeline, cancelled or "
            "suspended are not published). Search with gac_aid_search_projects.",
            f"gac_aid : aucun projet {identifier.removeprefix('CA-3-')} parmi les {total} "
            "des fichiers IITA d'Affaires mondiales Canada (les projets en préparation, "
            "annulés ou suspendus ne sont pas publiés). Cherchez avec "
            "gac_aid_search_projects.",
            lang,
        )
    amounts = _totals(record)
    commitment, disbursement, foreign = amounts.commitment, amounts.disbursement, amounts.foreign
    geo, geo_ok = _shares(_geo_items(record))
    sectors, sectors_ok = _shares(_sector_items(record))
    geo_models = _share_models(
        geo, _geo_items(record), lang, commitment=commitment, disbursement=disbursement
    )
    by_year: dict[tuple[int | None, str, str | None], list[Any]] = {}
    for (kind, currency, year, jan_mar), cell in record["transactions"].items():
        key = (_year_of(year, jan_mar, year_basis), kind, currency)
        slot = by_year.setdefault(key, [0.0, 0, None, None])
        slot[0] += cell[0]
        slot[1] += cell[1]
        if cell[2]:
            slot[2] = min(slot[2] or cell[2], cell[2])
            slot[3] = max(slot[3] or cell[3], cell[3])
    year_rows = [
        GacAidYearAmount(
            year=_year_label(year, year_basis, lang),
            year_basis=year_basis,
            transaction_type_code=kind,
            transaction_type=_label("transaction_type", kind, lang) or kind,
            amount=_money(slot[0]),
            currency=currency,
            value_date_from=slot[2],
            value_date_to=slot[3],
            transactions=slot[1],
        )
        for (year, kind, currency), slot in sorted(
            by_year.items(), key=lambda item: (item[0][0] or 0, item[0][1], item[0][2] or "")
        )
    ]
    kinds = {
        "1": pick(lang, "Original budget", "Budget initial"),
        "2": pick(lang, "Revised budget", "Budget révisé"),
        "planned": pick(lang, "Planned disbursement", "Décaissement prévu"),
    }
    budgets = [
        GacAidBudget(
            kind=kinds.get(str(kind), str(kind)),
            period_start=start,
            period_end=end,
            amount=_money(amount),
            currency=currency,
            value_date=value_date,
        )
        for kind, start, end, amount, value_date, currency in sorted(
            record["budgets"], key=lambda b: (b[1] or "", b[0])
        )
    ]
    english, french, raw_results = parse.texts(record)
    cap = constants.RESULT_TEXT_MAX_CHARS
    cut = 0
    results = []
    for title_en, title_fr, text_en, text_fr in raw_results:
        text = (text_fr if lang == "fr" else text_en) or text_en or text_fr
        if len(text) > cap:
            cut += 1
            text = text[:cap].rsplit(" ", 1)[0] + "..."
        results.append(
            GacAidResultText(
                title=((title_fr if lang == "fr" else title_en) or title_en or title_fr) or None,
                text=text or None,
            )
        )
    list_cap = constants.DETAIL_LIST_MAX
    locations = [
        GacAidLocation(latitude=lat, longitude=lon, geonames_id=place)
        for lat, lon, place in record["locations"][:list_cap]
    ]
    notes = [
        _amount_note(lang),
        _share_note(lang, False),
        _year_note(year_basis, lang),
        pick(
            lang,
            "Budgets are Global Affairs Canada's yearly plan for the project (original or "
            "revised) and planned disbursements its forecast: neither is money committed or "
            "paid, and neither is added to the transactions.",
            "Les budgets sont le plan annuel d'Affaires mondiales Canada pour le projet "
            "(initial ou révisé) et les décaissements prévus, sa prévision : ni l'un ni "
            "l'autre n'est un montant engagé ou versé, et aucun n'est ajouté aux transactions.",
        ),
    ]
    notes.extend(
        _quality_notes(
            [source],
            lang,
            unapportioned=0 if geo_ok and sectors_ok else 1,
            foreign=foreign,
        )
    )
    cuts = []
    if cut:
        cuts.append(
            pick(
                lang,
                f"{cut} result text(s) cut at {cap} characters; the full text is on the "
                "project's page (url)",
                f"{cut} texte(s) de résultats coupé(s) à {cap} caractères ; le texte complet "
                "figure sur la page du projet (url)",
            )
        )
    if len(record["locations"]) > list_cap:
        cuts.append(
            pick(
                lang,
                f"first {list_cap} of {len(record['locations'])} locations",
                f"{list_cap} premiers lieux sur {len(record['locations'])}",
            )
        )
    return GacAidProject(
        project_number=_number(record),
        iati_identifier=record["id"],
        title=_title(record, lang),
        description=((french if lang == "fr" else english) or english or french) or None,
        status_code=record["status"],
        status=_label("status", record["status"], lang),
        humanitarian=record["humanitarian"],
        start_date=record["start"],
        end_date_planned=record["end_planned"],
        end_date_actual=record["end_actual"],
        last_updated=record["updated"],
        organisations=[
            GacAidOrganisation(
                role_code=org[0],
                role=_label("org_role", org[0], lang) or org[0],
                name=_org_name(org, lang),
                ref=org[1],
                type_code=org[2],
                type=_label("org_type", org[2], lang),
                crs_channel_code=org[5],
            )
            for org in record["orgs"]
        ],
        countries=[share for share in geo_models if share.kind == "country"],
        regions=[share for share in geo_models if share.kind == "region"],
        sectors=_share_models(
            sectors,
            _sector_items(record),
            lang,
            commitment=commitment,
            disbursement=disbursement,
        ),
        policy_markers=[
            GacAidMarker(
                code=code,
                name=((name_fr if lang == "fr" else name_en) or name_en or name_fr)
                if vocabulary != "1"
                else _label("policy_marker", code, lang),
                vocabulary=vocabulary,
                significance_code=significance,
                significance=_label("policy_significance", significance, lang),
            )
            for vocabulary, code, significance, name_en, name_fr in record["markers"]
        ],
        collaboration_type=_label("collaboration_type", record["collaboration"], lang),
        finance_type=_label("finance_type", record["finance"], lang),
        aid_type=_label("aid_type", record["aid"], lang),
        crs_id=record["crs_id"],
        currency=record["currency"],
        total_commitment=_money(commitment),
        total_disbursement=_money(disbursement),
        transactions_by_year=year_rows,
        budgets=budgets,
        results=results,
        locations=locations,
        url=_project_url(record, lang),
        notes=notes,
        files=_files([source], lang),
        provenance=_provenance(
            [source],
            cached,
            "gac_aid.GacAidProject",
            lang,
            whole=True,
            limits=join_limits(*cuts),
        ),
    )


async def summarize(
    *,
    group_by: str = "country",
    query: str | None = None,
    country: str | None = None,
    region: str | None = None,
    sector: str | None = None,
    status: str | None = None,
    partner: str | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
    date_basis: str = "active",
    year_from: int | None = None,
    year_to: int | None = None,
    year_basis: str = "fiscal",
    sort: str = "disbursement",
    limit: int = constants.SUMMARY_DEFAULT,
    offset: int = 0,
    lang: str = "en",
) -> GacAidSummary:
    _validate_page(limit, offset, constants.SUMMARY_MAX, lang)
    for name, year in (("year_from", year_from), ("year_to", year_to)):
        if year is not None and not 1900 < year < 2200:
            raise_localized(
                InvalidInput,
                f"{name} must be a four-digit year, got {year}.",
                f"{name} doit être une année à quatre chiffres (reçu : {year}).",
                lang,
            )
    if year_from is not None and year_to is not None and year_from > year_to:
        raise_localized(
            InvalidInput,
            f"year_from ({year_from}) is after year_to ({year_to}).",
            f"year_from ({year_from}) est postérieur à year_to ({year_to}).",
            lang,
        )
    chosen = _Filter(
        query=query,
        country=country,
        region=region,
        sector=sector,
        partner=partner,
        start_year=start_year,
        end_year=end_year,
        date_basis=date_basis,
        lang=lang,
    )
    if status:
        chosen.echo["status"] = (
            f"{constants.STATUS_NAMES[status]} "
            f"{_label('status', constants.STATUS_NAMES[status], lang)}"
        )
    windowed = year_from is not None or year_to is not None
    if windowed:
        low = _year_label(year_from, year_basis, lang) if year_from is not None else "..."
        high = _year_label(year_to, year_basis, lang) if year_to is not None else "..."
        chosen.echo["transaction_years"] = pick(
            lang,
            f"transactions dated in {year_basis} years {low} to {high}; a project is counted "
            "only if it has a commitment or a disbursement dated in them",
            f"transactions datées des années {low} à {high} "
            f"({'exercices financiers' if year_basis == 'fiscal' else 'années civiles'}) ; "
            "un projet n'est compté que s'il a un engagement ou un décaissement daté de ces "
            "années",
        )
    loaded, cached = await _load(_keys_for(status), lang)

    # key -> [kind, label, commitment, disbursement, project ids]
    rows: dict[str, list[Any]] = {}

    def add(key: str, kind: str, label: str | None, commitment: float, disbursement: float) -> None:
        row = rows.setdefault(key, [kind, label, 0.0, 0.0, 0])
        row[2] += commitment
        row[3] += disbursement
        row[4] += 1

    matching = unapportioned = foreign = undated = 0
    # Whole matching projects (their transactions in the window, if one is set), and the
    # part of them under the country, region or sector filter: what the rows add up to.
    whole_commitment = whole_disbursement = 0.0
    attributed_commitment = attributed_disbursement = 0.0
    tolerance = constants.SHARE_TOLERANCE / 100.0
    for parsed in loaded:
        for record in parsed["activities"]:
            found = chosen.factors(record)
            if found is None:
                continue
            geo_factor, sector_factor, geo, sectors, geo_ok, sectors_ok = found
            amounts = _totals(record, year_basis, year_from, year_to)
            commitment, disbursement = amounts.commitment, amounts.disbursement
            foreign += amounts.foreign
            undated += amounts.undated
            if windowed and not amounts.used:
                # A project with no commitment or disbursement dated in the window took no
                # part in those years: counting it would report all-time projects beside
                # a windowed amount (country UA, fiscal 2023: 315 projects, 61 with a
                # transaction in the window, checked 2026-11-28).
                continue
            matching += 1
            factor = geo_factor * sector_factor
            uses_geo = chosen.has_geo or group_by == "country"
            uses_sector = chosen.has_sector or group_by == "sector"
            if (uses_geo and not geo_ok) or (uses_sector and not sectors_ok):
                unapportioned += 1
            whole_commitment += commitment
            whole_disbursement += disbursement
            attributed_commitment += commitment * factor
            attributed_disbursement += disbursement * factor
            if group_by in ("country", "sector"):
                by_place = group_by == "country"
                shares = chosen.geo_keys(geo) if by_place else chosen.sector_keys(sectors)
                other_factor = sector_factor if by_place else geo_factor
                filtered = chosen.has_geo if by_place else chosen.has_sector
                for (kind, code), share in shares.items():
                    add(
                        f"{kind}:{code}",
                        kind,
                        _label(kind, code, lang),
                        commitment * share * other_factor,
                        disbursement * share * other_factor,
                    )
                if not filtered:
                    rest = 1.0 - sum(shares.values())
                    if not shares:
                        add(
                            "not_stated",
                            "not_stated",
                            pick(
                                lang,
                                "No country, region or sector stated"
                                if by_place
                                else "No sector stated",
                                "Aucun pays ni région indiqué"
                                if by_place
                                else "Aucun secteur indiqué",
                            ),
                            commitment * other_factor,
                            disbursement * other_factor,
                        )
                    elif abs(rest) > tolerance:
                        # Percentages that do not add up to 100: the difference is
                        # shown (negative when they exceed 100), so the rows still
                        # add up to the total.
                        add(
                            "unallocated",
                            "unallocated",
                            pick(
                                lang,
                                "Not covered by the percentages reported",
                                "Non couvert par les pourcentages déclarés",
                            ),
                            commitment * rest * other_factor,
                            disbursement * rest * other_factor,
                        )
            elif group_by == "year":
                cells: dict[int | None, list[float]] = {}
                for (kind, currency, year, jan_mar), cell in record["transactions"].items():
                    if currency != CURRENCY or kind not in (COMMITMENT, DISBURSEMENT):
                        continue
                    in_basis = _year_of(year, jan_mar, year_basis)
                    if windowed and (
                        in_basis is None
                        or (year_from is not None and in_basis < year_from)
                        or (year_to is not None and in_basis > year_to)
                    ):
                        continue
                    slot = cells.setdefault(in_basis, [0.0, 0.0])
                    slot[0 if kind == COMMITMENT else 1] += cell[0]
                for in_basis, (committed, disbursed) in cells.items():
                    add(
                        "unknown_date" if in_basis is None else f"{in_basis:04d}",
                        "unknown_date" if in_basis is None else "year",
                        _year_label(in_basis, year_basis, lang),
                        committed * factor,
                        disbursed * factor,
                    )
            elif group_by == "partner":
                org = _partner(record)
                name = _org_name(org, lang)
                # By name, not by identifier: 2,427 partners have no identifier, and the
                # English name is the same whatever language the call asks for.
                key = parse.fold((org[3] or org[4]) if org else "") or "not_stated"
                add(
                    key,
                    "partner" if key != "not_stated" else "not_stated",
                    name
                    or pick(
                        lang, "No executing partner named", "Aucun partenaire d'exécution nommé"
                    ),
                    commitment * factor,
                    disbursement * factor,
                )
            else:
                code = record["status"] or "not_stated"
                add(
                    code,
                    "status",
                    _label("status", code, lang),
                    commitment * factor,
                    disbursement * factor,
                )

    ordered = list(rows.items())
    if group_by == "year":
        # Newest year first; transactions with no date go last.
        ordered.sort(key=lambda item: item[0], reverse=True)
        ordered.sort(key=lambda item: item[0] == "unknown_date")
    elif sort == "commitment":
        ordered.sort(key=lambda item: (-item[1][2], item[0]))
    elif sort == "projects":
        ordered.sort(key=lambda item: (-item[1][4], item[0]))
    else:
        ordered.sort(key=lambda item: (-item[1][3], item[0]))
    page = ordered[offset : offset + limit]
    row_models = [
        GacAidSummaryRow(
            key=_row_key(key, row[0], row[1]),
            label=row[1],
            kind=row[0],
            projects=row[4],
            commitment=_money(row[2]),
            disbursement=_money(row[3]),
        )
        for key, row in page
    ]
    restricted = chosen.restricts_shares()
    shared = restricted or group_by in ("country", "sector")
    measure = pick(
        lang,
        "commitment: sum of outgoing commitments (IATI transaction type 2); disbursement: "
        "sum of disbursements (type 3), net of negative entries. Both in CAD"
        + (
            f", for transactions dated in the {year_basis} years asked for"
            if windowed
            else ", over all years of each project"
        )
        + (
            ", each project's amount multiplied by the percentages reported for the "
            "country, region or sector"
            if shared
            else ""
        )
        + ". The two columns are never added together.",
        "commitment : somme des engagements sortants (transaction IITA de type 2) ; "
        "disbursement : somme des décaissements (type 3), nette des écritures négatives. "
        "Les deux en CAD"
        + (
            ", pour les transactions datées des années demandées"
            if windowed
            else ", sur toutes les années de chaque projet"
        )
        + (
            ", le montant de chaque projet étant multiplié par les pourcentages déclarés "
            "pour le pays, la région ou le secteur"
            if shared
            else ""
        )
        + ". Les deux colonnes ne sont jamais additionnées.",
    )
    notes = [_amount_note(lang)]
    if shared:
        notes.append(
            _share_note(
                lang,
                (chosen.has_geo or group_by == "country")
                and (chosen.has_sector or group_by == "sector"),
            )
        )
    if restricted:
        notes.append(
            pick(
                lang,
                "Under a country, region or sector filter the rows add up to "
                "total.attributed_commitment and total.attributed_disbursement, the share of "
                "each project under the filter. total.commitment and total.disbursement count "
                "each matching project in full"
                + (
                    " (its transactions in the years asked for)"
                    if windowed
                    else ", the same figures gac_aid_search_projects reports for the filter"
                )
                + ".",
                "Sous un filtre de pays, de région ou de secteur, les lignes totalisent "
                "total.attributed_commitment et total.attributed_disbursement, la part de "
                "chaque projet visée par le filtre. total.commitment et total.disbursement "
                "comptent chaque projet retenu en entier"
                + (
                    " (ses transactions des années demandées)"
                    if windowed
                    else ", comme les chiffres de gac_aid_search_projects pour le même filtre"
                )
                + ".",
            )
        )
    if group_by == "year" or windowed:
        notes.append(_year_note(year_basis, lang))
    if group_by == "country":
        notes.append(
            pick(
                lang,
                "Rows of kind 'region' are the part of projects Global Affairs Canada "
                "assigns to a region (Africa, regional...) and to no single country; they "
                "are not sums of the country rows.",
                "Les lignes de type « region » sont la part des projets qu'Affaires "
                "mondiales Canada attribue à une région (Afrique, régional...) et à aucun "
                "pays en particulier ; ce ne sont pas des sommes des lignes de pays.",
            )
        )
    if group_by == "year":
        notes.append(
            pick(
                lang,
                "projects counts the projects with a transaction in that year, so a "
                "project is counted in each year it has one.",
                "projects compte les projets ayant une transaction cette année-là : un "
                "projet est donc compté dans chaque année où il en a une.",
            )
        )
    elif group_by in ("country", "sector"):
        notes.append(
            pick(
                lang,
                "projects counts the projects with a share in the row, so a project with "
                "several countries or sectors is counted in each; matching_projects counts "
                "each project once.",
                "projects compte les projets ayant une part dans la ligne : un projet à "
                "plusieurs pays ou secteurs est compté dans chacun ; matching_projects "
                "compte chaque projet une fois.",
            )
        )
    notes.extend(
        _quality_notes(
            loaded,
            lang,
            unapportioned=unapportioned,
            foreign=foreign,
            undated_transactions=undated,
            undated_projects=chosen.undated,
            unlisted_places=chosen.unlisted_places(loaded, lang),
            only_status=_status_label(status, lang),
        )
    )
    end = offset + len(row_models)
    limits = (
        pick(
            lang,
            f"Rows {offset + 1} to {end} of {len(ordered)}; pass offset={end} for the next "
            "page. total covers every row.",
            f"Lignes {offset + 1} à {end} sur {len(ordered)} ; passez offset={end} pour la "
            "page suivante. total couvre toutes les lignes.",
        )
        if end < len(ordered)
        else None
    )
    return GacAidSummary(
        group_by=group_by,
        year_basis=year_basis,
        currency=CURRENCY,
        measure=measure,
        filters=chosen.echo,
        matching_projects=matching,
        total=GacAidTotals(
            projects=matching,
            currency=CURRENCY,
            commitment=_money(whole_commitment),
            disbursement=_money(whole_disbursement),
            attributed_commitment=_money(attributed_commitment) if restricted else None,
            attributed_disbursement=_money(attributed_disbursement) if restricted else None,
        ),
        total_rows=len(ordered),
        returned_count=len(row_models),
        rows=row_models,
        notes=notes,
        files=_files(loaded, lang),
        provenance=_provenance(
            loaded, cached, "gac_aid.GacAidSummary", lang, whole=not status, limits=limits
        ),
    )
