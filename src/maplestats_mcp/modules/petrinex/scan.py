"""Row scanners for Petrinex's files: filter, total and keep a few rows, in one pass.

Every function here is synchronous and runs in the parsing pool (shared/executor.run_parse):
a monthly volumetric file is about 530,000 rows for Alberta, 120 MB inflated, and is read as a
stream, never held as text. Columns are found by name in the header, so a column added or
moved by Petrinex does not shift a value (the volumetric header was the same in every month
and both jurisdictions checked on 2026-11-29).

What the rows mean (checked on the live files, AB and SK, 2026-09 and 2026-10):

- A volume row has an ActivityID. Its ProductID, FromToID and Volume say what moved where; a
  SHUTIN row has no product or volume.
- A row with no ActivityID is not a volume. Most are a battery's proration factor for one
  product (ProrationProduct and ProrationFactor set); the rest only identify a facility whose
  volumes are withheld (a security-blanket or experimental facility), sometimes with a
  Volume of 0.0 and FromToID '***' (SK terminals and custom treaters).
- Volume '***' is masked, not zero; blank is not reported. Neither is summed.
- CCICode is a single space on most rows; it is stripped.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from maplestats_mcp.modules.petrinex import constants
from maplestats_mcp.modules.petrinex.files import open_csv
from maplestats_mcp.shared.errors import UpstreamError
from maplestats_mcp.shared.executor import check_deadline
from maplestats_mcp.shared.fr_typography import call_error
from maplestats_mcp.shared.i18n import fr_number

GROUPS = ("product", "operator", "facility", "facility_type", "activity")

GroupOf = Callable[[list[str], str, str], tuple[str, str | None]]


def indexes(header: list[str], required: tuple[str, ...], context: str) -> dict[str, int]:
    """Column name to position for every column of `header` (names stripped)."""
    found = {name.strip(): position for position, name in enumerate(header)}
    missing = [name for name in required if name not in found]
    if missing:
        raise call_error(
            UpstreamError,
            f"{context}: the file has no column {missing[:4]}; Petrinex may have changed the "
            "layout.",
            f"{context} : le fichier n'a pas la colonne {missing[:4]} ; Petrinex a peut-être "
            "modifié la structure.",
        )
    return found


def refuse_malformed(count: int, context: str) -> None:
    """Raise when rows had fewer columns than the header: the file is damaged or changed.

    Skipping them would return figures from part of the file, which this module never does.
    """
    if count:
        raise call_error(
            UpstreamError,
            f"{context}: {count:,} rows have fewer columns than the header, so the file is "
            "damaged or its layout changed; nothing is returned rather than figures from "
            "part of the file.",
            f"{context} : {fr_number(count)} lignes ont moins de colonnes que l'en-tête ; le "
            "fichier est donc endommagé ou sa structure a changé ; rien n'est renvoyé plutôt "
            "que des chiffres tirés d'une partie du fichier.",
        )


def clean(value: str) -> str | None:
    """The cell without surrounding spaces, or None when nothing is left."""
    stripped = value.strip()
    return stripped or None


def _number(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None


# --- volumetric files ----------------------------------------------------------------------


@dataclass(frozen=True)
class VolumeQuery:
    """Filters for a monthly volumetric file. Codes are upper case, text lower case."""

    facility_id: str | None = None  # the end of ReportingFacilityID: ABBT0051211 or 0051211
    facility_name: str | None = None  # contained in ReportingFacilityName
    facility_type: str | None = None  # ReportingFacilityType: BT, GP, IF...
    operator: str | None = None  # an OperatorBAID, or contained in OperatorName
    product: str | None = None  # ProductID (ProrationProduct on a proration row)
    activity: str | None = None  # ActivityID; None is every activity
    well: str | None = None  # the start of FromToIDIdentifier (a UWI without punctuation)
    location: str | None = None  # contained in ReportingFacilityLocation, upper case
    include_proration: bool = False
    row_limit: int = 0  # how many matched rows to keep, from the start of the file
    group_by: str | None = None  # one of GROUPS
    # Leave opening and closing inventories out of the groups: a stock is never added across
    # the months of one call (the caller sets this when it reads more than one month).
    skip_stocks: bool = False


@dataclass
class Totals:
    rows: int = 0
    volume: float = 0.0
    energy: float = 0.0
    has_energy: bool = False
    masked: int = 0


@dataclass
class VolumeScan:
    rows_in_file: int = 0
    rows_matched: int = 0
    kept: list[list[str]] = field(default_factory=list)
    # Totals by (activity, product): one activity's volumes of one product.
    totals: dict[tuple[str, str], Totals] = field(default_factory=dict)
    groups: dict[tuple[str, str], Totals] = field(default_factory=dict)
    group_names: dict[str, str | None] = field(default_factory=dict)
    # Rows without an activity: proration factors and facility-identification rows.
    proration_rows: int = 0
    identification_rows: int = 0
    # Matched volume rows whose volume was blank, or neither a number nor the mask.
    blank_volume_rows: int = 0
    unparsed_volume_rows: int = 0
    # Matched volume rows with no product (a shut-in well): counted, never totalled.
    rows_without_product: int = 0
    # Matched inventory rows left out of the groups (VolumeQuery.skip_stocks).
    stock_rows_skipped: int = 0
    # The distinct ReportingFacilityIDs matched, collected only when a facility_id filter is set.
    facility_ids: set[str] = field(default_factory=set)
    products_seen: dict[str, int] = field(default_factory=dict)
    activities_seen: dict[str, int] = field(default_factory=dict)
    first_submission: str | None = None
    last_submission: str | None = None
    updated_later: int = 0
    malformed: int = 0
    columns: dict[str, int] = field(default_factory=dict)


def _group_function(group_by: str | None, ix: dict[str, int]) -> GroupOf | None:
    """How a row is put in a group: (key, name) from the row, its product and its activity."""
    i_opid, i_opname = ix["OperatorBAID"], ix["OperatorName"]
    i_fid, i_fname, i_ftype = (
        ix["ReportingFacilityID"],
        ix["ReportingFacilityName"],
        ix["ReportingFacilityType"],
    )

    def by_product(row: list[str], product: str, activity: str) -> tuple[str, str | None]:
        return product, constants.PRODUCTS.get(product, (None, None))[1]

    def by_operator(row: list[str], product: str, activity: str) -> tuple[str, str | None]:
        return row[i_opid], clean(row[i_opname])

    def by_facility(row: list[str], product: str, activity: str) -> tuple[str, str | None]:
        return row[i_fid], clean(row[i_fname])

    def by_type(row: list[str], product: str, activity: str) -> tuple[str, str | None]:
        return row[i_ftype], constants.FACILITY_TYPES.get(row[i_ftype])

    def by_activity(row: list[str], product: str, activity: str) -> tuple[str, str | None]:
        return activity, constants.ACTIVITIES.get(activity)

    return {
        "product": by_product,
        "operator": by_operator,
        "facility": by_facility,
        "facility_type": by_type,
        "activity": by_activity,
    }.get(group_by or "")


def scan_volumes(body: bytes, context: str, reporting_month: str, query: VolumeQuery) -> VolumeScan:
    """Filter one month's file and total the volumes of the rows that pass.

    `reporting_month` is the month after the production month (YYYY-MM): a row whose
    SubmissionDate is later than it was reported again or amended after the first reporting
    month.
    """
    result = VolumeScan()
    q = query
    with open_csv(body, context) as rows:
        ix = indexes(next(rows, []), constants.VOLUME_COLUMNS, context)
        result.columns = ix
        width = max(ix[name] for name in constants.VOLUME_COLUMNS) + 1
        i_fid, i_fname, i_ftype = (
            ix["ReportingFacilityID"],
            ix["ReportingFacilityName"],
            ix["ReportingFacilityType"],
        )
        i_floc, i_opid, i_opname = (
            ix["ReportingFacilityLocation"],
            ix["OperatorBAID"],
            ix["OperatorName"],
        )
        i_act, i_prod, i_sub = ix["ActivityID"], ix["ProductID"], ix["SubmissionDate"]
        i_vol, i_energy = ix["Volume"], ix["Energy"]
        i_well, i_prorated = ix["FromToIDIdentifier"], ix["ProrationProduct"]
        group_of = _group_function(q.group_by, ix)
        operator_id = q.operator.upper() if q.operator else ""
        operator_text = q.operator.lower() if q.operator else ""

        counted = 0
        for row in rows:
            if not row:
                continue  # the blank line that ends every file
            counted += 1
            if counted % constants.DEADLINE_CHECK_ROWS == 0:
                check_deadline()
            if len(row) < width:
                result.malformed += 1
                continue
            result.rows_in_file += 1
            submitted = row[i_sub]
            if submitted:
                if result.last_submission is None or submitted > result.last_submission:
                    result.last_submission = submitted
                if result.first_submission is None or submitted < result.first_submission:
                    result.first_submission = submitted
                if submitted[:7] > reporting_month:
                    result.updated_later += 1
            activity = row[i_act]
            product = row[i_prod]
            result.activities_seen[activity] = result.activities_seen.get(activity, 0) + 1
            if activity:
                result.products_seen[product] = result.products_seen.get(product, 0) + 1
            else:
                # Not a volume: a proration factor, or a facility named without volumes.
                product = row[i_prorated]
                if not product:
                    result.identification_rows += 1
                    continue
                result.proration_rows += 1
                if not q.include_proration or q.activity is not None:
                    continue

            if q.facility_type and row[i_ftype] != q.facility_type:
                continue
            if q.facility_id and not row[i_fid].upper().endswith(q.facility_id):
                continue
            if operator_id and not (
                row[i_opid].upper() == operator_id or operator_text in row[i_opname].lower()
            ):
                continue
            if q.facility_name and q.facility_name not in row[i_fname].lower():
                continue
            if q.location and q.location not in row[i_floc].upper():
                continue
            if q.activity and activity != q.activity:
                continue
            if q.product and product != q.product:
                continue
            if q.well and not row[i_well].upper().startswith(q.well):
                continue

            result.rows_matched += 1
            if q.facility_id:
                result.facility_ids.add(row[i_fid])
            if len(result.kept) < q.row_limit:
                result.kept.append(row)
            if not activity:
                continue  # a proration row has no volume to total

            volume = row[i_vol]
            masked = volume == constants.MASK
            number: float | None = None
            if not masked:
                if not volume.strip():
                    result.blank_volume_rows += 1
                else:
                    number = _number(volume)
                    if number is None:
                        result.unparsed_volume_rows += 1
            energy = _number(row[i_energy]) if row[i_energy].strip() else None
            if not product:
                result.rows_without_product += 1
                continue

            targets = [result.totals.setdefault((activity, product), Totals())]
            if group_of is not None:
                if q.skip_stocks and activity in constants.STOCK_ACTIVITIES:
                    result.stock_rows_skipped += 1
                else:
                    key, name = group_of(row, product, activity)
                    result.group_names.setdefault(key, name)
                    targets.append(result.groups.setdefault((key, product), Totals()))
            for total in targets:
                total.rows += 1
                if masked:
                    total.masked += 1
                if number is not None:
                    total.volume += number
                if energy is not None:
                    total.energy += energy
                    total.has_energy = True
    refuse_malformed(result.malformed, context)
    return result


# --- infrastructure files ------------------------------------------------------------------


@dataclass
class RowScan:
    """The first rows of an infrastructure file that passed the filters, with their count."""

    rows_in_file: int = 0
    rows_matched: int = 0
    kept: list[dict[str, str]] = field(default_factory=list)
    distinct: set[str] = field(default_factory=set)
    # The distinct values of `ids_column` among the matched rows (the facility IDs matched).
    ids: set[str] = field(default_factory=set)
    seen: dict[str, dict[str, int]] = field(default_factory=dict)
    malformed: int = 0


@dataclass(frozen=True)
class FacilityQuery:
    name: str | None = None  # contained in FacilityName, lower case
    facility_id: str | None = None  # the end of FacilityID, upper case
    facility_type: str | None = None
    operator: str | None = None
    status: str | None = None  # FacilityOperationalStatus, upper case
    location: str | None = None  # contained in FacilityLocation, upper case
    row_limit: int = 0


@dataclass(frozen=True)
class WellQuery:
    well: str | None = None  # the start of WellIdentifier, upper case, no punctuation
    name: str | None = None  # contained in WellName, lower case
    facility_id: str | None = None  # the end of LinkedFacilityID, upper case
    operator: str | None = None
    fluid: str | None = None  # WellStatusFluid, upper case
    mode: str | None = None  # WellStatusMode, upper case
    row_limit: int = 0


def _scan_table(
    body: bytes,
    context: str,
    required: tuple[str, ...],
    keep: Callable[[list[str], dict[str, int]], bool],
    row_limit: int,
    distinct_column: str | None = None,
    seen_columns: tuple[str, ...] = (),
    ids_column: str | None = None,
) -> RowScan:
    """Rows of a table that `keep` accepts: the first `row_limit` as dicts, and the counts.

    `seen_columns` counts the values of those columns over the whole file, so a request
    that matches nothing can say which values exist.
    """
    result = RowScan()
    with open_csv(body, context) as rows:
        header = [name.strip() for name in next(rows, [])]
        ix = indexes(header, required, context)
        width = max(ix.values()) + 1
        seen_ix = {name: ix[name] for name in seen_columns if name in ix}
        for name in seen_ix:
            result.seen[name] = {}
        counted = 0
        for row in rows:
            if not row:
                continue
            counted += 1
            if counted % constants.DEADLINE_CHECK_ROWS == 0:
                check_deadline()
            if len(row) < width:
                result.malformed += 1
                continue
            result.rows_in_file += 1
            for name, position in seen_ix.items():
                value = row[position].strip()
                result.seen[name][value] = result.seen[name].get(value, 0) + 1
            if not keep(row, ix):
                continue
            result.rows_matched += 1
            if distinct_column:
                result.distinct.add(row[ix[distinct_column]])
            if ids_column:
                result.ids.add(row[ix[ids_column]])
            if len(result.kept) < row_limit:
                result.kept.append({h: row[i] for i, h in enumerate(header) if i < len(row)})
    refuse_malformed(result.malformed, context)
    return result


def scan_facilities(body: bytes, context: str, query: FacilityQuery) -> RowScan:
    q = query
    operator_id = q.operator.upper() if q.operator else ""
    operator_text = q.operator.lower() if q.operator else ""

    def keep(row: list[str], ix: dict[str, int]) -> bool:
        if q.facility_type and row[ix["FacilityType"]] != q.facility_type:
            return False
        if q.facility_id and not row[ix["FacilityID"]].upper().endswith(q.facility_id):
            return False
        if q.status and row[ix["FacilityOperationalStatus"]].strip().upper() != q.status:
            return False
        if operator_id and not (
            row[ix["OperatorBAID"]].upper() == operator_id
            or operator_text in row[ix["OperatorName"]].lower()
        ):
            return False
        if q.name and q.name not in row[ix["FacilityName"]].lower():
            return False
        return not (q.location and q.location not in row[ix["FacilityLocation"]].upper())

    return _scan_table(
        body,
        context,
        constants.FACILITY_COLUMNS,
        keep,
        q.row_limit,
        seen_columns=("FacilityType", "FacilityOperationalStatus"),
    )


def scan_wells(body: bytes, context: str, query: WellQuery) -> RowScan:
    q = query
    operator_id = q.operator.upper() if q.operator else ""
    operator_text = q.operator.lower() if q.operator else ""

    def keep(row: list[str], ix: dict[str, int]) -> bool:
        if q.well and not row[ix["WellIdentifier"]].upper().startswith(q.well):
            return False
        if q.facility_id and not row[ix["LinkedFacilityID"]].upper().endswith(q.facility_id):
            return False
        if q.fluid and row[ix["WellStatusFluid"]].strip().upper() != q.fluid:
            return False
        if q.mode and row[ix["WellStatusMode"]].strip().upper() != q.mode:
            return False
        if operator_id and not (
            row[ix["LinkedFacilityOperatorBAID"]].upper() == operator_id
            or operator_text in row[ix["LinkedFacilityOperatorName"]].lower()
        ):
            return False
        if q.name:
            position = ix.get("WellName")
            if position is None or q.name not in row[position].lower():
                return False
        return True

    return _scan_table(
        body,
        context,
        constants.WELL_LINK_COLUMNS,
        keep,
        q.row_limit,
        distinct_column="WellID",
        seen_columns=("WellStatusFluid", "WellStatusMode"),
        ids_column="LinkedFacilityID" if q.facility_id else None,
    )
