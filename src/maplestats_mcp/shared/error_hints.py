"""Every failed tool call says what to do next, not only what went wrong.

A message such as "No match found: getCubeMetadata: ..." tells an agent the
call failed but not how to recover, and in CanData's public GTA benchmark
(2026-10-22) agents given bare errors declined questions they could have
answered. Modules write their own fix where they know one (WDS names the
member or the table to look up); this middleware adds a generic one, by
error class, to any error that has none, for every tool and for calls made
through call_tool.

The error keeps its class: it is re-raised as a subclass of both the
original class and fastmcp's ToolError (only a ToolError raised outside a
tool body becomes an isError result rather than an internal error), so
logging and usage counting still see NotFound, UpstreamUnavailable and so on.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

import httpx
from fastmcp.exceptions import NotFoundError, ToolError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext

from maplestats_mcp.shared.breaker import CircuitOpen
from maplestats_mcp.shared.errors import (
    CloudflareChallenge,
    DataLocked,
    InvalidInput,
    ModuleUnavailable,
    NotFound,
    TooLarge,
    UpstreamError,
    UpstreamUnavailable,
)
from maplestats_mcp.shared.i18n import french_spacing, normalize_lang
from maplestats_mcp.shared.validation import argument_error_code, call_arguments

# Already carries a next step: a module's own fix, or this middleware's on an
# inner call (call_tool runs its target through the middleware again).
_MARKERS = ("Fix:", "Solution :", "Solution :")

# Most specific first: DataLocked, CloudflareChallenge and CircuitOpen before UpstreamUnavailable,
# their base, and TooLarge before UpstreamError.
_HINTS: tuple[tuple[type[BaseException], str, str], ...] = (
    (
        DataLocked,
        (
            "Fix: retry after 8:30 a.m. Eastern, when StatCan's daily update ends; until then "
            "say the data are temporarily locked rather than answering from memory."
        ),
        (
            "Solution : réessayez après 8 h 30 (heure de l'Est), à la fin de la mise à jour "
            "quotidienne de Statistique Canada ; d'ici là, dites que les données sont "
            "verrouillées plutôt que de répondre de mémoire."
        ),
    ),
    (
        # A challenge is a policy block, not a blip: "retry in a minute" would
        # send the caller into a loop (StatCan's www150, 2026-11-17). shared/http.py's own
        # message already carries a fuller fix naming the sources that still work; this covers
        # a challenge raised with a message that has none.
        CloudflareChallenge,
        (
            "Fix: do not retry; the publisher's host is challenging automated clients, which "
            "a retry in a minute does not clear. Say the source is blocking automated access and "
            "why, name another source for the same data if search_tools or plan_query lists "
            "one, and do not answer from memory."
        ),
        (
            "Solution : ne réessayez pas ; l'hôte de l'éditeur bloque les clients automatisés, "
            "qu'un nouvel essai dans une minute ne règle pas. Dites que la source bloque "
            "l'accès automatisé et pourquoi, nommez une autre source pour les mêmes données si "
            "search_tools ou plan_query en liste une, et ne répondez pas de mémoire."
        ),
    ),
    (
        # A breaker refusal is MapleStats pausing one host, not an outage of MapleStats and not
        # necessarily of the source (the 2026-12-09 WDS pause read as MapleStats being down).
        CircuitOpen,
        (
            "Fix: MapleStats itself is up; only this source is paused after repeated failures. "
            "Wait until the time named above, then retry once; docs://status lists every paused "
            "source, and statcan_check_access reports StatCan's. If it is still paused, say the "
            "source is temporarily paused. Do not answer from memory."
        ),
        (
            "Solution : MapleStats fonctionne ; seule cette source est suspendue après des échecs "
            "répétés. Attendez l'heure indiquée ci-dessus, puis réessayez une fois ; docs://status "
            "liste les sources suspendues et statcan_check_access celles de Statistique Canada. "
            "Si elle est toujours suspendue, dites que la source est temporairement suspendue. "
            "Ne répondez pas de mémoire."
        ),
    ),
    (
        UpstreamUnavailable,
        (
            "Fix: the source is down or slow. Retry once in a minute; if it still fails, say the "
            "source is unavailable. Do not answer from memory."
        ),
        (
            "Solution : la source est hors service ou lente. Réessayez une fois dans une minute ; "
            "si l'échec persiste, dites que la source est indisponible. Ne répondez pas de mémoire."
        ),
    ),
    (
        InvalidInput,
        (
            "Fix: correct the argument named above. search_tools with detail='full' returns this "
            "tool's input schema with the accepted values, and plan_query suggests the arguments "
            "for a question."
        ),
        (
            "Solution : corrigez l'argument nommé ci-dessus. search_tools avec detail='full' "
            "renvoie le schéma d'entrée de cet outil avec les valeurs acceptées, et plan_query "
            "propose les arguments d'une question."
        ),
    ),
    (
        NotFound,
        (
            "Fix: check the identifier with the source's search or list tool (search_tools finds "
            "it), or widen the query. If the data do not exist, say so; do not estimate them."
        ),
        (
            "Solution : vérifiez l'identifiant avec l'outil de recherche ou de liste de la source "
            "(search_tools le trouve), ou élargissez la requête. Si les données n'existent pas, "
            "dites-le ; ne les estimez pas."
        ),
    ),
    (
        TooLarge,
        (
            "Fix: do not retry; the file is over this reader's size limit every time. Give the "
            "user the link to download it, or use a tool that queries the source's rows if "
            "search_tools lists one."
        ),
        (
            "Solution : ne réessayez pas ; le fichier dépasse chaque fois la limite de taille de "
            "ce lecteur. Donnez à l'utilisateur le lien pour le télécharger, ou utilisez un outil "
            "qui interroge les lignes de la source si search_tools en liste un."
        ),
    ),
    (
        UpstreamError,
        (
            "Fix: retry once. If it fails again, find another tool for the same data with "
            "search_tools, or say the source answered with an error."
        ),
        (
            "Solution : réessayez une fois. En cas de nouvel échec, cherchez un autre outil pour "
            "les mêmes données avec search_tools, ou dites que la source a renvoyé une erreur."
        ),
    ),
    (
        NotFoundError,
        (
            "Fix: call search_tools with a plain-language description of the data, and use a "
            "tool name it returns."
        ),
        (
            "Solution : appelez search_tools avec une description des données en langage courant, "
            "et utilisez un nom d'outil qu'il renvoie."
        ),
    ),
)

_FALLBACK = (
    (
        "Fix: retry once with the same arguments. If it fails again, find another tool for the "
        "same data with search_tools, or report the failure. Do not answer from memory."
    ),
    (
        "Solution : réessayez une fois avec les mêmes arguments. En cas de nouvel échec, cherchez "
        "un autre outil pour les mêmes données avec search_tools, ou signalez l'échec. Ne répondez "
        "pas de mémoire."
    ),
)

_HINTED: dict[type[BaseException], type[BaseException]] = {}


def _chain(exc: BaseException) -> list[BaseException]:
    """`exc` and its causes: FastMCP wraps a tool's own error in a ToolError."""
    found: list[BaseException] = []
    current: BaseException | None = exc
    while current is not None and current not in found and len(found) < 8:
        found.append(current)
        current = current.__cause__ or current.__context__
    return found


