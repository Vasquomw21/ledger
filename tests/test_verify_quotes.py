# Tests for the verbatim quote verifier. All fixtures are built in tmp_path —
# the suite never touches the git-ignored corpus, so it runs in CI.
import json

import pytest

import verify_quotes as vq
from extract_text import extract_source


def classify(span, source):
    """Run classify_span against a source string, pre-computing the
    normalised haystacks and position map exactly as check_ledger does."""
    hay, positions = vq.norm_with_positions(source)
    return vq.classify_span(span, hay, vq.letters(source),
                            vq.mathless(source), source, positions)


def ledger_verdict(tmp_path, quote_lines, source):
    """Tally for a one-ledger corpus whose ledger holds `quote_lines`."""
    extracted = tmp_path / "extracted"
    extracted.mkdir()
    (extracted / "smith_2020.txt").write_text(source, encoding="utf-8")
    ledger = tmp_path / "smith_2020.md"
    ledger.write_text(quote_lines, encoding="utf-8")
    return vq.check_ledger("smith_2020", ledger, extracted)


# --- classify_span: the PASS tiers and the digit guard ---

def test_exact_match_passes():
    src = "the algorithm runs in linear time on the input array"
    assert classify("the algorithm runs in linear time", src) == "PASS"


def test_ligature_source_still_passes():
    # Ledger holds true letters; source typeset with ﬁ / eﬃ ligature glyphs.
    src = "the most eﬃcient method we ﬁnd in the ﬁrst experiment overall"
    assert classify("the most efficient method we find in the first", src) == "PASS"


def test_letters_only_fallback_passes_when_digit_free():
    # Source carries an inline citation superscript number the ledger omits;
    # the span itself has no digits, so PASS* is legitimate.
    src = "the method,54 was applied to the sample under controlled conditions"
    assert classify("the method was applied to the sample", src) == "PASS*"


def test_maths_fallback_passes():
    src = "the cost grows as  and dominates every other term in the bound here"
    span = "the cost grows as O(√N) and dominates every other term"
    assert classify(span, src) == "PASS~"


def test_paraphrase_fails():
    src = "we observe a double exponential rate of growth in the regime studied"
    assert classify("double exponential growth rate in the regime", src) == "FAIL"


def test_digit_mismatch_fails():
    # The whole point: a digit-bearing span must match exactly or FAIL — the
    # letters-only fallback must NOT rescue "70%" against a source "90%".
    src = "infection rates fell by 90% across the treated population overall"
    assert classify("infection rates fell by 70% across the treated", src) == "FAIL"


@pytest.mark.parametrize("digit", ["²", "٢"])
def test_every_kind_of_digit_is_held_to_the_digit_rule(digit):
    src = "The measured result was 3 for the reference sample"
    assert classify(f"The measured result was {digit} for the reference sample", src) == "FAIL"


def test_digit_exact_still_passes():
    src = "infection rates fell by 90% across the treated population overall"
    assert classify("infection rates fell by 90% across the treated", src) == "PASS"


def test_short_span_present_is_skipped():
    assert classify("too short", "a span that is too short to assert") == "SKIP"


def test_short_span_absent_fails():
    assert classify("vaccines are unsafe", "irrelevant source text here") == "FAIL"


def test_short_span_absent_fails_the_ledger(tmp_path):
    tally = ledger_verdict(tmp_path, '> "vaccines are unsafe"\n',
                           "the trial found no difference between the two arms")
    assert tally["fail"] == 1
    assert vq.verdict_for(tally) != "pass"


def test_quote_of_only_short_present_fragments_fails(tmp_path):
    tally = ledger_verdict(tmp_path, '> "the trial … two arms"\n',
                           "the trial found no difference between the two arms")
    assert tally["skip"] == 2
    assert vq.verdict_for(tally) != "pass"


def test_short_fragment_beside_a_verified_span_passes(tmp_path):
    tally = ledger_verdict(
        tmp_path, '> "the trial found no difference … two arms"\n',
        "the trial found no difference between the two arms")
    assert vq.verdict_for(tally) == "pass"


def test_quote_that_normalises_to_nothing_fails(tmp_path):
    tally = ledger_verdict(tmp_path, '> "ε"\n', "any source text at all")
    assert vq.verdict_for(tally) != "pass"


