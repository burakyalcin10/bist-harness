"""Full trace of an analysis: every model call with its exact messages, parameters and
timestamps, plus a timestamp for every state and tool call.

``TracingClient`` wraps a chat client (transparent to everything else that uses it);
``TraceRecorder.on_event`` is chained into the harness observer. Nothing here changes a
prompt or a harness decision. Every string is scrubbed of the model endpoint address before
it is stored (``scrub``).
"""

from __future__ import annotations

import dataclasses
import json
import re
import sqlite3
import sys
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from urllib.parse import urlsplit

from bist_harness.config import Settings

TRACE_VERSION = 1
PLACEHOLDER = "<model-endpoint>"
# The defaults of ``OllamaClient.chat`` (llm/client.py), recorded when a caller omits them.
CLIENT_DEFAULTS = {
    "temperature": 0.0,
    "seed": 42,
    "think": False,
    "response_format": None,
    "num_ctx": None,
}

TRACES_SQL = """
CREATE TABLE IF NOT EXISTS traces (
    analysis_id TEXT PRIMARY KEY,
    trace_json  TEXT NOT NULL
)
"""


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def _address_forms(url: str) -> set[str]:
    url = url.strip()
    found = {url, url.rstrip("/")}
    parts = urlsplit(url)
    if parts.hostname:
        found.add(parts.hostname)
    if parts.netloc:
        found.add(parts.netloc)
    return {f for f in found if f.strip()}


def client_secrets(client) -> list[str]:
    """The wrapped client's own base URL (OllamaClient keeps it on its httpx client)."""
    url = getattr(client, "base_url", None) or getattr(
        getattr(client, "_http", None), "base_url", None
    )
    return sorted(_address_forms(str(url)) - {""}, key=len, reverse=True) if url else []


def configured_secrets(extra: list[str] | None = None) -> list[str]:
    """The configured base URL and its host (and host:port), plus ``extra``, longest first."""
    found = _address_forms(Settings.from_env().llm_base_url) | set(extra or [])
    return sorted((s for s in found if s and s.strip()), key=len, reverse=True)


def scrub(value, secrets: list[str] | None = None):
    """A copy of ``value`` with every secret in every string (and dict key) replaced."""
    secrets = configured_secrets() if secrets is None else secrets
    secrets = [s for s in secrets if s and s.strip()]  # an empty one would match everywhere
    if not secrets:
        return value
    pattern = re.compile("|".join(re.escape(s) for s in secrets), re.IGNORECASE)

    def walk(item):
        if isinstance(item, str):
            return pattern.sub(PLACEHOLDER, item)
        if isinstance(item, dict):
            return {walk(k) if isinstance(k, str) else k: walk(v) for k, v in item.items()}
        if isinstance(item, list | tuple):
            return [walk(v) for v in item]
        return item

    return walk(value)


def _plain(value):
    """JSON-safe deep copy (the exact content, frozen at call time)."""
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


SURFACES = (None, "cli", "ui")  # who asked: the terminal app, the web page, or neither


class TraceRecorder:
    def __init__(self, secrets: list[str] | None = None, *, surface: str | None = None):
        if surface not in SURFACES:
            raise ValueError(f"unknown surface {surface!r}; expected one of {SURFACES}")
        self.secrets = secrets
        self.surface = surface
        self.extra_secrets: list[str] = []  # e.g. the wrapped client's own address
        self.calls: list[dict] = []
        self.events: list[dict] = []
        self.t_start = now()
        self._lock = threading.Lock()

    def record_call(self, entry: dict) -> None:
        with self._lock:
            self.calls.append(entry)

    def on_event(self, kind: str, payload: object) -> None:
        """Timestamp a ``("state", StateRecord)`` or ``("call", ToolCallRecord)`` event."""
        data = _plain(dataclasses.asdict(payload)) if dataclasses.is_dataclass(payload) else {}
        with self._lock:
            self.events.append({"kind": kind, "t": now(), **data})

    def chain(self, observer: Callable[[str, object], None] | None):
        """An observer that feeds this recorder and then the existing one."""

        def both(kind, payload):
            try:
                self.on_event(kind, payload)
            finally:
                if observer is not None:
                    observer(kind, payload)

        return both

    def payload(self) -> dict:
        return {
            "trace_version": TRACE_VERSION,
            "surface": self.surface,
            "t_start": self.t_start,
            "t_end": now(),
            "calls": self.calls,
            "events": self.events,
        }

    def _secrets(self) -> list[str]:
        base = self.secrets if self.secrets is not None else configured_secrets()
        return sorted(set(base) | set(self.extra_secrets), key=len, reverse=True)

    def save(self, analysis_id: str, conn: sqlite3.Connection) -> None:
        """Write the scrubbed trace row; never lets a storage problem touch the analysis."""
        try:
            text = json.dumps(scrub(self.payload(), self._secrets()), ensure_ascii=False)
            with conn:
                conn.execute(TRACES_SQL)
                conn.execute(
                    "INSERT INTO traces (analysis_id, trace_json) VALUES (?, ?) "
                    "ON CONFLICT(analysis_id) DO UPDATE SET trace_json = excluded.trace_json",
                    (analysis_id, text),
                )
        except Exception as exc:  # noqa: BLE001 - tracing must never break an analysis
            print(f"warning: trace not saved ({type(exc).__name__})", file=sys.stderr)


class TracingClient:
    """Same ``chat`` and ``list_models`` as ``OllamaClient``; records every chat call."""

    def __init__(self, inner, recorder: TraceRecorder):
        self._inner = inner
        self._recorder = recorder
        recorder.extra_secrets = client_secrets(inner)

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def list_models(self):
        return self._inner.list_models()

    def chat(self, messages, tools=None, **kwargs):
        # What the caller passed is forwarded untouched; the record shows the effective values
        # (the client's own defaults, ``CLIENT_DEFAULTS``, where the caller passed nothing).
        effective = {**CLIENT_DEFAULTS, **kwargs}
        entry = {
            "t_start": now(),
            "model": getattr(self._inner, "model", None),
            "api": getattr(self._inner, "api", None),
            "params": _plain(effective),
            "messages": _plain(list(messages)),
            "tools": [(t.get("function") or {}).get("name", t.get("name")) for t in (tools or [])],
        }
        try:
            result = self._inner.chat(messages, tools, **kwargs)
        except Exception as exc:
            entry["t_end"] = now()
            entry["error"] = f"{type(exc).__name__}: {exc}"
            self._recorder.record_call(entry)
            raise
        entry["t_end"] = now()
        entry["response"] = {
            "content": result.content,
            "tool_calls": [
                {"name": c.name, "arguments": _plain(c.arguments)} for c in result.tool_calls
            ],
        }
        entry["tokens"] = {
            "prompt": result.prompt_tokens,
            "completion": result.completion_tokens,
        }
        self._recorder.record_call(entry)
        return result
