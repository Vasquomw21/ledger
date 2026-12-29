# === SCRIPT: html_render — an HTML tree as the text a browser lays out ===
# Purpose: one rendering of HTML for both readers of it, extract_text.py (the full
#          extract the quote check reads) and tools/enumerate_units.py (each unit's
#          text), so a unit and the extract agree on spacing. Inline elements join
#          with no separator (`1<b>25</b>` is `125`); block elements, table cells,
#          list items and `br` start and end a line; `sup` and `sub` stand apart
#          (`10<sup>3</sup>` is `10 3`); only ASCII whitespace collapses, so a
#          no-break or narrow no-break space inside a number is kept. A MathML
#          over-accent `<mover accent="true">` inside a `<math>` element, on a base
#          token of one grapheme, is written as the base followed by the accent's
#          combining mark (`x` + U+0308); every other MathML layout is written as its
#          text, in document order.
#
#          Owns the grapheme rule (continues_grapheme) that verify_quotes groups text
#          by, so "one grapheme" means the same to the renderer and the quote check.
#
#          Imports no parser: the caller parses with BeautifulSoup and passes the
#          tree and the string classes that count as text, so tools/check_units.py
#          can read RENDER_VERSION without the intake libraries installed.
# INPUTS : a parsed tree (duck-typed: elements carry `.name` and `.children`;
#          strings are str subclasses) and the tuple of string classes to keep.
# OUTPUTS: str
from __future__ import annotations

import re
import unicodedata

# Recorded in every extract's sidecar; verify_quotes refuses an extract made under
# any other value, since the quote check depends on how the text was laid out.
EXTRACTOR_VERSION = "3"
# Recorded in every HTML unit manifest; check_units asks for re-enumeration when a
# manifest carries any other value.
RENDER_VERSION = "3"

# Spacing accents and the combining mark each stands for. verify_quotes repairs them
# where a PDF text layer printed them before their letter; the renderer writes a MathML
# over-accent made of one as its combining mark.
SPACING_ACCENTS = {
    "¨": "̈", "´": "́", "¸": "̧", "ˆ": "̂",
    "ˇ": "̌", "˘": "̆", "˙": "̇", "˚": "̊",
    "˛": "̨", "˜": "̃", "˝": "̋", "¯": "̄",
}
# The ASCII over-scripts MathML writes for a hat and a tilde. Only a MathML over-accent
# converts them; verify_quotes never repairs ASCII, which code and formulas use.
ASCII_OVER_ACCENTS = {"^": "̂", "~": "̃"}
MATHML_TOKENS = frozenset(("mi", "mn", "mo"))
ASCII_WHITESPACE = "\t\n\x0b\x0c\r "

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


ZWJ = "‍"


def is_mark(ch: str) -> bool:
    return unicodedata.category(ch) in ("Mn", "Mc", "Me")


def continues_grapheme(ch: str, last: str, virama: bool) -> bool:
    """Does ch continue the grapheme whose last character is `last`? A combining mark
    (variation selectors included), a conjoining Hangul medial or final jamo, or ZWJ
    does; so does anything after a grapheme whose trailing marks hold a virama
    (`virama`, kept by virama_after), or that ends with ZWJ."""
    o = ord(ch)
    return (is_mark(ch) or 0x1160 <= o <= 0x11FF or 0xD7B0 <= o <= 0xD7FF
            or ch == ZWJ or virama or last == ZWJ)


def virama_after(ch: str, virama: bool) -> bool:
    """The virama flag once ch is added to a grapheme: set by a mark of canonical
    combining class 9, kept through further marks, cleared by any other character."""
    if is_mark(ch):
        return virama or unicodedata.combining(ch) == 9
    return False


def is_one_grapheme(text: str) -> bool:
    """Is text exactly one grapheme under continues_grapheme, opening on a base?"""
    if not text or is_mark(text[0]):
        return False
    virama = virama_after(text[0], False)
    for last, ch in zip(text, text[1:]):
        if not continues_grapheme(ch, last, virama):
            return False
        virama = virama_after(ch, virama)
    return True


def _mathml_name(name: str | None) -> str:
    """A MathML element's name without its namespace prefix: JATS XML writes
    `mml:math` and `mml:mover` where HTML writes `math` and `mover`."""
    return (name or "").lower().rpartition(":")[2]


def _token_text(node, names: frozenset[str] | tuple[str, ...],
                string_types: tuple[type, ...]) -> str | None:
    """The text of a MathML token element whose name is in `names` and whose content is
    text alone, without the surrounding ASCII whitespace MathML ignores; None for any
    other node. A comment inside the token is not text."""
    if isinstance(node, str) or _mathml_name(node.name) not in names:
        return None
    texts: list[str] = []
    for child in node.children:
        if not isinstance(child, str):
            return None
        if type(child) in string_types:
            texts.append(str(child))
    return "".join(texts).strip(ASCII_WHITESPACE)


def _over_accent(node, name: str, string_types: tuple[type, ...]) -> str | None:
    """The text a MathML over-accent is written as, or None if `node` is not one.

    Only an unambiguous accent converts: a `mover` whose `accent` attribute is exactly
    `true` (MathML reads an absent attribute as false), holding a base token (`mi`, `mn`
    or `mo`) of one grapheme (is_one_grapheme) and then one `mo` of one character that
    is a listed spacing accent, an ASCII `^` or `~`, or a combining mark. It is written
    as the base followed by that combining mark. Whitespace between the two children is
    ignored. The caller passes only an element inside `<math>`."""
    attrs = getattr(node, "attrs", None) or {}
    if name != "mover" or attrs.get("accent") != "true":
        return None
    children = []
    for child in node.children:
        if not isinstance(child, str):
            children.append(child)
        elif type(child) in string_types and child.strip(ASCII_WHITESPACE):
            return None
    if len(children) != 2:
        return None
    base = _token_text(children[0], MATHML_TOKENS, string_types)
    script = _token_text(children[1], ("mo",), string_types)
    if not base or not is_one_grapheme(base) or script is None or len(script) != 1:
        return None
    mark = (SPACING_ACCENTS.get(script) or ASCII_OVER_ACCENTS.get(script)
            or (script if is_mark(script) else None))
    return base + mark if mark else None


def _parts(node, string_types: tuple[type, ...]) -> list[tuple[str, str]]:
    """The tree as (kind, text) parts in document order. Walked with an explicit
    stack, so a deeply nested page cannot exceed Python's recursion limit. Each entry
    carries whether it lies inside a `<math>` element, the only place an over-accent
    converts; a node handed in from inside one reads its ancestors for that."""
    parts: list[tuple[str, str]] = []
    in_math = any(_mathml_name(getattr(parent, "name", None)) == "math"
                  for parent in getattr(node, "parents", None) or ())
    stack: list[tuple[str, object, bool, bool]] = [("open", node, False, in_math)]
    while stack:
        action, item, verbatim, in_math = stack.pop()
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
        accent = (_over_accent(item, _mathml_name(name), string_types)
                  if in_math else None)
        if accent is not None:
            parts.append((_PRE if verbatim else _TEXT, accent))
            continue
        edge = _boundary(name, verbatim)
        inner = verbatim or name == "pre"
        inner_math = in_math or _mathml_name(name) == "math"
        if edge is not None:
            stack.append(("emit", edge, verbatim, in_math))
        for child in reversed(list(item.children)):
            stack.append(("open", child, inner, inner_math))
        if edge is not None:
            stack.append(("emit", edge, verbatim, in_math))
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
