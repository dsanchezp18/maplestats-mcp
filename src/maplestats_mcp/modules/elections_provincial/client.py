"""Provincial general election results for Quebec, Alberta, BC, Saskatchewan and Manitoba.

Each province's reader (quebec.py, alberta.py, british_columbia.py, saskatchewan.py,
manitoba.py) turns that
province's published files into the same district and candidate shape; this module
picks the election, applies the filters and builds the responses.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from difflib import get_close_matches
from typing import Literal

from maplestats_mcp.modules.elections_provincial import (
    alberta,
    british_columbia,
    constants,
    manitoba,
    quebec,
    saskatchewan,
)
from maplestats_mcp.modules.elections_provincial.common import District, fold
from maplestats_mcp.modules.elections_provincial.schemas import (
    BlockedSource,
    DistrictSummary,
    ElectionInfo,
    ElectionList,
    ElectionResults,
    PartySummary,
    ResultRow,
    SeatSummary,
    VotingAreaResults,
    VotingAreaRow,
    VotingAreaSummary,
)
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import (
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)
from maplestats_mcp.shared.fr_typography import (
    NBSP,
    call_error,
    fr_or_en,
    french_spacing,
    lang_error,
)
from maplestats_mcp.shared.models import CommercialUse
from maplestats_mcp.shared.remote_zip import ZipMember

Lang = Literal["en", "fr"]

_DETAIL = {
    "qc": "candidate",
    "bc": "candidate",
    "ab": "party",
    "sk": "candidate",
    "mb": "candidate",
}

_NOTES = {
    "en": [
        (
            "Quebec, 1973 to 2026: every candidate, from Elections Quebec's open data. The files "
            "do not flag the winner, so the candidate with the most votes is marked elected. "
            "Party codes change between elections: the Conservatives are PCOQ in 2026, when "
            "PCQ is the Parti communiste."
        ),
        (
            "Alberta, 2008 to 2023: votes by party in each electoral division from Elections "
            "Alberta's official results pages, with the winner's name only (a party with no "
            "votes cannot be told from a party with no candidate, so zero rows are left out). "
            "Non-commercial and educational use only, per Elections Alberta's terms."
        ),
        (
            "British Columbia, 2005 to 2024: every candidate, summed from the poll-level open "
            "data (Elections BC Open Data Licence). By-elections are in those data but not read."
        ),
        (
            "Saskatchewan, 2011 to 2024: every candidate, summed from Elections Saskatchewan's "
            "poll-by-poll files. The site publishes no terms of use or licence for them (only "
            "'Copyright (c) 2025 Elections Saskatchewan' in the footer), so no licence is "
            "stated. Registered voters are not summed (split polls repeat them), "
            "so there is no turnout."
        ),
        (
            "Manitoba, 1999 to 2023: every candidate, from Elections Manitoba's summaries of "
            "votes received and of results (registered voters, rejected ballots, turnout), and "
            "votes by voting area (elections_provincial_get_voting_areas). The site publishes "
            "no terms of use or licence for them (only '(c) 2026. All rights reserved.' in the "
            "footer), so no licence is stated. 1870 to 1995 are PDF only "
            "and not read."
        ),
        (
            "Ontario is not covered: its terms of use forbid scraping and limit copying to "
            "personal use (see 'blocked'). Federal results are in elections_results_."
        ),
        (
            "By-elections are not covered for any province. In Quebec, the files of 2003 "
            "(Champlain) and 1994 (Saint-Jean) carry the new election held after a tie."
        ),
    ],
    "fr": [
        (
            "Québec, 1973 à 2026 : tous les candidats, d'après les données ouvertes d'Élections "
            "Québec. Les fichiers n'indiquent pas le gagnant : le candidat ayant le plus de "
            "votes est marqué élu. Les codes de parti changent d'une élection à l'autre : les "
            "conservateurs sont PCOQ en 2026, où PCQ désigne le Parti communiste."
        ),
        (
            "Alberta, 2008 à 2023 : votes par parti dans chaque division électorale, d'après les "
            "pages de résultats officiels d'Elections Alberta, avec le nom du gagnant seulement "
            "(un parti sans vote ne se distingue pas d'un parti sans candidat : les lignes à zéro "
            "sont omises). Usage non commercial et éducatif seulement, selon les conditions "
            "d'Elections Alberta."
        ),
        (
            "Colombie-Britannique, 2005 à 2024 : tous les candidats, additionnés à partir des "
            "données ouvertes par bureau de vote (licence de données ouvertes d'Elections BC). "
            "Les élections partielles sont dans ces données mais ne sont pas lues."
        ),
        (
            "Saskatchewan, 2011 à 2024 : tous les candidats, additionnés à partir des fichiers de "
            "résultats par bureau de vote d'Elections Saskatchewan. Le site ne publie ni conditions "
            "d'utilisation ni licence pour ces fichiers (seulement « Copyright © 2025 Elections "
            "Saskatchewan » en pied de page) : aucune licence n'est donc indiquée. "
            "Les électeurs inscrits ne sont pas additionnés (les bureaux divisés les répètent) : "
            "pas de taux de participation."
        ),
        (
            "Manitoba, 1999 à 2023 : tous les candidats, d'après les sommaires des votes obtenus "
            "et des résultats d'Elections Manitoba (électeurs inscrits, bulletins rejetés, "
            "participation), et les votes par section de vote "
            "(elections_provincial_get_voting_areas). Le site ne publie ni conditions "
            "d'utilisation ni licence pour ces fichiers (seulement « © 2026. All rights "
            "reserved. » en pied de page) : aucune licence n'est donc indiquée. "
            "Les résultats de 1870 à 1995 sont en PDF seulement et ne sont pas lus."
        ),
        (
            "L'Ontario n'est pas couvert : ses conditions d'utilisation interdisent l'extraction "
            "automatisée et limitent la copie à un usage personnel (voir « blocked »). Les résultats fédéraux "
            "sont dans elections_results_."
        ),
        (
            "Les élections partielles ne sont couvertes pour aucune province. Au Québec, les "
            "fichiers de 2003 (Champlain) et de 1994 (Saint-Jean) donnent la nouvelle élection "
            "tenue après une égalité."
        ),
    ],
}

# The source covers several agencies, so the shared licence table says "varies";
# each province's own terms decide. Elections Quebec and Elections Alberta allow
# non-profit reuse only (site/faq.html); Saskatchewan and Manitoba state no terms.
# The Elections BC Open Data Licence v1.0 (clause 2) allows commercial use with
# attribution.
_COMMERCIAL_USE: dict[str, CommercialUse] = {
    "bc": "allowed",
    "qc": "not_allowed",
    "ab": "not_allowed",
    "sk": "unknown",
    "mb": "unknown",
}


def _source_url(election: constants.Election) -> str:
    if election.province == "qc":
        return quebec.file_url(election.source_key)
    if election.province == "ab":
        return alberta.results_url(election.source_key)
    if election.province == "sk":
        return saskatchewan.file_url(election.source_key)
    if election.province == "mb":
        return manitoba.files(election.source_key).votes
    return constants.BC_DATASET_PAGE


def _attribution(province: str, lang: str = "en") -> str:
    if lang == "fr":
        return french_spacing(constants.ATTRIBUTIONS_FR[province])
    return {
        "qc": constants.QC_ATTRIBUTION,
        "ab": constants.AB_ATTRIBUTION,
        "bc": constants.BC_ATTRIBUTION,
        "sk": constants.SK_ATTRIBUTION,
        "mb": constants.MB_ATTRIBUTION,
    }[province]


def _limits(province: str, limit: str | None, lang: str = "en") -> str | None:
    """The response's limits, with Saskatchewan's or Manitoba's missing-terms notice added."""
    if lang == "fr":
        notices = constants.TERMS_NOTICES_FR
    else:
        notices = {"sk": constants.SK_TERMS_NOTICE, "mb": constants.MB_TERMS_NOTICE}
    if province not in notices:
        return limit
    notice = notices[province]
    text = f"{limit} {notice}" if limit else notice
    return french_spacing(text) if lang == "fr" else text


