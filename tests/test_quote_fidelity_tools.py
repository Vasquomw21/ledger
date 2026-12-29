# Acceptance fixtures for the tools around the quote check: the HTML renderer's MathML
# over-accents, the unit gate's mode and migration, repro's selection agreement and
# faithfulness_eval's re-proof. Naming follows tests/test_quote_fidelity.py: a test whose
# name ends in `_control` holds at verifier 4 too and pins the intended result.
import hashlib
import json
import re
from pathlib import Path

import pytest

import check_units as cu
import faithfulness_eval as fe
import html_render
import repro
import verify_quotes as vq
from enumerate_units import build_manifest

HTML = False
FACTOR = "The factor {} remains stable throughout the reference observations"
PRINTED = FACTOR.format("x¨")
COMBINED = FACTOR.format("ẍ")
MOVED = "The factor x r̈emains stable throughout the reference observations"
ACCENT = '<mover accent="true"><mi>x</mi><mo>¨</mo></mover>'


def render(markup: str) -> str:
    """markup inside a paragraph, laid out as extract_text lays out an HTML source."""
    bs4 = pytest.importorskip("bs4")
    pytest.importorskip("lxml")
    from bs4.element import CData, NavigableString
    return html_render.html_text(bs4.BeautifulSoup(f"<p>{markup}</p>", "lxml"),
                                 (NavigableString, CData))


def factor(mathml: str) -> str:
    return render(FACTOR.format(f"<math>{mathml}</math>"))


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def classify(span: str, source: str, split_accents: bool) -> str:
    """The six-argument verdict, with every haystack built in one mode."""
    hay, positions = vq.norm_with_positions(source, split_accents=split_accents)
    _, hay_letters, hay_mathless = vq.haystacks(source, split_accents)
    return vq.classify_span(span, hay, hay_letters, hay_mathless, source, positions,
                            split_accents=split_accents)


# --- §11 the renderer: MathML over-accents --------------------------------------------------

def test_h1_a_true_over_accent_renders_its_base_then_the_combining_mark():
    assert factor(ACCENT) == FACTOR.format("ẍ")


def test_h1_the_combined_quote_passes_against_a_converted_accent():
    assert classify(COMBINED, factor(ACCENT), HTML) == "PASS"


def test_h1_a_moved_accent_fails_against_a_converted_accent():
    assert classify(MOVED, factor(ACCENT), HTML) == "FAIL"


@pytest.mark.parametrize("script, mark", [
    ("^", "̂"), ("~", "̃"), ("ˆ", "̂"), ("˜", "̃"), ("¯", "̄"),
    ("´", "́"), ("˙", "̇"),
])
def test_an_accent_script_becomes_its_combining_mark(script, mark):
    assert factor(f'<mover accent="true"><mi>x</mi><mo>{script}</mo></mover>') == \
        FACTOR.format("x" + mark)


@pytest.mark.parametrize("mark", ["̂", "⃗"])
def test_a_combining_mark_script_stays_itself_after_its_base_control(mark):
    assert factor(f'<mover accent="true"><mi>x</mi><mo>{mark}</mo></mover>') == \
        FACTOR.format("x" + mark)


@pytest.mark.parametrize("base", ["<mi>x</mi>", "<mn>2</mn>", "<mo>=</mo>", "<mi>é</mi>"])
def test_every_single_grapheme_token_base_converts(base):
    text = base[4:-5]
    assert factor(f'<mover accent="true">{base}<mo>^</mo></mover>') == \
        FACTOR.format(text + "̂")


def test_whitespace_between_the_children_does_not_block_the_conversion():
    assert factor('<mover accent="true">\n  <mi>x</mi>\n  <mo>¨</mo>\n</mover>') == \
        FACTOR.format("ẍ")


@pytest.mark.parametrize("mathml, text", [
    ('<mover accent="TRUE"><mi>x</mi><mo>^</mo></mover>', "x^"),
    ('<mover accent=" true "><mi>x</mi><mo>^</mo></mover>', "x^"),
    ('<mover accent="false"><mi>x</mi><mo>~</mo></mover>', "x~"),
    ("<mover><mi>x</mi><mo>¨</mo></mover>", "x¨"),
    ('<munder accentunder="true"><mi>x</mi><mo>¯</mo></munder>', "x¯"),
    ('<munder accent="true"><mi>x</mi><mo>¯</mo></munder>', "x¯"),
    ('<munderover accent="true"><mi>x</mi><mo>_</mo><mo>¨</mo></munderover>', "x_¨"),
    ('<mover accent="true"><mrow><mi>x</mi><mo>+</mo><mi>y</mi></mrow><mo>^</mo></mover>',
     "x+y^"),
    ('<mover accent="true"><mrow><mi>x</mi></mrow><mo>^</mo></mover>', "x^"),
    ('<mover accent="true"><mi>xy</mi><mo>^</mo></mover>', "xy^"),
    ('<mover accent="true"><mi>x</mi><mo>^^</mo></mover>', "x^^"),
    ('<mover accent="true"><mi>x</mi><mi>^</mi></mover>', "x^"),
    ('<mover accent="true"><mi>x</mi><mo>→</mo></mover>', "x→"),
    ('<mover accent="true"><mi>x</mi><mo>`</mo></mover>', "x`"),
    ('<mover accent="true"><mi>x</mi></mover>', "x"),
    ('<mover accent="true"><mi>x</mi><mo>^</mo><mo>^</mo></mover>', "x^^"),
])
def test_any_other_shape_renders_as_written_control(mathml, text):
    assert factor(mathml) == FACTOR.format(text)


@pytest.mark.parametrize("base", ["가", "क्‍ष"])
def test_a_base_of_one_multi_character_grapheme_converts(base):
    converted = factor(f'<mover accent="true"><mi>{base}</mi><mo>¨</mo></mover>')
    assert converted == FACTOR.format(base + "̈")
    assert classify(FACTOR.format(base + "̈"), converted, HTML) == "PASS"


def test_an_over_accent_outside_a_math_element_renders_as_written():
    assert render(FACTOR.format(ACCENT)) == PRINTED


