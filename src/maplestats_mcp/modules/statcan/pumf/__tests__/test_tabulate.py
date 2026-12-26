"""The DuckDB query layer of statcan_pumf_tabulate, on small local files.

Checked live 2026-09-24 against LFS January 2025 (Alberta: 4.00 M aged
15+, 195,955 unemployed) and EICS 2024 (fixed-width, WTPM weight).
"""

from __future__ import annotations

import asyncio
import io
import logging
import os
import time
import zipfile
from pathlib import Path

import pytest

from maplestats_mcp.modules.statcan.lang import use_lang
from maplestats_mcp.modules.statcan.pumf import client, tabulate
from maplestats_mcp.modules.statcan.pumf.schemas import PumfVariable, ValueLabel
from maplestats_mcp.shared.errors import InvalidInput, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.remote_zip import ZipMember

CSV = "PROV,LFSSTAT,FINALWT,HRLYEARN\n48,1,100,3000\n48,3,50,\n35,1,200,4000\n35,1,100,2000\n"

# Fixed width: PROV cols 1-2, LFSSTAT col 3, weight cols 4-8.
FIXED = "481  100\n483   50\n351  200\n351  100\n"


def _vars() -> dict[str, PumfVariable]:
    spec = {"PROV": (1, 2), "LFSSTAT": (3, 1), "FINALWT": (4, 5), "HRLYEARN": (9, 4)}
    return {n: PumfVariable(name=n, position=p, width=w, values=[]) for n, (p, w) in spec.items()}


@pytest.mark.parametrize(("content", "fixed"), [(CSV, False), (FIXED, True)])
def test_weighted_totals_with_numeric_filter(tmp_path, content, fixed):
    path = tmp_path / ("data.csv" if not fixed else "data.txt")
    path.write_text(content)
    source = tabulate.DataSource(path, fixed, _vars())
    rows, n, total = tabulate._run_query(
        source, ["LFSSTAT"], ["FINALWT"], "total", None, {"PROV": ["048"]}
    )
    assert rows == [("1", 1, 100.0, 100.0), ("3", 1, 50.0, 50.0)]
    assert (n, total) == (2, 150.0)


def test_weighted_mean_skips_missing_values(tmp_path):
    path = tmp_path / "data.csv"
    path.write_text(CSV)
    source = tabulate.DataSource(path, False, _vars())
    rows, _, _ = tabulate._run_query(source, ["PROV"], ["FINALWT"], "mean", "HRLYEARN", {})
    by_prov = {r[0]: tabulate._estimates(r, 1, 1, "mean")[0] for r in rows}
    assert by_prov["48"] == pytest.approx(3000.0)  # the blank value is excluded
    assert by_prov["35"] == pytest.approx((200 * 4000 + 100 * 2000) / 300)


def test_mean_leaves_out_labelled_reserve_codes(tmp_path):
    path = tmp_path / "data.csv"
    path.write_text(CSV + "48,1,100,9999\n48,1,100,9996\n")
    variable = PumfVariable(
        name="HRLYEARN",
        values=[
            ValueLabel(code="9996", label="Valid skip"),
            ValueLabel(code="9999", label="Not stated"),
            ValueLabel(code="0000", label="No earnings"),
        ],
    )
    reserved = tabulate.reserve_codes(variable)
    assert reserved == [9996.0, 9999.0]
    source = tabulate.DataSource(path, False, _vars())
    rows, _, _ = tabulate._run_query(
        source, ["PROV"], ["FINALWT"], "mean", "HRLYEARN", {}, exclude_values=reserved
    )
    by_prov = {r[0]: tabulate._estimates(r, 1, 1, "mean")[0] for r in rows}
    assert by_prov["48"] == pytest.approx(3000.0)


