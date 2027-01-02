"""Build a multi-source plan for a plain-language question.

No network: the plan comes from the curated topic and place maps in
topics.py and places.py. search_tools finds one tool by keywords; this
finds the several sources a question needs and says how they fit.
"""

from __future__ import annotations

import re
import unicodedata
from functools import cache

from maplestats_mcp import config, gis_profile
from maplestats_mcp.catalogue import tool_enabled
from maplestats_mcp.modules.planner import blocked, calls, cues
from maplestats_mcp.modules.planner.places import (
    CITIES,
    CITY_PROVINCES,
    CITY_SHADOWS,
    DOTTED_CODES,
    PROVINCE_ALIASES,
    PROVINCE_CODES,
    PROVINCES,
    SHARED_CITY_NAMES,
)
from maplestats_mcp.modules.planner.schemas import (
    MoreTopic,
    PlaceMatch,
    QueryPlan,
    StepOut,
    TopicMatch,
)
from maplestats_mcp.modules.planner.topics import (
    COUNTRY_COMPARISON,
    CROSS_BORDER_TERMS,
    CROSS_BORDER_TOPICS,
    FALLBACK_STEPS,
    FOREIGN_CODES,
    FOREIGN_PLACES,
    FOREIGN_SHADOWS,
    STARTS_TERMS,
    TOPICS,
    UK_COVERED_TERMS,
    UK_PLACES,
    US_COVERED_TERMS,
    US_PLACES,
    WAGES_BY_EDUCATION_COVERS,
    PlanStep,
    Topic,
)
from maplestats_mcp.modules.planner.topics_fr import (
    GUIDANCE_FR,
    LIMITS_FR,
    out_of_scope_fr,
    to_french,
)
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import InvalidInput
from maplestats_mcp.shared.fitness import notes_for, short_notes
from maplestats_mcp.shared.i18n import normalize_lang

_MAX_TOPICS = 4
_GUIDANCE = (
    (
        "Run the steps in order; fetch the values (a table number is not an answer), asking for "
        "latest periods (latest_n, recent), not a date range, and report each reference period."
    ),
    (
        "Align geography, period (calendar or fiscal, month or quarter) and units before "
        "combining, cite each source, and do not merge sources into one series."
    ),
    "A step that finds nothing: search_tools with its purpose.",
    (
        "check_answer re-reads the StatCan and Bank of Canada figures you will cite; for a "
        "ratio, ranking, growth rate, count of rate changes or constant dollars use "
        "calc_summary, calc_ratio, calc_rank, calc_cagr, calc_count_changes or calc_deflate."
    ),
)
# A step whose purpose names the place asked about ("Alberta fires...") moves
# ahead of national steps; "BC" is how purposes name British Columbia.
_PLACE_WORDS = {"British Columbia": ("British Columbia", "BC ")}

# Tools that serve one city's portal, and the places a question must name for them
# to belong in its plan (the city or its province). An Edmonton and Calgary rent
# question was planned with RentSafeTO and Toronto's short-term rentals, and an
# Ottawa restaurant question started with Toronto's DineSafe (2026-11-15, issue
# #265). A question that names no place keeps them.
_CITY_TOOLS = {
    "toronto_": ("Toronto", "Ontario"),
    "calgary_": ("Calgary", "Alberta"),
    "eps_": ("Edmonton", "Alberta"),
    "ets_": ("Edmonton", "Alberta"),
    "epcor_": ("Edmonton", "Alberta"),
    "opendatasoft_vancouver_": ("Vancouver", "British Columbia"),
}

# Tools that serve one province only, and the province a question must name, or name
# a city of, for them to belong in its plan: "transit alerts in Calgary" listed BC
# Transit and DriveBC (2026-11-15, issue #275). Unlike a city tool above, one of
# these is dropped only when every place the question names has a known province
# and none is theirs; a place whose province is unknown keeps them.
_PROVINCE_TOOLS = {
    "bc_transit_": "British Columbia",
    "drivebc_": "British Columbia",
    "bc_env_": "British Columbia",
    "bc_lobbyists_": "British Columbia",
    "ab_wildfire_": "Alberta",
    "aer_": "Alberta",
    "bcer_": "British Columbia",
    "bcgw_": "British Columbia",
    "oeb_": "Ontario",
    "electricity_ontario_": "Ontario",
    "electricity_quebec_": "Quebec",
    "electricity_alberta_": "Alberta",
}
_PROVINCE_LABELS = frozenset(label for label, _ in PROVINCES.values())

