"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The slash commands of ``bist`` and their completion. Every command reads what the web UI and
the scripts already produce: the stored trace (``trace_export.export_analysis``), the replay
(``harness.replay`` with the page's replay rules), the latest benchmark
(``eval.benchmark.latest_path``), the recorded example runs (``runs/examples-*``), the project
facts (``demo.facts_text``) and the model sources (``ui.models.ModelChoice``).

Nothing here writes or changes answer text. Model sources are shown by label only; an error
line goes through ``harness.machine._failure``, which takes any server address out. The only
files written are ``/export`` (only inside the repository), the chart PNGs of ``/chart``
(only under ``runs/cli-charts``) and the answer pages (``cli.answer_page``, only under
``runs/cli-pages``).

The answer page: after every answer with an analysis id ``cli.app`` writes it
(``write_answer_page``); on a colour terminal each answer badge that has a card is an OSC 8 link
to the card's redirect file (``card_links``) and one line links to the page (``page_line``);
plain mode prints the page's path. ``/open`` opens the page, ``/evidence`` links its labels.

``/chart`` draws the web UI's own display data (``ui.series.build_series`` and the evidence
cards' ``chart`` dicts) with ``cli.charts``; it adds nothing to the answer. The Sixel image is
written straight to the terminal stream (Rich would wrap it), only when the terminal can show
it; a piped or ``--no-color`` session gets the plain file path and no escape sequence at all.
The same code path draws the main chart under an answer (``chart_after_answer``, called by
``cli.app``). ``cli.charts`` loads matplotlib, so it is imported only when a chart is drawn.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
import webbrowser
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from prompt_toolkit.completion import CompleteEvent, Completer, Completion, ThreadedCompleter
from prompt_toolkit.document import Document
from rich.style import Style
from rich.text import Text

from bist_harness import demo, trace_export
from bist_harness.cli import answer_page, render, report, status
from bist_harness.cli import app as cli_app
from bist_harness.config import REPO_ROOT
from bist_harness.eval import benchmark
from bist_harness.harness import model_card, replay
from bist_harness.harness import session as harness_session
from bist_harness.harness.machine import MODEL_UNAVAILABLE, _failure
from bist_harness.ui import series as ui_series
from bist_harness.ui import view as ui_view
from bist_harness.ui.labels import data_until as capped_until
from bist_harness.ui.server import REPLAY_FAILED, _replay_payload

if TYPE_CHECKING:
    from bist_harness.cli.app import CliSession
    from bist_harness.harness.session import Analysis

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
REPORT_DIR = ("runs", "reports")  # where /report writes, under the repository
_ANALYSIS_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")  # never a path
EXAMPLE_TITLE = "Recorded example (no model call)"
CHART_DIR = ("runs", "cli-charts")  # chart PNGs, under the repository (runs/ is outside git)
NO_CHART = "No chart for this analysis."
CHART_LINK = "↗ Click to expand (full-size PNG)"  # when the interactive page is missing
INSPECT_LINK = "↗ Click to inspect (interactive chart)"  # the page: hover values, as on the web
CHART_WORDS = ("list", "open")  # /chart list, /chart open
PAGE_DIR = ("runs", "cli-pages")  # the answer pages, under the repository (outside git)
# ``cli.charts.SOURCE``, repeated so that writing a page never loads matplotlib (a test keeps
# the two equal)
PAGE_SOURCE = "Display data from the analysis's own tool calls"
PAGE_FAILED = "The answer page could not be written"
OPEN_FULL = "↗ Open the full answer"  # the colour line, an OSC 8 link to the page
FULL_ANSWER = "Full answer:"  # the plain line, with the page's path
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
    view = session.last_view
    if view is None:
        _say(session, NO_ANALYSIS, "muted")
        return
    page = page_path(view)
    links = card_links(session, view, page if page is not None and page.exists() else None)
    session.console.print(render.evidence_table(view, links=links))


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
    session.model_status = _connect(session, model)
    _say_connection(session, session.model_status)


def _connect(session: CliSession, model: str) -> status.ModelStatus:
    """The connection check (a real one-word answer) behind a spinner in colour mode."""
    if session.plain:
        return status.check(session.models)
    with session.console.status(f"Connecting to {model}… (Ctrl+C to skip)"):
        return status.check(session.models)


def _say_connection(session: CliSession, model_status: status.ModelStatus) -> None:
    """One line: connected with the answer time, or what went wrong (never the address)."""
    if model_status.state == "connected":
        took = model_status.seconds
        _say(session, f"{render.OK} Connected  ·  answered in {took:.1f} s", "ok")
    elif model_status.state == "silent":
        _say(session, f"{render.BAD} The model is listed but did not answer.", "bad")
    elif model_status.state == "skipped":
        _say(session, "Connection check skipped.", "muted")
    else:
        _say(session, f"{render.BAD} Model {status.describe(model_status)}.", "bad")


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


# --- /report -------------------------------------------------------------------------------------
def _report_cmd(session: CliSession, args: list[str]) -> None:
    """The stored answer as text to paste and a short PDF (``cli.report``), from its record."""
    if args:
        analysis_id = args[0].strip()
        if not _ANALYSIS_ID.match(analysis_id):
            _say(session, "Report refused: not an analysis id (AN-...).", "bad")
            return
    else:
        analysis_id = _last_id(session)
        if analysis_id is None:
            return
    conn = session.store()
    try:
        analysis = harness_session.load(analysis_id, conn)
    except KeyError:
        _say(session, NOT_FOUND, "bad")
        return
    finally:
        conn.close()
    today = analysis.today or session.today
    last_price = getattr(session.runner, "data_until", None)
    view = ui_view.build_view(analysis, today=today, data_until=last_price)
    if last_price:  # the view keeps it for its steps only; the report names it
        view["data_until"] = capped_until(today, last_price)
    try:
        series = _series(session, analysis)
    except Exception:  # noqa: BLE001 - the page is written without its price chart
        series = None
    # the trace as /export writes it, and its summary below the answer with the file's SHA-256
    trace = _export(session, analysis_id)
    trace_text = report.trace_json(trace) if trace is not None else None
    appendix = ""
    if trace is not None and trace_text is not None:
        digest = hashlib.sha256(trace_text.encode("utf-8")).hexdigest()
        name = f"{report.file_stem(view)}.trace.json"
        appendix = report.trace_section_html(trace, file_name=name, sha256=digest)
    # the full answer page ("Open the full answer"), so the HTML and the PDF are one document
    page = answer_page.page_html(view, series, source=_page_source(series), appendix=appendix)
    files = report.write(
        view, REPO_ROOT.joinpath(*REPORT_DIR), page_html=page, trace_text=trace_text
    )
    _say(session, f"Text written to {_shown_path(files.text)} (paste it as it is)", "ok")
    if files.trace is not None:
        _say(session, f"Trace written to {_shown_path(files.trace)}", "ok")
    if files.pdf is not None:
        _say(session, f"PDF written to {_shown_path(files.pdf)}", "ok")
    else:
        _say(
            session,
            f"No PDF: neither Edge nor Chrome printed it; print {_shown_path(files.html)} "
            "from a browser instead.",
            "muted",
        )


# --- /chart --------------------------------------------------------------------------------------
# ``cli.charts.DRAWABLE_KINDS``, repeated here so that counting the evidence charts never loads
# matplotlib (a test keeps the two equal).
DRAWABLE_KINDS = frozenset(
    {
        "sector_bars",
        "weekday_bars",
        "backtest_bars",
        "quarter_reaction",
        "return_pair",
        "reversal_split",
    }
)


def drawable_charts(view: dict | None) -> list[tuple[int, dict]]:
    """The evidence card charts ``/chart <n>`` draws, numbered from 1: the drawable kinds,
    without a ``return_pair`` of fewer than two bars (the web page merges the pair into the
    first card, so the second one is not a chart of its own). Reads the view only."""
    kept = []
    for card in (view or {}).get("cards") or []:
        chart = card.get("chart") if isinstance(card, dict) else None
        if not isinstance(chart, dict) or chart.get("kind") not in DRAWABLE_KINDS:
            continue
        if chart.get("kind") == "return_pair" and len(chart.get("bars") or []) < 2:
            continue
        kept.append(chart)
    return list(enumerate(kept, start=1))


def _stored(session: CliSession, analysis_id: str) -> Analysis | None:
    """The stored analysis, or None when it is not in the records."""
    conn = session.store()
    try:
        return harness_session.load(analysis_id, conn)
    except KeyError:
        return None
    finally:
        conn.close()


def _series(session: CliSession, analysis: Analysis | None) -> dict | None:
    """The web UI's price chart of the analysis (``ui.series.build_series``), or None."""
    if analysis is None:
        return None
    return ui_series.build_series(analysis, today=session.today)


def _chart_path(analysis_id: str, name: str) -> Path:
    """``runs/cli-charts/<analysis_id>-<name>.png``; the id is reduced to safe file-name
    characters, so the PNG never lands outside the chart folder."""
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", analysis_id) or "analysis"
    return REPO_ROOT.joinpath(*CHART_DIR, f"{safe}-{name}.png")


def _sixel_allowed(session: CliSession) -> bool:
    """Sixel only in colour, and only with ``--images sixel`` or (``auto``) a terminal stream
    in a Windows Terminal session (``WT_SESSION``) that is not VS Code's terminal (which
    inherits ``WT_SESSION`` when started from Windows Terminal). Piped, ``--no-color`` and a
    legacy Windows console (no VT, the DCS would print as text): never."""
    if session.plain or getattr(session.console, "legacy_windows", False):
        return False
    mode = getattr(session, "images", "auto")
    if mode == "sixel":
        return True
    if mode != "auto":
        return False
    try:
        tty = bool(session.console.file.isatty())
    except (AttributeError, ValueError, OSError):
        tty = False
    in_wt = bool(os.environ.get("WT_SESSION")) and os.environ.get("TERM_PROGRAM") != "vscode"
    return tty and in_wt


def _show(session: CliSession, path: Path) -> None:
    """The drawn PNG in the terminal: Sixel when allowed, then the link: to the interactive page
    next to the PNG (``cli.page``) when it was written, else to the PNG itself. Plain mode (and
    ``--images off``) prints the paths only."""
    session.last_chart = path
    shown = _shown_path(path)
    page = _page_of(path)
    mode = getattr(session, "images", "auto")
    if session.plain or mode == "off":
        if page is not None:
            _say(session, f"Interactive chart: {_shown_path(page)}")
        _say(session, f"Chart saved: {shown}")
        return
    if _sixel_allowed(session):
        from bist_harness.cli import sixel

        # no wider than the answer panel above it (``render.READ_WIDTH`` columns)
        cells = min(session.console.width, render.READ_WIDTH)
        data = sixel.encode_png(path, width=sixel.clamp_width(cells))
        stream = session.console.file  # raw: Rich would wrap or escape the sequence
        # the extra line: the terminal leaves the cursor on the image's last text row, which
        # the image's bottom pixels still cover; the link goes one row lower
        stream.write(data + "\n\n")
        stream.flush()
    target, text = (page, INSPECT_LINK) if page is not None else (path, CHART_LINK)
    link = Text.assemble(
        (text, Style(link=target.resolve().as_uri())),
        "  ",
        (_shown_path(target), "muted"),
    )
    session.console.print(link)


def _page_of(png: Path) -> Path | None:
    """The interactive page drawn with ``png`` (same name, ``.html``), when it exists."""
    page = png.with_suffix(".html")
    return page if page.exists() else None


def _draw(session: CliSession, path: Path, draw: Callable[[], object]) -> Path:
    """Draw the PNG at ``path``. The earlier PNG and page of that name go first, so a failed
    redraw never leaves an older chart behind under the current name."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    path.with_suffix(".html").unlink(missing_ok=True)
    if session.plain:
        draw()
    else:
        with session.console.status("Drawing the chart…"):
            draw()
    return path


def _write_page(png: Path, chart: dict, *, title: str, subtitle: str, source: str) -> None:
    """The interactive page next to ``png``. It is a convenience: when it cannot be written the
    link falls back to the PNG (no message, no traceback) and no half-written page is left."""
    from bist_harness.cli import page  # the web UI's charts.js inside one HTML file

    target = png.with_suffix(".html")
    try:
        page.write_page(chart, target, title=title, subtitle=subtitle, source=source)
    except Exception:  # noqa: BLE001 - the PNG link is shown instead
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass


def _caption(chart: dict) -> str:
    """The page's subtitle as the web UI writes it: ``TICKER, caption``."""
    parts = [str(chart.get(key) or "") for key in ("ticker", "caption")]
    return ", ".join(part for part in parts if part)


def _main_png(session: CliSession, analysis_id: str, series: dict) -> Path:
    """The main chart's PNG and its interactive page."""
    from bist_harness.cli import charts as cli_charts  # matplotlib: only when drawing

    path = _chart_path(analysis_id, "main")
    _draw(session, path, lambda: cli_charts.main_png(series, path))
    title = str(series.get("title") or "Price chart")
    if series.get("ticker"):
        title = f"{series['ticker']} · {title}"
    source = cli_charts.source_line(series.get("snapshot_id"))
    subtitle = str(series.get("caption") or "")  # the ticker is already in the title
    _write_page(path, series, title=title, subtitle=subtitle, source=source)
    return path


def show_main(session: CliSession, analysis_id: str, series: dict) -> None:
    """Draw and show the main chart: the one code path of ``/chart`` and of the chart that
    follows an answer."""
    _show(session, _main_png(session, analysis_id, series))


_LOOK_UP = object()  # ``chart_after_answer``: find the main chart's series itself


def main_series(session: CliSession, view: dict | None) -> dict | None:
    """The main chart's display series of the answer's stored analysis, or None."""
    analysis_id = (view or {}).get("analysis_id")
    if isinstance(analysis_id, str) and analysis_id:
        return _series(session, _stored(session, analysis_id))
    return None


def chart_after_answer(session: CliSession, view: dict | None, series=_LOOK_UP) -> None:
    """After an answer (``cli.app``): the main chart, drawn exactly as ``/chart`` draws it, when
    the analysis has one; with ``--images off`` the ``/chart`` hint instead. Evidence charts
    are never drawn here, only counted in one line. An answer without a chart prints nothing.
    Errors are left to the caller, which prints one line."""
    if not view:
        return
    analysis_id = view.get("analysis_id")
    if series is _LOOK_UP:  # ``cli.app`` passes the series it already looked up
        series = main_series(session, view)
    if series is not None:
        if getattr(session, "images", "auto") == "off":
            _say(session, cli_app.CHART_HINT, "muted")
        else:
            show_main(session, analysis_id, series)
    cards = len(drawable_charts(view))
    if cards:
        more = "more " if series is not None else ""
        noun = "chart" if cards == 1 else "charts"
        _say(session, f"/chart list for {cards} {more}{noun}", "muted")


def _chart_list(session: CliSession, series: dict | None, cards: list[tuple[int, dict]]) -> None:
    if series is None and not cards:
        _say(session, NO_CHART, "muted")
        return
    table = render._table("Charts of the last analysis")
    table.add_column("#", justify="right", no_wrap=True, style="accent")
    table.add_column("Kind", no_wrap=True)
    table.add_column("Title", ratio=1, overflow="fold")
    if series is not None:
        render._row(table, "main", "price_series", Text(str(series.get("title") or "")))
    for n, chart in cards:
        render._row(table, str(n), str(chart.get("kind")), Text(str(chart.get("title") or "")))
    session.console.print(table)
    hint = Text.assemble(
        ("/chart", "accent"),
        (" draws the main chart, ", "muted"),
        ("/chart <n>", "accent"),
        (" an evidence chart", "muted"),
    )
    session.console.print(hint)


def _open_png(path: Path) -> None:
    """Open the PNG in the default image viewer (Windows), else the default browser."""
    if sys.platform == "win32":
        os.startfile(str(path))  # noqa: S606 - a PNG this session wrote under runs/cli-charts
    else:
        webbrowser.open(path.resolve().as_uri())


def _of_analysis(path: Path | None, analysis_id: str) -> bool:
    """True when ``path`` is an existing chart PNG of ``analysis_id`` (main or numbered)."""
    if path is None:
        return False
    path = Path(path)
    main = _chart_path(analysis_id, "main")
    safe = main.name.removesuffix("-main.png")
    named = re.fullmatch(re.escape(safe) + r"-(main|\d+)\.png", path.name) is not None
    return named and path.parent == main.parent and path.exists()


def _chart_open(session: CliSession) -> None:
    """The last drawn PNG of the current analysis in the default viewer; when none was drawn
    for it yet, its main chart is drawn first (never an earlier analysis's PNG)."""
    analysis_id = _last_id(session)
    if analysis_id is None:
        return
    path = getattr(session, "last_chart", None)
    if not _of_analysis(path, analysis_id):
        series = _series(session, _stored(session, analysis_id))
        if series is None:
            if drawable_charts(session.last_view):
                _say(session, "No price chart; draw one with /chart <n> first.", "muted")
            else:
                _say(session, NO_CHART, "muted")
            return
        path = _main_png(session, analysis_id, series)
        session.last_chart = path
    target = _page_of(Path(path)) or Path(path)  # the interactive page when it was written
    _open_png(target)
    _say(session, f"Opened {_shown_path(target)}", "muted")


def _is_number(word: str) -> bool:
    """Plain decimal digits (not ``²``), short enough for ``int``."""
    return word.isdecimal() and len(word) <= 6


def _chart(session: CliSession, args: list[str]) -> None:
    """``/chart`` the main chart, ``/chart <n>`` an evidence chart, ``/chart list``,
    ``/chart open`` (the current analysis's last drawn PNG in the default viewer)."""
    view = session.last_view
    if view is None:
        _say(session, NO_ANALYSIS, "muted")
        return
    word = args[0].lower() if args else ""
    if word == "open":
        _chart_open(session)
        return
    if word and word != "list" and not _is_number(word):
        _say(session, "Usage: /chart, /chart <n>, /chart list or /chart open", "muted")
        return
    analysis_id = _last_id(session)
    if analysis_id is None:
        return
    cards = drawable_charts(view)
    if _is_number(word):
        if not cards:
            _say(session, "This analysis has no evidence charts.", "muted")
            return
        number = int(word)
        found = dict(cards)
        if number not in found:
            numbers = ", ".join(str(n) for n, _ in cards)
            _say(session, f"No chart {word}. Use /chart <n> with n in {numbers}.", "muted")
            return
        analysis = _stored(session, analysis_id)
        snapshot = analysis.snapshot_id if analysis is not None else None
        from bist_harness.cli import charts as cli_charts  # matplotlib: only when drawing

        path = _chart_path(analysis_id, str(number))
        chart = found[number]
        _draw(session, path, lambda: cli_charts.card_png(chart, path, snapshot_id=snapshot))
        title = str(chart.get("title") or f"Evidence chart {number}")
        source = cli_charts.source_line(snapshot)
        _write_page(path, chart, title=title, subtitle=_caption(chart), source=source)
        _show(session, path)
        return
    series = _series(session, _stored(session, analysis_id))
    if word == "list":
        _chart_list(session, series, cards)
        return
    if series is None:
        if cards:
            _say(session, "This analysis has no price chart; see /chart list.", "muted")
        else:
            _say(session, NO_CHART, "muted")
        return
    show_main(session, analysis_id, series)


# --- the answer page and /open --------------------------------------------------------------------
def page_dir() -> Path:
    """``runs/cli-pages`` under the repository."""
    return REPO_ROOT.joinpath(*PAGE_DIR)


def page_path(view: dict | None) -> Path | None:
    """Where the answer page of ``view`` is written, or None when it has no analysis id."""
    analysis_id = (view or {}).get("analysis_id")
    if not isinstance(analysis_id, str) or not analysis_id:
        return None
    return page_dir() / f"{answer_page._safe(analysis_id, 'analysis')}.html"


def _page_source(series: dict | None) -> str:
    """The page's source line, as under every chart (``cli.charts.source_line``)."""
    snapshot = series.get("snapshot_id") if isinstance(series, dict) else None
    return f"{PAGE_SOURCE} · snapshot {snapshot}" if snapshot else PAGE_SOURCE


def write_answer_page(view: dict, series: dict | None) -> Path | None:
    """Write the answer page of ``view`` (``series``: the main price series, else None); None
    when the view has no analysis id. Errors are raised; ``page_failed`` prints them."""
    return answer_page.write(view, series, page_dir(), source=_page_source(series))


def page_failed(session: CliSession, exc: BaseException) -> None:
    """The one muted line of a page that could not be written (any address taken out)."""
    failure = _failure(exc)
    detail = f"{failure['error']}: {failure['message']}".rstrip(": ")
    _say(session, f"{PAGE_FAILED} ({detail})", "muted")


def card_links(session: CliSession, view: dict, page: Path | None) -> dict[str, str] | None:
    """Card id → the URI of its redirect file next to ``page``, for the badges that link on a
    colour terminal; None in plain mode or without a page. A card whose redirect is missing
    gets no link."""
    analysis_id = view.get("analysis_id")
    if session.plain or page is None or not isinstance(analysis_id, str) or not analysis_id:
        return None
    links = {}
    for card_id in answer_page._card_ids(view):
        redirect = answer_page.card_link(page.parent, analysis_id, card_id)
        if redirect.exists():
            links[card_id] = redirect.resolve().as_uri()
    return links or None


def page_line(session: CliSession, view: dict, page: Path) -> None:
    """Under the answer: the OSC 8 link to the page on a colour terminal, else its path."""
    shown = _shown_path(page)
    if session.plain:
        _say(session, f"{FULL_ANSWER} {shown}")
        return
    evidence = len(view.get("evidence") or [])
    cards = len(view.get("cards") or [])
    noun = "card" if cards == 1 else "cards"
    text = f"{OPEN_FULL} ({evidence} evidence · {cards} {noun})"
    session.console.print(
        Text.assemble((text, Style(link=page.resolve().as_uri())), "  ", (shown, "muted"))
    )


def _open_page(path: Path) -> None:
    """Open the page in the default browser: ``os.startfile`` on Windows, else (or when that
    fails) ``webbrowser``."""
    if sys.platform == "win32":
        try:
            os.startfile(str(path))  # noqa: S606 - a page this session wrote under runs/cli-pages
            return
        except OSError:
            pass
    webbrowser.open(path.resolve().as_uri())


def _open(session: CliSession, args: list[str]) -> None:
    """The last answer's page in the default browser, written first when it is missing."""
    analysis_id = _last_id(session)
    if analysis_id is None:
        return
    view = session.last_view or {}
    page = page_path(view)
    if page is None or not page.exists():
        try:
            series = main_series(session, view)
        except Exception:  # noqa: BLE001 - the page is written without its price chart
            series = None
        try:
            page = write_answer_page(view, series)
        except Exception as exc:  # noqa: BLE001 - one muted line, nothing opened
            page_failed(session, exc)
            return
        if page is None:
            return
    _open_page(page)
    _say(session, f"Opened {_shown_path(page)}", "muted")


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
        Command(
            "/chart",
            "[n|list|open]",
            "the last analysis's chart; n an evidence chart; list them; open the last PNG",
            _chart,
        ),
        Command("/open", "", "open the last answer's full page in the browser", _open),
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
        Command(
            "/report",
            "[analysis_id]",
            "the last (or a stored) answer as text to paste and a short PDF (runs/reports/)",
            _report_cmd,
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
    ``/model <source> ``; example numbers after ``/examples ``; ``list``, ``open`` and the
    evidence chart numbers after ``/chart ``."""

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
        elif head == "/chart" and len(words) == 1:
            try:
                numbers = [str(n) for n, _ in drawable_charts(self.session.last_view)]
            except Exception:  # noqa: BLE001 - completion never fails the prompt
                numbers = []
            yield from self._matching(words[0], [*CHART_WORDS, *numbers])


def make_completer(session: CliSession) -> Completer:
    """The prompt's completer (``cli.__main__``); threaded so a slow model listing never
    holds up typing."""
    return ThreadedCompleter(BistCompleter(session))
