# Getting started — your first verified source

This page takes a fresh clone to a configured project with one source verified, stamped, cited in
gated prose and committed through the gate. Every command below runs as written: the kit's
maintainer suite executes this page's command block in a clean copy of the kit and then tampers
with the result (`dev/tests/test_onboarding_walkthrough.py`), so a step that stops working fails
the build.

The example source is an excerpt of Sandve et al. (2013), *Ten Simple Rules for Reproducible
Computational Research* (PLOS Computational Biology, CC BY 4.0), shipped at
`tests/fixtures/walkthrough/sandve_2013.html`. For your own subject, change `SOURCE`, the key
`sandve_2013`, the ledger and the note; the commands stay the same. A key is the first author's
surname and the year in lower case, and it names both the ledger
(`literature/verified_claims/sandve_2013.md`) and every citation of it (`[@sandve_2013:…]`); the
naming rules are in `literature/verified_claims/TEMPLATE.md`.

## Before you start

- `python3` 3.10 or newer, and git.
- The intake libraries the extractor needs: `pip install -r requirements.txt`, or `make venv` and
  then `source .venv/bin/activate`, so that `python3` below is the environment that has them.
- A git identity for the final commit. The stamp's run record also stores `git config user.email`,
  so set it to the address you are content to publish (a GitHub noreply address works):
  `git config --global user.name "Your Name"` and `git config --global user.email you@example.org`.
- A fresh clone to work in:

  ```bash
  git clone https://github.com/Vasquomw21/ledger my_project
  cd my_project
  ```

## The walkthrough

Paste this at the root of the fresh clone. It runs in a subshell that stops at the first failing
step without closing your terminal. Its first step refuses to start, before writing anything, if the
clone has uncommitted changes, is already configured, or has no git identity, so running it a second
time changes nothing. Its last step commits only the files it wrote.

