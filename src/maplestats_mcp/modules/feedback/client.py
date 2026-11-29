"""Draft a bug report: the repository's bug form, filled in, with private details removed.

Nothing here makes a network call or writes anything: the draft is returned to the
assistant, which shows it to the user (docs://report-issue sets the consent rules).
"""

from __future__ import annotations

import itertools
import json
import re
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import urlencode

from maplestats_mcp import __version__, config
from maplestats_mcp.modules.feedback.schemas import IssueDraft
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import InvalidInput
from maplestats_mcp.shared.i18n import pick

REPO = "dsanchezp18/maplestats-mcp"
NEW_ISSUE = f"https://github.com/{REPO}/issues/new"
SEARCH = f"https://github.com/{REPO}/issues"
# The form in .github/ISSUE_TEMPLATE/bug_report.yml; GitHub fills an issue form's
# fields from query parameters named by each field's id (tool, call, expected,
# evidence, version), and the title from `title`; the form adds its own `bug` label.
FORM = "bug_report.yml"

SYMPTOM_MAX = 100
FIELD_MAX = 2_000
# A tool name is a short identifier: anything longer is clipped before the title, the link
# and the duplicate search are built from it.
TOOL_MAX = 200
# Each field is scrubbed whole and clipped afterwards, so a secret the clip would cut is
# removed whole. Only text far past every limit is cut first, to bound the work on a huge
# field: it would be clipped away anyway (a secret shrinks to a marker, so a few thousand
# characters of output never reach back this far).
RAW_MAX = 50_000
# Browsers and GitHub accept links of about 8,000 characters; past this the link
# fills in the title only and the user pastes the body.
URL_MAX = 7_500

# Secret names. A name is split into words (client_secret, X-Amz-Signature, privateKey) and
# judged by its words, never by a substring, so keyword, monkey and primary key survive.
_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
# Any of these words makes a name a secret wherever it stands in it.
_SECRET_WORDS = frozenset(
    {
        "password",
        "passwd",
        "pwd",
        "passphrase",
        "passcode",
        "secret",
        "token",
        "credential",
        "credentials",
        "authorization",
        "auth",
        "cookie",
        "session",
        "signature",
        "sig",
        "jwt",
        "apikey",
        "accesstoken",
        "authtoken",
        "sessionid",
        "secretkey",
        "privatekey",
    }
)
# "key" alone is a primary key or a figure; one of these before it makes it a credential.
_KEY_QUALIFIERS = frozenset(
    {
        "api",
        "access",
        "secret",
        "private",
        "auth",
        "signing",
        "encryption",
        "master",
        "license",
        "client",
        "account",
        "ssh",
        "app",
    }
)
# A name with one of these is a setting about a secret, not the secret (password_hint,
# token_count, secret_name), whatever else it says.
_NOT_SECRETS = frozenset(
    {
        "count",
        "counts",
        "limit",
        "limits",
        "length",
        "type",
        "types",
        "name",
        "names",
        "hint",
        "hints",
        "expires",
        "expiry",
        "expiration",
        "ttl",
        "url",
        "uri",
        "field",
        "fields",
        "label",
        "format",
        "kind",
        "status",
        "policy",
        "usage",
        "budget",
        "size",
        "lifetime",
        "rate",
        "required",
        "enabled",
        "disabled",
    }
)


def _is_secret_name(name: str, query: bool = False) -> bool:
    """Whether `name` holds a secret; `query` is true in a link's query string, where a
    bare `key` or `sig` is one too (?key=AIza...)."""
    words = [word.lower() for word in _WORD.findall(name)]
    if not words or _NOT_SECRETS.intersection(words):
        return False
    if _SECRET_WORDS.intersection(words):
        return True
    if any(
        word == "key" and before in _KEY_QUALIFIERS for before, word in itertools.pairwise(words)
    ):
        return True
    return query and words[-1] == "key"


# `name = value` or `name: value`, found by the name's own token: the lookbehind starts it
# only at the front of a run of word characters and the length is bounded, so a long run of
# "a-a-a-" costs one short attempt, not one per boundary (the first version of this pattern
# took 2.5 s on 8,000 characters of it). `quote` is a quote closing a JSON or dict key,
# escaped inside a JSON string.
_PAIR_HEAD = re.compile(
    r"(?<![\w-])(?P<name>[\w-]{1,60})(?P<quote>\\?[\"']?)(?P<gap>\s*)(?P<sep>[=:])(?P<after>\s*)"
)
# A bare value ends at a space, a quote, a comma, an ampersand or a bracket.
_BARE_STOP = frozenset(" \t\r\n\"',&}]")
_SCHEMES = frozenset({"basic", "bearer", "token", "digest", "negotiate", "ntlm"})
_NO_VALUE = frozenset({"null", "none", "nil", "true", "false"})
_PLAIN_WORD = re.compile(r"[a-z]+")
_DATE = re.compile(r"\d{4}(?:-\d{2}){1,2}")


