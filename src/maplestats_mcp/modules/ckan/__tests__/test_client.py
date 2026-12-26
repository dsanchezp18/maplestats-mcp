"""Tests for modules/ckan/client.py.

Fixtures reuse record shapes confirmed live on each portal when its
original per-portal module was written: federal's `_translated` dicts
and `_fra` license fields, BC's literal "null" strings and facet-only
rosters, Québec's French-only extras, Toronto's curated excerpt and
package-level formats, and Yukon's missing DataStore extension.
"""

from __future__ import annotations

import json
import re
from typing import get_args
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from maplestats_mcp.modules.ckan import client, constants
from maplestats_mcp.modules.ckan.schemas import PortalKey
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError, UpstreamUnavailable


def _ok(result: object) -> dict[str, object]:
    return {"help": "help", "success": True, "result": result}


def _error(kind: str, message: str) -> dict[str, object]:
    return {"help": "help", "success": False, "error": {"__type": kind, "message": message}}


def _query(request: httpx.Request) -> dict[str, list[str]]:
    return parse_qs(urlparse(str(request.url)).query)


def _resource_lookup(httpx_mock) -> None:
    """The resource_show answer datastore_search reads first, for a resource that is allowed."""
    httpx_mock.add_response(
        url=re.compile(r".*/action/resource_show\?.*"),
        json=_ok({"id": "res1", "package_id": "pkg1", "url": "https://open.canada.ca/x.csv"}),
        is_optional=True,
    )


_FEDERAL_PACKAGE = {
    "id": "fe1b2c3d",
    "name": "fe1b2c3d",
    "title": "Charities Listing",
    "title_translated": {"en": "Charities Listing", "fr": "Liste des organismes de bienfaisance"},
    "notes": "English notes",
    "notes_translated": {"en": "English notes", "fr": "Notes en français"},
    "keywords": {"en": ["charities"], "fr": ["bienfaisance"]},
    "organization": {"id": "org1", "name": "cra-arc", "title": "Canada Revenue Agency"},
    "license_id": "ca-ogl-lgo",
    "license_title": "Open Government Licence - Canada",
    "metadata_modified": "2026-09-01T12:00:00",
    "num_resources": 1,
    "resources": [
        {
            "id": "res1",
            "package_id": "fe1b2c3d",
            "name": "Data",
            "name_translated": {"en": "Data", "fr": "Données"},
            "format": "CSV",
            "url": "https://example.ca/data.csv",
            "size": "1024",
            "language": ["en", "fr"],
            "datastore_active": "false",
        }
    ],
}


def test_portal_key_literal_matches_registry():
    assert set(get_args(PortalKey)) == set(constants.PORTALS)
    assert len(constants.PORTALS) == 11


def test_list_portals_reports_capabilities_in_both_languages():
    en = client.list_portals("en")
    fr = client.list_portals("fr")
    by_key = {p.portal: p for p in en.portals}
    assert by_key["federal"].has_tags is False
    assert by_key["federal"].has_groups is False
    assert by_key["yt"].has_datastore is False
    assert by_key["bc"].has_groups is True
    # Niagara's only group ("key-thing", checked 2026-11-08) holds no datasets.
    assert by_key["niagara"].has_groups is False
    assert by_key["niagara"].has_datastore is True
    assert {p.portal: p.name for p in fr.portals}["montreal"].startswith("Données ouvertes")


async def test_unknown_portal_is_invalid_input():
    with pytest.raises(InvalidInput, match="Valid portals"):
        await client.search_datasets("atlantis", "x")


async def test_federal_search_picks_french_and_builds_lang_landing(httpx_mock):
    httpx_mock.add_response(json=_ok({"count": 1, "results": [_FEDERAL_PACKAGE]}))
    result = await client.search_datasets("federal", "charities", lang="fr")
    package = result.packages[0]
    assert package.title == "Liste des organismes de bienfaisance"
    assert package.notes_excerpt == "Notes en français"
    assert package.landing_page_url == "https://open.canada.ca/data/fr/dataset/fe1b2c3d"
    assert result.provenance.source == "ckan-federal"
    request = httpx_mock.get_request()
    assert str(request.url).startswith(constants.PORTALS["federal"].base_url)


