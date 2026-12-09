# Tests for the citation coverage gate. Fixtures are built in tmp_path; no
# fixture touches the git-ignored corpus, so the suite runs in CI.
import json
import subprocess
import sys
from pathlib import Path

import pytest

import check_citations as cc


# --- extract_citations: which styles are caught, which are correctly ignored ---

def test_catches_supported_styles():
    text = ("As Smith et al. 2020 showed, and per Smith & Jones (2019); "
            "see also (Brown 2018) and Green (2017).")
    found = cc.extract_citations(text)
    assert ("smith", "2020", None) in found
    assert ("smith", "2019", None) in found
    assert ("brown", "2018", None) in found
    assert ("green", "2017", None) in found


def test_two_author_does_not_emit_second_surname():
    # "Smith & Jones 2020" is one cite (smith 2020), never a spurious jones 2020.
    found = cc.extract_citations("per Smith & Jones 2020 the result holds")
    assert ("smith", "2020", None) in found
    assert ("jones", "2020", None) not in found


def test_three_author_cite_credits_the_first_author():
    # A ledger is keyed by FIRST author, so a spelled-out list must resolve to it.
    # The "A & B" pattern used to match the TAIL pair here ("Haddad & Larsen 2009"),
    # crediting the middle author: it demanded a haddad_2009 ledger that convention
    # says can never exist, and never checked the real mwangi_2009 ledger at all.
    found = cc.extract_citations("(Mwangi, Haddad & Larsen 2009) advertises a solve")
    assert ("mwangi", "2009", None) in found
    assert ("haddad", "2009", None) not in found
    assert ("larsen", "2009", None) not in found


def test_three_author_cite_with_and_credits_the_first_author():
    # Spelled "and" rather than "&": the single-author pattern used to take the LAST.
    found = cc.extract_citations("Mwangi, Haddad and Larsen (2009) proved it")
    assert ("mwangi", "2009", None) in found
    assert ("larsen", "2009", None) not in found


@pytest.mark.parametrize("text", [
    "Mwangi, Haddad, and Larsen (2009) proved it",     # Oxford comma + "and"
    "Mwangi, Haddad, & Larsen (2009) proved it",       # Oxford comma + "&"
    "Mwangi, Haddad and Larsen (2009) proved it",      # no Oxford comma
    "(Mwangi, Haddad & Larsen 2009) proved it",
])
def test_author_list_credits_the_first_author_whatever_the_conjunction(text):
    # An unsupported punctuation variant does not fail safe: the cite falls through
    # to a narrower pattern that matches the TAIL. The Oxford forms used to credit
    # Larsen — the LAST author — so the real mwangi_2009 ledger went unchecked.
    found = cc.extract_citations(text)
    assert found == {("mwangi", "2009", None)}, text


@pytest.mark.parametrize("text,expected", [
    ("Smith and Jones (2020) showed x", ("smith", "2020", None)),
    ("Smith & Jones (2020) showed x", ("smith", "2020", None)),
    ("Alpha, Beta, Gamma, and Delta (2011) reported", ("alpha", "2011", None)),
    ("Alpha, Beta, Gamma, & Delta (2011) reported", ("alpha", "2011", None)),
])
def test_spelled_conjunction_is_supported_like_the_ampersand(text, expected):
    # "Smith and Jones (2020)" used to credit JONES: the two-author pattern took
    # only "&", so the single-author pattern matched "Jones (2020)".
    assert cc.extract_citations(text) == {expected}, text


def test_long_author_list_credits_the_first_author():
    found = cc.extract_citations("Alpha, Beta, Gamma & Delta (2011) reported")
    assert ("alpha", "2011", None) in found
    assert all(a not in {"beta", "gamma", "delta"} for a, _y, _c in found)


def test_three_author_cite_with_year_comma_and_report_name():
    # A report name, then a parenthesised author list.
    found = cc.extract_citations("WQ-602 (Okafor, Lindqvist & Moreau, 1996) asked")
    assert ("okafor", "1996", None) in found
    assert ("lindqvist", "1996", None) not in found


def test_three_author_cite_keeps_its_claim_ref():
    found = cc.extract_citations("(Mwangi, Haddad & Larsen 2009 #fast-solve) holds")
    assert ("mwangi", "2009", "fast-solve") in found


def test_three_author_cite_emits_exactly_one_citation():
    # Not just "the first author is present" — the list is ONE cite, not three.
    assert len(cc.extract_citations("(Mwangi, Haddad & Larsen 2009)")) == 1


def test_extract_captures_claim_ref_across_forms():
    cases = {
        "(Smith et al. 2020 #c1) holds": ("smith", "2020", "c1"),
        "per Smith & Jones (2019 #rec3)": ("smith", "2019", "rec3"),
        "(Brown 2018 #eff) shows": ("brown", "2018", "eff"),
        "Green (2017 #c2) found": ("green", "2017", "c2"),
    }
    for text, expected in cases.items():
        assert expected in cc.extract_citations(text), text


def test_bare_cite_has_none_claim():
    assert ("smith", "2020", None) in cc.extract_citations("(Smith 2020) holds")


# --- the zero-gated-files guard: green having checked nothing ---

CONFIGURED = {"project_state": "configured",
              "gated_paths": "content/concept_notes/, content/literature_reviews/"}


def test_configured_project_whose_gating_matches_no_prose_blocks(tmp_path):
    # gated_paths naming only empty placeholder directories, while the authored synthesis
    # sits elsewhere, would report "ok — 0 gated file(s) checked" having verified nothing.
    prose = [tmp_path / "inquiry.md", tmp_path / "finding.md"]
    problem = cc.unscanned_prose_problem(CONFIGURED, prose, [])
    assert problem is not None
    assert "matches none of its 2 authored prose file(s)" in problem


def test_bookkeeping_alone_is_not_unscanned_prose(tmp_path):
    # A freshly configured project holds a log and a crosswalk and no prose yet. It has
    # nothing to gate, so it must not be told its gating is wrong — otherwise `init`
    # produces a project that immediately fails `check`.
    machinery = [tmp_path / "content" / n for n in
                 ("log.md", "crosswalk.md", "source_register.md", "source_flow.md")]
    machinery.append(tmp_path / "content" / "_ledger" / "skin_rules.md")
    machinery.append(tmp_path / "content" / "_ledger" / "semantic_health.md")
    assert cc.unscanned_prose_problem(CONFIGURED, machinery, []) is None


def test_prose_beside_bookkeeping_still_blocks(tmp_path):
    # The machinery filter must not swallow the finding: one authored file is enough.
    files = [tmp_path / "content" / "log.md",
             tmp_path / "content" / "_ledger" / "skin_rules.md",
             tmp_path / "content" / "inquiry.md"]
    problem = cc.unscanned_prose_problem(CONFIGURED, files, [])
    assert problem is not None
    assert "1 authored prose file(s)" in problem
    assert "inquiry.md" in problem


@pytest.mark.parametrize("rel,machinery", [
    ("content/log.md", True),
    ("content/crosswalk.md", True),
    ("content/source_register.md", True),
    ("content/source_flow.md", True),
    ("content/_ledger/skin_rules.md", True),
    ("content/_ledger/semantic_health.md", True),
    ("content/inquiry.md", False),
    ("content/finding.md", False),
    ("content/assessments/calibration.md", False),
    ("content/concept_notes/a.md", False),
    ("content/literature_reviews/r.md", False),
])
def test_machinery_classification(tmp_path, rel, machinery):
    assert cc.is_machinery(tmp_path / rel) is machinery, rel


def test_pristine_project_scanning_nothing_is_fine(tmp_path):
    # The kit's own root: content/ ships empty by design, so zero gated files is right.
    config = dict(CONFIGURED, project_state="pristine")
    assert cc.unscanned_prose_problem(config, [tmp_path / "inquiry.md"], []) is None


