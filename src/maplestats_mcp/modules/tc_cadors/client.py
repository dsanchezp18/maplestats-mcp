"""Client for Transport Canada's CADORS open files.

Every result is built from five files downloaded to their last byte and converted to
Parquet (store.py), all of one daily build: the files are in no date order, so a partial
read would be an arbitrary sample. A count is the number of distinct CADORS numbers; the
occurrence file has one row per number (409,153 rows, no duplicate, live 2026-11-28), and
matches found in the aircraft, event and category files (several rows per occurrence)
are reduced to the occurrences they belong to before anything is counted.

The text filters keep the whole-word, accent- and case-folded matching of `_Words`: each
distinct value of a column (a few thousand over hundreds of thousands of rows) is judged
once in Python, and DuckDB then filters the Parquet rows by the values that matched.
"""

from __future__ import annotations

import calendar
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from maplestats_mcp.modules.tc_cadors import constants, store
from maplestats_mcp.modules.tc_cadors.constants import CadorsFile
from maplestats_mcp.modules.tc_cadors.schemas import (
    Aircraft,
    CountGroup,
    FileCoverage,
    MatchedValues,
    Occurrence,
    OccurrenceCountResult,
    OccurrenceDetail,
    OccurrenceSearchResult,
)
from maplestats_mcp.modules.tc_cadors.store import Store
from maplestats_mcp.shared import duck
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import InvalidInput, NotFound
from maplestats_mcp.shared.executor import run_in_pool
from maplestats_mcp.shared.fr_typography import fr_or_en, lang_error
from maplestats_mcp.shared.i18n import fr_number
from maplestats_mcp.shared.licences import OGL_CANADA
from maplestats_mcp.shared.limits import join_limits
from maplestats_mcp.shared.models import Provenance

_NUMBER = re.compile(r"^\d{4}[A-Za-z]\d{4}$")
_WORD = re.compile(r"[a-z0-9]+")
_OPERATOR_ID = re.compile(r"\s*\(\d+\)\s*$")
_TIME = re.compile(r"^(\d{2})(\d{2}) Z$")
GROUPS = ("year", "month", "province", "region", "aerodrome", "event_type", "category")
_BLANK = {"en": "(not stated)", "fr": "(non indiqué)"}
Row = dict[str, Any]
_IN = "{column} IN (SELECT unnest(?::VARCHAR[]))"


def _tokens(text: str) -> tuple[str, ...]:
    """Whole words of `text`, case and accents folded ("Québec" -> "quebec")."""
    text = text.casefold().replace("œ", "oe").replace("æ", "ae")
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return tuple(_WORD.findall(plain))


class _Words:
    """True for a value holding every word of the query as a whole word.

    "bird" matches "Bird strike" and never "Birdsong"; the files repeat a few
    thousand distinct values over hundreds of thousands of rows, so each value is
    judged once.
    """

    def __init__(self, query: str) -> None:
        self.query = query
        self.want = _tokens(query)
        self._seen: dict[str, bool] = {}

    def __call__(self, value: str | None) -> bool:
        if not value:
            return False
        known = self._seen.get(value)
        if known is None:
            known = set(self.want) <= set(_tokens(value))
            self._seen[value] = known
        return known


@dataclass
class _Filters:
    date_from: str | None = None
    date_to: str | None = None
    occurrence_type: str | None = None
    province: tuple[str, ...] | None = None
    region: _Words | None = None
    aerodrome: _Words | None = None
    aerodrome_ids: frozenset[str] = frozenset()
    operator: _Words | None = None
    make: _Words | None = None
    model: _Words | None = None
    registration: str | None = None
    event_type: _Words | None = None
    category: _Words | None = None

    @property
    def on_aircraft(self) -> bool:
        return bool(self.operator or self.make or self.model or self.registration)


@dataclass
class _Query:
    """The occurrence rows meeting every filter, as SQL over `occurrence o`."""

    where: str
    params: list[Any]
    matched: list[MatchedValues]


def _words(value: str | None, name: str, lang: str) -> _Words | None:
    if value is None or not value.strip():
        return None
    words = _Words(value.strip())
    if not words.want:
        raise lang_error(
            InvalidInput,
            lang,
            f"{name} holds no letter or digit to match: {value!r}.",
            f"{name} ne contient ni lettre ni chiffre à comparer : {value!r}.",
        )
    return words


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
        else:
            day = date.fromisoformat(text)
    except ValueError:
        raise lang_error(
            InvalidInput,
            lang,
            f"{name} must be YYYY-MM-DD, YYYY-MM or YYYY, got {value!r}.",
            f"{name} doit être de la forme AAAA-MM-JJ, AAAA-MM ou AAAA ; reçu {value!r}.",
        ) from None
    return day.isoformat()


