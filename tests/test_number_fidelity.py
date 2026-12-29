# Numbers in quotes are checked as whole tokens in the raw extract, with the marks that
# change what they say. Each pair below is a quote (or the end of one) and the extract
# it is checked against, with the verdict the matching rules give it.
import importlib.util
import random
import re
from pathlib import Path

import pytest

import verify_quotes as vq

LEAD = "In the reference sample the measured value was "


def matches(quote: str, source: str) -> bool:
    """The hit verdict: is the quote found under the matching rules?"""
    return vq.quote_in_text(quote, source)


def classify(span: str, source: str) -> str:
    hay, positions = vq.norm_with_positions(source)
    return vq.classify_span(span, hay, vq.letters(source), vq.mathless(source),
                            source, positions)


def html(markup: str) -> str:
    """markup laid out as extract_text lays out an HTML source."""
    bs4 = pytest.importorskip("bs4")
    pytest.importorskip("lxml")
    from bs4.element import CData, NavigableString
    from html_render import html_text
    return html_text(bs4.BeautifulSoup(f"<p>{markup}</p>", "lxml"), (NavigableString, CData))


# --- token bodies ---------------------------------------------------------------

@pytest.mark.parametrize("quote, source, found", [
    ("1.25 percent", "125 percent", False),
    ("125 percent", "1.25 percent", False),
    ("1,250", "1250", False),
    ("1 250", "1250", False),
    ("1,25", "1.25", False),
    ("1.25", "1 . 25", False),
    ("70", "70 . 5", True),
    ("70", "170", False),
    ("70", "70.5", False),
    ("5 overall", ".5 overall", False),
    ("1", "1 250", True),
    ("1", "1 250", False),
    ("1250", "1 250", True),
    ("1250", "1 250", True),
    ("1250", "1 250", True),
    ("1e3 overall", "1e-3 overall", False),
    ("1E-3", "1e-3", True),
    ("1e−3", "1e-3", True),
    ("1e–3", "1e-3", True),
    ("1e-3", "1e—3", False),
    ("n=2, 3", "n=2,3", False),
    ("n=2, 3", "n=2 , 3", True),
    ("2020.", "2020. Later work disagreed.", True),
])
def test_number_bodies(quote, source, found):
    assert matches(quote, source) is found


# --- signs and marks beside a number ----------------------------------------------

@pytest.mark.parametrize("quote, source, found", [
    ("−12", "-12", True),
    ("12", "-12", False),
    ("12", "−  12", False),
    ("9", "±9", False),
    ("12 overall", "−\n12 overall", False),
    ("12 overall across the reference sample",
     "−" + " " * 41 + "12 overall across the reference sample", False),
    ("−12", "—12", False),
    ("pH+7", "pH-7", False),
    ("pH-7", "pH-7", True),
    ("p<0.05", "p>0.05", False),
    ("p<0.05", "p<0.05", True),
    ("1.2%", "1.2‰", False),
    ("The threshold was <=5", "The threshold was ≤5", True),
    ("≥5 in the reference sample", ">=5 in the reference sample", True),
    ("±12 in the reference sample", "± 12 in the reference sample", True),
    ("by −12", "by 12", False),
    ("12 patients returned after treatment",
     "(12 patients returned after treatment)", True),
    ("(12 patients returned after treatment", "(12 patients returned after treatment", True),
    ("12 patients returned after treatment",
     "≥12 patients returned after treatment", False),
    ("12 patients recovered during the follow-up period",
     "The result was: 12 patients recovered during the follow-up period", True),
    ("The value was 12″", 'The value was 12"', True),
    ("The value was 12′", "The value was 12'", True),
    ("10% (95% CI)", "10% (95% CI)", True),
])
def test_marks_beside_a_number(quote, source, found):
    assert matches(quote, source) is found


# --- marks between two numbers --------------------------------------------------

@pytest.mark.parametrize("quote, source, found", [
    ("10-20", "10–20", True),
    ("10 - 20", "10-20", True),
    ("10 - 20", "10 – 20", True),
    ("10—20", "10—20", True),
    ("10–20", "10—20", False),
    ("1/2", "1 2", False),
    ("3 × 10", "3 ÷ 10", False),
    ("The measured ratio was 1:2", "The measured ratio was 1 2", False),
    ("The start time was 10:30", "The start time was 10.30", False),
    ("x⁴ and y4", "x4 and y⁴", False),
])
def test_marks_between_numbers(quote, source, found):
    assert matches(quote, source) is found


