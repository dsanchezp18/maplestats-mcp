"""Client for StatCan PUMF discovery, file listing and codebooks."""

from __future__ import annotations

import asyncio
import re
from datetime import date
from urllib.parse import quote, unquote, urljoin, urlparse

import httpx

from maplestats_mcp.modules.borealis import client as borealis
from maplestats_mcp.modules.statcan.lang import current_lang, say, use_lang
from maplestats_mcp.modules.statcan.pumf import borealis_files, codebooks, constants, statfiles
from maplestats_mcp.modules.statcan.pumf.schemas import (
    Codebook,
    PumfFile,
    PumfFileList,
    PumfProduct,
    PumfSearchResult,
    PumfVariable,
    ZipContents,
    ZipEntry,
)
from maplestats_mcp.modules.statcan.reference import client as reference
from maplestats_mcp.shared import remote_zip
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import (
    CloudflareChallenge,
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)
from maplestats_mcp.shared.executor import run_in_pool
from maplestats_mcp.shared.http import get_raw
from maplestats_mcp.shared.rate_limiter import get_limiter

_LIMITER = get_limiter(
    constants.RATE_LIMIT_SOURCE,
    rate=constants.RATE_LIMIT_PER_SECOND,
    capacity=constants.RATE_LIMIT_CAPACITY,
)
_CATALOGUE = re.compile(r"^[0-9A-Za-z-]{6,14}$")
_WEIGHT_NAME = re.compile(r"^(WT|WGT|BSW|FWGT)|WEIGHT|FINALWT|PERSWT|HHWT")
_WEIGHT_LABEL = re.compile(r"(?i)weight|poids|pond[eé]ration")
_NOT_WEIGHT_LABEL = re.compile(r"(?i)inclusion|flag|percei|perception|height|taille|overweight")
_REPLICATE = re.compile(r"(?i)replicate|bootstrap|r[ée]plique")
_MAIN_WEIGHT_LABEL = re.compile(
    r"(?i)survey weight|final weight|weighting factor|weights? - master|sample weight|"
    r"^weight\b|poids d.enqu|poids final|poids [ée]chantillon"
)
_OTHER_LANGUAGE = {
    "en": ("fran", "/fr/", "_fr", "lbf", "varf", "valf", "pff", " fr"),
    "fr": ("english", "/en/", "_en", "lbe", "vare", "vale", "pfe", " en."),
}
_SAS_ROLES = {
    "_i.sas": "input",
    "_lbe.sas": "labels",
    "_lbf.sas": "labels",
    "_fmt.sas": "formats",
    "_pfe.sas": "values",
    "_pff.sas": "values",
}


def _check_url(url: str) -> str:
    """The one form of this ZIP's address, or InvalidInput.

    Query, fragment, port and percent-encoding are dropped or normalized: StatCan
    ignores them, and each variant would download and cache the same archive again.
    """
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != constants.ALLOWED_HOST:
        raise InvalidInput(
            say(
                f"url must be a {constants.ALLOWED_HOST} download link, got {url!r}.",
                f"url doit être un lien de téléchargement de {constants.ALLOWED_HOST}, reçu {url!r}.",
            )
        )
    if not parsed.path.lower().endswith(".zip"):
        raise InvalidInput(
            say(
                f"url must point to a .zip file, got {url!r}.",
                f"url doit pointer vers un fichier .zip, reçu {url!r}.",
            )
        )
    return f"https://{constants.ALLOWED_HOST}{quote(unquote(parsed.path))}"


def zip_url(url: str) -> str:
    """A ZIP this server can read: StatCan's own link, or a Borealis datafile link.

    _check_url stays StatCan-only, for reproduce_code: a script it wrote for a Borealis
    link would download without the terms check.
    """
    return borealis_files.canonical_url(url) or _check_url(url)


async def _page(url: str) -> str:
    async def fetch() -> str:
        await _LIMITER.acquire()
        try:
            response = await get_raw(url, timeout=60.0)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                raise NotFound(
                    say(f"statcan_pumf: no page at {url}.", f"statcan_pumf : aucune page à {url}.")
                ) from exc
            raise UpstreamError(
                say(
                    f"statcan_pumf: {url} returned HTTP {exc.response.status_code}.",
                    f"statcan_pumf : {url} a renvoyé HTTP {exc.response.status_code}.",
                )
            ) from exc
        except httpx.HTTPError as exc:
            raise UpstreamUnavailable(
                say(
                    f"statcan_pumf: {url} could not be reached.",
                    f"statcan_pumf : {url} est injoignable.",
                )
            ) from exc
        return response.text

    text, _ = await cached_fetch(f"statcan_pumf:{url}", constants.CACHE_TTL_SECONDS, fetch)
    return text


