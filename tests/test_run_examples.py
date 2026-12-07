"""scripts/run_examples.py: offline run with a fake client; files, label, no address."""

import importlib.util
import json
from pathlib import Path

import pytest

from bist_harness.errors import LLMUnavailableError

from .test_machine import FakeTools, ScriptedClient, price_summary_script

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://gateway.example.test:11434"
HOST = "gateway.example.test"


def _load():
    spec = importlib.util.spec_from_file_location("run_examples", ROOT / "scripts/run_examples.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(autouse=True)
def fake_endpoint(monkeypatch):
    monkeypatch.setenv("BIST_LLM_BASE_URL", BASE)


QUESTIONS = [
    {
        "id": "T-1",
        "scenario": "PRICE_SUMMARY",
        "lang": "en",
        "question": "How did THYAO do from 2025-01-02 to 2025-06-30?",
    },
    {
        "id": "T-2",
        "scenario": "PRICE_SUMMARY",
        "lang": "en",
        "question": "How did THYAO do from 2025-01-02 to 2025-06-30?",
    },
]


class Flaky:
    """First call: error text that carries the address (URL and bare host); later calls delegate."""

    def __init__(self, inner, fails):
        self.inner, self.fails, self.model = inner, fails, inner.model

    def chat(self, *a, **k):
        if self.fails:
            self.fails -= 1
            raise LLMUnavailableError(f"cannot reach {BASE}/api/chat on {HOST}")
        return self.inner.chat(*a, **k)


def test_files_label_summary_and_no_address(tmp_path):
    mod = _load()
    clients = iter([ScriptedClient(*price_summary_script()), Flaky(ScriptedClient(), 99)])
    out = mod.run_examples(
        QUESTIONS,
        out_dir=tmp_path / "ex",
        make_client=lambda: next(clients, None) or Flaky(ScriptedClient(), 99),
        call_tool=FakeTools(),
        today="2026-11-28",
    )
    files = {p.name for p in out.iterdir()}
    assert {"T-1.trace.json", "summary.md", "README.md", "store.sqlite"} <= files
    trace = json.loads((out / "T-1.trace.json").read_text(encoding="utf-8"))
    assert trace["label"] == "descriptive demonstration"
    summary = (out / "summary.md").read_text(encoding="utf-8")
    assert "| T-1 | PRICE_SUMMARY | en |" in summary and "| T-2 |" in summary
    assert "MODEL_UNAVAILABLE" in summary and "retried once" in summary
    assert "not the pre-registered test result" in (out / "README.md").read_text(encoding="utf-8")
    for p in out.iterdir():
        if p.name == "store.sqlite":
            continue
        text = p.read_text(encoding="utf-8")
        assert HOST not in text and BASE not in text, p.name


def test_address_in_content_fails_loudly(tmp_path):
    mod = _load()
    with pytest.raises(RuntimeError):
        mod.assert_clean({"x.md": f"see {HOST}"}, [BASE, HOST])


def test_address_in_the_store_fails_loudly(tmp_path):
    mod = _load()
    row = {**QUESTIONS[0], "question": f"How did THYAO do? ({HOST})"}
    with pytest.raises(RuntimeError, match="store.sqlite") as caught:
        mod.run_examples(
            [row],
            out_dir=tmp_path / "ex",
            make_client=lambda: ScriptedClient(*price_summary_script()),
            call_tool=FakeTools(),
            today="2026-11-28",
        )
    assert HOST not in str(caught.value)


def test_question_notes_are_disclosed_in_summary_and_readme(tmp_path):
    mod = _load()
    note = "Rephrased once after an earlier run."
    rows = [{**QUESTIONS[0], "note": note}, QUESTIONS[1]]
    out = mod.run_examples(
        rows,
        out_dir=tmp_path / "ex",
        make_client=lambda: ScriptedClient(*price_summary_script()),
        call_tool=FakeTools(),
        today="2026-11-28",
    )
    for name in ("summary.md", "README.md"):
        text = (out / name).read_text(encoding="utf-8")
        assert f"- T-1: {note}" in text and "T-2:" not in text.split("Question notes")[1]


def test_a_stored_error_never_holds_the_address(tmp_path):
    mod = _load()
    out = mod.run_examples(
        QUESTIONS[:1],
        out_dir=tmp_path / "ex",
        make_client=lambda: Flaky(ScriptedClient(), 99),
        call_tool=FakeTools(),
        today="2026-11-28",
    )
    blob = (out / "store.sqlite").read_bytes().decode("utf-8", "ignore").lower()
    assert HOST.lower() not in blob and BASE.lower() not in blob
    for p in out.iterdir():
        if p.name != "store.sqlite":
            text = p.read_text(encoding="utf-8").lower()
            assert HOST.lower() not in text and BASE.lower() not in text, p.name
    # The export scrub and the error_detail scrub of an exception that escapes the machine.
    bad = mod.secrets()
    assert HOST not in json.dumps(mod.scrub({"error_detail": f"x {BASE} {HOST}"}, bad))


def test_summary_and_readme_name_the_git_commit_and_dirty_flag(tmp_path):
    mod = _load()
    out = mod.run_examples(
        QUESTIONS[:1],
        out_dir=tmp_path / "ex",
        make_client=lambda: ScriptedClient(*price_summary_script()),
        call_tool=FakeTools(),
        today="2026-11-28",
        state={"commit": "abc1234", "dirty": True},
    )
    for name in ("summary.md", "README.md"):
        text = (out / name).read_text(encoding="utf-8")
        assert "git commit abc1234, working tree dirty" in text, name


def test_code_state_reads_the_repo():
    state = _load().code_state()
    assert state["commit"] != "" and isinstance(state["dirty"], bool)


def test_examples_take_the_planned_path_like_the_ui(monkeypatch):
    """The examples must run the path the CLI and UI run (``demo.live_planned``)."""
    module = _load()
    seen = []

    def spy(question, **kwargs):
        seen.append(kwargs.get("planned"))
        raise LLMUnavailableError("offline")

    monkeypatch.setattr(module.demo, "run_question", spy)
    monkeypatch.delenv(module.demo.PLANNED_PATH_ENV, raising=False)  # conftest sets "0"
    row = QUESTIONS[0]
    module._attempt(row, lambda: None, None, None, "2026-11-28")
    monkeypatch.setenv(module.demo.PLANNED_PATH_ENV, "0")
    module._attempt(row, lambda: None, None, None, "2026-11-28")
    assert seen == [True, False]


def test_the_code_line_names_the_harness_path(monkeypatch):
    mod = _load()
    monkeypatch.setenv(mod.demo.PLANNED_PATH_ENV, "0")
    assert "Harness path: scenario path (BIST_PLANNED_PATH=0)." in mod.code_line(mod.code_state())
    monkeypatch.delenv(mod.demo.PLANNED_PATH_ENV)
    line = mod.code_line(mod.code_state())
    assert "Harness path: plan-first path (the CLI and UI default)." in line
    assert "Harness path" not in mod.code_line({"commit": "abc1234", "dirty": False})
