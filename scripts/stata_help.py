"""Stata's help file for maplestats as HTML, for the website's Stata pages.

The help files (clients/stata/*.sthlp) are written in SMCL, Stata's markup. The help
page is made from them on every build, so the two cannot disagree.
"""

import re
from html import escape
from pathlib import Path

HELP = Path(__file__).resolve().parent.parent / "clients" / "stata"
FILES = {"en": "maplestats.sthlp", "fr": "maplestats_fr.sthlp"}
CODE = ("cmd", "opt", "opth", "helpb")


def _directive(text: str, start: int) -> tuple[str, int]:
    """What is between the brace at `start` and the one that closes it, and where it ends."""
    depth = 0
    for i in range(start, len(text)):
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        if depth == 0:
            return text[start + 1 : i], i + 1
    raise ValueError(f"unclosed directive: {text[start : start + 60]}")


def inline(text: str) -> str:
    """A run of SMCL text as HTML."""
    out, at = [], 0
    while at < len(text):
        if text[at] != "{":
            end = text.find("{", at)
            end = len(text) if end < 0 else end
            out.append(escape(text[at:end], quote=False))
            at = end
            continue
        inside, at = _directive(text, at)
        parts = re.match(r"([a-z_]*)[ :]?(.*)", inside, re.DOTALL)
        assert parts  # every part of the pattern is optional
        name, body = parts.groups()
        if name == "it":
            out.append(f"<var>{inline(body)}</var>")
        elif name == "bf":
            out.append(f"<strong>{inline(body)}</strong>")
        elif name == "browse":
            url = body.split('"')[1]
            out.append(f'<a href="{escape(url)}">{escape(url)}</a>')
        elif name == "stata":
            out.append(f"<code>{escape(body.split(':. ', 1)[1], quote=False)}</code>")
        elif name == "help":
            out.append(inline(body.split(":", 1)[-1]))
        elif name in ("ifin", "if", "in"):
            out.append("<code>[if] [in]</code>" if name == "ifin" else f"<code>[{name}]</code>")
        elif name in CODE:
            # {opt freq:uency(name)}: the colon only marks the shortest abbreviation.
            body = re.sub(r"^(\w+):(\w+)", r"\1\2", body) if name == "opt" else body
            # {opt last(#)}: what is in the parentheses is for the user to fill in.
            option = re.fullmatch(r"([^({]+)\(([^){]+)\)", body) if name == "opt" else None
            shown = (
                f"{escape(option[1])}(<var>{escape(option[2])}</var>)" if option else inline(body)
            )
            out.append(f"<code>{shown}</code>")
        elif name == "hline":
            out.append("-")
    return "".join(out)


def sections(lang: str) -> dict[str, str]:
    """The help's sections by marker (syntax, options, remarks...) as HTML, and `version`."""
    text = (HELP / FILES[lang]).read_text(encoding="utf-8").replace("{...}\n", "\n")
    parts = re.split(r"^\{marker (\w+)\}\n", text, flags=re.MULTILINE)
    pairs = zip(parts[1::2], parts[2::2], strict=True)
    version = re.search(r"^\{\* \*! maplestats ([\d.]+)\}", text, re.MULTILINE)
    assert version, "the help file's first lines name the command's version"
    return {"version": version[1], **{name: _section(body) for name, body in pairs}}


def _section(body: str) -> str:
    body = re.sub(r"^\s*\{title:[^}]*\}\n", "", body).split("\n{title:")[0]
    out: list[str] = []
    named: set[str] = set()
    for block in re.split(r"\n\s*\n", body):
        block = block.strip()
        if "{synopt:" in block or "{p2col " in block:
            out.append(_table(block))
        elif re.match(r"\{p 8 16 2\}", block):
            # The first syntax of each subcommand is what the table of commands links to.
            command = re.search(r"\{cmd:maplestats (\w+)\}", block)
            anchor = ""
            if command and command[1] not in named:
                named.add(command[1])
                anchor = f' id="cmd-{command[1]}"'
            out.append(f'<p class="stata-syntax"{anchor}>{_words(block)}</p>')
        elif re.search(r"^\{phang\}\{(cmd|stata)\b.*:?\. ", block, re.MULTILINE):
            out.append(_example(block))
        elif re.match(r"\{(pstd|phang)\}", block):
            out.append(f"<p>{_words(block)}</p>")
    return "\n".join(out)


def _example(block: str) -> str:
    """What an example does, then its commands without Stata's prompt, so they can be pasted."""
    lead, *lines = re.split(r"^\{phang\}", block, flags=re.MULTILINE)
    commands = [re.sub(r"</?code>", "", _words(line)).removeprefix(". ") for line in lines]
    code = "\n".join(commands)
    return f'<p>{_words(lead)}</p>\n<div class="st-code"><pre><code>{code}</code></pre></div>'


def _words(block: str) -> str:
    text = re.sub(r"^\{(pstd|phang|p 8 16 2)\}\s*|\{p_end\}", "", block)
    return inline(" ".join(text.split()))


def _table(block: str) -> str:
    """Option tables: a heading for each group and a row for each option."""
    out: list[str] = []
    rows: list[str] = []

    def close() -> None:
        if rows:
            out.append(f'<dl class="stata-options">{"".join(rows)}</dl>')
            rows.clear()

    at = 0
    while (start := block.find("{", at)) >= 0:
        inside, at = _directive(block, start)
        if inside.startswith("synopt:"):
            end = block.index("{p_end}", at)
            meaning = " ".join(block[at:end].split())
            rows.append(f"<div><dt>{inline(inside[7:])}</dt><dd>{inline(meaning)}</dd></div>")
            at = end
        elif heading := re.match(r"(?:syntab|synopthdr|p2col [\d ]+): ?(.+)", inside):
            close()
            out.append(f'<p class="stata-group">{escape(heading[1])}</p>')
    close()
    return "\n".join(out)
