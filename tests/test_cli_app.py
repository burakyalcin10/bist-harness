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
from bist_harness.cli import app, commands, theme
from bist_harness.errors import LLMUnavailableError
from bist_harness.harness import review, session
from bist_harness.storage import db
from bist_harness.ui import jobs, labels
from bist_harness.ui.models import ModelChoice, Source

from .test_demo import snapshot_verifies  # noqa: F401  (fixture)
from .test_offline import no_network  # noqa: F401  (fixture)

TODAY = "2024-06-28"
QUESTION = "How did THYAO do in 2024?"
ANSWER = "THYAO rose 12.0% over the period "
TAILNET = ".ts" + ".net"  # split: no file may carry the tailnet suffix literal
IPV4 = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
REAL_BUILD_VIEW = jobs.view.build_view  # taken before any test patches it
REAL_RUN_QUESTION = demo.run_question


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


@pytest.fixture(autouse=True)
def _pages_in_tmp(monkeypatch, tmp_path):
    """Answer pages (``runs/cli-pages``) land in a temporary repository, never the real one."""
    monkeypatch.setattr(commands, "REPO_ROOT", tmp_path / "repo")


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
def _fake_run_question(
    question, *, client, conn, call_tool, today, constrained_tools, observer, surface=None
):
    SURFACES_SEEN.append(surface)
    _emit_steps(observer)
    a = _analysis("a1", "WATCH", question)
    session.save(a, conn)
    return a


SURFACES_SEEN: list = []


@pytest.fixture
def offline_main(monkeypatch, tmp_path, no_network):  # noqa: F811
    monkeypatch.setattr(session, "_store_path", lambda: tmp_path / "store.sqlite")
    monkeypatch.setattr(cli_main, "_last_price_date", lambda: "2024-06-28")
    monkeypatch.setattr(cli_main, "make_probe", lambda *a, **k: lambda: "down")
    monkeypatch.setattr(demo, "run_question", _fake_run_question)
    # answer pages land in a temporary repository (this fixture is used by other modules too)
    monkeypatch.setattr(commands, "REPO_ROOT", tmp_path / "repo")
    return monkeypatch


def test_ask_flag_runs_one_question(offline_main, capsys):
    assert cli_main.main(["--ask", QUESTION, "--no-color"]) == 0
    out = capsys.readouterr().out
    assert "BIST Harness" in out  # the splash
    assert ANSWER.strip() in out and "[E1]" in out
    assert "Review" not in out  # --ask never asks for a review
    assert "\x1b[" not in out  # no ANSI codes in piped / --no-color output


def test_ask_flag_writes_the_answer_page_and_prints_its_path(offline_main, capsys, tmp_path):
    assert cli_main.main(["--ask", QUESTION, "--no-color"]) == 0
    out = capsys.readouterr().out
    assert "Full answer: runs/cli-pages/a1.html" in out
    assert out.index(ANSWER.strip()) < out.index("Full answer:")
    assert chr(27) not in out  # plain: no OSC 8 link, no colour
    assert (tmp_path / "repo" / "runs" / "cli-pages" / "a1.html").exists()


def test_ask_with_report_writes_the_text_after_the_answer(offline_main, capsys, tmp_path):
    from bist_harness.cli import report

    offline_main.setattr(report, "find_browser", lambda: None)
    assert cli_main.main(["--ask", QUESTION, "--no-color", "--report"]) == 0
    out = capsys.readouterr().out
    text = tmp_path / "repo" / "runs" / "reports" / "a1.txt"
    assert ANSWER.strip() in text.read_text(encoding="utf-8")
    assert out.index(ANSWER.strip()) < out.index("runs/reports/a1.txt")


def test_report_without_ask_is_refused(offline_main, capsys):
    assert cli_main.main(["--report", "--no-color"]) == 2
    assert "--report needs --ask" in capsys.readouterr().err


def test_cli_job_marks_the_surface_as_cli(offline_main, capsys):
    SURFACES_SEEN.clear()
    assert cli_main.main(["--ask", QUESTION, "--no-color"]) == 0
    assert SURFACES_SEEN == ["cli"]


def test_ask_mode_does_not_send_the_connection_chat(offline_main, capsys):
    from bist_harness.cli import status

    offline_main.setattr(cli_main, "make_probe", lambda *a, **k: lambda: "ready")
    offline_main.setattr(status, "handshake", lambda *a, **k: pytest.fail("no chat in --ask"))
    assert cli_main.main(["--ask", QUESTION, "--no-color"]) == 0


