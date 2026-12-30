"""Client for the Pesticide Product Information Database CSV extracts.

Checked live 2026-10-03 against /api/extract/{product,ingredient,mrl}
and /api/extract/product/{registration number}, with and without ?lang=fr:

1. Every extract is Windows-1252 (the Content-Type says so; "É" is 0xC9),
   CRLF, standard CSV quoting. French files have French headers and
   French labels ("Homologation complète", "En cours", "0,018" in the MRL
   values) in the same column order, so columns are read by position
   after checking the column count.
2. Quoted cells contain line breaks ("GLYPHOSATE (N.M.) (PRÉSENT SOUS
   FORME DE\nSEL ..."), and some French names start with one; whitespace
   is collapsed.
3. Active ingredients are ";"-separated. 99.8% of current products' names
   match an ingredient extract row exactly (18 of 10,054 did not that
   day). Sites of use and pests are ";"-separated and cut at exactly
   2,000 characters in 262 products.
4. The product extract has 21,795 rows: 7,791 current, the rest
   historical, including 586 "NEVER REGISTERED" placeholders and rows
   left by a 1999 database migration.
5. MRL chemical names are common names ("Glyphosate") while products list
   salts ("GLYPHOSATE (PRESENT AS POTASSIUM SALT)"), so the join drops the
   parenthesis and compares case-folded names.
6. /product/{number} returns the one-row CSV, or HTTP 404 with a JSON
   body {"clientMessage":"Record not found"} for an unknown number.
7. Re-checked 2026-11-16: the product extract (English and French, and the
   one-row /product/{number}) now has 18 columns, not 16. The two new ones
   come last: "Active ingredient concentration" and "CAS number". The first
   16 are unchanged, so they are still read by position; the extra two are
   ignored. The ingredient (4) and MRL (5) extracts are unchanged.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, NoReturn

import httpx

from maplestats_mcp.modules.pmra import constants
from maplestats_mcp.modules.pmra.schemas import (
    ActiveIngredient,
    PesticideProduct,
    PesticideProductDetail,
    PesticideProductList,
    ResidueLimit,
    ResidueLimitList,
)
from maplestats_mcp.shared import file_download
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance, raise_typed
from maplestats_mcp.shared.errors import (
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)
from maplestats_mcp.shared.executor import run_parse
from maplestats_mcp.shared.fr_typography import call_error
from maplestats_mcp.shared.i18n import fr_number, french_spacing
from maplestats_mcp.shared.limits import join_limits
from maplestats_mcp.shared.rate_limiter import get_limiter

_LIMITER = get_limiter(
    constants.RATE_LIMIT_SOURCE,
    rate=constants.RATE_LIMIT_PER_SECOND,
    capacity=constants.RATE_LIMIT_CAPACITY,
)
_REGISTRATION = re.compile(r"^\d{1,8}$")
# Summary lists cut for size; the response says so when they are.
_TOP_TYPES = 15
_TOP_CHEMICALS = 50
_DIGITS_EN = "pmra: registration_number is digits only, e.g. 31153."
_DIGITS_FR = "pmra : registration_number ne contient que des chiffres, p. ex. 31153."


def _raise(exc_cls: type[ValueError], en: str, fr: str, lang: str) -> NoReturn:
    """English as before; French in the typed template ("Entrée invalide : ...")."""
    if lang == "fr":
        raise_typed(exc_cls, fr, "fr")
    raise exc_cls(en)


def _text(en: str, fr: str, lang: str) -> str:
    """The English text, or the French one with no-break spaces."""
    return french_spacing(fr) if lang == "fr" else en


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return " ".join("".join(c for c in decomposed if not unicodedata.combining(c)).split())


def _word_forms(word: str) -> set[str]:
    """`word` with its singular and plural forms, English and French.

    -s and -es, -y and -ies ("cherry", "cherries"), -f and -fe with -ves ("leaf",
    "leaves", "knife", "knives"), and the French -x plurals: -eau, -ou and -eu take an x
    ("chou", "choux"; "poireau", "poireaux"; "cheveu", "cheveux") and -al becomes -aux
    ("animal", "animaux"). The rules are permissive on purpose (a form that is no word
    matches nothing); only the whole-word boundary keeps "oats" from "goats".
    """
    singulars = {word}
    if len(word) > 4 and word.endswith("ies"):
        singulars.add(word[:-3] + "y")
    if len(word) > 4 and word.endswith("ves"):
        singulars |= {word[:-3] + "f", word[:-3] + "fe"}
    if len(word) > 3 and word.endswith("aux"):
        singulars.add(word[:-2] + "l")
    if len(word) > 3 and word.endswith(("eaux", "oux", "eux")):
        singulars.add(word[:-1])
    if len(word) > 3 and word.endswith("es"):
        singulars.add(word[:-2])
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        singulars.add(word[:-1])
    forms = set(singulars)
    for single in singulars:
        forms |= {single + "s", single + "es"}
        if len(single) > 3 and single.endswith("y") and single[-2] not in "aeiou":
            forms.add(single[:-1] + "ies")
        if single.endswith("fe"):
            forms.add(single[:-2] + "ves")
        elif single.endswith("f"):
            forms.add(single[:-1] + "ves")
        if len(single) > 3 and single.endswith("al"):
            forms.add(single[:-2] + "aux")
        if single.endswith(("eau", "ou", "eu")):
            forms.add(single + "x")
    return forms


def _word_pattern(word: str) -> re.Pattern[str]:
    """A pattern for one folded query word as a whole word, singular or plural.

    Matching raw substrings returned the wrong food or chemical: "oats" found
    "goats", "apples" found "pineapples" and "2,4-d" found every "2,4-db" product.
    Letters and digits count as word characters (anything else, a hyphen or a
    parenthesis included, ends a word), so "2,4-d" stops at the "b" of "2,4-db"
    and still matches "2,4-d, 2-ethylhexyl ester". The singular and plural of
    one word meet (see _word_forms).
    """
    alternatives = "|".join(re.escape(f) for f in sorted(_word_forms(word), key=len, reverse=True))
    return re.compile(rf"(?<![^\W_])(?:{alternatives})(?![^\W_])")


def _word_patterns(text: str) -> list[re.Pattern[str]]:
    return [_word_pattern(word) for word in _fold(text).split()]


def _clean(text: str) -> str:
    return " ".join(text.split())


def _split(text: str) -> list[str]:
    return [part for part in (_clean(p) for p in text.split(";")) if part]


def _url(kind: str, lang: str, key: str = "") -> str:
    url = constants.EXTRACT_URL + kind + (f"/{key}" if key else "")
    return url + "?lang=fr" if lang == "fr" else url


async def _get(url: str) -> bytes:
    # Streamed under the cap: a declared Content-Length above it is refused
    # before the body is read, an undeclared one stops at the cap, and every
    # redirect hop must stay on the registry's host. Errors are typed by the
    # shared reader and follow the running call's `lang`.
    try:
        downloaded = await file_download.download(
            url,
            allow_host=lambda host: host == constants.HOST,
            limiter_for=lambda _host: _LIMITER,
            max_bytes=constants.MAX_EXTRACT_BYTES,
            context="pmra",
            timeout=180.0,
        )
    except UpstreamUnavailable as exc:
        if not isinstance(exc.__cause__, httpx.ConnectError):
            raise
        # A refused connection is not a blip, so the generic "retry in a minute" is
        # replaced by the message's own Fix (live 2026-12-30).
        raise call_error(
            UpstreamUnavailable,
            f"pmra: {constants.HOST}, Health Canada's pesticide registry host, is refusing "
            "connections, so the product database cannot be read. Fix: do not retry now; say "
            "the registry is unreachable and do not answer from memory.",
            f"pmra : {constants.HOST}, l'hôte du registre des pesticides de Santé Canada, "
            "refuse les connexions ; la base des produits ne peut pas être lue. Solution : ne "
            "réessayez pas maintenant ; dites que le registre est inaccessible et ne répondez "
            "pas de mémoire.",
        ) from exc
    return downloaded.body


# English header names of the 16 product fields the client uses, in order.
_PRODUCT_FIELDS = (
    "Registration number",
    "Product name - English",
    "Product name - French",
    "Registration Status",
    "Expiry date",
    "Marketing type",
    "Date first registered",
    "Exclusive period start date",
    "Active ingredients - English",
    "Active ingredients - French",
    "Product Type",
    "Registrant name",
    "Use Site Category",
    "Sites of Use",
    "Pests",
    "Current / Historical",
)


def parse_extract(
    body: bytes, columns: int, what: str, lang: str = "en"
) -> tuple[list[list[str]], int]:
    """Rows of an extract (header dropped), cells whitespace-collapsed, and how
    many rows were skipped because their cell count differs from the header.

    No row was malformed in any extract on 2026-10-27; the count is kept so a
    skipped row is reported in `provenance.limits`, never lost silently.
    """
    text = body.decode("cp1252", errors="replace").lstrip("﻿")
    rows = list(csv.reader(io.StringIO(text)))
    header = rows[0] if rows else []
    # Extra columns after the ones used are accepted (the product extract gained
    # two by 2026-11-16); fewer columns than expected is a layout change.
    if len(header) < columns:
        _raise(
            UpstreamError,
            f"pmra: the {what} extract has {len(header)} columns, expected at least "
            f"{columns}; its layout changed. Header: {header!r}",
            f"pmra : l'extrait {what} a {len(header)} colonnes au lieu d'au moins "
            f"{columns} ; sa structure a changé. En-tête : {header!r}",
            lang,
        )
    projection = list(range(columns))
    # The English product header names its fields, so read them by name: a column
    # inserted before Current / Historical must not shift status, ingredient or
    # registrant values. The French header text is not known here, so French (and
    # every other extract) is read by position over the leading columns.
    if (
        what == "product"
        and len(header) > columns
        and _fold(header[0]) == _fold(_PRODUCT_FIELDS[0])
    ):
        positions = {_fold(name): i for i, name in enumerate(header)}
        if not all(_fold(name) in positions for name in _PRODUCT_FIELDS):
            _raise(
                UpstreamError,
                "pmra: new product columns cannot be mapped to the 16 known fields; "
                f"header: {header!r}",
                "pmra : les nouvelles colonnes product ne correspondent pas aux 16 "
                f"champs connus ; en-tête : {header!r}",
                lang,
            )
        projection = [positions[_fold(name)] for name in _PRODUCT_FIELDS]
    kept = [[_clean(row[i]) for i in projection] for row in rows[1:] if len(row) == len(header)]
    return kept, len(rows) - 1 - len(kept)


def _skipped_note(skipped: int, what_en: str, what_fr: str, lang: str) -> str | None:
    if not skipped:
        return None
    return _text(
        f"Rows of the {what_en} extract skipped because their number of cells differs "
        f"from the header: {skipped:,}",
        f"Lignes de l'extrait {what_fr} ignorées parce que leur nombre de cellules diffère "
        f"de l'en-tête : {fr_number(skipped)}",
        lang,
    )


# ---------------------------------------------------------------- products


@dataclass(frozen=True)
class _Product:
    cells: tuple[str, ...]
    text: str  # folded names and registration number
    ingredients: str  # folded English and French active ingredients


def _is_current(value: str) -> bool:
    return _fold(value) in ("current", "en cours")


def to_product(cells: tuple[str, ...] | list[str], lang: str) -> PesticideProduct:
    name_en, name_fr = cells[1], cells[2] or None
    return PesticideProduct(
        registration_number=cells[0],
        product_name=(name_fr or name_en) if lang == "fr" else name_en,
        product_name_en=name_en,
        product_name_fr=name_fr,
        registration_status=cells[3] or None,
        current=_is_current(cells[15]),
        expiry_date=cells[4] or None,
        date_first_registered=cells[6] or None,
        marketing_type=cells[5] or None,
        product_type=cells[10] or None,
        registrant=cells[11] or None,
        active_ingredients=_split(cells[8]),
        use_site_categories=cells[12] or None,
    )


def _read_products(body: bytes, lang: str) -> tuple[list[_Product], int]:
    rows, skipped = parse_extract(body, constants.PRODUCT_COLUMNS, "product", lang)
    if len(rows) < 1000:
        _raise(
            UpstreamError,
            f"pmra: the product extract has only {len(rows)} rows.",
            f"pmra : l'extrait des produits n'a que {len(rows)} lignes.",
            lang,
        )
    products = [
        _Product(
            cells=tuple(r),
            text=_fold(f"{r[0]} {r[1]} {r[2]}"),
            ingredients=_fold(f"{r[8]} {r[9]}"),
        )
        for r in rows
    ]
    return products, skipped


async def _products(lang: str) -> tuple[tuple[list[_Product], int], bool]:
    async def fetch() -> tuple[list[_Product], int]:
        # In the parsing pool: about a second of CPU time for the 11-12 MB extract.
        return await run_parse(_read_products, await _get(_url("product", lang)), lang)

    return await cached_fetch(f"pmra:products:{lang}", constants.EXTRACT_TTL_SECONDS, fetch)


def _provenance(
    url: str,
    cached: bool,
    schema: str,
    lang: str,
    coverage: str | None = None,
    limits: str | None = None,
) -> Any:
    return make_provenance(
        source=constants.RATE_LIMIT_SOURCE,
        url=url,
        cached=cached,
        schema_name=f"pmra.{schema}",
        freshness=_text(
            "daily (the database refreshes overnight, Eastern time)",
            "quotidienne (la base de données se met à jour la nuit, heure de l'Est)",
            lang,
        ),
        coverage=coverage,
        limits=limits,
        licence=_text(constants.LICENCE, constants.LICENCE_FR, lang),
        lang=lang,
    )


async def search_products(
    query: str = "",
    *,
    registration_number: str = "",
    active_ingredient: str = "",
    registrant: str = "",
    product_type: str = "",
    status: str = "current",
    limit: int = constants.SEARCH_DEFAULT_LIMIT,
    lang: str = "en",
) -> PesticideProductList:
    """Products matching every filter given (whole words, without accents or case)."""
    if not 1 <= limit <= constants.SEARCH_MAX_LIMIT:
        _raise(
            InvalidInput,
            f"pmra: limit must be 1 to {constants.SEARCH_MAX_LIMIT}.",
            f"pmra : limit doit être compris entre 1 et {constants.SEARCH_MAX_LIMIT}.",
            lang,
        )
    if status not in ("current", "historical", "all"):
        _raise(
            InvalidInput,
            "pmra: status must be current, historical or all.",
            "pmra : status doit valoir current, historical ou all.",
            lang,
        )
    number = registration_number.strip()
    if number and not _REGISTRATION.match(number):
        _raise(InvalidInput, _DIGITS_EN, _DIGITS_FR, lang)
    if not any(s.strip() for s in (query, number, active_ingredient, registrant, product_type)):
        _raise(
            InvalidInput,
            "pmra: pass a query, registration_number, active_ingredient, registrant or "
            "product_type.",
            "pmra : donnez query, registration_number, active_ingredient, registrant ou "
            "product_type.",
            lang,
        )
    (products, skipped), cached = await _products(lang)
    words = _word_patterns(query)
    ingredient_words = _word_patterns(active_ingredient)
    wanted_registrant = _fold(registrant)
    wanted_type = _fold(product_type)
    matched = [
        p
        for p in products
        if (not number or p.cells[0] == number)
        and all(w.search(p.text) for w in words)
        and all(w.search(p.ingredients) for w in ingredient_words)
        and (not wanted_registrant or wanted_registrant in _fold(p.cells[11]))
        and (not wanted_type or wanted_type in _fold(p.cells[10]))
        and (status == "all" or (status == "current") == _is_current(p.cells[15]) or bool(number))
    ]
    counts: dict[str, int] = {}
    for p in matched:
        key = p.cells[10] or "-"
        counts[key] = counts.get(key, 0) + 1
    # Current products first, then by name.
    matched.sort(key=lambda p: (not _is_current(p.cells[15]), p.cells[1]))
    shown = [to_product(p.cells, lang) for p in matched[:limit]]
    types_note = None
    if len(counts) > _TOP_TYPES:
        types_note = _text(
            f"by_product_type lists the {_TOP_TYPES} most frequent of {len(counts)} product "
            "types among the matches",
            f"by_product_type donne les {_TOP_TYPES} types de produit les plus fréquents sur "
            f"{len(counts)} parmi les correspondances",
            lang,
        )
    return PesticideProductList(
        products=shown,
        returned_count=len(shown),
        total_matched=len(matched),
        by_product_type=dict(sorted(counts.items(), key=lambda kv: -kv[1])[:_TOP_TYPES]),
        provenance=_provenance(
            _url("product", lang),
            cached,
            "PesticideProductList",
            lang,
            _text(
                f"{len(products):,} products in the extract; status filter '{status}'",
                f"{fr_number(len(products))} produits dans l'extrait ; filtre de statut '{status}'",
                lang,
            ),
            join_limits(
                types_note,
                _skipped_note(skipped, "product", "des produits", lang),
            ),
        ),
    )


# ------------------------------------------------------ ingredients and MRLs


async def _ingredients(lang: str = "en") -> tuple[tuple[dict[str, list[str]], int], bool]:
    async def fetch() -> tuple[dict[str, list[str]], int]:
        rows, skipped = await run_parse(
            parse_extract,
            await _get(_url("ingredient", "en")),
            constants.INGREDIENT_COLUMNS,
            "ingredient",
            lang,
        )
        return {r[0]: r for r in rows if r[0]}, skipped

    return await cached_fetch("pmra:ingredients", constants.EXTRACT_TTL_SECONDS, fetch)


async def _mrls(lang: str, msg_lang: str | None = None) -> tuple[tuple[list[list[str]], int], bool]:
    """The MRL extract in `lang`; `msg_lang` (default `lang`) words any error."""
    say = msg_lang or lang

    async def fetch() -> tuple[list[list[str]], int]:
        rows, skipped = await run_parse(
            parse_extract, await _get(_url("mrl", lang)), constants.MRL_COLUMNS, "mrl", say
        )
        if len(rows) < 1000:
            _raise(
                UpstreamError,
                f"pmra: the MRL extract has only {len(rows)} rows.",
                f"pmra : l'extrait des LMR n'a que {len(rows)} lignes.",
                say,
            )
        return rows, skipped

    return await cached_fetch(f"pmra:mrl:{lang}", constants.EXTRACT_TTL_SECONDS, fetch)


def base_chemical(ingredient: str) -> str:
    """'GLYPHOSATE (PRESENT AS POTASSIUM SALT)' -> 'glyphosate', the MRL list's key."""
    return _fold(re.sub(r"\s*\(.*$", "", ingredient))


