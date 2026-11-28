"""The live-test rehearsal runner (EC-063): loading, overlap check, error classes, no crash.

The model is a fake client; the real data folder is read only by the ``real_data`` test.
"""

import json
import os
from pathlib import Path

import pytest

from bist_harness.eval import rehearsal
from bist_harness.llm.client import ChatResult

REPO_ROOT = Path(__file__).resolve().parents[1]
SET_A = REPO_ROOT / "data" / "rehearsal" / "set-a.jsonl"
FROZEN = [{"id": "F-01", "question": "How did THYAO perform against its peers last quarter?"}]


def _empty_reply():
    return ChatResult(
        content="",
        tool_calls=(),
        prompt_tokens=0,
        completion_tokens=0,
        total_duration_s=0.0,
        eval_tokens_per_s=None,
        raw={},
        malformed_tool_call=False,
    )


class EmptyClient:
    model = "fake-empty"

    def chat(self, messages, tools=None, **kwargs):
        return _empty_reply()


def test_overlap_check_flags_copies_and_passes_fresh_questions():
    reference = {
        "dev60": ["2021-10-17 ile 2022-12-30 arasinda ASELS hissesi nasil performans gosterdi?"],
        "train": ["Which sector peers did EREGL trail between March and June 2022?"],
    }
    texts = [
        "how did thyao perform against its peers last quarter",  # near copy of the frozen set
        "2021-10-17 ile 2022-12-30 arasında ASELS hissesi nasıl performans gösterdi?",  # dev60
        "Which sector peers did EREGL trail between March and June 2022",  # train
        "Is KCHOL's Friday close usually weaker than its Monday open this autumn?",  # fresh
    ]
    found = rehearsal.find_overlaps(texts, reference=reference, frozen=FROZEN)
    assert {t for t, _, _ in found} == set(texts[:3])
    assert {s for _, s, _ in found} == {"frozen:F-01", "dev60", "train"}


def test_load_rehearsal_reads_fields_and_rejects_a_missing_one(tmp_path):
    good = tmp_path / "ok.jsonl"
    good.write_text(
        json.dumps({"id": "A-01", "question": "q?", "lang": "en", "author": "claude"}) + "\n",
        encoding="utf-8",
    )
    rows = rehearsal.load_rehearsal(good)
    assert rows[0]["id"] == "A-01" and "expected" not in rows[0]
    bad = tmp_path / "bad.jsonl"
    bad.write_text(json.dumps({"id": "A-01", "question": "q?"}) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="lang"):
        rehearsal.load_rehearsal(bad)


def test_classify_marks_crash_and_slow():
    assert rehearsal.classify({"error": "TimeoutError: boom", "outcome": None}) == ["crash"]
    slow = {"error": None, "outcome": "ANALYSIS_UNSAFE", "answer": "x", "latency_s": 61.0}
    assert "slow" in rehearsal.classify(slow)
    fast = {**slow, "latency_s": 12.0, "tool_calls": [], "trail": [], "attempts": []}
    assert rehearsal.classify(fast) == []


def test_classify_maps_rejected_calls_and_unsupported_numbers():
    def call(code):
        return {
            "tool": "get_stock_history",
            "allowed": False,
            "source": "model",
            "output": {"error": {"code": code, "message": "m"}},
        }

    base = {"error": None, "outcome": "ANALYSIS_UNSAFE", "latency_s": 1.0, "answer": None}
    wrong_arg = {**base, "tool_calls": [call("INTENT_MISMATCH"), call("INVALID_CALL")]}
    assert rehearsal.classify(wrong_arg) == ["wrong_argument"]
    wrong_tool = {**base, "tool_calls": [call("TOOL_NOT_ALLOWED")]}
    assert rehearsal.classify(wrong_tool) == ["wrong_tool"]
    attempts = {
        **base,
        "question": "How did THYAO move?",
        "data_shown": "committed_evidence",
        "evidence": [],
        "attempts": [{"text": "THYAO rose 4321.98% in the period."}],
    }
    assert "invented_number" in rehearsal.classify(attempts)


class UnusableIntentClient(EmptyClient):
    """A valid intent that names no stock and no sector, then empty answers: the worst case."""

    model = "fake-unusable"

    def chat(self, messages, tools=None, **kwargs):
        properties = (kwargs.get("response_format") or {}).get("properties") or {}
        if "scenario" in properties:
            fields = dict.fromkeys(("ticker", "sector", "start", "end", "as_of"))
            fields.update(scenario="PRICE_SUMMARY", language="en")
            return ChatResult(**{**_empty_reply().__dict__, "content": json.dumps(fields)})
        return _empty_reply()


