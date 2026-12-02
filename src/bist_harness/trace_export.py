"""Export the full trace of an analysis as JSON (instructor requirement: every presented Q&A).

    uv run python -m bist_harness.trace_export --analysis AN-123 --out trace.json
    uv run python -m bist_harness.trace_export --all-since 2026-11-28T00:00:00 --out-dir traces/

Programmatic: ``export_analysis(conn, analysis_id) -> dict``. Every string is scrubbed of the
model endpoint address again at export. ``label`` is ``"descriptive demonstration"`` when the
analysis ``today`` is on or after 2025-01-01 (the pre-registered test period is closed), else
``None``; always ``None`` for an answer read from the pre-registered study file
(``machine.is_preregistered``), which is the registered result.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from bist_harness.harness import machine, model_card, session, trace
from bist_harness.harness.trace_tokens import token_summary
from bist_harness.storage import db

LABEL = "descriptive demonstration"
LABEL_FROM = "2025-01-01"


def informational_note(analysis) -> str:
    """What a research run is, with the SHA-256 of the study results file it read."""
    sha = None
    for call in analysis.tool_calls:
        if call.tool == "get_preregistered_strategy_results" and isinstance(call.output, dict):
            sha = call.output.get("sha256")
    file_part = (
        f"the strategy results file has SHA-256 {sha}"
        if sha
        else "the strategy results file was not read (no SHA-256)"
    )
    return (
        "The question asked for advice or a prediction; the harness refused it and ran a "
        "research run instead: the answer has six sections (historical performance, technical "
        "analysis, sector relative strength, fundamental changes, historical strategy results, "
        "macro and news) built from tool outputs, then an interpretation written by the model "
        "and checked. The strategy results are universe-wide (the whole study universe, not this "
        f"stock alone); {file_part}."
    )


def _study_answer_parts(analysis) -> dict[str, str]:
    """Who wrote each part of a pre-registered answer: with the model's checked text shown,
    the harness's opening line, the model's body, then the harness's frame (the items the
    model did not cite, the file notes, the universe-wide and stock lines and the
    disclaimer); otherwise the harness's sections and its no-interpretation line."""
    if machine.answer_by(analysis) == "harness+model":
        return {
            "opening": "harness",
            "body": "model",
            "not_covered": "harness",
            "notes": "harness",
            "closing": "harness",
        }
    return {"opening": "harness", "sections": "harness", "interpretation": "harness"}


def _stored_trace(conn: sqlite3.Connection, analysis_id: str) -> dict | None:
    try:
        row = conn.execute(
            "SELECT trace_json FROM traces WHERE analysis_id = ?", (analysis_id,)
        ).fetchone()
    except sqlite3.OperationalError as exc:
        if "no such table" not in str(exc):
            raise
        return None  # a read never creates the table
    if row is None:
        return None
    try:
        stored = json.loads(row[0])
    except RecursionError as exc:  # absurdly nested JSON
        raise ValueError("unreadable trace") from exc
    return stored if isinstance(stored, dict) else None


def _plan_of(analysis) -> dict:
    """``{"plan": ...}`` of a planned run (design 2026-12-02 §8), else nothing."""
    start = next((r for r in analysis.trail if r.state == "START"), None)
    plan = start.detail.get("plan") if start is not None else None
    return {"plan": plan} if plan else {}


