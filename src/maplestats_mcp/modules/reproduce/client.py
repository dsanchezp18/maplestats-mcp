"""reproduce_code: the same data, fetched and cleaned by an R, Python, Stata,
Julia, SAS, SPSS or MATLAB script, or an Excel Power Query (M) query, the server writes.

Three routes, most exact first:

1. builders.py: the request is rebuilt from the tool's arguments (StatCan
   tables and vectors, Valet, Socrata, CKAN DataStore, PUMF, census
   tables), or the tool downloads a whole file and filters it itself, so
   the script repeats those filters (CER, GC InfoBase, CIHI, IRCC,
   StatCan indicators, PHAC Health Infobase in phac_infobase.py).
   IP Horizons patents join bulk files (ip_horizons.py); the CFIA tools
   parse HTML tables, which cfia.py's scripts parse the same way.
2. Every other tool runs once while shared/http.py records its upstream
   requests; the data request (URL with every parameter, POST body,
   Accept header) is replayed once to confirm the format and find the
   rows (probe.py). Arguments that never reached the source are listed,
   since the script cannot repeat them.
3. Where no script can fetch the data (a browser-session form, a page
   of prose), the result says so instead of returning a broken script.

render.py writes each script in the house layout: header, numbered
sections, every package loaded in setup, downloads saved under data/raw/.
"""

from __future__ import annotations

import json
from typing import Any

from maplestats_mcp.modules.reproduce import builders, french, ip_horizons, probe
from maplestats_mcp.modules.reproduce.excel import render_excel
from maplestats_mcp.modules.reproduce.matlab import render_matlab
from maplestats_mcp.modules.reproduce.render import RENDERERS as SCRIPT_RENDERERS
from maplestats_mcp.modules.reproduce.sas import render_sas
from maplestats_mcp.modules.reproduce.schemas import (
    Language,
    LanguageChoice,
    ReproductionCode,
    Script,
)
from maplestats_mcp.modules.reproduce.spec import Spec
from maplestats_mcp.modules.reproduce.spss import render_spss
from maplestats_mcp.modules.statcan.lang import use_lang
from maplestats_mcp.shared import challenge_notes
from maplestats_mcp.shared.argument_aliases import Mapped, apply_aliases
from maplestats_mcp.shared.argument_forms import read_forms
from maplestats_mcp.shared.breaker import CircuitOpen
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import (
    DataLocked,
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)
from maplestats_mcp.shared.http import RecordedRequest, recording
from maplestats_mcp.shared.i18n import pick

# The code a failed tool's message starts with, and the class to raise it as again.
_CODED_ERRORS: tuple[tuple[str, type[ValueError]], ...] = (
    ("data_locked", DataLocked),
    ("upstream_unavailable", UpstreamUnavailable),
    ("upstream_paused", CircuitOpen),
    ("upstream_error", UpstreamError),
    ("not_found", NotFound),
)

# reproduce_workbook writes an .xlsx when it runs, so it must never be run here
# to find a request to repeat.
_NOT_DATA = (
    "reproduce_code",
    "reproduce_workbook",
    "plan_query",
    "search_tools",
    "call_tool",
    # They compute from series they fetch, then read metadata: the last
    # request recorded was a metadata one, replayed as if it were the data.
    "check_answer",
    "calc_ratio",
    "calc_rank",
    "calc_cagr",
    "calc_count_changes",
    "calc_summary",
    "calc_deflate",
    "cpi_personal_index",
    "city_profile",
)
# Tools that return documents or text (articles, release notices,
# regulations), not data: no script is written for them.
_DOCUMENTS = (
    "statcan_reference_search_documents",
    "statcan_reference_search_analysis",
    "statcan_daily_get_releases",
    "statcan_daily_search_archive",
    "gazette_list_issues",
    "gazette_get_issue",
    "gazette_get_notice",
    "us_register_search",
    "us_register_get_document",
)
_IP_HORIZONS = ("ised_ip_horizons_get_patent", "ised_ip_horizons_search_patents")
# Tools that answer from whole bulk files (tens to hundreds of MB, several per call), kept
# in a cache or a disk store. Their requests are whole-file reads a script cannot repeat as
# one call, and a script would have to download and re-implement the matching the module
# does over them; so these are refused before anything runs, pointing to the file links
# each result's provenance gives.
_BULK_FILE_PREFIXES = (
    "petrinex_",
    "tc_cadors_",
    "gac_aid_",
    "research_awards_",
    "public_accounts_",
    "statcan_ownership_",
)
# One small file, but the answer is the module's own comparison of names in it, and the
# host resets the HTTP/2 handshake the replay offers (2026-12-23), so a recorded request
# would only be reported as refused.
_MATCHED_FILE_PREFIXES = ("gac_sanctions_",)
# excel is a Power Query M query (excel.py), rendered from the same Spec.
RENDERERS = {
    **SCRIPT_RENDERERS,
    "sas": render_sas,
    "spss": render_spss,
    "matlab": render_matlab,
    "excel": render_excel,
}
ALL_LANGUAGES: list[Language] = ["r", "python", "stata", "julia", "sas", "spss", "matlab", "excel"]
# Spec.summary's printout exists in these only: they are what an assistant can
# run and read back, and an analyst using the others reads the frame directly.
SUMMARY_LANGUAGES: tuple[Language, ...] = ("python", "r")