_HTTP_5XX = re.compile(r"HTTP 5\d\d")


def _server_error(chain: list[BaseException]) -> bool:
    """True when an UpstreamError reports an HTTP 5xx: an outage, not a changed answer.

    About 80 call sites raise a 5xx as a plain UpstreamError ("returned HTTP 500"). Coded
    as upstream_error, Borealis's 500s of 2026-11-05 told agents the source had answered
    with an error and failed the live smoke run as a regression; the publisher's server
    was down, which is what upstream_unavailable says. Read from the httpx cause when it
    is chained, else from the message (the rule scripts/_smoke_common.py applies).
    """
    if not any(isinstance(item, UpstreamError) for item in chain):
        return False
    return any(
        (isinstance(item, httpx.HTTPStatusError) and item.response.status_code >= 500)
        or (isinstance(item, UpstreamError) and _HTTP_5XX.search(str(item)) is not None)
        for item in chain
    )


def _effective(cls: type[BaseException], chain: list[BaseException]) -> type[BaseException]:
    """The class to code and hint by: UpstreamUnavailable for an UpstreamError that is a 5xx."""
    if cls is UpstreamError and _server_error(chain):
        return UpstreamUnavailable
    return cls


def _transport_class(exc: BaseException) -> type[BaseException] | None:
    """The typed class for an httpx error a module let through bare, else None.

    Many clients call get_raw/api_get without wrapping it, so once the retries are used up
    a timeout or an HTTP 503 arrives here as httpx's own error; coded "error", it told the
    agent nothing about the source being down and /stats did not count it as an outage.
    """
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        return UpstreamUnavailable if status >= 500 or status == 429 else UpstreamError
    if isinstance(exc, httpx.TransportError):
        return UpstreamUnavailable
    if isinstance(exc, httpx.DecodingError):
        return UpstreamError
    return None


