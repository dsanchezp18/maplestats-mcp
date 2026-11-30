"""Fetch the Maple Test archive (every answer, the judge's cache) into tests/maple_test/.

The run files are a release asset, not part of the repository
(tests/maple_test/archive.py says why and what it holds). This downloads the
archive, checks it against the SHA-256 pinned in that module, and unpacks it to
the paths the harness reads. Nothing is unpacked when the checksum differs.

    uv run python scripts/fetch_maple_test_archive.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.maple_test import archive

if __name__ == "__main__":
    sys.argv = [sys.argv[0], "fetch"]
    raise SystemExit(archive.main())
