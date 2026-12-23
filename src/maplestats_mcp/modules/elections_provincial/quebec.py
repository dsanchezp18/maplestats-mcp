"""Quebec general election results from Elections Quebec's open data.

Checked live 2026-10-01: https://donnees.electionsquebec.qc.ca/production/provincial/
resultats/archives/gen<YYYY-MM-DD>/resultats.json exists for the 14 general elections
from 1973-10-29 to 2022-10-03 (the same files the site's result pages read), and for
2026-10-05 (checked 2026-12-23). Each has
`statistiques` (province totals and a `partisPolitiques` list with party names) and
`circonscriptions` (one entry per riding with `candidats` already sorted by votes, and
`nbElecteurInscrit`, `nbVoteValide`, `nbVoteRejete`, `tauxParticipation`). The 1973 to 2012
files omit the 2014 onward fields (numeroCandidat, party numbers, update stamps). No file
flags the winner, so the candidate with the most votes is the elected one (125 of 125 in
2022 reconcile with the CAQ 90, PLQ 21, QS 11, PQ 3 seat counts).

The 2026 file (127 ridings, `isResultatsFinaux` true for the province and for every riding,
stamped 2026-10-26) adds up to its own totals: valid votes, rejected ballots, electors, and
each party's votes and seats (PQ 60, PLQ 39, PCOQ 19, QS 9, CAQ 0). No riding is tied; the
closest, Vachon, was won by 3 votes. Its party codes have no dots ("PLQ/QLP", "CQ-EMO"
where 2022 has "P.L.Q./Q.L.P.", "C.Q."), and "PCQ" there is the Parti communiste: the
Conservatives are "PCOQ".
"""

from __future__ import annotations

import json
from typing import Any

from maplestats_mcp.modules.elections_provincial import constants
from maplestats_mcp.modules.elections_provincial.common import (
    Candidate,
    District,
    fetch_bytes,
    finish_shares,
    mark_winners,
)
from maplestats_mcp.shared.errors import UpstreamError
from maplestats_mcp.shared.fr_typography import call_error
from maplestats_mcp.shared.json_utils import list_or_empty


def file_url(source_key: str) -> str:
    return f"{constants.QC_BASE}/gen{source_key}/resultats.json"


def _int(value: Any) -> int | None:
    return None if value in (None, "") else int(value)


def _float(value: Any) -> float | None:
    return None if value in (None, "") else float(value)


def _riding(riding: dict[str, Any], names: dict[str, str]) -> District:
    district = District(
        name=str(riding["nomCirconscription"]),
        number=str(riding["numeroCirconscription"]),
        electors=_int(riding.get("nbElecteurInscrit")),
        valid_votes=_int(riding.get("nbVoteValide")),
        rejected_ballots=_int(riding.get("nbVoteRejete")),
        turnout=_float(riding.get("tauxParticipation")),
    )
    for entry in list_or_empty(riding, "candidats"):
        code = entry.get("abreviationPartiPolitique")
        full_name = " ".join(
            part for part in (entry.get("prenom"), entry.get("nom")) if part
        ).strip()
        district.candidates.append(
            Candidate(
                name=full_name or None,
                party=names.get(str(code), code),
                party_code=code,
                votes=int(entry["nbVoteTotal"]),
                share=_float(entry.get("tauxVote")),
            )
        )
    return district


def parse(body: bytes) -> list[District]:
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise call_error(
            UpstreamError,
            f"elections_provincial: unexpected Quebec results file: {exc}",
            f"elections_provincial : fichier de résultats du Québec inattendu : {exc}",
        ) from exc
    if not isinstance(data, dict):
        raise call_error(
            UpstreamError,
            "elections_provincial: the Quebec results file is not a JSON object.",
            "elections_provincial : le fichier des résultats du Québec n'est pas un objet JSON.",
        )

    # The 1973 to 2012 files lack later fields, so missing or null sections read
    # as empty, and a malformed riding is a typed error rather than a KeyError.
    stats = data.get("statistiques") or {}
    try:
        names = {
            str(p.get("abreviationPartiPolitique")): str(p["nomPartiPolitique"]).strip()
            for p in list_or_empty(stats, "partisPolitiques")
            if p.get("abreviationPartiPolitique") and p.get("nomPartiPolitique")
        }
        districts: list[District] = []
        for riding in list_or_empty(data, "circonscriptions"):
            district = _riding(riding, names)
            mark_winners(district)
            finish_shares(district)
            districts.append(district)
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise call_error(
            UpstreamError,
            f"elections_provincial: unexpected Quebec results file ({type(exc).__name__}: {exc}).",
            f"elections_provincial : fichier de résultats du Québec inattendu "
            f"({type(exc).__name__} : {exc}).",
        ) from exc
    if not districts:
        raise call_error(
            UpstreamError,
            "elections_provincial: the Quebec results file has no ridings.",
            "elections_provincial : le fichier des résultats du Québec ne contient aucune circonscription.",
        )
    return districts


async def fetch(source_key: str) -> list[District]:
    body = await fetch_bytes(file_url(source_key), context=f"elections_provincial:qc:{source_key}")
    return parse(body)
