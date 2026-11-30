"""Part B of the 30 Nov design: every sector ranked against XU100 (``rank_sectors_vs_index``)
and the sector overview route of a SECTOR_LAGGARD question that names no stock and no sector.

The model makes the tool calls; Python computes; only data on or before ``as_of`` is used.
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from bist_harness.data.peers import PeerGroup
from bist_harness.harness import machine, routes
from bist_harness.harness.actions import eligible_actions
from bist_harness.harness.evidence import build_evidence
from bist_harness.harness.intent import Intent, check_intent
from bist_harness.harness.session import ToolCallRecord, new_analysis
from bist_harness.mcp_server import server as srv
from bist_harness.tools import sector as sector_tools
from bist_harness.tools.schemas import TOOL_SCHEMAS, to_ollama_tools, validate_tool_call
from bist_harness.ui import charts, labels

from .test_machine import ScriptedClient, call, intent, record_of, visited
from .test_machine_integration import golden_data, real_tools  # noqa: F401 (autouse fixture)

TODAY = "2026-11-17"
OVERVIEW_QUESTION = (
    "Identify strong BIST 100 sectors using prior 20-day sector returns versus XU100. "
    "Within them, test whether stocks lagging their sector later catch up. Avoid "
    "look-ahead bias; cite Evidence IDs. No investment advice."
)

# --- the computation (tools.sector) -------------------------------------------------------
DAYS = 120
INDEX = pd.date_range("2024-01-01", periods=DAYS, freq="B")
AS_OF = str(INDEX[-1].date())


def series(ret_pct: float, horizon: int = 20) -> pd.Series:
    """Flat at 100, then a straight line to 100 * (1 + ret) over the last ``horizon`` days."""
    values = np.full(DAYS, 100.0)
    values[-(horizon + 1) :] = np.linspace(100.0, 100.0 * (1 + ret_pct / 100), horizon + 1)
    return pd.Series(values, index=INDEX)


GROUPS = (
    PeerGroup("Alpha", universe=("AAA",), reference=("AAB", "AAC")),
    PeerGroup("Beta", universe=("BBA", "BBB"), reference=("BBC",)),
    PeerGroup("Gamma", universe=("GGA",), reference=("GGB",)),  # too small: two members
)
RETURNS = {"AAA": 10, "AAB": 20, "AAC": 30, "BBA": 1, "BBB": 2, "BBC": 3, "GGA": 50, "GGB": 50}


def closes(**changed: pd.Series) -> dict[str, pd.Series]:
    found = {t: series(r) for t, r in RETURNS.items()}
    found.update(changed)
    return found


def rank(data=None, **kwargs) -> dict:
    kwargs.setdefault("horizon_days", 20)
    kwargs.setdefault("as_of", AS_OF)
    kwargs.setdefault("benchmark", series(5))
    return sector_tools.rank_sectors_vs_index(closes() if data is None else data, GROUPS, **kwargs)


def test_sectors_are_ranked_by_their_equal_weight_mean_return_against_the_index():
    out = rank()
    assert out["horizon_days"] == 20 and out["as_of"] == AS_OF
    assert out["benchmark"] == "XU100" and out["benchmark_return_pct"] == 5.0
    assert out["effective_date"] == AS_OF
    assert out["window_start_date"] == str(INDEX[-21].date())
    assert [s["sector"] for s in out["sectors"]] == ["Alpha", "Beta"]
    alpha, beta = out["sectors"]
    assert alpha == {
        "sector": "Alpha",
        "rank": 1,
        "mean_return_pct": 20.0,
        "excess_return_pct": 15.0,
        "outperforms_index": True,
        "member_count": 3,
        "tickers": ["AAA", "AAB", "AAC"],
    }
    assert beta["rank"] == 2 and beta["mean_return_pct"] == 2.0
    assert beta["excess_return_pct"] == -3.0 and beta["outperforms_index"] is False
    assert out["sector_count"] == 2 and out["strong_sector_count"] == 1
    assert out["strong_sectors"] == ["Alpha"]


def test_a_sector_with_fewer_than_three_members_with_data_is_not_ranked():
    out = rank()
    assert "Gamma" not in [s["sector"] for s in out["sectors"]]
    assert any(w.startswith("SECTOR_TOO_SMALL") and "Gamma" in w for w in out["warnings"])


def test_members_without_history_or_with_a_price_jump_are_left_out_and_named():
    delta = PeerGroup("Delta", universe=("D1", "D2"), reference=("D3", "D4", "D5"))
    jump = series(40)
    jump.iloc[-5] *= 1.6  # an unadjusted corporate action inside the window
    data = {"D1": series(1), "D2": series(2), "D3": series(3), "D4": jump}
    data["D5"] = series(90).iloc[:10]  # no 20-day history on as_of
    out = sector_tools.rank_sectors_vs_index(
        data, (delta,), horizon_days=20, as_of=AS_OF, benchmark=series(0)
    )
    (row,) = out["sectors"]
    assert row["tickers"] == ["D1", "D2", "D3"] and row["member_count"] == 3
    assert row["mean_return_pct"] == 2.0
    assert any(w.startswith("PRICE_JUMP") and "D4" in w for w in out["warnings"])
    assert any(w.startswith("NO_DATA") and "D5" in w for w in out["warnings"])


def test_a_price_after_as_of_never_changes_the_ranking():
    later = pd.date_range(INDEX[-1] + pd.offsets.BDay(1), periods=30, freq="B")

    def extended(s: pd.Series, factor: float) -> pd.Series:
        return pd.concat([s, pd.Series(s.iloc[-1] * factor, index=later)])

    future = {t: extended(s, 5.0) for t, s in closes().items()}
    assert rank(future, benchmark=extended(series(5), 0.1)) == rank()
    as_of = str(INDEX[-11].date())
    earlier = rank(as_of=as_of)
    assert earlier["effective_date"] == as_of
    cut = {t: s.loc[:as_of] for t, s in closes().items()}
    assert earlier == rank(cut, as_of=as_of, benchmark=series(5).loc[:as_of])


def test_the_listing_keeps_the_twelve_strongest_sectors():
    groups = tuple(
        PeerGroup(f"S{n:02d}", universe=(f"S{n:02d}A",), reference=(f"S{n:02d}B", f"S{n:02d}C"))
        for n in range(15)
    )
    data = {f"S{n:02d}{x}": series(n) for n in range(15) for x in "ABC"}
    out = sector_tools.rank_sectors_vs_index(
        data, groups, horizon_days=20, as_of=AS_OF, benchmark=series(0)
    )
    assert out["sector_count"] == 15 and len(out["sectors"]) == sector_tools.MAX_ROWS
    assert out["sectors"][0]["sector"] == "S14" and out["sectors"][-1]["sector"] == "S03"
    # the cut is said (fix round 1): the total, the rule and the sectors left out
    assert (
        "ROWS_LIMITED: 15 sectors ranked; the 12 with the largest excess return are listed; "
        "not listed: S02, S01, S00."
    ) in out["warnings"]
    assert out["strong_sector_count"] == 14  # S00 equals the index; counted over all 15


def test_no_rows_limited_warning_when_every_sector_is_listed():
    assert not any(w.startswith("ROWS_LIMITED") for w in rank()["warnings"])


def test_a_member_whose_last_bar_is_too_old_is_left_out_as_stale():
    delta = PeerGroup("Delta", universe=("D1", "D2"), reference=("D3", "D4"))
    stale = series(50).iloc[:-10]  # its last bar is two weeks before as_of
    data = {"D1": series(1), "D2": series(2), "D3": series(3), "D4": stale}
    out = sector_tools.rank_sectors_vs_index(
        data, (delta,), horizon_days=20, as_of=AS_OF, benchmark=series(0)
    )
    (row,) = out["sectors"]
    assert row["tickers"] == ["D1", "D2", "D3"] and row["mean_return_pct"] == 2.0
    last = stale.index[-1].date()
    assert any(w.startswith("STALE_DATA") and f"D4 ({last})" in w for w in out["warnings"])


def test_an_as_of_after_the_data_ranks_the_last_day_and_says_so():
    as_of = str((INDEX[-1] + pd.Timedelta(days=30)).date())
    out = rank(as_of=as_of)
    assert out["effective_date"] == AS_OF and out["as_of"] == as_of
    assert out["sectors"] == rank()["sectors"]
    assert any(w.startswith("DATA_ENDS_BEFORE_AS_OF") for w in out["warnings"])


def test_without_xu100_history_the_tool_reports_data_unavailable(monkeypatch):
    from bist_harness.errors import DataUnavailableError

    real = srv.load_history

    def load(symbol):
        if symbol == "XU100":
            raise DataUnavailableError("Snapshot s has no data for XU100.")
        return real(symbol)

    monkeypatch.setattr(srv, "load_history", load)
    out = srv.rank_sectors_vs_index(20, "2025-06-30")
    assert out["error"]["code"] == "DATA_UNAVAILABLE" and "XU100" in out["error"]["message"]


# --- the MCP tool on the golden snapshot ----------------------------------------------------
def test_the_tool_ranks_the_universe_sectors_with_the_snapshot_versions():
    out = srv.rank_sectors_vs_index(20, "2025-06-30")
    assert "error" not in out, out
    assert out["benchmark"] == "XU100" and out["horizon_days"] == 20
    assert [s["sector"] for s in out["sectors"]] == ["Banking"]  # the golden data's only group
    banking = out["sectors"][0]
    assert banking["tickers"] == ["AKBNK", "GARAN", "ISCTR"] and banking["member_count"] == 3
    difference = banking["mean_return_pct"] - out["benchmark_return_pct"]
    assert abs(banking["excess_return_pct"] - difference) <= 0.011  # each value rounded once
    assert banking["outperforms_index"] is (banking["excess_return_pct"] > 0)
    for key in ("snapshot_id", "adjustments_id", "layers_id", "data_source", "result_id"):
        assert out[key]


def test_the_tool_agrees_with_the_sector_tool_on_the_index_return():
    overview = srv.rank_sectors_vs_index(20, "2025-06-30")
    one = srv.rank_sector_relative_strength("Banking", 20, "2025-06-30")
    assert overview["benchmark_return_pct"] == one["benchmark_return_pct"]
    assert overview["effective_date"] == one["effective_date"]


@pytest.mark.parametrize(
    ("args", "code"),
    [
        ((7, "2025-06-30"), "INVALID_ARGUMENT"),  # not one of the sector horizons
        ((20, "2999-01-01"), "FUTURE_DATE"),
        ((20, "30.06.2025"), "INVALID_DATE"),
        ((20, "2019-06-30"), "DATA_UNAVAILABLE"),  # before the snapshot
        (("20", "2025-06-30"), "INVALID_ARGUMENT"),
    ],
)
def test_the_tool_reports_bad_input(args, code):
    assert srv.rank_sectors_vs_index(*args)["error"]["code"] == code


def test_the_schema_entry_takes_a_horizon_and_an_as_of_date():
    entry = TOOL_SCHEMAS["rank_sectors_vs_index"]
    params = entry["parameters"]
    assert params["required"] == ["horizon_days", "as_of"]
    assert params["properties"]["horizon_days"]["enum"] == [5, 10, 20, 60]
    assert "XU100" in entry["description"]
    assert validate_tool_call("rank_sectors_vs_index", {"horizon_days": 20, "as_of": AS_OF}) is None
    assert validate_tool_call("rank_sectors_vs_index", {"horizon_days": 20}) is not None
    assert [t["function"]["name"] for t in to_ollama_tools(["rank_sectors_vs_index"])] == [
        "rank_sectors_vs_index"
    ]


# --- the route ------------------------------------------------------------------------------
def make(**over) -> Intent:
    base = dict(
        scenario="SECTOR_LAGGARD",
        ticker=None,
        sector=None,
        start="2026-05-21",
        end=TODAY,
        as_of=None,
        language="en",
    )
    base.update(over)
    return Intent(**base)


def test_the_tool_belongs_to_the_sector_state():
    assert "rank_sectors_vs_index" in routes.ALLOWED_TOOLS["RUN_SECTOR_RELATIVE_ANALYSIS"]
    assert set(routes.SECTOR_OVERVIEW_TOOLS) <= set(
        routes.ALLOWED_TOOLS["RUN_SECTOR_RELATIVE_ANALYSIS"]
    )


def test_the_overview_route_is_the_sector_state_with_the_context_tail():
    route = routes.route_for("SECTOR_LAGGARD", None, sector_overview=True)
    assert route == (*routes._HEAD, "RUN_SECTOR_RELATIVE_ANALYSIS", *routes._CONTEXT_TAIL)
    assert route == routes.SECTOR_OVERVIEW_ROUTE
    for state in routes.MANDATORY:
        assert state in route


@pytest.mark.parametrize(
    ("scenario", "ticker", "sector", "overview"),
    [
        ("SECTOR_LAGGARD", None, None, True),
        ("SECTOR_LAGGARD", "ASELS", None, False),
        ("SECTOR_LAGGARD", None, "Banking", False),
        ("PRICE_SUMMARY", None, None, False),
        ("CALENDAR_PATTERN", "XU100", None, False),
    ],
)
def test_only_a_sector_question_without_stock_and_sector_is_an_overview(
    scenario, ticker, sector, overview
):
    assert routes.is_sector_overview(scenario, ticker, sector) is overview


def test_every_other_route_is_unchanged():
    for scenario, route in routes.ROUTES.items():
        assert routes.route_for(scenario, None) == route
        assert routes.route_for(scenario, "ASELS") == route


def test_a_stock_or_sector_run_is_offered_only_the_tools_it_had():
    """The prompt the fine-tuned model was trained on stays byte-identical."""
    for state in routes.STATES:
        offered = routes.offered_tools(state, sector_overview=False)
        assert "rank_sectors_vs_index" not in offered
    assert routes.offered_tools("RUN_SECTOR_RELATIVE_ANALYSIS", sector_overview=False) == (
        "rank_sector_relative_strength",
    )
    assert routes.offered_tools("RUN_SECTOR_RELATIVE_ANALYSIS", sector_overview=True) == (
        "rank_sectors_vs_index",
        "rank_sector_relative_strength",
    )
    stock = machine._state_prompt("RUN_SECTOR_RELATIVE_ANALYSIS", make(ticker="ASELS"))
    assert "Call one or more of these tools: rank_sector_relative_strength.\n" in stock
    overview = machine._state_prompt("RUN_SECTOR_RELATIVE_ANALYSIS", make())
    assert (
        "Call one or more of these tools: rank_sectors_vs_index, rank_sector_relative_strength."
        in overview
    )


def test_check_intent_accepts_the_overview_and_still_checks_a_named_sector():
    assert check_intent(make(), today=TODAY, question=OVERVIEW_QUESTION) is None
    assert check_intent(make(sector="Crypto"), today=TODAY) == "UNKNOWN_SECTOR"
    assert check_intent(make(scenario="FUNDAMENTAL_REACTION"), today=TODAY) == "MISSING_TICKER"


# --- argument checks ------------------------------------------------------------------------
STATE = "RUN_SECTOR_RELATIVE_ANALYSIS"


def check(name, arguments, intent_, ranked=()):
    return machine.check_call(
        STATE, name, arguments, intent_, analysis_id="AN-1", ranked_sectors=ranked
    )


def test_the_overview_call_needs_the_intent_date():
    assert check("rank_sectors_vs_index", {"horizon_days": 20, "as_of": TODAY}, make()) is None
    code, message = check(
        "rank_sectors_vs_index", {"horizon_days": 20, "as_of": "2026-01-01"}, make()
    )
    assert code == "INTENT_MISMATCH" and TODAY in message


def test_a_stock_run_may_not_call_the_overview_tool():
    code, message = check(
        "rank_sectors_vs_index", {"horizon_days": 20, "as_of": TODAY}, make(ticker="ASELS")
    )
    assert code == "TOOL_NOT_ALLOWED"
    assert message.endswith("call one of: rank_sector_relative_strength.")


def test_an_overview_may_follow_up_only_a_sector_the_overview_ranked():
    arguments = {"sector": "Banking", "horizon_days": 20, "as_of": TODAY}
    code, message = check("rank_sector_relative_strength", arguments, make())
    assert code == "INTENT_MISMATCH" and "rank_sectors_vs_index" in message
    assert check("rank_sector_relative_strength", arguments, make(), ranked=("Banking",)) is None
    # a part of the group name means the group, as everywhere
    other = {**arguments, "sector": "Steel"}
    code, _ = check("rank_sector_relative_strength", other, make(), ranked=("Banking",))
    assert code == "INTENT_MISMATCH"


def test_a_named_sector_question_keeps_its_own_sector_check():
    arguments = {"sector": "Steel", "horizon_days": 20, "as_of": TODAY}
    code, message = check("rank_sector_relative_strength", arguments, make(sector="Banking"))
    assert code == "INTENT_MISMATCH" and "Banking" in message


def test_the_fallback_of_the_overview_state_is_the_overview_call():
    # a defaulted period keeps the 20-day window; an explicit one takes its own horizon
    assert machine.canonical_calls(STATE, make(defaulted_period=True)) == [
        ("rank_sectors_vs_index", {"horizon_days": 20, "as_of": TODAY})
    ]
    assert machine.canonical_calls(STATE, make(ticker="ASELS"))[0][0] == (
        "rank_sector_relative_strength"
    )


# --- evidence and display ---------------------------------------------------------------------
def overview_analysis(language="en"):
    analysis = new_analysis(OVERVIEW_QUESTION, model="fake")
    analysis.intent = {"scenario": "SECTOR_LAGGARD", "ticker": None, "sector": None}
    output = srv.rank_sectors_vs_index(20, "2025-06-30")
    analysis.tool_calls.append(
        ToolCallRecord(
            1,
            STATE,
            "rank_sectors_vs_index",
            {"horizon_days": 20, "as_of": "2025-06-30"},
            output,
            "r1",
        )
    )
    return analysis, output


def test_one_committed_sentence_per_ranked_sector():
    analysis, output = overview_analysis()
    items = [
        i for i in build_evidence(analysis, language="en") if i.tool == "rank_sectors_vs_index"
    ]
    total, *rows = items
    assert len(rows) == len(output["sectors"]) == 1
    # the totals first (fix round 1): how many sectors were ranked, how many beat the index
    assert total.committed and total.field == "sector_count" and total.value == 1
    assert "1 sectors were ranked against XU100" in total.sentence
    assert "the equal-weight mean return of 1 of them was above the index" in total.sentence
    item = rows[0]
    assert item.committed and item.field == "sectors[Banking].excess_return_pct"
    banking = output["sectors"][0]
    for text in (
        "Banking",
        "XU100",
        f"{banking['mean_return_pct']:.2f}%",
        f"{output['benchmark_return_pct']:.2f}%",
        f"{banking['excess_return_pct']:.2f} points",
        "20 trading days",
        output["window_start_date"],
        output["effective_date"],
        "3 stocks: AKBNK, GARAN, ISCTR",
    ):
        assert text in item.sentence, (text, item.sentence)
    tr = [i for i in build_evidence(analysis, language="tr") if i.tool == "rank_sectors_vs_index"]
    assert "1 sektör XU100 endeksiyle karşılaştırıldı" in tr[0].sentence
    assert "Banking" in tr[1].sentence and "XU100" in tr[1].sentence
    assert "%" + f"{banking['mean_return_pct']:.2f}".replace(".", ",") in tr[1].sentence


def test_the_total_is_committed_when_the_listing_is_cut():
    """19 ranked sectors, 12 listed: the answer can still state the total (fix round 1)."""
    analysis, output = overview_analysis()
    cut = {**output, "sector_count": 19, "strong_sector_count": 3}
    analysis.tool_calls[0] = ToolCallRecord(
        1, STATE, "rank_sectors_vs_index", analysis.tool_calls[0].arguments, cut, "r1"
    )
    total = next(i for i in build_evidence(analysis, language="en") if i.field == "sector_count")
    assert total.committed and total.value == 19
    assert "19 sectors were ranked" in total.sentence and "3 of them" in total.sentence


def test_an_overview_run_is_never_offered_a_candidate_label():
    analysis, _ = overview_analysis()
    evidence = build_evidence(analysis, language="en")
    gate = SimpleNamespace(status="PASS")
    assert "POTENTIAL_CATCH_UP_CANDIDATE" not in eligible_actions(analysis, evidence, gate)


def test_the_overview_is_drawn_with_the_sector_bars():
    _, output = overview_analysis()
    chart = charts.chart_for("rank_sectors_vs_index", output)
    assert chart["kind"] == "sector_bars"
    assert [m["ticker"] for m in chart["members"]] == ["Banking"]
    assert chart["members"][0]["return_pct"] == output["sectors"][0]["mean_return_pct"]
    assert chart["benchmark_pct"] == output["benchmark_return_pct"]
    assert chart["median_pct"] is None
    assert labels.TOOL_TR["rank_sectors_vs_index"] == "Sectors against the index"


# --- the real question, end to end, the model making the calls -----------------------------
def labelled_explanation(analysis, client, evidence, gate):
    eligible = eligible_actions(analysis, evidence, gate)
    return SimpleNamespace(action=eligible[0], text="The sector ranking is in the evidence.")


def test_the_sector_question_runs_as_an_overview_with_the_models_calls():
    start, end = "2026-05-21", TODAY
    as_of = TODAY
    client = ScriptedClient(
        intent(scenario="SECTOR_LAGGARD", ticker=None, sector=None, start=start, end=end),
        [call("get_index_history", index="XU100", start=start, end=end)],
        [
            call("rank_sectors_vs_index", horizon_days=20, as_of=as_of),
            # the golden snapshot's top (and only ranked) sector
            call("rank_sector_relative_strength", sector="Banking", horizon_days=20, as_of=as_of),
        ],
    )
    analysis = machine.run_analysis(
        OVERVIEW_QUESTION,
        client,
        call_tool=real_tools,
        today=TODAY,
        explain_fn=labelled_explanation,
    )
    assert analysis.outcome not in (machine.ANALYSIS_UNSAFE, None)
    assert analysis.outcome == "INVESTIGATE"
    assert visited(analysis) == list(routes.SECTOR_OVERVIEW_ROUTE)
    model = [(c.state, c.tool) for c in analysis.tool_calls if c.source == "model"]
    assert (STATE, "rank_sectors_vs_index") in model
    assert (STATE, "rank_sector_relative_strength") in model
    assert all(c.allowed for c in analysis.tool_calls if c.source == "model")
    assert not any(c.source == "harness" and c.state == STATE for c in analysis.tool_calls)
    assert record_of(analysis, STATE).detail["fallback"] is False
    assert not any(c.tool == "run_backtest" for c in analysis.tool_calls)
    overview = next(c for c in analysis.tool_calls if c.tool == "rank_sectors_vs_index")
    assert "error" not in overview.output
    # the sector-state prompt offered the overview tool; the answer says what was not run
    sector_turn = client.tool_turns()[-1]
    assert [t["function"]["name"] for t in sector_turn["tools"]] == [
        "rank_sectors_vs_index",
        "rank_sector_relative_strength",
    ]
    assert machine.SECTOR_OVERVIEW_NOTE["en"] in analysis.answer


def test_an_overview_follow_up_of_an_unranked_sector_is_rejected_and_the_run_goes_on():
    start, end = "2026-05-21", TODAY
    client = ScriptedClient(
        intent(scenario="SECTOR_LAGGARD", ticker=None, sector=None, start=start, end=end),
        [call("get_index_history", index="XU100", start=start, end=end)],
        [
            call("rank_sector_relative_strength", sector="Steel", horizon_days=20, as_of=TODAY),
            call("rank_sectors_vs_index", horizon_days=20, as_of=TODAY),
        ],
    )
    analysis = machine.run_analysis(
        OVERVIEW_QUESTION,
        client,
        call_tool=real_tools,
        today=TODAY,
        explain_fn=labelled_explanation,
    )
    steel = next(c for c in analysis.tool_calls if c.tool == "rank_sector_relative_strength")
    assert steel.allowed is False and steel.output["error"]["code"] == "INTENT_MISMATCH"
    assert any(c.tool == "rank_sectors_vs_index" and c.allowed for c in analysis.tool_calls)
    assert analysis.outcome != machine.ANALYSIS_UNSAFE


# --- fix round 1: through grounding, a named sector the universe lacks is not an overview ---
def test_a_named_sector_outside_the_universe_ends_unknown_sector_not_an_overview():
    client = ScriptedClient(
        intent(scenario="SECTOR_LAGGARD", ticker=None, sector="Technology", language="tr")
    )
    analysis = machine.run_analysis(
        "Teknoloji sektöründe geride kalan hisseler hangileri?",
        client,
        call_tool=real_tools,
        today=TODAY,
        explain_fn=labelled_explanation,
    )
    assert analysis.outcome == machine.ANALYSIS_UNSAFE
    assert record_of(analysis, "START").detail["reason"] == "UNKNOWN_SECTOR"
    assert not analysis.tool_calls and not client.tool_turns()


@pytest.mark.parametrize(
    ("question", "sector"),
    [
        (OVERVIEW_QUESTION, "BIST 100"),
        (OVERVIEW_QUESTION, "All sectors"),
        ("Hangi hisse sektörünün gerisinde kaldı?", "Technology"),  # invented by the model
    ],
)
def test_an_invented_or_generic_sector_runs_as_the_overview(question, sector):
    start, end = "2026-05-21", TODAY
    client = ScriptedClient(
        intent(scenario="SECTOR_LAGGARD", ticker=None, sector=sector, start=None, end=None),
        [call("get_index_history", index="XU100", start=start, end=end)],
        [call("rank_sectors_vs_index", horizon_days=20, as_of=TODAY)],
    )
    analysis = machine.run_analysis(
        question, client, call_tool=real_tools, today=TODAY, explain_fn=labelled_explanation
    )
    assert analysis.intent["sector"] is None
    assert visited(analysis) == list(routes.SECTOR_OVERVIEW_ROUTE)
    assert analysis.outcome != machine.ANALYSIS_UNSAFE
