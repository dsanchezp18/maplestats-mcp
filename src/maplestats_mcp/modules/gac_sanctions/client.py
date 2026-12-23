"""Client for Global Affairs Canada's consolidated autonomous sanctions list.

Checked live 2026-12-23: one file, `text/xml`, 2.9 MB, not gzipped, sent with ETag and
Last-Modified (2026-12-14 20:00 GMT; the newest listing in it is dated 2026-12-08, the
"last updated" date GAC's own page gives). The host resets a TLS handshake that offers
HTTP/2 (every try with the shared client that day, none with http2=False), so this module
keeps its own HTTP/1.1 client, as cra_digital_economy_registry does. parse.py describes the
records, match.py the comparison of names.

A search with no match is a result, not an error: it must carry the note that absence from
this list says nothing about other lists.
"""

from __future__ import annotations

import calendar
import re
from collections import Counter
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from maplestats_mcp.modules.gac_sanctions import constants, match, parse
from maplestats_mcp.modules.gac_sanctions.schemas import (
    MatchCounts,
    SanctionsCount,
    SanctionsListing,
    SanctionsSearchResult,
    SanctionsSummary,
)
from maplestats_mcp.shared.arg_checks import check_range
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance, raise_localized
from maplestats_mcp.shared.errors import (
    InvalidInput,
    NotFound,
    TooLarge,
    UpstreamError,
    UpstreamUnavailable,
)
from maplestats_mcp.shared.executor import run_parse
from maplestats_mcp.shared.http import (
    new_client,
    raise_if_cloudflare_challenge,
    request_headers,
    stream_capped,
)
from maplestats_mcp.shared.i18n import pick
from maplestats_mcp.shared.licences import OGL_CANADA
from maplestats_mcp.shared.models import Provenance
from maplestats_mcp.shared.rate_limiter import get_limiter

_LIMITER = get_limiter(
    constants.SOURCE,
    rate=constants.RATE_LIMIT_PER_SECOND,
    capacity=constants.RATE_LIMIT_CAPACITY,
)
# See the module docstring: this host resets a handshake that offers HTTP/2.
_CLIENT = new_client(http2=False)
_PARENS = re.compile(r"\([^)]*\)")
_IMO = re.compile(r"(?:IMO[\s:#-]*)?(\d{7})", re.IGNORECASE)
_KINDS = {
    "person": ("person", "personne"),
    "entity": ("entity", "entité"),
    "ship": ("ship", "navire"),
}

Record = parse.Record
Note = tuple[str, str]


# Loading -----------------------------------------------------------------------------


def _last_modified(header: str | None) -> datetime | None:
    try:
        stamp = parsedate_to_datetime(header or "")
    except ValueError:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC)


def _build(body: bytes) -> dict[str, Any]:
    records = parse.parse_list(body)
    return {
        "records": records,
        "vocabulary": {word for r in records for v in r["variants"] for word in v.words},
        "latest": max((r["listed"] for r in records), default="") or None,
    }


async def _load(lang: str) -> tuple[dict[str, Any], bool]:
    """The parsed list, cached; the XML itself is dropped once read."""
    url = constants.FILE_URL

    async def fetch() -> dict[str, Any]:
        await _LIMITER.acquire()
        try:
            response = await stream_capped(
                _CLIENT,
                url,
                headers=request_headers(url, None),
                timeout=constants.DOWNLOAD_TIMEOUT_SECONDS,
                max_bytes=constants.MAX_FILE_BYTES,
            )
            raise_if_cloudflare_challenge(response)
            response.raise_for_status()
        except TooLarge:
            raise_localized(
                UpstreamError,
                f"gac_sanctions: {url} is much larger than expected; it changed.",
                f"gac_sanctions : {url} est beaucoup plus volumineux que prévu ; il a changé.",
                lang,
            )
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            raise_localized(
                UpstreamError,
                f"gac_sanctions: {url} returned HTTP {status}. The file is listed at "
                f"{constants.RECORD_URL}.",
                f"gac_sanctions : {url} a renvoyé HTTP {status}. Le fichier est répertorié à "
                f"{constants.RECORD_URL_FR}.",
                lang,
            )
        except httpx.HTTPError:
            raise_localized(
                UpstreamUnavailable,
                f"gac_sanctions: {url} did not respond in time.",
                f"gac_sanctions : {url} n'a pas répondu à temps.",
                lang,
            )
        try:
            built = await run_parse(_build, response.content)
        except parse.NotTheList as exc:
            raise_localized(
                UpstreamError,
                f"gac_sanctions: {url} is not a readable copy of the sanctions list ({exc}); "
                "nothing was searched.",
                f"gac_sanctions : {url} n'est pas une copie lisible de la liste des sanctions "
                f"({exc}) ; aucune recherche n'a été faite.",
                lang,
            )
        built["as_of"] = _last_modified(response.headers.get("last-modified"))
        return built

    return await cached_fetch("gac_sanctions:list", constants.CACHE_TTL_SECONDS, fetch)


