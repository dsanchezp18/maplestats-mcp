"""Tests for elections_financial_returns/contributions.py.

The bodies are cut from live answers of 2026-11-29 (see contributions.py's docstring):
the 302 address that carries the portal's count, the Windows-1252 JSON export in
English and French, the form's `errorType`/`errorMsg` script for "no records" and for a
refusal, and the party list. The party, recipient, report and date values are the
register's own; contributor names, cities and postal codes are invented, since a test
has no need to repeat real people.
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest

from maplestats_mcp.modules.elections_financial_returns import constants, contributions
from maplestats_mcp.shared import cache as cache_module
from maplestats_mcp.shared.errors import InvalidInput, UpstreamError, UpstreamUnavailable


@pytest.fixture(autouse=True)
def _reset_state():
    cache_module._caches.clear()
    contributions._client.cookies.clear()
    # A lock binds to the first event loop that contends for it; each test has its own.
    contributions._SESSION_LOCK = asyncio.Lock()
    yield


_INDEX = contributions._index_url("1", "en")
_INDEX_FR = contributions._index_url("1", "fr")
_QUERY_ID = "27b1dd055bd047018351570cccc62a3a"


def _location(total: int, lang: str = "EN") -> str:
    pages = max(1, -(-total // 200))
    return (
        f"/WPAPPS/WPF/{lang}/CCS/ContributionReport?returnStatus=1&reportOption=5"
        f"&queryId={_QUERY_ID}&sortDirection=asc&sortOrder=0%2C1%2C2&totalRecordFound={total}"
        f"&current200Page=1&total200Pages={pages}&reportExists=True&displaySorting=True"
    )


def _download(total: int, lang: str = "en") -> str:
    pages = max(1, -(-total // 200))
    return (
        f"{constants.CONTRIBUTIONS_URLS[lang]}/Download?returnStatus=1&reportOption=5"
        f"&queryId={_QUERY_ID}&current200Page=1&total200Pages={pages}"
        f"&totalRecordFound={total}&downloadFormat=3"
    )


def _row(last: str, first: str, received: str, money: str, **changes: str) -> dict[str, str]:
    row = {
        "Client_id": "53772",
        "Contributor_last_name": last,
        "Contributor_first_name": first,
        "Contributor_middle_initial": "",
        "City": "Sainte-Exemple",
        "Province": "QC",
        "Postal_code": "X0X0X0",
        "Political_party": "Bloc Québécois",
        "Recipient_last_name": "Bloc Québécois Montcalm",
        "Recipient_first_name": "",
        "Recipient_middle_initial": "",
        "Date_received": received,
        "Fiscal_year_or_event_date": "Dec 31, 2024",
        "Financial_report": "Registered Association's Financial Transactions Return (2019)",
        "Part_No_of_the_return": "Part 2a",
        "Type_of_contributor": "Individuals",
        "Monetary": money,
        "Non_monetary": "0",
    }
    row.update(changes)
    return row


def _export(rows: list[dict[str, str]]) -> bytes:
    """An export as the portal sends it: Windows-1252 bytes with no charset named."""
    body = {
        "EXPORT_HEADER": [
            {
                "DATE": "Nov 29, 2026 01:02",
                "TITLE": "Contributions - Details",
                "RETURN_STATUS": "Data_as_submitted",
            }
        ],
        "DETAIL_DATA": rows,
    }
    return json.dumps(body, ensure_ascii=False).encode("cp1252")


# The French export's key for each English one (every one read from a live answer of
# 2026-11-29), and its month abbreviations for the months the test rows use.
_FR_KEYS = {en: fr for en, fr in contributions._KEYS.values()} | {
    "Client_id": "Identifiant_client",
    "Postal_code": "Code_postal",
}
_FR_MONTHS = {"Jan": "janv.", "Feb": "févr.", "Mar": "mars", "Dec": "déc."}


def _french_row(row: dict[str, str]) -> dict[str, str]:
    """The row as the French export writes it: French keys and dates, decimal commas."""
    out: dict[str, str] = {}
    for key, value in row.items():
        if key in ("Monetary", "Non_monetary"):
            value = value.replace(".", ",")
        elif key in ("Date_received", "Fiscal_year_or_event_date"):
            parts = re.fullmatch(r"(\w{3}) (\d+), (\d{4})", value)
            if parts:
                value = f"{int(parts.group(2))} {_FR_MONTHS[parts.group(1)]} {parts.group(3)}"
        out[_FR_KEYS[key]] = value
    return out


def _export_fr(rows: list[dict[str, str]]) -> bytes:
    """The French twin of _export, from the same English rows."""
    body = {
        "RUBRIQUE_EXPORTER": [{"DATE": "29 nov. 2026 01:03", "TITRE": "Contributions - Détails"}],
        "DONNÉES_DÉTAIL": [_french_row(row) for row in rows],
    }
    return json.dumps(body, ensure_ascii=False).encode("cp1252")


_ROWS = [
    _row("Exemple", "Camille", "Jan 25, 2024", "40"),
    _row("Exemple", "Camille", "Mar 19, 2024", "91.90"),
    _row("Exemplefort", "Dominique", "Feb 15, 2024", "400"),
    _row(
        "Exemple",
        "Alex",
        "Feb 01, 2024",
        "100",
        Recipient_last_name="Bloc Québécois Montcalm-Nord",
        Province="ON",
    ),
]

_FR_EXPORT = (
    '{"RUBRIQUE_EXPORTER":[{"DATE":"29 nov. 2026 01:03","TITRE":"Contributions - Détails",'
    '"STATUT_DU_RAPPORT":"Données_telles_que_soumises"}],"DONNÉES_DÉTAIL":['
    '{"Identifiant_client":"53772","Nom_de_famille_du_donateur":"Exemple",'
    '"Prénom_du_donateur":"Camille","Initiale_du_donateur":"","Ville":"Sainte-Exemple",'
    '"Province":"QC","Code_postal":"X0X0X0","Parti_politique":"Bloc Québécois",'
    '"Nom_de_famille_du_destinataire":"Bloc Québécois Montcalm","Prénom_du_destinataire":"",'
    '"Initiale_du_destinataire":"","Date_reçue":"15 févr. 2024",'
    '"L_exercice_ou_la_date_de_l_événement":"31 déc. 2024",'
    '"Rapports_financiers":"Rapport financier d\'une association enregistrée (2019)",'
    '"No_de_partie_du_rapport":"Partie 2a","Type_de_donatour":"Particuliers",'
    '"Monétaire":"40","Non_monétaire":"0"}]}'
).encode("cp1252")


# The form's party list in each language (ids and labels from the live forms of 2026-11-29,
# cut to six parties). The ids are the same in both languages but the order is not, and
# two parties share one French label.
_PARTIES = {
    "en": [
        ("10", "Bloc Québécois"),
        ("28", "Conservative Party of Canada"),
        ("1", "Liberal Party of Canada"),
        ("30", "Libertarian Party of Canada"),
        ("80", "The United Party of Canada"),
        ("40", "United Party of Canada"),
    ],
    "fr": [
        ("40", "Parti Uni du Canada"),
        ("80", "Parti Uni du Canada"),
        ("1", "Parti libéral du Canada"),
        ("30", "Parti Libertarien du Canada"),
        ("28", "Parti conservateur du Canada"),
        ("10", "Bloc Québécois"),
    ],
}


def _options(lang: str) -> str:
    """The party <option>s as the portal writes them: accents as numeric entities."""
    return "\n".join(
        f'<option value="{id_}">'
        + "".join(f"&#{ord(c)};" if ord(c) > 127 else c for c in label)
        + "</option>"
        for id_, label in _PARTIES[lang]
    )


def _form_page(kind: str = "", message: str = "", title: str = "", lang: str = "en") -> str:
    """The search form as it comes back with HTTP 200, with the script the portal writes."""
    return f"""<html><body><main>
