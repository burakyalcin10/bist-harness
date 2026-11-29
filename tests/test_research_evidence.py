"""Research evidence: an advice question about a study stock becomes a research answer, so
every item of the research tools is committed, in a fixed section order."""

from bist_harness.eval.number_check import extract_numbers, numbers_match
from bist_harness.harness import evidence as ev
from bist_harness.harness import session
from bist_harness.harness.evidence import build_evidence

from .test_evidence import make_analysis

TOOL = "get_preregistered_strategy_results"
METRICS = (
    "trades",
    "win_rate_pct",
    "average_trade_return_pct",
    "cumulative_return_pct",
    "max_drawdown_pct",
    "benchmark_xu100_return_pct",
    "excess_vs_xu100_pct",
    "benchmark_buy_and_hold_return_pct",
    "excess_vs_buy_and_hold_pct",
)


RULES = {
    "A_TECHNICAL": "Enter after a bullish reversal event: an RSI local trough.",
    "B_TECH_SECTOR": "Rule A, and the stock's 20-day return is below its peer-group median.",
}


def strategy_output() -> dict:
    def row(name: str, seed: float) -> dict:
        metrics = {m: seed + i * 1.37 for i, m in enumerate(METRICS)}
        return {"strategy": name, "rule": RULES[name], **metrics}

    return {
        "source_file": "study-test-x.json",
        "sha256": "ab" * 32,
        "start": "2025-01-01",
        "end": "2026-11-13",
        "universe_size": 30,
        "holding_days": 10,
        "cost_per_side_pct": 0.15,
        "universe_wide": True,
        "strategies": [row("A_TECHNICAL", 12.5), row("B_TECH_SECTOR", -7.25)],
        "warnings": [],
        "result_id": "strat0000001",
    }


RESEARCH = ev.RESEARCH_TOOLS
# a call order that differs from the section order
CALL_ORDER = (
    "get_news_events",
    "get_macro_context",
    TOOL,
    "calculate_fundamental_change",
    "rank_sector_relative_strength",
    "find_support_resistance",
    "calculate_indicators",
    "get_index_history",
    "get_stock_history",
)


def analysis_of(*, informational: bool, tools=CALL_ORDER):
    analysis = make_analysis(
        tools=tools, scenario="PRICE_SUMMARY", outputs={TOOL: strategy_output()}
    )
    analysis.trail.append(
        session.StateRecord(
            "START",
            "RAN",
            {"informational": True, "scenario": "ADVICE_REQUEST"} if informational else {},
        )
    )
    return analysis


def test_the_research_tool_order_is_fixed():
    assert ev.RESEARCH_TOOLS == (
        "get_stock_history",
        "get_index_history",
        "calculate_indicators",
        "find_support_resistance",
        "rank_sector_relative_strength",
        "calculate_fundamental_change",
        "get_preregistered_strategy_results",
        "get_macro_context",
        "get_news_events",
    )


def test_is_research_run_follows_the_informational_start_record():
    assert ev.is_research_run(analysis_of(informational=True))
    assert not ev.is_research_run(analysis_of(informational=False))


def test_strategy_items_name_the_universe_and_each_strategy():
    items = [
        i for i in build_evidence(analysis_of(informational=True), language="en") if i.tool == TOOL
    ]
    universe = [i for i in items if i.field == "universe_size"]
    rows = [i for i in items if i.field.startswith("strategies[")]
    assert len(universe) == 1 and len(rows) == 2
    text = universe[0].sentence
    assert "30" in text and "2025-01-01" in text and "2026-11-13" in text
    assert "not a backtest" in text
    assert "A_TECHNICAL" in rows[0].sentence and "B_TECH_SECTOR" in rows[1].sentence
    tr = [
        i for i in build_evidence(analysis_of(informational=True), language="tr") if i.tool == TOOL
    ]
    assert "30" in tr[0].sentence and "backtest" in tr[0].sentence
    assert "tek bir hissenin" in tr[0].sentence


def test_research_run_commits_every_research_item():
    items = build_evidence(analysis_of(informational=True), language="en")
    assert items and all(i.committed for i in items)
    assert {i.tool for i in items} == set(RESEARCH)
    tools_in_order = [
        t for n, t in enumerate(i.tool for i in items) if n == 0 or t != items[n - 1].tool
    ]
    assert tools_in_order == list(RESEARCH)


def test_research_run_keeps_the_price_summary_minimum():
    analysis = analysis_of(informational=True)
    items = build_evidence(analysis, language="en")
    assert ev.missing_requirements(items, "PRICE_SUMMARY") == []
    gone = analysis_of(informational=True, tools=("get_news_events", TOOL))
    items = build_evidence(gone, language="en")
    assert ev.missing_requirements(items, "PRICE_SUMMARY") == ["price_change", "technical_state"]


