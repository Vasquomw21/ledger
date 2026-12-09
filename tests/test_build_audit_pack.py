# Tests for the audit-pack generator.
import json
from pathlib import Path

import pytest

import build_audit_pack as bjp

# Long enough for the quote check to assert, so a citation can rest on it.
_QUOTE = "the premise holds across every sampled population"


def _project(tmp_path):
    (tmp_path / "ledger.config.md").write_text(
        "\n".join([
            "project_name: testcase",
            "project_root: /secret/abs/path",   # must be scrubbed — never rendered
            "provenance: required",
            "structure_layer: required",
            "source_flow: warn",
            "gated_paths: content/",
        ]), encoding="utf-8")
    claims = tmp_path / "literature" / "verified_claims"
    claims.mkdir(parents=True)
    (claims / "a_2020.md").write_text("\n".join([
        "---", 'paper: "A et al. (2020)"', 'doi: "10.1/a"',
        "verified_verdict: pass", "body_sha256: " + ("a" * 64), "---", "",
        "## Claim 1", f'> "{_QUOTE}"', "**ID:** p", "**Location:** Abstract",
        "**Supports:** b_2021:c (grounded by #p)", "",
    ]), encoding="utf-8")
    (claims / "b_2021.md").write_text("\n".join([
        "---", 'paper: "B et al. (2021)"', "verified_verdict: pass",
        "body_sha256: " + ("b" * 64), "---", "",
        "## Claim 1", '> "the conclusion follows from the premise"', "**ID:** c", "",
    ]), encoding="utf-8")
    content = tmp_path / "content"
    (content / "assessments" / "_records").mkdir(parents=True)
    (content / "inquiry.md").write_text("# Inquiry\n", encoding="utf-8")
    (content / "source_register.md").write_text(
        "## Sources\n### A\n**Source:** a_2020\n**Position:** pro — the pro side.\n",
        encoding="utf-8")
    (content / "source_flow.md").write_text("# Source Flow\n", encoding="utf-8")
    (content / "assessments" / "_records" / "r1.assess.json").write_text(
        '{"id":"r1","kind":"edge","subject":"a_2020:p","grounding":["a_2020:p"],'
        '"disputes":[],"assessor":"tester@example.com","assessed_date":"20260101"}',
        encoding="utf-8")
    return tmp_path


def test_bundle_structure(tmp_path):
    out = tmp_path / "pack"
    written = bjp.build_pack(_project(tmp_path), out)
    for rel in ("index.html", "assets/ledger.css", "ledgers/a_2020.html",
                "ledgers/b_2021.html", "assessments.html", "graph.json"):
        assert (out / rel).is_file(), rel
        assert rel in written
    # no finding.md in the fixture → no finding.html
    assert not (out / "finding.html").is_file()


def test_index_links_resolve(tmp_path):
    out = tmp_path / "pack"
    bjp.build_pack(_project(tmp_path), out)
    idx = (out / "index.html").read_text(encoding="utf-8")
    for rel in ("ledgers/a_2020.html", "ledgers/b_2021.html"):
        assert f'href="{rel}"' in idx
    assert 'id="inputs"' in idx and 'class="infographic"' in idx and 'id="ledger-data"' in idx


def test_ledger_page_has_quote_and_crosslink(tmp_path):
    out = tmp_path / "pack"
    bjp.build_pack(_project(tmp_path), out)
    page = (out / "ledgers" / "a_2020.html").read_text(encoding="utf-8")
    assert "premise" in page                      # the verbatim quote
    assert "A et al. (2020)" in page              # provenance
    assert 'href="b_2021.html"' in page           # edge linkified to the target ledger


def test_assessor_surfaced(tmp_path):
    out = tmp_path / "pack"
    bjp.build_pack(_project(tmp_path), out)
    assert "tester@example.com" in (out / "assessments.html").read_text(encoding="utf-8")


