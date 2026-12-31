# === SCRIPT: ledger — one CLI namespace over the kit's gates + a read-only tour ===
# A THIN dispatcher: each subcommand shells to the existing tool in the CURRENT project,
# so every tool resolves its own REPO_ROOT and the kit's behaviour is unchanged. It adds
# no gate. Legacy verbs stay routable as silent aliases in DISPATCH.
# INPUTS : the project found by walking up from CWD to the nearest ledger.config.md.
# OUTPUTS: each tool's own output. `ledger --help` lists the commands.
from __future__ import annotations

import re
import subprocess
import sys
import textwrap
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path

# subcommand -> the tool file (relative to the project root) it dispatches to.
DISPATCH = {
    "status": "tools/ledger_status.py",
    "dashboard": "tools/dashboard.py",
    "pack": "tools/build_audit_pack.py",
    "audit-pack": "tools/build_audit_pack.py",
    "doctor": "tools/ledger_doctor.py",
    "verify": "literature/verify_quotes.py",
    "citations": "tools/check_citations.py",
    "manifest": "tools/check_manifest.py",
    "structure": "tools/check_structure.py",
    "assessment": "tools/check_assessment.py",
    "selection": "tools/check_selection.py",
    "source-flow": "tools/check_source_flow.py",
    "synthesis": "tools/check_synthesis.py",
    "graph": "tools/build_graph.py",
    "analyze": "tools/analyze_graph.py",
    "faithfulness": "tools/faithfulness_probe.py",
    "faithfulness-eval": "tools/faithfulness_eval.py",
    "faithfulness-baseline": "tools/faithfulness_baseline.py",
    "repro": "tools/repro.py",
    "assess": "tools/assess_record.py",
    "lint": "tools/lint_wiki.py",
}

# The researcher-facing name for each inspectable gate or view -> the command it runs.
# A naming layer over the same tools ('quotes', not 'verify'); the legacy verbs stay in
# DISPATCH as silent aliases.
INSPECT = {
    "analysis": "analyze",
    "assessments": "assessment",
    "citations": "citations",
    "faithfulness": "faithfulness",
    "graph": "graph",
    "provenance": "manifest",
    "quotes": "verify",
    "selection": "selection",
    "source-flow": "source-flow",
    "structure": "structure",
    "synthesis": "synthesis",
    "wiki": "lint",
}

# One line per area, so `ledger inspect` with no area is a usable menu rather than a
# list of names you have to already understand.
INSPECT_BLURB = {
    "analysis": "load-bearing claims, dependency closure, double-counts (no verdict)",
    "assessments": "judgement records sealed + grounded + fresh",
    "citations": "every prose cite has a committed ledger",
    "faithfulness": "does each quote warrant the edge it grounds? (worklist)",
    "graph": "the derived argument graph",
    "provenance": "ledgers carry their source identity + stamp",
    "quotes": "re-check every quote against its source (normalised; numbers exact)",
    "selection": "why each source is in the corpus; declared gaps",
    "source-flow": "each ledger's discovery/screening route in",
    "structure": "claim-graph edges resolve + are grounded",
    "synthesis": "significance claims are anchored or hedged",
    "wiki": "dead wikilinks, orphans, uncatalogued notes",
}

# Served from the kit's own copy against any target; every other command runs the
# target's copy and is skipped if its (older) kernel lacks it. lint is here so the tour
# reflects CURRENT wiki-health policy — a project's older, stricter copy would fail a
# healthy project over an orphan note.
_DEMO_KIT_SERVED = {"status", "dashboard", "analyze", "faithfulness", "assessment",
                    "source-flow", "lint"}

class CorpusPolicy(Enum):
    """How a step depends on the git-ignored raw corpus (literature/extracted/)."""
    NONE = "none"                                          # corpus-free; invoke normally
    REQUIRED_FOR_EXISTING_LEDGERS = "required-for-existing-ledgers"   # re-proves bytes
    DEGRADES_WITHOUT_CORPUS = "degrades-without-corpus"    # narrows via --no-corpus


@dataclass(frozen=True)
class Step:
    """One tool invocation, described once. `gate` marks the commit-time enforcement
    set; `demo` marks the read-only tour; the two overlap but differ (the
    tour also shows non-gate views, e.g. the graph). `posture` is the ledger.config.md
    key that can switch this gate off (None = always active). Parallel command lists
    drifted historically — this registry is the one source both views derive from."""
    label: str
    command: str
    gate: bool
    demo: bool
    posture: str | None
    corpus_policy: CorpusPolicy
    extra_args: tuple = ()


# The canonical step registry, in dependency order. `__content__` is replaced with the
# project's absolute content/ path at run time (check_citations / lint take a positional
# path). All steps are read-only and never mutate the project.
STEPS = (
    Step("project health", "doctor", True, True, None, CorpusPolicy.NONE),
    Step("operator dashboard", "status", False, True, None, CorpusPolicy.NONE),
    Step("quote check", "verify", True, True, None,
         CorpusPolicy.REQUIRED_FOR_EXISTING_LEDGERS),
    Step("provenance stamps", "manifest", True, True, "provenance", CorpusPolicy.NONE),
    Step("citation coverage", "citations", True, True, None,
         CorpusPolicy.DEGRADES_WITHOUT_CORPUS, ("__content__",)),
    Step("claim-graph structure", "structure", True, True, "structure_layer",
         CorpusPolicy.NONE),
    Step("assessment records", "assessment", True, True, "assessment_layer",
         CorpusPolicy.NONE),
    Step("selection audit (Layer 2)", "selection", True, True, "selection_audit",
         CorpusPolicy.NONE),
    Step("source flow (Layer 2)", "source-flow", True, True, "source_flow",
         CorpusPolicy.NONE),
    Step("synthesis claims (opt-in)", "synthesis", True, True, "synthesis_claims",
         CorpusPolicy.NONE),
    Step("wiki health", "lint", True, True, None, CorpusPolicy.NONE,
         ("__content__", "--strict")),
    Step("argument graph (Mermaid)", "graph", False, True, None, CorpusPolicy.NONE,
         ("--mermaid",)),
    Step("validity assistance", "analyze", False, True, None, CorpusPolicy.NONE),
    Step("faithfulness worklist", "faithfulness", False, True, None, CorpusPolicy.NONE),
)