async def test_federal_get_dataset_translates_keywords_and_resources(httpx_mock):
    httpx_mock.add_response(json=_ok(_FEDERAL_PACKAGE))
    detail = await client.get_dataset("federal", "fe1b2c3d", lang="fr")
    assert detail.keywords == ["bienfaisance"]
    assert detail.resources[0].name == "Données"
    assert detail.resources[0].size == 1024
    assert detail.resources[0].datastore_active is False
    assert detail.resources[0].language == ["en", "fr"]


def _searched(name: str, **fields: object) -> dict[str, object]:
    return {"id": name, "name": name, "title": name, "num_resources": 1, **fields}


@pytest.mark.parametrize(
    ("portal", "fields", "expected"),
    [
        # Ontario's ckanext-scheming field, as in its package_show.
        ("on", {"update_frequency": "yearly"}, "yearly"),
        # Federal ISO 8601 code, in the portal's own words.
        ("federal", {"frequency": "P1M"}, "Monthly"),
        ("ab", {"updatefrequency": "Annual"}, "Annual"),
        ("toronto", {"refresh_rate": "Monthly"}, "Monthly"),
        # Québec writes it in French only.
        ("qc", {"update_frequency": "annual"}, "annual"),
        # No frequency field on the portal, or none on the dataset.
        ("bc", {"update_frequency": "yearly"}, None),
        ("on", {}, None),
    ],
)
async def test_search_results_state_update_frequency(httpx_mock, portal, fields, expected):
    httpx_mock.add_response(json=_ok({"count": 1, "results": [_searched("d1", **fields)]}))
    result = await client.search_datasets(portal, "names")
    assert result.packages[0].update_frequency == expected


@pytest.mark.parametrize(
    ("portal", "fields", "expected"),
    [
        # Toronto publishes every dataset as "City of Toronto"; the division is here
        # (Dinesafe, checked live 2026-11-10).
        ("toronto", {"owner_division": "Toronto Public Health"}, "Toronto Public Health"),
        ("yt", {"custodian": "Highways and Public Works"}, "Highways and Public Works"),
        # Ontario names the branch in both languages and leaves `maintainer` null
        # (historical-fish-stocking-data, checked live 2026-12-26).
        (
            "on",
            {
                "maintainer": None,
                "maintainer_branch": {"en": "Fish and Wildlife Services Branch", "fr": "Pêche"},
            },
            "Fish and Wildlife Services Branch",
        ),
        ("on", {"maintainer_branch": {"en": "", "fr": ""}}, None),
        # The field means nothing on a portal that does not state it.
        ("on", {"owner_division": "Someone"}, None),
        ("toronto", {}, None),
    ],
)
async def test_search_results_name_the_owning_division(httpx_mock, portal, fields, expected):
    httpx_mock.add_response(json=_ok({"count": 1, "results": [_searched("d1", **fields)]}))
    result = await client.search_datasets(portal, "names")
    assert result.packages[0].owner_unit == expected


async def test_get_dataset_keeps_toronto_owner_division(httpx_mock):
    package = _searched(
        "dinesafe",
        owner_division="Toronto Public Health",
        refresh_rate="Daily",
        last_refreshed="2026-11-10 08:17:15.620381",
        resources=[],
    )
    httpx_mock.add_response(json=_ok(package))
    detail = await client.get_dataset("toronto", "dinesafe")
    assert detail.extras["owner_division"] == "Toronto Public Health"
    assert detail.extras["refresh_rate"] == "Daily"


@pytest.mark.parametrize(
    ("portal", "resources", "expected"),
    [
        # Dinesafe's shape: eight resources, one with an active DataStore.
        (
            "toronto",
            [{"id": f"r{i}", "datastore_active": False} for i in range(7)]
            + [{"id": "r7", "datastore_active": True}],
            1,
        ),
        ("federal", [{"id": "r1", "datastore_active": "false"}], 0),
        ("federal", [{"id": "r1"}], 0),
        # Yukon has no DataStore extension at all.
        ("yt", [{"id": "r1", "datastore_active": True}], None),
        # No resources listed: unknown, not zero.
        ("toronto", None, None),
    ],
)
async def test_search_results_count_datastore_resources(httpx_mock, portal, resources, expected):
    fields = {} if resources is None else {"resources": resources}
    httpx_mock.add_response(json=_ok({"count": 1, "results": [_searched("d1", **fields)]}))
    result = await client.search_datasets(portal, "names")
    assert result.packages[0].datastore_resources == expected


