"""Live smoke test for the contributions search of elections_financial_returns
(elections_financial_returns_search_contributions and
elections_financial_returns_summarize_contributions).

A few small searches, one request at a time: this is a check that the portal still
answers as the module expects, not a harvest. The same search is read in English and in
French, because the French export writes amounts with a decimal comma and the French
form takes one: an English total and a French one of the same search must agree.
"""

from __future__ import annotations

import asyncio
import sys
from typing import Any

from _smoke_common import skip_outage, verdict

from maplestats_mcp.modules.elections_financial_returns import contributions
from maplestats_mcp.shared.errors import InvalidInput


async def main() -> int:
    failures = 0

    def check(ok: bool, label: str) -> None:
        nonlocal failures
        print(f"{'OK' if ok else 'FAIL'}: {label}")
        failures += 0 if ok else 1

    try:
        # 1. One registered party, one month (208 rows as submitted on 2026-11-29).
        month: dict[str, Any] = {
            "recipient_type": "registered_parties",
            "party": "Bloc Québécois",
            "date_from": "2024-01-01",
            "date_to": "2024-01-31",
        }
        found = await contributions.search_contributions(limit=5, **month)
        dates = [c.date_received or "" for c in found.contributions]
        check(found.total_matched >= 100, f"party month -> {found.total_matched} contributions")
        check(dates == sorted(dates, reverse=True) and all(dates), "newest first, dates read")
        check(
            all(c.party == "Bloc Québécois" and c.province for c in found.contributions),
            "rows carry party and province",
        )
        check(
            "postal" not in found.model_dump_json(exclude={"provenance"}).lower(), "no postal code"
        )

        # The same search summed by return (served from the cache: no new request). A
        # party's quarterly and annual returns are two kinds of return, so the summary
        # gives each return's own total and leaves the total of all the rows empty.
        summary = await contributions.summarize_contributions(group_by="financial_report", **month)
        check(
            summary.rows_covered == summary.total_matched == found.total_matched
            and sum(g.contributions for g in summary.groups) == summary.rows_covered,
            f"summary covers {summary.rows_covered} rows in {summary.group_count} reports",
        )
        by_return = [
            (g.contributions, g.monetary_total, g.non_monetary_total) for g in summary.groups
        ]
        check(
            summary.group_count >= 2
            and summary.monetary_total is None
            and summary.non_monetary_total is None
            and all(money is not None and other is not None for _, money, other in by_return),
            "two kinds of return: each has its own total, none for the rows together",
        )
        # The same rows grouped another way mix both returns in each group: no total there.
        by_province = await contributions.summarize_contributions(group_by="province", **month)
        check(
            by_province.monetary_total is None
            and any(g.monetary_total is None for g in by_province.groups),
            "grouped by province, the totals mixing both returns are null",
        )

        # The same search in French: the amounts there are written "33,33", and a decimal
        # comma read as a thousands separator gave a total a hundred times too large.
        french_summary = await contributions.summarize_contributions(
            group_by="financial_report", lang="fr", **month
        )
        french_by_return = [
            (g.contributions, g.monetary_total, g.non_monetary_total) for g in french_summary.groups
        ]
        check(
            french_summary.rows_covered == summary.rows_covered
            and len(french_by_return) == len(by_return)
            and all(
                a[0] == b[0]
                and abs((a[1] or 0) - (b[1] or 0)) < 0.005
                and abs((a[2] or 0) - (b[2] or 0)) < 0.005
                for a, b in zip(sorted(by_return), sorted(french_by_return), strict=True)
            ),
            "English and French totals of each return agree: "
            + ", ".join(f"${money:,.2f}" for _, money, _ in sorted(by_return) if money is not None),
        )

        # An amount range with cents, in each form's own format (the French form refuses
        # "33.33"): both must find the same contributions.
        cents: dict[str, Any] = {"amount_min": 33.33, "amount_max": 33.33, **month}
        english_cents = await contributions.search_contributions(**cents)
        french_cents = await contributions.search_contributions(lang="fr", **cents)
        check(
            english_cents.total_matched >= 1
            and english_cents.total_matched == french_cents.total_matched
            and all(c.monetary == 33.33 for c in french_cents.contributions),
            f"amount range 33.33 -> {english_cents.total_matched} in English, "
            f"{french_cents.total_matched} in French",
        )

        # A party named in the other language (the form lists both, with the same ids).
        english_name = await contributions._party("Parti conservateur", "en")
        french_name = await contributions._party("Conservative", "fr")
        check(
            english_name.id == french_name.id == "28"
            and english_name.label == "Conservative Party of Canada"
            and french_name.label.startswith("Parti conservateur"),
            f"party named in the other language -> {english_name.label} / {french_name.label}",
        )

        # 2. In French, a name nobody has, in a closed quarter: the portal's "no records"
        #    page, not an error.
        nobody = await contributions.search_contributions(
            contributor_last_name="Zzzzqqqx",
            recipient_type="registered_parties",
            date_from="2024-01-01",
            date_to="2024-03-31",
            lang="fr",
        )
        check(nobody.total_matched == 0 and not nobody.contributions, "French search, no match")

        # 3. A candidate by name in French: French labels, ISO dates.
        french = await contributions.search_contributions(
            recipient_type="candidates",
            recipient_last_name="Carney",
            recipient_first_name="Mark",
            date_from="2025-01-01",
            date_to="2025-12-31",
            lang="fr",
        )
        check(
            french.total_matched >= 1
            and all(c.recipient.startswith("Carney") for c in french.contributions)
            and all(c.date_received for c in french.contributions),
            f"French candidate search -> {french.total_matched} contributions",
        )

        # A candidate's name narrows the search on the portal, so it lifts the 366-day cap
        # on the dates (731 days here).
        long_range = await contributions.search_contributions(
            recipient_type="candidates",
            recipient_last_name="Carney",
            recipient_first_name="Mark",
            date_from="2024-01-01",
            date_to="2025-12-31",
        )
        check(
            long_range.total_matched >= french.total_matched,
            f"a candidate over two years -> {long_range.total_matched} contributions",
        )

        # Refused here, with no request: no criterion besides the recipient type, a
        # contributor name with no recipient or dates, a contributor name with only words
        # of the recipient's name (applied after the search, so it narrows nothing), and
        # more than a year of dates without a candidate's name or a party.
        refused: list[tuple[str, dict[str, Any]]] = [
            ("a search with no other criterion", {"recipient_type": "registered_parties"}),
            ("a contributor name alone", {"contributor_last_name": "Exemple"}),
            (
                "a contributor name with only recipient_contains",
                {"contributor_last_name": "Exemple", "recipient_contains": "Liberal"},
            ),
            (
                "more than 366 days with a contributor name only",
                {
                    "contributor_last_name": "Exemple",
                    "date_from": "2004-01-01",
                    "date_to": "2026-11-29",
                },
            ),
            (
                "more than 366 days with no name or party",
                {
                    "recipient_type": "registered_parties",
                    "date_from": "2023-01-01",
                    "date_to": "2024-01-31",
                },
            ),
        ]
        for label, criteria in refused:
            try:
                await contributions.search_contributions(**criteria)
                check(False, f"{label} is refused")
            except InvalidInput:
                check(True, f"{label} is refused")
    except Exception as exc:  # noqa: BLE001 - only an outage is skipped
        skip_outage("Elections Canada contributions search", exc)

    return verdict("ELECTIONS CONTRIBUTIONS", failures == 0)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
