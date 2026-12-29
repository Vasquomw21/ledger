# Acceptance fixtures for the quote check across scripts, accents, currencies and omitted
# numbers. Each test names what it pins; the verdicts are the specification's. A test
# whose name ends in `_control` holds at verifier 4 too and pins the intended verdict; a
# `_limit_pin` asserts a documented limit at its current verdict. Mode is PDF (split
# accents repaired) unless a test passes HTML mode. "Padded" spans sit in a sentence long
# enough to pass the 25-character assertion gate.
import importlib.util
import re
import time
from pathlib import Path

import pytest

import verify_quotes as vq

# The examples repo sits beside the kit's checkout, which may be a worktree nested in it.
EXAMPLE_DIR = next(
    (parent / "ledger-examples" / "quantum_genomics_ledger" / "literature"
     for parent in Path(__file__).resolve().parents if (parent / "ledger-examples").is_dir()),
    Path(__file__).resolve().parents[2] / "ledger-examples" / "quantum_genomics_ledger"
    / "literature")
HTML = False
PDF = True


def _mode(split_accents: bool) -> dict:
    """The mode keyword, passed only for HTML mode so PDF-mode calls keep the
    positional signature."""
    return {} if split_accents else {"split_accents": False}


def classify(span: str, source: str, split_accents: bool = PDF) -> str:
    """The six-argument verdict, with every haystack built in one mode."""
    kw = _mode(split_accents)
    hay, positions = vq.norm_with_positions(source, **kw)
    return vq.classify_span(span, hay, vq.letters(source, **kw), vq.mathless(source, **kw),
                            source, positions, **kw)


def classify4(span: str, source: str, split_accents: bool = PDF) -> str:
    """The four-argument verdict (no raw text, no positions)."""
    kw = _mode(split_accents)
    return vq.classify_span(span, vq.norm(source, **kw), vq.letters(source, **kw),
                            vq.mathless(source, **kw), **kw)


def found(quote: str, text: str, split_accents: bool = PDF) -> bool:
    return vq.quote_in_text(quote, text, **_mode(split_accents))


def _write_ledger(folder: Path, quote: str, source: str) -> Path:
    (folder / "smith_2020.txt").write_text(source, encoding="utf-8")
    ledger = folder / "smith_2020.md"
    ledger.write_text(f'> "{quote}"\n', encoding="utf-8")
    return ledger


def ledger_passes(tmp_path: Path, quote: str, source: str) -> bool:
    """Does a standalone ledger holding only `quote` verify against `source`?"""
    tally = vq.check_ledger("smith_2020", _write_ledger(tmp_path, quote, source), tmp_path)
    return vq.verdict_for(tally) == "pass"


def span_verdicts(tmp_path: Path, quote: str, source: str) -> list[str]:
    """The verdict of each ellipsis span of `quote`, as check_ledger reports them."""
    log: list[str] = []
    vq.check_ledger("smith_2020", _write_ledger(tmp_path, quote, source), tmp_path, log=log)
    return [m.group(1) for line in log
            if (m := re.match(r"^  \[(PASS\*|PASS~|PASS|FAIL|SKIP)\]", line))
            and "nothing verifiable" not in line]


def example(key: str) -> str:
    """A worked-example extract; the test is skipped where the examples repo is absent."""
    path = EXAMPLE_DIR / "extracted" / f"{key}.txt"
    if not path.is_file():
        pytest.skip(f"worked-example extract absent: {path}")
    return path.read_text(encoding="utf-8")


def render(markup: str) -> str:
    """markup laid out as extract_text lays out an HTML source."""
    bs4 = pytest.importorskip("bs4")
    pytest.importorskip("lxml")
    from bs4.element import CData, NavigableString
    from html_render import html_text
    return html_text(bs4.BeautifulSoup(f"<p>{markup}</p>", "lxml"), (NavigableString, CData))


def assertable(quote: str) -> bool:
    """Does a claim quoting only `quote` carry an assertable quotation?"""
    from ledger_md import carries_assertable_quotation, claim_blocks
    blocks = claim_blocks(f'## Claim 1: x\n\n> "{quote}"\n')
    return carries_assertable_quotation(blocks[0])


# --- 13.1 letters of every script, boundaries, marks --------------------------------------

S1_QUOTE = "The archive records the form við in the surviving manuscript"


def test_s1_an_old_norse_letter_change_fails_the_span_and_the_ledger(tmp_path):
    source = S1_QUOTE.replace("við", "viþ")
    assert classify(S1_QUOTE, source) == "FAIL"
    assert not ledger_passes(tmp_path, S1_QUOTE, source)


def test_s1_the_exact_old_norse_quote_passes_control():
    assert classify(S1_QUOTE, S1_QUOTE) == "PASS"


S2_SENTENCES = [
    ("Производство стали в регионе устойчиво росло",
     "Производство стали в регионе устойчиво росла"),
    ("この研究では全ての試料を管理された条件の下で詳しく分析した",
     "この研究では全ての試料を管理された条件の下で詳しく分折した"),
    ("Τα αποτελέσματα εξαρτώνται από την παράμετρο",
     "Τα αποτελέσματα εξαρτώνται από την παράμετρα"),
    ("كَتَبَ الطَّالِبُ الدَّرْسَ فِي الْمَكْتَبَةِ الْكَبِيرَةِ",
     "كَسَبَ الطَّالِبُ الدَّرْسَ فِي الْمَكْتَبَةِ الْكَبِيرَةِ"),
]


@pytest.mark.parametrize("sentence, changed", S2_SENTENCES)
def test_s2_a_sentence_in_any_script_passes(sentence, changed):
    assert classify(sentence, sentence) == "PASS"


@pytest.mark.parametrize("sentence, changed", S2_SENTENCES)
def test_s2_one_changed_letter_in_any_script_fails(sentence, changed):
    assert classify(changed, sentence) == "FAIL"


def test_s3_a_changed_cyrillic_word_in_an_english_carrier_fails():
    carrier = "The visitors recorded the old word {} in the village register"
    assert classify(carrier.format("дом"), carrier.format("дым")) == "FAIL"


def test_s4_a_changed_cyrillic_quotation_fails_the_ledger_control(tmp_path):
    assert not ledger_passes(tmp_path, "The report concluded, «Производство устойчиво росло»",
                             "The report concluded, «Производство снижалось»")


def test_s5_a_changed_greek_letter_fails_the_ledger(tmp_path):
    quote = "The samples analysed were α specimens collected in winter"
    assert not ledger_passes(tmp_path, quote, quote.replace("α", "β"))


DEVANAGARI = "The glossary lists the word {} among the common terms"


def test_s6_a_devanagari_word_missing_its_vowel_sign_fails():
    assert classify(DEVANAGARI.format("कल"), DEVANAGARI.format("काल")) == "FAIL"


def test_s6_the_exact_devanagari_word_passes_control():
    assert classify(DEVANAGARI.format("कल"), DEVANAGARI.format("कल")) == "PASS"


def test_s7_a_quote_ending_inside_a_devanagari_group_fails_on_every_path():
    assert classify("The glossary lists the common word कल",
                    "The glossary lists the common word कला in the index") == "FAIL"


def test_s8_a_quote_ending_inside_a_ligature_fails_on_every_path():
    assert classify("The committee found the new procedure was more ef",
                    "The committee found the new procedure was more eﬃcient overall") == "FAIL"


@pytest.mark.parametrize("syllable", ["각", "각"])
def test_s9_a_hangul_syllable_missing_its_final_consonant_fails(syllable):
    carrier = "The Korean syllable recorded in the opening line is {}"
    assert classify(carrier.format("가"), carrier.format(syllable)) == "FAIL"


def test_a_repaired_hangul_vowel_continues_its_syllable():
    carrier = "The Korean syllable recorded in the opening line is {}"
    assert classify(carrier.format("ᄀ"), carrier.format("ᄀˆᅡ")) == "FAIL"


VIRAMA = "The dictionary records the orthographic example {}"


@pytest.mark.parametrize("ending", ["क्ष", "क्‍ष"])
def test_s10_a_quote_ending_at_a_virama_fails_against_a_conjunct(ending):
    assert classify(VIRAMA.format("क्"), VIRAMA.format(ending)) == "FAIL"
    assert not found(VIRAMA.format("क्"), VIRAMA.format(ending))


