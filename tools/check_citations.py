# === SCRIPT: Citation coverage gate — every citation token has paper + ledger ===
# Purpose: the agent-neutral core of the quote-first guarantee. For every citation
#          token `[@<key>:<slug>]` in gated prose (tools/citation_tokens.py) it checks:
#            Layer 1  the source on disk: the ledger's `file:` binding, or a usable
#                     REGISTER.tsv row for exactly <key> (needs the local corpus)
#            Layer 2  the ledger literature/verified_claims/<key>.md, exactly
#            Layer 2b a claim in it declaring **ID:** <slug>, carrying a quotation
#          An author–year citation ("(Smith 2020 #slug)") is no token: one naming a
#          claim fails with the token to write instead; a bare one is reported.
#          All three enforcement points call this one script, so the check
#          cannot drift between them:
#            - Claude Code hook   .claude/hooks/verify-citations.sh  (--stdin)
#            - pre-commit         .githooks/pre-commit               (full)
#            - CI                 .github/workflows/ci.yml           (--no-corpus:
#              the corpus is git-ignored, so CI enforces ledger coverage only)
#          Numeric/superscript citation styles ([42], method.⁵⁴) cannot be
#          resolved to a ledger without a references map; they are DETECTED and
#          reported per the numeric_citations: config posture (warn by default;
#          set block to fail on them), or a --numeric override — never silently passed.
# INPUTS : prose via --stdin (with --path for gating) or positional paths
#          (.md files / directories, default: content); ledger.config.md
#          (gated_paths), literature/REGISTER.tsv + verified_claims/.
# OUTPUTS: stdout [INFO]; stderr [WARNING]/[ERROR]. Exit 0 = clean / ungated /
#          no citations; 1 = gate fired (missing paper or ledger, or numeric
#          markers under --numeric block); 2 = usage/config error.
# Run    : python3 tools/check_citations.py content
#          printf '%s' "$TEXT" | python3 tools/check_citations.py --stdin --path <file>
from __future__ import annotations

import argparse
import html
import json
import os
import re
from dataclasses import dataclass
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ledger_md import claim_blocks, claim_numbers  # noqa: E402
from ledger_md import ID_RE as _ID_RE, claim_id_sets as ledger_claim_id_sets  # noqa: E402
from ledger_md import declared_claim  # noqa: E402
from citation_tokens import find_tokens, malformed_openers, prose_mask  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "literature"))
from verify_quotes import (SOURCE_SUFFIXES, ledger_path, ledger_paths,  # noqa: E402
                           read_frontmatter, source_binding_problem, source_path_problem,
                           unbound_source)

# Surfaces a project may not have written yet; gated wherever they are declared, so
# ledger_doctor does not read a missing one as a typo.
OPTIONAL_GATED = ["content/finding.md", "content/assessments/"]
# Default gated prefixes when ledger.config.md has no usable gated_paths: value.
DEFAULT_GATED = ["content/concept_notes/", "content/literature_reviews/", *OPTIONAL_GATED]

# Citation patterns, in priority order. Later (broader) patterns are suppressed
# where they overlap an earlier match, so "Smith & Jones (2020)" yields only
# smith 2020, never a spurious jones 2020. Years are constrained to 19xx/20xx
# so "(Model 4096)" can never look like a citation.
#
# Priority is load-bearing, not cosmetic: every pattern captures the FIRST author,
# because a ledger is keyed by first author. A longer author list must therefore be
# matched before a shorter one can match its TAIL. Without the 3+-author pattern below,
# "Mwangi, Haddad & Larsen 2009" was matched by the "A & B" pattern as
# "Haddad & Larsen 2009" — attributing the cite to the middle author, demanding a
# haddad_2009 ledger that convention says will never exist, and never checking the
# real mwangi_2009 ledger at all.
def _initial_class() -> str:
    """A regex class of every letter that can open a surname: any letter that is not
    lowercase (Latin, Greek and Cyrillic capitals, and uncased scripts such as CJK),
    written as code-point ranges so the class stays small."""
    ranges: list[tuple[int, int]] = []
    for cp in range(0x10000):
        ch = chr(cp)
        if ch.isalpha() and not ch.islower():
            if ranges and ranges[-1][1] == cp - 1:
                ranges[-1] = (ranges[-1][0], cp)
            else:
                ranges.append((cp, cp))
    return "".join(re.escape(chr(a)) if a == b else f"{re.escape(chr(a))}-{re.escape(chr(b))}"
                   for a, b in ranges)