def test_unlabelled_nines_and_eights_are_reserve_codes_in_wide_fields():
    # TOTINC as the 2021 Census command files describe it: 8 columns, no value labels.
    totinc = PumfVariable(name="TOTINC", width=8, values=[])
    assert tabulate.unlabelled_reserve_codes(totinc) == [88888888.0, 99999999.0]
    # A codebook that labels its own special codes is believed (LFS: "blank").
    blank = [ValueLabel(code="blank", label="Not applicable")]
    assert tabulate.unlabelled_reserve_codes(totinc.model_copy(update={"values": blank})) == []
    # 999 hours or $9,999 of rent can be real.
    assert tabulate.unlabelled_reserve_codes(PumfVariable(name="R", width=4, values=[])) == []


async def _tabulate_file(monkeypatch, tmp_path, url: str, text: str, variables, **arguments):
    path = tmp_path / "pub.csv"
    path.write_text(text)

    async def load_codebook(url, lang="en", *, data_member=None):
        return variables, [], False

    async def members(url):
        return [ZipMember("pub.csv", 0, 12_000_000, 8, 0)], 1, False

    async def local_data_file(url, member, *, also_keep=(), also_extract=()):
        return path

    monkeypatch.setattr(tabulate.client, "load_codebook", load_codebook)
    monkeypatch.setattr(tabulate.client, "_members", members)
    monkeypatch.setattr(tabulate, "local_data_file", local_data_file)
    return await tabulate.tabulate(url, **arguments)


_OTHER_PUMF = "https://www150.statcan.gc.ca/n1/pub/00-00-0000/2025001/2025.zip"


async def test_mean_income_leaves_out_unlabelled_codes_and_says_so(monkeypatch, tmp_path):
    variables = [
        PumfVariable(name="TOTINC", width=8, values=[]),
        PumfVariable(name="WEIGHT", width=16, label="weight", values=[]),
    ]
    text = "TOTINC,WEIGHT\n40000,10\n60000,30\n88888888,10\n99999999,10\n"
    table = await _tabulate_file(
        monkeypatch,
        tmp_path,
        _OTHER_PUMF,
        text,
        variables,
        rows=[],
        statistic="mean",
        value_variable="TOTINC",
    )
    assert [(c.estimate, c.unweighted_n) for c in table.cells] == [(55000.0, 2)]
    assert any("88888888 and 99999999" in note for note in table.notes)


async def test_implied_decimals_are_applied_to_the_mean(monkeypatch, tmp_path):
    variables = [
        PumfVariable(name="HRLYEARN", width=6, implied_decimals=2, values=[]),
        PumfVariable(name="FINALWT", width=5, label="weight", values=[]),
    ]
    arguments = {"rows": [], "statistic": "mean", "value_variable": "HRLYEARN"}
    text = "HRLYEARN,FINALWT\n2345,1\n2545,1\n"
    table = await _tabulate_file(monkeypatch, tmp_path, _OTHER_PUMF, text, variables, **arguments)
    assert table.cells[0].estimate == pytest.approx(24.45)
    assert any("already divided by 100" in note for note in table.notes)


async def test_blank_is_a_code_to_filter_on_and_has_its_label(monkeypatch, tmp_path):
    union = [
        ValueLabel(code="1", label="Union member"),
        ValueLabel(code="blank", label="Not applicable"),
    ]
    variables = [
        PumfVariable(name="UNION", width=1, values=union),
        PumfVariable(name="FINALWT", width=5, label="weight", values=[]),
    ]
    text = "UNION,FINALWT\n1,10\n3,20\n,40\n"

    async def table(codes: list[str]):
        result = await _tabulate_file(
            monkeypatch,
            tmp_path,
            _OTHER_PUMF,
            text,
            variables,
            rows=["UNION"],
            filters={"UNION": codes},
        )
        return {c.groups[0].label: c.estimate for c in result.cells}

    assert await table(["blank"]) == {"Not applicable": 40.0}
    assert await table(["01", "blank"]) == {"Union member": 10.0, "Not applicable": 40.0}
    assert await table(["1"]) == {"Union member": 10.0}


