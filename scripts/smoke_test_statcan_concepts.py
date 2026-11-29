"""Live smoke test for the statcan.concepts module's client.py: calls the real
list of standards on www.statcan.gc.ca and IMDB's definition pages on www23
(not mocks), per AGENTS.md's "lesson from auditing the StatCan module".

Checked against the pages as read on 2026-11-29: tenure of private household
(variable 80680), core housing need (classification 1323783, one level, so its
categories carry definitions), census family (statistical unit 32746) and the
Classification of Instructional Programs (1420413, three levels).

Usage:
    uv run python scripts/smoke_test_statcan_concepts.py
"""

from __future__ import annotations

import asyncio
import sys

from _smoke_common import skip_outage, verdict

from maplestats_mcp.modules.statcan.concepts import client
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamUnavailable


async def main() -> int:
    ok = True
    try:
        everything = await client.search(limit=100)
        print(f"OK: search() -> {everything.total_matched} standards")
        ok &= everything.total_matched > 350  # 424 on 2026-11-29
        for kind in ("variable", "classification", "statistical_unit"):
            of_kind = await client.search(kind=kind, limit=1)
            print(f"  {kind}: {of_kind.total_matched}")
            ok &= of_kind.total_matched > 20  # 165, 226 and 33 on 2026-11-29

        tenure = await client.search("tenure")
        print("OK: search('tenure') ->", [c.concept_id for c in tenure.concepts])
        ok &= tenure.concepts[0].concept_id == "variable-80680"

        french = await client.search("logement privé", lang="fr", limit=3)
        print("OK: search('logement privé', fr) ->", [c.title for c in french.concepts])
        ok &= french.total_matched > 0 and "é" in french.concepts[0].title

        units = await client.search(kind="statistical_unit", subject="housing")
        print(f"OK: search(kind=statistical_unit, subject=housing) -> {units.total_matched}")
        ok &= 0 < units.total_matched < 33

        variable = await client.get_definition("variable-80680")
        print("OK: get_definition(variable-80680) ->", variable.title, variable.date_modified)
        ok &= variable.sections[0].heading == "Definition"
        ok &= "owns or rents" in variable.sections[0].text
        ok &= bool(variable.classifications) and bool(variable.versions)
        ok &= variable.status is not None and variable.date_modified is not None

        classification = await client.get_definition("classification-1323783")
        print("OK: get_definition(classification-1323783) ->", classification.categories)
        ok &= [c.code for c in classification.categories] == ["1", "2"]
        ok &= all(c.definition for c in classification.categories)

        unit = await client.get_definition("unit-32746")
        print("OK: get_definition(unit-32746) ->", unit.title, len(unit.versions), "versions")
        ok &= unit.kind == "statistical_unit" and len(unit.versions) > 2

        large = await client.get_definition("classification-1420413")
        print("OK: get_definition(classification-1420413) ->", large.provenance.limits)
        ok &= len(large.categories) > 40 and large.categories[0].code == "01."
        ok &= "rdaas_" in (large.provenance.limits or "")

        fr = await client.get_definition("variable-80680", lang="fr")
        print("OK: get_definition(variable-80680, fr) ->", fr.title, "|", fr.sections[0].heading)
        # The French pages are windows-1252 with no charset: accents must survive.
        ok &= fr.sections[0].heading == "Définition" and "�" not in fr.model_dump_json()

        try:
            await client.get_definition("variable-999999999")
            print("FAIL: an unknown id returned a definition")
            ok = False
        except NotFound as exc:
            print("OK: unknown id ->", exc)
        try:
            await client.get_definition("tenure")
            ok = False
        except InvalidInput as exc:
            print("OK: a title is refused ->", str(exc)[:80])
    except UpstreamUnavailable as exc:
        skip_outage("StatCan's concept pages", exc)
    return verdict("STATCAN CONCEPTS", ok)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
