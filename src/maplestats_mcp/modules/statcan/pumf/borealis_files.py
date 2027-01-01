"""Which Borealis files statcan_pumf_tabulate may open, and on what terms.

University libraries deposit StatCan PUMFs in ODESI on Borealis, including years StatCan's
own links no longer serve (CIS before 2017). "Public" (no login) is not enough: checked
live 2026-12-31, the 2016 Census PUMF deposits (doi:10.5683/SP3/XYEZYH, FZSVE0) have no
restricted file, yet their terms say "restricted to use by current students, faculty and
staff of subscribing institutions for academic research and teaching only". So a file is
opened only when it needs no login, its dataset states an open licence, and no term of the
dataset limits who may use it.

The "conditions: DLI License" line that most StatCan deposits also carry is not read as a
limit: it sits beside the Statistics Canada Open Licence, which allows redistribution.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from maplestats_mcp.modules.borealis import client as borealis
from maplestats_mcp.modules.borealis import constants as borealis_constants
from maplestats_mcp.modules.statcan.lang import current_lang, say
from maplestats_mcp.shared.errors import InvalidInput
from maplestats_mcp.shared.json_utils import list_or_empty

_LINK = re.compile(r"/api/access/datafile/(\d+)/?")
_FILE_API = "https://borealisdata.ca/api/files/{file_id}"
_DATASET_API = "https://borealisdata.ca/api/datasets/:persistentId/"
# Terms that limit who may use a dataset, in English or French.
_LIMITED = re.compile(
    r"restricted to|subscribing institution|teaching only|members only|"
    r"établissements? abonnés?|réservée?s? aux",
    re.IGNORECASE,
)
_STATCAN_LICENCE = ("statistics canada open licence", "licence ouverte de statistique canada")
_OPEN_LICENCES = (*_STATCAN_LICENCE, "cc0 1.0", "cc by 4.0")


@dataclass(frozen=True)
class BorealisFile:
    url: str
    name: str
    title: str
    doi: str
    licence: str
    # The dataset's other public ZIPs as (folder/name, url): where a codebook is borrowed from.
    siblings: tuple[tuple[str, str], ...]


def canonical_url(url: str) -> str | None:
    """The one form of a Borealis datafile link, or None for any other address."""
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != "borealisdata.ca":
        return None
    match = _LINK.fullmatch(parts.path)
    return borealis_constants.FILE_URL.format(file_id=match[1]) if match else None


def _text(html: Any) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", str(html or "")).split())


def _refuse(en: str, fr: str) -> InvalidInput:
    return InvalidInput(say(f"statcan_pumf: {en}", f"statcan_pumf : {fr}"))


def licence_of(version: dict[str, Any], page: str) -> str:
    """The open licence a dataset version states, or InvalidInput saying why it is refused."""
    stated = " ".join(
        _text(version.get(key))
        for key in ("restrictions", "termsOfUse", "termsOfAccess", "conditions")
    )
    limit = _LIMITED.search(stated)
    if limit:
        excerpt = stated[max(0, limit.start() - 120) : limit.end() + 160].strip()
        raise _refuse(
            f'not opened: this dataset\'s terms limit who may use it: "...{excerpt}..." ({page})',
            f"non ouvert : les conditions de ce jeu de données limitent qui peut l'utiliser : "
            f"« ...{excerpt}... » ({page})",
        )
    name = str((version.get("license") or {}).get("name") or "")
    if name.lower() in _OPEN_LICENCES:
        return name
    if _text(version.get("termsOfUse")).lower().startswith(_STATCAN_LICENCE):
        return "Statistics Canada Open Licence"
    shown = name or _text(version.get("termsOfUse"))[:200] or "none"
    raise _refuse(
        f"not opened: the dataset states no open licence this server accepts (Statistics "
        f"Canada Open Licence, CC0, CC BY). Stated: {shown} ({page})",
        f"non ouvert : le jeu de données n'indique aucune licence ouverte acceptée par ce "
        f"serveur (licence ouverte de Statistique Canada, CC0, CC BY). Indiqué : {shown} ({page})",
    )


async def check(url: str) -> BorealisFile:
    """The file behind a canonical datafile link, once its access and terms allow reading it."""
    file_id = url.rsplit("/", 1)[-1]
    lang = current_lang()
    meta = await borealis._get(
        _FILE_API.format(file_id=file_id), {"returnOwners": "true"}, "pumf_file", lang
    )
    data_file = meta.get("dataFile") or {}
    name = str(meta.get("label") or data_file.get("filename") or "")
    doi = str((data_file.get("isPartOf") or {}).get("persistentIdentifier") or "")
    page = f"https://doi.org/{doi.removeprefix('doi:')}"
    if meta.get("restricted") or data_file.get("restricted") or data_file.get("embargo"):
        raise _refuse(
            f"{name} is restricted or under embargo on Borealis and needs a login ({page}).",
            f"{name} est restreint ou sous embargo sur Borealis et exige une connexion ({page}).",
        )
    dataset = await borealis._get(_DATASET_API, {"persistentId": doi}, "pumf_dataset", lang)
    version = dataset.get("latestVersion") or {}
    licence = licence_of(version, page)
    if not name.lower().endswith(".zip"):
        raise _refuse(
            f"only ZIP files can be read from Borealis, not {name!r}; pick the dataset's CSV, "
            "SPSS or Stata ZIP.",
            f"seuls les fichiers ZIP de Borealis peuvent être lus, et non {name!r} ; choisissez "
            "le ZIP CSV, SPSS ou Stata du jeu de données.",
        )
    title = ""
    citation = (version.get("metadataBlocks") or {}).get("citation") or {}
    for field in list_or_empty(citation, "fields"):
        if field.get("typeName") == "title":
            title = str(field.get("value") or "")
    siblings: list[tuple[str, str]] = []
    for entry in list_or_empty(version, "files"):
        other = entry.get("dataFile") or {}
        label = str(entry.get("label") or "")
        other_id = str(other.get("id") or "")
        if (
            label.lower().endswith(".zip")
            and other_id not in ("", file_id)
            and not entry.get("restricted")
            and not other.get("embargo")
        ):
            folder = str(entry.get("directoryLabel") or "")
            siblings.append(
                (f"{folder}/{label}", borealis_constants.FILE_URL.format(file_id=other_id))
            )
    return BorealisFile(url, name, title, doi, licence, tuple(siblings))
