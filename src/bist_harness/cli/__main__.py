"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

``bist`` (and ``python -m bist_harness.cli``): the BIST Harness in the terminal. The same
options, model sources and harness run as the web UI (``python -m bist_harness.ui``); the
model address stays in the environment and is never printed, only its source label.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from rich.console import Console

from bist_harness import demo
from bist_harness.cli import commands, render, status
from bist_harness.cli.app import CliSession
from bist_harness.cli.theme import theme_for
from bist_harness.config import REPO_ROOT, Settings
from bist_harness.eval import run_eval
from bist_harness.harness import model_card, session
from bist_harness.harness.machine import HARNESS_VERSION
from bist_harness.llm.client import OllamaClient
from bist_harness.storage import db
from bist_harness.ui import labels
from bist_harness.ui.__main__ import _last_price_date, _valid_date, make_probe
from bist_harness.ui.jobs import JobRunner
from bist_harness.ui.models import LOCAL_OLLAMA_URL, ModelChoice, Source

HISTORY_PATH = REPO_ROOT / "runs" / "cli-history"  # runs/ is outside git


def _utf8_streams() -> None:
    """UTF-8 out and err (and piped in) where the stream allows it; unencodable characters
    become ``?``. A console stdin is left to prompt_toolkit."""
    streams = [sys.stdout, sys.stderr]
    if not _isatty(sys.stdin):
        streams.append(sys.stdin)  # a question piped from a UTF-8 file keeps its letters
    for stream in streams:
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):  # a replaced or detached stream
            pass


def _isatty(stream) -> bool:
    try:
        return bool(stream.isatty())
    except (AttributeError, ValueError, OSError):
        return False


FLUSH_LIMIT = 10_000  # key events dropped at most by one flush (a guard, never reached)


def _flush_console_input() -> None:
    """Drop the keys typed while an analysis ran (they wait in the console's input buffer and
    would otherwise answer the review prompt). Never raises: no console, nothing to drop."""
    try:
        if sys.platform == "win32":
            import msvcrt

            for _ in range(FLUSH_LIMIT):
                if not msvcrt.kbhit():
                    break
                msvcrt.getwch()
        else:
            import termios

            termios.tcflush(sys.stdin, termios.TCIFLUSH)
    except Exception:  # noqa: BLE001 - a console that cannot be flushed is left as it is
        pass


_CONSOLE_FLUSH = object()  # ``_one_key``'s default: flush the real console when it reads it


def _one_key(
    prompt: str,
    keys: str,
    *,
    input=None,  # noqa: A002
    output=None,
    flush=_CONSOLE_FLUSH,
) -> str:
    """One key press from ``keys`` (other keys, Enter included, are ignored); Ctrl+C / Ctrl+D
    raise. Keys typed before the prompt appears are dropped first: the console buffer
    (``flush``, by default only when reading the real console) and prompt_toolkit's own
    typeahead (keys read past the end of the previous prompt)."""
    from prompt_toolkit import PromptSession
    from prompt_toolkit.application.current import get_app_session
    from prompt_toolkit.input.typeahead import clear_typeahead
    from prompt_toolkit.key_binding import KeyBindings

    if flush is _CONSOLE_FLUSH:
        flush = _flush_console_input if input is None else None
    if flush is not None:
        flush()
    try:
        clear_typeahead(input if input is not None else get_app_session().input)
    except Exception:  # noqa: BLE001 - nothing kept, nothing to clear
        pass

    bindings = KeyBindings()

    @bindings.add("<any>")
    def _ignore(event) -> None:  # neither typed nor accepted
        pass

    @bindings.add("enter")
    @bindings.add("c-j")
    def _no_accept(event) -> None:  # a reflexive Enter neither skips nor accepts
        pass

    for key in keys:

        @bindings.add(key)
        def _pick(event, key=key) -> None:
            event.app.exit(result=key)

    @bindings.add("c-c")
    def _interrupt(event) -> None:
        event.app.exit(exception=KeyboardInterrupt)

    @bindings.add("c-d")
    def _eof(event) -> None:
        event.app.exit(exception=EOFError)

    return PromptSession(key_bindings=bindings, input=input, output=output).prompt(prompt)


def _terminal_input(cli: CliSession):
    """``read_line``, ``read_key`` and ``read_reason`` on a real console (prompt_toolkit);
    only questions and commands go to the history file, never review reasons."""
    from prompt_toolkit import PromptSession
    from prompt_toolkit.history import FileHistory

    completer = None
    try:
        from bist_harness.cli import commands  # Task 4: the slash commands and completion
    except ImportError:
        commands = None
    make_completer = getattr(commands, "make_completer", None)
    if callable(make_completer):
        completer = make_completer(cli)
    HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    prompt_session = PromptSession(
        history=FileHistory(str(HISTORY_PATH)),
        completer=completer,
        # model, source, connection state: redrawn with every prompt, so /model shows at once
        bottom_toolbar=lambda: status.toolbar(cli.models, cli.model_status, cli.today, cli.locked),
        style=None if cli.plain else status.toolbar_style(),  # --no-color: plain reverse bar
    )
    return prompt_session.prompt, _one_key, PromptSession().prompt


