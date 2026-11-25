"""Tests for scripts/_tables.py, harness_experiments.py and finetune_compare.py (Task 13)."""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
GOLDEN = Path(__file__).parent / "fixtures" / "finetune_compare_output.md"


def _script(name: str):
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    return importlib.import_module(name)


def record(experiment, qid, repeat=0, *, outcome="ANALYSIS", answer_by="model", latency=10.0):
    return {
        "experiment": experiment,
        "question_id": qid,
        "repeat": repeat,
        "question": "q",
        "language": "en",
        "expected": {"scenarios": ["TREND"], "outcomes": ["ANALYSIS"]},
        "intent": {"scenario": "TREND", "ticker": "TOASO"},
        "outcome": outcome,
        "answer": "TOASO closed higher. [E1]",
        "answer_by": answer_by,
        "tool_calls": [
            {
                "seq": 1,
                "state": "LOAD_MARKET_DATA",
                "tool": "get_stock_history",
                "arguments": {},
                "allowed": True,
                "output": {"result_id": "r1"},
            }
        ],
        "trail": [{"state": "START", "status": "RAN", "detail": {}}],
        "evidence": [],
        "validation": [],
        "latency_s": latency,
        "error": None,
        "attempts": [],
    }


def write_run(root: Path, model: str, records: list[dict], name="eval-1") -> None:
    out = root / model / name
    out.mkdir(parents=True)
    with open(out / "records.jsonl", "w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")


def synthetic(root: Path, questions: Path) -> None:
    questions.write_text(
        "\n".join(
            json.dumps({"id": q, "category": c})
            for q, c in (("Q1", "trend"), ("Q2", "trend"), ("Q3", "trap"))
        ),
        encoding="utf-8",
    )
    for model, bad in (("tuned", "Q2"), ("control", "Q3")):
        recs = []
        for exp in ("D", "E"):
            for q in ("Q1", "Q2", "Q3"):
                for rep in (0, 1):
                    recs.append(
                        record(
                            exp,
                            q,
                            rep,
                            outcome="REFUSED_ADVICE" if q == bad else "ANALYSIS",
                            answer_by="fallback" if q == bad and rep == 0 else "model",
                            latency=5.0 + rep,
                        )
                    )
        write_run(root, model, recs)
        # a later directory replaces the same key
        write_run(root, model, [record("D", "Q1", 0, latency=99.0)], name="eval-2")


def test_finetune_compare_output_unchanged(tmp_path, capsys, monkeypatch):
    root, questions = tmp_path / "runs", tmp_path / "questions.jsonl"
    synthetic(root, questions)
    fc = _script("finetune_compare")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "finetune_compare.py",
            "--tuned",
            "tuned",
            "--control",
            "control",
            "--root",
            str(root),
            "--questions",
            str(questions),
            "--show",
            "Q2",
        ],
    )
    fc.main()
    out = capsys.readouterr().out
    assert out == GOLDEN.read_text(encoding="utf-8")


def summaries():
    he = _script("harness_experiments")
    result = {}
    for i, exp in enumerate("ABCDE"):
        recs = [record(exp, f"Q{j}", latency=10.0 + i) for j in range(3)]
        result[exp] = he.summarize_with_extras(
            recs, validator=exp in ("D", "E"), backtest=lambda r: None
        )
    return result


def test_rows_cover_the_eight_section_30_metrics():
    he = _script("harness_experiments")
    names = [n for n, _ in he.experiment_rows(summaries())]
    text = " | ".join(names).lower()
    for part in (
        "numeric hallucination, shown",
        "numeric hallucination, model",
        "wrong tool",
        "unsupported conclusion",
        "evidence completeness",
        "reproducib",
        "backtest accuracy",
        "tool calls",
        "latency",
        "rule violations",
        "explanation acceptance",
        "outcome match",
    ):
        assert part in text, part
    assert all(len(cells) == 5 for _, cells in he.experiment_rows(summaries()))


def test_acceptance_is_dash_without_a_validator():
    he = _script("harness_experiments")
    rows = dict(he.experiment_rows(summaries()))
    cells = rows["explanation acceptance"]
    assert cells[:3] == ["—", "—", "—"]
    assert cells[3] != "—" and cells[4] != "—"


def test_step_changes_are_consecutive():
    he = _script("harness_experiments")
    s = {e: {"latency_s_mean": v} for e, v in zip("ABCDE", (1.0, 3.0, 2.0, 2.0, 5.0), strict=True)}
    assert he.step_changes(s, "latency_s_mean") == [
        ("A", "B", 2.0),
        ("B", "C", -1.0),
        ("C", "D", 0.0),
        ("D", "E", 3.0),
    ]
    s["C"]["latency_s_mean"] = None  # a missing value gives no step
    assert [(a, b) for a, b, _ in he.step_changes(s, "latency_s_mean")] == [("A", "B"), ("D", "E")]


def test_worsened_lists_a_metric_that_gets_worse():
    he = _script("harness_experiments")
    s = {
        "A": {"latency_s_mean": 1.0, "outcome_match_rate": 0.5},
        "B": {"latency_s_mean": 2.0, "outcome_match_rate": 0.7},
    }
    got = he.worsened(s, higher_is_better={"latency_s_mean": False, "outcome_match_rate": True})
    assert got == ["latency_s_mean: A→B (1.000 → 2.000)"]


def test_backtest_accuracy_runs_only_when_wanted():
    he = _script("harness_experiments")
    recs = [record("A", "Q1")]
    s = he.summarize_with_extras(recs, validator=False, backtest=None)
    assert s["backtest_accuracy"] is None
    s = he.summarize_with_extras(
        recs, validator=False, backtest=lambda r: {"compared": 2, "matched": 1, "accuracy": 0.5}
    )
    assert s["backtest_accuracy"] == 0.5


@pytest.mark.parametrize("name", ["_tables", "harness_experiments"])
def test_scripts_import(name):
    _script(name)
