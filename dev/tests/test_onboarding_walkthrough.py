# docs/getting-started.md is executable: its marked command block is run verbatim in a
# clean copy of the kit, and every outcome the page promises is asserted on the result.
# A page that says "this works" without being run drifts the first time a flag changes.
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
GUIDE = REPO_ROOT / "docs" / "getting-started.md"
KEY = "sandve_2013"
QUOTE = "rely on the execution of programs"

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


def _walkthrough_block() -> str:
    text = GUIDE.read_text(encoding="utf-8")
    marked = re.search(r"<!-- walkthrough:begin -->\s*```bash\n(.*?)```\s*"
                       r"<!-- walkthrough:end -->", text, re.DOTALL)
    assert marked, "docs/getting-started.md has no marked walkthrough block"
    return marked.group(1)


IDENTITY = {
    "GIT_AUTHOR_NAME": "Walkthrough", "GIT_AUTHOR_EMAIL": "walkthrough@example.org",
    "GIT_COMMITTER_NAME": "Walkthrough", "GIT_COMMITTER_EMAIL": "walkthrough@example.org",
}


def _env(identity: bool = True) -> dict[str, str]:
    """`python3` is this interpreter (the kit needs >=3.10; the system one may be older),
    and git ignores the user's own config, so a signing or hooks setting cannot leak in.
    Without `identity`, git is told to use only configured identities, as on a machine
    that refuses to guess one."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("GIT_") and k != "EMAIL"}
    env["PATH"] = f"{Path(sys.executable).parent}{os.pathsep}{env.get('PATH', '')}"
    env.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})
    if identity:
        env.update(IDENTITY)
    else:
        env.update({"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "user.useConfigOnly",
                    "GIT_CONFIG_VALUE_0": "true"})
    return env


def _run(cmd: list[str], cwd: Path, identity: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, env=_env(identity), capture_output=True, text=True,
                          timeout=600)


def _walk(project: Path, identity: bool = True) -> subprocess.CompletedProcess:
    return _run(["bash", "-c", _walkthrough_block()], project, identity)


def _snapshot(project: Path) -> tuple:
    """Every file's bytes outside .git, plus the index and HEAD: what a refused run must
    leave exactly as it found it."""
    files = {str(path.relative_to(project)): path.read_bytes()
             for path in sorted(project.rglob("*"))
             if path.is_file() and ".git" not in path.relative_to(project).parts}
    index = _run(["git", "ls-files", "-s"], project).stdout
    head = _run(["git", "rev-parse", "HEAD"], project).stdout
    return files, index, head


def _fresh_clone(dest: Path) -> Path:
    """The kit's tracked files as they stand in the working tree, committed to a new
    repository: what a clone holds, without needing the commit to exist yet."""
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=REPO_ROOT, capture_output=True,
                            check=True).stdout.decode("utf-8").split("\0")
    for rel in filter(None, listed):
        src = REPO_ROOT / rel
        if not src.is_file():
            continue
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)
    for step in (["git", "init", "-q", "."], ["git", "add", "-A"],
                 ["git", "commit", "-q", "-m", "clone"]):
        assert _run(step, dest).returncode == 0, step
    return dest


def _check(project: Path, *args: str) -> subprocess.CompletedProcess:
    return _run([sys.executable, "ledger_cli.py", "check", *args], project)


@pytest.fixture(scope="module")
def walked(tmp_path_factory) -> Path:
    assert importlib.util.find_spec("bs4"), "the walkthrough extracts HTML: install bs4"
    project = _fresh_clone(tmp_path_factory.mktemp("walkthrough") / "my_project")
    done = _walk(project)
    assert done.returncode == 0, f"walkthrough failed:\n{done.stdout}\n{done.stderr}"
    return project


@pytest.fixture
def copy_of(walked, tmp_path) -> Path:
    return Path(shutil.copytree(walked, tmp_path / "project", symlinks=True))


def _frontmatter(ledger: Path) -> dict[str, str]:
    block = ledger.read_text(encoding="utf-8").split("---")[1]
    return dict(re.findall(r'(?m)^(\w+):\s*"?([^"\n]*)"?\s*$', block))


def _ledger(project: Path) -> Path:
    return project / "literature" / "verified_claims" / f"{KEY}.md"


def _run_record(project: Path) -> Path:
    return project / "literature" / "verified_claims" / "_runs" / f"{KEY}.run.json"


def test_walkthrough_leaves_the_example_setup_the_doctor_accepts(walked):
    examples = walked / "tests" / "fixtures" / "walkthrough"
    for copied, installed in (("ledger.config.md", "ledger.config.md"),
                              ("skin_rules.md", "content/_ledger/skin_rules.md")):
        assert (walked / installed).read_bytes() == (examples / copied).read_bytes()
    doctor = _run([sys.executable, "ledger_cli.py", "doctor"], walked)
    assert doctor.returncode == 0, doctor.stdout + doctor.stderr
    assert "configured" in doctor.stdout


def test_walkthrough_verifies_stamps_cites_and_commits(walked):
    checked = _check(walked)
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert "strict · 1 ledger(s) · corpus present" in checked.stdout
    assert re.search(r"(?m)^  ok\s+quote check$", checked.stdout)
    assert "nothing blocking" in checked.stdout

    stamp = _frontmatter(walked / "literature" / "verified_claims" / f"{KEY}.md")
    raw = (walked / "literature" / f"{KEY}.html").read_bytes()
    assert stamp["verified_verdict"] == "pass"
    assert stamp["source_sha256"] == hashlib.sha256(raw).hexdigest()
    assert stamp["verifier_version"] == "5"
    record = json.loads(_run_record(walked).read_text(encoding="utf-8"))
    assert record["verifier_version"] == "5"

    note = walked / "content" / "concept_notes" / "manual_steps.md"
    assert "[@sandve_2013:prefer-programs]" in note.read_text(encoding="utf-8")
    gated = re.search(r"(?m)^gated_paths:\s*(.+)$",
                      (walked / "ledger.config.md").read_text(encoding="utf-8")).group(1)
    assert "content/concept_notes/" in gated

    log = _run(["git", "log", "--oneline"], walked).stdout.splitlines()
    assert len(log) == 2 and "First verified source" in log[0]
    assert _run(["git", "status", "--porcelain"], walked).stdout == ""
    tracked = _run(["git", "ls-files", "literature"], walked).stdout.splitlines()
    assert f"literature/verified_claims/{KEY}.md" in tracked
    assert f"literature/{KEY}.html" not in tracked


CITATION = "[@sandve_2013:prefer-programs]"


def _cite(project: Path, citation: str) -> None:
    note = project / "content" / "concept_notes" / "manual_steps.md"
    text = note.read_text(encoding="utf-8")
    assert text.count(CITATION) == 1
    note.write_text(text.replace(CITATION, citation), encoding="utf-8")


@pytest.mark.parametrize("citation", ["[@sandve_2031:prefer-programs]",
                                      "[@sandve_2013:prefer-program]",
                                      "[@sandve_2013 prefer-programs]"])
def test_a_mistyped_or_malformed_citation_fails(copy_of, citation):
    _cite(copy_of, citation)
    assert _check(copy_of).returncode == 1


def test_an_author_year_citation_naming_the_claim_fails(copy_of):
    _cite(copy_of, "(Sandve et al. 2013 #prefer-programs)")
    checked = _check(copy_of)
    assert checked.returncode == 1
    assert CITATION in checked.stdout + checked.stderr


def test_a_changed_quote_fails(copy_of):
    ledger = copy_of / "literature" / "verified_claims" / f"{KEY}.md"
    text = ledger.read_text(encoding="utf-8")
    assert text.count(QUOTE) == 1
    ledger.write_text(text.replace(QUOTE, "rely on the execution of scripts"),
                      encoding="utf-8")
    checked = _check(copy_of)
    assert checked.returncode == 1
    assert re.search(r"(?m)^  FAIL\s+quote check$", checked.stdout)


def test_a_changed_extract_fails(copy_of):
    extract = copy_of / "literature" / "extracted" / f"{KEY}.txt"
    extract.write_text(extract.read_text(encoding="utf-8") + "\nAn added line.\n",
                       encoding="utf-8")
    checked = _check(copy_of, "--verbose")
    assert checked.returncode == 1
    assert "extract_sha256 stale" in checked.stdout


def test_changed_raw_bytes_fail(copy_of):
    raw = copy_of / "literature" / f"{KEY}.html"
    raw.write_bytes(raw.read_bytes() + b"<!-- one changed byte run -->\n")
    checked = _check(copy_of, "--verbose")
    assert checked.returncode == 1
    assert "source_sha256 stale" in checked.stdout


def test_missing_raw_bytes_are_reported_as_extract_only(copy_of, tmp_path):
    raw = copy_of / "literature" / f"{KEY}.html"
    raw.rename(tmp_path / f"{KEY}.html")
    checked = _check(copy_of)
    assert checked.returncode == 0, checked.stdout
    assert "checked against the extract only" in checked.stdout
    assert KEY in checked.stdout.split("checked against the extract only")[1]

    verified = _run([sys.executable, "literature/verify_quotes.py"], copy_of)
    assert verified.returncode == 0
    assert "[NOTE] 1 ledger(s) checked against the extract only" in verified.stdout


def test_without_the_corpus_the_stamp_is_attested_not_reproved(copy_of, tmp_path):
    (copy_of / "literature" / f"{KEY}.html").rename(tmp_path / f"{KEY}.html")
    (copy_of / "literature" / "extracted").rename(tmp_path / "extracted")
    checked = _check(copy_of)
    assert checked.returncode == 1
    assert re.search(r"(?m)^  unavail\s+quote check$", checked.stdout)
    assert re.search(r"(?m)^  ok\s+provenance stamps$", checked.stdout)
    assert "unproved: quote check" in checked.stdout
    blocking = re.findall(r"(?m)^  (?:FAIL|unavail)\s+(.+)$", checked.stdout)
    assert blocking == ["quote check"], checked.stdout


# --- a project stamped by the previous kit ------------------------------------------

FALSE_NUMBER_CLAIM = """
## Claim 2: the article's identifier

