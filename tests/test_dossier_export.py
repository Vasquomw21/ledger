# A project holding the files a dossier export installs (a key-named source, an OVERRIDES.tsv
# row, dossier_keys.tsv and content/source_flow.md) must pass the kit's gates as they are.
# dossier itself is neither imported nor needed; the source and its subject are invented.
import csv
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("bs4")
pytest.importorskip("lxml")
pytest.importorskip("pypdf")

import build_register as br
import verify_quotes as vq

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "dossier_export"

PUBLICATION = "orrivane_1962"
SOURCE_NAME = f"{PUBLICATION}.html"

# The row of literature/dossier_keys.tsv for the installed source.
KEYMAP_ROW = {
    "key": PUBLICATION,
    "capture": hashlib.sha256((FIXTURE / "literature" / SOURCE_NAME).read_bytes()).hexdigest(),
    "document": "doc_1_1",
    "file": f"literature/{SOURCE_NAME}",
    "doi": "",
    "pmcid": "",
    "url": "https://example.org/tide-bells",
    "source_version": "1962 printing",
    "retrieved": "2026-06-15",
    "corpus_version": "0f" * 32,
}


def _write_keymap(path: Path) -> None:
    body = "\t".join(KEYMAP_ROW) + "\n" + "\t".join(KEYMAP_ROW.values()) + "\n"
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    path.write_text(f"# dossier ledger-view sha256={digest}\n{body}", encoding="utf-8")


@pytest.fixture
def project(tmp_path) -> Path:
    """A copy of the kit's scripts with the export installed and no ledger yet. Every
    script resolves its default paths from its own location, so none reads this checkout."""
    root = tmp_path / "project"
    for folder in ("tools", "literature"):
        (root / folder).mkdir(parents=True)
        for script in (REPO_ROOT / folder).glob("*.py"):
            shutil.copy(script, root / folder / script.name)
    shutil.copytree(FIXTURE / "content", root / "content")
    for name in (SOURCE_NAME, "OVERRIDES.tsv"):
        shutil.copy(FIXTURE / "literature" / name, root / "literature" / name)
    _write_keymap(root / "literature" / "dossier_keys.tsv")
    (root / "literature" / "verified_claims").mkdir()
    (root / "ledger.config.md").write_text("project_state: pristine\n", encoding="utf-8")
    return root


def _run(project: Path, script: str, *args: str) -> subprocess.CompletedProcess:
    # No git configuration: a run-record must not carry the machine's committer address.
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run([sys.executable, str(project / script), *args], cwd=project,
                          env=env, capture_output=True, text=True)


def _output(done: subprocess.CompletedProcess) -> str:
    return done.stdout + done.stderr


def _ledger(project: Path) -> Path:
    return project / "literature" / "verified_claims" / f"{PUBLICATION}.md"


def _add_ledger(project: Path, identity: dict[str, str] | None = None) -> None:
    body = (FIXTURE / "literature" / "verified_claims" / f"{PUBLICATION}.md").read_text(encoding="utf-8")
    if identity is not None:
        fields = "".join(f'{name}: "{value}"\n' for name, value in identity.items())
        body = f"---\n{fields}---\n\n{body}"
    _ledger(project).write_text(body, encoding="utf-8")


def _stamp(project: Path) -> subprocess.CompletedProcess:
    extracted = _run(project, "literature/extract_text.py", PUBLICATION)
    assert extracted.returncode == 0, _output(extracted)
    return _run(project, "literature/verify_quotes.py", "--stamp")


def _source_flow(project: Path, flow: str) -> subprocess.CompletedProcess:
    return _run(project, "tools/check_source_flow.py", "--source-flow", "required",
                "--flow", str(project / "content" / flow))


def _register_row(project: Path) -> dict[str, str]:
    built = _run(project, "literature/build_register.py")
    assert built.returncode == 0, _output(built)
    with (project / "literature" / "REGISTER.tsv").open(encoding="utf-8", newline="") as fh:
        [row] = [r for r in csv.DictReader(fh, delimiter="\t") if r["filename"] == SOURCE_NAME]
    return row


def test_source_flow_passes_an_export_whose_ledger_is_stamped(project):
    _add_ledger(project)
    stamped = _stamp(project)
    assert stamped.returncode == 0, _output(stamped)
    done = _source_flow(project, "source_flow.md")
    assert done.returncode == 0, _output(done)
    assert "source flow ok" in done.stdout


def test_source_flow_passes_a_source_awaiting_claims_before_any_ledger(project):
    done = _source_flow(project, "source_flow_awaiting.md")
    assert done.returncode == 0, _output(done)
    assert "source flow ok" in done.stdout


def test_source_flow_refuses_an_included_source_with_no_ledger(project):
    done = _source_flow(project, "source_flow.md")
    assert done.returncode == 1, _output(done)
    assert f"**Source:** {PUBLICATION} resolves to no ledger" in done.stderr


def test_register_keeps_the_exported_key_and_filename_on_a_second_run(project):
    first = _register_row(project)
    assert (first["key"], first["filename"], first["status"]) == \
        (PUBLICATION, SOURCE_NAME, "downloaded"), first
    assert _register_row(project) == first


def test_a_ledger_without_a_file_line_binds_the_installed_source(project):
    _add_ledger(project)
    literature = project / "literature"
    installed = (literature / SOURCE_NAME, None)
    assert vq.unbound_source(literature, PUBLICATION) == installed
    _register_row(project)
    assert vq.unbound_source(literature, PUBLICATION) == installed


def test_quotes_from_the_exported_source_verify_and_stamp(project):
    _add_ledger(project)
    stamped = _stamp(project)
    assert stamped.returncode == 0, _output(stamped)
    assert "4 PASS exact" in stamped.stdout and "0 FAIL" in stamped.stdout, stamped.stdout
    fm = vq.read_frontmatter(_ledger(project))
    assert fm["verified_verdict"] == "pass"
    assert fm["source_sha256"] == KEYMAP_ROW["capture"]


def _stamp_and_attest(project: Path, source_version: str) -> subprocess.CompletedProcess:
    identity = {name: KEYMAP_ROW[name] for name in ("file", "url", "retrieved")}
    _add_ledger(project, {**identity, "source_version": source_version})
    stamped = _stamp(project)
    assert stamped.returncode == 0, _output(stamped)
    return _run(project, "tools/check_manifest.py", "--provenance", "required")


def test_keymap_identity_fields_satisfy_required_provenance(project):
    done = _stamp_and_attest(project, KEYMAP_ROW["source_version"])
    assert done.returncode == 0, _output(done)
    assert "provenance ok" in done.stdout


def test_an_empty_source_version_fails_required_provenance_by_name(project):
    done = _stamp_and_attest(project, "")
    assert done.returncode == 1, _output(done)
    assert f"{PUBLICATION}: missing source identity 'source_version'" in done.stderr


def _identity_before_overrides(path: Path) -> dict:
    rec = br.new_record(path)
    br.parse_filename(rec)
    br.parse_html(rec)
    br.resolve_identity(rec)
    return rec


def test_a_source_naming_another_author_is_a_mismatch_before_overrides(project):
    source = project / "literature" / SOURCE_NAME
    assert not _identity_before_overrides(source)["mismatch"]
    text = source.read_text(encoding="utf-8")
    assert 'content="Orrivane, Ilse"' in text
    source.write_text(text.replace('content="Orrivane, Ilse"', 'content="Penhallow, Ilse"'),
                      encoding="utf-8")
    rec = _identity_before_overrides(source)
    assert rec["mismatch"], rec["notes"]
    assert "filename_says_orrivane_but_metadata_says_penhallow" in rec["notes"]