def test_the_renderer_and_the_verifier_share_one_grapheme_rule():
    assert vq._continues_group is html_render.continues_grapheme
    renderer = Path(html_render.__file__).read_text(encoding="utf-8")
    assert not re.search(r"^\s*(?:from|import)\s+verify_quotes\b", renderer, re.MULTILINE)


@pytest.mark.parametrize("quote", ["x^", "x"])
def test_an_attribute_other_than_exactly_true_leaves_the_quote_to_follow_the_extract_control(
        quote):
    source = factor('<mover accent="TRUE"><mi>x</mi><mo>^</mo></mover>')
    assert classify(FACTOR.format(quote), source, HTML) == "PASS"


def test_the_extract_and_render_versions_move_with_the_renderer():
    assert (html_render.EXTRACTOR_VERSION, html_render.RENDER_VERSION) == ("3", "3")


# --- §12 units: the mode, stale manifests, re-enumeration -----------------------------------

def write_manifest(units_dir: Path, key: str, units: list[tuple[str, str]],
                   addressing: str | None = "html-block", **extra) -> None:
    """A sealed manifest; an HTML one records the current renderer unless `extra` says
    otherwise. addressing=None leaves the field out."""
    from enumerate_units import manifest_digest
    units_dir.mkdir(parents=True, exist_ok=True)
    manifest = {"key": key, "source_type": "essay", "source_sha256": "0" * 64,
                "enumerator_version": "1", "enumerated_date": "x",
                "fully_enumerable": addressing != "pdf-page-para",
                "units": [{"locus": locus, "text": text, "unit_sha256": sha256(text)}
                          for locus, text in units]}
    if addressing is not None:
        manifest["addressing"] = addressing
    if addressing == "html-block":
        manifest["render_version"] = html_render.RENDER_VERSION
    manifest.update(extra)
    manifest["manifest_sha256"] = manifest_digest(manifest)
    (units_dir / f"{key}.units.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_located(claims_dir: Path, key: str, claims: list[tuple[str, str]],
                  frontmatter: str = "") -> Path:
    """A ledger with one claim per (locus, quote), each carrying a **Locus:**."""
    claims_dir.mkdir(parents=True, exist_ok=True)
    blocks = [f'## Claim {n}: c{n}\n\n> "{quote}"\n\n**ID:** {locus}\n**Locus:** {locus}\n'
              for n, (locus, quote) in enumerate(claims, start=1)]
    path = claims_dir / f"{key}.md"
    path.write_text(frontmatter + "\n".join(blocks), encoding="utf-8")
    return path


def test_u3_an_html_unit_is_read_in_html_mode(tmp_path):
    write_manifest(tmp_path / "units", "foo", [("p1", PRINTED)])
    write_located(tmp_path / "claims", "foo", [("p1", MOVED)])
    assert cu.unit_problems(tmp_path / "claims", tmp_path / "units") == (
        ["foo: quote at p1 is not a span within that unit"], [])


def test_u3_the_faithful_quote_binds_to_its_html_unit_control(tmp_path):
    write_manifest(tmp_path / "units", "foo", [("p1", PRINTED)])
    write_located(tmp_path / "claims", "foo", [("p1", PRINTED)])
    assert cu.unit_problems(tmp_path / "claims", tmp_path / "units") == ([], [])


def test_a_pdf_unit_is_read_in_pdf_mode_control(tmp_path):
    write_manifest(tmp_path / "units", "foo", [("page1-p1", PRINTED)],
                   addressing="pdf-page-para")
    write_located(tmp_path / "claims", "foo", [("page1-p1", MOVED)])
    assert cu.unit_problems(tmp_path / "claims", tmp_path / "units") == ([], [])


def _unaddressed_problems(tmp_path: Path, suffix: str) -> list[str]:
    """Hard problems for the moved-accent quote in a manifest naming no addressing, the
    ledger's file: ending in `suffix`."""
    write_manifest(tmp_path / "units", "foo", [("p1", PRINTED)], addressing=None)
    write_located(tmp_path / "claims", "foo", [("p1", MOVED)],
                  frontmatter=f'---\nfile: "literature/foo{suffix}"\n---\n\n')
    return cu.unit_problems(tmp_path / "claims", tmp_path / "units")[0]


def test_a_manifest_naming_no_addressing_reads_an_html_ledgers_unit_in_html_mode(tmp_path):
    assert _unaddressed_problems(tmp_path, ".html") == [
        "foo: quote at p1 is not a span within that unit"]


def test_a_manifest_naming_no_addressing_reads_a_pdf_ledgers_unit_in_pdf_mode_control(
        tmp_path):
    assert _unaddressed_problems(tmp_path, ".pdf") == []


def test_u2_a_cyrillic_quote_binds_only_to_the_unit_that_holds_it(tmp_path):
    cyrillic = "Производство стали в регионе устойчиво росло весь год"
    write_manifest(tmp_path / "units", "foo", [
        ("p1", f"В отчёте сказано: {cyrillic}, по данным министерства."),
        ("p2", "The production of steel in the region grew steadily all year")])
    write_located(tmp_path / "claims", "foo", [("p1", cyrillic), ("p2", cyrillic)])
    assert cu.unit_problems(tmp_path / "claims", tmp_path / "units") == (
        ["foo: quote at p2 is not a span within that unit"], [])


def test_u5_a_manifest_from_render_version_2_is_stale(tmp_path):
    write_manifest(tmp_path / "units", "foo", [("p1", PRINTED)], render_version="2")
    write_located(tmp_path / "claims", "foo", [("p1", PRINTED)])
    hard, _ = cu.unit_problems(tmp_path / "claims", tmp_path / "units")
    assert len(hard) == 1 and "render_version 2, current 3" in hard[0]


def test_u4_an_extract_from_extractor_version_2_is_refused(tmp_path):
    extract = tmp_path / "foo.txt"
    extract.write_text(PRINTED, encoding="utf-8")
    vq.extract_source_sidecar(extract).write_text(
        f"{'a' * 64}  foo.html\n{vq.EXTRACTOR_VERSION_KEY} 2\n", encoding="utf-8")
    assert vq.stale_extract_problem("foo", extract) is not None