def test_unfilled_project_state_scanning_nothing_is_fine(tmp_path):
    assert cc.unscanned_prose_problem({"gated_paths": "content/x/"},
                                      [tmp_path / "inquiry.md"], []) is None


def test_a_project_with_no_prose_at_all_is_fine():
    assert cc.unscanned_prose_problem(CONFIGURED, [], []) is None


def test_a_project_that_scans_something_is_fine(tmp_path):
    prose = [tmp_path / "inquiry.md", tmp_path / "log.md"]
    assert cc.unscanned_prose_problem(CONFIGURED, prose, [prose[0]]) is None


def test_gating_nothing_can_be_declared_explicitly(tmp_path):
    # `gated_paths: none` is a declaration; an accident is what this guard is for.
    config = {"project_state": "configured", "gated_paths": "none"}
    assert cc.gated_prefixes(config) == []
    assert cc.unscanned_prose_problem(config, [tmp_path / "inquiry.md"], []) is None


def test_gated_paths_none_is_not_a_literal_prefix():
    # Guard against 'none' silently becoming a path substring that matches nothing.
    assert cc.gated_prefixes({"gated_paths": "none"}) == []
    assert not cc.is_gated("/x/content/none/a.md", cc.gated_prefixes({"gated_paths": "none"}),
                           Path("/x"))


def test_gated_paths_tolerates_a_trailing_comment():
    assert cc.gated_prefixes({"gated_paths": "content/x/  # a note"}) == ["content/x/"]


# --- citation aliases: an accurate surname over an abbreviated ledger key ---

def _claims(tmp_path, *keys):
    d = tmp_path / "verified_claims"
    d.mkdir(parents=True, exist_ok=True)
    for k in keys:
        (d / f"{k}.md").write_text("# ledger\n", encoding="utf-8")
    return d


def test_alias_resolves_a_cite_whose_key_abbreviates_the_surname(tmp_path):
    # Moreau-Laurent et al. (2020) against a ledger keyed moreau_2020: the resolver
    # misses, and the cheap fix — clipping the surname in the prose — lets an internal
    # identifier dictate the bibliography.
    claims = _claims(tmp_path, "moreau_2020")
    aliases = cc.citation_aliases({"citation_aliases": "moreau-laurent_2020 -> moreau_2020"})
    assert cc.ledger_path_for(claims, "moreau-laurent", "2020") is None
    assert cc.ledger_path_for(claims, "moreau-laurent", "2020", aliases).name == "moreau_2020.md"


def test_alias_does_not_disturb_the_canonical_key(tmp_path):
    claims = _claims(tmp_path, "moreau_2020")
    aliases = cc.citation_aliases({"citation_aliases": "moreau-laurent_2020 -> moreau_2020"})
    assert cc.ledger_path_for(claims, "moreau", "2020", aliases).name == "moreau_2020.md"


def test_aliases_parse_several_pairs():
    aliases = cc.citation_aliases(
        {"citation_aliases": "moreau-laurent_2020 -> moreau_2020, okafor_1996 -> wq602_1996"})
    assert aliases == {"moreau-laurent_2020": "moreau_2020",
                       "okafor_1996": "wq602_1996"}


def test_absent_or_placeholder_aliases_are_empty():
    assert cc.citation_aliases({}) == {}
    assert cc.citation_aliases({"citation_aliases": "<cited -> ledger>"}) == {}


def test_alias_shadowing_a_real_ledger_blocks(tmp_path):
    # An alias over a key that already resolves would silently redirect good cites.
    claims = _claims(tmp_path, "moreau_2020", "patel_2021")
    problems = cc.alias_problems({"citation_aliases": "patel_2021 -> moreau_2020"}, claims)
    assert any("must not shadow" in p for p in problems)


def test_alias_to_a_nonexistent_ledger_blocks(tmp_path):
    claims = _claims(tmp_path, "moreau_2020")
    problems = cc.alias_problems({"citation_aliases": "x_2020 -> ghost_1999"}, claims)
    assert any("no ledger named 'ghost_1999'" in p for p in problems)


def test_duplicate_alias_blocks(tmp_path):
    # The dict would keep the last silently; the ambiguity is the finding.
    claims = _claims(tmp_path, "moreau_2020", "patel_2021")
    problems = cc.alias_problems(
        {"citation_aliases": "x_2020 -> moreau_2020, x_2020 -> patel_2021"}, claims)
    assert any("aliased more than once" in p for p in problems)


def test_no_aliases_declared_is_never_a_problem(tmp_path):
    assert cc.alias_problems({}, _claims(tmp_path, "moreau_2020")) == []


def test_alias_does_not_chain(tmp_path):
    # a -> b -> c must not resolve a to c: an alias points at a real ledger only, so
    # no chain (and no cycle) can form.
    claims = _claims(tmp_path, "real_2020")
    aliases = cc.citation_aliases({"citation_aliases": "a_2020 -> b_2020, b_2020 -> real_2020"})
    assert cc.ledger_path_for(claims, "a", "2020", aliases) is None
    assert cc.ledger_path_for(claims, "b", "2020", aliases).name == "real_2020.md"


def test_spelled_and_does_not_turn_year_range_into_citation():
    # Why the conjunction pattern demands whitespace around "and" and a capitalised
    # surname either side: a year range is the form closest to a two-author cite.
    assert cc.extract_citations("between 2018 and 2020") == set()
    assert cc.extract_citations("The work ran between 2018 and 2020 at the lab.") == set()


def test_ignores_bare_year_running_text():
    # No parenthesis touching the year → not a single-author citation.
    text = "Since 2020 the field changed, and by 2019 it was clear, see Figure 2020."
    assert cc.extract_citations(text) == set()


def test_stopwords_and_non_year_numbers():
    text = "see Section (Table 2020) and (Model 4096) and (Figure 2018)"
    found = cc.extract_citations(text)
    # 4096 is not a 19xx/20xx year; Table/Figure are stopwords.
    assert found == set()


# --- gating ---

def test_gated_prefixes_default_when_placeholder():
    assert cc.gated_prefixes({"gated_paths": "<placeholder>"}) == cc.DEFAULT_GATED
    assert cc.gated_prefixes({}) == cc.DEFAULT_GATED


def test_gated_prefixes_parsed():
    prefixes = cc.gated_prefixes({"gated_paths": "content/notes/, content/reviews/"})
    assert prefixes == ["content/notes/", "content/reviews/"]


def test_is_gated_excludes_verified_claims(tmp_path):
    assert cc.is_gated("content/concept_notes/x.md", cc.DEFAULT_GATED, tmp_path)
    assert not cc.is_gated("literature/verified_claims/smith_2020.md", cc.DEFAULT_GATED, tmp_path)
    assert not cc.is_gated("content/_ledger/skin_rules.md", cc.DEFAULT_GATED, tmp_path)


def test_scope_is_read_relative_to_the_project_whole_components_at_a_time(tmp_path):
    root = tmp_path / "verified_claims" / "project"
    (root / "content" / "concept_notes").mkdir(parents=True)
    gated = lambda p: cc.is_gated(str(p), cc.DEFAULT_GATED, root)
    assert gated(root / "content" / "concept_notes" / "x.md")       # ancestor is not scope
    assert gated(root / "content" / "Concept_Notes" / "x.md")       # case only gates more
    assert not gated(root / "content" / "notcontent" / "concept_notes" / "x.md")
    assert not gated(root / "x" / "content" / "concept_notes" / "x.md")
    assert not gated(root / "content" / "concept_notes" / ".." / "crosswalk.md")
    assert not gated(tmp_path / "elsewhere" / "content" / "concept_notes" / "x.md")