<script>
    jQuery(function () {{
        $(function () {{
            // load values
            errorMsg = "{message}";
            errorTitle = "{title}";
            errorType = "{kind}";
            $("#error_modal_title").html(errorTitle);
        }})
    }})
</script>
<form action="/WPAPPS/WPF/EN/CCS/Index?returnStatus=1&amp;reportOption=5" method="post">
<select id="EntityList" name="EntityTypeIds"><option value="1">Candidates</option></select>
<select id="PartyList" name="SelectedPartyIds">
{_options(lang)}
</select>
<input type="text" name="ContributorLastName" id="ContributorLastName" value="" />
</form></main></body></html>"""


_NO_RECORDS = _form_page(
    "info", "No records were found that match the specified search criteria", "Information"
)

_ASSOCIATION: dict[str, Any] = {
    "recipient_type": "registered_associations",
    "date_from": "2024-01-01",
    "date_to": "2024-03-31",
}


def _mock_search(
    httpx_mock, rows: list[dict[str, str]], total: int | None = None, lang: str = "en"
) -> None:
    count = len(rows) if total is None else total
    httpx_mock.add_response(
        url=_INDEX_FR if lang == "fr" else _INDEX,
        method="POST",
        status_code=302,
        headers={"location": _location(count, lang.upper())},
    )
    httpx_mock.add_response(
        url=_download(count, lang),
        content=_export_fr(rows) if lang == "fr" else _export(rows),
        headers={"content-type": "application/json"},
    )


def _posts(httpx_mock) -> list[dict[str, list[str]]]:
    """The form of every POST sent, oldest first."""
    return [
        parse_qs(r.content.decode(), keep_blank_values=True)
        for r in httpx_mock.get_requests()
        if r.method == "POST"
    ]


def _posted(httpx_mock) -> dict[str, list[str]]:
    return _posts(httpx_mock)[0]


async def test_search_reads_the_export_newest_first_and_drops_postal_codes(httpx_mock):
    _mock_search(httpx_mock, _ROWS)
    result = await contributions.search_contributions(**_ASSOCIATION)

    assert result.total_matched == 4
    assert [c.date_received for c in result.contributions] == [
        "2024-03-19",
        "2024-02-15",
        "2024-02-01",
        "2024-01-25",
    ]
    first = result.contributions[0]
    assert first.contributor_last_name == "Exemple"
    assert first.city == "Sainte-Exemple"
    assert first.province == "QC"
    assert first.party == "Bloc Québécois"
    assert first.recipient == "Bloc Québécois Montcalm"
    assert first.monetary == 91.9
    assert first.fiscal_year_or_event_date == "2024-12-31"
    # The postal code of the export reaches neither the result nor the cache.
    assert "X0X0X0" not in result.model_dump_json()
    assert "postal" not in " ".join(type(first).model_fields).lower()
    cached = [value for bucket in cache_module._caches.values() for value in bucket.values()]
    assert cached and "X0X0X0" not in repr(cached)
    assert result.provenance.limits and "postal code" in result.provenance.limits
    # A row is a contribution as filed, not a person's record.
    assert "contributor names are as filed" in result.provenance.limits
    assert "not one person's donations" in result.provenance.limits

    form = _posted(httpx_mock)
    assert form["EntityTypeIds"] == ["5"]
    assert form["FromDate"] == ["2024-01-01"] and form["ToDate"] == ["2024-03-31"]
    assert form["SelectAllContribClasses"] == ["true"] and form["ValueType"] == ["3"]


async def test_names_match_whole_words_not_the_portals_prefix(httpx_mock):
    """The portal matched "Exemple" by prefix, so Exemplefort came back too."""
    _mock_search(httpx_mock, _ROWS)
    result = await contributions.search_contributions(
        contributor_last_name="exemple", **_ASSOCIATION
    )
    assert result.total_matched == 4
    assert result.matched_after_filters == 3
    assert {c.contributor_last_name for c in result.contributions} == {"Exemple"}
    assert result.provenance.limits and "1 of the portal's 4 rows set aside" in (
        result.provenance.limits
    )


async def test_recipient_contains_keeps_whole_word_runs(httpx_mock):
    _mock_search(httpx_mock, _ROWS)
    result = await contributions.search_contributions(
        recipient_contains="montcalm nord", **_ASSOCIATION
    )
    assert [c.recipient for c in result.contributions] == ["Bloc Québécois Montcalm-Nord"]
    again = await contributions.search_contributions(recipient_contains="Mont", **_ASSOCIATION)
    assert again.contributions == []
    assert again.provenance.cached


async def test_paging_over_the_sorted_rows(httpx_mock):
    _mock_search(httpx_mock, _ROWS)
    page = await contributions.search_contributions(limit=2, offset=1, **_ASSOCIATION)
    assert [c.date_received for c in page.contributions] == ["2024-02-15", "2024-02-01"]
    assert page.has_more
    assert page.provenance.coverage == ("contributions 2-3 of 4, newest first; next page: offset=3")


async def test_no_records_page_is_an_empty_result(httpx_mock):
    httpx_mock.add_response(url=_INDEX, method="POST", html=_NO_RECORDS)
    result = await contributions.search_contributions(
        contributor_last_name="Zzzzqqqx", date_from="2024-01-01", date_to="2024-03-31"
    )
    assert result.total_matched == 0 and result.contributions == []
    assert _posted(httpx_mock)["SelectAllEntities"] == ["true"]


async def test_portal_refusal_is_invalid_input_with_its_message(httpx_mock):
    httpx_mock.add_response(
        url=_INDEX,
        method="POST",
        html=_form_page(
            "error", "You must enter a valid date into &quot;From: (yyyy-mm-dd)&quot;.", "Error"
        ),
    )
    with pytest.raises(InvalidInput, match='valid date into "From'):
        await contributions.search_contributions(**_ASSOCIATION)


async def test_bare_form_is_retried_once_then_raised_and_never_cached(httpx_mock):
    """A form with no message is a POST the portal ignored, not "no contributions"."""
    httpx_mock.add_response(url=_INDEX, method="POST", html=_form_page())
    httpx_mock.add_response(url=_INDEX, method="POST", html=_form_page())
    with pytest.raises(UpstreamError, match="no result and no message"):
        await contributions.search_contributions(**_ASSOCIATION)

    # Nothing was cached: the next call asks the portal again and gets the rows.
    _mock_search(httpx_mock, _ROWS)
    result = await contributions.search_contributions(**_ASSOCIATION)
    assert result.total_matched == 4 and not result.provenance.cached


async def test_lost_session_on_download_searches_again(httpx_mock):
    """A download from a lost session is sent back to the form with HTTP 302."""
    httpx_mock.add_response(
        url=_INDEX, method="POST", status_code=302, headers={"location": _location(4)}
    )
    httpx_mock.add_response(
        url=_download(4),
        status_code=302,
        headers={"location": "/WPAPPS/WPF/EN/CCS/Index?act=&returnStatus=1&reportOption=5"},
    )
    _mock_search(httpx_mock, _ROWS)
    result = await contributions.search_contributions(**_ASSOCIATION)
    assert result.total_matched == 4
    assert len([r for r in httpx_mock.get_requests() if r.method == "POST"]) == 2


async def test_html_served_as_the_export_is_an_upstream_error(httpx_mock):
    httpx_mock.add_response(
        url=_INDEX, method="POST", status_code=302, headers={"location": _location(4)}
    )
    httpx_mock.add_response(url=_download(4), html="<html><body>Service unavailable</body></html>")
    with pytest.raises(UpstreamError, match="not JSON"):
        await contributions.search_contributions(**_ASSOCIATION)
    assert not any(bucket for bucket in cache_module._caches.values())


async def test_export_with_fewer_rows_than_counted_is_refused(httpx_mock):
    _mock_search(httpx_mock, _ROWS[:2], total=4)
    with pytest.raises(UpstreamError, match="2 rows where the portal counted 4"):
        await contributions.search_contributions(**_ASSOCIATION)


async def test_search_over_the_row_limit_is_refused_before_any_download(httpx_mock):
    """The real count for the Liberal Party, January 2024, as submitted."""
    httpx_mock.add_response(
        url=_INDEX, method="POST", status_code=302, headers={"location": _location(12491)}
    )
    with pytest.raises(InvalidInput, match=r"12,491 contributions.*at most 10,000"):
        await contributions.summarize_contributions(
            recipient_type="registered_parties", date_from="2024-01-01", date_to="2024-01-31"
        )
    assert [r.method for r in httpx_mock.get_requests()] == ["POST"]


async def test_timeout_is_upstream_unavailable(httpx_mock):
    httpx_mock.add_exception(httpx.ReadTimeout("slow"), url=_INDEX, method="POST")
    with pytest.raises(UpstreamUnavailable, match="narrow the dates"):
        await contributions.search_contributions(**_ASSOCIATION)


async def test_a_criterion_besides_the_recipient_type_is_required():
    with pytest.raises(InvalidInput, match="contributor_last_name, recipient_last_name"):
        await contributions.search_contributions(recipient_type="registered_parties")
    with pytest.raises(InvalidInput, match="contributor_last_name, recipient_last_name"):
        await contributions.search_contributions(date_from="2024-01-01")


async def test_contributor_name_needs_a_recipient_or_a_closed_date_range(httpx_mock):
    """A name alone would list its filings across the whole register, with no question asked.

    Only criteria the portal searches on narrow the search: recipient_contains is applied to
    the rows afterwards, so a name with only that was an all-time name-only search."""
    not_enough: list[dict[str, Any]] = [
        {},
        {"recipient_type": "registered_parties"},
        {"recipient_type": "candidates", "date_from": "2024-01-01"},
        {"date_to": "2024-01-31"},
        {"recipient_contains": "Liberal"},
        {"recipient_type": "registered_associations", "recipient_contains": "Montcalm"},
    ]
    for criteria in not_enough:
        with pytest.raises(InvalidInput, match="contributor_last_name needs"):
            await contributions.search_contributions(contributor_last_name="Exemple", **criteria)
    # A closed range as wide as the register narrows nothing: the span cap applies to it.
    with pytest.raises(InvalidInput, match="at most 366 days"):
        await contributions.search_contributions(
            contributor_last_name="Exemple", date_from="2004-01-01", date_to="2026-11-29"
        )
    assert httpx_mock.get_requests() == []

    # Enough: a closed range of a year or less, or a candidate's name or a party (both are
    # sent to the portal; the party list is read from the form).
    _mock_party_lists(httpx_mock, french=False)
    enough: list[dict[str, Any]] = [
        {"date_from": "2024-01-01", "date_to": "2024-01-31"},
        {"date_from": "2024-01-01", "date_to": "2024-12-31"},
        {"recipient_type": "candidates", "recipient_last_name": "Carney"},
        {
            "recipient_type": "candidates",
            "recipient_last_name": "Carney",
            "date_from": "2004-01-01",
            "date_to": "2026-11-29",
        },
        {"party": "Bloc Québécois"},
    ]
    for criteria in enough:
        result = await contributions.search_contributions(
            contributor_last_name="Exemple", **criteria
        )
        assert result.total_matched == 0
    assert len(_posts(httpx_mock)) == len(enough)


async def test_the_date_span_is_capped_unless_a_name_or_party_narrows_the_search(httpx_mock):
    """A year is the longest window the dates alone may scan. A contributor name does not
    lift it; a candidate's name or a party, which the portal searches on, does."""
    cap = constants.CONTRIBUTIONS_MAX_SPAN_DAYS
    assert cap == 366
    # 2024 is a leap year: 1 Jan to 1 Jan is 367 days counted from both ends.
    with pytest.raises(InvalidInput, match=r"at most 366 days.*367 days") as raised:
        await contributions.search_contributions(
            recipient_type="registered_associations",
            date_from="2024-01-01",
            date_to="2025-01-01",
        )
    # The advice is what lifts the cap: a name that reaches the portal, not a contributor's.
    assert "add recipient_last_name or party" in str(raised.value)
    assert "add contributor_last_name" not in str(raised.value)
    wide: list[dict[str, Any]] = [
        {"contributor_last_name": "Exemple"},
        {"contributor_last_name": "Exemple", "recipient_contains": "Montcalm"},
        {"recipient_contains": "Montcalm"},
    ]
    for criteria in wide:
        with pytest.raises(InvalidInput, match="at most 366 days"):
            await contributions.search_contributions(
                recipient_type="registered_associations",
                date_from="2020-01-01",
                date_to="2023-12-31",
                **criteria,
            )
    assert httpx_mock.get_requests() == []

    _mock_party_lists(httpx_mock, french=False)
    # One whole leap year is allowed with nothing else.
    await contributions.search_contributions(
        recipient_type="registered_associations", date_from="2024-01-01", date_to="2024-12-31"
    )
    # A candidate's name lifts the cap, as it does when no dates are given at all: this
    # was refused (731 days) while the same name with no dates was accepted.
    named = await contributions.search_contributions(
        recipient_type="candidates",
        recipient_last_name="Exemple",
        date_from="2024-01-01",
        date_to="2025-12-31",
    )
    assert named.criteria["date_to"] == "2025-12-31"
    await contributions.search_contributions(recipient_type="candidates", recipient_last_name="X")
    # So does a party, and a contributor name beside a candidate's name or a party.
    await contributions.search_contributions(
        recipient_type="registered_parties",
        party="Bloc Québécois",
        date_from="2020-01-01",
        date_to="2023-12-31",
    )
    await contributions.search_contributions(
        contributor_last_name="Exemple",
        recipient_type="candidates",
        recipient_last_name="Exemple",
        date_from="2020-01-01",
        date_to="2023-12-31",
    )
    assert len(_posts(httpx_mock)) == 5
    # The same cap in French, in the caller's language.
    with pytest.raises(InvalidInput, match="au plus 366 jours"):
        await contributions.search_contributions(
            recipient_type="registered_associations",
            date_from="2020-01-01",
            date_to="2023-12-31",
            lang="fr",
        )


