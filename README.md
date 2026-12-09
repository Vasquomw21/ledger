# Ledger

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

> **Evaluating rather than using it?** [`DEMO.md`](DEMO.md) is the audit path: a one-command
> read-only tour, the getting-started walkthrough, and the trust boundary.

## What it guarantees

> Ledger prevents a citation in gated, authored prose from pointing to a quotation that has not
> been checked against its source. It does not prove that the source set is complete or the
> interpretation correct; it makes those judgements explicit and reviewable.

The guarantee holds in a **configured** project, which is strict by definition: `ledger doctor` rejects one whose gates are not armed. A project still being set up runs its gates leniently — a missing stamp or an absent corpus warns instead of blocking — and `ledger check` says which the project is.

Before citing a source you save its quotes to a ledger on disk
(`literature/verified_claims/<key>.md`). A script extracts the source's text and checks each quote
against it, ignoring case, spacing and punctuation. Numbers are the exception: a passage that
contains one is checked in the extract's own text, where each number must be whole (`70` is not
`170`, `70.5` or `7.0`) and the signs and marks around it from a fixed set (minus, plus, `±`,
comparators, `%`, `‰`, `/`, `×`, `·`, `^`) must agree (`12` is not `−12`, `p<0.05` is not
`p>0.05`), while other punctuation beside it, such as brackets, quotation marks and primes, is
not compared; every quote needs at least one passage of 25 or more letters and digits that is
found
([how the check works](docs/integrity_framework.md#how-the-quote-check-matches)). Before stamping,
the script extracts the source again and refuses unless the result matches the extract byte for
byte; it then stamps the ledger with the SHA-256 of the source, the extract, the quotes, and the
source bytes the extract was built from — so the quotation is tied to the paper itself, not merely
to a text file sitting beside it. Only then does a citation pass. A citation is the address of the
claim it rests on, `[@smith_2020:the-slug]`: the ledger's exact key and the claim's declared
`**ID:**`, so "right paper, wrong claim" fails too. An author–year citation is no such address and
is not checked; one that names a claim, `(Smith 2020 #the-slug)`, fails and names the citation to
write instead.

You declare which prose this covers (`gated_paths`), and a configured project that gates none of its
prose is blocked — a gate reading nothing reports success having checked nothing. Material you
archive rather than assert, such as a captured model transcript, stays ungated.

Citation coverage runs from one shared checker at three points — as you write, at commit, and in CI
— so it cannot drift. It depends on no particular editor, agent, or model; the kit ships none.

## What it does not guarantee

The mechanical part is narrow on purpose; everything above it is scoped, not proved:

- **Not completeness.** Whether your sources are the right ones, or whether you missed the
  literature that would change your mind, is a judgement. Ledger makes the corpus and its declared
  gaps auditable; it cannot tell you what you never looked for.
- **Not character identity.** Case, spacing and punctuation away from numbers are ignored, so a
  quote can differ from its source in those and still pass. The check does not confirm that the
  parts of a quote joined by an ellipsis appear in the source in that order, and what a PDF parser
  drops or splits around a number (a sign, a decimal point, a wrapped unit) it cannot recover
  ([the full list of limits](docs/integrity_framework.md#how-the-quote-check-matches)).
- **Not context.** A quote can match its source and still be used in a way its author would reject.
  Ledger surfaces every quote against the inference it grounds, and accepts a benchmark you supply
  to measure detection — but does not settle aptness.
- **Not the conclusion.** Whether your argument follows is yours. The claim graph makes the
  structure explicit — what is load-bearing, what rests on one source, where two "independent"
  sources share a premise — and stops there.
- **Not in CI.** The quote check needs the sources, which are git-ignored. Locally it re-runs the
  check and re-hashes the bytes; CI attests the committed stamp — auditable attestation, not
  independent proof.

The quote check guards layer 1 only. The rest is graded confidence:
[`docs/integrity_framework.md`](docs/integrity_framework.md) lays out all five layers.

## Try it in five minutes

Needs only `python3` ≥3.10 — the demo tools are pure stdlib, no installs:

```bash
make demo                         # tour this kit (empty by design)
make demo DIR=/path/to/project    # tour any Ledger project, read-only
```

The kit ships the tool and no subject data — only small test fixtures and format samples. Point the tour at your own project, or run
[`docs/getting-started.md`](docs/getting-started.md) to build one from a single source. A project
whose sources are not on disk is attested from its committed stamps rather than re-proved, and the
tour says so.

The 0.2 releases, which carried worked cases and a browser bundle, are kept at tags `v0.2.1` and `v0.2.2`.

## Use Ledger today

Ledger is used by copying the kit: each project carries its own copy of the tools, gates and
tests. It is not yet an installable tool.

1. Copy this kit to a new folder and `git init`.
2. Activate the commit gate once: `git config core.hooksPath .githooks`.
3. Fill in `ledger.config.md` — `python3 ledger_cli.py init` interviews you and writes it (preview,
   then confirm); `skill-ledger-bootstrap` does the same in Claude Code and proves the loop on one
   real source; or edit it by hand
   ([`docs/extending.md`](docs/extending.md#1-stand-up-a-new-subject-by-hand)).
4. Write the subject's rules into the skin, arm the gates (`python3 ledger_cli.py config set
   profile strict-local`), set `skin_state: confirmed` and `project_state: configured`, then
   confirm with `python3 ledger_cli.py doctor`
   ([`docs/configuration.md`](docs/configuration.md)). Until then the gates are lenient.
5. Add sources and write. The gate refuses a citation to a quote that has not been checked.

The commands below are written `ledger <verb>`; in a plain copy run them as
`python3 ledger_cli.py <verb>`, or `pip install -e .` to put `ledger` on your path.

[`docs/getting-started.md`](docs/getting-started.md) runs these steps end to end on one real source:
configure, extract, write the ledger, stamp, cite and commit. The test suite runs the same commands.

`ledger check` is the one verb: every applicable gate, inactive ones hidden, the corpus ceiling
stated once, exactly one next action. `ledger inspect <area>` runs a single gate or view. Tests and
intake need the pip extras (`pip install -r requirements.txt`); the download toolchain is an
optional conda env (`make conda-env`).

## Configuration

One plain-Markdown file, `ledger.config.md`. The keys that matter most: `project_state`
(`pristine` or `configured` — **a configured project is strict by definition**; `ledger doctor`
enforces it), `skin_state` (`draft` until you stand behind the subject's writing rules, which reads
as `drafted` and keeps the gates lenient — a half-finished project can say so), `gated_paths`, and a
posture per gate (`off` / `warn` / `required`).
`ledger profiles strict-local` prints a coherent set to paste in. Full reference:
[`docs/configuration.md`](docs/configuration.md).

## Where to go next

| you want | read |
| --- | --- |
| your first verified source, step by step | [`docs/getting-started.md`](docs/getting-started.md) |
| to evaluate or audit it | [`DEMO.md`](DEMO.md) |
| the trust model in full | [`docs/integrity_framework.md`](docs/integrity_framework.md) |
| every config key | [`docs/configuration.md`](docs/configuration.md) |
| to extend it, or use it without Claude Code | [`docs/extending.md`](docs/extending.md) |
| the interchange format | [`spec/INTERCHANGE.md`](spec/INTERCHANGE.md) |
| how context misuse is measured | [`docs/faithfulness_eval.md`](docs/faithfulness_eval.md) |

The authoring discipline ships as [`AGENTS.md`](AGENTS.md), readable by any agent or a careful
human. Claude Code also installs it as skills; the discipline is identical either way.

## Background

Ledger began as the literature-review system for my PhD thesis, maturing when I carried that
discipline into unfamiliar territory — contributing genomics insight to a quantum-computing white
paper, well outside my field. I generalised it into this kit.

I later found Andrej Karpathy had described the same compounding-knowledge pattern in his
[*LLM Wiki*](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f). We optimised for
different things: I built around verification, where his lets the model summarise freely; his had
the flywheel mine lacked — low-friction ingest. That ingest now sits on the verification spine as
`skill-ledger-curate`: it cannot invent, and a human approves its output.

## Licence

The kit is [Apache-2.0](LICENSE). Quotations from published works stay with their authors, and
the two Sandve et al. (2013) test excerpts keep their own CC BY licence; neither is licensed by this
project. [LICENSING.md](LICENSING.md) says which files fall under which licence.
