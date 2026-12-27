"""Client for ESDC's historical minimum wage rates on open.canada.ca.

Read through the catalogue's DataStore, which holds each CSV's rows. Both languages were
read in full on 2026-12-24 (597 rows each):

- Columns `jurisdiction, effective_date, wage, note` in both languages; dates are
  YYYY-MM-DD. English wages read "$1.25", French ones "1,25 $" with a no-break space.
- One rate has no figure (an empty wage).
- `note` says who or where a rate covers. Before the mid-1970s one date can carry several
  rates: women and men, urban and rural, a city and the rest of the province.
- Seven rates were missing or misdated, two of them in force after the file's last update
  (Saskatchewan's 15.70 of 2026-10-01) or doubled on one date (British Columbia's 17.85 of
  2025-06-01, dated 2026-06-01 next to 18.25). constants.CORRECTIONS gives each from the
  jurisdiction's own page, and the answer says so (`source_url`).
- Any other pair of rates for one date with no note to tell them apart is returned with
  `conflicting` and a note, never chosen between.
- Announced rates are listed before they take effect (to 2027-04-01).
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any, NoReturn
from zoneinfo import ZoneInfo

import httpx

from maplestats_mcp.modules.minimum_wage import constants
from maplestats_mcp.modules.minimum_wage.schemas import MinimumWageRate, MinimumWageRates
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance, raise_localized
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.http import api_get
from maplestats_mcp.shared.i18n import fr_number, pick
from maplestats_mcp.shared.licences import OGL_CANADA
from maplestats_mcp.shared.rate_limiter import get_limiter

_LIMITER = get_limiter(
    constants.SOURCE,
    rate=constants.RATE_LIMIT_PER_SECOND,
    capacity=constants.RATE_LIMIT_CAPACITY,
)
_COLUMNS = {"jurisdiction", "effective_date", "wage", "note"}
_FEDERAL_EN = (
    "The federal rate covers federally regulated employers (banks, telecommunications, "
    "interprovincial transport). Where the province's rate is higher, they pay that one."
)
_FEDERAL_FR = (
    "Le taux fédéral vise les employeurs sous réglementation fédérale (banques, "
    "télécommunications, transport interprovincial). Si le taux de la province est plus élevé, "
    "c'est celui-ci qu'ils versent."
)


def _fold(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text)
    return "".join(c for c in plain if not unicodedata.combining(c)).lower().strip()


_CODES = {
    _fold(name): code for code, names in constants.JURISDICTIONS.items() for name in (code, *names)
} | {"canada": "CA"}


def _today() -> date:
    return datetime.now(ZoneInfo("America/Toronto")).date()


def _changed(detail_en: str, detail_fr: str, lang: str) -> NoReturn:
    raise_localized(
        UpstreamError,
        f"minimum_wage: ESDC's file changed: {detail_en}.",
        f"minimum_wage : le fichier d'EDSC a changé : {detail_fr}.",
        lang,
    )


def parse_wage(text: str) -> float | None:
    """ "$17.60" and "17,60 $" as 17.6; None for an empty cell. Anything else raises."""
    digits = re.sub(r"[\s$]", "", text)
    if not digits:
        return None
    return float(digits.replace(",", "."))


def parse_rates(records: list[dict[str, Any]], lang: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for row in records:
        if not row.keys() >= _COLUMNS:
            _changed(f"columns {sorted(row)}", f"colonnes {sorted(row)}", lang)
        name = (row["jurisdiction"] or "").strip()
        if not name:
            continue
        code = _CODES.get(_fold(name))
        effective: date | None
        wage: float | None = None
        try:
            effective = date.fromisoformat((row["effective_date"] or "").strip())
            wage = parse_wage(row["wage"] or "")
        except ValueError:
            effective = None
        if code is None or effective is None:
            _changed(f"cannot read the row {dict(row)}", f"ligne illisible {dict(row)}", lang)
        rows.append(
            {
                "code": code,
                "jurisdiction": name,
                "effective_date": effective,
                "wage": wage,
                "applies_to": (row["note"] or "").strip() or None,
            }
        )
    if not rows:
        _changed("no rows", "aucune ligne", lang)
    return rows


def correct_rates(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The file's rows with constants.CORRECTIONS applied where the file still needs them."""
    corrected = list(rows)
    for fix in constants.CORRECTIONS:
        own = [row for row in corrected if row["code"] == fix.code]
        if not own or any(row["effective_date"] == fix.effective_date for row in own):
            continue
        if fix.misdated:
            same_day = [row for row in own if row["effective_date"] == fix.misdated]
            wrong = [row for row in same_day if row["wage"] == fix.wage]
            # Alone on that date it would be the rate the file gives for it: left as it is.
            if len(same_day) > len(wrong):
                corrected = [row for row in corrected if row not in wrong]
        corrected.append(
            {
                "code": fix.code,
                "jurisdiction": own[0]["jurisdiction"],
                "effective_date": fix.effective_date,
                "wage": fix.wage,
                "applies_to": None,
                "source_url": fix.source_url,
            }
        )
    return corrected


