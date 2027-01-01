"""Reads the profile's tables and lines the cities up."""

from __future__ import annotations

import asyncio
import math
from dataclasses import dataclass
from typing import Any

from maplestats_mcp.modules.city import constants, places
from maplestats_mcp.modules.city.constants import Indicator
from maplestats_mcp.modules.city.places import City, Member, Place
from maplestats_mcp.modules.city.schemas import CityAreas, CityFigure, CityProfile, IndicatorKey
from maplestats_mcp.modules.statcan.wds import client as wds
from maplestats_mcp.modules.statcan.wds import context
from maplestats_mcp.modules.statcan.wds.schemas import ObservationRow, VectorSeries
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import (
    DataLocked,
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)
from maplestats_mcp.shared.fr_typography import lang_error
from maplestats_mcp.shared.i18n import normalize_lang, pick
from maplestats_mcp.shared.json_utils import list_or_empty

_TABLE_ERRORS = (NotFound, UpstreamError, UpstreamUnavailable, DataLocked)


@dataclass
class Table:
    pid: int
    metadata: dict[str, Any]
    cached: bool
    members: list[Member]

    @property
    def end(self) -> str:
        return str(self.metadata.get("cubeEndDate") or "")[:10]

    def canada(self) -> int | None:
        return next(
            (int(m["memberId"]) for m in self.members if m["memberNameEn"] == "Canada"), None
        )


@dataclass
class Wanted:
    """One row to fill: the series to read, or why there is none."""

    indicator: Indicator
    city: City
    area: str | None = None
    member: int | None = None
    missing: str | None = None


def _coordinate(geography: int, members: tuple[tuple[int, str], ...]) -> str:
    return ".".join(str(i) for i in (geography, *(m for m, _ in members)))


def _check_members(table: Table, indicator: Indicator, lang: str) -> None:
    dimensions = sorted(
        list_or_empty(table.metadata, "dimension"), key=lambda d: int(d["dimensionPositionId"])
    )[1:]
    for members in filter(None, (indicator.members, indicator.error_members)):
        names = [
            next(
                (
                    str(m["memberNameEn"])
                    for m in list_or_empty(d, "member")
                    if int(m["memberId"]) == member
                ),
                "",
            )
            for d, (member, _) in zip(dimensions, members, strict=False)
        ]
        if len(dimensions) != len(members) or not all(
            n.startswith(start) for n, (_, start) in zip(names, members, strict=True)
        ):
            raise lang_error(
                UpstreamError,
                lang,
                f"Statistics Canada changed the members of table "
                f"{context.table_number(table.pid)}, so this figure was not read.",
                f"Statistique Canada a modifié les membres du tableau "
                f"{context.table_number(table.pid)} ; ce chiffre n'a donc pas été lu.",
            )


async def _table(pid: int) -> Table:
    metadata, cached = await wds.cube_metadata_raw(pid)
    return Table(pid, metadata, cached, places.geography(metadata))


async def _tables(pids: set[int]) -> dict[int, Table | Exception]:
    """A table that does not answer costs its own figures, not the whole profile."""
    ordered = sorted(pids)
    results = await asyncio.gather(*(_table(p) for p in ordered), return_exceptions=True)
    found: dict[int, Table | Exception] = {}
    for pid, result in zip(ordered, results, strict=True):
        if isinstance(result, BaseException) and not isinstance(result, _TABLE_ERRORS):
            raise result
        found[pid] = result
    return found


def _name(member: Member, lang: str) -> str:
    return str(member["memberNameFr" if lang == "fr" else "memberNameEn"])


def _no_municipality(city: City, lang: str) -> str:
    return pick(
        lang,
        f"No municipality is named {city.label}: only the metropolitan area has this name.",
        f"Aucune municipalité ne s'appelle {city.label} : seule la région métropolitaine "
        "porte ce nom.",
    )


def _not_covered(indicator: Indicator, metro: Place, lang: str) -> str:
    table = context.table_number(indicator.table)
    if metro.kind == "CA" and indicator.key in ("unemployment_rate", "crime_severity_index"):
        return pick(
            lang,
            f"Published for census metropolitan areas only (table {table}); {metro.short} is a "
            "smaller census agglomeration.",
            f"Publié seulement pour les régions métropolitaines de recensement (tableau {table}) "
            f"; {metro.short} est une agglomération de recensement, plus petite.",
        )
    return pick(
        lang,
        f"Table {table} does not cover {metro.short}.",
        f"Le tableau {table} ne couvre pas {metro.short}.",
    )


