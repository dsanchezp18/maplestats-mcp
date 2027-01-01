"""Client for the yearly transfer payment files of the Public Accounts of Canada."""

from __future__ import annotations

import re
from typing import NamedTuple

from maplestats_mcp.modules.ckan import client as ckan
from maplestats_mcp.modules.public_accounts import constants
from maplestats_mcp.modules.public_accounts.schemas import (
    TransferPayment,
    TransferPaymentSearchResult,
    TransferProgram,
    TransferProgramList,
)
from maplestats_mcp.shared import csv_files, file_download
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance, raise_localized
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError
from maplestats_mcp.shared.executor import run_parse
from maplestats_mcp.shared.i18n import pick
from maplestats_mcp.shared.limits import join_limits
from maplestats_mcp.shared.models import Provenance
from maplestats_mcp.shared.place_names import fold_name, with_elisions, without_apostrophes
from maplestats_mcp.shared.rate_limiter import get_limiter

_LIMITER = get_limiter(
    constants.SOURCE,
    rate=constants.RATE_LIMIT_PER_SECOND,
    capacity=constants.RATE_LIMIT_CAPACITY,
)
_FILE = re.compile(r"/pt-tp-(\d{4})(?:-(eng|fra))?\.csv$", re.IGNORECASE)
_FISCAL_YEAR = re.compile(r"(\d{4})(?:\s*[-/]\s*(\d{2}|\d{4}))?")
_GROUPED = re.compile(r"100[,\s]000")
_NOT_WORD = re.compile(r"[^\w ]+")


class Payment(NamedTuple):
    department: str
    program: str
    recipient: str
    city: str
    province: str
    country: str
    amount: float
    key: str  # the recipient's name, as _words() compares it


class Program(NamedTuple):
    portfolio: str
    department: str
    program: str
    total: float


class Year(NamedTuple):
    payments: list[Payment]
    programs: list[Program]


def _key(text: str) -> str:
    """Words in lower case without accents or punctuation, each led by a space."""
    return " " + " ".join(_NOT_WORD.sub(" ", with_elisions(fold_name(text))).split())


def _words(text: str) -> list[str]:
    """The words asked for, as they start a word of _key()."""
    plain = _NOT_WORD.sub(" ", without_apostrophes(fold_name(text)))
    return [f" {word}" for word in plain.split()]


def _has(words: list[str], key: str) -> bool:
    """Every word starts a word of `key`, so "agri" finds "Agriculture" but "ibm" not "Nibm"."""
    return all(word in key for word in words)


def _amount(text: str, url: str) -> float:
    try:
        return float(text or 0)
    except ValueError as exc:
        raise UpstreamError(f"public_accounts: {url} holds an amount of {text!r}.") from exc


def parse_year(body: bytes, url: str, lang: str) -> Year:
    """The recipients' payments and the programs' totals of one file, in one language."""
    rows = csv_files.parse_rows(body, url, constants.SOURCE)
    columns = csv_files.Columns(rows)
    suffix = "fra" if lang == "fr" else "eng"

    def column(stem: str) -> str | None:
        return columns.get(f"{stem}_{suffix}")

    recipient = column("Rcpt-nm-locn_Nm-lieu-bnfcrs")
    program = column("Rcpt-class_Cat-bnfcrs")
    department = column("Dept-name_Nom-min")
    portfolio = column("Min-portfolio_Portefeuille-min")
    paid = columns.get("Aggregate-payments_Versements-totalisant")
    spent = columns.get("Xpnd-current-yr_Dep-ex-courant")
    if None in (recipient, program, department, portfolio, paid):
        raise UpstreamError(
            f"public_accounts: {url} no longer has the expected columns; it has {columns.names}."
        )
    city, province, country = column("City_Ville"), column("Prov-Terr"), column("Country_Pays")
    # Departments, programs and places repeat thousands of times: keep one copy of each.
    seen: dict[str, str] = {}

    def text(row: dict[str, str], name: str | None) -> str:
        value = " ".join(row[name].split()) if name else ""
        return seen.setdefault(value, value)

    payments: list[Payment] = []
    totals: dict[tuple[str, str, str], float] = {}
    for row in rows:
        name = text(row, recipient)
        amount = _amount(row[paid or ""], url)
        total = _amount(row[spent], url) if spent else 0.0
        if name or amount:
            payments.append(
                Payment(
                    text(row, department),
                    text(row, program),
                    name,
                    text(row, city),
                    text(row, province),
                    text(row, country),
                    amount,
                    _key(name),
                )
            )
        if spent and (total or not name):
            at = (text(row, portfolio), text(row, department), text(row, program))
            totals[at] = totals.get(at, 0.0) + total
    return Year(payments, [Program(*at, total) for at, total in totals.items()])