def _filters(
    *,
    date_from: str | None,
    date_to: str | None,
    occurrence_type: str | None,
    province: str | None,
    region: str | None,
    aerodrome: str | None,
    operator: str | None,
    make: str | None,
    model: str | None,
    registration: str | None,
    event_type: str | None,
    category: str | None,
    lang: str,
) -> _Filters:
    first = _date_bound(date_from, "date_from", False, lang)
    last = _date_bound(date_to, "date_to", True, lang)
    if first and last and first > last:
        raise lang_error(
            InvalidInput,
            lang,
            f"date_from ({first}) is after date_to ({last}); swap them.",
            f"date_from ({first}) est postérieur à date_to ({last}) ; inversez-les.",
        )
    kind = None
    if occurrence_type:
        kind = occurrence_type.strip().capitalize()
        if kind not in ("Accident", "Incident"):
            raise lang_error(
                InvalidInput,
                lang,
                f"occurrence_type must be 'accident' or 'incident', got {occurrence_type!r}.",
                f"occurrence_type doit être 'accident' ou 'incident' ; reçu {occurrence_type!r}.",
            )
    place = None
    if province and province.strip():
        text = province.strip()
        place = _tokens(constants.PROVINCE_CODES.get(text.upper(), text))
        if not place:
            raise lang_error(
                InvalidInput,
                lang,
                f"province holds no letter to match: {province!r}.",
                f"province ne contient aucune lettre à comparer : {province!r}.",
            )
    mark = None
    if registration and registration.strip():
        mark = _mark(registration)
        if not mark:
            raise lang_error(
                InvalidInput,
                lang,
                f"registration holds no letter or digit: {registration!r}.",
                f"registration ne contient ni lettre ni chiffre : {registration!r}.",
            )
    field_words = _words(aerodrome, "aerodrome", lang)
    ids: frozenset[str] = frozenset()
    if field_words is not None:
        code = _mark(field_words.query)
        # The file holds ICAO and Transport Canada identifiers (CYYZ, CAA1), never the
        # three-letter airline code, which for these aerodromes is the identifier
        # without its leading C (YYZ).
        ids = frozenset({code, "C" + code} if len(code) == 3 else {code})
    return _Filters(
        date_from=first,
        date_to=last,
        occurrence_type=kind,
        province=place,
        region=_words(region, "region", lang),
        aerodrome=field_words,
        aerodrome_ids=ids,
        operator=_words(operator, "operator", lang),
        make=_words(make, "make", lang),
        model=_words(model, "model", lang),
        registration=mark,
        event_type=_words(event_type, "event_type", lang),
        category=_words(category, "category", lang),
    )


def _mark(value: str) -> str:
    """A registration or identifier as letters and digits only, upper case."""
    return re.sub(r"[^A-Z0-9]", "", value.upper())


def _int(value: str | None) -> int | None:
    """The file's decimals as whole numbers: "0E-18" is 0, "1979.000000000000000000" 1979."""
    if value is None:
        return None
    try:
        number = Decimal(value.strip())
    except (InvalidOperation, ValueError):
        return None
    return int(number) if number.is_finite() else None


def _text(value: str | None) -> str | None:
    # Three owner fields run over several lines, with CRLF breaks.
    if value is None:
        return None
    value = value.replace("\r\n", "\n").strip()
    return value or None


def _label(row: Row, english: str, french: str, lang: str) -> str:
    """The value in the call's language, or the other column when that one is blank."""
    first, second = (french, english) if lang == "fr" else (english, french)
    return (row[first] or "").strip() or (row[second] or "").strip()


def _summary(values: Counter[str], name: str, left_out: list[str] | None = None) -> MatchedValues:
    return MatchedValues(
        filter=name,
        values=[value for value, _ in values.most_common(constants.MATCHED_VALUES_SHOWN)],
        distinct_values=len(values),
        not_included=(left_out or [])[: constants.MATCHED_VALUES_SHOWN],
    )


# --- queries over the Parquet files ----------------------------------------------------


def _open(opened: Store) -> Any:
    """A DuckDB connection with one view per file of the store.

    `file_row_number` is the row's place in the published file, kept so a record's lists
    read in the file's own order.
    """
    connection = duck.connect()
    try:
        # One thread: the host has one vCPU, and a query over these tables is a fraction of
        # a second either way.
        connection.execute("SET threads=1")
        for key, path in opened.paths.items():
            connection.execute(
                f"CREATE VIEW {key} AS SELECT * FROM "
                f"read_parquet('{store.sql_path(path)}', file_row_number=true)"
            )
    except BaseException:
        connection.close()
        raise
    return connection


def _records(connection: Any, sql: str, params: list[Any] | None = None) -> list[Row]:
    cursor = connection.execute(sql, params or [])
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def _distinct(connection: Any, table: str, *columns: str) -> set[str]:
    """Every distinct non-blank value of the columns."""
    values: set[str] = set()
    for column in columns:
        sql = f"SELECT DISTINCT {column} FROM {table} WHERE {column} IS NOT NULL"
        values.update(value for (value,) in connection.execute(sql).fetchall())
    return values


def _occurrence(row: Row, lang: str) -> Occurrence:
    clock = _TIME.match((row["occurrencetime"] or "").strip())
    return Occurrence(
        cadors_number=row["cadorsnumber"],
        occurrence_type=_text(
            _label(row, "occurrencetypedescriptione", "occurrencetypedescriptionf", lang)
        ),
        occurrence_date=row["occurrencedate"],
        time_utc=f"{clock.group(1)}:{clock.group(2)}" if clock else None,
        day_or_night=_text(row["dayornight"]),
        fatalities=_int(row["fatalities"]),
        injuries=_int(row["injuries"]),
        aerodrome_id=_text(row["aerodromeid"]),
        aerodrome_name=_text(row["aerodromelocation"]),
        location=_text(row["occurrencelocation"]),
        province=_text(_label(row, "subdivision_enm", "subdivision_fnm", lang)),
        region=_text(_label(row, "tc_region_enm", "tc_region_fnm", lang)),
        country=_text(_label(row, "country_enm", "country_fnm", lang)),
        world_area=_text(_label(row, "worldareanamee", "worldareanamef", lang)),
        occurrence_class=_text(
            _label(row, "occurrence_class_type_elbl", "occurrence_class_type_flbl", lang)
        ),
        tsb_occurrence_number=_text(row["tsboccurrencenumber"]),
        aor_number=_text(row["aornumber"]),
    )


