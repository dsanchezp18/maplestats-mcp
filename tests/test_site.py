"""The website generator (scripts/build_site.py) must stay in step with the server.

Its hand-kept tables (SOURCES, FAMILIES, PORTAL_PLACES) must cover every
module, sub-API and portal, and the search it ships to the browser must
rank tools exactly as search_tools does, because the site says it does.
The French pages must read as French: English only where it is marked.
"""

from __future__ import annotations

import asyncio
import base64
import html
import importlib.util
import json
import re
import shutil
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]
MODULES = ROOT / "src" / "maplestats_mcp" / "modules"


def _load_builder():
    spec = importlib.util.spec_from_file_location("build_site", ROOT / "scripts" / "build_site.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    # dataclasses resolve their module through sys.modules while executing.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


site = _load_builder()


@pytest.fixture(scope="module")
def modules() -> list[Any]:
    """The registry as the site sees it, read once: each read imports every tools.py again."""
    return asyncio.run(site.collect_modules())


@pytest.fixture(scope="module")
def site_build(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, int]]:
    """One full build shared by every test that reads its output, and its stats."""
    out = tmp_path_factory.mktemp("built") / "site"
    stats = asyncio.run(site.build(out))
    return out, stats


@pytest.fixture(scope="module")
def built_site(site_build: tuple[Path, dict[str, int]]) -> Path:
    return site_build[0]


# English and French queries, including accents, plurals and ties.
QUERIES = [
    "rental vacancy rates",
    "Bank of Canada policy rate",
    "consumer price index",
    "federal contract awards",
    "PUMF bootstrap weights",
    "tide times Halifax",
    "census profile income",
    "wildfire burned area",
    "taux de chômage",
    "14-10-0287 download",
    "v41690973",
    "36100434",
    "wds_get_series_as_of",
    "boc_ series",
    "taux directeur de la Banque du Canada",
    "taux d'inoccupation des logements locatifs",
    "loyers",
    "hopital",
    "mises en chantier",
    "superficie brûlée feux de forêt",
    "ronde d'invitations entrée express",
    "How many nurses are there in Manitoba?",
    "Average price of a house in Kamloops",
    # "us" and "eu" are places only in capitals, or in a query all in lower case.
    "Tell us the population of Moncton",
    "Combien de mariages y a-t-il eu au Canada ?",
    "US interest rates",
    "us interest rates",
    "EU inflation",
]


@pytest.mark.parametrize("script", ["charts.js", "site.js"])
def test_site_scripts_parse(script: str):
    """A syntax error silently stops every chart from playing, so check each script parses."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    path = ROOT / "site" / "assets" / script
    result = subprocess.run(
        [node, "--check", str(path)], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr


def test_rename_retries_while_windows_refuses(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """The output swap survives a folder that is briefly locked, and gives up when it stays so."""
    source, target = tmp_path / "stage", tmp_path / "site"
    source.mkdir()
    real_rename = Path.rename
    refusals = {"left": 2}

    def flaky(self: Path, destination: Path) -> Path:
        if refusals["left"]:
            refusals["left"] -= 1
            raise PermissionError("locked")
        return real_rename(self, destination)

    monkeypatch.setattr(Path, "rename", flaky)
    site._rename(source, target, tries=5, wait=0)
    assert target.exists() and not source.exists()

    refusals["left"] = 99
    other = tmp_path / "other"
    other.mkdir()
    with pytest.raises(PermissionError):
        site._rename(other, tmp_path / "gone", tries=3, wait=0)


def test_every_module_has_site_metadata():
    modules = {p.name for p in MODULES.iterdir() if p.is_dir() and not p.name.startswith("_")}
    missing = sorted(modules - set(site.SOURCES))
    stale = sorted(set(site.SOURCES) - modules)
    assert not missing, f"Add these modules to SOURCES in scripts/build_site.py: {missing}"
    assert not stale, f"SOURCES lists modules that no longer exist: {stale}"


def test_every_portal_has_a_place():
    families = {
        "ckan": site.CKAN_PORTALS,
        "arcgis_hub": site.ARCGIS_PORTALS,
        "socrata": site.SOCRATA_PORTALS,
    }
    for family, portals in families.items():
        assert set(portals) == set(site.PORTAL_PLACES[family]), (
            f"PORTAL_PLACES[{family!r}] in scripts/build_site.py is out of sync with its PORTALS"
        )
    places = {place for table in site.PORTAL_PLACES.values() for place, _ in table.values()}
    assert places - {""} <= set(site.PLACES)
    for source in site.SOURCES.values():
        assert set(source.places) <= set(site.PLACES)


def test_connect_page_lists_every_setting():
    # The hosting table on connect.html is written by hand; six settings went
    # missing from it between 0.3.0 and 0.4.0 while README listed them.
    config_source = (ROOT / "src" / "maplestats_mcp" / "config.py").read_text(encoding="utf-8")
    settings = set(re.findall(r'"(MAPLE_[A-Z_]+)"', config_source))
    connect = (ROOT / "site" / "connect.html").read_text(encoding="utf-8")
    missing = sorted(name for name in settings if f"<code>{name}</code>" not in connect)
    assert not missing, f"Add these settings to the table in site/connect.html: {missing}"


def test_family_titles_match_folders():
    for key in site.FAMILIES:
        module, _, family = key.partition("/")
        assert (MODULES / module / family / "tools.py").exists(), f"stale FAMILIES entry {key!r}"


def test_site_search_ranks_like_search_tools(modules: list[Any]):
    index = site.build_index(modules)

    async def server_ranks() -> list[list[str]]:
        return [await site.server_search(query) for query in QUERIES]

    for query, expected in zip(QUERIES, asyncio.run(server_ranks()), strict=True):
        ranked = site.rank(index, query)[: index["top"]]
        assert [index["tools"][i][0] for i in ranked] == expected, query


def test_site_builds(site_build: tuple[Path, dict[str, int]]):
    out, stats = site_build
    templates = sorted(p.name for p in (ROOT / "site").glob("*.html"))
    assert stats["pages"] == 2 * len(templates)
    for name in templates:
        assert (out / name).is_file()
        assert (out / "fr" / name).is_file()
    for asset in ("site.css", "site.js", "search-index.json", "modules.json"):
        assert (out / "assets" / asset).is_file()
    assert (out / "llms.txt").is_file()


@pytest.mark.parametrize(
    ("path", "help_file"),
    [("stata.html", "maplestats.sthlp"), ("fr/stata.html", "maplestats_fr.sthlp")],
)
def test_the_stata_page_shows_the_commands_own_help(
    built_site: Path, path: str, help_file: str
) -> None:
    """Every subcommand and option of the help file is on the page, with no SMCL left."""
    page = (built_site / path).read_text(encoding="utf-8")
    text = html.unescape(re.sub(r"<[^>]+>", "", page))
    source = (site.ROOT / "clients" / "stata" / help_file).read_text(encoding="utf-8")
    names = set(re.findall(r"\{cmd:(maplestats \w+)\}", source))
    names |= set(re.findall(r"\{synopt:\{(?:opt|cmd:?) ?:?([\w()]+)", source))
    assert len(names) > 30
    assert [name for name in names if name not in text] == []
    assert not re.search(r"\{(cmd|it|opt|p_end|pstd|synopt|help)\b", page)


def test_the_stata_page_shows_names_that_can_be_typed(built_site: Path) -> None:
    """The colon in {opt freq:uency()} only marks an abbreviation: until 2026-12-25 the
    page showed it, and dropped the [if] [in] of deflate."""
    text = html.unescape(
        re.sub(r"<[^>]+>", "", (built_site / "stata.html").read_text(encoding="utf-8"))
    )
    assert "frequency(name)" in text and "generate(newvarlist)" in text
    assert "maplestats deflate varlist [if] [in]," in text


@pytest.mark.parametrize(
    ("path", "low", "prices"),
    [
        ("payroll.html", "signed a severance", "Ontario CPI, all-items"),
        ("fr/payroll.html", "indemnité de départ, dont le salaire", "IPC, Ontario, ensemble"),
    ],
)
def test_payroll_names_what_moves_the_other_provinces_figures(
    built_site: Path, path: str, low: str, prices: str
) -> None:
    """Alberta lists severances at a base salary of $0, and real dollars have a source."""
    page = (built_site / path).read_text(encoding="utf-8")
    sentence = re.search(r"data-prov-low hidden>([^<]+)", page)
    assert sentence and low in sentence[1] and re.search(r"\d", sentence[1])
    assert prices in page


def test_the_http_command_shows_the_token_it_makes(built_site: Path) -> None:
    """The token was made inside the server's own command: nobody could sign in."""
    page = (built_site / "connect.html").read_text(encoding="utf-8")
    text = html.unescape(re.sub(r"<[^>]+>", "", page))
    assert text.count('export MAPLE_AUTH_TOKEN="$(openssl rand -hex 32)"') == 2
    assert text.count('echo "$MAPLE_AUTH_TOKEN"') == 2