async def get_product(registration_number: str, *, lang: str = "en") -> PesticideProductDetail:
    """One product, fresh from the registry, with its ingredients joined and MRLs counted."""
    number = registration_number.strip()
    if not _REGISTRATION.match(number):
        _raise(InvalidInput, _DIGITS_EN, _DIGITS_FR, lang)
    url = _url("product", lang, number)
    rows, skipped = parse_extract(await _get(url), constants.PRODUCT_COLUMNS, "product", lang)
    if not rows and skipped:
        # The record exists but its row is malformed: an upstream fault, not "no product".
        _raise(
            UpstreamError,
            f"pmra: the record for {number} does not have the extract's {constants.PRODUCT_COLUMNS} "
            "columns; its layout changed.",
            f"pmra : la fiche {number} n'a pas les {constants.PRODUCT_COLUMNS} colonnes de "
            "l'extrait ; sa structure a changé.",
            lang,
        )
    if not rows:
        _raise(
            NotFound,
            f"pmra: no product with registration number {number}.",
            f"pmra : aucun produit avec le numéro d'homologation {number}.",
            lang,
        )
    cells = rows[0]
    (ingredients, ingredients_skipped), ingredients_cached = await _ingredients(lang)
    (mrls, mrls_skipped), mrls_cached = await _mrls("en", lang)
    mrl_counts: dict[str, int] = {}
    mrl_names: dict[str, str] = {}
    for row in mrls:
        key = _fold(row[0])
        mrl_counts[key] = mrl_counts.get(key, 0) + 1
        mrl_names.setdefault(key, row[0])
    joined: list[ActiveIngredient] = []
    # The English list is the join key in both languages (French files keep it).
    for name in _split(cells[8]):
        record = ingredients.get(name)
        base = base_chemical(name)
        joined.append(
            ActiveIngredient(
                name=name,
                name_fr=(record[1] or None) if record else None,
                cas_number=(record[3] or None) if record else None,
                under_reevaluation=(record[2].upper() in ("YES", "OUI")) if record else None,
                mrl_chemical=mrl_names.get(base),
                mrl_count=mrl_counts.get(base, 0),
            )
        )
    return PesticideProductDetail(
        product=to_product(cells, lang),
        ingredients=joined,
        sites_of_use=_split(cells[13]),
        pests=_split(cells[14]),
        lists_truncated=max(len(cells[13]), len(cells[14])) >= constants.TRUNCATED_AT,
        provenance=_provenance(
            url,
            ingredients_cached and mrls_cached,
            "PesticideProductDetail",
            lang,
            limits=join_limits(
                _skipped_note(ingredients_skipped, "ingredient", "des matières actives", lang),
                _skipped_note(mrls_skipped, "MRL", "des LMR", lang),
            ),
        ),
    )


