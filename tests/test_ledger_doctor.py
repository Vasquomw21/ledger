# Tests for the project-health doctor. Fixtures are built in tmp_path; no
# fixture touches the git-ignored corpus, so the suite runs in CI.
import datetime as dt
from pathlib import Path

import pytest

import ledger_doctor as ld

PRISTINE_CONFIG = """\
project_name:        <e.g. water_policy_ke>
deliverable:         <thesis chapter | report | ...>
source_of_truth:     <markdown+quartz | docx+python>
the_reader:          <the bored reader ...>
source_types:        <peer-reviewed papers | ...>
gated_paths:         content/concept_notes/, content/literature_reviews/
skin_rules_file:     content/_ledger/skin_rules.md
"""

CONFIGURED_CONFIG = """\
project_name:        water_policy_ke
deliverable:         policy white paper
source_of_truth:     markdown+quartz
the_reader:          a busy minister AND a sceptical scientist
source_types:        legislation & gov reports
gated_paths:         content/concept_notes/, content/literature_reviews/
skin_rules_file:     content/_ledger/skin_rules.md
"""

# A fully-configured project that also adopted the strict postures a bootstrapped
# subject must take (numeric markers blocked, provenance required, structure +
# assessment layers required) — what --require-configured asserts.
STRICT_POSTURES = ("numeric_citations:   block\n"
                   "provenance:          required\n"
                   "structure_layer:     required\n"
                   "assessment_layer:    required\n")
CONFIGURED_REQUIRED = CONFIGURED_CONFIG + STRICT_POSTURES

SKIN_EMPTY = "# skin\n\n_(empty — the bootstrap helper drafts this subject's rules here)_\n"
SKIN_WRITTEN = "# skin\n\n- **W1** tide before trend\n- **W2** gauge provenance\n"


