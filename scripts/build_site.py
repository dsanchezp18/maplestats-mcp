"""Build the MapleStats MCP website: site/ templates -> build/site/.

    uv run python scripts/build_site.py
    uv run python -m http.server --directory build/site 8080

The tool atlas, the counts, the search index and the worked examples are
generated from the server's own tool registry (the same objects
search_tools indexes), so the site cannot list a tool the server lost or
miss one it gained. What the registry does not know (a module's display
name, level and provinces, and each portal's province) is in SOURCES,
FAMILIES and PORTAL_PLACES below; tests/test_site.py fails when a module
or portal is missing from them.

Templates (site/*.html) use three markers:

    {{> name}}           include site/_partials/name.html
    {en}...{fr}...{/}    the English or the French text, per output page
    {{name}}             a value or pre-rendered fragment from this script

Each template becomes <name>.html (English) and fr/<name>.html (French).
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import html
import importlib
import importlib.util
import inspect
import json
import math
import os
import re
import shutil
import tempfile
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, urlsplit
from zoneinfo import ZoneInfo

from fastmcp import Client
from fastmcp.server.transforms.search import BM25SearchTransform
from fastmcp.server.transforms.search.base import _extract_searchable_text
from fastmcp.tools import Tool

from maplestats_mcp import __version__
from maplestats_mcp.catalogue import MODULES_ROOT, module_dirs
from maplestats_mcp.modules.arcgis_hub.constants import PORTALS as ARCGIS_PORTALS
from maplestats_mcp.modules.ckan.constants import PORTALS as CKAN_PORTALS
from maplestats_mcp.modules.cpi import constants as cpi_constants
from maplestats_mcp.modules.planner import client as planner
from maplestats_mcp.modules.reproduce import french as reproduce_french
from maplestats_mcp.modules.salary_disclosure.constants import JURISDICTIONS as SALARY_LISTS
from maplestats_mcp.modules.socrata.constants import PORTALS as SOCRATA_PORTALS
from maplestats_mcp.server import ModuleProvider, mcp
from maplestats_mcp.shared import search_places
from maplestats_mcp.shared.search import (
    NATIONAL_FACTOR,
    NATIONAL_WORDS,
    NO_PLACE_FACTOR,
    PLACE_MISMATCH_FACTOR,
    apply_boosts,
    apply_place_factors,
    boosts_for,
    identifier_kinds,
    place_factors,
    tokenize,
    tool_place,
)

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
DEFAULT_OUT = ROOT / "build" / "site"
REPO = "https://github.com/dsanchezp18/maplestats-mcp"
# Flip to True once the first release is on PyPI: every install snippet, the
# Cursor and VS Code install links, the Connect page's install and hosting
# commands and llms.txt then use the plain package name. Until then they
# install from GitHub, since `uvx maplestats-mcp` fails with no PyPI package.
ON_PYPI = True
PACKAGE = "maplestats-mcp"
# What `uv tool install` and `pip install` take, and the arguments after `uvx`.
INSTALL_SOURCE = PACKAGE if ON_PYPI else f"git+{REPO}"
UVX_ARGS: list[str] = [PACKAGE] if ON_PYPI else ["--from", INSTALL_SOURCE, PACKAGE]
UVX_COMMAND = " ".join(["uvx", *UVX_ARGS])

# Where GitHub Pages serves the site (.github/workflows/pages.yml), on the
# custom domain set in Settings > Pages (DNS: a CNAME record from maplestats
# to dsanchezp18.github.io). Canonical, hreflang and Open Graph URLs, the
# sitemap and the 404 page are absolute from here, because a crawler or a
# link preview has no page to resolve from.
SITE_URL = "https://maplestats.danielstats.io/"

# Badges, the same ones as README.md's: (group, link, image, alt EN, alt FR).
# "user" badges sit under the install prompt on the home and Connect pages,
# "dev" badges on the Contribute page. They are live images from the
# services that score or list the server, loaded lazily. With the
# GoatCounter script they are the pages' only requests to other hosts
# (tests/test_site.py allows exactly BADGE_HOSTS and its SCRIPT_HOSTS).
_SHIELDS = "https://img.shields.io"
_REGISTRY_VERSION = (
    f"{_SHIELDS}/badge/dynamic/json?url=https%3A%2F%2Fregistry.modelcontextprotocol.io%2Fv0%2F"
    "servers%2Fio.github.dsanchezp18%252Fmaplestats-mcp%2Fversions%2Flatest"
    "&query=%24.server.version&label=MCP%20Registry&prefix=v&color=blue"
)
BADGES: tuple[tuple[str, str, str, str, str], ...] = (
    (
        "user",
        "https://pypi.org/project/maplestats-mcp/",
        f"{_SHIELDS}/pypi/v/maplestats-mcp",
        "PyPI version",
        "Version sur PyPI",
    ),
    (
        "user",
        "https://pypi.org/project/maplestats-mcp/",
        f"{_SHIELDS}/pypi/pyversions/maplestats-mcp",
        "Supported Python versions",
        "Versions de Python prises en charge",
    ),
    (
        "user",
        f"{REPO}/blob/main/LICENSE",
        f"{_SHIELDS}/github/license/dsanchezp18/maplestats-mcp",
        "License: MIT",
        "Licence MIT",
    ),
    (
        "user",
        "https://pypistats.org/packages/maplestats-mcp",
        f"{_SHIELDS}/pypi/dm/maplestats-mcp",
        "PyPI downloads per month",
        "Téléchargements PyPI par mois",
    ),
    (
        "user",
        "https://registry.modelcontextprotocol.io/?q=io.github.dsanchezp18/maplestats-mcp",
        _REGISTRY_VERSION,
        "Version on the official MCP Registry",
        "Version au registre MCP officiel",
    ),
    (
        "user",
        "https://glama.ai/mcp/servers/dsanchezp18/maplestats-mcp",
        "https://glama.ai/mcp/servers/dsanchezp18/maplestats-mcp/badges/score.svg",
        "Quality and maintenance score on Glama",
        "Note de qualité et d'entretien sur Glama",
    ),
    (
        "user",
        "https://mcprush.com/to/maplestats-mcp?ref=badge",
        (
            f"{_SHIELDS}/badge/dynamic/json?url=https%3A%2F%2Fmcprush.com%2Fbadge%2F"
            "maplestats-mcp%2Fshields.json&query=%24.message&label=mcprush&color=BEF264"
            "&labelColor=1A1A1A"
        ),
        "Grade on Mcprush",
        "Note sur Mcprush",
    ),
    (
        "user",
        "https://lobehub.com/mcp/dsanchezp18-maplestats-mcp",
        "https://lobehub.com/badge/mcp/dsanchezp18-maplestats-mcp",
        "On LobeHub",
        "Sur LobeHub",
    ),
    (
        "user",
        "https://www.piwheels.org/project/maplestats-mcp/",
        f"{_SHIELDS}/badge/piwheels-Raspberry%20Pi-C51A4A",
        "Wheels for Raspberry Pi on piwheels",
        "Paquets pour Raspberry Pi sur piwheels",
    ),
    (
        "user",
        "https://m8ven.ai/mcp/dsanchezp18/maplestats-mcp",
        "https://m8ven.ai/badge/mcp/dsanchezp18/maplestats-mcp",
        "Trust score on M8ven",
        "Note de confiance sur M8ven",
    ),
    (
        "dev",
        f"{REPO}/actions/workflows/ci.yml",
        f"{_SHIELDS}/github/actions/workflow/status/dsanchezp18/maplestats-mcp/ci.yml?branch=main&label=CI",
        "CI status",
        "État de l'intégration continue",
    ),
    (
        "dev",
        f"{REPO}/actions/workflows/pages.yml",
        f"{_SHIELDS}/github/actions/workflow/status/dsanchezp18/maplestats-mcp/pages.yml?branch=main&label=website",
        "Website build status",
        "État de la publication du site",
    ),
    (
        "dev",
        "https://github.com/astral-sh/ruff",
        f"{_SHIELDS}/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json",
        "Linted with Ruff",
        "Vérifié avec Ruff",
    ),
    (
        "dev",
        f"{REPO}/actions/workflows/uptime.yml",
        f"{_SHIELDS}/github/actions/workflow/status/dsanchezp18/maplestats-mcp/uptime.yml?branch=main&label=uptime",
        "Hosted server uptime check",
        "Vérification de disponibilité du serveur hébergé",
    ),
    (
        "dev",
        "https://github.com/microsoft/pyright",
        f"{_SHIELDS}/badge/types-Pyright-1674b1",
        "Type-checked with Pyright",
        "Types vérifiés avec Pyright",
    ),
    (
        "dev",
        f"{REPO}/blob/main/LICENSE",
        f"{_SHIELDS}/github/license/dsanchezp18/maplestats-mcp",
        "License: MIT",
        "Licence MIT",
    ),
)
BADGE_HOSTS = frozenset(urlsplit(image).netloc for _, _, image, _, _ in BADGES)

Lang = Literal["en", "fr"]
LANGS: tuple[Lang, ...] = ("en", "fr")


def page_url(name: str, lang: Lang) -> str:
    """A page's absolute URL; index.html is its folder."""
    path = "" if name == "index.html" else name
    return f"{SITE_URL}{'' if lang == 'en' else 'fr/'}{path}"


Level = Literal["national", "international", "provincial", "municipal", "catalogue", "utility"]
Row = Literal["provincial_catalogue", "provincial_agency", "municipal_catalogue", "municipal_feed"]


@dataclass(frozen=True)
class Source:
    en: str
    fr: str
    level: Level
    short_en: str = ""
    short_fr: str = ""
    domain: str | None = None
    places: tuple[str, ...] = ()
    row: Row | None = None

    def title(self, lang: Lang) -> str:
        return self.en if lang == "en" else self.fr

    def short(self, lang: Lang) -> str:
        label = self.short_en if lang == "en" else self.short_fr
        return label or self.title(lang)


LEVELS: dict[Level, tuple[str, str]] = {
    "national": ("Federal and national", "Fédéral et national"),
    "international": ("International comparators", "Comparateurs internationaux"),
    "provincial": ("Provincial", "Provincial"),
    "municipal": ("Municipal", "Municipal"),
    "catalogue": ("Open-data catalogues", "Catalogues de données ouvertes"),
    "utility": ("Planning and code", "Planification et code"),
}

DOMAINS: dict[str, tuple[str, str]] = {
    "statistics": ("Statistics and census", "Statistiques et recensement"),
    "money": ("Money, prices and public finance", "Monnaie, prix et finances publiques"),
    "housing": ("Housing", "Logement"),
    "health": ("Health", "Santé"),
    "environment": ("Environment and hazards", "Environnement et risques naturels"),
    "energy": ("Energy and mining", "Énergie et mines"),
    "business": ("Business, IP and competition", "Entreprises, PI et concurrence"),
    "immigration": ("Immigration", "Immigration"),
    "government": ("Parliament, law and elections", "Parlement, droit et élections"),
    "transport": ("Transport and safety", "Transport et sécurité"),
    "geography": ("Geography", "Géographie"),
    "agriculture": ("Agriculture and food", "Agriculture et alimentation"),
}

# One entry per modules/<key>/ directory. tests/test_site.py keeps this in
# sync with the directory listing.
SOURCES: dict[str, Source] = {
    "ab_economic": Source(
        "Alberta Economic Dashboard",
        "Tableau de bord économique de l'Alberta",
        "provincial",
        places=("AB",),
        row="provincial_agency",
    ),
    "ab_opendata": Source(
        "Open Alberta files",
        "Fichiers d'Open Alberta",
        "provincial",
        "Open Alberta",
        "Open Alberta",
        places=("AB",),
        # No row: these tools read the same publisher as the Open Alberta CKAN
        # portal, which already has one; a second row listed it twice and
        # counted it twice (an outside review caught it, 2026-11-09).
    ),
    "ab_wildfire": Source(
        "Alberta Wildfire: live status",
        "Alberta Wildfire : état des feux en direct",
        "provincial",
        "Alberta Wildfire",
        "Alberta Wildfire",
        places=("AB",),
        row="provincial_agency",
        domain="environment",
    ),
    "aer": Source(
        "Alberta Energy Regulator",
        "Alberta Energy Regulator",
        "provincial",
        "AER",
        "AER",
        places=("AB",),
        row="provincial_agency",
    ),
    "answer_check": Source("Answer check", "Vérification de réponse", "utility"),
    "arcgis_hub": Source("ArcGIS Hub portals", "Portails ArcGIS Hub", "catalogue", "ArcGIS Hub"),
    "bc_environment": Source(
        "BC Ministry of Environment: air quality, snow, groundwater and streamflow",
        "Ministère de l'Environnement de la C.-B. : qualité de l'air, neige, eaux "
        "souterraines et débits",
        "provincial",
        "BC Environment",
        "Environnement C.-B.",
        domain="environment",
        places=("BC",),
        row="provincial_agency",
    ),
    "bc_lobbyists": Source(
        "BC Registrar of Lobbyists: registrations and activity reports",
        "Registraire des lobbyistes de la C.-B. : inscriptions et rapports d'activité",
        "provincial",
        "BC Registrar of Lobbyists",
        "Registraire des lobbyistes (C.-B.)",
        domain="government",
        places=("BC",),
        row="provincial_agency",
    ),
    "bc_stats": Source(
        "BC Stats Excel tables",
        "Tableaux Excel de BC Stats",
        "provincial",
        "BC Stats",
        "BC Stats",
        places=("BC",),
        row="provincial_agency",
    ),
    "bcer": Source(
        "BC Energy Regulator: wells, production and drilling files",
        "BC Energy Regulator : fichiers sur les puits, la production et le forage",
        "provincial",
        "BCER",
        "BCER",
        domain="energy",
        places=("BC",),
        row="provincial_agency",
    ),
    "bcgw": Source(
        "BC Geographic Warehouse",
        "Entrepôt géographique de la C.-B.",
        "provincial",
        "BCGW",
        "BCGW",
        places=("BC",),
        row="provincial_agency",
    ),
    "boc": Source("Bank of Canada", "Banque du Canada", "national", domain="money"),
    "borealis": Source(
        "Borealis: Beyond 20/20 tables and ODESI",
        "Borealis : tableaux Beyond 20/20 et ODESI",
        "national",
        "Borealis",
        "Borealis",
        domain="statistics",
    ),
    "cpi": Source(
        "Household inflation estimates", "Estimations d'inflation des ménages", "utility"
    ),
    "city": Source("City profiles and comparisons", "Profils et comparaisons de villes", "utility"),
    "calc": Source("Calculations across series", "Calculs entre séries", "utility"),
    "calgary": Source(
        "City of Calgary: building permits and community populations",
        "Ville de Calgary : permis de construire et population des quartiers",
        "municipal",
        "City of Calgary",
        "Ville de Calgary",
        places=("AB",),
        row="municipal_feed",
    ),
    "cbsa": Source(
        "Canada Border Services Agency: border wait times",
        "Agence des services frontaliers du Canada : temps d'attente à la frontière",
        "national",
        "CBSA",
        "ASFC",
        domain="transport",
    ),
    "cbsa_tariff": Source(
        "Canada Border Services Agency: Customs Tariff",
        "Agence des services frontaliers du Canada : Tarif des douanes",
        "national",
        "Customs Tariff",
        "Tarif des douanes",
        domain="business",
    ),
    "cdc": Source(
        "Canadian Dairy Commission",
        "Commission canadienne du lait",
        "national",
        "CDC",
        "CCL",
        domain="agriculture",
    ),
    "cer": Source(
        "Canada Energy Regulator",
        "Régie de l'énergie du Canada",
        "national",
        "CER",
        "Régie de l'énergie",
        domain="energy",
    ),
    "cfia": Source(
        "Canadian Food Inspection Agency",
        "Agence canadienne d'inspection des aliments",
        "national",
        "CFIA",
        "ACIA",
        domain="agriculture",
    ),
    "cgc": Source(
        "Canadian Grain Commission",
        "Commission canadienne des grains",
        "national",
        "CGC",
        "CCG",
        domain="agriculture",
    ),
    "cihi": Source(
        "Canadian Institute for Health Information",
        "Institut canadien d'information sur la santé",
        "national",
        "CIHI",
        "ICIS",
        domain="health",
    ),
    "ckan": Source("CKAN catalogues", "Catalogues CKAN", "catalogue", "CKAN", "CKAN"),
    "cmhc": Source(
        "Canada Mortgage and Housing Corporation",
        "Société canadienne d'hypothèques et de logement",
        "national",
        "CMHC",
        "SCHL",
        domain="housing",
    ),
    "competition_bureau": Source(
        "Competition Bureau: merger reviews",
        "Bureau de la concurrence : examens de fusions",
        "national",
        "Competition Bureau",
        "Bureau de la concurrence",
        domain="business",
    ),
    "cra_charities": Source(
        "CRA registered charities",
        "Organismes de bienfaisance enregistrés de l'ARC",
        "national",
        "CRA charities",
        "ARC : bienfaisance",
        domain="business",
    ),
    "cra_digital_economy_registry": Source(
        "CRA digital economy registry",
        "Registre de l'économie numérique de l'ARC",
        "national",
        "CRA digital economy",
        "ARC : économie numérique",
        domain="business",
    ),
    "cra_tax_stats": Source(
        "CRA individual income tax statistics",
        "Statistiques de l'impôt des particuliers de l'ARC",
        "national",
        "CRA tax statistics",
        "ARC : statistiques fiscales",
        domain="statistics",
    ),
    "crea": Source(
        "The Canadian Real Estate Association: MLS® Home Price Index links",
        "L'Association canadienne de l'immeuble : liens vers l'IPP MLS®",
        "national",
        "CREA",
        "ACI",
        domain="housing",
    ),
    "data_search": Source("Data search", "Recherche de données", "utility"),
    "docs": Source("Server documentation", "Documentation du serveur", "utility"),
    "dfo_iwls": Source(
        "Fisheries and Oceans Canada: tides and water levels",
        "Pêches et Océans Canada : marées et niveaux d'eau",
        "national",
        "DFO tides",
        "Marées du MPO",
        domain="environment",
    ),
    "dfo_landings": Source(
        "Fisheries and Oceans Canada: commercial fisheries landings",
        "Pêches et Océans Canada : débarquements des pêches commerciales",
        "national",
        "DFO landings",
        "Débarquements du MPO",
        domain="agriculture",
    ),
    "minimum_wage": Source(
        "Employment and Social Development Canada: minimum wage since 1965",
        "Emploi et Développement social Canada : salaire minimum depuis 1965",
        "national",
        "Minimum wage",
        "Salaire minimum",
        domain="statistics",
    ),
    "earthquakes": Source("Earthquakes Canada", "Séismes Canada", "national", domain="environment"),
    "eccc": Source(
        "Environment and Climate Change Canada",
        "Environnement et Changement climatique Canada",
        "national",
        "ECCC",
        "ECCC",
        domain="environment",
    ),
    "drivebc": Source(
        "DriveBC: road events on BC highways",
        "DriveBC : événements routiers sur les routes de la C.-B.",
        "provincial",
        "DriveBC",
        "DriveBC",
        places=("BC",),
        row="provincial_agency",
        domain="transport",
    ),
    "eccc_datamart": Source(
        "ECCC Data Catalogue files (NPRI, GHGRP, NAPS)",
        "Fichiers du Catalogue de données d'ECCC (INRP, PDGES, SNPA)",
        "national",
        "ECCC Data Catalogue",
        "Catalogue de données d'ECCC",
        domain="environment",
    ),
    "electricity": Source(
        "Electricity: Ontario (IESO), Quebec (Hydro-Québec) and Alberta (AESO)",
        "Électricité : Ontario (SIERE), Québec (Hydro-Québec) et Alberta (AESO)",
        "provincial",
        "IESO, Hydro-Québec, AESO",
        "SIERE, Hydro-Québec, AESO",
        places=("ON", "QC", "AB"),
        row="provincial_agency",
    ),
    "elections_results": Source(
        "Elections Canada: federal general election results",
        "Élections Canada : résultats des élections générales fédérales",
        "national",
        "Elections Canada (historical results)",
        "Élections Canada (résultats historiques)",
        domain="government",
    ),
    "elections_provincial": Source(
        "Provincial general election results: Quebec, Alberta, British Columbia, Saskatchewan, "
        "Manitoba",
        "Résultats des élections générales provinciales : Québec, Alberta, "
        "Colombie-Britannique, Saskatchewan, Manitoba",
        "provincial",
        "Elections Quebec, Elections Alberta, Elections BC, Elections Saskatchewan, "
        "Elections Manitoba",
        "Élections Québec, Elections Alberta, Elections BC, Elections Saskatchewan, "
        "Élections Manitoba",
        places=("QC", "AB", "BC", "SK", "MB"),
        row="provincial_agency",
    ),
    "elections_financial_returns": Source(
        "Elections Canada: candidate financial returns",
        "Élections Canada : rapports financiers des candidats",
        "national",
        "Elections Canada",
        "Élections Canada",
        domain="government",
    ),
    "epcor": Source(
        "EPCOR water quality, Edmonton",
        "Qualité de l'eau d'EPCOR, Edmonton",
        "municipal",
        "EPCOR",
        "EPCOR",
        places=("AB",),
        row="municipal_feed",
    ),
    "eps": Source(
        "Edmonton Police Service",
        "Service de police d'Edmonton",
        "municipal",
        "Edmonton police",
        "Police d'Edmonton",
        places=("AB",),
        row="municipal_feed",
    ),
    "ets": Source(
        "Edmonton Transit Service",
        "Edmonton Transit Service",
        "municipal",
        "Edmonton transit",
        "Transport d'Edmonton",
        places=("AB",),
        row="municipal_feed",
    ),
    "toronto": Source(
        "City of Toronto open data",
        "Données ouvertes de la Ville de Toronto",
        "municipal",
        "Toronto open data",
        "Données ouvertes de Toronto",
        places=("ON",),
        # No row: open.toronto.ca already has one as a CKAN portal (see
        # ab_opendata above).
    ),
    "bc_transit": Source(
        "BC Transit real-time",
        "BC Transit en temps réel",
        "municipal",
        "BC Transit real-time",
        "BC Transit en temps réel",
        places=("BC",),
        row="municipal_feed",
    ),
    "transit": Source(
        "Transit schedules (static GTFS)",
        "Horaires de transport en commun (GTFS statique)",
        "municipal",
        "Transit schedules",
        "Horaires de transport",
        places=("ON", "QC", "AB", "BC", "SK", "MB", "NB", "NS", "PE", "NL", "YT", "NT"),
        row="municipal_feed",
    ),
    "fcac": Source(
        "Financial Consumer Agency of Canada: comparison tools",
        "Agence de la consommation en matière financière du Canada : outils de comparaison",
        "national",
        "FCAC",
        "ACFC",
        domain="money",
    ),
    "feedback": Source("Bug reports", "Signalement de bogues", "utility"),
    "finance_canada": Source(
        "Department of Finance Canada",
        "Ministère des Finances Canada",
        "national",
        "Finance Canada",
        "Finances Canada",
        domain="money",
    ),
    "gazette": Source("Canada Gazette", "Gazette du Canada", "national", domain="government"),
    "gc_infobase": Source("GC InfoBase", "InfoBase du GC", "national", domain="money"),
    "proactive_disclosure": Source(
        "Proactive disclosure: contracts, grants, travel, access requests and ministers' notes",
        "Divulgation proactive : contrats, subventions, voyages, demandes d'accès et notes aux ministres",
        "national",
        "Proactive disclosure",
        "Divulgation proactive",
        domain="money",
    ),
    "ircc": Source(
        "Immigration, Refugees and Citizenship Canada",
        "Immigration, Réfugiés et Citoyenneté Canada",
        "national",
        "IRCC",
        "IRCC",
        domain="immigration",
    ),
    "jobbank": Source(
        "Job Bank wages (ESDC)",
        "Salaires du Guichet-Emplois (EDSC)",
        "national",
        "Job Bank",
        "Guichet-Emplois",
        domain="statistics",
    ),
    "ised": Source(
        "Innovation, Science and Economic Development Canada",
        "Innovation, Sciences et Développement économique Canada",
        "national",
        "ISED",
        "ISDE",
        domain="business",
    ),
    "isq": Source(
        "Institut de la statistique du Québec",
        "Institut de la statistique du Québec",
        "provincial",
        "ISQ",
        "ISQ",
        places=("QC",),
        row="provincial_agency",
    ),
    "nl_stats": Source(
        "Newfoundland and Labrador Statistics Agency",
        "Agence de la statistique de Terre-Neuve-et-Labrador",
        "provincial",
        "NL Statistics",
        "Statistique T.-N.-L.",
        places=("NL",),
        row="provincial_agency",
    ),
    "bis": Source(
        "Bank for International Settlements statistics (Canada and peers)",
        "Statistiques de la Banque des règlements internationaux (Canada et pays comparables)",
        "international",
        "BIS statistics",
        "Statistiques de la BRI",
        domain="statistics",
    ),
    "oecd": Source(
        "OECD Data Explorer statistics (Canada and peers)",
        "Statistiques de l'Explorateur de données de l'OCDE (Canada et pays comparables)",
        "international",
        "OECD statistics",
        "Statistiques de l'OCDE",
        domain="statistics",
    ),
    "worldbank": Source(
        "World Bank World Development Indicators (Canada and peers)",
        "Indicateurs du développement dans le monde de la Banque mondiale (Canada et pays comparables)",
        "international",
        "World Bank WDI",
        "Banque mondiale (WDI)",
        domain="statistics",
    ),
    "ilo": Source(
        "ILOSTAT labour statistics (Canada and peers)",
        "Statistiques du travail d'ILOSTAT (Canada et pays comparables)",
        "international",
        "ILOSTAT (International Labour Organization)",
        "ILOSTAT (Organisation internationale du Travail)",
        domain="statistics",
    ),
    "abs": Source(
        "Australian Bureau of Statistics (Australian comparators)",
        "Australian Bureau of Statistics (points de comparaison australiens)",
        "international",
        "ABS (Australia)",
        "ABS (Australie)",
        domain="statistics",
    ),
    "imf": Source(
        "International Monetary Fund (Canada and peers; a separate publisher from Statistics "
        "Canada)",
        "Fonds monétaire international (Canada et pays comparables ; un éditeur distinct de "
        "Statistique Canada)",
        "international",
        "IMF",
        "FMI",
        domain="statistics",
    ),
    "ons": Source(
        "UK Office for National Statistics (UK comparators)",
        "Office for National Statistics du Royaume-Uni (points de comparaison britanniques)",
        "international",
        "ONS (United Kingdom)",
        "ONS (Royaume-Uni)",
        domain="statistics",
    ),
    "eurostat": Source(
        "Eurostat (EU, euro area and member states, as comparators)",
        "Eurostat (UE, zone euro et États membres, comme points de comparaison)",
        "international",
        "Eurostat",
        "Eurostat",
        domain="statistics",
    ),
    "fed": Source(
        "US Federal Reserve Board statistical releases (US comparators)",
        "Publications statistiques de la Réserve fédérale des États-Unis (comparaisons avec les "
        "États-Unis)",
        "international",
        "Federal Reserve",
        "Réserve fédérale",
        domain="statistics",
    ),
    "ecb": Source(
        "European Central Bank Data Portal (euro area comparators)",
        "Portail de données de la Banque centrale européenne (comparaisons avec la zone euro)",
        "international",
        "ECB",
        "BCE",
        domain="statistics",
    ),
    "nwt_stats": Source(
        "NWT Bureau of Statistics",
        "Bureau de la statistique des Territoires du Nord-Ouest",
        "provincial",
        "NWT Statistics",
        "Statistique T.N.-O.",
        places=("NT",),
        row="provincial_agency",
    ),
    "ourcommons": Source(
        "House of Commons open data",
        "Données ouvertes de la Chambre des communes",
        "national",
        "House of Commons",
        "Chambre des communes",
        domain="government",
    ),
    "nl_opendata": Source(
        "Open Data Newfoundland and Labrador",
        "Données ouvertes de Terre-Neuve-et-Labrador",
        "catalogue",
        "Open Data NL",
        "Données ouvertes T.-N.-L.",
        places=("NL",),
        row="provincial_catalogue",
    ),
    "oeb": Source(
        "Ontario Energy Board",
        "Commission de l'énergie de l'Ontario",
        "provincial",
        "OEB",
        "CEO",
        places=("ON",),
        row="provincial_agency",
    ),
    "on_finance": Source(
        "Ontario Ministry of Finance population projections",
        "Projections démographiques du ministère des Finances de l'Ontario",
        "provincial",
        "Ontario Finance",
        "Finances Ontario",
        places=("ON",),
        row="provincial_agency",
    ),
    "mb_stats": Source(
        "Manitoba Bureau of Statistics",
        "Bureau des statistiques du Manitoba",
        "provincial",
        "MB Statistics",
        "Statistique Manitoba",
        places=("MB",),
        row="provincial_agency",
    ),
    "sk_stats": Source(
        "Saskatchewan Bureau of Statistics",
        "Bureau de la statistique de la Saskatchewan",
        "provincial",
        "SK Statistics",
        "Statistique Saskatchewan",
        places=("SK",),
        row="provincial_agency",
    ),
    "on_fir": Source(
        "Ontario Financial Information Return (municipal finances)",
        "Rapport d'information financière de l'Ontario (finances municipales)",
        "provincial",
        "Ontario FIR",
        "RIF de l'Ontario",
        places=("ON",),
        row="provincial_agency",
    ),
    "nrcan_energy_use": Source(
        "Natural Resources Canada: energy use",
        "Ressources naturelles Canada : consommation d'énergie",
        "national",
        "NRCan energy use",
        "RNCan énergie",
        domain="energy",
    ),
    "nrcan_fuel_prices": Source(
        "Natural Resources Canada: retail fuel prices by city",
        "Ressources naturelles Canada : prix de détail des carburants par ville",
        "national",
        "NRCan fuel prices",
        "RNCan carburants",
        domain="energy",
    ),
    "nrcan_geo": Source(
        "Natural Resources Canada: geolocation and place names",
        "Ressources naturelles Canada : géolocalisation et toponymes",
        "national",
        "NRCan places",
        "RNCan toponymes",
        domain="geography",
    ),
    "cwfis": Source(
        "Natural Resources Canada: wildland fire information (CWFIS)",
        "Ressources naturelles Canada : information sur les feux de végétation (SCIF)",
        "national",
        "NRCan wildfires",
        "RNCan feux de végétation",
        domain="environment",
    ),
    "nfd": Source(
        "National Forestry Database (CCFM)",
        "Base nationale de données forestières (CCMF)",
        "national",
        "National Forestry Database",
        "Base nationale de données forestières",
        domain="environment",
    ),
    "isc": Source(
        "Indigenous Services Canada and CIRNAC: First Nations and drinking water advisories",
        "Services aux Autochtones Canada et RCAANC : Premières Nations et avis sur l'eau potable",
        "national",
        "ISC First Nations",
        "SAC Premières Nations",
        domain="statistics",
    ),
    "nrcan_minerals": Source(
        "Natural Resources Canada: mineral production",
        "Ressources naturelles Canada : production minérale",
        "national",
        "NRCan minerals",
        "RNCan minéraux",
        domain="energy",
    ),
    "opendatasoft_vancouver": Source(
        "City of Vancouver Open Data",
        "Données ouvertes de la Ville de Vancouver",
        "catalogue",
        "Vancouver",
        "Vancouver",
        places=("BC",),
        row="municipal_catalogue",
    ),
    "health_products": Source(
        "Health Canada: drugs, natural health products, medical devices and adverse reactions",
        "Santé Canada : médicaments, produits de santé naturels, instruments médicaux et "
        "effets indésirables",
        "national",
        "Health Canada",
        "Santé Canada",
        domain="health",
    ),
    "pbo": Source(
        "Parliamentary Budget Officer",
        "Directeur parlementaire du budget",
        "national",
        "PBO",
        "DPB",
        domain="money",
    ),
    "pmra": Source(
        "Health Canada Pest Management Regulatory Agency: pesticide registry",
        "Agence de réglementation de la lutte antiparasitaire de Santé Canada : "
        "registre des pesticides",
        "national",
        "PMRA",
        "ARLA",
        domain="health",
    ),
    "telecom_prices": Source(
        "CRTC: mobile and Internet plan prices and telecom markets",
        "CRTC : prix des forfaits mobiles et Internet et marchés des télécommunications",
        "national",
        "CRTC telecom prices",
        "CRTC prix des télécoms",
        domain="business",
    ),
    "osfi": Source(
        "Office of the Superintendent of Financial Institutions",
        "Bureau du surintendant des institutions financières",
        "national",
        "OSFI",
        "BSIF",
        domain="money",
    ),
    "pmprb": Source(
        "Patented Medicine Prices Review Board",
        "Conseil d'examen du prix des médicaments brevetés",
        "national",
        "PMPRB",
        "CEPMB",
        domain="health",
    ),
    "phac_infobase": Source(
        "Public Health Agency of Canada: Health Infobase",
        "Agence de la santé publique du Canada : Infobase de la santé",
        "national",
        "PHAC Health Infobase",
        "Infobase de la santé (ASPC)",
        domain="health",
    ),
    "planner": Source("Query planner", "Planificateur de requêtes", "utility"),
    "recalls": Source(
        "Recalls and safety alerts",
        "Rappels et avis de sécurité",
        "national",
        "Recalls",
        "Rappels",
        domain="health",
    ),
    "represent": Source(
        "Elected officials and districts, via Open North Represent",
        "Élus et circonscriptions, par Open North Represent",
        "national",
        "Represent",
        "Represent",
        domain="government",
    ),
    "reproduce": Source("Reproduction code", "Code de reproduction", "utility"),
    "senate": Source(
        "Senate of Canada votes",
        "Votes du Sénat du Canada",
        "national",
        "Senate",
        "Sénat",
        domain="government",
    ),
    "socrata": Source("Socrata portals", "Portails Socrata", "catalogue", "Socrata", "Socrata"),
    "statcan": Source(
        "Statistics Canada",
        "Statistique Canada",
        "national",
        "StatCan",
        "StatCan",
        domain="statistics",
    ),
    "tc_recalls": Source(
        "Transport Canada: vehicle recalls",
        "Transports Canada : rappels de véhicules",
        "national",
        "Transport Canada",
        "Transports Canada",
        domain="transport",
    ),
    "tc_cadors": Source(
        "Transport Canada: civil aviation occurrence reports (CADORS)",
        "Transports Canada : comptes rendus d'événements de l'aviation civile (SIRAC)",
        "national",
        "CADORS",
        "SIRAC",
        domain="transport",
    ),
    "transit_rt": Source(
        "Transit in real time (GTFS-RT): delays, alerts and vehicle positions",
        "Transport en commun en temps réel (GTFS-RT) : retards, alertes et positions",
        "municipal",
        "Real-time transit",
        "Transport en temps réel",
        places=("AB", "ON", "NS"),
        row="municipal_feed",
    ),
    "public_accounts": Source(
        "Public Accounts of Canada: transfer payments by recipient",
        "Comptes publics du Canada : paiements de transfert par bénéficiaire",
        "national",
        "Public Accounts",
        "Comptes publics",
        domain="money",
    ),
    "gac_aid": Source(
        "Global Affairs Canada: international assistance (IATI)",
        "Affaires mondiales Canada : aide internationale (IITA)",
        "national",
        "International assistance",
        "Aide internationale",
        domain="money",
    ),
    "gac_sanctions": Source(
        "Global Affairs Canada: autonomous sanctions list",
        "Affaires mondiales Canada : liste des sanctions autonomes",
        "national",
        "Sanctions list",
        "Liste des sanctions",
        domain="government",
    ),
    "irb": Source(
        "Immigration and Refugee Board: refugee claim outcomes",
        "Commission de l'immigration et du statut de réfugié : issue des demandes d'asile",
        "national",
        "IRB",
        "CISR",
        domain="immigration",
    ),
    "petrinex": Source(
        "Petrinex: Alberta and Saskatchewan oil and gas volumes",
        "Petrinex : volumes de pétrole et de gaz de l'Alberta et de la Saskatchewan",
        "provincial",
        "Petrinex",
        "Petrinex",
        domain="energy",
        places=("AB", "SK"),
        row="provincial_agency",
    ),
    "research_awards": Source(
        "Research grants and awards: NSERC, SSHRC and CIHR",
        "Subventions et bourses de recherche : CRSNG, CRSH et IRSC",
        "national",
        "Research awards",
        "Subventions de recherche",
        domain="money",
    ),
    "salary_disclosure": Source(
        "Public-sector salary disclosures: BC, Alberta and Ontario's sunshine list",
        "Divulgation des salaires du secteur public : C.-B., Alberta et liste ontarienne",
        "provincial",
        "Public-sector salaries",
        "Salaires du secteur public",
        domain="money",
        places=("BC", "AB", "ON"),
        row="provincial_agency",
    ),
    "who": Source(
        "World Health Organization Global Health Observatory (Canada and peers)",
        "Observatoire mondial de la santé de l'OMS (Canada et pays comparables)",
        "international",
        "WHO health statistics",
        "Statistiques de l'OMS",
        domain="health",
    ),
    "gleif": Source(
        "Legal Entity Identifiers of Canadian companies, with parents and subsidiaries (GLEIF data)",
        "Identifiants d'entité juridique des sociétés canadiennes, sociétés mères et filiales "
        "(données de la GLEIF)",
        "international",
        "Company identifiers (LEI)",
        "Identifiants de sociétés (LEI)",
        domain="business",
    ),
    "us_register": Source(
        "US Federal Register (US proclamations, orders and notices on trade)",
        "Federal Register des États-Unis (proclamations, décrets et avis américains sur le "
        "commerce)",
        "international",
        "US Federal Register",
        "Federal Register (États-Unis)",
        domain="government",
    ),
}

# Sub-API folders (modules/<key>/<family>/tools.py), keyed "<key>/<family>".
# Tools in a module's own tools.py belong to the "<key>/" entry.
FAMILIES: dict[str, tuple[str, str]] = {
    "cihi/": ("Indicator Library", "Répertoire des indicateurs"),
    "cihi/workforce": (
        "Health workforce data tables",
        "Tableaux de données sur la main-d'œuvre de la santé",
    ),
    "cmhc/": (
        "Housing Market Information Portal",
        "Portail de l'information sur le marché de l'habitation",
    ),
    "cmhc/data_tables": ("Data tables (Excel)", "Tableaux de données (Excel)"),
    "eccc/": ("Weather, water and climate observations", "Observations météo, eau et climat"),
    "eccc/coverages": ("Climate projections (gridded)", "Projections climatiques (grilles)"),
    "health_products/dpd": (
        "Drug Product Database",
        "Base de données sur les produits pharmaceutiques",
    ),
    "health_products/lnhpd": (
        "Licensed natural health products",
        "Produits de santé naturels homologués",
    ),
    "health_products/mdall": (
        "Medical device licences",
        "Homologations d'instruments médicaux",
    ),
    "health_products/vigilance": (
        "Canada Vigilance adverse reaction reports",
        "Déclarations d'effets indésirables de Canada Vigilance",
    ),
    "ircc/": ("Express Entry rounds", "Rondes d'invitations Entrée express"),
    "ircc/backlog": ("Backlog percentages", "Pourcentages d'arriéré"),
    "ircc/monthly": ("Monthly IRCC Updates", "Mises à jour mensuelles d'IRCC"),
    "ircc/processing": ("Processing times", "Délais de traitement"),
    "ised/cipo": ("Trademarks (CIPO)", "Marques de commerce (OPIC)"),
    "ised/clean_growth": ("Clean technology investment", "Investissements en technologies propres"),
    "ised/corporations": ("Federal corporations", "Sociétés fédérales"),
    "ised/ip_horizons": ("Patents and IP bulk data", "Brevets et données de PI"),
    "ised/spectrum": ("Spectrum licences", "Licences de spectre"),
    "statcan/access": (
        "Which StatCan services answer scripts",
        "Services de StatCan qui répondent aux scripts",
    ),
    "statcan/cimt": ("Merchandise trade by commodity", "Commerce de marchandises par produit"),
    "statcan/census_profile": ("2021 Census Profile", "Profil du recensement de 2021"),
    "statcan/census_profile_archive": (
        "Census Profile bulk download links, 2001-2016",
        "Liens de téléchargement des profils du recensement, 2001-2016",
    ),
    "statcan/daily": (
        "The Daily and the release calendar",
        "Le Quotidien et le calendrier des diffusions",
    ),
    "statcan/delta": (
        "Delta files: daily bulk updates",
        "Fichiers delta : mises à jour quotidiennes",
    ),
    "statcan/geo": (
        "Geography: census boundaries, road network and map layers",
        "Géographie : limites du recensement, réseau routier et couches cartographiques",
    ),
    "statcan/geosuite": (
        "Census GeoSuite: geography tables 1996-2021",
        "GéoSuite du recensement : tables géographiques 1996-2021",
    ),
    "statcan/indicators": ("Indicators", "Indicateurs"),
    "statcan/lode": (
        "Open databases (LODE): facilities, buildings, addresses",
        "Bases de données ouvertes (ECDO) : installations, immeubles, adresses",
    ),
    "statcan/ownership": (
        "Inter-corporate ownership: parents, subsidiaries and foreign control",
        "Liens de parenté entre sociétés : sociétés mères, filiales et contrôle étranger",
    ),
    "statcan/pumf": (
        "Public use microdata files (PUMF)",
        "Fichiers de microdonnées à grande diffusion (FMGD)",
    ),
    "statcan/concepts": (
        "Standard definitions: variables, classifications and units",
        "Définitions normalisées : variables, classifications et unités",
    ),
    "statcan/rdaas": ("Classifications and concordances", "Classifications et concordances"),
    "statcan/reference": ("Definitions, methods and analysis", "Définitions, méthodes et analyses"),
    "statcan/sdg": ("Sustainable Development Goals", "Objectifs de développement durable"),
    "statcan/sdmx": ("SDMX API: filtered series", "API SDMX : séries filtrées"),
    "statcan/sdmx_spaces": (
        "SDMX spaces: energy information and shared data",
        "Espaces SDMX : information sur l'énergie et données partagées",
    ),
    "statcan/surveys": (
        "Surveys, metadata and microdata holdings (RDC, RTRA)",
        "Enquêtes, métadonnées et fonds de microdonnées (CDR, ATR)",
    ),
    "statcan/wds": (
        "Web Data Service: tables and vectors",
        "Service de données Web : tableaux et vecteurs",
    ),
}

# Provinces and territories in Standard Geographical Classification order.
PLACES: dict[str, tuple[str, str, str]] = {
    "NL": ("10", "Newfoundland and Labrador", "Terre-Neuve-et-Labrador"),
    "PE": ("11", "Prince Edward Island", "Île-du-Prince-Édouard"),
    "NS": ("12", "Nova Scotia", "Nouvelle-Écosse"),
    "NB": ("13", "New Brunswick", "Nouveau-Brunswick"),
    "QC": ("24", "Quebec", "Québec"),
    "ON": ("35", "Ontario", "Ontario"),
    "MB": ("46", "Manitoba", "Manitoba"),
    "SK": ("47", "Saskatchewan", "Saskatchewan"),
    "AB": ("48", "Alberta", "Alberta"),
    "BC": ("59", "British Columbia", "Colombie-Britannique"),
    "YT": ("60", "Yukon", "Yukon"),
    "NT": ("61", "Northwest Territories", "Territoires du Nord-Ouest"),
    "NU": ("62", "Nunavut", "Nunavut"),
}

PortalLevel = Literal["national", "provincial", "municipal"]
_P: PortalLevel = "provincial"
_M: PortalLevel = "municipal"

# Every portal key of the three catalogue families: (province, level).
PORTAL_PLACES: dict[str, dict[str, tuple[str, PortalLevel]]] = {
    "ckan": {
        "federal": ("", "national"),
        "on": ("ON", _P),
        "bc": ("BC", _P),
        "ab": ("AB", _P),
        "qc": ("QC", _P),
        "nt": ("NT", _P),
        "montreal": ("QC", _M),
        "toronto": ("ON", _M),
        "regina": ("SK", _M),
        "niagara": ("ON", _M),
    },
    "arcgis_hub": {
        "mb": ("MB", _P),
        "sk": ("SK", _P),
        "pe": ("PE", _P),
        "nl_geohub": ("NL", _P),
        "nl_water": ("NL", _P),
        "prince_edward_county": ("ON", _M),
        "alberta_geological_survey": ("AB", _P),
        "london": ("ON", _M),
        "kitchener": ("ON", _M),
        "windsor": ("ON", _M),
        "ottawa": ("ON", _M),
        "mississauga": ("ON", _M),
        "peel": ("ON", _M),
        "durham": ("ON", _M),
        "waterloo_region": ("ON", _M),
        "waterloo": ("ON", _M),
        "york": ("ON", _M),
        "markham": ("ON", _M),
        "newmarket": ("ON", _M),
        "aurora": ("ON", _M),
        "saskatoon": ("SK", _M),
        "victoria": ("BC", _M),
        "surrey": ("BC", _M),
        "metro_vancouver": ("BC", _M),
        "halifax": ("NS", _M),
        "medicine_hat": ("AB", _M),
        "grande_prairie": ("AB", _M),
        "grande_prairie_county": ("AB", _M),
        "st_albert": ("AB", _M),
        "lethbridge": ("AB", _M),
        "airdrie": ("AB", _M),
        "strathcona_county": ("AB", _M),
        "parkland_county": ("AB", _M),
        "sturgeon_county": ("AB", _M),
        "emrb": ("AB", _M),
        "red_deer": ("AB", _M),
        "cochrane": ("AB", _M),
        "okotoks": ("AB", _M),
        "oakville": ("ON", _M),
        "burlington": ("ON", _M),
        "milton": ("ON", _M),
        "brampton": ("ON", _M),
        "kingston": ("ON", _M),
        "kelowna": ("BC", _M),
        "barrie": ("ON", _M),
        "burnaby": ("BC", _M),
        "fredericton": ("NB", _M),
        "greater_sudbury": ("ON", _M),
        "guelph": ("ON", _M),
        "moncton": ("NB", _M),
        "abbotsford": ("BC", _M),
        "whitby": ("ON", _M),
        "oshawa": ("ON", _M),
        "niagara_falls": ("ON", _M),
        "niagara_region": ("ON", _M),
        "st_catharines": ("ON", _M),
        "thunder_bay": ("ON", _M),
        "peterborough": ("ON", _M),
        "coquitlam": ("BC", _M),
        "saanich": ("BC", _M),
        "kamloops": ("BC", _M),
        "prince_george": ("BC", _M),
        "delta": ("BC", _M),
        "yellowknife": ("NT", _M),
        "cambridge": ("ON", _M),
        "maple_ridge": ("BC", _M),
        "pickering": ("ON", _M),
        "sarnia": ("ON", _M),
        "saint_john": ("NB", _M),
        "port_moody": ("BC", _M),
        "white_rock": ("BC", _M),
        "penticton": ("BC", _M),
        "new_westminster": ("BC", _M),
        "nanaimo": ("BC", _M),
        "orangeville": ("ON", _M),
        "canmore": ("AB", _M),
        "ntgs": ("NT", _P),
        "ntgs_datahub": ("NT", _P),
        "bc_energy_regulator": ("BC", _P),
        "toronto_police": ("ON", _M),
        "ottawa_police": ("ON", _M),
        "conservation_halton": ("ON", _M),
        "credit_valley": ("ON", _M),
        "npca": ("ON", _M),
        "hamilton_conservation": ("ON", _M),
        "cloca": ("ON", _M),
        "quinte_conservation": ("ON", _M),
        "ontario_geohub": ("ON", _P),
        "parks_canada": ("", "national"),
    },
    "socrata": {
        "ns": ("NS", _P),
        "nb": ("NB", _P),
        "calgary": ("AB", _M),
        "edmonton": ("AB", _M),
        "winnipeg": ("MB", _M),
        # A United States portal kept for cross-border comparison: no Canadian place.
        "bts": ("", "national"),
    },
}

ROWS: dict[Row, tuple[str, str]] = {
    "provincial_catalogue": (
        "Provincial and territorial catalogues",
        "Catalogues provinciaux et territoriaux",
    ),
    "provincial_agency": ("Provincial agencies", "Organismes provinciaux"),
    "municipal_catalogue": ("City and regional catalogues", "Catalogues municipaux et régionaux"),
    "municipal_feed": ("City data feeds", "Flux de données municipaux"),
}

# Worked examples, generated by the server at build time (the planner, the
# search and reproduce_code need no network). The data call itself is a
# capture (site/_data/cases/policy_rate.json), because a build must not
# depend on an upstream.
PLAN_QUESTION: dict[Lang, str] = {
    "en": "How have rents and interest rates moved in Calgary since 2020?",
    "fr": "Comment les loyers et les taux d'intérêt ont-ils évolué à Calgary depuis 2020?",
}
SEARCH_EXAMPLE: dict[Lang, str] = {
    "en": "Bank of Canada policy rate",
    "fr": "taux directeur de la Banque du Canada",
}
# Checked against search_tools on 2026-10-04: each one's top results are on topic.
SEARCH_SUGGESTIONS: dict[Lang, tuple[str, ...]] = {
    "en": (
        "border wait times",
        "PUMF bootstrap weights",
        "tide times Halifax",
        "census profile income",
        "taux de chômage",
    ),
    "fr": (
        "taux de chômage",
        "poids bootstrap microdonnées",
        "ronde d'invitations entrée express",
        "superficie brûlée feux de forêt",
        "border wait times",
    ),
}


# Each page offers one query in the other language, to show both work.
SUGGESTION_LANG: dict[str, Lang] = {"taux de chômage": "fr", "border wait times": "en"}


def suggestion_buttons(lang: Lang) -> str:
    buttons = []
    for query in SEARCH_SUGGESTIONS[lang]:
        own = SUGGESTION_LANG.get(query, lang)
        mark = f' lang="{own}"' if own != lang else ""
        buttons.append(f'<button type="button" data-q="{esc(query)}"{mark}>{esc(query)}</button>')
    return " ".join(buttons)


# --------------------------------------------------------------------------
# Collect: modules, tools and their documentation, straight from the server.
# --------------------------------------------------------------------------


@dataclass
class Param:
    name: str
    type: str
    required: bool
    default: str | None


@dataclass
class ToolDoc:
    name: str
    module: str
    family: str
    summary: str
    use_for: str
    keywords: list[str]
    mots_cles: list[str]
    params: list[Param]
    searchable: str
    ids: str = ""


@dataclass
class ModuleDoc:
    key: str
    source: Source
    description: dict[Lang, str]
    tools: list[ToolDoc] = field(default_factory=list)
    resources: list[str] = field(default_factory=list)
    prompts: list[str] = field(default_factory=list)


# A docstring field runs until a blank line, the next label, or the end.
_STOP = r"(?=\n[ \t]*\n|Use for:|Keywords:|Mots-clés\s*:|\Z)"


def _field(doc: str, label: str) -> str:
    match = re.search(label + r"\s*(.*?)" + _STOP, doc, re.DOTALL)
    return " ".join(match.group(1).split()) if match else ""


def _terms(doc: str, label: str) -> list[str]:
    text = _field(doc, label).rstrip(".")
    return [term.strip() for term in text.split(",") if term.strip()]


def _schema_type(schema: Any, defs: dict[str, Any]) -> str:
    if not isinstance(schema, dict):
        return "any"
    if "$ref" in schema:
        name = str(schema["$ref"]).rsplit("/", 1)[-1]
        return _schema_type(defs[name], defs) if name in defs else name
    if "anyOf" in schema:
        parts = [_schema_type(branch, defs) for branch in schema["anyOf"]]
        return " | ".join(dict.fromkeys(parts))
    if "enum" in schema:
        return " | ".join(json.dumps(value, ensure_ascii=False) for value in schema["enum"])
    kind = schema.get("type")
    if kind == "array":
        return f"list[{_schema_type(schema.get('items', {}), defs)}]"
    if kind == "object":
        extra = schema.get("additionalProperties")
        return f"dict[str, {_schema_type(extra, defs)}]" if isinstance(extra, dict) else "dict"
    names = {
        "string": "str",
        "integer": "int",
        "number": "float",
        "boolean": "bool",
        "null": "null",
    }
    return names.get(kind, "any") if isinstance(kind, str) else "any"


def _params(schema: dict[str, Any]) -> list[Param]:
    defs = schema.get("$defs", {})
    required = set(schema.get("required", []))
    params = []
    for name, spec in schema.get("properties", {}).items():
        default = None
        if isinstance(spec, dict) and "default" in spec:
            default = json.dumps(spec["default"], ensure_ascii=False)
        params.append(Param(name, _schema_type(spec, defs), name in required, default))
    return params


def _family(tool: Tool, module_dir: Path) -> str:
    fn = getattr(tool, "fn", None)
    source_file = inspect.getsourcefile(fn) if fn is not None else None
    if source_file is None:
        return ""
    relative = Path(source_file).resolve().relative_to(module_dir.resolve())
    return relative.parent.as_posix() if relative.parent != Path(".") else ""


def _tool_doc(tool: Tool, key: str, module_dir: Path) -> ToolDoc:
    doc = inspect.cleandoc(tool.description or "")
    return ToolDoc(
        name=tool.name,
        module=key,
        family=_family(tool, module_dir),
        summary=" ".join(doc.split("\n\n", 1)[0].split()),
        use_for=_field(doc, "Use for:"),
        keywords=_terms(doc, "Keywords:"),
        mots_cles=_terms(doc, r"Mots-clés\s*:"),
        params=_params(tool.parameters or {}),
        searchable=_extract_searchable_text(tool),
        ids=identifier_kinds(tool),
    )


async def collect_modules() -> list[ModuleDoc]:
    """Every module the server registers, in the server's own order."""
    modules = []
    # The server's own folder list, so the order matches and retired modules are not counted.
    for module_dir in module_dirs():
        key = module_dir.name
        if key not in SOURCES:
            raise SystemExit(f"modules/{key}/ has no SOURCES entry in scripts/build_site.py")
        package = importlib.import_module(f"maplestats_mcp.modules.{key}")
        provider = ModuleProvider(root=module_dir)
        module = ModuleDoc(
            key=key,
            source=SOURCES[key],
            description={
                "en": getattr(package, "MODULE_DESCRIPTION", ""),
                "fr": getattr(package, "MODULE_DESCRIPTION_FR", ""),
            },
            tools=[_tool_doc(t, key, module_dir) for t in await provider.list_tools()],
            resources=[str(r.uri) for r in await provider.list_resources()],
            prompts=[p.name for p in await provider.list_prompts()],
        )
        families = list(dict.fromkeys(t.family for t in module.tools))
        if families != [""]:
            for family in families:
                if f"{key}/{family}" not in FAMILIES:
                    raise SystemExit(f"modules/{key}/{family}: add {key}/{family!r} to FAMILIES")
        modules.append(module)
    return modules


# --------------------------------------------------------------------------
# Search: the same BM25 index search_tools builds, shipped to the browser.
# --------------------------------------------------------------------------


def _search_transform() -> BM25SearchTransform:
    for transform in mcp.transforms:
        if isinstance(transform, BM25SearchTransform):
            return transform
    raise SystemExit("the server has no BM25SearchTransform; the site search cannot match it")


def always_visible() -> set[str]:
    return set(_search_transform()._always_visible)


def _catalogue_order() -> dict[str, int]:
    """Each tool's position in tool_catalogue.json, the order search_tools indexes them in."""
    path = MODULES_ROOT.parent / "tool_catalogue.json"
    catalogue = json.loads(path.read_text(encoding="utf-8"))
    names = [t["name"] for m in catalogue["modules"].values() for t in m["tools"]]
    return {name: i for i, name in enumerate(names)}


def build_index(modules: list[ModuleDoc]) -> dict[str, Any]:
    """The server's BM25 index over every searchable tool, in its order.

    search_tools indexes each tool's name, description and parameters
    (fastmcp's _extract_searchable_text) with shared/search.py's accent-
    and plural-folding tokenizer; this ships those exact tokens, so the
    browser only tokenizes the query. k1, b and the result count are read
    from the live transform rather than copied.
    """
    transform = _search_transform()
    pinned = always_visible()
    docs = [t for m in modules for t in m.tools if t.name not in pinned]
    # In the server's own order (the tool catalogue's), so ties, which the
    # identifier boosts make common, break the same way in the browser.
    order = _catalogue_order()
    docs.sort(key=lambda t: order.get(t.name, len(order)))
    postings: dict[str, list[int]] = {}
    lengths = []
    for i, tool in enumerate(docs):
        tokens = tokenize(tool.searchable)
        lengths.append(len(tokens))
        counts: dict[str, int] = {}
        for token in tokens:
            counts[token] = counts.get(token, 0) + 1
        for token, count in counts.items():
            postings.setdefault(token, []).extend((i, count))
    return {
        "k1": transform._index.k1,
        "b": transform._index.b,
        "top": transform._max_results,
        "avg": sum(lengths) / len(lengths),
        "len": lengths,
        # Every tool, the always-visible ones too, so the status line counts
        # the same total as the rest of the site ("Top 5 of 395 tools").
        "total": sum(len(m.tools) for m in modules),
        "tools": [[t.name, t.module, t.summary] for t in docs],
        # The identifiers each tool takes, for the identifier boosts (shared/search.py).
        "ids": [t.ids for t in docs],
        # Where each tool's data is, and the place names a query is read for, for
        # shared/search.py's place preference (shared/search_places.py's lists).
        "where": [tool_place(t.name) for t in docs],
        "places": {
            "provinces": search_places.PROVINCE_NAMES,
            "codes": search_places.PROVINCE_CODES,
            "cities": {name: list(pair) for name, pair in search_places.CITY_NAMES.items()},
            "national": sorted(NATIONAL_WORDS),
            "mismatch": PLACE_MISMATCH_FACTOR,
            "nationalFactor": NATIONAL_FACTOR,
            "noPlace": NO_PLACE_FACTOR,
        },
        "post": postings,
    }


def rank(index: dict[str, Any], query: str) -> list[int]:
    """Python twin of site.js's ranking; tests/test_site.py compares it to search_tools."""
    k1, b, avg = index["k1"], index["b"], index["avg"]
    lengths: list[int] = index["len"]
    n = len(lengths)
    scores = [0.0] * n
    for token in tokenize(query):
        posting = index["post"].get(token)
        if not posting:
            continue
        df = len(posting) // 2
        idf = math.log((n - df + 0.5) / (df + 0.5) + 1.0)
        for j in range(0, len(posting), 2):
            i, tf = posting[j], posting[j + 1]
            numerator = tf * (k1 + 1)
            denominator = tf + k1 * (1 - b + b * lengths[i] / avg)
            scores[i] += idf * numerator / denominator
    entries = [(tool[0], ids) for tool, ids in zip(index["tools"], index["ids"], strict=True)]
    scores = apply_boosts(scores, boosts_for(query, entries))
    scores = apply_place_factors(scores, place_factors(query, [tool[0] for tool in index["tools"]]))
    ranked = sorted(range(n), key=lambda i: scores[i], reverse=True)
    return [i for i in ranked if scores[i] > 0]


async def server_search(query: str) -> list[str]:
    """Tool names the real search_tools returns for a query."""
    async with Client(mcp) as client:
        result = await client.call_tool("search_tools", {"query": query})
    structured = result.structured_content or {}
    items = structured.get("result")
    if not isinstance(items, list):
        items = json.loads("".join(getattr(block, "text", "") for block in result.content))
    return [item["name"] for item in items]


# --------------------------------------------------------------------------
# Rendering helpers.
# --------------------------------------------------------------------------


def esc(text: object) -> str:
    return html.escape(str(text), quote=True)


def en_only(lang: Lang) -> str:
    """The attribute lang="en" on a French page, for text only in English on the server.

    Tool docstrings are written in English; marking them keeps screen readers and hyphenation right and
    tells the reader (and tests/test_site.py) that the English is known.
    """
    return ' lang="en"' if lang == "fr" else ""


def en_span(fragment: str, lang: Lang) -> str:
    """An HTML fragment in a lang="en" span on a French page, as is on an English one."""
    return f'<span lang="en">{fragment}</span>' if lang == "fr" else fragment


def lead(text: str, limit: int = 280) -> str:
    """The first sentence of a module description, clipped at a clause break.

    Module descriptions are written for agents and some run to thousands of
    characters; the page shows this lead and keeps the full text behind a
    disclosure.
    """
    # French sentences can open on an accented capital (« État », « À »).
    sentence_end = r"(?<!e\.g\.)(?<!i\.e\.)(?<=[.!?])\s+(?=[A-ZÀ-ÖØ-Ý«“(])| -- "
    first = re.split(sentence_end, text.strip(), maxsplit=1)[0]
    if len(first) <= limit:
        return first
    cut = first[:limit]
    for mark in ("; ", ", ", " "):
        at = cut.rfind(mark)
        if at > limit // 2:
            return cut[:at].rstrip(" ,;:") + "…"
    return cut.rstrip() + "…"


def inline_code(text: str) -> str:
    """Escape prose and turn `backticked` spans into <code>."""
    parts = re.split(r"`([^`]+)`", text)
    return "".join(f"<code>{esc(p)}</code>" if i % 2 else esc(p) for i, p in enumerate(parts))


_JSON_TOKEN = re.compile(
    r'(?P<key>"(?:[^"\\]|\\.)*")(?=\s*:)|(?P<str>"(?:[^"\\]|\\.)*")'
    r"|(?P<num>-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)|(?P<lit>\btrue\b|\bfalse\b|\bnull\b)"
)


def highlight_json(text: str) -> str:
    out, last = [], 0
    for match in _JSON_TOKEN.finditer(text):
        out.append(esc(text[last : match.start()]))
        kind = match.lastgroup or "str"
        out.append(f'<span class="s-{kind}">{esc(match.group())}</span>')
        last = match.end()
    out.append(esc(text[last:]))
    return "".join(out)


_COMMENT = {
    "r": r"#.*$",
    "python": r"#.*$",
    "julia": r"#.*$",
    "stata": r"(?:^\s*\*|//).*$",
    "sas": r"/\*.*$|^\s*\*.*\*/\s*$",
    "excel": r"//.*$",
}


def highlight_script(code: str, language: str) -> str:
    pattern = re.compile(
        rf'(?P<com>{_COMMENT[language]})|(?P<str>"(?:[^"\\\n]|\\.)*")', re.MULTILINE
    )
    out, last = [], 0
    for match in pattern.finditer(code):
        out.append(esc(code[last : match.start()]))
        out.append(f'<span class="s-{match.lastgroup}">{esc(match.group())}</span>')
        last = match.end()
    out.append(esc(code[last:]))
    return "".join(out)


def tool_href(name: str, root: str) -> str:
    return f"{root}tools.html#t-{name}"


_VERBS = {"get", "list", "search", "query", "find", "describe", "resolve", "fetch"}


def _family_prefix(names: list[str], key: str, family: str) -> str:
    if len(names) == 1:
        if not family:
            return names[0]
        candidates = (f"{key}_{family}_", f"{key}_")
        return next((c for c in candidates if names[0].startswith(c)), names[0])
    # Whole underscore-separated words shared by every name, minus trailing
    # verbs: sdmx_get_data and sdmx_get_structure share "sdmx_", not "sdmx_get_".
    words = [name.split("_") for name in names]
    shared: list[str] = []
    for column in zip(*words, strict=False):
        if len(set(column)) != 1:
            break
        shared.append(column[0])
    while len(shared) > 1 and shared[-1] in _VERBS:
        shared.pop()
    return "_".join(shared) + "_" if shared else names[0]


def prefixes(module: ModuleDoc) -> list[str]:
    """The tool-name prefixes a module's families use, e.g. wds_, sdmx_."""
    found: list[str] = []
    for family in dict.fromkeys(t.family for t in module.tools):
        names = [t.name for t in module.tools if t.family == family]
        prefix = _family_prefix(names, module.key, family)
        if prefix not in found:
            found.append(prefix)
    return found


def breakable(name: str) -> str:
    """A tool name that may wrap after its underscores only."""
    return esc(name).replace("_", "_<wbr>")


# --------------------------------------------------------------------------
# Fragments.
# --------------------------------------------------------------------------

LEVEL_ORDER: tuple[Level, ...] = (
    "national",
    "international",
    "provincial",
    "municipal",
    "catalogue",
    "utility",
)


def ordered(modules: list[ModuleDoc], lang: Lang) -> list[ModuleDoc]:
    return sorted(
        modules,
        key=lambda m: (LEVEL_ORDER.index(m.source.level), -len(m.tools), m.source.title(lang)),
    )


def result_items(names: list[str], by_name: dict[str, ToolDoc], lang: Lang, root: str) -> str:
    items = []
    for rank_no, name in enumerate(names, 1):
        tool = by_name[name]
        source = SOURCES[tool.module]
        items.append(
            f'<li><a href="{tool_href(name, root)}">'
            f'<span class="r-rank">{rank_no}</span>'
            f'<span class="r-name">{breakable(name)}</span>'
            f'<span class="r-src">{esc(source.short(lang))}</span>'
            f'<span class="r-sum"{en_only(lang)}>{esc(tool.summary)}</span></a></li>'
        )
    return "\n".join(items)


def params_table(tool: ToolDoc, lang: Lang) -> str:
    if not tool.params:
        return ""
    head = ("Parameter", "Type", "Default") if lang == "en" else ("Paramètre", "Type", "Défaut")
    required = "required" if lang == "en" else "obligatoire"
    rows = []
    for p in tool.params:
        default = f"<code>{esc(p.default)}</code>" if p.default is not None else ""
        if p.required:
            default = f'<span class="req">{required}</span>'
        rows.append(
            f"<tr><td><code>{esc(p.name)}</code></td>"
            f'<td><code class="type">{esc(p.type)}</code></td><td>{default}</td></tr>'
        )
    caption = "Parameters of" if lang == "en" else "Paramètres de"
    return (
        '<div class="table-wrap"><table class="params">'
        f'<caption class="sr">{caption} <code>{esc(tool.name)}</code></caption><thead><tr>'
        + "".join(f"<th>{h}</th>" for h in head)
        + "</tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table></div>"
    )


def example_call(tool: ToolDoc) -> str:
    args: dict[str, str] = {}
    for p in tool.params:
        if p.required:
            args[p.name] = "…"
    body = json.dumps({"name": tool.name, "arguments": args}, ensure_ascii=False)
    return f'<pre class="call"><code>call_tool {highlight_json(body)}</code></pre>'


def tool_details(tool: ToolDoc, lang: Lang) -> str:
    # The docstring is English; on a French page it is marked so, and the
    # labels around it say which keywords are which.
    en = en_only(lang)
    use_label = "Use for" if lang == "en" else "Utilisation :"
    kw_label, mc_label = (
        ("Keywords", "Mots-clés")
        if lang == "en"
        else ("Mots-clés en anglais", "Mots-clés en français")
    )
    kw = ", ".join(tool.keywords)
    mc = ", ".join(tool.mots_cles)
    return (
        f'<details class="tool" id="t-{esc(tool.name)}" data-tool="{esc(tool.name)}">'
        f'<summary><code class="t-name">{breakable(tool.name)}</code>'
        f'<span class="t-sum"{en}>{esc(tool.summary)}</span></summary>'
        # Two stacks, side by side where the row is wide enough: what the
        # tool is for and how to find it, then how to call it.
        '<div class="t-body"><div class="t-main">'
        + (
            f'<p class="t-use"><b>{use_label}</b> {en_span(inline_code(tool.use_for), lang)}</p>'
            if tool.use_for
            else ""
        )
        + '<dl class="t-kw">'
        + f"<div><dt>{kw_label}</dt><dd{en}>{esc(kw)}</dd></div>"
        + f'<div lang="fr"><dt>{mc_label}</dt><dd>{esc(mc)}</dd></div>'
        + '</dl></div><div class="t-side">'
        + params_table(tool, lang)
        + example_call(tool)
        + "</div></div></details>"
    )


def module_description(text: str, lang: Lang) -> str:
    """The lead as a paragraph; the full text in a <details> when it says more."""
    short = lead(text)
    html = f'<p class="mod-desc">{inline_code(short)}</p>'
    if len(text.strip()) > len(short) + 40:
        label = "Full description" if lang == "en" else "Description complète"
        html += (
            f'<details class="mod-more"><summary>{label}</summary>'
            f'<p class="mod-desc">{inline_code(text.strip())}</p></details>'
        )
    return html


def atlas(modules: list[ModuleDoc], lang: Lang) -> str:
    pinned = always_visible()
    sections = []
    for module in ordered(modules, lang):
        source = module.source
        count = len(module.tools)
        tools_word = (
            ("tool" if count == 1 else "tools")
            if lang == "en"
            else ("outil" if count == 1 else "outils")
        )
        meta = [f"{count} {tools_word}"]
        if module.resources:
            label = "Resources" if lang == "en" else "Ressources"
            meta.append(
                f"{label}: " + ", ".join(f"<code>{esc(r)}</code>" for r in module.resources)
            )
        if module.prompts:
            label = "Prompts" if lang == "en" else "Invites"
            meta.append(f"{label}: " + ", ".join(f"<code>{esc(p)}</code>" for p in module.prompts))
        places = " · ".join(esc(PLACES[p][1 if lang == "en" else 2]) for p in source.places)
        kicker = esc(LEVELS[source.level][0 if lang == "en" else 1]) + (
            f" · {places}" if places else ""
        )
        families = list(dict.fromkeys(t.family for t in module.tools))
        body = []
        for family in families:
            tools = [t for t in module.tools if t.family == family]
            if families != [""]:
                title = FAMILIES[f"{module.key}/{family}"][0 if lang == "en" else 1]
                body.append(
                    f'<h3 class="fam">{esc(title)} <span class="count">{len(tools)}</span></h3>'
                )
            body.extend(tool_details(t, lang) for t in tools)
        pinned_note = ""
        if any(t.name in pinned for t in module.tools):
            pinned_note = (
                '<p class="pinned">'
                + (
                    "Always visible to the agent, so search_tools does not return it."
                    if lang == "en"
                    else "Toujours visible pour l'agent; search_tools ne le renvoie donc pas."
                )
                + "</p>"
            )
        sections.append(
            f'<section class="mod" id="m-{module.key}" data-level="{source.level}">'
            '<header class="mod-head">'
            f'<p class="label">{kicker}</p>'
            f"<h2>{esc(source.title(lang))}</h2>"
            f'<p class="mod-prefix">{" ".join(f"<code>{esc(p)}</code>" for p in prefixes(module))}</p>'
            f"{module_description(module.description[lang], lang)}"
            f'<p class="mod-meta">{" · ".join(meta)}</p>'
            f"{pinned_note}</header>" + "".join(body) + "</section>"
        )
    return "\n".join(sections)


def atlas_index(modules: list[ModuleDoc], lang: Lang) -> str:
    groups = []
    for level in LEVEL_ORDER:
        members = [m for m in ordered(modules, lang) if m.source.level == level]
        links = "".join(
            f'<li data-level="{level}"><a href="#m-{m.key}">{esc(m.source.short(lang))}'
            f'<span class="count">{len(m.tools)}</span></a></li>'
            for m in members
        )
        groups.append(
            f'<div class="idx-group"><p class="label">{esc(LEVELS[level][0 if lang == "en" else 1])}</p>'
            f"<ul>{links}</ul></div>"
        )
    return "".join(groups)


def level_filters(modules: list[ModuleDoc], lang: Lang) -> str:
    counts = {
        level: sum(len(m.tools) for m in modules if m.source.level == level)
        for level in LEVEL_ORDER
    }
    total = sum(counts.values())
    buttons = [
        (
            f'<button type="button" class="chip" data-level="all" aria-pressed="true">'
            f'{"All" if lang == "en" else "Tous"} <span class="count">{total}</span></button>'
        )
    ]
    for level in LEVEL_ORDER:
        buttons.append(
            f'<button type="button" class="chip" data-level="{level}" aria-pressed="false">'
            f'{esc(LEVELS[level][0 if lang == "en" else 1])} <span class="count">{counts[level]}</span></button>'
        )
    return "".join(buttons)


def portal_entries() -> list[tuple[Row, str, str, str]]:
    """(matrix row, province, English name, French name) for every local source."""
    entries: list[tuple[Row, str, str, str]] = []
    families = {"ckan": CKAN_PORTALS, "arcgis_hub": ARCGIS_PORTALS, "socrata": SOCRATA_PORTALS}
    for family, portals in families.items():
        for key, portal in portals.items():
            place, level = PORTAL_PLACES[family][key]
            if level == "national":
                continue
            row: Row = "provincial_catalogue" if level == "provincial" else "municipal_catalogue"
            entries.append((row, place, portal.name_en, portal.name_fr or portal.name_en))
    for source in SOURCES.values():
        if source.row is not None:
            for place in source.places:
                entries.append((source.row, place, source.en, source.fr))
    return entries


# The federal sources the About page names before counting "N other federal
# and national sources"; each must be a national module.
FEATURED_SOURCES = ("statcan", "boc", "cmhc")


def coverage_counts() -> dict[str, int]:
    entries = portal_entries()
    catalogues = sum(len(p) for p in (CKAN_PORTALS, ARCGIS_PORTALS, SOCRATA_PORTALS))
    catalogues += sum(1 for s in SOURCES.values() if s.level == "catalogue" and s.places)
    return {
        "places_covered": len({place for _, place, _, _ in entries}),
        "catalogue_count": catalogues,
        "local_catalogue_count": sum(1 for row, *_ in entries if row.endswith("catalogue")),
        "local_source_count": len(entries),
    }


def _shade(count: int) -> int:
    """Four shades: 1, 2, 3 to 5, 6 or more sources."""
    return 0 if count == 0 else 1 if count == 1 else 2 if count == 2 else 3 if count <= 5 else 4


def coverage_matrix(lang: Lang) -> str:
    entries = portal_entries()
    i = 1 if lang == "en" else 2
    head = "".join(
        f'<th scope="col" title="{esc(PLACES[code][i])}"><span class="sgc">{PLACES[code][0]}</span>{code}</th>'
        for code in PLACES
    )
    body = []
    for row, labels in ROWS.items():
        cells = []
        for code in PLACES:
            names = [
                e[2] if lang == "en" else e[3] for e in entries if e[0] == row and e[1] == code
            ]
            count = len(names)
            title = f' title="{esc("; ".join(names))}"' if names else ""
            cells.append(f'<td class="c{_shade(count)}"{title}>{count or ""}</td>')
        body.append(
            f'<tr><th scope="row">{esc(labels[0 if lang == "en" else 1])}</th>{"".join(cells)}</tr>'
        )
    totals = "".join(
        f"<td>{sum(1 for e in entries if e[1] == code) or '–'}</td>" for code in PLACES
    )
    total_label = "All local sources" if lang == "en" else "Toutes les sources locales"
    caption = (
        "Local sources by province and territory, in Standard Geographical Classification order"
        if lang == "en"
        else "Sources locales par province et territoire, dans l'ordre de la Classification géographique type"
    )
    return (
        f'<div class="table-wrap"><table class="matrix"><caption class="sr">{caption}</caption>'
        f"<thead><tr><td></td>{head}</tr></thead><tbody>{''.join(body)}</tbody>"
        f'<tfoot><tr><th scope="row">{total_label}</th>{totals}</tr></tfoot></table></div>'
    )


def coverage_lists(lang: Lang) -> str:
    """Every local source by province, for readers who want names, not shades."""
    entries = portal_entries()
    i = 1 if lang == "en" else 2
    blocks = []
    for code, place in PLACES.items():
        names = sorted({e[2] if lang == "en" else e[3] for e in entries if e[1] == code})
        if not names:
            continue
        items = "".join(f"<li>{esc(n)}</li>" for n in names)
        blocks.append(
            f'<div><p class="label">{place[0]} {code} · {esc(place[i])}</p><ul>{items}</ul></div>'
        )
    return "".join(blocks)


def national_sources(modules: list[ModuleDoc], lang: Lang, root: str) -> str:
    by_domain: dict[str, list[ModuleDoc]] = {}
    for module in modules:
        if module.source.level == "national" and module.source.domain:
            by_domain.setdefault(module.source.domain, []).append(module)
    blocks = []
    for domain, labels in DOMAINS.items():
        members = sorted(by_domain.get(domain, []), key=lambda m: -len(m.tools))
        if not members:
            continue
        items = "".join(
            f'<li><a href="{root}tools.html#m-{m.key}">{esc(m.source.title(lang))}</a>'
            f'<span class="count">{len(m.tools)}</span></li>'
            for m in members
        )
        blocks.append(
            f'<div class="dom"><h3>{esc(labels[0 if lang == "en" else 1])}</h3><ul>{items}</ul></div>'
        )
    return "".join(blocks)


def international_sources(modules: list[ModuleDoc], lang: Lang, root: str) -> str:
    """The foreign publishers a Canadian figure can be set beside, largest first."""
    members = sorted(
        (m for m in modules if m.source.level == "international"), key=lambda m: -len(m.tools)
    )
    items = "".join(
        f'<li><a href="{root}tools.html#m-{m.key}">{esc(m.source.title(lang))}</a>'
        f'<span class="count">{len(m.tools)}</span></li>'
        for m in members
    )
    return f'<div class="dom"><ul>{items}</ul></div>'


def plan_panel(lang: Lang, root: str, heading: int = 4) -> str:
    """The planner's answer as short lists: one per topic or place, tool over purpose.

    The planner answers the home page's question when the site is built.
    `heading` is the level of each list's title, one below the section's.
    """
    # plan_query answers in the page's language: lang="fr" translates its
    # labels, purposes and caveats, and names places in French.
    plan = planner.plan(PLAN_QUESTION[lang], lang).model_dump(mode="json")
    caveat = "Caveat" if lang == "en" else "Mise en garde"

    def group(title: str, steps: list[dict[str, Any]], caveats: list[str]) -> str:
        items = "".join(
            f'<li><a href="{tool_href(s["tool"], root)}"><code>{breakable(s["tool"])}</code></a>'
            f"<span>{esc(s['purpose'])}</span></li>"
            for s in steps
        )
        notes = "".join(f'<p class="plan-note"><b>{caveat}</b> {esc(c)}</p>' for c in caveats)
        head = f"<h{heading}>{esc(title)}</h{heading}>"
        return f'<div class="plan-group">{head}<ol>{items}</ol>{notes}</div>'

    parts = [group(t["label"], t["steps"], t["caveats"]) for t in plan["topics"]]
    kinds = {"city": "ville"} if lang == "fr" else {}
    parts += [
        group(f"{p['place']} ({kinds.get(p['kind'], p['kind'])})", p["steps"], [])
        for p in plan["places"]
    ]
    return "".join(parts)


# English place names (the planner's and the portals') that French writes
# differently; provinces and territories come from PLACES.
PLACE_FR: dict[str, str] = {
    "Montreal": "Montréal",
    "Quebec City": "Québec",
    "Trois-Rivieres": "Trois-Rivières",
    "Region of Waterloo": "Région de Waterloo",
}


def place_name(name: str, lang: Lang) -> str:
    if lang == "en":
        return name
    provinces = {en: fr for _, en, fr in PLACES.values()}
    return provinces.get(name) or PLACE_FR.get(name, name)


# The home page's worked example is one recorded call, captured like the case
# studies (scripts/capture_cases.py policy_rate): its request, its response
# and the scripts reproduce_code wrote for it.
POLICY_RATE = "policy_rate"


def policy_rate_call() -> dict[str, Any]:
    return load_case(POLICY_RATE)["calls"][0]


def reproduce_scripts() -> list[tuple[str, str]]:
    return list(policy_rate_call()["scripts"].items())


# The homepage shows the first lines of each script; site.js adds the button
# that shows the rest (without scripts the whole script shows).
SHOW_MORE: dict[Lang, tuple[str, str]] = {
    "en": ("Show all {n} lines", "Show fewer lines"),
    "fr": ("Afficher les {n} lignes", "Afficher moins de lignes"),
}


def script_tabs(
    scripts: list[tuple[str, str]], prefix: str, more: tuple[str, str] | None = None
) -> str:
    """One tab per language; `prefix` keeps ids unique on a page.

    With `more` (the expand and collapse labels), each script is shown cut
    to its first lines with a button for the rest; without it, it scrolls.
    """
    labels = {
        "r": "R",
        "python": "Python",
        "stata": "Stata",
        "julia": "Julia",
        "sas": "SAS",
        "spss": "SPSS / PSPP",
        "matlab": "MATLAB / Octave",
        "excel": "Excel (Power Query)",
    }
    tabs, panels = [], []
    for n, (language, code) in enumerate(scripts):
        selected = "true" if n == 0 else "false"
        hidden = "" if n == 0 else " hidden"
        tabs.append(
            f'<button type="button" role="tab" id="{prefix}-tab-{language}" aria-selected="{selected}"'
            f' aria-controls="{prefix}-{language}" tabindex="{0 if n == 0 else -1}">'
            f"{labels.get(language, language)}</button>"
        )
        body = highlight_script(code.rstrip(), language)
        lines = code.rstrip().count("\n") + 1
        if more and lines <= 18:
            block = f'<pre class="ex-code"><code>{body}</code></pre>'
        elif more:
            block = (
                f'<div class="ex-more" data-more><pre class="ex-code" id="{prefix}-{language}-code">'
                f"<code>{body}</code></pre>"
                f'<button type="button" class="ex-toggle" aria-controls="{prefix}-{language}-code"'
                f' aria-expanded="true" data-more-label="{esc(more[0].format(n=lines))}"'
                f' data-less-label="{esc(more[1])}" hidden>{esc(more[1])}</button></div>'
            )
        else:
            block = f'<pre class="code scroll"><code>{body}</code></pre>'
        panels.append(
            f'<div role="tabpanel" id="{prefix}-{language}" aria-labelledby="{prefix}-tab-{language}"{hidden}>'
            f"{block}</div>"
        )
    return (
        f'<div class="tabs" data-tabs><div role="tablist" class="tablist">{"".join(tabs)}</div>'
        + "".join(panels)
        + "</div>"
    )


def compact_json(value: dict[str, Any], expand: tuple[str, ...]) -> list[str]:
    """One top-level key per line; the keys in `expand` get one line per member."""
    lines = ["{"]
    items = list(value.items())
    for n, (key, item) in enumerate(items):
        comma = "," if n < len(items) - 1 else ""
        if key in expand and isinstance(item, (dict, list)) and item:
            members = list(item.items()) if isinstance(item, dict) else [(None, v) for v in item]
            brackets = "{}" if isinstance(item, dict) else "[]"
            lines.append(f"  {json.dumps(key)}: {brackets[0]}")
            for m, (member_key, member) in enumerate(members):
                label = f"{json.dumps(member_key)}: " if member_key is not None else ""
                tail = "," if m < len(members) - 1 else ""
                lines.append(f"    {label}{json.dumps(member, ensure_ascii=False)}{tail}")
            lines.append(f"  {brackets[1]}{comma}")
        else:
            lines.append(f"  {json.dumps(key)}: {json.dumps(item, ensure_ascii=False)}{comma}")
    lines.append("}")
    return lines


def response_html(response: dict[str, Any]) -> str:
    lines = compact_json(response, expand=("series", "observations", "provenance"))
    start = next(i for i, line in enumerate(lines) if line.startswith('  "provenance"'))
    end = next(i for i in range(start, len(lines)) if lines[i].startswith("  }"))
    before = highlight_json("\n".join(lines[:start]) + "\n")
    marked = highlight_json("\n".join(lines[start : end + 1]))
    # .prov is display: block, so it ends its own line.
    after = highlight_json("\n".join(lines[end + 1 :]))
    return f'{before}<span class="prov">{marked}</span>{after}'


MONTHS_FR = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)


def build_date() -> date:
    """The day of this build, or SOURCE_DATE_EPOCH's day, for a reproducible build."""
    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    if epoch:
        return datetime.fromtimestamp(int(epoch), tz=UTC).date()
    return datetime.now(UTC).date()


def month_year(day: date, lang: Lang) -> str:
    """September 2026 / septembre 2026."""
    name = f"{day:%B}" if lang == "en" else MONTHS_FR[day.month - 1]
    return f"{name} {day.year}"


def long_date(iso: str, lang: Lang) -> str:
    """26 September 2026 / 26 septembre 2026; 1 January / 1er janvier."""
    day = date.fromisoformat(iso[:10])
    if lang == "en":
        return f"{day.day} {day:%B} {day.year}"
    ordinal = "1er" if day.day == 1 else str(day.day)
    return f"{ordinal} {MONTHS_FR[day.month - 1]} {day.year}"


# The one prompt that sets MapleStats up. The home page, the Connect page and
# the README all show it word for word (tests/test_site.py checks), so a
# reader meets the same sentence wherever they start.
AGENT_PROMPT: dict[Lang, str] = {
    "en": f"Connect the MapleStats MCP server to this agent. Follow the setup steps in {REPO}",
    "fr": f"Connectez le serveur MCP MapleStats à cet agent. Suivez les étapes de {REPO}",
}

# Shown next to the install snippets while the package is not on PyPI.
INSTALL_NOTE: dict[Lang, str] = {
    "en": "Until the first release on PyPI, MapleStats installs from GitHub, "
    "so these commands point uvx at the repository.",
    "fr": "D'ici la première version sur PyPI, MapleStats s'installe depuis GitHub; "
    "ces commandes indiquent donc le dépôt à uvx.",
}
DEV_INSTALL_COMMENT: dict[Lang, str] = {
    "en": "or the development version, from GitHub",
    "fr": "ou la version de développement, depuis GitHub",
}


def cursor_install_href() -> str:
    """Cursor's one-click link: the server entry as base64 JSON."""
    config = json.dumps({"command": "uvx", "args": UVX_ARGS}, separators=(",", ":"))
    encoded = base64.b64encode(config.encode("utf-8")).decode("ascii")
    # Percent-encoded so a "+" in the base64 is not read back as a space.
    return f"cursor://anysphere.cursor-deeplink/mcp/install?name=maplestats&config={quote(encoded, safe='')}"


def vscode_install_href() -> str:
    """VS Code's one-click link: the named server entry as URL-encoded JSON."""
    config = {"name": "maplestats", "command": "uvx", "args": UVX_ARGS}
    return "vscode:mcp/install?" + quote(json.dumps(config, separators=(",", ":")), safe="")


def badge_row(group: str, lang: Lang) -> str:
    """The badges of one group, as a list of linked images."""
    cells = "".join(
        f'<li><a href="{esc(link)}"><img src="{esc(image)}" alt="{esc(alt_en if lang == "en" else alt_fr)}" '
        f'height="20" loading="lazy" decoding="async"></a></li>'
        for grp, link, image, alt_en, alt_fr in BADGES
        if grp == group
    )
    return f'<ul class="badges" aria-label="Badges">{cells}</ul>'


def install_context(lang: Lang) -> dict[str, str]:
    """The launch command, its arguments and the install links, from UVX_ARGS."""
    dev = ""
    if ON_PYPI:
        dev = (
            f'\n\n<span class="s-com"># {DEV_INSTALL_COMMENT[lang]}</span>\n'
            f"uv tool install git+{REPO}.git"
        )
    return {
        "uvx_command": esc(UVX_COMMAND),
        "uvx_args_json": ", ".join(
            f'<span class="s-str">{esc(json.dumps(arg))}</span>' for arg in UVX_ARGS
        ),
        "install_source": esc(INSTALL_SOURCE),
        "dev_install": dev,
        "cursor_install_href": esc(cursor_install_href()),
        "vscode_install_href": esc(vscode_install_href()),
        "install_note": "" if ON_PYPI else f'<p class="install-note">{esc(INSTALL_NOTE[lang])}</p>',
        "badges_user": badge_row("user", lang),
        "badges_dev": badge_row("dev", lang),
    }


def captured_call(lang: Lang) -> dict[str, str]:
    call = policy_rate_call()
    when = long_date(load_case(POLICY_RATE)["captured"], lang)
    return {
        "call_response": response_html(call["response"]),
        "call_result": call_result(call["response"], lang),
        "captured_on": when,
    }


def call_result(response: dict[str, Any], lang: Lang) -> str:
    """The recorded observations as a small table, and the provenance in plain words.

    The full JSON stays one click away on the page; this is what a reader
    needs at a glance: the series, its values, and where they came from.
    """
    en = lang == "en"
    tables = []
    for code, series in response["series"].items():
        rows = "".join(
            f"<tr><td>{esc(long_date(obs['ref_date'], lang))}</td>"
            f"<td>{esc(number(obs['values'][code], lang, 2))}</td></tr>"
            for obs in response["observations"]
            if obs["values"].get(code) is not None
        )
        tables.append(
            # The Valet label comes back in English; the tool has no French.
            f'<table class="ex-table"><caption>{en_span(esc(series["label"]), lang)}'
            f" <code>{esc(code)}</code></caption>"
            f'<thead><tr><th scope="col">Date</th><th scope="col">{"Value" if en else "Valeur"}</th></tr></thead>'
            f"<tbody>{rows}</tbody></table>"
        )
    prov = response["provenance"]
    stamp = prov["queried_at"]
    clock = stamp[11:16] if en else stamp[11:16].replace(":", " h ")
    facts = (
        (
            "Source URL" if en else "URL de la source",
            f'<a href="{esc(prov["url"])}">{esc(prov["url"])}</a>',
        ),
        ("Queried" if en else "Interrogée le", f"{esc(long_date(stamp, lang))}, {clock} UTC"),
        ("Result type" if en else "Type de résultat", f"<code>{esc(prov['schema_name'])}</code>"),
    )
    rows = "".join(f"<div><dt>{label}</dt><dd>{value}</dd></div>" for label, value in facts)
    return (
        f'<div class="ex-part"><p class="ex-label">{"Result" if en else "Résultat"}</p>{"".join(tables)}</div>'
        f'<div class="ex-part ex-prov"><p class="ex-label">Provenance</p><dl>{rows}</dl></div>'
    )


# --------------------------------------------------------------------------
# Templates.
# --------------------------------------------------------------------------

_INCLUDE = re.compile(r"\{\{>\s*([a-z0-9_-]+)\s*\}\}")
_LANG_BLOCK = re.compile(r"\{en\}(.*?)\{fr\}(.*?)\{/\}", re.DOTALL)
_VAR = re.compile(r"\{\{\s*([a-z0-9_]+)\s*\}\}")


# --------------------------------------------------------------------------
# Demos (cases.html): recorded calls (scripts/capture_cases.py) drawn as charts.
# --------------------------------------------------------------------------

CASES_DIR = SITE / "_data" / "cases"
CASE_KEYS = ("pumf", "ircc", "housing", "micro", "cards", "rrsp", "curve", "patents", "boc")


# The Stata command's own small site (stata-nav.html): its pages and their menu keys.
STATA_PAGES = {
    "stata.html": "home",
    "stata-examples.html": "examples",
    "stata-help.html": "help",
}


def stata_sections(lang: Lang) -> dict[str, str]:
    """The maplestats command's help file as HTML, and its version (scripts/stata_help.py, loaded by path)."""
    spec = importlib.util.spec_from_file_location(
        "stata_help", Path(__file__).resolve().parent / "stata_help.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.sections(lang)


def _load_charts() -> Any:
    """scripts/site_charts.py, loaded by path so tests can import this file too."""
    spec = importlib.util.spec_from_file_location(
        "site_charts", Path(__file__).resolve().parent / "site_charts.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    # The pages get each plotted chart twice, the second drawn for phones
    # (site_charts.responsive); the square finale scales as it is.
    for name in (
        "ci_chart",
        "grouped_bars",
        "hbar_chart",
        "line_chart",
        "scatter_chart",
        "step_chart",
    ):
        setattr(module, name, module.responsive(getattr(module, name)))
    return module


charts = _load_charts()

PR_NAMES: dict[str, tuple[str, str]] = {
    "10": ("Newfoundland and Labrador", "Terre-Neuve-et-Labrador"),
    "11": ("Prince Edward Island", "Île-du-Prince-Édouard"),
    "12": ("Nova Scotia", "Nouvelle-Écosse"),
    "13": ("New Brunswick", "Nouveau-Brunswick"),
    "24": ("Quebec", "Québec"),
    "35": ("Ontario", "Ontario"),
    "46": ("Manitoba", "Manitoba"),
    "47": ("Saskatchewan", "Saskatchewan"),
    "48": ("Alberta", "Alberta"),
    "59": ("British Columbia", "Colombie-Britannique"),
    "70": ("Northern Canada", "Nord canadien"),
}
# French names a province with its article in running text ("pour le Québec",
# "pour l'Ontario"); a chart label keeps the bare name from PR_NAMES.
PR_WITH_ARTICLE_FR: dict[str, str] = {
    "10": "Terre-Neuve-et-Labrador",
    "11": "l'Île-du-Prince-Édouard",
    "12": "la Nouvelle-Écosse",
    "13": "le Nouveau-Brunswick",
    "24": "le Québec",
    "35": "l'Ontario",
    "46": "le Manitoba",
    "47": "la Saskatchewan",
    "48": "l'Alberta",
    "59": "la Colombie-Britannique",
    "70": "le Nord canadien",
}
MONTHS_EN = tuple(f"{date(2000, m, 1):%B}" for m in range(1, 13))


def load_case(key: str) -> dict[str, Any]:
    return json.loads((CASES_DIR / f"{key}.json").read_text(encoding="utf-8"))


def number(value: float, lang: Lang, decimals: int = 0) -> str:
    """16,745 / 16 745 (narrow no-break space); 6.5 / 6,5."""
    text = f"{value:,.{decimals}f}"
    return text if lang == "en" else text.replace(",", " ").replace(".", ",")


def percent(value: float, lang: Lang, decimals: int = 1) -> str:
    """6.5% / 6,5 % (narrow no-break space, so the sign never wraps alone)."""
    text = number(value, lang, decimals).replace("-", "\u2212")
    return text + ("%" if lang == "en" else NNBSP + "%")


def join_names(names: list[str], lang: Lang) -> str:
    return f" {'and' if lang == 'en' else 'et'} ".join(names)


def statcan_title(url: str, lang: Lang) -> str | None:
    """The name of the Statistics Canada file at `url`, when this script knows it."""
    for marker, names in VARIANCE_FILES.items():
        if marker in url:
            return names[0 if lang == "en" else 1]
    return None


# Where a person can read about a source, for the ones whose recorded URL is a
# file download or an API endpoint: (URL fragment, label EN, label FR, page EN, page FR).
SOURCE_PAGES: tuple[tuple[str, str, str, str, str], ...] = (
    (
        "98m0001x/2023001/cen21_ind",
        "Statistics Canada, 2021 Census individuals file (98M0001X)",
        "Statistique Canada, fichier des particuliers du recensement de 2021 (98M0001X)",
        "https://www150.statcan.gc.ca/n1/en/catalogue/98M0001X",
        "https://www150.statcan.gc.ca/n1/fr/catalogue/98M0001X",
    ),
    (
        "hmip-pimh/en/TableMapChart/ExportTable",
        "CMHC Housing Market Information Portal",
        "Portail d'information sur le marché de l'habitation de la SCHL",
        "https://www03.cmhc-schl.gc.ca/hmip-pimh/en/TableMapChart?geographyType=Country&geographyId=1",
        "https://www03.cmhc-schl.gc.ca/hmip-pimh/fr/TableMapChart?geographyType=Country&geographyId=1",
    ),
    (
        "valet/observations/V39079",
        "Bank of Canada, policy interest rate",
        "Banque du Canada, taux directeur",
        "https://www.bankofcanada.ca/core-functions/monetary-policy/key-interest-rate/",
        "https://www.banqueducanada.ca/grandes-fonctions/politique-monetaire/taux-directeur/",
    ),
    (
        "valet/observations/BD.CDN.2YR",
        "Bank of Canada, Canadian bond yields",
        "Banque du Canada, rendements des obligations canadiennes",
        "https://www.bankofcanada.ca/rates/interest-rates/canadian-bonds/",
        "https://www.banqueducanada.ca/taux/taux-dinteret/obligations-canadiennes/",
    ),
    (
        "SearchFilter-eng.aspx",
        "Financial Consumer Agency of Canada, credit card comparison tool",
        "Agence de la consommation en matière financière du Canada, outil de comparaison des cartes de crédit",
        "https://itools-ioutils.fcac-acfc.gc.ca/CCCT-OCCC/SearchFilter-eng.aspx",
        "https://itools-ioutils.fcac-acfc.gc.ca/CCCT-OCCC/SearchFilter-fra.aspx",
    ),
)


def call_source(response: Any, lang: Lang) -> str:
    """Source: <url>, queried <date>; for a Statistics Canada file, its publisher and name."""
    prov = (response[0] if isinstance(response, list) else response)["provenance"]
    when = long_date(prov["queried_at"], lang)
    queried = f"queried {when}" if lang == "en" else f"interrogée le {when}"
    label = "Source:" if lang == "en" else f"Source{NBSP}:"
    for fragment, label_en, label_fr, page_en, page_fr in SOURCE_PAGES:
        if fragment in prov["url"]:
            page = esc(page_en if lang == "en" else page_fr)
            name = esc(label_en if lang == "en" else label_fr)
            return (
                f'<span class="case-source">{label} <a href="{page}">{name}</a>, {queried}</span>'
            )
    url = esc(prov["url"])
    title = statcan_title(prov["url"], lang) if prov["source"].startswith("statcan") else None
    if title:
        publisher = "Statistics Canada" if lang == "en" else "Statistique Canada"
        cited = f'{publisher}, <a href="{url}">{esc(title)}</a>'
    else:
        cited = f'<a href="{url}">{url}</a>'
    return f'<span class="case-source">{label} {cited}, {queried}</span>'


def how_block(case: dict[str, Any], key: str, lang: Lang) -> str:
    """The calls behind a chart and the script that repeats the first one.

    A run of calls to the same tool (one per candidate, one per year) shows
    its first request and says how many more there were. A call with no
    script (a web page the tool parses) shows reproduce_code's note instead.
    """
    # The calls were made by scripts/capture_cases.py, not by an agent.
    summary = "The calls behind this" if lang == "en" else "Les appels à l'origine de ces données"
    request_label = "Request" if lang == "en" else "Requête"
    runs: list[list[dict[str, Any]]] = []
    for call in case["calls"]:
        if runs and runs[-1][0]["name"] == call["name"] and len(case["calls"]) > 2:
            runs[-1].append(call)
        else:
            runs.append([call])
    panels = []
    for run in runs:
        first = run[0]
        request = json.dumps(
            {"name": first["name"], "arguments": first["arguments"]}, ensure_ascii=False
        )
        more = ""
        if len(run) > 1:
            n = len(run) - 1
            more = (
                f'<p class="how-more">{n} more {"call" if n == 1 else "calls"} like this one, with other arguments.</p>'
                if lang == "en"
                else f'<p class="how-more">{n} autre{"s" if n > 1 else ""} appel{"s" if n > 1 else ""} semblable{"s" if n > 1 else ""}, avec d\'autres arguments.</p>'
            )
        panels.append(
            f'<figure class="panel"><figcaption class="panel-bar"><span>{request_label}</span>'
            f"<code>call_tool</code></figcaption><pre><code>{highlight_json(request)}</code></pre>"
            f"{more}</figure>"
        )
    first = case["calls"][0]
    if first.get("scripts"):
        tail = f'<figure class="panel">{script_tabs(list(first["scripts"].items()), f"{key}-rp")}</figure>'
    else:
        heading = "No script for this one" if lang == "en" else "Pas de script pour cet appel"
        # The capture holds reproduce_code's English notes; French pages show
        # its French notes (reproduce/french.py), and any note without one in
        # a lang="en" span.
        notes = " ".join(
            esc(reproduce_french.note(n, lang))
            if lang == "en" or reproduce_french.translate(n)
            else en_span(esc(n), lang)
            for n in first.get("script_notes", [])
        )
        tail = f'<div class="how-note"><strong>{heading}.</strong> <code>reproduce_code</code>: {notes}</div>'
    return (
        f'<details class="how"><summary>{summary}</summary><div class="how-body">'
        + "".join(panels)
        + tail
        + "</div></details>"
    )


# Every chart is followed by its data (site_charts.with_table), in a closed
# <details>: the chart itself is one labelled image to a screen reader.
SHOW_DATA: dict[Lang, str] = {"en": "Show the data", "fr": "Voir les données"}
CI_HEAD: dict[Lang, tuple[str, str, str]] = {
    "en": ("Estimate", "95% CI low", "95% CI high"),
    "fr": ("Estimation", "IC à 95 %, borne inf.", "IC à 95 %, borne sup."),
}


def chart_table(
    svg: str, key: str, lang: Lang, caption: str, head: tuple[str, ...], rows: list[list[str]]
) -> str:
    return charts.with_table(
        svg, ident=f"data-{key}", summary=SHOW_DATA[lang], caption=caption, head=head, rows=rows
    )


def pumf_context(case: dict[str, Any], lang: Lang) -> dict[str, str]:
    response = case["calls"][0]["response"]
    rows = []
    in_text: dict[str, str] = {}
    for cell in response["cells"]:
        groups = {g["variable"]: g["code"] for g in cell["groups"]}
        if groups.get("HDGREE") != "9":
            continue
        name = PR_NAMES[groups["PR"]][0 if lang == "en" else 1]
        half = 1.96 * cell["standard_error"]
        rows.append((name, cell["estimate"], cell["estimate"] - half, cell["estimate"] + half))
        in_text[name] = name if lang == "en" else PR_WITH_ARTICLE_FR[groups["PR"]]
    by_width = sorted(rows, key=lambda r: r[3] - r[2])
    label = (
        "Share of adults 25 to 64 whose highest credential is a bachelor's degree, with 95% confidence intervals"
        if lang == "en"
        else "Part des adultes de 25 à 64 ans dont le plus haut diplôme est un baccalauréat, avec intervalles de confiance à 95 %"
    )

    def fmt(v: float) -> str:
        return percent(v, lang)

    return {
        "chart_pumf": chart_table(
            charts.ci_chart(rows, label=label, value_format=fmt, range_word=RANGE_WORD[lang]),
            "pumf",
            lang,
            label,
            ("Province", *CI_HEAD[lang]),
            charts.ci_rows(rows, fmt),
        ),
        "pumf_narrow": esc(join_names([in_text[r[0]] for r in by_width[:2]], lang)),
        "pumf_wide": esc(join_names([in_text[r[0]] for r in by_width[-2:]], lang)),
        "source_pumf": call_source(response, lang),
    }


def ircc_context(case: dict[str, Any], lang: Lang) -> dict[str, str]:
    edmonton, calgary = (call["response"]["rows"] for call in case["calls"])
    years = [row["period"] for row in edmonton]
    last = edmonton[-1]
    partial = ""
    categories = list(years)
    if last["cells"] < 12:
        months = MONTHS_EN if lang == "en" else MONTHS_FR
        categories[-1] = f"{last['period']}*"
        partial = (
            f"*{last['period']} covers January to {months[last['cells'] - 1]} only."
            if lang == "en"
            else f"*{last['period']} ne couvre que les mois de janvier à {months[last['cells'] - 1]}."
        )
    series = [
        ("Edmonton", [float(r["value"]) for r in edmonton]),
        ("Calgary", [float(r["value"]) for r in calgary]),
    ]
    label = (
        "New permanent residents by intended destination, Edmonton and Calgary, by year"
        if lang == "en"
        else "Nouveaux résidents permanents selon la destination prévue, Edmonton et Calgary, par année"
    )

    def fmt(v: float) -> str:
        return number(v, lang)

    return {
        "chart_ircc": chart_table(
            charts.grouped_bars(categories, series, label=label, value_format=fmt),
            "ircc",
            lang,
            label,
            ("Year" if lang == "en" else "Année", *(name for name, _ in series)),
            charts.bar_rows(categories, series, fmt),
        ),
        "ircc_partial": esc(partial),
        "source_ircc": call_source(case["calls"][0]["response"], lang),
    }


def year_ticks(iso: str) -> str | None:
    return iso[:4] if iso[5:7] == "01" else None


# "12.5% to 14.1%" / "12,5 % à 14,1 %" in a confidence interval's tooltip.
RANGE_WORD: dict[Lang, str] = {"en": "to", "fr": "à"}


def tip_date(lang: Lang, monthly: bool) -> Callable[[str], str] | None:
    """A chart tooltip's date: ISO in English, as before; written out in French."""
    if lang == "en":
        return None
    if monthly:
        return lambda iso: month_name(iso, lang)
    return lambda iso: long_date(iso, lang)


def housing_context(case: dict[str, Any], lang: Lang) -> dict[str, str]:
    response = case["calls"][0]["response"]
    # CMHC publishes this table by month; a year counts only once all twelve
    # months are in, so the chart ends at the last complete year.
    years: dict[str, dict[str, float]] = {}
    months: dict[str, int] = {}
    for row in response["rows"]:
        year = row["period"][:4]
        months[year] = months.get(year, 0) + 1
        totals = years.setdefault(year, {})
        for column, cell in row["values"].items():
            totals[column] = totals.get(column, 0.0) + (cell["value"] or 0.0)
    complete = [y for y in years if months[y] == 12 and y >= "2005"]
    first, last = complete[0], complete[-1]
    share = {y: years[y]["Apartment"] / years[y]["Total"] * 100 for y in complete}
    crossed = next(
        y
        for y in complete
        if all(years[z]["Apartment"] > years[z]["Single"] for z in complete if z >= y)
    )
    single_label = "Single-detached" if lang == "en" else "Individuelles"
    apartment_label = "Apartments" if lang == "en" else "Appartements"
    label = (
        "Housing starts in Canada by year, single-detached homes and apartments, centres of 10,000 people or more"
        if lang == "en"
        else "Mises en chantier au Canada par année, maisons individuelles et appartements, centres de 10 000 habitants ou plus"
    )
    series: list[tuple[str, list[float | None]]] = [
        (single_label, [years[y]["Single"] for y in complete]),
        (apartment_label, [years[y]["Apartment"] for y in complete]),
    ]

    def fmt(v: float) -> str:
        return number(v, lang)

    return {
        "chart_housing": chart_table(
            charts.grouped_bars(complete, series, label=label, value_format=fmt),
            "housing",
            lang,
            label,
            ("Year" if lang == "en" else "Année", single_label, apartment_label),
            charts.bar_rows(complete, series, fmt),
        ),
        "count_housing": number(case["calls"][1]["response"]["total_count"], lang),
        "housing_first": first,
        "housing_last": last,
        "housing_single_first": number(years[first]["Single"], lang),
        "housing_single_last": number(years[last]["Single"], lang),
        "housing_apt_first": number(years[first]["Apartment"], lang),
        "housing_apt_last": number(years[last]["Apartment"], lang),
        "housing_share_first": esc(percent(share[first], lang, 0)),
        "housing_share_last": esc(percent(share[last], lang, 0)),
        "housing_crossed": crossed,
        "source_housing": call_source(response, lang),
    }


GENSTAT_NAMES: dict[str, tuple[str, str]] = {
    "1": ("First generation (born abroad)", "Première génération (née à l'étranger)"),
    "2": (
        "Second generation, both parents born abroad",
        "Deuxième génération, deux parents nés à l'étranger",
    ),
    "3": (
        "Second generation, one parent born abroad",
        "Deuxième génération, un parent né à l'étranger",
    ),
    "4": ("Third generation or more", "Troisième génération ou plus"),
}


def micro_context(case: dict[str, Any], lang: Lang) -> dict[str, str]:
    response = case["calls"][0]["response"]
    rows = []
    for cell in response["cells"]:
        groups = {g["variable"]: g["code"] for g in cell["groups"]}
        if groups["LOLIMA"] != "2":
            continue
        half = 1.96 * cell["standard_error"]
        name = GENSTAT_NAMES[groups["GENSTAT"]][0 if lang == "en" else 1]
        rows.append((name, cell["estimate"], cell["estimate"] - half, cell["estimate"] + half))
    first, second_both, second_one, third = (r[1] for r in rows)
    label = (
        "Share of people in low income (LIM-AT) by immigrant generation, 2021 Census, with 95% confidence intervals"
        if lang == "en"
        else "Part des personnes à faible revenu (MFR-ApI) selon la génération, recensement de 2021, avec intervalles de confiance à 95 %"
    )

    def fmt(v: float) -> str:
        return percent(v, lang)

    return {
        "chart_micro": chart_table(
            charts.ci_chart(
                rows, label=label, value_format=fmt, row_height=64.0, range_word=RANGE_WORD[lang]
            ),
            "micro",
            lang,
            label,
            ("Generation" if lang == "en" else "Génération", *CI_HEAD[lang]),
            charts.ci_rows(rows, fmt),
        ),
        "micro_first": esc(percent(first, lang)),
        "micro_second": esc(
            f"{percent(second_both, lang)} {'and' if lang == 'en' else 'et'} {percent(second_one, lang)}"
        ),
        "micro_third": esc(percent(third, lang)),
        "count_records": number(response["unweighted_n"], lang),
        "source_micro": call_source(response, lang),
    }


def dollars(value: float, lang: Lang, cents: bool = True) -> str:
    """$99 / $22.50: cents only when there are any, and only if asked for."""
    shown = number(value, lang, 2 if cents and value != round(value) else 0)
    return f"${shown}" if lang == "en" else f"{shown}{NBSP}$"


def cards_context(case: dict[str, Any], lang: Lang) -> dict[str, str]:
    response = case["calls"][0]["response"]
    # A purchase rate under 1% is a prepaid card (no credit, so no real rate).
    priced = [
        c for c in response["cards"] if c["purchase_rate"] is not None and c["purchase_rate"] >= 1
    ]
    groups: dict[tuple[float, float, int], list[str]] = {}
    for card in priced:
        key = (card["annual_fee"], card["purchase_rate"], 0 if card["rewards"] else 1)
        groups.setdefault(key, []).append(card["name"])
    points = []
    for (fee, rate, series), names in groups.items():
        head = f"{dollars(fee, lang)}, {percent(rate, lang, 2)}"
        shown = ", ".join(names[:3]) + (f" (+{len(names) - 3})" if len(names) > 3 else "")
        points.append((fee, rate, series, len(names), f"{head}: {shown}"))
    rewards = [c for c in priced if c["rewards"]]
    plain = [c for c in priced if not c["rewards"]]

    def median(values: list[float]) -> float:
        ordered_values = sorted(values)
        mid = len(ordered_values) // 2
        if len(ordered_values) % 2:
            return ordered_values[mid]
        return (ordered_values[mid - 1] + ordered_values[mid]) / 2

    series = (
        ["With rewards", "No rewards"] if lang == "en" else ["Avec récompenses", "Sans récompenses"]
    )
    label = (
        "Credit cards listed for Alberta in FCAC's comparison tool: annual fee against purchase interest rate"
        if lang == "en"
        else "Cartes de crédit répertoriées pour l'Alberta dans l'outil de comparaison de l'ACFC : frais annuels et taux d'intérêt sur les achats"
    )
    x_title = "Annual fee" if lang == "en" else "Frais annuels"
    y_title = "Purchase rate" if lang == "en" else "Taux sur les achats"
    return {
        "chart_cards": chart_table(
            charts.scatter_chart(
                points,
                series=series,
                label=label,
                x_format=lambda v: dollars(v, lang),
                y_format=lambda v: percent(v, lang, 0),
                x_title=x_title,
                y_title=y_title,
            ),
            "cards",
            lang,
            label,
            ("Type", x_title, y_title, "Cards" if lang == "en" else "Cartes"),
            # The table gives the rate to the cent the tooltips show.
            charts.scatter_rows(
                points, series, lambda v: dollars(v, lang), lambda v: percent(v, lang, 2)
            ),
        ),
        "count_cards": number(response["total_matched"], lang),
        "cards_priced": str(len(priced)),
        "cards_rewards": str(len(rewards)),
        "cards_plain": str(len(plain)),
        "cards_fee_rewards": esc(dollars(median([c["annual_fee"] for c in rewards]), lang)),
        "cards_fee_plain": esc(dollars(median([c["annual_fee"] for c in plain]), lang)),
        "cards_rate_rewards": esc(percent(median([c["purchase_rate"] for c in rewards]), lang, 2)),
        "cards_rate_plain": esc(percent(median([c["purchase_rate"] for c in plain]), lang, 2)),
        "source_cards": call_source(response, lang),
    }


def rrsp_source(response: Any, lang: Lang) -> str:
    """Source line naming the table (11-10-0044) and linking its Statistics Canada page."""
    when = long_date(response["provenance"]["queried_at"], lang)
    en = lang == "en"
    url = f"https://www150.statcan.gc.ca/t1/tbl1/{'en' if en else 'fr'}/tv.action?pid=1110004401"
    return (
        f'<span class="case-source">{"Source:" if en else f"Source{NBSP}:"} '
        f"{'Statistics Canada' if en else 'Statistique Canada'}, "
        f'<a href="{url}">{"table" if en else "tableau"} 11-10-0044</a>, '
        f"{'queried' if en else 'interrogée le'} {when}</span>"
    )


def rrsp_context(case: dict[str, Any], lang: Lang) -> dict[str, str]:
    en = lang == "en"
    # Each call is one series of table 11-10-0044, Canada; the last observation is the newest year.
    latest = {
        call["arguments"]["coordinate"]: max(
            call["response"]["observations"], key=lambda o: o["ref_period"]
        )
        for call in case["calls"]
    }
    contributors = latest["1.4"]["value"]
    # Total contributions are published in thousands of dollars (scalar factor 3).
    total = latest["1.21"]["value"] * 10 ** latest["1.21"]["scalar_factor_code"]
    median = latest["1.22"]["value"]
    year = latest["1.4"]["ref_period"][:4]
    names = (
        ["Under 25", "25 to 34", "35 to 44", "45 to 54", "55 to 64", "65 and over"]
        if en
        else [
            "Moins de 25 ans",
            "25 à 34 ans",
            "35 à 44 ans",
            "45 à 54 ans",
            "55 à 64 ans",
            "65 ans et plus",
        ]
    )
    shares = [latest[f"1.{member}"]["value"] for member in range(27, 33)]
    rows = list(zip(names, shares, strict=True))
    label = (
        f"Share of RRSP contributions by the age of the contributor, Canada, {year} tax year"
        if en
        else f"Part des cotisations à un REER selon l'âge du cotisant, Canada, année d'imposition {year}"
    )
    older = sum(shares[3:])
    peak_name, peak_share = max(rows, key=lambda row: row[1])
    billions = total / 1e9
    return {
        "chart_rrsp": chart_table(
            charts.hbar_chart(
                rows,
                label=label,
                value_format=lambda v: percent(v, lang, 0),
                log=False,
            ),
            "rrsp",
            lang,
            label,
            ("Age group", "Share of contributions")
            if en
            else ("Groupe d'âge", "Part des cotisations"),
            [[name, percent(share, lang, 0)] for name, share in rows],
        ),
        "count_rrsp": number(contributors, lang),
        "rrsp_total": esc(
            f"${number(billions, lang, 1)} billion" if en else f"{number(billions, lang, 1)} G$"
        ),
        "rrsp_median": esc(dollars(median, lang)),
        "rrsp_year": year,
        "rrsp_older": esc(percent(older, lang, 0)),
        "rrsp_peak_name": esc(peak_name.lower() if en else peak_name),
        "rrsp_peak_share": esc(percent(peak_share, lang, 0)),
        "source_rrsp": rrsp_source(case["calls"][0]["response"], lang),
    }


def month_name(iso: str, lang: Lang) -> str:
    months = MONTHS_EN if lang == "en" else MONTHS_FR
    return f"{months[int(iso[5:7]) - 1]} {iso[:4]}"


# The Government of Canada's French abbreviations: cutting a name to four letters gives
# "avri.", "octo.", "mars." and the same three letters for juin and juillet.
MONTHS_FR_SHORT = (
    *("janv.", "févr.", "mars", "avr.", "mai", "juin"),
    *("juill.", "août", "sept.", "oct.", "nov.", "déc."),
)


def month_abbr(iso: str, lang: Lang) -> str:
    """Jan / janv.: the month of an ISO date as a chart's axis label."""
    month = int(iso[5:7]) - 1
    return MONTHS_EN[month][:3] if lang == "en" else MONTHS_FR_SHORT[month]


def basis_points(value: float, lang: Lang) -> str:
    """-123 bp as '−123 bp' (a real minus sign); a value that rounds to zero is '0 bp', not '-0 bp'."""
    whole = round(value)
    sign = "−" if whole < 0 else ""
    unit = "bp" if lang == "en" else " pb"
    return f"{sign}{number(abs(whole), lang)}{' ' if lang == 'en' else ''}{unit}"


def curve_context(case: dict[str, Any], lang: Lang) -> dict[str, str]:
    response = case["calls"][0]["response"]
    two, ten = "BD.CDN.2YR.DQ.YLD", "BD.CDN.10YR.DQ.YLD"
    days = [
        (o["ref_date"], o["values"][ten] - o["values"][two])
        for o in response["observations"]
        if o["values"].get(two) is not None and o["values"].get(ten) is not None
    ]
    # A monthly average of the daily gap keeps the line readable over 25
    # years; the text quotes the last day as it was published.
    months: dict[str, list[float]] = {}
    for iso, gap in days:
        months.setdefault(iso[:7], []).append(gap)
    # The month of the capture is still running, so its average covers only
    # part of it; the chart ends with the last full month (an outside review
    # caught a partial September plotted as if complete, 2026-11-09).
    captured_month = case["captured"][:7]
    points = [(f"{m}-01", sum(v) / len(v)) for m, v in sorted(months.items()) if m < captured_month]
    # Spells of inverted months: runs below zero, joined when fewer than six
    # months apart, named by year ("2006 to 2007").
    runs: list[list[int]] = []
    for n, (_, gap) in enumerate(points):
        if gap < 0:
            if runs and n - runs[-1][1] < 6:
                runs[-1][1] = n
            else:
                runs.append([n, n])
    spells = [(points[a][0][:4], points[b][0][:4]) for a, b in runs]
    to = "to" if lang == "en" else "à"
    names = [a if a == b else f"{a} {to} {b}" for a, b in spells]
    deepest_iso, deepest = min(points, key=lambda p: p[1])
    label = (
        "The yield curve: 10-year minus 2-year Government of Canada benchmark bond yields, monthly average of daily values, with inverted months shaded"
        if lang == "en"
        else "La courbe des taux : rendement des obligations de référence du gouvernement du Canada à 10 ans moins celui à 2 ans, moyenne mensuelle des valeurs quotidiennes, mois inversés ombrés"
    )
    low = min(p[1] for p in points)
    band = (low, 0.0, "Inverted" if lang == "en" else "Inversée")
    points = [(iso, v * 100) for iso, v in points]
    band = (band[0] * 100, 0.0, band[2])

    def fmt(v: float) -> str:
        return basis_points(v, lang)

    # Some 300 monthly points would make a long table; a row per year keeps
    # it readable, and the caption says what the rows are.
    caption = (
        "The 10-year minus 2-year yield gap by year: the average, lowest and highest of that year's monthly averages"
        if lang == "en"
        else "L'écart de rendement entre 10 ans et 2 ans par année : moyenne, minimum et maximum des moyennes mensuelles de l'année"
    )
    head = ("Year", "Average", "Lowest month", "Highest month")
    if lang == "fr":
        head = ("Année", "Moyenne", "Mois le plus bas", "Mois le plus haut")
    return {
        "chart_curve": chart_table(
            charts.line_chart(
                points,
                label=label,
                value_format=fmt,
                x_tick_format=lambda iso: (
                    iso[:4] if iso[5:7] == "01" and int(iso[:4]) % 5 == 0 else None
                ),
                band=band,
                date_format=tip_date(lang, monthly=True),
            ),
            "curve",
            lang,
            caption,
            head,
            charts.yearly_rows(points, fmt),
        ),
        "count_curve": number(len(days), lang),
        "curve_first_year": days[0][0][:4],
        "curve_spells": esc(
            join_names(names, lang)
            if len(names) <= 2
            else ", ".join(names[:-1]) + (" and " if lang == "en" else " et ") + names[-1]
        ),
        "curve_deepest": esc(basis_points(deepest * 100, lang)),
        "curve_deepest_month": esc(month_name(deepest_iso, lang)),
        "curve_last": esc(basis_points(points[-1][1], lang)),
        "curve_last_month": esc(month_name(points[-1][0], lang)),
        "source_curve": call_source(response, lang),
    }


def patents_context(case: dict[str, Any], lang: Lang) -> dict[str, str]:
    calls = case["calls"]
    by_year = [
        (c["arguments"]["filed_from"][:4], c["response"]["total_matched"]) for c in calls[1:]
    ]
    # The counts come from one IP Horizons bulk release (release_date), not a
    # live register. Applications are published about 18 months after
    # filing, so a filing year is complete in a release only if the release
    # came out at least 18 months after that year ended (checked 2026-09-27:
    # the newest release was still 2024-10-11, with 654 G06N filings for
    # 2022 but only 121 for 2023). Later years are left out of the chart.
    releases = {c["response"]["release_date"] for c in calls}
    if len(releases) != 1 or None in releases:
        raise SystemExit(f"the patent calls should share one release_date, got {releases}")
    release = date.fromisoformat(releases.pop())
    shown = [(y, n) for y, n in by_year if date(int(y) + 2, 7, 1) <= release]
    partial = by_year[len(shown) :]
    if not shown or not partial or shown + partial != by_year:
        raise SystemExit("the patent years do not split into complete and partial; check them")
    first_partial, last_partial = partial[0][0], partial[-1][0]
    if first_partial == last_partial:
        span = f"in {first_partial}" if lang == "en" else f"en {first_partial}"
    else:
        span = (
            f"from {first_partial} to {last_partial}"
            if lang == "en"
            else f"de {first_partial} à {last_partial}"
        )
    peak_year, peak = max(shown, key=lambda p: p[1])
    label = (
        "Canadian patent applications in IPC class G06N (machine learning and other biological-model computing), by filing year"
        if lang == "en"
        else "Demandes de brevet canadiennes dans la classe CIB G06N (apprentissage automatique et autres calculs fondés sur des modèles biologiques), par année de dépôt"
    )
    years = [year for year, _ in shown]
    series: list[tuple[str, list[float | None]]] = [("G06N", [float(n) for _, n in shown])]

    def fmt(v: float) -> str:
        return number(v, lang)

    return {
        "chart_patents": chart_table(
            charts.grouped_bars(years, series, label=label, value_format=fmt),
            "patents",
            lang,
            label,
            ("Filing year" if lang == "en" else "Année de dépôt", "G06N"),
            charts.bar_rows(years, series, fmt),
        ),
        "count_patents": number(calls[0]["response"]["total_matched"], lang),
        "patents_first_year": shown[0][0],
        "patents_first": number(shown[0][1], lang),
        "patents_peak_year": peak_year,
        "patents_peak": number(peak, lang),
        "patents_release": esc(long_date(release.isoformat(), lang)),
        "patents_partial_span": esc(span),
        "patents_partial": number(sum(n for _, n in partial), lang),
        "source_patents": call_source(calls[1]["response"], lang),
    }


def boc_context(case: dict[str, Any], lang: Lang) -> dict[str, str]:
    response = case["calls"][0]["response"]
    points = sorted(
        (o["ref_date"], float(o["values"]["V39079"]))
        for o in response["observations"]
        if o["values"].get("V39079") is not None
    )
    values = [v for _, v in points]
    changes = sum(1 for a, b in pairwise(values) if a != b)
    label = (
        "Bank of Canada target for the overnight rate, daily since 2015"
        if lang == "en"
        else "Taux cible du financement à un jour de la Banque du Canada, quotidien depuis 2015"
    )

    def fmt(v: float) -> str:
        return percent(v, lang, 2)

    # Every day since 2015 would be thousands of rows, so the table lists the days a new
    # rate took effect, the business day after its announcement (and the first and last day).
    caption = (
        "Bank of Canada target for the overnight rate: the first day, each day a new rate took effect, and the last day"
        if lang == "en"
        else "Taux cible du financement à un jour de la Banque du Canada : le premier jour, chaque jour où un nouveau taux est entré en vigueur et le dernier jour"
    )
    return {
        "chart_boc": chart_table(
            charts.step_chart(
                points,
                label=label,
                value_format=fmt,
                x_tick_format=year_ticks,
                date_format=tip_date(lang, monthly=False),
            ),
            "boc",
            lang,
            caption,
            ("Date", "Rate" if lang == "en" else "Taux"),
            charts.time_rows(points, fmt, lambda iso: long_date(iso, lang), steps=True),
        ),
        "boc_changes": str(changes),
        "boc_min": esc(percent(min(values), lang, 2)),
        "boc_max": esc(percent(max(values), lang, 2)),
        "boc_last": esc(percent(values[-1], lang, 2)),
        "boc_last_date": esc(long_date(points[-1][0], lang)),
        "source_boc": call_source(response, lang),
    }


# The square's segments: sixteen subjects, grouped so every segment is
# long enough to carry its own name and count. (short EN, short FR, subject keys); the
# tooltip lists the subjects each arc holds.
SQUARE_GROUPS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("Statistics", "Statistique", ("statistics",)),
    ("Provinces and cities", "Provinces et villes", ("catalogue", "provincial", "municipal")),
    ("Money and business", "Argent et affaires", ("money", "business")),
    (
        "Land and energy",
        "Terre et énergie",
        ("agriculture", "environment", "energy", "geography", "transport"),
    ),
    ("People", "Population", ("health", "housing", "immigration")),
    ("Parliament", "Parlement", ("government",)),
)


# West to east, then north: the order the inner inscription travels.
SQUARE_ORDER = ("BC", "AB", "SK", "MB", "ON", "QC", "NB", "NS", "PE", "NL", "YT", "NT", "NU")


def _city(name: str) -> str:
    """'City of Red Deer ArcGIS Hub' -> 'Red Deer': the place a portal serves.

    Checked against every portal and municipal source name: 'Open Data Kingston' ->
    'Kingston', 'City of Nanaimo GIS Open Data Portal' -> 'Nanaimo', 'City of Calgary:
    building permits and community populations' -> 'Calgary', 'City of Toronto open data'
    -> 'Toronto' (tests/test_review4_site.py).
    """
    name = re.sub(r"\s*\(.*?\)", "", name)
    name = re.sub(r":.*$", "", name)
    name = re.sub(r"^(City|Town|County|Region) of |^Open (?:Data )?", "", name)
    for _ in range(2):
        name = re.sub(
            r"\s+((?i:Open Data).*|Data Catalogue|Data Catalog|Data Hub|GeoHub|ArcGIS Hub|"
            r"Atlas|GIS|Regional Municipality|Portal|Region|County)$",
            "",
            name,
        )
    return name.strip()


# A body that publishes data about a place without being it: a police service, a transit
# system, a water utility, a conservation authority, a regional board. Its place has a
# portal of its own, so the name is left out of the list of places.
_NOT_A_PLACE = re.compile(r"\b(?:Police|Transit|Conservation|Authority|Board|EPCOR)\b")


def alphabetical(name: str) -> str:
    """A sort key that files « Élections » under E, as a French reader expects."""
    return unicodedata.normalize("NFKD", name.casefold()).encode("ascii", "ignore").decode()


def square_places(lang: Lang) -> list[str]:
    """Every province and city with a local source, grouped west to east.

    Each name stands once (the city and the county of Grande Prairie, or the two Waterloo
    portals, are one place). Names are compared whole: Niagara Falls is a city beside
    Niagara, not part of it.
    """
    provinces: set[str] = set()
    cities: dict[str, set[str]] = {}

    def add_city(code: str, label: str) -> None:
        city = _city(label)
        if not _NOT_A_PLACE.search(city):
            cities.setdefault(code, set()).add(city)

    families = {"ckan": CKAN_PORTALS, "arcgis_hub": ARCGIS_PORTALS, "socrata": SOCRATA_PORTALS}
    for family, portals in families.items():
        for key, portal in portals.items():
            place, level = PORTAL_PLACES[family][key]
            if level == "provincial":
                provinces.add(place)
            elif level == "municipal":
                add_city(place, portal.name_en)
    for source in SOURCES.values():
        for place in source.places:
            if source.level == "municipal" or source.en.startswith("City of"):
                add_city(place, source.en)
            elif source.level in ("provincial", "catalogue"):
                provinces.add(place)
    names: list[str] = []
    for code in SQUARE_ORDER:
        if code in provinces:
            names.append(PLACES[code][1 if lang == "en" else 2])
        # The name breaks a tie between two that sort alike, so the order never depends on
        # the order a set was read in.
        shown = {place_name(c, lang) for c in cities.get(code, ())}
        names.extend(sorted(shown, key=lambda name: (alphabetical(name), name)))
    return names


def chat_demo_context(lang: Lang) -> dict[str, str]:
    """The prompt on the home page: four questions to four different publishers,
    each answered from a recorded call (site/_data/cases), played by assets/site.js."""
    en = lang == "en"
    prompts = {call["name"]: call["response"] for call in load_case("prompts")["calls"]}

    # These strings reach the page as JSON in a script element, which
    # french_typography() skips, so every French string is spaced here instead
    # (the typography pass below) and the units already carry their no-break space.
    def fee(value: float) -> str:
        return f"${number(value, lang, 2)}" if en else f"{number(value, lang, 2)}{NBSP}$"

    def pct(value: float) -> str:
        return percent(value, lang, 2)

    def rows(pairs: list[tuple[str, str]]) -> str:
        return chr(10).join(f"{a}  {b}" for a, b in pairs)

    def month(iso: str) -> str:
        names = MONTHS_EN if en else MONTHS_FR
        return f"{names[int(iso[5:7]) - 1]} {iso[:4]}"

    # Ground beef, Canada: the latest month and the one before.
    beef = sorted(
        prompts["wds_get_data_from_cube_coord"]["observations"], key=lambda o: o["ref_period"]
    )
    last, before = beef[-1], beef[-2]
    move = last["value"] - before["value"]
    if en:
        beef_html = (
            f"In {month(last['ref_period'])} ground beef averaged <strong>{fee(last['value'])} "
            f"a kilogram</strong> across Canada, {'up' if move > 0 else 'down'} "
            f"{fee(abs(move))} from {month(before['ref_period'])}."
        )
    else:
        beef_html = (
            f"En {month(last['ref_period'])}, le bœuf haché coûtait en moyenne "
            f"<strong>{fee(last['value'])} le kilogramme</strong> au Canada, "
            f"{fee(abs(move))} {'de plus' if move > 0 else 'de moins'} qu'en "
            f"{month(before['ref_period'])}."
        )

    # Credit cards in Alberta: the lowest purchase rate among no-fee cards.
    cards = load_case("cards")["calls"][0]["response"]["cards"]
    free = sorted(
        (c for c in cards if c["annual_fee"] == 0 and c["purchase_rate"] is not None),
        key=lambda c: c["purchase_rate"],
    )
    best = free[0]
    short_names = [c for c in free if len(c["name"]) <= 34]
    if en:
        card_html = (
            f"Of {number(len(free), lang)} no-fee cards with a listed rate, "
            f"<strong>{esc(best['name'])}</strong> from {esc(best['institution'])} charges the "
            f"least: {pct(best['purchase_rate'])} on purchases."
        )
    else:
        card_html = (
            f"Sur {number(len(free), lang)} cartes sans frais annuels dont le taux est indiqué, "
            f"<strong>{esc(best['name'])}</strong> de {esc(best['institution'])} est la moins "
            f"chère : {pct(best['purchase_rate'])} sur les achats."
        )

    # The latest Express Entry round.
    rnd = prompts["ircc_get_latest_express_entry_round"]["round"]
    if en:
        draw_html = (
            f"On {long_date(rnd['draw_date'], lang)} IRCC invited <strong>"
            f"{number(rnd['invitations_issued'], lang)} candidates</strong> in a "
            f"{esc(rnd['draw_name'])} draw, with a CRS cutoff of {number(rnd['crs_cutoff'], lang)}."
        )
    else:
        draw_html = (
            f"Le {long_date(rnd['draw_date'], lang)}, IRCC a invité <strong>"
            f"{number(rnd['invitations_issued'], lang)} candidats</strong> lors d'un tirage "
            f"« {en_span(esc(rnd['draw_name']), lang)} », avec un score SGC minimal de "
            f"{number(rnd['crs_cutoff'], lang)}."
        )

    # The Parliamentary Budget Officer's fiscal outlook: the deficit this year.
    outlook = prompts["pbo_get_publication"]
    table = next(t for t in outlook["tables"] if "Budgetary balance" in t["columns"])
    # PBO leaves the year column unnamed, and its generated name changes with each
    # outlook ("sdg7j" in June 2026, "o8wff" in October), so it is read by position.
    year_column = table["columns"][0]
    balance = [
        (r[year_column], float(str(r["Budgetary balance"]).replace(chr(92) + "-", "-")))
        for r in table["rows"]
    ]
    # "This year" is the federal fiscal year (1 April to 31 March) that held the day
    # the call was recorded. The newest row of the table is the end of the projection
    # (2030-2031), not this year, and a literal year would name a past one once the
    # capture ages; the question below carries the year for the same reason.
    taken = date.fromisoformat(load_case("prompts")["captured"][:10])
    first = taken.year if taken.month >= 4 else taken.year - 1
    fiscal_year = f"{first}-{first + 1}"
    at = next((i for i, row in enumerate(balance) if row[0] == fiscal_year), None)
    if at is None:
        raise SystemExit(
            f"the recorded outlook has no row for {fiscal_year}, the fiscal year of the "
            "capture; capture the prompts again (scripts/capture_cases.py)"
        )
    this_year = balance[at]
    # The title ends in its month and year ("... Outlook - June 2026"); French names the
    # month in French, with "d'" for "de" before a vowel (avril, août, octobre).
    published = re.search(r"([A-Za-z]+) (\d{4})\s*$", outlook["publication"]["title"])
    if not published or published.group(1) not in MONTHS_EN:
        raise SystemExit("the recorded outlook's title no longer ends in a month and a year")
    outlook_month = month(f"{published.group(2)}-{MONTHS_EN.index(published.group(1)) + 1:02d}")
    if en:
        budget_html = (
            f"In its {outlook_month} outlook the Parliamentary Budget Officer projects "
            f"a deficit of <strong>${number(abs(this_year[1]), lang, 1)} billion</strong> "
            f"for {this_year[0]}."
        )
    else:
        of = "d'" if outlook_month[0] in "aeiouàâéèêîôû" else "de "
        budget_html = (
            f"Dans ses perspectives {of}{outlook_month}, le directeur parlementaire "
            f"du budget prévoit un déficit de <strong>{number(abs(this_year[1]), lang, 1)}{NBSP}G$</strong> "
            f"pour {this_year[0]}."
        )

    examples = [
        {
            "label": "Meat prices" if en else "Prix de la viande",
            "client": "Claude",
            "user": "What does ground beef cost at the grocery store?"
            if en
            else "Combien coûte le bœuf haché à l'épicerie ?",
            "tool": "wds_get_data_from_cube_coord",
            "html": beef_html,
            "code": rows([(o["ref_period"][:7], fee(o["value"])) for o in beef]),
            "cite": "source · Statistics Canada, table 18-10-0245"
            if en
            else "source · Statistique Canada, tableau 18-10-0245",
        },
        {
            "label": "Credit cards" if en else "Cartes de crédit",
            "client": "Codex",
            "user": "Which credit card in Alberta has no annual fee and the lowest interest rate?"
            if en
            else "Quelle carte de crédit en Alberta n'a pas de frais annuels et le taux d'intérêt le plus bas ?",
            "tool": "fcac_search_credit_cards",
            "html": card_html,
            "code": rows(
                [(re.sub("[®™]", "", c["name"]), pct(c["purchase_rate"])) for c in short_names[:3]]
            ),
            "cite": "source · Financial Consumer Agency of Canada"
            if en
            else "source · Agence de la consommation en matière financière du Canada",
        },
        {
            "label": "Immigration",
            "client": "Cursor",
            "user": "When was the last Express Entry draw, and how high was the cutoff?"
            if en
            else "Quand a eu lieu le dernier tirage Entrée express, et quel était le score minimal ?",
            "tool": "ircc_get_latest_express_entry_round",
            "html": draw_html,
            "code": rows(
                [
                    ("draw" if en else "tirage", f"#{rnd['draw_number']}"),
                    ("invitations", number(rnd["invitations_issued"], lang)),
                    ("CRS" if en else "SGC", number(rnd["crs_cutoff"], lang)),
                ]
            ),
            "cite": "source · Immigration, Refugees and Citizenship Canada"
            if en
            else "source · Immigration, Réfugiés et Citoyenneté Canada",
        },
        {
            "label": "Federal budget" if en else "Budget fédéral",
            "client": "Claude Code",
            "user": f"What deficit does the Parliamentary Budget Officer expect for {fiscal_year}?"
            if en
            else "Quel déficit le directeur parlementaire du budget prévoit-il pour "
            f"{fiscal_year} ?",
            "tool": "pbo_get_publication",
            "html": budget_html,
            # The year before the one asked about, that year, and the year after.
            "code": rows(
                [(year, number(value, lang, 1)) for year, value in balance[max(at - 1, 0) : at + 2]]
            ),
            "cite": "source · Parliamentary Budget Officer"
            if en
            else "source · Directeur parlementaire du budget",
        },
    ]
    if not en:
        # french_typography() skips <script> content, and site.js puts these strings on
        # the page as they are (text and innerHTML), so they are spaced before they are
        # serialised. Only the strings a reader sees: not the tool name or the client.
        examples = [
            {
                **ex,
                "user": french_punctuation(ex["user"]),
                "html": french_fragment(ex["html"]),
                "code": french_punctuation(ex["code"]),
                "cite": french_punctuation(ex["cite"]),
            }
            for ex in examples
        ]
    payload = json.dumps(examples, ensure_ascii=False).replace("</", "<" + chr(92) + "/")
    calling = "calling" if en else "appel de"
    heading = "MapleStats MCP"
    tabs = "".join(
        f'<button type="button" class="ask-tab" aria-pressed="false" data-ask-tab="{n}">'
        f"<span>{esc(ex['label'])}</span><i></i></button>"
        for n, ex in enumerate(examples)
    )
    pause, play = ("Pause", "Play") if en else ("Pause", "Lecture")
    return {
        "chat_demo": (
            f'<div class="ask" data-ask="{lang}" data-calling="{calling}">'
            '<div class="ask-bar"><span class="ask-lights"><i></i><i></i><i></i></span>'
            '<span class="ask-title" data-ask-title=""></span>'
            f'<button type="button" class="ask-pause" aria-pressed="false" data-ask-pause="" '
            f'data-pause="{pause}" data-play="{play}">{pause}</button>'
            f'<span class="ask-mcp">{heading}</span></div>'
            '<div class="ask-stage" data-ask-stage=""></div>'
            f'<div class="ask-tabs">{tabs}</div>'
            f'<script type="application/json" data-ask-examples="">{payload}</script></div>'
        )
    }


def counter_list(items: list[tuple[int, str]], lang: Lang) -> str:
    """Big numbers that count up once scrolled into view (assets/charts.js)."""
    cells = "".join(
        f'<li><span class="counter-n" data-count="">{number(n, lang)}</span>'
        f'<span class="counter-l">{esc(text)}</span></li>'
        for n, text in sorted(items, key=lambda item: -item[0])
    )
    return f'<ul class="counters" data-counters="">{cells}</ul>'


def finale_context(counts: dict[str, Any], modules: list[ModuleDoc], lang: Lang) -> dict[str, str]:
    """The square: every publisher inscribed, the tools as segments by subject."""
    en = lang == "en"
    tools = sum(len(m.tools) for m in modules)
    # The same count as the Sources page: national and international modules
    # plus local sources.
    national = [m for m in modules if m.source.level in ("national", "international")]
    sources = len(national) + coverage_counts()["local_source_count"]
    outer = sorted({m.source.short(lang) for m in national}, key=alphabetical)
    # One name per national source, so the square counts what the Sources
    # section counts; sibling modules of one publisher need distinct shorts.
    if len(outer) != len(national):
        raise SystemExit("two national sources share a short name; give each its own")
    by_subject: dict[str, int] = {}
    for module in modules:
        source = module.source
        key = source.domain if source.level in ("national", "international") else source.level
        if key:
            by_subject[key] = by_subject.get(key, 0) + len(module.tools)
    arcs = []
    for short_en, short_fr, keys in SQUARE_GROUPS:
        members = [(DOMAINS.get(k) or LEVELS[k])[0 if en else 1] for k in keys]  # type: ignore[index]
        count = sum(by_subject.get(k, 0) for k in keys)
        short = short_en if en else short_fr
        listed = ", ".join(m[0].lower() + m[1:] for m in members)
        arcs.append((short, f"{short}: {listed}", count))
    arcs.sort(key=lambda arc: -arc[2])
    # Every tool is either in an arc or is one of MapleStats' own (the
    # planner and the script writer), counted only in the centre figure.
    grouped = {k for _, _, keys in SQUARE_GROUPS for k in keys}
    assert set(by_subject) - grouped <= {"utility"}, set(by_subject) - grouped
    label = (
        f"The square: {len(outer)} federal and international publishers around the outside, "
        "the provinces and "
        f"cities with local sources inside, and {tools} tools as segments by subject"
        if en
        else f"Le carré : {len(outer)} éditeurs fédéraux et internationaux à l'extérieur, "
        "les provinces et les "
        f"villes dotées de sources locales à l'intérieur, et {tools} outils en segments par sujet"
    )
    micro = load_case("micro")["calls"][0]["response"]
    items = [
        (
            load_case("patents")["calls"][0]["response"]["total_matched"],
            "patents" if en else "brevets",
        ),
        (
            micro["unweighted_n"],
            "census records in one tabulation"
            if en
            else "fiches du recensement dans une totalisation",
        ),
        (
            counts["boc_search_series"]["total_count"],
            "Bank of Canada series" if en else "séries de la Banque du Canada",
        ),
        (
            counts["wds_search_cubes"]["total_count"],
            "Statistics Canada tables" if en else "tableaux de Statistique Canada",
        ),
        (
            counts["borealis_odesi_search_datasets"]["total_matched"],
            "microdata files" if en else "fichiers de microdonnées",
        ),
        (
            load_case("cards")["calls"][0]["response"]["total_matched"],
            "credit cards" if en else "cartes de crédit",
        ),
        (
            counts["ircc_monthly_list_tables"]["returned_count"],
            "current IRCC tables" if en else "tableaux d'IRCC à jour",
        ),
        (
            load_case("housing")["calls"][1]["response"]["total_count"],
            "CMHC data categories" if en else "catégories de données de la SCHL",
        ),
    ]
    return {
        "chart_square": chart_table(
            charts.square_chart(
                outer,
                square_places(lang),
                arcs,
                centre=str(sources),
                centre_lines=(
                    "sources,",
                    "one connection" if en else "une connexion",
                ),
                label=label,
                centre_art=(SITE / "_partials" / "logo.html").read_text(encoding="utf-8").strip(),
            ),
            "square",
            lang,
            (
                f"The {tools} tools by subject (the segments); MapleStats' own tools are counted only in the total"
                if en
                else f"Les {tools} outils par sujet (les segments); les outils propres à MapleStats ne comptent que dans le total"
            ),
            ("Subject", "Tools") if en else ("Sujet", "Outils"),
            charts.square_rows(arcs, lambda v: number(v, lang)),
        ),
        "square_federal": str(len(outer)),
        "counters": counter_list(items, lang),
    }


NUMBER_WORDS: dict[Lang, tuple[str, ...]] = {
    "en": (
        *("zero", "one", "two", "three", "four", "five", "six"),
        *("seven", "eight", "nine", "ten", "eleven", "twelve"),
    ),
    "fr": (
        *("zéro", "un", "deux", "trois", "quatre", "cinq", "six"),
        *("sept", "huit", "neuf", "dix", "onze", "douze"),
    ),
}


def case_context(lang: Lang, modules: list[ModuleDoc]) -> dict[str, str]:
    context: dict[str, str] = {}
    builders = {
        "pumf": pumf_context,
        "ircc": ircc_context,
        "housing": housing_context,
        "micro": micro_context,
        "cards": cards_context,
        "rrsp": rrsp_context,
        "curve": curve_context,
        "patents": patents_context,
        "boc": boc_context,
    }
    for key in CASE_KEYS:
        # A French capture of the same call (the tool's lang="fr"), where the
        # server has French to give, replaces the English one on French pages.
        french = lang == "fr" and (CASES_DIR / f"{key}_fr.json").exists()
        case = load_case(f"{key}_fr" if french else key)
        context.update(builders[key](case, lang))
        context[f"how_{key}"] = how_block(case, key, lang)
    counts = {call["name"]: call["response"] for call in load_case("counts")["calls"]}
    context["count_pumf"] = number(counts["borealis_odesi_search_datasets"]["total_matched"], lang)
    context["count_ircc"] = number(counts["ircc_monthly_list_tables"]["returned_count"], lang)
    context["count_tables"] = number(counts["wds_search_cubes"]["total_count"], lang)
    context["count_series"] = number(counts["boc_search_series"]["total_count"], lang)
    context["cases_captured"] = long_date(load_case("counts")["captured"], lang)
    # "Eight questions", "the other seven": counted from CASE_KEYS, in words.
    words = NUMBER_WORDS[lang]
    context["cases_word"] = words[len(CASE_KEYS)]
    context["cases_word_cap"] = words[len(CASE_KEYS)].capitalize()
    context["others_word"] = words[len(CASE_KEYS) - 1]
    context.update(finale_context(counts, modules, lang))
    context.update(chat_demo_context(lang))
    return context


# --------------------------------------------------------------------------
# The Statistics Canada page (site/statcan.html): a post that walks through
# recorded calls (site/_data/cases/statcan.json, macro.json and pumf.json),
# with counts from the registry and variance methods from the PUMF module.
# Every code box on it is cut from a recording here, never typed by hand.
# --------------------------------------------------------------------------

# Every statcan/<family>/ folder in one group, for the family list at the
# end of the post; statcan_context() fails the build when one is missing.
STATCAN_GROUPS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Tables and time series",
        "Tableaux et séries chronologiques",
        ("wds", "sdmx", "sdmx_spaces", "delta", "cimt"),
    ),
    (
        "Census",
        "Recensement",
        ("census_profile", "census_profile_archive"),
    ),
    ("Microdata", "Microdonnées", ("pumf",)),
    (
        "Geography and open databases",
        "Géographie et bases de données ouvertes",
        ("geo", "geosuite", "lode"),
    ),
    ("Businesses", "Entreprises", ("ownership",)),
    ("Classifications", "Classifications", ("rdaas",)),
    ("Indicators", "Indicateurs", ("indicators", "sdg")),
    (
        "Releases, catalogues and methods",
        "Diffusions, catalogues et méthodes",
        ("daily", "concepts", "surveys", "access"),
    ),
)

# The file each verified variance method in statcan/pumf/tabulate.py covers,
# keyed by its url_marker; the build fails when a method has no entry.
VARIANCE_FILES: dict[str, tuple[str, str]] = {
    "cen21_ind_": (
        "2021 Census, individuals file (98M0001X)",
        "Recensement de 2021, fichier des particuliers (98M0001X)",
    ),
    "/89m0025x/2022001/2024.zip": (
        "Employment Insurance Coverage Survey, 2024 (89M0025X)",
        "Enquête sur la couverture de l'assurance-emploi, 2024 (89M0025X)",
    ),
    "/14-25-0001/2026001/2024-2025.zip": (
        "CSWC, 2024-2025 (14-25-0001)",
        "CSWC, 2024-2025 (14-25-0001)",
    ),
    "/71m0001x/": (
        "Labour Force Survey, every monthly file (71M0001X)",
        "Enquête sur la population active, chaque fichier mensuel (71M0001X)",
    ),
}

# The search_tools query the post shows, and the tool its text says the
# ranking offers; the build fails if that tool drops out of the results.
STATCAN_SEARCH: dict[Lang, str] = {
    "en": "search StatCan tables",
    "fr": "chercher un tableau Statistique Canada",
}
STATCAN_SEARCH_PICK = "wds_search_cubes"

# Names in <code> that look like StatCan, CKAN or Toronto tools (statcan.html
# and toronto.html). The first mention of each real tool becomes a link to it;
# one the server does not have fails the build.
_STATCAN_PREFIXES = ("wds_", "sdmx_", "rdaas_", "statcan_", "cimt_", "ckan_", "toronto_")
_CODE_NAME = re.compile(r"<code>([a-z][a-z0-9_]*[a-z0-9])</code>")


def link_tools(text: str, tools: set[str], root: str) -> str:
    seen: set[str] = set()

    def one(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in tools:
            if name.startswith(_STATCAN_PREFIXES):
                raise SystemExit(f"a page names a tool the server does not have: {name}")
            return match.group(0)
        if name in seen:
            return match.group(0)
        seen.add(name)
        return f'<a href="{tool_href(name, root)}"><code>{esc(name)}</code></a>'

    return _CODE_NAME.sub(one, text)


# A trimmed code box marks what it leaves out with a comment line: a string
# item in a list, or a value under this key in an object.
_MORE = "\x00more"


def _json_parts(value: Any, depth: int, flat: int) -> str:
    """Indented JSON; containers `flat` levels down and deeper stay on one line."""
    if not isinstance(value, (dict, list)) or not value or depth >= flat:
        return json.dumps(value, ensure_ascii=False)
    pad = "  " * (depth + 1)
    pairs = list(value.items()) if isinstance(value, dict) else [(None, v) for v in value]
    items: list[tuple[str, bool]] = []
    for key, item in pairs:
        if key == _MORE:
            items.append((f"{pad}// {item}", True))
        elif isinstance(item, str) and item.startswith(_MORE):
            items.append((f"{pad}// {item[len(_MORE) :]}", True))
        else:
            label = f"{json.dumps(key, ensure_ascii=False)}: " if key is not None else ""
            items.append((pad + label + _json_parts(item, depth + 1, flat), False))
    lines = []
    for n, (text, comment) in enumerate(items):
        later = any(not c for _, c in items[n + 1 :])
        lines.append(text + ("," if not comment and later else ""))
    brackets = "{}" if isinstance(value, dict) else "[]"
    return brackets[0] + "\n" + "\n".join(lines) + "\n" + "  " * depth + brackets[1]


def post_json(value: Any, flat: int = 1) -> str:
    """`value` as indented, highlighted JSON, with its // comment lines."""
    out = []
    for line in _json_parts(value, 0, flat).split("\n"):
        if line.lstrip().startswith("// "):
            indent = len(line) - len(line.lstrip())
            out.append(f'{line[:indent]}<span class="s-com">{esc(line.lstrip())}</span>')
        else:
            out.append(highlight_json(line))
    return "\n".join(out)


def _call_box(
    call: dict[str, Any],
    response: Any,
    lang: Lang,
    *,
    request_flat: int = 1,
    response_flat: int = 2,
) -> str:
    """One recorded call: its call_tool request, then `response`, the part
    of the recorded response the box shows, named by the result's schema."""
    en = lang == "en"
    request = {"name": call["name"], "arguments": call["arguments"]}
    recorded = call["response"]
    schema = (recorded[0] if isinstance(recorded, list) else recorded)["provenance"]["schema_name"]
    shown = _strip_provenance(response, lang)
    return (
        '<figure class="panel post-call post-wide">'
        f'<figcaption class="panel-bar"><span>{"Request" if en else "Requête"}</span>'
        f'<code class="tag">call_tool</code></figcaption>'
        f"<pre><code>{post_json(request, request_flat)}</code></pre>"
        f'<div class="panel-bar"><span>{"Response, trimmed" if en else "Réponse, abrégée"}</span>'
        f'<code class="tag">{esc(schema)}</code></div>'
        f"<pre><code>{post_json(shown, response_flat)}</code></pre>"
        "</figure>"
    )


def _strip_provenance(value: Any, lang: Lang) -> Any:
    """Every box keeps the response's shape; the provenance keeps only its URL
    (or what a box chose to keep, when it already marks the rest)."""
    if isinstance(value, list):
        return [_strip_provenance(v, lang) for v in value]
    if isinstance(value, dict) and "provenance" in value and _MORE not in value["provenance"]:
        prov = value["provenance"]
        return {
            **{k: v for k, v in value.items() if k != "provenance"},
            "provenance": {"url": prov["url"], _MORE: _more_fields(len(prov) - 1, lang)},
        }
    return value


def _more_fields(count: int, lang: Lang) -> str:
    if lang == "en":
        return f"+ {count} more {'field' if count == 1 else 'fields'}"
    return f"+ {count} autre{'s' if count > 1 else ''} champ{'s' if count > 1 else ''}"


def _more_items(count: int, lang: Lang) -> str:
    """The comment a trimmed list ends on: '3 more' / '3 autres' ('1 autre')."""
    if lang == "en":
        return f"{_MORE}{count} more"
    return f"{_MORE}{count} autre{'s' if count > 1 else ''}"


def _excerpt(code: str, start: str, end: str | tuple[str, ...]) -> str:
    """The lines of a recorded script from the one starting with `start`
    through the next one starting with `end`; the build fails if either is gone."""
    lines = code.split("\n")
    first = next((n for n, line in enumerate(lines) if line.startswith(start)), None)
    if first is None:
        raise SystemExit(f"the recorded script no longer has a line starting {start!r}")
    last = next((n for n in range(first, len(lines)) if lines[n].startswith(end)), None)
    if last is None:
        raise SystemExit(f"the recorded script has no {end!r} after {start!r}")
    return "\n".join(lines[first : last + 1])


def _calls(key: str) -> dict[str, dict[str, Any]]:
    return {call["name"]: call for call in load_case(key)["calls"]}


def _search_box(names: list[str], query: str, lang: Lang) -> str:
    en = lang == "en"
    return (
        '<figure class="panel post-call">'
        f'<figcaption class="panel-bar"><span>{"Request" if en else "Requête"}</span>'
        '<code class="tag">search_tools</code></figcaption>'
        f"<pre><code>{post_json({'query': query})}</code></pre>"
        f'<div class="panel-bar"><span>{"Response: names only" if en else "Réponse : noms seulement"}</span>'
        f"<span>{'ranked when this page was built' if en else 'classement au moment de la génération'}</span></div>"
        f"<pre><code>{post_json(names)}</code></pre>"
        "</figure>"
    )


def statcan_snippets(lang: Lang) -> dict[str, str]:
    """The code boxes, cut from the recorded calls, and the numbers the text
    quotes from them."""
    en = lang == "en"
    suffix = "en" if en else "fr"
    calls = _calls("statcan")
    macro = _calls("macro")["wds_get_data_from_vectors"]
    pumf = _calls("pumf")["statcan_pumf_tabulate"]

    # Finding the table: the CPI table and the match after it.
    search = calls["wds_search_cubes"]
    cubes = search["response"]["cubes"]
    at = next((n for n, c in enumerate(cubes) if c["product_id"] == 18100004), None)
    if at is None:
        raise SystemExit("the recorded search no longer finds table 18100004")
    # The table's dimensions: two members each, in the page's language.
    meta = calls["wds_get_cube_metadata"]
    dims = meta["response"]["dimensions"]
    meta_shown = {
        "product_id": meta["response"]["product_id"],
        f"cube_title_{suffix}": meta["response"][f"cube_title_{suffix}"],
        "n_series": meta["response"]["n_series"],
        "dimensions": [
            {
                "dimension_position_id": d["dimension_position_id"],
                f"dimension_name_{suffix}": d[f"dimension_name_{suffix}"],
                "members": [
                    {
                        "member_id": m["member_id"],
                        "parent_member_id": m["parent_member_id"],
                        f"member_name_{suffix}": m[f"member_name_{suffix}"],
                    }
                    for m in d["members"][:2]
                ]
                + [
                    f"{_MORE}{d['member_count'] - 2} more members"
                    if en
                    else f"{_MORE}{d['member_count'] - 2} autres membres"
                ],
            }
            for d in dims
        ],
    }
    # The capture replaced the footnotes with their count (capture_cases.py).
    fields_meta = (set(meta["response"]) - {"footnote_count"}) | {"footnotes"}
    meta_shown[_MORE] = _more_fields(len(fields_meta - set(meta_shown)), lang)
    roots = [d["members"][0] for d in dims]
    if [m["member_id"] for m in roots] != [2, 2] or any(m["parent_member_id"] for m in roots):
        raise SystemExit("the text says member 2 is the root of both CPI dimensions; check it")
    combos = math.prod(d["member_count"] for d in dims)

    coord = calls["wds_get_series_info"]
    if coord["response"]["vector_id"] != macro["arguments"]["vector_ids"][0]:
        raise SystemExit("the coordinate call and the CPI call no longer name the same vector")

    # The CPI call from the demos: its latest month in full.
    # wds_get_data_from_vectors now answers {"series": [...], "failed": [], "provenance"};
    # the recorded call may predate that and be a bare list of series.
    recorded = macro["response"]
    series = recorded[0] if isinstance(recorded, list) else recorded["series"][0]
    if not isinstance(recorded, list):
        series = {**series, "provenance": recorded["provenance"]}
    obs = series["observations"]
    earlier = len(obs) - 1
    data_shown = [
        {
            "product_id": series["product_id"],
            "coordinate": series["coordinate"],
            "vector_id": series["vector_id"],
            "observations": [
                f"{_MORE}{earlier} earlier months" if en else f"{_MORE}{earlier} mois précédents",
                obs[-1],
            ],
            "provenance": series["provenance"],
        }
    ]
    last = obs[-1]
    if obs[0]["release_time"][:4] <= obs[0]["ref_period"][:4]:
        raise SystemExit("the text says the oldest recorded CPI month was re-released years later")

    sdmx = calls["sdmx_get_vector_data"]

    # The PUMF call: one bachelor's degree cell in full, then the bachelor's
    # rows of the first provinces as a table.
    cells = pumf["response"]["cells"]
    bachelor = [
        c for c in cells if any(g["variable"] == "HDGREE" and g["code"] == "9" for g in c["groups"])
    ]
    pumf_keys = ("data_file", "statistic", "weight", "unweighted_n", "weighted_total")
    pumf_shown = {
        **{k: pumf["response"][k] for k in pumf_keys},
        "cells": [
            bachelor[0],
            f"{_MORE}{len(cells) - 1} more cells"
            if en
            else f"{_MORE}{len(cells) - 1} autres cellules",
        ],
    }
    pumf_shown[_MORE] = "+ " + ", ".join(k for k in pumf["response"] if k not in pumf_shown)
    pumf_rows = bachelor[:5]
    heads = ("estimate", "standard_error", "cv", "unweighted_n", "low_count")
    body = "".join(
        "<tr>"
        f"<td>{esc(PR_NAMES[next(g['code'] for g in c['groups'] if g['variable'] == 'PR')][0 if en else 1])}</td>"
        f'<td data-label="estimate">{number(c["estimate"], lang, 2)}</td>'
        f'<td data-label="standard_error">{number(c["standard_error"], lang, 2)}</td>'
        f'<td data-label="cv">{number(c["cv"], lang, 3)}</td>'
        f'<td data-label="unweighted_n">{number(c["unweighted_n"], lang)}</td>'
        f'<td data-label="low_count"><code>{str(c["low_count"]).lower()}</code></td>'
        "</tr>"
        for c in pumf_rows
    )
    caption = (
        f"The bachelor's degree cells for the first {len(pumf_rows)} provinces in the response, rounded."
        if en
        else f"Les cellules du baccalauréat pour les {len(pumf_rows)} premières provinces de la réponse, arrondies."
    )
    pumf_table = (
        '<div class="table-wrap post-wide"><table class="params post-table post-cells">'
        f"<caption>{esc(caption)}</caption><thead><tr><th>Province</th>"
        + "".join(f"<th><code>{h}</code></th>" for h in heads)
        + f"</tr></thead><tbody>{body}</tbody></table></div>"
    )

    # From a call to a script: the lines of the recorded CPI scripts that
    # the text talks about.
    scripts = macro["scripts"]
    python = (
        _excerpt(scripts["python"], "with httpx.Client(", "raw_path.write_bytes(")
        + "\n\n# …\n\n"
        + _excerpt(scripts["python"], "# scalarFactorCode is", ")")
    )
    r_code = (
        # A capture from before 2026-10-03 calls get_cansim_vector() on one line;
        # later ones call get_cansim_vector_for_latest_periods() over several.
        _excerpt(scripts["r"], "data <- get_cansim_vector", ("data <- get_cansim_vector(c(", ")"))
        + "\n\n# …\n\n"
        # Since the 2026-11 capture the script keeps suppressed observations
        # instead of filtering them out, so the excerpt ends on that comment.
        + _excerpt(scripts["r"], "# cansim adds val_norm", "# Suppressed observations")
    )
    if "http2=True" not in python or "10 ** pl.col" not in python:
        raise SystemExit(
            "the text says the Python script sets http2=True and scales in a new column"
        )
    script_box = (
        '<figure class="panel post-wide post-script">'
        + script_tabs([("python", python), ("r", r_code)], "sc-rp")
        + "</figure>"
    )

    return {
        "sc_data_box": _call_box(macro, data_shown, lang, response_flat=4),
        "sc_pumf_box": _call_box(pumf, pumf_shown, lang, request_flat=3, response_flat=4),
        "sc_pumf_table": pumf_table,
        "sc_script_box": script_box,
        "sc_pumf_zip": esc(pumf["arguments"]["url"].rsplit("/", 1)[-1]),
        "sc_members_geo": number(dims[0]["member_count"], lang),
        "sc_members_prod": number(dims[1]["member_count"], lang),
        "sc_combos": number(combos, lang),
        "sc_n_series": number(meta["response"]["n_series"], lang),
        "sc_coord_in": esc(coord["arguments"]["coordinate"]),
        "sc_coord_out": esc(coord["response"]["coordinate"]),
        "sc_vector": str(coord["response"]["vector_id"]),
        "sc_latest_n": str(macro["arguments"]["latest_n"]),
        "sc_last_month": esc(month_name(last["ref_period"], lang)),
        "sc_last_release": esc(long_date(last["release_time"], lang)),
        # The oldest month in the recording, whose release_time is a later re-release.
        "sc_first_month": esc(month_name(obs[0]["ref_period"], lang)),
        "sc_first_release": esc(long_date(obs[0]["release_time"], lang)),
        "sc_sdmx_key": esc(sdmx["response"]["key"]),
        "sc_sdmx_url": esc(sdmx["response"]["provenance"]["url"]),
        "sc_search_coverage": esc(search["response"]["provenance"]["coverage"]),
        "sc_pumf_n": number(pumf["response"]["unweighted_n"], lang),
        "sc_pumf_weighted": number(pumf["response"]["weighted_total"], lang),
        "sc_pumf_cells": number(len(cells), lang),
    }


def _variance_table(lang: Lang) -> str:
    from maplestats_mcp.modules.statcan.pumf.tabulate import VARIANCE_METHODS

    en = lang == "en"
    head = (
        ("File", "Weight", "Replicates", "Standard error")
        if en
        else ("Fichier", "Poids", "Répliques", "Erreur-type")
    )
    rows = []
    for method in VARIANCE_METHODS:
        if method.url_marker not in VARIANCE_FILES:
            raise SystemExit(f"add {method.url_marker!r} to VARIANCE_FILES in build_site.py")
        name = VARIANCE_FILES[method.url_marker][0 if en else 1]
        divisor = number(method.divisor, lang)
        if method.centre == "mean":
            how = (
                f"Random groups: squared deviations from the replicates' mean, divided by {divisor}"
                if en
                else f"Groupes aléatoires : écarts au carré à la moyenne des répliques, divisés par {divisor}"
            )
        else:
            how = (
                f"Bootstrap: squared deviations from the full-sample estimate, divided by {divisor}"
                if en
                else f"Bootstrap : écarts au carré à l'estimation sur l'échantillon complet, divisés par {divisor}"
            )
        replicates = method.replicates
        if method.generated_replicates:
            # The LFS ships none: the guide's calibrated Poisson bootstrap is built here.
            how = (
                f"Calibrated Poisson bootstrap built by the server; {how[0].lower()}{how[1:]}"
                if en
                else f"Bootstrap de Poisson calé, construit par le serveur ; "
                f"{how[0].lower()}{how[1:]}"
            )
            named = "generated" if en else "générées"
        else:
            named = f"<code>{esc(replicates[0])}</code>–<code>{esc(replicates[-1])}</code>"
        rows.append(
            # data-label names each cell where the phone layout hides the header row.
            f"<tr><td>{esc(name)}</td>"
            f'<td data-label="{head[1]}"><code>{esc(method.main_weight)}</code></td>'
            f'<td data-label="{head[2]}">{named} '
            f'<span class="count">{number(method.replicate_count, lang)}</span></td>'
            f'<td data-label="{head[3]}">{esc(how)}</td></tr>'
        )
    caption = (
        "PUMF files with a standard-error method"
        if en
        else "Fichiers de microdonnées avec une méthode d'erreur-type"
    )
    return (
        '<div class="table-wrap post-wide"><table class="params post-table post-variance">'
        f'<caption class="sr">{caption}</caption><thead><tr>'
        + "".join(f"<th>{h}</th>" for h in head)
        + "</tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table></div>"
    )


def _family_list(by_family: dict[str, list[ToolDoc]], lang: Lang, root: str) -> str:
    en = lang == "en"
    groups = []
    for title_en, title_fr, families in STATCAN_GROUPS:
        items = []
        for family in families:
            names = [t.name for t in by_family[family]]
            title = FAMILIES[f"statcan/{family}"][0 if en else 1]
            items.append(
                f'<li><a href="{tool_href(names[0], root)}">{esc(title)}</a>'
                f'<code class="tag">{esc(_family_prefix(names, "statcan", family))}</code>'
                f'<span class="count">{len(names)}</span></li>'
            )
        groups.append(
            f'<div class="post-family"><h3>{esc(title_en if en else title_fr)}</h3>'
            f"<ul>{''.join(items)}</ul></div>"
        )
    return f'<div class="post-families post-wide">{"".join(groups)}</div>'


def statcan_context(
    modules: list[ModuleDoc], lang: Lang, root: str, searched: list[str]
) -> dict[str, str]:
    from maplestats_mcp.modules.statcan.pumf.tabulate import VARIANCE_METHODS
    from maplestats_mcp.modules.statcan.wds import constants as wds_constants

    module = next(m for m in modules if m.key == "statcan")
    by_family: dict[str, list[ToolDoc]] = {}
    for tool in module.tools:
        by_family.setdefault(tool.family, []).append(tool)
    grouped = [family for _, _, families in STATCAN_GROUPS for family in families]
    missing = sorted(set(by_family) - set(grouped))
    stale = sorted(set(grouped) - set(by_family))
    if missing or stale:
        raise SystemExit(f"STATCAN_GROUPS in build_site.py: add {missing}, remove {stale}")
    if STATCAN_SEARCH_PICK not in searched:
        raise SystemExit(
            f"search_tools no longer returns {STATCAN_SEARCH_PICK} for {STATCAN_SEARCH[lang]!r}; "
            "change STATCAN_SEARCH and the text around it"
        )
    census = next(m for m in VARIANCE_METHODS if m.url_marker == "cen21_ind_")
    return {
        "statcan_tool_count": str(len(module.tools)),
        "statcan_family_count": str(len(by_family)),
        "statcan_resources": _code_list(module.resources, lang),
        "statcan_variance_count": str(len(VARIANCE_METHODS)),
        "statcan_variance_table": _variance_table(lang),
        "statcan_families": _family_list(by_family, lang, root),
        "sc_search_tools_box": _search_box(searched, STATCAN_SEARCH[lang], lang),
        "sc_replicates": str(len(census.replicates)),
        "sc_replicate_first": esc(census.replicates[0]),
        "sc_replicate_last": esc(census.replicates[-1]),
        "sc_census_weight": esc(census.main_weight),
        "sc_census_divisor": number(census.divisor, lang),
        "sc_rate": number(wds_constants.RATE_LIMIT_PER_SECOND, lang),
        **statcan_snippets(lang),
    }


# --------------------------------------------------------------------------
# The City of Toronto page (site/toronto.html): a post that walks through the
# recorded calls in site/_data/cases/toronto.json. Toronto's data are in
# English only, so the French page shows the same recording with French text.
# Every code box and number on it is cut from that recording here, and the
# build fails when the recording no longer says what the text says.
# --------------------------------------------------------------------------

TORONTO_DATASET = "apartment-building-evaluation"
TORONTO_NEIGHBOURHOOD_ROWS = (
    "Rate of core housing need",
    "Number of households in core housing need",
    "Rate of unaffordable housing",
    "Rate of inadequate housing",
    "Rate of unsuitable housing",
)


def _toronto_calls() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    case = load_case("toronto")
    return case, case["calls"]


def toronto_context(modules: list[ModuleDoc], lang: Lang) -> dict[str, str]:
    en = lang == "en"
    case, calls = _toronto_calls()
    by = {(c["name"], bool(c["arguments"].get("query"))): c for c in calls}
    count = by[("ckan_search_datasets", False)]
    search = by[("ckan_search_datasets", True)]
    docs = by[("ckan_get_dataset_documents", True)]
    scores = by[("toronto_summarize_apartment_scores", False)]
    profile = by[("toronto_get_neighbourhood_profile", False)]
    rentals = by[("toronto_summarize_short_term_rentals", False)]

    toronto = next(m for m in modules if m.key == "toronto")
    ckan = next(m for m in modules if m.key == "ckan")

    # Finding the dataset: the first match, trimmed to what the text uses.
    package = search["response"]["packages"][0]
    if package["name"] != TORONTO_DATASET:
        raise SystemExit(f"the recorded search no longer finds {TORONTO_DATASET} first")
    keep = ("name", "title", "notes_excerpt", "update_frequency", "owner_unit",
            "datastore_resources", "landing_page_url")  # fmt: skip
    package_shown = {k: package[k] for k in keep}
    package_shown[_MORE] = _more_fields(len(package) - len(keep), lang)
    others = search["response"]["returned_count"] - 1
    search_shown = {
        "packages": [package_shown] + ([_more_items(others, lang)] if others else []),
        "total_count": search["response"]["total_count"],
        "provenance": search["response"]["provenance"],
    }

    # What the score means: the City's own notes on the score columns.
    doc = docs["response"]
    if "common areas" not in doc["description"]:
        raise SystemExit(
            "the text says RentSafeTO inspects common areas; the description no longer does"
        )
    current = doc["data_dictionary"][0]
    named = {f["name"]: f for f in current["fields"]}
    score_fields = [
        "CURRENT BUILDING EVAL SCORE",
        "PROACTIVE BUILDING SCORE",
        "CURRENT REACTIVE SCORE",
    ]
    missing = [n for n in score_fields if not (named.get(n) or {}).get("description")]
    if missing:
        raise SystemExit(f"the recorded field notes no longer describe {missing}")
    docs_shown = {
        "title": doc["title"],
        "about": {
            k: doc["about"][k] for k in ("refresh_rate", "owner_division") if k in doc["about"]
        },
        "data_dictionary": [
            {
                "resource_names": current["resource_names"],
                "fields": [
                    {
                        "name": n,
                        "description": named[n]["description"],
                        _MORE: _more_fields(2, lang),
                    }
                    for n in score_fields
                ],
                "fields_total": current["fields_total"],
            },
            _more_items(len(doc["data_dictionary"]) - 1, lang),
        ],
        "documents": [{k: d[k] for k in ("title", "url", "kind")} for d in doc["documents"][:2]]
        + ([_more_items(len(doc["documents"]) - 2, lang)] if len(doc["documents"]) > 2 else []),
        "notes": doc["notes"],
        "provenance": doc["provenance"],
    }
    docs_shown[_MORE] = _more_fields(len(set(doc) - set(docs_shown)), lang)

    # Scores by ward: every ward, as recorded.
    result = scores["response"]
    wards = result["groups"]
    means = sorted(wards, key=lambda g: g["mean_score"])
    if (
        means[0]["mean_score"] == means[1]["mean_score"]
        or means[-1]["mean_score"] == means[-2]["mean_score"]
    ):
        raise SystemExit("two wards tie for the lowest or highest mean score; reword the text")
    low, high = means[0], means[-1]
    if "not weighted by units" not in (result["provenance"]["limits"] or ""):
        raise SystemExit(
            "the text says ward means are not weighted by units; the tool no longer says so"
        )
    heads_en = ("Ward", "Buildings", "Units", "Mean", "Median", "Lowest")
    heads_fr = ("Quartier", "Immeubles", "Logements", "Moyenne", "Médiane", "Minimum")
    body = "".join(
        "<tr>"
        f"<td>{esc(g['key'])} {esc(g['label'])}</td>"
        f'<td data-label="{heads_en[1] if en else heads_fr[1]}">{number(g["buildings"], lang)}</td>'
        f'<td data-label="{heads_en[2] if en else heads_fr[2]}">{number(g["units"], lang)}</td>'
        f'<td data-label="{heads_en[3] if en else heads_fr[3]}">{number(g["mean_score"], lang, 1)}</td>'
        f'<td data-label="{heads_en[4] if en else heads_fr[4]}">{number(g["median_score"], lang, 1)}</td>'
        f'<td data-label="{heads_en[5] if en else heads_fr[5]}">{number(g["min_score"], lang)}</td>'
        "</tr>"
        for g in wards
    )
    caption = (
        f"RentSafeTO scores by ward, from {number(result['buildings'], lang)} buildings, "
        f"recorded {long_date(case['captured'], lang)}. Mean and median rounded to one decimal."
        if en
        else f"Notes RentSafeTO par quartier, pour {number(result['buildings'], lang)} immeubles, "
        f"enregistrées le {long_date(case['captured'], lang)}. Moyenne et médiane arrondies à une décimale."
    )
    scores_table = (
        '<div class="table-wrap post-wide"><table class="params post-table">'
        f"<caption>{esc(caption)}</caption><thead><tr>"
        + "".join(f"<th>{h}</th>" for h in (heads_en if en else heads_fr))
        + f"</tr></thead><tbody>{body}</tbody></table></div>"
    )

    # One neighbourhood beside the city.
    rows = {r["characteristic"]: r for r in profile["response"]["rows"]}
    missing = [n for n in TORONTO_NEIGHBOURHOOD_ROWS if n not in rows]
    if missing:
        raise SystemExit(f"the recorded neighbourhood profile no longer has {missing}")
    blank = rows["Rate of core housing need"]
    if blank["value"] is not None or blank["city_value"] is None:
        raise SystemExit("the text says the City left Regent Park's core housing need rate blank")
    profile_shown = {
        "census_year": profile["response"]["census_year"],
        "neighbourhood": profile["response"]["neighbourhood"],
        "rows": [
            {k: rows[n][k] for k in ("characteristic", "value", "city_value")}
            for n in TORONTO_NEIGHBOURHOOD_ROWS
        ]
        + [
            f"{_MORE}{profile['response']['total_matched'] - len(TORONTO_NEIGHBOURHOOD_ROWS)} more rows"
            if en
            else f"{_MORE}{profile['response']['total_matched'] - len(TORONTO_NEIGHBOURHOOD_ROWS)} autres lignes"
        ],
        "provenance": profile["response"]["provenance"],
    }
    unaffordable = rows["Rate of unaffordable housing"]

    # Short-term rentals: the ward with the most registrations.
    str_result = rentals["response"]
    top = max(str_result["groups"], key=lambda g: g["registrations"])

    return {
        "to_captured": long_date(case["captured"], lang),
        "to_tool_count": str(len(toronto.tools)),
        "to_ckan_tool_count": str(len(ckan.tools)),
        "to_datasets": number(count["response"]["total_count"], lang),
        "to_search_box": _call_box(search, search_shown, lang, response_flat=3),
        "to_docs_box": _call_box(docs, docs_shown, lang, response_flat=5),
        "to_docs_listed": str(len(doc["documents"])),
        "to_score_fields": str(current["fields_total"]),
        "to_scores_table": scores_table,
        "to_buildings": number(result["buildings"], lang),
        "to_wards": str(len(wards)),
        "to_low_ward": esc(low["label"]),
        "to_low_mean": number(low["mean_score"], lang, 1),
        "to_high_ward": esc(high["label"]),
        "to_high_mean": number(high["mean_score"], lang, 1),
        "to_profile_box": _call_box(profile, profile_shown, lang, response_flat=3),
        "to_city_core": number(blank["city_value_number"], lang, 1),
        "to_unaff": number(unaffordable["value_number"], lang, 1),
        "to_unaff_city": number(unaffordable["city_value_number"], lang, 1),
        "to_str_total": number(str_result["registrations"], lang),
        "to_str_ward": esc(top["label"]),
        "to_str_count": number(top["registrations"], lang),
        "to_str_share": percent(top["share"] * 100, lang),
    }


# --------------------------------------------------------------------------
# The Pulse page (site/pulse.html): a running read on the Canadian economy,
# cut from site/_data/cases/pulse.json. The Website workflow re-records that
# file before each build (scripts/capture_cases.py pulse), so the page is as
# fresh as the last build; when a source is unreachable the committed file is
# used and the page says when it was recorded.
# --------------------------------------------------------------------------

PULSE_VECTORS = {
    "unemployment": 2062815,
    "employment": 2062811,
    "cpi": 41690973,
    "cpi_median": 108785714,
    "cpi_trim": 108785715,
    "gdp_monthly": 65201210,
    "starts": 52300157,
    "wage": 2132579,
    "gdp": 62305752,
    "fdd": 62305753,
}
MINUS = "−"


def _signed(text: str, value: float) -> str:
    """'+1.2%' / '−1.2%': a real minus sign, and no sign on a value shown as zero."""
    if text.lstrip("0.,%   kpb") == "":
        return text
    return ("+" if value > 0 else MINUS if value < 0 else "") + text


def _spct(value: float, lang: Lang, decimals: int = 1) -> str:
    return _signed(percent(abs(value), lang, decimals), round(value, decimals))


def _sbp(value: float, lang: Lang) -> str:
    """A change in basis points, with a sign."""
    whole = round(value)
    unit = "bp" if lang == "en" else f"{NBSP}pb"
    sign = "+" if whole > 0 else MINUS if whole < 0 else ""
    return f"{sign}{number(abs(whole), lang)}{' ' if lang == 'en' else ''}{unit}".replace(
        f" {NBSP}", NBSP
    )


def _quarter(iso: str, lang: Lang) -> str:
    q = (int(iso[5:7]) - 1) // 3 + 1
    return f"{'Q' if lang == 'en' else 'T'}{q} {iso[:4]}"


def _months_back(iso: str, n: int) -> str:
    y, m = int(iso[:4]), int(iso[5:7]) - n
    while m < 1:
        y, m = y - 1, m + 12
    return f"{y:04d}-{m:02d}-01"


def _pulse_series(case: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """StatCan series by vector id, and Bank of Canada series by name."""
    wds: dict[int, Any] = {}
    boc: dict[str, Any] = {}
    for call in case["calls"]:
        response = call["response"]
        if call["name"] == "wds_get_data_from_vectors":
            for s in response["series"]:
                obs = [(d[:10], float(v)) for d, v in s["observations"] if v is not None]
                wds[s["vector_id"]] = {**s, "points": sorted(obs)}
        elif call["name"] == "boc_get_observations":
            for name, s in response["series"].items():
                obs = [(d[:10], float(v)) for d, v in s["observations"] if v is not None]
                boc[name] = {**s, "points": sorted(obs)}
    by_key = {key: wds[vector] for key, vector in PULSE_VECTORS.items()}
    return by_key, boc


def _yoy(points: list[tuple[str, float]], months: int = 12) -> list[tuple[str, float]]:
    """Percent change over `months` months, for each point that has one."""
    values = dict(points)
    return [
        (d, (v / values[_months_back(d, months)] - 1) * 100)
        for d, v in points
        if _months_back(d, months) in values
    ]


def _steps(points: list[tuple[str, float]], months: int) -> list[tuple[str, float, float]]:
    """(date, value, previous value) for each point whose period before is present.

    A pair of points either side of a missing period would otherwise read as
    one period's change.
    """
    values = dict(points)
    return [
        (d, v, values[_months_back(d, months)])
        for d, v in points
        if _months_back(d, months) in values
    ]


def _on_or_before(points: list[tuple[str, float]], day: str) -> tuple[str, float]:
    return [p for p in points if p[0] <= day][-1]


def _on_common_day(
    first: list[tuple[str, float]], second: list[tuple[str, float]]
) -> list[tuple[str, float, float]]:
    """(day, first, second) for each day both series have."""
    values = dict(second)
    return [(d, v, values[d]) for d, v in first if d in values]


def _to_common_period(
    series: list[list[tuple[str, float]]], what: str, max_lag_months: int = 3
) -> list[list[tuple[str, float]]]:
    """Every place's points up to the latest period all have, with its year-ago value.

    The page prints one period for all places. A place whose latest value is late or
    suppressed would otherwise show an older figure under the newer month. A place
    further behind than `max_lag_months` stops the build, so the page keeps its last
    good data instead of moving every place back.
    """
    newest = max(points[-1][0] for points in series)
    dates = [{d for d, _ in points} for points in series]
    shared = set.intersection(*dates)
    usable = [d for d in shared if _months_back(d, 12) in shared]
    common = max(usable, default="")
    if common < _months_back(newest[:7] + "-01", max_lag_months):
        raise SystemExit(f"Pulse: {what} stops at {common} for one place, {newest} for others")
    return [[p for p in points if p[0] <= common] for points in series]


def _aligned(
    wds: dict[int, Any], vectors: dict[str, tuple[int, ...]], together: tuple[str, ...]
) -> dict[str, list[list[tuple[str, float]]]]:
    """Each indicator's points by place, to their common period.

    The indicators in `together` come from one survey, and the page prints one month for
    them, so they share it.
    """
    out: dict[str, list[list[tuple[str, float]]]] = {}
    joint = _to_common_period(
        [wds[v]["points"] for key in together for v in vectors[key]], " and ".join(together)
    )
    places = len(vectors[together[0]])
    for n, key in enumerate(together):
        out[key] = joint[n * places : (n + 1) * places]
    for key, ids in vectors.items():
        if key not in out:
            out[key] = _to_common_period([wds[v]["points"] for v in ids], key)
    return out


def _wds_cite(series: dict[str, Any], lang: Lang) -> str:
    ctx = series["context"]
    url = ctx["table_url"] if lang == "en" else ctx["table_url"].replace("/en/", "/fr/")
    word = "table" if lang == "en" else "tableau"
    return f'<a href="{esc(url)}">{word} {esc(ctx["table_id"])}</a>'


def _pulse_source(lang: Lang, statcan: list[dict[str, Any]], boc: list[str]) -> str:
    """'Source: Statistics Canada, table …; Bank of Canada Valet, series …'."""
    parts = []
    if statcan:
        tables: list[str] = []
        for s in statcan:
            cite = _wds_cite(s, lang)
            if cite not in tables:
                tables.append(cite)
        publisher = "Statistics Canada" if lang == "en" else "Statistique Canada"
        last = ("and " if lang == "en" else "et ") + tables[-1]
        listed = ", ".join(tables[:-1]) + ("," if len(tables) > 2 and lang == "en" else "")
        parts.append(
            f"{publisher}, {listed} {last}" if len(tables) > 1 else f"{publisher}, {tables[0]}"
        )
    if boc:
        publisher = "Bank of Canada" if lang == "en" else "Banque du Canada"
        names = ", ".join(f"<code>{esc(n)}</code>" for n in boc)
        page = "https://www.bankofcanada.ca/valet/docs" + ("" if lang == "en" else "?lang=fr")
        word = "series" if lang == "en" else "séries" if len(boc) > 1 else "série"
        parts.append(f'{publisher}, <a href="{page}">Valet</a>, {word} {names}')
    label = "Source:" if lang == "en" else f"Source{NBSP}:"
    return f'<span class="case-source">{label} {"; ".join(parts)}</span>'


def _thin(points: list[tuple[str, float]], most: int = 60) -> list[float]:
    """At most `most` values, evenly spaced and always ending on the latest."""
    step = max(1, -(-len(points) // most))
    return [v for _, v in points[::-1][::step]][::-1]


def _spark(values: list[float], bars: bool = False) -> str:
    """A small trend line (or bars) for an indicator tile, drawn in a 120 by 32 box.

    Decoration only: the tile's figures and the full chart below carry the data.
    """
    w, h, pad = 120.0, 32.0, 2.0
    lo, hi = min(values), max(values)
    if bars:
        lo, hi = min(lo, 0.0), max(hi, 0.0)
    span = (hi - lo) or 1.0

    def y(v: float) -> float:
        return pad + (hi - v) / span * (h - 2 * pad)

    parts = []
    if lo < 0 < hi:
        parts.append(
            f'<line class="pulse-spark-zero" x1="0" x2="{w:g}" y1="{y(0):.1f}" y2="{y(0):.1f}"/>'
        )
    if bars:
        slot = w / len(values)
        for i, v in enumerate(values):
            top, bottom = sorted((y(v), y(0)))
            cls = "pulse-spark-bar" + (" is-neg" if v < 0 else "")
            parts.append(
                f'<rect class="{cls}" x="{i * slot + slot * 0.15:.1f}" y="{top:.1f}" '
                f'width="{slot * 0.7:.1f}" height="{max(bottom - top, 0.8):.1f}"/>'
            )
    else:
        step = w / max(len(values) - 1, 1)
        line = " ".join(f"{i * step:.1f},{y(v):.1f}" for i, v in enumerate(values))
        parts.append(f'<polyline class="pulse-spark-line" points="{line}"/>')
        parts.append(
            f'<circle class="pulse-spark-dot" cx="{w:g}" cy="{y(values[-1]):.1f}" r="2.4"/>'
        )
    return (
        f'<svg class="pulse-spark" viewBox="0 0 {w:g} {h:g}" preserveAspectRatio="none" '
        f'aria-hidden="true" focusable="false">{"".join(parts)}</svg>'
    )


def _tile(
    label: str, value: str, period: str, note: str = "", spark: str = "", href: str = ""
) -> str:
    extra = f'<span class="pulse-tile-note">{note}</span>' if note else ""
    name = f'<a href="{href}">{label}</a>' if href else label
    return (
        f'<li class="pulse-tile"><span class="pulse-tile-label">{name}</span>'
        f'<span class="pulse-tile-value">{value}</span>{spark}'
        f'<span class="pulse-tile-period">{period}</span>{extra}</li>'
    )


def _figure(title: str, chart: str, source: str, ident: str = "", note: str = "") -> str:
    attr = f' id="{ident}"' if ident else ""
    lede = f'<p class="pulse-panel-note">{note}</p>' if note else ""
    return (
        f'<figure class="chart-wrap pulse-panel"{attr}><p class="pulse-chart-title">{esc(title)}</p>'
        f"{lede}{chart}<figcaption>{source}</figcaption></figure>"
    )


def pulse_context(lang: Lang) -> dict[str, str]:
    case = load_case("pulse")
    s, boc = _pulse_series(case)
    en = lang == "en"

    def mname(iso: str) -> str:
        return month_name(iso, lang)

    # Labour
    emp = s["employment"]["points"]
    emp_changes = [(d, (v - prev) * 1000) for d, v, prev in _steps(emp, 1)]
    emp_last_iso, emp_last = emp_changes[-1]
    emp_3m = sum(v for _, v in emp_changes[-3:]) / 3
    unemp = s["unemployment"]["points"]
    unemp_iso, unemp_last = unemp[-1]
    unemp_year_ago = dict(unemp)[_months_back(unemp_iso, 12)]
    wage_yoy = _yoy(s["wage"]["points"])
    # Prices
    cpi_yoy = _yoy(s["cpi"]["points"])
    cpi_iso, cpi_last = cpi_yoy[-1]
    trim = s["cpi_trim"]["points"][-1][1]
    median = s["cpi_median"]["points"][-1][1]
    # Output
    gdp = s["gdp"]["points"]
    gdp_growth = [(d, ((v / prev) ** 4 - 1) * 100) for d, v, prev in _steps(gdp, 3)]
    gdp_iso, gdp_last = gdp_growth[-1]
    gdp_4q = _yoy(gdp)[-1][1]
    fdd = s["fdd"]["points"]
    fdd_iso, fdd_now, fdd_prev = _steps(fdd, 3)[-1]
    fdd_last = ((fdd_now / fdd_prev) ** 4 - 1) * 100
    gdpm = s["gdp_monthly"]["points"]
    gdpm_iso, gdpm_now, gdpm_prev = _steps(gdpm, 1)[-1]
    gdpm_last = (gdpm_now / gdpm_prev - 1) * 100
    starts = s["starts"]["points"]
    starts_step = _steps(starts, 1)[-1]
    # Markets
    # The oldest of the latest years: in early January the dollar has a new-year
    # value a day before the yields do, and all are compared with one close.
    markets = ("BD.CDN.2YR.DQ.YLD", "BD.CDN.10YR.DQ.YLD", "BD.CDN.LONG.DQ.YLD")
    markets = (*markets, "BD.CDN.RRB.DQ.YLD", "FXUSDCAD")
    year = min(boc[name]["points"][-1][0][:4] for name in markets)
    year_end = f"{int(year) - 1}-12-31"

    def ytd(name: str) -> tuple[str, float, float]:
        pts = boc[name]["points"]
        return pts[-1][0], pts[-1][1], _on_or_before(pts, year_end)[1]

    ten_day, ten, ten_base = ytd("BD.CDN.10YR.DQ.YLD")
    # Differences between two yields use the days both have.
    long_rrb = _on_common_day(
        boc["BD.CDN.LONG.DQ.YLD"]["points"], boc["BD.CDN.RRB.DQ.YLD"]["points"]
    )
    long_day, long_, rrb = long_rrb[-1]
    _, long_base, rrb_base = [p for p in long_rrb if p[0] <= year_end][-1]
    fx_day, fx, fx_base = ytd("FXUSDCAD")
    cad, cad_base = 100 / fx, 100 / fx_base
    policy = boc["V39079"]["points"]
    policy_day, policy_last = policy[-1]
    policy_moves = [(b[0], b[1] - a[1]) for a, b in pairwise(policy) if a[1] != b[1]]
    bcpi_yoy = _yoy(boc["M.BCPI"]["points"])
    spread = [
        (d, (ten_ - two_) * 100)
        for d, ten_, two_ in _on_common_day(
            boc["BD.CDN.10YR.DQ.YLD"]["points"], boc["BD.CDN.2YR.DQ.YLD"]["points"]
        )
    ]
    spread_day, spread_last = spread[-1]
    spread_base = _on_or_before(spread, year_end)[1]
    # The charts start in January of the year before; earlier days are only bases.
    chart_start = f"{int(year) - 1}-01-01"
    ten_points = [p for p in boc["BD.CDN.10YR.DQ.YLD"]["points"] if p[0] >= chart_start]
    spread = [p for p in spread if p[0] >= chart_start]
    cad_points = [(d, 100 / v) for d, v in boc["FXUSDCAD"]["points"] if d >= chart_start]

    def pct(v: float) -> str:
        return percent(v, lang)

    k = "k" if en else NNBSP + "k"
    since_ye = (
        f"since 31 December {int(year) - 1}" if en else f"depuis le 31 décembre {int(year) - 1}"
    )
    this_year = f" in {year}" if en else f" en {year}"

    def jobs(v: float) -> str:
        return _signed(number(abs(v) / 1000, lang) + k, round(v / 1000))

    tiles = [
        _tile(
            "Real GDP" if en else "PIB réel",
            _spct(gdp_last, lang),
            f"{_quarter(gdp_iso, lang)}, {'annualized' if en else 'taux annualisé'}",
            spark=_spark([v for _, v in gdp_growth[-12:]], bars=True),
            href="#growth",
        ),
        _tile(
            "Domestic demand" if en else "Demande intérieure",
            _spct(fdd_last, lang),
            f"{_quarter(fdd_iso, lang)}, {'annualized' if en else 'taux annualisé'}",
            spark=_spark(
                [((v / prev) ** 4 - 1) * 100 for _, v, prev in _steps(fdd, 3)][-12:], bars=True
            ),
            href="#questions",
        ),
        _tile(
            "Monthly GDP" if en else "PIB mensuel",
            _spct(gdpm_last, lang),
            f"{mname(gdpm_iso)}, m/m" if en else f"{mname(gdpm_iso)}, d'un mois à l'autre",
            spark=_spark([(v / prev - 1) * 100 for _, v, prev in _steps(gdpm, 1)][-24:], bars=True),
            href="#growth",
        ),
        _tile(
            "Employment" if en else "Emploi",
            jobs(emp_last),
            mname(emp_last_iso),
            ("3-month avg " if en else "moyenne sur 3 mois ") + jobs(emp_3m),
            spark=_spark([v for _, v in emp_changes[-24:]], bars=True),
            href="#jobs",
        ),
        _tile(
            "Unemployment" if en else "Chômage",
            pct(unemp_last),
            mname(unemp_iso),
            (f"{pct(unemp_year_ago)} a year ago" if en else f"{pct(unemp_year_ago)} il y a un an"),
            spark=_spark([v for _, v in unemp[-36:]]),
            href="#unemployment",
        ),
        _tile(
            "CPI inflation" if en else "Inflation (IPC)",
            pct(cpi_last),
            mname(cpi_iso) + (", y/y" if en else ", sur 12 mois"),
            spark=_spark([v for _, v in cpi_yoy[-36:]]),
            href="#prices",
        ),
        _tile(
            "Core: trim / median" if en else "Fondamentale : tronquée / médiane",
            f"{pct(trim)} / {pct(median)}",
            mname(s["cpi_trim"]["points"][-1][0]) + (", y/y" if en else ", sur 12 mois"),
            spark=_spark([v for _, v in s["cpi_trim"]["points"][-36:]]),
            href="#prices",
        ),
        _tile(
            "Hourly wages" if en else "Salaire horaire",
            _spct(wage_yoy[-1][1], lang),
            mname(wage_yoy[-1][0]) + (", y/y" if en else ", sur 12 mois"),
            spark=_spark([v for _, v in wage_yoy[-36:]]),
        ),
        _tile(
            "Policy rate" if en else "Taux directeur",
            percent(policy_last, lang, 2),
            long_date(policy_day, lang),
            spark=_spark(
                _thin([p for p in policy if p[0] >= _months_back(policy_day[:7] + "-01", 36)])
            ),
            href="#rates",
        ),
        _tile(
            "10-year yield" if en else "Rendement à 10 ans",
            percent(ten, lang, 2),
            long_date(ten_day, lang),
            _sbp((ten - ten_base) * 100, lang) + this_year,
            spark=_spark(_thin(ten_points)),
            href="#yields",
        ),
        _tile(
            "2y–10y spread" if en else "Écart 2-10 ans",
            _sbp(spread_last, lang).lstrip("+"),
            long_date(spread_day, lang),
            _sbp(spread_last - spread_base, lang) + this_year,
            spark=_spark(_thin(spread)),
            href="#yields",
        ),
        _tile(
            "Canadian dollar" if en else "Dollar canadien",
            f"{number(cad, lang, 2)}{'¢ US' if en else NNBSP + '¢ US'}",
            long_date(fx_day, lang),
            _spct((cad / cad_base - 1) * 100, lang) + this_year,
            spark=_spark(_thin(cad_points)),
            href="#dollar",
        ),
        _tile(
            "Housing starts" if en else "Mises en chantier",
            number(starts[-1][1] * 1000, lang),
            mname(starts[-1][0]) + (", annual rate" if en else ", taux annuel"),
            _spct((starts_step[1] / starts_step[2] - 1) * 100, lang)
            + (" m/m" if en else " d'un mois à l'autre"),
            spark=_spark([v for _, v in starts[-36:]]),
            href="#housing",
        ),
        _tile(
            "Commodity prices" if en else "Prix des produits de base",
            _spct(bcpi_yoy[-1][1], lang),
            mname(bcpi_yoy[-1][0]) + (", y/y" if en else ", sur 12 mois"),
            spark=_spark([v for _, v in bcpi_yoy[-36:]]),
        ),
    ]

    # Charts. Dates in tooltips: ISO in English, written out in French.
    tip_m, tip_d = tip_date(lang, monthly=True), tip_date(lang, monthly=False)

    def chart(
        key: str, svg: str, caption: str, head: tuple[str, ...], rows: list[list[str]]
    ) -> str:
        return chart_table(svg, f"pulse-{key}", lang, caption, head, rows)

    date_head = "Date"
    month_head = "Month" if en else "Mois"
    cpi_points = cpi_yoy[-85:]
    cpi_label = (
        "Consumer Price Index, all-items, 12-month change, with the Bank of Canada's 1% to 3% control range"
        if en
        else "Indice des prix à la consommation, ensemble, variation sur 12 mois, avec la fourchette de maîtrise de 1 % à 3 % de la Banque du Canada"
    )
    chart_cpi = chart(
        "cpi",
        charts.line_chart(
            cpi_points,
            label=cpi_label,
            value_format=pct,
            x_tick_format=year_ticks,
            band=(1.0, 3.0, "Target range" if en else "Fourchette cible"),
            date_format=tip_m,
        ),
        cpi_label,
        (month_head, "CPI, y/y" if en else "IPC, sur 12 mois"),
        charts.time_rows(cpi_points, pct, mname),
    )

    unemp_label = (
        "Unemployment rate, Canada, seasonally adjusted, monthly"
        if en
        else "Taux de chômage, Canada, désaisonnalisé, mensuel"
    )
    chart_unemp = chart(
        "unemployment",
        charts.line_chart(
            unemp,
            label=unemp_label,
            value_format=pct,
            x_tick_format=year_ticks,
            date_format=tip_m,
        ),
        unemp_label,
        (month_head, "Rate" if en else "Taux"),
        charts.time_rows(unemp, pct, mname),
    )

    jobs_shown = emp_changes[-13:]
    cats = [f"{month_abbr(d, lang)} {d[2:4]}" for d, _ in jobs_shown]
    jobs_series: list[tuple[str, list[float | None]]] = [
        ("Employment change" if en else "Variation de l'emploi", [v for _, v in jobs_shown])
    ]
    jobs_label = (
        "Monthly change in employment, thousands of people, seasonally adjusted, last 13 months"
        if en
        else "Variation mensuelle de l'emploi, en milliers de personnes, désaisonnalisée, 13 derniers mois"
    )
    chart_jobs = chart(
        "jobs",
        charts.grouped_bars(cats, jobs_series, label=jobs_label, value_format=jobs),
        jobs_label,
        (month_head, "Change" if en else "Variation"),
        [[mname(d), jobs(v)] for d, v in jobs_shown],
    )

    gdp_shown = gdp_growth[-12:]
    gdp_cats = [_quarter(d, lang) for d, _ in gdp_shown]
    gdp_label = (
        "Real GDP growth, quarter over quarter at an annual rate, last 12 quarters"
        if en
        else "Croissance du PIB réel, d'un trimestre à l'autre au taux annuel, 12 derniers trimestres"
    )
    gdp_series: list[tuple[str, list[float | None]]] = [
        ("Real GDP" if en else "PIB réel", [v for _, v in gdp_shown])
    ]
    chart_gdp = chart(
        "gdp",
        charts.grouped_bars(gdp_cats, gdp_series, label=gdp_label, value_format=pct),
        gdp_label,
        ("Quarter" if en else "Trimestre", "Growth" if en else "Croissance"),
        charts.bar_rows(gdp_cats, gdp_series, pct),
    )

    def rate(v: float) -> str:
        return percent(v, lang, 2)

    policy_label = (
        f"Bank of Canada target for the overnight rate, daily since {policy[0][0][:4]}"
        if en
        else f"Taux cible du financement à un jour de la Banque du Canada, quotidien depuis {policy[0][0][:4]}"
    )
    chart_policy = chart(
        "policy",
        charts.step_chart(
            policy,
            label=policy_label,
            value_format=rate,
            x_tick_format=year_ticks,
            date_format=tip_d,
        ),
        policy_label,
        (date_head, "Rate" if en else "Taux"),
        charts.time_rows(policy, rate, lambda iso: long_date(iso, lang), steps=True),
    )

    tens = ten_points
    ten_label = (
        f"10-year Government of Canada benchmark bond yield, daily since January {int(year) - 1}"
        if en
        else f"Rendement de l'obligation de référence du gouvernement du Canada à 10 ans, quotidien depuis janvier {int(year) - 1}"
    )
    chart_ten = chart(
        "ten",
        charts.line_chart(
            tens,
            label=ten_label,
            value_format=rate,
            x_tick_format=lambda iso: (
                f"{month_abbr(iso, lang)} {iso[:4]}" if iso[5:7] in ("01", "07") else None
            ),
            date_format=tip_d,
        ),
        ten_label,
        (month_head, "Average yield" if en else "Rendement moyen"),
        [[mname(f"{m}-01"), rate(sum(vs) / len(vs))] for m, vs in _by_month(tens).items()],
    )

    cad_label = (
        f"Canadian dollar in US cents, Bank of Canada daily rate, since January {int(year) - 1}"
        if en
        else f"Dollar canadien en cents américains, taux quotidien de la Banque du Canada, depuis janvier {int(year) - 1}"
    )

    def cents(v: float) -> str:
        return f"{number(v, lang, 2)}{'¢' if en else NNBSP + '¢'}"

    chart_cad = chart(
        "cad",
        charts.line_chart(
            cad_points,
            label=cad_label,
            value_format=cents,
            x_tick_format=lambda iso: (
                f"{month_abbr(iso, lang)} {iso[:4]}" if iso[5:7] in ("01", "07") else None
            ),
            date_format=tip_d,
        ),
        cad_label,
        (month_head, "Average, US cents" if en else "Moyenne, cents US"),
        [[mname(f"{m}-01"), cents(sum(vs) / len(vs))] for m, vs in _by_month(cad_points).items()],
    )

    starts_k = [(d, v * 1000) for d, v in starts]
    starts_label = (
        "Housing starts, all areas, seasonally adjusted at annual rates, monthly"
        if en
        else "Mises en chantier, toutes les régions, désaisonnalisées au taux annuel, mensuel"
    )

    def units(v: float) -> str:
        return number(v, lang)

    chart_starts = chart(
        "starts",
        charts.line_chart(
            starts_k,
            label=starts_label,
            value_format=units,
            x_tick_format=year_ticks,
            date_format=tip_m,
        ),
        starts_label,
        (month_head, "Units" if en else "Logements"),
        charts.time_rows(starts_k, units, mname),
    )

    # What comes next: the calendar call in this page's language.
    calendar = next(
        c["response"]
        for c in case["calls"]
        if c["name"] == "statcan_daily_get_release_calendar" and c["arguments"]["lang"] == lang
    )
    # A build from an older capture leaves out the releases that have happened.
    # Statistics Canada releases at 8:30 Toronto time; after that, today's are out.
    now = datetime.now(ZoneInfo("America/Toronto"))
    out_until = now.date() if (now.hour, now.minute) >= (8, 30) else now.date() - timedelta(1)
    entries = [e for e in calendar["entries"] if e["release_date"] > out_until.isoformat()]
    upcoming = "".join(
        f'<li><time datetime="{e["release_date"]}">{esc(long_date(e["release_date"], lang))}</time>'
        f"<span>{esc(e['title'])}"
        + (f", {esc(e['reference_period'])}" if e.get("reference_period") else "")
        + "</span></li>"
        for e in entries[:6]
    )

    last_move_day, last_move = policy_moves[-1]
    return {
        "pulse_captured": esc(long_date(case["captured"], lang)),
        "pulse_calls": str(len(case["calls"])),
        "pulse_series": str(len(PULSE_VECTORS) + sum(1 for _ in boc)),
        "pulse_tiles": f'<ul class="pulse-tiles">{"".join(tiles)}</ul>',
        "pulse_upcoming": f'<ol class="pulse-upcoming">{upcoming}</ol>',
        "pulse_next": (
            esc(long_date(entries[0]["release_date"], lang))
            + f"<small>{esc(entries[0]['title'])}</small>"
            if entries
            else ("See the calendar" if en else "Voir le calendrier")
        ),
        "pulse_policy_day": esc(long_date(policy_day, lang)),
        # The four questions
        "pq_cpi": esc(pct(cpi_last)),
        "pq_cpi_month": esc(mname(cpi_iso)),
        "pq_trim": esc(pct(trim)),
        "pq_median": esc(pct(median)),
        "pq_jobs": esc(jobs(emp_last)),
        "pq_jobs_3m": esc(jobs(emp_3m)),
        "pq_unemp": esc(pct(unemp_last)),
        "pq_unemp_year": esc(pct(unemp_year_ago)),
        "pq_gdp": esc(_spct(gdp_last, lang)),
        "pq_gdp_4q": esc(_spct(gdp_4q, lang)),
        "pq_fdd": esc(_spct(fdd_last, lang)),
        "pq_gdp_quarter": esc(_quarter(gdp_iso, lang)),
        "pq_long": esc(_sbp((long_ - long_base) * 100, lang)),
        "pq_breakeven": esc(_sbp(((long_ - rrb) - (long_base - rrb_base)) * 100, lang)),
        "pq_real": esc(_sbp((rrb - rrb_base) * 100, lang)),
        "pq_since": esc(since_ye),
        "pq_bond_day": esc(long_date(long_day, lang)),
        "pq_policy": esc(rate(policy_last)),
        "pq_policy_move": esc(_sbp(last_move * 100, lang)),
        "pq_policy_move_day": esc(long_date(last_move_day, lang)),
        # Charts and their sources
        "pulse_chart_gdp": _figure(
            "Real GDP growth, annualized" if en else "Croissance du PIB réel, annualisée",
            chart_gdp,
            _pulse_source(lang, [s["gdp"]], []),
            "growth",
            "Quarter over quarter at an annual rate."
            if en
            else "D'un trimestre à l'autre, au taux annuel.",
        ),
        "pulse_chart_jobs": _figure(
            "Jobs added or lost each month" if en else "Emplois gagnés ou perdus chaque mois",
            chart_jobs,
            _pulse_source(lang, [s["employment"]], []),
            "jobs",
            "Labour Force Survey, thousands, seasonally adjusted."
            if en
            else "Enquête sur la population active, en milliers, désaisonnalisé.",
        ),
        "pulse_chart_unemp": _figure(
            "Unemployment rate" if en else "Taux de chômage",
            chart_unemp,
            _pulse_source(lang, [s["unemployment"]], []),
            "unemployment",
            f"Seasonally adjusted, since {unemp[0][0][:4]}."
            if en
            else f"Désaisonnalisé, depuis {unemp[0][0][:4]}.",
        ),
        "pulse_chart_cpi": _figure(
            "Consumer prices, 12-month change"
            if en
            else "Prix à la consommation, variation sur 12 mois",
            chart_cpi,
            _pulse_source(lang, [s["cpi"]], []),
            "prices",
            "Shaded: the Bank of Canada's 1% to 3% control range."
            if en
            else f"En ombré{NBSP}: la fourchette de maîtrise de 1{NNBSP}% à 3{NNBSP}% de la Banque du Canada.",
        ),
        "pulse_chart_policy": _figure(
            "Bank of Canada policy rate" if en else "Taux directeur de la Banque du Canada",
            chart_policy,
            _pulse_source(lang, [], ["V39079"]),
            "rates",
            f"Target for the overnight rate, since {policy[0][0][:4]}."
            if en
            else f"Taux cible du financement à un jour, depuis {policy[0][0][:4]}.",
        ),
        "pulse_chart_ten": _figure(
            "10-year Government of Canada bond yield"
            if en
            else "Rendement des obligations du Canada à 10 ans",
            chart_ten,
            _pulse_source(lang, [], ["BD.CDN.10YR.DQ.YLD"]),
            "yields",
            "A benchmark for long-term borrowing costs."
            if en
            else "Un repère pour le coût des emprunts à long terme.",
        ),
        "pulse_chart_cad": _figure(
            "Canadian dollar" if en else "Dollar canadien",
            chart_cad,
            _pulse_source(lang, [], ["FXUSDCAD"]),
            "dollar",
            "US cents per Canadian dollar." if en else "Cents américains par dollar canadien.",
        ),
        "pulse_chart_starts": _figure(
            "Housing starts, annual rate" if en else "Mises en chantier, taux annuel",
            chart_starts,
            _pulse_source(lang, [s["starts"]], []),
            "housing",
            "New homes begun, CMHC count, seasonally adjusted at annual rates."
            if en
            else "Logements commencés, compte de la SCHL, désaisonnalisés au taux annuel.",
        ),
        "pulse_tiles_source": _pulse_source(
            lang,
            [
                s[k]
                for k in (
                    "gdp",
                    "fdd",
                    "gdp_monthly",
                    "employment",
                    "cpi",
                    "cpi_trim",
                    "wage",
                    "starts",
                )
            ],
            ["V39079", "BD.CDN.2YR.DQ.YLD", "BD.CDN.10YR.DQ.YLD", "FXUSDCAD", "M.BCPI"],
        ),
        "how_pulse": how_block(case, "pulse", lang),
    }


# --------------------------------------------------------------------------
# The Pulse page's provinces and territories (site/pulse.html#provinces,
# #territories): the national read, geography by geography, cut from
# site/_data/cases/pulse_provincial.json and pulse_territorial.json
# (scripts/capture_cases.py; the Website workflow re-records both with
# pulse.json). Six Statistics Canada series per province: the Labour Force
# Survey's unemployment rate and employment, the CPI, housing starts,
# population and the average hourly wage. The territories are published
# differently (three-month averages, the capital's CPI, payroll earnings, no
# monthly housing starts), so they get their own series, and the coverage
# table says what each geography has and why. The picker (assets/pulse.js)
# shows one geography at a time; without JavaScript every one shows.
# --------------------------------------------------------------------------

# Pulse used to have a separate provincial page; its address sends visitors on.
REDIRECTS = {"pulse-provincial.html": "pulse.html#provinces"}


def _wds_by_vector(case: dict[str, Any]) -> dict[int, Any]:
    """A capture's StatCan series by vector id, with their points sorted."""
    wds: dict[int, Any] = {}
    for call in case["calls"]:
        if call["name"] == "wds_get_data_from_vectors":
            for s in call["response"]["series"]:
                obs = [(d[:10], float(v)) for d, v in s["observations"] if v is not None]
                wds[s["vector_id"]] = {**s, "points": sorted(obs)}
    return wds


# The figures a province or territory does not have, shown in place as greyed
# tiles: label, what is missing, and the coverage table's row that says why.
ABSENT_TILES: dict[str, dict[Lang, tuple[str, str, str]]] = {
    "gdp": {
        "en": ("Real GDP", "Annual only", "Statistics Canada publishes it once a year."),
        "fr": ("PIB réel", "Annuel seulement", "Statistique Canada le publie une fois par an."),
    },
    "starts": {
        "en": (
            "Housing starts",
            "No monthly series",
            "CMHC's monthly series covers the provinces.",
        ),
        "fr": (
            "Mises en chantier",
            "Pas de série mensuelle",
            "La série mensuelle de la SCHL couvre les provinces.",
        ),
    },
    "rates": {
        "en": ("Rates and the dollar", "National", "One central bank, one currency."),
        "fr": ("Taux et dollar", "National", "Une banque centrale, une monnaie."),
    },
}


def _absent_tile(key: str, lang: Lang) -> str:
    label, status, reason = ABSENT_TILES[key][lang]
    why = "Why" if lang == "en" else "Pourquoi"
    return (
        f'<li class="pulse-tile is-absent"><span class="pulse-tile-label">{esc(label)}</span>'
        f'<span class="pulse-tile-absent">{esc(status)}</span>'
        f'<span class="pulse-tile-period">{esc(reason)} <a href="#cov-{key}">{why}</a></span></li>'
    )


def _cite_list(items: list[tuple[str, dict[str, Any]]], lang: Lang) -> str:
    """Each figure's table, vector and release date."""
    publisher = "Statistics Canada" if lang == "en" else "Statistique Canada"
    word = "vector" if lang == "en" else "vecteur"
    released = "released" if lang == "en" else "diffusé le"
    return (
        "<ul>"
        + "".join(
            f"<li>{esc(label)}: {publisher}, {_wds_cite(s, lang)}, {word} "
            f"<code>v{s['vector_id']}</code>, {released} {esc(long_date(_released(s), lang))}</li>"
            for label, s in items
        )
        + "</ul>"
    )


# Canada first, then the provinces east to west: key, English, French, and
# the short forms the bar charts label with.
PROVINCES: tuple[tuple[str, str, str, str, str], ...] = (
    ("ca", "Canada", "Canada", "Canada", "Canada"),
    ("nl", "Newfoundland and Labrador", "Terre-Neuve-et-Labrador", "NL", "T.-N.-L."),
    ("pe", "Prince Edward Island", "Île-du-Prince-Édouard", "PE", "Î.-P.-É."),
    ("ns", "Nova Scotia", "Nouvelle-Écosse", "NS", "N.-É."),
    ("nb", "New Brunswick", "Nouveau-Brunswick", "NB", "N.-B."),
    ("qc", "Quebec", "Québec", "QC", "Qc"),
    ("on", "Ontario", "Ontario", "ON", "Ont."),
    ("mb", "Manitoba", "Manitoba", "MB", "Man."),
    ("sk", "Saskatchewan", "Saskatchewan", "SK", "Sask."),
    ("ab", "Alberta", "Alberta", "AB", "Alb."),
    ("bc", "British Columbia", "Colombie-Britannique", "BC", "C.-B."),
)
# One vector per entry of PROVINCES, found with wds_get_series_info. The
# population vectors are not in geography order (v3 is British Columbia).
PROVINCIAL_VECTORS: dict[str, tuple[int, ...]] = {
    "unemployment": (
        *(2062815, 2063004, 2063193, 2063382, 2063571, 2063760),
        *(2063949, 2064138, 2064327, 2064516, 2064705),
    ),
    "employment": (
        *(2062811, 2063000, 2063189, 2063378, 2063567, 2063756),
        *(2063945, 2064134, 2064323, 2064512, 2064701),
    ),
    "cpi": (
        *(41690973, 41691244, 41691379, 41691513, 41691648, 41691783),
        *(41691919, 41692055, 41692191, 41692327, 41692462),
    ),
    "starts": (
        *(52300157, 52300159, 52300160, 52300161, 52300162, 52300163),
        *(52300164, 52300166, 52300167, 52300168, 52300169),
    ),
    "population": (1, 2, 8, 9, 10, 11, 12, 13, 14, 15, 3),
    "wage": (
        *(2132579, 2135999, 2139419, 2142839, 2146259, 2149679),
        *(2153099, 2156519, 2159939, 2163359, 2166779),
    ),
}
PROVINCIAL_DEFAULT = "on"


def _released(series: dict[str, Any]) -> str:
    """The ISO release date inside a StatCan series' own citation."""
    found = re.search(r"Released (\d{4}-\d{2}-\d{2})", series["context"]["citation"])
    if not found:
        raise SystemExit(f"no release date in {series['context']['citation']!r}")
    return found.group(1)


def pulse_provincial_context(lang: Lang) -> dict[str, str]:
    case = load_case("pulse_provincial")
    en = lang == "en"
    wds = _wds_by_vector(case)

    def pick(indicator: str, i: int) -> dict[str, Any]:
        return wds[PROVINCIAL_VECTORS[indicator][i]]

    def mname(iso: str) -> str:
        return month_name(iso, lang)

    def pct(v: float) -> str:
        return percent(v, lang)

    k = "k" if en else NNBSP + "k"

    def thousands(v: float) -> str:
        return number(v, lang) + k

    def dollars(v: float) -> str:
        return f"${number(v, lang, 2)}" if en else f"{number(v, lang, 2)}{NBSP}$"

    yoy_tag = ", y/y" if en else ", sur 12 mois"

    # Every figure of every province, computed once.
    aligned = _aligned(wds, PROVINCIAL_VECTORS, ("unemployment", "employment", "wage"))
    figures: list[dict[str, Any]] = []
    for i in range(len(PROVINCES)):
        unemp = aligned["unemployment"][i]
        emp = aligned["employment"][i]
        cpi_yoy = _yoy(aligned["cpi"][i])
        wage = aligned["wage"][i]
        starts = aligned["starts"][i]
        pop = aligned["population"][i]
        figures.append(
            {
                "unemp": unemp,
                "unemp_ago": dict(unemp)[_months_back(unemp[-1][0], 12)],
                "emp": emp,
                "emp_yoy": _yoy(emp),
                "cpi_yoy": cpi_yoy,
                "wage": wage,
                "wage_yoy": _yoy(wage),
                "starts": starts,
                # Thousands of units, three-month average, in units.
                "starts_avg": sum(v for _, v in starts[-3:]) / 3 * 1000,
                "pop": pop,
                "pop_yoy": _yoy(pop),
            }
        )
    canada = figures[0]

    # The period each indicator is as of (the same for every province).
    as_of = {
        "unemp": canada["unemp"][-1][0],
        "emp": canada["emp_yoy"][-1][0],
        "cpi": canada["cpi_yoy"][-1][0],
        "wage": canada["wage_yoy"][-1][0],
        "starts": canada["starts"][-1][0],
        "pop": canada["pop"][-1][0],
    }

    def tiles_for(i: int) -> str:
        f = figures[i]
        ca = canada
        vs_canada = "Canada {}" if en else "Canada : {}"
        return "".join(
            [
                _tile(
                    "Unemployment" if en else "Chômage",
                    pct(f["unemp"][-1][1]),
                    mname(as_of["unemp"]),
                    vs_canada.format(pct(ca["unemp"][-1][1])),
                    _spark([v for _, v in f["unemp"][-36:]]),
                ),
                _tile(
                    "Employment" if en else "Emploi",
                    _spct(f["emp_yoy"][-1][1], lang),
                    mname(as_of["emp"]) + yoy_tag,
                    (
                        f"{thousands(f['emp'][-1][1])} employed"
                        if en
                        else f"{thousands(f['emp'][-1][1])} en emploi"
                    ),
                    _spark([v for _, v in f["emp_yoy"][-36:]]),
                ),
                _tile(
                    "CPI inflation" if en else "Inflation (IPC)",
                    pct(f["cpi_yoy"][-1][1]),
                    mname(as_of["cpi"]) + yoy_tag,
                    vs_canada.format(pct(ca["cpi_yoy"][-1][1])),
                    _spark([v for _, v in f["cpi_yoy"][-36:]]),
                ),
                _tile(
                    "Hourly wages" if en else "Salaire horaire",
                    _spct(f["wage_yoy"][-1][1], lang),
                    mname(as_of["wage"]) + yoy_tag,
                    (
                        f"{dollars(f['wage'][-1][1])} an hour"
                        if en
                        else f"{dollars(f['wage'][-1][1])} l'heure"
                    ),
                    _spark([v for _, v in f["wage_yoy"][-36:]]),
                ),
                _tile(
                    "Housing starts" if en else "Mises en chantier",
                    number(f["starts"][-1][1] * 1000, lang),
                    mname(as_of["starts"]) + (", annual rate" if en else ", taux annuel"),
                    ("3-month avg " if en else "moyenne sur 3 mois ")
                    + number(f["starts_avg"], lang),
                    _spark([v for _, v in f["starts"][-36:]]),
                ),
                _tile(
                    "Population",
                    number(f["pop"][-1][1], lang),
                    long_date(as_of["pop"], lang),
                    _spct(f["pop_yoy"][-1][1], lang) + (" y/y" if en else " sur 12 mois"),
                    _spark([v for _, v in f["pop_yoy"][-17:]]),
                ),
                _absent_tile("gdp", lang),
                _absent_tile("rates", lang),
            ]
        )

    def cite_list(i: int) -> str:
        """Each figure's table, vector and release date, for one province."""
        labels = {
            "unemployment": "Unemployment rate" if en else "Taux de chômage",
            "employment": "Employment" if en else "Emploi",
            "cpi": "CPI, all-items" if en else "IPC, ensemble",
            "wage": "Average hourly wage rate" if en else "Taux de salaire horaire moyen",
            "starts": "Housing starts" if en else "Mises en chantier",
            "population": "Population",
        }
        return _cite_list([(label, pick(key, i)) for key, label in labels.items()], lang)

    sections = []
    for i, (key, name_en, name_fr, _, _) in enumerate(PROVINCES):
        if i == 0:
            continue
        name = name_en if en else name_fr
        summary = f"Sources for {name}" if en else f"Sources pour {name}"
        sections.append(
            f'<section class="pp-prov" id="pp-{key}" data-geo="{key}" aria-labelledby="pp-{key}-h">'
            f'<h3 id="pp-{key}-h" class="pp-prov-name">{esc(name)}</h3>'
            f'<ul class="pulse-tiles">{tiles_for(i)}</ul>'
            f'<details class="pp-cite"><summary>{esc(summary)}</summary>{cite_list(i)}</details>'
            "</section>"
        )
    selector_options = "".join(
        f'<option value="{key}"{" selected" if key == PROVINCIAL_DEFAULT else ""}>'
        f"{esc(name_en if en else name_fr)}</option>"
        for key, name_en, name_fr, _, _ in PROVINCES[1:]
    )
    jump_links = " ".join(
        f'<a href="#pp-{key}">{esc(abbr_en if en else abbr_fr)}</a>'
        for key, _, _, abbr_en, abbr_fr in PROVINCES[1:]
    )

    # Comparison table: every geography, one row, the latest figure of each series.
    head = (
        ("Province", "Unemployment rate", "Employment, y/y", "CPI, y/y")
        + ("Hourly wages, y/y", "Housing starts, annual rate", "Population", "Population, y/y")
        if en
        else ("Province", "Taux de chômage", "Emploi, sur 12 mois", "IPC, sur 12 mois")
        + ("Salaire horaire, sur 12 mois", "Mises en chantier, taux annuel", "Population")
        + ("Population, sur 12 mois",)
    )
    rows = []
    for i, (key, name_en, name_fr, _, _) in enumerate(PROVINCES):
        f = figures[i]
        name = esc(name_en if en else name_fr)
        label = f"<strong>{name}</strong>" if i == 0 else f'<a href="#pp-{key}">{name}</a>'
        cells = [
            pct(f["unemp"][-1][1]),
            _spct(f["emp_yoy"][-1][1], lang),
            pct(f["cpi_yoy"][-1][1]),
            _spct(f["wage_yoy"][-1][1], lang),
            number(f["starts"][-1][1] * 1000, lang),
            number(f["pop"][-1][1], lang),
            _spct(f["pop_yoy"][-1][1], lang),
        ]
        rows.append(
            f'<tr><th scope="row">{label}</th>'
            + "".join(f'<td class="num">{esc(c)}</td>' for c in cells)
            + "</tr>"
        )
    caption = (
        "Latest figures by province, with Canada first"
        if en
        else "Derniers chiffres par province, le Canada en premier"
    )
    table = (
        f'<div class="table-wrap"><table class="chart-table pp-table"><caption>{caption}</caption>'
        "<thead><tr>"
        + "".join(
            f'<th scope="col"{"" if n == 0 else " class=" + chr(34) + "num" + chr(34)}>{esc(h)}</th>'
            for n, h in enumerate(head)
        )
        + "</tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table></div>"
    )
    periods = (
        f"Unemployment, employment and wages: {mname(as_of['unemp'])}. CPI: {mname(as_of['cpi'])}. "
        f"Housing starts: {mname(as_of['starts'])}. Population: {long_date(as_of['pop'], lang)}."
        if en
        else f"Chômage, emploi et salaires : {mname(as_of['unemp'])}. IPC : {mname(as_of['cpi'])}. "
        f"Mises en chantier : {mname(as_of['starts'])}. Population : {long_date(as_of['pop'], lang)}."
    )

    # Bar charts: one bar per province (Canada is in the table and the notes).
    provinces = PROVINCES[1:]
    cats = [abbr_en if en else abbr_fr for _, _, _, abbr_en, abbr_fr in provinces]
    full_names = [name_en if en else name_fr for _, name_en, name_fr, _, _ in provinces]
    province_head = "Province"

    def bars(
        ident: str,
        title: str,
        note: str,
        value_head: str,
        values: list[float],
        fmt: Callable[[float], str],
        source: list[dict[str, Any]],
        label: str,
    ) -> str:
        series: list[tuple[str, list[float | None]]] = [(value_head, list(values))]
        chart = chart_table(
            charts.grouped_bars(cats, series, label=label, value_format=fmt),
            f"pp-{ident}",
            lang,
            label,
            (province_head, value_head),
            [[name, fmt(v)] for name, v in zip(full_names, values, strict=True)],
        )
        return _figure(title, chart, _pulse_source(lang, source, []), f"pp-chart-{ident}", note)

    def canada_note(text: str, value: str) -> str:
        return f"{text} Canada: {value}." if en else f"{text} Canada : {value}."

    n = range(1, len(PROVINCES))
    chart_unemp = bars(
        "unemployment",
        "Unemployment rate" if en else "Taux de chômage",
        canada_note(
            f"Seasonally adjusted, {mname(as_of['unemp'])}."
            if en
            else f"Désaisonnalisé, {mname(as_of['unemp'])}.",
            pct(canada["unemp"][-1][1]),
        ),
        "Rate" if en else "Taux",
        [figures[i]["unemp"][-1][1] for i in n],
        pct,
        [pick("unemployment", 0)],
        "Unemployment rate by province, seasonally adjusted"
        if en
        else "Taux de chômage par province, désaisonnalisé",
    )
    chart_emp = bars(
        "employment",
        "Employment growth" if en else "Croissance de l'emploi",
        canada_note(
            f"Change since {mname(_months_back(as_of['emp'], 12))}."
            if en
            else f"Variation depuis {mname(_months_back(as_of['emp'], 12))}.",
            _spct(canada["emp_yoy"][-1][1], lang),
        ),
        "Change" if en else "Variation",
        [figures[i]["emp_yoy"][-1][1] for i in n],
        lambda v: _spct(v, lang),
        [pick("employment", 0)],
        "Employment, 12-month change by province, seasonally adjusted"
        if en
        else "Emploi, variation sur 12 mois par province, désaisonnalisé",
    )
    chart_cpi = bars(
        "cpi",
        "Consumer prices" if en else "Prix à la consommation",
        canada_note(
            f"12-month change, {mname(as_of['cpi'])}."
            if en
            else f"Variation sur 12 mois, {mname(as_of['cpi'])}.",
            pct(canada["cpi_yoy"][-1][1]),
        ),
        "CPI, y/y" if en else "IPC, sur 12 mois",
        [figures[i]["cpi_yoy"][-1][1] for i in n],
        pct,
        [pick("cpi", 0)],
        "Consumer Price Index, all-items, 12-month change by province"
        if en
        else "Indice des prix à la consommation, ensemble, variation sur 12 mois par province",
    )
    chart_wage = bars(
        "wage",
        "Hourly wages" if en else "Salaire horaire",
        canada_note(
            f"12-month change, {mname(as_of['wage'])}."
            if en
            else f"Variation sur 12 mois, {mname(as_of['wage'])}.",
            _spct(canada["wage_yoy"][-1][1], lang),
        ),
        "Change" if en else "Variation",
        [figures[i]["wage_yoy"][-1][1] for i in n],
        lambda v: _spct(v, lang),
        [pick("wage", 0)],
        "Average hourly wage rate, 12-month change by province"
        if en
        else "Taux de salaire horaire moyen, variation sur 12 mois par province",
    )
    chart_pop = bars(
        "population",
        "Population growth" if en else "Croissance de la population",
        canada_note(
            f"Change since {long_date(_months_back(as_of['pop'], 12), lang)}."
            if en
            else f"Variation depuis le {long_date(_months_back(as_of['pop'], 12), lang)}.",
            _spct(canada["pop_yoy"][-1][1], lang),
        ),
        "Change" if en else "Variation",
        [figures[i]["pop_yoy"][-1][1] for i in n],
        lambda v: _spct(v, lang),
        [pick("population", 0)],
        "Population, 12-month change by province, quarterly estimates"
        if en
        else "Population, variation sur 12 mois par province, estimations trimestrielles",
    )

    return {
        "pp_captured": esc(long_date(case["captured"], lang)),
        "pp_calls": str(len(case["calls"])),
        "pp_series": str(sum(len(v) for v in PROVINCIAL_VECTORS.values())),
        "pp_selector": (
            '<select id="pp-select" name="province" aria-label="Province">'
            f"{selector_options}</select>"
        ),
        "pp_jump": f'<p class="geo-jump">{jump_links}</p>',
        "pp_provinces": "".join(sections),
        "pp_table": table,
        "pp_periods": esc(periods),
        "pp_chart_unemployment": chart_unemp,
        "pp_chart_employment": chart_emp,
        "pp_chart_cpi": chart_cpi,
        "pp_chart_wage": chart_wage,
        "pp_chart_population": chart_pop,
        "pp_default": PROVINCIAL_DEFAULT,
        "how_pp": how_block(case, "pp", lang),
    }


# The territories west to east: key, English, French, and the capital whose
# CPI stands for the territory.
TERRITORIES: tuple[tuple[str, str, str, str], ...] = (
    ("yt", "Yukon", "Yukon", "Whitehorse"),
    ("nt", "Northwest Territories", "Territoires du Nord-Ouest", "Yellowknife"),
    ("nu", "Nunavut", "Nunavut", "Iqaluit"),
)
# One vector per territory, in TERRITORIES order; earnings has Canada first.
TERRITORIAL_VECTORS: dict[str, tuple[int, ...]] = {
    "unemployment": (46438777, 46438879, 99443852),
    "employment": (46438735, 46438837, 99443822),
    "cpi": (41692598, 41692722, 41713432),
    "earnings": (79311153, 79311439, 79311465, 79311491),
    "population": (4, 6, 7),
}
TERRITORIAL_DEFAULT = "yt"


def pulse_territorial_context(lang: Lang) -> dict[str, str]:
    case = load_case("pulse_territorial")
    en = lang == "en"
    wds = _wds_by_vector(case)
    # Canada's figures for comparison come from the provincial capture.
    national = _wds_by_vector(load_case("pulse_provincial"))

    def pick(indicator: str, i: int) -> dict[str, Any]:
        vectors = TERRITORIAL_VECTORS[indicator]
        return wds[vectors[i + 1 if indicator == "earnings" else i]]

    def mname(iso: str) -> str:
        return month_name(iso, lang)

    def pct(v: float) -> str:
        return percent(v, lang)

    k = "k" if en else NNBSP + "k"
    yoy_tag = ", y/y" if en else ", sur 12 mois"

    def dollars(v: float) -> str:
        return f"${number(v, lang)}" if en else f"{number(v, lang)}{NBSP}$"

    aligned = _aligned(
        wds,
        {k: vectors[-len(TERRITORIES) :] for k, vectors in TERRITORIAL_VECTORS.items()},
        ("unemployment", "employment"),
    )
    figures: list[dict[str, Any]] = []
    for i in range(len(TERRITORIES)):
        unemp = aligned["unemployment"][i]
        emp = aligned["employment"][i]
        earn = aligned["earnings"][i]
        pop = aligned["population"][i]
        figures.append(
            {
                "unemp": unemp,
                "unemp_ago": dict(unemp)[_months_back(unemp[-1][0], 12)],
                "emp": emp,
                "emp_yoy": _yoy(emp),
                "cpi_yoy": _yoy(aligned["cpi"][i]),
                "earn": earn,
                "earn_yoy": _yoy(earn),
                "pop": pop,
                "pop_yoy": _yoy(pop),
            }
        )
    first = figures[0]
    as_of = {
        "unemp": first["unemp"][-1][0],
        "cpi": first["cpi_yoy"][-1][0],
        "earn": first["earn_yoy"][-1][0],
        "pop": first["pop"][-1][0],
    }
    start, end = _months_back(as_of["unemp"], 2), as_of["unemp"]
    span = f"{month_abbr(start, lang)} {'to' if en else 'à'} {month_abbr(end, lang)} {end[:4]}"
    three_months = f"Average, {span}" if en else f"Moyenne, {span}"

    # Canada, for the notes and the table.
    # Canada as of the territories' own periods, which can be a month behind.
    def canada_to(points: list[tuple[str, float]], key: str) -> list[tuple[str, float]]:
        return [p for p in points if p[0] <= as_of[key]]

    def canadian(indicator: str, key: str) -> list[tuple[str, float]]:
        return canada_to(national[PROVINCIAL_VECTORS[indicator][0]]["points"], key)

    canada_unemp = canadian("unemployment", "unemp")
    canada_emp_yoy = _yoy(canadian("employment", "unemp"))
    canada_cpi_yoy = _yoy(canadian("cpi", "cpi"))
    canada_pop = canadian("population", "pop")
    canada_earn = canada_to(wds[TERRITORIAL_VECTORS["earnings"][0]]["points"], "earn")
    vs_canada = "Canada {}" if en else "Canada : {}"

    def tiles_for(i: int) -> str:
        f = figures[i]
        capital = TERRITORIES[i][3]
        return "".join(
            [
                _tile(
                    "Unemployment" if en else "Chômage",
                    pct(f["unemp"][-1][1]),
                    three_months,
                    (
                        f"{pct(f['unemp_ago'])} a year earlier"
                        if en
                        else f"{pct(f['unemp_ago'])} un an plus tôt"
                    ),
                    _spark([v for _, v in f["unemp"][-36:]]),
                ),
                _tile(
                    "Employment" if en else "Emploi",
                    _spct(f["emp_yoy"][-1][1], lang),
                    ("3-month average" if en else "moyenne sur 3 mois") + yoy_tag,
                    (
                        f"{number(f['emp'][-1][1], lang, 1)}{k} employed"
                        if en
                        else f"{number(f['emp'][-1][1], lang, 1)}{k} en emploi"
                    ),
                    _spark([v for _, v in f["emp_yoy"][-24:]]),
                ),
                _tile(
                    f"CPI inflation, {capital}" if en else f"Inflation (IPC), {capital}",
                    pct(f["cpi_yoy"][-1][1]),
                    mname(as_of["cpi"]) + yoy_tag,
                    vs_canada.format(pct(canada_cpi_yoy[-1][1])),
                    _spark([v for _, v in f["cpi_yoy"][-36:]]),
                ),
                _tile(
                    "Weekly earnings" if en else "Rémunération hebdomadaire",
                    _spct(f["earn_yoy"][-1][1], lang),
                    mname(as_of["earn"]) + yoy_tag,
                    (
                        f"{dollars(f['earn'][-1][1])} a week"
                        if en
                        else f"{dollars(f['earn'][-1][1])} par semaine"
                    ),
                    _spark([v for _, v in f["earn_yoy"][-36:]]),
                ),
                _tile(
                    "Population",
                    number(f["pop"][-1][1], lang),
                    long_date(as_of["pop"], lang),
                    _spct(f["pop_yoy"][-1][1], lang) + (" y/y" if en else " sur 12 mois"),
                    _spark([v for _, v in f["pop_yoy"][-17:]]),
                ),
                _absent_tile("starts", lang),
                _absent_tile("gdp", lang),
                _absent_tile("rates", lang),
            ]
        )

    def cite_list(i: int) -> str:
        capital = TERRITORIES[i][3]
        labels = {
            "unemployment": (
                "Unemployment rate, three-month moving average"
                if en
                else "Taux de chômage, moyenne mobile sur trois mois"
            ),
            "employment": (
                "Employment, three-month moving average"
                if en
                else "Emploi, moyenne mobile sur trois mois"
            ),
            "cpi": f"CPI, all-items, {capital}" if en else f"IPC, ensemble, {capital}",
            "earnings": (
                "Average weekly earnings, all employees"
                if en
                else "Rémunération hebdomadaire moyenne, ensemble des salariés"
            ),
            "population": "Population",
        }
        return _cite_list([(label, pick(key, i)) for key, label in labels.items()], lang)

    sections = []
    for i, (key, name_en, name_fr, _) in enumerate(TERRITORIES):
        name = name_en if en else name_fr
        summary = f"Sources for {name}" if en else f"Sources pour {name}"
        sections.append(
            f'<section class="pp-prov" id="pt-{key}" data-geo="{key}" aria-labelledby="pt-{key}-h">'
            f'<h3 id="pt-{key}-h" class="pp-prov-name">{esc(name)}</h3>'
            f'<ul class="pulse-tiles">{tiles_for(i)}</ul>'
            f'<details class="pp-cite"><summary>{esc(summary)}</summary>{cite_list(i)}</details>'
            "</section>"
        )
    selector_options = "".join(
        f'<option value="{key}"{" selected" if key == TERRITORIAL_DEFAULT else ""}>'
        f"{esc(name_en if en else name_fr)}</option>"
        for key, name_en, name_fr, _ in TERRITORIES
    )
    jump_links = " ".join(
        f'<a href="#pt-{key}">{esc(name_en if en else name_fr)}</a>'
        for key, name_en, name_fr, _ in TERRITORIES
    )

    # Side by side, with Canada first for reference.
    head = (
        ("Territory", "Unemployment rate", "Employment, y/y", "CPI, y/y")
        + ("Weekly earnings", "Weekly earnings, y/y", "Population", "Population, y/y")
        if en
        else ("Territoire", "Taux de chômage", "Emploi, sur 12 mois", "IPC, sur 12 mois")
        + ("Rémunération hebdomadaire", "Rémunération, sur 12 mois", "Population")
        + ("Population, sur 12 mois",)
    )
    rows = [
        [
            "<strong>Canada</strong>",
            pct(canada_unemp[-1][1]),
            _spct(canada_emp_yoy[-1][1], lang),
            pct(canada_cpi_yoy[-1][1]),
            dollars(canada_earn[-1][1]),
            _spct(_yoy(canada_earn)[-1][1], lang),
            number(canada_pop[-1][1], lang),
            _spct(_yoy(canada_pop)[-1][1], lang),
        ]
    ]
    for i, (key, name_en, name_fr, _) in enumerate(TERRITORIES):
        f = figures[i]
        rows.append(
            [
                f'<a href="#pt-{key}">{esc(name_en if en else name_fr)}</a>',
                pct(f["unemp"][-1][1]),
                _spct(f["emp_yoy"][-1][1], lang),
                pct(f["cpi_yoy"][-1][1]),
                dollars(f["earn"][-1][1]),
                _spct(f["earn_yoy"][-1][1], lang),
                number(f["pop"][-1][1], lang),
                _spct(f["pop_yoy"][-1][1], lang),
            ]
        )
    caption = (
        "Latest figures by territory, with Canada first"
        if en
        else "Derniers chiffres par territoire, le Canada en premier"
    )
    table = (
        f'<div class="table-wrap"><table class="chart-table pp-table pt-table"><caption>{caption}</caption>'
        "<thead><tr>"
        + "".join(
            f'<th scope="col"{"" if n == 0 else " class=" + chr(34) + "num" + chr(34)}>{esc(h)}</th>'
            for n, h in enumerate(head)
        )
        + "</tr></thead><tbody>"
        + "".join(
            f'<tr><th scope="row">{row[0]}</th>'
            + "".join(f'<td class="num">{esc(c)}</td>' for c in row[1:])
            + "</tr>"
            for row in rows
        )
        + "</tbody></table></div>"
    )
    periods = (
        f"Territories: unemployment and employment are three-month moving averages to "
        f"{mname(as_of['unemp'])}; the CPI is the capital city's, {mname(as_of['cpi'])}; "
        f"weekly earnings are from the payroll survey, {mname(as_of['earn'])}; population, "
        f"{long_date(as_of['pop'], lang)}. Canada's unemployment and employment are the Labour "
        "Force Survey's monthly estimates, which cover the ten provinces only."
        if en
        else f"Territoires : le chômage et l'emploi sont des moyennes mobiles sur trois mois "
        f"jusqu'en {mname(as_of['unemp'])}; l'IPC est celui de la capitale, {mname(as_of['cpi'])}; "
        f"la rémunération hebdomadaire vient de l'enquête sur la paie, {mname(as_of['earn'])}; "
        f"la population, {long_date(as_of['pop'], lang)}. Le chômage et l'emploi du Canada "
        "sont les estimations mensuelles de l'Enquête sur la population active, qui ne couvrent "
        "que les dix provinces."
    )

    return {
        "pt_captured": esc(long_date(case["captured"], lang)),
        "pt_selector": (
            f'<select id="pt-select" name="territory" aria-label="{"Territory" if en else "Territoire"}">'
            f"{selector_options}</select>"
        ),
        "pt_jump": f'<p class="geo-jump">{jump_links}</p>',
        "pt_territories": "".join(sections),
        "pt_table": table,
        "pt_periods": esc(periods),
        "pt_default": TERRITORIAL_DEFAULT,
        "how_pt": how_block(case, "pt", lang),
    }


# What each geography publishes: one row per indicator, the status in Canada,
# the provinces and the territories (yes, a different measure, or no), and
# why. The greyed tiles link to these rows.
COVERAGE: tuple[tuple[str, dict[Lang, tuple[str, str, str, str, str]], str], ...] = (
    (
        "gdp",
        {
            "en": (
                "Real GDP",
                (
                    "Statistics Canada does not publish a quarterly or monthly GDP by province or "
                    "territory. Its provincial and territorial figures are annual: by industry each "
                    "May for the year before, revised in November with the expenditure accounts. "
                    "Quebec (monthly) and Ontario (quarterly) publish their own estimates."
                ),
                "Quarterly, and monthly by industry",
                "Annual only",
                "Annual only",
            ),
            "fr": (
                "PIB réel",
                (
                    "Statistique Canada ne publie pas de PIB trimestriel ou mensuel par province ou "
                    "territoire. Ses chiffres provinciaux et territoriaux sont annuels : par industrie "
                    "chaque mai pour l'année précédente, révisés en novembre avec les comptes des "
                    "dépenses. Le Québec (mensuel) et l'Ontario (trimestriel) publient leurs propres "
                    "estimations."
                ),
                "Trimestriel, et mensuel par industrie",
                "Annuel seulement",
                "Annuel seulement",
            ),
        },
        "yes no no",
    ),
    (
        "jobs",
        {
            "en": (
                "Jobs and unemployment",
                (
                    "The Labour Force Survey reaches the territories with its own method and much "
                    "smaller samples. Statistics Canada publishes them as three-month averages and "
                    "leaves them out of the national totals, which cover the ten provinces."
                ),
                "Monthly, seasonally adjusted",
                "Monthly, seasonally adjusted",
                "Three-month moving average",
            ),
            "fr": (
                "Emploi et chômage",
                (
                    "L'Enquête sur la population active sonde les territoires avec sa propre méthode "
                    "et des échantillons bien plus petits. Statistique Canada les publie en moyennes "
                    "sur trois mois et les exclut des totaux nationaux, qui couvrent les dix provinces."
                ),
                "Mensuel, désaisonnalisé",
                "Mensuel, désaisonnalisé",
                "Moyenne mobile sur trois mois",
            ),
        },
        "yes yes diff",
    ),
    (
        "cpi",
        {
            "en": (
                "Consumer prices",
                (
                    "Statistics Canada publishes the CPI for Whitehorse, Yellowknife and Iqaluit, not "
                    "for each territory as a whole, so a territory's figure is its capital's."
                ),
                "Monthly",
                "Monthly, whole province",
                "Monthly, capital city only",
            ),
            "fr": (
                "Prix à la consommation",
                (
                    "Statistique Canada publie l'IPC de Whitehorse, de Yellowknife et d'Iqaluit, et "
                    "non de chaque territoire : le chiffre d'un territoire est celui de sa capitale."
                ),
                "Mensuel",
                "Mensuel, toute la province",
                "Mensuel, capitale seulement",
            ),
        },
        "yes yes diff",
    ),
    (
        "core",
        {
            "en": (
                "Core inflation",
                (
                    "CPI-trim and CPI-median, the Bank of Canada's preferred measures, are computed "
                    "for Canada only."
                ),
                "Monthly",
                "Not published",
                "Not published",
            ),
            "fr": (
                "Inflation fondamentale",
                (
                    "L'IPC-tronq et l'IPC-méd, les mesures privilégiées par la Banque du Canada, ne "
                    "sont calculés que pour le Canada."
                ),
                "Mensuel",
                "Non publié",
                "Non publié",
            ),
        },
        "yes no no",
    ),
    (
        "wages",
        {
            "en": (
                "Wages",
                (
                    "The Labour Force Survey's wage table covers the provinces. For the territories "
                    "the monthly source is the payroll survey (SEPH): average weekly earnings of "
                    "payroll employees, out about two months after the month. Its level is not "
                    "comparable with an hourly wage; compare the changes."
                ),
                "Hourly wage, monthly",
                "Hourly wage, monthly",
                "Weekly earnings, two months later",
            ),
            "fr": (
                "Salaires",
                (
                    "Le tableau des salaires de l'Enquête sur la population active couvre les "
                    "provinces. Pour les territoires, la source mensuelle est l'enquête sur la paie "
                    "(EERH) : la rémunération hebdomadaire moyenne des salariés, publiée environ deux "
                    "mois après le mois. Son niveau ne se compare pas à un salaire horaire; comparez "
                    "les variations."
                ),
                "Salaire horaire, mensuel",
                "Salaire horaire, mensuel",
                "Rémunération hebdomadaire, deux mois plus tard",
            ),
        },
        "yes yes diff",
    ),
    (
        "starts",
        {
            "en": (
                "Housing starts",
                (
                    "CMHC's seasonally adjusted monthly starts for all areas (table 34-10-0158) cover "
                    "Canada and the provinces only."
                ),
                "Monthly, annual rate",
                "Monthly, annual rate",
                "No monthly series",
            ),
            "fr": (
                "Mises en chantier",
                (
                    "Les mises en chantier mensuelles désaisonnalisées de la SCHL, toutes les régions "
                    "(tableau 34-10-0158), ne couvrent que le Canada et les provinces."
                ),
                "Mensuel, taux annuel",
                "Mensuel, taux annuel",
                "Pas de série mensuelle",
            ),
        },
        "yes yes no",
    ),
    (
        "pop",
        {
            "en": (
                "Population",
                "Statistics Canada's quarterly estimates cover every province and territory.",
                "Quarterly",
                "Quarterly",
                "Quarterly",
            ),
            "fr": (
                "Population",
                (
                    "Les estimations trimestrielles de Statistique Canada couvrent toutes les "
                    "provinces et tous les territoires."
                ),
                "Trimestriel",
                "Trimestriel",
                "Trimestriel",
            ),
        },
        "yes yes yes",
    ),
    (
        "rates",
        {
            "en": (
                "Policy rate, bond yields, the dollar",
                (
                    "One central bank sets one rate for the whole country, and the dollar and federal "
                    "bonds trade nationally: these figures are the same everywhere."
                ),
                "Daily",
                "National only",
                "National only",
            ),
            "fr": (
                "Taux directeur, rendements obligataires, dollar",
                (
                    "Une seule banque centrale fixe un taux pour tout le pays, et le dollar et les "
                    "obligations fédérales s'échangent à l'échelle nationale : ces chiffres sont les "
                    "mêmes partout."
                ),
                "Quotidien",
                "National seulement",
                "National seulement",
            ),
        },
        "yes no no",
    ),
)


def pulse_coverage(lang: Lang) -> str:
    """The coverage table: what each geography publishes, and why some figures are missing."""
    en = lang == "en"
    head = (
        ("Indicator", "Canada", "Provinces", "Territories")
        if en
        else ("Indicateur", "Canada", "Provinces", "Territoires")
    )
    rows = []
    for key, text, statuses in COVERAGE:
        name, why, *cells = text[lang]
        rows.append(
            f'<tr id="cov-{key}"><th scope="row"><span class="cov-name">{esc(name)}</span>'
            f'<span class="cov-why">{esc(why)}</span></th>'
            + "".join(
                f'<td class="cov cov-{status}">{esc(cell)}</td>'
                for status, cell in zip(statuses.split(), cells, strict=True)
            )
            + "</tr>"
        )
    caption = (
        "What Statistics Canada and the Bank of Canada publish for each geography"
        if en
        else "Ce que Statistique Canada et la Banque du Canada publient pour chaque géographie"
    )
    return (
        f'<div class="table-wrap"><table class="cov-table"><caption>{caption}</caption><thead><tr>'
        + "".join(f'<th scope="col">{esc(h)}</th>' for h in head)
        + "</tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table></div>"
    )


# --------------------------------------------------------------------------
# The household inflation page (site/inflation.html): estimates from the
# cpi_personal_index tool, cut from site/_data/cases/inflation.json. The calculator
# (assets/inflation.js) repeats the tool's sum in the browser and sends nothing.
# --------------------------------------------------------------------------

INFLATION_LINES = {
    "renter": "inf-1",
    "owner_with_mortgage": "inf-2",
    "owner_without_mortgage": "inf-3",
}


def inflation_context(lang: Lang) -> dict[str, str]:
    en = lang == "en"
    case = load_case("inflation")
    french = [c["response"] for c in case["calls"] if c["arguments"].get("lang") == "fr"]
    by = {
        c["arguments"]["household"]: c["response"]
        for c in case["calls"]
        if c["arguments"].get("lang") != "fr"
    }
    periods = {r["period"] for r in by.values()}
    if len(periods) != 1:
        raise SystemExit(f"Household inflation: estimates for different months {sorted(periods)}")
    latest = periods.pop()
    names = {k: cpi_constants.HOUSEHOLDS[k][lang] for k in by}
    labels = {c.key: (c.en if en else c.fr) for c in cpi_constants.CATEGORIES}
    survey_year = by["all"]["survey_year"]
    first = f"{survey_year}-01"

    def day(period: str) -> str:
        return f"{period}-01"

    def pct(v: float) -> str:
        return percent(v, lang)

    trend = {k: [t for t in r["trend"] if t["period"] >= first] for k, r in by.items()}
    official = [(day(t["period"]), t["official_percent"]) for t in trend["all"]]
    lines = {k: [(day(t["period"]), t["estimate_percent"]) for t in trend[k]] for k in trend}
    # Where the method can be checked: all households against the official rate.
    gaps: dict[str, list[float]] = {}
    for t in trend["all"]:
        gaps.setdefault(t["period"][:4], []).append(t["estimate_percent"] - t["official_percent"])

    def mean_gap(year: str) -> str:
        mean = sum(gaps[year]) / len(gaps[year])
        return _signed(number(abs(mean), lang, 2), round(mean, 2))

    gap_years = ", ".join(f"{mean_gap(y)} {'in' if en else 'en'} {y}" for y in sorted(gaps))
    # Owners with a mortgage if more of each payment were interest: now, and at its furthest.
    mortgage = trend["owner_with_mortgage"]
    furthest = max(mortgage, key=lambda t: t["high_interest_percent"] - t["estimate_percent"])
    official_now = official[-1][1]
    month = month_name(day(latest), lang)
    official_name = "Official CPI" if en else "IPC officiel"

    tiles = "".join(
        _tile(
            names[k],
            pct(lines[k][-1][1]),
            month + (", y/y, estimate" if en else ", sur 12 mois, estimation"),
            ("Official CPI " if en else "IPC officiel : ") + pct(official_now),
            _spark([v for _, v in lines[k]]),
        )
        for k in INFLATION_LINES
    )
    label = (
        "12-month change in the cost of what each kind of household bought, with the official CPI"
        if en
        else "Variation sur 12 mois du coût des achats de chaque type de ménage, avec l'IPC officiel"
    )

    def year_tick(iso: str) -> str | None:
        return iso[:4] if iso[5:7] == "01" else None

    series = [
        *((INFLATION_LINES[k], names[k], lines[k]) for k in INFLATION_LINES),
        ("inf-0", official_name, official),
    ]
    legend = "".join(
        f'<li><span class="inf-key {cls}" aria-hidden="true"></span>{esc(name)}</li>'
        for cls, name, _ in series
    )
    chart = f'<ul class="inf-legend">{legend}</ul>' + chart_table(
        charts.lines_chart(
            series,
            label=label,
            value_format=pct,
            x_tick_format=year_tick,
            date_format=lambda iso: month_name(iso, lang),
        ),
        "inflation",
        lang,
        label,
        ("Month" if en else "Mois", *(name for _, name, _ in series)),
        [
            [month_name(d, lang), *(pct(points[i][1]) for _, _, points in series)]
            for i, (d, _) in reversed(list(enumerate(official)))
        ],
    )

    # The same month of each year, for reading the history at a glance.
    same_month = [i for i, (d, _) in enumerate(official) if d[5:7] == latest[5:7]]
    years_table = (
        '<div class="table-wrap"><table class="chart-table"><caption>'
        + esc(label)
        + f'</caption><thead><tr><th scope="col">{"Month" if en else "Mois"}</th>'
        + "".join(f'<th scope="col" class="num">{esc(name)}</th>' for _, name, _ in series)
        + "</tr></thead><tbody>"
        + "".join(
            f'<tr><th scope="row">{month_name(official[i][0], lang)}</th>'
            + "".join(f'<td class="num">{pct(p[i][1])}</td>' for _, _, p in series)
            + "</tr>"
            for i in same_month
        )
        + "</tbody></table></div>"
    )

    def points(v: float) -> str:
        return _signed(number(abs(v), lang, 2), round(v, 2))

    rows = {k: {c["category"]: c for c in r["categories"]} for k, r in by.items()}
    order = sorted(labels, key=lambda c: -rows["all"][c]["contribution_points"])
    contributions = (
        '<div class="table-wrap"><table class="chart-table"><caption>'
        + (
            f"Points each category adds to the 12-month rate, {month}"
            if en
            else f"Points que chaque catégorie ajoute au taux sur 12 mois, {month}"
        )
        + f'</caption><thead><tr><th scope="col">{"Category" if en else "Catégorie"}</th>'
        + f'<th scope="col" class="num">{"Its price change" if en else "Variation de son prix"}</th>'
        + "".join(f'<th scope="col" class="num">{esc(names[k])}</th>' for k in INFLATION_LINES)
        + "</tr></thead><tbody>"
        + "".join(
            f'<tr><th scope="row">{esc(labels[c])}</th>'
            f'<td class="num">{pct((rows["all"][c]["index_latest"] / rows["all"][c]["index_year_ago"] - 1) * 100)}</td>'
            + "".join(
                f'<td class="num">{points(rows[k][c]["contribution_points"]) if rows[k][c]["amount"] else "–"}</td>'
                for k in INFLATION_LINES
            )
            + "</tr>"
            for c in order
        )
        + "</tbody></table></div>"
    )

    fields = "".join(
        f'<div class="inf-field"><label for="inf-{c.key}">{esc(labels[c.key])}</label>'
        f'<input id="inf-{c.key}" data-inf="{c.key}" type="text" inputmode="decimal" autocomplete="off"'
        + (f' aria-describedby="inf-{c.key}-h"' if c.hint_en else "")
        + ">"
        + (
            f'<small id="inf-{c.key}-h">{esc(c.hint_en if en else c.hint_fr)}</small>'
            if c.hint_en
            else ""
        )
        + "</div>"
        for c in cpi_constants.CATEGORIES
    )
    payload = {
        "lang": lang,
        "official": official_now,
        "margin": cpi_constants.CHECKED_MAX_GAP,
        "index": {
            c: [rows["all"][c]["index_latest"], rows["all"][c]["index_year_ago"]] for c in labels
        },
        "labels": labels,
        # What each kind of household bought, at the latest prices, by month.
        "start": {
            k: {c: round(rows[k][c]["amount"] / 12) for c in labels} for k in INFLATION_LINES
        },
        "t": {
            "none": "Enter at least one amount." if en else "Entrez au moins un montant.",
            "bad": "Not read as an amount: {what}." if en else "Montant illisible : {what}.",
            "same": "about the same as the official rate: the gap is inside the method's own error"
            if en
            else "à peu près comme le taux officiel : l'écart est dans l'erreur de la méthode",
            "higher": "{gap} above the official rate" if en else "{gap} au-dessus du taux officiel",
            "lower": "{gap} below the official rate" if en else "{gap} sous le taux officiel",
            "adds": "What adds most: {what}." if en else "Ce qui ajoute le plus : {what}.",
        },
    }
    start_options = "".join(
        f'<option value="{k}">{esc(names[k])}</option>' for k in INFLATION_LINES
    )
    citations = (by["all"] if en else french[0])["citations"]
    return {
        "inf_data": esc_json(payload),
        "inf_month": esc(month),
        "inf_captured": esc(long_date(case["captured"], lang)),
        "inf_year": survey_year,
        "inf_official": esc(pct(official_now)),
        "inf_tiles": f'<ul class="pulse-tiles inf-tiles">{tiles}</ul>',
        "inf_chart": chart,
        "inf_years": years_table,
        "inf_contributions": contributions,
        "inf_fields": fields,
        "inf_start": start_options,
        "inf_gap_years": gap_years,
        "inf_gap_max": number(max(abs(g) for of in gaps.values() for g in of), lang, 1),
        "inf_interest": number(by["all"]["interest_share_percent"], lang, 0),
        "inf_interest_high": number(by["all"]["high_interest_share_percent"], lang, 0),
        "inf_high_now": esc(pct(mortgage[-1]["high_interest_percent"])),
        "inf_low_now": esc(pct(mortgage[-1]["estimate_percent"])),
        "inf_high_far": esc(pct(furthest["high_interest_percent"])),
        "inf_low_far": esc(pct(furthest["estimate_percent"])),
        "inf_far_month": esc(month_name(day(furthest["period"]), lang)),
        "inf_adapted": esc((by["all"] if en else french[0])["notes"][-1]),
        "inf_sources": "".join(f"<li>{esc(c)}</li>" for c in citations),
        "how_inflation": how_block(case, "inflation", lang),
    }


# --------------------------------------------------------------------------
# The Payroll page (site/payroll.html): British Columbia's core public service
# pay, cut from site/_data/cases/payroll.json (scripts/capture_cases.py
# payroll). The page is a dashboard: assets/payroll.js redraws it for any year
# from the data below, and its employee table asks the MapleStats server
# itself (salary_search, never with names). Without JavaScript the latest year
# shows as drawn here.
# --------------------------------------------------------------------------

PAYROLL_MCP_URL = "https://mcp.maplestats.danielstats.io/mcp"
# Categories with their own colour, in the order the palette assigns them: the
# seven largest of FYE2009 on (when titles start), by rows. The rest, with the
# untitled rows, are "All else". Fixed here so a recapture never repaints them.
PAYROLL_TOP = (
    "Manager/Supervisor",
    "Executive/Director",
    "Legal & Tribunals",
    "Policy/Advisory",
    "Corrections & Custody",
    "Forester/Natural Resources",
    "Social/Child Protection Worker",
)
PAYROLL_REST = {"en": "All else", "fr": "Tout le reste"}
PAYROLL_FIRST_TITLED = 2009
# The histogram's last bar holds everything from here up.
PAYROLL_BAND_CAP = 250_000
# The other provinces' section, the first one shown without JavaScript.
PAYROLL_OTHERS = ("on", "ab")
# Each one's CPI, all-items, annual average (18-10-0005-01).
PAYROLL_PROVINCE_CPI = {"ab": 41694625, "on": 41694217}
# Ontario's sectors under their French names (the French list's own "Secteur").
PAYROLL_SECTORS_FR = {
    "School Boards": "Conseils scolaires",
    "Municipalities & Services": "Municipalités et services",
    "Hospitals & Boards of Public Health": "Hôpitaux et conseils de santé",
    "Government of Ontario - Ministries": "Gouvernement de l'Ontario – Ministères",
    "Universities": "Universités",
    "Crown Agencies": "Organismes de la Couronne",
    "Other Public Sector Employers": "Autres employeurs du secteur public",
    "Colleges": "Collèges",
    "Ontario Power Generation": "Ontario Power Generation",
    "Government of Ontario - Legislative Assembly and Offices": (
        "Gouvernement de l'Ontario – Assemblée législative et bureaux"
    ),
    "Government of Ontario - Judiciary": "Gouvernement de l'Ontario – Magistrature",
    "Seconded employees": "Employés détachés",
}
PAYROLL_PROVINCE: dict[str, dict[Lang, dict[str, str]]] = {
    "on": {
        "en": {
            "name": "Ontario",
            "who": "Ontario public sector",
            "groups": "sector",
            "source": "Government of Ontario, Treasury Board Secretariat, Public Sector Salary Disclosure",
            "licence": "King's Printer for Ontario; reproduced for non-commercial use",
        },
        "fr": {
            "name": "Ontario",
            "who": "Secteur public de l'Ontario",
            "groups": "secteur",
            "source": "Gouvernement de l'Ontario, Secrétariat du Conseil du Trésor, divulgation des traitements dans le secteur public",
            "licence": "Imprimeur du Roi pour l'Ontario; reproduit à des fins non commerciales",
        },
    },
    "ab": {
        "en": {
            "name": "Alberta",
            "who": "Government of Alberta employees",
            "groups": "ministry",
            "source": "Government of Alberta, Public Disclosure of Salary and Severance",
            "licence": "Open Government Licence – Alberta",
        },
        "fr": {
            "name": "Alberta",
            "who": "Employés du gouvernement de l'Alberta",
            "groups": "ministère",
            "source": "Gouvernement de l'Alberta, divulgation publique des salaires et indemnités de départ",
            "licence": "Licence du gouvernement ouvert de l'Alberta (Open Government Licence – Alberta)",
        },
    },
}


def _fiscal_cpi(series: dict[str, Any], year: int) -> float:
    """British Columbia CPI averaged over FYE `year`: April year-1 to March year."""
    monthly = {d[:7]: v for d, v in series["observations"] if v is not None}
    months = [f"{year - 1}-{m:02d}" for m in range(4, 13)] + [f"{year}-{m:02d}" for m in (1, 2, 3)]
    return sum(monthly[m] for m in months) / 12


def _fye(year: int, lang: Lang) -> str:
    """'FYE 2026' / '2025-2026': the fiscal year ending March 31."""
    return f"FYE{NBSP}{year}" if lang == "en" else f"{year - 1}-{year}"


def _kdollars(value: float, lang: Lang) -> str:
    """$85k / 85 k$: a band's start on an axis."""
    k = number(value / 1000, lang)
    return f"${k}k" if lang == "en" else f"{k}{NNBSP}k$"


def _mdollars(value: float, lang: Lang) -> str:
    """$2.37 billion / 2,37 G$ (millions under a billion)."""
    if value >= 1e9:
        v = number(value / 1e9, lang, 2)
        return f"${v} billion" if lang == "en" else f"{v}{NBSP}G$"
    v = number(value / 1e6, lang, 1)
    return f"${v} million" if lang == "en" else f"{v}{NBSP}M$"


def _payroll_above(response: dict[str, Any]) -> dict[str, float]:
    """People, total pay and median of one year's rows above the indexed bar."""
    rows = [dict(zip(response["columns"], row, strict=True)) for row in response["rows"]]
    if not rows:
        return {"n_adj": 0, "total_adj": 0.0, "median_adj": 0.0}
    if len(rows) > 1:
        raise SystemExit("Payroll: expected one row per year above the indexed bar")
    return {
        "n_adj": rows[0]["count"],
        "total_adj": rows[0]["total"],
        "median_adj": rows[0]["median"],
    }


def payroll_data(lang: Lang) -> dict[str, Any]:
    """Everything the page shows, by fiscal year, from the recorded calls."""
    case = load_case("payroll")
    calls = case["calls"]
    summary = calls[0]["response"]
    by_cat = next(
        c["response"] for c in calls if c["arguments"].get("group_by") == "fiscal_year_and_category"
    )
    by_band = next(
        c["response"]
        for c in calls
        if c["arguments"].get("group_by") == "fiscal_year_and_salary_band"
    )
    cpi = next(c for c in calls if c["name"] == "wds_get_data_from_vectors")["response"]
    cpi_series = cpi["series"][0]
    adjusted = {
        c["arguments"]["fiscal_year"]: (
            c["arguments"]["min_amount"],
            _payroll_above(c["response"]),
        )
        for c in calls
        if c["name"] == "salary_summarize"
        and "min_amount" in c["arguments"]
        and c["arguments"]["jurisdiction"] == "bc"
    }
    searches = {
        c["arguments"]["fiscal_year"]: c["response"]
        for c in calls
        if c["name"] == "salary_search" and c["arguments"]["jurisdiction"] == "bc"
    }
    french = next(c["response"] for c in calls if c["arguments"].get("lang") == "fr")
    labels_fr = {row[1]: row[2] for row in french["rows"]}

    def label(key: str) -> str:
        return labels_fr.get(key, key) if lang == "fr" else key

    years = sorted(summary["fiscal_years"])
    latest = years[-1]
    latest_cpi = _fiscal_cpi(cpi_series, latest)
    per_year: dict[int, dict[str, Any]] = {}
    for g in summary["groups"]:
        y = g["fiscal_year"]
        bar, above = adjusted[y]
        top = searches[y]["rows"][0]
        per_year[y] = {
            "n": g["count"],
            "total": g["total"],
            "median": g["median"],
            "mean": g["mean"],
            "max": g["max"],
            "top": top["position_title"],
            "bar": bar,
            **above,
            # Multiply by this for dollars of the latest fiscal year.
            "f": latest_cpi / _fiscal_cpi(cpi_series, y),
        }
    cols = by_band["columns"]
    i_from, i_n = cols.index("band_from"), cols.index("count")
    bands: dict[int, list[list[float]]] = {y: [] for y in years}
    for row in by_band["rows"]:
        bands[row[0]].append([row[i_from], row[i_n]])
    cols = by_cat["columns"]
    i_cat, i_n, i_total, i_med = (
        cols.index("inferred_category"),
        cols.index("count"),
        cols.index("total"),
        cols.index("median"),
    )
    cats: dict[int, list[list[Any]]] = {y: [] for y in years}
    for row in by_cat["rows"]:
        cats[row[0]].append([row[i_cat], row[i_n], row[i_total], row[i_med]])
    for y in years:
        cats[y].sort(key=lambda r: -r[1])
    keys = sorted({r[0] for rows in cats.values() for r in rows})
    return {
        "case": case,
        "years": years,
        "latest": latest,
        "per_year": per_year,
        "bands": bands,
        "cats": cats,
        "labels": {k: label(k) for k in keys},
        "ledger": searches[latest],
        "cpi": cpi_series,
        "dataset_url": summary["dataset_url"],
        "rows_total": summary["total_count"],
        "others": {key: _payroll_province(calls, key, lang) for key in PAYROLL_OTHERS},
    }


def _payroll_province(calls: list[dict[str, Any]], key: str, lang: Lang) -> dict[str, Any]:
    """One other province's figures by calendar year, from its recorded calls:
    the same pieces as British Columbia's, with sectors (Ontario) or ministries
    (Alberta) in place of role categories."""
    mine = [c for c in calls if c["arguments"].get("jurisdiction") == key]
    summary = next(
        c["response"]
        for c in mine
        if c["name"] == "salary_summarize"
        and "group_by" not in c["arguments"]
        and "min_amount" not in c["arguments"]
    )
    by_sector = next(
        c["response"] for c in mine if c["arguments"].get("group_by") == "fiscal_year_and_sector"
    )
    by_band = next(
        c["response"]
        for c in mine
        if c["arguments"].get("group_by") == "fiscal_year_and_salary_band"
    )
    searches = {
        c["arguments"]["fiscal_year"]: c["response"]["rows"]
        for c in mine
        if c["name"] == "salary_search"
    }
    # Ontario's count above $100,000 of its first year raised with Ontario's CPI.
    adjusted = {
        c["arguments"]["fiscal_year"]: (
            c["arguments"]["min_amount"],
            _payroll_above(c["response"]),
        )
        for c in mine
        if c["name"] == "salary_summarize" and "min_amount" in c["arguments"]
    }
    # The province's CPI, annual average (18-10-0005).
    vector = PAYROLL_PROVINCE_CPI[key]
    cpi_series = next(
        series
        for c in calls
        if c["name"] == "wds_get_data_from_vectors"
        for series in c["response"]["series"]
        if series["vector_id"] == vector
    )
    cpi = {int(o[0][:4]): o[1] for o in cpi_series["observations"] if o[1]}
    years = sorted(summary["fiscal_years"])
    latest = years[-1]
    per_year: dict[int, dict[str, Any]] = {}
    for g in summary["groups"]:
        y = g["fiscal_year"]
        top = (searches.get(y) or [{}])[0]
        per_year[y] = {
            "n": g["count"],
            "total": g["total"],
            "median": g["median"],
            "mean": g["mean"],
            "max": g["max"],
            "top": top.get("position_title") or "",
            "where": top.get("employer") or "",
            # The summary states the latest year's bar only; Alberta's differs by year, and
            # it does not state the one of 2019 or 2020.
            "bar": SALARY_LISTS[key].threshold_for(y),
            # Multiply by this for dollars of the latest year.
            "f": cpi[latest] / cpi[y],
        }
        # Alberta also lists people for a signed severance, at a base salary of $0 or of
        # part of a year. Every bar it has set is above $100,000.
        if key == "ab":
            per_year[y]["low"] = sum(
                row[by_band["columns"].index("count")]
                for row in by_band["rows"]
                if row[0] == y and row[by_band["columns"].index("band_from")] < 100_000
            )
        if y in adjusted:
            per_year[y]["adj_bar"] = adjusted[y][0]
            per_year[y].update(adjusted[y][1])
    cols = by_sector["columns"]
    i_sector, i_n, i_med, i_total = (
        cols.index("sector"),
        cols.index("count"),
        cols.index("median"),
        cols.index("total"),
    )
    sectors: dict[int, list[list[Any]]] = {y: [] for y in years}
    for row in by_sector["rows"]:
        name = row[i_sector]
        if lang == "fr" and key == "on":
            name = PAYROLL_SECTORS_FR.get(name, name)
        sectors[row[0]].append([name, row[i_n], row[i_med], row[i_total]])
    for y in years:
        sectors[y].sort(key=lambda r: -r[1])
    cols = by_band["columns"]
    i_from, i_n = cols.index("band_from"), cols.index("count")
    bands: dict[int, list[list[float]]] = {y: [] for y in years}
    for row in by_band["rows"]:
        bands[row[0]].append([row[i_from], row[i_n]])
    return {
        "years": years,
        "latest": latest,
        "per_year": per_year,
        "sectors": sectors,
        "bands": bands,
        "ledger": searches.get(latest) or [],
        "cpi": cpi_series,
        "threshold": summary["threshold"],
        "dataset_url": summary["dataset_url"],
        "rows_total": summary["total_count"],
    }


def _payroll_group(key: str) -> int:
    """A category's colour: 1-7 for PAYROLL_TOP, 8 for the rest."""
    return PAYROLL_TOP.index(key) + 1 if key in PAYROLL_TOP else 8


PAYROLL_JS_TEXT: dict[Lang, dict[str, str]] = {
    "en": {
        "employees": "Employees listed",
        "total": "Total pay",
        "median": "Median salary",
        "mean": "Mean salary",
        "max": "Highest on this list",
        "n_adj": "Above the inflation-adjusted bar",
        "vs": "vs",
        "no_title": "Title not published before FYE 2009",
        "hist_label": "Employees by salary band, {year}",
        "hist_head_band": "Salary band",
        "hist_head_n": "Employees",
        "cat_label": "Employees by role category, {year}",
        "cat_head": "Category",
        "cat_head_n": "Employees",
        "cat_head_median": "Median salary",
        "trend_label": "{metric}, FYE 2007 to {year}",
        "trend_head": "Fiscal year",
        "fixed_bar": "Listed ($75,000 bar)",
        "adj_bar": "Above the bar raised with prices",
        "mix_label": "Share of employees listed by role category, FYE 2009 to {year}",
        "mix_head": "Fiscal year",
        "show_data": "Show the data",
        "and_up": "and up",
        "real_note": "in {latest} dollars",
        "nominal_note": "in dollars of each year",
        "ledger_live": "Live from MapleStats: {n} matching employees.",
        "ledger_wait": "Asking MapleStats…",
        "ledger_down": "MapleStats did not answer ({why}). The table shows the recorded top 25 of {year}.",
        "ledger_none": "No employee matches these filters.",
        "page": "Page {page} of {pages}",
        "all_years": "All years",
        "all_cats": "All categories",
        "untitled": "(no title published)",
        "not_deployed": "its search is not switched on yet",
        "prov_n": "People listed",
        "prov_sector": "{who}: people listed by {groups}, {year}",
        "prov_trend": "{who}: people listed, {first} to {year}",
        "prov_head_group": "Sector or ministry",
        "prov_head_year": "Year",
        "col_category": "Category",
        "col_employer": "Employer",
        "col_year": "Fiscal year",
        "col_cal_year": "Year",
        "since": "since",
        "under_bar": "Under",
        "prov_real_name": "{latest} dollars",
        "ledger_down_prov_rec": "MapleStats did not answer ({why}). The table shows the recorded top 25 of {year}.",
        "after_inflation": "after inflation",
        "adj_after": "above the indexed bar, after inflation",
        "median_adj": "Median above the indexed bar",
        "mean_adj": "Mean above the indexed bar",
        "bar_moved": "not compared after inflation: the listing bar moves each year",
        "prov_fixed_bar": "Listed ($100,000 bar)",
        "csv_down": "The CSV was not downloaded ({why}).",
        "bar_word": "bar",
        "prov_bar_note": "Alberta sets it each year",
        "bar_unknown": "not stated",
        "ab_low": "Alberta also lists people who signed a severance, whose base salary can be $0 or part of a year; they pull the mean and the median down. In {year}, {n} of the people listed have a base salary under $100,000.",
        "prov_hist": "{who}: people listed by salary band, {year}",
        "prov_largest": "Largest {groups}",
        "of_listed": "of people listed",
        "prov_all_groups": "All",
        "prov_trend_note_all": "Everyone listed. The dashed line counts only those above $100,000 of 2021 raised with prices.",
        "prov_trend_note_group": "{group} only.",
        "prov_real_note": "in {latest} dollars",
        "ledger_down_prov": "MapleStats did not answer ({why}). Try the search again in a moment.",
        "prov_bar": "Listing bar",
        "prov_sector_pay": "{who}: median pay by {groups}, {year}",
        "prov_mix": "{who}: share of people listed by {groups}, {first} to {year}",
        "prov_metric": "{who}: {metric}, {first} to {year}",
        "prov_year_head": "{year} at a glance",
        "rest_groups": "All other",
        "csv_head_prov": "year,position_title,employer,amount",
        "year_head": "{year} at a glance",
        "trend_note_all": "All categories: the dashed line counts only those above the bar raised with prices.",
        "trend_note_fixed": "Everyone listed. The bar never moves, so newcomers at the bottom lower the median and mean and raise the total: this is not pay growth. The tiles above measure it above a bar raised with prices.",
        "trend_note_moving": "Everyone listed. Alberta's bar changes each year, and the median and mean move with it.",
        "trend_note_cat": "{cat} only, from {first}, the first year with job titles.",
        "csv_wait": "Gathering rows for the CSV…",
        "csv_done": "Downloaded {n} rows.",
        "csv_capped": "Downloaded the first {n} of {total} matching rows; narrow the filters for the rest.",
        "csv_head": "fiscal_year,position_title,inferred_category,amount",
    },
    "fr": {
        "employees": "Employés inscrits",
        "total": "Rémunération totale",
        "median": "Salaire médian",
        "mean": "Salaire moyen",
        "max": "Le plus élevé de cette liste",
        "n_adj": "Au-dessus du seuil indexé",
        "vs": "c.",
        "no_title": "Titre non publié avant 2008-2009",
        "hist_label": "Employés par tranche de salaire, {year}",
        "hist_head_band": "Tranche de salaire",
        "hist_head_n": "Employés",
        "cat_label": "Employés par catégorie de poste, {year}",
        "cat_head": "Catégorie",
        "cat_head_n": "Employés",
        "cat_head_median": "Salaire médian",
        "trend_label": "{metric}, de 2006-2007 à {year}",
        "trend_head": "Exercice",
        "fixed_bar": "Inscrits (seuil de 75 000 $)",
        "adj_bar": "Au-dessus du seuil indexé sur les prix",
        "mix_label": "Part des employés inscrits par catégorie de poste, de 2008-2009 à {year}",
        "mix_head": "Exercice",
        "show_data": "Voir les données",
        "and_up": "et plus",
        "real_note": "en dollars de {latest}",
        "nominal_note": "en dollars de chaque année",
        "ledger_live": "En direct de MapleStats : {n} employés correspondent.",
        "ledger_wait": "Interrogation de MapleStats…",
        "ledger_down": "MapleStats n'a pas répondu ({why}). Le tableau montre les 25 salaires les plus élevés enregistrés pour {year}.",
        "ledger_none": "Aucun employé ne correspond à ces filtres.",
        "page": "Page {page} sur {pages}",
        "all_years": "Tous les exercices",
        "all_cats": "Toutes les catégories",
        "untitled": "(aucun titre publié)",
        "not_deployed": "sa recherche n'est pas encore activée",
        "prov_n": "Personnes inscrites",
        "prov_sector": "{who} : personnes inscrites par {groups}, {year}",
        "prov_trend": "{who} : personnes inscrites, de {first} à {year}",
        "prov_head_group": "Secteur ou ministère",
        "prov_head_year": "Année",
        "col_category": "Catégorie",
        "col_employer": "Employeur",
        "col_year": "Exercice",
        "col_cal_year": "Année",
        "since": "depuis",
        "under_bar": "Moins de",
        "prov_real_name": "Dollars de {latest}",
        "ledger_down_prov_rec": "MapleStats n'a pas répondu ({why}). Le tableau montre les 25 salaires les plus élevés enregistrés pour {year}.",
        "after_inflation": "après inflation",
        "adj_after": "au-dessus du seuil indexé, après inflation",
        "median_adj": "Médiane au-dessus du seuil indexé",
        "mean_adj": "Moyenne au-dessus du seuil indexé",
        "bar_moved": "non comparé après inflation : le seuil change chaque année",
        "prov_fixed_bar": "Inscrits (seuil de 100 000 $)",
        "csv_down": "Le CSV n'a pas été téléchargé ({why}).",
        "bar_word": "seuil de",
        "prov_bar_note": "l'Alberta le fixe chaque année",
        "bar_unknown": "non précisé",
        "ab_low": "L'Alberta inscrit aussi les personnes ayant signé une indemnité de départ, dont le salaire de base peut être de 0 $ ou ne couvrir qu'une partie de l'année; elles abaissent la moyenne et la médiane. En {year}, {n} des personnes inscrites ont un salaire de base inférieur à 100 000 $.",
        "prov_hist": "{who} : personnes inscrites par tranche de salaire, {year}",
        "prov_largest": "Plus grand {groups}",
        "of_listed": "des personnes inscrites",
        "prov_all_groups": "Tous",
        "prov_trend_note_all": "Toutes les personnes inscrites. La ligne pointillée ne compte que celles au-dessus de 100 000 $ de 2021 relevés avec les prix.",
        "prov_trend_note_group": "{group} seulement.",
        "prov_real_note": "en dollars de {latest}",
        "ledger_down_prov": "MapleStats n'a pas répondu ({why}). Relancez la recherche dans un instant.",
        "prov_bar": "Seuil de la liste",
        "prov_sector_pay": "{who} : salaire médian par {groups}, {year}",
        "prov_mix": "{who} : part des personnes inscrites par {groups}, de {first} à {year}",
        "prov_metric": "{who} : {metric}, de {first} à {year}",
        "prov_year_head": "{year} en bref",
        "rest_groups": "Tous les autres",
        "csv_head_prov": "year,position_title,employer,amount",
        "year_head": "{year} en bref",
        "trend_note_fixed": "Toutes les personnes de la liste. Le seuil ne bouge pas : les nouveaux inscrits, au bas de la liste, font baisser la médiane et la moyenne et monter le total. Ce n'est pas la croissance des salaires; les tuiles ci-dessus la mesurent au-dessus d'un seuil indexé sur les prix.",
        "trend_note_moving": "Toutes les personnes de la liste. Le seuil de l'Alberta change chaque année, et la médiane et la moyenne changent avec lui.",
        "trend_note_all": "Toutes catégories : la ligne pointillée ne compte que les personnes au-dessus du seuil indexé sur les prix.",
        "trend_note_cat": "{cat} seulement, depuis {first}, le premier exercice avec des titres.",
        "csv_wait": "Préparation des lignes du CSV…",
        "csv_done": "{n} lignes téléchargées.",
        "csv_capped": "Les {n} premières des {total} lignes correspondantes ont été téléchargées; précisez les filtres pour les autres.",
        "csv_head": "fiscal_year,position_title,inferred_category,amount",
    },
}


def _payroll_tile(key: str, label: str, value: str, note: str, wide: bool = False) -> str:
    cls = "pulse-tile pay-tile" + (" pay-tile-wide" if wide else "")
    return (
        f'<li class="{cls}" data-tile="{key}"><span class="pulse-tile-label">{label}</span>'
        f'<span class="pulse-tile-value" data-v>{value}</span>'
        f'<span class="pulse-tile-period" data-p>{note}</span></li>'
    )


def _signed_pct(now: float, before: float, lang: Lang) -> str:
    return _spct((now / before - 1) * 100, lang)


def payroll_context(lang: Lang) -> dict[str, str]:
    data = payroll_data(lang)
    en = lang == "en"
    years, latest, per = data["years"], data["latest"], data["per_year"]
    t = PAYROLL_JS_TEXT[lang]
    now, prev = per[latest], per[latest - 1]

    def money(v: float) -> str:
        return dollars(round(v), lang, cents=False)

    def count(v: float) -> str:
        return number(v, lang)

    vs = f" {t['vs']} {_fye(latest - 1, lang)}"
    top_title = f'<span lang="en">{esc(now["top"])}</span>' if now["top"] else esc(t["no_title"])
    tiles = [
        _payroll_tile(
            "n", t["employees"], count(now["n"]), _signed_pct(now["n"], prev["n"], lang) + vs
        ),
        _payroll_tile(
            "total",
            t["total"],
            _mdollars(now["total"], lang),
            _signed_pct(now["total"], prev["total"], lang) + vs,
        ),
        _payroll_tile(
            "median",
            t["median"],
            money(now["median"]),
            _signed_pct(now["median"], prev["median"], lang) + vs,
        ),
        _payroll_tile(
            "mean",
            t["mean"],
            money(now["mean"]),
            _signed_pct(now["mean"], prev["mean"], lang) + vs,
        ),
        _payroll_tile(
            "n_adj",
            t["n_adj"],
            count(now["n_adj"]),
            (f"bar {money(now['bar'])}" if en else f"seuil de {money(now['bar'])}"),
        ),
        _payroll_tile("max", t["max"], money(now["max"]), top_title, wide=True),
    ]

    # The Trends tab's tiles: the latest year against the first, as paid and
    # after inflation (dollars of the first year raised to the latest's prices).
    first = per[years[0]]
    since = f" since {_fye(years[0], lang)}" if en else f" depuis {_fye(years[0], lang)}"
    # Growth after inflation is measured above the bar raised with prices. Over the whole
    # list, whose $75,000 bar never moved, newcomers at the bottom lower the median and
    # raise the total whatever happens to pay.
    after = " " + t["after_inflation"]
    real_total = (
        _signed_pct(now["total_adj"], first["total_adj"] * first["f"], lang) + " " + t["adj_after"]
    )
    real_median = (
        _signed_pct(now["median_adj"], first["median_adj"] * first["f"], lang) + since + after
    )
    top_cat, top_n = next((k, n) for k, n, _, _ in data["cats"][latest] if k != "Uncategorized")
    trend_tiles = [
        _payroll_tile(
            "t_n", t["employees"], count(now["n"]), _signed_pct(now["n"], first["n"], lang) + since
        ),
        _payroll_tile(
            "t_adj",
            t["n_adj"],
            count(now["n_adj"]),
            _signed_pct(now["n_adj"], first["n_adj"], lang) + since,
        ),
        _payroll_tile(
            "t_total",
            t["total"],
            _mdollars(now["total"], lang),
            _signed_pct(now["total"], first["total"], lang) + since + "; " + real_total,
        ),
        _payroll_tile(
            "t_median",
            t["median_adj"],
            money(now["median_adj"]),
            real_median,
        ),
        _payroll_tile(
            "t_top",
            "Largest role category" if en else "Plus grande catégorie de poste",
            esc(data["labels"][top_cat]),
            percent(top_n / now["n"] * 100, lang)
            + (" of employees listed" if en else " des employés inscrits"),
            wide=True,
        ),
    ]

    # The latest year's salary bands, the last one holding everything above the cap.
    cap = PAYROLL_BAND_CAP
    hist: list[tuple[str, float]] = []
    over = 0.0
    for start, n in data["bands"][latest]:
        if start >= cap:
            over += n
        else:
            hist.append((_kdollars(max(start, 75000), lang), n))
    hist.append((f"{_kdollars(cap, lang)}+", over))
    hist_label = t["hist_label"].format(year=_fye(latest, lang))
    hist_series: list[tuple[str, list[float | None]]] = [(t["hist_head_n"], [v for _, v in hist])]
    chart_hist = chart_table(
        charts.grouped_bars(
            [c for c, _ in hist], hist_series, label=hist_label, value_format=count
        ),
        "pay-hist",
        lang,
        hist_label,
        (t["hist_head_band"], t["hist_head_n"]),
        [[c, count(v)] for c, v in hist],
    )

    cat_rows = data["cats"][latest]
    cat_label = t["cat_label"].format(year=_fye(latest, lang))
    chart_cat = chart_table(
        charts.hbar_chart(
            [(data["labels"][k], n) for k, n, _, _ in cat_rows[:12]],
            label=cat_label,
            value_format=count,
            log=False,
        ),
        "pay-cat",
        lang,
        cat_label,
        (t["cat_head"], t["cat_head_n"], t["cat_head_median"]),
        [[data["labels"][k], count(n), money(m)] for k, n, _, m in cat_rows],
    )

    trend_points = [(f"{y}-03-31", float(per[y]["n"])) for y in years]
    trend_label = t["trend_label"].format(metric=t["employees"], year=_fye(latest, lang))
    chart_trend = chart_table(
        charts.line_chart(
            trend_points,
            label=trend_label,
            value_format=count,
            x_tick_format=lambda iso: iso[:4] if int(iso[:4]) % 3 == latest % 3 else None,
            date_format=lambda iso: _fye(int(iso[:4]), lang),
        ),
        "pay-trend",
        lang,
        trend_label,
        (t["trend_head"], t["fixed_bar"], t["adj_bar"]),
        [[_fye(y, lang), count(per[y]["n"]), count(per[y]["n_adj"])] for y in years],
    )

    # Role mix: shares by year, as a table (assets/payroll.js draws the bars).
    mix_years = [y for y in years if y >= PAYROLL_FIRST_TITLED]
    groups = [*PAYROLL_TOP, None]
    group_names = [data["labels"][k] for k in PAYROLL_TOP] + [PAYROLL_REST[lang]]
    mix_rows = []
    for y in mix_years:
        totals = [0.0] * len(groups)
        for k, n, _, _ in data["cats"][y]:
            totals[_payroll_group(k) - 1] += n
        whole = sum(totals)
        mix_rows.append([_fye(y, lang), *(percent(v / whole * 100, lang) for v in totals)])
    mix_label = t["mix_label"].format(year=_fye(latest, lang))
    mix_table = (
        f'<div class="table-wrap pay-mix-table"><table class="chart-table"><caption>{esc(mix_label)}</caption>'
        f'<thead><tr><th scope="col">{t["mix_head"]}</th>'
        + "".join(f'<th scope="col">{esc(n)}</th>' for n in group_names)
        + "</tr></thead><tbody>"
        + "".join(
            f'<tr><th scope="row">{r[0]}</th>'
            + "".join(f'<td class="num">{c}</td>' for c in r[1:])
            + "</tr>"
            for r in mix_rows
        )
        + "</tbody></table></div>"
    )

    # Every year at a glance.
    year_head = (
        (
            "Fiscal year",
            "Employees listed",
            "Total pay",
            "Median",
            "Mean",
            "Highest",
            "Inflation-adjusted bar",
            "Above it",
        )
        if en
        else (
            "Exercice",
            "Employés inscrits",
            "Rémunération totale",
            "Médiane",
            "Moyenne",
            "Plus élevé",
            "Seuil indexé",
            "Au-dessus",
        )
    )
    year_caption = (
        f"British Columbia public service employees paid $75,000 or more, by fiscal year, FYE 2007 to FYE {latest}"
        if en
        else f"Employés de la fonction publique de la Colombie-Britannique payés 75 000 $ ou plus, par exercice, de 2006-2007 à {latest - 1}-{latest}"
    )
    year_table = (
        f'<div class="table-wrap"><table class="chart-table"><caption>{esc(year_caption)}</caption><thead><tr>'
        + "".join(f'<th scope="col">{h}</th>' for h in year_head)
        + "</tr></thead><tbody>"
        + "".join(
            f'<tr><th scope="row">{_fye(y, lang)}</th>'
            f'<td class="num">{count(per[y]["n"])}</td>'
            f'<td class="num">{_mdollars(per[y]["total"], lang)}</td>'
            f'<td class="num">{money(per[y]["median"])}</td>'
            f'<td class="num">{money(per[y]["mean"])}</td>'
            f'<td class="num">{money(per[y]["max"])}</td>'
            f'<td class="num">{money(per[y]["bar"])}</td>'
            f'<td class="num">{count(per[y]["n_adj"])}</td></tr>'
            for y in reversed(years)
        )
        + "</tbody></table></div>"
    )

    # The employee table: the recorded first page of the latest year; the
    # script replaces it with live answers.
    ledger_rows = "".join(
        "<tr>"
        + (
            f'<td lang="en">{esc(r["position_title"])}</td>'
            if r["position_title"]
            else f"<td>{esc(t['untitled'])}</td>"
        )
        + f"<td>{esc(data['labels'].get(r['inferred_category'], r['inferred_category']))}</td>"
        + f'<td class="num">{_fye(r["fiscal_year"], lang)}</td>'
        + f'<td class="num">{money(r["amount"])}</td></tr>'
        for r in data["ledger"]["rows"]
    )

    others = _payroll_others(data["others"], lang)
    payload = {
        "lang": lang,
        "mcp": PAYROLL_MCP_URL,
        "prov": others.pop("payload"),
        "latest": latest,
        "years": years,
        "firstTitled": PAYROLL_FIRST_TITLED,
        "cap": cap,
        "y": {
            str(y): {
                **{
                    k: per[y][k]
                    for k in (
                        "n",
                        "total",
                        "median",
                        "mean",
                        "max",
                        "top",
                        "bar",
                        "n_adj",
                        "total_adj",
                        "median_adj",
                    )
                },
                "f": round(per[y]["f"], 6),
            }
            for y in years
        },
        "bands": {str(y): data["bands"][y] for y in years},
        # [category, employees, median, total]
        "cats": {str(y): [[k, n, m, tot] for k, n, tot, m in data["cats"][y]] for y in years},
        "labels": data["labels"],
        "top": list(PAYROLL_TOP),
        "rest": PAYROLL_REST[lang],
        "t": t,
    }
    year_options = "".join(
        f'<option value="{y}"{" selected" if y == latest else ""}>{_fye(y, lang)}</option>'
        for y in reversed(years)
    )
    cat_options = "".join(
        f'<option value="{esc(k)}">{esc(v)}</option>'
        for k, v in sorted(data["labels"].items(), key=lambda kv: kv[1])
    )
    case = data["case"]
    source = (
        f'<span class="case-source">{"Source:" if en else f"Source{NBSP}:"} '
        + (
            "Government of British Columbia, "
            if en
            else "Gouvernement de la Colombie-Britannique, "
        )
        + f'<a href="{esc(data["dataset_url"])}">'
        + (
            "CRF detailed schedules of payments, employees paid $75,000 or more"
            if en
            else "annexes détaillées des paiements du Fonds du revenu consolidé, employés payés 75 000 $ ou plus"
        )
        + "</a>, "
        + ("via" if en else "par")
        + " <code>salary_summarize</code>"
        + "</span>"
    )
    cpi_source = (
        f'<span class="case-source">{"Prices:" if en else f"Prix{NBSP}:"} '
        + ("Statistics Canada, " if en else "Statistique Canada, ")
        + _wds_cite(data["cpi"], lang)
        + (
            ", British Columbia CPI, all-items"
            if en
            else ", IPC de la Colombie-Britannique, ensemble"
        )
        + "</span>"
    )
    return {
        "pay_captured": esc(long_date(case["captured"], lang)),
        "pay_calls": str(len(case["calls"])),
        "pay_rows": count(data["rows_total"]),
        "pay_years": str(len(years)),
        "pay_latest": _fye(latest, lang),
        "pay_first": _fye(years[0], lang),
        "pay_latest_n": count(now["n"]),
        "pay_first_n": count(per[years[0]]["n"]),
        "pay_latest_adj": count(now["n_adj"]),
        "pay_latest_bar": money(now["bar"]),
        "pay_median_real_first": money(per[years[0]]["median"] * per[years[0]]["f"]),
        "pay_median_latest": money(now["median"]),
        "pay_tiles": f'<ul class="pulse-tiles pay-tiles" data-pay-tiles>{"".join(tiles)}</ul>',
        "pay_trend_tiles": f'<ul class="pulse-tiles pay-tiles">{"".join(trend_tiles)}</ul>',
        "pay_first_titled": _fye(PAYROLL_FIRST_TITLED, lang),
        "pay_year_options": year_options,
        "pay_cat_options": cat_options,
        "pay_chart_hist": chart_hist,
        "pay_chart_cat": chart_cat,
        "pay_chart_trend": chart_trend,
        "pay_mix_table": mix_table,
        "pay_year_table": year_table,
        "pay_ledger_rows": ledger_rows,
        "pay_source": source,
        "pay_cpi_source": cpi_source,
        "pay_data": esc_json(payload),
        "how_payroll": how_block(case, "payroll", lang),
        "pay_on_n": count(data["others"]["on"]["per_year"][data["others"]["on"]["latest"]]["n"]),
        "pay_on_latest": str(data["others"]["on"]["latest"]),
        "pay_ab_latest": str(data["others"]["ab"]["latest"]),
        "pay_ab_first": str(data["others"]["ab"]["years"][0]),
        "pay_on_first": str(data["others"]["on"]["years"][0]),
        "pay_ab_bar": money(data["others"]["ab"]["threshold"]),
        "pay_ab_low": _payroll_low(data["others"]["ab"], lang),
        **others,
    }


def _payroll_low(alberta: dict[str, Any], lang: Lang) -> str:
    """The latest year's sentence on people listed below Alberta's bar."""
    year = alberta["latest"]
    text = PAYROLL_JS_TEXT[lang]["ab_low"]
    n = number(alberta["per_year"][year]["low"], lang)
    return esc(text.replace("{n}", n).replace("{year}", str(year)))


def _payroll_others(others: dict[str, dict[str, Any]], lang: Lang) -> dict[str, Any]:
    """The other provinces' dashboard: the first province's latest year drawn
    here for readers without JavaScript, and every province's figures for
    assets/payroll.js to redraw from."""
    t = PAYROLL_JS_TEXT[lang]
    key = PAYROLL_OTHERS[0]
    prov = others[key]
    words = PAYROLL_PROVINCE[key][lang]
    years, latest, per = prov["years"], prov["latest"], prov["per_year"]
    now, before, first = per[latest], per.get(latest - 1), per[years[0]]

    def money(v: float) -> str:
        return dollars(round(v), lang, cents=False)

    def count(v: float) -> str:
        return number(v, lang)

    vs = f" {t['vs']} {latest - 1}"

    def change(k: str) -> str:
        return _signed_pct(now[k], before[k], lang) + vs if before else ""

    # Ledger tiles. The fifth is Ontario's count above its indexed bar, or
    # Alberta's own bar, which Alberta sets each year.
    top = f'<span lang="en">{esc(now["top"])}</span>' if now["top"] else ""
    where = f' · <span lang="en">{esc(now["where"])}</span>' if now["where"] else ""
    tiles = [
        _payroll_tile("n", t["prov_n"], count(now["n"]), change("n")),
        _payroll_tile("total", t["total"], _mdollars(now["total"], lang), change("total")),
        _payroll_tile("median", t["median"], money(now["median"]), change("median")),
        _payroll_tile("mean", t["mean"], money(now["mean"]), change("mean")),
        _payroll_tile(
            "adj",
            t["n_adj"] if "n_adj" in now else t["prov_bar"],
            count(now["n_adj"]) if "n_adj" in now else money(now["bar"]),
            t["bar_word"] + " " + money(now["adj_bar"]) if "n_adj" in now else t["prov_bar_note"],
        ),
        _payroll_tile("max", t["max"], money(now["max"]), top + where, wide=True),
    ]
    tiles_html = (
        '<ul class="pulse-tiles pay-tiles" data-prov-tiles>'
        + "".join(tiles).replace("data-tile=", "data-prov-tile=")
        + "</ul>"
    )

    # Trends tiles: the latest year against the first, as paid and after inflation.
    since = f" {t['since']} {years[0]}"
    after = " " + t["after_inflation"]
    # Alberta's bar moves by its own rule, so its amounts are not compared over years.
    indexed = "n_adj" in now
    real_total = real_median = real_mean = t["bar_moved"]
    if indexed:
        real_total = (
            _signed_pct(now["total_adj"], first["total_adj"] * first["f"], lang)
            + " "
            + t["adj_after"]
        )
        real_median = (
            _signed_pct(now["median_adj"], first["median_adj"] * first["f"], lang) + since + after
        )
        real_mean = (
            _signed_pct(
                now["total_adj"] / now["n_adj"],
                first["total_adj"] / first["n_adj"] * first["f"],
                lang,
            )
            + since
            + after
        )
    top_sector = prov["sectors"][latest][0]
    trend_tiles = [
        _payroll_tile(
            "t_n", t["prov_n"], count(now["n"]), _signed_pct(now["n"], first["n"], lang) + since
        ),
        _payroll_tile(
            "t_total",
            t["total"],
            _mdollars(now["total"], lang),
            _signed_pct(now["total"], first["total"], lang) + since + "; " + real_total,
        ),
        _payroll_tile(
            "t_median",
            t["median_adj"] if indexed else t["median"],
            money(now["median_adj"] if indexed else now["median"]),
            real_median,
        ),
        _payroll_tile(
            "t_mean",
            t["mean_adj"] if indexed else t["mean"],
            money(now["total_adj"] / now["n_adj"] if indexed else now["mean"]),
            real_mean,
        ),
        _payroll_tile(
            "t_top",
            t["prov_largest"].format(groups=words["groups"]),
            esc(top_sector[0]),
            percent(top_sector[1] / now["n"] * 100, lang) + " " + t["of_listed"],
            wide=True,
        ),
    ]
    trend_tiles_html = (
        '<ul class="pulse-tiles pay-tiles">'
        + "".join(trend_tiles).replace("data-tile=", "data-prov-ttile=")
        + "</ul>"
    )

    # The latest year's salary bands, from the listing bar up to the cap.
    hist: list[tuple[str, float]] = []
    under = over = 0.0
    for start, n in prov["bands"][latest]:
        if now["bar"] and start + 10000 <= now["bar"]:
            under += n
        elif start >= PAYROLL_BAND_CAP:
            over += n
        else:
            hist.append((_kdollars(max(start, now["bar"] or 0), lang), n))
    if under:
        hist.insert(0, (f"<{_kdollars(now['bar'], lang)}", under))
    hist.append((f"{_kdollars(PAYROLL_BAND_CAP, lang)}+", over))
    hist_label = t["prov_hist"].format(who=words["who"], year=latest)
    chart_hist = chart_table(
        charts.grouped_bars(
            [c for c, _ in hist],
            [(t["prov_n"], [v for _, v in hist])],
            label=hist_label,
            value_format=count,
        ),
        "pay-prov-hist",
        lang,
        hist_label,
        (t["hist_head_band"], t["prov_n"]),
        [[c, count(v)] for c, v in hist],
    )

    rows = prov["sectors"][latest]
    sector_label = t["prov_sector"].format(who=words["who"], groups=words["groups"], year=latest)
    chart_sector = chart_table(
        charts.hbar_chart(
            [(r[0], r[1]) for r in rows[:14]],
            label=sector_label,
            value_format=count,
            log=False,
        ),
        "pay-prov-sector",
        lang,
        sector_label,
        (t["prov_head_group"], t["prov_n"], t["median"]),
        [[r[0], count(r[1]), money(r[2])] for r in rows],
    )
    trend_label = t["prov_trend"].format(who=words["who"], first=years[0], year=latest)
    chart_trend = chart_table(
        charts.line_chart(
            [(f"{y}-12-31", float(per[y]["n"])) for y in years],
            label=trend_label,
            value_format=count,
            x_tick_format=lambda iso: iso[:4],
            date_format=lambda iso: iso[:4],
        ),
        "pay-prov-trend",
        lang,
        trend_label,
        (t["prov_head_year"], t["prov_n"], t["median"], t["max"]),
        [
            [str(y), count(per[y]["n"]), money(per[y]["median"]), money(per[y]["max"])]
            for y in reversed(years)
        ],
    )
    year_head = [t["prov_head_year"], t["prov_n"], t["total"], t["median"], t["mean"], t["max"]]
    year_head.append(t["n_adj"] if "n_adj" in now else t["prov_bar"])
    years_table = (
        '<div class="table-wrap"><table class="chart-table">'
        f"<caption>{esc(trend_label)}</caption><thead><tr>"
        + "".join(f'<th scope="col">{h}</th>' for h in year_head)
        + "</tr></thead><tbody>"
        + "".join(
            f'<tr><th scope="row">{y}</th>'
            f'<td class="num">{count(per[y]["n"])}</td>'
            f'<td class="num">{_mdollars(per[y]["total"], lang)}</td>'
            f'<td class="num">{money(per[y]["median"])}</td>'
            f'<td class="num">{money(per[y]["mean"])}</td>'
            f'<td class="num">{money(per[y]["max"])}</td>'
            f'<td class="num">'
            f"{count(per[y]['n_adj']) if 'n_adj' in per[y] else money(per[y]['bar']) if per[y]['bar'] else t['bar_unknown']}</td></tr>"
            for y in reversed(years)
        )
        + "</tbody></table></div>"
    )
    sources = {
        k: (
            f'<span class="case-source">{"Source:" if lang == "en" else f"Source{NBSP}:"} '
            f'<a href="{esc(others[k]["dataset_url"])}">'
            f"{esc(PAYROLL_PROVINCE[k][lang]['source'])}</a>, "
            + ("via" if lang == "en" else "par")
            + " <code>salary_summarize</code></span> "
            f'<span class="case-source">{"Prices:" if lang == "en" else f"Prix{NBSP}:"} '
            + ("Statistics Canada, " if lang == "en" else "Statistique Canada, ")
            + _wds_cite(others[k]["cpi"], lang)
            + (
                f", {PAYROLL_PROVINCE[k][lang]['name']} CPI, all-items, annual average"
                if lang == "en"
                else f", IPC, {PAYROLL_PROVINCE[k][lang]['name']}, ensemble, moyenne annuelle"
            )
            + "</span>"
        )
        for k in PAYROLL_OTHERS
    }
    payload = {
        k: {
            "name": PAYROLL_PROVINCE[k][lang]["name"],
            "who": PAYROLL_PROVINCE[k][lang]["who"],
            "groups": PAYROLL_PROVINCE[k][lang]["groups"],
            "source": sources[k],
            "latest": others[k]["latest"],
            "first": others[k]["years"][0],
            "years": others[k]["years"],
            "y": {str(y): v for y, v in others[k]["per_year"].items()},
            "sectors": {str(y): v for y, v in others[k]["sectors"].items()},
            "bands": {str(y): v for y, v in others[k]["bands"].items()},
            # The latest year's recorded first page, shown if the live search fails.
            "rows": [
                [r.get("position_title"), r.get("employer"), r.get("fiscal_year"), r.get("amount")]
                for r in others[k]["ledger"]
            ],
        }
        for k in PAYROLL_OTHERS
    }
    return {
        "payload": payload,
        "pay_prov_tiles": tiles_html,
        "pay_prov_trend_tiles": trend_tiles_html,
        "pay_prov_chart_hist": chart_hist,
        "pay_prov_years_table": years_table,
        "pay_prov_latest": str(latest),
        "pay_prov_chart_sector": chart_sector,
        "pay_prov_chart_trend": chart_trend,
        "pay_prov_source": sources[key],
    }


def esc_json(payload: Any) -> str:
    """JSON for a <script type="application/json">: '<' escaped so it cannot close the tag."""
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def _by_month(points: list[tuple[str, float]]) -> dict[str, list[float]]:
    out: dict[str, list[float]] = {}
    for d, v in points:
        out.setdefault(d[:7], []).append(v)
    return out


def _code_list(names: list[str], lang: Lang) -> str:
    """<code>a</code>, <code>b</code> and <code>c</code>."""
    codes = [f"<code>{esc(name)}</code>" for name in names]
    if len(codes) < 2:
        return "".join(codes)
    return f"{', '.join(codes[:-1])} {'and' if lang == 'en' else 'et'} {codes[-1]}"


# On a French page, {{root}} is "../" so the shared assets resolve, but a link
# to another page must stay in French: "../tools.html#t-x" becomes
# "tools.html#t-x". The language switch (it carries hreflang) keeps pointing
# at the English page, and data-pages tells site.js where pages live.
_PAGE_LINK = re.compile(r'(<a\b(?![^>]*\bhreflang=)[^>]*?\bhref=")\.\./([\w-]+\.html)')


def french_links(html_text: str) -> str:
    html_text = _PAGE_LINK.sub(r"\1\2", html_text)
    return html_text.replace('data-root="../"', 'data-root="../" data-pages=""', 1)


# A box that scrolls sideways must take keyboard focus, or a keyboard user
# cannot read what is cut off (axe: scrollable-region-focusable). The code
# blocks, the setup prompt and the tables that scroll are all marked here,
# after rendering, so a new template or fragment gets it without asking. A
# table box is a region named by its table's caption, so every table in one
# needs a <caption> (class="sr" when it would only repeat the heading).
_PRE_TAG = re.compile(r"<pre\b(?![^>]*\btabindex=)")
_CMD_CODE = re.compile(r'(<div class="cmd\b[^"]*">\s*<code)\b(?![^>]*\btabindex=)')
_TABLE_WRAP = re.compile(r'<div class="table-wrap\b[^"]*"(?![^>]*\btabindex=)')
_TABLE_CAPTION = re.compile(r"\s*<table\b[^>]*>\s*<caption\b(?![^>]*\bid=)")


def focusable_scrollers(html_text: str) -> str:
    html_text = _PRE_TAG.sub('<pre tabindex="0"', html_text)
    html_text = _CMD_CODE.sub(r'\1 tabindex="0"', html_text)
    out: list[str] = []
    pos = 0
    for n, match in enumerate(_TABLE_WRAP.finditer(html_text), start=1):
        close = html_text.index(">", match.end()) + 1
        caption = _TABLE_CAPTION.match(html_text, close)
        if not caption:
            snippet = html_text[match.start() : match.start() + 160]
            raise SystemExit(f"a .table-wrap table needs a <caption> to name it: {snippet}")
        label = f"tbl-{n}"
        out.append(html_text[pos : match.end()])
        out.append(f' role="region" aria-labelledby="{label}" tabindex="0"')
        out.append(html_text[match.end() : caption.end()])
        out.append(f' id="{label}"')
        pos = caption.end()
    out.append(html_text[pos:])
    return "".join(out)


# Tabs without JavaScript: the templates mark every panel but the first
# hidden, which is how site.js starts them, but without scripts the tab
# buttons do nothing and those panels could never be read. So every panel
# ships visible, headed by its tab's name (.tab-name, shown only without
# scripts, when the tab list is hidden by site.css), and site.js hides the
# unselected ones as it starts the tabs.
_TABPANEL = re.compile(r'<div role="tabpanel"([^>]*?)\saria-labelledby="([^"]+)"([^>]*)>')
_TAB_BUTTON = re.compile(
    r'<button\b[^>]*\brole="tab"[^>]*\bid="([^"]+)"[^>]*>(.*?)</button>', re.DOTALL
)


def tabs_without_scripts(html_text: str) -> str:
    names = {m.group(1): m.group(2) for m in _TAB_BUTTON.finditer(html_text)}

    def panel(match: re.Match[str]) -> str:
        before, label, after = match.groups()
        attrs = re.sub(r"\shidden\b", "", f'{before} aria-labelledby="{label}"{after}')
        name = names.get(label)
        if name is None:
            raise SystemExit(f"tab panel labelled by a missing tab: {label}")
        return f'<div role="tabpanel"{attrs}><p class="tab-name">{name}</p>'

    return _TABPANEL.sub(panel, html_text)


# Link previews (Open Graph, X/Twitter) repeat each page's own <title> and
# description; head.html holds these marks where they go.
OG_TITLE, OG_DESCRIPTION = "\x00og-title", "\x00og-description"

# The social card (og:image) of each page: assets/og.png unless a page has its
# own, drawn by scripts/make_og_cards.py. X shows a large card as the image
# alone, without the page title, so a page shared on its own (the Pulse page)
# needs a card that says what it is.
OG_IMAGES: dict[str, dict[Lang, tuple[str, str]]] = {
    "pulse.html": {
        "en": (
            "og-pulse.png",
            "Canada’s economy at a glance: growth, jobs, inflation, rates and housing",
        ),
        "fr": (
            "og-pulse-fr.png",
            "L’économie canadienne en un coup d’œil : croissance, emploi, inflation, taux et logement",
        ),
    },
}
OG_DEFAULT: dict[Lang, tuple[str, str]] = {
    "en": ("og.png", "MapleStats MCP: one MCP server for Canadian open data"),
    "fr": ("og.png", "MapleStats MCP : un seul serveur MCP pour les données ouvertes canadiennes"),
}


def og_image(page: str, lang: Lang) -> tuple[str, str]:
    """The absolute URL and the alt text of a page's social card."""
    name, alt = OG_IMAGES.get(page, OG_DEFAULT)[lang]
    return f"{SITE_URL}assets/{name}", esc(alt)


_TITLE = re.compile(r"<title>(.*?)</title>", re.DOTALL)
_META_DESCRIPTION = re.compile(r'<meta name="description" content="([^"]*)">')


def social_meta(html_text: str) -> str:
    title = _TITLE.search(html_text)
    description = _META_DESCRIPTION.search(html_text)
    if not title or not description:
        raise SystemExit("every page needs a <title> and a meta description")
    plain_title = html.escape(html.unescape(title.group(1).strip()), quote=True)
    # In JSON-LD the description is a JSON string, not an HTML attribute.
    ld_description = _json_in_script(html.unescape(description.group(1)))
    return (
        html_text.replace(OG_TITLE, plain_title)
        .replace(OG_DESCRIPTION, description.group(1))
        .replace(json.dumps(LD_DESCRIPTION), ld_description)
    )


# schema.org data for search engines, on the home page only: the site
# (WebSite) and the server it documents (SoftwareApplication). The other
# pages are documentation of the same thing and add nothing a crawler needs.
LD_DESCRIPTION = "\x00ld-description"


def _json_in_script(value: Any) -> str:
    """JSON safe inside <script>: no "</" can close the element early."""
    return json.dumps(value, ensure_ascii=False).replace("</", "<\\/")


def structured_data(page: str, lang: Lang) -> str:
    if page != "index.html":
        return ""
    url = page_url(page, lang)
    data = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebSite",
                "@id": f"{url}#website",
                "url": url,
                "name": "MapleStats MCP",
                "inLanguage": "en-CA" if lang == "en" else "fr-CA",
            },
            {
                "@type": "SoftwareApplication",
                "@id": f"{url}#software",
                "name": "MapleStats MCP",
                "description": LD_DESCRIPTION,
                "url": url,
                "sameAs": [REPO, "https://pypi.org/project/maplestats-mcp/"],
                "applicationCategory": "DeveloperApplication",
                "operatingSystem": "Windows, macOS, Linux",
                "softwareVersion": __version__,
                "license": "https://opensource.org/licenses/MIT",
                "isAccessibleForFree": True,
                "offers": {"@type": "Offer", "price": "0", "priceCurrency": "CAD"},
                "author": {"@type": "Person", "name": "Daniel Sánchez Pazmiño"},
                "image": f"{SITE_URL}assets/og.png",
            },
        ],
    }
    return f'<script type="application/ld+json">{_json_in_script(data)}</script>\n'


# French typography, as Canadian French usage sets it: a narrow no-break
# space before ; ? ! and %, a no-break space before : and inside « ». It is
# applied to the text a reader sees wherever the language is French (a French
# page, or a lang="fr" passage on an English page), so templates, generated
# fragments and the server's French text all get it. Code, scripts and
# anything marked lang="en" are left as they are.
NNBSP, NBSP = "\u202f", "\u00a0"
_MARKUP = re.compile(
    r"<!--.*?-->|<(/?)([a-zA-Z][\w:-]*)((?:[^>\"']|\"[^\"]*\"|'[^']*')*)>", re.DOTALL
)
_LANG_ATTR = re.compile(r'\slang="([a-zA-Z-]*)"')
_TEXT_ATTR = re.compile(
    r'(\s(?:title|aria-label|placeholder|alt|data-more-label|data-less-label|data-label)=")'
    r'([^"]*)(")'
)
_DESCRIPTION = re.compile(r'(\scontent=")([^"]*)(")')
_LITERAL = {"script", "style", "pre", "code", "kbd", "samp", "textarea"}
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta"}
_VOID |= {"source", "wbr"}
# Inline elements continue the text around them; any other tag starts afresh.
_INLINE = {"a", "abbr", "b", "cite", "code", "em", "i", "kbd", "mark", "q", "samp", "small"}
_INLINE |= {"span", "strong", "sub", "sup", "time", "wbr"}
# (what comes before, the mark): the mark takes a space unless it follows one.
_SPACED = (
    (re.compile(r"(^|\S)\s?([;?!]+)(?=[\s)»]|$)"), NNBSP),
    (re.compile(r"(^|\S)\s?(:)(?=\s|$)"), NBSP),
    (re.compile(r"(^|\S)\s?(»)"), NBSP),
)
# A « that ends a text is followed by an element, as in "« <span>": it
# needs its space too.
_OPEN_QUOTE = re.compile(r"«\s?(?=\S|$)")
_PERCENT = re.compile(r"(\d)\s?%")


def french_punctuation(text: str, before: str = "") -> str:
    """Space French punctuation; `before` is the character just before `text`."""

    def spacer(space: str) -> Any:
        def repl(match: re.Match[str]) -> str:
            lead, mark = match.group(1), match.group(2)
            # At the start of the text the mark may follow a tag, as in
            # "<code>x</code>: y"; `before` says whether it touches a word.
            if lead or (before and not before.isspace()):
                return f"{lead}{space}{mark}"
            return match.group(0)

        return repl

    for pattern, space in _SPACED:
        text = pattern.sub(spacer(space), text)
    text = _OPEN_QUOTE.sub("«" + NBSP, text)
    return _PERCENT.sub(r"\1" + NNBSP + "%", text)


def french_typography(html_text: str) -> str:
    """french_punctuation() on every French text and text attribute of a page."""
    out: list[str] = []
    # One (tag, lang, literal) per open element.
    stack: list[tuple[str, str, bool]] = [("", "", False)]
    before = ""
    pos = 0

    def french() -> bool:
        lang = next((lang for _, lang, _ in reversed(stack) if lang), "")
        return lang.startswith("fr") and not stack[-1][2]

    def fix(raw: str, quote: bool, prev: str = "") -> str:
        plain = html.unescape(raw)
        fixed = french_punctuation(plain, prev)
        return raw if fixed == plain else html.escape(fixed, quote=quote)

    for match in _MARKUP.finditer(html_text):
        if match.start() < pos:  # inside a script or style skipped below
            continue
        text = html_text[pos : match.start()]
        if text:
            out.append(fix(text, False, before) if french() else text)
            before = html.unescape(text)[-1:] or before
        pos = match.end()
        closing, name, attrs = match.group(1), (match.group(2) or "").lower(), match.group(3)
        if not name:  # a comment
            out.append(match.group(0))
            continue
        if name not in _INLINE:
            before = ""
        if closing:
            if any(tag == name for tag, _, _ in stack[1:]):
                while stack.pop()[0] != name:
                    pass
            out.append(match.group(0))
            continue
        lang = _LANG_ATTR.search(attrs or "")
        literal = stack[-1][2] or name in _LITERAL
        frame = (name, lang.group(1) if lang else "", literal)
        self_closing = name in _VOID or (attrs or "").rstrip().endswith("/")
        stack.append(frame)
        tag = match.group(0)
        if french():
            tag = _TEXT_ATTR.sub(lambda m: m.group(1) + fix(m.group(2), True) + m.group(3), tag)
            # Text a reader sees: the description, and the title and
            # description cards show when the page is shared.
            if name == "meta" and re.search(
                r'(name="description"|property="og:(title|description)"|'
                r'name="twitter:(title|description)")',
                tag,
            ):
                tag = _DESCRIPTION.sub(
                    lambda m: m.group(1) + fix(m.group(2), True) + m.group(3), tag
                )
        out.append(tag)
        if self_closing:
            stack.pop()
        elif name in ("script", "style"):
            # Raw text: jump to the closing tag without reading the content.
            end = html_text.find(f"</{name}", pos)
            end = len(html_text) if end < 0 else end
            out.append(html_text[pos:end])
            pos = end
    out.append(html_text[pos:])
    return "".join(out)


def french_fragment(fragment: str) -> str:
    """french_typography() on a piece of HTML that is not in a page yet, such as an
    answer the home page's script inserts later: it is read as French, and returned
    without the element that says so."""
    opening, closing = '<span lang="fr">', "</span>"
    return french_typography(opening + fragment + closing)[len(opening) : -len(closing)]


def render(template: str, lang: Lang, context: dict[str, str]) -> str:
    def include(match: re.Match[str]) -> str:
        return render_partial(match.group(1))

    def render_partial(name: str) -> str:
        path = SITE / "_partials" / f"{name}.html"
        return _INCLUDE.sub(include, path.read_text(encoding="utf-8"))

    text = _INCLUDE.sub(include, template)
    text = _LANG_BLOCK.sub(lambda m: m.group(1) if lang == "en" else m.group(2), text)
    missing = sorted(set(_VAR.findall(text)) - set(context))
    if missing:
        raise SystemExit(f"template values not defined: {', '.join(missing)}")
    if "{en}" in text or "{fr}" in text or "{/}" in text:
        raise SystemExit("unbalanced {en}/{fr}/{/} marker in a template")
    return _VAR.sub(lambda m: context[m.group(1)], text)


async def build(out: Path) -> dict[str, int]:
    modules = await collect_modules()
    by_name = {t.name: t for m in modules for t in m.tools}
    index = build_index(modules)
    counts = coverage_counts()
    national = [m for m in modules if m.source.level == "national"]
    missing = set(FEATURED_SOURCES) - {m.key for m in national}
    if missing:
        raise SystemExit(f"FEATURED_SOURCES names no national module: {sorted(missing)}")
    other_national = [m for m in national if m.key not in FEATURED_SOURCES]
    international = [m for m in modules if m.source.level == "international"]
    shared: dict[str, str] = {
        "version": __version__,
        "repo": REPO,
        "tool_count": str(len(by_name)),
        "module_count": str(len(modules)),
        "searchable_count": str(len(index["tools"])),
        "national_count": str(len(national)),
        "other_national_count": str(len(other_national)),
        "international_count": str(len(international)),
        "places_covered": str(counts["places_covered"]),
        "catalogue_count": str(counts["catalogue_count"]),
        "local_catalogue_count": str(counts["local_catalogue_count"]),
        "local_source_count": str(counts["local_source_count"]),
        # A source is one entry on the Sources page: a federal or national
        # module, an international comparator, or a provincial, territorial or
        # city catalogue, agency or feed.
        "source_count": str(len(national) + len(international) + counts["local_source_count"]),
        "search_top": str(index["top"]),
    }
    scripts = reproduce_scripts()
    search_results: dict[Lang, list[str]] = {
        lang: await server_search(SEARCH_EXAMPLE[lang]) for lang in LANGS
    }
    statcan_searched: dict[Lang, list[str]] = {
        lang: await server_search(STATCAN_SEARCH[lang]) for lang in LANGS
    }

    # Render into a fresh directory beside `out` and swap it in only once
    # every page is written, so a failed build leaves the last good output.
    out = safe_out(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{out.name}-", dir=out.parent))
    stage.chmod(0o755)  # mkdtemp makes it private; the site is served as is
    try:
        pages = _write_site(
            stage,
            modules,
            by_name,
            index,
            counts,
            shared,
            scripts,
            search_results,
            statcan_searched,
        )
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    old = out.with_name(f"{stage.name}-old")
    if out.exists():
        _rename(out, old)
    _rename(stage, out)
    shutil.rmtree(old, ignore_errors=True)
    return {"tools": len(by_name), "modules": len(modules), "pages": pages}


def _rename(source: Path, target: Path, tries: int = 10, wait: float = 0.5) -> None:
    """Rename a directory, retrying while Windows refuses it.

    Right after a build writes hundreds of files, a virus scanner or the
    search indexer can hold one open, and the rename of the folder fails with
    PermissionError for a moment. Other systems succeed on the first try.
    """
    for attempt in range(tries):
        try:
            source.rename(target)
            return
        except PermissionError:
            if attempt == tries - 1:
                raise
            time.sleep(wait)


def safe_out(out: Path) -> Path:
    """`out`, resolved, or an error if replacing it would delete sources.

    The build replaces its output directory wholesale, so `--out site` would
    delete the templates and `--out .` the whole checkout. Output inside the
    repository elsewhere (build/site, the default) is fine.
    """
    out = out.resolve()
    if out == ROOT or out in ROOT.parents:
        raise SystemExit(
            f"--out {out} is the repository or contains it; choose another directory (the default is build/site)"
        )
    for source in (SITE, ROOT / "src"):
        if out == source or out in source.parents or source in out.parents:
            raise SystemExit(
                f"--out {out} overlaps {source.relative_to(ROOT)}/, which holds sources; "
                "choose another directory (the default is build/site)"
            )
    return out


def _write_site(
    out: Path,
    modules: list[ModuleDoc],
    by_name: dict[str, ToolDoc],
    index: dict[str, Any],
    counts: dict[str, int],
    shared: dict[str, str],
    scripts: list[tuple[str, str]],
    search_results: dict[Lang, list[str]],
    statcan_searched: dict[Lang, list[str]],
) -> int:
    """Every page, asset and llms.txt into `out`; returns the page count."""
    shutil.copytree(SITE / "assets", out / "assets", dirs_exist_ok=True)
    (out / "assets" / "search-index.json").write_text(
        json.dumps(index, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    module_names = {m.key: [m.source.short("en"), m.source.short("fr")] for m in modules}
    (out / "assets" / "modules.json").write_text(
        json.dumps(module_names, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )

    (out / "llms.txt").write_text(llms_txt(modules, counts), encoding="utf-8")

    pages = sorted(p for p in SITE.glob("*.html"))
    stata_help = {lang: stata_sections(lang) for lang in LANGS}
    build_day = build_date()
    cases = {lang: case_context(lang, modules) for lang in LANGS}
    for lang in LANGS:
        root = "" if lang == "en" else "../"
        target_dir = out if lang == "en" else out / "fr"
        target_dir.mkdir(parents=True, exist_ok=True)
        statcan = statcan_context(modules, lang, root, statcan_searched[lang])
        toronto = toronto_context(modules, lang)
        pulse = pulse_context(lang)
        pulse_provincial = pulse_provincial_context(lang)
        pulse_territorial = pulse_territorial_context(lang)
        payroll = payroll_context(lang)
        inflation = inflation_context(lang)
        for page in pages:
            context = {
                **shared,
                **captured_call(lang),
                **install_context(lang),
                **cases[lang],
                **statcan,
                **toronto,
                **pulse,
                **pulse_provincial,
                **pulse_territorial,
                "pulse_coverage": pulse_coverage(lang),
                **payroll,
                **inflation,
                "lang": lang,
                "root": root,
                "page": page.name,
                "alt_href": (f"fr/{page.name}" if lang == "en" else f"../{page.name}"),
                "site_url": SITE_URL,
                "build_date": long_date(build_day.isoformat(), lang),
                "build_month": month_year(build_day, lang),
                "canonical": page_url(page.name, lang),
                "url_en": page_url(page.name, "en"),
                "url_fr": page_url(page.name, "fr"),
                "og_title": OG_TITLE,
                "og_description": OG_DESCRIPTION,
                "og_image": og_image(page.name, lang)[0],
                "og_image_alt": og_image(page.name, lang)[1],
                "structured_data": structured_data(page.name, lang),
                "search_query": esc(SEARCH_EXAMPLE[lang]),
                "agent_prompt": esc(AGENT_PROMPT[lang]),
                "search_suggestions": suggestion_buttons(lang),
                "plan_question": esc(PLAN_QUESTION[lang]),
                "plan_panel": plan_panel(lang, root),
                "reproduce_tabs": script_tabs(scripts, "rp", SHOW_MORE[lang]),
                "cur_tools": ' aria-current="page"' if page.name == "tools.html" else "",
                "cur_sources": ' aria-current="page"' if page.name == "sources.html" else "",
                "cur_connect": ' aria-current="page"' if page.name == "connect.html" else "",
                "cur_about": ' aria-current="page"' if page.name == "about.html" else "",
                "cur_benchmarks": ' aria-current="page"' if page.name == "benchmarks.html" else "",
                "cur_cases": ' aria-current="page"' if page.name == "cases.html" else "",
                "cur_statcan": ' aria-current="page"' if page.name == "statcan.html" else "",
                "cur_toronto": ' aria-current="page"' if page.name == "toronto.html" else "",
                "cur_stata": ' aria-current="page"' if page.name in STATA_PAGES else "",
                **{
                    f"cur_stata_{key}": ' aria-current="page"' if page.name == name else ""
                    for name, key in STATA_PAGES.items()
                },
                **{f"stata_{name}": html for name, html in stata_help[lang].items()},
                "cur_pulse": ' aria-current="page"' if page.name == "pulse.html" else "",
                "cur_payroll": ' aria-current="page"' if page.name == "payroll.html" else "",
                "cur_inflation": ' aria-current="page"' if page.name == "inflation.html" else "",
                "cur_apps": " is-current"
                if page.name in ("pulse.html", "inflation.html", "payroll.html", "cases.html")
                else "",
                "cur_guides": " is-current"
                if page.name in ("statcan.html", "toronto.html")
                else "",
                "cur_contributing": (
                    ' aria-current="page"' if page.name == "contributing.html" else ""
                ),
                "search_results": result_items(search_results[lang], by_name, lang, root),
                "coverage_matrix": coverage_matrix(lang),
                "coverage_lists": coverage_lists(lang),
                "national_sources": national_sources(modules, lang, root),
                "international_sources": international_sources(modules, lang, root),
                "atlas": atlas(modules, lang),
                "atlas_index": atlas_index(modules, lang),
                "level_filters": level_filters(modules, lang),
            }
            rendered = render(page.read_text(encoding="utf-8"), lang, context)
            if page.name in (
                "statcan.html",
                "toronto.html",
                "pulse.html",
                "payroll.html",
                "inflation.html",
            ):
                rendered = link_tools(rendered, set(by_name), root)
            if lang == "fr":
                rendered = french_links(rendered)
            rendered = tabs_without_scripts(focusable_scrollers(rendered))
            # Both languages: English pages have French passages too.
            rendered = french_typography(rendered)
            # After the typography, so a French preview is spaced as the page is.
            rendered = social_meta(rendered)
            (target_dir / page.name).write_text(rendered, encoding="utf-8")
    for lang in LANGS:
        target_dir = out if lang == "en" else out / "fr"
        for old, new in REDIRECTS.items():
            (target_dir / old).write_text(redirect_page(new, lang), encoding="utf-8")
    (out / "sitemap.xml").write_text(sitemap([p.name for p in pages], build_day), encoding="utf-8")
    (out / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\n\nSitemap: {SITE_URL}sitemap.xml\n", encoding="utf-8"
    )
    (out / "404.html").write_text(not_found_page(), encoding="utf-8")
    return len(pages) * len(LANGS)


def redirect_page(target: str, lang: Lang) -> str:
    """A moved page: it sends the visitor on, carrying any #fragment across.

    Not in the sitemap, and marked noindex; the canonical link names the new page.
    """
    page, _, fragment = target.partition("#")
    title = "Page moved" if lang == "en" else "Page déplacée"
    text = "This page moved to" if lang == "en" else "Cette page a été déplacée vers"
    return french_typography(
        f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="robots" content="noindex">
<link rel="canonical" href="{page_url(page, lang)}">
<meta http-equiv="refresh" content="0; url={target}">
<script>location.replace("{page}" + (location.hash || "#{fragment}"))</script>
<title>{title} · MapleStats MCP</title>
</head>
<body>
<p>{text} <a href="{target}">{page_url(page, lang)}</a>.</p>
</body>
</html>
"""
    )


def sitemap(names: list[str], lastmod: date) -> str:
    """Every page in both languages, each naming its other-language twin.

    Every page is regenerated on each build, so each one's lastmod is the build date.
    """
    entries = []
    # The home page first; the rest in file order.
    for name in sorted(names, key=lambda n: (n != "index.html", n)):
        alternates: tuple[tuple[str, Lang], ...] = (("en", "en"), ("fr", "fr"), ("x-default", "en"))
        links = "".join(
            f'<xhtml:link rel="alternate" hreflang="{code}" href="{page_url(name, lang)}"/>'
            for code, lang in alternates
        )
        entries += [
            f"<url><loc>{page_url(name, lang)}</loc><lastmod>{lastmod.isoformat()}</lastmod>{links}</url>"
            for lang in LANGS
        ]
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
        'xmlns:xhtml="http://www.w3.org/1999/xhtml">\n' + "\n".join(entries) + "\n</urlset>\n"
    )


def not_found_page() -> str:
    """404.html, in both languages on one page.

    One bilingual page, not a fr/404.html as well: GitHub Pages serves only the
    404.html at the site root, whatever the path that was missed, so a French
    twin would never be shown. The French section is marked lang="fr".

    GitHub Pages serves it for any missing path under the site, at whatever
    depth, so every link and asset is absolute from the site's own path.
    """
    base = urlsplit(SITE_URL).path or "/"
    return french_typography(
        f"""<!doctype html>
<html lang="en" data-root="{base}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>Page not found · Page introuvable · MapleStats MCP</title>
<link rel="stylesheet" href="{base}assets/fonts.css">
<link rel="stylesheet" href="{base}assets/site.css">
<link rel="icon" href="{base}assets/mark.svg" type="image/svg+xml">
<link rel="icon" href="{base}assets/favicon.ico" sizes="48x48">
<link rel="apple-touch-icon" href="{base}assets/apple-touch-icon.png">
<script>try{{var t=localStorage.getItem("maplestats:theme");if(t==="dark"||t==="light")document.documentElement.dataset.theme=t}}catch(e){{}}</script>
</head>
<body>
<main id="main" class="wrap not-found">
  <p><a href="{base}"><img src="{base}assets/logo.svg" width="96" height="96" alt="MapleStats MCP"></a></p>
  <section>
    <h1>Page not found</h1>
    <p>There is no page at this address. It may have moved.</p>
    <p><a href="{base}">MapleStats MCP home</a> · <a href="{base}tools.html">All tools</a></p>
  </section>
  <section lang="fr">
    <h2>Page introuvable</h2>
    <p>Il n'y a pas de page à cette adresse. Elle a peut-être été déplacée.</p>
    <p><a href="{base}fr/">Accueil de MapleStats MCP</a> · <a href="{base}fr/tools.html">Tous les outils</a></p>
  </section>
</main>
</body>
</html>
"""
    )


def llms_txt(modules: list[ModuleDoc], counts: dict[str, int]) -> str:
    """The catalogue as Markdown for agents (llmstxt.org), English only."""
    lines = [
        "# MapleStats MCP",
        "",
        (
            "> One MCP server for Canadian open data: Statistics Canada, the Bank of Canada, "
            f"CMHC, federal agencies, the federal portal and {counts['local_catalogue_count']} "
            "provincial, territorial and city open-data catalogues, in "
            "English and French. Clients see plan_query, search_tools and call_tool; every "
            "other tool is found with search_tools and run with call_tool."
        ),
        "",
        (
            "Connect (hosted, no install, no API key): "
            "`claude mcp add --transport http --scope user maplestats "
            "https://mcp.maplestats.danielstats.io/mcp`, or add that address as a remote MCP "
            f"server. Or run it locally (stdio): `{UVX_COMMAND}`"
            + ("" if ON_PYPI else " (from GitHub until the first PyPI release)")
            + f". Setup steps for an agent, per client: {REPO}#the-easiest-way-ask-your-agent"
        ),
        "",
        "## Docs",
        "",
        f"- [Connect]({page_url('connect.html', 'en')}): install and client setup, per client",
        f"- [Tools]({page_url('tools.html', 'en')}): every tool with its parameters",
        f"- [Sources]({page_url('sources.html', 'en')}): which agencies and portals cover where",
        f"- [Statistics Canada]({page_url('statcan.html', 'en')}): tables, census and microdata",
        f"- [City of Toronto]({page_url('toronto.html', 'en')}): open.toronto.ca datasets, what their columns mean, and the portal's rules",
        f"- [Stata]({page_url('stata.html', 'en')}): the maplestats command for Stata 17 or newer: installation, quick start and commands",
        f"- [Stata examples]({page_url('stata-examples.html', 'en')}): worked examples of the maplestats command",
        f"- [Stata help file]({page_url('stata-help.html', 'en')}): the maplestats command's syntax, options and stored results",
        f"- [Pulse]({page_url('pulse.html', 'en')}): a running read on the Canadian economy, for Canada, each province and each territory, every figure fetched through MapleStats",
        f"- [Household inflation]({page_url('inflation.html', 'en')}): estimated inflation for renters and for owners with and without a mortgage beside the official CPI, with a calculator for your own spending",
        f"- [Payroll Explorer]({page_url('payroll.html', 'en')}): British Columbia public service pay since FYE2007, with Alberta's and Ontario's salary disclosure lists, a dashboard drawn from the salary_ tools, without names",
        f"- [Demos]({page_url('cases.html', 'en')}): recorded calls behind real questions",
        f"- [FAQ and licences]({page_url('faq.html', 'en')}): whether queries are saved, and what applies to the data",
        f"- [About]({page_url('about.html', 'en')}): what MapleStats is, who builds it, alternatives",
        f"- [Contributing]({page_url('contributing.html', 'en')}): report a number, suggest a source, add code",
        f"- [Agent skill]({REPO}/blob/main/skills/maplestats/SKILL.md): how an agent should use MapleStats (Agent Skills format)",
        "",
    ]
    tools_url = page_url("tools.html", "en")
    for module in ordered(modules, "en"):
        lines.append(f"## {module.source.en} ({module.key})")
        lines.append("")
        lines.extend(f"- [{t.name}]({tools_url}#t-{t.name}): {t.summary}" for t in module.tools)
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output directory")
    args = parser.parse_args()
    stats = asyncio.run(build(args.out))
    print(
        f"Built {stats['pages']} pages for {stats['tools']} tools in {stats['modules']} modules -> {args.out}"
    )


if __name__ == "__main__":
    main()