async def test_argument_checks_make_no_request():
    with pytest.raises(InvalidInput, match="YYYY-MM-DD"):
        await contributions.search_contributions(date_from="2024-02-31", date_to="2024-03-01")
    with pytest.raises(InvalidInput, match="is after date_to"):
        await contributions.search_contributions(date_from="2024-03-01", date_to="2024-02-01")
    with pytest.raises(InvalidInput, match="amount_min"):
        await contributions.search_contributions(
            contributor_last_name="Exemple", amount_min=500, amount_max=100
        )
    with pytest.raises(InvalidInput, match="province"):
        await contributions.search_contributions(
            contributor_last_name="Exemple", province="ZZ", **_ASSOCIATION
        )
    with pytest.raises(InvalidInput, match="candidates and contestants only"):
        await contributions.search_contributions(
            recipient_type="registered_parties", recipient_last_name="Exemple"
        )
    with pytest.raises(InvalidInput, match="limit"):
        await contributions.search_contributions(contributor_last_name="Exemple", limit=201)
    with pytest.raises(InvalidInput, match="group_by"):
        await contributions.summarize_contributions(
            contributor_last_name="Exemple", group_by="postal_code"
        )


async def test_recipient_name_with_all_types_selects_the_three_kinds_of_people(httpx_mock):
    httpx_mock.add_response(url=_INDEX, method="POST", html=_NO_RECORDS)
    result = await contributions.search_contributions(recipient_last_name="Exemple")
    form = _posted(httpx_mock)
    assert form["EntityTypeIds"] == ["1", "2", "3"]
    assert form["SelectAllEntities"] == ["false"]
    assert result.criteria["recipient_type"].startswith("candidates, leadership")


