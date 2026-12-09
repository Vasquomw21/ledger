# An edge record binds the inference it judged: its relation and its grounding text. Every
# reader of the graph matches claims as resolved, not as written, and reads only the quotes
# and fields the quote check reads.
import assess_record as ar
import build_graph as bg
import check_assessment as ca
import check_coverage as cov
import repro
import verify_quotes as vq


def _write(claims, key, body):
    claims.mkdir(parents=True, exist_ok=True)
    path = claims / f"{key}.md"
    path.write_text(body, encoding="utf-8")
    return path


def _pair(claims, edge_line):
    _write(claims, "smith_2020",
           '## Claim 1: a\n\n> "the first claim quoted from the paper"\n\n**ID:** a\n\n'
           f"{edge_line}\n\n"
           '## Claim 2: b\n\n> "the second claim quoted from the paper"\n\n**ID:** b\n')


def _sealed_support(claims):
    rec = ar.build_record("edge", "e1", "smith_2020:b", ["smith_2020:a"], "", "20261127",
                          claims_dir=claims, relation="supports")
    return rec, ca.edge_record_coverage({"e1": rec}, claims)


def test_a_support_record_does_not_cover_the_edge_turned_rebuttal(tmp_path):
    claims = tmp_path / "verified_claims"
    _pair(claims, "**Supports:** b (grounded by #a)")
    _, coverage = _sealed_support(claims)
    assert ca.edge_assessment_problems(claims, {"e1"}, coverage) == []
    _pair(claims, "**Rebuts:** b (grounded by #a)")
    assert any("no assessment record" in p
               for p in ca.edge_assessment_problems(claims, {"e1"}, coverage))


def test_changing_the_grounding_quote_makes_the_record_stale(tmp_path):
    claims = tmp_path / "verified_claims"
    _pair(claims, "**Supports:** b (grounded by #a)")
    rec, _ = _sealed_support(claims)
    assert ca.record_problems(rec, claims) == []
    path = claims / "smith_2020.md"
    path.write_text(path.read_text(encoding="utf-8").replace(
        "the first claim quoted from the paper", "a different quotation altogether"),
        encoding="utf-8")
    assert any("grounding_sha256 stale" in p for p in ca.record_problems(rec, claims))


def test_an_edge_record_without_a_relation_is_rejected(tmp_path):
    claims = tmp_path / "verified_claims"
    _pair(claims, "**Supports:** b (grounded by #a)")
    rec = ar.build_record("edge", "e1", "smith_2020:b", ["smith_2020:a"], "", "20261127",
                          claims_dir=claims)
    assert any("must name the relation" in p for p in ca.record_problems(rec, claims))


def test_a_respelt_edge_keeps_its_record(tmp_path):
    claims = tmp_path / "verified_claims"
    _pair(claims, "**Supports:** b (grounded by #a)")
    _, coverage = _sealed_support(claims)
    _pair(claims, "**Supports:** c2 (grounded by #c1)")
    assert ca.edge_assessment_problems(claims, {"e1"}, coverage) == []


def test_the_graph_names_one_claim_once_whatever_the_spelling(tmp_path):
    claims = tmp_path / "verified_claims"
    _write(claims, "smith_2020",
           '## Claim 1: a\n\n> "the first claim quoted from the paper"\n\n**ID:** a\n\n'
           "**Supports:** b (grounded by #a)\n\n"
           '## Claim 2: b\n\n> "the second claim quoted from the paper"\n\n**ID:** b\n\n'
           '## Claim 3: c\n\n> "the third claim quoted from the paper"\n\n**ID:** c\n\n'
           "**Supports:** c2 (grounded by #c3)\n")
    graph = bg.build_graph(claims, tmp_path / "inquiry.md", tmp_path / "assessments")
    assert sorted(e["target"] for e in graph["edges"]) == ["smith_2020:b", "smith_2020:b"]
    assert sorted(e["source"] for e in graph["edges"]) == ["smith_2020:a", "smith_2020:c"]