@pytest.mark.parametrize("path", ["content/finding.md", "content/assessments/notes.md"])
def test_the_finding_and_assessment_prose_are_gated_by_default(tmp_path, path):
    assert cc.is_gated(path, cc.DEFAULT_GATED, tmp_path)
    shipped = cc.gated_prefixes(cc.parse_config(Path(cc.__file__).parents[1] / "ledger.config.md"))
    assert cc.is_gated(path, shipped, tmp_path)


def _gate(root, *args, stdin=None):
    return subprocess.run(
        [sys.executable, str(Path(cc.__file__)), "--no-corpus",
         "--config", str(root / "ledger.config.md"),
         "--literature-dir", str(root / "literature"), *args],
        input=stdin, capture_output=True, text=True, cwd=root)


def test_the_full_scan_reads_every_gated_entry_whatever_it_is_pointed_at(tmp_path):
    (tmp_path / "ledger.config.md").write_text(
        "gated_paths: drafts/, content/finding.md\n", encoding="utf-8")
    (tmp_path / "content").mkdir()
    (tmp_path / "content" / "finding.md").write_text("A finding.\n", encoding="utf-8")
    (tmp_path / "drafts").mkdir()
    (tmp_path / "drafts" / "chapter.md").write_text("Result [@missing:x].\n", encoding="utf-8")
    assert _gate(tmp_path, "content").returncode == 1


@pytest.mark.parametrize("entry, folder", [("./drafts/", "drafts"), ("drafts/", "Drafts")])
def test_discovery_reads_entries_as_scope_does(tmp_path, entry, folder):
    (tmp_path / "ledger.config.md").write_text(f"gated_paths: {entry}\n", encoding="utf-8")
    (tmp_path / "content").mkdir()
    (tmp_path / folder).mkdir()
    (tmp_path / folder / "chapter.md").write_text("Result [@missing:x].\n", encoding="utf-8")
    assert _gate(tmp_path, "content").returncode == 1


def test_scope_and_discovery_judge_a_link_by_where_it_points(tmp_path):
    (tmp_path / "ledger.config.md").write_text("gated_paths: drafts/\n", encoding="utf-8")
    (tmp_path / "drafts").mkdir()
    (tmp_path / "content").mkdir()
    (tmp_path / "drafts" / "finding.txt").write_text("[@missing:x]\n", encoding="utf-8")
    (tmp_path / "drafts" / "real.md").write_text("[@missing:y]\n", encoding="utf-8")
    (tmp_path / "content" / "finding.md").symlink_to(tmp_path / "drafts" / "finding.txt")
    (tmp_path / "content" / "into.md").symlink_to(tmp_path / "drafts" / "real.md")
    root = tmp_path.resolve()
    assert not cc.is_gated(str(tmp_path / "content" / "finding.md"), ["drafts/"], root)
    assert cc.is_gated(str(tmp_path / "content" / "into.md"), ["drafts/"], root)
    found = {f.resolve() for f in cc.gated_files(["drafts/"], root)}
    assert found == {(tmp_path / "drafts" / "real.md").resolve()}


@pytest.mark.parametrize("entry, reason", [
    ("alias/", "passes through a link"),
    ("alias/new/", "passes through a link"),
    ("alias/new.md", "passes through a link"),
    ("alias/../drafts/", "plain path"),
    ("content/../drafts/", "plain path"),
    ("../outside/", "plain path"),
    ("/abs/", "plain path"),
    (".", "plain path"),
    ("literature/verified_claims/", "never gated prose"),
    ("content/finding.md", "passes through a link"),
])
def test_an_entry_the_gate_cannot_read_is_reported_and_gates_nothing(tmp_path, entry, reason):
    (tmp_path / "outside" / "child").mkdir(parents=True)
    project = tmp_path / "project"
    (project / "drafts").mkdir(parents=True)
    (project / "content").mkdir()
    (project / "literature" / "verified_claims").mkdir(parents=True)
    (project / "alias").symlink_to(tmp_path / "outside" / "child")
    (tmp_path / "outside" / "finding.md").write_text("[@missing:x]\n", encoding="utf-8")
    (project / "content" / "finding.md").symlink_to(tmp_path / "outside" / "finding.md")
    root = project.resolve()
    [problem] = cc.entry_problems([entry], root)
    assert problem.startswith(f"{entry}: ") and reason in problem
    assert cc.gated_scopes([entry], root) == []


@pytest.mark.parametrize("declared", ["alias/, content/finding.md", ",", " , ,"])
def test_a_scope_the_gate_cannot_read_blocks_the_scan_in_any_state(tmp_path, declared):
    (tmp_path / "ledger.config.md").write_text(f"gated_paths: {declared}\n", encoding="utf-8")
    (tmp_path / "content").mkdir()
    (tmp_path / "drafts").mkdir()
    (tmp_path / "alias").symlink_to(tmp_path / "drafts")
    (tmp_path / "content" / "finding.md").write_text("plain\n", encoding="utf-8")
    done = _gate(tmp_path, "content")
    assert done.returncode == 1
    assert "gated_paths" in done.stderr


def test_a_missing_entry_blocks_the_scan_in_any_state(tmp_path):
    (tmp_path / "ledger.config.md").write_text("gated_paths: drafts/, content/finding.md\n",
                                               encoding="utf-8")
    (tmp_path / "content").mkdir()
    (tmp_path / "content" / "finding.md").write_text("plain\n", encoding="utf-8")
    done = _gate(tmp_path, "content")
    assert done.returncode == 1 and "drafts/: does not exist" in done.stderr


def test_an_unwritten_optional_surface_does_not_block_the_scan(tmp_path):
    (tmp_path / "ledger.config.md").write_text(
        "gated_paths: content/notes/, content/finding.md, content/assessments/\n",
        encoding="utf-8")
    (tmp_path / "content" / "notes").mkdir(parents=True)
    assert _gate(tmp_path, "content").returncode == 0


def test_a_path_starting_with_an_angle_bracket_is_a_path(tmp_path):
    assert cc.gated_prefixes({"gated_paths": "<drafts>/"}) == ["<drafts>/"]
    assert cc.gated_prefixes({"gated_paths": "<dirs to gate>"}) == cc.DEFAULT_GATED
    (tmp_path / "ledger.config.md").write_text("gated_paths: <drafts>/\n", encoding="utf-8")
    (tmp_path / "<drafts>").mkdir()
    (tmp_path / "<drafts>" / "x.md").write_text("[@missing:x]\n", encoding="utf-8")
    assert _gate(tmp_path, "content").returncode == 1


def test_a_bare_angle_bracket_entry_naming_a_real_folder_fails_the_scan(tmp_path):
    (tmp_path / "ledger.config.md").write_text("gated_paths: <drafts>\n", encoding="utf-8")
    (tmp_path / "<drafts>").mkdir()
    (tmp_path / "<drafts>" / "x.md").write_text("[@missing:x]\n", encoding="utf-8")
    done = _gate(tmp_path, "content")
    assert done.returncode == 1 and "unfilled template value" in done.stderr


def test_a_bare_angle_bracket_entry_matches_its_folder_with_case_ignored(tmp_path):
    (tmp_path / "ledger.config.md").write_text("gated_paths: <DRAFTS>\n", encoding="utf-8")
    (tmp_path / "<drafts>").mkdir()
    (tmp_path / "<drafts>" / "x.md").write_text("[@missing:x]\n", encoding="utf-8")
    done = _gate(tmp_path, "content")
    assert done.returncode == 1 and "unfilled template value" in done.stderr


def test_an_unreadable_gated_folder_fails_the_scan(tmp_path, monkeypatch):
    (tmp_path / "ledger.config.md").write_text("gated_paths: notes/\n", encoding="utf-8")
    (tmp_path / "notes" / "deep").mkdir(parents=True)

    def refuse(path, *args, **kwargs):
        raise PermissionError(13, "Permission denied", str(path))

    monkeypatch.setattr(cc.os, "scandir", refuse)
    with pytest.raises(PermissionError):
        cc.gated_files(["notes/"], tmp_path.resolve())


