"""HTTP client for CMHC's "Data Tables" document catalogue (www.cmhc-schl.gc.ca).

Every function wraps `shared.http.get_raw`/`api_get` through the
cmhc-dt rate limiter and either returns a typed model or raises a
`shared/errors.py` exception. The following was confirmed live this
session against https://www.cmhc-schl.gc.ca (a Sitecore Experience
Platform site, unrelated to the rest of modules/cmhc/'s HMIP legacy
ASP.NET app):

- `GET {DATA_TABLES_PATH}` -> 301-redirects to a category-overview page
  whose links confirm exactly the three categories in
  constants.KNOWN_CATEGORIES. `canadian-housing-survey-data-tables`
  only cross-links the other two categories on its own page (confirmed
  live) rather than hosting leaf tables under its own path -
  `list_tables` returns an empty list for it rather than guessing at an
  unconfirmed URL structure for wherever its tables actually live.
- `GET {DATA_TABLES_PATH}/{category}` -> an accordion-style listing
  page whose `<a href="{DATA_TABLES_PATH}/{category}/{slug}">Title</a>`
  links are every leaf table in that category (72 listed live across
  the two categories that have them: 20 for rental-market, 52 for
  household-characteristics). Two page templates exist; see
  `_parse_table_detail`.
- `GET {DATA_TABLES_PATH}/{category}/{slug}` -> one table's detail page.
  Confirmed live, all present directly in the static HTML with no JS
  execution required:
  * `<div class="pdf-landing">`'s first `<p>` is the table's
    description.
  * `#AuthorTag`/`#DocumentTag`/`#DatePublishedTag` hold author/
    document type/publish date as plain text.
  * `<input id="DataSource" value="/sitecore/content/CMHC/Sites/Main/
    Home{DATA_TABLES_PATH}/{category}/{slug}">` -- a Sitecore item
    *path* (not an opaque GUID), identical to the table's own URL -
    this is what `dataSource` means on the resolver API below.
  * `<select id="pdf_geo">`/`<select id="pdf_edition">` list every
    geography/edition option as `<option value="{SITECORE-GUID}">
    Label</option>` - neither confirmed to mark a `selected` option, so
    (standard `<select>` semantics, confirmed live) the *first* `<option>`
    in each is the default/most-recent one.
  * `<input id="document-url" value="https://assets.cmhc-schl.gc.ca/...
    .xlsx?rev=...">` -- the resolved download link for the *default*
    geography+edition, already present in the raw HTML. (A separate
    `<a id="download-periodical" href="#">` is what client-side JS
    copies this into on page load - `get_table` below reads the hidden
    input directly instead, so no JS execution is needed.)
- `GET /api/Sitecore/PubsAndReports/GetFileDetails?cityId={geoGUID}&
  edition={editionGUID}&dataSource={itemPath}&contextLanguage={lang}`
  -> `{FileName, Author, DatePublished, IdNumber, Thumbnail,
  ProductType, DocumentUrl}`. This is the real resolver API this site's
  own geography/edition dropdowns call (found via live network-request
  inspection of the rendered page, not documentation) - confirmed live
  end-to-end for a non-default edition (October 2022, returning a
  different `DocumentUrl` than the page's own default October 2023
  link). `get_download_url` below always calls this (even for the
  default geography/edition) rather than only reading the static
  `#document-url` value, for one consistent code path with richer
  metadata (Author/FileName/DatePublished) than the bare hidden input
  provides.
- Unlike the rest of modules/cmhc/, this site is a normal UTF-8-
  declared, UTF-8-encoded site (confirmed live against the raw response
  bytes) - no cp1252/latin-1 quirk here; that quirk is specific to
  HMIP's CSV export, not this Sitecore site.
- No numeric rate limit is published - see constants.py for the
  conservative default used.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from itertools import chain, islice
from typing import Any, NoReturn
from urllib.parse import unquote, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from defusedxml import DefusedXmlException, ElementTree

from maplestats_mcp.modules.cmhc.data_tables import constants
from maplestats_mcp.modules.cmhc.data_tables.schemas import (
    CmhcSheet,
    CmhcTableRows,
    DownloadLink,
    EditionOption,
    GeographyOption,
    TableDetail,
    TableList,
    TableSummary,
)
from maplestats_mcp.shared import file_download, file_tables
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance, raise_typed
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.executor import run_parse
from maplestats_mcp.shared.fr_typography import call_error
from maplestats_mcp.shared.http import api_get, get_raw
from maplestats_mcp.shared.i18n import ERROR_KEYS, french_spacing
from maplestats_mcp.shared.i18n import t as i18n_text
from maplestats_mcp.shared.rate_limiter import get_limiter

_SITEMAP_NS = "http://www.sitemaps.org/schemas/sitemap/0.9"
_XHTML_NS = "http://www.w3.org/1999/xhtml"


def _raise(exc_cls: type[ValueError], en: str, fr: str, lang: str) -> NoReturn:
    """English as before; French in the typed template ("Entrée invalide : ...")."""
    if lang == "fr":
        raise_typed(exc_cls, fr, "fr")
    raise exc_cls(en)


def _text(en: str, fr: str, lang: str) -> str:
    """The English text, or the French one with no-break spaces."""
    return french_spacing(fr) if lang == "fr" else en


def _error(exc_cls: type[ValueError], en: str, fr: str, lang: str) -> ValueError:
    """The error to raise with `from`: English as before, French in the typed template."""
    return exc_cls(i18n_text(ERROR_KEYS[exc_cls.__name__], "fr", detail=fr) if lang == "fr" else en)


def _check_lang(lang: str) -> None:
    if lang not in ("en", "fr"):
        raise InvalidInput(f"lang must be 'en' or 'fr', got {lang!r}.")


def _limiter():
    return get_limiter(
        constants.RATE_LIMIT_SOURCE,
        rate=constants.RATE_LIMIT_PER_SECOND,
        capacity=constants.RATE_LIMIT_CAPACITY,
    )


def _require(value: str, name: str, lang: str = "en") -> str:
    value = value.strip()
    if not value:
        _raise(InvalidInput, f"{name} must not be empty.", f"{name} ne doit pas être vide.", lang)
    return value


def _require_category(category: str, lang: str = "en") -> str:
    category = _require(category, "category", lang)
    english = {fr: en for en, fr in constants.FRENCH_CATEGORIES.items()}
    category = english.get(category, category)
    if category not in constants.KNOWN_CATEGORIES:
        _raise(
            InvalidInput,
            f"category must be one of {constants.KNOWN_CATEGORIES}, got {category!r}.",
            f"category doit être l'une de {constants.KNOWN_CATEGORIES} (ou son équivalent "
            f"français), reçu {category!r}.",
            lang,
        )
    return category


def _raise_for_status(exc: httpx.HTTPStatusError, context: str, lang: str = "en") -> NoReturn:
    status = exc.response.status_code
    if status == 404:
        raise _error(NotFound, f"{context}: not found.", f"{context} : introuvable.", lang) from exc
    if status == 400:
        raise _error(
            InvalidInput,
            f"{context}: rejected the request (HTTP 400).",
            f"{context} : requête refusée (HTTP 400).",
            lang,
        ) from exc
    raise _error(
        UpstreamError,
        f"{context}: upstream returned HTTP {status}.",
        f"{context} : la source a renvoyé HTTP {status}.",
        lang,
    ) from exc


def _no_answer(url: str, lang: str) -> ValueError:
    return _error(
        UpstreamUnavailable,
        f"{url} did not respond in time (already retried by shared/http.py).",
        f"{url} n'a pas répondu à temps (malgré les nouvelles tentatives).",
        lang,
    )


async def _get_html(url: str, params: dict[str, Any] | None = None, lang: str = "en") -> str:
    await _limiter().acquire()
    try:
        response = await get_raw(url, params=params)
    except httpx.HTTPStatusError as exc:
        _raise_for_status(exc, url, lang)
    except httpx.HTTPError as exc:
        raise _no_answer(url, lang) from exc
    return response.text


async def _get_json(url: str, params: dict[str, Any], lang: str = "en") -> Any:
    await _limiter().acquire()
    try:
        return await api_get(url, params=params)
    except httpx.HTTPStatusError as exc:
        _raise_for_status(exc, url, lang)
    except httpx.HTTPError as exc:
        raise _no_answer(url, lang) from exc


def _clean(text: str) -> str:
    """Collapse runs of whitespace: titles carry doubled and trailing spaces
    upstream ("Number  of Units", "Vacancy  Rates")."""
    return " ".join(text.split())


def _parse_table_list(body: str, category: str) -> list[TableSummary]:
    soup = BeautifulSoup(body, "html.parser")
    prefix = f"{constants.DATA_TABLES_PATH}/{category}/"
    seen: dict[str, TableSummary] = {}
    for anchor in soup.find_all("a", href=True):
        href = anchor.get("href")
        if not isinstance(href, str) or not href.startswith(prefix):
            continue
        title = _clean(anchor.get_text(" "))
        if not title:
            continue
        slug = href[len(prefix) :].strip("/")
        if not slug or "/" in slug:
            continue
        seen.setdefault(slug, TableSummary(category=category, slug=slug, title=title, path=href))
    return list(seen.values())


def _select_options(soup: BeautifulSoup, select_id: str) -> list[tuple[str, str]]:
    select = soup.find("select", id=select_id)
    if select is None:
        return []
    options: list[tuple[str, str]] = []
    for option in select.find_all("option"):
        value = option.get("value")
        label = _clean(option.get_text(" "))
        if isinstance(value, str) and value and label:
            options.append((value, label))
    return options


def _input_value(soup: BeautifulSoup, element_id: str) -> str | None:
    element = soup.find(id=element_id)
    if element is None:
        return None
    value = element.get("value")
    return value.strip() if isinstance(value, str) and value.strip() else None


def _text_value(soup: BeautifulSoup, element_id: str) -> str | None:
    element = soup.find(id=element_id)
    text = _clean(element.get_text(" ")) if element is not None else ""
    return text or None


def _definition_list(soup: BeautifulSoup) -> dict[str, str]:
    """The landing block's <dl>: "Author:", "Document Type:", "Date Published:"
    (French: "Auteur :", "Type de document :", "Date de publication :")."""
    pairs: dict[str, str] = {}
    for term in soup.select("div.pdf-landing dt"):
        definition = term.find_next_sibling("dd")
        if definition is not None:
            key = _clean(term.get_text(" ")).rstrip(": ").lower()
            pairs[key] = _clean(definition.get_text(" "))
    return pairs


def _alternate_url(soup: BeautifulSoup, lang: str) -> str | None:
    link = soup.find("link", attrs={"rel": "alternate", "hreflang": lang})
    href = link.get("href") if link is not None else None
    return href if isinstance(href, str) and href else None


def _parse_table_detail(body: str, category: str, slug: str, lang: str = "en") -> dict[str, Any]:
    """Read a table page. Two page templates were found live (2026-10-03):

    - edition pages (20 of 72 tables): `#DataSource`, `#pdf_geo` and
      `#pdf_edition` selects, resolved through GetFileDetails;
    - single-file report pages (52 of 72: every rural-rental, percentile-rent
      and seniors-rental table, and 43 household-characteristics tables):
      no selects, a hidden `#document-id` GUID and a "Download" link whose
      href the site's script fills from
      GetReportFileUrl?documentId=...&contextLanguage=... (found in
      cmhc-custom.js). These used to fail with "no #DataSource value".
    """
    soup = BeautifulSoup(body, "html.parser")
    title_tag = soup.find("h1")
    title = _clean(title_tag.get_text(" ")) if title_tag else ""
    if not title:
        _raise(
            NotFound,
            f"CMHC data table {category}/{slug} was not found.",
            f"tableau de données de la SCHL {category}/{slug} introuvable.",
            lang,
        )

    description_container = soup.select_one("div.pdf-landing")
    description = ""
    if description_container is not None:
        paragraph = description_container.find("p")
        if paragraph is not None:
            description = _clean(paragraph.get_text(" "))

    data_source = _input_value(soup, "DataSource")
    document_id = _input_value(soup, "document-id")
    if not data_source and not document_id:
        _raise(
            UpstreamError,
            f"CMHC data table {category}/{slug}: the page has neither a #DataSource nor a "
            "#document-id value to resolve its download with; the layout may have changed.",
            f"tableau de données de la SCHL {category}/{slug} : la page n'a ni valeur "
            "#DataSource ni valeur #document-id pour trouver son fichier ; sa structure a "
            "peut-être changé.",
            lang,
        )

    terms = _definition_list(soup)
    geographies = [
        GeographyOption(id=value, name=label) for value, label in _select_options(soup, "pdf_geo")
    ]
    editions = [
        EditionOption(id=value, label=label)
        for value, label in _select_options(soup, "pdf_edition")
    ]

    return {
        "title": title,
        "description": description,
        "data_source": data_source,
        "document_id": None if data_source else document_id,
        "author": _text_value(soup, "AuthorTag") or terms.get("author") or terms.get("auteur"),
        "document_type": _text_value(soup, "DocumentTag")
        or terms.get("document type")
        or terms.get("type de document"),
        "date_published": _text_value(soup, "DatePublishedTag")
        or terms.get("date published")
        or terms.get("date de publication"),
        "geographies": geographies,
        "editions": editions,
        "default_download_url": _input_value(soup, "document-url"),
        "french_url": _alternate_url(soup, "fr"),
    }


def _table_url(category: str, slug: str) -> str:
    return f"{constants.BASE_URL}{constants.DATA_TABLES_PATH}/{category}/{slug}"


async def _report_file_url(document_id: str, lang: str) -> str | None:
    """The single file of a report-template table, in `lang`."""

    async def fetch() -> str:
        body = await _get_json(
            constants.GET_REPORT_FILE_URL,
            {"documentId": document_id, "contextLanguage": lang},
            lang,
        )
        if not isinstance(body, str):
            # The answer is a JSON string ("" when the document has no file, which is
            # kept: constants.py). Anything else (null, an object) was turned into ""
            # and cached for 24 h, so get_download_url said "no published file" that
            # long. Raised inside fetch, it is not cached.
            _raise(
                UpstreamError,
                f"CMHC's GetReportFileUrl answered something that is not a file link for "
                f"document {document_id}; the API may have changed or the site is down.",
                f"GetReportFileUrl de la SCHL a répondu autre chose qu'un lien de fichier "
                f"pour le document {document_id} ; l'API a peut-être changé ou le site est en "
                "panne.",
                lang,
            )
        return body

    url, _ = await cached_fetch(
        f"cmhc-dt:report-file:{document_id}:{lang}", constants.CACHE_TTL_DOWNLOAD_SECONDS, fetch
    )
    return urljoin(constants.BASE_URL, url) if url else None


def _sitemap_pairs(body: str) -> dict[str, str]:
    """English data-table path -> French path, from the sitemap's hreflang alternates."""
    root = ElementTree.fromstring(body.lstrip("\N{ZERO WIDTH NO-BREAK SPACE}").encode())
    english_prefix = f"{constants.BASE_URL}/en{constants.DATA_TABLES_PATH}/"
    french_prefix = f"{constants.BASE_URL}/fr"
    pairs: dict[str, str] = {}
    for entry in root.iter(f"{{{_SITEMAP_NS}}}url"):
        alternates = {
            link.get("hreflang"): link.get("href") or ""
            for link in entry.iter(f"{{{_XHTML_NS}}}link")
        }
        english, french = alternates.get("en", ""), alternates.get("fr", "")
        if english.startswith(english_prefix) and french.startswith(french_prefix + "/"):
            english_path = english[len(constants.BASE_URL) + len("/en") :].rstrip("/")
            pairs[english_path] = french[len(french_prefix) :].rstrip("/")
    return pairs


