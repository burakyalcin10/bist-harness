"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The model choice behind the UI's model picker: two sources (the remote gateway and this
computer's Ollama), a selected (source, model), listings without addresses.
"""

from __future__ import annotations

import json

import pytest

from bist_harness.ui import models


class FakeClient:
    def __init__(self, base_url, model, *, timeout_s, api, names=None, exc=None):
        self.base_url, self.model, self.timeout_s, self.api = base_url, model, timeout_s, api
        self._names, self._exc = names, exc

    def list_models(self):
        if self._exc:
            raise self._exc
        return list(self._names or [])


def _choice(remote=("bist-r16-e2", "bist-base-9b:latest"), local=("wsp-defect-w2",), down=()):
    built = []

    def factory(base_url, model, *, timeout_s, api):
        source = "remote" if base_url == "https://remote.test" else "local"
        names = remote if source == "remote" else local
        exc = OSError("down") if source in down else None
        client = FakeClient(base_url, model, timeout_s=timeout_s, api=api, names=names, exc=exc)
        built.append(client)
        return client

    sources = [
        models.Source("remote", "Uzak makine", "https://remote.test", "openai"),
        models.Source("local", "Bu bilgisayar", "http://127.0.0.1:11434", "ollama"),
    ]
    return models.ModelChoice(sources, "remote", "bist-r16-e2", client_factory=factory), built


def test_listing_names_sources_and_models_without_addresses():
    choice, _ = _choice()
    listing = choice.listing()
    assert listing["current"] == {"source": "remote", "model": "bist-r16-e2"}
    assert [s["id"] for s in listing["sources"]] == ["remote", "local"]
    remote, local = listing["sources"]
    assert remote == {
        "id": "remote",
        "label": "Uzak makine",
        "state": "ready",
        "models": ["bist-r16-e2", "bist-base-9b:latest"],
    }
    assert local["models"] == ["wsp-defect-w2"]
    text = json.dumps(listing)
    assert "remote.test" not in text and "127.0.0.1" not in text and "://" not in text


def test_a_down_source_lists_no_models():
    choice, _ = _choice(down=("local",))
    local = choice.listing()["sources"][1]
    assert local["state"] == "down" and local["models"] == []


def test_select_switches_client_and_probe():
    choice, built = _choice()
    choice.select("local", "wsp-defect-w2")
    assert choice.current() == ("local", "wsp-defect-w2")
    assert choice.label() == "wsp-defect-w2"
    client = choice.client()
    assert (client.base_url, client.model, client.api) == (
        "http://127.0.0.1:11434",
        "wsp-defect-w2",
        "ollama",
    )
    assert client.timeout_s == models.CHAT_TIMEOUT_S
    assert choice.probe() == "ready"
    assert built[-1].timeout_s == models.PROBE_TIMEOUT_S


def test_model_with_latest_suffix_is_accepted():
    choice, _ = _choice(remote=("bist-r16-e2:latest",))
    choice.select("remote", "bist-r16-e2")
    assert choice.probe() == "ready"


@pytest.mark.parametrize(
    ("source", "model", "code"),
    [("nowhere", "x", "unknown_source"), ("remote", "not-there", "unknown_model")],
)
def test_select_rejects_unknown_source_or_model(source, model, code):
    choice, _ = _choice()
    with pytest.raises(ValueError, match=code):
        choice.select(source, model)
    assert choice.current() == ("remote", "bist-r16-e2")


def test_select_on_a_down_source_is_rejected():
    choice, _ = _choice(down=("local",))
    with pytest.raises(ValueError, match="source_down"):
        choice.select("local", "wsp-defect-w2")


def test_probe_states():
    choice, _ = _choice(remote=("other",))
    assert choice.probe() == "missing"
    choice, _ = _choice(down=("remote",))
    assert choice.probe() == "down"
