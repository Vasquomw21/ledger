# A ledger carries no code fence and no raw HTML other than a top-level comment; a line
# Markdown renders as code or as a comment carries no quotation. The citation gate, the
# quote verifier and the claim graph apply the same rule.
from pathlib import Path

import check_citations as cc
import claim_graph as cg
import verify_quotes as vq

QUOTE = '> "a verbatim quote about this claim here"'
TEMPLATE = Path(__file__).resolve().parents[1] / "literature" / "verified_claims" / "TEMPLATE.md"


def _ledger(tmp_path, body):
    claims = tmp_path / "verified_claims"
    claims.mkdir()
    path = claims / "smith_2020.md"
    path.write_text(body, encoding="utf-8")
    return tmp_path, path


def _cite(lit):
    _, _, cp = cc.check_text("per [@smith_2020:only]", "x.md", lit, check_papers=False)
    return cp


def _assert_rejected_for_markup(tmp_path, body):
    lit, path = _ledger(tmp_path, body)
    assert vq.markup_problems(body.splitlines())
    cp = _cite(lit)
    assert len(cp) == 1 and "no code example or raw HTML" in cp[0]
    assert cg.claim_quote(path, "only") == ""


def test_a_fence_in_the_preamble_rejects_the_ledger(tmp_path):
    _assert_rejected_for_markup(tmp_path, f"Example:\n\n```\n{QUOTE}\n```\n\n## Claim 1: x\n\n"
                                          f"{QUOTE}\n\n**ID:** only\n")


def test_a_fence_inside_a_claim_rejects_the_ledger(tmp_path):
    _assert_rejected_for_markup(tmp_path, f"## Claim 1: x\n\n````\n```\n{QUOTE}\n```\n````\n\n"
                                          "**ID:** only\n")


def test_a_fence_inside_a_blockquote_rejects_the_ledger(tmp_path):
    _assert_rejected_for_markup(tmp_path, f"## Claim 1: x\n\n> ```\n{QUOTE}\n> ```\n\n**ID:** only\n")


def test_a_fence_opened_on_a_list_marker_rejects_the_ledger(tmp_path):
    _assert_rejected_for_markup(tmp_path, f"## Claim 1: x\n\n- ```\n  {QUOTE}\n  ```\n\n**ID:** only\n")


def test_a_container_closer_cannot_expose_a_claim_inside_an_open_fence(tmp_path):
    _assert_rejected_for_markup(tmp_path, f"```\n> ```\n\n## Claim 1: x\n\n{QUOTE}\n\n**ID:** only\n")


def test_a_container_fence_ended_by_its_container_rejects_the_ledger(tmp_path):
    _assert_rejected_for_markup(tmp_path, f"> ```\n> code\n\n## Claim 1: x\n\n{QUOTE}\n\n**ID:** only\n")


def test_raw_html_rejects_the_ledger(tmp_path):
    _assert_rejected_for_markup(tmp_path, f"## Claim 1: x\n\n<div>\n{QUOTE}\n</div>\n\n**ID:** only\n")


def test_a_comment_inside_a_blockquote_rejects_the_ledger(tmp_path):
    _assert_rejected_for_markup(tmp_path, f"## Claim 1: x\n\n> <!--\n{QUOTE}\n> -->\n\n**ID:** only\n")


def test_a_quotation_inside_a_top_level_comment_does_not_count(tmp_path):
    lit, path = _ledger(tmp_path, f"## Claim 1: x\n\n<!--\n{QUOTE}\n-->\n\n**ID:** only\n")
    assert vq.extract_quotes(path)[0] == []
    cp = _cite(lit)
    assert len(cp) == 1 and "carries no quotation" in cp[0]
    assert cg.claim_quote(path, "only") == ""


def test_an_indented_code_line_is_not_a_quotation(tmp_path):
    lit, path = _ledger(tmp_path, f"## Claim 1: x\n\n    {QUOTE}\n\n**ID:** only\n")
    assert vq.extract_quotes(path)[0] == []
    cp = _cite(lit)
    assert len(cp) == 1 and "carries no quotation" in cp[0]