def _mock_no_records(httpx_mock, french: bool = True) -> None:
    """Any search answers "no records": in English, and in French unless `french` is off."""
    httpx_mock.add_response(url=_INDEX, method="POST", html=_NO_RECORDS, is_reusable=True)
    if french:
        httpx_mock.add_response(
            url=_INDEX_FR,
            method="POST",
            html=_form_page(
                "info", "Il n&#39;y pas d&#39;enregistrements", "Information", lang="fr"
            ),
            is_reusable=True,
        )


def _mock_party_lists(httpx_mock, french: bool = True) -> None:
    """Both languages' forms for the party list (a party is looked up in both, whatever
    the language of the search), and a no-records answer to any search."""
    httpx_mock.add_response(url=_INDEX, method="GET", html=_form_page(), is_reusable=True)
    httpx_mock.add_response(
        url=_INDEX_FR, method="GET", html=_form_page(lang="fr"), is_reusable=True
    )
    _mock_no_records(httpx_mock, french)


async def test_party_is_resolved_against_the_forms_own_list(httpx_mock):
    _mock_party_lists(httpx_mock, french=False)

    result = await contributions.search_contributions(party="bloc quebecois", **_ASSOCIATION)
    assert result.criteria["party"] == "Bloc Québécois"
    assert _posted(httpx_mock)["SelectedPartyIds"] == ["10"]

    by_word = await contributions.search_contributions(
        party="Liberal", contributor_last_name="Exemple"
    )
    assert by_word.criteria["party"] == "Liberal Party of Canada"
    # "United Party of Canada" is one party's whole name and part of another's.
    exact = await contributions.search_contributions(
        party="United Party of Canada", contributor_last_name="Exemple"
    )
    assert exact.criteria["party"] == "United Party of Canada"
    with pytest.raises(InvalidInput, match="several parties"):
        await contributions.search_contributions(
            party="United Party", contributor_last_name="Exemple"
        )
    # "Liber" is the start of two names and a whole word of neither.
    with pytest.raises(InvalidInput, match="no party"):
        await contributions.search_contributions(party="Liber", contributor_last_name="Exemple")


