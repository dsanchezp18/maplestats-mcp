"""Tests for the eccc module's client.py, shaped around the real MSC
GeoMet-OGC-API quirks confirmed live this session (see client.py's
module docstring): the silent-zero-results behavior for an unknown
property filter, per-collection-inconsistent datetime support (500 on
weather-alerts, working fine elsewhere), no server-side limit cap, and
404s for an unknown collection id.
"""

from __future__ import annotations

from maplestats_mcp.modules.eccc import client, constants


def _collections_payload():
    return {
        "collections": [
            {
                "id": "weather-alerts",
                "title": "Weather Alerts",
                "description": "Environment Canada issues weather alerts...",
                "keywords": ["Weather warnings", "Snow"],
                "itemType": "feature",
            },
            {
                "id": "aqhi-observations-realtime",
                "title": "AQHI - Observations",
                "description": "Air Quality Health Index observations.",
                "keywords": ["air quality"],
                "itemType": "feature",
            },
        ]
    }


def _collections_payload_fr():
    # Titles as /collections?f=json&lang=fr returns them (live 2026-10-03).
    payload = _collections_payload()
    payload["collections"][0]["title"] = "Alertes météo"
    payload["collections"][0]["description"] = "Environnement Canada publie des alertes météo."
    payload["collections"][0]["keywords"] = ["Avertissements météorologiques"]
    payload["collections"][1]["title"] = "Cote air santé - Observations"
    return payload


async def test_list_collections_parses_collections_list(httpx_mock):
    httpx_mock.add_response(
        url=f"{constants.BASE_URL}/collections?f=json&lang=en", json=_collections_payload()
    )
    result = await client.list_collections()
    assert result.total_count == 2
    assert result.collections[0].id == "weather-alerts"
    assert result.collections[0].item_type == "feature"
    assert result.provenance.cached is False


async def test_search_collections_filters_client_side(httpx_mock):
    httpx_mock.add_response(
        url=f"{constants.BASE_URL}/collections?f=json&lang=en", json=_collections_payload()
    )
    httpx_mock.add_response(
        url=f"{constants.BASE_URL}/collections?f=json&lang=fr", json=_collections_payload_fr()
    )
    result = await client.search_collections("air quality", limit=10)
    assert result.total_count == 1
    assert result.collections[0].id == "aqhi-observations-realtime"
    assert result.provenance.limits is None


async def test_search_collections_ignores_accents_and_case(httpx_mock):
    # A French query typed without accents ("meteo", "cote air sante") missed the
    # "météo" and "santé" the French catalogue carries; a capitalised one missed too.
    httpx_mock.add_response(
        url=f"{constants.BASE_URL}/collections?f=json&lang=fr", json=_collections_payload_fr()
    )
    httpx_mock.add_response(
        url=f"{constants.BASE_URL}/collections?f=json&lang=en", json=_collections_payload()
    )
    for query, expected in (
        ("alertes meteo", "weather-alerts"),
        ("COTE AIR SANTE", "aqhi-observations-realtime"),
        ("avertissements meteorologiques", "weather-alerts"),
        ("Alertes MÉTÉO", "weather-alerts"),
    ):
        result = await client.search_collections(query, lang="fr")
        assert [c.id for c in result.collections] == [expected], query


async def test_get_collection_parses_detail_bbox_and_queryables(httpx_mock):
    httpx_mock.add_response(
        url=f"{constants.BASE_URL}/collections/weather-alerts?f=json&lang=en",
        json={
            "id": "weather-alerts",
            "title": "Weather Alerts",
            "description": "...",
            "keywords": ["Snow"],
            "itemType": "feature",
            "extent": {"spatial": {"bbox": [[-145.27, 37.3, -48.11, 87.61]]}},
            "links": [
                {
                    "rel": "canonical",
                    "href": "https://eccc-msc.github.io/open-data/msc-data/readme_en",
                },
                {"rel": "download", "href": "https://example.invalid/download.zip"},
            ],
        },
    )
    httpx_mock.add_response(
        url=f"{constants.BASE_URL}/collections/weather-alerts/queryables?f=json",
        json={
            "properties": {
                "province": {"title": "province", "type": "string"},
                "alert_type": {"title": "alert_type", "type": "string"},
            }
        },
    )
    result = await client.get_collection("weather-alerts")
    assert result.bbox == [-145.27, 37.3, -48.11, 87.61]
    assert {q.name for q in result.queryables} == {"province", "alert_type"}
    assert result.canonical_url == "https://eccc-msc.github.io/open-data/msc-data/readme_en"
    assert result.download_url == "https://example.invalid/download.zip"


