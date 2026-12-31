"""The data tables behind the charts of a StatCan article or a Daily release.

Read live on 2026-12-31: The Daily's pages answer, and each chart page
(`cg-a001-eng.htm` beside the release) carries an accessible `<table>` with a
caption and its notes in a `tableft-end` block. Publication article pages
(`/n1/pub/...`) answered with StatCan's bot check, which MapleStats does not try
to pass: the caller gets the citation and is told to open the page in a browser.
Their table markup is therefore unverified; any `<table>` with cells is read.
"""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup, Tag

from maplestats_mcp.modules.statcan.daily import constants
from maplestats_mcp.modules.statcan.daily.schemas import ChartTable, ChartTables
from maplestats_mcp.modules.statcan.lang import say, use_lang
from maplestats_mcp.modules.statcan.reference import pages
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import (
    CloudflareChallenge,
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)
from maplestats_mcp.shared.http import get_raw
from maplestats_mcp.shared.rate_limiter import get_limiter

_TOOL = "statcan_daily:get_chart_data"
_LIMITER = get_limiter(
    constants.RATE_LIMIT_SOURCE,
    rate=constants.RATE_LIMIT_PER_SECOND,
    capacity=constants.RATE_LIMIT_CAPACITY,
)
_HOST = "www150.statcan.gc.ca"
_PATHS = ("/n1/pub/", "/n1/daily-quotidien/")
_ARTICLE = re.compile(r"/n1/pub/([0-9a-z-]+)/(\d{7})/article/(\d{5})-(?:eng|fra)\.htm$")
_CHART_LINK = re.compile(r"cg-[a-z]?\d+-(?:eng|fra)\.htm$")


def _blocked(url: str, error: CloudflareChallenge) -> CloudflareChallenge:
    found = _ARTICLE.search(urlparse(url).path)
    cite = f"Statistics Canada. {url}"
    if found:
        catalogue, issue, article = found.groups()
        cite = (
            f"Statistics Canada, catalogue no. {catalogue.upper()}, {issue}, article {article} "
            f"(title not read). {url}"
        )
    blocked = CloudflareChallenge(
        say(
            f"{_TOOL}: {url} is behind StatCan's bot check, so its tables "
            f"could not be read. Citation: {cite} Fix: do not retry; open the page in a web "
            "browser and read the data table under the chart. Do not quote its figures from "
            "memory.",
            f"{_TOOL} : {url} est derrière le contrôle anti-robots de "
            f"Statistique Canada ; ses tableaux n'ont pas pu être lus. Référence : {cite} "
            "Solution : ne réessayez pas ; ouvrez la page dans un navigateur et lisez le "
            "tableau de données sous le graphique. Ne citez pas ses chiffres de mémoire.",
        )
    )
    blocked.host = error.host
    return blocked


async def _soup(url: str) -> tuple[BeautifulSoup, bool]:
    async def fetch() -> str:
        await _LIMITER.acquire()
        try:
            response = await get_raw(url, timeout=60.0)
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 404:
                raise NotFound(
                    say(f"{_TOOL}: no page at {url}.", f"{_TOOL} : aucune page à {url}.")
                ) from exc
            raise UpstreamError(
                say(
                    f"{_TOOL}: {url} returned HTTP {status}.",
                    f"{_TOOL} : {url} a renvoyé HTTP {status}.",
                )
            ) from exc
        except httpx.HTTPError as exc:
            raise UpstreamUnavailable(
                say(f"{_TOOL}: {url} could not be reached.", f"{_TOOL} : {url} est injoignable.")
            ) from exc
        return response.text

    try:
        html, cached = await cached_fetch(
            f"statcan-daily:chart:{url}", constants.CACHE_TTL_ARTICLE_SECONDS, fetch
        )
    except CloudflareChallenge as exc:
        raise _blocked(url, exc) from exc
    return BeautifulSoup(html, "html.parser"), cached


def _checked_url(url: str, lang: str) -> str:
    """An article or Daily page of www150, in `lang`: nothing else is fetched."""
    parsed = urlparse(url.strip())
    if (
        parsed.scheme not in ("http", "https")
        or (parsed.hostname or "").lower() != _HOST
        or not parsed.path.startswith(_PATHS)
    ):
        raise InvalidInput(
            say(
                f"{_TOOL}: url must be an article (https://{_HOST}/n1/pub/...) or a Daily "
                f"page (https://{_HOST}/n1/daily-quotidien/...), got {url!r}.",
                f"{_TOOL} : url doit être un article (https://{_HOST}/n1/pub/...) ou une page "
                f"du Quotidien (https://{_HOST}/n1/daily-quotidien/...), reçu {url!r}.",
            )
        )
    return pages.with_lang(f"https://{_HOST}{parsed.path}", lang)


