"""Reads the CPI components, basket weights and household spending, and prices a basket."""

from __future__ import annotations

import asyncio
import math
import re
from dataclasses import dataclass

from maplestats_mcp.modules.calc.compute import error
from maplestats_mcp.modules.cpi import compute, constants
from maplestats_mcp.modules.cpi.schemas import (
    CategoryResult,
    PersonalInflation,
    SpendingItem,
    TrendPoint,
)
from maplestats_mcp.modules.statcan.wds import client as wds
from maplestats_mcp.modules.statcan.wds import context
from maplestats_mcp.modules.statcan.wds.schemas import VectorSeries
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import UpstreamError
from maplestats_mcp.shared.fr_typography import lang_error
from maplestats_mcp.shared.i18n import normalize_lang, pick

_VECTOR = re.compile(r"\s*(?:Vector|Vecteur) v\d+\.")


@dataclass
class Prices:
    """Each category's index by month, with the official all-items one."""

    indexes: dict[str, compute.Index]
    official: compute.Index
    vectors: dict[str, int]
    months: list[str]  # those with a value for every series, and for a year earlier
    cached: bool
    citation: str


@dataclass
class Survey:
    """Dollars per household a year, by tenure member then spending member."""

    year: str
    dollars: dict[int, dict[int, float | None]]
    citation: str


def _changed(what_en: str, what_fr: str, lang: str) -> UpstreamError:
    return lang_error(
        UpstreamError,
        lang,
        f"cpi: Statistics Canada's tables no longer read as expected ({what_en}).",
        f"cpi : les tableaux de Statistique Canada ne se lisent plus comme prévu ({what_fr}).",
    )


def _member(series: VectorSeries, position: int) -> int:
    return int(series.coordinate.split(".")[position])


def _table_citation(series: list[VectorSeries]) -> str:
    """The first series' citation without its vector: every series shares the rest."""
    ctx = series[0].context if series else None
    return _VECTOR.sub("", ctx.citation) if ctx and ctx.citation else ""


async def load_prices(lang: str) -> Prices:
    ids = {constants.ALL_ITEMS: "official", **{c.index_id: c.key for c in constants.CATEGORIES}}
    data = await wds.get_data_from_cube_pid_coords_and_latest_n_periods(
        constants.INDEX_TABLE,
        [f"{constants.CANADA_INDEX}.{i}" for i in ids],
        constants.INDEX_MONTHS,
    )
    series = data.series or []
    indexes: dict[str, compute.Index] = {}
    vectors: dict[str, int] = {}
    for s in series:
        key = ids[_member(s, 1)]
        indexes[key] = {
            o.ref_period.isoformat()[:7]: o.value for o in s.observations if o.value is not None
        }
        vectors[key] = s.vector_id
    missing = sorted(set(ids.values()) - {k for k, v in indexes.items() if v})
    if missing:
        # A rate without one of its categories would be a wrong figure, not a partial one.
        raise _changed(f"no index for {missing}", f"aucun indice pour {missing}", lang)
    months = compute.common_months(list(indexes.values()))
    if not months:
        raise _changed("no month in common", "aucun mois commun", lang)
    (first, *_), _note = await context.describe(series[:1])
    official = indexes.pop("official")
    return Prices(
        indexes, official, vectors, months, data.provenance.cached, _table_citation([first])
    )


async def load_survey(lang: str) -> Survey:
    members = {m for c in constants.CATEGORIES for m in (*c.add, *c.subtract)}
    members |= {constants.RENT_PAID, constants.MORTGAGE_PAID}
    data = await wds.get_data_from_cube_pid_coords_and_latest_n_periods(
        constants.SPENDING_TABLE,
        [f"1.1.{t}.{m}" for t in constants.TENURE.values() for m in sorted(members)],
        1,
    )
    series = data.series or []
    years = {o.ref_period.isoformat()[:4] for s in series for o in s.observations}
    if not years:
        raise _changed("no household spending", "aucune dépense des ménages", lang)
    year = max(years)
    dollars: dict[int, dict[int, float | None]] = {t: {} for t in constants.TENURE.values()}
    for s in series:
        for o in s.observations:
            # A category that ended with an older survey is not this year's spending.
            if o.ref_period.isoformat().startswith(year):
                value = None if o.value is None else o.value * o.scale_multiplier
                dollars[_member(s, 2)][_member(s, 3)] = value
    (first, *_), _note = await context.describe(series[:1])
    return Survey(year, dollars, _table_citation([first]))


