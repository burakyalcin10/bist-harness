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


def test_splash_confirms_a_real_answer_with_its_time():
    text = _flat(_text(render.splash(_info(model_state="connected", connect_seconds=1.8))))
    assert "Connected" in text and "answered in 1.8 s" in text


def test_splash_names_a_listed_model_that_did_not_answer():
    text = _flat(_text(render.splash(_info(model_state="silent"))))
    assert "did not answer" in text and "Connected" not in text


def test_splash_says_when_the_check_was_skipped():
    text = _flat(_text(render.splash(_info(model_state="skipped"))))
    assert "Connection check skipped" in text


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


def test_answer_panel_without_notices_leaves_them_for_the_notes_panel():
    v = _hand_view()
    top = _text(render.answer_panel(v, notices=False))
    assert "Getiri %5 oldu [E1][E2]." in _flat(top)
    assert "request for advice" not in top and "AN-1" not in top  # the footer moves down
    notes = _text(render.notes_panel(v))
    assert "request for advice" in notes and "raw words" in notes and "AN-1" in notes
    assert "Kişisel öneri veremem." not in notes


def test_no_notes_panel_without_notices_and_the_answer_keeps_its_footer():
    v = _hand_view(notices=[])
    assert render.notes_panel(v) is None
    assert "AN-1" in _text(render.answer_panel(v, notices=False))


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


# --- badge links (the answer page) -------------------------------------------------------------
OSC8 = chr(27) + "]8;"  # the start of an OSC 8 hyperlink sequence
CARD_URI = "file:///C:/repo/runs/cli-pages/AN-1.card-r1.html"
LINKED_VIEW = {
    "analysis_id": "AN-1",
    "question": "q",
    "outcome_tr": "Watch",
    "answer": [
        [
            {"t": "THYAO rose "},
            {"e": "E1", "committed": True, "card_id": "card-r1"},
            {"t": " and the index fell "},
            {"e": "E2", "committed": False, "card_id": None},
            {"t": " "},
            {"e": "E9", "committed": None, "card_id": None},
        ]
    ],
    "notices": [],
}
LINKED_EVIDENCE = [
    {"label": "E1", "committed": True, "tool": "", "sentence": "S1", "card_id": "card-r1"},
    {"label": "E2", "committed": False, "tool": "", "sentence": "S2", "card_id": None},
]


def _raw(renderable) -> tuple[str, str]:
    """The raw stream and the plain text of ``renderable`` on a colour terminal."""
    console = Console(
        record=True,
        width=120,
        color_system="truecolor",
        force_terminal=True,
        legacy_windows=False,
        theme=theme.theme_for(True),
        file=io.StringIO(),
    )
    console.print(renderable)
    return console.file.getvalue(), console.export_text()


def test_answer_badges_with_a_card_link_to_its_redirect_file():
    raw, text = _raw(render.answer_panel(LINKED_VIEW, links={"card-r1": CARD_URI}))
    assert raw.count(CARD_URI) == 1  # E1 only; E2 and E9 have no card
    assert raw.count(OSC8 + "id=") == 1  # one link opened (Rich closes it with a bare OSC 8)
    assert raw.index(CARD_URI) < raw.index("[E1]") < raw.index("[E2]")
    # the text is never rewritten: the same answer as without links
    assert text == _raw(render.answer_panel(LINKED_VIEW))[1]


def test_answer_badges_without_links_are_plain():
    raw, _ = _raw(render.answer_panel(LINKED_VIEW))
    assert OSC8 not in raw


def test_badge_links_only_for_cards_that_were_given():
    raw, _ = _raw(render.answer_panel(LINKED_VIEW, links={"card-other": CARD_URI}))
    assert OSC8 not in raw


