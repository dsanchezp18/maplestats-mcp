"""feedback_draft_issue: the bug form filled in, private details removed, nothing sent."""

from __future__ import annotations

import time
from pathlib import Path
from urllib.parse import parse_qs, unquote_plus, urlparse

import pytest
import yaml

from maplestats_mcp import __version__
from maplestats_mcp.modules.feedback import client
from maplestats_mcp.shared.errors import InvalidInput

FORM = Path(__file__).resolve().parents[1] / ".github" / "ISSUE_TEMPLATE" / "bug_report.yml"


def _query(url: str) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}


def test_draft_fills_in_the_bug_form_and_the_version():
    draft = client.draft_issue(
        "wds_get_data_from_vectors",
        "latest period is a year old",
        "Error: vector not found",
        arguments={"vector_ids": [2062815], "latest_n": 1},
        expected="October 2026",
        evidence="StatCan's table page shows October 2026.",
        tried="a retry",
    )
    assert draft.title == "wds_get_data_from_vectors: latest period is a year old"
    for heading in ("Tool name", "Arguments and result", "What you expected", "Version"):
        assert f"### {heading}" in draft.body
    assert '"vector_ids": [2062815]' in draft.body and "Already tried: a retry" in draft.body
    assert f"maplestats-mcp {__version__}" in draft.body
    assert draft.removed == [] and draft.prefilled
    query = _query(draft.issue_url)
    assert query["template"] == "bug_report.yml"
    assert query["tool"] == "wds_get_data_from_vectors"
    assert query["expected"] == "October 2026"
    assert "vector_ids" in query["call"]
    assert "wds_get_data_from_vectors" in _query(draft.search_url)["q"]
    assert "Nothing has been sent" in draft.next_steps


def test_every_prefilled_field_is_a_field_of_the_form():
    """GitHub fills a form field only by its id: a renamed field would silently stay empty."""
    form = yaml.safe_load(FORM.read_text(encoding="utf-8"))
    ids = {item["id"] for item in form["body"] if "id" in item}
    draft = client.draft_issue("t", "s", "came back", expected="e", evidence="v")
    fields = set(_query(draft.issue_url)) - {"template", "title"}
    assert fields <= ids, fields - ids


@pytest.mark.parametrize(
    ("text", "what"),
    [
        ("token ghp_" + "a" * 36, "a GitHub token"),
        ("key sk-" + "b" * 24, "an API key"),
        ("Authorization: Bearer abcdefghijklmnop", "a bearer token"),
        ("url?api_key=abcd1234&x=1", "a key or password"),
        ("write to me@example.com", "an email address"),
        (r"C:\Users\dana\data.csv", "a home-folder path"),
        ("/home/dana/project/out.json", "a home-folder path"),
    ],
)
def test_private_details_are_removed_and_named(text: str, what: str):
    draft = client.draft_issue("t", "s", text)
    assert what in draft.removed
    assert "dana" not in draft.body and "example.com" not in draft.body
    for secret in ("ghp_aaaa", "sk-bbbb", "abcdefghijklmnop", "abcd1234"):
        assert secret not in draft.body and secret not in draft.issue_url


def test_a_long_report_links_the_title_only():
    # Each field is capped at 2,000 characters; accented text triples in a link.
    long = "donnée erronée " * 400
    draft = client.draft_issue("t", "s", long, expected=long, evidence=long)
    assert not draft.prefilled
    assert len(draft.issue_url) < client.URL_MAX
    assert set(_query(draft.issue_url)) == {"template", "title", "tool", "version"}
    assert "paste the body" in draft.next_steps
    assert "[... cut]" in draft.body


def test_missing_essentials_is_invalid_input():
    with pytest.raises(InvalidInput):
        client.draft_issue("", "symptom", "came back")
    with pytest.raises(InvalidInput):
        client.draft_issue("tool", " ", "came back", lang="fr")


def test_french_next_steps():
    draft = client.draft_issue("t", "s", "came back", lang="fr")
    assert draft.next_steps.startswith("Rien n'a été envoyé")


@pytest.mark.parametrize(
    "text",
    [
        '{"token": "s3cr3tvalue"}',
        '{"password": "hunter22"}',
        "{'api_key': 'abcd1234efgh'}",
        'token : "s3cr3tvalue"',
        'api_key = "abcd1234efgh"',
        'password: "hunter22 and more words"',
        "password: 'hunter22'",
        "client_secret=abcd1234efgh",
        "X-API-Key: abcd1234efgh",
        r"{\"password\": \"hunter22\"}",
        '"token": 12345678',
    ],
)
def test_quoted_keys_and_values_are_removed(text: str):
    # The pattern wanted `key =` or `key:` with nothing between: a JSON or Python-repr
    # key carries a quote before the colon, so these reached the body and the public link.
    draft = client.draft_issue("t", "s", text, evidence=text)
    assert "a key or password" in draft.removed
    link = unquote_plus(draft.issue_url)
    for secret in ("s3cr3tvalue", "hunter22", "abcd1234efgh", "12345678", "more words"):
        assert secret not in draft.body and secret not in link, secret
    assert "[removed]" in draft.body