async def test_search_update_frequency_follows_the_language(httpx_mock):
    httpx_mock.add_response(json=_ok({"count": 1, "results": [_searched("d1", frequency="P1M")]}))
    result = await client.search_datasets("federal", "x", lang="fr")
    assert result.packages[0].update_frequency == "Mensuel"


async def test_search_rejects_out_of_bounds_paging():
    with pytest.raises(InvalidInput):
        await client.search_datasets("on", rows=0)
    with pytest.raises(InvalidInput):
        await client.search_datasets("on", rows=constants.SEARCH_ROWS_MAX + 1)
    with pytest.raises(InvalidInput):
        await client.search_datasets("on", start=-1)


async def test_search_sends_fq_and_sort(httpx_mock):
    httpx_mock.add_response(json=_ok({"count": 0, "results": []}))
    await client.search_datasets("on", "water", fq="res_format:CSV", sort="metadata_modified desc")
    params = _query(httpx_mock.get_request())
    assert params["fq"] == ["res_format:CSV"]
    assert params["sort"] == ["metadata_modified desc"]


async def test_ontario_extras_use_translated_values(httpx_mock):
    package = {
        "id": "on1",
        "name": "on-dataset",
        "title": "T",
        "organization": {"id": "o", "name": "health", "title": "Health"},
        "access_level": "open",
        "geographic_coverage": "Ontario",
        "geographic_coverage_translated": {"en": "Ontario", "fr": "Ontario (province)"},
        "maintainer": "",
        "resources": [{"id": "r", "url": "u", "data_range_start": "2020-01-01"}],
    }
    httpx_mock.add_response(json=_ok(package))
    detail = await client.get_dataset("on", "on1", lang="fr")
    assert detail.extras == {"access_level": "open", "geographic_coverage": "Ontario (province)"}
    assert detail.resources[0].extras == {"data_range_start": "2020-01-01"}


async def test_bc_null_strings_become_none(httpx_mock):
    package = {
        "id": "bc1",
        "name": "bc-dataset",
        "title": "Wildfire perimeters",
        "organization": {"id": "o", "name": "bcws", "title": "BC Wildfire Service"},
        "license_url": "null",
        "resources": [
            {"id": "r", "url": "https://x", "format": "null", "mimetype": "null"},
        ],
    }
    httpx_mock.add_response(json=_ok(package))
    detail = await client.get_dataset("bc", "bc1")
    assert detail.license_url is None
    assert detail.resources[0].format is None
    assert detail.resources[0].mimetype is None
    assert detail.landing_page_url == "https://catalogue.data.gov.bc.ca/dataset/bc1"


async def test_bc_organizations_come_from_search_facet(httpx_mock):
    httpx_mock.add_response(
        json=_ok(
            {
                "count": 10,
                "results": [],
                "search_facets": {
                    "organization": {
                        "items": [{"name": "bc-stats", "display_name": "BC Stats", "count": 42}]
                    }
                },
            }
        )
    )
    result = await client.list_organizations("bc")
    assert result.organizations[0].title == "BC Stats"
    assert result.organizations[0].package_count == 42
    params = _query(httpx_mock.get_request())
    assert httpx_mock.get_request().url.path.endswith("package_search")
    assert json.loads(params["facet.field"][0]) == ["organization"]


async def test_bc_groups_come_from_search_facet(httpx_mock):
    httpx_mock.add_response(
        json=_ok({"search_facets": {"groups": {"items": [{"name": "health", "count": 3}]}}})
    )
    result = await client.list_groups("bc")
    assert result.groups[0].landing_page_url == "https://catalogue.data.gov.bc.ca/group/health"


async def test_all_fields_organization_list(httpx_mock):
    httpx_mock.add_response(
        json=_ok(
            [{"id": "1", "name": "city-of-regina", "title": "City of Regina", "package_count": 9}]
        )
    )
    result = await client.list_organizations("regina")
    assert result.organizations[0].id == "1"
    assert _query(httpx_mock.get_request())["all_fields"] == ["true"]


