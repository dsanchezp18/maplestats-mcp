"""Tests for gleif/client.py, on answers recorded from the live LEI API on 2026-12-23.

The fixtures are cut to the fields the client reads plus their neighbours; street lines
were removed. Answers that identify an individual are built here, with an invented name.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from maplestats_mcp.modules.gleif import client, constants
from maplestats_mcp.shared.errors import (
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)

LOBLAW = "5493008LN3O1DIDTSH67"
LOBLAWS_INC = "54930032N1W8C6JJON07"
OLD_WESTON = "549300GEHU6LUSPS7Q65"
NEW_WESTON = "549300FAHC3L1QKNT280"
RECORD = "/api/v1/lei-records"


def fixture(name: str) -> dict[str, Any]:
    path = Path(__file__).parent / "fixtures" / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def named_person(body: dict[str, Any]) -> dict[str, Any]:
    """The same answer with its first record turned into a sole proprietor's."""
    changed = copy.deepcopy(body)
    data = changed["data"]
    entity = (data[0] if isinstance(data, list) else data)["attributes"]["entity"]
    entity["category"] = "SOLE_PROPRIETOR"
    entity["legalName"]["name"] = "Invented Person"
    return changed


@pytest.fixture
def serve(httpx_mock):
    """Answer each API path with a recorded body; collects the queries sent."""
    queries: list[dict[str, list[str]]] = []

    def start(answers: dict[str, Any]) -> list[dict[str, list[str]]]:
        def answer(request: httpx.Request) -> httpx.Response:
            parts = urlsplit(str(request.url))
            queries.append(parse_qs(parts.query))
            body = answers.get(parts.path.removeprefix(RECORD).strip("/"))
            if body is None:
                return httpx.Response(404, html="<html>Not found</html>")
            return httpx.Response(200, json=body)

        httpx_mock.add_callback(answer, is_reusable=True, is_optional=True)
        return queries

    return start


async def test_search_by_name_gives_the_federal_corporation_id(serve):
    queries = serve({"": fixture("search_loblaw")})
    result = await client.search_entities("Loblaw")
    [loblaw] = result.entities
    assert loblaw.lei == LOBLAW
    assert loblaw.registry == "Corporations Canada (federal)"
    assert loblaw.registry_number == "012676-4"
    assert loblaw.federal_corporation_id == "126764"
    assert result.total_matches == 1
    assert queries[0]["filter[entity.legalAddress.country]"] == ["CA"]
    assert queries[0]["filter[entity.category]"] == ["!SOLE_PROPRIETOR"]
    assert result.provenance.as_of is not None
    assert result.provenance.as_of.date().isoformat() == "2026-12-23"
    assert "independent of GLEIF" in (result.provenance.licence or "")
    assert result.provenance.commercial_use == "allowed"


async def test_search_filters_are_cleaned_of_the_api_operators(serve):
    queries = serve({"": fixture("search_loblaw")})
    await client.search_entities("!METRO, INC..", province="Québec", status="issued")
    assert queries[0]["filter[entity.names]"] == ["METRO INC"]
    assert queries[0]["filter[entity.addresses.region]"] == ["CA-QC"]
    assert queries[0]["filter[registration.status]"] == ["ISSUED"]


@pytest.mark.parametrize(
    ("given", "sent"),
    [
        ("126764", "126764,012676-4"),
        ("15937710", "15937710,1593771-0"),
        ("012676-4", "012676-4"),
        ("1140290041", "1140290041"),
        ("BC1505127", "BC1505127"),
        ("1,!2", "12"),
    ],
)
def test_registry_numbers_are_searched_in_both_federal_spellings(given, sent):
    assert client._number_filter(given) == sent


async def test_a_lapsed_lei_is_flagged_in_both_languages(serve):
    serve({"": fixture("search_bce")})
    english = await client.search_entities("BCE Inc", limit=2)
    french = await client.search_entities("BCE Inc", limit=2, lang="fr")
    assert english.entities[0].lapsed
    assert any("may be out of date" in note for note in english.notes)
    assert any("peuvent être périmées" in note for note in french.notes)


