"""Accent- and plural-insensitive tokens for search_tools (BM25).

fastmcp's BM25 tokenizer matches exact word forms, so a French plural
never met its singular keyword: on 2026-09-24 "loyers" and "hôpitaux"
returned no tools at all, and "tremblements de terre" missed
earthquakes_search. Folding accents and plural endings on both the
indexed docstrings and the query fixes this for every tool at once,
and helps English too ("rates" meets "rate", "hopital" meets "hôpital").

The index is this module's own, not fastmcp's: fastmcp has no tokenizer
hook, and replacing the private `_tokenize` its BM25 module calls (as this
module did until 2026-10) held fastmcp below 4.2. The scoring is the same
Okapi BM25 (k1 1.5, b 0.75) over the same text, so the ranking did not move.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from collections.abc import Iterable, Sequence
from typing import Any

from fastmcp.server.transforms.search import serialize_tools_for_output_json
from fastmcp.tools.base import Tool

from maplestats_mcp.shared.search_places import places_in

_WORD = re.compile(r"[^\W_]{2,}")

# French function words, without accents. Every Mots-clés line is full of
# them, so a query like "taux de chômage par province" was won by the tool
# with the most "de" and "par" (phac_infobase_query, 2026-10-03) rather than
# the one about unemployment. Question words and pronouns ("comment",
# "sont", "vous") are dropped for the same reason. Two-letter words that are
# also codes (ma, ne, se, sa: US states, countries) are kept.
# "how", "many" and "much" are the English "combien": left in, "How many nurses..."
# was won by the tools whose text says "how many" (2026-12-26). A longer English
# list ("the", "is", "what") was measured twice and lost.
# site/assets/site.js keeps the same list (tests/test_search.py checks it).
STOP_WORDS = frozenset(
    [
        "ainsi",
        "au",
        "autre",
        "autres",
        "aux",
        "avec",
        "avoir",
        "ce",
        "ces",
        "cette",
        "ceux",
        "chaque",
        "chez",
        "combien",
        "comment",
        "dans",
        "de",
        "des",
        "dont",
        "du",
        "elle",
        "elles",
        "en",
        "entre",
        "est",
        "et",
        "etre",
        "how",
        "ils",
        "je",
        "la",
        "le",
        "les",
        "leur",
        "leurs",
        "lors",
        "many",
        "mes",
        "mon",
        "much",
        "nos",
        "notre",
        "nous",
        "ou",
        "par",
        "pas",
        "pour",
        "pourquoi",
        "qu",
        "quand",
        "que",
        "quel",
        "quelle",
        "quelles",
        "quels",
        "qui",
        "quoi",
        "sans",
        "ses",
        "sont",
        "sur",
        "tous",
        "tout",
        "toute",
        "toutes",
        "tres",
        "un",
        "une",
        "vers",
        "vos",
        "votre",
        "vous",
    ]
)


def _fold(word: str) -> str:
    # hôpitaux -> hopital, journaux -> journal.
    if len(word) > 4 and word.endswith("aux"):
        return word[:-3] + "al"
    # "taux" and "prix" are the same in both numbers; only -eux/-oux drop the x.
    if len(word) > 4 and word.endswith(("eux", "oux")):
        return word[:-1]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def tokenize(text: str) -> list[str]:
    # NFKD leaves the ligatures whole, so "œufs" would never meet "oeufs".
    text = text.casefold().replace("œ", "oe").replace("æ", "ae")
    decomposed = unicodedata.normalize("NFKD", text)
    plain = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return [_fold(word) for word in _WORD.findall(plain) if word not in STOP_WORDS]


def searchable_text(tool: Tool) -> str:
    """What search_tools indexes for a tool: its name, description, and each
    parameter's name and description. The same text fastmcp's own search
    transform indexes, so scripts/build_site.py's index matches this one."""
    parts = [tool.name]
    if tool.description:
        parts.append(tool.description)
    for name, info in (tool.parameters or {}).get("properties", {}).items():
        parts.append(name)
        if isinstance(info, dict) and info.get("description"):
            parts.append(info["description"])
    return " ".join(parts)


