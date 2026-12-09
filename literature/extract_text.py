# === SCRIPT: Extract greppable text layers from fetched papers ===
# Purpose: build literature/extracted/<key>.txt for each paper so direct quotes
#          can be mechanically grep-verified (literature/verify_quotes.py) against
#          the primary source. Also prints a first-text snippet for an identity
#          check (right paper, not a landing-page wrapper).
#
#          The extract MUST come from the version the ledger actually cites: a
#          paper may have both a published .html (version of record) and a
#          preprint .pdf whose wording differs, so a quote verified against one
#          version would FAIL against the other. So for each key the source is
#          the file the ledger's `file:` binds; absent a binding, .pdf is
#          preferred, then .html, .htm, .xml.
#
#          Each extract carries a sidecar recording the sha256 of the bytes it
#          was built from; verify_quotes.binding_problems compares it to the
#          ledger's source_sha256. Writing the extract without it leaves the
#          quotes tied to no source.
# INPUTS : each ledger's bound source, else literature/<key>.{pdf,html,htm,xml}
#          (keys passed as argv, or every ledger and source on disk)
# OUTPUTS: literature/extracted/<key>.txt + <key>.source.sha256 ; stdout identity report
from __future__ import annotations  # PEP 604 `str | None` on the 3.9 intake interpreter

import hashlib
import sys
from pathlib import Path

from pypdf import PdfReader
from bs4 import BeautifulSoup
from bs4.element import CData, NavigableString

# Share the verifier's hash: two implementations could disagree, and the binding
# is only meaningful if the writer and the checker canonicalise identically.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from html_render import EXTRACTOR_VERSION, html_text  # noqa: E402
from verify_quotes import (EXTRACT_SOURCE_SUFFIX, EXTRACTOR_VERSION_KEY,  # noqa: E402
                           SOURCE_SUFFIXES, ledger_path, ledger_paths, read_frontmatter,
                           sha256_file, source_binding_problem, unbound_source)

# The string classes BeautifulSoup's get_text() reads as text by default.
HTML_TEXT_TYPES = (NavigableString, CData)

LIT = Path(__file__).resolve().parent
OUT = LIT / "extracted"
LEDGERS = LIT / "verified_claims"


def choose_source(key: str) -> Path | None:
    """Pick the source file to extract for <key>: the file its ledger's `file:` binds,
    which must pass the verifier's source-binding rule, so the extract is built from the
    bytes the stamp will hash. With no binding, verify_quotes.unbound_source, the rule
    the citation gate applies to the same ledger."""
    ledger = ledger_path(LEDGERS, key)
    bound = read_frontmatter(ledger).get("file", "") if ledger is not None else ""
    if bound:
        if problem := source_binding_problem(bound, LIT.parent, OUT):
            print(f"[ERROR] {key}: {problem}")
            return None
        cited = LIT.parent / bound
        if cited.is_file():
            return cited
        print(f"[ERROR] {key}: the ledger binds {bound}, which is not on disk")
        return None
    source, problem = unbound_source(LIT, key)
    if problem:
        print(f"[ERROR] {key}: {problem}")
    return source


def extract_pdf(path: Path) -> tuple[str, str]:
    """Return (full_text, identity_snippet) for a PDF."""
    reader = PdfReader(str(path))
    pages = []
    for pg in reader.pages:
        try:
            pages.append(pg.extract_text() or "")
        except Exception:  # noqa: BLE001
            pages.append("")
    full = "\n\n".join(pages)
    snippet = " ".join(pages[0].split())[:1400] if pages else ""
    return full, f"pdf pages={len(reader.pages)} chars={len(full)}"


def extract_html(path: Path) -> tuple[str, str]:
    """Return (full_text, identity_snippet) for an HTML file, laid out by
    html_render.html_text. Drops script/style so only rendered prose enters the
    grep layer."""
    soup = BeautifulSoup(path.read_text(encoding="utf-8", errors="ignore"), "lxml")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    full = html_text(soup, HTML_TEXT_TYPES)
    return full, f"html chars={len(full)}"


def extract_source(path: Path) -> str:
    """The extract text for one source file, exactly as main() writes it.
    verify_quotes re-runs this before stamping, so it must stay deterministic."""
    full, _ = extract_pdf(path) if path.suffix.casefold() == ".pdf" else extract_html(path)
    return full


def main() -> int:
    OUT.mkdir(exist_ok=True)
    keys = sys.argv[1:]
    if not keys:
        keys = sorted({p.stem for p in LIT.iterdir()
                       if p.suffix.casefold() in SOURCE_SUFFIXES
                       and (p.is_file() or p.is_symlink())}
                      | {p.stem for p in ledger_paths(LEDGERS)})

    n_ok = 0
    for key in keys:
        src = choose_source(key)
        if src is None:
            print(f"[ERROR] {key}: no usable source on disk")
            continue
        src_hash = sha256_file(src)
        try:
            full, ident = (extract_pdf(src) if src.suffix.casefold() == ".pdf"
                           else extract_html(src))
        except Exception as e:  # noqa: BLE001
            print(f"[ERROR] {key}: cannot parse {src.name} ({e})")
            continue
        # The sidecar must name the bytes the parser read: verify_quotes trusts it
        # in place of re-extracting, so a source replaced mid-parse writes nothing.
        if sha256_file(src) != src_hash:
            print(f"[ERROR] {key}: {src.name} changed while it was being extracted; "
                  "run again")
            continue
        # The sidecar's extract hash is taken from the bytes written, never by
        # reading the file back, which another writer could have replaced.
        extract_bytes = full.encode("utf-8")
        (OUT / f"{key}.txt").write_bytes(extract_bytes)
        # shasum-style `<hash>  <name>`: the name diagnoses WHICH version was
        # extracted, the hash is what verify_quotes binds the ledger against. The
        # `extract` line lets verify_quotes skip re-extraction while both still hold;
        # the extractor_version line lets it refuse an extract laid out by another
        # version of this script.
        (OUT / f"{key}{EXTRACT_SOURCE_SUFFIX}").write_text(
            f"{src_hash}  {src.name}\nextract {hashlib.sha256(extract_bytes).hexdigest()}\n"
            f"{EXTRACTOR_VERSION_KEY} {EXTRACTOR_VERSION}\n",
            encoding="utf-8")
        snippet = " ".join(full.split())[:600]
        print(f"=== {key} | {src.name} | {ident} | src={src_hash[:12]}… ===")
        print(snippet)
        print()
        n_ok += 1

    print(f"[SUMMARY] extracted {n_ok}/{len(keys)} key(s) -> {OUT}")
    return 0 if n_ok == len(keys) else 1


if __name__ == "__main__":
    sys.exit(main())
