"""Find a phrase in a PDF resource of a CKAN portal and return the lines around it.

Annual reports, budget documents and statistical bulletins on these portals are
often PDFs only (the Government of Alberta annual report, open.alberta.ca dataset
2291-6431, is one PDF per year of about 170 pages). The file is resolved and
downloaded exactly as ckan_read_resource does (the portal's own link, its list of
data hosts, the 40 MB cap and the shared file cache), its text is taken page by page
with pypdf in the parsing pool, and only the passages holding the phrase come back.

Matching ignores case, accents and line breaks: "total revenue" finds "Total
Revenue" and a phrase broken over two lines. A table row comes out of pypdf as one
line with its cells separated by spaces, so a hit on a row label returns the row's
figures. A page with no text layer (a scan) cannot be searched and is listed.
"""

from __future__ import annotations

import io
import logging
import re
import unicodedata
from typing import Any
from urllib.parse import urlsplit

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from maplestats_mcp.modules.ckan import client, constants, files
from maplestats_mcp.modules.ckan.schemas import PdfHit, PdfSearchResult
from maplestats_mcp.shared import robots
from maplestats_mcp.shared.envelope import make_provenance, raise_localized
from maplestats_mcp.shared.errors import InvalidInput, UpstreamError
from maplestats_mcp.shared.executor import check_deadline, run_parse
from maplestats_mcp.shared.i18n import pick

# pypdf warns for every font it cannot fully map while the text still comes out.
logging.getLogger("pypdf").setLevel(logging.ERROR)

_SPACES = re.compile(r"\s+")
_LEADERS = re.compile(r"(?:\. ?){5,}")
_RANGE = re.compile(r"^\s*(\d+)\s*(?:-\s*(\d+)\s*)?$")
_MIN_TEXT = 25  # characters under which a page counts as having no text layer


def fold(text: str) -> str:
    """Lower case, accents dropped, runs of spaces made one: the form both sides match in."""
    plain = "".join(
        c for c in unicodedata.normalize("NFD", text.casefold()) if unicodedata.category(c) != "Mn"
    )
    return _SPACES.sub(" ", plain).strip()


def parse_pages(spec: str | None, lang: str = "en") -> list[tuple[int, int]] | None:
    """'1-20,45' as [(1, 20), (45, 45)]; None for every page."""
    if spec is None or not spec.strip():
        return None
    ranges: list[tuple[int, int]] = []
    for part in spec.split(","):
        match = _RANGE.match(part)
        if not match:
            raise_localized(
                InvalidInput,
                f"ckan_search_pdf: pages {spec!r} is not understood; write e.g. '1-20,45'.",
                f"ckan_search_pdf : pages {spec!r} n'est pas compris ; écrivez par exemple "
                "'1-20,45'.",
                lang,
            )
        first = int(match[1])
        last = int(match[2] or match[1])
        if first < 1 or last < first:
            raise_localized(
                InvalidInput,
                f"ckan_search_pdf: page range {part.strip()!r} must run upward from 1.",
                f"ckan_search_pdf : la plage {part.strip()!r} doit aller croissant à partir de 1.",
                lang,
            )
        ranges.append((first, last))
    return ranges


def _wanted(ranges: list[tuple[int, int]] | None, total: int) -> list[int]:
    if ranges is None:
        return list(range(1, total + 1))
    numbers = sorted({n for a, b in ranges for n in range(a, min(b, total) + 1)})
    return numbers


def _page_hits(lines: list[str], needle: str, context: int) -> list[tuple[int, int]]:
    """(first, last) line spans to return for each match of `needle` on one page.

    The page's lines are joined with spaces so a phrase broken over two lines is found;
    each match is mapped back to the lines it covers, widened by `context`, and spans
    that touch are merged.
    """
    folded = [fold(line) for line in lines]
    starts: list[int] = []
    joined_parts: list[str] = []
    position = 0
    for text in folded:
        starts.append(position)
        joined_parts.append(text)
        position += len(text) + 1
    joined = " ".join(joined_parts)
    spans: list[tuple[int, int]] = []
    found = joined.find(needle)
    while found >= 0:
        end = found + len(needle) - 1
        first = max(i for i, s in enumerate(starts) if s <= found)
        last = max(i for i, s in enumerate(starts) if s <= end)
        spans.append((max(0, first - context), min(len(lines) - 1, last + context)))
        found = joined.find(needle, found + 1)
    merged: list[tuple[int, int]] = []
    for span in spans:
        if merged and span[0] <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], span[1]))
        else:
            merged.append(span)
    return merged


