"""The Maple Test archive: every answer, kept as a release asset, not in the repository.

The run files (one JSON line per answer, graded and set aside alike), the LLM judge's
cache, the v4 review queue and the relay logs were 15 MB of the repository's 60 MB of
tracked files (2026-11-28). They are evidence, not code: nothing in the test suite
reads them, and they only grow. They now live in one archive attached to a GitHub
release, with its SHA-256 pinned below, and unpack to the paths they always had
(gitignored), so every command in the README works after one fetch:

    uv run python scripts/fetch_maple_test_archive.py

What stays in the repository: the harness, the answer keys, the overrides, the
citation cache, the replay fixtures, the reports (results*.md) and the graded results
(results*.json). The results stay because today's grader does not rebuild them byte
for byte: the keys are rebuilt as Statistics Canada revises, and the report gained
sections after each was published, so each file is the record of its published table.

Adding runs: put the new files in their runs folder as before, then run
`python -m tests.maple_test.archive build`, attach the new archive to a new release,
and update RELEASE_TAG, ASSET and SHA256 here. An archive is never replaced in place:
a published checksum must keep matching.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import tarfile
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

REPOSITORY = "dsanchezp18/maplestats-mcp"
RELEASE_TAG = "maple-test-archive-2026-11-28"
ASSET = "maple-test-archive-2026-11-28.tar.gz"
SHA256 = "a27a790a9d31c5003aa814ca9221c6825e28afc3cce8b45923e81a7f2ba3ce26"
URL = f"https://github.com/{REPOSITORY}/releases/download/{RELEASE_TAG}/{ASSET}"

# What the archive holds, relative to this folder. Folders are taken whole.
MEMBERS = (
    "runs",
    "runs_v2",
    "runs_v3",
    "runs_v4",
    "relay_logs",
    "v4/judge_cache.jsonl",
    "v4/review_queue.md",
)

# Every member carries this time, so the same files always make the same archive.
_MTIME = 1764288000  # 2026-11-28T00:00:00Z
_MAX_BYTES = 200 * 1024 * 1024

FETCH = "uv run python scripts/fetch_maple_test_archive.py"


def missing(what: str) -> SystemExit:
    """The one sentence a command says when it needs the archive and it is not there."""
    return SystemExit(
        f"{what} is not in the repository: it is part of the Maple Test archive "
        f"(release {RELEASE_TAG}). Fetch it with `{FETCH}`, then run this again."
    )


def _shown(path: Path) -> str:
    """The path as the README writes it, from the repository root where it is inside it."""
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def run_files(folder: Path) -> list[Path]:
    """A version's graded run files, or the fetch sentence when there are none."""
    paths = sorted(folder.glob("*.jsonl"))
    if not paths:
        raise missing(f"{_shown(folder)}/")
    return paths


def files() -> list[Path]:
    """Every file the archive holds that is on disk, sorted by its archive name."""
    found: list[Path] = []
    for member in MEMBERS:
        path = HERE / member
        if path.is_dir():
            found.extend(p for p in path.rglob("*") if p.is_file())
        elif path.is_file():
            found.append(path)
    return sorted(found, key=lambda p: p.relative_to(HERE).as_posix())


def build(out: Path) -> str:
    """Write the archive of what is on disk to `out`; its SHA-256.

    Sorted names, one fixed time, no owner and one mode, and a gzip header with no
    time or name: the bytes depend on the files' contents and names alone.
    """
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for path in files():
            data = path.read_bytes()
            info = tarfile.TarInfo(path.relative_to(HERE).as_posix())
            info.size = len(data)
            info.mtime = _MTIME
            info.mode = 0o644
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            tar.addfile(info, io.BytesIO(data))
    packed = io.BytesIO()
    with gzip.GzipFile(filename="", fileobj=packed, mode="wb", compresslevel=9, mtime=0) as gz:
        gz.write(raw.getvalue())
    out.write_bytes(packed.getvalue())
    return hashlib.sha256(packed.getvalue()).hexdigest()


def unpack(data: bytes, into: Path = HERE) -> int:
    """Check the archive against the pinned SHA-256 and unpack it; the file count.

    Nothing is written when the checksum differs. A member may only be a plain file
    under one of MEMBERS: an archive is data from the network.
    """
    digest = hashlib.sha256(data).hexdigest()
    if digest != SHA256:
        raise SystemExit(
            f"{ASSET} does not match its pinned checksum (got {digest}, expected {SHA256}): "
            "nothing was unpacked. Download it again; if it still differs, the release "
            "asset was changed and must not be trusted."
        )
    count = 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for info in tar:
            name = info.name
            inside = any(name == m or name.startswith(m + "/") for m in MEMBERS)
            if not info.isfile() or not inside or ".." in Path(name).parts:
                raise SystemExit(f"{ASSET} holds an unexpected member ({name}): not unpacked")
            source = tar.extractfile(info)
            assert source is not None
            target = into / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.read())
            count += 1
    return count


def download() -> bytes:
    """The archive's bytes from the release; a size cap, since it is read into memory."""
    with (
        httpx.Client(follow_redirects=True, timeout=120) as client,
        client.stream("GET", URL) as response,
    ):
        if response.status_code != 200:
            raise SystemExit(f"{URL} answered HTTP {response.status_code}: nothing fetched")
        chunks, size = [], 0
        for chunk in response.iter_bytes():
            size += len(chunk)
            if size > _MAX_BYTES:
                raise SystemExit(f"{URL} is larger than {_MAX_BYTES} bytes: not fetched")
            chunks.append(chunk)
    return b"".join(chunks)


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m tests.maple_test.archive")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("fetch", help="download the archive, check it and unpack it here")
    b = sub.add_parser("build", help="pack the files on disk into a new archive")
    b.add_argument("--out", type=Path, default=ROOT / "build" / ASSET)
    u = sub.add_parser("unpack", help="check and unpack an archive already downloaded")
    u.add_argument("file", type=Path)
    args = parser.parse_args()
    if args.command == "build":
        args.out.parent.mkdir(parents=True, exist_ok=True)
        digest = build(args.out)
        print(f"{digest}  {args.out.name}")
        print(f"{len(files())} files, {args.out.stat().st_size} bytes: {args.out}")
        return 0
    data = download() if args.command == "fetch" else args.file.read_bytes()
    count = unpack(data)
    print(f"unpacked {count} files of {ASSET} into {_shown(HERE)}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