def _read_value(text: str, start: int, cookie: bool, auth: bool) -> tuple[int, str, str, str]:
    """(end, opening, value, closing) of the value at `start`.

    A quoted value is taken whole, spaces and escaped quotes included, also when it is a
    JSON string written inside another (`\\"x\\"`); one never closed goes to the end of its
    line. A bare value runs to the next stop character, a Cookie header's to the end of the
    line, and an Authorization scheme (Basic, Token) takes the credential after it.
    """
    n = len(text)
    quote_at = (
        start + 1
        if text.startswith("\\", start) and text[start + 1 : start + 2] in {'"', "'"}
        else start
    )
    if quote_at < n and text[quote_at] in "\"'":
        quote = text[quote_at]
        opening = text[start : quote_at + 1]
        close = -1
        if quote_at > start:
            # Escaped quotes: the value ends at the next quote, and the backslash before
            # it belongs to the closing.
            close = text.find(quote, quote_at + 1)
            if close != -1 and "\n" in text[quote_at:close]:
                close = -1
        else:
            k = quote_at + 1
            while k < n and text[k] != "\n":
                if text[k] == "\\":
                    k += 2
                elif text[k] == quote:
                    close = k
                    break
                else:
                    k += 1
        if close == -1:
            line_end = text.find("\n", quote_at)
            line_end = n if line_end == -1 else line_end
            return line_end, opening, text[quote_at + 1 : line_end], ""
        value, closing = text[quote_at + 1 : close], quote
        if quote_at > start and value.endswith("\\"):
            value, closing = value[:-1], "\\" + quote
        return close + 1, opening, value, closing
    if cookie:
        line_end = text.find("\n", start)
        line_end = n if line_end == -1 else line_end
        if line_end > start and text[line_end - 1] == "\r":
            line_end -= 1
        return line_end, "", text[start:line_end], ""
    k = start
    while k < n and text[k] not in _BARE_STOP:
        k += 1
    if auth and text[start:k].lower() in _SCHEMES:
        credential = k
        while credential < n and text[credential] in " \t":
            credential += 1
        end = credential
        while end < n and text[end] not in _BARE_STOP:
            end += 1
        if end > credential:
            return end, text[start:credential], text[credential:end], ""
    return k, "", text[start:k], ""


def _worth_removing(value: str, strict: bool, bare: bool) -> bool:
    """Whether `value` is a secret to take out.

    Skipped: nothing, null/true/false, and what an earlier step already replaced. In a
    structured place (a quoted key, a query string, `NAME=value` with no spaces, an
    Authorization scheme) everything else goes; after a loose `name: value` that may be
    prose, a plain lowercase word or a date reads as a label ("the password: field is
    missing", "token: 2024-01") and, bare, so does anything under 4 characters.
    """
    value = value.strip()
    if not value or value.lower() in _NO_VALUE or (value[0] == "[" and value.endswith("removed]")):
        return False
    if strict:
        return True
    if bare and len(value) < 4:
        return False
    return not (_PLAIN_WORD.fullmatch(value) or _DATE.fullmatch(value))


def _scrub_pairs(text: str) -> tuple[str, bool]:
    """`text` with the value of every secret-named `name: value` pair replaced, quotes kept
    (`"token": "[removed]"`), and whether one was. One pass: each position is read once."""
    out: list[str] = []
    pos = 0
    found = False
    while head := _PAIR_HEAD.search(text, pos):
        name, name_at = head["name"], head.start("name")
        query = name_at > 0 and text[name_at - 1] in "?&"
        words = {word.lower() for word in _WORD.findall(name)}
        if not _is_secret_name(name, query):
            out.append(text[pos : head.end()])
            pos = head.end()
            continue
        end, opening, value, closing = _read_value(
            text, head.end(), "cookie" in words, bool(words & {"authorization", "auth"})
        )
        quoted = opening[-1:] in {'"', "'"}
        strict = bool(
            head["quote"]
            or query
            or (head["sep"] == "=" and not head["gap"] and not head["after"])
            or (opening and not quoted)
        )
        if _worth_removing(value, strict, bare=not quoted):
            out.append(text[pos : head.end()] + opening + "[removed]" + closing)
            pos = end
            found = True
        else:
            out.append(text[pos : head.end()])
            pos = head.end()
    out.append(text[pos:])
    return "".join(out), found