def test_a_value_naming_no_entry_falls_back_to_the_default():
    assert cc.gated_prefixes({"gated_paths": ","}) == cc.DEFAULT_GATED
    assert cc.gated_prefixes({"gated_paths": "none"}) == []


def test_a_folder_named_like_a_markdown_file_gates_its_contents(tmp_path):
    (tmp_path / "ledger.config.md").write_text("gated_paths: content/folder.md\n",
                                               encoding="utf-8")
    (tmp_path / "content" / "folder.md").mkdir(parents=True)
    (tmp_path / "content" / "folder.md" / "child.md").write_text("[@missing:x]\n",
                                                                 encoding="utf-8")
    assert _gate(tmp_path, "content").returncode == 1


def test_folders_differing_only_in_case_are_all_gated(tmp_path):
    if (tmp_path / "probe").mkdir() or (tmp_path / "PROBE").exists():
        pytest.skip("case-insensitive filesystem")
    (tmp_path / "ledger.config.md").write_text("gated_paths: drafts/\n", encoding="utf-8")
    (tmp_path / "content").mkdir()
    for folder, text in (("drafts", "plain\n"), ("Drafts", "Result [@missing:x].\n")):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "x.md").write_text(text, encoding="utf-8")
    assert len(cc.gated_files(["drafts/"], tmp_path.resolve())) == 2
    assert _gate(tmp_path, "content").returncode == 1


def test_a_new_file_under_an_unwritten_plain_entry_is_gated_at_write_time(tmp_path):
    (tmp_path / "ledger.config.md").write_text("gated_paths: drafts/new/\n", encoding="utf-8")
    (tmp_path / "drafts").mkdir()
    done = _gate(tmp_path, "--stdin", "--path", "drafts/new/note.md", stdin="[@missing:x]\n")
    assert done.returncode == 1


def test_a_project_without_content_is_still_scanned(tmp_path):
    (tmp_path / "ledger.config.md").write_text("gated_paths: drafts/\n", encoding="utf-8")
    (tmp_path / "drafts").mkdir()
    (tmp_path / "drafts" / "x.md").write_text("Result [@missing:x].\n", encoding="utf-8")
    assert _gate(tmp_path, "content").returncode == 1
    assert _gate(tmp_path).returncode == 1


def test_an_ungated_alias_never_stands_in_for_a_gated_file(tmp_path):
    (tmp_path / "ledger.config.md").write_text("gated_paths: content/finding.md\n",
                                               encoding="utf-8")
    finding = tmp_path / "content" / "finding.md"
    finding.parent.mkdir()
    finding.write_text("Result [@missing:x].\n", encoding="utf-8")
    (tmp_path / "alias.json").symlink_to(finding)
    assert _gate(tmp_path, "alias.json").returncode == 1


def test_a_relative_edit_path_is_read_from_the_project(tmp_path):
    project = tmp_path / "project"
    (project / "content").mkdir(parents=True)
    (project / "ledger.config.md").write_text("gated_paths: content/\n", encoding="utf-8")
    (project / "content" / "finding.md").write_text("Write \\[@missing:x].\n", encoding="utf-8")
    done = subprocess.run(
        [sys.executable, str(Path(cc.__file__)), "--no-corpus", "--stdin", "--edit",
         "--config", str(project / "ledger.config.md"),
         "--literature-dir", str(project / "literature"), "--path", "content/finding.md"],
        input=json.dumps({"old_string": "\\[", "new_string": "["}),
        capture_output=True, text=True, cwd=tmp_path)
    assert done.returncode == 1


@pytest.mark.parametrize("payload, expected", [
    ({"old_string": "A\r\n\\", "new_string": ""}, "[@missing:x]"),
    ({"old_string": "z", "new_string": "[@b:y]"}, "A\r\n\\[@missing:x]\n[@b:y]"),
    ({"edits": [{"old_string": "\\[", "new_string": "["}]}, "A\r\n[@missing:x]"),
])
def test_edited_text_splices_like_the_edit_tool(tmp_path, payload, expected):
    note = tmp_path / "n.md"
    note.write_bytes(b"A\r\n\\[@missing:x]")
    assert cc.edited_text(note, json.dumps(payload)) == expected


def test_a_duplicate_match_is_checked_with_the_text_it_would_write(tmp_path):
    note = tmp_path / "n.md"
    note.write_text("a a", encoding="utf-8")
    assert "[@b:y]" in cc.edited_text(note, json.dumps({"old_string": "a", "new_string": "[@b:y]"}))


@pytest.mark.parametrize("payload", ["not json", "[1]"])
def test_a_malformed_edit_payload_fails_closed(tmp_path, payload):
    (tmp_path / "ledger.config.md").write_text("gated_paths: content/\n", encoding="utf-8")
    (tmp_path / "content").mkdir()
    done = _gate(tmp_path, "--stdin", "--edit", "--path", "content/finding.md", stdin=payload)
    assert done.returncode == 2


def test_a_linked_config_leaves_the_project_where_the_link_is(tmp_path):
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "ledger.config.md").write_text("gated_paths: content/finding.md\n",
                                             encoding="utf-8")
    project = tmp_path / "project"
    (project / "content").mkdir(parents=True)
    (project / "ledger.config.md").symlink_to(shared / "ledger.config.md")
    done = _gate(project, "--stdin", "--path", str(project / "content" / "finding.md"),
                 stdin="Result [@missing:x].\n")
    assert done.returncode == 1


def test_an_edit_is_checked_as_the_file_it_leaves(tmp_path):
    (tmp_path / "ledger.config.md").write_text("gated_paths: content/\n", encoding="utf-8")
    note = tmp_path / "content" / "finding.md"
    note.parent.mkdir()
    note.write_text("Write \\[@missing:x] here.\n", encoding="utf-8")
    unescape = json.dumps({"old_string": "\\[", "new_string": "["})
    keep = json.dumps({"old_string": "here", "new_string": "there"})
    assert _gate(tmp_path, "--stdin", "--edit", "--path", str(note), stdin=unescape).returncode == 1
    assert _gate(tmp_path, "--stdin", "--edit", "--path", str(note), stdin=keep).returncode == 0


@pytest.mark.parametrize("name, gated", [("x.MD", True), ("r.assess.json", False),
                                         ("notes.txt", False)])
def test_only_markdown_files_are_prose(tmp_path, name, gated):
    assert cc.is_gated(f"content/assessments/{name}", cc.DEFAULT_GATED, tmp_path) is gated


def test_an_entry_naming_a_file_gates_that_file_alone(tmp_path):
    assert cc.is_gated("content/finding.md", ["content/finding.md"], tmp_path)
    assert not cc.is_gated("content/finding.md/chapter.md", ["content/finding.md"], tmp_path)


def test_discovery_finds_an_upper_case_extension(tmp_path):
    (tmp_path / "ledger.config.md").write_text("gated_paths: content/\n", encoding="utf-8")
    (tmp_path / "content").mkdir()
    (tmp_path / "content" / "x.MD").write_text("Result [@missing:x].\n", encoding="utf-8")
    assert _gate(tmp_path, "content").returncode == 1


def test_a_link_is_judged_by_where_it_leads(tmp_path):
    notes = tmp_path / "content" / "concept_notes"
    notes.mkdir(parents=True)
    (notes / "real.md").write_text("x", encoding="utf-8")
    (tmp_path / "content" / "finding.md").symlink_to(notes / "real.md")
    assert cc.is_gated("content/finding.md", cc.DEFAULT_GATED, tmp_path)
    assert cc.is_gated(str(tmp_path / "content" / "finding.md"), cc.DEFAULT_GATED, tmp_path)


