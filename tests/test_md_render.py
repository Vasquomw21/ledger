# Tests for the dependency-free markdown renderer used by the audit pack.
import pytest

import md_render as md


def test_headers_and_inline():
    html = md.render_markdown("# Title\n\nSome **bold** and *italic* text.")
    assert "<h1>Title</h1>" in html
    assert "<strong>bold</strong>" in html
    assert "<em>italic</em>" in html


def test_bold_field_line():
    html = md.render_markdown("**ID:** not-from-known-outfall")
    assert "<strong>ID:</strong>" in html
    assert "not-from-known-outfall" in html


def test_underscores_are_not_italics():
    # Claim addresses are full of underscores; they must survive verbatim.
    html = md.render_markdown("See lindqvist_2020:no-runoff-scenario and moreau_2022:multi.")
    assert "lindqvist_2020:no-runoff-scenario" in html
    assert "<em>" not in html


def test_blockquote_quote():
    html = md.render_markdown('> "a verbatim quote"')
    assert "<blockquote>" in html
    assert "a verbatim quote" in html


def test_unordered_and_ordered_lists():
    assert "<ul><li>one</li><li>two</li></ul>" in md.render_markdown("- one\n- two")
    assert "<ol><li>first</li></ol>" in md.render_markdown("1. first")


def test_table():
    html = md.render_markdown("| a | b |\n|---|---|\n| 1 | 2 |")
    assert "<table>" in html and "<th>a</th>" in html and "<td>1</td>" in html


def test_link():
    html = md.render_markdown("see [the paper](https://doi.org/10.1/x)")
    assert '<a href="https://doi.org/10.1/x"' in html and ">the paper</a>" in html


def test_frontmatter_as_table():
    html = md.render_markdown('---\npaper: "A et al."\ndoi: 10.1/x\n---\n\nBody.', frontmatter="table")
    assert 'class="fm"' in html
    assert "<th>paper</th>" in html and "A et al." in html
    assert "<p>Body.</p>" in html


def test_frontmatter_drop():
    html = md.render_markdown("---\nsecret: x\n---\n\nBody.", frontmatter="drop")
    assert "secret" not in html and "<p>Body.</p>" in html


def test_no_script_injection():
    html = md.render_markdown('A <script>alert(1)</script> and `<b>code</b>`.')
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "<code>&lt;b&gt;code&lt;/b&gt;</code>" in html


def test_split_frontmatter():
    fm, body = md.split_frontmatter('---\nkey: value\n---\nrest')
    assert fm == {"key": "value"}
    assert body.strip() == "rest"


def _cite(key, slug):
    if (key, slug) == ("a_2020", "p"):
        return "A & B (2020)", "ledgers/a_2020.html#claim-p"
    if (key, slug) == ("b_2021", "c"):
        return "B (2021)", None
    return None


def test_a_resolving_token_shows_its_label_linked_to_the_claim():
    html = md.render_markdown("As shown [@a_2020:p].", cite=_cite)
    assert ('<a class="cite" href="ledgers/a_2020.html#claim-p" title="a_2020:p">'
            "A &amp; B (2020)</a>") in html
    assert "[@" not in html


def test_a_token_without_an_href_is_cited_unlinked():
    assert '<cite class="cite" title="b_2021:c">B (2021)</cite>' in md.render_markdown(
        "[@B_2021:C]", cite=_cite)


def test_a_token_naming_no_claim_stays_visible_as_broken():
    html = md.render_markdown("per [@a_2020:missing]", cite=_cite)
    assert 'class="cite broken"' in html and "[@a_2020&#58;missing]" in html


def test_a_token_in_code_or_a_link_target_is_left_as_written():
    html = md.render_markdown("`[@a_2020:p]`\n\n```\n[@a_2020:p]\n```\n\n"
                              "[x](https://example.org/[@a_2020:p])", cite=_cite)
    assert 'class="cite"' not in html
    assert html.count("[@a_2020:p]") == 3


@pytest.mark.parametrize("text", [
    "<!-- [@a_2020:p] -->",
    "Visit https://example.org/[@a_2020:p]",
    "---\nremark: [@a_2020:p]\n---\nbody",
    "~~~\n[@a_2020:p]\n~~~",
])
def test_text_the_gate_does_not_read_is_never_a_citation(text):
    assert 'class="cite' not in md.render_markdown(text, cite=_cite)


def test_a_private_use_character_is_kept_and_forges_nothing():
    html = md.render_markdown("[@a_2020:p] and 0", cite=_cite)
    assert 'class="cite' not in html and "" in html and "" in html


def test_an_escaped_backtick_opens_no_code_span():
    html = md.render_markdown("\\` [@a_2020:p] `", cite=_cite)
    assert "<code>" not in html and 'class="cite"' in html


def test_placeholders_are_found_even_when_the_first_range_is_used_up():
    crowded = "".join(map(chr, range(0xE000, 0xF900)))
    assert 'class="cite"' in md.render_markdown(crowded + " [@a_2020:p]", cite=_cite)


def test_a_citation_in_a_link_label_nests_no_anchor():
    html = md.render_markdown("[see [@a_2020:p]](https://example.org)", cite=_cite)
    assert html.count("<a ") == 1 and '<cite class="cite"' in html


@pytest.mark.parametrize("text, cited", [
    ("``` inline code ```\n[@a_2020:p]", True),
    ("````\n```\n[@a_2020:p]\n````", False),
    ("~~~\n[@a_2020:p]\n~~~\nafter", False),
])
def test_code_renders_where_the_gate_reads_code(text, cited):
    html = md.render_markdown(text, cite=_cite)
    assert ('class="cite"' in html) is cited
    assert "<pre><code><a" not in html


def test_a_cut_never_leaves_half_a_placeholder():
    for n in (317, 318, 319, 320):
        marked = md.mark_tokens("x" * n + "[@a_2020:p] tail")
        short = md.cut(marked.text, marked, 320)
        html = md.fill_tokens(short, marked, _cite)
        assert html in ("x" * n, "x" * n + '<a class="cite" href="ledgers/a_2020.html#claim-p"'
                        ' title="a_2020:p">A &amp; B (2020)</a>'), n


def test_an_escaped_opener_is_shown_without_its_backslash():
    html = md.render_markdown(r"write \[@a_2020:p] literally", cite=_cite)
    assert "write [@a_2020:p] literally" in html and 'class="cite"' not in html


def test_without_a_resolver_tokens_are_left_as_written():
    assert "[@a_2020:p]" in md.render_markdown("per [@a_2020:p]")
