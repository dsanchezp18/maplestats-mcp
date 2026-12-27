from __future__ import annotations

import pytest

from maplestats_mcp.shared.envelope import (
    STATCAN_LICENCE,
    make_provenance,
)
from maplestats_mcp.shared.models import Provenance


def test_make_provenance_stamps_required_fields():
    prov = make_provenance(
        source="test-source", url="https://example.invalid/x", cached=True, schema_name="test.Model"
    )
    assert prov.source == "test-source"
    assert prov.cached is True
    assert prov.schema_name == "test.Model"
    assert prov.queried_at is not None


@pytest.mark.parametrize(
    ("source", "url"),
    [
        ("statcan-wds", "https://www150.statcan.gc.ca/t1/wds/rest/x"),
        ("statcan_sdg", "https://example.github.io/x"),
        ("other-module", "https://www12.statcan.gc.ca/x"),
    ],
)
def test_statcan_results_carry_the_open_licence_note(source, url):
    prov = make_provenance(source=source, url=url, cached=False, schema_name="t.M")
    assert prov.licence is not None
    assert "Statistics Canada Open Licence" in prov.licence
    assert "https://www.statcan.gc.ca/en/reference/licence" in prov.licence
    assert "Source: Statistics Canada." in prov.licence


def test_the_no_endorsement_rule_is_stated_once_for_every_licence():
    # It was in every StatCan result's licence text; the server instructions,
    # read once per session, now state it for all publishers.
    from maplestats_mcp.server import SERVER_INSTRUCTIONS

    flat = " ".join(SERVER_INSTRUCTIONS.split())
    assert "never present adapted or summarised data as endorsed by the publisher" in flat


def test_english_provenance_is_unchanged_by_default():
    prov = make_provenance(source="statcan-wds", url="https://x", cached=False, schema_name="t")
    assert prov.licence == STATCAN_LICENCE
    assert prov.reproduce == Provenance.model_fields["reproduce"].default


def test_other_sources_have_no_licence_note():
    prov = make_provenance(
        source="boc-valet", url="https://www.bankofcanada.ca/x", cached=False, schema_name="t.M"
    )
    assert prov.licence is None


def test_french_provenance_translates_a_known_licence():
    prov = make_provenance(
        source="boc",
        url="https://www.bankofcanada.ca/valet",
        cached=False,
        schema_name="t",
        lang="fr",
    )
    assert prov.licence is not None
    assert prov.licence.startswith("Conditions d'utilisation de la Banque du Canada")
    assert " : indiquer" in prov.licence
    ogl = make_provenance(source="cer", url="https://x", cached=False, schema_name="t", lang="fr")
    assert ogl.licence is not None and "Licence du gouvernement ouvert – Canada" in ogl.licence
    english = make_provenance(source="cer", url="https://x", cached=False, schema_name="t")
    assert english.licence is not None and english.licence.startswith("Open Government Licence")
