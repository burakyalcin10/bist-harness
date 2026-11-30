"""The evidence builder: templated sentences E1..En and the committed evidence set (EC-043).

The tool outputs are the golden outputs of the contract tests, so the sentences are built
from the real output shapes. No model, network or data folder is involved.
"""

import copy
import json
import re
import string
from pathlib import Path

import pytest

from bist_harness.eval.number_check import dates_in, extract_numbers, numbers_match
from bist_harness.harness import evidence as ev
from bist_harness.harness import session
from bist_harness.harness.evidence import TEMPLATES, build_evidence, committed_set
from bist_harness.harness.intent import SCENARIOS
from bist_harness.mcp_server import server as srv

GOLDEN = Path(__file__).parent / "golden"
EVIDENCE_TOOLS = (
    "get_stock_history",
    "get_index_history",
    "calculate_indicators",
    "find_support_resistance",
    "rank_sector_relative_strength",
    "detect_reversal_events",
    "test_weekday_pattern",
    "get_fundamental_metrics",
    "calculate_fundamental_change",
    "get_macro_context",
    "get_news_events",
    "get_speech_features",
    "run_backtest",
)


HARNESS_ONLY_TOOL = "get_preregistered_strategy_results"
# 30 Nov design, Part B: only a sector overview calls it, so the stock-run fixtures above
# leave it out; the template tests below add it.
SECTOR_OVERVIEW_TOOL = "rank_sectors_vs_index"


def golden(tool: str) -> dict:
    return json.loads((GOLDEN / f"{tool}.ok.json").read_text(encoding="utf-8"))


def make_analysis(tools=EVIDENCE_TOOLS, *, scenario="SECTOR_LAGGARD", language="en", outputs=None):
    """An analysis whose calls return the golden outputs (or the given ones)."""
    analysis = session.Analysis(
        analysis_id="AN-test00000001",
        question="test",
        created_at="2026-11-17T00:00:00+00:00",
        model="fake",
        snapshot_id="golden-snapshot",
        adjustments_id="adj00000",
        intent={"scenario": scenario, "language": language},
    )
    for tool in tools:
        output = (outputs or {}).get(tool) or golden(tool)
        session.record_call(analysis, state="X", tool=tool, arguments={}, output=output)
    return analysis


# --- scope: the fields a sentence is allowed to draw from --------------------------------
ROW = re.compile(r"^(\w+)\[(.+?)\]\.(\w+)$")


def template_key(item) -> tuple[str, str]:
    return item.tool, ROW.sub(lambda m: f"{m[1]}.{m[3]}", item.field)


def scope_of(output: dict, field: str) -> dict:
    """Top-level scalars of the output plus the row a bracketed field path points at."""
    scope = {k: v for k, v in output.items() if not isinstance(v, dict | list)}
    match = ROW.match(field)
    if match:
        container, key, _ = match.groups()
        if container in output:
            rows = output[container]
            row = (
                rows[key] if isinstance(rows, dict) else next(r for r in rows if key in r.values())
            )
        else:  # a derived group of rows (speech claims), keyed as the builder keys them
            select = next(f for (_, name), f in ev.ROWS.items() if name == container)
            row = dict(select(output))[key]
        scope.update(row)
        if row.get("topic_rows"):  # the topic list is written as text in the item's language
            scope["topics_text"] = ev._topics_text(row["topic_rows"], "en")
        if row.get("tickers"):  # a ranked sector's members, written out (Part B)
            scope["tickers_text"] = ", ".join(row["tickers"])
    return scope


def placeholders(template: str) -> list[str]:
    return [name for _, name, _, _ in string.Formatter().parse(template) if name]


def allowed_numbers(item, output: dict, language: str) -> list[float]:
    """Numbers of the fields named in the template (strings may carry digits, e.g. 2025Q3)."""
    scope = scope_of(output, item.field)
    numbers: list[float] = []
    for name in placeholders(TEMPLATES[template_key(item)][language]):
        value = scope[name]
        if isinstance(value, bool):
            continue
        if isinstance(value, int | float):
            numbers.append(float(value))
        elif isinstance(value, str):
            numbers.extend(extract_numbers(value))
    return numbers


def items_of(language: str, **kwargs):
    analysis = make_analysis(language=language, **kwargs)
    outputs = {c.tool: c.output for c in analysis.tool_calls}
    return build_evidence(analysis, language=language), outputs


# --- one template per (tool, field), TR and EN -------------------------------------------
def test_every_template_has_a_turkish_and_an_english_sentence():
    assert TEMPLATES
    for key, texts in TEMPLATES.items():
        assert set(texts) == {"tr", "en"}, key
        assert all(texts[lang].strip() for lang in texts), key
        assert key[0] in (*EVIDENCE_TOOLS, HARNESS_ONLY_TOOL, SECTOR_OVERVIEW_TOOL)


