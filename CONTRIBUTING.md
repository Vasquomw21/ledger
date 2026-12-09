# Contributing to Ledger

Issues and pull requests are welcome.

## What your contribution is licensed under

You keep the copyright in your contribution. By submitting it, you license it under the same
terms as the files it changes, and confirm that you have the right to do so. Code, schemas, tests and
documentation are Apache-2.0.
[LICENSING.md](LICENSING.md) sets out exactly which files fall under which licence.

Do not add material you have no right to license. Attribute every quotation from a published work
to its source, as the verified-claims files do.

## Checks

Before opening a pull request, run `make test` (after `make venv`) and the maintainer suite,
`python -m pytest dev/tests`, and activate the commit gate once per clone with
`git config core.hooksPath .githooks`. The pre-commit hook runs the gates CI runs; CI also runs
the test suite and checks that no raw source is tracked. It also checks every quotation in a verified-claims file against its source, under the
rules in `docs/integrity_framework.md` ("How the quote check matches"), which CI cannot do because the source papers are not in the repository.