async def test_organization_image_prefers_display_url(httpx_mock):
    httpx_mock.add_response(
        json=_ok(
            {
                "id": "o",
                "name": "ville",
                "title": "Ville de Rimouski",
                "image_url": "2020-11-11-154709.png",
                "image_display_url": "https://www.donneesquebec.ca/logo.png",
            }
        )
    )
    detail = await client.get_organization("qc", "ville")
    assert detail.image_url == "https://www.donneesquebec.ca/logo.png"
    assert detail.landing_page_url == "https://www.donneesquebec.ca/recherche/organization/ville"


async def test_quebec_extras_and_name_based_landing(httpx_mock):
    package = {
        "id": "d2d9",
        "name": "transport-collectif",
        "title": "Transport collectif",
        "organization": {"id": "o", "name": "ville-de-rimouski", "title": "Ville de Rimouski"},
        "language": "FR",
        "spatial_data": "Oui",
        "methodologie": "Projection: EPSG:4326",
        "tags": [{"name": "transport"}],
        "groups": [{"name": "transport", "title": "Transport"}],
        "isopen": True,
        "resources": [],
    }
    httpx_mock.add_response(json=_ok(package))
    detail = await client.get_dataset("qc", "transport-collectif", lang="en")
    assert detail.title == "Transport collectif"
    assert detail.extras["spatial_data"] == "Oui"
    assert detail.extras["methodologie"] == "Projection: EPSG:4326"
    assert detail.tags == ["transport"]
    assert detail.groups == ["transport"]
    assert detail.is_open is True
    assert detail.landing_page_url.endswith("/dataset/transport-collectif")


async def test_toronto_summary_uses_excerpt_and_package_formats(httpx_mock):
    package = {
        "id": "uuid-1",
        "name": "bike-share-toronto",
        "title": "Bike Share Toronto",
        "excerpt": "Curated excerpt",
        "notes": "Long notes",
        "formats": ["CSV", "JSON"],
        "organization": {"id": "o", "name": "city-of-toronto", "title": "City of Toronto"},
        "resources": [],
    }
    httpx_mock.add_response(json=_ok({"count": 1, "results": [package]}))
    result = await client.search_datasets("toronto", "bike")
    summary = result.packages[0]
    assert summary.notes_excerpt == "Curated excerpt"
    assert summary.resource_formats == ["CSV", "JSON"]
    assert summary.landing_page_url == "https://open.toronto.ca/dataset/bike-share-toronto/"


async def test_federal_has_no_tags_or_groups():
    with pytest.raises(InvalidInput, match="tags"):
        await client.list_tags("federal")
    with pytest.raises(InvalidInput, match="groups"):
        await client.list_groups("federal")
    with pytest.raises(InvalidInput, match="groups"):
        await client.get_group("toronto", "x")


@pytest.mark.parametrize("portal", ["yt", "ab"])
async def test_portals_without_working_datastore_fail_fast(portal):
    with pytest.raises(InvalidInput, match="DataStore"):
        await client.datastore_search(portal, "res1")


async def test_unfiltered_tags_are_truncated_and_filtered_are_not(httpx_mock):
    tags = [f"tag{i}" for i in range(constants.TAG_LIST_MAX + 5)]
    httpx_mock.add_response(json=_ok(tags))
    result = await client.list_tags("montreal")
    assert result.truncated is True
    assert len(result.tags) == constants.TAG_LIST_MAX
    assert result.total_count == constants.TAG_LIST_MAX + 5

    httpx_mock.add_response(json=_ok([{"id": "1", "name": "velo"}]))
    filtered = await client.list_tags("montreal", query="vel")
    assert filtered.truncated is False
    assert filtered.tags == ["velo"]
    assert _query(httpx_mock.get_requests()[-1])["query"] == ["vel"]


