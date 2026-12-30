# ============================================================
# Zip the files of an SSC submission
# Author: Daniel Sanchez
# Purpose: Collect the files maplestats.pkg installs into one flat zip to email
#          to the SSC maintainer, who writes his own .pkg file.
# Inputs:  maplestats.pkg and the files its "f" lines name
# Outputs: dist/maplestats_ssc.zip
# ============================================================

# %% 0. Setup
import zipfile
from pathlib import Path

HERE = Path(__file__).parent
ZIP = HERE / "dist" / "maplestats_ssc.zip"

# %% 1. Read the file list
lines = (HERE / "maplestats.pkg").read_text(encoding="utf-8").splitlines()
files = [line.split()[1] for line in lines if line.startswith("f ")]

# %% 2. Write the zip
ZIP.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as archive:
    for name in files:
        archive.write(HERE / name, name)