async def _files(lang: str) -> dict[int, str]:
    """Each file's URL by the year its fiscal year starts in."""
    package = await ckan.get_dataset("federal", constants.PACKAGE_ID, lang)
    wanted = "fra" if lang == "fr" else "eng"
    files: dict[int, str] = {}
    for resource in package.resources:
        match = _FILE.search(resource.url or "")
        if match and (match.group(2) or wanted).lower() == wanted:
            files[int(match.group(1)) - 1] = resource.url or ""
    if not files:
        raise_localized(
            UpstreamError,
            "public_accounts: open.canada.ca lists no transfer payment file.",
            "public_accounts : ouvert.canada.ca ne liste aucun fichier de paiements de transfert.",
            lang,
        )
    return files


def _label(start: int) -> str:
    return f"{start}-{start + 1}"


async def _year(fiscal_year: str | None, lang: str) -> tuple[int, Year, str, bool]:
    start = None
    if fiscal_year and fiscal_year.strip():
        match = _FISCAL_YEAR.fullmatch(fiscal_year.strip())
        start = int(match.group(1)) if match else None
        end = match.group(2) if match else None
        if start is None or (end and int(end) % 100 != (start + 1) % 100):
            raise_localized(
                InvalidInput,
                f"fiscal_year {fiscal_year!r} is not a fiscal year; write it as 2025-2026, or "
                "2025 (the year it starts on April 1).",
                f"fiscal_year {fiscal_year!r} n'est pas un exercice ; écrivez 2025-2026, ou 2025 "
                "(l'année où il commence, le 1er avril).",
                lang,
            )
    files = await _files(lang)
    if start is None:
        start = max(files)
    if start not in files:
        raise_localized(
            NotFound,
            f"No transfer payment file for {_label(start)}; published years are "
            f"{_label(min(files))} to {_label(max(files))}.",
            f"aucun fichier de paiements de transfert pour {_label(start)} ; les exercices "
            f"publiés vont de {_label(min(files))} à {_label(max(files))}.",
            lang,
        )
    url = files[start]

    async def fetch() -> Year:
        downloaded = await file_download.download(
            url,
            allow_host=lambda host: host in constants.ALLOWED_HOSTS,
            limiter_for=lambda _host: _LIMITER,
            max_bytes=constants.MAX_FILE_BYTES,
            context=constants.SOURCE,
        )
        return await run_parse(parse_year, downloaded.body, url, lang)

    year, cached = await cached_fetch(
        f"public-accounts:{lang}:{url}", constants.CACHE_TTL_SECONDS, fetch
    )
    return start, year, url, cached


def _check_page(limit: int, offset: int, lang: str) -> None:
    if not 1 <= limit <= constants.LIMIT_MAX or offset < 0:
        raise_localized(
            InvalidInput,
            f"limit must be between 1 and {constants.LIMIT_MAX} and offset 0 or more "
            f"(got limit={limit}, offset={offset}).",
            f"limit doit être entre 1 et {constants.LIMIT_MAX} et offset positif ou nul "
            f"(reçu : limit={limit}, offset={offset}).",
            lang,
        )


def _province(value: str, start: int, lang: str) -> str:
    """The province's name as the file writes it in `lang`, folded."""
    if start < constants.FIRST_YEAR_WITH_PROVINCE:
        raise_localized(
            InvalidInput,
            f"The {_label(start)} file has no province column (it starts in 2018-2019). The "
            "place is in the recipient's name: put the province's words in recipient.",
            f"le fichier de {_label(start)} n'a pas de colonne de province (elle commence en "
            "2018-2019). Le lieu fait partie du nom du bénéficiaire : mettez les mots de la "
            "province dans recipient.",
            lang,
        )
    wanted = fold_name(value)
    for code, names in constants.PROVINCES.items():
        if wanted in (code.lower(), *map(fold_name, names)):
            return fold_name(names[1] if lang == "fr" else names[0])
    raise_localized(
        InvalidInput,
        f"Unknown province {value!r}; give a code: {', '.join(constants.PROVINCES)}.",
        f"province inconnue {value!r} ; donnez un code : {', '.join(constants.PROVINCES)}.",
        lang,
    )


def _shown(**filters: str | None) -> dict[str, str]:
    return {name: value.strip() for name, value in filters.items() if value and value.strip()}


def _provenance(
    schema: str, url: str, cached: bool, start: int, limits: str | None, lang: str
) -> Provenance:
    return make_provenance(
        source=constants.SOURCE,
        url=url,
        cached=cached,
        schema_name=f"public_accounts.{schema}",
        coverage=pick(
            lang,
            f"fiscal year {_label(start)} (April 1 to March 31)",
            f"exercice {_label(start)} (du 1er avril au 31 mars)",
        ),
        freshness=pick(
            lang,
            "published once a year, in the fall after the fiscal year ends",
            "publié une fois par année, à l'automne suivant la fin de l'exercice",
        ),
        limits=limits,
        lang=lang,
    )


