"""The jar's Java classes, against recorded responses and the Python client's row rule.

Needs a JDK 11 or newer on the path (or JAVA_HOME), not Stata:

    python -m unittest discover clients/stata/test
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).parent
CLIENT = HERE.parent
JAR = next(CLIENT.glob("maplestats_*.jar"))
sys.path[:0] = [str(HERE), str(CLIENT.parent / "python" / "src" / "maplestats")]

import replay_server
import tidy

BOC = "series_names(FXUSDCAD) recent(3)"
FIXTURES = [path.stem for path in sorted(replay_server.FIXTURES.glob("*.sse"))]


def java(program: str) -> str:
    home = os.environ.get("JAVA_HOME")
    return str(Path(home) / "bin" / program) if home else shutil.which(program) or program


def payload(name: str) -> object:
    result = replay_server.recorded(name)["result"]
    structured = result.get("structuredContent")
    wrapped = result.get("_meta", {}).get("fastmcp", {}).get("wrap_result")
    return structured["result"] if wrapped else structured


class ClientTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.classes = folder.name
        compile_driver = [java("javac"), "-encoding", "UTF-8", "-cp", str(JAR), "-d", folder.name]
        subprocess.run([*compile_driver, str(HERE / "Driver.java")], check=True)
        server = replay_server.start()
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)
        cls.base = f"http://127.0.0.1:{server.server_address[1]}"

    def test_one_version_everywhere(self) -> None:
        # A number missed in one file would break the command for everyone who updates.
        def read(name: str) -> str:
            return (CLIENT / name).read_text(encoding="utf-8")

        version = re.search(r"\*! maplestats ([0-9.]+)", read("maplestats.ado"))[1]
        java_source = read("java/io/danielstats/maplestats/Client.java")
        self.assertIn(f'VERSION = "{version}"', java_source)
        self.assertIn(f"*! maplestats {version}}}", read("maplestats.sthlp"))
        self.assertIn(f"*! maplestats {version}}}", read("maplestats_fr.sthlp"))
        self.assertEqual(JAR.name, f"maplestats_{version.replace('.', '_')}.jar")
        self.assertEqual(set(re.findall(r"jars\((.*?)\)", read("maplestats.ado"))), {JAR.name})
        files = re.findall(r"^f (.+)$", read("maplestats.pkg"), re.MULTILINE)
        self.assertEqual(
            files,
            [
                "maplestats.ado",
                "maplestats.sthlp",
                "maplestats_fr.sthlp",
                "maplestats.dlg",
                JAR.name,
            ],
        )

    def ask(self, *requests: dict) -> list[dict]:
        run = subprocess.run(
            [java("java"), "-cp", os.pathsep.join([str(JAR), self.classes]), "Driver"],
            input=json.dumps(requests).encode(),
            stdout=subprocess.PIPE,
            env=os.environ | {"MAPLESTATS_DIRECT": "off"},
            check=True,
            timeout=60,
        )
        return json.loads(run.stdout)

    def run_tool(self, path: str, options: str = BOC, times: int = 1, **more: object):
        replay_server.Handler.seen.clear()
        request = {"do": "run", "url": f"{self.base}/{path}", "text": options}
        answers = self.ask(*[request | {"tool": "boc_get_observations"} | more] * times)
        return answers, list(replay_server.Handler.seen)

    def test_a_series_label_cannot_break_out_of_its_do_file_line(self) -> None:
        answer = self.ask({"do": "series_label", "text": "a\"'\r\ndisplay 1"})[0]
        self.assertEqual(answer["value"], "a'' display 1")

    def test_deflate_knows_constant_dollars(self) -> None:
        both = "Spending in current and constant dollars"
        cases = [
            ("Dollars", "Canada;Sales", "Real sales, 2017 dollars", "real"),
            ("Dollars", "Canada;Current prices", "Tourism demand, constant prices", ""),
            ("Dollars", "Canada;Unadjusted - constant", "Investment", "real"),
            ("Dollars", "Aux prix de marché constants de 2017", both, "real"),
            ("Dollars", "Saint-Constant, Quebec;Income", both, "unit"),
            ("Index, 2012=100", "Import;Volume index", "", "real"),
            ("", "Monthly BCPI Total", "", "index"),
            ("Dollars, 1992", "", "", "real"),
            ("Dollars", "Canada;Retail sales Chained Fisher volume index (2017)", "", "real"),
            ("Dollars", "Ventes, l'indice de volume Fisher en chaîne (2017)", "", "real"),
            ("Dollars", "Canada;Total, all chain stores;Retail sales", "Volume", ""),
            ("Dollars", "Canada;Exports", "Exportations, aux prix de 1986", "real"),
            ("Dollars", "Canada;At current prices", "Exports, at 1986 prices", ""),
            ("Poids de cent livres", "", "", "other"),
            ("Gigajoules per thousand current dollars of production", "", "", "other"),
            ("Canadian dollars per euro", "", "", "other"),
            ("", "Canada;Sales", "Sales", "unit"),
        ]
        requests = [{"do": "basis", "unit": u, "text": m, "title": t} for u, m, t, _ in cases]
        answers = [answer["value"] for answer in self.ask(*requests)]
        self.assertEqual(answers, [case[3] for case in cases])

    def test_rows_match_the_python_client(self) -> None:
        names = [name for name in FIXTURES if name not in ("initialize", "tool_error")]
        answers = self.ask(*[{"do": "tidy", "payload": payload(name)} for name in names])
        for name, answer in zip(names, answers, strict=True):
            with self.subTest(name):
                resolved = tidy.resolve_shared_notes(payload(name))
                rows, left_out = tidy.rows_and_left_out(resolved)
                self.assertEqual(answer["value"]["rows"], rows)
                if left_out.get("failed") == "[list]":
                    left_out["failed"] = []
                self.assertEqual(answer["value"]["left_out"], left_out)
                self.assertEqual(answer["value"]["provenance"], tidy.provenance(resolved))
                self.assertEqual(answer["value"]["citations"], tidy.citations(resolved))

    def test_shared_row_rules(self) -> None:
        # The cases the R, Python and Julia clients and the server's workbook run.
        cases = json.loads((replay_server.FIXTURES / "row_rules.json").read_text(encoding="utf-8"))
        answers = self.ask(*[{"do": "tidy", "payload": c["payload"]} for c in cases.values()])
        for (name, case), answer in zip(cases.items(), answers, strict=True):
            with self.subTest(name):
                rows = answer["value"]["rows"]
                if "rows" in case:
                    self.assertEqual(rows, case["rows"])
                else:
                    columns = list(dict.fromkeys(key for row in rows for key in row))
                    self.assertEqual(columns, case["columns"])
                self.assertEqual(answer["value"]["left_out"], case["left_out"])

    def test_unusual_payloads_match_the_python_client(self) -> None:
        payloads = [
            {},
            [],
            {"a": 1, "b": {"c": [1, None, True]}, "provenance": {"source": "x"}},
            {"result": [{"x": 1, "provenance": {"source": "s", "url": "u", "queried_at": "t"}}]},
            {"items": [{"id": 1, "kids": [{"v": 1}]}]},
            {"items": [{"n": [[1, 2], {"é": "ü"}]}], "note": None, "more": {"z": [1]}},
            {"shared_notes": ["one"], "rows": [{"n": ["shared_notes[0]", "shared_notes[9]"]}]},
        ]
        answers = self.ask(*[{"do": "tidy", "payload": item} for item in payloads])
        for item, answer in zip(payloads, answers, strict=True):
            with self.subTest(item):
                resolved = tidy.resolve_shared_notes(item)
                rows, left_out = tidy.rows_and_left_out(resolved)
                self.assertEqual(answer["value"]["rows"], rows)
                self.assertEqual(answer["value"]["left_out"], left_out)
                self.assertEqual(answer["value"]["citations"], tidy.citations(resolved))

    def test_a_result_without_rows_quotes_its_limits(self) -> None:
        # A workbook of several sheets, read without sheet().
        limits = "no rows were read: pick one from `sheets` and pass it as `sheet`"
        sheets = {"sheets": [{"name": "2024"}, {"name": "2025"}], "rows": []}
        found = "no observations: a_tool found nothing for these options"
        for provenance, expected in [
            ({"limits": limits}, f"{found}. {limits.capitalize()}"),
            ({"limits": None}, found),
        ]:
            answer = self.ask({"do": "nothing", "payload": sheets | {"provenance": provenance}})[0]
            self.assertEqual((answer["rc"], answer["error"]), (2000, expected))

    def test_an_empty_search_found_nothing(self) -> None:
        # Its counts came in as one observation, over the data in memory.
        search = {"series": [], "total_count": 0}
        answer = self.ask({"do": "tidy", "payload": search})[0]["value"]
        self.assertTrue(answer["nothing"])

    def test_a_part_of_the_reports_is_said_to_be_one(self) -> None:
        reports = {"reports": [{"id": 1}, {"id": 2}], "returned_count": 2, "reports_matched": 5}
        stopped = {"complete": False, "provenance": {"coverage": "PARTIAL: stopped at 40 MB."}}
        part, whole = self.ask(
            {"do": "tidy", "payload": reports | stopped},
            {"do": "tidy", "payload": reports | {"reports_matched": 2, "complete": True}},
        )
        self.assertEqual(part["value"]["matched"], 5)
        self.assertEqual(
            part["value"]["unread"],
            "The result does not cover all that was asked for. PARTIAL: stopped at 40 MB.",
        )
        self.assertEqual((whole["value"]["matched"], whole["value"]["unread"]), (0, None))

        # The lines of a static table are counted as its rows.
        table = {"rows": [], "cells": [["a", "b"]], "returned_count": 1, "total_rows": 4}
        self.assertEqual(self.ask({"do": "tidy", "payload": table})[0]["value"]["matched"], 4)

    def test_the_rows_are_the_data(self) -> None:
        """The cases of the shared rule in docs/clients.md, "Tidy rows"."""
        failed = [{"vector_id": 8, "reason": "x"}, {"vector_id": 9, "reason": "y"}]
        full = {"id": 1, "observations": [{"t": 1, "v": 5}, {"t": 2, "v": 6}]}
        empty = {"id": 2, "observations": []}
        members = [{"dimension": "a"}, {"dimension": "b"}]
        table = {"columns": ["a", "b", "a"], "rows": [[1, 2, 3]], "series": [{"id": 1}, {"id": 2}]}
        one = [{"id": 1, "t": 1, "v": 5}, {"id": 1, "t": 2, "v": 6}]
        for payload_, expected in [
            ({"series": [{"id": 1}], "failed": failed}, [{"id": 1}]),
            ({"context": {"members": members}, "observations": [{"v": 1}]}, [{"v": 1}]),
            (table, [{"a": 1, "b": 2, "a_2": 3}]),
            (table | {"rows": []}, []),
            ({"series": [], "failed": failed}, []),
            ({"series": [full, empty]}, [*one, {"id": 2}]),
            ({"series": [empty, full]}, [{"id": 2}, *one]),
        ]:
            with self.subTest(payload_):
                answer = self.ask({"do": "tidy", "payload": payload_})[0]["value"]
                self.assertEqual(answer["rows"], expected)
        answer = self.ask({"do": "tidy", "payload": {"series": [{"id": 1}], "failed": failed}})
        self.assertEqual(answer[0]["value"]["left_out"], {"failed": failed})

    def test_names_match_the_python_client(self) -> None:
        names = ["context.citation", "values.FXUSDCAD", "refPer", "Année", "a.b", "a_b", "%"]
        self.assertEqual(
            self.ask({"do": "names", "names": names})[0]["value"], tidy.clean_names(names)
        )

    def test_json(self) -> None:
        text = '{"a":[1,-2.5,1e3,true,null,"\\u00e9\\n\\"\\\\\\/"],"b":{},"c":12345678901234567890}'
        bad = ["", "{", "[1,]", '{"a" 1}', "01", "nul", '"x', "1 2", '"\\u12"']
        good, *rejected = self.ask(*[{"do": "json", "text": item} for item in [text, *bad]])
        self.assertEqual(good["value"], json.loads(text))
        for item, answer in zip(bad, rejected, strict=True):
            with self.subTest(item):
                self.assertIn("Not valid JSON", answer["error"])

    def test_variables_are_valid_in_stata(self) -> None:
        long = "a_name_that_is_longer_than_32_characters"
        rows = [
            {f"{long}_1": 1, f"{long}_2": "x", "in": True, "2021": None, "str5": 2.5, "mix": 1},
            {f"{long}_1": None, "in": False, "mix": "b", "big": 9007199254740993},
            {"mix": 12345678.5},
        ]
        frame = self.ask({"do": "frame", "rows": rows})[0]["value"]
        expected = {
            "a_name_that_is_longer_than_32_ch": [1.0, None, None],
            "a_name_that_is_longer_than_32_2": ["x", None, None],
            "in_": [1.0, 0.0, None],
            "_2021": [None, None, None],
            "str5_": [2.5, None, None],
            "mix": ["1", "b", "12345678.5"],
            "big": [None, "9007199254740993", None],
        }
        self.assertEqual({name[:32]: v for name, v in frame.items()}, frame)
        self.assertEqual(list(frame.values()), list(expected.values()))
        self.assertEqual(list(frame)[2:], list(expected)[2:])

    def dates(self, name: str, *values: str | None) -> list:
        """The format a text variable gets and its values, in Stata's units."""
        payload = [{"v": 1, name: value} for value in values]
        answer = self.ask({"do": "shape", "payload": payload})[0]["value"]["columns"][name]
        return [answer[0], answer[2]]

    def test_periods_become_stata_dates(self) -> None:
        self.assertEqual(
            self.dates("ref_date", "1960-01-01", None, "1959-12-31"), ["%td", [0.0, None, -1.0]]
        )
        self.assertEqual(self.dates("period", "1960-02", "1959-12"), ["%tm", [1.0, -1.0]])
        self.assertEqual(self.dates("period", "2026-M09"), ["%tm", [800.0]])
        self.assertEqual(self.dates("period", "1960-Q2", "1959Q4"), ["%tq", [1.0, -1.0]])
        self.assertEqual(self.dates("period", "Q2 1960", "T4 1959"), ["%tq", [1.0, -1.0]])
        self.assertEqual(self.dates("period", "Feb 1960", "Dec 1959"), ["%tm", [1.0, -1.0]])
        self.assertEqual(self.dates("year", "2026"), ["%ty", [2026.0]])
        self.assertEqual(self.dates("month", "1960 October"), ["%tm", [9.0]])
        self.assertEqual(self.dates("month", "février 1960"), ["%tm", [1.0]])

        # Fiscal years, codes, impossible days and mixed periods stay text.
        for name, values in [
            ("period", ["2010-11", "2011-12"]),
            ("period", ["2001-06", "2006-11"]),
            ("code", ["2026"]),
            ("ref_date", ["2026-02-30"]),
            ("period", ["2026", "2026-Q1"]),
            ("month", ["2026 Total"]),
        ]:
            with self.subTest(values):
                self.assertEqual(self.dates(name, *values), [None, values])

    def test_a_frequency_sets_the_unit(self) -> None:
        rows = [
            {"ref_period": f"2026-{month}-01", "release": "2026-01-01"} for month in ("01", "04")
        ]
        for frequency, expected in [
            ("Quarterly", ["%tq", [264.0, 265.0]]),
            ("Mensuelle", ["%tm", [792.0, 795.0]]),
            ("Weekly", ["%td", [24107.0, 24197.0]]),
        ]:
            payload = [row | {"frequency": frequency} for row in rows]
            columns = self.ask({"do": "shape", "payload": payload})[0]["value"]["columns"]
            with self.subTest(frequency):
                self.assertEqual(columns["ref_period"][::2], expected)
                self.assertEqual(columns["release"][0], "%td")

    def test_a_quarter_written_as_a_month_is_a_quarter(self) -> None:
        # The file of a quarterly StatCan table says "2026-04" for the second quarter.
        rows = [{"ref_period": f"2026-{m}", "frequency": "Quarterly"} for m in ("01", "04")]
        columns = self.ask({"do": "shape", "payload": rows})[0]["value"]["columns"]
        self.assertEqual(columns["ref_period"][::2], ["%tq", [264.0, 265.0]])

    def test_each_period_keeps_its_length(self) -> None:
        # One month's CPI stood for a half-year or a year.
        for frequency, months, unit in [
            ("Semi-annual", ("01", "07"), ["%th", [132.0, 133.0]]),
            (None, ("01", "07"), ["%th", [132.0, 133.0]]),
            ("Occasional", ("01",), ["%ty", [2026.0]]),
        ]:
            rows = [
                {
                    "vector_id": 1,
                    "value": 1,
                    "ref_period": f"2026-{m}-01",
                    "context.frequency": frequency,
                }
                for m in months
            ]
            columns = self.ask({"do": "shape", "payload": rows})[0]["value"]["columns"]
            with self.subTest(frequency):
                self.assertEqual(columns["ref_period"][::2], unit)

    def test_dates_give_the_frequency_a_source_leaves_out(self) -> None:
        for months, frequency, unit in [
            (("01", "02", "04"), None, "%tm"),
            (("01", "04", "10"), None, "%tq"),
            (("01", "04", "10"), "monthly", "%tm"),
        ]:
            bank = {
                "series": {"A": {"label": "A", "frequency": frequency}},
                "observations": [{"date": f"2026-{m}-01", "values": {"A": 1}} for m in months],
            }
            columns = self.ask({"do": "shape", "payload": bank})[0]["value"]["columns"]
            with self.subTest(months=months, frequency=frequency):
                self.assertEqual(columns["date"][0], unit)

    def test_each_bank_series_keeps_its_own_frequency(self) -> None:
        # A yearly series beside a monthly one: deflate read 0, "as the date says".
        months = [f"2026-{month:02d}-01" for month in range(1, 13)]
        for yearly in ("annual", None):
            bank = {
                "series": {
                    "A": {"label": "A", "frequency": yearly},
                    "M": {"label": "M", "frequency": "monthly"},
                },
                "observations": [
                    {"date": day, "values": {"A": 1, "M": 1} if day.endswith("01-01") else {"M": 1}}
                    for day in ["2025-01-01", *months]
                ],
            }
            shaped = self.ask({"do": "shape", "payload": bank})[0]["value"]
            with self.subTest(yearly=yearly):
                self.assertEqual(shaped["columns"]["date"][0], "%tm")
                self.assertEqual(shaped["basis"]["A"].split("|")[0], "12")
                self.assertEqual(shaped["basis"]["M"].split("|")[0], "1")

    def test_wide_has_one_variable_per_series(self) -> None:
        shaped = self.ask({"do": "shape", "payload": payload("wds_two"), "wide": True})[0]["value"]
        self.assertEqual(list(shaped["columns"]), ["ref_period", "v2062810", "v2062811"])
        self.assertEqual(shaped["columns"]["v2062810"][1], "Labour force (Persons, thousands)")
        self.assertEqual((shaped["time"], shaped["panel"]), ("ref_period", ""))
        flagged = {
            "vector_id": 1,
            "ref_period": "2026-01-01",
            "value": 1,
            "status": "use with caution",
        }
        answer = self.ask(
            {"do": "shape", "payload": [flagged, flagged | {"vector_id": 2}], "wide": True}
        )
        self.assertEqual(answer[0]["value"]["flags"][0], "v1: use with caution (2026-01-01)")
        row = {"vector_id": 1, "ref_period": "2026-01-01", "value": 1}
        for bad, message in [([row, row], "more than one value"), ([{"a": 1}], "no series")]:
            answer = self.ask({"do": "shape", "payload": bad, "wide": True})[0]
            self.assertEqual(answer["rc"], 198)
            self.assertIn(message, answer["error"])

    def test_computed_values_replace_the_published_ones(self) -> None:
        def points(*values: float) -> dict:
            made = [
                {
                    "period": f"2026-Q{i}",
                    "ref_date": f"2026-0{3 * i - 2}-01",
                    "level": 9,
                    "value": v,
                }
                for i, v in enumerate(values, 1)
            ]
            about = {"transform": "diff", "frequency": "quarterly", "unit": "Persons, in thousands"}
            return about | {"formula": "x_t - x_{t-1}", "notes": ["one left out"], "points": made}

        published = [{"ref_period": f"2026-0{m}-01", "value": 100 + m} for m in range(1, 7)]
        context = {"unit": "Persons", "scale": "thousands", "frequency": "Monthly"}
        vector = {"vector_id": 5, "context": context, "observations": published}
        daily = [{"ref_date": "2026-01-02", "values": {"A": 1, "B": 2}}]
        named = {name: {"label": name, "unit": "Dollars"} for name in "AB"}
        one, several = self.ask(
            {"do": "shape", "payload": {"series": [vector | {"transformed": points(1.5, 2.5)}]}},
            {
                "do": "shape",
                "payload": {
                    "series": named,
                    "observations": daily,
                    "transformed": {"A": points(1), "B": points(3, 4)},
                },
            },
        )
        columns = one["value"]["columns"]
        self.assertEqual(columns["ref_period"][::2], ["%tq", [264.0, 265.0]])
        self.assertEqual(columns["value"][1:], ["Value (Persons, in thousands, diff)", [1.5, 2.5]])
        self.assertEqual(columns["level"][2], [9.0, 9.0])
        self.assertEqual(one["value"]["computed"], ["v5: x_t - x_{t-1}", "v5: one left out"])
        columns = several["value"]["columns"]
        self.assertEqual(columns["ref_date"][::2], ["%tq", [264.0, 265.0]])
        self.assertEqual(columns["b"][1:], ["B (Persons, in thousands, diff)", [3.0, 4.0]])
        self.assertEqual(columns["a"][2], [1.0, None])

        # A unit that names its scale twice loses one, and a level names no transform.
        level = {"transform": "level", "unit": "Persons in thousands, in thousands"}
        series = [vector | {"transformed": points(1, 2) | level}]
        value = self.ask({"do": "shape", "payload": {"series": series}})[0]["value"]
        self.assertEqual(value["columns"]["value"][1], "Value (Persons in thousands)")

    def test_main_variables_and_short_names(self) -> None:
        shaped = self.ask({"do": "shape", "payload": payload("wds_two")})[0]["value"]
        self.assertEqual(
            list(shaped["columns"]),
            [
                "vector_id",
                "ref_period",
                "value",
                "series_title",
                "geography",
                "unit",
                "scale",
                "frequency",
                "status",
                "symbol",
            ],
        )
        self.assertIn("context.citation", shaped["dropped"])
        self.assertEqual(shaped["panel"], "vector_id")
        clash = [{"unit": "a", "context": {"unit": "b"}}]
        names = self.ask({"do": "shape", "payload": clash})[0]["value"]["columns"]
        self.assertEqual(list(names), ["unit", "context_unit"])

    def test_a_table_is_read_by_the_names_of_its_members(self) -> None:
        def ask(*options: str) -> list[dict]:
            request = {"do": "table", "metadata": replay_server.TABLE}
            return self.ask(*[request | {"text": text} for text in options])

        self.assertEqual(ask("")[0]["value"], ["geography", "products", "statistics"])
        cases = {
            "products(food)": ["food=1.2.1"],
            "prod(3) geo(alb)": ["food_purchased_from_stores=2.3.1"],
            "geographie(Ontario) produits(All-items)": ["all_items=3.1.1"],
            'geography("Alberta" "Ontario") products(1)': ["alberta=2.1.1", "ontario=3.1.1"],
            "geography(_all) products(2)": ["canada=1.2.1", "alberta=2.2.1", "ontario=3.2.1"],
        }
        for (text, pairs), answer in zip(cases.items(), ask(*cases), strict=True):
            with self.subTest(text):
                self.assertEqual(answer.get("value"), pairs, answer)
        wrong = {
            "geography(Alberta)": "add the option products()",
            "products(purchased) products(1)": "given twice",
            "geography(Quebec)": "no such member",
            "products(fo)": "fits several members",
            "products(ood)": "no such member",
            "price(1)": "not a dimension of table 99-10-0001-01",
            "geography(_all) products(_all)": "more than 4 series",
            "products( )": "is empty",
        }
        for (text, message), answer in zip(wrong.items(), ask(*wrong), strict=True):
            with self.subTest(text):
                self.assertEqual(answer.get("rc"), 198, answer)
                self.assertIn(message, answer["error"])

        # "level" is a variable of transform(), so the option takes more of the name.
        study = json.loads(
            json.dumps(replay_server.TABLE).replace('"Statistics"', '"Level of study"')
        )
        options = self.ask({"do": "table", "metadata": study, "text": ""})[0]["value"]
        self.assertEqual(options, ["geography", "products", "level_of"])

    def test_a_citation_has_the_day_it_was_read_here(self) -> None:
        here = datetime.fromisoformat("2026-12-26T00:00:27+00:00").astimezone().date()
        for instant, day in [("2026-12-26T00:00:27Z", here), ("2026-12-26", "2026-12-26")]:
            read = payload("wds_two")
            read["provenance"]["queried_at"] = instant
            with self.subTest(instant):
                text = self.ask({"do": "cite", "payload": read})[0]["value"]
                self.assertIn(f"(read {day})", text)

    def test_flags_that_ask_for_care_come_first(self) -> None:
        words = ["data quality: very good", "use with caution", "data quality: bonne"]
        rows = [
            {"vector_id": i, "ref_period": "2026-01-01", "value": 1, "status": status}
            for i, status in enumerate(words)
        ]
        flags = self.ask({"do": "shape", "payload": rows, "wide": True})[0]["value"]["flags"]
        self.assertEqual([flag.split(": ", 1)[0] for flag in flags], ["v1", "v0", "v2"])

    def test_citations_for_a_paper(self) -> None:
        text, bib, other = self.ask(
            {"do": "cite", "payload": payload("wds_two")},
            {"do": "cite", "payload": payload("wds_two"), "bibtex": True},
            {"do": "cite", "payload": payload("boc"), "bibtex": True},
        )
        self.assertEqual(text["value"].count("\n"), 2)
        self.assertIn("pid=1410028701 (read 20", text["value"])
        self.assertIn("@misc{statcan_v2062810,\n  author = {{Statistics Canada}},", bib["value"])
        self.assertIn("  year = {2026},", bib["value"])
        self.assertIn("title = {{USD/CAD (FXUSDCAD)}}", other["value"])
        self.assertIn("author = {{Bank of Canada}}", other["value"])
        self.assertEqual(bib["value"].count("{"), bib["value"].count("}"))

    def test_a_cached_result_comes_back_the_same(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            call = {"do": "cache", "folder": folder + "/new"}
            value = [{"é": 1.5, "n": 12345678901234567890, "none": None, "big": 1e300}]
            missing, wrote, again, other, elsewhere = self.ask(
                call | {"text": "a(1) b(2)"},
                call | {"text": "a(1) b(2)", "payload": value},
                call | {"text": "b(2) a(1)"},
                call | {"text": "a(1) b(3)"},
                call | {"text": "a(1) b(2)", "server": "https://b"},
            )
            self.assertIsNone(elsewhere["value"])
            self.assertEqual([missing["value"], other["value"]], [None, None])
            self.assertEqual([wrote["value"], again["value"]], [value, value])
            [file] = Path(folder, "new").iterdir()
            file.write_text("{", encoding="utf-8")
            broken = self.ask(call | {"text": "a(1) b(2)"})[0]
            self.assertEqual(broken["rc"], 498)

    def test_messages_in_french(self) -> None:
        self.assertIn(
            "indiquée deux fois", self.ask({"do": "french", "text": "a(1) a(2)"})[0]["error"]
        )

    def test_options_become_typed_arguments(self) -> None:
        properties = {
            "words": {"type": "array", "items": {"type": "string"}},
            "ids": {"anyOf": [{"type": "array", "items": {"type": "integer"}}, {"type": "null"}]},
            "n": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
            "text": {"type": "string"},
            "flag": {"type": "boolean"},
            "either": {"anyOf": [{"type": "string"}, {"type": "array", "items": {}}]},
            "filters": {"$ref": "#/$defs/Filters"},
            "id": {"anyOf": [{"type": "integer"}, {"type": "string"}]},
        }
        schema = {"properties": properties, "$defs": {"Filters": {"type": "object"}}}
        cases = {
            'words(a "b c" `"d "e""\')': {"words": ["a", "b c", 'd "e"']},
            "ids(1 22)  n(3)": {"ids": [1, 22], "n": 3},
            "ids(v1, V22,3)": {"ids": [1, 22, 3]},
            'words(a, "b, c", d,e)': {"words": ["a", "b, c", "d,e"]},
            "ids([4, 5])": {"ids": [4, 5]},
            'text("a (b) c")': {"text": "a (b) c"},
            "text(12)": {"text": "12"},
            "text(a (b) c)": {"text": "a (b) c"},
            "flag": {"flag": True},
            "flag(false)": {"flag": False},
            "either(New Brunswick)": {"either": "New Brunswick"},
            'either("New Brunswick")': {"either": "New Brunswick"},
            'either("New Brunswick" "Alberta")': {"either": ["New Brunswick", "Alberta"]},
            'either(["a", "b"])': {"either": ["a", "b"]},
            'filters({"a": ")"})': {"filters": {"a": ")"}},
            "id(14100287)": {"id": 14100287},
            "id(014)": {"id": "014"},
            "": {},
        }
        asked = [{"do": "arguments", "text": text, "schema": schema} for text in cases]
        for text, answer in zip(cases, self.ask(*asked), strict=True):
            with self.subTest(text):
                self.assertEqual(answer.get("value"), cases[text], answer)

        wrong = {
            "nope(1)": "nope() is not an argument",
            "text": "text() needs a value",
            "n(1) n(2)": "n() given twice",
            "text(a": "parentheses do not match",
            "filters({a})": "Not valid JSON",
        }
        asked = [{"do": "arguments", "text": text, "schema": schema} for text in wrong]
        for text, answer in zip(wrong, self.ask(*asked), strict=True):
            with self.subTest(text):
                self.assertEqual(answer.get("rc"), 198)
                self.assertIn(wrong[text], answer["error"])
        needs = {"do": "arguments", "text": "", "schema": schema | {"required": ["n"]}}
        self.assertIn("n() required", self.ask(needs)[0]["error"])

    def test_arguments_become_options(self) -> None:
        arguments = {"ids": [1, 2], "names": ["a b", "c"], "text": "<x y>", "filters": {"a": 1}}
        written = self.ask({"do": "write", "arguments": arguments})[0]["value"]
        self.assertEqual(written, ', ids(1 2) names("a b" "c") text(<x y>) filters({"a": 1})')

    def test_one_session_and_one_schema_lookup(self) -> None:
        answers, seen = self.run_tool("mcp", times=2)
        self.assertEqual(answers[1]["value"], payload("boc"))
        self.assertEqual(
            [s["method"] for s in seen],
            ["initialize", "notifications/initialized"] + ["tools/call"] * 3,
        )
        self.assertEqual(
            [s["params"]["name"] for s in seen[2:]], ["search_tools"] + ["call_tool"] * 2
        )
        self.assertEqual(seen[3]["params"]["arguments"]["detail"], "full")
        headers = seen[3]["headers"]
        self.assertEqual(headers["mcp-session-id"], "session-1")
        self.assertEqual(headers["mcp-protocol-version"], "2025-06-18")
        self.assertEqual(headers["authorization"], "Bearer secret")
        self.assertTrue(headers["user-agent"].startswith("maplestats-stata/"))

    def test_long_results_come_as_rows(self) -> None:
        answers, _ = self.run_tool("mcp", "series_names(FXUSDCAD) recent(12)")
        self.assertEqual(len(answers[0]["value"]["observations"]), 12)

    def test_an_expired_session_is_opened_again(self) -> None:
        answers, seen = self.run_tool("expired")
        self.assertEqual(answers[0]["value"], payload("boc"))
        self.assertEqual([s["method"] for s in seen].count("initialize"), 2)

    def test_a_busy_server_is_asked_again(self) -> None:
        answers, seen = self.run_tool("busy")
        self.assertEqual(answers[0].get("value"), payload("boc"), answers[0])
        self.assertEqual([s["method"] for s in seen].count("initialize"), 2)

    def test_plain_http_offers_no_upgrade(self) -> None:
        # uvicorn with httptools drops the body of a request that offers one.
        _, seen = self.run_tool("mcp")
        self.assertFalse([s for s in seen if "upgrade" in s["headers"]])

    def test_a_proxy_with_a_password(self) -> None:
        port = self.base.rsplit(":", 1)[1]
        answers, _ = self.run_tool("mcp", url="http://maplestats.invalid/mcp", proxy=port)
        self.assertEqual(answers[0].get("value"), payload("boc"), answers[0])

    def test_a_proxy_without_a_password_keeps_the_token(self) -> None:
        about = {"proxy": self.base.rsplit(":", 1)[1], "proxy_user": ""}
        answers, seen = self.run_tool("mcp", url="http://open.invalid/mcp", **about)
        self.assertEqual(answers[0].get("value"), payload("boc"), answers[0])
        self.assertEqual({s["headers"].get("authorization") for s in seen}, {"Bearer secret"})
        refused = self.run_tool("mcp", url="http://closed.invalid/mcp", **about)[0][0]
        self.assertEqual(refused["rc"], 677)
        self.assertIn("The proxy asks for a user and a password", refused["error"])

    def test_errors_carry_a_return_code(self) -> None:
        cases = [
            ("mcp", "series_names(NOPE_XX) recent(3)", 498, "NOPE_XX"),
            ("limited", BOC, 677, "try again in 7 seconds"),
            ("broken", BOC, 677, "HTTP 500"),
            ("moved", BOC, 677, "another address, http://elsewhere.invalid/mcp"),
            ("signin", BOC, 677, "A web page came back"),
            ("wrong", BOC, 498, "See: maplestats describe boc_get_observations"),
        ]
        for path, options, rc, message in cases:
            with self.subTest(path):
                answer = self.run_tool(path, options)[0][0]
                self.assertEqual(answer["rc"], rc)
                self.assertIn(message, answer["error"])
        self.assertNotIn("{", self.run_tool("wrong")[0][0]["error"])
        comma = self.run_tool("mcp", tool="boc_get_observations recent(3)")[0][0]
        self.assertIn("type a comma", comma["error"])
        unknown = self.run_tool("mcp", tool="no_such_tool")[0][0]
        self.assertEqual(unknown["rc"], 198)
        nowhere = {"do": "run", "url": "http://127.0.0.1:9/mcp", "tool": "x"}
        self.assertEqual(self.ask(nowhere)[0]["rc"], 677)

    def test_break_stops_a_slow_call(self) -> None:
        self.assertEqual(self.run_tool("slow", stop=True)[0][0]["rc"], 1)


if __name__ == "__main__":
    unittest.main()
