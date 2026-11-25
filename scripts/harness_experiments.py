"""Sprint 6 tables: the harness experiments A-E side by side (card EC-062, design 4.1).

A to C come from ``runs/harness-experiments/<model>/eval-*/records.jsonl``, D and E from
``runs/finetune-comparison/<model>/eval-*/records.jsonl``. For each model the script prints one
table with the eight metrics of section 30 (numeric hallucination at the shown and the model
level, wrong tool calls, unsupported conclusions, evidence completeness, reproducibility,
backtest accuracy, tool-call count, latency) plus rule violations, explanation acceptance
(``—`` for A to C, which have no validator) and outcome match; then the step differences
A to B, B to C, C to D and D to E, and the metrics that got worse in a step.

    uv run python scripts/harness_experiments.py --models bist-r16-e2,bist-base-9b

Numbers are recomputed from the records with ``eval/metrics.py``. Backtest accuracy re-runs each
executed ``run_backtest`` call through the local tools (no model); ``--no-backtest-accuracy``
skips it.
"""

from __future__ import annotations

import argparse
import glob
import sys
from pathlib import Path

from _tables import acceptance, load, num, pct

from bist_harness.eval.metrics import backtest_check, summarize_experiment

EXPERIMENTS = ("A", "B", "C", "D", "E")
VALIDATED = ("D", "E")  # the experiments with the real gate and the explanation validator
HARNESS_ROOT = Path("runs/harness-experiments")
FINETUNE_ROOT = Path("runs/finetune-comparison")

# metric key -> higher is better (used by worsened)
HIGHER_IS_BETTER = {
    "numeric_hallucination_rate": False,
    "model_numeric_hallucination_rate": False,
    "wrong_tool_call_rate": False,
    "unsupported_conclusion_rate": False,
    "evidence_completeness": True,
    "reproducibility_rate": True,
    "backtest_accuracy": True,
    "tool_calls_mean": False,
    "latency_s_mean": False,
    "rule_violations_total": False,
    "acceptance_rate": True,
    "outcome_match_rate": True,
}


def summarize_with_extras(records: list[dict], *, validator: bool, backtest) -> dict:
    """``summarize_experiment`` plus the values that need more than the summary: explanation
    acceptance (only with a validator) and backtest accuracy (``backtest(records)`` returns the
    ``backtest_check`` dict; ``None`` skips it)."""
    s = summarize_experiment(records)
    s["rule_violations_total"] = s["rule_violations"]["total"]
    if validator:
        by_model, offered = acceptance(records)
        s["acceptance"] = (by_model, offered)
        s["acceptance_rate"] = by_model / offered if offered else None
    else:
        s["acceptance"] = None
        s["acceptance_rate"] = None
    check = backtest(records) if backtest else None
    s["backtest_accuracy"] = check["accuracy"] if check else None
    s["backtest_compared"] = check["compared"] if check else None
    return s


def _cell(summaries: dict[str, dict], exp: str, render) -> str:
    s = summaries.get(exp)
    if s is None:
        return "—"
    try:
        return render(s)
    except (KeyError, TypeError):
        return "—"


def _ratio(num_key: str, den_key: str, rate_key: str):
    return lambda s: f"{s[num_key]} / {s[den_key]} ({num(s[rate_key])})"


def _latency(s: dict) -> str:
    return " / ".join(
        "—" if s[k] is None else f"{s[k]:.1f}"
        for k in ("latency_s_median", "latency_s_mean", "latency_s_max")
    )


def _backtest(s: dict) -> str:
    if s.get("backtest_accuracy") is None:
        return "—"
    return f"{num(s['backtest_accuracy'])} ({s['backtest_compared']} calls)"


ROWS = [
    ("records", lambda s: str(s["records"])),
    (
        "numeric hallucination, shown answer (unsupported / written)",
        _ratio("numbers_unsupported", "numbers_written", "numeric_hallucination_rate"),
    ),
    (
        "numeric hallucination, model level (every attempt)",
        _ratio(
            "model_numbers_unsupported",
            "model_numbers_written",
            "model_numeric_hallucination_rate",
        ),
    ),
    (
        "wrong tool calls (rejected / proposed)",
        _ratio("rejected_calls", "proposed_calls", "wrong_tool_call_rate"),
    ),
    (
        "unsupported conclusions (without evidence / conclusions)",
        _ratio("unsupported_conclusions", "conclusions", "unsupported_conclusion_rate"),
    ),
    ("evidence completeness", lambda s: num(s["evidence_completeness"])),
    (
        "reproducibility (same / repeated questions)",
        _ratio("reproducible_questions", "repeated_questions", "reproducibility_rate"),
    ),
    ("backtest accuracy", _backtest),
    (
        "tool calls (total / mean per question)",
        lambda s: f"{s['tool_calls_total']} / {num(s['tool_calls_mean'])}",
    ),
    ("latency median / mean / max (s)", _latency),
    ("rule violations", lambda s: str(s["rule_violations_total"])),
    (
        "explanation acceptance",
        lambda s: "—" if s["acceptance"] is None else pct(*s["acceptance"]),
    ),
    ("outcome match", lambda s: num(s["outcome_match_rate"])),
]