def _aircraft_where(
    f: _Filters,
    operators: list[str] | None,
    makes: list[str] | None,
    models: list[str] | None,
) -> tuple[str, list[Any]]:
    """The aircraft rows `a` whose operator, make and model are among these values and
    whose registration is the one asked for."""
    parts = ["TRUE"]
    params: list[Any] = []
    for column, values in (
        ("operator", operators),
        ("aircraft_make_name_nm", makes),
        ("aircraft_model_name_nm", models),
    ):
        if values is not None:
            parts.append(_IN.format(column=f"a.{column}"))
            params.append(values)
    if f.registration is not None:
        # Canadian marks are published without their C- prefix (GJZT for C-GJZT).
        parts.append(
            "(a.canadian_mark = ? OR a.foreign_mark = ? "
            "OR (a.canadian_mark <> '' AND 'C' || a.canadian_mark = ?) "
            "OR 'C' || ? = a.canadian_mark)"
        )
        params.extend([f.registration] * 4)
    return " AND ".join(parts), params


def _aircraft_numbers(connection: Any, f: _Filters) -> tuple[str, list[Any], list[MatchedValues]]:
    """SQL for the CADORS numbers with one aircraft row meeting every aircraft filter.

    An operator named exactly ("Air Canada" is "AIR CANADA (5262)") is taken alone:
    whole words would add AIR CANADA ROUGE and AIR CANADA JAZZ, other carriers. With
    no operator of that exact name the whole-word matches are used, and both cases
    list what matched. Make and model have no exact-name rule: they match whole words.
    """
    operators = makes = models = None
    if f.operator is not None:
        operators = sorted(
            v for v in _distinct(connection, "aircraft", "operator") if f.operator(v)
        )
    if f.make is not None:
        makes = sorted(
            v for v in _distinct(connection, "aircraft", "aircraft_make_name_nm") if f.make(v)
        )
    if f.model is not None:
        models = sorted(
            v for v in _distinct(connection, "aircraft", "aircraft_model_name_nm") if f.model(v)
        )
    where, params = _aircraft_where(f, operators, makes, models)
    groups = connection.execute(
        "SELECT a.operator, a.aircraft_make_name_nm, a.aircraft_model_name_nm, count(*) "
        f"FROM aircraft a WHERE {where} GROUP BY ALL ORDER BY 4 DESC, 1, 2, 3",
        params,
    ).fetchall()
    kept = groups
    final_operators = operators
    left_out: list[str] = []
    if f.operator is not None and operators is not None:
        want = f.operator.want
        exact = {
            name: want in (_tokens(name), _tokens(_OPERATOR_ID.sub("", name))) for name in operators
        }
        if any(exact.values()):
            others: Counter[str] = Counter()
            for operator, _, _, rows in groups:
                if not exact[operator]:
                    others[operator] += rows
            left_out = [value for value, _ in others.most_common()]
            kept = [group for group in groups if exact[group[0]]]
            final_operators = [name for name in operators if exact[name]]
    matched: list[MatchedValues] = []
    for position, name, active in (
        (0, "operator", f.operator),
        (1, "make", f.make),
        (2, "model", f.model),
    ):
        if active is not None:
            values: Counter[str] = Counter()
            for group in kept:
                values[group[position]] += group[3]
            matched.append(_summary(values, name, left_out if name == "operator" else None))
    final_where, final_params = _aircraft_where(f, final_operators, makes, models)
    return f"SELECT a.cadorsnumber FROM aircraft a WHERE {final_where}", final_params, matched


_EVENT_FILES: list[tuple[CadorsFile, tuple[str, str]]] = [
    (constants.AIRCRAFT_EVENT, ("event_name_enm", "event_name_fnm")),
    (constants.OCCURRENCE_EVENT, ("event_name_enm", "event_name_fnm")),
]
_CATEGORY_FILES: list[tuple[CadorsFile, tuple[str, str]]] = [
    (constants.CATEGORY, ("occurrence_category_etxt", "occurrence_category_ftxt")),
]


def _named_numbers(
    connection: Any,
    group: list[tuple[CadorsFile, tuple[str, str]]],
    words: _Words,
    lang: str,
    name: str,
) -> tuple[str, list[Any], MatchedValues]:
    """SQL for the CADORS numbers with a row whose English or French name matches `words`."""
    values: Counter[str] = Counter()
    selects: list[str] = []
    params: list[Any] = []
    for file, (english, french) in group:
        rows = connection.execute(
            f"SELECT {english}, {french}, count(*) FROM {file.key} GROUP BY ALL ORDER BY 1, 2"
        ).fetchall()
        english_hits: set[str] = set()
        french_hits: set[str] = set()
        for en, fr, count in rows:
            hit_en, hit_fr = words(en), words(fr)
            if hit_en:
                english_hits.add(en)
            if hit_fr:
                french_hits.add(fr)
            if hit_en or hit_fr:
                values[_label({"en": en, "fr": fr}, "en", "fr", lang)] += count
        selects.append(
            f"SELECT cadorsnumber FROM {file.key} WHERE {_IN.format(column=english)} "
            f"OR {_IN.format(column=french)}"
        )
        params.extend([sorted(english_hits), sorted(french_hits)])
    return " UNION ALL ".join(selects), params, _summary(values, name)


def _province_values(connection: Any, f: _Filters, *columns: str) -> list[str]:
    """The published names (either language) that are exactly the province asked for."""
    return sorted(
        v for v in _distinct(connection, "occurrence", *columns) if _tokens(v) == f.province
    )


