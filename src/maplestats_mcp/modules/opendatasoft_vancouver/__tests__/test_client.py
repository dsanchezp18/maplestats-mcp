from __future__ import annotations

import pytest

from maplestats_mcp.modules.opendatasoft_vancouver import client, constants
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError

_CATALOG_URL = f"https://{constants.DOMAIN}/api/v2/catalog"
_DATASET_ID = "olympic-city-sites"

_DATASET_META = {
    "title": "Olympic City sites",
    "description": "Locations of Olympic City sites from the 2010 Winter Games.",
    "theme": ["Parks, recreation, and pets"],
    "keyword": ["2010 Winter Games"],
    "license": "Open Government Licence - Vancouver",
    "license_url": "https://opendata.vancouver.ca/pages/licence/",
    "publisher": "City of Vancouver",
    "records_count": 5,
    "modified": "2019-06-21T16:42:24+00:00",
    "update_frequency": None,
}

_DATASET_FIELDS = [
    {"name": "site", "label": "Site", "type": "text", "description": "Site name"},
    {"name": "url_link", "label": "URL", "type": "text", "description": None},
    {"name": "geom", "label": "Geometry", "type": "geo_shape", "description": None},
]

_SEARCH_ENTRY = {
    "links": [],
    "dataset": {
        "dataset_id": _DATASET_ID,
        "fields": _DATASET_FIELDS,
        "metas": {"default": _DATASET_META},
    },
}

_DATASET_DETAIL = {
    "links": [],
    "dataset": {
        "dataset_id": _DATASET_ID,
        "fields": _DATASET_FIELDS,
        "metas": {"default": _DATASET_META},
    },
}

_RECORD_ENTRY = {
    "links": [],
    "record": {
        "id": "e9bca8a44088c91d0dac9f70cb61bf97f881bc3b",
        "timestamp": "2019-06-21T16:59:42.902Z",
        "size": 208,
        "fields": {
            "site": "LiveCity Downtown 150 Dunsmuir St",
            "url_link": "http://olympichostcity.vancouver.ca/events/livecity/georgiastreet.htm",
            "geom": {
                "type": "Feature",
                "geometry": {"coordinates": [-123.111, 49.279], "type": "Point"},
                "properties": {},
            },
        },
    },
}


async def test_search_parses_catalog_fields(httpx_mock):
    httpx_mock.add_response(
        url=f"{_CATALOG_URL}/datasets?limit=10&offset=0&where=search%28%2A%2C+%22olympic%22%29",
        json={"total_count": 1, "datasets": [_SEARCH_ENTRY]},
    )
    result = await client.search_datasets("olympic")
    assert result.total_count == 1
    assert result.datasets[0].id == _DATASET_ID
    assert result.datasets[0].theme == ["Parks, recreation, and pets"]
    assert result.datasets[0].records_count == 5
    assert result.datasets[0].landing_page_url.endswith(f"/explore/dataset/{_DATASET_ID}/")


async def test_search_without_query_omits_where_clause(httpx_mock):
    httpx_mock.add_response(
        url=f"{_CATALOG_URL}/datasets?limit=5&offset=10",
        json={"total_count": 0, "datasets": []},
    )
    result = await client.search_datasets(limit=5, offset=10)
    assert result.returned_count == 0


async def test_get_dataset_maps_metadata_and_download_links(httpx_mock):
    httpx_mock.add_response(url=f"{_CATALOG_URL}/datasets/{_DATASET_ID}", json=_DATASET_DETAIL)
    result = await client.get_dataset(_DATASET_ID)
    assert result.id == _DATASET_ID
    assert result.license_name == "Open Government Licence - Vancouver"
    assert result.publisher == "City of Vancouver"
    assert len(result.fields) == 3
    assert result.fields[0].name == "site"
    assert {link.format for link in result.download_urls} == {"csv", "json", "geojson"}
    assert result.download_urls[0].url.endswith(f"/datasets/{_DATASET_ID}/exports/csv")
    assert result.modified is not None


async def test_query_records_returns_row_fields(httpx_mock):
    httpx_mock.add_response(
        url=f"{_CATALOG_URL}/datasets/{_DATASET_ID}/records?limit=10&offset=0",
        json={"total_count": 5, "records": [_RECORD_ENTRY]},
    )
    result = await client.query_records(_DATASET_ID)
    assert result.returned_count == 1
    assert result.total_count == 5
    assert result.rows[0]["site"] == "LiveCity Downtown 150 Dunsmuir St"


