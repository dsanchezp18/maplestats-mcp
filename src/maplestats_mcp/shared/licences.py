"""Licence and attribution text for `provenance.licence`, one constant per publisher's terms.

`make_provenance` fills `provenance.licence` from `licence_for(source, url)`
when a module does not pass one, so a reader always finds the terms in the
same field rather than in `limits`, `freshness` or `coverage`. A module
whose terms vary by record (a catalogue's datasets, a transit feed, a BC
Stats file built from Statistics Canada tables) passes the record's own
licence explicitly instead.

Each text names the licence or terms, links them, and gives the
attribution the publisher asks for. Wording and URLs were read from each
publisher's terms page on 2026-10-03. Where a publisher states no terms
for the data, the text says so (`terms_not_stated`) rather than assuming
an open licence.
"""

from __future__ import annotations

from maplestats_mcp.shared.i18n import t
from maplestats_mcp.shared.models import CommercialUse

# The Statistics Canada Open Licence text lives in shared/i18n (English and
# French); envelope.make_provenance picks the call's language.
STATCAN_LICENCE = t("provenance.statcan_licence", "en")

OGL_CANADA = (
    "Open Government Licence - Canada 2.0 (https://open.canada.ca/en/open-government-licence-canada). "
    "Attribution: 'Contains information licensed under the Open Government Licence - Canada.'"
)

OGL_ALBERTA = (
    "Open Government Licence - Alberta (https://open.alberta.ca/licence). "
    "Attribution: 'Contains information licensed under the Open Government Licence - Alberta.'"
)

OGL_BC = (
    "Open Government Licence - British Columbia 2.0 "
    "(https://www2.gov.bc.ca/gov/content/data/policy-standards/open-data/open-government-licence-bc). "
    "Attribution: 'Contains information licensed under the Open Government Licence - British "
    "Columbia.'"
)

OGL_YUKON = (
    "Open Government Licence - Yukon (https://open.yukon.ca/open-government-licence-yukon). "
    "Attribution: 'Contains information licensed under the Open Government Licence - Yukon.'"
)

OGL_NL = (
    "Open Government Licence - Newfoundland and Labrador 1.0 "
    "(https://opendata.gov.nl.ca/public/opendata/page/?page-id=licence). Attribution: 'Contains "
    "information licensed under the Open Government Licence - Newfoundland and Labrador.'"
)

BOC_TERMS = (
    "Bank of Canada Terms of Use (https://www.bankofcanada.ca/terms/): attribute the Bank of "
    "Canada as the source and indicate if changes were made, without implying the Bank endorses "
    "the use; content passed on through paid services must be identified as obtained from the "
    "Bank's website."
)

ECCC_LICENCE = (
    "Environment and Climate Change Canada Data Servers End-use Licence "
    "(https://eccc-msc.github.io/open-data/licence/readme_en/). "
    "Attribution: 'Data Source: Environment and Climate Change Canada.'"
)

# Federal web pages that are not published on open.canada.ca fall under the
# Canada.ca terms, which are narrower than the Open Government Licence.
CANADA_CA_TERMS = (
    "Government of Canada website terms (https://www.canada.ca/en/transparency/terms.html): "
    "non-commercial reproduction is allowed without permission, with the title, author and "
    "source URL cited; commercial redistribution needs written permission."
)

# NRCan's own terms (natural-resources.canada.ca/corporate/terms-conditions, read 2026-11-24).
# The retail fuel prices come from third-party data, as NRCan says on its fuel prices page.
# Approved for a hosted reader by the owner on 2026-11-24 (issue #249).
NRCAN_TERMS = (
    "Natural Resources Canada terms and conditions "
    "(https://natural-resources.canada.ca/corporate/terms-conditions): reproduction for "
    "personal or public non-commercial purposes is allowed without permission, unaltered, "
    "citing the title and NRCan as the author; commercial redistribution needs NRCan's prior "
    "written permission. NRCan states that its fuel prices rely on third-party data."
)

CIHI_TERMS = (
    "CIHI Terms of Use (https://www.cihi.ca/en/terms-of-use): free use for education, "
    "non-commercial research, internal reference and private study, crediting CIHI as the "
    "source; commercial use needs CIHI's written authorization."
)

# The Housing Market Information Portal's own terms name this agreement as what governs its
# data ("your use of the information available on the Housing Market Information Portal will be
# governed by ... the CMHC Licence Agreement for the Use of Data"; both pages read 2026-12-26).
# The Excel tables' pages (cmhc-dt) name only the website terms, so they keep CMHC_TERMS.
CMHC_DATA_LICENCE = (
    "CMHC Licence Agreement for the Use of Data "
    "(https://www.cmhc-schl.gc.ca/about-us/terms-conditions/hmip-terms-conditions): revocable, "
    "royalty-free licence to use, reproduce, publish, distribute or sell the data, accurately "
    "and without suggesting that CMHC endorses you; those who receive the data must accept the "
    "same terms. On a reproduction: 'Source: Canada Mortgage and Housing Corporation (CMHC), "
    "name of product or information, reference date. This information is reproduced and "
    'distributed on an "as is" basis with the permission of CMHC.\' On a product that adapts '
    "it: 'Adapted from Canada Mortgage and Housing Corporation, name of product or information, "
    "reference date. This does not constitute an endorsement by Canada Mortgage and Housing "
    "Corporation of this product.'"
)

CMHC_TERMS = (
    "CMHC Terms and Conditions (https://www.cmhc-schl.gc.ca/about-us/terms-conditions): content "
    "may be copied, downloaded and printed for personal use; redistribution or republication "
    "needs CMHC's written consent. Credit Canada Mortgage and Housing Corporation (CMHC)."
)

HOUSE_OF_COMMONS_TERMS = (
    "House of Commons Speaker's permission (https://www.ourcommons.ca/en/important-notices): "
    "reproduction of proceedings is permitted if accurate and not presented as official; it "
    "does not extend to commercial use or financial gain."
)

SENATE_TERMS = (
    "Senate of Canada intellectual property terms (https://sencanada.ca/en/intellectual-property/): "
    "reproduction of proceedings is permitted if accurate and not for financial gain; identify "
    "the Senate as author with the title and source URL."
)

ELECTIONS_CANADA_TERMS = (
    "Elections Canada terms (https://www.elections.ca/content.aspx?section=pri&document=index&lang=e): "
    "non-commercial reproduction is allowed, citing the title, author and source URL; "
    "commercial redistribution needs written permission."
)

PBO_TERMS = (
    "Parliamentary Budget Officer terms (https://www.pbo-dpb.ca): PBO materials may be used and "
    "reproduced for personal and non-commercial use without permission, unaltered and with "
    "attribution to the PBO."
)

IESO_TERMS = (
    "IESO Terms of Use (https://www.ieso.ca/en/Terms-of-Use): limited licence to use and "
    "reproduce provided every reproduction carries the notice 'Copyright 2004-2022 Independent "
    "Electricity System Operator, all rights reserved. This information is subject to the Terms "
    "of Use set out in the IESO's website (www.ieso.ca).'"
)

# AESO Terms and Conditions (www.aeso.ca/legal/, read 2026-11-08; the ETS
# report site's legal notice links to the same page). No robots.txt on
# ets.aeso.ca or www.aeso.ca (both 404) and nothing in the terms on automated
# retrieval; the copyright clause limits reuse to non-commercial purposes.
AESO_TERMS = (
    "AESO Terms and Conditions (https://www.aeso.ca/legal/): the material 'may be used and "
    "copied for non-commercial, personal or educational purposes, provided that the material "
    "is not modified and that copyright notices are not deleted'; any other use, commercial "
    "use included, needs the AESO's written permission. Copyright The Independent System "
    "Operator (AESO), all rights reserved."
)

# statistique.quebec.ca links its reuse terms to the Québec government's
# copyright page, which requires prior authorization (no open licence).
ISQ_LICENCE = (
    "Gouvernement du Québec copyright (https://www.quebec.ca/en/copyright): reproduction, "
    "adaptation or publication needs prior authorization from the Québec government. Credit: "
    "'Source: Institut de la statistique du Québec.'"
)

EDMONTON_TERMS = (
    "City of Edmonton Open Data Terms of Use "
    "(https://data.edmonton.ca/stories/s/City-of-Edmonton-Open-Data-Terms-of-Use/msh8-if28/). "
    "Credit: City of Edmonton."
)

