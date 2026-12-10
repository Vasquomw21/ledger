# Changelog

## Unreleased

### Fixed

- `literature/fetch_paper.sh` accepted a paper that did not contain the `--author` surname at
  all: the zero count broke the comparison, and the check passed. Such a paper is now rejected.
- `literature/fetch_paper.sh` replaced an existing file at `--out`. It now exits 1 before any
  request when that file exists, and refuses to save over one that appears during the run.
  To fetch a source again, move the held copy aside first.

### Documentation

- A PDF's text layer can flatten a printed exponent, subscript or fraction (`2⁵³` reads `253`),
  and the quote check then refuses a quote that copies the printed form. Quote such a number as
  the extract reads it, or leave it out with an ellipsis; see `docs/integrity_framework.md`,
  "Numbers a PDF's text layer flattens".

## 0.3.0

Ledger now ships the tool and no subject data. You apply it to your own sources; the kit carries
no worked cases, no benchmark and no website, only small test fixtures and format samples. It is still used by copying the kit, so each project carries
its own copy of the tools, gates and tests; an installable tool is planned. The 0.2 material stays
in git: tag `v0.2.1` is the 0.2.1 tree and tag `v0.2.2` the tree behind the archived browser bundle.

### Changed

- A cite in gated prose fails when the claim it names carries no quotation, and a line Markdown
  renders as code (a fenced or indented example) never counts as a quotation, field or heading.
  A ledger may not contain a code fence or raw HTML at all (a top-level `<!-- -->` comment is
  allowed and ignored): the quote check fails it, and a citation into it fails.
- A ledger's `file:` must be a plain project path, written with `/`, to a `.pdf`, `.html`,
  `.htm` or `.xml` source outside `literature/extracted/` and `literature/verified_claims/`,
  with no `<` or `>` (an unfilled template value is never read as unset). The citation gate,
  the provenance check, the Audit Dashboard and the Audit Pack refuse a binding that breaks
  this, with or without the corpus. Where the source is on disk, in the project or in a
  pack, no part of its path may be a link and it may not be a file under either folder by
  another name; otherwise the quote check fails the ledger and the citation gate refuses
  its citations, naming the binding.
  A `REGISTER.tsv` row stands in for a missing `file:` only under the same rule, and
  `extract_text.py` extracts the file the ledger binds. `skin_rules_file` and
  `attestation_signers` must be plain paths inside the project.
- `--stamp` extracts each source again and refuses to stamp a ledger whose extract differs from
  that result, so an extract edited before stamping can no longer be bound to the source.
- **Breaking: numbers in quotes are checked as whole tokens.** A quote passage that holds a
  numeral is checked in the extract's own text wherever its normalised form occurs: each number
  must be whole and equal to the source's (`70` no longer matches `7.0`, and `1.25` no longer
  matches `125`); the marks from a fixed set (minus, plus, `±`, `∓`, comparators, `%`, `‰`,
  `‱`, `/`, `×`, `÷`, `·`, `^`) between it and the neighbouring letter or digit must agree, across
  spaces and brackets (`12` against `−12`, `p<0.05` against `p>0.05`, `> − 12` against `< − 12`
  and `1.2%` against `1.2‰` now fail), while other punctuation, such as brackets, quotation marks
  and primes, is not compared; after a passage's last number a prose dash (a spaced hyphen or
  en dash after a word, a number or a closing mark such as `%` or `)`) ends that stretch and
  the search for a continuation, while the same dash after `=` or a comparator is a sign; before
  a passage's first number a dash is always a sign (`12` from `was - 12` fails, and so does the
  faithful `12 withdrew` from `70% – 12 withdrew`), and a spaced en dash after a word must be
  copied, not replaced with a minus sign (`−12` from `study – 12` fails); an `=` before a
  passage that starts at its
  value is not compared
  (`0.03` from `p = 0.03` passes, from `p < 0.03` fails); the marks between two numbers must
  agree (`1/2` against `1 2` fails); and a number at either end of a passage must not be carried
  on, on the same line, by a joining mark and a further number (`1` and `2` from `1/2` fail),
  counting at the end a mark the passage itself quotes (`1/` from `1/2` and `70 ±` from `70 ± 2`
  fail); at the start this is checked only when no compared mark comes before the first number,
  so `/2` from `1/2` is not caught. A wrapped line hides
  such a continuation. A passage with a numeral now fails if the caller gives no
  raw extract, and a passage made only of numeral glyphs is at best `SKIP`. A quote with no
  numeral gets the verdict it got before. The unit check applies the same rules through the new
  `verify_quotes.quote_in_text`. The limits are listed in `docs/integrity_framework.md`
  § "How the quote check matches".
- **HTML extraction lays text out as a browser does.** Inline markup joins with no space
  (`1<b>25</b>` reads `125`), blocks, table cells, list items and line breaks each start a new
  line, superscripts and subscripts stand apart (`10<sup>3</sup>` reads `10 3`), and no-break,
  thin and narrow no-break spaces are kept. The extract's bytes may change, and so may an HTML
  unit's text. The extract's sidecar records `extractor_version`, and an HTML unit manifest
  records `render_version`; an extract or manifest without the current value is not checked.
  PDF extraction is unchanged apart from the sidecar line.
