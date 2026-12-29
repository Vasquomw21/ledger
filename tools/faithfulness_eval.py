# === SCRIPT: faithfulness_eval — measure a detector's out-of-context hit-rate ===
# Layer 1 (Fidelity) splits in two. "Is the quote in its source?" is GUARANTEED by
# verify_quotes. "Is the quote used IN CONTEXT, or stretched to support an
# inference it does not warrant?" is the harder half — currently Assisted, never
# measured (faithfulness_probe lists edges; a human/agent files disputes).
#
# This puts a NUMBER on that second half, the way repro.py put one on determinism.
# It is a MEASUREMENT TOOL, NOT A GATE — no posture, no pre-commit/CI hook. It runs a
# detector (the agent/human layer; the kit ships no model) over a small, hand-labelled
# benchmark of real (quote -> inference) pairs and reports its confusion
# matrix + recall/specificity/precision/accuracy.
#
#   --emit-blind   prints {id, source, slug, quote, inference} WITHOUT the gold label
#                  or rationale — the detector's input (it must not see the answer).
#   --score V.jsonl  joins detector verdicts {id, verdict} with gold and scores them.
#   --claims-dir D   finds each embedded quote inside a quotation of ledger D/<key>.md
#                    (verify_quotes.quote_in_text, the quote check's primary comparison),
#                    in the mode of the source under --root, or the root
#                    repro.project_root infers from D.
#
# HONEST BOUNDARY: this measures A
# DETECTOR on a SMALL hand-labelled benchmark — not a kit guarantee, not a property
# that transfers beyond these cases. The gold labels are AUTHOR JUDGEMENT, each
# quote-pinned with a rationale so a sceptic contests a specific label, not the method.
# The benchmark is class-balanced so recall AND specificity are both meaningful (an
# always-"out-of-context" detector scores 100% recall, 0% specificity). The positive
# class is "out-of-context" — the misuse we want to catch.
#
# INPUTS : --bench, a labelled benchmark JSONL (required: the kit ships none);
#          a verdicts JSONL for --score; optionally a verified_claims dir for re-proof.
# OUTPUTS: [INFO] lines, or with --json the JSON alone on stdout and every [INFO] line on
#          stderr; exit 0 ok, 1 on a failed re-proof (with or without --score), 2 on a
#          malformed or unbalanced benchmark or a malformed or unrecognised verdict.
# Run    : python3 tools/faithfulness_eval.py --bench B.jsonl --emit-blind
#          python3 tools/faithfulness_eval.py --bench B.jsonl --score verdicts.jsonl [--json]
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "literature"))
sys.path.insert(0, str(REPO_ROOT / "tools"))
from verify_quotes import extract_quotes, ledger_path, quote_in_text  # noqa: E402
from repro import ledger_mode, project_root  # noqa: E402

# The positive class is the failure we want to catch.
POSITIVE = "out-of-context"
NEGATIVE = "apt"

# Detectors phrase the verdict loosely; map the common synonyms onto the two labels.
_OOC_WORDS = {"out-of-context", "out of context", "ooc", "misuse", "misused",
              "unfaithful", "stretch", "overreach", "no", "fail"}
_APT_WORDS = {"apt", "faithful", "in-context", "in context", "ok", "fine",
              "warranted", "yes", "pass"}


def log_info(msg: str, to_stderr: bool = False) -> None:
    """An [INFO] line on stdout, or on stderr where stdout carries --json output."""
    print(f"[INFO] {msg}", file=sys.stderr if to_stderr else sys.stdout)


def log_error(msg: str) -> None:
    print(f"[ERROR] {msg}", file=sys.stderr)


def jsonl_lines(path: Path) -> list[str]:
    """The physical lines of a JSONL file. Only a line feed (CR and CRLF read as one)
    ends a record: U+2028, U+0085, a vertical tab and the like are text inside a JSON
    string, and between two objects they leave one malformed record."""
    return path.read_text(encoding="utf-8").split("\n")


def check_encodable(value: str, where: str) -> None:
    """Raise ValueError if value holds a lone surrogate, which no UTF-8 output can
    carry."""
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError(f"{where} holds text that is not valid Unicode") from exc


def load_bench(path: Path) -> list[dict]:
    """Parse the JSONL benchmark; raise on a malformed or incomplete line."""
    cases: list[dict] = []
    for i, line in enumerate(jsonl_lines(path), 1):
        line = line.strip()
        if not line:
            continue
        case = json.loads(line)
        if not isinstance(case, dict):
            raise ValueError(f"{path.name}:{i} is not a JSON object")
        missing = {"id", "quote", "inference", "gold"} - case.keys()
        if missing:
            raise ValueError(f"{path.name}:{i} missing fields {sorted(missing)}")
        not_text = sorted(f for f in ("id", "quote", "inference", "source_key", "slug")
                          if f in case and not isinstance(case[f], str))
        if not_text:
            raise ValueError(f"{path.name}:{i} fields {not_text} must be strings")
        for field in ("id", "quote", "inference", "source_key", "slug"):
            if field in case:
                check_encodable(case[field], f"{path.name}:{i} field {field!r}")
        if case["gold"] not in (POSITIVE, NEGATIVE):
            raise ValueError(f"{path.name}:{i} bad gold label {case['gold']!r}")
        cases.append(case)
    return cases


