#!/usr/bin/env python3
# === SCRIPT: ledger_md — the one reader of a document's marker blocks ===
# INPUTS : a ledger Markdown file (the grammar of spec/INTERCHANGE.md §2), or any
#          Markdown document declaring fields under `## ` headings (inquiry.md).
# OUTPUT : MarkdownBlock records; every marker parser in the kit resolves fields
#          through these rather than scanning the file itself.
#
# A ledger contains prose ABOUT its own markers as well as markers carrying data:
# a header sentence beginning `**Locus:**` describing the convention, a fenced
# example showing `**ID:**`, a quoted span that mentions a field inline. A scan of
# the whole file cannot tell the two apart, counts the documentation as data, and
# fails silently — an inflated claim-id set makes a bogus `#slug` citation resolve,
# and an inflated locus set inflates every convergence score computed from it.
#
# So field lookup is defined once, here, and every consumer routes through it. Two
# tools reading one field with two different scopes is the defect this prevents.
from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "literature"))
from verify_quotes import (ELLIPSIS_RE, MIN_SEGMENT_CHARS, code_flags,  # noqa: E402
                           is_quote_line, markup_problems, quote_text,
                           span_assertion_length)

CLAIM_HEADER_RE = re.compile(r"^##\s+claim\b", re.IGNORECASE)
CLAIM_NUMBER_RE = re.compile(r"^##\s+claim\s+(\d+)\b", re.IGNORECASE)
# Exactly two hashes: a `###` sub-heading stays inside its parent's block.
SECTION_HEADER_RE = re.compile(r"^##\s+\S")
# A claim's stable name: `**ID:** <slug>` on a line of its block.
ID_RE = re.compile(r"^\*\*ID:\*\*\s*([\w-]+)", re.IGNORECASE)
# What a citation needs: the whole declared value is one slug. ID_RE alone reads the
# slug prefix of `**ID:** x.y`, and a citation must not resolve through half a name.
ID_LINE_RE = re.compile(r"^\*\*ID:\*\*(.*)$", re.IGNORECASE)
_WHOLE_SLUG_RE = re.compile(r"[\w-]+")


@dataclass(frozen=True)
class MarkdownBlock:
    """One `## ` section. `text` keeps the block verbatim; `marker_lines` is the
    subset a field may be read from; `quote_lines` the blockquote lines outside
    code, the only ones that can carry the block's quotations."""

    ordinal: int
    header: str
    text: str
    marker_lines: tuple[str, ...]
    quote_lines: tuple[str, ...] = ()
    line: int = 0  # 0-based index of the header line in the whole document

    def field(self, pattern: re.Pattern[str]) -> re.Match[str] | None:
        """First match of a `**Field:**` pattern among this block's marker lines."""
        for line in self.marker_lines:
            m = pattern.match(line)
            if m:
                return m
        return None

    def fields(self, pattern: re.Pattern[str]) -> list[re.Match[str]]:
        """Every match, for fields a claim may carry more than once."""
        return [m for line in self.marker_lines if (m := pattern.match(line))]


def fenced_flags(lines: list[str]) -> list[bool]:
    """Per-line flag: True where the line renders as code (verify_quotes.code_flags).

    Code is stripped before headers are found, so a `## Claim` shown inside a
    documentation example never opens a block and never shifts the ordinals that
    positional `#cN` refs resolve through."""
    return code_flags(lines)


def _blocks(source: Path | str, header_re: re.Pattern[str]) -> list[MarkdownBlock]:
    """Every section opened by `header_re`, in header order (ordinals are 1-based).

    Accepts a path or the text itself. Text before the first header is the
    document's preamble — where a file explains its own conventions — and is never
    returned, so documentation of a field cannot be read as a use of it.
    """
    text = source.read_text(encoding="utf-8", errors="ignore") \
        if isinstance(source, Path) else source
    lines = text.splitlines()
    fenced = fenced_flags(lines)

    starts = [i for i, line in enumerate(lines)
              if not fenced[i] and header_re.match(line.strip())]
    blocks: list[MarkdownBlock] = []
    for n, start in enumerate(starts):
        end = starts[n + 1] if n + 1 < len(starts) else len(lines)
        body = lines[start:end]
        marker_lines = tuple(
            line.strip() for i, line in enumerate(body, start=start)
            # A field never appears inside a fence or on a quoted line: the fence is
            # an example and the `>` line is the source's words, not the author's.
            if not fenced[i] and not line.lstrip().startswith(">")
        )
        quote_lines = tuple(
            line.strip() for i, line in enumerate(body, start=start)
            if not fenced[i] and is_quote_line(line)
        )
        blocks.append(MarkdownBlock(ordinal=n + 1, header=lines[start].strip(),
                                    text="\n".join(body).rstrip() + "\n",
                                    marker_lines=marker_lines, quote_lines=quote_lines,
                                    line=start))
    return blocks


