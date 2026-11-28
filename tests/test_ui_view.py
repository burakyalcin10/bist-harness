"""The page view of one analysis: steps, answer badges, evidence cards and notices (Task 4)."""

import json

import pytest

from bist_harness.eval import run_eval
from bist_harness.finetune import questions as fq
from bist_harness.harness import machine, session
from bist_harness.harness.gate import GateResult
from bist_harness.storage import db
from bist_harness.ui import labels, view

from .test_demo import Gone, TeacherClient, _question, _run
from .test_finetune_build import TODAY_RANGE, synthetic

TODAY = "2024-06-28"


def _analysis(trail, *, outcome="WATCH", answer="x", gate_status=None, intent=None, calls=()):
    a = session.new_analysis("soru", model="m")
    a.today = TODAY
    a.intent = intent
    a.outcome = outcome
    a.answer = answer
    a.gate_status = gate_status
    a.trail = [session.StateRecord(s, st, d) for s, st, d in trail]
    a.tool_calls = list(calls)
    return a


def _step(v, n):
    return v["steps"][n - 1]


def _notice(v, kind):
    return next((n for n in v["notices"] if n["kind"] == kind), None)


def _run_with_gate(gate_fn, monkeypatch):
    """Run with ``gate_fn`` in the machine; the view recomputes the gate, so patch it too."""
    monkeypatch.setattr(view, "quality_gate", gate_fn)
    q = _question()
    return machine.run_analysis(
        q.text,
        TeacherClient(q.gold, question_id=q.question_id),
        call_tool=run_eval._server_call_tool,
        today=q.today,
        gate_fn=gate_fn,
    ), q


def _run_family(tmp_path, family):
    """A synthetic run of the first question of ``family`` (any ticker)."""
    q = next(x for x in fq.generate(4, today_range=TODAY_RANGE) if x.family.startswith(family))
    conn = db.connect(tmp_path / "store.sqlite")
    analysis = run_eval_run(q, conn)
    return q, analysis


def run_eval_run(q, conn):
    return machine.run_analysis(
        q.text,
        TeacherClient(q.gold, question_id=q.question_id),
        call_tool=run_eval._server_call_tool,
        today=q.today,
        conn=conn,
    )


def test_view_sector_laggard_full(tmp_path):
    with synthetic(tmp_path):
        q, analysis = _run_family(tmp_path, "sector_laggard")
        v = view.build_view(analysis, today=q.today)
    assert len(v["steps"]) == 8
    assert [s["n"] for s in v["steps"]] == list(range(1, 9))
    assert _step(v, 1)["status"] == "done"
    assert _step(v, 2)["status"] == "done"
    assert _step(v, 3)["status"] == "done"
    assert _step(v, 5)["status"] == "done"  # PREVIEW_STRATEGIES / RUN_BACKTEST
    assert _step(v, 8)["status"] == "waiting"
    assert v["main_chart"]["kind"] == "sector_bars"
    card_ids = {c["card_id"] for c in v["cards"]}
    assert v["evidence"]
    for item in v["evidence"]:
        assert item["card_id"] is None or item["card_id"] in card_ids
    assert any(item["card_id"] for item in v["evidence"])
    assert v["outcome_tr"] == labels.outcome_tr(v["outcome"])
    assert v["scenario"] == "SECTOR_LAGGARD" and v["scenario_tr"]
    assert v["reviewable"] is True and v["replayable"] is True
    assert all(c["tool"] not in ("check_data_quality", "build_evidence_bundle") for c in v["cards"])
    assert len({c["card_id"] for c in v["cards"]}) == len(v["cards"])


def test_view_price_summary_return_pair_merged(tmp_path):
    with synthetic(tmp_path):
        q, analysis, _ = _run(tmp_path, "price_summary")
        v = view.build_view(analysis, today=q.today)
    pair_cards = [c for c in v["cards"] if c["tool"] in ("get_stock_history", "get_index_history")]
    assert len(pair_cards) == 2
    first, second = pair_cards
    assert len(first["chart"]["bars"]) == 2
    assert first["chart"]["bars"][0]["role"] == "subject"
    assert len(second["chart"]["bars"]) == 1
    assert v["main_chart"]["kind"] == "return_pair"
    assert len(v["main_chart"]["bars"]) == 2


EV = [
    {"label": "E4", "committed": True, "card_id": "card-a"},
    {"label": "E5", "committed": False, "card_id": "card-b"},
]