def export_analysis(conn: sqlite3.Connection, analysis_id: str) -> dict:
    """The export dict for one stored analysis; ``KeyError`` if it is unknown or untraced."""
    analysis = session._read(analysis_id, conn)
    stored = _stored_trace(conn, analysis_id)
    if stored is None:
        raise KeyError(f"no trace stored for analysis: {analysis_id}")
    calls = stored.get("calls", [])
    events = stored.get("events", [])
    call_times = {e.get("seq"): e.get("t") for e in events if e.get("kind") == "call"}
    system_prompts: list[str] = []
    for call in calls:
        first = (call.get("messages") or [{}])[0]
        if first.get("role") == "system" and first.get("content") not in system_prompts:
            system_prompts.append(first["content"])
    explanation = conn.execute(
        "SELECT explanation FROM analyses WHERE analysis_id = ?", (analysis_id,)
    ).fetchone()[0]
    today = session_today(conn, analysis_id)
    model_arguments = _model_arguments(analysis)
    out = {
        "trace_version": trace.TRACE_VERSION,
        "surface": stored.get("surface"),
        "analysis_id": analysis.analysis_id,
        "question": analysis.question,
        "model": {
            k: v
            for k, v in model_card.model_card(analysis.model).items()
            if k != "method" or v is not None
        },
        "intent": analysis.intent,
        "question_scenario": machine.question_scenario(analysis),
        "harness_version": _harness_version(analysis),
        **_plan_of(analysis),
        **(
            {
                "informational": True,
                "note": informational_note(analysis),
            }
            if machine.is_informational(analysis)
            else {}
        ),
        "system_prompts": system_prompts,
        "calls": calls,
        "tool_calls": [
            {
                "seq": c.seq,
                "state": c.state,
                "tool": c.tool,
                "arguments": c.arguments,
                **({"model_arguments": model_arguments[c.seq]} if c.seq in model_arguments else {}),
                "output": c.output,
                "allowed": c.allowed,
                "source": c.source,
                "t": call_times.get(c.seq),
            }
            for c in analysis.tool_calls
        ],
        "trail": [
            {"state": r.state, "status": r.status, "detail": r.detail} for r in analysis.trail
        ],
        "final_answer": analysis.answer or explanation,
        "answer_by": machine.answer_by(analysis),
        **(
            {"answer_parts": {"refusal": "harness", "explanation": "model"}}
            if machine.is_informational(analysis)
            else {}
        ),
        **(
            {"answer_parts": _study_answer_parts(analysis)}
            if machine.is_preregistered(analysis)
            and analysis.outcome == machine.PREREGISTERED_RESULTS
            else {}
        ),
        "outcome": analysis.outcome,
        "timestamps": {
            "analysis_start": analysis.created_at,
            "analysis_end": stored.get("t_end"),
            "trace_start": stored.get("t_start"),
            "events": [
                {k: e[k] for k in ("kind", "t", "state", "status", "tool", "seq") if k in e}
                for e in events
            ],
        },
        "temperature": analysis.temperature,
        "seed": analysis.seed,
        "observed": {
            "temperature": sorted({c["params"]["temperature"] for c in calls}),
            "seed": sorted({c["params"]["seed"] for c in calls}),
        },
        "today": today,
        "snapshot_id": analysis.snapshot_id,
        # an answer read from the pre-registered study file is the registered result
        "label": (
            LABEL
            if today and today >= LABEL_FROM and not machine.is_preregistered(analysis)
            else None
        ),
    }
    return trace.scrub(out)


def list_traces(conn: sqlite3.Connection, limit: int = 500) -> dict:
    """Stored traces joined to their analyses, newest first, with token totals per row.

    ``count`` is the number of listable rows before the ``limit`` cap; a row whose trace JSON
    cannot be read is skipped. ``started`` is the stored trace's ``t_start`` and ``latency_ms``
    its ``t_end - t_start`` (``None`` when either is missing). The result is scrubbed of the
    model endpoint address.
    """
    try:
        found = conn.execute(
            "SELECT a.analysis_id, a.created_at, a.question, a.model, a.outcome, t.trace_json "
            "FROM traces t JOIN analyses a ON a.analysis_id = t.analysis_id "
            "ORDER BY a.created_at DESC, a.analysis_id DESC"
        ).fetchall()
    except sqlite3.OperationalError as exc:
        if "no such table" not in str(exc):
            raise
        return {"count": 0, "traces": []}  # a read never creates the table
    rows: list[dict] = []
    for analysis_id, created_at, question, model, outcome, text in found:
        try:
            stored = json.loads(text)
            summary = token_summary({"calls": stored["calls"]})
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
            continue
        if summary is None:
            continue
        totals = summary["totals"]
        started = stored.get("t_start")
        rows.append(
            {
                "analysis_id": analysis_id,
                "created_at": created_at,
                "question": question,
                "surface": stored.get("surface"),
                "model": model,
                "outcome": outcome,
                "calls": totals["calls"],
                "prompt": totals["prompt"],
                "completion": totals["completion"],
                "total": totals["total"],
                "complete": totals["complete"],
                "started": started if isinstance(started, str) else None,
                "latency_ms": _latency_ms(started, stored.get("t_end")),
            }
        )
    return trace.scrub({"count": len(rows), "traces": rows[: max(limit, 0)]})


