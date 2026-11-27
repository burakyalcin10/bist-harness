"""Macro and contextual evidence integration report (EC-037, design 4.3).

Synthetic data only; the real-data check is marked ``real_data``.
"""

from __future__ import annotations

import hashlib
import os

import numpy as np
import pandas as pd
import pytest

from bist_harness.backtest.periods import DISCOVERY
from bist_harness.data.peers import PeerGroup
from bist_harness.harness import validator
from bist_harness.mcp_server import server
from bist_harness.reports import common
from bist_harness.reports import macro_context as mc
from bist_harness.speech import features
from tests.golden_snapshot import speech_row, write_speech
from tests.synth import ohlcv

DAYS = 1650  # 2020-01-02 to mid-2026: the data end lies in the test period
CALENDAR = pd.date_range("2020-01-02", periods=DAYS, freq="B")


def _fx() -> pd.DataFrame:
    rng = np.random.default_rng(5)
    level = 6.0 * np.exp(np.cumsum(rng.normal(0.001, 0.01, DAYS)))
    return pd.DataFrame({"USDTRY": level, "EURTRY": level * 1.1}, index=CALENDAR)


def _cpi() -> pd.DataFrame:
    periods = pd.date_range("2019-12-31", periods=80, freq="ME")
    annual = np.linspace(10.0, 80.0, len(periods))
    return pd.DataFrame(
        {
            "period": periods,
            "annual_pct": annual,
            "monthly_pct": 1.0,
            "published": periods + pd.Timedelta(days=3),
        }
    )


def _policy() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "effective_date": pd.to_datetime(
                ["2019-06-01", "2020-09-25", "2021-09-24", "2023-06-23", "2024-12-27"]
            ),
            "rate": [12.0, 10.25, 18.0, 15.0, 47.5],
        }
    )


def _fed() -> pd.DataFrame:
    return pd.DataFrame(
        {"effective_date": pd.to_datetime(["2020-03-16"]), "lower": [0.0], "upper": [0.25]}
    )


def _disclosures() -> pd.DataFrame:
    days = pd.to_datetime(["2025-01-02 10:00", "2025-06-03 12:00", "2026-02-10 09:00"])
    return pd.DataFrame(
        {
            "ticker": ["AAA", "AAB", "AAA"],
            "published_at": days,
            "category": ["x", "x", "x"],
            "subject": ["s", "s", "s"],
            "summary": ["", "", ""],
            "disclosure_index": [1, 2, 3],
            "url": ["", "", ""],
            "topic": ["dividend", "other", "dividend"],
        }
    )


@pytest.fixture
def speech_data(monkeypatch, tmp_path):
    csv_path, speech_dir = write_speech(tmp_path / "speech-data")
    monkeypatch.setattr(server, "APPROVED_VIDEOS", csv_path)
    monkeypatch.setattr(server, "SPEECH_DIR", speech_dir)
    return csv_path


def _record(experiment: str, *items: tuple[str, bool]) -> dict:
    return {
        "experiment": experiment,
        "evidence": [
            {"label": f"E{i}", "tool": tool, "committed": committed}
            for i, (tool, committed) in enumerate(items, start=1)
        ],
    }


def _inputs(speech_dir_ready: bool = True) -> mc.Inputs:
    sectors = {
        "Alpha": PeerGroup("Alpha", ("AAA", "AAB", "AAC"), ("AAR",)),
        "Beta": PeerGroup("Beta", ("BBA", "BBB", "BBC"), ("BBR",)),
    }
    closes, histories, groups = {}, {}, {}
    for seed, group in enumerate(sectors.values(), start=1):
        for offset, member in enumerate(group.members):
            frame = ohlcv(DAYS, seed=10 * seed + offset)
            closes[member] = frame["Close"]
            if member in group.universe:
                histories[member] = frame
        groups.update({ticker: group for ticker in group.universe})
    for ticker in ("THYAO", "FROTO", "TUPRS"):
        frame = ohlcv(DAYS, seed=len(ticker) + ord(ticker[0]))
        closes[ticker] = frame["Close"]
        histories[ticker] = frame
    sources, outputs, unavailable = {}, {}, None
    if speech_dir_ready:
        sources, outputs, unavailable = mc.speech_inputs()
    return mc.Inputs(
        histories=histories,
        closes=closes,
        groups=groups,
        benchmark=ohlcv(DAYS, seed=99)["Close"],
        macro={"fx": _fx(), "policy_rate": _policy(), "fed_target": _fed(), "cpi": _cpi()},
        disclosures=_disclosures(),
        sources=sources,
        speech=outputs,
        speech_unavailable=unavailable,
        records={
            "bist-r16-e2": [
                _record("D", ("get_macro_context", True), ("get_news_events", False)),
                _record("E", ("get_macro_context", True), ("get_news_events", True)),
            ]
        },
    )


