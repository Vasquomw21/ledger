# Ledger interchange format — v0.1

**Status:** versioned, tool-independent. This document + the JSON Schemas in `schemas/` are the
published contract for Ledger's compounding artefacts, so a *non-Ledger* tool can **emit** or
**consume** them and have its pieces interoperate with a Ledger project. Nothing here depends on
Ledger's Python: the formats are plain Markdown conventions and plain JSON. The *process* that
produces a claim ledger from a raw text base — near-deterministically and across corpus types — is
the companion spec `EXTRACTION.md`.

The artefacts:

| Artefact | Where | Schema | What it is |
|---|---|---|---|
| **Claim ledger** | `literature/verified_claims/<key>.md` | (Markdown grammar, §1–§2 below) | one source's claims, each with a stable id and its quotations; the claim is the unit a citation names |
| **Citation token** | authored Markdown prose | (grammar, §1.1) | a pointer from a sentence to one claim |
| **Claim-graph edge** | in-band lines in a ledger | (grammar, §3) | a typed, grounded claim-to-claim relationship |
| **Assessment record** | `content/assessments/_records/<id>.assess.json` | `schemas/assessment_record.schema.json` | a sealed, quote-grounded judgement |
| **Run-record** | `literature/verified_claims/_runs/<key>.run.json` | `schemas/run_record.schema.json` | an auditable verification attestation |
| **Graph export** | `content/graph.json` (derived) | `schemas/graph.schema.json` | the single interrogable view of the argument |

Versioning: this is `v0.1`. The schema `$id`s carry `/v0.1/`. A breaking change bumps the minor
version; additive fields do not. `assess_version` / `verifier_version` inside records track the
record-writer's schema independently.

---

## 1. Claim address — `key:slug`

Every claim has a **global address** `<ledger_key>:<slug>`:

- `ledger_key` is the ledger's filename stem (`okafor_2018` for `okafor_2018.md`).
- `slug` is the claim's stable `**ID:**` value, or its ordinal `cN` (1-based, by header order).
- A **bare** `slug` (no `key:`) means "this ledger" — it resolves within the ledger it is written in.

Addresses are lower-cased for matching. Resolution succeeds only when the ledger file is present
**and** the slug names a real claim in it; a renamed ledger dangles rather than silently
re-resolving (exact-stem matching).

### 1.1 Citation token — `[@key:slug]`

Authored prose cites a claim by its address in brackets: `[@sandve_2013:prefer-programs]`.

- `key` and `slug` use the edge grammar's characters (§3): letters, digits, `_` and `-`. They are
  matched lower-cased. The key names exactly `literature/verified_claims/<key>.md`; the slug must
  be a declared `**ID:**` of one claim in it — a positional `cN` names no claim unless a claim
  declares it — and that claim must carry a quotation with an ellipsis-separated span asserting
  at least 25 characters (its letters of any script, ASCII digits and other numerals; accents and
  currency signs not counted), the shortest the quote check asserts (§2).
- One token names one claim. Several claims are cited by adjacent tokens:
  `[@okafor_2018:fast][@mwangi_2021:slow]`. There is no prefix, locator or narrative form.
- Every token in a gated document is checked, wherever it stands: a checker reads no Markdown
  to find them, so no difference in how two parsers read code or comments can leave a citation
  unchecked. `\[@` writes a literal opener and is never a token; a token-shaped example is
  written that way.
- **Prose** decides only what a reader sees. Not prose: fenced and inline code, HTML comments,
  YAML frontmatter, link destinations and bare URLs. Prose includes blockquotes, footnote text,
  list items and link labels. A renderer draws only prose tokens in gated documents as
  citations; a token in an ungated document was never checked and is shown as written, and
  free text is never turned into a link to a ledger or claim.
- In prose, `[@` is reserved: an opener that does not complete a token on its line is malformed.
  An unclosed HTML comment is an error, since it hides the rest of the document from a reader.
- A renderer shows the ledger's `paper:` value (e.g. `Sandve et al. (2013)`) linked to the claim;
  the label never resolves the token, and a token that resolves to no claim is shown as broken.

Conformance vectors (tested by `tests/test_citation_tokens.py`):

