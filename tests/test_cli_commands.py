"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The slash commands of the terminal session and their completion. No real console, model or
network: input is injected, output goes to a recording console without colour, the model
sources are fakes, and stored records live in temporary folders.
"""

from __future__ import annotations

import io
import json
import os
import re
import sys

import pytest
from prompt_toolkit.completion import CompleteEvent, Completer
from prompt_toolkit.document import Document
from rich.console import Console

from bist_harness import demo
from bist_harness.cli import app, commands, theme
from bist_harness.eval import benchmark
from bist_harness.harness import model_card, replay, session
from bist_harness.storage import db
from bist_harness.ui import jobs
from bist_harness.ui.models import ModelChoice, Source

from .test_benchmark_report import _bench
from .test_machine import TODAY as MACHINE_TODAY
from .test_machine import FakeTools, ScriptedClient, price_summary_script
from .test_offline import no_network  # noqa: F401  (fixture)

TODAY = "2024-06-28"
TAILNET = ".ts" + ".net"  # split: no file may carry the tailnet suffix literal
IPV4 = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
TRACED_QUESTION = "How did THYAO do from 2025-01-02 to 2025-06-30?"
REMOTE_URL = "http://10.9.8.7:11434"  # an address that must never be printed
OTHER_TAG = "qwen3.5:9b"
NO_ANALYSIS = "Ask a question first."


# --- fakes ---------------------------------------------------------------------------------------
class _FakeClient:
    def __init__(self, names, down: bool) -> None:
        self.names, self.down = names, down

    def list_models(self):
        if self.down:
            raise ConnectionError(f"cannot reach {REMOTE_URL}")
        return list(self.names)

    def chat(self, messages, tools=None, **kw):
        if self.down:
            raise ConnectionError(f"cannot reach {REMOTE_URL}")
        return object()


def _models() -> ModelChoice:
    """Remote has the delivered model and one more; this computer's Ollama is down."""

    def factory(base_url, model, *, timeout_s, api):
        if base_url == REMOTE_URL:
            return _FakeClient([f"{model_card.DEPLOYED_TAG}:latest", OTHER_TAG], down=False)
        return _FakeClient([], down=True)

    return ModelChoice(
        [
            Source("remote", "Remote machine", REMOTE_URL, "ollama"),
            Source("local", "This computer", "http://127.0.0.1:11434", "ollama"),
        ],
        "remote",
        model_card.DEPLOYED_TAG,
        client_factory=factory,
    )


def _console() -> Console:
    return Console(
        record=True,
        color_system=None,
        width=120,
        file=io.StringIO(),
        theme=theme.theme_for(False),
    )


def _reader(items):
    """``read_line``/``read_key`` from a script; the end of the script is Ctrl+D."""
    queue = list(items)
    seen = []

    def read(prompt, *rest):
        seen.append(prompt)
        if not queue:
            raise EOFError
        return queue.pop(0)

    read.prompts = seen
    return read


def _no_run(question, observer):
    pytest.fail("no harness run is wanted in these tests")


def _session(tmp_path, *, lines=(), keys=(), locked=False):
    path = tmp_path / "store.sqlite"
    console = _console()
    s = app.CliSession(
        console,
        runner=jobs.JobRunner(_no_run, today=TODAY),
        models=_models(),
        today=TODAY,
        locked=locked,
        store=lambda: db.connect(path),
        read_line=_reader(lines),
        read_key=_reader(keys),
    )
    return s, console, path


def _text(console) -> str:
    return console.export_text()


def _flat(text: str) -> str:
    return " ".join(text.split())


def _traced(s, path) -> session.Analysis:
    """A real stored analysis with its trace (scripted model, fake tools) as the last one."""
    conn = db.connect(path)
    try:
        analysis = demo.run_question(
            TRACED_QUESTION,
            client=ScriptedClient(*price_summary_script()),
            conn=conn,
            call_tool=FakeTools(),
            today=MACHINE_TODAY,
        )
    finally:
        conn.close()
    s.last_view = {
        "analysis_id": analysis.analysis_id,
        "question": analysis.question,
        "outcome": analysis.outcome,
        "reviewable": True,
        "evidence": [
            {
                "label": "E1",
                "committed": True,
                "tool": "get_stock_history",
                "sentence": "THYAO closed at 300.0 on 2025-06-30.",
            }
        ],
    }
    return analysis