def test_every_template_is_used_on_the_golden_outputs():
    items, _ = items_of("en", tools=(*EVIDENCE_TOOLS, SECTOR_OVERVIEW_TOOL))
    # the harness-only reader has no golden output; tests/test_research_evidence.py covers it
    assert {template_key(i) for i in items} == {k for k in TEMPLATES if k[0] != HARNESS_ONLY_TOOL}


@pytest.mark.parametrize("language", ["tr", "en"])
def test_a_sentence_holds_only_the_numbers_of_its_own_field(language):
    items, outputs = items_of(language)
    assert items
    for item in items:
        allowed = allowed_numbers(item, outputs[item.tool], language)
        found = extract_numbers(item.sentence)
        assert len(found) == len(allowed), (item.field, item.sentence)
        for number in found:
            assert any(numbers_match(number, a) for a in allowed), (item.field, item.sentence)
        for number in allowed:
            assert any(numbers_match(f, number) for f in found), (item.field, item.sentence)


@pytest.mark.parametrize("language", ["tr", "en"])
def test_a_sector_overview_sentence_holds_only_its_own_numbers_and_dates(language):
    items, outputs = items_of(language, tools=(SECTOR_OVERVIEW_TOOL,))
    assert items
    for item in items:
        allowed = allowed_numbers(item, outputs[item.tool], language)
        found = extract_numbers(item.sentence)
        assert len(found) == len(allowed), (item.field, item.sentence)
        for number in found:
            assert any(numbers_match(number, a) for a in allowed), (item.field, item.sentence)
        known = set(dates_in(json.dumps(outputs[item.tool])))
        assert set(dates_in(item.sentence)) <= known, item.sentence


@pytest.mark.parametrize("language", ["tr", "en"])
def test_dates_of_a_sentence_come_from_its_output(language):
    items, outputs = items_of(language)
    assert items
    for item in items:
        known = set(dates_in(json.dumps(outputs[item.tool])))
        assert set(dates_in(item.sentence)) <= known, item.sentence


def test_the_field_value_is_copied_from_the_tool_output():
    items, outputs = items_of("en")
    assert items
    for item in items:
        scope = scope_of(outputs[item.tool], item.field)
        assert item.value == scope[item.field.rsplit(".", 1)[-1]], item.field
        assert item.result_id == outputs[item.tool]["result_id"]


def test_turkish_sentence_uses_a_decimal_comma_and_stays_readable_by_the_number_check():
    items, _ = items_of("tr")
    rate = next(i for i in items if i.field == "success_rate_pct")
    assert rate.sentence == (
        "Teknik dönüş olaylarında başarı oranı %80,00 (BOLLINGER_LOWER_TOUCH, ASELS)."
    )
    assert extract_numbers(rate.sentence) == [80.0]
    stock = next(
        i for i in items if i.tool == "get_stock_history" and i.field == "period_return_pct"
    )
    assert "32,80" in stock.sentence and not re.search(r"\d\.\d", stock.sentence)


def test_english_sentence_uses_a_decimal_point():
    items, _ = items_of("en")
    rate = next(i for i in items if i.field == "success_rate_pct")
    assert rate.sentence == (
        "Success rate of the technical reversal events was 80.00% (BOLLINGER_LOWER_TOUCH, ASELS)."
    )


def test_a_sentence_states_the_meaning_of_the_field_with_its_count():
    items, _ = items_of("tr")
    wins = next(i for i in items if i.field == "successful_events")
    assert "10" in wins.sentence and "8" in wins.sentence and "başarılı" in wins.sentence
    items, _ = items_of("en")
    wins = next(i for i in items if i.field == "successful_events")
    assert "8 of the 10" in wins.sentence


def test_a_negative_value_keeps_its_sign():
    items, _ = items_of("en")
    drawdown = next(i for i in items if i.field == "max_drawdown_pct")
    assert extract_numbers(drawdown.sentence) == [-14.17]
    assert not numbers_match(extract_numbers(drawdown.sentence)[0], 14.17)


def test_a_value_with_more_decimals_is_written_at_two_so_a_turkish_comma_is_not_a_thousands_mark():
    assert golden("get_macro_context")["usdtry_start"] == 31.132
    items, _ = items_of("tr", tools=("get_macro_context",))
    assert items
    for item in items:
        assert not re.search(r"\d,\d{3}(?!\d)", item.sentence), item.sentence


def test_a_p_value_keeps_its_four_decimals():
    items, _ = items_of("en")
    p = next(i for i in items if i.field == "p_value")
    assert "0.7196" in p.sentence
    assert numbers_match(extract_numbers(p.sentence)[0], 0.7196)


def test_a_p_value_of_one_is_not_written_with_four_decimals():
    # "1.0000" would be read as the thousands group "1.000" followed by "0".
    items, _ = items_of("en")
    bonferroni = next(i for i in items if i.field == "p_value_bonferroni")
    assert bonferroni.value == 1.0 and "1.00." in bonferroni.sentence
    assert extract_numbers(bonferroni.sentence) == [1.0]


