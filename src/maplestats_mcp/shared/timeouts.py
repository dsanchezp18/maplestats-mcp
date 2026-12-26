"""Server-wide cap on how long one tool call may run."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import anyio
from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext

from maplestats_mcp.shared import upstream_wait
from maplestats_mcp.shared.errors import InvalidInput, UpstreamUnavailable
from maplestats_mcp.shared.i18n import pick

logger = logging.getLogger(__name__)

# A call slower than this is logged with its tool name and time. On 2026-12-04 two
# calls hung for about 10 minutes on the hosted server and its logs held nothing
# but health checks, so nothing said which tool or how long.
SLOW_CALL_SECONDS = 60.0


class ToolTimeoutMiddleware(Middleware):
    """Fail a tool call that runs past `seconds` instead of letting it hang.

    Applied once here rather than as `timeout=` on each of the 350+ @tool
    decorators. The error names the tool so the client can retry or narrow
    the request.
    """

    def __init__(self, seconds: float) -> None:
        self.seconds = seconds

    async def on_call_tool(self, context: MiddlewareContext, call_next: CallNext) -> Any:
        params = context.message
        name = getattr(params, "name", "tool")
        arguments = getattr(params, "arguments", None) or {}
        # The call_tool meta-tool wraps the real tool; name that one.
        if name == "call_tool" and isinstance(arguments, dict):
            name = arguments.get("name", name)
        # A cancel scope rather than fail_after: only this deadline setting
        # cancelled_caught, so a TimeoutError the tool raised itself (an
        # upstream wait giving up) is not mistaken for the deadline running out.
        scope = anyio.CancelScope(deadline=anyio.current_time() + self.seconds)
        # call_tool runs its target through this middleware again: the outer call's
        # state is kept, so the deadline that fires first (the outer one) sees the
        # inner call's requests.
        state = upstream_wait.current.get()
        token = None
        if state is None:
            state = upstream_wait.UpstreamWait()
            token = upstream_wait.current.set(state)
        # Read just before the deadline: once cancelled, the requests unwind.
        at_deadline: list[tuple[bool, bool]] = []
        loop = asyncio.get_running_loop()
        watch = loop.call_later(
            max(self.seconds - 0.05, 0),
            lambda: at_deadline.append((state.on_shared > 0, state.waiting())),
        )
        started = time.monotonic()
        try:
            with scope:
                return await call_next(context)
        finally:
            took = time.monotonic() - started
            if took >= SLOW_CALL_SECONDS:
                logger.warning("slow tool call: %s took %.0f s", name, took)
            watch.cancel()
            if token is not None:
                upstream_wait.current.reset(token)
        inner = arguments.get("arguments") if isinstance(arguments, dict) else None
        used = inner if isinstance(inner, dict) else arguments
        lang = used.get("lang") if isinstance(used, dict) else None
        on_shared, waiting = at_deadline[0] if at_deadline else (False, False)
        if on_shared:
            message = pick(
                str(lang or "en"),
                f"{name} did not finish within {self.seconds:.0f} s: the server is still "
                "fetching or preparing the data it needs, and that work goes on. Fix: make the "
                "same call again in about a minute.",
                f"{name} ne s'est pas terminé en {self.seconds:.0f} s : le serveur est encore en "
                "train de récupérer ou de préparer les données nécessaires, et ce travail se "
                "poursuit. Solution : refaites le même appel dans environ une minute.",
            )
            raise ToolError(message) from UpstreamUnavailable(message)
        if waiting:
            message = pick(
                str(lang or "en"),
                f"{name} did not finish within {self.seconds:.0f} s; the upstream source is "
                "slow or unreachable. Try again, or narrow the request.",
                f"{name} ne s'est pas terminé en {self.seconds:.0f} s ; la source amont est "
                "lente ou inaccessible. Réessayez, ou restreignez la requête.",
            )
            # Coded [upstream_unavailable] (retry later), as a request timeout is.
            raise ToolError(message) from UpstreamUnavailable(message)
        message = pick(
            str(lang or "en"),
            f"{name} did not finish within {self.seconds:.0f} s while computing the result "
            "(no request to the source was pending). Fix: narrow the request (fewer "
            "variables, a filter, a shorter period); retrying it unchanged will time out "
            "again.",
            f"{name} ne s'est pas terminé en {self.seconds:.0f} s pendant le calcul du "
            "résultat (aucune requête à la source en cours). Correctif : restreignez la "
            "requête (moins de variables, un filtre, une période plus courte) ; la relancer "
            "telle quelle expirera de nouveau.",
        )
        # Not the source: InvalidInput's code tells the caller to change the request.
        raise ToolError(message) from InvalidInput(message)
