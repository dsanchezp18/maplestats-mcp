"""Canned bilingual labels for error messages and shared prompt text.

Not a replacement for gettext, just a flat dict — tool bodies carry
their own EN/FR text directly via a `lang: Literal["en", "fr"]`
parameter; this module is for the shared, reused strings: the typed
error templates (raised through envelope.raise_error/raise_typed), the
provenance phrases make_provenance adds, and any templates a module
registers for itself with register().
"""

from __future__ import annotations

import re
from contextvars import ContextVar, Token
from typing import Any

LABELS: dict[str, dict[str, str]] = {
    "error.invalid_input": {
        "en": "Invalid input: {detail}",
        "fr": "Entrée invalide : {detail}",
    },
    "error.not_found": {
        "en": "No match found: {detail}",
        "fr": "Aucune correspondance trouvée : {detail}",
    },
    "error.upstream_error": {
        "en": "The upstream source returned something unexpected: {detail}",
        "fr": "La source amont a renvoyé une réponse inattendue : {detail}",
    },
    "error.upstream_unavailable": {
        "en": "The upstream source is temporarily unreachable: {detail}",
        "fr": "La source amont est temporairement inaccessible : {detail}",
    },
    "error.data_locked": {
        "en": "StatCan data are locked for its daily update (data return at 8:30am ET): {detail}",
        "fr": "Les données de Statistique Canada sont verrouillées pour leur mise à jour quotidienne (retour à 8 h 30, HE) : {detail}",
    },
    "provenance.reproduce": {
        # Repeated in every result, so kept short; SERVER_INSTRUCTIONS says what
        # reproduce_code returns (R, Python, Stata, Julia, SAS, SPSS, MATLAB, Power Query).
        "en": "For scripts, call reproduce_code with this tool's name and arguments.",
        "fr": (
            "Pour obtenir des scripts, appelez reproduce_code avec le nom de cet outil et ses "
            "arguments."
        ),
    },
    # The licence's name, link and the attribution it asks for. Its rule that adapted
    # data must not be presented as endorsed by the publisher, common to the open
    # licences here, is stated once in SERVER_INSTRUCTIONS rather than in every result.
    "provenance.statcan_licence": {
        "en": (
            "Statistics Canada Open Licence (https://www.statcan.gc.ca/en/reference/licence). "
            "Attribution: 'Source: Statistics Canada.'"
        ),
        "fr": (
            "Licence ouverte de Statistique Canada "
            "(https://www.statcan.gc.ca/fr/reference/licence). "
            "Attribution : « Source : Statistique Canada. »"
        ),
    },
}

# The template key for each typed error, so a module can raise with only a
# detail and a language (envelope.raise_typed). Keyed by class name to keep
# this module free of imports from errors.py.
ERROR_KEYS: dict[str, str] = {
    "InvalidInput": "error.invalid_input",
    "NotFound": "error.not_found",
    "UpstreamError": "error.upstream_error",
    "UpstreamUnavailable": "error.upstream_unavailable",
    "DataLocked": "error.data_locked",
}


def error_key(exc_cls: type[BaseException]) -> str:
    """The template key of `exc_cls` or of the nearest typed error it subclasses."""
    return next(ERROR_KEYS[c.__name__] for c in exc_cls.__mro__ if c.__name__ in ERROR_KEYS)


def normalize_lang(lang: str | None) -> str:
    """'fr' for any French tag ('fr', 'fr-CA', 'FR'), else 'en'."""
    return "fr" if (lang or "").strip().lower().startswith("fr") else "en"


# The language of the tool call being run, set by
# validation.CallLanguageMiddleware from the call's `lang` argument. Shared
# helpers deep in a client (a file download, a ZIP read, a WFS query) raise
# errors without a `lang` parameter of their own; they read this instead, so
# a French call gets French errors without threading `lang` through every
# client function. Outside a tool call it is "en", so English is unchanged.
_CALL_LANG: ContextVar[str] = ContextVar("maplestats_call_lang", default="en")