# A dotted abbreviation as typed: two to four capitals, each followed by a dot and
# optionally a hyphen ("B.C.", "N.W.T.", "C.-B.", "Î.-P.-É.", "T.N.-O.").
_DOTTED = re.compile(r"(?<![\w.])(?:[A-ZÀ-ÖØ-Þ]\.-?){2,4}")


def _normalize(text: str) -> str:
    # Map the characters the ASCII step would drop: a typographic apostrophe
    # ("compte d’épargne") must read as "'", and "œufs" as "oeufs".
    # The dashes a word processor types (non-breaking hyphen, figure, en and em dash) must read
    # as "-" like the hyphen: the ASCII step would delete them and glue the words together,
    # so "Terre-Neuve-et-Labrador" typed with U+2011 would name no place.
    for char, plain in (
        *(("’", "'"), ("‘", "'"), ("œ", "oe"), ("Œ", "oe"), ("æ", "ae")),
        *((dash, "-") for dash in "\u2010\u2011\u2012\u2013\u2014"),
    ):
        text = text.replace(char, plain)
    stripped = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9'\- ]", " ", stripped.lower()).split())


def _word_forms(word: str) -> str:
    # A word and its plurals: English "-s", "-es" and "-y" to "-ies"; French "-s", "-al" to
    # "-aux" ("tribal", "tribaux") and "-au", "-eau", "-eu", "-ou" to "-x" ("tableaux",
    # "lieux", "bijoux"). Accents are already gone, so "federal" is also "federaux".
    if word.endswith("y") and not word.endswith(("ay", "ey", "oy", "uy")):
        return rf"{re.escape(word[:-1])}(?:y|ies)"
    if word.endswith("al"):
        return rf"{re.escape(word[:-2])}(?:al(?:s|es)?|aux)"
    if word.endswith(("au", "eu", "ou")):
        return rf"{re.escape(word)}(?:s|es|x)?"
    return rf"{re.escape(word)}(?:s|es)?"


@cache
def _pattern(term: str) -> re.Pattern[str]:
    # A term is a whole word or phrase, and each of its words may be plural: French
    # pluralises the first word and the adjective too ("tremblements de terre", "conseils
    # tribaux"), and "car" never meets "career". The words of a phrase are joined by a space
    # or a hyphen, whichever the term was written with: "work from home" meets
    # "work-from-home" and "nord-americain" meets "nord americain". A trailing "*" marks a
    # stem on the last word ("affordab*"). The left edge allows an apostrophe or hyphen, so
    # French elisions ("l'influenza", "d'oeufs") still meet "influenza" and "oeuf".
    if term.endswith("*"):
        *words, stem = _words(term[:-1])
        body = "[ -]".join([*(_word_forms(word) for word in words), re.escape(stem)])
        return re.compile(rf"(?<![a-z0-9]){body}")
    body = "[ -]".join(_word_forms(word) for word in _words(term))
    return re.compile(rf"(?<![a-z0-9]){body}(?![a-z0-9])")


def _words(term: str) -> list[str]:
    return [word for word in re.split(r"[ -]+", term) if word]


def _matches(term: str, text: str) -> bool:
    return _pattern(term).search(text) is not None


def _pattern_hits(topic: Topic, text: str) -> list[str]:
    # A pattern's named groups hold the word it was looking for, which is what the
    # plan reports ("reconcile", not "reconcile my workbook of 300 vector").
    hits = []
    for pattern in topic.patterns:
        found = re.search(pattern, text)
        if found:
            hits.append(next((group for group in found.groupdict().values() if group), found[0]))
    return hits