def test_a_zwnj_after_a_virama_does_not_carry_the_next_consonant_control():
    assert classify(VIRAMA.format("क्"), VIRAMA.format("क्‌ष")) == "PASS"


@pytest.mark.parametrize("ending", ["क़्ष", "क़्ष", "क़्ष"])
def test_s11_a_nukta_virama_quote_fails_whatever_the_mark_order(ending):
    assert classify(VIRAMA.format("क़्"), VIRAMA.format(ending)) == "FAIL"


def test_s12_an_independently_displayed_mark_is_compared():
    carrier = "The mark {} changes the reading of the next vowel"
    assert classify(carrier.format("◌́"), carrier.format("◌̀")) == "FAIL"


def test_s13_a_roman_numeral_glyph_matches_its_letters_control():
    assert classify("Section IV presents the primary endpoint in full",
                    "Section Ⅳ presents the primary endpoint in full") == "PASS"


def test_s14_a_quote_of_bare_combining_marks_fails_the_ledger_control(tmp_path):
    marks = "́" * 25
    assert not ledger_passes(tmp_path, marks, marks)


def test_s15_o_with_ogonek_reaches_only_the_maths_fallback_control():
    quote = "The Old Norse glossary records ǫ in the opening line"
    assert classify(quote, quote.replace("ǫ", "ε")) == "PASS~"


def test_s16_a_misdecoded_epsilon_reaches_the_maths_fallback_control():
    quote = "The construction is εclose to the maximum under this condition"
    assert classify(quote, quote.replace("εclose", "ǫclose")) == "PASS~"


def test_s17_an_acute_accent_is_compared():
    carrier = "The form {} appears in the opening line of the text"
    assert classify(carrier.format("sé"), carrier.format("se")) == "FAIL"


def test_s18_a_variation_selector_is_never_compared_control():
    quote = "The Acme™ platform reported strong growth in every region"
    assert classify(quote, quote.replace("™", "™️")) == "PASS"


def test_s19_an_ideographic_variation_selector_is_never_compared_control():
    quote = "The family name 葛城 is recorded in the regional archive"
    assert classify(quote, quote.replace("葛城", "葛\U000e0100城")) == "PASS"


@pytest.mark.parametrize("selector", ["͏", "᠋", "᠌", "᠍", "᠏"])
def test_grapheme_joiner_and_mongolian_selectors_are_never_compared_control(selector):
    quote = "The committee reviewed the proposal carefully before voting"
    assert classify(quote, quote.replace("proposal", f"propo{selector}sal")) == "PASS"


def test_s20_a_lost_h_bar_in_prose_fails():
    quote = "The calculated correction is proportional to ħ across the admissible region"
    assert classify(quote, quote.replace(" ħ", "")) == "FAIL"


def test_s21_a_lost_planck_constant_in_a_short_big_o_fails():
    assert classify("The error is O(ℏ) near this point",
                    "The error is O() near this point") == "FAIL"


def test_s22_a_lost_currency_sign_beside_a_big_o_fails():
    assert classify(
        "The algorithm reports costs in £ and runs in O(√N) for the reference inputs",
        "The algorithm reports costs in and runs in O() for the reference inputs") == "FAIL"


def test_s23_a_duplicated_annotation_letter_fails_in_html_mode():
    assert classify("The bound for the phase is θ for the reference samples",
                    "The bound for the phase is θθ for the reference samples", HTML) == "FAIL"


def test_s24_compatibility_variants_of_phi_match():
    quote = "Τα αποτελέσματα εξαρτώνται από την παράμετρο ϕ στο τελικό μοντέλο"
    assert classify(quote, quote.replace("ϕ", "φ")) == "PASS"


def test_s24_a_bare_phi_is_found_in_its_compatibility_variant_control():
    assert found("ϕ", "φ")


def test_s25_iota_subscript_is_compared():
    quote = "The manuscript uses ᾳ throughout the following critical passage"
    assert classify(quote, quote.replace("ᾳ", "α")) == "FAIL"


def test_s25_a_bare_iota_subscript_is_not_found_in_alpha():
    assert not found("ᾳ", "α")


# --- S26 / §3.11: hand-written expected outputs of the normaliser -------------------------

@pytest.mark.parametrize("raw, expected, positions", [
    ("ά̣", "ά̣", [0, 0, 0]),
    ("ά̣", "ά̣", [0, 0, 0]),
    ("ά̣", "ά̣", [0, 0, 0]),
    ("ﬁx", "fix", [0, 0, 1]),
    ("a eﬃ", "aeffi", [0, 2, 3, 3, 3]),
    ("́a", "a", [1]),
    ("x ´  y", "xy", [0, 5]),
    (" ͅa", "a", [2]),
    ("ᾳ", "αι", [0, 0]),
    ("x ١٢", "x##", [0, 2, 3]),
    ("＄5 ₨", "$5rs", [0, 1, 3, 3]),
    ("caf´e", "café", [0, 1, 2, 3, 3]),
    ("caf´ e", "café", [0, 1, 2, 3, 3]),
    ("˙ˆx", "x̂̇", [0, 0, 0]),
    ("a ˙ ˆ x", "ax̂̇", [0, 2, 2, 2]),
    ("ı̂", "î", [0, 0]),
    ("ı", "ı", [0]),
    ("ȷ⃗", "ȷ", [0]),
    ("ı͏", "ı", [0]),
    ("Größe", "grösse", [0, 1, 2, 2, 3, 3, 4]),
])
def test_s26_norm_and_positions_give_the_hand_written_outputs(raw, expected, positions):
    assert vq.norm(raw) == expected
    assert vq.norm_with_positions(raw) == (expected, positions)


@pytest.mark.parametrize("raw, expected, positions", [
    ("caf´e", "cafe", [0, 1, 2, 4]),
    ("˙ˆx", "x", [2]),
    ("x¨ remains", "xremains", [0, 3, 4, 5, 6, 7, 8, 9]),
])
def test_s26_html_mode_leaves_spacing_accents_unrepaired(raw, expected, positions):
    assert vq.norm(raw, split_accents=False) == expected
    assert vq.norm_with_positions(raw, split_accents=False) == (expected, positions)


@pytest.mark.parametrize("raw", ["각", "각"])
def test_s26_a_hangul_syllable_decomposes_into_one_group(raw):
    assert vq.norm_with_positions(raw) == ("각", [0, 0, 0])


# --- 13.2 currency and comparators --------------------------------------------------------

CURRENCY = "The grant awarded to the laboratory was {} in total"


@pytest.mark.parametrize("quote, source", [
    ("$250 million", "€250 million"),
    ("250 million €", "250 million $"),
])
def test_c1_c2_a_substituted_currency_fails(quote, source):
    assert classify(CURRENCY.format(quote), CURRENCY.format(source)) == "FAIL"


def test_c3_a_substituted_currency_in_a_digit_free_quote_fails_the_ledger(tmp_path):
    quote = "The ticker displays the currency symbol € before the value"
    assert not ledger_passes(tmp_path, quote, quote.replace("€", "$"))


@pytest.mark.parametrize("quote, source", [("＄250", "$250"), ("250 €", "250\n€")])
def test_c4_c5_currency_variants_that_say_the_same_pass_control(quote, source):
    assert classify(CURRENCY.format(quote), CURRENCY.format(source)) == "PASS"


def test_c6_a_fullwidth_currency_sign_between_amounts_matches():
    assert classify(CURRENCY.format("250 $ 450 $"), CURRENCY.format("250 ＄ 450 ＄")) == "PASS"


@pytest.mark.parametrize("quote, source", [
    ("$250 million was allocated to operating costs",
     "In 2023 $250 million was allocated to operating costs."),
    ("Consolidated revenue from the first division was 250 €",
     "Consolidated revenue from the first division was 250 €\n450 € was reported for the "
     "second division."),
    ("The audited report counted 12.", "The audited report counted 12. $450 was spent on "
     "transport."),
    ("The recorded change was -12 points in this cohort",
     "The recorded change was −12 points in this cohort"),
])
def test_c7_c8_currency_and_sign_controls_pass_control(quote, source):
    assert classify(quote, source) == "PASS"


