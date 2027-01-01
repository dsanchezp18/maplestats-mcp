"""A local MapleStats server that answers from the recorded responses.

The recordings are the Python client's (clients/python/tests/fixtures). A search for a
tool's exact name answers with that tool's listing in the server's own catalogue, as the
hosted server does. Run this file to serve on the port given as its argument.
"""

import json
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar

REPO = Path(__file__).parents[3]
FIXTURES = REPO / "clients" / "python" / "tests" / "fixtures"
REQUESTS = json.loads((FIXTURES / "requests.json").read_text(encoding="utf-8"))
CATALOGUE = REPO / "src" / "maplestats_mcp" / "tool_catalogue.json"
TOOLS = {
    tool["name"]: tool
    for module in json.loads(CATALOGUE.read_text(encoding="utf-8"))["modules"].values()
    for tool in module["tools"]
}

# Results no recording has, by path: nothing found, more variables than maxvar allows, more
# series refused than returned, and none returned.
REFUSED = [{"vector_id": i, "reason": "unknown {vector}"} for i in (7, 8)]
RANGE = ("2026-07-01", "2026-09-30")
PROVENANCE = {"source": "x", "limits": "cut at 1 row, see `failed`", "caveats": ["use with care"]}
SHAPES = {
    "empty": {"result": []},
    "wide": {"result": [{f"v{i}": i for i in range(3000)}]},
    "partial": {"series": [{"v": 1}], "failed": REFUSED, "provenance": PROVENANCE},
    "refused": {"series": [], "failed": REFUSED, "provenance": PROVENANCE},
    # Text that Stata would run or expand, were it put in a macro as it is.
    "hostile": {"series": [{"v": 1}], "provenance": {"source": "x", "licence": "`=1+1' $S_DATE"}},
    "span": {
        "series": [
            {
                "vector_id": 1,
                "context": {
                    "series_title": "Births",
                    "unit": "Number",
                    "frequency": "Annual",
                    "notes": ["Each period has two ends: cite it as 2025/2026."],
                },
                "observations": [
                    {
                        "ref_period": "2025-01-01",
                        "ref_period_span": "2025-07-01/2026-07-01",
                        "value": 5,
                    }
                ],
            }
        ]
    },
    "suppressed": {
        "series": [
            {
                "vector_id": 1,
                "context": {"series_title": "Jobs", "unit": "Persons", "frequency": "Annual"},
                "observations": [
                    {
                        "ref_period": f"{year}-01-01",
                        "value": value,
                        "status": "normal",
                        "security_level_code": code,
                        "security_level": level,
                    }
                    for year, value, code, level in (
                        (2024, 5, 0, "public"),
                        (2025, None, 1, "suppressed to meet the Statistics Act"),
                    )
                ],
            }
        ]
    },
    "nodata": {"series": [{"vector_id": 1, "context": {"unit": "x"}, "observations": []}]},
    "described": {"records": [{"id": 1, "v": 2.5}], "fields": [{"name": "id"}, {"name": "v"}]},
    "sheet": {
        "sheets": [{"name": "a"}, {"name": "b"}, {"name": "c"}],
        "header": ["Year", None, "Total"],
        "rows": [["2024", "x", "5"], ["2025"]],
        "total_rows": 2,
    },
    "counted": {"items": [{"n": 1}, {"n": 2}], "number_matched": 43, "number_returned": 2},
    "uncounted": {"items": [{"n": 1}, {"n": 2}], "notes": ["a: poor"]},
    "latest": {
        "series": [{"series_id": "A", "dimensions": [{"id": "x"}, {"id": "y"}]}],
        "rows": [{"series_id": "A", "date": "2026-12-22", "value": 5.02}],
    },
    "awards": {
        "awards": [{"place": "P", "amount": 10, "partners": [{"place": "Q"}, {"place": "R"}]}]
    },
}


