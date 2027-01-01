# ============================================================
# Run the package's checks in Stata
# Author: Daniel Sanchez
# Purpose: Start a replay server for each do-file, run them at the same time in
#          batch mode, and print the log of one that fails
# Inputs:  The package folder; STATA_DIR, the folder Stata is installed in
# Outputs: Exit code 0 when every check passed
# ============================================================

# %% 0. Setup
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import replay_server

TESTS = ("test_maplestats.do", "test_tables.do")
batch = "/e" if os.name == "nt" else "-b"
pattern = "Stata*-64.exe" if os.name == "nt" else "stata-*"
stata = next(Path(os.environ["STATA_DIR"]).glob(pattern))

# %% 1. Run each do-file in a folder of its own
folders = [tempfile.TemporaryDirectory(ignore_cleanup_errors=True) for _ in TESTS]
runs = []
for test, folder in zip(TESTS, folders, strict=True):
    here = Path(folder.name)
    plus = here / "plus"
    plus.mkdir()
    path = Path(__file__).with_name(test)
    url = f"http://127.0.0.1:{replay_server.start().server_address[1]}/mcp"
    package = path.parents[1].as_posix()

    # Batch Stata names its log after the command line, so keep that to one bare name.
    arguments = f'"{package}" "{url}" "{plus.as_posix()}"'
    (here / "run.do").write_text(f'do "{path.as_posix()}" {arguments}\n', encoding="utf-8")
    command = [str(stata), batch, "do", "run.do"]
    runs.append(subprocess.Popen(command, cwd=here, env=os.environ | {"MAPLESTATS_DIRECT": "off"}))

# %% 2. Report
verdicts = []
for test, folder, run in zip(TESTS, folders, runs, strict=True):
    try:
        run.wait(timeout=90)
        note = ""
    except subprocess.TimeoutExpired:
        run.kill()
        run.wait()
        note = " (stopped after 90 seconds)"
    log = (Path(folder.name) / "run.log").read_text(encoding="utf-8")
    passed = "\nALL CHECKS PASSED" in log
    if not passed or "--log" in sys.argv:
        print(log)
    verdicts.append(f"{test}: Stata checks {'passed' if passed else 'FAILED'}{note}")
    folder.cleanup()

# Together and last, so that one log does not hide the other file's failure.
print("\n".join(verdicts))
sys.exit(any("FAILED" in verdict for verdict in verdicts))
