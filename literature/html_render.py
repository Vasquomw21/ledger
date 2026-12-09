# === SCRIPT: html_render — an HTML tree as the text a browser lays out ===
# Purpose: one rendering of HTML for both readers of it, extract_text.py (the full
#          extract the quote check reads) and tools/enumerate_units.py (each unit's
#          text), so a unit and the extract agree on spacing. Inline elements join
#          with no separator (`1<b>25</b>` is `125`); block elements, table cells,
#          list items and `br` start and end a line; `sup` and `sub` stand apart
#          (`10<sup>3</sup>` is `10 3`); only ASCII whitespace collapses, so a
#          no-break or narrow no-break space inside a number is kept.
#
#          Imports no parser: the caller parses with BeautifulSoup and passes the
#          tree and the string classes that count as text, so tools/check_units.py
#          can read RENDER_VERSION without the intake libraries installed.
# INPUTS : a parsed tree (duck-typed: elements carry `.name` and `.children`;
#          strings are str subclasses) and the tuple of string classes to keep.
# OUTPUTS: str
from __future__ import annotations

import re

# Recorded in every extract's sidecar; verify_quotes refuses an extract made under
# any other value, since the quote check depends on how the text was laid out.
EXTRACTOR_VERSION = "2"
# Recorded in every HTML unit manifest; check_units asks for re-enumeration when a
# manifest carries any other value.
RENDER_VERSION = "2"

BLOCK_TAGS = frozenset((
    "address article aside blockquote body br caption dd details dialog div dl dt "
    "fieldset figcaption figure footer form h1 h2 h3 h4 h5 h6 header hr html li main "
    "nav ol p pre section summary table tbody td tfoot th thead tr ul").split())
SCRIPT_TAGS = frozenset(("sup", "sub"))
ASCII_WHITESPACE_RE = re.compile(r"[\t\n\x0b\x0c\r ]+")

_TEXT, _PRE, _BREAK = "text", "pre", "break"


def _boundary(name: str, verbatim: bool) -> tuple[str, str] | None:
    """The (kind, text) part an element opens and closes with, or None."""
    if verbatim:
        if name == "br":
            return (_PRE, "\n")
        return (_PRE, " ") if name in SCRIPT_TAGS else None
    if name in BLOCK_TAGS:
        return (_BREAK, "")
    return (_TEXT, " ") if name in SCRIPT_TAGS else None


def _parts(node, string_types: tuple[type, ...]) -> list[tuple[str, str]]:
    """The tree as (kind, text) parts in document order. Walked with an explicit
    stack, so a deeply nested page cannot exceed Python's recursion limit."""
    parts: list[tuple[str, str]] = []
    stack: list[tuple[str, object, bool]] = [("open", node, False)]
    while stack:
        action, item, verbatim = stack.pop()
        if action == "emit":
            parts.append(item)
            continue
        # Exact type, not isinstance: a comment or doctype is a subclass of the
        # string class that carries text, and must not be read as text.
        if type(item) in string_types:
            parts.append((_PRE if verbatim else _TEXT, str(item)))
            continue
        if isinstance(item, str):
            continue
        name = (item.name or "").lower()
        if name == "br" and not verbatim:
            parts.append((_BREAK, ""))
            continue
        edge = _boundary(name, verbatim)
        inner = verbatim or name == "pre"
        if edge is not None:
            stack.append(("emit", edge, verbatim))
        for child in reversed(list(item.children)):
            stack.append(("open", child, inner))
        if edge is not None:
            stack.append(("emit", edge, verbatim))
    return parts


def html_text(node, string_types: tuple[type, ...]) -> str:
    """The text of `node` as a browser lays it out: one line per block, inline runs
    joined, ASCII whitespace collapsed to one space within a line, lines stripped of
    ASCII whitespace, runs of blank lines collapsed to one, no leading or trailing
    blank line. A `pre` element's text is kept exactly as written. Only strings
    whose exact type is in `string_types` are text."""
    lines: list[tuple[bool, str]] = []
    pending: list[str] = []
    pending_pre = False
    for kind, text in _parts(node, string_types) + [(_BREAK, "")]:
        if kind != _BREAK:
            pending.append(text)
            pending_pre = pending_pre or kind == _PRE
            continue
        joined = "".join(pending)
        if pending_pre:
            lines.append((True, joined))
        else:
            lines.append((False, ASCII_WHITESPACE_RE.sub(" ", joined).strip(" ")))
        pending, pending_pre = [], False

    kept: list[str] = []
    for verbatim, line in lines:
        if not verbatim and not line and (not kept or kept[-1] == ""):
            continue
        kept.append(line)
    while kept and kept[-1] == "":
        kept.pop()
    return "\n".join(kept)
