"""Tests for the candidate-level historical results (Sevi, Who Runs?).

The file is built here with the live file's real column layout and rows taken
from it (a 2000 Newfoundland riding and a 1867 Halifax row), since the live
file is 16.6 MB.
"""

from __future__ import annotations

import httpx
import pytest

from maplestats_mcp.modules.elections_results import candidates
from maplestats_mcp.shared.errors import InvalidInput, UpstreamError, UpstreamUnavailable

_HEADER = (
    "id\tparliament\tyear\ttype_elxn\telected\tcandidate_name\tedate\tincumbent\tgender"
    "\tbirth_year\tcountry_birth\tlgbtq2_out\tindigenousorigins\toccupation\tlawyer"
    "\tcensuscategory\triding_id\triding\tprovince\tvotes\tpercent_votes\tacclaimed"
    "\tswitcher\tmultiple_candidacy\tparty_raw\tparty_minor_group\tparty_major_group"
    "\tgov_party_raw\tgov_minor_group\tgov_major_group\tnum_candidates"
)


def _line(**values: str) -> str:
    row: dict[str, str] = {name: "" for name in _HEADER.split("\t")}
    row.update(values)
    return "\t".join(row[c] for c in _HEADER.split("\t"))


_ROWS = [
    _line(
        id="5100",
        parliament="37",
        year="2000",
        type_elxn="General",
        elected="Not elected",
        candidate_name='"DAY, Judy"',
        edate="2000-11-27",
        incumbent="Not incumbent",
        gender="F",
        occupation="retired registered nurse",
        riding="ST. JOHN'S EAST",
        province="Newfoundland and Labrador",
        votes="254",
        percent_votes="0.57263952",
        acclaimed="Not acclaimed",
        party_raw="Independent",
    ),
    _line(
        id="7",
        parliament="37",
        year="2000",
        type_elxn="General",
        elected="Elected",
        candidate_name="HEARN, Loyola",
        edate="2000-11-27",
        incumbent="Incumbent",
        gender="M",
        riding="ST. JOHN'S WEST",
        province="Newfoundland and Labrador",
        votes="11392",
        percent_votes="35.481358",
        acclaimed="Not acclaimed",
        party_raw="Progressive Conservative",
    ),
    _line(
        id="26093",
        parliament="1",
        year="1867",
        type_elxn="General",
        elected="Elected",
        candidate_name="POWER,",
        edate="1867-08-07",
        riding="HALIFAX",
        province="Nova Scotia",
        votes="2367",
        percent_votes="26.125828",
        acclaimed="Not acclaimed",
        party_raw="Anti-Confederate",
    ),
    _line(
        id="9",
        parliament="37",
        year="2002",
        type_elxn="By-election",
        elected="Elected",
        candidate_name="ZED, Quebec",
        riding="MONTRÉAL",
        province="Quebec",
        votes="",
        percent_votes="",
        acclaimed="Acclaimed",
        party_raw="Liberal",
    ),
]
_BODY = "\n".join([_HEADER, *_ROWS]).encode("utf-8")


@pytest.fixture
def dataset(httpx_mock):
    httpx_mock.add_response(
        url=candidates.DATASET_FILE_URL,
        status_code=303,
        headers={"location": "https://dvn-cloud-iqss.s3.amazonaws.com/who-runs.tab"},
    )
    httpx_mock.add_response(
        url="https://dvn-cloud-iqss.s3.amazonaws.com/who-runs.tab", content=_BODY
    )


async def test_candidate_rows_carry_names_party_and_votes(dataset):
    result = await candidates.get_candidates(election=37)
    assert result.total_candidates == 2 and result.elected_in_selection == 1
    first = result.candidates[0]
    assert first.candidate_name == "DAY, Judy" and first.party == "Independent"
    assert first.votes == 254 and first.vote_share_percent == pytest.approx(0.5726, abs=1e-3)
    assert first.incumbent is False and first.gender == "F" and not first.elected
    assert "CC0" in result.licence and "10.7910/DVN/ABFNSQ" in result.citation


async def test_filters_and_winners_only(dataset):
    result = await candidates.get_candidates(year=2000, riding="st. john's", winners_only=True)
    assert [c.candidate_name for c in result.candidates] == ["HEARN, Loyola"]
    assert result.candidates[0].incumbent is True


async def test_first_election_and_blank_fields(dataset):
    result = await candidates.get_candidates(election=1, province="nova")
    assert result.candidates[0].riding == "HALIFAX"
    assert result.candidates[0].incumbent is None and result.candidates[0].gender is None


async def test_province_codes_and_french_names(dataset):
    # "AB" is a substring of "Labrador": it must mean Alberta, not Newfoundland.
    assert (
        await candidates.get_candidates(province="AB", election_type="all")
    ).total_candidates == 0
    nl = await candidates.get_candidates(province="nl", year=2000)
    assert nl.candidates and {c.province for c in nl.candidates} == {"Newfoundland and Labrador"}
    for given in ("NS", "12", "Nouvelle-Écosse"):
        result = await candidates.get_candidates(election=1, province=given)
        assert result.candidates[0].riding == "HALIFAX", given