def test_the_write_hook_gates_a_project_under_a_verified_claims_folder(tmp_path):
    root = tmp_path / "verified_claims" / "project"
    (root / "content" / "concept_notes").mkdir(parents=True)
    (root / "ledger.config.md").write_text("project_state: pristine\n", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(Path(cc.__file__)), "--stdin", "--no-corpus",
         "--path", str(root / "content" / "concept_notes" / "x.md"),
         "--config", str(root / "ledger.config.md"),
         "--literature-dir", str(root / "literature")],
        input="Result [@missing:x].\n", capture_output=True, text=True)
    assert result.returncode == 1, result.stderr


# --- numeric detection ---

def test_numeric_markers_detected():
    assert cc.find_numeric_markers("as shown previously [42] and also [7, 9]")
    assert cc.find_numeric_markers("the method.⁵⁴ was applied")
    assert cc.find_numeric_markers("as shown previously⁴² in the work")


def test_maths_superscripts_not_flagged():
    # Exponents on a single variable / Greek letter / closing paren are NOT
    # citation markers.
    assert not cc.find_numeric_markers("scales as κ² in the regime")
    assert not cc.find_numeric_markers("the bound is O(log N)³ overall")
    assert not cc.find_numeric_markers("complexity N² in the worst case")


# --- ledger / paper presence against a tmp corpus ---

LEDGER_TWO_CLAIMS = (
    "# Verified Claims — Smith et al. (2020)\n\n"
    "## Claim 1: efficiency\n\n> \"a verbatim quote about efficiency from the paper\"\n\n"
    "**ID:** efficiency\n**Location:** Results\n\n"
    "## Claim 2: scaling\n\n> \"a verbatim quote about scaling from the paper\"\n\n"
    "**Location:** Discussion\n"
)


def _tmp_corpus(tmp_path, with_paper=False, with_ledger=False, ledger_body="x" * 600):
    (tmp_path / "verified_claims").mkdir()
    if with_paper:
        (tmp_path / "smith_2020.html").write_text("x" * 600, encoding="utf-8")
    if with_ledger:
        (tmp_path / "verified_claims" / "smith_2020.md").write_text(
            ledger_body, encoding="utf-8")
    return tmp_path


def _token_corpus(tmp_path, body=LEDGER_TWO_CLAIMS, paper=True, ledger=True):
    """A project with literature/verified_claims/smith_2020.md binding its source."""
    lit = tmp_path / "literature"
    (lit / "verified_claims").mkdir(parents=True)
    if paper:
        (lit / "smith_2020.html").write_text("x" * 600, encoding="utf-8")
    if ledger:
        (lit / "verified_claims" / "smith_2020.md").write_text(
            '---\nfile: "literature/smith_2020.html"\n---\n\n' + body, encoding="utf-8")
    return lit


def _claim_problems(lit, citation="per [@smith_2020:x]", check_papers=False):
    return cc.check_text(citation, "x.md", lit, check_papers=check_papers)[2]


@pytest.mark.parametrize("quote", ['> ""', '> "  "', '> "—"', '> "x"',
                                   '> "too short ... to assert"'])
def test_a_claim_whose_quotation_is_empty_cannot_be_cited(tmp_path, quote):
    lit = _token_corpus(tmp_path, body=f"## Claim 1\n\n{quote}\n\n**ID:** x\n")
    cp = _claim_problems(lit)
    assert len(cp) == 1 and "carries no quotation the quote check can assert" in cp[0]


def test_an_id_must_be_one_whole_slug(tmp_path):
    lit = _token_corpus(tmp_path, body='## Claim 1\n\n> "a real quotation here"\n\n'
                                        "**ID:** x.y\n")
    cp = _claim_problems(lit)
    assert len(cp) == 1 and "not one slug" in cp[0]


def test_a_claim_declaring_two_ids_cannot_be_cited(tmp_path):
    lit = _token_corpus(tmp_path, body='## Claim 1\n\n> "a real quotation here"\n\n'
                                        "**ID:** y\n**ID:** x\n")
    for slug in ("x", "y"):
        cp = _claim_problems(lit, f"per [@smith_2020:{slug}]")
        assert len(cp) == 1 and "more than one **ID:**" in cp[0], slug


def _register(lit, key, filename):
    header = "\t".join(["key", "filename"] + [f"c{i}" for i in range(7)])
    row = "\t".join([key, filename, "", "", "", "", "", "", "verified"])
    (lit / "REGISTER.tsv").write_text(header + "\n" + row + "\n", encoding="utf-8")


def test_an_extract_bound_as_its_own_source_is_no_source(tmp_path):
    lit = _token_corpus(tmp_path, paper=False)
    ledger = lit / "verified_claims" / "smith_2020.md"
    ledger.write_text(ledger.read_text(encoding="utf-8").replace(
        "literature/smith_2020.html", "literature/extracted/smith_2020.txt"), encoding="utf-8")
    (lit / "extracted").mkdir()
    (lit / "extracted" / "smith_2020.txt").write_text("x" * 600, encoding="utf-8")
    for check_papers in (True, False):
        mp, _ml, cp = cc.check_text("per [@smith_2020:efficiency]", "x.md", lit,
                                    check_papers=check_papers)
        assert mp == [] and len(cp) == 1 and "its source binding is refused" in cp[0]


def test_a_corpus_of_htm_sources_counts_as_a_corpus(tmp_path):
    lit = tmp_path / "literature"
    lit.mkdir()
    assert not cc.corpus_present(lit)
    (lit / "a.htm").write_text("x", encoding="utf-8")
    assert cc.corpus_present(lit)


def test_an_uppercase_suffix_counts_as_a_corpus(tmp_path):
    lit = tmp_path / "literature"
    lit.mkdir()
    (tmp_path / "real.html").write_text("x", encoding="utf-8")
    (lit / "a.HTM").symlink_to(tmp_path / "real.html")
    assert cc.corpus_present(lit)


def test_a_bound_source_outside_literature_counts_as_a_corpus(tmp_path):
    lit = tmp_path / "literature"
    (lit / "verified_claims").mkdir(parents=True)
    (lit / "verified_claims" / "a.md").write_text('---\nfile: "papers/a.html"\n---\n',
                                                 encoding="utf-8")
    assert not cc.corpus_present(lit)
    (tmp_path / "papers").mkdir()
    (tmp_path / "papers" / "a.html").write_text("x", encoding="utf-8")
    assert cc.corpus_present(lit)


def test_a_ledger_is_found_only_under_its_own_spelling(tmp_path):
    claims = tmp_path / "verified_claims"
    claims.mkdir()
    (claims / "a.MD").write_text("---\n---\n", encoding="utf-8")
    assert cc.token_ledger(claims, "a") is None
    (claims / "b.md").write_text("---\n---\n", encoding="utf-8")
    assert cc.token_ledger(claims, "b") == claims / "b.md"
    (claims / "TEMPLATE.md").write_text("---\n---\n", encoding="utf-8")
    assert cc.token_ledger(claims, "TEMPLATE") is None


def test_a_directory_with_a_source_suffix_is_not_a_corpus(tmp_path):
    lit = tmp_path / "literature"
    (lit / "cache.pdf").mkdir(parents=True)
    assert not cc.corpus_present(lit)


def test_an_unfilled_template_binding_does_not_count_as_a_corpus(tmp_path):
    lit = tmp_path / "literature"
    (lit / "verified_claims").mkdir(parents=True)
    (lit / "verified_claims" / "TEMPLATE.md").write_text(
        '---\nfile: "literature/<author>_<year>.html"\n---\n', encoding="utf-8")
    assert not cc.corpus_present(lit)


