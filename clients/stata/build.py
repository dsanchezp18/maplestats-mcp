# ============================================================
# Build maplestats_<version>.jar
# Author: Daniel Sanchez
# Purpose: Compile java/ into the jar that maplestats.ado calls, with a hash of
#          the sources in its manifest, so that --check can tell a stale jar.
# Inputs:  java/**/*.java and java/rules.json (see rules.py) and java/pumf.json,
#          the catalogue of microdata files; Stata's sfi-api.jar
#          and JDK, found under STATA_DIR (the folder Stata is installed in)
# Outputs: maplestats_<version>.jar, in place of an older one
# ============================================================

# %% 0. Setup
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).parent
MANIFEST = "META-INF/MANIFEST.MF"
RESOURCES = [HERE / "java" / "rules.json", HERE / "java" / "pumf.json"]
sources = sorted((HERE / "java").rglob("*.java"))

# Stata keeps a jar open once a command has used it, so an update needs a new name.
client = next(source for source in sources if source.name == "Client.java")
version = re.search(r'VERSION = "([0-9.]+)"', client.read_text(encoding="utf-8"))[1]
JAR = HERE / f"maplestats_{version.replace('.', '_')}.jar"

# %% 1. Hash the sources, whatever their line endings
digest = hashlib.sha256()
for source in [*sources, *RESOURCES]:
    digest.update(source.name.encode() + b"\0" + source.read_bytes().replace(b"\r\n", b"\n"))
source_line = f"Source-Hash: {digest.hexdigest()[:40]}"

if "--check" in sys.argv:
    if not JAR.exists():
        sys.exit(f"No {JAR.name}: run clients/stata/build.py")
    with zipfile.ZipFile(JAR) as jar:
        fresh = source_line in jar.read(MANIFEST).decode().splitlines()
    sys.exit(None if fresh else f"{JAR.name} is older than java/: run clients/stata/build.py")

# %% 2. Compile for Java 11, the oldest version with java.net.http
stata = Path(os.environ["STATA_DIR"])
javac = next(stata.glob("utilities/java/*/*/bin/javac*"))
api = stata / "utilities" / "jar" / "sfi-api.jar"
with tempfile.TemporaryDirectory() as folder:
    options = ["--release", "11", "-Xlint:all", "-encoding", "UTF-8", "-cp", str(api)]
    subprocess.run([javac, *options, "-d", folder, *sources], check=True)

    for old in HERE.glob("maplestats*.jar"):
        old.unlink()

    # %% 3. Write the jar with fixed dates, so the same sources give the same bytes
    with zipfile.ZipFile(JAR, "w", zipfile.ZIP_DEFLATED) as jar:
        jar.writestr(zipfile.ZipInfo(MANIFEST), f"Manifest-Version: 1.0\n{source_line}\n\n")
        contents = {
            compiled.relative_to(folder).as_posix(): compiled.read_bytes()
            for compiled in sorted(Path(folder).rglob("*.class"))
        }
        for resource in RESOURCES:
            contents[resource.name] = resource.read_bytes().replace(b"\r\n", b"\n")
        for name, content in contents.items():
            entry = zipfile.ZipInfo(name)
            entry.compress_type = zipfile.ZIP_DEFLATED
            jar.writestr(entry, content)
