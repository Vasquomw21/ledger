# Files the kit does not ship. A module of its own because `conftest` also names
# dev/tests/conftest.py, so importing from it is ambiguous when both suites run together.
RETIRED_FILES = (
    "tools/check_attestation.py",
    "tools/sign_records.py",
    "tools/check_units.py",
    "tools/enumerate_units.py",
    "tools/check_coverage.py",
    "tests/test_check_attestation.py",
    "tests/test_check_units.py",
    "tests/test_enumerate_units.py",
    "tests/test_check_coverage.py",
    "tools/config_edit.py",
    "tools/init_plan.py",
    "tools/init_apply.py",
    "tests/test_config_edit.py",
    "tests/test_init_plan.py",
    "tests/test_init_apply.py",
    "tests/test_ledger_init.py",
)