# Reading filters ---------------------------------------------------------------------


def _regulation(value: str, records: list[Record], lang: str) -> str:
    """The English label of the one regulation `value` names, or an error listing them all."""
    labels = dict(sorted({record["country"] for record in records}))
    wanted = match.words(value)
    folded = {
        english: [match.words(_PARENS.sub(" ", text)) for text in (english, french)]
        + [match.words(text) for text in (english, french)]
        for english, french in labels.items()
    }
    alias = constants.REGULATION_ALIASES.get(" ".join(wanted))
    tests = (
        lambda english, names: wanted in names,
        lambda english, names: alias is not None and english.startswith(alias),
        lambda english, names: any(name[: len(wanted)] == wanted for name in names),
        lambda english, names: any(set(wanted) <= set(name) for name in names),
    )
    # The first test that finds anything decides: 'Sudan' is Sudan, not South Sudan.
    found: list[str] = []
    for test in tests if wanted else ():
        found = [english for english, names in folded.items() if test(english, names)]
        if found:
            break
    if len(found) == 1:
        return found[0]
    listed = "; ".join(pick(lang, english, french) for english, french in labels.items())
    if found:
        raise_localized(
            InvalidInput,
            f"country {value!r} fits several regulations; use one of: {listed}.",
            f"country {value!r} correspond à plusieurs règlements ; utilisez : {listed}.",
            lang,
        )
    raise_localized(
        NotFound,
        f"no regulation in the list is named for {value!r}. The list has: {listed}. A country "
        "without a regulation here can still be under United Nations sanctions.",
        f"aucun règlement de la liste ne porte le nom {value!r}. La liste contient : {listed}. "
        "Un pays sans règlement ici peut tout de même être visé par des sanctions des Nations "
        "Unies.",
        lang,
    )


def _date_bound(value: str | None, name: str, last: bool, lang: str) -> str | None:
    """A date, a month (YYYY-MM) or a year (YYYY) as the first or last day it covers."""
    if value is None or not value.strip():
        return None
    text = value.strip()
    try:
        if re.fullmatch(r"\d{4}", text):
            day = date(int(text), 12 if last else 1, 31 if last else 1)
        elif re.fullmatch(r"\d{4}-\d{2}", text):
            year, month = int(text[:4]), int(text[5:])
            day = date(year, month, calendar.monthrange(year, month)[1] if last else 1)
        elif re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            day = date.fromisoformat(text)
        else:
            raise ValueError(text)
    except ValueError:
        raise_localized(
            InvalidInput,
            f"{name} must be YYYY-MM-DD, YYYY-MM or YYYY, got {value!r}.",
            f"{name} doit être de la forme AAAA-MM-JJ, AAAA-MM ou AAAA ; reçu {value!r}.",
            lang,
        )
    return day.isoformat()


def _imo_number(value: str, lang: str) -> str:
    found = _IMO.fullmatch(value.strip())
    if not found:
        raise_localized(
            InvalidInput,
            f"imo_number must be seven digits, such as 7612448 or 'IMO 7612448', got {value!r}.",
            "imo_number doit compter sept chiffres, comme 7612448 ou « IMO 7612448 » ; reçu "
            f"{value!r}.",
            lang,
        )
    return found.group(1)


def _check_query(query: str, lang: str) -> None:
    count = len(match.words(query))
    if not count:
        raise_localized(
            InvalidInput,
            f"query must hold at least one letter or digit, got {query!r}.",
            f"query doit contenir au moins une lettre ou un chiffre ; reçu {query!r}.",
            lang,
        )
    if count > constants.QUERY_MAX_WORDS or len(query) > constants.QUERY_MAX_CHARS:
        raise_localized(
            InvalidInput,
            f"query must be one name, of at most {constants.QUERY_MAX_WORDS} words and "
            f"{constants.QUERY_MAX_CHARS} characters.",
            f"query doit être un seul nom, d'au plus {constants.QUERY_MAX_WORDS} mots et "
            f"{constants.QUERY_MAX_CHARS} caractères.",
            lang,
        )


def _filtered(
    records: list[Record], country: str | None, kind: str | None, lang: str
) -> list[Record]:
    if country and country.strip():
        label = _regulation(country, records, lang)
        records = [record for record in records if record["country"][0] == label]
    if kind:
        records = [record for record in records if record["kind"] == kind]
    return records


