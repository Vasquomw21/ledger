# Tests for tools/repro.py — the extraction-convergence harness. Build two synthetic
# ledger dirs with a known overlap and assert the metrics. Corpus-free, runs in CI.
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))
import repro


def write_ledger(run_dir: Path, key: str, claims: list[tuple[str, str]]) -> None:
    """claims = [(slug, qid), …] → a minimal valid ledger file <key>.md."""
    run_dir.mkdir(parents=True, exist_ok=True)
    blocks = []
    for n, (slug, qid) in enumerate(claims, start=1):
        blocks.append(f'## Claim {n}: c{n}\n\n> "quote {n}"\n\n'
                      f'**ID:** {slug}\n**Addresses:** {qid}\n')
    (run_dir / f"{key}.md").write_text("\n".join(blocks), encoding="utf-8")


def test_partial_overlap(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    write_ledger(a, "reyes", [("t1-1", "prior"), ("t1-2", "upstream")])
    write_ledger(a, "chen", [("t2-1", "runoff")])
    write_ledger(b, "reyes", [("t1-1", "prior"), ("t1-3", "runoff")])
    write_ledger(b, "chen", [("t2-1", "runoff")])
    m = repro.compare(a, b)
    # addresses: A={reyes:t1-1,reyes:t1-2,chen:t2-1} B={reyes:t1-1,reyes:t1-3,chen:t2-1}
    assert m["claim_agreement"] == 0.5          # shared 2 / union 4
    assert m["coverage_match"] == 0.667         # {prior,runoff} / {prior,upstream,runoff}
    assert m["attribution_match"] == 1.0        # shared slugs t1-1,t2-1 same keys
    assert m["shared_claims"] == 2
    assert m["residual"] == ["reyes:t1-2", "reyes:t1-3"]


def test_identical_runs_converge(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    for d in (a, b):
        write_ledger(d, "reyes", [("t1-1", "prior")])
        write_ledger(d, "chen", [("t2-1", "runoff")])
    m = repro.compare(a, b)
    assert m["claim_agreement"] == 1.0
    assert m["coverage_match"] == 1.0
    assert m["attribution_match"] == 1.0
    assert m["residual"] == []


def write_quoted(run_dir: Path, key: str, claims: list[tuple[str, str, str]]) -> None:
    """claims = [(slug, qid, quote), …] → a ledger with controlled quote spans."""
    run_dir.mkdir(parents=True, exist_ok=True)
    blocks = []
    for n, (slug, qid, quote) in enumerate(claims, start=1):
        blocks.append(f'## Claim {n}: c{n}\n\n> "{quote}"\n\n'
                      f'**ID:** {slug}\n**Addresses:** {qid}\n')
    (run_dir / f"{key}.md").write_text("\n".join(blocks), encoding="utf-8")


def test_selection_agreement_is_naming_independent(tmp_path):
    """The same span lifted under DIFFERENT slugs counts as selection agreement but not
    claim agreement: one run may name claims descriptively, another by locus template."""
    a, b = tmp_path / "a", tmp_path / "b"
    # Same first span, different slug; second span differs between runs.
    write_quoted(a, "reyes", [("descriptive-verdict", "q1", "the verdict is recovery"),
                             ("extra-a", "q1", "only in run A")])
    write_quoted(b, "reyes", [("finding-1", "q1", "the verdict is recovery"),
                             ("extra-b", "q1", "only in run B")])
    m = repro.compare(a, b)
    # spans: A={reyes:theverdictisrecovery, reyes:onlyinruna}
    #        B={reyes:theverdictisrecovery, reyes:onlyinrunb}  -> shared 1 / union 3
    assert m["selection_agreement"] == 0.333
    assert m["shared_spans"] == 1
    # slugs never collide (descriptive vs locus-template), so claim_agreement is 0.
    assert m["claim_agreement"] == 0.0
    # but both touch the same sub-question.
    assert m["coverage_match"] == 1.0


def test_header_prose_is_not_a_locus(tmp_path):
    """Only claim blocks carry addresses. A ledger header describing the convention
    starts a line with the same **Locus:** tag, and it must not read as a claim."""
    run = tmp_path / "a"
    run.mkdir(parents=True, exist_ok=True)
    (run / "survey_panel.md").write_text(
        "# survey_panel\n\n"
        "**Locus:** lines bind each claim to a unit in literature/units/.\n\n"
        '## Claim 1: c1\n\n> "quote 1"\n\n'
        "**ID:** p4\n**Locus:** p4\n**Addresses:** q1\n",
        encoding="utf-8")
    assert repro.run_loci(run) == {"survey_panel:p4"}


def test_locus_agreement_ignores_header_prose(tmp_path):
    """Two runs sharing only the header must not score agreement on it."""
    a, b = tmp_path / "a", tmp_path / "b"
    header = "**Locus:** lines bind each claim to a unit in literature/units/.\n\n"
    for run, locus in ((a, "p4"), (b, "p9")):
        run.mkdir(parents=True, exist_ok=True)
        (run / "survey_panel.md").write_text(
            header + f'## Claim 1: c1\n\n> "quote 1"\n\n'
                     f"**ID:** {locus}\n**Locus:** {locus}\n**Addresses:** q1\n",
            encoding="utf-8")
    # Disjoint real loci, so the phantom is the only thing that could be shared.
    assert repro.compare(a, b)["locus_agreement"] == 0.0


def test_misattribution_is_caught(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    write_ledger(a, "reyes", [("t1-1", "prior")])
    write_ledger(a, "chen", [("t2-1", "runoff")])
    # run B routes the same locus t2-1 to the WRONG voice (reyes, not chen)
    write_ledger(b, "reyes", [("t1-1", "prior"), ("t2-1", "runoff")])
    m = repro.compare(a, b)
    # shared slugs by locus: t1-1 (same key), t2-1 (reyes vs chen) → 1/2
    assert m["attribution_match"] == 0.5


def diagonal(n: int) -> set[tuple[str, str]]:
    """Edges (l[i], r[i]) and, for i > 0, (l[i], r[i-1]), named so sorted order follows i:
    a graph whose maximum matching is n and whose augmenting paths run the whole chain."""
    left = [f"l{i:05d}" for i in range(n)]
    right = [f"r{i:05d}" for i in range(n)]
    return ({(left[i], right[i]) for i in range(n)}
            | {(left[i], right[i - 1]) for i in range(1, n)})


@pytest.mark.parametrize("n", [100, 1100, 5000])
def test_max_matching_on_a_long_diagonal_matches_every_selection(n):
    assert repro.max_matching(diagonal(n)) == n


@pytest.mark.parametrize("edges, size", [
    (set(), 0),
    ({("a", "x"), ("a", "y"), ("b", "x")}, 2),
    ({("a", "x"), ("b", "x"), ("c", "x")}, 1),
    ({("a", "x"), ("a", "y"), ("b", "y"), ("b", "z"), ("c", "x")}, 3),
])
def test_max_matching_finds_the_maximum_where_a_greedy_choice_would_not(edges, size):
    assert repro.max_matching(edges) == size
