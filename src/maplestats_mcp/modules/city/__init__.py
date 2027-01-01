"""city_: one profile of a Canadian city, beside other cities.

Not a data source: population, income, rent, unemployment and crime are read from eight or
more Statistics Canada tables through the WDS client. A city is two areas, the municipality
and the metropolitan area around it, and every figure names the one it covers.
"""

MODULE_NAME = "city"
MODULE_DESCRIPTION = (
    "A city's profile, compared with other cities: population, median household and family "
    "income, two-bedroom rent, unemployment rate and crime severity index, each labelled as "
    "the municipality, the metropolitan area or the police service. Read from Statistics "
    "Canada tables (rents are CMHC's)."
)
MODULE_DESCRIPTION_FR = (
    "Profil d'une ville, comparée à d'autres : population, revenu médian des ménages et des "
    "familles, loyer d'un logement de deux chambres, taux de chômage et indice de gravité de "
    "la criminalité, chacun rattaché à la municipalité, à la région métropolitaine ou au "
    "service de police. Tiré de tableaux de Statistique Canada (les loyers viennent de la SCHL)."
)
