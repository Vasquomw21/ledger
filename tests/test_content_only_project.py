# A project that carries content and config but no kernel tools: `ledger check` must
# name every gate it could not run, and an absent tool must never read as a satisfied
# one in a strict project.
import subprocess
import sys
from pathlib import Path

import pytest

import ledger_doctor as ld

REPO_ROOT = Path(__file__).resolve().parents[1]
CLI = REPO_ROOT / "ledger_cli.py"

# A project copied from the kit may ship no CLI; this checks the kit's.
pytestmark = pytest.mark.skipif(not CLI.is_file(), reason="no ledger_cli.py in this project")

STRICT = ("project_name: t\nproject_state: configured\nclaim_ids: required\n"
          "numeric_citations: block\nprovenance: required\nstructure_layer: required\n"
          "assessment_layer: required\n")


def _content_only(tmp_path: Path, config: str) -> Path:
    root = tmp_path / "content_only"
    (root / "content").mkdir(parents=True)
    (root / "literature" / "verified_claims").mkdir(parents=True)
    (root / "ledger.config.md").write_text(config, encoding="utf-8")
    return root


def _check(root: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CLI), "check", "."], cwd=root,
                          capture_output=True, text=True)


def _pristine() -> str:
    """Every required field still a placeholder, so the doctor reads it pristine. A
    config with only some fields filled is broken, not lenient-and-fine."""
    return "".join(f"{field}: <placeholder>\n" for field in ld.REQUIRED) + \
        "project_state: pristine\n"


def test_every_missing_gate_is_named(tmp_path):
    result = _check(_content_only(tmp_path, _pristine()))
    for tool in ("ledger_doctor.py", "check_manifest.py", "check_citations.py",
                 "check_structure.py"):
        assert f"this project's kernel has no tools/{tool}" in result.stdout, tool


def test_missing_tools_are_advisory_in_a_pristine_project(tmp_path):
    result = _check(_content_only(tmp_path, _pristine()))
    assert result.returncode == 0, result.stdout


def test_a_broken_project_without_its_doctor_still_blocks(tmp_path):
    # STRICT declares configured but leaves required fields unfilled, so the kit's
    # doctor diagnoses it broken; that must block even when the project has no doctor.
    result = _check(_content_only(tmp_path, STRICT))
    assert result.returncode == 1, result.stdout
    assert "the kit's doctor diagnoses the project broken" in result.stdout
    assert "required field still a placeholder" in result.stdout
    assert "nothing blocking" not in result.stdout


def test_an_extract_without_a_verifier_is_not_called_checked(tmp_path):
    root = _content_only(tmp_path, _pristine())
    (root / "literature" / "verified_claims" / "doe_2020.md").write_text(
        '---\nfile: "literature/doe_2020.html"\n---\n\n## Claim 1: x\n\n> "a quote"\n',
        encoding="utf-8")
    (root / "literature" / "extracted").mkdir()
    (root / "literature" / "extracted" / "doe_2020.txt").write_text("a quote\n",
                                                                   encoding="utf-8")
    result = _check(root)
    assert "this project's kernel has no literature/verify_quotes.py" in result.stdout
    assert "checked against the extract only" not in result.stdout


def test_a_pristine_project_without_its_doctor_is_not_called_broken(tmp_path):
    result = _check(_content_only(tmp_path, _pristine()))
    assert "diagnoses the project broken" not in result.stdout
