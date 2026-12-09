# === SCRIPT: Data-driven quote verifier — ledgers are the source of truth ===
# Purpose: mechanically confirm that every direct quote recorded in a
#          literature/verified_claims/<key>.md ledger is present in that paper's
#          extracted full text (literature/extracted/<key>.txt), under the
#          normalised matching rules below. This is
#          the LOCAL guard that the quote-first citation discipline is honoured;
#          it needs the gitignored paper corpus, so it does NOT run in CI.
#
#          Replaces the hand-curated, per-layer scripts (verify_quotes_l2.py,
#          _l3.py, _l4.py) whose FRAGMENTS dicts drifted from the ledgers and
#          whose ligature-stripping norm() produced false FAILs on fi/ff/ffi
#          words. Here the checks are derived from the ledgers themselves, so a
#          new ledger is covered automatically and the check can never disagree
#          with what was actually recorded.
#
# How a quote is checked (first matching stage wins):
#   - Only quote-delimited blockquote lines (`> "..."`) are checked; unquoted
#     blockquotes are editorial notes (e.g. contestation pointers), reported as
#     [NOTE] and skipped, not failed.
#   - Each quote is split on ellipses (... / … / [...]) into the contiguous spans
#     the author actually lifted from the source; each span must be found in the source.
#   - Stage 1 [PASS]  — full normalised match. norm() NFKD-decomposes before
#     stripping to [a-z0-9], so a true-letter ledger quote ("first", "efficient")
#     matches source typeset with ligature glyphs ("ﬁrst", "eﬃcient").
#   - DIGIT GUARD — a span whose ledger text contains a digit must pass Stage 1
#     or it FAILs. Stages 2/3 drop digits before matching, so without this guard
#     a quote saying "fell by 70%" would verify against a source saying "fell by
#     90%" — and the fallbacks fire exactly when the exact match fails, i.e.
#     precisely when a number is wrong. Fallbacks are for digit-free spans only.
#   - Stage 2 [PASS*] — letters-only. Tolerates source-side punctuation/symbol
#     garbling for spans that carry no digits of their own.
#   - Stage 3 [PASS~] — maths-tolerant: strips big-O expressions and maths glyphs
#     (which the extractor drops/garbles, e.g. "O(√N)"→"", ε→ǫ) then matches
#     letters-only; the maths itself is NOT grep-verified for that span.
#   - A genuine paraphrase still FAILs every stage (e.g. ledger "double
#     exponential growth rate" vs source "double exponential rate").
#   - Spans shorter than MIN_SEGMENT_CHARS (normalised) must still appear in the
#     normalised source or FAIL; when present they are reported as SKIP, not
#     PASS, because a short string can match by chance. A quote with no
#     verified span (all short or empty) FAILs, as does a ledger with no quotes.
#   - NUMBERS — a span holding a numeral (an ASCII digit, or a glyph such as ², ٢, ½)
#     passes only at a normalised hit where its numbers agree with the source's in
#     raw form (_match / _hit_ok): the same whole tokens ("70" is not "170", "70.5"
#     or "7.0"), the same SIGNIFICANT_MARKS in the whole run of marks beside them
#     ("-12" is not "12", "> − 12" is not "< − 12", "1.2%" is not "1.2‰"; brackets and
#     quotation marks there are ignored), the same marks between
#     two numbers ("1/2" is not "1 2"), and no joining mark carrying an edge number
#     on in the source ("1" from "1/2" fails). A span whose numerals all vanish
#     under norm ("٢") is found as written and is SKIP at best.
#
# Provenance stamp: --stamp records each ledger's source/extract sha256 + verdict
# in its frontmatter, so the local-only quote-check result becomes a committed
# record. The default run (pre-commit) re-computes and compares those hashes, so a
# changed/missing/non-pass stamp is caught, per `provenance:` in ledger.config.md
# (off | warn | required). CI can't re-prove it (corpus git-ignored);
# tools/check_manifest.py attests the stamp's shape+verdict there.
# INPUTS : literature/verified_claims/<key>.md  (tracked ledgers; frontmatter holds the stamp)
#          literature/extracted/<key>.txt       (gitignored full text)
#          literature/<key>.<ext>               (gitignored source, via the ledger `file:`)
# OUTPUTS: PASS/PASS*/PASS~/FAIL/SKIP/NOTE per span; non-zero exit on FAIL or, under
#          provenance: required, a broken bind.
# Run    : python3 literature/verify_quotes.py          # verify + bind
#          python3 literature/verify_quotes.py --stamp  # write the provenance stamp
from __future__ import annotations

import argparse
import bisect
import datetime as dt
import functools
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path
from typing import NamedTuple

LITERATURE_DIR = Path(__file__).resolve().parent
if str(LITERATURE_DIR) not in sys.path:
    sys.path.insert(0, str(LITERATURE_DIR))
from html_render import EXTRACTOR_VERSION  # noqa: E402  (parser-free)

LEDGER_DIR = LITERATURE_DIR / "verified_claims"
EXTRACTED_DIR = LITERATURE_DIR / "extracted"
# Per-ledger verification run-records live here (committed, auditable in PRs/CI);
# the raw corpus they reference stays git-ignored. See write_run_record().
RUN_DIR_NAME = "_runs"

# The version of the matching and binding rules a stamp's verdict was reached under.
# check_manifest rejects a stamp of any lower version: its verdict may rest on rules
# this version does not apply, so any rule that can alter a verdict needs a new version.
VERIFIER_VERSION = "4"

# Stamp keys, read/written as flat frontmatter scalars (no PyYAML in the kit).
# body_sha256 hashes the ledger text below the frontmatter — the quotes
# themselves — so a quote edited after stamping is caught corpus-free (CI
# recomputes it from the committed ledger), not only by the local quote check.
STAMP_KEYS = ("source_sha256", "extract_sha256", "body_sha256", "verifier_version",
              "verified_verdict", "verified_date")
FRONTMATTER_LINE_RE = re.compile(r"^([A-Za-z0-9_]+):\s*(.*?)\s*$")

# Optional in the frontmatter: a ledger stamped before the sidecar existed has
# none and cannot get one once its git-ignored corpus is gone. Absent = unproven.
EXTRACT_SOURCE_SUFFIX = ".source.sha256"
EXTRACT_SOURCE_KEY = "extract_source_sha256"
# The sidecar line naming the extractor version that laid the extract out.
EXTRACTOR_VERSION_KEY = "extractor_version"

HEX64_RE = re.compile(r"^[0-9a-f]{64}$")

# Source-identity fields (author-filled, per TEMPLATE.md): hashes prove the bytes
# are unchanged, but not that they are the INTENDED paper — identity does. Under
# provenance: required, every ledger must name its source file, its version, the
# retrieval date, AND at least one durable locator. Checked by check_manifest
# (corpus-free, at commit/CI) and the local bind below; the schema lives here so
# both read one definition.
IDENTITY_FIELDS = ("file", "source_version", "retrieved")
IDENTITY_LOCATORS = ("doi", "pmcid", "url")


def _identity_unset(fm: dict[str, str], field: str) -> bool:
    """A frontmatter identity field is unset if empty or a <…> template token."""
    value = (fm.get(field) or "").strip()
    return not value or value.startswith("<")


def identity_problems(fm: dict[str, str], key: str) -> list[str]:
    """Source-identity gaps in a ledger's frontmatter ([] = complete). Each
    IDENTITY_FIELD must be present, and at least one IDENTITY_LOCATOR."""
    problems = [f"{key}: missing source identity '{field}'"
                for field in IDENTITY_FIELDS if _identity_unset(fm, field)]
    if all(_identity_unset(fm, loc) for loc in IDENTITY_LOCATORS):
        problems.append(f"{key}: needs at least one source locator "
                        f"({'/'.join(IDENTITY_LOCATORS)})")
    return problems

# Minimum length (after normalisation) for a quote span to be checked. Spans
# below this are dominated by maths/symbols once stripped and would match
# spuriously, so they are skipped and reported rather than asserted.
MIN_SEGMENT_CHARS = 25

# Split a quote on the ellipsis forms used in the ledgers to mark omitted source
# text: "...", unicode "…", spaced ". . .", and bracketed "[...]".
ELLIPSIS_RE = re.compile(r"\[\s*\.\.\.\s*\]|\.\s\.\s\.|\.{3}|…")

# A blockquote line, with the leading ">" already removed by the caller.
BLOCKQUOTE_RE = re.compile(r"^>\s*(.*?)\s*$")

DOUBLE_QUOTES = '"“”'

# Stage-3 (maths-tolerant) helpers. Big-O notation is frequently dropped or
# garbled by the PDF text extractor (e.g. "O(√N)" emerges as empty), and Greek
# / operator glyphs are mis-rendered (ε → ǫ). When the prose around the maths
# matches but the maths itself does not, the quote is still faithful — the
# notation is simply not grep-verifiable — so we strip it from both sides and
# re-check, reporting PASS~ (maths NOT grep-verified for that span).
BIG_O_RE = re.compile(r"[Oo]\s*\(\s*[^)]*\)")
MATH_GLYPHS = set("κεǫλσςνμµδ∆θφϕψωρταβγ√∑∏∂ℏ⟨⟩∣∥×·∘≈∼≃≅≤≥≠≪≫∞⊗→∈±∓")


def norm(s: str) -> str:
    """Lowercase, NFKD-decompose (expands ligatures: ﬁ→fi), strip to [a-z0-9].

    NFKD decomposition is the key difference from the old per-layer scripts:
    PDF extraction preserves ligature glyphs (ﬁ, ﬀ, ﬃ, ﬄ, ﬂ); decomposing them
    yields the true letters so a quote recorded with real characters matches."""
    decomposed = unicodedata.normalize("NFKD", s).casefold()
    return re.sub(r"[^a-z0-9]", "", decomposed)