> "doi:101371/journal.pcbi.1003285"

**ID:** article-doi
**Location:** Header
"""


def _as_stamped_by_the_previous_kit(project: Path, extra_claim: str = "") -> None:
    """Put `project` in the state the previous kit left it in: an HTML extract laid out
    by BeautifulSoup's get_text(" ") with a sidecar that records no extractor version,
    and a stamp and run record of verifier version 3 that pass on that extract.
    `extra_claim` is added to the ledger and sealed into the stamp as passing."""
    from bs4 import BeautifulSoup
    from verify_quotes import ledger_body, run_record_digest, sha256_text

    lit = project / "literature"
    raw = (lit / f"{KEY}.html").read_bytes()
    soup = BeautifulSoup(raw.decode("utf-8"), "lxml")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    old_extract = soup.get_text(" ").encode("utf-8")
    (lit / "extracted" / f"{KEY}.txt").write_bytes(old_extract)
    extract_hash = hashlib.sha256(old_extract).hexdigest()
    (lit / "extracted" / f"{KEY}.source.sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {KEY}.html\nextract {extract_hash}\n",
        encoding="utf-8")

    ledger = _ledger(project)
    text = ledger.read_text(encoding="utf-8") + extra_claim
    ledger.write_text(text, encoding="utf-8")
    body_hash = sha256_text(ledger_body(ledger))
    for field, value in (("verifier_version", '"3"'), ("extract_sha256", extract_hash),
                         ("body_sha256", body_hash)):
        text, count = re.subn(rf"(?m)^{field}:.*$", f"{field}: {value}", text)
        assert count == 1, field
    ledger.write_text(text, encoding="utf-8")

    record_path = _run_record(project)
    record = json.loads(record_path.read_text(encoding="utf-8"))
    record.update(verifier_version="3", extract_sha256=extract_hash, body_sha256=body_hash)
    record["record_sha256"] = run_record_digest(record)
    record_path.write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")


def _upgrade(project: Path) -> tuple[subprocess.CompletedProcess, ...]:
    extracted = _run([sys.executable, "literature/extract_text.py", KEY], project)
    stamped = _run([sys.executable, "literature/verify_quotes.py", "--stamp"], project)
    return extracted, stamped


def test_a_previous_kit_stamp_and_extract_block_until_redone(copy_of):
    _as_stamped_by_the_previous_kit(copy_of)
    checked = _check(copy_of, "--verbose")
    assert checked.returncode == 1
    assert "verifier_version 3 predates current 5" in checked.stdout
    verified = _run([sys.executable, "literature/verify_quotes.py"], copy_of)
    assert verified.returncode == 1
    assert f"[ERROR] {KEY}: extract made by an older extractor" in verified.stdout

    extracted, stamped = _upgrade(copy_of)
    assert extracted.returncode == 0, extracted.stdout + extracted.stderr
    assert stamped.returncode == 0, stamped.stdout + stamped.stderr
    stamp = _frontmatter(_ledger(copy_of))
    assert stamp["verifier_version"] == "5" and stamp["verified_verdict"] == "pass"
    assert _check(copy_of).returncode == 0


def test_a_false_number_stamped_by_the_previous_kit_cannot_be_restamped_as_passing(copy_of):
    _as_stamped_by_the_previous_kit(copy_of, FALSE_NUMBER_CLAIM)
    extracted, stamped = _upgrade(copy_of)
    assert extracted.returncode == 0, extracted.stdout + extracted.stderr
    assert stamped.returncode == 1
    assert "[FAIL]  doi:101371/journal.pcbi.1003285" in stamped.stdout
    assert _frontmatter(_ledger(copy_of))["verified_verdict"] != "pass"
    assert _check(copy_of).returncode == 1


def test_a_previous_kit_copy_without_its_corpus_cannot_restamp_until_restored(
        copy_of, tmp_path):
    _as_stamped_by_the_previous_kit(copy_of)
    lit = copy_of / "literature"
    (lit / f"{KEY}.html").rename(tmp_path / f"{KEY}.html")
    (lit / "extracted").rename(tmp_path / "extracted")

    checked = _check(copy_of, "--verbose")
    assert checked.returncode == 1
    assert "verifier_version 3 predates current 5" in checked.stdout
    refused = _run([sys.executable, "literature/verify_quotes.py", "--stamp"], copy_of)
    assert refused.returncode != 0
    assert _frontmatter(_ledger(copy_of))["verifier_version"] == "3"

    (tmp_path / f"{KEY}.html").rename(lit / f"{KEY}.html")
    (tmp_path / "extracted").rename(lit / "extracted")
    still_stale = _run([sys.executable, "literature/verify_quotes.py", "--stamp"], copy_of)
    assert still_stale.returncode == 1
    assert "extract made by an older extractor" in still_stale.stdout

    extracted, stamped = _upgrade(copy_of)
    assert extracted.returncode == 0 and stamped.returncode == 0, stamped.stdout
    assert _check(copy_of).returncode == 0


def test_a_second_run_changes_nothing(copy_of):
    before = _snapshot(copy_of)
    rerun = _walk(copy_of)
    assert rerun.returncode == 1
    assert "already configured" in rerun.stderr
    assert _snapshot(copy_of) == before


def test_a_dirty_checkout_is_refused_before_any_write(tmp_path):
    project = _fresh_clone(tmp_path / "dirty")
    (project / "my_notes.md").write_text("work in progress\n", encoding="utf-8")
    before = _snapshot(project)
    refused = _walk(project)
    assert refused.returncode == 1
    assert "uncommitted changes" in refused.stderr
    assert _snapshot(project) == before


@pytest.mark.parametrize("rel, old, new", [
    ("ledger.config.md", "project_name:", "# my subject\nproject_name:"),
    ("content/_ledger/skin_rules.md", "_(empty — ", "- **W1** my own rule\n\n_(was empty — "),
])
def test_a_project_someone_has_begun_filling_is_refused(tmp_path, rel, old, new):
    project = _fresh_clone(tmp_path / "begun")
    path = project / rel
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    for step in (["git", "add", "-A"], ["git", "commit", "-q", "-m", "my setup"]):
        assert _run(step, project).returncode == 0, step
    before = _snapshot(project)
    refused = _walk(project)
    assert refused.returncode == 1
    assert "already configured" in refused.stderr
    assert _snapshot(project) == before


def test_a_missing_git_identity_is_refused_before_any_write(tmp_path):
    project = _fresh_clone(tmp_path / "anonymous")
    before = _snapshot(project)
    refused = _walk(project, identity=False)
    assert refused.returncode == 1
    assert "set git user.name and user.email" in refused.stderr
    assert _snapshot(project) == before
