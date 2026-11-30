"""Immigration and Refugee Board of Canada (IRB): Refugee Protection Division figures.

Two publications (see constants.py): the yearly "Claims by Country of Alleged
Persecution" tables on irb-cisr.gc.ca, parsed from HTML, which are the default source
and fall under the IRB's non-commercial terms, and the cumulative open-data files of
decisions on open.canada.ca, listed through CKAN and read as CSV under the Open
Government Licence - Canada.
"""

MODULE_NAME = "irb"
MODULE_DESCRIPTION = (
    "Immigration and Refugee Board of Canada (IRB), Refugee Protection Division. irb_: "
    "refugee claims by country of alleged persecution and calendar year from 2013 "
    "(referred, accepted, rejected, abandoned, withdrawn and other, total finalized, "
    "pending) and the current year to date, read from the IRB's web tables, the default "
    "source and the only one with those outcomes, under the IRB's non-commercial terms "
    "(commercial redistribution needs the Government of Canada's permission); and the "
    "open-data decision files (positive, negative, other) by snapshot quarter, under the "
    "Open Government Licence - Canada. A '--' is a number the IRB withheld: every value "
    "under 20, and sometimes a value of 20 or more beside it; never 0. Claims referred before "
    "15 December 2012 are not published. For asylum claimants by month and office, see "
    "the ircc_monthly_ tools."
)
MODULE_DESCRIPTION_FR = (
    "Commission de l'immigration et du statut de réfugié du Canada (CISR), Section de la "
    "protection des réfugiés. irb_ : demandes d'asile par pays présenté comme pays de "
    "persécution et par année civile depuis 2013 (déférées, accueillies, rejetées, "
    "désistements, retraits ou autres, total réglé, en instance) et l'année en cours à ce "
    "jour, lues dans les tableaux Web de la CISR, source par défaut et seule à donner ces "
    "résultats, selon les conditions non commerciales de la CISR (la redistribution "
    "commerciale exige l'autorisation du gouvernement du Canada) ; et les fichiers ouverts "
    "de décisions (positive, négative, autre) par trimestre de publication, sous la Licence "
    "du gouvernement ouvert - Canada. Un « -- » est un nombre que la CISR a retenu : toute "
    "valeur inférieure à 20, et parfois une valeur de 20 ou plus à côté ; jamais 0. Les demandes "
    "déférées avant le 15 décembre 2012 ne sont pas publiées. Pour les demandeurs d'asile "
    "par mois et par bureau, voir les outils ircc_monthly_."
)