def _occurrence_query(connection: Any, f: _Filters, lang: str) -> _Query:
    """Every filter as SQL over `occurrence o`, and what each text filter matched."""
    parts = ["TRUE"]
    params: list[Any] = []
    matched: list[MatchedValues] = []
    if f.on_aircraft:
        sql, found_params, found = _aircraft_numbers(connection, f)
        parts.append(f"o.cadorsnumber IN ({sql})")
        params.extend(found_params)
        matched.extend(found)
    for words, group, name in (
        (f.event_type, _EVENT_FILES, "event_type"),
        (f.category, _CATEGORY_FILES, "category"),
    ):
        if words is not None:
            sql, found_params, summary = _named_numbers(connection, group, words, lang, name)
            parts.append(f"o.cadorsnumber IN ({sql})")
            params.extend(found_params)
            matched.append(summary)
    if f.date_from is not None:
        parts.append("o.occurrencedate >= CAST(? AS DATE)")
        params.append(f.date_from)
    if f.date_to is not None:
        parts.append("o.occurrencedate <= CAST(? AS DATE)")
        params.append(f.date_to)
    if f.occurrence_type is not None:
        parts.append("o.occurrencetypedescriptione = ?")
        params.append(f.occurrence_type)
    if f.province is not None:
        names = _province_values(connection, f, "subdivision_enm", "subdivision_fnm")
        parts.append(
            f"({_IN.format(column='o.subdivision_enm')} OR {_IN.format(column='o.subdivision_fnm')})"
        )
        params.extend([names, names])
    if f.region is not None:
        names = sorted(
            v
            for v in _distinct(connection, "occurrence", "tc_region_enm", "tc_region_fnm")
            if f.region(v)
        )
        parts.append(
            f"({_IN.format(column='o.tc_region_enm')} OR {_IN.format(column='o.tc_region_fnm')})"
        )
        params.extend([names, names])
    if f.aerodrome is not None:
        names = sorted(
            v for v in _distinct(connection, "occurrence", "aerodromelocation") if f.aerodrome(v)
        )
        parts.append(
            f"(upper(o.aerodromeid) IN (SELECT unnest(?::VARCHAR[])) "
            f"OR {_IN.format(column='o.aerodromelocation')})"
        )
        params.extend([sorted(f.aerodrome_ids), names])
    return _Query(" AND ".join(parts), params, matched)


def _aerodrome_summary(connection: Any, query: _Query) -> MatchedValues:
    values: Counter[str] = Counter(
        dict(
            connection.execute(
                "SELECT trim(concat_ws(' ', o.aerodromeid, o.aerodromelocation)), count(*) "
                f"FROM occurrence o WHERE {query.where} GROUP BY 1 ORDER BY 2 DESC, 1",
                query.params,
            ).fetchall()
        )
    )
    return _summary(values, "aerodrome")


def _incomplete_from(months: Counter[str], modified: datetime | None = None) -> str | None:
    """First month of the newest run of months far below the same months a year before.

    Live 2026-11-28 the file held 1,516 occurrences for August 2026 (2,471 for August
    2025) and 7 for September to November: the newest months are essentially
    missing from the files, so a count for them says nothing about occurrences.

    The run starts at the newest month of the file, but never later than the month the
    file was last modified: one occurrence mistyped into the future would otherwise be
    the newest month, hold almost nothing, and the run would end at once.
    """
    if not months:
        return None
    anchor = max(months)
    if modified is not None:
        anchor = min(anchor, f"{modified.year:04d}-{modified.month:02d}")
    year, month = (int(part) for part in anchor.split("-"))
    found: str | None = None
    for _ in range(12):
        current, before = f"{year:04d}-{month:02d}", f"{year - 1:04d}-{month:02d}"
        if months[before] < 100 or months[current] >= 0.75 * months[before]:
            break
        found = current
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    return found


def _coverage(connection: Any, opened: Store) -> FileCoverage:
    """What the whole occurrence file holds, whatever the filters kept."""
    rows, earliest, latest = connection.execute(
        "SELECT count(*), min(occurrencedate), max(occurrencedate) FROM occurrence"
    ).fetchone()
    months: Counter[str] = Counter(
        dict(
            connection.execute(
                "SELECT strftime(occurrencedate, '%Y-%m'), count(*) FROM occurrence "
                "WHERE occurrencedate IS NOT NULL GROUP BY 1"
            ).fetchall()
        )
    )
    modified = opened.modified.get("occurrence")
    return FileCoverage(
        occurrences_in_file=rows,
        earliest_date=earliest,
        latest_date=latest,
        file_last_modified=modified,
        files_last_modified=dict(opened.modified),
        incomplete_from=_incomplete_from(months, modified),
    )


def _caveat(lang: str) -> str:
    return fr_or_en(lang, constants.CAVEAT_EN, constants.CAVEAT_FR)


def _builds(opened: Store) -> str:
    return ", ".join(
        f"{key} {when:%Y-%m-%d %H:%M:%S}" for key, when in sorted(opened.modified.items())
    )


def _urls(opened: Store) -> str:
    return ", ".join(file.url for file in constants.ALL_FILES if file.key in opened.paths)


