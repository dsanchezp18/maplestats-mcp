"""Tests on rows trimmed from the PMRA extracts (2026-10-03), Windows-1252 like the source."""

from __future__ import annotations

import csv
import io
import threading

import httpx
import pytest

from maplestats_mcp.modules.pmra import client, constants
from maplestats_mcp.shared.errors import (
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)

_BASE = constants.EXTRACT_URL

_PRODUCT_HEADER = (
    "Registration number,Product name - English,Product name - French,Registration Status,"
    "Expiry date,Marketing type,Date first registered,Exclusive period start date,"
    "Active ingredients - English,Active ingredients - French,Product Type,Registrant name,"
    "Use Site Category,Sites of Use,Pests,Current / Historical\r\n"
)
# A quoted French ingredient with a line break inside, as in the real file.
_ROUNDUP = (
    "31153,REFILL FOR ROUNDUP READY-TO-USE WITH WAND APPLICATOR,"
    "RECHARGE POUR ROUNDUP PRÊT-À-L'EMPLOI AVEC TUBE APPLICATEUR,Full Registration,"
    "2030-12-31,DOMESTIC,2013-10-15,1976-07-01,"
    "GLYPHOSATE (PRESENT AS ISOPROPYLAMINE SALT OR ETHANOLAMINE SALT),"
    '"GLYPHOSATE (N.M.) (PRÉSENT SOUS FORME DE\nSEL D\'ISOPROPYLAMINE)",HERBICIDE,'
    'BAYER CROPSCIENCE INC.*,"16-INDUSTRIAL & DOMESTIC VEGETATION CONTROL, 30-TURF",'
    "AROUND BUILDINGS;DRIVEWAYS;PATIO,ANNUAL GRASSES;CANADA THISTLE;POISON IVY,Current\r\n"
)
# Pests cut at exactly 2,000 characters, as in 262 products of the real extract.
_POLECI = (
    '32446,POLECI 2.5 EC INSECTICIDE,"POLECI 2,5 EC INSECTICIDE",Full Registration,'
    "2026-12-31,COMMERCIAL,2016-09-28,1982-06-14,DELTAMETHRIN;PIPERONYL BUTOXIDE,"
    "DELTAMÉTHRINE (N.F.),INSECTICIDE,SHARDA CROPCHEM LIMITED*,5-GREENHOUSE FOOD CROPS,"
    "TOMATOES," + ("APHIDS;" * 286)[:2000] + ",Current\r\n"
)

_INGREDIENTS = (
    "Active ingredient name - English,Active ingredient name - French,Reevaluation status,"
    "CAS number\r\n"
    "DELTAMETHRIN,DELTAMÉTHRINE (N.F.),NO,52918-63-5\r\n"
    "GLYPHOSATE (PRESENT AS ISOPROPYLAMINE SALT OR ETHANOLAMINE SALT),"
    '"GLYPHOSATE (N.M.) (PRÉSENT SOUS FORME DE\nSEL D\'ISOPROPYLAMINE)",YES,\r\n'
).encode("cp1252")

_FILLER_MRL = [f"Captan,Commodity {i},0.1,,EMRL2010-01" for i in range(1000)]
_MRL = (
    "Chemical Common Name,Food Commodity,MRL Value (ppm),Comments,Established Via\r\n"
    + "\r\n".join(
        [
            "Glyphosate,Wheat,5.0,,Canada Gazette II Prior to 16 June 2008",
            "Glyphosate,Barley,10,,Canada Gazette II Prior to 16 June 2008",
            "Glyphosate-trimesium,Wheat,1,,EMRL2008-02 (9 July 2008)",
            "Deltamethrin,Lettuce,0.2,except head lettuce,EMRL2011-13 (18 March 2011)",
            *_FILLER_MRL,
        ]
    )
    + "\r\n"
).encode("cp1252")
_MRL_FR = (
    "Produit chimique,Denrée alimentaire,Valeur de LMR (ppm),Commentaires,Réglementé selon\r\n"
    + "\r\n".join(
        [
            'Glyphosate,Blé,"5,0",,Gazette du Canada II Avant le 16 juin 2008',
            '"1,3-Dichloropropène",Raisins,"0,018",,PMRL2013-36',
            *[f'Captane,Denrée {i},"0,1",,EMRL2010-01' for i in range(1000)],
        ]
    )
    + "\r\n"
).encode("cp1252")


def _csv(*rows: str, header: str = _PRODUCT_HEADER, pad: bool = False) -> bytes:
    """An extract; the client refuses a full extract under 1,000 rows, so pad those."""
    filler = (
        "".join(f"9{i:05d},FILLER {i},,,,,,,X,X,,,,,,Historical\r\n" for i in range(1000))
        if pad
        else ""
    )
    return (header + "".join(rows) + filler).encode("cp1252")