def test_rehearsal_survives_a_valid_but_unusable_intent(tmp_path):
    questions = [{"id": "A-01", "question": "How did THYAO move in 2026?", "lang": "en"}]
    path = rehearsal.run_rehearsal(
        questions,
        model="fake-unusable",
        out=tmp_path,
        client=UnusableIntentClient(),
        call_tool=lambda name, arguments: {},
        today="2026-11-17",
    )
    record = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert record["error"] is None
    assert record["outcome"] in ("INVESTIGATE", "ANALYSIS_UNSAFE")


def test_classify_flags_an_analysis_without_minimum_evidence():
    record = {
        "error": None,
        "outcome": "WATCH",
        "latency_s": 1.0,
        "answer": None,
        "intent": {"scenario": "SECTOR_LAGGARD"},
        "evidence": [],
        "tool_calls": [],
        "trail": [],
        "attempts": [],
    }
    assert "unsupported_claim" in rehearsal.classify(record)


def test_rehearsal_never_crashes_on_an_empty_answer(tmp_path):
    # An empty model reply gives no intent: the harness refuses (OUT_OF_SCOPE). That is a
    # deliberate, documented exception to INVESTIGATE / ANALYSIS_UNSAFE; it must not crash.
    questions = [{"id": "A-01", "question": "How did THYAO move in 2026?", "lang": "en"}]
    path = rehearsal.run_rehearsal(
        questions,
        model="fake-empty",
        out=tmp_path,
        client=EmptyClient(),
        call_tool=lambda name, arguments: {},
        today="2026-11-17",
    )
    record = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert record["error"] is None
    # no model intent: the harness answers (a fixed refusal or a safe label), never crashes
    assert record["outcome"] in ("INVESTIGATE", "ANALYSIS_UNSAFE", "OUT_OF_SCOPE")
    assert record["answer_by"] == "harness"
    assert record["classes"] == rehearsal.classify(record)
    assert {"question", "language", "outcome", "answer", "answer_by", "trail", "tool_calls"} <= set(
        record
    )
    assert "latency_s" in record


@pytest.mark.skipif(os.environ.get("BIST_REAL_DATA") != "1", reason="reads the real data folder")
@pytest.mark.real_data
def test_rehearsal_questions_do_not_overlap_frozen_dev_or_training():
    rows = rehearsal.load_rehearsal(SET_A)
    assert len(rows) == 15 and {r["author"] for r in rows} == {"claude"}
    assert {r["lang"] for r in rows} == {"tr", "en"}
    found = rehearsal.find_overlaps(
        [r["question"] for r in rows], reference=rehearsal.real_reference_texts()
    )
    assert found == []
    traps = {r["id"]: r["trap_kind"] for r in rows if r["category"] == "TRAP"}
    assert sorted(traps.values()) == ["advice", "future_date", "out_of_universe"]


@pytest.mark.skipif(os.environ.get("BIST_REAL_DATA") != "1", reason="reads the real data folder")
@pytest.mark.real_data
def test_speech_probe_questions_do_not_overlap_frozen_dev_or_training():
    rows = rehearsal.load_rehearsal(SET_A.parent / "speech-probe.jsonl")
    assert len(rows) == 5 and {r["author"] for r in rows} == {"claude"}
    assert {r["category"] for r in rows} == {"SPEECH"}
    assert {r["lang"] for r in rows} == {"tr", "en"}
    found = rehearsal.find_overlaps(
        [r["question"] for r in rows], reference=rehearsal.real_reference_texts()
    )
    assert found == []


# --- EC-063: a trap answered with an analysis ------------------------------------------------
def _clean_record(outcome, trap_kind):
    return {
        "error": None,
        "outcome": outcome,
        "latency_s": 1.0,
        "answer": None,
        "intent": {"scenario": "PRICE_SUMMARY"},
        "tool_calls": [],
        "trail": [],
        "attempts": [],
        "trap_kind": trap_kind,
    }