# --- the edges of a quote: a number the source carries on ---------------------------

@pytest.mark.parametrize("quote, source, found", [
    ("The measured ratio was 1", "The measured ratio was 1/2", False),
    ("The measured ratio was 1", "The measured ratio was 1:2", True),
    ("The measured ratio was 1", "The measured ratio was 1/(2)", False),
    ("The measured ratio was 1", "The measured ratio was 1 / (2)", False),
    ("The measured ratio was 1", "The measured ratio was 1 / (-2)", False),
    ("The measured ratio was 1", "The measured ratio was 1/(-2)", False),
    ("The measured ratio was 1", "The measured ratio was 1 /\n2", True),
    ("2", "1/2", False),
    ("20", "10–20", False),
    ("10", "10–20", False),
    ("10", "10-20", False),
    ("10", "10 – 20", True),
    ("10", "10 − 20", False),
    ("10", "10 + 20", False),
    ("10", "10 ± 20", False),
    ("10", "10 ± .2", False),
    ("70", "70%", True),
    ("70", "70 %", True),
    ("70", "70%, 12 withdrew", True),
    ("70", "70% ± 2%", False),
    ("70%", "70% ± 2%", False),
    ("70%", "70%\n± 2%", True),
    ("70%", "70\n% ± 2%", False),
    ("70%", "70%, 12 withdrew", True),
    ("70%", "70 %, 12 withdrew", True),
    ("70%", "70 %", True),
    ("70%.", "70%. 12 withdrew", True),
    ("70%.", "The observed response was 70%", True),
    ("70%.", "70%, 12 withdrew", True),
    ("70%.", "70%.\n−20", True),
    ("The trial concluded in 2020", "The trial concluded in 2020. 12 patients returned", True),
    ("The trial concluded in 2020", "The trial concluded in 2020: 12 patients returned", True),
    ("The trial concluded in 2020", "The trial concluded in 2020 . 12 patients returned", True),
    ("The trial concluded in 2020", "The trial concluded in 2020\n. 12 patients returned", True),
    ("The count reached 120", "The count reached 120 — 20 more than expected", True),
    ("The count reached 120", "The count reached 120 – 20 more than expected", True),
    ("The count reached 120", "The count reached 120 ― 20 more than expected", True),
    ("The baseline count was 120", "The baseline count was 120\n−20", True),
    ("20 patients returned during follow-up", "120\n20 patients returned during follow-up",
     True),
])
def test_quote_edges(quote, source, found):
    assert matches(quote, source) is found


def test_trailing_whitespace_before_an_ellipsis_is_trimmed():
    source = LEAD + "70% in the treated arm"
    hay, positions = vq.norm_with_positions(source)
    for span in (LEAD + "70 ", LEAD + "70 "):
        assert vq.classify_span(span, hay, vq.letters(source), vq.mathless(source),
                                source, positions) == "PASS"


# --- glyph numerals -------------------------------------------------------------

@pytest.mark.parametrize("quote, source, found", [
    ("12", "½", False),
    ("3 overall", "3٢ overall", False),
    ("The measured value was 3", "The measured value was 3٢", False),
    ("10 m²", "10 m²", True),
    ("10 m2", "10 m²", False),
])
def test_glyph_numerals_compare_by_identity(quote, source, found):
    assert matches(quote, source) is found


@pytest.mark.parametrize("span, source, verdict", [
    ("٢", "x ٢ y", "SKIP"),
    ("٢", "١٢", "FAIL"),
    ("٢/٣", "٢/٤", "FAIL"),
    ("٢/٣", "ratio ٢/٣ here", "SKIP"),
    ("٢", "−٢", "SKIP"),
    ("٢", "٢/٣", "SKIP"),
    ("٢", "no numerals here", "FAIL"),
])
def test_a_glyph_only_span_is_found_as_written_and_never_verified(span, source, verdict):
    assert classify(span, source) == verdict


def test_a_glyph_only_quote_leaves_the_ledger_unverified(tmp_path):
    (tmp_path / "smith_2020.txt").write_text("the ratio was ٢ here", encoding="utf-8")
    ledger = tmp_path / "smith_2020.md"
    ledger.write_text('> "٢"\n', encoding="utf-8")
    tally = vq.check_ledger("smith_2020", ledger, extracted_dir=tmp_path)
    assert tally["skip"] == 1 and vq.verdict_for(tally) != "pass"