async def test_party_is_resolved_in_either_language(httpx_mock):
    """Parti conservateur in an English search, Conservative in a French one."""
    _mock_party_lists(httpx_mock)

    in_english = await contributions.search_contributions(
        party="Parti conservateur", **_ASSOCIATION
    )
    # The id is the portal's, and the label is in the language of the search.
    assert _posts(httpx_mock)[-1]["SelectedPartyIds"] == ["28"]
    assert in_english.criteria["party"] == "Conservative Party of Canada"

    in_french = await contributions.search_contributions(
        party="Conservative", lang="fr", **_ASSOCIATION
    )
    assert _posts(httpx_mock)[-1]["SelectedPartyIds"] == ["28"]
    assert in_french.criteria["party"] == "Parti conservateur du Canada"

    # A name in the other language that is a party's whole name wins over longer names:
    # "United Party of Canada" is party 40 whichever language the search is in, though
    # both parties are "Parti Uni du Canada" in French.
    exact = await contributions.search_contributions(
        party="United Party of Canada", lang="fr", **_ASSOCIATION
    )
    assert _posts(httpx_mock)[-1]["SelectedPartyIds"] == ["40"]
    assert exact.criteria["party"] == "Parti Uni du Canada"
    with pytest.raises(InvalidInput, match="plusieurs partis"):
        await contributions.search_contributions(
            party="Parti Uni du Canada", lang="fr", **_ASSOCIATION
        )
    # A party's id still works, and so does a word of the French name in an English search.
    by_id = await contributions.search_contributions(party="30", **_ASSOCIATION)
    assert by_id.criteria["party"] == "Libertarian Party of Canada"
    by_word = await contributions.search_contributions(party="libéral", **_ASSOCIATION)
    assert by_word.criteria["party"] == "Liberal Party of Canada"
    with pytest.raises(InvalidInput, match="no party"):
        await contributions.search_contributions(party="Liber", **_ASSOCIATION)