| Text | Checked | Drawn as citation | Malformed |
|---|---|---|---|
| `as shown [@a_2020:x].` | `a_2020:x` | `a_2020:x` | — |
| `[@a_2020:x][@b_2021:y]` | `a_2020:x`, `b_2021:y` | both | — |
| `` `[@a_2020:x]` `` · `<!-- [@a_2020:x] -->` | `a_2020:x` | — | — |
| `\[@a_2020:x]` | — | — | — |
| `> a note [@a_2020:x]` | `a_2020:x` | `a_2020:x` | — |
| `me@example.org` · `@alice` · `[^1]` · `[[note]]` · `#results` | — | — | — |
| `[@a_2020 x]` · `[@a_2020:x` · `[@a_2020:x; @b_2021:y]` | — | — | yes |

## 2. Claim ledger (Markdown)

A ledger is a Markdown file whose claims are `## Claim` blocks. The minimum a consumer must parse:

```markdown
## Claim 1: short summary

> "the quote, as it appears in the source"

**ID:** some-stable-slug
**Location:** Section 3.2
```

- A blockquote line whose text opens with a double quote is a **quote line**; the quote is the
  text from that mark to the last double quote on the line, or to the end of the line when there is
  no closing mark, with HTML entities decoded (`&amp;` reads as `&`). Frontmatter (a block opened by
  `---` on the first line and closed by the next `---`) is metadata and never holds a claim or a
  quote. Any other blockquote line is an editorial note, including one that quotes a
  phrase mid-line. The quote check (`verify_quotes.py`) checks each quote against the source under
  the rules in [`docs/integrity_framework.md`](../docs/integrity_framework.md#how-the-quote-check-matches):
  letters of every script with their accents and other combining marks, digits and other
  numerals, and currency signs are compared, while case, spacing and punctuation are ignored,
  except beside a number. A ledger whose source is `.html`, `.htm` or `.xml` is read in HTML mode;
  any other in PDF mode, where an accent the PDF printed before its letter is joined to it in quote
  and extract alike. A quote span that holds a
  numeral is checked in the extract's own text: its numbers must be whole and equal to the
  source's; the marks from a fixed set (signs, comparators, `%`, `‰`, `‱`, `/`, `×`, `÷`, `·`,
  `^`) between each number and its neighbouring letters or digits must agree, other punctuation
  there being ignored, with the two edge exceptions that document lists (a spaced dash after an operand, read as
  prose only after the span's last number, and
  an `=` before a span that starts at its value); and a number at either end must not be carried
  on in the source, on the same line, by a joining mark and a further number, checked at the start
  only when no compared mark comes before the span's first number. `--stamp` records these rules as
  `verifier_version` 5.
- A ledger carries no code example and no raw HTML: no fence (backticks or tildes) at any depth,
  inside a list or blockquote included, and no HTML tag at the start of a line, except a top-level
  `<!-- … -->` comment, whose contents are never read. The quote check fails such a ledger, and a
  citation into it fails. Show the grammar in documentation, not in a ledger. A line Markdown
  renders as code is never a quote line.
- An `**ID:**` is unique within its ledger; one declared by two claims names neither.
- A claim's explicit `**ID:**` names it ahead of any position: if Claim 2 declares `**ID:** c1`,
  `#c1` addresses Claim 2.
- `**ID:**` gives the stable slug. A claim with no `**ID:**` is addressable only by ordinal `cN`.
- Frontmatter carries the provenance stamp (source/extract/body sha256, verdict, locator) — see the
  run-record schema for the same fields in JSON.
- `extract_source_sha256` is OPTIONAL: the sha256 of the bytes the extract was built from. Present,
  it must equal `source_sha256` — that is what ties the quoted text to the named source rather than
  to the extract alone, and it is checkable without the corpus. Absent, the binding is simply
  unproven; a consumer must not read its absence as a failure, since a ledger stamped before this
  field existed cannot acquire one without its original source bytes.

## 3. Claim-graph edge grammar

An edge is a single in-band line authored **under the grounding claim**, of the form:

```
**<Label>:** <target-address> (grounded by #<grounding-slug>) [rec: <record-id>]
```