def test_extra_trailing_columns_are_ignored():
    """The live product extract has had 18 columns since 2026-11 (concentration, CAS number)."""
    header = _PRODUCT_HEADER.rstrip("\r\n") + ",Active ingredient concentration,CAS number\r\n"
    row = _ROUNDUP.rstrip("\r\n") + ",41.0 %,1071-83-6\r\n"
    rows, skipped = client.parse_extract(
        _csv(row, header=header), constants.PRODUCT_COLUMNS, "product"
    )
    assert skipped == 0
    assert rows[0][0] == "31153" and rows[0][15] == "Current"
    # A 16-cell row under the 18-column header is a malformed row, reported as skipped.
    _, skipped = client.parse_extract(
        _csv(row, _ROUNDUP, header=header), constants.PRODUCT_COLUMNS, "product"
    )
    assert skipped == 1


def test_product_extract_accepts_added_columns_by_name():
    """New source columns can appear anywhere without shifting known fields."""
    import csv
    import io

    raw = list(csv.reader(io.StringIO(_PRODUCT_HEADER + _ROUNDUP)))
    headers, row = raw
    headers.insert(3, "New regulatory field")
    row.insert(3, "test-only value")
    headers.append("Second new field")
    row.append("other value")
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(headers)
    writer.writerow(row)
    parsed, skipped = client.parse_extract(out.getvalue().encode("cp1252"), 16, "product")
    assert skipped == 0
    assert parsed[0][0] == "31153"
    assert parsed[0][3] == "Full Registration"
    assert parsed[0][15] == "Current"
    assert parsed[0][8].startswith("GLYPHOSATE")


def test_french_product_extract_with_added_columns_is_read_by_position():
    """The French header text is not known, so extra columns at the end are skipped by position."""
    import csv
    import io

    raw = list(csv.reader(io.StringIO(_PRODUCT_HEADER + _ROUNDUP)))
    headers, row = raw
    headers = ["Numéro d'homologation", *headers[1:], "Concentration", "Numéro CAS"]
    row = [*row, "41.0 %", "1071-83-6"]
    out = io.StringIO()
    csv.writer(out).writerows([headers, row])
    parsed, skipped = client.parse_extract(out.getvalue().encode("cp1252"), 16, "product", "fr")
    assert skipped == 0
    assert len(parsed[0]) == 16 and parsed[0][0] == "31153" and parsed[0][15] == "Current"


async def test_skipped_rows_are_reported(httpx_mock):
    short_row = "99999,SHORT ROW,Current\r\n"
    httpx_mock.add_response(url=f"{_BASE}product", content=_csv(_ROUNDUP, short_row, pad=True))
    result = await client.search_products("roundup")
    assert result.total_matched == 1
    assert "differs from the header: 1" in (result.provenance.limits or "")


async def test_malformed_single_record_is_an_upstream_error(httpx_mock):
    httpx_mock.add_response(url=f"{_BASE}product/31153", content=_csv("31153,CUT,Current\r\n"))
    with pytest.raises(UpstreamError, match="layout changed"):
        await client.get_product("31153")


async def test_get_product_joins_ingredients_and_mrls(httpx_mock):
    httpx_mock.add_response(url=f"{_BASE}product/31153", content=_csv(_ROUNDUP))
    httpx_mock.add_response(url=f"{_BASE}ingredient", content=_INGREDIENTS)
    httpx_mock.add_response(url=f"{_BASE}mrl", content=_MRL)
    detail = await client.get_product("31153")
    ingredient = detail.ingredients[0]
    assert ingredient.under_reevaluation is True and ingredient.cas_number is None
    assert (ingredient.mrl_chemical, ingredient.mrl_count) == ("Glyphosate", 2)
    assert detail.pests == ["ANNUAL GRASSES", "CANADA THISTLE", "POISON IVY"]
    assert not detail.lists_truncated


async def test_get_product_truncated_lists_and_not_found(httpx_mock):
    httpx_mock.add_response(url=f"{_BASE}product/32446?lang=fr", content=_csv(_POLECI))
    httpx_mock.add_response(url=f"{_BASE}ingredient", content=_INGREDIENTS)
    httpx_mock.add_response(url=f"{_BASE}mrl", content=_MRL)
    httpx_mock.add_response(
        url=f"{_BASE}product/9999999",
        status_code=404,
        json={"clientMessage": "Record not found", "errorID": 0},
    )
    detail = await client.get_product("32446", lang="fr")
    assert detail.lists_truncated and detail.product.product_name == "POLECI 2,5 EC INSECTICIDE"
    assert [i.cas_number for i in detail.ingredients] == ["52918-63-5", None]
    assert detail.ingredients[0].mrl_count == 1
    with pytest.raises(NotFound):
        await client.get_product("9999999")


