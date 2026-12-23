"""Constants for every Canadian ArcGIS Hub portal this server covers.

Every portal below was verified live (2026-09-18 to 2026-09-20) to run
the identical Hub Search API v3 and classic ArcGIS REST query API, so
one client serves all of them; the only per-portal difference is the
domain. Each portal keeps its own rate-limit bucket (`arcgis-<key>`)
so a burst against one city never throttles another.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Portal:
    domain: str
    name_en: str
    name_fr: str
    bilingual_content: bool = False
    note: str | None = None
    # See shared/arcgis.py's ArcGISHubConfig.collection. A site whose only
    # collection is "all" also lists Hub pages and apps, so its searches
    # default to `default_item_type`.
    collection: str = "dataset"
    default_item_type: str | None = None
    # False when the site's download API is broken for every item, so
    # get_dataset does not hand out dead links (rows stay queryable).
    downloads: bool = True
    # Service hosts known to fail from some networks; the live smoke test skips
    # their items instead of failing the whole portal.
    unreliable_hosts: tuple[str, ...] = ()
    # True when the site lists only links and documents, no feature service: its items
    # come with download links, and the live smoke test does not look for rows.
    links_only: bool = False
    # A narrower default search collection when item detail needs the full catalogue.
    search_collection: str | None = None
    # Exact HTTPS hosts for file URLs in this portal's Document Link items.
    file_hosts: tuple[str, ...] = ()
    # Items whose own terms forbid passing copies on: search and detail (with those terms)
    # stay, but their rows are not served.
    withheld_items: frozenset[str] = frozenset()


_NL_LICENCE = "https://opendata.gov.nl.ca/public/opendata/page/?page-id=licence"

PORTALS: dict[str, Portal] = {
    "mb": Portal(
        "geoportal.gov.mb.ca",
        "Data MB (Manitoba)",
        "Data MB (Manitoba)",
        bilingual_content=True,
    ),
    # Removed on 2026-10-03 and added back on 2026-11-03 after its terms were
    # read again: saskatchewan.ca's own Terms of Use say they do not apply to
    # SERVICENAME.saskatchewan.ca sub-sites, and 110 of the 129 items carry the
    # GOS Standard Unrestricted Use Data Licence v2.0, which allows commercial
    # use. The 4 items with no licence fall back on saskatchewan.ca/copyright
    # (non-commercial reproduction only), hence the note.
    "sk": Portal(
        "geohub.saskatchewan.ca",
        "Saskatchewan GeoHub (Government of Saskatchewan)",
        "GeoHub de la Saskatchewan (gouvernement de la Saskatchewan)",
        note=(
            "Provincial geospatial data. 129 datasets confirmed live 2026-11-03 (roads, forest "
            "inventory, land cover, wildlife lands). Licences vary by item: 110 carry the "
            "Government of Saskatchewan Standard Unrestricted Use Data Licence v2.0 "
            "(https://gisappl.saskatchewan.ca/Html5Ext/Resources/"
            "GOS_Standard_Unrestricted_Use_Data_Licence_v2.0.pdf; commercial use allowed, "
            "attribution required), 12 GeoBase/Open Government Licence - Canada, and 4 none, "
            "for which saskatchewan.ca/copyright allows non-commercial reproduction only. "
            "Check each item's license_info."
        ),
    ),
    "pe": Portal(
        "data.princeedwardisland.ca",
        "Prince Edward Island open-data portal",
        "Portail de données ouvertes de l'Île-du-Prince-Édouard",
        bilingual_content=True,
    ),
    # Both Newfoundland and Labrador hubs: every item's licence read 2026-12-23. The
    # robots.txt files are the ones every Hub site has (/api/ is not disallowed).
    "nl_geohub": Portal(
        "geohub-gnl.hub.arcgis.com",
        "Newfoundland and Labrador GeoHub (Government of Newfoundland and Labrador)",
        "GeoHub de Terre-Neuve-et-Labrador (gouvernement de Terre-Neuve-et-Labrador)",
        note=(
            "Provincial geospatial data. 25 datasets confirmed live 2026-12-23 (wildfires since "
            "2006, forest harvest, resource roads, aquaculture sites, communities). Licences "
            "vary by item: 21 carry the Open Government Licence - Newfoundland and Labrador "
            f"({_NL_LICENCE}), one the "
            "Government of Canada's, and the two ecoregion layers none, so do not treat those as "
            "open. Provincial Protected Areas has its own terms, which forbid giving copies to a "
            "third party: its rows are not served here. In 'FAL - Wildfire', the LONGITUDE "
            "column lacks its minus sign for 84 of 2,719 fires (2023 to 2026), two of them with "
            "LATITUDE and LONGITUDE swapped too, and is returned as published: use "
            "return_geometry=true, whose points are right (Web Mercator metres). Check each "
            "item's license_info."
        ),
        # Search covers the whole catalogue, and item detail for its dashboards and
        # apps answers 404 in the "dataset" collection (live 2026-12-23).
        collection="all",
        search_collection="dataset",
        withheld_items=frozenset({"00334d53ecf04512b9c901f311a03dcd"}),
    ),
    "nl_water": Portal(
        "nl-water-resources-geohub-gnl.hub.arcgis.com",
        "Newfoundland and Labrador Water Resources GeoHub",
        "GeoHub des ressources en eau de Terre-Neuve-et-Labrador",
        note=(
            "Provincial water data. 30 datasets confirmed live 2026-12-23 (flood hazard zones, "
            "public water supply areas, water rights, permits, dams, hydrometric stations, "
            "sewage outfalls). 29 carry the Open Government Licence - Newfoundland and Labrador "
            f"({_NL_LICENCE}); 'Climate Change "
            "Annual Projections _ Climate Stations' states none, so do not treat it as open. "
            "Check each item's license_info."
        ),
        collection="all",
        search_collection="dataset",
    ),
    "london": Portal(
        "opendata.london.ca", "City of London (Ontario) Open Data", "Ville de London (Ontario)"
    ),
    "kitchener": Portal(
        "open-kitchenergis.opendata.arcgis.com", "Kitchener GeoHub", "Kitchener GeoHub"
    ),
    "windsor": Portal(
        "open-data-portal-citywindsor.hub.arcgis.com",
        "Windsor Open Data Portal",
        "Portail de données ouvertes de Windsor",
    ),
    "saskatoon": Portal(
        "data-citysaskatoon.opendata.arcgis.com",
        "City of Saskatoon Open Data Site",
        "Site de données ouvertes de la Ville de Saskatoon",
    ),
    "victoria": Portal(
        "opendata.victoria.ca",
        "City of Victoria Open Data Portal (VicMap)",
        "Portail de données ouvertes de la Ville de Victoria",
    ),
    "surrey": Portal(
        "opendata-surrey.hub.arcgis.com",
        "City of Surrey Open Data Catalog",
        "Catalogue de données ouvertes de la Ville de Surrey",
    ),
    "ottawa": Portal(
        "open.ottawa.ca",
        "City of Ottawa Open Data",
        "Données ouvertes de la Ville d'Ottawa",
        # Excel workbooks and linked 311 files are outside the dataset collection.
        collection="all",
        search_collection="dataset",
        file_hosts=("opendata.ottawa.ca", "311opendatastorage.blob.core.windows.net"),
    ),
    "halifax": Portal(
        "data-hrm.hub.arcgis.com",
        "Halifax Regional Municipality (HRM) Open Data",
        "Données ouvertes de la municipalité régionale de Halifax",
    ),
    "mississauga": Portal(
        "data.mississauga.ca",
        "City of Mississauga Open Data",
        "Données ouvertes de la Ville de Mississauga",
    ),
    "peel": Portal(
        "data.peelregion.ca", "Region of Peel Open Data", "Données ouvertes de la région de Peel"
    ),
    "durham": Portal(
        "opendata.durham.ca",
        "Durham Region Open Data",
        "Données ouvertes de la région de Durham",
        note=(
            "Items point at one layer of a shared 200+-layer MapServer; leave "
            "layer_index unset so the item's own layer id is used."
        ),
    ),
    "waterloo_region": Portal(
        "rowopendata-rmw.opendata.arcgis.com",
        "Region of Waterloo Open Data",
        "Données ouvertes de la région de Waterloo",
    ),
    "waterloo": Portal(
        "data.waterloo.ca",
        "City of Waterloo (Ontario) Open Data",
        "Données ouvertes de la Ville de Waterloo (Ontario)",
        note=(
            "The City of Waterloo, Ontario, not the Region of Waterloo (portal "
            "'waterloo_region'). 435 datasets confirmed live 2026-11-03, but the catalogue also "
            "shows other Waterloo Region publishers' items: 129 are the City's own, 133 "
            "Kitchener's, 120 the Region's and 53 Cambridge's (the item's owner says which). The "
            "City's items carry no licence field; the site's Waterloo Open Data User Licence "
            "(https://data.waterloo.ca/pages/open-data-licence) allows commercial use, "
            "attribution optional. Other publishers' items carry their own licences."
        ),
    ),
    "metro_vancouver": Portal(
        "open-data-portal-metrovancouver.hub.arcgis.com",
        "Metro Vancouver Open Data Portal",
        "Portail de données ouvertes de Metro Vancouver",
    ),
    "york": Portal(
        "insights-york.opendata.arcgis.com",
        "York Region Open Data",
        "Données ouvertes de la région de York",
    ),
    "markham": Portal(
        "data-markham.opendata.arcgis.com",
        "City of Markham Open Data",
        "Données ouvertes de la Ville de Markham",
        note=(
            "307 of the 321 items (checked 2026-10-03) are York Region's layers "
            "(owner YorkMunicipalGovt), shown on Markham's site; 14 are the city's own."
        ),
    ),
    "newmarket": Portal(
        "navigate-newmarket.hub.arcgis.com",
        "Town of Newmarket Open Data (NavigateNewmarket)",
        "Données ouvertes de la ville de Newmarket (NavigateNewmarket)",
    ),
    "aurora": Portal(
        "town-of-aurora-data-hub-aurora.hub.arcgis.com",
        "Town of Aurora (Ontario) Data Hub",
        "Portail de données de la ville d'Aurora (Ontario)",
        note=(
            "opendata-cityofaurora.hub.arcgis.com is Aurora, Illinois -- a "
            "different city; this portal is Aurora, Ontario."
        ),
    ),
    "medicine_hat": Portal(
        "opendata.medicinehat.ca",
        "City of Medicine Hat Open Data",
        "Données ouvertes de la ville de Medicine Hat",
    ),
    "grande_prairie": Portal(
        "opendata-cityofgp.hub.arcgis.com",
        "City of Grande Prairie Open Data",
        "Données ouvertes de la ville de Grande Prairie",
    ),
    "grande_prairie_county": Portal(
        "county-of-grande-prairie-open-data-cogp.hub.arcgis.com",
        "County of Grande Prairie Open Data",
        "Données ouvertes du comté de Grande Prairie",
        note=(
            "A separate government from the City of Grande Prairie. At least one "
            "item (Fire Permit Zones) points at a broken /arcgisadmin/ service "
            "path that answers HTTP 500 -- a portal-side metadata issue."
        ),
    ),
    "st_albert": Portal(
        "data.stalbert.ca",
        "City of St. Albert Open Data Portal",
        "Portail de données ouvertes de la ville de St. Albert",
    ),
    "lethbridge": Portal(
        "opendata.lethbridge.ca",
        "City of Lethbridge Open Data Catalogue",
        "Catalogue de données ouvertes de la ville de Lethbridge",
    ),
    "airdrie": Portal(
        "data-airdrie.opendata.arcgis.com",
        "City of Airdrie Open Data",
        "Données ouvertes de la ville d'Airdrie",
    ),
    "strathcona_county": Portal(
        "opendata-strathconacounty.hub.arcgis.com",
        "Strathcona County Open Data",
        "Données ouvertes du comté de Strathcona",
    ),
    "parkland_county": Portal(
        "opendata.parklandcounty.com",
        "Parkland County Open Data",
        "Données ouvertes du comté de Parkland",
    ),
    "sturgeon_county": Portal(
        "data-sturgeoncounty.opendata.arcgis.com",
        "Sturgeon County Atlas",
        "Atlas du comté de Sturgeon",
    ),
    "emrb": Portal(
        "emrgis.emrb.ca",
        "Edmonton Metropolitan Region Board GIS (EMRGIS)",
        "SIG de la Commission de la région métropolitaine d'Edmonton (EMRGIS)",
        note=(
            "Regional growth-plan layers for the 13 member municipalities. Also "
            "served at gis-capitalregion.opendata.arcgis.com (same 85 datasets)."
        ),
    ),
    "alberta_geological_survey": Portal(
        "geology-ags-aer.opendata.arcgis.com",
        "Alberta Geological Survey Open Data",
        "Données ouvertes de la Commission géologique de l'Alberta",
        note=(
            "Run by the Alberta Energy Regulator, like the aer_* statistical "
            "reports, but a separate platform (ArcGIS Hub, not www.aer.ca)."
        ),
    ),
    "cochrane": Portal(
        "geohub.cochrane.ca",
        "Cochrane GeoHub",
        "GeoHub de Cochrane",
        note=(
            "Town of Cochrane, Alberta. Moved from data-cochranegis.opendata.arcgis.com, "
            "whose API now refuses anonymous access (GWM_0003); the new domain answers "
            "(checked 2026-09-27)."
        ),
    ),
    "okotoks": Portal(
        "maps-okotoks.hub.arcgis.com",
        "Okotoks Open Data",
        "Données ouvertes d'Okotoks",
        note=(
            "Town of Okotoks, Alberta. Replaces okotoksmaps-okotoks.hub.arcgis.com, "
            "whose API refuses anonymous access (GWM_0003). The new site has only the "
            "'all' collection, so searches default to Feature Service (checked 2026-09-27)."
        ),
        collection="all",
        default_item_type="Feature Service",
    ),
    "oakville": Portal(
        "portal-exploreoakville.opendata.arcgis.com",
        "Town of Oakville Open Data Portal",
        "Portail de données ouvertes de la Ville d'Oakville",
        note=(
            "Halton Region, Ontario (the region itself has no open-data portal). The 14 "
            "of 157 items served from the town's own maps.oakville.ca reset every "
            "connection from some networks (checked 2026-10-03); the rest, on "
            "services5.arcgis.com, answer normally."
        ),
        unreliable_hosts=("maps.oakville.ca",),
    ),
    "burlington": Portal(
        "navburl-burlington.opendata.arcgis.com",
        "City of Burlington Open Data (Navigate Burlington)",
        "Données ouvertes de la Ville de Burlington (Navigate Burlington)",
        note="Halton Region, Ontario (the region itself has no open-data portal).",
    ),
    "milton": Portal(
        "discover-milton.hub.arcgis.com",
        "Town of Milton Open Data (Discover the Town of Milton)",
        "Données ouvertes de la Ville de Milton (Discover Milton)",
        note="Halton Region, Ontario (the region itself has no open-data portal).",
    ),
    "red_deer": Portal(
        "reddeer.opendata.arcgis.com",
        "City of Red Deer ArcGIS Hub",
        "Hub ArcGIS de la Ville de Red Deer",
        note=(
            "City of Red Deer AGOL org (8EWx42uKeMSu9Wcl), ~170 items: "
            "orthophotos, trails, parks, plus many Survey123 form layers. The "
            "city's curated catalogue at data.reddeer.ca is a custom ASP.NET "
            "site (no API); data-reddeer.opendata.arcgis.com returns 401. Its download "
            "API answers HTTP 500 'domain record not found' for every item (checked "
            "2026-09-27), so items carry no download links; query rows instead."
        ),
        downloads=False,
    ),
    "brampton": Portal(
        "geohub.brampton.ca",
        "City of Brampton GeoHub",
        "GeoHub de la Ville de Brampton",
        note="Peel Region, Ontario. 352 datasets confirmed live 2026-09-29 (transit GTFS, imagery, layers).",
    ),
    "kingston": Portal(
        "opendatakingston.cityofkingston.ca",
        "Open Data Kingston",
        "Données ouvertes de Kingston",
        note="Ontario. 201 datasets confirmed live 2026-09-29.",
    ),
    "kelowna": Portal(
        "opendata.kelowna.ca",
        "Open Kelowna",
        "Données ouvertes de Kelowna",
        note="British Columbia. 133 datasets confirmed live 2026-09-29.",
    ),
    "barrie": Portal(
        "opendata.barrie.ca",
        "City of Barrie Open Data",
        "Données ouvertes de la Ville de Barrie",
        note="Ontario. 113 datasets confirmed live 2026-09-29.",
    ),
    "burnaby": Portal(
        "data.burnaby.ca",
        "City of Burnaby Open Data",
        "Données ouvertes de la Ville de Burnaby",
        note="British Columbia. 66 datasets confirmed live 2026-09-29.",
    ),
    "fredericton": Portal(
        "data-fredericton.opendata.arcgis.com",
        "City of Fredericton Open Data",
        "Données ouvertes de la Ville de Fredericton",
        note="New Brunswick. 66 datasets confirmed live 2026-09-29.",
    ),
    "greater_sudbury": Portal(
        "opendata.greatersudbury.ca",
        "City of Greater Sudbury Open Data",
        "Données ouvertes du Grand Sudbury",
        note="Ontario. 50 datasets confirmed live 2026-09-29.",
    ),
    "guelph": Portal(
        "explore.guelph.ca",
        "Guelph Open Data",
        "Données ouvertes de Guelph",
        note="Ontario. 41 datasets confirmed live 2026-09-29.",
    ),
    "moncton": Portal(
        "ouvert.moncton.ca",
        "City of Moncton Open Data",
        "Données ouvertes de la Ville de Moncton",
        note="New Brunswick. 54 datasets confirmed live 2026-09-29.",
    ),
    "abbotsford": Portal(
        "opendata-abbotsford.hub.arcgis.com",
        "City of Abbotsford Open Data",
        "Données ouvertes de la Ville d'Abbotsford",
        note="British Columbia. 136 datasets confirmed live 2026-09-29.",
    ),
    "whitby": Portal(
        "geohub-whitby.hub.arcgis.com",
        "Whitby GeoHub",
        "GeoHub de Whitby",
        note="Durham Region, Ontario. 19 datasets confirmed live 2026-09-29.",
    ),
    "oshawa": Portal(
        "city-oshawa.opendata.arcgis.com",
        "City of Oshawa Open Data",
        "Données ouvertes de la Ville d'Oshawa",
        note="Durham Region, Ontario. 314 datasets confirmed live 2026-09-29.",
    ),
    "niagara_falls": Portal(
        "open.niagarafalls.ca",
        "City of Niagara Falls Open Data",
        "Données ouvertes de la Ville de Niagara Falls",
        note="Niagara Region, Ontario. 301 datasets confirmed live 2026-09-29.",
    ),
    "niagara_region": Portal(
        "open.niagararegion.ca",
        "Niagara Region Open Data",
        "Données ouvertes de la région de Niagara",
        note="Ontario. 44 datasets confirmed live 2026-09-29.",
    ),
    "st_catharines": Portal(
        "st-catharines-open-data-2-stcatharines.hub.arcgis.com",
        "St Catharines Open Data",
        "Données ouvertes de St. Catharines",
        note="Niagara Region, Ontario. 12 datasets confirmed live 2026-09-29.",
    ),
    "thunder_bay": Portal(
        "opendata.thunderbay.ca",
        "City of Thunder Bay Open Data",
        "Portail de données ouvertes de Thunder Bay",
        note="Ontario. 67 datasets confirmed live 2026-09-29.",
    ),
    "peterborough": Portal(
        "data-ptbo.opendata.arcgis.com",
        "City of Peterborough Open Data",
        "Données ouvertes SIG de Peterborough",
        note="Ontario. 94 datasets confirmed live 2026-09-29.",
    ),
    "coquitlam": Portal(
        "data.coquitlam.ca",
        "City of Coquitlam Open Data",
        "Portail de données ouvertes de Coquitlam",
        note=(
            "British Columbia. Only the 'all' collection exists since late 2026 (the 'dataset' "
            "collection answers 404). It lists document links to downloads (55 of 59 items, "
            "checked 2026-11-30) and no feature service, so its rows cannot be queried: use "
            "the download links arcgis_hub_get_dataset returns."
        ),
        collection="all",
        links_only=True,
    ),
    "saanich": Portal(
        "opendata-saanich.hub.arcgis.com",
        "Saanich Open Data",
        "Données ouvertes du district de Saanich",
        note="British Columbia. 51 datasets confirmed live 2026-09-29.",
    ),
    "kamloops": Portal(
        "mydata-kamloops.opendata.arcgis.com",
        "City of Kamloops Open Data",
        "Données ouvertes de la Ville de Kamloops",
        note="British Columbia. 156 datasets confirmed live 2026-09-29.",
    ),
    "prince_george": Portal(
        "data-cityofpg.opendata.arcgis.com",
        "City of Prince George Open Data",
        "Données ouvertes de Prince George",
        note="British Columbia. 175 datasets confirmed live 2026-09-29.",
    ),
    "delta": Portal(
        "opendata-deltabc.hub.arcgis.com",
        "City of Delta Open Data",
        "Données ouvertes de la Ville de Delta",
        note="British Columbia. 16 datasets confirmed live 2026-10-02; Open Government Licence.",
    ),
    "yellowknife": Portal(
        "opendata.yellowknife.ca",
        "City of Yellowknife Open Data Portal",
        "Portail de données ouvertes de la Ville de Yellowknife",
        note="Northwest Territories. 6 datasets confirmed live 2026-10-02 (boundary, roads, zoning, civic addresses); the city's Open Data Licence v1 allows commercial reuse with attribution.",
    ),
    "cambridge": Portal(
        "opendata-cityofcambridge.hub.arcgis.com",
        "City of Cambridge (Ontario) GeoHub",
        "GeoHub de la Ville de Cambridge (Ontario)",
        note="Waterloo Region, Ontario. 48 datasets confirmed live 2026-10-02; the city's Open Data Licence v2.1 allows commercial reuse with attribution.",
    ),
    "maple_ridge": Portal(
        "gis-mapleridge.opendata.arcgis.com",
        "City of Maple Ridge Open Data",
        "Données ouvertes de la Ville de Maple Ridge",
        note="British Columbia. 61 datasets confirmed live 2026-10-02 (aerial photography, GIS layers); Open Government Licence. A second site, opengov2-mapleridge.opendata.arcgis.com, lists 88.",
    ),
    "pickering": Portal(
        "data-cityofpickering.hub.arcgis.com",
        "City of Pickering Open Data",
        "Données ouvertes de la Ville de Pickering",
        note="Durham Region, Ontario. 268 datasets confirmed live 2026-10-02. Licences vary by item (checked 2026-10-03): 124 state an Open Data License, 109 state none, and 26 Central Lake Ontario Conservation layers carry the CLOCA Open Data License v1; check each item's license_info.",
    ),
    "sarnia": Portal(
        "city-of-sarnia.hub.arcgis.com",
        "City of Sarnia GeoHub",
        "GeoHub de la Ville de Sarnia",
        note="Ontario. 14 datasets confirmed live 2026-10-02; licence based on the Open Government Licence - Canada 2.0.",
    ),
    "saint_john": Portal(
        "catalogue-saintjohn.opendata.arcgis.com",
        "City of Saint John Open Data Catalogue",
        "Catalogue de données ouvertes de la Ville de Saint John",
        note="New Brunswick (Saint John, not St. John's). 233 datasets confirmed live 2026-10-02; titles are bilingual; Open Government Licence - City of Saint John.",
        bilingual_content=True,
    ),
    "port_moody": Portal(
        "data.portmoody.ca",
        "City of Port Moody Open Data",
        "Données ouvertes de la Ville de Port Moody",
        note="British Columbia. 104 datasets confirmed live 2026-10-02; the city's licence allows commercial reuse with attribution.",
    ),
    "white_rock": Portal(
        "data.whiterockcity.ca",
        "City of White Rock Open Data Portal",
        "Portail de données ouvertes de la Ville de White Rock",
        note="British Columbia. 59 datasets confirmed live 2026-10-02; White Rock Open Government License.",
    ),
    "penticton": Portal(
        "open.penticton.ca",
        "City of Penticton Open Data (Open Penticton)",
        "Données ouvertes de la Ville de Penticton",
        note="British Columbia. 136 datasets confirmed live 2026-10-02; City of Penticton Open Government Licence.",
    ),
    "new_westminster": Portal(
        "opendata.newwestcity.ca",
        "City of New Westminster Open Data Portal",
        "Portail de données ouvertes de la Ville de New Westminster",
        note=(
            "British Columbia. The same Hub site as data-60320-newwestcity.opendata.arcgis.com, "
            "its older address. Only the "
            "'all' collection exists (169 items, checked 2026-11-03), so searches default to "
            "Feature Service (98 layers); pass item_type='Microsoft Excel' for its 40 "
            "spreadsheets. Open Government Licence - City of New Westminster v1.0 "
            "(https://opendata.newwestcity.ca/pages/terms-of-use), based on OGL-BC 2.0: "
            "commercial use allowed with attribution."
        ),
        collection="all",
        default_item_type="Feature Service",
    ),
    "nanaimo": Portal(
        "gisdata.nanaimo.ca",
        "City of Nanaimo GIS Open Data Portal",
        "Portail de données ouvertes SIG de la Ville de Nanaimo",
        note=(
            "British Columbia. data.nanaimo.ca and nanaimo.ca's GIS Downloads page lead here. "
            "Only the 'all' collection exists (97 items, checked 2026-11-07), so searches "
            "default to Feature Service (86 layers, owner open.data_cityofnanaimo). Open "
            "Government Licence - Nanaimo (https://www.nanaimo.ca/your-government/maps-data/"
            "open-data-catalogue/open-data-catalogue-licence), based on OGL-BC 2.0: commercial "
            "use allowed with attribution."
        ),
        collection="all",
        default_item_type="Feature Service",
    ),
    "prince_edward_county": Portal(
        "open-data-pec.hub.arcgis.com",
        "Prince Edward County (Ontario) Open Data",
        "Données ouvertes du comté de Prince Edward (Ontario)",
        note=(
            "The County of Prince Edward, a municipality in Ontario, not the province of Prince "
            "Edward Island (portal 'pe'). Only the 'all' collection exists (8 items, checked "
            "2026-11-29), so searches default to Feature Service (5 layers, owner "
            "gispublisher_PEC: voting ward boundaries, urban boundary, zoning, zoning "
            "watercourses, parcel boundaries). Open Government Licence - The Corporation of the "
            "County of Prince Edward, Version 1.0 "
            "(https://open-data-pec.hub.arcgis.com/pages/open-data-license), based on the Open "
            "Government Licence - Canada 2.0: commercial use allowed with attribution."
        ),
        collection="all",
        default_item_type="Feature Service",
    ),
    "orangeville": Portal(
        "open-orangeville.hub.arcgis.com",
        "Town of Orangeville Open Data",
        "Données ouvertes de la Ville d'Orangeville",
        note="Ontario. 18 datasets confirmed live 2026-10-02; Open Government Licence - Orangeville.",
    ),
    "canmore": Portal(
        "opendata-canmore.opendata.arcgis.com",
        "Town of Canmore Open Data Portal",
        "Portail de données ouvertes de la Ville de Canmore",
        note="Alberta. 19 datasets confirmed live 2026-10-02; Town of Canmore Open Data Licence.",
    ),
    "ntgs": Portal(
        "ntgs-open-data-ntgs.hub.arcgis.com",
        "Northwest Territories Geological Survey Open Data",
        "Données ouvertes de la Commission géologique des Territoires du Nord-Ouest",
        note=(
            "Northwest Territories Geological Survey (GNWT): geoscience open reports and "
            "files (bedrock geology, airborne geophysics, mineral showings). 49 datasets "
            "confirmed live 2026-10-03. Terms differ by item: most carry the NTGS terms (GNWT "
            "copyright; no commercial use or reproduction without the NTGS's prior written "
            "consent; non-commercial reuse must acknowledge the GNWT copyright), some the Open "
            "Government Licence - Canada, and one (GSC Map D1860A) a CD-ROM licence for the "
            "licensee's sole use. Check each item's licence before reuse."
        ),
    ),
    "ntgs_datahub": Portal(
        "datahub-ntgs.opendata.arcgis.com",
        "Northwest Territories Geological Survey Data Hub",
        "Carrefour de données de la Commission géologique des Territoires du Nord-Ouest",
        note=(
            "Northwest Territories Geological Survey (GNWT) data hub: 20 feature services "
            "confirmed live 2026-10-03 (geological compilations, kimberlite indicator data, "
            "map indexes). Most items carry the NTGS terms (GNWT copyright; no commercial use "
            "without the NTGS's prior written consent; non-commercial reuse must acknowledge "
            "the GNWT copyright); four carry the Open Government Licence - Canada. Check each "
            "item's licence before reuse."
        ),
    ),
    "bc_energy_regulator": Portal(
        "data-bc-er.opendata.arcgis.com",
        "BC Energy Regulator Open Data",
        "Données ouvertes de la BC Energy Regulator",
        note="British Columbia, provincial energy regulator. 42 datasets confirmed live 2026-10-02 (wells, orphan sites, incidents, facilities); BCER Open Data Licence, based on OGL-BC 2.0, commercial use allowed. The IRIS bulk files (iris.bcogc.ca) are not under this licence: they are read by the bcer_ tools, whose results state BCER's unresolved terms.",
    ),
    "toronto_police": Portal(
        "data.tps.ca",
        "Toronto Police Service Public Safety Data Portal",
        "Portail de données sur la sécurité publique du Service de police de Toronto",
        note="Ontario. 71 datasets confirmed live 2026-09-30 (reported crimes, shootings, victims, personnel, budget). The site moved from data.torontopolice.on.ca, which now redirects here (checked 2026-10-03). The older torontops.hub.arcgis.com lists 111 items, mostly map layers.",
    ),
    "ottawa_police": Portal(
        "data.ottawapolice.ca",
        "Ottawa Police Service Community Safety Data Portal",
        "Portail de données sur la sécurité communautaire du Service de police d'Ottawa",
        note="Ontario. Only the 'all' collection exists (98 items, mostly PDFs and pages), so searches default to Feature Service (13 layers: hate crime, shootings, bike theft, overdose calls). Checked 2026-09-30.",
        collection="all",
        default_item_type="Feature Service",
    ),
    "conservation_halton": Portal(
        "conservationhalton-camaps.opendata.arcgis.com",
        "Conservation Halton Open Data",
        "Données ouvertes de Conservation Halton",
        note="Conservation authority, Ontario. 36 datasets confirmed live 2026-09-30.",
    ),
    "credit_valley": Portal(
        "cvc-camaps.opendata.arcgis.com",
        "Credit Valley Conservation Open Data Hub",
        "Carrefour de données ouvertes de Credit Valley Conservation",
        note="Conservation authority, Ontario. Only 2 datasets confirmed live 2026-09-30.",
    ),
    "npca": Portal(
        "gis-npca-camaps.opendata.arcgis.com",
        "Niagara Peninsula Conservation Authority Open Data",
        "Données ouvertes de l'Office de protection de la nature de la péninsule de Niagara",
        note="Conservation authority, Ontario. 31 datasets confirmed live 2026-09-30.",
    ),
    "hamilton_conservation": Portal(
        "hca-open-data-camaps.hub.arcgis.com",
        "Hamilton Conservation Authority Open Data",
        "Données ouvertes de l'Office de protection de la nature de Hamilton",
        note="Ontario. 31 datasets confirmed live 2026-09-30.",
    ),
    "cloca": Portal(
        "cloca-camaps.opendata.arcgis.com",
        "Central Lake Ontario Conservation Authority Open Data",
        "Données ouvertes de l'Office de protection de la nature du centre du lac Ontario",
        note="Ontario. 27 datasets confirmed live 2026-09-30.",
    ),
    "quinte_conservation": Portal(
        "data.quinteconservation.ca",
        "Quinte Conservation Authority Open Data",
        "Données ouvertes de l'Office de protection de la nature de Quinte",
        note="Ontario. 14 datasets confirmed live 2026-09-30.",
    ),
    "ontario_geohub": Portal(
        "ontariogeohub-lio.opendata.arcgis.com",
        "Ontario GeoHub (Land Information Ontario)",
        "Géoportail de l'Ontario (Information sur les terres de l'Ontario)",
        note="Provincial geospatial data, Ontario. 242 datasets confirmed live 2026-09-30; titles are bilingual.",
        bilingual_content=True,
    ),
    "parks_canada": Portal(
        "data-apca.opendata.arcgis.com",
        "Parks Canada Open Data",
        "Données ouvertes de Parcs Canada",
        note="Federal. 25 datasets confirmed live 2026-09-30 (trails, protected places); titles are bilingual.",
        bilingual_content=True,
    ),
}

# French text of each portal's `note`, for lang="fr". A unit test checks that
# every portal with a note has one here.
NOTES_FR: dict[str, str] = {
    "sk": (
        "Données géospatiales provinciales. 129 jeux de données confirmés le 2026-11-03 "
        "(routes, inventaire forestier, couverture terrestre, terres fauniques). Les licences "
        "varient selon l'élément : 110 relèvent de la Government of Saskatchewan Standard "
        "Unrestricted Use Data Licence v2.0 "
        "(https://gisappl.saskatchewan.ca/Html5Ext/Resources/"
        "GOS_Standard_Unrestricted_Use_Data_Licence_v2.0.pdf ; usage commercial permis, "
        "mention de la source obligatoire), 12 de GeoBase ou de la Licence du gouvernement "
        "ouvert – Canada, et 4 n'en indiquent aucune : saskatchewan.ca/copyright n'y permet "
        "alors que la reproduction non commerciale. Vérifiez le license_info de chaque élément."
    ),
    "nl_geohub": (
        "Données géospatiales provinciales. 25 jeux de données confirmés le 2026-12-23 (feux de "
        "forêt depuis 2006, récolte forestière, chemins d'accès aux ressources, sites "
        "aquacoles, localités). Les licences varient selon l'élément : 21 portent l'Open "
        f"Government Licence – Newfoundland and Labrador ({_NL_LICENCE}), "
        "un celle du gouvernement du Canada, et les deux couches d'écorégions n'en indiquent "
        "aucune : ne les considérez pas comme ouvertes. Provincial Protected Areas a ses propres "
        "conditions, qui interdisent d'en remettre une copie à un tiers : ses lignes ne sont pas "
        "servies ici. Dans « FAL - Wildfire », il manque le signe moins à la colonne LONGITUDE "
        "de 84 feux sur 2 719 (2023 à 2026), dont deux où LATITUDE et LONGITUDE sont aussi "
        "inversées ; elle est renvoyée telle que publiée : utilisez "
        "return_geometry=true, dont les points sont justes (en mètres, Web Mercator). Vérifiez "
        "le license_info de chaque élément."
    ),
    "nl_water": (
        "Données provinciales sur l'eau. 30 jeux de données confirmés le 2026-12-23 (zones "
        "inondables, aires d'alimentation en eau publique, droits d'eau, permis, barrages, "
        "stations hydrométriques, émissaires d'égout). 29 portent l'Open Government Licence – "
        f"Newfoundland and Labrador ({_NL_LICENCE}) ; « Climate Change Annual "
        "Projections _ Climate Stations » n'en indique aucune : ne le considérez pas comme "
        "ouvert. Vérifiez le license_info de chaque élément."
    ),
    "waterloo": (
        "La Ville de Waterloo (Ontario), pas la région de Waterloo (portail "
        "« waterloo_region »). 435 jeux de données confirmés le 2026-11-03, mais le catalogue "
        "affiche aussi ceux d'autres éditeurs de la région : 129 sont à la Ville, 133 à "
        "Kitchener, 120 à la Région et 53 à Cambridge (le propriétaire de l'élément l'indique). "
        "Les éléments de la Ville n'ont pas de champ de licence ; la Waterloo Open Data User "
        "Licence du site (https://data.waterloo.ca/pages/open-data-licence) permet l'usage "
        "commercial, la mention de la source étant facultative. Les éléments des autres "
        "éditeurs portent leur propre licence."
    ),
    "new_westminster": (
        "Colombie-Britannique. Le même site Hub que data-60320-newwestcity.opendata.arcgis.com, "
        "son ancienne adresse. Seule la collection « all » existe (169 éléments, vérifié le "
        "2026-11-03) : les recherches se limitent donc par défaut aux Feature Service (98 "
        "couches) ; passez item_type='Microsoft Excel' pour ses 40 classeurs. Licence du "
        "gouvernement ouvert – Ville de New Westminster v1.0 "
        "(https://opendata.newwestcity.ca/pages/terms-of-use), fondée sur la licence de la "
        "Colombie-Britannique 2.0 : usage commercial permis avec mention de la source."
    ),
    "nanaimo": (
        "Colombie-Britannique. data.nanaimo.ca et la page GIS Downloads de nanaimo.ca mènent "
        "ici. Seule la collection « all » existe (97 éléments, vérifié le 2026-11-07) : les "
        "recherches se limitent donc par défaut aux Feature Service (86 couches, propriétaire "
        "open.data_cityofnanaimo). Licence du gouvernement ouvert – Nanaimo "
        "(https://www.nanaimo.ca/your-government/maps-data/open-data-catalogue/"
        "open-data-catalogue-licence), fondée sur la licence de la Colombie-Britannique 2.0 : "
        "usage commercial permis avec mention de la source."
    ),
    "prince_edward_county": (
        "Le comté de Prince Edward, une municipalité de l'Ontario, et non la province de "
        "l'Île-du-Prince-Édouard (portail « pe »). Seule la collection « all » existe (8 "
        "éléments, vérifié le 2026-11-29) : les recherches se limitent donc par défaut aux "
        "Feature Service (5 couches, propriétaire gispublisher_PEC : limites des quartiers "
        "électoraux, limite urbaine, zonage, cours d'eau du zonage, limites des parcelles). "
        "Open Government Licence – The Corporation of the County of Prince Edward, version 1.0 "
        "(https://open-data-pec.hub.arcgis.com/pages/open-data-license), fondée sur la Licence "
        "du gouvernement ouvert – Canada 2.0 : usage commercial permis avec mention de la "
        "source."
    ),
    "durham": (
        "Les éléments pointent vers une couche d'un MapServer commun de plus de 200 couches ; "
        "laissez layer_index vide pour que l'id de couche propre à l'élément soit utilisé."
    ),
    "markham": (
        "307 des 321 éléments (vérifié le 2026-10-03) sont des couches de la région de York "
        "(propriétaire YorkMunicipalGovt) affichées sur le site de Markham ; 14 sont celles "
        "de la Ville."
    ),
    "aurora": (
        "opendata-cityofaurora.hub.arcgis.com est Aurora, en Illinois, une autre ville ; ce "
        "portail est celui d'Aurora, en Ontario."
    ),
    "grande_prairie_county": (
        "Une administration distincte de la Ville de Grande Prairie. Au moins un élément (Fire "
        "Permit Zones) pointe vers un chemin de service /arcgisadmin/ défectueux qui répond "
        "HTTP 500, un problème de métadonnées du portail."
    ),
    "emrb": (
        "Couches du plan de croissance régional des 13 municipalités membres. Aussi servies à "
        "gis-capitalregion.opendata.arcgis.com (les mêmes 85 jeux de données)."
    ),
    "alberta_geological_survey": (
        "Géré par l'Alberta Energy Regulator, comme les rapports statistiques aer_*, mais sur "
        "une plateforme distincte (ArcGIS Hub, pas www.aer.ca)."
    ),
    "cochrane": (
        "Ville de Cochrane, Alberta. A quitté data-cochranegis.opendata.arcgis.com, dont l'API "
        "refuse maintenant l'accès anonyme (GWM_0003) ; le nouveau domaine répond (vérifié le "
        "2026-09-27)."
    ),
    "okotoks": (
        "Ville d'Okotoks, Alberta. Remplace okotoksmaps-okotoks.hub.arcgis.com, dont l'API "
        "refuse l'accès anonyme (GWM_0003). Le nouveau site n'a que la collection « all », "
        "donc les recherches se limitent par défaut aux Feature Service (vérifié le "
        "2026-09-27)."
    ),
    "oakville": (
        "Région de Halton, Ontario (la région n'a pas son propre portail de données ouvertes). "
        "Les 14 éléments sur 157 servis depuis maps.oakville.ca, le serveur de la Ville, "
        "coupent toute connexion depuis certains réseaux (vérifié le 2026-10-03) ; les autres, "
        "sur services5.arcgis.com, répondent normalement."
    ),
    "burlington": (
        "Région de Halton, Ontario (la région n'a pas son propre portail de données ouvertes)."
    ),
    "milton": (
        "Région de Halton, Ontario (la région n'a pas son propre portail de données ouvertes)."
    ),
    "red_deer": (
        "Organisation AGOL de la Ville de Red Deer (8EWx42uKeMSu9Wcl), environ 170 éléments : "
        "orthophotos, sentiers, parcs et de nombreuses couches de formulaires Survey123. Le "
        "catalogue choisi par la Ville, data.reddeer.ca, est un site ASP.NET sur mesure (sans "
        "API) ; data-reddeer.opendata.arcgis.com répond 401. Son API de téléchargement répond "
        "HTTP 500 « domain record not found » pour chaque élément (vérifié le 2026-09-27) : "
        "les éléments n'ont donc pas de liens de téléchargement ; interrogez plutôt les lignes."
    ),
    "brampton": (
        "Région de Peel, Ontario. 352 jeux de données confirmés le 2026-09-29 (GTFS du "
        "transport en commun, imagerie, couches)."
    ),
    "kingston": "Ontario. 201 jeux de données confirmés le 2026-09-29.",
    "kelowna": "Colombie-Britannique. 133 jeux de données confirmés le 2026-09-29.",
    "barrie": "Ontario. 113 jeux de données confirmés le 2026-09-29.",
    "burnaby": "Colombie-Britannique. 66 jeux de données confirmés le 2026-09-29.",
    "fredericton": "Nouveau-Brunswick. 66 jeux de données confirmés le 2026-09-29.",
    "greater_sudbury": "Ontario. 50 jeux de données confirmés le 2026-09-29.",
    "guelph": "Ontario. 41 jeux de données confirmés le 2026-09-29.",
    "moncton": "Nouveau-Brunswick. 54 jeux de données confirmés le 2026-09-29.",
    "abbotsford": "Colombie-Britannique. 136 jeux de données confirmés le 2026-09-29.",
    "whitby": "Région de Durham, Ontario. 19 jeux de données confirmés le 2026-09-29.",
    "oshawa": "Région de Durham, Ontario. 314 jeux de données confirmés le 2026-09-29.",
    "niagara_falls": "Région de Niagara, Ontario. 301 jeux de données confirmés le 2026-09-29.",
    "niagara_region": "Ontario. 44 jeux de données confirmés le 2026-09-29.",
    "st_catharines": "Région de Niagara, Ontario. 12 jeux de données confirmés le 2026-09-29.",
    "thunder_bay": "Ontario. 67 jeux de données confirmés le 2026-09-29.",
    "peterborough": "Ontario. 94 jeux de données confirmés le 2026-09-29.",
    "coquitlam": (
        "Colombie-Britannique. Seule la collection « all » existe depuis la fin de 2026 (la "
        "collection « dataset » répond 404). Elle liste des liens vers des téléchargements (55 "
        "éléments sur 59, vérifié le 2026-11-30) et aucun service d'entités : ses lignes ne "
        "peuvent pas être interrogées ; utilisez les liens de téléchargement que renvoie "
        "arcgis_hub_get_dataset."
    ),
    "saanich": "Colombie-Britannique. 51 jeux de données confirmés le 2026-09-29.",
    "kamloops": "Colombie-Britannique. 156 jeux de données confirmés le 2026-09-29.",
    "prince_george": "Colombie-Britannique. 175 jeux de données confirmés le 2026-09-29.",
    "delta": (
        "Colombie-Britannique. 16 jeux de données confirmés le 2026-10-02 ; Open Government "
        "Licence de la Ville."
    ),
    "yellowknife": (
        "Territoires du Nord-Ouest. 6 jeux de données confirmés le 2026-10-02 (limites, rues, "
        "zonage, adresses municipales) ; la licence de données ouvertes v1 de la Ville permet "
        "la réutilisation commerciale avec mention de la source."
    ),
    "cambridge": (
        "Région de Waterloo, Ontario. 48 jeux de données confirmés le 2026-10-02 ; la licence de "
        "données ouvertes v2.1 de la Ville permet la réutilisation commerciale avec mention de "
        "la source."
    ),
    "maple_ridge": (
        "Colombie-Britannique. 61 jeux de données confirmés le 2026-10-02 (photographies "
        "aériennes, couches SIG) ; Open Government Licence de la Ville. Un second site, "
        "opengov2-mapleridge.opendata.arcgis.com, en compte 88."
    ),
    "pickering": (
        "Région de Durham, Ontario. 268 jeux de données confirmés le 2026-10-02. Les licences "
        "varient selon l'élément (vérifié le 2026-10-03) : 124 indiquent une Open Data "
        "License, 109 n'en indiquent aucune et 26 couches de Central Lake Ontario Conservation "
        "relèvent de la CLOCA Open Data License v1 ; vérifiez le license_info de chaque élément."
    ),
    "sarnia": (
        "Ontario. 14 jeux de données confirmés le 2026-10-02 ; licence fondée sur la Licence du "
        "gouvernement ouvert – Canada 2.0."
    ),
    "saint_john": (
        "Nouveau-Brunswick (Saint John, et non St. John's). 233 jeux de données confirmés le "
        "2026-10-02; titres bilingues; Open Government Licence – City of Saint John."
    ),
    "port_moody": (
        "Colombie-Britannique. 104 jeux de données confirmés le 2026-10-02 ; la licence de la "
        "Ville permet la réutilisation commerciale avec mention de la source."
    ),
    "white_rock": (
        "Colombie-Britannique. 59 jeux de données confirmés le 2026-10-02 ; White Rock Open "
        "Government License."
    ),
    "penticton": (
        "Colombie-Britannique. 136 jeux de données confirmés le 2026-10-02; City of Penticton "
        "Open Government Licence."
    ),
    "orangeville": (
        "Ontario. 18 jeux de données confirmés le 2026-10-02 ; Open Government Licence – "
        "Orangeville."
    ),
    "canmore": (
        "Alberta. 19 jeux de données confirmés le 2026-10-02; Town of Canmore Open Data Licence."
    ),
    "ntgs": (
        "Commission géologique des Territoires du Nord-Ouest (GTNO) : rapports et fichiers "
        "géoscientifiques ouverts (géologie du substratum, géophysique aéroportée, indices "
        "minéralisés). 49 jeux de données confirmés le 2026-10-03. Les conditions varient "
        "selon l'élément : la plupart relèvent des conditions de la NTGS (droit d'auteur du "
        "GTNO ; aucun usage commercial ni reproduction sans le consentement écrit préalable de "
        "la NTGS ; toute réutilisation non commerciale doit mentionner le droit d'auteur du "
        "GTNO), certains de la Licence du gouvernement ouvert – Canada, et un (carte GSC "
        "D1860A) d'une licence de CD-ROM réservée au seul usage du titulaire. Vérifiez la "
        "licence de chaque élément avant de le réutiliser."
    ),
    "ntgs_datahub": (
        "Carrefour de données de la Commission géologique des Territoires du Nord-Ouest "
        "(GTNO) : 20 services d'entités confirmés le 2026-10-03 (compilations géologiques, "
        "données sur les minéraux indicateurs de kimberlite, index cartographiques). La "
        "plupart des éléments relèvent des conditions de la NTGS (droit d'auteur du GTNO ; "
        "aucun usage commercial sans le consentement écrit préalable de la NTGS ; toute "
        "réutilisation non commerciale doit mentionner le droit d'auteur du GTNO) ; quatre "
        "relèvent de la Licence du gouvernement ouvert – Canada. Vérifiez la licence de chaque "
        "élément avant de le réutiliser."
    ),
    "bc_energy_regulator": (
        "Colombie-Britannique, organisme provincial de réglementation de l'énergie. 42 jeux de "
        "données confirmés le 2026-10-02 (puits, sites orphelins, incidents, installations) ; "
        "BCER Open Data Licence, fondée sur la Licence du gouvernement ouvert – "
        "Colombie-Britannique 2.0, usage commercial permis. Les fichiers en bloc IRIS "
        "(iris.bcogc.ca) ne relèvent pas de cette licence : les outils bcer_ les lisent et "
        "leurs résultats indiquent les conditions non réglées de la BCER."
    ),
    "toronto_police": (
        "Ontario. 71 jeux de données confirmés le 2026-09-30 (crimes signalés, fusillades, "
        "victimes, personnel, budget). Le site a quitté data.torontopolice.on.ca, qui redirige "
        "maintenant ici (vérifié le 2026-10-03). L'ancien torontops.hub.arcgis.com compte 111 "
        "éléments, surtout des couches cartographiques."
    ),
    "ottawa_police": (
        "Ontario. Seule la collection « all » existe (98 éléments, surtout des PDF et des "
        "pages), donc les recherches se limitent par défaut aux Feature Service (13 couches : "
        "crimes haineux, fusillades, vols de vélos, appels pour surdose). Vérifié le "
        "2026-09-30."
    ),
    "conservation_halton": (
        "Office de protection de la nature, Ontario. 36 jeux de données confirmés le 2026-09-30."
    ),
    "credit_valley": (
        "Office de protection de la nature, Ontario. Seulement 2 jeux de données confirmés le "
        "2026-09-30."
    ),
    "npca": (
        "Office de protection de la nature, Ontario. 31 jeux de données confirmés le 2026-09-30."
    ),
    "hamilton_conservation": "Ontario. 31 jeux de données confirmés le 2026-09-30.",
    "cloca": "Ontario. 27 jeux de données confirmés le 2026-09-30.",
    "quinte_conservation": "Ontario. 14 jeux de données confirmés le 2026-09-30.",
    "ontario_geohub": (
        "Données géospatiales provinciales, Ontario. 242 jeux de données confirmés le "
        "2026-09-30; titres bilingues."
    ),
    "parks_canada": (
        "Fédéral. 25 jeux de données confirmés le 2026-09-30 (sentiers, lieux protégés) ; "
        "titres bilingues."
    ),
}

RATE_LIMIT_PER_SECOND = 2.0
RATE_LIMIT_CAPACITY = 5.0

CACHE_TTL_SEARCH_SECONDS = 10 * 60
CACHE_TTL_ITEM_SECONDS = 60 * 60
CACHE_TTL_ROWS_SECONDS = 5 * 60

SEARCH_LIMIT_DEFAULT = 10
SEARCH_LIMIT_MAX = 100
ROWS_LIMIT_DEFAULT = 10
ROWS_LIMIT_MAX = 1000
DESCRIPTION_EXCERPT_LENGTH = 300


def rate_limit_source(portal: str) -> str:
    return f"arcgis-{portal.replace('_', '-')}"


def landing_page_url(portal: str) -> str:
    return f"https://{PORTALS[portal].domain}/datasets/"