# The commit-time enforcement set (pinned to .githooks/pre-commit by test_ledger_cli).
GATE_STEPS = tuple(step for step in STEPS if step.gate)

# Command -> its registry entry, so `inspect` can ask how a tool is really invoked
# rather than keeping a second table of that.
STEP_BY_COMMAND = {step.command: step for step in STEPS}

# The read-only tour, in the legacy (label, cmd, extra-args) shape its callers consume.
# Derived from STEPS, so a step cannot appear in one view and vanish from the other.
DEMO_STEPS = [
    (step.label, step.command, list(step.extra_args))
    for step in STEPS
    if step.demo
]

# What each gate assumes when ledger.config.md omits the key. NOT uniformly off: five
# default to optional/warn, so treating an absent posture as off under-reports. Pinned to
# the real gate readers by a drift test.
POSTURE_DEFAULTS = {
    "numeric_citations": "warn",
    "provenance": "warn",
    "structure_layer": "optional",
    "assessment_layer": "optional",
    "edge_assessments": "off",
    "selection_audit": "off",
    "source_flow": "off",
    "synthesis_claims": "off",
    "semantic_health": "warn",
}

# The values each reader accepts; anything else (an unfilled <placeholder> included)
# falls back to the default above. numeric_citations' off-equivalent is `ignore`.
POSTURE_CHOICES = {
    "numeric_citations": ("ignore", "warn", "block"),
    "provenance": ("off", "warn", "required"),
    "structure_layer": ("off", "optional", "required"),
    "assessment_layer": ("off", "optional", "required"),
    "edge_assessments": ("off", "warn", "required"),
    "selection_audit": ("off", "warn", "required"),
    "source_flow": ("off", "warn", "required"),
    "synthesis_claims": ("off", "warn", "required"),
    "semantic_health": ("off", "warn", "required"),
}

# One concrete next action per gate, phrased as something the researcher can run or edit
# now. Mirrors the remediation the pre-commit hook prints, so the two cannot diverge.
REMEDIATION = {
    "doctor": "finish or clear ledger.config.md + content/_ledger/skin_rules.md "
              "so the declared state and the derivation agree.",
    "verify": "fix the ledger quote (do not reword it to dodge the check), or rebuild "
              "the corpus: literature/fetch_paper.sh then literature/extract_text.py.",
    "manifest": "re-stamp the ledger: python3 literature/verify_quotes.py --stamp",
    "citations": "quote-first: fetch the paper, write its verified_claims ledger, then cite.",
    "structure": "fix the edge or its (grounded by #slug) clause — run "
                 "`ledger inspect structure` for the failing edge.",
    "assessment": "reseal or fix the record: python3 tools/assess_record.py (see "
                  "`ledger inspect assessments` for the failing id).",
    "selection": "register the source (or name the gap) in content/source_register.md.",
    "source-flow": "add the ledger's discovery/screening route to content/source_flow.md.",
    "synthesis": "anchor the claim to a key:slug / [[link]] / `tool` ref, or hedge it.",
    "lint": "fix the dead wikilink / orphan / uncatalogued note (see `ledger inspect wiki`).",
}

# The ledger.config.md lines that declare a project strict.
STRICT_LINES = (
    "numeric_citations: block", "provenance: required", "structure_layer: required",
    "assessment_layer: required", "skin_state: confirmed", "project_state: configured",
)

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
WARNING_LINE = re.compile(r"^\s*\[WARNING\](?:\s|$)")

# `ledger check` takes one optional project directory; these are its only flags.
CHECK_FLAGS = ("--verbose", "-v")
HELP_FLAGS = ("-h", "--help")

CHECK_USAGE = """ledger check [DIR] [--verbose]

Run every applicable enforcement gate against a Ledger project and report what holds,
what blocks, and the one thing to do next. Read-only — it changes nothing.

  DIR              the project to check (default: the one containing the current
                   directory)
  -v, --verbose    also show the gates hidden as inactive or not applicable, each
                   gate's raw exit code, and the output of gates that passed

Exit codes:
  0  nothing blocking
  1  a blocking finding (a gate failed, or a strict project's proof is unavailable)
  2  the verdict could not be established (a gate could not run, or bad arguments)

Gates switched off by a posture in ledger.config.md are still run, but are hidden
unless they fail. A gate that fails is always shown."""


def _is_project(root: Path) -> bool:
    """A directory is a Ledger project iff it carries a ledger.config.md."""
    return (root / "ledger.config.md").is_file()


def _not_a_project(root: Path) -> int:
    print(f"[ledger] {root} is not a Ledger project (no ledger.config.md).",
          file=sys.stderr)
    return 2


def _project_root() -> Path:
    """Nearest ancestor of CWD holding a ledger.config.md; else this file's dir."""
    here = Path.cwd()
    for d in (here, *here.parents):
        if (d / "ledger.config.md").is_file():
            return d
        if (d / ".git").exists() and (d / "tools").is_dir():
            return d
    return Path(__file__).resolve().parent