def norm_with_positions(s: str) -> tuple[str, list[int]]:
    """norm(s), plus the index in s of the character each output character
    came from. Decomposing and casefolding one character at a time gives the
    same string as norm(), since NFKD only reorders combining marks, and those
    are stripped."""
    out: list[str] = []
    positions: list[int] = []
    for i, ch in enumerate(s):
        for c in unicodedata.normalize("NFKD", ch).casefold():
            if "a" <= c <= "z" or "0" <= c <= "9":
                out.append(c)
                positions.append(i)
    return "".join(out), positions


# --- numbers: whole tokens, compared in the raw text at each normalised hit ---------
# norm() drops every sign, decimal point and separator, so `1.25` and `125`, or `-12`
# and `12`, normalise alike. A span holding a numeral is therefore found by the
# normalised search and then accepted only where its numbers agree with the source's
# in raw form: the same tokens, the same marks beside them, and no joining mark that
# carries the number on past the span's edge.

MINUS_LIKES = "-‐‑‒–−"      # - ‐ ‑ ‒ – −
GROUPING_SPACES = "   "               # no-break, thin, narrow no-break
# Marks that change what a number says; any other punctuation beside a number
# (brackets, quotation marks, primes, commas, full stops, colons) is not compared.
SIGNIFICANT_MARKS = frozenset("-+±∓<>≤≥=≠≈∼~%‰‱/∕×÷·^")
# Marks that can join a number to a following or preceding one at a span's edge.
JOINING_MARKS = frozenset("-+±∓/∕×÷·^")
# Characters that may open a span before its first number without making the source's
# assignment `=` part of the comparison.
SIGNS = frozenset(MINUS_LIKES + "+±∓")
EN_DASH = "–"
# Marks that can close an operand, so a spaced dash after one is prose, not a sign.
OPERAND_ENDS = frozenset("%‰‱)]}.,;")
# A hyphen-minus, hyphen or en dash with whitespace on both sides reads as prose at a
# span's edge; the minus sign always joins.
PROSE_DASHES = frozenset("-‐–")
COMPARATOR_PAIRS = ((">=", "≥"), ("<=", "≤"), ("!=", "≠"))

_MINUS_TO_ASCII = str.maketrans({ch: "-" for ch in MINUS_LIKES})
_DROP_GROUPING = str.maketrans({ch: None for ch in GROUPING_SPACES})
# A number's body, ASCII digits only: an optional leading point (not after a digit),
# digits, then decimal or thousands parts (a grouping space takes exactly three
# digits), then an optional exponent whose sign may be any minus-like or `+`.
NUMBER_BODY_RE = re.compile(
    r"(?:(?<![0-9])\.)?[0-9]+"
    rf"(?:[.,][0-9]+|[{GROUPING_SPACES}][0-9]{{3}}(?![0-9]))*"
    rf"(?:[eE][{re.escape(MINUS_LIKES)}+]?[0-9]+)?")
NON_ASCII_RE = re.compile(r"[^\x00-\x7f]")


class _Token(NamedTuple):
    """One number in raw text: [start, end) covers its body only (no sign), kind is
    "ascii" (it holds an ASCII digit) or "glyph", canon is what pairs compare."""
    start: int
    end: int
    kind: str
    canon: str


@functools.lru_cache(maxsize=None)
def _is_glyph_numeral(ch: str) -> bool:
    """A numeral other than an ASCII digit: a character with a Unicode numeric value
    (٢, Ⅳ, ½) or whose compatibility form holds an ASCII digit (², ①)."""
    if ch.isascii():
        return False
    if unicodedata.numeric(ch, None) is not None:
        return True
    return any("0" <= c <= "9" for c in unicodedata.normalize("NFKD", ch))


def _is_numeral(ch: str) -> bool:
    return "0" <= ch <= "9" or _is_glyph_numeral(ch)


def _is_alnum(ch: str) -> bool:
    return ch.isalnum() or _is_glyph_numeral(ch)


def has_numeral(text: str) -> bool:
    """Does text hold an ASCII digit or a glyph numeral? Only such a span goes through
    the numeric comparison; any other span is matched by the normalised search alone."""
    return (any("0" <= ch <= "9" for ch in text)
            or any(_is_glyph_numeral(m.group()) for m in NON_ASCII_RE.finditer(text)))


def _canon_body(body: str) -> str:
    """A number body as compared: grouping spaces removed, the exponent marker as `e`,
    its minus-like sign as `-`. A decimal point and a comma are never equated."""
    body = body.translate(_DROP_GROUPING)
    for i, ch in enumerate(body):
        if ch in "eE":
            exponent = body[i + 1:]
            if exponent[:1] in MINUS_LIKES:
                exponent = "-" + exponent[1:]
            return body[:i] + "e" + exponent
    return body


def _numbers(text: str) -> list[_Token]:
    """Every number in raw text, in order. ASCII bodies come from NUMBER_BODY_RE; each
    glyph numeral is a token of its own, and one touching another token joins it
    (`3٢` is one token, unequal to `3`)."""
    pieces = [(m.start(), m.end(), "ascii", _canon_body(m.group()))
              for m in NUMBER_BODY_RE.finditer(text)]
    pieces += [(m.start(), m.end(), "glyph", m.group())
               for m in NON_ASCII_RE.finditer(text) if _is_glyph_numeral(m.group())]
    tokens: list[_Token] = []
    for start, end, kind, canon in sorted(pieces):
        last = tokens[-1] if tokens else None
        if last is not None and last.end == start and "glyph" in (last.kind, kind):
            joined = "ascii" if "ascii" in (last.kind, kind) else "glyph"
            tokens[-1] = _Token(last.start, end, joined, last.canon + canon)
        else:
            tokens.append(_Token(start, end, kind, canon))
    return tokens


@functools.lru_cache(maxsize=8)
def _source_numbers(raw: str) -> tuple[tuple[_Token, ...], tuple[int, ...], tuple[int, ...]]:
    """The source's tokens with their start and end offsets, computed once per extract."""
    tokens = tuple(_numbers(raw))
    return (tokens, tuple(token.start for token in tokens),
            tuple(token.end for token in tokens))


def _canon_marks(run: str) -> str:
    """A run of marks as compared: `>=` `<=` `!=` read as `≥` `≤` `≠`, and every
    minus-like as `-`."""
    for pair, mark in COMPARATOR_PAIRS:
        run = run.replace(pair, mark)
    return run.translate(_MINUS_TO_ASCII)


def _significant(run: str) -> str:
    """The marks of a run that are compared, whitespace removed before `>=` and the
    like are read, so `> − 12` keeps both its comparator and its sign."""
    return "".join(ch for ch in _canon_marks(_strip_space(run)) if ch in SIGNIFICANT_MARKS)


def _prose_dash(text: str, j: int) -> bool:
    """Is text[j], read after a number, a hyphen-minus, hyphen or en dash standing
    between two clauses? It must have whitespace (or the end of a trimmed span) after
    it, and whitespace before it with an operand end (`70 – 12`, `70% – 12`) before
    that. After `=`, a comparator or another mark, the dash is a sign (`70 = - 12`).
    Before a number it is never read as prose."""
    if text[j] not in PROSE_DASHES:
        return False
    if j + 1 < len(text) and not text[j + 1].isspace():
        return False
    k = j - 1
    if k < 0 or not text[k].isspace():
        return False
    while k >= 0 and text[k].isspace():
        k -= 1
    return k >= 0 and (_is_alnum(text[k]) or text[k] in OPERAND_ENDS)


def _run_before(text: str, i: int) -> str:
    """Everything between the previous alphanumeric character and offset i: the whole
    local run of marks, across whitespace and line breaks. A dash here is always read
    as a sign: a word or a heading before `- 12` cannot show it is prose."""
    j = i - 1
    while j >= 0 and not _is_alnum(text[j]):
        j -= 1
    return text[j + 1:i]


def _run_after(text: str, i: int, stop_at_newline: bool = False,
               stop_at_prose_dash: bool = False) -> tuple[str, int]:
    """(run, end): everything from offset i to the next alphanumeric character, and the
    offset where it ends. With stop_at_newline a line break also ends the run, and
    with stop_at_prose_dash a spaced prose dash (`70% – 12 withdrew`) does."""
    j = i
    while j < len(text) and not _is_alnum(text[j]):
        if stop_at_newline and text[j] == "\n":
            break
        if stop_at_prose_dash and _prose_dash(text, j):
            break
        j += 1
    return text[i:j], j


def _joins(text: str, j: int) -> bool:
    """Is text[j], after a number, a joining mark? A prose dash between two clauses is
    not."""
    if _prose_dash(text, j):
        return False
    return _canon_marks(text[j]) in JOINING_MARKS


def _continues(text: str, i: int, step: int, joined: bool = False) -> bool:
    """Does the number whose edge is at offset i go on in direction `step`? Walk to the
    next alphanumeric character, stopping at a line break, and walking forward at a
    prose dash; the number continues if a joining mark was passed and the character
    reached is a numeral (`1` in `1 / (-2)`, `70` in `70% ± 2%`). `joined` carries a
    joining mark already read before offset i. Walking back, every dash joins."""
    forward = step > 0
    j = i if forward else i - 1
    while 0 <= j < len(text):
        ch = text[j]
        if ch == "\n" or (forward and _prose_dash(text, j)):
            return False
        if _is_alnum(ch):
            return joined and _is_numeral(ch)
        if not ch.isspace() and (_joins(text, j) if forward
                                 else _canon_marks(ch) in JOINING_MARKS):
            joined = True
        j += step
    return False