def _province(code: str, lang: str = "en") -> str:
    code = fold(code)
    for abbreviation, names in constants.PROVINCES.items():
        if code in (abbreviation, *(fold(name) for name in names)):
            return abbreviation
    if code not in constants.PROVINCES:
        if code in ("on", "ontario"):
            raise lang_error(
                InvalidInput,
                lang,
                "elections_provincial: Ontario is not available; Elections Ontario's terms "
                "of use forbid scraping its results (see elections_provincial_list_elections).",
                "elections_provincial : l'Ontario n'est pas offert ; les conditions "
                "d'utilisation d'Élections Ontario interdisent l'extraction automatisée de ses "
                "résultats (voir elections_provincial_list_elections).",
            )
        aliases = {
            fold(name): abbreviation
            for abbreviation, names in constants.PROVINCES.items()
            for name in names
        }
        aliases.update({abbreviation: abbreviation for abbreviation in constants.PROVINCES})
        closest = get_close_matches(code, aliases, n=1, cutoff=0.6)
        suggestion = f" Closest match: {closest[0]} ({aliases[closest[0]]})." if closest else ""
        suggestion_fr = (
            f" Correspondance la plus proche : {closest[0]} ({aliases[closest[0]]})."
            if closest
            else ""
        )
        raise lang_error(
            InvalidInput,
            lang,
            f"elections_provincial: province must be one of {list(constants.PROVINCES)}, "
            f"or their English or French names; got {code!r}.{suggestion}",
            f"elections_provincial : province doit être l'une des valeurs "
            f"{list(constants.PROVINCES)} ou leur nom anglais ou français ; reçu {code!r}.{suggestion_fr}",
        )
    return code