def test_ledger_with_no_quotes_fails(tmp_path):
    tally = ledger_verdict(tmp_path, "> an editorial note only\n",
                           "any source text at all")
    assert vq.verdict_for(tally) != "pass"


# --- whole numbers: normalisation must not let a number match inside another ---

def test_norm_with_positions_matches_norm():
    src = "The ﬁrst Eﬃcient result: p = 0.004, n=1,200 (95% CI) — Größe"
    hay, positions = vq.norm_with_positions(src)
    assert hay == vq.norm(src)
    assert len(positions) == len(hay)


def test_number_inside_larger_number_fails():
    src = "rates rose by 170% in the treated cohort over the study period"
    assert classify("70% in the treated cohort over the study", src) == "FAIL"


def test_short_number_inside_larger_number_fails():
    assert classify("70%", "rates rose by 170% overall") == "FAIL"


def test_number_cut_before_its_decimals_fails():
    src = "in the cohort infection rates fell by 70.5 percent across the arm"
    assert classify("in the cohort infection rates fell by 70", src) == "FAIL"


def test_number_followed_by_punctuation_and_a_number_passes():
    src = "in the cohort infection rates fell by 70%, 12 patients withdrew"
    assert classify("in the cohort infection rates fell by 70", src) == "PASS"


def test_number_at_end_of_sentence_passes():
    src = "in the cohort infection rates fell by 70. Later work disagreed."
    assert classify("in the cohort infection rates fell by 70", src) == "PASS"


# --- extract_quotes: quoted vs editorial blockquotes ---

def test_extract_quotes_ignores_a_fenced_example(tmp_path):
    ledger = tmp_path / "k.md"
    ledger.write_text('## Claim 1: x\n\n```\n> "shown as grammar only"\n```\n\n'
                      '> "the real quotation of this claim"\n', encoding="utf-8")
    quotes, _ = vq.extract_quotes(ledger)
    assert quotes == ["the real quotation of this claim"]


def test_extract_quotes_separates_notes(tmp_path):
    ledger = tmp_path / "smith_2020.md"
    ledger.write_text(
        '> "a verbatim quoted claim from the paper"\n'
        "> an editorial note with no quotation marks\n",
        encoding="utf-8")
    quotes, n_notes = vq.extract_quotes(ledger)
    assert quotes == ["a verbatim quoted claim from the paper"]
    assert n_notes == 1


def test_unclosed_quote_is_still_checked(tmp_path):
    tally = ledger_verdict(
        tmp_path,
        '> "the trial found no difference between the two arms"\n'
        '> "an invented sentence that the source never contains\n',
        "the trial found no difference between the two arms")
    assert tally["fail"] == 1


def test_note_quoting_a_phrase_mid_line_is_not_a_quote(tmp_path):
    ledger = tmp_path / "smith_2020.md"
    ledger.write_text(
        '> "a verbatim quoted claim from the paper"\n'
        '> the verdict shifts from "one reading" to "another reading"\n',
        encoding="utf-8")
    quotes, n_notes = vq.extract_quotes(ledger)
    assert quotes == ["a verbatim quoted claim from the paper"]
    assert n_notes == 1


# --- check_ledger / main integration on a tmp corpus ---

def test_check_ledger_happy(tmp_path):
    (tmp_path / "smith_2020.txt").write_text(
        "the algorithm runs in linear time on the input", encoding="utf-8")
    ledger = tmp_path / "smith_2020.md"
    ledger.write_text('> "the algorithm runs in linear time"\n', encoding="utf-8")
    tally = vq.check_ledger("smith_2020", ledger, extracted_dir=tmp_path)
    assert tally["pass"] == 1 and tally["fail"] == 0


def test_check_ledger_missing_extract(tmp_path):
    ledger = tmp_path / "smith_2020.md"
    ledger.write_text('> "anything"\n', encoding="utf-8")
    tally = vq.check_ledger("smith_2020", ledger, extracted_dir=tmp_path)
    assert tally["fail"] == 1


def test_main_empty_ledger_dir_is_clean(tmp_path):
    # An empty verified_claims/ is a valid fresh-project state — warn, exit 0,
    # do not abort the commit.
    assert vq.main(ledger_dir=tmp_path, extracted_dir=tmp_path) == 0


def test_main_missing_ledger_dir_errors(tmp_path):
    assert vq.main(ledger_dir=tmp_path / "nope", extracted_dir=tmp_path) == 2