def test_pick_member_prefers_csv_and_asks_when_ambiguous():
    members = [
        ZipMember("data.dat", 0, 5_000_000, 8, 0),
        ZipMember("data_v2.csv", 0, 6_000_000, 8, 0),
        ZipMember("Documents/codebook.csv", 0, 40_000, 8, 0),
        ZipMember("PUMF_BSW.txt", 0, 80_000_000, 8, 0),
    ]
    assert tabulate._pick_member(members, None).name == "data_v2.csv"
    monthly = [ZipMember(f"pub0{m}25.csv", 0, 12_000_000, 8, 0) for m in (1, 2)]
    with pytest.raises(InvalidInput, match="pub0125.csv"):
        tabulate._pick_member(monthly, None)
    assert tabulate._pick_member(monthly, "pub0225.csv").name == "pub0225.csv"


async def test_member_errors_in_french():
    use_lang("fr")
    monthly = [ZipMember(f"pub0{m}25.csv", 0, 12_000_000, 8, 0) for m in (1, 2)]
    with pytest.raises(InvalidInput, match="plusieurs fichiers de données"):
        tabulate._pick_member(monthly, None)
    with pytest.raises(InvalidInput, match="Aucun fichier 'x.csv' dans le ZIP"):
        tabulate._pick_member(monthly, "x.csv")
    use_lang("en")
    with pytest.raises(InvalidInput, match="several data files"):
        tabulate._pick_member(monthly, None)


def test_census_2021_standard_error_matches_the_user_guide_example():
    # 2021 Census Individuals PUMF User Guide, ch. 3, Example 5: 16 group
    # estimates whose squared deviations sum to 48,195,757 -> SE 1,173.47.
    method = tabulate.variance_method("https://x/cen21_ind_98m0001x_part_rec21.zip")
    assert method is not None
    groups = [
        36084,
        32466,
        34953,
        33596,
        33823,
        34275,
        36084,
        34953,
        31787,
        35632,
        30657,
        31109,
        31787,
        35179,
        35406,
        34049,
    ]
    se = method.standard_error(33865.0, [float(g) for g in groups])
    assert se == pytest.approx(1173.47, abs=0.5)
    assert method.standard_error(33865.0, [1.0] * 15) is None  # a missing replicate: no SE


def test_shares_are_computed_per_replicate():
    rows = [("A", "1", 5, 30.0, 30.0, 40.0, 40.0), ("A", "2", 5, 70.0, 70.0, 60.0, 60.0)]
    estimates = [tabulate._estimates(r, 2, 2, "share") for r in rows]
    shares = tabulate._to_shares(rows, estimates, 2)
    assert shares == [[30.0, 40.0], [70.0, 60.0]]


def test_bootstrap_centres_on_the_full_sample_estimate():
    # EICS/CSWC guides, eq. (1): sum((X*(b) - X)^2) / 1000, X the full-sample estimate.
    method = tabulate.variance_method("https://x/n1/pub/89m0025x/2022001/2024.zip")
    assert method is not None and method.centre == "estimate"
    replicates = [101.0] * 500 + [99.0] * 500
    assert method.standard_error(100.0, replicates) == pytest.approx(1.0)
    assert method.standard_error(90.0, replicates) == pytest.approx(10.0499, abs=1e-3)


