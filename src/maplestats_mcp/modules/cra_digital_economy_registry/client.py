"""Client for CRA's simplified GST/HST digital economy registry page.

Confirmed live 2026-09-21: a plain unauthenticated GET of the page
returns the *entire* registry (2,347 rows the day this was built)
server-rendered inside one `<table class="wb-tables">` -- diffed the raw
response body directly against the live, JS-modified DOM to confirm this;
the jQuery DataTables widget only paginates what is *displayed*, it does
not lazily fetch rows. No session, cookies, or pagination handling is
needed, unlike `modules/elections_financial_returns/`.

Each row's "Operating or trade name(s)" and "Effective de-registration
date" cells hold a WET-BOEW `<span class="wb-inv">-</span>` (a
screen-reader-only "no value" marker) instead of being empty when a
business has no trade name or has not de-registered -- parsed to `None`
here rather than kept as the literal "-" string. A business that has
re-registered appears as more than one row sharing the same legal name
but a different business-number suffix (RT0001 vs RT9999) and date
range -- rows are kept distinct, not deduplicated by name.

Confirmed live 2026-09-21: `shared/http.py`'s shared client cannot be
used here. This ~470KB page reliably fails with an HTTP/2
`RemoteProtocolError` (`StreamReset ... remote_reset:True`) over
`shared/http.py`'s `http2=True` connection -- reproduced consistently,
not a one-off -- while a plain `curl --http1.1` and a standalone
`httpx.AsyncClient(http2=False)` both fetch the exact same URL cleanly.
This is the mirror image of the ALPN quirk AGENTS.md documents for
StatCan (which *needs* HTTP/2 offered): here, canada.ca's edge appears
to reset an HTTP/2 stream for a response this large rather than reject
the connection outright, so this module keeps its own small
`http2=False` client instead of forcing every other module's shared
transport to give up the StatCan fix to accommodate one large page.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date
from typing import NoReturn

import httpx
from bs4 import BeautifulSoup
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from maplestats_mcp.modules.cra_digital_economy_registry import constants
from maplestats_mcp.modules.cra_digital_economy_registry.schemas import (
    DigitalEconomyRegistrant,
    DigitalEconomyRegistryResult,
)
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance, raise_typed
from maplestats_mcp.shared.errors import InvalidInput, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.executor import run_parse
from maplestats_mcp.shared.http import counted_once, new_client
from maplestats_mcp.shared.i18n import french_spacing
from maplestats_mcp.shared.rate_limiter import get_limiter

_LIMITER = get_limiter(
    constants.RATE_LIMIT_SOURCE,
    rate=constants.RATE_LIMIT_PER_SECOND,
    capacity=constants.RATE_LIMIT_CAPACITY,
)

# See module docstring: canada.ca resets an HTTP/2 stream for this
# specific large page, confirmed reproducible -- this client
# deliberately does NOT use shared/http.py's http2=True singleton.
_client = new_client(timeout=45.0, http2=False)


@counted_once
@retry(
    retry=retry_if_exception_type(
        (httpx.ReadTimeout, httpx.ConnectError, httpx.RemoteProtocolError)
    ),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=10),
    reraise=True,
)
async def _get(url: str) -> httpx.Response:
    # Confirmed live 2026-09-21: this ~470KB page occasionally hits a
    # transient HTTP/2-stream reset or read timeout even over the
    # http2=False client above -- both resolved on a same-second retry,
    # not a persistent failure -- so this wraps the GET in the same
    # exponential-backoff retry shared/http.py applies to every other
    # module's requests, which this module's dedicated client otherwise
    # bypasses.
    response = await _client.get(url)
    response.raise_for_status()
    return response


def _raise(exc_cls: type[ValueError], en: str, fr: str, lang: str) -> NoReturn:
    """English as before; French in the typed template ("Entrée invalide : ...")."""
    if lang == "fr":
        raise_typed(exc_cls, fr, "fr")
    raise exc_cls(en)


def _text(en: str, fr: str, lang: str) -> str:
    """The English text, or the French one with no-break spaces."""
    return french_spacing(fr) if lang == "fr" else en


def _fold(text: str) -> str:
    """Lower-case, accent-free and single-spaced, so "societe" finds "Société"."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return " ".join("".join(c for c in decomposed if not unicodedata.combining(c)).split())


def _compact(text: str) -> str:
    return re.sub(r"[\s\-]", "", text)


_NUMBER_CHARS = re.compile(r"[0-9rt\s\-]+")


def _cell_text(cell) -> str | None:
    text = cell.get_text(strip=True)
    return None if text in ("", "-") else text


# Dates are printed in the page's language (checked live 2026-10-03:
# "July 1, 2023" on the English page, "1 juillet 2021" on the French one),
# so they are read here rather than through the host's locale.
_MONTHS = {
    name: number
    for number, names in enumerate(
        (
            ("january", "janvier"),
            ("february", "février", "fevrier"),
            ("march", "mars"),
            ("april", "avril"),
            ("may", "mai"),
            ("june", "juin"),
            ("july", "juillet"),
            ("august", "août", "aout"),
            ("september", "septembre"),
            ("october", "octobre"),
            ("november", "novembre"),
            ("december", "décembre", "decembre"),
        ),
        start=1,
    )
    for name in names
}
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# Hand-typed variants seen live: "July1, 2021", "20 août2026" (no space),
# "1 septembre, 2026" (a comma) and "février 3 2026" (English order on the
# French page), so either order is read with either language's months. A
# misspelt month ("Obtober 1, 2024") stays null, its text kept in
# *_date_text.
_EN_DATE = re.compile(r"^([^\W\d_]+)\.?\s*(\d{1,2}),?\s*(\d{4})$")
_FR_DATE = re.compile(r"^(\d{1,2})(?:er)?\s*([^\W\d_]+),?\s*(\d{4})$")