def _scrub_basic(text: str) -> tuple[str, bool]:
    """`Basic <base64>` credentials. The word is also English ("Basic Authentication"), so
    the token must look encoded: a digit, `=`, `+`, `/` or a capital after its first letter."""
    hits = 0

    def mask(match: re.Match[str]) -> str:
        nonlocal hits
        if _ENCODED.search(match[2]):
            hits += 1
            return f"{match[1]}[removed]"
        return match[0]

    return _BASIC.sub(mask, text), hits > 0


_BASIC = re.compile(r"(?i)\b(basic\s+)([A-Za-z0-9+/_-]{8,}={0,2})")
_ENCODED = re.compile(r"[0-9=+/]|(?<=.)[A-Z]")


def _replace(pattern: str, marker: str, flags: int = 0) -> Callable[[str], tuple[str, bool]]:
    compiled = re.compile(pattern, flags)

    def run(text: str) -> tuple[str, bool]:
        replaced, count = compiled.subn(marker, text)
        return replaced, count > 0

    return run


# What a report must not carry: the conversation may hold keys, addresses and paths. Each
# step replaces what it finds with a marker and says whether it found any; the label names
# it in `removed`. Every pattern is bounded or anchored so its cost is linear in the text.
_KEY = "a key or password"
_REMOVALS: tuple[tuple[Callable[[str], tuple[str, bool]], str], ...] = (
    (
        _replace(
            r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----.*?(?:-----END (?:[A-Z]+ )*PRIVATE KEY-----|\Z)",
            "[private key removed]",
            re.DOTALL,
        ),
        _KEY,
    ),
    (
        _replace(
            r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b", "[token removed]"
        ),
        "a GitHub token",
    ),
    (_replace(r"\bsk-[A-Za-z0-9_-]{16,}\b", "[key removed]"), "an API key"),
    (
        _replace(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{12,}", "Bearer [removed]"),
        "a bearer token",
    ),
    (_scrub_basic, _KEY),
    # scheme://user:password@host
    (
        _replace(
            r"\b([A-Za-z][A-Za-z0-9+.-]{1,20}://[^\s:/@\"'<>]{1,100}:)[^\s@/\"'<>]{1,200}(?=@)",
            r"\1[removed]",
        ),
        _KEY,
    ),
    # curl -u user:password, --user user:password
    (
        _replace(
            r"(?<![\w-])((?:-u|--user)(?:\s+|=)[\"']?[^\s:\"']{1,100}:)[^\s\"']{1,200}",
            r"\1[removed]",
        ),
        _KEY,
    ),
    (_scrub_pairs, _KEY),
    (
        _replace(
            r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
            "[email removed]",
        ),
        "an email address",
    ),
    (
        _replace(r"(?i)\b[a-z]:\\users\\[^\\\s\"']+", r"C:\\Users\\[user]"),
        "a home-folder path",
    ),
    (_replace(r"/(?:home|Users)/[^/\s\"']+", "/home/[user]"), "a home-folder path"),
)


def scrub(text: str) -> tuple[str, list[str]]:
    """`text` without keys, passwords, tokens, email addresses and home-folder paths, and
    what went."""
    removed: list[str] = []
    for step, what in _REMOVALS:
        text, hit = step(text)
        if hit and what not in removed:
            removed.append(what)
    return text, removed


def _has_value(item: Any) -> bool:
    return not (item is None or isinstance(item, bool) or item == "" or item == [] or item == {})


def scrub_arguments(value: Any) -> tuple[Any, bool]:
    """`value` with every dict entry named like a secret replaced by a marker, and whether
    one was. By name, before the arguments are written out as text: a short value or a
    number has no shape the text patterns could know it by, and what sits under a secret's
    name (a dict of credentials) goes whole."""
    if isinstance(value, Mapping):
        out: dict[Any, Any] = {}
        found = False
        for key, item in value.items():
            if _is_secret_name(str(key)) and _has_value(item):
                out[key] = "[removed]"
                found = True
            else:
                out[key], inner = scrub_arguments(item)
                found = found or inner
        return out, found
    if isinstance(value, list | tuple):
        pairs = [scrub_arguments(item) for item in value]
        return [item for item, _ in pairs], any(inner for _, inner in pairs)
    return value, False


def _clip(text: str, limit: int) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[: limit - 15].rstrip() + " [... cut]"


def _server_version() -> str:
    where = "hosted" if config.get_transport() == "http" else "local"
    return f"maplestats-mcp {__version__} ({where})"


def draft_issue(
    tool: str,
    symptom: str,
    what_came_back: str,
    arguments: Mapping[str, Any] | None = None,
    expected: str | None = None,
    evidence: str | None = None,
    tried: str | None = None,
    lang: str = "en",
) -> IssueDraft:
    """The bug form filled in from what the assistant knows about one failed call."""
    tool = (tool or "").strip()
    symptom = " ".join((symptom or "").split())
    if not tool or not symptom or not (what_came_back or "").strip():
        raise InvalidInput(
            pick(
                lang,
                "Pass the tool that misbehaved (`tool`), a short `symptom` and "
                "`what_came_back` (the error text or a snippet of the result).",
                "Passez l'outil fautif (`tool`), un court `symptom` et `what_came_back` "
                "(le texte de l'erreur ou un extrait du résultat).",
            )
        )
    safe_arguments, secret_arguments = scrub_arguments(dict(arguments or {}))
    removed: list[str] = ["a key or password"] if secret_arguments else []

    def clean(text: str, limit: int) -> str:
        scrubbed, found = scrub(text[:RAW_MAX])
        removed.extend(what for what in found if what not in removed)
        return _clip(scrubbed, limit)

    tool = clean(tool, TOOL_MAX)
    parts = {
        "title": f"{tool}: {clean(symptom, SYMPTOM_MAX)}",
        "tool": tool,
        "call": (
            "Arguments (as passed to call_tool): `"
            f"{clean(json.dumps(safe_arguments, ensure_ascii=False, sort_keys=True), FIELD_MAX // 2)}"
            f"`\n\nWhat came back:\n\n{clean(what_came_back, FIELD_MAX)}"
            + (f"\n\nAlready tried: {clean(tried, 500)}" if tried and tried.strip() else "")
        ),
        "expected": clean(expected or "", FIELD_MAX),
        "evidence": clean(evidence or "", FIELD_MAX),
        "version": _server_version(),
    }

    body = "\n\n".join(
        f"### {label}\n\n{parts[key] or '_No response_'}"
        for key, label in (
            ("tool", "Tool name"),
            ("call", "Arguments and result"),
            ("expected", "What you expected"),
            ("evidence", "Why it looks wrong"),
            ("version", "Version"),
        )
    )
    fields = {k: v for k, v in parts.items() if v}
    url = f"{NEW_ISSUE}?{urlencode({'template': FORM, **fields})}"
    prefilled = len(url) <= URL_MAX
    if not prefilled:
        short = {
            "template": FORM,
            "title": parts["title"],
            "tool": parts["tool"],
            "version": parts["version"],
        }
        url = f"{NEW_ISSUE}?{urlencode(short)}"
    # The scrubbed name in every link: they are public, and the raw one may hold a secret.
    search_query = f"is:issue is:open {parts['tool']}"
    search_url = f"{SEARCH}?{urlencode({'q': search_query})}"
    next_steps = pick(
        lang,
        "Nothing has been sent. Show the user the title and body above, word for word, and "
        "stop: file only after they approve that exact text (docs://report-issue). Then, "
        "with a GitHub tool, check search_url for a duplicate and create the issue in "
        f"{REPO} with the label bug; without one, give the user issue_url, which opens the "
        "form filled in"
        + ("" if prefilled else " with the title only, so they paste the body")
        + ". GitHub issues are public.",
        "Rien n'a été envoyé. Montrez à l'utilisateur le titre et le corps ci-dessus, mot "
        "pour mot, et arrêtez-vous : ne déposez qu'après son approbation de ce texte exact "
        "(docs://report-issue). Ensuite, avec un outil GitHub, vérifiez search_url pour un "
        f"doublon et créez l'issue dans {REPO} avec l'étiquette bug ; sinon, donnez à "
        "l'utilisateur issue_url, qui ouvre le formulaire rempli"
        + ("" if prefilled else " du titre seulement, pour qu'il colle le corps")
        + ". Les issues GitHub sont publiques.",
    )
    return IssueDraft(
        title=parts["title"],
        body=body,
        removed=removed,
        issue_url=url,
        prefilled=prefilled,
        search_url=search_url,
        next_steps=next_steps,
        provenance=make_provenance(
            source="maplestats-feedback",
            url=f"https://github.com/{REPO}/blob/main/.github/ISSUE_TEMPLATE/{FORM}",
            cached=False,
            schema_name="feedback.IssueDraft",
            limits=pick(
                lang,
                "A draft only: nothing was sent or stored.",
                "Un brouillon seulement : rien n'a été envoyé ni conservé.",
            ),
            lang=lang,
        ),
    )
