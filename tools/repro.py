#!/usr/bin/env python3
# === SCRIPT: ledger repro — measure extraction convergence between two runs ===
# INPUTS : two ledger dirs (verified_claims/-shaped) produced by EXTRACTION.md over
#          the SAME source(s).
# OUTPUT : claim-set agreement (Jaccard over key:slug), sub-question coverage match,
#          attribution match, selection agreement (quotations matched one-to-one by the
#          quote check), and the residual (claims in exactly one run).
# This is the MEASURED side of EXTRACTION.md's near-determinism claim — a number with
# its residual, never an assertion. Read-only; reuses the existing ledger parsers.
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import deque
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))
from ledger_md import claim_id_sets as ledger_claim_id_sets   # (ordinals, **ID:** slugs)
from check_structure import parse_qid_refs          # **Addresses:**/**Crux-of:** qids
from ledger_md import claim_blocks                  # the one reader of claim blocks
from verify_quotes import extract_quotes             # the one reader of quotations
from verify_quotes import ledger_paths, quote_in_text, read_frontmatter, source_mode

ASCII_WHITESPACE = "\t\n\x0b\x0c\r "
CONFIG_NAME = "ledger.config.md"


def _ledgers(d: Path) -> list[Path]:
    return ledger_paths(d)


def run_facts(run_dir: Path) -> tuple[set[str], dict[str, set[str]], set[str]]:
    """For one run dir: (addresses, slug→keys, addressed qids).
    addresses = {"key:slug"}; slug→keys maps a bare slug to the ledger keys it
    appears under (so a unit routed to the wrong voice is detectable)."""
    addresses: set[str] = set()
    slug_keys: dict[str, set[str]] = {}
    for led in _ledgers(run_dir):
        _, slugs = ledger_claim_id_sets(led)
        for slug in slugs:
            addresses.add(f"{led.stem}:{slug}")
            slug_keys.setdefault(slug, set()).add(led.stem)
    qids = {ref.qid for ref in parse_qid_refs(run_dir)}
    return addresses, slug_keys, qids


def _jaccard(a: set[str], b: set[str]) -> float:
    union = a | b
    return len(a & b) / len(union) if union else 1.0


# A blockquote line in a ledger claim: `> "the quoted span"`.
_QUOTE_LINE = re.compile(r"^\s*>\s?(.*)$")
# A claim's coordinate address, when the source has a committed unit manifest.
_LOCUS_LINE = re.compile(r"^\*\*Locus:\*\*\s*([\w-]+)", re.M)


def project_root(claims_dir: Path) -> Path | None:
    """The project a claims directory belongs to: the nearest ancestor, the directory
    itself included, holding ledger.config.md; failing that, the nearest holding a
    literature/ folder; failing that, None (the conventional layout around each
    ledger)."""
    ancestors = [Path(claims_dir).resolve(), *Path(claims_dir).resolve().parents]
    for marker, test in ((CONFIG_NAME, Path.is_file), ("literature", Path.is_dir)):
        for folder in ancestors:
            if test(folder / marker):
                return folder
    return None


def ledger_mode(ledger: Path, repo_root: Path | None = None) -> bool:
    """split_accents for a ledger, by verify_quotes.source_mode. Under an explicit
    `repo_root` the extract whose sidecar is read is <repo_root>/literature/extracted/
    <key>.txt; without one, the conventional layout around the ledger decides both."""
    extract = (None if repo_root is None
               else Path(repo_root) / "literature" / "extracted" / f"{ledger.stem}.txt")
    return source_mode(ledger, read_frontmatter(ledger), extract_path=extract,
                       repo_root=repo_root)


def run_quotes(run_dir: Path, repo_root: Path | None = None) -> dict[tuple[str, str], bool]:
    """{(key, selection): split_accents} over every quotation the quote check reads in
    the run.

    This is the SELECTION signal, independent of slug naming: a claim's true locus is
    the span it lifted, not the slug a reader chose for it. A selection is a quotation
    exactly as verify_quotes.extract_quotes returns it (so a line in code or a comment
    never counts), trimmed of ASCII whitespace and nothing else. Two quotations are one
    selection only when those strings are identical; case, ligature, canonical-
    equivalence, punctuation, spacing and numeral variants stay separate. The value is
    the mode of the ledger's source (ledger_mode, with `repo_root` as the project
    root)."""
    quotes: dict[tuple[str, str], bool] = {}
    for led in _ledgers(run_dir):
        mode = ledger_mode(led, repo_root)
        for quote in extract_quotes(led)[0]:
            quotes[(led.stem, quote.strip(ASCII_WHITESPACE))] = mode
    return quotes


