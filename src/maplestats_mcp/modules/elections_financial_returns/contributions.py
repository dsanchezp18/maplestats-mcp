"""Elections Canada's "Search for Contributions" (www.elections.ca/WPAPPS/WPF/EN/CCS/):
the public register of contributions to candidates, leadership and nomination
contestants, registered associations and registered parties.

Same WPF web-forms platform as client.py, a different form. Everything below was read
from live answers on 2026-11-28 and 2026-11-29 with this project's own client:

- **The form** (`CCS/Index?returnStatus=1&reportOption=5&displayAdvancedSearch=False`)
  has: political entity types (`EntityTypeIds` 1 candidates, 2 leadership contestants,
  3 nomination contestants, 5 registered associations, 6 registered parties, or
  `SelectAllEntities=true`), candidate or contestant name (`EntityLastName`,
  `EntityFirstName`), party (`SelectedPartyIds`), return status, contributor name,
  contributor province, type of contributor, type of contribution (`ValueType`), an
  amount range and a date range. It has **no electoral district, city or association
  name field**. The page asks for "one or more political entities and at least one
  other search criteria".
- **A search** is a POST of the form to that URL. Unlike the candidate search in
  client.py it needs no warm-up GET (a POST from a new cookie jar was honoured). A
  search with matches answers HTTP 302 to `CCS/ContributionReport?...&queryId={guid}
  &totalRecordFound={n}&total200Pages={p}`: the portal's own count is in that address.
  A search with no match, or one the form refuses, answers HTTP 200 with the form
  again and a script that sets `errorType` ("info" for "No records were found that
  match the specified search criteria", "error" for a refusal such as "Please select
  one or more Political entities.") and `errorMsg`. A form with neither is a POST the
  portal ignored, never a result.
- **Names match by prefix, accents ignored**: contributor last name "Trem" returned
  Tremblay, "Venne-Hebert" returned Venne-Hébert, candidate last name "Carn" returned
  Carney. This module keeps only the rows where the name asked for is a whole word of
  the same part of the name returned (a last name against the last name, a first name
  against the first name; `recipient_contains` against the whole recipient name), and
  says how many rows that set aside. A first name that is another person's last name
  would otherwise match through the prefix rule.
- **Amounts** are plain numbers with no thousands separator in each language's own
  spelling: English "4394.78", French "4394,78" (live 2026-11-29, 208 rows and 70 rows
  read in both languages). The form's amount range takes the same spellings: the English
  form refuses "33,33" and the French one refuses "33.33" with "doit être un nombre", and
  neither takes a thousands separator. The same search once read $21,293.10 in English
  and $302,958.00 in French because the decimal comma was deleted.
- **The party list** has the same ids in both languages (48 parties on 2026-11-29) but
  another order and other labels; two parties are "Parti Uni du Canada" in French
  ("The United Party of Canada" and "United Party of Canada" in English).
- **A candidate or contestant name** with registered associations or parties selected is
  refused ("Candidate/Contestant Name cannot be used with the selected political
  entity.").
- **The rows**: `CCS/Download?...&queryId=...&downloadFormat=3` returns the whole
  result set as JSON (1 is CSV, 4 is XML) in the same session, with no visit to the
  report page first. A queryId asked for from another cookie jar answers HTTP 302 back
  to the form. The JSON's bytes are Windows-1252, not UTF-8. English keys:
  `EXPORT_HEADER`, `DETAIL_DATA` with `Contributor_last_name`, `City`, `Province`,
  `Postal_code`, `Political_party`, `Recipient_last_name`, `Date_received`
  ("Jan 25, 2024"), `Fiscal_year_or_event_date`, `Financial_report`,
  `Part_No_of_the_return`, `Type_of_contributor`, `Monetary`, `Non_monetary`. French
  keys: `RUBRIQUE_EXPORTER`, `DONNÉES_DÉTAIL` with `Nom_de_famille_du_donateur`,
  `Date_reçue` ("25 janv. 2024") and so on.
- The report page itself shows 200 rows a page (about 420 KB of HTML each) and sorts by
  contributor name; its sort order is changed through several session-bound calls. The
  export is one request for every row, so rows are read from it and sorted here.
- **The same contribution can be listed twice**: a registered party's quarterly return
  and its annual return both list it (Bloc Québécois, January 2024: 208 rows as
  submitted, 73 from the quarterly return and 135 from the annual one).

Privacy: the export carries each contributor's postal code. It is never read into a
row, so it reaches neither a result nor the cache. The register has no street address.
"""

from __future__ import annotations

import asyncio
import html as html_lib
import json
import math
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from typing import Any, NamedTuple
from urllib.parse import urlencode

import httpx
from bs4 import BeautifulSoup

from maplestats_mcp.modules.elections_financial_returns import client as returns_client
from maplestats_mcp.modules.elections_financial_returns import constants
from maplestats_mcp.modules.elections_financial_returns.schemas import (
    Contribution,
    ContributionGroup,
    ContributionSearchResult,
    ContributionSummary,
    FilterOption,
)
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import InvalidInput, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.fr_typography import fr_or_en, lang_error
from maplestats_mcp.shared.http import new_client
from maplestats_mcp.shared.i18n import call_lang
from maplestats_mcp.shared.limits import join_limits

_NAME = "elections_financial_returns:contributions"

# Its own cookie jar: the candidate-return tools keep a selected candidate in their
# session, and a contributions search must never land in it.
_client = new_client(http2=False, timeout=constants.CONTRIBUTIONS_TIMEOUT_SECONDS)
# A queryId belongs to the session that made it, so a search and its download run as one
# unit; calls take turns (the portal is asked one request at a time).
_SESSION_LOCK = asyncio.Lock()

GROUP_BY = ("recipient", "party", "year", "province", "contributor_type", "financial_report")

