"""Trade, census, climate and country queries against made-up answers."""

from __future__ import annotations

from typing import Any

import pytest

import maplestats as ms


class _Stub:
    """Answers by tool name and keeps what was asked."""

    def __init__(self, **answers: Any) -> None:
        self.answers, self.asked = answers, []

    def call_tool(self, tool: str, /, *, detail: str | None = None, **arguments: Any):
        self.asked.append(arguments)
        answer = self.answers[tool]
        return answer(arguments) if callable(answer) else answer


def stub(**answers: Any) -> Any:
    return _Stub(**answers)


def test_trade_asks_a_cut_reply_again_in_shorter_periods() -> None:
    def trade(asked: dict[str, Any]) -> dict[str, Any]:
        whole = (asked["from_period"], asked["to_period"]) == ("2026-01", "2026-04")
        row = {"period": asked["from_period"], "hs_code": "87", "value_cad": 1}
        return {
            "rows": [row],
            "truncated": whole,
            "returned_count": 1,
            "total_count": 2,
        }

    periods = {"first_period": "2026-01", "latest_period": "2026-04"}
    client = stub(cimt_get_periods=periods, cimt_get_trade=trade)
    data = ms.trade("imports", "87", client=client).collect()
    assert data["ref_date"].dt.month().to_list() == [1, 3]


def test_census_takes_places_and_characteristics_from_filter() -> None:
    row = {"geography_name": "Calgary, City [Census subdivision]", "value": 1}
    client = stub(statcan_census_profile_get_data={"values": [row]})
    data = ms.census(1, client=client).filter(geography="Calgary").collect()
    assert client.asked[0]["geography_codes"] == ["Calgary"]
    assert data["geography"].to_list() == ["Calgary, City"]


def test_climate_reads_every_page() -> None:
    def page(asked: dict[str, Any]) -> dict[str, Any]:
        day = f"2026-01-0{1 + asked.get('offset', 0)} 00:00:00"
        return {"items": [{"properties": {"LOCAL_DATE": day}}], "number_matched": 2}

    data = ms.climate("1", client=stub(eccc_query_items=page)).collect()
    assert data["ref_date"].dt.day().to_list() == [1, 2]


def test_worldbank_tail_is_the_latest_years_of_each_country() -> None:
    answer = {"countries": []}
    client = stub(worldbank_get_canada_series=answer)
    ms.worldbank("X", compare="G7", client=client).tail(3).collect()
    assert client.asked[0] == {
        "indicator": "X",
        "compare_with": ["G7"],
        "most_recent": 3,
    }


def test_oecd_without_dates_asks_for_the_whole_history() -> None:
    client = stub(oecd_compare_countries={"countries": []})
    ms.oecd("inflation", client=client).collect()
    assert client.asked[0] == {"indicator": "inflation", "start_period": "1950"}


def test_worldbank_rows_name_the_indicator_which_states_the_unit() -> None:
    country = {"country_code": "CAN", "observations": [{"year": 2025, "value": 1}]}
    answer = {"indicator_name": "Population, total", "countries": [country]}
    client = stub(worldbank_get_canada_series=answer)
    data = ms.worldbank("SP.POP.TOTL", client=client).collect()
    assert data["indicator"].to_list() == ["Population, total"]


def test_yearly_trade_names_an_unknown_province_as_unknown() -> None:
    row = {"period": "2025", "province": "Alberta", "months_covered": 12}
    periods = {"first_period": "2025-01", "latest_period": "2025-12"}
    trade = {"rows": [row], "truncated": False}
    client = stub(cimt_get_periods=periods, cimt_get_trade=trade)
    query = ms.trade(
        "exports", "27", province="AB", period="year", client=client
    ).filter(province="AB")
    with pytest.raises(ms.MapleStatsError, match="No .*province"):
        query.collect()
