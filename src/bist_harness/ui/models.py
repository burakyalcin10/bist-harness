"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The model picker's state: the sources a model can come from (the remote, device-filtered
gateway and this computer's Ollama), the selected (source, model), and listings for the page.

A listing never carries an address: sources go out by id and Turkish label only. Each call to
``client()`` builds a fresh chat client for the current choice, so a job keeps the model it
started with even if the choice changes while it runs.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

CHAT_TIMEOUT_S = 300.0
PROBE_TIMEOUT_S = 5.0
LOCAL_OLLAMA_URL = "http://127.0.0.1:11434"


@dataclass(frozen=True)
class Source:
    id: str
    label: str
    base_url: str
    api: str


def _has(names: list[str], model: str) -> bool:
    return model in names or f"{model}:latest" in names


class ModelChoice:
    def __init__(
        self,
        sources: list[Source],
        source_id: str,
        model: str,
        *,
        client_factory: Callable[..., Any],
    ) -> None:
        self._sources = {s.id: s for s in sources}
        self._order = [s.id for s in sources]
        self._factory = client_factory
        self._lock = threading.Lock()
        self._current = (source_id, model)

    def current(self) -> tuple[str, str]:
        with self._lock:
            return self._current

    def label(self) -> str:
        return self.current()[1]

    def source_label(self, source_id: str) -> str:
        return self._sources[source_id].label

    def _client_for(self, source_id: str, model: str, timeout_s: float):
        s = self._sources[source_id]
        return self._factory(s.base_url, model, timeout_s=timeout_s, api=s.api)

    def client(self):
        """A chat client for the current choice."""
        source_id, model = self.current()
        return self._client_for(source_id, model, CHAT_TIMEOUT_S)

    def _names(self, source_id: str) -> list[str]:
        return list(self._client_for(source_id, "", PROBE_TIMEOUT_S).list_models())

    def probe(self) -> str:
        """``ready`` / ``missing`` / ``down`` for the current choice."""
        source_id, model = self.current()
        try:
            names = self._client_for(source_id, model, PROBE_TIMEOUT_S).list_models()
        except Exception:  # noqa: BLE001 - any failure means the model is unreachable
            return "down"
        return "ready" if _has(names, model) else "missing"

    def listing(self) -> dict:
        sources = []
        for source_id in self._order:
            try:
                names, state = self._names(source_id), "ready"
            except Exception:  # noqa: BLE001 - an unreachable source lists nothing
                names, state = [], "down"
            label = self._sources[source_id].label
            sources.append({"id": source_id, "label": label, "state": state, "models": names})
        source_id, model = self.current()
        return {"current": {"source": source_id, "model": model}, "sources": sources}

    def select(self, source_id: str, model: str) -> None:
        """Switch to ``model`` on ``source_id``; ``ValueError`` with a code when it cannot."""
        if source_id not in self._sources:
            raise ValueError("unknown_source")
        try:
            names = self._names(source_id)
        except Exception:  # noqa: BLE001
            raise ValueError("source_down") from None
        if not _has(names, model):
            raise ValueError("unknown_model")
        with self._lock:
            self._current = (source_id, model)
