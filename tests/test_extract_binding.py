# The extract, not the source, is what the verbatim run greps. These pin the
# field that ties the two together — and the compatibility rules that let it
# ship beside ledgers which can never carry it.
from __future__ import annotations  # PEP 604 `str | None` on the 3.9 intake interpreter

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "literature"))
sys.path.insert(0, str(REPO_ROOT / "tools"))

import check_manifest  # noqa: E402
from verify_quotes import (EXTRACT_SOURCE_KEY, EXTRACT_SOURCE_SUFFIX,  # noqa: E402
                           EXTRACTOR_VERSION, EXTRACTOR_VERSION_KEY, VERIFIER_VERSION,
                           binding_problems, extract_source_sidecar, read_extract_source,
                           stamp_ledger, unbound_keys)

HASH_A = "a" * 64
HASH_B = "b" * 64

LEDGER = """---
file: "literature/x_2020.pdf"
---

## Claim — a
> "quoted words"
"""


def _extract(tmp_path: Path, source_hash: str | None) -> Path:
    extract = tmp_path / "x_2020.txt"
    extract.write_text("quoted words", encoding="utf-8")
    if source_hash is not None:
        (tmp_path / f"x_2020{EXTRACT_SOURCE_SUFFIX}").write_text(
            f"{source_hash}  x_2020.pdf\n", encoding="utf-8")
    return extract


def test_sidecar_sits_beside_the_extract(tmp_path):
    assert extract_source_sidecar(tmp_path / "x_2020.txt").name == \
        f"x_2020{EXTRACT_SOURCE_SUFFIX}"


def test_reads_the_hash_and_ignores_the_diagnostic_name(tmp_path):
    assert read_extract_source(_extract(tmp_path, HASH_A)) == HASH_A


def test_absent_sidecar_reads_as_none(tmp_path):
    assert read_extract_source(_extract(tmp_path, None)) is None


def test_malformed_sidecar_reads_as_none(tmp_path):
    _extract(tmp_path, None)
    (tmp_path / f"x_2020{EXTRACT_SOURCE_SUFFIX}").write_text("nonsense\n",
                                                             encoding="utf-8")
    assert read_extract_source(tmp_path / "x_2020.txt") is None


# The defect this exists for: an extract built from bytes the ledger does not name.
def test_extract_built_from_another_source_is_caught():
    fm = {"source_sha256": HASH_A, EXTRACT_SOURCE_KEY: HASH_B}
    assert binding_problems(fm, "x_2020"), "a mis-bound extract must not pass"


def test_matching_binding_passes():
    fm = {"source_sha256": HASH_A, EXTRACT_SOURCE_KEY: HASH_A}
    assert binding_problems(fm, "x_2020") == []


def test_absent_binding_is_not_a_failure():
    assert binding_problems({"source_sha256": HASH_A}, "x_2020") == []


def test_non_hex_binding_is_rejected():
    fm = {"source_sha256": HASH_A, EXTRACT_SOURCE_KEY: "not-a-hash"}
    assert binding_problems(fm, "x_2020")


def test_stamp_records_the_binding(tmp_path):
    ledger = tmp_path / "x_2020.md"
    ledger.write_text(LEDGER, encoding="utf-8")
    source = tmp_path / "x_2020.pdf"
    source.write_text("quoted words", encoding="utf-8")
    extract = _extract(tmp_path, None)
    (tmp_path / f"x_2020{EXTRACT_SOURCE_SUFFIX}").write_text(
        f"{check_manifest.sha256_file(source)}  x_2020.pdf\n", encoding="utf-8")
    kv = stamp_ledger(ledger, extract, source, "pass", today="20260717")
    assert kv[EXTRACT_SOURCE_KEY] == kv["source_sha256"]
    assert binding_problems(kv, "x_2020") == []


# Without the sidecar the binding must be absent, never inferred from the source.
def test_stamp_without_a_sidecar_records_no_binding(tmp_path):
    ledger = tmp_path / "x_2020.md"
    ledger.write_text(LEDGER, encoding="utf-8")
    source = tmp_path / "x_2020.pdf"
    source.write_text("quoted words", encoding="utf-8")
    kv = stamp_ledger(ledger, _extract(tmp_path, None), source, "pass",
                      today="20260717")
    assert EXTRACT_SOURCE_KEY not in kv