def _wanted(indicator: Indicator, city: City, table: Table, lang: str) -> list[Wanted]:
    """The row or rows of one indicator for one city (two when two police services serve it)."""
    town, metro = city.municipality, city.metro
    if indicator.level == "police_service":
        if town is None:
            return [Wanted(indicator, city, missing=_no_municipality(city, lang))]
        services = places.police_members(table.members, town)
        if not services:
            reason = pick(
                lang,
                "No police service is listed for this municipality alone; a regional, "
                "provincial or RCMP detachment may cover it with others.",
                "Aucun service de police n'est répertorié pour cette seule municipalité ; un "
                "service régional, provincial ou de la GRC peut la couvrir avec d'autres.",
            )
            return [Wanted(indicator, city, missing=reason)]
        return [Wanted(indicator, city, _name(m, lang), int(m["memberId"])) for m in services]
    if indicator.level == "municipality":
        if town is None:
            return [Wanted(indicator, city, missing=_no_municipality(city, lang))]
        member = next(
            (
                m
                for m in table.members
                if m.get("classificationCode") == town.code
                and places.level(m) == constants.GEO_MUNICIPALITY
            ),
            None,
        )
        if member is None:
            reason = pick(
                lang,
                f"Table {context.table_number(indicator.table)} does not list {town.short}.",
                f"Le tableau {context.table_number(indicator.table)} ne contient pas {town.short}.",
            )
            return [Wanted(indicator, city, town.label, missing=reason)]
        return [Wanted(indicator, city, town.label, int(member["memberId"]))]
    if metro is None:
        assert town is not None
        # CMHC surveys some towns of 10,000 or more that belong to no CMA or CA.
        if indicator.key == "rent_two_bedroom" and (
            member := places.metro_members(table.members).get(town.code)
        ):
            return [Wanted(indicator, city, _name(member, lang), int(member["memberId"]))]
        reason = pick(
            lang,
            f"{town.short} is outside every census metropolitan area and census agglomeration.",
            f"{town.short} est à l'extérieur de toute région métropolitaine et agglomération "
            "de recensement.",
        )
        return [Wanted(indicator, city, missing=reason)]
    member = places.metro_members(table.members).get(metro.code)
    if member is None:
        return [Wanted(indicator, city, metro.label, missing=_not_covered(indicator, metro, lang))]
    return [Wanted(indicator, city, metro.label, int(member["memberId"]))]


def _latest(series: VectorSeries | None) -> ObservationRow | None:
    return series.observations[-1] if series and series.observations else None


def _scaled(o: ObservationRow | None) -> float | None:
    if o is None or o.value is None:
        return None
    # An integer times a power of ten stays exact; 6.9 x 1 stays 6.9.
    return o.value if o.scale_multiplier == 1 else o.value * o.scale_multiplier


def _flags(o: ObservationRow) -> str | None:
    flags = [
        text or f"code {code}"
        for code, text in ((o.status_code, o.status), (o.symbol_code, o.symbol))
        if code
    ]
    return "; ".join(flags) or None


def _reason(i: Indicator, o: ObservationRow | None, end: str, lang: str) -> str | None:
    """Why the latest observation gives no current figure, or None when it does."""
    if o is None:
        return pick(
            lang,
            "Statistics Canada returned no value for this area.",
            "Statistique Canada n'a renvoyé aucune valeur pour cette région.",
        )
    when = i.period(o.ref_period)
    if o.value is None:
        why = _flags(o) or (o.security_level if o.security_level_code else None)
        return pick(
            lang,
            f"Not published for {when}" + (f": {why}." if why else "."),
            f"Non publié pour {when}" + (f" : {why}." if why else "."),
        )
    if o.ref_period.isoformat() < end:
        return pick(
            lang,
            f"The series for this area stopped in {when}.",
            f"La série de cette région s'arrête en {when}.",
        )
    return None


async def _read(pid: int, coordinates: set[str]) -> tuple[dict[str, VectorSeries], bool]:
    data = await wds.get_data_from_cube_pid_coords_and_latest_n_periods(pid, sorted(coordinates), 1)
    series = data.series or [data]
    return {_short(s.coordinate): s for s in series}, data.provenance.cached


