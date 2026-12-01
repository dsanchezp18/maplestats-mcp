"""The Fiscal Monitor table parser."""

from __future__ import annotations

from maplestats_mcp.modules.finance_canada.monitor import parse_issue

HEAD = """
<table><caption>Table 2 Revenues</caption>
<thead><tr><th></th><th>September 2025</th><th>September 2026</th></tr></thead>
<tbody>
"""


def test_a_spanning_heading_row_names_the_section() -> None:
    html = HEAD + (
        '<tr><th colspan="3">Income taxes</th></tr>'
        "<tr><th>Personal</th><td>18,217</td><td>20,024</td></tr>"
        "</tbody></table>"
    )
    rows = parse_issue(html)[0].rows
    assert rows == [
        {
            "row": "Personal",
            "September 2025": 18217,
            "September 2026": 20024,
            "section": "Income taxes",
        }
    ]


def test_a_label_with_empty_cells_is_a_heading_not_a_row() -> None:
    # The September 2026 issue writes headings this way (checked 2026-12-01).
    html = HEAD + (
        "<tr><th>Tax revenues</th><td></td><td></td></tr>"
        "<tr><th>Income taxes</th><td></td><td></td></tr>"
        "<tr><th>Personal</th><td>18,217</td><td>20,024</td></tr>"
        "</tbody></table>"
    )
    rows = parse_issue(html)[0].rows
    assert [r["row"] for r in rows] == ["Personal"]
    assert rows[0]["section"] == "Income taxes"