def _election(province: str, election: str | None, lang: str = "en") -> constants.Election:
    candidates = [e for e in constants.ELECTIONS if e.province == province]
    if election is None or not election.strip():
        return candidates[0]
    wanted = election.strip()
    for item in candidates:
        if wanted in (item.date, item.date[:4]):
            return item
    dates = [e.date for e in candidates]
    raise lang_error(
        InvalidInput,
        lang,
        f"elections_provincial: {province} has general elections on "
        f"{dates}; election must be one of those dates or its year.",
        f"elections_provincial : {province} a des élections générales aux dates {dates} ; "
        "election doit être l'une de ces dates ou son année.",
    )


def _bad_limit(lang: str) -> InvalidInput:
    return lang_error(
        InvalidInput,
        lang,
        f"elections_provincial: limit must be 1 to {constants.ROWS_LIMIT_MAX}.",
        f"elections_provincial : limit doit être compris entre 1 et {constants.ROWS_LIMIT_MAX}.",
    )


def _bad_offset(lang: str) -> InvalidInput:
    return lang_error(
        InvalidInput,
        lang,
        "elections_provincial: offset must be 0 or more.",
        "elections_provincial : offset doit être 0 ou plus.",
    )


_SOURCE_ERRORS = (NotFound, UpstreamError, UpstreamUnavailable)


def _in_french(exc: ValueError) -> ValueError:
    """A province reader's error (written in English) with a French frame for lang="fr"."""
    return lang_error(
        type(exc),
        "fr",
        "",
        "elections_provincial : la source provinciale n'a pas pu être lue (détail technique "
        f"en anglais) : {exc}",
    )


async def _load(election: constants.Election, lang: str = "en") -> tuple[list[District], bool]:
    try:
        return await _load_any(election)
    except _SOURCE_ERRORS as exc:
        if lang != "fr":
            raise
        raise _in_french(exc) from exc


async def _load_any(election: constants.Election) -> tuple[list[District], bool]:
    if election.province == "bc":
        return await british_columbia.fetch(election.source_key)

    async def fetch() -> list[District]:
        if election.province == "qc":
            return await quebec.fetch(election.source_key)
        if election.province == "sk":
            return await saskatchewan.fetch(election.source_key)
        if election.province == "mb":
            return await manitoba.fetch(election.source_key)
        return await alberta.fetch(election.source_key)

    return await cached_fetch(
        f"elections_provincial:{election.province}:{election.source_key}",
        constants.CACHE_TTL_SECONDS,
        fetch,
    )


