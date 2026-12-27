"""Requested members that come back with no series, shaped like table
18-10-0004-01 (CPI) on 2026-11-09: mortgage interest cost (product 85) is
published for Canada (geography 2) only, so a key asking for Ontario (14) or
Toronto (16) with it returns a partial result or StatCan's empty document."""

from __future__ import annotations

from maplestats_mcp.modules.statcan.sdmx import client, constants

_STRUCTURE_URL = f"{constants.BASE_URL}structure/Data_Structure_18100004"
_DATA_URL = f"{constants.BASE_URL}data/DF_18100004/"

_STRUCTURE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<mes:Structure xmlns:mes="http://www.sdmx.org/resources/sdmxml/schemas/v2_1/message"
               xmlns:str="http://www.sdmx.org/resources/sdmxml/schemas/v2_1/structure"
               xmlns:com="http://www.sdmx.org/resources/sdmxml/schemas/v2_1/common">
  <mes:Structures>
    <str:Dataflows><str:Dataflow id="DF_18100004" agencyID="StatCan" version="1.0"/></str:Dataflows>
    <str:Codelists>
      <str:Codelist id="CL_Geography">
        <str:Code id="2"><com:Name xml:lang="en">Canada</com:Name><com:Name xml:lang="fr">Canada</com:Name></str:Code>
        <str:Code id="14"><com:Name xml:lang="en">Ontario</com:Name><com:Name xml:lang="fr">Ontario</com:Name></str:Code>
        <str:Code id="16"><com:Name xml:lang="en">Toronto, Ontario</com:Name><com:Name xml:lang="fr">Toronto, Ontario</com:Name></str:Code>
      </str:Codelist>
      <str:Codelist id="CL_Products_and_product_groups">
        <str:Code id="2"><com:Name xml:lang="en">All-items</com:Name><com:Name xml:lang="fr">Ensemble</com:Name></str:Code>
        <str:Code id="85"><com:Name xml:lang="en">Mortgage interest cost</com:Name><com:Name xml:lang="fr">Coût de l'intérêt hypothécaire</com:Name></str:Code>
      </str:Codelist>
    </str:Codelists>
    <str:DataStructures>
      <str:DataStructure id="Data_Structure_18100004">
        <str:DataStructureComponents>
          <str:DimensionList>
            <str:Dimension id="Geography" position="1">
              <str:LocalRepresentation><str:Enumeration><Ref id="CL_Geography"/></str:Enumeration></str:LocalRepresentation>
            </str:Dimension>
            <str:Dimension id="Products_and_product_groups" position="2">
              <str:LocalRepresentation><str:Enumeration><Ref id="CL_Products_and_product_groups"/></str:Enumeration></str:LocalRepresentation>
            </str:Dimension>
            <str:TimeDimension id="TIME_PERIOD" position="3"/>
          </str:DimensionList>
        </str:DataStructureComponents>
      </str:DataStructure>
    </str:DataStructures>
  </mes:Structures>
</mes:Structure>
"""

_HEAD = (
    "<?xml version='1.0' encoding='UTF-8'?><message:GenericData "
    'xmlns:message="http://www.sdmx.org/resources/sdmxml/schemas/v2_1/message" '
    'xmlns:generic="http://www.sdmx.org/resources/sdmxml/schemas/v2_1/data/generic">'
    "<message:DataSet>"
)


def _data(*keys: tuple[str, str]) -> bytes:
    series = "".join(
        "<generic:Series><generic:SeriesKey>"
        f'<generic:Value id="Geography" value="{geo}"/>'
        f'<generic:Value id="Products_and_product_groups" value="{product}"/>'
        '</generic:SeriesKey><generic:Obs><generic:ObsDimension value="2026-09"/>'
        '<generic:ObsValue value="183.2"/></generic:Obs></generic:Series>'
        for geo, product in keys
    )
    return (_HEAD + series + "</message:DataSet></message:GenericData>").encode()


async def test_partial_match_names_the_member_that_returned_nothing(httpx_mock):
    httpx_mock.add_response(
        url=f"{_DATA_URL}2+14.85?lastNObservations=1", content=_data(("2", "85"))
    )
    httpx_mock.add_response(url=_STRUCTURE_URL, content=_STRUCTURE_XML.encode())
    result = await client.get_data(18100004, "2+14.85", last_n_observations=1)
    assert [s.series_key["Geography"] for s in result.series] == ["2"]
    assert result.provenance.limits is not None
    assert "no series for Geography 14 (Ontario)" in result.provenance.limits
    assert "does not publish" in result.provenance.limits


async def test_partial_match_note_follows_lang(httpx_mock):
    httpx_mock.add_response(
        url=f"{_DATA_URL}2+14.85?lastNObservations=1", content=_data(("2", "85"))
    )
    httpx_mock.add_response(url=_STRUCTURE_URL, content=_STRUCTURE_XML.encode())
    result = await client.get_data(18100004, "2+14.85", last_n_observations=1, lang="fr")
    assert result.provenance.limits is not None
    assert "aucune série pour Geography 14 (Ontario)" in result.provenance.limits


async def test_partial_match_without_structure_still_names_the_member_id(httpx_mock):
    httpx_mock.add_response(
        url=f"{_DATA_URL}2+14.85?lastNObservations=1", content=_data(("2", "85"))
    )
    httpx_mock.add_response(url=_STRUCTURE_URL, status_code=403)
    result = await client.get_data(18100004, "2+14.85", last_n_observations=1)
    assert result.provenance.limits is not None
    assert "no series for dimension 1 14" in result.provenance.limits


async def test_missing_combinations_are_listed_when_every_member_came_back(httpx_mock):
    # Ontario has all-items; Canada has both: 14.85 is not published.
    httpx_mock.add_response(
        url=f"{_DATA_URL}2+14.2+85?lastNObservations=1",
        content=_data(("2", "2"), ("2", "85"), ("14", "2")),
    )
    result = await client.get_data(18100004, "2+14.2+85", last_n_observations=1)
    assert result.provenance.limits is not None
    assert "1 of 4 requested combinations have no series" in result.provenance.limits
    assert "14.85" in result.provenance.limits