def test_statcan_page_counts_come_from_the_registry(modules: list[Any], built_site: Path):
    """statcan.html builds in both languages and shows the registry's StatCan counts.

    Every family is listed once, every tool link names a real tool, and every
    trimmed JSON box is still JSON once its // comment lines are dropped.
    """
    statcan = next(m for m in modules if m.key == "statcan")
    families = {t.family for t in statcan.tools}
    tool_names = {t.name for m in modules for t in m.tools}
    count_tables = next(
        call["response"]["total_count"]
        for call in site.load_case("counts")["calls"]
        if call["name"] == "wds_search_cubes"
    )
    pages = {
        "en": built_site / "statcan.html",
        "fr": built_site / "fr" / "statcan.html",
    }
    for lang, page in pages.items():
        text = page.read_text(encoding="utf-8")
        assert f'<p class="fig">{len(statcan.tools)}</p>' in text
        assert f"{'in' if lang == 'en' else 'en'} {len(families)} famil" in text
        assert f'<p class="fig">{site.number(count_tables, lang)}</p>' in text
        index = text[text.index('<div class="post-families') :]
        index = index[: index.index("</section>")]
        assert index.count('<div class="post-family">') == len(site.STATCAN_GROUPS)
        assert index.count("<li>") == len(families)
        linked = set(re.findall(r'tools\.html#t-([a-z0-9_]+)"', text))
        assert linked and linked <= tool_names
        boxes = re.findall(r"<pre tabindex=\"0\"><code>(.*?)</code></pre>", text, re.DOTALL)
        assert len(boxes) >= 6
        for box in boxes:
            plain = html.unescape(re.sub(r"<[^>]+>", "", box))
            json.loads(
                "\n".join(ln for ln in plain.split("\n") if not ln.lstrip().startswith("//"))
            )


def test_toronto_page_is_cut_from_its_recording(built_site: Path):
    """toronto.html builds in both languages from site/_data/cases/toronto.json:
    the dataset count and every ward are there, every tool link names a real
    tool, and every trimmed JSON box is still JSON without its // lines."""
    case = site.load_case("toronto")
    total = next(
        c["response"]["total_count"]
        for c in case["calls"]
        if c["name"] == "ckan_search_datasets" and not c["arguments"].get("query")
    )
    wards = next(
        c["response"]["groups"]
        for c in case["calls"]
        if c["name"] == "toronto_summarize_apartment_scores"
    )
    for lang, page in (
        ("en", built_site / "toronto.html"),
        ("fr", built_site / "fr" / "toronto.html"),
    ):
        text = page.read_text(encoding="utf-8")
        assert f'<p class="fig">{site.number(total, lang)}</p>' in text
        for ward in wards:
            assert html.escape(ward["label"]) in text or ward["label"] in text
        assert 'aria-current="page">Toronto<span>' in text
        assert "{{" not in text
        assert "tools.html#t-ckan_get_dataset_documents" in text
        boxes = re.findall(r"<pre tabindex=\"0\"><code>(.*?)</code></pre>", text, re.DOTALL)
        assert len(boxes) == 6  # three calls, a request and a response each
        for box in boxes:
            plain = html.unescape(re.sub(r"<[^>]+>", "", box))
            json.loads(
                "\n".join(ln for ln in plain.split("\n") if not ln.lstrip().startswith("//"))
            )


def test_case_captures_are_complete():
    """Each case study is recorded calls with their source and, for the first, scripts."""
    import json

    french = [path.stem for path in site.CASES_DIR.glob("*_fr.json")]
    # A French capture stands in for a case on the French pages, so it needs its case.
    assert {key.removesuffix("_fr") for key in french} <= set(site.CASE_KEYS)
    for key in (
        *site.CASE_KEYS,
        *french,
        "counts",
        "statcan",
        "toronto",
        "pulse",
        "pulse_provincial",
        "pulse_territorial",
        "payroll",
        "inflation",
        site.POLICY_RATE,
    ):
        case = json.loads((site.CASES_DIR / f"{key}.json").read_text(encoding="utf-8"))
        assert case["captured"] and case["calls"], key
        for call in case["calls"]:
            assert call["name"], key
            response = call["response"]
            provenance = (response[0] if isinstance(response, list) else response)["provenance"]
            assert provenance["url"].startswith("https://"), key
        if key in ("counts", "inflation", "toronto"):
            continue
        first = case["calls"][0]
        # A web page the tool parses has no script, only reproduce_code's note why.
        assert {"r", "python"} <= set(first["scripts"]) or first["script_notes"], key


def test_french_captures_match_their_english_day():
    """A <key>_fr capture is recorded with <key>, so both pages show one day's data."""
    import json

    for path in site.CASES_DIR.glob("*_fr.json"):
        french = json.loads(path.read_text(encoding="utf-8"))
        english = site.load_case(path.stem.removesuffix("_fr"))
        assert french["captured"] == english["captured"], path.name