# --- provenance stamp + bound check ---

def current_version_sidecar(extract, lines=""):
    """A sidecar beside `extract` carrying `lines` and the current extractor version.
    With no other lines it records no hashes, so the quote check re-extracts the
    source to confirm the extract."""
    vq.extract_source_sidecar(extract).write_text(
        f"{lines}{vq.EXTRACTOR_VERSION_KEY} {vq.EXTRACTOR_VERSION}\n", encoding="utf-8")


def _provenance_project(tmp_path, quote="the algorithm runs in linear time"):
    """A tmp project: source + extract + a ledger whose `file:` points at the
    source. Returns (repo_root, ledger_path, extract_path, source_path)."""
    lit = tmp_path / "literature"
    (lit / "verified_claims").mkdir(parents=True)
    (lit / "extracted").mkdir(parents=True)
    source = lit / "smith_2020.html"
    source.write_text(f"<p>{quote} on the input array</p>", encoding="utf-8")
    extract = lit / "extracted" / "smith_2020.txt"
    extract.write_text(extract_source(source), encoding="utf-8")
    current_version_sidecar(extract)
    ledger = lit / "verified_claims" / "smith_2020.md"
    ledger.write_text(
        '---\n'
        'file: "literature/smith_2020.html"\n'
        'source_version: "published"\n'
        'retrieved: "20260101"\n'
        'doi: "10.1234/example"\n'
        f'---\n\n> "{quote}"\n', encoding="utf-8")
    return tmp_path, ledger, extract, source


def test_stamp_writes_64hex_hashes(tmp_path):
    _, ledger, extract, source = _provenance_project(tmp_path)
    vq.stamp_ledger(ledger, extract, source, "pass")
    fm = vq.read_frontmatter(ledger)
    assert len(fm["source_sha256"]) == 64 and len(fm["extract_sha256"]) == 64
    assert fm["verified_verdict"] == "pass" and fm["verifier_version"] == vq.VERIFIER_VERSION


def test_binding_passes_then_detects_tamper(tmp_path):
    _, ledger, extract, source = _provenance_project(tmp_path)
    vq.stamp_ledger(ledger, extract, source, "pass")
    assert vq.check_binding(ledger, extract, source) == []
    extract.write_text("a completely different extract body now", encoding="utf-8")
    assert any("extract_sha256 stale" in p for p in vq.check_binding(ledger, extract, source))


def test_binding_missing_stamp(tmp_path):
    _, ledger, extract, source = _provenance_project(tmp_path)
    problems = vq.check_binding(ledger, extract, source)
    assert len(problems) == 1 and "no provenance stamp" in problems[0]


def test_main_required_blocks_unstamped_then_passes_after_stamp(tmp_path):
    repo, _, _, _ = _provenance_project(tmp_path)
    lit = repo / "literature"
    kw = dict(ledger_dir=lit / "verified_claims", extracted_dir=lit / "extracted",
              repo_root=repo, config_path=repo / "absent.config")
    assert vq.main(**kw, provenance="required") == 1   # unstamped → blocked
    assert vq.main(**kw, stamp=True) == 0              # write the stamp
    assert vq.main(**kw, provenance="required") == 0   # now bound → passes
    assert vq.main(**kw, provenance="warn") == 0       # warn never blocks


def test_stamp_refuses_an_extract_the_source_does_not_produce(tmp_path):
    repo, ledger, extract, source = _provenance_project(tmp_path, quote="a passage absent from the paper")
    source.write_text("<p>the paper says something else entirely</p>", encoding="utf-8")
    lit = repo / "literature"
    kw = dict(ledger_dir=lit / "verified_claims", extracted_dir=lit / "extracted",
              repo_root=repo, config_path=repo / "absent.config")
    assert vq.main(**kw, stamp=True) == 1
    assert "source_sha256" not in vq.read_frontmatter(ledger)
    assert not (lit / "verified_claims" / "_runs").exists()
    assert vq.main(**kw, provenance="required") == 1


