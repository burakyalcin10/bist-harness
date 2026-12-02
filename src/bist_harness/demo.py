"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The classroom demo (card EC-049, design spec sections 4.5 and 8.7): an interactive terminal
for questions the instructor asks live, offline.

For one question it shows, step by step: the intent, every state of the machine and the tool
calls made in it (``[ok]``, ``[refused]``), the quality gate and its warnings, the evidence
(``E1 [committed]`` / ``E2 [observed]``), the labels the validator allowed, its problems, the
result label and the answer. Then it asks for a human review (ACCEPT, MODIFY or REJECT with a
reason), prints the decision-log fields and replays the analysis (``MATCH`` or ``MISMATCH``).

The model endpoint comes from the environment (``BIST_LLM_BASE_URL`` and friends, as the
harness reads it); the demo makes no other outbound call and writes no address anywhere.

Usage::

    uv run python -m bist_harness.demo                       # free questions, one per line
    uv run python -m bist_harness.demo --script              # the prepared question list
    uv run python -m bist_harness.demo --facts               # the recorded project facts
    uv run python -m bist_harness.demo --replay data/demo/prova-2.jsonl [--id A-05]
    uv run python -m bist_harness.demo --constrained-tools --no-review --model TAG --today DATE

``--replay`` is render-only: it shows a recorded run step by step and computes nothing (the
backup when the model machine is down). ``--constrained-tools`` is passed to the harness
(K-101; off by default).
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from collections.abc import Callable
from datetime import date
from pathlib import Path

from bist_harness.config import REPO_ROOT, Settings
from bist_harness.eval import rehearsal, run_eval
from bist_harness.harness import machine, replay, review, session
from bist_harness.harness import trace as harness_trace
from bist_harness.harness.evidence import build_evidence
from bist_harness.harness.gate import quality_gate
from bist_harness.llm.client import OllamaClient
from bist_harness.storage import db

SCRIPT = REPO_ROOT / "data" / "demo" / "script.jsonl"
BACKUP = REPO_ROOT / "data" / "demo" / "prova-2.jsonl"

# (title, file, section heading): every figure of --facts is read from these documents.
FACTS: tuple[tuple[str, str, str], ...] = (
    (
        "Base model and why",
        "docs/results/2026-11-18-base-model-selection.md",
        "### Burak'ın kararı (18 Kasım 2026)",
    ),
    (
        "Fine-tuning data and example count",
        "docs/results/2026-11-18-finetune-data.md",
        "## Kayıt sayıları",
    ),
    ("Training method and settings", "docs/finetune.md", "### Eğitim (`finetune/train.py`)"),
    (
        "Base vs fine-tuned",
        "docs/results/2026-11-20-finetune-comparison.md",
        "### Deney D",
    ),
    ("Known limitations", "docs/results/2026-11-25-rehearsal.md", "## Sınırlamalar"),
)
QUIT_WORDS = ("q", "exit", "çık", "çik", "cik")  # "ÇIK".lower() is "çik"
RECORDED = "(recorded run, not live)"
MAX_ARG = 48
MAX_REASON = 160


# --- facts -----------------------------------------------------------------------------------
def _level(line: str) -> int:
    """The heading level of a markdown line (``0`` if it is not a heading)."""
    hashes = len(line) - len(line.lstrip("#"))
    return hashes if 0 < hashes <= 6 and line[hashes : hashes + 1] == " " else 0


def section_text(path: Path, heading: str) -> str:
    """The section that starts at ``heading`` (a line, ``#`` marks included), up to the next
    heading of the same or a higher level; code fences are skipped. ``KeyError`` if absent."""
    wanted = heading.strip()
    level = _level(wanted)
    found: list[str] = []
    inside = False
    fenced = False
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        stripped = line.strip()
        if not inside:
            if not fenced and stripped == wanted:
                inside = True
                found.append(line)
            continue
        if not fenced and _level(line) and _level(line) <= level:
            break
        found.append(line)
    if not inside:
        raise KeyError(f"{heading!r} not found in {Path(path).name}")
    return "\n".join(found).strip()


def facts_text(root: Path = REPO_ROOT) -> str:
    """The recorded project facts: each section of ``FACTS`` under its title and source."""
    blocks = []
    for title, name, heading in FACTS:
        body = section_text(Path(root) / name, heading)
        blocks.append(f"=== {title} ===\n(source: {name})\n\n{body}")
    return "\n\n".join(blocks)


# --- rendering -------------------------------------------------------------------------------
def _short(value: object) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= MAX_ARG else text[: MAX_ARG - 3] + "..."


