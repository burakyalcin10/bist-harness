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
    """First call: error text that carries the address; later calls delegate."""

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