def test_hitl_map_renders_touchpoints_and_command(tmp_path):
    out = tmp_path / "pack"
    bjp.build_pack(_project(tmp_path), out)
    idx = (out / "index.html").read_text(encoding="utf-8")
    assert 'id="hitl"' in idx                             # the collaboration section
    assert "index.html#hitl" in idx                       # nav + processes pointer link
    assert "Where a human judges" in idx                  # Band 1 (touchpoints by layer)
    assert "Presentation vs production" in idx            # Band 3 (production boundary)
    # Band 2 is populated in this fixture: the one unassessed edge gets a prefilled command
    assert "--kind edge" in idx
    assert "--subject b_2021:c --grounding a_2020:p" in idx


def test_processes_shows_five_integrity_layers(tmp_path):
    out = tmp_path / "pack"
    bjp.build_pack(_project(tmp_path), out)
    idx = (out / "index.html").read_text(encoding="utf-8")
    # the five integrity layers by name, in the Processes section (per DEMO.md §5)
    for layer in ("Fidelity", "Completeness", "Coherence", "Validity", "Clarity"):
        assert layer in idx, layer
    assert "five-layer integrity stack" in idx
    assert "the frontier" in idx                       # Validity, the judged layer
    # the strength badges reuse the trust/badge vocabulary
    assert "Guarantee" in idx and "Structural" in idx and "Judged" in idx


def test_theme_toggle_and_dark_tokens(tmp_path):
    out = tmp_path / "pack"
    bjp.build_pack(_project(tmp_path), out)
    idx = (out / "index.html").read_text(encoding="utf-8")
    # the toggle button + the early head script + the end-of-body handler, all keyed
    # to the pack-scoped storage key
    assert 'id="theme-toggle"' in idx
    assert idx.count("ledger-pack-theme") == 2          # head restore + toggle handler
    assert 'setAttribute("data-theme"' in idx
    # a sub-page (prefix "../") carries the same wiring
    sub = (out / "ledgers" / "a_2020.html").read_text(encoding="utf-8")
    assert 'id="theme-toggle"' in sub and "ledger-pack-theme" in sub
    css = (out / "assets" / "ledger.css").read_text(encoding="utf-8")
    assert '[data-theme="dark"]' in css
    # the theme-aware badge must be re-asserted AFTER GRAPH_CSS's light-hard-coded one,
    # so dark mode wins — the LAST .badge.ok rule is the color-mix version
    assert css.rindex(".badge.ok { background: color-mix") > css.rindex(".badge.ok { background: #")


def test_no_absolute_path_leak(tmp_path):
    out = tmp_path / "pack"
    bjp.build_pack(_project(tmp_path), out)
    for p in out.rglob("*"):
        if p.is_file():
            assert "/secret/abs/path" not in p.read_text(encoding="utf-8", errors="ignore"), p


def test_hitl_intake_commands_use_real_paths(tmp_path):
    """The L1 command names intake tools under literature/ (not tools/), each on disk."""
    out = tmp_path / "pack"
    bjp.build_pack(_project(tmp_path), out)
    idx = (out / "index.html").read_text(encoding="utf-8")
    repo_root = Path(bjp.__file__).resolve().parents[1]
    for tool in ("literature/check.sh", "literature/fetch_paper.sh",
                 "literature/extract_text.py", "literature/verify_quotes.py"):
        assert tool in idx, f"HITL band should reference {tool}"
        assert (repo_root / tool).is_file(), f"{tool} must exist on disk"
    assert "tools/check.sh" not in idx and "tools/verify_quotes.py" not in idx


def test_main_rejects_nonexistent_project(tmp_path, monkeypatch):
    # Packing a bare dir would emit a plausible-looking empty bundle and exit 0.
    monkeypatch.setattr("sys.argv", ["build_audit_pack.py",
                                     str(tmp_path / "nope"), "--out", str(tmp_path / "o")])
    assert bjp.main() == 2