def _short(coordinate: str) -> str:
    """'35.1.0.0.0.0.0.0.0.0' -> '35.1': no member has id 0."""
    return ".".join(p for p in coordinate.split(".") if p != "0")


def _compare(rows: list[CityFigure], indicator: Indicator) -> None:
    """Fill vs_first from the first city's row, when there is exactly one to compare with."""
    if not rows:
        return
    firsts = [r for r in rows if r.city == rows[0].city and r.value is not None]
    if len(firsts) != 1:
        return
    base = firsts[0]
    assert base.value is not None
    for row in rows:
        if row.city == base.city or row.value is None:
            continue
        if (row.area_level, row.period) != (base.area_level, base.period):
            continue
        if indicator.points:
            gap = row.value - base.value
            row.vs_first, row.vs_first_unit = round(gap, 1), "points"
            if row.standard_error is not None and base.standard_error is not None:
                margin = 1.96 * math.hypot(row.standard_error, base.standard_error)
                row.within_sampling_error = abs(gap) <= margin
        elif base.value:
            row.vs_first = round((row.value / base.value - 1) * 100, 1)
            row.vs_first_unit = "percent"


def _notes(rows: list[CityFigure], cities: list[City], lang: str) -> list[str]:
    notes = [
        pick(
            lang,
            "A municipality and its metropolitan area are different places: compare a city "
            "with another only on rows with the same area_level, and name the area of each "
            "figure.",
            "Une municipalité et sa région métropolitaine sont deux territoires différents : "
            "ne comparez des villes que sur des lignes au même area_level, et nommez le "
            "territoire de chaque chiffre.",
        )
    ]
    by_metro: dict[str, list[str]] = {}
    for c in cities:
        if c.metro:
            by_metro.setdefault(c.metro.short, []).append(c.label)
    for metro, names in by_metro.items():
        if len(names) > 1:
            listed = ", ".join(names)
            notes.append(
                pick(
                    lang,
                    f"{listed} are in the same metropolitan area ({metro}), so their "
                    "metropolitan rows repeat.",
                    f"{listed} sont dans la même région métropolitaine ({metro}) ; leurs "
                    "lignes métropolitaines se répètent donc.",
                )
            )
    texts: dict[IndicatorKey, tuple[str, str]] = {
        "population": (
            (
                "Population: estimates for July 1 on 2021 boundaries; the latest year is "
                "preliminary and will be revised."
            ),
            (
                "Population : estimations au 1er juillet selon les limites de 2021 ; la dernière "
                "année est provisoire et sera révisée."
            ),
        ),
        "median_household_income": (
            (
                "Household income: 2021 Census, for 2020, when pandemic benefits raised incomes. "
                "It is the latest income published for municipalities in these tables."
            ),
            (
                "Revenu des ménages : Recensement de 2021, pour 2020, année où les prestations "
                "liées à la pandémie ont relevé les revenus. C'est le plus récent publié pour les "
                "municipalités dans ces tableaux."
            ),
        ),
        "median_family_income": (
            (
                "Family income: tax data, for couples and one-parent families only. People living "
                "alone are left out, so it is higher than household income; do not read the two as "
                "a change over time."
            ),
            (
                "Revenu des familles : données fiscales, pour les couples et les familles "
                "monoparentales seulement. Les personnes seules en sont exclues, d'où un chiffre "
                "plus élevé que le revenu des ménages ; l'écart n'est pas une évolution."
            ),
        ),
        "rent_two_bedroom": (
            (
                "Rent: CMHC's October survey of what tenants pay in purpose-built apartment "
                "buildings, not the asking rent of a vacant unit."
            ),
            (
                "Loyer : enquête d'octobre de la SCHL sur ce que paient les locataires dans les "
                "immeubles locatifs, et non le loyer demandé pour un logement vacant."
            ),
        ),
        "unemployment_rate": (
            (
                "Unemployment: Labour Force Survey, average of the month shown and the two before "
                "it. within_sampling_error=true means the survey cannot tell the two cities apart."
            ),
            (
                "Chômage : Enquête sur la population active, moyenne du mois indiqué et des deux "
                "précédents. within_sampling_error=true signifie que l'enquête ne permet pas de "
                "départager les deux villes."
            ),
        ),
        "crime_severity_index": (
            (
                "Crime: crimes reported to police, weighted by seriousness. It depends on what is "
                "reported and on police practice, counts crimes by visitors against the residents, "
                "and police areas do not follow municipal or metropolitan limits exactly."
            ),
            (
                "Criminalité : crimes déclarés à la police, pondérés par leur gravité. L'indice "
                "dépend des signalements et des pratiques policières, rapporte aux résidents les "
                "crimes commis par des visiteurs, et les territoires policiers ne suivent pas "
                "exactement les limites municipales ou métropolitaines."
            ),
        ),
    }
    shown = {r.indicator for r in rows if r.value is not None}
    notes += [pick(lang, en, fr) for key, (en, fr) in texts.items() if key in shown]
    return notes