async def test_licenses_use_fra_fields_and_optional_flags(httpx_mock):
    httpx_mock.add_response(
        json=_ok(
            [
                {
                    "id": "ca-ogl-lgo",
                    "title": "Open Government Licence - Canada",
                    "title_fra": "Licence du gouvernement ouvert - Canada",
                    "url": "https://open.canada.ca/en/open-government-licence-canada",
                    "url_fra": "https://ouvert.canada.ca/fr/licence-du-gouvernement-ouvert-canada",
                    "is_okd_compliant": True,
                    "domain_data": "True",
                }
            ]
        )
    )
    result = await client.list_licenses("federal", lang="fr")
    lic = result.licenses[0]
    assert lic.title == "Licence du gouvernement ouvert - Canada"
    assert lic.url is not None
    assert lic.url.startswith("https://ouvert.canada.ca/fr/")
    assert lic.is_okd_compliant is True
    assert lic.domain_data is True
    assert lic.is_osi_compliant is None


async def test_404_maps_to_not_found(httpx_mock):
    httpx_mock.add_response(status_code=404, json=_error("Not Found Error", "Introuvable"))
    with pytest.raises(NotFound):
        await client.get_dataset("qc", "does-not-exist")


async def test_toronto_html_404_still_maps_to_not_found(httpx_mock):
    httpx_mock.add_response(status_code=404, text="<html>404 Error</html>")
    with pytest.raises(NotFound):
        await client.get_dataset("toronto", "missing")


async def test_montreal_409_maps_to_invalid_input(httpx_mock):
    httpx_mock.add_response(status_code=409, json=_error("Search Error", "bad fq"))
    with pytest.raises(InvalidInput):
        await client.search_datasets("montreal", fq="((")


async def test_unsuccessful_envelope_is_upstream_error(httpx_mock):
    httpx_mock.add_response(json={"help": "h", "success": False})
    with pytest.raises(UpstreamError):
        await client.get_resource("nt", "r1")


async def test_timeout_is_upstream_unavailable(httpx_mock):
    httpx_mock.add_exception(httpx.ReadTimeout("slow"), is_reusable=True)
    with pytest.raises(UpstreamUnavailable):
        await client.get_dataset("ab", "x")


async def test_empty_ids_are_rejected():
    with pytest.raises(InvalidInput):
        await client.get_dataset("on", "  ")
    with pytest.raises(InvalidInput):
        await client.get_organization("on", "")
    with pytest.raises(InvalidInput):
        await client.get_resource("on", " ")
    with pytest.raises(InvalidInput):
        await client.get_group("on", "")


async def test_datastore_search_encodes_filters_and_parses_rows(httpx_mock):
    _resource_lookup(httpx_mock)
    httpx_mock.add_response(
        json=_ok(
            {
                "records": [{"_id": 1, "Year": "2024"}],
                "fields": [{"id": "_id", "type": "int"}, {"id": "Year", "type": "text"}],
                "total": 57,
            }
        )
    )
    result = await client.datastore_search("federal", "res1", filters={"Year": "2024"}, limit=5)
    assert result.total_count == 57
    assert [f.id for f in result.fields] == ["_id", "Year"]
    assert json.loads(_query(httpx_mock.get_requests()[-1])["filters"][0]) == {"Year": "2024"}


async def test_datastore_search_rejects_bad_paging():
    with pytest.raises(InvalidInput):
        await client.datastore_search("on", "r", limit=0)
    with pytest.raises(InvalidInput):
        await client.datastore_search("on", "r", limit=constants.DATASTORE_ROWS_MAX + 1)
    with pytest.raises(InvalidInput):
        await client.datastore_search("on", "r", offset=-1)


@pytest.mark.parametrize("portal", sorted(constants.PORTALS))
async def test_every_portal_routes_to_its_own_base_url(portal, httpx_mock):
    httpx_mock.add_response(json=_ok({"count": 0, "results": []}))
    result = await client.search_datasets(portal)
    assert str(httpx_mock.get_request().url).startswith(constants.PORTALS[portal].base_url)
    assert result.provenance.source == f"ckan-{portal}"


async def test_all_fields_rosters_are_paged_past_the_25_cap(httpx_mock):
    # CKAN returns at most 25 entries per all_fields call: Open Alberta's 405
    # organizations and Yukon's 27 both came back as 25 (live 2026-10-03).
    names = [f"org-{i:03d}" for i in range(27)]
    pages = [names[:25], names[25:]]
    for page in pages:
        httpx_mock.add_response(
            json=_ok([{"id": n, "name": n, "title": n, "package_count": 1} for n in page])
        )
    result = await client.list_organizations("yt")
    assert result.total_count == 27
    assert [o.name for o in result.organizations] == names
    offsets = [_query(r)["offset"] for r in httpx_mock.get_requests()]
    assert offsets == [["0"], ["25"]]