def test_binding_identity_required(tmp_path):
    # A stamped ledger that carries only `file:` (no version/retrieved/locator)
    # binds fine by default, but fails the source-identity check under required.
    _, ledger, extract, source = _provenance_project(tmp_path)
    ledger.write_text('---\nfile: "literature/smith_2020.html"\n---\n\n'
                      '> "the algorithm runs in linear time"\n', encoding="utf-8")
    vq.stamp_ledger(ledger, extract, source, "pass")
    assert vq.check_binding(ledger, extract, source) == []
    probs = vq.check_binding(ledger, extract, source, require_identity=True)
    assert any("source identity" in p or "locator" in p for p in probs)


def test_main_strict_blocks_when_corpus_absent(tmp_path, capsys):
    # Configured (strict) project: a committed ledger with no extracted text to
    # verify it against is a hard failure (the pristine 'skip' becomes a block).
    lit = tmp_path / "literature"
    (lit / "verified_claims").mkdir(parents=True)
    (lit / "extracted").mkdir(parents=True)
    (lit / "verified_claims" / "smith_2020.md").write_text(
        '---\nfile: "literature/smith_2020.html"\n---\n\n> "a quote"\n', encoding="utf-8")
    kw = dict(ledger_dir=lit / "verified_claims", extracted_dir=lit / "extracted",
              repo_root=tmp_path, config_path=tmp_path / "absent.config")
    assert vq.main(**kw, strict=True) == 1
    assert "no extracted text" in capsys.readouterr().err


def test_main_strict_passes_when_corpus_present(tmp_path):
    # Strict but the corpus IS present: the guard does not fire and the verbatim
    # quote verifies (provenance warn → an unstamped ledger does not block).
    repo, _, _, _ = _provenance_project(tmp_path)
    lit = repo / "literature"
    assert vq.main(ledger_dir=lit / "verified_claims", extracted_dir=lit / "extracted",
                   repo_root=repo, config_path=repo / "absent.config", strict=True) == 0


def test_provenance_mode_off_skips_binding(tmp_path):
    repo, _, _, _ = _provenance_project(tmp_path)
    lit = repo / "literature"
    assert vq.main(ledger_dir=lit / "verified_claims", extracted_dir=lit / "extracted",
                   repo_root=repo, config_path=repo / "absent.config",
                   provenance="off") == 0   # unstamped but off → no bind, exit 0


def test_an_unbound_ledger_is_checked_against_the_source_the_gates_choose(tmp_path, capsys):
    repo, ledger, extract, source = _provenance_project(tmp_path)
    lit = repo / "literature"
    ledger.write_text(ledger.read_text(encoding="utf-8").replace(
        'file: "literature/smith_2020.html"', 'file: ""'), encoding="utf-8")
    assert vq.ledger_source_path(ledger, repo) == source
    sidecar = lit / "extracted" / f"smith_2020{vq.EXTRACT_SOURCE_SUFFIX}"

    def run() -> int:
        return vq.main(ledger_dir=lit / "verified_claims", extracted_dir=lit / "extracted",
                       repo_root=repo, config_path=repo / "absent.config",
                       provenance="off")

    assert run() == 0, "an extract the source reproduces passes with no hashes recorded"
    source.write_text("<p>a different paper altogether</p>", encoding="utf-8")
    stale = {
        "no hashes": "",
        "malformed": "oops\n",
        "the previous source": f"{'b' * 64}  smith_2020.PDF\n",
        "the chosen source only": f"{vq.sha256_file(source)}  smith_2020.html\n",
    }
    for case, lines in stale.items():
        current_version_sidecar(sidecar.with_name("smith_2020.txt"), lines)
        capsys.readouterr()
        assert run() == 1, case
        assert "is not what smith_2020.html extracts to" in capsys.readouterr().out, case


def test_a_sidecar_naming_both_current_hashes_skips_re_extraction(tmp_path, monkeypatch):
    _, _, extract, source = _provenance_project(tmp_path)
    vq.extract_source_sidecar(extract).write_text(
        f"{vq.sha256_file(source)}  {source.name}\nextract {vq.sha256_file(extract)}\n",
        encoding="utf-8")
    monkeypatch.setattr(vq, "reextract_problem", lambda *_: "re-extracted")
    assert vq.extract_origin_problem(source, extract) is None
    extract.write_text("edited after extraction", encoding="utf-8")
    assert vq.extract_origin_problem(source, extract) == "re-extracted"


# --- an extract laid out by another extractor version is refused before the tally ---

STALE = "extract made by an older extractor — run extract_text.py smith_2020 (needs the source file)"


