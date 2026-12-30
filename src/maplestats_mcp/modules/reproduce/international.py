"""Specs for the international tools whose recorded request a script cannot replay as is.

A recorded request gave the wrong data for these (found 2026-12-30): Eurostat's
JSON-stat answer was read as its metadata list, ONS's page as its monthly list
whatever the frequency, WHO's comparison as its first (Canada only) request, GLEIF's
record as its relationship links and the World Bank's profile as one nested row.
Where one script cannot fetch what the tool returned, the Spec says why and no
script is written.
"""

from __future__ import annotations

import math
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse

from maplestats_mcp.modules.eurostat import client as eurostat_client
from maplestats_mcp.modules.eurostat import constants as eurostat_constants
from maplestats_mcp.modules.gleif import constants as gleif_constants
from maplestats_mcp.modules.ons import constants as ons_constants
from maplestats_mcp.modules.reproduce.spec import Code, Filter, Spec
from maplestats_mcp.modules.who import client as who_client
from maplestats_mcp.modules.who import constants as who_constants
from maplestats_mcp.shared.errors import InvalidInput, UpstreamError

_EXACT = "exact: the same query, asked of the source in a form a script can read"
# Eurostat's SDMX 2.1 API answers the same data as its JSON-stat API, as CSV
# (checked live 2026-12-30 on une_rt_m: same values).
_SDMX_DATA = eurostat_constants.STRUCTURE_URL.replace("/dataflow/ESTAT/", "/data/")
_EUROSTAT_PERIODS = {"sinceTimePeriod", "untilTimePeriod", "lastTimePeriod"}
_ONS_MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")

# Every note has its French in french.py.
_CSV_NOTE = (
    "The same query as CSV from Eurostat's SDMX API: codes without labels, one row per "
    "observation, flags in OBS_FLAG."
)
_CUT_NOTE = (
    "The tool's rows were cut, so the script asks for the last periods of each series, which "
    "can reach further back for a series that stopped."
)
_SQL_NOTE = "The script fetches the rows the SQL query read; it does not repeat the query."
_WHO_REFUSED_NOTE = (
    "One WHO query cannot select exactly the rows this comparison used, so no script is "
    "written; call who_get_indicator for the countries and reproduce those calls."
)
_UNRANKED_NOTE = (
    "The script holds the places with a value for {year}; places the tool left unranked are "
    "not in it."
)
_PARENTS_NOTE = (
    "Parents come from one request per level (direct-parent and ultimate-parent, or the "
    "reporting exception), which one script cannot repeat; cite the tool's answer."
)
_NO_CHILDREN_NOTE = "The tool found no direct children, so there is nothing to fetch."
_PERSONS_NOTE = (
    "The tool left out records of natural persons, which a script would download, so no "
    "script is written."
)
_PROFILE_NOTE = (
    "The columns are the World Bank's field ids and values; the tool shows a longer label "
    "for some ids."
)


def _no_script(url: str, note: str) -> Spec:
    return Spec(kind="none", url=url, file_name="", method="none", notes=[note])


def _url(result: dict[str, Any]) -> str:
    return str((result.get("provenance") or {}).get("url") or "")