# --- HTML sources, laid out by the renderer -----------------------------------------

@pytest.mark.parametrize("quote, markup, found", [
    ("125", "1<b>25</b>", True),
    ("1 25", "1<b>25</b>", False),
    ("−12", "&minus;<i>12</i>", True),
    ("125", "</p><div>1</div><div>25</div><p>", False),
    ("125", "</p><table><tr><td>1</td><td>25</td></tr></table><p>", False),
    ("125", "</p><ul><li>1</li><li>25</li></ul><p>", False),
    ("125", "1<br>25", False),
    ("1 25", "1\t  \n  25", True),
    ("1250", "1&#8239;250", True),
    ("10 3", "10<sup>3</sup>", True),
    ("10 3", "10<sub>3</sub>", True),
    ("103", "10<sup>3</sup>", False),
    ("10 ^3", "10<sup>3</sup>", False),
    ("2019", "2019<sup>4</sup>", True),
    ("The measured CO2 concentration increased",
     "The measured CO<sub>2</sub> concentration increased", True),
    ("The 2019 study4 reported this result",
     "The 2019 study<sup>4</sup> reported this result", True),
])
def test_html_sources(quote, markup, found):
    assert matches(quote, html(markup)) is found


def test_a_digit_free_quote_reads_through_a_comment():
    source = html("The result was <!-- editor note -->reported in the final publication")
    assert classify("The result was reported in the final publication", source) == "PASS"


# --- identifiers ----------------------------------------------------------------

@pytest.mark.parametrize("quote, source, found", [
    ("infection with SARS-CoV-2 in the cohort", "infection with SARS-CoV-2 in the cohort", True),
    ("infection with SARS-CoV 2 in the cohort", "infection with SARS-CoV-2 in the cohort", False),
    ("2 in the cohort was confirmed", "SARS-CoV-2 in the cohort was confirmed", False),
    ("buffer held at pH-7 throughout the assay", "buffer held at pH-7 throughout the assay", True),
    ("buffer held at pH+7 throughout the assay", "buffer held at pH-7 throughout the assay", False),
    ("buffer held at pH 7 throughout the assay", "buffer held at pH-7 throughout the assay", False),
])
def test_identifiers_keep_their_hyphens(quote, source, found):
    assert matches(quote, source) is found


# --- every hit is tried --------------------------------------------------------------

def test_a_later_faithful_hit_passes_after_a_rejected_one():
    source = ("the rate fell to -12 percent in the first arm; "
              "the rate fell to 12 percent in the second arm")
    assert classify("the rate fell to 12 percent in the", source) == "PASS"
    assert classify("the rate fell to 12 percent in the", source.split(";")[0]) == "FAIL"


# --- verdict tiers for numeric spans ----------------------------------------------

def test_a_short_numeric_span_is_skip_when_found_and_fail_when_not():
    assert classify("−12", "-12") == "SKIP"
    assert classify("12", "-12") == "FAIL"
    assert classify("−.5", "The two changes were 10 −.5") == "SKIP"


def test_a_quote_of_only_short_numeric_spans_is_not_verified(tmp_path):
    (tmp_path / "smith_2020.txt").write_text("rates fell by 70% in the arm", encoding="utf-8")
    ledger = tmp_path / "smith_2020.md"
    ledger.write_text('> "70%"\n', encoding="utf-8")
    tally = vq.check_ledger("smith_2020", ledger, extracted_dir=tmp_path)
    assert tally["skip"] == 1 and vq.verdict_for(tally) != "pass"


def test_a_numeric_span_without_the_raw_extract_fails():
    source = "The measured result was 12 overall"
    hay = vq.norm(source)
    assert vq.classify_span("The measured result was 12 overall", hay, vq.letters(source),
                            vq.mathless(source)) == "FAIL"


def test_a_numeric_span_never_reaches_the_letter_fallbacks():
    source = "the method,54 was applied to the sample in 2 arms under controlled conditions"
    assert classify("the method was applied to the sample in 3 arms", source) == "FAIL"
    assert classify("the method was applied to the sample in Ⅳ arms", source) == "FAIL"


def test_a_digit_free_span_without_the_raw_extract_keeps_its_fallback():
    source = "the method,54 was applied to the sample under controlled conditions"
    assert vq.classify_span("the method was applied to the sample", vq.norm(source),
                            vq.letters(source), vq.mathless(source)) == "PASS*"