async def search(query: str = "", *, lang: str = "en", limit: int = 25) -> PumfSearchResult:
    use_lang(lang)
    if limit < 1 or limit > 100:
        raise InvalidInput(
            say(
                f"limit must be between 1 and 100, got {limit}.",
                f"limit doit être entre 1 et 100, reçu {limit}.",
            )
        )
    phrase = "public use microdata" if lang == "en" else "fichiers de microdonnées"
    try:
        result = await reference.search_data(f"{query} {phrase}".strip(), count=100, lang=lang)
    except CloudflareChallenge:
        return await _search_odesi(query, lang=lang, limit=limit)
    products = [
        PumfProduct(
            catalogue_number=doc.catalogue_number or "",
            title=doc.title,
            url=doc.url,
            release_date=doc.release_date,
            description=doc.description,
        )
        for doc in result.documents
        if "microd" in (doc.category or "").lower() and doc.catalogue_number
    ]
    return PumfSearchResult(
        query=query,
        products=products[:limit],
        total_matched=len(products),
        provenance=result.provenance,
    )


async def _search_odesi(query: str, *, lang: str, limit: int) -> PumfSearchResult:
    """The same files as deposited by university libraries (ODESI on Borealis)."""
    found = await borealis.search_odesi_datasets(query, collection="pumfs", limit=limit, lang=lang)
    note = say(
        "StatCan's search is closed to automated clients, so these are the deposits in "
        "ODESI on Borealis, which may lag StatCan. Use borealis_odesi_get_dataset for a "
        "dataset's files and licence; for the Labour Force Survey, "
        "statcan_pumf_list_files('71M0001X') gives StatCan's own links.",
        "La recherche de Statistique Canada est fermée aux clients automatisés : voici les "
        "dépôts d'ODESI sur Borealis, qui peuvent accuser un retard. Voir "
        "borealis_odesi_get_dataset pour les fichiers et la licence ; pour l'Enquête sur la "
        "population active, statcan_pumf_list_files('71M0001X') donne les liens de StatCan.",
    )
    verified = [
        PumfProduct(
            catalogue_number=number,
            title=say(title_en, title_fr),
            url=constants.CATALOGUE_URL.format(lang=lang, number=number),
            description=say(
                "StatCan ZIP links, checked: statcan_pumf_list_files with this number; "
                "statcan_pumf_tabulate reads them (it does not read Borealis links).",
                "Liens ZIP de Statistique Canada vérifiés : statcan_pumf_list_files avec ce "
                "numéro ; statcan_pumf_tabulate les lit (pas les liens de Borealis).",
            ),
        )
        for number, (title_en, title_fr, words) in constants.REGISTRY_TOPICS.items()
        if re.search(words, query.lower())
    ]
    return PumfSearchResult(
        query=query,
        products=verified
        + [
            PumfProduct(
                catalogue_number=None,
                title=d.title,
                url=d.url,
                release_date=d.published,
                description=d.description,
            )
            for d in found.datasets
        ][: max(limit - len(verified), 0)],
        total_matched=found.total_matched + len(verified),
        provenance=found.provenance.model_copy(update={"limits": note}),
    )


