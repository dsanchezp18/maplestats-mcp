"""reproduce_code's spss and matlab scripts, run on the free engines.

GNU PSPP and GNU Octave run each script against a local file (file://), so no
publisher is contacted. They skip without the engine; CI's free-engines job
installs both and sets MAPLE_REQUIRE_FREE_ENGINES=1 (conftest.py).
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from maplestats_mcp.modules.reproduce.matlab import render_matlab
from maplestats_mcp.modules.reproduce.spec import Filter, Spec
from maplestats_mcp.modules.reproduce.spss import render_spss

# A quoted delimiter and quote, an accent, a code with a leading zero, an empty
# number, and one row the filter drops.
_CSV = 'GEO,Code,Value\n"Québec, ""QC""",01,1.5\nCanada,02,\nAlberta,03,4\n'
_EXPECTED = [('Québec, "QC"', "01", 1.5), ("Canada", "02", None)]


@pytest.mark.free_engines
@pytest.mark.parametrize("engine", ["pspp", "octave"])
def test_script_keeps_the_rows_codes_and_numbers(engine, tmp_path: Path):
    binary = shutil.which(engine)
    if binary is None:
        pytest.skip(f"{engine} is not installed")
    (tmp_path / "source.csv").write_text(_CSV, encoding="utf-8")
    spec = Spec(
        kind="csv",
        url=(tmp_path / "source.csv").as_uri(),
        file_name="a.csv",
        method="test",
        filters=[Filter("in", ["GEO"], ['québec, "qc"', "canada"])],
    )
    rendered = (render_spss if engine == "pspp" else render_matlab)(spec, "t")
    assert rendered is not None
    if engine == "pspp":
        script, command = tmp_path / "run.sps", [binary, "run.sps", "-O", "format=txt"]
        ending = "SAVE TRANSLATE /OUTFILE='out.csv' /TYPE=CSV /REPLACE /FIELDNAMES.\n"
    else:
        script, command = tmp_path / "run.m", [binary, "--no-gui", "--quiet", "run.m"]
        ending = (
            "out = fopen('out.csv', 'w');\nfprintf(out, 'geo,code,value\\n');\n"
            "for i = 1:numel(data.geo)\n"
            "  number = '';\n"
            "  if ~isnan(data.value(i))\n    number = sprintf('%g', data.value(i));\n  end\n"
            "  fprintf(out, '\"%s\",%s,%s\\n', strrep(data.geo{i}, '\"', '\"\"'), "
            "data.code{i}, number);\n"
            "end\nfclose(out);\n"
        )
    script.write_text(rendered[0] + ending, encoding="utf-8")
    result = subprocess.run(
        command, cwd=tmp_path, capture_output=True, text=True, timeout=600, check=False
    )
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]
    import csv

    with (tmp_path / "out.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    got = [
        (row["geo"], row["code"], float(row["value"]) if row["value"].strip() else None)
        for row in rows
    ]
    assert got == _EXPECTED