def test_capturing_a_case_captures_its_french_twin():
    spec = importlib.util.spec_from_file_location(
        "capture_cases", ROOT / "scripts" / "capture_cases.py"
    )
    assert spec and spec.loader
    capture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(capture)
    assert capture.with_twins(["cards"]) == ["cards", "cards_fr"]
    assert capture.with_twins(["cards_fr", "curve"]) == ["cards", "cards_fr", "curve"]
    assert capture.with_twins(["boc"]) == ["boc", "boc_fr"]
    assert capture.with_twins(["curve", "curve"]) == ["curve"]
    # Every French capture on disk has a twin in CASES, so a recapture keeps them in step.
    for path in site.CASES_DIR.glob("*_fr.json"):
        assert path.stem in capture.CASES and path.stem.removesuffix("_fr") in capture.CASES


def test_build_refuses_an_output_that_holds_sources(tmp_path: Path):
    """The build replaces its output wholesale; it must never replace sources."""
    for out in (
        ROOT,
        ROOT.parent,
        ROOT / "site",
        ROOT / "site" / "out",
        ROOT / "src",
        ROOT / "src" / "maplestats_mcp",
        ROOT / "site" / "..",
    ):
        with pytest.raises(SystemExit):
            site.safe_out(out)
    assert site.safe_out(ROOT / "build" / "site") == ROOT / "build" / "site"
    assert site.safe_out(tmp_path / "site") == (tmp_path / "site").resolve()