def parse_date(text: str | None) -> date | None:
    """An ISO date from the page's English or French date text, or None."""
    if not text:
        return None
    cleaned = " ".join(text.split())
    if _ISO.match(cleaned):
        return date.fromisoformat(cleaned)
    if match := _EN_DATE.match(cleaned):
        month, day, year = match[1], match[2], match[3]
    elif match := _FR_DATE.match(cleaned):
        day, month, year = match[1], match[2], match[3]
    else:
        return None
    number = _MONTHS.get(month.lower())
    if number is None:
        return None
    try:
        return date(int(year), number, int(day))
    except ValueError:
        return None


def _parse_registrants(html: str, lang: str = "en") -> tuple[list[DigitalEconomyRegistrant], int]:
    """The registrants, and how many table rows were skipped for a missing cell.

    A table with no readable row is a changed page, not an empty registry
    (it listed 2,347 businesses in 2026-09), so it raises instead.
    """
    soup = BeautifulSoup(html, "html.parser")
    table = soup.select_one("table.wb-tables")
    if table is None:
        _raise(
            UpstreamError,
            "cra_digital_economy_registry: expected response shape not found "
            "(missing table.wb-tables).",
            "cra_digital_economy_registry : la page n'a pas la forme attendue "
            "(table.wb-tables absente).",
            lang,
        )
    registrants: list[DigitalEconomyRegistrant] = []
    skipped = 0
    for row in table.select("tbody tr"):
        cells = row.find_all("td")
        if len(cells) < 5:
            skipped += 1
            continue
        legal_name = _cell_text(cells[0])
        business_number = _cell_text(cells[2])
        registration_date = _cell_text(cells[3])
        if not legal_name or not business_number or not registration_date:
            skipped += 1
            continue
        deregistration_date = _cell_text(cells[4])
        registrants.append(
            DigitalEconomyRegistrant(
                legal_name=legal_name,
                trade_name=_cell_text(cells[1]),
                business_number=business_number,
                effective_registration_date=parse_date(registration_date),
                effective_deregistration_date=parse_date(deregistration_date),
                registration_date_text=registration_date,
                deregistration_date_text=deregistration_date,
            )
        )
    if not registrants:
        _raise(
            UpstreamError,
            f"cra_digital_economy_registry: the registry table has no readable row "
            f"({skipped} rows lack a legal name, business number or registration date); "
            "the page layout changed.",
            f"cra_digital_economy_registry : le tableau du registre n'a aucune ligne lisible "
            f"({skipped} lignes sans dénomination, numéro d'entreprise ou date "
            "d'inscription) ; la mise en page a changé.",
            lang,
        )
    return registrants, skipped


async def search_registrants(query: str = "", *, lang: str = "en") -> DigitalEconomyRegistryResult:
    if lang not in ("en", "fr"):
        raise InvalidInput(f"lang must be one of ('en', 'fr'), got {lang!r}.")
    url = constants.URL_EN if lang == "en" else constants.URL_FR
    cache_key = f"cra-digital-economy-registry:{lang}"

    async def fetch() -> tuple[list[DigitalEconomyRegistrant], int]:
        await _LIMITER.acquire()
        try:
            response = await _get(url)
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            _raise(
                UpstreamError,
                f"cra_digital_economy_registry returned HTTP {status}.",
                f"cra_digital_economy_registry a renvoyé HTTP {status}.",
                lang,
            )
        except httpx.HTTPError:
            _raise(
                UpstreamUnavailable,
                "cra_digital_economy_registry did not respond in time.",
                "cra_digital_economy_registry n'a pas répondu à temps.",
                lang,
            )
        # Parsed here, not after the cache: an error or maintenance page answered
        # with HTTP 200 raises UpstreamError from the parse and is never cached,
        # where the raw text used to be kept for six hours and replayed.
        # In the parsing pool: about a second of CPU time that held every other call.
        return await run_parse(_parse_registrants, response.text, lang)

    (all_registrants, skipped), was_cached = await cached_fetch(
        cache_key, constants.CACHE_TTL_SECONDS, fetch
    )

    needle = _fold(query)
    if needle:
        # The page prints business numbers compact ("751950577RT9999"), so a number
        # typed with spaces or dashes is compacted before it is compared. Only a
        # query made of digits, "RT", spaces and dashes is: a name keeps its spaces.
        number_needle = _compact(needle) if _NUMBER_CHARS.fullmatch(needle) else needle
        matched = [
            r
            for r in all_registrants
            if needle in _fold(r.legal_name)
            or (r.trade_name and needle in _fold(r.trade_name))
            or number_needle in _compact(r.business_number.lower())
        ]
    else:
        matched = all_registrants

    truncated = matched[: constants.SEARCH_RESULTS_MAX]
    coverage = None
    if len(matched) > len(truncated):
        coverage = _text(
            f"first {len(truncated)} of {len(matched)} matches -- narrow the query",
            f"les {len(truncated)} premiers résultats sur {len(matched)} : précisez la requête",
            lang,
        )

    return DigitalEconomyRegistryResult(
        query=query,
        registrants=truncated,
        returned_count=len(truncated),
        total_matched=len(matched),
        total_registrants=len(all_registrants),
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=url,
            cached=was_cached,
            schema_name="cra_digital_economy_registry.DigitalEconomyRegistryResult",
            coverage=coverage,
            limits=_text(
                f"Rows of the registry table skipped for a missing legal name, business number "
                f"or registration date: {skipped}.",
                f"Lignes du tableau du registre ignorées faute de dénomination, de numéro "
                f"d'entreprise ou de date d'inscription : {skipped}.",
                lang,
            )
            if skipped
            else None,
            lang=lang,
        ),
    )