async def test_party_list_page_without_the_list_is_not_cached(httpx_mock):
    httpx_mock.add_response(url=_INDEX, html="<html><body>Maintenance</body></html>")
    with pytest.raises(UpstreamError, match="party list"):
        await contributions.list_parties()
    httpx_mock.add_response(url=_INDEX, html=_form_page())
    assert len(await contributions.list_parties()) == 6


async def test_french_export_keys_dates_and_notes(httpx_mock):
    httpx_mock.add_response(
        url=_INDEX_FR, method="POST", status_code=302, headers={"location": _location(1, "FR")}
    )
    httpx_mock.add_response(url=_download(1, "fr"), content=_FR_EXPORT)
    result = await contributions.search_contributions(lang="fr", **_ASSOCIATION)
    row = result.contributions[0]
    assert row.date_received == "2024-02-15"
    assert row.fiscal_year_or_event_date == "2024-12-31"
    assert row.contributor_type == "Particuliers"
    assert row.financial_report == "Rapport financier d'une association enregistrée (2019)"
    assert row.monetary == 40.0
    assert "X0X0X0" not in result.model_dump_json()
    assert result.provenance.limits and "code postal" in result.provenance.limits
    assert _posted(httpx_mock)["Find"] == ["Rechercher"]


async def test_french_no_records_and_french_error(httpx_mock):
    httpx_mock.add_response(
        url=_INDEX_FR,
        method="POST",
        html=_form_page(
            "info",
            "Il n&#39;y pas d&#39;enregistrements\n trouv&#233; pour vos crit&#232;res de recherche.",
            "Information",
        ),
    )
    result = await contributions.search_contributions(
        contributor_last_name="Zzzzqqqx", date_from="2024-01-01", date_to="2024-03-31", lang="fr"
    )
    assert result.total_matched == 0
    with pytest.raises(InvalidInput, match="Entrée invalide"):
        await contributions.search_contributions(lang="fr")


def test_dates_in_both_languages_and_unreadable_ones():
    assert contributions._parse_date("Jan 25, 2024") == "2024-01-25"
    assert contributions._parse_date("25 janv. 2024") == "2024-01-25"
    assert contributions._parse_date("19 mars 2024") == "2024-03-19"
    assert contributions._parse_date("1 juin 2024") == "2024-06-01"
    assert contributions._parse_date("14 juill. 2024") == "2024-07-14"
    assert contributions._parse_date("Jul 14, 2024") == "2024-07-14"
    assert contributions._parse_date("3 août 2024") == "2024-08-03"
    assert contributions._parse_date("31 déc. 2024") == "2024-12-31"
    assert contributions._parse_date("") is None
    assert contributions._parse_date("Feb 31, 2024") is None


def test_amounts_are_read_in_each_languages_own_format():
    """Live 2026-11-29: English "4394.78", French "4394,78"; neither export had a thousands
    separator, so each language's own is accepted as well."""
    # English: dot decimal, comma thousands.
    assert contributions._parse_amount("91.90", "en") == 91.9
    assert contributions._parse_amount("4394.78", "en") == 4394.78
    assert contributions._parse_amount("1725", "en") == 1725.0
    assert contributions._parse_amount("1,725", "en") == 1725.0
    assert contributions._parse_amount("21,293.10", "en") == 21293.1
    assert contributions._parse_amount("-50.5", "en") == -50.5
    # French: comma decimal, space, no-break space or narrow no-break space thousands.
    assert contributions._parse_amount("33,33", "fr") == 33.33
    assert contributions._parse_amount("106,25", "fr") == 106.25
    assert contributions._parse_amount("4394,78", "fr") == 4394.78
    assert contributions._parse_amount("1725", "fr") == 1725.0
    assert contributions._parse_amount("21 293,10", "fr") == 21293.1
    assert contributions._parse_amount("21 293,10", "fr") == 21293.1
    assert contributions._parse_amount("21 293,10", "fr") == 21293.1
    assert contributions._parse_amount("-50,5", "fr") == -50.5
    # The other language's spelling is not guessed at: "33,33" is not an English amount
    # and "33.33" is not a French one, so neither is read as a hundred times too much.
    assert contributions._parse_amount("33,33", "en") is None
    assert contributions._parse_amount("33.33", "fr") is None
    assert contributions._parse_amount("1.725,50", "fr") is None
    # Nothing that is not a finite number.
    for text in ("NaN", "inf", "", "12 abc", "$100"):
        assert contributions._parse_amount(text, "en") is None
        assert contributions._parse_amount(text, "fr") is None


_AMOUNT_ROWS = [
    _row("Exemple", "Camille", "Jan 25, 2024", "33.33", Non_monetary="4394.78"),
    _row("Exemple", "Alex", "Feb 01, 2024", "6.50", Non_monetary="0"),
    _row("Exemple", "Sam", "Feb 15, 2024", "1725", Non_monetary="9009.95"),
]