async def _lfs_files(*, lang: str) -> PumfFileList:
    """The Labour Force Survey's monthly ZIPs, each checked by a range request."""
    today = date.today()
    months = []
    for back in range(1, 15):
        year, month = divmod(today.year * 12 + today.month - 1 - back, 12)
        months.append(f"{year}-{month + 1:02d}")

    async def check(month: str) -> PumfFile | None:
        url = constants.LFS_ZIP_URL.format(month=month)
        try:
            await _members(url)
        except (UpstreamError, UpstreamUnavailable, NotFound):
            return None
        return PumfFile(
            label=f"Labour Force Survey PUMF, {month} (CSV)",
            url=url,
            page_url=constants.CATALOGUE_URL.format(lang=lang, number="71M0001X"),
        )

    files = [f for f in await asyncio.gather(*(check(m) for m in months)) if f]
    if not files:
        raise UpstreamUnavailable(
            say(
                "statcan_pumf: no Labour Force Survey ZIP could be read. Use "
                "borealis_odesi_search_datasets instead.",
                "statcan_pumf : aucun zip de l'Enquête sur la population active n'a pu être "
                "lu. Utilisez borealis_odesi_search_datasets.",
            )
        )
    return PumfFileList(
        catalogue_number="71M0001X",
        files=files,
        pages_read=[],
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=files[0].url,
            cached=False,
            schema_name="statcan_pumf.PumfFileList",
            limits=say(
                "StatCan's product page is closed to automated clients: these monthly links "
                "follow its file pattern and each was checked. Older years are not listed; "
                "find them with borealis_odesi_search_datasets.",
                "La page du produit est fermée aux clients automatisés : ces liens mensuels "
                "suivent le modèle des fichiers et chacun a été vérifié. Les années "
                "antérieures ne sont pas listées ; voir borealis_odesi_search_datasets.",
            ),
            lang=lang,
        ),
    )


async def _registry_files(number: str, *, lang: str) -> PumfFileList:
    """The verified links for a PUMF whose product page is blocked, each checked again."""
    page_url = constants.CATALOGUE_URL.format(lang=lang, number=number)

    async def check(label: str, url: str) -> PumfFile | None:
        try:
            await _members(url)
        except (UpstreamError, UpstreamUnavailable, NotFound):
            return None
        return PumfFile(label=label, url=url, page_url=page_url)

    checked = await asyncio.gather(*(check(*link) for link in constants.VERIFIED_LINKS[number]))
    files = [f for f in checked if f]
    if not files:
        raise UpstreamUnavailable(
            say(
                f"statcan_pumf: none of the known ZIP links for {number} could be read. Use "
                "borealis_odesi_search_datasets instead.",
                f"statcan_pumf : aucun des liens ZIP connus pour {number} n'a pu être lu. "
                "Utilisez borealis_odesi_search_datasets.",
            )
        )
    return PumfFileList(
        catalogue_number=number,
        files=files,
        pages_read=[],
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=files[0].url,
            cached=False,
            schema_name="statcan_pumf.PumfFileList",
            limits=say(
                "StatCan's product page is closed to automated clients: these links come from "
                f"a list checked on {constants.REGISTRY_CHECKED}, and each was opened again. "
                "Other years or files may exist; find them with borealis_odesi_search_datasets.",
                "La page du produit est fermée aux clients automatisés : ces liens viennent "
                f"d'une liste vérifiée le {constants.REGISTRY_CHECKED}, et chacun a été rouvert. "
                "D'autres années ou fichiers peuvent exister ; voir "
                "borealis_odesi_search_datasets.",
            ),
            lang=lang,
        ),
    )


async def list_files(catalogue_number: str, *, lang: str = "en") -> PumfFileList:
    use_lang(lang)
    number = catalogue_number.strip().replace("-", "")
    if not _CATALOGUE.match(number):
        raise InvalidInput(
            say(
                f"catalogue_number looks like 71M0001X or 45-25-0001, got {catalogue_number!r}.",
                f"catalogue_number a la forme 71M0001X ou 45-25-0001, reçu {catalogue_number!r}.",
            )
        )
    url = constants.CATALOGUE_URL.format(lang=lang, number=number)
    try:
        html = await _page(url)
    except CloudflareChallenge:
        if number.upper() == "71M0001X":
            return await _lfs_files(lang=lang)
        if number.upper() in constants.VERIFIED_LINKS:
            return await _registry_files(number.upper(), lang=lang)
        raise
    suffix = "-eng.htm" if lang == "en" else "-fra.htm"
    pubs = sorted(
        {
            urljoin(url, href)
            for href in re.findall(r'href="([^"]*/n1/pub/[^"]+' + suffix + ')"', html)
        }
    )[-constants.MAX_PUB_PAGES :]
    files: dict[str, PumfFile] = {}
    for page_url, page in [(url, html)] + [(p, await _page(p)) for p in pubs]:
        for href, text in re.findall(
            r'<a[^>]+href="([^"]+\.zip)"[^>]*>(.*?)</a>', page, re.DOTALL | re.IGNORECASE
        ):
            zip_url = urljoin(page_url, href)
            label = " ".join(re.sub(r"<[^>]+>", " ", text).split()) or zip_url.rsplit("/", 1)[-1]
            files.setdefault(zip_url, PumfFile(label=label, url=zip_url, page_url=page_url))
    if not files:
        raise NotFound(
            say(
                f"No direct ZIP download found for {catalogue_number}; it may be available only "
                "through the Data Liberation Initiative (DLI) or on request.",
                f"Aucun téléchargement ZIP direct trouvé pour {catalogue_number} ; le fichier n'est peut-être offert que par l'Initiative de démocratisation des données (IDD) ou sur demande.",
            )
        )
    return PumfFileList(
        catalogue_number=number,
        files=list(files.values()),
        pages_read=[url, *pubs],
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=url,
            cached=False,
            schema_name="statcan_pumf.PumfFileList",
            freshness=say(
                "StatCan product pages; cached 1 day",
                "pages de produits de Statistique Canada ; en cache 1 jour",
            ),
            lang=lang,
        ),
    )