- **`<Label>`** is one of the eight edge types (canonical lower-case in JSON):

  | Label | type | meaning |
  |---|---|---|
  | `Supports` | `supports` | inference: the grounding claim supports the target |
  | `Rebuts` | `rebuts` | inference: the grounding claim rebuts the target |
  | `Depends-on` | `depends-on` | the target is a premise of the grounding claim |
  | `Refines` | `refines` | similar but not identical; a sharpening |
  | `Qualifies` | `qualifies` | a bounded caveat (e.g. a subgroup result) |
  | `Restates` | `restates` | same proposition, an INDEPENDENT statement |
  | `Duplicate-of` | `duplicate-of` | same source re-logged → collapses to one node |
  | `Supersedes` | `supersedes` | the grounding claim overtakes the target over time |

  The taxonomy is small: bloat is a generalisability risk and a gaming surface.
- **`<target-address>`** is a `key:slug` (or bare slug) address (§1).
- **`(grounded by #<grounding-slug>)`** names the claim in *this* ledger whose quote asserts the
  relationship — the edge's source endpoint. A missing grounding clause is surfaced (`null`), not
  dropped, so a gate can flag it. The grounding claim must carry a quotation; one that holds only
  notes grounds nothing. The same rule binds an assessment record's groundings.
- Two edges are compared by the claims their addresses resolve to, not by how they are written:
  `#a` and `#c1` naming one claim are one endpoint, so a `supports` and a `rebuts` between the
  same two claims contradict whatever the spelling.
- **`[rec: <record-id>]`** (optional) links the edge to an assessment record judging it apt.

The edge endpoints in the graph export are canonical: `<key>:<name>`, where name is the claim's first
**ID:** (else `cN`), whatever spelling the edge used; `grounding` keeps the slug as written.

## 4. Assessment record (JSON) — `schemas/assessment_record.schema.json`

A sealed judgement about a claim. Key invariants a consumer should honour:

- `record_sha256` is the sha256 over **all other fields** (no `record_sha256` key), serialised
  with sorted keys, the separators `", "` and `": "`, non-ASCII characters written as themselves
  rather than `\u` escapes, and the result encoded as UTF-8 — Python's
  `json.dumps(fields, sort_keys=True, ensure_ascii=False)`. Compact separators give a different
  digest. It is the self-seal: recompute it to detect a hand-edit.
- `body_sha256` is the sha256 of the **subject** claim's current body; a mismatch means the
  assessed claim was edited after the judgement (stale → re-seal). `grounding_sha256` does the
  same for each grounding claim, in `grounding` order (`assess_version` 2; an earlier record binds
  less and is rejected until resealed).
- An `edge` record names the `relation` it judged (`supports` or `rebuts`). It covers an edge only
  when its subject, `grounding[0]` and relation match the edge's target, grounding and type, each
  address compared by the claim it resolves to, so a respelt edge keeps its record and an edge
  turned from support to rebuttal loses it.
- `kind` is one of the schema enum values. `faithfulness` is the adversarial-faithfulness contest:
  its `span` must be a verbatim substring of its grounding quote, and its `disputes` must be
  non-empty (it contests a record on the **same subject** — typically an `edge` aptness record).
  `faithfulness-pass` is the positive paired review: the edge was adversarially read and no
  quote-context dispute was filed; its `reviews` must be non-empty.
- `disputes` makes competing judgements first-class: each entry is a record id assessing the same
  subject. This is how disagreement is recorded rather than resolved.
- `reviews` links a positive review to the edge record it reviewed.
- A `disputes` or `reviews` link is valid only when both records judge the same subject from the
  same first grounding claim (compared as resolved claims) and `linked_sha256` holds the linked
  record's current `record_sha256`. Resealing a judged record therefore leaves every link to it
  invalid until the linking record is resealed too. A record with any invalid link counts for
  none of its links in a view. A `faithfulness` record's `span` must be non-empty.
- Fields, markers and declarations (`**Correlated-with:**`, `[rec:]`, `**Status:**`) are read
  only from lines Markdown renders as text: never from frontmatter, code or an HTML comment,
  and never from a quotation, whose words are the source's.

