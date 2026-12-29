"""Client for the Competition Bureau's merger-review reports.

Checked live 2026-09-25: both reports are single HTML tables with every
row in the page (no script, no pagination):

1. The weekly report has 5 columns (parties, opened date, concluded date
   or "Ongoing", NAICS, outcome); the archive has 4 (parties, NAICS,
   result, month as YYYY-MM). Every date, NAICS and outcome cell matched
   its expected pattern; the table's last row is a one-cell footnote.
2. The French pages hold the same rows with French outcome codes (CDP for
   ARC, "en cours" for Ongoing), so codes are read from the English pages
   and only the labels are translated.
3. Neither page covers May-October 2023: the archive ends at 2023-04 and
   the weekly report starts with reviews opened in November 2023.
"""

from __future__ import annotations

import asyncio
import re
import unicodedata
from collections import Counter
from datetime import date
from typing import NoReturn

import httpx
from bs4 import BeautifulSoup

from maplestats_mcp.modules.competition_bureau import constants
from maplestats_mcp.modules.competition_bureau.schemas import MergerReview, MergerSearchResult
from maplestats_mcp.shared.arg_checks import check_range
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance, raise_typed
from maplestats_mcp.shared.errors import InvalidInput, TooLarge, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.http import get_raw
from maplestats_mcp.shared.i18n import french_spacing
from maplestats_mcp.shared.rate_limiter import get_limiter

_LIMITER = get_limiter(
    constants.RATE_LIMIT_SOURCE,
    rate=constants.RATE_LIMIT_PER_SECOND,
    capacity=constants.RATE_LIMIT_CAPACITY,
)
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _raise(exc_cls: type[ValueError], en: str, fr: str, lang: str) -> NoReturn:
    """English as before; French in the typed template ("Entrée invalide : ...")."""
    if lang == "fr":
        raise_typed(exc_cls, fr, "fr")
    raise exc_cls(en)


def _text(en: str, fr: str, lang: str) -> str:
    """The English text, or the French one with no-break spaces."""
    return french_spacing(fr) if lang == "fr" else en


def _words(text: str) -> list[str]:
    """Whole words of `text`, lower case and without accents.

    "Tamarack Valley Energy Ltd." gives [..., "ltd"] and "Tate & Lyle" gives
    ["tate", "lyle"]: punctuation separates words, so a query word is compared
    with whole words and "TD" no longer matches inside "Ltd.".
    """
    decomposed = unicodedata.normalize("NFKD", text)
    bare = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.findall(r"\w+", bare.casefold())


def _is_real_month_or_day(value: str) -> bool:
    # The shape alone let "2024-13" through as a bound (live 2026-10-03:
    # it returned 409 reviews instead of an error); the month and day must
    # exist too.
    if not re.fullmatch(r"\d{4}-\d{2}(-\d{2})?", value):
        return False
    try:
        date.fromisoformat(value if len(value) == 10 else f"{value}-01")
    except ValueError:
        return False
    return True


def _label(outcome: str, lang: str) -> str:
    english, french = constants.OUTCOMES.get(outcome, (outcome, outcome))
    return french if lang == "fr" else english


def _rows(page: str, lang: str = "en") -> list[list[str]]:
    soup = BeautifulSoup(page, "html.parser")
    table = soup.find("table")
    if table is None:
        _raise(
            UpstreamError,
            "competition_bureau: the merger report no longer has its table.",
            "competition_bureau : le rapport sur les fusions n'a plus son tableau.",
            lang,
        )
    rows = []
    for tr in table.find_all("tr"):
        cells = [" ".join(c.get_text(" ").split()) for c in tr.find_all(["td", "th"])]
        if len(cells) >= 4 and cells[0] and not cells[0].startswith("Parties"):
            rows.append(cells)
    return rows