def class_balance(bench: list[dict]) -> dict[str, int]:
    """Count cases per gold class — a benchmark with an empty class is meaningless."""
    return {
        POSITIVE: sum(1 for c in bench if c["gold"] == POSITIVE),
        NEGATIVE: sum(1 for c in bench if c["gold"] == NEGATIVE),
    }


def blind_view(bench: list[dict]) -> list[dict]:
    """The detector's input: the quote and the inference, never the gold or rationale."""
    return [{"id": c["id"], "source": c.get("source_key", ""), "slug": c.get("slug", ""),
             "quote": c["quote"], "inference": c["inference"]} for c in bench]


def normalise_verdict(raw: str) -> str | None:
    """Map a free-text verdict onto out-of-context | apt, or None if unrecognised."""
    v = raw.strip().lower()
    if v in _OOC_WORDS:
        return POSITIVE
    if v in _APT_WORDS:
        return NEGATIVE
    return None


def load_verdicts(path: Path) -> dict[str, str]:
    """Parse a verdicts JSONL ({id, verdict}) into {id: normalised-verdict}."""
    out: dict[str, str] = {}
    for i, line in enumerate(jsonl_lines(path), 1):
        line = line.strip()
        if not line:
            continue
        rec = json.loads(line)
        if not isinstance(rec, dict):
            raise ValueError(f"{path.name}:{i} is not a JSON object")
        if "id" not in rec or "verdict" not in rec:
            raise ValueError(f"{path.name}:{i} needs both 'id' and 'verdict'")
        if not isinstance(rec["id"], str):
            raise ValueError(f"{path.name}:{i} 'id' must be a string")
        norm_v = normalise_verdict(str(rec["verdict"]))
        if norm_v is None:
            raise ValueError(f"{path.name}:{i} unrecognised verdict {rec['verdict']!r}")
        out[rec["id"]] = norm_v
    return out


def _rate(num: int, den: int) -> float | None:
    return round(num / den, 3) if den else None


def score(bench: list[dict], verdicts: dict[str, str]) -> dict:
    """Confusion matrix + rates, positive class = out-of-context. Cases with no
    verdict are reported as `unscored`, never silently counted as correct."""
    tp = fp = tn = fn = 0
    unscored: list[str] = []
    for c in bench:
        v = verdicts.get(c["id"])
        if v is None:
            unscored.append(c["id"])
            continue
        gold = c["gold"]
        if gold == POSITIVE and v == POSITIVE:
            tp += 1
        elif gold == POSITIVE and v == NEGATIVE:
            fn += 1
        elif gold == NEGATIVE and v == NEGATIVE:
            tn += 1
        else:  # gold apt, verdict out-of-context
            fp += 1
    scored = tp + fp + tn + fn
    return {
        "n_cases": len(bench),
        "n_scored": scored,
        "confusion": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
        "recall": _rate(tp, tp + fn),          # out-of-context caught / all out-of-context
        "specificity": _rate(tn, tn + fp),     # apt correctly passed / all apt
        "precision": _rate(tp, tp + fp),       # flagged that are truly out-of-context
        "accuracy": _rate(tp + tn, scored),
        "unscored": unscored,
    }