def _has_letter(text: str) -> bool:
    return any("a" <= c <= "z" for c in norm(text))


def _strip_space(text: str) -> str:
    return "".join(ch for ch in text if not ch.isspace())


def _hit_tokens(raw: str, a: int, b: int, n_lead: int, n_trail: int) -> list[_Token] | None:
    """The source tokens a hit covers: those overlapping raw[a..b], plus `n_lead` tokens
    before and `n_trail` after it for the numeral glyphs norm drops at the span's
    edges. Such an edge token must touch the hit with no alphanumeric character, and
    nothing norm keeps, between, else None. Reads only the tokens it returns, and each
    gap only up to the first character that ends it, which lies before the next hit,
    so a hit costs the same however long the source is."""
    tokens, starts, ends = _source_numbers(raw)
    first = bisect.bisect_right(ends, a)
    last = bisect.bisect_right(starts, b)
    if first - n_lead < 0 or last + n_trail > len(tokens):
        return None
    lead = tokens[first - n_lead:first]
    trail = tokens[last:last + n_trail]
    lead_gaps = zip([t.end for t in lead], [t.start for t in lead[1:]] + [a])
    trail_gaps = zip([b + 1] + [t.end for t in trail[:-1]], [t.start for t in trail])
    for gap_start, gap_end in reversed(list(lead_gaps)):
        if any(_ends_gap(raw[k]) for k in range(gap_end - 1, gap_start - 1, -1)):
            return None
    for gap_start, gap_end in trail_gaps:
        if any(_ends_gap(raw[k]) for k in range(gap_start, gap_end)):
            return None
    return [*lead, *tokens[first:last], *trail]


def _ends_gap(ch: str) -> bool:
    """May ch not stand between an edge glyph and its hit? An alphanumeric character
    (`α` included) or one norm keeps (`™`) may not."""
    return _is_alnum(ch) or bool(norm(ch))


def _hit_ok(span: str, span_tokens: list[_Token], raw: str, a: int, b: int,
            n_lead: int = 0, n_trail: int = 0) -> bool:
    """Do the numbers of `span` (already trimmed) agree with the source at the hit whose
    first and last normalised characters sit at raw[a] and raw[b]? `n_lead` and
    `n_trail` count the span's edge tokens that norm drops (`٢` in `consisted of ٢`)."""
    hit_tokens = _hit_tokens(raw, a, b, n_lead, n_trail)
    if hit_tokens is None or len(hit_tokens) != len(span_tokens) or any(
            (q.kind, q.canon) != (s.kind, s.canon) for q, s in zip(span_tokens, hit_tokens)):
        return False

    q0, s0 = span_tokens[0], hit_tokens[0]
    lead_in = span[:q0.start]
    quote_run = _run_before(span, q0.start)
    source_run_start = s0.start - len(_run_before(raw, s0.start))
    quote_prefix = _significant(quote_run)
    source_prefix = _significant(raw[source_run_start:s0.start])
    if "=" not in quote_prefix and all(ch.isspace() or ch in SIGNS for ch in lead_in):
        # A span starting at its value (`0.03` from `p = 0.03`) leaves the assignment
        # outside the excerpt; any other mark there still changes the value.
        source_prefix = source_prefix.replace("=", "")
    if quote_prefix != source_prefix:
        return False
    # An en dash between clauses (`study – 12 patients`) is punctuation, not a minus:
    # the quote must copy it rather than write a minus sign.
    if (quote_run.count(EN_DASH)
            < sum(1 for k in range(source_run_start, s0.start)
                  if raw[k] == EN_DASH and _prose_dash(raw, k))):
        return False
    starts_at_number = not any(_is_alnum(ch) for ch in lead_in)
    if starts_at_number and not quote_prefix and _continues(raw, s0.start, -1):
        return False

    pairs = list(zip(span_tokens, hit_tokens))
    for (q, s), (q_next, s_next) in zip(pairs, pairs[1:]):
        between = span[q.end:q_next.start]
        if not _has_letter(between):
            gap_quote = _canon_marks(_strip_space(between))
            if gap_quote != _canon_marks(_strip_space(raw[s.end:s_next.start])):
                return False
            continue
        if _significant(_run_after(span, q.end)[0]) != _significant(_run_after(raw, s.end)[0]):
            return False
        if (_significant(_run_before(span, q_next.start))
                != _significant(_run_before(raw, s_next.start))):
            return False

    q_last, s_last = pairs[-1]
    tail = span[q_last.end:]
    if not tail:
        return not _continues(raw, s_last.end, 1)
    quote_suffix = _significant(_run_after(span, q_last.end, stop_at_prose_dash=True)[0])
    if any(_is_alnum(ch) for ch in tail):
        return quote_suffix == _significant(
            _run_after(raw, s_last.end, stop_at_prose_dash=True)[0])
    source_run, run_end = _run_after(raw, s_last.end, stop_at_newline=True,
                                     stop_at_prose_dash=True)
    # A joining mark the quoted suffix consumed (`70 ±`, `1/`) still joins.
    consumed_join = any(not raw[k].isspace() and _joins(raw, k)
                        for k in range(s_last.end, run_end))
    return (quote_suffix == _significant(source_run)
            and not _continues(raw, run_end, 1, joined=consumed_join))


def _glyph_span_found(span: str, raw: str) -> bool:
    """A span whose numerals all vanish under norm (`٢`, `٢/٣`): found where it occurs
    as written with no numeral touching either end. Its sign or fraction context is
    not checked, and the caller never counts it as verified."""
    start = raw.find(span)
    while start != -1:
        end = start + len(span)
        if not ((start > 0 and _is_numeral(raw[start - 1]))
                or (end < len(raw) and _is_numeral(raw[end]))):
            return True
        start = raw.find(span, start + 1)
    return False


def _match(span: str, needle: str, hay: str, raw: str | None,
           positions: list[int] | None) -> bool:
    """Is `span` (whose norm is `needle`) in the source? A span without a numeral is
    matched by `needle in hay` alone. One with a numeral needs the raw source and its
    position map, without which it does not match; every normalised hit is then
    tried in turn until one passes _hit_ok, so a later faithful hit still counts."""
    if not has_numeral(span):
        return needle in hay
    if raw is None or positions is None or len(positions) != len(hay):
        return False
    span = span.strip()
    if not needle:
        return _glyph_span_found(span, raw)
    span_tokens = _numbers(span)
    _, span_positions = norm_with_positions(span)
    n_lead = sum(1 for t in span_tokens if t.end <= span_positions[0])
    n_trail = sum(1 for t in span_tokens if t.start > span_positions[-1])
    start = hay.find(needle)
    while start != -1:
        if _hit_ok(span, span_tokens, raw, positions[start],
                   positions[start + len(needle) - 1], n_lead, n_trail):
            return True
        start = hay.find(needle, start + 1)
    return False


def quote_in_text(quote: str, text: str) -> bool:
    """Is the whole quote found, contiguously, in `text` under the quote check's
    matching rules (numbers included)? The unit gate's test of a quote against one
    unit's text."""
    hay, positions = norm_with_positions(text)
    return _match(quote, norm(quote), hay, text, positions)


def letters(s: str) -> str:
    """Like norm() but also drops digits — leaves lowercase letters only."""
    return re.sub(r"[0-9]", "", norm(s))


def mathless(s: str) -> str:
    """Drop big-O expressions and maths glyphs, then reduce to letters only.

    Used as the last-resort match for quotes whose only un-greppable content is
    inline mathematics the extractor dropped or garbled (BIG_O_RE/MATH_GLYPHS)."""
    no_big_o = BIG_O_RE.sub(" ", s)
    no_glyphs = "".join(ch for ch in no_big_o if ch not in MATH_GLYPHS)
    return letters(no_glyphs)


def classify_span(span: str, hay: str, hay_letters: str, hay_mathless: str,
                  raw: str | None = None,
                  positions: list[int] | None = None) -> str:
    """Verdict for one contiguous quote span: PASS / PASS* / PASS~ / FAIL /
    SKIP (too short to assert, but present in the source) / EMPTY (nothing
    left after normalisation).

    A span containing a digit must match Stage 1 exactly or FAIL — the
    letters-only / maths fallbacks drop digits from both sides, so they are
    reserved for digit-free spans (this is the gate against a quote whose
    numbers differ from the source).

    A short span is matched by chance too easily for a hit to count as a
    PASS, but a miss is still a miss: absent from the source, it FAILs, so a
    short invented quote cannot pass by being skipped.

    A span holding a numeral is matched by _match against `raw` and `positions`
    (from norm_with_positions) and FAILs without them. A span whose numerals all
    vanish under norm (`٢`) is found as written or FAILs; found, it is SKIP, never
    verified on its own."""
    needle = norm(span)
    if not needle:
        if not has_numeral(span):
            return "EMPTY"
        return "SKIP" if _match(span, needle, hay, raw, positions) else "FAIL"
    if len(needle) < MIN_SEGMENT_CHARS:
        return "SKIP" if _match(span, needle, hay, raw, positions) else "FAIL"
    if _match(span, needle, hay, raw, positions):
        return "PASS"
    # Tested on both forms: normalising turns `²` into `2` but drops a digit such as
    # `٢`, and neither may reach the letters-only fallback that drops digits.
    if has_numeral(span) or re.search(r"\d", span) or re.search(r"\d", needle):
        return "FAIL"
    if letters(span) in hay_letters:
        return "PASS*"
    m = mathless(span)
    if m and m in hay_mathless:
        return "PASS~"
    return "FAIL"