# The terms page every data.calgary.ca dataset links to (read 2026-11-19): version 2.1,
# "including for commercial purposes", with this attribution statement.
CALGARY_TERMS = (
    "Open Government Licence - City of Calgary 2.1 "
    "(https://data.calgary.ca/stories/s/Open-Calgary-Terms-of-Use/u45n-7awa). Attribution: "
    "'Contains information licensed under the Open Government Licence - City of Calgary.'"
)

REPRESENT_TERMS = (
    "Open North's Represent API (https://represent.opennorth.ca) states no licence of its own. "
    "Boundary sets carry their publisher's licence (licence_url on each set); representative "
    "records are gathered from official sites and their reuse terms are not stated."
)

TERMS_NOT_STATED = (
    "Terms not stated by the publisher: no licence or terms of use were found for these data. "
    "Do not assume it is openly licensed; check with the publisher before redistributing."
)


# BCER's IRIS bulk files (iris.bcogc.ca/download): no licence statement anywhere. The site-wide
# Terms of Use (https://www.bc-er.ca/terms/, read 2026-11-17) say the material is owned by the
# Government of British Columbia and "may not be reproduced or redistributed without the
# prior written permission" of the Province; the BCER Open Data Licence (based on OGL - BC) is
# stated only for the GIS Open Data Portal. The maintainer approved building the module on
# 2026-11-17 knowing the terms are unresolved, hence "unknown", not "allowed".
BCER_TERMS = (
    "BC Energy Regulator (BCER) states no licence for these bulk files (iris.bcogc.ca). Its "
    "website Terms of Use (https://www.bc-er.ca/terms/) say the material is owned by the "
    "Government of British Columbia and 'may not be reproduced or redistributed without the "
    "prior written permission' of the Province; the BCER Open Data Licence (based on "
    "OGL - BC) is stated only for its GIS Open Data Portal, not for these files. The reuse "
    "terms are therefore unresolved: use the data for personal or internal analysis and "
    "check with BCER before redistributing or republishing it. Courtesy credit (BCER names "
    "none): 'Source: BC Energy Regulator.'"
)

# Ontario's Public Sector Salary Disclosure lists. data.ontario.ca gives "Public Sector
# Salary Disclosure Act" as the licence of every yearly dataset (1996-2020), not the Open
# Government Licence - Ontario, and the 2021-onward lists on ontario.ca fall under its
# Terms of Use: King's Printer copyright, reproduction by the copyright-information page.
# The maintainer approved building on these terms on 2026-12-11.
ON_PSSD_TERMS = (
    "Published under Ontario's Public Sector Salary Disclosure Act, 1996 "
    "(https://www.ontario.ca/laws/statute/96p01a); data.ontario.ca names the Act as the "
    "licence, not the Open Government Licence - Ontario. Crown copyright, King's Printer for "
    "Ontario (https://www.ontario.ca/page/copyright-information): the materials may be "
    "reproduced for non-commercial purposes if credit is given, Crown copyright is "
    "acknowledged and no changes are made to the original content; commercial reproduction "
    "requires a licence from the King's Printer. Source: Ontario Treasury Board Secretariat, "
    "Public Sector Salary Disclosure."
)

ON_PSSD_TERMS_FR = (
    "Publié en vertu de la Loi de 1996 sur la divulgation des traitements dans le secteur "
    "public de l'Ontario (https://www.ontario.ca/fr/lois/loi/96p01a) ; data.ontario.ca donne "
    "la Loi comme licence, et non la Licence du gouvernement ouvert – Ontario. Droit d'auteur "
    "de la Couronne, Imprimeur du Roi pour l'Ontario (https://www.ontario.ca/fr/page/droits-dauteur) "
    ": le contenu peut être reproduit à des fins non commerciales en mentionnant la source et "
    "le droit d'auteur de la Couronne, sans modification du contenu original ; la "
    "reproduction commerciale exige une licence de l'Imprimeur du Roi. Source : Secrétariat "
    "du Conseil du Trésor de l'Ontario, divulgation des traitements dans le secteur public."
)

PER_RECORD_LICENCE = (
    "Licences differ by dataset on this platform: each dataset's own licence is in its "
    "licence fields. Check it before reusing."
)


def terms_not_stated(publisher: str, url: str) -> str:
    """`TERMS_NOT_STATED` naming the publisher and the page that was checked."""
    return (
        f"Terms not stated by the publisher ({publisher}): no licence or terms of use were found "
        f"at {url}. Do not assume it is openly licensed; check with the publisher before "
        "redistributing."
    )


def derived_from_statcan(own_licence: str) -> str:
    """Licence text for a file an agency builds from Statistics Canada data.

    Both apply: the agency's own terms for its compilation, and the
    Statistics Canada Open Licence (with its attribution) for the
    underlying data.
    """
    return f"{own_licence} Underlying data from Statistics Canada: {STATCAN_LICENCE}"


NL_STATS_TERMS = derived_from_statcan(
    "Government of Newfoundland and Labrador website terms (https://www.gov.nl.ca/disclaimer/): "
    "the public may use the information on its sites. Credit: Newfoundland and Labrador "
    "Statistics Agency."
)

AB_ECONOMIC_TERMS = (
    f"{OGL_ALBERTA} Indicators the dashboard builds from Statistics Canada tables (the source "
    f"field names the table) also fall under: {STATCAN_LICENCE}"
)