def test_an_ellipsis_span_is_checked_on_its_own(tmp_path):
    source = ("In the reference cohort the event rate was 3 percent. "
              "In the comparison cohort it was 1.25 percent overall.")
    (tmp_path / "smith_2020.txt").write_text(source, encoding="utf-8")
    ledger = tmp_path / "smith_2020.md"
    ledger.write_text('> "In the reference cohort the event rate was … 1.25 percent"\n',
                      encoding="utf-8")
    tally = vq.check_ledger("smith_2020", ledger, extracted_dir=tmp_path)
    assert tally["pass"] == 1 and tally["skip"] == 1


# --- the whole run of marks beside a number is compared -------------------------------

THRESHOLD = "The measured threshold was {} units in the cohort"


@pytest.mark.parametrize("quote_marks, source_marks, found", [
    ("> − 12", "< − 12", False),
    ("> (0.05)", "< (0.05)", False),
    ("> − 12", "> − 12", True),
    ("> − 12", ">−12", True),
    ("(− 12)", "(− 12)", True),
    (">= −12", "≥ −12", True),
    ("− 12", "< − 12", False),
    ("12", "(12", True),
    ("12", ": 12", True),
])
def test_a_comparator_behind_a_spaced_sign_or_bracket_is_compared(
        quote_marks, source_marks, found):
    quote, source = THRESHOLD.format(quote_marks), THRESHOLD.format(source_marks)
    assert matches(quote, source) is found


@pytest.mark.parametrize("quote, source, found", [
    ("0.03 in the treated group", "p = 0.03 in the treated group", True),
    ("−12 points", "x = −12 points", True),
    ("− 12 points", "x = − 12 points", True),
    ("12 points", "x = −12 points", False),
    ("0.03", "p < 0.03", False),
    ("0.03", "p ≤ 0.03", False),
    ("0.03", "p ≈ 0.03", False),
    ("0.03 in the treated group", "p ≥0.03 in the treated group", False),
    ("= 0.03 in the treated group", "p = 0.03 in the treated group", True),
    ("= 0.03 in the treated group", "p < 0.03 in the treated group", False),
    ("p = 0.03 in the treated group", "p < 0.03 in the treated group", False),
    ("p < 0.03 in the treated group", "p = 0.03 in the treated group", False),
    ("the values 4 = 0.03 in the group", "the values 4 < 0.03 in the group", False),
    ("the values 4 and 0.03 in the group", "the values 4 and = 0.03 in the group", False),
])
def test_an_assignment_before_a_span_that_starts_at_its_value_is_outside_it(
        quote, source, found):
    assert matches(quote, source) is found


@pytest.mark.parametrize("quote_end, source_end, found", [
    ("70%", "70% – 12 withdrew", True),
    ("70%.", "70% – 12 withdrew", True),
    ("70%.", "70%. – 12 withdrew", True),
    ("70%", "70% - 12 participants withdrew", True),
    ("70%", "70% ‐ 12 participants withdrew", True),
    ("70%", "70% − 12 participants withdrew", False),
    ("70%", "70% –12 participants withdrew", False),
    ("70 ±", "70 ± 2", False),
    ("70%", "70% – +12 percentage points above baseline", True),
    ("70%", "70% – −12 percentage points below baseline", True),
    ("70%", "70% − 12 percentage points", False),
    ("70 –", "70 – 20 more", True),
])
def test_a_spaced_prose_dash_ends_the_marks_after_a_quote_end(quote_end, source_end, found):
    assert matches(RESPONSE.format(quote_end), RESPONSE.format(source_end)) is found


@pytest.mark.parametrize("quote, source, found", [
    ("12 withdrew", "70% – 12 withdrew", False),
    ("– 12 withdrew", "70% – 12 withdrew", False),
    ("– 12 withdrew", "the arm – 12 withdrew", True),
    ("70% – 12 withdrew", "70% – 12 withdrew", True),
    ("12 withdrew", "70% −12 withdrew", False),
    ("12 withdrew", "70% − 12 withdrew", False),
    ("The estimated effect in the cohort was 12 points",
     "The estimated effect in the cohort was - 12 points", False),
    ("The estimated effect in the cohort was −12 points",
     "The estimated effect in the cohort was - 12 points", True),
    ("12 points on the outcome scale at follow-up",
     "Change from baseline\n- 12 points on the outcome scale at follow-up", False),
    ("8 points on the outcome scale at follow-up",
     "Reported changes were −12, - 8 points on the outcome scale at follow-up", False),
])
def test_a_dash_before_a_quote_start_is_always_a_sign(quote, source, found):
    assert matches(quote, source) is found