def _provenance(
    *,
    schema: str,
    opened: Store,
    coverage: FileCoverage | None,
    note: str | None,
    lang: str,
) -> Provenance:
    parts = [_caveat(lang)]
    if coverage is not None:
        parts.append(
            fr_or_en(
                lang,
                f"Whole files, downloaded once per daily build and queried from Parquet: "
                f"{coverage.occurrences_in_file:,} occurrences dated {coverage.earliest_date} "
                f"to {coverage.latest_date}.",
                f"Fichiers entiers, téléchargés une fois par version quotidienne et interrogés "
                f"en Parquet : {fr_number(coverage.occurrences_in_file)} événements datés du "
                f"{coverage.earliest_date} au {coverage.latest_date}.",
            )
        )
        if coverage.incomplete_from:
            parts.append(
                fr_or_en(
                    lang,
                    f"From {coverage.incomplete_from} on, the file holds far fewer occurrences "
                    "than in the same months a year earlier: recent months are essentially "
                    "missing from the published files, so a low count there is a gap in the "
                    "data, not fewer occurrences.",
                    f"À partir de {coverage.incomplete_from}, le fichier contient beaucoup moins "
                    "d'événements que pour les mêmes mois un an plus tôt : les mois récents "
                    "manquent pour l'essentiel dans les fichiers publiés ; un chiffre faible y "
                    "est une lacune des données, et non une baisse des événements.",
                )
            )
    parts.append(
        fr_or_en(
            lang,
            f"Files of one daily build, Last-Modified (UTC): {_builds(opened)}.",
            f"Fichiers d'une même version quotidienne, date de modification (UTC) : "
            f"{_builds(opened)}.",
        )
    )
    parts.append(
        fr_or_en(lang, f"Source files: {_urls(opened)}.", f"Fichiers sources : {_urls(opened)}.")
    )
    parts.append(
        fr_or_en(
            lang,
            "Times are UTC; the file does not state the zone of the date beside them. The "
            "open files carry no narrative: the text of a report is only on Transport "
            "Canada's CADORS site.",
            "Les heures sont en UTC ; le fichier n'indique pas le fuseau de la date qui les "
            "accompagne. Les fichiers ouverts ne contiennent pas le récit : le texte d'un "
            "rapport ne se trouve que sur le site du SCRQEAC de Transports Canada.",
        )
    )
    return make_provenance(
        source=constants.SOURCE,
        url=constants.OCCURRENCE.url,
        cached=opened.cached,
        schema_name=schema,
        as_of=opened.modified.get("occurrence"),
        freshness=fr_or_en(
            lang,
            "Files replaced daily; a new occurrence appears after Transport Canada's review.",
            "Fichiers remplacés chaque jour ; un nouvel événement paraît après l'examen de "
            "Transports Canada.",
        ),
        coverage=" ".join(parts),
        limits=note,
        licence=OGL_CANADA,
        lang=lang,
    )


def _needed(f: _Filters, group_by: str | None = None) -> list[CadorsFile]:
    needed = [constants.OCCURRENCE]
    if f.on_aircraft:
        needed.append(constants.AIRCRAFT)
    if f.event_type is not None or group_by == "event_type":
        needed.extend(file for file, _ in _EVENT_FILES)
    if f.category is not None or group_by == "category":
        needed.append(constants.CATEGORY)
    return needed


def _no_match_note(matched: list[MatchedValues], lang: str) -> str | None:
    empty = [m.filter for m in matched if not m.values]
    if empty:
        names = ", ".join(empty)
        return fr_or_en(
            lang,
            f"No row of the whole file matches {names} (whole words, accents and case "
            "ignored); check the spelling.",
            f"Aucune ligne du fichier entier ne correspond à {names} (mots entiers, sans "
            "égard aux accents ni à la casse) ; vérifiez l'orthographe.",
        )
    return fr_or_en(
        lang,
        "No occurrence in the whole file meets every filter.",
        "Aucun événement du fichier entier ne satisfait tous les filtres.",
    )


def _aerodrome_note(f: _Filters, lang: str) -> str | None:
    if f.aerodrome is None or len(f.aerodrome_ids) < 2:
        return None
    code = min(f.aerodrome_ids, key=len)
    return fr_or_en(
        lang,
        f"{code} was also read as the identifier C{code}: the file holds ICAO and Transport "
        "Canada identifiers, not three-letter airline codes.",
        f"{code} a aussi été lu comme l'indicatif C{code} : le fichier contient des "
        "indicatifs de l'OACI et de Transports Canada, non les codes à trois lettres des "
        "transporteurs.",
    )


def _search_sync(
    opened: Store, f: _Filters, lang: str, newest: bool, limit: int, offset: int
) -> tuple[list[Occurrence], int, list[MatchedValues], FileCoverage]:
    with _open(opened) as connection:
        query = _occurrence_query(connection, f, lang)
        total = connection.execute(
            f"SELECT count(DISTINCT o.cadorsnumber) FROM occurrence o WHERE {query.where}",
            query.params,
        ).fetchone()[0]
        # "Newest" is by date and time, never by position: the file is in no date order.
        # An occurrence with no date or no time comes last in either direction.
        way = "DESC" if newest else "ASC"
        rows = _records(
            connection,
            f"SELECT o.* FROM occurrence o WHERE {query.where} "
            f"ORDER BY o.occurrencedate {way} NULLS LAST, o.occurrencetime {way} NULLS LAST, "
            f"o.cadorsnumber {way} LIMIT ? OFFSET ?",
            [*query.params, limit, offset],
        )
        matched = list(query.matched)
        if f.aerodrome is not None:
            matched.append(_aerodrome_summary(connection, query))
        coverage = _coverage(connection, opened)
    return [_occurrence(row, lang) for row in rows], total, matched, coverage