async def _pairing() -> tuple[dict[str, str], bool]:
    async def fetch() -> dict[str, str]:
        body = await _get_html(constants.SITEMAP_URL)
        try:
            pairs = await run_parse(_sitemap_pairs, body)
        except (ElementTree.ParseError, DefusedXmlException) as exc:
            raise call_error(
                UpstreamError,
                f"The sitemap at {constants.SITEMAP_URL} is not valid XML.",
                f"Le plan du site à {constants.SITEMAP_URL} n'est pas un XML valide.",
            ) from exc
        if not pairs:
            raise call_error(
                UpstreamError,
                f"{constants.SITEMAP_URL} lists no data table pages.",
                f"{constants.SITEMAP_URL} ne liste aucune page de tableau de données.",
            )
        return pairs

    return await cached_fetch("cmhc-dt:pairing", constants.CACHE_TTL_PAIRING_SECONDS, fetch)


def _last_segment(path: str) -> str:
    return path.rstrip("/").rsplit("/", 1)[-1]


async def _english_slug(category: str, slug: str) -> str | None:
    """The English slug of a table given its French slug, if CMHC pairs them."""
    pairs, _ = await _pairing()
    prefix = f"{constants.DATA_TABLES_PATH}/{category}/"
    for english, french in pairs.items():
        if english.startswith(prefix) and _last_segment(french) == slug:
            return english[len(prefix) :]
    return None