def test_replicate_weights_are_joined_from_a_separate_file(tmp_path):
    main_file = tmp_path / "main.txt"
    main_file.write_text("0000148  100\n0000235  200\n")  # PUMFID 1-5, PROV 6-7, WT 8-12
    bsw_file = tmp_path / "bsw.txt"
    bsw_file.write_text("00001  110   90\n00002  210  190\n")  # PUMFID, BSW1 6-10, BSW2 11-15
    main = tabulate.DataSource(
        main_file,
        True,
        {
            "PUMFID": PumfVariable(name="PUMFID", position=1, width=5, values=[]),
            "PROV": PumfVariable(name="PROV", position=6, width=2, values=[]),
            "WT": PumfVariable(name="WT", position=8, width=5, values=[]),
        },
    )
    bsw = tabulate.DataSource(
        bsw_file,
        True,
        {
            "PUMFID": PumfVariable(name="PUMFID", position=1, width=5, values=[]),
            "BSW1": PumfVariable(name="BSW1", position=6, width=5, values=[]),
            "BSW2": PumfVariable(name="BSW2", position=11, width=5, values=[]),
        },
    )
    rows, n, total = tabulate._run_query(
        main, ["PROV"], ["WT", "BSW1", "BSW2"], "total", None, {}, bsw, "PUMFID"
    )
    assert rows == [
        ("35", 1, 200.0, 200.0, 210.0, 210.0, 190.0, 190.0),
        ("48", 1, 100.0, 100.0, 110.0, 110.0, 90.0, 90.0),
    ]
    assert (n, total) == (2, 300.0)


def test_duckdb_failure_becomes_upstream_error(tmp_path):
    """A file DuckDB cannot read (here: a column the CSV lacks) is not a raw BinderException."""
    path = tmp_path / "data.csv"
    path.write_text(CSV)
    source = tabulate.DataSource(path, False, _vars())
    with pytest.raises(UpstreamError, match="could not be tabulated"):
        tabulate._run_query(source, ["NOT_A_COLUMN"], ["FINALWT"], "total", None, {})


def test_unreadable_data_file_becomes_upstream_error(tmp_path):
    source = tabulate.DataSource(tmp_path / "gone.csv", False, _vars())
    with pytest.raises(UpstreamError, match="could not be tabulated"):
        tabulate._run_query(source, ["PROV"], ["FINALWT"], "total", None, {})


_EICS_URL = "https://www150.statcan.gc.ca/n1/pub/89m0025x/2022001/2024.zip"


def _bootstrap_setup(monkeypatch, tmp_path, *, main_has_id: bool, layout_has_id: bool):
    """Stub the network and file layers so tabulate() reaches the replicate-id check."""
    method = tabulate.variance_method(_EICS_URL)
    assert method is not None and method.id_variable == "PUMFID"
    main_columns = {
        "PROV": PumfVariable(name="PROV", position=6, width=2, values=[]),
        "WTPM": PumfVariable(name="WTPM", position=8, width=5, values=[]),
    }
    if main_has_id:
        main_columns["PUMFID"] = PumfVariable(name="PUMFID", position=1, width=5, values=[])
    layout_columns = {
        name: PumfVariable(name=name, position=6 + i, width=5, values=[])
        for i, name in enumerate(method.replicates)
    }
    if layout_has_id:
        layout_columns["PUMFID"] = PumfVariable(name="PUMFID", position=1, width=5, values=[])
    main_path = tmp_path / "main.txt"
    main_path.write_text("0000148  100\n")

    async def load_codebook(url, lang="en", *, data_member=None):
        return list(main_columns.values()), [], False

    async def members(url):
        return [ZipMember("pumf_main.txt", 0, 5_000_000, 8, 0)], 1, False

    async def local_data_file(url, member, *, also_keep=(), also_extract=()):
        return main_path

    async def replicate_source(url, members, file_marker, main_path=None):
        return tabulate.DataSource(tmp_path / "bsw.txt", True, layout_columns)

    monkeypatch.setattr(tabulate.client, "load_codebook", load_codebook)
    monkeypatch.setattr(tabulate.client, "_members", members)
    monkeypatch.setattr(tabulate, "local_data_file", local_data_file)
    monkeypatch.setattr(tabulate, "_replicate_source", replicate_source)


@pytest.mark.parametrize(
    ("main_has_id", "layout_has_id", "where"),
    [(False, True, "main codebook"), (True, False, "bootstrap weight layout")],
)
async def test_missing_record_id_is_named_not_a_bare_key_error(
    monkeypatch, tmp_path, main_has_id, layout_has_id, where
):
    _bootstrap_setup(monkeypatch, tmp_path, main_has_id=main_has_id, layout_has_id=layout_has_id)
    with pytest.raises(InvalidInput, match=f"'PUMFID'.*{where}"):
        await tabulate.tabulate(_EICS_URL, rows=["PROV"], weight="WTPM")