# A made-up table: vector 1abc is member a, b and c of its three dimensions.
DIMENSIONS = [
    ("Geography", "Géographie", [("Canada", None), ("Alberta", 1), ("Ontario", 1)]),
    (
        "Products and product groups",
        "Produits et groupes de produits",
        [("All-items", None), ("Food", None), ("Food purchased from stores", 2)],
    ),
    ("Statistics", "Statistiques", [("Estimate", None), ("Standard error", None)]),
]
TABLE = {
    "product_id": 99100001,
    "cube_title_en": "Made-up prices",
    "cube_title_fr": "Prix inventés",
    "cube_start_date": "2020-01-01",
    "cube_end_date": "2023-12-01",
    "dimensions": [
        {
            "dimension_position_id": i,
            "dimension_name_en": english,
            "dimension_name_fr": french,
            "member_count": len(members),
            "members": [
                {
                    "member_id": n,
                    "parent_member_id": parent,
                    "member_name_en": name,
                    "member_name_fr": f"{name} (fr)",
                    "terminated": False,
                }
                for n, (name, parent) in enumerate(members, 1)
            ],
        }
        for i, (english, french, members) in enumerate(DIMENSIONS, 1)
    ],
}
FOUND = {
    "statcan_indicators_get_indicators": {
        "indicators": [
            {
                "title": "Prices",
                "geo_name": "Canada",
                "reference_period": "December 2023",
                "value": "1.2",
                "source_table": "99100001",
            }
        ]
    },
    "wds_search_cubes": {"cubes": [TABLE | {"archived": False}]},
    "boc_search_series": {
        "series": [
            {"name": "OLD1", "label": "Old rate", "status": "discontinued"},
            {"name": "MADE1", "label": "Policy rate", "status": "active"},
        ]
    },
}
# deflate reads the Consumer Price Index, which here is the made-up table.
PRODUCTS = ("99-10-0001-01", "18-10-0004-01")
TRIMMED = "Trimmed to fit MapleStats' 200,000-byte response budget: kept the most recent 2 of 9"
PAGED = (
    "toronto_get_neighbourhood_profile",
    "dfo_landings_get_landings",
    "isq_get_table",
    "ckan_search_datasets",
)


def recorded(name: str) -> dict:
    text = (FIXTURES / f"{name}.sse").read_text(encoding="utf-8")
    return json.loads(next(line[5:] for line in text.split("\n") if line.startswith("data:")))


def made_up(tool: str, arguments: dict) -> dict:
    """Vectors 1xxx (monthly), 2xxx (quarterly) and 3xxx (annual) from 2020 to 2023, and the
    Bank's MADE series, daily in January to March 2020. The value is the period's date.
    With a frequency, the Bank's rows are the first and last day asked for. MADEM series are
    monthly, and only MADEMB says so. Vector 1331 starts in 2023, and 1x3x have a flag."""
    start = arguments.get("start_ref_period") or arguments.get("start_date") or ""
    end = arguments.get("end_ref_period") or arguments.get("end_date") or "9999"
    if tool == "boc_get_observations":
        days = [f"2020-{m:02d}-{d:02d}" for m in (1, 2, 3) for d in range(1, 29)]
        days = [start, end] if "frequency" in arguments else days
        names = arguments["series_names"]
        if names[0].startswith("MADEM"):
            days = [f"2020-{m:02d}-01" for m in range(1, 7)]
        observations = [
            {"ref_date": day, "values": dict.fromkeys(names, int(day.replace("-", "")))}
            for day in days
            if start <= day <= end
        ]
        monthly = {"MADEMB": "monthly"}
        about = {n: {"label": n, "unit": "", "frequency": monthly.get(n)} for n in names}
        answer = {"series": about, "observations": observations}

        # MADELONG is longer than one answer holds, and comes backwards with recent.
        if names == ["MADELONG"]:
            asked = observations[-arguments.get("recent", 9999) :]
            answer["observations"] = asked[-30:][:: -1 if "recent" in arguments else 1]
            if len(asked) > 30:
                cut = f"Returned the most recent 30 of {len(asked)} observation dates; pass x."
                answer["provenance"] = {"source": "boc", "limits": f"{cut} {TRIMMED}"}
        return {"structuredContent": answer}
    series = []
    for vector in arguments["vector_ids"]:
        step, frequency = {"1": (1, "Monthly"), "2": (3, "Quarterly"), "3": (12, "Annual")}[
            str(vector)[0]
        ]
        periods = [f"{y}-{m:02d}-01" for y in range(2020, 2024) for m in range(1, 13, step)]
        unit = "Dollars" if str(vector)[2] == "2" else "Percent"
        context = {"series_title": f"T{vector}", "unit": unit, "frequency": frequency}
        rows = [
            {"ref_period": day, "value": int(day.replace("-", ""))}
            for day in periods
            if start <= day <= end and (vector != 1331 or day >= "2023")
        ]
        if vector == 2771:
            context["frequency"] = "Occasional Daily"
        if str(vector)[2] == "3":
            rows = [row | {"status": "use with caution"} for row in rows]
        if not rows:
            note = "No observations in the requested window. This series has values from 2023."
            context["notes"] = [note]
        item = {"vector_id": vector, "context": context, "observations": rows}
        if "transform" in arguments:
            item["transformed"] = {
                "transform": arguments["transform"],
                "unit": "Percent",
                "frequency": "monthly",
                "formula": f"Computed by MapleStats: {arguments['transform']} = x_t - x_{{t-1}}",
                "points": [{"ref_date": r["ref_period"], "value": 1, "level": 2} for r in rows],
            }
        series.append(item)
    answer = {"series": series, "failed": []}

    # Vector 19xx is longer than one answer holds.
    for item in series if len(series) == 1 else []:
        if str(item["vector_id"])[1] == "9" and len(item["observations"]) > 20:
            item["observations"] = item["observations"][-20:]
            answer["provenance"] = {"source": "x", "limits": f"Newer data exist. {TRIMMED}"}

    # Three of the made-up table's series are more than one answer holds.
    if len(series) > 2 and str(series[0]["vector_id"])[1] in "123":
        for item in series:
            item["observations"] = item["observations"][-2:]
        answer["provenance"] = {"source": "x", "limits": TRIMMED}
    return {"structuredContent": answer}