# The export's keys, English then French, for each field kept. Postal_code / Code_postal
# is deliberately absent.
_KEYS: dict[str, tuple[str, str]] = {
    "contributor_last_name": ("Contributor_last_name", "Nom_de_famille_du_donateur"),
    "contributor_first_name": ("Contributor_first_name", "Prénom_du_donateur"),
    "contributor_middle_initial": ("Contributor_middle_initial", "Initiale_du_donateur"),
    "city": ("City", "Ville"),
    "province": ("Province", "Province"),
    "party": ("Political_party", "Parti_politique"),
    "recipient_last_name": ("Recipient_last_name", "Nom_de_famille_du_destinataire"),
    "recipient_first_name": ("Recipient_first_name", "Prénom_du_destinataire"),
    "recipient_middle_initial": ("Recipient_middle_initial", "Initiale_du_destinataire"),
    "date_received": ("Date_received", "Date_reçue"),
    "fiscal_year_or_event_date": (
        "Fiscal_year_or_event_date",
        "L_exercice_ou_la_date_de_l_événement",
    ),
    "financial_report": ("Financial_report", "Rapports_financiers"),
    "return_part": ("Part_No_of_the_return", "No_de_partie_du_rapport"),
    "contributor_type": ("Type_of_contributor", "Type_de_donatour"),
    "monetary": ("Monetary", "Monétaire"),
    "non_monetary": ("Non_monetary", "Non_monétaire"),
}
_DETAIL_KEYS = ("DETAIL_DATA", "DONNÉES_DÉTAIL")

# Month abbreviations of both exports, accents and the final period removed; "juil"
# is tested before "jui".
_MONTHS = (
    ("jan", 1),
    ("fev", 2),
    ("feb", 2),
    ("mar", 3),
    ("avr", 4),
    ("apr", 4),
    ("mai", 5),
    ("may", 5),
    ("juil", 7),
    ("jul", 7),
    ("jui", 6),
    ("jun", 6),
    ("aou", 8),
    ("aug", 8),
    ("sep", 9),
    ("oct", 10),
    ("nov", 11),
    ("dec", 12),
)


def _fold(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text)
    return "".join(c for c in plain if not unicodedata.combining(c)).casefold()


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", _fold(text))


def _has_words(value: str, wanted: str) -> bool:
    """Whether `wanted`'s words are a run of whole words of `value`, accents and case folded."""
    need = _words(wanted)
    have = _words(value)
    if not need:
        return True
    return any(have[i : i + len(need)] == need for i in range(len(have) - len(need) + 1))


def _parse_fiscal(text: str) -> str | None:
    """A fiscal year or event date as 2024-12-31, or as 2024 when the cell is only a year
    (ISO 8601's year-only form); None when it is neither. Every cell read live on
    2026-11-29 was a full date, in both languages, over 12 searches of every kind of
    recipient; a year-only cell was reported by a review and is kept, not dropped."""
    if re.fullmatch(r"[0-9]{4}", text):
        return text
    return _parse_date(text)


def _parse_date(text: str) -> str | None:
    """ "Jan 25, 2024" or "25 janv. 2024" as 2024-01-25; None when it is not such a date."""
    numbers = re.findall(r"\d+", text)
    letters = re.search(r"[^\W\d_]+", _fold(text))
    if len(numbers) != 2 or letters is None:
        return None
    month = next((m for prefix, m in _MONTHS if letters.group(0).startswith(prefix)), None)
    day, year = int(numbers[0]), int(numbers[1])
    if month is None:
        return None
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


# An amount as each language's export writes it. Both exports had plain numbers with no
# thousands separator (live 2026-11-29), so a separator is never expected, but each
# language's own is accepted so that a change at the portal is read right, not 100 times
# wrong. A comma is a thousands separator in English and the decimal mark in French:
# deleting every comma, as this module first did, read French "106,25" as 10,625.
_AMOUNT_FORMS = {
    "en": re.compile(r"-?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?"),
    "fr": re.compile(r"-?(?:[0-9]{1,3}(?:[ \u00a0\u202f][0-9]{3})+|[0-9]+)(?:,[0-9]+)?"),
}


def _parse_amount(value: object, lang: str) -> float | None:
    """An amount written the way `lang`'s export writes it; None when it is not one.

    The other language's spelling is not guessed at ("33,33" is no English amount and
    "33.33" no French one), so a cell is never read a hundred times too large.
    """
    text = str(value).strip()
    if not _AMOUNT_FORMS[lang].fullmatch(text):
        return None
    if lang == "fr":
        text = re.sub(r"[ \u00a0\u202f]", "", text).replace(",", ".")
    else:
        text = text.replace(",", "")
    number = float(text)
    return number if math.isfinite(number) else None


def _read_amount(row: dict[str, Any], field: str, lang: str) -> float | None:
    """A row's amount; None when the cell is empty, UpstreamError when it cannot be read.

    An amount that is not read must not become a zero in a total, so a cell that is
    not an amount in the language's spelling stops the search.
    """
    text = _cell(row, field)
    if not text:
        return None
    amount = _parse_amount(text, lang)
    if amount is None:
        column = _KEYS[field][1 if lang == "fr" else 0]
        shape = "4394,78" if lang == "fr" else "4394.78"
        raise lang_error(
            UpstreamError,
            lang,
            f"{_NAME}: the export has {column} {text!r}, which is not an amount written the "
            f"way the {lang.upper()} export writes them ({shape}), so no total can be trusted.",
            f"{_NAME} : l'export contient {column} {text!r}, qui n'est pas un montant écrit "
            f"comme l'export {lang.upper()} les écrit ({shape}) ; aucun total n'est fiable.",
        )
    return amount


def _cell(row: dict[str, Any], field: str) -> str:
    english, french = _KEYS[field]
    value = row.get(english, row.get(french))
    return "" if value is None else str(value).strip()


@dataclass
class _Tally:
    """One group of a summary: its rows, its sums in cents and the returns they come from."""

    count: int = 0
    cents: int = 0
    other_cents: int = 0
    reports: set[str] = field(default_factory=set)