def _blank(text: str, phrases: tuple[str, ...]) -> str:
    for phrase in phrases:
        text = _pattern(phrase).sub(" | ", text)
    return text


def _for_named_province(topic: Topic, labels: list[str]) -> bool:
    """Whether every step of the topic serves only some places, the question's among them."""
    return bool(labels) and all(
        step.places and _serves(step.places, labels) for step in topic.steps
    )


def _place_score(step: PlanStep, labels: list[str]) -> int:
    for label in labels:
        for word in _PLACE_WORDS.get(label, (label,)):
            if word in step.purpose:
                return 1
    return 0


def _ordered(topic: Topic, text: str, labels: list[str], french: bool = False) -> list[StepOut]:
    # Steps the question's own words point at come first (an earthquake
    # question starts with the earthquake tool), then steps for the place it
    # names; the sort is stable, so a chain of steps keeps its order.
    def score(step: PlanStep) -> int:
        term_hit = any(_matches(term, text) for term in step.terms) or any(
            re.search(pattern, text) for pattern in step.patterns
        )
        return 2 * term_hit + _place_score(step, labels)

    steps = sorted(topic.steps, key=score, reverse=True)
    relevant = [step for step in steps if _available(step) and _for_places(step, labels)]
    # A topic never loses all its steps to the side-trip cues.
    # A topic step may name `cues` too (a vacancy step for a vacancy question); like a place's
    # side source, it stays only when the question uses one.
    lean = [step for step in relevant if _side_trip_cued(step, text) and _place_cued(step, text)]
    starts = any(_matches(term, text) for term in STARTS_TERMS)
    level = None
    if starts:
        kinds = {"Province" if label in _PROVINCE_LABELS else "CMA" for label in labels}
        level = "CMA" if "CMA" in kinds else "Province" if kinds else "Country"
    adjusted = re.search(_ANNUAL_RATE, text) is not None
    return [
        StepOut(
            tool=step.tool,
            purpose=step.purpose,
            call=calls.call_for(
                step, calls.cmhc_values(step.tool, french, starts_level=level, adjusted=adjusted)
            ),
        )
        for step in lean or relevant
    ]


# "Seasonally adjusted annual rate", in either language: CMHC's Starts (SAAR) table.
_ANNUAL_RATE = r"\b(?:saar|dda|annual(?:ized)? rates?|annualized|taux annuels?)\b"


def _step_out(step: PlanStep) -> StepOut:
    return StepOut(tool=step.tool, purpose=step.purpose, call=calls.call_for(step))


def _for_places(step: PlanStep, labels: list[str]) -> bool:
    """False for a step that serves other places or provinces than the ones the question names.

    A question that names no place keeps every step but the one-province dashboards
    (cues.PROVINCE_ONLY_TOOLS), which are for a question about that province.
    """
    for prefix, province in cues.PROVINCE_ONLY_TOOLS.items():
        if step.tool.startswith(prefix):
            return province in {_province_of(label) for label in labels}
    if not labels:
        return True
    if step.places and not _serves(step.places, labels):
        return False
    if step.national and not any(label in _PROVINCE_LABELS for label in labels):
        return False
    for prefix, places in _CITY_TOOLS.items():
        if step.tool.startswith(prefix):
            return any(label in places for label in labels)
    for prefix, province in _PROVINCE_TOOLS.items():
        if step.tool.startswith(prefix):
            provinces = {_province_of(label) for label in labels}
            return None in provinces or province in provinces
    return True


def _serves(places: tuple[str, ...], labels: list[str]) -> bool:
    """Whether a step that reads data for `places` answers a question naming `labels`.

    A place the step lists answers itself. A province it lists (a province-wide table)
    answers a question about any city of that province; a province named answers a step
    for a city of it. A question about Ottawa is not answered by a step for Toronto.
    """
    for label in labels:
        province = _province_of(label)
        if label in places:
            return True
        if label not in _PROVINCE_LABELS and province in places:
            return True
        if label in _PROVINCE_LABELS and any(CITY_PROVINCES.get(p) == label for p in places):
            return True
    return False