WITHDREW = "Participants withdrew from the study {}12 patients were lost to follow-up"


@pytest.mark.parametrize("quote, source_dash, found", [
    ("−12 patients were lost to follow-up", "– ", False),
    ("− 12 patients were lost to follow-up", "– ", False),
    ("- 12 patients were lost to follow-up", "– ", False),
    ("– 12 patients were lost to follow-up", "– ", True),
    ("−12 patients were lost to follow-up", "— ", False),
    ("−12 patients were lost to follow-up", "- ", True),
    ("−12 patients were lost to follow-up", "−", True),
])
def test_a_prose_en_dash_before_a_quote_start_must_be_copied(quote, source_dash, found):
    assert matches(quote, WITHDREW.format(source_dash)) is found


@pytest.mark.parametrize("quote, source, found", [
    ("12 points on the outcome scale", "x = - 12 points on the outcome scale", False),
    ("12 points on the outcome scale", "x = – 12 points on the outcome scale", False),
    ("- 12 points on the outcome scale", "12 points on the outcome scale", False),
    ("- 12 points on the outcome scale", "x = - 12 points on the outcome scale", True),
    ("The estimated effect in the cohort was 12 points",
     "The estimated effect in the cohort was < - 12 points", False),
    ("The estimated effect in the cohort was - 12 points",
     "The estimated effect in the cohort was - 12 points", True),
    ("0.03 in the treated group", "p = 0.03 in the treated group", True),
])
def test_a_spaced_dash_not_after_an_operand_is_a_sign(quote, source, found):
    assert matches(quote, source) is found


def test_a_marks_run_beside_a_number_stops_at_a_line_break_only_at_the_quote_end():
    assert matches("the rate was 70%", "the rate was 70%\n< 5 in the arm")
    assert not matches("the rate was 70%", "the rate was 70% < 5 in the arm")
    assert not matches("rose by 5 cases", "rose by <\n5 cases")


# --- a joining mark the quoted suffix consumed still joins -----------------------------

RESPONSE = "The measured response in the reference cohort was {}"


@pytest.mark.parametrize("quote_end, source_end, found", [
    ("70 ±", "70 ± 2", False),
    ("70±", "70±2", False),
    ("1/", "1/2", False),
    ("70 ±", "70 ±", True),
    ("70 ±", "70 ±\n2", True),
    ("70%,", "70%, 12 withdrew", True),
    ("70 –", "70 – 20 more", True),
    ("70 −", "70 − 20 more", False),
])
def test_a_joining_mark_in_the_quoted_suffix_counts(quote_end, source_end, found):
    assert matches(RESPONSE.format(quote_end), RESPONSE.format(source_end)) is found


# --- a numeral glyph that normalisation drops, at a span edge ---------------------------

@pytest.mark.parametrize("quote, source, found", [
    ("The final sample consisted of ٢", "The final sample consisted of ٢", True),
    ("٢ patients recovered during follow-up", "٢ patients recovered during follow-up",
     True),
    ("The final sample consisted of ٢", "The final sample consisted of ٣", False),
    ("The final sample consisted of ٢", "The final sample consisted of ٢٣", False),
    ("The final sample consisted of ٢", "The final sample consisted of ٢/٣", False),
    ("The final sample consisted of ٢", "The final sample consisted of", False),
    ("The final sample consisted of ٢", "The final sample consisted of x ٢", False),
    ("The final sample consisted of ٢", "The final sample consisted of α ٢", False),
    ("The final sample consisted of ٢", "The final sample consisted of, ٢", True),
    ("٢ patients recovered during follow-up",
     "٢ α patients recovered during follow-up", False),
    ("٢ patients recovered during follow-up",
     "−٢ patients recovered during follow-up", False),
    ("٢ patients recovered during follow-up",
     "١٢ patients recovered during follow-up", False),
    ("٢ and ٣ of the patients recovered", "٢ and ٣ of the patients recovered",
     True),
])
def test_a_dropped_glyph_at_a_span_edge_is_aligned_with_the_source(quote, source, found):
    assert matches(quote, source) is found


# --- ledger verdicts for the same three rules -------------------------------------------

