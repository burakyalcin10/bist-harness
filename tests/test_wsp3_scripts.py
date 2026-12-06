"""WSP-3 scripts (plan Task 3): practice sources, measure review choice. Synthetic data only."""

import importlib
import os
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def _script(name):
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    return importlib.import_module(name)


def _touch(root, *names):
    for name in names:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")


def test_practice_files_leave_out_sealed_sets(tmp_path, monkeypatch):
    _touch(
        tmp_path,
        *(
            f"runs/plan-first-x/{n}.jsonl"
            for n in (
                "dev_v1",
                "heldout5_planned",
                "heldout6_planned",
                "heldout7_final",
                "heldout8_planned",
            )
        ),
    )
    monkeypatch.chdir(tmp_path)
    found = _script("wsp2_label_calls").practice_files()
    assert [os.path.basename(p) for p in found] == ["dev_v1.jsonl"]


def test_wsp3_prompts_reads_the_agy_practice_runs(tmp_path, monkeypatch):
    _touch(tmp_path, "runs/plan-first-x/dev_v1.jsonl", "runs/wsp3/practice_agy.jsonl")
    monkeypatch.chdir(tmp_path)
    found = _script("wsp3_prompts").sources(["practice"])
    assert sorted(os.path.basename(p) for p in found) == ["dev_v1.jsonl", "practice_agy.jsonl"]
    assert _script("wsp3_prompts").sources(["a.jsonl", "b.jsonl"]) == ["a.jsonl", "b.jsonl"]


def test_measure_review_choice():
    from bist_harness.wsp.conditions import condition_review
    from bist_harness.wsp.incomplete import incomplete_review

    measure = _script("wsp2_measure")
    assert measure.review_function("incomplete") is incomplete_review
    assert measure.review_function("conditions") is condition_review