def _side_trip_cued(step: PlanStep, text: str) -> bool:
    """False for a source most questions do not need, when the question does not ask for it.

    The cues are the step's own terms and patterns plus cues.SIDE_TRIPS' words, so a step
    that names its own cues keeps them (the census archive's "2011", the boundary maps'
    "boundaries").
    """
    side_trip = next(
        (words for prefix, words in cues.SIDE_TRIPS.items() if step.tool.startswith(prefix)), None
    )
    if side_trip is None or not (side_trip or step.terms or step.patterns):
        return True
    return any(_matches(term, text) for term in (*side_trip, *step.terms)) or any(
        re.search(pattern, text) for pattern in step.patterns
    )


def _place_cued(step: PlanStep, text: str) -> bool:
    """False for a side source (Edmonton Transit, the job-vacancy tables) the question does not touch."""
    return not step.cues or any(_matches(term, text) for term in step.cues)


def _province_of(label: str) -> str | None:
    """The province a place label is in; None when it is not known."""
    if label in _PROVINCE_LABELS:
        return label
    return CITY_PROVINCES.get(label)


def _available(step: PlanStep) -> bool:
    """False for a tool a setting has switched off on this server (statcan_pumf_tabulate on
    the Render backup, the PURE geospatial class under MAPLE_GIS=0), so a plan never sends
    the model to a tool call_tool will refuse. Every step kind comes through here: a topic's
    (`_ordered`), a place's and the fallback's (`_steps`)."""
    return tool_enabled(step.tool)


def _without_hidden_names(plan_out: QueryPlan) -> QueryPlan:
    """Under MAPLE_GIS=0, cut the words that point at a hidden tool.

    A step already went with its tool. What is left is prose written when the tool
    existed: a caveat that says to use it, a "(from nrcan_geo_locate)" in a purpose. It runs
    after the French is chosen, so a French plan loses the same words as an English one.
    """

    def steps(items: list[StepOut]) -> list[StepOut]:
        return [
            step.model_copy(update={"purpose": gis_profile.without_pointers(step.purpose)})
            for step in items
        ]

    for topic in plan_out.topics:
        topic.steps = steps(topic.steps)
        topic.caveats = [c for c in topic.caveats if not gis_profile.names_hidden_tool(c)]
    for place in plan_out.places:
        place.steps = steps(place.steps)
    plan_out.fallback_steps = steps(plan_out.fallback_steps)
    return plan_out


def _steps(steps: tuple[PlanStep, ...], text: str = "", topical: bool = False) -> list[StepOut]:
    """A place's or the fallback's steps; once a topic matched, only those the question touches."""
    return [
        _step_out(step)
        for step in steps
        if _available(step) and (not topical or _place_cued(step, text))
    ]


def _place_words(text: str) -> str:
    """The normalized question with an apostrophe and a hyphen read as a space.

    A French elision ("l'Alberta", "d'Edmonton", "qu'Edmonton"), an English possessive
    ("Alberta's") and the official hyphenated names ("Terre-Neuve-et-Labrador",
    "Colombie-Britannique") would otherwise make one word of a place and its article,
    and a place written with dots ("C.-B.", "T.N.-O.") one word of its letters.
    """
    return " ".join(text.replace("'", " ").replace("-", " ").split())


def _named(key: str, words: str) -> bool:
    """Whether the place key is in `words` (see _place_words) as whole words.

    A key's own hyphens read as spaces, so "trois-rivieres" meets "Trois Rivieres" and
    "Trois-Rivières" alike; a short key ("bc") never meets the inside of another word.
    """
    return f" {key.replace('-', ' ')} " in f" {words} "


def _dotted_codes(question: str) -> set[str]:
    """The capitals of every dotted abbreviation in the question, as typed, hyphens kept.

    "C.-B." is "C-B" and "N.-É." is "N-É": the accent stays, because "N.-E." is nord-est and
    only the accented form is Nova Scotia (places.DOTTED_CODES lists both spellings it accepts).
    """
    found = _DOTTED.findall(unicodedata.normalize("NFC", question))
    return {abbreviation.replace(".", "").strip("-") for abbreviation in found}