# Building results --------------------------------------------------------------------


def _notes(lang: str, *extra: Note) -> list[str]:
    return [pick(lang, *note) for note in (*constants.NOTES, *extra)]


def _provenance(
    loaded: dict[str, Any], cached: bool, schema_name: str, lang: str, limits: str | None = None
) -> Provenance:
    return make_provenance(
        source=constants.SOURCE,
        url=constants.FILE_URL,
        cached=cached,
        schema_name=schema_name,
        as_of=loaded["as_of"],
        freshness=pick(
            lang,
            "Global Affairs Canada replaces the file as regulations change, sometimes after "
            f"them; as_of is the file's own date. Newest listing in it: {loaded['latest']}. "
            "Held here for one hour.",
            "Affaires mondiales Canada remplace le fichier quand les règlements changent, "
            "parfois après coup ; as_of est la date du fichier. Inscription la plus récente : "
            f"{loaded['latest']}. Conservé ici une heure.",
        ),
        coverage=pick(
            lang,
            "Names listed under Canada's autonomous sanctions regulations, from the "
            f"open.canada.ca record {constants.RECORD_URL}. Not United Nations lists, not "
            "Criminal Code terrorist entities, not names since removed.",
            "Noms inscrits aux règlements de sanctions autonomes du Canada, d'après la fiche "
            f"{constants.RECORD_URL_FR}. Ni les listes des Nations Unies, ni les entités "
            "terroristes du Code criminel, ni les noms retirés depuis.",
        ),
        limits=limits,
        licence=OGL_CANADA,
        lang=lang,
    )


def _listing(
    record: Record, found: match.Match | None, by_imo: bool, lang: str
) -> SanctionsListing:
    person, ship = record["kind"] == "person", record["kind"] == "ship"
    title = pick(lang, *record["title"]) or None
    listing = SanctionsListing(
        name=record["name"],
        kind=record["kind"],
        listed_under=pick(lang, *record["country"]),
        schedule=record["schedule"] or None,
        item=record["item"] or None,
        listed_on=record["listed"] or None,
        aliases=record["aliases"] or None,
        date_of_birth=(record["date"] or None) if person else None,
        title=title if person else None,
        ship_type=title if ship else None,
        ship_imo_number=record["imo"] or None,
        ship_build_date=(record["date"] or None) if ship else None,
    )
    if found is not None:
        listing.match = match.RANKS[found.rank]
        listing.matched_on = "alias" if found.on == "alias" else "name"
        listing.matched_text = found.text
    elif by_imo:
        listing.match = listing.matched_on = "imo_number"
        listing.matched_text = record["imo"]
    return listing


def _find(
    query: str, vocabulary: set[str], records: list[Record]
) -> list[tuple[Record, match.Match]]:
    asked = match.Query(query, vocabulary)
    pairs = ((record, asked.best(record["variants"])) for record in records)
    return [(record, found) for record, found in pairs if found is not None]