def test_interactive_start_checks_the_model_and_keeps_the_status(offline_main, capsys):
    from bist_harness.cli import status

    started = {}

    def run(self):
        started["status"] = self.model_status
        return 0

    offline_main.setattr(cli_main, "make_probe", lambda *a, **k: lambda: "ready")
    connected = status.ModelStatus("connected", 3.2)
    offline_main.setattr(status, "handshake", lambda client, **k: connected)
    offline_main.setattr(app.CliSession, "run", run)
    assert cli_main.main(["--no-color"]) == 0
    assert started["status"] == status.ModelStatus("connected", 3.2)
    out = capsys.readouterr().out
    assert "answered in 3.2 s" in out and "Ready" in out
    assert out.index("BIST Harness") < out.index("Reaching")  # the logo first, then the steps


def test_terminal_prompt_has_the_model_toolbar(tmp_path):
    from bist_harness.cli import status

    s, _, _ = _session(tmp_path)
    s.model_status = status.ModelStatus("connected", 1.1)
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    with create_pipe_input() as pipe, create_app_session(input=pipe, output=DummyOutput()):
        read_line, _, _ = cli_main._terminal_input(s)
    bar = read_line.__self__.bottom_toolbar
    text = "".join(t for _, t in bar())
    assert "connected" in text and "1.1 s" in text
    assert read_line.__self__.style is None  # the recording console has no colour


def test_colour_prompt_gets_the_palette_toolbar(tmp_path, monkeypatch):
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    s, _, _ = _session(tmp_path)
    monkeypatch.setattr(app.CliSession, "plain", property(lambda self: False))
    with create_pipe_input() as pipe, create_app_session(input=pipe, output=DummyOutput()):
        read_line, _, _ = cli_main._terminal_input(s)
    assert read_line.__self__.style is not None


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

    def down(
        question, *, client, conn, call_tool, today, constrained_tools, observer, surface=None
    ):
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


# --- fix round 1 -------------------------------------------------------------------------------
def _in_thread(fn, seconds: float = 10.0):
    import threading

    result: dict = {}
    thread = threading.Thread(target=lambda: result.setdefault("v", fn()), daemon=True)
    thread.start()
    thread.join(seconds)
    assert not thread.is_alive(), "the session hung"
    return result.get("v")


def test_ctrl_c_while_the_done_event_is_applied_still_finishes(tmp_path, monkeypatch):
    real = app.render.StepBoard.apply
    fired = []

    def apply(self, event):
        if event.get("type") == "done" and not fired:
            fired.append(1)
            raise KeyboardInterrupt
        return real(self, event)

    monkeypatch.setattr(app.render.StepBoard, "apply", apply)
    s, console, _ = _session(tmp_path)
    view = _in_thread(lambda: s.ask(QUESTION))
    assert fired and view is not None and view["analysis_id"] == "a1"
    out = _text(console)
    assert out.count("Analysis still running") == 1 and ANSWER.strip() in out


class _FinishedWithoutTerminal:
    """A runner whose job is finished but whose events never carry a terminal event."""

    def start(self, question):
        return "j"

    def events(self, job_id, after=0, timeout=15.0):
        return []

    def finished(self, job_id):
        return True


def test_finished_job_without_terminal_event_does_not_spin(tmp_path):
    s, console, _ = _session(tmp_path, runner=_FinishedWithoutTerminal())
    assert _in_thread(lambda: s.ask(QUESTION)) is None
    assert "JobLost" in _text(console)


def test_ctrl_c_outside_the_polling_loop_returns_to_the_prompt(tmp_path, monkeypatch):
    real = app.render.answer_panel
    fired = []

    def panel(view, **kw):
        if not fired:
            fired.append(1)
            raise KeyboardInterrupt
        return real(view, **kw)

    monkeypatch.setattr(app.render, "answer_panel", panel)
    s, console, _ = _session(tmp_path, lines=[QUESTION, "/quit"])
    assert s.run() == 0
    assert fired and "Interrupted." in _text(console)


def test_no_automatic_review_with_piped_input(tmp_path):
    path = tmp_path / "store.sqlite"
    s, console, _ = _session(tmp_path, lines=[QUESTION, "ASELS: what happened in 2023?"])
    s.auto_review = False
    assert s.run() == 0
    assert [h["question"] for h in s.history] == [QUESTION, "ASELS: what happened in 2023?"]
    assert s.read_key.prompts == []
    conn = db.connect(path)
    try:
        assert review.latest_review("a1", conn) is None
    finally:
        conn.close()