def test_plain_price_summary_unchanged():
    items = build_evidence(analysis_of(informational=False), language="en")
    committed = {(i.tool, ev._key_of(i)[1]) for i in items if i.committed}
    # today's behaviour: the price and technical minimum plus the news count, nothing else
    wanted = {kind for _, kinds in ev.MINIMUM["PRICE_SUMMARY"] for kind in kinds}
    wanted |= set(ev.OPTIONAL_COMMITTED["PRICE_SUMMARY"])
    assert committed <= wanted
    assert ("get_news_events", "total") in committed
    assert not any(t == TOOL for t, _ in committed)
    assert not any(t == "rank_sector_relative_strength" for t, _ in committed)
    # order: call order (no scenario order for PRICE_SUMMARY)
    seen = []
    for i in items:
        if i.tool not in seen:
            seen.append(i.tool)
    usable = [t for t in CALL_ORDER if t in seen]
    assert seen == usable


def test_numbers_come_from_the_fields():
    output = strategy_output()
    for language in ("en", "tr"):
        items = [
            i
            for i in build_evidence(analysis_of(informational=True), language=language)
            if i.tool == TOOL
        ]
        universe = output["universe_size"], output["holding_days"], output["cost_per_side_pct"]
        for item in items:
            allowed = [float(v) for v in universe] if item.field == "universe_size" else []
            if item.field.startswith("strategies["):
                row = next(r for r in output["strategies"] if r["strategy"] in item.field)
                allowed = [
                    float(row[m])
                    for m in (
                        "trades",
                        "win_rate_pct",
                        "average_trade_return_pct",
                        "cumulative_return_pct",
                        "max_drawdown_pct",
                        "excess_vs_xu100_pct",
                        "excess_vs_buy_and_hold_pct",
                    )
                ]
                if language == "en":  # the rule text is quoted verbatim, digits included
                    allowed += extract_numbers(row["rule"])
            else:
                allowed += [2025.0, 1.0, 1.0, 2026.0, 11.0, 13.0]  # the dates
            for number in extract_numbers(item.sentence):
                assert any(numbers_match(number, a) for a in allowed), item.sentence


def _strategy_rows(language: str) -> list:
    items = build_evidence(analysis_of(informational=True), language=language)
    return [i for i in items if i.tool == TOOL and i.field.startswith("strategies[")]


def test_each_strategy_sentence_says_what_the_strategy_is():
    # fix wave I-3: English quotes the file's rule, Turkish a fixed description per code
    en = _strategy_rows("en")
    assert RULES["A_TECHNICAL"] in en[0].sentence
    assert RULES["B_TECH_SECTOR"] in en[1].sentence
    tr = _strategy_rows("tr")
    assert ev.STRATEGY_DESCRIPTIONS_TR["A_TECHNICAL"] in tr[0].sentence
    assert ev.STRATEGY_DESCRIPTIONS_TR["B_TECH_SECTOR"] in tr[1].sentence
    assert RULES["A_TECHNICAL"] not in tr[0].sentence


def test_an_unknown_strategy_falls_back_to_its_code():
    output = strategy_output()
    output["strategies"] = [{**output["strategies"][0], "strategy": "Z_NEW"}]
    del output["strategies"][0]["rule"]
    analysis = make_analysis(tools=(TOOL,), scenario="PRICE_SUMMARY", outputs={TOOL: output})
    for language in ("en", "tr"):
        rows = [
            i
            for i in build_evidence(analysis, language=language)
            if i.field.startswith("strategies[")
        ]
        assert len(rows) == 1 and "Z_NEW" in rows[0].sentence


def test_the_turkish_descriptions_carry_no_number():
    assert set(ev.STRATEGY_DESCRIPTIONS_TR) >= {
        "A_TECHNICAL",
        "B_TECH_SECTOR",
        "C_TECH_SECTOR_FUND",
        "D_FULL_STRUCTURED",
        "E_FULL_CONTEXTUAL",
    }
    for text in ev.STRATEGY_DESCRIPTIONS_TR.values():
        assert extract_numbers(text) == [] and not any(
            ch.isdigit() for ch in text.replace("XU100", "")
        )


def test_the_descriptions_cover_the_real_file_when_present(monkeypatch):
    import pytest

    from bist_harness.mcp_server import server

    monkeypatch.delenv("BIST_STUDY_RESULTS", raising=False)
    if server.study_results_path() is None:
        pytest.skip("no recorded test-period file")
    out = server.get_preregistered_strategy_results()
    codes = [s["strategy"] for s in out["strategies"]]
    assert len(codes) == 5 and set(codes) <= set(ev.STRATEGY_DESCRIPTIONS_TR)
    assert all(s["rule"] for s in out["strategies"])


def test_an_error_output_gives_no_strategy_item():
    analysis = make_analysis(
        tools=(TOOL,),
        scenario="PRICE_SUMMARY",
        outputs={TOOL: {"error": {"code": "DATA_UNAVAILABLE", "message": "x"}}},
    )
    assert build_evidence(analysis, language="en") == []