def _call_line(call: dict) -> str:
    arguments = ", ".join(f"{k}={_short(v)}" for k, v in (call.get("arguments") or {}).items())
    output = call.get("output")
    error = output.get("error") if isinstance(output, dict) else None
    if not call.get("allowed", True):
        code = error.get("code") if isinstance(error, dict) else None
        message = error.get("message") if isinstance(error, dict) else None
        reason = ": ".join(str(x) for x in (code, message) if x) or "refused"
        return f"    [refused] {call['tool']}: {reason[:MAX_REASON]}"
    if error:
        code = error.get("code") if isinstance(error, dict) else error
        return f"    [error] {call['tool']}({arguments}) -> {code}"
    result_id = output.get("result_id") if isinstance(output, dict) else None
    return f"    [ok] {call['tool']}({arguments}) -> {result_id}"


def _lines(view: dict) -> list[str]:
    lines = [f"Question: {view['question']}"]
    intent = view.get("intent") or {}
    if intent:
        period = f"{intent.get('start') or '-'} .. {intent.get('end') or '-'}"
        lines.append(
            f"Intent: scenario={intent.get('scenario')} ticker={intent.get('ticker')} "
            f"sector={intent.get('sector')} period={period} language={intent.get('language')}"
        )
    lines.append("States:")
    for state in view["trail"]:
        lines.append(f"  {state['state']} {state['status']}")
        lines += [_call_line(c) for c in view["calls"] if c["state"] == state["state"]]
    gate = view.get("gate_status")
    lines.append(f"Quality gate: {gate}" if gate else "Quality gate: not run")
    lines += [f"  warning: {w}" for w in view.get("gate_warnings") or ()]
    lines += [f"  hard block: {b}" for b in view.get("gate_blocks") or ()]
    lines.append("Evidence:" if view["evidence"] else "Evidence: none")
    for item in view["evidence"]:
        mark = "committed" if item["committed"] else "observed"
        lines.append(f"  {item['label']} [{mark}] {item['sentence']}")
    explanation = next(
        (s["detail"] for s in view["trail"] if s["state"] == "GENERATE_EXPLANATION"), {}
    )
    if "eligible" in explanation:
        lines.append(f"Labels eligible: {', '.join(explanation['eligible']) or 'none'}")
        problems = explanation.get("problems") or []
        lines.append("Validator problems: " + ("; ".join(map(str, problems)) or "none"))
        if explanation.get("fallback"):
            lines.append("Validator fallback: the harness wrote the answer")
    lines.append(f"Result: {view['outcome']}")
    lines.append("Answer:")
    lines += [f"  {text}" for text in str(view["answer"] or "(none)").splitlines()]
    return lines


def render(analysis: session.Analysis) -> list[str]:
    """One analysis, step by step (ASCII markers; the answer keeps its own language)."""
    intent = analysis.intent or {}
    language = intent.get("language") if intent.get("language") in ("tr", "en") else "en"
    ran = any(r.state == "RISK_GATE" and r.status == "RAN" for r in analysis.trail)
    evidence = build_evidence(analysis, language=language) if ran else []
    warnings: tuple[str, ...] = ()
    blocks: tuple[str, ...] = ()
    if ran:
        try:
            result = quality_gate(analysis, evidence)
            warnings, blocks = result.warnings, result.hard_blocks
        except Exception:  # the status stays; the warnings are only an extra
            pass
    return _lines(
        {
            "question": analysis.question,
            "intent": intent,
            "trail": [
                {"state": r.state, "status": r.status, "detail": r.detail} for r in analysis.trail
            ],
            "calls": [
                {
                    "state": c.state,
                    "tool": c.tool,
                    "arguments": c.arguments,
                    "output": c.output,
                    "allowed": c.allowed,
                }
                for c in analysis.tool_calls
            ],
            "gate_status": analysis.gate_status if ran else None,
            "gate_warnings": warnings,
            "gate_blocks": blocks,
            "evidence": [
                {"label": e.label, "committed": e.committed, "sentence": e.sentence}
                for e in evidence
            ],
            "outcome": analysis.outcome,
            "answer": analysis.answer,
        }
    )


def render_record(record: dict) -> list[str]:
    """A recorded run (the ``run_eval.make_record`` shape) in the same layout."""
    trail = record.get("trail") or []
    gate = next(
        (s["detail"].get("status") for s in trail if s["state"] == "RISK_GATE" and s["detail"]),
        None,
    )
    view = {
        "question": record["question"],
        "intent": record.get("intent"),
        "trail": trail,
        "calls": record.get("tool_calls") or [],
        "gate_status": gate,
        "evidence": record.get("evidence") or [],
        "outcome": record.get("outcome") or record.get("error"),
        "answer": record.get("answer"),
    }
    return [RECORDED, *_lines(view)]