async def _ask(url: str, params: dict[str, Any], lang: str) -> dict[str, Any]:
    """The `result` of one call to the catalogue's API."""
    await _LIMITER.acquire()
    try:
        data = await api_get(url, params=params)
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        raise_localized(
            UpstreamError if status < 500 else UpstreamUnavailable,
            f"minimum_wage: open.canada.ca returned HTTP {status}.",
            f"minimum_wage : ouvert.canada.ca a renvoyé HTTP {status}.",
            lang,
        )
    except httpx.HTTPError as exc:
        raise_localized(
            UpstreamUnavailable,
            f"minimum_wage: open.canada.ca did not answer ({type(exc).__name__}).",
            f"minimum_wage : ouvert.canada.ca n'a pas répondu ({type(exc).__name__}).",
            lang,
        )
    result = data.get("result") if isinstance(data, dict) else None
    if not isinstance(result, dict):
        _changed("no result", "aucun résultat", lang)
    return result


async def _load(lang: str) -> tuple[list[dict[str, Any]], str, bool]:
    """(rows, the file's address, whether they came from the cache)."""

    async def fetch() -> tuple[list[dict[str, Any]], str]:
        record = await _ask(constants.CKAN_PACKAGE_SHOW, {"id": constants.DATASET_ID}, lang)
        resource = next(
            (
                r
                for r in record.get("resources") or []
                if r.get("language") == [lang] and str(r.get("format")).upper() == "CSV"
            ),
            None,
        )
        if resource is None:
            _changed(f"no CSV in {lang}", f"aucun CSV en {lang}", lang)
        # The catalogue's own copy of the file's rows; the file itself is not downloaded.
        table = await _ask(
            constants.DATASTORE_SEARCH,
            {"resource_id": resource["id"], "limit": constants.MAX_ROWS},
            lang,
        )
        records = table.get("records") or []
        total = table.get("total")
        if total != len(records):
            _changed(f"{len(records)} of {total} rows", f"{len(records)} lignes sur {total}", lang)
        return correct_rates(parse_rates(records, lang)), str(resource.get("url"))

    (rows, url), cached = await cached_fetch(
        f"minimum_wage:rates:{lang}", constants.CACHE_TTL_SECONDS, fetch
    )
    return rows, url, cached


# The groups the file's notes split a jurisdiction's rate into, in either language. Any other
# note (an age, a list of cities, "all regions") covers the jurisdiction's one series.
_SEXES = {"women": r"\b(women|femmes)\b", "men": r"\b(men|hommes)\b"}
_ZONES = {
    "north": r"northern ontario|nord de l.ontario",
    "south": r"southern ontario|sud de l.ontario",
    "toronto": r"oshawa",
    "rural": r"non-urba|\brura",
    "urban": r"\burba",
    "remote": r"distant from the highway|eloignees du reseau routier",
}


def _group(applies_to: str | None) -> tuple[str | None, str | None]:
    """(sex, zone) a rate is limited to; None where its note does not limit it."""
    text = _fold(applies_to or "")

    def first(patterns: dict[str, str]) -> str | None:
        return next((name for name, regex in patterns.items() if re.search(regex, text)), None)

    return first(_SEXES), first(_ZONES)