def selection_edges(a: set[str], mode_a: bool, b: set[str],
                    mode_b: bool) -> set[tuple[str, str]]:
    """The pairs (x from a, y from b) of one key's selections that agree: identical
    strings, or each found in the other by verify_quotes.quote_in_text, each search
    reading both sides in the mode of the selection searched. An identical pair agrees
    first, whatever the matcher does with it whole."""
    return {(x, y) for x in a for y in b
            if x == y or (quote_in_text(x, y, split_accents=mode_b)
                          and quote_in_text(y, x, split_accents=mode_a))}


def max_matching(edges: set[tuple[str, str]]) -> int:
    """The size of a maximum one-to-one matching over bipartite edges (left, right), by
    Hopcroft-Karp with an explicit stack, so no selection count reaches the recursion
    limit."""
    adjacent: dict[str, list[str]] = {}
    for left, right in sorted(edges):
        adjacent.setdefault(left, []).append(right)
    left_partner: dict[str, str] = {}
    right_partner: dict[str, str] = {}
    while True:
        layer = {left: 0 for left in adjacent if left not in left_partner}
        queue = deque(layer)
        reachable_free_right = False
        while queue:
            left = queue.popleft()
            for right in adjacent[left]:
                owner = right_partner.get(right)
                if owner is None:
                    reachable_free_right = True
                elif owner not in layer:
                    layer[owner] = layer[left] + 1
                    queue.append(owner)
        if not reachable_free_right:
            return len(left_partner)
        next_edge = dict.fromkeys(adjacent, 0)
        for start in [left for left in adjacent if left not in left_partner]:
            # path[i] is the right vertex that leads from stack[i] to stack[i + 1].
            stack, path = [start], []
            while stack:
                left = stack[-1]
                if next_edge[left] == len(adjacent[left]):
                    layer[left] = None
                    stack.pop()
                    if path:
                        path.pop()
                    continue
                right = adjacent[left][next_edge[left]]
                next_edge[left] += 1
                owner = right_partner.get(right)
                if owner is None:
                    path.append(right)
                    for path_left, path_right in zip(stack, path):
                        left_partner[path_left] = path_right
                        right_partner[path_right] = path_left
                    break
                if layer.get(owner) is not None and layer[owner] == layer[left] + 1:
                    stack.append(owner)
                    path.append(right)


def _by_key(quotes: dict[tuple[str, str], bool]) -> dict[str, tuple[set[str], bool]]:
    grouped: dict[str, tuple[set[str], bool]] = {}
    for (key, selection), mode in quotes.items():
        grouped.setdefault(key, (set(), mode))[0].add(selection)
    return grouped


def selection_agreement(quo_a: dict[tuple[str, str], bool],
                        quo_b: dict[tuple[str, str], bool]) -> tuple[float | None, int]:
    """(score, M): M is the size of a maximum one-to-one matching between the two runs'
    selections for the same key (selection_edges), summed over keys, and the score is
    M / (|A| + |B| - M), or None when neither run holds a quotation.

    Scope: the score reports direct contiguous matching under the quote check's primary
    comparison (quote_in_text), not its labelled PASS*/PASS~ fallbacks, so `εclose` and
    `ǫclose` disagree. Within a run every distinct trimmed string is its own selection,
    so typographic variants one run holds side by side (`efﬁcient` and `efficient`)
    count separately; across runs selections match only where the quote check accepts
    each in place of the other, so `Section Ⅳ` and `Section IV` disagree."""
    if not quo_a and not quo_b:
        return None, 0
    by_a, by_b = _by_key(quo_a), _by_key(quo_b)
    matched = sum(max_matching(selection_edges(*by_a[key], *by_b[key]))
                  for key in by_a.keys() & by_b.keys())
    return round(matched / (len(quo_a) + len(quo_b) - matched), 3), matched


