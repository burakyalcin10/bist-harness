"""Measurement helpers for sprint 10 (K-179): which questions a change touches, merging a
partial re-run into the previous records, and counting judgement verdicts, rejections and
fallbacks. Synthetic records only; no question text."""

import importlib.util
from pathlib import Path

from bist_harness.harness import planned_explain as px


def _load(name):
    spec = importlib.util.spec_from_file_location(
        name, Path(__file__).parents[1] / "scripts" / f"{name}.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


select = _load("plan_first_select")
merge_mod = _load("plan_first_merge")
counts = _load("plan_first_judgements")
select_ids, merge = select.select_ids, merge_mod.merge
judgement_counts, run_counts = counts.judgement_counts, counts.run_counts


def _rec(qid, *, kinds, trail=None, answer="", rejected=None, model_calls=None, fallback=False):
    subs = [{"id": f"S{n}", "kind": kind} for n, kind in enumerate(kinds, start=1)]
    return {
        "id": qid,
        "plan": {"subquestions": subs},
        "trail": trail or [],
        "answer": answer,
        "rejected": rejected or [],
        "model_calls": model_calls or [],
        "fallback": fallback,
    }


def test_select_judgement_and_extremes():
    recs = [_rec("A01", kinds=["RETURN", "JUDGEMENT"]), _rec("A02", kinds=["EXTREMES"])]
    assert select_ids(recs, "judgement") == ["A01"]
    assert select_ids(recs, "extremes") == ["A02"]


def test_select_pattern_takes_the_kinds_with_a_scan_turn():
    recs = [
        _rec("A01", kinds=["RETURN"]),
        _rec("A02", kinds=["LABEL"]),
        _rec("A03", kinds=["EVENTS"]),
    ]
    assert select_ids(recs, "pattern") == ["A02", "A03"]


def test_select_shared_only_in_condition_states():
    rec = _rec(
        "A03",
        kinds=["EVENTS", "EVENTS"],
        trail=[
            {
                "state": "CALCULATE_TECHNICALS",
                "status": "RAN",
                "subquestion_calls": {"S1": [4], "S2": [4]},
            },
            {
                "state": "RUN_PATTERN_AND_REVERSAL_ANALYSIS",
                "status": "RAN",
                "subquestion_calls": {"S1": [5], "S2": [6]},
            },
        ],
    )
    assert select_ids([rec], "shared") == []


def test_select_shared_finds_one_call_linked_to_two_subquestions():
    rec = _rec(
        "A08",
        kinds=["EVENTS", "EVENTS"],
        trail=[
            {"state": "RUN_BACKTEST", "status": "RAN", "subquestion_calls": {"S1": [7], "S2": [7]}}
        ],
    )
    assert select_ids([rec], "shared") == ["A08"]


def test_select_window_needs_a_model_window_stats_call():
    call = {
        "tool": "window_stats",
        "state": "LOAD_MARKET_DATA",
        "arguments": {"measures": ["RETURN"]},
    }
    other = {"tool": "indicator_values", "state": "CALCULATE_TECHNICALS", "arguments": {}}
    recs = [
        _rec("A09", kinds=["RETURN"], model_calls=[call]),
        _rec("A10", kinds=["LEVEL"], model_calls=[other]),
    ]
    assert select_ids(recs, "window") == ["A09"]


def test_select_ranges_needs_a_range_measure_and_a_later_subquestion():
    call = {
        "tool": "window_stats",
        "state": "LOAD_MARKET_DATA",
        "arguments": {"measures": ["MAX_DRAWDOWN"]},
    }
    assert select_ids(
        [_rec("A06", kinds=["EXTREMES", "RETURN"], model_calls=[call])], "ranges"
    ) == ["A06"]
    assert (
        select_ids([_rec("A07", kinds=["EXTREMES", "JUDGEMENT"], model_calls=[call])], "ranges")
        == []
    )


def test_merge_keeps_base_order_and_takes_new_records():
    merged = merge(
        [{"id": "A", "v": 1}, {"id": "B", "v": 1}], [{"id": "B", "v": 2}, {"id": "C", "v": 3}]
    )
    assert [(r["id"], r["v"]) for r in merged] == [("A", 1), ("B", 2), ("C", 3)]


def test_judgement_counts_tell_verdicts_from_copies():
    answer = (
        "S1: Kanıt [E1].\n\nS2: Hayır, aynı çalışmadı [E1].\n\nS3: "
        + px.JUDGEMENT_COPIED["tr"].format(sub="S1")
        + "\n\n"
        + px.LABEL_HEADING["tr"]
        + ":\nx"
    )
    rec = _rec("A04", kinds=["RETURN", "JUDGEMENT", "JUDGEMENT"], answer=answer)
    assert judgement_counts([rec]) == {
        "subs": 2,
        "verdicts": 1,
        "copied": 1,
        "not_computed": 0,
        "fallback": 0,
        "missing": 0,
    }


def test_judgement_counts_read_not_computed_fallback_and_missing_paragraphs():
    answer = (
        f"S1: {px.NOT_COMPUTED['en']}\n\nS2: {px.FALLBACK_HEAD['en']}\nA line [E1].\n\n"
        f"S3: {px.SAME_AS['en'].format(sub='S1')}"
    )
    rec = _rec("A11", kinds=["JUDGEMENT"] * 4, answer=answer)
    assert judgement_counts([rec]) == {
        "subs": 4,
        "verdicts": 0,
        "copied": 1,
        "not_computed": 1,
        "fallback": 1,
        "missing": 1,
    }


def test_run_counts_sum_rejections_and_no_calls():
    rec = _rec(
        "A05",
        kinds=["RETURN"],
        rejected=[{"tool": "x"}, {"tool": "y"}],
        trail=[
            {
                "state": "LOAD_MARKET_DATA",
                "status": "RAN",
                "no_call": ["S1"],
                "subquestion_calls": {},
            }
        ],
        answer=f"S1: {px.FALLBACK_HEAD['tr']}\nx [E1].",
        fallback=True,
    )
    assert run_counts([rec]) == {
        "rejected": 2,
        "fallback_records": 1,
        "fallback_paragraphs": 1,
        "no_call": 1,
    }


def test_a_paragraph_of_evidence_sentences_counts_as_copied():
    sentence = "AAA, p1 döneminde bir ölçü 1,5 oldu."
    answer = (
        f"S1: Kanıt [E1].\n\nS2: {sentence} [E7]\n{sentence} [E7, E8]\n\nS3: Evet, yükseldi [E7]."
    )
    rec = _rec("A12", kinds=["RETURN", "JUDGEMENT", "JUDGEMENT"], answer=answer)
    rec["evidence"] = {"E7": sentence, "E8": sentence}
    counted = judgement_counts([rec])
    assert (counted["copied"], counted["verdicts"]) == (1, 1)


eval_mod = _load("plan_first_eval")


def test_the_eval_record_keeps_the_committed_evidence_sentences():
    from types import SimpleNamespace as N

    evidence = [
        N(label="E1", sentence="Bir.", committed=True),
        N(label="E2", sentence="İki.", committed=False),
        N(label=None, sentence="Üç.", committed=True),
    ]
    assert eval_mod.evidence_map(evidence) == {"E1": "Bir."}


def test_the_trail_brief_keeps_the_re_asked_sub_questions():
    """G-40: the record lists the sub-questions asked again about a repeated call."""
    brief = eval_mod._brief({"subquestion_calls": {"S1": [1]}, "duplicates_asked": ["S2"], "x": 1})
    assert brief == {"subquestion_calls": {"S1": [1]}, "duplicates_asked": ["S2"]}
