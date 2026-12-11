# Knowledge-Work Failure Modes — the Ledger integrity framework

The lens for what Ledger **guarantees**, **assists**, and **leaves to the user**. This is the full
version of the five-layer summary in [`../DEMO.md`](../DEMO.md) §4.

## What this is for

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

Trustworthiness is not one property — knowledge work fails in several distinct ways, and a tool can
only honestly claim to address the ones it actually catches. This document is the map: the classes
of failure, ordered as a dependency chain, crossed with how strongly each can be caught. Every
claim Ledger makes about itself is scoped to a specific cell of this map.

Two axes structure it:

- **The hierarchy** — five integrity layers, foundation to delivery. Each only matters if the
  layers beneath it hold; a failure low in the stack poisons everything above it.
- **Detectability** — how strongly a failure in a layer can be caught, from a mechanical guarantee
  down to nothing at all.

**Enforcement strength is inversely
correlated with how far up the stack you go.** The most foundational failure is the most
mechanically checkable; the higher-order failures — which depend on the lower ones being right —
are progressively matters of judgement.

## The five layers (foundation → delivery)

1. **Fidelity** — does each atom faithfully represent its source? If the quotes are wrong, nothing
   above survives. This is bedrock.
2. **Completeness** — do you have the *right* atoms? No critical source missing, no biased
   selection of which sources entered the corpus.
3. **Coherence** — are the atoms correctly *related*? Connected where they should be, no silent
   contradictions, nothing stale or duplicated.
4. **Validity** — do the *conclusions* drawn over the atoms actually follow from them?
5. **Clarity** — does the reader receive the result intact?

## Detectability levels