_INITIAL = _initial_class()
# A surname token: an opening letter, then letters, apostrophes, hyphens or en dashes —
# never digits, so "Smith2020" is not a name.
_NAME = rf"[{_INITIAL}](?:[^\W\d_]|['’\-–])*"
# Lower-case particles that belong to the surname ("van der Waals", "de Vries"); the
# captured author keeps them, so the cite never resolves to a different ledger.
_PARTICLE = r"(?i:van|von|de|der|den|del|della|di|da|du|le|la|ter|ten|dos|das)\s+"
AUTHOR = rf"(?:{_PARTICLE})*{_NAME}"
YEAR = r"((?:1[5-9]|20)\d{2}[a-z]?)"
# The conjunction closing an author list. "and" must be whitespace-delimited (so
# "Smithand Jones" cannot match); "&" may be tight ("Smith&Jones"). Ordinary prose
# spells the conjunction as often as it uses the ampersand, and an unsupported form
# does not fail safe — it falls through to a narrower pattern that matches the TAIL
# and credits the wrong author.
CONJ = r"(?:\s*&\s*|\s+and\s+)"
# Optional per-claim ref: "(Smith 2020 #c1)". Placed before the closing paren
# so the paren-anchored patterns still match.
CLAIM = r"(?:,?\s*#(?P<claim>[\w-]+))?"
# A writer's note after the year or claim, up to the closing parenthesis ("#id, p. 12").
# It holds no `#`, so a note can never swallow a claim reference.
NOTE = r"(?:\s*[,:][^()#]*?)?"
CITATION_PATTERNS = [
    # Smith et al. 2020 / Smith et al. (2020) / (Smith et al. 2020 #c1)
    re.compile(rf"({AUTHOR})\s+et\s+al\.?,?\s*\(?{YEAR}{CLAIM}\)?"),
    # Smith, Jones & Brown 2020 / Mwangi, Haddad, and Larsen (2009) — 3+ authors
    # spelled out, with or without the Oxford comma. Must precede the two-author
    # pattern: it would otherwise match the tail pair and credit a middle author.
    re.compile(rf"({AUTHOR})(?:,\s*{AUTHOR})+,?{CONJ}{AUTHOR},?\s*\(?{YEAR}{CLAIM}\)?"),
    # Smith & Jones 2020 / Smith and Jones (2020) / (Smith & Jones 2020 #c1)
    re.compile(rf"({AUTHOR}){CONJ}{AUTHOR},?\s*\(?{YEAR}{CLAIM}\)?"),
    # Smith, Jones, Brown (2020 #c1) — a list with no conjunction is read only when it
    # names a claim, so a run of place names before a year is never taken for a cite.
    re.compile(rf"({AUTHOR})(?:,\s*{AUTHOR}){{2,}},?\s*\(?{YEAR},?\s*#(?P<claim>[\w-]+)\)?"),
    # Single-author, PAREN-ANCHORED only — "(Smith 2020)" / "Smith (2020)".
    # Requiring the parenthesis is the false-positive control: bare running
    # text ("Since 2020", "by 2020") never matches.
    re.compile(rf"\(\s*({AUTHOR}),?\s*{YEAR}{CLAIM}{NOTE}\s*\)"),
    re.compile(rf"({AUTHOR})\s+\(\s*{YEAR}{CLAIM}{NOTE}\s*\)"),
]
# The narrative single-author pattern, which must not read the last name of a list.
_NARRATIVE = CITATION_PATTERNS[-1]
_LIST_BEFORE = re.compile(rf"{_NAME}\s*,\s*{_NAME}\s*,\s*$")

# Inside one parenthesis: cites separated by ";" (or by "," before the next
# "Surname YEAR"), each possibly opened by a lead-in and followed by a locator.
_LEAD_IN = re.compile(r"^\s*(?:(?:see also|see|but see|e\.g\.|i\.e\.|cf\.|compare|also|and|&)"
                      r",?\s+)+", re.IGNORECASE)
_LOCATOR = re.compile(r"(?:,\s*(?:pp?|ch|chap|sec|fig|figs|para)\.?\s*[\w–-]+"
                      r"|:\s*[\d–-]+)", re.IGNORECASE)
_PAREN = re.compile(r"\(([^()]*)\)")
# Text after a claim reference and a comma or colon is the writer's note ("#id, FIPS 203").
_AFTER_CLAIM = re.compile(r"(#[\w-]+)\s*[,:].*$", re.DOTALL)
# A piece of a parenthesis ends after a claim reference, or after a year that a separator
# and the next author follow — never inside an author list, whose tail is no cite.
_PIECE_END = re.compile(rf"#[\w-]+|(?<![\w]){YEAR}(?=\s*(?:,|;|\band\b|&)\s*"
                        rf"(?:(?:see also|see|e\.g\.|cf\.|also),?\s+)*{AUTHOR})")
_NESTED_LOCATOR = re.compile(r"[(\[]\s*(?:pp?|ch|chap|sec|fig|figs|para)\.?\s*[\w–-]+\s*[)\]]",
                             re.IGNORECASE)


# Words that can precede a year without being a surname. Two-letter surnames (Li, Wu,
# Ng, He) are cited like any other, so only words that are never surnames go here.
STOPWORDS = frozenset("""
    al et de van la von der del den und the of between since during figure
    table section chapter volume issue page review report code progress
    january february march april may june july august september october
    november december
    a i in by see ref refs vol no pp eq equation appendix fig figs model note
    before after around until over under from circa version release published
    updated accessed copyright
    an as at is it on or to up
""".split())

# Numeric / superscript citation markers — detectable but not resolvable
# without a references map.
NUMERIC_BRACKET_RE = re.compile(r"\[\d{1,3}(?:\s*[,–-]\s*\d{1,3})*\]")
# A superscript counts as a *citation* marker only when it attaches to the end
# of a word (≥2 ASCII letters, e.g. "previously⁴²") or to sentence punctuation
# ("method.⁵⁴"). A superscript on a single variable, a Greek letter, or a ")"
# is a maths exponent — κ², O(log N)³, N² — not a citation, so it is NOT
# flagged.
SUPERSCRIPT_RE = re.compile(r"(?:[A-Za-z]{2}|[.,;:])([⁰¹²³⁴-⁹]+)")


def log_info(msg: str) -> None:
    print(f"[INFO] {msg}")


def log_warning(msg: str) -> None:
    print(f"[WARNING] {msg}", file=sys.stderr)


def log_error(msg: str) -> None:
    print(f"[ERROR] {msg}", file=sys.stderr)


def parse_config(config_path: Path) -> dict[str, str]:
    """Loose `key: value` parse of ledger.config.md (placeholders tolerated)."""
    config: dict[str, str] = {}
    if not config_path.is_file():
        return config
    for line in config_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, _, value = line.partition(":")
        config[key.strip()] = value.strip()
    return config


def gated_prefixes(config: dict[str, str]) -> list[str]:
    """gated_paths: from config; the kernel default when absent/placeholder.

    `none` gates nothing, and says so deliberately — an empty list here is a declaration,
    which is what distinguishes it from a gated_paths that simply matches no file."""
    raw = config.get("gated_paths", "").split("#", 1)[0].strip()
    if not raw or PLACEHOLDER_RE.fullmatch(raw):
        return DEFAULT_GATED
    if raw.lower() == "none":
        return []
    # A value naming no entry (`,`) is not the `none` declaration: it falls back to
    # the default, the stricter reading, and declaration_problems reports it.
    return [p.strip() for p in re.split(r"[,\s]+", raw) if p.strip()] or DEFAULT_GATED


# The template's unfilled form is one `<...>` value; a path that merely starts with `<`
# is a path.
PLACEHOLDER_RE = re.compile(r"<[^<>]*>")