def test_removed_values_keep_their_quotes_and_the_rest_of_the_line():
    draft = client.draft_issue("t", "s", '{"user": "dana", "token": "s3cr3tvalue", "n": 3}')
    assert '{"user": "dana", "token": "[removed]", "n": 3}' in draft.body


def test_arguments_are_scrubbed_by_key_name_before_they_are_serialised():
    # The exact call of the review: three secrets in `arguments` and `evidence`.
    draft = client.draft_issue(
        "t",
        "s",
        "came back",
        arguments={"api_key": "abcd1234efgh", "token": "s3cr3tvalue"},
        evidence='{"password": "hunter22"}',
    )
    assert draft.removed == ["a key or password"]
    link = unquote_plus(draft.issue_url)
    for secret in ("abcd1234efgh", "s3cr3tvalue", "hunter22"):
        assert secret not in draft.body and secret not in link, secret


def test_secret_named_arguments_go_by_name_at_any_depth_and_other_arguments_stay():
    draft = client.draft_issue(
        "t",
        "s",
        "came back",
        arguments={
            "vector_ids": [2062815],
            "max_tokens": 500,
            "config": {"client_secret": "ab", "password": 1234, "note": "x"},
            "headers": [{"Authorization-Token": "zz"}],
            "empty_token": "",
        },
    )
    assert draft.removed == ["a key or password"]
    assert '"vector_ids": [2062815]' in draft.body and '"max_tokens": 500' in draft.body
    assert '"client_secret": "[removed]"' in draft.body and '"password": "[removed]"' in draft.body
    assert '"Authorization-Token": "[removed]"' in draft.body and '"note": "x"' in draft.body
    # An empty value hides nothing and is left as it was.
    assert '"empty_token": ""' in draft.body


def test_a_secret_in_the_tool_name_stays_out_of_every_link():
    # parts["tool"] was scrubbed but the raw name went into the fallback link (a long
    # report, past URL_MAX) and into the duplicate search, which are public.
    tool = "t ghp_" + "a" * 36 + " me@example.com"
    long = "donnée erronée " * 400
    draft = client.draft_issue(tool, "s", long, expected=long, evidence=long)
    assert not draft.prefilled
    for link in (draft.issue_url, draft.search_url):
        text = unquote_plus(link)
        assert "ghp_aaaa" not in text and "example.com" not in text
    assert "[token removed]" in unquote_plus(draft.issue_url)
    assert "[email removed]" in _query(draft.search_url)["q"]
    prefilled = client.draft_issue(tool, "s", "came back")
    assert "ghp_aaaa" not in unquote_plus(prefilled.issue_url + prefilled.search_url)


# Round 2 -----------------------------------------------------------------------------
# Every shape below is slow for a pattern that backtracks from each word boundary: the
# first version of the secret-name pattern took 2.5 s on 8,000 characters of "a-a-a-".
_HOSTILE = {
    "hyphens": "a-" * 50_000,
    "dots": "a." * 50_000,
    "words": "t" + "-a" * 50_000,
    "at_signs": "a@" * 50_000,
    "many_secrets": "token=abcd1234 " * 7_000,
    "unterminated": 'token: "' + "x" * 100_000,
    "unterminated_escaped": 'token: \\"' + "x\\" * 50_000,
    "keys": "-----BEGIN PRIVATE KEY-----" * 4_000,
    "basic": "basic " * 16_000,
    "long_names": ("x" * 60 + ":") * 1_600,
    "spaces": "a" + " " * 100_000,
    "urls": "https://u:" * 10_000,
    "flags": "-u a:b " * 14_000,
}


@pytest.mark.parametrize("shape", sorted(_HOSTILE))
def test_a_huge_tool_name_or_report_is_scrubbed_in_well_under_a_second(shape: str):
    text = _HOSTILE[shape]
    # CPU time of this process, not wall time: under pytest -n auto the worker
    # waits for a core, and wall time passed 1 s (2026-12-04) where the scrub
    # itself takes at most 0.19 s. A backtracking regex would still take minutes.
    started = time.process_time()
    client.draft_issue(text, "s", "came back")
    client.draft_issue("t", "s", text, evidence=text, expected=text, tried=text)
    assert time.process_time() - started < 1.0, shape


def test_a_tool_name_is_clipped_before_anything_is_built_from_it():
    draft = client.draft_issue("t" + "-a" * 3_000, "s", "came back")
    assert len(_query(draft.issue_url)["tool"]) <= client.TOOL_MAX
    assert len(draft.title) <= client.TOOL_MAX + client.SYMPTOM_MAX + 5
    assert len(_query(draft.search_url)["q"]) <= client.TOOL_MAX + 30
    assert "[... cut]" in draft.body