def coordinates(arguments: dict) -> dict:
    """The made-up table's series; Ontario has no standard errors. One comes back bare."""
    series, failed = [], []
    for coordinate in arguments["coordinates"]:
        if coordinate == "2.3.2":
            reason = "WDS is unavailable and the substitute sources failed (x)."
            failed.append({"coordinate": coordinate, "reason": reason})
            continue
        if coordinate.startswith("3.") and coordinate.endswith(".2"):
            failed.append({"coordinate": coordinate, "reason": "no such series"})
            continue
        vector = int("1" + coordinate.replace(".", ""))
        padded = coordinate + ".0" * 7
        series.append({"product_id": 99100001, "coordinate": padded, "vector_id": vector})
    bare = len(arguments["coordinates"]) == 1 and series
    answer = series[0] | {"series": None} if bare else {"series": series}
    return {"structuredContent": answer | {"failed": failed}}


def paged(tool: str, arguments: dict) -> dict:
    """Made-up rows, at most 100 a call; Toronto's tool has pages, the fisheries' only a
    limit. Like the real ones, they say how many rows match."""
    if tool == "isq_get_table":
        rows = [{"n": n} for n in range(25)][arguments.get("offset", 0) :]
        rows = rows[: arguments.get("max_rows", 5)]
        limits = "showing rows 1 to 5 of 25; an FSA is a postal area. Lignes 1 à 5 sur 1 025."
        about = {"source": "x", "limits": limits}
        return {"structuredContent": {"rows": rows, "total_rows": 25, "provenance": about}}
    if tool == "ckan_search_datasets":
        rows = [{"n": n} for n in range(12)][arguments.get("start", 0) :]
        limits = "Returned the first 5 of 12 rows; raise limit (up to 20). Dates are in UTC."
        about = {"source": "x", "limits": limits}
        rows = rows[: arguments.get("rows", 5)]
        return {"structuredContent": {"datasets": rows, "total": 12, "provenance": about}}
    limit, start = arguments.get("limit", 3), arguments.get("offset", 0)

    # One place's pages lose their first rows past 40, and another's source goes down.
    if arguments.get("neighbourhood") == "cut":
        rows = [{"n": n, "date": n} for n in range(150)][start : start + limit]
        answer = {"total_matched": 150, "returned_count": min(len(rows), 40), "rows": rows[-40:]}
        limits = TRIMMED if len(rows) > 40 else None
        return {"structuredContent": answer | {"provenance": {"source": "x", "limits": limits}}}
    if arguments.get("neighbourhood") == "down" and limit > 3:
        text = "[upstream_unavailable] The source did not answer; try again in a few minutes."
        return {"isError": True, "content": [{"type": "text", "text": text}]}
    if limit > 100:
        text = "[invalid_input] limit must be at most 100"
        return {"isError": True, "content": [{"type": "text", "text": text}]}
    # A map layer's page says only that there are more rows.
    if arguments.get("neighbourhood") == "layer":
        rows = [{"n": n} for n in range(250)][start : start + limit]
        more = start + limit < 250
        limits = "rows capped at 1000 per request (more rows remain: ask for the next page)"
        answer = {"rows": rows, "exceeded_transfer_limit": more}
        return {"structuredContent": answer | {"provenance": {"source": "x", "limits": limits}}}
    if tool.startswith("toronto"):
        rows = [{"n": n} for n in range(250)][start : start + limit]
        return {
            "structuredContent": {"total_matched": 250, "returned_count": len(rows), "rows": rows}
        }
    rows = [{"n": n} for n in range(7)][:limit]
    limits = f"Rows capped at {limit}; 7 rows matched. Kilograms."
    provenance = {"source": "x", "limits": limits}
    return {"structuredContent": {"rows": rows, "rows_matched": 7, "provenance": provenance}}


