# The kit's ledger.config.md and skin are the templates every new project starts from.
# A project's own copies change once it is configured, so these checks run only on the kit.
import re
from pathlib import Path

import init_plan as ip
import ledger_doctor as ld
from check_citations import parse_config
from postures import POSTURE_KEYS

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG = REPO_ROOT / "ledger.config.md"
SKIN = REPO_ROOT / "content" / "_ledger" / "skin_rules.md"
RULES = ["basin before nation: a national average hides the basin where the shortage bites"]


def test_config_template_declares_every_posture():
    config = parse_config(CONFIG)
    missing = [k for k in POSTURE_KEYS if k not in config]
    assert missing == [], f"ledger.config.md template omits posture(s): {missing}"


def test_config_template_starts_pristine():
    text = CONFIG.read_text(encoding="utf-8")
    assert re.search(r"(?m)^project_state:\s*pristine\b", text)


def test_source_of_truth_choices_match_the_config_template():
    # The template token in the shipped config is the only statement of what the field
    # accepts; validating against a stale copy of it would reject a legitimate answer.
    line = next(l for l in CONFIG.read_text(encoding="utf-8").split("\n")
                if l.startswith("source_of_truth:"))
    token = re.search(r"<(.+)>", line).group(1)
    assert tuple(p.strip() for p in token.split("|")) == ip.SOURCE_OF_TRUTH_CHOICES


def test_the_starter_skin_keeps_its_preamble_and_rendering_replaces_the_sentinel():
    shipped = SKIN.read_text(encoding="utf-8")
    assert "Worked example" not in shipped
    assert shipped.count(ld.SKIN_EMPTY_MARKER) == 1
    out = ip.render_skin(shipped, "water_policy_ke", RULES, "W")
    assert out.startswith(shipped.split(ld.SKIN_EMPTY_MARKER)[0])
    assert ld.SKIN_EMPTY_MARKER not in out
    rendered = [m.group("body") for m in map(ip.RULE_LINE_RE.match, out.split("\n")) if m]
    assert rendered == [r.strip() for r in RULES]


def test_the_suites_starter_config_fixture_is_the_kits_config():
    fixture = REPO_ROOT / "tests" / "fixtures" / "starter_ledger.config.md"
    assert fixture.read_bytes() == CONFIG.read_bytes()
