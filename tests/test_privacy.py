"""The server keeps what people ask out of its own logs."""

from __future__ import annotations

import logging


def test_http_client_logs_stay_quiet() -> None:
    """httpx logs each upstream URL, with its query string, at INFO; the entrypoint mutes that."""
    import maplestats_mcp.__main__  # noqa: F401  (importing it configures logging)

    for name in ("httpx", "httpcore"):
        assert logging.getLogger(name).getEffectiveLevel() >= logging.WARNING, name


# FastMCP logs each failure from the module that handles it: tool calls and
# resource reads from server.server, a failed prompt render from
# prompts.function_prompt. A logger's filter only sees records logged on that
# logger itself, so each one needs the scrubbing filter.
_FASTMCP_LOGGERS = ("fastmcp.server.server", "fastmcp.prompts.function_prompt")


def test_the_scrubbing_filter_sits_on_each_logger_fastmcp_reports_failures_from():
    from maplestats_mcp.shared.private_logs import PrivateToolLogs, configure_private_logs

    configure_private_logs()
    configure_private_logs()
    for name in _FASTMCP_LOGGERS:
        filters = logging.getLogger(name).filters
        assert sum(isinstance(f, PrivateToolLogs) for f in filters) == 1, name


def test_unexpected_exception_text_is_not_logged(caplog):
    from maplestats_mcp.shared.private_logs import configure_private_logs

    configure_private_logs()
    logger = logging.getLogger("fastmcp.server.server")
    with caplog.at_level(logging.ERROR, logger=logger.name):
        try:
            raise RuntimeError("private_exception_marker")
        except RuntimeError:
            logger.exception("Error calling tool 'private_tool_marker'")
    assert "private" not in caplog.text
    assert "RuntimeError" in caplog.text
