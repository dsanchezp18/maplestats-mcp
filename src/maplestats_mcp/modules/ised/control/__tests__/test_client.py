from __future__ import annotations

import gzip
import json
import os
import time
from pathlib import Path
from typing import Any

import pytest

from maplestats_mcp.modules.ised.control import client, constants, store
from maplestats_mcp.modules.ised.corporations import constants as corporations_constants
from maplestats_mcp.shared.errors import InvalidInput, ModuleUnavailable, NotFound, UpstreamError

# Shaped after the field mapping on Patrick Little's explorer page (2026-12-13):
# BODS 0.4 statements under controlStatements, share bounds as percentages.
_PERSON = {
    "statementId": "s-p1",
    "recordId": "p1",
    "recordType": "person",
    "recordDetails": {"personType": "knownPerson", "names": [{"fullName": "Joshua Daniel Ogden"}]},
}
_SHARES = {
    "statementId": "s-r1",
    "recordId": "r1",
    "recordType": "relationship",
    "recordDetails": {
        "subject": "e1",
        "interestedParty": "p1",
        "interests": [
            {
                "type": "shareholding",
                "directOrIndirect": "direct",
                "details": "INDIVIDUALLY",
                "beneficialOwnershipOrControl": True,
                "share": {"minimum": 50, "maximum": 75},
                "startDate": "2018-01-11",
            }
        ],
    },
}
_CONTROL = {
    "statementId": "s-r2",
    "recordId": "r2",
    "recordType": "relationship",
    "recordDetails": {
        "subject": {"description": "10577596"},
        # The explorer joins relationships to people through this description.
        "interestedParty": {"description": "p1"},
        "interests": [{"type": "otherInfluenceOrControl", "startDate": "2018-01-11"}],
    },
}
_LINES: list[dict[str, Any]] = [
    {
        "corporationNumber": "1057759-6",
        "corporateName": {"legalName": "AVSS - Aerial Vehicle Safety Solutions Inc."},
        "legislation": "CBCA",
        "controlStatements": [_PERSON, _SHARES, _CONTROL],
    },
    {
        "corporationNumber": 2000001,
        "corporateName": {"legalName": "Big Public Co."},
        "legislation": "CBCA",
        "controlStatements": [
            {
                "recordType": "relationship",
                "recordDetails": {
                    "subject": "e2",
                    "interestedParty": {
                        "reason": "subjectExemptFromDisclosure",
                        "description": "PUBLIC_CORP",
                    },
                    "interests": [],
                },
            }
        ],
    },
    {
        "corporationNumber": "0000007",
        "corporateName": {"legalName": "Old NFP"},
        "legislation": "NFP",
    },
]


def _gzip_lines(lines: list[dict[str, Any]]) -> bytes:
    return gzip.compress("".join(json.dumps(line) + "\n" for line in lines).encode())


@pytest.fixture(autouse=True)
def _setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("MAPLE_ISED_CONTROL_CACHE_DIR", str(tmp_path))
    monkeypatch.setenv("MAPLE_ISED_API_KEY", "test-key")
    monkeypatch.setattr(store, "_refresh", None)
    return tmp_path


async def test_lookup_downloads_snapshot_and_groups_interests(httpx_mock, tmp_path):
    httpx_mock.add_response(url=constants.BULK_URL, content=_gzip_lines(_LINES))
    result = await client.get_corporation_control("1057759-6")
    request = httpx_mock.get_request()
    assert request.headers["user-key"] == "test-key"
    assert request.headers["user_key"] == "test-key"
    assert result.corporation_number == "10577596"
    assert result.legal_name == "AVSS - Aerial Vehicle Safety Solutions Inc."
    assert result.legislation == "cbca"
    assert result.notes == []
    assert len(result.individuals) == 1
    person = result.individuals[0]
    assert person.name == "Joshua Daniel Ogden"
    assert person.current is True
    assert [i.interest_type for i in person.interests] == [
        "shareholding",
        "otherInfluenceOrControl",
    ]
    assert person.interests[0].share_minimum == 50
    assert person.interests[0].share_maximum == 75
    assert person.interests[0].details == "INDIVIDUALLY"
    assert result.bods_statements is None
    assert result.registry_url.endswith("corpId=10577596")
    assert "test-key" not in result.provenance.url
    # The raw download is gone; only the Parquet snapshot stays.
    assert [p.name for p in tmp_path.iterdir()] == [f"snapshot_{result.snapshot_date}.parquet"]