def search(
    body: bytes,
    phrase: str,
    context: int,
    ranges: list[tuple[int, int]] | None,
    max_pages: int,
) -> tuple[int, list[int], list[int], list[tuple[int, list[str]]]]:
    """(pages in the file, pages searched, pages without text, [(page, lines)] per hit)."""
    try:
        reader = PdfReader(io.BytesIO(body))
        total = len(reader.pages)
    except (PdfReadError, ValueError, KeyError, TypeError) as exc:
        raise UpstreamError(f"the PDF could not be opened ({exc})") from exc
    needle = fold(phrase)
    numbers = _wanted(ranges, total)[:max_pages]
    no_text: list[int] = []
    hits: list[tuple[int, list[str]]] = []
    for number in numbers:
        check_deadline()
        try:
            text = reader.pages[number - 1].extract_text() or ""
        except Exception:  # a damaged page is skipped like a page without text  # noqa: BLE001
            text = ""
        # Dot leaders between a row label and its figures run to hundreds of characters.
        lines = [
            _SPACES.sub(" ", _LEADERS.sub(" ... ", line)).strip() for line in text.splitlines()
        ]
        lines = [line for line in lines if line]
        if sum(len(line) for line in lines) < _MIN_TEXT:
            no_text.append(number)
            continue
        for first, last in _page_hits(lines, needle, context):
            hits.append((number, lines[first : last + 1]))
    return total, numbers, no_text, hits


def _is_pdf(body: bytes) -> bool:
    return body[:1024].lstrip().startswith(b"%PDF")


async def _linked(portal_key: str, url: str, lang: str) -> files._Resolved:
    """A government PDF that is not a catalogue resource: on the portal's own file hosts
    only, and only where that host's robots.txt allows it."""
    portal = client._portal(portal_key, lang)
    if portal.file_reader_off_reason or client.excluded_host(url):
        client.refuse_excluded(lang) if client.excluded_host(url) else raise_localized(
            InvalidInput,
            f"ckan_search_pdf: {portal.file_reader_off_reason}",
            f"ckan_search_pdf : {portal.file_reader_off_reason_fr}",
            lang,
        )
    if not files.host_matcher(portal)(urlsplit(url).hostname or ""):
        hosts = ", ".join(portal.file_hosts)
        raise_localized(
            InvalidInput,
            f"ckan_search_pdf: a link must be on portal {portal_key!r}'s file hosts ({hosts}).",
            f"ckan_search_pdf : le lien doit être sur les hôtes de fichiers du portail "
            f"{portal_key!r} ({hosts}).",
            lang,
        )
    if not await robots.may_fetch(url):
        raise_localized(
            InvalidInput,
            f"ckan_search_pdf: the robots.txt of that host does not allow reading {url} "
            "(or could not be read); open the link in a browser.",
            f"ckan_search_pdf : le robots.txt de cet hôte ne permet pas de lire {url} "
            "(ou n'a pas pu être lu) ; ouvrez le lien dans un navigateur.",
            lang,
        )
    return files._Resolved(portal_key, portal, {"url": url, "format": "PDF"}, {}, lang)


