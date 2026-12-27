"""How shared/wfs.py turns an upstream HTTP error into a typed error."""

import httpx
import pytest

from maplestats_mcp.shared import wfs
from maplestats_mcp.shared.errors import UpstreamError, UpstreamUnavailable


@pytest.mark.parametrize(
    ("status", "title", "expected"),
    [
        (502, "502 Bad Gateway", UpstreamError),
        # The federal closure notice is an outage, not a request the server refused.
        (403, "Cyber message - Canada.ca", UpstreamUnavailable),
    ],
)
def test_wfs_html_error_page_is_reduced_to_its_title(status, title, expected):
    request = httpx.Request("GET", "https://wfs.example/ows")
    page = f"<html>\n<head><title>{title}</title></head>\n<body><h1>x</h1></body>\n</html>"
    response = httpx.Response(status, text=page, request=request)
    with pytest.raises(expected, match=title) as raised:
        wfs._raise_for_status_error(
            httpx.HTTPStatusError("error", request=request, response=response), "layer query"
        )
    assert "<" not in str(raised.value)


async def test_wfs_html_page_with_http_200_is_not_json_not_a_timeout(httpx_mock):
    config = wfs.WfsConfig("wfs_test", "https://wfs.example/ows", 100.0, 100.0)
    httpx_mock.add_response(
        url=httpx.URL(
            config.base_url, params=wfs._feature_params("a:b", None, None, None, None, 1, 0)
        ),
        headers={"Content-Type": "text/html"},
        text="<html><head><title>Service maintenance</title></head><body>Back soon</body></html>",
    )
    with pytest.raises(
        UpstreamError, match=r"did not return JSON \(it starts: Service maintenance\)"
    ):
        await wfs.get_features(config, "a:b", count=1)