def call_lang() -> str:
    """'fr' while a tool called with lang="fr" runs, else 'en'."""
    return _CALL_LANG.get()


def set_call_lang(lang: str | None) -> Token[str]:
    """Set the call's language; pass the token to reset_call_lang() afterwards."""
    return _CALL_LANG.set(normalize_lang(lang))


def reset_call_lang(token: Token[str]) -> None:
    _CALL_LANG.reset(token)


NBSP = " "
# French puts a space before : ; ? ! % and » and after «; the space must not
# break. Only a space already there is changed, so URLs ("https://", "?q=")
# and English text are left as they are, and running it twice changes nothing.
_FRENCH_SPACE_BEFORE = re.compile(r" ([:;?!%»])")
_FRENCH_SPACE_AFTER = re.compile(r"« ")


def french_spacing(text: str) -> str:
    """French text with no-break spaces before : ; ? ! % » and after «."""
    text = _FRENCH_SPACE_BEFORE.sub(NBSP + r"\1", text)
    return _FRENCH_SPACE_AFTER.sub("«" + NBSP, text)


# Text a module writes in French sometimes has no space at all before ; ? ! or
# after a number before % ("heures; le", "12%"). Outside URLs, a mark that
# ends a word and is followed by a space or the end of the text gets one, so
# "?q=", "http://" and "%20" are never touched.
_URL = re.compile(r"https?://\S+")
_MISSING_BEFORE = re.compile(r"(?<=[\w)\]»'\"])([;?!]+)(?=\s|$)")
_MISSING_PERCENT = re.compile(r"(?<=\d)%(?=\s|$|[.,;)])")


def french_text(text: str) -> str:
    """french_spacing, plus the no-break space a French mark is missing entirely."""
    parts, pos = [], 0
    for match in _URL.finditer(text):
        parts.append(_space_missing(text[pos : match.start()]))
        parts.append(match.group(0))
        pos = match.end()
    parts.append(_space_missing(text[pos:]))
    return french_spacing("".join(parts))


def _space_missing(text: str) -> str:
    text = _MISSING_BEFORE.sub(lambda m: " " + m.group(1), text)
    return _MISSING_PERCENT.sub(" %", text)


def fr_number(value: float, decimals: int = 0) -> str:
    """1 234 567, or 1 234,50 with `decimals`: no-break thousands spaces, decimal comma."""
    return f"{value:,.{decimals}f}".replace(",", NBSP).replace(".", ",")


def pick(lang: str | None, en: str, fr: str) -> str:
    """`en` as written, or `fr` with French spacing (french_text) when `lang` is French.

    For the text a module writes itself (notes, provenance freshness,
    coverage and limits, field descriptions), so the English output stays
    exactly as it was.
    """
    return french_text(fr) if normalize_lang(lang) == "fr" else en


def t(key: str, lang: str = "en", **kwargs: Any) -> str:
    """The `lang` text for `key`, formatted; English when no French exists.

    An unknown key is returned as is, so a module can pass a literal
    message where a template is expected. French text gets no-break
    spaces before its punctuation (french_spacing).
    """
    entry = LABELS.get(key)
    if entry is None:
        return key
    lang = normalize_lang(lang)
    template = entry.get(lang, entry.get("en", key))
    text = template.format(**kwargs)
    return french_spacing(text) if lang == "fr" and "fr" in entry else text


def register(labels: dict[str, dict[str, str]]) -> None:
    """Add a module's own bilingual templates, e.g. {"cmhc.no_rows": {"en": ..., "fr": ...}}.

    Keys should start with the module's name. Re-registering a key with the
    same text is allowed (module reloads in tests); different text is an
    error, because two modules would otherwise overwrite each other.
    """
    for key, entry in labels.items():
        if "en" not in entry:
            raise ValueError(f"i18n label {key!r} has no English text.")
        existing = LABELS.get(key)
        if existing is not None and existing != entry:
            raise ValueError(f"i18n label {key!r} is already registered with other text.")
        LABELS[key] = dict(entry)