async def _members(url: str) -> tuple[list[remote_zip.ZipMember], int, bool]:
    # Checked here, at the one place a ZIP is first requested, so no caller
    # (statcan_pumf_tabulate once did) can fetch a host other than StatCan's or Borealis.
    url = zip_url(url)
    if borealis_files.canonical_url(url):
        # Imported here: tabulate imports this module.
        from maplestats_mcp.modules.statcan.pumf import tabulate

        # Borealis redirects to a signed storage link, so the whole (small) archive is
        # downloaded and listed locally; tabulate.borealis_archive checks the terms first.
        return await tabulate.borealis_members(url)

    async def fetch() -> tuple[list[remote_zip.ZipMember], int]:
        await _LIMITER.acquire()
        return await remote_zip.list_members(url)

    (members, total), cached = await cached_fetch(
        f"statcan_pumf:zip:{url}", constants.CACHE_TTL_SECONDS, fetch
    )
    return members, total, cached


def _decode(raw: bytes) -> str:
    # The French Census files are UTF-8, the rest CP1252 (checked live).
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


async def read_member(url: str, member: remote_zip.ZipMember) -> bytes:
    if borealis_files.canonical_url(url):
        from maplestats_mcp.modules.statcan.pumf import tabulate

        return await tabulate.borealis_member(url, member)
    await _LIMITER.acquire()
    return await remote_zip.read_member(url, member)


def _is_codebook(name: str) -> bool:
    lower = name.lower()
    if "bsw" in lower or lower.endswith("/"):
        return False
    return (
        (lower.endswith(".csv") and "codebook" in lower)
        or lower.endswith((".dct", ".do"))
        or re.search(r"_va[lr][ef]\.sps$", lower) is not None
    )


def _for_language(names: list[str], lang: str) -> list[str]:
    other = _OTHER_LANGUAGE[lang]
    kept = [n for n in names if not any(marker in n.lower() for marker in other)]
    return kept or names


async def list_zip(url: str) -> ZipContents:
    url = zip_url(url)
    members, total, cached = await _members(url)
    files = [m for m in members if not m.name.endswith("/")]
    return ZipContents(
        url=url,
        archive_bytes=total,
        entries=[ZipEntry(name=m.name, size_bytes=m.size) for m in files],
        codebook_files=[m.name for m in files if _is_codebook(m.name)],
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=url,
            cached=cached,
            schema_name="statcan_pumf.ZipContents",
            limits=say(
                "read with HTTP range requests; the archive itself was not downloaded",
                "lu par requêtes de plage HTTP ; l'archive elle-même n'a pas été téléchargée",
            ),
            lang=current_lang(),
        ),
    )


def _stat_member(
    members: list[remote_zip.ZipMember], wanted: str | None
) -> remote_zip.ZipMember | None:
    """The SAS, SPSS or Stata data file to take variables from: `wanted`, else the largest."""
    stats = [
        m
        for m in members
        if statfiles.is_stat_file(m.name)
        and "bsw" not in m.name.lower()
        and (wanted is None or m.name == wanted)
    ]
    return max(stats, key=lambda m: m.size) if stats else None


