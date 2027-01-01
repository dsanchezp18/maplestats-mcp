"""Trade, the Census, climate stations, the World Bank and the OECD.

They work like the queries in grammar.py: filter(), tail() and between() are
turned into the server's arguments where it can take them, and what cannot be
fetched whole is an error.
"""

from __future__ import annotations

import itertools
import math
import re
import warnings
from typing import Any

import polars as pl

from maplestats.client import MapleStatsError, Result
from maplestats.grammar import (
    MAX_PAGES,
    Query,
    _as_list,
    _asked_values,
    _equality,
    _period_start,
    _refuse_partial,
    _refuse_trimmed,
    _Where,
    clean_name,
)
from maplestats.tidy import _TRIMMED, provenance

_PROVINCE_CODES = (
    "NL", "PE", "NS", "NB", "QC", "ON", "MB", "SK", "AB", "BC", "YT", "NT", "NU"
)  # fmt: skip
_ROW_CAP = re.compile(r"of each series are returned|de chaque série sont")

_DAILY = {
    "temp_mean": "MEAN_TEMPERATURE",
    "temp_min": "MIN_TEMPERATURE",
    "temp_max": "MAX_TEMPERATURE",
    "precip": "TOTAL_PRECIPITATION",
    "rain": "TOTAL_RAIN",
    "snow": "TOTAL_SNOW",
    "snow_ground": "SNOW_ON_GROUND",
    "temp_mean_flag": "MEAN_TEMPERATURE_FLAG",
    "temp_min_flag": "MIN_TEMPERATURE_FLAG",
    "temp_max_flag": "MAX_TEMPERATURE_FLAG",
    "precip_flag": "TOTAL_PRECIPITATION_FLAG",
}
_MONTHLY = {
    "temp_mean": "MEAN_TEMPERATURE",
    "temp_min": "MIN_TEMPERATURE",
    "temp_max": "MAX_TEMPERATURE",
    "precip": "TOTAL_PRECIPITATION",
    "snow": "TOTAL_SNOWFALL",
    "snow_ground": "SNOW_ON_GROUND_LAST_DAY",
    "temp_days": "DAYS_WITH_VALID_MEAN_TEMP",
    "precip_days": "DAYS_WITH_VALID_PRECIP",
}


def _month(period: str) -> int:
    """ "2024-03" as a count of months."""
    return int(period[:4]) * 12 + int(period[5:7]) - 1


def _month_text(number: int) -> str:
    return f"{number // 12}-{number % 12 + 1:02d}"