# Source name (exactly as passed to make_provenance) -> licence. A module
# whose source name is not here, and whose URL is not a StatCan one, gets
# no licence text: tests/test_shared_licences.py fails for that case, so a
# new module has to add its entry.
SOURCE_LICENCES: dict[str, str] = {
    # Alberta
    "ab-economic": AB_ECONOMIC_TERMS,
    "ab-opendata": OGL_ALBERTA,
    "open-alberta": OGL_ALBERTA,
    "ab_wildfire": OGL_ALBERTA + " Credit: Alberta Wildfire, Government of Alberta.",
    "gac_aid": OGL_CANADA,
    "gac_sanctions": OGL_CANADA,
    "research_awards": OGL_CANADA,
    "tc-cadors": OGL_CANADA,
    # Each agency's own licence is passed per system by modules/transit_rt.
    "transit_rt": PER_RECORD_LICENCE,
    "petrinex": (
        "Petrinex terms of use (https://www.petrinex.ca/terms): the material is owned "
        "by the Government of Alberta. It may be used, reproduced, stored or "
        "transmitted for non-commercial purposes, with Crown copyright acknowledged; "
        "for commercial use, consent must be arranged first with the Government of "
        "Alberta (the terms page names its contact). Petrinex's disclaimer says the "
        "information is deemed reliable but not guaranteed."
    ),
    # WHO's own data terms (owner decision 2026-11-29), not CC BY-NC-SA 3.0 IGO.
    "who-gho": (
        "WHO terms and conditions of use for WHO data compilations, aggregations, "
        "evaluations and analyses "
        "(https://www.who.int/about/policies/publishing/data-policy/terms-and-conditions): "
        "licensed for public health purposes only; not for commercial use, sale or "
        "transfer to third parties outside that use, or to promote a commercial "
        "enterprise or product; figures may be altered only minimally; WHO's name and "
        "emblem may not be used and WHO's endorsement may not be stated or implied; WHO "
        "may modify or withdraw access to the data at any time, with or without notice. "
        "Attribution: 'WHO, [title of dataset], [year], [date of access]', "
        "acknowledging the countries that provided the underlying data."
    ),
    # GLEIF's LEI Data Terms of Use, read 2026-12-23 (owner decision of the same day).
    "gleif": (
        "LEI data from the Global Legal Entity Identifier Foundation (GLEIF), CC0 1.0, under "
        "its LEI Data Terms of Use (https://www.gleif.org/en/meta/lei-data-terms-of-use/): free "
        "to use, commercially too; no one may claim rights in the data, use GLEIF's logo or "
        "trademarks without permission, or suggest that a product is GLEIF's or is supported "
        "by, authorized by or associated with it (damages of CHF 100,000 per case); the data "
        "come as is, with no warranty that they are accurate or current. MapleStats is "
        "independent of GLEIF; its notes, translations and federal_corporation_id are its own."
    ),
    "aer": (
        "Alberta Energy Regulator copyright terms (https://www.aer.ca/copyright-and-disclaimer): "
        "non-commercial reproduction is allowed without permission, identifying the AER as "
        "the source and not presenting it as official; commercial redistribution needs the "
        "AER's written permission."
    ),
    "bcer": BCER_TERMS,
    "calgary": CALGARY_TERMS,
    "epcor": terms_not_stated("EPCOR", "https://apps.epcor.ca"),
    "eps": terms_not_stated(
        "Edmonton Police Service", "https://communitysafetydataportal.edmontonpolice.ca"
    ),
    "ets": EDMONTON_TERMS,
    "bc_transit": (
        "BC Transit Open Data Terms of Use (https://www.bctransit.com/open-data/terms-of-use/): "
        "a limited, revocable, non-exclusive licence to use, reproduce and redistribute the "
        "data, indicating that BC Transit is the source; BC Transit's domain name and marks "
        "may not be used. Source: BC Transit."
    ),
    "toronto": (
        "Open Government Licence - Toronto (https://open.toronto.ca/open-data-licence/): use, "
        "copy, adapt and publish, commercially too, acknowledging the source. Attribution: "
        "'Contains information licensed under the Open Government Licence - Toronto.' "
        "Source: City of Toronto, open.toronto.ca."
    ),
    "provincial-election-results": (
        "Terms differ by election agency; see the per-province licence notes in limits."
    ),
    "elections-provincial": (
        "Terms differ by election agency; see the per-province licence notes in limits."
    ),
    # British Columbia, Yukon, Newfoundland and Labrador
    "bc_lobbyists": (
        "Open Data Licence for the Office of the Registrar of Lobbyists for British Columbia "
        "(https://www.lobbyistsregistrar.bc.ca/media/1285/open-data-licence-for-the-office-of-"
        "the-registrar-of-lobbyists-for-british-columbia.pdf). Attribution: 'Contains "
        "information licensed under the Open Data Licence for the Office of the Registrar of "
        "Lobbyists for British Columbia.' The licence grants no rights to personal information."
    ),
    "bc-stats": PER_RECORD_LICENCE,
    "bc-stats-files": PER_RECORD_LICENCE,
    "bcgw": OGL_BC
    + " Some BC Geographic Warehouse layers carry other terms; check the layer's record.",
    "drivebc": OGL_BC + " The Open511 API is also under the BC Government API Terms of Use.",
    "yukon-stats": OGL_YUKON,
    "yukon-bureau-of-statistics": OGL_YUKON,
    "nl-opendata": OGL_NL,
    "nl-stats": NL_STATS_TERMS,
    "nl-statistics-agency": NL_STATS_TERMS,
    "bc-environment": f"{OGL_BC} Source: BC Ministry of Environment and Parks.",
    "nwt-bureau-of-statistics": (
        "Open Government Licence - Northwest Territories, as the territory's open data "
        "catalogue lists for these files; the general terms of use linked from statsnwt.ca "
        "ask for permission before commercial use. Check which applies to your use."
    ),
    # Ontario
    "oeb": (
        "Source: Ontario Energy Board open data (https://www.oeb.ca/ontarios-energy-sector/"
        "open-data). Contains information licensed under the Open Government Licence - Ontario."
    ),
    "on-fir": (
        "Source: Ontario Ministry of Municipal Affairs and Housing, Financial Information Return "
        "(https://efis.fma.csc.gov.on.ca/fir/). Open Government Licence - Ontario "
        "(https://www.ontario.ca/page/open-government-licence-ontario). Attribution: 'Contains "
        "information licensed under the Open Government Licence - Ontario.'"
    ),
    "on-finance": (
        "Source: Ontario Ministry of Finance, population projections "
        "(https://data.ontario.ca/dataset/population-projections). Open Government Licence - "
        "Ontario (https://www.ontario.ca/page/open-government-licence-ontario). Attribution: "
        "'Contains information licensed under the Open Government Licence - Ontario.'"
    ),
    "on-finance-pages": (
        "Crown copyright, King's Printer for Ontario "
        "(https://www.ontario.ca/page/copyright-information): the materials may be reproduced "
        "for non-commercial purposes if credit is given, Crown copyright is acknowledged and no "
        "changes are made to the original content; commercial reproduction requires a licence "
        "from the King's Printer. Source: Ontario Ministry of Finance."
    ),
    # Saskatchewan
    "sk-bureau-of-statistics": (
        "Crown copyright, Government of Saskatchewan (https://www.saskatchewan.ca/copyright): "
        "the materials may be reproduced for non-commercial purposes, accurately and not as an "
        "official version; commercial reproduction requires the Government of Saskatchewan's "
        "advance written permission. Source: Saskatchewan Bureau of Statistics. Labour force "
        "and CPI tables repackage Statistics Canada data, which is under the Statistics Canada "
        "Open Licence."
    ),
    # Manitoba
    "manitoba-bureau-of-statistics": (
        "OpenMB Information and Data Use Licence "
        "(https://www.gov.mb.ca/asset_library/en/legal/OpenMB-Information-Data-Use-Licence.pdf): "
        "commercial and non-commercial use with attribution. Attribution: 'Contains information "
        "from the Manitoba government, licensed under the OpenMB Information and Data Use "
        "Licence (Manitoba.ca/OpenMB).' Manitoba Bureau of Statistics tables often repackage "
        "Statistics Canada data, which is also under the Statistics Canada Open Licence."
    ),
    "crea": (
        "Source: The Canadian Real Estate Association (CREA), MLS Home Price Index. CREA's "
        "terms (https://www.crea.ca/legal/) apply; this is not an open licence."
    ),
    # International
    "bis": (
        "Source: Bank for International Settlements. Use of the statistics is unrestricted "
        "with the BIS cited as the source (https://data.bis.org/help/legal)."
    ),
    "worldbank-wdi": (
        "Source: World Bank, World Development Indicators. Creative Commons Attribution 4.0 "
        "(https://datacatalog.worldbank.org/public-licenses)."
    ),
    "oecd": (
        "Source: OECD Data Explorer. Any use, commercial included, with the OECD credited "
        "(https://www.oecd.org/en/about/terms-conditions.html, section 3); third-party data "
        "excluded."
    ),
    "fed": (
        "Source: Board of Governors of the Federal Reserve System. Public domain; cite the "
        "Board as the source (https://www.federalreserve.gov/disclaimer.htm)."
    ),
    # 1 CFR 2.6 and the National Archives' page on the Federal Register (read 2026-12-23).
    "us-federal-register": (
        "Source: Federal Register (Office of the Federal Register, US National Archives, and "
        "US Government Publishing Office). No copyright restriction: any person may reproduce "
        "or republish its material without restriction (1 CFR 2.6, https://www.govinfo.gov/"
        "link/cfr/1/2?sectionnum=6; https://www.archives.gov/federal-register/"
        "the-federal-register/about.html)."
    ),
    "ecb": (
        "Source: ECB statistics. Free reuse, commercial included, with the source quoted and "
        "the statistics unmodified; third-party data excluded (https://www.ecb.europa.eu/stats/"
        "ecb_statistics/governance_and_quality_framework/html/usage_policy.en.html)."
    ),
    "eurostat": (
        "Source: Eurostat. Creative Commons Attribution 4.0; commercial reuse allowed with "
        "the source acknowledged, except data for countries outside the EU, EFTA and "
        "candidate countries and data from non-Eurostat sources "
        "(https://ec.europa.eu/eurostat/help/copyright-notice)."
    ),
    "ilo": (
        "Source: ILOSTAT, International Labour Organization. Creative Commons Attribution 4.0 "
        "(https://www.ilo.org/rights-and-permissions)."
    ),
    "abs": (
        "Source: Australian Bureau of Statistics. Creative Commons Attribution 4.0 "
        "(https://www.abs.gov.au/website-privacy-copyright-and-disclaimer)."
    ),
    "ons": (
        "Source: Office for National Statistics licensed under the Open Government Licence "
        "v3.0 (https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/)."
    ),
    "imf": (
        "Source: International Monetary Fund. Data may be copied, published and "
        "distributed with the IMF credited as the source and any material "
        "transformation stated; commercial reuse needs the IMF's permission "
        "(copyright@imf.org) and bulk download by automated technology is not allowed "
        "without it (https://www.imf.org/en/About/copyright-and-terms, special terms "
        "for statistical data)."
    ),
    # Quebec
    "isq": ISQ_LICENCE,
    # Federal: open.canada.ca and departmental open-data services (OGL - Canada)
    "cbsa": OGL_CANADA,
    "cdc": OGL_CANADA,
    "cer": OGL_CANADA,
    "cgc": OGL_CANADA,
    "cgc-grain-statistics-weekly": OGL_CANADA,
    "cgc-exports-licensed-facilities": OGL_CANADA,
    # CRTC Communications Market Reports workbooks (telecom_prices), open.canada.ca.
    "crtc-cmr": OGL_CANADA,
    "cra-charities": OGL_CANADA,
    # CRA T1 and FSA tax statistics on open.canada.ca: license_id ca-ogl-lgo on
    # every edition read (package_show, 2026-11-19).
    "cra-tax-stats": OGL_CANADA,
    "cwfis": OGL_CANADA,
    "cwfis-sitrep": OGL_CANADA,
    "earthquakes-canada": OGL_CANADA,
    "gc-infobase": OGL_CANADA,
    "ircc-monthly": OGL_CANADA,
    # Job Bank "Wages" dataset (ESDC) on open.canada.ca, licence ca-ogl-lgo.
    "jobbank-wages": OGL_CANADA,
    "esdc-minimum-wage": OGL_CANADA,
    "ised-corporations": OGL_CANADA,
    "ised-spectrum": OGL_CANADA,
    "ised-ip-horizons": OGL_CANADA,
    "ised-clean-growth": OGL_CANADA,
    "national-forestry-database": OGL_CANADA,
    "nfd": OGL_CANADA,
    "nrcan-geo": OGL_CANADA,
    "phac-infobase": OGL_CANADA,
    "pmra": OGL_CANADA,
    # Proactive Publication packages on open.canada.ca: licence_id ca-ogl-lgo
    # on all four (package_show, 2026-11-03).
    "proactive-disclosure": OGL_CANADA,
    "recalls": OGL_CANADA,
    "tc-recalls": OGL_CANADA,
    # Federal web pages and services outside open.canada.ca
    "competition-bureau": CANADA_CA_TERMS,
    "cra_digital_economy_registry": CANADA_CA_TERMS,
    "cfia": CANADA_CA_TERMS,
    "fcac": CANADA_CA_TERMS,
    "gazette": CANADA_CA_TERMS,
    "ircc-express-entry": CANADA_CA_TERMS,
    "ircc-processing-times": CANADA_CA_TERMS,
    "ised-cipo": CANADA_CA_TERMS,
    "nrcan-energy-use": CANADA_CA_TERMS,
    "nrcan-fuel-prices": NRCAN_TERMS,
    "pmprb": CANADA_CA_TERMS,
    "health_products": OGL_CANADA,
    "finance_canada": CANADA_CA_TERMS,
    "nrcan_minerals": CANADA_CA_TERMS,
    "isc": CANADA_CA_TERMS,
    # Both DFO landings records on open.canada.ca: license_id ca-ogl-lgo
    # (package_show, 2026-11-08).
    "dfo-landings": OGL_CANADA,
    "dfo-iwls": terms_not_stated(
        "Fisheries and Oceans Canada, Canadian Hydrographic Service",
        "https://api-iwls.dfo-mpo.gc.ca",
    ),
    # Federal agencies with their own terms
    "cbsa-tariff": (
        "Source: Canada Border Services Agency, Customs Tariff (Departmental Consolidation). "
        "CBSA terms (https://www.cbsa-asfc.gc.ca/help-aide/in-ai-eng.html): non-commercial "
        "reproduction is allowed without permission, with the title, author and source URL "
        "cited; commercial redistribution needs CBSA's written permission. The Customs Tariff "
        "itself is law (S.C. 1997, c. 36); this consolidation is for reference."
    ),
    "boc": BOC_TERMS,
    "valet": BOC_TERMS,
    "cihi": CIHI_TERMS,
    "cmhc": CMHC_DATA_LICENCE,
    "cmhc-dt": CMHC_TERMS,
    "eccc": ECCC_LICENCE,
    "eccc-data-catalogue": OGL_CANADA,
    "pbo": PBO_TERMS,
    "electricity": "Terms differ by operator; see the operator's terms in this result.",
    # Parliament and elections
    "ourcommons": HOUSE_OF_COMMONS_TERMS,
    "house-of-commons-open-data": HOUSE_OF_COMMONS_TERMS,
    "senate": SENATE_TERMS,
    "represent": REPRESENT_TERMS,
    "elections_financial_returns": ELECTIONS_CANADA_TERMS,
    "elections-results": ELECTIONS_CANADA_TERMS,
    "elections-canada-official-voting-results": OGL_CANADA,
    "harvard-dataverse-who-runs-federal-candidates": (
        "Harvard Dataverse dataset terms: see the dataset page for its licence "
        "(Dataverse defaults to CC0 1.0 unless the depositor sets other terms)."
    ),
    "borealis-winer-ferris-federal-elections": (
        "Borealis dataset terms: see the dataset page for its licence and terms of use."
    ),
    # Catalogue families and repositories: terms are per dataset or per feed
    "borealis": PER_RECORD_LICENCE,
    "ckan": PER_RECORD_LICENCE,
    "arcgis-hub": PER_RECORD_LICENCE,
    "socrata": PER_RECORD_LICENCE,
    "opendatasoft-vancouver": PER_RECORD_LICENCE,
    "transit": (
        "Each transit feed carries its agency's own licence and attribution (licence and "
        "attribution fields on each agency)."
    ),
    "transit:statcan": derived_from_statcan(
        "Canadian Public Transit Network Database compilation; each feed also carries its "
        "agency's own terms (licence_url, attribution)."
    ),
}