async def test_colons_in_free_text_do_not_share_a_cache_key(httpx_mock):
    # Joined with ":", select="a", where="b:c" and select="a:b", where="c" were one
    # key, so the second query was answered with the first one's cached rows.
    records = f"{_CATALOG_URL}/datasets/{_DATASET_ID}/records"
    httpx_mock.add_response(
        url=f"{records}?limit=10&offset=0&select=a&where=b%3Ac",
        json={"total_count": 1, "records": [{"record": {"fields": {"which": "first"}}}]},
    )
    httpx_mock.add_response(
        url=f"{records}?limit=10&offset=0&select=a%3Ab&where=c",
        json={"total_count": 1, "records": [{"record": {"fields": {"which": "second"}}}]},
    )
    first = await client.query_records(_DATASET_ID, select="a", where="b:c")
    second = await client.query_records(_DATASET_ID, select="a:b", where="c")
    assert first.rows == [{"which": "first"}]
    assert second.rows == [{"which": "second"}]
    # The same query still comes from the cache.
    again = await client.query_records(_DATASET_ID, select="a", where="b:c")
    assert again.rows == first.rows and again.provenance.cached


async def test_query_records_where_clause_passed_through(httpx_mock):
    httpx_mock.add_response(
        url=(
            f"{_CATALOG_URL}/datasets/{_DATASET_ID}/records?limit=5&offset=0"
            "&where=site+%3D+%27x%27&order_by=site"
        ),
        json={"total_count": 0, "records": []},
    )
    result = await client.query_records(_DATASET_ID, where="site = 'x'", order_by="site", limit=5)
    assert result.returned_count == 0


async def test_query_records_query_param_builds_search_clause_when_no_where(httpx_mock):
    httpx_mock.add_response(
        url=(
            f"{_CATALOG_URL}/datasets/{_DATASET_ID}/records?limit=10&offset=0"
            "&where=search%28%2A%2C+%22olympic%22%29"
        ),
        json={"total_count": 0, "records": []},
    )
    result = await client.query_records(_DATASET_ID, query="olympic")
    assert result.returned_count == 0


async def test_query_and_where_are_both_sent_combined_with_and(httpx_mock):
    # With both given only `where` was sent, yet the result echoed query="olympic", so
    # every post-2000 record was presented as matching "olympic". ODSQL takes both in
    # one where clause: the caller's filter in parentheses, then the same search()
    # clause the query-only path builds (live-verified, see shared/opendatasoft.py).
    httpx_mock.add_response(
        url=(
            f"{_CATALOG_URL}/datasets/{_DATASET_ID}/records?limit=10&offset=0"
            "&where=%28year+%3E+2000%29+AND+search%28%2A%2C+%22olympic%22%29"
        ),
        json={"total_count": 1, "records": [_RECORD_ENTRY]},
    )
    result = await client.query_records(_DATASET_ID, where="year > 2000", query="olympic")
    assert result.returned_count == 1
    assert result.where == "year > 2000" and result.query == "olympic"


# Free text for the full-text search and the `where` ODSQL clause the portal must receive.
# Live 2026-11-29 on opendata.vancouver.ca: query="l'Île" went out as search(*, 'l''Île')
# and ODSQL answered HTTP 400 ODSQLSyntaxError, as it does for any doubled quote. A
# double-quoted literal takes the apostrophe as it is, a double quote as \" and a
# backslash as \\ (a lone backslash, \n and a raw line break are syntax errors).
_SEARCH_TEXTS = [
    pytest.param("l'Île", 'search(*, "l\'Île")', id="apostrophe"),
    pytest.param("children's", 'search(*, "children\'s")', id="apostrophe-ascii"),
    pytest.param('say "hi"', r'search(*, "say \"hi\"")', id="double-quote"),
    pytest.param('it\'s "x"', r"""search(*, "it's \"x\"")""", id="both-quotes"),
    pytest.param("a\\b", r'search(*, "a\\b")', id="backslash"),
    pytest.param("park\\", r'search(*, "park\\")', id="trailing-backslash"),
    # A backslash before a quote must not close the literal and run the rest as ODSQL.
    pytest.param('\\" OR 1=1', r'search(*, "\\\" OR 1=1")', id="backslash-then-quote"),
    pytest.param("park\r\nbench", 'search(*, "park  bench")', id="line-break"),
]


@pytest.mark.parametrize(("text", "clause"), _SEARCH_TEXTS)
async def test_search_text_is_sent_as_a_double_quoted_odsql_literal(httpx_mock, text, clause):
    httpx_mock.add_response(json={"total_count": 0, "datasets": []})
    await client.search_datasets(text)
    assert httpx_mock.get_requests()[0].url.params["where"] == clause


@pytest.mark.parametrize(("text", "clause"), _SEARCH_TEXTS)
async def test_record_query_text_is_sent_as_a_double_quoted_odsql_literal(httpx_mock, text, clause):
    httpx_mock.add_response(json={"total_count": 0, "records": []})
    await client.query_records(_DATASET_ID, query=text)
    assert httpx_mock.get_requests()[0].url.params["where"] == clause


async def test_a_quote_in_the_text_does_not_leak_into_the_callers_where(httpx_mock):
    httpx_mock.add_response(json={"total_count": 0, "records": []})
    await client.query_records(_DATASET_ID, where="year > 2000", query='Queen\'s "Park"')
    assert httpx_mock.get_requests()[0].url.params["where"] == (
        r"""(year > 2000) AND search(*, "Queen's \"Park\"")"""
    )