def test_comments_autolinks_and_frontmatter_are_allowed(tmp_path):
    body = (f"---\nurl: x\nlist:\n- <tag>\n---\n<!-- a note\n```\n-->\n\n## Claim 1: x\n\n"
            f"<https://example.org>\n\n{QUOTE}\n\n**ID:** only\n")
    lit, path = _ledger(tmp_path, body)
    assert vq.markup_problems(body.splitlines()) == []
    assert _cite(lit) == []
    assert cg.claim_quote(path, "only") == "a verbatim quote about this claim here"


def test_the_shipped_template_carries_no_forbidden_markup():
    assert vq.markup_problems(TEMPLATE.read_text(encoding="utf-8").splitlines()) == []


def test_the_quote_check_fails_a_ledger_with_a_fence(tmp_path):
    _, path = _ledger(tmp_path, f"## Claim 1: x\n\n{QUOTE}\n\n**ID:** only\n\n```\n```\n")
    extracted = tmp_path / "extracted"
    extracted.mkdir()
    (extracted / "smith_2020.txt").write_text("a verbatim quote about this claim here",
                                              encoding="utf-8")
    tally = vq.check_ledger("smith_2020", path, extracted_dir=extracted)
    assert tally["fail"] == 2 and tally["pass"] == 1


def test_aliases_name_only_the_claim_they_resolve_to(tmp_path):
    _, path = _ledger(tmp_path, f"## Claim 1: a\n\n{QUOTE}\n\n**ID:** one\n\n"
                                f"## Claim 2: b\n\n{QUOTE}\n\n**ID:** c1\n")
    assert cg.claim_aliases(path, "one") == {"one"}
    assert cg.claim_aliases(path, "c1") == {"c1", "c2"}


def test_a_claim_inside_frontmatter_is_not_a_claim(tmp_path):
    lit, path = _ledger(tmp_path, f"---\nnote: |\n  ## Claim 1: x\n  **ID:** only\n  {QUOTE}\n---\n")
    assert vq.extract_quotes(path)[0] == []
    cp = _cite(lit)
    assert len(cp) == 1 and "no claim declares **ID:** only" in cp[0]
    assert cg.claim_quote(path, "only") == ""


def test_frontmatter_cannot_hide_the_body(tmp_path):
    for n, opener in enumerate(("<!--", "```")):
        sub = tmp_path / str(n)
        sub.mkdir(parents=True)
        lit, path = _ledger(sub, f"---\nnote: |\n  {opener}\n---\n\n## Claim 1: x\n\n"
                                 f"{QUOTE}\n\n**ID:** only\n")
        assert vq.markup_problems(path.read_text(encoding="utf-8").splitlines()) == []
        assert len(vq.extract_quotes(path)[0]) == 1
        assert _cite(lit) == []
        assert cg.claim_quote(path, "only") == "a verbatim quote about this claim here"


def test_an_html_entity_in_a_quote_is_checked_as_its_character(tmp_path):
    _, path = _ledger(tmp_path, '## Claim 1: x\n\n> "salt &amp; pepper are on the table here"\n\n'
                                "**ID:** only\n")
    extracted = tmp_path / "extracted"
    extracted.mkdir()
    (extracted / "smith_2020.txt").write_text("salt & pepper are on the table here",
                                              encoding="utf-8")
    assert vq.extract_quotes(path)[0] == ["salt & pepper are on the table here"]
    tally = vq.check_ledger("smith_2020", path, extracted_dir=extracted)
    assert tally["fail"] == 0 and tally["pass"] == 1


def test_two_claims_declaring_one_id_name_no_claim(tmp_path):
    lit, path = _ledger(tmp_path, f"## Claim 1: a\n\n{QUOTE}\n\n**ID:** only\n\n"
                                  f"## Claim 2: b\n\n{QUOTE}\n\n**ID:** only\n")
    cp = _cite(lit)
    assert len(cp) == 1 and "more than one claim" in cp[0]
    assert cg.claim_quote(path, "only") == ""