def _parse_french_titles(body: str, prefix: str) -> dict[str, str]:
    """French path -> title, for paths whose listing links all say the same.

    The French listing has 52 links to 50 pages (live 2026-10-03): some
    pages are linked twice, once under another table's title ("Ménages
    selon le type..." on the household count and size table, "médian" on
    the average after-tax income table) or with a title split over two
    links ("à"). Those paths are left out, and their title is read from
    the French page itself.
    """
    soup = BeautifulSoup(body, "html.parser")
    texts: dict[str, set[str]] = {}
    for anchor in soup.find_all("a", href=True):
        href = anchor.get("href")
        if isinstance(href, str) and href.startswith(prefix):
            title = _clean(anchor.get_text(" "))
            if title:
                texts.setdefault(href.rstrip("/"), set()).add(title)
    return {path: titles.pop() for path, titles in texts.items() if len(titles) == 1}


async def _french_titles(category: str) -> tuple[dict[str, str], bool]:
    """French listing of a category: French path -> French title."""
    french_category = constants.FRENCH_CATEGORIES[category]
    url = f"{constants.BASE_URL}{constants.FR_DATA_TABLES_PATH}/{french_category}"

    async def fetch() -> dict[str, str]:
        body = await _get_html(url)
        return _parse_french_titles(body, f"{constants.FR_DATA_TABLES_PATH}/{french_category}/")

    return await cached_fetch(
        f"cmhc-dt:list_tables_fr:{category}", constants.CACHE_TTL_LISTING_SECONDS, fetch
    )