async def search_occurrences(
    *,
    date_from: str | None = None,
    date_to: str | None = None,
    occurrence_type: str | None = None,
    province: str | None = None,
    region: str | None = None,
    aerodrome: str | None = None,
    operator: str | None = None,
    make: str | None = None,
    model: str | None = None,
    registration: str | None = None,
    event_type: str | None = None,
    category: str | None = None,
    order: str = "newest",
    limit: int = constants.LIMIT_DEFAULT,
    page: int = 1,
    lang: str = "en",
) -> OccurrenceSearchResult:
    """Occurrences meeting every filter, by date and time, newest first by default."""
    if limit < 1 or limit > constants.LIMIT_MAX:
        raise lang_error(
            InvalidInput,
            lang,
            f"limit must be between 1 and {constants.LIMIT_MAX}, got {limit}.",
            f"limit doit être compris entre 1 et {constants.LIMIT_MAX} ; reçu {limit}.",
        )
    if page < 1 or page * limit > constants.SEARCH_WINDOW_MAX:
        raise lang_error(
            InvalidInput,
            lang,
            f"page must be at least 1 and page x limit at most {constants.SEARCH_WINDOW_MAX:,}, "
            f"got page={page}, limit={limit}. Narrow the search (date_from, date_to, province) "
            "to reach other occurrences.",
            f"page doit valoir au moins 1 et page x limit au plus "
            f"{fr_number(constants.SEARCH_WINDOW_MAX)} ; reçu page={page}, limit={limit}. "
            "Resserrez la recherche (date_from, date_to, province) pour atteindre d'autres "
            "événements.",
        )
    if order not in ("newest", "oldest"):
        raise lang_error(
            InvalidInput,
            lang,
            f"order must be 'newest' or 'oldest', got {order!r}.",
            f"order doit être 'newest' ou 'oldest' ; reçu {order!r}.",
        )
    f = _filters(
        date_from=date_from,
        date_to=date_to,
        occurrence_type=occurrence_type,
        province=province,
        region=region,
        aerodrome=aerodrome,
        operator=operator,
        make=make,
        model=model,
        registration=registration,
        event_type=event_type,
        category=category,
        lang=lang,
    )
    start = (page - 1) * limit
    opened = await store.load(_needed(f), store.new_deadline(), lang)
    async with store.scan():
        shown, total, matched, coverage = await run_in_pool(
            _search_sync, opened, f, lang, order == "newest", limit, start
        )
    has_more = start + len(shown) < total
    notes: list[str | None] = [_aerodrome_note(f, lang), opened.note]
    if total == 0:
        notes.append(_no_match_note(matched, lang))
    elif has_more:
        notes.append(
            fr_or_en(
                lang,
                f"Occurrences {start + 1} to {start + len(shown)} of {total:,}, {order} first; "
                f"next page is page={page + 1}.",
                f"Événements {start + 1} à {start + len(shown)} sur {fr_number(total)}, "
                f"{'plus récents' if order == 'newest' else 'plus anciens'} d'abord ; page "
                f"suivante : page={page + 1}.",
            )
        )
    note = join_limits(*notes)
    return OccurrenceSearchResult(
        occurrences=shown,
        returned_count=len(shown),
        total_matched=total,
        has_more=has_more,
        order=order,
        page=page,
        limit=limit,
        matched=matched,
        coverage=coverage,
        caveat=_caveat(lang),
        note=note,
        provenance=_provenance(
            schema="tc_cadors.OccurrenceSearchResult",
            opened=opened,
            coverage=coverage,
            note=note,
            lang=lang,
        ),
    )


def _pick(lang: str, english: str, french: str) -> str:
    return _label({"en": english, "fr": french}, "en", "fr", lang)


def _count_sync(
    opened: Store, f: _Filters, lang: str, group_by: str
) -> tuple[Counter[str], dict[str, str], int, int, list[MatchedValues], FileCoverage]:
    """(occurrences per group key, labels, total, occurrences in no group, matched, coverage)."""
    pairs = {
        "province": ("subdivision_enm", "subdivision_fnm"),
        "region": ("tc_region_enm", "tc_region_fnm"),
    }
    counts: Counter[str] = Counter()
    labels: dict[str, str] = {}
    without = 0
    with _open(opened) as connection:
        query = _occurrence_query(connection, f, lang)
        where = f"FROM occurrence o WHERE {query.where}"
        total = connection.execute(
            f"SELECT count(DISTINCT o.cadorsnumber) {where}", query.params
        ).fetchone()[0]
        if group_by in ("year", "month"):
            pattern = "%Y" if group_by == "year" else "%Y-%m"
            for key, count in connection.execute(
                f"SELECT coalesce(strftime(o.occurrencedate, '{pattern}'), ''), "
                "count(DISTINCT o.cadorsnumber) "
                f"{where} GROUP BY 1",
                query.params,
            ).fetchall():
                counts[key] += count
        elif group_by == "aerodrome":
            names: dict[str, Counter[str]] = {}
            for key, name, count in connection.execute(
                "SELECT upper(trim(coalesce(o.aerodromeid, ''))), "
                f"trim(coalesce(o.aerodromelocation, '')), count(DISTINCT o.cadorsnumber) {where} "
                "GROUP BY 1, 2 ORDER BY 3 DESC, 2",
                query.params,
            ).fetchall():
                counts[key] += count
                if key and name:
                    names.setdefault(key, Counter())[name] += count
            for key, seen in names.items():
                # One aerodrome is written several ways ("Kelowna", "KELOWNA BC (CYLW)").
                labels[key] = seen.most_common(1)[0][0]
        elif group_by in pairs:
            english, french = pairs[group_by]
            # A name's French label is its first non-blank one: some rows of a name leave
            # the French column empty ("Florida" is "Floride" on all but a few).
            for key, name, count in connection.execute(
                f"SELECT trim(coalesce(o.{english}, '')), min(o.{french}), "
                "count(DISTINCT o.cadorsnumber) "
                f"{where} GROUP BY 1 ORDER BY 1",
                query.params,
            ).fetchall():
                counts[key] += count
                if key:
                    labels[key] = _pick(lang, key, name or "")
        else:
            group = _EVENT_FILES if group_by == "event_type" else _CATEGORY_FILES
            union = " UNION ALL ".join(
                f"SELECT cadorsnumber, {english} AS en, {french} AS fr FROM {file.key} "
                f"WHERE {english} IS NOT NULL"
                for file, (english, french) in group
            )
            inside = f"cadorsnumber IN (SELECT o.cadorsnumber {where})"
            # An event repeats for each aircraft of an occurrence, and "ELT" can sit in both
            # event files: each (occurrence, name) pair is counted once.
            for key, name, count in connection.execute(
                f"SELECT en, min(fr), count(DISTINCT cadorsnumber) FROM ({union}) e "
                f"WHERE {inside} GROUP BY en",
                query.params,
            ).fetchall():
                counts[key] += count
                labels[key] = name if lang == "fr" and name else key
            grouped = connection.execute(
                f"SELECT count(DISTINCT cadorsnumber) FROM ({union}) e WHERE {inside}",
                query.params,
            ).fetchone()[0]
            without = total - grouped
        matched = list(query.matched)
        if f.aerodrome is not None:
            matched.append(_aerodrome_summary(connection, query))
        coverage = _coverage(connection, opened)
    return counts, labels, total, without, matched, coverage


