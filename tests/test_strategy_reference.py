"""The harness-only reader of the pre-registered strategy results."""

from __future__ import annotations

import hashlib
import json

import pytest

from bist_harness.mcp_server import server
from bist_harness.tools.schemas import TOOL_SCHEMAS, to_ollama_tools

NAME = "get_preregistered_strategy_results"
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


def _backtest(seed: float) -> dict:
    return {
        "universe": [f"T{i}" for i in range(30)],
        "holding_days": 10,
        "cost_per_side_pct": 0.15,
        "trades": 100 + int(seed),
        **{m: seed + i for i, m in enumerate(METRICS[1:])},
    }


def _write(path, seed: float = 1.0) -> bytes:
    data = {
        "period": "test",
        "start": "2025-01-01",
        "end": "2026-11-13",
        "backtests": {"A_TECHNICAL": _backtest(seed), "B_X": _backtest(seed + 10)},
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    return path.read_bytes()


def test_reads_the_universe_wide_result(tmp_path, monkeypatch):
    file = tmp_path / "study-test-1.json"
    raw = _write(file)
    monkeypatch.setenv("BIST_STUDY_RESULTS", str(file))
    out = server.get_preregistered_strategy_results()
    assert out["source_file"] == "study-test-1.json"
    assert out["sha256"] == hashlib.sha256(raw).hexdigest()
    assert (out["start"], out["end"]) == ("2025-01-01", "2026-11-13")
    assert out["universe_size"] == 30
    assert out["holding_days"] == 10
    assert out["cost_per_side_pct"] == 0.15
    assert out["universe_wide"] is True
    assert out["warnings"] == []
    saved = json.loads(raw)["backtests"]
    assert [s["strategy"] for s in out["strategies"]] == ["A_TECHNICAL", "B_X"]
    for row in out["strategies"]:
        assert {m: row[m] for m in METRICS} == {m: saved[row["strategy"]][m] for m in METRICS}


def test_result_id_changes_when_the_file_changes(tmp_path, monkeypatch):
    file = tmp_path / "study-test-1.json"
    monkeypatch.setenv("BIST_STUDY_RESULTS", str(file))
    _write(file)
    first = server.get_preregistered_strategy_results()["result_id"]
    assert server.get_preregistered_strategy_results()["result_id"] == first
    _write(file, seed=2.0)
    assert server.get_preregistered_strategy_results()["result_id"] != first


def test_missing_file_is_data_unavailable(tmp_path, monkeypatch):
    monkeypatch.setenv("BIST_STUDY_RESULTS", str(tmp_path / "nope.json"))
    assert server.study_results_path() is None
    out = server.get_preregistered_strategy_results()
    assert out["error"]["code"] == "DATA_UNAVAILABLE"
    assert str(tmp_path) not in out["error"]["message"]


def test_no_backtests_is_data_unavailable(tmp_path, monkeypatch):
    file = tmp_path / "study-test-1.json"
    file.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("BIST_STUDY_RESULTS", str(file))
    assert server.get_preregistered_strategy_results()["error"]["code"] == "DATA_UNAVAILABLE"


def test_not_a_model_tool():
    assert NAME not in TOOL_SCHEMAS
    assert NAME not in {t["function"]["name"] for t in to_ollama_tools()}
    assert server.server._tool_manager.get_tool(NAME) is None


def test_the_real_file_when_present(monkeypatch):
    monkeypatch.delenv("BIST_STUDY_RESULTS", raising=False)
    if server.study_results_path() is None:
        pytest.skip("no recorded test-period file")
    out = server.get_preregistered_strategy_results()
    assert [s["strategy"] for s in out["strategies"]][0] == "A_TECHNICAL"
    assert [s["strategy"] for s in out["strategies"]][-1] == "E_FULL_CONTEXTUAL"
    assert len(out["strategies"]) == 5
    assert out["universe_size"] == 30
    assert (out["start"], out["end"]) == ("2025-01-01", "2026-11-13")