<!-- walkthrough:begin -->
```bash
(
set -euo pipefail
set -o noclobber

# 0. Preflight: stop before any write unless this is a clean, unconfigured clone.
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' \
  || { echo "walkthrough: python3 must be 3.10 or newer" >&2; exit 1; }
python3 -c 'import bs4, lxml, pypdf' 2>/dev/null \
  || { echo "walkthrough: install the intake libraries (pip install -r requirements.txt)" >&2; exit 1; }
[ -z "$(git status --porcelain)" ] \
  || { echo "walkthrough: the checkout has uncommitted changes; use a fresh clone" >&2; exit 1; }
grep -Eq '^project_state:[[:space:]]*pristine' ledger.config.md \
  || { echo "walkthrough: this project is already configured; use a fresh clone" >&2; exit 1; }
git var GIT_AUTHOR_IDENT >/dev/null 2>&1 \
  || { echo "walkthrough: set git user.name and user.email first" >&2; exit 1; }

# 1. Activate the commit gate for this clone.
git config core.hooksPath .githooks

# 2. Describe the subject. init previews what it will write, then writes each file once.
python3 ledger_cli.py init --yes \
  --set project_name=repro_methods \
  --set deliverable=report \
  --set source_of_truth=markdown+quartz \
  --set "the_reader=a methods reviewer new to the field" \
  --set "source_types=peer-reviewed papers" \
  --rule "Name the tool and version behind every reported result."

# 3. Arm the strict gate postures.
python3 ledger_cli.py config set profile strict-local --yes

# 4. Declare the project configured and its writing rules confirmed. No tool writes these
#    two values for you: they are your statement that the setup is finished. Editing the two
#    lines in ledger.config.md by hand does the same as this snippet.
python3 - <<'PY'
import os
import re
from pathlib import Path

config = Path("ledger.config.md")
text = config.read_text(encoding="utf-8")
text = re.sub(r"(?m)^project_state:(\s*)pristine\b", r"project_state:\1configured", text)
text = re.sub(r"(?m)^skin_state:(\s*)\S.*$", r"skin_state:\1confirmed", text)
staged = config.with_name(config.name + ".declare")
staged.write_text(text, encoding="utf-8")
os.replace(staged, config)
PY
python3 ledger_cli.py doctor

# 5. Put the source in literature/ under its key, and build the text layer the quotes are
#    checked against. Raw sources and extracts are git-ignored; only the ledger is committed.
SOURCE=tests/fixtures/walkthrough/sandve_2013.html
cp -n "$SOURCE" literature/sandve_2013.html
python3 literature/extract_text.py sandve_2013

# 6. Write the ledger: who the source is, and the exact words you will rely on.
cat > literature/verified_claims/sandve_2013.md <<'MD'
---
paper: "Sandve et al. (2013)"
title: "Ten Simple Rules for Reproducible Computational Research"
doi: "10.1371/journal.pcbi.1003285"
pmcid: "PMC3812051"
url: "https://doi.org/10.1371/journal.pcbi.1003285"
source_version: "published"
file: "literature/sandve_2013.html"
retrieved: "20261126"
verified_by: "walkthrough"
---

# Verified Claims — Sandve et al. (2013)

## Claim 1: prefer programs to manual data manipulation

> "Whenever possible, rely on the execution of programs instead of manual procedures to modify data."

**ID:** prefer-programs
**Location:** Rule 2 (Avoid Manual Data Manipulation Steps)
MD

# 7. Check the quote against the extract and stamp the result into the ledger: the hashes of
#    the source, the extract and the quotes, and the verdict.
python3 literature/verify_quotes.py --stamp

# 8. Cite the claim in gated prose, and catalogue the note in the crosswalk.
cat > content/concept_notes/manual_steps.md <<'MD'
# Manual steps

Sandve and colleagues advise changing data with programs rather than by hand, wherever possible
[@sandve_2013:prefer-programs].
MD
printf '| [[manual_steps]] | — | sandve_2013 | Rule 2 | draft |\n' >> content/crosswalk.md

# 9. Run every gate, then commit: the pre-commit hook runs the same gates again.
python3 ledger_cli.py check
git add ledger.config.md content literature/verified_claims
git commit -q -m "First verified source"
)
```
<!-- walkthrough:end -->

`ledger check` should end with `nothing blocking`, its quote check `ok` and the corpus `present`.
If `ledger` is installed (`pip install -e .`), `ledger check` and `python3 ledger_cli.py check`
are the same command.

## What the gates now catch

Each row is a change the test makes to the finished project, and what `ledger check` then reports.

| You change | `ledger check` reports | Exit |
| --- | --- | --- |
| a word inside the quote in the ledger | the quote check fails: the span is not in the extract | 1 |
| the extracted text | provenance fails; `--verbose` shows `extract_sha256 stale` | 1 |
| the raw source file | provenance fails; `--verbose` shows `source_sha256 stale` | 1 |
| the raw source file is moved away | nothing blocking, and a ceiling naming the ledger as checked against the extract only: the source bytes were not re-hashed | 0 |
| the raw source and its extract are both moved away | the quote check is `unavail`, the provenance stamps `ok`, and the summary reads `unproved: quote check` | 1 |

The fourth row is the boundary of a local check: with the extract present and the raw file absent,
the quotes are still checked, but against text whose origin can no longer be re-hashed here.

The last row is what a fresh clone of someone else's project looks like, since raw sources are
never committed: the committed stamps are attested, and the quotes cannot be re-checked until the
sources are fetched again with `literature/fetch_paper.sh` and extracted. A configured project
treats that as blocking, because a green tick there would cover quotes nobody re-checked.

## Next

- [`docs/configuration.md`](configuration.md) — every key in `ledger.config.md`.
- [`docs/extending.md`](extending.md) — the kernel/skin seam, and fetching sources with the download
  ladder (`literature/fetch_paper.sh`).
- [`DEMO.md`](../DEMO.md) — the read-only tour and the trust boundary in full.
