# literature/html_render.py lays HTML out as a browser does, for both the extract and
# the unit manifests. The renderer itself must stay importable without a parser.
import ast
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "literature"))
sys.path.insert(0, str(REPO_ROOT / "tools"))

import html_render  # noqa: E402
import verify_quotes as vq  # noqa: E402


def test_the_renderer_imports_no_parser():
    tree = ast.parse((REPO_ROOT / "literature" / "html_render.py").read_text(encoding="utf-8"))
    imported = {alias.name.split(".")[0] for node in ast.walk(tree)
                if isinstance(node, ast.Import) for alias in node.names}
    imported |= {node.module.split(".")[0] for node in ast.walk(tree)
                 if isinstance(node, ast.ImportFrom) and node.module}
    assert imported <= {"__future__", "re", "unicodedata"}, imported


def render(markup: str) -> str:
    """markup as extract_text lays it out; skips without the intake libraries."""
    bs4 = pytest.importorskip("bs4")
    pytest.importorskip("lxml")
    from bs4.element import CData, NavigableString
    return html_render.html_text(bs4.BeautifulSoup(markup, "lxml"),
                                 (NavigableString, CData))


@pytest.mark.parametrize("markup, text", [
    ("<p>The value was 1<b>25</b> overall</p>", "The value was 125 overall"),
    ("<p>It fell by &minus;<i>12</i> points</p>", "It fell by −12 points"),
    ("<p>the <em>quick</em> brown <span>fox</span></p>", "the quick brown fox"),
])
def test_inline_elements_join_with_no_separator(markup, text):
    assert render(markup) == text


@pytest.mark.parametrize("markup", [
    "<div>1</div><div>25</div>",
    "<table><tr><td>1</td><td>25</td></tr></table>",
    "<table><tr><th>1</th></tr><tr><td>25</td></tr></table>",
    "<ul><li>1</li><li>25</li></ul>",
    "<p>1<br>25</p>",
    "<p>1</p><p>25</p>",
    "<h2>1</h2>25",
])
def test_blocks_cells_list_items_and_breaks_start_a_new_line(markup):
    lines = [line for line in render(markup).split("\n") if line]
    assert lines == ["1", "25"]


def test_a_break_starts_one_line_and_blocks_leave_one_blank_line():
    assert render("<p>1<br>25</p>") == "1\n25"
    assert render("<div><p>first</p>\n\n<p>second</p></div>") == "first\n\nsecond"


@pytest.mark.parametrize("markup, text", [
    ("<p>10<sup>3</sup></p>", "10 3"),
    ("<p>10<sub>3</sub></p>", "10 3"),
    ("<p>The 2019<sup>4</sup> study</p>", "The 2019 4 study"),
    ("<p>The measured CO<sub>2</sub> concentration</p>", "The measured CO 2 concentration"),
])
def test_superscripts_and_subscripts_stand_apart(markup, text):
    assert render(markup) == text


def test_comments_and_doctypes_are_not_text():
    markup = ("<!DOCTYPE html><html><body><p>The result was <!-- editor note -->reported "
              "in the final publication</p></body></html>")
    assert render(markup) == "The result was reported in the final publication"


def test_only_ascii_whitespace_collapses():
    assert render("<p>1 \t\n   25</p>") == "1 25"
    assert render("<p>  leading and trailing  </p>") == "leading and trailing"
    assert render("<p>1&#8239;250 and 3&nbsp;000 and 4&#8201;500</p>") == \
        "1 250 and 3 000 and 4 500"


def test_preformatted_text_is_kept_as_written():
    assert render("<pre>a   b\n  c</pre>") == "a   b\n  c"


def test_a_deeply_nested_page_renders():
    depth = 3000
    assert render("<span>" * depth + "deep text" + "</span>" * depth) == "deep text"


def _html_project(tmp_path, markup):
    pytest.importorskip("bs4")
    pytest.importorskip("lxml")
    source = tmp_path / "a.html"
    source.write_text(markup, encoding="utf-8")
    return source


def test_a_digit_free_quote_across_a_comment_passes_in_the_extract_and_the_units(tmp_path):
    markup = ("<html><body><p>The result was <!-- editor note -->reported in the final "
              "publication of the trial</p></body></html>")
    source = _html_project(tmp_path, markup)
    import enumerate_units
    from extract_text import extract_html
    quote = "The result was reported in the final publication"
    extract, _ = extract_html(source)
    hay, positions = vq.norm_with_positions(extract)
    assert vq.classify_span(quote, hay, vq.letters(extract), vq.mathless(extract),
                            extract, positions) == "PASS"
    units = enumerate_units.enumerate_html(markup)
    assert [u["text"] for u in units] == [
        "The result was reported in the final publication of the trial"]


def test_a_unit_and_the_extract_render_alike(tmp_path):
    markup = ("<html><body><p>The sample of 1<b>25</b> patients had a CO<sub>2</sub> "
              "level of 1&#8239;250</p></body></html>")
    source = _html_project(tmp_path, markup)
    import enumerate_units
    from extract_text import extract_html
    extract, _ = extract_html(source)
    (unit,) = enumerate_units.enumerate_html(markup)
    assert unit["text"] == extract == \
        "The sample of 125 patients had a CO 2 level of 1 250"
