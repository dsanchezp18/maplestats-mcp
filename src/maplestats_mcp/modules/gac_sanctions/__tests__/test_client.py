"""The sanctions list client on 17 records cut from the live file (read 2026-12-23).

Thirteen are ships and entities. The four people are the presidents of Russia and Belarus,
Myanmar's former head of state, and one person from South Sudan's regulation, which lists
people only. Quirks of other people's records (a title, a date of birth written as text)
are made by editing those bytes in the test.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from maplestats_mcp.modules.gac_sanctions import client, constants, match, parse
from maplestats_mcp.shared.errors import (
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)

BODY = (Path(__file__).parent / "fixtures" / "sema_lmes.xml").read_bytes()
BOMB = b"""<?xml version="1.0"?>
<!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;">]>
<data-set><record><Country-Pays>&lol2;</Country-Pays></record></data-set>"""
EXTERNAL = b"""<?xml version="1.0"?>
<!DOCTYPE data-set [<!ENTITY file SYSTEM "file:///etc/passwd">]>
<data-set><record><Country-Pays>&file;</Country-Pays></record></data-set>"""


@pytest.fixture
def served(httpx_mock):
    httpx_mock.add_response(
        url=constants.FILE_URL,
        content=BODY,
        headers={"last-modified": "Mon, 14 Dec 2026 20:00:47 GMT"},
    )


async def _matches(query: str, **filters) -> dict[str, str | None]:
    result = await client.search(query=query, **filters)
    return {listing.name: listing.match for listing in result.listings}


# The file ----------------------------------------------------------------------------


def test_kinds_and_cleaned_fields():
    records = {record["name"]: record for record in parse.parse_list(BODY)}
    assert len(records) == 17
    ship = records["M/V Maria"]  # published with a trailing no-break space
    assert (ship["kind"], ship["imo"], ship["date"]) == ("ship", "8517839", "1986")
    assert ship["title"] == ("General Cargo", "Cargo classique")
    assert records["Lukoil PJSC"]["kind"] == "entity"
    assert records["PUTIN, Vladimir Vladimirovich"]["kind"] == "person"
    # Everything is in GivenName for a person with no last name.
    assert records["Than Shwe"]["kind"] == "person"


def test_padded_imo_number_and_wrapped_ship_type():
    body = BODY.replace(b">7612448<", "> 7612448\u00a0<".encode()).replace(
        b"General Cargo/Multi Purpose | Cargo", b"General Cargo/\nMulti Purpose| Cargo"
    )
    ship = next(r for r in parse.parse_list(body) if r["imo"] == "7612448")
    assert ship["title"] == ("General Cargo/ Multi Purpose", "Cargo classique/navire polyvalent")


@pytest.mark.parametrize(
    "body",
    [
        BOMB,
        EXTERNAL,
        BODY[:3000],
        b"<html><body>Maintenance</body></html>",
        b"<data-set></data-set>",
        BODY.replace(b"EntityOrShip-EntiteOuNavire", b"Name-Nom"),
    ],
    ids=["entity bomb", "external entity", "cut off", "web page", "empty", "renamed field"],
)
async def test_a_body_that_is_not_the_list_is_an_error_not_an_empty_answer(httpx_mock, body):
    httpx_mock.add_response(url=constants.FILE_URL, content=body)
    with pytest.raises(UpstreamError, match="not a readable copy"):
        await client.search(query="Lukoil")


async def test_transport_failures_are_typed(httpx_mock, monkeypatch):
    httpx_mock.add_response(url=constants.FILE_URL, status_code=404)
    with pytest.raises(UpstreamError, match="HTTP 404"):
        await client.search(query="Lukoil")
    httpx_mock.add_exception(httpx.ConnectError(""), url=constants.FILE_URL)
    with pytest.raises(UpstreamUnavailable, match="n'a pas répondu"):
        await client.search(query="Lukoil", lang="fr")
    monkeypatch.setattr(constants, "MAX_FILE_BYTES", 1000)
    httpx_mock.add_response(url=constants.FILE_URL, content=BODY)
    with pytest.raises(UpstreamError, match="much larger than expected"):
        await client.search(query="Lukoil")


# Names -------------------------------------------------------------------------------


async def test_exact_in_either_order_and_any_case(served):
    name = "PUTIN, Vladimir Vladimirovich"
    assert (await _matches("vladimir vladimirovich putin"))[name] == "exact"
    assert (await _matches("Putin, Vladimir Vladimirovich"))[name] == "exact"
    assert (await _matches("Vladimirovich Putin Vladimir"))[name] == "same_words"
    assert (await _matches("Vladimir Putin"))[name] == "all_words"
    assert (await _matches("President Vladimir Vladimirovich Putin"))[name] == "name_within_query"


async def test_alias_in_another_script_is_reported_as_an_alias(served):
    result = await client.search(query="Владимир Владимирович ПУТИН")
    listing = result.listings[0]
    assert (listing.match, listing.matched_on) == ("exact", "alias")
    assert listing.matched_text == "Владимир Владимирович Путин"
    assert any("transliterate" in note for note in result.notes)


async def test_accents_are_ignored_on_both_sides(served):
    name = "Public Association – Association of People with Epaulettes “Scutul Poporului”"
    query = "Asociatia Oamenilor cu Epoleti Scutul Poporului"
    assert (await _matches(query))[name] == "all_words"
    french = "Corps des gardiens de la revolution islamique"
    result = await client.search(query=french)
    assert (result.listings[0].match, result.listings[0].matched_on) == ("exact", "name")


async def test_a_different_spelling_is_never_called_exact(served):
    result = await client.search(query="Alexander Lukashenko")
    assert [listing.match for listing in result.listings] == ["similar_spelling"]
    assert result.match_counts is not None
    assert (result.match_counts.similar_spelling, result.match_counts.exact) == (1, 0)
    assert any("not the name asked for" in note for note in result.notes)
    # A published name of two words, spelled another way inside a longer query.
    assert await _matches("Balitiyski III tanker") == {"Balitiyskiy III": "similar_spelling"}


async def test_closest_matches_come_first(served):
    result = await client.search(query="Sberbank")
    assert [(x.name, x.match) for x in result.listings] == [
        ("Sberbank", "exact"),
        ("BPS-Sberbank OJSC", "all_words"),
    ]


def test_short_words_and_numbers_are_not_similar():
    vocabulary = {"kin", "7612449", "mariia"}
    assert match.Query("Kim", vocabulary).best(match.person_variants("Kin", "")) is None
    assert match.Query("7612448", vocabulary).best(match.entity_variants("7612449")) is None
    found = match.Query("Maria", vocabulary).best(match.entity_variants("Mariia"))
    assert found is not None and match.RANKS[found.rank] == "similar_spelling"


def test_alias_text_is_cut_at_its_irregular_separators():
    aliases = "Olga Example, Belarusian: Вольга Прыклад; Russian: Ольга Пример or Ольга Образец"
    texts = {variant.text for variant in match.alias_variants(aliases, person=True)}
    assert {"Olga Example", "Вольга Прыклад", "Ольга Пример", "Ольга Образец"} <= texts


def test_a_cut_inside_an_alias_is_not_an_exact_name():
    # 'EXAMPLE, Olga' is one alias: its halves are not names of their own.
    variants = match.alias_variants("EXAMPLE, Olga", person=True)
    surname = match.Query("Example", set()).best(variants)
    both = match.Query("Olga Example", set()).best(variants)
    assert surname is not None and match.RANKS[surname.rank] == "all_words"
    assert both is not None and match.RANKS[both.rank] == "all_words"
    # A cut that only says what kind of company it is names nobody.
    company = match.alias_variants("Example, Limited Liability Company", person=False)
    assert match.Query("Other Limited Liability Company", set()).best(company) is None


def test_latin_letters_inside_a_cyrillic_word_are_read_as_cyrillic():
    assert match.words("Гарa") == match.words("Гара")


async def test_no_match_is_an_answer_with_its_warning(served):
    result = await client.search(query="Example Person Nobody")
    assert (result.total_matches, result.listings) == (0, [])
    assert any("not sanctioned elsewhere" in note for note in result.notes)
    french = await client.search(query="Example Person Nobody", lang="fr")
    assert any("n'est pas sanctionné ailleurs" in note for note in french.notes)


# Filters -----------------------------------------------------------------------------


@pytest.mark.parametrize("asked", ["7612448", "IMO 7612448", "imo: 7612448"])
async def test_imo_number(served, asked):
    result = await client.search(imo_number=asked)
    listing = result.listings[0]
    assert (listing.name, listing.match) == ("Balitiyskiy III", "imo_number")
    assert (listing.ship_build_date, listing.date_of_birth) == ("1980", None)
    assert listing.ship_type == "General Cargo/Multi Purpose"
    typed = await client.search(query=asked)
    assert [x.match for x in typed.listings] == ["imo_number"]


async def test_country_is_the_regulation_in_either_language(served):
    for asked, label in {
        "Sudan": "Sudan",
        "Soudan": "Sudan",
        "south sudan": "South Sudan",
        "Burma": "Myanmar (Burma)",
        "Birmanie": "Myanmar (Burma)",
        "Bélarus": "Belarus",
        "Hamas": "Hamas Terrorist Attacks",
        "Moldova": "Moldova",  # published with a trailing space
    }.items():
        result = await client.search(country=asked)
        assert {listing.listed_under for listing in result.listings} == {label}, asked
    french = await client.search(country="Russia", kind="ship", lang="fr")
    assert french.total_matches == 3
    assert french.listings[0].listed_under == "Russie"
    with pytest.raises(NotFound, match="North Korea.*South Sudan.*United Nations"):
        await client.search(country="North Korea")


async def test_listing_dates_cover_whole_years_and_months(served):
    result = await client.search(listed_from="2025", listed_to="2025-02")
    assert {listing.listed_on for listing in result.listings} == {"2025-02-21"}
    everything = await client.search(limit=100)
    dates = [listing.listed_on or "" for listing in everything.listings]
    assert dates == sorted(dates, reverse=True) and len(dates) == 17
    assert everything.match_counts is None and everything.listings[0].match is None


async def test_pages(served):
    first = await client.search(limit=10)
    rest = await client.search(limit=10, offset=10)
    assert first.provenance.limits == "Listings 1 to 10 of 17; use offset=10 for more."
    assert (rest.returned_count, rest.provenance.limits) == (7, None)
    assert not {x.name for x in first.listings} & {x.name for x in rest.listings}


@pytest.mark.parametrize(
    "arguments",
    [
        {"query": "..."},
        {"query": "word " * 21},
        {"imo_number": "12345"},
        {"imo_number": "7612448", "kind": "person"},
        {"listed_from": "2025-13"},
        {"listed_from": "20250101"},
        {"listed_from": "2025", "listed_to": "2024"},
        {"limit": constants.SEARCH_MAX + 1},
        {"limit": 0},
        {"offset": -1},
    ],
)
async def test_bad_arguments_are_refused_before_the_file_is_read(arguments):
    with pytest.raises(InvalidInput):
        await client.search(**arguments)


# People's fields ---------------------------------------------------------------------


async def test_dates_of_birth_and_titles_are_returned_as_published(httpx_mock):
    body = BODY.replace(b">1952<", b">1963 or 1964<").replace(
        b"<GivenName-Prenom>Vladimir Vladimirovich",
        "<TitleOrShipType-TitreOuTypeDeNavire>General | général"
        "</TitleOrShipType-TitreOuTypeDeNavire><GivenName-Prenom>Vladimir Vladimirovich".encode(),
    )
    httpx_mock.add_response(url=constants.FILE_URL, content=body)
    listing = (await client.search(query="Putin", lang="fr")).listings[0]
    assert (listing.date_of_birth, listing.title) == ("1963 or 1964", "général")
    assert (listing.ship_build_date, listing.ship_type) == (None, None)


# Summary and provenance --------------------------------------------------------------


async def test_counts_add_up(served):
    for group_by in ("country", "kind", "year"):
        summary = await client.summarize(group_by=group_by)
        assert summary.total_listings == 17 == sum(row.listings for row in summary.rows)
        assert (summary.persons, summary.entities, summary.ships) == (4, 10, 3)
        for row in summary.rows:
            assert row.listings == row.persons + row.entities + row.ships
    years = [row.group for row in (await client.summarize(group_by="year")).rows]
    assert years == sorted(years)
    moldova = await client.summarize(country="Moldova", lang="fr", group_by="kind")
    assert [(row.group, row.listings) for row in moldova.rows] == [("entité", 1)]
    with pytest.raises(InvalidInput):
        await client.summarize(group_by="nationality")


@pytest.mark.parametrize(
    ("lang", "phrases"),
    [
        ("en", ("no force of law", "may lag", "United Nations", "Criminal Code", "autonomous")),
        (
            "fr",
            ("n'a pas force de loi", "en retard", "Nations Unies", "Code criminel", "autonomes"),
        ),
    ],
)
async def test_every_result_says_what_the_list_is_not(served, lang, phrases):
    search = await client.search(query="Lukoil", lang=lang)
    browse = await client.search(kind="ship", country="Sudan", lang=lang)  # none listed
    summary = await client.summarize(lang=lang)
    identity = {"en": "is not an identification", "fr": "n'est pas une identification"}[lang]
    absence = {"en": "not sanctioned elsewhere", "fr": "pas sanctionné ailleurs"}[lang]
    for result in (search, browse, summary):
        notes = " ".join(result.notes)
        for phrase in (*phrases, identity, absence):
            assert phrase in notes


async def test_provenance(served):
    provenance = (await client.search(query="Lukoil")).provenance
    assert provenance.url == constants.FILE_URL
    assert provenance.as_of is not None and provenance.as_of.date().isoformat() == "2026-12-14"
    assert constants.RECORD_URL in (provenance.coverage or "")
    assert "Open Government Licence - Canada" in (provenance.licence or "")
    assert provenance.commercial_use == "allowed"