async def load_weights(year: str, lang: str) -> tuple[dict[int, float], str]:
    """The survey year's basket weights that split what a mortgage payment buys."""
    wanted = (constants.WEIGHT_RENT, constants.WEIGHT_INTEREST, constants.WEIGHT_REPLACEMENT)
    data = await wds.get_data_from_cube_pid_coords_and_latest_n_periods(
        constants.WEIGHT_TABLE, [f"1.{m}.2.1" for m in wanted], 10
    )
    series = data.series or []
    weights = {
        _member(s, 1): o.value
        for s in series
        for o in s.observations
        if o.value and o.ref_period.isoformat().startswith(year)
    }
    if set(weights) != set(wanted):
        raise _changed(f"no {year} basket weights", f"aucune pondération pour {year}", lang)
    (first, *_), _note = await context.describe(series[:1])
    return weights, _table_citation([first])


def household_amounts(
    survey: Survey, weights: dict[int, float], household: str, lang: str
) -> tuple[dict[str, float], float, list[str]]:
    """(dollars a year by category, interest share of a mortgage payment, unpublished categories).

    The survey gives the whole mortgage payment and no replacement cost. Both CPI parts are
    set so that, over all households, they stand to rent as they do in the CPI basket of
    the same year.
    """
    everyone = survey.dollars[constants.TENURE["all"]]
    mine = survey.dollars[constants.TENURE[household]]
    rent = everyone.get(constants.RENT_PAID)
    renters_rent = survey.dollars[constants.TENURE["renter"]].get(constants.RENT_PAID)
    mortgage = everyone.get(constants.MORTGAGE_PAID)
    if not rent or not renters_rent or not mortgage:
        raise _changed("no rent or mortgage paid", "ni loyer ni prêt hypothécaire", lang)
    per_weight = rent / weights[constants.WEIGHT_RENT]
    interest_share = weights[constants.WEIGHT_INTEREST] * per_weight / mortgage
    if not 0 < interest_share < 1:
        raise _changed("interest above the mortgage paid", "intérêts au-dessus du paiement", lang)
    owners = 1 - rent / renters_rent  # rent per household over rent per renter: renters' share
    replacement = weights[constants.WEIGHT_REPLACEMENT] * per_weight / owners
    own = {"all": owners, "renter": 0.0}.get(household, 1.0)
    amounts: dict[str, float] = {}
    unpublished: list[str] = []
    for category in constants.CATEGORIES:
        if category.key in constants.NONE_OF[household]:
            amounts[category.key] = 0.0
        elif category.key == "mortgage_interest":
            amounts[category.key] = (mine.get(constants.MORTGAGE_PAID) or 0) * interest_share
        elif category.key == "home_replacement":
            amounts[category.key] = replacement * own
        else:
            total = math.fsum(mine.get(m) or 0 for m in category.add)
            total -= math.fsum(mine.get(m) or 0 for m in category.subtract)
            amounts[category.key] = max(total, 0.0)
            if mine.get(category.add[0]) is None:
                unpublished.append(category.key)
    return amounts, interest_share, unpublished