async def test_roster_paging_stops_when_offset_is_ignored(httpx_mock):
    page = [{"id": f"g{i}", "name": f"g{i}", "title": "G", "package_count": 0} for i in range(25)]
    httpx_mock.add_response(json=_ok(page), is_reusable=True)
    result = await client.list_groups("regina")
    assert result.total_count == 25


async def test_datastore_unknown_filter_column_is_rejected(httpx_mock):
    _resource_lookup(httpx_mock)
    httpx_mock.add_response(
        json=_ok(
            {
                "records": [{"_id": 1, "Year": "2024"}],
                "fields": [{"id": "_id", "type": "int"}, {"id": "Year", "type": "text"}],
                "total": 57,
            }
        )
    )
    with pytest.raises(InvalidInput, match="unknown filter column"):
        await client.datastore_search("federal", "res1", filters={"Yeer": "2024"})


@pytest.mark.parametrize("filter_name, valid", [("category", True), ("categroy", False)])
async def test_datastore_filter_validation_uses_full_schema_with_projection(
    httpx_mock, filter_name, valid
):
    _resource_lookup(httpx_mock)
    httpx_mock.add_response(
        json=_ok(
            {
                "records": [{"measure_name": "Bankruptcies"}],
                "fields": [{"id": "measure_name", "type": "text"}],
                "total": 1,
            }
        )
    )
    httpx_mock.add_response(
        json=_ok(
            {
                "records": [],
                "fields": [
                    {"id": "measure_name", "type": "text"},
                    {"id": "category", "type": "text"},
                ],
                "total": 10,
            }
        )
    )
    if valid:
        result = await client.datastore_search(
            "toronto", "r", fields="measure_name", filters={filter_name: "Community"}
        )
        assert result.records == [{"measure_name": "Bankruptcies"}]
        assert [field.id for field in result.fields] == ["measure_name"]
    else:
        with pytest.raises(InvalidInput, match="unknown filter column"):
            await client.datastore_search(
                "toronto", "r", fields="measure_name", filters={filter_name: "Community"}
            )
    requests = httpx_mock.get_requests()
    assert _query(requests[2])["limit"] == ["0"]
    assert "fields" not in _query(requests[2])


async def test_unsuccessful_envelope_message_is_short(httpx_mock):
    httpx_mock.add_response(
        json={"success": False, "error": {"message": "x" * 5000, "__type": "Validation Error"}}
    )
    with pytest.raises(UpstreamError) as caught:
        await client.get_dataset("regina", "anything")
    assert len(str(caught.value)) < 400


async def test_html_404_body_is_reduced_to_its_title(httpx_mock):
    # Toronto's CKAN answers a 404 with an HTML page, not a CKAN envelope.
    page = "<html><head><title>404 Not Found</title></head><body>" + "y" * 4000 + "</body></html>"
    httpx_mock.add_response(status_code=404, text=page)
    with pytest.raises(NotFound) as caught:
        await client.get_dataset("toronto", "missing")
    assert "404 Not Found" in str(caught.value) and "<" not in str(caught.value)


async def test_network_failure_names_the_exception(httpx_mock):
    for _ in range(3):
        httpx_mock.add_exception(httpx.ConnectError("connection refused"))
    with pytest.raises(UpstreamUnavailable, match="ConnectError"):
        await client.get_dataset("regina", "anything")


# --- French output ------------------------------------------------------------------------


async def test_french_errors_use_the_typed_template():
    with pytest.raises(InvalidInput, match="Entrée invalide") as exc:
        await client.search_datasets("on", rows=0, lang="fr")
    assert "rows doit être entre 1 et" in str(exc.value)
    with pytest.raises(InvalidInput, match="portail CKAN inconnu"):
        await client.get_dataset("nowhere", "x", lang="fr")
    with pytest.raises(InvalidInput, match="n'utilise pas les mots-clés CKAN"):
        await client.list_tags("federal", lang="fr")
    with pytest.raises(InvalidInput, match="n'a pas d'extension DataStore"):
        await client.datastore_search("yt", "r1", lang="fr")


