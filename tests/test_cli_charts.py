"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Chart PNGs of the terminal CLI (cli/charts.py): the web UI's own display data drawn with
matplotlib. Main charts come from ``ui.series.build_series`` on stored analyses with synthetic
bars (the fixtures of test_ui_series); card charts from ``ui.charts.chart_for`` on the recorded
prova-2 outputs (the fixtures of test_ui_charts).
"""

from __future__ import annotations

import json

import pytest
from PIL import Image

from bist_harness.cli import charts as cli_charts
from bist_harness.ui import charts, series

from .test_ui_charts import _out
from .test_ui_series import TODAY, analysis, reversal_call
from .test_ui_series import bars as bars  # noqa: F401  (autouse fixture: synthetic bars)

MIN_BYTES = 10_000


def _check_png(path, *, height_in: float = 4.5) -> Image.Image:
    assert path.exists()
    assert path.stat().st_size > MIN_BYTES
    with Image.open(path) as img:
        img.load()
        assert img.format == "PNG"
        assert img.size == (round(9 * 120), round(height_in * 120))
        return img.copy()


# --- main chart ------------------------------------------------------------------------------


def test_reversal_main_chart_has_rsi_panel(bars, tmp_path):  # noqa: F811
    call, days = reversal_call(bars("THYAO"))
    data = series.build_series(analysis("TECHNICAL_REVERSAL", [call]), today=TODAY)
    assert data["rsi"] is not None and data["markers"]
    out = cli_charts.main_png(data, tmp_path / "AN-1-main.png")
    assert out == tmp_path / "AN-1-main.png"
    _check_png(out, height_in=6)


def test_price_summary_main_chart_without_rsi(tmp_path):
    args = {"ticker": "THYAO", "start": "2024-01-02", "end": "2024-12-31"}
    data = series.build_series(
        analysis("PRICE_SUMMARY", [("get_stock_history", args, {**args, "result_id": "r"})]),
        today=TODAY,
    )
    _check_png(cli_charts.main_png(data, tmp_path / "sma.png"))


def test_sector_index_and_disclosure_main_charts(tmp_path):
    from bist_harness.data import peers

    group = peers.peer_group_of("THYAO")
    args = {"sector": group.name, "horizon_days": 60, "as_of": "2024-12-31"}
    sector = series.build_series(
        analysis(
            "SECTOR_LAGGARD",
            [("rank_sector_relative_strength", args, {**args, "result_id": "r"})],
            ticker="THYAO",
        ),
        today=TODAY,
    )
    _check_png(cli_charts.main_png(sector, tmp_path / "sector.png"))
    fargs = {"ticker": "THYAO", "as_of": "2024-12-31", "periods": 4}
    fout = {
        **fargs,
        "period": "2024Q3",
        "known_from": "2024-11-05",
        "quarters": [
            {"period": "2024Q3", "known_from": "2024-11-05"},
            {"period": "2024Q2", "known_from": "2024-08-08"},
        ],
        "result_id": "r",
    }
    disclosures = series.build_series(
        analysis(
            "FUNDAMENTAL_REACTION",
            [("calculate_fundamental_change", fargs, fout)],
            start="2024-01-02",
            end="2024-12-31",
        ),
        today=TODAY,
    )
    assert disclosures["markers"]
    _check_png(cli_charts.main_png(disclosures, tmp_path / "disc.png"))


def _synthetic_series(dates, values, **extra):
    return {
        "kind": "price_series",
        "variant": "close",
        "title": "Close",
        "caption": "x",
        "provenance": "Data: price snapshot snap-test",
        "language": "en",
        "ticker": "AVERYLONGTICKERNAME",
        "dates": dates,
        "lines": [{"key": "close", "label": "Close", "style": "price", "values": values}],
        "markers": [],
        "rsi": None,
        "note": None,
        **extra,
    }


def test_gaps_and_a_single_point_do_not_crash(tmp_path):
    dates = ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"]
    gappy = _synthetic_series(
        dates, [10.0, None, 11.5, None, 12.0], rsi=[None, 40.0, None, 60.0, None]
    )
    gappy["note"] = "A note under the chart."
    assert cli_charts.main_png(gappy, tmp_path / "gaps.png").exists()
    single = _synthetic_series(["2024-01-02"], [10.0])
    single["markers"] = [{"date": "2024-01-02", "label": "Event", "kind": "event", "value": 10.0}]
    assert cli_charts.main_png(single, tmp_path / "one.png").exists()
    empty = _synthetic_series(dates, [None] * 5)
    assert cli_charts.main_png(empty, tmp_path / "empty.png").exists()


# --- card charts -----------------------------------------------------------------------------


def _card_charts() -> dict[str, dict]:
    stock = charts.chart_for("get_stock_history", _out("get_stock_history", "A-01"))
    index = charts.chart_for("get_index_history", _out("get_index_history", "A-01"))
    return {
        "sector_bars": charts.chart_for(
            "rank_sector_relative_strength",
            _out("rank_sector_relative_strength", "A-01"),
            subject="PGSUS",
        ),
        "weekday_bars": charts.chart_for("test_weekday_pattern", _out("test_weekday_pattern")),
        "backtest_bars": charts.chart_for("run_backtest", _out("run_backtest", "A-01")),
        "quarter_reaction": charts.chart_for(
            "calculate_fundamental_change", _out("calculate_fundamental_change")
        ),
        "return_pair": charts.merge_return_pair(stock, index),
        "reversal_split": charts.chart_for(
            "detect_reversal_events", _out("detect_reversal_events")
        ),
    }


@pytest.mark.parametrize("kind", sorted(cli_charts.DRAWABLE_KINDS))
def test_every_drawable_card_kind_renders(kind, tmp_path):
    chart = _card_charts()[kind]
    assert chart["kind"] == kind
    _check_png(cli_charts.card_png(chart, tmp_path / f"{kind}.png"))


def test_drawable_kinds_are_exactly_the_six():
    assert cli_charts.DRAWABLE_KINDS == frozenset(
        {
            "sector_bars",
            "weekday_bars",
            "backtest_bars",
            "quarter_reaction",
            "return_pair",
            "reversal_split",
        }
    )


def test_negative_values_none_and_long_labels_do_not_crash(tmp_path):
    cards = _card_charts()
    sector = json.loads(json.dumps(cards["sector_bars"]))
    for member in sector["members"]:
        member["return_pct"] = -abs(member["return_pct"] or 1.0)
    sector["members"][0]["ticker"] = "A_VERY_LONG_TICKER_LABEL_THAT_GOES_ON"
    sector["members"][-1]["return_pct"] = None
    assert cli_charts.card_png(sector, tmp_path / "neg-sector.png").exists()
    quarters = json.loads(json.dumps(cards["quarter_reaction"]))
    quarters["quarters"][0]["reaction_5d_pct"] = None
    for q in quarters["quarters"][1:]:
        q["reaction_5d_pct"] = -3.5
    assert cli_charts.card_png(quarters, tmp_path / "neg-q.png").exists()
    weekdays = json.loads(json.dumps(cards["weekday_bars"]))
    for day in weekdays["days"]:
        day["average_pct"] = -0.4
    assert cli_charts.card_png(weekdays, tmp_path / "neg-w.png").exists()
    backtest = json.loads(json.dumps(cards["backtest_bars"]))
    backtest["bars"] = [{"name": "Strategy A", "pct": -12.5, "role": "strategy"}]
    assert cli_charts.card_png(backtest, tmp_path / "neg-b.png").exists()
    empty_split = dict(cards["reversal_split"], events=0, successful=0, failed=0, pending=0)
    assert cli_charts.card_png(empty_split, tmp_path / "split0.png").exists()
    empty_sector = dict(cards["sector_bars"], members=[])
    assert cli_charts.card_png(empty_sector, tmp_path / "sector0.png").exists()


@pytest.mark.parametrize("kind", ["stat_tiles", "rsi_gauge", "levels", "table", "quality"])
def test_card_png_refuses_non_drawable_kinds(kind, tmp_path):
    with pytest.raises(ValueError):
        cli_charts.card_png({"kind": kind, "title": "t"}, tmp_path / "x.png")
    assert not (tmp_path / "x.png").exists()


def test_drawable_cards_numbering_skips_other_kinds():
    cards = _card_charts()
    view = {
        "cards": [
            {"chart": {"kind": "stat_tiles"}},
            {"chart": cards["sector_bars"]},
            {"chart": None},
            {"chart": {"kind": "table"}},
            {"chart": cards["backtest_bars"]},
            {},
            {"chart": cards["reversal_split"]},
        ]
    }
    got = cli_charts.drawable_cards(view)
    assert [n for n, _ in got] == [1, 2, 3]
    assert [c["kind"] for _, c in got] == ["sector_bars", "backtest_bars", "reversal_split"]
    assert cli_charts.drawable_cards({}) == []


def test_source_line_text():
    assert cli_charts.source_line("snap-1") == (
        "Display data from the analysis's own tool calls · snapshot snap-1"
    )
    assert cli_charts.source_line(None) == "Display data from the analysis's own tool calls"


def test_drawing_leaves_matplotlib_global_state_alone(tmp_path):
    import matplotlib

    backend = matplotlib.get_backend()
    params = dict(matplotlib.rcParams)
    cli_charts.card_png(_card_charts()["weekday_bars"], tmp_path / "w.png")
    assert matplotlib.get_backend() == backend
    assert dict(matplotlib.rcParams) == params
    assert not hasattr(cli_charts, "plt")