def test_a_boolean_or_text_field_gives_a_sentence_with_only_its_window_number():
    items, _ = items_of("en")
    strong = next(i for i in items if i.field == "sector_strong")
    # only the window is a number here (it names its days); the verdict carries none
    assert extract_numbers(strong.sentence) == [20.0]
    state = next(i for i in items if i.field == "rsi_state")
    assert "neutral" in state.sentence.lower()


# --- missing values, errors, permissions -------------------------------------------------
def test_a_field_with_no_value_gives_no_sentence():
    output = golden("calculate_indicators")
    output["rsi"] = None
    output["rsi_state"] = None
    items, _ = items_of(
        "en", tools=("calculate_indicators",), outputs={"calculate_indicators": output}
    )
    fields = {i.field for i in items}
    assert "rsi" not in fields and "rsi_state" not in fields and "macd" in fields


def test_a_null_value_is_not_written_as_text():
    items, _ = items_of("en")
    assert items
    assert not any("None" in i.sentence or "null" in i.sentence for i in items)


def test_an_error_output_gives_no_evidence():
    error = {"error": {"code": "DATA_UNAVAILABLE", "message": "no data"}}
    items, _ = items_of("en", tools=("run_backtest",), outputs={"run_backtest": error})
    assert items == []


def test_a_call_that_was_not_allowed_gives_no_evidence():
    analysis = make_analysis(("run_backtest",))
    assert build_evidence(analysis, language="en")  # allowed, it has evidence
    analysis.tool_calls[0].allowed = False
    assert build_evidence(analysis, language="en") == []


def test_tools_without_a_template_give_no_evidence():
    analysis = make_analysis(("get_stock_history",))
    session.record_call(
        analysis,
        state="X",
        tool="check_data_quality",
        arguments={},
        output=golden("check_data_quality"),
    )
    assert {i.tool for i in build_evidence(analysis, language="en")} == {"get_stock_history"}


def test_the_same_result_called_twice_is_one_set_of_sentences():
    once = make_analysis(("run_backtest",))
    twice = make_analysis(("run_backtest", "run_backtest"))
    assert build_evidence(once, language="en")
    assert len(build_evidence(twice, language="en")) == len(build_evidence(once, language="en"))


# --- labels and determinism --------------------------------------------------------------
@pytest.mark.parametrize("language", ["tr", "en"])
def test_labels_run_from_e1_without_a_gap(language):
    items, _ = items_of(language)
    assert items
    assert [i.label for i in items] == [f"E{n}" for n in range(1, len(items) + 1)]


def test_the_same_analysis_gives_the_same_list_twice():
    analysis = make_analysis()
    first = build_evidence(analysis, language="en")
    assert first and first == build_evidence(analysis, language="en")
    assert build_evidence(analysis, language="tr") == build_evidence(
        copy.deepcopy(analysis), language="tr"
    )


def test_the_two_languages_give_the_same_labels_fields_and_values():
    en, _ = items_of("en")
    tr, _ = items_of("tr")
    assert en
    assert [(i.label, i.tool, i.field, i.value, i.result_id) for i in en] == [
        (i.label, i.tool, i.field, i.value, i.result_id) for i in tr
    ]
    assert all(a.sentence != b.sentence for a, b in zip(en, tr, strict=True))


# --- warnings are not evidence -----------------------------------------------------------
def test_warnings_are_carried_separately_and_never_become_sentences():
    analysis = make_analysis()
    items = build_evidence(analysis, language="en")
    banned = {"sample_warning", "coverage_warning", "warnings", "flags", "interpretation_flags"}
    assert not banned & {i.field for i in items}
    found = ev.collect_warnings(analysis)
    texts = {w["text"] for w in found}
    assert "Limited sample size" in texts  # sample_warning of the reversal and backtest tools
    assert "UNDERPERFORMS_XU100" in texts  # a backtest flag
    assert "NOT_SIGNIFICANT" in texts  # an interpretation flag
    assert any(t.startswith("NO_DATA") for t in texts)  # a tool warning
    assert all({"tool", "result_id", "text"} <= set(w) for w in found)
    assert ev.DISCLAIMER["en"] in {w["text"] for w in ev.collect_warnings(analysis, language="en")}


def test_a_null_warning_is_not_carried():
    analysis = make_analysis(("get_stock_history",))
    assert [w for w in ev.collect_warnings(analysis) if w["tool"] == "get_stock_history"] == []