def _check(repo, **kwargs) -> int:
    lit = repo / "literature"
    return vq.main(ledger_dir=lit / "verified_claims", extracted_dir=lit / "extracted",
                   repo_root=repo, config_path=repo / "absent.config", **kwargs)


def _old_sidecar(extract, source):
    """The sidecar an extractor without a version line wrote: both hashes current."""
    vq.extract_source_sidecar(extract).write_text(
        f"{vq.sha256_file(source)}  {source.name}\nextract {vq.sha256_file(extract)}\n",
        encoding="utf-8")


@pytest.mark.parametrize("sidecar", ["absent", "unversioned", "older"])
def test_an_extract_without_the_current_extractor_version_is_not_checked(
        tmp_path, capsys, sidecar):
    repo, _, extract, source = _provenance_project(tmp_path)
    side = vq.extract_source_sidecar(extract)
    if sidecar == "absent":
        side.rename(tmp_path / "moved_sidecar")
    elif sidecar == "unversioned":
        _old_sidecar(extract, source)
    else:
        side.write_text(f"{vq.EXTRACTOR_VERSION_KEY} 1\n", encoding="utf-8")
    capsys.readouterr()
    assert _check(repo, provenance="off") == 1
    out = capsys.readouterr().out
    assert f"[ERROR] smith_2020: {STALE}" in out
    assert "=== smith_2020 ===" not in out, "a stale extract is never tallied"
    assert "1 ledger(s) refused" in out


def test_a_byte_identical_extract_from_an_older_extractor_is_still_refused(tmp_path, capsys):
    repo, _, extract, source = _provenance_project(tmp_path)
    assert extract.read_text(encoding="utf-8") == extract_source(source)
    _old_sidecar(extract, source)
    assert _check(repo, provenance="off") == 1
    assert STALE in capsys.readouterr().out


def test_an_older_extract_with_other_bytes_is_refused_before_its_quotes_are_read(
        tmp_path, capsys):
    repo, ledger, extract, source = _provenance_project(tmp_path)
    source.write_text("<p>the value was 1<b>25</b> in the arm</p>", encoding="utf-8")
    ledger.write_text(ledger.read_text(encoding="utf-8").replace(
        "the algorithm runs in linear time", "the value was 1 25 in the arm"),
        encoding="utf-8")
    extract.write_text("the value was 1 25 in the arm", encoding="utf-8")
    _old_sidecar(extract, source)
    assert _check(repo, provenance="off") == 1
    out = capsys.readouterr().out
    assert STALE in out and "[PASS]" not in out


def test_a_stale_extract_without_its_source_fails_and_is_not_called_checked(tmp_path, capsys):
    repo, ledger, extract, source = _provenance_project(tmp_path)
    _old_sidecar(extract, source)
    source.rename(tmp_path / "away.html")
    assert _check(repo, provenance="off") == 1
    out = capsys.readouterr().out
    assert STALE in out and "checked against the extract only" not in out
    assert vq.extract_only_keys([ledger], extract.parent, repo) == []
    current_version_sidecar(extract)
    assert vq.extract_only_keys([ledger], extract.parent, repo) == ["smith_2020"]


def test_a_stamp_refuses_a_stale_extract(tmp_path, capsys):
    repo, ledger, extract, source = _provenance_project(tmp_path)
    _old_sidecar(extract, source)
    assert _check(repo, provenance="off", stamp=True) == 1
    assert STALE in capsys.readouterr().out
    assert "source_sha256" not in vq.read_frontmatter(ledger)
    assert not (ledger.parent / "_runs").exists()


def test_a_current_ledger_beside_a_stale_one_still_fails_the_run(tmp_path, capsys):
    repo, _, _, _ = _provenance_project(tmp_path)
    lit = repo / "literature"
    (lit / "verified_claims" / "other.md").write_text(
        '> "the algorithm runs in linear time"\n', encoding="utf-8")
    (lit / "extracted" / "other.txt").write_text(
        "the algorithm runs in linear time on the input array", encoding="utf-8")
    assert _check(repo, provenance="off") == 1
    out = capsys.readouterr().out
    assert "[PASS]  the algorithm runs in linear time" in out
    assert "[ERROR] other: extract made by an older extractor" in out
    assert "checked against the extract only" not in out