- Stamps now carry verifier version 4, and the provenance check fails any earlier stamp. To
  upgrade a project: run `literature/extract_text.py` for every source, run
  `literature/verify_quotes.py --stamp` and read any new `FAIL` before committing, run
  `tools/enumerate_units.py` again for each HTML source that has a unit manifest, and re-sign the
  run records with `tools/sign_records.py` where `attestation` is on. A copy of a project without
  its sources cannot restamp until the sources are restored.
- A run record must agree with its stamp on every field it mirrors (hashes, verdict, date,
  version), and a version must be a whole number.
- Two claims declaring the same `**ID:**` make that ID name no claim: a cite to it fails.
- An audit pack counts a source as included only if its path resolves inside the pack.
- **Breaking: a citation is a claim address, `[@<key>:<slug>]`.** The gate resolves the key to
  exactly `literature/verified_claims/<key>.md` and the slug to a claim declaring that
  `**ID:**`, which must carry a quotation the quote check can assert (a span of at least 25
  letters and digits); a positional `c1` names no claim unless a claim declares it. The source
  must be on disk at the ledger's `file:` binding, or registered under exactly that key. The
  gate checks every token in a gated file, code and comments included; `\[@` writes a literal
  opener and is never a token. Pages draw only the tokens in the prose of gated files as
  citations, and show a token in an ungated file as written; a `key:slug` mentioned in free
  text is no longer linked, and a ledger page links only its edge targets that resolve. The
  template and the built-in default now gate `content/finding.md` and `content/assessments/`
  too; neither need exist yet. A `gated_paths` entry matches whole folder names inside the
  project, case ignored, rather than any text in the path. An entry must be a plain path from
  the project root through no link; the citation scan fails on any other entry, on one that
  does not exist, and on a gated folder it cannot read, in every project state. Pre-commit
  refuses to run while any file git does not ignore differs between the working tree and
  what is staged (modified, deleted or new), or while git ignores a file under any path the
  checks read (`content/`, `literature/`, `.ledger/`, the config, the skin, the configured
  signer list and every gated entry; the local corpus, derived graph files and OS or Python
  caches excepted; a skin or signer list outside the project fails too, as does a link
  among the ledgers, manifests, records, knowledge base, gated prose or policy files), so its
  checks read the commit itself; stage everything or set changes aside before committing. In prose, a
  `[@` that opens no token fails, as does an unclosed HTML comment. Ordinary `#words` are text.
- Author–year citations are no longer checked. One that names a claim, `(Smith 2020 #slug)`,
  fails and names the token to write when exactly one ledger declares that claim (a year
  suffix such as 2020b is kept, and lettered siblings are listed); a bare `(Smith 2020)` is
  reported. Converting a project means replacing each with its token.
- The citation-coverage gate reads the same tokens, so every token must name a claim with a
  role in the argument graph when `graph_coverage` is on.
- The `claim_ids` posture is retired: no setting loosens a token. A configured project needs
  four strict postures, and `ledger_doctor` warns while a config still declares `claim_ids`.
  Tokens never read `citation_aliases`; it only helps the conversion message find the ledger for
  an author–year citation, and an alias that shadows a ledger or points nowhere still blocks.
- The Audit Dashboard and Audit Pack show a citation as its ledger's `paper:` label; in the
  pack it links to the claim on the ledger's page. A token that names no quoted claim is shown
  as its address, marked broken.
- A calibration value must be a finite number (`NaN` and infinities fail); marker syntax
  inside a quotation is the source's text, not a marker.
- A faithfulness record must name the span it contests; a record with one invalid link is
  shown contesting or upholding nothing; a declaration inside an HTML comment declares nothing.
- A dispute or review link names the exact version of the record it judged, and must share
  its subject and grounding claim; views count only valid links, and a double-count is
  reported sealed only by a record the gate accepts.
- An assessment record seals its grounding claims' text, and an edge record the relation it
  judged (`--relation`); a record made before this (`assess_version` 1) must be resealed.
  The coverage, graph export, analysis and reproducibility tools match claims as resolved and
  read only the quotes the quote check reads.
- An edge or an assessment record grounded in a claim with no quotation fails; edges are
  compared by the claims they resolve to, so two spellings of one pair cannot hide a
  contradiction; the unit gate reads only the quotes the quote check reads.
- Frontmatter never holds a claim or a quote, and an HTML entity in a quote is checked as the
  character it renders (`&amp;` as `&`).
- A claim's explicit `**ID:**` now wins over another claim's position: if Claim 2 declares
  `**ID:** c1`, `#c1` names Claim 2. A sealed assessment addressed through such a collision reads
  stale; check which claim its subject means before resealing it.
- A ledger is a file named `<key>.md`, the key in lower case letters, digits, `_` and `-`
  (`smith_2020.md`); the template states the convention. Every tool lists and opens ledgers
  through this one rule, and `ledger_doctor` warns about a file in `verified_claims/` that
  breaks it.