async def search_pdf(
    portal: str,
    resource_id: str,
    phrase: str,
    *,
    pages: str | None = None,
    context_lines: int = 2,
    limit: int = constants.PDF_HITS_DEFAULT,
    lang: str = "en",
) -> PdfSearchResult:
    if len(fold(phrase)) < 2:
        raise_localized(
            InvalidInput,
            "ckan_search_pdf: give a phrase of at least two characters.",
            "ckan_search_pdf : donnez une expression d'au moins deux caractères.",
            lang,
        )
    if not 0 <= context_lines <= constants.PDF_CONTEXT_MAX:
        raise_localized(
            InvalidInput,
            f"ckan_search_pdf: context_lines must be 0 to {constants.PDF_CONTEXT_MAX}.",
            f"ckan_search_pdf : context_lines doit être entre 0 et {constants.PDF_CONTEXT_MAX}.",
            lang,
        )
    if not 1 <= limit <= constants.PDF_HITS_MAX:
        raise_localized(
            InvalidInput,
            f"ckan_search_pdf: limit must be 1 to {constants.PDF_HITS_MAX}.",
            f"ckan_search_pdf : limit doit être entre 1 et {constants.PDF_HITS_MAX}.",
            lang,
        )
    ranges = parse_pages(pages, lang)
    if resource_id.strip().lower().startswith("https://"):
        resolved, api_cached = await _linked(portal, resource_id.strip(), lang), True
    else:
        resolved, api_cached = await files._resolve(portal, resource_id, lang)
    url = files._prepare(resolved, declared_check=False)
    downloaded, cached = await files._fetch_file(resolved, url)
    body = downloaded.body
    if not _is_pdf(body):
        raise_localized(
            InvalidInput,
            f"ckan_search_pdf: {url} is not a PDF (portal format "
            f"{resolved.resource.get('format')!r}); for a CSV or Excel file use "
            "ckan_read_resource.",
            f"ckan_search_pdf : {url} n'est pas un PDF (format indiqué par le portail : "
            f"{resolved.resource.get('format')!r}) ; pour un fichier CSV ou Excel, utilisez "
            "ckan_read_resource.",
            lang,
        )
    try:
        total, searched, no_text, found = await run_parse(
            search, body, phrase, context_lines, ranges, constants.PDF_MAX_PAGES
        )
    except UpstreamError as exc:
        raise_localized(
            UpstreamError,
            f"ckan_search_pdf: {url}: {exc}",
            f"ckan_search_pdf : {url} : {exc}",
            lang,
        )
    source = resolved.source(url)
    hits = [PdfHit(page=page, lines=lines, url=f"{url}#page={page}") for page, lines in found]
    more = len(hits) > limit
    wanted = _wanted(ranges, total)
    notes: list[Any] = [
        pick(
            lang,
            f"{len(hits)} passages found, the first {limit} shown (raise limit or narrow pages)",
            f"{len(hits)} passages trouvés, les {limit} premiers affichés (augmentez limit ou "
            "restreignez pages)",
        )
        if more
        else None,
        pick(
            lang,
            f"only the first {constants.PDF_MAX_PAGES} of {len(wanted)} pages asked for were "
            f"searched; ask for pages from {searched[-1] + 1} on",
            f"seules les {constants.PDF_MAX_PAGES} premières des {len(wanted)} pages demandées "
            f"ont été parcourues ; demandez les pages à partir de {searched[-1] + 1}",
        )
        if len(wanted) > len(searched)
        else None,
        pick(
            lang,
            f"{len(no_text)} page(s) have no text layer (scans) and were not searched",
            f"{len(no_text)} page(s) n'ont pas de couche texte (numérisées) et n'ont pas été "
            "parcourues",
        )
        if no_text
        else None,
    ]
    return PdfSearchResult(
        source=source,
        phrase=phrase,
        pages_total=total,
        pages_searched=len(searched),
        pages_without_text=no_text,
        hits=hits[:limit],
        total_hits=len(hits),
        more_hits=more,
        provenance=make_provenance(
            source=f"ckan-{portal}",
            url=url,
            cached=cached and api_cached,
            schema_name="ckan.PdfSearchResult",
            coverage=source.licence_warning or source.citation,
            limits=resolved.limits(*notes),
            licence=files._licence_line(source, lang),
            lang=lang,
        ),
    )