def _replaces(new: dict[str, Any], old: dict[str, Any]) -> bool:
    """Whether `new` ends `old`: a later rate for the same group or for a wider one.

    The women's rate of Prince Edward Island changed in 1968 and 1969 while the men's stood,
    and only northern Ontario's changed in December 1965. A rate for one group after a rate
    for everyone ends it, as the file then lists the groups one by one.
    """
    if new["effective_date"] <= old["effective_date"]:
        return False
    before, after = _group(old["applies_to"]), _group(new["applies_to"])
    covers = all(now in (None, then) for now, then in zip(after, before, strict=True))
    return covers or before == (None, None)


def _with_ends(rows: list[dict[str, Any]], today: date) -> list[MinimumWageRate]:
    by_code: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_code[row["code"]].append(row)
    rates: list[MinimumWageRate] = []
    for code in constants.JURISDICTIONS:
        own = by_code.get(code, [])
        for row in sorted(own, key=lambda r: r["effective_date"]):
            start = row["effective_date"]
            following = [r["effective_date"] for r in own if _replaces(r, row)]
            until = min(following) - timedelta(days=1) if following else None
            twins = [
                other
                for other in own
                if other["effective_date"] == start
                and other["applies_to"] == row["applies_to"]
                and other["wage"] != row["wage"]
            ]
            rates.append(
                MinimumWageRate(
                    **row,
                    until=until,
                    in_force=start <= today and (until is None or today <= until),
                    conflicting=bool(twins),
                )
            )
    return rates


def _jurisdiction_codes(jurisdictions: list[str] | None, lang: str) -> set[str]:
    if not jurisdictions:
        return set(constants.JURISDICTIONS)
    codes = set()
    for name in jurisdictions:
        code = _CODES.get(_fold(name))
        if code is None:
            known = ", ".join(constants.JURISDICTIONS)
            raise_localized(
                InvalidInput,
                f"jurisdictions: {name!r} is not a province, a territory or 'federal'. "
                f"Fix: use a name or one of {known}.",
                f"jurisdictions : {name!r} n'est ni une province, ni un territoire, ni « fédéral ». "
                f"Solution : utilisez un nom ou l'un de {known}.",
                lang,
            )
        codes.add(code)
    return codes