# "à Québec" is the city and "au Québec" the province. The accent on "à" is required: "a Quebec
# company" is English. "RMR de Québec" and "région (métropolitaine) de Québec" are the city too.
_CITY_OF_QUEBEC = re.compile(
    r"(?<!\w)(?:à|(?:rmr|r[ée]gion(?: m[ée]tropolitaine)?|agglom[ée]ration) de)\s+qu[ée]bec(?!\w)",
    re.IGNORECASE,
)


def _places(
    question: str, text: str, foreign: str | None = None, topical: bool = False
) -> list[PlaceMatch]:
    # French settles the city by its preposition, which the normalized text has lost.
    if _CITY_OF_QUEBEC.search(question):
        words = _place_words(_normalize(_CITY_OF_QUEBEC.sub(" Quebec City", question)))
    else:
        words = _place_words(text)
    places: list[PlaceMatch] = []
    seen: set[str] = set()
    for alias, (label, steps) in CITIES.items():
        if foreign and alias in SHARED_CITY_NAMES:
            continue
        city_words = _blank(words, CITY_SHADOWS.get(alias, ()))
        if _named(alias, city_words) and label not in seen:
            seen.add(label)
            places.append(PlaceMatch(place=label, kind="city", steps=_steps(steps, text, topical)))
    # "Quebec" alone is the province; "Quebec City" was taken as the city above.
    words = _blank(words, ("quebec city", "ville de quebec"))
    province_keys = {key for key in PROVINCES if _named(key, words)}
    province_keys |= {target for alias, target in PROVINCE_ALIASES.items() if _named(alias, words)}
    # Codes count only in capitals as typed: "QC" and "NL", not French "nu". Dotted
    # forms ("B.C.", "N.B.", and the French "C.-B.", "N.-É.", "T.N.-O.") are the same codes:
    # in a data question "N.B." is New Brunswick far more often than a Latin nota bene.
    capitals = set(re.findall(r"\b[A-Z]{2}\b", question.replace(".", "")))
    province_keys |= {target for code, target in PROVINCE_CODES.items() if code in capitals}
    dotted = _dotted_codes(question)
    province_keys |= {target for code, target in DOTTED_CODES.items() if code in dotted}
    for key in sorted(province_keys):
        label, steps = PROVINCES[key]
        places.append(PlaceMatch(place=label, kind="province", steps=_steps(steps, text, topical)))
    return places


def places_named(question: str) -> list[PlaceMatch]:
    """The Canadian provinces and cities a question names (check_answer reads them)."""
    text = _normalize(question)
    return _places(question, text, _foreign_place(question, text))


def normalize(text: str) -> str:
    """Lower case, accents and punctuation stripped, as the planner matches text."""
    return _normalize(text)


def _foreign_place(question: str, text: str) -> str | None:
    # "North American" (the industry classification, the trade area) includes Canada.
    text = _blank(text, FOREIGN_SHADOWS)
    for place in FOREIGN_PLACES:
        if _matches(place, text):
            # "UK" keeps its capitals in the note, as FOREIGN_CODES writes it.
            return "UK" if place == "uk" else place.rstrip("*")
    capitals = set(re.findall(r"\b[A-Z]{2,3}\b", question.replace(".", "")))
    return next((code for code in FOREIGN_CODES if code in capitals), None)


def _french(plan_out: QueryPlan) -> QueryPlan:
    # Translate after planning: step order and place scoring read the English
    # purposes, so the plan is the same in both languages, only worded in French.
    def steps(items: list[StepOut]) -> list[StepOut]:
        return [
            step.model_copy(
                update={
                    "purpose": to_french(step.purpose),
                    "call": calls.in_french(step.tool, step.call),
                }
            )
            for step in items
        ]

    for topic in plan_out.topics:
        topic.label = to_french(topic.label)
        topic.steps = steps(topic.steps)
        topic.caveats = [to_french(caveat) for caveat in topic.caveats]
    for more in plan_out.more_topics:
        more.label = to_french(more.label)
    for place in plan_out.places:
        place.place = to_french(place.place, place=True)
        place.steps = steps(place.steps)
    plan_out.fallback_steps = steps(plan_out.fallback_steps)
    plan_out.guidance = list(GUIDANCE_FR)
    return plan_out