def _say(lang: str, english: str, french_text: str) -> str:
    return pick(lang, english, french_text)


class MissingArgument(KeyError):
    """A builder asked for an argument the caller did not give."""


class _Arguments(dict[str, Any]):
    """The caller's arguments, raising MissingArgument for an absent key.

    A bare KeyError from a builder could be the caller's missing argument or a
    field the source's response lacks; only the first comes from this mapping.
    """

    def __missing__(self, key: str) -> Any:
        raise MissingArgument(key)


async def _run_tool(
    tool: str, args: dict[str, Any], lang: str = "en"
) -> tuple[dict[str, Any], list[RecordedRequest]]:
    """The tool's result and every upstream request it made (cache bypassed)."""
    # Lazy import: the server imports this module's tools at startup.
    from fastmcp import Client
    from mcp.types import TextContent

    from maplestats_mcp.server import mcp

    with recording() as requests:
        async with Client(mcp) as client:
            result = await client.call_tool(
                "call_tool",
                {"name": tool, "arguments": args, "detail": "full"},
                raise_on_error=False,
            )
    text = next((block.text for block in result.content if isinstance(block, TextContent)), "")
    if result.is_error:
        # Keep the tool's own error class, so an outage stays [upstream_unavailable]
        # (retry later) instead of reading as the caller's bad arguments.
        error_class = next(
            (cls for code, cls in _CODED_ERRORS if text.startswith(f"[{code}]")), InvalidInput
        )
        raise error_class(
            _say(
                lang,
                f"{tool} failed with these arguments, so there is nothing to reproduce: "
                f"{text[:300]}",
                f"{tool} a échoué avec ces arguments ; il n'y a donc rien à reproduire : "
                f"{text[:300]}",
            )
        )
    try:
        payload = json.loads(text)
    except ValueError as exc:
        raise NotFound(
            _say(
                lang,
                f"{tool} did not return a structured result.",
                f"{tool} n'a pas renvoyé de résultat structuré.",
            )
        ) from exc
    return (payload if isinstance(payload, dict) else {}), list(requests)


async def _require_registered(tool: str, lang: str) -> None:
    """Refuse a name the server does not register.

    _run_tool needs no such check (call_tool answers an unknown name with an
    error), but a tool rebuilt from its arguments alone never runs, and a name
    that only starts like a StatCan tool would otherwise get a script.
    """
    # Lazy import: the server imports this module's tools at startup.
    from maplestats_mcp.server import mcp

    if await mcp.get_tool(tool) is None:
        raise InvalidInput(
            _say(
                lang,
                f"{tool!r} is not a tool on this server; search_tools finds the name.",
                f"{tool!r} n'est pas un outil de ce serveur ; search_tools trouve son nom.",
            )
        )


async def _as_the_tool_reads(
    tool: str, args: dict[str, Any]
) -> tuple[dict[str, Any], list[Mapped]]:
    """`args` as call_tool reads them: guessed names, "v41690973", one value for a list.

    The builders work from the arguments without running the tool, so a call the tool had
    just answered was refused here for its form.
    """
    # Lazy import: the server imports this module's tools at startup.
    from maplestats_mcp.server import mcp

    registered = await mcp.get_tool(tool)
    if registered is None:
        return args, []  # refused by name later, with the reason
    named, mapped = apply_aliases(tool, registered.parameters.get("properties") or {}, args)
    return read_forms(registered.parameters, named or {}), mapped


async def _spec(tool: str, args: dict[str, Any], lang: str = "en") -> Spec:
    """The spec for a tool, or no script where StatCan blocks the source for scripts."""
    spec = await _source_spec(tool, args, lang)
    refusal = challenge_notes.script_refusal(spec.url) if spec.kind != "none" else None
    if refusal is None:
        return spec
    return Spec(
        kind="none", url=spec.url, file_name="", method="none", notes=[_say(lang, *refusal)]
    )


