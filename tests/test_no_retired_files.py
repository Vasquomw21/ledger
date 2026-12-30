# Copying the kit over a project adds and replaces files but removes none, and a
# leftover tool or test would pass for part of the kit. This names every such file.
import importlib.util
from pathlib import Path

from retired_files import RETIRED_FILES

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_a_leftover_retired_test_is_not_collected():
    spec = importlib.util.spec_from_file_location("kit_tests_conftest",
                                                  Path(__file__).with_name("conftest.py"))
    conftest = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(conftest)
    retired_tests = [Path(rel).name for rel in RETIRED_FILES if rel.startswith("tests/")]
    assert retired_tests and set(retired_tests) <= set(conftest.collect_ignore)


def test_no_retired_file_is_present():
    present = [rel for rel in RETIRED_FILES if (REPO_ROOT / rel).exists()]
    assert present == [], ("this kit does not ship these files; move them aside:\n  "
                           + "\n  ".join(present))