@pytest.mark.parametrize("key", ["accept", "ASELS", "ax", ""])
def test_review_key_must_be_exactly_one_key(tmp_path, key):
    s, console, path = _session(tmp_path, keys=[key])
    s.ask(QUESTION)
    s.review_last()
    conn = db.connect(path)
    try:
        assert review.latest_review("a1", conn) is None
    finally:
        conn.close()
    assert "Review skipped." in _text(console)


def test_review_key_with_spaces_and_capital_counts(tmp_path):
    s, _, path = _session(tmp_path, keys=["  A \n"])
    s.ask(QUESTION)
    s.review_last()
    conn = db.connect(path)
    try:
        assert review.latest_review("a1", conn)[0] == "ACCEPT"
    finally:
        conn.close()


def test_piped_main_asks_every_line_and_records_no_review(offline_main, capsys, tmp_path):
    offline_main.setattr("sys.stdin", io.StringIO(f"{QUESTION}\nASELS: what happened?\n"))
    assert cli_main.main(["--no-color"]) == 0
    out = capsys.readouterr().out
    assert out.count(ANSWER.strip()) == 2
    assert "Review" not in out
    conn = db.connect(tmp_path / "store.sqlite")
    try:
        assert review.latest_review("a1", conn) is None
    finally:
        conn.close()


def test_review_reason_is_read_without_the_question_history(tmp_path):
    reasons = _reader(["Changed the wording."])
    s, _, path = _session(tmp_path, keys=["r"])
    s.read_reason = reasons
    s.ask(QUESTION)
    s.review_last()
    assert reasons.prompts == [app.REASON_PROMPT]
    assert s.read_line.prompts == []
    conn = db.connect(path)
    try:
        assert review.latest_review("a1", conn) == ("REJECT", "Changed the wording.")
    finally:
        conn.close()


def test_view_without_record_id_names_the_right_cause(tmp_path):
    s, console, _ = _session(tmp_path, keys=["a"])
    s.last_view = {"reviewable": True, "analysis_id": None}
    s.review_last()
    out = _text(console)
    assert "no record id" in out and "model was unavailable" not in out
    assert s.read_key.prompts == []


def test_ctrl_c_during_the_startup_probe_exits_130(offline_main, capsys):
    def probe(*a, **k):
        def interrupted():
            raise KeyboardInterrupt

        return interrupted

    offline_main.setattr(cli_main, "make_probe", probe)
    assert cli_main.main(["--ask", QUESTION, "--no-color"]) == 130
    assert "Traceback" not in capsys.readouterr().err


def test_piped_stdin_is_reconfigured_to_utf8(monkeypatch):
    class Stream:
        def __init__(self, tty):
            self.tty, self.config = tty, None

        def isatty(self):
            return self.tty

        def reconfigure(self, **kw):
            self.config = kw

    piped, console_in = Stream(False), Stream(True)
    monkeypatch.setattr("sys.stdin", piped)
    cli_main._utf8_streams()
    assert piped.config == {"encoding": "utf-8", "errors": "replace"}
    monkeypatch.setattr("sys.stdin", console_in)
    cli_main._utf8_streams()
    assert console_in.config is None


def test_failing_model_through_the_real_harness_gives_an_answer(
    offline_main,
    capsys,
    tmp_path,
    snapshot_verifies,  # noqa: F811
):
    """Review Focus 2: the model machine is asleep (a refused loopback port, no network);
    the harness itself turns that into its MODEL_UNAVAILABLE answer, not a traceback."""
    from .test_finetune_build import synthetic

    offline_main.setattr(jobs.view, "build_view", REAL_BUILD_VIEW)
    offline_main.setattr(demo, "run_question", REAL_RUN_QUESTION)
    with synthetic(tmp_path):
        offline_main.setattr(cli_main, "_last_price_date", lambda: None)
        offline_main.setattr(cli_main, "make_probe", lambda *a, **k: lambda: "down")
        offline_main.setenv("BIST_LLM_BASE_URL", "http://127.0.0.1:9")
        assert cli_main.main(["--ask", "THYAO 2023 nasıl?", "--no-color"]) == 0
    out = capsys.readouterr().out
    assert "Traceback" not in out and "127.0.0.1" not in out
    assert labels.outcome_tr("MODEL_UNAVAILABLE") in out


# --- final review fixes ------------------------------------------------------------------------
def test_one_key_flushes_typed_ahead_input_before_prompting():
    """I1: keys typed while the analysis ran never answer the review prompt."""
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    with create_pipe_input() as pipe:
        sent = []

        def flush():  # stands in for the console flush: drops what was typed during the run
            sent.append("flushed")
            pipe.send_text("m")  # the reviewer's real key, after the flush

        key = cli_main._one_key("Review: ", "amrs", input=pipe, output=DummyOutput(), flush=flush)
    assert sent == ["flushed"] and key == "m"


