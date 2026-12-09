# Tests for tools/check_units.py — the quote-within-unit gate. Corpus-free: hand-built
# manifest + ledger pairs assert the core unit_problems() logic (hard vs soft buckets).
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))
sys.path.insert(0, str(REPO_ROOT / "literature"))
import check_units as cu
from enumerate_units import manifest_digest
from html_render import RENDER_VERSION
from verify_quotes import norm, sha256_text

CURRENT = object()


def write_manifest(units_dir: Path, key: str, units, fully=True, source_sha="0" * 64,
                   render_version=CURRENT):
    """A sealed manifest: HTML (current renderer) when fully enumerable, else a coarse
    PDF one. render_version=None leaves the field out."""
    units_dir.mkdir(parents=True, exist_ok=True)
    m = {
        "key": key, "source_type": "essay", "source_sha256": source_sha,
        "enumerator_version": "1", "enumerated_date": "x",
        "addressing": "html-block" if fully else "pdf-page-para",
        "fully_enumerable": fully,
        "units": [{"locus": loc, "text": t, "unit_sha256": sha256_text(norm(t))}
                  for loc, t in units],
    }
    if fully and render_version is not None:
        m["render_version"] = RENDER_VERSION if render_version is CURRENT else render_version
    m["manifest_sha256"] = manifest_digest(m)
    (units_dir / f"{key}.units.json").write_text(
        json.dumps(m, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_ledger(claims_dir: Path, key: str, claims, source_sha=None):
    """claims = [(locus, quote_or_None)] -> a ledger with **Locus:** + blockquote."""
    claims_dir.mkdir(parents=True, exist_ok=True)
    fm = f"---\nsource_sha256: {source_sha}\n---\n\n" if source_sha else ""
    blocks = []
    for n, (locus, quote) in enumerate(claims, start=1):
        q = f'> "{quote}"\n\n' if quote is not None else ""
        blocks.append(f"## Claim {n}: c{n}\n\n{q}**ID:** {locus}\n**Locus:** {locus}\n")
    (claims_dir / f"{key}.md").write_text(fm + "\n".join(blocks), encoding="utf-8")


def test_quote_within_unit_passes(tmp_path):
    units, claims = tmp_path / "units", tmp_path / "claims"
    write_manifest(units, "foo", [("p1", "I get 96% recovery after the follow-up survey.")])
    write_ledger(claims, "foo", [("p1", "I get 96% recovery")])
    hard, soft = cu.unit_problems(claims, units)
    assert hard == [] and soft == []


def test_quote_not_in_unit_is_hard(tmp_path):
    units, claims = tmp_path / "units", tmp_path / "claims"
    write_manifest(units, "foo", [("p1", "I get 96% recovery after the follow-up survey.")])
    write_ledger(claims, "foo", [("p1", "the market is the load-bearing update")])
    hard, soft = cu.unit_problems(claims, units)
    assert any("not a span within that unit" in p for p in hard)


def test_unknown_locus_is_hard(tmp_path):
    units, claims = tmp_path / "units", tmp_path / "claims"
    write_manifest(units, "foo", [("p1", "I get 96% recovery after the follow-up survey.")])
    write_ledger(claims, "foo", [("p9", "I get 96% recovery")])
    hard, _ = cu.unit_problems(claims, units)
    assert any("not in manifest" in p for p in hard)


def test_coarse_pdf_degrades_to_soft(tmp_path):
    units, claims = tmp_path / "units", tmp_path / "claims"
    write_manifest(units, "foo", [("page1-p1", "I get 96% recovery after the follow-up.")],
                   fully=False)
    write_ledger(claims, "foo", [("page1-p1", "an entirely different quote here")])
    hard, soft = cu.unit_problems(claims, units)
    assert hard == [] and any("not a span" in p for p in soft)


def test_source_sha_mismatch_is_hard(tmp_path):
    units, claims = tmp_path / "units", tmp_path / "claims"
    write_manifest(units, "foo", [("p1", "I get 96% recovery after the follow-up.")],
                   source_sha="a" * 64)
    write_ledger(claims, "foo", [("p1", "I get 96% recovery")], source_sha="b" * 64)
    hard, _ = cu.unit_problems(claims, units)
    assert any("source_sha256 != ledger stamp" in p for p in hard)


def test_no_locus_no_check(tmp_path):
    """A ledger with no **Locus:** is simply not on the grid — nothing to check."""
    units, claims = tmp_path / "units", tmp_path / "claims"
    claims.mkdir(parents=True)
    (claims / "foo.md").write_text('## Claim 1: c1\n\n> "x"\n\n**ID:** s1\n', encoding="utf-8")
    hard, soft = cu.unit_problems(claims, units)
    assert hard == [] and soft == []


@pytest.mark.parametrize("quote, unit, bound", [
    ("rates fell by 1.25 percent", "Overall rates fell by 125 percent in the arm.", False),
    ("rates fell by 125 percent", "Overall rates fell by 1.25 percent in the arm.", False),
    ("rates fell by 12 points", "Overall rates fell by −12 points in the arm.", False),
    ("rates fell by −12 points", "Overall rates fell by -12 points in the arm.", True),
    ("the ratio was 1", "In this arm the ratio was 1/2 at the end.", False),
    ("the ratio was 1/2", "In this arm the ratio was 1/2 at the end.", True),
    ("rates fell by 70", "Overall rates fell by 70%, 12 patients withdrew.", True),
    ("rates fell by 70", "Overall rates fell by 170% in the arm.", False),
])
def test_a_quote_binds_to_its_unit_only_where_its_numbers_agree(tmp_path, quote, unit, bound):
    units, claims = tmp_path / "units", tmp_path / "claims"
    write_manifest(units, "foo", [("p1", unit)])
    write_ledger(claims, "foo", [("p1", quote)])
    hard, soft = cu.unit_problems(claims, units)
    assert soft == []
    assert hard == ([] if bound else ["foo: quote at p1 is not a span within that unit"])


@pytest.mark.parametrize("version", [None, "1"])
def test_an_html_manifest_from_another_renderer_must_be_re_enumerated(tmp_path, version):
    units, claims = tmp_path / "units", tmp_path / "claims"
    write_manifest(units, "foo", [("p1", "I get 96% recovery after the follow-up survey.")],
                   render_version=version)
    write_ledger(claims, "foo", [("p1", "I get 96% recovery")])
    hard, soft = cu.unit_problems(claims, units)
    assert soft == []
    assert len(hard) == 1 and "re-enumerate with the current kit" in hard[0]


def test_a_pdf_manifest_carries_no_render_version_and_is_not_asked_for_one(tmp_path):
    units, claims = tmp_path / "units", tmp_path / "claims"
    write_manifest(units, "foo", [("page1-p1", "I get 96% recovery after the follow-up.")],
                   fully=False)
    write_ledger(claims, "foo", [("page1-p1", "I get 96% recovery")])
    assert cu.unit_problems(claims, units) == ([], [])


def test_a_quote_hidden_in_a_comment_is_not_bound(tmp_path):
    units, claims = tmp_path / "units", tmp_path / "claims"
    write_manifest(units, "foo", [("p1", "the hidden sentence about recovery rates"),
                                  ("p2", "a visible sentence from elsewhere entirely")])
    claims.mkdir(parents=True)
    (claims / "foo.md").write_text(
        '## Claim 1: c1\n\n<!--\n> "the hidden sentence about recovery rates"\n-->\n\n'
        '> "a visible sentence from elsewhere entirely"\n\n**ID:** p1\n**Locus:** p1\n',
        encoding="utf-8")
    hard, _ = cu.unit_problems(claims, units)
    assert any("not a span within that unit" in p for p in hard)
