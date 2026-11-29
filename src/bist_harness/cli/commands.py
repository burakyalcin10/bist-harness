"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The slash commands of ``bist`` and their completion. Every command reads what the web UI and
the scripts already produce: the stored trace (``trace_export.export_analysis``), the replay
(``harness.replay`` with the page's replay rules), the latest benchmark
(``eval.benchmark.latest_path``), the recorded example runs (``runs/examples-*``), the project
facts (``demo.facts_text``) and the model sources (``ui.models.ModelChoice``).

Nothing here writes or changes answer text. Model sources are shown by label only; an error
line goes through ``harness.machine._failure``, which takes any server address out. The only
file written is ``/export``, and only inside the repository.
"""

from __future__ import annotations

import difflib
import json
import sqlite3
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from prompt_toolkit.completion import CompleteEvent, Completer, Completion, ThreadedCompleter
from prompt_toolkit.document import Document
from rich.text import Text

from bist_harness import demo, trace_export
from bist_harness.cli import app as cli_app
from bist_harness.cli import render
from bist_harness.config import REPO_ROOT
from bist_harness.eval import benchmark
from bist_harness.harness import model_card, replay
from bist_harness.harness import session as harness_session
from bist_harness.harness.machine import MODEL_UNAVAILABLE, _failure
from bist_harness.ui.server import REPLAY_FAILED, _replay_payload

if TYPE_CHECKING:
    from bist_harness.cli.app import CliSession

NO_ANALYSIS = "No analysis yet. Ask a question first."
NO_RECORD = "This analysis has no stored record."
NOT_FOUND = "This analysis was not found in the records."
NO_TRACE = "No trace was stored for this analysis."
NOT_REPLAYABLE = (
    "This analysis cannot be replayed: the model was unavailable or no tool was called."
)
LOCKED = "Model is locked for the presentation."
MODEL_USAGE = "Usage: /model <source> <model>  (type /model to see them)"
EXPORT_DIR = ("runs", "cli-exports")  # the default /export folder, under the repository
EXAMPLE_TITLE = "Recorded example (no model call)"
QUIT_NAMES = ("/quit", "/exit")
LISTING_TTL_S = 30.0  # how long the completer reuses one model listing


@dataclass(frozen=True)
class Command:
    name: str
    args_hint: str
    help: str
    handler: Callable[[CliSession, list[str]], None]


# --- small helpers -------------------------------------------------------------------------------
def _say(session: CliSession, text: str, style: str = "") -> None:
    session.console.print(Text(text, style=style))


def _runs() -> Path:
    return REPO_ROOT / "runs"


def _last_id(session: CliSession) -> str | None:
    """The last analysis id, or None after saying why there is none."""
    view = session.last_view
    if view is None:
        _say(session, NO_ANALYSIS, "muted")
        return None
    analysis_id = view.get("analysis_id")
    if not isinstance(analysis_id, str) or not analysis_id:
        _say(session, NO_RECORD, "muted")
        return None
    return analysis_id


def _export(session: CliSession, analysis_id: str) -> dict | None:
    """The stored trace of ``analysis_id`` (as ``trace_export`` writes it), else None."""
    conn = session.store()
    try:
        return trace_export.export_analysis(conn, analysis_id)
    except KeyError:
        _say(session, NO_TRACE, "muted")
        return None
    finally:
        conn.close()


def _newest_examples() -> Path | None:
    """The newest ``runs/examples-<timestamp>`` folder (the rule of
    ``scripts/build_submission.newest_examples``: the names sort by time)."""
    found = sorted(p for p in _runs().glob("examples-*") if p.is_dir())
    return found[-1] if found else None


def _example_files() -> tuple[Path | None, dict[int, tuple[Path, dict]]]:
    """The newest examples folder and its readable ``E-<n>.trace.json`` records by number
    (a file that is not a JSON object is left out, so it is never listed or offered)."""
    folder = _newest_examples()
    files: dict[int, tuple[Path, dict]] = {}
    if folder is not None:
        for path in folder.glob("E-*.trace.json"):
            digits = path.name.split(".")[0].removeprefix("E-")
            data = _read_json(path) if digits.isdigit() else None
            if data is not None:
                files[int(digits)] = (path, data)
    return folder, dict(sorted(files.items()))


def _read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _tag(model: object) -> str:
    return str(model.get("tag") or "") if isinstance(model, dict) else str(model or "")


def _shown_path(path: Path) -> str:
    """``path`` relative to the repository (forward slashes) when inside it, else its name."""
    try:
        return path.resolve().relative_to(REPO_ROOT.resolve()).as_posix()
    except ValueError:
        return path.name


# --- the commands --------------------------------------------------------------------------------
def _help(session: CliSession, args: list[str]) -> None:
    session.console.print(render.help_table(COMMANDS))


def _trace(session: CliSession, args: list[str]) -> None:
    analysis_id = _last_id(session)
    if analysis_id is None:
        return
    data = _export(session, analysis_id)
    if data is not None:
        session.console.print(render.trace_table(data))


def _evidence(session: CliSession, args: list[str]) -> None:
    if session.last_view is None:
        _say(session, NO_ANALYSIS, "muted")
        return
    session.console.print(render.evidence_table(session.last_view))


def _review(session: CliSession, args: list[str]) -> None:
    session.review_last()  # the same review as after an answer (cli.app)


def _replay(session: CliSession, args: list[str]) -> None:
    """Replay the last analysis by the page's rules (``ui.server._replay``)."""
    analysis_id = _last_id(session)
    if analysis_id is None:
        return
    with session.runner.exclusive() as ok:  # as the page: never while a job runs
        if not ok:
            _say(session, "An analysis is running; replay again when it has finished.", "bad")
            return
        conn = session.store()
        try:
            analysis = harness_session.load(analysis_id, conn)
        except KeyError:
            _say(session, NOT_FOUND, "bad")
            return
        finally:
            conn.close()
        replayable = analysis.outcome != MODEL_UNAVAILABLE and any(
            c.allowed for c in analysis.tool_calls
        )
        if not replayable:
            _say(session, NOT_REPLAYABLE, "muted")
            return
        try:
            if session.plain:
                result = replay.replay(analysis)
            else:
                with session.console.status("Replaying the recorded tool calls…"):
                    result = replay.replay(analysis)
        except sqlite3.OperationalError:
            raise
        except Exception as exc:  # noqa: BLE001 - a replay failure is a line, as on the page
            failure = _failure(exc)  # the address is already taken out
            detail = f"{failure['error']}: {failure['message']}".rstrip(": ")
            _say(session, f"{REPLAY_FAILED} ({detail})", "bad")
            return
    session.console.print(render.replay_panel(_replay_payload(result)))


def _listing(session: CliSession) -> dict:
    if session.plain:
        return session.models.listing()
    with session.console.status("Checking the model sources…"):
        return session.models.listing()


def _model(session: CliSession, args: list[str]) -> None:
    """List the sources and models; ``/model <source> <model>`` switches (not when locked)."""
    models = session.models
    if not args:
        session.console.print(
            render.models_table(_listing(session), models.current(), session.locked)
        )
        return
    if session.locked:
        _say(session, LOCKED, "bad")
        return
    if len(args) != 2:
        _say(session, MODEL_USAGE, "muted")
        return
    source_id, model = args
    try:
        models.select(source_id, model)
    except ValueError as exc:
        code = str(exc)
        if code == "unknown_source":
            _say(session, f"Unknown source: {source_id}. Type /model to see the sources.", "bad")
        elif code == "source_down":
            label = models.source_label(source_id)
            _say(session, f"{label} is unreachable right now; the model was not changed.", "bad")
        else:
            label = models.source_label(source_id)
            _say(
                session,
                f"{model} is not available on {label}. Type /model to see the models.",
                "bad",
            )
        return
    label = models.source_label(source_id)
    _say(session, f"Model: {model} on {label}.", "ok")
    if model.removesuffix(":latest") == model_card.DEPLOYED_TAG:
        _say(session, "This is the delivered model.", "muted")
    else:  # the web UI's warning
        _say(session, f"Not the delivered model: {model}", "accent")


def _benchmark(session: CliSession, args: list[str]) -> None:
    path = benchmark.latest_path(_runs())
    if path is None:
        _say(session, "No benchmark results yet.", "muted")
        return
    data = _read_json(path)
    if data is None:
        _say(session, "The benchmark file could not be read.", "bad")
        return
    session.console.print(render.benchmark_tables(data))
    _say(session, f"From {_shown_path(path)}", "muted")


def _examples(session: CliSession, args: list[str]) -> None:
    """The recorded example runs; ``/examples <n>`` shows one from its record (no model)."""
    folder, files = _example_files()
    if not args:
        rows = []
        for n, (_, data) in files.items():
            rows.append(
                {
                    "n": n,
                    "question": data.get("question"),
                    "outcome": data.get("outcome"),
                    "model": _tag(data.get("model")),
                }
            )
        session.console.print(render.examples_table(rows))
        return
    choice = args[0]
    if not files:
        _say(session, "No recorded examples found.", "muted")
        return
    numbers = ", ".join(str(n) for n in files)
    if not choice.isdigit() or int(choice) not in files:
        _say(
            session,
            f"No recorded example {choice}. Use /examples <n> with n in {numbers}.",
            "muted",
        )
        return
    path, data = files[int(choice)]
    try:  # built before anything is printed, so a malformed record is one line
        table = render.trace_table(data)
    except (TypeError, ValueError, KeyError, AttributeError):
        _say(session, f"Recorded example {choice} could not be read: malformed record.", "bad")
        return
    session.console.print(Text(EXAMPLE_TITLE, style="brand"))
    origin = f"{folder.name}/{path.name}" if folder is not None else path.name
    _say(session, f"{origin} · shown from its record; no model is called.", "muted")
    session.console.print(table)


def _export_target(session: CliSession, analysis_id: str, args: list[str]) -> Path | None:
    """Where ``/export`` writes: the default, or a ``.json`` path inside the repository."""
    root = REPO_ROOT.resolve()
    raw = " ".join(args).strip().strip("\"'")
    if not raw:
        return root.joinpath(*EXPORT_DIR, f"{analysis_id}.trace.json")
    given = Path(raw)
    target = (given if given.is_absolute() else root / given).resolve()
    if raw.endswith(("/", "\\")) or target.is_dir():
        target = (target / f"{analysis_id}.trace.json").resolve()
    if not target.is_relative_to(root):
        _say(session, "Export refused: the path must be inside the project folder.", "bad")
        return None
    if ".git" in target.relative_to(root).parts:
        _say(session, "Export refused: not inside the .git folder.", "bad")
        return None
    if target.suffix.lower() != ".json":
        _say(session, "Export refused: the file name must end in .json.", "bad")
        return None
    # Only an earlier export may be replaced: a typo must not overwrite benchmark results,
    # recorded traces or any other file of the project.
    if target.exists() and not target.is_relative_to(root.joinpath(*EXPORT_DIR)):
        shown = target.relative_to(root).as_posix()
        _say(session, f"Export refused: {shown} already exists; choose another name.", "bad")
        return None
    return target


def _export_cmd(session: CliSession, args: list[str]) -> None:
    analysis_id = _last_id(session)
    if analysis_id is None:
        return
    target = _export_target(session, analysis_id, args)
    if target is None:
        return
    data = _export(session, analysis_id)
    if data is None:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    # the format of ``python -m bist_harness.trace_export``
    target.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    _say(session, f"Trace written to {_shown_path(target)}", "ok")


def _facts(session: CliSession, args: list[str]) -> None:
    session.console.print(render.facts_panel(demo.facts_text()))


def _history(session: CliSession, args: list[str]) -> None:
    session.console.print(render.history_table(session.history))


def _clear(session: CliSession, args: list[str]) -> None:
    session.console.clear()


def _quit(session: CliSession, args: list[str]) -> None:
    """Handled by ``dispatch`` (it returns False); listed for /help and completion."""


COMMANDS: dict[str, Command] = {
    c.name: c
    for c in (
        Command("/help", "", "this list of commands", _help),
        Command(
            "/trace", "", "the full trace of the last analysis: states, tool calls, answer", _trace
        ),
        Command(
            "/evidence", "", "the evidence of the last answer: label, kind, sentence", _evidence
        ),
        Command("/review", "", "accept, modify or reject the last analysis", _review),
        Command(
            "/replay",
            "",
            "replay the last analysis: MATCH or MISMATCH and the differences",
            _replay,
        ),
        Command(
            "/model",
            "[<source> <model>]",
            "list the model sources and models; with arguments, switch the model",
            _model,
        ),
        Command("/benchmark", "", "the latest model benchmark tables", _benchmark),
        Command(
            "/examples",
            "[n]",
            "the recorded scenario examples; with n, show one from its record (no model call)",
            _examples,
        ),
        Command(
            "/export",
            "[path]",
            "write the last trace as JSON (default runs/cli-exports/<analysis_id>.trace.json)",
            _export_cmd,
        ),
        Command("/facts", "", "the recorded project facts", _facts),
        Command("/history", "", "the questions of this session and their outcomes", _history),
        Command("/clear", "", "clear the screen", _clear),
        Command("/quit", "", "leave (also /exit or Ctrl+D)", _quit),
    )
}


def dispatch(session: CliSession, line: str) -> bool:
    """Run one slash command line; False means quit. A failing command prints one line."""
    parts = line.strip().split()
    if not parts:
        return True
    name, args = parts[0].lower(), parts[1:]
    if name in QUIT_NAMES:
        return False
    command = COMMANDS.get(name)
    if command is None:
        _say(session, cli_app.UNKNOWN_COMMAND, "muted")
        close = difflib.get_close_matches(name, [*COMMANDS, "/exit"], n=1, cutoff=0.6)
        if close:
            _say(session, f"Did you mean {close[0]}?", "muted")
        return True
    try:
        command.handler(session, args)
    except KeyboardInterrupt:
        _say(session, "Cancelled.", "muted")
    except sqlite3.OperationalError:
        _say(session, cli_app.DB_BUSY, "bad")
    except Exception as exc:  # noqa: BLE001 - a command failure is a line, not a traceback
        failure = _failure(exc)  # any address taken out
        detail = f"{failure['error']}: {failure['message']}".rstrip(": ")
        _say(session, f"{command.name} failed ({detail})", "bad")
    return True


# --- completion ----------------------------------------------------------------------------------
class BistCompleter(Completer):
    """Command names after ``/``; sources after ``/model ``; model tags after
    ``/model <source> ``; example numbers after ``/examples ``."""

    def __init__(self, session: CliSession, *, ttl_s: float = LISTING_TTL_S) -> None:
        self.session = session
        self.ttl_s = ttl_s
        self._cached: tuple[float, dict] | None = None

    def _listing(self) -> dict:
        """The model listing, reused for ``ttl_s`` (each listing asks every source)."""
        now = time.monotonic()
        if self._cached is None or now - self._cached[0] > self.ttl_s:
            try:
                listing = self.session.models.listing()
            except Exception:  # noqa: BLE001 - nothing to offer when the listing fails
                listing = {}
            self._cached = (now, listing)
        return self._cached[1]

    @staticmethod
    def _matching(partial: str, options: Iterable[str]) -> Iterable[Completion]:
        for option in options:
            if option.startswith(partial):
                yield Completion(option, start_position=-len(partial))

    def get_completions(
        self, document: Document, complete_event: CompleteEvent
    ) -> Iterable[Completion]:
        text = document.text_before_cursor.lstrip()
        if not text.startswith("/"):
            return
        if " " not in text:
            word = text.lower()
            for name, command in COMMANDS.items():
                if name.startswith(word):
                    yield Completion(name, start_position=-len(text), display_meta=command.help)
            return
        head, rest = text.split(" ", 1)
        words = rest.split()
        if not rest or rest.endswith(" "):
            words.append("")
        head = head.lower()
        if head == "/model" and not self.session.locked:
            sources = self._listing().get("sources") or []
            if len(words) == 1:
                ids = [str(s.get("id") or "") for s in sources]
                yield from self._matching(words[0], ids)
            elif len(words) == 2:
                for source in sources:
                    if source.get("id") == words[0]:
                        names = [str(m) for m in source.get("models") or []]
                        yield from self._matching(words[1], names)
        elif head == "/examples" and len(words) == 1:
            _, files = _example_files()
            yield from self._matching(words[0], [str(n) for n in files])


def make_completer(session: CliSession) -> Completer:
    """The prompt's completer (``cli.__main__``); threaded so a slow model listing never
    holds up typing."""
    return ThreadedCompleter(BistCompleter(session))