async def test_missing_record_id_message_follows_lang(monkeypatch, tmp_path):
    _bootstrap_setup(monkeypatch, tmp_path, main_has_id=False, layout_has_id=True)
    with pytest.raises(InvalidInput, match="'PUMFID'.*dictionnaire principal"):
        await tabulate.tabulate(_EICS_URL, rows=["PROV"], weight="WTPM", lang="fr")
    use_lang("en")


_MAIN = ZipMember("Data/pumf_main.txt", 0, 0, 8, 0)
_BSW = ZipMember("Data/pumf_bsw.txt", 0, 0, 8, 0)


def _eics_zip() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(_MAIN.name, "main rows\n")
        archive.writestr(_BSW.name, "bootstrap rows\n")
    return buffer.getvalue()


async def test_two_members_of_one_zip_share_one_download(httpx_mock, monkeypatch, tmp_path):
    # EICS and CSWC need the data file and then the bootstrap weights from the
    # same ZIP; each used to download the whole archive again.
    monkeypatch.setattr(tabulate.config, "get_pumf_cache_dir", lambda: tmp_path)
    httpx_mock.add_response(url=_EICS_URL, content=_eics_zip())

    main_path = await tabulate.local_data_file(_EICS_URL, _MAIN, also_extract=(_BSW,))
    bsw_path = await tabulate.local_data_file(_EICS_URL, _BSW, also_keep=(main_path,))

    assert main_path.read_text() == "main rows\n"
    assert bsw_path.read_text() == "bootstrap rows\n"
    assert len(httpx_mock.get_requests(url=_EICS_URL)) == 1
    assert not list(tmp_path.rglob("*.part"))  # the archive is not left behind


async def test_concurrent_calls_for_members_of_one_zip_join_one_download(
    httpx_mock, monkeypatch, tmp_path
):
    monkeypatch.setattr(tabulate.config, "get_pumf_cache_dir", lambda: tmp_path)
    httpx_mock.add_response(url=_EICS_URL, content=_eics_zip())

    main_path, bsw_path = await asyncio.gather(
        tabulate.local_data_file(_EICS_URL, _MAIN, also_extract=(_BSW,)),
        tabulate.local_data_file(_EICS_URL, _BSW),
    )

    assert main_path.read_text() == "main rows\n"
    assert bsw_path.read_text() == "bootstrap rows\n"  # its own file, not the main one
    assert len(httpx_mock.get_requests(url=_EICS_URL)) == 1


async def test_download_redirect_off_the_allowed_hosts_is_refused(
    httpx_mock, monkeypatch, tmp_path
):
    monkeypatch.setattr(tabulate.config, "get_pumf_cache_dir", lambda: tmp_path)
    httpx_mock.add_response(
        url=_EICS_URL, status_code=302, headers={"location": "https://files.example.net/2024.zip"}
    )

    with pytest.raises(UpstreamError, match="not followed"):
        await tabulate.local_data_file(_EICS_URL, _MAIN)

    assert [str(r.url) for r in httpx_mock.get_requests()] == [_EICS_URL]
    assert not list(tmp_path.rglob("*.part"))


@pytest.mark.parametrize("variant", ["?x=1", "#a", "?", "?x=1#b"])
def test_one_address_per_zip(variant):
    assert client._check_url(_EICS_URL + variant) == client._check_url(_EICS_URL)
    encoded = _EICS_URL.replace("/n1/", "/%6e1/")
    assert client._check_url(encoded) == client._check_url(_EICS_URL)