def tool_result(params: dict) -> dict:
    """The result of a tools/call: a tool's listing, a recording or a tool error."""
    tool, arguments, full = params["name"], params["arguments"], True
    if tool == "call_tool":
        full = arguments.get("detail") == "full"
        tool, arguments = arguments["name"], arguments["arguments"]
    if tool == "search_tools" and arguments["query"] in TOOLS:
        found = TOOLS[arguments["query"]]
        listing = {
            "name": found["name"],
            "description": found["description"],
            "inputSchema": found["parameters"],
        }
        return {
            "_meta": {"fastmcp": {"wrap_result": True}},
            "structuredContent": {"result": [listing]},
        }
    if tool in PAGED:
        return paged(tool, arguments)
    if tool in FOUND:
        nothing = arguments["query"] == "nothing"
        return {"structuredContent": {} if nothing else FOUND[tool]}
    if tool == "wds_get_cube_metadata" and arguments["product_id"] in PRODUCTS:
        return {"structuredContent": TABLE}
    if tool == "wds_get_data_from_cube_coord":
        return coordinates(arguments)
    sent = {k: v for k, v in arguments.items() if (k, v) != ("lang", "en")}
    if re.match(r"\[(\d{4}\D|'MADE)", str(sent.get("vector_ids") or sent.get("series_names"))):
        return made_up(tool, sent)

    # The periods from() and to() stand for, answered with the latest three.
    if (sent.pop("start_ref_period", ""), sent.pop("end_ref_period", "")) == RANGE:
        tool, sent["latest_n"] = "wds_get_data_from_vectors", 3
    if (sent.get("start_date"), sent.get("end_date")) == RANGE:
        sent = {"series_names": sent["series_names"], "recent": 3}
    if sent.get("language") == "stata":
        sent["language"] = "python"
    for name, request in REQUESTS.items():
        if request == {"tool": tool, "arguments": sent}:
            brief = f"{name}_brief"
            twin = not full and (FIXTURES / f"{brief}.sse").exists()
            return recorded(brief if twin else name)["result"]
    if tool == "search_tools":
        return {"_meta": {"fastmcp": {"wrap_result": True}}, "structuredContent": {"result": []}}
    text = f"No recording for {tool} {json.dumps(arguments)}"
    return {"isError": True, "content": [{"type": "text", "text": text}]}


class Handler(BaseHTTPRequestHandler):
    """The path picks a fault: /limited, /broken, /expired, /slow, /wrong, or a SHAPES result.

    /mcp has none. A whole address as the path means the client uses this as its proxy."""

    protocol_version = "HTTP/1.1"
    seen: ClassVar[list[dict]] = []

    def log_message(self, *args: object) -> None:
        pass

    def reply(self, status: int, body: str = "", **headers: str) -> None:
        data = body.encode()
        self.send_response(status)
        self.send_header("content-length", str(len(data)))
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:
        message = json.loads(self.rfile.read(int(self.headers["content-length"])))
        fault = self.path.strip("/")
        closed = fault.startswith("http:") and "open.invalid" not in fault
        if closed and "proxy-authorization" not in self.headers:
            return self.reply(407, proxy_authenticate='Basic realm="proxy"')
        self.seen.append(
            {"path": fault, "headers": {k.lower(): v for k, v in self.headers.items()}} | message
        )
        if fault == "limited":
            return self.reply(429, retry_after="7")
        if fault == "busy" and sum(s["path"] == fault for s in self.seen) == 1:
            return self.reply(503, '{"error": "Server is busy; please try again."}')
        if fault == "moved":
            return self.reply(307, location="http://elsewhere.invalid/mcp")
        if fault == "signin":
            return self.reply(200, "<html>Sign in</html>", content_type="text/html")
        if fault == "broken":
            return self.reply(500, "it broke")
        if message["method"] == "initialize":
            opened = sum(s["path"] == fault and s["method"] == "initialize" for s in self.seen)
            answer = recorded("initialize") | {"id": message["id"]}
            return self.reply(
                200,
                f"event: message\r\ndata: {json.dumps(answer)}\r\n\r\n",
                content_type="text/event-stream",
                mcp_session_id=f"session-{opened}",
            )
        if message["method"] == "notifications/initialized":
            return self.reply(202)
        if fault == "expired" and self.headers["mcp-session-id"] == "session-1":
            return self.reply(404, "Session not found")
        if fault == "slow":
            time.sleep(3)
        result = tool_result(message["params"])
        if fault in SHAPES and message["params"]["name"] == "call_tool":
            result = {"structuredContent": SHAPES[fault]}
        if fault == "wrong" and message["params"]["name"] == "call_tool":
            text = 'Input is wrong. Full input schema of boc_get_observations: {"type":"object"}'
            result = {"isError": True, "content": [{"type": "text", "text": text}]}
        answer = {"jsonrpc": "2.0", "id": message["id"], "result": result}
        text = json.dumps(answer, ensure_ascii=False)
        body = f"event: message\ndata: {re.sub(chr(10), ' ', text)}\n\n"
        return self.reply(200, body, content_type="text/event-stream")


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request: object, client_address: object) -> None:
        """Quiet: a client that exits resets the connection it kept open."""


def start(port: int = 0) -> Server:
    server = Server(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


if __name__ == "__main__":
    start(int(sys.argv[1]))
    threading.Event().wait()