def test_stamp_catches_an_extract_from_the_wrong_file(tmp_path):
    ledger = tmp_path / "x_2020.md"
    ledger.write_text(LEDGER, encoding="utf-8")
    source = tmp_path / "x_2020.pdf"
    source.write_text("the real paper", encoding="utf-8")
    kv = stamp_ledger(ledger, _extract(tmp_path, HASH_B), source, "pass",
                      today="20260717")
    assert binding_problems(kv, "x_2020"), "stamping must not launder a bad bind"


def test_unbound_stamped_ledgers_are_reported(tmp_path):
    (tmp_path / "bound.md").write_text(
        f"---\nsource_sha256: {HASH_A}\n{EXTRACT_SOURCE_KEY}: {HASH_A}\n---\n",
        encoding="utf-8")
    (tmp_path / "unbound.md").write_text(f"---\nsource_sha256: {HASH_A}\n---\n",
                                         encoding="utf-8")
    (tmp_path / "unstamped.md").write_text("---\nfile: x\n---\n", encoding="utf-8")
    assert unbound_keys(tmp_path) == ["unbound"]


# Old ledgers cannot acquire a sidecar without a corpus they no longer have, so
# a required field or a version bump would fail every one of them permanently.
def test_binding_is_not_a_required_stamp_field():
    assert EXTRACT_SOURCE_KEY not in check_manifest.STAMP_FIELDS


def test_ci_rejects_a_mis_bound_stamp():
    fm = {"source_sha256": HASH_A, "extract_sha256": HASH_A,
          "body_sha256": HASH_A, "verifier_version": VERIFIER_VERSION,
          "verified_verdict": "pass", "verified_date": "20260717",
          EXTRACT_SOURCE_KEY: HASH_B}
    assert any("not bound" in p for p in check_manifest.stamp_problems(fm, "x_2020"))


def test_ci_accepts_a_stamp_with_no_binding():
    fm = {"source_sha256": HASH_A, "extract_sha256": HASH_A,
          "body_sha256": HASH_A, "verifier_version": VERIFIER_VERSION,
          "verified_verdict": "pass", "verified_date": "20260717"}
    assert check_manifest.stamp_problems(fm, "x_2020") == []


def _extractor(tmp_path: Path, monkeypatch, bound: str | None):
    import extract_text
    lit = tmp_path / "literature"
    (lit / "verified_claims").mkdir(parents=True)
    (lit / "extracted").mkdir()
    front = f'---\nfile: "{bound}"\n---\n' if bound else "---\n---\n"
    (lit / "verified_claims" / "a.md").write_text(front, encoding="utf-8")
    monkeypatch.setattr(extract_text, "LIT", lit)
    monkeypatch.setattr(extract_text, "OUT", lit / "extracted")
    monkeypatch.setattr(extract_text, "LEDGERS", lit / "verified_claims")
    return extract_text, lit


def test_the_extractor_reads_the_file_the_ledger_binds(tmp_path, monkeypatch):
    extract_text, lit = _extractor(tmp_path, monkeypatch, "literature/b.htm")
    (lit / "a.html").write_text("x", encoding="utf-8")
    (lit / "b.htm").write_text("x", encoding="utf-8")
    assert extract_text.choose_source("a") == lit / "b.htm"


def test_the_extractor_refuses_a_binding_the_verifier_refuses(tmp_path, monkeypatch):
    extract_text, lit = _extractor(tmp_path, monkeypatch, "literature/extracted/a.txt")
    (lit / "extracted" / "a.txt").write_text("x", encoding="utf-8")
    assert extract_text.choose_source("a") is None


def test_without_a_binding_the_extractor_refuses_a_linked_source(tmp_path, monkeypatch):
    extract_text, lit = _extractor(tmp_path, monkeypatch, None)
    (tmp_path / "real.html").write_text("x", encoding="utf-8")
    (lit / "a.html").symlink_to(tmp_path / "real.html")
    assert extract_text.choose_source("a") is None


def test_without_a_binding_the_extractor_finds_an_uppercase_suffix(tmp_path, monkeypatch):
    extract_text, lit = _extractor(tmp_path, monkeypatch, None)
    (lit / "a.PDF").write_text("x", encoding="utf-8")
    (lit / "a.pdf.d").mkdir()
    assert extract_text.choose_source("a") == lit / "a.PDF"