def _html_literature(tmp_path: Path, body: str) -> Path:
    pytest.importorskip("bs4")
    pytest.importorskip("lxml")
    lit = tmp_path / "literature"
    lit.mkdir()
    (lit / "foo.html").write_text(f"<html><body>{body}</body></html>", encoding="utf-8")
    return lit


def test_a8_re_enumeration_gives_a_converted_unit_its_new_text(tmp_path):
    lit = _html_literature(tmp_path, f"<p>{FACTOR.format(f'<math>{ACCENT}</math>')}</p>")
    manifest = build_manifest(lit, "foo", "essay", "00000000")
    assert manifest["render_version"] == "3"
    assert [u["text"] for u in manifest["units"]] == [FACTOR.format("ẍ")]


def test_u1_an_html_unit_without_mathml_keeps_its_text_locus_and_hash_control(tmp_path):
    text = "The sample of 125 patients had a CO 2 level of 1 250 units"
    lit = _html_literature(tmp_path, "<p>The sample of 1<b>25</b> patients had a CO<sub>2"
                                     "</sub> level of 1&#8239;250 units</p><p>short</p>")
    manifest = build_manifest(lit, "foo", "essay", "00000000")
    assert manifest["units"] == [{
        "locus": "p1", "text": text,
        "unit_sha256": sha256("thesampleof125patientshadaco2levelof1250units")}]


def _pdf(line: str) -> bytes:
    """A one-page PDF whose text layer is `line` (ASCII, no parentheses)."""
    stream = f"BT /F1 12 Tf 72 720 Td ({line}) Tj ET".encode("latin-1")
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
               b"/Resources << /Font << /F1 5 0 R >> >> >>",
               b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % off for off in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1, xref)
    return bytes(out)


def test_u1_a_pdf_manifest_carries_no_render_version_and_keeps_its_units_control(tmp_path):
    pytest.importorskip("pypdf")
    line = "The trial enrolled every eligible patient at each site"
    lit = tmp_path / "literature"
    lit.mkdir()
    (lit / "foo.pdf").write_bytes(_pdf(line))
    manifest = build_manifest(lit, "foo", "essay", "00000000")
    assert "render_version" not in manifest
    assert manifest["units"] == [{
        "locus": "page1-p1", "text": line,
        "unit_sha256": sha256("thetrialenrolledeveryeligiblepatientateachsite")}]


def test_u6_after_re_extraction_and_re_enumeration_the_combined_quote_binds_and_stamps_control(
        tmp_path):
    from enumerate_units import render as render_manifest
    from extract_text import extract_source
    lit = _html_literature(tmp_path, f"<p>{FACTOR.format(f'<math>{ACCENT}</math>')}</p>")
    source = lit / "foo.html"
    (lit / "extracted").mkdir()
    extract = lit / "extracted" / "foo.txt"
    extract_bytes = extract_source(source).encode("utf-8")
    extract.write_bytes(extract_bytes)
    vq.extract_source_sidecar(extract).write_text(
        f"{vq.sha256_file(source)}  foo.html\n"
        f"extract {hashlib.sha256(extract_bytes).hexdigest()}\n"
        f"{vq.EXTRACTOR_VERSION_KEY} {vq.EXTRACTOR_VERSION}\n", encoding="utf-8")
    (lit / "units").mkdir()
    (lit / "units" / "foo.units.json").write_text(
        render_manifest(build_manifest(lit, "foo", "essay", "00000000")), encoding="utf-8")
    claims = lit / "verified_claims"
    ledger = write_located(claims, "foo", [("p1", COMBINED)],
                           frontmatter='---\nfile: "literature/foo.html"\n---\n\n')
    assert cu.unit_problems(claims, lit / "units") == ([], [])
    assert vq.main(ledger_dir=claims, extracted_dir=lit / "extracted", repo_root=tmp_path,
                   config_path=tmp_path / "absent.config", stamp=True, provenance="off") == 0
    assert vq.read_frontmatter(ledger)["verified_verdict"] == "pass"


# --- §9 repro: selection agreement -----------------------------------------------------------

KEY = "smith_2020"


def run_dir(root: Path, name: str, quotes: list[str], key: str = KEY,
            file: str | None = None, source: str | None = None) -> Path:
    """<root>/<name>/literature/verified_claims/<key>.md quoting each of `quotes` once, in
    order; `file` fills its file:, and `source` names a source file written beside it."""
    lit = root / name / "literature"
    claims = lit / "verified_claims"
    claims.mkdir(parents=True, exist_ok=True)
    frontmatter = f'---\nfile: "{file}"\n---\n\n' if file else ""
    blocks = [f'## Claim {n}: c{n}\n\n> "{quote}"\n\n**ID:** c{n}\n'
              for n, quote in enumerate(quotes, start=1)]
    (claims / f"{key}.md").write_text(frontmatter + "\n".join(blocks), encoding="utf-8")
    if source:
        (lit / source).write_text("<p>source</p>", encoding="utf-8")
    return claims


def agreement(tmp_path: Path, a: list[str], b: list[str], **kw) -> dict:
    return repro.compare(run_dir(tmp_path, "a", a, **kw), run_dir(tmp_path, "b", b, **kw))


def score(tmp_path: Path, a: list[str], b: list[str], **kw) -> float | None:
    return agreement(tmp_path, a, b, **kw)["selection_agreement"]


CYRILLIC_A = "Производство стали в регионе устойчиво росло весь год"
CYRILLIC_B = "Потребление воды в городе заметно снизилось за год"
ARABIC_A = "ذكرت الدراسة أن المشاركين أكملوا جميع المراحل"
ARABIC_B = "أظهر التقرير أن الطلاب حضروا كل الجلسات"


@pytest.mark.parametrize("a, b", [(CYRILLIC_A, CYRILLIC_B), (ARABIC_A, ARABIC_B)])
def test_r1_r2_different_quotes_in_another_script_disagree(tmp_path, a, b):
    assert score(tmp_path, [a], [b]) == 0.0