def test_answer_segments_parses_badges():
    out = view.answer_segments("Birinci cümle [E4] sürer.\n\n(E5) ikinci.\n   \nSon.", EV)
    assert out == [
        [
            {"t": "Birinci cümle "},
            {"e": "E4", "committed": True, "card_id": "card-a"},
            {"t": " sürer."},
        ],
        [{"e": "E5", "committed": False, "card_id": "card-b"}, {"t": " ikinci."}],
        [{"t": "Son."}],
    ]


def test_answer_segments_unknown_label():
    out = view.answer_segments("Bilinmeyen [E99].", EV)
    assert out == [
        [{"t": "Bilinmeyen "}, {"e": "E99", "committed": None, "card_id": None}, {"t": "."}]
    ]


@pytest.mark.parametrize("text", ["Sonuç [E4, E5].", "Sonuç [E4][E5].", "Sonuç (E4, E5)."])
def test_answer_segments_multiple_labels_in_one_bracket(text):
    out = view.answer_segments(text, EV)
    assert out[0][1]["e"] == "E4" and out[0][2]["e"] == "E5"
    assert "".join(s.get("t", "") for s in out[0]) == "Sonuç ."
    assert view.answer_segments(None, EV) == []


def test_view_model_unavailable_notice(tmp_path):
    with synthetic(tmp_path):
        analysis = machine.run_analysis(
            "AKBNK 2024 nasıl?", Gone(), call_tool=lambda *a: {}, today=TODAY
        )
        v = view.build_view(analysis, today=TODAY)
    assert v["outcome"] == "MODEL_UNAVAILABLE"
    assert v["notices"][0]["kind"] == "model_unavailable"
    assert "python -m bist_harness.demo --replay data/demo/prova-2.jsonl" in v["notices"][0]["text"]
    assert v["reviewable"] is False and v["replayable"] is False
    assert _step(v, 1)["status"] == "failed"
    assert v["cards"] == [] and v["main_chart"] is None


def test_view_hard_block(tmp_path, monkeypatch):
    with synthetic(tmp_path):
        analysis, q = _run_with_gate(
            lambda a, e: GateResult("HARD_BLOCK", ("veri eksik",), ("uyarı",)), monkeypatch
        )
        v = view.build_view(analysis, today=q.today)
    assert _step(v, 3)["status"] == "blocked"
    assert _step(v, 3)["detail"] == labels.GATE_TR["HARD_BLOCK"]
    assert _step(v, 3)["code"] == "HARD_BLOCK"
    assert _step(v, 7)["status"] == "skipped"
    hb = _notice(v, "hard_block")
    assert hb and "veri eksik" in hb["text"]
    assert v["answer"] == [[{"t": "Kalite kapısı analizi durdurdu; açıklama üretilmedi."}]]
    assert v["gate"]["status"] == "HARD_BLOCK"
    assert v["gate"]["blocks"] == ["veri eksik"] and v["gate"]["warnings"] == ["uyarı"]


def test_view_validator_problems_and_fallback():
    detail = {
        "action": "WATCH",
        "eligible": ["WATCH", "HOLD"],
        "attempts": 2,
        "fallback": True,
        "problems": ["x"],
    }
    a = _analysis(
        [
            ("START", "RAN", {"scenario": "PRICE_SUMMARY"}),
            ("GENERATE_EXPLANATION", "RAN", detail),
        ],
        intent={"scenario": "PRICE_SUMMARY", "ticker": "AKBNK", "language": "tr"},
    )
    v = view.build_view(a, today=TODAY)
    assert v["validator"] == {"eligible": ["WATCH", "HOLD"], "problems": ["x"], "fallback": True}
    assert "1 sorun" in _step(v, 7)["detail"]
    assert _step(v, 7)["status"] == "done"
    n = _notice(v, "validator")
    assert n and "1 model cevabını reddetti" in n["text"] and "x" in n["text"]
    fb = _notice(v, "fallback")
    assert fb and fb["text"] == "Cevabı harness yazdı: yalnız kesinleşmiş kanıtlar."
    assert "2 etiket" in v["code_line"] and "AKBNK" in v["code_line"]


def test_view_guarded_refusal():
    a = _analysis(
        [
            ("START", "RAN", {"scenario": "ADVICE_REQUEST"}),
            ("SELECT_UNIVERSE", "NOT_APPLICABLE", {}),
            ("LOAD_MARKET_DATA", "NOT_APPLICABLE", {}),
            ("CHECK_DATA_QUALITY", "NOT_APPLICABLE", {}),
            ("RISK_GATE", "NOT_APPLICABLE", {}),
            ("GENERATE_EXPLANATION", "NOT_APPLICABLE", {}),
        ],
        outcome="REFUSED_ADVICE",
        answer="Tavsiye veremem.",
        intent={"scenario": "ADVICE_REQUEST", "language": "tr"},
    )
    v = view.build_view(a, today=TODAY)
    assert v["cards"] == [] and v["main_chart"] is None
    assert _notice(v, "guarded")
    assert [s["status"] for s in v["steps"][1:7]] == ["absent"] * 6
    assert _step(v, 1)["status"] == "done"
    assert v["reviewable"] is True and v["replayable"] is False
    assert v["answer"] == [[{"t": "Tavsiye veremem."}]]