def test_a_binding_with_angle_brackets_is_never_read_as_unset(tmp_path):
    lit = _token_corpus(tmp_path, paper=False)
    ledger = lit / "verified_claims" / "smith_2020.md"
    ledger.write_text(ledger.read_text(encoding="utf-8").replace(
        "literature/smith_2020.html", "<papers>/source.html"), encoding="utf-8")
    (lit / "smith_2020.pdf").write_text("x" * 600, encoding="utf-8")
    _register(lit, "smith_2020", "smith_2020.pdf")
    cp = cc.check_text("per [@smith_2020:efficiency]", "x.md", lit, check_papers=True)[2]
    assert len(cp) == 1 and "unfilled template value" in cp[0]


def test_a_source_alias_to_another_extract_is_no_source(tmp_path):
    lit = _token_corpus(tmp_path, paper=False)
    (lit / "extracted").mkdir()
    (lit / "extracted" / "other.txt").write_text("x" * 600, encoding="utf-8")
    (lit / "smith_2020.html").symlink_to(lit / "extracted" / "other.txt")
    mp = cc.check_text("per [@smith_2020:efficiency]", "x.md", lit, check_papers=True)[0]
    assert len(mp) == 1 and "passes through a link" in mp[0]


def test_a_register_row_naming_an_extract_cannot_stand_in(tmp_path):
    lit = _token_corpus(tmp_path, paper=False)
    ledger = lit / "verified_claims" / "smith_2020.md"
    ledger.write_text(ledger.read_text(encoding="utf-8").replace(
        'file: "literature/smith_2020.html"\n', ""), encoding="utf-8")
    (lit / "extracted").mkdir()
    (lit / "extracted" / "smith_2020.txt").write_text("x" * 600, encoding="utf-8")
    _register(lit, "smith_2020", "extracted/smith_2020.txt")
    mp = cc.check_text("per [@smith_2020:efficiency]", "x.md", lit, check_papers=True)[0]
    assert len(mp) == 1
    (lit / "smith_2020.html").write_text("x" * 600, encoding="utf-8")
    _register(lit, "smith_2020", "smith_2020.html")
    assert cc.check_text("per [@smith_2020:efficiency]", "x.md", lit, check_papers=True)[0] == []


def test_a_declared_binding_decides_and_a_register_row_cannot_stand_in(tmp_path):
    lit = _token_corpus(tmp_path, paper=False)
    _register(lit, "smith_2020", "smith_2020.html")
    mp = cc.check_text("per [@smith_2020:efficiency]", "x.md", lit, check_papers=True)[0]
    assert len(mp) == 1


def test_a_register_row_counts_only_when_its_file_is_on_disk(tmp_path):
    lit = _token_corpus(tmp_path, paper=False)
    ledger = lit / "verified_claims" / "smith_2020.md"
    ledger.write_text(LEDGER_TWO_CLAIMS, encoding="utf-8")      # no file: binding
    _register(lit, "smith_2020", "smith_2020.html")
    assert len(cc.check_text("per [@smith_2020:efficiency]", "x.md", lit, True)[0]) == 1
    (lit / "smith_2020.html").write_text("x" * 600, encoding="utf-8")
    assert cc.check_text("per [@smith_2020:efficiency]", "x.md", lit, True)[0] == []


@pytest.mark.parametrize("before", [
    "``` inline code ```\n",
    "one stray ` here\n\n",
    "[label](https://example.org/<!--)\n",
    "\\<!-- not a comment\n",
    "\\` ",
    "<!-- https://example.org/-->\n",
])
def test_markup_before_a_citation_cannot_hide_it(tmp_path, before):
    lit = _token_corpus(tmp_path, ledger=False)
    text = before + "the claim [@smith_2020:efficiency]\n\nanother ` stray\n"
    ml = cc.check_text(text, "x.md", lit, check_papers=False)[1]
    assert len(ml) == 1, before


def test_check_text_missing_ledger(tmp_path):
    lit = _token_corpus(tmp_path, ledger=False)
    mp, ml, cp = cc.check_text("per [@smith_2020:efficiency]", "x.md", lit, check_papers=True)
    assert mp == [] and cp == [] and len(ml) == 1 and "smith_2020.md" in ml[0]


def test_check_text_missing_paper(tmp_path):
    lit = _token_corpus(tmp_path, paper=False)
    mp, ml, cp = cc.check_text("per [@smith_2020:efficiency]", "x.md", lit, check_papers=True)
    assert len(mp) == 1 and ml == [] and cp == []


def test_check_text_no_corpus_skips_paper(tmp_path):
    lit = _token_corpus(tmp_path, paper=False)
    assert cc.check_text("per [@smith_2020:efficiency]", "x.md", lit,
                         check_papers=False) == ([], [], [])


def test_check_text_fully_covered(tmp_path):
    lit = _token_corpus(tmp_path)
    assert cc.check_text("per [@smith_2020:efficiency]", "x.md", lit,
                         check_papers=True) == ([], [], [])


def test_another_ledgers_source_is_not_this_ones(tmp_path):
    lit = _token_corpus(tmp_path, paper=False)
    (lit / "smith_2020b.html").write_text("x" * 600, encoding="utf-8")
    mp, _, _ = cc.check_text("per [@smith_2020:efficiency]", "x.md", lit, check_papers=True)
    assert len(mp) == 1


# --- claim granularity (Layer 2b): a token names a declared **ID:** ---

def test_ledger_claim_ids_ordinal_and_alias(tmp_path):
    lit = _token_corpus(tmp_path)
    ids = cc.ledger_claim_ids(lit / "verified_claims" / "smith_2020.md")
    assert {"c1", "c2", "efficiency"} <= ids


def test_a_declared_id_passes_and_an_ordinal_does_not(tmp_path):
    lit = _token_corpus(tmp_path)
    assert cc.check_text("per [@smith_2020:efficiency]", "x.md", lit,
                         check_papers=False)[2] == []
    for slug in ("c1", "c2", "c9"):
        cp = cc.check_text(f"per [@smith_2020:{slug}]", "x.md", lit, check_papers=False)[2]
        assert len(cp) == 1 and f"**ID:** {slug}" in cp[0], slug


def test_cite_to_a_claim_without_a_quote_fails(tmp_path):
    body = ("## Claim 1: quoted\n\n> \"a verbatim quote about the first claim here\"\n\n"
            "**ID:** quoted\n\n## Claim 2: unquoted\n\n> a note, not a quotation\n\n"
            "**ID:** unquoted\n")
    lit = _token_corpus(tmp_path, body=body)
    assert cc.check_text("per [@smith_2020:quoted]", "x.md", lit, check_papers=False)[2] == []
    cp = cc.check_text("per [@smith_2020:unquoted]", "x.md", lit, check_papers=False)[2]
    assert len(cp) == 1 and "carries no quotation" in cp[0]


def test_a_ledger_with_a_fenced_example_fails_the_cite(tmp_path):
    body = ("## Claim 1: example only\n\n```\n> \"a verbatim quote shown as grammar\"\n```\n\n"
            "**ID:** fenced\n")
    lit = _token_corpus(tmp_path, body=body)
    cp = cc.check_text("per [@smith_2020:fenced]", "x.md", lit, check_papers=False)[2]
    assert len(cp) == 1 and "no code example or raw HTML" in cp[0]


def test_an_id_two_claims_declare_names_no_claim(tmp_path):
    body = ("## Claim 1: a\n\n> \"a verbatim quote about the first claim here\"\n\n**ID:** same\n\n"
            "## Claim 2: b\n\n> \"a verbatim quote about the second claim here\"\n\n**ID:** same\n")
    lit = _token_corpus(tmp_path, body=body)
    cp = cc.check_text("per [@smith_2020:same]", "x.md", lit, check_papers=False)[2]
    assert len(cp) == 1 and "more than one claim" in cp[0]