def test_one_key_drops_prompt_toolkit_typeahead():
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.input.typeahead import store_typeahead
    from prompt_toolkit.key_binding import KeyPress
    from prompt_toolkit.keys import Keys
    from prompt_toolkit.output import DummyOutput

    with create_pipe_input() as pipe:
        # "what about asels⏎" left over from the question prompt
        store_typeahead(pipe, [KeyPress(c) for c in "what about asels"] + [KeyPress(Keys.ControlM)])
        pipe.send_text("r")
        key = cli_main._one_key("Review: ", "amrs", input=pipe, output=DummyOutput(), flush=None)
    assert key == "r"


def test_one_key_bare_enter_does_nothing():
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    with create_pipe_input() as pipe:
        pipe.send_text("\r\r\ns")
        key = cli_main._one_key("Review: ", "amrs", input=pipe, output=DummyOutput())
    assert key == "s"


def test_flush_console_input_drains_the_windows_buffer(monkeypatch):
    pending = list("what about asels\r")

    class FakeMsvcrt:
        @staticmethod
        def kbhit():
            return bool(pending)

        @staticmethod
        def getwch():
            return pending.pop(0)

    monkeypatch.setattr(cli_main.sys, "platform", "win32")
    monkeypatch.setitem(__import__("sys").modules, "msvcrt", FakeMsvcrt)
    cli_main._flush_console_input()
    assert pending == []


def test_flush_console_input_never_raises(monkeypatch):
    class Broken:
        @staticmethod
        def kbhit():
            raise OSError("no console")

    monkeypatch.setattr(cli_main.sys, "platform", "win32")
    monkeypatch.setitem(__import__("sys").modules, "msvcrt", Broken)
    cli_main._flush_console_input()  # no exception


def test_empty_review_key_asks_again(tmp_path):
    s, _, path = _session(tmp_path, keys=["", "  ", "a"])
    s.ask(QUESTION)
    s.review_last()
    assert len(s.read_key.prompts) == 3
    conn = db.connect(path)
    try:
        assert review.latest_review("a1", conn)[0] == "ACCEPT"
    finally:
        conn.close()


class _BrokenRunner:
    def start(self, question):
        raise RuntimeError("boom at http://100.101.102.103:11434/api/chat")


def test_unexpected_error_while_asking_is_one_line_and_the_session_continues(tmp_path):
    s, console, _ = _session(
        tmp_path, runner=_BrokenRunner(), lines=["first question", "second question"]
    )
    assert s.run() == 0  # both lines read, Ctrl+D ends
    out = _text(console)
    assert out.count("RuntimeError") == 2
    assert "Traceback" not in out and "100.101.102.103" not in out and "://" not in out
    assert len([line for line in out.splitlines() if "RuntimeError" in line]) == 2


def test_question_over_the_web_limit_is_refused(tmp_path):
    from bist_harness.ui.server import MAX_QUESTION

    started = []

    def run(question, observer):
        started.append(question)
        raise AssertionError("must not run")

    s, console, _ = _session(tmp_path, run, lines=["x" * (MAX_QUESTION + 1)])
    assert s.run() == 0
    out = _text(console)
    assert started == [] and s.history == []
    assert f"at most {MAX_QUESTION} characters" in out
    assert s.ask("y" * (MAX_QUESTION + 1)) is None


def test_question_at_the_web_limit_runs(tmp_path):
    from bist_harness.ui.server import MAX_QUESTION

    s, _, _ = _session(tmp_path)
    assert s.ask("q" * MAX_QUESTION) is not None


def test_a_long_multi_part_question_runs(tmp_path):
    s, _, _ = _session(tmp_path)
    assert s.ask("q" * 1500) is not None


def test_second_ctrl_c_while_warning_still_shows_the_answer(tmp_path):
    """M3: a Ctrl+C that lands while the 'still running' line is printed keeps waiting."""
    path = tmp_path / "store.sqlite"
    runner = _InterruptingRunner(jobs.JobRunner(_saving_run(path), today=TODAY), 1)
    s, console, _ = _session(tmp_path, runner=runner)
    real_print = console.print
    fired = []

    def print_(*objects, **kw):
        if objects and app.STILL_RUNNING in str(objects[0]) and not fired:
            fired.append(1)
            raise KeyboardInterrupt
        return real_print(*objects, **kw)

    console.print = print_
    view = _in_thread(lambda: s.ask(QUESTION))
    assert fired and view is not None and view["analysis_id"] == "a1"
    assert ANSWER.strip() in _text(console)