QUOTE_LINE_RE = re.compile(r"^ {0,3}>")
# A fence or an HTML block start at any depth: after blockquote markers, a list
# marker, or indentation. An autolink such as <https://…> is not an HTML start.
_CONTAINER = r"^[ \t>]*(?:(?:[-*+]|\d{1,9}[.)])[ \t]+)?[ \t>]*"
FENCE_LIKE_RE = re.compile(_CONTAINER + r"(`{3,}|~{3,})")
HTML_LIKE_RE = re.compile(_CONTAINER + r"<(?:[A-Za-z][A-Za-z0-9-]*(?=[\s/>]|$)|/[A-Za-z]|[!?])")
COMMENT_OPEN_RE = re.compile(r"^ {0,3}<!--")


def frontmatter_end(lines: list[str]) -> int:
    """Index of the first body line: past a frontmatter block opened by `---` on
    the first line and closed by the next `---`, else 0. Frontmatter is metadata,
    never ledger body, and parser state must not carry out of it."""
    if not lines or lines[0].strip() != "---":
        return 0
    return next((i + 1 for i in range(1, len(lines)) if lines[i].strip() == "---"), 0)


def _line_kinds(lines: list[str]) -> list[str]:
    """Per line: "frontmatter", "text", "code" (fenced or indented) or "comment"
    (a top-level `<!-- -->` HTML comment, which renders as nothing)."""
    start = frontmatter_end(lines)
    out: list[str] = ["frontmatter"] * start
    fence: tuple[str, int] | None = None
    in_comment = False
    prev_blank, in_indented = True, False
    for raw in lines[start:]:
        line = raw.expandtabs(4)
        stripped = line.strip()
        if in_comment:
            out.append("comment")
            in_comment = "-->" not in line
            prev_blank = False
            continue
        m = FENCE_LIKE_RE.match(line)
        if fence is not None:
            out.append("code")
            if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1]
                    and not line[m.end():].strip()):
                fence = None
            prev_blank = False
            continue
        if m and not (m.group(1)[0] == "`" and "`" in line[m.end():]):
            fence = (m.group(1)[0], len(m.group(1)))
            out.append("code")
            prev_blank = in_indented = False
            continue
        if COMMENT_OPEN_RE.match(line):
            out.append("comment")
            in_comment = "-->" not in line[line.index("<!--") + 4:]
            prev_blank = in_indented = False
            continue
        indent = len(line) - len(line.lstrip(" "))
        if stripped and indent >= 4 and (prev_blank or in_indented):
            out.append("code")
            in_indented, prev_blank = True, False
            continue
        out.append("text")
        if stripped:
            in_indented = False
        prev_blank = not stripped
    return out


def code_flags(lines: list[str]) -> list[bool]:
    """Per-line flag: True where Markdown renders the line as code or as a top-level
    HTML comment, so it can carry no quotation, field or heading. The one definition
    every reader of a ledger resolves through; frontmatter counts as non-body too.
    `markup_problems` rejects every ledger whose layout it could misread."""
    return [kind != "text" for kind in _line_kinds(lines)]


def text_lines(path: Path) -> list[tuple[int, str]]:
    """(1-based line number, line) for each line of a ledger that Markdown renders as
    text: the only lines a field, marker or declaration may be read from."""
    lines = Path(path).read_text(encoding="utf-8", errors="ignore").splitlines()
    return [(n, line) for n, (line, kind) in enumerate(zip(lines, _line_kinds(lines)), 1)
            if kind == "text"]


def markup_problems(lines: list[str]) -> list[str]:
    """The lines that make a ledger unreadable: a code fence at any depth, or raw
    HTML other than a top-level `<!-- -->` comment. Whether a `>` line inside a
    list, blockquote or HTML block is a quotation depends on container rules no
    reader here follows, so the grammar forbids these outright; examples of the
    grammar belong in documentation, not in a ledger. Frontmatter is not read."""
    kinds = _line_kinds(lines)
    problems: list[str] = []
    for n in range(len(lines)):
        line = lines[n].expandtabs(4)
        if kinds[n] in ("comment", "frontmatter"):
            continue
        if FENCE_LIKE_RE.match(line):
            problems.append(f"line {n + 1}: a code fence")
        elif HTML_LIKE_RE.match(line):
            problems.append(f"line {n + 1}: raw HTML")
    return problems


def is_quote_line(line: str) -> bool:
    """A blockquote line: `>` after at most three spaces. Deeper indentation is a
    paragraph continuation or code, never a quotation."""
    return QUOTE_LINE_RE.match(line.expandtabs(4)) is not None


def extract_quotes(ledger_path: Path) -> tuple[list[str], int]:
    """Return (quotes, n_notes). A quote line is a blockquote whose text opens
    with a double-quote; the quote is the text between that and the last
    double-quote on the line. Any other blockquote line is an editorial note
    (counted, not returned), including a note that quotes a phrase mid-line. A
    line Markdown renders as code is neither: it shows the grammar."""
    quotes: list[str] = []
    n_notes = 0
    lines = ledger_path.read_text(encoding="utf-8").splitlines()
    for line, code in zip(lines, code_flags(lines)):
        if code or not is_quote_line(line):
            continue
        stripped = line.lstrip()
        body = BLOCKQUOTE_RE.match(stripped).group(1).strip()
        if not body:
            continue
        quote = quote_text(body)
        if quote is None:
            n_notes += 1
        else:
            quotes.append(quote)
    return quotes, n_notes


def quote_text(body: str) -> str | None:
    """The quotation carried by one blockquote line's text (">" removed), or
    None if the line is an editorial note. This is the one definition of the
    quote grammar; every parser that reads a ledger's quotes resolves through
    it, so the verifier and the tools that pin spans to quotes cannot read
    the same line differently. A line that opens a quotation and never closes
    it is still a quote, checked to the end of the line, so a missing closing
    mark cannot turn quoted text into an unchecked note. HTML entities are
    decoded, as Markdown renders them: `&amp;` is checked as `&`."""
    body = body.strip()
    idx = [i for i, ch in enumerate(body) if ch in DOUBLE_QUOTES]
    if not idx or idx[0] != 0:
        return None
    return html.unescape(body[1:idx[-1]] if len(idx) >= 2 else body[1:])