def test_r3_quotes_differing_only_in_harakat_do_not_fully_agree(tmp_path):
    assert score(tmp_path, ["كَتَبَ الطَّالِبُ الدَّرْسَ فِي الْمَكْتَبَةِ"],
                 ["كتب الطالب الدرس في المكتبة"]) < 1.0


def test_r4_identical_quotes_agree_control(tmp_path):
    assert score(tmp_path, ["The trial enrolled every eligible patient"],
                 ["The trial enrolled every eligible patient"]) == 1.0


def test_r5_runs_without_quotations_have_no_selection_agreement(tmp_path):
    assert score(tmp_path, [], []) is None


@pytest.mark.parametrize("quote", ["$$", "", "&nbsp;"])
def test_r4_r5_an_identical_quotation_with_nothing_to_compare_is_one_shared_span(tmp_path,
                                                                                quote):
    result = agreement(tmp_path, [quote], [quote])
    assert (result["selection_agreement"], result["shared_spans"]) == (1.0, 1)


def test_selections_are_the_parsers_quotations_trimmed_of_ascii_whitespace(tmp_path):
    claims = run_dir(tmp_path, "a", ["&nbsp;", "  padded quote  ", "padded quote"])
    assert set(repro.run_quotes(claims)) == {(KEY, "\xa0"), (KEY, "padded quote")}


def test_r6_a_changed_arabic_numeral_lowers_agreement(tmp_path):
    sentence = "ذكرت الدراسة أن عدد المشاركين في المجموعة الأولى كان {}"
    assert score(tmp_path, [sentence.format("١٢")], [sentence.format("١٣")]) < 1.0


PADDED = "The reported value was {} in the reference cohort"


@pytest.mark.parametrize("a, b", [
    ("12%", "12‰"), ("-12", "+12"), ("x = 12", "x ≠ 12"),
    ("عدد الحالات ١٢", "عدد الحالات ١٣"),
])
@pytest.mark.parametrize("padded", [False, True])
def test_r7_a_changed_mark_or_numeral_disagrees(tmp_path, a, b, padded):
    if padded:
        a, b = PADDED.format(a), PADDED.format(b)
    assert score(tmp_path, [a], [b]) == 0.0


@pytest.mark.parametrize("padded", [False, True])
def test_r8_a_number_with_a_grouping_space_agrees_with_it_unspaced_control(tmp_path, padded):
    a, b = "1250", "1 250"
    if padded:
        a, b = PADDED.format(a), PADDED.format(b)
    assert score(tmp_path, [a], [b]) == 1.0


def test_r9_a_roman_numeral_glyph_and_its_letters_disagree(tmp_path):
    assert score(tmp_path, ["Section Ⅳ presents the primary endpoint in full"],
                 ["Section IV presents the primary endpoint in full"]) == 0.0


def test_r10_a_misdecoded_epsilon_disagrees_control(tmp_path):
    assert score(tmp_path, ["The construction is εclose to the maximum under this condition"],
                 ["The construction is ǫclose to the maximum under this condition"]) == 0.0


def test_r11_a_quote_repeated_in_one_run_is_one_selection_control(tmp_path):
    quote = "The trial enrolled every eligible patient"
    assert score(tmp_path, [quote, quote], [quote]) == 1.0


RETURN = "The annual return was {}12 percent in the base case"


@pytest.mark.parametrize("a", [[RETURN.format("+"), RETURN.format("-")],
                               [RETURN.format("-"), RETURN.format("+")]])
def test_r12_a_quote_differing_in_sign_is_its_own_selection(tmp_path, a):
    assert score(tmp_path, a, [RETURN.format("+")]) == 0.5


def test_r13_case_variants_are_separate_selections(tmp_path):
    assert score(tmp_path, ["The Trial Enrolled Every Eligible Patient At Each Site",
                            "The trial enrolled every eligible patient at each site"],
                 ["The trial enrolled every eligible patient at each site"]) == 0.5


@pytest.mark.parametrize("a", [["efﬁcient", "efficient"], ["efficient", "efﬁcient"]])
def test_r14_ligature_variants_are_separate_selections(tmp_path, a):
    sentence = "The most {} method was selected for the trial"
    assert score(tmp_path, [sentence.format(w) for w in a],
                 [sentence.format("efficient")]) == 0.5


CHANGE = "The recorded change was {} points in this cohort"
DASH_A, DASH_B, DASH_C = CHANGE.format("-12"), CHANGE.format("–12"), CHANGE.format("– 12")


@pytest.mark.parametrize("a", [[DASH_B, DASH_A, DASH_C], [DASH_A, DASH_B, DASH_C]])
def test_r15_three_dash_variants_against_one_score_a_third_in_either_order(tmp_path, a):
    result = agreement(tmp_path, a, [DASH_C])
    assert (result["selection_agreement"], result["shared_spans"]) == (0.333, 1)


ENDINGS_A = [CHANGE.format("- . -12"), CHANGE.format("– . –12")]
ENDINGS_B = [CHANGE.format("- . –12"), CHANGE.format("– . – 12")]


@pytest.mark.parametrize("a", [ENDINGS_A, ENDINGS_A[::-1]])
def test_r16_the_four_ending_pair_scores_one_in_either_order_control(tmp_path, a):
    assert score(tmp_path, a, ENDINGS_B) == 1.0


@pytest.mark.parametrize("a", [ENDINGS_A, ENDINGS_A[::-1]])
def test_r16_the_four_ending_pair_is_matched_one_to_one(tmp_path, a):
    assert agreement(tmp_path, a, ENDINGS_B)["shared_spans"] == 2
    edges = repro.selection_edges(set(a), True, set(ENDINGS_B), True)
    assert edges == {(ENDINGS_A[0], ENDINGS_B[0]), (ENDINGS_A[1], ENDINGS_B[0]),
                     (ENDINGS_A[1], ENDINGS_B[1])}
    assert repro.max_matching(edges) == 2


CONCENTRATION = "The measured concentration was {} units in the reference sample"
GROUPED = PADDED.format("1 250"), PADDED.format("1 250")


