"""Tests for provincial election results against real payloads saved 2026-10-01.

The fixtures are cut from the live files, with their original fields and quirks:
qc_2026.json, qc_2022.json and qc_2012.json (Elections Quebec, three, three and one ridings),
ab_results_2023.html and ab_winners_2023.html (Elections Alberta's unbalanced
upper-case HTML, three divisions including one with two independents in one cell),
bc_by_va.csv (Windows-1252 with a byte order mark, one district in 2020, one
by-election row that must be ignored, and a candidate with an accent) and
bc_by_place.csv (UTF-8, two districts in 2024).
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from maplestats_mcp.modules.elections_provincial import (
    alberta,
    british_columbia,
    client,
    constants,
    quebec,
)
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError

_HERE = Path(__file__).parent


def _bytes(name: str) -> bytes:
    return (_HERE / name).read_bytes()


QC_2026 = quebec.file_url("2026-10-05")
QC_2022 = quebec.file_url("2022-10-03")
QC_2012 = quebec.file_url("2012-09-04")
AB_PAGE = alberta.results_url("101")
AB_WINNERS = alberta.winners_url("101")


def _mock_alberta(httpx_mock):
    httpx_mock.add_response(url=AB_PAGE, content=_bytes("ab_results_2023.html"))
    httpx_mock.add_response(url=AB_WINNERS, content=_bytes("ab_winners_2023.html"))


# --- listing and input checks -------------------------------------------------------------


def test_list_elections_covers_three_provinces_and_blocks_ontario():
    listing = client.list_elections()
    by_province = {p: [e for e in listing.elections if e.province == p] for p in ("qc", "ab", "bc")}
    assert len(by_province["qc"]) == 15 and by_province["qc"][0].date == "2026-10-05"
    assert by_province["qc"][0].seats == 127 and by_province["qc"][1].seats == 125
    assert [e.date[:4] for e in by_province["ab"]] == ["2023", "2019", "2015", "2012", "2008"]
    assert by_province["bc"][0].seats == 93
    assert [b.province for b in listing.blocked] == ["on"]
    assert "automated access" in listing.blocked[0].reason
    assert client.list_elections("bc", "fr").elections[0].province_name == "Colombie-Britannique"
    assert len(client.list_elections("ab").elections) == 5


async def test_ontario_and_unknown_inputs_are_invalid():
    with pytest.raises(InvalidInput, match="Ontario"):
        await client.get_results("on")
    with pytest.raises(InvalidInput, match="province"):
        await client.get_results("nb")
    with pytest.raises(InvalidInput, match="election must be"):
        await client.get_results("qc", "1999")
    with pytest.raises(InvalidInput, match="limit"):
        await client.get_results("qc", limit=0)
    with pytest.raises(InvalidInput, match="offset"):
        await client.get_results("qc", offset=-1)


# --- Quebec -------------------------------------------------------------------------------


def test_quebec_parse_reads_names_parties_and_the_winner():
    districts = quebec.parse(_bytes("qc_2022.json"))
    assert [d.name for d in districts] == ["Abitibi-Est", "Gaspé", "Mercier"]
    first = districts[0]
    assert (first.number, first.electors, first.valid_votes, first.rejected_ballots) == (
        "648",
        33723,
        20695,
        404,
    )
    winner = first.candidates[0]
    assert winner.name == "Pierre Dufour" and winner.elected and winner.votes == 9762
    assert winner.party == "Coalition avenir Québec - L'équipe François Legault"
    assert winner.party_code == "C.A.Q.-E.F.L." and winner.share == 47.17
    assert sum(c.elected for c in first.candidates) == 1


def test_quebec_parse_handles_the_older_file_layout():
    districts = quebec.parse(_bytes("qc_2012.json"))
    assert districts[0].candidates[0].name == "Élizabeth Larouche"
    assert districts[0].candidates[0].party == "Parti québécois"
    assert districts[0].number == "579"


def test_quebec_parse_rejects_a_file_without_ridings():
    with pytest.raises(UpstreamError):
        quebec.parse(b'{"statistiques": {}}')
    with pytest.raises(UpstreamError):
        quebec.parse(b"<html>not json</html>")


async def test_quebec_district_filter_ignores_accents(httpx_mock):
    httpx_mock.add_response(url=QC_2022, content=_bytes("qc_2022.json"))
    result = await client.get_results("qc", "2022", district="gaspe", winners_only=True)
    assert result.total_rows == 1
    row = result.rows[0]
    assert row.district == "Gaspé" and row.candidate == "Stéphane Sainte-Croix"
    assert row.party_code == "C.A.Q.-E.F.L." and row.elected
    assert result.districts[0].electors == 30190 and result.districts[0].turnout == 60.96
    # Quebec publishes its turnout, valid votes and shares.
    assert not result.districts[0].turnout_computed
    assert not result.districts[0].valid_votes_computed and not row.vote_share_computed
    assert result.districts[0].winner == "Stéphane Sainte-Croix"
    assert result.provenance.url == QC_2022
    assert "Élections Québec" in result.attribution


async def test_quebec_party_candidate_and_number_filters(httpx_mock):
    httpx_mock.add_response(url=QC_2022, content=_bytes("qc_2022.json"))
    by_code = await client.get_results("qc", "2022-10-03", party="caq")
    assert by_code.total_rows == 3 and all(r.party_code == "C.A.Q.-E.F.L." for r in by_code.rows)
    by_name = await client.get_results("qc", "2022", party="quebec solidaire")
    assert by_name.total_rows == 3
    by_candidate = await client.get_results("qc", "2022", candidate="meganne perry")
    assert by_candidate.total_rows == 1
    assert by_candidate.rows[0].candidate == "Méganne Perry Mélançon"
    by_number = await client.get_results("qc", "2022", district="350")
    assert {r.district for r in by_number.rows} == {"Mercier"}


async def test_quebec_defaults_to_the_latest_election(httpx_mock):
    httpx_mock.add_response(url=QC_2026, content=_bytes("qc_2026.json"))
    result = await client.get_results("qc", winners_only=True)
    assert result.election_date == "2026-10-05"
    assert "127 districts" in (result.provenance.coverage or "")
    # Vachon was won by 3 votes (10,023 to 10,020).
    assert [(r.district, r.candidate, r.votes) for r in result.rows] == [
        ("Abitibi-Est", "Stéphane Tremblay", 7192),
        ("Vachon", "Stephan Fogaing", 10023),
        ("Laurier-Dorion", "Andrés Fontecilla", 14577),
    ]
    vachon = result.districts[1]
    assert (vachon.valid_votes, vachon.rejected_ballots, vachon.turnout) == (36431, 730, 68.43)


async def test_quebec_2026_codes_without_dots_answer_to_each_abbreviation(httpx_mock):
    httpx_mock.add_response(url=QC_2026, content=_bytes("qc_2026.json"))

    async def codes(party: str) -> set[str | None]:
        found = await client.get_results("qc", "2026", party=party)
        return {r.party_code for r in found.rows}

    assert await codes("PLQ") == await codes("qlp") == {"PLQ/QLP"}
    assert await codes("CQ") == {"CQ-EMO"}
    assert await codes("PCOQ") == await codes("conservateur") == {"PCOQ"}
    # In 2026 "PCQ" is the Parti communiste's code and one of the Parti canadien's.
    assert await codes("PCQ") == {"PCQ", "PCQ/CPQ"}


async def test_quebec_pages_through_the_rows(httpx_mock):
    httpx_mock.add_response(url=QC_2022, content=_bytes("qc_2022.json"))
    result = await client.get_results("qc", "2022", limit=2)
    assert result.election_date == "2022-10-03" and len(result.rows) == 2
    assert result.truncated and result.provenance.limits
    rest = await client.get_results("qc", "2022", limit=2, offset=2)
    assert rest.rows[0].candidate == "Benjamin Gingras" and rest.offset == 2
    assert rest.provenance.cached


async def test_quebec_seat_summary_adds_up(httpx_mock):
    httpx_mock.add_response(url=QC_2022, content=_bytes("qc_2022.json"))
    summary = await client.get_seats("qc", "2022")
    assert summary.seats_contested == 3 and summary.seats_decided == 3
    assert summary.total_valid_votes == 20695 + 18219 + 27363
    assert sum(p.seats for p in summary.parties) == 3
    assert summary.parties[0].seats == 2
    assert summary.parties[0].vote_share == pytest.approx(
        100 * summary.parties[0].votes / summary.total_valid_votes, abs=0.01
    )


async def test_french_notes_errors_and_provenance(httpx_mock):
    listing = client.list_elections(lang="fr")
    assert listing.blocked[0].reason.startswith("Les conditions d'utilisation")
    assert not any("propriétaire du projet" in n for n in listing.notes)
    assert (listing.provenance.coverage or "").startswith("Élections générales\xa0: Québec")
    assert (listing.provenance.licence or "").startswith("Les conditions varient")
    with pytest.raises(InvalidInput, match=r"^Entrée invalide\xa0: elections_provincial\xa0: l'"):
        await client.get_results("on", lang="fr")
    with pytest.raises(InvalidInput, match="election doit être l'une de ces dates"):
        await client.get_results("qc", "1999", lang="fr")
    httpx_mock.add_response(url=QC_2022, content=_bytes("qc_2022.json"))
    result = await client.get_results("qc", "2022", limit=2, lang="fr")
    assert result.attribution.startswith("Source\xa0: Élections Québec")
    limits = result.provenance.limits or ""
    assert limits.startswith("Lignes 1 à 2 sur") and "tels qu'Élections Québec" in limits
    assert (result.provenance.freshness or "").startswith("Les résultats officiels")
    seats = await client.get_seats("qc", "2022", lang="fr")
    assert (seats.provenance.coverage or "") == "Élection générale du 2022-10-03, Québec."


async def test_french_frame_for_a_source_error(httpx_mock):
    httpx_mock.add_response(url=QC_2012, status_code=404)
    with pytest.raises(NotFound, match="la source provinciale n'a pas pu être lue"):
        await client.get_results("qc", "2012", lang="fr")


async def test_missing_file_is_not_found(httpx_mock):
    httpx_mock.add_response(url=QC_2012, status_code=404)
    with pytest.raises(NotFound):
        await client.get_results("qc", "2012")


async def test_upstream_server_error_is_typed(httpx_mock):
    httpx_mock.add_response(url=QC_2012, status_code=500, is_reusable=True)
    with pytest.raises(UpstreamError):
        await client.get_results("qc", "2012")


# --- Alberta ------------------------------------------------------------------------------


def test_alberta_parse_names_winners_and_drops_zero_columns():
    winners = alberta.parse_winners(_bytes("ab_winners_2023.html").decode("utf-8"))
    assert winners["01"] == ("DIANA BATTEN", 10959)
    districts = alberta.parse_results(_bytes("ab_results_2023.html").decode("utf-8"), winners)
    acadia = districts[0]
    assert (acadia.name, acadia.number, acadia.turnout, acadia.valid_votes) == (
        "CALGARY-ACADIA",
        "01",
        65.3,
        22562,
    )
    assert [c.party_code for c in acadia.candidates] == ["NDP", "GPA", "SM", "UCP", "WLC", "IND"]
    ndp = acadia.candidates[0]
    assert ndp.name == "DIANA BATTEN" and ndp.elected and ndp.party == "ALBERTA NDP"
    assert ndp.share == 48.57
    assert all(c.name is None for c in acadia.candidates[1:])


def test_alberta_parse_splits_two_independents_in_one_cell():
    winners = alberta.parse_winners(_bytes("ab_winners_2023.html").decode("utf-8"))
    districts = alberta.parse_results(_bytes("ab_results_2023.html").decode("utf-8"), winners)
    wood_buffalo = districts[2]
    independents = [c for c in wood_buffalo.candidates if c.party_code == "IND"]
    assert sorted(c.votes for c in independents) == [331, 625]
    assert wood_buffalo.candidates[2].name == "TANY YAO"


def test_alberta_parse_rejects_a_page_without_the_table():
    with pytest.raises(UpstreamError):
        alberta.parse_results("<html><body>maintenance</body></html>", {})
    page = _bytes("ab_results_2023.html").decode("utf-8")
    first_row = page.index("orResultsED.cfm")
    cell = '<TD style="text-align:right;">'
    cut = page.index(cell, first_row)
    broken = page[:cut] + page[cut + len(cell) :]
    with pytest.raises(UpstreamError, match="cells"):
        alberta.parse_results(broken, {})


async def test_alberta_results_and_seats(httpx_mock):
    _mock_alberta(httpx_mock)
    result = await client.get_results("ab", "2023", party="ucp", winners_only=True)
    assert [r.district for r in result.rows] == ["FORT MCMURRAY-WOOD BUFFALO"]
    assert result.rows[0].candidate == "TANY YAO" and result.rows[0].district_number == "61"
    seats = await client.get_seats("ab", "2023-05-29")
    assert seats.seats_decided == 3
    names = {p.party: p.seats for p in seats.parties}
    assert names["ALBERTA NDP"] == 2 and names["UNITED CONSERVATIVE PARTY"] == 1
    independents = next(p for p in seats.parties if p.party == "INDEPENDENT")
    assert independents.candidates == 3 and independents.seats == 0
    assert "not an official version" in seats.attribution


# --- British Columbia ---------------------------------------------------------------------


def test_bc_parse_sums_votes_and_ignores_by_elections():
    by_year = british_columbia.parse(_bytes("bc_by_va.csv"))
    assert list(by_year) == ["2020"]
    abbotsford, chilliwack = by_year["2020"]
    assert (abbotsford.name, abbotsford.number) == ("Abbotsford South", "ABS")
    assert abbotsford.candidates[0].name == "Bruce Banman" and abbotsford.candidates[0].elected
    assert sum(c.votes for c in abbotsford.candidates) == abbotsford.valid_votes
    assert abbotsford.rejected_ballots is not None and abbotsford.rejected_ballots > 0
    assert [c.votes for c in abbotsford.candidates] == sorted(
        (c.votes for c in abbotsford.candidates), reverse=True
    )
    assert chilliwack.candidates[0].name == "Eli Gagné"


def test_bc_parse_reads_the_voting_place_file():
    by_year = british_columbia.parse(_bytes("bc_by_place.csv"))
    assert list(by_year) == ["2024"]
    vancouver = by_year["2024"][1]
    assert vancouver.name == "Vancouver-Hastings"
    assert vancouver.candidates[0].name == "Niki Sharma" and vancouver.candidates[0].elected
    assert vancouver.candidates[0].party == "BC NDP"


def test_bc_parse_rejects_an_unexpected_file():
    with pytest.raises(UpstreamError):
        british_columbia.parse(b"A,B\n1,2\n")


def test_bc_files_follow_the_year():
    assert british_columbia.file_url("2024") == constants.BC_FILE_BY_PLACE
    assert british_columbia.file_url("2017") == constants.BC_FILE_BY_VA


async def test_bc_results_use_one_download_for_several_calls(httpx_mock):
    httpx_mock.add_response(url=constants.BC_FILE_BY_VA, content=_bytes("bc_by_va.csv"))
    first = await client.get_results("bc", "2020", candidate="gagne")
    assert first.total_rows == 1 and first.rows[0].candidate == "Eli Gagné"
    assert first.rows[0].party == "Libertarian" and first.rows[0].party_code is None
    second = await client.get_results("bc", "2020-10-24", district="abbotsford", winners_only=True)
    assert second.rows[0].candidate == "Bruce Banman" and second.provenance.cached
    assert second.districts[0].rejected_ballots is not None
    assert "Elections BC Open Data Licence" in second.attribution


async def test_bc_blank_affiliation_is_labelled_not_unknown(httpx_mock):
    # The live 2024 file has 252 general-election rows with an empty AFFILIATION
    # (12 candidates, e.g. "Bernier, Mike"); seats used to call them "Unknown".
    # The row below follows that layout, in the same file as the fixture.
    blank_row = (
        "2024GEABS0105,2024 Provincial General Election,2024,ABS,Abbotsford South,,,"
        'Clarion Hotel & Conference Centre,2969742,Advance voting,"Bernier, Mike",N,,40,'
        "Valid,N,\r\n"
    )
    body = _bytes("bc_by_place.csv")
    newline = b"\r\n" if b"\r\n" in body else b"\n"
    body = body.rstrip(b"\r\n") + newline + blank_row.replace("\r\n", newline.decode()).encode()
    httpx_mock.add_response(url=constants.BC_FILE_BY_PLACE, content=body)
    seats = await client.get_seats("BC", "2024")
    labels = [p.party for p in seats.parties]
    assert "Unknown" not in labels
    assert constants.NO_AFFILIATION_LABEL in labels
    assert constants.NO_AFFILIATION_LABEL in (seats.provenance.limits or "")
    results = await client.get_results("bc", "2024", candidate="bernier")
    assert results.rows[0].party is None  # the row itself keeps the source's blank


async def test_province_code_is_case_insensitive_and_listing_links_its_own_page(httpx_mock):
    httpx_mock.add_response(url=QC_2022, content=_bytes("qc_2022.json"))
    upper = await client.get_results("QC", "2022", winners_only=True)
    assert upper.province == "qc" and upper.total_rows == 3
    with pytest.raises(InvalidInput, match="province must be one of"):
        await client.get_results("Xx")
    assert client.list_elections("AB").provenance.url == constants.AB_PAGE
    assert client.list_elections("bc").provenance.url == constants.BC_DATASET_PAGE
    assert client.list_elections("sk").provenance.url == constants.SK_PAGE
    assert client.list_elections("mb").provenance.url == constants.MB_PAGE
    assert client.list_elections("qc").provenance.url == constants.QC_PAGE


def test_quebec_parse_null_sections_and_bad_rows_are_typed():
    # null where the 2014+ files have lists, as a defensive check on the
    # list_or_empty paths; a riding without its name is an UpstreamError.
    riding = {
        "nomCirconscription": "Gaspé",
        "numeroCirconscription": 1,
        "nbVoteValide": 10,
        "candidats": None,
    }
    payload = {"statistiques": None, "circonscriptions": [riding]}
    districts = quebec.parse(json.dumps(payload).encode())
    assert districts[0].name == "Gaspé" and districts[0].candidates == []
    with pytest.raises(UpstreamError, match="KeyError"):
        quebec.parse(b'{"statistiques": {}, "circonscriptions": [{"candidats": []}]}')
    with pytest.raises(UpstreamError):
        quebec.parse(b'{"circonscriptions": null}')
    with pytest.raises(UpstreamError):
        quebec.parse(b"[]")


async def test_bc_year_missing_from_the_file_is_an_error(httpx_mock):
    httpx_mock.add_response(url=constants.BC_FILE_BY_VA, content=_bytes("bc_by_place.csv"))
    with pytest.raises(UpstreamError, match="2017"):
        await client.get_results("bc", "2017")


class _CountingStream(httpx.AsyncByteStream):
    """A body with no Content-Length that counts the chunks the client pulled."""

    def __init__(self, chunks: int, size: int) -> None:
        self.chunks, self.size, self.pulled = chunks, size, 0

    async def __aiter__(self):
        for _ in range(self.chunks):
            self.pulled += 1
            yield b"x" * self.size


async def test_bc_oversized_file_stops_at_the_cap_instead_of_loading_it(httpx_mock, monkeypatch):
    monkeypatch.setattr(constants, "BC_MAX_BYTES", 1_000)
    body = _CountingStream(chunks=50, size=500)
    httpx_mock.add_response(url=constants.BC_FILE_BY_VA, stream=body)
    with pytest.raises(UpstreamError, match="larger than 1,000 bytes"):
        await client.get_results("bc", "2020")
    assert body.pulled <= 3


async def test_redirect_to_another_host_is_refused(httpx_mock):
    httpx_mock.add_response(
        url=QC_2022, status_code=302, headers={"Location": "https://evil.example/results.json"}
    )
    with pytest.raises(UpstreamError, match="evil.example"):
        await client.get_results("qc", "2022")
    assert [r.url.host for r in httpx_mock.get_requests()] == ["donnees.electionsquebec.qc.ca"]


def _bc_with_row(votes: str) -> bytes:
    row = (
        "2024GEABS0106,2024 Provincial General Election,2024,ABS,Abbotsford South,,,"
        f'Clarion Hotel & Conference Centre,2969742,Advance voting,"Test, Tom",N,Test Party,{votes},'
        "Valid,N,\r\n"
    )
    body = _bytes("bc_by_place.csv")
    newline = b"\r\n" if b"\r\n" in body else b"\n"
    return body.rstrip(b"\r\n") + newline + row.replace("\r\n", newline.decode()).encode()


def test_bc_votes_with_a_thousands_comma_are_counted():
    by_year = british_columbia.parse(_bc_with_row('"1,234"'))
    district = next(d for d in by_year["2024"] if d.name == "Abbotsford South")
    assert next(c for c in district.candidates if c.name == "Tom Test").votes == 1234


async def test_bc_bad_votes_cell_names_the_file_and_year(httpx_mock):
    httpx_mock.add_response(url=constants.BC_FILE_BY_PLACE, content=_bc_with_row("n/a"))
    with pytest.raises(UpstreamError, match="could not read the BC results file.*for 2024"):
        await client.get_results("bc", "2024")


_PARTIES = [
    ("Manitoba Liberal Party", "Lib."),
    ("Libertarian Party of Manitoba", "LPM"),
    ("Communist Party of Canada - Manitoba", "CPC-M"),
    ("Progressive Conservative Party of Manitoba", "PC"),
    ("Saskatchewan Party", "SP"),
    ("Saskatchewan Progress Party", "SPP"),
    ("Coalition avenir Québec - L'équipe François Legault", "C.A.Q.-E.F.L."),
    ("Parti conservateur du Québec - Équipe Éric Duhaime", "P.C.Q-E.E.D."),
    ("Parti libéral du Québec/Quebec Liberal Party", "P.L.Q./Q.L.P."),
    ("Parti vert du Québec/Green Party of Québec", "P.V.Q./G.P.Q."),
    ("Option nationale", "O.N."),
    ("Independent", "Ind."),
    ("BC NDP", None),
]


def _parties_named(wanted: str) -> set[str | None]:
    keep = client._party_filter(wanted, [code for _name, code in _PARTIES])
    return {code for name, code in _PARTIES if keep(name, code)}


def test_party_filter_decides_by_code_when_the_text_is_a_code():
    # "lib" is the Liberals' own code, so it is not also a piece of "Libertarian".
    assert _parties_named("lib") == {"Lib."}
    assert _parties_named("LIB") == {"Lib."}
    assert _parties_named("PC") == {"PC"}
    assert _parties_named("SP") == {"SP"}
    assert _parties_named("spp") == {"SPP"}
    assert _parties_named("ind") == {"Ind."}
    assert _parties_named("o.n.") == {"O.N."}
    assert _parties_named("on") == {"O.N."}
    # Quebec writes several abbreviations in one dotted code; each one names the party.
    assert _parties_named("caq") == {"C.A.Q.-E.F.L."}
    assert _parties_named("efl") == {"C.A.Q.-E.F.L."}
    assert _parties_named("C.A.Q.-E.F.L.") == {"C.A.Q.-E.F.L."}
    assert _parties_named("pcq") == {"P.C.Q-E.E.D."}
    assert _parties_named("plq") == {"P.L.Q./Q.L.P."}
    assert _parties_named("qlp") == {"P.L.Q./Q.L.P."}
    assert _parties_named("gpq") == {"P.V.Q./G.P.Q."}


def test_party_filter_falls_back_to_names_when_the_text_is_no_code():
    assert _parties_named("progress party") == {"SPP"}
    assert _parties_named("libertarian") == {"LPM"}
    assert _parties_named("communist") == {"CPC-M"}
    assert _parties_named("liberal") == {"Lib.", "P.L.Q./Q.L.P."}
    # Parties with no code (British Columbia) are found by name.
    assert _parties_named("bc ndp") == {None}
    assert _parties_named("ndp") == {None}


def test_party_filter_splits_only_dotted_codes():
    # "M" is not a code of its own: the "-M" of the plain code "CPC-M" is not split off.
    assert client._party_filter("m", ["CPC-M"])(None, "CPC-M") is False
    assert client._party_filter("cpc-m", ["CPC-M"])(None, "CPC-M") is True


@pytest.mark.parametrize(
    ("election", "district", "held"),
    [("2003", "Champlain", "2003-05-20"), ("1994", "Saint-Jean", "1994-10-24")],
)
@pytest.mark.parametrize("lang", ["en", "fr"])
async def test_a_riding_voted_again_after_a_tie_is_dated(
    httpx_mock, election, district, held, lang
):
    # The riding's figures in the 2003 file (live 2026-12-26), those of May 20, beside another.
    ridings = [
        {
            "nomCirconscription": name,
            "numeroCirconscription": number,
            "candidats": [
                {"abreviationPartiPolitique": "P.Q.", "nom": "A", "nbVoteTotal": 10073},
                {"abreviationPartiPolitique": "P.L.Q.", "nom": "B", "nbVoteTotal": 9431},
            ],
        }
        for number, name in enumerate((district, "Laviolette"))
    ]
    edition = client._election("qc", election)
    body = json.dumps({"statistiques": {}, "circonscriptions": ridings}).encode()
    httpx_mock.add_response(url=quebec.file_url(edition.source_key), content=body)
    riding = await client.get_results("qc", election, district=district, lang=lang)
    seats = await client.get_seats("qc", election, lang=lang)
    for result in (riding, seats):
        limits = result.provenance.limits or ""
        assert district in limits and held in limits
        assert "limits" in (result.provenance.freshness or "")
    other = await client.get_results("qc", election, district="Laviolette", lang=lang)
    assert held not in (other.provenance.limits or "")
    assert "limits" not in (other.provenance.freshness or "")