class ScoredBM25Index:
    """Okapi BM25 over `tokenize`d documents, with the scores exposed so they can
    be boosted or fused (fastmcp's index returns only the ranked positions)."""

    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        # scripts/build_site.py ships k1 and b to the browser's twin of this index.
        self.k1 = k1
        self.b = b
        self._n = 0
        self._avg_dl = 0.0
        self._doc_lengths: list[int] = []
        self._df: dict[str, int] = {}
        self._tf: list[dict[str, int]] = []

    def build(self, documents: Sequence[str]) -> None:
        self._n = len(documents)
        self._doc_lengths = []
        self._df = {}
        self._tf = []
        for document in documents:
            tokens = tokenize(document)
            self._doc_lengths.append(len(tokens))
            tf: dict[str, int] = {}
            for token in tokens:
                tf[token] = tf.get(token, 0) + 1
            for token in tf:
                self._df[token] = self._df.get(token, 0) + 1
            self._tf.append(tf)
        self._avg_dl = sum(self._doc_lengths) / self._n if self._n else 0.0

    def scores(self, text: str) -> list[float]:
        scores = [0.0] * self._n
        for token in tokenize(text):
            df = self._df.get(token)
            if not df:
                continue
            idf = math.log((self._n - df + 0.5) / (df + 0.5) + 1.0)
            for i, tf_doc in enumerate(self._tf):
                tf = tf_doc.get(token, 0)
                if tf:
                    norm = 1 - self.b + self.b * self._doc_lengths[i] / self._avg_dl
                    scores[i] += idf * tf * (self.k1 + 1) / (tf + self.k1 * norm)
        return scores


# Exact identifiers. The tokenizer splits "14-10-0287-01" into "14", "10",
# "0287", "01", which match stray numbers in docstrings, and "14100287" or
# "v41690973" match nothing at all, so a query that is mostly an identifier
# was ranked by its other words only. An identifier says which tools can take
# it: the ones with the matching parameter. Those tools get a boost relative
# to the best score, so the query's other words still order them ("download"
# puts wds_get_full_table_download first among the table tools).
# A StatCan table number: 14-10-0287-01, 14-10-0287, 1410028701 or 14100287.
# The first digit is never 0 (an 8-digit DIN such as 02242903 starts with 0).
_TABLE_ID = re.compile(r"(?<![\w-])[1-9]\d-?\d{2}-?\d{4}(?:-?\d{2})?(?![\w-])")
# A StatCan vector (v41690973), which is also how old Bank of Canada series are named.
_VECTOR_ID = re.compile(r"(?<!\w)v\d{1,10}(?!\w)", re.IGNORECASE)
# A tool name or a family prefix: lower-case words joined by underscores.
_SNAKE = re.compile(r"(?<!\w)[a-z][a-z0-9]*(?:_[a-z0-9]+)*_?(?!\w)")
# product_id is also a bank-account or credit-card id (fcac_*): table numbers
# belong to the StatCan families only.
_STATCAN_PREFIXES = ("wds_", "sdmx_", "statcan_")
_VECTOR_PARAMS = frozenset({"vector_id", "vector_ids", "series_names"})
# boc_get_series takes a series name as `name`; its docstring shows V-numbers.
_VECTOR_EXAMPLE = re.compile(r"\bV\d{4,}\b")
EXACT_NAME_BOOST = 2.0  # the named tool first, whatever else the query says
IDENTIFIER_BOOST = 1.0  # the tools that take the identifier above the others


def _params(tool: Tool) -> frozenset[str]:
    return frozenset((tool.parameters or {}).get("properties", {}))