def _add_fitness_notes(plan_out: QueryPlan, lang: str) -> QueryPlan:
    # The fitness-for-use notes for the tools and tables a topic's steps name go
    # after its own caveats, already in the plan's language; a table number in
    # the question itself ("36-10-0434") is fetched by the first topic's steps,
    # so its notes go there. A note shared by several topics goes on the first
    # (best-matching) one only: the same paragraph four times would bury the
    # topic caveats.
    # In their short form, as brief data results carry them: a plan is read again at
    # every later step.
    short = short_notes()
    seen: set[str] = set()
    for rank, topic in enumerate(plan_out.topics):
        calls = [(step.tool, {"purpose": step.purpose}) for step in topic.steps]
        if rank == 0:
            calls.append(("", {"question": plan_out.question}))
        for tool, arguments in calls:
            for found in notes_for(tool, arguments, lang, in_plan=True):
                note = short.get(found, found)
                if note not in seen and note not in topic.caveats:
                    topic.caveats.append(note)
                seen.add(note)
    return plan_out


# French function words that English questions do not use. A question with two
# of them, outside hyphenated place names ("Rivière-du-Loup"), is French: a
# client that sends a French question without lang='fr' still gets a French
# plan (one did, and answered in English).
_FRENCH_WORDS = frozenset(
    {
        *("le", "la", "les", "des", "du", "de", "au", "aux", "un", "une", "est", "sont"),
        *("quel", "quelle", "quels", "quelles", "combien", "dans", "pour", "depuis"),
        *("avec", "entre", "qui", "que", "qu", "et", "ou", "sur", "à"),
    }
)


def looks_french(question: str) -> bool:
    """Whether a question is written in French (two French function words)."""
    words = set()
    for token in question.lower().replace("’", "'").split():
        if "-" in token:
            continue
        for part in re.split(r"'", token):
            part = part.strip('.,;:!?()«»"')
            if part in _FRENCH_WORDS:
                words.add(part)
    return len(words) >= 2


