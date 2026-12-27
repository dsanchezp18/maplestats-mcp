"""Server stability guards: tool timeouts and what gets imported at startup."""

from __future__ import annotations

import subprocess
import sys


def test_version_flag_exits_without_starting_a_server():
    from maplestats_mcp import __version__

    # stdin is closed: a stdio server started by mistake would exit with an error, not print.
    result = subprocess.run(
        [sys.executable, "-m", "maplestats_mcp", "--version"],
        check=False,
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr[-300:]
    assert result.stdout.strip() == __version__


def test_startup_does_not_import_module_tests():
    # A fresh interpreter: pytest itself has already imported the test modules here.
    probe = (
        "import sys, maplestats_mcp.server; "
        "print(sorted(n for n in sys.modules if '__tests__' in n or n == 'pytest'))"
    )
    output = subprocess.run(
        [sys.executable, "-c", probe], capture_output=True, text=True, check=True, timeout=120
    ).stdout.strip()
    assert output == "[]", f"server startup imported test code: {output[:300]}"


def test_tabulation_prints_nothing_to_stdout(tmp_path, capfd):
    # Over stdio, any stdout write corrupts the MCP stream.
    from maplestats_mcp.modules.statcan.pumf import tabulate
    from maplestats_mcp.modules.statcan.pumf.schemas import PumfVariable

    data = tmp_path / "data.csv"
    data.write_text("PROV,WT\n" + "48,1\n" * 200_000)
    columns = {n: PumfVariable(name=n, values=[]) for n in ("PROV", "WT")}
    tabulate._run_query(
        tabulate.DataSource(data, False, columns), ["PROV"], ["WT"], "total", None, {}
    )
    assert capfd.readouterr().out == ""
