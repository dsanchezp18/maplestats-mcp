"""Transport Canada's CADORS (Civil Aviation Daily Occurrence Reporting System) open files.

Five CSV files on opendatatc.tc.canada.ca (open.canada.ca record
a348c1d1-2392-4595-b5e2-c6a244a7e87f, Open Government Licence - Canada),
confirmed live 2026-11-28: occurrences (99 MB, one row per CADORS number),
aircraft (92 MB), aircraft events (31 MB), occurrence events (13 MB) and
occurrence categories (34 MB), replaced daily, joined on the CADORS number.
None is ordered by date and none carries the occurrence narrative. Once per daily
build each file is downloaded whole to disk (resuming a dropped connection by range
request), converted to Parquet and queried from there (store.py, client.py).
The CADORS query site (wwwapps.tc.gc.ca) disallows robots and is not used.
"""

MODULE_NAME = "tc_cadors"
MODULE_DESCRIPTION = (
    "Transport Canada CADORS aviation occurrences (incidents and accidents) since the "
    "1990s: search by date, province, aerodrome, operator, aircraft and event type, one "
    "occurrence with its aircraft and events, and counts by year, month, province, "
    "aerodrome or event type. Reports are preliminary and subject to change; the open "
    "files carry no narrative."
)
MODULE_DESCRIPTION_FR = (
    "Événements d'aviation (incidents et accidents) du SCRQEAC (CADORS) de Transports "
    "Canada depuis les années 1990 : recherche par date, province, aérodrome, exploitant, "
    "aéronef et type d'événement, un événement avec ses aéronefs et ses événements, et "
    "dénombrements par année, mois, province, aérodrome ou type d'événement. Rapports "
    "préliminaires et susceptibles d'être modifiés ; les fichiers ouverts ne contiennent "
    "pas le récit."
)
