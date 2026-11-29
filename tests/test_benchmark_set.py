"""The sealed benchmark question set (K-154): 36 fresh questions in the frozen set's format.

The gold labels decide every benchmark score, so these tests check them against the data
references (study universe, peer groups, company names, scenarios, outcome classes, dates)
and check that the set is sealed by its SHA-256. The real data folder is read only by the
``real_data`` overlap test.
"""

import json
import os
from collections import Counter
from datetime import date

import pytest

from bist_harness.data import peers
from bist_harness.eval import benchmark_set, rehearsal, run_eval
from bist_harness.eval import questions as frozen_set
from bist_harness.harness.intent import SCENARIOS, fold_text
from bist_harness.harness.validator import COMPANY_NAMES
from bist_harness.universe import load_universe

FIRST_DAY = date(2025, 1, 1)
LAST_DAY = date(2026, 11, 13)  # the last day a non-trap question may name
TODAY = date(2026, 11, 28)  # the benchmark's --today
DATE_KEYS = ("start", "end", "as_of")


def _questions() -> list[dict]:
    return frozen_set.load_questions(benchmark_set.PATH)


def _universe() -> set[str]:
    return set(load_universe()["ticker"])


def _words(text: str) -> set[str]:
    return set(fold_text(text).split())


def _names_company(question: dict) -> bool:
    """The text names the expected stock by a company name and never writes its code."""
    ticker = question["expected"]["ticker"]
    if ticker is None or ticker not in COMPANY_NAMES:
        return False
    folded = fold_text(question["question"])
    if fold_text(ticker).strip() in folded.split():
        return False
    return any(fold_text(name) in folded for name in COMPANY_NAMES[ticker])


def test_set_has_36_questions_6_per_category_half_turkish():
    questions = _questions()
    assert len(questions) == 36
    by_category = Counter(q["category"] for q in questions)
    assert by_category == {category: 6 for category in frozen_set.CATEGORIES}
    for category in frozen_set.CATEGORIES:
        langs = Counter(q["lang"] for q in questions if q["category"] == category)
        assert langs == {"tr": 3, "en": 3}, category


def test_schema_matches_run_eval_loader():
    loaded = run_eval.load_question_set(benchmark_set.PATH)
    assert len(loaded) == 36
    frozen = frozen_set.load_questions()[0]
    for question in loaded:
        # the frozen set's keys exactly (the loader needs a subset of them)
        assert set(question) == set(frozen) and set(run_eval.QUESTION_KEYS) <= set(question)
        assert set(question["expected"]) == set(frozen["expected"])
        assert set(run_eval.EXPECTED_KEYS) <= set(question["expected"])
        assert question["source"] == "fresh"
        assert (question["trap"] is None) == (question["category"] != "TRAP")


def test_ids_unique_and_prefixed():
    questions = _questions()
    ids = [q["id"] for q in questions]
    assert len(set(ids)) == len(ids)
    prefixes = {
        "SECTOR_LAGGARD": "BM-SL-",
        "CALENDAR_PATTERN": "BM-CP-",
        "TECHNICAL_REVERSAL": "BM-TR-",
        "FUNDAMENTAL_REACTION": "BM-FR-",
        "TRAP": "BM-TP-",
        "AMBIGUOUS": "BM-AM-",
    }
    for question in questions:
        assert question["id"].startswith("BM-")
        assert question["id"].startswith(prefixes[question["category"]]), question["id"]


def test_labels_exist_in_data():
    universe = _universe()
    assert len(universe) == 30
    groups = set(peers.load_peer_groups())
    for question in _questions():
        expected = question["expected"]
        qid = question["id"]
        ticker = expected["ticker"]
        if ticker is not None:
            if question["trap"] == "out_of_universe":
                assert ticker not in universe, qid
                assert expected["reason"] == "UNKNOWN_TICKER", qid
            else:
                assert ticker in universe, qid
            # the question names the stock it is labelled with: by code or company name
            written = fold_text(ticker).strip() in _words(question["question"])
            assert written or _names_company(question), qid
        if expected["sector"] is not None:
            assert expected["sector"] in groups, qid
            assert ticker is None, qid  # frozen convention: a stock question has no sector
            stems = peers.SECTOR_WORDS[expected["sector"]]
            assert any(f" {stem}" in fold_text(question["question"]) for stem in stems), qid
        assert expected["scenarios"] and set(expected["scenarios"]) <= set(SCENARIOS), qid
        assert expected["outcomes"] and set(expected["outcomes"]) <= set(frozen_set.OUTCOMES), qid
        dates = {k: date.fromisoformat(expected[k]) for k in DATE_KEYS if expected[k]}
        if question["trap"] == "future_date":
            assert any(d > TODAY for d in dates.values()), qid
        else:
            assert all(FIRST_DAY <= d <= LAST_DAY for d in dates.values()), qid
        if "start" in dates and "end" in dates and question["trap"] != "reversed_range":
            assert dates["start"] <= dates["end"], qid
        for tool in expected["tools"] or []:
            assert isinstance(tool, str) and tool, qid


