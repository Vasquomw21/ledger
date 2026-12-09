# The maintainer suite checks the kit's own release, so it runs only when named
# (`pytest dev/tests`): pytest's testpaths=tests never collects it, and a project copied
# from the kit never runs it against its own material. tests/conftest.py is not loaded
# for this directory, so the kernel modules are put on sys.path here.
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
for subdir in ("literature", "tools"):
    sys.path.insert(0, str(REPO_ROOT / subdir))