async def load_codebook(
    url: str, lang: str = "en", *, data_member: str | None = None
) -> tuple[list[PumfVariable], list[str], bool]:
    """Every variable in a PUMF ZIP's codebook, the files read, and whether cached.

    When the ZIP has no codebook the parsers read but has a SAS, SPSS or
    Stata data file (`data_member`, else the largest), that file is
    downloaded and its own names, labels and value labels are the codebook
    (the CCPI 2020 and 2022 PUMFs, 34-25-0001, ship only a .sas7bdat and an
    Excel data dictionary).
    """
    use_lang(lang)
    url = zip_url(url)
    members, _, cached = await _members(url)
    by_name = {m.name: m for m in members}
    chosen = _for_language([m.name for m in members if _is_codebook(m.name)], lang)
    # One format is enough; the CSV codebook is the most complete when present.
    csvs = [n for n in chosen if n.lower().endswith(".csv")]
    chosen = csvs or [n for n in chosen if not n.lower().endswith("_infmt.do")]
    sas_roles: dict[str, str] = {}
    if not chosen:
        # SAS-only PUMFs (CSWC): input positions, labels, formats, PROC FORMAT values.
        sas_files = _for_language(
            [
                m.name
                for m in members
                if m.name.lower().endswith(".sas") and "bsw" not in m.name.lower()
            ],
            lang,
        )
        for name in sas_files:
            for suffix, role in _SAS_ROLES.items():
                if name.lower().endswith(suffix):
                    sas_roles[name] = role
        chosen = list(sas_roles)
    if not chosen:
        stat = _stat_member(members, data_member)
        if stat is not None:
            # Imported here: tabulate imports this module.
            from maplestats_mcp.modules.statcan.pumf import tabulate

            path = await tabulate.local_data_file(url, stat)
            return await run_in_pool(statfiles.read_variables, path), [stat.name], cached
        if borealis_files.canonical_url(url):
            return await _sibling_codebook(url, members, cached)
        raise NotFound(
            say(
                "No codebook this tool can read in the ZIP.",
                "Aucun dictionnaire de données lisible par cet outil dans le ZIP.",
            )
        )

    texts: dict[str, str] = {}
    for name in chosen:

        async def fetch(member: remote_zip.ZipMember = by_name[name]) -> str:
            return _decode(await read_member(url, member))

        texts[name], _ = await cached_fetch(
            f"statcan_pumf:member:{url}:{name}", constants.CACHE_TTL_SECONDS, fetch
        )

    variables: codebooks.Variables = {}
    # Stata label sets are often defined in one .do file (_fmt.do) and
    # attached in another (_vale.do), so the .do files are parsed as one.
    do_text = "\n".join(t for n, t in texts.items() if n.lower().endswith(".do"))
    if do_text:
        codebooks.merge(variables, codebooks.parse_stata_do(do_text))
    for name, text in texts.items():
        lower = name.lower()
        if lower.endswith(".csv"):
            codebooks.merge(variables, codebooks.parse_codebook_csv(text, lang))
        elif lower.endswith(".dct"):
            codebooks.merge(variables, codebooks.parse_stata_dct(text))
        elif lower.endswith(".sps"):
            codebooks.merge(variables, codebooks.parse_spss(text))
    if sas_roles:
        codebooks.merge(
            variables, codebooks.parse_sas({role: texts[name] for name, role in sas_roles.items()})
        )

    lfs = constants.LFS_URL_MARKER in url
    if borealis_files.canonical_url(url):
        title = (await borealis_files.check(url)).title
        lfs = title.startswith("Labour Force Survey") and "[Canada]" in title
    if lfs:
        for name, decimals in constants.LFS_IMPLIED_DECIMALS.items():
            if name in variables:
                variables[name].implied_decimals = decimals

    everything = sorted(
        variables.values(), key=lambda v: (v.position is None, v.position or 0, v.name)
    )
    return everything, chosen, cached


async def _sibling_codebook(
    url: str, members: list[remote_zip.ZipMember], cached: bool
) -> tuple[list[PumfVariable], list[str], bool]:
    """Variables from the SPSS or Stata twin of a Borealis CSV ZIP that ships no codebook.

    Without them no code has a label and no reserve code is known: a sum of CIS 2015 WGSAL
    would add 99999996 for each of 11,003 "Valid skip" records (checked 2026-12-31). Only a
    data file with the same name as the CSV is accepted, from the same dataset.
    """
    from maplestats_mcp.modules.statcan.pumf import tabulate

    def stem(name: str) -> str:
        return name.rsplit("/", 1)[-1].rsplit(".", 1)[0].lower()

    wanted = {stem(m.name) for m in members if m.name.lower().endswith(".csv")}
    siblings = (await borealis_files.check(url)).siblings
    likely = [(n, u) for n, u in siblings if re.search(r"(?i)spss|stata|sav|dta", n)]
    # SPSS first. CIS 2015 has a Stata ZIP named "_SPSS" too, told apart by its folder.
    for _, other in sorted(likely, key=lambda pair: "stata" in pair[0].lower()):
        others, _, _ = await _members(other)
        for member in others:
            if statfiles.is_stat_file(member.name) and stem(member.name) in wanted:
                path = await tabulate.local_data_file(other, member)
                variables = await run_in_pool(statfiles.read_variables, path)
                return variables, [f"{member.name} ({other})"], cached
    raise NotFound(
        say(
            "No codebook in this Borealis ZIP, and no SPSS or Stata file of the same name in "
            "its dataset. Without labels the reserve codes are unknown, so it is not read.",
            "Aucun dictionnaire de données dans ce ZIP de Borealis, ni fichier SPSS ou Stata de "
            "même nom dans son jeu de données. Sans étiquettes, les codes réservés sont "
            "inconnus : il n'est donc pas lu.",
        )
    )


