"""Live smoke test for the OSFI returns (open.canada.ca DataStore only, no file download)."""

from __future__ import annotations

import asyncio

from maplestats_mcp.modules.osfi import client


async def main() -> None:
    returns = await client.list_returns("banks")
    print("returns", returns.returned_count)
    points = await client.search_data_points("banks:M4", "total assets", limit=3)
    print("data points", points.ref_date, points.total_matched)
    data = await client.get_data("banks:M4", "0488", latest_n=3)
    print("data", [(row.ref_date, row.value) for row in data.rows])
    assert returns.returns and points.data_points and len(data.rows) == 3


if __name__ == "__main__":
    asyncio.run(main())
