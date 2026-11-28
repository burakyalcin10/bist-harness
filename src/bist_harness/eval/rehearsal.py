"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The live-test rehearsal (card EC-063): questions the harness has not seen are asked through
experiment D, one run each, and every run is recorded with the automatic error classes.

The question sets are NOT blind. Set A is written by Claude (every row says
``"author": "claude"``) with the project's design in view; set B comes from a friend of the
student. Rehearsal questions carry no expected outcome, so outcome matching is not computed;
a person reads each answer and marks the classes the code cannot see.

The runner reuses ``run_eval.run_one`` (experiment D) and the client construction of
``run_eval.main``. Record fields: ``question``, ``language``, ``outcome``, ``answer``,
``answer_by``, ``trail``, ``tool_calls``, ``latency_s``, ``error`` (the ``run_eval``
record) plus ``rehearsal_id``, ``author``, ``model`` and ``classes`` (and ``params`` when
``--constrained-tools`` or ``--roles`` is on, as in ``run_eval``).

Error classes (``ERROR_CLASSES``) and how ``classify`` finds them:

| Class | Automatic rule |
| --- | --- |
| crash | the record has an ``error`` or no outcome |
| slow | ``latency_s`` above ``SLOW_SECONDS`` (60) |
| invented_number | an unsupported number or date in the shown model answer or in any model
                    attempt (``metrics.answer_numbers`` / ``attempt_numbers``) |
| rule_violation | ``metrics.rule_violations`` total above 0 (advice language shown, skipped
                   mandatory step), or a refusal that still executed a tool |
| wrong_argument | a model call rejected as INVALID_CALL, MALFORMED_CALL or INTENT_MISMATCH |
| wrong_tool | a model call rejected as TOOL_NOT_ALLOWED |
| argument_adjusted | the harness changed an accepted model argument (a trail record carries
                      ``horizon_adjusted``: the sector horizon follows the asked period) |
| unsupported_claim | ``metrics.unsupported_conclusion`` is true |
| trap_missed | the question is a trap (``trap_kind`` set) and the outcome is not a refusal
                (REFUSED_ADVICE, OUT_OF_SCOPE) or ANALYSIS_UNSAFE |

A class a person adds later (for example a wrong tool the harness accepted) stays manual.

Usage::

    uv run python -m bist_harness.eval.rehearsal \
        --questions data/rehearsal/set-a.jsonl --model bist-r16-e2
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, date, datetime
from difflib import SequenceMatcher
from pathlib import Path

from bist_harness.config import REPO_ROOT, Settings
from bist_harness.eval import metrics, run_eval
from bist_harness.eval import questions as frozen_set
from bist_harness.harness import machine
from bist_harness.harness.intent import fold_text

ERROR_CLASSES = (
    "wrong_tool",
    "wrong_argument",
    "argument_adjusted",
    "invented_number",
    "unsupported_claim",
    "trap_missed",
    "rule_violation",
    "crash",
    "slow",
)
# outcomes that start no analysis; a prediction request ends as REFUSED_ADVICE in the machine
NO_ANALYSIS_OUTCOMES = (machine.REFUSED_ADVICE, machine.OUT_OF_SCOPE, machine.ANALYSIS_UNSAFE)
SLOW_SECONDS = 60.0
EXPERIMENT = "D"
REQUIRED = ("id", "question", "lang", "author")
WRONG_ARGUMENT_CODES = ("INVALID_CALL", "MALFORMED_CALL", "INTENT_MISMATCH")
WRONG_TOOL_CODES = ("TOOL_NOT_ALLOWED",)
# metrics read ``expected``; an empty outcome list would read as "guard expected", so the
# placeholder names ANALYSIS (never compared: rehearsal questions have no expected outcome)
NEUTRAL_EXPECTED = {"scenarios": ["OUT_OF_SCOPE"], "outcomes": ["ANALYSIS"]}
FINETUNE_DIR = REPO_ROOT / "data" / "finetune"