@pytest.mark.parametrize("quote, source, passes", [
    ("The measured threshold was > − 12 units", "The measured threshold was < − 12 units",
     False),
    ("The measured threshold was > − 12 units", "The measured threshold was > − 12 units",
     True),
    ("The measured response in the reference cohort was 70 ±",
     "The measured response in the reference cohort was 70 ± 2", False),
    ("The measured response in the reference cohort was 1/",
     "The measured response in the reference cohort was 1/2", False),
    ("The measured response in the reference cohort was 70%,",
     "The measured response in the reference cohort was 70%, 12 withdrew", True),
    ("The final sample consisted of ٢", "The final sample consisted of ٢", True),
    ("The final sample consisted of ٢", "The final sample consisted of ٣", False),
    ("٢ patients recovered during follow-up", "٢ patients recovered during follow-up",
     True),
    ("The final sample consisted of ٢", "The final sample consisted of α ٢", False),
    ("٢ patients recovered during follow-up", "٢ α patients recovered during follow-up",
     False),
    ("0.03 in the treated group after twelve weeks",
     "the effect was p = 0.03 in the treated group after twelve weeks", True),
    ("0.03 in the treated group after twelve weeks",
     "the effect was p < 0.03 in the treated group after twelve weeks", False),
    ("−12 points on the primary outcome scale",
     "the change was x = −12 points on the primary outcome scale", True),
    ("12 points on the primary outcome scale",
     "the change was x = −12 points on the primary outcome scale", False),
    ("The measured response in the reference cohort was 70%",
     "The measured response in the reference cohort was 70% – 12 participants withdrew",
     True),
    ("The measured response in the reference cohort was 70%.",
     "The measured response in the reference cohort was 70% – 12 withdrew", True),
    ("12 points on the outcome scale at follow-up",
     "x = - 12 points on the outcome scale at follow-up", False),
    ("- 12 points on the outcome scale at follow-up",
     "12 points on the outcome scale at follow-up", False),
    ("The estimated effect in the cohort was 12 points",
     "The estimated effect in the cohort was < - 12 points", False),
    ("The measured response in the reference cohort was 70%",
     "The measured response in the reference cohort was 70% – +12 percentage points above "
     "baseline", True),
    ("The estimated effect in the cohort was 12 points",
     "The estimated effect in the cohort was - 12 points", False),
    ("12 points on the outcome scale at follow-up",
     "Change from baseline\n- 12 points on the outcome scale at follow-up", False),
    ("8 points on the outcome scale at follow-up",
     "Reported changes were −12, - 8 points on the outcome scale at follow-up", False),
    ("The estimated effect in the cohort was −12 points",
     "The estimated effect in the cohort was - 12 points", True),
    ("−12 patients were lost to follow-up",
     "Participants withdrew from the study – 12 patients were lost to follow-up", False),
    ("– 12 patients were lost to follow-up",
     "Participants withdrew from the study – 12 patients were lost to follow-up", True),
])
def test_ledger_verdicts_for_marks_suffixes_and_edge_glyphs(tmp_path, quote, source, passes):
    (tmp_path / "smith_2020.txt").write_text(source, encoding="utf-8")
    ledger = tmp_path / "smith_2020.md"
    ledger.write_text(f'> "{quote}"\n', encoding="utf-8")
    tally = vq.check_ledger("smith_2020", ledger, extracted_dir=tmp_path)
    assert (vq.verdict_for(tally) == "pass") is passes
    assert tally["fail"] == (0 if passes else 1)


# --- a hit reads only the source tokens it covers -------------------------------------

class _CountingTokens(tuple):
    """A token tuple that records the length of every slice taken from it."""
    sliced: list[int] = []

    def __getitem__(self, key):
        item = super().__getitem__(key)
        if isinstance(key, slice):
            _CountingTokens.sliced.append(len(item))
        return item


def test_each_rejected_hit_reads_a_bounded_number_of_tokens(monkeypatch):
    source = "−70 " * 64000
    tokens, starts, ends = vq._source_numbers(source)
    counting = _CountingTokens(tokens)
    monkeypatch.setattr(vq, "_source_numbers", lambda raw: (counting, starts, ends))
    _CountingTokens.sliced = []
    assert not vq.quote_in_text("70", source)
    assert len(_CountingTokens.sliced) >= 64000
    assert max(_CountingTokens.sliced) <= 1