def _grid(rows: list[Tag]) -> list[list[str]]:
    """Cells laid out with rowspan and colspan repeated into every position they cover."""
    grid: dict[tuple[int, int], str] = {}
    width = 0
    for r, row in enumerate(rows):
        c = 0
        for cell in row.find_all(["th", "td"], recursive=False):
            while (r, c) in grid:
                c += 1
            text = pages.clean(cell.get_text(" "))
            across = int(str(cell.get("colspan") or 1))
            for dr in range(int(str(cell.get("rowspan") or 1))):
                for dc in range(across):
                    grid[(r + dr, c + dc)] = text
            c += across
        width = max(width, c)
    return [[grid.get((r, c), "") for c in range(width)] for r in range(len(rows))]


def _table(table: Tag, number: int, url: str, title: str) -> ChartTable:
    every = table.find_all("tr")
    head = [r for r in every if r.find_parent("thead")]
    foot = [r for r in every if r.find_parent("tfoot")]
    body = [r for r in every if r not in head and r not in foot]
    grid = _grid(head + body)
    columns = [
        " / ".join(dict.fromkeys(row[c] for row in grid[: len(head)] if row[c]))
        for c in range(len(grid[0]) if grid else 0)
    ]
    notes = [pages.clean(r.get_text(" ")) for r in foot]
    after = table.find_next_sibling()
    if isinstance(after, Tag) and "tableft-end" in (after.get("class") or []):
        notes += [pages.clean(item.get_text(" ")) for item in after.select(".tableft-item")]
    caption = table.find("caption")
    rows = grid[len(head) :]
    return ChartTable(
        number=number,
        title=pages.clean(caption.get_text(" ")) if caption else title,
        url=url,
        columns=columns,
        rows=rows,
        row_count=len(rows),
        notes=[n for n in notes if n],
    )


def _chart_links(main: Tag, url: str) -> list[ChartTable]:
    """A Daily release's charts, each with its own page, from its chart headings."""
    charts: list[ChartTable] = []
    for heading in main.select("h2.chartt"):
        link = heading.find("a", href=_CHART_LINK)
        if isinstance(link, Tag):
            title = pages.clean(heading.get_text(" "))
            label = re.match(r"\D*(\d+)\s*", title)
            charts.append(
                ChartTable(
                    number=int(label.group(1)) if label else len(charts) + 1,
                    title=title[label.end() :] if label else title,
                    url=urljoin(url, str(link["href"])),
                )
            )
    return charts


async def get_chart_data(url: str, *, table: int | None = None, lang: str = "en") -> ChartTables:
    use_lang(lang)
    url = _checked_url(url, lang)
    soup, cached = await _soup(url)
    main = soup.find("main") or soup
    heading = soup.find("h1")
    title = pages.clean(heading.get_text(" ")) if heading else url
    modified = soup.find("time", property="dateModified")
    date = f", {pages.clean(modified.get_text())}" if modified else ""
    where = say("The Daily", "Le Quotidien") + date if "/daily-quotidien/" in url else date[2:]
    publisher = say("Statistics Canada", "Statistique Canada")
    citation = ". ".join(filter(None, [publisher, title, where, url]))

    inline = [t for t in main.find_all("table") if t.find("td")]
    found = [_table(t, n, url, title) for n, t in enumerate(inline, 1)] or _chart_links(main, url)
    if not found:
        raise NotFound(
            say(
                f"{_TOOL}: no chart or data table found on {url}.",
                f"{_TOOL} : aucun graphique ni tableau de données sur {url}.",
            )
        )
    if table is not None:
        wanted = [t for t in found if t.number == table]
        if not wanted:
            raise InvalidInput(
                say(
                    f"{_TOOL}: table must be one of {[t.number for t in found]}, got {table}.",
                    f"{_TOOL} : table doit être l'un de {[t.number for t in found]}, reçu {table}.",
                )
            )
        found = wanted
        if wanted[0].rows is None:
            page, _ = await _soup(wanted[0].url)
            cells = (page.find("main") or page).find("table")
            if not isinstance(cells, Tag):
                raise NotFound(
                    say(
                        f"{_TOOL}: no data table on {wanted[0].url}.",
                        f"{_TOOL} : aucun tableau sur {wanted[0].url}.",
                    )
                )
            found = [_table(cells, table, wanted[0].url, wanted[0].title)]
    elif len(found) > 1:
        found = [t.model_copy(update={"rows": None}) for t in found]
    return ChartTables(
        url=url,
        title=title,
        citation=citation,
        tables=found,
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=url,
            cached=cached,
            schema_name="statcan_reference.ChartTables",
            lang=lang,
        ),
    )