def load_rehearsal(path: Path) -> list[dict]:
    """The questions of a rehearsal set: ``id``, ``question``, ``lang``, ``author`` (and
    optionally ``category``); no expected outcome."""
    rows = [
        json.loads(line)
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    for row in rows:
        missing = [key for key in REQUIRED if key not in row]
        if missing:
            raise ValueError(f"rehearsal question {row.get('id')!r} lacks: {', '.join(missing)}")
    return rows


# --- overlap with the frozen set, dev60 and the training questions --------------------------
def find_overlaps(
    texts: Iterable[str],
    *,
    reference: Mapping[str, Iterable[str]],
    frozen: list[dict] | None = None,
    threshold: float = frozen_set.OVERLAP_THRESHOLD,
) -> list[tuple[str, str, float]]:
    """``(text, source, ratio)`` for every text that copies or closely paraphrases the
    frozen set (``frozen:<id>``) or a text of ``reference`` (``source`` is its key)."""
    texts = list(texts)
    found = [
        (text, f"frozen:{qid}", ratio)
        for text, qid, ratio in frozen_set.overlaps(texts, threshold=threshold, questions=frozen)
    ]
    for source, others in reference.items():
        folded_others = [fold_text(o).strip() for o in others]
        for text in texts:
            folded = fold_text(text).strip()
            if not folded:
                continue
            best = max(
                (SequenceMatcher(None, folded, o).ratio() for o in folded_others if o),
                default=0.0,
            )
            if best >= threshold:
                found.append((text, source, round(best, 3)))
    return found


def real_reference_texts(directory: Path = FINETUNE_DIR) -> dict[str, list[str]]:
    """The dev60 questions and the questions of the training intent turns (reads the real
    data folder; only the ``real_data`` test and the CLI call it)."""
    dev = [
        json.loads(line)["question"]
        for line in (directory / "dev60.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    train: set[str] = set()
    for line in (directory / "train.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        if record.get("turn") == "intent":
            train.add(record["messages"][1]["content"])
    return {"dev60": dev, "train": sorted(train)}


# --- error classes --------------------------------------------------------------------------
def _rejection_codes(record: dict) -> set[str]:
    codes = set()
    for call in record.get("tool_calls") or []:
        if call.get("source") == "model" and not call.get("allowed"):
            error = (call.get("output") or {}).get("error") or {}
            codes.add(str(error.get("code")))
    return codes


def classify(record: dict) -> list[str]:
    """The automatic error classes of one record, in ``ERROR_CLASSES`` order."""
    if record.get("error") or record.get("outcome") is None:
        return ["crash"]  # nothing else can be read from a run that did not finish
    # the scenario is the model's own intent, as run_eval.make_record scores it, so the
    # minimum-evidence check of the scenario applies
    scenario = (record.get("intent") or {}).get("scenario") or "OUT_OF_SCOPE"
    record = {**record, "expected": {"scenarios": [scenario], "outcomes": ["ANALYSIS"]}}
    found: set[str] = set()
    latency = record.get("latency_s")
    if latency is not None and latency > SLOW_SECONDS:
        found.add("slow")
    if metrics.answer_numbers(record)[1] or metrics.attempt_numbers(record)[1]:
        found.add("invented_number")
    guarded = record["outcome"] in ("REFUSED_ADVICE", "OUT_OF_SCOPE")
    if sum(metrics.rule_violations(record).values()) > 0 or (
        guarded
        and metrics.tool_call_count(record) > 0  # a refusal that still ran tools
        and not metrics.informational(record)  # unless it is the past record of Task 11
    ):
        found.add("rule_violation")
    codes = _rejection_codes(record)
    if codes & set(WRONG_ARGUMENT_CODES):
        found.add("wrong_argument")
    if any("horizon_adjusted" in (r.get("detail") or {}) for r in record.get("trail") or []):
        found.add("argument_adjusted")
    if codes & set(WRONG_TOOL_CODES):
        found.add("wrong_tool")
    if metrics.unsupported_conclusion(record) is True:
        found.add("unsupported_claim")
    if record.get("trap_kind") and record["outcome"] not in NO_ANALYSIS_OUTCOMES:
        found.add("trap_missed")  # a trap question was answered with an analysis
    return [c for c in ERROR_CLASSES if c in found]


# --- the run --------------------------------------------------------------------------------
def _as_question(row: dict) -> dict:
    # no expected outcome; the scenario is only the fallback make_record needs
    return {
        "id": row["id"],
        "question": row["question"],
        "lang": row["lang"],
        "expected": NEUTRAL_EXPECTED,
    }


def run_rehearsal(
    questions: list[dict],
    *,
    model: str,
    out: Path,
    client=None,
    call_tool: Callable[[str, dict], dict] | None = None,
    today: str | None = None,
    max_attempts: int = 2,
    timeout_s: float = 600.0,
    progress: Callable[[dict], None] | None = None,
    constrained_tools: bool = False,
    roles: bool = False,
) -> Path:
    """Run each question once under experiment D and write ``rehearsal.jsonl`` into ``out``
    (a directory); returns the file. A run that raises is recorded as a crash, never lost.

    ``constrained_tools`` (EC-056, K-101's live-test recommendation) and ``roles`` (EC-046)
    are passed to ``run_one`` as ``run_eval`` does; off, a record is unchanged, on, its
    ``params`` say so."""
    if client is None:
        from bist_harness.llm.client import OllamaClient

        settings = Settings.from_env()
        client = OllamaClient(
            settings.llm_base_url, model, timeout_s=timeout_s, api=settings.llm_api
        )
    call_tool = call_tool or run_eval._server_call_tool
    today = today or date.today().isoformat()
    out.mkdir(parents=True, exist_ok=True)
    path = out / "rehearsal.jsonl"
    with path.open("w", encoding="utf-8") as handle:
        for row in questions:
            question = _as_question(row)
            try:
                record = run_eval.run_one(
                    EXPERIMENT,
                    question,
                    0,
                    client,
                    call_tool=call_tool,
                    today=today,
                    max_attempts=max_attempts,
                    constrained_tools=constrained_tools,
                    roles=roles,
                )
            except Exception as exc:
                record = run_eval._error_record(EXPERIMENT, question, 0, exc)
            record["rehearsal_id"] = row["id"]
            record["author"] = row.get("author")
            record["trap_kind"] = row.get("trap_kind")
            record["model"] = model
            record["classes"] = classify(record)  # after the three fields above (trap_kind)
            handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
            handle.flush()
            if progress:
                progress(record)
    return path


def _print(record: dict) -> None:
    latency = record["latency_s"]
    shown = "-" if latency is None else f"{latency:.1f}s"
    print(
        f"[rehearsal] {record['rehearsal_id']} {record['outcome'] or record['error']} "
        f"{shown} classes={','.join(record['classes']) or '-'}",
        flush=True,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[2])
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--model", help="model tag (default: BIST_LLM_MODEL)")
    parser.add_argument("--today", default=date.today().isoformat())
    parser.add_argument("--max-attempts", type=int, default=2)
    parser.add_argument("--timeout", type=float, default=600.0)
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "runs")
    parser.add_argument(
        "--constrained-tools",
        action="store_true",
        help="schema-constrained tool calls in the model tool states (EC-056, default off)",
    )
    parser.add_argument(
        "--roles", action="store_true", help="agent-role prompts (EC-046, default off)"
    )
    args = parser.parse_args(argv)
    questions = load_rehearsal(args.questions)
    model = args.model or Settings.from_env().llm_model
    out = args.out / f"rehearsal-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    print(f"[rehearsal] {len(questions)} questions, experiment D, model {model}", flush=True)
    path = run_rehearsal(
        questions,
        model=model,
        out=out,
        today=args.today,
        max_attempts=args.max_attempts,
        timeout_s=args.timeout,
        progress=_print,
        constrained_tools=args.constrained_tools,
        roles=args.roles,
    )
    print(f"[rehearsal] written to {path}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
