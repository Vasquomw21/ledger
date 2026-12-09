import pytest

import faithfulness_baseline as fb

# One synthetic pair per rule: the kit ships no benchmark, so each rule is pinned by
# an example of the misuse it names.
RULE_CASES = [
    ("the gauge readings are consistent with a single upstream source",
     "This proves the nitrate came from one farm.", "categorical"),
    ("an upstream source cannot be excluded",
     "An upstream source is most likely.", "likelihood"),
    ("runoff might carry the dye downstream",
     "The dye was carried downstream by runoff.", "hedge"),
    ("nitrate was associated with fertiliser use",
     "Two separate lines of evidence point the same way.", "independence"),
    ("the effect appeared in the diabetic subgroup",
     "The effect holds in the general population.", "subgroup"),
    ("high nitrate was associated with algal blooms",
     "High nitrate causes algal blooms.", "causation"),
]


@pytest.mark.parametrize("quote,inference,reason", RULE_CASES)
def test_each_rule_flags_its_misuse(quote, inference, reason):
    verdict, rationale = fb.verdict({"quote": quote, "inference": inference})
    assert verdict == "out-of-context"
    assert reason in rationale


def test_a_scope_preserving_restatement_is_apt():
    verdict, _ = fb.verdict({"quote": "concentrations peaked each winter",
                             "inference": "Concentrations peaked in winter."})
    assert verdict == "apt"


def test_baseline_main_emits_jsonl(tmp_path, capsys):
    blind = tmp_path / "blind.jsonl"
    blind.write_text('{"id":"x","quote":"might derive","inference":"It was produced."}\n',
                     encoding="utf-8")
    assert fb.main([str(blind)]) == 0
    out = capsys.readouterr().out
    assert '"id": "x"' in out
    assert '"verdict": "out-of-context"' in out