_SECRET_ARGUMENTS = [
    {"secret_key": "abc12345def"},
    {"aws_secret_access_key": "wJalrXUtnFEMI/K7MDENG"},
    {"private_key": "-----BEGIN PRIVATE KEY-----MIIEvQIBADANBg"},
    {"privateKey": "MIIEvQIBADANBg"},
    {"Authorization": "Basic dXNlcjpwYXNzd29yZA=="},
    {"Cookie": "sessionid=abc123def456"},
    {"credentials": {"user": "dana", "pass": "xyz789"}},
    {"X-Amz-Signature": "9f86d081884c7d65"},
    {"session_id": "abc123def456"},
]


@pytest.mark.parametrize("arguments", _SECRET_ARGUMENTS, ids=lambda a: next(iter(a)))
def test_secret_named_arguments_are_removed_whatever_the_name_ends_in(arguments):
    draft = client.draft_issue("t", "s", "came back", arguments=arguments)
    assert draft.removed == ["a key or password"]
    link = unquote_plus(draft.issue_url)
    for secret in (
        "abc12345def",
        "wJalrXUt",
        "MIIEvQ",
        "dXNlcjpw",
        "abc123def456",
        "xyz789",
        "9f86d081",
    ):
        assert secret not in draft.body and secret not in link, secret


_SECRET_TEXTS = [
    ('secret_key = "SKabc123def456"', ["SKabc123def456"]),
    ("{'secret_key': 'SKxyz789qrs'}", ["SKxyz789qrs"]),
    ("AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG", ["wJalrXUtnFEMI"]),
    (
        '"privateKey": "-----BEGIN PRIVATE KEY-----MIIEvQIBADANBg\nabc-----END PRIVATE KEY-----\n"',
        ["MIIEvQIBADANBg"],
    ),
    (
        "-----BEGIN RSA PRIVATE KEY-----\nMIIBOgIBAAJB\n-----END RSA PRIVATE KEY-----",
        ["MIIBOgIBAAJB"],
    ),
    ("Authorization: Basic dXNlcjpwYXNzd29yZA==", ["dXNlcjpwYXNzd29yZA"]),
    ('curl -H "Authorization: Basic dXNlcjpwYXNzd29yZA==" https://x', ["dXNlcjpwYXNzd29yZA"]),
    ("authorization: token123abcdef456", ["token123abcdef456"]),
    ("Authorization: Token abc123def456ghi", ["abc123def456ghi"]),
    ("Cookie: sessionid=abc123def456; csrftoken=zzz999yyy888", ["abc123def456", "zzz999yyy888"]),
    ("Set-Cookie: sid=abc123def456; Path=/", ["abc123def456"]),
    ("https://maps.example.org/api?key=AIzaSyA1b2C3d4E5f6&q=1", ["AIzaSyA1b2C3d4E5f6"]),
    ("https://x.example.org/f.csv?se=2026&sig=AbCdEf123456", ["AbCdEf123456"]),
    ("postgres://admin:PGsecret@db/x", ["PGsecret"]),
    ("curl -u admin:pw https://x", ["admin:pw"]),
    ("curl --user 'admin:pw' https://x", ["admin:pw"]),
    ('{"token": "abc\\"defLEAKED"}', ["defLEAKED"]),
    ("{'token': 'abc\\'defLEAKED'}", ["defLEAKED"]),
    ('"password": "hunter"', ["hunter"]),
]


@pytest.mark.parametrize(("text", "secrets"), _SECRET_TEXTS, ids=[t[:40] for t, _ in _SECRET_TEXTS])
def test_secrets_of_every_shape_are_removed_from_the_body_and_the_link(text, secrets):
    draft = client.draft_issue("t", "s", text, evidence=text)
    assert draft.removed
    link = unquote_plus(draft.issue_url)
    for secret in secrets:
        assert secret not in draft.body and secret not in link, secret


def test_a_secret_whose_closing_quote_would_be_clipped_is_removed_whole():
    # The text was clipped before it was scrubbed, so a quoted secret cut off before its
    # closing quote lost only its first word.
    for tail in ('password: "alpha beta gamma delta epsilon zeta" end', '"token": "gamma delta"'):
        evidence = "x" * (client.FIELD_MAX - 60) + " " + tail
        draft = client.draft_issue("t", "s", "came back", evidence=evidence)
        for word in ("alpha", "beta", "gamma", "delta"):
            assert word not in draft.body, word


@pytest.mark.parametrize(
    "text",
    [
        "the password: field is missing",
        "The token: 2024-01 period",
        'token = "geography"',
        '"token": null',
        '{"token": true, "password": ""}',
        "keyword: foo",
        "max_tokens: 4096",
        "primary key: id",
        "key figures: 12",
        "token count: 5000",
        "password_hint: dogname",
        "monkey=banana turkey: dinner",
        "Error: token expired",
        "Invalid token: abc",
    ],
)
def test_ordinary_text_is_not_mangled_or_reported(text: str):
    # Skipped: null/true/false/empty values, a plain lowercase word or a date after a loose
    # `name: value` (it reads as prose), and names that only mention a secret.
    draft = client.draft_issue("t", "s", text)
    assert draft.removed == []
    assert text in draft.body