async def count_occurrences(
    *,
    group_by: str = "year",
    date_from: str | None = None,
    date_to: str | None = None,
    occurrence_type: str | None = None,
    province: str | None = None,
    region: str | None = None,
    aerodrome: str | None = None,
    operator: str | None = None,
    make: str | None = None,
    model: str | None = None,
    registration: str | None = None,
    event_type: str | None = None,
    category: str | None = None,
    limit: int = constants.GROUPS_DEFAULT,
    lang: str = "en",
) -> OccurrenceCountResult:
    """Distinct CADORS numbers meeting every filter, per group, from the whole files."""
    if group_by not in GROUPS:
        raise lang_error(
            InvalidInput,
            lang,
            f"group_by must be one of {', '.join(GROUPS)}; got {group_by!r}.",
            f"group_by doit être l'une des valeurs {', '.join(GROUPS)} ; reçu {group_by!r}.",
        )
    if limit < 1 or limit > constants.GROUPS_MAX:
        raise lang_error(
            InvalidInput,
            lang,
            f"limit must be between 1 and {constants.GROUPS_MAX}, got {limit}.",
            f"limit doit être compris entre 1 et {constants.GROUPS_MAX} ; reçu {limit}.",
        )
    f = _filters(
        date_from=date_from,
        date_to=date_to,
        occurrence_type=occurrence_type,
        province=province,
        region=region,
        aerodrome=aerodrome,
        operator=operator,
        make=make,
        model=model,
        registration=registration,
        event_type=event_type,
        category=category,
        lang=lang,
    )
    opened = await store.load(_needed(f, group_by), store.new_deadline(), lang)
    async with store.scan():
        counts, labels, total, without, matched, coverage = await run_in_pool(
            _count_sync, opened, f, lang, group_by
        )
    by_period = group_by in ("year", "month")
    if by_period:
        # The newest periods are kept when the list is cut, in time order.
        ordered = sorted(counts.items())[-limit:]
    else:
        ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:limit]
    groups = [
        CountGroup(
            key=key or _BLANK[lang],
            label=labels.get(key) if key else None,
            occurrences=value,
        )
        for key, value in ordered
    ]
    overlapping = group_by in ("event_type", "category")
    hidden = None if overlapping else max(0, total - sum(group.occurrences for group in groups))
    notes: list[str | None] = [_aerodrome_note(f, lang), opened.note]
    if total == 0:
        notes.append(_no_match_note(matched, lang))
    if overlapping and total:
        notes.append(
            fr_or_en(
                lang,
                "An occurrence with several of these is counted once under each, so the "
                f"groups add up to more than total_occurrences ({total:,}); {without:,} "
                "matching occurrences have none.",
                "Un événement qui en compte plusieurs est compté une fois sous chacun : la "
                f"somme des groupes dépasse total_occurrences ({fr_number(total)}) ; "
                f"{fr_number(without)} événements correspondants n'en ont aucun.",
            )
        )
    if len(groups) < len(counts):
        kept = fr_or_en(
            lang,
            "the newest periods" if by_period else "the largest groups",
            "les périodes les plus récentes" if by_period else "les groupes les plus nombreux",
        )
        rest = (
            ""
            if hidden is None
            else fr_or_en(
                lang,
                f" The groups not shown hold {hidden:,} occurrences.",
                f" Les groupes non affichés comptent {fr_number(hidden)} événements.",
            )
        )
        notes.append(
            fr_or_en(
                lang,
                f"{len(groups)} of {len(counts):,} groups shown ({kept}); raise limit (up to "
                f"{constants.GROUPS_MAX}) or narrow the filters.",
                f"{len(groups)} groupes affichés sur {fr_number(len(counts))} ({kept}) ; "
                f"augmentez limit (jusqu'à {constants.GROUPS_MAX}) ou resserrez les filtres.",
            )
            + rest
        )
    note = join_limits(*notes)
    return OccurrenceCountResult(
        group_by=group_by,
        groups=groups,
        total_occurrences=total,
        groups_total=len(counts),
        occurrences_in_groups_not_shown=hidden,
        occurrences_without_group=without,
        matched=matched,
        coverage=coverage,
        caveat=_caveat(lang),
        note=note,
        provenance=_provenance(
            schema="tc_cadors.OccurrenceCountResult",
            opened=opened,
            coverage=coverage,
            note=note,
            lang=lang,
        ),
    )


def _exists_sync(opened: Store, wanted: str) -> bool:
    with _open(opened) as connection:
        found = connection.execute(
            "SELECT 1 FROM occurrence WHERE upper(cadorsnumber) = ? LIMIT 1", [wanted]
        ).fetchone()
    return found is not None