def reprove(bench: list[dict], claims_dir: Path, allow_missing: bool = False,
            repo_root: Path | None = None) -> tuple[list[str], list[str], list[str]]:
    """Find each embedded quote in ledger <claims-dir>/<key>.md: it is proved when
    verify_quotes.quote_in_text finds it, whole and contiguous, in at least one of the
    ledger's quotations, read in the mode of the ledger's source (repro.ledger_mode,
    with `repo_root` as the project root). Text outside the quotations proves nothing.
    Returns (proved-ids, problems, skipped-ids). A line with no source_key, or whose
    ledger is absent, is a problem: a re-proof that skipped it proved nothing about it.
    With `allow_missing` (a benchmark spanning several projects' ledgers) such a line is
    skipped instead, and named."""
    proved: list[str] = []
    problems: list[str] = []
    skipped: list[str] = []
    for c in bench:
        key = c.get("source_key")
        ledger = claims_dir / f"{key}.md" if key else None
        if ledger is None or ledger_path(claims_dir, key) is None:
            if allow_missing:
                skipped.append(c["id"])
            else:
                problems.append(f"{c['id']}: " + (f"no ledger {ledger.name} in {claims_dir}"
                                                  if ledger else "no source_key"))
            continue
        try:
            mode = ledger_mode(ledger, repo_root)
            quotations = extract_quotes(ledger)[0]
        except (OSError, UnicodeDecodeError) as exc:
            problems.append(f"{c['id']}: cannot read {ledger.name}: {exc}")
            continue
        if any(quote_in_text(c["quote"], quotation, split_accents=mode)
               for quotation in quotations):
            proved.append(c["id"])
        else:
            problems.append(f"{c['id']}: quote not found in {ledger.name}")
    return proved, problems, skipped


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Measure a detector's out-of-context detection rate on the benchmark.")
    ap.add_argument("--bench", required=True, help="labelled benchmark JSONL")
    ap.add_argument("--emit-blind", action="store_true",
                    help="print the detector's input (no gold labels)")
    ap.add_argument("--score", metavar="VERDICTS.jsonl",
                    help="score a verdicts JSONL ({id, verdict}) against gold")
    ap.add_argument("--claims-dir", help="re-prove embedded quotes against ledgers in DIR")
    ap.add_argument("--allow-missing", action="store_true",
                    help="with --claims-dir: skip (and name) lines whose ledger is not in DIR")
    ap.add_argument("--root", metavar="DIR",
                    help="with --claims-dir: the project root of the ledgers' sources "
                         "(default: inferred from --claims-dir, see repro.project_root)")
    ap.add_argument("--json", action="store_true",
                    help="machine-readable output: stdout carries only the JSON")
    args = ap.parse_args(argv)

    # An empty path (an unset shell variable) would otherwise drop the step it names.
    empty = [opt for opt, value in (("--bench", args.bench), ("--score", args.score),
                                    ("--claims-dir", args.claims_dir), ("--root", args.root))
             if value == ""]
    if empty:
        log_error(f"bad input: empty path given to {', '.join(empty)}")
        return 2
    # Below a path that is no directory no source is found, and every quotation would be
    # re-proved in the PDF default as if the project had none.
    if args.root is not None and not Path(args.root).is_dir():
        log_error(f"bad input: --root is not a directory: {args.root}")
        return 2
    # json.JSONDecodeError and UnicodeDecodeError are ValueErrors; an input file that
    # cannot be opened is bad input too, and so is nesting deeper than the decoder's
    # recursion limit.
    try:
        bench = load_bench(Path(args.bench))
        verdicts = load_verdicts(Path(args.score)) if args.score is not None else None
    except (ValueError, OSError, RecursionError) as exc:
        log_error(f"bad input: {exc}")
        return 2
    balance = class_balance(bench)
    if 0 in balance.values():
        log_error(f"benchmark is not class-balanced: {balance} — recall/specificity "
                  "are only meaningful with both classes present")
        return 2

    if args.emit_blind:
        for case in blind_view(bench):
            print(json.dumps(case, ensure_ascii=False))
        return 0

    reproof_failed = False
    if args.claims_dir:
        claims_dir = Path(args.claims_dir)
        root = Path(args.root) if args.root else project_root(claims_dir)
        proved, problems, skipped = reprove(bench, claims_dir, args.allow_missing, root)
        reproof_failed = bool(problems) or not proved
        for p in problems:
            log_error(p)
        log_info(f"found {len(proved)} of {len(bench)} embedded quote(s) in the ledgers in "
                 f"{args.claims_dir}; {len(problems)} problem(s)", args.json)
        if skipped:
            log_info(f"skipped (no ledger in {args.claims_dir}): {', '.join(skipped)}",
                     args.json)
        if not proved:
            log_error("no embedded quote was re-proved")
        if not args.score:
            return 1 if reproof_failed else 0

    if verdicts is not None:
        result = score(bench, verdicts)
        if args.json:
            print(json.dumps(result, indent=2))
            return 1 if reproof_failed else 0
        c = result["confusion"]
        log_info(f"benchmark {result['n_cases']} cases "
                 f"({balance[POSITIVE]} out-of-context, {balance[NEGATIVE]} apt); "
                 f"scored {result['n_scored']}")
        log_info(f"confusion: tp={c['tp']} fp={c['fp']} tn={c['tn']} fn={c['fn']} "
                 f"(positive class = out-of-context)")
        log_info(f"recall {result['recall']} · specificity {result['specificity']} · "
                 f"precision {result['precision']} · accuracy {result['accuracy']}")
        if result["unscored"]:
            log_info(f"unscored (no verdict): {', '.join(result['unscored'])}")
        return 1 if reproof_failed else 0

    # No action flag: report the benchmark's shape.
    log_info(f"benchmark: {len(bench)} cases — {balance[POSITIVE]} out-of-context, "
             f"{balance[NEGATIVE]} apt. Use --emit-blind, --score, or --claims-dir.",
             args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