Example: `examples/assessment_record.example.json`.

## 5. Run-record (JSON) — `schemas/run_record.schema.json`

An auditable attestation of one *local* verification. The trust boundary is explicit in the fields:
`source_sha256` is local-only (the corpus is git-ignored, so CI cannot re-hash the source bytes),
while `body_sha256` is recomputable from the committed ledger, so a quote edited after stamping is
caught at the push gate. `record_sha256` self-seals as in §4. This is **auditable, attributable
attestation, not independent proof**.

## 6. Graph export (JSON) — `schemas/graph.schema.json`

`content/graph.json` is the **derived** single view: `nodes`, typed `edges`, `sub_questions`,
`addresses` (claim→sub-question references), `assessments`, and derived `findings`
(`double_count`, `superseded`). It is never hand-edited and is git-ignored — a consumer regenerates
it, or reads a committed copy as a snapshot. Derived `findings` are **heuristics, not proofs**.

Each `double_count` entry is a typed object:

```json
{
  "a": "ng_2021",
  "b": "patel_2021",
  "target": "ruiz_2022:flood-risk",
  "kind": "exact-cohort-reuse",
  "basis": "both analyse the Delta Survey cohort — not independent evidence",
  "sealed_record": "delta-double-count"
}
```

- **`a`, `b`** — the two correlated supporters, by ledger key (a canonical unordered pair).
- **`target`** — the claim address both support.
- **`kind`** — one of `exact-cohort-reuse` · `overlapping-pools` · `shared-evidence` ·
  `other-declared-dependence`, read from `content/correlation_kinds.md` (below); a pair the file does
  not classify falls back to `other-declared-dependence`. Author-declared, never inferred.
- **`basis`** — the free text of the ledger's own `Correlated-with:` annotation: authored, not
  source-verified (a surface labels it "Declared basis").
- **`sealed_record`** — the id of a `kind: correlated-with` assessment record whose grounding names
  both members of the pair (**sealed**); `null` means the dependence is **declared-only**.

Example: `examples/graph.example.json` (built by `build_graph.py` from a three-ledger synthetic project).

### The author-declared correlation-kinds surface — `content/correlation_kinds.md`

A correlation's `kind` is authored epistemic metadata, so it lives in a committed, validated,
author-declared file — never in a stamped ledger body (a `kind:` edit there makes the existing stamp
and bound records stale). Format:

```markdown
---
authored_by: <identity>
last_updated: YYYYMMDD
status: active
---
## <keyA> ↔ <keyB>
- kind: exact-cohort-reuse
```

- **Provenance fields** `authored_by` / `last_updated` / `status` are required.
- **Pair canonicalisation**: `## a ↔ b` names the unordered pair `{a, b}`; `b ↔ a` is the same
  entry, and a duplicate is rejected.
- Each pair must resolve to a real declared `Correlated-with:` edge (no orphans); the kind must be
  allowed; a missing classification defaults to `other-declared-dependence`.
- The file **classifies; it never seals** — it cannot change a pair's sealed-vs-declared status.
  Validated by the assessment gate.

## 7. Conformance

A producer is conformant if its emitted JSON validates against the schemas in `schemas/` and its
ledgers/edges parse under §1–§3. `tests/test_interchange.py` validates the kit's own emitters and
the bundled examples against these schemas with a dependency-free checker, so a drift between the
published contract and the implementation fails the test.

## 8. What the format does NOT carry

The interchange format is about **shape and provenance**, never **truth**. A conformant assessment
record is sealed and grounded; it is not therefore *correct*. A resolvable edge is not therefore
*apt*. A faithfulness dispute is a recorded challenge, not a verdict; a faithfulness-pass record is
a recorded review, not proof. The contract guarantees form and names the judgement it cannot
mechanise (see `../docs/integrity_framework.md`).

The three presentation layers a pack/dashboard stacks (derived summary · recorded judgements ·
authored interpretation) are **derived views over this data, not part of the interchange contract**:
a conformant consumer reads the ledgers, edges, records, `correlation_kinds.md` and `graph.json`
above and renders them however it likes.
