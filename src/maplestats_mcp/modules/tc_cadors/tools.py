"""MCP tools for Transport Canada's CADORS open files."""

from __future__ import annotations

from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp.modules.tc_cadors import client, constants
from maplestats_mcp.modules.tc_cadors.schemas import (
    OccurrenceCountResult,
    OccurrenceDetail,
    OccurrenceSearchResult,
)

Lang = Literal["en", "fr"]
OccurrenceType = Literal["accident", "incident"]


@tool
async def tc_cadors_search_occurrences(
    date_from: str | None = None,
    date_to: str | None = None,
    occurrence_type: OccurrenceType | None = None,
    province: str | None = None,
    region: str | None = None,
    aerodrome: str | None = None,
    operator: str | None = None,
    make: str | None = None,
    model: str | None = None,
    registration: str | None = None,
    event_type: str | None = None,
    category: str | None = None,
    order: Literal["newest", "oldest"] = "newest",
    limit: int = constants.LIMIT_DEFAULT,
    page: int = 1,
    lang: Lang = "en",
) -> OccurrenceSearchResult:
    """Search Transport Canada CADORS aviation occurrences (incidents and accidents).

    Use for: listing occurrences by date (YYYY-MM-DD, YYYY-MM or YYYY), province,
    Transport Canada region, aerodrome (code such as CYYZ, or name words),
    operator, aircraft make, model or registration, event type ("bird strike")
    or category; newest first by date and UTC time. Names match whole words,
    accents and case ignored; an operator named exactly ("Air Canada") leaves
    out Air Canada Rouge, a rule make and model lack. Codes and registrations
    match exactly; `matched` lists what each text filter matched. Reports are
    preliminary: "Reports contain preliminary, unsubstantiated information that
    is subject to change" / « Les rapports contiennent des informations
    préliminaires, non corroborées et susceptibles d'être modifiées ». After
    Transport Canada's daily rebuild the first call downloads what it needs
    (99 MB for a plain search, up to 270 MB) and may need a second to finish.
    Pass a number to tc_cadors_get_occurrence.
    Keywords: CADORS, aviation occurrence, aircraft incident, plane accident,
    airport, bird strike, runway incursion, airline, Transport Canada, laser.
    Mots-clés : SCRQEAC, événement d'aviation, incident aérien, accident
    d'avion, aéroport, aérodrome, impact d'oiseau, incursion sur piste,
    transporteur aérien, Transports Canada, aéronef.
    """
    return await client.search_occurrences(
        date_from=date_from,
        date_to=date_to,
        occurrence_type=occurrence_type,
        province=province,
        region=region,
        aerodrome=aerodrome,
        operator=operator,
        make=make,
        model=model,
        registration=registration,
        event_type=event_type,
        category=category,
        order=order,
        limit=limit,
        page=page,
        lang=lang,
    )


@tool
async def tc_cadors_get_occurrence(cadors_number: str, lang: Lang = "en") -> OccurrenceDetail:
    """Get one CADORS aviation occurrence with its aircraft, events and categories.

    Use for: the record behind a CADORS number from
    tc_cadors_search_occurrences (e.g. "2026Q2443"): date, UTC time, aerodrome,
    location, province, fatalities and injuries, the Transportation Safety
    Board number when one exists, each aircraft involved (registration, make,
    model, operator, phase of flight, damage) with its events, and the
    occurrence's own events and categories. `lang="fr"` gives the French
    labels Transport Canada publishes. The open files hold no narrative: the
    text of a report is only on Transport Canada's CADORS site. Reports are
    preliminary: "Reports contain preliminary, unsubstantiated information that
    is subject to change" / « Les rapports contiennent des informations
    préliminaires, non corroborées et susceptibles d'être modifiées ».
    Keywords: CADORS number, occurrence report, aircraft registration,
    operator, flight phase, damage, fatalities, injuries, TSB number, events.
    Mots-clés : numéro SCRQEAC, rapport d'événement, immatriculation,
    exploitant, phase de vol, dommages, pertes de vie, blessés, numéro du BST,
    aéronef en cause, détails de l'événement.
    """
    return await client.get_occurrence(cadors_number, lang)


@tool
async def tc_cadors_count_occurrences(
    group_by: Literal[
        "year", "month", "province", "region", "aerodrome", "event_type", "category"
    ] = "year",
    date_from: str | None = None,
    date_to: str | None = None,
    occurrence_type: OccurrenceType | None = None,
    province: str | None = None,
    region: str | None = None,
    aerodrome: str | None = None,
    operator: str | None = None,
    make: str | None = None,
    model: str | None = None,
    registration: str | None = None,
    event_type: str | None = None,
    category: str | None = None,
    limit: int = constants.GROUPS_DEFAULT,
    lang: Lang = "en",
) -> OccurrenceCountResult:
    """Count Transport Canada CADORS aviation occurrences by year, month, place or type.

    Use for: how many occurrences (distinct CADORS numbers) meet a filter,
    grouped by year, month, province, region, aerodrome, event type or
    category, e.g. bird strikes per year at CYVR, or accidents by province in
    2025. Filters are those of tc_cadors_search_occurrences. Counts come from
    the whole files; `coverage` gives the dates they span and
    `incomplete_from`, the month from which the files are essentially missing
    recent occurrences. An occurrence with several event types counts under each. Reports are
    preliminary: "Reports contain preliminary, unsubstantiated information that
    is subject to change" / « Les rapports contiennent des informations
    préliminaires, non corroborées et susceptibles d'être modifiées ». For
    investigated accident statistics the Transportation Safety Board is the
    official source.
    Keywords: aviation occurrence statistics, incidents per year, accidents by
    province, busiest airports, bird strikes, laser, trend, CADORS counts.
    Mots-clés : statistiques d'événements d'aviation, incidents par année,
    accidents par province, aéroports, impacts d'oiseaux, laser, tendance,
    dénombrement SCRQEAC, nombre d'événements.
    """
    return await client.count_occurrences(
        group_by=group_by,
        date_from=date_from,
        date_to=date_to,
        occurrence_type=occurrence_type,
        province=province,
        region=region,
        aerodrome=aerodrome,
        operator=operator,
        make=make,
        model=model,
        registration=registration,
        event_type=event_type,
        category=category,
        limit=limit,
        lang=lang,
    )
