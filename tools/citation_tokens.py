#!/usr/bin/env python3
# === SCRIPT: citation_tokens.py ===
# Purpose: the one reader of Ledger citation tokens in authored Markdown. A token is
#          the claim address of spec/INTERCHANGE.md §1 in brackets, `[@<key>:<slug>]`;
#          the citation gate, the coverage gate and the renderers all read tokens here.
# INPUTS : authored Markdown text.
# OUTPUTS: as a library, Token records and malformed-opener findings. No CLI.
"""Citation tokens: `[@sandve_2013:prefer-programs]`.

The gate checks every token in a file, wherever it stands: find_tokens reads no
Markdown, so no misreading of code, comments or links can let a citation pass
unchecked. `\\[@` writes a literal opener and is never a token; a token-shaped example
must be written that way or name a real claim.

Markdown decides only what a page shows. prose_mask blanks what a reader does not see
as prose (fenced and inline code, HTML comments, YAML frontmatter, link destinations
and bare URLs); prose_tokens are the tokens left, which the renderers draw as
citations, and malformed_openers reports a `[@` in prose that completes no token.
"""
from __future__ import annotations

import bisect
import re
from dataclasses import dataclass

# Keys and slugs use the graph address grammar (claim_graph.EDGE_LINE_RE): word
# characters and hyphens, so a key can never carry a path separator or `..`.
TOKEN_RE = re.compile(r"(?<!\\)\[@(?P<key>[\w-]+):(?P<slug>[\w-]+)\]")
OPENER_RE = re.compile(r"(?<!\\)\[@")
_FRONTMATTER_RE = re.compile(r"\A---[ \t]*\n(?:.*?\n)??---[ \t]*(?:\n|\Z)", re.DOTALL)
# CommonMark fences: at most three spaces of indent, and a backtick fence's info string
# holds no backtick, so ``` inline ``` on one line is a code span, not an opening fence.
_FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_COMMENT_OPEN_RE = re.compile(r"(?<!\\)<!--")
# Where an inline construct can open. They are read in one left-to-right pass, and the
# one that opens first owns the text up to its close, so no construct can erase another's
# boundary. An escaped backtick is literal and opens no code span, though a span may
# start right after one.
_INLINE_OPEN_RE = re.compile(
    r"(?P<comment>(?<!\\)<!--)"
    r"|(?P<code>(?:(?<![\\`])|(?<=\\`))`+)"
    r"|(?P<target>\]\()"
    r"|(?P<url><?\bhttps?://)")
# One level of balanced parentheses, so `(https://x/a(b)c)` is one destination.
_LINK_TARGET_RE = re.compile(r"\((?:[^()\n]|\([^()\n]*\))*\)")
# A bare URL stops at `<`, as a GFM autolink does.
_URL_RE = re.compile(r"<?\bhttps?://[^\s<>]+>?")
_HEADING_RE = re.compile(r" {0,3}#{1,6}(?:[ \t]|$)")


@dataclass(frozen=True)
class Token:
    key: str
    slug: str
    start: int
    end: int
    line: int

    @property
    def address(self) -> str:
        return f"{self.key}:{self.slug}"


def _blank(text: str, start: int, end: int) -> str:
    """Spaces over text[start:end], newlines kept, so offsets and line numbers hold."""
    return text[:start] + re.sub(r"[^\n]", " ", text[start:end]) + text[end:]


def _paragraph_ends(text: str) -> list[int]:
    """Sorted offsets a code span cannot cross: the end of a heading line (a heading
    is one line) and the end of a line followed by a blank line or a heading."""
    lines = text.split("\n")
    ends: list[int] = []
    offset = 0
    for i, line in enumerate(lines):
        end = offset + len(line)
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if _HEADING_RE.match(line) or not nxt.strip() or _HEADING_RE.match(nxt):
            ends.append(end)
        offset = end + 1
    return ends


def _backtick_runs(text: str) -> dict[int, list[int]]:
    """Start offsets of every maximal backtick run, by run length: a code span closes
    at the next run of its opener's length, so each closer is found by lookup."""
    runs: dict[int, list[int]] = {}
    for m in re.finditer(r"`+", text):
        runs.setdefault(len(m.group()), []).append(m.start())
    return runs


