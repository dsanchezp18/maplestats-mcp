"""Turn each council's rows into one compact record, whatever the year's header says.

Column names were read from every file's header on 2026-11-28 (190 CSV files and
three CIHR workbooks). They are matched on a folded form (case, accents, spaces
and punctuation removed), with the variants listed here: `ProgramNaneEN` (a typo
kept in ten NSERC years and SSHRC 2013-14), `FiscalYear-Exercice-financier`,
`Amount-Montant` for `AwardAmount`, `Clé` for `cle`, `SSHRC_Main_Discipline` for
`MainDisciplineEN`. A value a council does not publish stays empty: nothing is
filled from another council's field.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from maplestats_mcp.modules.research_awards import text

# A value in English and French, or one string where the file has a single column.
Pair = tuple[str, str]
Detail = str | Pair

Row = Sequence[Any]

_NO_DATA = "no data available"


@dataclass(slots=True)
class Award:
    council: str
    fiscal_year: int
    award_id: str
    # The key of the same year's co-applicant and partner rows.
    link_key: str
    recipient: str
    institution: Pair
    province: Pair
    province_code: str | None
    program: Pair
    title: str
    keywords: str
    amount: float | None
    area: Pair
    details: dict[str, Detail] = field(default_factory=dict)
    # Where the full row is: a byte span of the CSV file, or a worksheet row number.
    locator: tuple[int, int] | int | None = None
    # The fiscal year of the file the row was read from. `fiscal_year` is the year the row
    # states, which differs for a few rows (SSHRC's FY2023 and FY2024 files hold rows dated
    # 2022): the companion co-applicant and partner files are those of the source file's year.
    file_year: int = 0


@dataclass(slots=True)
class TeamRow:
    link_key: str
    name: str
    role: Pair
    institution: Pair
    province: Pair
    country: Pair
    organization_type: Pair


class Header:
    """Folded column names of one file; `get` takes the first variant present."""

    def __init__(self, names: Sequence[object]) -> None:
        self.index: dict[str, int] = {}
        for position, name in enumerate(names):
            key = text.header_key(str(name if name is not None else ""))
            if key and key not in self.index:
                self.index[key] = position

    def has(self, *keys: str) -> bool:
        return any(key in self.index for key in keys)

    def raw(self, row: Row, *keys: str) -> object:
        for key in keys:
            position = self.index.get(key)
            if position is not None and position < len(row):
                return row[position]
        return None

    def get(self, row: Row, *keys: str) -> str:
        return text.clean(self.raw(row, *keys))


def _pair(en: str, fr: str) -> Pair:
    """Both languages interned (the same few hundred names repeat on every row)."""
    return sys.intern(en), sys.intern(fr)


def _put(details: dict[str, Detail], key: str, value: Detail) -> None:
    if isinstance(value, tuple):
        if value[0] or value[1]:
            details[key] = _pair(*value)
    elif value:
        details[key] = sys.intern(value)


NSERC_AWARD_KEYS = ("applicationid", "awardamount")
SSHRC_AWARD_KEYS = ("cle", "namenom")


def nserc_award(header: Header, row: Row, file_year: int) -> Award | None:
    get = header.get
    award_id = get(row, "applicationid")
    if not award_id:
        return None
    province = (get(row, "provinceen"), get(row, "provincefr"))
    institution = get(row, "institutionetablissement")
    details: dict[str, Detail] = {}
    _put(details, "department", get(row, "departmentdepartement"))
    _put(details, "organization_id", get(row, "organizationid"))
    _put(details, "country", (get(row, "countryen"), get(row, "countryfr")))
    _put(details, "competition_year", get(row, "competitionyearanneedeconcours"))
    _put(details, "program_id", get(row, "programid"))
    _put(details, "program_group", (get(row, "groupen"), get(row, "groupfr")))
    _put(details, "committee_code", get(row, "committeecode"))
    _put(details, "committee", (get(row, "committeenameen"), get(row, "committeenamefr")))
    _put(
        details,
        "area_of_application_group",
        (get(row, "areaofapplicationgroupen"), get(row, "areaofapplicationgroupfr")),
    )
    _put(
        details,
        "area_of_application",
        (get(row, "areaofapplicationen"), get(row, "areaofapplicationfr")),
    )
    _put(details, "research_subject_code", get(row, "researchsubjectcode"))
    _put(
        details, "research_subject", (get(row, "researchsubjecten"), get(row, "researchsubjectfr"))
    )
    _put(
        details,
        "field_of_research",
        (get(row, "fieldofresearchlistnamesen"), get(row, "fieldofresearchlistnamesfr")),
    )
    _put(
        details,
        "socioeconomic_objective",
        (
            get(row, "socioeconomicobjectivelistnamesen"),
            get(row, "socioeconomicobjectivelistnamesfr"),
        ),
    )
    _put(details, "instalment_number", get(row, "partie"))
    _put(details, "instalments_total", get(row, "nbpartie"))
    return Award(
        council="nserc",
        file_year=file_year,
        fiscal_year=text.year(header.raw(row, "fiscalyearexercicefinancier")) or file_year,
        award_id=award_id,
        link_key=award_id,
        recipient=get(row, "namenom"),
        institution=_pair(institution, institution),
        province=_pair(*province),
        province_code=text.province_code(*province),
        program=_pair(
            get(row, "programnameen", "programnaneen"), get(row, "programnamefr", "programnanefr")
        ),
        title=get(row, "applicationtitle"),
        # The older files' `Keyword` column holds the data source ("NSERC"), not keywords.
        keywords=get(row, "applicationkeywords", "keywords"),
        amount=text.amount(header.raw(row, "awardamount")),
        area=_pair(get(row, "researchsubjectgroupen"), get(row, "researchsubjectgroupfr")),
        details=details,
    )


def sshrc_award(header: Header, row: Row, file_year: int) -> Award | None:
    get = header.get
    cle = get(row, "cle")
    if not cle or cle.casefold().startswith(_NO_DATA):
        return None
    file_number = get(row, "filenumber")
    province_id = get(row, "provinceid")
    province = (get(row, "provinceen"), get(row, "provincefr"))
    details: dict[str, Detail] = {}
    _put(details, "role", get(row, "role", "rolerole"))
    _put(details, "cle", cle)
    _put(details, "file_number", file_number)
    _put(details, "province_id", province_id)
    _put(
        details,
        "competition_year",
        get(row, "competitionyear", "competitionyearanneeduconcours"),
    )
    _put(
        details,
        "discipline",
        (
            get(row, "disciplineen", "sshrcdisciplineen"),
            get(row, "disciplinefr", "crshdisciplinefr"),
        ),
    )
    _put(
        details,
        "area_of_research",
        (
            get(row, "areaofresearchen", "areaofresearch", "sshrcareaofresearch"),
            get(row, "areaofresearchfr", "domainederecherche", "crshdomainederecherche"),
        ),
    )
    _put(
        details,
        "field_of_research",
        (
            get(row, "fieldofresarchen", "fieldofresearchen", "crdcfieldofresearch"),
            get(row, "domainederecherchefr", "ccrddomainederecherche"),
        ),
    )
    return Award(
        council="sshrc",
        file_year=file_year,
        fiscal_year=text.year(header.raw(row, "fiscalyearexercicefinancier")) or file_year,
        award_id=file_number or cle,
        link_key=cle,
        recipient=get(row, "namenom"),
        institution=_pair(get(row, "institution"), get(row, "etablissement")),
        province=_pair(*province),
        province_code=text.province_code(province_id, *province),
        program=_pair(
            get(row, "programnameen", "programnaneen", "program"),
            get(row, "programnamefr", "programnanefr", "programme"),
        ),
        title=get(row, "title", "titletitre"),
        keywords=get(row, "keywords", "keywordsmotscles"),
        amount=text.amount(header.raw(row, "awardamount", "amountmontant")),
        area=_pair(
            get(row, "maindisciplineen", "maindiscipline", "sshrcmaindiscipline"),
            get(row, "maindisciplinefr", "disciplineprincipale", "crshdisciplineprincipale"),
        ),
        details=details,
    )


def team_row(header: Header, row: Row) -> TeamRow | None:
    """One co-applicant or partner row of an NSERC or SSHRC companion file.

    SSHRC's 2015 to 2017 partner files name the organization columns `CoApp...`
    (seen in the live headers), hence the shared variants.
    """
    get = header.get
    key = get(row, "applicationid", "cle")
    if not key or key.casefold().startswith(_NO_DATA):
        return None
    province = get(row, "provinceen", "province")
    country = get(row, "countryen", "countrypays")
    role = get(row, "rolerole", "role")
    return TeamRow(
        link_key=key,
        name=get(row, "coapplicantnamenomcoapplicant"),
        role=_pair(role, role),
        institution=_pair(
            *(2 * [get(row, "coappinstitutionetablissement", "partinstitutionetablissement")])
        ),
        province=_pair(province, get(row, "provincefr") or province),
        country=_pair(country, get(row, "countryfr") or country),
        organization_type=_pair(
            get(row, "orgtype", "typeen", "orgtypeen"), get(row, "orgtypefr", "typefr")
        ),
    )


# CIHR ----------------------------------------------------------------------------
#
# Every workbook (2000-01 to 2026-27 Q2) carries the bilingual column names CIHR
# introduced in September 2024, e.g. `ProgramNameEN_NomProgrammeAN`; one is cut
# short by the writer (`..._DepartementEtablissementRecher`), so a column is found
# by the English half of its name.


class CihrHeader(Header):
    def __init__(self, names: Sequence[object]) -> None:
        super().__init__([str(name or "").split("_")[0] for name in names])


CIHR_AWARD_KEYS = ("fundingreferencenumber", "amountpaidfy")


def _date(value: object) -> str:
    """A date cell as YYYY-MM-DD (a text cell in some workbooks, a date in others)."""
    return text.clean(value)[:10]


def _money(value: object) -> str:
    number = text.amount(value)
    return "" if number is None else f"{number:.2f}"


def cihr_person(family: str, given: str, middle: str) -> str:
    """ "Nemer, Mona" from the three name columns; an organization has "." as given name."""
    rest = " ".join(part for part in (given, middle) if part and part != ".")
    return f"{family}, {rest}" if family and rest else family or rest


def cihr_award(
    header: CihrHeader,
    row: Row,
    file_year: int,
    row_number: int,
    institutions: dict[str, tuple[Pair, str | None]],
) -> Award | None:
    get = header.get
    award_id = get(row, "fundingreferencenumber")
    if not award_id:
        return None
    paid_code = get(row, "institutionpaidcode")
    paid_en, paid_fr = get(row, "institutionpaidnameen"), get(row, "institutionpaidnamefr")
    # The province is the paid institution's, from the workbook's own Institutions sheet.
    province, code = institutions.get(paid_code, (("", ""), None))
    details: dict[str, Detail] = {}
    _put(details, "funding_code", get(row, "fundingcode"))
    _put(details, "institution_paid_code", paid_code)
    _put(
        details,
        "research_institution",
        (get(row, "researchinstitutionnameen"), get(row, "researchinstitutionnamefr")),
    )
    _put(details, "research_institution_code", get(row, "researchinstitutioncode"))
    _put(details, "department", get(row, "researchinstitutiondepartment"))
    _put(details, "competition_code", get(row, "competitioncode"))
    _put(details, "program_code", get(row, "programcode"))
    _put(details, "program_type", (get(row, "programtypeen"), get(row, "programtypefr")))
    _put(details, "committee", (get(row, "committeenameen"), get(row, "committeenamefr")))
    _put(details, "competition_date", _date(header.raw(row, "competitiondate")))
    _put(details, "competition_fiscal_year", get(row, "competitionfy"))
    _put(details, "funding_start_date", _date(header.raw(row, "fundingstartdate")))
    _put(details, "funding_end_date", _date(header.raw(row, "fundingenddate")))
    _put(details, "total_amount_paid_to_date", _money(header.raw(row, "totalamountpaid")))
    _put(details, "total_amount_awarded", _money(header.raw(row, "totalamountawarded")))
    _put(details, "primary_theme", (get(row, "primarythemeen"), get(row, "primarythemefr")))
    _put(
        details,
        "research_categories",
        (get(row, "allresearchcategoriesen"), get(row, "allresearchcategoriesfr")),
    )
    return Award(
        council="cihr",
        file_year=file_year,
        fiscal_year=text.year(header.raw(row, "fiscalyear")) or file_year,
        award_id=award_id,
        link_key=award_id,
        recipient=cihr_person(
            get(row, "familyname"), get(row, "firstname", "givenname"), get(row, "middlename")
        ),
        institution=_pair(paid_en or paid_fr, paid_fr or paid_en),
        province=_pair(*province),
        province_code=code,
        program=_pair(get(row, "programnameen"), get(row, "programnamefr")),
        title=get(row, "applicationtitle"),
        keywords=get(row, "applicationkeywords"),
        amount=text.amount(header.raw(row, "amountpaidfy")),
        area=_pair(get(row, "primaryinstituteen"), get(row, "primaryinstitutefr")),
        details=details,
        locator=row_number,
    )


def cihr_institution(header: CihrHeader, row: Row) -> tuple[str, tuple[Pair, str | None]] | None:
    get = header.get
    code = get(row, "institutioncode")
    if not code:
        return None
    abbrev = get(row, "institutionprovinceabbrev")
    en, fr = get(row, "institutionprovinceen"), get(row, "institutionprovincefr")
    in_canada = get(row, "institutioncountrycode").upper() == "CA"
    return code, (_pair(en, fr or en), text.province_code(abbrev, en, fr) if in_canada else None)


def cihr_team(header: CihrHeader, row: Row) -> TeamRow | None:
    get = header.get
    key = get(row, "fundingreferencenumber")
    if not key:
        return None
    en, fr = get(row, "affiliatedinstitutionnameen"), get(row, "affiliatedinstitutionnamefr")
    return TeamRow(
        link_key=key,
        name=cihr_person(
            get(row, "familyname"), get(row, "firstname", "givenname"), get(row, "middlename")
        ),
        role=_pair(get(row, "roleen"), get(row, "rolefr")),
        institution=_pair(en or fr, fr or en),
        province=("", ""),
        country=("", ""),
        organization_type=("", ""),
    )


def cihr_partner(header: CihrHeader, row: Row) -> TeamRow | None:
    get = header.get
    key = get(row, "fundingreferencenumber")
    if not key:
        return None
    en, fr = get(row, "partnerinstitutionnameen"), get(row, "partnerinstitutionnamefr")
    return TeamRow(
        link_key=key,
        name="",
        role=("", ""),
        institution=_pair(en or fr, fr or en),
        province=("", ""),
        country=("", ""),
        organization_type=("", ""),
    )


# The council's own classification fields a `discipline` filter is matched against,
# besides the row's research_area.
DISCIPLINE_DETAILS: dict[str, tuple[str, ...]] = {
    "nserc": (
        "research_subject",
        "area_of_application",
        "area_of_application_group",
        "field_of_research",
        "committee",
    ),
    "sshrc": ("discipline", "area_of_research", "field_of_research"),
    "cihr": ("primary_theme", "research_categories", "committee"),
}
