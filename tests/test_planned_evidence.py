"""Evidence of the planned path (design 2026-12-02 §6)."""

import calendar

import pytest

from bist_harness.eval.number_check import collect_numbers, extract_numbers, numbers_match
from bist_harness.harness import planned_evidence as pe
from bist_harness.harness import session
from bist_harness.harness.evidence import build_evidence
from bist_harness.harness.plan import Plan, SubQuestion
from bist_harness.mcp_server import server as srv

from .synth import ohlcv
from .test_planned_tools import CALLS

# Fixed words of the sentences (RSI(14), SMA200, the 70/80/30/20 day counts, the 5-day fake
# breakout, the 40-day breakout window): numbers a sentence may hold besides the output's.
CONSTANTS = {14.0, 70.0, 80.0, 30.0, 20.0, 5.0, 40.0, 200.0, 50.0}


@pytest.fixture(autouse=True)
def offline_history(monkeypatch):
    frame = ohlcv(1200, 4)
    monkeypatch.setattr(srv, "load_history", lambda ticker: frame)


def _strings(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


def _analysis(calls, *, ticker="ASELS", scenario="TECHNICAL_REVERSAL", language="tr"):
    analysis = session.Analysis(
        analysis_id="AN-test00000002",
        question="soru",
        created_at="2026-12-02T00:00:00+00:00",
        model="fake",
        snapshot_id="test-snapshot",
        adjustments_id="adj00000",
        intent={"scenario": scenario, "language": language, "ticker": ticker},
    )
    for name, arguments in calls:
        output = getattr(srv, name)(**arguments)
        session.record_call(analysis, state="X", tool=name, arguments=arguments, output=output)
    return analysis


@pytest.mark.parametrize("language", ["tr", "en"])
@pytest.mark.parametrize(("name", "arguments"), CALLS)
def test_sentences_hold_only_numbers_of_the_output(name, arguments, language):
    analysis = _analysis([(name, arguments)], language=language)
    (call,) = analysis.tool_calls
    items = pe.planned_items(call, language)
    assert items[-1][0] == "definition"
    allowed = collect_numbers(call.output) + [
        n for s in _strings(call.output) for n in extract_numbers(s)
    ]
    allowed += list(CONSTANTS)
    for _, _, sentence in items:
        assert sentence.strip()
        for number in extract_numbers(sentence):
            assert any(numbers_match(number, a) for a in allowed), (number, sentence)


def test_turkish_uses_decimal_comma():
    analysis = _analysis([CALLS[0]], language="tr")
    sentences = " ".join(s for _, _, s in pe.planned_items(analysis.tool_calls[0], "tr"))
    assert "%" in sentences and "," in sentences


def test_build_evidence_includes_planned_tools():
    analysis = _analysis(CALLS[:2])
    tools = {e.tool for e in build_evidence(analysis, language="tr")}
    assert {"window_stats", "indicator_values"} <= tools


def _plan(*subs):
    return Plan(subquestions=tuple(subs))


def _link(analysis, mapping):
    analysis.trail.append(
        session.StateRecord("CALCULATE_TECHNICALS", "RAN", {"subquestion_calls": mapping})
    )


def test_groups_follow_the_subquestions_and_are_committed():
    analysis = _analysis(CALLS[:3])
    _link(analysis, {"S1": [1], "S2": [2, 3]})
    plan = _plan(
        SubQuestion("S1", "getiri?", "RETURN", ("ASELS",), ()),
        SubQuestion("S2", "olaylar?", "EVENTS", ("ASELS",), ()),
    )
    evidence, groups = pe.planned_evidence(analysis, plan, language="tr")
    by_label = {e.label: e for e in evidence}
    assert {by_label[label].tool for label in groups["S1"]} == {"window_stats"}
    s2_tools = [by_label[label].tool for label in groups["S2"]]
    assert s2_tools[0] == "scan_events"  # the kind's own tool leads
    assert set(s2_tools) == {"scan_events", "indicator_values"}
    shown = {label for labels in groups.values() for label in labels}
    assert {e.label for e in evidence if e.committed} == shown


def test_cap_keeps_one_line_per_call():
    calls = [
        (
            "scan_events",
            {
                "ticker": "ASELS",
                "periods": [{"label": f"y{y}", "start": f"{y}-01-01", "end": f"{y}-12-31"}],
                "conditions": [{"series": "RSI_14", "op": "<", "value": 55}],
                "match": "ALL",
                "forward_days": [5, 20],
            },
        )
        for y in (2021, 2022, 2023)
    ] + [CALLS[1], CALLS[4], CALLS[5]]
    analysis = _analysis(calls)
    _link(analysis, {"S1": [1, 2, 3, 4], "S2": [5, 6]})
    plan = _plan(
        SubQuestion("S1", "olaylar?", "EVENTS", ("ASELS",), ()),
        SubQuestion("S2", "örüntü?", "PATTERN", ("ASELS",), ()),
    )
    evidence, groups = pe.planned_evidence(analysis, plan, language="tr")
    assert sum(len(v) for v in groups.values()) <= pe.MAX_LINES
    by_label = {e.label: e for e in evidence}
    kept_ids = {by_label[label].result_id for labels in groups.values() for label in labels}
    assert kept_ids == {c.result_id for c in analysis.tool_calls}


def test_label_evidence_ignores_other_tickers():
    other = dict(CALLS[1][1], ticker="THYAO")
    analysis = _analysis(
        [
            (
                "detect_reversal_events",
                {
                    "ticker": "THYAO",
                    "start": "2021-01-01",
                    "end": "2021-12-31",
                    "event_type": "BOLLINGER_LOWER_TOUCH",
                },
            ),
            ("indicator_values", other),
        ]
    )
    labelled = pe.label_evidence(analysis, language="tr")
    assert not any(e.committed for e in labelled)


@pytest.mark.parametrize("language", ["tr", "en"])
@pytest.mark.parametrize(("name", "arguments"), CALLS)
def test_each_sentence_is_one_sentence_for_the_validator(name, arguments, language):
    """A copied evidence sentence with its citation must read as one cited sentence."""
    from bist_harness.harness.validator import _sentences

    analysis = _analysis([(name, arguments)], language=language)
    for _, _, sentence in pe.planned_items(analysis.tool_calls[0], language):
        assert len(_sentences(f"{sentence} [E1]")) == 1, sentence


@pytest.mark.parametrize("language", ["tr", "en"])
def test_laggard_sentences_with_laggards_hold_only_output_numbers(monkeypatch, language):
    from bist_harness.harness.validator import _sentences

    seeds = {"XBANK": 1, "XU100": 2, "AKBNK": 3, "GARAN": 4, "ISCTR": 5}
    monkeypatch.setattr(
        srv, "load_history", lambda ticker: ohlcv(1200, seeds.get(ticker, 9), drift=0.001)
    )
    call = (
        "laggard_catchup",
        {
            "benchmark": "XBANK",
            "market": "XU100",
            "start": "2021-01-01",
            "end": "2022-06-30",
            "lookback_days": 60,
            "forward_days": [20, 60],
        },
    )
    analysis = _analysis([call], language=language)
    (record,) = analysis.tool_calls
    assert any(d["laggards"] for d in record.output["dates"])
    items = pe.planned_items(record, language)
    allowed = collect_numbers(record.output) + [
        n for s in _strings(record.output) for n in extract_numbers(s)
    ]
    allowed += list(CONSTANTS)
    for _, _, sentence in items:
        assert len(_sentences(f"{sentence} [E1]")) == 1, sentence
        for number in extract_numbers(sentence):
            assert any(numbers_match(number, a) for a in allowed), (number, sentence)


@pytest.mark.parametrize("language", ["tr", "en"])
def test_agreement_sentences_name_the_counts_and_the_hit_rates(language):
    arguments = {"ticker": "ASELS", "start": "2021-01-01", "end": "2022-06-30"}
    analysis = _analysis([("indicator_agreement", arguments)], language=language)
    (call,) = analysis.tool_calls
    text = " ".join(sentence for _, _, sentence in pe.planned_items(call, language))
    out = call.output
    assert f"{out['counts']['disagreement']} " in text
    rsi20 = next(r for r in out["horizons"][-1]["indicators"] if r["indicator"] == "RSI")
    assert pe._pct(rsi20["hit_pct_disagreement"], language) in text
    assert pe._pct(out["horizons"][-1]["base_rate_pct"], language) in text


@pytest.mark.parametrize("language", ["tr", "en"])
def test_window_sentences_name_the_best_window(language):
    arguments = {
        "tickers": ["ASELS"],
        "periods": [{"label": "a", "start": "2021-01-01", "end": "2021-12-31"}],
        "measures": ["BEST_WINDOW", "WORST_WINDOW"],
        "window_days": 20,
    }
    analysis = _analysis([("window_stats", arguments)], language=language)
    (call,) = analysis.tool_calls
    text = " ".join(sentence for _, _, sentence in pe.planned_items(call, language))
    best = call.output["results"][0]["best_window"]
    assert best["start_date"] in text and best["end_date"] in text
    assert pe._pct(best["pct"], language) in text
    assert pe._pct(call.output["results"][0]["worst_window"]["pct"], language) in text


@pytest.mark.parametrize("language", ["tr", "en"])
def test_window_move_sentence_names_the_indicator_state_at_both_ends(language):
    # G-33: RSI, %B and the volume ratio at the low and the high, the mean volume ratio
    arguments = {
        "tickers": ["ASELS"],
        "periods": [{"label": "a", "start": "2021-01-01", "end": "2021-12-31"}],
        "measures": ["RISE_FROM_LOW"],
    }
    analysis = _analysis([("window_stats", arguments)], language=language)
    (call,) = analysis.tool_calls
    items = pe.planned_items(call, language)
    move = call.output["results"][0]["rise_from_low"]
    (state,) = [text for key, _, text in items if key.endswith("rise_from_low.state")]
    for end in ("at_low", "at_high"):
        for value in move[end].values():
            assert pe._num(value, language) in state
    assert pe._num(move["mean_volume_ratio"], language) in state
    assert "RSI(14)" in state and "%B" in state
    assert (move["high_date"] in state) and (move["low_date"] in state)
    allowed = collect_numbers(call.output) + list(CONSTANTS)
    for number in extract_numbers(state):
        assert any(numbers_match(number, a) for a in allowed), (number, state)


@pytest.mark.parametrize(
    ("language", "word"),
    [
        ("tr", "çıkış koşulu, ertesi gün açılışında"),
        ("en", "exit condition, at the next day's open"),
    ],
)
def test_next_open_exits_are_named_in_the_trade_sentence(language, word):
    arguments = {
        "ticker": "ASELS",
        "periods": [{"label": "a", "start": "2021-01-01", "end": "2022-06-30"}],
        "conditions": [{"series": "CLOSE", "op": ">", "value_series": "CHANNEL_HIGH_20"}],
        "match": "ALL",
        "entry": "NEXT_OPEN",
        "hold_days": 100,
        "exit_conditions": [{"series": "CLOSE", "op": "<", "value_series": "CHANNEL_LOW_10"}],
        "exit_timing": "NEXT_OPEN",
    }
    analysis = _analysis([("backtest_rule", arguments)], language=language)
    (call,) = analysis.tool_calls
    trades = [
        t for t in call.output["periods"][0]["trades"] if t["exit_reason"] == "EXIT_CONDITION"
    ]
    assert trades
    text = " ".join(sentence for _, _, sentence in pe.planned_items(call, language))
    assert word in text


def _indicator_texts(fields, language="tr"):
    from .test_planned_tools import P

    arguments = {"ticker": "ASELS", "periods": P, "at": "PERIOD_END", "fields": fields}
    (call,) = _analysis([("indicator_values", arguments)], language=language).tool_calls
    return [text for field, _, text in pe.planned_items(call, language) if field != "definition"]


@pytest.mark.parametrize("language", ["tr", "en"])
def test_indicator_summary_follows_the_requested_fields(language):
    # G-31: a summary line about an indicator the call did not ask for is not evidence
    price = " ".join(_indicator_texts(["CLOSE", "SMA_50"], language))
    assert "RSI(14)" not in price
    assert ("bandın" not in price) if language == "tr" else ("band" not in price)
    # the regime line (SMA200) and the volume peak stay: short context for a "why" part
    assert "SMA200" in price
    assert ("hacmin" in price) if language == "tr" else ("volume" in price)
    rsi = " ".join(_indicator_texts(["RSI_14"], language))
    assert "RSI(14)" in rsi
    assert ("bandın" not in rsi) if language == "tr" else ("band" not in rsi)
    assert "SMA200" in rsi
    band = " ".join(_indicator_texts(["BB_LOWER", "CLOSE"], language))
    assert "RSI(14)" not in band
    assert ("alt bandın altında" in band) if language == "tr" else ("lower band" in band)


def test_indicator_summary_is_whole_when_every_indicator_is_asked():
    text = " ".join(_indicator_texts(["RSI_14", "BB_PERCENT_B", "SMA_200", "VOLUME_RATIO_20"]))
    for fragment in (
        "RSI(14) en yüksek",
        "70'in üzerinde",
        "alt bandın altında",
        "SMA200",
        "hacmin",
    ):
        assert fragment in text


# --- G-36: window_stats outputs added to the sentences only ---------------------------------
def _dd_row(recovery):
    return {
        "ticker": "AAA",
        "label": "p1",
        "max_drawdown": {
            "pct": -25.0,
            "peak_date": "2024-01-02",
            "peak_close": 12.0,
            "trough_date": "2024-01-03",
            "trough_close": 9.0,
            "recovery_date": recovery,
        },
        "volatility_pct": 41.27,
    }


@pytest.mark.parametrize(
    ("language", "back", "not_back"),
    [
        ("tr", "zirve kapanışına 2024-01-08 tarihinde döndü", "zirve kapanışına dönmedi"),
        ("en", "closed back at the peak on 2024-01-08", "did not close back at the peak"),
    ],
)
def test_the_drawdown_sentence_names_the_recovery(language, back, not_back):
    (dd,) = [
        i
        for i in pe._window_items({"results": [_dd_row("2024-01-08")]}, language)
        if i[0].endswith(".max_drawdown")
    ]
    assert back in dd[2]
    (dd,) = [
        i
        for i in pe._window_items({"results": [_dd_row(None)]}, language)
        if i[0].endswith(".max_drawdown")
    ]
    assert not_back in dd[2]


@pytest.mark.parametrize("language", ["tr", "en"])
def test_volatility_has_its_own_sentence(language):
    items = pe._window_items({"results": [_dd_row(None)]}, language)
    (vol,) = [i for i in items if i[0] == "results[AAA|p1].volatility_pct"]
    assert vol[1] == 41.27 and pe._pct(41.27, language) in vol[2]
    assert "252" not in vol[2]  # a sentence holds only the output's numbers


def test_no_volatility_sentence_without_a_value():
    row = {**_dd_row(None), "volatility_pct": None}
    assert not [i for i in pe._window_items({"results": [row]}, "tr") if "volatility" in i[0]]


def test_two_excess_items_against_one_benchmark_get_distinct_keys():
    out = {
        "excess": [
            {"period": "p1", "ticker": "AAA", "versus": "XU100", "excess_pp": 10.0},
            {"period": "p1", "ticker": "BBB", "versus": "XU100", "excess_pp": -10.0},
        ]
    }
    keys = [key for key, _, _ in pe._window_items(out, "tr")]
    assert keys == ["excess[p1|AAA|XU100]", "excess[p1|BBB|XU100]"]


def test_window_stats_schema_text_is_unchanged():
    """G-36 adds outputs only: the tool-calling prompt stays byte for byte (K-176)."""
    import hashlib
    import json

    from bist_harness.tools.schemas import to_ollama_tools

    tools = to_ollama_tools(("window_stats",), planned=True)
    digest = hashlib.sha256(json.dumps(tools, sort_keys=True).encode()).hexdigest()
    assert digest[:16] == "5da5d26e7c3d04c7"


# --- 7 Dec live test (PGSUS divergence): the divergence rows a sub-question sees follow its
# period, and the cap counts a line shared by several sub-questions once.
DIV_WIDE = (
    "find_divergences",
    {"ticker": "ASELS", "start": "2019-01-01", "end": "2023-12-31", "side": "BEARISH"},
)


def _div_dates(evidence, labels) -> set[str]:
    by_label = {e.label: e for e in evidence}
    return {
        by_label[label].field[len("checked[") : -1]
        for label in labels
        if by_label[label].tool == "find_divergences"
        and by_label[label].field.startswith("checked[")
    }


def _whole(out) -> tuple[dict, ...]:
    return ({"label": "p1", "start": out["start"], "end": out["end"]},)


def test_a_whole_period_subquestion_sees_only_the_divergence_candidates():
    analysis = _analysis([DIV_WIDE])
    _link(analysis, {"S1": [1]})
    out = analysis.tool_calls[0].output
    plan = _plan(SubQuestion("S1", "adaylar?", "PATTERN", ("ASELS",), _whole(out)))
    evidence, groups = pe.planned_evidence(analysis, plan, language="tr")
    candidates = {c["date"] for c in out["candidates"]}
    assert candidates and len(candidates) < out["checked_count"]  # the data has both kinds
    assert _div_dates(evidence, groups["S1"]) == candidates
    fields = {e.field for e in evidence if e.label in groups["S1"]}
    assert {"candidate_count", "definition"} <= fields
    for labels in groups.values():  # a dropped pivot line goes to no other group
        assert _div_dates(evidence, labels) <= candidates


def test_a_narrow_period_subquestion_sees_every_pivot_of_its_period():
    analysis = _analysis([DIV_WIDE])
    _link(analysis, {"S1": [1], "S3": [1]})
    out = analysis.tool_calls[0].output
    pivot = next(r for r in out["checked"] if r["reason"] != "CANDIDATE")
    year, month = int(pivot["date"][:4]), int(pivot["date"][5:7])
    last = calendar.monthrange(year, month)[1]
    narrow = (
        {"label": "p1", "start": f"{pivot['date'][:7]}-01", "end": f"{pivot['date'][:7]}-{last}"},
    )
    plan = _plan(
        SubQuestion("S1", "adaylar?", "PATTERN", ("ASELS",), _whole(out)),
        SubQuestion("S3", "o ayın tepesi uyumsuzluk muydu?", "PATTERN", ("ASELS",), narrow),
    )
    evidence, groups = pe.planned_evidence(analysis, plan, language="tr")
    in_month = {r["date"] for r in out["checked"] if r["date"][:7] == pivot["date"][:7]}
    assert pivot["date"] in _div_dates(evidence, groups["S3"])
    assert _div_dates(evidence, groups["S3"]) == in_month


def test_the_cap_counts_a_call_shared_by_subquestions_once():
    scan = (
        "scan_events",
        {
            "ticker": "ASELS",
            "periods": [
                {"label": f"y{y}", "start": f"{y}-01-01", "end": f"{y}-12-31"}
                for y in (2020, 2021, 2022, 2023)
            ],
            "conditions": [{"series": "RSI_14", "op": "<", "value": 55}],
            "match": "ALL",
            "forward_days": [5, 20],
        },
    )
    analysis = _analysis([scan])
    _link(analysis, {"S1": [1], "S2": [1]})
    plan = _plan(
        SubQuestion("S1", "olaylar?", "EVENTS", ("ASELS",), ()),
        SubQuestion("S2", "olaylardan sonra?", "EVENTS", ("ASELS",), ()),
    )
    evidence, groups = pe.planned_evidence(analysis, plan, language="tr")
    call = analysis.tool_calls[0]
    lines = [e.label for e in evidence if e.result_id == call.result_id]
    assert len(lines) <= pe.MAX_LINES < 2 * len(lines)  # counted twice it would be cut
    assert groups["S1"] == groups["S2"] == lines


def test_an_events_subquestion_with_a_divergence_list_drops_the_indicator_summary():
    """The divergence lines carry each candidate's forward return; the indicator summary a
    per-state turn linked to the sub-question adds nothing to "each candidate's return"."""
    analysis = _analysis([CALLS[1], DIV_WIDE])
    _link(analysis, {"S4": [1, 2]})
    plan = _plan(SubQuestion("S4", "her adayın getirisi?", "EVENTS", ("ASELS",), ()))
    evidence, groups = pe.planned_evidence(analysis, plan, language="tr")
    by_label = {e.label: e for e in evidence}
    assert {by_label[label].tool for label in groups["S4"]} == {"find_divergences"}


def test_every_divergence_candidate_gets_a_line_beyond_the_listed_pivots():
    analysis = _analysis([DIV_WIDE])
    (call,) = analysis.tool_calls
    listed = {r["date"] for r in call.output["checked"]}
    unlisted = [c for c in call.output["candidates"] if c["date"] not in listed]
    assert unlisted  # the tool lists 40 pivots; the synthetic data has candidates after them
    texts = {key: text for key, _, text in pe.planned_items(call, "tr")}
    for c in unlisted:
        assert f"aday {c['date']}" in texts[f"checked[{c['date']}]"]