def _project(tmp_path, config_text, skin_text, make_gated=True):
    """Build a tmp project: ledger.config.md + skin + (optionally) gated dirs.
    tmp_path may be a not-yet-created subdir (so one test can build several)."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "ledger.config.md").write_text(config_text, encoding="utf-8")
    skin = tmp_path / "content" / "_ledger" / "skin_rules.md"
    skin.parent.mkdir(parents=True)
    skin.write_text(skin_text, encoding="utf-8")
    if make_gated:
        (tmp_path / "content" / "concept_notes").mkdir(parents=True)
        (tmp_path / "content" / "literature_reviews").mkdir(parents=True)
    return tmp_path


def _diagnose(tmp_path):
    config = ld.parse_config(tmp_path / "ledger.config.md")
    return ld.diagnose(config, tmp_path)


# --- unit helpers ---

def test_is_placeholder():
    assert ld.is_placeholder("<e.g. foo>")
    assert ld.is_placeholder("   ")
    assert not ld.is_placeholder("water_policy_ke")


def test_skin_is_empty(tmp_path):
    empty = tmp_path / "a.md"
    empty.write_text(SKIN_EMPTY, encoding="utf-8")
    assert ld.skin_is_empty(empty)
    written = tmp_path / "b.md"
    written.write_text(SKIN_WRITTEN, encoding="utf-8")
    assert not ld.skin_is_empty(written)
    assert ld.skin_is_empty(tmp_path / "missing.md")


# --- the three states ---

def test_pristine(tmp_path):
    proj = _project(tmp_path, PRISTINE_CONFIG, SKIN_EMPTY)
    state, problems = _diagnose(proj)
    assert state == "pristine" and problems == []


def test_configured(tmp_path):
    proj = _project(tmp_path, CONFIGURED_CONFIG, SKIN_WRITTEN)
    state, problems = _diagnose(proj)
    assert state == "configured" and problems == []


def test_broken_mixed_placeholders(tmp_path):
    mixed = CONFIGURED_CONFIG.replace(
        "the_reader:          a busy minister AND a sceptical scientist",
        "the_reader:          <the bored reader ...>")
    proj = _project(tmp_path, mixed, SKIN_WRITTEN)
    state, problems = _diagnose(proj)
    assert state == "broken"
    assert any("the_reader" in p for p in problems)


def test_broken_config_filled_skin_empty(tmp_path):
    proj = _project(tmp_path, CONFIGURED_CONFIG, SKIN_EMPTY)
    state, problems = _diagnose(proj)
    assert state == "broken"
    assert any("skin" in p.lower() for p in problems)


def test_broken_missing_gated_dir(tmp_path):
    # Fully configured, but a gated_paths entry does not exist on disk.
    proj = _project(tmp_path, CONFIGURED_CONFIG, SKIN_WRITTEN, make_gated=False)
    state, problems = _diagnose(proj)
    assert state == "broken"
    assert any(p.startswith("gated_paths entry ") and "does not exist" in p
               for p in problems)


def test_the_doctor_reads_an_entry_as_the_gate_does(tmp_path):
    from check_citations import is_gated
    (tmp_path / "Drafts").mkdir()
    (tmp_path / "Drafts" / "x.md").write_text("x\n", encoding="utf-8")
    config = {"gated_paths": "./drafts/"}
    assert ld.gated_paths_missing(config, tmp_path) == []
    assert is_gated(str(tmp_path / "Drafts" / "x.md"), ["./drafts/"], tmp_path.resolve())


def test_an_unwritten_finding_or_assessment_prose_is_not_a_missing_path(tmp_path):
    config = CONFIGURED_CONFIG.replace(
        "content/literature_reviews/",
        "content/literature_reviews/, content/finding.md, content/assessments/")
    proj = _project(tmp_path, config, SKIN_WRITTEN)
    assert _diagnose(proj)[0] == "configured"
    broken = _project(tmp_path / "typo", config.replace("finding.md", "fnding.md"),
                      SKIN_WRITTEN)
    assert any("fnding.md" in p for p in _diagnose(broken)[1])


def test_gated_paths_may_name_a_single_file(tmp_path):
    # The citation gate matches a gated prefix against a path, so gating one file is
    # legitimate — a project whose synthesis is content/inquiry.md rather than a
    # directory of notes. Doctor used to require a directory, so such a project was
    # gated correctly and still reported broken.
    config = CONFIGURED_CONFIG.replace(
        "gated_paths:         content/concept_notes/",
        "gated_paths:         content/inquiry.md, content/concept_notes/")
    proj = _project(tmp_path, config, SKIN_WRITTEN)
    (proj / "content" / "inquiry.md").write_text("# Inquiry\n", encoding="utf-8")
    state, problems = _diagnose(proj)
    assert state == "configured", problems
    assert not any("gated_paths" in p for p in problems)


def test_gated_paths_still_catches_a_typo_in_a_file_entry(tmp_path):
    # Accepting files must not weaken the typo-catcher into accepting anything.
    config = CONFIGURED_CONFIG.replace(
        "gated_paths:         content/concept_notes/",
        "gated_paths:         content/inqiury.md, content/concept_notes/")
    proj = _project(tmp_path, config, SKIN_WRITTEN)
    (proj / "content" / "inquiry.md").write_text("# Inquiry\n", encoding="utf-8")
    state, problems = _diagnose(proj)
    assert state == "broken"
    assert any("content/inqiury.md" in p for p in problems)


# --- CLI exit codes ---

def test_main_pristine_exit_0(tmp_path):
    proj = _project(tmp_path, PRISTINE_CONFIG, SKIN_EMPTY)
    import sys
    argv = sys.argv
    sys.argv = ["ledger_doctor.py", "--config", str(proj / "ledger.config.md"),
                "--repo-root", str(proj)]
    try:
        assert ld.main() == 0
        sys.argv = ["ledger_doctor.py", "--require-configured",
                    "--config", str(proj / "ledger.config.md"),
                    "--repo-root", str(proj)]
        assert ld.main() == 1
    finally:
        sys.argv = argv


def test_main_broken_exit_1(tmp_path):
    proj = _project(tmp_path, CONFIGURED_CONFIG, SKIN_EMPTY)
    import sys
    argv = sys.argv
    sys.argv = ["ledger_doctor.py", "--config", str(proj / "ledger.config.md"),
                "--repo-root", str(proj)]
    try:
        assert ld.main() == 1
    finally:
        sys.argv = argv


# --- strict postures for bootstrapped projects (the teeth) ---

def _run_main(proj, *flags):
    """Run ledger_doctor.main() on a tmp project; return its exit code."""
    import sys
    argv = sys.argv
    sys.argv = ["ledger_doctor.py", *flags,
                "--config", str(proj / "ledger.config.md"),
                "--repo-root", str(proj)]
    try:
        return ld.main()
    finally:
        sys.argv = argv


def test_require_configured_passes_when_strict_postures_set(tmp_path):
    # A configured project that adopted ALL strict postures passes both the
    # bootstrap completion assertion AND the plain run (configured ⟹ strict).
    proj = _project(tmp_path, CONFIGURED_REQUIRED, SKIN_WRITTEN)
    assert _run_main(proj, "--require-configured") == 0
    assert _run_main(proj) == 0


def test_configured_soft_posture_fails_even_plain(tmp_path, capsys):
    # Configured but numeric_citations absent (→ warn): configured is strict BY
    # DEFINITION, so a soft posture is a hard failure on the PLAIN run
    # too — not a nudge — and equally under --require-configured.
    proj = _project(tmp_path, CONFIGURED_CONFIG, SKIN_WRITTEN)
    assert _run_main(proj, "--require-configured") == 1
    assert "numeric_citations" in capsys.readouterr().err
    assert _run_main(proj) == 1


def test_configured_explicit_optional_fails_even_plain(tmp_path):
    cfg = CONFIGURED_REQUIRED.replace("structure_layer:     required",
                                      "structure_layer:     optional")
    proj = _project(tmp_path, cfg, SKIN_WRITTEN)
    assert _run_main(proj, "--require-configured") == 1
    assert _run_main(proj) == 1


@pytest.mark.parametrize("value", ["off", "required"])
def test_a_retired_claim_ids_line_is_reported_and_does_not_block(tmp_path, capsys, value):
    proj = _project(tmp_path, CONFIGURED_REQUIRED + f"claim_ids: {value}\n", SKIN_WRITTEN)
    assert _run_main(proj) == 0
    err = capsys.readouterr().err
    assert "[WARNING] claim_ids: is retired" in err


# --- settings asking for a check the kit does not run ---

SWITCHED_ON = [("attestation", "required"), ("attestation", "WARN"),
               ("attestation", "required   # signing on"),
               ("units_layer", "warn"), ("graph_coverage", "required")]

# Lines under which none of the three checks is on.
NOT_SWITCHED_ON = [
    *(f"{key}: {value}" for key in ("attestation", "units_layer", "graph_coverage")
      for value in ("off", '"off"', "no", "none", "false", "<off | warn | required>")),
    "units_layer: OFF  # note", "graph_coverage:",
    "attestation_signers: .ledger/allowed_signers", "attestation_signers: policy/signers",
    "attestation_signers: ./.ledger/allowed_signers",
    "attestation_signers: <path to the signer list>",
]


@pytest.mark.parametrize("key,value", SWITCHED_ON)
@pytest.mark.parametrize("config,skin", [(CONFIGURED_REQUIRED, SKIN_WRITTEN),
                                         (PRISTINE_CONFIG, SKIN_EMPTY)])
def test_a_switched_on_retired_check_blocks(tmp_path, capsys, key, value, config, skin):
    proj = _project(tmp_path, config + f"{key}: {value}\n", skin)
    assert _run_main(proj) == 1
    err = capsys.readouterr().err
    assert f"[ERROR] {key}" in err and "v0.3.0" in err
    assert ld.blocking_problems(ld.parse_config(proj / "ledger.config.md"), proj)


@pytest.mark.parametrize("line", NOT_SWITCHED_ON)
def test_a_retired_check_left_off_says_nothing(tmp_path, capsys, line):
    proj = _project(tmp_path, CONFIGURED_REQUIRED + line + "\n", SKIN_WRITTEN)
    assert _run_main(proj) == 0
    assert line.split(":")[0] not in capsys.readouterr().err


def test_the_template_config_asks_for_no_retired_check():
    template = Path(__file__).resolve().parent / "fixtures" / "starter_ledger.config.md"
    assert ld.retired_check_problems(ld.parse_config(template)) == []


# --- claim-numbering nudge (non-fatal) ---

def test_claim_numbering_warning_on_configured(tmp_path, capsys):
    # A configured project with a non-contiguous ## Claim N ledger emits a
    # non-fatal warning; the exit code stays 0 (strict postures all adopted).
    proj = _project(tmp_path, CONFIGURED_REQUIRED, SKIN_WRITTEN)
    claims = proj / "literature" / "verified_claims"
    claims.mkdir(parents=True)
    (claims / "smith_2020.md").write_text(
        "## Claim 1: a\n\n## Claim 3: b\n", encoding="utf-8")
    assert _run_main(proj) == 0
    assert "claim numbering" in capsys.readouterr().err


def test_require_configured_needs_all_strict_postures(tmp_path):
    # numeric_citations: block alone is not enough — provenance, structure_layer and
    # assessment_layer must be required too.
    only_numeric = CONFIGURED_CONFIG + "numeric_citations:   block\n"
    proj = _project(tmp_path, only_numeric, SKIN_WRITTEN)
    assert _run_main(proj, "--require-configured") == 1   # numeric/provenance/structure lax
    full = _project(tmp_path / "full", CONFIGURED_REQUIRED, SKIN_WRITTEN)
    assert _run_main(full, "--require-configured") == 0


# --- semantic_health: opt-in blocking posture ---

def _write_semantic(proj, last_review):
    p = proj / "content" / "_ledger" / "semantic_health.md"
    p.write_text(f"---\nlast_review: {last_review}\nreviewer: x\n---\n# sh\n",
                 encoding="utf-8")


def test_semantic_required_blocks_when_stale(tmp_path):
    cfg = CONFIGURED_REQUIRED + "semantic_health:     required\n"
    proj = _project(tmp_path, cfg, SKIN_WRITTEN)
    _write_semantic(proj, "20200101")        # years old → stale
    assert _run_main(proj) == 1


def test_semantic_required_passes_when_fresh(tmp_path):
    cfg = CONFIGURED_REQUIRED + "semantic_health:     required\n"
    proj = _project(tmp_path, cfg, SKIN_WRITTEN)
    _write_semantic(proj, dt.date.today().strftime("%Y%m%d"))
    assert _run_main(proj) == 0


def test_semantic_warn_default_nudges_not_blocks(tmp_path, capsys):
    # No semantic file + default 'warn' → a configured project still passes, with
    # a non-fatal nudge on stderr.
    proj = _project(tmp_path, CONFIGURED_REQUIRED, SKIN_WRITTEN)
    assert _run_main(proj) == 0
    assert "semantic health" in capsys.readouterr().err


def test_semantic_off_is_silent(tmp_path, capsys):
    cfg = CONFIGURED_REQUIRED + "semantic_health:     off\n"
    proj = _project(tmp_path, cfg, SKIN_WRITTEN)
    assert _run_main(proj) == 0
    assert "semantic health" not in capsys.readouterr().err


def test_semantic_max_age_window(tmp_path):
    cfg = CONFIGURED_REQUIRED + "semantic_health:     required\n"
    proj = _project(tmp_path, cfg, SKIN_WRITTEN)
    _write_semantic(proj, "20260101")
    config = ld.parse_config(proj / "ledger.config.md")
    assert ld.semantic_staleness_problems(proj, config, today="20260601") == []   # 151d ≤ 180
    assert ld.semantic_staleness_problems(proj, config, today="20270101") != []   # 365d > 180


# --- project_state: declared mode reconciled with the derivation (keystone) ---

def test_declared_state_absent_defers():
    # No project_state key → declared_state None → derivation is authoritative.
    assert ld.declared_state({}) is None
    assert ld.declared_state({"project_state": "<placeholder>"}) is None
    assert ld.declared_state({"project_state": "configured  # note"}) == "configured"


def test_declared_matches_derivation_ok(tmp_path):
    cfg = CONFIGURED_REQUIRED + "project_state:       configured\n"
    proj = _project(tmp_path, cfg, SKIN_WRITTEN)
    state, problems = _diagnose(proj)
    assert state == "configured" and problems == []


def test_declared_configured_but_derived_pristine_is_broken(tmp_path):
    cfg = PRISTINE_CONFIG + "project_state:       configured\n"
    proj = _project(tmp_path, cfg, SKIN_EMPTY)
    state, problems = _diagnose(proj)
    assert state == "broken"
    assert any("project_state" in p for p in problems)


def test_declared_pristine_but_derived_configured_is_broken(tmp_path):
    cfg = CONFIGURED_REQUIRED + "project_state:       pristine\n"
    proj = _project(tmp_path, cfg, SKIN_WRITTEN)
    state, problems = _diagnose(proj)
    assert state == "broken"
    assert any("project_state" in p for p in problems)


def test_strict_mode_predicate(tmp_path):
    pristine = _project(tmp_path / "p", PRISTINE_CONFIG, SKIN_EMPTY)
    assert ld.strict_mode(ld.parse_config(pristine / "ledger.config.md"), pristine) is False
    configured = _project(tmp_path / "c", CONFIGURED_REQUIRED, SKIN_WRITTEN)
    assert ld.strict_mode(ld.parse_config(configured / "ledger.config.md"), configured) is True


def test_print_strict_flag(tmp_path, capsys):
    pristine = _project(tmp_path / "p", PRISTINE_CONFIG, SKIN_EMPTY)
    assert _run_main(pristine, "--print-strict") == 0
    assert capsys.readouterr().out.strip() == "lenient"
    configured = _project(tmp_path / "c", CONFIGURED_REQUIRED, SKIN_WRITTEN)
    assert _run_main(configured, "--print-strict") == 0
    assert capsys.readouterr().out.strip() == "strict"


# --- skin_state: is the skin rules the author stands behind? --------------------
# A skin copied from an earlier kit carries a worked example from another project, so "the file contains bold
# text" cannot establish that a skin is THIS subject's. skin_state is the author
# saying so; absent, the old shape-guess still applies.

DRAFT = "skin_state:          draft\n"
CONFIRMED = "skin_state:          confirmed\n"


def test_declared_skin_state():
    assert ld.declared_skin_state({"skin_state": "draft"}) == "draft"
    assert ld.declared_skin_state({"skin_state": "CONFIRMED  # yes"}) == "confirmed"
    for raw in ({}, {"skin_state": "<draft | confirmed>"}, {"skin_state": "maybe"}):
        assert ld.declared_skin_state(raw) is None


def test_a_drafted_skin_is_not_configured(tmp_path):
    project = _project(tmp_path, CONFIGURED_REQUIRED + DRAFT, SKIN_WRITTEN)
    state, problems = _diagnose(project)
    assert state == "drafted"
    assert problems and "sharpen" in problems[0]
    assert not ld.strict_mode(ld.parse_config(project / "ledger.config.md"), project)


def test_a_confirmed_skin_is_configured(tmp_path):
    project = _project(tmp_path, CONFIGURED_REQUIRED + CONFIRMED, SKIN_WRITTEN)
    assert _diagnose(project) == ("configured", [])
    assert ld.strict_mode(ld.parse_config(project / "ledger.config.md"), project)


def test_absent_skin_state_keeps_the_old_shape_guess(tmp_path):
    # Back-compat: projects written before skin_state exists must not change state.
    written = _project(tmp_path / "w", CONFIGURED_REQUIRED, SKIN_WRITTEN)
    assert _diagnose(written)[0] == "configured"
    empty = _project(tmp_path / "e", CONFIGURED_REQUIRED, SKIN_EMPTY)
    assert _diagnose(empty)[0] == "broken"


def test_confirmed_cannot_conjure_a_skin_that_is_not_there(tmp_path):
    # A declaration is believed about rules that exist; it does not create them.
    project = _project(tmp_path, CONFIGURED_REQUIRED + CONFIRMED, SKIN_EMPTY)
    state, problems = _diagnose(project)
    assert state == "broken"
    assert any("confirmed" in p and "empty" in p for p in problems), problems


def test_configured_over_a_draft_skin_is_broken(tmp_path):
    # Claiming configured while the skin is admittedly a draft is the half-state
    # doctor exists to catch: it would run every gate strict on unowned rules.
    project = _project(tmp_path, CONFIGURED_REQUIRED + DRAFT +
                       "project_state:       configured\n", SKIN_WRITTEN)
    state, problems = _diagnose(project)
    assert state == "broken"
    assert any("stood behind" in p for p in problems), problems


def test_a_drafted_project_mid_init_is_not_broken(tmp_path):
    # init fills the config and drafts the skin but never touches project_state, so
    # `pristine` is stale rather than contradictory — not a failure.
    project = _project(tmp_path, CONFIGURED_REQUIRED + DRAFT +
                       "project_state:       pristine\n", SKIN_WRITTEN)
    assert _diagnose(project)[0] == "drafted"


def test_a_drafted_project_exits_0_and_is_not_forced_strict(tmp_path, capsys):
    # Lax postures + drafted must NOT hard-fail: a drafted project is not yet
    # configured, so "configured is strict by definition" does not apply to it.
    project = _project(tmp_path, CONFIGURED_CONFIG + DRAFT, SKIN_WRITTEN)
    assert _run_main(project) == 0
    out = capsys.readouterr().out
    assert "drafted" in out and "lenient" in out


def test_require_configured_rejects_a_drafted_project(tmp_path):
    project = _project(tmp_path, CONFIGURED_REQUIRED + DRAFT, SKIN_WRITTEN)
    assert _run_main(project, "--require-configured") == 1


def test_a_drafted_project_prints_lenient(tmp_path, capsys):
    project = _project(tmp_path, CONFIGURED_REQUIRED + DRAFT, SKIN_WRITTEN)
    assert _run_main(project, "--print-strict") == 0
    assert capsys.readouterr().out.strip() == "lenient"


def test_a_misnamed_ledger_is_named_but_does_not_block(tmp_path):
    proj = _project(tmp_path, PRISTINE_CONFIG, SKIN_EMPTY)
    claims = proj / "literature" / "verified_claims"
    claims.mkdir(parents=True)
    (claims / "TEMPLATE.md").write_text("---\n---\n", encoding="utf-8")
    (claims / "A.md").write_text("---\n---\n", encoding="utf-8")
    config = ld.parse_config(proj / "ledger.config.md")
    assert ld.blocking_problems(config, proj) == []
    assert "rename it a.md" in ld.misnamed_ledger_problems(proj)[0]
    assert _run_main(proj) == 0


def test_one_document_ledgered_twice_blocks_even_a_pristine_project(tmp_path):
    proj = _project(tmp_path, PRISTINE_CONFIG, SKIN_EMPTY)
    claims = proj / "literature" / "verified_claims"
    claims.mkdir(parents=True)
    (claims / "smith_2020.md").write_text('---\ndoi: "10.1/ABC"\n---\n', encoding="utf-8")
    (claims / "smyth_2020.md").write_text(
        '---\ndoi: "https://doi.org/10.1/abc"\n---\n', encoding="utf-8")
    config = ld.parse_config(proj / "ledger.config.md")
    problems = ld.blocking_problems(config, proj)
    assert len(problems) == 1
    assert "smith_2020.md and smyth_2020.md describe the same document" in problems[0]
    assert _run_main(proj) == 1


def _duplicates(tmp_path, fronts: dict[str, str], sources=(), register: str = ""):
    from verify_quotes import duplicate_document_problems
    lit = tmp_path / "literature"
    claims = lit / "verified_claims"
    claims.mkdir(parents=True)
    for key, front in fronts.items():
        (claims / f"{key}.md").write_text(f"---\n{front}---\n", encoding="utf-8")
    for name in sources:
        (lit / name).write_text("<p>x</p>", encoding="utf-8")
    if register:
        (lit / "REGISTER.tsv").write_text(
            "key\tfile\t2\t3\t4\t5\t6\t7\tstatus\n" + register, encoding="utf-8")
    return duplicate_document_problems(claims)


def test_paths_and_url_paths_that_differ_in_case_are_different_documents(tmp_path):
    assert _duplicates(tmp_path, {
        "a": 'file: "literature/A.html"\nurl: "https://archive.example/ABC"\n',
        "b": 'file: "literature/a.html"\nurl: "https://ARCHIVE.example/abc"\n'}) == []


def test_two_unfilled_template_copies_are_not_one_document(tmp_path):
    from pathlib import Path
    template = (Path(__file__).resolve().parents[1] / "literature" / "verified_claims"
                / "TEMPLATE.md").read_text(encoding="utf-8")
    front = template.split("---\n")[1]
    assert _duplicates(tmp_path, {"a": front, "b": front}) == []


def test_a_doi_given_as_a_doi_url_matches_the_doi(tmp_path):
    problems = _duplicates(tmp_path, {
        "a": 'doi: "10.1234/Article"\n',
        "b": 'url: "https://doi.org/10.1234/article"\n',
        "c": 'url: "https://journal.example/paper"\n',
        "d": 'url: "https://www.journal.example/paper/#methods"\n'})
    assert len(problems) == 2
    assert "a.md and b.md" in problems[0] and "c.md and d.md" in problems[1]


def test_chapters_at_one_url_with_their_own_dois_are_different_documents(tmp_path):
    assert _duplicates(tmp_path, {
        "a": 'doi: "10.1/ch1"\nurl: "https://archive.example/book#chapter-1"\n',
        "b": 'doi: "10.1/ch2"\nurl: "https://archive.example/book#chapter-2"\n',
        "c": 'url: "https://repo.example:8443/item/42"\n',
        "d": 'url: "https://repo.example:9443/item/42"\n',
        "e": 'url: "https://[2001:db8::1/article"\n'}) == []


def test_a_shared_url_matches_unless_the_dois_differ(tmp_path):
    assert _duplicates(tmp_path, {
        "a": 'doi: "10.1/x"\nurl: "https://journal.example/paper"\n',
        "b": 'url: "https://journal.example/paper"\n'}) == [
        "a.md and b.md describe the same document (url journal.example/paper); keep one "
        "ledger for it"]


def test_a_file_beneath_a_pmc_article_is_not_the_article(tmp_path):
    assert _duplicates(tmp_path, {
        "a": 'pmcid: "PMC3812051"\n',
        "b": 'url: "https://pmc.ncbi.nlm.nih.gov/articles/PMC3812051/bin/s1.pdf"\n'}) == []


def test_a_default_port_and_a_resolver_link_in_doi_are_spellings(tmp_path):
    problems = _duplicates(tmp_path, {
        "a": 'url: "https://repo.example:443/item/42"\n',
        "b": 'url: "https://repo.example/item/42"\n',
        "c": 'doi: "https://doi.org/10.1234/%61rticle"\n',
        "d": 'url: "https://doi.org/10.1234/article"\n'})
    assert len(problems) == 2
    assert "a.md and b.md" in problems[0] and "c.md and d.md" in problems[1]


def test_arxiv_abstract_pdf_and_doi_name_one_preprint(tmp_path):
    problems = _duplicates(tmp_path, {
        "a": 'url: "https://arxiv.org/abs/1706.03762"\n',
        "b": 'url: "https://arxiv.org/pdf/1706.03762.pdf"\n',
        "c": 'doi: "10.48550/arXiv.1706.03762"\n',
        "d": 'url: "https://arxiv.org/abs/1706.03762v2"\n'})
    assert problems == ["a.md and b.md and c.md and d.md describe the same document "
                        "(arXiv 1706.03762); keep one ledger for it"]


def test_an_arxiv_resolver_link_in_doi_matches_the_pdf(tmp_path):
    assert _duplicates(tmp_path, {
        "a": 'doi: "https://doi.org/10.48550/arXiv.1706.03762"\n',
        "b": 'url: "https://arxiv.org/pdf/1706.03762"\n'}) == [
        "a.md and b.md describe the same document (arXiv 1706.03762); keep one ledger "
        "for it"]


def test_a_pmc_article_url_matches_its_pmcid(tmp_path):
    assert _duplicates(tmp_path, {
        "a": 'pmcid: "PMC3812051"\n',
        "b": 'url: "https://pmc.ncbi.nlm.nih.gov/articles/PMC3812051/"\n'}) == [
        "a.md and b.md describe the same document (pmcid PMC3812051); keep one "
        "ledger for it"]


def test_two_spellings_of_one_file_on_disk_are_one_document(tmp_path):
    (tmp_path / "probe").write_text("x", encoding="utf-8")
    if not (tmp_path / "PROBE").exists():
        pytest.skip("needs a case-insensitive file system")
    problems = _duplicates(tmp_path, {"a": 'file: "literature/a.html"\n',
                                      "b": 'file: "literature/A.html"\n'},
                           sources=("a.html",))
    assert problems == ["a.md and b.md describe the same document "
                        "(file literature/a.html); keep one ledger for it"]


def test_unbound_ledgers_choosing_one_source_are_one_document(tmp_path):
    problems = _duplicates(tmp_path, {"a": "", "b": ""}, sources=("shared.html",),
                           register="a\tshared.html\t\t\t\t\t\t\tdownloaded\n"
                                    "b\tshared.html\t\t\t\t\t\t\tdownloaded\n")
    assert problems == ["a.md and b.md describe the same document "
                        "(file literature/shared.html); keep one ledger for it"]


def test_ledgers_of_different_documents_are_not_duplicates(tmp_path):
    claims = tmp_path / "verified_claims"
    claims.mkdir()
    (claims / "a.md").write_text('---\ndoi: "10.1/a"\nfile: "literature/a.pdf"\n---\n',
                                 encoding="utf-8")
    (claims / "b.md").write_text('---\ndoi: "10.1/b"\nfile: "literature/b.pdf"\n---\n',
                                 encoding="utf-8")
    from verify_quotes import duplicate_document_problems
    assert duplicate_document_problems(claims) == []