def parse_current(page: str) -> tuple[list[MergerReview], int]:
    """The weekly report's reviews, and how many rows were left out.

    The report has five columns. A row with only four cells (`_rows` keeps
    rows of four or more, for the archive) cannot be placed: there is no
    telling which field is absent, and a guess would put a NAICS code in a
    date column. Such a row is counted instead of unpacked, and the search
    result says how many were left out.
    """
    reviews = []
    skipped = 0
    for cells in _rows(page):
        if len(cells) < 5:
            skipped += 1
            continue
        parties, opened, concluded, naics, outcome = cells[:5]
        reviews.append(
            MergerReview(
                parties=parties,
                opened=date.fromisoformat(opened) if _DAY.match(opened) else None,
                concluded=date.fromisoformat(concluded) if _DAY.match(concluded) else None,
                concluded_month=concluded[:7] if _DAY.match(concluded) else None,
                naics=naics or None,
                outcome=outcome,
                outcome_label=_label(outcome, "en"),
                report="current",
            )
        )
    return reviews, skipped


def parse_archive(page: str) -> list[MergerReview]:
    return [
        MergerReview(
            parties=parties,
            concluded_month=month or None,
            naics=naics or None,
            outcome=outcome,
            outcome_label=_label(outcome, "en"),
            report="archive",
        )
        for parties, naics, outcome, month in (r[:4] for r in _rows(page))
    ]


async def _page(url: str, lang: str = "en") -> str:
    await _LIMITER.acquire()
    try:
        response = await get_raw(url, timeout=60.0, max_bytes=constants.MAX_PAGE_BYTES)
    except TooLarge:
        _raise(
            UpstreamError,
            f"competition_bureau: {url} is larger than expected.",
            f"competition_bureau : {url} est plus volumineuse que prévu.",
            lang,
        )
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        _raise(
            UpstreamError,
            f"competition_bureau: {url} returned HTTP {status}.",
            f"competition_bureau : {url} a renvoyé HTTP {status}.",
            lang,
        )
    except httpx.HTTPError:
        _raise(
            UpstreamUnavailable,
            f"competition_bureau: {url} did not respond in time.",
            f"competition_bureau : {url} n'a pas répondu à temps.",
            lang,
        )
    return response.text


async def _all_reviews(lang: str = "en") -> tuple[tuple[list[MergerReview], int], bool]:
    """((reviews, weekly rows left out), cached)."""

    async def fetch() -> tuple[list[MergerReview], int]:
        current, archive = await asyncio.gather(
            _page(constants.CURRENT_URL, lang), _page(constants.ARCHIVE_URL, lang)
        )
        weekly, skipped = parse_current(current)
        return weekly + parse_archive(archive), skipped

    return await cached_fetch("competition-bureau:reviews", constants.CACHE_TTL_SECONDS, fetch)