def names_no_entry(config: dict[str, str]) -> str | None:
    """The gated_paths value when it is filled in yet names no entry (`,`), else None."""
    raw = config.get("gated_paths", "").split("#", 1)[0].strip()
    if raw and not PLACEHOLDER_RE.fullmatch(raw) and raw.lower() != "none" \
            and not [p for p in re.split(r"[,\s]+", raw) if p.strip()]:
        return raw
    return None


def declaration_problems(config: dict[str, str], root: Path) -> list[str]:
    """What is wrong with the gated_paths declaration, in any project state: a value
    that names no entry, every entry the gate refuses to read, and every entry that does
    not exist (the optional surfaces excepted before they are written). The full scan
    blocks on these, so a project cannot commit green while a declared scope is dropped."""
    problems = []
    if raw := names_no_entry(config):
        problems.append(f"gated_paths {raw!r} names no entry; write `none` to gate nothing")
    value = config.get("gated_paths", "").split("#", 1)[0].strip()
    parts = entry_parts(value) if PLACEHOLDER_RE.fullmatch(value) else None
    if parts and any(_locate(root, parts)):
        problems.append(f"gated_paths {value!r} reads as the unfilled template value, yet "
                        f"names an existing path; write it as {value + '/'!r} to gate it")
    problems.extend(f"gated_paths entry {item}"
                    for item in entry_problems(gated_prefixes(config), root))
    return problems


def project_parts(path_str: str, root: Path) -> tuple[str, ...] | None:
    """The path's components relative to the project root, casefolded, after resolving
    links and `..` (a relative path is read from the root); None outside the project.
    Every reader decides scope from these, so the gate and the pages cannot disagree
    about which file a path names."""
    path = Path(path_str.replace("\\", "/"))
    path = path if path.is_absolute() else root / path
    try:
        rel = path.resolve().relative_to(root.resolve())
    except ValueError:
        return None
    return tuple(part.casefold() for part in rel.parts)


def is_prose_file(path: Path | str) -> bool:
    """A Markdown file, by extension, case ignored: the one rule for which files hold
    prose, shared by discovery and the write-time check."""
    return Path(str(path)).suffix.casefold() == ".md"


@dataclass(frozen=True)
class Scope:
    """One gated_paths entry as the project resolves it: `parts` are the casefolded
    project-relative components of where it points, `exact` says it names one file,
    and `targets` are the existing paths it reaches (empty before it is written)."""
    entry: str
    parts: tuple[str, ...]
    exact: bool
    targets: tuple[Path, ...]


def entry_parts(prefix: str) -> tuple[str, ...] | None:
    """An entry's components when it is written as a plain path from the project root
    (a leading `./` allowed); None for any other spelling. An absolute path, or one
    with a `.` or `..` part, means different folders depending on how links along the
    way resolve, so no reader is left to interpret it."""
    spelt = prefix.strip().replace("\\", "/")
    if spelt.startswith("/"):
        return None
    while spelt.startswith("./"):
        spelt = spelt[2:]
    parts = tuple(part for part in spelt.split("/") if part)
    if not parts or any(part in (".", "..") for part in parts):
        return None
    return parts


def _locate(root: Path, parts: tuple[str, ...]) -> tuple[list[Path], bool]:
    """Every existing path below root whose components equal `parts` with case
    ignored, so two folders differing only in case are both reached, and whether the
    way there passes through a link (which leaves the entry unread). An empty list
    means the entry is not written yet."""
    current = [root]
    for part in parts:
        reached = [base / name for base in current if base.is_dir()
                   for name in sorted(os.listdir(base)) if name.casefold() == part.casefold()]
        if any(path.is_symlink() for path in reached):
            return [], True
        current = reached
        if not current:
            break
    return current, False


def _entry_status(prefix: str, root: Path) -> tuple[Scope | None, str | None]:
    """The scope an entry gates, or the reason it gates nothing."""
    parts = entry_parts(prefix)
    if parts is None:
        return None, "write it as a plain path from the project root, with no `.`, `..` or leading `/`"
    targets, linked = _locate(root, parts)
    if linked:
        return None, "passes through a link; name the folder or file it points to"
    if "verified_claims" in (part.casefold() for part in parts):
        return None, "ledgers under verified_claims/ are never gated prose"
    exact = (is_prose_file(parts[-1]) and not prefix.strip().endswith("/")
             and not any(target.is_dir() for target in targets))
    scope = Scope(prefix, tuple(part.casefold() for part in parts), exact, tuple(targets))
    return scope, None if targets else "does not exist in the project"


def refused_reason(prefix: str, root: Path) -> str | None:
    """Why the gate refuses to read this entry, or None if it reads it (written or not)."""
    scope, reason = _entry_status(prefix, root)
    return reason if scope is None else None


def gated_scopes(prefixes: list[str], root: Path) -> list[Scope]:
    """Every entry read once, the same way for scope, discovery and the doctor: a plain
    path from the root, through no link, its folders matched on disk with case ignored.
    An entry not written yet still gates what is later written there; an entry spelt
    any other way gates nothing, and the doctor reports it."""
    return [scope for prefix in prefixes
            if (scope := _entry_status(prefix, root)[0]) is not None]


def is_gated(path_str: str, prefixes: list[str], root: Path,
             scopes: list[Scope] | None = None) -> bool:
    """Gated prose = a Markdown file inside the project, under a gated entry and not a
    verified_claims/ ledger, all judged on where the path resolves to: its extension,
    its place and the entry it falls under. An entry naming a Markdown file gates
    exactly that file; any other entry gates what lies beneath it. Folding case can
    only gate more, which keeps the gate the stricter side."""
    parts = project_parts(path_str, root)
    if not parts or "verified_claims" in parts or not is_prose_file(parts[-1]):
        return False
    for scope in gated_scopes(prefixes, root) if scopes is None else scopes:
        under = parts == scope.parts if scope.exact else parts[:len(scope.parts)] == scope.parts
        if under:
            return True
    return False