def test_view_future_date_reason():
    a = _analysis(
        [("START", "RAN", {"scenario": "PRICE_SUMMARY", "reason": "FUTURE_DATE"})],
        outcome="ANALYSIS_UNSAFE",
        intent={"scenario": "PRICE_SUMMARY", "ticker": "AKBNK", "language": "tr"},
    )
    v = view.build_view(a, today=TODAY)
    text = _notice(v, "guarded")["text"]
    assert labels.REASON_TR["FUTURE_DATE"] in text
    assert "Referans tarihi 28 Haziran 2024." in text
    assert "bitiyor" not in text
    assert _notice(v, "hard_block") is None
    v2 = view.build_view(a, today="2024-12-31", data_until="2024-06-28")
    assert (
        "Referans tarihi 31 Aralık 2024, veri 28 Haziran 2024'e kadar."
        in _notice(v2, "guarded")["text"]
    )


def test_view_future_date_never_names_a_snapshot_end_after_today():
    a = _analysis(
        [("START", "RAN", {"scenario": "PRICE_SUMMARY", "reason": "FUTURE_DATE"})],
        outcome="ANALYSIS_UNSAFE",
        intent={"scenario": "PRICE_SUMMARY", "ticker": "AKBNK", "language": "tr"},
    )
    v = view.build_view(a, today=TODAY, data_until="2026-11-16")
    text = _notice(v, "guarded")["text"]
    assert "Referans tarihi 28 Haziran 2024." in text
    assert "2026" not in json.dumps(v, ensure_ascii=False)


def test_view_step8_from_review():
    a = _analysis([("START", "RAN", {})])
    waiting = _step(view.build_view(a, today=TODAY), 8)
    assert waiting["status"] == "waiting" and waiting["detail"] == "Sizi bekliyor"
    done = _step(view.build_view(a, today=TODAY, review=("REJECT", "x")), 8)
    assert done["status"] == "reviewed" and "Reddedildi" in done["detail"]


def test_view_gate_warnings(tmp_path, monkeypatch):
    with synthetic(tmp_path):
        analysis, q = _run_with_gate(
            lambda a, e: GateResult("PASS_WITH_WARNINGS", (), ("dikkat",)), monkeypatch
        )
        v = view.build_view(analysis, today=q.today)
    assert _step(v, 3)["status"] == "done"
    n = _notice(v, "gate_warnings")
    assert n is not None and "dikkat" in n["text"]
    assert _notice(v, "hard_block") is None


def test_view_is_json_serialisable(tmp_path):
    with synthetic(tmp_path):
        q, analysis = _run_family(tmp_path, "sector_laggard")
        v = view.build_view(analysis, today=q.today, review=("ACCEPT", "tamam"))
    text = json.dumps(v, ensure_ascii=False)
    assert json.loads(text)["analysis_id"] == analysis.analysis_id


def test_view_notices_translate_gate_texts(tmp_path, monkeypatch):
    with synthetic(tmp_path):
        analysis, q = _run_with_gate(
            lambda a, e: GateResult("PASS_WITH_WARNINGS", (), ("FEW_TRADES", "Odd tool text")),
            monkeypatch,
        )
        v = view.build_view(analysis, today=q.today)
    text = _notice(v, "gate_warnings")["text"]
    assert "Uyarı: Az işlem: sonuç güvenilir değil." in text
    assert "\nAraç uyarısı (İngilizce): Odd tool text" in text
    assert "Uyarı: Araç uyarısı" not in text
    assert "FEW_TRADES" not in text


def test_view_hard_block_reasons_in_turkish(tmp_path, monkeypatch):
    with synthetic(tmp_path):
        analysis, q = _run_with_gate(
            lambda a, e: GateResult("HARD_BLOCK", ("no quality check was run",), ()),
            monkeypatch,
        )
        v = view.build_view(analysis, today=q.today)
    assert "Engel: Veri kalitesi denetimi çalışmadı." in _notice(v, "hard_block")["text"]