def check_ledger(key: str, ledger_path: Path,
                 extracted_dir: Path = EXTRACTED_DIR,
                 log: list[str] | None = None,
                 extract_bytes: bytes | None = None) -> dict[str, int]:
    """Verify one ledger. Returns a tally dict keyed by verdict
    (pass / pass_star / pass_tilde / fail / skip / notes). If `log` is given,
    every emitted line is also appended to it — the run-record (write_run_record)
    hashes that transcript so a verdict is reproducible-on-audit. extract_bytes,
    when given, is the extract to check instead of the file, so a stamp can check,
    compare and hash one snapshot."""
    def emit(msg: str) -> None:
        print(msg)
        if log is not None:
            log.append(msg)

    tally = {"pass": 0, "pass_star": 0, "pass_tilde": 0,
             "fail": 0, "skip": 0, "notes": 0}
    extract_path = extracted_dir / f"{key}.txt"
    emit(f"=== {key} ===")
    if extract_bytes is None and not extract_path.exists():
        emit(f"  [FAIL] missing extract: {extract_path}")
        tally["fail"] += 1
        return tally

    # Decoded as read_text would, universal newlines included.
    raw = (extract_path.read_text(encoding="utf-8") if extract_bytes is None
           else extract_bytes.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n"))
    hay, positions = norm_with_positions(raw)
    hay_letters, hay_mathless = letters(raw), mathless(raw)
    quotes, n_notes = extract_quotes(ledger_path)
    tally["notes"] = n_notes
    if n_notes:
        emit(f"  [NOTE] {n_notes} unquoted blockquote line(s) skipped (editorial)")
    if not quotes:
        emit("  [FAIL]  no quoted blockquotes in ledger: nothing to verify")
        tally["fail"] += 1
    for problem in markup_problems(ledger_path.read_text(encoding="utf-8").splitlines()):
        emit(f"  [FAIL]  {problem} (a ledger may carry no code example or raw HTML)")
        tally["fail"] += 1

    labels = {"PASS": ("pass", "[PASS]  "),
              "PASS*": ("pass_star", "[PASS*] (letters-only fallback) "),
              "PASS~": ("pass_tilde", "[PASS~] (maths not grep-verified) "),
              "FAIL": ("fail", "[FAIL]  "),
              "SKIP": ("skip", "[SKIP]  (too short to assert; found) ")}
    # A quote passes only if some span was actually verified; one made only of
    # short or empty spans would otherwise pass without any check that counts.
    for quote in quotes:
        verified = failed = False
        for span in ELLIPSIS_RE.split(quote):
            verdict = classify_span(span, hay, hay_letters, hay_mathless,
                                    raw, positions)
            if verdict == "EMPTY":
                continue
            verified = verified or verdict.startswith("PASS")
            failed = failed or verdict == "FAIL"
            counter, label = labels[verdict]
            tally[counter] += 1
            emit(f"  {label}{span.strip()[:66]}")
        if not verified and not failed:
            tally["fail"] += 1
            emit(f"  [FAIL]  (nothing verifiable: spans short or empty) "
                 f"{quote.strip()[:40]}")
    print()
    return tally


# --- provenance stamp: bind hashes + verdict into ledger frontmatter ---------

def sha256_file(path: Path) -> str:
    """Hex sha256 of a file's bytes (symlinks resolve to the real target)."""
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    """Hex sha256 of a string's UTF-8 bytes (for hashing the ledger body)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def ledger_body(ledger_path: Path) -> str:
    """The ledger text below the frontmatter, in the exact canonical form
    upsert_frontmatter writes (lines joined by newlines, one trailing newline).
    This is the verified content — the quotes — so hashing it binds what was
    verified to what is committed. No frontmatter / empty body yields ""."""
    lines = Path(ledger_path).read_text(encoding="utf-8", errors="ignore").splitlines()
    body = lines
    if lines and lines[0].strip() == "---":
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        body = lines[end + 1:] if end is not None else lines
    return ("\n".join(body) + "\n") if body else ""


def read_frontmatter(ledger_path: Path) -> dict[str, str]:
    """Flat key->value map of a ledger's `---…---` block, or {} if none."""
    lines = Path(ledger_path).read_text(encoding="utf-8", errors="ignore").splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    fm: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            break
        m = FRONTMATTER_LINE_RE.match(line)
        if m:
            fm[m.group(1)] = m.group(2).strip().strip('"')
    return fm


def upsert_frontmatter(ledger_path: Path, updates: dict[str, str]) -> None:
    """Insert/replace the given keys in the ledger frontmatter (created if absent);
    other lines preserved verbatim."""
    path = Path(ledger_path)
    lines = path.read_text(encoding="utf-8").splitlines()
    has_fm = bool(lines) and lines[0].strip() == "---"
    end = None
    if has_fm:
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        if end is None:                      # malformed: treat as no frontmatter
            has_fm = False
    block = lines[1:end] if has_fm else []
    rest = lines[end + 1:] if has_fm else lines
    remaining = dict(updates)
    new_block: list[str] = []
    for line in block:
        m = FRONTMATTER_LINE_RE.match(line)
        if m and m.group(1) in remaining:
            new_block.append(f'{m.group(1)}: "{remaining.pop(m.group(1))}"')
        else:
            new_block.append(line)
    for key, value in remaining.items():
        new_block.append(f'{key}: "{value}"')
    rebuilt = ["---", *new_block, "---", *rest]
    path.write_text("\n".join(rebuilt) + "\n", encoding="utf-8")


def verdict_for(tally: dict[str, int]) -> str:
    """A ledger's verdict from its span tally: pass iff nothing FAILed."""
    return "fail" if tally.get("fail", 0) else "pass"


SOURCE_SUFFIXES = (".pdf", ".html", ".htm", ".xml")


def source_path_problem(rel: str) -> str | None:
    """Why `rel` cannot name a ledger's source, read from its text alone, so the gates
    that run without the corpus apply it to a committed stamp: a plain path from the
    project root, written with `/`, to a .pdf, .html, .htm or .xml file outside the
    folders Ledger derives or writes. A backslash is refused rather than translated,
    because on POSIX it is part of a filename and the readers would open another file."""
    parts = rel.split("/")
    if "<" in rel or ">" in rel:
        return (f"file: {rel!r} reads as the unfilled template value; name the source "
                "file itself")
    if ("\\" in rel or rel != rel.strip() or rel.startswith("/")
            or any(part in ("", ".", "..") for part in parts)):
        return f"file: {rel!r} must be a plain path from the project root, written with '/'"
    folded = [part.casefold() for part in parts]
    if folded[:2] in (["literature", "extracted"], ["literature", "verified_claims"]):
        return f"file: {rel!r} names a file Ledger derives or writes, not a source"
    if not folded[-1].endswith(SOURCE_SUFFIXES):
        return f"file: {rel!r} is not a .pdf, .html, .htm or .xml source"
    return None


def source_binding_problem(rel: str, repo_root: Path, extracted_dir: Path) -> str | None:
    """Why a ledger's `file:` cannot stand as its source, or None. Beyond the path's
    shape, no component may be a link, and the file may not be one of the extracts or
    ledgers under another name (a hard link): a source that is an extract re-extracts to
    itself, and one that is a ledger contains its own quotations, so either would let
    the quote check compare Ledger's own output with itself."""
    if problem := source_path_problem(rel):
        return problem
    source = repo_root
    for part in rel.split("/"):
        source = source / part
        if source.is_symlink():
            return (f"file: {rel!r} passes through a link "
                    f"({source.relative_to(repo_root).as_posix()}); bind the file itself")
    try:
        status = source.stat()
    except OSError:
        return None
    if status.st_nlink < 2:
        return None
    # A path that does not exist (a folder not created yet, an entry gone since the
    # listing) cannot be the same file, so only other read errors leave a doubt.
    unreadable: list[OSError] = []

    def note(exc: OSError) -> None:
        if not isinstance(exc, FileNotFoundError):
            unreadable.append(exc)

    for folder in (Path(extracted_dir), repo_root / "literature" / "verified_claims"):
        for parent, _dirs, names in os.walk(folder, onerror=note):
            for name in names:
                other = Path(parent) / name
                try:
                    same = os.path.samestat(status, other.stat(follow_symlinks=False))
                except OSError as exc:
                    note(exc)
                    continue
                if same:
                    shown = other.relative_to(folder.parent).as_posix()
                    return f"file: {rel!r} is the same file as {shown}"
    if unreadable:
        return (f"file: {rel!r} has more than one name, and {len(unreadable)} path(s) under "
                f"the extract or ledger folders could not be read to rule out that it is "
                f"one of them ({unreadable[0]})")
    return None


def ledger_source_path(ledger_path: Path, repo_root: Path) -> Path | None:
    """The source a ledger attests: its `file:` (repo-relative) when it names one,
    else the source unbound_source chooses, so the quote check, the extractor and
    the citation gate read the same bytes. None when there is none to read."""
    rel = read_frontmatter(ledger_path).get("file", "")
    if rel:
        return repo_root / rel
    return unbound_source(Path(ledger_path).parent.parent, Path(ledger_path).stem)[0]


LEDGER_TEMPLATE_NAME = "TEMPLATE.md"

# The key part of a citation token (citation_tokens.TOKEN_RE), in lower case: a ledger
# whose name a token cannot spell would be listed by every gate and citable by none.
LEDGER_KEY_RE = re.compile(r"[\w-]+")


def _is_ledger_name(name: str) -> bool:
    stem = name[:-3]
    return (name.endswith(".md") and bool(LEDGER_KEY_RE.fullmatch(stem))
            and stem == stem.lower() and stem != "template")


def ledger_paths(claims_dir: Path) -> list[Path]:
    """The ledgers in a verified_claims folder, sorted: each file named exactly
    <key>.md with the key in lower case. Every reader lists and opens ledgers
    through this and ledger_path, so on a case-insensitive filesystem no reader can
    open `a.MD` as `a.md` while another lists only `*.md` and never sees it."""
    if not Path(claims_dir).is_dir():
        return []
    return sorted(entry for entry in Path(claims_dir).iterdir()
                  if _is_ledger_name(entry.name) and entry.is_file())


def ledger_path(claims_dir: Path, key: str) -> Path | None:
    """The ledger a key names, exactly verified_claims/<key>.md, or None."""
    candidate = Path(claims_dir) / f"{key}.md"
    return candidate if candidate in ledger_paths(claims_dir) else None


def ledger_name_problems(claims_dir: Path) -> list[str]:
    """Files in a verified_claims folder that look like ledgers but that no reader
    takes as one, each with the rename that would make it one."""
    out = []
    for entry in sorted(Path(claims_dir).iterdir()) if Path(claims_dir).is_dir() else []:
        name = entry.name
        if (name == LEDGER_TEMPLATE_NAME or not name.casefold().endswith(".md")
                or _is_ledger_name(name) or not entry.is_file()):
            continue
        key = name[:-3].lower()
        if key == "template":
            out.append(f"{name}: the name 'template' is the shipped {LEDGER_TEMPLATE_NAME}'s; "
                       f"give this ledger its own key")
        elif not LEDGER_KEY_RE.fullmatch(key):
            out.append(f"{name}: not read as a ledger, since no citation token [@key:slug] "
                       f"can spell its key; use only letters, digits, '_' and '-'")
        else:
            out.append(f"{name}: not read as a ledger, whose file is named <key>.md with the "
                       f"key in lower case; rename it {key}.md")
    return out


DOI_HOSTS = ("doi.org", "dx.doi.org")
PMC_HOSTS = ("pmc.ncbi.nlm.nih.gov", "ncbi.nlm.nih.gov", "europepmc.org")
PMC_ARTICLE_PATH_RE = re.compile(
    r"/(?:pmc/)?articles/(PMC\d+)|/article/PMC/(PMC\d+)", re.IGNORECASE)
DEFAULT_PORTS = {"http": 80, "https": 443}
ARXIV_HOSTS = ("arxiv.org", "export.arxiv.org")
ARXIV_PATH_RE = re.compile(r"/(?:abs|pdf|html)/(.+?)(?:\.pdf)?", re.IGNORECASE)
ARXIV_DOI_PREFIX = "10.48550/arxiv."
ARXIV_VERSION_RE = re.compile(r"v\d+$")


def _arxiv_id(arxiv: str) -> tuple[str, str]:
    """An arXiv preprint, all its versions being one document, as arXiv's single DOI
    for every version treats them."""
    arxiv = ARXIV_VERSION_RE.sub("", arxiv.lower())
    return (f"arxiv {arxiv}", f"arXiv {arxiv}")


def _doi_ids(doi: str) -> list[tuple[str, str]]:
    """A DOI, and for an arXiv DOI the arXiv identifier it names, so it matches the
    arXiv abstract or PDF page of the same preprint."""
    ids = [(f"doi {doi}", f"doi {doi}")]
    if doi.startswith(ARXIV_DOI_PREFIX):
        ids.append(_arxiv_id(doi.removeprefix(ARXIV_DOI_PREFIX)))
    return ids


def _filled(fm: dict[str, str], field: str) -> str:
    """A frontmatter value, or "" when empty or still holding a <…> template token."""
    value = (fm.get(field) or "").strip()
    return "" if "<" in value else value


def _pmcid(value: str) -> str:
    value = value.upper()
    return value if value.startswith("PMC") else "PMC" + value


def _url_ids(url: str) -> list[tuple[str, str]]:
    """A doi.org URL is its DOI and a PMC article page its PMCID (a file beneath the
    page, such as a supplement, is not the article); any other URL is compared with the
    scheme, the host's case, `www.`, a default port, the fragment and a trailing `/`
    dropped, any other port and the path kept as written."""
    import urllib.parse

    try:
        parts = urllib.parse.urlsplit(url if "//" in url else f"//{url}")
        host = (parts.hostname or "").removeprefix("www.")
        default = DEFAULT_PORTS.get(parts.scheme.lower())
        port = f":{parts.port}" if parts.port and parts.port != default else ""
    except ValueError:
        return [(f"url {url}", f"url {url}")]
    path = parts.path.rstrip("/")
    if host in DOI_HOSTS and path:
        return _doi_ids(urllib.parse.unquote(path.lstrip("/")).lower())
    if host in ARXIV_HOSTS and (match := ARXIV_PATH_RE.fullmatch(path)):
        return [_arxiv_id(match.group(1))]
    if host in PMC_HOSTS and (match := PMC_ARTICLE_PATH_RE.fullmatch(path)):
        pmcid = _pmcid(match.group(1) or match.group(2))
        return [(f"pmcid {pmcid}", f"pmcid {pmcid}")]
    located = f"{host}{port}{path}" + (f"?{parts.query}" if parts.query else "")
    return [(f"url {located}", f"url {located}")]


def _document_ids(ledger: Path) -> list[tuple[str, str]]:
    """(identity, label) pairs a ledger gives its document. A DOI is case-insensitive by
    definition. The source file
    is the one `file:` binds, or with no `file:` the one unbound_source chooses; a file
    on disk is identified by the file system, so two spellings of one file match on a
    case-insensitive volume and two files match only if they are one."""
    fm = read_frontmatter(ledger)
    ids: list[tuple[str, str]] = []
    doi = _filled(fm, "doi")
    if "//" in doi:
        ids.extend(pair for pair in _url_ids(doi) if pair[0].startswith(("doi ", "arxiv ")))
    elif doi := doi.lower().removeprefix("doi:").strip():
        ids.extend(_doi_ids(doi))
    if pmcid := _filled(fm, "pmcid"):
        ids.append((f"pmcid {_pmcid(pmcid)}", f"pmcid {_pmcid(pmcid)}"))
    if url := _filled(fm, "url"):
        ids.extend(_url_ids(url))
    literature_dir = ledger.parent.parent
    repo_root = literature_dir.parent
    bound = _filled(fm, "file")
    if not bound:
        chosen, _problem = unbound_source(literature_dir, ledger.stem)
        bound = chosen.relative_to(repo_root).as_posix() if chosen is not None else ""
    if bound:
        try:
            stat = (repo_root / bound).stat()
            ids.append((f"file {stat.st_dev}:{stat.st_ino}", f"file {bound}"))
        except OSError:
            ids.append((f"file {bound}", f"file {bound}"))
    source = (fm.get("source_sha256") or "").strip().lower()
    if HEX64_RE.match(source):
        ids.append((f"source bytes {source}", f"source bytes {source[:12]}…"))
    return ids


def duplicate_document_problems(claims_dir: Path) -> list[str]:
    """Ledgers that describe one document: two ledgers sharing a DOI, PMCID, URL,
    source file or stamped source hash. A document ledgered twice splits its claims and
    citations between two keys, which a naming convention cannot prevent, so this
    names both.

    A URL locates rather than identifies, and one page can hold several documents
    (chapters of one book), so two ledgers sharing only a URL are not one document when
    they name different DOIs or different PMCIDs."""
    holders: dict[str, list[str]] = {}
    labels: dict[str, str] = {}
    strong: dict[str, dict[str, set[str]]] = {}
    for ledger in ledger_paths(claims_dir):
        ids = dict(_document_ids(ledger))
        strong[ledger.name] = {kind: {i for i in ids if i.startswith(f"{kind} ")}
                               for kind in ("doi", "pmcid")}
        for doc_id, label in ids.items():
            holders.setdefault(doc_id, []).append(ledger.name)
            labels.setdefault(doc_id, label)

    def distinct(a: str, b: str) -> bool:
        return any(strong[a][kind] and strong[b][kind]
                   and strong[a][kind].isdisjoint(strong[b][kind])
                   for kind in ("doi", "pmcid"))

    problems = []
    for doc_id, names in holders.items():
        if doc_id.startswith("url "):
            groups = [[a, b] for i, a in enumerate(names) for b in names[i + 1:]
                      if not distinct(a, b)]
        else:
            groups = [names] if len(names) > 1 else []
        problems += [f"{' and '.join(group)} describe the same document "
                     f"({labels[doc_id]}); keep one ledger for it" for group in groups]
    return problems


def unbound_source(literature_dir: Path, key: str) -> tuple[Path | None, str | None]:
    """The source of a ledger that declares no `file:`: (path, None) when one is
    chosen, (None, why) when one cannot be, and (None, None) when none is on disk.

    The extractor, the quote check and the citation gate all take it from here, so
    they cannot read different bytes for one key: the file named by the usable
    REGISTER.tsv rows for exactly the key whose file is on disk, else the one file in
    literature/ named <key> with an accepted suffix in any case. Rows naming
    different files, or several key-named files, are refused until `file:` names
    one; the choice must pass the source-binding rule."""
    root, extracted = literature_dir.parent, literature_dir / "extracted"
    register = literature_dir / "REGISTER.tsv"
    rows = (register.read_text(encoding="utf-8").splitlines()[1:]
            if register.is_file() else [])
    registered: list[str] = []
    for line in rows:
        cols = line.split("\t")
        if len(cols) < 9 or cols[0].lower() != key.lower() or not cols[1]:
            continue
        status = cols[8]
        if not (status in ("verified", "downloaded") or status.startswith("duplicate_of:")):
            continue
        rel = f"{literature_dir.name}/{cols[1]}"
        if (root / rel).is_file() and rel not in registered:
            registered.append(rel)
    if len(registered) > 1:
        return None, (f"REGISTER.tsv names {len(registered)} files as the source of {key} "
                      f"({', '.join(registered)}); name one with file:")
    if registered:
        problem = source_binding_problem(registered[0], root, extracted)
        return (None, problem) if problem else (root / registered[0], None)
    named = sorted(entry for entry in literature_dir.iterdir()
                   if entry.stem == key and entry.suffix.casefold() in SOURCE_SUFFIXES
                   and (entry.is_file() or entry.is_symlink())) if literature_dir.is_dir() else []
    if not named:
        return None, None
    if len(named) > 1:
        return None, (f"{len(named)} files could be the source of {key} ("
                      f"{', '.join(entry.name for entry in named)}); name one with file:")
    rel = f"{literature_dir.name}/{named[0].name}"
    problem = source_binding_problem(rel, root, extracted)
    return (None, problem) if problem else (named[0], None)


def extract_source_sidecar(extract_path: Path) -> Path:
    """The provenance sidecar beside an extract: extracted/<key>.source.sha256."""
    return extract_path.with_suffix("").with_name(
        extract_path.stem + EXTRACT_SOURCE_SUFFIX)


def read_extract_source(extract_path: Path) -> str | None:
    """The sha256 the extract was built from, or None if absent/malformed.
    Reads the first token only: the sidecar's trailing name is diagnostic."""
    sidecar = extract_source_sidecar(extract_path)
    if not sidecar.is_file():
        return None
    first = sidecar.read_text(encoding="utf-8", errors="ignore").split()
    return first[0].lower() if first and HEX64_RE.match(first[0].lower()) else None


def read_extract_digest(extract_path: Path) -> str | None:
    """The sha256 the extractor recorded for the extract it wrote (the sidecar's
    `extract <sha256>` line), or None if absent or malformed."""
    sidecar = extract_source_sidecar(extract_path)
    if not sidecar.is_file():
        return None
    for line in sidecar.read_text(encoding="utf-8", errors="ignore").splitlines()[1:]:
        parts = line.split()
        if len(parts) == 2 and parts[0] == "extract" and HEX64_RE.match(parts[1].lower()):
            return parts[1].lower()
    return None


def read_extractor_version(extract_path: Path) -> str | None:
    """The extractor version the sidecar records (its `extractor_version` line), or
    None if the sidecar or the line is absent."""
    sidecar = extract_source_sidecar(extract_path)
    if not sidecar.is_file():
        return None
    for line in sidecar.read_text(encoding="utf-8", errors="ignore").splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0] == EXTRACTOR_VERSION_KEY:
            return parts[1]
    return None