- Two ledgers that name the same DOI (a `doi.org` URL counts as its DOI), PMCID (so does a PMC
  article URL), arXiv identifier (from an arXiv abstract or PDF URL, or an arXiv DOI;
  all versions of a preprint are one document, as arXiv's one DOI for them says), URL or source file, or were stamped from the same source bytes, block every
  commit, naming both: one document is ledgered once. Two ledgers sharing only a URL are not
  one document when they name different DOIs or different PMCIDs (chapters of one book at
  one address), a source file on disk is compared as the file system
  identifies it, a ledger with no `file:` counts as naming the source chosen for it, and an
  unfilled template value counts as nothing.
- With no `file:`, a ledger's source is the file its `REGISTER.tsv` rows name, or else the one
  file in `literature/` named for its key; rows naming different files, or several such files,
  are refused until `file:` names one. The extractor, the quote check and the citation gate
  all choose it this way.
- The quote check confirms an extract against its source: the extractor records the hashes of
  the source and of the extract it wrote, and where they no longer match, the source is
  extracted again and any difference fails. A stamp records the hashes of exactly the
  extract, source and ledger it checked: its verdict and stamped hash come from one read of
  the extract, and it refuses if the source
  or the ledger changed during the run, so a later change to any of them reads as stale.
  `extract_text.py` exits 1 when it extracts fewer sources than asked, and `--stamp` exits 1
  when it cannot stamp a ledger, or, under `provenance: required`, when its source identity
  is incomplete.
- Known limit: a file changed by another program while one `--stamp` run is in progress, and
  restored or re-pointed before the run ends, can be stamped inconsistently; the next check of
  that ledger reports the mismatch.

### Removed

- All worked cases (`cases/`), the 18-pair faithfulness benchmark and its baseline run, the bundle
  builder with its corpus inventory and guide, and the historical roadmap (`docs/roadmap/`), all
  kept at tag `v0.2.2`; and the website sources (`site/`), last present at `fa4732c`, the commit
  before 0.3.0 on `main`.
- The machinery that kept vendored cases in step with the kit: `dev/regen_cases.py`,
  `dev/verify_staged.py` and the `cases-match-kernel` CI job.
- `ledger faithfulness-eval` no longer has a default benchmark: `--bench` is required.
- `content/baseline_comparison.md` is no longer a special file. The `synthesis_claims` gate stops
  scanning it, and the wiki lint stops treating it as an entry point, so an unlinked copy now reads
  as an orphan note. To keep its claims under the synthesis gate, move them into
  `content/finding.md` (or `content/assessments/*.md`); otherwise link the note from another page.
- The worked example in `content/_ledger/skin_rules.md`. `ledger init` still removes a worked
  example from a skin copied from an earlier kit.

### Changed

- The dashboard and pack builders have new names, and the old ones are gone:
  `tools/judge_dashboard.py` → `tools/dashboard.py` (the *Audit Dashboard*) and
  `tools/build_judge_pack.py` → `tools/build_audit_pack.py` (the *Audit Pack*). `ledger dashboard`
  and `ledger pack` run them.
- The `submission` profile is now `release`, with the same postures. Use `release` in
  `ledger profiles`, `ledger config diff profile` and `ledger config set profile`; `submission` is
  no longer accepted.
- `ledger dashboard`, `ledger pack` and `ledger audit-pack` always run the installed kit's builder
  on the named project (a DIR, or the project containing the current directory), so a project on
  an older kernel renders with the current builder.
- A project the kit's doctor diagnoses as broken now blocks `ledger check` even when the
  project's own kernel has no doctor.
- `spec/examples/` are built by the kit's own emitters from a small synthetic project.
- `faithfulness-eval --claims-dir` fails when a benchmark line's ledger is missing or when it
  re-proves no quote at all; `--allow-missing` skips lines whose ledger is in another project and
  names each one.
- `ledger pack` (and `tools/build_audit_pack.py`) exits 1 and names any file in `--out` that the
  build did not write, such as a page left by an older pack; the sources the ledgers name are
  allowed. The pack README names the project by its configured `project_name`.
- `ledger dashboard DIR --repo-root OTHER` is refused when the two name different projects.

### Added

- `docs/getting-started.md`: one source taken from a fresh clone to a stamped, cited, committed
  ledger. It refuses to start in a dirty, already configured or identity-less clone. The
  maintainer suite runs its commands verbatim, then tampers with the quote, the extract and the raw
  source, and removes the sources altogether, and checks that each change is caught.
- A ledger whose extract is present but whose raw source is absent, or not named, is now reported
  as checked against the extract only, by `literature/verify_quotes.py` and, when the quote check
  ran, in `ledger check`'s ceiling.
- `dev/tests/`, the maintainer suite, run only when named (`pytest dev/tests`) and in CI only on
  the upstream repository: release wording and tracked paths, personal identifiers, the
  getting-started walkthrough, and the starter config. `pytest` alone runs the suite every project
  carries.
