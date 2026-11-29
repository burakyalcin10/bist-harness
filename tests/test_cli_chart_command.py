"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

``/chart`` in the terminal session: the PNG under ``runs/cli-charts``, the Sixel image only in
a Windows Terminal session (or when forced), the click-to-expand link in colour mode and the
plain path when piped or ``--no-color``; the main chart drawn under each answer (the hint with
``--images off``, nothing in ``--ask``); ``/chart open``; completion; ``--images``.
No real console or model: recording consoles over string buffers (one that says it is a TTY),
``WT_SESSION`` set or removed per test, small PNGs in place of the matplotlib drawings except
in one end-to-end test that draws a real main chart from ``ui.series.build_series``.
"""

from __future__ import annotations

import io
import os
import webbrowser

import pytest
from PIL import Image
from prompt_toolkit.completion import CompleteEvent
from prompt_toolkit.document import Document
from rich.console import Console

from bist_harness.cli import __main__ as cli_main
from bist_harness.cli import app, commands, render, theme
from bist_harness.cli import charts as cli_charts
from bist_harness.harness import session
from bist_harness.storage import db
from bist_harness.ui import jobs, labels
from bist_harness.ui import series as ui_series

from .test_cli_app import offline_main  # noqa: F401  (fixture)
from .test_cli_commands import IPV4, TAILNET, TODAY, _models, _no_run, _reader, repo  # noqa: F401
from .test_offline import no_network  # noqa: F401  (fixture)
from .test_ui_series import TODAY as SERIES_TODAY
from .test_ui_series import analysis as series_analysis
from .test_ui_series import bars as bars  # noqa: F401  (autouse fixture: synthetic bars)

AID = "AN-chart00001"
LINK = "↗ Click to inspect (interactive chart)"
PNG_LINK = "↗ Click to expand (full-size PNG)"  # when the page cannot be written
SIXEL = "\x1bPq"
SIXEL_END = SIXEL[0] + chr(92)  # ESC + backslash: the end of the Sixel sequence
SERIES = {"kind": "price_series", "title": "Close and averages", "ticker": "THYAO"}


# --- consoles and sessions -----------------------------------------------------------------------
class _Stream(io.StringIO):
    """A string buffer that answers ``isatty`` as told (the real stdout of a terminal or pipe)."""

    def __init__(self, tty: bool) -> None:
        super().__init__()
        self.tty = tty

    def isatty(self) -> bool:
        return self.tty


def _console(*, color: bool, tty: bool) -> Console:
    return Console(
        record=True,
        color_system="truecolor" if color else None,
        force_terminal=color,
        legacy_windows=False,  # a VT terminal (Windows Terminal), whatever runs the tests
        width=100,
        file=_Stream(tty),
        theme=theme.theme_for(color),
    )


def _session(tmp_path, *, color=False, tty=False, images="auto", view=None):
    path = tmp_path / "store.sqlite"
    console = _console(color=color, tty=tty)
    s = app.CliSession(
        console,
        runner=jobs.JobRunner(_no_run, today=TODAY),
        models=_models(),
        today=TODAY,
        locked=False,
        store=lambda: db.connect(path),
        read_line=_reader([]),
        read_key=_reader([]),
        images=images,
    )
    s.last_view = view
    return s, console, path


def _raw(console) -> str:
    return console.file.getvalue()


def _lines(console) -> list[str]:
    return [line for line in console.export_text().splitlines() if line.strip()]


def _store(path, aid: str = AID) -> None:
    """A stored analysis ``aid`` (no tool calls) so ``/chart`` can load it."""
    a = session.Analysis(
        analysis_id=aid,
        question="q",
        created_at="t",
        model="m",
        snapshot_id="snap-1",
        adjustments_id="j",
    )
    a.outcome = "WATCH"
    conn = db.connect(path)
    try:
        session.save(a, conn)
    finally:
        conn.close()


def _cards(*charts: dict | None) -> list[dict]:
    return [{"card_id": f"c{i}", "chart": chart} for i, chart in enumerate(charts, start=1)]


def _bar(name: str, pct: float, role: str = "subject") -> dict:
    return {"name": name, "pct": pct, "role": role}


CARDS = _cards(
    {"kind": "sector_bars", "title": "Sector relative strength"},
    {"kind": "tiles", "title": "Key numbers"},  # not drawn
    None,
    {
        "kind": "return_pair",
        "title": "THYAO vs BIST 100",
        "bars": [_bar("THYAO", 1.0), _bar("XU100", 2.0, "index")],
    },
    {
        "kind": "return_pair",
        "title": "BIST 100 alone",
        "bars": [_bar("XU100", 2.0, "index")],
    },  # merged on the page
    {"kind": "weekday_bars", "title": "Weekday means"},
)


def _view(**extra) -> dict:
    return {"analysis_id": AID, "question": "q", "outcome": "WATCH", **extra}


class _Calls(list):
    colour: dict


@pytest.fixture
def drawn(monkeypatch):
    """Small PNGs in place of the matplotlib drawings; the calls are recorded."""
    calls = _Calls()
    colour = {"value": (200, 30, 30)}

    def write(path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (60, 30), colour["value"]).save(path)

    def main_png(series, path):
        calls.append(("main", series, path))
        write(path)
        return path

    def card_png(chart, path, *, snapshot_id=None):
        calls.append(("card", chart, path, snapshot_id))
        write(path)
        return path

    monkeypatch.setattr(cli_charts, "main_png", main_png)
    monkeypatch.setattr(cli_charts, "card_png", card_png)
    calls.colour = colour
    return calls


@pytest.fixture
def with_series(monkeypatch):
    seen = []

    def build(analysis, *, today):
        seen.append((analysis.analysis_id, today))
        return dict(SERIES)

    monkeypatch.setattr(ui_series, "build_series", build)
    return seen


@pytest.fixture
def no_series(monkeypatch):
    monkeypatch.setattr(ui_series, "build_series", lambda analysis, *, today: None)


@pytest.fixture
def wt(monkeypatch):
    monkeypatch.setenv("WT_SESSION", "00000000-0000-0000-0000-000000000000")


@pytest.fixture
def no_wt(monkeypatch):
    monkeypatch.delenv("WT_SESSION", raising=False)


def _png(repo, name: str = f"{AID}-main.png"):  # noqa: F811
    return repo / "runs" / "cli-charts" / name


# --- when the Sixel image is sent ---------------------------------------------------------------
def test_auto_sends_sixel_in_windows_terminal(tmp_path, repo, drawn, with_series, wt):  # noqa: F811
    s, console, path = _session(tmp_path, color=True, tty=True, view=_view())
    _store(path)
    assert commands.dispatch(s, "/chart") is True
    raw = _raw(console)
    assert SIXEL in raw and raw.count(SIXEL) == 1
    assert raw.index(SIXEL) < raw.index(LINK)  # the image, then the link under it
    assert _png(repo).exists()
    assert with_series == [(AID, TODAY)]


def test_auto_without_windows_terminal_shows_only_the_link(
    tmp_path,
    repo,  # noqa: F811
    drawn,
    with_series,
    no_wt,
):
    s, console, path = _session(tmp_path, color=True, tty=True, view=_view())
    _store(path)
    commands.dispatch(s, "/chart")
    raw = _raw(console)
    assert SIXEL not in raw and "\x1bP" not in raw
    assert LINK in raw


def test_auto_not_a_tty_sends_no_sixel(tmp_path, repo, drawn, with_series, wt):  # noqa: F811
    s, console, path = _session(tmp_path, color=True, tty=False, view=_view())
    _store(path)
    commands.dispatch(s, "/chart")
    assert "\x1bP" not in _raw(console)


def test_images_sixel_forces_the_image(tmp_path, repo, drawn, with_series, no_wt):  # noqa: F811
    s, console, path = _session(tmp_path, color=True, tty=False, images="sixel", view=_view())
    _store(path)
    commands.dispatch(s, "/chart")
    assert SIXEL in _raw(console)


@pytest.mark.parametrize("mode", ["link", "off"])
def test_images_link_and_off_never_send_sixel(
    tmp_path,
    repo,  # noqa: F811
    drawn,
    with_series,
    wt,
    mode,
):
    s, console, path = _session(tmp_path, color=True, tty=True, images=mode, view=_view())
    _store(path)
    commands.dispatch(s, "/chart")
    raw = _raw(console)
    assert "\x1bP" not in raw
    assert _png(repo).exists()  # the PNG is still written
    out = console.export_text()  # link: the page; off: both paths
    assert f"runs/cli-charts/{AID}-main.html" in out


@pytest.mark.parametrize("images", ["auto", "sixel"])
def test_plain_mode_prints_only_the_path(tmp_path, repo, drawn, with_series, wt, images):  # noqa: F811
    s, console, path = _session(tmp_path, color=False, tty=True, images=images, view=_view())
    _store(path)
    commands.dispatch(s, "/chart")
    raw = _raw(console)
    assert "\x1b" not in raw  # no Sixel, no OSC 8, no colour
    assert _lines(console) == [
        f"Interactive chart: runs/cli-charts/{AID}-main.html",
        f"Chart saved: runs/cli-charts/{AID}-main.png",
    ]


def test_colour_mode_link_has_the_file_uri(tmp_path, repo, drawn, with_series, no_wt):  # noqa: F811
    s, console, path = _session(tmp_path, color=True, tty=True, view=_view())
    _store(path)
    commands.dispatch(s, "/chart")
    raw = _raw(console)
    page = _png(repo).with_suffix(".html")
    uri = "file:///" + page.resolve().as_posix().lstrip("/")
    assert "\x1b]8;" in raw and uri in raw
    text = console.export_text()
    assert LINK in text and f"runs/cli-charts/{AID}-main.html" in text


def test_chart_writes_the_interactive_page_next_to_the_png(
    tmp_path,
    repo,  # noqa: F811
    drawn,
    with_series,
    no_wt,
):
    s, console, path = _session(tmp_path, color=True, tty=True, view=_view(cards=CARDS))
    _store(path)
    commands.dispatch(s, "/chart")
    html = _png(repo).with_suffix(".html").read_text(encoding="utf-8")
    assert "BistCharts.draw(" in html and SERIES["title"] in html
    commands.dispatch(s, "/chart 1")
    card = _png(repo, f"{AID}-1.png").with_suffix(".html")
    assert card.exists() and "BistCharts.draw(" in card.read_text(encoding="utf-8")


def test_plain_mode_names_the_interactive_page(tmp_path, repo, drawn, with_series):  # noqa: F811
    s, console, path = _session(tmp_path, view=_view())
    _store(path)
    commands.dispatch(s, "/chart")
    lines = _lines(console)
    assert f"Interactive chart: runs/cli-charts/{AID}-main.html" in lines
    assert lines[-1] == f"Chart saved: runs/cli-charts/{AID}-main.png"


def test_page_failure_falls_back_to_the_png_link(
    tmp_path,
    repo,  # noqa: F811
    drawn,
    with_series,
    no_wt,
    monkeypatch,
):
    from bist_harness.cli import page

    def broken(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(page, "write_page", broken)
    s, console, path = _session(tmp_path, color=True, tty=True, view=_view())
    _store(path)
    commands.dispatch(s, "/chart")
    text = console.export_text()
    assert PNG_LINK in text and LINK not in text and "Traceback" not in text
    assert not _png(repo).with_suffix(".html").exists()


def test_redraw_removes_a_stale_page_first(tmp_path, repo, drawn, with_series, monkeypatch):  # noqa: F811
    from bist_harness.cli import page

    s, console, path = _session(tmp_path, view=_view())
    _store(path)
    commands.dispatch(s, "/chart")
    stale = _png(repo).with_suffix(".html")
    assert stale.exists()

    def broken(*a, **k):
        raise OSError("x")

    monkeypatch.setattr(page, "write_page", broken)
    commands.dispatch(s, "/chart")
    assert not stale.exists()  # never an older drawing's page under the current name


def test_sixel_width_follows_the_terminal(tmp_path, repo, drawn, with_series, wt):  # noqa: F811
    s, console, path = _session(tmp_path, color=True, tty=True, view=_view())
    _store(path)
    commands.dispatch(s, "/chart")
    assert '"1;1;1000;' in _raw(console)  # 100 columns x 10 px (sixel.clamp_width)


def test_sixel_is_no_wider_than_the_answer_panel(tmp_path, repo, drawn, with_series, wt):  # noqa: F811
    s, console, path = _session(tmp_path, color=True, tty=True, view=_view())
    console.width = 200
    _store(path)
    commands.dispatch(s, "/chart")
    assert f'"1;1;{render.READ_WIDTH * 10};' in _raw(console)


# --- what is drawn -------------------------------------------------------------------------------
def test_no_chart_for_this_analysis(tmp_path, repo, drawn, no_series):  # noqa: F811
    s, console, path = _session(tmp_path, view=_view(cards=_cards({"kind": "tiles"})))
    _store(path)
    commands.dispatch(s, "/chart")
    assert _lines(console) == ["No chart for this analysis."]
    assert drawn == []
    assert not (repo / "runs" / "cli-charts").exists()


def test_unstored_analysis_without_cards_has_no_chart(tmp_path, repo, drawn, with_series):  # noqa: F811
    s, console, _ = _session(tmp_path, view=_view())  # never stored: nothing to load
    commands.dispatch(s, "/chart")
    assert _lines(console) == ["No chart for this analysis."]


def test_no_analysis_yet(tmp_path, repo, drawn):  # noqa: F811
    s, console, _ = _session(tmp_path)
    for line in ("/chart", "/chart 1", "/chart list", "/chart open"):
        commands.dispatch(s, line)
    assert _lines(console) == ["No analysis yet. Ask a question first."] * 4


def test_card_chart_by_number(tmp_path, repo, drawn, no_series):  # noqa: F811
    s, console, path = _session(tmp_path, view=_view(cards=CARDS))
    _store(path)
    commands.dispatch(s, "/chart 3")
    kind, chart, png, snapshot = drawn[0]
    assert kind == "card" and chart["kind"] == "weekday_bars"
    assert png == _png(repo, f"{AID}-3.png") and png.exists()
    assert snapshot == "snap-1"  # the analysis's own snapshot
    assert _lines(console) == [
        f"Interactive chart: runs/cli-charts/{AID}-3.html",
        f"Chart saved: runs/cli-charts/{AID}-3.png",
    ]


def test_lonely_return_pair_is_not_numbered(tmp_path, repo, drawn, no_series):  # noqa: F811
    s, _, path = _session(tmp_path, view=_view(cards=CARDS))
    _store(path)
    commands.dispatch(s, "/chart 2")
    assert drawn[0][1]["title"] == "THYAO vs BIST 100"


def test_chart_number_out_of_range_is_one_line(tmp_path, repo, drawn, no_series):  # noqa: F811
    s, console, path = _session(tmp_path, view=_view(cards=CARDS))
    _store(path)
    commands.dispatch(s, "/chart 9")
    lines = _lines(console)
    assert len(lines) == 1 and "9" in lines[0] and "1, 2, 3" in lines[0]
    assert drawn == []


def test_chart_with_a_bad_argument_is_one_line(tmp_path, repo, drawn, no_series):  # noqa: F811
    s, console, path = _session(tmp_path, view=_view(cards=CARDS))
    _store(path)
    commands.dispatch(s, "/chart soon")
    lines = _lines(console)
    assert len(lines) == 1 and "/chart" in lines[0]
    assert drawn == []


def test_no_price_chart_but_evidence_charts(tmp_path, repo, drawn, no_series):  # noqa: F811
    s, console, path = _session(tmp_path, view=_view(cards=CARDS))
    _store(path)
    commands.dispatch(s, "/chart")
    lines = _lines(console)
    assert len(lines) == 1 and "/chart list" in lines[0]
    assert drawn == []


def test_chart_list(tmp_path, repo, drawn, with_series):  # noqa: F811
    s, console, path = _session(tmp_path, view=_view(cards=CARDS))
    _store(path)
    commands.dispatch(s, "/chart list")
    out = console.export_text()
    for word in (
        "price_series",
        "Close and averages",
        "sector_bars",
        "Sector relative strength",
        "return_pair",
        "THYAO vs BIST 100",
        "weekday_bars",
        "Weekday means",
    ):
        assert word in out
    assert "BIST 100 alone" not in out and "Key numbers" not in out
    assert drawn == []  # listing draws nothing


def test_chart_list_without_any_chart(tmp_path, repo, drawn, no_series):  # noqa: F811
    s, console, path = _session(tmp_path, view=_view())
    _store(path)
    commands.dispatch(s, "/chart list")
    assert _lines(console) == ["No chart for this analysis."]


def test_repeated_chart_overwrites_its_own_png(tmp_path, repo, drawn, with_series):  # noqa: F811
    s, _, path = _session(tmp_path, view=_view())
    _store(path)
    commands.dispatch(s, "/chart")
    drawn.colour["value"] = (20, 200, 20)
    commands.dispatch(s, "/chart")
    files = sorted(p.name for p in (repo / "runs" / "cli-charts").iterdir())
    assert files == [f"{AID}-main.html", f"{AID}-main.png"]
    with Image.open(_png(repo)) as img:
        assert img.convert("RGB").getpixel((5, 5)) == (20, 200, 20)
    assert sorted(p.name for p in (repo / "runs").iterdir()) == ["cli-charts"]


def test_unsafe_analysis_id_stays_in_the_chart_folder(tmp_path, repo, drawn, with_series):  # noqa: F811
    s, _, path = _session(tmp_path, view=_view(analysis_id="../x"))
    _store(path, "../x")
    commands.dispatch(s, "/chart")
    pngs = list((repo / "runs").rglob("*.png"))
    assert len(pngs) == 1 and pngs[0].parent == repo / "runs" / "cli-charts"


# --- /chart open ---------------------------------------------------------------------------------
@pytest.fixture
def opened(monkeypatch):
    seen: list[str] = []
    monkeypatch.setattr(os, "startfile", lambda target: seen.append(str(target)), raising=False)
    monkeypatch.setattr(webbrowser, "open", lambda uri: seen.append(uri) or True)
    return seen


def test_chart_open_opens_the_last_png(tmp_path, repo, drawn, with_series, opened):  # noqa: F811
    s, console, path = _session(tmp_path, view=_view(cards=CARDS))
    _store(path)
    commands.dispatch(s, "/chart open")  # nothing drawn yet: the main chart first
    assert len(opened) == 1
    assert opened[0].replace("\\", "/").endswith(f"runs/cli-charts/{AID}-main.html")
    commands.dispatch(s, "/chart 1")
    commands.dispatch(s, "/chart open")
    assert len(opened) == 2
    assert opened[1].replace("\\", "/").endswith(f"runs/cli-charts/{AID}-1.html")


def test_chart_open_draws_the_current_analysis_first(
    tmp_path,
    repo,  # noqa: F811
    drawn,
    with_series,
    opened,
):
    s, console, path = _session(tmp_path, view=_view())
    _store(path)
    _store(path, "AN-chart00002")
    commands.dispatch(s, "/chart")  # the first analysis's PNG
    s.last_view = _view(analysis_id="AN-chart00002")  # a newer analysis, nothing drawn yet
    commands.dispatch(s, "/chart open")
    assert len(opened) == 1
    assert opened[0].replace("\\", "/").endswith("runs/cli-charts/AN-chart00002-main.html")
    assert [c[0] for c in drawn] == ["main", "main"]
    assert "AN-chart00002-main.html" in _lines(console)[-1]


def test_chart_open_without_a_price_chart_is_one_line(
    tmp_path,
    repo,  # noqa: F811
    drawn,
    no_series,
    opened,
):
    s, console, path = _session(tmp_path, view=_view(cards=CARDS))
    _store(path)
    commands.dispatch(s, "/chart open")
    assert opened == [] and drawn == []
    lines = _lines(console)
    assert len(lines) == 1 and "/chart" in lines[0]


# --- review fixes: terminals, numbers, no matplotlib for counting, redraws -----------------------
def test_vscode_terminal_gets_the_link_not_sixel(
    tmp_path,
    repo,  # noqa: F811
    drawn,
    with_series,
    wt,
    monkeypatch,
):
    monkeypatch.setenv("TERM_PROGRAM", "vscode")  # WT_SESSION inherited by VS Code
    s, console, path = _session(tmp_path, color=True, tty=True, view=_view())
    _store(path)
    commands.dispatch(s, "/chart")
    raw = _raw(console)
    assert "\x1bP" not in raw and LINK in raw


@pytest.mark.parametrize("images", ["auto", "sixel"])
def test_legacy_windows_console_never_gets_sixel(
    tmp_path,
    repo,  # noqa: F811
    drawn,
    with_series,
    wt,
    images,
):
    s, console, path = _session(tmp_path, color=True, tty=True, images=images, view=_view())
    console.legacy_windows = True  # a classic conhost window: the DCS would print as text
    _store(path)
    commands.dispatch(s, "/chart")
    assert "\x1bP" not in _raw(console)


@pytest.mark.parametrize("word", ["²", "1" * 5000])
def test_chart_with_a_non_decimal_number_is_the_usage_line(
    tmp_path,
    repo,  # noqa: F811
    drawn,
    no_series,
    word,
):
    s, console, path = _session(tmp_path, view=_view(cards=CARDS))
    _store(path)
    commands.dispatch(s, f"/chart {word}")
    lines = _lines(console)
    assert len(lines) == 1 and lines[0].startswith("Usage: /chart")
    assert drawn == []


def test_counting_card_charts_does_not_import_matplotlib(tmp_path, monkeypatch):
    import sys

    import bist_harness.cli

    monkeypatch.delattr(bist_harness.cli, "charts")  # so "from cli import charts" really imports
    monkeypatch.setitem(sys.modules, "bist_harness.cli.charts", None)  # any import would fail
    monkeypatch.setitem(sys.modules, "matplotlib", None)
    assert [n for n, _ in commands.drawable_charts(_view(cards=CARDS))] == [1, 2, 3]


def test_drawable_kinds_match_the_drawing_module():
    assert commands.DRAWABLE_KINDS == cli_charts.DRAWABLE_KINDS


def test_page_source_matches_the_chart_source_line():
    assert commands.PAGE_SOURCE == cli_charts.SOURCE
    assert commands._page_source({"snapshot_id": "snap-1"}) == cli_charts.source_line("snap-1")
    assert commands._page_source(None) == cli_charts.source_line(None)


def test_failed_redraw_leaves_no_stale_png(tmp_path, repo, drawn, with_series, monkeypatch):  # noqa: F811
    s, console, path = _session(tmp_path, view=_view())
    _store(path)
    commands.dispatch(s, "/chart")
    assert _png(repo).exists()

    def broken(series, path):
        raise RuntimeError("drawing failed")

    monkeypatch.setattr(cli_charts, "main_png", broken)
    commands.dispatch(s, "/chart")
    assert not _png(repo).exists()
    assert _lines(console)[-1].startswith("/chart failed (RuntimeError")


# --- the chart after the answer ------------------------------------------------------------------
def _answer_view(cards, notices=(), answer=None, evidence=()):
    def build(a, *, today, review=None, data_until=None):
        return {
            "analysis_id": a.analysis_id,
            "question": a.question,
            "outcome": a.outcome,
            "outcome_tr": "Watch",
            "answer": answer or [[{"t": "THYAO rose over the period "}]],
            "code_line": "",
            "notices": list(notices),
            "steps": [
                {"n": n, "status": "done", "detail": ""} for n in range(1, len(labels.STEPS) + 1)
            ],
            "reviewable": True,
            "cards": cards,
            "evidence": list(evidence),
        }

    return build


def _asking(
    tmp_path,
    monkeypatch,
    cards,
    *,
    color=False,
    tty=False,
    images="auto",
    reader=None,
    notices=(),
    answer=None,
    evidence=(),
):
    path = tmp_path / "store.sqlite"

    def run(question, observer):
        a = session.Analysis(
            analysis_id=AID,
            question=question,
            created_at="t",
            model="m",
            snapshot_id="snap-1",
            adjustments_id="j",
        )
        a.outcome = "WATCH"
        conn = db.connect(path)
        try:
            session.save(a, conn)
        finally:
            conn.close()
        return a

    monkeypatch.setattr(jobs.view, "build_view", _answer_view(cards, notices, answer, evidence))
    console = _console(color=color, tty=tty)
    s = app.CliSession(
        console,
        runner=jobs.JobRunner(run, today=TODAY),
        models=_models(),
        today=TODAY,
        locked=False,
        store=lambda: db.connect(path),
        read_line=reader or _reader([]),
        read_key=_reader([]),
        images=images,
    )
    return s, console


ANSWER = "THYAO rose over the period"
FULL_ANSWER = f"Full answer: runs/cli-pages/{AID}.html"  # plain mode
OPEN_FULL = "↗ Open the full answer"  # colour mode, an OSC 8 link to the page


def test_main_chart_is_drawn_after_the_answer(tmp_path, monkeypatch, repo, drawn, with_series):  # noqa: F811
    s, console = _asking(tmp_path, monkeypatch, [])
    assert s.ask("How did THYAO do?") is not None
    out = console.export_text()
    assert out.splitlines()[-2:] == [
        f"Chart saved: runs/cli-charts/{AID}-main.png",
        FULL_ANSWER,  # the answer page's line follows the chart
    ]
    assert out.index(ANSWER) < out.index("Chart saved")  # the answer first
    assert [c[0] for c in drawn] == ["main"] and _png(repo).exists()
    assert with_series == [(AID, TODAY)]  # computed once
    assert app.CHART_HINT not in out
    assert s.last_chart == _png(repo)


NOTICE = "Tool warning: the statement source restates earlier periods."


def test_chart_sits_between_the_answer_and_its_notes(
    tmp_path,
    monkeypatch,
    repo,  # noqa: F811
    drawn,
    with_series,
):
    notices = [{"kind": "warning", "text": NOTICE}]
    s, console = _asking(tmp_path, monkeypatch, [], notices=notices)
    s.ask("How did THYAO do?")
    out = console.export_text()
    assert out.index(ANSWER) < out.index("Chart saved") < out.index(NOTICE)
    assert out.index("Chart saved") < out.index(f"{AID}  ·")  # the id closes the notes panel
    assert out.count(NOTICE) == 1


def test_inline_sixel_sits_between_the_answer_and_its_notes(
    tmp_path,
    monkeypatch,
    repo,  # noqa: F811
    drawn,
    with_series,
    wt,
):
    notices = [{"kind": "warning", "text": NOTICE}]
    s, console = _asking(tmp_path, monkeypatch, [], color=True, tty=True, notices=notices)
    s.ask("How did THYAO do?")
    raw = _raw(console)
    assert raw.index(ANSWER) < raw.index(SIXEL) < raw.index(LINK) < raw.index(NOTICE)
    # a blank line after the image: the link never lands on the image's last pixel rows
    assert SIXEL_END + "\n\n" in raw


def test_images_off_keeps_one_panel_and_the_hint_after_it(
    tmp_path,
    monkeypatch,
    repo,  # noqa: F811
    drawn,
    with_series,
):
    notices = [{"kind": "warning", "text": NOTICE}]
    s, console = _asking(tmp_path, monkeypatch, [], images="off", notices=notices)
    s.ask("How did THYAO do?")
    out = console.export_text()
    assert out.index(ANSWER) < out.index(NOTICE) < out.index(app.CHART_HINT)


def test_no_chart_keeps_one_panel(tmp_path, monkeypatch, repo, drawn, no_series):  # noqa: F811
    notices = [{"kind": "warning", "text": NOTICE}]
    s, console = _asking(tmp_path, monkeypatch, [], notices=notices)
    s.ask("How did THYAO do?")
    out = console.export_text()
    assert out.index(ANSWER) < out.index(NOTICE) < out.index(AID)
    assert "Notes" not in out


def test_auto_chart_in_windows_terminal_is_the_sixel_and_the_link(
    tmp_path,
    monkeypatch,
    repo,  # noqa: F811
    drawn,
    with_series,
    wt,
):
    s, console = _asking(tmp_path, monkeypatch, [], color=True, tty=True)
    s.ask("How did THYAO do?")
    raw = _raw(console)
    assert raw.count(SIXEL) == 1 and LINK in raw
    assert raw.index(ANSWER) < raw.index(SIXEL) < raw.index(LINK)


def test_auto_chart_with_images_link_has_no_sixel(
    tmp_path,
    monkeypatch,
    repo,  # noqa: F811
    drawn,
    with_series,
    wt,
):
    s, console = _asking(tmp_path, monkeypatch, [], color=True, tty=True, images="link")
    s.ask("How did THYAO do?")
    raw = _raw(console)
    assert "\x1bP" not in raw and LINK in raw


def test_auto_chart_with_images_sixel_forces_the_image(
    tmp_path,
    monkeypatch,
    repo,  # noqa: F811
    drawn,
    with_series,
    no_wt,
):
    s, console = _asking(tmp_path, monkeypatch, [], color=True, tty=False, images="sixel")
    s.ask("How did THYAO do?")
    assert SIXEL in _raw(console)


def test_images_off_draws_nothing_and_shows_the_hint(
    tmp_path,
    monkeypatch,
    repo,  # noqa: F811
    drawn,
    with_series,
):
    s, console = _asking(tmp_path, monkeypatch, [], images="off")
    s.ask("How did THYAO do?")
    assert _lines(console)[-1] == app.CHART_HINT == "/chart to see the chart"
    assert drawn == [] and not (repo / "runs" / "cli-charts").exists()
    commands.dispatch(s, "/chart")  # the manual command still works
    assert _lines(console)[-1] == f"Chart saved: runs/cli-charts/{AID}-main.png"


def test_card_charts_are_never_drawn_only_counted(
    tmp_path,
    monkeypatch,
    repo,  # noqa: F811
    drawn,
    with_series,
):
    s, console = _asking(tmp_path, monkeypatch, CARDS)
    s.ask("How did THYAO do?")
    lines = _lines(console)
    assert lines[-3:] == [
        f"Chart saved: runs/cli-charts/{AID}-main.png",
        "/chart list for 3 more charts",
        FULL_ANSWER,
    ]
    assert [c[0] for c in drawn] == ["main"]


def test_card_charts_without_a_price_chart_are_only_counted(
    tmp_path,
    monkeypatch,
    repo,  # noqa: F811
    drawn,
    no_series,
):
    s, console = _asking(tmp_path, monkeypatch, _cards({"kind": "sector_bars", "title": "S"}))
    s.ask("How did THYAO do?")
    assert _lines(console)[-1] == "/chart list for 1 chart"
    assert drawn == []


def test_no_chart_and_no_hint_without_a_chart(tmp_path, monkeypatch, repo, drawn, no_series):  # noqa: F811
    s, console = _asking(tmp_path, monkeypatch, _cards({"kind": "tiles"}))
    s.ask("How did THYAO do?")
    out = console.export_text()
    assert app.CHART_HINT not in out and "Chart saved" not in out and "/chart" not in out
    assert drawn == []


@pytest.mark.parametrize("where", ["series", "drawing"])
def test_auto_chart_failure_is_one_line_after_the_answer(
    tmp_path,
    monkeypatch,
    repo,  # noqa: F811
    drawn,
    with_series,
    where,
):
    def boom(*args, **kwargs):
        raise RuntimeError("no prices")

    target = (ui_series, "build_series") if where == "series" else (cli_charts, "main_png")
    monkeypatch.setattr(*target, boom)
    s, console = _asking(tmp_path, monkeypatch, [])
    view = s.ask("How did THYAO do?")
    out = console.export_text()
    assert view is not None and ANSWER in out
    assert "Traceback" not in out
    lines = [line for line in out.splitlines() if line.strip()]
    failed = "The chart could not be drawn (RuntimeError: no prices)"
    # no series: the page line right after the answer panel; a failed drawing: after the chart
    expected = [FULL_ANSWER, failed] if where == "series" else [failed, FULL_ANSWER]
    assert lines[-2:] == expected
    assert out.index(ANSWER) < out.index("could not be drawn")
    assert s.history[-1]["analysis_id"] == AID  # the answer is recorded all the same


def test_auto_chart_interrupted_is_one_line(tmp_path, monkeypatch, repo, drawn, with_series):  # noqa: F811
    def interrupted(series, path):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli_charts, "main_png", interrupted)
    s, console = _asking(tmp_path, monkeypatch, [])
    assert s.ask("How did THYAO do?") is not None
    assert _lines(console)[-2:] == ["Chart skipped.", FULL_ANSWER]


def test_no_chart_and_no_hint_when_charts_are_off(tmp_path, monkeypatch, repo, drawn, with_series):  # noqa: F811
    s, console = _asking(tmp_path, monkeypatch, CARDS)
    assert s.ask("How did THYAO do?", charts=False) is not None
    out = console.export_text()
    assert "/chart" not in out and "Chart saved" not in out
    assert drawn == [] and with_series == []


def test_ask_mode_draws_no_chart(offline_main):  # noqa: F811
    seen = []
    real = app.CliSession.ask

    def record(self, question, **kwargs):
        seen.append(kwargs)
        return real(self, question, **kwargs)

    offline_main.setattr(app.CliSession, "ask", record)
    assert cli_main.main(["--ask", "How did THYAO do in 2024?", "--no-color"]) == 0
    assert seen == [{"charts": False}]


def test_review_prompt_comes_after_the_chart(tmp_path, monkeypatch, repo, drawn, with_series):  # noqa: F811
    s, console = _asking(tmp_path, monkeypatch, [], reader=_reader(["How did THYAO do?"]))
    seen = []

    def key(prompt, keys):
        seen.append(console.export_text(clear=False))
        return "s"

    s.read_key = key
    assert s.run() == 0
    assert len(seen) == 1 and "Chart saved: runs/cli-charts/" in seen[0]


# --- the answer page: badge links, the full-answer line, /evidence -------------------------------
OSC8 = chr(27) + "]8;"
LINKED_ANSWER = [
    [
        {"t": "THYAO rose over the period "},
        {"e": "E1", "committed": True, "card_id": "card-r1"},
        {"t": " while the index "},
        {"e": "E2", "committed": False, "card_id": None},
    ]
]
LINKED_EVIDENCE = [
    {"label": "E1", "committed": True, "tool": "", "sentence": "S one", "card_id": "card-r1"},
    {"label": "E2", "committed": False, "tool": "", "sentence": "S two", "card_id": None},
]
LINKED_CARDS = [{"card_id": "card-r1", "chart": None, "labels": ["E1"]}]


def _pages(repo):  # noqa: F811
    return repo / "runs" / "cli-pages"


def _linked(tmp_path, monkeypatch, **kw):
    return _asking(
        tmp_path,
        monkeypatch,
        LINKED_CARDS,
        answer=LINKED_ANSWER,
        evidence=LINKED_EVIDENCE,
        **kw,
    )


def test_colour_answer_links_badges_and_the_full_answer(
    tmp_path,
    monkeypatch,
    repo,  # noqa: F811
    drawn,
    no_series,
):
    s, console = _linked(tmp_path, monkeypatch, color=True, tty=True)
    assert s.ask("How did THYAO do?") is not None
    page = _pages(repo) / f"{AID}.html"
    redirect = _pages(repo) / f"{AID}.card-r1.html"
    assert page.exists() and redirect.exists()
    raw = _raw(console)
    card_uri, page_uri = redirect.resolve().as_uri(), page.resolve().as_uri()
    assert raw.count(card_uri) == 1  # [E1] only: [E2] has no card
    assert raw.index(card_uri) < raw.index("[E1]") < raw.index("[E2]")
    assert page_uri in raw and raw.index("[E2]") < raw.index(page_uri) < raw.index(OPEN_FULL)
    text = console.export_text()  # right after the answer panel when nothing else follows
    assert text.splitlines()[-1] == f"{OPEN_FULL} (2 evidence · 1 card)  runs/cli-pages/{AID}.html"
    assert "Full answer:" not in text


def test_full_answer_link_sits_after_the_chart_and_before_the_notes(
    tmp_path,
    monkeypatch,
    repo,  # noqa: F811
    drawn,
    with_series,
    no_wt,
):
    notices = [{"kind": "warning", "text": NOTICE}]
    s, console = _linked(tmp_path, monkeypatch, color=True, tty=True, notices=notices)
    s.ask("How did THYAO do?")
    raw = _raw(console)
    assert raw.index(ANSWER) < raw.index(LINK) < raw.index(OPEN_FULL) < raw.index(NOTICE)


def test_full_answer_line_follows_the_one_panel_when_no_chart_is_drawn(
    tmp_path,
    monkeypatch,
    repo,  # noqa: F811
    drawn,
    no_series,
):
    notices = [{"kind": "warning", "text": NOTICE}]
    s, console = _linked(tmp_path, monkeypatch, notices=notices)
    s.ask("How did THYAO do?")
    out = console.export_text()
    assert out.index(ANSWER) < out.index(NOTICE) < out.index(FULL_ANSWER)
    assert out.splitlines()[-1] == FULL_ANSWER


def test_images_off_puts_the_page_line_right_after_the_answer(
    tmp_path,
    monkeypatch,
    repo,  # noqa: F811
    drawn,
    with_series,
):
    s, console = _linked(tmp_path, monkeypatch, images="off")
    s.ask("How did THYAO do?")
    assert _lines(console)[-2:] == [FULL_ANSWER, app.CHART_HINT]


def test_plain_mode_prints_the_path_and_no_escape_codes(
    tmp_path,
    monkeypatch,
    repo,  # noqa: F811
    drawn,
    with_series,
):
    s, console = _linked(tmp_path, monkeypatch, tty=True)
    s.ask("How did THYAO do?")
    raw = _raw(console)
    assert chr(27) not in raw
    assert FULL_ANSWER in console.export_text()
    assert (_pages(repo) / f"{AID}.html").exists()


@pytest.mark.parametrize("color", [True, False])
def test_page_write_failure_is_one_muted_line_and_no_link(
    tmp_path,
    monkeypatch,
    repo,  # noqa: F811
    drawn,
    with_series,
    no_wt,
    color,
):
    from bist_harness.cli import answer_page

    def broken(view, series, out_dir, *, source):
        raise OSError("disk full")

    monkeypatch.setattr(answer_page, "write", broken)
    s, console = _linked(tmp_path, monkeypatch, color=color, tty=color)
    assert s.ask("How did THYAO do?") is not None
    raw, out = _raw(console), console.export_text()
    assert "The answer page could not be written (OSError: disk full)" in out
    assert out.count("could not be written") == 1
    assert "Full answer" not in out and OPEN_FULL not in out
    assert "cli-pages" not in raw  # no badge link either
    assert ANSWER in out and _png(repo).exists()  # the answer and the chart are unaffected
    assert "Traceback" not in out


def test_failing_card_links_never_block_the_answer(
    tmp_path,
    monkeypatch,
    repo,  # noqa: F811
    drawn,
    with_series,
    no_wt,
):
    def broken(session, view, page):
        raise RuntimeError("links failed")

    monkeypatch.setattr(commands, "card_links", broken)
    s, console = _linked(tmp_path, monkeypatch, color=True, tty=True)
    assert s.ask("How did THYAO do?") is not None
    raw, out = _raw(console), console.export_text()
    assert ANSWER in out and "[E1]" in out and _png(repo).exists()
    assert out.count("The answer page could not be written (RuntimeError: links failed)") == 1
    assert OPEN_FULL not in out and "cli-pages" not in raw  # no badge link, no page link
    assert "Traceback" not in out


@pytest.mark.parametrize("color", [True, False])
def test_page_write_interrupted_is_one_skipped_line(
    tmp_path,
    monkeypatch,
    repo,  # noqa: F811
    drawn,
    with_series,
    no_wt,
    color,
):
    from bist_harness.cli import answer_page

    def interrupted(view, series, out_dir, *, source):
        raise KeyboardInterrupt

    monkeypatch.setattr(answer_page, "write", interrupted)
    s, console = _linked(tmp_path, monkeypatch, color=color, tty=color)
    assert s.ask("How did THYAO do?") is not None
    raw, out = _raw(console), console.export_text()
    assert ANSWER in out and _png(repo).exists()
    assert out.count(app.PAGE_SKIPPED) == 1 and app.PAGE_SKIPPED == "Answer page skipped."
    assert "could not be written" not in out and "KeyboardInterrupt" not in out
    assert OPEN_FULL not in out and "Full answer" not in out and "cli-pages" not in raw


def test_no_analysis_id_writes_no_page_and_prints_no_line(
    tmp_path,
    monkeypatch,
    repo,  # noqa: F811
    drawn,
    no_series,
):
    s, console = _linked(tmp_path, monkeypatch, color=True, tty=True)
    build = jobs.view.build_view

    def without_id(a, **kw):
        view = build(a, **kw)
        view["analysis_id"] = None
        return view

    monkeypatch.setattr(jobs.view, "build_view", without_id)
    assert s.ask("How did THYAO do?") is not None
    out = console.export_text()
    assert OPEN_FULL not in out and "could not be written" not in out
    assert OSC8 not in _raw(console)
    assert not _pages(repo).exists()


@pytest.mark.parametrize("color", [True, False])
def test_answer_without_charts_follows_the_same_rule(
    tmp_path,
    monkeypatch,
    repo,  # noqa: F811
    drawn,
    with_series,
    color,
):
    s, console = _linked(tmp_path, monkeypatch, color=color, tty=color)
    assert s.ask("How did THYAO do?", charts=False) is not None  # as ``bist --ask`` does
    raw = _raw(console)
    if color:
        assert (_pages(repo) / f"{AID}.html").resolve().as_uri() in raw
        assert _lines(console)[-1].startswith(OPEN_FULL)
    else:
        assert chr(27) not in raw and _lines(console)[-1] == FULL_ANSWER
    assert with_series == []  # no chart, no series looked up for the page


def test_evidence_labels_link_to_the_cards_in_colour(
    tmp_path,
    monkeypatch,
    repo,  # noqa: F811
    drawn,
    no_series,
):
    s, console = _linked(tmp_path, monkeypatch, color=True, tty=True)
    s.ask("How did THYAO do?")
    console.file.seek(0)
    console.file.truncate()
    commands.dispatch(s, "/evidence")
    raw = _raw(console)
    card_uri = (_pages(repo) / f"{AID}.card-r1.html").resolve().as_uri()
    assert raw.count(card_uri) == 1
    assert raw.index(card_uri) < raw.index("[E1]") < raw.index("[E2]")


def test_evidence_in_plain_mode_has_no_links(
    tmp_path,
    monkeypatch,
    repo,  # noqa: F811
    drawn,
    no_series,
):
    s, console = _linked(tmp_path, monkeypatch)
    s.ask("How did THYAO do?")
    commands.dispatch(s, "/evidence")
    assert chr(27) not in _raw(console)


# --- completion ----------------------------------------------------------------------------------
def _complete(completer, text: str) -> list[str]:
    return [c.text for c in completer.get_completions(Document(text), CompleteEvent())]


def test_completer_offers_list_open_and_numbers(tmp_path):
    s, _, _ = _session(tmp_path, view=_view(cards=CARDS))
    c = commands.BistCompleter(s)
    assert _complete(c, "/chart ") == ["list", "open", "1", "2", "3"]
    assert _complete(c, "/chart l") == ["list"]
    assert _complete(c, "/chart 2") == ["2"]
    assert _complete(c, "/chart list ") == []
    assert "/chart" in _complete(c, "/ch")
    s.last_view = None
    assert _complete(c, "/chart ") == ["list", "open"]


# --- --images ------------------------------------------------------------------------------------
def test_images_option_reaches_the_session(offline_main, capsys):  # noqa: F811
    made = []
    real = cli_main.CliSession

    def record(*args, **kwargs):
        made.append(kwargs.get("images"))
        return real(*args, **kwargs)

    offline_main.setattr(cli_main, "CliSession", record)
    assert (
        cli_main.main(["--ask", "How did THYAO do in 2024?", "--no-color", "--images", "off"]) == 0
    )
    assert cli_main.main(["--ask", "How did THYAO do in 2024?", "--no-color"]) == 0
    assert made == ["off", "auto"]


def test_images_option_rejects_other_values(capsys):
    with pytest.raises(SystemExit) as exc:
        cli_main.main(["--images", "kitty", "--ask", "q"])
    assert exc.value.code == 2


# --- end to end and addresses --------------------------------------------------------------------
def test_real_main_chart_end_to_end(tmp_path, repo, wt):  # noqa: F811
    args = {"ticker": "THYAO", "start": "2024-01-02", "end": "2024-12-31"}
    a = series_analysis("PRICE_SUMMARY", [("get_stock_history", args, {**args, "result_id": "r"})])
    s, console, path = _session(
        tmp_path, color=True, tty=True, view=_view(analysis_id=a.analysis_id)
    )
    s.today = SERIES_TODAY
    conn = db.connect(path)
    try:
        session.save(a, conn)
    finally:
        conn.close()
    commands.dispatch(s, "/chart")
    png = _png(repo, f"{a.analysis_id}-main.png")
    assert png.exists() and png.stat().st_size > 10_000
    raw = _raw(console)
    assert SIXEL in raw and LINK in raw
    assert TAILNET not in raw and not IPV4.search(console.export_text())
