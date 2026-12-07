"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The local UI server: a stdlib ``ThreadingHTTPServer`` bound to 127.0.0.1 only. It serves the
static page and a small JSON/SSE API (design spec sections 3.2 and 10). It never reports the
model server address.
"""

from __future__ import annotations

import base64
import dataclasses
import hashlib
import json
import re
import sqlite3
import sys
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from .. import demo
from ..config import REPO_ROOT
from ..eval import benchmark
from ..harness import model_card, replay, review, session
from ..harness.machine import MODEL_UNAVAILABLE, _failure
from ..harness.trace_tokens import token_summary
from ..trace_export import LABEL_FROM, export_analysis, list_traces
from . import labels, series, view
from .jobs import Busy, JobRunner
from .models import ModelChoice

_TRACE_ID = re.compile(r"AN-[0-9a-f]{12}")
STATIC = Path(__file__).resolve().parent / "static"
MAX_BODY = 16 * 1024
MAX_QUESTION = 2000  # a multi-part question (periods, metrics, comparison) runs past 500
PROBE_TTL = 20.0
KEEPALIVE_S = 15.0
MODEL_STATES = ("ready", "missing", "down", "unknown")
DB_BUSY = "The database is busy, try again shortly."
REPLAY_FAILED = "The replay could not be run."

CSP = (
    "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
    "connect-src 'self'; font-src 'self'; frame-ancestors 'none'"
)
NO_BENCHMARK = (
    '<!doctype html><html lang="en"><head><meta charset="utf-8">'
    "<title>Benchmark</title></head><body><main>"
    '<p><a href="/">Back to the harness</a></p><p>No benchmark results yet.</p>'
    "</main></body></html>"
)
_STYLE_BLOCK = re.compile(r"<style>(.*?)</style>", re.S)
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".woff2": "font/woff2",
    ".txt": "text/plain; charset=utf-8",
}
_DISCONNECTS = (ConnectionAbortedError, BrokenPipeError, ConnectionResetError)


def _replay_payload(result: replay.ReplayResult) -> dict:
    """The replay result with the names the page shows (raw fields kept)."""
    payload = dataclasses.asdict(result)
    for diff in payload["differences"]:
        diff["tool_tr"] = labels.TOOL_TR.get(diff["tool"], diff["tool"])
    payload["snapshot_problems_tr"] = [
        labels.snapshot_problem_tr(p) for p in payload["snapshot_problems"]
    ]
    return payload


class UIServer(ThreadingHTTPServer):
    allow_reuse_address = False  # on Windows a second instance must not share the port
    daemon_threads = True

    def __init__(
        self,
        address,
        *,
        runner: JobRunner,
        model_label: str,
        today: str,
        constrained_tools: bool,
        model_probe: Callable[[], str],
        store: Callable[[], sqlite3.Connection],
        models: ModelChoice | None = None,
        lock_model: bool = False,
        runs_root: Path | None = None,
    ) -> None:
        super().__init__(address, _Handler)
        self.runs_root = runs_root if runs_root is not None else REPO_ROOT / "runs"
        self.runner = runner
        self._model_label = model_label
        self.models = models
        self.lock_model = lock_model
        self.today = today
        self.constrained_tools = constrained_tools
        self.store = store
        self._probe = model_probe
        self._probe_lock = threading.Lock()
        self._probed: tuple[float, str] | None = None

    @property
    def model_label(self) -> str:
        return self.models.label() if self.models else self._model_label

    def source_label(self) -> str | None:
        if self.models is None:
            return None
        source_id = self.models.current()[0]
        return self.models.source_label(source_id)

    def delivered(self) -> bool:
        """Is the selected model the delivered one (``model_card.DEPLOYED_TAG``)?"""
        tag = self.model_label
        return tag.removesuffix(":latest") == model_card.DEPLOYED_TAG

    def forget_probe(self) -> None:
        with self._probe_lock:
            self._probed = None

    def model_state(self) -> str:
        """The cached model probe result (20 s); a failing probe counts as ``down``."""
        with self._probe_lock:
            now = time.monotonic()
            if self._probed is None or now - self._probed[0] > PROBE_TTL:
                try:
                    state = self.models.probe() if self.models else self._probe()
                except Exception:  # noqa: BLE001 - any failure means the model is unreachable
                    state = "down"
                if state not in MODEL_STATES:
                    state = "unknown"
                self._probed = (time.monotonic(), state)
            return self._probed[1]


def make_server(
    *,
    runner: JobRunner,
    model_label: str,
    today: str,
    constrained_tools: bool,
    model_probe: Callable[[], str],
    store: Callable[[], sqlite3.Connection],
    port: int = 8765,
    models: ModelChoice | None = None,
    lock_model: bool = False,
) -> UIServer:
    """The server, bound to 127.0.0.1 only; ``OSError`` when the port is taken."""
    return UIServer(
        ("127.0.0.1", port),
        runner=runner,
        model_label=model_label,
        today=today,
        constrained_tools=constrained_tools,
        model_probe=model_probe,
        store=store,
        models=models,
        lock_model=lock_model,
    )


class _Handler(BaseHTTPRequestHandler):
    server: UIServer
    server_version = "BISTHarnessUI"
    sys_version = ""
    _csp: str | None = None  # a per-response policy, set only by the benchmark page
    timeout = 30  # a Content-Length larger than the bytes sent must not block forever

    # --- logging: method, path without query, status; never the question or an address -----
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        sys.stderr.write((format % args) + "\n")

    def log_request(self, code="-", size="-") -> None:
        path = urlsplit(getattr(self, "path", "") or "").path
        self.log_message("%s %s %s", getattr(self, "command", None) or "-", path, code)

    def send_error(self, code, message=None, explain=None) -> None:
        if getattr(self, "request_version", "HTTP/0.9") == "HTTP/0.9":
            self.request_version = "HTTP/1.0"  # answer with a status line and headers
        super().send_error(code, message, explain)

    def end_headers(self) -> None:
        # every response, including the stdlib's own error pages, carries both headers
        self.send_header("Content-Security-Policy", self._csp or CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def log_error(self, format: str, *args) -> None:  # noqa: A002
        pass

    # --- plumbing -----------------------------------------------------------------------------
    def _send(self, status: int, body: bytes, ctype: str, *, no_store: bool = False) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if no_store:
            self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, payload: object) -> None:
        body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8", no_store=True)

    def _error(self, status: int, code: str, message: str | None = None) -> None:
        payload = {"error": code}
        if message:
            payload["message"] = message
        self._json(status, payload)

    def _own_hosts(self) -> set[str]:
        port = self.server.server_address[1]
        return {f"127.0.0.1:{port}", f"localhost:{port}"}

    def _guard(self) -> bool:
        """Host (DNS rebinding) and Origin checks; True when the request may go on."""
        if self.headers.get("Host") not in self._own_hosts():
            self._error(421, "bad_host")
            return False
        origin = self.headers.get("Origin")
        if origin is not None and origin not in {f"http://{h}" for h in self._own_hosts()}:
            self._error(403, "bad_origin")
            return False
        return True

    def _dispatch(self, routes: dict[str, Callable[[], None]]) -> None:
        try:
            if not self._guard():
                return
            path = urlsplit(self.path).path
            handler = routes.get(path)
            if handler is None and self.command == "GET":
                handler = self._static_handler(path)
            if handler is None:
                self._error(404, "not_found")
                return
            handler()
        except _DISCONNECTS:
            pass
        except sqlite3.OperationalError:
            self._error(503, "db_busy", DB_BUSY)
        except Exception:  # noqa: BLE001 - a bare 500, never the exception text
            try:
                self._error(500, "internal")
            except Exception:  # noqa: BLE001 - headers may already be on the wire
                pass

    def do_GET(self) -> None:  # noqa: N802
        self._dispatch(
            {
                "/api/status": self._status,
                "/api/stream": self._stream,
                "/api/models": self._models,
                "/api/series": self._series,
                "/api/benchmark": self._benchmark_api,
                "/benchmark": self._benchmark_page,
                "/api/traces": self._traces_api,
                "/api/trace": self._trace_api,
                "/trace": self._trace_page,
            }
        )

    def do_POST(self) -> None:  # noqa: N802
        self._dispatch(
            {
                "/api/ask": self._ask,
                "/api/review": self._review,
                "/api/replay": self._replay,
                "/api/model": self._select_model,
            }
        )

    def _body(self) -> dict | None:
        """The JSON object of a POST, or None after an error response was sent."""
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype != "application/json":
            self._error(415, "json_only")
            return None
        try:
            length = int(self.headers.get("Content-Length") or "")
        except ValueError:
            self._error(400, "bad_length")
            return None
        if length < 0:
            self._error(400, "bad_length")
            return None
        if length > MAX_BODY:
            self._error(413, "too_large")
            return None
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, RecursionError):
            self._error(400, "bad_json")
            return None
        if not isinstance(data, dict):
            self._error(400, "bad_json")
            return None
        return data

    # --- benchmark (read-only: no runner, no model choice) -----------------------------------
    def _benchmark(self) -> dict | None:
        path = benchmark.latest_path(self.server.runs_root)
        if path is None:
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            return None
        # a parseable file of another shape is no results too, never a raw 500
        return data if benchmark.readable(data) else None

    def _benchmark_api(self) -> None:
        bench = self._benchmark()
        if bench is None:
            self._error(404, "no_benchmark")
        else:
            self._json(200, bench)

    def _benchmark_page(self) -> None:
        bench = self._benchmark()
        page = NO_BENCHMARK if bench is None else benchmark.render_html(bench, back_href="/")
        match = _STYLE_BLOCK.search(page)
        style_src = "'self'"
        if match:  # allow exactly the page's one inline style block, by hash
            digest = hashlib.sha256(match.group(1).encode("utf-8")).digest()
            style_src = f"'sha256-{base64.b64encode(digest).decode('ascii')}'"
        self._csp = CSP.replace("style-src 'self'", f"style-src {style_src}")
        self._send(200, page.encode("utf-8"), TYPES[".html"], no_store=True)

    # --- static -------------------------------------------------------------------------------
    def _static_handler(self, path: str) -> Callable[[], None] | None:
        if path == "/":
            name = "index.html"
        elif path.startswith("/static/"):
            name = unquote(path[len("/static/") :])
        else:
            return None
        if not name or "\\" in name or "\x00" in name or name.startswith("/"):
            return None
        target = (STATIC / name).resolve()
        if not target.is_relative_to(STATIC) or target.suffix not in TYPES or not target.is_file():
            return None
        return lambda: self._send(200, target.read_bytes(), TYPES[target.suffix])

    # --- traces (read-only) ---------------------------------------------------------------------
    def _trace_page(self) -> None:
        self._send(200, (STATIC / "trace.html").read_bytes(), TYPES[".html"], no_store=True)

    def _traces_api(self) -> None:
        conn = self.server.store()
        try:
            out = list_traces(conn)
        finally:
            conn.close()
        self._json(200, out)

    def _trace_api(self) -> None:
        ids = parse_qs(urlsplit(self.path).query).get("id", [])
        if len(ids) != 1 or not _TRACE_ID.fullmatch(ids[0]):
            self._error(400, "bad_id")
            return
        conn = self.server.store()
        try:
            try:
                export = export_analysis(conn, ids[0])
                tokens = token_summary(export)
            except (
                KeyError,
                ValueError,
                AttributeError,
                TypeError,
            ):  # unknown, untraced, unreadable
                self._error(404, "no_trace")
                return
        finally:
            conn.close()
        self._json(200, {**export, "tokens": tokens})

    # --- API ----------------------------------------------------------------------------------
    def _status(self) -> None:
        srv = self.server
        self._json(
            200,
            {
                "model": srv.model_label,
                "model_state": srv.model_state(),
                "today": srv.today,
                "band": labels.band_text(srv.today, srv.runner.data_until),
                "source_label": srv.source_label(),
                "delivered": srv.delivered(),
                "model_locked": srv.lock_model,
                "demo_label": labels.demo_label(srv.today, LABEL_FROM),
                "constrained_tools": srv.constrained_tools,
                "busy": srv.runner.busy,
                "chips": [list(chip) for chip in labels.CHIPS],
            },
        )

    def _series(self) -> None:
        """The display series of one stored analysis (its own ticker, period and scenario).

        There are no ticker or date parameters: only ``analysis`` is read from the query. The
        body is ``null`` when the scenario has no price chart.
        """
        analysis_id = (parse_qs(urlsplit(self.path).query).get("analysis") or [""])[0]
        if not analysis_id.strip():
            self._error(404, "unknown_analysis")
            return
        conn = self.server.store()
        try:
            analysis = self._load({"analysis_id": analysis_id}, conn)
        finally:
            conn.close()
        if analysis is None:
            return
        self._json(200, series.build_series(analysis, today=self.server.today))

    def _models(self) -> None:
        if self.server.models is None:
            self._error(404, "not_found")
            return
        self._json(200, self.server.models.listing())

    def _select_model(self) -> None:
        models = self.server.models
        if models is None:
            self._error(404, "not_found")
            return
        if self.server.lock_model:  # the presentation: the delivered model, no switching
            self._error(409, "model_locked")
            return
        data = self._body()
        if data is None:
            return
        source, model = data.get("source"), data.get("model")
        if not isinstance(source, str) or not isinstance(model, str) or not model.strip():
            self._error(400, "bad_model")
            return
        with self.server.runner.exclusive() as ok:
            if not ok:
                self._error(409, "busy")
                return
            try:
                models.select(source, model.strip())
            except ValueError as exc:
                self._error(400, str(exc))
                return
        self.server.forget_probe()
        source_id, current = models.current()
        self._json(200, {"current": {"source": source_id, "model": current}})

    def _ask(self) -> None:
        data = self._body()
        if data is None:
            return
        question = data.get("question")
        if not isinstance(question, str) or not question.strip():
            self._error(400, "empty_question")
            return
        if len(question) > MAX_QUESTION:
            self._error(400, "question_too_long")
            return
        try:
            job_id = self.server.runner.start(question)
        except Busy:
            self._error(409, "busy")
            return
        self._json(202, {"job_id": job_id})

    def _stream(self) -> None:
        runner = self.server.runner
        job_id = (parse_qs(urlsplit(self.path).query).get("job") or [""])[0]
        events = runner.events(job_id, 0, timeout=0.0) if job_id else None
        if events is None:
            self._error(404, "unknown_job")
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        sent = 0
        while True:
            batch = runner.events(job_id, sent, timeout=KEEPALIVE_S)
            if batch is None:
                return
            if not batch:
                if runner.finished(job_id):
                    return
                self.wfile.write(b": keep-alive\n\n")
                self.wfile.flush()
                continue
            for event in batch:
                if event["type"] == "done":
                    event = self._with_review(event)
                text = json.dumps(event, ensure_ascii=False, default=str)
                self.wfile.write(f"event: {event['type']}\ndata: {text}\n\n".encode())
            self.wfile.flush()
            sent += len(batch)
            if batch[-1]["type"] in ("done", "error"):
                return

    def _with_review(self, event: dict) -> dict:
        """The ``done`` event with step 8 from the latest saved review (a refresh shows it).

        The buffered event is left as it is; a busy or missing store sends it unchanged.
        """
        shown = event.get("view")
        if not isinstance(shown, dict) or not isinstance(shown.get("analysis_id"), str):
            return event
        if not isinstance(shown.get("steps"), list):
            return event
        try:
            conn = self.server.store()
            try:
                latest = review.latest_review(shown["analysis_id"], conn)
            finally:
                conn.close()
        except sqlite3.Error:
            return event
        copy = {**shown, "steps": [dict(s) if isinstance(s, dict) else s for s in shown["steps"]]}
        return {**event, "view": view.apply_review(copy, latest)}

    def _load(self, data: dict, conn: sqlite3.Connection) -> session.Analysis | None:
        """The analysis named in ``data`` (404 sent when unknown), else None."""
        try:
            return session.load(data["analysis_id"], conn)
        except KeyError:
            self._error(404, "unknown_analysis")
            return None

    @staticmethod
    def _analysis_id(data: dict) -> str | None:
        value = data.get("analysis_id")
        return value if isinstance(value, str) and value.strip() else None

    def _review(self) -> None:
        data = self._body()
        if data is None:
            return
        verdict, reason = data.get("verdict"), data.get("reason")
        if (
            self._analysis_id(data) is None
            or not isinstance(verdict, str)
            or verdict.strip().upper() not in review.VERDICTS
            or not isinstance(reason, str)
            or not reason.strip()
        ):
            self._error(400, "bad_review")
            return
        verdict = verdict.strip().upper()
        with self.server.runner.exclusive() as ok:
            if not ok:
                self._error(409, "busy")
                return
            conn = self.server.store()
            try:
                analysis = self._load(data, conn)
                if analysis is None:
                    return
                review.record_review(analysis.analysis_id, verdict, reason, conn)
                log = review.decision_log(analysis, conn)
            finally:
                conn.close()
        self._json(
            200,
            {
                "log": {name: log[name] for name in demo.LOG_FIELDS},
                "verdict_tr": labels.VERDICT_TR[verdict],
            },
        )

    def _replay(self) -> None:
        data = self._body()
        if data is None:
            return
        if self._analysis_id(data) is None:
            self._error(400, "bad_analysis_id")
            return
        with self.server.runner.exclusive() as ok:
            if not ok:
                self._error(409, "busy")
                return
            conn = self.server.store()
            try:
                analysis = self._load(data, conn)
                if analysis is None:
                    return
            finally:
                conn.close()
            replayable = analysis.outcome != MODEL_UNAVAILABLE and any(
                c.allowed for c in analysis.tool_calls
            )
            if not replayable:
                self._json(200, {"status": "SKIPPED"})
                return
            try:
                result = replay.replay(analysis)
            except sqlite3.OperationalError:
                raise
            except Exception as exc:  # noqa: BLE001 - a replay failure is a status, not a 500
                failure = _failure(exc)  # the address is already taken out
                detail = f"{failure['error']}: {failure['message']}".rstrip(": ")
                self._json(200, {"status": "ERROR", "message": REPLAY_FAILED, "detail": detail})
                return
        self._json(200, _replay_payload(result))
