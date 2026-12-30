# Make the un-packaged kernel scripts importable as plain modules: the repo
# has no pyproject/installable layout by design (it is a starter kit), so the
# tests import literature/verify_quotes.py and tools/check_citations.py by
# putting their directories on sys.path.
import sys
from pathlib import Path

from retired_files import RETIRED_FILES

REPO_ROOT = Path(__file__).resolve().parents[1]
for subdir in ("literature", "tools"):
    sys.path.insert(0, str(REPO_ROOT / subdir))

# A leftover test of a retired tool imports what the kit does not have, and an import
# error during collection would stop the run before test_no_retired_files.py names it.
collect_ignore = [Path(rel).name for rel in RETIRED_FILES if rel.startswith("tests/")]
