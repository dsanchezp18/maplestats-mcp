"""The arithmetic of the cpi_ tool: a fixed basket priced in different months.

`site/assets/inflation.js` does the same sum in the browser; tests/data/
cpi_personal_cases.json holds the cases both must give.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

Index = Mapping[str, float]  # "YYYY-MM" -> index


def year_before(month: str) -> str:
    return f"{int(month[:4]) - 1}{month[4:]}"


def quantities(amounts: Mapping[str, float], prices: Mapping[str, float]) -> dict[str, float]:
    """Dollars over the price index they were spent at: what was bought, in index units."""
    return {key: amount / prices[key] for key, amount in amounts.items()}


def cost(basket: Mapping[str, float], indexes: Mapping[str, Index], month: str) -> float:
    return math.fsum(q * indexes[key][month] for key, q in basket.items())


def rate(basket: Mapping[str, float], indexes: Mapping[str, Index], month: str) -> float:
    """12-month percent change of what the basket costs."""
    before = cost(basket, indexes, year_before(month))
    return (cost(basket, indexes, month) / before - 1) * 100


def contributions(
    basket: Mapping[str, float], indexes: Mapping[str, Index], month: str
) -> dict[str, float]:
    """Points each category adds to the rate. They add up to it."""
    ago = year_before(month)
    before = cost(basket, indexes, ago)
    return {
        key: q * (indexes[key][month] - indexes[key][ago]) / before * 100
        for key, q in basket.items()
    }


def year_average(index: Index, year: str) -> float | None:
    """The mean of a year's twelve months, or None when one is missing."""
    months = [index.get(f"{year}-{m:02d}") for m in range(1, 13)]
    values = [v for v in months if v is not None]
    return math.fsum(values) / 12 if len(values) == 12 else None


def common_months(indexes: Sequence[Index]) -> list[str]:
    """Months every index has, whose month a year earlier every index has too."""
    shared = set.intersection(*(set(i) for i in indexes))
    return sorted(m for m in shared if year_before(m) in shared)