def _fr_int(number: int) -> str:
    """12345 -> '12 345' with a no-break space, as French writes thousands."""
    return f"{number:,}".replace(",", NBSP)


def _new_election(election: constants.Election, districts: Iterable[str], lang: str) -> str | None:
    """Says that one of `districts` carries the figures of a later vote, held after a tie."""
    if election.province != "qc" or election.date not in constants.QC_NEW_ELECTIONS:
        return None
    district, held = constants.QC_NEW_ELECTIONS[election.date]
    if district not in districts:
        return None
    return fr_or_en(
        lang,
        f"{district}: the vote of {election.date} was a tie, and the source file gives the "
        f"figures of the new election held there on {held} (votes, electors, turnout, winner), "
        "so any total that includes it mixes the two dates.",
        f"{district} : le vote du {election.date} s'est soldé par une égalité, et le fichier "
        f"source donne les chiffres de la nouvelle élection tenue le {held} (votes, électeurs, "
        "participation, gagnant) ; tout total qui l'inclut mêle donc les deux dates.",
    )


def _final(lang: str, new_election: str | None = None) -> str:
    if new_election:
        return fr_or_en(
            lang,
            "Official results are final; by-elections are not included, except the new election "
            "described in limits.",
            "Les résultats officiels sont définitifs ; les élections partielles ne sont pas "
            "incluses, sauf la nouvelle élection décrite dans limits.",
        )
    return fr_or_en(
        lang,
        "Official results are final; by-elections are not included.",
        "Les résultats officiels sont définitifs ; les élections partielles ne sont pas incluses.",
    )


def _english_only(code: str, lang: str, limit: str | None) -> str | None:
    """For lang="fr", add that names come as the source publishes them (French for Quebec)."""
    if lang != "fr":
        return limit
    note = (
        "Noms des candidats, des partis et des circonscriptions tels qu'Élections Québec les "
        "publie."
        if code == "qc"
        else "Noms des candidats, des partis et des circonscriptions tels que la source les "
        "publie, en anglais."
    )
    return f"{limit} {note}" if limit else note


def _squash(text: str) -> str:
    """Folded text without dots and spaces, so 'CAQ' finds 'C.A.Q.-E.F.L.'."""
    return fold(text).replace(".", "").replace(" ", "")


def _code_keys(code: str | None, province: str | None = None) -> set[str]:
    """The squashed texts a party code answers to: the whole code and, for a dotted code or
    any Quebec code, each abbreviation in it.

    Quebec writes several abbreviations into one dotted code ("C.A.Q.-E.F.L.",
    "P.C.Q-E.E.D.", "P.L.Q./Q.L.P."), and "CAQ" has to find the first; since 2026 it writes them
    without dots ("PLQ/QLP", "CQ-EMO"). Another province's plain code is
    not split, or the "-M" of Manitoba's "CPC-M" would be a code of its own.
    """
    if not code:
        return set()
    keys = {_squash(code)}
    if "." in code or province == "qc":
        keys.update(_squash(part) for part in re.split(r"[-/]", code))
    return keys


def _party_filter(
    wanted: str, codes: Iterable[str | None], province: str | None = None
) -> Callable[[str | None, str | None], bool]:
    """The (name, code) test for a party filter, given every party code of the result set.

    Text that is the code of any party there ("lib", "SP", "PC", "CAQ") names those
    parties and no others: "SP" was also found in Saskatchewan's "SPP", "PC" in Manitoba's
    "CPC-M", and Manitoba's "lib" in the Libertarian Party's name. Any other text is a
    piece of a party's name. The codes are the whole election's, so the same text means
    the same parties whatever the other filters leave.
    """
    target = _squash(wanted)
    if target and any(target in _code_keys(code, province) for code in codes):
        return lambda _name, code: target in _code_keys(code, province)
    needle = fold(wanted)
    return lambda name, _code: needle in fold(name or "")