def test_a_claim_declaring_c1_is_named_by_it(tmp_path):
    body = ("## Claim 1: first\n\n> \"a verbatim quote about the first claim here\"\n\n"
            "**ID:** first\n\n## Claim 2: named c1\n\n> a note only\n\n**ID:** c1\n")
    lit = _token_corpus(tmp_path, body=body)
    cp = cc.check_text("per [@smith_2020:c1]", "x.md", lit, check_papers=False)[2]
    assert len(cp) == 1 and "carries no quotation" in cp[0]


def test_a_quoted_claim_declaring_c1_passes(tmp_path):
    body = ("## Claim 1: a\n\n> \"a verbatim quote about the first claim here\"\n\n"
            "**ID:** c1\n**Location:** Results\n")
    lit = _token_corpus(tmp_path, body=body)
    assert cc.check_text("per [@smith_2020:c1]", "x.md", lit, check_papers=False)[2] == []


def test_a_lettered_sibling_cannot_answer_for_a_key(tmp_path):
    lit = _token_corpus(tmp_path, ledger=False)
    (lit / "verified_claims" / "smith_2020b.md").write_text(LEDGER_TWO_CLAIMS, encoding="utf-8")
    _, ml, _ = cc.check_text("per [@smith_2020:efficiency]", "x.md", lit, check_papers=False)
    assert len(ml) == 1


def test_a_retired_claim_ids_line_does_not_loosen_a_token(tmp_path, monkeypatch):
    lit = _token_corpus(tmp_path)
    cfg = tmp_path / "ledger.config.md"
    cfg.write_text("gated_paths: content/concept_notes/\nclaim_ids: off\n", encoding="utf-8")
    assert _run_main_stdin(monkeypatch, "per [@smith_2020:c2]",
                           _gated_stdin_argv(lit, cfg)) == 1


def test_token_gate_end_to_end(tmp_path, monkeypatch):
    lit = _token_corpus(tmp_path)
    cfg = tmp_path / "ledger.config.md"
    cfg.write_text("gated_paths: content/concept_notes/\n", encoding="utf-8")
    argv = _gated_stdin_argv(lit, cfg)
    assert _run_main_stdin(monkeypatch, "per [@smith_2020:c2]", argv) == 1
    assert _run_main_stdin(monkeypatch, "per [@smith_2020:efficiency]", argv) == 0
    assert _run_main_stdin(monkeypatch, "per [@smith_2020 efficiency]", argv) == 1


# --- author–year citations: no token, so never checked ---

def test_an_author_year_citation_naming_a_claim_blocks_with_its_token(tmp_path):
    lit = _token_corpus(tmp_path)
    cp = cc.check_text("per (Smith et al. 2020 #efficiency)", "x.md", lit,
                       check_papers=False)[2]
    assert len(cp) == 1 and "write [@smith_2020:efficiency]" in cp[0]


def test_an_author_year_hint_never_names_a_misnamed_ledger(tmp_path):
    lit = _token_corpus(tmp_path)
    claims = lit / "verified_claims"
    (claims / "smith_2020.md").rename(claims / "smith_2020.MD.tmp")
    (claims / "smith_2020.MD.tmp").rename(claims / "smith_2020.MD")
    cp = cc.check_text("per (Smith et al. 2020 #efficiency)", "x.md", lit,
                       check_papers=False)[2]
    assert len(cp) == 1 and "write [@smith_2020:efficiency]" not in cp[0]


def test_an_author_year_citation_with_two_candidates_names_both(tmp_path):
    lit = _token_corpus(tmp_path, ledger=False)
    for key in ("smith_2020a", "smith_2020b"):
        (lit / "verified_claims" / f"{key}.md").write_text(LEDGER_TWO_CLAIMS, encoding="utf-8")
    cp = cc.check_text("per (Smith 2020 #efficiency)", "x.md", lit, check_papers=False)[2]
    assert len(cp) == 1 and "[@smith_2020a:efficiency]" in cp[0] \
        and "[@smith_2020b:efficiency]" in cp[0]
    cp = cc.check_text("per (Smith 2020b #efficiency)", "x.md", lit, check_papers=False)[2]
    assert "write [@smith_2020b:efficiency]" in cp[0]


def test_a_bare_author_year_citation_warns_only(tmp_path):
    lit = _token_corpus(tmp_path)
    assert cc.check_text("per Smith et al. (2020)", "x.md", lit,
                         check_papers=False) == ([], [], [])
    warned = cc.legacy_warnings("per Smith et al. (2020)", "x.md", lit)
    assert len(warned) == 1 and "[@smith_2020:<slug>]" in warned[0]


def test_an_author_year_citation_naming_a_claim_blocks_even_in_code(tmp_path):
    lit = _token_corpus(tmp_path)
    cp = cc.check_text("write `(Smith 2020 #efficiency)` like this", "x.md", lit,
                       check_papers=False)[2]
    assert len(cp) == 1 and "write [@smith_2020:efficiency]" in cp[0]


@pytest.mark.parametrize("text", [
    "literal ]([@missing_2020:x])",
    "- first `\n- second [@missing_2020:x] `",
    "<!--\n```\n-->\n[@missing_2020:x]\n```\n<!-- end -->",
    "`[@missing_2020:x]`",
])
def test_a_token_anywhere_in_the_file_is_checked(tmp_path, text):
    lit = _token_corpus(tmp_path)
    ml = cc.check_text(text, "x.md", lit, check_papers=False)[1]
    assert len(ml) == 1 and "missing_2020" in ml[0]


def test_ordinary_hash_words_are_text(tmp_path):
    lit = _token_corpus(tmp_path)
    for text in ("the #results section", "blue (2020 series, #abcdef)", "issue #123",
                 "Since 2020 #hashtag", "C# and F#", "[notes](/#results)"):
        assert cc.check_text(text, "x.md", lit, check_papers=False) == ([], [], []), text


def test_short_surname_does_not_overmatch(tmp_path):
    # "Li 2020" must NOT be treated as covered by an unrelated "lin_2020" file.
    lit = _tmp_corpus(tmp_path, with_paper=False, with_ledger=False)
    (lit / "verified_claims" / "lin_2020.md").write_text("x" * 600, encoding="utf-8")
    assert not cc.ledger_on_disk(lit / "verified_claims", "li", "2020")
    # The exact surname still matches.
    (lit / "verified_claims" / "li_2020.md").write_text("x" * 600, encoding="utf-8")
    assert cc.ledger_on_disk(lit / "verified_claims", "li", "2020")


def test_year_not_substring_overmatch(tmp_path):
    lit = _tmp_corpus(tmp_path, with_paper=False, with_ledger=False)
    (lit / "verified_claims" / "smith_20200.md").write_text("x" * 600, encoding="utf-8")
    assert not cc.ledger_on_disk(lit / "verified_claims", "smith", "2020")


def test_register_usable(tmp_path):
    _tmp_corpus(tmp_path)
    header = "key\tc2\tc3\tc4\tc5\tc6\tc7\tc8\tstatus\n"
    (tmp_path / "REGISTER.tsv").write_text(
        header + "smith_2020\t\t\t\t\t\t\t\tverified\n", encoding="utf-8")
    assert cc.register_usable(tmp_path / "REGISTER.tsv", "smith", "2020")
    assert not cc.register_usable(tmp_path / "REGISTER.tsv", "smith", "2019")


# --- numeric_citations posture ---

def test_numeric_mode_default_and_parse():
    assert cc.numeric_mode({}) == "warn"
    assert cc.numeric_mode({"numeric_citations": "block  # comment"}) == "block"
    assert cc.numeric_mode({"numeric_citations": "ignore"}) == "ignore"
    assert cc.numeric_mode({"numeric_citations": "<placeholder>"}) == "warn"


def _run_main_stdin(monkeypatch, text, argv):
    """Run check_citations.main() in --stdin mode; return its exit code."""
    import io
    monkeypatch.setattr(sys, "stdin", io.StringIO(text))
    monkeypatch.setattr(sys, "argv", ["check_citations.py", *argv])
    return cc.main()