@pytest.mark.parametrize("quote, source", [
    ("The audited report counted 12 $.",
     "The audited report counted 12. $\n450 was spent on transport."),
    ("The two division totals were 12$ 450 for the reporting period",
     "The two division totals were 12 $450 for the reporting period"),
])
def test_c9_c10_a_sign_taken_from_the_next_amount_passes_limit_pin(quote, source):
    assert classify(quote, source) == "PASS"


ESTIMATE = "The estimated parameter was {} in the reference cohort"


@pytest.mark.parametrize("quote, source, verdict", [
    ("x = 12", "x ≠ 12", "FAIL"),
    ("x != 12", "x ≠ 12", "PASS"),
    ("x ≠ 12", "x ≠ 12", "FAIL"),
])
def test_c11_c12_c15_comparators_control(quote, source, verdict):
    assert classify(ESTIMATE.format(quote), ESTIMATE.format(source)) == verdict


def test_c13_a_negated_comparator_before_a_quote_start_fails_control():
    assert classify("12 was reported as the reference threshold across the second test",
                    "x ≠ 12 was reported as the reference threshold across the second test"
                    ) == "FAIL"


def test_c14_omitting_a_negated_relation_written_with_an_overlay_fails_control():
    assert classify("The lower bound for this group was 12 units in the reference cohort",
                    "The lower bound for this group was ≰ 12 units in the reference cohort"
                    ) == "FAIL"


# --- 13.3 numerals and callouts -----------------------------------------------------------

Q = "The method was applied to all samples under controlled conditions"


def template(x: str) -> str:
    return f"The method {x} was applied to all samples under controlled conditions"


@pytest.mark.parametrize("count", ["12", "١٢"])
def test_n1_n2_an_omitted_spaced_count_fails_the_span_and_the_ledger(tmp_path, count):
    quote = "the remaining plants in the region"
    source = f"the {count} remaining plants in the region"
    assert classify(quote, source) == "FAIL"
    assert not ledger_passes(tmp_path, quote, source)


def test_n3_committed_glued_callouts_stay_pass_star_control():
    source = "the method,54 was applied to the sample under controlled conditions"
    assert classify("the method was applied to the sample", source) == "PASS*"
    assert classify4("the method was applied to the sample", source) == "PASS*"


def test_n4_the_committed_arute_span_across_a_bracketed_citation_stays_pass_star_control():
    source = example("arute_2019")
    quotes, _ = vq.extract_quotes(EXAMPLE_DIR / "verified_claims" / "arute_2019.md")
    quote = next(q for q in quotes if "Grover" in q)
    assert classify(quote, source) == "PASS*"


def test_n5_a_numeral_glued_inside_mixed_parentheses_is_a_callout_control():
    assert classify("The dosage was stable (as shown in the appendix) across all samples",
                    "The dosage was stable (as shown42 in the appendix) across all samples"
                    ) == "PASS*"


@pytest.mark.parametrize("brackets", ["({} ineligible)", "{{{} ineligible}}",
                                      "（{} ineligible）", "【{} ineligible】"])
def test_n6_a_spaced_count_inside_mixed_brackets_is_a_barrier(brackets):
    carrier = "The {} plants remained in the greenhouse throughout the trial"
    quote = carrier.format(brackets.format("").replace(" ineligible", "ineligible"))
    assert classify(quote, carrier.format(brackets.format("12"))) == "FAIL"


def test_a_spaced_count_after_a_word_is_a_barrier():
    assert classify("The remaining plants stayed in the greenhouse throughout the trial",
                    "The 12 remaining plants stayed in the greenhouse throughout the trial"
                    ) == "FAIL"


@pytest.mark.parametrize("x", ["(19, 54)", "[19—54]", "[19͏]", "[19‏]", "( 2.5 )",
                               "[19; 54]", "[19  54]", "[19,\t54]", "[19‐54]",
                               "[19‑54]", "[24–\n26, 29]"])
def test_n7_n8_n13_n16_n20_bracketed_and_glued_callouts_may_be_omitted_control(x):
    assert classify(Q, template(x)) == "PASS*"


def test_a_low_quotation_mark_before_a_number_glues_it_control():
    assert classify(Q, "The method‚12 was applied to all samples under controlled conditions"
                    ) == "PASS*"


def test_a_bracketed_citation_wrapped_across_a_blank_line_is_a_barrier():
    assert classify(Q, template("[24–\n\n26, 29]")) == "FAIL"


def test_a_numeral_glued_to_a_repaired_accent_goes_with_its_group():
    assert classify(Q, template("ˆ二")) == "PASS*"


def test_n9_a_bracketed_citation_wrapped_across_a_line_is_a_callout_control():
    quote = ("For a given circuit, we collect the measured bitstrings {xi} and compute the "
             "linear XEB fidelity, which is the mean of the simulated probabilities of the "
             "bitstrings we measured")
    assert classify(quote, example("arute_2019")) == "PASS*"


@pytest.mark.parametrize("quote", [
    ("For the abstract applications in Refs., it is important for C to be operational, "
     "so that small values of C imply that the task is almost accomplished"),
    ("Finally, we remark that some strategies have been developed to mitigate the effects of "
     "barren plateaus. While these methods are promising and have been shown to work in "
     "certain cases"),
])
def test_cerezo_wrapped_citations_may_be_omitted_control(quote):
    assert classify(quote, example("cerezo_2021")) == "PASS*"


def test_n10_a_page_number_alone_on_its_line_may_be_omitted_control():
    quote = ("This is because the notion that it would take a classical computer an entire "
             "clock cycle to do what a quantum computer could accomplish with a single "
             "Toffoli is very generous to the quantum computer.")
    assert classify(quote, example("babbush_2021")) == "PASS*"


def test_n11_a_bare_page_number_line_in_reiher_may_be_omitted_control():
    quote = ("The majority of the cost of quantum error correction arises from the need to "
             "perform a universal set of quantum gates.")
    assert classify(quote, example("reiher_2017")) == "PASS*"


def test_n12_an_equation_label_may_be_omitted_control():
    quote = ("For example, for 𝑧 ∈ ℤ𝑚 and integers 𝑥 and 𝑦, the statement 𝑧 ← 𝑥 + 𝑦 "
             "means that 𝑧 is assigned the value 𝑥 + 𝑦 mod 𝑚.")
    assert classify(quote, example("nist_2024")) == "PASS*"


@pytest.mark.parametrize("invisible", ["͏", "­"])
def test_n14_a_number_split_by_an_invisible_character_alone_on_its_line_is_a_callout_control(
        invisible):
    quote = ("The inspection was carried out by the independent analysts reviewing each "
             "result in the reference study")
    source = quote.replace("analysts ", f"analysts\n1{invisible}2\n")
    assert classify(quote, source) == "PASS*"


@pytest.mark.parametrize("x", ["(2⁢3)", "(2×3)", "(⁦2⁢3⁩)"])
def test_n15_n18_mixed_bracket_content_leaves_a_barrier(x):
    quote = "The protocol required several steps before the data collection phase could begin"
    assert classify(quote, quote.replace("steps ", f"steps {x} ")) == "FAIL"


def test_n17_an_isolate_does_not_glue_a_count_to_its_word():
    assert classify("The remaining plants were examined in the reference greenhouse",
                    "The ⁦12⁩ remaining plants were examined in the reference "
                    "greenhouse") == "FAIL"


def test_n19_spaced_affiliation_markers_are_barriers():
    quote = "Frank Arute, Kunal Arya, Ryan Babbush, Dave Bacon, Joseph C. Bardin"
    assert classify(quote, example("arute_2019")) == "FAIL"


@pytest.mark.parametrize("heading, series", [
    ("يسجل هذا التقرير الأرقام المرجعية للحسابات الخمسة المستقلة",
     ["١٢٣٤٥", "٢٣٤٥٦", "٣٤٥٦٧", "٤٥٦٧٨", "٥٦٧٨٩"]),
    ("该报告列出五个独立账户各自的参考编号如下",
     ["一二三四五", "二三四五六", "三四五六七", "四五六七八", "五六七八九"]),
])
def test_n21_n22_non_ascii_numerals_across_blank_lines_fail_control(heading, series):
    quote = heading + " " + " ".join(series)
    source = "\n\n".join([heading, *series])
    assert classify(quote, source) == "FAIL"
    assert not found(quote, source)


SERIES = "١٢٣٤٥ ٢٣٤٥٦ ٣٤٥٦٧ ٤٥٦٧٨ ٥٦٧٨٩"
SERIES_SOURCE = "\n\n".join(["The report labels the five independent account records",
                             *SERIES.split()])