class _Entry(NamedTuple):
    """An export row and the two parts of the recipient's name that the filters compare.

    `Contribution.recipient` joins them ("Carney, Mark"), so a last-name criterion could
    not be compared with the last name alone from it.
    """

    contribution: Contribution
    recipient_last: str
    recipient_first: str


def _row(row: dict[str, Any], lang: str) -> _Entry:
    """One export row. Only the fields of _KEYS are read: the postal code is left behind."""
    recipient_last = _cell(row, "recipient_last_name")
    recipient_first = _cell(row, "recipient_first_name")
    recipient = recipient_last
    first = " ".join(
        part for part in (recipient_first, _cell(row, "recipient_middle_initial")) if part
    )
    if first:
        recipient = f"{recipient}, {first}"
    contribution = Contribution(
        contributor_last_name=_cell(row, "contributor_last_name"),
        contributor_first_name=_cell(row, "contributor_first_name"),
        contributor_middle_initial=_cell(row, "contributor_middle_initial"),
        city=_cell(row, "city"),
        province=_cell(row, "province"),
        contributor_type=_cell(row, "contributor_type"),
        party=_cell(row, "party"),
        recipient=recipient,
        date_received=_parse_date(_cell(row, "date_received")),
        fiscal_year_or_event_date=_parse_fiscal(_cell(row, "fiscal_year_or_event_date")),
        financial_report=_cell(row, "financial_report"),
        return_part=_cell(row, "return_part"),
        monetary=_read_amount(row, "monetary", lang),
        non_monetary=_read_amount(row, "non_monetary", lang),
    )
    return _Entry(contribution, recipient_last, recipient_first)


def _index_url(status_code: str, lang: str) -> str:
    return (
        f"{constants.CONTRIBUTIONS_URLS[lang]}/Index?returnStatus={status_code}"
        "&reportOption=5&displayAdvancedSearch=False"
    )


async def _send(
    method: str, url: str, lang: str, *, data: dict[str, Any] | None = None
) -> httpx.Response:
    """One request to the portal, rate-limited, with the module's typed errors."""
    await returns_client._LIMITER.acquire()
    try:
        response = await _client.request(method, url, data=data)
    except httpx.HTTPError as exc:
        raise lang_error(
            UpstreamUnavailable,
            lang,
            f"{_NAME} did not respond in time. A wide search can take the portal over a "
            "minute: narrow the dates or add a name, or try again shortly.",
            f"{_NAME} n'a pas répondu à temps. Une recherche large peut prendre plus d'une "
            "minute au portail : resserrez les dates ou ajoutez un nom, ou réessayez sous peu.",
        ) from exc
    status = response.status_code
    if status >= 400:
        raise lang_error(
            UpstreamUnavailable if status >= 500 else UpstreamError,
            lang,
            f"{_NAME} returned HTTP {status}.",
            f"{_NAME} a renvoyé HTTP {status}.",
        )
    return response


def _form_message(page: str) -> tuple[str, str]:
    """The (errorType, errorMsg) a form page sets in its script; ("", "") when it sets none."""
    kind = re.search(r'errorType\s*=\s*"([^"]*)"', page)
    message = re.search(r'errorMsg\s*=\s*"(.*?)";', page, re.DOTALL)
    text = html_lib.unescape(message.group(1)) if message else ""
    return (kind.group(1) if kind else "", " ".join(text.split()))


def _parse_export(content: bytes, total: int, lang: str) -> list[_Entry]:
    """The rows of a JSON export, or UpstreamError when it is not the search's export."""
    try:
        body = json.loads(returns_client._decode(content))
    except json.JSONDecodeError as exc:
        raise lang_error(
            UpstreamError,
            lang,
            f"{_NAME}: the export is not JSON.",
            f"{_NAME} : l'export n'est pas du JSON.",
        ) from exc
    rows = next((body[key] for key in _DETAIL_KEYS if isinstance(body, dict) and key in body), None)
    last_name = _KEYS["contributor_last_name"]
    if (
        not isinstance(rows, list)
        or not all(isinstance(row, dict) for row in rows)
        or (rows and not any(key in rows[0] for key in last_name))
    ):
        raise lang_error(
            UpstreamError,
            lang,
            f"{_NAME}: the export does not have the expected rows and columns.",
            f"{_NAME} : l'export n'a pas les lignes et les colonnes attendues.",
        )
    if len(rows) != total:
        raise lang_error(
            UpstreamError,
            lang,
            f"{_NAME}: the export has {len(rows)} rows where the portal counted {total}, so "
            "it is not read. Try again shortly.",
            f"{_NAME} : l'export compte {len(rows)} lignes alors que le portail en annonçait "
            f"{total} ; il n'est pas lu. Réessayez sous peu.",
        )
    return [_row(row, lang) for row in rows]


async def _search_once(status_code: str, form: dict[str, Any], lang: str) -> dict[str, Any] | None:
    """One search and its export. None when the portal ignored the POST or lost the session."""
    base = constants.CONTRIBUTIONS_URLS[lang]
    answer = await _send("POST", _index_url(status_code, lang), lang, data=form)
    if answer.status_code == 200:
        kind, message = _form_message(answer.text)
        if kind == "info":
            return {"total": 0, "rows": []}
        if kind == "error":
            raise lang_error(
                InvalidInput,
                lang,
                f"{_NAME}: the portal refused the search: {message}",
                f"{_NAME} : le portail a refusé la recherche : {message}",
            )
        return None
    location = answer.headers.get("location", "")
    query_id = re.search(r"queryId=([0-9a-fA-F]+)", location)
    found = re.search(r"totalRecordFound=(\d+)", location)
    pages = re.search(r"total200Pages=(\d+)", location)
    if "ContributionReport" not in location or not (query_id and found and pages):
        return None
    total = int(found.group(1))
    if total > constants.CONTRIBUTIONS_MAX_ROWS:
        return {"total": total, "rows": None}
    export = await _send(
        "GET",
        f"{base}/Download?returnStatus={status_code}&reportOption=5&queryId={query_id.group(1)}"
        f"&current200Page=1&total200Pages={pages.group(1)}&totalRecordFound={total}"
        f"&downloadFormat={constants.DOWNLOAD_FORMAT_JSON}",
        lang,
    )
    if export.status_code != 200:
        # A lost session sends the download back to the form (HTTP 302).
        return None
    return {"total": total, "rows": _parse_export(export.content, total, lang)}


