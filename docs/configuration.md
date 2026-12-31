# Configuring a Ledger project

Everything a project decides lives in one file, `ledger.config.md`. It is plain `key: value`
Markdown: read it, diff it, edit it by hand. This page is the reference; the
[README](../README.md) is the introduction.

Run `ledger config effective` to see how your config is actually being read, and `ledger doctor`
for project health.

## Setting up

Copy the kit, then edit two files by hand:

1. `ledger.config.md`: fill the project identity fields below and, to make the project strict, set
   the four [strict postures](#the-four-strict-postures).
2. The skin (`skin_rules_file`): replace the `_(empty — …)_` line with your subject's writing rules,
   one per line in the form `- **W1** the rule`. A file that keeps that line is read as empty.
3. Once you stand behind the rules, set `skin_state: confirmed` and `project_state: configured`.
4. `ledger doctor` says whether it all agrees; `ledger check` says which gates hold.

A filled example of both files is in `tests/fixtures/walkthrough/`, and
[getting-started](getting-started.md) uses it.

A line that is neither a comment nor `key: value` (`provenance required`, the colon dropped) is read
by nothing, so the key falls to its kernel default. Write each key once: the
gates read the last occurrence of a repeated key, and the download ladder reads the first
`unpaywall_email`.
`ledger config effective` shows what was read.

## Project identity

Filled once, at setup, by hand (`skill-ledger-bootstrap` does it in Claude Code). A configured
project must fill the five marked ★.

| key | what it is |
| --- | --- |
| ★ `project_name` | short slug for the subject |
| `project_root` | absolute path on disk |
| ★ `deliverable` | what you are writing (thesis chapter, white paper, report…) |
| ★ `source_of_truth` | where the prose finally lives; the citation gate reads Markdown only, so under `docx+python` the cited prose is written in `.md` and the build renders it |
| ★ `the_reader` | who you are writing for — the skin rules turn on this |
| ★ `source_types` | what counts as a primary source here |
| `unpaywall_email` | used by one rung of the download ladder (optional) |
| `skin_rules_file` | subject-specific writing rules (default `content/_ledger/skin_rules.md`) |
| `writing_skill` | the optional Claude Code writing frontend (default `skill-ledger-write`) |
| `shared_with` | solo, or co-authors via git |

`writing_skill` names an ergonomic frontend, not a gate. No enforcement reads it: the mechanical
checks are agent-neutral, and [`AGENTS.md`](../AGENTS.md) carries the same discipline for any agent
or a careful human. A project that never opens Claude Code loses nothing enforced by leaving it set.

## Project state — the strictness keystone

Two declared fields:

```
project_state:       pristine | configured
skin_state:          draft | confirmed
```

`ledger_doctor` reconciles what you declare against what the files actually show, and reports one
of four states:

| state | what it means |
| --- | --- |
| `pristine` | the untouched starter kit: placeholders everywhere, no skin, nothing to prove yet — the gates run soft |
| `drafted` | set up, but the skin holds rules nobody has stood behind yet (`skin_state: draft`). Nothing contradicts, so it is not broken; not finished either, so the gates stay lenient |
| `configured` | filled in, skin written and stood behind. **Strict by definition** |
| `broken` | what you declare contradicts what the files show. Blocks until they agree |

**A configured project is strict by definition.** `ledger_doctor` runs at every gate and hard-fails
a `configured` project that has not adopted all
[four strict postures](#the-four-strict-postures). To run softer, a project must stay pristine or
drafted — the point is that "configured but lax" cannot exist quietly.

`drafted` exists so a project can be *honestly* half-finished. A skin of filler is worse than a skin
that admits it is unfinished, so holding rules back from confirmation is a supported answer, not a
failure: with `skin_state: draft` the project reads as `drafted`, and the gates stay lenient until
you sharpen the rules and confirm them.

Declaring `configured` while the config is half-filled — or while `skin_state` is still `draft` — is
`broken`, and blocks. `confirmed` on a skin that does not exist is broken too: it is a claim about
rules, and it cannot conjure them.

A config written before `skin_state` existed simply omits it; a written-looking skin still reads as
`configured`, so older projects are unaffected.

## `gated_paths` — what the citation gate reads

```
gated_paths:         content/concept_notes/, content/literature_reviews/, content/inquiry.md
```

Directories or individual files, relative to the project root (the folder holding
`ledger.config.md`, even when that file is a link). Write each entry as a plain path from the
project root, passing through no link: a leading `./` is allowed, a `.` or `..` part or a
leading `/` is not. Case is ignored, so `drafts/` also gates `Drafts/`. An entry spelt any
other way, passing through a link or naming `verified_claims/` gates nothing, and the commit,
CI and `ledger check` scans then fail in any project state. They fail too on an entry that does
not exist, except `content/finding.md` and `content/assessments/` before they are written, and
on a gated folder they cannot read. A value naming no entry, such as `,`, is read as the
default list and fails the same scans; write `none` to gate nothing. Only a whole value in
angle brackets, as the template ships it, counts as unfilled. A file's own path is read where it really
points, links and `..` resolved. Only Markdown files (`.md`,
any case, judged on the file a link points to) are prose: Ledger checks the publication's text,
not code, so a citation in a build script, a `.qmd` or a `.markdown` file is not read. A file is gated when its real location
lies inside the project and its path there begins with an entry's, compared whole folder name by
whole folder name (case ignored). So naming a directory covers everything under it, `content/notes/` does not cover
`content/notes-old/` or `x/content/notes/`, and an entry naming a `.md` file gates exactly that
file, which is useful when authored prose sits beside prose you do not gate. A ledger under
`verified_claims/` is never gated prose. The commit-time scan reads every gated entry, wherever it
sits in the project. Pages draw citations only from gated files: a token in any other file is
shown as written.

A `configured` project whose `gated_paths` matches **none** of its authored prose is blocked: a gate
that reads nothing reports success having checked nothing, which is the failure this whole system
exists to prevent. Bookkeeping (`log.md`, `crosswalk.md`, `source_register.md`, `source_flow.md`,
`_ledger/`) does not count as prose — a project that has not been written yet is not misconfigured.

To gate nothing on purpose, say so:

```
gated_paths:         none
```

Silence is the bug; a declaration is not.

## Citations — `[@key:slug]`

Gated prose cites a claim by its address: `[@okonkwo_2020:yield-gap]` names exactly
`literature/verified_claims/okonkwo_2020.md` and the claim in it declaring `**ID:** yield-gap`. No
posture governs this; a token that names no ledger, or no declared claim carrying a quotation the
quote check can assert, fails. Every token in a gated file is checked, in code and comments too;
write `\[@key:slug]` to show one without citing. The grammar is in `spec/INTERCHANGE.md` §1.1.

An author–year citation is not an address, and the gate does not check it. One that names a claim,
`(Okonkwo 2020 #yield-gap)`, fails with the token to write instead, wherever it stands in the file,
code and comments included; anything of that shape fails, so a label such as `(Build 2020 #draft)`
does too, and must be reworded. A bare `(Okonkwo 2020)` is reported as unchecked, from prose only.

## `citation_aliases` — converting author–year citations

```
citation_aliases:    okonkwo-adeyemi_2020 -> okonkwo_2020
```

Tokens never read aliases: a token names its ledger by exact key. An alias only helps the
conversion message find the ledger for an author–year citation whose surname the key abbreviates
(`Okonkwo-Adeyemi et al. (2020)` against a ledger keyed `okonkwo_2020`), so the suggested token is
right.

Aliases must resolve one way only. Shadowing a real ledger, aliasing the same key twice, or pointing
at a ledger that does not exist all block. An alias points at a real ledger, never at another alias,
so chains cannot form.

## Postures — what each gate does when it fires

Each gate reads one key. The kit's defaults are **not uniformly off**: five default to
`optional`/`warn`, so an absent key does not mean an inactive gate.

### The four strict postures

A `configured` project must set each of these to the value in the second column. `claim_ids` is
retired: every citation token names a declared claim, so there is nothing left for it to loosen,
and `ledger_doctor` warns while a config still declares it.

| key | required | values | what it governs |
| --- | --- | --- | --- |
| `numeric_citations` | `block` | `ignore` · `warn` · `block` | numeric/superscript styles (`[42]`, `method.⁵⁴`) cannot be mapped to a ledger without a references map, so they are detected, not resolved |
| `provenance` | `required` | `off` · `warn` · `required` | must each ledger carry its source identity (`file`, `source_version`, `retrieved`, and a `doi`/`pmcid`/`url`) alongside its stamp? |
| `structure_layer` | `required` | `off` · `optional` · `required` | must every claim-graph edge resolve cross-ledger and carry a resolvable `(grounded by #slug)`? |
| `assessment_layer` | `required` | `off` · `optional` · `required` | must judgement records be sealed, grounded, and fresh? |

### Opt-in postures

Default off or warn. Turn them on as a project earns them.

| key | values | what it adds |
| --- | --- | --- |
| `edge_assessments` | `off` · `warn` · `required` | supports/rebuts edges must carry a judgement |
| `selection_audit` | `off` · `warn` · `required` | every stamped ledger registered in `content/source_register.md` with a discovery trail, and every declared position covered or named as a gap |
| `source_flow` | `off` · `warn` · `required` | a PRISMA-like route into the corpus per ledger, in `content/source_flow.md` |
| `synthesis_claims` | `off` · `warn` · `required` | significance/novelty claims in synthesis prose are anchored or hedged — enforces *form*, not truth |
| `semantic_health` | `off` · `warn` · `required` | a semantic review exists and is fresher than `semantic_max_age_days` (default 180) |

### Settings for checks the kit does not run

`attestation`, `units_layer` and `graph_coverage` ask for run-record signing, unit manifests or
claim coverage. A config that sets one to `warn` or `required` is blocked by `ledger doctor`,
`ledger check`, `ledger demo` and the pre-commit hook, so a check a project relied on never passes
unrun. Any other value, or no line, says nothing, and so does `attestation_signers`, a path. Set
the key to `off` or delete the line, or stay on the kit at tag `v0.3.0`, which runs all three.

## Reading your config back

```
ledger config effective [DIR]
```

Prints the declared `project_state`, the derived health (`pristine` / `configured` / `broken`),
whether the gates run strict or lenient, and — for each of the 9 postures — the value it resolves
to and whether that came from your config or the kernel default. The five postures that default to
`optional`/`warn` are why this matters: an absent key is not an inactive gate, and the report names
which is which.

Health and strictness are reported separately because they come apart. A `broken` project — one
declaring `configured` whose config or skin is unfinished — runs **lenient**, which is the opposite
of what its declaration promises. The report says so and prints `ledger doctor`'s diagnosis
verbatim, rather than filing it under the same "nothing to prove yet" gloss a pristine kit gets.

Read-only. It never edits `ledger.config.md`.

## Where the gates run

Citation coverage is enforced from one shared checker (`tools/check_citations.py`) at write, commit
and CI, so it cannot drift between them. The broader gate set runs at commit and in CI wherever its
required inputs are available. Source-byte verification stays local, because the corpus is
git-ignored.

- **write-time** — `.claude/hooks/verify-citations.sh` blocks an unverified citation as you write.
  It sees one file, not the project, so it runs the coverage check alone.
- **commit-time** — `.githooks/pre-commit` runs the full set, including the quote check
  against the sources on disk (activate once per clone: `git config core.hooksPath .githooks`).
- **push-time** — CI runs the same set minus the quote check: with no corpus to re-hash it
  attests each committed stamp instead — auditable attestation, not independent proof.

See [DEMO.md](../DEMO.md) for that boundary in full.
