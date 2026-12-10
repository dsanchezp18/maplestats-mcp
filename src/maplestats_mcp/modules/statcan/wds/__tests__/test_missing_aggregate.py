"""Q-39 regression: an unavailable series does not imply an unavailable table."""

from datetime import date
from unittest import TestCase

from maplestats_mcp.modules.statcan.wds import auto_notes


def cube(position: int, parent: int, child: int, *, terminated: int = 0) -> dict:
    # Names and parent relationship verified on 14-10-0223 on 2026-12-09.
    # Vary IDs and position to catch a hard-coded coordinate implementation.
    return {
        "dimension": [
            {
                "dimensionPositionId": position,
                "member": [
                    {
                        "memberId": parent,
                        "memberNameEn": "Industrial aggregate including unclassified businesses",
                    },
                    {
                        "memberId": child,
                        "parentMemberId": parent,
                        "memberNameEn": "Industrial aggregate excluding unclassified businesses",
                        "terminated": terminated,
                    },
                ],
            }
        ]
    }


MISSING = [(date(2026, 9, 1), 1, 0)]
PUBLISHED = [(date(2026, 9, 1), 4, 0)]


class TestMissingAggregate(TestCase):
    def test_metadata_driven_candidate(self):
        for position, parent, child, original, expected in (
            (3, 1, 2, "6.2.1", "6.2.2"),
            (3, 1, 2, "7.2.1", "7.2.2"),
            (3, 1, 2, "10.2.1", "10.2.2"),
            (3, 1, 2, "11.2.1", "11.2.2"),
            (2, 8, 19, "5.8.4.0", "5.19.4.0"),
        ):
            for lang in ("en", "fr"):
                with self.subTest(original=original, lang=lang):
                    note = auto_notes.unavailable_aggregate_note(
                        cube(position, parent, child), original, MISSING, lang
                    )
                    self.assertIn(expected, note or "")
                    self.assertIn("coverage" if lang == "en" else "couverture", note or "")

    def test_no_suggestion_for_published_or_unrelated_series(self):
        for coordinate, flags in (
            ("6.2.1", PUBLISHED),
            ("6.2.2", MISSING),
            ("6.2.3", MISSING),
            ("6.2.1", MISSING + [(date(2026, 10, 1), 4, 0)]),
        ):
            self.assertIsNone(
                auto_notes.unavailable_aggregate_note(cube(3, 1, 2), coordinate, flags, "en")
            )

    def test_no_suggestion_for_terminated_or_unrelated_member(self):
        metadata = cube(3, 1, 2, terminated=1)
        self.assertIsNone(auto_notes.unavailable_aggregate_note(metadata, "6.2.1", MISSING, "en"))
        metadata = cube(3, 1, 2)
        metadata["dimension"][0]["member"][1]["parentMemberId"] = 99
        self.assertIsNone(auto_notes.unavailable_aggregate_note(metadata, "6.2.1", MISSING, "fr"))

    def test_generic_note_distinguishes_series_from_table(self):
        for lang, expected in (
            ("en", "does not establish table-wide non-publication"),
            ("fr", "ne prouve pas que le tableau entier est indisponible"),
        ):
            self.assertIn(expected, auto_notes.flag_notes(MISSING, 6, lang)[0])