def _gated_stdin_argv(lit, cfg):
    return ["--stdin", "--path", "content/concept_notes/x.md", "--no-corpus",
            "--literature-dir", str(lit), "--config", str(cfg)]


def test_numeric_config_block_fires_end_to_end(tmp_path, monkeypatch):
    # A project that sets numeric_citations: block fails the gate on a [42]
    # marker with no --numeric flag — all three gates honour the config posture.
    lit = _tmp_corpus(tmp_path)
    cfg = tmp_path / "ledger.config.md"
    cfg.write_text("gated_paths: content/concept_notes/\nnumeric_citations: block\n",
                   encoding="utf-8")
    argv = _gated_stdin_argv(lit, cfg)
    assert _run_main_stdin(monkeypatch, "as shown [42]", argv) == 1
    # An explicit --numeric flag overrides the config block.
    assert _run_main_stdin(monkeypatch, "as shown [42]", argv + ["--numeric", "warn"]) == 0


@pytest.mark.parametrize("text", [
    "a footnote[^1] here\n\n[^1]: the note.",
    "an example `x[42]` in code",
    "```\nitems[42]\n```",
    "<!-- see [42] -->",
    "[link](https://example.org/p[42])",
])
def test_a_numeric_marker_outside_prose_does_not_block(tmp_path, monkeypatch, text):
    lit = _tmp_corpus(tmp_path)
    cfg = tmp_path / "ledger.config.md"
    cfg.write_text("gated_paths: content/concept_notes/\nnumeric_citations: block\n",
                   encoding="utf-8")
    assert _run_main_stdin(monkeypatch, text, _gated_stdin_argv(lit, cfg)) == 0


def test_numeric_default_warn_does_not_fail(tmp_path, monkeypatch):
    # No numeric_citations: key → warn (default): a [42] marker is reported but
    # does not fail the gate.
    lit = _tmp_corpus(tmp_path)
    cfg = tmp_path / "ledger.config.md"
    cfg.write_text("gated_paths: content/concept_notes/\n", encoding="utf-8")
    assert _run_main_stdin(monkeypatch, "as shown [42]", _gated_stdin_argv(lit, cfg)) == 0


# --- claim_header_issues: positional #cN footgun detector ---

def test_claim_header_issues_contiguous_ok(tmp_path):
    p = tmp_path / "smith_2020.md"
    p.write_text("## Claim 1: a\n\n## Claim 2: b\n", encoding="utf-8")
    assert cc.claim_header_issues(p) is None


def test_claim_header_issues_noncontiguous_flagged(tmp_path):
    p = tmp_path / "smith_2020.md"
    p.write_text("## Claim 1: a\n\n## Claim 3: b\n", encoding="utf-8")
    msg = cc.claim_header_issues(p)
    assert msg and "re-point" in msg


def test_claim_header_issues_unnumbered_ignored(tmp_path):
    # Claims addressed only by **ID:** carry no ## Claim N number — not flagged.
    p = tmp_path / "smith_2020.md"
    p.write_text("## Claim: a\n\n## Claim: b\n", encoding="utf-8")
    assert cc.claim_header_issues(p) is None


def test_two_letter_surnames_are_citations():
    for text, author in (("A result (Li 2020 #missing).", "li"),
                         ("Li et al. (2020 #missing) showed it", "li"),
                         ("as Wu (2019) found", "wu"), ("(Ng 2021)", "ng")):
        assert {a for a, _y, _c in cc.extract_citations(text)} == {author}, text


def test_two_letter_words_before_a_year_are_not_citations():
    for text in ("(In 2020 the lake rose)", "(On 2020 figures)", "(At 2020 levels)"):
        assert cc.extract_citations(text) == set(), text


def test_a_two_letter_author_year_cite_blocks(tmp_path):
    (tmp_path / "verified_claims").mkdir()
    _, _, problems = cc.check_text("A result (Li 2020 #missing).", "x.md", tmp_path,
                                   check_papers=False)
    assert len(problems) == 1 and "author–year" in problems[0]


READ_AS = [
    ("(Évrard 2020 #a)", ("évrard", "2020", "a")),
    ("Łuczak et al. (2020 #a)", ("łuczak", "2020", "a")),
    ("(王 2020 #a)", ("王", "2020", "a")),
    ("(Иванов 2020 #a)", ("иванов", "2020", "a")),
    ("(Garci\u0301a 2020 #a)", ("garcía", "2020", "a")),
    ("(van der Waals 2020 #a)", ("van der waals", "2020", "a")),
    ("van der Waals (2020 #a)", ("van der waals", "2020", "a")),
    ("(Van Der Waals 2020 #a)", ("van der waals", "2020", "a")),
    ("(May 2020 #a)", ("may", "2020", "a")),
    ("(An 2020 #a)", ("an", "2020", "a")),
    ("(Smith 2020 #a, p. 12)", ("smith", "2020", "a")),
    ("(Smith 2020, p. 12 #a)", ("smith", "2020", "a")),
    ("(Smith 2020 #a:12)", ("smith", "2020", "a")),
    ("(NIST 2024 #pqc, FIPS 203)", ("nist", "2024", "pqc")),
    ("(see Smith 2020 #a)", ("smith", "2020", "a")),
    ("(\nSmith 2020 #a\n)", ("smith", "2020", "a")),
]


def test_ordinary_citation_forms_are_read():
    for text, cite in READ_AS:
        assert cite in cc.extract_citations(text), text


def test_every_cite_in_one_parenthesis_is_read():
    for text in ("(Smith 2020 #one; Jones 2021 #two)", "(Smith 2020 #one, Jones 2021 #two)",
                 "(Smith et al. 2020 #one; Jones 2021 #two)"):
        assert {("smith", "2020", "one"), ("jones", "2021", "two")} <= cc.extract_citations(text)


def test_prose_and_links_are_not_citations():
    for text in ("(In 2020 the lake rose)", "see [notes](notes.md#results) from 2020",
                 "issue #12 of the 2020 volume"):
        assert cc.extract_citations(text) == set(), text


def test_a_particle_surname_finds_its_ledger(tmp_path):
    claims = tmp_path / "verified_claims"
    claims.mkdir()
    (claims / "vanderwaals_2020.md").write_text("x", encoding="utf-8")
    assert cc.ledger_path_for(claims, "van der waals", "2020") == claims / "vanderwaals_2020.md"


def test_every_claim_in_a_group_is_read():
    for text, cites in [
        ("(Smith 2020 #one, see Jones 2021 #two)", {("smith", "2020", "one"), ("jones", "2021", "two")}),
        ("(Smith et al. 2020 #one and Jones 2021 #two)",
         {("smith", "2020", "one"), ("jones", "2021", "two")}),
    ]:
        assert cites <= cc.extract_citations(text), text


def test_bracketed_locators_and_old_years_are_read():
    for text, cite in [("(Smith 2020 (p. 12) #two)", ("smith", "2020", "two")),
                       ("(Smith 2020 [p. 12] #two)", ("smith", "2020", "two")),
                       ("Smith (2020 #one, p. 12)", ("smith", "2020", "one")),
                       ("(Darwin 1859 #origin)", ("darwin", "1859", "origin")),
                       ("(Smith &amp; Jones 2020 #x)", ("smith", "2020", "x"))]:
        assert cite in cc.extract_citations(text), text


def test_an_author_list_credits_its_first_author():
    for text in ("(Smith, Jones, Brown 2020 #x)", "Smith, Jones, Brown (2020 #x)"):
        assert cc.extract_citations(text) == {("smith", "2020", "x")}, text
    assert cc.extract_citations("However, Smith (2020 #x) showed") == {("smith", "2020", "x")}


def test_a_year_suffix_is_kept():
    assert cc.extract_citations("(Smith 2020b #x)") == {("smith", "2020b", "x")}
