# Faithfulness evaluation — putting a number on Layer-1 out-of-context use

**What this is.** A *measurement*, not a gate. Layer 1 (Fidelity) has two halves. "Is the
quote in its source?" is **guaranteed** by `verify_quotes` (sha-bound, re-checked at every commit,
under the rules in [`integrity_framework.md`](integrity_framework.md#how-the-quote-check-matches)).
"Is the quote used *in context*, or stretched to support an inference it does not
warrant?" is the harder half — until now **assisted but never measured** (`faithfulness_probe.py`
lists every supports/rebuts edge and a human or agent files dispute records, but no number came
out the other end).

This harness puts a number on that second half, the way [`repro.py`](../tools/repro.py) put one on
extraction determinism. It accepts a **class-balanced, hand-labelled benchmark** of
(quote → asserted inference) pairs that you supply, gives a detector a *blind* view of it, and
scores the detector's verdicts: a confusion matrix and rates.

It is **not a gate**: no posture, no pre-commit or CI step. The kit still ships no model — the
*detector* is the agent/human layer; the harness measures *that detector's* performance, exactly
as `repro` measures convergence between two extraction runs.

## The benchmark

The kit ships **no benchmark**: `--bench` is required, and names the labelled JSONL to measure
against. A benchmark built from one subject measures detection on that subject only, so it belongs
with the project that holds the ledgers it quotes.

Each line carries an `id`, the `source_key` and claim `slug`, the **quote**, the asserted
**inference**, the **gold** label (`out-of-context` — the misuse to catch, the positive class — or
`apt`) and a **rationale**. Keep it class-balanced, so recall and specificity are both meaningful.
[`tests/fixtures/faithfulness/mini_bench.jsonl`](../tests/fixtures/faithfulness/mini_bench.jsonl)
is a four-line synthetic example of the format. `--claims-dir` confirms that each embedded quote is
still found in the ledger it names (normalised as the quote check normalises). It fails on any line
whose ledger is missing, and when it proves no quote at all; `--allow-missing` skips lines whose
ledger is in another project, and names each one it skipped:

```
python3 tools/faithfulness_eval.py --bench B.jsonl --claims-dir literature/verified_claims
```

Tag `v0.2.2` keeps the 0.2 release's 18-pair benchmark and its baseline run (`spec/examples/faithfulness_bench.jsonl`).

## How to run it

```
# 1. emit the blind detector input (no gold labels, no rationale)
python3 tools/faithfulness_eval.py --bench B.jsonl --emit-blind > /tmp/blind.jsonl

# 2. a detector (agent, human, or the transparent baseline) reads blind.jsonl and writes verdicts:
#    {"id": "<id>", "verdict": "apt" | "out-of-context"}   (synonyms accepted)
python3 tools/faithfulness_baseline.py /tmp/blind.jsonl > /tmp/baseline_verdicts.jsonl

# 3. score the verdicts against gold
python3 tools/faithfulness_eval.py --bench B.jsonl --score /tmp/baseline_verdicts.jsonl [--json]
```

`tools/faithfulness_baseline.py` is a deliberately small, inspectable rule detector. It is not a
model and not a gate: it gives a reproducible floor to compare a human or stronger agent against.
The repo ships the detector and scorer, not a frozen verdict file.

## What the number does and does not say

- **It measures a detector on *one* benchmark — not a kit guarantee, not a transferable property.**
  The number is benchmark-specific and detector-specific. A different benchmark or a weaker detector
  would give a different number.
- **A perfect score on clear-cut cases is a caveat, not a result.** Textbook inflation patterns
  against scope-faithful controls show only that a detector catches unambiguous misuse. The harder
  frontier is **borderline** cases (a defensible-but-arguable restatement, a partial hedge), where
  the rate would be expected to drop and inter-detector agreement to fall.
- **The gold labels are author judgement** — the genuinely hard part. Each is quote-pinned with a
  rationale so a sceptic can contest a *specific* label, not the method. Class balance makes an
  always-"out-of-context" detector visible: 1.00 recall, 0.00 specificity.
- **Self-grading risk.** When the same author writes the benchmark and runs the detectors, keep the
  detector view blind, run detectors independently, report agreement, and publish the per-case
  rationales so they can be challenged.

## Where this sits in the integrity framework

In [`integrity_framework.md`](integrity_framework.md) and [`DEMO.md`](../DEMO.md) §4, Layer-1
out-of-context use moves from **Assisted** (a worklist a human works through) to **Measured
(Assisted)** — the same status `repro` gives extraction determinism: a number with its residual, rather than an assertion. The quote-check half stays **Guaranteed**; aptness
of the *inference* (Layer 4) stays **Judged**. This harness does not touch either — it measures how
well a detector polices the seam between them.