async def _french_path(category: str, table: TableSummary, pairs: dict[str, str]) -> str | None:
    french = pairs.get(table.path.rstrip("/"))
    if french:
        return french
    # Not in the sitemap (a table added since): the English page's own
    # language switch, read from its hreflang link.
    try:
        parsed, _ = await _parsed_page(
            _table_url(category, table.slug),
            f"cmhc-dt:table:{category}:{table.slug}",
            category,
            table.slug,
        )
    except (NotFound, UpstreamError):
        return None
    french_url = parsed.get("french_url")
    return urlparse(french_url).path.rstrip("/") if french_url else None


async def _french_summaries(
    category: str, tables: list[TableSummary]
) -> tuple[list[TableSummary], str | None, bool]:
    """Each English table as its French twin: French slug, title and path."""
    pairs, pairs_cached = await _pairing()
    titles, titles_cached = await _french_titles(category)
    summaries: list[TableSummary] = []
    missing: list[str] = []
    for table in tables:
        french_path = await _french_path(category, table, pairs)
        title = titles.get(french_path) if french_path else None
        if french_path and title is None:
            # Two household-characteristics tables have a French page that
            # the French listing leaves out (50 pages listed against 52,
            # live 2026-10-03), and a few listing titles are ambiguous:
            # read the title from the French page itself.
            try:
                page, _ = await _parsed_page(
                    constants.BASE_URL + french_path,
                    f"cmhc-dt:table-fr:{category}:{table.slug}",
                    category,
                    table.slug,
                )
                title = page["title"]
            except (NotFound, UpstreamError):
                title = None
        if not french_path or not title:
            missing.append(table.slug)
            note = french_spacing(
                "Aucune page française pour ce tableau : titre et identifiant anglais."
            )
            summaries.append(table.model_copy(update={"english_slug": table.slug, "note": note}))
            continue
        summaries.append(
            TableSummary(
                category=category,
                slug=_last_segment(french_path),
                title=title,
                path=french_path,
                english_slug=table.slug,
            )
        )
    # Only called for lang="fr", so the note is said in French.
    note = (
        french_spacing(
            f"{len(missing)} tableau(x) sans page française gardent leur titre anglais : "
            + ", ".join(missing)
        )
        if missing
        else None
    )
    return summaries, note, pairs_cached and titles_cached