def _command(root: Path, rel: str, args: list[str]) -> list[str] | None:
    """The argv for one tool invocation against `root`, or None if this project's kernel
    has no such tool (and the kit cannot serve it). Kit-served tools run the LOCAL copy
    pointed at the target via explicit path flags, so a project with an older kernel
    still gets the current policy. Split out of _run so `ledger check` can capture
    the same invocation _run streams — one definition, two presentations."""
    target = root / rel
    local_root = Path(__file__).resolve().parent
    local_tool = local_root / rel
    foreign = root != local_root

    if foreign and local_tool.is_file():
        if rel in ("tools/ledger_status.py", "tools/dashboard.py"):
            return [sys.executable, str(local_tool), "--repo-root", str(root), *args]
        if rel == "tools/analyze_graph.py":
            return [
                sys.executable, str(local_tool),
                "--claims-dir", str(root / "literature" / "verified_claims"),
                "--content-dir", str(root / "content"),
                *args,
            ]
        if rel == "tools/faithfulness_probe.py":
            return [
                sys.executable, str(local_tool),
                "--claims-dir", str(root / "literature" / "verified_claims"),
                "--assess-dir", str(root / "content" / "assessments"),
                *args,
            ]
        if rel == "tools/check_assessment.py":
            return [
                sys.executable, str(local_tool),
                "--claims-dir", str(root / "literature" / "verified_claims"),
                "--assess-dir", str(root / "content" / "assessments"),
                "--config", str(root / "ledger.config.md"),
                *args,
            ]
        if rel == "tools/lint_wiki.py":
            # args already carry the target content path + --strict (kit lint, current policy).
            return [sys.executable, str(local_tool), *args]
    if not target.is_file():
        if rel == "tools/check_source_flow.py" and local_tool.is_file():
            return [
                sys.executable, str(local_tool),
                "--claims-dir", str(root / "literature" / "verified_claims"),
                "--flow", str(root / "content" / "source_flow.md"),
                "--config", str(root / "ledger.config.md"),
                *args,
            ]
        return None
    return [sys.executable, str(target), *args]


def _run(root: Path, rel: str, args: list[str]) -> int:
    """Stream one tool's output to the terminal; return its raw exit code."""
    cmd = _command(root, rel, args)
    if cmd is None:
        print(f"[ledger] no {rel} in {root} — is this a Ledger project?", file=sys.stderr)
        return 2
    return subprocess.run(cmd).returncode


# The read-only renderers are always the invoking kit's copy: a project on an older
# kernel may carry them under other names, or not at all, and must still render with the
# current builder. Each maps to how its tool takes the project.
_BUILDERS = {"dashboard": "--repo-root", "pack": None, "audit-pack": None}
_BUILDER_VALUE_FLAGS = {"--out", "--repo-root"}


def _split_project(rest: list[str]) -> tuple[str | None, list[str]]:
    """The one positional project DIR in `rest`, and the arguments without it. A token
    following a value-taking flag is that flag's value, never the project."""
    project, kept, skip = None, [], False
    for token in rest:
        if skip:
            kept.append(token)
            skip = False
        elif token in _BUILDER_VALUE_FLAGS:
            kept.append(token)
            skip = True
        elif token.startswith("-") or project is not None:
            kept.append(token)
        else:
            project = token
    return project, kept


def _take_flag_value(args: list[str], flag: str) -> str | None:
    """Remove `flag VALUE` / `flag=VALUE` from `args` and return VALUE (the last one, as
    argparse would), or None."""
    value = None
    i = 0
    while i < len(args):
        if args[i] == flag and i + 1 < len(args):
            value = args[i + 1]
            del args[i:i + 2]
        elif args[i].startswith(flag + "="):
            value = args.pop(i).split("=", 1)[1]
        else:
            i += 1
    return value


def _build(cmd: str, root: Path, rest: list[str]) -> int:
    """Run the kit's builder for `cmd` against one explicitly resolved project: the DIR
    given, else the project found from the CWD."""
    project, args = _split_project(rest)
    flag = _BUILDERS[cmd]
    named = _take_flag_value(args, flag) if flag else None
    if named and project and Path(named).resolve() != Path(project).resolve():
        print(f"[ledger] `ledger {cmd}` was given two projects: {project} and {flag} "
              f"{named}; name one.", file=sys.stderr)
        return 2
    project = project or named
    target = Path(project).resolve() if project else root
    if not _is_project(target):
        return _not_a_project(target)
    tool = Path(__file__).resolve().parent / DISPATCH[cmd]
    where = [flag, str(target)] if flag else [str(target)]
    return subprocess.run([sys.executable, str(tool), *where, *args]).returncode


@dataclass(frozen=True)
class Captured:
    """One tool run with its output held back rather than streamed. `stream` is the
    presentation view: stdout then stderr. The two are captured separately, so their
    true interleaving is lost — each gate labels its own lines ([INFO]/[WARNING]/
    [ERROR]), so order across the streams carries no meaning."""
    rc: int
    stdout: str
    stderr: str

    @property
    def stream(self) -> str:
        return "".join(part for part in (self.stdout, self.stderr) if part)


def _capture(root: Path, rel: str, args: list[str]) -> Captured:
    """Run one tool, capturing its output. `ledger check` shows a gate's output only
    when it fails (or under --verbose), so a green run stays quiet."""
    cmd = _command(root, rel, args)
    if cmd is None:
        return Captured(2, "", f"[ledger] no {rel} in {root} — is this a Ledger project?\n")
    proc = subprocess.run(cmd, capture_output=True, text=True)
    return Captured(proc.returncode, proc.stdout or "", proc.stderr or "")


