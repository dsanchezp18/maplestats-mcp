"""MCP tools for StatCan public use microdata files (PUMFs)."""

from __future__ import annotations

from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp import config
from maplestats_mcp.modules.statcan.lang import use_lang
from maplestats_mcp.modules.statcan.pumf import client, constants, tabulate
from maplestats_mcp.modules.statcan.pumf.schemas import (
    Codebook,
    PumfFileList,
    PumfSearchResult,
    WeightedTable,
    ZipContents,
)


@tool
async def statcan_pumf_search(
    query: str = "", limit: int = 25, lang: Literal["en", "fr"] = "en"
) -> PumfSearchResult:
    """Find Statistics Canada public use microdata files (PUMFs) by topic.

    Use for: which surveys publish respondent-level microdata on a topic
    (e.g. "health", "labour", "spending"), with catalogue numbers such as
    71M0001X (Labour Force Survey) or 98M0001X (Census). Next:
    statcan_pumf_list_files for the downloads.
    Keywords: PUMF, microdata, public use microdata file, survey microdata,
    respondent records, Labour Force Survey, CCHS, census.
    Mots-clés : FMGD, microdonnées, fichier de microdonnées à grande
    diffusion, données d'enquête, EPA, ESCC, recensement, Statistique
    Canada.
    """
    use_lang(lang)
    return await client.search(query, lang=lang, limit=limit)


@tool
async def statcan_pumf_list_files(
    catalogue_number: str, lang: Literal["en", "fr"] = "en"
) -> PumfFileList:
    """List a PUMF's free ZIP downloads (years, files and formats).

    Use for: the download links for one PUMF, e.g. 71M0001X (monthly
    LFS files by year), 72M0003X (Canadian Income Survey) or 98M0001X
    (Census individuals and hierarchical files, 1991-2021). Next: statcan_pumf_get_codebook with a ZIP url.
    Keywords: PUMF download, microdata file, ZIP, survey year, edition,
    catalogue number, Statistics Canada, year.
    Mots-clés : téléchargement FMGD, fichier de microdonnées, ZIP, année
    d'enquête, numéro de catalogue, édition, Statistique Canada, année.
    """
    use_lang(lang)
    return await client.list_files(catalogue_number, lang=lang)


@tool
async def statcan_pumf_list_zip(url: str, lang: Literal["en", "fr"] = "en") -> ZipContents:
    """List what is inside a PUMF ZIP without downloading it.

    Use for: seeing the data files, user guides and codebook files in a
    StatCan PUMF ZIP (read with HTTP range requests, a few KB), and
    their uncompressed sizes. File names are listed as stored in the
    ZIP, so `lang` has no effect.
    Keywords: ZIP contents, PUMF files, user guide, record layout, codebook,
    data file size, data file, archive.
    Mots-clés : contenu du ZIP, fichiers FMGD, guide de l'utilisateur,
    dictionnaire de données, taille, disposition des enregistrements,
    fichier de données, archive ZIP.
    """
    use_lang(lang)
    return await client.list_zip(url)


@tool
async def statcan_pumf_get_codebook(
    url: str,
    query: str | None = None,
    limit: int = constants.VARIABLES_DEFAULT,
    lang: Literal["en", "fr"] = "en",
) -> Codebook:
    """Read a PUMF's variables, labels, value codes and weight variables.

    Use for: which variable measures something (query matches names,
    labels and value labels, e.g. "tenure", "smok"), what each code
    means, column positions for fixed-width files, and which weights to
    use (final and bootstrap/replicate). Reads only the codebook files
    inside the ZIP; a ZIP without one but with a SAS, SPSS or Stata data
    file has that file downloaded and its own variables read. url comes
    from statcan_pumf_list_files. At most `limit` variables come back
    (default 25): pass `query` to find one, or a larger `limit` for more.
    Keywords: codebook, data dictionary, variables, value labels, survey
    weights, bootstrap weights, record layout, PUMF.
    Mots-clés : dictionnaire de données, variables, étiquettes de valeurs,
    poids d'enquête, poids bootstrap, FMGD, disposition, Statistique Canada.
    """
    use_lang(lang)
    return await client.get_codebook(url, query=query, lang=lang, limit=limit)


# Left undefined when MAPLE_PUMF_TABULATE=0, so discovery never lists it.
if config.get_pumf_tabulate_enabled():

    @tool
    async def statcan_pumf_tabulate(
        url: str,
        rows: list[str],
        statistic: Literal["total", "share", "mean", "median", "quantile"] = "total",
        value_variable: str | None = None,
        filters: dict[str, list[str]] | None = None,
        weight: str | None = None,
        data_file: str | list[str] | None = None,
        min_count: int = 30,
        lang: Literal["en", "fr"] = "en",
        quantile: float | None = None,
        row_offset: int = 0,
    ) -> WeightedTable:
        """Compute a weighted table from PUMF microdata (totals, shares, means or medians).

        Use for: population estimates from survey microdata, e.g. labour
        force status by province or median hourly wage from the LFS. rows
        are up to 3 codebook variables to group by; filters keep only the
        listed codes (e.g. {"PROV": ["48"]}). total counts people, or sums
        value_variable; share gives percentages within each group of all but
        the last row variable; mean, median and quantile (set quantile, e.g.
        0.25) need value_variable. Records with a special code (not
        applicable, not stated) are left out of value statistics. data_file
        "all" or a list pools files of one ZIP (a year of LFS months gives
        annual averages). Uses the survey weight and returns weighted and
        unweighted counts, flagging small cells; past 500 rows, page with
        row_offset. Standard errors follow the survey's user guide where
        verified (2021 Census individuals, EICS, CSWC, LFS single month).
        url is a StatCan ZIP, or a borealisdata.ca datafile link to a public
        ZIP under an open licence. The first call downloads the file (retry
        if it times out).
        Keywords: weighted estimate, tabulation, crosstab, microdata analysis,
        survey weight, weighted total, PUMF, LFS.
        Mots-clés : estimation pondérée, totalisation, tableau croisé,
        microdonnées, poids d'enquête, total pondéré, FMGD,
        Statistique Canada.
        """
        return await tabulate.tabulate(
            url,
            rows=rows,
            statistic=statistic,
            value_variable=value_variable,
            filters=filters,
            weight=weight,
            data_file=data_file,
            min_count=min_count,
            lang=lang,
            quantile=quantile,
            row_offset=row_offset,
        )