async def eurostat(args: dict[str, Any], result: dict[str, Any]) -> Spec:
    """eurostat_get_data, _compare and _query_dataset: the SDMX-CSV form of their query."""
    parsed = urlparse(_url(result))
    code = parsed.path.rstrip("/").rsplit("/", 1)[-1]
    lang = str(args.get("lang", "en"))
    structure, _ = await eurostat_client._structure(code, lang)
    asked: dict[str, list[str]] = {}
    periods: dict[str, str] = {}
    for name, value in parse_qsl(parsed.query):
        if name in _EUROSTAT_PERIODS:
            periods[name] = value
        elif name != "lang":
            asked.setdefault(name, []).append(value)
    key = []
    for dimension in structure["dimensions"]:
        codes = asked.get(dimension["id"].lower(), [])
        # JSON-stat drops a code the dataset lacks; SDMX refuses the whole key.
        known = {c for c, _ in dimension["codes"]}
        key.append("+".join(c for c in codes if c in known) if known else "+".join(codes))
    query = {"format": "SDMX-CSV"}
    notes = [_CSV_NOTE]
    if "lastTimePeriod" in periods:
        rows = result.get("rows") or []
        times = [r["time"] for r in rows] + [
            o["time"] for s in result.get("series") or [] for o in s["observations"]
        ]
        if times and len(rows) >= int(result.get("total_rows") or 0):
            query |= {"startPeriod": min(times), "endPeriod": max(times)}
        else:
            query["lastNObservations"] = periods["lastTimePeriod"]
            notes.append(_CUT_NOTE)
    if "sinceTimePeriod" in periods:
        query["startPeriod"] = periods["sinceTimePeriod"]
    if "untilTimePeriod" in periods:
        query["endPeriod"] = periods["untilTimePeriod"]
    if args.get("sql"):
        notes.append(_SQL_NOTE)
    return Spec(
        kind="csv",
        url=f"{_SDMX_DATA}{code}/{'.'.join(key)}?{urlencode(query)}",
        file_name=f"{code}.csv",
        method=_EXACT,
        title=f"Eurostat dataset {code}",
        notes=notes,
    )


async def ons(args: dict[str, Any], result: dict[str, Any]) -> Spec:
    """ons_get_series and ons_get_indicator: the page's list for the series' frequency."""
    frequency = str(result["frequency"])
    wanted = []
    for observation in result["observations"]:
        year, _, part = str(observation["period"]).partition("-")
        if frequency == "monthly":
            part = _ONS_MONTHS[int(part) - 1]
        wanted.append(f"{year} {part}".strip())
    return Spec(
        kind="json",
        url=_url(result),
        file_name=f"{str(result['series_id']).lower()}.json",
        method=_EXACT,
        title=f"ONS series {result['series_id']}",
        records_path=[ons_constants.FREQUENCIES[frequency]],
        filters=[Filter("in", ["date"], wanted)],
    )


async def who_compare(args: dict[str, Any], result: dict[str, Any]) -> Spec:
    """One WHO query for every ranked place in the reference year, checked against the tool."""
    lang = str(args.get("lang", "en"))
    code = str(result["indicator_code"])
    year = int(result["reference_year"])
    values = {
        v["place"]["code"]: v["value"]
        for v in [*result["ranked"], *result["reference_values"]]
        if v["value"] is not None and v["year"] == year
    }
    refused = _no_script(
        _url(result),
        _WHO_REFUSED_NOTE,
    )
    listed = ",".join(f"'{place}'" for place in values)
    base = f"SpatialDim in ({listed}) and TimeDim eq {year}"
    try:
        home, _, _ = await who_client._rows(code, f"SpatialDim eq '{who_constants.CANADA}'", lang)
        labels = await who_client._labels(home, lang)
        cell, _ = who_client._choose_cell(
            home, labels, args.get("sex"), args.get("breakdown"), lang
        )
        key = who_client._cell_key(cell)
        standin = who_client._standin_key(cell, args.get("sex"))
        rows, _, _ = await who_client._rows(code, base, lang)
        # Which value each Dim slot holds in the rows of the compared breakdown.
        slots: dict[int, set[str | None]] = {i: set() for i in who_client._SLOTS}
        for row in rows:
            if row.has_value and row.key in (key, standin):
                held = {index: value for index, _, value in row.slots}
                for index, seen in slots.items():
                    seen.add(held.get(index))
        if not all(slots.values()):
            return refused
        clauses = []
        for index, held_values in slots.items():
            tests = [
                f"Dim{index} eq null" if value is None else f"Dim{index} eq '{value}'"
                for value in sorted(held_values, key=str)
            ]
            clauses.append(tests[0] if len(tests) == 1 else f"({' or '.join(tests)})")
        expression = " and ".join([base, *clauses])
        selected, url, _ = await who_client._rows(code, expression, lang)
    except (InvalidInput, UpstreamError):
        return refused
    found = {row.place: row.value for row in selected}
    if len(selected) != len(values) or any(
        found.get(place) is None or not math.isclose(found[place] or 0.0, value)
        for place, value in values.items()
    ):
        return refused
    notes = []
    if result["not_ranked"]:
        notes.append(_UNRANKED_NOTE.format(year=year))
    return Spec(
        kind="json",
        url=url,
        file_name=f"{code}.json",
        method=_EXACT,
        title=f"WHO indicator {code}, {year}",
        records_path=["value"],
        sort_by="NumericValue",
        sort_descending=result["order"] == "desc",
        notes=notes,
    )