async def search_transfer_payments(
    recipient: str | None = None,
    department: str | None = None,
    program: str | None = None,
    province: str | None = None,
    fiscal_year: str | None = None,
    limit: int = constants.LIMIT_DEFAULT,
    offset: int = 0,
    lang: str = "en",
) -> TransferPaymentSearchResult:
    _check_page(limit, offset, lang)
    start, year, url, cached = await _year(fiscal_year, lang)
    filters = _shown(recipient=recipient, department=department, program=program, province=province)
    place = _province(filters["province"], start, lang) if "province" in filters else None
    who = _words(filters.get("recipient", ""))
    dept = _words(filters.get("department", ""))
    what = _words(filters.get("program", ""))
    # Few distinct departments and programs: decide on each once.
    depts = {d for d in {p.department for p in year.payments} if _has(dept, _key(d))}
    programs = {g for g in {p.program for p in year.payments} if _has(what, _key(g))}
    found = [
        p
        for p in year.payments
        if _has(who, p.key)
        and p.department in depts
        and p.program in programs
        and (place is None or fold_name(p.province) == place)
    ]
    found.sort(key=lambda p: -p.amount)
    grouped = [p.amount for p in found if _GROUPED.search(p.recipient)]
    page = found[offset : offset + limit]
    limits = pick(
        lang,
        "Payments made in the year, not the value of agreements. Payments under $100,000 are "
        "one unnamed line per program (grouped), so a small recipient may not appear by name. "
        "One recipient can have several lines and spellings.",
        "Paiements versés dans l'exercice, et non la valeur des ententes. Les paiements "
        "inférieurs à 100 000 $ forment une seule ligne sans nom par programme (grouped) ; un "
        "petit bénéficiaire peut donc ne pas apparaître. Un même bénéficiaire peut avoir "
        "plusieurs lignes et plusieurs graphies.",
    )
    if place is not None:
        limits = join_limits(
            limits,
            pick(
                lang,
                "The grouped lines have no province, so a province total leaves them out",
                "Les lignes groupées n'ont pas de province ; un total provincial les exclut",
            ),
        )
    return TransferPaymentSearchResult(
        fiscal_year=_label(start),
        records=[
            TransferPayment(
                recipient=p.recipient or None,
                city=p.city or None,
                province=p.province or None,
                country=p.country or None,
                department=p.department or None,
                program=p.program or None,
                amount=p.amount,
                grouped=bool(_GROUPED.search(p.recipient)),
            )
            for p in page
        ],
        total_matched=len(found),
        returned_count=len(page),
        offset=offset,
        limit=limit,
        total_amount=sum(p.amount for p in found),
        grouped_amount=sum(grouped),
        filters=filters,
        dataset_url=constants.DATASET_PAGE.format(lang=lang),
        provenance=_provenance("TransferPaymentSearchResult", url, cached, start, limits, lang),
    )


async def list_transfer_programs(
    department: str | None = None,
    program: str | None = None,
    fiscal_year: str | None = None,
    limit: int = constants.LIMIT_DEFAULT,
    offset: int = 0,
    lang: str = "en",
) -> TransferProgramList:
    _check_page(limit, offset, lang)
    start, year, url, cached = await _year(fiscal_year, lang)
    if start < constants.FIRST_YEAR_WITH_PROGRAM_TOTALS:
        raise_localized(
            InvalidInput,
            f"The {_label(start)} file has no program totals (they start in 2009-2010). Use "
            "public_accounts_search_transfer_payments with program: total_amount adds up its "
            "lines.",
            f"le fichier de {_label(start)} n'a pas de totaux par programme (ils commencent en "
            "2009-2010). Utilisez public_accounts_search_transfer_payments avec program : "
            "total_amount additionne ses lignes.",
            lang,
        )
    filters = _shown(department=department, program=program)
    dept = _words(filters.get("department", ""))
    what = _words(filters.get("program", ""))
    found = [
        p for p in year.programs if _has(dept, _key(p.department)) and _has(what, _key(p.program))
    ]
    found.sort(key=lambda p: -p.total)
    page = found[offset : offset + limit]
    return TransferProgramList(
        fiscal_year=_label(start),
        programs=[
            TransferProgram(
                program=p.program or None,
                department=p.department or None,
                portfolio=p.portfolio or None,
                total_expenditure=p.total,
            )
            for p in page
        ],
        total_matched=len(found),
        returned_count=len(page),
        offset=offset,
        limit=limit,
        total_expenditure=sum(p.total for p in found),
        filters=filters,
        dataset_url=constants.DATASET_PAGE.format(lang=lang),
        provenance=_provenance("TransferProgramList", url, cached, start, None, lang),
    )