def _save_untraced(path, outcome: str) -> None:
    """A stored analysis ``a1`` with no trace and no tool calls."""
    a = session.Analysis(
        analysis_id="a1",
        question="q",
        created_at="t",
        model="m",
        snapshot_id="s",
        adjustments_id="j",
    )
    a.outcome = outcome
    conn = db.connect(path)
    try:
        session.save(a, conn)
    finally:
        conn.close()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A temporary repository root for the commands that read or write under ``runs/``."""
    root = tmp_path / "repo"
    (root / "runs").mkdir(parents=True)
    monkeypatch.setattr(commands, "REPO_ROOT", root)
    monkeypatch.delenv(benchmark.ENV, raising=False)
    return root


def _example(n: int, question: str) -> dict:
    return {
        "analysis_id": f"AN-ex{n}",
        "question": question,
        "model": {"tag": model_card.DEPLOYED_TAG},
        "outcome": "WATCH",
        "today": "2026-11-28",
        "snapshot_id": "20261117-0722",
        "trail": [{"state": "START", "status": "RAN", "detail": {"scenario": "BACKTEST"}}],
        "tool_calls": [
            {
                "seq": 1,
                "state": "LOAD_MARKET_DATA",
                "tool": "get_index_history",
                "arguments": {"index": "XU100"},
                "output": {"result_id": f"get_index_history-{n}"},
                "source": "harness",
                "allowed": True,
            }
        ],
        "final_answer": f"Recorded answer number {n}. [E1]",
    }


def _write_examples(root, folder: str, questions: list[str]):
    out = root / "runs" / folder
    out.mkdir(parents=True)
    for n, question in enumerate(questions, start=1):
        data = json.dumps(_example(n, question), ensure_ascii=False)
        (out / f"E-{n:02d}.trace.json").write_text(data, encoding="utf-8")
    (out / "summary.md").write_text("# Scenario example runs\n", encoding="utf-8")
    return out


# --- the command table -----------------------------------------------------------------------
def test_commands_table_has_every_command():
    expected = [
        "/help",
        "/trace",
        "/evidence",
        "/chart",
        "/open",
        "/review",
        "/replay",
        "/model",
        "/benchmark",
        "/examples",
        "/export",
        "/report",
        "/facts",
        "/history",
        "/clear",
        "/quit",
    ]
    assert list(commands.COMMANDS) == expected
    for name, command in commands.COMMANDS.items():
        assert command.name == name and command.help and callable(command.handler)


def test_session_dispatch_uses_the_commands_module(tmp_path):
    s, console, _ = _session(tmp_path, lines=["/help", "/quit", "never read"])
    assert s.run() == 0
    out = _text(console)
    assert "/benchmark" in out and "/examples" in out  # only the full table has these


def test_help_lists_commands(tmp_path):
    s, console, _ = _session(tmp_path)
    assert commands.dispatch(s, "/help") is True
    out = _text(console)
    for name in commands.COMMANDS:
        assert name in out
    assert "Anything else you type is a question" in _flat(out)


def test_quit_and_exit_end_the_session(tmp_path):
    s, _, _ = _session(tmp_path)
    assert commands.dispatch(s, "/quit") is False
    assert commands.dispatch(s, "/exit") is False
    assert commands.dispatch(s, "/QUIT") is False


def test_unknown_command_suggests_help(tmp_path):
    s, console, _ = _session(tmp_path)
    assert commands.dispatch(s, "/revew") is True
    assert commands.dispatch(s, "/zzzz") is True
    out = _text(console)
    assert out.count("Unknown command. Type /help.") == 2
    assert "Did you mean /review?" in out


# --- Review Focus 3: a command before any question ----------------------------------------------
@pytest.mark.parametrize("line", ["/trace", "/evidence", "/replay", "/export", "/open"])
def test_commands_before_any_question(tmp_path, repo, line):
    s, console, _ = _session(tmp_path, lines=[line])
    assert s.run() == 0
    out = _text(console)
    assert NO_ANALYSIS in out
    assert len([ln for ln in out.splitlines() if ln.strip()]) == 1  # one line
    assert "Traceback" not in out
    assert not (repo / "runs" / "cli-exports").exists()


def test_review_command_before_any_question(tmp_path):
    s, console, _ = _session(tmp_path, keys=["a"])
    assert commands.dispatch(s, "/review") is True
    assert NO_ANALYSIS in _text(console)
    assert s.read_key.prompts == []


def test_review_command_calls_the_session_review(tmp_path):
    s, _, _ = _session(tmp_path)
    seen = []
    s.review_last = lambda: seen.append("review")
    commands.dispatch(s, "/review")
    assert seen == ["review"]


# --- trace, evidence, replay, export ---------------------------------------------------------
def test_trace_shows_the_stored_trace(tmp_path):
    s, console, path = _session(tmp_path)
    analysis = _traced(s, path)
    commands.dispatch(s, "/trace")
    out = _text(console)
    assert analysis.analysis_id in out
    assert TRACED_QUESTION in _flat(out)
    assert "get_stock_history" in out and "LOAD_MARKET_DATA" in out
    assert "Final answer" in out


def test_trace_without_a_stored_trace(tmp_path):
    s, console, path = _session(tmp_path)
    _save_untraced(path, "WATCH")
    s.last_view = {"analysis_id": "a1", "reviewable": True}
    commands.dispatch(s, "/trace")
    assert "No trace was stored for this analysis." in _text(console)


def test_evidence_lists_the_last_view(tmp_path):
    s, console, path = _session(tmp_path)
    _traced(s, path)
    commands.dispatch(s, "/evidence")
    out = _text(console)
    assert "[E1]" in out and "THYAO closed at 300.0 on 2025-06-30." in _flat(out)


# --- /open: the last answer's page ---------------------------------------------------------------
OPEN_VIEW = {
    "analysis_id": "AN-open1",
    "question": "How did THYAO do?",
    "outcome_tr": "Watch",
    "answer": [[{"t": "Up "}, {"e": "E1", "committed": True, "card_id": "card-r1"}]],
    "cards": [{"card_id": "card-r1", "labels": ["E1"], "chart": None}],
    "evidence": [{"label": "E1", "committed": True, "sentence": "S", "card_id": "card-r1"}],
    "notices": [],
}


@pytest.fixture
def opened(monkeypatch):
    """``os.startfile`` and ``webbrowser.open`` recorded instead of opening anything."""
    import webbrowser

    seen: list[tuple[str, str]] = []
    monkeypatch.setattr(
        os, "startfile", lambda target: seen.append(("startfile", str(target))), raising=False
    )
    monkeypatch.setattr(webbrowser, "open", lambda uri: seen.append(("browser", uri)) or True)
    return seen


def _page(repo, name: str = "AN-open1.html"):
    return repo / "runs" / "cli-pages" / name


def _ends_with_page(target: str, name: str = "AN-open1.html") -> bool:
    return target.replace("\\", "/").endswith(f"runs/cli-pages/{name}")


def test_open_writes_the_missing_page_and_opens_it(tmp_path, repo, opened):
    s, console, _ = _session(tmp_path)
    s.last_view = dict(OPEN_VIEW)
    assert commands.dispatch(s, "/open") is True
    assert _page(repo).exists() and _page(repo, "AN-open1.card-r1.html").exists()
    assert len(opened) == 1 and _ends_with_page(opened[0][1])
    if sys.platform == "win32":
        assert opened[0][0] == "startfile"
    assert _text(console).strip() == "Opened runs/cli-pages/AN-open1.html"


def test_open_keeps_an_existing_page(tmp_path, repo, opened):
    s, _, _ = _session(tmp_path)
    s.last_view = dict(OPEN_VIEW)
    _page(repo).parent.mkdir(parents=True)
    _page(repo).write_text("already written", encoding="utf-8")
    commands.dispatch(s, "/open")
    assert _page(repo).read_text(encoding="utf-8") == "already written"
    assert len(opened) == 1 and _ends_with_page(opened[0][1])


def test_open_falls_back_to_the_browser(tmp_path, repo, opened, monkeypatch):
    def refused(target):
        raise OSError("no association")

    monkeypatch.setattr(os, "startfile", refused, raising=False)
    s, _, _ = _session(tmp_path)
    s.last_view = dict(OPEN_VIEW)
    commands.dispatch(s, "/open")
    assert len(opened) == 1 and opened[0][0] == "browser"
    assert opened[0][1] == _page(repo).resolve().as_uri()


def test_open_without_an_analysis_is_the_no_analysis_line(tmp_path, repo, opened):
    s, console, _ = _session(tmp_path)
    commands.dispatch(s, "/open")
    assert _text(console).strip() == commands.NO_ANALYSIS
    assert opened == [] and not _page(repo).parent.exists()


def test_open_without_a_record_id_opens_nothing(tmp_path, repo, opened):
    s, console, _ = _session(tmp_path)
    s.last_view = {**OPEN_VIEW, "analysis_id": None}
    commands.dispatch(s, "/open")
    assert _text(console).strip() == commands.NO_RECORD
    assert opened == [] and not _page(repo).parent.exists()


def test_open_when_the_page_cannot_be_written_is_one_line(tmp_path, repo, opened, monkeypatch):
    from bist_harness.cli import answer_page

    def broken(view, series, out_dir, *, source):
        raise OSError("disk full")

    monkeypatch.setattr(answer_page, "write", broken)
    s, console, _ = _session(tmp_path)
    s.last_view = dict(OPEN_VIEW)
    commands.dispatch(s, "/open")
    assert _text(console).strip() == "The answer page could not be written (OSError: disk full)"
    assert opened == []


def test_replay_shows_match(tmp_path, monkeypatch):
    s, console, path = _session(tmp_path)
    analysis = _traced(s, path)
    seen = []

    def fake(a):
        seen.append(a.analysis_id)
        return replay.ReplayResult(
            analysis_id=a.analysis_id,
            status="MATCH",
            snapshot_id="s1",
            current_snapshot_id="s1",
            today=None,
            replayed=len(a.tool_calls),
        )

    monkeypatch.setattr(commands.replay, "replay", fake)
    commands.dispatch(s, "/replay")
    out = _text(console)
    assert seen == [analysis.analysis_id]
    assert "MATCH" in out and "MISMATCH" not in out
    assert analysis.analysis_id in out


def test_replay_mismatch_lists_differences(tmp_path, monkeypatch):
    s, console, path = _session(tmp_path)
    _traced(s, path)

    def fake(a):
        return replay.ReplayResult(
            analysis_id=a.analysis_id,
            status="MISMATCH",
            snapshot_id="s1",
            current_snapshot_id="s2",
            today=None,
            replayed=1,
            differences=[replay.Difference(1, "get_stock_history", "r1", "r2", "changed output")],
        )

    monkeypatch.setattr(commands.replay, "replay", fake)
    commands.dispatch(s, "/replay")
    out = _text(console)
    assert "MISMATCH" in out and "changed output" in out and "Stock price" in out


def test_replay_skipped_for_model_unavailable(tmp_path, monkeypatch):
    s, console, path = _session(tmp_path)
    _save_untraced(path, "MODEL_UNAVAILABLE")
    s.last_view = {"analysis_id": "a1", "reviewable": False}
    monkeypatch.setattr(commands.replay, "replay", lambda a: pytest.fail("not replayable"))
    commands.dispatch(s, "/replay")
    assert "cannot be replayed" in _text(console)


def test_replay_failure_is_a_line_without_the_address(tmp_path, monkeypatch):
    s, console, path = _session(tmp_path)
    _traced(s, path)

    def boom(a):
        raise RuntimeError(f"down at {REMOTE_URL} now")

    monkeypatch.setattr(commands.replay, "replay", boom)
    commands.dispatch(s, "/replay")
    out = _text(console)
    assert "The replay could not be run." in out and "RuntimeError" in out
    assert "10.9.8.7" not in out and "Traceback" not in out


def test_replay_refused_while_a_job_runs(tmp_path, monkeypatch):
    s, console, path = _session(tmp_path)
    _traced(s, path)
    monkeypatch.setattr(commands.replay, "replay", lambda a: pytest.fail("must not run"))
    with s.runner.exclusive() as ok:
        assert ok
        commands.dispatch(s, "/replay")
    assert "An analysis is running" in _text(console)


def test_export_default_path(tmp_path, repo):
    s, console, path = _session(tmp_path)
    analysis = _traced(s, path)
    commands.dispatch(s, "/export")
    target = repo / "runs" / "cli-exports" / f"{analysis.analysis_id}.trace.json"
    assert target.is_file()
    data = json.loads(target.read_text(encoding="utf-8"))
    assert data["analysis_id"] == analysis.analysis_id
    assert data["question"] == TRACED_QUESTION
    assert f"runs/cli-exports/{analysis.analysis_id}.trace.json" in _flat(_text(console))


def test_export_to_a_given_path_inside_the_repo(tmp_path, repo):
    s, console, path = _session(tmp_path)
    analysis = _traced(s, path)
    commands.dispatch(s, "/export runs/mine/one.json")
    target = repo / "runs" / "mine" / "one.json"
    assert json.loads(target.read_text(encoding="utf-8"))["analysis_id"] == analysis.analysis_id
    assert "runs/mine/one.json" in _text(console)


@pytest.mark.parametrize(
    "where", ["../outside.json", "{outside}", "runs/../../escape.json", "src/code.py"]
)
def test_export_refuses_paths_outside_the_repo(tmp_path, repo, where):
    s, console, path = _session(tmp_path)
    _traced(s, path)
    outside = tmp_path / "elsewhere.json"
    commands.dispatch(s, "/export " + where.format(outside=outside))
    out = _text(console)
    assert "Export refused" in out
    assert not outside.exists()
    assert not (tmp_path / "outside.json").exists() and not (tmp_path / "escape.json").exists()
    assert not (repo / "src").exists()


def test_export_refuses_to_overwrite_an_existing_file(tmp_path, repo):
    s, console, path = _session(tmp_path)
    _traced(s, path)
    kept = repo / "runs" / "benchmark-1" / "benchmark.json"
    kept.parent.mkdir(parents=True)
    kept.write_text('{"keep": true}', encoding="utf-8")
    commands.dispatch(s, "/export runs/benchmark-1/benchmark.json")
    out = _flat(_text(console))
    assert "Export refused" in out and "runs/benchmark-1/benchmark.json already exists" in out
    assert kept.read_text(encoding="utf-8") == '{"keep": true}'


def test_export_may_overwrite_inside_cli_exports(tmp_path, repo):
    s, console, path = _session(tmp_path)
    analysis = _traced(s, path)
    commands.dispatch(s, "/export")
    commands.dispatch(s, "/export")  # the same analysis again: the default file is replaced
    mine = repo / "runs" / "cli-exports" / "mine.json"
    mine.write_text("old", encoding="utf-8")
    commands.dispatch(s, "/export runs/cli-exports/mine.json")
    out = _text(console)
    assert "Export refused" not in out
    assert out.count("Trace written to") == 3
    assert json.loads(mine.read_text(encoding="utf-8"))["analysis_id"] == analysis.analysis_id


def _link_dir(link, target) -> None:
    """A directory symlink, else (Windows without the privilege) a junction, else skip."""
    try:
        os.symlink(target, link, target_is_directory=True)
        return
    except (OSError, NotImplementedError):
        pass
    if sys.platform == "win32":
        try:
            import _winapi

            _winapi.CreateJunction(str(target), str(link))
            return
        except OSError:
            pass
    pytest.skip("this system cannot create a directory link")


def test_export_through_a_link_out_of_the_repo_is_refused(tmp_path, repo):
    s, console, path = _session(tmp_path)
    _traced(s, path)
    outside = tmp_path / "outside-dir"
    outside.mkdir()
    _link_dir(repo / "runs" / "link", outside)
    commands.dispatch(s, "/export runs/link/x.json")
    commands.dispatch(s, "/export runs/link/")
    out = _text(console)
    assert out.count("Export refused") == 2
    assert list(outside.iterdir()) == []


# --- report ----------------------------------------------------------------------------------
def test_report_writes_the_last_answer_from_its_record(tmp_path, repo, monkeypatch):
    from bist_harness.cli import report

    monkeypatch.setattr(report, "find_browser", lambda: None)
    s, console, path = _session(tmp_path)
    analysis = _traced(s, path)
    commands.dispatch(s, "/report")
    folder = repo / "runs" / "reports"
    text = (folder / f"{analysis.analysis_id}.txt").read_text(encoding="utf-8")
    assert (folder / f"{analysis.analysis_id}.html").is_file()
    assert TRACED_QUESTION in text and analysis.analysis_id in text
    first_words = analysis.answer.splitlines()[0].split("[")[0].strip()
    assert first_words and first_words in text
    out = _flat(_text(console))
    assert f"runs/reports/{analysis.analysis_id}.txt" in out
    assert "No PDF" in out


def test_report_page_is_the_full_answer_page_with_its_charts(tmp_path, repo, monkeypatch):
    from bist_harness.cli import report

    monkeypatch.setattr(report, "find_browser", lambda: None)
    s, console, path = _session(tmp_path)
    analysis = _traced(s, path)
    commands.dispatch(s, "/report")
    page = (repo / "runs" / "reports" / f"{analysis.analysis_id}.html").read_text(encoding="utf-8")
    # the page the terminal's "Open the full answer" link opens: view, price series, chart code
    assert 'id="view-data"' in page and 'id="series-data"' in page
    assert "Answer page" in page


def test_report_adds_the_trace_its_json_file_and_the_file_digest(tmp_path, repo, monkeypatch):
    import hashlib

    from bist_harness import trace_export
    from bist_harness.cli import report

    monkeypatch.setattr(report, "find_browser", lambda: None)
    s, console, path = _session(tmp_path)
    analysis = _traced(s, path)
    commands.dispatch(s, "/report")
    folder = repo / "runs" / "reports"
    raw = (folder / f"{analysis.analysis_id}.trace.json").read_bytes()
    conn = s.store()
    try:
        exported = trace_export.export_analysis(conn, analysis.analysis_id)
    finally:
        conn.close()
    assert json.loads(raw) == json.loads(json.dumps(exported))  # what /export writes
    page = (folder / f"{analysis.analysis_id}.html").read_text(encoding="utf-8")
    assert hashlib.sha256(raw).hexdigest() in page
    assert f"{analysis.analysis_id}.trace.json" in _flat(_text(console))


def test_report_names_the_date_the_data_runs_to(tmp_path, repo, monkeypatch):
    from bist_harness.cli import report

    monkeypatch.setattr(report, "find_browser", lambda: None)
    s, console, path = _session(tmp_path)
    s.runner.data_until = "2026-11-13"
    analysis = _traced(s, path)
    commands.dispatch(s, "/report")
    text = (repo / "runs" / "reports" / f"{analysis.analysis_id}.txt").read_text(encoding="utf-8")
    assert "2026-11-13" in text


def test_report_takes_a_stored_analysis_id(tmp_path, repo, monkeypatch):
    from bist_harness.cli import report

    monkeypatch.setattr(report, "find_browser", lambda: None)
    s, console, path = _session(tmp_path)
    analysis = _traced(s, path)
    s.last_view = None
    commands.dispatch(s, f"/report {analysis.analysis_id}")
    assert (repo / "runs" / "reports" / f"{analysis.analysis_id}.txt").is_file()


def test_report_of_an_unknown_id_writes_nothing(tmp_path, repo):
    s, console, _ = _session(tmp_path)
    commands.dispatch(s, "/report AN-nothere")
    assert "was not found in the records" in _text(console)
    assert not (repo / "runs" / "reports").exists()


def test_report_refuses_an_id_that_is_a_path(tmp_path, repo):
    s, console, _ = _session(tmp_path)
    commands.dispatch(s, "/report ../../evil")
    assert "not an analysis id" in _text(console)
    assert not (repo / "runs" / "reports").exists()


def test_report_without_an_answer_asks_for_one(tmp_path, repo):
    s, console, _ = _session(tmp_path)
    commands.dispatch(s, "/report")
    assert NO_ANALYSIS in _text(console)


# --- model -----------------------------------------------------------------------------------
def test_model_lists_sources_without_addresses(tmp_path):
    s, console, _ = _session(tmp_path)
    commands.dispatch(s, "/model")
    out = _text(console)
    assert "Remote machine" in out and "This computer" in out
    assert OTHER_TAG in out and "current" in out and "delivered" in out
    assert "unreachable" in out  # this computer's Ollama is down
    assert "10.9.8.7" not in out and "127.0.0.1" not in out and not IPV4.search(out)
    assert TAILNET not in out


def test_model_select_warns_when_not_delivered(tmp_path):
    s, console, _ = _session(tmp_path)
    commands.dispatch(s, f"/model remote {OTHER_TAG}")
    assert s.models.current() == ("remote", OTHER_TAG)
    out = _text(console)
    assert f"Not the delivered model: {OTHER_TAG}" in out
    assert "Remote machine" in out


def test_model_select_delivered(tmp_path):
    s, console, _ = _session(tmp_path)
    s.models.select("remote", OTHER_TAG)
    commands.dispatch(s, f"/model remote {model_card.DEPLOYED_TAG}")
    assert s.models.current() == ("remote", model_card.DEPLOYED_TAG)
    out = _text(console)
    assert "the delivered model" in out and "Not the delivered" not in out


def test_model_switch_checks_the_new_model_and_updates_the_status(tmp_path, monkeypatch):
    from bist_harness.cli import status

    s, console, _ = _session(tmp_path)
    seen = []

    def check(models, probe=None, *, now=None):
        seen.append(models.current())
        return status.ModelStatus("connected", 2.4)

    monkeypatch.setattr(status, "check", check)
    commands.dispatch(s, f"/model remote {OTHER_TAG}")
    assert seen == [("remote", OTHER_TAG)]
    assert s.model_status == status.ModelStatus("connected", 2.4)
    out = _text(console)
    assert "Connected" in out and "2.4 s" in out


def test_model_switch_that_does_not_answer_says_so(tmp_path, monkeypatch):
    from bist_harness.cli import status

    s, console, _ = _session(tmp_path)
    monkeypatch.setattr(status, "check", lambda *a, **k: status.ModelStatus("silent"))
    commands.dispatch(s, f"/model remote {OTHER_TAG}")
    assert s.model_status.state == "silent"
    out = _text(console)
    assert "did not answer" in out and "10.9.8.7" not in out


def test_failed_switch_keeps_the_old_status(tmp_path, monkeypatch):
    from bist_harness.cli import status

    s, _, _ = _session(tmp_path)
    s.model_status = status.ModelStatus("connected", 1.0)
    monkeypatch.setattr(status, "check", lambda *a, **k: pytest.fail("no check on a failed switch"))
    commands.dispatch(s, "/model remote nope:1b")
    assert s.model_status == status.ModelStatus("connected", 1.0)


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("/model nowhere x", "Unknown source"),
        ("/model remote nope:1b", "not available on Remote machine"),
        ("/model local x", "This computer is unreachable"),
        ("/model remote", "Usage: /model <source> <model>"),
    ],
)
def test_model_select_errors_are_friendly(tmp_path, line, expected):
    s, console, _ = _session(tmp_path)
    commands.dispatch(s, line)
    out = _text(console)
    assert expected in out
    assert s.models.current() == ("remote", model_card.DEPLOYED_TAG)
    assert "10.9.8.7" not in out and "Traceback" not in out


# --- Review Focus 4: --lock-model ------------------------------------------------------------
def test_locked_model_refuses_selection_but_lists(tmp_path):
    s, console, _ = _session(tmp_path, locked=True)
    commands.dispatch(s, f"/model remote {OTHER_TAG}")
    assert s.models.current() == ("remote", model_card.DEPLOYED_TAG)
    assert "Model is locked for the presentation" in _text(console)
    commands.dispatch(s, "/model")
    out = _text(console)
    assert "Remote machine" in out and OTHER_TAG in out


# --- benchmark, examples, facts, history, clear ------------------------------------------------
def test_benchmark_shows_the_latest(tmp_path, repo):
    bench = _bench(tmp_path / "bench")
    out_dir = repo / "runs" / "benchmark-20261129T000000Z"
    out_dir.mkdir()
    (out_dir / "benchmark.json").write_text(json.dumps(bench), encoding="utf-8")
    s, console, _ = _session(tmp_path)
    commands.dispatch(s, "/benchmark")
    out = _text(console)
    assert "bist-r16-e2" in out and "delivered" in out


def test_benchmark_none_yet(tmp_path, repo):
    s, console, _ = _session(tmp_path)
    commands.dispatch(s, "/benchmark")
    assert "No benchmark results yet." in _text(console)


def test_examples_lists_the_newest_folder(tmp_path, repo):
    _write_examples(repo, "examples-20261128T000000Z", ["Old question one?", "Old two?"])
    _write_examples(repo, "examples-20261129T000000Z", ["New question one?", "New two?"])
    s, console, _ = _session(tmp_path)
    commands.dispatch(s, "/examples")
    out = _text(console)
    assert "New question one?" in out and "New two?" in out
    assert "Old question one?" not in out
    assert "no model call" in out


def test_examples_n_shows_the_recorded_trace(tmp_path, repo):
    _write_examples(repo, "examples-20261129T000000Z", ["New question one?", "New two?"])
    s, console, _ = _session(tmp_path)
    commands.dispatch(s, "/examples 2")
    out = _text(console)
    assert "Recorded example (no model call)" in out
    assert "New two?" in out and "Recorded answer number 2." in out
    assert "get_index_history" in out and model_card.DEPLOYED_TAG in out
    assert "New question one?" not in out


@pytest.mark.parametrize("arg", ["9", "x"])
def test_examples_bad_number(tmp_path, repo, arg):
    _write_examples(repo, "examples-20261129T000000Z", ["Only one?"])
    s, console, _ = _session(tmp_path)
    commands.dispatch(s, f"/examples {arg}")
    out = _text(console)
    assert "/examples" in out and "Traceback" not in out
    assert "Recorded example (no model call)" not in out


def test_examples_none_recorded(tmp_path, repo):
    s, console, _ = _session(tmp_path)
    commands.dispatch(s, "/examples")
    assert "No recorded examples found." in _text(console)


def test_facts_shows_the_recorded_facts(tmp_path):
    s, console, _ = _session(tmp_path)
    commands.dispatch(s, "/facts")
    out = _text(console)
    assert "Project facts" in out and demo.FACTS[0][0] in out


def test_history_lists_this_session(tmp_path):
    s, console, _ = _session(tmp_path)
    commands.dispatch(s, "/history")
    assert "No questions yet" in _text(console)
    s.history.append(
        {"question": "Q one?", "outcome": "WATCH", "analysis_id": "AN-1", "seconds": 3.0}
    )
    commands.dispatch(s, "/history")
    out = _text(console)
    assert "Q one?" in out and "AN-1" in out


def test_clear_keeps_the_session(tmp_path):
    s, _, _ = _session(tmp_path)
    assert commands.dispatch(s, "/clear") is True


def test_a_failing_command_is_a_line_not_a_traceback(tmp_path, monkeypatch):
    s, console, _ = _session(tmp_path)

    def broken():
        raise OSError(f"disk trouble near {REMOTE_URL}")

    monkeypatch.setattr(commands.demo, "facts_text", broken)
    assert commands.dispatch(s, "/facts") is True
    out = _text(console)
    assert "OSError" in out and "10.9.8.7" not in out and "Traceback" not in out


# --- completion ------------------------------------------------------------------------------
def _complete(completer, text: str) -> list[str]:
    return [c.text for c in completer.get_completions(Document(text), CompleteEvent())]


def test_make_completer_returns_a_completer(tmp_path):
    s, _, _ = _session(tmp_path)
    assert isinstance(commands.make_completer(s), Completer)


def test_completer_command_names(tmp_path):
    s, _, _ = _session(tmp_path)
    c = commands.BistCompleter(s)
    found = _complete(c, "/re")
    assert "/review" in found and "/replay" in found
    assert "/help" not in found
    assert set(_complete(c, "/")) == set(commands.COMMANDS)
    assert _complete(c, "How did THYAO do") == []


def test_completer_model_sources_and_tags(tmp_path):
    s, _, _ = _session(tmp_path)
    c = commands.BistCompleter(s)
    assert _complete(c, "/model ") == ["remote", "local"]
    assert _complete(c, "/model re") == ["remote"]
    tags = _complete(c, "/model remote ")
    assert tags == [f"{model_card.DEPLOYED_TAG}:latest", OTHER_TAG]
    assert _complete(c, "/model remote qw") == [OTHER_TAG]
    assert _complete(c, "/model local ") == []  # down: nothing to offer


def test_completer_example_numbers(tmp_path, repo):
    _write_examples(repo, "examples-20261129T000000Z", ["A?", "B?", "C?"])
    s, _, _ = _session(tmp_path)
    c = commands.BistCompleter(s)
    assert _complete(c, "/examples ") == ["1", "2", "3"]
    assert _complete(c, "/examples 2") == ["2"]


def _spoil_examples(repo) -> None:
    """Examples 1-2 good, 3 not JSON, 4 JSON but not an object, 5 an object of the wrong shape."""
    folder = _write_examples(repo, "examples-20261129T000000Z", ["Good one?", "Good two?"])
    (folder / "E-03.trace.json").write_text("{not json", encoding="utf-8")
    (folder / "E-04.trace.json").write_text("[1, 2]", encoding="utf-8")
    bad = {"question": "Odd five?", "trail": 5, "tool_calls": 7, "model": 3}
    (folder / "E-05.trace.json").write_text(json.dumps(bad), encoding="utf-8")


def test_malformed_examples_are_not_offered(tmp_path, repo):
    _spoil_examples(repo)
    s, console, _ = _session(tmp_path)
    assert _complete(commands.BistCompleter(s), "/examples ") == ["1", "2", "5"]
    commands.dispatch(s, "/examples")
    commands.dispatch(s, "/examples 3")
    out = _text(console)
    assert "Good one?" in out and "Good two?" in out
    assert "n in 1, 2, 5" in _flat(out)
    assert "Traceback" not in out


@pytest.mark.parametrize("n", ["3", "4", "5"])
def test_a_malformed_example_is_one_line(tmp_path, repo, n):
    _spoil_examples(repo)
    s, console, _ = _session(tmp_path)
    assert commands.dispatch(s, f"/examples {n}") is True
    out = _text(console)
    assert len([ln for ln in out.splitlines() if ln.strip()]) == 1
    assert "Traceback" not in out and "Recorded example (no model call)" not in out


def test_no_tailnet_literal_in_the_module():
    source = commands.__file__
    with open(source, encoding="utf-8") as fh:
        text = fh.read()
    assert TAILNET not in text
    assert text.startswith(
        '"""CSE-481 Engineering Economics — Educational use only. Not investment advice.'
    )


def test_trace_shows_tokens(tmp_path):
    from bist_harness import trace_export
    from bist_harness.harness import trace_tokens

    s, console, path = _session(tmp_path)
    analysis = _traced(s, path)
    conn = db.connect(path)
    try:
        summary = trace_tokens.token_summary(
            trace_export.export_analysis(conn, analysis.analysis_id)
        )
    finally:
        conn.close()
    commands.dispatch(s, "/trace")
    out = _text(console)
    assert "Tokens" in out
    assert f"{summary['totals']['total']:,}" in out