def test_failed_build_keeps_the_last_output(
    modules: list[Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    out = tmp_path / "site"
    out.mkdir()
    (out / "index.html").write_text("old", encoding="utf-8")

    def broken(stage: Path, *args: object) -> int:
        (stage / "index.html").write_text("half", encoding="utf-8")
        raise RuntimeError("render failed")

    async def collected() -> list[Any]:
        return modules

    monkeypatch.setattr(site, "collect_modules", collected)
    monkeypatch.setattr(site, "_write_site", broken)
    with pytest.raises(RuntimeError):
        asyncio.run(site.build(out))
    assert (out / "index.html").read_text(encoding="utf-8") == "old"
    assert [p.name for p in tmp_path.iterdir()] == ["site"]


def test_agent_prompt_is_the_same_everywhere():
    """The setup prompt reads word for word the same on the site and in the README."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"> {site.AGENT_PROMPT['en']}" in readme
    for page in ("index.html", "connect.html"):
        template = (site.SITE / page).read_text(encoding="utf-8")
        assert "{{agent_prompt}}" in template, page


def test_french_pages_link_to_french_pages():
    """A French page's links stay in fr/; only the language switch goes to English."""
    page = (
        '<html lang="fr" data-root="../"><link href="../assets/site.css" rel="stylesheet">'
        '<a href="../tools.html#t-wds_search_cubes">x</a> <a href="../index.html#how">y</a>'
        '<a class="lang" href="../cases.html" hreflang="en">English</a>'
        '<a href="https://example.org/a.html">z</a>'
    )
    out = site.french_links(page)
    assert 'href="tools.html#t-wds_search_cubes"' in out
    assert 'href="index.html#how"' in out
    assert 'href="../cases.html" hreflang="en"' in out
    assert 'href="../assets/site.css"' in out
    assert 'href="https://example.org/a.html"' in out
    assert 'data-pages=""' in out


# --------------------------------------------------------------------------
# French pages read as French.
# --------------------------------------------------------------------------

# Common English words and the site's own English labels. On a French page,
# English is allowed only inside code or an element marked lang="en" (the
# server's English docstrings, the planner's plan, reproduce_code's notes).
ENGLISH_MARKERS = re.compile(
    r"\b(?:the|and|of|with|from|this|that|you|your|is|are|to|for)\b"
    r"|\b(?:Use for|Keywords|Request|Response|Show|Copy|Copied|Caveat|Result|Value|tools)\b"
    r"|\b(?:queried|Queried|Source URL)\b|\bSource:"
    r"|\b(?:January|February|March|April|June|July|August|September|October|November|December)\b"
)
# The English month names, without "May" (a surname and a verb as well), as in ENGLISH_MARKERS.
ENGLISH_MONTHS = re.compile(
    r"\b(?:January|February|March|April|June|July|August|September|October|November|December)\b"
)
# Names that contain such words and stay as they are in French.
ALLOWED_NAMES = re.compile(
    r"Bank of Canada Valet|Model Context Protocol|Beyond 20/20|Australian Bureau of Statistics"
    r"|Office for National Statistics"
    r"|\b[a-z0-9]+(?:_[a-z0-9]+)+\b"  # tool and argument names
)
_LITERAL = {"script", "style", "code", "pre", "kbd", "samp"}
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta"}
_VOID |= {"source", "wbr"}
_TEXT_ATTRS = ("title", "aria-label", "placeholder", "alt")


class _FrenchText(HTMLParser):
    """The text a reader of a page sees in French: text and text attributes."""

    def __init__(self) -> None:
        super().__init__()
        self.stack: list[tuple[str, str, bool]] = [("", "", False)]
        self.chunks: list[str] = []
        # The home page's demo is JSON in a script element, text a reader sees once
        # site.js has put it on the page: its pieces are read as French text too.
        self._demo: list[str] | None = None

    def _french(self) -> bool:
        lang = next((lang for _, lang, _ in reversed(self.stack) if lang), "")
        return lang.startswith("fr") and not self.stack[-1][2]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "script" and "data-ask-examples" in values and self._french():
            self._demo = []
        literal = self.stack[-1][2] or tag in _LITERAL
        self.stack.append((tag, values.get("lang") or "", literal))
        if self._french():
            self.chunks += [values[a] or "" for a in _TEXT_ATTRS if values.get(a)]
            if tag == "meta" and values.get("name") == "description":
                self.chunks.append(values.get("content") or "")
        if tag in _VOID:
            self.stack.pop()

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in _VOID:
            self.stack.pop()

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._demo is not None:
            self.chunks += _demo_chunks("".join(self._demo))
            self._demo = None
        if any(name == tag for name, _, _ in self.stack[1:]):
            while self.stack.pop()[0] != tag:
                pass

    def handle_data(self, data: str) -> None:
        if self._demo is not None:
            self._demo.append(data)
            return
        # Collapse ASCII whitespace only: the no-break spaces are what is checked.
        text = re.sub(r"[ \t\r\n]+", " ", data).strip(" ")
        if text.strip() and self._french():
            self.chunks.append(text)


def _demo_chunks(payload: str) -> list[str]:
    """The text of the demo's examples, as a reader sees it: the question, the answer
    (English left inside a lang="en" element is not French text), the rows and the source."""
    chunks: list[str] = []
    for example in json.loads(payload):
        answer = _FrenchText()
        answer.feed(f'<html lang="fr">{example["html"]}</html>')
        chunks += [example["user"], *answer.chunks, example["cite"]]
        # ASCII whitespace only, as in handle_data: the no-break spaces are what is checked.
        chunks += [re.sub(r"[ \t\r\n]+", " ", row) for row in example["code"].split("\n")]
    return chunks


def french_text(page: Path) -> list[str]:
    parser = _FrenchText()
    parser.feed(page.read_text(encoding="utf-8"))
    return parser.chunks


def test_french_pages_have_no_unmarked_english(built_site: Path):
    """English on a French page is either code or inside a lang="en" element."""
    pages = sorted((built_site / "fr").glob("*.html"))
    assert pages
    leaks = []
    for page in pages:
        for chunk in french_text(page):
            if ENGLISH_MARKERS.search(ALLOWED_NAMES.sub("", chunk)):
                leaks.append(f"fr/{page.name}: {chunk[:120]}")
    assert not leaks, "English on French pages:\n" + "\n".join(leaks[:25])


def test_french_pages_space_their_punctuation(built_site: Path):
    """No plain space where French wants a no-break one, and none missing."""
    problems = []
    for page in sorted((built_site / "fr").glob("*.html")):
        for chunk in french_text(page):
            # A plain space before the mark, or no space at all.
            plain = re.search(r" [:;?!%»]|« |\w[;?!](?:\s|$)|\w:(?:\s|$)|\d%", chunk)
            if plain:
                problems.append(f"fr/{page.name}: …{chunk[max(0, plain.start() - 30) :][:70]}")
    assert not problems, "French punctuation spacing:\n" + "\n".join(problems[:25])


def test_french_punctuation_rules():
    fix = site.french_punctuation
    nb, nnb = "\u00a0", "\u202f"
    assert fix("Le plus simple : demandez") == f"Le plus simple{nb}: demandez"
    assert fix("directement; chaque chiffre") == f"directement{nnb}; chaque chiffre"
    assert fix("depuis 2020?") == f"depuis 2020{nnb}?"
    assert fix("13,3 %") == f"13,3{nnb}%"
    assert fix("«texte»") == f"«{nb}texte{nb}»"
    # URLs, times, codes and a mark already spaced are left alone.
    for same in ("https://ouvert.canada.ca", "EPSG:4326", "a;b", f"fin{nb}: suite", "18 h 27"):
        assert fix(same) == same
    # A mark at the start of a text follows a tag: it is spaced if a word precedes.
    assert fix(": notes", before="e") == f"{nb}: notes"
    assert fix(": notes", before=" ") == ": notes"


def test_french_typography_skips_code_and_english():
    page = (
        '<html lang="fr"><p title="Note: x">Résultat: <code>a: b</code>'
        '<span lang="en">Source: here</span> fin?</p><script>if(a?b:c);</script></html>'
    )
    out = site.french_typography(page)
    assert 'title="Note\u00a0: x"' in out
    assert "Résultat\u00a0: <code>a: b</code>" in out
    assert '<span lang="en">Source: here</span>' in out
    assert "fin\u202f?" in out
    assert "<script>if(a?b:c);</script>" in out


def test_french_typography_spaces_quotes_around_elements():
    page = '<html lang="fr"><p>(« <span lang="en">as is</span> ») et «<b>gras</b>»</p></html>'
    out = site.french_typography(page)
    assert '(« <span lang="en">as is</span> »)' in out
    assert "« <b>gras</b> »" in out


def _demo_examples(page: Path) -> list[dict[str, str]]:
    """The home page's demo as the browser reads it: the JSON in the script element."""
    match = re.search(
        r'<script type="application/json" data-ask-examples="">(.*?)</script>',
        page.read_text(encoding="utf-8"),
        re.DOTALL,
    )
    assert match, page
    return json.loads(match.group(1))


def test_the_french_demo_in_the_built_page_is_typeset_and_in_french(built_site: Path):
    """french_typography() skips <script>, so the demo's strings are spaced when they are
    written: no plain space before ? : % $ or inside « », the outlook's month in
    French, the English draw name marked, no English month."""
    nbsp, nnbsp = " ", " "
    examples = _demo_examples(built_site / "fr" / "index.html")
    assert len(examples) == 4
    for example in examples:
        for key in ("user", "html", "code", "cite"):
            text = re.sub(r"<[^>]+>", "", example[key])
            assert not re.search(r" [:;?!%$»]|« |\d%", text), (key, text)
    everything = " ".join(" ".join(example.values()) for example in examples)
    assert not ENGLISH_MONTHS.search(everything)
    by_tool = {example["tool"]: example for example in examples}
    assert f"{nnbsp}?" in by_tool["wds_get_data_from_cube_coord"]["user"]
    assert re.search(rf"\d{nbsp}\$", by_tool["wds_get_data_from_cube_coord"]["code"])
    assert re.search(rf"\d{nnbsp}%", by_tool["fcac_search_credit_cards"]["html"])
    assert re.search(r"perspectives (?:de |d')\w+ 2026", by_tool["pbo_get_publication"]["html"])
    draw = by_tool["ircc_get_latest_express_entry_round"]["html"]
    assert re.search(rf'«{nbsp}<span lang="en">[^<]+</span>{nbsp}»', draw)
    # The English page keeps its plain spaces and its English month.
    english = {e["tool"]: e for e in _demo_examples(built_site / "index.html")}
    assert "In its October 2026 outlook" in english["pbo_get_publication"]["html"]
    assert re.search(r"\$\d", english["wds_get_data_from_cube_coord"]["html"])


def test_the_standing_french_checks_read_the_demo_json(built_site: Path):
    """french_text() reaches into the demo's script element, so the checks above on
    every French page see what a reader sees there."""
    chunks = french_text(built_site / "fr" / "index.html")
    assert any("bœuf haché" in chunk for chunk in chunks)
    assert any("perspectives" in chunk for chunk in chunks)


def test_french_chart_labels_use_real_month_abbreviations(built_site: Path):
    """ "avri.", "octo." and "jui" (for juin and juillet) are names cut to a length."""
    page = (built_site / "fr" / "pulse.html").read_text(encoding="utf-8")
    labels = [
        re.sub(r"<[^>]+>", "", text).strip()
        for text in re.findall(r"<text[^>]*>(.*?)</text>", page)
    ]
    months = [label for label in labels if re.fullmatch(r"[a-zéûô]+\.? \d{2}(?:\d{2})?", label)]
    # Thirteen months of job changes and the bond yield's January and July ticks.
    assert len(months) >= 17
    assert {label.rsplit(" ", 1)[0] for label in months} <= set(site.MONTHS_FR_SHORT), months


def _snippet_json(page: str, code_id: str) -> dict[str, Any]:
    match = re.search(rf'<code id="{code_id}">(.*?)</code>', page, re.DOTALL)
    assert match, code_id
    return json.loads(html.unescape(re.sub(r"<[^>]+>", "", match.group(1))))


def test_install_links_match_the_snippets(built_site: Path):
    """Both one-click links decode to the launch command the snippets show."""
    for page in ("index.html", "connect.html", "fr/index.html", "fr/connect.html"):
        text = (built_site / page).read_text(encoding="utf-8")
        cursor = _snippet_json(text, "cl-cursor-1")["mcpServers"]["maplestats"]
        vscode = _snippet_json(text, "cl-vscode-1")["servers"]["maplestats"]
        assert cursor["args"] == vscode["args"] == site.UVX_ARGS, page
        assert " ".join([cursor["command"], *cursor["args"]]) == site.UVX_COMMAND, page
        assert f"-- {site.UVX_COMMAND}</code>" in text, page

        href = re.search(r'href="(cursor://[^"]+)"', text)
        assert href, page
        query = parse_qs(urlsplit(html.unescape(href.group(1))).query)
        assert query["name"] == ["maplestats"], page
        assert json.loads(base64.b64decode(query["config"][0])) == cursor, page

        href = re.search(r'href="vscode:mcp/install\?([^"]+)"', text)
        assert href, page
        config = json.loads(unquote(html.unescape(href.group(1))))
        expected = {"name": "maplestats", "command": vscode["command"], "args": vscode["args"]}
        assert config == expected, page


# --------------------------------------------------------------------------
# The browser's search is the server's, run by node on the shipped files.
# --------------------------------------------------------------------------

# Words whose casefold() differs from a plain lower-casing, beside the usual.
FOLD_SAMPLES = [
    "Stra\u00dfe",
    "STRASSE",
    "Gro\u00dfhandel \u1e9e",
    "\u03a3\u038a\u03a3\u03a5\u03a6\u039f\u03a3",
    "\u1fb3 \u1fbc",
    "\u0152uvres compl\u00e8tes",
    "h\u00f4pitaux",
    "\ufb01nance",
    "journaux, prix et taux",
    "Quel est le taux de chômage par province, à l'été ou à Noël?",
]

_NODE_SEARCH = """
const fs = require("fs");
const [siteJs, indexPath] = process.argv.slice(1);
const { tokenize, rank } = require(siteJs);
const index = JSON.parse(fs.readFileSync(indexPath, "utf8"));
const { queries, samples } = JSON.parse(fs.readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify({
  ranked: queries.map((q) => rank(index, q).slice(0, index.top).map((i) => index.tools[i][0])),
  tokens: samples.map(tokenize),
}));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_site_js_search_matches_the_python_search(built_site: Path):
    """site.js, loaded by node, tokenizes and ranks as search.py and search_tools do.

    test_site_search_ranks_like_search_tools ties the Python ranking to the
    live search_tools; this ties the shipped JavaScript to that ranking.
    """
    node = shutil.which("node")
    assert node
    index_path = built_site / "assets" / "search-index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    queries = [*QUERIES, *FOLD_SAMPLES]
    result = subprocess.run(
        [node, "-e", _NODE_SEARCH, str(built_site / "assets" / "site.js"), str(index_path)],
        input=json.dumps({"queries": queries, "samples": FOLD_SAMPLES}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=60,
    )
    got = json.loads(result.stdout)
    for query, names in zip(queries, got["ranked"], strict=True):
        expected = [index["tools"][i][0] for i in site.rank(index, query)[: index["top"]]]
        assert names == expected, query
    for sample, tokens in zip(FOLD_SAMPLES, got["tokens"], strict=True):
        assert tokens == site.tokenize(sample), sample


# --------------------------------------------------------------------------
# Accessibility and metadata of the built pages.
# --------------------------------------------------------------------------


def _pages(built_site: Path) -> list[Path]:
    pages = sorted(built_site.glob("*.html")) + sorted((built_site / "fr").glob("*.html"))
    # 404.html and the moved pages' redirects are not pages of their own.
    return [p for p in pages if p.name != "404.html" and p.name not in site.REDIRECTS]


def test_every_page_has_canonical_and_social_metadata(built_site: Path):
    pages = _pages(built_site)
    assert len(pages) == 2 * len(list((ROOT / "site").glob("*.html")))
    for page in pages:
        text = page.read_text(encoding="utf-8")
        lang = "fr" if page.parent.name == "fr" else "en"
        url = site.page_url(page.name, lang)
        where = f"{lang}/{page.name}"
        assert url.startswith(site.SITE_URL), where
        assert f'<link rel="canonical" href="{url}">' in text, where
        assert f'<meta property="og:url" content="{url}">' in text, where
        for code, other in (("en", "en"), ("fr", "fr"), ("x-default", "en")):
            href = site.page_url(page.name, other)
            assert f'<link rel="alternate" hreflang="{code}" href="{href}">' in text, where
        assert '<meta property="og:type" content="website">' in text, where
        locale, alternate = ("en_CA", "fr_CA") if lang == "en" else ("fr_CA", "en_CA")
        assert f'<meta property="og:locale" content="{locale}">' in text, where
        assert f'<meta property="og:locale:alternate" content="{alternate}">' in text, where
        assert '<meta name="twitter:card" content="summary_large_image">' in text, where
        card, _ = site.og_image(page.name, lang)
        assert f'<meta property="og:image" content="{card}">' in text, where
        assert (site.SITE / "assets" / card.removeprefix(f"{site.SITE_URL}assets/")).is_file()
        title = re.search(r"<title>(.*?)</title>", text)
        description = re.search(r'<meta name="description" content="([^"]*)">', text)
        og_title = re.search(r'<meta property="og:title" content="([^"]*)">', text)
        og_description = re.search(r'<meta property="og:description" content="([^"]*)">', text)
        assert title and description and og_title and og_description, where
        # The og:title is attribute-escaped (an apostrophe becomes &#x27;).
        assert html.unescape(og_title.group(1)) == html.unescape(title.group(1).strip()), where
        assert og_description.group(1) == description.group(1), where
        # Search results cut a longer description off.
        assert len(html.unescape(description.group(1))) <= 160, where
        assert "\x00" not in text, where
    cards = {"og.png"} | {n for by_lang in site.OG_IMAGES.values() for n, _ in by_lang.values()}
    for name in cards:
        image = site.SITE / "assets" / name
        header = image.read_bytes()[:24]
        assert header[:8] == b"\x89PNG\r\n\x1a\n", name
        assert int.from_bytes(header[16:20], "big") == 1200, name
        assert int.from_bytes(header[20:24], "big") == 630, name
        assert image.stat().st_size < 150_000, name


def test_the_pulse_page_has_its_own_social_card(built_site: Path):
    """X shows a large card as the image alone, so a page shared by itself needs its own."""
    for lang, page in (("en", built_site / "pulse.html"), ("fr", built_site / "fr" / "pulse.html")):
        name = "og-pulse.png" if lang == "en" else "og-pulse-fr.png"
        text = page.read_text(encoding="utf-8")
        assert f'<meta property="og:image" content="{site.SITE_URL}assets/{name}">' in text
    home = (built_site / "index.html").read_text(encoding="utf-8")
    assert f'<meta property="og:image" content="{site.SITE_URL}assets/og.png">' in home


def test_pages_tell_the_chat_demo_where_a_visitor_came_from(built_site: Path):
    """The chat demo asks a ?q= question by itself only for a visitor from this site.

    It knows by the referrer, so every page states the policy that sends the site's
    origin, rather than leaving it to a host header or a browser default, and the
    origin the demo trusts is this site's.
    """
    for page in _pages(built_site):
        text = page.read_text(encoding="utf-8")
        assert '<meta name="referrer" content="strict-origin-when-cross-origin">' in text, page
    chat_page = (ROOT / "chat" / "static" / "index.html").read_text(encoding="utf-8")
    trusted = re.search(r'const SITE = "([^"]+)";', chat_page)
    assert trusted and trusted.group(1) == site.SITE_URL.rstrip("/")


def test_home_pages_carry_structured_data(built_site: Path):
    """The home page, in each language, describes the site and the server as JSON-LD."""
    for page in _pages(built_site):
        text = page.read_text(encoding="utf-8")
        blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', text, re.DOTALL)
        if page.name != "index.html":
            assert not blocks, page
            continue
        assert len(blocks) == 1, page
        graph = {node["@type"]: node for node in json.loads(blocks[0])["@graph"]}
        lang = "fr" if page.parent.name == "fr" else "en"
        assert graph["WebSite"]["url"] == site.page_url("index.html", lang)
        app = graph["SoftwareApplication"]
        description = re.search(r'<meta name="description" content="([^"]*)">', text)
        assert description and app["description"] == html.unescape(description.group(1))
        assert app["softwareVersion"] == site.__version__


def test_sitemap_robots_and_not_found_page(built_site: Path):
    sitemap = (built_site / "sitemap.xml").read_text(encoding="utf-8")
    locs = re.findall(r"<loc>([^<]+)</loc>", sitemap)
    expected = [
        site.page_url(p.name, lang) for p in (ROOT / "site").glob("*.html") for lang in site.LANGS
    ]
    assert sorted(locs) == sorted(expected)
    robots = (built_site / "robots.txt").read_text(encoding="utf-8")
    assert f"Sitemap: {site.SITE_URL}sitemap.xml" in robots
    missing = (built_site / "404.html").read_text(encoding="utf-8")
    base = urlsplit(site.SITE_URL).path or "/"
    assert f'href="{base}assets/site.css"' in missing
    assert f'href="{base}fr/"' in missing and '<section lang="fr">' in missing
    # Every link and asset is absolute: the page is served at any depth.
    assert not re.findall(r'(?:href|src)="(?!/|https://)', missing)


def test_internal_links_resolve(built_site: Path):
    """Every link to a page, an asset or an #id of this site lands on something."""
    spec = importlib.util.spec_from_file_location(
        "check_site_links", ROOT / "scripts" / "check_site_links.py"
    )
    assert spec and spec.loader
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    # A different copy would class the site's own absolute links as external.
    assert checker.SITE_URL == site.SITE_URL
    broken, external = checker.scan(built_site)
    assert not broken, "Broken links:\n" + "\n".join(broken[:25])
    assert external  # the scan saw the outside links too


def test_scrolling_boxes_take_keyboard_focus(built_site: Path):
    """Every code block and every table box can be reached, and scrolled, by keyboard."""
    for page in _pages(built_site):
        text = page.read_text(encoding="utf-8")
        where = page.relative_to(built_site)
        assert not re.search(r"<pre\b(?![^>]*tabindex)", text), where
        assert not re.search(r'<div class="cmd\b[^"]*">\s*<code\b(?![^>]*tabindex)', text), where
        for wrap in re.finditer(r'<div class="table-wrap[^"]*"([^>]*)>', text):
            attrs = wrap.group(1)
            assert 'role="region"' in attrs and 'tabindex="0"' in attrs, where
            label = re.search(r'aria-labelledby="([^"]+)"', attrs)
            assert label and f'<caption id="{label.group(1)}"' in text[wrap.end() :], where


def test_table_boxes_need_a_caption():
    with pytest.raises(SystemExit):
        site.focusable_scrollers('<div class="table-wrap"><table><thead></thead></table></div>')
    out = site.focusable_scrollers(
        '<pre><code>x</code></pre><div class="table-wrap post-wide"><table class="t">'
        '<caption class="sr">Cap</caption></table></div>'
    )
    assert '<pre tabindex="0">' in out
    assert 'role="region" aria-labelledby="tbl-1" tabindex="0"' in out
    assert '<caption id="tbl-1" class="sr">Cap</caption>' in out


def test_tab_panels_ship_visible_and_named(built_site: Path):
    """Without scripts every panel shows, headed by its tab's name."""
    for page in _pages(built_site):
        text = page.read_text(encoding="utf-8")
        panels = re.findall(r'<div role="tabpanel"[^>]*>', text)
        assert all(" hidden" not in panel for panel in panels), page
        assert text.count('<p class="tab-name">') == len(panels), page


def test_every_chart_is_followed_by_its_data(built_site: Path):
    for page in (built_site / "cases.html", built_site / "fr" / "cases.html"):
        text = page.read_text(encoding="utf-8")
        charts = re.findall(r'<svg\b[^>]*class="chart[^"]*"[^>]*>', text)
        # Ten charts; all but the square are drawn twice (wide and narrow, see
        # site_charts.responsive), and every drawing links the same table.
        wide = [svg for svg in charts if "chart-narrow" not in svg]
        assert len(wide) == 10, page
        assert len({re.search(r'aria-details="([^"]+)"', s).group(1) for s in wide}) == 10  # type: ignore[union-attr]
        for svg in charts:
            ident = re.search(r'aria-details="([^"]+)"', svg)
            assert ident, svg[:80]
            table = text.index(f'<details class="chart-data" id="{ident.group(1)}">')
            assert "<caption" in text[table : table + 600]
    french = (built_site / "fr" / "cases.html").read_text(encoding="utf-8")
    assert "<summary>Voir les donn\u00e9es</summary>" in french
    # French numbers: a comma for decimals, a narrow no-break space before %.
    assert re.search(r'<td class="num">\d+,\d\u202f%</td>', french)


# The one script a page may load from another host: GoatCounter's visit
# counter, disclosed on the privacy page.
SCRIPT_HOSTS = frozenset({"gc.zgo.at"})


def test_pages_make_no_third_party_requests(built_site: Path):
    """Fonts, scripts and styles come from the site itself, not a CDN.

    Two exceptions: the badges, live images from the services that list or
    score the server, lazily loaded, and only from BADGE_HOSTS; and the
    GoatCounter visit counter's script, from SCRIPT_HOSTS, which the privacy
    page names.
    """
    fonts_css = (built_site / "assets" / "fonts.css").read_text(encoding="utf-8")
    for url in re.findall(r"url\(([^)]+)\)", fonts_css):
        assert (built_site / "assets" / url).is_file(), url
    for page in [*built_site.glob("*.html"), *(built_site / "fr").glob("*.html")]:
        text = page.read_text(encoding="utf-8")
        # Absolute and protocol-relative ("//host/...") addresses both leave the site.
        tags = re.findall(r'<(link|script)\b[^>]*(?:href|src)="((?:https?:)?//[^"]+)"', text)
        # Canonical, hreflang and og: URLs name this site; they load nothing.
        foreign = [
            url
            for tag, url in tags
            if not url.startswith(site.SITE_URL)
            and not (tag == "script" and urlsplit(url).netloc in SCRIPT_HOSTS)
        ]
        assert not foreign, (page.name, foreign)
        for img in re.findall(r'<img\b[^>]*src="https?://[^"]+"[^>]*>', text):
            src = html.unescape(re.search(r'src="([^"]+)"', img).group(1))  # type: ignore[union-attr]
            assert urlsplit(src).netloc in site.BADGE_HOSTS, (page.name, src)
            assert 'loading="lazy"' in img, (page.name, src)


def test_badges_match_the_readme(built_site: Path):
    """The site shows the README's badges, and the README shows the site's."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    in_readme = {html.unescape(u) for u in re.findall(r'<img src="(https://[^"]+)"', readme)}
    listed = {image for _, _, image, _, _ in site.BADGES}
    assert listed <= in_readme, listed - in_readme
    # Every README badge but the logo is on the site.
    assert {u for u in in_readme if "logo.svg" not in u} <= listed
    for page, group in (
        ("connect.html", "user"),
        ("contributing.html", "dev"),
    ):
        for lang_dir in ("", "fr/"):
            text = html.unescape((built_site / lang_dir / page).read_text(encoding="utf-8"))
            for grp, link, image, alt_en, alt_fr in site.BADGES:
                if grp == group:
                    assert f'src="{image}"' in text, (lang_dir + page, image)
                    assert (alt_fr if lang_dir else alt_en) in text, (lang_dir + page, alt_en)


def test_llms_txt_links_each_tool_to_its_entry(built_site: Path):
    text = (built_site / "llms.txt").read_text(encoding="utf-8")
    tools_page = (built_site / "tools.html").read_text(encoding="utf-8")
    links = re.findall(r"^- \[([^\]]+)\]\(([^)]+)\)", text, re.MULTILINE)
    anchors = [
        url.split("#", 1)[1] for _, url in links if url.startswith(site.SITE_URL + "tools.html#")
    ]
    assert len(anchors) == len(re.findall(r'<details class="tool" id="t-', tools_page))
    for anchor in anchors:
        assert f'id="{anchor}"' in tools_page, anchor
    # Every link is a site page, or a file in the repository (the agent skill).
    for _, url in links:
        assert url.startswith((site.SITE_URL, site.REPO + "/blob/main/")), url


def test_stylesheets_close_every_block():
    """Each section of a stylesheet starts at the top level.

    A merge once dropped the closing brace of `@media print`; browsers close
    an open block at the end of the file, so every rule after it silently
    applied to print only.
    """
    for sheet in (ROOT / "site" / "assets").glob("*.css"):
        depth = 0
        text = re.sub(
            r"/\*(?!\s*-{5,}).*?\*/", "", sheet.read_text(encoding="utf-8"), flags=re.DOTALL
        )
        for match in re.finditer(r"[{}]|/\*\s*-{5,}", text):
            token = match.group(0)
            if token == "{":
                depth += 1
            elif token == "}":
                depth -= 1
                assert depth >= 0, sheet.name
            else:
                line = text[: match.start()].count("\n") + 1
                assert depth == 0, f"{sheet.name}: section at line {line} opens inside a block"
        assert depth == 0, sheet.name


# --------------------------------------------------------------------------
# Hand-typed figures, icons, dates and policy files.
# --------------------------------------------------------------------------

COUNT_PATTERN = re.compile(r"(\d+) tools in (\d+) modules")


@pytest.mark.parametrize("name", ["README.md", "docs/ROADMAP.md"])
def test_hand_typed_counts_match_the_registry(name: str, site_build: tuple[Path, dict[str, int]]):
    """The README and the roadmap state the tool and module counts by hand."""
    _, stats = site_build
    text = (ROOT / name).read_text(encoding="utf-8")
    found = COUNT_PATTERN.findall(text)
    assert found, f"{name} no longer states 'N tools in M modules'"
    for tools, modules in found:
        assert (int(tools), int(modules)) == (stats["tools"], stats["modules"]), name


def test_readme_transit_row_has_no_counts_that_go_stale():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    row = next(line for line in readme.splitlines() if line.startswith("| Transit schedules"))
    assert not re.search(r"\b\d+\s+(BC Transit|Quebec)|about \d+", row)


def test_updated_and_checked_dates_come_from_the_build_date(built_site: Path):
    today = site.build_date()
    expected = {
        "faq.html": {
            "en": f"Last updated {site.long_date(today.isoformat(), 'en')}.",
            "fr": f"Dernière mise à jour : {site.long_date(today.isoformat(), 'fr')}",
        },
        "about.html": {
            "en": f"checked in {site.month_year(today, 'en')}.",
            "fr": f"vérifiées en {site.month_year(today, 'fr')}.",
        },
    }
    for name, by_lang in expected.items():
        for lang, phrase in by_lang.items():
            path = built_site / name if lang == "en" else built_site / "fr" / name
            text = html.unescape(path.read_text(encoding="utf-8")).replace(" ", " ")
            assert phrase.replace(" ", " ") in text, f"{lang}/{name}: {phrase}"


def test_french_month_year_and_dates():
    from datetime import date

    assert site.long_date("2026-10-03", "fr") == "3 octobre 2026"
    assert site.long_date("2026-02-01", "fr") == "1er février 2026"
    assert site.month_year(date(2026, 8, 5), "fr") == "août 2026"
    assert site.month_year(date(2026, 9, 5), "en") == "September 2026"


def test_icons_manifest_and_sitemap_lastmod(built_site: Path):
    touch = built_site / "assets" / "apple-touch-icon.png"
    header = touch.read_bytes()[:24]
    assert header[:8] == b"\x89PNG\r\n\x1a\n"
    assert int.from_bytes(header[16:20], "big") == 180
    assert int.from_bytes(header[20:24], "big") == 180
    assert (built_site / "assets" / "favicon.ico").read_bytes()[:4] == b"\x00\x00\x01\x00"
    manifest = json.loads((built_site / "assets" / "site.webmanifest").read_text("utf-8"))
    for icon in manifest["icons"]:
        assert (built_site / "assets" / icon["src"]).is_file(), icon
    for page in _pages(built_site):
        text = page.read_text(encoding="utf-8")
        root = "../" if page.parent.name == "fr" else ""
        for tag in (
            f'<link rel="apple-touch-icon" href="{root}assets/apple-touch-icon.png">',
            f'<link rel="icon" href="{root}assets/favicon.ico" sizes="48x48">',
            f'<link rel="manifest" href="{root}assets/site.webmanifest">',
        ):
            assert tag in text, f"{page}: {tag}"
    sitemap = (built_site / "sitemap.xml").read_text(encoding="utf-8")
    lastmods = re.findall(r"<lastmod>([^<]+)</lastmod>", sitemap)
    assert len(lastmods) == len(re.findall(r"<loc>", sitemap))
    assert set(lastmods) == {site.build_date().isoformat()}


def test_not_found_page_is_one_bilingual_page(built_site: Path):
    """GitHub Pages serves only the root 404.html, so a fr/404.html would never show."""
    assert not (built_site / "fr" / "404.html").exists()
    text = (built_site / "404.html").read_text(encoding="utf-8")
    assert '<html lang="en"' in text and '<section lang="fr">' in text
    assert "Page not found" in text and "Page introuvable" in text
    assert "assets/apple-touch-icon.png" in text


def test_sources_not_built_are_named_on_the_faq_and_in_the_readme(built_site: Path):
    readme = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
    assert "Justice Laws" in readme and "Whitehorse" in readme
    en = (built_site / "faq.html").read_text(encoding="utf-8")
    fr = (built_site / "fr" / "faq.html").read_text(encoding="utf-8")
    assert "Justice Laws" in en and "Whitehorse" in en
    assert "Lois sur la justice" in fr and "Whitehorse" in fr


def test_policy_files_exist_and_are_linked(built_site: Path):
    for name in ("SECURITY.md", "CODE_OF_CONDUCT.md", "CHANGELOG.md", "THIRD_PARTY_NOTICES.md"):
        assert (ROOT / name).is_file(), name
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "SECURITY.md" in readme and "security/advisories/new" in readme
    notices = f"{site.REPO}/blob/main/THIRD_PARTY_NOTICES.md"
    advisory = f"{site.REPO}/security/advisories/new"
    for lang_dir in (built_site, built_site / "fr"):
        assert notices in (lang_dir / "faq.html").read_text(encoding="utf-8")
        assert notices in (lang_dir / "index.html").read_text(encoding="utf-8")
        assert advisory in (lang_dir / "contributing.html").read_text(encoding="utf-8")
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"## [{site.__version__}]" in changelog


def test_inline_svgs_are_hidden_or_named(built_site: Path):
    """A decorative SVG is aria-hidden; any other is role=img with an aria-label and a title."""
    for page in _pages(built_site):
        text = page.read_text(encoding="utf-8")
        for match in re.finditer(r"<svg\b[^>]*>(.{0,400})", text, re.DOTALL):
            tag = match.group(0).split(">", 1)[0]
            if 'aria-hidden="true"' in tag:
                continue
            assert 'role="img"' in tag and "aria-label=" in tag, f"{page}: {tag[:120]}"
            if "data-chart" in tag:
                assert "<title>" in match.group(1), f"{page}: chart without a title"


def test_header_groups_apps_and_guides(built_site: Path):
    """The nav keeps eight entries; Pulse, Payroll Explorer and the guides sit in menus."""
    for page, group in (
        ("pulse.html", "nav-apps"),
        ("payroll.html", "nav-apps"),
        ("inflation.html", "nav-apps"),
        ("statcan.html", "nav-guides"),
        ("stata.html", "nav-guides"),
    ):
        for root in (built_site, built_site / "fr"):
            text = (root / page).read_text(encoding="utf-8")
            nav = re.search(r'<nav class="nav".*?</nav>', text, re.DOTALL).group(0)  # type: ignore[union-attr]
            assert len(re.findall(r"<a |<button ", nav)) == 8, (root, page)
            current = re.search(rf'class="nav-group is-current"[^>]*aria-controls="{group}"', nav)
            assert current, (root, page)
            panel = re.search(rf'id="{group}".*?</div>', text, re.DOTALL).group(0)  # type: ignore[union-attr]
            assert f'href="{page}" aria-current="page"' in panel, (root, page)
    home = (built_site / "index.html").read_text(encoding="utf-8")
    assert ">Pulse<span>" in home and ">Payroll Explorer<span>" in home
    assert "pulse-provincial.html" not in home
    assert "is-current" not in re.search(r'<nav class="nav".*?</nav>', home, re.DOTALL).group(0)  # type: ignore[union-attr]


def test_the_pulse_page_covers_every_province_and_territory_in_both_languages(built_site: Path):
    """Canada, ten provinces and three territories on one page, every figure with its vector."""
    for root in (built_site, built_site / "fr"):
        text = (root / "pulse.html").read_text(encoding="utf-8")
        for level in ("canada", "provinces", "territories"):
            assert f'<div class="geo-level" id="{level}"' in text, (root, level)
        assert len(re.findall(r'<section class="pp-prov" id="pp-', text)) == 10, root
        assert len(re.findall(r'<section class="pp-prov" id="pt-', text)) == 3, root
        # Six tiles per province and five per territory, then the greyed ones:
        # two per province (GDP, rates) and three per territory (with starts).
        provinces = text[text.index('id="provinces"') : text.index('id="territories"')]
        territories = text[text.index('id="territories"') : text.index('id="coverage"')]
        assert provinces.count('class="pulse-tile"') == 60, root
        assert provinces.count('class="pulse-tile is-absent"') == 20, root
        assert territories.count('class="pulse-tile"') == 15, root
        assert territories.count('class="pulse-tile is-absent"') == 9, root
        # Every greyed tile points at a coverage row that exists.
        for key in set(re.findall(r'href="#cov-([a-z]+)"', text)):
            assert f'<tr id="cov-{key}">' in text, (root, key)
        # Both comparison tables name Canada first, then each geography.
        table = re.search(r'<table class="chart-table pp-table">.*?</table>', text, re.DOTALL)
        assert table and table.group(0).count("<tr>") == 12, root
        table = re.search(
            r'<table class="chart-table pp-table pt-table">.*?</table>', text, re.DOTALL
        )
        assert table and table.group(0).count("<tr>") == 5, root
        # Every provincial and territorial vector the page cites is one the captures hold.
        cited = {int(v) for v in re.findall(r"<code>v(\d+)</code>", text)}
        wanted = {v for vectors in site.PROVINCIAL_VECTORS.values() for v in vectors[1:]}
        wanted |= {
            v
            for key, vectors in site.TERRITORIAL_VECTORS.items()
            for v in (vectors[1:] if key == "earnings" else vectors)
        }
        assert cited == wanted, root
    english = (built_site / "pulse.html").read_text(encoding="utf-8")
    french = (built_site / "fr" / "pulse.html").read_text(encoding="utf-8")
    assert "Colombie-Britannique" in french and "British Columbia" in english
    assert "Territoires du Nord-Ouest" in french and "Northwest Territories" in english
    assert "Saskatchewan" in english and "Sask." in french


def test_the_old_provincial_page_sends_visitors_to_pulse(built_site: Path):
    """pulse-provincial.html is a redirect, kept out of the sitemap."""
    for root in (built_site, built_site / "fr"):
        text = (root / "pulse-provincial.html").read_text(encoding="utf-8")
        assert 'content="0; url=pulse.html#provinces"' in text, root
        assert 'name="robots" content="noindex"' in text, root
    sitemap = (built_site / "sitemap.xml").read_text(encoding="utf-8")
    assert "pulse-provincial.html" not in sitemap


def test_provincial_vectors_line_up_with_the_capture():
    """The page's vector lists are the ones capture_cases.py asks for, geography by geography."""
    spec = importlib.util.spec_from_file_location(
        "capture_cases", ROOT / "scripts" / "capture_cases.py"
    )
    assert spec and spec.loader
    capture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(capture)
    asked = [
        tuple(call["arguments"]["vector_ids"])
        for call in capture.CASES["pulse_provincial"]
        if call["name"] == "wds_get_data_from_vectors"
    ]
    assert asked == [
        site.PROVINCIAL_VECTORS[key]
        for key in ("unemployment", "employment", "cpi", "starts", "population", "wage")
    ]
    assert all(len(v) == len(site.PROVINCES) for v in site.PROVINCIAL_VECTORS.values())
    asked = [
        tuple(call["arguments"]["vector_ids"])
        for call in capture.CASES["pulse_territorial"]
        if call["name"] == "wds_get_data_from_vectors"
    ]
    assert asked == [
        site.TERRITORIAL_VECTORS[key]
        for key in ("unemployment", "employment", "cpi", "earnings", "population")
    ]
