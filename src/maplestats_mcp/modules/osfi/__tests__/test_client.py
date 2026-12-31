"""OSFI: the two ways the module could return a wrong figure."""

from __future__ import annotations

import pytest

from maplestats_mcp.modules.osfi import client
from maplestats_mcp.shared.errors import InvalidInput


def _row(period: str) -> dict[str, str]:
    return {
        "Fiscal Quarter": period,
        "Total All Banks/Total Industry Groups/FIs": "Total All Banks",
        "Data Point Address/Adresse de point de donnee": "1000",
        "Data Point Address Label": "CET1 ratio (%)",
        "Measure Value/Valeur de mesure": "13.32",
    }


async def test_fiscal_quarters_stay_quarters(httpx_mock):
    httpx_mock.add_response(
        json={"success": True, "result": {"total": 1, "records": [_row("Q4 - 2024")]}}
    )
    result = await client.get_data("banks:BA", "1000", start="2024-Q4", end="2024-Q4")
    assert b'"Q4 - 2024"' in httpx_mock.get_requests()[0].content
    assert (result.rows[0].ref_date, result.rows[0].value) == ("2024-Q4", 13.32)


async def test_refuses_rather_than_truncates(httpx_mock):
    httpx_mock.add_response(
        json={"success": True, "result": {"total": 5000, "records": [_row("Q4 - 2024")] * 2}}
    )
    with pytest.raises(InvalidInput):
        await client.get_data("banks:BA", "1000", latest_n=1)


async def test_a_newest_month_total_with_most_filers_missing_is_flagged(httpx_mock):
    def row(month: str, bank: str, value: str = "1") -> dict[str, str]:
        return {
            "Calendar Month/Mois civil": month,
            "Total All Banks/Total Industry Groups/FIs": bank,
            "Data Point Address/Adresse de point de donnee": "0488",
            "Data Point Address Label": "deposits",
            "Measure Value/Valeur de mesure": value,
        }

    totals = [row(m, "Total All Banks") for m in ("2026-11-30", "2026-10-31")]
    filers = [row("2026-10-31", f"Bank {i}") for i in range(20)] + [row("2026-11-30", "Bank 0")]
    for records in (totals, filers):
        httpx_mock.add_response(
            json={"success": True, "result": {"total": len(records), "records": records}}
        )
    result = await client.get_data("banks:M4", "0488", latest_n=2)
    assert [bool(r.flag) for r in result.rows] == [False, True]