def normalise_exit(rc: int) -> int:
    """Raw tool exit -> the CLI's three-value contract. Anything that is neither a clean
    pass nor a clean finding (a usage error, a missing tool, a negative signal death)
    is 'could not execute', never silent success."""
    if rc == 0:
        return 0
    if rc == 1:
        return 1
    return 2


def _count_warnings(stream: str) -> int:
    """[WARNING] lines in a captured stream — display metadata only, never a blocking
    input (the tool's exit code decides that). ANSI colour is stripped first; a warning
    quoted inside a gate's evidence block ('> [WARNING] ...') is not a warning OF this
    run and does not match."""
    plain = ANSI_RE.sub("", stream)
    return sum(1 for line in plain.splitlines() if WARNING_LINE.match(line))


def _corpus_present(root: Path) -> bool:
    """True if extracted source text is on disk, so the quotes can be re-checked against it.
    A fresh clone of a project ships the ledgers but not the git-ignored
    corpus, so the bytes cannot be re-hashed here — only the committed stamp can."""
    extracted = root / "literature" / "extracted"
    return extracted.is_dir() and any(extracted.glob("*.txt"))


def _ledgers(root: Path) -> list[Path]:
    """The project's real verified-claims ledgers (the shipped TEMPLATE is not one)."""
    claims = root / "literature" / "verified_claims"
    return _kit_import("verify_quotes", "literature").ledger_paths(claims)


def _kit_import(module: str, folder: str = "tools"):
    """Import a module from the KIT's tools/ (or literature/), whatever project we are
    pointed at. The config and ledger files are plain-file protocol, so the kit's own
    reader parses a foreign project's correctly; this keeps one parser rather than a
    second copy here that could drift."""
    kit_dir = str(Path(__file__).resolve().parent / folder)
    if kit_dir not in sys.path:
        sys.path.insert(0, kit_dir)
    return __import__(module)


def _parse_config(root: Path) -> dict:
    return _kit_import("check_citations").parse_config(root / "ledger.config.md")


def _is_strict(config: dict, root: Path) -> bool:
    """ledger_doctor.strict_mode is the single strictness predicate every gate reads;
    ask it rather than re-deriving 'configured' here."""
    return _kit_import("ledger_doctor").strict_mode(config, root)


def _diagnose(config: dict, root: Path) -> tuple[str, list[str]]:
    """(state, problems) from ledger_doctor: pristine | configured | broken. strict_mode
    alone cannot tell a pristine kit from a broken one — both are lenient."""
    return _kit_import("ledger_doctor").diagnose(config, root)


def _declared_state(config: dict) -> str | None:
    """The declared project_state, or None if absent/placeholder."""
    return _kit_import("ledger_doctor").declared_state(config)


def _wrap(text: str, indent: str) -> str:
    """One diagnostic, wrapped and hanging-indented."""
    return textwrap.fill(text, width=88, initial_indent=indent,
                         subsequent_indent=indent)


@dataclass(frozen=True)
class Posture:
    """One resolved posture. `explicit` False = the config said nothing usable, so the
    kernel default applies."""
    key: str
    value: str
    explicit: bool


def resolve_posture(config: dict, key: str) -> Posture:
    """The value a gate will act on, plus its origin: the config's value, or the kernel
    default when the key is absent, a placeholder, or not an accepted value.

    Resolution is `explicit -> kernel default`."""
    raw = config.get(key, "").split("#", 1)[0].strip().lower()
    if raw in POSTURE_CHOICES[key]:
        return Posture(key, raw, True)
    return Posture(key, POSTURE_DEFAULTS[key], False)


def effective_posture(config: dict, key: str) -> str:
    """The resolved value alone — what every gate-facing caller wants."""
    return resolve_posture(config, key).value


# Mirrors tools/postures.py rather than importing it: the CLI must not depend on the
# TARGET project's kernel, which may be an older vendored copy. Drift-tested on keys and
# order. project_state is excluded — it declares strictness, it is not a gate posture.
POSTURE_KEYS = tuple(POSTURE_DEFAULTS)


DEMO_USAGE = """ledger demo [DIR]

Read-only walkthrough of a Ledger project for anyone auditing it: every commit-time gate in
turn, then the graph views (argument graph, validity assistance, faithfulness worklist).

  DIR    the project to tour (default: the one containing the current directory)

Exit code: the worst of every applicable gate, so no failing gate hides behind a green
tour.

Where a project ships its ledgers but not the git-ignored raw corpus, the tour attests
each committed stamp (CI's check) rather than re-proving the source bytes, and says so.
`ledger check` is the local counterpart: it refuses to call those quotes proved."""


def _retired_check_problems(config: dict) -> list[str]:
    """Settings in the target's config that ask for a check this kit does not run. Read
    by the kit: a target on an older kernel has a doctor that accepts them."""
    return _kit_import("ledger_doctor").retired_check_problems(config)


