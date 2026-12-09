# Ledger — the audit path

*Auditing Ledger rather than using it? This is the whole tour. To use it instead, start from the
[README](README.md).*

Ledger is a research toolkit for people and AI working together. It keeps a growing knowledge base
tied to its evidence: every citation in gated, authored prose must point to a quotation checked
against the original source, while the claims, their connections, and human judgements remain
visible and reviewable.

Ledger does not establish that the sources are complete, the reasoning is sound, or the conclusion
is true. When the source files are unavailable, it attests the committed proof rather than
re-checking the bytes.

A citation, in Ledger, is a token `[@key:slug]` naming one claim: the claim in
`literature/verified_claims/<key>.md` that declares `**ID:** slug`. Where the source files are on
disk, the commit gate checks that claim's quotations against them again. On a fresh clone or in
CI, where they are not, it checks that the ledger and the claim exist and, under
`provenance: required` (set in every configured project), that the ledger's committed stamp
agrees with it: that attests the earlier check without repeating it. An author–year citation
names no claim, and the gate does not check it.

The verification spine is plain Python enforced at three independent points, so the guarantee holds
under any agent — Claude Code, Codex, or a human hand-editing. A citation that points to a quotation
not verified against its source cannot pass the gate.

The guarantee holds in a **configured** project, which is strict by definition: `ledger doctor` rejects one whose gates are not armed. A project still being set up runs its gates leniently — a missing stamp or an absent corpus warns instead of blocking — and `ledger check` says which the project is.

> *Citation fabrication* is caught mechanically — a quotation that the quote check does not find in
> its source cannot enter gated, authored prose through a citation. (Which prose that covers is a
> declaration, `gated_paths`: material you archive rather than assert, such as a captured model
> transcript, stays ungated on purpose. And that every
> claim carries a citation at all is a human discipline above the mechanical gate — the gate secures
> each citation, not that one exists.)
> *Faithful interpretation* is likewise not a mechanical guarantee: a real
> quote can be read tendentiously or out of context. That stays a matter of judgement — Ledger
> **assists** it (`ledger faithfulness` walks every inference and a reviewer argues whether the
> grounding quote warrants it; a genuine gap is filed as a sealed `faithfulness` **dispute** record)
> and **surfaces** it (assessments, Known gaps, `ledger inspect analysis`), but does not claim to prove it.
> The boundary is the table in §4.

---

## 1. Run the tour

```bash
# Zero installs — the demo tools are pure Python stdlib (needs only python3 ≥3.10):
python3 ledger_cli.py demo                     # tour this kit (empty by design)
python3 ledger_cli.py demo /path/to/project    # tour any Ledger project, read-only
```

`make demo` and `make demo DIR=/path/to/project` wrap the same command. The kit ships the tool and
no subject data, so on its own the tour shows the gates passing over an empty project; §2 builds a project
for them to read. To run the **test suite** or **ingest new papers**, install the pip extras once
(`pip install -r requirements.txt`, or `make venv`); only those tiers need third-party libraries.
conda (`make conda-env`) is an optional route to the full intake/publish toolchain (node/gh/jq) —
not needed to evaluate the kit.

For a navigable, zero-install review **bundle** of a project, generate an audit pack:

```bash
python3 ledger_cli.py pack /path/to/project --out /tmp/ledger_pack
# then open /tmp/ledger_pack/index.html in any browser
```

The bundle carries no raw corpus, so it opens stating its own verification ceiling: the committed
records are **attested** there, not re-proved from source bytes. It reads `Guaranteed` only for what
you can check from the folder in your hands (§4 is the same boundary, per surface).