async def get_rates(
    jurisdictions: list[str] | None = None,
    on_date: date | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = constants.DEFAULT_LIMIT,
    *,
    lang: str = "en",
) -> MinimumWageRates:
    if on_date and (start_date or end_date):
        raise_localized(
            InvalidInput,
            "Pass on_date (the rates in force that day) or start_date and end_date (the "
            "changes between them), not both.",
            "Passez on_date (les taux en vigueur ce jour-là) ou start_date et end_date (les "
            "changements entre les deux), pas les deux.",
            lang,
        )
    if start_date and end_date and start_date > end_date:
        raise_localized(
            InvalidInput,
            f"start_date {start_date} is after end_date {end_date}.",
            f"start_date {start_date} est postérieure à end_date {end_date}.",
            lang,
        )
    if not 1 <= limit <= constants.MAX_LIMIT:
        raise_localized(
            InvalidInput,
            f"limit must be between 1 and {constants.MAX_LIMIT}.",
            f"limit doit être compris entre 1 et {constants.MAX_LIMIT}.",
            lang,
        )
    codes = _jurisdiction_codes(jurisdictions, lang)
    rows, url, cached = await _load(lang)
    today = _today()
    # With no date at all the question is what the rate is now.
    day = on_date or (None if start_date or end_date else today)
    everything = _with_ends(rows, today)
    matched = [
        rate
        for rate in everything
        if rate.code in codes
        and (
            rate.effective_date <= day and (rate.until is None or day <= rate.until)
            if day
            else (start_date or date.min) <= rate.effective_date <= (end_date or date.max)
        )
    ]
    if not matched:
        first = min(row["effective_date"] for row in rows)
        raise_localized(
            NotFound,
            f"No minimum wage rate matches. The file starts on {first}; Nunavut's rates start in "
            "1999.",
            f"Aucun taux de salaire minimum ne correspond. Le fichier commence le {first} ; les "
            "taux du Nunavut commencent en 1999.",
            lang,
        )
    notes: list[str] = []
    if any(rate.code == "CA" for rate in matched):
        notes.append(pick(lang, _FEDERAL_EN, _FEDERAL_FR))
    for rate in matched:
        alone = day and sum(other.code == rate.code for other in matched) == 1
        if alone and _group(rate.applies_to) != (None, None):
            notes.append(
                pick(
                    lang,
                    f"{rate.jurisdiction}: ESDC's file gives only this group's rate for {day}, "
                    f"not what applied to everyone else ({rate.applies_to}).",
                    f"{rate.jurisdiction} : pour le {day}, le fichier d'EDSC ne donne que le taux "
                    f"de ce groupe, pas celui des autres personnes ({rate.applies_to}).",
                )
            )
        if rate.conflicting:
            others = sorted(
                {
                    f"${r.wage:.2f}" if lang == "en" else f"{r.wage:.2f} $".replace(".", ",")
                    for r in matched
                    if r.code == rate.code
                    and r.effective_date == rate.effective_date
                    and r.wage is not None
                }
            )
            text = pick(
                lang,
                f"ESDC's file gives {rate.jurisdiction} {' and '.join(others)} for the same date, "
                f"{rate.effective_date}, with nothing to tell them apart. Check the "
                "jurisdiction's own page before quoting either.",
                f"Le fichier d'EDSC donne à {rate.jurisdiction} {' et '.join(others)} pour la même "
                f"date, {rate.effective_date}, sans rien pour les distinguer. Vérifiez la page de "
                "l'administration concernée avant de citer l'un ou l'autre.",
            )
            if text not in notes:
                notes.append(text)
    corrected = [rate for rate in matched if rate.source_url]
    if corrected:
        listed = ", ".join(f"{rate.code} {rate.effective_date}" for rate in corrected)
        notes.append(
            pick(
                lang,
                f"Not as in ESDC's file, which lacks or misdates them: {listed}. Each comes from "
                "the jurisdiction's own page; cite its source_url.",
                f"Différents du fichier d'EDSC, où ils manquent ou portent une autre date : {listed}. "
                "Chacun vient de la page de l'administration concernée ; citez son source_url.",
            )
        )
    # A date with two rates usually means one of them belongs to another year, so the rate
    # before it may have ended sooner than the file implies.
    unsure = {(r.code, r.effective_date) for r in everything if r.conflicting}
    for rate in matched:
        if (
            rate.wage is not None
            and rate.until
            and (rate.code, rate.until + timedelta(days=1)) in unsure
        ):
            notes.append(
                pick(
                    lang,
                    f"{rate.jurisdiction}: the ${rate.wage:.2f} rate of {rate.effective_date} may "
                    f"have ended before {rate.until}. The file's next date has two rates, so one "
                    "of them may belong to a date in between.",
                    f"{rate.jurisdiction} : le taux de {fr_number(rate.wage, 2)} $ du "
                    f"{rate.effective_date} a peut-être pris fin avant le {rate.until}. La date "
                    "suivante du fichier a deux taux ; l'un d'eux peut appartenir à une date "
                    "intermédiaire.",
                )
            )
    limits = None
    if len(matched) > limit:
        limits = pick(
            lang,
            f"First {limit} of {len(matched)} rates; narrow jurisdictions or dates, or raise limit.",
            f"{limit} premiers taux sur {len(matched)} ; précisez jurisdictions ou les dates, ou "
            "augmentez limit.",
        )
    return MinimumWageRates(
        on_date=day,
        rates=matched[:limit],
        rates_matched=len(matched),
        notes=notes,
        provenance=make_provenance(
            source=constants.SOURCE,
            url=url,
            cached=cached,
            schema_name="minimum_wage.MinimumWageRates",
            coverage=pick(
                lang,
                "General adult minimum wage. Rates for students, liquor servers, homeworkers or "
                "tipped staff are not in the file.",
                "Salaire minimum général des adultes. Les taux des étudiants, du personnel au "
                "pourboire ou des travailleurs à domicile ne sont pas dans le fichier.",
            ),
            limits=limits,
            licence=OGL_CANADA,
            lang=lang,
        ),
    )