async def gleif_entity(args: dict[str, Any], result: dict[str, Any]) -> Spec:
    """One record, every field as a dotted column (the recorded replay kept only links)."""
    return Spec(
        kind="json",
        url=_url(result),
        file_name=f"{result['entity']['lei']}.json",
        method=_EXACT,
        title=f"GLEIF record {result['entity']['lei']}",
        headers={"Accept": "application/vnd.api+json"},
        single_object=True,
    )


async def gleif_ownership(args: dict[str, Any], result: dict[str, Any]) -> Spec:
    lei = result["entity"]["lei"]
    record = f"{gleif_constants.BASE_URL.rstrip('/')}/lei-records/{lei}"
    if result["direction"] == "parents":
        return _no_script(
            record,
            _PARENTS_NOTE,
        )
    limit = int(args.get("limit", 25))
    total = int(result.get("children_total") or 0)
    url = f"{record}/direct-children?{urlencode({'page[size]': limit, 'page[number]': 1})}"
    if not result["children"]:
        return _no_script(url, _NO_CHILDREN_NOTE)
    if len(result["children"]) < min(total, limit):
        return _no_script(
            url,
            _PERSONS_NOTE,
        )
    return Spec(
        kind="json",
        url=url,
        file_name=f"{lei}-children.json",
        method=_EXACT,
        title=f"GLEIF direct children of {lei}",
        headers={"Accept": "application/vnd.api+json"},
        records_path=["data"],
    )


async def worldbank_profile(args: dict[str, Any], result: dict[str, Any]) -> Spec:
    """The metadata list sits inside lists, which the generic loader cannot walk."""
    url = _url(result)
    walk = '[["source"]][[1]][["concept"]][[1]][["variable"]][[1]][["metatype"]]'
    return Spec(
        kind="json",
        url=url,
        file_name="worldbank-canada.json",
        method=_EXACT,
        title="World Bank country metadata for Canada",
        native={
            "r": Code(
                ["dplyr", "jsonlite", "purrr", "tibble"],
                (
                    f'download.file("{url}", "data/raw/worldbank-canada.json", mode = "wb")\n'
                    'payload <- fromJSON("data/raw/worldbank-canada.json", '
                    "simplifyVector = FALSE)\n"
                    f"data <- payload{walk} |>\n"
                    "  map(as_tibble) |>\n"
                    "  list_rbind()\n"
                ),
            ),
            "python": Code(
                [
                    "import json",
                    "import urllib.request",
                    "from pathlib import Path",
                    "import polars as pl",
                ],
                (
                    'raw_path = Path("data/raw/worldbank-canada.json")\n'
                    "raw_path.parent.mkdir(parents=True, exist_ok=True)\n"
                    f'urllib.request.urlretrieve("{url}", raw_path)\n'
                    'payload = json.loads(raw_path.read_text(encoding="utf-8"))\n'
                    'variable = payload["source"][0]["concept"][0]["variable"][0]\n'
                    'data = pl.DataFrame(variable["metatype"])\n'
                ),
            ),
        },
        languages=("r", "python"),
        notes=[_PROFILE_NOTE],
    )


BUILDERS = {
    "eurostat_get_data": eurostat,
    "eurostat_compare": eurostat,
    "eurostat_query_dataset": eurostat,
    "ons_get_series": ons,
    "ons_get_indicator": ons,
    "who_compare_countries": who_compare,
    "gleif_get_entity": gleif_entity,
    "gleif_get_ownership": gleif_ownership,
    "worldbank_get_canada_profile": worldbank_profile,
}
