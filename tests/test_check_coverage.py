# Tests for the coverage gate (corpus-free). A claim a citation token names with no
# role in the argument graph is flagged; a claim situated by an edge, an **Addresses:**,
# or an assessment passes; author–year text and the off posture are not checked.
import assess_record as ar
import check_coverage as cc

PREFIXES = ["content/concept_notes/"]


def _ledger(claims_dir, key, claims, *, extra=()):
    claims_dir.mkdir(parents=True, exist_ok=True)
    lines = ["---", 'paper: "X"', "---", ""]
    for i, (slug, quote) in enumerate(claims, start=1):
        # Padded so every quotation is long enough for the quote check to assert.
        lines += [f"## Claim {i}: summary", "", f'> "{quote} in the sampled waters"', "",
                  f"**ID:** {slug}", "**Location:** Section 1"]
        if i == 1:
            lines += list(extra)
        lines.append("")
    (claims_dir / f"{key}.md").write_text("\n".join(lines), encoding="utf-8")


def _note(content_dir, text):
    d = content_dir / "concept_notes"
    d.mkdir(parents=True, exist_ok=True)
    (d / "note.md").write_text(text, encoding="utf-8")


def _dirs(tmp_path):
    return (tmp_path / "verified_claims", tmp_path / "content",
            tmp_path / "assessments")


def test_unsituated_cited_claim_flagged(tmp_path):
    claims, content, assess = _dirs(tmp_path)
    _ledger(claims, "lindqvist_2020", [("dye", "the dye trace is not expected")])
    _note(content, "The dye was not dumped [@lindqvist_2020:dye].")
    problems = cc.coverage_problems(claims, content, PREFIXES, assess)
    assert any("[@lindqvist_2020:dye]" in p and "no graph role" in p for p in problems)


def test_situated_via_edge_passes(tmp_path):
    claims, content, assess = _dirs(tmp_path)
    _ledger(claims, "lindqvist_2020", [("dye", "the dye trace is not expected")])
    _ledger(claims, "haddad_2021", [("eng", "the dye implies dumping")],
            extra=["**Rebuts:** lindqvist_2020:dye (grounded by #eng)"])
    _note(content, "The dye was not dumped [@lindqvist_2020:dye].")
    assert cc.coverage_problems(claims, content, PREFIXES, assess) == []


def test_situated_via_addresses_passes(tmp_path):
    claims, content, assess = _dirs(tmp_path)
    _ledger(claims, "lindqvist_2020", [("dye", "the dye trace is not expected")],
            extra=["**Addresses:** dye-dumping"])
    _note(content, "The dye was not dumped [@lindqvist_2020:dye].")
    assert cc.coverage_problems(claims, content, PREFIXES, assess) == []


def test_situated_via_assessment_passes(tmp_path):
    claims, content, assess = _dirs(tmp_path)
    _ledger(claims, "lindqvist_2020", [("dye", "the dye trace is not expected")])
    record = ar.build_record("crux-of", "r1", "lindqvist_2020:dye",
                             ["lindqvist_2020:dye"], "", "20260613", claims_dir=claims)
    ar.write_record(record, assess_dir=assess)
    _note(content, "The dye was not dumped [@lindqvist_2020:dye].")
    assert cc.coverage_problems(claims, content, PREFIXES, assess) == []


def test_author_year_text_is_not_checked(tmp_path):
    claims, content, assess = _dirs(tmp_path)
    _ledger(claims, "lindqvist_2020", [("dye", "the dye trace is not expected")])
    _note(content, "Per the tracer analysis (Lindqvist 2020).")
    assert cc.coverage_problems(claims, content, PREFIXES, assess) == []


def test_off_skips(tmp_path, monkeypatch, capsys):
    claims, content, assess = _dirs(tmp_path)
    _ledger(claims, "lindqvist_2020", [("dye", "the dye trace is not expected")])
    _note(content, "[@lindqvist_2020:dye]")
    rc = _run_main(monkeypatch, claims, content, assess, "off")
    assert rc == 0
    assert "off" in capsys.readouterr().out


def test_required_fails_optional_warns(tmp_path, monkeypatch):
    claims, content, assess = _dirs(tmp_path)
    _ledger(claims, "lindqvist_2020", [("dye", "the dye trace is not expected")])
    _note(content, "The dye was not dumped [@lindqvist_2020:dye].")
    assert _run_main(monkeypatch, claims, content, assess, "required") == 1
    assert _run_main(monkeypatch, claims, content, assess, "warn") == 0


def test_empty_passes(tmp_path, monkeypatch):
    claims, content, assess = _dirs(tmp_path)
    claims.mkdir()
    content.mkdir()
    assert _run_main(monkeypatch, claims, content, assess, "required") == 0


def test_every_unsituated_token_is_reported(tmp_path):
    claims, content, assess = _dirs(tmp_path)
    _ledger(claims, "lindqvist_2020", [("dye", "a quote about the dye")])
    _ledger(claims, "moreau_2020", [("no-association", "a quote about nitrate")])
    _note(content, "The dye was not dumped [@lindqvist_2020:dye]. "
                   "Nitrate is stable [@moreau_2020:no-association].")
    problems = cc.coverage_problems(claims, content, PREFIXES, assess)
    assert len(problems) == 2, problems


def test_a_token_in_code_is_checked_and_an_escaped_one_is_not(tmp_path):
    claims, content, assess = _dirs(tmp_path)
    _ledger(claims, "lindqvist_2020", [("dye", "the dye trace is not expected")])
    _note(content, "Write a citation as `[@lindqvist_2020:dye]`.")
    assert any("no graph role" in p
               for p in cc.coverage_problems(claims, content, PREFIXES, assess))
    _note(content, "Write a citation as `\\[@lindqvist_2020:dye]`.")
    assert cc.coverage_problems(claims, content, PREFIXES, assess) == []


def _run_main(monkeypatch, claims, content, assess, mode):
    argv = ["check_coverage.py", "--claims-dir", str(claims),
            "--content-dir", str(content), "--assess-dir", str(assess),
            "--coverage", mode]
    monkeypatch.setattr("sys.argv", argv)
    return cc.main()
