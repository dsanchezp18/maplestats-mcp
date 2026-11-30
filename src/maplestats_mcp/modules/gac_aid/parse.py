"""One IATI activity file reduced to a compact index of its projects.

The XML is read as a stream (defusedxml's iterparse, which refuses an entity declaration
before expanding anything), each `iati-activity` is turned into one small record as its
end tag arrives, and the element is dropped. What the cache then holds is this index, not
the XML: about a fifth of the file's size, most of it the compressed narratives.

What an activity holds, read from the six files on 2026-11-28 (8,896 activities):

- `iati-identifier` CA-3-<project number>; `title` and one `description` (type 1), each
  with an English and a French `narrative` (13 descriptions empty);
- `activity-status` (one code per file) and `activity-date` types 2 (actual start), 3
  (planned end) and, in the finalisation and closed files, 4 (actual end);
- three `participating-org`: role 1 (funding, always "Canada"), role 3 (extending: GAC or
  the former CIDA) and exactly one role 4 (implementing: the executing partner), each
  with both narratives; 2,427 implementing partners have no `ref`;
- `recipient-country` (ISO alpha-2) and `recipient-region` (DAC region, vocabulary 1),
  each with a `percentage` and no narrative. The percentages of a project's countries
  and regions together add up to 100 (all 8,896, within rounding), so a region is a
  share of the project beside its countries, not a parent of them;
- `sector` (vocabulary 1, the DAC five-digit purpose code, no narrative) with
  percentages that add up to 100; 346 carry a seven-digit code of GAC's own;
- `policy-marker` (vocabulary 1 without a narrative, vocabulary 99 with both);
- `budget` (all of a project's are type 1 original or all type 2 revised), one per
  fiscal year, and `planned-disbursement`;
- `transaction` type 2 (outgoing commitment) or 3 (disbursement), a `value` with a
  `value-date` that always equals the `transaction-date`, no `currency` attribute (the
  activity's `default-currency`, CAD on all), and 2,030 negative disbursements;
- `result` blocks (expected results and results achieved), `location` points,
  `document-link`, `contact-info` and `related-activity`, of which the result texts and
  the points are kept.
"""

from __future__ import annotations

import io
import json
import math
import re
import unicodedata
import zlib
from typing import Any

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import ParseError, iterparse

from maplestats_mcp.modules.gac_aid import constants
from maplestats_mcp.shared.executor import check_deadline

_LANG = "{http://www.w3.org/XML/1998/namespace}lang"
_MARKS = re.compile(r"[̀-ͯ]")
_WORDS = re.compile(r"[a-z0-9]+")
_SPACES = re.compile(r"\s+")

# A parsed file: {"key", "generated", "version", "activities": [record, ...],
# "value_date_differs", "bad_values"}. A record is a plain dict of strings, numbers
# and tuples (see _record), so shared/cache.py's size estimate can walk it.
Record = dict[str, Any]


class NotIati(ValueError):
    """The body is not a readable IATI activity file (a web page, cut-off XML, a DTD)."""


def fold(text: str) -> str:
    """Lower case, accents dropped, every run of other characters one space."""
    lowered = text.lower().replace("œ", "oe").replace("æ", "ae")
    plain = _MARKS.sub("", unicodedata.normalize("NFKD", lowered))
    return " ".join(_WORDS.findall(plain))


def _clean(text: str | None) -> str:
    return _SPACES.sub(" ", text).strip() if text else ""


def _narratives(element: Any) -> tuple[str, str]:
    """(English, French) of an element's `narrative` children; no xml:lang is English."""
    english = french = ""
    if element is None:
        return english, french
    for narrative in element.findall("narrative"):
        text = _clean(narrative.text)
        if (narrative.get(_LANG) or "en").lower().startswith("fr"):
            french = french or text
        else:
            english = english or text
    return english, french


def _number(text: str | None) -> float | None:
    """A finite number, or None ("NaN", blank and anything unreadable are no value)."""
    try:
        value = float((text or "").strip())
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def _date(text: str | None) -> str | None:
    """YYYY-MM-DD, or None for a blank, malformed or placeholder (1900-01-01) date."""
    value = (text or "").strip()[:10]
    if value == constants.PLACEHOLDER_DATE or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return None
    return value


def _code_date(element: Any, tag: str) -> str | None:
    child = element.find(tag)
    return None if child is None else _date(child.get("iso-date"))


def _code(element: Any, tag: str) -> str | None:
    child = element.find(tag)
    return None if child is None else (child.get("code") or None)