def plan(question: str, lang: str = "en") -> QueryPlan:
    french = normalize_lang(lang) == "fr"
    if not question.strip():
        raise InvalidInput(
            "La question ne doit pas être vide." if french else "question must not be empty."
        )
    text = _normalize(question)
    foreign = _foreign_place(question, text)
    places = _places(question, text, foreign)
    labels = [place.place for place in places]

    out_of_scope = None
    border = any(_matches(term, text) for term in CROSS_BORDER_TERMS)
    uk_covered = foreign in UK_PLACES and any(_matches(term, text) for term in UK_COVERED_TERMS)
    us_covered = foreign in US_PLACES and any(_matches(term, text) for term in US_COVERED_TERMS)
    # "Permanent residents from India": people, money or measures between Canada and there.
    canadian_subject = any(
        _matches(term, text)
        for topic in TOPICS
        if topic.key in CROSS_BORDER_TOPICS
        for term in topic.terms
    )
    comparison = re.search(COUNTRY_COMPARISON, text) is not None
    crosses = border or uk_covered or us_covered or canadian_subject or comparison
    if foreign and not places and not crosses:
        out_of_scope = (
            out_of_scope_fr(foreign)
            if french
            else (
                f"The question is about {foreign}, outside Canada; plan_query plans Canadian "
                "questions only. MapleStats also has a few international tools (Eurostat, ECB, "
                "OECD, ILO, World Bank): find them with search_tools. Or name a Canadian place, "
                "or ask about trade, exchange rates or migration between Canada and that country."
            )
        )

    # A question about the United Kingdom alone ("UK inflation") puts the ONS
    # plan first; "UK" is matched as typed, so it is no topic term.
    uk_question = uk_covered and not border and not places
    # Likewise the United States alone ("US 10-year Treasury yield") puts the
    # Fed plan first.
    us_question = us_covered and not border and not places
    scored = []
    if out_of_scope is None:
        for topic in TOPICS:
            topic_text = _blank(text, topic.shadows)
            hits = [term.rstrip("*") for term in topic.terms if _matches(term, topic_text)]
            hits += _pattern_hits(topic, topic_text)
            own_country = (uk_question and topic.key == "united_kingdom") or (
                us_question and topic.key == "united_states"
            )
            if own_country and foreign not in hits:
                hits.insert(0, str(foreign))
            # A topic left with no step (each serves another province, or is a hidden tool under
            # MAPLE_GIS=0) would answer the question with nothing and hide the fallback.
            if hits and _ordered(topic, topic_text, labels):
                scored.append((len(hits), topic, hits, topic_text))
    if any(topic.key == "wages_by_education" for _, topic, _, _ in scored):
        # A topic whose every hit is a word of that question adds nothing to it.
        scored = [
            item
            for item in scored
            if item[1].key == "wages_by_education" or not set(item[2]) <= WAGES_BY_EDUCATION_COVERS
        ]
    if scored:
        # Once a topic matched, a place's side sources the question does not touch (Edmonton
        # Transit for a rent question) stay out; a question that names only a place keeps them.
        places = _places(question, text, foreign, topical=True)
    scored.sort(
        key=lambda item: (
            item[1].key == "wages_by_education",
            # A question about a release date wants the calendar before the figures.
            item[1].key == "release_dates",
            (uk_question and item[1].key == "united_kingdom")
            or (us_question and item[1].key == "united_states"),
            item[0],
            # On a tie, a province's own source comes before a federal or national one:
            # British Columbia's pay list before federal spending.
            _for_named_province(item[1], labels),
        ),
        reverse=True,
    )
    topics = [
        TopicMatch(
            topic=topic.key,
            label=topic.label,
            matched_terms=hits,
            steps=_ordered(topic, topic_text, labels, french),
            caveats=list(topic.caveats),
        )
        for _, topic, hits, topic_text in scored[:_MAX_TOPICS]
    ]

    # Named, not dropped: a question on seven subjects got four with nothing said.
    more_topics = [
        MoreTopic(
            topic=topic.key,
            label=topic.label,
            tools=list(dict.fromkeys(s.tool for s in _ordered(topic, topic_text, labels))),
        )
        for _, topic, _, topic_text in scored[_MAX_TOPICS:]
    ]

    # A step two topics share (the census income table under both "population" and
    # "income") is listed once, under the topic that ranks first: the plan is read again
    # at every later step, and the same 700 characters twice were pure cost.
    shown: set[tuple[str, str]] = set()
    for match in topics:
        fresh = [step for step in match.steps if (step.tool, step.purpose) not in shown]
        shown.update((step.tool, step.purpose) for step in fresh)
        match.steps = fresh

    result = QueryPlan(
        question=question,
        topics=topics,
        more_topics=more_topics,
        places=places,
        fallback_steps=[] if topics or out_of_scope else _steps(FALLBACK_STEPS),
        out_of_scope=out_of_scope,
        guidance=list(_GUIDANCE),
        provenance=make_provenance(
            source="maplestats-planner",
            url="docs://catalogue",
            cached=False,
            schema_name="planner.QueryPlan",
            limits=LIMITS_FR
            if french
            else "curated topic and place map; not every tool is listed, use search_tools "
            "for anything the plan does not cover",
            lang="fr" if french else "en",
        ),
    )
    planned = _add_fitness_notes(_french(result) if french else result, lang)
    # Last, once the French is chosen: a step on a StatCan path that answered with its bot
    # check lately is marked and moved behind the working route (blocked.py); a no-op while no
    # path is known to be challenged.
    planned = blocked.mark_blocked(planned, french)
    return planned if config.get_gis_enabled() else _without_hidden_names(planned)