async def _source_spec(tool: str, args: dict[str, Any], lang: str = "en") -> Spec:
    # The PUMF builder's url check words its error through StatCan's call language.
    use_lang(lang)
    builder = builders.builder_for(tool, args)
    if builder is not None and builders.argument_only(tool, args):
        await _require_registered(tool, lang)
        return await builder(args, {})
    payload, requests = await _run_tool(tool, args, lang)
    if tool in _IP_HORIZONS:
        return await ip_horizons.build(tool, args, payload)
    if builder is not None:
        return await builder(args, payload)
    provenance_url = str(payload.get("provenance", {}).get("url") or "")
    try:
        chosen, pages = probe.choose(requests, provenance_url)
    except probe.FanOut as fan_out:
        # Several requests to one endpoint family, none of them the one the result
        # names: any of them would be an arbitrary replay (issue #274).
        return Spec(
            kind="none", url=provenance_url, file_name="", method="none", notes=[fan_out.note]
        )
    if chosen is None and requests and all(r.method == "HEAD" for r in requests):
        # A tool that only checks that each file exists (HEAD) lists links;
        # there is no data request to replay.
        return Spec(
            kind="none",
            url=str(payload.get("provenance", {}).get("url") or ""),
            file_name="",
            method="none",
            notes=[
                (
                    "This tool only lists download links (it checks each file with HEAD). "
                    "Reproduce the tool that reads the file you pick, or download its URL."
                )
            ],
        )
    if chosen is None:
        url = str(payload.get("provenance", {}).get("url") or "")
        if not url.startswith("http"):
            return Spec(
                kind="none",
                url=url,
                file_name="",
                method="none",
                notes=[
                    (
                        "This tool reads MapleStats' own registry or cache, not a source "
                        "download, so there is nothing to fetch."
                    )
                ],
            )
        # A module-level cache served the result; replay its source URL.
        chosen = RecordedRequest("GET", url, b"", "", status=200)
        pages = 1
    others = probe.other_queries(requests, chosen)
    spec = await probe.spec_from_request(chosen, pages, others)
    unsent = probe.unsent_arguments(args, [chosen, *requests])
    if unsent and spec.kind != "none":
        spec.notes.append(
            "The tool applied these arguments itself after downloading, so the script "
            f"returns the unfiltered response: {', '.join(unsent)}."
        )
    return spec


def render_scripts(
    spec: Spec, tool: str, languages: list[Language]
) -> tuple[list[Script], list[str]]:
    """The scripts for a spec, and the languages that cannot read its source."""
    scripts: list[Script] = []
    skipped: list[str] = []
    for script_language in languages:
        rendered = (
            RENDERERS[script_language](spec, tool)
            if spec.kind != "none" and script_language in spec.languages
            else None
        )
        if rendered is None:
            skipped.append(script_language)
            continue
        code, packages = rendered
        scripts.append(Script(language=script_language, code=code, packages=packages))
    return scripts, skipped