async def list_tables(category: str, *, lang: str = "en") -> TableList:
    # The French listing pages use other slugs and list a different number
    # of tables (50 against 52 for household characteristics, live
    # 2026-10-03), so French titles are paired through CMHC's own English
    # to French links, not matched by title.
    _check_lang(lang)
    category = _require_category(category, lang)
    url = f"{constants.BASE_URL}{constants.DATA_TABLES_PATH}/{category}"
    cache_key = f"cmhc-dt:list_tables:{category}"

    async def fetch() -> list[TableSummary]:
        body = await _get_html(url)
        found = _parse_table_list(body, category)
        if not found and category not in constants.CATEGORIES_WITHOUT_TABLES:
            # Raised inside fetch so the empty page is never cached for 24 h as "this
            # category has no tables" (tables=[], total_count=0, no error).
            _raise(
                UpstreamError,
                f"CMHC's {category} listing held no table links; the page layout may have "
                "changed or the site is down.",
                f"la liste « {category} » de la SCHL ne contenait aucun lien vers un tableau ; "
                "la mise en page a peut-être changé ou le site est en panne.",
                lang,
            )
        return found

    tables, was_cached = await cached_fetch(cache_key, constants.CACHE_TTL_LISTING_SECONDS, fetch)
    note = None
    if lang == "fr" and tables:
        tables, note, french_cached = await _french_summaries(category, tables)
        was_cached = was_cached and french_cached
    return TableList(
        category=category,
        tables=tables,
        total_count=len(tables),
        note=note,
        provenance=make_provenance(
            source="cmhc-dt",
            url=url,
            cached=was_cached,
            schema_name="cmhc.data_tables.TableList",
            lang=lang,
        ),
    )


async def _parsed_page(
    url: str, cache_key: str, category: str, slug: str, lang: str = "en"
) -> tuple[dict[str, Any], bool]:
    async def fetch() -> dict[str, Any]:
        body = await _get_html(url, lang=lang)
        return _parse_table_detail(body, category, slug, lang)

    return await cached_fetch(cache_key, constants.CACHE_TTL_TABLE_SECONDS, fetch)