def test_evidence_table_labels_with_a_card_are_links():
    view_ = {"evidence": LINKED_EVIDENCE}
    raw, text = _raw(render.evidence_table(view_, links={"card-r1": CARD_URI}))
    assert raw.count(CARD_URI) == 1 and raw.count(OSC8 + "id=") == 1
    assert raw.index(CARD_URI) < raw.index("[E1]") < raw.index("[E2]")
    assert text == _raw(render.evidence_table(view_))[1]
    assert OSC8 not in _raw(render.evidence_table(view_))[0]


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


# --- fix round 1: literal text, full trace, narrow benchmark --------------------------------
MARK = "[/x] [b]THY"  # Rich markup syntax: must neither crash nor lose characters


def _has_mark(renderable, **kw) -> bool:
    return MARK in _flat(_text(renderable, **kw))


def test_markup_like_values_render_verbatim_everywhere():
    board = render.StepBoard(spinner=False)
    board.apply({"type": "state", "state": "START", "status": "RAN", "step": 1, "next_step": 2})
    board.apply({**_call(1, "get_stock_history", error=MARK), "tool_tr": MARK})
    assert _has_mark(board.render(1.0))
    steps = [{"n": 1, "name": "Intent", "status": "done", "detail": MARK, "tools": []}]
    board.apply({"type": "done", "view": {"steps": steps}})
    assert _has_mark(board.render(1.0))
    board.apply({"type": "error", "message": MARK})
    assert _has_mark(board.render(1.0))

    trace = {
        "question": MARK,
        "analysis_id": MARK,
        "model": {"tag": MARK},
        "outcome": MARK,
        "trail": [{"state": MARK, "status": MARK, "detail": {"reason": MARK}}],
        "tool_calls": [
            {
                "seq": 1,
                "state": MARK,
                "tool": MARK,
                "arguments": {"note": MARK},
                "output": {"result_id": MARK},
                "allowed": True,
                "source": MARK,
            },
            {
                "seq": 2,
                "state": "S",
                "tool": "t",
                "arguments": {},
                "output": {"error": {"code": MARK}},
                "allowed": False,
                "source": "model",
            },
        ],
        "final_answer": MARK,
    }
    text = _flat(_text(render.trace_table(trace)))
    assert f"note={MARK}" in text and f"reason={MARK}" in text
    assert f"rejected {MARK}" in text

    diff = {"seq": 1, "tool": MARK, "tool_tr": MARK, "recorded": MARK, "new": MARK, "reason": MARK}
    payload = {"status": "MISMATCH", "analysis_id": MARK, "replayed": 1, "differences": [diff]}
    payload["snapshot_problems_tr"] = [MARK]
    assert _has_mark(render.replay_panel(payload))

    listing = {
        "current": {"source": MARK, "model": MARK},
        "sources": [{"id": MARK, "label": MARK, "state": "ready", "models": [MARK]}],
    }
    assert _has_mark(render.models_table(listing, listing["current"], locked=False))
    row = {"n": 1, "question": MARK, "outcome_tr": MARK, "model": MARK, "analysis_id": MARK}
    assert _has_mark(render.examples_table([row]))
    assert _has_mark(render.history_table([{**row, "seconds": 1.0}]))
    assert _has_mark(render.help_table([{"name": MARK, "args_hint": MARK, "help": MARK}]))
    evidence = [{"label": MARK, "committed": True, "sentence": MARK, "tool": MARK}]
    assert _has_mark(render.evidence_table({"evidence": evidence}))
    assert _has_mark(render.splash(_info(model=MARK, source_label=MARK, delivered=False)))
    assert _has_mark(render.answer_panel(_hand_view(code_line=MARK, model=MARK, outcome_tr=MARK)))
    assert _has_mark(render.facts_panel(MARK))


def test_benchmark_markup_like_role_and_note_render_verbatim(tmp_path):
    bench = _bench(tmp_path)
    bench["groups"][0]["models"][0].update(role=MARK, note=MARK)
    assert _has_mark(render.benchmark_tables(bench))
    assert _has_mark(render.benchmark_tables(bench), width=80)