@pytest.fixture
def built(speech_data):
    inputs = _inputs()
    return inputs, mc.build(inputs)


def test_layer_table_lists_every_layer_with_substitutions():
    rows = mc.layer_rows(
        {"fx": _fx(), "policy_rate": _policy(), "fed_target": _fed(), "cpi": _cpi()},
        _disclosures(),
        {},
    )
    assert [r["layer"] for r in rows] == ["fx", "policy_rate", "fed_target", "cpi", "kap", "speech"]
    assert set(rows[0]) == {
        "layer", "source", "first", "last", "rows", "alignment", "substitution", "known_gaps"
    }  # fmt: skip
    fx = " ".join(str(v) for v in rows[0].values())
    assert "Yahoo" in fx and "instead of EVDS" in fx
    assert "TCMB table of TÜİK figures" in " ".join(str(v) for v in rows[3].values())
    assert rows[3]["rows"] == 80


def test_layer_table_marks_a_missing_series():
    rows = mc.layer_rows({}, None, {})
    assert [r["rows"] for r in rows] == [0, 0, 0, 0, 0, 0]
    assert all("not available" in r["known_gaps"] for r in rows[:5])


def test_fx_regime_uses_the_previous_day_and_discovery_terciles():
    fx = _fx()
    regime = mc.fx_regime(fx, CALENDAR)
    change = (fx["USDTRY"] / fx["USDTRY"].shift(20) - 1) * 100
    day = CALENDAR[300]
    previous = CALENDAR[299]
    label_now = regime[day]
    # the label of day t is the label the change of day t-1 would get: the series is the
    # same one shifted by a day, so day t equals what day t-1's change would give
    discovery = regime.loc[DISCOVERY[0] : DISCOVERY[1]].dropna()
    lows = change.loc[: pd.Timestamp(DISCOVERY[1])].dropna()
    assert label_now in {"low", "mid", "high"}
    first_valid = regime.dropna().index[0]
    assert first_valid == CALENDAR[20 + 1]  # 20 observations, then one day later
    counts = discovery.value_counts()
    third = len(discovery) / 3
    assert all(abs(counts[label] - third) <= 1 for label in ("low", "mid", "high"))
    assert previous in change.index and len(lows) > 0


def test_fx_regime_without_data_is_none():
    assert mc.fx_regime(pd.DataFrame(), CALENDAR).isna().all()
    assert mc.fx_regime(_fx().drop(columns="USDTRY"), CALENDAR).isna().all()


def test_cpi_regime_uses_only_published_figures():
    cpi = pd.DataFrame(
        {
            "period": pd.to_datetime(["2020-01-31", "2020-02-29"]),
            "annual_pct": [15.0, 25.0],
            "monthly_pct": [1.0, 1.0],
            "published": pd.to_datetime(["2020-02-03", "2020-03-03"]),
        }
    )
    calendar = pd.date_range("2020-02-01", "2020-03-10", freq="B")
    regime = mc.cpi_regime(cpi, calendar)
    assert regime[pd.Timestamp("2020-03-02")] == "below 20%"  # day before the release
    assert regime[pd.Timestamp("2020-03-03")] == "20–50%"
    assert regime[pd.Timestamp("2020-02-03")] == "below 20%"
    before = mc.cpi_regime(cpi, pd.date_range("2020-01-27", "2020-02-02", freq="B"))
    assert before.isna().all()
    assert mc.CPI_BANDS[2][2] == "above 50%"


def test_regime_breakdown_flags_small_samples():
    days = CALENDAR[:12]
    events = pd.DataFrame({"date": days, "value": np.arange(12) - 4.0})
    regimes = pd.Series("rising", index=CALENDAR)
    rows = mc.regime_breakdown(events, date_column="date", value_column="value", regimes=regimes)
    assert len(rows) == 1 and rows[0]["n"] == 12
    assert rows[0]["note"] == mc.sample_warning(12)
    assert rows[0]["positive_share"] == pytest.approx(7 / 12 * 100, abs=0.1)
    big = pd.DataFrame({"date": CALENDAR[:40], "value": 1.0})
    again = mc.regime_breakdown(big, date_column="date", value_column="value", regimes=regimes)
    assert again[0]["note"] == ""