# --- running one question --------------------------------------------------------------------
# The live surfaces (CLI, UI, the demo prompt) run the plan-first path (design 2026-12-02 §8);
# ``BIST_PLANNED_PATH=0`` keeps the legacy path (the test suite's scripted CLI and UI runs).
PLANNED_PATH_ENV = "BIST_PLANNED_PATH"


def live_planned() -> bool:
    return os.environ.get(PLANNED_PATH_ENV, "1") != "0"


def run_question(
    question: str,
    *,
    client,
    conn: sqlite3.Connection,
    call_tool: Callable[[str, dict], dict],
    today: str,
    constrained_tools: bool = False,
    observer: Callable[[str, object], None] | None = None,
    trace: bool = True,
    surface: str | None = None,
    planned: bool = False,
) -> session.Analysis:
    """Run one question through the harness; the analysis is saved in ``conn``.

    ``planned`` (the live CLI, UI and demo prompt pass it, design 2026-12-02 §8) runs the
    plan-first path; ``constrained_tools`` keeps the legacy path (its schema fixes the
    intent's single period and ticker and cannot express a plan).

    With ``trace`` (default) the client and the observer are wrapped so a trace row (exact
    messages, parameters, timestamps) is stored next to the analysis; prompts and decisions
    are untouched. ``trace_export.export_analysis(conn, analysis.analysis_id)`` reads it back.
    """
    recorder = None
    if trace and conn is not None:
        recorder = harness_trace.TraceRecorder(surface=surface)
        client = harness_trace.TracingClient(client, recorder)
        observer = recorder.chain(observer)
    analysis = machine.run_analysis(
        question,
        client,
        call_tool=call_tool,
        today=today,
        conn=conn,
        constrained_tools=constrained_tools,
        observer=observer,
        planned=planned and not constrained_tools,
    )
    if recorder is not None:
        recorder.save(analysis.analysis_id, conn)
    return analysis


def review_step(
    analysis_id: str,
    conn: sqlite3.Connection,
    *,
    read: Callable[[], str] = input,
    write: Callable[[str], None] = print,
) -> str | None:
    """Ask for ACCEPT, MODIFY or REJECT and a reason; an empty answer skips (``None``)."""
    options = "|".join(review.VERDICTS)

    def ask() -> str:
        try:
            return read().strip()
        except EOFError:  # no more input (piped or closed stdin): skip the review
            return ""

    while True:
        write(f"Human review ({options}, empty to skip):")
        verdict = ask().upper()
        if not verdict:
            return None
        if verdict not in review.VERDICTS:
            write(f"error: {verdict!r} is not one of {options}")
            continue
        break
    while True:
        write("Reason:")
        try:
            reason = read().strip()
        except EOFError:  # no more input: skip the review
            return None
        if not reason:
            write("error: a reason is required")
            continue
        review.record_review(analysis_id, verdict, reason, conn)
        return verdict


LOG_FIELDS = (
    "gate_status",
    "agent_result",
    "committed_evidence_set",
    "human_review_result",
    "human_review_reason",
    "market_data_snapshot",
)


def log_lines(analysis_id: str, conn: sqlite3.Connection) -> list[str]:
    """The decision-log fields the demo shows, one ``name: value`` line each."""
    log = review.decision_log(session.load(analysis_id, conn), conn)
    lines = []
    for name in LOG_FIELDS:
        value = log[name]
        shown = ", ".join(map(str, value)) if isinstance(value, list) else str(value)
        lines.append(f"{name}: {shown}")
    return lines


def replay_step(analysis_id: str, conn: sqlite3.Connection) -> str:
    """Replay the saved analysis (allowed calls only, no model) and format the result."""
    return replay.format_result(replay.replay(session.load(analysis_id, conn)))


# --- the command line ------------------------------------------------------------------------
def _ask(
    text: str,
    *,
    client,
    conn: sqlite3.Connection,
    today: str,
    constrained_tools: bool,
    reviewing: bool,
    read: Callable[[], str],
    write: Callable[[str], None],
) -> bool:
    """Run one question and show it. Returns True when the model server was unreachable."""
    started = time.perf_counter()
    write("working (about 20 s; the steps are shown when the answer is ready)...")
    try:
        analysis = run_question(
            text,
            client=client,
            conn=conn,
            call_tool=run_eval._server_call_tool,
            today=today,
            constrained_tools=constrained_tools,
            planned=live_planned(),
        )
        for line in render(analysis):
            write(line)
        write(f"(took {time.perf_counter() - started:.1f} s)")
        if analysis.outcome == machine.MODEL_UNAVAILABLE:
            write(
                f"{machine.MODEL_UNAVAILABLE}: the model server could not be reached. "
                "Show a recorded run instead: "
                "python -m bist_harness.demo --replay data/demo/prova-2.jsonl"
            )
            return True
        if reviewing:
            review_step(analysis.analysis_id, conn, read=read, write=write)
        for line in log_lines(analysis.analysis_id, conn):
            write(line)
        write(replay_step(analysis.analysis_id, conn))
    except Exception as exc:  # a bug must not end a live demo
        failure = machine._failure(exc)
        write(f"error: {failure['error']}: {failure['message']}")
    return False