async def test_second_lookup_reads_the_snapshot_without_a_request(httpx_mock):
    httpx_mock.add_response(url=constants.BULK_URL, content=_gzip_lines(_LINES))
    await client.get_corporation_control("10577596")
    result = await client.get_corporation_control("2000001", include_bods=True)
    assert len(httpx_mock.get_requests()) == 1
    assert result.provenance.cached is True
    assert result.individuals == []
    assert result.notes[0].code == "PUBLIC_CORP"
    assert result.notes[0].label == "Public corporation exemption"
    assert result.bods_statements is not None


async def test_plain_jsonl_body_is_read_too(httpx_mock):
    # httpx undoes Content-Encoding: gzip itself, so the body may arrive plain.
    body = "".join(json.dumps(line) + "\n" for line in _LINES).encode()
    httpx_mock.add_response(url=constants.BULK_URL, content=body)
    result = await client.get_corporation_control("7")
    assert result.legal_name == "Old NFP"
    assert result.individuals == [] and result.notes == []


async def test_french_note_label(httpx_mock):
    httpx_mock.add_response(url=constants.BULK_URL, content=_gzip_lines(_LINES))
    result = await client.get_corporation_control("2000001", lang="fr")
    assert "sociétés publiques" in result.notes[0].label


async def test_missing_key_says_how_to_get_one(monkeypatch):
    monkeypatch.delenv("MAPLE_ISED_API_KEY")
    with pytest.raises(ModuleUnavailable, match="MAPLE_ISED_API_KEY"):
        await client.get_corporation_control("10577596")


async def test_refused_key(httpx_mock):
    httpx_mock.add_response(url=constants.BULK_URL, status_code=401)
    with pytest.raises(ModuleUnavailable, match="refused"):
        await client.get_corporation_control("10577596")


async def test_export_without_corporation_numbers_is_refused(httpx_mock, tmp_path):
    httpx_mock.add_response(url=constants.BULK_URL, content=_gzip_lines([{"other": 1}]))
    with pytest.raises(UpstreamError, match="shape has changed"):
        await client.get_corporation_control("10577596")
    assert list(tmp_path.glob("*.parquet")) == []


async def test_unknown_corporation(httpx_mock):
    httpx_mock.add_response(url=constants.BULK_URL, content=_gzip_lines(_LINES))
    with pytest.raises(NotFound):
        await client.get_corporation_control("999")


async def test_name_is_refused():
    with pytest.raises(InvalidInput, match="no search by name"):
        await client.get_corporation_control("Joshua Ogden")


async def test_business_number_resolves_through_corporations_lookup(httpx_mock):
    httpx_mock.add_response(
        url=f"{corporations_constants.BASE_URL}/720571892.json?lang=eng",
        json=[{"corporationId": "10577596", "corporationNames": []}, None],
    )
    httpx_mock.add_response(url=constants.BULK_URL, content=_gzip_lines(_LINES))
    result = await client.get_corporation_control("720571892")
    assert result.corporation_number == "10577596"


async def test_stale_snapshot_is_served_while_a_refresh_runs(httpx_mock, tmp_path):
    httpx_mock.add_response(url=constants.BULK_URL, content=_gzip_lines(_LINES))
    first = await client.get_corporation_control("10577596")
    snapshot = tmp_path / f"snapshot_{first.snapshot_date}.parquet"
    old = time.time() - 30 * 86400
    os.utime(snapshot, (old, old))
    httpx_mock.add_response(url=constants.BULK_URL, content=_gzip_lines(_LINES))
    again = await client.get_corporation_control("10577596")
    assert again.individuals[0].name == "Joshua Daniel Ogden"
    assert store._refresh is not None
    await store._refresh
    assert len(httpx_mock.get_requests()) == 2


def test_parse_bods_02_shape():
    statements = [
        {
            "statementID": "a",
            "statementType": "personStatement",
            "statementId": "a",
            "names": [{"fullName": "Ann Lee"}],
            "personType": "knownPerson",
        },
        {
            "statementType": "ownershipOrControlStatement",
            "interestedParty": {"describedByPersonStatement": "a"},
            "interests": [
                {"type": "shareholding", "share": {"exact": 30}, "endDate": "2025-01-01"}
            ],
        },
    ]
    individuals, notes = client.parse_statements(statements)
    assert notes == []
    assert individuals[0].name == "Ann Lee"
    assert individuals[0].current is False
    assert individuals[0].interests[0].share_exact == 30


def test_unresolved_party_is_kept_without_a_name():
    statements = [
        {
            "recordType": "relationship",
            "recordDetails": {
                "interestedParty": {"description": "x-42"},
                "interests": [{"type": "shareholding"}],
            },
        }
    ]
    individuals, notes = client.parse_statements(statements)
    assert notes == []
    assert individuals[0].name is None
    assert individuals[0].person_type == "unspecified"