`index.html` is organised **Inputs → Processes → Outputs** (the Ingestion → Structure →
Assessment stack): a guaranteed-vs-judged trust table, a flow infographic with the human-in-the-loop
band, a **table of ingested documents** that links to a rendered page per ledger (provenance, stamps,
quoted claims, and edges cross-linked to the documents they cite), the **five-layer integrity
stack** (each failure mode and how strongly Ledger catches it) beside the enforced-gates checklist, a
**Collaboration** section that maps every human touchpoint (write a verified quote, contest a quote's
use, declare gaps, draw an edge, assess, curate) to the exact command that performs it — plus the live
"awaiting judgement" queue and a presentation-vs-production note — and the interactive
argument graph. It opens offline in any browser, light or dark (a theme toggle sits in the nav) — no
install, no server, no CDN (markdown is rendered
by an in-kit dependency-free converter). It is derived output for reviewers and collaborators; the source
of truth remains the Ledger project. (`ledger dashboard <project>` emits the same interactive graph as a
single emailable HTML file.)

`ledger_demo.sh` runs the **full commit-time gate set** read-only, in dependency order — project
health, the operator dashboard, the quote check (re-checking against the bytes is corpus-gated; when the
corpus is absent the committed stamp is attested, not re-hashed), provenance stamps, citation
coverage, the claim-graph structure and assessment gates, the opt-in claim-coverage / attestation /
**selection** / **source-flow** / unit / synthesis gates, and wiki health — then the read-only
views: the Mermaid argument graph, the validity analysis, and the **adversarial-faithfulness
worklist**. The tour's exit code is the worst of every gate it runs; nothing is written.

## 2. A project to audit — one command block

[`docs/getting-started.md`](docs/getting-started.md) is one command block that takes a fresh clone
to a configured, strict project with one source extracted, quoted in a ledger, stamped, cited in
gated prose and committed through the pre-commit gate. The source is a CC BY excerpt of Sandve et
al. (2013), shipped as a test fixture. The kit's maintainer suite runs that block verbatim, then
tampers with the result; the page's table lists each change and what `ledger check` reports:

- a changed quote fails the quote check;
- a changed extract or raw source fails provenance (`extract_sha256` / `source_sha256 stale`);
- with the raw file moved away, the quotes are checked against the extract only, and the run says so;
- with the raw file and the extract both gone — a fresh clone of someone else's project — the
  stamps are attested, the quote check is `unavail`, and a configured project blocks.

Run the tour, the pack and `ledger check` against the project it builds.

## 3. What to inspect first

In any Ledger project, follow this order — it walks the three layers — Ingestion, Structure, Assessment — bottom-up:

1. **Ingestion / fidelity** — `literature/verified_claims/*.md`: the quote ledgers. Each `## Claim`
   carries its quote on a `> "…"` line, a stable `**ID:**` slug, and a provenance stamp.
2. **Selection (Layer 2)** — `content/source_register.md`: the declared positions and the
   `## Known gaps`. The audit proves no declared position is silently empty.
3. **Source flow (Layer 2)** — `content/source_flow.md`: the searches, screening counts, and
   included-source route into the corpus. The audit proves every included ledger has a declared
   path in, not that the path is complete.
4. **Structure** — the in-band edge lines in the ledgers (`**Supports:** key:slug (grounded by
   #slug)`), then the tour's `argument graph (Mermaid)` view (`ledger graph --mermaid`) for the rendered map.
5. **Assessment** — `content/assessments/_records/*.assess.json`: sealed, quote-grounded
   judgement records (rhetorical overreach, crux, calibration, correlated-evidence double-count,
   edge aptness, and `faithfulness` **disputes** — an inference whose grounding quote was
   adversarially challenged).
6. **Audit dashboard** — `ledger dashboard --out /tmp/ledger_dashboard.html`: a static page with
   postures, unassessed supports/rebuts, source-flow gaps, selection gaps, double-counts, and record
   parse errors in one place.
7. **Validity & faithfulness assistance** — `ledger inspect analysis` (load-bearing claims, dependency
   closure, double-counts) and `ledger faithfulness` (every inference + whether its grounding quote
   has survived an adversarial read). No verdict — pointers for *your* judgement.

## 4. Guaranteed vs judged — the trust boundary

The gates are **mechanical about *form*, never about *truth***.