def check_spending(spending: list[SpendingItem], lang: str) -> dict[str, float]:
    amounts: dict[str, float] = {}
    for item in spending:
        if not math.isfinite(item.amount) or item.amount < 0:
            raise error(
                lang,
                f"{item.category}: the amount must be zero or more.",
                f"{item.category} : le montant doit être de zéro ou plus.",
            )
        if item.category in amounts:
            raise error(
                lang,
                f"{item.category} is given twice; add the two amounts.",
                f"{item.category} figure deux fois ; additionnez les deux montants.",
            )
        amounts[item.category] = item.amount
    if not sum(amounts.values()):
        raise error(
            lang,
            "spending needs at least one amount above zero.",
            "spending doit contenir au moins un montant supérieur à zéro.",
        )
    return amounts


_FORMULA_EN = (
    "rate = (cost of the same purchases at this month's prices / their cost at prices a year "
    "earlier - 1) x 100; purchases = dollars / price index {when}"
)
_FORMULA_FR = (
    "taux = (coût des mêmes achats aux prix du mois / leur coût aux prix d'un an plus tôt - 1) "
    "x 100 ; achats = dollars / indice des prix {when}"
)


async def personal_index(
    *,
    household: str | None,
    spending: list[SpendingItem] | None,
    trend_months: int,
    lang: str,
) -> PersonalInflation:
    lang = normalize_lang(lang)
    wds.use_lang(lang)
    if spending is not None and household:
        raise error(
            lang,
            "Give household or spending, not both.",
            "Donnez household ou spending, pas les deux.",
        )
    if not 1 <= trend_months <= constants.MAX_TREND_MONTHS:
        raise error(
            lang,
            f"trend_months must be 1 to {constants.MAX_TREND_MONTHS}.",
            f"trend_months doit aller de 1 à {constants.MAX_TREND_MONTHS}.",
        )
    not_official = pick(
        lang,
        "A MapleStats estimate for information, not a Statistics Canada figure; quote the "
        "official rate with it.",
        "Une estimation de MapleStats à titre informatif, et non un chiffre de Statistique "
        "Canada ; citez le taux officiel avec elle.",
    )
    notes = [not_official]
    citations: list[str] = []
    if spending is not None:
        amounts = check_spending(spending, lang)
        prices = await load_prices(lang)
        now = prices.months[-1]
        basket = compute.quantities(amounts, {k: prices.indexes[k][now] for k in amounts})
        who = pick(lang, "The spending given", "Les dépenses fournies")
        when = pick(lang, "of the latest month", "du dernier mois")
        not_entered = [c.key for c in constants.CATEGORIES if c.key not in amounts]
        if amounts.get("mortgage_interest"):
            notes.append(
                pick(
                    lang,
                    "mortgage_interest must be the interest only: the part of a payment that "
                    "repays the loan is not in the CPI.",
                    "mortgage_interest ne doit contenir que les intérêts : la part d'un paiement "
                    "qui rembourse le prêt n'est pas dans l'IPC.",
                )
            )
    else:
        kind = household or "all"
        prices, survey = await asyncio.gather(load_prices(lang), load_survey(lang))
        weights, weights_citation = await load_weights(survey.year, lang)
        amounts, share, unpublished = household_amounts(survey, weights, kind, lang)
        base = {k: compute.year_average(i, survey.year) for k, i in prices.indexes.items()}
        priced = {k: v for k, v in base.items() if v is not None}
        if len(priced) < len(base):
            raise _changed(f"no {survey.year} prices", f"aucun prix de {survey.year}", lang)
        basket = compute.quantities(amounts, priced)
        now = prices.months[-1]
        who = constants.HOUSEHOLDS[kind][lang]
        when = pick(lang, f"of {survey.year}", f"de {survey.year}")
        not_entered = unpublished
        citations = [survey.citation, weights_citation]
        notes += [
            pick(
                lang,
                f"What these households bought in {survey.year} is held fixed, and every kind "
                "of household is assumed to face the same prices.",
                f"Les achats de ces ménages en {survey.year} sont tenus constants, et tous les "
                "types de ménage sont supposés faire face aux mêmes prix.",
            ),
            pick(
                lang,
                "For all households the same method was "
                f"{constants.CHECKED_MEAN_GAP} points from the official CPI on average and "
                f"{constants.CHECKED_MAX_GAP} at most from January 2023 to November 2026: do "
                "not read smaller gaps between groups.",
                "Pour tous les ménages, la même méthode s'écartait de l'IPC officiel de "
                f"{constants.CHECKED_MEAN_GAP} point en moyenne et de "
                f"{constants.CHECKED_MAX_GAP} au plus de janvier 2023 à novembre 2026 : "
                "n'interprétez pas des écarts plus petits entre groupes.",
            ),
            pick(
                lang,
                "Left out, as the CPI does: mortgage principal, income tax, savings and "
                "pension contributions, gifts. Also left out: second homes, health insurance "
                "premiums, games of chance.",
                "Exclus, comme dans l'IPC : capital hypothécaire, impôt sur le revenu, épargne "
                "et cotisations de retraite, dons. Aussi exclus : résidences secondaires, primes "
                "d'assurance maladie, jeux de hasard.",
            ),
        ]
        if kind in ("all", "owner_with_mortgage"):
            notes.append(
                pick(
                    lang,
                    f"The survey gives the whole mortgage payment; {share * 100:.0f}% of it is "
                    "counted as interest, estimated from the CPI basket weights. This is the "
                    "weakest assumption.",
                    "L'enquête donne le paiement hypothécaire entier ; "
                    f"{share * 100:.0f} % en est compté comme intérêts, d'après les pondérations "
                    "du panier de l'IPC. C'est l'hypothèse la plus fragile.",
                )
            )
    shown = prices.months[-trend_months:]
    official = {
        m: (prices.official[m] / prices.official[compute.year_before(m)] - 1) * 100 for m in shown
    }
    trend = [
        TrendPoint(
            period=m,
            estimate_percent=round(compute.rate(basket, prices.indexes, m), 3),
            official_percent=round(official[m], 3),
        )
        for m in shown
    ]
    ago = compute.year_before(now)
    added = compute.contributions(basket, prices.indexes, now)
    total = compute.cost(basket, prices.indexes, now)
    categories = []
    for category in constants.CATEGORIES:
        if category.key not in basket:
            continue
        index = prices.indexes[category.key]
        value = basket[category.key] * index[now]
        categories.append(
            CategoryResult(
                category=category.key,
                label=pick(lang, category.en, category.fr),
                share_percent=round(value / total * 100, 2),
                amount=round(value, 2),
                change_percent=round((index[now] / index[ago] - 1) * 100, 2),
                contribution_points=round(added[category.key], 3),
                index_year_ago=index[ago],
                index_latest=index[now],
                vector_id=prices.vectors[category.key],
            )
        )
    estimate = compute.rate(basket, prices.indexes, now)
    gap = estimate - official[now]
    # A survey basket is only as good as its check; typed spending only rounds.
    margin = 0.1 if spending is not None else constants.CHECKED_MAX_GAP
    return PersonalInflation(
        period=now,
        year_ago=ago,
        who=who,
        estimate_percent=round(estimate, 3),
        official_percent=round(official[now], 3),
        difference_points=round(gap, 3),
        reading="about_the_same" if abs(gap) < margin else "higher" if gap > 0 else "lower",
        categories=categories,
        trend=trend,
        not_entered=not_entered,
        formula=pick(lang, _FORMULA_EN, _FORMULA_FR).format(when=when),
        notes=notes,
        citations=[c for c in (prices.citation, *citations) if c],
        provenance=make_provenance(
            source="statcan-wds",
            url="https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1810000401",
            cached=prices.cached,
            schema_name="cpi.PersonalInflation",
            coverage=pick(
                lang,
                "Canada. Computed by MapleStats from Statistics Canada tables.",
                "Canada. Calculé par MapleStats à partir de tableaux de Statistique Canada.",
            ),
            lang=lang,
        ),
    )
