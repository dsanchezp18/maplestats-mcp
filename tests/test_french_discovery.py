"""French queries must find the same tools through search_tools as English ones.

Every tool carries a `Mots-clés :` line for BM25SearchTransform to index;
these pairs pin down the domain terms a francophone user actually types,
so a docstring edit that drops one fails here rather than silently.

Every case runs under both GIS profiles (tests/gis_profiles.py); with MAPLE_GIS=0 a case
whose tool the profile hides asserts that the tool is not offered.
"""

from __future__ import annotations

import asyncio
import re

import pytest
from fastmcp import Client

from tests.gis_profiles import PROFILES, hides, profile_env, server_for

TOP_N = 3

CASES = [
    ("taux d'homicides par ville", "wds_search_cubes"),
    ("insécurité alimentaire", "wds_search_cubes"),
    ("cas de grippe cette semaine", "phac_infobase_list_datasets"),
    ("taux de chômage", "statcan_indicators_get_indicators"),
    ("indice des prix à la consommation", "statcan_indicators_get_indicators"),
    ("PIB par industrie", "wds_search_cubes"),
    ("profil de quartier Regent Park Toronto", "toronto_get_neighbourhood_profile"),
    ("notes RentSafeTO des immeubles par quartier électoral", "toronto_summarize_apartment_scores"),
    ("locations à court terme Airbnb à Toronto", "toronto_summarize_short_term_rentals"),
    ("inspection des restaurants DineSafe Toronto", "toronto_search_dinesafe"),
    ("première estimation du PIB avant révisions", "wds_get_series_as_of"),
    ("classification des industries SCIAN", "rdaas_get_classification"),
    ("mises en chantier", "cmhc_list_categories"),
    ("taux directeur", "boc_search_series"),
    ("projections climatiques température future 2050 scénario", "eccc_coverages_get_data"),
    ("recherche de marques de commerce", "ised_cipo_search_trademarks"),
    ("ronde d'invitations entrée express", "ircc_list_express_entry_rounds"),
    ("danger d'incendie Alberta cote extrême", "ab_wildfire_get_fire_danger"),
    ("interdiction de feu restriction Alberta comté", "ab_wildfire_get_fire_restrictions"),
    ("recherche de jeux de données ouverts Québec", "ckan_search_datasets"),
    # Permis, licences et inspections municipaux sur les portails, 2026-10-27.
    ("permis de construction Montréal", "ckan_search_datasets"),
    ("inspections des restaurants Montréal", "ckan_search_datasets"),
    ("licences d'entreprises Vancouver", "opendatasoft_vancouver_search_datasets"),
    ("qualité de l'eau potable Edmonton", "epcor_get_daily_water_quality"),
    ("indice des prix des propriétés MLS ACI", "crea_get_hpi_links"),
    ("horaire des autobus de la STM passages prévus à un arrêt", "transit_get_stop_departures"),
    (
        "organismes de transport en commun base de données nationale GTFS",
        "transit_list_national_agencies",
    ),
    ("demande d'électricité Ontario par heure", "electricity_ontario_get_hourly_demand"),
    ("valeur des débarquements de homard", "dfo_landings_get_landings"),
    ("production hydroélectrique Hydro-Québec par source", "electricity_quebec_get_generation"),
    ("prix du pool de l'électricité en Alberta", "electricity_alberta_get_pool_price"),
    ("table des marées pleine mer basse mer", "dfo_iwls_get_water_levels"),
    ("données économiques Alberta taux de chômage", "ab_economic_get_data"),
    ("avis de la Gazette du Canada projets de règlement", "gazette_get_issue"),
    ("vote au Sénat sénateurs projet de loi", "senate_list_votes"),
    # Plurals and missing accents, fixed by shared/search.py (2026-09-24).
    ("loyers", "cmhc_get_table_data"),
    ("code R reproductible script Stata", "reproduce_code"),
    ("vérifier les chiffres de ma réponse", "check_answer"),
    (
        "rencontres de lobbyistes avec les ministères en Colombie-Britannique",
        "bc_lobbyists_search_activity_reports",
    ),
    ("fichiers de microdonnées à grande diffusion", "statcan_pumf_search"),
    ("exportations par code SH vers les États-Unis", "cimt_get_trade"),
    ("chercher le code SH d'un produit", "cimt_search_commodities"),
    ("principaux partenaires commerciaux du Canada", "cimt_get_top_partners"),
    ("dictionnaire de données poids bootstrap", "statcan_pumf_get_codebook"),
    ("hôpitaux", "cihi_search_indicators"),
    ("hopital", "cihi_search_indicators"),
    ("tremblements de terre", "earthquakes_search"),
    ("entreprises fédérales", "ised_corporations_get_corporation"),
    ("société mère d'une entreprise canadienne", "gleif_get_ownership"),
    ("filiales de la Banque Royale", "gleif_get_ownership"),
    ("chercher l'identifiant d'entité juridique d'une société", "gleif_search_entities"),
    ("rappel de véhicule Transports Canada", "tc_recalls_search"),
    ("rappel d'aliments allergène ACIA", "recalls_search"),
    ("statistiques de rappels par année", "recalls_summarize"),
    ("rappel d'aliments allergènes", "recalls_search"),
    ("rappel alimentaire", "recalls_search"),
    ("numéro d'identification du médicament DIN", "hc_drug_get_product"),
    ("produits de santé naturels homologués numéro NPN", "hc_nhp_search_products"),
    ("homologation des instruments médicaux", "hc_device_search_licences"),
    ("déclarations d'effets indésirables Canada Vigilance", "hc_vigilance_search_reactions"),
    ("rappel de jouets", "recalls_search"),
    ("produits visés par le rappel numéro de lot", "recalls_get"),
    ("comités dont un député est membre", "ourcommons_get_member_roles"),
    ("séisme tremblement de terre magnitude", "earthquakes_search"),
    ("noms géographiques officiels lac rivière", "nrcan_geo_search_names"),
    ("taux de réadmission à l'hôpital ICIS", "cihi_get_indicator_data"),
    # CIHI and CMHC data tables answer in French (paired from the sources).
    ("indicateurs de santé ICIS mortalité", "cihi_search_indicators"),
    # Tableaux de l'ICIS sur la main-d'œuvre de la santé (2026-11-17).
    ("médecins pour 100 000 habitants par province", "cihi_workforce_get_table"),
    ("nombre d'infirmières autorisées par province", "cihi_workforce_get_table"),
    ("effectif de pharmaciens ICIS", "cihi_workforce_list_workbooks"),
    ("préposés aux services de soutien à la personne en Alberta", "cihi_workforce_list_workbooks"),
    ("migration des médecins entre les provinces", "cihi_workforce_get_table"),
    ("tableaux de données SCHL caractéristiques des ménages", "cmhc_dt_list_tables"),
    ("fichier Excel des tableaux de données SCHL", "cmhc_dt_get_download_url"),
    ("dépenses fédérales comptes publics ministère", "gc_infobase_query"),
    ("contrats fédéraux attribués à un fournisseur", "disclosure_search_contracts"),
    ("frais de déplacement des ministres", "disclosure_search_travel"),
    ("frais d'accueil des sous-ministres", "disclosure_search_hospitality"),
    ("débit des pipelines Régie de l'énergie", "cer_query_file"),
    ("enquête sur la consommation d'énergie des ménages", "nrcan_energy_use_list_products"),
    ("surdoses d'opioïdes décès par province", "phac_infobase_query"),
    ("charge virale eaux usées", "phac_infobase_list_datasets"),
    ("livraisons de canola aux silos primaires", "cgc_weekly_query"),
    ("volume de bois récolté par province", "nfd_query_table"),
    ("tableaux de la Base nationale de données forestières", "nfd_list_tables"),
    ("exportations de blé par pays de destination", "cgc_exports_query"),
    ("prix des composants du lait classes spéciales", "cdc_get_component_prices"),
    ("quota total cible nationale de production laitière", "cdc_get_national_quota"),
    ("prix de soutien du beurre", "cdc_get_butter_support_prices"),
    # French review of phac_infobase, cgc, fcac and cdc (2026-09-26), with
    # Quebec usage ("influenza", "forfait bancaire", "chèque sans provision").
    ("surveillance de l'influenza au Québec", "phac_infobase_list_datasets"),
    ("dictionnaire de données santé infobase", "phac_infobase_describe_dataset"),
    ("taux de positivité COVID par province", "phac_infobase_query"),
    ("statistiques hebdomadaires sur le grain", "cgc_weekly_describe"),
    ("stocks de blé dans les silos terminaux", "cgc_weekly_query"),
    ("pays de destination des exportations de grain", "cgc_exports_describe"),
    ("exportations de céréales vers la Chine", "cgc_exports_query"),
    ("comparer les cartes de crédit", "fcac_search_credit_cards"),
    ("carte de crédit remise en argent sans frais annuels", "fcac_search_credit_cards"),
    ("assurance voyage carte de crédit", "fcac_get_credit_card"),
    ("compte chèque sans frais", "fcac_search_bank_accounts"),
    ("forfait bancaire caisse populaire", "fcac_search_bank_accounts"),
    ("frais pour chèque sans provision", "fcac_get_bank_account"),
    ("frais d'insuffisance de fonds compte-chèques", "fcac_get_bank_account"),
    ("offices de commercialisation du lait", "cdc_list_datasets"),
    ("producteurs d'œufs gestion de l'offre", "cdc_list_datasets"),
    ("classification harmonisée du lait", "cdc_get_milk_classes"),
    ("tableaux Excel agence de la statistique Terre-Neuve-et-Labrador", "nl_stats_list_files"),
    ("population trimestrielle Terre-Neuve-et-Labrador feuille Excel", "nl_stats_read_file"),
    ("tableaux du Bureau de la statistique du Yukon", "yukon_stats_list_tables"),
    ("loyer et taux d'inoccupation Yukon Whitehorse", "yukon_stats_query_table"),
    ("sujets du Bureau de la statistique des Territoires du Nord-Ouest", "nwt_stats_list_files"),
    ("chercher un tableau indice des prix des collectivités T.N.-O.", "nwt_stats_search_files"),
    ("lire une feuille de calcul Excel des Territoires du Nord-Ouest", "nwt_stats_read_file"),
    ("fichiers Excel et CSV des données ouvertes de l'Alberta", "ab_opendata_search_datasets"),
    ("lire les lignes d'un fichier Excel Open Alberta", "ab_opendata_read_resource"),
    ("rejets de polluants INRP par installation", "eccc_datamart_npri_facilities"),
    (
        "émissions de gaz à effet de serre des grands émetteurs PDGES",
        "eccc_datamart_ghgrp_facilities",
    ),
    ("lire le fichier Excel d'une ressource CKAN sans DataStore", "ckan_read_resource"),
    ("feuilles et colonnes du fichier d'une ressource CKAN", "ckan_describe_resource"),
    ("résultats électoraux par circonscription candidat élu", "elections_results_get_table"),
    ("élections générales fédérales résultats officiels", "elections_results_list_elections"),
    ("résultats historiques par circonscription depuis 1867", "elections_results_get_historical"),
    (
        "candidats élections fédérales 1997 et 2000 par circonscription",
        "elections_results_get_historical_candidates",
    ),
    (
        "résultats élection provinciale Québec CAQ circonscription",
        "elections_provincial_get_results",
    ),
    ("sièges par parti élection générale Québec", "elections_provincial_get_seats"),
    (
        "élections provinciales disponibles Alberta Colombie-Britannique",
        "elections_provincial_list_elections",
    ),
    ("qui représente la circonscription député actuel", "ourcommons_list_members"),
    ("répartition des sièges par parti Chambre des communes", "ourcommons_get_party_standings"),
    ("Conseil des ministres ordre de préséance", "ourcommons_get_ministry"),
    ("production de lait par province", "cdc_query_market_data"),
    ("nombre de fermes laitières", "cdc_query_market_data"),
    # CFIA animal disease tables (2026-09-26).
    ("maladies à déclaration obligatoire animaux terrestres", "cfia_reportable_diseases"),
    ("nombre annuel de cas de maladies animales ACIA", "cfia_reportable_diseases"),
    ("maladie débilitante chronique chez les cerfs et wapitis", "cfia_disease_detections"),
    ("tuberculose bovine détections", "cfia_disease_detections"),
    ("vache folle ESB cas confirmés", "cfia_disease_detections"),
    ("grippe aviaire lieux infectés", "cfia_avian_influenza"),
    ("influenza aviaire hautement pathogène par province", "cfia_avian_influenza"),
    ("éclosion de grippe aviaire dans les élevages de volailles", "cfia_avian_influenza"),
    # StatCan misses found in the 2026-10-02 review.
    ("taux de chômage mensuel en Alberta", "wds_search_cubes"),
    ("communiqués du Quotidien aujourd'hui", "statcan_daily_get_releases"),
    # The French twins of the 2026-10-14 English fixes: "estimation de population" in
    # the PUMF tabulation tool's French keywords still put it first on 2026-10-16.
    ("estimations de population par province", "wds_search_cubes"),
    ("indice des prix à la consommation mensuel", "wds_search_cubes"),
    ("feux de forêt Colombie-Britannique", "bcgw_get_active_wildfires"),
    # StatCan French keyword pass (2026-10-04).
    ("codes SCIAN et codes de professions CNP", "rdaas_search_classifications"),
    ("profil du recensement de 2021 revenu médian", "statcan_census_profile_get_data"),
    ("système d'accès à distance en temps réel ADTR", "statcan_surveys_search_rtra_datasets"),
    ("commerce international canadien de marchandises CICM", "cimt_get_trade"),
    # StatCan's extra SDMX spaces (CCEI energy information, shared), 2026-10-02.
    ("émissions de gaz à effet de serre par province inventaire", "sdmx_space_get_data"),
    ("recherche de flux de données information sur l'énergie ccie", "sdmx_space_list_flows"),
    ("comparaison internationale du Canada avec les pays de l'OCDE", "worldbank_get_canada_series"),
    (
        "indicateurs du développement dans le monde de la Banque mondiale",
        "worldbank_search_indicators",
    ),
    ("proclamation présidentielle américaine droits de douane", "us_register_search"),
    ("décret présidentiel américain sur les tarifs", "us_register_search"),
    ("numéro de document du Federal Register résumé et PDF", "us_register_get_document"),
    ("taux de droits de douane NPF d'un numéro tarifaire", "cbsa_tariff_lookup"),
    ("édition du tarif des douanes en vigueur", "cbsa_tariff_list_editions"),
    (
        "avis à long terme concernant la qualité de l'eau potable Premières Nations",
        "isc_list_drinking_water_advisories",
    ),
    ("numéro de bande d'une Première Nation", "isc_search_first_nations"),
    ("population inscrite hors réserve Registre des Indiens", "isc_get_registered_population"),
    ("chef et conseil tribal d'une Première Nation", "isc_get_first_nation_profile"),
    (
        "ratio du service de la dette des ménages comparaison internationale",
        "bis_compare_countries",
    ),
    ("jeux de données de la Banque des règlements internationaux", "bis_list_datasets"),
    ("productivité du travail Canada comparée aux pays de l'OCDE", "oecd_compare_countries"),
    ("taux d'activité du Canada comparé aux pays du G7 selon l'OIT", "ilo_compare_countries"),
    ("inflation australienne moyenne tronquée de l'ABS", "abs_get_indicator"),
    ("inflation au Royaume-Uni, chiffre britannique de l'ONS", "ons_get_indicator"),
    # Eurostat, 2026-11-07.
    ("taux de chômage de la zone euro et de l'Union européenne", "eurostat_compare"),
    ("trouver un jeu de données Eurostat", "eurostat_search_datasets"),
    ("taux des fonds fédéraux de la Réserve fédérale américaine", "fed_get_indicator"),
    ("taux directeurs de la Banque centrale européenne", "ecb_get_indicator"),
    # French stop words in shared/search.py (2026-10-03): "de" and "par" no
    # longer decide the ranking.
    ("taux de chômage par province", "statcan_indicators_get_indicators"),
    ("météo prévisions Québec", "eccc_query_items"),
    ("produit intérieur brut par province", "wds_search_cubes"),
    ("permis de construire", "wds_search_cubes"),
    ("salaire minimum", "nl_stats_list_files"),
    # Ontario Energy Board open data, 2026-10-03.
    ("pannes de courant SAIDI des distributeurs ontariens", "oeb_query_dataset"),
    ("tarifs d'électricité prix selon l'heure Ontario", "oeb_rates"),
    ("données ouvertes de la Commission de l'énergie de l'Ontario", "oeb_list_datasets"),
    ("dépenses municipales par habitant des villes de l'Ontario", "on_fir_compare"),
    ("rapport d'information financière annexes des municipalités", "on_fir_list_schedules"),
    # Sources fédérales ajoutées le 2026-10-03.
    ("temps d'attente à la frontière canado-américaine", "cbsa_border_wait_times"),
    # Liste consolidée des sanctions autonomes, 2026-12-23.
    ("entreprise inscrite à la liste des sanctions canadiennes", "gac_sanctions_search"),
    ("nombre de navires sanctionnés par année", "gac_sanctions_summarize"),
    ("produits antiparasitaires homologués contenant du glyphosate", "pmra_search_products"),
    ("limite maximale de résidus de pesticides sur les pommes", "pmra_get_residue_limits"),
    ("production minérale par province valeur des expéditions", "nrcan_minerals_get_production"),
    ("historique de la dette fédérale tableaux de référence financiers", "finance_frt_list_tables"),
    ("revue financière déficit fédéral cumulatif mensuel", "finance_fiscal_monitor_get_tables"),
    # Rapports sur le marché des communications du CRTC (telecom_prices), 2026-10-27.
    ("prix des forfaits de téléphonie mobile", "telecom_get_plan_prices"),
    ("prix des forfaits Internet en milieu rural", "telecom_get_plan_prices"),
    ("revenu moyen par Go de données mobiles", "telecom_get_market_table"),
    ("rapport sur le marché des communications CRTC tableaux", "telecom_list_market_tables"),
    ("abonnés mobiles par trimestre", "telecom_get_quarterly_trends"),
    # Dépenses et effectifs d'un ministère : InfoBase du GC, pas la divulgation proactive.
    ("dépenses du gouvernement fédéral par ministère", "gc_infobase_list_files"),
    ("nombre de fonctionnaires par ministère", "gc_infobase_query"),
    # Lacunes de l'examen des économistes-statisticiens, 2026-11-09.
    ("IPC-tronq inflation fondamentale", "boc_search_series"),
    ("Statistiques bancaires et financières Banque du Canada", "boc_search_groups"),
    ("définition temps partiel involontaire", "statcan_surveys_get_survey_metadata"),
    ("Enquête sur la couverture de l'assurance-emploi", "statcan_surveys_search_surveys"),
    # Le texte des guides eux-mêmes (2026-11-10).
    ("définition temps partiel involontaire", "statcan_reference_get_section_text"),
    ("guide de l'Enquête sur la population active", "statcan_reference_get_publication"),
    ("document de référence de l'IPC logement en propriété", "statcan_reference_get_section_text"),
    ("ajustement hédonique des indices de prix", "statcan_reference_get_section_text"),
    ("texte d'un guide méthodologique de Statistique Canada", "statcan_reference_get_publication"),
]


