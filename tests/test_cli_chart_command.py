"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

``/chart`` in the terminal session: the PNG under ``runs/cli-charts``, the Sixel image only in
a Windows Terminal session (or when forced), the click-to-expand link in colour mode and the
plain path when piped or ``--no-color``; the hint under the answer; completion; ``--images``.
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
from bist_harness.cli import app, commands, theme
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
LINK = "↗ Click to expand (full-size PNG)"
SIXEL = "\x1bPq"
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
    assert f"runs/cli-charts/{AID}-main.png" in console.export_text()


@pytest.mark.parametrize("images", ["auto", "sixel"])
def test_plain_mode_prints_only_the_path(tmp_path, repo, drawn, with_series, wt, images):  # noqa: F811
    s, console, path = _session(tmp_path, color=False, tty=True, images=images, view=_view())
    _store(path)
    commands.dispatch(s, "/chart")
    raw = _raw(console)
    assert "\x1b" not in raw  # no Sixel, no OSC 8, no colour
    assert _lines(console) == [f"Chart saved: runs/cli-charts/{AID}-main.png"]


def test_colour_mode_link_has_the_file_uri(tmp_path, repo, drawn, with_series, no_wt):  # noqa: F811
    s, console, path = _session(tmp_path, color=True, tty=True, view=_view())
    _store(path)
    commands.dispatch(s, "/chart")
    raw = _raw(console)
    uri = "file:///" + _png(repo).resolve().as_posix().lstrip("/")
    assert "\x1b]8;" in raw and uri in raw
    text = console.export_text()
    assert LINK in text and f"runs/cli-charts/{AID}-main.png" in text


def test_sixel_width_follows_the_terminal(tmp_path, repo, drawn, with_series, wt):  # noqa: F811
    s, console, path = _session(tmp_path, color=True, tty=True, view=_view())
    _store(path)
    commands.dispatch(s, "/chart")
    assert '"1;1;1000;' in _raw(console)  # 100 columns x 10 px (sixel.clamp_width)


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
    assert _lines(console) == [f"Chart saved: runs/cli-charts/{AID}-3.png"]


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
    assert files == [f"{AID}-main.png"]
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
    commands.dispatch(s, "/chart open")
    assert opened == []
    assert "/chart" in _lines(console)[-1]  # nothing drawn yet: says how
    commands.dispatch(s, "/chart")
    commands.dispatch(s, "/chart 1")
    commands.dispatch(s, "/chart open")
    assert len(opened) == 1
    assert opened[0].replace("\\", "/").endswith(f"runs/cli-charts/{AID}-1.png")


# --- the hint under the answer -------------------------------------------------------------------
def _answer_view(cards):
    def build(a, *, today, review=None, data_until=None):
        return {
            "analysis_id": a.analysis_id,
            "question": a.question,
            "outcome": a.outcome,
            "outcome_tr": "Watch",
            "answer": [[{"t": "THYAO rose over the period "}]],
            "code_line": "",
            "notices": [],
            "steps": [
                {"n": n, "status": "done", "detail": ""} for n in range(1, len(labels.STEPS) + 1)
            ],
            "reviewable": True,
            "cards": cards,
        }

    return build


def _asking(tmp_path, monkeypatch, cards):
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

    monkeypatch.setattr(jobs.view, "build_view", _answer_view(cards))
    console = _console(color=False, tty=False)
    s = app.CliSession(
        console,
        runner=jobs.JobRunner(run, today=TODAY),
        models=_models(),
        today=TODAY,
        locked=False,
        store=lambda: db.connect(path),
        read_line=_reader([]),
        read_key=_reader([]),
    )
    return s, console


def test_hint_when_a_card_chart_exists(tmp_path, monkeypatch, no_series):
    s, console = _asking(tmp_path, monkeypatch, CARDS)
    assert s.ask("How did THYAO do?") is not None
    lines = _lines(console)
    assert lines[-1] == app.CHART_HINT == "/chart to see the chart"


def test_hint_when_the_price_chart_exists(tmp_path, monkeypatch, with_series):
    s, console = _asking(tmp_path, monkeypatch, [])
    s.ask("How did THYAO do?")
    assert _lines(console)[-1] == app.CHART_HINT
    assert with_series == [(AID, TODAY)]  # computed once


def test_no_hint_without_a_chart(tmp_path, monkeypatch, no_series):
    s, console = _asking(tmp_path, monkeypatch, _cards({"kind": "tiles"}))
    s.ask("How did THYAO do?")
    assert app.CHART_HINT not in console.export_text()


def test_hint_failure_is_silent(tmp_path, monkeypatch):
    def boom(analysis, *, today):
        raise RuntimeError("no prices")

    monkeypatch.setattr(ui_series, "build_series", boom)
    s, console = _asking(tmp_path, monkeypatch, [])
    view = s.ask("How did THYAO do?")
    out = console.export_text()
    assert view is not None and "THYAO rose over the period" in out
    assert app.CHART_HINT not in out and "Traceback" not in out and "no prices" not in out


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