async def test_a_fourth_download_is_refused_while_three_run(httpx_mock, monkeypatch, tmp_path):
    monkeypatch.setattr(tabulate.config, "get_pumf_cache_dir", lambda: tmp_path)
    gate = asyncio.Event()
    running = {str(i): asyncio.create_task(gate.wait()) for i in range(3)}
    monkeypatch.setattr(tabulate, "_downloads", running)

    with pytest.raises(UpstreamUnavailable, match="Try again in a minute"):
        await tabulate.local_data_file(_EICS_URL, _MAIN)

    gate.set()
    await asyncio.gather(*running.values())
    httpx_mock.add_response(url=_EICS_URL, content=_eics_zip())
    path = await tabulate.local_data_file(_EICS_URL, _MAIN)
    assert path.read_text() == "main rows\n"


def _cache_file(path, size, age_seconds):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    stamp = time.time() - age_seconds
    os.utime(path, (stamp, stamp))
    return path


def test_cache_cap_removes_oldest_files_but_never_the_target_or_part_files(monkeypatch, tmp_path):
    monkeypatch.setattr(tabulate.config, "get_pumf_cache_max_bytes", lambda: 15)
    oldest = _cache_file(tmp_path / "a" / "old.csv", 10, 400)
    target = _cache_file(tmp_path / "b" / "target.csv", 10, 300)  # older than `newer`
    newer = _cache_file(tmp_path / "c" / "newer.csv", 10, 100)
    partial = _cache_file(tmp_path / "d" / "archive.zip.part", 500, 900)
    in_progress = _cache_file(tmp_path / "e" / "data.csv.part", 500, 800)

    tabulate._enforce_cache_cap(tmp_path, target)

    assert target.exists()  # the file this call is about to read stays, though not newest
    assert not oldest.exists()
    assert not newer.exists()  # still over the cap, so the next-oldest goes
    assert partial.exists()  # another call's download in progress
    assert in_progress.exists()


def test_cache_cap_also_keeps_files_the_same_call_still_needs(monkeypatch, tmp_path):
    monkeypatch.setattr(tabulate.config, "get_pumf_cache_max_bytes", lambda: 5)
    main = _cache_file(tmp_path / "a" / "main.txt", 10, 500)
    other = _cache_file(tmp_path / "b" / "other.txt", 10, 400)
    replicates = _cache_file(tmp_path / "c" / "bsw.txt", 10, 300)

    tabulate._enforce_cache_cap(tmp_path, replicates, main)

    assert main.exists() and replicates.exists()
    assert not other.exists()


def test_cache_cap_survives_a_file_it_cannot_remove(monkeypatch, tmp_path, caplog):
    """Windows refuses to delete a file a reader has open; that must not fail the call."""
    monkeypatch.setattr(tabulate.config, "get_pumf_cache_max_bytes", lambda: 5)
    locked = _cache_file(tmp_path / "a" / "locked.csv", 10, 500)
    removable = _cache_file(tmp_path / "b" / "removable.csv", 10, 400)
    target = _cache_file(tmp_path / "c" / "target.csv", 10, 100)
    real_unlink = Path.unlink

    def unlink(self, missing_ok=False):
        if self.name == "locked.csv":
            raise PermissionError("[WinError 32] file in use")
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)

    with caplog.at_level(logging.WARNING):
        tabulate._enforce_cache_cap(tmp_path, target)

    assert locked.exists()
    assert not removable.exists()  # eviction went on past the locked file
    assert target.exists()
    assert "locked.csv" in caplog.text


