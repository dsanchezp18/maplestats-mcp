"""A stand-in for the GHO OData API that answers from rows cut from the real responses.

The fixtures (fixtures/gho.json) are live rows, field for field, read on 2026-11-29. This
class evaluates the OData query forms the client sends (`SpatialDim eq 'CAN'`,
`SpatialDim in (...)`, `TimeDim eq|ge|le N`, `DimK eq 'x'`, `DimK eq null`,
`Code in (...)`, `contains(tolower(Title),'w')`, `$orderby`, `$top`, `$skip`, `$count`) and
fails on any other, so a malformed filter fails a test instead of silently matching
everything. Its behaviours at the edges are the live API's: an unknown indicator is HTTP 404 with an empty body, an unknown
country or dimension is HTTP 200 with an empty list, and `$top` above 1000 is HTTP 400 with
WHO's OData error. `add_indicator` gives a test an indicator of its own, with rows built by
`make_row` in the live shape.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

FIXTURE: dict[str, Any] = json.loads(
    (Path(__file__).parent / "fixtures" / "gho.json").read_text(encoding="utf-8")
)
BASE = "https://ghoapi.azureedge.net/api/"


def _in_list(text: str) -> list[str]:
    return re.findall(r"'([^']*)'", text)


def _matches(row: dict[str, Any], clause: str) -> bool:
    clause = clause.strip()
    if m := re.fullmatch(r"SpatialDim eq '([^']+)'", clause):
        return str(row["SpatialDim"]).casefold() == m.group(1).casefold()
    if m := re.fullmatch(r"SpatialDim in \((.*)\)", clause):
        return str(row["SpatialDim"]).casefold() in {c.casefold() for c in _in_list(m.group(1))}
    if m := re.fullmatch(r"TimeDim (eq|ge|le) (\d+)", clause):
        year, at = int(m.group(2)), row["TimeDim"]
        return {"eq": at == year, "ge": at >= year, "le": at <= year}[m.group(1)]
    if m := re.fullmatch(r"(Dim[123]) eq '([^']+)'", clause):
        return row[m.group(1)] == m.group(2)
    if m := re.fullmatch(r"(Dim[123]) eq null", clause):
        return row[m.group(1)] is None
    if m := re.fullmatch(r"IndicatorCode eq '([^']+)'", clause):
        return str(row["IndicatorCode"]).casefold() == m.group(1).casefold()
    if m := re.fullmatch(r"Code in \((.*)\)", clause):
        return row["Code"] in _in_list(m.group(1))
    if m := re.fullmatch(r"contains\(tolower\(Title\),'([^']+)'\)", clause):
        # Accents count: 'turkiye' is not in 'türkiye' (checked live 2026-11-29).
        return m.group(1) in row["Title"].lower()
    raise AssertionError(f"filter clause the fake does not know: {clause!r}")


def _split(expression: str, word: str) -> list[str]:
    """`expression` cut at the top-level ` word ` (outside parentheses and quotes)."""
    parts, depth, quoted, start = [], 0, False, 0
    for at, char in enumerate(expression):
        if char == "'":
            quoted = not quoted
        elif not quoted and char == "(":
            depth += 1
        elif not quoted and char == ")":
            depth -= 1
        elif not quoted and depth == 0 and expression.startswith(f" {word} ", at):
            parts.append(expression[start:at])
            start = at + len(word) + 2
    return [*parts, expression[start:]]


def _evaluate(row: dict[str, Any], expression: str) -> bool:
    """`and`, `or` (`and` binds tighter) and parentheses over the clauses `_matches` knows."""
    expression = expression.strip()
    ors = _split(expression, "or")
    if len(ors) > 1:
        return any(_evaluate(row, part) for part in ors)
    ands = _split(expression, "and")
    if len(ands) > 1:
        return all(_evaluate(row, part) for part in ands)
    if expression.startswith("(") and expression.endswith(")"):
        # With no top-level `and`/`or` left, a leading "(" is closed by the last character.
        return _evaluate(row, expression[1:-1])
    return _matches(row, expression)


def _filtered(rows: list[dict[str, Any]], expression: str | None) -> list[dict[str, Any]]:
    if not expression:
        return rows
    return [row for row in rows if _evaluate(row, expression)]


def _page(
    request: httpx.Request,
    rows: list[dict[str, Any]],
    context: str,
    order: str | None,
) -> httpx.Response:
    params = request.url.params
    rows = _filtered(rows, params.get("$filter"))
    sort = params.get("$orderby", order)
    if sort:
        rows = sorted(rows, key=lambda row: row[sort])
    total = len(rows)
    top = params.get("$top")
    if top is not None and int(top) > 1000:
        return httpx.Response(400, json=FIXTURE["error_400"])
    skip = int(params.get("$skip", 0))
    rows = rows[skip : skip + int(top)] if top is not None else rows[skip:]
    body: dict[str, Any] = {"@odata.context": f"{BASE}$metadata#{context}"}
    if params.get("$count") == "true":
        body["@odata.count"] = total
    body["value"] = rows
    return httpx.Response(200, json=body)


class FakeGho:
    """Use as a pytest-httpx callback: `httpx_mock.add_callback(fake, is_reusable=True)`."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        # Path (lower case) -> a function that answers that path instead.
        self.overrides: dict[str, Callable[[httpx.Request], httpx.Response]] = {}
        self.indicators = FIXTURE["indicators"] + FIXTURE["indicator_extra_names"]
        self.rows: dict[str, list[dict[str, Any]]] = dict(FIXTURE["rows"])

    def add_indicator(self, code: str, name: str, rows: list[dict[str, Any]]) -> None:
        """An indicator of the test's own: listed by /Indicator and answering with `rows`."""
        self.indicators = [
            *self.indicators,
            {"IndicatorCode": code, "IndicatorName": name, "Language": "EN"},
        ]
        self.rows[code] = rows

    def paths(self) -> list[str]:
        return [request.url.path.removeprefix("/api/") for request in self.requests]

    def data_requests(self, code: str) -> list[httpx.Request]:
        return [r for r in self.requests if r.url.path.removeprefix("/api/") == code]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path.removeprefix("/api/")
        override = self.overrides.get(path.casefold())
        if override is not None:
            return override(request)
        if path == "Indicator":
            return _page(request, self.indicators, "Indicator", None)
        if path == "DIMENSION":
            return _page(request, FIXTURE["dimensions"], "DIMENSION", None)
        if path == "IndicatorDimension":
            rows = [row for rows in FIXTURE["indicator_dimensions"].values() for row in rows]
            return _page(request, rows, "IndicatorDimension", None)
        if m := re.fullmatch(r"DIMENSION/([A-Za-z0-9_]+)/DimensionValues", path):
            rows = FIXTURE["dimension_values"].get(m.group(1), [])
            return _page(request, rows, "Collection(Default.DIMENSION_VALUE)", None)
        by_code = {code.casefold(): rows for code, rows in self.rows.items()}
        known = {r["IndicatorCode"].casefold() for r in self.indicators}
        if path.casefold() in by_code:
            return _page(request, by_code[path.casefold()], path, "Id")
        if path.casefold() in known:
            return _page(request, [], path, "Id")
        return httpx.Response(404)