def edited_text(path: Path, payload: str) -> str:
    """The file at `path` as an Edit described by `payload` (JSON with old_string,
    new_string, replace_all, or an `edits` list of those) leaves it. A fragment alone
    can miss what the edit makes: deleting the `\\` of an escaped token creates a token
    with no token in the new text. Line endings are kept as on disk, so a CRLF edit
    matches. With no file, the new text is checked alone. ValueError when the payload
    is not an object."""
    edit = json.loads(payload)
    if not isinstance(edit, dict):
        raise ValueError(f"expected an object, got a JSON {type(edit).__name__}")
    edits = edit["edits"] if isinstance(edit.get("edits"), list) else [edit]
    if not path.is_file():
        return "\n".join(str(e.get("new_string", "")) for e in edits if isinstance(e, dict))
    with path.open(encoding="utf-8", errors="ignore", newline="") as handle:
        current = handle.read()
    for step in edits:
        if not isinstance(step, dict):
            raise ValueError("an edit in `edits` is not an object")
        old, new = str(step.get("old_string", "")), str(step.get("new_string", ""))
        count = current.count(old) if old else 0
        if count == 0 or (count > 1 and not step.get("replace_all")):
            # The Edit tool refuses this edit, so the file will not change; check
            # what it would have written as well, so a refusal is never a pass.
            current = current + "\n" + new
            continue
        current = current.replace(old, new) if step.get("replace_all") \
            else current.replace(old, new, 1)
    return current


def gated_files(prefixes: list[str], root: Path) -> list[Path]:
    """Every gated prose file in the project, once each by resolved path. The walk
    starts at each entry's resolved targets and does not follow links to folders:
    every gated file resolves to a path below some entry's resolved target, so it is
    reached there, and a file elsewhere that links into one adds nothing. The citation
    gate and the record-reference check both enumerate through this."""
    scopes = gated_scopes(prefixes, root)
    found: list[Path] = []
    seen: set[Path] = set()

    def keep(path: Path) -> None:
        resolved = path.resolve()
        if resolved not in seen and is_gated(str(path), prefixes, root, scopes):
            seen.add(resolved)
            found.append(path)

    for target in (t for scope in scopes for t in scope.targets):
        if target.is_file():
            keep(target)
            continue
        for folder, dirs, files in os.walk(target, followlinks=False, onerror=_unreadable):
            dirs[:] = sorted(d for d in dirs if d not in (".git", "verified_claims"))
            for name in sorted(files):
                keep(Path(folder) / name)
    return found


def _unreadable(error: OSError) -> None:
    """A gated folder that cannot be read must fail the scan, never read as empty."""
    raise error


def entry_problems(prefixes: list[str], root: Path) -> list[str]:
    """`entry: reason` for each entry the gate cannot read as written, or that does not
    exist. The optional surfaces (the finding, assessment prose) are gated before they
    are written, so their absence alone is not one; a spelling the gate refuses is."""
    optional = {p.strip("/").casefold() for p in OPTIONAL_GATED}
    problems: list[str] = []
    for prefix in prefixes:
        scope, reason = _entry_status(prefix, root)
        unwritten_optional = (scope is not None
                              and "/".join(scope.parts) in optional)
        if reason and not unwritten_optional:
            problems.append(f"{prefix}: {reason}")
    return problems


Cite = tuple[str, str, "str | None", int]   # (author, year, claim, position of its "#")


def _match_cites(text: str) -> list[Cite]:
    """Cites from the patterns in priority order, with overlap suppression. A stopword
    is no author unless it carries a `#claim`, which only a citation does; the narrative
    form never reads the last name of an author list."""
    found: list[Cite] = []
    claimed: list[tuple[int, int]] = []
    for pattern in CITATION_PATTERNS:
        for m in pattern.finditer(text):
            if any(m.start() < end and m.end() > start for start, end in claimed):
                continue
            if pattern is _NARRATIVE and _LIST_BEFORE.search(text[max(0, m.start() - 80):m.start()]):
                continue
            claimed.append((m.start(), m.end()))
            author = re.sub(r"\s+", " ", m.group(1).replace("’", "'")).lower()
            claim = m.groupdict().get("claim")
            if author in STOPWORDS and not claim:
                continue
            found.append((author, m.group(2), claim.lower() if claim else None,
                          m.start("claim") - 1 if claim else -1))
    return found


def _paren_cites(text: str) -> list[Cite]:
    """Each cite in a parenthesis read on its own: the parenthesis is cut after every
    claim reference, at every ";", and after a year that the next cite follows."""
    found: list[Cite] = []
    for group in _PAREN.finditer(text):
        body, base = group.group(1), group.start(1)
        cuts = sorted({0, len(body)} | {m.start() for m in re.finditer(";", body)}
                      | {m.end() for m in _PIECE_END.finditer(body)})
        for a, b in zip(cuts, cuts[1:]):
            raw = body[a:b]
            piece = _LEAD_IN.sub("", raw.lstrip(";,"))
            piece = _AFTER_CLAIM.sub(r"\1", _LOCATOR.sub("", piece)).strip().rstrip(".,;:").strip()
            for author, year, claim, _pos in _match_cites(f"({piece})"):
                pos = raw.lower().find(f"#{claim}") if claim else -1
                found.append((author, year, claim, base + a + pos if pos >= 0 else -1))
    return found


def _normalise(text: str) -> str:
    """NFKC after decoding HTML entities, so a decomposed accent, `&amp;`, a full-width
    parenthesis or a full-width `＃` reads as its ordinary form; a bracketed locator
    inside a cite ("(p. 12)") is blanked to spaces."""
    text = unicodedata.normalize("NFKC", html.unescape(text))
    return _NESTED_LOCATOR.sub(lambda m: " " * len(m.group()), text)


def _citations(text: str) -> list[Cite]:
    text = _normalise(text)
    return _match_cites(text) + _paren_cites(text)


def extract_citations(text: str) -> set[tuple[str, str, str | None]]:
    """All author–year citations in text, as (author_lower, year, claim_id): the
    legacy form, read only to name the token that replaces it. The year keeps its
    suffix (2020b); claim_id is the `#<id>` (lower-cased) or None."""
    return {(a, y, c) for a, y, c, _pos in _citations(text)}


