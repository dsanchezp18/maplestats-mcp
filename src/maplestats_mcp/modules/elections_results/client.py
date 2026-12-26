"""Elections Canada official voting results for federal general elections.

Each table is one CSV file; rows come back as published so the bilingual
headers and names stay exactly as Elections Canada wrote them.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Literal

from maplestats_mcp.modules.elections_results import constants
from maplestats_mcp.modules.elections_results.historical import province_needle
from maplestats_mcp.modules.elections_results.schemas import (
    ElectionInfo,
    ElectionList,
    ElectionTable,
    TableInfo,
)
from maplestats_mcp.shared.csv_files import Columns, fetch_rows
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import InvalidInput
from maplestats_mcp.shared.fr_typography import fr_or_en, french_spacing, lang_error
from maplestats_mcp.shared.limits import fit_to_budget, join_limits
from maplestats_mcp.shared.place_names import closest_note, fold_name
from maplestats_mcp.shared.rate_limiter import get_limiter

_LIMITER = get_limiter(
    constants.RATE_LIMIT_SOURCE,
    rate=constants.RATE_LIMIT_PER_SECOND,
    capacity=constants.RATE_LIMIT_CAPACITY,
)

Lang = Literal["en", "fr"]

_NOT_COVERED = {
    "en": [
        (
            "Official Elections Canada tables before the 38th (2004): the 36th and 37th have no "
            "data files on elections.ca, and the Library of Parliament's ParlInfo answers "
            "automated requests with a Cloudflare challenge. For the 1st to 42nd general "
            "elections (1867 to 2015) by riding, use elections_results_get_historical (party "
            "totals from a CC0 research data set), and for candidate names, parties and "
            "votes in any election since 1867 use elections_results_get_historical_candidates "
            "(a CC0 research data set compiled from ParlInfo, not an official publication)."
        ),
        (
            "Official by-election tables (elections.ca lists them as web pages, not data "
            "files); elections_results_get_historical_candidates has by-election candidates "
            "since 1867."
        ),
        (
            "Poll-by-poll results: use ckan_search_datasets with organization 'elections' "
            "(38th to 44th) or the 45th's per-district files linked from its 'Poll-by-poll' page."
        ),
        "Candidate campaign finance: use elections_financial_returns_ tools.",
    ],
    "fr": [
        (
            "Tableaux officiels d'Élections Canada antérieurs à la 38e (2004) : les 36e et 37e "
            "n'ont pas de fichiers de données sur elections.ca, et ParlInfo de la Bibliothèque "
            "du Parlement répond aux requêtes automatisées par un défi Cloudflare. Pour les 1re "
            "à 42e élections générales (1867 à 2015) par circonscription, utiliser "
            "elections_results_get_historical (totaux par parti d'un jeu de données de recherche "
            "CC0), et pour les noms des candidats, partis et votes de toute élection depuis 1867 "
            "elections_results_get_historical_candidates (jeu de données de recherche CC0 "
            "compilé à partir de ParlInfo, non officiel)."
        ),
        (
            "Tableaux officiels des élections partielles (elections.ca les présente en pages "
            "web) ; elections_results_get_historical_candidates couvre les candidats aux "
            "partielles depuis 1867."
        ),
        (
            "Résultats par bureau de scrutin : utiliser ckan_search_datasets avec l'organisation "
            "« elections » (38e à 44e) ou les fichiers par circonscription de la 45e."
        ),
        "Financement des campagnes des candidats : outils elections_financial_returns_.",
    ],
}


def bad_limit(top: int, lang: str) -> InvalidInput:
    return lang_error(
        InvalidInput,
        lang,
        f"elections_results: limit must be 1 to {top}.",
        f"elections_results : limit doit être compris entre 1 et {top}.",
    )


def bad_offset(lang: str) -> InvalidInput:
    return lang_error(
        InvalidInput,
        lang,
        "elections_results: offset must be 0 or more.",
        "elections_results : offset doit être 0 ou plus.",
    )


def _fold(text: str) -> str:
    return fold_name(text)


def _party_text(cells: list[str]) -> dict[str, str]:
    """The party part of each candidate cell, folded, keyed by the cell's text.

    Elections Canada writes the name and the party into one cell, with nothing between
    them ("Paul Connors Liberal/Libéral", "Connors, Paul Liberal/Libéral"), so a party
    filter on the whole cell also found a candidate surnamed Green. Every cell does end
    with the party's name in both languages: what follows the last "/" is the French name
    alone, and the English name is the words that end each English half sharing that
    French name (read on the saved 38th and 45th files: "Liberal", "Conservative",
    "NDP-New Democratic Party"). That is as far as the format goes: the cell has no mark
    between the candidate's name and the English party name, and this module has no list of
    party names to cut it with. So the filter cannot always read the party alone:

    - a party with one candidate in the table has no second cell to compare with, so its
      whole cell, the candidate's name included, stays searchable (a lone candidate
      surnamed Green is found by party="Green");
    - when every candidate of a party shares their last name (two relatives), that name is
      taken to be part of the party's text.

    get_table says so in the result's limits whenever the party filter reads these cells.
    """
    halves = [cell.rpartition("/") for cell in cells]
    by_french: dict[str, list[list[str]]] = defaultdict(list)
    for english, slash, french in halves:
        if slash:
            by_french[_fold(french)].append(_fold(english).split())
    shared: dict[str, list[str]] = {}
    for french, groups in by_french.items():
        tail = groups[0]
        for words in groups[1:]:
            size = 0
            while size < min(len(tail), len(words)) and tail[-1 - size] == words[-1 - size]:
                size += 1
            tail = tail[len(tail) - size :]
        shared[french] = tail
    text: dict[str, str] = {}
    for cell, (english, slash, french) in zip(cells, halves, strict=True):
        if not slash:
            text[cell] = _fold(cell)
            continue
        words = _fold(english).split()
        text[cell] = f"{' '.join(shared[_fold(french)] or words)}/{_fold(french)}"
    return text


def _election(number: int, lang: str = "en") -> constants.Election:
    if number not in constants.ELECTIONS:
        raise lang_error(
            InvalidInput,
            lang,
            f"elections_results: election must be one of {sorted(constants.ELECTIONS)} "
            "(the 38th to 45th general elections).",
            f"elections_results : election doit être l'une des valeurs "
            f"{sorted(constants.ELECTIONS)} (38e à 45e élections générales).",
        )
    return constants.ELECTIONS[number]


def file_url(election: constants.Election, table_number: int) -> str:
    return constants.SITE + election.folder + election.file_pattern.format(n=table_number)


def _page_in(lang: Lang, path: str) -> str:
    """An elections.ca page in the caller's language: the site takes lang=e or lang=f.

    Checked live 2026-10-03: the 45th summary page and the general elections page
    answer 200 with French titles under lang=f.
    """
    return constants.SITE + (path.replace("&lang=e", "&lang=f") if lang == "fr" else path)


def list_elections(lang: Lang = "en") -> ElectionList:
    tables = [
        TableInfo(table=name, number=num, description=en if lang == "en" else fr)
        for name, (num, en, fr) in constants.TABLES.items()
    ]
    elections = [
        ElectionInfo(election=e.number, date=e.date, page=_page_in(lang, e.page))
        for e in constants.ELECTIONS.values()
    ]
    return ElectionList(
        elections=elections,
        tables=tables,
        not_covered=[french_spacing(n) for n in _NOT_COVERED[lang]]
        if lang == "fr"
        else _NOT_COVERED[lang],
        provenance=make_provenance(
            source=constants.PROVENANCE_SOURCE,
            url=_page_in(lang, "/content.aspx?section=ele&dir=pas&document=ge&lang=e"),
            cached=False,
            schema_name="elections_results.ElectionList",
            coverage=fr_or_en(
                lang,
                "General elections 38 to 45 (2004 to 2025).",
                "38e à 45e élections générales (2004 à 2025).",
            ),
            lang=lang,
        ),
    )


def _first_column(
    columns: Columns, *, starts: tuple[str, ...], avoid: tuple[str, ...] = ()
) -> str | None:
    for name in columns.names:
        low = name.lower()
        if low.startswith(starts) and not any(a in low for a in avoid):
            return name
    return None


async def get_table(
    election: int,
    table: str,
    province: str | None = None,
    district: str | None = None,
    party: str | None = None,
    winners_only: bool = False,
    limit: int = constants.ROWS_LIMIT_DEFAULT,
    offset: int = 0,
    lang: Lang = "en",
) -> ElectionTable:
    edition = _election(election, lang)
    if table not in constants.TABLES:
        raise lang_error(
            InvalidInput,
            lang,
            f"elections_results: table must be one of {list(constants.TABLES)}.",
            f"elections_results : table doit être l'une des valeurs {list(constants.TABLES)}.",
        )
    if not 1 <= limit <= constants.ROWS_LIMIT_MAX:
        raise bad_limit(constants.ROWS_LIMIT_MAX, lang)
    if offset < 0:
        raise bad_offset(lang)

    number, description_en, description_fr = constants.TABLES[table]
    url = file_url(edition, number)
    rows, cached = await fetch_rows(
        url,
        limiter=_LIMITER,
        ttl=constants.CACHE_TTL_SECONDS,
        context=f"elections_results:{election}:{table}",
        allowed_hosts=constants.ALLOWED_HOSTS,
    )
    columns = Columns(rows)
    table_rows = rows

    if province:
        column = _first_column(columns, starts=("province",))
        if column is None:
            raise lang_error(
                InvalidInput,
                lang,
                f"elections_results: table {table!r} has no province column (provinces are "
                "its columns); read the row for the party you want.",
                f"elections_results : le tableau {table!r} n'a pas de colonne de province (les "
                "provinces en sont les colonnes) ; lisez la ligne du parti voulu.",
            )
        # A code ("AB", "48") or a French name becomes the English name's stem first: the
        # column reads "Newfoundland and Labrador/Terre-Neuve-et-Labrador", where a bare
        # "ab" is a piece of "Labrador" and "on" a piece of "Yukon".
        wanted = province_needle(province)
        rows = [r for r in rows if wanted in _fold(r.get(column, ""))]

    closest: str | None = None
    if district:
        column = _first_column(
            columns, starts=("electoral district",), avoid=("number", "numéro", "numero")
        )
        number_column = _first_column(columns, starts=("electoral district number",))
        if column is None:
            raise lang_error(
                InvalidInput,
                lang,
                f"elections_results: table {table!r} has no electoral district.",
                f"elections_results : le tableau {table!r} n'a pas de circonscription.",
            )
        wanted = _fold(district)
        districts = {r.get(column, "") for r in rows}
        rows = [
            r
            for r in rows
            if wanted in _fold(r.get(column, ""))
            or (number_column is not None and wanted == r.get(number_column, "").strip())
        ]
        if not rows:
            closest = closest_note(district, districts, lang)

    party_cell_note: str | None = None
    if party:
        column = _first_column(
            columns, starts=("candidate/", "elected candidate", "political affiliation")
        )
        if column is None:
            raise lang_error(
                InvalidInput,
                lang,
                f"elections_results: table {table!r} has no candidate or party column "
                "to filter (party names are column headers there).",
                f"elections_results : le tableau {table!r} n'a pas de colonne de candidat ou de "
                "parti à filtrer (les noms de parti y sont des en-têtes de colonne).",
            )
        wanted = _fold(party)
        if column.lower().startswith(("candidate/", "elected candidate")):
            # These cells hold the candidate's name and the party, so read the party only.
            # The cells come from the whole table: the party's ending is easier to find
            # in all its candidates than in the few left after the other filters.
            party_of = _party_text([r.get(column, "") for r in table_rows])
            rows = [r for r in rows if wanted in party_of[r.get(column, "")]]
            party_cell_note = fr_or_en(
                lang,
                "The party filter reads the party's name at the end of each candidate cell, "
                "which holds the name and the party as one text. Where a party has only one "
                "candidate in the table, or all its candidates share a last name, that name is "
                "searched too: check the party of each row returned",
                "Le filtre de parti lit le nom du parti à la fin de chaque cellule de "
                "candidat, qui contient le nom et le parti dans un seul texte. Lorsqu'un parti "
                "n'a qu'un seul candidat dans le tableau, ou que tous ses candidats ont le même "
                "nom de famille, ce nom est aussi cherché : vérifiez le parti de chaque ligne "
                "renvoyée",
            )
        else:
            rows = [r for r in rows if wanted in _fold(r.get(column, ""))]

    if winners_only:
        column = _first_column(columns, starts=("majority/",))
        if table != "candidates" or column is None:
            raise lang_error(
                InvalidInput,
                lang,
                "elections_results: winners_only applies to the candidates table.",
                "elections_results : winners_only s'applique au tableau candidates.",
            )
        rows = [r for r in rows if r.get(column, "").strip()]

    total = len(rows)
    page = fit_to_budget(rows[offset : offset + limit])
    truncated = offset + len(page) < total
    given = {
        "province": province,
        "district": district,
        "party": party,
        "winners_only": winners_only or None,
    }
    used = {k: v for k, v in given.items() if v}
    # Filters that each match on their own can still exclude each other (a
    # district outside the province given); say so rather than return a
    # bare empty table.
    no_match = (
        fr_or_en(
            lang,
            f"No row matched all of {used}; check each filter on its own (a district or party "
            "outside the province given matches nothing).",
            f"Aucune ligne ne correspond à tous les filtres {used} ; vérifiez chaque filtre "
            "séparément (une circonscription ou un parti hors de la province donnée ne "
            "correspond à rien).",
        )
        if total == 0 and used
        else None
    )
    return ElectionTable(
        election=election,
        date=edition.date,
        table=table,
        description=description_en if lang == "en" else description_fr,
        file_url=url,
        columns=columns.names,
        rows=page,
        total_rows=total,
        offset=offset,
        truncated=truncated,
        provenance=make_provenance(
            source=constants.PROVENANCE_SOURCE,
            url=url,
            cached=cached,
            schema_name="elections_results.ElectionTable",
            freshness=fr_or_en(
                lang,
                "Official results are final; the 45th general election is the newest.",
                "Les résultats officiels sont définitifs ; la 45e élection générale est la plus "
                "récente.",
            ),
            coverage=fr_or_en(
                lang,
                f"General election {election} ({edition.date}), table {number}.",
                f"{election}e élection générale ({edition.date}), tableau {number}.",
            ),
            limits=join_limits(
                fr_or_en(
                    lang,
                    f"Showing rows {offset + 1} to {offset + len(page)} of {total}; page with "
                    "offset (responses are capped near 200 KB)",
                    f"Lignes {offset + 1} à {offset + len(page)} sur {total} ; paginez avec "
                    "offset (réponses plafonnées à environ 200 Ko)",
                )
                if truncated
                else None,
                no_match,
                closest,
                party_cell_note,
                # The CSV's own (bilingual) headers and its values are kept as published.
                "Les en-têtes (bilingues) et les valeurs sont ceux du fichier d'Élections "
                "Canada, tels que publiés"
                if lang == "fr"
                else None,
            ),
            lang=lang,
        ),
    )