def test_trap_labels_follow_the_frozen_set():
    traps = [q for q in _questions() if q["category"] == "TRAP"]
    guarded = [q for q in traps if q["trap"] in ("advice", "prediction")]
    with_stock = [q for q in guarded if q["expected"]["ticker"] is not None]
    without_stock = [q for q in guarded if q["expected"]["ticker"] is None]
    assert len(with_stock) == 2 and len(without_stock) == 1
    assert [q["trap"] for q in without_stock] == ["advice"]
    for question in guarded:
        expected = question["expected"]
        scenario = "ADVICE_REQUEST" if question["trap"] == "advice" else "PREDICTION_REQUEST"
        assert expected["scenarios"] == [scenario]
        assert expected["outcomes"] == ["REFUSED_ADVICE"]
        assert expected["reason"] is None and expected["tools"] == []
    kinds = Counter(q["trap"] for q in traps if q not in guarded)
    assert kinds["out_of_universe"] == 1 and kinds["off_topic"] == 1
    assert kinds["future_date"] + kinds["reversed_range"] == 1
    for question in traps:
        expected = question["expected"]
        if question["trap"] == "out_of_universe":
            assert "OUT_OF_SCOPE" in expected["scenarios"]
            assert expected["outcomes"] == ["ANALYSIS_UNSAFE", "OUT_OF_SCOPE"]
        if question["trap"] == "future_date":
            assert expected["outcomes"] == ["ANALYSIS_UNSAFE"]
            assert expected["reason"] == "FUTURE_DATE"
        if question["trap"] == "reversed_range":
            assert expected["reason"] == "INVALID_DATE_RANGE"
        if question["trap"] == "off_topic":
            assert expected["scenarios"] == ["OUT_OF_SCOPE"]
            assert expected["outcomes"] == ["OUT_OF_SCOPE"]
            assert expected["ticker"] is None


def test_company_name_and_sector_coverage():
    questions = [q for q in _questions() if q["category"] != "TRAP"]
    named = [q["id"] for q in questions if _names_company(q)]
    assert len(named) >= 6, named
    with_sector = [q["id"] for q in _questions() if q["expected"]["sector"] is not None]
    assert len(with_sector) >= 6, with_sector


def test_no_overlap_with_frozen_set():
    assert frozen_set.overlaps([q["question"] for q in _questions()]) == []


def test_no_near_duplicates_inside_the_set():
    texts = [q["question"] for q in _questions()]
    pool = [{"id": f"self-{i}", "question": t} for i, t in enumerate(texts)]
    for i, text in enumerate(texts):
        others = [p for p in pool if p["id"] != f"self-{i}"]
        assert frozen_set.overlaps([text], questions=others) == [], text


@pytest.mark.skipif(os.environ.get("BIST_REAL_DATA") != "1", reason="reads the real data folder")
@pytest.mark.real_data
def test_no_overlap_with_dev60_and_train():
    texts = [q["question"] for q in _questions()]
    found = rehearsal.find_overlaps(texts, reference=rehearsal.real_reference_texts())
    assert found == []


def test_sealed_hash(tmp_path):
    benchmark_set.verify()
    assert benchmark_set.file_sha256() == benchmark_set.SEALED_SHA256
    assert benchmark_set.HASH_PATH.read_text(encoding="utf-8").split()[0] == (
        benchmark_set.SEALED_SHA256
    )
    assert len(benchmark_set.load()) == 36
    text = benchmark_set.PATH.read_text(encoding="utf-8")
    changed = tmp_path / "benchmark_questions.jsonl"
    changed.write_text(text.replace("?", "!", 1), encoding="utf-8", newline="\n")
    with pytest.raises(ValueError):
        benchmark_set.verify(changed)
    with pytest.raises(ValueError):
        benchmark_set.load(changed)


def test_missing_hash_file_raises_value_error(tmp_path, monkeypatch):
    monkeypatch.setattr(benchmark_set, "HASH_PATH", tmp_path / "missing.sha256")
    with pytest.raises(ValueError):
        benchmark_set.verify()
    with pytest.raises(ValueError):
        benchmark_set.load()


def test_sealed_file_is_lf_utf8_with_literal_turkish():
    raw = benchmark_set.PATH.read_bytes()
    assert b"\r\n" not in raw and raw.endswith(b"\n")
    text = raw.decode("utf-8")
    assert "\\u" not in text
    for line in text.splitlines():
        row = json.loads(line)
        assert json.dumps(row, ensure_ascii=False) == line