def test_an_addresses_field_in_a_comment_is_no_graph_role(tmp_path):
    claims, content = tmp_path / "verified_claims", tmp_path / "content"
    _write(claims, "smith_2020",
           '## Claim 1: a\n\n> "the first claim quoted from the paper"\n\n**ID:** a\n\n'
           "<!--\n**Addresses:** fake\n-->\n")
    notes = content / "concept_notes"
    notes.mkdir(parents=True)
    (notes / "note.md").write_text("A point [@smith_2020:a].\n", encoding="utf-8")
    problems = cov.coverage_problems(claims, content, ["content/concept_notes/"],
                                     tmp_path / "assessments")
    assert any("no graph role" in p for p in problems)


def test_repro_counts_only_the_quotes_the_verifier_reads(tmp_path):
    run = tmp_path / "run"
    path = _write(run, "smith_2020",
                  '## Claim 1: a\n\n> "the first claim quoted from the paper"\n\n'
                  '<!--\n> "a quotation hidden in a comment here"\n-->\n\n**ID:** a\n')
    assert len(vq.extract_quotes(path)[0]) == 1
    assert len(repro.run_quotes(run)) == 1


def _three(claims):
    _write(claims, "smith_2020",
           '## Claim 1: a\n\n> "the first claim quoted from the paper"\n\n**ID:** a\n\n'
           "**Supports:** b (grounded by #a)\n\n"
           '## Claim 2: b\n\n> "the second claim quoted from the paper"\n\n**ID:** b\n\n'
           '## Claim 3: c\n\n> "the third claim quoted from the paper"\n\n**ID:** c\n')


def _edge_on_disk(claims, assess):
    edge = ar.build_record("edge", "e1", "smith_2020:b", ["smith_2020:a"], "", "20261127",
                           claims_dir=claims, relation="supports")
    ar.write_record(edge, assess_dir=assess)
    return edge


def test_a_pass_on_another_grounding_does_not_review_the_edge(tmp_path):
    claims, assess = tmp_path / "verified_claims", tmp_path / "assessments"
    _three(claims)
    edge = _edge_on_disk(claims, assess)
    stray = ar.build_record("faithfulness-pass", "p1", "smith_2020:b", ["smith_2020:c"], "",
                            "20261127", claims_dir=claims, assess_dir=assess, reviews=["e1"])
    ar.write_record(stray, assess_dir=assess)
    assert any("different grounding claim" in p
               for p in ca.review_problems({"e1": edge, "p1": stray}, claims))
    assert ca.valid_link_targets(assess / "_records", claims, "faithfulness-pass") == set()


def test_a_pass_on_a_resealed_edge_record_no_longer_counts(tmp_path):
    claims, assess = tmp_path / "verified_claims", tmp_path / "assessments"
    _three(claims)
    _edge_on_disk(claims, assess)
    review = ar.build_record("faithfulness-pass", "p1", "smith_2020:b", ["smith_2020:a"], "",
                             "20261127", claims_dir=claims, assess_dir=assess, reviews=["e1"])
    ar.write_record(review, assess_dir=assess)
    assert ca.valid_link_targets(assess / "_records", claims, "faithfulness-pass") == {"e1"}
    edge = ar.build_record("edge", "e1", "smith_2020:b", ["smith_2020:a"], "", "20261128",
                           claims_dir=claims, relation="supports")
    ar.write_record(edge, assess_dir=assess)
    assert any("did not seal that version" in p
               for p in ca.review_problems({"e1": edge, "p1": review}, claims))


def test_a_review_naming_the_subject_another_way_still_links(tmp_path):
    claims, assess = tmp_path / "verified_claims", tmp_path / "assessments"
    _three(claims)
    edge = _edge_on_disk(claims, assess)
    review = ar.build_record("faithfulness-pass", "p1", "smith_2020:c2", ["smith_2020:c1"], "",
                             "20261127", claims_dir=claims, assess_dir=assess, reviews=["e1"])
    assert ca.review_problems({"e1": edge, "p1": review}, claims) == []