def list_elections(province: str | None = None, lang: Lang = "en") -> ElectionList:
    code = _province(province, lang) if province else None
    elections = [
        ElectionInfo(
            province=e.province,
            province_name=constants.PROVINCES[e.province][0 if lang == "en" else 1],
            date=e.date,
            seats=e.seats,
            detail=_DETAIL[e.province],
            source_url=_source_url(e),
        )
        for e in constants.ELECTIONS
        if code is None or e.province == code
    ]
    blocked = [
        BlockedSource(
            province=b.province,
            source=b.source,
            url=b.url,
            reason=french_spacing(constants.BLOCKED_REASONS_FR[b.province])
            if lang == "fr"
            else b.reason,
        )
        for b in constants.BLOCKED
    ]
    return ElectionList(
        elections=elections,
        blocked=blocked,
        notes=[french_spacing(n) for n in _NOTES[lang]] if lang == "fr" else _NOTES[lang],
        provenance=make_provenance(
            source=constants.PROVENANCE_SOURCE,
            url=constants.PROVINCE_PAGES[code] if code else constants.QC_PAGE,
            cached=False,
            schema_name="elections_provincial.ElectionList",
            coverage=fr_or_en(
                lang,
                "General elections: Quebec 1973-2026, Alberta 2008-2023, British "
                "Columbia 2005-2024, Saskatchewan 2011-2024, Manitoba 1999-2023.",
                "Élections générales : Québec 1973-2026, Alberta 2008-2023, "
                "Colombie-Britannique 2005-2024, Saskatchewan 2011-2024, Manitoba 1999-2023.",
            ),
            lang=lang,
        ),
    )


async def get_results(
    province: str,
    election: str | None = None,
    district: str | None = None,
    party: str | None = None,
    candidate: str | None = None,
    winners_only: bool = False,
    limit: int = constants.ROWS_LIMIT_DEFAULT,
    offset: int = 0,
    lang: Lang = "en",
) -> ElectionResults:
    code = _province(province, lang)
    if not 1 <= limit <= constants.ROWS_LIMIT_MAX:
        raise _bad_limit(lang)
    if offset < 0:
        raise _bad_offset(lang)
    edition = _election(code, election, lang)
    districts, cached = await _load(edition, lang)

    # Read from every district, before the district filter narrows them.
    party_matches = _party_filter(
        party or "", (c.party_code for d in districts for c in d.candidates), code
    )
    if district:
        wanted = fold(district)
        districts = [
            d
            for d in districts
            if wanted in fold(d.name) or wanted == (d.number or "").strip().lower()
        ]

    rows: list[tuple[District, ResultRow]] = []
    for d in districts:
        for c in d.candidates:
            if winners_only and not c.elected:
                continue
            if party and not party_matches(c.party, c.party_code):
                continue
            if candidate and fold(candidate) not in fold(c.name or ""):
                continue
            rows.append(
                (
                    d,
                    ResultRow(
                        province=code,
                        election_date=edition.date,
                        district=d.name,
                        district_number=d.number,
                        candidate=c.name,
                        party=c.party,
                        party_code=c.party_code,
                        votes=c.votes,
                        vote_share=c.share,
                        vote_share_computed=c.share_computed,
                        elected=c.elected,
                    ),
                )
            )

    total = len(rows)
    page = rows[offset : offset + limit]
    seen: dict[str, District] = {}
    for d, _row in page:
        seen.setdefault(d.name, d)
    summaries = []
    for d in seen.values():
        top = next((c for c in d.candidates if c.elected), None)
        summaries.append(
            DistrictSummary(
                district=d.name,
                electors=d.electors,
                valid_votes=d.valid_votes,
                valid_votes_computed=d.valid_votes_computed,
                rejected_ballots=d.rejected_ballots,
                turnout=d.turnout,
                turnout_computed=d.turnout_computed,
                winner=(top.name or top.party) if top else None,
            )
        )
    truncated = offset + limit < total
    new_election = _new_election(edition, seen, lang)
    showing = (
        fr_or_en(
            lang,
            f"Showing rows {offset + 1} to {offset + len(page)} of {total}.",
            f"Lignes {offset + 1} à {offset + len(page)} sur {total}.",
        )
        if truncated
        else None
    )
    return ElectionResults(
        province=code,
        election_date=edition.date,
        rows=[row for _d, row in page],
        districts=summaries,
        total_rows=total,
        offset=offset,
        truncated=truncated,
        attribution=_attribution(code, lang),
        provenance=make_provenance(
            source=constants.PROVENANCE_SOURCE,
            commercial_use=_COMMERCIAL_USE.get(code),
            url=_source_url(edition),
            cached=cached,
            schema_name="elections_provincial.ElectionResults",
            freshness=_final(lang, new_election),
            coverage=fr_or_en(
                lang,
                f"{constants.PROVINCES[code][0]} general election of {edition.date}, "
                f"{edition.seats} districts.",
                f"Élection générale du {edition.date}, {constants.PROVINCES[code][1]}, "
                f"{edition.seats} circonscriptions.",
            ),
            limits=_limits(
                code,
                _english_only(code, lang, " ".join(filter(None, (new_election, showing))) or None),
                lang,
            ),
            lang=lang,
        ),
    )