def _main(monkeypatch, root, out):
    monkeypatch.setattr("sys.argv", ["build_audit_pack.py", str(root), "--out", str(out)])
    return bjp.main()


def test_a_rebuild_over_the_same_pack_is_clean(tmp_path, monkeypatch):
    root, out = _project(tmp_path), tmp_path / "pack"
    assert _main(monkeypatch, root, out) == 0
    assert _main(monkeypatch, root, out) == 0


def test_a_file_from_an_earlier_build_is_named_and_fails(tmp_path, monkeypatch, capsys):
    root, out = _project(tmp_path), tmp_path / "pack"
    out.mkdir()
    (out / "baseline.html").write_text("an older pack's page\n", encoding="utf-8")
    assert _main(monkeypatch, root, out) == 1
    assert "- baseline.html" in capsys.readouterr().err


def test_a_source_the_ledgers_name_may_travel_with_the_pack(tmp_path, monkeypatch):
    root, out = _project(tmp_path), tmp_path / "pack"
    ledger = root / "literature" / "verified_claims" / "a_2020.md"
    ledger.write_text(ledger.read_text(encoding="utf-8").replace(
        'doi: "10.1/a"', 'doi: "10.1/a"\nfile: "literature/a_2020.pdf"'), encoding="utf-8")
    (out / "literature").mkdir(parents=True)
    (out / "literature" / "a_2020.pdf").write_bytes(b"%PDF-1.4 source bytes")
    assert _main(monkeypatch, root, out) == 0


def test_the_readme_names_the_configured_project(tmp_path):
    out = tmp_path / "pack"
    bjp.build_pack(_project(tmp_path), out)
    assert "Project: `testcase`" in (out / "README.md").read_text(encoding="utf-8")


def _with_finding(tmp_path, text):
    root = _project(tmp_path)
    (root / "content" / "finding.md").write_text(text, encoding="utf-8")
    out = tmp_path / "pack"
    bjp.build_pack(root, out)
    return out


def test_a_citation_links_to_its_claim_anchor(tmp_path):
    out = _with_finding(tmp_path, "# Finding\n\nThe premise holds [@a_2020:p].\n")
    link = ('<a class="cite" href="ledgers/a_2020.html#claim-p" title="a_2020:p">'
            "A et al. (2020)</a>")
    assert link in (out / "finding.html").read_text(encoding="utf-8")
    assert link in (out / "index.html").read_text(encoding="utf-8")       # the lead
    assert '<h2 id="claim-p">' in (out / "ledgers" / "a_2020.html").read_text(encoding="utf-8")


def test_a_token_in_an_ungated_file_is_shown_as_written(tmp_path):
    root = _project(tmp_path)
    config = root / "ledger.config.md"
    config.write_text(config.read_text(encoding="utf-8").replace(
        "gated_paths: content/", "gated_paths: content/concept_notes/"), encoding="utf-8")
    (root / "content" / "finding.md").write_text("# Finding\n\nResult [@a_2020:p].\n",
                                                  encoding="utf-8")
    out = tmp_path / "pack"
    bjp.build_pack(root, out)
    for page in ("finding.html", "index.html"):
        text = (out / page).read_text(encoding="utf-8")
        assert "[@a_2020:p]" in text and 'class="cite' not in text, page


@pytest.mark.parametrize("literal", ["\\[@prefix-a_2020:p]", "\\[@**a_2020:p**]",
                                     "plain a_2020:p mention"])
def test_free_text_gains_no_ledger_link(tmp_path, literal):
    out = _with_finding(tmp_path, f"# Finding\n\nWrite {literal} here.\n")
    assert 'href="ledgers/a_2020.html' not in (out / "finding.html").read_text(encoding="utf-8")


