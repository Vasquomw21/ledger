# === SCRIPT: Coverage gate — cited claims are situated in the argument graph ===
# Addresses the "mechanically green but never modelled" gap: a project can pass every
# gate with an EMPTY graph — citing many claims while never recording a single edge,
# Addresses link, or assessment. This gate,
# OFF by default, asks of a configured project: does each claim a piece of prose
# actually leans on (a citation token [@key:slug]) have at least one role in the
# argument graph? A claim is "situated" if it is the source (grounding) or target
# of an edge, opts into a sub-question (**Addresses:**), or is the subject/grounding
# of a judgement record. A used claim with NONE of these is logged.
#
# Every token names a claim, so every token is checked. The pristine invariant
# holds: default off, and with no gated prose there is nothing to check.
# INPUTS : gated prose under content/ (gated_paths:); literature/verified_claims/;
#          content/assessments/_records/; graph_coverage: in config.
# OUTPUTS: [INFO]/[WARNING]/[ERROR]; exit 0 = ok or posture off/warn; 1 = a gap
#          under graph_coverage: required.
# Run    : python3 tools/check_coverage.py
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from check_citations import gated_files, gated_prefixes, parse_config, token_ledger
import claim_graph as cg
import re
from citation_tokens import find_tokens
from ledger_md import declared_claim

# Read from the block's marker lines only, so a field inside code or a comment is no role.
_ADDRESSES_RE = re.compile(r"^\*\*Addresses:\*\*\s*\S", re.IGNORECASE)
from assess_record import ASSESS_DIR, RECORDS_DIR_NAME
from check_assessment import load_records

REPO_ROOT = Path(__file__).resolve().parents[1]
CLAIMS_DIR = REPO_ROOT / "literature" / "verified_claims"
CONTENT_DIR = REPO_ROOT / "content"


def log_info(msg: str) -> None:
    print(f"[INFO] {msg}")


def log_warning(msg: str) -> None:
    print(f"[WARNING] {msg}", file=sys.stderr)


def log_error(msg: str) -> None:
    print(f"[ERROR] {msg}", file=sys.stderr)


def coverage_mode(config: dict[str, str]) -> str:
    """graph_coverage: off | warn | required (default off — opt-in)."""
    raw = config.get("graph_coverage", "").split("#", 1)[0].strip().lower()
    return raw if raw in ("off", "warn", "required") else "off"


def situated_nodes(claims_dir: Path, assess_dir: Path) -> set[str]:
    """Every claim node (key:slug) that has a role in the graph: an edge endpoint
    (target or grounding/source), or a judgement record's subject/grounding."""
    nodes: set[str] = set()
    for edge in cg.iter_edges(claims_dir):
        nodes.add(cg.canonical(edge.target, edge.originating_key, claims_dir))
        if edge.grounding:
            nodes.add(cg.canonical(cg.Address(None, edge.grounding), edge.originating_key,
                                   claims_dir))
    for _stem, record, _err in load_records(assess_dir / RECORDS_DIR_NAME):
        if record is None:
            continue
        subj = cg.parse_address(str(record.get("subject", "")))
        nodes.add(cg.canonical(subj, subj.key or "", claims_dir))
        for g in record.get("grounding", []):
            nodes.add(cg.canonical(cg.parse_address(str(g)), subj.key or "", claims_dir))
    return {n for n in nodes if n}


def gated_prose(content_dir: Path, prefixes: list[str]) -> list[tuple[str, str]]:
    """(path, text) for each gated prose file in the project content_dir belongs to,
    gated prose outside content/ included."""
    out: list[tuple[str, str]] = []
    for md in gated_files(prefixes, content_dir.parent):
        out.append((str(md), md.read_text(encoding="utf-8", errors="ignore")))
    return out


def coverage_problems(claims_dir: Path, content_dir: Path,
                      prefixes: list[str], assess_dir: Path) -> list[str]:
    """Claims a citation token names that resolve but have no role in the graph."""
    situated = situated_nodes(claims_dir, assess_dir)
    seen: set[str] = set()
    problems: list[str] = []
    for path, text in gated_prose(content_dir, prefixes):
        for token in find_tokens(text):
            ledger = token_ledger(claims_dir, token.key)
            if ledger is None:
                continue                      # missing ledger is check_citations' job
            block, _why = declared_claim(ledger, token.slug)
            if block is None:
                continue                      # an unresolved claim is check_citations' job
            res = cg.resolve(cg.Address(token.key, token.slug), token.key, claims_dir)
            if res.canonical in situated or block.field(_ADDRESSES_RE):
                continue
            if token.address in seen:
                continue
            seen.add(token.address)
            problems.append(f"{path}:{token.line}: [@{token.address}] is cited but the "
                            "claim has no graph role (no edge, **Addresses:**, or "
                            "assessment) — situate it or drop the dependence on it")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Coverage: every cited claim has a role in the argument graph.")
    ap.add_argument("--claims-dir", default=str(CLAIMS_DIR))
    ap.add_argument("--content-dir", default=str(CONTENT_DIR))
    ap.add_argument("--assess-dir", default=str(ASSESS_DIR))
    ap.add_argument("--config", default=str(REPO_ROOT / "ledger.config.md"))
    ap.add_argument("--coverage", choices=("off", "warn", "required"), default=None,
                    help="override the posture (default: graph_coverage: in config)")
    args = ap.parse_args()

    config = parse_config(Path(args.config))
    mode = args.coverage or coverage_mode(config)
    if mode == "off":
        log_info("graph_coverage: off — claim-coverage check skipped.")
        return 0

    problems = coverage_problems(Path(args.claims_dir), Path(args.content_dir),
                                 gated_prefixes(config), Path(args.assess_dir))
    if not problems:
        log_info("coverage ok — every cited claim has a role in the argument graph.")
        return 0
    message = ("cited claims with no role in the argument graph:\n  - "
               + "\n  - ".join(problems))
    if mode == "required":
        log_error(message)
        return 1
    log_warning(message)
    return 0


if __name__ == "__main__":
    sys.exit(main())