def _demo(root: Path, args: list[str]) -> int:
    """A read-only walkthrough that mirrors the full commit-time gate set (so its exit
    code is the worst of every applicable gate — no gate can hide behind a green tour),
    then the read-only graph views. Point it at any configured project (default: the
    current one)."""
    if any(arg in HELP_FLAGS for arg in args):
        print(DEMO_USAGE)
        return 0
    if args and not args[0].startswith("-"):
        root = Path(args[0]).resolve()
    # Fail fast on a non-project so the tour never prints a hybrid report and then
    # exits 0 (a wrapper would read that as success).
    if not _is_project(root):
        return _not_a_project(root)
    ledgers = _ledgers(root)
    have_corpus = _corpus_present(root)
    content_dir = str(root / "content")
    print(f"=== ledger demo — {root} ===", flush=True)
    print("(read-only: the full commit-time gate set, then what the graph says)\n", flush=True)
    worst = 0
    for label, cmd, extra in DEMO_STEPS:
        # Re-checking quotes needs the git-ignored corpus. When ledgers exist but the
        # corpus does not (a fresh clone of a project), skip the byte re-proof and
        # note the honest local-vs-CI boundary — the stamp is attested by the dedicated
        # `provenance stamps` (manifest) step below, not shown here as a red FAIL.
        if cmd == "verify" and ledgers and not have_corpus:
            print(f"\n----- {label}  (corpus absent → attested by provenance stamps) -----",
                  flush=True)
            print("  [note] raw corpus is git-ignored and not shipped; the committed stamp +",
                  flush=True)
            print("         body-hash are attested by the manifest step (CI's check). Rebuild",
                  flush=True)
            print("         the corpus via literature/fetch_paper.sh to re-prove the bytes.",
                  flush=True)
            continue
        rel = DISPATCH[cmd]
        # Skip a gate the target's kernel lacks rather than hard-failing at exit 2.
        if cmd not in _DEMO_KIT_SERVED and not (root / rel).is_file():
            print(f"\n----- {label}  (skipped — this project's kernel has no {rel}) -----",
                  flush=True)
            continue
        step_args = [content_dir if a == "__content__" else a for a in extra]
        print(f"\n----- {label}  (ledger {cmd}) -----", flush=True)
        rc = _run(root, DISPATCH[cmd], step_args)
        if rc != 0:                      # nonzero incl. negative signal death → failure
            worst = max(worst, rc, 1)
    if unrun := _retired_check_problems(_parse_config(root)):
        print("\n----- settings asking for a check this kit does not run -----")
        for problem in unrun:
            print(f"  [ERROR] {problem}")
        worst = max(worst, 1)
    print("\n=== end of tour ===", flush=True)
    return worst


# Why a proof could not be established. An unavailable gate needs its cause to pick a
# remediation — "rebuild the corpus" is the wrong advice for a kernel that never shipped
# the tool.
CAUSE_NO_CORPUS = "no-corpus"
CAUSE_KERNEL_MISSING_TOOL = "kernel-missing-tool"
CAUSE_RETIRED_CHECK = "retired-check"


@dataclass(frozen=True)
class GateReport:
    """One gate's outcome. `blocking` is this gate's contribution to the exit code —
    kept separate from `status` because an unavailable proof blocks a strict project
    but is merely advisory in a pristine one."""
    step: Step
    status: str       # pass | fail | error | unavailable | not-applicable
    rc: int           # the tool's raw exit code (shown under --verbose)
    stream: str       # captured output (shown on failure/error, or --verbose)
    warnings: int     # display metadata only — never an input to `blocking`
    blocking: bool
    note: str = ""
    cause: str = ""   # unavailable only: CAUSE_*

    @property
    def hidden(self) -> bool:
        """Inactive machinery is noise: a gate switched off by its posture, or one with
        nothing to act on, is hidden while it passes. A gate that FAILS is always shown,
        whatever its posture — an 'off' gate that fires is a contradiction worth seeing,
        and it means the posture read here disagreed with the gate's own."""
        return self.status in ("not-applicable", "inactive")


def _gate_report(root: Path, step: Step, config: dict, ledgers: list,
                 have_corpus: bool, strict: bool, content_dir: str) -> GateReport:
    """Run one gate against `root` and classify the result.

    Every applicable gate is really executed — the posture is read only to decide what
    to SHOW. Skipping a gate on the strength of this file's own posture reading would
    make the verdict depend on that reading; running it means a drifted default can
    only cost a hidden line, never a missed failure."""
    if step.corpus_policy is CorpusPolicy.REQUIRED_FOR_EXISTING_LEDGERS:
        if not ledgers:
            return GateReport(step, "not-applicable", 0, "", 0, False,
                              "no ledgers yet — nothing to re-prove")
        if not have_corpus:
            # Without the git-ignored corpus the bytes cannot be re-hashed. Advisory for
            # a pristine kit; blocking for a configured project, whose committed quotes
            # would otherwise go unverified behind a green tick.
            return GateReport(step, "unavailable", 0, "", 0, strict,
                              "raw corpus absent — committed stamps are attested by "
                              "`provenance stamps`, source bytes not re-proved",
                              CAUSE_NO_CORPUS)

    rel = DISPATCH[step.command]
    if _command(root, rel, []) is None:
        if step.command == "doctor":
            # A broken project is lenient by definition, so the strict rule below cannot
            # catch it; with the project's own doctor absent, the kit's doctor gives the
            # verdict, or nothing would ever report the project broken.
            state, problems = _diagnose(config, root)
            if state == "broken":
                return GateReport(step, "fail", 1, "".join(f"{p}\n" for p in problems), 0,
                                  True, f"this project's kernel has no {rel}; the kit's "
                                  "doctor diagnoses the project broken",
                                  CAUSE_KERNEL_MISSING_TOOL)
        # A gate this project's kernel never shipped. Advisory where it would not have
        # bitten anyway; blocking for a strict project where it applies — an absent tool
        # must not read as a satisfied one.
        applies = not (step.posture and effective_posture(config, step.posture) == "off")
        return GateReport(step, "unavailable", 0, "", 0, strict and applies,
                          f"this project's kernel has no {rel}",
                          CAUSE_KERNEL_MISSING_TOOL)

    extra = list(step.extra_args)
    if step.corpus_policy is CorpusPolicy.DEGRADES_WITHOUT_CORPUS and not have_corpus:
        # Narrow the gate rather than drop it: without source bytes it still enforces
        # that every prose cite has a committed ledger (CI's half of the guarantee).
        extra.append("--no-corpus")
    step_args = [content_dir if a == "__content__" else a for a in extra]

    cap = _capture(root, rel, step_args)
    exit_code = normalise_exit(cap.rc)
    status = {0: "pass", 1: "fail"}.get(exit_code, "error")
    if status == "pass" and step.posture and effective_posture(config, step.posture) == "off":
        status = "inactive"
    return GateReport(step, status, cap.rc, cap.stream, _count_warnings(cap.stream),
                      blocking=exit_code != 0)