async def _read_search(
    status_code: str, form: dict[str, Any], lang: str
) -> tuple[dict[str, Any], bool]:
    """The portal's count and the rows of one search (cached), retried once on a lost session."""
    cache_key = f"elections-financial-returns:contributions:{lang}:{sorted(form.items())}"

    async def fetch() -> dict[str, Any]:
        async with _SESSION_LOCK:
            result = await _search_once(status_code, form, lang)
            if result is None:
                # A new jar, so the retry starts a new session rather than reuse a lost one.
                _client.cookies.clear()
                result = await _search_once(status_code, form, lang)
            if result is None:
                raise lang_error(
                    UpstreamError,
                    lang,
                    f"{_NAME}: the portal returned its search form with no result and no "
                    "message, twice, so no result can be trusted. Try again shortly.",
                    f"{_NAME} : le portail a renvoyé deux fois son formulaire de recherche sans "
                    "résultat ni message ; aucun résultat n'est fiable. Réessayez sous peu.",
                )
            return result

    return await cached_fetch(cache_key, constants.CACHE_TTL_SECONDS, fetch)


async def list_parties(lang: str = "en") -> list[FilterOption]:
    """The form's own party list (id and name in the language asked for), cached."""
    url = _index_url(constants.RETURN_STATUS["submitted"], lang)

    async def fetch() -> list[FilterOption]:
        async with _SESSION_LOCK:
            # Errors in the call's language: _party reads the other language's list too.
            response = await _send("GET", url, call_lang())
        parties = returns_client._parse_select_options(
            BeautifulSoup(response.text, "html.parser"), "PartyList"
        )
        if response.status_code != 200 or not parties:
            raise lang_error(
                UpstreamError,
                call_lang(),
                f"{_NAME}: the search form came back without its party list.",
                f"{_NAME} : le formulaire de recherche est revenu sans sa liste de partis.",
            )
        return parties

    parties, _ = await cached_fetch(
        f"elections-financial-returns:contributions:parties:{lang}",
        constants.CACHE_TTL_SECONDS,
        fetch,
    )
    return parties


async def _party(party: str, lang: str) -> FilterOption:
    """The form's party for an id, a full name, or words that name exactly one party.

    The name may be in either language ("Parti conservateur" in an English search,
    "Conservative" in a French one): both lists are read and matched together, by id
    (48 parties, the same ids in both on 2026-11-29). The party returned is the search
    language's own, so its label is the one the portal shows in that language.
    """
    parties = await list_parties(lang)
    other = {p.id: p.label for p in await list_parties("fr" if lang == "en" else "en")}

    def labels(p: FilterOption) -> list[str]:
        return [label for label in (p.label, other.get(p.id, "")) if label]

    wanted = party.strip()
    by_id = [p for p in parties if p.id == wanted]
    exact = [p for p in parties if any(_fold(label) == _fold(wanted) for label in labels(p))]
    partial = [p for p in parties if any(_has_words(label, wanted) for label in labels(p))]
    for matches in (by_id, exact, partial):
        if len(matches) == 1:
            return matches[0]
    shown = partial if len(partial) > 1 else parties
    names = "; ".join(f"{p.label} ({p.id})" for p in shown)
    raise lang_error(
        InvalidInput,
        lang,
        f"party {party!r} names {'several parties' if len(partial) > 1 else 'no party'} of "
        f"the portal's list. Use one of: {names}.",
        f"party {party!r} désigne {'plusieurs partis' if len(partial) > 1 else 'aucun parti'} "
        f"de la liste du portail. Utilisez l'un de : {names}.",
    )


def _iso(value: str, name: str, lang: str) -> str:
    try:
        return date.fromisoformat(value.strip()).isoformat()
    except ValueError as exc:
        raise lang_error(
            InvalidInput,
            lang,
            f"{name} must be a date written YYYY-MM-DD, got {value!r}.",
            f"{name} doit être une date écrite AAAA-MM-JJ ; reçu {value!r}.",
        ) from exc


def _amount(value: float | None, name: str, lang: str) -> str:
    if value is None:
        return ""
    if not math.isfinite(value) or value < 0:
        raise lang_error(
            InvalidInput,
            lang,
            f"{name} must be a dollar amount of 0 or more, got {value!r}.",
            f"{name} doit être un montant en dollars de 0 ou plus ; reçu {value!r}.",
        )
    return str(int(value)) if float(value).is_integer() else f"{value:.2f}"


def _form_amount(text: str, lang: str) -> str:
    """An amount as `lang`'s form takes it: the French form refuses "106.20" (it answers
    "doit être un nombre inférieur à 9999999999.99", checked live 2026-11-29) and takes
    "106,20"; the English form takes the dot and refuses the comma."""
    return text.replace(".", ",") if lang == "fr" else text