async def get_table(category: str, slug: str, *, lang: str = "en") -> TableDetail:
    _check_lang(lang)
    category = _require_category(category, lang)
    slug = _require(slug, "slug", lang)
    try:
        parsed, was_cached = await _parsed_page(
            _table_url(category, slug), f"cmhc-dt:table:{category}:{slug}", category, slug, lang
        )
    except NotFound:
        # A French slug (from cmhc_dt_list_tables with lang="fr") is not an
        # English page: read its English twin.
        english = await _english_slug(category, slug)
        if english is None:
            raise
        slug = english
        parsed, was_cached = await _parsed_page(
            _table_url(category, slug), f"cmhc-dt:table:{category}:{slug}", category, slug, lang
        )
    url = _table_url(category, slug)
    page_url = url
    shown = parsed
    if lang == "fr" and parsed.get("french_url"):
        # The French page is the same Sitecore item (same geography and
        # edition ids), with French title, description and labels.
        page_url = parsed["french_url"]
        shown, was_cached = await _parsed_page(
            page_url, f"cmhc-dt:table-fr:{category}:{slug}", category, slug, lang
        )
    default_url = shown["default_download_url"]
    # A single-file table's French page has its own document id; the
    # English id gives the English file whatever contextLanguage says
    # (table_23_..._en_w.xls for both, live 2026-10-03).
    document_id = shown.get("document_id") or parsed["document_id"]
    if document_id:
        default_url = await _report_file_url(document_id, lang)
    french_url = parsed.get("french_url")
    return TableDetail(
        category=category,
        slug=slug,
        french_slug=_last_segment(urlparse(french_url).path) if french_url else None,
        title=shown["title"],
        description=shown["description"],
        data_source=parsed["data_source"],
        document_id=document_id,
        author=shown["author"],
        document_type=shown["document_type"],
        date_published=shown["date_published"],
        geographies=shown["geographies"] or parsed["geographies"],
        editions=shown["editions"] or parsed["editions"],
        default_download_url=default_url,
        provenance=make_provenance(
            source="cmhc-dt",
            url=page_url,
            cached=was_cached,
            schema_name="cmhc.data_tables.TableDetail",
            lang=lang,
        ),
    )


def _file_name(url: str) -> str:
    return unquote(urlparse(url).path.rsplit("/", 1)[-1])


def _geography_slug(name: str) -> str:
    """'St. John's' -> 'st-johns', 'Greater Sudbury/Grand Sudbury' -> 'greater-sudbury'."""
    plain = unicodedata.normalize("NFKD", name.split("/")[0].removesuffix(" CMA"))
    plain = "".join(c for c in plain if not unicodedata.combining(c)).casefold()
    plain = re.sub(r"['’.]", "", plain)
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")


async def _published_url(
    table: TableDetail, geography_id: str, edition_id: str, lang: str
) -> str | None:
    """A Rental Market Report city or province file at CMHC's own published path.

    The resolver answers with every field null for every geography but Canada on
    this table (checked live 2026-12-28), while the files are published beside
    Canada's as rmr-<geography>-<year>-en.xlsx. Only that file name is formed,
    and only a file the host confirms is returned.
    """
    default = table.default_download_url or ""
    if lang != "en" or "/rmr-canada-" not in default:
        return None
    name = next((g.name for g in table.geographies if g.id == geography_id), "")
    year = next((e.label for e in table.editions if e.id == edition_id), "")
    if not name or not re.fullmatch(r"\d{4}", year):
        return None
    folder = default.split("?")[0].rsplit("/", 2)[0]
    url = f"{folder}/{year}/rmr-{_geography_slug(name)}-{year}-en.xlsx"
    await _limiter().acquire()
    try:
        await get_raw(url, headers={"Range": "bytes=0-3"})
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            return None
        _raise_for_status(exc, url, lang)
    except httpx.HTTPError as exc:
        raise _no_answer(url, lang) from exc
    return url


def _option(given: str | None, options: list[tuple[str, str]], what: str, lang: str) -> str | None:
    """An option's id from its id or name; None (the default) stays None."""
    if given is None:
        return None
    wanted = _geography_slug(given)
    for ident, name in options:
        if given == ident or _geography_slug(name) == wanted:
            return ident
    names = [name for _, name in options]
    _raise(
        InvalidInput,
        f"unknown {what} {given!r}; choose one of {names}.",
        f"{what} inconnu : {given!r} ; choisissez parmi {names}.",
        lang,
    )


def _sheet_titles(body: bytes, fmt: file_tables.FileFormat, names: list[str]) -> list[CmhcSheet]:
    """Each sheet with its first text cell: CMHC titles its tables there, not on the tab."""

    def first(rows: Iterable[list[str]]) -> str:
        for row in islice(rows, 8):
            for cell in row:
                if cell.strip():
                    return " ".join(cell.split())[:200]
        return ""

    return [CmhcSheet(sheet=n, title=file_tables.with_rows(body, fmt, n, first)) for n in names]


def _column_names(upper: list[str], lower: list[str], width: int) -> list[str]:
    """One name per column from CMHC's two header rows.

    The upper row (bedroom types) is merged over its columns, so it is carried
    right. A column with no name of its own is the reliability ("flag") or
    change mark of the value on its left.
    """
    names: list[str] = []
    group = ""
    for i in range(width):
        top = upper[i].strip() if i < len(upper) else ""
        label = lower[i].strip() if i < len(lower) else ""
        group = top or group
        if label:
            name = " ".join(f"{group} {label}".split())
        elif not names:
            name = "column_1"
        elif names[-1].endswith(" flag"):
            name = names[-1].removesuffix(" flag") + " change"
        else:
            name = names[-1].removesuffix(" change") + " flag"
        while name in names:
            name += " +"
        names.append(name)
    return names


