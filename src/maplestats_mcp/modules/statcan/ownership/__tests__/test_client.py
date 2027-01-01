"""Tests for statcan/ownership/client.py, on rows of the file read live 2027-01-01."""

from __future__ import annotations

import pytest

from maplestats_mcp.modules.statcan.ownership import client, constants
from maplestats_mcp.shared.errors import InvalidInput

_HEADER = (
    "CCID (CorporateID),LINKAGE,PID (ParentID),NAICS     ,CCTL (CountryofControl),"
    "CRES (CountryofResidence),PRES (ProvinceofResidence),TYPE (LegalEntityType),NAME     ,"
    "COP (OwnedPercentage),RECTYPE (RecordType),COMMENT    ,LEVEL     ,RQSTID (StructureID),"
    "RECID (RecordID)"
)
_ROWS = """\
90178963|Y|90178963|99|CHE|CHE|O/A|CC|DORMAKABA HOLDING AG|0|C||1|2|8
89316517|Y|90178963|99|CHE|DEU|O/A|CC|DORMA GMBH & CO KOMMANDITGESELLSCHAFT|52.5|C||2|2|9
90212234|Y|90178963|99|CHE|CHE|O/A|CC|DORMAKABA INTERNATIONAL HOLDING AG|100|C||3|2|10
90212192|Y|90178963|33A|CHE|CAN|QC|CC|DORMAKABA CANADA INC.|100|C|FOE|4|2|11
85149094|Y|90178963|33A|CHE|CAN|QC|CC|SKYFOLD INC.|100|C|FOE|5|2|12
89744551|Y|90178963|33A|CAN|CAN|QC|CC|CAPITOL INDUSTRIES INC.|19.5|C|D|5|2|13
89770341|Y|10014798|55|CAN|CAN|ON|CC|NPHI INC.|25.89|I|NULL|0|5|26
89344881|Y|89344881|23|CAN|CAN|ON|CC|NORTHLAND POWER INC|0|C||1|5|28
89946131|Y|89344881|22|CAN|CAN|ON|PN|MCLEAN'S MOUNTAIN WIND LIMITED PARTNERSHIP|49.99|C|D|2|5|29
89771539|Y|89344881|99|CAN|CAN|ON|CC|MUSKOO ENERGY GP INC.|100|C||2|5|30
85519379|Y|85519379|526|CAN|CAN|QC|TI|FONDS DE SOLIDARITE|35|I||0|2730|40
89366645|Y|89366645|55|CAN|CAN|QC|CC|GROUPE SOLMAX INC|0|C||1|2730|41
89657480|Y|85078038|526|CAN|CAN|QC|CC|CDP INVESTISSEMENTS INC.|30|I||0|2730|42
89277818|Y|89366645|326|CAN|CAN|QC|CC|SOLMAX INTERNATIONAL INC|100|C||2|2730|43
80000001|Y|89366645|326|CAN|CAN|QC|CC|GAP INC|60|C||4|2730|44
89093538|Y|89093538|99|FRA|FRA|O/A|CC|L'OREAL S.A.|0|C||1|9000|45"""


@pytest.fixture(autouse=True)
def file(httpx_mock):
    lines = [_HEADER] + [
        ",".join(f"{cell}   " for cell in row.split("|")) for row in _ROWS.splitlines()
    ]
    httpx_mock.add_response(
        url=constants.FILE_URL,
        content="\r\n".join(lines).encode("cp1252"),
        is_reusable=True,
        is_optional=True,
    )


async def test_direct_owner_and_depth_come_from_the_levels():
    found = await client.get_structure("90212192")
    [owner] = found.owners
    assert (owner.name, owner.percent) == ("DORMAKABA INTERNATIONAL HOLDING AG", 100)
    assert owner.enterprise and owner.enterprise.corporation_id == "90178963"
    assert [(h.corporation_id, h.depth, h.controlled) for h in found.holdings] == [
        ("85149094", 1, True),
        ("89744551", 1, False),
    ]
    whole = await client.get_structure("90178963")
    assert [h.depth for h in whole.holdings] == [1, 2, 3, 4, 4]
    assert whole.owners == []


async def test_a_minority_stake_does_not_name_a_controlling_parent():
    # Its PID is the Swiss holder's although the row says that group does not control it.
    [capitol] = (await client.search_corporations("capitol industries")).corporations
    assert capitol.controlling_parent is None
    assert capitol.country_of_control == "CAN"
    [skyfold] = (await client.search_corporations("skyfold")).corporations
    assert skyfold.controlling_parent
    assert skyfold.controlling_parent.name == "DORMAKABA HOLDING AG"


async def test_an_investor_row_is_an_owner_of_the_top_not_part_of_its_group():
    northland = await client.get_structure("89344881")
    assert [(o.name, o.percent, o.investor) for o in northland.owners] == [
        ("NPHI INC.", 25.89, True)
    ]
    investor = await client.get_structure("89770341")
    assert [(h.corporation_id, h.percent) for h in investor.holdings] == [("89344881", 25.89)]


async def test_search_by_country_lists_controlled_corporations_and_refuses_unknown_codes():
    found = await client.search_corporations(country_of_control="che", province="QC")
    assert {c.corporation_id for c in found.corporations} == {"90212192", "85149094"}
    with pytest.raises(InvalidInput, match="codes are CAN, CHE"):
        await client.search_corporations(country_of_control="Switzerland")


async def test_an_investor_row_inside_the_tree_does_not_break_it():
    solmax = await client.get_structure("89366645")
    assert [o.percent for o in solmax.owners] == [35, 30]
    assert [h.corporation_id for h in solmax.holdings] == ["89277818", "80000001"]
    [owner] = (await client.get_structure("89277818")).owners
    assert owner.corporation_id == "89366645"


async def test_a_skipped_level_is_reported_and_no_owner_is_guessed():
    # Made up: two rows of the real file skip a level like this one.
    gap = await client.get_structure("80000001")
    assert gap.owners == []
    assert "skips a level" in (gap.provenance.limits or "")


async def test_a_name_after_an_elision_is_found_with_or_without_it():
    for asked in ("oreal", "l'oreal", "L\u2019Oréal SA"):
        found = await client.search_corporations(asked)
        assert [c.corporation_id for c in found.corporations] == ["89093538"], asked