async def _prepare(
    *,
    recipient_type: str,
    party: str,
    recipient_last_name: str,
    recipient_first_name: str,
    recipient_contains: str,
    contributor_last_name: str,
    contributor_first_name: str,
    province: str,
    contributor_type: str,
    contribution_type: str,
    amount_min: float | None,
    amount_max: float | None,
    date_from: str,
    date_to: str,
    return_status: str,
    lang: str,
) -> tuple[str, dict[str, Any], dict[str, str]]:
    """Check the arguments; returns the return-status code, the form and the criteria."""
    status_code = returns_client._resolve(
        constants.RETURN_STATUS, return_status, "return_status", lang
    )
    kind_code = returns_client._resolve(
        constants.CONTRIBUTION_KINDS, contribution_type, "contribution_type", lang
    )
    recipient_last_name = recipient_last_name.strip()
    recipient_first_name = recipient_first_name.strip()
    contributor_last_name = contributor_last_name.strip()
    contributor_first_name = contributor_first_name.strip()
    date_from = _iso(date_from, "date_from", lang) if date_from.strip() else ""
    date_to = _iso(date_to, "date_to", lang) if date_to.strip() else ""
    if date_from and date_to and date_from > date_to:
        raise lang_error(
            InvalidInput,
            lang,
            f"date_from ({date_from}) is after date_to ({date_to}).",
            f"date_from ({date_from}) est postérieure à date_to ({date_to}).",
        )
    low = _amount(amount_min, "amount_min", lang)
    high = _amount(amount_max, "amount_max", lang)
    if amount_min is not None and amount_max is not None and amount_min > amount_max:
        raise lang_error(
            InvalidInput,
            lang,
            f"amount_min ({low}) is more than amount_max ({high}).",
            f"amount_min ({low}) dépasse amount_max ({high}).",
        )
    # The portal asks for an entity and "at least one other search criteria"; a search
    # by entity type alone did not answer in 30 s (2026-11-29), and a party or a province
    # alone matches hundreds of thousands of rows. A name or a closed date range is asked
    # for here so the portal is not sent a search this module would then refuse to read.
    closed_range = bool(date_from and date_to)
    if not (contributor_last_name or recipient_last_name or closed_range):
        raise lang_error(
            InvalidInput,
            lang,
            "Give contributor_last_name, recipient_last_name, or both date_from and date_to: "
            "the portal needs a criterion besides the recipient type, and this tool reads a "
            f"search only up to {constants.CONTRIBUTIONS_MAX_ROWS:,} contributions.",
            "Donnez contributor_last_name, recipient_last_name, ou date_from et date_to "
            "ensemble : le portail exige un critère en plus du type de destinataire, et cet "
            f"outil ne lit une recherche que jusqu'à {constants.CONTRIBUTIONS_MAX_ROWS} "
            "contributions.",
        )
    # Only criteria the portal itself searches on narrow a search: a candidate or
    # contestant's name and a party. recipient_contains is applied to the rows after the
    # portal has answered, so it never reaches the portal (the form has no field for it)
    # and a recipient type alone is too wide; neither counts.
    named_recipient = bool(recipient_last_name or party.strip())
    # The register holds names as filed, with no identity behind them: a name alone would
    # list every filing under it since the register began, a question about a name rather
    # than about a recipient or a period.
    if contributor_last_name and not (closed_range or named_recipient):
        raise lang_error(
            InvalidInput,
            lang,
            "contributor_last_name needs a recipient the portal can search for "
            "(recipient_last_name or party) or both date_from and date_to: the register "
            "lists contributions as recipients filed them, and a name alone would return "
            "every filing under it since the register began. recipient_contains is applied "
            "after the search and does not narrow it.",
            "contributor_last_name exige un destinataire que le portail peut chercher "
            "(recipient_last_name ou party) ou date_from et date_to ensemble : le registre "
            "énumère les contributions telles que les destinataires les ont déclarées, et un "
            "nom seul renverrait toutes les déclarations à ce nom depuis le début du "
            "registre. recipient_contains s'applique après la recherche et ne la resserre pas.",
        )
    # A closed date range is the only thing that narrows the search unless a candidate's
    # name or a party does, and a long span reads the register in bulk (the 10,000-row
    # limit below still applies): one year at a time. A contributor name does not lift it:
    # it is the open-ended question the range is there to bound.
    if closed_range and not named_recipient:
        days = (date.fromisoformat(date_to) - date.fromisoformat(date_from)).days + 1
        cap = constants.CONTRIBUTIONS_MAX_SPAN_DAYS
        if days > cap:
            raise lang_error(
                InvalidInput,
                lang,
                f"Unless recipient_last_name or party narrows the search, date_from and "
                f"date_to may span at most {cap} days (one year), got {days} days: search "
                "one year at a time, or add recipient_last_name or party.",
                f"À moins que recipient_last_name ou party ne resserre la recherche, "
                f"date_from et date_to couvrent au plus {cap} jours (un an) ; reçu {days} "
                "jours : cherchez une année à la fois, ou ajoutez recipient_last_name ou party.",
            )
    if (contributor_first_name and not contributor_last_name) or (
        recipient_first_name and not recipient_last_name
    ):
        raise lang_error(
            InvalidInput,
            lang,
            "A first name needs its last name (contributor_last_name or recipient_last_name).",
            "Un prénom exige son nom de famille (contributor_last_name ou recipient_last_name).",
        )

    people = ["candidates", "leadership_contestants", "nomination_contestants"]
    form: dict[str, Any] = {
        "SelectAllEntities": "false",
        "EntityLastName": recipient_last_name,
        "EntityFirstName": recipient_first_name,
        "SelectAllParties": "false",
        "ReturnStatus": status_code,
        "ContributorLastName": contributor_last_name,
        "ContributorFirstName": contributor_first_name,
        "SelectedProvinceId": "-1",
        "SelectAllContribClasses": "true",
        "ValueType": kind_code,
        "ContributionRangeFrom": _form_amount(low, lang),
        "ContributionRangeTo": _form_amount(high, lang),
        "FromDate": date_from,
        "ToDate": date_to,
        "Find": constants.CONTRIBUTIONS_FIND_BUTTON[lang],
        "focusid": "",
    }
    criteria: dict[str, str] = {"recipient_type": recipient_type, "return_status": return_status}
    if recipient_type == "all":
        if recipient_last_name:
            # The portal refuses a candidate or contestant name while associations or
            # parties are selected, so "all" means the three kinds of people here.
            form["EntityTypeIds"] = [constants.CONTRIBUTION_ENTITY_TYPES[k] for k in people]
            criteria["recipient_type"] = ", ".join(people)
        else:
            form["SelectAllEntities"] = "true"
    else:
        form["EntityTypeIds"] = returns_client._resolve(
            constants.CONTRIBUTION_ENTITY_TYPES, recipient_type, "recipient_type", lang
        )
        if recipient_last_name and recipient_type not in people:
            raise lang_error(
                InvalidInput,
                lang,
                "recipient_last_name applies to candidates and contestants only (the portal "
                "refuses it for registered associations and parties). For an association or "
                "a party use party, and recipient_contains for words of its name.",
                "recipient_last_name ne vaut que pour les candidats (le portail le refuse pour "
                "les associations et les partis enregistrés). Pour une association ou un parti, "
                "utilisez party, et recipient_contains pour des mots de son nom.",
            )
    if party.strip():
        chosen = await _party(party, lang)
        form["SelectedPartyIds"] = chosen.id
        criteria["party"] = chosen.label
    if province.strip():
        code = province.strip().upper()
        form["SelectedProvinceId"] = returns_client._resolve(
            constants.CONTRIBUTION_PROVINCE_IDS, code, "province", lang
        )
        criteria["province"] = code
    if contributor_type != "all":
        form["SelectAllContribClasses"] = "false"
        form["SelectedContribClassIds"] = returns_client._resolve(
            constants.CONTRIBUTOR_TYPES, contributor_type, "contributor_type", lang
        )
        criteria["contributor_type"] = contributor_type
    if contribution_type != "all":
        criteria["contribution_type"] = contribution_type
    for name, value in (
        ("recipient_last_name", recipient_last_name),
        ("recipient_first_name", recipient_first_name),
        ("recipient_contains", recipient_contains.strip()),
        ("contributor_last_name", contributor_last_name),
        ("contributor_first_name", contributor_first_name),
        ("amount_min", low),
        ("amount_max", high),
        ("date_from", date_from),
        ("date_to", date_to),
    ):
        if value:
            criteria[name] = value
    return status_code, form, criteria