async def test_french_decimal_commas_are_read_as_decimals(httpx_mock):
    """The French export's "33,33" was read as 3,333: totals 100 times too large."""
    _mock_search(httpx_mock, _AMOUNT_ROWS, lang="fr")
    result = await contributions.search_contributions(lang="fr", **_ASSOCIATION)
    amounts = {c.contributor_first_name: (c.monetary, c.non_monetary) for c in result.contributions}
    assert amounts == {
        "Camille": (33.33, 4394.78),
        "Alex": (6.5, 0.0),
        "Sam": (1725.0, 9009.95),
    }


async def test_the_same_search_in_both_languages_has_the_same_totals(httpx_mock):
    """Live 2026-11-29, the same search: $21,293.10 in English and $302,958.00 in French."""
    _mock_search(httpx_mock, _AMOUNT_ROWS)
    _mock_search(httpx_mock, _AMOUNT_ROWS, lang="fr")
    english = await contributions.summarize_contributions(**_ASSOCIATION)
    french = await contributions.summarize_contributions(lang="fr", **_ASSOCIATION)
    assert english.monetary_total == french.monetary_total == 1764.83
    assert english.non_monetary_total == french.non_monetary_total == 13404.73
    assert [g.monetary_total for g in english.groups] == [g.monetary_total for g in french.groups]


async def test_an_amount_in_the_other_languages_format_is_an_upstream_error(httpx_mock):
    """A cell the language's own rules cannot read stops the search; it is never a zero."""
    # A French answer whose amount is written with a dot, as an English export writes it.
    french = [_french_row(row) | {"Monétaire": "33.33"} for row in _AMOUNT_ROWS]
    body = {"DONNÉES_DÉTAIL": french}
    httpx_mock.add_response(
        url=_INDEX_FR, method="POST", status_code=302, headers={"location": _location(3, "FR")}
    )
    httpx_mock.add_response(
        url=_download(3, "fr"), content=json.dumps(body, ensure_ascii=False).encode("cp1252")
    )
    with pytest.raises(UpstreamError, match=r"Monétaire.*'33\.33'"):
        await contributions.search_contributions(lang="fr", **_ASSOCIATION)

    # An English answer with a decimal comma: "33,33" is not an English amount.
    english = [row | {"Non_monetary": "4394,78"} for row in _AMOUNT_ROWS]
    httpx_mock.add_response(
        url=_INDEX, method="POST", status_code=302, headers={"location": _location(3)}
    )
    httpx_mock.add_response(url=_download(3), content=_export(english))
    with pytest.raises(UpstreamError, match=r"Non_monetary.*'4394,78'"):
        await contributions.search_contributions(**_ASSOCIATION)
    assert not any(bucket for bucket in cache_module._caches.values())


async def test_amount_range_is_sent_in_each_forms_own_format(httpx_mock):
    """The French form refuses "106.20" ("doit être un nombre") and takes "106,20"."""
    _mock_no_records(httpx_mock)
    english = await contributions.search_contributions(
        amount_min=106.2, amount_max=1725, **_ASSOCIATION
    )
    french = await contributions.search_contributions(
        amount_min=106.2, amount_max=1725, lang="fr", **_ASSOCIATION
    )
    posts = _posts(httpx_mock)
    assert (posts[0]["ContributionRangeFrom"], posts[0]["ContributionRangeTo"]) == (
        ["106.20"],
        ["1725"],
    )
    assert (posts[1]["ContributionRangeFrom"], posts[1]["ContributionRangeTo"]) == (
        ["106,20"],
        ["1725"],
    )
    # The criteria echoed back are the same in both languages.
    assert english.criteria["amount_min"] == french.criteria["amount_min"] == "106.20"
    assert english.criteria["amount_max"] == french.criteria["amount_max"] == "1725"


async def test_recipient_last_name_is_compared_with_the_last_name_only(httpx_mock):
    """The portal matches by prefix, so a first name that is another's last name came back."""
    rows = [
        _row(
            "Exemple",
            "Camille",
            "Jan 25, 2024",
            "40",
            Recipient_last_name="Dupont",
            Recipient_first_name="Pierre",
        ),
        _row(
            "Exemple",
            "Camille",
            "Feb 01, 2024",
            "50",
            Recipient_last_name="Pierre",
            Recipient_first_name="Dupont",
        ),
    ]
    for _ in range(3):
        _mock_search(httpx_mock, rows)
    by_last = await contributions.search_contributions(
        recipient_type="candidates", recipient_last_name="Pierre", date_from="2024-01-01"
    )
    assert [c.recipient for c in by_last.contributions] == ["Pierre, Dupont"]
    by_first = await contributions.search_contributions(
        recipient_type="candidates",
        recipient_last_name="Pierre",
        recipient_first_name="Dupont",
        date_from="2024-01-01",
    )
    assert [c.recipient for c in by_first.contributions] == ["Pierre, Dupont"]
    # The first name is not read from the last name's field either.
    none = await contributions.search_contributions(
        recipient_type="candidates",
        recipient_last_name="Dupont",
        recipient_first_name="Dupont",
        date_from="2024-01-01",
    )
    assert none.contributions == []
    assert none.matched_after_filters == 0 and none.total_matched == 2


_ASSOCIATION_RETURN = "Registered Association's Financial Transactions Return (2019)"
_QUARTERLY_RETURN = "Political Party Financial Transactions Quarterly Return (2019)"