async def test_by_elections_are_separate_and_accent_insensitive(dataset):
    general = await candidates.get_candidates(year=2002)
    assert general.total_candidates == 0
    by = await candidates.get_candidates(year=2002, election_type="by-election", riding="montreal")
    assert by.candidates[0].acclaimed and by.candidates[0].votes is None
    every = await candidates.get_candidates(election_type="all", limit=2)
    assert every.total_candidates == 4 and every.truncated


async def test_year_that_contradicts_the_election_is_invalid(dataset):
    # Live 2026-10-03: year=2000 with election=36 (held in 1997) returned 0 rows.
    with pytest.raises(InvalidInput, match="election 37 .* held in 2000, not 1997"):
        await candidates.get_candidates(election=37, year=1997)
    agreed = await candidates.get_candidates(election=37, year=2000)
    assert agreed.total_candidates == 2
    # A by-election year inside the parliament is fine for by-election rows.
    by = await candidates.get_candidates(election=37, year=2002, election_type="by-election")
    assert by.total_candidates == 1
    with pytest.raises(InvalidInput, match="2002"):
        await candidates.get_candidates(election=37, year=2000, election_type="by-election")


async def test_french_messages_and_provenance(dataset):
    result = await candidates.get_candidates(election=37, lang="fr")
    assert result.candidates[0].candidate_name == "DAY, Judy"
    assert result.licence == "CC0 1.0 (dévouement au domaine public)"
    assert "en anglais seulement" in (result.provenance.limits or "")
    assert (result.provenance.coverage or "").startswith("Compilé par l'auteur")
    with pytest.raises(InvalidInput, match="a eu lieu en 2000, pas en 1997"):
        await candidates.get_candidates(election=37, year=1997, lang="fr")
    with pytest.raises(InvalidInput, match="offset doit être 0 ou plus"):
        await candidates.get_candidates(offset=-1, lang="fr")


async def test_validation_errors():
    with pytest.raises(InvalidInput):
        await candidates.get_candidates(election=0)
    with pytest.raises(InvalidInput):
        await candidates.get_candidates(limit=0)
    with pytest.raises(InvalidInput):
        await candidates.get_candidates(offset=-1)


async def test_unexpected_layout_is_an_upstream_error(httpx_mock):
    httpx_mock.add_response(url=candidates.DATASET_FILE_URL, content=b"a\tb\n1\t2\n")
    with pytest.raises(UpstreamError):
        await candidates.get_candidates()


class _CountingStream(httpx.AsyncByteStream):
    """A body with no Content-Length that counts the chunks the client pulled."""

    def __init__(self, chunks: int, size: int) -> None:
        self.chunks, self.size, self.pulled = chunks, size, 0

    async def __aiter__(self):
        for _ in range(self.chunks):
            self.pulled += 1
            yield b"x" * self.size


async def test_oversized_file_stops_at_the_cap_instead_of_loading_it(httpx_mock, monkeypatch):
    monkeypatch.setattr(candidates, "MAX_FILE_BYTES", 1_000)
    storage = "https://dvn-cloud-iqss.s3.amazonaws.com/who-runs.tab"
    httpx_mock.add_response(
        url=candidates.DATASET_FILE_URL, status_code=303, headers={"location": storage}
    )
    body = _CountingStream(chunks=50, size=500)
    httpx_mock.add_response(url=storage, stream=body)
    with pytest.raises(UpstreamError, match="larger than 1,000 bytes"):
        await candidates.get_candidates()
    assert body.pulled <= 3


async def test_redirect_to_an_unlisted_host_is_refused(httpx_mock):
    httpx_mock.add_response(
        url=candidates.DATASET_FILE_URL,
        status_code=303,
        headers={"location": "https://evil.s3.amazonaws.com/who-runs.tab"},
    )
    with pytest.raises(UpstreamError, match="evil.s3.amazonaws.com"):
        await candidates.get_candidates()
    assert [r.url.host for r in httpx_mock.get_requests()] == ["dataverse.harvard.edu"]


@pytest.mark.parametrize(
    "answer",
    [
        {"status_code": 403},
        {"status_code": 301, "headers": {"location": candidates.STATUS_URL}},
    ],
)
async def test_a_dataverse_outage_is_reported_as_one(httpx_mock, answer):
    """Both answers were seen while the whole site was down (live 2026-12-23)."""
    httpx_mock.add_response(url=candidates.DATASET_FILE_URL, **answer)
    with pytest.raises(UpstreamUnavailable, match="Harvard Dataverse"):
        await candidates.get_candidates(election=30)


async def test_an_unknown_riding_names_the_closest(dataset):
    miss = await candidates.get_candidates(year=2000, riding="St. Johns West")
    assert miss.total_candidates == 0
    assert "ST. JOHN'S WEST" in (miss.provenance.limits or "")