_MARK = {"pass": "ok", "inactive": "off", "fail": "FAIL", "error": "ERROR",
         "unavailable": "unavail", "not-applicable": "n/a"}


def _with_retired_checks(report: GateReport, config: dict) -> GateReport:
    """The project-health report, failed when the config switches on a check this kit
    does not run."""
    problems = _retired_check_problems(config)
    if not problems:
        return report
    # The target's doctor may be this kit's, and then has already said it.
    added = "".join(f"[ERROR] {p}\n" for p in problems if p not in report.stream)
    return replace(report, status="fail", blocking=True, stream=report.stream + added,
                   cause=CAUSE_RETIRED_CHECK)


def _check(root: Path, args: list[str]) -> int:
    """The researcher's one command: run every applicable gate, say what holds, and give
    exactly one next action. Read-only. Exit 0 = nothing blocking, 1 = a blocking
    finding, 2 = could not establish the verdict."""
    # Reject what we cannot honour rather than silently ignoring it: a mistyped flag or a
    # second directory means the caller expected something this command did not do.
    verbose = False
    positional = []
    for arg in args:
        if arg in HELP_FLAGS:
            print(CHECK_USAGE)
            return 0
        if arg in CHECK_FLAGS:
            verbose = True
        elif arg.startswith("-"):
            print(f"[ledger] unknown option '{arg}' for `ledger check` "
                  f"(known: {', '.join(sorted(CHECK_FLAGS))}).", file=sys.stderr)
            return 2
        else:
            positional.append(arg)
    if len(positional) > 1:
        print(f"[ledger] `ledger check` takes at most one project directory, got "
              f"{len(positional)}: {' '.join(positional)}", file=sys.stderr)
        return 2
    if positional:
        root = Path(positional[0]).resolve()
    if not _is_project(root):
        return _not_a_project(root)

    config = _parse_config(root)
    strict = _is_strict(config, root)
    ledgers = _ledgers(root)
    have_corpus = _corpus_present(root)
    content_dir = str(root / "content")

    print(f"=== ledger check — {root} ===")
    # With nothing committed, corpus readiness answers a question nobody asked — the kit
    # ships a smoke-test extract, so a bare "corpus present" here means nothing.
    if ledgers:
        print(f"{'strict' if strict else 'lenient'} · {len(ledgers)} ledger(s) · "
              f"corpus {'present' if have_corpus else 'absent'}\n")
    else:
        print(f"{'strict' if strict else 'lenient'} · no verified sources yet\n")

    reports = [_gate_report(root, step, config, ledgers, have_corpus, strict, content_dir)
               for step in GATE_STEPS]
    reports = [_with_retired_checks(r, config) if r.step.command == "doctor" else r
               for r in reports]

    width = max(len(r.step.label) for r in reports)
    for report in reports:
        if report.hidden and not verbose:
            continue
        line = f"  {_MARK[report.status]:<7} {report.step.label.ljust(width)}"
        if verbose:
            # No rc for a gate that never ran — printing rc=0 there would read as a pass.
            ran = report.status not in ("unavailable", "not-applicable")
            line += (f"  (ledger {report.step.command}, rc={report.rc})" if ran
                     else f"  (ledger {report.step.command}, not run)")
        if report.warnings:
            line += f"  [{report.warnings} warning(s)]"
        print(line.rstrip())
        if report.note:
            print(f"          {report.note}")
        if report.stream and (verbose or report.status in ("fail", "error")):
            for out_line in report.stream.rstrip("\n").splitlines():
                print(f"          | {out_line}")

    hidden = [r for r in reports if r.hidden]
    if hidden and not verbose:
        print(f"\n{len(hidden)} of {len(reports)} gates inactive or not applicable "
              f"(--verbose to show).")

    # The corpus ceiling, stated once for the whole run rather than per gate.
    if ledgers and not have_corpus:
        print("\nCeiling: the raw corpus is git-ignored and absent here, so committed "
              "stamps are\n         attested, not re-proved from source bytes. Rebuild it "
              "with literature/fetch_paper.sh\n         to verify the bytes locally.")
    elif any(r.step.command == "verify" and r.status in ("pass", "fail") for r in reports):
        # Only a quote check that ran can be said to have checked anything.
        extract_only = _kit_import("verify_quotes", "literature").extract_only_keys(
            ledgers, root / "literature" / "extracted", root)
        if extract_only:
            print(f"\nCeiling: {len(extract_only)} ledger(s) have an extract but no raw source "
                  "here, so their quotes\n         were checked against the extract only and "
                  f"the source bytes were not re-hashed:\n         {', '.join(extract_only)}")

    failed = [r for r in reports if r.status == "fail"]
    errored = [r for r in reports if r.status == "error"]
    blocked = [r for r in reports if r.blocking and r.status == "unavailable"]
    print()
    if failed:
        print(f"failed: {', '.join(r.step.label for r in failed)}")
    if errored:
        print(f"could not run: {', '.join(r.step.label for r in errored)}")
    if blocked:
        print(f"unproved: {', '.join(r.step.label for r in blocked)}")
    if not (failed or errored or blocked):
        print(f"{sum(1 for r in reports if r.status == 'pass')} gate(s) pass, "
              "nothing blocking.")

    print(f"\nNext: {_next_action(reports, strict)}")
    if errored:
        return 2
    return 1 if any(r.blocking for r in reports) else 0


