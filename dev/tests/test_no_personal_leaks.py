# Guard: no personal identifier may ship in a tracked file. The rule is generic, so this
# file names nobody: every email address must sit on a placeholder domain (or be a GitHub
# noreply identity, public by design in commit metadata and case attributions), and no
# absolute home-directory path may appear at all.
import re
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

ALLOWED_EMAIL_DOMAINS = ("users.noreply.github.com", "example.com", "example.org",
                         "example.net")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})")
HOME_PATH_RE = re.compile(r"(?<![\w.])/(?:Users|home)/[A-Za-z0-9._-]+")


def personal_identifiers(text: str) -> list[str]:
    """Every email on a non-placeholder domain and every home-directory path in `text`."""
    found = [m.group(0) for m in EMAIL_RE.finditer(text)
             if m.group(1).lower() not in ALLOWED_EMAIL_DOMAINS]
    return found + HOME_PATH_RE.findall(text)


def _tracked_text_files() -> list[Path]:
    """Every tracked file that decodes as text, whatever its extension. NUL-delimited, so
    a path with a space is read whole."""
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=REPO_ROOT, capture_output=True,
                            check=True).stdout.decode("utf-8").split("\0")
    out = []
    for rel in filter(None, listed):
        path = REPO_ROOT / rel
        if path.is_file() and b"\0" not in path.read_bytes()[:8192]:
            out.append(path)
    return out


def test_scanner_catches_a_personal_email_and_a_home_path():
    sample = ('author = "someone' + '@' + 'mailbox.net"\n'
              'root = "/' + 'Users/someone/projects/ledger"\n'
              'home = "/' + 'home/someone/ledger"\n')
    assert personal_identifiers(sample) == [
        "someone" + "@" + "mailbox.net", "/" + "Users/someone", "/" + "home/someone"]


def test_scanner_passes_placeholders_and_relative_paths():
    sample = ("contributor@example.org, 123+Name@users.noreply.github.com,\n"
              "docs/Users/guide.md, ./home/notes.md, ~/projects/ledger\n")
    assert personal_identifiers(sample) == []


def test_no_personal_identifiers_in_tracked_files():
    hits = []
    for path in _tracked_text_files():
        text = path.read_text(encoding="utf-8", errors="ignore")
        hits += [f"{path.relative_to(REPO_ROOT)}: {found}"
                 for found in personal_identifiers(text)]
    assert not hits, "personal identifier(s) in tracked files:\n  " + "\n  ".join(hits)