# --- the committed evidence set ----------------------------------------------------------
REQUIRED_PER_SCENARIO = {
    "SECTOR_LAGGARD": {
        "sector_median": ("rank_sector_relative_strength", "sector_median_return_pct"),
        "lag_score": ("rank_sector_relative_strength", "members.lag_score_pct"),
        "sector_vs_index": ("rank_sector_relative_strength", "sector_strong"),
        "technical_state": ("calculate_indicators", "rsi_state"),
        "backtest_summary": ("run_backtest", "win_rate_pct"),
    },
    "CALENDAR_PATTERN": {
        "pattern_result": ("test_weekday_pattern", "spread_pct"),
        "significance": ("test_weekday_pattern", "p_value"),
        "backtest_summary": ("run_backtest", "win_rate_pct"),
    },
    "TECHNICAL_REVERSAL": {
        "reversal_stats": ("detect_reversal_events", "success_rate_pct"),
        "technical_state": ("calculate_indicators", "rsi_state"),
        "backtest_summary": ("run_backtest", "win_rate_pct"),
    },
    "FUNDAMENTAL_REACTION": {
        "fundamental_change": ("calculate_fundamental_change", "fundamental_trend"),
        "price_reaction": ("calculate_fundamental_change", "quarters.reaction_5d_pct"),
        "technical_state": ("calculate_indicators", "rsi_state"),
        "backtest_summary": ("run_backtest", "win_rate_pct"),
    },
    "BACKTEST": {
        "backtest_summary": ("run_backtest", "win_rate_pct"),
        "benchmark_comparison": ("run_backtest", "excess_vs_xu100_pct"),
    },
    "PRICE_SUMMARY": {
        "price_change": ("get_stock_history", "period_return_pct"),
        "technical_state": ("calculate_indicators", "rsi_state"),
    },
    "MACRO_CONTEXT": {"macro_context": ("get_macro_context", "policy_rate_end")},
    "NEWS_CONTEXT": {"news_count": ("get_news_events", "total")},
}


def test_every_scenario_is_known_to_the_rules():
    assert set(REQUIRED_PER_SCENARIO) <= set(SCENARIOS)
    guarded = set(SCENARIOS) - set(REQUIRED_PER_SCENARIO)
    assert guarded == {"ADVICE_REQUEST", "PREDICTION_REQUEST", "OUT_OF_SCOPE"}
    items, _ = items_of("en")
    assert items
    for scenario in guarded:
        assert committed_set(items, scenario) == []
        assert ev.missing_requirements(items, scenario) == []


@pytest.mark.parametrize("scenario", sorted(REQUIRED_PER_SCENARIO))
def test_the_committed_set_holds_the_minimum_evidence_of_its_scenario(scenario):
    analysis = make_analysis(scenario=scenario)
    items = build_evidence(analysis, language="en")
    committed = committed_set(items, scenario)
    assert committed
    assert ev.missing_requirements(items, scenario) == []
    keys = {template_key(i) for i in committed}
    for name, key in REQUIRED_PER_SCENARIO[scenario].items():
        assert key in keys, (scenario, name)
    assert all(i.committed for i in committed)
    assert committed == [i for i in items if i.committed]


def test_the_committed_set_of_a_sector_laggard_is_not_everything_observed():
    items = build_evidence(make_analysis(), language="en")
    committed = committed_set(items, "SECTOR_LAGGARD")
    assert {i.tool for i in committed} == {
        "rank_sector_relative_strength",
        "calculate_indicators",
        "run_backtest",
    }
    assert 0 < len(committed) < len(items)


@pytest.mark.parametrize("scenario", sorted(REQUIRED_PER_SCENARIO))
def test_a_missing_kind_of_evidence_is_reported_and_nothing_is_invented(scenario):
    for name, (tool, _) in REQUIRED_PER_SCENARIO[scenario].items():
        tools = tuple(t for t in EVIDENCE_TOOLS if t != tool)
        items = build_evidence(make_analysis(tools, scenario=scenario), language="en")
        committed = committed_set(items, scenario)
        missing = ev.missing_requirements(items, scenario)
        assert name in missing, (scenario, name)
        assert all(i.tool != tool for i in committed)  # nothing from the absent tool
        assert set(committed) <= set(items)  # only items that exist


def test_the_committed_flag_follows_the_scenario_of_the_analysis():
    laggard = build_evidence(make_analysis(scenario="SECTOR_LAGGARD"), language="en")
    price = build_evidence(make_analysis(scenario="PRICE_SUMMARY"), language="en")
    assert {i.label for i in laggard if i.committed} != {i.label for i in price if i.committed}
    assert committed_set(laggard, "SECTOR_LAGGARD") == [i for i in laggard if i.committed]


def test_the_same_analysis_gives_the_same_committed_set_twice():
    analysis = make_analysis()
    first = committed_set(build_evidence(analysis, language="en"), "SECTOR_LAGGARD")
    second = committed_set(build_evidence(analysis, language="en"), "SECTOR_LAGGARD")
    assert first and first == second


def test_a_stock_question_gets_lag_score_sentences_of_study_stocks_only():
    analysis = make_analysis(language="en")
    analysis.intent["ticker"] = "AKBNK"
    items = build_evidence(analysis, language="en")
    assert [i.field for i in items if i.field.endswith("lag_score_pct")] == [
        "members[AKBNK].lag_score_pct"
    ]


def test_a_stock_question_keeps_the_reference_peer_it_names():
    analysis = make_analysis(language="en")
    analysis.intent["ticker"] = "AKBNK"
    analysis.question = "Did AKBNK lag Garanti?"
    items = build_evidence(analysis, language="en")
    assert [i.field for i in items if i.field.endswith("lag_score_pct")] == [
        "members[AKBNK].lag_score_pct",
        "members[GARAN].lag_score_pct",
    ]