async def test_residue_limits(httpx_mock):
    httpx_mock.add_response(url=f"{_BASE}mrl", content=_MRL)
    exact = await client.get_residue_limits("glyphosate")
    # An exact name keeps Glyphosate-trimesium out.
    assert exact.chemicals == ["Glyphosate"] and exact.total_matched == 2
    wheat = await client.get_residue_limits(commodity="wheat")
    assert wheat.chemicals == ["Glyphosate", "Glyphosate-trimesium"]
    assert wheat.limits[0].mrl_ppm == 5.0
    assert wheat.limits[0].mrl_as_published == "5.0"
    assert exact.provenance.limits is None
    lettuce = await client.get_residue_limits("deltameth")
    assert lettuce.limits[0].comments == "except head lettuce"
    with pytest.raises(InvalidInput):
        await client.get_residue_limits()


def _mrl_body(*rows: str, header: str | None = None) -> bytes:
    """An MRL extract of `rows` padded to the 1,000 rows the client requires."""
    head = header or _MRL.decode("cp1252").split("\r\n")[0]
    return (head + "\r\n" + "\r\n".join([*rows, *_FILLER_MRL]) + "\r\n").encode("cp1252")


async def test_commodity_matches_whole_words_not_substrings(httpx_mock):
    # The docstring's own example, commodity="oats", also returned goats; "apples" also
    # returned pineapples.
    httpx_mock.add_response(
        url=f"{_BASE}mrl",
        content=_mrl_body(
            "Glyphosate,Oats,30,,X",
            "Glyphosate,Goats,0.5,,X",
            "Captan,Apples,5,,X",
            "Captan,Pineapples,2,,X",
            "Captan,Sweet corn,3,,X",
            "Captan,Popcorn,3,,X",
            "Captan,Cherries,4,,X",
        ),
    )
    oats = await client.get_residue_limits(commodity="oats")
    assert [r.commodity for r in oats.limits] == ["Oats"]
    apples = await client.get_residue_limits(commodity="apples")
    assert [r.commodity for r in apples.limits] == ["Apples"]
    # Singular and plural of the same word still meet, in both directions.
    assert [r.commodity for r in (await client.get_residue_limits(commodity="oat")).limits] == [
        "Oats"
    ]
    assert [r.commodity for r in (await client.get_residue_limits(commodity="apple")).limits] == [
        "Apples"
    ]
    cherry = await client.get_residue_limits(commodity="cherry")
    assert [r.commodity for r in cherry.limits] == ["Cherries"]
    # Every word of a multi-word query must be a whole word of the commodity.
    corn = await client.get_residue_limits(commodity="sweet corn")
    assert [r.commodity for r in corn.limits] == ["Sweet corn"]


@pytest.mark.parametrize(
    ("query", "text", "meets"),
    [
        # French plurals in -x, which the old substring match found and the first
        # whole-word version did not.
        ("chou", "choux de bruxelles", True),
        ("leaves", "leaf mustard", True),
        ("animal", "animalerie", False),
    ],
)
def test_singular_and_plural_forms_meet_as_whole_words(query, text, meets):
    assert bool(client._word_pattern(query).search(text)) is meets


def _product_row(number: str, name: str, ingredient: str) -> str:
    """A current product row (16 cells) with one English active ingredient."""
    cells = [number, name, "", "Full Registration", "", "COMMERCIAL", "", "", ingredient]
    cells += ["", "HERBICIDE", "ACME INC.", "", "", "", "Current"]
    # Quoted where needed: "2,4-D" has a comma of its own.
    out = io.StringIO()
    csv.writer(out, lineterminator="\r\n").writerow(cells)
    return out.getvalue()


