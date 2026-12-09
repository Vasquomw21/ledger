# The CI workflow a project copies installs the test and intake pins inline when the
# project has no pyproject.toml; those pins must stay the kit's own.
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = REPO_ROOT / "pyproject.toml"
CI = REPO_ROOT / ".github" / "workflows" / "ci.yml"


def _extras(name: str) -> list[str]:
    match = re.search(rf'^{name}\s*=\s*\[(.*?)\]', PYPROJECT.read_text(encoding="utf-8"), re.M)
    assert match, f"pyproject.toml has no [{name}] extra"
    return re.findall(r'"([^"]+)"', match.group(1))


@pytest.mark.skipif(not PYPROJECT.is_file(), reason="this project has no pyproject.toml")
def test_inline_pins_match_pyproject_extras():
    inline = re.search(r'else\s*\n\s*pip install (.+)', CI.read_text(encoding="utf-8"))
    assert inline, "ci.yml has no inline install for projects without pyproject.toml"
    pins = re.findall(r'"([^"]+)"', inline.group(1))
    assert sorted(pins) == sorted(_extras("test") + _extras("intake"))