def test_a_sector_question_gets_lag_score_sentences_of_every_member():
    items, outputs = items_of("en")
    members = outputs["rank_sector_relative_strength"]["members"]
    fields = [i.field for i in items if i.field.endswith("lag_score_pct")]
    assert fields == [f"members[{m['ticker']}].lag_score_pct" for m in members]


# --- the MCP tool ------------------------------------------------------------------------
@pytest.fixture
def registered(monkeypatch):
    monkeypatch.setattr(srv, "current_snapshot_id", lambda: "golden-snapshot")
    monkeypatch.setattr(srv, "current_adjustments_id", lambda: "adj00000")
    monkeypatch.setattr(srv, "current_layers_id", lambda: "lay00000")
    analysis = make_analysis(language="tr")
    session._LIVE[analysis.analysis_id] = analysis
    yield analysis
    session._LIVE.pop(analysis.analysis_id, None)


def test_the_bundle_tool_returns_evidence_committed_set_warnings_and_versions(registered):
    output = srv.build_evidence_bundle(registered.analysis_id)
    assert "error" not in output, output
    assert re.fullmatch(r"[0-9a-f]{12}", output["result_id"])
    assert output["snapshot_id"] == "golden-snapshot" and output["adjustments_id"] == "adj00000"
    assert output["scenario"] == "SECTOR_LAGGARD" and output["language"] == "tr"
    expected = build_evidence(registered, language="tr")
    assert [e["label"] for e in output["evidence"]] == [i.label for i in expected]
    assert output["evidence"][0]["sentence"] == expected[0].sentence
    assert output["committed_labels"] == [i.label for i in expected if i.committed]
    assert output["missing_requirements"] == []
    assert output["warnings"]
    json.dumps(output, allow_nan=False)


def test_the_bundle_tool_reports_a_missing_requirement(registered):
    registered.tool_calls = [c for c in registered.tool_calls if c.tool != "run_backtest"]
    output = srv.build_evidence_bundle(registered.analysis_id)
    assert output["missing_requirements"] == ["backtest_summary"]


def test_the_bundle_tool_is_deterministic_and_reports_an_unknown_analysis(registered):
    assert srv.build_evidence_bundle(registered.analysis_id) == srv.build_evidence_bundle(
        registered.analysis_id
    )
    assert srv.build_evidence_bundle("AN-unknown")["error"]["code"] == "UNKNOWN_ANALYSIS"


# --- speech claims (EC-017b) -------------------------------------------------------------
def speech_output() -> dict:
    """A speech result with one verified, one contradicted and one unverifiable claim."""
    base = {
        "topic": "interest_rates",
        "unit": "percent",
        "kind": "range",
        "checked_against": "fed_target",
    }
    return {
        "result_id": "speech0000001",
        "source_id": "VID-001",
        "speaker": "Jane Speaker",
        "meeting_date": "2024-09-18",
        "context_only": True,
        "claims": [
            {
                **base,
                "at_s": 12.0,
                "lower": 4.75,
                "upper": 5.0,
                "verification": "verified",
                "sentence": "We lowered the target range for the federal funds rate to 4-3/4 to 5 percent.",
            },
            {
                **base,
                "at_s": 20.0,
                "lower": 5.25,
                "upper": 5.5,
                "verification": "contradicted",
                "sentence": "Some wanted to keep the federal funds rate at 5-1/4 to 5-1/2 percent.",
            },
            {
                "at_s": 31.0,
                "topic": "inflation",
                "unit": "percent",
                "kind": "level",
                "lower": 2.5,
                "upper": 2.5,
                "verification": "unverifiable",
                "checked_against": None,
                "sentence": "Inflation is running at 2.5 percent.",
            },
        ],
    }


def speech_analysis(scenario="NEWS_CONTEXT", language="en"):
    return make_analysis(
        ("get_news_events", "get_speech_features"),
        scenario=scenario,
        language=language,
        outputs={"get_speech_features": speech_output()},
    )


def test_only_verified_speech_claims_are_committed():
    items = build_evidence(speech_analysis(), language="en")
    speech = [i for i in items if i.tool == "get_speech_features"]
    assert len(speech) == 4  # three claims and the claims summary of the transcript facts
    committed = {i.field: i.committed for i in speech}
    assert committed == {
        "verified_claims[12.0].upper": True,
        "other_claims[20.0].sentence": False,
        "other_claims[31.0].sentence": False,
        "transcript[facts].claims_summary": True,
    }
    verified = next(i for i in speech if i.committed)
    assert verified.sentence == (
        "Jane Speaker (2024-09-18) stated a policy rate range of 4.75 to 5.00 percent; "
        "the Federal Reserve target-range series confirms it (context only)."
    )
    others = [i.sentence for i in speech if not i.committed]
    assert "contradicted by the data; context only, not a verified number" in others[0]
    assert "no matching data in the system; context only" in others[1]