- **Guarantee** — mechanical and deterministic; the failure cannot pass. (e.g. a quote that is not
  in its source is blocked by `verify_quotes.py`, under the
  [matching rules below](#how-the-quote-check-matches).)
- **Structural** — code catches a structural proxy but not the meaning. (e.g. an orphan wikilink
  is found; whether the missing link *should* exist is not judged.)
- **Assisted** — an LLM / semantic pass surfaces candidates; detection probability is below one and
  a human confirms. (e.g. a contradiction between two notes.)
- **Measured** — an Assisted detector's hit-rate is *quantified* on a hand-labelled benchmark, so
  the "detection probability below one" is a number with its residual, not a hope. (e.g. the
  out-of-context detection rate from `faithfulness_eval.py`; the extraction convergence from
  `repro.py`.) Measurement reports how good the assistance is; it does not upgrade it to a guarantee.
- **Judgement** — a human applies a rule inside the writing loop; no automation. (e.g. the
  bored-reader readability test.)
- **Uncovered** — nothing addresses it.

## Coverage matrix

| Layer | Representative failure modes | What Ledger does | Strength |
|---|---|---|---|
| **1. Fidelity** | fabricated quote · wrong paper fetched · quote mined out of context | `verify_quotes.py` (fabrication) · `fetch_paper.sh` `validate()` (wrong paper) · claim-ID granularity (right paper, right claim) · `faithfulness_probe.py` + `kind: faithfulness` dispute records (out-of-context) · `faithfulness_eval.py` (a measured detection rate on a benchmark) | **Guarantee** for fabrication; Structural for wrong-paper; **Measured + Assisted** for out-of-context |
| **2. Completeness** | selection bias in the corpus · missing key source · concept mentioned but never noted | `check_selection.py` (no silent empty position) · `lint_wiki.py` (uncatalogued notes) · curate semantic pass | Structural + Assisted; selection audit is a **floor against silent one-sidedness**, not a representativeness proof |
| **3. Coherence** | non-connection · contradiction between notes · stale claim · duplication | `check_structure.py` (edges resolve + grounded) · `lint_wiki.py` (orphans, dead links) · curate semantic pass | Structural (links) + Assisted (meaning) |
| **4. Validity** | unsupported inference · cherry-picking within the corpus · misweighting consensus vs fringe | `analyze_graph.py` (load-bearing claims, dependency closure, double-counts — read-only assistance) · assessment records (crux, calibration, correlated-with) · bored-reader discipline | **Judgement, with assistance — the frontier** |
| **5. Clarity** | opacity (reader can't follow on first pass) · undefined jargon | bored-reader test (G0) · skin rule: define on first use | Judgement, enforced in the loop |

## What the matrix exposes

- **One hard guarantee exists, at the bottom layer.** Even there it covers only
  *fabrication*. A correctly quoted strawman that the source then demolishes passes the gate
  cleanly — the words are real, the use is not. That is the honest ceiling of "no fabricated
  citations": it certifies the words were said, not that they were used faithfully. Claim
  addressing narrows this (a citation token names one declared, quoted claim, so it cannot point at
  a paper for a claim it has no quote for); the **adversarial-faithfulness mechanism** narrows it
  further — `faithfulness_probe.py` walks every inference and a reviewer files a sealed,
  quote-pinned `faithfulness` **dispute** where the grounding quote does not warrant the inference,
  so out-of-context use moves from Uncovered to **Assisted**. `faithfulness_eval.py` then takes one
  step further — it *measures* how reliably a blind detector catches out-of-context misuse on a
  class-balanced labelled benchmark the user supplies (a confusion matrix + recall/specificity), moving the seam
  to **Measured + Assisted** (see [`faithfulness_eval.md`](faithfulness_eval.md)). None of this
  proves the prose's *interpretation* is faithful — faithful use stays judgement (the dispute is a
  recorded challenge, the rate is a detector's hit-rate on the benchmark it was given, neither is a
  verdict). The ceiling is lowered and can be quantified, not removed.
- **The wrong-paper check is a proxy.** When a DOI is given, `fetch_paper.sh` accepts a download
  that contains the DOI anywhere, so a paper citing the target, with the DOI in its reference list,
  is saved as the target. Without a DOI it requires the title's words and, with `--author`, three
  mentions of the surname. A quote taken from the wrong paper is then checked against that paper
  and can pass. Check the saved file's title page before quoting it.
- **The two most damaging failures are nearly uncovered.** Selection bias (layer 2) and unsupported
  inference (layer 4) are worse than a fabricated quote because they are *invisible*: every
  individual citation checks out, yet the corpus is skewed or the conclusion does not follow. For
  serious research these are where the real risk lives. Ledger's answers here are a *floor*
  (selection audit) and *assistance* (`analyze_graph.py`), not guarantees.
- **Ledger over-invests at the two ends and is building out the middle-top.** Fidelity has a
  guarantee; Clarity has an enforced discipline; Coherence is now structurally checked (the claim
  graph) plus assisted; Validity is the active frontier (assessment records + read-only analysis).

## What this means for design and naming

- **The standalone tool is layer 1.** Unbundling the gate isolates the one cell that is a guarantee. Its narrow claim is
  *no fabricated citations*, with the out-of-context caveat. The shared coverage
  checker (`tools/check_citations.py`) runs that gate at all three enforcement points; the quote
  check (`verify_quotes.py`) is digit-strict; numeric citation styles are detected-and-warned, not
  silently passed.
- **The wiki and curation machinery are Ledger's layer 2–3 instruments**, and the authoring
  discipline is its layer 5 instrument. They are separate, weaker instruments aimed at separate,
  harder failures — aids, not guarantees.
- **The frontier is layer 4 (Validity).** Almost no tool checks whether a conclusion follows from
  its cited evidence, and it is the failure that matters most. Any move to make Ledger more than a
  fidelity guarantee aims here — accepting that the result is an *assisted* check, not a guarantee.

## What Ledger claims

Against the map:

- **Guarantees:** no claim reaches gated, authored prose carrying a quotation that the quote check
  did not find in a primary source on disk (layer 1, fabrication), under the
  [matching rules below](#how-the-quote-check-matches). `gated_paths` declares that scope;
  archived third-party material, such as a captured model transcript, is not gated.
- **Assists:** surfacing missing notes, broken or absent connections, contradictions, and stale
  claims for a human to confirm (layers 2–3); the adversarial-faithfulness worklist + dispute
  records for out-of-context use (layer 1, context); read-only validity analysis (layer 4);
  enforcing readability and definition discipline in the writing loop (layer 5).
- **Leaves to the user:** whether the corpus is representative (layer 2, selection bias); the final
  call on whether a quotation is used in keeping with the source's actual position (layer 1,
  context — now adversarially assisted, not settled); and whether the conclusions are warranted by
  the evidence assembled (layer 4).

Only layer-1 fabrication is mechanically prevented. The rest is graded confidence.

## How the quote check matches

`literature/verify_quotes.py` compares each quote in a ledger with the text extracted from its
source. A quote line is a blockquote that opens with a double quotation mark; any other blockquote
line is an editorial note and is not checked. A quote is split at each ellipsis into passages, and
each passage is checked on its own.

- **Extracts.** An HTML source is laid out as a browser shows it: inline markup joins with no
  space (`1<b>25</b>` reads `125`), while blocks, table cells, list items and line breaks each
  start a new line. Superscripts and subscripts stand apart as separate text (`10<sup>3</sup>`
  reads `10 3`). A PDF extract is the text the PDF parser returns. An extract made by an older
  extractor version is not checked: its ledger fails until `extract_text.py` makes the extract
  again from the source.
- **Normalised comparison.** Both sides are lower-cased, typographic ligatures are expanded (ﬁ →
  fi), and everything except letters and digits is removed. A passage therefore passes if its
  letters and digits occur, in order and unbroken, in the source. Case, spacing and punctuation
  may differ from the source, except the marks that touch a number.
- **Numbers.** A passage that holds a numeral (an ASCII digit, or a numeral glyph such as `²`, `½`
  or `٢`) is found by the normalised comparison and then checked in the extract's own text at that
  place. Each place it occurs is tried in turn, and it passes at the first where all of these hold:
  - *Whole numbers.* The passage's numbers and the source's numbers there pair one to one and are
    equal. A number includes its decimal part, its thousands groups (joined by a comma, or by a
    no-break, thin or narrow no-break space) and its exponent. So `70` does not match inside `170`,
    `70.5` or `.5`, `1.25` is not `125`, and `1,25` is not `1.25`. The case of the exponent marker
    is ignored, and any minus-like dash in an exponent counts as a minus (`1E−3` equals `1e-3`). A
    numeral glyph compares as written, so `½` is not `12` and `3٢` is not `3`. A glyph that
    normalisation removes (`٢`) at a passage's start or end is paired with the source's numeral
    touching the place found, with nothing but punctuation and spacing between, so
    `consisted of ٢` matches itself and `consisted of, ٢`, but not `consisted of ٣`,
    `consisted of ٢٣` or `consisted of α ٢`.
  - *Marks beside a number.* Between each number and the letter or digit before it, and between
    it and the one after it, the marks from this set must agree:
    `- + ± ∓ < > ≤ ≥ = ≠ ≈ ∼ ~ % ‰ ‱ / ∕ × ÷ · ^`. The whole stretch is read, across spaces,
    brackets and line breaks, except that when a passage ends with the marks after its last number,
    the source's stretch there ends at a line break. Because spacing is removed before `<=` is
    read as `≤`, a `<` and `=` on separate lines also read as `≤`. The hyphen-minus,
    hyphen, non-breaking hyphen, figure dash, en dash and minus sign all count as a minus, and
    `>=`, `<=` and `!=` count as `≥`, `≤` and `≠`. So `12` does not match `−12` or `≥12`, `p<0.05`
    does not match `p>0.05`, `> − 12` does not match `< − 12`, and `1.2%` does not match `1.2‰`.
    Any other punctuation in the stretch (brackets, quotation marks, primes, commas, full stops,
    colons) is not compared, so `12 patients` matches `(12 patients)` and `12″` matches `12"`. A
    passage that ends at a number need not quote what follows it: `70` matches `70%`.
    Two exceptions apply, one at each end. After the passage's last number, a prose dash ends
    the stretch: a hyphen-minus, hyphen or en dash with whitespace before it and whitespace (or
    the passage's end) after it, where the last character before that whitespace ends an operand
    (a letter, a digit, or one of `% ‰ ‱ ) ] } . , ;`). So `70%` matches before
    `70% – 12 withdrew`. After `=`, a comparator or another mark the same dash is a sign, and a
    minus sign never ends the stretch. Before the passage's first number a dash is always a
    sign, whatever precedes it: `12 points` does not match `was - 12 points`,
    `Change from baseline` followed on the next line by `- 12 points`, or `−12, - 8 points` (for
    `8 points`), and `- 12 points` does not match `12 points`. A spaced en dash in prose position
    (whitespace before it, possibly a line break, after an operand end as above) is still read as
    prose punctuation, so a passage must copy the en dash rather than replace it with a minus
    sign: `– 12 patients` matches `the study – 12 patients`, and `−12 patients` does not. The
    en dash's own spacing is not compared (`–12` also matches), and the check counts copied en
    dashes rather than their order among other signs.
    And when
    the passage starts at its first number, or only signs and spaces come before it, an `=` in the
    source's stretch is not compared unless the passage quotes one: `0.03 in the treated group`
    matches `p = 0.03 in the treated group` and `−12 points` matches `x = −12 points`, while
    `12 points` from `x = −12 points` and `0.03` from `p < 0.03`, `p ≤ 0.03` or `p ≈ 0.03` fail.
  - *Between two numbers.* When no letter separates two numbers, the text between them must be the
    same in the passage and the source, ignoring whitespace and counting every minus-like dash as
    a minus: `1/2` does not match `1 2`, `1:2` does not match `1 2`, `3 × 10` does not match
    `3 ÷ 10`, and `10-20` matches `10–20`.
  - *At the passage's edges.* A number at either end of the passage must not be carried on in the
    source by a joining mark (`- + ± ∓ / ∕ × ÷ · ^`) and a further number on the same line. So `1`
    from `1/2`, `10` from `10–20`, and `70` or `70%` from `70% ± 2%` fail, while `70` from
    `70%, 12 withdrew` and `2020` from `2020. 12 patients` pass. At the end, a joining mark the
    passage quotes still counts, so `1/` from `1/2` and `70 ±` from `70 ± 2` fail. A prose dash,
    as defined above, joins nothing and ends the search, so `70%` before
    `70% – +12 percentage points` passes; the minus sign always joins, so `70%` before
    `70% − 12` fails. At the start, the source is searched back for a continuation only when no mark
    from the set above comes before the passage's first number, so a passage that opens with a
    sign or a joining mark (`−.5` from `10 −.5`, `/2 of the patients` from
    `1/2 of the patients`) is not checked against the number before it.

  A passage with a numeral fails when the extract's own text is not available, and it never reaches
  the fallbacks below. A passage whose numerals all disappear under normalisation (`٢`, `٢/٣`) is
  searched for as written, with no numeral touching either end, and is at best `SKIP`.
- **Fallbacks for passages without numerals.** If the normalised comparison fails, the passage may
  still pass on letters alone (`PASS*`), or with mathematical notation removed when the extractor
  has dropped it (`PASS~`). Each fallback is recorded as such in the run output.
- **Short passages.** A passage of fewer than 25 letters and digits must be found, but it is not
  counted as verified, because a short string can occur by chance (`SKIP`). Every quote needs at
  least one verified passage, and a ledger with no quotes fails.

What it does not check:

- **Order across an ellipsis.** The passages of one quote are each checked on their own, so they
  need not appear in that order in the source, and a short numeric passage can match somewhere
  other than where the quote's context places it. Each quote still needs at least one verified
  passage.
- **What PDF extraction loses.** A PDF parser can drop a sign or a decimal point, put spaces
  around a decimal separator (`70 . 5` reads as two numbers), or wrap a unit or a continuation
  onto the next line. Any of these can make a faithful passage fail or let a clipped value match.
- **Digit grouping by ordinary spaces.** `1 250` written with an ordinary space reads as two
  numbers. Locale-specific separators outside the grammar above can also change the verdict.
- **Compact lists.** `2,3` reads as one number, so it does not match `2, 3`.
- **Signs the check cannot read.** Accounting negatives such as `(12)`, signs written in words,
  and prose or bullet dashes may not be read as the source means them.
- **A clipped ratio, time or spaced range.** A passage can stop at the first number of a ratio or
  time (`1` from `1:2`), or at the first end of a range written with spaced dashes (`10` from
  `10 – 20`).
- **A passage that starts after a prose dash.** A dash before a passage's first number is read as
  its sign, so `12 withdrew` from `70% – 12 withdrew` fails although it is faithful. Start the
  passage at the words or number before the dash (`70% – 12 withdrew`).
- **A spaced hyphen before a number.** PDF extracts often print a minus sign as a hyphen with a
  space after it, so a spaced hyphen before a number is read as a minus sign wherever it stands.
  Where it is in fact prose punctuation (`the study - 12 patients`), a passage that writes the
  number as negative (`−12 patients`) still matches. A spaced en dash after a word is read as
  prose and must be copied.
- **Em dashes and horizontal bars.** These are not read as minus signs. Between two numbers they
  are compared as written, so a passage that copies one matches a source that has it.
- **Superscripts and subscripts.** In an HTML extract these become separate text, so an exponent
  and a subscript read alike (`10 3`), and a digit that a browser copy glues to the number before
  it (`103` for `10<sup>3</sup>`) must be quoted as a separate number.
- **Numbers a PDF's text layer flattens.** A PDF extract often loses the layout of a printed
  number: an exponent or subscript joins the digits before it (`2⁵³` reads `253`, `κ²` reads
  `κ2`), and a stacked fraction can come out as other characters (`1/2` reads `1 =2`). A quote
  that copies the printed form then fails, since `2⁵³` is not `253`. Quote such a number as the
  extract reads it, or leave it out with an ellipsis and give the printed form in the claim's
  Location line.
- **Layout outside the extract.** Display set by CSS, and the whitespace inside PDF units, can
  differ from the extracted text. Unit checks on coarse PDF manifests remain advisory.
- **Numeral glyphs.** These compare as written. A passage found only as glyphs is `SKIP`, and its
  sign or fraction context is not checked (`٢` is found in `−٢` and in `٢/٣`).
- **Punctuation between letters.** Only marks that touch a number are compared, so `3 m/s` and
  `3 m·s` match.