@pytest.mark.parametrize("pair, one, edges", [
    ((CONCENTRATION.format("10²"), CONCENTRATION.format("102")),
     CONCENTRATION.format("10²"), {(CONCENTRATION.format("10²"), CONCENTRATION.format("10²"))}),
    ((CONCENTRATION.format("10²"), CONCENTRATION.format("102")),
     CONCENTRATION.format("102"), {(CONCENTRATION.format("102"), CONCENTRATION.format("102"))}),
    (GROUPED, GROUPED[0], {(GROUPED[0], GROUPED[0])}),
    (GROUPED, GROUPED[1], {(GROUPED[1], GROUPED[1])}),
])
@pytest.mark.parametrize("order", [1, -1])
def test_r17_r18_number_variants_are_separate_selections(tmp_path, pair, one, edges, order):
    a = list(pair)[::order]
    assert score(tmp_path, a, [one]) == 0.5
    found = repro.selection_edges(set(a), True, {one}, True)
    assert found == edges and repro.max_matching(found) == 1


@pytest.mark.parametrize("order", [1, -1])
def test_r19_roman_numeral_case_variants_are_separate_selections(tmp_path, order):
    sentence = "Section {} introduces the apparatus and controls"
    a = [sentence.format("Ⅳ"), sentence.format("ⅳ")][::order]
    assert score(tmp_path, a, [sentence.format("Ⅳ")]) == 0.5


IDEOGRAPH = "樣本報告顯示參考組編號為{}並且完整記錄所有獨立觀察數據"


@pytest.mark.parametrize("one", ["六", "六"])
@pytest.mark.parametrize("order", [1, -1])
def test_r20_a_compatibility_ideograph_is_its_own_selection(tmp_path, one, order):
    a = [IDEOGRAPH.format("六"), IDEOGRAPH.format("六")][::order]
    b = IDEOGRAPH.format(one)
    assert score(tmp_path, a, [b]) == 0.5
    assert repro.selection_edges(set(a), True, {b}, True) == {(b, b)}


def test_r21_an_identical_quote_across_a_blank_line_agrees_control(tmp_path):
    quote = ("The sample contained ١٢ verified sequence reads.&#10;&#10;[...] The independent "
             "review confirmed the reported result.")
    result = agreement(tmp_path, [quote], [quote])
    assert (result["selection_agreement"], result["shared_spans"]) == (1.0, 1)


@pytest.mark.parametrize("source", [
    {"file": "literature/smith_2020.html"},
    {"source": "smith_2020.html"},
])
def test_r22_an_html_backed_ledger_is_compared_in_html_mode(tmp_path, source):
    assert score(tmp_path, [PRINTED], [MOVED], **source) == 0.0


def test_across_modes_each_direction_is_read_in_the_mode_of_the_selection_searched(tmp_path):
    bare = FACTOR.format("x")
    a = run_dir(tmp_path, "a", [PRINTED], file="literature/smith_2020.pdf")
    b = run_dir(tmp_path, "b", [bare], file="literature/smith_2020.html")
    assert vq.quote_in_text(PRINTED, bare, split_accents=False)
    assert not vq.quote_in_text(bare, PRINTED, split_accents=True)
    assert repro.compare(a, b)["selection_agreement"] == 0.0


def test_selections_of_different_keys_never_match_control(tmp_path):
    quote = "The trial enrolled every eligible patient"
    a = run_dir(tmp_path, "a", [quote], key="smith_2020")
    b = run_dir(tmp_path, "b", [quote], key="jones_2021")
    assert repro.compare(a, b)["selection_agreement"] == 0.0


def loose_claims(root: Path, name: str, quotes: list[str]) -> Path:
    """<root>/<name>/smith_2020.md quoting each of `quotes`, outside the conventional
    literature/verified_claims/ layout, with no file:."""
    claims = root / name
    claims.mkdir(parents=True)
    (claims / f"{KEY}.md").write_text("\n".join(
        f'## Claim {n}: c{n}\n\n> "{quote}"\n\n**ID:** c{n}\n'
        for n, quote in enumerate(quotes, start=1)), encoding="utf-8")
    return claims


def sidecar_only_root(root: Path) -> Path:
    """A project root whose only record of the source is the extract's sidecar naming
    an HTML file; no raw source is on disk."""
    extracted = root / "literature" / "extracted"
    extracted.mkdir(parents=True)
    (extracted / f"{KEY}.txt").write_text(PRINTED + "\n", encoding="utf-8")
    (extracted / f"{KEY}.source.sha256").write_text(
        f"{'0' * 64}  {KEY}.html\nextractor_version 3\n", encoding="utf-8")
    return root


def test_an_explicit_root_reads_the_sidecar_beside_its_own_extract_in_repro(tmp_path):
    root = sidecar_only_root(tmp_path / "proj")
    a = loose_claims(tmp_path / "a", "claims", [PRINTED])
    b = loose_claims(tmp_path / "b", "claims", [MOVED])
    result = repro.compare(a, b, repo_root=root)
    assert (result["selection_agreement"], result["shared_spans"]) == (0.0, 0)


def test_an_explicit_root_reads_the_sidecar_beside_its_own_extract_in_re_proof(tmp_path):
    root = sidecar_only_root(tmp_path / "proj")
    claims = loose_claims(tmp_path / "x", "claims", [PRINTED])
    cases = json.loads("[" + bench(tmp_path, [(KEY, MOVED), (KEY, PRINTED)])
                       .read_text(encoding="utf-8").strip().replace("\n", ",") + "]")
    proved, problems, _ = fe.reprove(cases, claims, repo_root=root)
    assert proved == ["c1"] and problems == [f"c0: quote not found in {KEY}.md"]


def html_root(root: Path) -> Path:
    """A project root holding the raw HTML source of KEY in its literature/."""
    (root / "literature").mkdir(parents=True)
    (root / "literature" / f"{KEY}.html").write_text("<p>source</p>", encoding="utf-8")
    return root


def repro_cli(capsys, *argv: str) -> dict:
    assert repro.main([*argv, "--json"]) == 0
    return json.loads(capsys.readouterr().out)