def test_regime_tables_use_discovery_only():
    events = pd.DataFrame({"date": CALENDAR, "value": 1.0})
    regimes = pd.Series("rising", index=CALENDAR)
    rows = mc.regime_breakdown(events, date_column="date", value_column="value", regimes=regimes)
    inside = ((CALENDAR >= DISCOVERY[0]) & (CALENDAR <= DISCOVERY[1])).sum()
    assert rows[0]["n"] == inside
    inputs = _inputs(speech_dir_ready=False)
    tables = mc.event_tables(inputs)
    assert tables and all(len(t) for t in tables.values())
    for table in tables.values():
        assert pd.to_datetime(table["date"]).max() <= pd.Timestamp(DISCOVERY[1])


def test_group_relative_returns_are_equal_weight_minus_the_index():
    index = pd.date_range("2022-01-03", periods=6, freq="B")
    closes = {
        "FROTO": pd.Series([100, 110, 110, 110, 110, 110.0], index=index),
        "TOASO": pd.Series([100, 100, 100, 100, 100, 100.0], index=index),
    }
    benchmark = pd.Series([100.0] * 6, index=index)
    regimes = pd.Series(["low", "low", "high", "high", "high", "high"], index=index)
    rows = mc.group_relative_returns(
        closes, benchmark, regimes, groups={"exporters": ("FROTO", "TOASO", "MISSING")}
    )
    by = {r["regime"]: r for r in rows}
    assert by["low"]["days"] == 1  # the first day has no return
    assert by["low"]["mean_bp"] == pytest.approx(500.0)  # (10% + 0%) / 2
    assert by["high"]["mean_bp"] == pytest.approx(0.0)
    assert {r["group"] for r in rows} == {"exporters"}


def test_fx_groups_are_fixed_in_advance():
    assert mc.FX_GROUPS["exporters"] == (
        "FROTO", "TOASO", "ARCLK", "EREGL", "KRDMD", "SASA", "THYAO", "PGSUS"
    )  # fmt: skip
    assert mc.FX_GROUPS["importers"] == ("TUPRS", "PETKM", "ENJSA", "AKSEN", "GUBRF")
    assert set(mc.FX_GROUPS["banking"]) >= {"AKBNK", "GARAN", "ISCTR", "YKBNK"}


def test_kap_coverage_counts():
    coverage = mc.kap_coverage(_disclosures())
    assert {r["year"]: r["disclosures"] for r in coverage["by_year"]} == {2025: 2, 2026: 1}
    assert coverage["by_ticker"][0] == {"ticker": "AAA", "disclosures": 2}
    assert {r["topic"]: r["disclosures"] for r in coverage["by_topic"]} == {
        "dividend": 2,
        "other": 1,
    }


def test_kap_section_is_labelled_not_preregistered(built):
    _, report = built
    text = report.render()
    heading = next(h for h in text.splitlines() if h.startswith("## ") and "KAP" in h)
    assert common.PREREG_NOTE in heading


def test_evidence_flow_counts_committed_and_observed():
    records = [
        _record("D", ("get_macro_context", True), ("get_news_events", False)),
        _record("D", ("get_news_events", False)),
        _record("E", ("get_macro_context", True), ("get_stock_history", True)),
        _record("A", ("get_macro_context", True)),
    ]
    rows = mc.evidence_flow(records)
    by = {(r["experiment"], r["tool"]): r for r in rows}
    assert len(rows) == 6  # D and E, three tools
    assert by[("D", "get_macro_context")] == {
        "experiment": "D", "tool": "get_macro_context", "items": 1, "committed": 1, "observed": 0
    }  # fmt: skip
    assert (by[("D", "get_news_events")]["items"], by[("D", "get_news_events")]["observed"]) == (
        2,
        2,
    )
    assert by[("E", "get_speech_features")]["items"] == 0
    assert all(r["experiment"] in ("D", "E") for r in rows)


def test_load_records_without_files_is_empty(tmp_path):
    assert mc.load_records(tmp_path, runs={"m": "eval-1"}) == {"m": []}