def _rows_page(
    rows: Iterable[list[str]], contains: str | None, offset: int, limit: int
) -> tuple[str, list[str], list[dict[str, str]], int]:
    """(title, column names, the page of rows, matching rows) of one CMHC sheet."""
    iterator = iter(rows)
    head = list(islice(iterator, 25))
    filled = [sum(1 for c in r if c.strip()) for r in head]
    # The header is the first row with three or more cells; a row of years or
    # bedroom types above the labels has its first cell empty.
    at = next((i for i, n in enumerate(filled) if n >= 3), 0)
    upper: list[str] = []
    if at + 1 < len(head) and not (head[at][0] if head[at] else "").strip() and filled[at + 1] >= 3:
        upper, at = head[at], at + 1
    elif at and filled[at - 1] and not head[at - 1][0].strip():
        upper = head[at - 1]
    title = next((" ".join(c.split()) for r in head[:at] for c in r if c.strip()), "")
    data = list(chain(head[at + 1 :], iterator))
    width = max((len(r) for r in [*head[at : at + 1], *data[:50]]), default=0)
    names = _column_names(upper, head[at] if head else [], width)
    needle = contains.casefold() if contains else None
    matched = [
        r for r in data if any(r) and (needle is None or any(needle in c.casefold() for c in r))
    ]
    page = [
        {n: r[i] for i, n in enumerate(names) if i < len(r) and r[i]}
        for r in matched[offset : offset + limit]
    ]
    return title, names, page, len(matched)


async def read_table_file(
    category: str,
    slug: str,
    *,
    geography: str | None = None,
    edition: str | None = None,
    sheet: str | None = None,
    contains: str | None = None,
    limit: int = 50,
    offset: int = 0,
    lang: str = "en",
) -> CmhcTableRows:
    if not 1 <= limit <= constants.FILE_ROWS_MAX or offset < 0:
        _raise(
            InvalidInput,
            f"limit must be 1 to {constants.FILE_ROWS_MAX} and offset 0 or more.",
            f"limit doit être entre 1 et {constants.FILE_ROWS_MAX} et offset 0 ou plus.",
            lang,
        )
    table = await get_table(category, slug, lang=lang)
    geography_id = _option(
        geography, [(g.id, g.name) for g in table.geographies], "geography", lang
    )
    edition_id = _option(edition, [(e.id, e.label) for e in table.editions], "edition", lang)
    link = await get_download_url(
        category, table.slug, geography_id=geography_id, edition_id=edition_id, lang=lang
    )
    url = link.document_url

    async def fetch() -> file_download.Downloaded:
        return await file_download.download(
            url,
            allow_host=lambda host: host in constants.FILE_HOSTS,
            limiter_for=lambda _host: _limiter(),
            max_bytes=constants.FILE_MAX_BYTES,
            context="cmhc_dt_read_table",
            timeout=90.0,
        )

    downloaded, cached = await file_download.cached_download(
        file_download.cache_key(url), constants.CACHE_TTL_DOWNLOAD_SECONDS, fetch
    )
    body = downloaded.body
    fmt = file_tables.detect_format(body, "xlsx")
    names = [n for n, _, _ in await run_parse(file_tables.sheet_sizes, body, fmt)]
    result = CmhcTableRows(
        document_url=url,
        geography=next((g.name for g in table.geographies if g.id == link.geography_id), None),
        edition=next((e.label for e in table.editions if e.id == link.edition_id), None),
        provenance=make_provenance(
            source="cmhc-dt",
            url=url,
            cached=cached,
            schema_name="cmhc.data_tables.CmhcTableRows",
            lang=lang,
        ),
    )
    if sheet is None and len(names) > 1:
        titles = await run_parse(_sheet_titles, body, fmt, names)
        needle = (contains or "").casefold()
        result.sheets = [t for t in titles if needle in f"{t.sheet} {t.title}".casefold()] or titles
        return result
    chosen = sheet if sheet is not None else names[0]
    if chosen not in names:
        _raise(
            InvalidInput,
            f"unknown sheet {chosen!r}; sheets are {names}.",
            f"feuille inconnue {chosen!r} ; les feuilles sont {names}.",
            lang,
        )
    title, columns, rows, total = await run_parse(
        file_tables.with_rows,
        body,
        fmt,
        chosen,
        lambda r: _rows_page(r, contains, offset, limit),
    )
    result.sheet, result.title, result.columns = chosen, title, columns
    result.rows, result.total_rows, result.offset = rows, total, offset
    result.truncated = offset + len(rows) < total
    return result


