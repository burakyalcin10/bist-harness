"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Single-job runner of the local UI: runs one harness question on a background thread, buffers
the live step events for streaming subscribers and holds the one global harness lock
(design spec sections 3.3 and 10).
"""

from __future__ import annotations

import contextlib
import threading
import uuid
from collections import OrderedDict
from collections.abc import Callable, Iterator

from ..harness import routes, session
from ..harness.machine import _failure
from . import labels, view

_STEP_OF_STATE = {
    state: n for n, (_, states) in enumerate(labels.STEPS, start=1) for state in states
}


class Busy(Exception):
    """A job is already running (or the harness lock is held)."""


class _Job:
    def __init__(self) -> None:
        self.events: list[dict] = []
        self.finished = False
        self.scenario: str | None = None
        self.ticker: str | None = None


class JobRunner:
    def __init__(
        self,
        run: Callable[[str, Callable[[str, object], None]], session.Analysis],
        *,
        today: str,
        data_until: str | None = None,
        keep: int = 20,
    ) -> None:
        self._run = run
        self.today = today
        self.data_until = data_until
        self._keep = keep
        self.lock = threading.Lock()
        self._cond = threading.Condition()
        self._jobs: OrderedDict[str, _Job] = OrderedDict()

    @property
    def busy(self) -> bool:
        return self.lock.locked()

    @contextlib.contextmanager
    def exclusive(self) -> Iterator[bool]:
        """Take the harness lock without waiting; yields False when it is held."""
        got = self.lock.acquire(blocking=False)
        try:
            yield got
        finally:
            if got:
                self.lock.release()

    def start(self, question: str) -> str:
        if not self.lock.acquire(blocking=False):
            raise Busy("a job is already running")
        job_id = uuid.uuid4().hex[:12]
        job = _Job()
        with self._cond:
            self._jobs[job_id] = job
            while len(self._jobs) > self._keep:
                self._jobs.popitem(last=False)
        try:
            threading.Thread(target=self._work, args=(job, question), daemon=True).start()
        except BaseException:
            with self._cond:
                self._jobs.pop(job_id, None)
            self.lock.release()
            raise
        return job_id

    def finished(self, job_id: str) -> bool:
        with self._cond:
            job = self._jobs.get(job_id)
            return bool(job and job.finished)

    def events(self, job_id: str, after: int = 0, timeout: float = 15.0) -> list[dict] | None:
        after = max(after, 0)
        with self._cond:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            if len(job.events) <= after and not job.finished:
                self._cond.wait_for(lambda: len(job.events) > after or job.finished, timeout)
            return list(job.events[after:])

    def _emit(self, job: _Job, event: dict, *, final: bool = False) -> None:
        with self._cond:
            job.events.append(event)
            if final:
                job.finished = True
            self._cond.notify_all()

    def _observe(self, job: _Job, kind: str, record: object) -> None:
        if kind == "state":
            if record.state == "START":
                scenario = (record.detail or {}).get("scenario")
                job.scenario = scenario if scenario in routes.ROUTES else None
            elif record.state == "SELECT_UNIVERSE":
                # the subject decides the route (an index takes no backtest, Part A)
                ticker = (record.detail or {}).get("ticker")
                job.ticker = ticker if isinstance(ticker, str) else None
            self._emit(
                job,
                {
                    "type": "state",
                    "state": record.state,
                    "status": record.status,
                    "step": _STEP_OF_STATE.get(record.state),
                    "next_step": self._next_step(job, record.state),
                },
            )
        elif kind == "call":
            output = record.output
            code = output.get("error") if isinstance(output, dict) else None
            self._emit(
                job,
                {
                    "type": "call",
                    "seq": record.seq,
                    "state": record.state,
                    "tool": record.tool,
                    "tool_tr": labels.TOOL_TR.get(record.tool, record.tool),
                    "allowed": record.allowed,
                    "source": record.source,
                    "error": code if isinstance(code, str) else None,
                    "step": _STEP_OF_STATE.get(record.state),
                },
            )

    @staticmethod
    def _next_step(job: _Job, state: str) -> int | None:
        if job.scenario is None:
            return None
        route = routes.route_for(job.scenario, job.ticker)
        if state not in route:
            return None
        i = route.index(state)
        return _STEP_OF_STATE.get(route[i + 1]) if i + 1 < len(route) else None

    def _work(self, job: _Job, question: str) -> None:
        final: dict = {"type": "error", "error": "JobAborted", "message": ""}
        try:
            analysis = self._run(question, lambda kind, rec: self._observe(job, kind, rec))
            final = {
                "type": "done",
                "view": view.build_view(
                    analysis, today=self.today, review=None, data_until=self.data_until
                ),
            }
        except BaseException as exc:  # noqa: BLE001 - any failure, even SystemExit, ends the stream
            final = {"type": "error", **_failure(exc)}
        finally:
            self.lock.release()
        # Published after the lock release on purpose: a subscriber that sees the terminal
        # event can start the next job at once (spec 10.9 allows this; the view is built inside).
        self._emit(job, final, final=True)