def test_speech_sentences_in_turkish_are_context_only_too():
    items = build_evidence(speech_analysis(language="tr"), language="tr")
    speech = [i for i in items if i.tool == "get_speech_features"]
    assert "%4,75 – %5,00" in speech[0].sentence and "yalnızca bağlam" in speech[0].sentence
    assert all("yalnızca bağlam" in i.sentence for i in speech)
    assert "veriyle çelişiyor" in speech[1].sentence


@pytest.mark.parametrize("scenario", sorted(set(SCENARIOS) - {"NEWS_CONTEXT"}))
def test_a_speech_claim_is_committed_only_in_a_news_context(scenario):
    items = build_evidence(speech_analysis(scenario=scenario), language="en")
    assert not any(i.committed for i in items if i.tool == "get_speech_features")


def test_speech_claims_do_not_change_missing_requirements():
    with_speech = build_evidence(speech_analysis(), language="en")
    without = build_evidence(
        make_analysis(("get_news_events",), scenario="NEWS_CONTEXT"), language="en"
    )
    assert (
        ev.missing_requirements(with_speech, "NEWS_CONTEXT")
        == ev.missing_requirements(without, "NEWS_CONTEXT")
        == []
    )
    only_speech = build_evidence(
        make_analysis(
            ("get_speech_features",),
            scenario="NEWS_CONTEXT",
            outputs={"get_speech_features": speech_output()},
        ),
        language="en",
    )
    assert ev.missing_requirements(only_speech, "NEWS_CONTEXT") == ["news_count"]
    assert ev.MINIMUM["NEWS_CONTEXT"] == (("news_count", (("get_news_events", "total"),)),)


def test_unverified_speech_number_in_answer_is_a_problem():
    from bist_harness.harness.validator import DISCLAIMER, validate_explanation

    items = build_evidence(speech_analysis(), language="en")
    speech = [i for i in items if i.tool == "get_speech_features"]
    verified, contradicted = speech[0], speech[1]

    def problems(text):
        return validate_explanation(
            f"{text}\n{DISCLAIMER['en']}",
            action="WATCH",
            eligible=("WATCH", "INVESTIGATE"),
            evidence=items,
            question="What did the speaker say?",
            language="en",
        )

    bad = problems(f"The speaker said the rate was 5.25 percent [{contradicted.label}].")
    assert any("5.25" in p for p in bad)
    good = problems(f"The speaker stated a range of 4.75 to 5.00 percent [{verified.label}].")
    assert not any("4.75" in p or "5.00" in p for p in good)


def full_speech_output() -> dict:
    """A speech result as the real tool returns it: topic counts, segment times and a
    stance, next to one verified and two unverifiable ("2%", "7%") claims."""
    output = speech_output()
    output.update(
        {
            "title": "Interview",
            "channel": "Example Bank",
            "published_at": "2024-05-22T00:00:00",
            "segment_start_s": 179,
            "segment_end_s": 469,
            "stance": "dovish",
            "uncertainty_terms": 1,
            "uncertainty_per_100_words": 0.2,
            "topics": [
                {"topic": "inflation", "mentions": 19},
                {"topic": "employment", "mentions": 4},
                {"topic": "growth", "mentions": 2},
                {"topic": "balance_sheet", "mentions": 7},
            ],
        }
    )
    output["claims"][2] = {
        **output["claims"][2],
        "lower": 2.0,
        "upper": 2.0,
        "sentence": "Our target for inflation is 2%.",
    }
    output["claims"].append(
        {**output["claims"][2], "at_s": 40.0, "lower": 7.0, "upper": 7.0, "sentence": "7% back."}
    )
    return output


def _speech_problems(text, *, question="What did the speaker say?"):
    from bist_harness.harness.validator import DISCLAIMER, validate_explanation

    analysis = make_analysis(
        ("get_news_events", "get_speech_features"),
        scenario="NEWS_CONTEXT",
        outputs={"get_speech_features": full_speech_output()},
    )
    items = build_evidence(analysis, language="en")
    label = {i.field: i.label for i in items}
    text = text.format(
        **{k.replace("[", "_").replace("]", "_").replace(".", "_"): v for k, v in label.items()}
    )
    return validate_explanation(
        f"{text}\n{DISCLAIMER['en']}",
        action="WATCH",
        eligible=("WATCH", "INVESTIGATE"),
        evidence=items,
        question=question,
        language="en",
    )


def test_unverified_speech_number_colliding_with_transcript_facts_is_a_problem():
    # "2" is a topic count (growth) and "7" one too (balance sheet), but they are also
    # the numbers of unverifiable claims: the answer must not state them as the speaker's.
    for number in ("2", "7"):
        bad = _speech_problems(
            f"The speaker said the figure was {number} percent [{{transcript_facts__topics}}]."
        )
        assert any("unverified speech claim" in p and number in p for p in bad), bad


