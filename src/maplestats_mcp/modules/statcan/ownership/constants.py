"""Constants and code lists for StatCan's Inter-corporate Ownership file (61-517-X).

Read live 2027-01-01 (the whole 2026001 file: 33,975,812 bytes, 57,734 rows):
- CSV in Windows-1252, every cell padded with spaces, header names carrying a description
  ("CCID (CorporateID)"). StatCan served it to scripts while it blocked the pages around it.
- 49,668 corporations in 6,006 structures (RQSTID). A corporation with several owners has a
  row for each. LEVEL 1 is the top of a structure; each row's owner is the nearest row above
  it with the level one lower, which is how the percentages read (COP is the percentage held
  "by the direct parent"). StatCan does not state the order, so the smoke test
  checks it. Two rows skip a level: no direct owner is given, and the result says so.
- Rows with RECTYPE I and LEVEL 0 (5,194) are investors in the structure's top, wherever in
  the structure they stand: their percentages add up to 100 or less in every structure.
- COP is 0 on every level 1 row, where nobody in the structure owns the corporation.
- PID is the top of the structure, also on a row marked D ("not controlled by this
  enterprise"), so the controlling parent can only be read from rows without D.
- NAICS 99 (21,265 rows) and the FOE and FIE comments are not in StatCan's own code list.

Codes from https://www150.statcan.gc.ca/n1/pub/61-517-x/about-apropos-eng.htm and -fra.htm.
"""

from datetime import date

SOURCE = "statcan-ownership"
EDITION = "2025"
RELEASED = "2026-06-16"
# The next yearly edition is due about then; from that day the result says one may exist.
NEXT_EDITION_EXPECTED = date(2027, 7, 1)
FILE_URL = "https://www150.statcan.gc.ca/n1/pub/61-517-x/2026001/ICOCD_ICOE.CSV"
PAGE_URL = "https://www150.statcan.gc.ca/n1/pub/61-517-x/61-517-x2026001-eng.htm"
PAGE_URL_FR = "https://www150.statcan.gc.ca/n1/pub/61-517-x/61-517-x2026001-fra.htm"
ALLOWED_HOST = "www150.statcan.gc.ca"
MAX_FILE_BYTES = 64 * 1024 * 1024
RATE_LIMIT_PER_SECOND = 1.0
RATE_LIMIT_CAPACITY = 2.0
CACHE_TTL_SECONDS = 24 * 60 * 60

SEARCH_LIMIT_DEFAULT = 25
SEARCH_LIMIT_MAX = 100
HOLDINGS_LIMIT_DEFAULT = 50
HOLDINGS_LIMIT_MAX = 300

COLUMNS = (
    "CCID",
    "PID",
    "NAICS",
    "CCTL",
    "CRES",
    "PRES",
    "TYPE",
    "NAME",
    "COP",
    "RECTYPE",
    "COMMENT",
    "LEVEL",
    "RQSTID",
)

