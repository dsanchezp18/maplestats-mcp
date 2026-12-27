"""Search and summarize the research councils' payment rows.

Rules this file keeps (see constants.py for what the files give):
- every amount is the amount paid in one fiscal year (April to March), in
  nominal dollars; CIHR's totals (paid to date, awarded) stay in `details`
  and are never added to it;
- awards are counted as distinct award ids within a council, so an award paid
  in several of the years read counts once;
- a call reads at most MAX_FILES_PER_CALL council-year files and says which.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

from maplestats_mcp.modules.research_awards import constants, files, layouts, store, text
from maplestats_mcp.modules.research_awards.files import Entry, Loaded
from maplestats_mcp.modules.research_awards.layouts import Award, Detail, Pair, TeamRow
from maplestats_mcp.modules.research_awards.schemas import (
    AwardFile,
    AwardRow,
    FileRead,
    FilesResult,
    Group,
    GroupBy,
    PartnerOrganization,
    SearchResult,
    SummaryResult,
    TeamMember,
    Totals,
)
from maplestats_mcp.shared.concurrency import gather_or_cancel
from maplestats_mcp.shared.envelope import make_provenance, raise_localized
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamUnavailable
from maplestats_mcp.shared.i18n import fr_number, pick
from maplestats_mcp.shared.licences import OGL_CANADA
from maplestats_mcp.shared.limits import fit_to_budget, join_limits
from maplestats_mcp.shared.models import Provenance

_ALIASES = {"crsng": "nserc", "crsh": "sshrc", "irsc": "cihr"}

_AMOUNT_EN = (
    "amount_paid is the amount paid in a fiscal year (April 1 to March 31), in nominal "
    "Canadian dollars: one instalment of a multi-year award, not the award's total value. "
    "distinct_awards counts award ids once per council across the fiscal years read."
)
_AMOUNT_FR = (
    "amount_paid est le montant versé pendant un exercice (du 1er avril au 31 mars), en "
    "dollars canadiens courants : un versement d'un octroi pluriannuel, non sa valeur totale. "
    "distinct_awards compte chaque identifiant d'octroi une fois par conseil sur les exercices lus."
)


def _lang_pair(pair: Pair, lang: str) -> str:
    return (pair[1] or pair[0]) if lang == "fr" else (pair[0] or pair[1])


def _short(council: str, lang: str) -> str:
    return constants.COUNCIL_SHORT[council][1 if lang == "fr" else 0]


# Selection -------------------------------------------------------------------------


def _councils(councils: Sequence[str] | str | None, lang: str) -> list[str]:
    if councils is None or councils == []:
        return list(constants.COUNCILS)
    names = [councils] if isinstance(councils, str) else list(councils)
    chosen: list[str] = []
    for name in names:
        key = str(name).strip().lower()
        key = _ALIASES.get(key, key)
        if key not in constants.COUNCILS:
            raise_localized(
                InvalidInput,
                f"Unknown council {name!r}; use nserc, sshrc or cihr.",
                f"Conseil inconnu {name!r} ; utilisez nserc (CRSNG), sshrc (CRSH) ou cihr (IRSC).",
                lang,
            )
        if key not in chosen:
            chosen.append(key)
    return chosen


@dataclass(slots=True)
class Selection:
    entries: list[Entry]
    targets: list[Entry]
    not_published: list[str]
    catalogue_cached: bool


async def _select(
    councils: Sequence[str] | str | None,
    fiscal_year: int | None,
    fiscal_year_to: int | None,
    lang: str,
    deadline: float,
    team: bool = False,
) -> Selection:
    chosen = _councils(councils, lang)
    if fiscal_year is None and fiscal_year_to is not None:
        raise_localized(
            InvalidInput,
            "fiscal_year_to needs fiscal_year (the first year of the range).",
            "fiscal_year_to exige fiscal_year (la première année de la plage).",
            lang,
        )
    last = fiscal_year if fiscal_year_to is None else fiscal_year_to
    if fiscal_year is not None and last is not None and not 1900 <= fiscal_year <= last <= 2200:
        raise_localized(
            InvalidInput,
            "fiscal_year is the starting year of a fiscal year (2024 for April 2024 to March "
            "2025), and fiscal_year_to must not be earlier.",
            "fiscal_year est l'année de début d'un exercice (2024 pour avril 2024 à mars 2025), "
            "et fiscal_year_to ne doit pas la précéder.",
            lang,
        )
    entries, cached = await files.catalogue(lang, deadline)
    available = files.award_entries(entries)
    targets: list[Entry] = []
    missing: list[str] = []
    for council in chosen:
        years = sorted(year for (c, year) in available if c == council)
        if fiscal_year is None:
            # The latest full fiscal year; a quarterly in-year workbook has no amounts.
            full = [y for y in years if not available[(council, y)].in_year]
            wanted = (full or years)[-1:]
        else:
            wanted = list(range(fiscal_year, (last or fiscal_year) + 1))
        for year in wanted:
            entry = available.get((council, year))
            if entry is None:
                missing.append(f"{_short(council, lang)} {text.fiscal_label(year)}")
            else:
                targets.append(entry)
    if not targets:
        spans = "; ".join(_span(c, available, lang) for c in chosen)
        raise_localized(
            NotFound,
            f"No award file is published for that council and fiscal year. Available: {spans}.",
            f"Aucun fichier d'octrois n'est publié pour ce conseil et cet exercice. "
            f"Disponibles : {spans}.",
            lang,
        )
    if len(targets) > constants.MAX_FILES_PER_CALL:
        raise_localized(
            InvalidInput,
            f"This request would read {len(targets)} council-year files; one call reads at most "
            f"{constants.MAX_FILES_PER_CALL} (an NSERC year is up to 57 MB). Narrow it: name one "
            f"council, or a range of at most {constants.MAX_FILES_PER_CALL} fiscal years for one "
            "council (2 for all three), and repeat the call for the other years.",
            f"Cette requête lirait {len(targets)} fichiers conseil-exercice ; un appel en lit au "
            f"plus {constants.MAX_FILES_PER_CALL} (un exercice du CRSNG atteint 57 Mo). "
            f"Restreignez-la : un seul conseil, ou une plage d'au plus "
            f"{constants.MAX_FILES_PER_CALL} exercices pour un conseil (2 pour les trois), puis "
            "répétez l'appel pour les autres exercices.",
            lang,
        )
    team_files = 2 * sum(1 for e in targets if e.council != "cihr") if team else 0
    if team_files > constants.MAX_TEAM_FILES_PER_CALL:
        raise_localized(
            InvalidInput,
            f"include_team reads two more files for each NSERC or SSHRC year ({team_files} for "
            f"this request); one call reads at most {constants.MAX_TEAM_FILES_PER_CALL}. Narrow "
            "the years or drop include_team, and repeat the call for the others.",
            f"include_team lit deux fichiers de plus par exercice du CRSNG ou du CRSH "
            f"({team_files} pour cette requête) ; un appel en lit au plus "
            f"{constants.MAX_TEAM_FILES_PER_CALL}. Restreignez les exercices ou retirez "
            "include_team, puis répétez l'appel pour les autres.",
            lang,
        )
    parsed = await _parsed_bytes(targets, lang, deadline)
    if parsed > constants.MAX_PARSED_BYTES_PER_CALL:
        raise_localized(
            InvalidInput,
            f"This request would hold about {parsed / 1e6:.0f} MB of parsed rows in memory (a "
            "large NSERC year counts about 79 MB, a SSHRC year about 34 MB, a CIHR year about "
            f"36 MB); one call holds at most {constants.MAX_PARSED_BYTES_PER_CALL / 1e6:.0f}. "
            "Narrow it to fewer years or fewer councils, and repeat the call for the others "
            "(the files read stay on disk).",
            f"Cette requête garderait environ {parsed / 1e6:.0f} Mo de lignes lues en mémoire "
            "(un gros exercice du CRSNG compte environ 79 Mo, un exercice du CRSH environ 34 Mo, "
            f"un exercice des IRSC environ 36 Mo) ; un appel en garde au plus "
            f"{constants.MAX_PARSED_BYTES_PER_CALL / 1e6:.0f}. Restreignez-la à moins "
            "d'exercices ou de conseils, puis répétez l'appel pour les autres (les fichiers lus "
            "restent sur disque).",
            lang,
        )
    return Selection(entries, targets, missing, cached)


async def _parsed_bytes(targets: list[Entry], lang: str, deadline: float) -> float:
    """What the parsed rows of the files would take in memory, from the sizes they declare.

    A CSV file's size is read with a one-byte range request (kept six hours); a CIHR
    workbook's is in the portal's list.
    """
    total = 0.0
    for entry in targets:
        if entry.council == "cihr":
            size = entry.size or constants.CIHR_SIZE_DEFAULT
        else:
            size = (await files.probe(entry.url, lang, deadline))[0] or 0
        total += size * constants.PARSED_PER_FILE_BYTE[entry.council]
    return total


def _span(council: str, available: dict[tuple[str, int], Entry], lang: str) -> str:
    years = sorted(year for (c, year) in available if c == council)
    if not years:
        return f"{_short(council, lang)}: -"
    joiner = pick(lang, "to", "à")
    return (
        f"{_short(council, lang)} {text.fiscal_label(years[0])} {joiner} "
        f"{text.fiscal_label(years[-1])}"
    )


async def _load(targets: list[Entry], lang: str, deadline: float) -> tuple[list[Loaded], bool]:
    """Read the files: the councils side by side (three hosts), each council's years in turn.

    Within a host nothing is read in parallel (store.py takes the host's turn for each
    request), and every wait is bounded by the call's deadline: a file the call cannot
    finish raises UpstreamUnavailable naming it, and what was read of it stays on disk.
    """

    async def one_council(council: str) -> list[tuple[Loaded, bool]]:
        return [
            await files.load_awards(entry, lang, deadline)
            for entry in targets
            if entry.council == council
        ]

    councils = list(dict.fromkeys(entry.council for entry in targets))
    # Not asyncio.gather: when one council fails the others must stop at once, not go on
    # reading a server for a call that has already failed.
    groups = await gather_or_cancel(*(one_council(c) for c in councils))
    by_url = {loaded.url: (loaded, cached) for group in groups for loaded, cached in group}
    ordered = [by_url[entry.url] for entry in targets]
    return [loaded for loaded, _ in ordered], all(cached for _, cached in ordered)


# Filters ---------------------------------------------------------------------------


@dataclass(slots=True)
class Filters:
    query: list[str] = field(default_factory=list)
    recipient: list[str] = field(default_factory=list)
    institution: str = ""
    province_code: str | None = None
    province: str = ""
    program: str = ""
    program_raw: str = ""
    discipline: str = ""
    min_amount: float | None = None
    max_amount: float | None = None
    award_id: str = ""


def build_filters(
    *,
    query: str | None,
    recipient: str | None,
    institution: str | None,
    province: str | None,
    program: str | None,
    discipline: str | None,
    min_amount: float | None,
    max_amount: float | None,
    award_id: str | None,
    lang: str,
) -> Filters:
    if min_amount is not None and max_amount is not None and min_amount > max_amount:
        raise_localized(
            InvalidInput,
            "min_amount must not be above max_amount.",
            "min_amount ne doit pas dépasser max_amount.",
            lang,
        )
    for name, value in (
        ("query", query),
        ("recipient", recipient),
        ("institution", institution),
        ("province", province),
        ("program", program),
        ("discipline", discipline),
        ("award_id", award_id),
    ):
        if value is not None and not text.fold(value):
            raise_localized(
                InvalidInput,
                f"{name} has no letter or digit to search for.",
                f"{name} ne contient ni lettre ni chiffre à chercher.",
                lang,
            )
    return Filters(
        query=text.fold(query or "").split(),
        recipient=text.fold(recipient or "").split(),
        institution=text.fold(institution or ""),
        province_code=text.province_code(province or ""),
        province=text.fold(province or ""),
        program=text.fold(program or ""),
        program_raw=(program or "").strip().casefold(),
        discipline=text.fold(discipline or ""),
        min_amount=min_amount,
        max_amount=max_amount,
        award_id=(award_id or "").strip().casefold(),
    )


def _in_pair(pair: Pair, phrase: str) -> bool:
    return text.has_phrase(text.fold_name(pair[0]), phrase) or (
        pair[1] != pair[0] and text.has_phrase(text.fold_name(pair[1]), phrase)
    )


def _detail_text(value: Detail | None) -> Pair:
    if value is None:
        return ("", "")
    return value if isinstance(value, tuple) else (value, value)


def matches(award: Award, f: Filters) -> bool:
    """Whole words or whole values only, accents and case folded."""
    if f.award_id and f.award_id not in (
        award.award_id.casefold(),
        award.link_key.casefold(),
        str(award.details.get("funding_code", "")).casefold(),
    ):
        return False
    if f.province:
        if f.province_code:
            if award.province_code != f.province_code:
                return False
        elif not _in_pair(award.province, f.province):
            return False
    if f.min_amount is not None and (award.amount is None or award.amount < f.min_amount):
        return False
    if f.max_amount is not None and (award.amount is None or award.amount > f.max_amount):
        return False
    if f.institution and not _in_pair(award.institution, f.institution):
        return False
    if f.program:
        codes = {
            str(award.details.get(key, "")).casefold() for key in ("program_id", "program_code")
        }
        if f.program_raw not in codes - {""} and not _in_pair(award.program, f.program):
            return False
    if f.discipline and not (
        _in_pair(award.area, f.discipline)
        or any(
            _in_pair(_detail_text(award.details.get(key)), f.discipline)
            for key in layouts.DISCIPLINE_DETAILS[award.council]
        )
    ):
        return False
    if f.recipient and not text.has_words(text.fold(award.recipient), f.recipient):
        return False
    return not f.query or text.has_words(text.fold(f"{award.title} {award.keywords}"), f.query)


def _filter(loaded: list[Loaded], filters: Filters) -> list[tuple[Award, str]]:
    return [(a, item.url) for item in loaded for a in item.awards if matches(a, filters)]


# Output ----------------------------------------------------------------------------


def _row(award: Award, url: str, lang: str) -> AwardRow:
    details = {
        key: (_lang_pair(value, lang) if isinstance(value, tuple) else value)
        for key, value in award.details.items()
    }
    return AwardRow(
        council=award.council,
        fiscal_year=award.fiscal_year,
        fiscal_year_label=text.fiscal_label(award.fiscal_year),
        award_id=award.award_id,
        recipient=award.recipient or None,
        institution=_lang_pair(award.institution, lang) or None,
        province=_lang_pair(award.province, lang) or None,
        province_code=award.province_code,
        program=_lang_pair(award.program, lang) or None,
        title=award.title or None,
        keywords=award.keywords or None,
        amount_paid_in_fiscal_year=award.amount,
        research_area=_lang_pair(award.area, lang) or None,
        research_area_field=constants.AREA_FIELD[award.council],
        details=details,
        source_file=url,
    )


def _totals(rows: Sequence[tuple[Award, str]]) -> Totals:
    return Totals(
        payment_rows=len(rows),
        distinct_awards=len({(a.council, a.award_id) for a, _ in rows}),
        amount_paid=round(sum(a.amount for a, _ in rows if a.amount is not None), 2),
        rows_without_amount=sum(1 for a, _ in rows if a.amount is None),
    )


def _when(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value) if "," in value else datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _files_read(targets: list[Entry], loaded: list[Loaded]) -> list[FileRead]:
    return [
        FileRead(
            council=entry.council,
            fiscal_year=entry.fiscal_year or 0,
            fiscal_year_label=text.fiscal_label(entry.fiscal_year or 0),
            url=item.url,
            payment_rows=len(item.awards),
            last_modified=item.last_modified,
            in_year=item.in_year,
        )
        for entry, item in zip(targets, loaded, strict=True)
    ]


def _scope_notes(selection: Selection, loaded: list[Loaded], lang: str) -> list[str]:
    read = ", ".join(
        f"{_short(e.council, lang)} {text.fiscal_label(e.fiscal_year or 0)}"
        for e in selection.targets
    )
    notes = [
        pick(
            lang,
            f"Covers only the files read ({read}); other fiscal years need their own call "
            f"(at most {constants.MAX_FILES_PER_CALL} council-year files per call). Amounts are "
            "payments in a fiscal year (April to March) in nominal dollars, not award totals",
            f"Ne couvre que les fichiers lus ({read}) ; les autres exercices exigent leur propre "
            f"appel (au plus {constants.MAX_FILES_PER_CALL} fichiers conseil-exercice par appel). "
            "Les montants sont des paiements d'un exercice (avril à mars) en dollars courants, "
            "non des valeurs totales d'octroi",
        )
    ]
    if selection.not_published:
        listed = ", ".join(selection.not_published)
        notes.append(pick(lang, f"Not published yet or never: {listed}", f"Non publiés : {listed}"))
    if any(item.in_year for item in loaded):
        notes.append(
            pick(
                lang,
                "A CIHR quarterly workbook of a fiscal year under way lists awards but gives no "
                "amount paid",
                "Un classeur trimestriel des IRSC pour un exercice en cours liste les octrois "
                "sans montant versé",
            )
        )
    for entry, item in zip(selection.targets, loaded, strict=True):
        # SSHRC's FY2023 and FY2024 files each hold a few rows dated to an earlier year
        # (11 and 15 rows marked 2022, seen live 2026-11-29); the row's own year is kept.
        other = sum(1 for a in item.awards if a.fiscal_year != entry.fiscal_year)
        if other:
            label = f"{_short(entry.council, lang)} {text.fiscal_label(entry.fiscal_year or 0)}"
            notes.append(
                pick(
                    lang,
                    f"{other} rows of the {label} file state another fiscal year; each row is "
                    "reported under the fiscal year it states",
                    f"{other} lignes du fichier {label} indiquent un autre exercice ; chaque "
                    "ligne est rapportée sous l'exercice qu'elle indique",
                )
            )
    sshrc_years = [e.fiscal_year or 0 for e in selection.targets if e.council == "sshrc"]
    if len(sshrc_years) > 1 and min(sshrc_years) < 2020:
        notes.append(
            pick(
                lang,
                "SSHRC files before 2020 carry only the key `cle`, which is not always the same "
                "from one year to the next, so distinct_awards across those years can count an "
                "award twice",
                "Les fichiers du CRSH d'avant 2020 n'ont que la clé `cle`, qui change parfois "
                "d'une année à l'autre ; distinct_awards peut donc compter un octroi deux fois "
                "sur ces années",
            )
        )
    return notes


def _provenance(
    selection: Selection,
    loaded: list[Loaded],
    schema_name: str,
    cached: bool,
    notes: Sequence[str | None],
    lang: str,
) -> Provenance:
    councils = list(dict.fromkeys(e.council for e in selection.targets))
    page_lang = "fr" if lang == "fr" else "en"
    url = (
        constants.DATASET_PAGE.format(lang=page_lang, id=constants.DATASET_IDS[councils[0]])
        if len(councils) == 1
        else constants.PORTAL_PAGE.format(lang=page_lang)
    )
    dates = [d for d in (_when(item.last_modified) for item in loaded) if d]
    return make_provenance(
        source="research_awards",
        url=url,
        cached=cached,
        schema_name=schema_name,
        as_of=max(dates) if dates else None,
        coverage="; ".join(constants.COUNCIL_NAMES[c][1 if lang == "fr" else 0] for c in councils),
        limits=join_limits(*notes),
        licence=OGL_CANADA,
        commercial_use="allowed",
        lang=lang,
    )


# Tools -----------------------------------------------------------------------------


def _member(row: TeamRow, lang: str) -> TeamMember:
    return TeamMember(
        name=row.name,
        role=_lang_pair(row.role, lang) or None,
        institution=_lang_pair(row.institution, lang) or None,
        province=_lang_pair(row.province, lang) or None,
        country=_lang_pair(row.country, lang) or None,
    )


def _partner(row: TeamRow, lang: str) -> PartnerOrganization:
    return PartnerOrganization(
        organization=_lang_pair(row.institution, lang),
        organization_type=_lang_pair(row.organization_type, lang) or None,
        role=_lang_pair(row.role, lang) or None,
        province=_lang_pair(row.province, lang) or None,
        country=_lang_pair(row.country, lang) or None,
    )


async def _attach_team(
    page: list[tuple[Award, AwardRow]], entries: list[Entry], lang: str, deadline: float
) -> list[str]:
    notes: list[str] = []
    # The source file's year: a few rows state another one (SSHRC's FY2023 and FY2024 files
    # hold rows dated 2022) and their team is in the files of the year they were read from.
    for council, year in sorted({(a.council, a.file_year) for a, _ in page}):
        members, partners, missing = await files.load_team(council, year, entries, lang, deadline)
        for award, row in page:
            if (award.council, award.file_year) != (council, year):
                continue
            if "co_applicants" not in missing:
                row.co_applicants = [_member(m, lang) for m in members.get(award.link_key, [])]
            if "partners" not in missing:
                row.partners = [_partner(p, lang) for p in partners.get(award.link_key, [])]
        if missing:
            label = f"{_short(council, lang)} {text.fiscal_label(year)}"
            kinds = ", ".join(missing)
            notes.append(
                pick(
                    lang,
                    f"No file for {kinds} of {label}: those lists are null, not empty",
                    f"Aucun fichier pour {kinds} ({label}) : ces listes sont nulles, non vides",
                )
            )
    return notes


async def _attach_summaries(
    page: list[tuple[Award, AwardRow]],
    selection: Selection,
    loaded: list[Loaded],
    lang: str,
    deadline: float,
) -> list[str]:
    by_url = {item.url: item for item in loaded}
    notes: list[str] = []
    # NSERC's summaries are bytes of the file already on disk: no request is made for them.
    for award, row in page:
        if award.council == "nserc":
            row.summary = await files.csv_summary(by_url[row.source_file], award, lang)
    for entry in selection.targets:
        if entry.council != "cihr":
            continue
        wanted = {
            a.locator: a.award_id
            for a, r in page
            if r.source_file == entry.url and isinstance(a.locator, int)
        }
        if not wanted:
            continue
        body = await files.workbook_bytes(entry, lang, deadline)
        found = await files.parse_within(
            deadline, entry.url, lang, files.parse_cihr_abstracts, body, wanted
        )
        for award, row in page:
            if row.source_file == entry.url and isinstance(award.locator, int):
                row.summary = found.get(award.locator) or None
    if any(a.council == "sshrc" for a, _ in page):
        notes.append(
            pick(
                lang,
                "SSHRC publishes no project summary; its rows have summary null",
                "Le CRSH ne publie aucun résumé de projet ; ses lignes ont summary nul",
            )
        )
    return notes


async def search(
    *,
    councils: Sequence[str] | str | None = None,
    fiscal_year: int | None = None,
    fiscal_year_to: int | None = None,
    query: str | None = None,
    recipient: str | None = None,
    institution: str | None = None,
    province: str | None = None,
    program: str | None = None,
    discipline: str | None = None,
    min_amount: float | None = None,
    max_amount: float | None = None,
    award_id: str | None = None,
    include_team: bool = False,
    include_summary: bool = False,
    limit: int = constants.SEARCH_LIMIT_DEFAULT,
    offset: int = 0,
    lang: str = "en",
) -> SearchResult:
    if not 1 <= limit <= constants.SEARCH_LIMIT_MAX or offset < 0:
        raise_localized(
            InvalidInput,
            f"limit must be 1 to {constants.SEARCH_LIMIT_MAX} and offset 0 or more.",
            f"limit doit être de 1 à {constants.SEARCH_LIMIT_MAX} et offset de 0 ou plus.",
            lang,
        )
    if include_summary and limit > constants.SUMMARY_ROWS_MAX:
        raise_localized(
            InvalidInput,
            f"include_summary reads each row's summary from the source file: set limit to "
            f"{constants.SUMMARY_ROWS_MAX} or less (page with offset).",
            f"include_summary lit le résumé de chaque ligne dans le fichier source : fixez limit "
            f"à {constants.SUMMARY_ROWS_MAX} ou moins (paginez avec offset).",
            lang,
        )
    filters = build_filters(
        query=query,
        recipient=recipient,
        institution=institution,
        province=province,
        program=program,
        discipline=discipline,
        min_amount=min_amount,
        max_amount=max_amount,
        award_id=award_id,
        lang=lang,
    )
    # One deadline for the whole call, passed to every wait below it.
    deadline = store.new_deadline()
    selection = await _select(
        councils, fiscal_year, fiscal_year_to, lang, deadline, team=include_team
    )
    loaded, cached = await _load(selection.targets, lang, deadline)
    matched = _filter(loaded, filters)
    # Newest fiscal year first, then the largest payment.
    matched.sort(
        key=lambda pair: (
            -pair[0].fiscal_year,
            -(pair[0].amount if pair[0].amount is not None else float("-inf")),
            pair[0].council,
            pair[0].award_id,
        )
    )
    window = matched[offset : offset + limit]
    page = [(award, _row(award, url, lang)) for award, url in window]
    notes = _scope_notes(selection, loaded, lang)
    if include_team and page:
        notes.extend(await _attach_team(page, selection.entries, lang, deadline))
    if include_summary and page:
        notes.extend(await _attach_summaries(page, selection, loaded, lang, deadline))
    rows = fit_to_budget([row for _, row in page])
    shown_to = offset + len(rows)
    if shown_to < len(matched):
        notes.append(
            pick(
                lang,
                f"Returned rows {offset + 1 if rows else 0} to {shown_to} of {len(matched):,} "
                f"matching payment rows, newest fiscal year first; pass offset={shown_to} for "
                "the next page (totals cover every match)",
                f"Lignes {offset + 1 if rows else 0} à {shown_to} sur {len(matched)} lignes de "
                f"paiement correspondantes, exercice le plus récent d'abord ; passez "
                f"offset={shown_to} pour la page suivante (les totaux couvrent tout)",
            )
        )
    return SearchResult(
        awards=rows,
        returned_count=len(rows),
        offset=offset,
        limit=limit,
        totals=_totals(matched),
        amount_definition=pick(lang, _AMOUNT_EN, _AMOUNT_FR),
        files_read=_files_read(selection.targets, loaded),
        not_published=selection.not_published,
        provenance=_provenance(
            selection, loaded, "research_awards.SearchResult", cached, notes, lang
        ),
    )


def _group_key(award: Award, group_by: str, lang: str) -> str:
    unstated = pick(lang, "(not stated)", "(non précisé)")
    if group_by == "council":
        return _short(award.council, lang)
    if group_by == "fiscal_year":
        return text.fiscal_label(award.fiscal_year)
    if group_by == "institution":
        return _lang_pair(award.institution, lang) or unstated
    if group_by == "province":
        if award.province_code:
            return text.PROVINCE_NAMES[award.province_code][1 if lang == "fr" else 0]
        return _lang_pair(award.province, lang) or unstated
    # Programs and research areas are each council's own lists: keep them apart.
    value = award.program if group_by == "program" else award.area
    return f"{_short(award.council, lang)}: {_lang_pair(value, lang) or unstated}"


async def summarize(
    *,
    group_by: GroupBy = "council",
    councils: Sequence[str] | str | None = None,
    fiscal_year: int | None = None,
    fiscal_year_to: int | None = None,
    query: str | None = None,
    recipient: str | None = None,
    institution: str | None = None,
    province: str | None = None,
    program: str | None = None,
    discipline: str | None = None,
    min_amount: float | None = None,
    max_amount: float | None = None,
    top_n: int = constants.GROUPS_DEFAULT,
    lang: str = "en",
) -> SummaryResult:
    if not 1 <= top_n <= constants.GROUPS_MAX:
        raise_localized(
            InvalidInput,
            f"top_n must be 1 to {constants.GROUPS_MAX}.",
            f"top_n doit être de 1 à {constants.GROUPS_MAX}.",
            lang,
        )
    filters = build_filters(
        query=query,
        recipient=recipient,
        institution=institution,
        province=province,
        program=program,
        discipline=discipline,
        min_amount=min_amount,
        max_amount=max_amount,
        award_id=None,
        lang=lang,
    )
    deadline = store.new_deadline()
    selection = await _select(councils, fiscal_year, fiscal_year_to, lang, deadline)
    loaded, cached = await _load(selection.targets, lang, deadline)
    matched = _filter(loaded, filters)
    buckets: dict[str, list[tuple[Award, str]]] = {}
    for pair in matched:
        buckets.setdefault(_group_key(pair[0], group_by, lang), []).append(pair)
    groups: list[Group] = []
    for key, rows in buckets.items():
        totals = _totals(rows)
        in_councils = {a.council for a, _ in rows}
        groups.append(
            Group(
                key=key,
                council=next(iter(in_councils)) if len(in_councils) == 1 else None,
                amount_paid=totals.amount_paid,
                payment_rows=totals.payment_rows,
                distinct_awards=totals.distinct_awards,
                rows_without_amount=totals.rows_without_amount,
            )
        )
    if group_by == "fiscal_year":
        groups.sort(key=lambda g: g.key, reverse=True)
    else:
        groups.sort(key=lambda g: (-g.amount_paid, g.key))
    notes = _scope_notes(selection, loaded, lang)
    kept = groups[:top_n]
    if len(kept) < len(groups):
        rest = groups[top_n:]
        rest_amount = sum(g.amount_paid for g in rest)
        rest_rows = sum(g.payment_rows for g in rest)
        # Fiscal years are listed newest first, every other grouping by amount paid.
        if group_by == "fiscal_year":
            ranked = pick(
                lang,
                f"the newest {len(kept)} of {len(groups):,} fiscal years",
                f"les {len(kept)} exercices les plus récents sur {len(groups)}"
                if len(kept) > 1
                else f"l'exercice le plus récent sur {len(groups)}",
            )
        else:
            ranked = pick(
                lang,
                f"the top {len(kept)} of {len(groups):,} groups by amount paid",
                f"les {len(kept)} premiers groupes sur {len(groups)} selon le montant versé",
            )
        notes.append(
            pick(
                lang,
                f"Returned {ranked}; the other groups hold ${rest_amount:,.2f} in "
                f"{rest_rows:,} payment rows (totals cover every group). Raise top_n or add a "
                "filter",
                f"Retour : {ranked} ; les autres totalisent {fr_number(rest_amount, 2)} $ en "
                f"{rest_rows} lignes de paiement (les totaux couvrent tout). Augmentez top_n ou "
                "ajoutez un filtre",
            )
        )
    if group_by == "institution" and len({e.council for e in selection.targets}) > 1:
        notes.append(
            pick(
                lang,
                "Institution names are each council's own spelling, so one institution can "
                "appear as two groups",
                "Les noms d'établissement suivent la graphie de chaque conseil ; un même "
                "établissement peut donc former deux groupes",
            )
        )
    if group_by in ("fiscal_year", "institution", "province", "program", "research_area"):
        notes.append(
            pick(
                lang,
                "An award paid in two groups (two fiscal years, two institutions) is counted in "
                "each, so the groups' distinct_awards can add to more than the total",
                "Un octroi payé dans deux groupes (deux exercices, deux établissements) est "
                "compté dans chacun ; la somme des distinct_awards peut donc dépasser le total",
            )
        )
    return SummaryResult(
        group_by=group_by,
        groups=kept,
        group_count=len(groups),
        totals=_totals(matched),
        amount_definition=pick(lang, _AMOUNT_EN, _AMOUNT_FR),
        files_read=_files_read(selection.targets, loaded),
        not_published=selection.not_published,
        provenance=_provenance(
            selection, loaded, "research_awards.SummaryResult", cached, notes, lang
        ),
    )


async def list_files(
    *, council: str | None = None, fiscal_year: int | None = None, lang: str = "en"
) -> FilesResult:
    chosen = _councils(council, lang)
    deadline = store.new_deadline()
    entries, cached = await files.catalogue(lang, deadline)
    available = files.award_entries(entries)
    read_urls = {entry.url for entry in available.values()}
    listed = [
        e
        for e in entries
        if e.council in chosen and (fiscal_year is None or e.fiscal_year == fiscal_year)
    ]
    if not listed:
        spans = "; ".join(_span(c, available, lang) for c in chosen)
        raise_localized(
            NotFound,
            f"No file is listed for fiscal year {fiscal_year}. Available: {spans}.",
            f"Aucun fichier n'est listé pour l'exercice {fiscal_year}. Disponibles : {spans}.",
            lang,
        )
    sizes: dict[str, tuple[int | None, str | None]] = {}
    notes: list[str] = []
    if fiscal_year is not None:
        csv_entries = [e for e in listed if e.council != "cihr"]
        # One after the other: at most six one-byte requests, each in its host's turn.
        for entry in csv_entries:
            try:
                sizes[entry.url] = await files.probe(entry.url, lang, deadline)
            except NotFound:
                notes.append(
                    pick(
                        lang,
                        f"{entry.url} is listed on the portal but answers 404",
                        f"{entry.url} est listé sur le portail, mais répond 404",
                    )
                )
            except UpstreamUnavailable:
                # A host busy with another call, or down, must not fail a list of files.
                notes.append(
                    pick(
                        lang,
                        f"{entry.url} could not be asked for its size just now (its host is "
                        "busy or not answering): size and date are left empty",
                        f"{entry.url} n'a pas pu être interrogé sur sa taille à l'instant (son "
                        "hôte est occupé ou ne répond pas) : taille et date laissées vides",
                    )
                )
    else:
        notes.append(
            pick(
                lang,
                "The portal gives no size for NSERC and SSHRC files; pass fiscal_year to read "
                "the sizes and dates of that year's files from the councils' servers",
                "Le portail ne donne pas la taille des fichiers du CRSNG et du CRSH ; passez "
                "fiscal_year pour lire la taille et la date des fichiers de cet exercice sur "
                "les serveurs des conseils",
            )
        )
    notes.append(
        pick(
            lang,
            "fiscal_year is the starting year: 2025 is April 2025 to March 2026. NSERC award "
            "files from 2014 on are over 40 MB: they are read in 2 MB range requests, one at a "
            "time, at about 330 KB/s. A large year takes about 170 s, three calls of 75 s from a "
            "cold start (two such years about five), so a call can need repeating to finish",
            "fiscal_year est l'année de début : 2025 va d'avril 2025 à mars 2026. Les fichiers "
            "d'octrois du CRSNG depuis 2014 dépassent 40 Mo : ils sont lus par requêtes de plage "
            "de 2 Mo, une à la fois, à environ 330 Ko/s. Un gros exercice prend environ 170 s, "
            "soit trois appels de 75 s à froid (deux exercices environ cinq) ; un appel peut "
            "donc devoir être répété pour aboutir",
        )
    )
    listed.sort(key=lambda e: (-(e.fiscal_year or 0), constants.COUNCILS.index(e.council), e.kind))  # type: ignore[arg-type]
    rows = [
        AwardFile(
            council=e.council,
            fiscal_year=e.fiscal_year,
            fiscal_year_label=text.fiscal_label(e.fiscal_year) if e.fiscal_year else None,
            kind=e.kind,  # type: ignore[arg-type]
            name=e.name_fr if lang == "fr" else e.name_en,
            url=e.url,
            format=e.format,
            size_bytes=sizes.get(e.url, (e.size, None))[0],
            last_modified=sizes.get(e.url, (None, None))[1] or e.modified,
            in_year=e.in_year,
            read_by_search=e.url in read_urls,
        )
        for e in listed
    ]
    kept = fit_to_budget(rows)
    if len(kept) < len(rows):
        notes.append(
            pick(
                lang,
                f"Returned the newest {len(kept)} of {len(rows)} files; pass council or "
                "fiscal_year for the rest",
                f"Les {len(kept)} fichiers les plus récents sur {len(rows)} ; passez council ou "
                "fiscal_year pour les autres",
            )
        )
    page_lang = "fr" if lang == "fr" else "en"
    url = (
        constants.DATASET_PAGE.format(lang=page_lang, id=constants.DATASET_IDS[chosen[0]])
        if len(chosen) == 1
        else constants.PORTAL_PAGE.format(lang=page_lang)
    )
    dates = [d for d in (_when(r.last_modified) for r in kept) if d]
    return FilesResult(
        files=kept,
        count=len(kept),
        fiscal_years={c: _span(c, available, lang) for c in chosen},
        notes=notes,
        provenance=make_provenance(
            source="research_awards",
            url=url,
            cached=cached,
            schema_name="research_awards.FilesResult",
            as_of=max(dates) if dates else None,
            limits=join_limits(*notes),
            licence=OGL_CANADA,
            commercial_use="allowed",
            lang=lang,
        ),
    )