| Property | Local (corpus on disk) | CI / fresh clone (corpus git-ignored) | Class |
|---|---|---|---|
| A cited quote is **found** in its source ([matching rules](docs/integrity_framework.md#how-the-quote-check-matches)) | **re-checked** (`verify_quotes.py`) | **attested** via committed body-hash + run-record | Guarantee (local); attestation (CI) |
| Every citation token names a **committed ledger** and a **declared claim** carrying a quotation | enforced | enforced (`--no-corpus`) | Guarantee (everywhere) |
| An **author–year citation** is checked | — (one naming a claim, `(Smith 2020 #slug)`, blocks with its token; a bare one is reported) | — (the same block and report) | Outside the guarantee |
| The **right paper** was fetched (source identity) | bound (sha256 + locator) | attested (stamp shape) | Guarantee/attestation |
| Every graph **edge resolves** + carries a grounding clause | enforced | enforced | Guarantee (of *form*) |
| Every **assessment record** is sealed + grounded + fresh | enforced | enforced | Guarantee (of *form*) |
| The corpus has **no silent empty position** | enforced | enforced | Guarantee (of *form*) |
| Every included ledger has a **declared discovery/screening route** | enforced | enforced | Guarantee (of *form*) |
| A quote is used **faithfully** (in context) | — | — | Judged + **measured + adversarially assisted** (`ledger faithfulness-eval` → a detection rate; `ledger faithfulness` → dispute records) |
| An edge is **apt** (the inference is warranted) | — | — | Judged (assessment record) |
| A **conclusion follows** from the evidence | — | — | Judged (`ledger inspect analysis` assists) |
| The corpus is **representative / complete** | — | — | Judged (surfaced as Known gaps) |

Provenance is *source binding at commit, body + shape attestation in CI*: CI
cannot re-hash the source bytes (the corpus is git-ignored), but it recomputes the body hash from
the committed ledger, so a quote edited after stamping is still caught at the push gate.

### The three trust layers every pack and dashboard renders

Every exported pack and dashboard stacks the same three layers, in one order, from the same shared
models—so the trust boundary is visible on the page, not only in this table:

1. **What Ledger derived from committed records** — mechanically-derived structure: dependence
   warnings, claim targeting, review coverage. Deterministic and reproducible. **Deterministic does
   not mean epistemically true** — a count is a count, and a correlation's *kind* (exact-cohort-reuse,
   overlapping-pools, shared-evidence, other-declared-dependence) is **author-declared** metadata in
   `content/correlation_kinds.md`, never a machine-established fact.
2. **Recorded judgements** — tamper-evident assessments. **Sealing proves record integrity,
   freshness and resolvable grounding references—not that the grounding is apt, the judgement
   correct, or the assessor who they claim to be**: a record is verified sealed, body-fresh and
   linked to resolvable grounding, never verified right. The seal is an unkeyed digest and the
   `assessor` and date are recorded as stated, not authenticated; signatures are what the opt-in
   `attestation` posture adds.
3. **Authored interpretation** — the *optional* `content/finding.md`. When it is listed under
   `gated_paths`, its references are validated and its citations drawn; otherwise they are shown as
   written. Either way the wording and conclusion are the author's. **A pack remains usable without it**: Layers 1 and
   2 still render, and the evidence trace derives from warnings and records independently of authored
   prose.

## 5. The five integrity layers — why the boundary falls where it does

Knowledge work fails in five distinct ways, stacked foundation→delivery; enforcement strength is
**inversely correlated** with how far up the stack you go (the full framework, with the coverage
matrix, is in [`docs/integrity_framework.md`](docs/integrity_framework.md)):

| Layer | Failure it guards | Strength in Ledger |
|---|---|---|
| **1 Fidelity** | fabricated quote · wrong paper · quote out of context | **Guarantee** (fabrication) · structural (wrong paper) · **Measured + Assisted** (out-of-context — `ledger faithfulness-eval` puts a detection rate on a labelled benchmark you supply; `ledger faithfulness` worklist) |
| **2 Completeness** | selection bias · missing source | structural + assisted; selection audit is a **floor against silent one-sidedness**, not a representativeness proof |
| **3 Coherence** | broken/absent links · contradiction · stale claim | structural (links) + assisted (meaning) |
| **4 Validity** | conclusion doesn't follow · cherry-picking | **judged**, with `ledger inspect analysis` assistance — the frontier |
| **5 Clarity** | opacity · undefined jargon | judged, enforced in the writing loop (the bored-reader test) |

## 6. Posture profiles

A project's strictness is one config block. **Day to day you pick a named profile**, not thirteen
flags. `ledger profiles <name>` prints the block to paste into `ledger.config.md`:

- **pristine** — the untouched starter kit (lax by design; ships green).
- **strict-local** — *configured ⟹ strict*: all four strict postures bite locally.
- **release** — every gate required, attestation advisory (`warn`): a project shared with others.

The underlying flags (`numeric_citations`, `provenance`, `structure_layer`,
`assessment_layer`, `graph_coverage`, `edge_assessments`, `selection_audit`, `source_flow`,
`attestation`, `semantic_health`, `units_layer`, `synthesis_claims`) remain available for fine control — see the appendix in
`ledger.config.md`.

### Human-in-the-loop

The synthesis loop is *propose → approve → apply → stop*; it never auto-advances.
A more hands-free run is possible (drafting ledgers and edges automatically), but it **relaxes the
human-approval posture** — the mechanical gates (quote check, coverage, structure, sealing) still
hold, while the *judgement* layers (faithful use, aptness, selection) go un-reviewed until a human
returns.

## 7. Glossary (plain language)

- **ledger** — one source's verified-claim file (`verified_claims/<key>.md`): its quotes,
  each with a stable claim ID and a provenance stamp. The atom everything else is built from.
- **kernel** — the portable machinery copied into every Ledger project (the gates, `tools/`, the
  hook, CI). Identical across subjects.
- **skin** — the subject-specific layer re-authored per project: the writing rules, the intended
  reader, the source formats, the config. (kernel = same everywhere; skin = per subject.)
- **claim graph** — typed claim-to-claim edges (`supports`/`rebuts`/`depends-on`/`qualifies`/…),
  each addressed across sources as `key:slug` and grounded in a specific quote.
- **selection audit (Layer 2)** — the check that every declared position is covered by a source or
  named under `## Known gaps` — proving the declared set has no silent empty side.
- **crosswalk** — the index linking note ↔ review ↔ source ↔ section.
- **bored-reader test (a.k.a. the Mara test)** — the readability gate: would a tired, intelligent
  non-specialist follow this on first pass? Supersedes other style
  rules when they conflict.

## 8. Going deeper (tracked)

- [`docs/integrity_framework.md`](docs/integrity_framework.md) — the full five-layer framework +
  coverage matrix (what Ledger guarantees, assists, and leaves to the user).
- [`docs/faithfulness_eval.md`](docs/faithfulness_eval.md) — a *measurable* out-of-context detection
  rate: it accepts a class-balanced labelled benchmark you supply, with a scorer
  (`ledger faithfulness-eval`) and a transparent rule baseline (`ledger faithfulness-baseline`), and
  states its boundary (it measures a *detector*, not a guarantee).
- [`README.md`](README.md) — the starter-kit tour, the provenance/stamp mechanism in full, the
  citation-gate scopes, and how Ledger relates to Karpathy's *LLM Wiki*.
- [`AGENTS.md`](AGENTS.md) — the agent-neutral authoring + curation discipline (any agent, or by
  hand).
- [`spec/INTERCHANGE.md`](spec/INTERCHANGE.md) — the versioned, tool-independent format (claim
  graph, assessment records, run-records, graph export) + JSON Schemas, so another tool can emit or
  consume Ledger artefacts.
- [`docs/extending.md`](docs/extending.md) — how the kit extends: the kernel/skin seam, standing up
  a new subject by hand, and adding an edge type, assessment kind, or gate/posture.