def identifier_kinds(tool: Tool) -> str:
    """Which identifiers a tool takes: "t" for a StatCan table number, "v" for a vector
    or series id. scripts/build_site.py ships this per tool so site.js boosts alike."""
    params = _params(tool)
    kinds = ""
    if "product_id" in params and tool.name.startswith(_STATCAN_PREFIXES):
        kinds += "t"
    if params & _VECTOR_PARAMS or _VECTOR_EXAMPLE.search(tool.description or ""):
        kinds += "v"
    return kinds


def boosts_for(query: str, entries: Iterable[tuple[str, str]]) -> dict[int, tuple[float, str]]:
    """Positions to boost for the identifiers in `query`, from (tool name, identifier_kinds).

    site.js's `boosts` is the JavaScript twin; tests/test_site.py keeps them equal.
    """
    boosts: dict[int, tuple[float, str]] = {}

    def add(i: int, weight: float, reason: str) -> None:
        if weight > boosts.get(i, (0.0, ""))[0]:
            boosts[i] = (weight, reason)

    lowered = query.casefold()
    words = {w for w in _SNAKE.findall(lowered) if "_" in w}
    has_table = _TABLE_ID.search(query) is not None
    has_vector = _VECTOR_ID.search(query) is not None
    if not (words or has_table or has_vector):
        return boosts
    for i, (name, kinds) in enumerate(entries):
        if name in words:
            add(i, EXACT_NAME_BOOST, "exact tool name")
        elif any(name.startswith(w if w.endswith("_") else w + "_") for w in words):
            add(i, IDENTIFIER_BOOST, "tool family prefix")
        if has_table and "t" in kinds:
            add(i, IDENTIFIER_BOOST, "takes a StatCan table number")
        if has_vector and "v" in kinds:
            add(i, IDENTIFIER_BOOST, "takes a vector or series id")
    return boosts


def identifier_boosts(query: str, tools: Sequence[Tool]) -> dict[int, tuple[float, str]]:
    """Tool positions to boost for the identifiers in `query`: weight and reason."""
    # A generator: identifier_kinds reads every description, two thirds of a search's time,
    # and boosts_for goes through the entries only when the query holds an identifier.
    return boosts_for(query, ((tool.name, identifier_kinds(tool)) for tool in tools))


def apply_boosts(scores: list[float], boosts: dict[int, tuple[float, str]]) -> list[float]:
    """Add each boost as a share of the best score, so it means the same for BM25 and fused
    scores; a query that is only an identifier scores nothing, and the share is of 1."""
    if not boosts:
        return scores
    best = max(scores, default=0.0)
    top = best if best > 0 else 1.0
    boosted = list(scores)
    for i, (weight, _) in boosts.items():
        boosted[i] += weight * top
    return boosted


def top_indices(scores: Sequence[float], k: int) -> list[int]:
    """The k best positive scores, best first; ties keep catalogue order, as fastmcp's sort does."""
    ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
    return [i for i in ranked[:k] if scores[i] > 0]


# search_tools used to return each tool exactly as list_tools lists it. On
# 2026-11-03 "unemployment rate by province" came back at 15.7 KB: about 7 KB
# was five output schemas, which a caller never needs to build a call (the
# result carries its own structured content), and about 3 KB was Keywords and
# Mots-clés lines, which exist for the BM25 index above, not for the caller.
# The index still reads the full docstring (`searchable_text`), so dropping
# them from the answer leaves the ranking as it was.
#
# 2026-11-04, for cost: each result is re-read on every later turn of an
# answer, and the title (the name in words) and the annotations of a
# read-only tool told the caller nothing it acts on, about 12% of a result.
# Annotations stay on a tool that is not plain read-only (reproduce_workbook
# writes a file), the one case where they say something.
RESULT_FIELDS = ("name", "description", "inputSchema", "annotations")

# A Keywords or Mots-clés label starts the ranking-only tail of a docstring.
# Most sit on their own line; a few run on from the last sentence.
_KEYWORDS = re.compile(r"\s*\b(?:Keywords|Mots-clés)\s*:")