def test_a_ledger_page_links_its_edge_targets_only(tmp_path):
    root = _project(tmp_path)
    ledger = root / "literature" / "verified_claims" / "a_2020.md"
    ledger.write_text(ledger.read_text(encoding="utf-8")
                      + "Note \\[@prefix-b_2021:c] and b_2021:c in prose.\n", encoding="utf-8")
    out = tmp_path / "pack"
    bjp.build_pack(root, out)
    page = (out / "ledgers" / "a_2020.html").read_text(encoding="utf-8")
    assert page.count('href="b_2021.html"') == 1
    assert '<a href="b_2021.html">b_2021:c</a> (grounded by #p)' in page


def test_a_malformed_record_renders_on_the_assessment_page(tmp_path):
    root = _project(tmp_path)
    records = root / "content" / "assessments" / "_records"
    for name, grounding in (("seven", [7]), ("none", None)):
        (records / f"{name}.assess.json").write_text(
            json.dumps({"id": name, "kind": "status", "subject": "a_2020:p",
                        "grounding": grounding}), encoding="utf-8")
    (records / "list.assess.json").write_text("[7]", encoding="utf-8")
    out = tmp_path / "pack"
    bjp.build_pack(root, out)
    assert "<td>7</td>" in (out / "assessments.html").read_text(encoding="utf-8")


def test_a_subject_links_only_from_a_record_filed_under_its_own_id(tmp_path):
    import assess_record as ar
    root = _project(tmp_path)
    records = root / "content" / "assessments" / "_records"
    path = ar.write_record(ar.build_record(
        "status", "sound", "a_2020:p", ["a_2020:p"], None, "20261129",
        claims_dir=root / "literature" / "verified_claims"), assess_dir=records.parent)
    page = lambda: (tmp_path / "pack" / "assessments.html").read_text(encoding="utf-8")
    bjp.build_pack(root, tmp_path / "pack")
    assert '<a href="ledgers/a_2020.html">a_2020:p</a>' in page()
    path.rename(records / "wrong.assess.json")
    bjp.build_pack(root, tmp_path / "pack")
    assert '<a href="ledgers/a_2020.html">a_2020:p</a>' not in page()


def test_an_edge_grounded_on_an_unassertable_quote_gains_no_link(tmp_path):
    root = _project(tmp_path)
    ledger = root / "literature" / "verified_claims" / "a_2020.md"
    ledger.write_text(ledger.read_text(encoding="utf-8").replace(f'> "{_QUOTE}"', '> "x"'),
                      encoding="utf-8")
    out = tmp_path / "pack"
    bjp.build_pack(root, out)
    assert 'href="b_2021.html"' not in (out / "ledgers" / "a_2020.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("subject", ["\\[@prefix-b_2021:c]", "prefix-b_2021:c", "b_2021:none",
                                     "b_2021:c"])
def test_a_record_subject_links_only_when_it_is_a_resolving_address(tmp_path, subject):
    root = _project(tmp_path)
    (root / "content" / "assessments" / "_records" / "s.assess.json").write_text(
        json.dumps({"id": "s", "kind": "status", "subject": subject}), encoding="utf-8")
    out = tmp_path / "pack"
    bjp.build_pack(root, out)
    assert 'href="ledgers/b_2021.html"' not in (out / "assessments.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("edge", ["**Supports:** b_2021:absent (grounded by #p)",
                                  "**Supports:** b_2021:c"])
def test_an_edge_the_structure_gate_rejects_gains_no_link(tmp_path, edge):
    root = _project(tmp_path)
    ledger = root / "literature" / "verified_claims" / "a_2020.md"
    ledger.write_text(ledger.read_text(encoding="utf-8").replace(
        "**Supports:** b_2021:c (grounded by #p)", edge), encoding="utf-8")
    out = tmp_path / "pack"
    bjp.build_pack(root, out)
    assert 'href="b_2021.html"' not in (out / "ledgers" / "a_2020.html").read_text(encoding="utf-8")