def _register(lit: Path, key: str, name: str) -> None:
    (lit / "REGISTER.tsv").write_text(
        "key\tfile\t2\t3\t4\t5\t6\t7\tstatus\n" f"{key}\t{name}\t\t\t\t\t\t\tverified\n",
        encoding="utf-8")


def test_the_extractor_and_the_citation_gate_choose_one_unbound_source(tmp_path, monkeypatch):
    import check_citations
    extract_text, lit = _extractor(tmp_path, monkeypatch, None)
    (lit / "a.pdf").write_text("x", encoding="utf-8")
    (lit / "a.html").write_text("y", encoding="utf-8")
    ledger = lit / "verified_claims" / "a.md"
    assert extract_text.choose_source("a") is None
    assert "name one with file:" in check_citations.token_source_problem(lit, ledger)
    _register(lit, "a", "a.html")
    assert extract_text.choose_source("a") == lit / "a.html"
    assert check_citations.token_source_problem(lit, ledger) is None


def test_a_no_argument_extraction_finds_an_uppercase_source(tmp_path, monkeypatch, capsys):
    extract_text, lit = _extractor(tmp_path, monkeypatch, None)
    (lit / "verified_claims" / "a.md").rename(lit / "verified_claims" / "b.md")
    (lit / "a.PDF").write_text("x", encoding="utf-8")
    monkeypatch.setattr(extract_text, "extract_pdf", lambda path: ("text", "pdf"))
    monkeypatch.setattr(extract_text.sys, "argv", ["extract_text.py"])
    assert extract_text.main() == 1, "ledger b has no source, so the run is incomplete"
    assert (lit / "extracted" / "a.txt").read_text(encoding="utf-8") == "text"


def test_the_extractor_records_what_the_verifier_needs_to_skip_re_extraction(
        tmp_path, monkeypatch):
    import verify_quotes
    extract_text, lit = _extractor(tmp_path, monkeypatch, None)
    (lit / "a.PDF").write_text("x", encoding="utf-8")
    monkeypatch.setattr(extract_text, "extract_pdf", lambda path: ("text", "pdf"))
    monkeypatch.setattr(extract_text.sys, "argv", ["extract_text.py", "a"])
    assert extract_text.main() == 0
    extract = lit / "extracted" / "a.txt"
    assert verify_quotes.read_extract_digest(extract) == verify_quotes.sha256_file(extract)
    monkeypatch.setattr(verify_quotes, "reextract_problem", lambda *_: "re-extracted")
    assert verify_quotes.extract_origin_problem(lit / "a.PDF", extract) is None


def test_the_extractor_records_its_version_so_the_verifier_reads_the_extract(
        tmp_path, monkeypatch):
    import verify_quotes
    extract_text, lit = _extractor(tmp_path, monkeypatch, None)
    (lit / "a.html").write_text("<p>x</p>", encoding="utf-8")
    monkeypatch.setattr(extract_text.sys, "argv", ["extract_text.py", "a"])
    assert extract_text.main() == 0
    extract = lit / "extracted" / "a.txt"
    assert verify_quotes.read_extractor_version(extract) == EXTRACTOR_VERSION
    assert verify_quotes.stale_extract_problem("a", extract) is None


def test_a_source_replaced_during_extraction_writes_no_extract(tmp_path, monkeypatch, capsys):
    extract_text, lit = _extractor(tmp_path, monkeypatch, None)
    source = lit / "a.html"
    source.write_text("<p>the old text</p>", encoding="utf-8")

    def parse_then_replace(path):
        source.write_text("<p>the new text</p>", encoding="utf-8")
        return "the old text", "html"

    monkeypatch.setattr(extract_text, "extract_html", parse_then_replace)
    monkeypatch.setattr(extract_text.sys, "argv", ["extract_text.py", "a"])
    extract_text.main()
    assert "changed while it was being extracted" in capsys.readouterr().out
    assert not (lit / "extracted" / "a.txt").exists()