def _alert_feature():
    return {
        "id": "51729435807927362202609190501_fea1-1692",
        "type": "Feature",
        "geometry": {"type": "Polygon", "coordinates": [[[-102.4, 51.9]]]},
        "properties": {
            "alert_code": "FGA",
            "alert_type": "advisory",
            "province": "SK",
            "status_en": "ended",
        },
    }


async def test_query_items_applies_property_filters(httpx_mock):
    httpx_mock.add_response(
        url=f"{constants.BASE_URL}/collections/weather-alerts/queryables?f=json",
        json={"properties": {"province": {"type": "string"}, "alert_type": {"type": "string"}}},
    )
    httpx_mock.add_response(
        url=(
            f"{constants.BASE_URL}/collections/weather-alerts/items"
            "?f=json&lang=en&limit=10&offset=0&province=SK"
        ),
        json={
            "type": "FeatureCollection",
            "features": [_alert_feature()],
            "numberMatched": 1,
            "numberReturned": 1,
        },
    )
    result = await client.query_items("weather-alerts", filters={"province": "SK"})
    assert result.number_matched == 1
    assert result.items[0].properties["province"] == "SK"
    assert result.items[0].geometry is not None


async def test_query_items_accepts_a_multi_key_sortby(httpx_mock):
    # OGC API allows "key,-key"; the whole string used to be checked as one name.
    httpx_mock.add_response(
        url=f"{constants.BASE_URL}/collections/weather-alerts/queryables?f=json",
        json={"properties": {"province": {"type": "string"}, "alert_type": {"type": "string"}}},
    )
    httpx_mock.add_response(
        url=(
            f"{constants.BASE_URL}/collections/weather-alerts/items"
            "?f=json&lang=en&limit=10&offset=0&sortby=province,-alert_type"
        ),
        json={"type": "FeatureCollection", "features": [_alert_feature()], "numberMatched": 1},
    )
    result = await client.query_items("weather-alerts", sortby="province,-alert_type")
    assert result.number_matched == 1


async def test_items_stop_at_the_byte_budget(httpx_mock, monkeypatch):
    monkeypatch.setattr(constants, "ITEMS_BYTES_MAX", 500)
    feature = _alert_feature()
    httpx_mock.add_response(
        url=f"{constants.BASE_URL}/collections/swob-realtime/items?f=json&lang=en&limit=5&offset=0",
        json={"type": "FeatureCollection", "features": [feature] * 5, "numberMatched": 900},
    )
    result = await client.query_items("swob-realtime", limit=5)
    assert 1 <= result.number_returned < 5
    assert result.note is not None and f"offset={result.number_returned}" in result.note


async def test_query_items_treats_null_features_as_empty(httpx_mock):
    """Defensive parsing for a response with no matching rows - mirrors
    the null-vs-absent-list handling this project already relies on for
    other government JSON APIs (see shared/json_utils.py)."""
    httpx_mock.add_response(
        url=f"{constants.BASE_URL}/collections/weather-alerts/items?f=json&lang=en&limit=10&offset=0",
        json={"type": "FeatureCollection", "features": None, "numberMatched": 0},
    )
    result = await client.query_items("weather-alerts")
    assert result.items == []


async def test_query_items_turns_a_numeric_feature_id_into_text(httpx_mock):
    # GeoJSON allows a number as the feature id and some providers send one; the
    # published `id` is text, so it must not fail as a raw pydantic ValidationError.
    httpx_mock.add_response(
        url=f"{constants.BASE_URL}/collections/climate-stations/items?f=json&lang=en&limit=10&offset=0",
        json={
            "type": "FeatureCollection",
            "features": [
                {"id": 4821, "type": "Feature", "geometry": None, "properties": {}},
                {"id": "A-7", "type": "Feature", "geometry": None, "properties": {}},
                {"type": "Feature", "geometry": None, "properties": {}},
            ],
            "numberMatched": 3,
            "numberReturned": 3,
        },
    )
    result = await client.query_items("climate-stations")
    assert [f.id for f in result.items] == ["4821", "A-7", None]


# --- French ------------------------------------------------------------------


def test_collection_search_reads_punctuation_as_spaces_and_wants_every_word():
    daily = client._collection_summary({"id": "climate-daily", "title": "Climate - Daily"})
    assert client._filter_collections([daily], "climate daily", 5) == [daily]
    assert client._filter_collections([daily], "climate hourly", 5) == []