async def reproduce(
    tool: str,
    arguments: dict[str, Any],
    language: LanguageChoice = "all",
    lang: str = "en",
    summary: bool = False,
) -> ReproductionCode:
    # `detail` shapes what a call returns to the model (shared/brief.py), not what
    # it fetches: a model copying its call's arguments may include it.
    arguments = {k: v for k, v in arguments.items() if k != "detail"}
    requested: list[Language] = (
        list(ALL_LANGUAGES) if language == "all" else [language]  # type: ignore[list-item]
    )
    if any(lang not in RENDERERS for lang in requested):
        raise InvalidInput(
            _say(
                lang,
                f"language must be 'all' or one of {sorted(RENDERERS)}, got {language!r}.",
                f"language doit valoir 'all' ou l'un de {sorted(RENDERERS)}, reçu {language!r}.",
            )
        )
    if tool in _NOT_DATA:
        raise InvalidInput(
            _say(
                lang,
                f"{tool} does not fetch data, so there is nothing to reproduce.",
                f"{tool} ne récupère pas de données ; il n'y a donc rien à reproduire.",
            )
        )
    if tool in _DOCUMENTS:
        raise InvalidInput(
            _say(
                lang,
                f"{tool} returns documents or text, not data, so reproduce_code writes no "
                "script for it; cite the links it returns instead.",
                f"{tool} renvoie des documents ou du texte, pas des données ; reproduce_code "
                "n'écrit donc pas de script. Citez plutôt les liens qu'il renvoie.",
            )
        )
    if tool.startswith(_BULK_FILE_PREFIXES):
        raise InvalidInput(
            _say(
                lang,
                f"{tool} answers from whole bulk files (tens to hundreds of MB), so "
                "reproduce_code writes no script for it; download the files named in the "
                "result's provenance and read them in your own tools.",
                f"{tool} répond à partir de fichiers complets en bloc ; reproduce_code n'écrit "
                "donc pas de script (ils pèsent des dizaines, voire des centaines de Mo). "
                "Téléchargez les fichiers nommés dans la provenance du résultat et lisez-les "
                "avec vos propres outils.",
            )
        )
    if tool.startswith(_MATCHED_FILE_PREFIXES):
        raise InvalidInput(
            _say(
                lang,
                f"{tool} reads one whole file and does its own matching over it, so "
                "reproduce_code writes no script for it; download the file named in the "
                "result's provenance and read it in your own tools.",
                f"{tool} lit un seul fichier complet et y fait sa propre comparaison ; "
                "reproduce_code n'écrit donc pas de script. Téléchargez le fichier nommé dans "
                "la provenance du résultat et lisez-le avec vos propres outils.",
            )
        )
    arguments, mapped = await _as_the_tool_reads(tool, arguments)
    try:
        spec = await _spec(tool, _Arguments(arguments), lang)
    except MissingArgument as exc:
        raise InvalidInput(
            _say(
                lang,
                f"{tool} is missing the argument {exc.args[0]!r}.",
                f"Il manque l'argument {exc.args[0]!r} à {tool}.",
            )
        ) from exc
    except KeyError as exc:
        # Not an argument (those raise MissingArgument): the source's response changed shape.
        field = exc.args[0] if exc.args else "?"
        raise UpstreamError(
            _say(
                lang,
                f"The source's response for {tool} has no field {field!r}.",
                f"La réponse de la source pour {tool} n'a pas de champ {field!r}.",
            )
        ) from exc
    except (InvalidInput, NotFound, UpstreamError, UpstreamUnavailable, DataLocked):
        raise
    except (TypeError, ValueError) as exc:
        # A malformed argument (a vector id "abc", a limit "ten") would
        # otherwise surface as a bare Python error.
        raise InvalidInput(
            _say(
                lang,
                f"{tool} got an argument it cannot use: {exc}",
                f"{tool} a reçu un argument inutilisable : {exc}",
            )
        ) from exc

    notes = list(spec.notes)
    if summary:
        spec.summary = True
        no_summary = [
            name
            for name in requested
            if name not in SUMMARY_LANGUAGES and name in spec.languages and spec.kind != "none"
        ]
        requested = [name for name in requested if name not in no_summary]
        if no_summary:
            notes.append(
                f"No {', '.join(no_summary)} script: the summary printout is written in R and "
                "Python only; ask without summary for them."
            )
    scripts, skipped = render_scripts(spec, tool, requested)
    if skipped and spec.kind not in ("none",):
        # SAS reads fewer sources than the others, so its reason is its own.
        if "sas" in skipped:
            skipped.remove("sas")
            notes.append(
                "No sas script: SAS reads delimited text, ZIP and Excel downloads only, and "
                "cannot repeat steps written for other languages."
            )
        for name, why in (
            (
                "spss",
                (
                    "SPSS and PSPP syntax reads comma, semicolon or tab files in UTF-8, ZIP "
                    "downloads and Excel (SPSS only), with no request body or headers"
                ),
            ),
            (
                "matlab",
                (
                    "the MATLAB and Octave script reads delimited text, ZIP and simple JSON "
                    "downloads, with no request body or headers"
                ),
            ),
        ):
            if name in skipped:
                skipped.remove(name)
                notes.append(f"No {name} script: {why}.")
        reason = {
            "html_table": "Julia has no maintained HTML table reader",
            "feed": "Julia has no maintained RSS/Atom reader",
        }.get(spec.kind, "this language cannot read the source")
        if skipped == ["excel"]:
            reason = (
                "Power Query cannot repeat this source's steps (they run in Python or R in "
                "the other scripts, or the download is not a table)"
            )
        if skipped:
            notes.append(f"No {', '.join(skipped)} script: {reason}.")
    if spec.kind == "zip":
        notes.append("The script unzips the archive; pick the data file inside it.")
    return ReproductionCode(
        tool=tool,
        scripts=scripts,
        source_url=spec.url,
        method=spec.method,
        notes=[*(french.note(text, lang) for text in notes), *(m.note(lang) for m in mapped)],
        provenance=make_provenance(
            source="maplestats-reproduce",
            url=spec.url or "about:blank",
            cached=False,
            schema_name="reproduce.ReproductionCode",
            lang=lang,
        ),
    )