def test_a_citation_naming_no_claim_is_shown_broken(tmp_path):
    out = _with_finding(tmp_path, "# Finding\n\nIt holds [@a_2020:nope].\n")
    page = (out / "finding.html").read_text(encoding="utf-8")
    assert 'class="cite broken"' in page and 'class="cite" href' not in page


@pytest.mark.parametrize("literal", ["\\[@a_2020:nope]", "\\\\[@a_2020:nope]",
                                     "`\\[@a_2020:nope]`", "`a_2020:nope`"])
def test_a_token_shaped_literal_gains_no_link(tmp_path, literal):
    out = _with_finding(tmp_path, f"# Finding\n\nWrite {literal} like this.\n")
    page = (out / "finding.html").read_text(encoding="utf-8")
    assert 'href="ledgers/a_2020.html"' not in page


def test_a_broken_citation_gains_no_link_to_the_paper(tmp_path):
    out = _with_finding(tmp_path, "# Finding\n\nIt holds [@a_2020:nope].\n")
    page = (out / "finding.html").read_text(encoding="utf-8")
    assert 'href="ledgers/a_2020.html"' not in page


def _ledger_a(tmp_path, body):
    root = _project(tmp_path)
    (root / "literature" / "verified_claims" / "a_2020.md").write_text(
        '---\npaper: "A et al. (2020)"\n---\n\n' + body, encoding="utf-8")
    out = tmp_path / "pack"
    bjp.build_pack(root, out)
    return (out / "ledgers" / "a_2020.html").read_text(encoding="utf-8")


def test_a_heading_inside_a_comment_takes_no_anchor(tmp_path):
    page = _ledger_a(tmp_path, f'<!--\n## Claim decoy\n-->\n\n## Claim 1\n\n> "{_QUOTE}"\n\n'
                               "**ID:** p\n")
    assert '<h2 id="claim-p">Claim 1</h2>' in page
    assert "<h2>Claim decoy</h2>" in page


def test_a_tab_spaced_heading_takes_its_anchor(tmp_path):
    page = _ledger_a(tmp_path, f'##\tClaim 1\n\n> "{_QUOTE}"\n\n**ID:** p\n')
    assert '<h2 id="claim-p">Claim 1</h2>' in page


def test_a_private_use_character_in_a_quote_survives_and_keeps_the_anchor(tmp_path):
    page = _ledger_a(tmp_path, f'## Claim 1\n\n> "{_QUOTE} "\n\n**ID:** p\n')
    assert '<h2 id="claim-p">' in page and "" in page


def test_a_claim_declaring_two_ids_takes_no_anchor(tmp_path):
    page = _ledger_a(tmp_path, f'## Claim 1\n\n> "{_QUOTE}"\n\n**ID:** y\n**ID:** p\n')
    assert 'id="claim-' not in page


def test_a_lead_token_in_code_is_not_promoted(tmp_path):
    out = _with_finding(tmp_path, "# Finding\n\nLiteral `[@a_2020:p]`.\n")
    index = (out / "index.html").read_text(encoding="utf-8")
    assert "Literal [@a_2020:p]." in index and 'class="cite"' not in index


def test_a_citation_title_is_not_linkified_into_markup(tmp_path):
    out = _with_finding(tmp_path, "# Finding\n\nSee [@b_2021:c] and a_2020:p.\n")
    page = (out / "finding.html").read_text(encoding="utf-8")
    assert 'title="b_2021:c">B et al. (2021)</a>' in page
    assert "and a_2020:p." in page and 'href="ledgers/a_2020.html"' not in page


def test_the_pack_lists_only_ledgers_it_can_open(tmp_path):
    claims = tmp_path / "verified_claims"
    claims.mkdir()
    for name in ("A.md", "b.md", "TEMPLATE.md"):
        (claims / name).write_text("---\n---\n", encoding="utf-8")
    assert bjp._ledger_keys(claims) == ["b"]