def _latency_ms(start, end) -> int | None:
    """Milliseconds from ``start`` to ``end`` (ISO stamps); ``None`` if either is missing."""
    try:
        span = datetime.fromisoformat(end) - datetime.fromisoformat(start)
    except (TypeError, ValueError):
        return None
    return round(span.total_seconds() * 1000)


def _harness_version(analysis) -> str | None:
    for record in analysis.trail:
        if record.state == "START" and isinstance(record.detail, dict):
            return record.detail.get("harness_version")
    return None


def _model_arguments(analysis) -> dict[int, dict]:
    """``{seq: arguments the model proposed}`` for the calls the harness adjusted: the sector
    horizon rewritten to the asked period's (the trail's ``horizon_adjusted``)."""
    found: dict[int, dict] = {}
    for record in analysis.trail:
        pending = list((record.detail or {}).get("horizon_adjusted") or [])
        for call in analysis.tool_calls:
            if not pending:
                break
            if (
                call.state == record.state
                and call.source == "model"
                and call.tool == "rank_sector_relative_strength"
                and call.arguments.get("horizon_days") == pending[0]["to"]
            ):
                found[call.seq] = {**call.arguments, "horizon_days": pending.pop(0)["from"]}
    return found


def session_today(conn: sqlite3.Connection, analysis_id: str) -> str | None:
    row = conn.execute("SELECT run_json FROM analyses WHERE analysis_id = ?", (analysis_id,))
    run = row.fetchone()[0]
    return None if run is None else json.loads(run).get("today")


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m bist_harness.trace_export", description=__doc__
    )
    parser.add_argument("--store", help="analysis store file (default: the data folder's)")
    parser.add_argument("--analysis", help="analysis id to export")
    parser.add_argument("--out", help="output file (with --analysis)")
    parser.add_argument(
        "--all-since", help="export every traced analysis created at/after this ISO time"
    )
    parser.add_argument("--out-dir", help="output folder (with --all-since)")
    args = parser.parse_args(argv)
    single = args.analysis and args.out and not args.all_since
    bulk = args.all_since and args.out_dir and not args.analysis
    if not (single or bulk):
        parser.error("use --analysis ID --out FILE, or --all-since ISO --out-dir DIR")
    path = Path(args.store) if args.store else session._store_path()
    if not path.is_file():
        print("error: no analysis store found", file=sys.stderr)
        return 1
    conn = db.connect(path)
    try:
        if single:
            try:
                _write(Path(args.out), export_analysis(conn, args.analysis))
            except KeyError as exc:
                print(f"error: {exc.args[0]}", file=sys.stderr)
                return 1
            print(f"wrote {args.out}")
            return 0
        ids = [
            r[0]
            for r in conn.execute(
                "SELECT a.analysis_id FROM analyses a JOIN traces t USING (analysis_id) "
                "WHERE a.created_at >= ? ORDER BY a.created_at",
                (args.all_since,),
            )
        ]
        for analysis_id in ids:
            _write(Path(args.out_dir) / f"{analysis_id}.json", export_analysis(conn, analysis_id))
        print(f"wrote {len(ids)} trace file(s) to {args.out_dir}")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