async def get_seats(province: str, election: str | None = None, lang: Lang = "en") -> SeatSummary:
    code = _province(province, lang)
    edition = _election(code, election, lang)
    districts, cached = await _load(edition, lang)
    no_affiliation = (
        constants.NO_AFFILIATION_LABEL_FR if lang == "fr" else constants.NO_AFFILIATION_LABEL
    )

    seats: dict[str, int] = {}
    votes: dict[str, int] = {}
    candidates: dict[str, int] = {}
    decided = 0
    total_valid = 0
    blank_party = False
    for d in districts:
        total_valid += d.valid_votes or 0
        decided += any(c.elected for c in d.candidates)
        for c in d.candidates:
            # BC 2024 has 252 rows with a blank AFFILIATION (12 candidates such
            # as "Bernier, Mike", checked in the CSV 2026-10-03). The source
            # gives no party, so they are not called "Unknown" as if one were lost.
            name = c.party or c.party_code or no_affiliation
            blank_party = blank_party or name == no_affiliation
            votes[name] = votes.get(name, 0) + c.votes
            candidates[name] = candidates.get(name, 0) + 1
            seats[name] = seats.get(name, 0) + int(c.elected)
    parties = [
        PartySummary(
            party=name,
            candidates=candidates[name],
            seats=seats[name],
            votes=votes[name],
            vote_share=round(100 * votes[name] / total_valid, 2) if total_valid else 0.0,
        )
        for name in votes
    ]
    parties.sort(key=lambda p: (-p.seats, -p.votes))
    new_election = _new_election(edition, {d.name for d in districts}, lang)
    return SeatSummary(
        province=code,
        election_date=edition.date,
        seats_contested=len(districts),
        seats_decided=decided,
        total_valid_votes=total_valid,
        parties=parties,
        attribution=_attribution(code, lang),
        provenance=make_provenance(
            source=constants.PROVENANCE_SOURCE,
            commercial_use=_COMMERCIAL_USE.get(code),
            url=_source_url(edition),
            cached=cached,
            schema_name="elections_provincial.SeatSummary",
            freshness=fr_or_en(
                lang,
                "Computed from the district rows; by-elections are not included"
                + (", except the new election described in limits." if new_election else "."),
                "Calculé à partir des lignes par circonscription ; les élections partielles ne "
                "sont pas incluses"
                + (", sauf la nouvelle élection décrite dans limits." if new_election else "."),
            ),
            coverage=fr_or_en(
                lang,
                f"{constants.PROVINCES[code][0]} general election of {edition.date}.",
                f"Élection générale du {edition.date}, {constants.PROVINCES[code][1]}.",
            ),
            limits=_limits(
                code,
                (f"{new_election} " if new_election else "")
                + fr_or_en(
                    lang,
                    "Independent candidates appear under the label each source uses."
                    + (
                        f" '{no_affiliation}' groups the candidates whose party "
                        "field is empty in the source file (in BC, a blank AFFILIATION); the "
                        "source does not say which party, if any, they ran for."
                        if blank_party
                        else ""
                    ),
                    "Les candidats indépendants figurent sous le libellé de chaque source, et "
                    "les noms de parti tels que la source les publie (en anglais sauf au Québec)."
                    + (
                        f" « {no_affiliation} » regroupe les candidats dont le champ de parti "
                        "est vide dans le fichier source (en C.-B., AFFILIATION vide) ; la source "
                        "n'indique pas sous quelle bannière, le cas échéant, ils se présentaient."
                        if blank_party
                        else ""
                    ),
                ),
                lang,
            ),
            lang=lang,
        ),
    )