async def test_invalid_input_and_not_found_are_typed(httpx_mock):
    with pytest.raises(InvalidInput):
        await client.search_datasets("x", limit=0)
    with pytest.raises(InvalidInput):
        await client.get_dataset(" ")
    with pytest.raises(InvalidInput):
        await client.query_records("abcd", limit=0)

    httpx_mock.add_response(
        url=f"{_CATALOG_URL}/datasets/unknown",
        status_code=404,
        json={
            "error_code": "NotFoundResource",
            "message": "The requested dataset unknown does not exist.",
        },
    )
    with pytest.raises(NotFound):
        await client.get_dataset("unknown")


async def test_over_limit_search_raises_invalid_input_with_error_code(httpx_mock):
    httpx_mock.add_response(
        url=f"{_CATALOG_URL}/datasets?limit=100&offset=0",
        status_code=400,
        json={
            "error_code": "InvalidRESTParameterError",
            "message": "Invalid value for limit API parameter: 999 was found but -1 <= limit <= 100 is expected.",
        },
    )
    with pytest.raises(InvalidInput):
        await client.search_datasets(limit=100)


async def test_malformed_where_clause_raises_invalid_input(httpx_mock):
    httpx_mock.add_response(
        url=f"{_CATALOG_URL}/datasets/{_DATASET_ID}/records?limit=10&offset=0&where=garbage%3D%3D",
        status_code=400,
        json={
            "error_code": "ODSQLSyntaxError",
            "message": "ODSQL syntax exception: unexpected = at position 8 in garbage==.",
        },
    )
    with pytest.raises(InvalidInput):
        await client.query_records(_DATASET_ID, where="garbage==")


async def test_upstream_5xx_becomes_upstream_error(httpx_mock):
    # 500 is retried up to 3 attempts by shared/http.py before this client
    # sees the final failure, so the mock needs a response for each attempt.
    for _ in range(3):
        httpx_mock.add_response(
            url=f"{_CATALOG_URL}/datasets/broken",
            status_code=500,
            json={"error_code": "InternalServerError", "message": "internal error"},
        )
    with pytest.raises(UpstreamError):
        await client.get_dataset("broken")


@pytest.mark.parametrize("bad", ["../../catalog/datasets", "street-trees?select=*", "Street Trees"])
async def test_dataset_ids_that_are_not_slugs_are_rejected(bad):
    with pytest.raises(InvalidInput, match="street-trees"):
        await client.get_dataset(bad)
    with pytest.raises(InvalidInput, match="street-trees"):
        await client.query_records(bad)


# French (lang="fr"): errors, provenance text and licence; English unchanged.


async def test_french_search_provenance(httpx_mock):
    httpx_mock.add_response(
        url=f"{_CATALOG_URL}/datasets?limit=10&offset=0&where=search%28%2A%2C+%22olympic%22%29",
        json={"total_count": 1, "datasets": [_SEARCH_ENTRY]},
    )
    result = await client.search_datasets("olympic", lang="fr")
    assert (result.provenance.coverage or "").startswith(
        "1 jeux de données renvoyés sur 1 correspondants."
    )
    assert "en anglais seulement" in (result.provenance.coverage or "")
    assert "Les licences diffèrent" in (result.provenance.licence or "")


async def test_english_search_provenance_unchanged(httpx_mock):
    httpx_mock.add_response(
        url=f"{_CATALOG_URL}/datasets?limit=10&offset=0&where=search%28%2A%2C+%22olympic%22%29",
        json={"total_count": 1, "datasets": [_SEARCH_ENTRY]},
    )
    result = await client.search_datasets("olympic")
    assert result.provenance.coverage == "1 of 1 total matches returned"


async def test_french_errors(httpx_mock):
    with pytest.raises(InvalidInput, match="Entrée invalide : limit doit être compris"):
        await client.search_datasets(limit=0, lang="fr")
    with pytest.raises(InvalidInput, match="dataset_id doit être un identifiant"):
        await client.get_dataset("Not An Id", lang="fr")
    httpx_mock.add_response(
        url=f"{_CATALOG_URL}/datasets/missing",
        status_code=404,
        json={"error_code": "NotFoundResource", "message": "Unknown dataset: missing"},
    )
    with pytest.raises(NotFound, match="Aucune correspondance trouvée :"):
        await client.get_dataset("missing", lang="fr")


async def test_get_dataset_names_the_data_team(httpx_mock):
    """`metas.custom` holds the team shown on the dataset's page (checked live 2026-12-26)."""
    team = "Arts, Culture, and Community Services - Social Policy and Projects Division"
    custom = {"data-owner": ["City of Vancouver"], "data-team": [team], "note": None}
    entry = {
        "dataset": {
            **_DATASET_DETAIL["dataset"],
            "metas": {"default": _DATASET_META, "custom": custom},
        }
    }
    httpx_mock.add_response(url=f"{_CATALOG_URL}/datasets/{_DATASET_ID}", json=entry)
    detail = await client.get_dataset(_DATASET_ID)
    assert detail.data_team == team
    assert detail.data_owner == "City of Vancouver"