# French text for a licence, keyed by its English text, so a call made with
# lang="fr" reads its terms in French whichever source carries them. Names and
# URLs are the publishers' own French ones, checked on 2026-10-04; a licence
# not listed here stays in English. The IESO notice is quoted in English
# because the IESO requires that exact wording on every reproduction.
LICENCES_FR: dict[str, str] = {
    SOURCE_LICENCES["cbsa-tariff"]: (
        "Source : Agence des services frontaliers du Canada, Tarif des douanes (codification "
        "ministérielle). Conditions de l'ASFC (https://www.cbsa-asfc.gc.ca/help-aide/in-ai-fra.html) "
        ": la reproduction non commerciale est permise sans autorisation, avec le titre, l'auteur "
        "et l'adresse de la source ; la redistribution commerciale exige l'autorisation écrite de "
        "l'ASFC. Le Tarif des douanes lui-même est une loi (L.C. 1997, ch. 36) ; cette codification "
        "est fournie à titre de référence."
    ),
    OGL_CANADA: (
        "Licence du gouvernement ouvert – Canada 2.0 "
        "(https://ouvert.canada.ca/fr/licence-du-gouvernement-ouvert-canada). Attribution : "
        "« Contient des informations visées par la Licence du gouvernement ouvert – Canada. »"
    ),
    CANADA_CA_TERMS: (
        "Avis du site Web du gouvernement du Canada (https://www.canada.ca/fr/transparence/"
        "avis.html) : la reproduction non commerciale est permise sans autorisation, en citant "
        "le titre, l'auteur et l'adresse URL de la source ; la redistribution commerciale exige "
        "une autorisation écrite."
    ),
    NRCAN_TERMS: (
        "Avis de Ressources naturelles Canada "
        "(https://ressources-naturelles.canada.ca/organisation/avis) : la reproduction à des "
        "fins personnelles ou publiques non commerciales est permise sans autorisation, sans "
        "modification, en citant le titre et RNCan comme auteur ; la redistribution "
        "commerciale exige l'autorisation écrite préalable de RNCan. RNCan indique que ses "
        "prix des carburants s'appuient sur des données de tiers."
    ),
    BOC_TERMS: (
        "Conditions d'utilisation de la Banque du Canada "
        "(https://www.banqueducanada.ca/conditions-utilisation-avis/) : indiquer la Banque du "
        "Canada comme source et signaler toute modification, sans laisser entendre que la "
        "Banque approuve l'utilisation ; le contenu transmis par un service payant doit être "
        "présenté comme provenant du site Web de la Banque."
    ),
    ECCC_LICENCE: (
        "Licence d'utilisation finale des serveurs de données d'Environnement et Changement "
        "climatique Canada (https://eccc-msc.github.io/open-data/licence/readme_fr/). "
        "Attribution : « Source des données : Environnement et Changement climatique Canada. »"
    ),
    CMHC_DATA_LICENCE: (
        "Entente de licence avec la SCHL pour l'utilisation de données "
        "(https://www.cmhc-schl.gc.ca/info-schl/conditions-dutilisation/"
        "entente-de-licence-avec-la-schl-pour-lutilisation-de-donnees) : licence révocable et "
        "libre de redevance permettant d'utiliser, de reproduire, de distribuer ou de vendre "
        "les données, avec exactitude et sans laisser entendre que la SCHL vous appuie ; les "
        "personnes qui reçoivent les données doivent accepter les mêmes modalités. Sur une "
        "reproduction : « Source : Société canadienne d'hypothèques et de logement (SCHL), nom "
        "du Produit ou de l'Information, date de référence. Ces renseignements sont reproduits "
        'et distribués "tels quels" avec l\'autorisation de la SCHL. » Sur un produit adapté : '
        "« Adaptation de données de la Société canadienne d'hypothèques et de logement, nom du "
        "Produit ou de l'Information, date de référence. La présente ne constitue en aucun cas "
        "un appui de la Société canadienne d'hypothèques et de logement envers ce produit. »"
    ),
    CMHC_TERMS: (
        "Conditions d'utilisation de la SCHL "
        "(https://www.cmhc-schl.gc.ca/info-schl/conditions-dutilisation) : le contenu peut être "
        "copié, téléchargé et imprimé pour un usage personnel ; la redistribution ou la "
        "republication exige le consentement écrit de la SCHL. Mentionner la Société "
        "canadienne d'hypothèques et de logement (SCHL)."
    ),
    PBO_TERMS: (
        "Conditions du directeur parlementaire du budget (https://www.pbo-dpb.ca/fr) : les "
        "documents du DPB peuvent être utilisés et reproduits à des fins personnelles et non "
        "commerciales sans autorisation, sans modification et en mentionnant le DPB."
    ),
    IESO_TERMS: (
        "Conditions d'utilisation de la Société indépendante d'exploitation du réseau "
        "d'électricité (SIERE) (https://www.ieso.ca/en/Terms-of-Use) : licence limitée "
        "d'utilisation et de reproduction, à condition que chaque reproduction porte l'avis "
        "suivant, en anglais : 'Copyright 2004-2022 Independent Electricity System Operator, "
        "all rights reserved. This information is subject to the Terms of Use set out in the "
        "IESO's website (www.ieso.ca).'"
    ),
    AESO_TERMS: (
        "Conditions d'utilisation de l'Alberta Electric System Operator (AESO) "
        "(https://www.aeso.ca/legal/) : le contenu peut être utilisé et copié à des fins non "
        "commerciales, personnelles ou éducatives, sans modification et sans retirer les avis "
        "de droit d'auteur ; tout autre usage, y compris commercial, exige l'autorisation écrite "
        "de l'AESO. Droit d'auteur The Independent System Operator (AESO), tous droits réservés."
    ),
    PER_RECORD_LICENCE: (
        "Les licences diffèrent d'un jeu de données à l'autre sur cette plateforme : la licence "
        "de chaque jeu de données figure dans ses champs de licence. Vérifiez-la avant toute "
        "réutilisation."
    ),
    SOURCE_LICENCES["petrinex"]: (
        "Conditions d'utilisation de Petrinex (https://www.petrinex.ca/terms) : le "
        "contenu appartient au gouvernement de l'Alberta. Il peut être utilisé, "
        "reproduit, conservé ou transmis à des fins non commerciales, à condition de "
        "mentionner le droit d'auteur de la Couronne ; pour un usage commercial, il "
        "faut d'abord obtenir le consentement du gouvernement de l'Alberta (la page des "
        "conditions indique la personne-ressource). L'avis de non-responsabilité de "
        "Petrinex précise que l'information est jugée fiable, sans être garantie."
    ),
    SOURCE_LICENCES["who-gho"]: (
        "Conditions d'utilisation de l'OMS pour les compilations, agrégations, "
        "évaluations et analyses de données de l'OMS "
        "(https://www.who.int/about/policies/publishing/data-policy/terms-and-conditions) "
        ": licence pour des fins de santé publique seulement ; ni usage commercial, ni "
        "vente ou transfert à des tiers en dehors de cet usage, ni promotion d'une "
        "entreprise ou d'un produit commercial ; les chiffres ne peuvent être modifiés "
        "que de façon minimale ; le nom et l'emblème de l'OMS ne peuvent pas être "
        "utilisés et l'appui de l'OMS ne peut être ni déclaré ni sous-entendu ; l'OMS "
        "peut modifier les données ou en retirer l'accès à tout moment, avec ou sans "
        "préavis. Attribution : « OMS, [titre du jeu de données], [année], [date "
        "d'accès] », en reconnaissant les pays qui ont fourni les données "
        "sous-jacentes."
    ),
    SOURCE_LICENCES["gleif"]: (
        "Données LEI de la Global Legal Entity Identifier Foundation (GLEIF), CC0 1.0, selon "
        "ses conditions d'utilisation des données LEI "
        "(https://www.gleif.org/en/meta/lei-data-terms-of-use/) : utilisation libre, y compris "
        "commerciale ; nul ne peut revendiquer de droits sur les données, utiliser le logo ou "
        "les marques de la GLEIF sans autorisation, ni laisser croire qu'un produit est celui "
        "de la GLEIF ou qu'elle l'appuie, l'autorise ou y est associée (100 000 CHF de "
        "dommages-intérêts par cas) ; les données sont fournies telles quelles, sans garantie "
        "d'exactitude ni d'actualité. MapleStats est indépendant de la GLEIF ; ses notes, ses "
        "traductions et federal_corporation_id sont les siens."
    ),
    SOURCE_LICENCES["aer"]: (
        "Conditions de droit d'auteur de l'Alberta Energy Regulator "
        "(https://www.aer.ca/copyright-and-disclaimer) : la reproduction non commerciale est "
        "permise sans autorisation, en indiquant l'AER comme source et sans la présenter comme "
        "officielle ; la redistribution commerciale exige l'autorisation écrite de l'AER."
    ),
    SOURCE_LICENCES["bcer"]: (
        "La BC Energy Regulator (BCER) n'énonce aucune licence pour ces fichiers massifs "
        "(iris.bcogc.ca). Les conditions d'utilisation de son site "
        "(https://www.bc-er.ca/terms/) indiquent que le contenu appartient au gouvernement de "
        "la Colombie-Britannique et 'may not be reproduced or redistributed without the prior "
        "written permission' de la province (formulation originale en anglais) ; la BCER Open "
        "Data Licence (fondée sur la Licence du gouvernement ouvert – Colombie-Britannique) "
        "n'est énoncée que "
        "pour son portail de données ouvertes SIG, pas pour ces fichiers. Les conditions de "
        "réutilisation ne sont donc pas réglées : utilisez les données pour une analyse "
        "personnelle ou interne et vérifiez auprès de la BCER avant de les redistribuer ou de "
        "les republier. Mention de courtoisie (la BCER n'en indique aucune) : « Source : BC "
        "Energy Regulator »."
    ),
    SOURCE_LICENCES["crea"]: (
        "Source : Association canadienne de l'immeuble (ACI), Indice des prix des propriétés "
        "MLS®. Les conditions de l'ACI (https://www.crea.ca/fr/renseignements-juridiques/) "
        "s'appliquent ; il ne s'agit pas d'une licence ouverte."
    ),
    SOURCE_LICENCES["bis"]: (
        "Source : Banque des règlements internationaux. L'utilisation des statistiques est "
        "libre si la BRI est citée comme source (https://data.bis.org/help/legal)."
    ),
    SOURCE_LICENCES["worldbank-wdi"]: (
        "Source : Banque mondiale, Indicateurs du développement dans le monde. Licence Creative "
        "Commons Attribution 4.0 (https://datacatalog.worldbank.org/public-licenses)."
    ),
    SOURCE_LICENCES["oecd"]: (
        "Source : Explorateur de données de l'OCDE. Toute utilisation, y compris commerciale, "
        "en citant l'OCDE (https://www.oecd.org/en/about/terms-conditions.html, section 3) ; "
        "données de tiers exclues."
    ),
    SOURCE_LICENCES["ilo"]: (
        "Source : ILOSTAT, Organisation internationale du Travail. Creative Commons "
        "Attribution 4.0 (https://www.ilo.org/rights-and-permissions)."
    ),
    SOURCE_LICENCES["abs"]: (
        "Source : Australian Bureau of Statistics. Creative Commons Attribution 4.0 "
        "(https://www.abs.gov.au/website-privacy-copyright-and-disclaimer)."
    ),
    SOURCE_LICENCES["ons"]: (
        "Source : Office for National Statistics, sous licence Open Government Licence v3.0 "
        "(https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/)."
    ),
    SOURCE_LICENCES["imf"]: (
        "Source : Fonds monétaire international. Les données peuvent être copiées, "
        "publiées et distribuées en citant le FMI comme source et en indiquant toute "
        "transformation importante ; la réutilisation commerciale exige l'autorisation "
        "du FMI (copyright@imf.org) et le téléchargement en masse par des moyens "
        "automatisés est interdit sans elle "
        "(https://www.imf.org/en/About/copyright-and-terms, conditions particulières "
        "pour les données statistiques)."
    ),
    SOURCE_LICENCES["fed"]: (
        "Source : Conseil des gouverneurs de la Réserve fédérale. Domaine public ; citez le "
        "Conseil comme source (https://www.federalreserve.gov/disclaimer.htm)."
    ),
    SOURCE_LICENCES["us-federal-register"]: (
        "Source : Federal Register (Office of the Federal Register, Archives nationales des "
        "États-Unis, et US Government Publishing Office). Aucune restriction de droit d'auteur : "
        "toute personne peut reproduire ou republier son contenu sans restriction (1 CFR 2.6, "
        "https://www.govinfo.gov/link/cfr/1/2?sectionnum=6 ; https://www.archives.gov/"
        "federal-register/the-federal-register/about.html, en anglais)."
    ),
    SOURCE_LICENCES["ecb"]: (
        "Source : statistiques de la BCE. Réutilisation libre, y compris commerciale, en citant "
        "la source et sans modifier les statistiques ; données de tiers exclues "
        "(https://www.ecb.europa.eu/stats/ecb_statistics/governance_and_quality_framework/html/"
        "usage_policy.en.html)."
    ),
    SOURCE_LICENCES["eurostat"]: (
        "Source : Eurostat. Creative Commons Attribution 4.0 ; réutilisation commerciale "
        "autorisée avec mention de la source, sauf pour les données des pays hors UE, AELE et "
        "pays candidats et les données provenant d'autres sources qu'Eurostat "
        "(https://ec.europa.eu/eurostat/help/copyright-notice)."
    ),
    SOURCE_LICENCES["electricity"]: (
        "Les conditions diffèrent selon l'exploitant ; voir les conditions de l'exploitant dans "
        "ce résultat."
    ),
    SOURCE_LICENCES["ab_wildfire"]: (
        "Licence du gouvernement ouvert – Alberta (https://open.alberta.ca/licence). "
        "Attribution : « Contient des informations visées par la Licence du gouvernement "
        "ouvert – Alberta. » Mention : Alberta Wildfire, gouvernement de l'Alberta."
    ),
    CIHI_TERMS: (
        "Conditions d'utilisation de l'ICIS (https://www.cihi.ca/fr/conditions-dutilisation) : "
        "utilisation gratuite à des fins d'éducation, de recherche non commerciale, de "
        "consultation interne et d'étude personnelle, en citant l'ICIS comme source ; "
        "l'utilisation commerciale exige l'autorisation écrite de l'ICIS."
    ),
    HOUSE_OF_COMMONS_TERMS: (
        "Autorisation du Président de la Chambre des communes "
        "(https://www.noscommunes.ca/fr/avis-importants) : la reproduction des délibérations "
        "est permise si elle est exacte et n'est pas présentée comme une version officielle ; "
        "elle ne s'étend pas à l'usage commercial ni à un gain financier."
    ),
    SENATE_TERMS: (
        "Propriété intellectuelle du Sénat du Canada "
        "(https://sencanada.ca/fr/propriete-intellectuelle/) : la reproduction des "
        "délibérations est permise si elle est exacte et sans but lucratif ; indiquer le Sénat "
        "comme auteur, avec le titre et l'adresse URL de la source."
    ),
    ELECTIONS_CANADA_TERMS: (
        "Avis d'Élections Canada "
        "(https://www.elections.ca/content.aspx?section=pri&document=index&lang=f) : la "
        "reproduction non commerciale est permise en citant le titre, l'auteur et l'adresse URL "
        "de la source ; la redistribution commerciale exige une autorisation écrite."
    ),
    REPRESENT_TERMS: (
        "L'API Represent d'Open North (https://represent.opennorth.ca) n'énonce aucune licence "
        "propre. Les ensembles de limites relèvent de la licence de leur éditeur (licence_url de "
        "chaque ensemble) ; les fiches des élus proviennent de sites officiels et leurs "
        "conditions de réutilisation ne sont pas précisées."
    ),
    SOURCE_LICENCES["elections-provincial"]: (
        "Les conditions varient selon l'organisme électoral ; voir les notes de licence par "
        "province dans limits."
    ),
    SOURCE_LICENCES["dfo-iwls"]: (
        "Conditions non précisées par l'éditeur (Pêches et Océans Canada, Service hydrographique "
        "du Canada) : aucune licence ni condition d'utilisation n'a été trouvée à "
        "https://api-iwls.dfo-mpo.gc.ca. Ne présumez pas une licence ouverte ; vérifiez auprès "
        "de l'éditeur avant toute redistribution."
    ),
    SOURCE_LICENCES["harvard-dataverse-who-runs-federal-candidates"]: (
        "Conditions du jeu de données Harvard Dataverse : voir la page du jeu de données pour sa "
        "licence (Dataverse applique CC0 1.0 par défaut, sauf si le déposant fixe d'autres "
        "conditions)."
    ),
    SOURCE_LICENCES["borealis-winer-ferris-federal-elections"]: (
        "Conditions du jeu de données Borealis : voir la page du jeu de données pour sa licence "
        "et ses conditions d'utilisation."
    ),
}


