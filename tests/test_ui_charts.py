"""Chart data from tool outputs (real shapes read from the recorded prova-2 runs)."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

import pytest

from bist_harness.data.kap import TOPICS as KAP_TOPICS
from bist_harness.speech.features import TOPICS
from bist_harness.speech.verify import CONTRADICTED, UNVERIFIABLE, VERIFIED
from bist_harness.ui import charts

PROVA = Path(__file__).resolve().parents[1] / "data" / "demo" / "prova-2.jsonl"


@cache
def _recorded() -> dict[str, list[tuple[str, dict]]]:
    found: dict[str, list[tuple[str, dict]]] = {}
    for line in PROVA.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        for call in record.get("tool_calls", []):
            out = call.get("output")
            if isinstance(out, dict) and "error" not in out:
                found.setdefault(call["tool"], []).append((record["question_id"], out))
    return found


def _out(tool: str, qid: str | None = None) -> dict:
    for q, out in _recorded()[tool]:
        if qid is None or q == qid:
            return out
    raise AssertionError(f"no recorded {tool} for {qid}")


def test_all_kinds_listed():
    assert "table" in charts.KINDS and "sector_bars" in charts.KINDS
    assert len(set(charts.KINDS)) == len(charts.KINDS)


def test_sector_bars_from_recorded_run():
    out = _out("rank_sector_relative_strength", "A-01")
    chart = charts.chart_for("rank_sector_relative_strength", out, subject="PGSUS")
    assert chart["kind"] == "sector_bars"
    returns = [m["return_pct"] for m in chart["members"]]
    assert returns == sorted(returns, reverse=True)
    assert [m["ticker"] for m in chart["members"] if m["subject"]] == ["PGSUS"]
    assert (
        chart["title"] == f"Last {out['horizon_days']} trading days, ending {out['effective_date']}"
    )
    assert chart["benchmark"] == "XU100"
    assert chart["median_pct"] == out["sector_median_return_pct"]
    assert chart["benchmark_pct"] == out["benchmark_return_pct"]


def test_weekday_bars_english_days_in_order():
    out = dict(_out("test_weekday_pattern"))
    out["weekdays"] = list(reversed(out["weekdays"]))
    chart = charts.chart_for("test_weekday_pattern", out)
    assert [d["name_tr"] for d in chart["days"]] == ["Mon", "Tue", "Wed", "Thu", "Fri"]
    assert chart["best_tr"] == "Thu" and chart["worst_tr"] == "Tue"
    assert chart["cost_pct"] == out["transaction_cost_pct"]
    assert chart["p_value"] == out["p_value"]
    assert chart["p_bonferroni"] == out["p_value_bonferroni"]


def test_reversal_split_threshold_50():
    out = _out("detect_reversal_events")
    chart = charts.chart_for("detect_reversal_events", out)
    assert chart["kind"] == "reversal_split"
    assert chart["threshold_pct"] == 50.0
    assert chart["events"] == out["event_count"]
    assert chart["failed"] == out["event_count"] - out["successful_events"] - chart["pending"]
    assert chart["warning"] == "The sample is limited; read the result with care."
    assert out["sample_warning"] == "Limited sample size"
    pending = dict(out, pending_events=2, event_count=10, successful_events=3)
    split = charts.chart_for("detect_reversal_events", pending)
    assert (split["pending"], split["failed"]) == (2, 5)
    none_warn = charts.chart_for("detect_reversal_events", dict(out, sample_warning=None))
    assert none_warn["warning"] is None


def test_levels_kinds_translated():
    out = _out("find_support_resistance")
    chart = charts.chart_for("find_support_resistance", out)
    assert {lv["kind_tr"] for lv in chart["levels"]} <= {"support", "resistance"}
    assert chart["last_close"] == out["last_close"]
    assert chart["nearest_support"] == out["nearest_support"]
    assert chart["nearest_resistance"] == out["nearest_resistance"]


def test_levels_chart_carries_the_nearest_levels_as_rows():
    out = _out("find_support_resistance")
    chart = charts.chart_for("find_support_resistance", out)
    prices = {lv["price"] for lv in chart["levels"]}
    assert len(chart["levels"]) >= len(out["levels"])
    for key, kind in (("nearest_support", "support"), ("nearest_resistance", "resistance")):
        assert out[key] in prices
        row = next(lv for lv in chart["levels"] if lv["price"] == out[key])
        assert row["nearest"] is True and row["kind_tr"] == kind
    assert "nearest" in chart["caption"]
    once = dict(out, nearest_support=out["levels"][0]["level"])
    rows = charts.chart_for("find_support_resistance", once)["levels"]
    assert sum(1 for r in rows if r["price"] == once["nearest_support"]) == 1


def test_a_nearest_level_outside_the_strongest_levels_gets_its_own_row():
    out = dict(_out("find_support_resistance"), nearest_support=1.23, nearest_resistance=9.87)
    rows = charts.chart_for("find_support_resistance", out)["levels"]
    added = {r["price"]: r for r in rows if r["nearest"] and r["strength"] is None}
    assert added[1.23]["kind_tr"] == "support" and added[9.87]["kind_tr"] == "resistance"


def test_rsi_state_tile_and_gauge_say_turning_point():
    out = {"ticker": "X", "as_of": "2026-01-02", "rsi": 71.32, "rsi_state": "Neutral"}
    gauge = charts.chart_for("calculate_indicators", out)
    assert "no turning point (Neutral)" in str(gauge)
    assert charts._RSI_STATE_TR["Local High"].endswith("(turning point)")


def test_quarter_reaction_old_to_new():
    out = _out("calculate_fundamental_change")
    chart = charts.chart_for("calculate_fundamental_change", out)
    periods = [q["period"] for q in chart["quarters"]]
    assert periods == sorted(periods)
    assert chart["trend_tr"] == "Mixed"
    null_out = json.loads(json.dumps(out))
    null_out["quarters"][0]["reaction_5d_pct"] = None
    kept = charts.chart_for("calculate_fundamental_change", null_out)
    assert len(kept["quarters"]) == len(out["quarters"])
    assert kept["quarters"][-1]["reaction_5d_pct"] is None


def test_stat_tiles_fundamentals_capped():
    chart = charts.chart_for("get_fundamental_metrics", _out("get_fundamental_metrics"))
    assert chart["kind"] == "stat_tiles"
    assert 0 < len(chart["tiles"]) <= 6
    assert all(set(t) == {"label", "value_text"} for t in chart["tiles"])


def test_backtest_bars_skip_missing_benchmarks():
    out = _out("run_backtest", "A-01")
    chart = charts.chart_for("run_backtest", out)
    assert chart["bars"][0]["name"] == f"Strategy {out['strategy'].split('_')[0]}"
    assert chart["bars"][0]["role"] == "strategy"
    assert [b["name"] for b in chart["bars"]] == [
        "Strategy B",
        "Buy-and-hold",
        "XU100",
        "Sector",
    ]
    trimmed = dict(out, benchmark_xu100_return_pct=None)
    del trimmed["benchmark_sector_peers_return_pct"]
    names = [b["name"] for b in charts.chart_for("run_backtest", trimmed)["bars"]]
    assert names == ["Strategy B", "Buy-and-hold"]
    labels = [s["label"] for s in chart["stats"]]
    assert labels == ["Trades", "Win rate", "Sharpe", "Maximum drawdown"]
    assert chart["stats"][1]["value_text"] == "0.00%"


def test_return_pair_merge():
    stock = charts.chart_for("get_stock_history", _out("get_stock_history", "A-01"))
    index = charts.chart_for("get_index_history", _out("get_index_history", "A-01"))
    assert stock["kind"] == "return_pair" and len(stock["bars"]) == 1
    assert stock["bars"][0]["role"] == "subject" and index["bars"][0]["role"] == "benchmark"
    merged = charts.merge_return_pair(index, stock)
    assert [b["name"] for b in merged["bars"]] == ["PGSUS", "XU100"]
    assert merged["kind"] == "return_pair"


def test_rsi_gauge():
    out = _out("calculate_indicators")
    chart = charts.chart_for("calculate_indicators", out)
    assert chart["kind"] == "rsi_gauge"
    assert (chart["low"], chart["high"]) == (30, 70)
    assert chart["rsi"] == out["rsi"]
    assert chart["state_tr"] == "at a confirmed local high (turning point)"
    assert len(chart["notes"]) == 2


def test_rsi_missing_falls_back_to_stat_tiles():
    out = dict(_out("calculate_indicators"))
    del out["rsi"]
    chart = charts.chart_for("calculate_indicators", out)
    assert chart["kind"] == "stat_tiles"
    assert chart["tiles"]


def test_macro_tiles_from_shape():
    out = {
        "usdtry_start": 29.5,
        "usdtry_end": 32.7,
        "usdtry_change_pct": 10.85,
        "eurtry_start": 32.5,
        "eurtry_end": 35.0,
        "eurtry_change_pct": 7.69,
        "policy_rate_start": 42.5,
        "policy_rate_end": 50.0,
        "policy_rate_change_pp": 7.5,
        "cpi_period": "2024-05",
        "cpi_annual_pct": 75.45,
        "warnings": [],
    }
    chart = charts.chart_for("get_macro_context", out)
    assert chart["kind"] == "macro_tiles"
    by_label = {t["label"]: t for t in chart["tiles"]}
    assert by_label["USD/TRY change"]["value_text"] == "+10.85%"
    assert by_label["Policy rate"]["value_text"] == "50.00%"
    assert by_label["Policy rate"]["detail"] == "Start 42.50%; +7.50 points"
    assert by_label["CPI, annual"]["detail"] == "2024-05"
    assert "→" not in json.dumps(chart, ensure_ascii=False)
    empty = charts.chart_for("get_macro_context", {"cpi_annual_pct": None})
    assert {t["label"]: t["value_text"] for t in empty["tiles"]}["CPI, annual"] == "no data"
    rate = {t["label"]: t for t in empty["tiles"]}["Policy rate"]
    assert (rate["value_text"], rate["detail"]) == ("no data", "")


def test_speech_topics_claims_capped_and_no_urls():
    out = {
        "title": "A talk",
        "speaker": "A. Speaker",
        "published_at": "2024-05-14T00:00:00",
        "asr_wer": 0.04,
        "asr_low_quality": False,
        "stance": "neutral",
        "topics": [{"topic": "inflation", "mentions": 9, "first_at_s": 3}],
        "claims": [
            {"sentence": f"Claim {i} see https://example.org/x", "verification": "verified"}
            for i in range(9)
        ],
        "page_url": "https://example.org/page",
        "media_url": "https://example.org/a.mp3",
        "warnings": [],
    }
    chart = charts.chart_for("get_speech_features", out)
    assert chart["kind"] == "speech_topics"
    assert len(chart["claims"]) == 6
    assert chart["topics"] == [{"name_tr": "Inflation", "mentions": 9}]
    assert chart["stance_tr"] == "Neutral"
    assert chart["published"] == "2024-05-14"
    assert "http" not in json.dumps(chart)


def test_news_topics_empty_period_warning():
    out = {
        "total": 0,
        "by_topic": {},
        "events": [],
        "warnings": ["No events"],
        "data_first_date": "2020-01-02",
    }
    chart = charts.chart_for("get_news_events", out)
    assert chart["kind"] == "news_topics"
    assert chart["title"] == "No KAP disclosures in this period"
    assert chart["warnings"] == ["Tool warning: No events"] and chart["topics"] == []
    busy = charts.chart_for(
        "get_news_events", {"total": 5, "by_topic": {"a": 1, "b": 4}, "warnings": []}
    )
    assert [t["name"] for t in busy["topics"]] == ["b", "a"]


def test_quality_findings():
    out = _out("check_data_quality")
    chart = charts.chart_for("check_data_quality", out)
    assert chart["kind"] == "quality"
    assert chart["status"] == out["status"]
    assert chart["findings"][0].keys() == {"severity", "message"}


def test_chart_for_error_output_is_none():
    assert charts.chart_for("run_backtest", {"error": "BOOM"}) is None
    assert charts.chart_for("run_backtest", None) is None
    assert charts.chart_for("build_evidence_bundle", {"evidence": []}) is None


def test_unknown_tool_table_fallback():
    out = {f"field_{i:02d}": i for i in range(40)}
    out.update(
        snapshot_id="x",
        adjustments_id="y",
        layers_id="z",
        data_source="s",
        result_id="r",
        nested={"a": {"b": 1234.5}},
        items=[1, 2, 3],
        gap=None,
    )
    chart = charts.chart_for("some_new_tool", out)
    assert chart["kind"] == "table"
    assert len(chart["rows"]) == 24
    names = [r[0] for r in chart["rows"]]
    assert not set(names) & charts.TABLE_SKIP_KEYS
    small = charts.chart_for(
        "some_new_tool", {"nested": {"a": {"b": 1234.5}}, "items": [1, 2, 3], "gap": None}
    )
    assert small["rows"] == [["nested.a.b", "1,234.50"], ["items", "3 items"], ["gap", "no data"]]


def test_main_chart_preference_and_fallback():
    def card(tool: str, kind: str) -> dict:
        return {"tool": tool, "chart": {"kind": kind}}

    cards = [card("a", "return_pair"), card("b", "levels"), card("c", "reversal_split")]
    assert charts.main_chart("TECHNICAL_REVERSAL", cards)["kind"] == "reversal_split"
    assert charts.main_chart("TECHNICAL_REVERSAL", cards[:2])["kind"] == "levels"
    # no preferred kind present: last non-table card chart
    mixed = [card("a", "levels"), card("b", "quality"), card("c", "table")]
    assert charts.main_chart("BACKTEST", mixed)["kind"] == "quality"
    assert charts.main_chart(None, mixed)["kind"] == "quality"
    assert charts.main_chart("BACKTEST", [card("a", "table"), {"tool": "x", "chart": None}]) is None
    assert charts.main_chart("BACKTEST", []) is None


def test_sector_bars_title_without_horizon():
    out = dict(_out("rank_sector_relative_strength", "A-01"))
    del out["horizon_days"]
    title = charts.chart_for("rank_sector_relative_strength", out)["title"]
    assert "None" not in title and title.startswith("Ending")


@pytest.mark.parametrize("topic", sorted(TOPICS))
def test_every_real_speech_topic_has_english_label(topic):
    out = {"topics": [{"topic": topic, "mentions": 1}], "claims": []}
    name = charts.chart_for("get_speech_features", out)["topics"][0]["name_tr"]
    assert name != topic and "_" not in name


@pytest.mark.parametrize("topic", sorted(KAP_TOPICS))
def test_every_real_news_topic_has_english_label(topic):
    out = {"total": 3, "by_topic": {topic: 3}, "warnings": []}
    row = charts.chart_for("get_news_events", out)["topics"][0]
    assert row["name"] == topic and row["count"] == 3
    assert row["name_tr"] != topic and "_" not in row["name_tr"]


def test_news_coverage_warning_is_english():
    out = {
        "total": 0,
        "by_topic": {},
        "warnings": [
            "COVERAGE_STARTS_LATER: disclosures are held from 2025-01-02; earlier days are not "
            "covered, which is not the same as no disclosure."
        ],
    }
    (warning,) = charts.chart_for("get_news_events", out)["warnings"]
    assert warning.startswith("KAP disclosure data starts on 2025-01-02")
    assert "COVERAGE" not in warning and "Tool warning" not in warning


def test_policy_tile_without_change_has_no_points_phrase():
    out = {"policy_rate_start": None, "policy_rate_end": 50.0, "policy_rate_change_pp": None}
    tiles = {t["label"]: t for t in charts.chart_for("get_macro_context", out)["tiles"]}
    policy = tiles["Policy rate"]
    assert policy["value_text"] == "50.00%"
    assert "points" not in policy["detail"]
    assert policy["detail"] == "Start no data"


@pytest.mark.parametrize("stance", ["hawkish", "dovish", "neutral"])
def test_every_real_stance_has_english_label(stance):
    chart = charts.chart_for("get_speech_features", {"topics": [], "stance": stance})
    assert chart["stance_tr"] != stance


@pytest.mark.parametrize("status", [VERIFIED, CONTRADICTED, UNVERIFIABLE])
def test_every_real_verification_has_english_label(status):
    out = {"topics": [], "claims": [{"sentence": "x", "verification": status}]}
    assert charts.chart_for("get_speech_features", out)["claims"][0]["status_tr"] != status


def test_reversal_split_english_title_and_warning():
    from bist_harness.tools.events import LIMITED_SAMPLE, VERY_SMALL_SAMPLE
    from bist_harness.tools.schemas import REVERSAL_EVENT_TYPES

    out = _out("detect_reversal_events")
    chart = charts.chart_for(
        "detect_reversal_events", dict(out, event_type="BOLLINGER_LOWER_TOUCH")
    )
    assert chart["title"] == "Bollinger lower band touch events"
    assert chart["event_type"] == "BOLLINGER_LOWER_TOUCH"
    for event_type in REVERSAL_EVENT_TYPES:
        title = charts.chart_for("detect_reversal_events", dict(out, event_type=event_type))[
            "title"
        ]
        assert title.endswith(" events") and event_type not in title
    warn = charts.chart_for("detect_reversal_events", dict(out, sample_warning=LIMITED_SAMPLE))
    assert warn["warning"] == "The sample is limited; read the result with care."
    tiny = charts.chart_for("detect_reversal_events", dict(out, sample_warning=VERY_SMALL_SAMPLE))
    assert tiny["warning"] == "The sample is very small; the result is not reliable."
    other = charts.chart_for("detect_reversal_events", dict(out, sample_warning="Odd text"))
    assert other["warning"] == "Tool warning: Odd text"


def test_quality_findings_english_by_code():
    def finding(code, count=None, message="Only English."):
        return {"code": code, "severity": "soft", "message": message, "count": count}

    out = {
        "status": "PASS_WITH_WARNINGS",
        "findings": [
            finding("EMPTY_SERIES"),
            finding("SHORT_HISTORY", 12),
            finding("DUPLICATE_DATES", 3),
            finding("NON_MONOTONIC_INDEX"),
            finding("MISSING_DAYS", 4),
            finding("NON_POSITIVE_PRICE", 2),
            finding("OHLC_INCONSISTENT", 1),
            finding("PRICE_JUMP", 5),
            finding("STALE_DATA"),
            finding("ZERO_VOLUME", 6),
            finding("FUTURE_ROWS", 7),
            finding("MISSING_DAYS", None),
            finding("NEW_CODE", 1, "Original text."),
        ],
    }
    messages = [f["message"] for f in charts.chart_for("check_data_quality", out)["findings"]]
    assert messages == [
        "The series has no rows.",
        "The history is short: 12 row(s).",
        "3 date(s) repeated.",
        "The dates are not in order.",
        "4 trading day(s) missing.",
        "The price is zero or negative on 2 day(s).",
        "Open/high/low/close are inconsistent on 1 day(s).",
        "Unusual price jumps on 5 day(s).",
        "The data is not up to date.",
        "Trading volume is zero on 6 day(s).",
        "7 row(s) lie after the reference date.",
        "Trading days are missing.",
        "Original text.",
    ]


def test_tool_warnings_prefixed_in_speech_and_sector():
    speech = charts.chart_for(
        "get_speech_features", {"title": "T", "topics": [], "warnings": ["ASR is poor"]}
    )
    assert speech["warnings"] == ["Tool warning: ASR is poor"]
    sector = charts.chart_for(
        "rank_sector_relative_strength", {"members": [], "warnings": ["Few members"]}
    )
    assert sector["warnings"] == ["Tool warning: Few members"]


def test_numbers_follow_the_analysis_language():
    out = {
        "policy_rate_start": 42.5,
        "policy_rate_end": 50.0,
        "policy_rate_change_pp": 7.5,
        "usdtry_change_pct": -10.85,
        "usdtry_start": 29.5,
        "usdtry_end": 32.7,
    }
    en = {t["label"]: t for t in charts.chart_for("get_macro_context", out)["tiles"]}
    tr = {t["label"]: t for t in charts.chart_for("get_macro_context", out, language="tr")["tiles"]}
    # the labels are chrome (English in both); only the number format differs
    assert en["USD/TRY change"]["value_text"] == "-10.85%"
    assert tr["USD/TRY change"]["value_text"] == "%-10,85"
    assert en["Policy rate"]["detail"] == "Start 42.50%; +7.50 points"
    assert tr["Policy rate"]["detail"] == "Start %42,50; +7,50 points"
    assert en["USD/TRY change"]["detail"] == "29.5000 at the start, 32.7000 at the end"
    assert tr["USD/TRY change"]["detail"] == "29,5000 at the start, 32,7000 at the end"
    assert charts.chart_for("get_macro_context", out)["language"] == "en"
    assert charts.chart_for("get_macro_context", out, language="tr")["language"] == "tr"
    # the table fallback follows the language too, and a later call is not affected
    rows = {"nested": {"a": {"b": 1234.5}}, "gap": None}
    assert charts.chart_for("some_new_tool", rows, language="tr")["rows"][0] == [
        "nested.a.b",
        "1.234,50",
    ]
    assert charts.chart_for("some_new_tool", rows)["rows"][0] == ["nested.a.b", "1,234.50"]
