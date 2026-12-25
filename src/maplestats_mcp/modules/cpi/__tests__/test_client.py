"""cpi_personal_index on small tables shaped like StatCan's."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from maplestats_mcp.modules.cpi import client, compute, constants
from maplestats_mcp.modules.cpi.schemas import SpendingItem
from maplestats_mcp.modules.statcan.wds.schemas import ObservationRow, VectorData, VectorSeries
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import InvalidInput, UpstreamError

CASES = json.loads((Path(__file__).parents[5] / "tests" / "cpi_personal_cases.json").read_text())
MONTHS = [f"{y}-{m:02d}" for y in range(2022, 2026) for m in range(1, 13)]


@pytest.mark.parametrize("name", CASES)
def test_shared_cases(name):
    case = CASES[name]
    indexes = {k: {"2026-11": now, "2025-11": ago} for k, (now, ago) in case["index"].items()}
    basket = compute.quantities(case["amounts"], {k: i["2026-11"] for k, i in indexes.items()})
    assert compute.rate(basket, indexes, "2026-11") == pytest.approx(case["rate"], abs=1e-5)
    adds = compute.contributions(basket, indexes, "2026-11")
    assert adds == pytest.approx(case["adds"], abs=1e-5)
    assert sum(adds.values()) == pytest.approx(case["rate"], abs=1e-5)


def _obs(period: str, value: float | None) -> ObservationRow:
    return ObservationRow(
        ref_period=date.fromisoformat(period),
        value=value,
        decimals=1,
        scalar_factor_code=0,
        symbol_code=0,
        status_code=0,
        security_level_code=0,
    )


@pytest.fixture
def tables(monkeypatch):
    """Tables by (table, coordinate): prices flat until 2025, then rent +10%, the rest +2%."""
    data: dict[tuple[int, str], list[ObservationRow]] = {}
    for member in (constants.ALL_ITEMS, *(c.index_id for c in constants.CATEGORIES)):
        up = 110.0 if member == 80 else 102.0
        data[constants.INDEX_TABLE, f"2.{member}"] = [
            _obs(f"{m}-01", 100.0 if m < "2025" else up) for m in MONTHS
        ]
    members = {m for c in constants.CATEGORIES for m in (*c.add, *c.subtract)} | {53, 57}
    for tenure in constants.TENURE.values():
        for m in members:
            data[constants.SPENDING_TABLE, f"1.1.{tenure}.{m}"] = [_obs("2023-01-01", 1000.0)]
    data[constants.SPENDING_TABLE, "1.1.1.53"] = [_obs("2023-01-01", 5000.0)]
    data[constants.SPENDING_TABLE, "1.1.5.53"] = [_obs("2023-01-01", 15000.0)]
    data[constants.SPENDING_TABLE, "1.1.1.57"] = [_obs("2023-01-01", 8000.0)]
    data[constants.SPENDING_TABLE, "1.1.3.57"] = [_obs("2023-01-01", 20000.0)]
    for m, w in ((80, 6.0), (84, 4.8), (85, 3.6)):
        data[constants.WEIGHT_TABLE, f"1.{m}.2.1"] = [_obs("2023-01-01", w)]

    async def read(table, coordinates, latest_n):
        series = [
            VectorSeries(
                product_id=table,
                coordinate=c + ".0" * (10 - len(c.split("."))),
                vector_id=n + 1,
                observations=data[table, c][-latest_n:],
            )
            for n, c in enumerate(coordinates)
            if (table, c) in data
        ]
        return VectorData(
            product_id=table,
            coordinate=series[0].coordinate,
            vector_id=1,
            observations=[],
            series=series,
            failed=[],
            provenance=make_provenance(
                source="statcan-wds", url="https://x.ca", cached=False, schema_name="x"
            ),
        )

    async def described(series):
        return series, None

    monkeypatch.setattr(client.wds, "get_data_from_cube_pid_coords_and_latest_n_periods", read)
    monkeypatch.setattr(client.context, "describe", described)
    return data


async def _run(**kwargs):
    given = {"household": None, "spending": None, "trend_months": 1, "lang": "en"} | kwargs
    return await client.personal_index(**given)


async def test_typed_spending(tables):
    items = [SpendingItem(category="rent", amount=110), SpendingItem(category="clothing", amount=0)]
    result = await _run(spending=items)
    assert (result.period, result.year_ago) == ("2025-12", "2024-12")
    assert result.estimate_percent == pytest.approx(10)
    assert result.official_percent == pytest.approx(2)
    assert result.reading == "higher"
    assert "groceries" in result.not_entered and "clothing" not in result.not_entered
    assert sum(c.contribution_points for c in result.categories) == pytest.approx(10, abs=0.01)


async def test_an_owner_has_interest_and_replacement_but_no_rent(tables):
    result = await _run(household="owner_with_mortgage")
    amount = {c.category: c.amount for c in result.categories}
    assert amount["rent"] == 0
    # Rent is 5,000 for a weight of 6: interest 4.8 is 4,000 of the 8,000 paid (half), and
    # replacement 3.6 is 3,000 per household, 4,500 per owner (two thirds own). Prices +2%.
    assert amount["mortgage_interest"] == pytest.approx(20000 * 0.5 * 1.02)
    assert amount["home_replacement"] == pytest.approx(4500 * 1.02)
    assert any("50%" in note for note in result.notes)


async def test_renters_pay_no_owner_costs_and_the_trend_ends_now(tables):
    result = await _run(household="renter", trend_months=13, lang="fr")
    amount = {c.category: c.amount for c in result.categories}
    assert all(amount[k] == 0 for k in constants.OWNER_KEYS)
    assert [t.period for t in result.trend][:: len(result.trend) - 1] == ["2024-12", "2025-12"]
    assert result.trend[0].estimate_percent == 0
    assert result.who == "Locataires" and result.notes[0].startswith("Une estimation")


async def test_an_unpublished_figure_is_named(tables):
    tables[constants.SPENDING_TABLE, "1.1.5.27"] = [_obs("2023-01-01", None)]
    assert (await _run(household="renter")).not_entered == ["health_care"]


async def test_a_missing_index_is_an_error_not_a_smaller_basket(tables):
    del tables[constants.INDEX_TABLE, "2.80"]
    with pytest.raises(UpstreamError, match="rent"):
        await _run(household="renter")


async def test_a_late_category_moves_the_month_back(tables):
    tables[constants.INDEX_TABLE, "2.80"].pop()
    assert (await _run(household="renter")).period == "2025-11"


@pytest.mark.parametrize(
    ("given", "message"),
    [
        ({"household": "renter", "spending": [("rent", 1)]}, "not both"),
        ({"spending": [("rent", -1)]}, "zero or more"),
        ({"spending": [("rent", float("nan"))]}, "zero or more"),
        ({"spending": [("rent", 1), ("rent", 2)]}, "given twice"),
        ({"spending": [("rent", 0)]}, "at least one amount"),
        ({"trend_months": 61}, "1 to 60"),
    ],
)
async def test_refusals(tables, given, message):
    if "spending" in given:
        items = [SpendingItem.model_construct(category=c, amount=a) for c, a in given["spending"]]
        given = given | {"spending": items}
    with pytest.raises(InvalidInput, match=message):
        await _run(**given)


async def test_an_empty_spending_list_is_refused(tables):
    with pytest.raises(InvalidInput, match="at least one amount"):
        await _run(spending=[])


async def test_a_survey_figure_that_was_not_read_is_an_error(tables):
    # Without the check, owners' mortgage counted as zero and the rate looked plausible.
    del tables[constants.SPENDING_TABLE, "1.1.3.57"]
    with pytest.raises(UpstreamError, match="mortgage"):
        await _run(household="owner_with_mortgage")
    del tables[constants.SPENDING_TABLE, "1.1.5.27"]
    with pytest.raises(UpstreamError, match="27"):
        await _run(household="renter")


async def test_more_interest_is_shown_beside_the_estimate(tables):
    result = await _run(household="owner_with_mortgage")
    assert (result.survey_year, result.interest_share_percent) == ("2023", 50)
    assert result.high_interest_share_percent == pytest.approx(64.6)
    assert result.trend[0].high_interest_percent is not None
    renter = await _run(household="renter")
    assert renter.interest_share_percent is None
    assert renter.trend[0].high_interest_percent is None


async def test_typed_spending_waits_only_for_its_own_categories(tables):
    tables[constants.INDEX_TABLE, "2.80"].pop()
    items = [SpendingItem(category="clothing", amount=5)]
    assert (await _run(spending=items)).period == "2025-12"
    result = await _run(spending=[SpendingItem(category="rent", amount=5)])
    assert result.period == "2025-11"
    assert any("2025-12" in n and "2025-11" in n for n in result.notes)


async def test_every_result_says_how_far_it_can_be_off(tables):
    for given in ({"household": "renter"}, {"spending": [SpendingItem(category="rent", amount=5)]}):
        notes = " ".join((await _run(**given)).notes)
        assert "cannot be checked" in notes and "does not constitute an endorsement" in notes


def test_a_misspelled_field_is_refused():
    with pytest.raises(ValueError, match="frequency"):
        SpendingItem.model_validate({"category": "rent", "amount": 5, "frequency": "weekly"})