def _piped_key(prompt: str, keys: str) -> str:
    """The whole line; the session accepts it only when it is exactly one key."""
    return input(prompt).strip().lower()


def main(argv: Sequence[str] | None = None) -> int:
    try:
        return _main(argv)
    except KeyboardInterrupt:  # Ctrl+C at startup (the model probe) or between steps
        return 130


def _main(argv: Sequence[str] | None) -> int:
    parser = argparse.ArgumentParser(prog="bist", description="BIST Harness in the terminal")
    parser.add_argument("--today", default=labels.DEFAULT_TODAY, help="reference date YYYY-MM-DD")
    parser.add_argument("--model", default=None, help="model tag (default: BIST_LLM_MODEL)")
    parser.add_argument("--constrained-tools", action="store_true")
    parser.add_argument(
        "--lock-model",
        action="store_true",
        help="presentation: the model cannot be switched from the session",
    )
    parser.add_argument("--no-color", action="store_true", help="plain text, ASCII logo")
    parser.add_argument("--ask", metavar="QUESTION", help="ask one question, print the answer")
    parser.add_argument(
        "--report",
        action="store_true",
        help="with --ask: also write the answer as text to paste and a short PDF (runs/reports/)",
    )
    parser.add_argument(
        "--images",
        choices=("auto", "sixel", "link", "off"),
        default="auto",
        help=(
            "charts under answers and /chart: auto (Sixel image in Windows Terminal), sixel, "
            "link, or off (no chart under answers; /chart prints the path only)"
        ),
    )
    args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))
    if not _valid_date(args.today):
        print("error: --today must be a date as YYYY-MM-DD", file=sys.stderr)
        return 2
    if args.report and args.ask is None:
        print("error: --report needs --ask (in a session, type /report)", file=sys.stderr)
        return 2

    _utf8_streams()
    color = not args.no_color and _isatty(sys.stdout)
    console = Console(
        theme=theme_for(color),
        color_system="auto" if color else None,
        highlight=False,
        emoji=False,
    )

    # The model and run wiring of ui/__main__.py:main, duplicated on purpose (ui/* is not
    # changed); keep the two in step.
    settings = Settings.from_env()
    client = demo._make_client(args.model)
    probe_client = OllamaClient(
        settings.llm_base_url, client.model, timeout_s=5.0, api=settings.llm_api
    )
    choice = ModelChoice(
        [
            Source("remote", "Remote machine", settings.llm_base_url, settings.llm_api),
            Source("local", "This computer", LOCAL_OLLAMA_URL, "ollama"),
        ],
        "remote",
        client.model,
        client_factory=OllamaClient,
    )
    constrained = args.constrained_tools

    def run(question, observer):
        conn = db.connect(session._store_path())  # a connection per job thread
        try:
            return demo.run_question(
                question,
                client=choice.client(),  # the model chosen when the job starts
                conn=conn,
                call_tool=run_eval._server_call_tool,
                today=args.today,
                constrained_tools=constrained,
                observer=observer,
                surface="cli",
                **({"planned": True} if demo.live_planned() else {}),
            )
        finally:
            conn.close()

    data_until = _last_price_date()
    runner = JobRunner(run, today=args.today, data_until=data_until)

    source_label = choice.source_label(choice.current()[0])
    # The logo first (the model row without a verdict yet), then the connection steps under it,
    # one at a time; the prompt comes after "Ready". The model state appears only once checked.
    console.print(
        render.splash(
            render.SplashInfo(
                model=client.model,
                source_label=source_label,
                delivered=client.model.removesuffix(":latest") == model_card.DEPLOYED_TAG,
                model_state="unknown",
                today=args.today,
                data_until=data_until,
                harness_version=HARNESS_VERSION,
                locked=args.lock_model,
                color=color,
            )
        )
    )
    # Interactive start: a listed model must also answer one tiny chat before it counts as
    # connected (this also loads it for the first question). ``--ask`` skips the chat: the
    # question itself is the check.
    model_status = status.startup(
        console,
        model=client.model,
        source_label=source_label,
        probe=make_probe(probe_client, client.model, settings.llm_api),
        client_factory=choice.client,
        chat=args.ask is None,
        color=color,
    )

    cli = CliSession(
        console,
        runner=runner,
        models=choice,
        today=args.today,
        locked=args.lock_model,
        store=lambda: db.connect(session._store_path()),
        read_line=input,
        read_key=_piped_key,
        auto_review=_isatty(sys.stdin),  # piped: the next line is a question, not a key
        images=args.images,
    )
    cli.model_status = model_status
    if args.ask is not None:
        if cli.ask(args.ask, charts=False) is None:  # no chart, no hint
            return 1
        if args.report:
            commands.dispatch(cli, "/report")
        return 0
    if _isatty(sys.stdin) and _isatty(sys.stdout):
        cli.read_line, cli.read_key, cli.read_reason = _terminal_input(cli)
    return cli.run()


if __name__ == "__main__":
    raise SystemExit(main())
