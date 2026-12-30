"""The pre-commit gates read the working tree while git commits the index, so the hook
must refuse a commit whose judged files differ between the two."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
HOOK = REPO_ROOT / ".githooks" / "pre-commit"


def _commit(repo: Path, message: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                    "commit", "-q", "--no-verify", "-m", message], cwd=repo, check=True)


def _repo(tmp_path: Path) -> Path:
    if shutil.which("git") is None:
        pytest.skip("git not installed")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    shutil.copytree(REPO_ROOT / "tools", tmp_path / "tools",
                    ignore=shutil.ignore_patterns("__pycache__"))
    (tmp_path / "literature").mkdir()
    for script in (REPO_ROOT / "literature").glob("*.py"):
        shutil.copy(script, tmp_path / "literature" / script.name)
    shutil.copy(REPO_ROOT / "ledger.config.md", tmp_path / "ledger.config.md")
    (tmp_path / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    _commit(tmp_path, "kit")
    (tmp_path / "content").mkdir()
    return tmp_path


def _ignore(repo: Path, *patterns: str) -> None:
    with (repo / ".gitignore").open("a", encoding="utf-8") as ignore:
        ignore.write("".join(p + "\n" for p in patterns))
    subprocess.run(["git", "add", ".gitignore"], cwd=repo, check=True)


def _hook(repo: Path, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(HOOK)], cwd=repo, capture_output=True, text=True,
                          env=env)


@pytest.mark.parametrize("name", ["content/finding.md", "drafts/Note.MD", "ledger.config.md"])
def test_a_staged_file_edited_since_staging_blocks_the_commit(tmp_path, name):
    repo = _repo(tmp_path)
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[@missing:x]\n", encoding="utf-8")
    subprocess.run(["git", "add", name], cwd=repo, check=True)
    path.write_text("plain\n", encoding="utf-8")
    done = _hook(repo)
    assert done.returncode == 1
    assert "differs from what is staged" in done.stderr
    assert name in done.stderr


@pytest.mark.parametrize("name", ["literature/verified_claims/a.md",
                                  "literature/units/a.units.json", "content/my notes.md"])
def test_a_file_present_but_not_staged_blocks_the_commit(tmp_path, name):
    repo = _repo(tmp_path)
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x\n", encoding="utf-8")
    done = _hook(repo)
    assert done.returncode == 1
    assert name in done.stderr


def test_a_staged_deletion_of_a_file_still_on_disk_blocks_the_commit(tmp_path):
    repo = _repo(tmp_path)
    ledger = repo / "literature" / "verified_claims" / "a.md"
    ledger.parent.mkdir(parents=True)
    ledger.write_text("x\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    _commit(repo, "x")
    subprocess.run(["git", "rm", "-q", "--cached", str(ledger)], cwd=repo, check=True)
    done = _hook(repo)
    assert done.returncode == 1
    assert "differs from what is staged" in done.stderr and "verified_claims/a.md" in done.stderr


def test_the_local_corpus_and_cruft_may_be_ignored(tmp_path):
    repo = _repo(tmp_path)
    _ignore(repo, "corpus.pdf", "/literature/*.pdf", "/literature/extracted/", ".DS_Store")
    (repo / "corpus.pdf").write_text("x\n", encoding="utf-8")
    (repo / "literature" / "extracted").mkdir(parents=True)
    (repo / "literature" / "smith_2020.pdf").write_text("x\n", encoding="utf-8")
    (repo / "literature" / "extracted" / "smith_2020.txt").write_text("x\n", encoding="utf-8")
    (repo / "content" / ".DS_Store").write_text("x\n", encoding="utf-8")
    done = _hook(repo)
    assert "differs from what is staged" not in done.stderr
    assert "is ignored by git" not in done.stderr


def test_the_check_holds_when_no_temporary_file_can_be_made(tmp_path):
    # Bash writes a here-document or here-string to a temporary file; where it cannot,
    # the redirection fails without stopping the hook, and the loop reads nothing.
    assert "<<" not in HOOK.read_text(encoding="utf-8")
    repo = _repo(tmp_path)
    (repo / "content" / "finding.md").write_text("[@missing:x]\n", encoding="utf-8")
    done = _hook(repo, {**os.environ, "TMPDIR": str(tmp_path / "absent")})
    assert done.returncode == 1
    assert "differs from what is staged" in done.stderr


@pytest.mark.parametrize("name", ["literature/verified_claims/a.md", "literature/notes/a.txt",
                                  "content/inquiry.md", "content/source_register.md",
                                  "content/source_flow.md", "content/_ledger/skin_rules.md"])
def test_an_ignored_file_a_gate_reads_blocks_the_commit(tmp_path, name):
    repo = _repo(tmp_path)
    _ignore(repo, name)
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x\n", encoding="utf-8")
    done = _hook(repo)
    assert done.returncode == 1
    assert f"{name} is ignored by git, yet a gate reads it" in done.stderr


def _configure(repo: Path, *lines: str) -> None:
    config = repo / "ledger.config.md"
    config.write_text(config.read_text(encoding="utf-8") + "\n" + "\n".join(lines) + "\n",
                      encoding="utf-8")
    subprocess.run(["git", "add", "ledger.config.md"], cwd=repo, check=True)


@pytest.mark.parametrize("key,value", [
    ("attestation", "required"), ("units_layer", "required"), ("graph_coverage", "required")])
def test_a_switched_on_retired_check_blocks_the_commit(tmp_path, key, value):
    repo = _repo(tmp_path)
    _configure(repo, f"{key}: {value}")
    done = _hook(repo)
    assert done.returncode == 1
    assert f"{key}: {value}" in done.stderr and "v0.3.0" in done.stderr


@pytest.mark.parametrize("lines", [
    ("attestation: off", "units_layer: off", "graph_coverage: off"),
    ('attestation: "off"', "units_layer: no", "graph_coverage: none"),
    ("attestation: false", "units_layer: <off | warn | required>"),
    ("attestation_signers: policy/signers",),
    ("attestation_signers: <path to the signer list>",)])
def test_retired_checks_left_off_do_not_block_the_commit(tmp_path, lines):
    repo = _repo(tmp_path)
    for gated in ("concept_notes", "literature_reviews"):
        (repo / "content" / gated).mkdir()
    _configure(repo, *lines)
    done = _hook(repo)
    assert done.returncode == 0, done.stderr
    assert "v0.3.0" not in done.stderr


@pytest.mark.parametrize("skin", ["policy/rules.md", "literature/notes/policy.pdf",
                                  "content/graph.json"])
def test_an_ignored_skin_file_where_the_config_names_it_blocks_the_commit(tmp_path, skin):
    repo = _repo(tmp_path)
    _configure(repo, f"skin_rules_file: {skin}")
    _ignore(repo, skin)
    path = repo / skin
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x\n", encoding="utf-8")
    done = _hook(repo)
    assert done.returncode == 1
    assert f"{skin} is ignored by git, yet a gate reads it" in done.stderr


def test_a_skin_file_outside_the_project_blocks_the_commit(tmp_path):
    repo = _repo(tmp_path / "project")
    (tmp_path / "shared").mkdir()
    (tmp_path / "shared" / "rules.md").write_text("x\n", encoding="utf-8")
    _configure(repo, "skin_rules_file: ../shared/rules.md")
    done = _hook(repo)
    assert done.returncode == 1
    assert "write it as a plain path inside the project" in done.stderr


def test_a_policy_path_through_a_link_and_dot_dot_blocks_the_commit(tmp_path):
    repo = _repo(tmp_path)
    (repo / "sub" / "child").mkdir(parents=True)
    (repo / "sub" / "policy").mkdir()
    (repo / "sub" / "policy" / "rules.md").write_text("x\n", encoding="utf-8")
    (repo / "jump").symlink_to(repo / "sub" / "child")
    _ignore(repo, "/jump")
    subprocess.run(["git", "add", "sub"], cwd=repo, check=True)
    _configure(repo, "skin_rules_file: jump/../policy/rules.md")
    done = _hook(repo)
    assert done.returncode == 1
    assert "write it as a plain path inside the project" in done.stderr


def test_a_policy_file_named_in_another_case_is_never_exempt(tmp_path):
    repo = _repo(tmp_path)
    _configure(repo, "skin_rules_file: literature/register_review.md")
    _ignore(repo, "/literature/REGISTER_review.md")
    (repo / "literature" / "REGISTER_review.md").write_text("x\n", encoding="utf-8")
    done = _hook(repo)
    assert done.returncode == 1
    assert "REGISTER_review.md is ignored by git, yet a gate reads it" in done.stderr


def test_a_gated_entry_spelt_as_pathspec_magic_is_read_literally(tmp_path):
    repo = _repo(tmp_path)
    _configure(repo, "gated_paths: :(exclude)content, content/concept_notes/")
    _ignore(repo, "content/inquiry.md")
    (repo / "content" / "inquiry.md").write_text("x\n", encoding="utf-8")
    done = _hook(repo)
    assert done.returncode == 1
    assert "content/inquiry.md is ignored by git, yet a gate reads it" in done.stderr


def test_a_quoted_corpus_name_may_be_ignored(tmp_path):
    repo = _repo(tmp_path)
    _ignore(repo, "/literature/*.pdf")
    (repo / "literature" / "café 2020.pdf").write_text("x\n", encoding="utf-8")
    assert "is ignored by git" not in _hook(repo).stderr


def test_a_hook_whose_ignored_file_check_cannot_run_blocks(tmp_path):
    repo = _repo(tmp_path)
    (repo / "ledger.config.md").rename(repo / "moved.config.md")
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    done = _hook(repo)
    assert done.returncode == 1
    assert "could not establish that they read only what the" in done.stderr


def test_an_ignored_policy_file_reached_through_a_link_blocks_the_commit(tmp_path):
    repo = _repo(tmp_path)
    _configure(repo, "skin_rules_file: policy/skin.md")
    (repo / "rules").mkdir()
    (repo / "rules" / "skin.md").write_text("x\n", encoding="utf-8")
    (repo / "policy").mkdir()
    (repo / "policy" / "skin.md").symlink_to(repo / "rules" / "skin.md")
    _ignore(repo, "policy/")
    subprocess.run(["git", "add", "rules"], cwd=repo, check=True)
    done = _hook(repo)
    assert done.returncode == 1
    assert "policy/skin.md is a link" in done.stderr


def test_a_tracked_ledger_link_to_an_ignored_file_blocks_the_commit(tmp_path):
    repo = _repo(tmp_path)
    _ignore(repo, "/literature/extracted/")
    (repo / "literature" / "extracted").mkdir()
    (repo / "literature" / "extracted" / "a.md").write_text("x\n", encoding="utf-8")
    (repo / "literature" / "verified_claims").mkdir()
    (repo / "literature" / "verified_claims" / "a.md").symlink_to("../extracted/a.md")
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    done = _hook(repo)
    assert done.returncode == 1
    assert "literature/verified_claims/a.md is a link" in done.stderr