def experiment_rows(summaries: dict[str, dict]) -> list[tuple[str, list[str]]]:
    """One row per metric, one cell per experiment A to E (``—`` where it is not defined)."""
    return [(name, [_cell(summaries, exp, render) for exp in EXPERIMENTS]) for name, render in ROWS]


def step_changes(summaries: dict[str, dict], metric: str) -> list[tuple[str, str, float]]:
    """The change of ``metric`` over A to B, B to C, C to D and D to E (a step with a missing
    value on either side is left out)."""
    steps = []
    for first, second in zip(EXPERIMENTS, EXPERIMENTS[1:], strict=False):
        a = (summaries.get(first) or {}).get(metric)
        b = (summaries.get(second) or {}).get(metric)
        if isinstance(a, int | float) and isinstance(b, int | float):
            steps.append((first, second, b - a))
    return steps


def worsened(summaries: dict[str, dict], *, higher_is_better: dict[str, bool]) -> list[str]:
    """Metrics that got worse in a step, as ``metric: A→B (before → after)``."""
    out = []
    for metric, higher in higher_is_better.items():
        for first, second, delta in step_changes(summaries, metric):
            if (delta < 0) if higher else (delta > 0):
                before = summaries[first][metric]
                after = summaries[second][metric]
                out.append(f"{metric}: {first}→{second} ({before:.3f} → {after:.3f})")
    return out


def load_model(model: str, harness_root: Path, finetune_root: Path) -> dict[str, list[dict]]:
    """Records of one model by experiment letter; a root without the model is skipped."""
    by_exp: dict[str, list[dict]] = {}
    for root in (harness_root, finetune_root):
        if not glob.glob(str(root / model / "eval-*")):
            continue
        for r in load(root, model):
            by_exp.setdefault(r["experiment"], []).append(r)
    if not by_exp:
        raise SystemExit(f"no records for {model}")
    return by_exp


def print_model(model: str, by_exp: dict[str, list[dict]], backtest) -> None:
    summaries = {
        exp: summarize_with_extras(by_exp[exp], validator=exp in VALIDATED, backtest=backtest)
        for exp in EXPERIMENTS
        if exp in by_exp
    }
    print(f"\n### `{model}`\n")
    print("| Metric | " + " | ".join(EXPERIMENTS) + " |")
    print("| --- |" + " --- |" * len(EXPERIMENTS))
    for name, cells in experiment_rows(summaries):
        print(f"| {name} | " + " | ".join(cells) + " |")
    print("\n#### Step differences\n")
    print("| Metric | A→B | B→C | C→D | D→E |")
    print("| --- | --- | --- | --- | --- |")
    for metric in HIGHER_IS_BETTER:
        steps = {(a, b): d for a, b, d in step_changes(summaries, metric)}
        cells = [
            f"{steps[(a, b)]:+.3f}" if (a, b) in steps else "—"
            for a, b in zip(EXPERIMENTS, EXPERIMENTS[1:], strict=False)
        ]
        print(f"| {metric} | " + " | ".join(cells) + " |")
    bad = worsened(summaries, higher_is_better=HIGHER_IS_BETTER)
    print("\n#### Got worse in a step\n")
    print("\n".join(f"- {b}" for b in bad) if bad else "none")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--models", required=True, help="comma-separated model folder names")
    p.add_argument("--harness-root", type=Path, default=HARNESS_ROOT)
    p.add_argument("--finetune-root", type=Path, default=FINETUNE_ROOT)
    p.add_argument(
        "--no-backtest-accuracy",
        action="store_true",
        help="skip the post hoc re-run of the executed backtests",
    )
    args = p.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # the tables hold arrows and dashes
    backtest = None
    if not args.no_backtest_accuracy:
        from bist_harness.eval.run_eval import _server_call_tool

        def backtest(records):
            return backtest_check(records, _server_call_tool)

    for model in args.models.split(","):
        print_model(model, load_model(model, args.harness_root, args.finetune_root), backtest)


if __name__ == "__main__":
    main()
