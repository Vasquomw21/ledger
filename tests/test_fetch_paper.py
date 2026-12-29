# Tests for literature/fetch_paper.sh, the download ladder. Network-free: a fake curl on PATH
# serves fixture bodies by URL substring and records every URL it was asked for.
import json
import os
import stat
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
LADDER = REPO_ROOT / "literature" / "fetch_paper.sh"

FAKE_CURL = r'''#!/usr/bin/env python3
"""Stand-in for curl: serve a fixture whose key is a substring of the URL."""
import json, os, sys
args = sys.argv[1:]
url, out = args[-1], None
for i, a in enumerate(args):
    if a == "-o":
        out = args[i + 1]
with open(os.environ["FAKE_CURL_LOG"], "a") as log:
    log.write(json.dumps({"argv": args, "url": url}) + "\n")
body = b"not found"
for key, path in json.load(open(os.environ["FAKE_CURL_MAP"])).items():
    if key in url:
        body = open(path, "rb").read()
        break
if out:
    open(out, "wb").write(body)
else:
    sys.stdout.buffer.write(body)
'''

PADDING = "word " * 5000
TITLE = "Genomic signatures of chromosomal rearrangement across mosquito lineages"
PAPER_URL = "https://repository.example.org/rearrangement.pdf"
OPENALEX_REPLY = json.dumps({"results": [{"open_access": {"oa_url": PAPER_URL}}]}).encode()