def run_loci(run_dir: Path) -> set[str]:
    """{"key:locus"} over every claim carrying a **Locus:** — the canonical
    coordinate address from the source's unit manifest. This is the strongest
    selection signal: the locus is deterministic, so two runs that keep the same
    unit produce the same address regardless of slug or span choice. Empty when
    no source on the grid yet."""
    loci: set[str] = set()
    for led in _ledgers(run_dir):
        for block in claim_blocks(led):
            if (m := block.field(_LOCUS_LINE)):
                loci.add(f"{led.stem}:{m.group(1).lower()}")
    return loci


_SAME_ROOT = object()


def compare(dir_a: Path, dir_b: Path, repo_root: Path | None = None,
            repo_root_b: Path | None | object = _SAME_ROOT) -> dict:
    """The convergence metrics of two runs; `repo_root` is the project root each run A
    ledger's source mode is resolved against (ledger_mode), and `repo_root_b` the one
    for run B. Omitted, run B shares `repo_root`; an explicit None (a root that could
    not be inferred) resolves run B with no project root, never with run A's."""
    addr_a, slug_a, qid_a = run_facts(dir_a)
    addr_b, slug_b, qid_b = run_facts(dir_b)
    shared_slugs = set(slug_a) & set(slug_b)
    attribution = (sum(slug_a[s] == slug_b[s] for s in shared_slugs) / len(shared_slugs)
                   if shared_slugs else 1.0)
    root_b = repo_root if repo_root_b is _SAME_ROOT else repo_root_b
    selection, shared_spans = selection_agreement(run_quotes(dir_a, repo_root),
                                                  run_quotes(dir_b, root_b))
    loci_a, loci_b = run_loci(dir_a), run_loci(dir_b)
    # locus_agreement is the strongest measure, available only once the source has a
    # committed unit manifest (claims carry **Locus:**): the address is mechanical, so
    # this isolates the one irreducible judgement — keep/drop. None when nothing is on
    # the grid yet, so it never masquerades as 1.0 for un-addressed corpora.
    locus_agreement = round(_jaccard(loci_a, loci_b), 3) if (loci_a or loci_b) else None
    return {
        # Separate scores, none bounding another: coverage_match over sub-question ids
        # and claim_agreement over claim addresses (Jaccard), selection_agreement over
        # quotations matched one-to-one (naming-independent; selection_agreement()).
        # locus_agreement, when present, compares canonical coordinates, so only
        # keep/drop can differ.
        "locus_agreement": locus_agreement,
        "selection_agreement": selection,
        "claim_agreement": round(_jaccard(addr_a, addr_b), 3),
        "coverage_match": round(_jaccard(qid_a, qid_b), 3),
        "attribution_match": round(attribution, 3),
        "shared_loci": len(loci_a & loci_b),
        "shared_spans": shared_spans,
        "shared_claims": len(addr_a & addr_b),
        "total_claims": len(addr_a | addr_b),
        "residual": sorted(addr_a ^ addr_b),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Measure extraction convergence between two ledger dirs.")
    ap.add_argument("run_a", help="ledger dir for run A")
    ap.add_argument("run_b", help="ledger dir for run B")
    ap.add_argument("--root", metavar="DIR",
                    help="project root of both runs' sources (default: inferred per run, "
                         "see project_root)")
    ap.add_argument("--json", action="store_true", help="emit the metrics as JSON")
    args = ap.parse_args(argv)

    a, b = Path(args.run_a), Path(args.run_b)
    if not a.is_dir() or not b.is_dir():
        print(f"[ERROR] both runs must be directories: {a} {b}", file=sys.stderr)
        return 2
    # Below a path that is no directory no source is found, and every ledger would be
    # compared in the PDF default as if the project had none.
    if args.root and not Path(args.root).is_dir():
        print(f"[ERROR] --root is not a directory: {args.root}", file=sys.stderr)
        return 2
    if args.root:
        m = compare(a, b, Path(args.root))
    else:
        m = compare(a, b, project_root(a), project_root(b))
    if args.json:
        print(json.dumps(m, indent=2))
        return 0
    locus = "n/a" if m["locus_agreement"] is None else m["locus_agreement"]
    selection = "n/a" if m["selection_agreement"] is None else m["selection_agreement"]
    print(f"[INFO] repro: locus {locus} · selection {selection} · "
          f"claim-agreement {m['claim_agreement']} · coverage {m['coverage_match']} · "
          f"attribution {m['attribution_match']} · "
          f"residual {len(m['residual'])}/{m['total_claims']}")
    for addr in m["residual"]:
        print(f"  residual: {addr}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