def duplicate_ids(ledger_path: Path) -> set[str]:
    """Explicit **ID:** slugs declared by more than one claim block."""
    seen: set[str] = set()
    dupes: set[str] = set()
    for block in claim_blocks(ledger_path):
        for slug in {m.group(1).lower() for m in block.fields(_ID_RE)}:
            (dupes if slug in seen else seen).add(slug)
    return dupes


def ledger_claim_ids(ledger_path: Path) -> set[str]:
    """Every claim id a ledger carries, ordinals and declared **ID:** slugs. A citation
    token resolves through declared IDs only (ledger_md.declared_claim); graph edges
    still address claims by either."""
    ordinals, slugs = ledger_claim_id_sets(ledger_path)
    return ordinals | slugs


def claim_header_issues(ledger_path: Path) -> str | None:
    """Authored `## Claim N` numbers that are non-contiguous or out of order —
    the footgun behind positional #cN refs (insert/reorder a claim and later
    refs silently re-point). Returns a one-line description, or None if the
    numbers run 1, 2, 3, … in order. Unnumbered claims are ignored (they only
    resolve by **ID:**)."""
    numbers = claim_numbers(ledger_path)
    expected = list(range(1, len(numbers) + 1))
    if numbers and numbers != expected:
        return (f"{ledger_path.name}: ## Claim headers numbered {numbers} — "
                f"expected {expected}; positional #cN refs will re-point. "
                "Use stable **ID:** slugs.")
    return None


def numeric_mode(config: dict[str, str]) -> str:
    """numeric_citations: ignore | warn | block (default warn); --numeric overrides."""
    raw = config.get("numeric_citations", "").split("#", 1)[0].strip().lower()
    return raw if raw in ("ignore", "warn", "block") else "warn"


def find_numeric_markers(text: str) -> list[str]:
    """Bracketed-number and superscript-digit citation markers in text."""
    markers = NUMERIC_BRACKET_RE.findall(text)
    markers += SUPERSCRIPT_RE.findall(text)
    return markers


def author_variants(author: str) -> list[str]:
    """The author as written, plus a punctuation-stripped form (o'brien → obrien)."""
    forms = [author, author.replace(" ", "_")]
    forms += [f.replace("'", "").replace("-", "").replace("–", "").replace(" ", "").replace("_", "")
              for f in forms]
    return list(dict.fromkeys(forms))


def register_usable(register_tsv: Path, author: str, year: str) -> bool:
    """True if REGISTER.tsv has a usable row: key ^author_year[a-z]?$ with
    status verified / downloaded / duplicate_of:<key>."""
    if not register_tsv.is_file():
        return False
    key_re = re.compile(rf"^{re.escape(author)}_{year}[a-z]?$")
    for line in register_tsv.read_text(encoding="utf-8").splitlines()[1:]:
        cols = line.split("\t")
        if len(cols) < 9:
            continue
        if key_re.match(cols[0].lower()):
            status = cols[8]
            if status in ("verified", "downloaded") or status.startswith("duplicate_of:"):
                return True
    return False


def _glob_match(directory: Path, author: str, year: str, suffix: str = "") -> bool:
    """Case-insensitive author*year*[suffix] match among directory's files."""
    if not directory.is_dir():
        return False
    # Anchor the surname with a non-letter boundary so a short name can't match
    # a longer one (author "li" must not be covered by "lin_2020"), and bound
    # the year so "2020" doesn't match "20200". Filenames are <author>_<year>*.
    name_re = re.compile(
        rf"^{re.escape(author)}(?![a-z]).*{year}(?!\d).*{re.escape(suffix)}$")
    return any(
        entry.is_file() and name_re.match(entry.name.lower())
        for entry in directory.iterdir()
    )


def paper_on_disk(literature_dir: Path, author: str, year: str) -> bool:
    return any(
        register_usable(literature_dir / "REGISTER.tsv", v, year)
        or _glob_match(literature_dir, v, year)
        for v in author_variants(author)
    )


def citation_aliases(config: dict[str, str]) -> dict[str, str]:
    """`citation_aliases: <cited key> -> <ledger key>[, …]` from ledger.config.md.

    A cite is resolved to a ledger by filename convention (<author>_<year>), and
    author_variants() already covers punctuation (wq-602 → wq602). An alias covers what
    it cannot: a ledger key that ABBREVIATES the surname. Cite Okonkwo-Adeyemi et al.
    (2020) against a ledger keyed okonkwo_2020 and the resolver misses — the cheap fix is
    to clip the surname in the prose, which lets an internal identifier dictate the
    reader-facing bibliography. The alias keeps the canonical key (what graph edges and
    sealed assessment records address) untouched and the citation accurate."""
    raw = config.get("citation_aliases", "")
    if not raw or raw.startswith("<"):
        return {}
    aliases: dict[str, str] = {}
    for pair in raw.split(","):
        cited, sep, target = pair.partition("->")
        if sep and cited.strip() and target.strip():
            aliases[cited.strip().lower()] = target.strip().lower()
    return aliases


def alias_problems(config: dict[str, str], claims_dir: Path) -> list[str]:
    """An alias must resolve one way only, and to something real."""
    aliases = citation_aliases(config)
    if not aliases:
        return []
    real = {p.stem for p in ledger_paths(claims_dir)}
    problems = []
    for cited, target in sorted(aliases.items()):
        # Shadowing: the cited key is itself a ledger, so the alias would silently
        # redirect cites that already resolve correctly.
        if cited in real:
            problems.append(f"'{cited}' is a real ledger — an alias must not shadow one")
        if real and target not in real:
            problems.append(f"'{cited} -> {target}': no ledger named '{target}'")
    # A duplicated left-hand side never reaches the dict; catch it in the raw text.
    seen, dupes = set(), set()
    for pair in config.get("citation_aliases", "").split(","):
        cited = pair.partition("->")[0].strip().lower()
        if cited:
            dupes.add(cited) if cited in seen else seen.add(cited)
    problems.extend(f"'{d}' is aliased more than once — ambiguous" for d in sorted(dupes))
    return problems