async def test_active_ingredient_matches_whole_words_not_substrings(httpx_mock):
    # "2,4-D" also returned every 2,4-DB product (a different chemical).
    httpx_mock.add_response(
        url=f"{_BASE}product",
        content=_csv(
            _product_row("100", "AMINE 600", "2,4-D (PRESENT AS DIMETHYLAMINE SALT)"),
            _product_row("101", "BUTYRAC 200", "2,4-DB"),
            _product_row("102", "ESTER 500", "2,4-D, 2-ETHYLHEXYL ESTER"),
            _product_row("103", "MECOPROP", "MECOPROP-P"),
            _product_row("104", "MIXED", "DICAMBA;GLYPHOSATE"),
            pad=True,
        ),
    )
    two_four_d = await client.search_products(active_ingredient="2,4-D")
    assert sorted(p.registration_number for p in two_four_d.products) == ["100", "102"]
    assert [
        p.registration_number
        for p in (await client.search_products(active_ingredient="2,4-DB")).products
    ] == ["101"]
    # A hyphen ends a word, so a name followed by a suffix after one still matches.
    assert [
        p.registration_number
        for p in (await client.search_products(active_ingredient="mecoprop")).products
    ] == ["103"]
    # A word of the name still matches, and so does the plural of a word.
    assert [
        p.registration_number
        for p in (await client.search_products(active_ingredient="dicambas")).products
    ] == ["104"]
    # A name searched as a fragment of a longer word no longer matches.
    assert (await client.search_products(active_ingredient="glyphos")).total_matched == 0
    # Product names are matched the same way.
    assert (await client.search_products("amin")).total_matched == 0
    assert [p.registration_number for p in (await client.search_products("amine")).products] == [
        "100"
    ]


async def test_chemicals_list_cut_is_reported(httpx_mock):
    rows = "\r\n".join(f"Chem{i:03d},Apples,0.1,,X" for i in range(1000))
    body = (_MRL.decode("cp1252").split("\r\n")[0] + "\r\n" + rows + "\r\n").encode("cp1252")
    httpx_mock.add_response(url=f"{_BASE}mrl", content=body)
    result = await client.get_residue_limits(commodity="apples")
    assert len(result.chemicals) == 50
    assert "first 50 of 1000 matched chemicals" in (result.provenance.limits or "")


async def test_residue_limits_in_french(httpx_mock):
    httpx_mock.add_response(url=f"{_BASE}mrl?lang=fr", content=_MRL_FR)
    result = await client.get_residue_limits(commodity="ble", lang="fr")
    assert result.limits[0].mrl_ppm == 5.0
    grapes = await client.get_residue_limits("dichloropropene", lang="fr")
    assert grapes.limits[0].chemical == "1,3-Dichloropropène"
    assert grapes.limits[0].mrl_ppm == 0.018
    assert (result.provenance.coverage or "").endswith(" LMR")
    assert (result.provenance.freshness or "").startswith("quotidienne")
    assert "Agence de réglementation de la lutte antiparasitaire (ARLA)" in (
        result.provenance.licence or ""
    )


# An extract is read only up to the cap. The first body declares no
# Content-Length and never ends, so a reader that buffers it would not return.


class _EndlessBody(httpx.AsyncByteStream):
    def __init__(self, chunk: int = 1024) -> None:
        self.chunk = chunk
        self.sent = 0

    async def __aiter__(self):
        while True:
            self.sent += self.chunk
            yield b"x" * self.chunk


async def test_extract_over_the_cap_stops_the_read(httpx_mock, monkeypatch):
    monkeypatch.setattr(constants, "MAX_EXTRACT_BYTES", 10_000)
    body = _EndlessBody()
    httpx_mock.add_response(url=f"{_BASE}product", stream=body)
    with pytest.raises(UpstreamError, match="larger than 10,000 bytes"):
        await client.search_products("roundup")
    assert body.sent < 10_000 + 4 * body.chunk


async def test_extract_redirect_off_the_registry_host_is_refused(httpx_mock):
    httpx_mock.add_response(
        url=f"{_BASE}mrl", status_code=302, headers={"location": "https://attacker.example/mrl"}
    )
    with pytest.raises(UpstreamError, match="attacker.example"):
        await client.get_residue_limits("glyphosate")
    assert len(httpx_mock.get_requests()) == 1


async def test_extracts_are_parsed_off_the_event_loop(httpx_mock, monkeypatch):
    # The 11-12 MB product extract held every other call for about a second.
    threads: list[str] = []
    real = client.parse_extract

    def spy(*args):
        threads.append(threading.current_thread().name)
        return real(*args)

    monkeypatch.setattr(client, "parse_extract", spy)
    httpx_mock.add_response(url=f"{_BASE}product", content=_csv(_ROUNDUP, pad=True))
    httpx_mock.add_response(url=f"{_BASE}ingredient", content=_INGREDIENTS)
    httpx_mock.add_response(url=f"{_BASE}mrl", content=_MRL)
    await client.search_products("roundup")
    await client._ingredients()
    await client.get_residue_limits("glyphosate")
    assert len(threads) == 3 and all(name.startswith("maple-parse") for name in threads)


async def test_a_refused_connection_is_said_without_retry_advice(httpx_mock):
    httpx_mock.add_exception(httpx.ConnectError("refused"), is_reusable=True)
    with pytest.raises(UpstreamUnavailable, match="refusing connections.*do not retry"):
        await client._get("https://pest-control.canada.ca/x")
