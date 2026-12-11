"""Role categories inferred by MapleStats from position-title keywords.

No jurisdiction publishes a category, occupation code or department with these
rows: the only description of a job is its free-text, often abbreviated,
position title ("Dir, School District Fin Rpt", "Mgr or HR & Procurement
Admin"). The rules below sort a title into one of 27 role groups so totals by
kind of job are possible at all. They are MapleStats' inference, never the
publisher's classification, and every result that carries them says so.

Ported unchanged from payroll-explorer's data-raw/category_rules.csv (the same
order, patterns and case rule), which were written against all BC titles of
FYE2009-FYE2026. The patterns are ICU regular expressions in R's stringr; each
one uses only syntax Python's `re` reads the same way (\\b word boundaries over
\\w, a fixed-width look-behind, `.{0,3}`, anchors), and the titles pinned in
tests/check_data.R get the same category here (__tests__/test_categories.py).
Checked 2026-12-11 over the 196,659 titled BC rows: 8.2% match no rule.

Order matters: job level first (executive, manager), then clinical and frontline
professions, then specific professional domains, then generic catch-alls, then
catch-up rules for frequent abbreviated titles. The first rule that matches
wins; a title that matches none, and every row without a title, is
"Uncategorized".
"""

from __future__ import annotations

import re
from typing import Final, Literal, get_args

InferredCategory = Literal[
    "Executive/Director",
    "Manager/Supervisor",
    "Legal & Tribunals",
    "Physician/Medical",
    "Nurse",
    "Clinical & Mental Health",
    "Corrections & Custody",
    "Social/Child Protection Worker",
    "Economics",
    "Data & Analytics",
    "Software Development & IT",
    "Engineer",
    "Scientist/Biologist/Researcher",
    "Forester/Natural Resources",
    "Financial/Accounting",
    "HR/People",
    "Policy/Advisory",
    "Program Delivery",
    "Regulatory & Licensing",
    "Administrative/Clerical",
    "Procurement/Contracts",
    "Communications",
    "Teacher/Instructor/Education",
    "Inspector/Compliance",
    "Trades/Technician/Operator",
    "Analyst",
    "Uncategorized",
]

UNCATEGORIZED: Final = "Uncategorized"

# (category, pattern, ignore case), in the order they are tried.
_RULES: Final[tuple[tuple[str, str, bool], ...]] = (
    (
        "Executive/Director",
        r"\b(Deputy Minister|Assistant Deputy|Executive Director|Chief Exec|Director|Dir\.|Dir\b)",
        True,
    ),
    ("Executive/Director", r"\bED\b", False),
    (
        "Manager/Supervisor",
        r"\b(Manager|Mgr\b|Supervisor|Superintendent|Team Lead|Section Head)",
        True,
    ),
    (
        "Legal & Tribunals",
        (
            r"\b(Counsel|Lawyer|Legal|Arbitrator|Adjudicator|Ombudsperson|Coroner|Judge|Paralegal"
            r"|Tribunal|Negotiator)"
        ),
        True,
    ),
    ("Legal & Tribunals", r"workers.{0,3}advis|employers.{0,3}advis", True),
    (
        "Physician/Medical",
        r"\b(Physician|Psychiatrist|Doctor|Dr\.|Medical (Officer|Health))",
        True,
    ),
    ("Nurse", r"\b(Nurse|RN)\b", True),
    (
        "Clinical & Mental Health",
        r"\b(Paramedic|Clinician|Psychologist|Pharmacist|CYMH|CYSN|Mental Health)",
        True,
    ),
    (
        "Corrections & Custody",
        (
            r"\b(Correctional|Correction|Sheriff|Peace Officer|Conservation Officer|Sergeant|Warden"
            r"|Custody)"
        ),
        True,
    ),
    (
        "Social/Child Protection Worker",
        (
            r"\b(Child Protection|Social Worker|Youth (Worker|Prob)|Probation|Resource Worker"
            r"|Guardianship|Adoption)"
        ),
        True,
    ),
    ("Economics", r"econom", True),
    ("Data & Analytics", r"\bData\b|Business Intelligence|\bBI\b|\bAnalytics\b", True),
    (
        "Software Development & IT",
        (
            r"\b(IT |Systems?|Software|Database|Network|Cyber|Application|Architect"
            r"|(?<!Program )Developer|Full.?Stack)"
        ),
        True,
    ),
    ("Engineer", r"\bEngineer", True),
    (
        "Scientist/Biologist/Researcher",
        r"\b(Scientist|Biologist|Ecologist|Researcher|Geologist|Hydrologist)",
        True,
    ),
    (
        "Forester/Natural Resources",
        (
            r"\b(Forest|Wildfire|Fire (Centre|Officer)|Natural Resource|Ranger|Park|Agrologist"
            r"|Land.{0,3}Resource|Timber|Range Officer|Stewardship|Environmental Protection"
            r"|Env Protection)"
        ),
        True,
    ),
    (
        "Financial/Accounting",
        (
            r"\b(Financial|Finance|Accountant|Accounting|Auditor|Comptroller|Tax|Revenue|Budget"
            r"|Fiscal)"
        ),
        True,
    ),
    (
        "HR/People",
        (
            r"\b(Human Resources|HR\b|People (&|and) Culture|Employee Relations|Recruit"
            r"|Labour Relations|Labor Relations|Industrial Relations)"
        ),
        True,
    ),
    ("Policy/Advisory", r"\b(Policy|Planner|Planning|Advisor|Adviser)", True),
    ("Program Delivery", r"\bProgram (Officer|Coordinator|Assistant|Delivery|Support)\b", True),
    (
        "Regulatory & Licensing",
        r"\b(Licensing|Authorization|Tenures Officer|Appeals Officer|Approving Officer)\b",
        True,
    ),
    ("Administrative/Clerical", r"\b(Admin|Clerk|Assistant|Coordinator|Secretary)", True),
    ("Procurement/Contracts", r"\b(Procurement|Contract Specialist|Purchasing)", True),
    ("Communications", r"\b(Communications?|Public Affairs|Media)", True),
    ("Teacher/Instructor/Education", r"\b(Teacher|Instructor|Education)", True),
    ("Inspector/Compliance", r"\b(Inspector|Compliance|Investigat)", True),
    (
        "Trades/Technician/Operator",
        r"\b(Technician|Technologist|Operator|Trades|Electrician|Mechanic)",
        True,
    ),
    ("Analyst", r"\bAnalyst", True),
    ("Legal & Tribunals", r"Vice.?Chair|^Chair\b|^Member$|Judicial|Registrar", True),
    ("Nurse", r"Nurse", True),
    ("Corrections & Custody", r"\bChaplain|\bCorr\b", True),
    (
        "Social/Child Protection Worker",
        (
            r"Child Case Worker|Out of Care|\bCP Worker|\bCYFS\b|Employment (&|and) Assistance Worker"
            r"|Youth Justice|Social Prog"
        ),
        True,
    ),
    (
        "Scientist/Biologist/Researcher",
        r"Entomolog|Geomorpholog|Hydrogeolog|Silviculturist|\bResearch Officer",
        True,
    ),
    (
        "Forester/Natural Resources",
        (
            r"Land (and|&) Resource|Silvicultur|Reforestation|Seedling|\bFire (Crew|Weather|Management)"
            r"|Air Attack|Unit Crew|\bFuels\b|Wildlife|Invasive Plant|Vegetation|Recreation Officer"
            r"|\bProt Off|Conservation Specialist|Env(iron)?\.? Emerg|Environmental Mgmt"
            r"|Contaminated Sites"
        ),
        True,
    ),
    (
        "Regulatory & Licensing",
        r"\b(Lic(ensed)?\.? Auth|Authorizations? Spec|Project Assessment Officer)",
        True,
    ),
    (
        "Inspector/Compliance",
        r"\bInsp\b|\bInspe|Enforcement|\bC&E\b|Complaints|Examiner|Intelligence Officer",
        True,
    ),
    (
        "Software Development & IT",
        r"Scrum|Product Owner|User Experience|Service Design|Chief Information Officer",
        True,
    ),
    ("Data & Analytics", r"Geomatics|Land Information", True),
    (
        "HR/People",
        r"Classification Spec|Indust(rial|\.)? ?Rel|Learning|Training|Occupational Safety",
        True,
    ),
    ("Administrative/Clerical", r"\bFOI\b|Records Officer", True),
    ("Program Delivery", r"Ministry Representative|Government Agent|Program Developer", True),
)