def test_load_records_reads_the_pinned_run_not_the_latest(tmp_path):
    for stamp, experiment in (("eval-1", "D"), ("eval-2", "E")):
        folder = tmp_path / "m" / stamp
        folder.mkdir(parents=True)
        (folder / "records.jsonl").write_text(
            f'{{"experiment": "{experiment}"}}' + chr(10), "utf-8"
        )
    # a later eval-3 written under the model folder must not change the report
    later = tmp_path / "m" / "eval-3"
    later.mkdir()
    (later / "records.jsonl").write_text('{"experiment": "X"}' + chr(10), "utf-8")
    assert mc.load_records(tmp_path, runs={"m": "eval-1"})["m"] == [{"experiment": "D"}]


def test_the_pinned_runs_are_named_in_the_settings_section(speech_data):
    text = mc.build(_inputs()).render()
    settings = text.split("## 2.")[0]
    for model, run in mc.EVAL_RUNS.items():
        assert model in settings and run in settings


def test_report_without_records_says_so(speech_data):
    inputs = _inputs()
    empty = mc.Inputs(**{**inputs.__dict__, "records": {"bist-r16-e2": []}})
    assert "records not available on this machine" in mc.build(empty).render()


def test_speech_section_says_opinion_is_context_not_fact(built):
    inputs, report = built
    text = report.render()
    assert "Expert opinion is contextual evidence, not ground truth" in text
    assert "WER" in text and "unverifiable" in text
    for lexicon in (features.HAWKISH, features.DOVISH, features.UNCERTAINTY):
        for word in lexicon:
            assert f"`{word}`" in text, word
    assert "audio" in text and "not video" in text
    assert "instructor" in text
    assert inputs.sources and inputs.speech


def test_speech_section_without_sources_says_so(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "APPROVED_VIDEOS", tmp_path / "missing.csv")
    sources, outputs, unavailable = mc.speech_inputs()
    assert (sources, outputs) == ({}, {})
    assert unavailable == server.SPEECH_LIST_UNAVAILABLE
    inputs = mc.Inputs(
        **{**_inputs(speech_dir_ready=False).__dict__, "speech_unavailable": unavailable}
    )
    text = mc.build(inputs).render()
    assert "no approved source" in text
    assert server.SPEECH_LIST_UNAVAILABLE in text
    assert "Expert opinion is contextual evidence, not ground truth" in text
    section = text[text.index(". Speech") :]
    assert "| source_id" not in section


def test_speech_inputs_call_the_tool_once_per_source(monkeypatch, tmp_path):
    csv_path, speech_dir = write_speech(tmp_path / "s", rows=[speech_row(), speech_row("VID-002")])
    monkeypatch.setattr(server, "APPROVED_VIDEOS", csv_path)
    monkeypatch.setattr(server, "SPEECH_DIR", speech_dir)
    calls = []
    real = server.get_speech_features
    monkeypatch.setattr(server, "get_speech_features", lambda s: calls.append(s) or real(s))
    sources, outputs, unavailable = mc.speech_inputs()
    assert sorted(calls) == ["VID-001", "VID-002"] == sorted(outputs) == sorted(sources)
    assert unavailable is None


def test_report_is_deterministic(speech_data):
    first = mc.build(_inputs()).render().encode("utf-8")
    second = mc.build(_inputs()).render().encode("utf-8")
    assert hashlib.sha256(first).hexdigest() == hashlib.sha256(second).hexdigest()


def test_report_carries_no_advice_language(built):
    _, report = built
    assert validator.advice_language(report.render()) == []


def test_report_sections_and_limitations(built):
    _, report = built
    text = report.render()
    assert "no tense guard" in text
    assert "nearest keyword" in text
    assert "Turkish" in text and "partial" in text
    assert common.EXPLORATORY_NOTE in text


def test_cli_knows_every_report():
    from bist_harness.reports import __main__ as cli

    assert list(cli.CHOICES) == ["1", "2", "3", "4", "backtest", "macro", "ml", "all"]
    assert cli.REPORTS["macro"] is mc.generate


@pytest.mark.skipif(os.environ.get("BIST_REAL_DATA") != "1", reason="real data only")
@pytest.mark.real_data
def test_real_report_is_deterministic(tmp_path):
    digests = []
    for name in ("a", "b"):
        path = mc.generate(tmp_path / name)
        digests.append(hashlib.sha256(path.read_bytes()).hexdigest())
    assert digests[0] == digests[1]
    text = path.read_text(encoding="utf-8")
    assert validator.advice_language(text) == []
    assert "Expert opinion is contextual evidence, not ground truth" in text


# ---- fix round 1 ---------------------------------------------------------------------