ENTITY_TYPES: dict[str, tuple[str, str]] = {
    "CB": (
        "Canadian branch of a foreign corporation",
        "Succursale canadienne d'une entreprise étrangère",
    ),
    "CP": ("Caisse populaire or credit union", "Caisse populaire ou coopérative de crédit"),
    "FC": ("Foreign corporation", "Entreprise étrangère"),
    "GU": (
        "Corporation owned or controlled by government units",
        "Entité détenue ou contrôlée par un organisme gouvernemental",
    ),
    "CC": ("Corporation", "Société"),
    "DC": ("Division of a corporation", "Division d'une entreprise"),
    "EI": ("Estate of an individual", "Succession d'une personne physique"),
    "PF": ("Pension or retirement fund", "Caisse ou régime de retraite"),
    "GI": ("Group of related individuals", "Groupe de personnes physiques liées"),
    "GB": ("Government business entity", "Entité commerciale gouvernementale"),
    "OG": ("Other government-controlled entity", "Autre entité contrôlée par l'État"),
    "GV": ("Government", "Gouvernement"),
    "OE": ("Other non-corporate entity", "Autre entité non constituée en société"),
    "PN": ("Partnership (not incorporated)", "Société de personnes non constituée"),
    "TI": ("Trust of an individual", "Fiducie d'une personne physique"),
    "RT": ("Royalty trust", "Fiducie de redevances"),
    "FG": ("Foreign government", "Gouvernement étranger"),
    "FP": ("Foreign partnership", "Société de personnes étrangère"),
    "NP": ("Non-profit organization", "Organisation à but non lucratif"),
}
NOT_CONTROLLED = frozenset({"D", "AD", "D-SIE"})
REPEATED = frozenset({"R", "AR", "R-SOE"})
# One meaning per part: "D-SIE" is D and SIE.
COMMENTS: dict[str, tuple[str, str]] = {
    "A": (
        "control assigned for reasons other than voting rights",
        "contrôle attribué selon des critères autres que les droits de vote",
    ),
    "D": ("not controlled by this enterprise", "non contrôlée par cette entreprise"),
    "R": (
        "already listed in this enterprise; its holdings are shown only once",
        "déjà listée dans cette entreprise ; ses avoirs ne sont montrés qu'une fois",
    ),
    "AD": (
        "control assigned to a different enterprise",
        "contrôle attribué à une autre entreprise",
    ),
    "AR": (
        "control assigned to this enterprise; repeated listing",
        "contrôle attribué à cette entreprise ; inscription répétée",
    ),
    "SOE": ("foreign state-owned enterprise", "société d'État étrangère"),
    "SIE": ("foreign state-influenced enterprise", "société sous influence d'un État étranger"),
    "FOE": ("foreign owned", "sous propriété étrangère"),
    "FIE": ("under foreign influence", "sous influence étrangère"),
}
INDUSTRIES: dict[str, tuple[str, str]] = {
    "11C": (
        "Agriculture, fishing, hunting, trapping and support activities",
        "Agriculture, pêche, chasse, piégeage et activités de soutien",
    ),
    "11D": (
        "Forestry, logging and support activities",
        "Foresterie, exploitation forestière et activités de soutien",
    ),
    "212": (
        "Mining and quarrying (except oil and gas)",
        "Extraction minière et exploitation en carrière (sauf l'extraction de pétrole et de gaz)",
    ),
    "21C": (
        "Oil and gas extraction and support activities",
        "Extraction de pétrole et de gaz et activités de soutien",
    ),
    "22": ("Utilities", "Services publics"),
    "23": ("Construction", "Construction"),
    "312A": (
        "Alcoholic beverage and tobacco manufacturing",
        "Fabrication de boissons alcoolisées et du tabac",
    ),
    "31A": ("Food and soft drink manufacturing", "Fabrication d'aliments et de boissons gazeuses"),
    "31C": (
        "Clothing, textile and leather manufacturing",
        "Fabrication de vêtements, de textiles et de produits en cuir",
    ),
    "321": ("Wood product manufacturing", "Fabrication de produits en bois"),
    "322": ("Paper manufacturing", "Fabrication du papier"),
    "323": (
        "Printing and related support activities",
        "Impression et activités connexes de soutien",
    ),
    "324": (
        "Petroleum and coal products manufacturing",
        "Fabrication de produits du pétrole et du charbon",
    ),
    "3251": ("Basic chemical manufacturing", "Fabrication de produits chimiques de base"),
    "3252": (
        "Resin, synthetic rubber, and artificial and synthetic fibres and filaments manufacturing",
        "Fabrication de résines, de caoutchouc synthétique et de fibres et de filaments artificiels et synthétiques",
    ),
    "3254": (
        "Pharmaceutical and medicine manufacturing",
        "Fabrication de produits pharmaceutiques et de médicaments",
    ),
    "325C": (
        "Soap, agriculture, paint and other chemical products manufacturing",
        "Fabrication de savons, de peintures, de produits chimiques agricoles et d'autres produits chimiques",
    ),
    "326": (
        "Plastics and rubber products manufacturing",
        "Fabrication de produits en plastique et en caoutchouc",
    ),
    "327": (
        "Non-metallic mineral product manufacturing",
        "Fabrication de produits minéraux non métalliques",
    ),
    "331": ("Primary metal manufacturing", "Première transformation des métaux"),
    "334": (
        "Computer and electronic product manufacturing",
        "Fabrication de produits informatiques et électroniques",
    ),
    "335": (
        "Electrical equipment, appliance and component manufacturing",
        "Fabrication de matériel, d'appareils et de composants électriques",
    ),
    "3363": (
        "Motor vehicle parts manufacturing",
        "Fabrication de pièces pour véhicules automobiles",
    ),
    "336A": (
        "Motor vehicle and trailer manufacturing",
        "Fabrication de véhicules automobiles et de remorques",
    ),
    "336D": (
        "Air, rail and ship products and other transportation equipment manufacturing",
        "Fabrication de produits aérospatiaux, de matériel ferroviaire, de navires et d'autres types de matériel de transport",
    ),
    "337": (
        "Furniture and related products manufacturing",
        "Fabrication de meubles et de produits connexes",
    ),
    "339": ("Miscellaneous manufacturing", "Activités diverses de fabrication"),
    "33A": (
        "Fabricated metal product and machinery manufacturing",
        "Fabrication de produits métalliques et de machines",
    ),
    "412": (
        "Petroleum and petroleum products merchant wholesalers",
        "Grossistes-marchands de pétrole et de produits pétroliers",
    ),
    "415": (
        "Motor vehicle and motor vehicle parts and accessories merchant wholesalers",
        "Grossistes-marchands de véhicules automobiles et de pièces et d'accessoires de véhicules automobiles",
    ),
    "416": (
        "Building material and supplies merchant wholesalers",
        "Grossistes-marchands de matériaux et fournitures de construction",
    ),
    "417A": (
        "Farm, construction, forestry, mining and other industrial machinery and equipment and supplies merchant wholesalers",
        "Grossistes-marchands de machines, de matériel et de fournitures pour l'agriculture, la construction, la foresterie, l'extraction minière et d'autres industries",
    ),
    "417B": (
        "Computer, communications and other machinery and equipment merchant wholesalers",
        "Grossistes-marchands d'ordinateurs, de matériel de communication et d'autres machines et matériel",
    ),
    "41A": (
        "Food, beverage, tobacco and farm product merchant wholesalers",
        "Grossistes-marchands de produits alimentaires, de boissons, de tabac et de produits agricoles",
    ),
    "41B": ("Miscellaneous merchant wholesalers", "Grossistes-marchands de produits divers"),
    "441": (
        "Motor vehicle and parts dealers",
        "Concessionnaires de véhicules et de pièces automobiles",
    ),
    "444": (
        "Building material and garden equipment and supplies dealers",
        "Marchands de matériaux de construction et de matériel et fournitures de jardinage",
    ),
    "445": ("Food and beverage stores", "Magasins d'alimentation"),
    "447": ("Gasoline stations", "Stations-service"),
    "44A": (
        "Furniture, home furnishings, electronics and appliance stores",
        "Magasins de meubles, d'accessoires de maison et d'appareils électroniques et ménagers",
    ),
    "4B": (
        "Clothing, department and other general merchandise stores",
        "Magasins de vêtements, grands magasins et magasins d'autres fournitures de tout genre",
    ),
    "4C": ("Miscellaneous retailers", "Magasins de détail divers"),
    "481": ("Air transportation", "Transport aérien"),
    "4E": (
        "Rail, truck, water and other transportation",
        "Transport ferroviaire, par camion, par eau et autres services de transport",
    ),
    "4G": (
        "Pipelines, warehousing and transportation support activities",
        "Transport par pipeline, entreposage et activités de soutien au transport",
    ),
    "511": ("Publishing industries (except Internet)", "Édition (sauf par Internet)"),
    "517": ("Telecommunications", "Télécommunications"),
    "51A": (
        "Broadcasting, motion pictures, sound recording and information services",
        "Radiotélévision, industries du film et de l'enregistrement sonore et services d'information",
    ),
    "52213": ("Local credit unions", "Coopératives de crédit et caisses populaires locales"),
    "5221A": (
        "Banking and other depository credit intermediation",
        "Activités bancaires et autres activités d'intermédiation financière par le biais de dépôts",
    ),
    "5222": (
        "Non-depository credit intermediation",
        "Intermédiation financière non faite par le biais de dépôts",
    ),
    "522321": ("Central credit unions", "Caisses centrales d'épargne et de crédit"),
    "5223B": (
        "Financial transactions processing, loan brokers and other activities related to credit intermediation",
        "Traitement des transactions financières, courtiers en prêts et autres activités liées à l'intermédiation financière",
    ),
    "5231": (
        "Securities and commodity contracts intermediation and brokerage",
        "Intermédiation et courtage de valeurs mobilières et de contrats de marchandises",
    ),
    "52391": ("Miscellaneous intermediation", "Activités diverses d'intermédiation"),
    "523A": (
        "Portfolio management and other financial investment activity",
        "Gestion de portefeuille et autres activités d'investissement financier",
    ),
    "5241A": (
        "Life, health and medical insurance carriers",
        "Sociétés d'assurance : vie, maladie et soins médicaux",
    ),
    "5241B": (
        "Property and casualty insurance carriers",
        "Sociétés d'assurance : biens, incendie, accidents et risques divers",
    ),
    "5242": (
        "Agencies, brokerages and other insurance related activities",
        "Agences et courtiers d'assurance et autres activités liées à l'assurance",
    ),
    "526": ("Funds and other financial vehicles", "Fonds et autres instruments financiers"),
    "531": ("Real estate", "Services immobiliers"),
    "53A": (
        "Automotive, machinery and equipment and other rental and leasing",
        "Location et location à bail de matériel automobile, de machines et de matériel et autres",
    ),
    "54": (
        "Professional, scientific and technical services",
        "Services professionnels, scientifiques et techniques",
    ),
    "55": ("Management of companies and enterprises", "Gestion de sociétés et d'entreprises"),
    "56": (
        "Administrative and support, waste management and remediation services",
        "Services administratifs, services de soutien, services de gestion des déchets et services d'assainissement",
    ),
    "61-62": (
        "Educational, health care and social assistance services",
        "Services d'enseignement, soins de santé et assistance sociale",
    ),
    "71": ("Arts, entertainment and recreation", "Arts, spectacles et loisirs"),
    "721": ("Accommodation services", "Services d'hébergement"),
    "722": ("Food services and drinking places", "Services de restauration et débits de boissons"),
    "81": (
        "Other services (except public administration)",
        "Autres services (sauf les administrations publiques)",
    ),
    "91": ("Public administration", "Administrations publiques"),
}