def caller_description(description: str | None) -> str | None:
    """A tool's docstring without its Keywords and Mots-clés lines."""
    if not description:
        return description
    match = _KEYWORDS.search(description)
    return description[: match.start()].rstrip() if match else description


def serialize_tools_compact(tools: Sequence[Tool]) -> list[dict[str, Any]]:
    """Search results in list_tools format, less what only ranking or validation reads.

    Each result keeps the name, the input schema and the description up to its
    Keywords line, and the annotations only of a tool that is not plain read-only.
    The output schema is left out: the tool's own definition keeps it, so real
    results are still checked against it.
    """
    results = []
    for full in serialize_tools_for_output_json(tools):
        result = {key: full[key] for key in RESULT_FIELDS if key in full}
        if "description" in result:
            result["description"] = caller_description(result["description"])
        hints = {k: v for k, v in (result.pop("annotations", None) or {}).items() if k != "title"}
        if hints.get("readOnlyHint") is not True or hints.get("destructiveHint"):
            result["annotations"] = hints
        results.append(result)
    return results


# 2026-11-09, for cost: in the Maple Test about 59% of a question's cost was tool
# results written into the conversation, and search_tools (1.5 to 2 calls a
# question) answered about 5,700 characters for five tools, of which about 3,400
# were descriptions and 2,100 input schemas with long enums (the ArcGIS portals).
# The default answer is now one line of description and a one-line argument
# signature per tool. search_tools(detail="full") returns serialize_tools_compact's
# form, and a call_tool whose arguments fail validation returns that tool's full
# input schema (server.py), so a wrong guess costs one retry, not another search.
BRIEF_FIELDS = ("name", "description", "arguments", "annotations")

