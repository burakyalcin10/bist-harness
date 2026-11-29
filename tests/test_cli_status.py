"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The model connection check of ``bist`` (a real one-word answer, not only the model list) and the
bottom toolbar that keeps the model and its state on screen. No network: fake clients.
"""

from __future__ import annotations

from bist_harness.cli import status
from bist_harness.harness import model_card
from bist_harness.ui.models import ModelChoice, Source

SECRET_URL = "http://secret-gpu-host:11434"
OTHER_TAG = "qwen3.5:9b"


class _Client:
    def __init__(self, names, *, down=False, answer=True, interrupt=False):
        self.names, self.down, self.answer, self.interrupt = names, down, answer, interrupt
        self.chats: list[list[dict]] = []

    def list_models(self):
        if self.down:
            raise ConnectionError(f"cannot reach {SECRET_URL}")
        return list(self.names)

    def chat(self, messages, tools=None, **kw):
        self.chats.append(messages)
        if self.interrupt:
            raise KeyboardInterrupt
        if not self.answer:
            raise TimeoutError(f"no answer from {SECRET_URL}")
        return object()


def _models(**client_kw) -> tuple[ModelChoice, list[_Client]]:
    made: list[_Client] = []

    def factory(base_url, model, *, timeout_s, api):
        client = _Client([f"{model_card.DEPLOYED_TAG}:latest", OTHER_TAG], **client_kw)
        made.append(client)
        return client

    choice = ModelChoice(
        [Source("remote", "Remote machine", SECRET_URL, "ollama")],
        "remote",
        model_card.DEPLOYED_TAG,
        client_factory=factory,
    )
    return choice, made


def _clock(*times):
    it = iter(times)
    return lambda: next(it)


# --- the check ---------------------------------------------------------------------------------
def test_connected_after_a_real_answer_with_its_time():
    models, made = _models()
    result = status.check(models, now=_clock(10.0, 11.84))
    assert result == status.ModelStatus("connected", 1.8)
    assert any(c.chats == [status.HELLO] for c in made)  # a real chat, not only the list


def test_listed_but_silent_model_is_not_connected():
    models, _ = _models(answer=False)
    assert status.check(models, now=_clock(0.0, 1.0)).state == "silent"


def test_down_or_missing_skips_the_chat():
    models, made = _models(down=True)
    assert status.check(models).state == "down"
    assert all(c.chats == [] for c in made)
    models, made = _models()
    models.select("remote", OTHER_TAG)
    assert status.check(models, probe=lambda: "missing").state == "missing"
    assert all(c.chats == [] for c in made)


def test_ctrl_c_skips_the_check_instead_of_quitting():
    models, _ = _models(interrupt=True)
    assert status.check(models, now=_clock(0.0, 1.0)).state == "skipped"


def test_probe_is_injectable():
    models, made = _models()
    assert status.check(models, probe=lambda: "down").state == "down"
    assert made == []


# --- the toolbar -------------------------------------------------------------------------------
def _bar(models, model_status, *, today="2026-11-28", locked=False) -> str:
    return "".join(text for _, text in status.toolbar(models, model_status, today, locked))


def test_toolbar_shows_model_source_state_and_date():
    models, _ = _models()
    bar = _bar(models, status.ModelStatus("connected", 1.8))
    assert model_card.DEPLOYED_TAG in bar and "Remote machine" in bar
    assert "connected" in bar and "1.8 s" in bar
    assert "delivered model" in bar and "2026-11-28" in bar
    assert "secret-gpu-host" not in bar and "11434" not in bar


def test_toolbar_follows_a_model_switch_and_warns():
    models, _ = _models()
    models.select("remote", OTHER_TAG)
    bar = _bar(models, status.ModelStatus("connected", 0.4), locked=True)
    assert OTHER_TAG in bar and "not the delivered model" in bar and "locked" in bar


def test_toolbar_state_words():
    models, _ = _models()
    words = {
        "silent": "not answering",
        "down": "unreachable",
        "missing": "not on this source",
        "skipped": "not checked",
        "unknown": "not checked",
    }
    for state, word in words.items():
        assert word in _bar(models, status.ModelStatus(state)), state


def test_toolbar_styles_are_prompt_toolkit_classes():
    models, _ = _models()
    fragments = status.toolbar(models, status.ModelStatus("down"), "2026-11-28", False)
    assert all(style == "" or style.startswith("class:") for style, _ in fragments)
    assert any("bad" in style for style, text in fragments if "unreachable" in text)
    style = status.toolbar_style()
    assert style is not None  # a prompt_toolkit Style built from the terminal palette


# --- the startup sequence under the logo ------------------------------------------------------
def _console():
    from rich.console import Console

    return Console(record=True, width=120, color_system=None, force_terminal=False)


def _startup(console, *, probe="ready", chat=True, color=False, **kw):
    models, _ = _models()
    return status.startup(
        console,
        model=model_card.DEPLOYED_TAG,
        source_label="Remote machine",
        probe=lambda: probe,
        client_factory=models.client,
        chat=chat,
        color=color,
        **kw,
    )


def test_startup_shows_each_step_in_order_then_ready(monkeypatch):
    monkeypatch.setattr(status, "handshake", lambda client: status.ModelStatus("connected", 9.2))
    console = _console()
    result = _startup(console)
    out = console.export_text()
    assert result == status.ModelStatus("connected", 9.2)
    order = ["Reaching Remote machine", "Remote machine reachable", "answered in 9.2 s", "Ready"]
    positions = [out.index(word) for word in order]
    assert positions == sorted(positions)
    assert "secret-gpu-host" not in out


def test_startup_stops_at_an_unreachable_source(monkeypatch):
    monkeypatch.setattr(status, "handshake", lambda client: __import__("pytest").fail("no chat"))
    console = _console()
    assert _startup(console, probe="down").state == "down"
    out = console.export_text()
    assert "unreachable" in out and "/examples" in out and "Ready" not in out


def test_startup_names_a_missing_model(monkeypatch):
    console = _console()
    assert _startup(console, probe="missing").state == "missing"
    assert "not on Remote machine" in console.export_text()


def test_startup_without_chat_for_ask_mode(monkeypatch):
    monkeypatch.setattr(status, "handshake", lambda client: __import__("pytest").fail("no chat"))
    console = _console()
    assert _startup(console, chat=False).state == "ready"
    assert "Ready" not in console.export_text()


def test_startup_says_when_the_model_does_not_answer(monkeypatch):
    monkeypatch.setattr(status, "handshake", lambda client: status.ModelStatus("silent"))
    console = _console()
    assert _startup(console).state == "silent"
    out = console.export_text()
    assert "did not answer" in out and "/examples" in out


def test_ctrl_c_while_waiting_skips_and_the_session_still_opens(monkeypatch):
    import threading

    release = threading.Event()

    def slow(client):
        release.wait(5)
        return status.ModelStatus("connected", 5.0)

    def interrupt(elapsed):
        raise KeyboardInterrupt

    monkeypatch.setattr(status, "handshake", slow)
    console = _console()
    try:
        assert _startup(console, on_wait=interrupt).state == "skipped"
    finally:
        release.set()
    assert "skipped" in console.export_text()


def test_steps_are_paced_only_in_colour(monkeypatch):
    monkeypatch.setattr(status, "handshake", lambda client: status.ModelStatus("connected", 0.1))
    naps = []
    _startup(_console(), color=False, sleep=naps.append)
    assert naps == []
    _startup(_console(), color=True, sleep=naps.append)
    assert naps and all(0 < nap <= status.PACE_S for nap in naps)
