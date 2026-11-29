"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Chart PNGs for the terminal CLI: the charts the web UI draws, rendered with matplotlib.

Input is display data only: the main chart is the ``ui.series.build_series`` payload, the card
charts are the ``chart`` dicts that ``ui.charts.chart_for`` puts on each evidence card. This
module draws them and computes no financial number of its own; labels are the dict's numbers
formatted with ``ui.labels.number_text`` (the analysis language's number format), positions on
the canvas are geometry. Visual semantics follow ``ui/static/charts.js`` and ``charts.css``:
the close line navy, Bollinger bands petrol with a soft fill, averages gold dashed, the index
grey; reversal markers gold, disclosure markers petrol with a drop line; the RSI strip with
its 30 and 70 lines; bars green/red by sign with the subject in petrol.

Every figure is a ``matplotlib.figure.Figure`` on its own ``FigureCanvasAgg``: no pyplot, no
global backend switch; font settings live in an ``rc_context`` that is undone after saving.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import matplotlib
import numpy as np
from matplotlib import dates as mdates
from matplotlib import font_manager, patheffects
from matplotlib.axes import Axes
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import FancyBboxPatch, Patch
from matplotlib.ticker import FuncFormatter, MaxNLocator

from bist_harness.cli.theme import GOLD, IVORY, NAVY
from bist_harness.ui.labels import NO_DATA, number_text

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

WIDTH_IN = 9.0
HEIGHT_IN = 4.5
HEIGHT_RSI_IN = 6.0
DPI = 120

SOURCE = "Display data from the analysis's own tool calls"
_PROVENANCE_PREFIX = "Data: price snapshot "

# the web chart palette (ui/static/charts.css --chart-*); navy, gold and ivory from cli/theme.py
INK = NAVY
INK_SOFT = "#56636F"
SURFACE = "#FFFFFF"
PETROL = "#2B6F77"
PETROL_TINT = "#E4EFF0"
GREEN = "#2E8B57"
RED = "#C24E4E"
GREY = "#6C7A89"
GRID = "#E3E0DA"
GOLD_INK = "#7A5A17"  # app.css --gold-ink: warning text on a light ground

_LINE_STYLES: dict[str, dict[str, Any]] = {
    "price": {"color": INK, "linewidth": 1.8, "zorder": 5},
    "band": {"color": PETROL, "linewidth": 0.9, "zorder": 3},
    "mid": {"color": GOLD, "linewidth": 1.4, "dashes": (5, 3), "zorder": 4},
    "ref": {"color": GREY, "linewidth": 1.4, "zorder": 4},
}
_TONES: dict[str, tuple[str, float]] = {
    "subject": (PETROL, 1.0),
    "pos": (GREEN, 0.72),
    "neg": (RED, 0.72),
    "grey": (GREY, 0.6),
}
HALO = [patheffects.withStroke(linewidth=3, foreground=SURFACE)]  # labels over lines stay legible
SUBJECT_HALO = [patheffects.withStroke(linewidth=3, foreground=PETROL_TINT)]  # on the subject band
_MAX_NAME = 16
_MAX_TITLE = 90
_ANNOTATE_EVENTS_UP_TO = 8


def _font() -> str:
    names = {f.name for f in font_manager.fontManager.ttflist}
    for name in ("Segoe UI", "DejaVu Sans"):
        if name in names:
            return name
    return "sans-serif"


_RC = {
    "font.family": _font(),
    "font.size": 9,
    "axes.unicode_minus": False,  # ASCII minus, like the web labels
}


# --- small helpers -----------------------------------------------------------------------------
def source_line(snapshot_id: str | None) -> str:
    """The line under every chart; the snapshot part only when it is known."""
    return f"{SOURCE} · snapshot {snapshot_id}" if snapshot_id else SOURCE


def _is_num(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def _floats(values: Iterable[Any], n: int) -> np.ndarray:
    out = np.full(n, np.nan)
    for i, value in enumerate(list(values or [])[:n]):
        if _is_num(value):
            out[i] = float(value)
    return out


def _clip(text: Any, limit: int) -> str:
    text = str(text if text is not None else NO_DATA)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _pct(value: Any, lang: str, *, signed: bool = False) -> str:
    return number_text(
        value if _is_num(value) else None, 2, percent=True, signed=signed, language=lang
    )


def _digits(ticks: Iterable[float]) -> int:
    """The fewest decimals (up to 3) that print every tick exactly."""
    ticks = [float(t) for t in ticks]
    for digits in range(3):
        if all(abs(round(t, digits) - t) < 1e-9 for t in ticks):
            return digits
    return 3


def _style_axes(ax: Axes, *, grid_axis: str | None) -> None:
    for side in ("top", "right", "left", "bottom"):
        ax.spines[side].set_visible(False)
    ax.tick_params(length=0, labelcolor=INK_SOFT, labelsize=8.5, pad=5)
    if grid_axis:
        ax.grid(axis=grid_axis, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.set_facecolor(SURFACE)


def _no_data(ax: Axes, text: str = "No data to draw") -> None:
    ax.text(
        0.5,
        0.5,
        text,
        transform=ax.transAxes,
        ha="center",
        va="center",
        color=INK_SOFT,
        fontsize=10,
    )
    ax.set_xticks([])
    ax.set_yticks([])


# --- the frame: title, legend, notes, tiles and source around the plot -------------------------
class _Frame:
    """One figure laid out in inches: header on top, footer and tiles at the bottom."""

    PAD_X = 0.32  # left/right page margin

    def __init__(self, title: str, subtitle: str | None, *, height: float = HEIGHT_IN):
        self.fig = Figure(figsize=(WIDTH_IN, height), dpi=DPI, facecolor=SURFACE)
        FigureCanvasAgg(self.fig)
        self.height = height
        self.title = _clip(title, _MAX_TITLE)
        self.subtitle = subtitle
        self.handles: list[Any] = []
        self.notes: list[str] = []
        self.tiles: list[tuple[str, str]] = []
        self.source = SOURCE

    # vertical budget (inches) -------------------------------------------------------------
    def _legend_rows(self) -> int:
        if not self.handles:
            return 0
        width = sum(0.6 + 0.058 * len(h.get_label()) for h in self.handles)
        return 1 if width <= WIDTH_IN - 2 * self.PAD_X else 2

    def header_in(self) -> float:
        base = 0.62 + (0.24 if self.subtitle else 0)
        rows = self._legend_rows()
        return base + 0.24 * rows + (0.08 if rows else 0.18)

    def footer_in(self) -> float:
        return 0.34 + 0.2 * len(self.notes)

    def tiles_in(self) -> float:
        return 1.04 if self.tiles else 0.0

    def plot_box(self, *, left: float, right: float = 0.4, below: float = 0.42):
        """(left, bottom, width, height) in figure fractions for the plot area, in inches."""
        bottom = self.footer_in() + self.tiles_in() + below
        top = self.height - self.header_in()
        return (
            left / WIDTH_IN,
            bottom / self.height,
            (WIDTH_IN - left - right) / WIDTH_IN,
            max(top - bottom, 0.4) / self.height,
        )

    def _y(self, from_top: float) -> float:
        return 1 - from_top / self.height

    # drawing ---------------------------------------------------------------------------------
    def _draw_header(self) -> None:
        x = self.PAD_X / WIDTH_IN
        self.fig.text(
            x,
            self._y(0.24),
            self.title,
            ha="left",
            va="top",
            fontsize=13,
            fontweight="bold",
            color=INK,
        )
        y = 0.62
        if self.subtitle:
            self.fig.text(
                x,
                self._y(0.56),
                _clip(self.subtitle, 130),
                ha="left",
                va="top",
                fontsize=9.5,
                color=INK_SOFT,
            )
            y += 0.24
        if self.handles:
            rows = self._legend_rows()
            ncol = len(self.handles) if rows == 1 else math.ceil(len(self.handles) / 2)
            self.fig.legend(
                handles=self.handles,
                loc="upper left",
                bbox_to_anchor=(x - 0.006, self._y(y - 0.06)),
                ncol=ncol,
                frameon=False,
                fontsize=8.5,
                labelcolor=INK,
                handlelength=2.2,
                handletextpad=0.6,
                columnspacing=1.6,
                borderaxespad=0,
                borderpad=0,
            )

    def _draw_tiles(self) -> None:
        if not self.tiles:
            return
        n = len(self.tiles)
        gap = 0.14
        span = WIDTH_IN - 2 * self.PAD_X
        width = (span - gap * (n - 1)) / n
        bottom = self.footer_in() + 0.08
        height = 0.84
        for i, (label, value) in enumerate(self.tiles):
            left = self.PAD_X + i * (width + gap)
            box = FancyBboxPatch(
                (left / WIDTH_IN, bottom / self.height),
                width / WIDTH_IN,
                height / self.height,
                boxstyle="round,pad=0,rounding_size=0.006",
                transform=self.fig.transFigure,
                facecolor=IVORY,
                edgecolor=GRID,
                linewidth=0.8,
            )
            self.fig.add_artist(box)
            tx = (left + 0.14) / WIDTH_IN
            self.fig.text(
                tx,
                (bottom + height - 0.15) / self.height,
                _clip(label, 34),
                ha="left",
                va="top",
                fontsize=8.5,
                color=INK_SOFT,
            )
            self.fig.text(
                tx,
                (bottom + 0.13) / self.height,
                _clip(value, 24),
                ha="left",
                va="bottom",
                fontsize=18,
                fontweight="bold",
                color=INK,
            )

    def _draw_footer(self) -> None:
        x = self.PAD_X / WIDTH_IN
        for i, note in enumerate(reversed(self.notes)):
            self.fig.text(
                x,
                (0.34 + 0.2 * i) / self.height,
                _clip(note, 150),
                ha="left",
                va="bottom",
                fontsize=8.5,
                color=GOLD_INK,
            )
        self.fig.add_artist(
            Line2D(
                [x, 1 - x],
                [0.3 / self.height] * 2,
                transform=self.fig.transFigure,
                color=GRID,
                linewidth=0.8,
            )
        )
        self.fig.text(
            x, 0.12 / self.height, self.source, ha="left", va="bottom", fontsize=8, color=INK_SOFT
        )

    def save(self, path: Path) -> Path:
        self._draw_header()
        self._draw_tiles()
        self._draw_footer()
        path = Path(path)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.fig.savefig(path, dpi=DPI, facecolor=SURFACE, format="png")
        finally:
            self.fig.clear()  # drop every artist now; nothing keeps the figure afterwards
            self.handles = []
        return path


# --- the main (price series) chart -------------------------------------------------------------
def _snapshot_of(series: dict) -> str | None:
    text = series.get("provenance")
    if isinstance(text, str) and text.startswith(_PROVENANCE_PREFIX):
        return text[len(_PROVENANCE_PREFIX) :].strip() or None
    return None


def _dates(values: Iterable[Any]) -> np.ndarray | None:
    try:
        return np.array([np.datetime64(str(d)[:10], "D") for d in values or []])
    except ValueError:
        return None


def _value_axis(ax: Axes, lang: str, *, percent: bool = False, axis: str = "y") -> None:
    lo, hi = ax.get_ylim() if axis == "y" else ax.get_xlim()
    locator = MaxNLocator(nbins=6, steps=[1, 2, 2.5, 5, 10])
    ticks = locator.tick_values(min(lo, hi), max(lo, hi))
    digits = _digits(ticks)
    fmt = FuncFormatter(lambda v, _pos: number_text(v, digits, percent=percent, language=lang))
    target = ax.yaxis if axis == "y" else ax.xaxis
    target.set_major_locator(locator)
    target.set_major_formatter(fmt)


def _line(ax: Axes, x: np.ndarray, values: np.ndarray, **style: Any) -> Line2D:
    """A line that breaks at gaps; a point with no finite neighbour is drawn as a dot."""
    (artist,) = ax.plot(x, values, solid_capstyle="round", solid_joinstyle="round", **style)
    finite = np.isfinite(values)
    before = np.concatenate(([False], finite[:-1]))
    after = np.concatenate((finite[1:], [False]))
    alone = finite & ~before & ~after
    if alone.any():
        ax.plot(
            x[alone],
            values[alone],
            linestyle="none",
            marker="o",
            markersize=max(3.0, style.get("linewidth", 1.0) * 2.2),
            color=style.get("color"),
            zorder=style.get("zorder", 3),
        )
    return artist


def _plot_series(ax: Axes, x: np.ndarray, series: dict, n: int) -> list[Any]:
    handles: list[Any] = []
    lines = [ln for ln in series.get("lines") or [] if isinstance(ln, dict)]
    by_key = {ln.get("key"): _floats(ln.get("values"), n) for ln in lines}
    upper, lower = by_key.get("bb_upper"), by_key.get("bb_lower")
    if upper is not None and lower is not None:
        both = np.isfinite(upper) & np.isfinite(lower)
        if both.sum() > 1:
            ax.fill_between(
                x, lower, upper, where=both, color=PETROL_TINT, alpha=0.8, linewidth=0, zorder=1
            )
    for line in lines:
        values = by_key[line.get("key")]
        style = dict(_LINE_STYLES.get(line.get("style"), _LINE_STYLES["band"]))
        artist = _line(ax, x, values, **style)
        artist.set_label(_clip(line.get("label") or line.get("key") or "", 40))
        handles.append(artist)
    if series.get("variant") == "sector_index":
        ax.axhline(100, color=GREY, linewidth=1, dashes=(4, 3), alpha=0.7, zorder=2)
    return handles


def _plot_markers(ax: Axes, markers: list[dict]) -> list[Any]:
    events = [m for m in markers if m.get("kind") != "disclosure"]
    handles: list[Any] = []
    kinds: dict[str, str] = {}
    for marker in markers:
        day = _dates([marker.get("date")])
        if day is None or not len(day) or not _is_num(marker.get("value")):
            continue
        x, y = day[0], float(marker["value"])
        if marker.get("kind") == "disclosure":
            kinds.setdefault("disclosure", "Disclosure date")
            ax.axvline(x, color=PETROL, alpha=0.4, linewidth=0.9, dashes=(3, 3), zorder=2)
            ax.scatter([x], [y], s=46, color=PETROL, edgecolors=SURFACE, linewidths=1.2, zorder=7)
            ax.annotate(
                _clip(marker.get("label"), 28),
                xy=(x, 1),
                xycoords=("data", "axes fraction"),
                xytext=(-3, -3),
                textcoords="offset points",
                rotation=90,
                ha="right",
                va="top",
                fontsize=7.5,
                color=PETROL,
                path_effects=HALO,
            )
        else:
            kinds.setdefault("event", _clip(marker.get("label") or "Event", 32))
            ax.scatter([x], [y], s=50, color=GOLD, edgecolors=INK, linewidths=1.1, zorder=7)
            if len(events) <= _ANNOTATE_EVENTS_UP_TO:
                text = f"{int(str(marker['date'])[8:10])} {_MONTHS[int(str(marker['date'])[5:7])]}"
                ax.annotate(
                    text,
                    xy=(x, y),
                    xytext=(0, -13),
                    textcoords="offset points",
                    ha="center",
                    va="top",
                    fontsize=7.5,
                    color=INK_SOFT,
                    path_effects=HALO,
                    zorder=8,
                )
    if "event" in kinds:
        handles.append(
            Line2D(
                [],
                [],
                linestyle="none",
                marker="o",
                markersize=7,
                markerfacecolor=GOLD,
                markeredgecolor=INK,
                markeredgewidth=1.1,
                label=kinds["event"],
            )
        )
    if "disclosure" in kinds:
        handles.append(
            Line2D(
                [],
                [],
                linestyle="none",
                marker="o",
                markersize=7,
                markerfacecolor=PETROL,
                markeredgecolor=SURFACE,
                label=kinds["disclosure"],
            )
        )
    return handles


_MONTHS = ("", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _date_axis(ax: Axes) -> None:
    """Date ticks as the web words them: "Mar 2024" over long spans, "15 Oct" over short ones."""
    lo, hi = ax.get_xlim()
    long_span = hi - lo > 150

    def label(value: float, _pos: int) -> str:
        day = mdates.num2date(value)
        month = _MONTHS[day.month]
        return f"{month} {day.year}" if long_span else f"{day.day} {month}"

    ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=4, maxticks=7))
    ax.xaxis.set_major_formatter(FuncFormatter(label))


def main_png(series: dict, path: Path) -> Path:
    """The analysis's price chart (``build_series`` payload) as a PNG at ``path``."""
    with matplotlib.rc_context(_RC):
        return _main(series, Path(path))


def _main(series: dict, path: Path) -> Path:
    lang = series.get("language") or "en"
    x = _dates(series.get("dates"))
    n = 0 if x is None else len(x)
    rsi = _floats(series.get("rsi"), n) if isinstance(series.get("rsi"), list) else None
    has_rsi = rsi is not None and bool(np.isfinite(rsi).any())
    ticker = series.get("ticker")
    title = str(series.get("title") or "Price")
    frame = _Frame(
        f"{ticker} · {title}" if ticker else title,
        series.get("caption"),
        height=HEIGHT_RSI_IN if has_rsi else HEIGHT_IN,
    )
    frame.source = source_line(_snapshot_of(series))
    if series.get("note"):
        frame.notes.append(str(series["note"]))
    lines = [ln for ln in series.get("lines") or [] if isinstance(ln, dict)]
    drawable = n > 0 and any(np.isfinite(_floats(ln.get("values"), n)).any() for ln in lines)
    ax = frame.fig.add_axes((0, 0, 1, 1))
    ax_rsi = frame.fig.add_axes((0, 0, 1, 1), sharex=ax) if has_rsi and drawable else None
    _style_axes(ax, grid_axis="y")
    if drawable:
        frame.handles = _plot_series(ax, x, series, n)
        frame.handles += _plot_markers(ax, list(series.get("markers") or []))
    # placed once the legend is known: the header height depends on it
    box = frame.plot_box(left=0.85, right=0.4, below=0.36)
    if ax_rsi is not None:
        rsi_h, gap = 0.82 / frame.height, 0.32 / frame.height
        ax.set_position((box[0], box[1] + rsi_h + gap, box[2], box[3] - rsi_h - gap))
        ax_rsi.set_position((box[0], box[1], box[2], rsi_h))
    else:
        ax.set_position(box)
    if not drawable:
        _no_data(ax)
        return frame.save(path)
    ax.margins(x=0.01, y=0.05)
    if n == 1:  # one trading day: a short window around it, not years of empty axis
        ax.set_xlim(x[0] - np.timedelta64(3, "D"), x[0] + np.timedelta64(3, "D"))
    ax.spines["bottom"].set_visible(ax_rsi is None)
    ax.spines["bottom"].set_color(INK_SOFT)
    ax.spines["bottom"].set_alpha(0.5)
    _value_axis(ax, lang)
    _date_axis(ax)
    if ax_rsi is not None:
        ax.tick_params(labelbottom=False)
        _style_axes(ax_rsi, grid_axis=None)
        _line(ax_rsi, x, rsi, color=PETROL, linewidth=1.2, zorder=4)
        for level in (30, 70):
            ax_rsi.axhline(level, color=GOLD, linewidth=1, dashes=(5, 3), zorder=2)
        ax_rsi.axhspan(30, 70, color=PETROL_TINT, alpha=0.35, linewidth=0, zorder=1)
        ax_rsi.set_ylim(0, 100)
        ax_rsi.set_yticks([30, 70])
        ax_rsi.spines["bottom"].set_visible(True)
        ax_rsi.spines["bottom"].set_color(INK_SOFT)
        ax_rsi.spines["bottom"].set_alpha(0.5)
        ax_rsi.text(
            0,
            1.06,
            "RSI (14)",
            transform=ax_rsi.transAxes,
            ha="left",
            va="bottom",
            fontsize=8.5,
            fontweight="bold",
            color=INK_SOFT,
        )
        _date_axis(ax_rsi)
    return frame.save(path)


# --- card charts -------------------------------------------------------------------------------
def drawable_cards(view: dict) -> list[tuple[int, dict]]:
    """``(n, chart)`` for each card chart of a drawable kind; ``n`` counts only those, from 1."""
    found: list[tuple[int, dict]] = []
    for card in (view or {}).get("cards") or []:
        chart = card.get("chart") if isinstance(card, dict) else None
        if isinstance(chart, dict) and chart.get("kind") in DRAWABLE_KINDS:
            found.append((len(found) + 1, chart))
    return found


def card_png(chart: dict, path: Path, *, snapshot_id: str | None = None) -> Path:
    """One evidence card's chart as a PNG; ``ValueError`` for kinds that are not drawn."""
    kind = (chart or {}).get("kind")
    if kind not in DRAWABLE_KINDS:
        raise ValueError(f"not a drawable chart kind: {kind!r}")
    with matplotlib.rc_context(_RC):
        frame = _Frame(str(chart.get("title") or ""), chart.get("caption"))
        frame.source = source_line(snapshot_id)
        _CARD_DRAWERS[kind](frame, chart, chart.get("language") or "en")
        return frame.save(Path(path))


def _place_label(
    ax: Axes,
    renderer: Any,
    common: dict,
    candidates: list[dict],
    refs_px: list[float],
    *,
    axis: str,
) -> Any:
    """Put a value label at the first candidate spot that no reference line crosses.

    ``axis`` is the direction the reference lines sit on: "x" for vertical lines (measured at
    x pixel positions), "y" for horizontal ones. A candidate with ``inside_of=(a, b)`` must also
    fit inside the bar between data values ``a`` and ``b``. If every spot collides, the first
    one is kept.
    """

    def extent(text: Any) -> tuple[float, float]:
        box = text.get_window_extent(renderer)
        return (box.x0, box.x1) if axis == "x" else (box.y0, box.y1)

    def data_px(value: float) -> float:
        point = (value, 0.0) if axis == "x" else (0.0, value)
        return float(ax.transData.transform(point)[0 if axis == "x" else 1])

    def fits(text: Any, spec: dict) -> bool:
        lo, hi = extent(text)
        if any(lo - 2 <= px <= hi + 2 for px in refs_px):
            return False
        if "inside_of" in spec:
            a, b = sorted(data_px(v) for v in spec["inside_of"])
            return a + 3 <= lo and hi <= b - 3
        return True

    def make(spec: dict) -> Any:
        kw = {k: v for k, v in {**common, **spec}.items() if k not in ("inside_of", "text")}
        return ax.annotate(common["text"], textcoords="offset points", **kw)

    for spec in candidates:
        label = make(spec)
        if fits(label, spec):
            return label
        label.remove()
    return make(candidates[0])


def _hbars(frame: _Frame, rows: list[dict], refs: list[dict], lang: str) -> None:
    """Horizontal bars from zero, the signed value at the bar end; refs as dashed lines."""
    for ref in refs:
        if _is_num(ref["value"]):
            frame.handles.append(
                Line2D([], [], color=ref["color"], linewidth=1.5, dashes=(5, 3), label=ref["label"])
            )
    many = len(rows) > 14
    names = [_clip(r["name"], _MAX_NAME) for r in rows]
    left = min(1.9, max(0.9, 0.38 + 0.078 * max((len(s) for s in names), default=4)))
    box = frame.plot_box(left=left, right=0.35, below=0.36)
    ax = frame.fig.add_axes(box)
    _style_axes(ax, grid_axis="x")
    if not rows:
        _no_data(ax)
        return
    values = [r["value"] for r in rows]
    nums = [float(v) for v in values if _is_num(v)]
    ref_nums = [float(r["value"]) for r in refs if _is_num(r["value"])]
    lo = min([0.0, *nums, *ref_nums])
    hi = max([0.0, *nums, *ref_nums])
    span = (hi - lo) or 1.0
    room = span * 0.17  # space for the value labels at the bar ends
    ax.set_xlim(lo - (room if lo < 0 else 0), hi + (room if hi > 0 else span * 0.04))
    ys = np.arange(len(rows))
    row_in = box[3] * frame.height / len(rows)
    height = min(0.66, 0.34 / row_in)  # bars at most 0.34 in thick
    size = 7.5 if many else 8.5
    labels: list[tuple[float, float, str, bool]] = []
    for y, row in zip(ys, rows, strict=True):
        bold = "bold" if row.get("subject") else "normal"
        if row.get("subject"):
            ax.axhspan(y - 0.5, y + 0.5, color=PETROL_TINT, linewidth=0, zorder=0)
        value = row["value"]
        if not _is_num(value):
            ax.annotate(
                NO_DATA,
                xy=(0, y),
                xytext=(5, 0),
                textcoords="offset points",
                ha="left",
                va="center",
                fontsize=size,
                color=INK_SOFT,
            )
            continue
        color, alpha = _TONES[row["tone"]]
        ax.barh(y, float(value), height=height, color=color, alpha=alpha, linewidth=0, zorder=3)
        labels.append((float(value), y, bold, bool(row.get("subject"))))
    for ref in refs:
        if _is_num(ref["value"]):
            ax.axvline(
                float(ref["value"]), color=ref["color"], linewidth=1.5, dashes=(5, 3), zorder=5
            )
    ax.axvline(0, color=INK_SOFT, linewidth=0.9, alpha=0.7, zorder=4)
    ax.set_yticks(ys, names)
    ax.tick_params(axis="y", labelcolor=INK, labelsize=size)
    for label, row in zip(ax.get_yticklabels(), rows, strict=True):
        if row.get("subject"):
            label.set_fontweight("bold")
    ax.set_ylim(len(rows) - 0.5, -0.5)  # first row on top
    _value_axis(ax, lang, percent=True, axis="x")
    # labels last: the limits are final, so their extents are the drawn ones
    renderer = frame.fig.canvas.get_renderer()
    refs_px = [ax.transData.transform((v, 0))[0] for v in ref_nums]
    for value, y, bold, subject in labels:
        halo = SUBJECT_HALO if subject else HALO
        out = 1 if value >= 0 else -1  # away from zero
        common = {
            "text": _pct(value, lang, signed=True),
            "fontsize": size,
            "fontweight": bold,
            "va": "center",
            "zorder": 6,
        }
        outside = {
            "xy": (value, y),
            "xytext": (5 * out, 0),
            "ha": "left" if out > 0 else "right",
            "color": INK,
            "path_effects": halo,
        }
        inside = {
            "xy": (value, y),
            "xytext": (-5 * out, 0),
            "ha": "right" if out > 0 else "left",
            "color": SURFACE if subject else INK,  # white only on the dark petrol bar
            "fontweight": "bold",
            "path_effects": [],
            "inside_of": (0.0, value),
        }
        beyond = [
            {**outside, "xy": (ref, y)}
            for ref in sorted(ref_nums, key=lambda r: r * out)
            if ref * out > value * out
        ]
        _place_label(ax, renderer, common, [outside, inside, *beyond], refs_px, axis="x")


def _vcols(
    frame: _Frame, items: list[dict], refs: list[dict], lang: str, *, sub_row: bool = False
) -> None:
    """Columns from zero with the signed value on the cap; names (and a second row) below."""
    for ref in refs:
        if _is_num(ref["value"]):
            frame.handles.append(
                Line2D([], [], color=GOLD, linewidth=1.5, dashes=(5, 3), label=ref["label"])
            )
    box = frame.plot_box(left=0.85, right=0.4, below=0.62 if sub_row else 0.4)
    ax = frame.fig.add_axes(box)
    _style_axes(ax, grid_axis="y")
    if not items:
        _no_data(ax)
        return
    nums = [float(it["value"]) for it in items if _is_num(it["value"])]
    ref_nums = [float(r["value"]) for r in refs if _is_num(r["value"])]
    lo = min([0.0, *nums, *ref_nums])
    hi = max([0.0, *nums, *ref_nums])
    span = (hi - lo) or 1.0
    ax.set_ylim(lo - (span * 0.16 if lo < 0 else 0), hi + (span * 0.16 if hi > 0 else span * 0.05))
    xs = np.arange(len(items))
    slot_in = box[2] * WIDTH_IN / len(items)
    width = min(0.58, 1.1 / slot_in)  # columns at most 1.1 in wide
    labels: list[tuple[float, float]] = []
    for x, item in zip(xs, items, strict=True):
        value = item["value"]
        if not _is_num(value):
            ax.annotate(
                NO_DATA,
                xy=(x, 0),
                xytext=(0, 5 if lo >= 0 else -5),
                textcoords="offset points",
                ha="center",
                va="bottom" if lo >= 0 else "top",
                fontsize=8.5,
                color=INK_SOFT,
            )
            continue
        neg = float(value) < 0
        color, alpha = _TONES["neg" if neg else "pos"]
        ax.bar(x, float(value), width=width, color=color, alpha=alpha, linewidth=0, zorder=3)
        labels.append((x, float(value)))
        if sub_row and item.get("sub"):
            ax.annotate(
                _clip(item["sub"], 24),
                xy=(x, 0),
                xycoords=("data", "axes fraction"),
                xytext=(0, -20),
                textcoords="offset points",
                ha="center",
                va="top",
                fontsize=8,
                color=INK_SOFT,
            )
    for ref in refs:
        if _is_num(ref["value"]):
            ax.axhline(float(ref["value"]), color=GOLD, linewidth=1.5, dashes=(5, 3), zorder=5)
    ax.axhline(0, color=INK_SOFT, linewidth=0.9, alpha=0.7, zorder=4)
    ax.set_xticks(xs, [_clip(it["name"], 14) for it in items])
    ax.tick_params(axis="x", labelcolor=INK, labelsize=9)
    ax.set_xlim(-0.6, len(items) - 0.4)
    _value_axis(ax, lang, percent=True)
    # labels last: the limits are final, so their extents are the drawn ones
    renderer = frame.fig.canvas.get_renderer()
    refs_px = [ax.transData.transform((0, v))[1] for v in ref_nums]
    for x, value in labels:
        out = 1 if value >= 0 else -1  # away from zero
        common = {
            "text": _pct(value, lang, signed=True),
            "fontsize": 8.5,
            "fontweight": "bold",
            "ha": "center",
            "zorder": 6,
        }
        outside = {
            "xy": (x, value),
            "xytext": (0, 4 * out),
            "va": "bottom" if out > 0 else "top",
            "color": INK,
            "path_effects": HALO,
        }
        inside = {
            "xy": (x, value),
            "xytext": (0, -4 * out),
            "va": "top" if out > 0 else "bottom",
            "color": INK,  # navy reads better than white on the light green/red fills
            "path_effects": [],
            "inside_of": (0.0, value),
        }
        beyond = [
            {**outside, "xy": (x, ref)}
            for ref in sorted(ref_nums, key=lambda r: r * out)
            if ref * out > value * out
        ]
        _place_label(ax, renderer, common, [outside, inside, *beyond], refs_px, axis="y")


def _draw_sector_bars(frame: _Frame, chart: dict, lang: str) -> None:
    rows = []
    for member in chart.get("members") or []:
        value = member.get("return_pct")
        tone = (
            "subject" if member.get("subject") else "neg" if _is_num(value) and value < 0 else "pos"
        )
        rows.append(
            {
                "name": member.get("ticker") or NO_DATA,
                "value": value,
                "tone": tone,
                "subject": bool(member.get("subject")),
            }
        )
    refs = [
        {
            "value": chart.get("median_pct"),
            "color": GOLD,
            "label": f"Sector median {_pct(chart.get('median_pct'), lang, signed=True)}",
        },
        {
            "value": chart.get("benchmark_pct"),
            "color": GREY,
            "label": f"{chart.get('benchmark') or 'XU100'} "
            f"{_pct(chart.get('benchmark_pct'), lang, signed=True)}",
        },
    ]
    frame.notes += [str(w) for w in chart.get("warnings") or [] if w][:2]
    _hbars(frame, rows, refs, lang)


def _draw_weekday_bars(frame: _Frame, chart: dict, lang: str) -> None:
    items = [
        {"name": d.get("name_tr") or NO_DATA, "value": d.get("average_pct")}
        for d in chart.get("days") or []
    ]
    cost = chart.get("cost_pct")
    refs = [{"value": cost, "label": f"Trading cost {_pct(cost, lang)}"}] if _is_num(cost) else []
    notes = []
    best, worst = chart.get("best_tr"), chart.get("worst_tr")
    if best or worst:
        notes.append(f"Best day {best or NO_DATA}, worst day {worst or NO_DATA}.")
    p, pb = (
        number_text(v if _is_num(v) else None, 4, language=lang)
        for v in (chart.get("p_value"), chart.get("p_bonferroni"))
    )
    notes.append(f"p-value {p}, Bonferroni-adjusted p-value {pb}.")
    frame.notes += [" ".join(notes)]
    _vcols(frame, items, refs, lang)


def _draw_quarter_reaction(frame: _Frame, chart: dict, lang: str) -> None:
    items = []
    for q in chart.get("quarters") or []:
        profit = q.get("net_profit_yoy_pct")
        items.append(
            {
                "name": q.get("period") or NO_DATA,
                "value": q.get("reaction_5d_pct"),
                "sub": f"profit {_pct(profit, lang, signed=True)}",
            }
        )
    if chart.get("trend_tr"):
        frame.notes.append(f"Fundamental trend: {chart['trend_tr']}.")
    _vcols(frame, items, [], lang, sub_row=True)


def _pair_rows(bars: list[dict]) -> list[dict]:
    rows = []
    for bar in bars or []:
        mine = bar.get("role") in ("strategy", "subject")
        rows.append(
            {
                "name": bar.get("name") or NO_DATA,
                "value": bar.get("pct"),
                "tone": "subject" if mine else "grey",
                "subject": mine,
            }
        )
    return rows


def _draw_backtest_bars(frame: _Frame, chart: dict, lang: str) -> None:
    frame.tiles = [
        (str(s.get("label") or ""), str(s.get("value_text") or NO_DATA))
        for s in (chart.get("stats") or [])[:4]
    ]
    _hbars(frame, _pair_rows(chart.get("bars") or []), [], lang)


def _draw_return_pair(frame: _Frame, chart: dict, lang: str) -> None:
    _hbars(frame, _pair_rows(chart.get("bars") or []), [], lang)


def _draw_reversal_split(frame: _Frame, chart: dict, lang: str) -> None:
    def count(key: str) -> int:
        value = chart.get(key)
        return max(0, int(value)) if _is_num(value) else 0

    total = count("events")
    parts = [
        ("Successful", count("successful"), "pos"),
        ("Failed", count("failed"), "neg"),
        ("Pending", count("pending"), "grey"),
    ]
    for name, n, tone in parts:
        color, alpha = _TONES[tone]
        frame.handles.append(Patch(color=color, alpha=alpha, label=f"{name} {n}"))
    frame.tiles = [
        ("Success rate", _pct(chart.get("success_pct"), lang)),
        ("Average forward return", _pct(chart.get("average_pct"), lang, signed=True)),
        ("Median forward return", _pct(chart.get("median_pct"), lang, signed=True)),
    ]
    if chart.get("warning"):
        frame.notes.append(str(chart["warning"]))
    box = frame.plot_box(left=0.32, right=0.32, below=0.25)
    # a single stacked bar, vertically centred in the plot area, 0.5 in tall
    bar_h = 0.7 / frame.height
    mid = box[1] + (box[3] - 0.2 / frame.height) / 2  # 0.2 in above: the threshold label
    ax = frame.fig.add_axes((box[0], mid - bar_h / 2, box[2], bar_h))
    for side in ("top", "right", "left", "bottom"):
        ax.spines[side].set_visible(False)
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_ylim(-0.5, 0.5)
    if total <= 0:
        ax.set_xlim(0, 1)
        ax.barh(0, 1, height=1, color=GRID, linewidth=0)
        ax.text(
            0.5, 0, "No events in the period", ha="center", va="center", color=INK_SOFT, fontsize=10
        )
        return
    ax.set_xlim(0, total)
    cursor = 0.0
    for name, n, tone in parts:
        if n <= 0:
            continue
        color, alpha = _TONES[tone]
        ax.barh(
            0, n, left=cursor, height=1, color=color, alpha=alpha, edgecolor=SURFACE, linewidth=2.5
        )
        if n / total >= 0.07:
            ax.text(
                cursor + total * 0.012,
                0,
                f"{name} {n}",
                ha="left",
                va="center",
                fontsize=9,
                fontweight="bold",
                color=SURFACE if tone != "grey" else INK,
            )
        cursor += n
    threshold = chart.get("threshold_pct") if _is_num(chart.get("threshold_pct")) else 50.0
    at = total * float(threshold) / 100  # where the threshold share falls on the bar
    ax.plot(
        [at, at], [-0.78, 0.78], color=GOLD, linewidth=1.6, dashes=(5, 3), clip_on=False, zorder=6
    )
    right = at > total * 0.6
    ax.text(
        at + (-1 if right else 1) * total * 0.008,
        0.85,
        f"{_pct(threshold, lang)} threshold",
        ha="right" if right else "left",
        va="bottom",
        fontsize=8.5,
        fontweight="bold",
        color=INK,
        path_effects=HALO,
    )


_CARD_DRAWERS = {
    "sector_bars": _draw_sector_bars,
    "weekday_bars": _draw_weekday_bars,
    "backtest_bars": _draw_backtest_bars,
    "quarter_reaction": _draw_quarter_reaction,
    "return_pair": _draw_return_pair,
    "reversal_split": _draw_reversal_split,
}