def _next_action(reports: list, strict: bool) -> str:
    """Exactly one next action, naming a command that exists at this commit. Reports are
    in dependency order, so the first blocking gate is the one to fix first — a list of
    five things to do is a list of none."""
    for report in reports:
        if not report.blocking:
            continue
        if report.cause == CAUSE_NO_CORPUS:
            return ("rebuild the corpus so the committed quotes can be re-proved: "
                    "literature/fetch_paper.sh then literature/extract_text.py")
        if report.cause == CAUSE_KERNEL_MISSING_TOOL:
            return (f"this project's kernel has no {DISPATCH[report.step.command]}, so "
                    f"'{report.step.label}' cannot be established — re-bootstrap the "
                    "project onto the current kit (its own pre-commit cannot run this "
                    "gate either).")
        if report.cause == CAUSE_RETIRED_CHECK:
            return ("set each setting named above to off in ledger.config.md, or stay on "
                    "the kit at tag v0.3.0.")
        return REMEDIATION[report.step.command]
    if not strict:
        return ("nothing blocking. This project is lenient; to make the strict postures "
                f"bite, set these in ledger.config.md: {', '.join(STRICT_LINES)}.")
    return "nothing blocking. Where the argument is load-bearing: `ledger inspect analysis`."


def _takes_content_path(command: str) -> bool:
    """True if this tool takes the content directory as a positional. The registry
    already records that (`__content__`), so `inspect` reads it rather than repeating it."""
    step = STEP_BY_COMMAND.get(command)
    return bool(step and "__content__" in step.extra_args)


# Flags that swallow the NEXT token as their value, for the tools that take a positional
# content path. Needed to tell `--numeric block` (an option and its value) from a real
# positional path: without this, 'block' would read as a path and suppress the injection.
# `--flag=value` needs no entry — it is a single token starting with '-'.
# Pinned to each tool's own parser by test_value_flags_match_the_real_parsers; if a new
# value-taking flag is ever added and missed here, `inspect` stops injecting for
# invocations using it — a visible exit 2 from a subdirectory, never a silent pass.
VALUE_FLAGS = {
    "citations": {"--path", "--numeric", "--literature-dir", "--config"},
    "lint": set(),
}


def _has_positional(command: str, args: list[str]) -> bool:
    """Did the caller name a path themselves? Options and their values do not count."""
    value_flags = VALUE_FLAGS.get(command, set())
    expect_value = False
    for arg in args:
        if expect_value:
            expect_value = False
            continue
        if arg.startswith("-"):
            expect_value = arg in value_flags
            continue
        return True
    return False


def _inspect_args(command: str, root: Path, args: list[str]) -> list[str]:
    """The arguments to hand the tool. These tools default their content path to a
    CWD-relative "content", so a bare run from a subdirectory exits 2 ("path not found")
    instead of inspecting the project — `inspect` names the project's content itself so
    it works from anywhere in the tree. Run from the root the result is the identical
    invocation, which keeps every area an exact alias of its legacy verb. A path the
    caller supplied always wins, and the positional leads so flag order is preserved."""
    if _takes_content_path(command) and not _has_positional(command, args):
        return [str(root / "content"), *args]
    return list(args)


def _inspect_target(root: Path, rest: list[str]) -> tuple[Path, list[str]]:
    """Split a leading project directory off the tool's arguments.

    `check`/`demo`/`pack`/`dashboard` all read a DIR as the project to work on, and an area
    must mean the same thing there — reaching the tool instead, the path is either an
    argument it has no parameter for (exit 2) or, for the one area whose tool does take a
    positional, a content path: `wiki` then lints the project ROOT and calls its AGENTS.md
    an orphan note, passing while inspecting the wrong tree.

    Only a directory carrying a ledger.config.md is taken. A path that is not a project is
    still the tool's own argument, so `inspect wiki some/content` keeps working.
    """
    if rest and not rest[0].startswith("-") and _is_project(Path(rest[0]).resolve()):
        return Path(rest[0]).resolve(), rest[1:]
    return root, rest


def _print_areas(stream) -> None:
    width = max(len(area) for area in INSPECT)
    print("Inspection areas:", file=stream)
    for area in sorted(INSPECT):
        print(f"  {area.ljust(width)}  — {INSPECT_BLURB[area]}", file=stream)


def _inspect(root: Path, args: list[str]) -> int:
    """Run one gate or view on its own, under the name a researcher would use for it.
    A routing layer only: the tool, its flags and its output are unchanged, so this is
    the same thing the legacy verb does — `ledger check` remains the way to run the set."""
    if args and args[0] in HELP_FLAGS:
        print("ledger inspect <area> [DIR] [ARGS]\n\nRun one gate or view on its own, on DIR\n"
              "(default: the current project). Any further arguments go to the underlying\n"
              "tool unchanged (`--help` included).\n")
        _print_areas(sys.stdout)
        return 0
    if not args:
        print("[ledger] `ledger inspect` needs an area.", file=sys.stderr)
        _print_areas(sys.stderr)
        return 2
    area, rest = args[0], args[1:]
    if area not in INSPECT:
        print(f"[ledger] unknown inspection area '{area}'.", file=sys.stderr)
        _print_areas(sys.stderr)
        return 2
    root, rest = _inspect_target(root, rest)
    if not _is_project(root):
        return _not_a_project(root)
    command = INSPECT[area]
    return _run(root, DISPATCH[command], _inspect_args(command, root, rest))