async def test_every_result_states_what_the_data_cover(serve):
    serve({"": fixture("search_loblaw")})
    english = await client.search_entities("Loblaw")
    french = await client.search_entities("Loblaw", lang="fr")
    assert "Only entities that hold" in english.notes[0]
    assert "not share ownership" in english.notes[1]
    assert "independent of GLEIF" in english.notes[2]
    assert "indépendant de la GLEIF" in french.notes[2]
    assert "Seules les entités qui détiennent" in french.notes[0]
    assert "pas la propriété des actions" in french.notes[1]
    assert french.entities[0].registry == "Corporations Canada (fédéral)"


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"name": " , "},
        {"name": ",", "province": "ON"},
        {"name": "x", "province": "Texas"},
        {"name": "x", "limit": 51},
        {"name": "x", "limit": 50, "page": 201},
    ],
)
async def test_bad_searches_are_refused_before_any_request(arguments):
    with pytest.raises(InvalidInput):
        await client.search_entities(**arguments)
    with pytest.raises(InvalidInput, match="^Entrée invalide"):
        await client.search_entities(**arguments, lang="fr")


async def test_a_sole_proprietor_is_never_returned(serve):
    serve({"": named_person(fixture("search_loblaw")), LOBLAW: named_person(fixture("loblaw"))})
    found = await client.search_entities("Invented Person")
    assert found.entities == []
    with pytest.raises(NotFound, match="natural person") as refused:
        await client.get_entity(LOBLAW)
    assert "Invented" not in str(refused.value)
    with pytest.raises(NotFound, match="personne physique"):
        await client.get_ownership(LOBLAW, lang="fr")


async def test_a_retired_record_points_to_its_successor(serve):
    serve({OLD_WESTON: fixture("weston_retired")})
    result = await client.get_entity(OLD_WESTON.lower())
    assert result.entity.registration_status == "RETIRED"
    assert result.entity.entity_status == "INACTIVE"
    assert result.successor_leis == [NEW_WESTON]
    assert any("succeeded" in note for note in result.notes)


async def test_unknown_and_malformed_leis(serve):
    serve({})
    with pytest.raises(NotFound, match="no record"):
        await client.get_entity("5493008LN3O1DIDTSH68")
    with pytest.raises(InvalidInput, match="20-character"):
        await client.get_entity("Loblaw")


async def test_a_missing_parent_returns_the_exception_and_its_meaning(serve):
    answers = {
        LOBLAW: fixture("loblaw"),
        f"{LOBLAW}/direct-parent-reporting-exception": fixture("loblaw_direct_exception"),
        f"{LOBLAW}/ultimate-parent-reporting-exception": fixture("loblaw_ultimate_exception"),
    }
    # The free text of an exception can name people: it is not returned.
    answers[f"{LOBLAW}/direct-parent-reporting-exception"]["data"]["attributes"]["reference"] = [
        "Invented Person"
    ]
    serve(answers)
    english = await client.get_ownership(LOBLAW)
    french = await client.get_ownership(LOBLAW, lang="fr")
    assert [p.level for p in english.parents] == ["direct", "ultimate"]
    assert {p.answer for p in english.parents} == {"exception"}
    assert {p.exception_code for p in english.parents} == {"NO_KNOWN_PERSON"}
    assert "no known person controls it" in (english.parents[0].exception_meaning or "")
    assert "aucune personne connue" in (french.parents[0].exception_meaning or "")
    assert any("not the same as no owner" in note for note in english.notes)
    assert "Invented" not in english.model_dump_json()


async def test_parents_on_file(serve):
    serve(
        {
            LOBLAWS_INC: fixture("loblaws"),
            f"{LOBLAWS_INC}/direct-parent": fixture("loblaw"),
            f"{LOBLAWS_INC}/ultimate-parent": fixture("loblaw"),
            f"{LOBLAWS_INC}/direct-parent-relationship": fixture("loblaws_direct_relationship"),
            f"{LOBLAWS_INC}/ultimate-parent-relationship": fixture("loblaws_ultimate_relationship"),
        }
    )
    result = await client.get_ownership(LOBLAWS_INC)
    for parent in result.parents:
        assert parent.answer == "parent"
        assert parent.entity is not None and parent.entity.lei == LOBLAW
        assert parent.relationship_status == "ACTIVE"
        assert parent.corroboration == "ENTITY_SUPPLIED_ONLY"
    assert not any("no owner" in note for note in result.notes)


