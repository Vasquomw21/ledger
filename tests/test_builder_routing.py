# The read-only builders run from the invoking kit against a project that carries its
# own stale copies of them. Each stale tool prints a sentinel, so output from the
# project's own copy cannot pass for the kit's.
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
CLI = REPO_ROOT / "ledger_cli.py"

pytestmark = pytest.mark.skipif(not CLI.is_file(), reason="no ledger_cli.py in this project")

MARKER = "river_marker"
SENTINEL = "STALE-PROJECT-COPY"


def _old_project(tmp_path: Path) -> Path:
    root = tmp_path / "old_project"
    (root / "content").mkdir(parents=True)
    (root / "literature" / "verified_claims").mkdir(parents=True)
    (root / "ledger.config.md").write_text(f"project_name: {MARKER}\n", encoding="utf-8")
    tools = root / "tools"
    tools.mkdir()
    for name in ("dashboard.py", "build_audit_pack.py"):
        (tools / name).write_text(f"print('{SENTINEL}')\n", encoding="utf-8")
    return root


def _ledger(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CLI), *args], cwd=cwd,
                          capture_output=True, text=True)


def test_dashboard_from_inside_the_project_without_a_dir(tmp_path):
    project = _old_project(tmp_path)
    out = tmp_path / "d.html"
    result = _ledger(["dashboard", "--out", str(out)], cwd=project)
    assert result.returncode == 0, result.stderr
    html = out.read_text(encoding="utf-8")
    assert MARKER in html and SENTINEL not in result.stdout + html


def test_dashboard_with_a_dir_from_elsewhere(tmp_path):
    project = _old_project(tmp_path)
    out = tmp_path / "d.html"
    result = _ledger(["dashboard", str(project), "--out", str(out)], cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert MARKER in out.read_text(encoding="utf-8")
    assert SENTINEL not in result.stdout


@pytest.mark.parametrize("verb", ["pack", "audit-pack"])
def test_pack_verbs_from_inside_the_project_without_a_dir(tmp_path, verb):
    project = _old_project(tmp_path)
    out = tmp_path / "pack"
    result = _ledger([verb, "--out", str(out)], cwd=project)
    assert result.returncode == 0, result.stderr
    assert SENTINEL not in result.stdout
    assert MARKER in (out / "index.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("verb", ["pack", "audit-pack"])
def test_pack_verbs_with_a_dir_from_elsewhere(tmp_path, verb):
    project = _old_project(tmp_path)
    out = tmp_path / "pack"
    result = _ledger([verb, str(project), "--out", str(out)], cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert MARKER in (out / "index.html").read_text(encoding="utf-8")


def test_a_dir_that_is_not_a_project_is_refused(tmp_path):
    result = _ledger(["pack", str(tmp_path), "--out", str(tmp_path / "o")], cwd=tmp_path)
    assert result.returncode == 2


def test_dashboard_refuses_a_dir_and_a_different_repo_root(tmp_path):
    project = _old_project(tmp_path)
    out = tmp_path / "d.html"
    result = _ledger(["dashboard", str(project), "--repo-root", str(tmp_path), "--out",
                      str(out)], cwd=tmp_path)
    assert result.returncode == 2
    assert "two projects" in result.stderr
    assert not out.exists()


@pytest.mark.parametrize("form", [["--repo-root", "{p}"], ["--repo-root={p}"]])
def test_dashboard_repo_root_alone_names_the_project(tmp_path, form):
    project = _old_project(tmp_path)
    out = tmp_path / "d.html"
    args = [a.format(p=project) for a in form]
    result = _ledger(["dashboard", *args, "--out", str(out)], cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert MARKER in out.read_text(encoding="utf-8")
