"""lang="fr" for the CWFIS module: French errors, labels and provenance; English unchanged."""

from __future__ import annotations

import re

from maplestats_mcp.modules.cwfis import client, constants

WFS = re.compile(re.escape(constants.WFS_URL) + r"\?.*")


def _collection(*props: dict) -> dict:
    return {
        "type": "FeatureCollection",
        "features": [{"type": "Feature", "geometry": None, "properties": p} for p in props],
        "numberMatched": len(props),
    }


async def test_fire_danger_english_is_unchanged(httpx_mock):
    httpx_mock.add_response(url=WFS, json=_collection({"GRIDCODE": 3}))
    danger = await client.get_fire_danger(latitude=50.0, longitude=-120.0)
    assert danger.danger_class == "Very High"
    assert danger.provenance.freshness == "current-day fire danger rating grid"
