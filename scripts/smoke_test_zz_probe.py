"""Temporary: live steps for aer and senate, plus the answers themselves. Never merged."""
import asyncio, subprocess, sys
from datetime import date
from maplestats_mcp.modules.aer import client as aer
from maplestats_mcp.modules.senate import client as senate

async def main():
    for today in (date(2026, 12, 31), date(2027, 1, 1)):
        aer._today = lambda t=today: t
        for args in ((2026, None), (2026, 10), (2026, 11), (2026, 12), (2025, None), (2025, 12), (2023, None)) + (((2027, None), (2027, 1)) if today.year == 2027 else ()):
            for lang in ("en", "fr"):
                r = await aer.get_well_licence_archive_link(*args, lang=lang)
                print("AER", today, args, lang, r.exists, r.size_bytes, r.note)
    for lang in ("en", "fr"):
        for call in (senate.list_votes(lang=lang), senate.get_vote(702799, "45-1", lang=lang)):
            try:
                print("SENATE", lang, (await call).model_dump_json()[:400])
            except Exception as e:
                print("SENATE", lang, type(e).__name__, e)
asyncio.run(main()); sys.stdout.flush()
code = subprocess.run([sys.executable, "scripts/smoke_test_modules.py", "aer", "senate"]).returncode
print("module steps exit", code)
sys.exit(0)