async def test_a_parent_who_is_a_person_is_withheld(serve):
    person = named_person(fixture("loblaw"))
    serve(
        {
            LOBLAWS_INC: fixture("loblaws"),
            f"{LOBLAWS_INC}/direct-parent": person,
            f"{LOBLAWS_INC}/ultimate-parent": person,
            f"{LOBLAWS_INC}/direct-parent-relationship": fixture("loblaws_direct_relationship"),
            f"{LOBLAWS_INC}/ultimate-parent-relationship": fixture("loblaws_ultimate_relationship"),
        }
    )
    result = await client.get_ownership(LOBLAWS_INC)
    assert {p.answer for p in result.parents} == {"withheld"}
    assert "Invented" not in result.model_dump_json()


async def test_nothing_on_file_is_said_as_such(serve):
    record = fixture("loblaw")
    record["data"]["relationships"] = {}
    serve({LOBLAW: record})
    parents = await client.get_ownership(LOBLAW)
    assert {p.answer for p in parents.parents} == {"not_reported"}
    children = await client.get_ownership(LOBLAW, "children")
    assert children.children_total == 0
    assert any("may still have" in note for note in children.notes)


async def test_children_with_their_totals(serve):
    children = fixture("loblaw_direct_children")
    children["meta"]["pagination"]["total"] = 30
    queries = serve(
        {
            LOBLAW: fixture("loblaw"),
            f"{LOBLAW}/direct-children": children,
            f"{LOBLAW}/ultimate-children": fixture("loblaw_ultimate_children"),
        }
    )
    result = await client.get_ownership(LOBLAW, "children", limit=1)
    assert [child.lei for child in result.children] == [LOBLAWS_INC]
    assert result.children_total == 30
    assert result.ultimate_children_total == 5
    assert any("first 1 of 30" in note for note in result.notes)
    assert ["1"] in [query.get("page[size]") for query in queries]


async def test_children_who_are_persons_are_counted_not_named(serve):
    serve(
        {
            LOBLAW: fixture("loblaw"),
            f"{LOBLAW}/direct-children": named_person(fixture("loblaw_direct_children")),
            f"{LOBLAW}/ultimate-children": fixture("loblaw_ultimate_children"),
        }
    )
    result = await client.get_ownership(LOBLAW, "children", lang="fr")
    assert result.children == []
    assert any("personnes physiques" in note for note in result.notes)
    assert "Invented" not in result.model_dump_json()


@pytest.mark.parametrize("limit", [0, 201])
async def test_children_limit_is_the_api_page_ceiling(limit):
    with pytest.raises(InvalidInput):
        await client.get_ownership(LOBLAW, "children", limit=limit)


@pytest.mark.parametrize(
    ("status", "error"),
    [(400, UpstreamError), (429, UpstreamUnavailable), (503, UpstreamUnavailable)],
)
async def test_http_errors_are_typed(httpx_mock, status, error):
    httpx_mock.add_response(status_code=status, text="refused", is_reusable=True)
    with pytest.raises(error, match=str(status)):
        await client.get_entity(LOBLAW)


async def test_a_timeout_is_unavailable(httpx_mock):
    httpx_mock.add_exception(httpx.ReadTimeout("slow"), is_reusable=True)
    with pytest.raises(UpstreamUnavailable, match="répondu à temps"):
        await client.get_entity(LOBLAW, lang="fr")


def test_the_limiter_stays_below_the_documented_sixty_a_minute():
    per_minute = constants.RATE_LIMIT_CAPACITY + 60 * constants.RATE_LIMIT_PER_SECOND
    assert per_minute < 60


def test_every_exception_code_is_explained_without_saying_no_owner():
    for english, french in constants.EXCEPTIONS.values():
        assert english and french
        assert "no owner" not in english and "aucun propriétaire" not in french
