import pytest

from maplestats_mcp.modules.ckan import pdf_search
from maplestats_mcp.shared.errors import InvalidInput


async def test_a_linked_pdf_needs_an_allowed_host_and_robots(httpx_mock):
    with pytest.raises(InvalidInput, match="file hosts"):
        await pdf_search.search_pdf("bc", "https://example.org/a.pdf", "revenue")
    httpx_mock.add_response(
        url="https://www2.gov.bc.ca/robots.txt", text="User-agent: *\nDisallow: /assets/*.pdf$\n"
    )
    with pytest.raises(InvalidInput, match="robots"):
        await pdf_search.search_pdf("bc", "https://www2.gov.bc.ca/assets/a.pdf", "revenue")
