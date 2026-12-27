"""The archive tools only build www12 URLs; they must say when www12 is blocked."""

from __future__ import annotations

from maplestats_mcp.modules.statcan.census_profile_archive import client, constants


async def test_download_link_notes_the_cloudflare_challenge(httpx_mock, cloudflare_challenge):
    httpx_mock.add_response(url=constants.REACHABILITY_URL, **cloudflare_challenge)
    result = await client.get_download_link(2016, "canada_provinces_territories", "csv")
    assert result.url.startswith("https://www12.statcan.gc.ca/")
    assert result.provenance.limits is not None
    assert "Cloudflare" in result.provenance.limits
    assert "17100123" in result.provenance.limits


async def test_blocked_note_follows_lang(httpx_mock, cloudflare_challenge):
    httpx_mock.add_response(url=constants.REACHABILITY_URL, **cloudflare_challenge)
    result = await client.get_download_link(2016, "canada_provinces_territories", "csv", "fr")
    assert result.provenance.limits == constants.BLOCKED_NOTE_FR
    assert "vérification de sécurité Cloudflare :" in result.provenance.limits
    english = await client.list_geography_levels(2016)
    assert english.provenance.limits == constants.BLOCKED_NOTE
