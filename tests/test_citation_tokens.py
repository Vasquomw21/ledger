# The citation token grammar and the prose contexts every reader shares: what is a
# token, where tokens are not read, and which openers are malformed.
import pytest

import citation_tokens as ct


def _addresses(text):
    """The prose reading: the tokens a renderer draws as citations."""
    return [t.address for t in ct.prose_tokens(text)]


def test_a_token_is_the_claim_address_in_brackets():
    assert _addresses("as shown [@sandve_2013:prefer-programs].") == ["sandve_2013:prefer-programs"]


def test_tokens_are_matched_case_insensitively():
    assert _addresses("[@Sandve_2013:Prefer-Programs]") == ["sandve_2013:prefer-programs"]


def test_adjacent_tokens_cite_several_claims():
    assert _addresses("[@a_2020:x][@b_2021:y] and [@c_2022:z]") == ["a_2020:x", "b_2021:y",
                                                                     "c_2022:z"]


def test_a_token_reports_its_line():
    assert [t.line for t in ct.find_tokens("one\ntwo [@a_2020:x]\n")] == [2]


@pytest.mark.parametrize("text", [
    "`[@a_2020:x]`",
    "```\n[@a_2020:x]\n```",
    "~~~\n[@a_2020:x]\n~~~",
    "<!-- [@a_2020:x] -->",
    "<!--\n[@a_2020:x]\n-->",
    "---\nnote: \"[@a_2020:x]\"\n---\nbody",
    "[label](https://example.org/[@a_2020:x])",
    "https://example.org/[@a_2020:x]",
])
def test_a_token_outside_prose_is_not_drawn_but_is_checked(text):
    assert ct.prose_tokens(text) == [] and ct.malformed_openers(text) == []
    assert [t.address for t in ct.find_tokens(text)] == ["a_2020:x"]


@pytest.mark.parametrize("text", [
    "literal ]([@a_2020:x])",
    "\\[label]([@a_2020:x])",
    "- first `\n- second [@a_2020:x] `",
    "> first `\n>\n> second [@a_2020:x] `",
    "title `\n=====\n[@a_2020:x] `",
    "<!--\n```\n-->\n[@a_2020:x]\n```\n<!-- end -->",
])
def test_no_misreading_of_markup_keeps_a_token_from_the_gate(text):
    assert [t.address for t in ct.find_tokens(text)] == ["a_2020:x"]


def test_an_escaped_opener_is_never_a_token():
    assert ct.find_tokens("`\\[@a_2020:x]` and \\[@b_2021:y]") == []


def test_reading_prose_is_linear_in_the_number_of_code_spans():
    import time
    text = "x `code`\n" * 4000
    started = time.perf_counter()
    ct.prose_mask(text)
    assert time.perf_counter() - started < 1.0


def test_unmatched_backtick_runs_do_not_rescan_the_paragraph():
    import time
    text = "".join("x " + "`" * n + "\n" for n in range(1, 601))
    started = time.perf_counter()
    ct.prose_mask(text)
    assert time.perf_counter() - started < 1.0


@pytest.mark.parametrize("text", [
    "> quoted note [@a_2020:x]",
    "[^1]: the footnote [@a_2020:x]",
    "- [ ] task [@a_2020:x]",
    "[@a_2020:x](https://example.org)",
])
def test_tokens_are_read_wherever_an_author_writes_them(text):
    assert _addresses(text) == ["a_2020:x"]


@pytest.mark.parametrize("text", [
    "``` inline ``` then [@a_2020:x]",
    "a ` stray\n\n[@a_2020:x]\n\nanother ` stray",
    "[l](https://example.org/<!--) then [@a_2020:x]",
    "\\<!-- literal\n[@a_2020:x]",
    "````\n```\n[@b_2021:y]\n````\nafter [@a_2020:x]",
])
def test_markup_that_opens_nothing_hides_no_token(text):
    assert _addresses(text) == ["a_2020:x"]
    assert ct.malformed_openers(text) == []


@pytest.mark.parametrize("text", [
    "\\` [@a_2020:x] `",
    "---\n---\n\n[@a_2020:x]\n\n---\n",
    "<!-- https://example.org/-->\n[@a_2020:x]\n<!-- end -->",
    "<!-- [label](https://example.org/-->)\n[@a_2020:x]\n<!-- end -->",
    "<!-- ` -->\n[@a_2020:x]\n`\n<!-- end -->",
    "# title `\n[@a_2020:x]\nstray `",
    "para `\n# heading\n[@a_2020:x] `",
])
def test_markup_that_closes_early_hides_no_token(text):
    assert _addresses(text) == ["a_2020:x"]


def test_a_link_destination_with_parentheses_holds_no_token():
    assert ct.prose_tokens("[l](https://example.org/a(b)[@a_2020:x])") == []


def test_a_comment_marker_inside_code_opens_no_comment():
    assert _addresses("`<!--` then [@a_2020:x]") == ["a_2020:x"]


@pytest.mark.parametrize("text", [
    "write to me@example.org", "thanks @alice", "a footnote[^1]", "[[a wiki link]]",
    "- [ ] task", "- [x] done", "the #results section", "C# code",
])
def test_ordinary_markdown_is_untouched(text):
    assert ct.find_tokens(text) == [] and ct.malformed_openers(text) == []


@pytest.mark.parametrize("text", [
    "[@a_2020 x]", "[@a_2020:]", "[@:x]", "[@a_2020:x", "[@a_2020:x y]", "[@a/../b:x]",
    "[@a_2020:x\n]", "[see @a_2020:x]x [@a_2020:x; @b_2021:y]",
])
def test_a_malformed_opener_is_reported(text):
    assert ct.malformed_openers(text), text


def test_an_unclosed_comment_is_reported_and_hides_the_rest():
    text = "before [@a_2020:x]\n<!-- never closed\n[@b_2021:y]"
    assert _addresses(text) == ["a_2020:x"]
    assert [snippet for _line, snippet in ct.malformed_openers(text)] == [
        "<!-- (unclosed HTML comment)"]