def licence_in(text: str, lang: str = "en") -> str:
    """`text` in French when lang is "fr" and a translation exists, else as given."""
    if lang.strip().lower().startswith("fr"):
        return LICENCES_FR.get(text, text)
    return text


# Platform families name their source after the portal ("ckan-on",
# "arcgis-halifax", "socrata-calgary") or the feed ("transit:stm").
_FAMILY_PREFIXES = ("arcgis-", "ckan-", "socrata-")


# French text for the provincial, territorial, municipal and portal
# sources, added to LICENCES_FR under each English text. Official licence
# names take an en dash ("Licence du gouvernement ouvert – Alberta"), as the
# governments write them.
STATCAN_LICENCE_FR = t("provenance.statcan_licence", "fr")

OGL_ALBERTA_FR = (
    "Licence du gouvernement ouvert – Alberta (https://open.alberta.ca/licence). "
    "Attribution : « Contient des renseignements visés par la Licence du gouvernement ouvert – "
    "Alberta. »"
)

OGL_BC_FR = (
    "Licence du gouvernement ouvert – Colombie-Britannique 2.0 "
    "(https://www2.gov.bc.ca/gov/content/data/policy-standards/open-data/open-government-licence-bc). "
    "Attribution : « Contient des renseignements visés par la Licence du gouvernement ouvert – "
    "Colombie-Britannique. »"
)

