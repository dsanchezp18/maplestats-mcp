"""Tests for public_accounts/client.py, on the layouts read live 2027-01-01."""

from __future__ import annotations

import re

import pytest

from maplestats_mcp.modules.public_accounts import client, constants
from maplestats_mcp.shared.errors import InvalidInput

_HOST = "https://donnees-data.tpsgc-pwgsc.gc.ca/ba1/pt-tp/"
_FILES = ("pt-tp-2026.csv", "pt-tp-2003-eng.csv", "pt-tp-2003-fra.csv")
_PACKAGE = {
    "success": True,
    "result": {
        "id": constants.PACKAGE_ID,
        "title": "Transfer Payments",
        "resources": [
            {"id": name, "name": name, "format": "CSV", "url": _HOST + name} for name in _FILES
        ],
    },
}
_HEADER = ["Fscl-yr_Ex-fin"] + [
    f"{stem}_{suffix}"
    for stem in (
        "Min-portfolio_Portefeuille-min",
        "Dept-name_Nom-min",
        "Rcpt-class_Cat-bnfcrs",
        "Rcpt-nm-locn_Nm-lieu-bnfcrs",
        "City_Ville",
        "Prov-Terr",
        "Country_Pays",
    )
    for suffix in ("eng", "fra")
]


def _row(names: tuple[str, str], place: tuple[str, str], total: int, paid: int) -> str:
    cells = ["2025/2026", "Agriculture", "Agriculture", "Dept of Agriculture", "Agriculture Canada"]
    cells += ["Wine grants", "Subventions vin", *names, "", "", *place, "", ""]
    return ",".join(f'"{c}"' for c in [*cells, total, paid])


_CSV_2026 = "\n".join(
    [
        ",".join(
            [*_HEADER, "Xpnd-current-yr_Dep-ex-courant", "Aggregate-payments_Versements-totalisant"]
        ),
        _row(("", ""), ("", ""), 1000, 0),
        _row(
            ("Quails' Gate Winery", "Quails' Gate Winery"),
            ("British Columbia", "Colombie-Britannique"),
            0,
            300,
        ),
        _row(("City of Ottawa", "Ville d'Ottawa"), ("Ontario", "Ontario"), 0, 75),
        _row(("Orpailleur Inc", "Orpailleur Inc"), ("Quebec", "Québec"), 0, 250),
        _row(("Recovery", "Recouvrement"), ("Quebec", "Québec"), 0, -50),
        _row(
            ("Payments under $100,000 (382)", "Paiements inférieurs à 100 000 $ (382)"),
            ("", ""),
            0,
            500,
        ),
    ]
)


@pytest.fixture(autouse=True)
def package(httpx_mock):
    httpx_mock.add_response(
        url=re.compile(r".*/package_show.*"), json=_PACKAGE, is_reusable=True, is_optional=True
    )


@pytest.fixture
def newest(httpx_mock):
    httpx_mock.add_response(
        url=_HOST + "pt-tp-2026.csv", content=_CSV_2026.encode("utf-8-sig"), is_reusable=True
    )


async def test_program_total_row_is_never_added_to_the_payments(newest):
    found = await client.search_transfer_payments()
    assert found.fiscal_year == "2025-2026"
    assert found.total_amount == 1075 and found.total_matched == 5
    assert found.grouped_amount == 500 and found.records[0].grouped
    programs = await client.list_transfer_programs()
    assert [p.total_expenditure for p in programs.programs] == [1000]


async def test_filters_ignore_accents_and_apostrophes_in_either_language(newest):
    found = await client.search_transfer_payments(recipient="quails gate")
    assert [r.amount for r in found.records] == [300]
    french = await client.search_transfer_payments(province="QC", lang="fr")
    assert french.total_amount == 200
    assert {r.province for r in french.records} == {"Québec"}


async def test_a_name_after_an_elision_is_found_with_or_without_it(newest):
    for asked in ("ottawa", "d'ottawa", "d\u2019Ottawa", "ville ottawa"):
        found = await client.search_transfer_payments(recipient=asked, lang="fr")
        assert [r.amount for r in found.records] == [75], asked


async def test_early_files_have_neither_program_totals_nor_provinces(httpx_mock):
    body = (
        "Fscl-yr_Ex-fin,Min-portfolio_Portefeuille-min_eng,Dept-name_Nom-min_eng,"
        "Rcpt-class_Cat-bnfcrs_eng,Rcpt-nm-locn_Nm-lieu-bnfcrs_eng,"
        "Aggregate-payments_Versements-totalisant\n"
        "2002/2003,AGRICULTURE,AGRICULTURE,Grants,Farm Program Sterling Ont,253802\n"
    )
    httpx_mock.add_response(
        url=_HOST + "pt-tp-2003-eng.csv", content=body.encode(), is_reusable=True
    )
    found = await client.search_transfer_payments(recipient="sterling", fiscal_year="2002-03")
    assert found.total_amount == 253802
    with pytest.raises(InvalidInput, match="no program totals"):
        await client.list_transfer_programs(fiscal_year="2002-2003")
    with pytest.raises(InvalidInput, match="no province column"):
        await client.search_transfer_payments(province="ON", fiscal_year="2002-2003")