@pytest.fixture(scope="module", params=PROFILES)
def top_names(request: pytest.FixtureRequest) -> tuple[str, dict[str, list[str]]]:
    """The profile and search_tools's names for every query, asked over one client session.

    One session serves every case instead of one session per case.
    """
    profile = request.param

    async def search_all() -> dict[str, list[str]]:
        found = {}
        async with Client(server_for(profile)) as client:
            for query, _ in [*CASES, *FIRST]:
                result = await client.call_tool("search_tools", {"query": query})
                text = " ".join(getattr(block, "text", "") for block in result.content)
                found[query] = re.findall(r'"name":\s*"([a-z0-9_]+)"', text)
        return found

    with profile_env(profile):
        return profile, asyncio.run(search_all())


@pytest.mark.parametrize(("query", "expected"), CASES)
def test_french_query_finds_tool(
    query: str, expected: str, top_names: tuple[str, dict[str, list[str]]]
):
    profile, found = top_names
    if hides(profile, expected):
        assert expected not in found[query], f"{expected} is switched off: {query!r}"
        return
    names = found[query][:TOP_N]
    assert expected in names, f"{query!r} -> {names}"


# Queries whose right tool must come first, not just within TOP_N: with the PUMF
# tabulation tool first and wds_search_cubes second, the case above still passed.
FIRST = [
    ("estimations de population par province", "wds_search_cubes"),
    ("feux de forêt Colombie-Britannique", "bcgw_get_active_wildfires"),
]


@pytest.mark.parametrize(("query", "expected"), FIRST)
def test_french_query_ranks_tool_first(
    query: str, expected: str, top_names: tuple[str, dict[str, list[str]]]
):
    profile, found = top_names
    if hides(profile, expected):
        assert expected not in found[query], f"{expected} is switched off: {query!r}"
        return
    assert found[query][:1] == [expected], f"{query!r} -> {found[query][:TOP_N]}"
