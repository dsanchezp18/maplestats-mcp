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
        self.assertEqual(JAR.name, f"maplestats_{version.replace('.', '_')}.jar")
        self.assertEqual(set(re.findall(r"jars\((.*?)\)", read("maplestats.ado"))), {JAR.name})
        files = re.findall(r"^f (.+)$", read("maplestats.pkg"), re.MULTILINE)
        self.assertEqual(files, ["maplestats.ado", "maplestats.sthlp", JAR.name])

    def ask(self, *requests: dict) -> list[dict]:
        run = subprocess.run(
            [java("java"), "-cp", os.pathsep.join([str(JAR), self.classes]), "Driver"],
            input=json.dumps(requests).encode(),
            stdout=subprocess.PIPE,
            check=True,
            timeout=60,
        )
        return json.loads(run.stdout)

    def run_tool(self, path: str, options: str = BOC, times: int = 1, **more: object):
        replay_server.Handler.seen.clear()
        request = {"do": "run", "url": f"{self.base}/{path}", "text": options}
        answers = self.ask(*[request | {"tool": "boc_get_observations"} | more] * times)
        return answers, list(replay_server.Handler.seen)

    def test_rows_match_the_python_client(self) -> None:
        names = [name for name in FIXTURES if name not in ("initialize", "tool_error")]
        answers = self.ask(*[{"do": "tidy", "payload": payload(name)} for name in names])
        for name, answer in zip(names, answers, strict=True):
            with self.subTest(name):
                resolved = tidy.resolve_shared_notes(payload(name))
                rows, left_out = tidy.rows_and_left_out(resolved)
                self.assertEqual(answer["value"]["rows"], rows)
                self.assertEqual(answer["value"]["left_out"], left_out)
                self.assertEqual(answer["value"]["provenance"], tidy.provenance(resolved))
                self.assertEqual(answer["value"]["citations"], tidy.citations(resolved))

    def test_unusual_payloads_match_the_python_client(self) -> None:
        payloads = [
            {},
            [],
            {"a": 1, "b": {"c": [1, None, True]}, "provenance": {"source": "x"}},
            {"result": [{"x": 1, "provenance": {"source": "s", "url": "u", "queried_at": "t"}}]},
            {"items": [{"id": 1, "kids": [{"v": 1}]}, {"id": 2, "kids": None}, {"id": 3}]},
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

    def test_plain_http_offers_no_upgrade(self) -> None:
        # uvicorn with httptools drops the body of a request that offers one.
        _, seen = self.run_tool("mcp")
        self.assertFalse([s for s in seen if "upgrade" in s["headers"]])

    def test_a_proxy_with_a_password(self) -> None:
        port = self.base.rsplit(":", 1)[1]
        answers, _ = self.run_tool("mcp", url="http://maplestats.invalid/mcp", proxy=port)
        self.assertEqual(answers[0].get("value"), payload("boc"), answers[0])

    def test_errors_carry_a_return_code(self) -> None:
        cases = [
            ("mcp", "series_names(NOPE_XX) recent(3)", 498, "NOPE_XX"),
            ("limited", BOC, 677, "try again in 7 seconds"),
            ("broken", BOC, 677, "HTTP 500"),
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