def _aircraft(row: Row, events: list[str], lang: str) -> Aircraft:
    def pick(english: str, french: str) -> str | None:
        return _text(_label(row, english, french, lang))

    homebuilt = (row["homebuiltaircraft"] or "").strip().lower()
    return Aircraft(
        aircraft_number=_int(row["aircraftnumber"]),
        registration=_text(row["aircraftregistration"]),
        foreign_registration=_text(row["foreignaircraftregistration"]),
        flight_number=_text(row["flightnumber"]),
        flight_rule=pick("flight_rule_enm", "flight_rule_fnm"),
        category=pick("categorydescriptione", "categorydescriptionf"),
        registration_country=pick("country_enm", "country_fnm"),
        make=_text(row["aircraft_make_name_nm"]),
        model=_text(row["aircraft_model_name_nm"]),
        year_built=_int(row["aircraftyearbuilt"]),
        homebuilt={"yes": True, "no": False}.get(homebuilt),
        engine_make=_text(row["engine_manufacturer_name_nm"]),
        engine_model=_text(row["engine_model_name_nm"]),
        engine_type=pick("enginetypedescriptione", "enginetypedescriptionf"),
        gear_type=pick("geartypedescriptione", "geartypedescriptionf"),
        phase_of_flight=pick("phasenamee", "phasenamef"),
        damage=pick("damagedescriptione", "damagedescriptionf"),
        operator=_text(row["operator"]),
        operator_type=pick("operatortypedescriptione", "operatortypedescriptionf"),
        operation_sector=pick("operation_sector_elbl", "operation_sector_flbl"),
        # Returned as published (owner decision).
        owner=_text(row["owner"]),
        events=events,
    )


def _detail_sync(
    opened: Store, wanted: str, lang: str
) -> tuple[Occurrence | None, list[str], list[str], list[Aircraft]]:
    """The occurrence and, for that number only, its rows in the other four files."""
    with _open(opened) as connection:
        found = _records(
            connection,
            "SELECT * FROM occurrence WHERE upper(cadorsnumber) = ? "
            "ORDER BY file_row_number LIMIT 1",
            [wanted],
        )
        if not found:
            return None, [], [], []

        def mine(table: str) -> list[Row]:
            return _records(
                connection,
                f"SELECT * FROM {table} WHERE upper(cadorsnumber) = ? ORDER BY file_row_number",
                [wanted],
            )

        def names(table: str, english: str, french: str) -> list[str]:
            out: list[str] = []
            for row in mine(table):
                name = _label(row, english, french, lang)
                if name and name not in out:
                    out.append(name)
            return out

        by_aircraft: dict[int | None, list[tuple[int, str]]] = {}
        for row in mine("aircraft_event"):
            name = _label(row, "event_name_enm", "event_name_fnm", lang)
            by_aircraft.setdefault(_int(row["aircraftnumber"]), []).append(
                (_int(row["event_seq_num"]) or 0, name)
            )
        aircraft = [
            _aircraft(
                row,
                [name for _, name in sorted(by_aircraft.get(_int(row["aircraftnumber"]), []))],
                lang,
            )
            for row in mine("aircraft")
        ]
        aircraft.sort(key=lambda item: item.aircraft_number or 0)
        return (
            _occurrence(found[0], lang),
            names("category", "occurrence_category_etxt", "occurrence_category_ftxt"),
            names("occurrence_event", "event_name_enm", "event_name_fnm"),
            aircraft,
        )


def _not_found(number: str, opened: Store, lang: str) -> NotFound:
    day = opened.modified["occurrence"].strftime("%Y-%m-%d")
    return lang_error(
        NotFound,
        lang,
        f"No CADORS occurrence {number.upper()} in Transport Canada's open file (the whole "
        f"file of {day}). A recent report may not be in the file yet.",
        f"aucun événement {number.upper()} dans le fichier ouvert du SCRQEAC de Transports "
        f"Canada (le fichier entier du {day}). Un rapport récent peut ne pas encore y figurer.",
    )


async def get_occurrence(cadors_number: str, lang: str = "en") -> OccurrenceDetail:
    """One occurrence with its categories, events and aircraft, joined on the CADORS number."""
    number = cadors_number.strip()
    if not _NUMBER.match(number):
        raise lang_error(
            InvalidInput,
            lang,
            "cadors_number is a year, a region letter and four digits, e.g. '2026Q2443'; "
            f"got {cadors_number!r}.",
            "cadors_number se compose d'une année, d'une lettre de région et de quatre "
            f"chiffres, p. ex. '2026Q2443' ; reçu {cadors_number!r}.",
        )
    wanted = number.upper()
    deadline = store.new_deadline()
    # The occurrence file alone settles whether the number exists: an unknown number
    # raises here without the other four files being fetched.
    first = await store.load([constants.OCCURRENCE], deadline, lang)
    async with store.scan():
        known = await run_in_pool(_exists_sync, first, wanted)
    if not known:
        raise _not_found(number, first, lang)
    opened = await store.load(list(constants.ALL_FILES), deadline, lang)
    async with store.scan():
        occurrence, categories, events, aircraft = await run_in_pool(
            _detail_sync, opened, wanted, lang
        )
    if occurrence is None:
        # The occurrence file was replaced between the two loads and no longer lists it.
        raise _not_found(number, opened, lang)
    note = opened.note
    if not aircraft:
        note = join_limits(
            note,
            fr_or_en(
                lang,
                "The aircraft file has no row for this occurrence.",
                "Le fichier des aéronefs n'a aucune ligne pour cet événement.",
            ),
        )
    return OccurrenceDetail(
        occurrence=occurrence,
        categories=categories,
        events=events,
        aircraft=aircraft,
        files_last_modified=dict(opened.modified),
        caveat=_caveat(lang),
        note=note,
        provenance=_provenance(
            schema="tc_cadors.OccurrenceDetail",
            opened=opened,
            coverage=None,
            note=note,
            lang=lang,
        ),
    )