def make_env(tmp_path: Path, fixtures: dict[str, bytes]) -> tuple[dict[str, str], Path]:
    """Build an environment whose PATH starts with the fake curl.

    Args:
        tmp_path: pytest's per-test directory
        fixtures: URL substring -> response body

    Returns:
        The environment and the path of the curl call log
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    curl = bin_dir / "curl"
    curl.write_text(FAKE_CURL)
    curl.chmod(curl.stat().st_mode | stat.S_IEXEC)
    mapping = {}
    for n, (key, body) in enumerate(fixtures.items()):
        f = tmp_path / f"fixture_{n}"
        f.write_bytes(body)
        mapping[key] = str(f)
    (tmp_path / "map.json").write_text(json.dumps(mapping))
    log = tmp_path / "curl_log.jsonl"
    env = {k: v for k, v in os.environ.items() if k != "UNPAYWALL_EMAIL"}
    env.update({"PATH": f"{bin_dir}{os.pathsep}{env['PATH']}",
                "FAKE_CURL_MAP": str(tmp_path / "map.json"),
                "FAKE_CURL_LOG": str(log), "TMPDIR": str(tmp_path)})
    return env, log


def run_ladder(env: dict[str, str], *args: str) -> subprocess.CompletedProcess:
    """Run the ladder with the given arguments, capturing its output."""
    return subprocess.run(["bash", str(LADDER), *args], env=env,
                          capture_output=True, text=True, timeout=120)


def calls(log: Path) -> list[dict]:
    """Every curl call the ladder made, in order."""
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text().splitlines()]


def paper_body(author_lines: int) -> bytes:
    """A paper that passes the size, sentinel and title checks, naming the author on N lines."""
    lines = [TITLE] + ["Okonkwo and colleagues"] * author_lines + [PADDING]
    return "\n".join(lines).encode()


def test_paper_without_the_author_is_rejected(tmp_path):
    env, _ = make_env(tmp_path, {"api.openalex.org": OPENALEX_REPLY,
                                 "repository.example.org": paper_body(0)})
    out = tmp_path / "okonkwo_2024.html"
    result = run_ladder(env, "--out", str(out), "--title", TITLE, "--author", "Okonkwo")
    assert result.returncode == 1, result.stderr
    assert "appears only 0 times" in result.stderr
    assert not out.exists()


def test_paper_naming_the_author_three_times_is_accepted(tmp_path):
    env, _ = make_env(tmp_path, {"api.openalex.org": OPENALEX_REPLY,
                                 "repository.example.org": paper_body(3)})
    out = tmp_path / "okonkwo_2024.html"
    result = run_ladder(env, "--out", str(out), "--title", TITLE, "--author", "Okonkwo")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == str(out)
    assert out.read_bytes() == paper_body(3)


def test_existing_download_is_left_untouched_and_nothing_is_fetched(tmp_path):
    doi = "10.9999/held.copy"
    env, log = make_env(tmp_path, {f"doi.org/{doi}": f"{doi} {PADDING}".encode()})
    out = tmp_path / "held_2024.html"
    out.write_bytes(b"the copy already held")
    result = run_ladder(env, "--out", str(out), "--doi", doi)
    assert result.returncode == 1
    assert "already exists" in result.stderr
    assert out.read_bytes() == b"the copy already held"
    assert calls(log) == []


def fetch(folder: Path, fixtures: dict[str, bytes],
          *args: str) -> tuple[subprocess.CompletedProcess, list[dict], Path]:
    """Run the ladder in its own folder, returning the result, curl calls and --out path."""
    folder.mkdir(exist_ok=True)
    env, log = make_env(folder, fixtures)
    out = folder / "p.html"
    return run_ladder(env, "--out", str(out), *args), calls(log), out


def test_a_copy_the_caller_found_is_tried_first_and_checked_like_any_other(tmp_path):
    doi, found = "10.9999/found", "https://people.example.edu/survey.pdf"
    for name, body, saved in (("right", f"doi:{doi} {PADDING}", True),
                              ("wrong", f"Another paper {PADDING}", False)):
        result, made, out = fetch(tmp_path / name, {"people.example.edu": body.encode()},
                                  "--doi", doi, "--url", found)
        assert made and made[0]["url"] == found, result.stderr
        assert out.exists() is saved, result.stderr
        assert (len(made) == 1) is saved, "a refused copy leaves the other rungs to run"


def test_a_found_copy_needs_a_doi_or_a_title_to_be_checked_against(tmp_path):
    found = "https://people.example.edu/survey.pdf"
    for name, identifier in (("none", []), ("pmcid", ["--pmcid", "PMC1234567"])):
        result, made, out = fetch(tmp_path / name, {"people.example.edu": PADDING.encode()},
                                  *identifier, "--url", found)
        assert result.returncode == 1 and "unknown arg" not in result.stderr, result.stderr
        assert made == [] and not out.exists()


def test_a_paper_that_prints_no_doi_is_accepted_by_title_and_author(tmp_path):
    doi = "10.9999/unprinted"
    result, _, out = fetch(tmp_path / "p", {f"doi.org/{doi}": paper_body(3)},
                           "--doi", doi, "--title", TITLE, "--author", "Okonkwo")
    assert result.returncode == 0, result.stderr
    assert "the title and author decide" in result.stderr
    assert out.read_bytes() == paper_body(3)


def test_a_paper_that_prints_no_doi_is_refused_when_title_and_author_cannot_both_vouch(tmp_path):
    doi = "10.9999/unprinted"
    other = "\n".join(["Okonkwo and colleagues"] * 3 + [PADDING]).encode()
    cases = {"no_author": (paper_body(3), ["--title", TITLE]),
             "no_title": (paper_body(3), ["--author", "Okonkwo"]),
             "citing": (paper_body(1), ["--title", TITLE, "--author", "Okonkwo"]),
             "other_title": (other, ["--title", TITLE, "--author", "Okonkwo"]),
             "wordless_title": (other, ["--title", "On the DNA of an ape",
                                        "--author", "Okonkwo"])}
    for name, (body, named) in cases.items():
        result, _, out = fetch(tmp_path / name, {f"doi.org/{doi}": body}, "--doi", doi, *named)
        assert result.returncode == 1 and not out.exists(), name
        if name in ("no_author", "no_title"):
            assert f"DOI {doi} not found in file (likely wrong paper)" in result.stderr, name


def test_a_missing_output_folder_is_refused_before_anything_is_fetched(tmp_path):
    doi = "10.9999/folder"
    env, log = make_env(tmp_path, {f"doi.org/{doi}": f"{doi} {PADDING}".encode()})
    result = run_ladder(env, "--out", str(tmp_path / "absent" / "p.html"), "--doi", doi)
    assert result.returncode == 1 and "does not exist" in result.stderr, result.stderr
    assert "SUCCESS" not in result.stderr and calls(log) == []


def test_a_paper_that_cannot_be_saved_is_not_reported_as_saved(tmp_path):
    doi = "10.9999/locked"
    env, _ = make_env(tmp_path, {f"doi.org/{doi}": f"{doi} {PADDING}".encode()})
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o555)
    result = run_ladder(env, "--out", str(locked / "p.html"), "--doi", doi)
    locked.chmod(0o755)
    assert result.returncode == 1 and "the paper is at" in result.stderr, result.stderr
    assert "SUCCESS" not in result.stderr and result.stdout.strip() == ""
    kept = Path(result.stderr.split("the paper is at ")[1].split()[0])
    assert kept.read_bytes() == f"{doi} {PADDING}".encode()


def test_a_search_page_without_result_links_is_reported_as_a_check_or_a_new_layout(tmp_path):
    linked = b'<a href="/l/?uddg=https%3A%2F%2Fexample.org%2Fabout">about</a>'
    for name, page, said in (("blocked", b"<html>are you human</html>", "asked for a human check"),
                             ("no_pdf", linked, "results parsed but no open PDF mirror found")):
        result, _, _ = fetch(tmp_path / name, {"duckduckgo.com": page}, "--title", TITLE)
        assert result.returncode == 1 and said in result.stderr, result.stderr
        assert ("human check" in result.stderr) is (name == "blocked")