async def _area_files(number: str) -> list[ZipMember]:
    members, _cached = await cached_fetch(
        f"elections_provincial:mb-zip:{number}",
        constants.CACHE_TTL_SECONDS,
        lambda: manitoba.list_area_files(number),
    )
    return members


async def _areas(
    number: str, district: District, lang: str = "en"
) -> tuple[list[manitoba.Area], bool]:
    try:
        return await _areas_any(number, district)
    except _SOURCE_ERRORS as exc:
        if lang != "fr":
            raise
        raise _in_french(exc) from exc


async def _areas_any(number: str, district: District) -> tuple[list[manitoba.Area], bool]:
    """One district's voting areas, read from the election's zip by range."""
    members = await _area_files(number)
    wanted = manitoba.key(district.name)
    by_district = [m for m in members if manitoba.member_key(m.name) == wanted]
    # 1999, 2003 and 2011 have one workbook for every division; it is read whole, once.
    member = by_district[0] if by_district else (members[0] if len(members) == 1 else None)
    if member is None:
        raise call_error(
            UpstreamError,
            f"elections_provincial: no voting-area file for {district.name} in "
            f"{manitoba.files(number).by_area}.",
            f"elections_provincial : aucun fichier de secteurs de vote pour {district.name} "
            f"dans {manitoba.files(number).by_area}.",
        )
    parsed, cached = await cached_fetch(
        f"elections_provincial:mb-areas:{number}:{member.name}",
        constants.CACHE_TTL_SECONDS,
        lambda: manitoba.read_area_file(number, member),
    )
    if "" in parsed:
        return parsed[""], cached
    for label, areas in parsed.items():
        if manitoba.key(label) == wanted:
            return areas, cached
    raise call_error(
        UpstreamError,
        f"elections_provincial: {member.name} has no voting areas for {district.name}.",
        f"elections_provincial : {member.name} n'a aucun secteur de vote pour {district.name}.",
    )