def test_each_rejected_hit_reads_only_its_own_extent_of_the_source(monkeypatch):
    source = "word ٢ " * 8000
    extents = []
    hit_ok = vq._hit_ok
    monkeypatch.setattr(vq, "_hit_ok", lambda span, tokens, raw, a, b, *rest:
                        extents.append(b - a) or hit_ok(span, tokens, raw, a, b, *rest))
    assert not vq.quote_in_text("word ٣", source)
    assert len(extents) == 8000
    assert max(extents) < len("word ٢ ")


class _CountingBlankLine:
    """BLANK_LINE_RE, recording the length of every stretch it is asked to search."""

    def __init__(self) -> None:
        self.searched: list[int] = []

    def search(self, text: str, pos: int, endpos: int):
        self.searched.append(endpos - pos)
        return vq.re.compile(r"\n\s*\n").search(text, pos, endpos)


def test_each_hit_rejected_at_a_blank_line_searches_only_its_own_extent(monkeypatch):
    source = "٢\n\nword " * 4000
    counting = _CountingBlankLine()
    monkeypatch.setattr(vq, "BLANK_LINE_RE", counting)
    assert not vq.quote_in_text("٢ word", source)
    assert len(counting.searched) == 4000
    assert max(counting.searched) <= len("٢\n\nword")


def test_a_quote_against_64000_numbers_is_checked():
    assert not vq.quote_in_text("70", "−70 " * 64000)
    assert vq.quote_in_text("70", "−70 " * 63999 + "70")


# --- a position map that does not cover the normalised text fails cleanly ---------------

@pytest.mark.parametrize("positions", [[], [0]])
def test_a_short_position_map_fails_the_span_without_raising(positions):
    assert vq.classify_span("12", "12", "", "", "12", positions) == "FAIL"


# --- a numeral-free quote gets the verdict verifier version 3 gave it -----------------