def _close_of(text: str, m: re.Match[str], ends: list[int],
              runs: dict[int, list[int]]) -> int | None:
    """The end of the construct m opens, or None when it does not close."""
    start = m.start()
    if m.lastgroup == "comment":
        close = text.find("-->", m.end())
        return close + 3 if close >= 0 else None
    if m.lastgroup == "code":
        size = len(m.group("code"))
        limit = ends[bisect.bisect_left(ends, start)] if ends and start <= ends[-1] else len(text)
        same = runs.get(size, [])
        i = bisect.bisect_left(same, m.end())
        return same[i] + size if i < len(same) and same[i] < limit else None
    if m.lastgroup == "target":
        found = _LINK_TARGET_RE.match(text, start + 1)
        return found.end() if found else None
    found = _URL_RE.match(text, start)
    return found.end() if found else None


def _blank_inline(text: str) -> str:
    ends = _paragraph_ends(text)
    runs = _backtick_runs(text)
    spans: list[tuple[int, int]] = []
    pos = 0
    while m := _INLINE_OPEN_RE.search(text, pos):
        end = _close_of(text, m, ends, runs)
        if end is None:
            pos = m.end()
            continue
        spans.append((m.start() + 1 if m.lastgroup == "target" else m.start(), end))
        pos = end
    chars = list(text)
    for start, end in spans:
        for i in range(start, end):
            if chars[i] != "\n":
                chars[i] = " "
    return "".join(chars)


def fence_opened(line: str) -> str | None:
    """The fence a line opens (its run of backticks or tildes), or None."""
    mark = _FENCE_RE.match(line)
    if mark and not (mark.group(1)[0] == "`" and "`" in mark.group(2)):
        return mark.group(1)
    return None


def fence_closes(line: str, fence: str) -> bool:
    """Whether line closes fence: the same character, at least as long, nothing after."""
    mark = _FENCE_RE.match(line)
    return bool(mark and mark.group(1)[0] == fence[0] and len(mark.group(1)) >= len(fence)
                and not mark.group(2).strip())


def _blank_fences(text: str) -> str:
    lines = text.split("\n")
    fence: str | None = None
    for i, line in enumerate(lines):
        if fence is None:
            fence = fence_opened(line)
            if fence:
                lines[i] = " " * len(line)
            continue
        lines[i] = " " * len(line)
        if fence_closes(line, fence):
            fence = None
    return "\n".join(lines)


def prose_mask(text: str) -> tuple[str, int | None]:
    """The text with every non-prose region blanked to spaces (offsets kept), and the
    offset of an unclosed `<!--`, or None. Code spans, link destinations, URLs and
    comments are read in one pass, so a `<!--` inside an earlier construct opens
    nothing, and `\\<!--` is literal text; an unclosed comment hides the rest of the
    document from a reader, so it is blanked to the end and reported."""
    masked = text
    if m := _FRONTMATTER_RE.match(masked):
        masked = _blank(masked, 0, m.end())
    masked = _blank_inline(_blank_fences(masked))
    opener = _COMMENT_OPEN_RE.search(masked)
    unclosed = opener.start() if opener else None
    if unclosed is not None:
        masked = _blank(masked, unclosed, len(masked))
    return masked, unclosed


def _line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _tokens_in(scanned: str, text: str) -> list[Token]:
    return [Token(m.group("key").lower(), m.group("slug").lower(), m.start(), m.end(),
                  _line_of(text, m.start()))
            for m in TOKEN_RE.finditer(scanned)]


def find_tokens(text: str) -> list[Token]:
    """Every unescaped citation token in text, in order, wherever it stands: the tokens
    the gate checks. Key and slug lower-cased: addresses match case-insensitively."""
    return _tokens_in(text, text)


def prose_tokens(text: str) -> list[Token]:
    """The tokens a reader sees as prose: the ones a renderer draws as citations."""
    return _tokens_in(prose_mask(text)[0], text)


def malformed_openers(text: str) -> list[tuple[int, str]]:
    """(line, snippet) for each `[@` in prose that does not open a token, and for an
    unclosed HTML comment, which would hide the rest of the document."""
    masked, unclosed = prose_mask(text)
    tokens = {m.start() for m in TOKEN_RE.finditer(masked)}
    out = [(_line_of(text, m.start()), masked[m.start():m.start() + 40].split("\n")[0].strip())
           for m in OPENER_RE.finditer(masked) if m.start() not in tokens]
    if unclosed is not None:
        out.append((_line_of(text, unclosed), "<!-- (unclosed HTML comment)"))
    return out