class TradeQuery(Query):
    """Canada's merchandise trade by HS code: one row per period and commodity."""

    _tool = "cimt_get_trade"

    def _keys(self, data: pl.DataFrame) -> list[str]:
        return ["hs_code", "partner", "province"]

    def _run(self) -> Result:
        asked = self._arguments
        chosen: dict[str, list[str]] = {}

        def server(where: _Where) -> bool:
            keys = [clean_name(r) for r in where.roots]
            if len(keys) != 1 or keys[0] not in ("hs_code", "partner", "province"):
                return False
            key = keys[0]
            if key in chosen or asked.get(key) is not None:
                return False
            every = where.expr is None and where.value in ("all", "provinces")
            values = [where.value] if every else _asked_values(where)
            if not values:
                return False
            chosen[key] = values
            return True

        local, latest, start, end = self._plan(server)
        codes = chosen.get("hs_code") or _as_list(asked.get("hs_code") or [])
        if not codes:
            raise MapleStatsError(
                "Give hs_code, or filter(hs_code=). Find codes with "
                'ms.query("cimt_search_commodities", query="crude petroleum").'
            )
        partners = chosen.get("partner") or _as_list(asked.get("partner") or []) or [""]
        provinces = chosen.get("province") or _as_list(asked.get("province") or [])
        if {"all", "provinces"} & set(provinces):
            provinces = list(_PROVINCE_CODES)

        published = self._client.call_tool("cimt_get_periods")
        first = _month(published["first_period"])
        newest = _month(published["latest_period"])
        yearly = asked["period"] == "year"
        last = newest if end is None else min(_month(end), newest)
        begin = first if start is None else _month(start)
        if latest and start is None:
            begin = 12 * (last // 12 - latest + 1) if yearly else last - latest + 1
        # A year is summed from all of its published months.
        if yearly:
            begin = 12 * (begin // 12)
            last = min(12 * (last // 12) + 11, newest)
        begin = max(begin, first)

        if begin > last:
            raise MapleStatsError(
                f"StatCan publishes this trade from {published['first_period']} to "
                f"{published['latest_period']}."
            )

        combined = list(itertools.product(codes, partners))
        if len(combined) > MAX_PAGES:
            raise MapleStatsError("That is more series than a query fetches.")
        raws: list[dict[str, Any]] = []
        for code, partner in combined:
            arguments: dict[str, Any] = {
                "direction": asked["direction"],
                "from_period": _month_text(begin),
                "to_period": _month_text(last),
                "hs_code": code,
                "partner": partner or None,
                "provinces": provinces or None,
                "hs_level": asked["hs_level"],
                "annualize": yearly,
                "limit": 5000,
                "lang": asked.get("lang"),
            }
            raws += self._replies({k: v for k, v in arguments.items() if v is not None})

        rows = [row for raw in raws for row in raw["rows"]]
        columns = {
            "ref_date": [_period_start(r["period"]) for r in rows],
            "hs_code": [r.get("hs_code") for r in rows],
            "commodity": [r.get("hs_description") for r in rows],
            "partner": [r.get("partner") for r in rows],
            "province": [r.get("province") for r in rows],
            "value": [r.get("value_cad") for r in rows],
            "quantity": [r.get("quantity") for r in rows],
            "unit": [r.get("unit") for r in rows],
        }
        schema: dict[str, Any] = dict.fromkeys(columns, pl.String)
        schema |= {"value": pl.Float64, "quantity": pl.Float64}
        data = pl.DataFrame(columns, schema=schema, strict=False).with_columns(
            pl.col("ref_date").str.to_date()
        )
        if yearly:
            covered = [r.get("months_covered") for r in rows]
            data = data.with_columns(months_covered=pl.Series(covered, dtype=pl.Int64))
            short = sorted(
                {
                    d.year
                    for d, n in zip(data["ref_date"], covered, strict=True)
                    if n < 12
                }
            )
            if short:
                warnings.warn(
                    f"Not a whole year: {', '.join(map(str, short))} "
                    "(see months_covered).",
                    stacklevel=4,
                )
        data = data.sort("ref_date", "value", descending=[False, True])

        limits = " ".join(str(provenance(r).get("limits") or "") for r in raws)
        if re.search("could not be loaded|chargé", limits):
            warnings.warn(
                "StatCan's code lists could not be loaded, so some names come from "
                "stored lists and units may be missing (see .provenance).",
                stacklevel=4,
            )
        if yearly:
            _refuse_partial(self, data, 12, local)
        return self._finish(self._apply(data, local), raws)

    def _replies(self, arguments: dict[str, Any]) -> list[dict[str, Any]]:
        """One request; a cut reply is asked again in shorter periods."""
        if len(self._requests) >= MAX_PAGES:
            raise MapleStatsError(
                "This is more than a query fetches. Narrow hs_code, the dates or "
                'the partner, or use period="year".'
            )
        self._requests.append((self._tool, arguments))
        raw = self._client.call_tool(self._tool, **arguments)
        limits = str(provenance(raw).get("limits") or "")
        if not raw.get("truncated") and not _TRIMMED.search(limits):
            return [raw]

        begin = _month(arguments["from_period"])
        last = _month(arguments["to_period"])
        unit = 12 if arguments["annualize"] else 1
        units = math.ceil((last - begin + 1) / unit)
        if units <= 1:
            raise MapleStatsError(
                f"One {'year' if unit > 1 else 'month'} of hs_code "
                f"{arguments['hs_code']} is more than the server sends at once. "
                "Give a longer hs_code, or fewer provinces."
            )
        kept = max(raw.get("returned_count") or 1, 1)
        pieces = min(units, max(2, math.ceil(1.2 * raw["total_count"] / kept)))
        size = math.ceil(units / pieces) * unit
        return [
            part
            for at in range(begin, last + 1, size)
            for part in self._replies(
                arguments
                | {
                    "from_period": _month_text(at),
                    "to_period": _month_text(min(at + size - 1, last)),
                }
            )
        ]


class CensusQuery(Query):
    """2021 Census Profile values: one row per geography and characteristic."""

    _tool = "statcan_census_profile_get_data"
    _can_tail = False
    _can_span = False

    def _run(self) -> Result:
        asked = self._arguments
        chosen: dict[str, list[str]] = {}

        def server(where: _Where) -> bool:
            keys = [clean_name(r) for r in where.roots]
            names = {"geo": "geography", "geography": "geography"}
            names["characteristic_code"] = "characteristic"
            key = names.get(keys[0]) if len(keys) == 1 else None
            if key is None or key in chosen or asked.get(key) is not None:
                return False
            values = _asked_values(where)
            if where.expr is None and isinstance(where.value, int):
                values = [str(where.value)]
            if not values:
                return False
            chosen[key] = values
            return True

        local, _, _, _ = self._plan(server)
        places = chosen.get("geography") or _as_list(asked.get("geography") or [])
        traits = chosen.get("characteristic") or _as_list(
            asked.get("characteristic") or []
        )
        if not places or not traits:
            raise MapleStatsError(
                "Give characteristic and geography, or filter(characteristic_code=) "
                "and filter(geography=). Find a characteristic with "
                'ms.query("statcan_census_profile_search_characteristic", '
                'query="median income").'
            )
        arguments = {
            "geography_codes": [str(p) for p in places],
            "characteristic_codes": [str(c) for c in traits],
            "level": asked.get("level"),
            "gender": asked["gender"],
            "statistic": asked["statistic"],
            "lang": asked.get("lang"),
        }
        arguments = {k: v for k, v in arguments.items() if v is not None}
        self._requests.append((self._tool, arguments))
        raw = self._client.call_tool(self._tool, **arguments)
        _refuse_trimmed(self._tool, raw)
        rows = raw["values"]
        columns = {
            "geography": [
                re.sub(r"\s*\[[^\]]*\]", "", r.get("geography_name") or "")
                for r in rows
            ],
            "geography_code": [r.get("geography_code") for r in rows],
            "characteristic_code": [str(r.get("characteristic_code")) for r in rows],
            "characteristic": [r.get("characteristic_name") for r in rows],
            "gender": [r.get("gender") for r in rows],
            "statistic": [r.get("statistic") for r in rows],
            "value": [r.get("value") for r in rows],
            "ci_low": [r.get("confidence_interval_low") for r in rows],
            "ci_high": [r.get("confidence_interval_high") for r in rows],
            "flag": [r.get("flag") for r in rows],
        }
        schema: dict[str, Any] = dict.fromkeys(columns, pl.String)
        schema |= dict.fromkeys(("value", "ci_low", "ci_high"), pl.Float64)
        data = pl.DataFrame(columns, schema=schema, strict=False)

        # Which place a name was read as, and any pair that has no value.
        note = provenance(raw).get("coverage")
        wanted = len(places) * len(traits)
        if len(rows) < wanted:
            warnings.warn(
                f"{len(rows)} of {wanted} values came back. {note}", stacklevel=4
            )
        elif note:
            warnings.warn(str(note), stacklevel=4)
        return self._finish(self._apply(data, local), [raw])


class ClimateQuery(Query):
    """Records of one or more weather stations: one row per day or month."""

    _tool = "eccc_query_items"

    def _keys(self, data: pl.DataFrame) -> list[str]:
        return ["station_id"]

    def _run(self) -> Result:
        asked = self._arguments
        local, latest, start, end = self._plan(lambda where: False)
        monthly = asked["frequency"] == "monthly"
        fields = _MONTHLY if monthly else _DAILY
        raws: list[dict[str, Any]] = []
        records: list[tuple[str, dict[str, Any]]] = []
        for station in asked["station"]:
            arguments: dict[str, Any] = {
                "collection_id": f"climate-{asked['frequency']}",
                "filters": {"CLIMATE_IDENTIFIER": station},
                "fields": ["LOCAL_DATE", "STATION_NAME", *fields.values()],
                "sortby": "-LOCAL_DATE" if latest else "LOCAL_DATE",
                "limit": 1000,
            }
            if start or end:
                arguments["datetime_filter"] = (
                    f"{start or '1800-01-01'}/{end or '2100-12-31'}"
                )
            if "lang" in asked:
                arguments["lang"] = asked["lang"]
            # The server may send fewer than asked to fit its size budget, so
            # the next page starts where this one ended.
            offset = 0
            for page in itertools.count(1):
                call: dict[str, Any] = arguments | (
                    {"offset": offset} if offset else {}
                )
                self._requests.append((self._tool, call))
                raw = self._client.call_tool(self._tool, **call)
                raws.append(raw)
                records += [(station, item["properties"]) for item in raw["items"]]
                offset += len(raw["items"])
                matched = raw["number_matched"]
                if offset >= matched or (latest and offset >= latest):
                    break
                if not raw["items"] or page >= MAX_PAGES:
                    raise MapleStatsError(
                        f"{matched} records match, more than a query fetches. Narrow "
                        "the dates with between()."
                    )

        days = [str(r["LOCAL_DATE"])[:10] for _, r in records]
        columns: dict[str, list[Any]] = {
            "ref_date": [d if len(d) == 10 else f"{d}-01" for d in days],
            "station_id": [station for station, _ in records],
            "station": [r.get("STATION_NAME") for _, r in records],
        }
        schema: dict[str, Any] = dict.fromkeys(columns, pl.String)
        for column, name in fields.items():
            columns[column] = [r.get(name) for _, r in records]
            schema[column] = pl.String if column.endswith("_flag") else pl.Float64
        data = pl.DataFrame(columns, schema=schema, strict=False).with_columns(
            pl.col("ref_date").str.to_date()
        )
        order = {station: i for i, station in enumerate(asked["station"])}
        data = data.sort(
            pl.col("station_id").replace_strict(order, return_dtype=pl.Int64),
            "ref_date",
        )
        if empty := dict.fromkeys(str(r["note"]) for r in raws if r.get("note")):
            warnings.warn(" ".join(empty), stacklevel=4)
        return self._finish(self._apply(data, local), raws)


class _CountryQuery(Query):
    """Canada and other countries: one row per country and period."""

    def _keys(self, data: pl.DataFrame) -> list[str]:
        return ["country_code"]

    def _compared_with(self) -> list[str]:
        """The countries in compare= and in a condition on country_code."""
        wanted = _as_list(self._arguments.get("compare") or [])
        for step in self._steps:
            if isinstance(step, _Where) and step.roots == ["country_code"]:
                found = _equality(step.expr) if step.expr is not None else None
                if found and found[2]:
                    wanted += found[1]
                elif step.expr is None:
                    wanted += _asked_values(step) or []
        return [c for c in dict.fromkeys(wanted) if c != "CAN"]

    def _arguments_for(
        self, latest: int | None, start: str | None, end: str | None
    ) -> dict[str, Any]:
        raise NotImplementedError

    def _run(self) -> Result:
        local, latest, start, end = self._plan(lambda where: False)
        asked = self._arguments
        arguments = {"indicator": asked["indicator"]}
        if compare := self._compared_with():
            arguments["compare_with"] = compare
        arguments |= self._arguments_for(latest, start, end)
        if "lang" in asked:
            arguments["lang"] = asked["lang"]
        self._requests.append((self._tool, arguments))
        raw = self._client.call_tool(self._tool, **arguments)
        _refuse_trimmed(self._tool, raw)
        notes = " ".join(map(str, raw.get("notes") or []))
        # Past its row cap the server keeps the latest periods and says so.
        if _ROW_CAP.search(notes):
            raise MapleStatsError(f"{notes} Narrow it with between().")
        if notes:
            warnings.warn(notes, stacklevel=4)

        rows: list[dict[str, Any]] = []
        for country in raw["countries"]:
            for point in country["observations"]:
                period = point.get("period") or str(point.get("year"))
                row = {
                    "ref_date": _period_start(period),
                    "country_code": country.get("country_code")
                    or country.get("area_code"),
                    "country": country.get("country_name") or country.get("area_name"),
                    "value": point.get("value"),
                }
                if "indicator_name" in raw:
                    row["indicator"] = raw["indicator_name"]
                if "unit" in country:
                    row |= {"unit": country["unit"], "status": point.get("status")}
                rows.append(row)
        names = ["ref_date", "country_code", "country", "value"]
        if self._tool.startswith("oecd"):
            names += ["unit", "status"]
        else:
            names += ["indicator"]
        schema: dict[str, Any] = dict.fromkeys(names, pl.String)
        schema["value"] = pl.Float64
        data = pl.DataFrame(
            {name: [row.get(name) for row in rows] for name in names},
            schema=schema,
            strict=False,
        ).with_columns(pl.col("ref_date").str.to_date())
        return self._finish(self._apply(data, local), [raw])


class WorldBankQuery(_CountryQuery):
    """A World Development Indicators series, annual."""

    _tool = "worldbank_get_canada_series"

    def _arguments_for(
        self, latest: int | None, start: str | None, end: str | None
    ) -> dict[str, Any]:
        arguments: dict[str, Any] = {}
        if start:
            arguments["start_year"] = int(start[:4])
        if end:
            arguments["end_year"] = int(end[:4])
        if latest:
            arguments["most_recent"] = latest
        return arguments


class OecdQuery(_CountryQuery):
    """One named OECD indicator, Canada and others."""

    _tool = "oecd_compare_countries"

    def _arguments_for(
        self, latest: int | None, start: str | None, end: str | None
    ) -> dict[str, Any]:
        # Without a date or tail() the server would send its own recent window,
        # so the whole history is asked for.
        if latest:
            return {"last_n": latest}
        arguments = {"start_period": (start or "1950")[:4]}
        if end:
            arguments["end_period"] = end[:4]
        return arguments