def test_trace_shows_long_arguments_in_full():
    long_value = " ".join(f"word{i}" for i in range(60))
    trace = {
        "tool_calls": [
            {
                "seq": 1,
                "state": "S",
                "tool": "t",
                "arguments": {"note": long_value, "items": list(range(30))},
                "output": {"result_id": "r1"},
                "allowed": True,
                "source": "model",
            }
        ],
        "trail": [{"state": "START", "status": "RAN", "detail": {"a": 1, "b": 2, "c": 3, "d": 4}}],
    }
    text = _flat(_text(render.trace_table(trace), width=1000))  # no wrapping: crop only
    folded = _text(render.trace_table(trace))  # at 120 the long value folds, never cropped
    assert "word59" in folded and "…" not in folded
    assert f"note={long_value}" in text
    assert "a=1 b=2 c=3 d=4" in text
    assert "…" not in text


@pytest.mark.parametrize("width", [80, 120])
def test_benchmark_cells_are_never_cropped(tmp_path, width):
    from bist_harness.eval import benchmark

    bench = _bench(tmp_path)
    text = _text(render.benchmark_tables(bench), width=width)
    questions = bench["question_set"]["questions"]
    for group in bench["groups"]:
        for m in group["models"]:
            assert m["tag"] in text
            assert benchmark._records_cell(m, questions) in text
            for key, name in benchmark.COLUMNS:
                assert benchmark._cell(m, key) in text, (width, m["tag"], key)
                assert name in text
    assert "…" not in text
    assert "delivered" in text


def test_benchmark_wide_layout_at_120_columns(tmp_path):
    text = _text(render.benchmark_tables(_bench(tmp_path)), width=120)
    header = next(line for line in text.splitlines() if "bist-r32-e3" in line)
    assert "bist-base-9b" in header  # models side by side as columns


def test_plain_delivered_warning_lines_up_with_the_other_facts():
    text = _text(render.splash(_info(color=False, delivered=False, model="m-x")), color=False)
    lines = text.splitlines()
    warn = next(line for line in lines if "Not the delivered model: m-x" in line)
    dates = next(line for line in lines if "Reference date" in line)
    assert warn.index("Not the delivered") == dates.index("Reference date")


# --- final review fixes ------------------------------------------------------------------------
def _long_names_trace() -> dict:
    """Calls with the longest state and tool names of a stored example (E-01)."""

    def call(seq, state, tool, source, arguments, result_id):
        output = {"result_id": result_id} if result_id else {"rows": 0}
        return {
            "seq": seq,
            "state": state,
            "tool": tool,
            "arguments": arguments,
            "output": output,
            "allowed": True,
            "source": source,
        }

    window = {"start": "2025-03-03", "end": "2025-09-30"}
    return {
        "question": "ASELS ve TRALT 2025 teknik görünüm?",
        "analysis_id": "AN-d79e72b6f2ea",
        "tool_calls": [
            call(
                1,
                "LOAD_MARKET_DATA",
                "get_index_history",
                "model",
                {"index": "XBANK", **window},
                "99b62aab819e",
            ),
            call(
                7,
                "RUN_SECTOR_RELATIVE_ANALYSIS",
                "rank_sector_relative_strength",
                "model",
                {"sector": "Banking", "horizon_days": 60, "as_of": "2025-09-30"},
                "a3baf2ef6654",
            ),
            call(
                8,
                "BUILD_EVIDENCE",
                "build_evidence_bundle",
                "harness",
                {"analysis_id": "AN-d79e72b6f2ea"},
                "cb90615435d7",
            ),
            call(
                9,
                "RUN_BACKTEST",
                "run_backtest",
                "model",
                {"strategy": "B_TECH_SECTOR", "universe": [], **window},
                "c07e115a31cc",
            ),
        ],
        "trail": [],
    }


