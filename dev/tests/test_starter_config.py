# The kit's ledger.config.md and skin are the templates every new project starts from.
# A project's own copies change once it is configured, so these checks run only on the kit.
import re
from pathlib import Path

import ledger_doctor as ld
from check_citations import parse_config
from postures import POSTURE_KEYS

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG = REPO_ROOT / "ledger.config.md"
SKIN = REPO_ROOT / "content" / "_ledger" / "skin_rules.md"
EXAMPLE = REPO_ROOT / "tests" / "fixtures" / "walkthrough"
STATED = re.compile(r"(?m)^(\w+):")


def test_config_template_declares_every_posture():
    config = parse_config(CONFIG)
    missing = [k for k in POSTURE_KEYS if k not in config]
    assert missing == [], f"ledger.config.md template omits posture(s): {missing}"


def test_config_template_starts_pristine():
    text = CONFIG.read_text(encoding="utf-8")
    assert re.search(r"(?m)^project_state:\s*pristine\b", text)


def test_the_starter_skin_reads_as_empty_and_carries_no_worked_example():
    shipped = SKIN.read_text(encoding="utf-8")
    assert "Worked example" not in shipped
    assert shipped.count(ld.SKIN_EMPTY_MARKER) == 1
    assert ld.skin_is_empty(SKIN)


def test_the_walkthrough_config_is_the_template_filled_in():
    template = CONFIG.read_text(encoding="utf-8")
    filled = (EXAMPLE / "ledger.config.md").read_text(encoding="utf-8")
    assert STATED.findall(filled) == STATED.findall(template)
    comments = lambda text: [ln for ln in text.splitlines() if ln.startswith("#")]
    assert comments(filled) == comments(template)


def test_the_walkthrough_skin_holds_a_rule_line():
    assert not ld.skin_is_empty(EXAMPLE / "skin_rules.md")


def test_the_suites_starter_config_fixture_is_the_kits_config():
    fixture = REPO_ROOT / "tests" / "fixtures" / "starter_ledger.config.md"
    assert fixture.read_bytes() == CONFIG.read_bytes()