OGL_YUKON_FR = (
    "Licence du gouvernement ouvert – Yukon (https://open.yukon.ca/open-government-licence-yukon). "
    "Attribution : « Contient des renseignements visés par la Licence du gouvernement ouvert – "
    "Yukon. »"
)

OGL_NL_FR = (
    "Licence du gouvernement ouvert – Terre-Neuve-et-Labrador 1.0 "
    "(https://opendata.gov.nl.ca/public/opendata/page/?page-id=licence). Attribution : « Contient "
    "des renseignements visés par la Licence du gouvernement ouvert – Terre-Neuve-et-Labrador. »"
)

EDMONTON_TERMS_FR = (
    "Conditions d'utilisation des données ouvertes de la Ville d'Edmonton (City of Edmonton Open "
    "Data Terms of Use, "
    "https://data.edmonton.ca/stories/s/City-of-Edmonton-Open-Data-Terms-of-Use/msh8-if28/). "
    "Mention de la source : Ville d'Edmonton."
)


CALGARY_TERMS_FR = (
    "Licence du gouvernement ouvert – Ville de Calgary 2.1 (Open Government Licence - City of "
    "Calgary, https://data.calgary.ca/stories/s/Open-Calgary-Terms-of-Use/u45n-7awa). "
    "Attribution : « Contains information licensed under the Open Government Licence - City "
    "of Calgary. »"
)


def terms_not_stated_fr(publisher: str, url: str) -> str:
    """terms_not_stated() in French."""
    return (
        f"Conditions non précisées par l'éditeur ({publisher}) : aucune licence ni condition "
        f"d'utilisation n'a été trouvée à {url}. Ne supposez pas que ces données sont sous licence "
        "ouverte ; vérifiez auprès de l'éditeur avant de les redistribuer."
    )


def derived_from_statcan_fr(own_licence: str) -> str:
    """derived_from_statcan() in French."""
    return f"{own_licence} Données sous-jacentes de Statistique Canada : {STATCAN_LICENCE_FR}"