@pytest.mark.parametrize("width", [80, 120])
def test_trace_keeps_arguments_and_results_at_narrow_widths(width):
    trace = _long_names_trace()
    text = _text(render.trace_table(trace), width=width)
    flat = _flat(text).replace(" ", "")
    for result_id in ("99b62aab819e", "a3baf2ef6654", "cb90615435d7", "c07e115a31cc"):
        assert result_id in flat, (width, result_id)
    for value in (
        "start=2025-03-03",
        "end=2025-09-30",
        "index=XBANK",
        "sector=Banking",
        "strategy=B_TECH_SECTOR",
        "analysis_id=AN-d79e72b6f2ea",
    ):
        assert value in flat, (width, value)
    for name in ("RUN_SECTOR_RELATIVE_ANALYSIS", "rank_sector_relative_strength"):
        assert name in flat, (width, name)

    assert "…" not in text
    assert all(len(line) <= width for line in text.splitlines())


# --- token table -----------------------------------------------------------------------------
def _summary(*, complete: bool = True) -> dict:
    return {
        "calls": [
            {
                "n": 1,
                "state": "START",
                "prompt": 700,
                "completion": 55,
                "total": 755,
                "tools": [],
                "error": None,
            },
            {
                "n": 2,
                "state": "LOAD_MARKET_DATA",
                "prompt": 1700,
                "completion": 124,
                "total": 1824,
                "tools": ["get_stock_history", "get_stock_price"],
                "error": None,
            },
        ],
        "tools": [
            {
                "seq": 1,
                "state": "LOAD_MARKET_DATA",
                "tool": "get_stock_history",
                "source": "model",
                "call": 2,
                "tokens": 1824,
                "shared_with": 1,
            },
            {
                "seq": 2,
                "state": "LOAD_MARKET_DATA",
                "tool": "get_stock_price",
                "source": "model",
                "call": 2,
                "tokens": 1824,
                "shared_with": 1,
            },
            {
                "seq": 3,
                "state": "VALIDATE",
                "tool": "check_numbers",
                "source": "harness",
                "call": None,
                "tokens": 0,
                "shared_with": 0,
            },
        ],
        "totals": {
            "prompt": 2400,
            "completion": 179,
            "total": 2579 if complete else 2441,
            "calls": 2,
            "complete": complete,
        },
    }


@pytest.mark.parametrize("color", [True, False])
def test_token_table_lists_calls_tools_and_total(color):
    text = _text(render.token_table(_summary()), color=color)
    for needle in (
        "Tokens",
        "START",
        "LOAD_MARKET_DATA",
        "755",
        "2,579",
        "get_stock_history",
        "shared by 2 tools",
        "harness tool",
    ):
        assert needle in text, needle
    assert "some counts were not reported" not in text


def test_token_table_marks_incomplete_totals():
    text = _text(render.token_table(_summary(complete=False)))
    assert "≥2,441" in text and "some counts were not reported" in text


def test_trace_table_includes_tokens_when_calls_exist():
    trace = {"question": "q", "trail": [], "tool_calls": [], "calls": []}
    assert "Tokens" in _text(render.trace_table(trace))


def test_trace_table_omits_tokens_without_calls():
    trace = {"question": "q", "trail": [], "tool_calls": []}
    assert "Tokens" not in _text(render.trace_table(trace))


@pytest.mark.parametrize("width", [60, 80])
def test_token_table_keeps_every_row_narrow(width):
    states = [
        "START",
        "PARSE_INTENT",
        "LOAD_MARKET_DATA",
        "RUN_ANALYSIS",
        "VALIDATE",
        "RENDER",
        "END",
    ]
    summary = {
        "calls": [
            {
                "n": i,
                "state": s,
                "prompt": 1000 + i,
                "completion": 100 + i,
                "total": 1100 + 2 * i,
                "tools": [],
                "error": None,
            }
            for i, s in enumerate(states, start=1)
        ],
        "tools": [],
        "totals": {"prompt": 7028, "completion": 728, "total": 7756, "calls": 7, "complete": True},
    }
    text = _text(render.token_table(summary), width=width)
    flat = _flat(text)
    for call in summary["calls"]:
        assert f"{call['total']:,}" in flat and call["state"] in flat.replace(" ", ""), call