async def test_total_of_a_variable_is_its_weighted_sum(monkeypatch, tmp_path):
    variables = [
        PumfVariable(name="TOTINC", width=8, values=[]),
        PumfVariable(name="WEIGHT", width=16, label="weight", values=[]),
    ]
    text = "TOTINC,WEIGHT\n40000,10\n60000,30\n88888888,10\n99999999,10\n"
    arguments = {"rows": [], "value_variable": "TOTINC"}
    table = await _tabulate_file(
        monkeypatch, tmp_path, _OTHER_PUMF, text, variables, statistic="total", **arguments
    )
    # It used to answer 60, the number of people, under value_variable TOTINC.
    assert [(c.estimate, c.unweighted_n) for c in table.cells] == [(2_200_000.0, 2)]
    assert any("weighted sum of TOTINC, not a number of people" in n for n in table.notes)
    assert any("the total leaves out TOTINC's reserve codes" in n for n in table.notes)
    with pytest.raises(InvalidInput, match="takes no value_variable"):
        await _tabulate_file(
            monkeypatch, tmp_path, _OTHER_PUMF, text, variables, statistic="share", **arguments
        )


_PROVINCES = [ValueLabel(code="35", label="Ontario"), ValueLabel(code="48", label="Alberta")]
_HOURS = [
    ValueLabel(code="001-990", label="Hours"),
    ValueLabel(code="blank", label="Not applicable"),
]


def _filtered(monkeypatch, tmp_path, filters, **arguments):
    variables = [
        PumfVariable(name="PROV", width=2, values=_PROVINCES),
        PumfVariable(name="HOURS", width=3, values=_HOURS),
        PumfVariable(name="FINALWT", width=5, label="weight", values=[]),
    ]
    text = "PROV,HOURS,FINALWT\n48,40,10\n35,35,20\n59,,40\n"
    return _tabulate_file(
        monkeypatch, tmp_path, _OTHER_PUMF, text, variables, rows=[], filters=filters, **arguments
    )


@pytest.mark.parametrize("codes", [["AB"], ["48", "99"]])
async def test_a_filter_code_that_does_not_exist_is_refused(monkeypatch, tmp_path, codes):
    # Gave weighted_total 0, or Alberta alone, without a word until 2026-12-26.
    with pytest.raises(InvalidInput, match="35 = Ontario; 48 = Alberta"):
        await _filtered(monkeypatch, tmp_path, {"PROV": codes})


async def test_a_code_the_codebook_leaves_out_still_filters(monkeypatch, tmp_path):
    table = await _filtered(monkeypatch, tmp_path, {"PROV": ["048", "59"]})
    assert table.weighted_total == 50.0


async def test_a_number_in_a_range_is_not_checked_against_the_range(monkeypatch, tmp_path):
    table = await _filtered(monkeypatch, tmp_path, {"HOURS": ["40", "blank"]})
    assert table.weighted_total == 50.0
    assert not any("No record" in note for note in table.notes)
    for code in ("41", "001-990"):
        table = await _filtered(monkeypatch, tmp_path, {"HOURS": [code]})
        assert f"No record of the file has HOURS = {code}." in table.notes
        assert any("not an estimate of zero" in note for note in table.notes)


async def test_a_dwelling_amount_says_it_is_averaged_over_people(monkeypatch, tmp_path):
    maintainer = [ValueLabel(code="0", label="no"), ValueLabel(code="1", label="yes")]
    variables = [
        PumfVariable(name="VALUE", width=8, values=[]),
        PumfVariable(name="PRIHM", width=1, values=maintainer),
        PumfVariable(name="WEIGHT", width=16, label="weight", values=[]),
    ]
    arguments = {"rows": [], "statistic": "mean", "value_variable": "VALUE"}
    # A household of three in a home worth 900,000, and one of one in a home worth 300,000.
    text = "VALUE,PRIHM,WEIGHT\n900000,1,1\n900000,0,1\n900000,0,1\n300000,1,1\n"
    people = await _tabulate_file(monkeypatch, tmp_path, _OTHER_PUMF, text, variables, **arguments)
    assert people.cells[0].estimate == 750000.0
    assert any("one record per person" in note for note in people.notes)
    homes = await _tabulate_file(
        monkeypatch,
        tmp_path,
        _OTHER_PUMF,
        text,
        variables,
        filters={"PRIHM": ["1"]},
        **arguments,
    )
    assert homes.cells[0].estimate == 600000.0
    assert not any("one record per person" in note for note in homes.notes)
