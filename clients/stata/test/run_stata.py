# ============================================================
# Run test_maplestats.do in Stata
# Author: Daniel Sanchez
# Purpose: Start the replay server, run the do-file in batch mode against it,
#          and print the log when a check fails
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

TEST = Path(__file__).with_name("test_maplestats.do")
batch = "/e" if os.name == "nt" else "-b"
pattern = "Stata*-64.exe" if os.name == "nt" else "stata-*"
stata = next(Path(os.environ["STATA_DIR"]).glob(pattern))
address = replay_server.start().server_address

# %% 1. Run Stata in a folder of its own
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
    plus = Path(folder) / "plus"
    plus.mkdir()
    url = f"http://127.0.0.1:{address[1]}/mcp"
    package = TEST.parents[1].as_posix()

    # Batch Stata names its log after the command line, so keep that to one bare name.
    arguments = f'"{package}" "{url}" "{plus.as_posix()}"'
    (Path(folder) / "run.do").write_text(f'do "{TEST.as_posix()}" {arguments}\n', encoding="utf-8")
    command = [str(stata), batch, "do", "run.do"]
    subprocess.run(command, cwd=folder, timeout=90, check=False)
    log = (Path(folder) / "run.log").read_text(encoding="utf-8")

# %% 2. Report
passed = "\nALL CHECKS PASSED" in log
if not passed or "--log" in sys.argv:
    print(log)
print("Stata checks passed" if passed else "Stata checks FAILED")
sys.exit(not passed)
