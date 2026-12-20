"""Live smoke test for individuals with significant control (ised/control).

Needs MAPLE_ISED_API_KEY. The first run downloads Corporations Canada's
`expanded` bulk export (about 500 MB gzipped) into MAPLE_ISED_CONTROL_CACHE_DIR.
Without a key the run is reported as skipped (exit 75), not passed.

The module was written before a live file was seen; this run is what checks
the key header, the field names and how relationships name their parties.
"""

from __future__ import annotations

import asyncio
import sys

from _smoke_common import SKIPPED_EXIT

from maplestats_mcp import config
from maplestats_mcp.modules.ised.control import client
from maplestats_mcp.shared.errors import InvalidInput, NotFound

# Shown with a 51-75% shareholding in Patrick Little's explorer (snapshot 2026-12-12).
_KNOWN_CORPORATION = "10577596"
# A business corporation's business number, resolved through ised_corporations.
_KNOWN_BUSINESS_NUMBER = "720571892"


async def main() -> int:
    if config.get_ised_api_key() is None:
        print("SKIP: MAPLE_ISED_API_KEY is not set")
        return SKIPPED_EXIT

    result = await client.get_corporation_control(_KNOWN_CORPORATION, include_bods=True)
    print(f"OK: snapshot {result.snapshot_date}, {result.legal_name!r}, {result.legislation!r}")
    if not result.legal_name:
        print("FAIL: no legal name (corporateName.legalName not where expected)")
        return 1
    if not result.bods_statements:
        print("FAIL: no controlStatements for a corporation shown with one")
        return 1
    named = [person for person in result.individuals if person.name]
    if not named:
        print("FAIL: no named individual; relationships may name parties another way")
        print(result.bods_statements[:3])
        return 1
    if not any(i.share_minimum is not None for p in named for i in p.interests):
        print("FAIL: no share range on any interest")
        return 1
    print(f"OK: {len(named)} named individual(s), {len(result.notes)} note(s)")

    by_bn = await client.get_corporation_control(_KNOWN_BUSINESS_NUMBER)
    if by_bn.corporation_number != result.corporation_number:
        print("FAIL: business-number lookup gave a different corporation")
        return 1
    print("OK: business number resolves")

    fr = await client.get_corporation_control(_KNOWN_CORPORATION, lang="fr")
    print(f"OK: French limits: {(fr.provenance.limits or '')[:60]!r}")

    try:
        await client.get_corporation_control("1")
        print("FAIL: corporation 1 was found")
        return 1
    except NotFound:
        print("OK: unknown corporation raises NotFound")
    try:
        await client.get_corporation_control("Some Person")
        print("FAIL: a name was accepted")
        return 1
    except InvalidInput:
        print("OK: a name raises InvalidInput")

    print("ISED-CONTROL SMOKE TEST PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