def stale_extract_problem(key: str, extract_path: Path) -> str | None:
    """Why an extract on disk cannot be checked, or None: its sidecar does not record
    the current extractor version, so its text may be laid out differently from what
    this kit's extractor writes (an HTML extract's bytes may change between versions).
    Such a ledger is not checked; the extract must be made again from its source."""
    if not extract_path.exists() or read_extractor_version(extract_path) == EXTRACTOR_VERSION:
        return None
    return (f"extract made by an older extractor — run extract_text.py {key} "
            "(needs the source file)")


def extract_origin_problem(source_path: Path | None, extract_path: Path) -> str | None:
    """Why an extract cannot stand for the source it is checked against, or None.

    With both on disk the quotes are checked against the extract, so it must be what
    the source extracts to. The sidecar is a cache of that fact, trusted only when it
    records both the source's and the extract's current sha256; otherwise the source
    is extracted again and compared byte for byte, so a missing, malformed or
    outdated sidecar cannot let an extract of other bytes pass. It guards against a
    stale extract, not a sidecar written by hand to match one. With the source
    absent the extract is all there is, and extract_only_keys reports it."""
    if source_path is None or not source_path.is_file() or not extract_path.exists():
        return None
    if (read_extract_source(extract_path) == sha256_file(source_path)
            and read_extract_digest(extract_path) == sha256_file(extract_path)):
        return None
    return reextract_problem(source_path, extract_path)