_ROW_IDS = iter(range(9_000_000, 10_000_000))


def make_row(
    code: str,
    place: str,
    year: int,
    value: float | None,
    *,
    sex: str | None = "SEX_BTSX",
    slot: int = 1,
    text: str | None = None,
    comment: str | None = None,
) -> dict[str, Any]:
    """One row in the live shape (every field of a GHO row), for an indicator of a test's own.

    `sex` is the SEX code in Dim`slot` (1 for nearly every live row, 2 for a few), or None for
    a row with no breakdown; `text` is a
    published text with no number (Value "Yes", NumericValue null); `comment` is WHO's
    Comments, where a projection is marked.
    """
    shown = text if text is not None else (None if value is None else f"{value}")
    row = {
        "Id": next(_ROW_IDS),
        "IndicatorCode": code,
        "SpatialDimType": "COUNTRY",
        "SpatialDim": place,
        "ParentLocationCode": "EUR",
        "TimeDimType": "YEAR",
        "ParentLocation": "Europe",
        "Dim1Type": None,
        "Dim1": None,
        "TimeDim": year,
        "Dim2Type": None,
        "Dim2": None,
        "Dim3Type": None,
        "Dim3": None,
        "DataSourceDimType": None,
        "DataSourceDim": None,
        "Value": shown,
        "NumericValue": value,
        "Low": None,
        "High": None,
        "Comments": comment,
        "Date": "2026-01-15T18:01:21.65+01:00",
        "TimeDimensionValue": str(year),
        "TimeDimensionBegin": f"{year}-01-01T00:00:00+01:00",
        "TimeDimensionEnd": f"{year}-12-31T00:00:00+01:00",
    }
    if sex:
        row[f"Dim{slot}Type"] = "SEX"
        row[f"Dim{slot}"] = sex
    return row