def test_a_verified_speech_number_or_a_question_number_is_still_allowed():
    good = _speech_problems(
        "The speaker stated a range of 4.75 to 5.00 percent [{verified_claims_12_0__upper}]."
    )
    assert not any("4.75" in p or "5.00" in p for p in good), good
    asked = _speech_problems(
        "The topic count was 2 [{transcript_facts__topics}].", question="Is 2 mentioned?"
    )
    assert not any("unverified speech claim" in p for p in asked), asked
    clean = _speech_problems("Inflation was mentioned 19 times [{transcript_facts__topics}].")
    assert not any("unverified speech claim" in p for p in clean), clean


@pytest.mark.parametrize("language", ["en", "tr"])
def test_stance_sentence_states_the_word_counts_it_rests_on(language):
    output = full_speech_output()
    output["dovish_terms"] = [{"term": "easing", "count": 1}]
    output["hawkish_terms"] = []
    analysis = make_analysis(
        ("get_news_events", "get_speech_features"),
        scenario="NEWS_CONTEXT",
        language=language,
        outputs={"get_speech_features": output},
    )
    items = build_evidence(analysis, language=language)
    stance = next(i for i in items if i.field.endswith("stance_note"))
    if language == "en":
        assert "dovish words: 1, hawkish words: 0" in stance.sentence
    else:
        assert "güvercin sözcük: 1, şahin sözcük: 0" in stance.sentence


def test_restating_transcript_facts_without_a_rate_unit_is_not_a_speech_problem():
    # N1 (re-review): segment times ("02:59") and topic counts ("2", "7") are committed
    # transcript facts; they collide with the unverifiable "2%" and "7%" only as bare
    # integers. A claim's number is a rate with a unit, so only a rate is blocked.
    text = (
        "The analysed segment runs from 02:59 to 07:49 [{transcript_facts__source}]. "
        "Growth was mentioned 2 times and the balance sheet 7 times [{transcript_facts__topics}]."
    )
    found = _speech_problems(text)
    assert not any("unverified speech claim" in p for p in found), found


def test_an_unverified_rate_is_blocked_in_every_written_form():
    for form in ("2%", "%2", "2 percent", "2 per cent", "yüzde 2", "7 percentage points"):
        bad = _speech_problems(f"The speaker gave {form} [{{transcript_facts__topics}}].")
        number = "7" if form.startswith("7") else "2"
        assert any("unverified speech claim" in p and number in p for p in bad), (form, bad)


def test_reference_peers_of_a_sector_ranking_get_evidence_sentences():
    output = golden("rank_sector_relative_strength")
    tickers = {m["ticker"] for m in output["members"]}
    assert any(m["role"] == "reference" for m in output["members"])
    analysis = make_analysis(
        ("rank_sector_relative_strength",), outputs={"rank_sector_relative_strength": output}
    )
    items = build_evidence(analysis, language="en")
    named = {t for t in tickers if any(f"{t} " in e.sentence for e in items)}
    assert named == tickers  # every member, reference peers too, is named in a sentence


# --- focused answer: scenario-specific evidence comes first ------------------------------
@pytest.mark.parametrize(
    ("scenario", "first_tool", "before"),
    [
        ("SECTOR_LAGGARD", "rank_sector_relative_strength", "get_stock_history"),
        ("CALENDAR_PATTERN", "test_weekday_pattern", "get_stock_history"),
        ("TECHNICAL_REVERSAL", "detect_reversal_events", "calculate_indicators"),
        ("FUNDAMENTAL_REACTION", "calculate_fundamental_change", "get_stock_history"),
        ("BACKTEST", "run_backtest", "get_stock_history"),
    ],
)
def test_the_scenario_specific_evidence_comes_first(scenario, first_tool, before):
    tools = (
        "get_stock_history",
        "calculate_indicators",
        "rank_sector_relative_strength",
        "detect_reversal_events",
        "test_weekday_pattern",
        "calculate_fundamental_change",
        "run_backtest",
    )
    items = build_evidence(make_analysis(tools, scenario=scenario), language="en")
    order = [i.tool for i in items]
    assert order[0] == first_tool
    assert order.index(first_tool) < order.index(before)
    assert [i.label for i in items] == [f"E{n}" for n in range(1, len(items) + 1)]


def test_sector_order_is_sector_then_price_then_technicals_and_flags_follow_labels():
    tools_used = tuple(t for t in EVIDENCE_TOOLS if t != "get_speech_features")
    items = build_evidence(make_analysis(tools_used), language="en")
    tools = [i.tool for i in items]
    last_sector = max(n for n, t in enumerate(tools) if t == "rank_sector_relative_strength")
    first_price = tools.index("get_stock_history")
    first_tech = tools.index("calculate_indicators")
    assert last_sector < first_price < first_tech
    assert items[0].label == "E1" and items[0].tool == "rank_sector_relative_strength"
    committed = committed_set(items, "SECTOR_LAGGARD")
    assert [i.label for i in committed] == [i.label for i in items if i.committed]