def _newest_first(rows: list[Contribution]) -> list[Contribution]:
    """By date received, newest first; rows with no readable date last, in the export's order."""
    return sorted(rows, key=lambda r: r.date_received or "", reverse=True)


async def _matching_rows(
    criteria_args: dict[str, Any], lang: str
) -> tuple[list[Contribution], int, dict[str, str], str, dict[str, Any], bool]:
    """The rows of a search after the whole-word name filters, newest first.

    Returns the rows, the portal's count, the criteria, the form's URL, the form and
    whether the answer came from the cache.
    """
    status_code, form, criteria = await _prepare(**criteria_args, lang=lang)
    result, was_cached = await _read_search(status_code, form, lang)
    total = int(result["total"])
    rows = result["rows"]
    if rows is None:
        top = constants.CONTRIBUTIONS_MAX_ROWS
        raise lang_error(
            InvalidInput,
            lang,
            f"The search matches {total:,} contributions; this tool reads at most {top:,} "
            "(the portal's export always carries every row). Narrow it: a shorter date "
            "range, a party, a province, a recipient type, a name or an amount range. The "
            "complete register is a bulk file on open.canada.ca (ckan_ tools, organization "
            "'elections').",
            f"La recherche correspond à {total} contributions ; cet outil en lit au plus {top} "
            "(l'export du portail contient toujours toutes les lignes). Resserrez-la : une "
            "période plus courte, un parti, une province, un type de destinataire, un nom ou "
            "une fourchette de montants. Le registre complet est un fichier en vrac sur "
            "ouvert.canada.ca (outils ckan_, organisation « elections »).",
        )

    def keeps(entry: _Entry) -> bool:
        """Each name criterion against the part of the name it is about: a last name is
        not looked for in a first name, which the portal's prefix match brings in."""
        row = entry.contribution
        parts = {
            "contributor_last_name": row.contributor_last_name,
            "contributor_first_name": row.contributor_first_name,
            "recipient_last_name": entry.recipient_last,
            "recipient_first_name": entry.recipient_first,
            "recipient_contains": row.recipient,
        }
        return all(
            _has_words(value, criteria[name]) for name, value in parts.items() if name in criteria
        )

    kept = [entry.contribution for entry in rows if keeps(entry)]
    url = _index_url(status_code, lang)
    return _newest_first(kept), total, criteria, url, form, was_cached