async def test_english_errors_are_unchanged():
    with pytest.raises(InvalidInput) as exc:
        await client.search_datasets("on", rows=0)
    assert str(exc.value) == f"rows must be between 1 and {constants.SEARCH_ROWS_MAX}, got 0."
    with pytest.raises(InvalidInput) as exc:
        await client.list_groups("federal")
    assert str(exc.value) == (
        "The 'federal' portal does not use CKAN groups (group_list is empty upstream)."
    )


async def test_french_upstream_404_from_the_portal(httpx_mock):
    httpx_mock.add_response(status_code=404, json=_error("Not Found Error", "Not found"))
    with pytest.raises(NotFound, match="Aucune correspondance trouvée"):
        await client.get_dataset("federal", "missing", lang="fr")


async def test_french_dataset_provenance(httpx_mock):
    httpx_mock.add_response(json=_ok({**_FEDERAL_PACKAGE, "isopen": True}))
    detail = await client.get_dataset("federal", "fe1b2c3d", lang="fr")
    assert detail.title == "Liste des organismes de bienfaisance"
    licence = detail.provenance.licence or ""
    assert licence.startswith("Licence du jeu de données : Open Government Licence - Canada")
    assert licence.endswith("Une licence ouverte.")


async def test_english_dataset_provenance_is_unchanged(httpx_mock):
    httpx_mock.add_response(json=_ok({**_FEDERAL_PACKAGE, "isopen": True}))
    detail = await client.get_dataset("federal", "fe1b2c3d")
    assert detail.provenance.licence == (
        "Dataset licence: Open Government Licence - Canada. An open licence."
    )


async def test_a_city_licence_ckan_does_not_list_is_still_open(httpx_mock):
    # Toronto's package_show on 2026-11-18: its own open licence, isopen false.
    package = {
        **_FEDERAL_PACKAGE,
        "isopen": False,
        "license_id": "open-government-licence-toronto",
        "license_title": "open-government-licence-toronto",
    }
    httpx_mock.add_response(json=_ok(package))
    detail = await client.get_dataset("federal", "fe1b2c3d")
    assert detail.is_open is True
    assert (detail.provenance.licence or "").endswith("An open licence.")


async def test_a_restricted_licence_keeps_the_portal_flag(httpx_mock):
    package = {**_FEDERAL_PACKAGE, "isopen": False, "license_id": "other-closed",
               "license_title": "Other (Not Open)"}  # fmt: skip
    httpx_mock.add_response(json=_ok(package))
    detail = await client.get_dataset("federal", "fe1b2c3d")
    assert detail.is_open is False


async def test_french_search_coverage_and_limits(httpx_mock):
    httpx_mock.add_response(json=_ok({"count": 7, "results": [_FEDERAL_PACKAGE]}), is_reusable=True)
    result = await client.search_datasets("federal", "bienfaisance", lang="fr")
    assert result.provenance.coverage == "1 résultats renvoyés sur 7 au total"
    assert result.provenance.limits == f"au plus {constants.SEARCH_ROWS_MAX} résultats par requête"
    english = await client.search_datasets("federal", "bienfaisance")
    assert english.provenance.coverage == "1 of 7 total matches returned"


def test_french_portal_names():
    names = {p.portal: p.name for p in client.list_portals("fr").portals}
    assert names["federal"] == "Portail du gouvernement ouvert (ouvert.canada.ca)"
    assert names["on"].startswith("Catalogue de données de l'Ontario")
    assert names["qc"].startswith("Données Québec")


@pytest.mark.parametrize("answer", [None, {"unexpected": "shape"}, "oops"])
async def test_roster_page_that_is_not_a_list_is_an_upstream_error(httpx_mock, answer):
    # len(None) was a bare TypeError; a dict ended the loop as an empty roster
    # that was then cached.
    httpx_mock.add_response(json=_ok(answer))
    with pytest.raises(UpstreamError, match="not a list of entries"):
        await client.list_organizations("yt")


async def test_group_roster_page_that_is_not_a_list_is_bilingual(httpx_mock):
    httpx_mock.add_response(json=_ok({"unexpected": "shape"}))
    with pytest.raises(UpstreamError, match="et non par une liste"):
        await client.list_groups("regina", lang="fr")