def _ppm(text: str) -> float | None:
    try:
        return float(text.replace(",", ".").replace(" ", ""))
    except ValueError:
        return None


async def get_residue_limits(
    chemical: str = "",
    *,
    commodity: str = "",
    limit: int = constants.MRL_DEFAULT_LIMIT,
    lang: str = "en",
) -> ResidueLimitList:
    """Maximum residue limits for a pesticide, a food commodity, or both."""
    if not 1 <= limit <= constants.MRL_MAX_LIMIT:
        _raise(
            InvalidInput,
            f"pmra: limit must be 1 to {constants.MRL_MAX_LIMIT}.",
            f"pmra : limit doit être compris entre 1 et {constants.MRL_MAX_LIMIT}.",
            lang,
        )
    if not chemical.strip() and not commodity.strip():
        _raise(
            InvalidInput,
            "pmra: pass a chemical (e.g. glyphosate), a commodity, or both.",
            "pmra : donnez une substance chimique (p. ex. glyphosate), une denrée, ou les deux.",
            lang,
        )
    (rows, skipped), cached = await _mrls(lang)
    wanted_chemical = _fold(chemical)
    commodity_words = _word_patterns(commodity)
    exact = {r[0] for r in rows if _fold(r[0]) == wanted_chemical}
    matched = [
        r
        for r, folded_commodity in ((r, _fold(r[1])) for r in rows)
        if (not wanted_chemical or (r[0] in exact if exact else wanted_chemical in _fold(r[0])))
        and all(w.search(folded_commodity) for w in commodity_words)
    ]
    shown = [
        ResidueLimit(
            chemical=r[0],
            commodity=r[1],
            mrl_ppm=_ppm(r[2]),
            mrl_as_published=r[2] or None,
            comments=r[3] or None,
            established_via=r[4] or None,
        )
        for r in matched[:limit]
    ]
    chemicals = sorted({r[0] for r in matched})
    unparsed = sum(1 for limit_ in shown if limit_.mrl_as_published and limit_.mrl_ppm is None)
    return ResidueLimitList(
        limits=shown,
        returned_count=len(shown),
        total_matched=len(matched),
        chemicals=chemicals[:_TOP_CHEMICALS],
        provenance=_provenance(
            _url("mrl", lang),
            cached,
            "ResidueLimitList",
            lang,
            _text(f"{len(rows):,} MRLs", f"{fr_number(len(rows))} LMR", lang),
            join_limits(
                _text(constants.GENERAL_LIMIT, constants.GENERAL_LIMIT_FR, lang)
                if not matched
                else None,
                _text(
                    f"chemicals lists the first {_TOP_CHEMICALS} of {len(chemicals)} matched "
                    "chemicals, alphabetically",
                    f"chemicals donne les {_TOP_CHEMICALS} premières des {len(chemicals)} "
                    "substances correspondantes, par ordre alphabétique",
                    lang,
                )
                if len(chemicals) > _TOP_CHEMICALS
                else None,
                _text(
                    "Returned MRL values that are not numbers (mrl_ppm is null for them and "
                    f"mrl_as_published keeps the text): {unparsed}",
                    "Valeurs de LMR renvoyées qui ne sont pas des nombres (mrl_ppm est nul pour "
                    f"elles et mrl_as_published garde le texte) : {unparsed}",
                    lang,
                )
                if unparsed
                else None,
                _skipped_note(skipped, "MRL", "des LMR", lang),
            ),
        ),
    )
