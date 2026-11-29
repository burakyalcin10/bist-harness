"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Rich renderers of the terminal CLI: splash, live steps, the answer panel and the tables.
Everything is rendered on a recording console without colour and checked on its plain text.
"""

from __future__ import annotations

import io
import re
from pathlib import Path

import pytest
from rich.console import Console

from bist_harness import demo, trace_export
from bist_harness.cli import logo, render, theme
from bist_harness.harness import model_card
from bist_harness.storage import db
from bist_harness.ui import labels, view

from .test_benchmark_report import RATE, _bench
from .test_finetune_build import synthetic
from .test_machine import TODAY, FakeTools, ScriptedClient, price_summary_script
from .test_ui_view import _run_family

APP_CSS = Path(__file__).resolve().parents[1] / "src" / "bist_harness" / "ui" / "static" / "app.css"
IPV4 = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")


def _text(renderable, *, color: bool = True, width: int = 120) -> str:
    console = Console(
        record=True,
        width=width,
        color_system=None,
        theme=theme.theme_for(color),
        file=io.StringIO(),
    )
    console.print(renderable)
    return console.export_text()


def _flat(text: str) -> str:
    """The text without panel borders and line breaks, whitespace collapsed (wrapping undone)."""
    lines = [line.strip().strip("│").strip() for line in text.splitlines()]
    return re.sub(r"\s+", " ", " ".join(lines))


def _info(**changes) -> render.SplashInfo:
    base = dict(
        model="bist-r16-e2",
        source_label="Remote machine",
        delivered=True,
        model_state="ready",
        today="2024-06-28",
        data_until="2024-06-28",
        harness_version="2026-11-29-research",
        locked=False,
        color=True,
    )
    base.update(changes)
    return render.SplashInfo(**base)


# --- theme -----------------------------------------------------------------------------------
def test_palette_echoes_the_web_ui():
    css = APP_CSS.read_text(encoding="utf-8")
    assert theme.NAVY == "#14213D" and theme.GOLD == "#C89B3C"
    assert f"--navy: {theme.NAVY}" in css and f"--gold: {theme.GOLD}" in css
    styles = theme.theme_for(True).styles
    for name in ("brand", "accent", "ok", "bad", "warn", "muted", "evidence", "heading"):
        assert name in styles
    assert theme.GOLD.lower() in str(styles["accent"].color.triplet.hex).lower()


def test_no_color_output_has_no_escape_codes():
    out = io.StringIO()
    console = Console(
        file=out, force_terminal=True, color_system=None, theme=theme.theme_for(False)
    )
    console.print(render.splash(_info(color=False, delivered=False, model="qwen3.5:9b-q4_K_M")))
    board = render.StepBoard(spinner=False)
    board.apply({"type": "state", "state": "START", "status": "RAN", "step": 1, "next_step": 2})
    console.print(board.render(1.0))
    console.print(render.answer_panel(_hand_view()))
    assert "\x1b" not in out.getvalue()
    assert "BIST Harness" in out.getvalue()


# --- splash ----------------------------------------------------------------------------------
def test_splash_shows_model_source_dates_and_no_address():
    text = _text(render.splash(_info()))
    assert "BIST Harness" in text
    assert "bist-r16-e2" in text and "Remote machine" in text
    assert labels.band_text("2024-06-28", "2024-06-28") in text  # "Reference date 28 June 2024"
    assert "2026-11-29-research" in text
    assert "/help" in text
    assert "Not the delivered model" not in text
    assert "Model unreachable" not in text
    assert "://" not in text and "@" not in text and not IPV4.search(text)


def test_splash_warns_when_not_the_delivered_model():
    text = _text(render.splash(_info(model="qwen3.5:9b-q4_K_M", delivered=False)))
    assert "Not the delivered model: qwen3.5:9b-q4_K_M" in text


def test_splash_says_model_unreachable_and_locked():
    text = _text(render.splash(_info(model_state="down", locked=True, source_label=None)))
    assert "Model unreachable" in text
    assert "locked" in text.lower()


def test_splash_names_data_end_before_reference_date():
    text = _text(render.splash(_info(today="2026-11-28", data_until="2026-11-16")))
    assert labels.band_text("2026-11-28", "2026-11-16") in _flat(text)


def test_splash_logo_follows_colour(monkeypatch):
    monkeypatch.setattr(logo, "render", lambda rows=16: ("#LOGO-ROW#",) * rows)
    assert "#LOGO-ROW#" in _text(render.splash(_info(color=True)))
    plain = _text(render.splash(_info(color=False)), color=False)
    assert "#LOGO-ROW#" not in plain
    assert logo.ASCII_LOGO[1].rstrip() in plain


# --- steps -----------------------------------------------------------------------------------
def _call(seq, tool, allowed=True, error=None, state="LOAD_MARKET_DATA", step=2) -> dict:
    return {
        "type": "call",
        "seq": seq,
        "state": state,
        "tool": tool,
        "tool_tr": labels.TOOL_TR.get(tool, tool),
        "allowed": allowed,
        "source": "model",
        "error": error,
        "step": step,
    }


def _lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def test_step_board_starts_with_every_step_pending():
    board = render.StepBoard(spinner=False)
    lines = _lines(_text(board.render(0.0)))
    for name, _ in labels.STEPS:
        assert any(line.startswith("·") and name in line for line in lines), name


def test_step_board_marks_done_running_and_refused_calls():
    board = render.StepBoard(spinner=False)
    board.apply({"type": "state", "state": "START", "status": "RAN", "step": 1, "next_step": 2})
    board.apply(
        {"type": "state", "state": "LOAD_MARKET_DATA", "status": "RAN", "step": 2, "next_step": 2}
    )
    board.apply(_call(1, "get_stock_history"))
    board.apply(_call(2, "get_index_history", allowed=False))
    board.apply(_call(3, "get_macro_context", error="NO_DATA"))
    lines = _lines(_text(board.render(12.34)))
    assert any(line.startswith("✓") and "Intent" in line for line in lines)
    assert any(line.startswith("›") and "Data" in line for line in lines)  # still running
    assert any(line.startswith("✓ Stock price") for line in lines)
    refused = next(line for line in lines if line.startswith("✗ Index"))
    assert "rejected" in refused
    failed = next(line for line in lines if line.startswith("✗ Macro context"))
    assert "NO_DATA" in failed
    assert any(line.startswith("·") and "Quality gate" in line for line in lines)
    assert "12.3s" in _text(board.render(12.34))


def test_step_board_failed_state_and_done_view():
    board = render.StepBoard(spinner=False)
    board.apply(
        {"type": "state", "state": "START", "status": "FAILED", "step": 1, "next_step": None}
    )
    lines = _lines(_text(board.render(1.0)))
    assert any(line.startswith("✗") and "Intent" in line for line in lines)
    steps = [
        {"n": n, "name": name, "status": "absent", "detail": "", "code": "", "tools": []}
        for n, (name, _) in enumerate(labels.STEPS, start=1)
    ]
    steps[0].update(status="done", detail="Price summary, THYAO")
    steps[2].update(status="blocked", detail="Stopped")
    steps[7].update(status="waiting", detail="Waiting for you")
    board.apply({"type": "done", "view": {"steps": steps}})
    text = _text(board.render(3.0))
    lines = _lines(text)
    assert any(
        line.startswith("✓") and "Intent" in line and "Price summary" in line for line in lines
    )
    assert any(line.startswith("✗") and "Quality gate" in line for line in lines)
    assert any(line.startswith("–") and "Backtest" in line for line in lines)
    assert "Waiting for you" in text
    assert "3.0s" in text


def test_step_board_error_event_shows_the_message():
    board = render.StepBoard(spinner=False)
    board.apply({"type": "state", "state": "START", "status": "RAN", "step": 1, "next_step": 2})
    board.apply({"type": "error", "error": "LLMUnavailableError", "message": "model down"})
    text = _text(board.render(2.0))
    assert "model down" in text
    assert any(line.startswith("✗") and "Data" in line for line in _lines(text))


def test_step_board_spinner_does_not_crash():
    board = render.StepBoard()
    board.apply({"type": "state", "state": "START", "status": "RAN", "step": 1, "next_step": 2})
    assert "Data" in _text(board.render(0.5))


# --- answer ----------------------------------------------------------------------------------
def _hand_view(**changes) -> dict:
    v = {
        "analysis_id": "AN-1",
        "question": "THYAO nasıl?",
        "model": "bist-r16-e2",
        "outcome": "REFUSED_ADVICE",
        "outcome_tr": labels.ADVICE_REFUSED_WITH_RECORD,
        "code_line": "Outcome label REFUSED_ADVICE for THYAO.",
        "answer": view.answer_segments(
            "Kişisel öneri veremem.\nFiyat\nGetiri %5 oldu [E1, E2].\nSon (E3) cümle.", EV
        ),
        "answer_headings": [1],
        "answer_full": True,
        "evidence": EV,
        "notices": [
            {"kind": "guarded", "text": "This is a request for advice or a prediction."},
            {
                "kind": "validator",
                "text": "The validator rejected 1 model answers.\nAttempt 1: x\n"
                + view.VALIDATOR_ORIGINAL
                + "raw words",
            },
        ],
    }
    v.update(changes)
    return v


EV = [
    {"label": "E1", "committed": True, "sentence": "Getiri %5.", "tool": "get_stock_history"},
    {"label": "E2", "committed": False, "sentence": "Endeks %2.", "tool": "get_index_history"},
    {"label": "E3", "committed": True, "sentence": "RSI 51.", "tool": "calculate_indicators"},
]


def _expected_line(raw: str) -> str:
    """A raw answer line as the panel shows it: each label group becomes ``[E1][E2]``."""
    line = view._GROUPS.sub(
        lambda m: "".join(f"[{e.group(0)}]" for e in view.BADGE.finditer(m.group(0))),
        raw.strip(),
    )
    line = re.sub(r"(?<!\[)\bE(\d+)\b(?!\])", r"[E\1]", line)
    return re.sub(r"\s+", " ", line)


def test_answer_panel_keeps_every_answer_line_verbatim(tmp_path):
    with synthetic(tmp_path):
        q, analysis = _run_family(tmp_path, "sector_laggard")
        v = view.build_view(analysis, today=q.today)
    text = _text(render.answer_panel(v))
    flat = _flat(text)
    raw_lines = [line for line in analysis.answer.splitlines() if line.strip()]
    assert raw_lines and "[E1]" in analysis.answer
    for raw in raw_lines:
        assert _expected_line(raw) in flat, raw
    assert "[E1]" in text
    assert v["outcome_tr"] in text
    assert "Historical evidence only; educational use" in text
    assert "The quality gate passed with warnings." in text
    assert v["code_line"] in flat


def test_answer_panel_headings_groups_and_notices():
    text = _text(render.answer_panel(_hand_view()))
    flat = _flat(text)
    assert labels.ADVICE_REFUSED_WITH_RECORD in text
    assert "Kişisel öneri veremem." in text
    assert "Fiyat" in text
    assert "Getiri %5 oldu [E1][E2]." in flat
    assert "Son [E3] cümle." in flat
    assert "This is a request for advice or a prediction." in text
    assert "Attempt 1: x" in text and "raw words" in text


def test_answer_panel_model_unavailable_and_empty_answer():
    v = _hand_view(
        outcome="MODEL_UNAVAILABLE",
        outcome_tr="Model unavailable",
        answer=[],
        code_line="",
        notices=[
            {"kind": "model_unavailable", "text": f"Cannot reach. Run: {view.FALLBACK_COMMAND}"}
        ],
    )
    text = _text(render.answer_panel(v))
    assert "Model unavailable" in text
    assert view.FALLBACK_COMMAND in _flat(text)


# --- tables ----------------------------------------------------------------------------------
def test_evidence_table_lists_labels_kinds_and_sentences():
    text = _text(render.evidence_table({"evidence": EV}))
    for item in EV:
        assert item["label"] in text and item["sentence"] in text
    assert "committed" in text and "observed" in text
    assert "Stock price" in text  # TOOL_TR
    assert "No evidence" in _text(render.evidence_table({"evidence": []}))


def _stored_trace(tmp_path) -> dict:
    conn = db.connect(tmp_path / "t.sqlite")
    analysis = demo.run_question(
        "How did THYAO do from 2025-01-02 to 2025-06-30?",
        client=ScriptedClient(*price_summary_script()),
        conn=conn,
        call_tool=FakeTools(),
        today=TODAY,
    )
    return trace_export.export_analysis(conn, analysis.analysis_id)


def test_trace_table_shows_calls_arguments_and_results(tmp_path):
    trace = _stored_trace(tmp_path)
    trace["tool_calls"].append(
        {
            "seq": 99,
            "state": "LOAD_MARKET_DATA",
            "tool": "get_news_events",
            "arguments": {"ticker": "THYAO"},
            "output": {"error": {"code": "TOOL_NOT_ALLOWED", "message": "not in route"}},
            "allowed": False,
            "source": "model",
        }
    )
    text = _text(render.trace_table(trace))
    flat = _flat(text)
    assert trace["question"] in flat
    assert "fake-model" in text and trace["analysis_id"] in text
    assert "LOAD_MARKET_DATA" in text and "get_stock_history" in text
    assert "2025-01-02" in text and "2025-06-30" in text
    assert "get_stock_history-1" in text
    assert "rejected" in text and "TOOL_NOT_ALLOWED" in text
    assert "harness" in text and "model" in text  # sources
    assert "START" in text and "RAN" in text  # the trail
    assert "://" not in text and not IPV4.search(text)


def test_replay_panel_match_and_mismatch():
    match = {
        "analysis_id": "AN-1",
        "status": "MATCH",
        "snapshot_id": "S1",
        "current_snapshot_id": "S1",
        "today": "2024-06-28",
        "replayed": 5,
        "snapshot_problems": [],
        "snapshot_problems_tr": [],
        "differences": [],
    }
    text = _text(render.replay_panel(match))
    assert "MATCH" in text and "✓" in text and "5" in text
    mismatch = dict(
        match,
        status="MISMATCH",
        current_snapshot_id="S2",
        snapshot_problems=["x"],
        snapshot_problems_tr=["The snapshot file changed."],
        differences=[
            {
                "seq": 2,
                "tool": "get_stock_history",
                "tool_tr": "Stock price",
                "recorded": "r-old",
                "new": "r-new",
                "reason": "changed output",
            }
        ],
    )
    text = _text(render.replay_panel(mismatch))
    assert "MISMATCH" in text and "✗" in text
    assert "Stock price" in text and "changed output" in text
    assert "r-old" in text and "r-new" in text
    assert "The snapshot file changed." in text


def test_benchmark_tables_keep_groups_apart_and_mark_delivered(tmp_path):
    bench = _bench(tmp_path)
    text = _text(render.benchmark_tables(bench))
    for group in bench["groups"]:
        assert group["label"] in _flat(text)
    assert "delivered" in text
    assert "Timeouts" in text
    assert RATE.search(text)
    assert "not run" in text
    assert "bist-r16-e2" in text and "bist-0p8b-r16" in text
    assert "endpoint" not in text.lower()  # source labels only, never the endpoint field
    assert "://" not in text and not IPV4.search(text)


def test_benchmark_tables_cells_match_the_report(tmp_path):
    from bist_harness.eval import benchmark

    bench = _bench(tmp_path)
    text = _text(render.benchmark_tables(bench))
    delivered = next(m for g in bench["groups"] for m in g["models"] if m["delivered"])
    for key, _ in benchmark.COLUMNS:
        assert benchmark._cell(delivered, key) in text


def _listing(state="ready") -> dict:
    return {
        "current": {"source": "remote", "model": model_card.DEPLOYED_TAG},
        "sources": [
            {
                "id": "remote",
                "label": "Remote machine",
                "state": state,
                "models": [model_card.DEPLOYED_TAG, "bist-base-9b"] if state == "ready" else [],
            },
            {
                "id": "local",
                "label": "This computer",
                "state": "ready",
                "models": ["bist-0p8b-r16"],
            },
        ],
    }


def test_models_table_marks_current_and_delivered():
    listing = _listing()
    text = _text(render.models_table(listing, listing["current"], locked=False))
    assert "Remote machine" in text and "This computer" in text
    assert model_card.DEPLOYED_TAG in text and "bist-base-9b" in text and "bist-0p8b-r16" in text
    line = next(x for x in text.splitlines() if model_card.DEPLOYED_TAG in x)
    assert "current" in line and "delivered" in line
    assert "/model" in text
    assert "://" not in text and not IPV4.search(text)


def test_models_table_locked_and_down_source():
    listing = _listing(state="down")
    text = _text(render.models_table(listing, ("remote", model_card.DEPLOYED_TAG), locked=True))
    assert "Model is locked for the presentation" in text
    assert "unreachable" in text.lower()


def test_examples_history_help_and_facts():
    rows = [
        {"n": 1, "question": "Did PGSUS lag?", "outcome": "WATCH", "model": "bist-r16-e2"},
        {"n": 2, "question": "Should I buy?", "outcome": "REFUSED_ADVICE", "model": "bist-r16-e2"},
    ]
    text = _text(render.examples_table(rows))
    assert "Did PGSUS lag?" in text and "Watch" in text and "Advice refused" in text
    assert "/examples" in text
    history = [
        {"question": "THYAO?", "outcome": "INVESTIGATE", "analysis_id": "AN-1", "seconds": 12.5},
    ]
    text = _text(render.history_table(history))
    assert "THYAO?" in text and "Investigate" in text and "AN-1" in text and "12.5s" in text
    assert "No questions yet" in _text(render.history_table([]))

    class Cmd:
        def __init__(self, name, args_hint, help):
            self.name, self.args_hint, self.help = name, args_hint, help

    text = _text(
        render.help_table(
            {
                "/trace": Cmd("/trace", "", "Full trace"),
                "/model": Cmd("/model", "<source> <tag>", "Pick"),
            }
        )
    )
    assert "/trace" in text and "Full trace" in text and "<source> <tag>" in text
    facts = "=== Model ===\n(source: docs/x.md)\n\nLine one [E1] stays."
    text = _text(render.facts_panel(facts))
    assert "=== Model ===" in text and "Line one [E1] stays." in text


@pytest.mark.parametrize("color", [True, False])
def test_every_renderer_works_in_both_themes(color, tmp_path):
    for renderable in (
        render.splash(_info(color=color)),
        render.answer_panel(_hand_view()),
        render.evidence_table({"evidence": EV}),
        render.models_table(_listing(), _listing()["current"], locked=False),
        render.help_table([]),
    ):
        assert _text(renderable, color=color).strip()