NL_STATS_TERMS_FR = derived_from_statcan_fr(
    "Conditions du site Web du gouvernement de Terre-Neuve-et-Labrador "
    "(https://www.gov.nl.ca/disclaimer/) : le public peut utiliser l'information de ses sites. "
    "Mention de la source : Newfoundland and Labrador Statistics Agency (agence de la statistique "
    "de Terre-Neuve-et-Labrador)."
)

_PROVINCIAL_FR: dict[str, str] = {
    "ab-economic": (
        f"{OGL_ALBERTA_FR} Les indicateurs que le tableau de bord tire de tableaux de Statistique "
        f"Canada (le champ source nomme le tableau) relèvent aussi de : {STATCAN_LICENCE_FR}"
    ),
    "ab-opendata": OGL_ALBERTA_FR,
    "open-alberta": OGL_ALBERTA_FR,
    "calgary": CALGARY_TERMS_FR,
    "epcor": terms_not_stated_fr("EPCOR", "https://apps.epcor.ca"),
    "eps": terms_not_stated_fr(
        "Service de police d'Edmonton", "https://communitysafetydataportal.edmontonpolice.ca"
    ),
    "ets": EDMONTON_TERMS_FR,
    "bc_transit": (
        "Conditions d'utilisation des données ouvertes de BC Transit "
        "(https://www.bctransit.com/open-data/terms-of-use/) : licence limitée, révocable et "
        "non exclusive d'utiliser, de reproduire et de redistribuer les données, en indiquant "
        "BC Transit comme source ; le nom de domaine et les marques de BC Transit ne peuvent "
        "pas être utilisés. Source : BC Transit."
    ),
    "toronto": (
        "Licence du gouvernement ouvert – Toronto (Open Government Licence – Toronto, "
        "https://open.toronto.ca/open-data-licence/) : utiliser, copier, adapter et publier, "
        "y compris à des fins commerciales, en mentionnant la source. Mention : « Contains "
        "information licensed under the Open Government Licence – Toronto. » Source : Ville de "
        "Toronto, open.toronto.ca."
    ),
    "bc_lobbyists": (
        "Licence de données ouvertes du Bureau du registraire des lobbyistes de la "
        "Colombie-Britannique (Open Data Licence for the Office of the Registrar of Lobbyists for "
        "British Columbia, https://www.lobbyistsregistrar.bc.ca/media/1285/open-data-licence-for-"
        "the-office-of-the-registrar-of-lobbyists-for-british-columbia.pdf). Attribution "
        "demandée, en anglais : « Contains information licensed under the Open Data Licence for "
        "the Office of the Registrar of Lobbyists for British Columbia. » La licence n'accorde "
        "aucun droit sur les renseignements personnels."
    ),
    "bcgw": OGL_BC_FR
    + " Certaines couches du BC Geographic Warehouse relèvent d'autres conditions ; consultez la "
    "fiche de la couche.",
    "drivebc": OGL_BC_FR
    + " L'API Open511 relève aussi des conditions d'utilisation des API du gouvernement de la "
    "Colombie-Britannique (BC Government API Terms of Use).",
    "yukon-stats": OGL_YUKON_FR,
    "yukon-bureau-of-statistics": OGL_YUKON_FR,
    "nl-opendata": OGL_NL_FR,
    "nl-stats": NL_STATS_TERMS_FR,
    "nl-statistics-agency": NL_STATS_TERMS_FR,
    "bc-environment": (
        f"{OGL_BC_FR} Source : ministère de l'Environnement et des Parcs de la "
        "Colombie-Britannique."
    ),
    "nwt-bureau-of-statistics": (
        "Licence du gouvernement ouvert – Territoires du Nord-Ouest, selon le catalogue de "
        "données ouvertes du territoire pour ces fichiers ; les conditions générales d'utilisation "
        "liées depuis statsnwt.ca demandent une autorisation avant tout usage commercial. "
        "Vérifiez lesquelles s'appliquent à votre usage."
    ),
    "oeb": (
        "Source : Commission de l'énergie de l'Ontario, données ouvertes "
        "(https://www.oeb.ca/ontarios-energy-sector/open-data). Contient des renseignements "
        "utilisés en vertu de la Licence du gouvernement ouvert – Ontario."
    ),
    "on-fir": (
        "Source : ministère des Affaires municipales et du Logement de l'Ontario, Rapport "
        "d'information financière (https://efis.fma.csc.gov.on.ca/fir/). Licence du gouvernement "
        "ouvert – Ontario (https://www.ontario.ca/fr/page/licence-du-gouvernement-ouvert-ontario). "
        "Mention : « Contient des renseignements utilisés en vertu de la Licence du gouvernement "
        "ouvert – Ontario. »"
    ),
    "on-finance": (
        "Source : ministère des Finances de l'Ontario, projections démographiques "
        "(https://data.ontario.ca/dataset/population-projections). Licence du gouvernement "
        "ouvert – Ontario (https://www.ontario.ca/fr/page/licence-du-gouvernement-ouvert-ontario). "
        "Mention : « Contient des renseignements utilisés en vertu de la Licence du gouvernement "
        "ouvert – Ontario. »"
    ),
    "on-finance-pages": (
        "Droit d'auteur de la Couronne, Imprimeur du Roi pour l'Ontario "
        "(https://www.ontario.ca/fr/page/droits-dauteur) : le contenu peut être reproduit à des fins non commerciales en "
        "mentionnant la source et le droit d'auteur de la Couronne, sans modification du "
        "contenu original ; la reproduction commerciale exige une licence de l'Imprimeur du "
        "Roi. Source : ministère des Finances de l'Ontario."
    ),
    "sk-bureau-of-statistics": (
        "Droit d'auteur de la Couronne, gouvernement de la Saskatchewan "
        "(https://www.saskatchewan.ca/copyright) : le contenu peut être reproduit à des fins "
        "non commerciales, fidèlement et non comme une version officielle ; la reproduction "
        "commerciale exige l'autorisation écrite préalable du gouvernement de la Saskatchewan. "
        "Source : Bureau de la statistique de la Saskatchewan. Les tableaux de la population "
        "active et de l'IPC reprennent des données de Statistique Canada, qui relèvent de la "
        "Licence ouverte de Statistique Canada."
    ),
    "manitoba-bureau-of-statistics": (
        "Licence d'utilisation de l'information et des données OpenMB (OpenMB Information and "
        "Data Use Licence, https://www.gov.mb.ca/asset_library/en/legal/OpenMB-Information-Data-"
        "Use-Licence.pdf) : usage commercial et non commercial permis avec mention. Mention "
        "demandée, en anglais : « Contains information from the Manitoba government, licensed "
        "under the OpenMB Information and Data Use Licence (Manitoba.ca/OpenMB). » Les tableaux "
        "du Bureau des statistiques du Manitoba reprennent souvent des données de Statistique "
        "Canada, qui relèvent aussi de la Licence ouverte de Statistique Canada."
    ),
    "isq": (
        "Droits d'auteur du gouvernement du Québec (https://www.quebec.ca/en/copyright) : la "
        "reproduction, l'adaptation ou la publication exige l'autorisation préalable du "
        "gouvernement du Québec. Mention : « Source : Institut de la statistique du Québec. »"
    ),
    "transit": (
        "Chaque flux de transport en commun porte la licence et la mention de source de son "
        "organisme (champs licence et attribution de chaque organisme)."
    ),
    "transit:statcan": derived_from_statcan_fr(
        "Compilation de la Base de données ouvertes sur les réseaux de transport en commun "
        "canadiens ; chaque flux porte aussi les conditions de son organisme (licence_url, "
        "attribution)."
    ),
}
LICENCES_FR.update(
    {SOURCE_LICENCES[source]: text for source, text in _PROVINCIAL_FR.items()}
    | {OGL_ALBERTA: OGL_ALBERTA_FR, OGL_BC: OGL_BC_FR, OGL_YUKON: OGL_YUKON_FR, OGL_NL: OGL_NL_FR}
    | {ON_PSSD_TERMS: ON_PSSD_TERMS_FR}
)


def licence_for(source: str, url: str) -> str | None:
    """The licence text for a source name, falling back on a StatCan URL check."""
    known = SOURCE_LICENCES.get(source)
    if known is not None:
        return known
    if source.startswith(_FAMILY_PREFIXES):
        return PER_RECORD_LICENCE
    if ":" in source and source.split(":", 1)[0] in SOURCE_LICENCES:
        return SOURCE_LICENCES[source.split(":", 1)[0]]
    if source.lower().startswith("statcan") or "statcan.gc.ca" in url.lower():
        return STATCAN_LICENCE
    return None