SERIES_QUOTE = f"The report labels the five independent account records [...] {SERIES}"


def test_n23_a_letterless_series_across_blank_lines_fails_control(tmp_path):
    assert classify(SERIES, SERIES_SOURCE) == "FAIL"
    assert span_verdicts(tmp_path, SERIES_QUOTE, SERIES_SOURCE) == ["PASS", "FAIL"]
    assert not ledger_passes(tmp_path, SERIES_QUOTE, SERIES_SOURCE)
    assert not found(SERIES, SERIES_SOURCE)


def test_n23_a_claim_quoting_the_letterless_series_alone_is_not_assertable_control():
    assert not assertable(SERIES)


def test_the_citation_predicate_counts_the_projected_length():
    assert vq.span_assertion_length("abcdefghijklmnopqrstuvwß") == 25
    assert assertable("abcdefghijklmnopqrstuvwß")


def test_the_citation_predicate_does_not_count_currency_signs_control():
    quote = "Prices rose €€€€€€€€€€€€€€€€€€€€€"
    assert vq.span_assertion_length(quote) == 10
    assert not assertable(quote)


def test_n24_a_letterless_series_ending_in_ascii_stays_skip_control():
    series = SERIES.rsplit(" ", 1)[0] + " 56789"
    source = SERIES_SOURCE.rsplit("\n\n", 1)[0] + "\n\n56789"
    assert classify(series, source) == "SKIP"


MATHS_QUOTE = "the cost grows as O(√N) and dominates every other term"


def test_n26_a_glued_number_after_a_lost_formula_leaves_no_barrier_control():
    assert classify(MATHS_QUOTE, "the cost grows as O()12 and dominates every other term in "
                    "the bound here") == "PASS~"


def test_a_spaced_number_after_a_lost_formula_is_a_barrier():
    assert classify(MATHS_QUOTE, "the cost grows as O() 12 and dominates every other term in "
                    "the bound here") == "FAIL"


# --- 13.4 maths fallback and its residue --------------------------------------------------

def test_m3_a_lost_formula_in_a_long_enough_sentence_is_pass_tilde_control(tmp_path):
    quote, source = "The runtime is O(n log n) for this task", "The runtime is  for this task"
    assert classify(quote, source) == "PASS~"
    assert ledger_passes(tmp_path, quote, source)


M4_QUOTE = "The runtime is O(α + β) for this task"
M4_SOURCE = "The runtime is O(γ) for this task"


def test_m4_a_changed_greek_formula_below_the_maths_gate_fails():
    assert classify(M4_QUOTE, M4_SOURCE) == "FAIL"


def test_m4_a_ledger_quoting_a_changed_greek_formula_fails_control(tmp_path):
    assert not ledger_passes(tmp_path, M4_QUOTE, M4_SOURCE)


def test_the_maths_gate_counts_letters_not_marks_control():
    text = "ά" + "β" * 23
    assert classify(text + " O(γ)", text) == "FAIL"


M5_QUOTE = ("The benchmark code was published with the full reference implementation [...] "
            "The runtime is O(α + β) for this task")
M5_SOURCE = ("The benchmark code was published with the full reference implementation. "
             "The runtime is {} for this task.")


def test_m5_an_ellipsis_fragment_with_a_changed_formula_fails_the_ledger_control(tmp_path):
    source = M5_SOURCE.format("O(n)")
    assert span_verdicts(tmp_path, M5_QUOTE, source) == ["PASS", "FAIL"]
    assert not ledger_passes(tmp_path, M5_QUOTE, source)


def test_m6_a_greek_term_lost_inside_an_inline_formula_fails_the_fragment(tmp_path):
    source = M5_SOURCE.format("O(α)")
    assert span_verdicts(tmp_path, M5_QUOTE, source) == ["PASS", "FAIL"]


def test_m6_a_greek_term_lost_inside_an_inline_formula_fails_the_ledger(tmp_path):
    assert not ledger_passes(tmp_path, M5_QUOTE, M5_SOURCE.format("O(α)"))


def test_m6_the_second_fragment_alone_fails():
    assert classify("The runtime is O(α + β) for this task", M5_SOURCE.format("O(α)")) == "FAIL"


@pytest.mark.parametrize("joiner", ["", "‍", "‎", "​"])
def test_m7_m8_a_word_ending_in_o_before_a_parenthesis_limit_pin(joiner):
    quote = f"The reviewers d{joiner}o (so) endorse the decision in their final report"
    assert classify(quote, quote.replace("(so)", "(not)")) == "PASS~"


def test_m9_a_chemical_symbol_before_a_parenthesis_limit_pin():
    assert classify("The authors reported their final results and detected C in every sample",
                    "The authors reported their final results and detected Co (cobalt) in "
                    "every sample") == "PASS~"


def test_m10_the_big_o_residue_reaches_every_script():
    assert classify("По итогам анализа в каждом образце обнаружили C на поверхности частиц",
                    "По итогам анализа в каждом образце обнаружили Co (кобальт) на поверхности "
                    "частиц") == "PASS~"


def test_m11_a_removed_negation_does_not_reach_the_maths_fallback_control():
    assert classify("The authors do (not) regard this as conclusive and detected C in every "
                    "sample",
                    "The authors do not regard this as conclusive and detected Co (cobalt) in "
                    "every sample") == "FAIL"


def test_m12_a_parenthesised_count_after_an_o_reaches_the_maths_fallback():
    assert classify("The main analysis included blood group O (n) in the final sample",
                    "The main analysis included blood group O (n = 12) in the final sample"
                    ) == "PASS~"


@pytest.mark.parametrize("quote, source", [
    ("The table lists preprocessing O(n) and lookup for each workload",
     "The table lists preprocessing and lookup O(n) for each workload"),
    ("The bound grows as O(n × m + k) for every input in the reference set",
     "The bound grows as O(n ÷ m) for every input in the reference set"),
    ("The study enrolled blood group O (P) donors in the reference cohort",
     "The study enrolled blood group O (A) donors in the reference cohort"),
])
def test_m13_moved_and_changed_big_o_expressions_limit_pin(quote, source):
    assert classify(quote, source) == "PASS~"


def test_a_zero_width_space_in_an_html_word_reaches_the_big_o_residue_limit_pin():
    source = render("The archive holds the víde&#8203;o (com) recording from the first session")
    assert classify("The archive holds the vídeo (sem) recording from the first session",
                    source, HTML) == "PASS~"


def test_m14_a_big_o_removal_takes_its_repaired_accent_with_it_control():
    assert classify("The procedure ˆO(√N) continues throughout the reference observations",
                    "The procedure ˆO()continues throughout the reference observations"
                    ) == "PASS~"


def test_a_big_o_removal_ends_the_group_even_after_zwj():
    assert classify("The reference lists á among all of the constants",
                    "The reference lists a‍O(α)́ among all of the constants") == "FAIL"


# --- 13.5 split accents (PDF mode unless stated) ------------------------------------------

SHOR = "While the {} algorithm is the best multiplication algorithm"
PERINA = "A. Luis and J. {}. Optimum phase-shift estimation"
TANG = "dimensional subspace spanned by {v}. Though computing {v} directly takes too much time"
CHIA = "Then, if σi and {} are the singular values of A and SAT, respectively"
RUR = "We call R† {} (CC †)R an RUR decomposition"
TANG_GREEK = "constant-sized matrices {} and {}, which implicitly describe"


@pytest.mark.parametrize("key, quote", [
    ("shor_1997", SHOR.format("Schönhage–Strassen")),
    ("harrow_2009", PERINA.format("Peřina")),
    ("tang_2019", TANG.format(v="V̂")),
    ("tang_2019", TANG_GREEK.format("Û", "Σ̂")),
    ("chia_2020", CHIA.format("σ̂i")),
    ("chia_2020", RUR.format("f̄")),
])
def test_a1_a4_a6_a8_a9_an_accent_split_in_a_pdf_extract_matches_the_printed_letter_control(
        key, quote):
    assert classify(quote, example(key)) == "PASS"


def test_a13_a_split_diaeresis_in_a_name_matches_the_printed_letter():
    assert classify("Esma Aïmeur, Gilles Brassard, and Sébastien Gambs",
                    example("babbush_2021")) == "PASS"


