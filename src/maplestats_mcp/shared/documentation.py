"""Where each source's documentation is: the tools that explain a figure.

Provenance says where a result came from; this table says where to read what
it means. For each module folder it names the tools that return the
publisher's own definitions, methods, data dictionaries and dataset records,
so docs_find_data_documentation can answer "what documents this figure?" the
same way for every source. Plain data (no module imports), like
challenge_notes.py.

A route's text is the named tool's own first description line, read from the
tool catalogue, so it cannot drift from the tool. tests/test_documentation_routes.py
fails for a route naming a tool or a module that does not exist.

Kinds:
- definition: the publisher's wording of a concept, variable or category.
- method: how the figures are collected, estimated and revised.
- data_dictionary: the columns, dimensions, codes and units of one dataset.
- dataset_record: the publisher's record of a dataset: licence, update cycle,
  dates, contact.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

RouteKind = Literal["definition", "method", "data_dictionary", "dataset_record"]


@dataclass(frozen=True)
class Route:
    kind: RouteKind
    tool: str
    # Arguments that are the same for every call from this source.
    arguments: dict[str, str | int] = field(default_factory=dict)


def _dictionary(*tools: str) -> tuple[Route, ...]:
    return tuple(Route("data_dictionary", tool) for tool in tools)


# The SDMX sources share one shape: a describe tool that lists a dataset's
# dimensions, codes and units.
ROUTES: dict[str, tuple[Route, ...]] = {
    "statcan": (
        Route("definition", "statcan_concepts_search"),
        Route("definition", "statcan_concepts_get_definition"),
        Route("method", "statcan_surveys_get_survey_metadata"),
        Route("method", "statcan_reference_get_section_text"),
        Route("method", "statcan_sdg_get_indicator_metadata"),
        Route("data_dictionary", "wds_get_cube_metadata"),
        Route("data_dictionary", "sdmx_get_structure"),
        Route("data_dictionary", "sdmx_space_get_structure"),
        Route("data_dictionary", "statcan_pumf_get_codebook"),
        Route("data_dictionary", "statcan_lode_describe"),
        Route("data_dictionary", "statcan_geosuite_describe_table"),
        Route("data_dictionary", "rdaas_search_classifications"),
    ),
    # The City's Neighbourhood Profiles are Census of Population figures (IMDB
    # record 3901), so the census concepts are StatCan's.
    "toronto": (
        Route("definition", "statcan_concepts_search"),
        Route("method", "ckan_get_dataset_documents", {"portal": "toronto"}),
        Route("method", "statcan_surveys_get_survey_metadata", {"survey_id": 3901}),
        Route("data_dictionary", "ckan_describe_resource", {"portal": "toronto"}),
        Route("dataset_record", "ckan_get_dataset", {"portal": "toronto"}),
    ),
    "ckan": (
        Route("method", "ckan_get_dataset_documents"),
        Route("data_dictionary", "ckan_describe_resource"),
        Route("dataset_record", "ckan_get_dataset"),
        Route("dataset_record", "ckan_list_licenses"),
    ),
    "socrata": (Route("dataset_record", "socrata_get_dataset"),),
    "arcgis_hub": (Route("dataset_record", "arcgis_hub_get_dataset"),),
    "opendatasoft_vancouver": (Route("dataset_record", "opendatasoft_vancouver_get_dataset"),),
    "nl_opendata": (Route("dataset_record", "nl_opendata_get_dataset"),),
    "ab_opendata": (
        Route("data_dictionary", "ab_opendata_describe_resource"),
        Route("dataset_record", "ab_opendata_get_dataset"),
    ),
    "ab_economic": _dictionary("ab_economic_get_table_fields"),
    "borealis": (Route("dataset_record", "borealis_odesi_get_dataset"),),
    "boc": (Route("dataset_record", "boc_get_series"),),
    "cmhc": (Route("method", "cmhc_get_methodology"),),
    "cihi": (Route("method", "cihi_workforce_get_notes"),),
    "cgc": _dictionary("cgc_exports_describe", "cgc_weekly_describe"),
    "eccc": _dictionary("eccc_coverages_describe"),
    "eccc_datamart": _dictionary("eccc_datamart_describe_file"),
    "ircc": _dictionary("ircc_monthly_describe_table"),
    "ised": _dictionary("ised_ip_horizons_get_dictionary"),
    "nfd": _dictionary("nfd_describe_table"),
    "oeb": _dictionary("oeb_describe_dataset"),
    "phac_infobase": _dictionary("phac_infobase_describe_dataset"),
    "transit": (Route("dataset_record", "transit_get_feed_info"),),
    "abs": _dictionary("abs_describe_dataset"),
    "bis": _dictionary("bis_describe_dataset"),
    "ecb": _dictionary("ecb_describe_dataset"),
    "eurostat": _dictionary("eurostat_describe_dataset"),
    "fed": _dictionary("fed_describe_release"),
    "ilo": _dictionary("ilo_describe_dataset"),
    "imf": _dictionary("imf_describe_dataset"),
    "oecd": _dictionary("oecd_describe_dataset"),
}


def routes_for(module: str) -> tuple[Route, ...]:
    """The documentation routes of a module folder; empty when none is recorded."""
    return ROUTES.get(module, ())