def ledger_path_for(claims_dir: Path, author: str, year: str,
                    aliases: dict[str, str] | None = None) -> Path | None:
    """The verified_claims/<author>*<year>*.md ledger for a cite, or None."""
    if not claims_dir.is_dir():
        return None
    for v in author_variants(author):
        name_re = re.compile(rf"^{re.escape(v)}(?![a-z]).*{year}(?!\d).*\.md$")
        for entry in sorted(claims_dir.iterdir()):
            if entry.is_file() and name_re.match(entry.name.lower()):
                return entry
    # Only when the filename convention misses, so the common path never pays for it.
    target = (aliases or {}).get(f"{author}_{year}")
    if not target:
        return None
    t_author, _, t_year = target.rpartition("_")
    # aliases=None on the retry: an alias points at a real ledger, never at another
    # alias, so a chain (or a cycle) can never form.
    return ledger_path_for(claims_dir, t_author, t_year)


def token_ledger(claims_dir: Path, key: str) -> Path | None:
    """The ledger a token names: exactly verified_claims/<key>.md, never a near match.

    The name must be the directory entry's own spelling: on a case-insensitive
    filesystem `a.md` would also open `a.MD`, which every `*.md` listing (corpus
    detection, the manifest check) skips, so a ledger they never saw could be cited."""
    return ledger_path(claims_dir, key)


def token_source_problem(literature_dir: Path, ledger: Path) -> str | None:
    """Why the source a ledger binds cannot be read here, or None. A declared `file:`
    path decides alone; without one, verify_quotes.unbound_source, the rule the
    extractor follows too. Either path must pass the source-binding rule."""
    root, extracted = literature_dir.parent, literature_dir / "extracted"
    bound = read_frontmatter(ledger).get("file", "")
    if bound:
        if problem := source_binding_problem(bound, root, extracted):
            return f"its source binding is refused: {problem}"
        return None if (root / bound).is_file() else f"the source {ledger.name} binds is not on disk"
    source, problem = unbound_source(literature_dir, ledger.stem)
    if problem:
        return f"its source cannot be chosen: {problem}"
    return None if source is not None else f"the source {ledger.name} binds is not on disk"


def token_source_present(literature_dir: Path, ledger: Path) -> bool:
    """Whether the source a ledger binds is on disk and may stand as its source."""
    return token_source_problem(literature_dir, ledger) is None


def legacy_candidates(claims_dir: Path, author: str, year: str,
                      aliases: dict[str, str] | None = None) -> list[Path]:
    """Every ledger an author–year citation could mean: `<author>_<year>.md` and, for
    a year with no suffix, its lettered siblings (2020a, 2020b); an alias target too."""
    suffix = "" if year[-1].isalpha() else "[a-z]?"
    found: list[Path] = []
    ledgers = ledger_paths(claims_dir)
    for v in author_variants(author):
        name_re = re.compile(rf"^{re.escape(v)}_{re.escape(year)}{suffix}\.md$")
        found += [e for e in ledgers if name_re.match(e.name)]
    target = (aliases or {}).get(f"{author}_{year}")
    if target and (aliased := ledger_path(claims_dir, target)) is not None:
        found.append(aliased)
    return list(dict.fromkeys(found))


def legacy_findings(text: str, label: str, claims_dir: Path,
                    aliases: dict[str, str] | None = None) -> tuple[list[str], list[str]]:
    """(blocking, warnings) for author–year citations in the prose of text. One naming
    a claim ("#slug") blocks: it asserts a checked claim the gate did not check. It
    names the token to write when exactly one ledger declares that claim, and is read
    in the whole file, as tokens are, so no Markdown misreading can hide it. A bare one
    names no claim and is reported only from prose; it is no checked citation either
    way."""
    blocking: list[str] = []
    warnings: list[str] = []
    masked, _ = prose_mask(text)
    found = {c for c in extract_citations(text) if c[2]}
    found |= {c for c in extract_citations(masked) if not c[2]}
    for author, year, claim_id in sorted(found, key=lambda c: (c[0], c[1], c[2] or "")):
        cite = f"{author} {year}" + (f" #{claim_id}" if claim_id else "")
        ledgers = legacy_candidates(claims_dir, author, year, aliases)
        if claim_id is None:
            keys = ", ".join(f"[@{led.stem}:<slug>]" for led in ledgers) or "a ledger first"
            warnings.append(f"{label}: ({cite}) is an author–year citation, which the gate "
                            f"does not check — cite a claim with {keys}")
            continue
        fits = [led for led in ledgers if declared_claim(led, claim_id)[0] is not None]
        if len(fits) == 1:
            fix = f"write [@{fits[0].stem}:{claim_id}]"
        elif fits:
            fix = "it could mean " + " or ".join(f"[@{led.stem}:{claim_id}]" for led in fits)
        else:
            fix = "no ledger declares that claim; write [@<key>:<slug>] for the claim meant"
        blocking.append(f"{label}: ({cite}) is an author–year citation, which the gate "
                        f"cannot check — {fix}")
    return blocking, warnings


def ledger_on_disk(claims_dir: Path, author: str, year: str) -> bool:
    return ledger_path_for(claims_dir, author, year) is not None


def corpus_present(literature_dir: Path) -> bool:
    """A local corpus exists if REGISTER.tsv does, if any file in literature/ carries a
    suffix the source-binding rule accepts (in any case), or if any ledger's `file:`
    names an entry that is on disk, wherever in the project it sits. The kit's
    .gitignore keeps lowercase sources in literature/ out of a clone, so a fresh clone
    normally has none and Layer 1 is skipped there; detection follows the paths the
    binding rule accepts, so a project that keeps its sources elsewhere still gets the
    local checks wherever those sources are present."""
    if (literature_dir / "REGISTER.tsv").is_file():
        return True
    if literature_dir.is_dir() and any(
            entry.name.casefold().endswith(SOURCE_SUFFIXES)
            and (entry.is_file() or entry.is_symlink())
            for entry in literature_dir.iterdir()):
        return True
    root, claims_dir = literature_dir.parent, literature_dir / "verified_claims"
    for ledger in ledger_paths(claims_dir):
        bound = read_frontmatter(ledger).get("file", "")
        if bound and not source_path_problem(bound):
            target = root / bound
            if target.exists() or target.is_symlink():
                return True
    return False