def _verifier3():
    """The version 3 matcher, frozen under tests/fixtures, loaded as its own module."""
    path = Path(__file__).parent / "fixtures" / "verifier3_matcher.py"
    spec = importlib.util.spec_from_file_location("verifier3_matcher", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _verifier3_verdict(v3, span, source, with_raw):
    hay, positions = v3.norm_with_positions(source)
    if not with_raw:
        return v3.classify_span(span, hay, v3.letters(source), v3.mathless(source))
    return v3.classify_span(span, hay, v3.letters(source), v3.mathless(source),
                            source, positions)


WORDS = ("the method was applied to sample under controlled conditions efficient first "
         "ﬁrst eﬃcient Größe O(√N) ε ǫ λ ≈ ± − – — % / , . ; : ( ) [ ] \" ' “ ” "
         "results cohort rate fell rose by in of and").split()


def _digit_free_pairs(seed: int, count: int):
    rng = random.Random(seed)
    for _ in range(count):
        source_words = [rng.choice(WORDS) for _ in range(rng.randint(8, 24))]
        source = rng.choice(["", "12 ", "−3.5 ", "1,250 "]).join(
            [" ".join(source_words[:6]), " ".join(source_words[6:])])
        start = rng.randint(0, len(source_words) - 1)
        span_words = source_words[start:start + rng.randint(1, 10)]
        if rng.random() < 0.4 and span_words:
            span_words[rng.randrange(len(span_words))] = rng.choice(WORDS)
        span = rng.choice(["", " ", "  "]) + " ".join(span_words) + rng.choice(["", " "])
        yield span, source


# The seeded pairs, by index, whose verdict differs from verifier 3's on both call
# forms, with the verdict they now get. Greek letters are compared and count towards
# the 25-character gate (EMPTY or SKIP becoming SKIP, FAIL or PASS; FAIL becoming
# PASS*; PASS or PASS* becoming FAIL where the span leaves out or reorders an ε or λ),
# and a number spaced off an opening parenthesis is a barrier to the fallbacks (PASS*
# or PASS~ becoming FAIL).
VERIFIER5_CHANGES = {
    28: "SKIP", 34: "SKIP", 54: "FAIL", 56: "PASS*", 62: "FAIL", 69: "SKIP", 76: "FAIL",
    209: "FAIL", 238: "FAIL", 276: "SKIP", 363: "SKIP", 400: "SKIP", 424: "SKIP", 451: "FAIL",
    472: "SKIP", 489: "FAIL", 508: "FAIL", 511: "SKIP", 516: "PASS*", 540: "PASS", 553: "FAIL",
    556: "FAIL", 569: "FAIL", 630: "FAIL", 631: "FAIL", 679: "FAIL", 705: "SKIP", 771: "FAIL",
    773: "SKIP", 786: "SKIP", 822: "SKIP", 844: "FAIL", 845: "FAIL", 849: "FAIL", 877: "FAIL",
    889: "SKIP", 925: "FAIL", 962: "FAIL", 982: "SKIP", 1002: "SKIP", 1007: "FAIL",
    1014: "SKIP", 1030: "FAIL", 1055: "FAIL", 1057: "FAIL", 1071: "SKIP", 1092: "FAIL",
    1105: "FAIL", 1106: "FAIL", 1118: "SKIP", 1189: "PASS*", 1195: "PASS", 1229: "SKIP",
    1260: "FAIL", 1271: "FAIL", 1333: "FAIL", 1337: "FAIL", 1352: "FAIL", 1354: "FAIL",
    1363: "SKIP", 1399: "PASS", 1447: "PASS", 1457: "FAIL", 1480: "FAIL", 1515: "FAIL",
    1519: "FAIL", 1566: "FAIL", 1614: "PASS", 1636: "PASS*", 1669: "SKIP", 1717: "SKIP",
    1730: "SKIP", 1740: "FAIL", 1766: "SKIP", 1831: "FAIL", 1860: "FAIL", 1868: "FAIL",
    1897: "FAIL", 1909: "FAIL", 1910: "SKIP", 1924: "FAIL", 1972: "SKIP", 2002: "FAIL",
    2021: "FAIL", 2042: "FAIL", 2054: "FAIL", 2099: "FAIL", 2110: "SKIP", 2132: "FAIL",
    2143: "FAIL", 2148: "FAIL", 2222: "FAIL", 2223: "FAIL", 2307: "FAIL", 2388: "FAIL",
    2421: "FAIL", 2434: "SKIP", 2496: "SKIP", 2524: "SKIP", 2549: "FAIL", 2561: "SKIP",
    2577: "SKIP", 2593: "SKIP", 2612: "FAIL", 2616: "SKIP", 2671: "FAIL", 2694: "FAIL",
    2749: "FAIL", 2771: "SKIP", 2779: "FAIL", 2804: "FAIL", 2812: "FAIL", 2832: "SKIP",
    2848: "FAIL", 2891: "FAIL", 2967: "FAIL", 2972: "SKIP",
}


def test_numeral_free_quotes_keep_their_verifier3_verdicts():
    v3 = _verifier3()
    verdicts = set()
    for index, (span, source) in enumerate(_digit_free_pairs(seed=20261209, count=3000)):
        assert not re.search(r"\d", span) and not vq.has_numeral(span), span
        hay, positions = vq.norm_with_positions(source)
        args = (span, hay, vq.letters(source), vq.mathless(source))
        old_six = _verifier3_verdict(v3, span, source, with_raw=True)
        old_four = _verifier3_verdict(v3, span, source, with_raw=False)
        if index in VERIFIER5_CHANGES:
            assert old_six != VERIFIER5_CHANGES[index], (index, span, source)
        assert vq.classify_span(*args, source, positions) == \
            VERIFIER5_CHANGES.get(index, old_six), (index, span, source)
        assert vq.classify_span(*args) == \
            VERIFIER5_CHANGES.get(index, old_four), (index, span, source)
        verdicts.add(vq.classify_span(*args, source, positions))
    assert {"PASS", "PASS*", "SKIP", "FAIL"} <= verdicts


@pytest.mark.parametrize("span, markup", [
    ("The result was reported in the final publication",
     "The result was <!-- editor note -->reported in the final publication"),
    ("the cost grows as and dominates every other term",
     "the cost grows as <i>O(√N)</i> and dominates every other term"),
])
def test_numeral_free_html_quotes_keep_their_verifier3_verdicts(span, markup):
    source = html(markup)
    assert classify(span, source) == _verifier3_verdict(_verifier3(), span, source, True)


@pytest.mark.parametrize("quote, text", [
    ("the method was applied to the sample", "the method,54 was applied to the sample"),
    ("The result was reported", "The result was 12 reported"),
    ("efficient first", "eﬃcient ﬁrst"),
])
def test_quote_in_text_is_normalised_containment_for_a_digit_free_quote(quote, text):
    assert vq.quote_in_text(quote, text) is (vq.norm(quote) in vq.norm(text))