def test_a_two_stock_sector_question_commits_the_other_stocks_return():
    output = copy.deepcopy(golden("rank_sector_relative_strength"))
    members = output["members"]
    for member in members:
        member["role"] = "universe"
    assert len(members) >= 2
    analysis = make_analysis(
        ("rank_sector_relative_strength",), outputs={"rank_sector_relative_strength": output}
    )
    analysis.intent["ticker"] = members[0]["ticker"]
    other = members[1]["ticker"]
    items = build_evidence(analysis, language="en")
    assert any(i.committed and i.field == f"members[{other}].return_pct" for i in items)


def test_a_backtest_answer_opens_with_the_comparisons_not_the_trade_count():
    items = build_evidence(make_analysis(("run_backtest",), scenario="BACKTEST"), language="en")
    fields = [i.field for i in items]
    assert fields[:2] == ["excess_vs_buy_and_hold_pct", "excess_vs_xu100_pct"]
    assert fields.index("trades") > 1
    assert [i.label for i in items] == [f"E{n}" for n in range(1, len(items) + 1)]


def test_a_weekday_answer_opens_with_the_edge_and_its_significance_before_the_best_day():
    items = build_evidence(
        make_analysis(("test_weekday_pattern",), scenario="CALENDAR_PATTERN"), language="en"
    )
    fields = [i.field for i in items]
    assert fields.index("best_day") > max(fields.index(f) for f in ("spread_pct", "p_value"))
    assert fields[0] == "spread_pct"
    assert [i.label for i in items] == [f"E{n}" for n in range(1, len(items) + 1)]


def test_the_in_call_reorder_leaves_the_committed_flags_unchanged():
    for scenario, tool in (
        ("BACKTEST", "run_backtest"),
        ("CALENDAR_PATTERN", "test_weekday_pattern"),
    ):
        items = build_evidence(make_analysis((tool,), scenario=scenario), language="en")
        chosen = {(i.tool, i.field) for i in committed_set(items, scenario)}
        assert {(i.tool, i.field) for i in items if i.committed} == chosen
        assert chosen  # the committed set is not empty


@pytest.mark.parametrize("language", ["en", "tr"])
def test_sector_sentences_name_their_window(language):
    from bist_harness.harness.evidence import TEMPLATES

    for field in (
        "sector_median_return_pct",
        "benchmark_return_pct",
        "sector_strong",
        "members.return_pct",
        "members.lag_score_pct",
    ):
        template = TEMPLATES[("rank_sector_relative_strength", field)][language]
        assert "{horizon_days}" in template and "{as_of}" in template, field


def _oos_sentences(language):
    items = build_evidence(make_analysis(("run_backtest",), scenario="BACKTEST"), language=language)
    return [i.sentence for i in items if i.field.startswith("by_period[")]


def test_the_out_of_sample_sentences_do_not_say_test_period():
    # the tool output carries no split date, so the sentence names none (every date in a
    # sentence comes from its output)
    en = _oos_sentences("en")
    assert len(en) == 2
    assert all(t.startswith("In the out-of-sample part of the period ") for t in en)
    assert all("test period" not in t.lower() for t in en)
    tr = _oos_sentences("tr")
    assert all(t.startswith("Dönemin örneklem dışı kısmında ") for t in tr)
    assert all("test dönem" not in t.lower() for t in tr)


def _trades_sentence(language, output):
    analysis = make_analysis(("run_backtest",), language=language, outputs={"run_backtest": output})
    return next(
        i.sentence for i in build_evidence(analysis, language=language) if i.field == "trades"
    )


# The evidence sentences are part of the bundle's result_id, so the recorded examples replay
# only while these templates keep their recorded text (K-160): the date correction is a
# harness note (validator.data_end_note) and the RSI wording is display-only (ui/charts.py).
def test_the_trade_count_sentence_keeps_the_requested_dates():
    output = {
        **golden("run_backtest"),
        "start": "2024-11-28",
        "end": "2026-11-28",
        "effective_start": "2025-01-01",
        "effective_end": "2026-11-13",
    }
    assert "between 2024-11-28 and 2026-11-28" in _trades_sentence("en", output)
    assert "2024-11-28 ile 2026-11-28 arasında" in _trades_sentence("tr", output)


def _rsi_state_sentence(language: str, state: str) -> str:
    output = dict(golden("calculate_indicators"), rsi=71.32, rsi_state=state)
    items, outputs = items_of(
        language, tools=("calculate_indicators",), outputs={"calculate_indicators": output}
    )
    assert outputs["calculate_indicators"]["rsi_state"] == state  # the tool value is untouched
    return next(i for i in items if i.field == "rsi_state").sentence


def test_the_rsi_state_sentence_keeps_its_recorded_wording():
    en = _rsi_state_sentence("en", "Neutral")
    tr = _rsi_state_sentence("tr", "Local Low")
    assert en.startswith("The RSI state of ") and "turning point" not in en
    assert "RSI durumu: " in tr and "dönüş noktası" not in tr
    assert ev.TEMPLATES[("calculate_indicators", "rsi_state")] == {
        "tr": "{ticker} için {as_of} tarihinde RSI durumu: {rsi_state}.",
        "en": "The RSI state of {ticker} on {as_of}: {rsi_state}.",
    }