def _stamp(repo) -> int:
    lit = repo / "literature"
    return vq.main(ledger_dir=lit / "verified_claims", extracted_dir=lit / "extracted",
                   repo_root=repo, config_path=repo / "absent.config",
                   provenance="off", stamp=True)


def _after_tally(monkeypatch, action):
    real = vq.check_ledger

    def tally_then_act(*args, **kwargs):
        result = real(*args, **kwargs)
        action()
        return result
    monkeypatch.setattr(vq, "check_ledger", tally_then_act)


def test_a_stamp_seals_the_extract_the_verdict_was_reached_on(tmp_path, monkeypatch):
    repo, ledger, extract, _ = _provenance_project(tmp_path)
    checked = extract.read_bytes()
    real = vq.reextract_problem

    def compare_then_replace(*args, **kwargs):
        problem = real(*args, **kwargs)
        extract.write_text("replaced", encoding="utf-8")
        return problem
    monkeypatch.setattr(vq, "reextract_problem", compare_then_replace)
    assert _stamp(repo) == 0
    assert vq.read_frontmatter(ledger)["extract_sha256"] == vq.hashlib.sha256(checked).hexdigest()


def test_a_verdict_on_a_stale_extract_is_not_sealed_once_it_is_corrected(tmp_path, monkeypatch):
    repo, ledger, extract, source = _provenance_project(tmp_path)
    correct = extract.read_text(encoding="utf-8")
    extract.write_text(correct + " the stale sentence", encoding="utf-8")
    _after_tally(monkeypatch, lambda: extract.write_text(correct, encoding="utf-8"))
    assert _stamp(repo) == 1
    assert "source_sha256" not in vq.read_frontmatter(ledger)


def test_a_ledger_edited_during_a_stamp_is_not_stamped(tmp_path, monkeypatch, capsys):
    repo, ledger, _, _ = _provenance_project(tmp_path)
    _after_tally(monkeypatch, lambda: ledger.write_text(
        ledger.read_text(encoding="utf-8") + '\n> "another quote"\n', encoding="utf-8"))
    assert _stamp(repo) == 1
    assert "smith_2020.md changed while it was being verified" in capsys.readouterr().out


def test_a_binding_changed_during_a_stamp_is_not_stamped(tmp_path, monkeypatch, capsys):
    repo, ledger, _, source = _provenance_project(tmp_path)
    (source.parent / "other.html").write_text("<p>another paper</p>", encoding="utf-8")
    _after_tally(monkeypatch, lambda: ledger.write_text(ledger.read_text(
        encoding="utf-8").replace("smith_2020.html", "other.html"), encoding="utf-8"))
    assert _stamp(repo) == 1
    assert "smith_2020.md changed while it was being verified" in capsys.readouterr().out
    assert "source_sha256" not in vq.read_frontmatter(ledger)


def test_a_stamp_records_the_body_its_verdict_was_reached_on(tmp_path, monkeypatch):
    repo, ledger, _, _ = _provenance_project(tmp_path)
    checked = vq.sha256_text(vq.ledger_body(ledger))
    real = vq.stamp_ledger

    def edit_then_stamp(path, *args, **kwargs):
        path.write_text(path.read_text(encoding="utf-8") + '\n> "an unchecked quote"\n',
                        encoding="utf-8")
        return real(path, *args, **kwargs)
    monkeypatch.setattr(vq, "stamp_ledger", edit_then_stamp)
    assert _stamp(repo) == 0
    assert vq.read_frontmatter(ledger)["body_sha256"] == checked
    assert vq.sha256_text(vq.ledger_body(ledger)) != checked, "the edit shows as a stale body"


def test_a_required_stamp_refuses_a_ledger_without_source_identity(tmp_path, capsys):
    repo, ledger, _, _ = _provenance_project(tmp_path)
    ledger.write_text(ledger.read_text(encoding="utf-8").replace(
        'retrieved: "20260101"\n', ""), encoding="utf-8")
    lit = repo / "literature"
    assert vq.main(ledger_dir=lit / "verified_claims", extracted_dir=lit / "extracted",
                   repo_root=repo, config_path=repo / "absent.config",
                   provenance="required", stamp=True) == 1
    assert "missing source identity 'retrieved'" in capsys.readouterr().out
    assert "source_sha256" not in vq.read_frontmatter(ledger)