def check_text(text: str, label: str, literature_dir: Path, check_papers: bool,
               aliases: dict[str, str] | None = None
               ) -> tuple[list[str], list[str], list[str]]:
    """Return (missing_paper, missing_ledger, claim_problems) for one gated prose
    blob. Every citation token must name an existing ledger by its exact key and a
    claim in it by a declared **ID:** that carries a quotation; a malformed token, an
    unclosed HTML comment and an author–year citation naming a claim fail too.
    `aliases` only helps an author–year citation name its replacement token."""
    claims_dir = literature_dir / "verified_claims"
    missing_paper: list[str] = []
    missing_ledger: list[str] = []
    claim_problems: list[str] = [
        f"{label}:{line}: an unclosed HTML comment hides the rest of the file from the reader"
        if snippet.startswith("<!--") else
        f"{label}:{line}: malformed citation '{snippet}' — a citation is [@<key>:<slug>]; "
        "write \\[@ for a literal opener"
        for line, snippet in malformed_openers(text)]
    claim_problems += legacy_findings(text, label, claims_dir, aliases)[0]
    for token in find_tokens(text):
        cite = f"{label}:{token.line}: [@{token.address}]"
        ledger = token_ledger(claims_dir, token.key)
        if ledger is None:
            missing_ledger.append(f"{cite} — no ledger verified_claims/{token.key}.md")
            continue
        bound = read_frontmatter(ledger).get("file", "")
        if bound and (refused := source_path_problem(bound)):
            claim_problems.append(f"{cite} — its source binding is refused: {refused}")
            continue
        if check_papers and (why := token_source_problem(literature_dir, ledger)):
            missing_paper.append(f"{cite} — {why}")
            continue
        _block, why = declared_claim(ledger, token.slug)
        if why:
            claim_problems.append(f"{cite} — {why}")
    return missing_paper, missing_ledger, claim_problems


def legacy_warnings(text: str, label: str, literature_dir: Path,
                    aliases: dict[str, str] | None = None) -> list[str]:
    return legacy_findings(text, label, literature_dir / "verified_claims", aliases)[1]


def candidate_files(paths: list[str]) -> list[Path]:
    """Every .md the positional args reach, before gating. Split out of gather_files so
    the caller can tell 'nothing to scan' from 'prose here, but none of it gated'."""
    files: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            files.extend(sorted(f for f in p.rglob("*") if f.is_file() and is_prose_file(f)))
        elif p.is_file():
            files.append(p)
        else:
            log_error(f"path not found: {raw}")
            sys.exit(2)
    return files


def gather_files(paths: list[str], prefixes: list[str], root: Path) -> list[Path]:
    """Expand positional args to the gated .md files they contain."""
    return [f for f in candidate_files(paths) if is_gated(str(f), prefixes, root)]


def declares_configured(config: dict[str, str]) -> bool:
    """Whether ledger.config.md DECLARES a stood-up subject.

    Deliberately the declaration, not ledger_doctor.strict_mode: ledger_doctor imports
    this module, so importing it back would be circular. The declaration is the
    conservative half — a project claiming `configured` is held to the configured rule,
    and one that declares it while half-filled is `broken`, which doctor fails anyway."""
    return config.get("project_state", "").split("#", 1)[0].strip().lower() == "configured"


# Bookkeeping the kernel writes or a project keeps as state — not authored prose, so it
# carries no claim to gate. A configured project holding only these has simply not been
# written yet; it must not be told its gating is wrong. Everything else (inquiry, finding,
# assessments, concept notes, literature reviews) counts as prose.
MACHINERY_FILES = frozenset({"log.md", "crosswalk.md", "source_register.md",
                             "source_flow.md"})
MACHINERY_DIRS = ("_ledger",)


def is_machinery(path: Path) -> bool:
    """Project bookkeeping rather than authored prose."""
    return path.name in MACHINERY_FILES or any(d in path.parts for d in MACHINERY_DIRS)