def _make_client(model: str | None):
    settings = Settings.from_env()  # the endpoint comes from the environment only
    return OllamaClient(
        settings.llm_base_url, model or settings.llm_model, timeout_s=300.0, api=settings.llm_api
    )


def _show_replay(path: Path, wanted: str | None, write: Callable[[str], None]) -> int:
    try:
        text = path.read_text(encoding="utf-8")
        records = [json.loads(line) for line in text.splitlines() if line.strip()]
    except OSError:
        write(f"error: cannot read the recorded runs at {path}")
        return 1
    except ValueError:
        write(f"error: {path} is not a JSONL file of recorded runs")
        return 1
    if wanted is not None:
        records = [
            r
            for r in records
            if isinstance(r, dict) and wanted in (r.get("rehearsal_id"), r.get("question_id"))
        ]
        if not records:
            write(f"error: no recorded run with id {wanted} in {path}")
            return 1
    failed = 0
    for number, record in enumerate(records, 1):
        try:
            lines = render_record(record)
        except (KeyError, TypeError, AttributeError, ValueError) as exc:
            name = record.get("rehearsal_id") if isinstance(record, dict) else None
            label = f" ({name})" if name else ""
            write(f"error: record {number}{label} cannot be shown: {type(exc).__name__} {exc}")
            failed += 1
            continue
        if number > 1:
            write("")
        for line in lines:
            write(line)
    return 1 if failed else 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m bist_harness.demo", description="Classroom demo of the BIST harness."
    )
    parser.add_argument("--script", action="store_true", help="ask the prepared questions")
    parser.add_argument("--facts", action="store_true", help="print the recorded project facts")
    parser.add_argument("--replay", type=Path, metavar="PATH", help="show recorded runs, no model")
    parser.add_argument("--id", help="with --replay: only the run with this id")
    parser.add_argument("--constrained-tools", action="store_true", help="K-101 (default off)")
    parser.add_argument("--model", help="model tag (default: BIST_LLM_MODEL)")
    parser.add_argument("--no-review", action="store_true", help="skip the human review step")
    parser.add_argument("--today", default=None, help="reference date YYYY-MM-DD (default: today)")
    return parser


def main(
    argv: list[str] | None = None,
    *,
    client=None,
    read: Callable[[], str] = input,
    write: Callable[[str], None] = print,
) -> int:
    # Windows pipes (Git Bash) give the locale codec (cp1254): typed Turkish letters would
    # arrive as mojibake and "çık" would not quit. Read UTF-8, and flush every line so the
    # steps appear as they are written.
    for stream, options in (
        (sys.stdin, {"encoding": "utf-8", "errors": "replace"}),
        (sys.stdout, {"encoding": "utf-8", "line_buffering": True}),
    ):
        try:
            stream.reconfigure(**options)  # type: ignore[union-attr]
        except (AttributeError, ValueError, OSError):  # a captured or redirected stream
            pass
    args = _parser().parse_args(argv)
    try:
        if args.facts:
            write(facts_text())
            return 0
        if args.replay is not None:
            return _show_replay(args.replay, args.id, write)
        if client is None:
            try:
                client = _make_client(args.model)
            except (ValueError, machine.LLMUnavailableError) as exc:
                write(f"error: {exc}")
                return 1
        today = args.today or date.today().isoformat()
        conn = db.connect(session._store_path())
        ask = dict(
            client=client,
            conn=conn,
            today=today,
            constrained_tools=args.constrained_tools,
            reviewing=not args.no_review,
            read=read,
            write=write,
        )
        try:
            if args.script:
                rows = rehearsal.load_rehearsal(SCRIPT)
                for number, row in enumerate(rows, 1):
                    write(f"--- [{number}/{len(rows)}] {row['id']} ({row.get('category')}) ---")
                    write(f"Asking: {row['question']}")
                    if _ask(row["question"], **ask):
                        write("The script stops here: the model server is unreachable.")
                        return 0
                return 0
            while True:
                write("Question (q to quit):")
                try:
                    text = read().strip()
                except EOFError:
                    return 0
                if text.lower() in QUIT_WORDS:
                    return 0
                if text:
                    _ask(text, **ask)
        finally:
            conn.close()
    except KeyboardInterrupt:
        write("stopped")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