def _record(activity: Any, counts: dict[str, int]) -> Record | None:
    identifier = _clean(activity.findtext("iati-identifier"))
    if not identifier:
        return None
    currency = (activity.get("default-currency") or "").upper() or None
    title = _narratives(activity.find("title"))
    description = ("", "")
    for block in activity.findall("description"):
        description = _narratives(block)
        if block.get("type") in (None, "1"):
            break
    results = [
        (
            *_narratives(result.find("title")),
            *_narratives(result.find("indicator/description")),
        )
        for result in activity.findall("result")
    ]
    dates: dict[str, str | None] = {}
    for stamp in activity.findall("activity-date"):
        dates.setdefault(stamp.get("type") or "", _date(stamp.get("iso-date")))
    transactions: dict[tuple[str, str | None, int | None, bool], list[Any]] = {}
    for transaction in activity.findall("transaction"):
        value = transaction.find("value")
        amount = None if value is None else _number(value.text)
        kind = _code(transaction, "transaction-type")
        if amount is None or value is None or kind is None:
            counts["bad_values"] += 1
            continue
        raw_date = transaction.find("transaction-date")
        raw = None if raw_date is None else (raw_date.get("iso-date") or "")[:10]
        if (value.get("value-date") or "")[:10] != (raw or ""):
            counts["value_date_differs"] += 1
        day = _date(raw)
        year = int(day[:4]) if day else None
        key = (
            kind,
            (value.get("currency") or currency or "").upper() or None,
            year,
            bool(day) and day[5:7] <= "03",  # January to March: the fiscal year before
        )
        cell = transactions.get(key)
        if cell is None:
            transactions[key] = [amount, 1, day, day]
        else:
            cell[0] += amount
            cell[1] += 1
            if day:
                cell[2] = min(cell[2] or day, day)
                cell[3] = max(cell[3] or day, day)
    budgets = []
    for tag in ("budget", "planned-disbursement"):
        for budget in activity.findall(tag):
            value = budget.find("value")
            amount = None if value is None else _number(value.text)
            if amount is None or value is None:
                counts["bad_values"] += 1
                continue
            budgets.append(
                (
                    "planned" if tag == "planned-disbursement" else (budget.get("type") or "1"),
                    _code_date(budget, "period-start"),
                    _code_date(budget, "period-end"),
                    amount,
                    _date(value.get("value-date")),
                    (value.get("currency") or currency or "").upper() or None,
                )
            )
    locations = []
    for location in activity.findall("location"):
        position = _clean(location.findtext("point/pos")).split()
        latitude = _number(position[0]) if len(position) == 2 else None
        longitude = _number(position[1]) if len(position) == 2 else None
        place = location.find("location-id")
        locations.append(
            (latitude, longitude, None if place is None else (place.get("code") or None))
        )
    other = activity.find("other-identifier")
    text = json.dumps([description[0], description[1], results], ensure_ascii=False)
    search = fold(" ".join((identifier, *title, *description)))
    return {
        "id": identifier,
        "title": title,
        "text": zlib.compress(text.encode("utf-8"), 6),
        "search": zlib.compress(search.encode("ascii"), 6),
        "status": _code(activity, "activity-status"),
        "humanitarian": activity.get("humanitarian") == "1",
        "start": dates.get("2") or dates.get("1"),
        "start_planned": "2" not in dates and "1" in dates,
        "end_planned": dates.get("3"),
        "end_actual": dates.get("4"),
        "updated": (activity.get("last-updated-datetime") or "")[:10] or None,
        "currency": currency,
        "orgs": [
            (
                org.get("role") or "",
                org.get("ref") or None,
                org.get("type") or None,
                *_narratives(org),
                org.get("crs-channel-code") or None,
            )
            for org in activity.findall("participating-org")
        ],
        "countries": [
            ((item.get("code") or "").upper(), _number(item.get("percentage")))
            for item in activity.findall("recipient-country")
        ],
        "regions": [
            (item.get("code") or "", _number(item.get("percentage")), item.get("vocabulary") or "1")
            for item in activity.findall("recipient-region")
        ],
        "sectors": [
            (item.get("code") or "", _number(item.get("percentage")), item.get("vocabulary") or "1")
            for item in activity.findall("sector")
        ],
        "markers": [
            (
                item.get("vocabulary") or "1",
                item.get("code") or "",
                item.get("significance") or None,
                *_narratives(item),
            )
            for item in activity.findall("policy-marker")
        ],
        "budgets": budgets,
        "transactions": {key: tuple(cell) for key, cell in transactions.items()},
        "locations": locations,
        "collaboration": _code(activity, "collaboration-type"),
        "finance": _code(activity, "default-finance-type"),
        "aid": _code(activity, "default-aid-type"),
        "crs_id": None if other is None else (other.get("ref") or None),
    }


def parse_file(body: bytes, key: str) -> dict[str, Any]:
    """Every activity of one file as a compact record. Raises NotIati on any other body."""
    counts = {"bad_values": 0, "value_date_differs": 0}
    activities: list[Record] = []
    root: Any = None
    generated = version = None
    try:
        for event, element in iterparse(io.BytesIO(body), events=("start", "end")):
            if root is None:
                root = element
                if root.tag != "iati-activities":
                    raise NotIati(f"the root element is <{root.tag}>, not <iati-activities>")
                generated = root.get("generated-datetime")
                version = root.get("version")
                continue
            if event != "end" or element.tag != "iati-activity":
                continue
            record = _record(element, counts)
            if record is not None:
                activities.append(record)
            # Dropping the root's children as they end is what keeps a 30 MB file from
            # becoming a tree; the root's own attributes were read above.
            root.clear()
            if len(activities) % 200 == 0:
                check_deadline()
    except (ParseError, DefusedXmlException) as exc:
        raise NotIati(f"not readable XML ({type(exc).__name__}: {exc})") from exc
    if root is None or not activities:
        raise NotIati("no iati-activity in the file")
    return {
        "key": key,
        "generated": generated,
        "version": version,
        "activities": activities,
        **counts,
    }


def texts(record: Record) -> tuple[str, str, list[tuple[str, str, str, str]]]:
    """(description en, description fr, results) of a record, inflated."""
    english, french, results = json.loads(zlib.decompress(record["text"]))
    return english, french, [tuple(item) for item in results]


def search_text(record: Record) -> str:
    """The folded title and description words of a record, a space at each end."""
    return f" {zlib.decompress(record['search']).decode('ascii')} "