# Whether each licence text allows commercial reuse without asking (see
# models.CommercialUse), keyed by the English text and read for its French text
# too. A table rather than a search of the wording, because "non-commercial"
# appears in terms that allow commercial use ("commercial or non-commercial") and
# terms that need permission rarely say "commercial" at all (CMHC, ISQ). Checked
# against each publisher's terms page on 2026-10-28; tests/test_shared_licences_limits.py
# fails for a licence text here without a class.
COMMERCIAL_USE: dict[str, CommercialUse] = {
    # The Open Licence grants the right to "use, reproduce, publish, freely
    # distribute, or sell the Information".
    STATCAN_LICENCE: "allowed",
    # Every Open Government Licence: "including for commercial purposes".
    OGL_CANADA: "allowed",
    OGL_ALBERTA: "allowed",
    OGL_BC: "allowed",
    OGL_YUKON: "allowed",
    OGL_NL: "allowed",
    AB_ECONOMIC_TERMS: "allowed",
    # "freely use, copy, distribute and transmit", and section 1.3 sets the
    # rule for content sold through paid services, so selling is allowed.
    BOC_TERMS: "allowed",
    # "including for commercial purposes, subject to the terms below".
    ECCC_LICENCE: "allowed",
    # Open Government Licence - Edmonton 1.0: "for any lawful purpose".
    EDMONTON_TERMS: "allowed",
    CALGARY_TERMS: "allowed",
    CANADA_CA_TERMS: "not_allowed",
    NRCAN_TERMS: "not_allowed",
    CIHI_TERMS: "not_allowed",
    # "use, reproduce, publish, freely distribute, or sell the Information".
    CMHC_DATA_LICENCE: "allowed",
    CMHC_TERMS: "not_allowed",
    HOUSE_OF_COMMONS_TERMS: "not_allowed",
    SENATE_TERMS: "not_allowed",
    ELECTIONS_CANADA_TERMS: "not_allowed",
    PBO_TERMS: "not_allowed",
    # King's Printer copyright: non-commercial reproduction only, unchanged.
    ON_PSSD_TERMS: "not_allowed",
    ISQ_LICENCE: "not_allowed",
    # The IESO grants a "limited ... licence to use and reproduce" with its
    # notice and says nothing on commercial use; anything not expressly
    # permitted needs its written permission.
    IESO_TERMS: "unknown",
    # "non-commercial, personal or educational purposes"; any other use needs
    # the AESO's written permission.
    AESO_TERMS: "not_allowed",
    # gov.nl.ca/disclaimer lets "the public" use the information and is silent
    # on commercial use.
    NL_STATS_TERMS: "unknown",
    REPRESENT_TERMS: "unknown",
    TERMS_NOT_STATED: "unknown",
    PER_RECORD_LICENCE: "varies",
}

# Sources whose text in SOURCE_LICENCES is their own rather than a constant above.
_SOURCE_COMMERCIAL_USE: dict[str, CommercialUse] = {
    "ab_wildfire": "allowed",
    # "use, reproduce, and redistribute", no commercial restriction (read 2026-11-07).
    "bc_transit": "allowed",
    # "including for commercial purposes", attribution required (read 2026-11-08).
    "toronto": "allowed",
    # "non-commercial purposes"; commercial use needs Alberta's consent (read 2026-11-29).
    "petrinex": "not_allowed",
    # WHO data terms: "public health purposes only", no commercial use (read 2026-11-29).
    "who-gho": "not_allowed",
    # CC0 1.0; the terms' conditions concern endorsement, not commercial use (2026-12-23).
    "gleif": "allowed",
    "aer": "not_allowed",
    # No licence for the IRIS files; the site terms ask permission to reproduce; the BCER
    # Open Data Licence covers the GIS portal only (read 2026-11-17).
    "bcer": "unknown",
    "epcor": "unknown",
    "eps": "unknown",
    "provincial-election-results": "varies",
    "elections-provincial": "varies",
    # The ORL licence: "including for commercial purposes".
    "bc_lobbyists": "allowed",
    # Most layers are OGL - BC, but some carry other terms.
    "bcgw": "varies",
    "drivebc": "allowed",
    "bc-environment": "allowed",
    # The catalogue lists OGL - NWT; statsnwt.ca's terms ask permission first.
    "nwt-bureau-of-statistics": "unknown",
    "oeb": "allowed",
    "on-fir": "allowed",
    "on-finance": "allowed",
    # Crown copyright: non-commercial reproduction, unchanged (ontario.ca/page/
    # copyright-information, read 2026-11-24).
    "on-finance-pages": "not_allowed",
    # Crown copyright, non-commercial reproduction only (saskatchewan.ca/copyright, read
    # 2026-11-24).
    "sk-bureau-of-statistics": "not_allowed",
    # OpenMB licence: "for both commercial and non-commercial purposes" (copyright page,
    # read 2026-11-24).
    "manitoba-bureau-of-statistics": "allowed",
    "crea": "not_allowed",
    # Commercial use is allowed if the BIS figures are not charged for separately.
    "bis": "allowed",
    "worldbank-wdi": "allowed",
    # Any use with credit; third-party data excepted (flagged per dataset).
    "oecd": "allowed",
    # Board information is public domain (disclaimer.htm, read 2026-11-07).
    "fed": "allowed",
    # "Any person may reproduce or republish, without restriction" (1 CFR 2.6, read 2026-12-23).
    "us-federal-register": "allowed",
    # ESCB reuse policy: free reuse, commercial included (read 2026-11-07).
    "ecb": "allowed",
    # CC BY 4.0, but not for non-EU/EFTA/candidate countries' data or
    # non-Eurostat sources (copyright notice, read 2026-11-07).
    "eurostat": "varies",
    # CC BY 4.0 (ABS copyright page), third-party content excepted.
    "abs": "allowed",
    # CC BY 4.0 (ILO rights and permissions, datasets as of 3 May 2023).
    "ilo": "allowed",
    # OGL v3: commercial and non-commercial reuse with the source acknowledged.
    "ons": "allowed",
    # Data may be copied and distributed with credit; "For any potential commercial
    # reuse of IMF Data, email copyright@imf.org to request permission" (read 2026-11-18).
    "imf": "not_allowed",
    "cbsa-tariff": "not_allowed",
    "electricity": "varies",
    "dfo-iwls": "unknown",
    # Both datasets are CC0 1.0 (their Dataverse records, read 2026-10-28).
    "harvard-dataverse-who-runs-federal-candidates": "allowed",
    "borealis-winer-ferris-federal-elections": "allowed",
    "transit": "varies",
    "transit:statcan": "varies",
}
COMMERCIAL_USE.update({SOURCE_LICENCES[s]: use for s, use in _SOURCE_COMMERCIAL_USE.items()})

# Sources whose records carry their own terms although most share one licence
# (Open Alberta: OGL - Alberta, unless the dataset says otherwise). A record's
# own text that the table does not know is not given the platform's class.
_OWN_TERMS_PER_RECORD = frozenset({"ab-opendata", "open-alberta"})


def _plain(text: str) -> str:
    """French typography's no-break spaces as plain ones, so a spaced text still matches."""
    return text.replace("\u00a0", " ").replace("\u202f", " ").strip()


_USE_BY_TEXT: dict[str, CommercialUse] = {_plain(text): use for text, use in COMMERCIAL_USE.items()}
_USE_BY_TEXT.update(
    {_plain(LICENCES_FR[text]): use for text, use in COMMERCIAL_USE.items() if text in LICENCES_FR}
)
_USE_BY_TEXT[_plain(STATCAN_LICENCE_FR)] = "allowed"


def commercial_use_for(licence: str | None, source: str, url: str = "") -> CommercialUse | None:
    """Whether `licence` allows commercial reuse: the table's class for the text.

    A module that words its source's terms itself (a ministry's own Canada.ca
    notice, a dataset's CC0 line) gets the class of its source's licence, so
    the table needs no entry per module text. None when there is no licence.
    """
    if not licence:
        return None
    known = _USE_BY_TEXT.get(_plain(licence))
    if known is not None:
        return known
    if source in _OWN_TERMS_PER_RECORD:
        return "unknown"
    default = licence_for(source, url)
    return _USE_BY_TEXT.get(_plain(default), "unknown") if default else "unknown"