@pytest.mark.parametrize("key, quote", [
    ("shor_1997", SHOR.format("Sch¨ onhage–Strassen")),
])
def test_a2_a_quote_copying_the_split_accent_passes_control(key, quote):
    assert classify(quote, example(key)) == "PASS"


@pytest.mark.parametrize("key, quote", [
    ("shor_1997", SHOR.format("Schonhage–Strassen")),
    ("harrow_2009", PERINA.format("Perina")),
    ("tang_2019", TANG.format(v="V")),
    ("chia_2020", RUR.format("f")),
])
def test_a3_a5_a7_a10_a_quote_dropping_a_split_accent_fails(key, quote):
    assert classify(quote, example(key)) == "FAIL"


OBSERVED = "The observed value of {} remains stable throughout the reference observations"


def test_a11_a_stacked_split_accent_is_repaired_nearest_first_control():
    assert classify(OBSERVED.format("x̂̇"), OBSERVED.format("˙ˆx")) == "PASS"


def test_a12_a_quote_dropping_a_stacked_split_accent_fails():
    assert classify(OBSERVED.format("x"), OBSERVED.format("˙ˆx")) == "FAIL"


DIALECT = "This transcription uses the vowel {} in all of the cited dialectal examples"


def test_a14_an_accented_dotless_i_matches_the_repaired_dotless_vowel_control():
    assert classify(DIALECT.format("ı̂"), DIALECT.format("ˆı")) == "PASS"


def test_a14_an_accented_dotless_i_matches_the_dotted_vowel():
    assert classify(DIALECT.format("î"), DIALECT.format("ˆı")) == "PASS"


SYMBOL = "The reference uses the symbol {} throughout all of the cited examples"


@pytest.mark.parametrize("quote, source", [("ȷ", "ȷ⃗"), ("ı", "ı͏")])
def test_a15_a_dropped_mark_leaves_a_dotless_letter_dotless_control(quote, source):
    assert classify(SYMBOL.format(quote), SYMBOL.format(source)) == "PASS"


@pytest.mark.parametrize("quote, source", [("j", "ȷ⃗"), ("i", "ı͏")])
def test_a15_a_dotted_letter_does_not_match_a_dotless_one(quote, source):
    assert classify(SYMBOL.format(quote), SYMBOL.format(source)) == "FAIL"


def test_a16_a_quote_ending_before_a_repaired_accent_fails_with_positions():
    assert classify("dimensional subspace spanned by V", example("tang_2019")) == "FAIL"


def test_a16_without_positions_the_same_quote_passes_control():
    assert classify4("dimensional subspace spanned by V", example("tang_2019")) == "PASS"


CAFE = "The menu at the station listed {} among the morning items"


@pytest.mark.parametrize("quote, mode, verdict", [
    ("café", PDF, "PASS"),
    ("caf´e", PDF, "PASS"),
    ("cafe", HTML, "PASS"),
    ("caf´e", HTML, "PASS"),
])
def test_a17_split_acute_matrix_passes(quote, mode, verdict):
    assert classify(CAFE.format(quote), CAFE.format("caf´e"), mode) == verdict


@pytest.mark.parametrize("quote, mode", [("cafe", PDF), ("café", HTML)])
def test_a17_split_acute_matrix_fails(quote, mode):
    assert classify(CAFE.format(quote), CAFE.format("caf´e"), mode) == "FAIL"


FACTOR = "The factor {} remains stable throughout the reference observations"
PRINTED = FACTOR.format("x¨")
MOVED = "The factor x r̈emains stable throughout the reference observations"


@pytest.mark.parametrize("quote", ["x¨", "x"])
def test_h2_an_over_accent_without_the_attribute_keeps_its_spacing_accent(quote):
    source = render(FACTOR.format("<math><mover><mi>x</mi><mo>¨</mo></mover></math>"))
    assert "x¨" in source
    assert classify(FACTOR.format(quote), source, HTML) == "PASS"


def test_h2_the_combined_letter_fails_against_an_unconverted_accent():
    source = render(FACTOR.format("<math><mover><mi>x</mi><mo>¨</mo></mover></math>"))
    assert classify(FACTOR.format("ẍ"), source, HTML) == "FAIL"


H3_TILDE = '<mover accent="false"><mi>x</mi><mo>~</mo></mover>'
H4_UNDERBAR = '<munder accentunder="true"><mi>x</mi><mo>¯</mo></munder>'
H5_HAT = '<mover accent="true"><mrow><mi>x</mi><mo>+</mo><mi>y</mi></mrow><mo>^</mo></mover>'


@pytest.mark.parametrize("markup, quote", [
    (H3_TILDE, "x~"), (H4_UNDERBAR, "x¯"), (H4_UNDERBAR, "x"), (H5_HAT, "(x+y)^"),
])
def test_h3_h4_h5_a_quote_following_an_unconverted_mathml_accent_passes_control(markup, quote):
    source = render(FACTOR.format(f"<math>{markup}</math>"))
    assert classify(FACTOR.format(quote), source, HTML) == "PASS"


@pytest.mark.parametrize("markup, quote", [
    (H3_TILDE, "x̃"), (H4_UNDERBAR, "x̄"), (H5_HAT, "x + ŷ"),
])
def test_h3_h4_h5_a_combined_letter_fails_against_an_unconverted_mathml_accent(markup, quote):
    source = render(FACTOR.format(f"<math>{markup}</math>"))
    assert classify(FACTOR.format(quote), source, HTML) == "FAIL"


H6_TEXT = "The factor x¨ remains stable [19] throughout the reference observations"


def test_h6_the_four_argument_call_with_html_haystacks_passes_the_faithful_quote_control():
    hay, hay_letters, hay_mathless = vq.haystacks(H6_TEXT, False)
    assert vq.classify_span(PRINTED, hay, hay_letters, hay_mathless,
                            split_accents=False) == "PASS*"


def test_h6_the_four_argument_call_with_html_haystacks_rejects_a_moved_accent():
    hay, hay_letters, hay_mathless = vq.haystacks(H6_TEXT, False)
    assert vq.classify_span(MOVED, hay, hay_letters, hay_mathless,
                            split_accents=False) == "FAIL"


def test_six_argument_fallbacks_are_computed_from_the_raw_text():
    text = template("[19]")
    hay, positions = vq.norm_with_positions(text)
    assert vq.classify_span(Q, hay, "", "", text, positions) == "PASS*"


def _project(tmp_path: Path, quote: str, with_source: bool = True) -> Path:
    """literature/ with a ledger naming no file:, its extract demo.txt, and either the
    source demo.html or only a sidecar recording that name."""
    lit = tmp_path / "literature"
    (lit / "verified_claims").mkdir(parents=True)
    (lit / "extracted").mkdir()
    extract = lit / "extracted" / "demo.txt"
    if with_source:
        pytest.importorskip("bs4")
        pytest.importorskip("lxml")
        from extract_text import extract_source
        source = lit / "demo.html"
        source.write_text("<p>" + FACTOR.format(
            "<math><mover><mi>x</mi><mo>¨</mo></mover></math>") + "</p>", encoding="utf-8")
        extract.write_text(extract_source(source), encoding="utf-8")
        sidecar = ""
    else:
        extract.write_text(PRINTED, encoding="utf-8")
        sidecar = f"{'a' * 64}  demo.html\n"
    vq.extract_source_sidecar(extract).write_text(
        f"{sidecar}{vq.EXTRACTOR_VERSION_KEY} {vq.EXTRACTOR_VERSION}\n", encoding="utf-8")
    (lit / "verified_claims" / "demo.md").write_text(f'> "{quote}"\n', encoding="utf-8")
    return lit


def _main(tmp_path: Path, lit: Path) -> int:
    return vq.main(ledger_dir=lit / "verified_claims", extracted_dir=lit / "extracted",
                   repo_root=tmp_path, config_path=tmp_path / "absent.config", provenance="off")


@pytest.mark.parametrize("with_source", [True, False])
def test_h7_an_unbound_html_source_sets_html_mode_in_main(tmp_path, with_source):
    assert _main(tmp_path, _project(tmp_path, MOVED, with_source)) == 1