async def search_mergers(
    party: str = "",
    *,
    naics: str | None = None,
    outcome: str | None = None,
    concluded_from: str | None = None,
    concluded_to: str | None = None,
    include_ongoing: bool = True,
    limit: int = constants.LIMIT_DEFAULT,
    lang: str = "en",
) -> MergerSearchResult:
    """Merger reviews matching every word of `party` and the other filters."""
    if limit < 1 or limit > constants.LIMIT_MAX:
        _raise(
            InvalidInput,
            f"competition_bureau: limit must be between 1 and {constants.LIMIT_MAX}, got {limit}.",
            f"competition_bureau : limit doit être compris entre 1 et {constants.LIMIT_MAX}, "
            f"reçu {limit}.",
            lang,
        )
    if outcome is not None and outcome not in constants.OUTCOMES:
        codes = list(constants.OUTCOMES)
        _raise(
            InvalidInput,
            f"competition_bureau: outcome must be one of {codes}, got {outcome!r}.",
            f"competition_bureau : outcome doit valoir l'un de {codes} (codes anglais du "
            f"rapport), reçu {outcome!r}.",
            lang,
        )
    for name, value in (("concluded_from", concluded_from), ("concluded_to", concluded_to)):
        if value is not None and not _is_real_month_or_day(value):
            _raise(
                InvalidInput,
                f"competition_bureau: {name} must be a real YYYY-MM or YYYY-MM-DD date, "
                f"got {value!r}.",
                f"competition_bureau : {name} doit être une date réelle AAAA-MM ou "
                f"AAAA-MM-JJ, reçu {value!r}.",
                lang,
            )
    start_month, end_month = (concluded_from or "")[:7], (concluded_to or "")[:7]
    # The shared range check words its error in English only.
    if lang == "fr" and start_month and end_month and start_month > end_month:
        _raise(
            InvalidInput,
            "",
            f"concluded_from ({start_month}) est postérieur à concluded_to ({end_month}) ; "
            "inversez-les ou élargissez la plage.",
            lang,
        )
    # Month precision (the archive has no day), so a same-month pair is fine.
    check_range(
        (concluded_from or "")[:7] or None,
        (concluded_to or "")[:7] or None,
        "concluded_from",
        "concluded_to",
    )
    words = _words(party)
    if party.strip() and not words:
        # Punctuation alone has no word to compare, and an empty word list would match
        # every review as if no party had been given.
        _raise(
            InvalidInput,
            f"competition_bureau: party {party!r} has no letters or digits to search for.",
            f"competition_bureau : party {party!r} ne contient ni lettre ni chiffre à chercher.",
            lang,
        )
    prefix = (naics or "").strip()
    if prefix and (not prefix.isascii() or not prefix.isdigit()):
        _raise(
            InvalidInput,
            f"competition_bureau: naics must be a numeric code or prefix, got {naics!r}; "
            "for example, use '2111'.",
            f"competition_bureau : naics doit être un code ou un préfixe numérique, "
            f"reçu {naics!r} ; par exemple, utilisez '2111'.",
            lang,
        )
    (reviews, skipped), cached = await _all_reviews(lang)
    # Bounds compare months: the archive has no day, so a day is ignored.
    start = (concluded_from or "")[:7]
    end = (concluded_to or "")[:7]
    # Whole words, not substrings: "TD" would otherwise match inside "Ltd." (most rows
    # of both reports) and inflate total_matched and outcome_counts.
    matched = [
        r
        for r in reviews
        if set(words) <= set(_words(r.parties))
        and (not prefix or (r.naics or "").startswith(prefix))
        and (outcome is None or r.outcome == outcome)
        and (include_ongoing or r.outcome != "Ongoing")
        and (not start or (r.concluded_month or "") >= start)
        and (not end or (r.concluded_month is not None and r.concluded_month <= end))
    ]
    # Newest first: ongoing reviews by opened date, concluded ones by month.
    matched.sort(key=lambda r: (r.concluded_month or "9999", r.opened or date.min), reverse=True)
    shown = [r.model_copy(update={"outcome_label": _label(r.outcome, lang)}) for r in matched]
    return MergerSearchResult(
        reviews=shown[:limit],
        returned_count=min(limit, len(shown)),
        total_matched=len(matched),
        outcome_counts=dict(Counter(r.outcome for r in matched)),
        outcome_legend={code: _label(code, lang) for code in constants.OUTCOMES},
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=constants.CURRENT_URL if lang == "en" else constants.FR_URLS["current"],
            cached=cached,
            schema_name="competition_bureau.MergerSearchResult",
            freshness=_text(
                "weekly report updated on or after each Tuesday; archive fixed",
                "rapport hebdomadaire mis à jour le mardi ou après ; archive figée",
                lang,
            ),
            coverage=_text(
                "reviews opened since 2023-11 (weekly) and concluded 2015-01 to 2023-04",
                "examens ouverts depuis 2023-11 (rapport hebdomadaire) et conclus de 2015-01 "
                "à 2023-04 (archive)",
                lang,
            ),
            limits=_text(
                "Parties may ask the Bureau to delay or omit publication; "
                "May-October 2023 is covered by neither report.",
                "Les parties peuvent demander au Bureau de la concurrence de retarder ou "
                "d'omettre la publication ; aucun des deux rapports ne couvre mai à octobre "
                "2023. Les noms des parties sont reproduits tels que publiés dans le rapport "
                "anglais.",
                lang,
            )
            + (
                _text(
                    f" {skipped} row(s) of the weekly report have fewer than 5 cells and are "
                    "left out.",
                    f" {skipped} ligne(s) du rapport hebdomadaire ont moins de 5 cellules et "
                    "sont omises.",
                    lang,
                )
                if skipped
                else ""
            ),
            lang=lang,
        ),
    )
