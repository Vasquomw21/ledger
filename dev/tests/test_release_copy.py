# Shipped files speak to a researcher using Ledger, not to the 2026 competition it was
# first built for. A Markdown line that names a v0.2.x tag is a pointer to that archive
# and may name what it holds; nothing else may.
import re
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

RETIRED = [
    (r"\bFLF\b", "the competition's name"),
    (r"\bcompetitions?\b", "the competition"),
    (r"\brootclaim\b", "a retired case"),
    (r"\bcovid\b", "a retired case"),
    (r"\blhc\b", "a retired case"),
    (r"\beggs\b|eggs_cholesterol|dietary cholesterol", "a retired case"),
    (r"\bevaluators?\b|\bexaminers?\b", "the competition's audience"),
    (r"\bjudge[- ](pack|dashboard|bundle|facing|visible)\b", "a retired product name"),
    (r"\b(a|the|for|every) judges?\b|\bjudges?'s?\b", "the competition's audience"),
    (r"\bout-of-domain\b|generalisability demonstration", "the competition's framing"),
    (r"\bprovided (case|topic)s?\b|\bfive[- ]cases?\b", "the competition's framing"),
]
ARCHIVE_POINTER = re.compile(r"\bv0\.2\.[12]\b")

# The files that hold these patterns.
EXEMPT_FILES = {"dev/check_comments.py", "dev/tests/test_release_copy.py"}
# In a ledger, a `>` line is the source's own words, not Ledger's.
LEDGER_PART = "/literature/verified_claims/"
QUOTE_LINE = re.compile(r"^\s*>")
TEXT_SUFFIXES = {".md", ".py", ".sh", ".json", ".jsonl", ".yml", ".yaml", ".toml", ".html",
                 ".txt", ""}


def _tracked() -> list[str]:
    return subprocess.run(["git", "ls-files", "-z"], cwd=REPO_ROOT, capture_output=True,
                          text=True, check=True).stdout.split("\0")[:-1]


def _shipped_text_files() -> list[str]:
    return [rel for rel in _tracked()
            if Path(rel).suffix in TEXT_SUFFIXES and rel not in EXEMPT_FILES]


def _retired_in_path(rel: str) -> list[str]:
    # \b treats an underscore as a word character, so a path is split into its words
    # before matching: eggs_cholesterol_ledger must read as "eggs cholesterol ledger".
    words = re.sub(r"[_/.\-]+", " ", rel)
    return [what for pattern, what in RETIRED if re.search(pattern, words, re.IGNORECASE)]


def test_no_retired_vocabulary_in_shipped_files():
    hits = []
    for rel in _shipped_text_files():
        path = REPO_ROOT / rel
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        in_ledger = LEDGER_PART in f"/{rel}"
        for number, line in enumerate(text.splitlines(), start=1):
            if rel.endswith(".md") and ARCHIVE_POINTER.search(line):
                continue
            if in_ledger and QUOTE_LINE.match(line):
                continue
            for pattern, what in RETIRED:
                if re.search(pattern, line, re.IGNORECASE):
                    hits.append(f"{rel}:{number}: {what}: {line.strip()[:100]}")
    assert hits == [], "\n".join(hits)


def test_no_retired_name_in_a_tracked_path():
    hits = [f"{rel}: {what}" for rel in _tracked() for what in _retired_in_path(rel)]
    assert hits == [], "\n".join(hits)


def test_a_retired_name_between_underscores_is_caught():
    assert _retired_in_path("examples/lhc_safety_ledger/content/finding.md")
    assert _retired_in_path("packs/covid_origins/index.html")
    assert not _retired_in_path("tools/check_citations.py")


def test_the_archive_pointer_is_where_a_reader_looks():
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "v0.2.1" in readme and "v0.2.2" in readme
