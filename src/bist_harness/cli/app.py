"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The interactive terminal session of ``bist``: read a line, run a question through the web UI's
job runner (``ui.jobs.JobRunner``, the same ``run`` as the page), draw its steps live, print
the answer as ``ui.view.build_view`` gave it, and record the human review in the same decision
log as the page (``harness.review``). Slash commands go to ``cli.commands`` when it is there.

The answer text is never written or changed here; only the runner's view is rendered. Input is
injected (``read_line`` / ``read_key``) so the whole loop runs without a console in tests.
"""

from __future__ import annotations

import importlib
import importlib.util
import sqlite3
import time
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

from rich.console import Console
from rich.live import Live
from rich.text import Text

from bist_harness.cli import render, status
from bist_harness.harness import review
from bist_harness.harness.machine import _failure
from bist_harness.ui import jobs
from bist_harness.ui import view as ui_view
from bist_harness.ui.models import ModelChoice
from bist_harness.ui.server import MAX_QUESTION

POLL_S = 0.2  # the longest wait for runner events between two board refreshes
PROMPT = "› "
PLAIN_PROMPT = "> "
REVIEW_PROMPT = "Review  a accept · m modify · r reject · s skip: "
PLAIN_REVIEW_PROMPT = "Review  a accept / m modify / r reject / s skip: "
REVIEW_KEYS = "amrs"
VERDICT_OF_KEY = {"a": "ACCEPT", "m": "MODIFY", "r": "REJECT"}
# The decision log never stores a decision without a reason (``review.record_review``); the
# one-key accept of the spec records this one. MODIFY and REJECT ask for the reviewer's own.
ACCEPT_REASON = "Accepted as shown in the terminal."
REASON_PROMPT = "Reason (required): "
STILL_RUNNING = "Analysis still running… Ctrl+C does not stop it; the answer follows."
BUSY = "An analysis is already running; wait for it to finish."
DB_BUSY = "The database is busy, try again shortly."
UNKNOWN_COMMAND = "Unknown command. Type /help."
TOO_LONG = f"The question is too long: at most {MAX_QUESTION} characters, as on the web page."
CHART_HINT = "/chart to see the chart"  # under the answer with ``--images off``
CHART_FAILED = "The chart could not be drawn"
CHART_SKIPPED = "Chart skipped."
PAGE_SKIPPED = "Answer page skipped."  # Ctrl+C while the answer page was being written


class _AnswerPage(NamedTuple):
    """The answer page of one answer: its path, the badge links into it, or the error."""

    path: Path | None
    links: dict[str, str] | None
    error: BaseException | None


class CliSession:
    """One terminal session: the question loop, the live steps and the review."""

    def __init__(
        self,
        console: Console,
        *,
        runner: jobs.JobRunner,
        models: ModelChoice,
        today: str,
        locked: bool,
        store: Callable[[], sqlite3.Connection],
        read_line: Callable[[str], str],
        read_key: Callable[[str, str], str],
        now: Callable[[], float] = time.monotonic,
        read_reason: Callable[[str], str] | None = None,
        auto_review: bool = True,
        images: str = "auto",
    ) -> None:
        self.console = console
        self.runner = runner
        self.models = models
        self.today = today
        self.locked = locked
        self.store = store
        self.read_line = read_line
        self.read_key = read_key
        # reasons are read without the question history (they must not land in it)
        self.read_reason = read_reason or read_line
        # piped input: no automatic review, the next line is a question, not a key
        self.auto_review = auto_review
        self.now = now
        # ``--images``: auto (Sixel only in a Windows Terminal session), sixel, link or off
        self.images = images
        self.last_view: dict | None = None
        self.last_chart: Path | None = None  # the PNG ``/chart`` drew last (``/chart open``)
        self.history: list[dict] = []
        # the model's connection state, set by the startup check and each ``/model`` switch;
        # the bottom toolbar shows it
        self.model_status = status.ModelStatus("unknown")

    @property
    def plain(self) -> bool:
        return self.console.color_system is None

    # --- the loop ------------------------------------------------------------------------
    def run(self) -> int:
        """Read lines until Ctrl+D or ``/quit``; a line is a command or a question."""
        prompt = PLAIN_PROMPT if self.plain else PROMPT
        while True:
            try:
                line = self.read_line(prompt)
            except KeyboardInterrupt:  # Ctrl+C at the prompt clears the line
                continue
            except EOFError:  # Ctrl+D
                return 0
            text = line.strip()
            if not text:
                continue
            if text.startswith("/"):
                if not dispatch(self, text):
                    return 0
                continue
            try:
                view = self.ask(text)
                if self.auto_review and view is not None and view.get("reviewable", True):
                    self.review_last()
            except KeyboardInterrupt:  # outside the polling loop: no traceback, back to the prompt
                self._say("Interrupted.", "muted")
            except Exception as exc:  # noqa: BLE001 - one line, never a traceback; the session goes on
                failure = _failure(exc)  # any address taken out
                detail = f"{failure['error']}: {failure['message']}".rstrip(": ")
                self._say(f"The question failed ({detail})", "bad")

    # --- one question --------------------------------------------------------------------
    def ask(self, question: str, *, charts: bool = True) -> dict | None:
        """Run one question with live steps; the finished view, or None when it stopped.
        ``charts``: draw the main chart under the answer (``bist --ask`` passes False)."""
        if len(question) > MAX_QUESTION:  # the web page's limit (ui.server)
            self._say(TOO_LONG, "bad")
            return None
        try:
            job_id = self.runner.start(question)
        except jobs.Busy:
            self.console.print(Text(BUSY, style="bad"))
            return None
        board = render.StepBoard(spinner=not self.plain)
        started = self.now()
        final: dict | None = None
        after, warned = 0, False
        with Live(
            board.render(0.0),
            console=self.console,
            auto_refresh=False,
            transient=False,
        ) as live:
            while final is None:
                try:
                    batch = self.runner.events(job_id, after, timeout=POLL_S)
                    if batch is None:  # the job is gone from the runner
                        final = {"type": "error", "error": "JobLost", "message": ""}
                        board.apply(final)
                        break
                    for event in batch:
                        # the terminal event is kept before anything a Ctrl+C can cut short
                        if event.get("type") in ("done", "error"):
                            final = event
                        after += 1
                        board.apply(event)
                    if final is None and not batch and self.runner.finished(job_id):
                        final = self._terminal(job_id)
                    live.update(board.render(self.now() - started), refresh=True)
                except KeyboardInterrupt:
                    # The harness holds its lock until the run ends: keep waiting (spec).
                    if not warned:
                        warned = True
                        try:  # a second Ctrl+C on this line must not leave the loop either
                            live.console.print(Text(STILL_RUNNING, style="accent"))
                        except KeyboardInterrupt:
                            pass
            live.update(board.render(self.now() - started), refresh=True)
        seconds = round(self.now() - started, 1)
        if final.get("type") == "done":
            view = final.get("view") or {}
            self.last_view = view
            self.last_chart = None  # ``/chart open`` never opens an earlier analysis's PNG
            self.history.append(
                {
                    "question": question,
                    "outcome": view.get("outcome"),
                    "outcome_tr": view.get("outcome_tr"),
                    "analysis_id": view.get("analysis_id"),
                    "seconds": float(seconds),
                }
            )
            self.console.print()
            self._print_answer(view, charts)
            return view
        kind = str(final.get("error") or "Error")
        message = str(final.get("message") or "")
        line = f"The analysis stopped ({kind})" + (f": {message}" if message else ".")
        self.console.print(Text(line, style="bad"))
        self.history.append(
            {
                "question": question,
                "outcome": None,
                "outcome_tr": f"Stopped ({kind})",
                "analysis_id": None,
                "seconds": float(seconds),
            }
        )
        return None

    def _print_answer(self, view: dict, charts: bool) -> None:
        """The answer, with its main chart inside the conversation: answer text, then the
        chart, then the notices (``render.notes_panel``), so the chart sits next to the text it
        illustrates rather than under a long list of warnings. Without a drawn chart (none,
        ``--images off``, ``--ask``) the answer stays one panel and the hint or the evidence
        chart count follows it.

        The answer page (``cli.answer_page``) is written first, so the badges can link to it;
        its line closes the answer block: after the chart when one is drawn, before the Notes
        panel, otherwise right after the answer panel."""
        if not charts:
            page = self._page(view, None)
            self.console.print(self._panel(view, page))
            self._page_line(view, page)
            return
        try:
            series = self._commands().main_series(self, view)
        except BaseException as exc:  # noqa: BLE001 - the answer is printed whatever happens
            page = self._page(view, None)
            self.console.print(self._panel(view, page))
            self._page_line(view, page)
            self._chart_failed(exc)
            return
        page = self._page(view, series)
        if series is None or self.images == "off":
            self.console.print(self._panel(view, page))
            self._page_line(view, page)
            self._chart_after(view, series)
            return
        self.console.print(self._panel(view, page, notices=False))
        self._chart_after(view, series)
        self._page_line(view, page)
        notes = render.notes_panel(view)
        if notes is not None:
            self.console.print(notes)

    def _page(self, view: dict, series: dict | None) -> _AnswerPage:
        """Write the answer page and find its badge links, all inside one guard: any error or a
        Ctrl+C gives no page and no links (the answer is printed all the same, with one line
        about the page after it)."""
        try:
            commands = self._commands()
            path = commands.write_answer_page(view, series)
            return _AnswerPage(path, commands.card_links(self, view, path), None)
        except (Exception, KeyboardInterrupt) as exc:  # noqa: BLE001 - one line, later
            return _AnswerPage(None, None, exc)

    @staticmethod
    def _panel(view: dict, page: _AnswerPage, *, notices: bool = True):
        """The answer panel; on a colour terminal its badges link into the written page."""
        return render.answer_panel(view, notices=notices, links=page.links)

    def _page_line(self, view: dict, page: _AnswerPage) -> None:
        """The full-answer line (link or path), one muted line about a failed or skipped page,
        or nothing (no analysis id)."""
        if isinstance(page.error, KeyboardInterrupt):
            self._say(PAGE_SKIPPED, "muted")
        elif page.error is not None:
            self._commands().page_failed(self, page.error)
        elif page.path is not None:
            self._commands().page_line(self, view, page.path)

    @staticmethod
    def _commands():
        return importlib.import_module("bist_harness.cli.commands")

    def _chart_after(self, view: dict, series: dict | None) -> None:
        """The main chart, as ``/chart`` draws it (``--images off``: the ``/chart`` hint), and
        the evidence chart count. Any failure is one muted line, never a traceback."""
        try:
            self._commands().chart_after_answer(self, view, series)
        except BaseException as exc:  # noqa: BLE001 - the chart never breaks the answer
            self._chart_failed(exc)

    def _chart_failed(self, exc: BaseException) -> None:
        if isinstance(exc, KeyboardInterrupt):
            self._say(CHART_SKIPPED, "muted")
            return
        if not isinstance(exc, Exception):  # SystemExit and the like are not ours to eat
            raise exc
        failure = _failure(exc)  # any address taken out
        detail = f"{failure['error']}: {failure['message']}".rstrip(": ")
        self._say(f"{CHART_FAILED} ({detail})", "muted")

    def _terminal(self, job_id: str) -> dict:
        """The finished job's terminal event, read again from the start (a safety net)."""
        for event in reversed(self.runner.events(job_id, 0, timeout=0) or []):
            if event.get("type") in ("done", "error"):
                return event
        return {"type": "error", "error": "JobLost", "message": ""}

    # --- the human review ----------------------------------------------------------------
    def _say(self, text: str, style: str = "") -> None:
        self.console.print(Text(text, style=style))

    def _reason(self) -> str | None:
        """The reviewer's reason; None when the review is abandoned (Ctrl+C / Ctrl+D)."""
        while True:
            try:
                reason = self.read_reason(REASON_PROMPT).strip()
            except (KeyboardInterrupt, EOFError):
                return None
            if reason:
                return reason
            self._say(
                "A reason is required; the decision log does not record a decision without one.",
                "bad",
            )

    def review_last(self) -> None:
        """Ask for ACCEPT / MODIFY / REJECT on the last analysis and record it (as the page)."""
        view = self.last_view
        if view is None:
            self._say("No analysis yet. Ask a question first.", "muted")
            return
        analysis_id = view.get("analysis_id")
        if not view.get("reviewable", True):
            self._say("This analysis cannot be reviewed: the model was unavailable.", "muted")
            return
        if not isinstance(analysis_id, str) or not analysis_id.strip():
            self._say("This analysis has no record id, so it cannot be reviewed.", "muted")
            return
        prompt = PLAIN_REVIEW_PROMPT if self.plain else REVIEW_PROMPT
        key = ""
        while not key:  # a bare Enter decides nothing: ask again
            try:
                # only an exact key counts: "ASELS ..." on the next line is not an ACCEPT
                key = str(self.read_key(prompt, REVIEW_KEYS) or "").strip().lower()
            except (KeyboardInterrupt, EOFError):
                key = "s"
        verdict = VERDICT_OF_KEY.get(key)
        if verdict is None:
            self._say("Review skipped.", "muted")
            return
        reason = ACCEPT_REASON if verdict == "ACCEPT" else self._reason()
        if reason is None:
            self._say("Review skipped.", "muted")
            return
        if self._record(analysis_id, verdict, reason):
            ui_view.apply_review(view, (verdict, reason))
            self._say(f"Recorded: {verdict}", "ok")

    def _record(self, analysis_id: str, verdict: str, reason: str) -> bool:
        with self.runner.exclusive() as ok:  # as the page: never while a job runs
            if not ok:
                self._say("An analysis is running; review again when it has finished.", "bad")
                return False
            try:
                conn = self.store()
            except sqlite3.OperationalError:
                self._say(DB_BUSY, "bad")
                return False
            try:
                review.record_review(analysis_id, verdict, reason, conn)
            except KeyError:
                self._say(
                    "This analysis was not found in the records; the decision was not saved.",
                    "bad",
                )
                return False
            except ValueError as exc:
                self._say(f"The decision was not saved: {exc}", "bad")
                return False
            except sqlite3.OperationalError:
                self._say(DB_BUSY, "bad")
                return False
            finally:
                conn.close()
        return True


# --- slash commands ------------------------------------------------------------------------------
def _basic_dispatch(session: CliSession, line: str) -> bool:
    """Until ``cli.commands`` exists: ``/quit`` and ``/review``; anything else is unknown."""
    name = line.split()[0].lower()
    if name in ("/quit", "/exit"):
        return False
    if name == "/review":
        session.review_last()
        return True
    session.console.print(Text(UNKNOWN_COMMAND, style="muted"))
    return True


def dispatch(session: CliSession, line: str) -> bool:
    """Run a slash command; False means quit."""
    if importlib.util.find_spec("bist_harness.cli.commands") is None:
        return _basic_dispatch(session, line)
    commands = importlib.import_module("bist_harness.cli.commands")
    return bool(commands.dispatch(session, line))