def test_a_stamp_that_cannot_be_made_fails_the_run(tmp_path):
    repo, _, _, source = _provenance_project(tmp_path)
    source.rename(source.with_name("moved.html"))
    source.mkdir()
    assert _stamp(repo) == 1


def test_conflicting_register_rows_are_refused(tmp_path):
    lit = tmp_path / "literature"
    lit.mkdir()
    for name in ("first.html", "second.html"):
        (lit / name).write_text("x", encoding="utf-8")
    (lit / "REGISTER.tsv").write_text(
        "key\tfile\t2\t3\t4\t5\t6\t7\tstatus\n"
        "a\tfirst.html\t\t\t\t\t\t\tverified\na\tsecond.html\t\t\t\t\t\t\tverified\n",
        encoding="utf-8")
    source, problem = vq.unbound_source(lit, "a")
    assert source is None and "names 2 files as the source of a" in problem


def test_a_ledger_name_no_token_can_spell_is_not_a_ledger(tmp_path):
    (tmp_path / "a.v1.md").write_text("---\n---\n", encoding="utf-8")
    assert vq.ledger_paths(tmp_path) == []
    assert "no citation token" in vq.ledger_name_problems(tmp_path)[0]


def test_the_ledger_key_grammar_is_the_token_key_grammar():
    from citation_tokens import TOKEN_RE
    assert rf"(?P<key>{vq.LEDGER_KEY_RE.pattern})" in TOKEN_RE.pattern


# --- body binding (corpus-free quote-integrity) ---

def test_ledger_body_excludes_frontmatter(tmp_path):
    p = tmp_path / "x.md"
    p.write_text('---\nfile: "a"\n---\n\n> "the body quote"\n', encoding="utf-8")
    body = vq.ledger_body(p)
    assert "file:" not in body and "the body quote" in body


def test_stamp_writes_body_hash(tmp_path):
    _, ledger, extract, source = _provenance_project(tmp_path)
    vq.stamp_ledger(ledger, extract, source, "pass")
    assert len(vq.read_frontmatter(ledger)["body_sha256"]) == 64


def test_binding_detects_body_edit(tmp_path):
    # The headline gap: a quote edited after stamping (source/extract untouched)
    # is caught by the body hash alone — the check CI can also run.
    _, ledger, extract, source = _provenance_project(tmp_path)
    vq.stamp_ledger(ledger, extract, source, "pass")
    assert vq.check_binding(ledger, extract, source) == []
    ledger.write_text(ledger.read_text(encoding="utf-8").replace(
        "linear time", "constant time"), encoding="utf-8")
    assert any("body_sha256 stale" in p
               for p in vq.check_binding(ledger, extract, source))


def test_binding_flags_pre_v2_stamp(tmp_path):
    # A v1 stamp (source/extract bound, no body) must be flagged for re-stamp.
    _, ledger, extract, source = _provenance_project(tmp_path)
    vq.stamp_ledger(ledger, extract, source, "pass")
    vq.upsert_frontmatter(ledger, {"body_sha256": ""})
    assert any("predates body binding" in p
               for p in vq.check_binding(ledger, extract, source))


# --- verification run-record ---

def test_stamp_writes_run_record(tmp_path):
    # --stamp also writes an auditable run-record mirroring the stamp, sealed by
    # record_sha256, with the transcript hash, toolchain, and source identity.
    repo, ledger, extract, source = _provenance_project(tmp_path)
    lit = repo / "literature"
    kw = dict(ledger_dir=lit / "verified_claims", extracted_dir=lit / "extracted",
              repo_root=repo, config_path=repo / "absent.config")
    assert vq.main(**kw, stamp=True) == 0
    rec_path = lit / "verified_claims" / "_runs" / "smith_2020.run.json"
    assert rec_path.is_file()
    rec = json.loads(rec_path.read_text(encoding="utf-8"))
    assert rec["record_sha256"] == vq.run_record_digest(rec)        # seal consistent
    assert rec["body_sha256"] == vq.read_frontmatter(ledger)["body_sha256"]  # mirrors stamp
    assert len(rec["transcript_sha256"]) == 64 and rec["extract_tool_version"]
    assert rec["doi"] == "10.1234/example"
    assert rec["file"] == "literature/smith_2020.html"