async def search(
    *,
    query: str | None = None,
    country: str | None = None,
    kind: str | None = None,
    imo_number: str | None = None,
    listed_from: str | None = None,
    listed_to: str | None = None,
    limit: int = constants.SEARCH_DEFAULT,
    offset: int = 0,
    lang: str = "en",
) -> SanctionsSearchResult:
    """Listings that fit every filter given, each with how its name matched the query."""
    if not 1 <= limit <= constants.SEARCH_MAX or offset < 0:
        raise_localized(
            InvalidInput,
            f"limit must be 1 to {constants.SEARCH_MAX} and offset 0 or more.",
            f"limit doit aller de 1 à {constants.SEARCH_MAX} et offset être positif ou nul.",
            lang,
        )
    start = _date_bound(listed_from, "listed_from", False, lang)
    end = _date_bound(listed_to, "listed_to", True, lang)
    check_range(start, end, "listed_from", "listed_to")
    text = (query or "").strip()
    imo = _imo_number(imo_number, lang) if imo_number and imo_number.strip() else None
    # A bare IMO number typed as the query is one: no name in the list is seven digits.
    if imo is None and (typed := _IMO.fullmatch(text)):
        imo, text = typed.group(1), ""
    if text:
        _check_query(text, lang)
    if imo and kind in ("person", "entity"):
        raise_localized(
            InvalidInput,
            f"only ships have an IMO number; leave kind out or use 'ship', not {kind!r}.",
            f"seuls les navires ont un numéro OMI ; omettez kind ou utilisez 'ship', pas {kind!r}.",
            lang,
        )

    loaded, cached = await _load(lang)
    records = _filtered(loaded["records"], country, kind, lang)
    if imo:
        records = [record for record in records if record["imo"] == imo]
    if start or end:
        records = [
            record
            for record in records
            if record["listed"] and (start or "") <= record["listed"] <= (end or "9999")
        ]
    # sorted() is stable: newest listing first, then the closest match first.
    records = sorted(records, key=lambda record: record["listed"], reverse=True)
    pairs: list[tuple[Record, match.Match | None]] = [(record, None) for record in records]
    counts: MatchCounts | None = None
    if text:
        found = await run_parse(_find, text, loaded["vocabulary"], records)
        found.sort(key=lambda pair: pair[1].rank)
        pairs = [*found]
        tally = Counter(match.RANKS[pair[1].rank] for pair in found)
        counts = MatchCounts(**{name: tally[name] for name in match.RANKS})
    elif imo:
        counts = MatchCounts(imo_number=len(pairs))

    page = pairs[offset : offset + limit]
    extra: list[Note] = [constants.COUNTRY_NOTE] if page else []
    extra += [constants.IDENTITY_NOTE, constants.ABSENCE_NOTE]
    if counts and counts.similar_spelling:
        extra.append(
            (
                (
                    f"{counts.similar_spelling} of the {len(pairs)} matches (similar_spelling) are "
                    "only spelled nearly like the query: they are not the name asked for."
                ),
                (
                    f"{counts.similar_spelling} des {len(pairs)} résultats (similar_spelling) ont "
                    "seulement une orthographe proche de la recherche : ce n'est pas le nom demandé."
                ),
            )
        )
    if text and match.in_other_script(text):
        extra.append(constants.SCRIPT_NOTE)
    if text and not pairs:
        extra.append(constants.NOTHING_NOTE)
    shown = offset + len(page)
    limits = (
        pick(
            lang,
            f"Listings {offset + 1} to {shown} of {len(pairs)}; use offset={shown} for more.",
            f"Inscriptions {offset + 1} à {shown} sur {len(pairs)} ; utilisez offset={shown} "
            "pour la suite.",
        )
        if page and shown < len(pairs)
        else None
    )
    return SanctionsSearchResult(
        listings=[_listing(record, hit, bool(imo), lang) for record, hit in page],
        total_matches=len(pairs),
        returned_count=len(page),
        offset=offset,
        match_counts=counts,
        records_in_file=len(loaded["records"]),
        latest_listing_date=loaded["latest"],
        notes=_notes(lang, *extra),
        provenance=_provenance(loaded, cached, "gac_sanctions.SanctionsSearchResult", lang, limits),
    )


def _count(group: str, records: list[Record]) -> SanctionsCount:
    kinds = Counter(record["kind"] for record in records)
    return SanctionsCount(
        group=group,
        listings=len(records),
        persons=kinds["person"],
        entities=kinds["entity"],
        ships=kinds["ship"],
        latest_listing_date=max((r["listed"] for r in records), default="") or None,
    )


async def summarize(
    *,
    group_by: str = "country",
    country: str | None = None,
    kind: str | None = None,
    lang: str = "en",
) -> SanctionsSummary:
    """Listings counted by regulation, kind or year of listing."""
    if group_by not in ("country", "kind", "year"):
        raise_localized(
            InvalidInput,
            f"group_by must be country, kind or year, got {group_by!r}.",
            f"group_by doit valoir country, kind ou year ; reçu {group_by!r}.",
            lang,
        )
    loaded, cached = await _load(lang)
    records = _filtered(loaded["records"], country, kind, lang)
    groups: dict[str, list[Record]] = {}
    for record in records:
        if group_by == "country":
            label = pick(lang, *record["country"])
        elif group_by == "kind":
            label = pick(lang, *_KINDS[record["kind"]])
        else:
            label = record["listed"][:4] or pick(lang, "no date", "sans date")
        groups.setdefault(label, []).append(record)
    rows = [_count(label, members) for label, members in groups.items()]
    # Years run in order; regulations and kinds from the most listings down.
    rows.sort(key=lambda row: row.group if group_by == "year" else (-row.listings, row.group))
    total = _count("", records)
    return SanctionsSummary(
        group_by=group_by,
        rows=rows,
        total_listings=total.listings,
        persons=total.persons,
        entities=total.entities,
        ships=total.ships,
        records_in_file=len(loaded["records"]),
        latest_listing_date=loaded["latest"],
        notes=_notes(
            lang,
            constants.COUNT_NOTE,
            constants.COUNTRY_NOTE_SUMMARY,
            constants.IDENTITY_NOTE,
            constants.ABSENCE_NOTE,
        ),
        provenance=_provenance(loaded, cached, "gac_sanctions.SanctionsSummary", lang),
    )