CONFIG_USAGE = """ledger config effective [DIR]

Report how this project's ledger.config.md is actually being read: its declared
project_state, and the value each gate posture resolves to and whether that
came from the config or the kernel default.

  DIR    the project to report on (default: the one containing the current directory)

Read-only. It never edits ledger.config.md; docs/configuration.md lists every key.

Exit code: 0 once reported; 2 if DIR is not a Ledger project."""

# Broken projects remain lenient even when project_state says configured.
STATE_NOTE = {
    "pristine": "the untouched starter kit; nothing to prove yet",
    "drafted": "set up, but the skin is still a draft; gates stay lenient",
    "configured": "a real subject; all four strict postures are required",
    "broken": "the declared and derived states disagree",
}


def _config_effective(root: Path, args: list[str]) -> int:
    """Report the resolved config. Descriptive only: it runs no gate and returns no
    verdict, so a project is never blocked by what this prints."""
    if args and args[0] in HELP_FLAGS:
        print(CONFIG_USAGE)
        return 0
    if args and not args[0].startswith("-"):
        root = Path(args[0]).resolve()
        args = args[1:]
    if args:
        print(f"[ledger] unexpected argument '{args[0]}'. Run `ledger config "
              f"effective --help`.", file=sys.stderr)
        return 2
    if not _is_project(root):
        return _not_a_project(root)

    config = _parse_config(root)
    postures = [resolve_posture(config, key) for key in POSTURE_KEYS]
    declared = _declared_state(config)
    state, problems = _diagnose(config, root)
    strict = _is_strict(config, root)

    print(f"Project:        {root}")
    print(f"project_state:  {declared or '(unset — deferring to the derivation)'}")
    print(f"Health:         {state} — {STATE_NOTE[state]}")
    # strict_mode is the predicate the gates read, so report it rather than the declared
    # word: `configured` + unfinished derives as broken, and broken runs lenient.
    print(f"Gates run:      {'strict' if strict else 'lenient'}")
    if state == "broken":
        print("                A `configured` declaration does not make gates strict —\n"
              "                run `ledger doctor` and reconcile:")
    for problem in problems:
        print(_wrap(problem, indent=" " * 18))

    print("\nEffective postures (explicit value, else kernel default):\n")
    width = max(len(p.key) for p in postures)
    for posture in postures:
        origin = "explicit" if posture.explicit else "kernel default"
        print(f"  {posture.key.ljust(width)}  {posture.value.ljust(8)}  {origin}")
    explicit = sum(1 for p in postures if p.explicit)
    defaulted = len(postures) - explicit
    verb = "resolves" if defaulted == 1 else "resolve"
    tail = (" — the config states every one." if not defaulted else
            f"; the other {defaulted} {verb} to the kernel default.")
    print(f"\n  {explicit} of {len(postures)} set explicitly{tail}")

    return 0


def _no_setup_command(command: str) -> int:
    """Refuse a setup command in one line: a project is set up by editing its config."""
    print(f"[ledger] there is no `ledger {command}`; edit ledger.config.md by hand "
          "(every key is in docs/configuration.md).", file=sys.stderr)
    return 2


def _config(root: Path, args: list[str]) -> int:
    if args and args[0] in HELP_FLAGS:
        print(CONFIG_USAGE)
        return 0
    if args and args[0] == "effective":
        return _config_effective(root, args[1:])
    return _no_setup_command(" ".join(["config", *args[:1]]))


USAGE = """ledger — keep every cited claim tied to a verified quote

Everyday work
  ledger check [DIR]        run every applicable gate; what holds, what to fix next
  ledger status             operator dashboard (state, postures, counts)

Audit a project
  ledger demo [DIR]         read-only tour of a project (default: current)
  ledger dashboard [DIR]    static HTML audit dashboard (stdout or --out)
  ledger pack DIR --out OUT one-folder offline audit bundle

Advanced inspection
  ledger inspect <area> [DIR]
                            run one gate or view on its own (default: current)
                            (`ledger inspect` lists the areas)

Configure a project
  ledger config effective   how ledger.config.md is actually being read
  ledger doctor             project health / strict-mode check

Protocol development
  ledger assess             write/reseal an attested judgement record
  ledger repro A/ B/        measure extraction convergence between two runs
  ledger faithfulness-eval --bench B.jsonl --emit-blind | --score V.jsonl
                            measure a detector's out-of-context rate
  ledger faithfulness-baseline [blind.jsonl]
                            transparent rule baseline for a benchmark

Run a subcommand with --help for its own options."""


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(USAGE)
        return 0
    cmd, rest = argv[0], argv[1:]
    if cmd in ("init", "profiles"):
        return _no_setup_command(cmd)
    root = _project_root()
    if cmd == "check":
        return _check(root, rest)
    if cmd == "config":
        return _config(root, rest)
    if cmd == "inspect":
        return _inspect(root, rest)
    if cmd == "demo":
        return _demo(root, rest)
    if cmd in _BUILDERS:
        return _build(cmd, root, rest)
    if cmd not in DISPATCH:
        print(f"[ledger] unknown command '{cmd}'. Run `ledger --help`.", file=sys.stderr)
        return 2
    return _run(root, DISPATCH[cmd], rest)


if __name__ == "__main__":
    sys.exit(main())