def _correlated(claims, second_target):
    _write(claims, "a_2020", '## Claim 1: x\n\n> "the first premise quoted from a"\n\n'
           "**ID:** ca\n\n**Supports:** t_2020:t (grounded by #ca)\n"
           "**Correlated-with:** b_2021:cb (grounded by #ca)\n")
    _write(claims, "b_2021", '## Claim 1: y\n\n> "the second premise quoted from b"\n\n'
           f"**ID:** cb\n\n**Supports:** {second_target} (grounded by #cb)\n")
    _write(claims, "t_2020", '## Claim 1: z\n\n> "the shared conclusion quoted from t"\n\n'
           "**ID:** t\n")


def test_a_double_count_is_found_whatever_the_target_spelling(tmp_path):
    claims = tmp_path / "verified_claims"
    _correlated(claims, "t_2020:c1")
    assert any({f.a, f.b} == {"a_2020", "b_2021"} for f in ca.double_count_findings(claims))


def test_an_unsealed_correlation_record_is_not_reported_sealed(tmp_path):
    claims, records = tmp_path / "verified_claims", tmp_path / "assessments" / "_records"
    _correlated(claims, "t_2020:t")
    records.mkdir(parents=True)
    (records / "unsealed.assess.json").write_text(
        '{"kind": "correlated-with", "id": "unsealed",'
        ' "grounding": ["a_2020:ca", "b_2021:cb"]}', encoding="utf-8")
    findings = ca.double_count_findings(claims, records)
    assert findings and all(f.sealed_record is None for f in findings)


def test_a_faithfulness_dispute_must_name_the_words_it_contests(tmp_path):
    claims, assess = tmp_path / "verified_claims", tmp_path / "assessments"
    _three(claims)
    _edge_on_disk(claims, assess)
    dispute = ar.build_record("faithfulness", "f1", "smith_2020:b", ["smith_2020:a"], " ",
                              "20261127", claims_dir=claims, assess_dir=assess, disputes=["e1"])
    ar.write_record(dispute, assess_dir=assess)
    assert any("must name the span" in p for p in ca.record_problems(dispute, claims))
    assert ca.valid_link_targets(assess / "_records", claims, "faithfulness") == set()


def test_a_review_with_one_bad_link_counts_for_none(tmp_path):
    claims, assess = tmp_path / "verified_claims", tmp_path / "assessments"
    _three(claims)
    _edge_on_disk(claims, assess)
    review = ar.build_record("faithfulness-pass", "p1", "smith_2020:b", ["smith_2020:a"], "",
                             "20261127", claims_dir=claims, assess_dir=assess,
                             reviews=["e1", "ghost"])
    ar.write_record(review, assess_dir=assess)
    assert ca.valid_link_targets(assess / "_records", claims, "faithfulness-pass") == set()
    assert "p1" not in ca.link_accepted_records(assess / "_records", claims)


def test_a_correlation_declared_in_a_comment_declares_nothing(tmp_path):
    claims = tmp_path / "verified_claims"
    _correlated(claims, "t_2020:t")
    path = claims / "a_2020.md"
    path.write_text(path.read_text(encoding="utf-8").replace(
        "**Correlated-with:** b_2021:cb (grounded by #ca)\n",
        "<!--\n**Correlated-with:** b_2021:cb (grounded by #ca)\n-->\n"), encoding="utf-8")
    assert ca.double_count_findings(claims) == []


def test_a_bad_link_in_either_field_stops_a_review_counting(tmp_path):
    claims, assess = tmp_path / "verified_claims", tmp_path / "assessments"
    _three(claims)
    _edge_on_disk(claims, assess)
    review = ar.build_record("faithfulness-pass", "p1", "smith_2020:b", ["smith_2020:a"], "",
                             "20261127", claims_dir=claims, assess_dir=assess,
                             reviews=["e1"], disputes=["missing"])
    ar.write_record(review, assess_dir=assess)
    assert ca.valid_link_targets(assess / "_records", claims, "faithfulness-pass") == set()


def test_marker_syntax_inside_a_quotation_is_the_sources_text(tmp_path):
    claims = tmp_path / "verified_claims"
    _write(claims, "smith_2020",
           '## Claim 1: a\n\n> "the paper writes [rec: literal-notation] in its text"\n\n'
           "**ID:** a\n")
    assert ca.inband_problems(claims, set()) == []