@pytest.mark.parametrize("with_source", [True, False])
def test_h7_an_unbound_html_source_sets_html_mode_in_check_ledger(tmp_path, with_source):
    lit = _project(tmp_path, MOVED, with_source)
    ledger = lit / "verified_claims" / "demo.md"
    tally = vq.check_ledger("demo", ledger, lit / "extracted")
    assert vq.verdict_for(tally) != "pass"


@pytest.mark.parametrize("with_source", [True, False])
def test_h7_the_faithful_quote_of_an_unbound_html_source_passes_control(tmp_path, with_source):
    assert _main(tmp_path, _project(tmp_path, PRINTED, with_source)) == 0


def test_check_ledger_reads_the_sidecar_in_the_extract_folder_it_was_given(tmp_path):
    claims, extracted = tmp_path / "claims", tmp_path / "elsewhere"
    claims.mkdir()
    extracted.mkdir()
    (extracted / "demo.txt").write_text(PRINTED, encoding="utf-8")
    vq.extract_source_sidecar(extracted / "demo.txt").write_text(
        f"{'a' * 64}  demo.html\n", encoding="utf-8")
    (claims / "demo.md").write_text(f'> "{MOVED}"\n', encoding="utf-8")
    tally = vq.check_ledger("demo", claims / "demo.md", extracted)
    assert vq.verdict_for(tally) != "pass"


@pytest.mark.parametrize("suffix, passes", [
    (".html", False), (".HTM", False), (".xml", False), (".pdf", True), (None, True),
])
def test_check_ledger_reads_the_mode_from_the_bound_source(tmp_path, suffix, passes):
    frontmatter = f'---\nfile: "literature/smith_2020{suffix}"\n---\n\n' if suffix else ""
    (tmp_path / "smith_2020.txt").write_text(PRINTED, encoding="utf-8")
    ledger = tmp_path / "smith_2020.md"
    ledger.write_text(f'{frontmatter}> "{MOVED}"\n', encoding="utf-8")
    tally = vq.check_ledger("smith_2020", ledger, tmp_path)
    assert (vq.verdict_for(tally) == "pass") is passes


def test_check_ledger_takes_an_explicit_mode(tmp_path):
    (tmp_path / "smith_2020.txt").write_text(PRINTED, encoding="utf-8")
    ledger = tmp_path / "smith_2020.md"
    ledger.write_text(f'---\nfile: "literature/smith_2020.html"\n---\n\n> "{MOVED}"\n',
                      encoding="utf-8")
    tally = vq.check_ledger("smith_2020", ledger, tmp_path, split_accents=True)
    assert vq.verdict_for(tally) == "pass"


@pytest.mark.parametrize("fm, sidecar, expected", [
    ({"file": "literature/a.pdf"}, None, True),
    ({"file": "literature/a.html"}, f"{'a' * 64}  a.pdf\n", False),
    ({}, f"{'a' * 64}  a.XML\n", False),
    ({}, f"{'a' * 64}  a.pdf\n", True),
    ({}, None, True),
])
def test_source_mode_follows_the_source_then_the_recorded_format(tmp_path, fm, sidecar,
                                                                  expected):
    extract = tmp_path / "x" / "a.txt"
    extract.parent.mkdir()
    extract.write_text("text", encoding="utf-8")
    if sidecar is not None:
        vq.extract_source_sidecar(extract).write_text(sidecar, encoding="utf-8")
    ledger = tmp_path / "claims" / "a.md"
    assert vq.source_mode(ledger, fm, extract_path=extract, repo_root=tmp_path) is expected


# --- 13.6 quote_in_text -------------------------------------------------------------------

def test_q1_a_letterless_quote_with_nothing_to_compare_is_not_found():
    assert not found("$$", "unrelated text")


def test_q2_a_cyrillic_quote_is_not_found_in_an_english_unit():
    assert not found("Производство стали в регионе устойчиво росло",
                     "The production of steel in the region grew steadily")


def test_q5_a_letterless_series_across_blank_lines_is_not_found_control():
    assert not found(SERIES, SERIES_SOURCE)


# --- the keyword's surface ----------------------------------------------------------------

@pytest.mark.parametrize("mode", [True, False])
def test_haystacks_builds_all_three_in_one_mode(mode):
    text = "The factor x¨ remains [19] stable"
    assert vq.haystacks(text, mode) == (vq.norm(text, split_accents=mode),
                                        vq.letters(text, split_accents=mode),
                                        vq.mathless(text, split_accents=mode))


def test_letters_and_mathless_keep_every_script_currency_and_barriers():
    text = "the 12 remaining кошки cost €5 in O(n) time"
    assert vq.letters(text) == "the\x00remainingкошкиcost€inontime"
    assert vq.mathless(text) == "the\x00remainingкошкиcost€intime"


def test_an_amount_glued_to_its_currency_sign_is_a_callout_limit_pin():
    assert classify("The ticket cost € in total at the reference venue for the season",
                    "The ticket cost €5 in total at the reference venue for the season"
                    ) == "PASS*"


def test_the_verifier_version_moves_with_the_matching_rules():
    assert vq.VERIFIER_VERSION == "5"


def test_legacy_norm_is_the_ascii_projection():
    assert vq.legacy_norm("Größe ﬁrst ١٢ €5") == "grossefirst5"