def test_the_repro_cli_infers_each_runs_root_from_its_nearest_literature_folder(tmp_path,
                                                                              capsys):
    root = html_root(tmp_path / "proj")
    a = loose_claims(root / "runs", "a", [PRINTED])
    b = loose_claims(root / "runs", "b", [MOVED])
    assert repro_cli(capsys, str(a), str(b))["selection_agreement"] == 0.0


def test_the_repro_cli_reads_an_explicit_root(tmp_path, capsys):
    root = html_root(tmp_path / "proj")
    a = loose_claims(tmp_path / "elsewhere", "a", [PRINTED])
    b = loose_claims(tmp_path / "elsewhere", "b", [MOVED])
    assert repro_cli(capsys, str(a), str(b), "--root", str(root))["selection_agreement"] == 0.0


def test_the_repro_cli_on_the_conventional_layout_matches_the_api_control(tmp_path, capsys):
    a = run_dir(tmp_path, "a", [PRINTED], source=f"{KEY}.html")
    b = run_dir(tmp_path, "b", [MOVED], source=f"{KEY}.html")
    assert repro_cli(capsys, str(a), str(b)) == repro.compare(a, b)


def test_a_run_with_no_inferred_root_keeps_its_own_mode_in_either_order(tmp_path, capsys):
    kit = html_root(tmp_path / "kit")
    a = loose_claims(kit, "claims", [PRINTED])
    b = loose_claims(tmp_path / "other", "claims", [FACTOR.format("x")])
    assert repro.project_root(b) is None
    expected = repro.selection_agreement(repro.run_quotes(a, kit), repro.run_quotes(b, None))
    forward = repro_cli(capsys, str(a), str(b))
    backward = repro_cli(capsys, str(b), str(a))
    assert (forward["selection_agreement"], forward["shared_spans"]) == expected
    assert (backward["selection_agreement"], backward["shared_spans"]) == expected


def test_the_project_root_prefers_the_nearest_config_over_a_nearer_literature_folder(
        tmp_path):
    root = tmp_path / "proj"
    (root / "a" / "literature").mkdir(parents=True)
    (root / "ledger.config.md").write_text("", encoding="utf-8")
    claims = loose_claims(root / "a", "claims", [])
    assert repro.project_root(claims) == root
    assert repro.project_root(root) == root


def test_the_project_root_falls_back_to_the_nearest_literature_folder(tmp_path):
    root = html_root(tmp_path / "proj")
    claims = loose_claims(root / "work", "claims", [])
    (root / "literature" / "verified_claims").mkdir()
    assert repro.project_root(claims) == root
    assert repro.project_root(root / "literature" / "verified_claims") == root


def test_without_a_config_or_literature_folder_there_is_no_inferred_root(tmp_path):
    assert repro.project_root(loose_claims(tmp_path, "claims", [])) is None


# --- §10 faithfulness_eval: re-proof --------------------------------------------------------

def bench(tmp_path: Path, quotes: list[tuple[str | None, str]]) -> Path:
    """A class-balanced benchmark: one case per (source_key, quote), gold labels
    alternating."""
    lines = []
    for n, (key, quote) in enumerate(quotes):
        case = {"id": f"c{n}", "slug": "s", "quote": quote, "inference": "i",
                "gold": ("out-of-context", "apt")[n % 2]}
        if key is not None:
            case["source_key"] = key
        lines.append(json.dumps(case, ensure_ascii=False))
    path = tmp_path / "bench.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


TRIAL = "The trial enrolled every eligible patient at each site"
GRANT = "The grant awarded to the laboratory was {}250 in total"


def eval_main(tmp_path: Path, quotes, ledger_quotes, *flags, **kw) -> int:
    claims = run_dir(tmp_path, "p", ledger_quotes, **kw)
    return fe.main(["--bench", str(bench(tmp_path, quotes)), "--claims-dir", str(claims),
                    *flags])


def verdicts(tmp_path: Path) -> Path:
    path = tmp_path / "verdicts.jsonl"
    path.write_text('{"id": "c0", "verdict": "apt"}\n{"id": "c1", "verdict": "apt"}\n',
                    encoding="utf-8")
    return path


def test_every_proved_case_exits_0_control(tmp_path):
    assert eval_main(tmp_path, [(KEY, TRIAL), (KEY, "every eligible patient")], [TRIAL]) == 0


def test_f1_a_failed_re_proof_with_score_exits_1(tmp_path):
    assert eval_main(tmp_path, [(KEY, TRIAL), (KEY, "a sentence the ledger never quotes")],
                     [TRIAL], "--score", str(verdicts(tmp_path))) == 1


def test_f2_a_failed_re_proof_with_score_and_json_prints_the_json_then_exits_1(tmp_path,
                                                                              capsys):
    assert eval_main(tmp_path, [(KEY, TRIAL), (KEY, "a sentence the ledger never quotes")],
                     [TRIAL], "--score", str(verdicts(tmp_path)), "--json") == 1
    captured = capsys.readouterr()
    assert json.loads(captured.out)["n_scored"] == 2
    assert "[INFO] found 1 of 2" in captured.err


def test_a_proved_re_proof_with_score_and_json_prints_only_the_json(tmp_path, capsys):
    assert eval_main(tmp_path, [(KEY, TRIAL), (KEY, "every eligible patient")], [TRIAL],
                     "--score", str(verdicts(tmp_path)), "--json") == 0
    assert json.loads(capsys.readouterr().out)["n_scored"] == 2


def test_with_json_and_no_score_stdout_is_empty(tmp_path, capsys):
    assert eval_main(tmp_path, [(KEY, TRIAL), (KEY, "every eligible patient")], [TRIAL],
                     "--json") == 0
    captured = capsys.readouterr()
    assert captured.out == "" and "[INFO] found 2 of 2" in captured.err


BAD_INPUT_MODES = [["--emit-blind"], [], ["--score", "VERDICTS"], ["--claims-dir", "CLAIMS"],
                   ["--score", "VERDICTS", "--json"]]


def _bad_input_argv(tmp_path: Path, bench_path: Path, mode: list[str]) -> list[str]:
    claims = run_dir(tmp_path, "p", [TRIAL])
    swap = {"VERDICTS": str(verdicts(tmp_path)), "CLAIMS": str(claims)}
    return ["--bench", str(bench_path), *(swap.get(arg, arg) for arg in mode)]