def test_view_gate_status_from_risk_gate_detail():
    a = _analysis(
        [
            ("START", "RAN", {"scenario": "PRICE_SUMMARY"}),
            ("RISK_GATE", "RAN", {"status": "PASS_WITH_WARNINGS"}),
        ],
        gate_status="PASS",
        intent={"scenario": "PRICE_SUMMARY", "ticker": "AKBNK", "language": "tr"},
    )
    v = view.build_view(a, today=TODAY)
    assert v["gate"]["status"] == "PASS_WITH_WARNINGS"
    assert _step(v, 3)["detail"] == "Uyarıyla geçti"
    assert _step(v, 3)["code"] == "PASS_WITH_WARNINGS"


def test_view_step8_absent_when_not_reviewable():
    a = _analysis([("START", "FAILED", {})], outcome="MODEL_UNAVAILABLE")
    v = view.build_view(a, today=TODAY, review=("ACCEPT", "x"))
    assert v["reviewable"] is False
    assert _step(v, 8)["status"] == "absent" and _step(v, 8)["detail"] == ""


def test_apply_review_updates_step8_only_when_reviewable():
    a = _analysis([("START", "RAN", {})])
    v = view.build_view(a, today=TODAY)
    assert _step(v, 8)["status"] == "waiting"
    view.apply_review(v, ("MODIFY", "x"))
    assert _step(v, 8)["status"] == "reviewed" and _step(v, 8)["detail"] == "Değiştirildi"
    view.apply_review(v, None)
    assert _step(v, 8)["status"] == "waiting" and _step(v, 8)["detail"] == "Sizi bekliyor"
    gone = view.build_view(
        _analysis([("START", "FAILED", {})], outcome="MODEL_UNAVAILABLE"), today=TODAY
    )
    view.apply_review(gone, ("ACCEPT", "x"))
    assert _step(gone, 8)["status"] == "absent"
    assert view.apply_review({"question": "no steps"}, ("ACCEPT", "x")) == {"question": "no steps"}


def _validator_view(problems):
    detail = {"eligible": ["WATCH"], "attempts": 2, "fallback": False, "problems": problems}
    a = _analysis(
        [
            ("START", "RAN", {"scenario": "PRICE_SUMMARY"}),
            ("GENERATE_EXPLANATION", "RAN", detail),
        ],
        intent={"scenario": "PRICE_SUMMARY", "ticker": "AKBNK", "language": "tr"},
    )
    return _notice(view.build_view(a, today=TODAY), "validator")["text"].split("\n")


def test_validator_problems_in_turkish_with_original_kept_aside():
    lines = _validator_view(
        [
            ["advice or prediction language: 'should'", "E9 is not an evidence item"],
            ["number 12.3 is not in the committed evidence or the question", "odd new text"],
        ]
    )
    assert lines[0] == "Doğrulayıcı 2 model cevabını reddetti."
    assert lines[1] == "Deneme 1: Tavsiye ya da tahmin dili: 'should'. E9 kanıt listesinde yok."
    assert lines[2] == "Deneme 2: 12,3 sayısı kesinleşmiş kanıtlarda ya da soruda yok."
    assert lines[3] == f"{view.VALIDATOR_ORIGINAL}odd new text"
    assert len(lines) == 4


def test_validator_problem_fully_unknown_still_names_the_attempt():
    lines = _validator_view([["odd new text"]])
    assert lines[1] == "Deneme 1: Doğrulayıcının iletisi çevrilemedi."
    assert lines[2] == "Doğrulayıcının özgün iletisi: odd new text"


def test_step_tools_carry_the_error_code():
    calls = [
        session.ToolCallRecord(
            1, "LOAD_MARKET_DATA", "get_stock_history", {}, {"error": "X"}, None
        ),
        session.ToolCallRecord(2, "LOAD_MARKET_DATA", "get_index_history", {}, {"a": 1}, "r2"),
        session.ToolCallRecord(3, "LOAD_MARKET_DATA", "get_index_history", {}, {}, None, False),
    ]
    a = _analysis([("START", "RAN", {}), ("LOAD_MARKET_DATA", "RAN", {})], calls=calls)
    tools = _step(view.build_view(a, today=TODAY), 2)["tools"]
    assert [t["error"] for t in tools] == ["X", None, None]
    assert [t["allowed"] for t in tools] == [True, True, False]


def test_step5_names_the_strategy_by_letter_with_code_aside():
    calls = [
        session.ToolCallRecord(
            1, "RUN_BACKTEST", "run_backtest", {"strategy": "A_TECHNICAL"}, {"x": 1}, "r1"
        ),
    ]
    a = _analysis([("START", "RAN", {}), ("RUN_BACKTEST", "RAN", {})], calls=calls)
    step = _step(view.build_view(a, today=TODAY), 5)
    assert step["detail"] == "Strateji A"
    assert step["code"] == "A_TECHNICAL"
    assert _step(view.build_view(a, today=TODAY), 1)["code"] == ""