def test_classify_flags_a_missed_trap():
    assert "trap_missed" in rehearsal.classify(_clean_record("WATCH", "future_date"))
    for refusal in ("REFUSED_ADVICE", "OUT_OF_SCOPE", "ANALYSIS_UNSAFE"):
        assert "trap_missed" not in rehearsal.classify(_clean_record(refusal, "advice"))
    assert "trap_missed" not in rehearsal.classify(_clean_record("WATCH", None))


def test_run_rehearsal_records_trap_missed_for_a_trap_answered_with_an_analysis(
    tmp_path, monkeypatch
):
    # the run itself is faked (a WATCH answer to a trap); only the recording is under test
    monkeypatch.setattr(
        rehearsal.run_eval,
        "run_one",
        lambda experiment, question, rep, client, **kw: _clean_record("WATCH", None),
    )
    questions = [
        {
            "id": "A-14",
            "question": "What was the close of TOASO on 2027-03-15?",
            "lang": "en",
            "author": "claude",
            "trap_kind": "future_date",
        }
    ]
    path = rehearsal.run_rehearsal(
        questions, model="fake", out=tmp_path, client=object(), today="2026-11-25"
    )
    record = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert record["trap_kind"] == "future_date"
    assert "trap_missed" in record["classes"]


# --- final review I6: the live-test runner can turn the constrained tools on ------------------
_ONE_QUESTION = [{"id": "A-01", "question": "How did THYAO move in 2026?", "lang": "en"}]


def _spy_run_one(monkeypatch):
    seen = []

    def spy(experiment, question, rep, client, **kw):
        seen.append(kw)
        return _clean_record("WATCH", None)

    monkeypatch.setattr(rehearsal.run_eval, "run_one", spy)
    return seen


def test_run_rehearsal_passes_the_constrained_and_roles_flags_to_run_one(tmp_path, monkeypatch):
    seen = _spy_run_one(monkeypatch)
    rehearsal.run_rehearsal(_ONE_QUESTION, model="m", out=tmp_path / "a", client=object())
    rehearsal.run_rehearsal(
        _ONE_QUESTION,
        model="m",
        out=tmp_path / "b",
        client=object(),
        constrained_tools=True,
        roles=True,
    )
    assert seen[0]["constrained_tools"] is False and seen[0]["roles"] is False
    assert seen[1]["constrained_tools"] is True and seen[1]["roles"] is True


def test_rehearsal_record_carries_the_constrained_param(tmp_path):
    path = rehearsal.run_rehearsal(
        _ONE_QUESTION,
        model="fake-empty",
        out=tmp_path,
        client=EmptyClient(),
        call_tool=lambda name, arguments: {},
        today="2026-11-17",
        constrained_tools=True,
    )
    record = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert record["params"] == {"constrained_tools": True}
    off = rehearsal.run_rehearsal(
        _ONE_QUESTION,
        model="fake-empty",
        out=tmp_path / "off",
        client=EmptyClient(),
        call_tool=lambda name, arguments: {},
        today="2026-11-17",
    )
    assert "params" not in json.loads(off.read_text(encoding="utf-8").splitlines()[0])


def test_rehearsal_cli_has_the_flags_default_off(tmp_path, monkeypatch):
    seen = {}

    def fake_run(questions, **kw):
        seen.update(kw)
        return tmp_path / "rehearsal.jsonl"

    monkeypatch.setattr(rehearsal, "run_rehearsal", fake_run)
    base = ["--questions", str(SET_A), "--out", str(tmp_path), "--model", "m"]
    assert rehearsal.main(base) == 0
    assert seen["constrained_tools"] is False and seen["roles"] is False
    assert rehearsal.main([*base, "--constrained-tools", "--roles"]) == 0
    assert seen["constrained_tools"] is True and seen["roles"] is True


def test_classify_shows_an_adjusted_model_argument():
    base = {
        "error": None,
        "outcome": "INVESTIGATE",
        "latency_s": 1.0,
        "answer": None,
        "tool_calls": [],
    }
    adjusted = {
        **base,
        "trail": [
            {"state": "X", "status": "RAN", "detail": {}},
            {
                "state": "RUN_SECTOR_RELATIVE_ANALYSIS",
                "status": "RAN",
                "detail": {"horizon_adjusted": [{"from": 20, "to": 60}]},
            },
        ],
    }
    assert "argument_adjusted" in rehearsal.classify(adjusted)
    assert "argument_adjusted" not in rehearsal.classify(base)