def reextract_problem(source_path: Path, extract_path: Path,
                      extract_bytes: bytes | None = None) -> str | None:
    """None when extracting the source again reproduces the extract byte for byte
    (extract_bytes if given, else the file); otherwise why the extract cannot be
    tied to the source. The stamp records the extract's hash, so without this an
    extract edited before stamping would be bound as though the source had produced
    it."""
    try:
        from extract_text import extract_source
    except ImportError as exc:
        return (f"cannot re-extract {source_path.name} to confirm the extract ({exc}); "
                "install the intake libraries")
    try:
        text = extract_source(source_path)
    except Exception as exc:  # noqa: BLE001 — any parser failure means unconfirmed
        return f"cannot re-extract {source_path.name} ({exc})"
    expected = extract_path.read_bytes() if extract_bytes is None else extract_bytes
    if text.encode("utf-8") != expected:
        return (f"extracted/{extract_path.name} is not what {source_path.name} extracts "
                "to; re-run extract_text.py, then --stamp")
    return None


def stamp_ledger(ledger_path: Path, extract_path: Path, source_path: Path,
                 verdict: str, today: str | None = None,
                 reextracted_from: str | None = None,
                 extract_sha256: str | None = None,
                 body_sha256: str | None = None) -> dict[str, str]:
    """Compute the binding fields and write them into the ledger frontmatter.
    body_sha256 is read before the write — upsert touches only the frontmatter,
    so the body is identical either way. reextracted_from is the sha256 of source
    bytes that were just extracted again to exactly this extract: it is then both
    the source hash and the extract's origin, so an outdated sidecar is not copied.
    extract_sha256 and body_sha256, when given, are the hashes of the extract and
    ledger body the verdict was reached on, recorded instead of rereading either."""
    kv = {
        "source_sha256": reextracted_from or sha256_file(source_path),
        "extract_sha256": extract_sha256 or sha256_file(extract_path),
        "body_sha256": body_sha256 or sha256_text(ledger_body(ledger_path)),
        "verifier_version": VERIFIER_VERSION,
        "verified_verdict": verdict,
        "verified_date": today or dt.date.today().strftime("%Y%m%d"),
    }
    # Never default this to source_sha256 when the sidecar is absent and nothing
    # was re-extracted — that fabricates the binding instead of recording it.
    bound = reextracted_from or read_extract_source(extract_path)
    if bound:
        kv[EXTRACT_SOURCE_KEY] = bound
    upsert_frontmatter(ledger_path, kv)
    return kv


# --- verification run-record: an auditable, attributable attestation ----------
# The stamp records WHAT was verified (the hashes + verdict). The run-record adds
# the CIRCUMSTANCES — toolchain, committer, the verbatim transcript — so a local
# verification is auditable and attributable, and CI can cross-check three copies
# of body_sha256 (ledger, stamp, run-record) corpus-free. HONEST LIMIT: a locally
# self-generated JSON is still self-attested; this raises the cost and traceability
# of forgery, it is NOT independent proof (CI has no corpus to re-hash the source).

def run_record_digest(record: dict) -> str:
    """Canonical sha256 over a run-record's fields EXCEPT record_sha256 — the
    internal-consistency seal CI recomputes corpus-free. Both writer and checker
    must canonicalise identically (sorted keys, UTF-8), so it lives here."""
    payload = {k: v for k, v in record.items() if k != "record_sha256"}
    return sha256_text(json.dumps(payload, sort_keys=True, ensure_ascii=False))


def extract_toolchain() -> str:
    """Best-effort identity of the text-extraction toolchain PRESENT at verify
    time (pypdf for PDFs, bs4+lxml for HTML). This records what could have made
    the extract, not proof of what did — a future extractor change that alters
    bytes is then at least diagnosable. 'absent' if a package is not installed."""
    import importlib.metadata as im
    parts = []
    for pkg in ("pypdf", "beautifulsoup4", "lxml"):
        try:
            parts.append(f"{pkg}={im.version(pkg)}")
        except Exception:
            parts.append(f"{pkg}=absent")
    return ";".join(parts)


def git_committer(repo_root: Path) -> str:
    """The committer's git email — binds the run-record to an identity, so a
    forged record is at least attributable. Empty if git/identity is unavailable."""
    try:
        out = subprocess.run(["git", "config", "user.email"], cwd=str(repo_root),
                             capture_output=True, text=True, timeout=5)
        return out.stdout.strip()
    except Exception:
        return ""


def write_run_record(ledger_path: Path, stamp_kv: dict[str, str],
                     transcript_lines: list[str], repo_root: Path,
                     command: str) -> Path:
    """Write literature/verified_claims/_runs/<key>.run.json capturing the
    circumstances of THIS local verification (committed, auditable). Identity is
    copied from the ledger frontmatter; the hashes mirror the stamp so CI can
    cross-check them; record_sha256 seals the record against later hand-editing."""
    fm = read_frontmatter(ledger_path)
    key = Path(ledger_path).stem
    runs_dir = Path(ledger_path).parent / RUN_DIR_NAME
    runs_dir.mkdir(exist_ok=True)
    record = {
        "key": key,
        "verified_date": stamp_kv["verified_date"],
        "verified_verdict": stamp_kv["verified_verdict"],
        "verifier_version": stamp_kv["verifier_version"],
        "source_sha256": stamp_kv["source_sha256"],
        "extract_sha256": stamp_kv["extract_sha256"],
        "body_sha256": stamp_kv["body_sha256"],
        "extract_tool": "extract_text.py",
        "extract_tool_version": extract_toolchain(),
        "file": fm.get("file", ""),
        "doi": fm.get("doi", ""),
        "pmcid": fm.get("pmcid", ""),
        "url": fm.get("url", ""),
        "retrieved": fm.get("retrieved", ""),
        "command": command,
        "transcript_sha256": sha256_text("\n".join(transcript_lines)),
        "host_user": git_committer(repo_root),
    }
    record["record_sha256"] = run_record_digest(record)
    rec_path = runs_dir / f"{key}.run.json"
    rec_path.write_text(json.dumps(record, indent=2, sort_keys=True,
                                   ensure_ascii=False) + "\n", encoding="utf-8")
    return rec_path


def binding_problems(fm: dict[str, str], key: str) -> list[str]:
    """Did the extract come from the source the ledger names? ([] = bound, or
    absent). Corpus-free: both fields are committed frontmatter. Catches a stale,
    wrong-version or substituted extract — not forgery, since an author writing
    both fields by hand agrees with themselves (that is attestation's job)."""
    bound = fm.get(EXTRACT_SOURCE_KEY, "")
    if not bound:
        return []
    if not HEX64_RE.match(bound):
        return [f"{key}: {EXTRACT_SOURCE_KEY} is not a 64-hex sha256"]
    if bound != fm.get("source_sha256", ""):
        return [f"{key}: extract is not bound to this source — it was built from "
                f"{bound[:12]}… but the ledger's source hashes to "
                f"{fm.get('source_sha256', '<unset>')[:12]}…; re-extract from the "
                "cited file and re-run --stamp"]
    return []


def extract_only_keys(ledgers: list[Path], extracted_dir: Path,
                      repo_root: Path) -> list[str]:
    """Ledgers whose quotes can be checked here only against their extract: the extract
    is on disk but its source is not (none bound or chosen, refused, or absent), so
    the source bytes are not re-hashed. Such a pass must not be reported as a recheck
    against the source. With the source present, extract_origin_problem confirms the
    extract instead. A stale extract (stale_extract_problem) is not listed: its
    ledger was not checked at all."""
    out = []
    for ledger in sorted(ledgers, key=lambda p: p.stem):
        source = ledger_source_path(ledger, repo_root)
        extract = Path(extracted_dir) / f"{ledger.stem}.txt"
        if stale_extract_problem(ledger.stem, extract):
            continue
        bound = read_frontmatter(ledger).get("file", "")
        refused = bool(bound) and source_binding_problem(bound, repo_root, extracted_dir)
        if extract.exists() and (source is None or refused or not source.is_file()):
            out.append(ledger.stem)
    return out


def unbound_keys(claims_dir: Path) -> list[str]:
    """Stamped ledgers whose extract is tied to no source, sorted. Reportable,
    not a failure: they predate the sidecar and need their corpus to gain one."""
    out = []
    for ledger in ledger_paths(claims_dir):
        fm = read_frontmatter(ledger)
        if fm.get("source_sha256") and not fm.get(EXTRACT_SOURCE_KEY):
            out.append(ledger.stem)
    return out