async def get_download_url(
    category: str,
    slug: str,
    *,
    geography_id: str | None = None,
    edition_id: str | None = None,
    lang: str = "en",
) -> DownloadLink:
    _check_lang(lang)
    table = await get_table(category, slug, lang=lang)
    slug = table.slug  # the English slug when a French one was given
    if table.document_id:
        if geography_id is not None or edition_id is not None:
            _raise(
                InvalidInput,
                f"CMHC data table {category}/{slug} is a single file with no geography or "
                "edition options; call it without geography_id and edition_id.",
                f"le tableau de données de la SCHL {category}/{slug} est un fichier unique, "
                "sans choix de géographie ni d'édition ; appelez-le sans geography_id ni "
                "edition_id.",
                lang,
            )
        if not table.default_download_url:
            _raise(
                NotFound,
                f"CMHC has no published file for {category}/{slug} in {lang!r}.",
                f"la SCHL n'a publié aucun fichier pour {category}/{slug} en {lang!r}.",
                lang,
            )
        return DownloadLink(
            document_url=table.default_download_url,
            file_name=_file_name(table.default_download_url),
            author=table.author,
            document_type=table.document_type,
            date_published=table.date_published,
            geography_id=None,
            edition_id=None,
            provenance=make_provenance(
                source="cmhc-dt",
                url=constants.GET_REPORT_FILE_URL,
                cached=table.provenance.cached,
                schema_name="cmhc.data_tables.DownloadLink",
                lang=lang,
            ),
        )
    if geography_id is None:
        if not table.geographies:
            _raise(
                NotFound,
                f"CMHC data table {category}/{slug} has no geography options.",
                f"le tableau de données de la SCHL {category}/{slug} n'a aucun choix de "
                "géographie.",
                lang,
            )
        geography_id = table.geographies[0].id
    if edition_id is None:
        if not table.editions:
            _raise(
                NotFound,
                f"CMHC data table {category}/{slug} has no edition options.",
                f"le tableau de données de la SCHL {category}/{slug} n'a aucun choix d'édition.",
                lang,
            )
        edition_id = table.editions[0].id

    known_geo_ids = {g.id for g in table.geographies}
    known_edition_ids = {e.id for e in table.editions}
    if geography_id not in known_geo_ids:
        _raise(
            InvalidInput,
            f"geography_id {geography_id!r} is not a valid option for {category}/{slug} "
            f"(known ids: {sorted(known_geo_ids)}).",
            f"geography_id {geography_id!r} n'est pas un choix valide pour {category}/{slug} "
            f"(identifiants connus : {sorted(known_geo_ids)}).",
            lang,
        )
    if edition_id not in known_edition_ids:
        _raise(
            InvalidInput,
            f"edition_id {edition_id!r} is not a valid option for {category}/{slug} "
            f"(known ids: {sorted(known_edition_ids)}).",
            f"edition_id {edition_id!r} n'est pas un choix valide pour {category}/{slug} "
            f"(identifiants connus : {sorted(known_edition_ids)}).",
            lang,
        )

    params = {
        "cityId": geography_id,
        "edition": edition_id,
        "dataSource": table.data_source,
        "contextLanguage": lang,
    }
    cache_key = f"cmhc-dt:download:{category}:{slug}:{geography_id}:{edition_id}:{lang}"

    async def fetch() -> dict[str, Any]:
        body = await _get_json(constants.GET_FILE_DETAILS_URL, params, lang)
        if not isinstance(body, dict) or not body.get("DocumentUrl"):
            _raise(
                NotFound,
                f"CMHC has no published file for {category}/{slug} at geography_id="
                f"{geography_id!r}, edition_id={edition_id!r}.",
                f"la SCHL n'a publié aucun fichier pour {category}/{slug} avec geography_id="
                f"{geography_id!r}, edition_id={edition_id!r}.",
                lang,
            )
        return body

    try:
        details, was_cached = await cached_fetch(
            cache_key, constants.CACHE_TTL_DOWNLOAD_SECONDS, fetch
        )
    except NotFound:
        published = await _published_url(table, geography_id, edition_id, lang)
        if published is None:
            raise
        details, was_cached = {"DocumentUrl": published}, False
    document_url = urljoin(constants.BASE_URL, details["DocumentUrl"])
    return DownloadLink(
        document_url=document_url,
        # FileName and ProductType come back null; the site's own script reads
        # DocumentType, and the file name is the URL's last segment.
        file_name=details.get("FileName") or _file_name(document_url),
        author=details.get("Author") or None,
        document_type=details.get("DocumentType") or details.get("ProductType") or None,
        date_published=details.get("DatePublished") or None,
        geography_id=geography_id,
        edition_id=edition_id,
        provenance=make_provenance(
            source="cmhc-dt",
            url=str(httpx.URL(constants.GET_FILE_DETAILS_URL, params=params)),
            cached=was_cached,
            schema_name="cmhc.data_tables.DownloadLink",
            lang=lang,
        ),
    )