def _deciding_class(
    classes: Sequence[type[BaseException]], chain: list[BaseException]
) -> type[BaseException] | None:
    """The class of the outermost error in `chain` that `classes` knows, most specific first.

    Walking the chain before the classes matters: an InvalidInput raised inside
    `except UpstreamUnavailable:` carries the outage as its context, and checking
    the classes first coded it upstream_unavailable with a retry hint. Only an
    outer error none of `classes` knows (FastMCP's ToolError wrapper) defers to
    its causes.
    """
    for item in chain:
        for cls in classes:
            if isinstance(item, cls):
                return cls
        transport = _transport_class(item)
        if transport is not None:
            return transport
    return None


def hint_for(exc: BaseException, lang: str) -> str:
    french = normalize_lang(lang) == "fr"
    chain = _chain(exc)
    cls = _deciding_class([c for c, _, _ in _HINTS], chain)
    if cls is not None:
        target = _effective(cls, chain)
        en, fr = next((e, f) for c, e, f in _HINTS if c is target)
        return french_spacing(fr) if french else en
    return french_spacing(_FALLBACK[1]) if french else _FALLBACK[0]


# A stable, machine-readable code for each error class, first in the message: an agent can
# branch on "[not_found]" without parsing the sentence, and MCP clients show the text.
# Most specific first, as in _HINTS.
_CODES: tuple[tuple[type[BaseException], str], ...] = (
    # Raised while handling the NotFoundError it replaces, which stays in the chain as
    # its suppressed context; being the outer error, it decides (_deciding_class).
    (ModuleUnavailable, "module_unavailable"),
    (DataLocked, "data_locked"),
    # CircuitOpen is an UpstreamUnavailable: first, so a paused host has its own code.
    (CircuitOpen, "upstream_paused"),
    (UpstreamUnavailable, "upstream_unavailable"),
    (InvalidInput, "invalid_input"),
    (NotFound, "not_found"),
    (TooLarge, "too_large"),
    (UpstreamError, "upstream_error"),
    (NotFoundError, "unknown_tool"),
)


# Every code error_code can return: a fixed vocabulary, so a counter can store a
# code without ever storing text a caller typed.
ERROR_CODES = frozenset(code for _, code in _CODES) | {"error"}


def error_code(exc: BaseException) -> str:
    chain = _chain(exc)
    cls = _deciding_class([c for c, _ in _CODES], chain)
    if cls is not None:
        target = _effective(cls, chain)
        return next(code for c, code in _CODES if c is target)
    # A pydantic error not yet re-raised by ValidationErrorMiddleware (usage counting
    # runs inside it): coded as that middleware will code it.
    return argument_error_code(exc) or "error"


def with_hint(exc: BaseException, lang: str) -> BaseException | None:
    """`exc` again with its code first and a next step last, or None when it has both.

    call_tool runs its target through this middleware a second time; the code and the fix
    are each added once.
    """
    message = str(exc).strip()
    coded = message.startswith("[")
    hinted = any(marker in message for marker in _MARKERS)
    if coded and hinted:
        return None
    text = message if hinted else f"{message} {hint_for(exc, lang)}"
    text = text if coded else f"[{error_code(exc)}] {text}"
    cls = type(exc)
    if isinstance(exc, ToolError):
        return cls(text)
    hinted = _HINTED.get(cls)
    if hinted is None:
        hinted = type(cls.__name__, (ToolError, cls), {"__module__": cls.__module__})
        _HINTED[cls] = hinted
    return hinted(text)


class ErrorHintMiddleware(Middleware):
    """Put a code first and a suggested fix last on every tool error, each once."""

    async def on_call_tool(self, context: MiddlewareContext, call_next: CallNext) -> Any:
        try:
            return await call_next(context)
        except Exception as exc:
            _, arguments = call_arguments(context)
            hinted = with_hint(exc, str(arguments.get("lang", "en")))
            if hinted is None:
                raise
            raise hinted from exc