async def test_totals_are_null_where_rows_come_from_more_than_one_kind_of_return(httpx_mock):
    """A party's quarterly and annual returns list the same contribution (live, Bloc
    Québécois, January 2024: $37,147 and $33,337 shown as one $70,484)."""
    rows = [
        _row("Exemple", "Camille", "Jan 25, 2024", "100", Recipient_last_name="Bloc Québécois"),
        _row(
            "Exemple",
            "Camille",
            "Jan 25, 2024",
            "100",
            Recipient_last_name="Bloc Québécois",
            Financial_report=_QUARTERLY_RETURN,
            Fiscal_year_or_event_date="Mar 31, 2024",
        ),
        _row("Autre", "Sam", "Dec 30, 2023", "0.10", Non_monetary="25.5", Province="ON"),
        _row("Autre", "Sam", "not a date", "0.20", Province="ON"),
    ]
    _mock_search(httpx_mock, rows)
    criteria: dict[str, Any] = {"date_from": "2023-12-01", "date_to": "2024-01-31"}
    by_report = await contributions.summarize_contributions(group_by="financial_report", **criteria)
    assert by_report.total_matched == 4 and by_report.rows_covered == 4
    # No total across the two kinds of return, and a pointer to the grouping that has one each.
    assert by_report.monetary_total is None and by_report.non_monetary_total is None
    assert by_report.provenance.coverage
    assert "monetary_total and non_monetary_total are null" in by_report.provenance.coverage
    assert 'group_by="financial_report"' in by_report.provenance.coverage
    # Each return's own total is whole: the groups of this grouping are one return each.
    assert [
        (g.key, g.contributions, g.monetary_total, g.non_monetary_total) for g in (by_report.groups)
    ] == [
        (_ASSOCIATION_RETURN, 3, 100.3, 25.5),
        (_QUARTERLY_RETURN, 1, 100.0, 0.0),
    ]
    assert len(by_report.financial_reports) == 2
    assert by_report.provenance.limits and "counts it twice" in by_report.provenance.limits
    assert "1 rows have no readable date" in by_report.provenance.limits
    assert (by_report.first_date, by_report.last_date) == ("2023-12-30", "2024-01-25")

    # Another grouping: a group whose rows come from both returns has no total, one whose
    # rows come from a single return keeps it.
    by_year = await contributions.summarize_contributions(group_by="year", **criteria)
    assert by_year.provenance.cached
    assert by_year.monetary_total is None
    assert [(g.key, g.contributions, g.monetary_total) for g in by_year.groups] == [
        ("2024", 2, None),
        ("2023", 1, 0.1),
        ("(not stated)", 1, 0.2),
    ]
    by_province = await contributions.summarize_contributions(
        group_by="province", limit=1, **criteria
    )
    assert [(g.key, g.monetary_total) for g in by_province.groups] == [("ON", 0.3)]
    assert by_province.group_count == 2
    assert by_province.provenance.coverage
    assert "1 of 2 groups shown" in by_province.provenance.coverage
    assert "cover every group" not in by_province.provenance.coverage


async def test_totals_add_up_when_every_row_is_from_one_kind_of_return(httpx_mock):
    rows = [
        _row("Exemple", "Camille", "Jan 25, 2024", "100.10"),
        _row("Exemple", "Alex", "Feb 01, 2024", "0.20", Non_monetary="25.5", Province="ON"),
        _row("Autre", "Sam", "Dec 30, 2023", "300", Province="ON"),
    ]
    _mock_search(httpx_mock, rows)
    by_province = await contributions.summarize_contributions(
        group_by="province", limit=1, date_from="2023-12-01", date_to="2024-01-31"
    )
    assert by_province.monetary_total == 400.3 and by_province.non_monetary_total == 25.5
    assert [(g.key, g.contributions, g.monetary_total) for g in by_province.groups] == [
        ("ON", 2, 300.2)
    ]
    assert by_province.provenance.coverage and "cover every group" in (
        by_province.provenance.coverage
    )


async def test_summary_covers_only_the_rows_kept(httpx_mock):
    _mock_search(httpx_mock, _ROWS)
    summary = await contributions.summarize_contributions(
        group_by="recipient", contributor_last_name="Exemple", **_ASSOCIATION
    )
    assert summary.total_matched == 4 and summary.rows_covered == 3
    assert summary.monetary_total == 231.9
    assert summary.provenance.coverage == "Totals cover 3 rows read, of 4 the portal matched"


def test_a_year_only_fiscal_date_is_kept_and_other_text_is_not_a_date():
    assert contributions._parse_fiscal("2024") == "2024"
    assert contributions._parse_fiscal("Dec 31, 2024") == "2024-12-31"
    assert contributions._parse_fiscal("31 déc. 2024") == "2024-12-31"
    assert contributions._parse_fiscal("31 mars 2024") == "2024-03-31"
    for text in ("", "sometime", "20245", "24"):
        assert contributions._parse_fiscal(text) is None


async def test_unreadable_fiscal_dates_are_counted_not_silently_dropped(httpx_mock):
    rows = [
        _row("Exemple", "Camille", "Jan 25, 2024", "40", Fiscal_year_or_event_date="2024"),
        _row("Exemple", "Alex", "Feb 01, 2024", "50", Fiscal_year_or_event_date="Dec 31, 2024"),
        _row("Exemple", "Sam", "Feb 15, 2024", "60", Fiscal_year_or_event_date="sometime"),
    ]
    _mock_search(httpx_mock, rows)
    result = await contributions.search_contributions(**_ASSOCIATION)
    by_name = {c.contributor_first_name: c.fiscal_year_or_event_date for c in result.contributions}
    assert by_name == {"Camille": "2024", "Alex": "2024-12-31", "Sam": None}
    assert result.provenance.limits
    assert "1 rows have no readable fiscal year or event date" in result.provenance.limits