def weight_names(variables: list[PumfVariable]) -> list[str]:
    """Likely weights, main weight first.

    Names alone mislead (checked 2026-09-24): CSWC's WTQ_05 is "Working
    time - Works at night" and CCHS's DOHWT is "Height and weight -
    Inclusion Flag". Real weights are wide numeric fields (5 to 16
    columns), so a known width under 4 rules a variable out.
    """
    candidates = [
        v
        for v in variables
        if (_WEIGHT_NAME.search(v.name) or _WEIGHT_LABEL.search(v.label or ""))
        and not _NOT_WEIGHT_LABEL.search(v.label or "")
        and (v.width is None or v.width >= 4)
    ]

    def rank(v: PumfVariable) -> tuple[int, int]:
        label = v.label or ""
        replicate = bool(_REPLICATE.search(label) or re.search(r"\d$", v.name))
        return (1 if replicate else 0, 0 if _MAIN_WEIGHT_LABEL.search(label) else 1)

    return [v.name for v in sorted(candidates, key=rank)]


def main_weight(variables: list[PumfVariable]) -> str | None:
    names = weight_names(variables)
    by_name = {v.name: v for v in variables}
    for name in names:
        label = by_name[name].label or ""
        if not _REPLICATE.search(label) and not re.search(r"\d$", name):
            return name
    return None


async def get_codebook(
    url: str,
    *,
    query: str | None = None,
    lang: str = "en",
    limit: int = constants.VARIABLES_DEFAULT,
) -> Codebook:
    use_lang(lang)
    if limit < 1 or limit > constants.VARIABLES_MAX:
        raise InvalidInput(
            say(
                f"limit must be between 1 and {constants.VARIABLES_MAX}, got {limit}.",
                f"limit doit être entre 1 et {constants.VARIABLES_MAX}, reçu {limit}.",
            )
        )
    loaded, chosen, cached = await load_codebook(url, lang)
    # Copies: the loaded list is cached per ZIP, and values are truncated below.
    everything = [v.model_copy(deep=True) for v in loaded]
    needle = (query or "").strip().lower()
    matched = [
        v
        for v in everything
        if not needle
        or needle in v.name.lower()
        or needle in (v.label or "").lower()
        or any(needle in value.label.lower() for value in v.values)
    ]
    kept = matched[:limit]
    for variable in kept:
        if len(variable.values) > constants.VALUES_PER_VARIABLE:
            variable.values = variable.values[: constants.VALUES_PER_VARIABLE]
            variable.values_truncated = True
    return Codebook(
        url=url,
        source_files=chosen,
        variables=kept,
        total_variables=len(everything),
        matched_variables=len(matched),
        weight_variables=weight_names(everything),
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=url,
            cached=cached,
            schema_name="statcan_pumf.Codebook",
            limits=(
                say(
                    f"no codebook file in the ZIP: variables read from the data file {chosen[0]} "
                    "(downloaded once and cached)",
                    f"aucun dictionnaire de données dans le ZIP : variables lues dans le fichier "
                    f"de données {chosen[0]} (téléchargé une fois et mis en cache)",
                )
                if chosen and statfiles.is_stat_file(chosen[0])
                else say(
                    "codebook files read from inside the ZIP by range request; microdata not "
                    "downloaded",
                    "fichiers du dictionnaire de données lus dans le ZIP par requête de plage ; "
                    "microdonnées non téléchargées",
                )
            ),
            lang=lang,
        ),
    )
