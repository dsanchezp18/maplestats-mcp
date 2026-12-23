# ============================================================
# Build maplestats.jar
# Author: Daniel Sanchez
# Purpose: Compile java/ into the jar that maplestats.ado calls, with a hash of
#          the sources in its manifest, so that --check can tell a stale jar.
# Inputs:  java/**/*.java; Stata's sfi-api.jar and JDK, found under STATA_DIR
#          (the folder Stata is installed in)
# Outputs: maplestats.jar
# ============================================================

# %% 0. Setup
import hashlib
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).parent
JAR = HERE / "maplestats.jar"
MANIFEST = "META-INF/MANIFEST.MF"
sources = sorted((HERE / "java").rglob("*.java"))

# %% 1. Hash the sources, whatever their line endings
digest = hashlib.sha256()
for source in sources:
    digest.update(source.name.encode() + b"\0" + source.read_bytes().replace(b"\r\n", b"\n"))
source_line = f"Source-Hash: {digest.hexdigest()[:40]}"

if "--check" in sys.argv:
    with zipfile.ZipFile(JAR) as jar:
        fresh = source_line in jar.read(MANIFEST).decode().splitlines()
    sys.exit(None if fresh else "maplestats.jar is older than java/: run clients/stata/build.py")

# %% 2. Compile for Java 11, the oldest version with java.net.http
stata = Path(os.environ["STATA_DIR"])
javac = next(stata.glob("utilities/java/*/*/bin/javac*"))
api = stata / "utilities" / "jar" / "sfi-api.jar"
with tempfile.TemporaryDirectory() as folder:
    options = ["--release", "11", "-Xlint:all", "-encoding", "UTF-8", "-cp", str(api)]
    subprocess.run([javac, *options, "-d", folder, *sources], check=True)

    # %% 3. Write the jar with fixed dates, so the same sources give the same bytes
    with zipfile.ZipFile(JAR, "w", zipfile.ZIP_DEFLATED) as jar:
        jar.writestr(zipfile.ZipInfo(MANIFEST), f"Manifest-Version: 1.0\n{source_line}\n\n")
        for compiled in sorted(Path(folder).rglob("*.class")):
            entry = zipfile.ZipInfo(compiled.relative_to(folder).as_posix())
            entry.compress_type = zipfile.ZIP_DEFLATED
            jar.writestr(entry, compiled.read_bytes())