def test_enumerate_units_uses_the_frozen_legacy_projection():
    path = Path(__file__).resolve().parents[1] / "tools" / "enumerate_units.py"
    spec = importlib.util.spec_from_file_location("enumerate_units_probe", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.legacy_norm is vq.legacy_norm
    assert not hasattr(module, "norm")


@pytest.mark.parametrize("needle, length", [
    ("كَتَبَكَتَبَكَتَبَكَتَبَكَتَبَ", 15),
    ("costs€5and##", 11),
    ("á" * 24 + "#", 25),
])
def test_assertion_length_counts_letters_digits_and_numeral_placeholders(needle, length):
    assert vq.assertion_length(needle) == length


# --- a numeral in a span's last or first group ------------------------------------------

@pytest.mark.parametrize("text, mode", [
    ("The reference labels the specimen A‍2", PDF),
    ("The record identifies the reference example number‍2", HTML),
])
def test_an_exact_quote_ending_in_a_joined_numeral_passes_control(text, mode):
    assert classify(text, text, mode) == "PASS"
    assert found(text, text, mode)


REPAIRED_NUMERAL = "The record identifies the reference example ˆ二"


@pytest.mark.parametrize("quote", [REPAIRED_NUMERAL, REPAIRED_NUMERAL.replace("ˆ二", "二̂")])
def test_a_quote_ending_in_a_repaired_numeral_passes(quote):
    assert classify(quote, REPAIRED_NUMERAL) == "PASS"
    assert found(quote, REPAIRED_NUMERAL)


def test_a_quote_opening_with_a_joined_numeral_passes_control():
    text = "2‍A is the label the reference gives the specimen"
    assert classify(text, text) == "PASS"
    assert found(text, text)


# --- the bracket whitelist reads every character of the content --------------------------

@pytest.mark.parametrize("x", ["[1e3]", "[1E−3]", "[Ⅳ.Ⅵ]"])
def test_a_bracket_holding_an_exponent_or_a_point_between_non_digits_is_a_barrier_control(x):
    assert classify(Q, template(x)) == "FAIL"


def test_a_bracket_opening_with_a_point_is_a_barrier():
    assert classify(Q, template("[.5]")) == "FAIL"


@pytest.mark.parametrize("x", ["[19, 54]", "[24–\n26, 29]", "(2.1)"])
def test_a_bracket_of_numerals_and_separators_stays_a_callout_control(x):
    assert classify(Q, template(x)) == "PASS*"


# --- CRLF line breaks --------------------------------------------------------------------

def test_a_bracketed_citation_wrapped_across_a_crlf_line_is_a_callout_control():
    assert classify(Q, template("[24–\r\n26, 29]")) == "PASS*"


def test_a_bracketed_citation_wrapped_across_a_crlf_blank_line_is_a_barrier():
    assert classify(Q, template("[24–\r\n\r\n26, 29]")) == "FAIL"


def test_a_page_number_alone_on_a_crlf_line_may_be_omitted_control():
    assert classify(Q, Q.replace("applied ", "applied\r\n5\r\n")) == "PASS*"


def test_non_ascii_numerals_across_a_crlf_blank_line_fail_control():
    heading = "يسجل هذا التقرير الأرقام المرجعية للحسابات الخمسة المستقلة"
    series = ["١٢٣٤٥", "٢٣٤٥٦"]
    quote = heading + " " + " ".join(series)
    source = "\r\n\r\n".join([heading, *series])
    assert classify(quote, source) == "FAIL"
    assert not found(quote, source)


# --- the letterless path keeps verifier 4's comparison of marks -------------------------

LETTERLESS_AMOUNTS = "1234567890123 $ 1234567890123 $"


def test_a_letterless_quote_does_not_fold_a_fullwidth_currency_sign_control():
    source = LETTERLESS_AMOUNTS.replace("$", "＄")
    assert classify(LETTERLESS_AMOUNTS, source) == "FAIL"
    assert not found(LETTERLESS_AMOUNTS, source)


def test_the_letterless_verdict_reads_the_shared_assertion_length(monkeypatch):
    calls = []
    measure = vq.span_assertion_length
    monkeypatch.setattr(vq, "span_assertion_length",
                        lambda span: calls.append(span) or measure(span))
    text = "1234567890123456789012345"
    assert classify(text, text) == "PASS"
    assert calls


# --- every fallback removal ends its group -----------------------------------------------

@pytest.mark.parametrize("mode", [PDF, HTML])
def test_a_mark_after_a_removed_operator_does_not_attach_across_it(mode):
    assert classify("The recorded reference experimental sample was marked क्́",
                    "The recorded reference experimental sample was marked क्√́",
                    mode) == "FAIL"


# --- source mode with an explicit project root, and a failed source lookup --------------

H_TEXT = PRINTED
R_TEXT = MOVED


def _separate_claims_project(tmp_path: Path) -> tuple[Path, Path]:
    """claims/demo.md (no file:), extracts/demo.txt with a sidecar naming no source, and
    the sole raw source at <root>/literature/demo.html."""
    claims, extracts = tmp_path / "claims", tmp_path / "extracts"
    claims.mkdir()
    extracts.mkdir()
    (tmp_path / "literature").mkdir()
    (tmp_path / "literature" / "demo.html").write_text(f"<p>{H_TEXT}</p>", encoding="utf-8")
    (extracts / "demo.txt").write_text(H_TEXT, encoding="utf-8")
    vq.extract_source_sidecar(extracts / "demo.txt").write_text(
        f"{vq.EXTRACTOR_VERSION_KEY} {vq.EXTRACTOR_VERSION}\n", encoding="utf-8")
    (claims / "demo.md").write_text(f'> "{R_TEXT}"\n', encoding="utf-8")
    return claims, extracts


def test_source_mode_finds_an_unbound_source_under_an_explicit_root(tmp_path):
    claims, extracts = _separate_claims_project(tmp_path)
    assert vq.source_mode(claims / "demo.md", {}, extract_path=extracts / "demo.txt",
                          repo_root=tmp_path) is False


def test_main_reads_html_mode_from_a_source_under_an_explicit_root(tmp_path):
    claims, extracts = _separate_claims_project(tmp_path)
    assert vq.main(ledger_dir=claims, extracted_dir=extracts, repo_root=tmp_path,
                   config_path=tmp_path / "absent.config", provenance="off") == 1


def test_an_unreadable_register_falls_back_to_the_recorded_format(tmp_path):
    lit = tmp_path / "literature"
    (lit / "verified_claims").mkdir(parents=True)
    (lit / "extracted").mkdir()
    (lit / "REGISTER.tsv").write_bytes(b"\xff\n")
    extract = lit / "extracted" / "demo.txt"
    extract.write_text(H_TEXT, encoding="utf-8")
    vq.extract_source_sidecar(extract).write_text(f"{'a' * 64}  demo.html\n", encoding="utf-8")
    ledger = lit / "verified_claims" / "demo.md"
    ledger.write_text(f'> "{H_TEXT}"\n', encoding="utf-8")
    assert vq.source_mode(ledger, {}) is False
    assert vq.verdict_for(vq.check_ledger("demo", ledger, lit / "extracted")) == "pass"


# --- a long run of numeral glyphs --------------------------------------------------------

def test_an_exact_quote_beside_a_long_glyph_run_is_checked_quickly(tmp_path):
    (tmp_path / "smith_2020.txt").write_text(Q + "\n" + "٢" * 480_000 + "\n" * 1999,
                                             encoding="utf-8")
    ledger = tmp_path / "smith_2020.md"
    ledger.write_text(f'> "{Q}"\n', encoding="utf-8")
    start = time.perf_counter()
    tally = vq.check_ledger("smith_2020", ledger, tmp_path)
    assert vq.verdict_for(tally) == "pass"
    assert time.perf_counter() - start < 2.0


def test_adjacent_glyph_numerals_form_one_token_control():
    tokens = vq._numbers("x ٢٣٤ y 5٢")
    assert [(t.start, t.end, t.kind, t.canon) for t in tokens] == [
        (2, 5, "glyph", "٢٣٤"), (8, 10, "ascii", "5٢")]


# --- verifier-only fixtures ---------------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    ("caf´\ne", "cafe"), ("caf´  e", "cafe"), ("x^y `z ~w", "xyzw"),
])
def test_s26_no_repair_gives_the_unrepaired_letters_control(raw, expected):
    assert vq.norm(raw) == expected


@pytest.mark.parametrize("selector", ["͏", "᠋", "᠌", "᠍", "᠏"])
def test_a_never_compared_selector_does_not_end_its_group(selector):
    assert vq.norm_with_positions(f"a{selector}́") == ("á", [0, 0])


@pytest.mark.parametrize("selector", ["͏", "᠋", "᠌", "᠍", "᠏"])
def test_a_selector_between_a_letter_and_its_accent_matches_the_accented_letter_control(
        selector):
    carrier = "The reference uses the letter {} throughout all of the cited examples"
    assert classify(carrier.format("á"), carrier.format(f"a{selector}́")) == "PASS"


H1_EXTRACT = FACTOR.format("ẍ")


def test_h1_a_converted_over_accent_matches_the_combined_letter_control():
    assert classify(FACTOR.format("ẍ"), H1_EXTRACT, HTML) == "PASS"


def test_h1_a_converted_over_accent_rejects_a_moved_accent():
    assert classify(R_TEXT, H1_EXTRACT, HTML) == "FAIL"


# --- a fallback removal inside a group leaves the group whole for boundaries -------------

def _found_in_a_fallback(span: str, source: str, maths: bool) -> bool:
    needle = vq.mathless(span) if maths else vq.letters(span)
    return vq._fallback_found(needle, "", source, True, maths)


@pytest.mark.parametrize("ending", ["क्2‍ष", "क्√‍ष"])
def test_a_quote_cannot_end_inside_a_conjunct_a_fallback_removal_split(ending):
    quote, source = VIRAMA.format("क्"), VIRAMA.format(ending)
    assert classify(quote, source) == "FAIL"
    assert not _found_in_a_fallback(quote, source, maths=False)
    assert not _found_in_a_fallback(quote, source, maths=True)


# --- a decimal point between digits of any form -----------------------------------------

def test_a_point_between_superscript_digits_keeps_the_bracket_a_callout_control():
    assert classify(Q, template("[².³]")) == "PASS*"


# --- a bare carriage return is a line break ---------------------------------------------

def test_a_bracketed_citation_wrapped_across_a_bare_cr_is_a_callout_control():
    assert classify(Q, template("[24–\r26, 29]")) == "PASS*"


def test_a_bracketed_citation_wrapped_across_two_bare_crs_is_a_barrier():
    assert classify(Q, template("[24–\r\r26, 29]")) == "FAIL"


def test_a_page_number_alone_between_bare_crs_may_be_omitted_control():
    assert classify(Q, Q.replace("applied ", "applied\r5\r")) == "PASS*"


def test_non_ascii_numerals_across_a_bare_cr_blank_line_fail_control():
    heading = "يسجل هذا التقرير الأرقام المرجعية للحسابات الخمسة المستقلة"
    series = ["١٢٣٤٥", "٢٣٤٥٦"]
    quote = heading + " " + " ".join(series)
    source = "\r\r".join([heading, *series])
    assert classify(quote, source) == "FAIL"
    assert not found(quote, source)


# --- main resolves and stamps under an explicit root, and survives a bad register --------