async def city_profile(cities: list[str], *, lang: str = "en") -> CityProfile:
    lang = normalize_lang(lang)
    wds.use_lang(lang)
    asked = [c.strip() for c in cities if c.strip()]
    if not 1 <= len(asked) <= constants.MAX_CITIES:
        raise lang_error(
            InvalidInput,
            lang,
            f"Give 1 to {constants.MAX_CITIES} cities.",
            f"Donnez de 1 à {constants.MAX_CITIES} villes.",
        )
    directory_tables = await asyncio.gather(
        *(
            wds.cube_metadata_raw(p)
            for p in (constants.MUNICIPALITIES, constants.METROS, constants.MEMBERSHIP)
        )
    )
    municipalities, metros, membership = (t[0] for t in directory_tables)
    directory = places.build(municipalities, metros, membership, lang)
    found: list[City] = []
    for name in asked:
        city = places.find(directory, name, lang)
        if all(city.label != c.label for c in found):
            found.append(city)
            continue
        # Langley's city and its district share the label without the type.
        twin = next(c for c in found if c.label == city.label)
        if city.municipality != twin.municipality:
            full = city.municipality or city.metro
            assert full is not None
            found.append(City(full.label, city.municipality, city.metro, city.note))

    indicators = list(constants.INDICATORS)
    codes = {c.municipality.code[:2] for c in found if c.municipality}
    police = {
        code: constants.police_indicator(constants.POLICE_TABLES[code]) for code in sorted(codes)
    }
    tables = await _tables({i.table for i in indicators} | {p.table for p in police.values()})

    plan: list[tuple[Indicator, list[Wanted]]] = []
    for indicator in indicators:
        plan.append((indicator, _plan(indicator, found, tables, lang)))
    if police:
        # One block of rows for the police services, whatever province each table is for.
        rows = [
            w
            for c in found
            for w in (
                _plan(police[c.municipality.code[:2]], [c], tables, lang)
                if c.municipality
                else [Wanted(next(iter(police.values())), c, missing=_no_municipality(c, lang))]
            )
        ]
        plan.append((next(iter(police.values())), rows))

    coordinates: dict[int, set[str]] = {}
    for _, wanted in plan:
        for w in wanted:
            table = tables[w.indicator.table]
            if w.member is None or isinstance(table, Exception):
                continue
            needed = coordinates.setdefault(table.pid, set())
            needed.add(_coordinate(w.member, w.indicator.members))
            if w.indicator.error_members:
                needed.add(_coordinate(w.member, w.indicator.error_members))
            if w.indicator.canada and (canada := table.canada()):
                needed.add(_coordinate(canada, w.indicator.members))
    ordered = sorted(coordinates)
    answers = await asyncio.gather(
        *(_read(p, coordinates[p]) for p in ordered), return_exceptions=True
    )
    data: dict[int, dict[str, VectorSeries]] = {}
    unread: dict[int, str] = {}
    cached = all(t[1] for t in directory_tables)
    for pid, answer in zip(ordered, answers, strict=True):
        if isinstance(answer, BaseException):
            if not isinstance(answer, _TABLE_ERRORS):
                raise answer
            unread[pid] = str(answer)
        else:
            data[pid], from_cache = answer
            cached = cached and from_cache
    if ordered and not data:
        raise UpstreamUnavailable(next(iter(unread.values())))

    rows_out: list[CityFigure] = []
    used: dict[int, VectorSeries] = {}
    for indicator, wanted in plan:
        block: list[CityFigure] = []
        for w in wanted:
            block += _figure(w, tables[w.indicator.table], data, unread, used, lang)
        block = _current_services(block) if indicator.level == "police_service" else block
        _compare(block, indicator)
        rows_out += block

    citations = []
    for pid in dict.fromkeys(
        int(r.table.replace("-", "")[:8]) for r in rows_out if r.value is not None
    ):
        table = tables[pid]
        assert isinstance(table, Table)
        title = table.metadata["cubeTitleFr" if lang == "fr" else "cubeTitleEn"]
        # Cited without a vector: each row gives its own.
        citations.append(
            context.citation(
                used[pid].model_copy(update={"vector_id": 0}),
                title,
                str(table.metadata.get("releaseTime") or ""),
                lang,
            )
        )
    return CityProfile(
        cities=[
            CityAreas(
                city=c.label,
                municipality=c.municipality.label if c.municipality else None,
                municipality_code=c.municipality.code if c.municipality else None,
                metropolitan_area=c.metro.label if c.metro else None,
                metropolitan_code=c.metro.code if c.metro else None,
                note=c.note,
            )
            for c in found
        ],
        rows=rows_out,
        notes=_notes(rows_out, found, lang),
        citations=citations,
        provenance=make_provenance(
            source="statcan-wds",
            url="https://www150.statcan.gc.ca/t1/wds/rest/getDataFromCubePidCoordAndLatestNPeriods",
            cached=cached,
            schema_name="city.CityProfile",
            coverage=pick(
                lang,
                "Values as published by Statistics Canada; vs_first is computed by MapleStats "
                "and is not an endorsement by Statistics Canada.",
                "Valeurs telles que publiées par Statistique Canada ; vs_first est calculé par "
                "MapleStats et ne constitue pas une approbation de Statistique Canada.",
            ),
            lang=lang,
        ),
    )