def claim_blocks(source: Path | str) -> list[MarkdownBlock]:
    """Every `## Claim` block in a ledger, in header order."""
    return _blocks(source, CLAIM_HEADER_RE)


def resolve_claim(source: Path | str, claim_id: str,
                  id_re: re.Pattern[str]) -> MarkdownBlock | None:
    """The one claim block a `#claim_id` names: an explicit `**ID:**` slug first,
    the positional `cN` ordinal only if no block declares that slug. A claim that
    declares `**ID:** c1` keeps that name even when another claim sits first. None
    when two blocks declare the slug: an ambiguous address names no claim."""
    claim_id = claim_id.lower()
    blocks = claim_blocks(source)
    declared = [b for b in blocks if claim_id in {m.group(1).lower() for m in b.fields(id_re)}]
    if len(declared) > 1:
        return None
    if declared:
        return declared[0]
    for block in blocks:
        if claim_id == f"c{block.ordinal}":
            return block
    return None


def claim_id_sets(source: Path | str) -> tuple[set[str], set[str]]:
    """(ordinals, slugs): `c1, c2, …` by header order, and the declared `**ID:**` slugs.
    Kept apart so a strict reader can refuse a bare ordinal, which re-points when claims
    are reordered, while honouring a declared slug even when it is named `c1`."""
    ordinals: set[str] = set()
    slugs: set[str] = set()
    for block in claim_blocks(source):
        ordinals.add(f"c{block.ordinal}")
        slugs.update(m.group(1).lower() for m in block.fields(ID_RE))
    return ordinals, slugs


def declared_claim(ledger: Path, slug: str) -> tuple[MarkdownBlock | None, str]:
    """The claim a declared `**ID:**` names, and "" — or None and why not. Declared IDs
    only: a positional `cN` names no claim here unless a block declares it. A ledger
    whose markup hides its quotations, two blocks declaring the slug, and a claim with
    no quotation each name no checked claim."""
    lines = ledger.read_text(encoding="utf-8").splitlines()
    if problems := markup_problems(lines):
        return None, (f"{ledger.name} has {problems[0]}; a ledger may carry no code example "
                      "or raw HTML, so its quotations cannot be read")
    slug = slug.lower()
    declared = [b for b in claim_blocks(ledger)
                if slug in {m.group(1).lower() for m in b.fields(ID_RE)}]
    if not declared:
        return None, f"no claim declares **ID:** {slug} in {ledger.name}"
    if len(declared) > 1:
        return None, (f"more than one claim in {ledger.name} declares **ID:** {slug}, so "
                      "the address names no single claim")
    block = declared[0]
    id_values = [m.group(1).strip() for line in block.marker_lines
                 if (m := ID_LINE_RE.match(line))]
    if len(id_values) > 1:
        return None, (f"claim '{slug}' in {ledger.name} declares more than one **ID:**, "
                      "so it has no single name")
    if not _WHOLE_SLUG_RE.fullmatch(id_values[0]):
        return None, (f"claim '{slug}' in {ledger.name} declares **ID:** {id_values[0]}, "
                      "which is not one slug (letters, digits, _ and -)")
    if not carries_assertable_quotation(block):
        return None, (f"claim '{slug}' in {ledger.name} carries no quotation the quote check "
                      f"can assert (a span of {MIN_SEGMENT_CHARS} or more letters and digits), "
                      "so there is nothing checked for the citation to rest on")
    return block, ""


def carries_assertable_quotation(block: MarkdownBlock) -> bool:
    """Whether the block holds a quotation the quote check can return a verdict on: one
    with an ellipsis-split span long enough to PASS (a shorter span can only SKIP). The
    one rule for whether a claim has evidence to rest on, for citations and the graph. A
    span's length is the one the quote check gates it by (span_assertion_length)."""
    quotations = [q for line in block.quote_lines if (q := quote_text(line[1:]))]
    return any(span_assertion_length(span) >= MIN_SEGMENT_CHARS
               for q in quotations for span in ELLIPSIS_RE.split(q))


def heading_blocks(source: Path | str) -> list[MarkdownBlock]:
    """Every `## ` section, for a document that carries fields without claim
    blocks — content/inquiry.md declares a sub-question id under each heading."""
    return _blocks(source, SECTION_HEADER_RE)


def claim_numbers(source: Path | str) -> list[int]:
    """The authored `## Claim N` numbers, in order; unnumbered claims are skipped."""
    return [int(m.group(1)) for b in claim_blocks(source)
            if (m := CLAIM_NUMBER_RE.match(b.header))]