def test_the_sidecar_names_the_extract_written_not_one_read_back(tmp_path, monkeypatch):
    import verify_quotes
    extract_text, lit = _extractor(tmp_path, monkeypatch, None)
    (lit / "a.html").write_text("x", encoding="utf-8")
    monkeypatch.setattr(extract_text, "extract_html", lambda path: ("written", "html"))
    real_bytes, real_text = Path.write_bytes, Path.write_text

    def replace_after(write):
        def wrapped(self, data, *args, **kwargs):
            written = write(self, data, *args, **kwargs)
            if self.name == "a.txt":
                real_bytes(self, b"replaced by another writer")
            return written
        return wrapped

    monkeypatch.setattr(Path, "write_bytes", replace_after(real_bytes))
    monkeypatch.setattr(Path, "write_text", replace_after(real_text))
    monkeypatch.setattr(extract_text.sys, "argv", ["extract_text.py", "a"])
    assert extract_text.main() == 0
    extract = lit / "extracted" / "a.txt"
    assert verify_quotes.read_extract_digest(extract) == \
        verify_quotes.hashlib.sha256(b"written").hexdigest()


def test_a_stamp_records_the_re_extracted_source_not_an_old_sidecar(tmp_path):
    import verify_quotes
    lit = tmp_path / "literature"
    (lit / "verified_claims").mkdir(parents=True)
    (lit / "extracted").mkdir()
    source = lit / "a.html"
    source.write_text("<p>the algorithm runs in linear time</p>", encoding="utf-8")
    extract = lit / "extracted" / "a.txt"
    extract.write_text(verify_quotes_extract(source), encoding="utf-8")
    extract_source_sidecar(extract).write_text(
        f"{verify_quotes.sha256_file(source)}  a.html\n"
        f"{EXTRACTOR_VERSION_KEY} {EXTRACTOR_VERSION}\n", encoding="utf-8")
    source.write_text("<p>the algorithm runs in linear time</p><!-- c -->", encoding="utf-8")
    ledger = lit / "verified_claims" / "a.md"
    ledger.write_text('---\nfile: "literature/a.html"\n---\n\n'
                      '> "the algorithm runs in linear time"\n', encoding="utf-8")
    assert verify_quotes.main(ledger_dir=lit / "verified_claims",
                              extracted_dir=lit / "extracted", repo_root=tmp_path,
                              config_path=tmp_path / "absent.config",
                              provenance="off", stamp=True) == 0
    fm = verify_quotes.read_frontmatter(ledger)
    assert fm["source_sha256"] == verify_quotes.sha256_file(source)
    assert binding_problems(fm, "a") == []


def test_a_folder_at_the_bound_source_path_is_reported_extract_only(tmp_path):
    import verify_quotes
    lit = tmp_path / "literature"
    (lit / "verified_claims").mkdir(parents=True)
    (lit / "extracted").mkdir()
    (lit / "a.html").mkdir()
    (lit / "extracted" / "a.txt").write_text("x", encoding="utf-8")
    extract_source_sidecar(lit / "extracted" / "a.txt").write_text(
        f"{EXTRACTOR_VERSION_KEY} {EXTRACTOR_VERSION}\n", encoding="utf-8")
    ledger = lit / "verified_claims" / "a.md"
    ledger.write_text('---\nfile: "literature/a.html"\n---\n', encoding="utf-8")
    assert verify_quotes.extract_only_keys([ledger], lit / "extracted", tmp_path) == ["a"]


def verify_quotes_extract(source: Path) -> str:
    from extract_text import extract_source
    return extract_source(source)


def test_an_uppercase_pdf_suffix_goes_to_the_pdf_reader(tmp_path, monkeypatch):
    import extract_text
    monkeypatch.setattr(extract_text, "extract_pdf", lambda path: ("pdf", ""))
    monkeypatch.setattr(extract_text, "extract_html", lambda path: ("html", ""))
    assert extract_text.extract_source(tmp_path / "raw.PDF") == "pdf"
    assert extract_text.extract_source(tmp_path / "raw.htm") == "html"


def test_without_a_binding_the_extractor_finds_an_htm_or_xml_source(tmp_path, monkeypatch):
    extract_text, lit = _extractor(tmp_path, monkeypatch, None)
    (lit / "a.xml").write_text("x", encoding="utf-8")
    assert extract_text.choose_source("a") == lit / "a.xml"