def test_main_stamps_a_source_found_under_an_explicit_root(tmp_path):
    pytest.importorskip("bs4")
    pytest.importorskip("lxml")
    from extract_text import extract_source
    claims, extracts, lit = tmp_path / "claims", tmp_path / "extracts", tmp_path / "literature"
    for folder in (claims, extracts, lit):
        folder.mkdir()
    source = lit / "demo.html"
    source.write_text(f"<p>{H_TEXT}</p>", encoding="utf-8")
    text = extract_source(source)
    (extracts / "demo.txt").write_text(text, encoding="utf-8")
    vq.extract_source_sidecar(extracts / "demo.txt").write_text(
        f"{vq.sha256_file(source)}  demo.html\nextract {vq.sha256_text(text)}\n"
        f"{vq.EXTRACTOR_VERSION_KEY} {vq.EXTRACTOR_VERSION}\n", encoding="utf-8")
    ledger = claims / "demo.md"
    ledger.write_text(f'> "{H_TEXT}"\n', encoding="utf-8")
    assert vq.main(ledger_dir=claims, extracted_dir=extracts, repo_root=tmp_path,
                   config_path=tmp_path / "absent.config", stamp=True, provenance="off") == 0
    assert vq.read_frontmatter(ledger)["source_sha256"] == vq.sha256_file(source)


def test_main_without_a_root_reads_the_project_its_ledgers_belong_to(tmp_path):
    pytest.importorskip("bs4")
    pytest.importorskip("lxml")
    from extract_text import extract_source
    lit = tmp_path / "literature"
    claims, extracts = lit / "verified_claims", lit / "extracted"
    for folder in (claims, extracts):
        folder.mkdir(parents=True)
    source = lit / "demo.html"
    source.write_text(f"<p>{H_TEXT}</p>", encoding="utf-8")
    text = extract_source(source)
    (extracts / "demo.txt").write_text(text, encoding="utf-8")
    vq.extract_source_sidecar(extracts / "demo.txt").write_text(
        f"{vq.sha256_file(source)}  demo.html\nextract {vq.sha256_text(text)}\n"
        f"{vq.EXTRACTOR_VERSION_KEY} {vq.EXTRACTOR_VERSION}\n", encoding="utf-8")
    ledger = claims / "demo.md"
    ledger.write_text(f'> "{H_TEXT}"\n', encoding="utf-8")
    assert vq.main(ledger_dir=claims, extracted_dir=extracts,
                   config_path=tmp_path / "absent.config", stamp=True, provenance="off") == 0
    assert vq.read_frontmatter(ledger)["source_sha256"] == vq.sha256_file(source)


def test_main_checks_a_ledger_whose_register_cannot_be_read(tmp_path, capsys):
    lit = tmp_path / "literature"
    (lit / "verified_claims").mkdir(parents=True)
    (lit / "extracted").mkdir()
    (lit / "REGISTER.tsv").write_bytes(b"\xff\n")
    extract = lit / "extracted" / "demo.txt"
    extract.write_text(H_TEXT, encoding="utf-8")
    vq.extract_source_sidecar(extract).write_text(
        f"{'a' * 64}  demo.html\n{vq.EXTRACTOR_VERSION_KEY} {vq.EXTRACTOR_VERSION}\n",
        encoding="utf-8")
    (lit / "verified_claims" / "demo.md").write_text(f'> "{R_TEXT}"\n', encoding="utf-8")
    assert vq.main(ledger_dir=lit / "verified_claims", extracted_dir=lit / "extracted",
                   repo_root=tmp_path, config_path=tmp_path / "absent.config",
                   provenance="off") == 1
    assert "[FAIL]" in capsys.readouterr().out


@pytest.mark.parametrize("stamp", [False, True])
def test_an_unreadable_register_is_named_not_reported_as_a_missing_source(tmp_path, capsys,
                                                                          stamp):
    lit = tmp_path / "literature"
    (lit / "verified_claims").mkdir(parents=True)
    (lit / "extracted").mkdir()
    (lit / "REGISTER.tsv").write_bytes(b"\xff\n")
    (lit / "demo.html").write_text(f"<p>{H_TEXT}</p>", encoding="utf-8")
    extract = lit / "extracted" / "demo.txt"
    extract.write_text(H_TEXT, encoding="utf-8")
    vq.extract_source_sidecar(extract).write_text(
        f"{'a' * 64}  demo.html\n{vq.EXTRACTOR_VERSION_KEY} {vq.EXTRACTOR_VERSION}\n",
        encoding="utf-8")
    (lit / "verified_claims" / "demo.md").write_text(f'> "{H_TEXT}"\n', encoding="utf-8")
    status = vq.main(ledger_dir=lit / "verified_claims", extracted_dir=lit / "extracted",
                     config_path=tmp_path / "absent.config", stamp=stamp, provenance="off")
    out = capsys.readouterr().out
    assert status == (1 if stamp else 0)
    assert "REGISTER.tsv" in out and "cannot be read" in out
    assert "raw source is absent" not in out and "missing source" not in out


CARRIER = "The trial enrolled every eligible patient at each site"


@pytest.mark.parametrize("brk", ["\n", "\r\n", "\r"])
@pytest.mark.parametrize("quote, source", [
    (CARRIER + " 1", CARRIER + " 1 /{}2"),
    (CARRIER + " 70%", CARRIER + " 70%{}± 2%"),
])
def test_a_number_is_not_continued_across_any_line_break(quote, source, brk):
    assert found(quote, source.format(brk))
    assert classify(quote, source.format(brk)) == "PASS"


def test_an_unclosed_big_o_over_a_long_run_of_spaces_is_linear():
    source = CARRIER + "\nO(" + " " * 400_000 + "x"
    start = time.perf_counter()
    assert classify(CARRIER.replace("enrolled", "refused"), source) == "FAIL"
    assert time.perf_counter() - start < 3.0


WEIGHT = "Children were eligible if their weight at entry was {} 12 kg on the clinic scale"
RATE = "The reaction ran at a constant rate of 5 mol s{} throughout the measurement"


@pytest.mark.parametrize("mode", [PDF, HTML])
@pytest.mark.parametrize("printed, quoted", [
    ("⩾", "⩽"), ("⩽", "⩾"), ("≧", "≦"), ("≳", "≲"), ("≫", "≪"), ("≻", "≺"),
    ("⩾", ""), ("⩾", "<"), ("＜", "＞"), ("⩾", "≤")])
def test_a_slanted_or_fullwidth_comparator_cannot_be_reversed_or_dropped(printed, quoted, mode):
    assert classify(WEIGHT.format(quoted), WEIGHT.format(printed), mode) == "FAIL"


@pytest.mark.parametrize("printed, quoted", [
    ("⩾", "⩾"), ("⩾", "≥"), ("≦", "≤"), ("⩽", "<="), ("＜", "<")])
def test_a_comparator_matches_its_own_plain_form(printed, quoted):
    assert classify(WEIGHT.format(quoted), WEIGHT.format(printed)) == "PASS"


@pytest.mark.parametrize("quoted", ["¹", "⁺¹"])
def test_a_superscript_sign_is_compared(quoted):
    assert classify(RATE.format(quoted), RATE.format("⁻¹")) == "FAIL"
    assert classify(RATE.format("⁻¹"), RATE.format("⁻¹")) == "PASS"


def test_a_fullwidth_percent_sign_cannot_be_dropped():
    source = "The five-year survival in the treated group reached 72％ across all centres"
    assert classify(source.replace("％", ""), source) == "FAIL"
    assert classify(source.replace("％", "%"), source) == "PASS"


@pytest.mark.parametrize("accent, mark", [("^", "\u0302"), ("¨", "\u0308")])
def test_a_prefixed_mathml_over_accent_joins_its_base(accent, mark):
    markup = ('<mml:math><mml:mover accent="true"><mml:mi>x</mml:mi>'
              f'<mml:mo>{accent}</mml:mo></mml:mover></mml:math>')
    source = render(FACTOR.format(markup))
    assert "x" + mark in source
    assert classify(FACTOR.format("x" + mark), source, HTML) == "PASS"
    assert classify(FACTOR.format("x"), source, HTML) == "FAIL"


def test_a_prefixed_over_accent_outside_math_keeps_its_spacing_accent():
    markup = '<mml:mover accent="true"><mml:mi>x</mml:mi><mml:mo>¨</mml:mo></mml:mover>'
    assert "x¨" in render(FACTOR.format(markup))