def _limits(
    rows: list[Contribution], total: int, url: str, form: dict[str, Any], lang: str
) -> str | None:
    set_aside = total - len(rows)
    reports = sorted({row.financial_report for row in rows if row.financial_report})
    undated = sum(1 for row in rows if row.date_received is None)
    no_fiscal = sum(1 for row in rows if row.fiscal_year_or_event_date is None)
    return join_limits(
        fr_or_en(
            lang,
            f"{set_aside:,} of the portal's {total:,} rows set aside: the portal matches names "
            "by their first letters, and only whole-word matches of the name asked for (a "
            "last name against the last name, a first name against the first name) and of "
            "recipient_contains are kept",
            f"{set_aside} des {total} lignes du portail écartées : le portail compare les noms "
            "par leurs premières lettres, et seules les correspondances de mots entiers du nom "
            "demandé (un nom de famille avec le nom de famille, un prénom avec le prénom) et de "
            "recipient_contains sont gardées",
        )
        if set_aside
        else None,
        fr_or_en(
            lang,
            f"Rows come from {len(reports)} kinds of return ({'; '.join(reports)}): a party's "
            "quarterly and annual returns list the same contribution, so a sum across them "
            "counts it twice; group by financial_report",
            f"Les lignes viennent de {len(reports)} types de rapport ({' ; '.join(reports)}) : "
            "les rapports trimestriel et annuel d'un parti énumèrent la même contribution, "
            "qu'une somme compterait deux fois ; regroupez par financial_report",
        )
        if len(reports) > 1
        else None,
        fr_or_en(
            lang,
            f"{undated} rows have no readable date and sort last",
            f"{undated} lignes sont sans date lisible et sont classées en dernier",
        )
        if undated
        else None,
        fr_or_en(
            lang,
            f"{no_fiscal} rows have no readable fiscal year or event date "
            "(fiscal_year_or_event_date is null for them)",
            f"{no_fiscal} lignes sont sans exercice ni date d'événement lisible "
            "(fiscal_year_or_event_date est nul pour elles)",
        )
        if no_fiscal
        else None,
        fr_or_en(
            lang,
            "Each row is a contribution as one recipient filed it: contributor names are as "
            "filed, so a name can belong to several people and one person can appear under "
            "several spellings, and the rows or totals for a name are not one person's donations",
            "Chaque ligne est une contribution telle qu'un destinataire l'a déclarée : les noms "
            "de donateurs sont ceux des déclarations, un nom peut désigner plusieurs personnes "
            "et une personne figurer sous plusieurs graphies ; les lignes ou les totaux d'un "
            "nom ne sont pas les dons d'une seule personne",
        ),
        fr_or_en(
            lang,
            "Contributor names, cities and provinces are public under the Canada Elections "
            "Act; the postal code the register also shows is dropped here and never "
            "returned. The search form has no electoral district or city field. The portal "
            "shows no notice of its own on the use of contributor information; its website "
            "terms (see licence) ask users to 'Not use a method of downloading information "
            "that would place Elections Canada's network at risk'. A search is read only up "
            f"to {constants.CONTRIBUTIONS_MAX_ROWS:,} rows",
            "Les noms, villes et provinces des donateurs sont publics en vertu de la Loi "
            "électorale du Canada ; le code postal que le registre affiche aussi est retiré "
            "ici et n'est jamais renvoyé. Le formulaire n'a pas de champ circonscription ni "
            "ville. Le portail n'affiche pas d'avis propre sur l'usage des renseignements "
            "des donateurs ; les conditions de son site (voir licence) demandent « de ne pas "
            "utiliser de méthode de téléchargement qui pourrait poser un risque pour le réseau "
            "d'Élections Canada ». Une recherche n'est lue que jusqu'à "
            f"{constants.CONTRIBUTIONS_MAX_ROWS} lignes",
        ),
        fr_or_en(
            lang,
            f"Request: POST {url} with form fields {urlencode(form, doseq=True)}; the rows "
            "are the JSON export of the same session",
            f"Requête : POST {url} avec les champs {urlencode(form, doseq=True)} ; les lignes "
            "sont l'export JSON de la même session",
        ),
    )


async def search_contributions(
    *,
    recipient_type: str = "all",
    party: str = "",
    recipient_last_name: str = "",
    recipient_first_name: str = "",
    recipient_contains: str = "",
    contributor_last_name: str = "",
    contributor_first_name: str = "",
    province: str = "",
    contributor_type: str = "all",
    contribution_type: str = "all",
    amount_min: float | None = None,
    amount_max: float | None = None,
    date_from: str = "",
    date_to: str = "",
    return_status: str = "submitted",
    offset: int = 0,
    limit: int = 50,
    lang: str = "en",
) -> ContributionSearchResult:
    """Search the contributions register, newest first, a page at a time."""
    top = constants.CONTRIBUTIONS_PAGE_MAX
    if not 1 <= limit <= top:
        raise lang_error(
            InvalidInput,
            lang,
            f"limit must be between 1 and {top}, got {limit}.",
            f"limit doit être compris entre 1 et {top} ; reçu {limit}.",
        )
    if offset < 0:
        raise lang_error(
            InvalidInput,
            lang,
            f"offset must be 0 or more, got {offset}.",
            f"offset doit être 0 ou plus ; reçu {offset}.",
        )
    rows, total, criteria, url, form, was_cached = await _matching_rows(
        {
            "recipient_type": recipient_type,
            "party": party,
            "recipient_last_name": recipient_last_name,
            "recipient_first_name": recipient_first_name,
            "recipient_contains": recipient_contains,
            "contributor_last_name": contributor_last_name,
            "contributor_first_name": contributor_first_name,
            "province": province,
            "contributor_type": contributor_type,
            "contribution_type": contribution_type,
            "amount_min": amount_min,
            "amount_max": amount_max,
            "date_from": date_from,
            "date_to": date_to,
            "return_status": return_status,
        },
        lang,
    )
    page = rows[offset : offset + limit]
    has_more = offset + len(page) < len(rows)
    coverage = None
    if has_more or offset:
        shown = f"{offset + 1}-{offset + len(page)}" if page else "0"
        coverage = fr_or_en(
            lang,
            f"contributions {shown} of {len(rows)}, newest first",
            f"contributions {shown} sur {len(rows)}, les plus récentes d'abord",
        )
        if has_more:
            coverage += fr_or_en(
                lang,
                f"; next page: offset={offset + len(page)}",
                f" ; page suivante : offset={offset + len(page)}",
            )
    return ContributionSearchResult(
        criteria=criteria,
        contributions=page,
        returned_count=len(page),
        total_matched=total,
        matched_after_filters=len(rows),
        offset=offset,
        has_more=has_more,
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=url,
            cached=was_cached,
            schema_name="elections_financial_returns.ContributionSearchResult",
            coverage=coverage,
            limits=_limits(rows, total, url, form, lang),
            lang=lang,
        ),
    )


def _group_key(row: Contribution, group_by: str, lang: str) -> str:
    if group_by == "year":
        value = (row.date_received or "")[:4]
    else:
        value = str(getattr(row, group_by))
    return value or fr_or_en(lang, "(not stated)", "(non indiqué)")