@pytest.mark.parametrize("bound, reason", [
    ("literature/extracted/a.txt", "derives or writes"),
    ("LITERATURE/Extracted/a.html", "derives or writes"),
    ("literature/verified_claims/a.html", "derives or writes"),
    ("literature/a.txt", "not a .pdf, .html, .htm or .xml"),
    ("literature/../literature/a.html", "plain path"),
    ("/abs/a.html", "plain path"),
    ("literature\\same.html", "plain path"),
    ("literature//a.html", "plain path"),
    (" literature/a.html", "plain path"),
    ("<papers>/source.html", "unfilled template value"),
    ("literature/<author>_<year>.html", "unfilled template value"),
])
def test_a_source_binding_that_cannot_be_a_source_is_refused(tmp_path, bound, reason):
    extracted = tmp_path / "literature" / "extracted"
    assert reason in vq.source_binding_problem(bound, tmp_path, extracted)
    assert reason in vq.source_path_problem(bound)


@pytest.mark.parametrize("target", ["literature/extracted/a.txt", "literature/extracted/b.txt",
                                    "literature/verified_claims/b.md",
                                    "literature/extracted/nested/b.txt",
                                    "literature/verified_claims/_runs/b.run.json"])
def test_a_source_that_is_an_extract_or_ledger_by_hard_link_is_refused(tmp_path, target):
    other = tmp_path / target
    other.parent.mkdir(parents=True)
    (tmp_path / "literature" / "extracted").mkdir(exist_ok=True)
    other.write_text("x\n", encoding="utf-8")
    (tmp_path / "literature" / "a.html").hardlink_to(other)
    extracted = tmp_path / "literature" / "extracted"
    assert "is the same file as" in vq.source_binding_problem("literature/a.html", tmp_path,
                                                             extracted)
    (tmp_path / "literature" / "b.html").write_text("x\n", encoding="utf-8")
    assert vq.source_binding_problem("literature/b.html", tmp_path, extracted) is None


def test_a_folder_the_same_file_check_cannot_read_refuses_the_binding(tmp_path, monkeypatch):
    extracted = tmp_path / "literature" / "extracted"
    extracted.mkdir(parents=True)
    source = tmp_path / "literature" / "a.html"
    source.write_text("x\n", encoding="utf-8")
    (tmp_path / "archive.html").hardlink_to(source)

    def walk_that_fails(top, onerror=None):
        onerror(PermissionError(13, "Permission denied", str(top)))
        return iter(())

    monkeypatch.setattr(vq.os, "walk", walk_that_fails)
    assert "could not be read" in vq.source_binding_problem("literature/a.html", tmp_path,
                                                           extracted)


def test_a_linked_source_passes_before_the_extract_folder_exists(tmp_path):
    source = tmp_path / "literature" / "a.html"
    source.parent.mkdir(parents=True)
    source.write_text("x\n", encoding="utf-8")
    (tmp_path / "archive.html").hardlink_to(source)
    extracted = tmp_path / "literature" / "extracted"
    assert not extracted.exists()
    assert vq.source_binding_problem("literature/a.html", tmp_path, extracted) is None


def test_a_source_reached_through_a_link_is_refused(tmp_path):
    other = tmp_path / "literature" / "extracted" / "b.txt"
    other.parent.mkdir(parents=True)
    other.write_text("x\n", encoding="utf-8")
    (tmp_path / "literature" / "alias.html").symlink_to(other)
    assert "passes through a link" in vq.source_binding_problem(
        "literature/alias.html", tmp_path, other.parent)


def test_a_refused_binding_fails_the_run_and_is_counted(tmp_path, capsys):
    lit = tmp_path / "literature"
    claims, extracted = lit / "verified_claims", lit / "extracted"
    claims.mkdir(parents=True)
    extracted.mkdir()
    quote = '> "a verbatim quotation long enough to assert"\n'
    (claims / "a.md").write_text(f'---\nfile: "literature/extracted/a.txt"\n---\n\n{quote}',
                                 encoding="utf-8")
    (extracted / "a.txt").write_text(quote.strip('> "\n'), encoding="utf-8")
    current_version_sidecar(extracted / "a.txt")
    assert vq.main(ledger_dir=claims, extracted_dir=extracted, repo_root=tmp_path,
                   provenance="off") == 1
    out = capsys.readouterr().out
    assert "names a file Ledger derives or writes" in out and "1 ledger(s) refused" in out
    assert vq.extract_only_keys([claims / "a.md"], extracted, tmp_path) == ["a"]