def _plan(
    indicator: Indicator, cities: list[City], tables: dict[int, Table | Exception], lang: str
) -> list[Wanted]:
    table = tables[indicator.table]
    if isinstance(table, Table):
        try:
            _check_members(table, indicator, lang)
        except UpstreamError as exc:
            table = exc
    if isinstance(table, Exception):
        return [Wanted(indicator, c, missing=str(table)) for c in cities]
    return [w for c in cities for w in _wanted(indicator, c, table, lang)]


def _figure(
    w: Wanted,
    table: Table | Exception,
    data: dict[int, dict[str, VectorSeries]],
    unread: dict[int, str],
    used: dict[int, VectorSeries],
    lang: str,
) -> list[CityFigure]:
    i = w.indicator
    row = CityFigure(
        indicator=i.key,
        label=pick(lang, i.en, i.fr),
        city=w.city.label,
        # A town outside every CMA and CA that CMHC surveys by itself.
        area_level=(
            "municipality"
            if i.level == "metropolitan_area" and w.member is not None and w.city.metro is None
            else i.level
        ),
        area=w.area,
        unit=pick(lang, *i.unit),
        table=context.table_number(i.table),
        missing=w.missing,
    )
    if w.member is None or isinstance(table, Exception):
        return [row]
    if i.table in unread:
        row.missing = unread[i.table]
        return [row]
    read = data[i.table]
    series = read.get(_coordinate(w.member, i.members))
    latest = _latest(series)
    row.missing = _reason(i, latest, table.end, lang)
    if row.missing or latest is None or series is None:
        return [row]
    row.value = _scaled(latest)
    row.period = i.period(latest.ref_period)
    row.quality = _flags(latest)
    row.vector_id = series.vector_id or None
    used.setdefault(i.table, series)
    if i.error_members:
        error = _latest(read.get(_coordinate(w.member, i.error_members)))
        if error is not None and error.ref_period == latest.ref_period:
            row.standard_error = _scaled(error)
    if i.canada and (canada := table.canada()):
        whole = _latest(read.get(_coordinate(canada, i.members)))
        if whole is not None and whole.ref_period == latest.ref_period:
            row.canada = _scaled(whole)
    return [row]


def _current_services(rows: list[CityFigure]) -> list[CityFigure]:
    """Drop a city's disbanded services when another reports (Ottawa lists two, one current)."""
    reporting = {r.city for r in rows if r.value is not None}
    kept: list[CityFigure] = []
    silent: set[str] = set()
    for r in rows:
        if r.value is None:
            if r.city in reporting or r.city in silent:
                continue
            silent.add(r.city)
        kept.append(r)
    return kept