@pytest.mark.parametrize("mode", BAD_INPUT_MODES)
def test_a_malformed_benchmark_exits_2_in_every_mode(tmp_path, capsys, mode):
    bad = tmp_path / "bad.jsonl"
    bad.write_text("{bad json\n", encoding="utf-8")
    assert fe.main(_bad_input_argv(tmp_path, bad, mode)) == 2
    captured = capsys.readouterr()
    assert "[ERROR]" in captured.err and captured.out == ""


@pytest.mark.parametrize("verdict_line", ['{"id": "c0", "verdict": "unknown"}', "{bad json"])
@pytest.mark.parametrize("flags", [[], ["--json"]])
def test_a_bad_verdicts_file_exits_2(tmp_path, capsys, verdict_line, flags):
    path = tmp_path / "bad_verdicts.jsonl"
    path.write_text(verdict_line + "\n", encoding="utf-8")
    good = bench(tmp_path, [(KEY, TRIAL), (KEY, TRIAL)])
    assert fe.main(["--bench", str(good), "--score", str(path), *flags]) == 2
    captured = capsys.readouterr()
    assert "[ERROR]" in captured.err and captured.out == ""


WRONG_SHAPE_BENCH_LINES = [
    "[1, 2]",
    '"x"',
    '{"id": "c0", "quote": 5, "inference": "i", "gold": "out-of-context", "source_key": "k"}',
    '{"id": "c0", "quote": "q", "inference": ["i"], "gold": "apt"}',
]


@pytest.mark.parametrize("line", WRONG_SHAPE_BENCH_LINES)
@pytest.mark.parametrize("mode", BAD_INPUT_MODES)
def test_a_benchmark_line_of_the_wrong_shape_exits_2(tmp_path, capsys, line, mode):
    bad = tmp_path / "bad.jsonl"
    bad.write_text(line + "\n", encoding="utf-8")
    assert fe.main(_bad_input_argv(tmp_path, bad, mode)) == 2
    captured = capsys.readouterr()
    assert "[ERROR]" in captured.err and captured.out == ""


@pytest.mark.parametrize("verdict_line",
                         ['["c0", "apt"]', '"c0 apt"', '{"id": 7, "verdict": "apt"}'])
def test_a_verdict_line_of_the_wrong_shape_exits_2(tmp_path, capsys, verdict_line):
    path = tmp_path / "bad_verdicts.jsonl"
    path.write_text(verdict_line + "\n", encoding="utf-8")
    good = bench(tmp_path, [(KEY, TRIAL), (KEY, TRIAL)])
    assert fe.main(["--bench", str(good), "--score", str(path)]) == 2
    assert "[ERROR]" in capsys.readouterr().err


@pytest.mark.parametrize("which", ["--bench", "--score"])
def test_a_missing_input_file_exits_2(tmp_path, capsys, which):
    good = bench(tmp_path, [(KEY, TRIAL), (KEY, TRIAL)])
    absent = str(tmp_path / "absent.jsonl")
    argv = (["--bench", absent] if which == "--bench"
            else ["--bench", str(good), "--score", absent])
    assert fe.main(argv) == 2
    assert "[ERROR]" in capsys.readouterr().err


@pytest.mark.parametrize("separator", [" ", " ", "\u0085", "\x0b", "\x0c"])
def test_a_line_separator_inside_a_json_string_is_text(tmp_path, capsys, separator):
    path = bench(tmp_path, [(KEY, f"a{separator}b"), (KEY, TRIAL)])
    assert fe.main(["--bench", str(path), "--emit-blind"]) == 0
    cases = [json.loads(line) for line in capsys.readouterr().out.split("\n") if line]
    assert cases[0]["quote"] == f"a{separator}b" and len(cases) == 2


@pytest.mark.parametrize("separator", [" ", "\u0085", "\x0b"])
@pytest.mark.parametrize("which", ["--bench", "--score"])
def test_two_records_on_one_physical_line_exit_2(tmp_path, capsys, separator, which):
    good = bench(tmp_path, [(KEY, TRIAL), (KEY, TRIAL)])
    joined = tmp_path / "joined.jsonl"
    source = good if which == "--bench" else verdicts(tmp_path)
    joined.write_text(separator.join(source.read_text(encoding="utf-8").split("\n")[:-1])
                      + "\n", encoding="utf-8")
    argv = (["--bench", str(joined), "--emit-blind"] if which == "--bench"
            else ["--bench", str(good), "--score", str(joined)])
    assert fe.main(argv) == 2
    captured = capsys.readouterr()
    assert "[ERROR]" in captured.err and captured.out == ""


@pytest.mark.parametrize("which", ["--bench", "--score"])
def test_a_deeply_nested_line_exits_2(tmp_path, capsys, which):
    deep = tmp_path / "deep.jsonl"
    deep.write_text("[" * 100_000 + "]" * 100_000 + "\n", encoding="utf-8")
    good = bench(tmp_path, [(KEY, TRIAL), (KEY, TRIAL)])
    argv = (["--bench", str(deep), "--emit-blind"] if which == "--bench"
            else ["--bench", str(good), "--score", str(deep)])
    assert fe.main(argv) == 2
    assert "[ERROR] bad input" in capsys.readouterr().err


@pytest.mark.parametrize("mode", BAD_INPUT_MODES)
def test_a_lone_surrogate_in_a_benchmark_exits_2(tmp_path, capsys, mode):
    bad = tmp_path / "bad.jsonl"
    bad.write_text('{"id": "c0", "quote": "\\ud800", "inference": "i", "gold": "apt"}\n'
                   '{"id": "c1", "quote": "q", "inference": "i", "gold": "out-of-context"}\n',
                   encoding="utf-8")
    assert fe.main(_bad_input_argv(tmp_path, bad, mode)) == 2
    captured = capsys.readouterr()
    assert "[ERROR]" in captured.err and captured.out == ""


