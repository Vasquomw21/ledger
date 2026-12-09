# Tests for the faithfulness-eval harness (corpus-free). A tiny in-memory benchmark +
# verdicts exercises the confusion matrix and rates; the class-balance guard fires on a
# one-sided benchmark; --emit-blind hides the gold label and rationale; verdict synonyms
# normalise; an unscored case is reported, never silently counted correct.
import json
from pathlib import Path

import pytest

import faithfulness_eval as fe


def _bench():
    # 2 out-of-context, 2 apt — the smallest balanced benchmark.
    return [
        {"id": "a", "source_key": "s1", "slug": "x", "quote": "q a", "inference": "i a",
         "gold": "out-of-context", "rationale": "r"},
        {"id": "b", "source_key": "s1", "slug": "y", "quote": "q b", "inference": "i b",
         "gold": "out-of-context", "rationale": "r"},
        {"id": "c", "source_key": "s2", "slug": "z", "quote": "q c", "inference": "i c",
         "gold": "apt", "rationale": "r"},
        {"id": "d", "source_key": "s2", "slug": "w", "quote": "q d", "inference": "i d",
         "gold": "apt", "rationale": "r"},
    ]


def test_class_balance_counts():
    assert fe.class_balance(_bench()) == {"out-of-context": 2, "apt": 2}


def test_perfect_detector_scores_unity():
    verdicts = {"a": "out-of-context", "b": "out-of-context", "c": "apt", "d": "apt"}
    r = fe.score(_bench(), verdicts)
    assert r["confusion"] == {"tp": 2, "fp": 0, "tn": 2, "fn": 0}
    assert r["recall"] == 1.0 and r["specificity"] == 1.0
    assert r["precision"] == 1.0 and r["accuracy"] == 1.0
    assert r["unscored"] == []


def test_missed_misuse_lowers_recall_not_specificity():
    # Detector passes one true misuse (a) as apt: one false negative.
    verdicts = {"a": "apt", "b": "out-of-context", "c": "apt", "d": "apt"}
    r = fe.score(_bench(), verdicts)
    assert r["confusion"] == {"tp": 1, "fp": 0, "tn": 2, "fn": 1}
    assert r["recall"] == 0.5
    assert r["specificity"] == 1.0


def test_false_alarm_lowers_specificity_not_recall():
    # Detector flags an apt case (c) as out-of-context: one false positive.
    verdicts = {"a": "out-of-context", "b": "out-of-context", "c": "out-of-context", "d": "apt"}
    r = fe.score(_bench(), verdicts)
    assert r["confusion"] == {"tp": 2, "fp": 1, "tn": 1, "fn": 0}
    assert r["recall"] == 1.0
    assert r["specificity"] == 0.5


def test_unscored_case_is_reported_not_counted():
    verdicts = {"a": "out-of-context", "b": "out-of-context", "c": "apt"}  # d missing
    r = fe.score(_bench(), verdicts)
    assert r["unscored"] == ["d"]
    assert r["n_scored"] == 3


def test_blind_view_hides_gold_and_rationale():
    for case in fe.blind_view(_bench()):
        assert "gold" not in case and "rationale" not in case
        assert set(case) == {"id", "source", "slug", "quote", "inference"}


def test_verdict_normalisation_synonyms():
    assert fe.normalise_verdict("OOC") == "out-of-context"
    assert fe.normalise_verdict("misuse") == "out-of-context"
    assert fe.normalise_verdict("faithful") == "apt"
    assert fe.normalise_verdict("in context") == "apt"
    assert fe.normalise_verdict("maybe?") is None


def test_load_bench_rejects_bad_gold(tmp_path):
    p = tmp_path / "b.jsonl"
    p.write_text(json.dumps({"id": "x", "quote": "q", "inference": "i", "gold": "huh"}) + "\n",
                 encoding="utf-8")
    try:
        fe.load_bench(p)
        assert False, "expected ValueError on bad gold label"
    except ValueError:
        pass


MINI_BENCH = Path(__file__).resolve().parent / "fixtures" / "faithfulness" / "mini_bench.jsonl"


def test_fixture_benchmark_parses_and_balances():
    bench = fe.load_bench(MINI_BENCH)
    assert fe.class_balance(bench) == {"out-of-context": 2, "apt": 2}
    ids = [c["id"] for c in bench]
    assert len(ids) == len(set(ids))


def test_cli_scores_a_named_benchmark_end_to_end(tmp_path, capsys):
    """The harness runs on a benchmark given by --bench, with no shipped default."""
    assert fe.main(["--bench", str(MINI_BENCH), "--emit-blind"]) == 0
    blind = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert len(blind) == 4 and all("gold" not in c for c in blind)

    verdicts = tmp_path / "v.jsonl"
    verdicts.write_text("".join(
        json.dumps({"id": c["id"], "verdict": "apt"}) + "\n" for c in blind), encoding="utf-8")
    assert fe.main(["--bench", str(MINI_BENCH), "--score", str(verdicts), "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["confusion"] == {"tp": 0, "fp": 0, "tn": 2, "fn": 2}


def test_bench_is_required():
    with pytest.raises(SystemExit) as exit_info:
        fe.main(["--emit-blind"])
    assert exit_info.value.code == 2


def _ledgers(claims_dir, keys):
    claims_dir.mkdir(exist_ok=True)
    for case in fe.load_bench(MINI_BENCH):
        if case["source_key"] in keys:
            (claims_dir / f"{case['source_key']}.md").write_text(
                f'## Claim 1: x\n\n> "{case["quote"]}"\n', encoding="utf-8")


def test_reproof_of_every_line_passes(tmp_path):
    keys = {c["source_key"] for c in fe.load_bench(MINI_BENCH)}
    _ledgers(tmp_path / "claims", keys)
    assert fe.main(["--bench", str(MINI_BENCH), "--claims-dir", str(tmp_path / "claims")]) == 0


def test_reproof_fails_on_a_line_with_no_ledger(tmp_path, capsys):
    _ledgers(tmp_path / "claims", {"okafor_2022"})
    assert fe.main(["--bench", str(MINI_BENCH), "--claims-dir", str(tmp_path / "claims")]) == 2
    assert "no ledger lindqvist_2020.md" in capsys.readouterr().err


def test_reproof_that_proves_nothing_fails_even_when_missing_is_allowed(tmp_path, capsys):
    (tmp_path / "claims").mkdir()
    assert fe.main(["--bench", str(MINI_BENCH), "--claims-dir", str(tmp_path / "claims"),
                    "--allow-missing"]) == 2
    err = capsys.readouterr()
    assert "no embedded quote was re-proved" in err.err


def test_allow_missing_names_what_it_skipped(tmp_path, capsys):
    _ledgers(tmp_path / "claims", {"okafor_2022"})
    assert fe.main(["--bench", str(MINI_BENCH), "--claims-dir", str(tmp_path / "claims"),
                    "--allow-missing"]) == 0
    out = capsys.readouterr()
    assert "sample-as-population" in out.out + out.err