def test_daily_return_tables_use_policy_and_cpi_regimes_of_the_previous_bar():
    calendar = CALENDAR[:1300]
    policy = mc.scenario1.policy_rate_regime(_policy(), calendar)
    day = pd.Timestamp("2021-09-24")  # a policy hike takes effect on this day
    previous = calendar[calendar.get_loc(day) - 1]
    assert (policy[day], policy[previous]) == ("rising", "not rising")
    regimes = {
        mc.POLICY_KEY: policy,
        mc.FX_KEY: mc.fx_regime(_fx(), calendar),
        mc.CPI_KEY: mc.cpi_regime(_cpi(), calendar),
    }
    same_day = mc.regimes_for(mc.S2_TITLE, regimes)
    assert same_day[mc.POLICY_KEY][day] == "not rising"  # the decision does not relabel day t
    assert same_day[mc.POLICY_KEY][calendar[500]] == regimes[mc.POLICY_KEY][calendar[499]]
    assert same_day[mc.CPI_KEY].iloc[1:].tolist() == regimes[mc.CPI_KEY].iloc[:-1].tolist()
    assert same_day[mc.FX_KEY] is regimes[mc.FX_KEY]  # FX already looks at day t-1
    later = mc.regimes_for(mc.S1_TITLE, regimes)
    assert later[mc.POLICY_KEY][day] == "rising"  # windows that start after the close stay


def test_report_states_the_alignment_rule_per_table(built):
    _, report = built
    text = report.render()
    assert text.count("Regime alignment: previous bar") >= 1
    assert "Regime alignment: same day" in text
    assert "previous bar" in text[text.index("Interpretation and limits") :]


PROBE_RECORDS = [
    {
        "question_id": "SP-01",
        "intent": {"scenario": "NEWS_CONTEXT"},
        "outcome": "WATCH",
        "tool_calls": [
            {"tool": "get_speech_features", "allowed": False, "source": "model"},
            {"tool": "get_speech_features", "allowed": True, "source": "model"},
            {"tool": "get_news_events", "allowed": True, "source": "harness"},
        ],
        "evidence": [
            {"tool": "get_speech_features", "committed": True},
            {"tool": "get_speech_features", "committed": False},
            {"tool": "get_news_events", "committed": True},
        ],
    },
    {
        "question_id": "SP-05",
        "intent": {"scenario": "MACRO_CONTEXT"},
        "outcome": "ANALYSIS_UNSAFE",
        "tool_calls": [],
        "evidence": [],
    },
]


def test_probe_rows_count_calls_and_committed_speech_items():
    rows = mc.probe_rows(PROBE_RECORDS)
    assert rows[0] == {
        "question": "SP-01",
        "scenario": "NEWS_CONTEXT",
        "model": "1 allowed, 1 rejected",
        "harness": "0 allowed, 0 rejected",
        "committed": 1,
        "outcome": "WATCH",
    }
    assert rows[1]["model"] == "0 allowed, 0 rejected" and rows[1]["committed"] == 0


def test_load_probe_takes_the_newest_rehearsal_file(tmp_path):
    assert mc.load_probe(tmp_path / "none") == []
    for stamp, question in (("rehearsal-1", "SP-01"), ("rehearsal-2", "SP-02")):
        folder = tmp_path / stamp
        folder.mkdir()
        (folder / "rehearsal.jsonl").write_text(f'{{"question_id": "{question}"}}\n', "utf-8")
    assert mc.load_probe(tmp_path) == [{"question_id": "SP-02"}]


def test_speech_section_describes_k109_and_labels_the_probe_table(speech_data):
    inputs = _inputs()
    text = mc.build(mc.Inputs(**{**inputs.__dict__, "probe": PROBE_RECORDS})).render()
    assert "K-109" in text and "NEWS_CONTEXT" in text and "approved list" in text
    assert "Speech probe records (not part of experiments D/E)" in text
    assert "| SP-01 | NEWS_CONTEXT |" in text
    absent = mc.build(inputs).render()
    assert "speech probe records not available on this machine" in absent


def test_k109_paragraph_says_the_harness_tops_up_only_when_the_model_did_not_call(speech_data):
    text = mc.build(_inputs()).render()
    assert "only when the model did not call the named source itself" in text
    assert "the harness itself calls" not in text


def test_the_settings_values_form_one_list(speech_data):
    # re-review N3: the pinned-run sentence sat between two bullets and split the list
    settings = mc.build(_inputs()).render().split("## 1. Settings")[1].split("The FX groups")[0]
    lines = [line for line in settings.strip().splitlines()]
    assert lines and all(line.startswith("- ") for line in lines), lines