RULES: Final[tuple[tuple[str, re.Pattern[str]], ...]] = tuple(
    (category, re.compile(pattern, re.IGNORECASE if ignore_case else 0))
    for category, pattern, ignore_case in _RULES
)

CATEGORIES: Final[tuple[str, ...]] = get_args(InferredCategory)

LABELS_FR: Final[dict[str, str]] = {
    "Executive/Director": "Cadres et directeurs",
    "Manager/Supervisor": "Gestionnaires et superviseurs",
    "Legal & Tribunals": "Juridique et tribunaux",
    "Physician/Medical": "Médecins et personnel médical",
    "Nurse": "Infirmières et infirmiers",
    "Clinical & Mental Health": "Clinique et santé mentale",
    "Corrections & Custody": "Services correctionnels et garde",
    "Social/Child Protection Worker": "Travail social et protection de l'enfance",
    "Economics": "Économie",
    "Data & Analytics": "Données et analytique",
    "Software Development & IT": "Développement logiciel et TI",
    "Engineer": "Ingénierie",
    "Scientist/Biologist/Researcher": "Scientifiques, biologistes et chercheurs",
    "Forester/Natural Resources": "Foresterie et ressources naturelles",
    "Financial/Accounting": "Finances et comptabilité",
    "HR/People": "Ressources humaines",
    "Policy/Advisory": "Politiques et conseil",
    "Program Delivery": "Prestation de programmes",
    "Regulatory & Licensing": "Réglementation et permis",
    "Administrative/Clerical": "Administration et soutien de bureau",
    "Procurement/Contracts": "Approvisionnement et contrats",
    "Communications": "Communications",
    "Teacher/Instructor/Education": "Enseignement et formation",
    "Inspector/Compliance": "Inspection et conformité",
    "Trades/Technician/Operator": "Métiers, techniciens et opérateurs",
    "Analyst": "Analystes",
    "Uncategorized": "Non classé",
}


def classify(title: str) -> str:
    """The inferred category of one position title (first matching rule wins)."""
    if not title:
        return UNCATEGORIZED
    for category, pattern in RULES:
        if pattern.search(title):
            return category
    return UNCATEGORIZED


def label(category: str, lang: str) -> str:
    """The category's name in the call's language."""
    return LABELS_FR.get(category, category) if lang == "fr" else category
