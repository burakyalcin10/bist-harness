"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The terminal session: the read loop, the live question flow, the human review and ``--ask``.
No real console and no model: input is injected (``read_line`` / ``read_key``), output goes
to a recording console without colour, and the harness run is a fake that emits a few step
records and saves a small analysis.
"""

from __future__ import annotations

import io
import re

import pytest
from rich.console import Console

from bist_harness import demo
from bist_harness.cli import __main__ as cli_main
from bist_harness.cli import app, theme
from bist_harness.errors import LLMUnavailableError
from bist_harness.harness import review, session
from bist_harness.storage import db
from bist_harness.ui import jobs, labels
from bist_harness.ui.models import ModelChoice, Source

from .test_offline import no_network  # noqa: F401  (fixture)

TODAY = "2024-06-28"
QUESTION = "How did THYAO do in 2024?"
ANSWER = "THYAO rose 12.0% over the period "
TAILNET = ".ts" + ".net"  # split: no file may carry the tailnet suffix literal
IPV4 = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")


def _analysis(aid: str = "a1", outcome: str = "WATCH", question: str = QUESTION):
    a = session.Analysis(
        analysis_id=aid,
        question=question,
        created_at="t",
        model="m",
        snapshot_id="s",
        adjustments_id="j",
    )
    a.outcome = outcome
    return a


def _view(a, *, today, review=None, data_until=None):
    return {
        "analysis_id": a.analysis_id,
        "question": a.question,
        "outcome": a.outcome,
        "outcome_tr": "Watch",
        "answer": [[{"t": ANSWER}, {"e": "E1", "committed": True}]],
        "code_line": "",
        "notices": [],
        "steps": [
            {"n": n, "status": "done", "detail": ""} for n in range(1, len(labels.STEPS) + 1)
        ],
        "reviewable": a.outcome != "MODEL_UNAVAILABLE",
    }


@pytest.fixture(autouse=True)
def _simple_view(monkeypatch):
    monkeypatch.setattr(jobs.view, "build_view", _view)


def _emit_steps(observer):
    observer("state", session.StateRecord("START", "RAN", {"scenario": "SECTOR_LAGGARD"}))
    observer("state", session.StateRecord("LOAD_MARKET_DATA", "RAN"))
    observer(
        "call",
        session.ToolCallRecord(
            1, "LOAD_MARKET_DATA", "get_price_history", {"x": 1}, {"rows": [1]}, "r1"
        ),
    )


def _saving_run(path, outcome: str = "WATCH"):
    """A fake harness run: a few step records, then the analysis is saved in ``path``."""
    count = {"n": 0}

    def run(question, observer):
        count["n"] += 1
        _emit_steps(observer)
        a = _analysis(f"a{count['n']}", outcome, question)
        conn = db.connect(path)
        try:
            session.save(a, conn)
        finally:
            conn.close()
        return a

    return run


def _console() -> Console:
    return Console(
        record=True,
        color_system=None,
        width=100,
        file=io.StringIO(),
        theme=theme.theme_for(False),
    )


def _models() -> ModelChoice:
    def factory(base_url, model, *, timeout_s, api):
        pytest.fail("no model client is wanted in these tests")

    return ModelChoice(
        [Source("remote", "Remote machine", "http://remote.invalid:1", "ollama")],
        "remote",
        "bist-r16-e2",
        client_factory=factory,
    )


def _reader(items):
    """``read_line``/``read_key`` from a script; an exception in the script is raised and
    the end of the script is Ctrl+D (``EOFError``)."""
    queue = list(items)
    seen = []

    def read(prompt, *rest):
        seen.append(prompt)
        if not queue:
            raise EOFError
        item = queue.pop(0)
        if isinstance(item, BaseException) or (
            isinstance(item, type) and issubclass(item, BaseException)
        ):
            raise item
        return item

    read.prompts = seen
    return read


def _session(tmp_path, run=None, *, lines=(), keys=(), runner=None):
    path = tmp_path / "store.sqlite"
    runner = runner or jobs.JobRunner(run or _saving_run(path), today=TODAY)
    console = _console()
    s = app.CliSession(
        console,
        runner=runner,
        models=_models(),
        today=TODAY,
        locked=False,
        store=lambda: db.connect(path),
        read_line=_reader(lines),
        read_key=_reader(keys),
    )
    return s, console, path


def _text(console: Console) -> str:
    return console.export_text()


# --- the question flow -----------------------------------------------------------------------
def test_ask_streams_steps_and_prints_answer(tmp_path):
    s, console, _ = _session(tmp_path)
    view = s.ask(QUESTION)
    out = _text(console)
    assert view is not None and view["analysis_id"] == "a1"
    assert labels.STEPS[0][0] in out and labels.STEPS[1][0] in out  # the step board
    assert labels.TOOL_TR.get("get_price_history", "get_price_history") in out
    assert ANSWER.strip() in out and "[E1]" in out and "a1" in out
    assert s.last_view is view
    assert [h["analysis_id"] for h in s.history] == ["a1"]
    assert s.history[0]["question"] == QUESTION
    assert isinstance(s.history[0]["seconds"], float)


def test_error_event_prints_message_not_traceback(tmp_path):
    def down(question, observer):
        _emit_steps(observer)
        raise LLMUnavailableError("cannot reach the LLM endpoint (ConnectError)")

    s, console, _ = _session(tmp_path, down, lines=["first question", "second question"])
    assert s.run() == 0  # the loop goes on after an error and ends on Ctrl+D
    out = _text(console)
    assert out.count("cannot reach the LLM endpoint (ConnectError)") >= 2
    assert "LLMUnavailableError" in out
    assert "Traceback" not in out
    assert s.last_view is None
    assert len(s.history) == 2


class _InterruptingRunner:
    """A real runner whose first event polls are interrupted by Ctrl+C."""

    def __init__(self, inner, interrupts: int) -> None:
        self.inner, self.left = inner, interrupts

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def events(self, job_id, after=0, timeout=15.0):
        if self.left:
            self.left -= 1
            raise KeyboardInterrupt
        return self.inner.events(job_id, after, timeout)


def test_ctrl_c_during_job_keeps_waiting(tmp_path):
    path = tmp_path / "store.sqlite"
    runner = _InterruptingRunner(jobs.JobRunner(_saving_run(path), today=TODAY), 3)
    s, console, _ = _session(tmp_path, runner=runner)
    view = s.ask(QUESTION)
    out = _text(console)
    assert view is not None and view["analysis_id"] == "a1"
    assert out.count("Analysis still running") == 1
    assert ANSWER.strip() in out


def test_ctrl_d_exits_zero(tmp_path):
    s, _, _ = _session(tmp_path, lines=[])
    assert s.run() == 0


def test_ctrl_c_at_prompt_continues(tmp_path):
    s, console, _ = _session(tmp_path, lines=[KeyboardInterrupt, "", "   "])
    assert s.run() == 0
    assert s.history == []


def test_unknown_command_and_quit(tmp_path):
    s, console, _ = _session(tmp_path, lines=["/nope", "/quit", "never read"])
    assert s.run() == 0
    out = _text(console)
    assert "Unknown command. Type /help." in out
    assert s.history == []


def test_run_asks_review_after_an_answer(tmp_path):
    s, console, path = _session(tmp_path, lines=[QUESTION], keys=["s"])
    assert s.run() == 0
    out = _text(console)
    assert ANSWER.strip() in out
    assert "Review skipped." in out
    conn = db.connect(path)
    try:
        assert review.latest_review("a1", conn) is None
    finally:
        conn.close()


# --- the review ------------------------------------------------------------------------------
def test_review_accept_and_modify_write_the_decision_log(tmp_path):
    s, console, path = _session(
        tmp_path, lines=["", "  ", "The numbers hold; the wording changes."], keys=["a", "m"]
    )
    s.ask(QUESTION)
    s.review_last()
    conn = db.connect(path)
    try:
        assert review.latest_review("a1", conn) == ("ACCEPT", app.ACCEPT_REASON)
        s.review_last()
        assert review.latest_review("a1", conn) == (
            "MODIFY",
            "The numbers hold; the wording changes.",
        )
    finally:
        conn.close()
    out = _text(console)
    assert "Recorded: ACCEPT" in out and "Recorded: MODIFY" in out
    assert "A reason is required" in out
    assert s.last_view["steps"][7]["status"] == "reviewed"  # step 8 shows the decision


def test_review_reject_cancelled_saves_nothing(tmp_path):
    s, console, path = _session(tmp_path, lines=[KeyboardInterrupt], keys=["r"])
    s.ask(QUESTION)
    s.review_last()
    conn = db.connect(path)
    try:
        assert review.latest_review("a1", conn) is None
    finally:
        conn.close()
    assert "Review skipped." in _text(console)


def test_review_before_any_question(tmp_path):
    s, console, _ = _session(tmp_path, keys=["a"])
    s.review_last()
    assert "No analysis yet" in _text(console)
    assert s.read_key.prompts == []


def test_model_unavailable_is_not_reviewable(tmp_path):
    path = tmp_path / "store.sqlite"
    s, console, _ = _session(tmp_path, _saving_run(path, "MODEL_UNAVAILABLE"), keys=["a"])
    s.ask(QUESTION)
    s.review_last()
    assert "cannot be reviewed" in _text(console)
    assert s.read_key.prompts == []


def test_one_key_prompt_reads_a_single_allowed_key():
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    with create_pipe_input() as pipe:
        pipe.send_text("xqm")
        key = cli_main._one_key("Review: ", "amrs", input=pipe, output=DummyOutput())
    assert key == "m"


# --- main --------------------------------------------------------------------------------------
def _fake_run_question(question, *, client, conn, call_tool, today, constrained_tools, observer):
    _emit_steps(observer)
    a = _analysis("a1", "WATCH", question)
    session.save(a, conn)
    return a


@pytest.fixture
def offline_main(monkeypatch, tmp_path, no_network):  # noqa: F811
    monkeypatch.setattr(session, "_store_path", lambda: tmp_path / "store.sqlite")
    monkeypatch.setattr(cli_main, "_last_price_date", lambda: "2024-06-28")
    monkeypatch.setattr(cli_main, "make_probe", lambda *a, **k: lambda: "down")
    monkeypatch.setattr(demo, "run_question", _fake_run_question)
    return monkeypatch


def test_ask_flag_runs_one_question(offline_main, capsys):
    assert cli_main.main(["--ask", QUESTION, "--no-color"]) == 0
    out = capsys.readouterr().out
    assert "BIST Harness" in out  # the splash
    assert ANSWER.strip() in out and "[E1]" in out
    assert "Review" not in out  # --ask never asks for a review
    assert "\x1b[" not in out  # no ANSI codes in piped / --no-color output


def test_bad_today_exits_2(capsys):
    assert cli_main.main(["--today", "28-06-2024", "--ask", "q"]) == 2
    assert cli_main.main(["--today", "2024-02-30", "--ask", "q"]) == 2
    assert "--today" in capsys.readouterr().err


@pytest.mark.parametrize(
    "url",
    ["http://100.101.102.103:11434", "http://gpu-box.tail1234" + TAILNET + ":11434"],
)
def test_no_address_in_output(offline_main, capsys, url):
    offline_main.setenv("BIST_LLM_BASE_URL", url)

    def down(question, *, client, conn, call_tool, today, constrained_tools, observer):
        _emit_steps(observer)
        raise LLMUnavailableError(f"cannot reach {url} (ConnectError)")

    offline_main.setattr(demo, "run_question", down)
    assert cli_main.main(["--ask", QUESTION, "--no-color"]) == 1
    captured = capsys.readouterr()
    out = captured.out + captured.err
    assert "Remote machine" in out
    assert "cannot reach" in out
    assert TAILNET not in out and "gpu-box" not in out
    assert "100.101.102.103" not in out and not IPV4.search(out)