# A description longer than this is cut to its first sentence.
_BRIEF_DESCRIPTION_CHARS = 240
# An enum whose values take more than this is shortened to its first values and a count.
_ENUM_INLINE_CHARS = 140
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z(`\"'«])")
_JSON_TYPES = {
    "string": "str",
    "integer": "int",
    "number": "number",
    "boolean": "bool",
    "object": "object",
    "array": "list",
    "null": "null",
}


def brief_description(description: str | None) -> str:
    """A tool's first paragraph on one line, cut to its first sentence when long."""
    text = caller_description(description) or ""
    first = re.split(r"\n\s*\n", text.strip(), maxsplit=1)[0]
    first = " ".join(first.split())
    if len(first) > _BRIEF_DESCRIPTION_CHARS:
        first = _SENTENCE_END.split(first, maxsplit=1)[0]
    if len(first) > _BRIEF_DESCRIPTION_CHARS:
        first = first[: _BRIEF_DESCRIPTION_CHARS - 3].rstrip() + "..."
    return first


def _enum_text(values: list[Any]) -> str:
    shown = [json.dumps(v, ensure_ascii=False) for v in values]
    whole = "|".join(shown)
    if len(whole) <= _ENUM_INLINE_CHARS:
        return whole
    kept: list[str] = []
    for value in shown:
        if kept and len("|".join([*kept, value])) > _ENUM_INLINE_CHARS - 50:
            break
        kept.append(value)
    return "|".join(kept) + f"|... ({len(values)} values)"


def schema_type(schema: dict[str, Any]) -> str:
    """One parameter's JSON schema as a short type: str, int, "en"|"fr", str[], ..."""
    if "enum" in schema:
        return _enum_text(list(schema["enum"]))
    if "const" in schema:
        return json.dumps(schema["const"], ensure_ascii=False)
    for key in ("anyOf", "oneOf"):
        if key in schema:
            parts = [schema_type(s) for s in schema[key] if s.get("type") != "null"]
            return "|".join(dict.fromkeys(parts)) or "null"
    if "$ref" in schema:
        return "object"
    kind = schema.get("type")
    if isinstance(kind, list):
        return "|".join(_JSON_TYPES.get(k, str(k)) for k in kind if k != "null") or "null"
    if kind == "array":
        inner = schema_type(schema.get("items") or {})
        return f"({inner})[]" if "|" in inner else f"{inner}[]"
    # A bare "object" made the caller guess the keys of a filter condition and the
    # shape of a member map, and a wrong guess costs a whole extra turn.
    if kind == "object":
        if schema.get("properties"):
            return signature(schema)
        values = schema.get("additionalProperties")
        if isinstance(values, dict) and values:
            return f"{{str: {schema_type(values)}}}"
    if kind == "string" and schema.get("format") in ("date", "date-time"):
        return str(schema["format"])
    return _JSON_TYPES.get(str(kind), "any")


def signature(schema: dict[str, Any] | None) -> str:
    """A tool's input schema on one line: {name: type, optional?: type, ...}."""
    properties = (schema or {}).get("properties") or {}
    required = set((schema or {}).get("required") or [])
    parts = [
        f"{name}{'' if name in required else '?'}: {schema_type(spec)}"
        for name, spec in properties.items()
    ]
    return "{" + ", ".join(parts) + "}"


def serialize_tools_brief(tools: Sequence[Tool]) -> list[dict[str, Any]]:
    """Search results as name, one-line description and one-line argument signature.

    Annotations stay only on a tool that is not plain read-only, as in
    serialize_tools_compact, which is what search_tools(detail="full") returns.
    """
    results = []
    for full in serialize_tools_compact(tools):
        result: dict[str, Any] = {
            "name": full["name"],
            "description": brief_description(full.get("description")),
            "arguments": signature(full.get("inputSchema")),
        }
        if "annotations" in full:
            result["annotations"] = full["annotations"]
        results.append(result)
    return results


# Place preference. BM25 reads words, not places: "Interest rates in Canada" put the US
# Federal Reserve's tools above the Bank of Canada's, the USD/CAD rate put the Fed and
# the ECB first, and "Manitoba school divisions" put an Alberta tool first (discovery
# benchmark, 2026-11-19). A tool whose data covers one province or city, or another
# country, keeps its score when the query names that place and is scaled down when the
# query names other places (or, for another country's publisher, names no place of it).
# Scaling keeps the order within each group, so a query that names a tool still finds it.
# One city's tools (the city, then its province) and one province's tools. A city's
# tools stay up when the query names that city, or names its province and no city.
CITY_TOOLS: tuple[tuple[str, str, str], ...] = (
    ("calgary_", "Calgary", "Alberta"),
    ("eps_", "Edmonton", "Alberta"),
    ("ets_", "Edmonton", "Alberta"),
    ("epcor_", "Edmonton", "Alberta"),
    ("toronto_", "Toronto", "Ontario"),
    ("opendatasoft_vancouver_", "Vancouver", "British Columbia"),
)
PROVINCE_TOOLS: tuple[tuple[str, str], ...] = (
    ("ab_", "Alberta"),
    ("aer_", "Alberta"),
    ("on_fir_", "Ontario"),
    ("on_finance_", "Ontario"),
    ("oeb_", "Ontario"),
    ("mb_", "Manitoba"),
    ("sk_", "Saskatchewan"),
    ("bc_", "British Columbia"),
    ("bcer_", "British Columbia"),
    ("bcgw_", "British Columbia"),
    ("drivebc_", "British Columbia"),
    ("electricity_alberta_", "Alberta"),
    ("electricity_ontario_", "Ontario"),
    ("electricity_quebec_", "Quebec"),
    ("isq_", "Quebec"),
    ("nl_", "Newfoundland and Labrador"),
    ("nwt_", "Northwest Territories"),
    ("yukon_", "Yukon"),
)
# Another country's publisher, and the words that name it or its place: a query with
# one of them asks for that publisher (folded as tokenize folds them).
FOREIGN_TOOLS: tuple[tuple[str, frozenset[str]], ...] = (
    # English, then French as tokenize folds it ("européenne" is "europeenne").
    (
        "fed_",
        frozenset(
            {"fed", "federal", "reserve", "fomc", "us", "usa", "united", "state"}
            | {"etat", "unis", "americain", "americaine"}
        ),
    ),
    (
        "ecb_",
        frozenset(
            {"ecb", "bce", "euro", "eurozone", "europe", "european", "eu"}
            | {"europeen", "europeenne", "zone"}
        ),
    ),
    (
        "eurostat_",
        frozenset(
            {"eurostat", "euro", "europe", "european", "eu", "union"}
            | {"europeen", "europeenne", "ue"}
        ),
    ),
    (
        "ons_",
        frozenset(
            {"ons", "uk", "united", "kingdom", "britain", "england", "british"}
            | {"royaume", "uni", "britannique", "angleterre"}
        ),
    ),
    ("abs_", frozenset({"abs", "australia", "australian", "australie", "australien"})),
)
PLACE_MISMATCH_FACTOR = 0.5
# A query about Canada as a whole ("Production de pétrole au Canada") that names no
# province: one province's tools still answer part of it, so they are scaled less.
NATIONAL_WORDS = frozenset({"canada", "canadian", "canadien", "canadienne", "national"})
NATIONAL_FACTOR = 0.7
# A query that names no place at all is most often about Canada too: one province's
# or city's tools are scaled a little, enough to break a near tie ("GDP by industry
# monthly" had BC Stats 0.1% above wds_search_cubes, 2026-11-19), not to bury them.
NO_PLACE_FACTOR = 0.9


def tool_place(name: str) -> list[str]:
    """Where a tool's data is: ["c", city, province], ["p", province], ["f", *cues] or []."""
    for prefix, city, province in CITY_TOOLS:
        if name.startswith(prefix):
            return ["c", city, province]
    for prefix, province in PROVINCE_TOOLS:
        if name.startswith(prefix):
            return ["p", province]
    for prefix, cues in FOREIGN_TOOLS:
        if name.startswith(prefix):
            return ["f", *sorted(cues)]
    return []


# Words as well as codes: "Tell us...", and the French "il y a eu". As in the planner's
# FOREIGN_CODES they name a place only in capitals, unless the whole query is in lower case
# ("us interest rates"), where the case says nothing.
_CAPITAL_CUES = {"us": "US", "eu": "EU"}


def query_words(query: str) -> set[str]:
    """The query's tokens and its two- and three-letter words (US, EU, uk) for the cues."""
    typed = set(re.findall(r"\b[A-Za-z]{2,3}\b", query))
    words = set(tokenize(query)) | {w.lower() for w in typed}
    if query == query.lower():
        return words
    return words - {word for word, code in _CAPITAL_CUES.items() if code not in typed}


def place_factors(query: str, names: Sequence[str]) -> dict[int, float]:
    """Positions of tools to scale down for `query`, and the factor to scale them by."""
    # shared/search_places.py, not the planner: search must not import a module
    # before one of its tools is called (tests/test_tool_catalogue.py).
    cities, provinces = places_in(query)
    words = query_words(query)
    national = not provinces and bool(words & NATIONAL_WORDS)
    factors: dict[int, float] = {}
    for i, name in enumerate(names):
        place = tool_place(name)
        if not place:
            continue
        if place[0] == "f":
            if not words & set(place[1:]):
                factors[i] = PLACE_MISMATCH_FACTOR
            continue
        if place[0] == "c":
            named = place[1] in cities or (not cities and place[2] in provinces)
        else:
            named = place[1] in provinces
        if provinces and not named:
            factors[i] = PLACE_MISMATCH_FACTOR
        elif national:
            factors[i] = NATIONAL_FACTOR
        elif not provinces:
            factors[i] = NO_PLACE_FACTOR
    return factors


def apply_place_factors(scores: list[float], factors: dict[int, float]) -> list[float]:
    if not factors:
        return scores
    scaled = list(scores)
    for i, factor in factors.items():
        scaled[i] *= factor
    return scaled