def check_binding(ledger_path: Path, extract_path: Path,
                  source_path: Path | None,
                  require_identity: bool = False) -> list[str]:
    """Recompute hashes, compare to the recorded stamp; return problems ([] =
    bound & fresh). The compare is what makes the stamp un-forgeable/un-stale.
    Under require_identity (provenance: required) the source-identity fields must
    also be present — hashes prove byte-continuity, identity proves it's the
    intended paper."""
    fm = read_frontmatter(ledger_path)
    key = Path(ledger_path).stem
    if not fm.get("source_sha256") or not fm.get("extract_sha256"):
        return [f"{key}: no provenance stamp (run verify_quotes.py --stamp)"]
    problems: list[str] = identity_problems(fm, key) if require_identity else []
    if fm.get("verified_verdict") != "pass":
        problems.append(f"{key}: verified_verdict is "
                        f"'{fm.get('verified_verdict') or '<unset>'}', not pass")
    if extract_path.exists() and sha256_file(extract_path) != fm["extract_sha256"]:
        problems.append(f"{key}: extract_sha256 stale — extracted/{key}.txt "
                        "changed since the stamp; re-run --stamp")
    problems += binding_problems(fm, key)
    if source_path and source_path.exists() and sha256_file(source_path) != fm["source_sha256"]:
        problems.append(f"{key}: source_sha256 stale — the source file changed "
                        "since the stamp; re-run --stamp")
    # body_sha256 is corpus-free (the ledger hashes itself): a missing one is a
    # pre-v2 stamp; a mismatch means the quoted text was edited after stamping.
    if not fm.get("body_sha256"):
        problems.append(f"{key}: stamp predates body binding (v2) — re-run --stamp")
    elif sha256_text(ledger_body(ledger_path)) != fm["body_sha256"]:
        problems.append(f"{key}: body_sha256 stale — the ledger's quoted text "
                        "changed since the stamp; re-run --stamp")
    return problems


def provenance_mode(config_path: Path) -> str:
    """provenance: off | warn | required (default warn). Read with the kit's flat
    line parse — no PyYAML."""
    if not Path(config_path).is_file():
        return "warn"
    for line in Path(config_path).read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\s*provenance:\s*([A-Za-z]+)", line)
        if m and m.group(1).lower() in ("off", "warn", "required"):
            return m.group(1).lower()
    return "warn"


def main(ledger_dir: Path = LEDGER_DIR,
         extracted_dir: Path = EXTRACTED_DIR,
         repo_root: Path | None = None,
         config_path: Path | None = None,
         stamp: bool = False,
         provenance: str | None = None,
         strict: bool = False) -> int:
    if not ledger_dir.is_dir():
        print(f"[ERROR] ledger dir not found: {ledger_dir}")
        return 2

    ledgers = ledger_paths(ledger_dir)
    if not ledgers:
        # An empty ledger directory is a valid project state (fresh subject,
        # nothing cited yet) — warn, don't abort the commit.
        print(f"[WARNING] no ledgers in {ledger_dir} yet — nothing to verify")
        return 0

    # Strict (configured) projects may not commit ledgers with the corpus gone:
    # without any extracted text there is nothing to verify the quotes against,
    # so a "no extracts" state that silently passes (the pristine path) becomes a
    # hard failure here. ledger_doctor decides strictness; this receives the bool.
    if strict and not stamp and not any(
            (extracted_dir / f"{led.stem}.txt").exists() for led in ledgers):
        print(f"[ERROR] configured project has {len(ledgers)} ledger(s) but no "
              f"extracted text in {extracted_dir} — rebuild the corpus "
              "(fetch_paper.sh + extract_text.py) before committing; quotes "
              "cannot be verified without it.", file=sys.stderr)
        return 1

    repo_root = repo_root or LITERATURE_DIR.parent
    config_path = config_path or (repo_root / "ledger.config.md")
    mode = provenance or provenance_mode(config_path)

    totals = {"pass": 0, "pass_star": 0, "pass_tilde": 0,
              "fail": 0, "skip": 0, "notes": 0}
    binding_problems: list[str] = []
    refused = 0
    command = " ".join(sys.argv) if sys.argv else "verify_quotes.py"
    for ledger in ledgers:
        transcript: list[str] = []
        extract = extracted_dir / f"{ledger.stem}.txt"
        # Before the tally: a verdict reached on an extract laid out by another
        # extractor version would be reported, or stamped, as this kit's.
        if problem := stale_extract_problem(ledger.stem, extract):
            print(f"[ERROR] {ledger.stem}: {problem}")
            refused += 1
            continue
        source = ledger_source_path(ledger, repo_root)
        # A stamp seals one snapshot: the tally, the comparison with a fresh
        # extraction and the recorded hash all read these bytes; the source and
        # the whole ledger file (its file: binding included) are hashed before and
        # after, and the stamp records the body hash taken before the tally, so a
        # file changed mid-run is refused, or shows as stale, rather than sealed
        # under a verdict reached on other bytes.
        snapshot = extract.read_bytes() if stamp and extract.is_file() else None
        source_before = sha256_file(source) if stamp and source and source.is_file() else None
        ledger_before = sha256_file(ledger) if stamp else None
        body_before = sha256_text(ledger_body(ledger)) if stamp else None
        tally = check_ledger(ledger.stem, ledger, extracted_dir, log=transcript,
                             extract_bytes=snapshot)
        for k, v in tally.items():
            totals[k] += v
        bound = read_frontmatter(ledger).get("file", "")
        if bound and (problem := source_binding_problem(bound, repo_root, extracted_dir)):
            print(f"  [FAIL]  {ledger.stem}: {problem}")
            refused += 1
            continue
        if not bound and (problem := unbound_source(ledger.parent.parent, ledger.stem)[1]):
            print(f"  [FAIL]  {ledger.stem}: its source cannot be chosen: {problem}")
            refused += 1
            continue
        if problem := extract_origin_problem(source, extract):
            print(f"  [FAIL]  {ledger.stem}: {problem}")
            refused += 1
            if stamp:
                continue
        if stamp:
            if source is not None and source_before is not None and snapshot is not None:
                problem = reextract_problem(source, extract, extract_bytes=snapshot)
                if problem is None and sha256_file(source) != source_before:
                    problem = f"{source.name} changed while it was being verified"
                if problem is None and sha256_file(ledger) != ledger_before:
                    problem = f"{ledger.name} changed while it was being verified"
                if problem is None and mode == "required" and (
                        gaps := identity_problems(read_frontmatter(ledger), ledger.stem)):
                    problem = "; ".join(gaps) + " (provenance: required)"
                if problem:
                    print(f"  [FAIL]  {ledger.stem}: not stamped — {problem}")
                    refused += 1
                    continue
                kv = stamp_ledger(ledger, extract, source, verdict_for(tally),
                                  reextracted_from=source_before,
                                  extract_sha256=hashlib.sha256(snapshot).hexdigest(),
                                  body_sha256=body_before)
                rec = write_run_record(ledger, kv, transcript, repo_root, command)
                print(f"  [STAMP] {ledger.stem}: verdict={kv['verified_verdict']} "
                      f"source={kv['source_sha256'][:12]}… "
                      f"extract={kv['extract_sha256'][:12]}…")
                print(f"  [RUN]   {ledger.stem}: run-record {rec.parent.name}/{rec.name}")
            else:
                print(f"  [FAIL]  {ledger.stem}: cannot stamp — missing source "
                      f"({source}) or extract ({extract})")
                refused += 1
        elif mode != "off":
            # Under provenance: required the source-identity fields are checked
            # too (hashes prove byte-continuity; identity proves it's the paper).
            binding_problems.extend(
                check_binding(ledger, extract, source, require_identity=(mode == "required")))

    print(f"[SUMMARY] {len(ledgers)} ledgers | {totals['pass']} PASS exact | "
          f"{totals['pass_star']} PASS* (letters-only fallback) | "
          f"{totals['pass_tilde']} PASS~ (maths fallback) | "
          f"{totals['fail']} FAIL | {totals['skip']} SKIP (short) | "
          f"{totals['notes']} editorial notes | {refused} ledger(s) refused")

    extract_only = extract_only_keys(ledgers, extracted_dir, repo_root)
    if extract_only:
        print(f"[NOTE] {len(extract_only)} ledger(s) checked against the extract only — the "
              "raw source is absent, so its bytes were not re-hashed: "
              f"{', '.join(extract_only)}")

    if binding_problems and not stamp:
        header = ("[ERROR] provenance binding failed (provenance: required) — a "
                  "stamp is missing, stale, or not pass:" if mode == "required"
                  else "[WARNING] provenance not bound (provenance: warn) — run "
                  "verify_quotes.py --stamp to record/refresh:")
        print(header, file=sys.stderr)
        for problem in binding_problems:
            print(f"  - {problem}", file=sys.stderr)

    fired = bool(totals["fail"] or refused
                 or (mode == "required" and binding_problems and not stamp))
    return 1 if fired else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(
        description="Check ledger quotes against their sources; stamp/bind provenance.")
    ap.add_argument("--stamp", action="store_true",
                    help="compute + write source/extract sha256 + verdict into each "
                    "ledger's frontmatter (the explicit step; the git hook never mutates files)")
    ap.add_argument("--provenance", choices=("off", "warn", "required"), default=None,
                    help="override the provenance posture (default: provenance: in ledger.config.md)")
    ap.add_argument("--strict", action="store_true",
                    help="configured-project mode: fail if ledgers exist but no extracted "
                    "corpus is present to verify them against (pre-commit passes this when "
                    "ledger_doctor reports the project is configured)")
    args = ap.parse_args()
    sys.exit(main(stamp=args.stamp, provenance=args.provenance, strict=args.strict))
