"""The judgement probe (G-35): variants A and B over the same captured inputs. Only the pure
parts are tested here; the capture and the model turns run against the real model."""

import importlib.util
from pathlib import Path

from bist_harness.harness import planned_explain as px
from bist_harness.harness.plan import Plan, SubQuestion

spec = importlib.util.spec_from_file_location(
    "judgement_probe", Path(__file__).parents[1] / "scripts" / "judgement_probe.py"
)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)

SENTENCES = {"AAA, p1 döneminde getiri 1,5 oldu.", "AAA, p1 döneminde düşüş 2,5 oldu."}


def test_a_verdict_is_own_text():
    assert probe.is_verdict("Evet, getiri daha yüksekti [E1].", "tr", SENTENCES)


def test_restated_copied_and_not_computed_texts_are_not_verdicts():
    restated = "AAA, p1 döneminde getiri 1,5 oldu. [E1]\nAAA, p1 döneminde düşüş 2,5 oldu. [E2, E3]"
    assert not probe.is_verdict(restated, "tr", SENTENCES)
    assert not probe.is_verdict(px.JUDGEMENT_COPIED["tr"].format(sub="S1"), "tr", SENTENCES)
    assert not probe.is_verdict(px.NOT_COMPUTED["tr"], "tr", SENTENCES)
    assert not probe.is_verdict(None, "tr", SENTENCES)
    assert not probe.is_verdict("", "tr", SENTENCES)


def test_a_verdict_followed_by_restated_lines_still_counts():
    text = "Hayır, düşüş daha büyüktü [E2].\nAAA, p1 döneminde düşüş 2,5 oldu. [E2]"
    assert probe.is_verdict(text, "tr", SENTENCES)


def test_a_question_given_as_the_verdict_is_not_a_verdict():
    """B's echo of the ask ("... mı? [E1, E2]") answers nothing."""
    assert not probe.is_verdict("Getiri daha yüksek miydi? [E1, E2]", "tr", SENTENCES)


def test_shown_holds_the_earlier_non_judgement_groups_only():
    plan = Plan(
        (
            SubQuestion("S1", "a?", "RETURN", ("AAA",), ()),
            SubQuestion("S2", "b?", "JUDGEMENT", (), ()),
            SubQuestion("S3", "c?", "EXTREMES", ("AAA",), ()),
        )
    )
    groups = {"S1": ["E1"], "S3": ["E2"]}
    sentence_of = {"E1": "bir.", "E2": "iki."}
    assert probe.shown_before(plan, groups, sentence_of, "S2") == {"bir.": "S1"}


def test_summary_counts_turns_verdicts_rejections_and_fallbacks():
    rows = [
        {"verdict": True, "problems": [], "raw": "x"},
        {"verdict": False, "problems": [["p"]], "raw": "y"},
        {"verdict": False, "problems": [["p"], ["q"]], "raw": None},
    ]
    assert probe.summary(rows) == {"turns": 3, "verdicts": 1, "rejected": 3, "fallbacks": 1}