async def summarize_contributions(
    *,
    group_by: str = "recipient",
    recipient_type: str = "all",
    party: str = "",
    recipient_last_name: str = "",
    recipient_first_name: str = "",
    recipient_contains: str = "",
    contributor_last_name: str = "",
    contributor_first_name: str = "",
    province: str = "",
    contributor_type: str = "all",
    contribution_type: str = "all",
    amount_min: float | None = None,
    amount_max: float | None = None,
    date_from: str = "",
    date_to: str = "",
    return_status: str = "submitted",
    limit: int = 50,
    lang: str = "en",
) -> ContributionSummary:
    """Totals and counts of one search's rows by recipient, party, year, province,
    contributor type or financial report, largest monetary total first. Totals are
    null where the rows come from more than one kind of return."""
    if group_by not in GROUP_BY:
        raise lang_error(
            InvalidInput,
            lang,
            f"group_by must be one of {list(GROUP_BY)}, got {group_by!r}.",
            f"group_by doit être l'une des valeurs {list(GROUP_BY)} ; reçu {group_by!r}.",
        )
    top = constants.CONTRIBUTIONS_GROUPS_MAX
    if not 1 <= limit <= top:
        raise lang_error(
            InvalidInput,
            lang,
            f"limit must be between 1 and {top}, got {limit}.",
            f"limit doit être compris entre 1 et {top} ; reçu {limit}.",
        )
    rows, total, criteria, url, form, was_cached = await _matching_rows(
        {
            "recipient_type": recipient_type,
            "party": party,
            "recipient_last_name": recipient_last_name,
            "recipient_first_name": recipient_first_name,
            "recipient_contains": recipient_contains,
            "contributor_last_name": contributor_last_name,
            "contributor_first_name": contributor_first_name,
            "province": province,
            "contributor_type": contributor_type,
            "contribution_type": contribution_type,
            "amount_min": amount_min,
            "amount_max": amount_max,
            "date_from": date_from,
            "date_to": date_to,
            "return_status": return_status,
        },
        lang,
    )
    # Sums are kept in cents so that thousands of amounts add up exactly.
    sums: dict[str, _Tally] = {}
    for row in rows:
        tally = sums.setdefault(_group_key(row, group_by, lang), _Tally())
        tally.count += 1
        tally.cents += round((row.monetary or 0.0) * 100)
        tally.other_cents += round((row.non_monetary or 0.0) * 100)
        if row.financial_report:
            tally.reports.add(row.financial_report)
    # A party's quarterly and annual returns list the same contribution (live: Bloc
    # Québécois, January 2024: 135 rows from the annual return and 73 from the quarterly
    # one, $37,147 and $33,337, which a sum would present as $70,484). A total over rows
    # of more than one kind of return can count a contribution twice, so it is left empty,
    # for a group and for all the rows, rather than shown as the total; grouping by
    # financial_report gives each return's own.
    all_reports = {r.financial_report for r in rows if r.financial_report}
    mixed = len(all_reports) > 1
    groups = [
        ContributionGroup(
            key=key,
            contributions=t.count,
            monetary_total=None if len(t.reports) > 1 else t.cents / 100,
            non_monetary_total=None if len(t.reports) > 1 else t.other_cents / 100,
        )
        for key, t in sums.items()
    ]
    if group_by == "year":
        groups.sort(key=lambda g: g.key, reverse=True)
    elif mixed:
        # Totals are empty for some groups, so the order is by number of contributions.
        groups.sort(key=lambda g: (-g.contributions, g.key))
    else:
        groups.sort(key=lambda g: (-(g.monetary_total or 0.0), -g.contributions, g.key))
    shown = groups[:limit]
    dates = sorted(row.date_received for row in rows if row.date_received)
    coverage = fr_or_en(
        lang,
        f"Totals cover {len(rows):,} rows read, of {total:,} the portal matched",
        f"Les totaux portent sur {len(rows)} lignes lues, sur {total} trouvées par le portail",
    )
    if len(shown) < len(groups):
        coverage += fr_or_en(
            lang,
            f"; {len(shown)} of {len(groups)} groups shown (raise limit, at most {top})",
            f" ; {len(shown)} groupes sur {len(groups)} affichés (augmentez limit, au plus {top})",
        )
        if not mixed:
            coverage += fr_or_en(
                lang,
                "; monetary_total and non_monetary_total cover every group",
                " ; monetary_total et non_monetary_total couvrent tous les groupes",
            )
    if mixed:
        coverage += fr_or_en(
            lang,
            f". The rows come from {len(all_reports)} kinds of return, and a party's "
            "quarterly and annual returns list the same contribution, so adding them would "
            "count it twice: monetary_total and non_monetary_total are null for all the rows "
            'and for any group of more than one kind of return. group_by="financial_report" '
            "gives each return's own totals",
            f". Les lignes viennent de {len(all_reports)} types de rapport, et les rapports "
            "trimestriel et annuel d'un parti énumèrent la même contribution, qu'une somme "
            "compterait deux fois : monetary_total et non_monetary_total sont nuls pour "
            "l'ensemble des lignes et pour tout groupe de plusieurs types de rapport. "
            'group_by="financial_report" donne les totaux de chaque rapport',
        )
    return ContributionSummary(
        criteria=criteria,
        group_by=group_by,
        groups=shown,
        group_count=len(groups),
        total_matched=total,
        rows_covered=len(rows),
        monetary_total=None if mixed else sum(t.cents for t in sums.values()) / 100,
        non_monetary_total=None if mixed else sum(t.other_cents for t in sums.values()) / 100,
        first_date=dates[0] if dates else None,
        last_date=dates[-1] if dates else None,
        financial_reports=sorted({r.financial_report for r in rows if r.financial_report}),
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=url,
            cached=was_cached,
            schema_name="elections_financial_returns.ContributionSummary",
            coverage=coverage,
            limits=_limits(rows, total, url, form, lang),
            lang=lang,
        ),
    )