def test_an_unreadable_ledger_is_a_re_proof_problem_and_the_score_still_prints(tmp_path,
                                                                               capsys):
    claims = run_dir(tmp_path, "p", [TRIAL])
    (claims / f"{KEY}.md").write_bytes(b"\xff\n")
    path = bench(tmp_path, [(KEY, TRIAL), (KEY, TRIAL)])
    assert fe.main(["--bench", str(path), "--claims-dir", str(claims),
                    "--score", str(verdicts(tmp_path)), "--json"]) == 1
    captured = capsys.readouterr()
    assert json.loads(captured.out)["n_scored"] == 2
    assert f"cannot read {KEY}.md" in captured.err


@pytest.mark.parametrize("option", ["--score", "--claims-dir", "--root"])
def test_an_empty_path_argument_exits_2(tmp_path, capsys, option):
    path = bench(tmp_path, [(KEY, TRIAL), (KEY, TRIAL)])
    claims = run_dir(tmp_path, "p", [TRIAL])
    argv = ["--bench", str(path), option, ""]
    if option == "--root":
        argv += ["--claims-dir", str(claims)]
    assert fe.main(argv) == 2
    captured = capsys.readouterr()
    assert "[ERROR] bad input" in captured.err and captured.out == ""


def test_the_cli_reads_the_root_above_a_loose_claims_dir(tmp_path, capsys):
    root = html_root(tmp_path / "proj")
    claims = loose_claims(root, "claims", [PRINTED])
    path = bench(tmp_path, [(KEY, MOVED), (KEY, PRINTED)])
    assert fe.main(["--bench", str(path), "--claims-dir", str(claims)]) == 1
    assert "found 1 of 2" in capsys.readouterr().out


def test_the_cli_reads_an_explicit_root(tmp_path, capsys):
    root = html_root(tmp_path / "proj")
    claims = loose_claims(tmp_path / "elsewhere", "claims", [PRINTED])
    path = bench(tmp_path, [(KEY, MOVED), (KEY, PRINTED)])
    assert fe.main(["--bench", str(path), "--claims-dir", str(claims),
                    "--root", str(root)]) == 1
    assert "found 1 of 2" in capsys.readouterr().out


def test_the_cli_prefers_a_config_root_over_a_nearer_literature_folder(tmp_path, capsys):
    root = html_root(tmp_path / "proj")
    (root / "ledger.config.md").write_text("", encoding="utf-8")
    (root / "sub" / "literature").mkdir(parents=True)
    claims = loose_claims(root / "sub", "claims", [PRINTED])
    path = bench(tmp_path, [(KEY, MOVED), (KEY, PRINTED)])
    assert fe.main(["--bench", str(path), "--claims-dir", str(claims)]) == 1
    assert "found 1 of 2" in capsys.readouterr().out


def test_f4_a_changed_currency_is_not_re_proved(tmp_path, capsys):
    assert eval_main(tmp_path, [(KEY, GRANT.format("€")), (KEY, TRIAL)],
                     [GRANT.format("$"), TRIAL]) == 1
    assert "c0: quote not found" in capsys.readouterr().err


@pytest.mark.parametrize("source", [
    {"file": "literature/smith_2020.html"},
    {"source": "smith_2020.html"},
])
def test_f5_a_moved_accent_is_not_re_proved_against_an_html_backed_ledger(tmp_path, capsys,
                                                                          source):
    assert eval_main(tmp_path, [(KEY, MOVED), (KEY, TRIAL)], [PRINTED, TRIAL], **source) == 1
    assert "c0: quote not found" in capsys.readouterr().err


def test_f6_emit_blind_with_a_claims_dir_does_not_re_prove_control(tmp_path):
    assert eval_main(tmp_path, [(KEY, "never quoted"), ("absent", TRIAL)], [TRIAL],
                     "--emit-blind") == 0


def test_a_quote_found_only_outside_the_ledgers_quotations_is_not_re_proved(tmp_path):
    claims = run_dir(tmp_path, "p", [TRIAL])
    ledger = claims / f"{KEY}.md"
    ledger.write_text(ledger.read_text(encoding="utf-8")
                      + "\nThe reviewers noted that the cohort was small.\n", encoding="utf-8")
    assert fe.main(["--bench", str(bench(tmp_path, [(KEY, TRIAL), (KEY, "the cohort was small")])),
                    "--claims-dir", str(claims)]) == 1


def test_allow_missing_skips_a_case_without_a_source_key_control(tmp_path):
    assert eval_main(tmp_path, [(KEY, TRIAL), (None, "anything")], [TRIAL],
                     "--allow-missing") == 0


def test_a_run_that_skipped_every_case_exits_1(tmp_path):
    assert eval_main(tmp_path, [(None, TRIAL), ("absent", TRIAL)], [TRIAL],
                     "--allow-missing") == 1


@pytest.mark.parametrize("kind", ["file", "missing"])
def test_the_repro_cli_refuses_a_root_that_is_not_a_directory(tmp_path, capsys, kind):
    html_root(tmp_path / "proj")
    a = loose_claims(tmp_path / "elsewhere", "a", [PRINTED])
    b = loose_claims(tmp_path / "elsewhere", "b", [MOVED])
    bad = tmp_path / "not_a_dir"
    if kind == "file":
        bad.write_text("x", encoding="utf-8")
    assert repro.main([str(a), str(b), "--root", str(bad), "--json"]) == 2
    captured = capsys.readouterr()
    assert "[ERROR]" in captured.err and captured.out == ""


@pytest.mark.parametrize("kind", ["file", "missing"])
def test_the_eval_cli_refuses_a_root_that_is_not_a_directory(tmp_path, capsys, kind):
    html_root(tmp_path / "proj")
    claims = loose_claims(tmp_path / "elsewhere", "claims", [PRINTED])
    path = bench(tmp_path, [(KEY, MOVED), (KEY, PRINTED)])
    bad = tmp_path / "not_a_dir"
    if kind == "file":
        bad.write_text("x", encoding="utf-8")
    assert fe.main(["--bench", str(path), "--claims-dir", str(claims),
                    "--root", str(bad)]) == 2
    captured = capsys.readouterr()
    assert "[ERROR] bad input" in captured.err and captured.out == ""
