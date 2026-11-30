"""Shared test helpers: the fixtures (real rows, trimmed) and the live API's packaging."""

from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path
from urllib.parse import unquote

import httpx

FIXTURES = Path(__file__).parent / "fixtures"


def fixture(name: str) -> str:
    """A fixture's text. The fixtures hold the real header and real rows of the files read on
    2026-11-29 (AB and SK, production month 2026-09), stored with LF line endings."""
    return (FIXTURES / name).read_text(encoding="utf-8")


def for_month(text: str, month: str) -> str:
    """The same rows labelled with another production month (the first column)."""
    return re.sub(r"^2026-09,", f"{month},", text, flags=re.MULTILINE)


def add_rows(text: str, *overrides: dict[str, str], template: int = 6) -> str:
    """The fixture text with extra rows: each is data row `template` (a PROD OIL row of the
    volumetric fixtures) with the named columns replaced."""
    lines = text.splitlines()
    header = next(csv.reader([lines[0]]))
    base = next(csv.reader([lines[template]]))
    for change in overrides:
        cells = list(base)
        for name, value in change.items():
            cells[header.index(name)] = value
        out = io.StringIO()
        csv.writer(out, lineterminator="").writerow(cells)
        lines.append(out.getvalue())
    return "\n".join(lines) + "\n"


def build_download(name: str, text: str) -> bytes:
    """A body packed the way the live API packs every file (checked 2026-11-29).

    download.zip holds one deflated member `<name>.csv.zip`, which holds one deflated member
    `<name>.CSV`: CRLF line endings and a blank line at the end, as in the real files.
    """
    csv_bytes = text.replace("\n", "\r\n").encode("utf-8") + b"\r\n"
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(f"{name}.CSV", csv_bytes)
    outer = io.BytesIO()
    with zipfile.ZipFile(outer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(f"{name}.csv.zip", inner.getvalue())
    return outer.getvalue()


def volume_download(jurisdiction: str, month: str = "2026-09") -> bytes:
    """A monthly volumetric file for `jurisdiction` made from the fixture rows."""
    text = fixture(f"{jurisdiction.lower()}_vol_2026-09.csv")
    return build_download(f"Vol_{month}-{jurisdiction}", for_month(text, month))


ANY_FILE = re.compile(r"https://www\.petrinex\.gov\.ab\.ca/publicdata/API/Files/.*")
NOT_THERE = {"Message": "Requested resource doesn't exist."}


class Server:
    """What www.petrinex.gov.ab.ca serves in a test: named files, 404 JSON for the rest."""

    def __init__(self, blobs: dict[str, bytes]) -> None:
        self.blobs = blobs
        self.requests: list[str] = []
        self.answers: dict[str, httpx.Response] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = unquote(request.url.path).removeprefix("/publicdata/API/Files/")
        if request.method != "GET":
            return httpx.Response(
                405, json={"Message": "The requested resource does not support http method."}
            )
        self.requests.append(path)
        if path in self.answers:
            return self.answers[path]
        blob = self.blobs.get(path)
        if blob is None:
            return httpx.Response(404, json=NOT_THERE)
        return httpx.Response(
            200,
            content=blob,
            headers={
                "content-type": "application/x-zip-compressed",
                "content-disposition": "attachment; filename=download.zip",
            },
        )

    def count(self, path: str) -> int:
        return self.requests.count(path)


def months(jurisdiction: str, *names: str) -> dict[str, bytes]:
    return {f"{jurisdiction}/Vol/{name}/CSV": volume_download(jurisdiction, name) for name in names}


def registers() -> dict[str, bytes]:
    return {
        "AB/Infra/Facility Infrastructure/CSV": build_download(
            "Facility Infrastructure-AB", fixture("ab_facility_infrastructure.csv")
        ),
        "SK/Infra/Facility Infrastructure/CSV": build_download(
            "Facility Infrastructure-SK", fixture("sk_facility_infrastructure.csv")
        ),
        "AB/Infra/Well to Facility Link/CSV": build_download(
            "Well to Facility Link-AB", fixture("ab_well_link.csv")
        ),
        "SK/Infra/Well to Facility Link/CSV": build_download(
            "Well to Facility Link-SK", fixture("sk_well_link.csv")
        ),
    }