def unscanned_prose_problem(config: dict[str, str], candidates: list[Path],
                            scanned: list[Path]) -> str | None:
    """A configured project whose gated_paths match none of its prose.

    The failure this exists to stop: coverage reports 'ok — 0 gated file(s) checked' and
    every downstream gate reads green, having verified nothing — for instance when
    gated_paths names empty placeholder directories while the authored prose sits in
    files nothing points at.

    Pristine kits legitimately scan zero (`content/` ships empty by design), so the
    declaration is the discriminator rather than a blanket rule. `gated_paths: none`
    remains an explicit way to say a project gates nothing on purpose. Bookkeeping does
    not count: a freshly configured project holds a log and a crosswalk and no prose yet,
    and must not be told its gating is broken before it has written anything."""
    if scanned or not declares_configured(config):
        return None
    if not gated_prefixes(config):        # `gated_paths: none` — declared, not accidental
        return None
    prose = [p for p in candidates if not is_machinery(p)]
    if not prose:
        return None
    ungated = ", ".join(sorted(p.name for p in prose)[:5])
    return (f"configured project, but gated_paths matches none of its {len(prose)} "
            f"authored prose file(s) — nothing was checked (e.g. {ungated}). Point "
            f"gated_paths at the authored prose, or set `gated_paths: none` to declare "
            f"that this project gates none.")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Quote-first citation coverage gate (paper + ledger per cite).")
    parser.add_argument("paths", nargs="*", default=None,
                        help=".md files or directories to scan (default: content)")
    parser.add_argument("--stdin", action="store_true",
                        help="read one prose blob from stdin (write-time hook mode)")
    parser.add_argument("--path", default=None,
                        help="notional path of --stdin content, for gating")
    parser.add_argument("--edit", action="store_true",
                        help="with --stdin: stdin is an Edit's JSON (old_string, new_string, "
                        "replace_all); the file as it will be after the edit is checked")
    parser.add_argument("--no-corpus", action="store_true",
                        help="skip Layer 1 (paper on disk); ledger coverage only — for CI")
    parser.add_argument("--numeric", choices=("ignore", "warn", "block"), default=None,
                        help="numeric/superscript markers; default reads numeric_citations: "
                        "from config (warn). Overrides the config posture when given.")
    parser.add_argument("--literature-dir", default=str(REPO_ROOT / "literature"),
                        help="override literature/ location (tests)")
    parser.add_argument("--config", default=str(REPO_ROOT / "ledger.config.md"),
                        help="override ledger.config.md location (tests)")
    args = parser.parse_args()

    literature_dir = Path(args.literature_dir)
    config = parse_config(Path(args.config))
    prefixes = gated_prefixes(config)
    # The project is the folder holding the config, even when the config file itself is
    # a link to shared bytes elsewhere: every page reads scope from that folder too.
    root = Path(args.config).absolute().parent.resolve()
    numeric = args.numeric or numeric_mode(config)

    # Write-time (--stdin) sees one file, not the project, so it cannot tell "nothing
    # gated" from "this file isn't gated" — that judgement belongs to the full scan.
    unscanned = None
    if args.stdin:
        if not args.path:
            log_error("--stdin requires --path (the file the content is bound for)")
            return 2
        if not is_gated(args.path, prefixes, root):
            return 0
        text = sys.stdin.read()
        # Read the file where scope found it: a relative --path names a file in the
        # project, whatever directory the checker was started from.
        target = Path(args.path) if Path(args.path).is_absolute() else root / args.path
        try:
            blobs = [(edited_text(target, text) if args.edit else text, args.path)]
        except ValueError as exc:
            log_error(f"--edit payload is not an Edit's JSON object: {exc}")
            return 2
    else:
        # A project may keep all its gated prose outside content/: an absent content/
        # adds nothing to scan, and the gated entries are read below regardless.
        named = [p for p in (args.paths or ["content"])
                 if Path(p).exists() or Path(p).resolve() != root / "content"]
        candidates = candidate_files(named)
        seen: set[Path] = set()
        try:
            scopes = gated_scopes(prefixes, root)
            files = [f for f in [*candidates, *gated_files(prefixes, root)]
                     if is_gated(str(f), prefixes, root, scopes)
                     and not (f.resolve() in seen or seen.add(f.resolve()))]
            blobs = [(f.read_text(encoding="utf-8", errors="ignore"), str(f))
                     for f in files]
        except OSError as exc:
            log_error(f"gated prose could not be read, so it was not checked: {exc}")
            return 2
        unscanned = unscanned_prose_problem(config, candidates, files)

    check_papers = not args.no_corpus
    if check_papers and not corpus_present(literature_dir):
        log_warning("no local corpus (REGISTER.tsv / sources absent) — "
                    "skipping Layer 1 paper-on-disk; ledger coverage still enforced.")
        check_papers = False

    missing_paper: list[str] = []
    missing_ledger: list[str] = []
    claim_problems: list[str] = []
    numeric_markers: list[str] = []
    legacy: list[str] = []
    token_count = 0
    for text, label in blobs:
        mp, ml, cp = check_text(text, label, literature_dir, check_papers,
                                aliases=citation_aliases(config))
        missing_paper.extend(mp)
        missing_ledger.extend(ml)
        claim_problems.extend(cp)
        if numeric != "ignore":
            numeric_markers.extend(f"{label}: {m}" for m in find_numeric_markers(prose_mask(text)[0]))
        legacy.extend(legacy_warnings(text, label, literature_dir, citation_aliases(config)))
        token_count += len(find_tokens(text))

    if missing_paper:
        log_error("Layer 1 — paper not downloaded; citations with no file in "
                  "literature/ and no usable REGISTER.tsv row:\n  - "
                  + "\n  - ".join(missing_paper)
                  + "\nLadder-first: 1) literature/check.sh <author> <year>; "
                  "2) literature/fetch_paper.sh; 3) only if the ladder fails, ask "
                  "the user to download manually (never stub); 4) python "
                  "literature/build_register.py, then re-try.")
    if missing_ledger:
        log_error("Layer 2 — no verified claims; no ledger for the key a citation names:\n  - "
                  + "\n  - ".join(missing_ledger)
                  + "\nRead the paper, Grep the specific claim, write the ledger "
                  "with direct quotes + location, then cite. Quote-first — no exceptions.")
    if claim_problems:
        log_error("Layer 2b — a citation names no checked claim:\n  - "
                  + "\n  - ".join(claim_problems)
                  + "\nCite [@<key>:<slug>], where <slug> is a claim's declared **ID:**. "
                  "Add the claim to the ledger if it is genuinely missing.")
    if numeric_markers:
        msg = ("numeric/superscript citation markers found — this style cannot "
               "be resolved to a verified_claims ledger (unverified):\n  - "
               + "\n  - ".join(numeric_markers))
        if numeric == "block":
            log_error(msg)
        else:
            log_warning(msg)

    # An ambiguous alias makes every cite through it unreliable, so it blocks whether or
    # not any cite used it — the corpus, not the prose, is what is wrong.
    ambiguous = alias_problems(config, literature_dir / "verified_claims")
    if ambiguous:
        log_error("citation aliases must resolve one way only:\n  - "
                  + "\n  - ".join(ambiguous))

    if unscanned:
        log_error(unscanned)
    declared = [] if args.stdin else declaration_problems(config, root)
    if declared:
        log_error("gated_paths declares a scope the gate cannot read, so its prose would "
                  "go unchecked:\n  - " + "\n  - ".join(declared))
    if legacy:
        log_warning("author–year citations are not checked; cite a claim with a token:\n  - "
                    + "\n  - ".join(legacy))

    fired = bool(missing_paper or missing_ledger or claim_problems or ambiguous
                 or unscanned or declared or (numeric_markers and numeric == "block"))
    if not fired and not args.stdin:
        log_info(f"citation coverage ok — {token_count} citation token(s) in "
                 f"{len(blobs)} gated file(s) checked.")
    return 1 if fired else 0


if __name__ == "__main__":
    sys.exit(main())