async def get_voting_areas(
    province: str,
    district: str,
    election: str | None = None,
    voting_area: str | None = None,
    party: str | None = None,
    candidate: str | None = None,
    limit: int = constants.ROWS_LIMIT_DEFAULT,
    offset: int = 0,
    lang: Lang = "en",
) -> VotingAreaResults:
    code = _province(province, lang)
    if code != "mb":
        raise lang_error(
            InvalidInput,
            lang,
            "elections_provincial: results by voting area are read for Manitoba (mb) only.",
            "elections_provincial : les résultats par section de vote ne sont lus que pour le "
            "Manitoba (mb).",
        )
    if not district.strip():
        raise lang_error(
            InvalidInput,
            lang,
            "elections_provincial: district is required (one Manitoba division).",
            "elections_provincial : district est obligatoire (une division électorale du "
            "Manitoba).",
        )
    if not 1 <= limit <= constants.ROWS_LIMIT_MAX:
        raise _bad_limit(lang)
    if offset < 0:
        raise _bad_offset(lang)
    edition = _election(code, election, lang)
    districts, _cached = await _load(edition, lang)
    wanted = fold(district)
    exact = [d for d in districts if fold(d.name) == wanted]
    matches = exact or [d for d in districts if wanted in fold(d.name)]
    if len(matches) != 1:
        names = [d.name for d in matches] or sorted(d.name for d in districts)
        raise lang_error(
            InvalidInput,
            lang,
            f"elections_provincial: district must name one Manitoba division of {edition.date}; "
            f"{'it matches' if matches else 'choose from'} {names}.",
            f"elections_provincial : district doit désigner une seule division électorale du "
            f"Manitoba de {edition.date} ; "
            f"{'il correspond à' if matches else 'choisissez parmi'} {names}.",
        )
    chosen = matches[0]
    areas, cached = await _areas(edition.source_key, chosen, lang)

    rows: list[VotingAreaRow] = []
    # Read from every voting area, before the voting_area filter narrows them.
    party_matches = _party_filter(party or "", (v.party_code for a in areas for v in a.votes))
    for area in areas:
        if voting_area and fold(voting_area) != fold(area.label):
            continue
        for vote in area.votes:
            if party and not party_matches(vote.party, vote.party_code):
                continue
            if candidate and fold(candidate) not in fold(vote.name or ""):
                continue
            rows.append(
                VotingAreaRow(
                    district=chosen.name,
                    voting_area=area.label,
                    voting_place=area.place,
                    candidate=vote.name,
                    party=vote.party,
                    party_code=vote.party_code,
                    votes=vote.votes,
                )
            )
    total = len(rows)
    page = rows[offset : offset + limit]
    truncated = offset + limit < total
    areas_valid = sum(v.votes for a in areas for v in a.votes)
    official = chosen.valid_votes or 0
    limits = (
        [
            fr_or_en(
                lang,
                f"Showing rows {offset + 1} to {offset + len(page)} of {total}.",
                f"Lignes {offset + 1} à {offset + len(page)} sur {total}.",
            )
        ]
        if truncated
        else []
    )
    if areas_valid != official:
        # Checked 2026-10-03: twelve divisions of 2003, 2007, 2016 and 2019 do not add up.
        limits.append(
            fr_or_en(
                lang,
                f"The voting-area file's votes for {chosen.name} add up to {areas_valid:,}, not "
                f"the {official:,} of the official summary of votes received; the summary is "
                "final.",
                f"Les votes du fichier par section de vote pour {chosen.name} totalisent "
                f"{_fr_int(areas_valid)}, et non les {_fr_int(official)} du sommaire officiel "
                "des votes obtenus ; le sommaire fait foi.",
            )
        )
    if lang == "fr":
        limits.append(
            "Noms des candidats, des partis et des lieux de vote tels qu'Elections Manitoba les "
            "publie, en anglais."
        )
    return VotingAreaResults(
        province=code,
        election_date=edition.date,
        district=chosen.name,
        rows=page,
        areas=[
            VotingAreaSummary(
                voting_area=a.label,
                voting_place=a.place,
                electors=a.electors,
                valid_votes=sum(v.votes for v in a.votes),
                rejected_ballots=a.rejected,
                declined_ballots=a.declined,
            )
            for a in areas
        ],
        total_rows=total,
        offset=offset,
        truncated=truncated,
        district_valid_votes=official,
        areas_valid_votes=areas_valid,
        attribution=_attribution(code, lang),
        provenance=make_provenance(
            source=constants.PROVENANCE_SOURCE,
            commercial_use=_COMMERCIAL_USE.get(code),
            url=manitoba.files(edition.source_key).by_area,
            cached=cached,
            schema_name="elections_provincial.VotingAreaResults",
            freshness=_final(lang),
            coverage=fr_or_en(
                lang,
                f"Manitoba general election of {edition.date}, {chosen.name}, "
                f"{len(areas)} voting areas and special polls.",
                f"Élection générale du Manitoba du {edition.date}, {chosen.name}, "
                f"{len(areas)} sections de vote et bureaux spéciaux.",
            ),
            limits=_limits(code, " ".join(limits) or None, lang),
            lang=lang,
        ),
    )
