"""WSP-4 scripts (plan 2026-12-06-wsp4, Tasks 3-5). Synthetic plans and evidence only."""

import importlib
import json
import sys
from pathlib import Path

from bist_harness.harness import planned_explain as px
from bist_harness.harness.evidence import Evidence
from bist_harness.harness.plan import Plan, SubQuestion

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def _script(name):
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    return importlib.import_module(name)


def _ev(i, committed=True):
    return Evidence(
        label=f"E{i}",
        tool="window_stats",
        result_id="r1",
        field="x",
        value=i,
        sentence=f"Satir {i} degeri {i}.",
        committed=committed,
    )


def _item(qid="Q01"):
    evidence = [_ev(i) for i in range(1, 15)]
    plan = Plan(
        subquestions=(
            SubQuestion("S1", "Birinci donemde getiri ne oldu?", "RETURN", ("AAA",), ()),
            SubQuestion("S2", "Iki donemde ayni sekilde mi calisti?", "JUDGEMENT", ("AAA",), ()),
            SubQuestion("S3", "Etiket ne?", "LABEL", ("AAA",), ()),
            SubQuestion("S4", "Hesaplanamayan", "RETURN", ("ZZZ",), (), unanswerable="UNKNOWN"),
        )
    )
    groups = {"S1": [f"E{i}" for i in range(1, 13)], "S3": ["E13"], "S4": []}
    return {
        "id": qid,
        "question": "Sentetik soru?",
        "language": "tr",
        "scenario": None,
        "evidence": evidence,
        "groups": groups,
        "plan": plan,
        "eligible": ["WATCH", "NO_SIGNAL"],
    }


def _reply(text, action="WATCH"):
    return json.dumps({"action": action, "explanation": text}, ensure_ascii=False)


# --- Task 3: wsp4_turns ------------------------------------------------------------------------


def test_build_turns_one_per_chunk_and_marks_judgement():
    turns = _script("wsp4_turns").build_turns([_item()], set_no=2)
    assert [t.record_id for t in turns] == ["Q01:S1:0", "Q01:S1:1", "Q01:S2:0"]
    s1, s2 = turns[0], turns[2]
    assert not s1.reference["judgement"] and s1.reference["system_A"] is None
    assert s2.reference["judgement"] and s2.reference["system_A"] == px.judgement_prompt(
        ["WATCH", "NO_SIGNAL"], "tr", "A"
    )
    assert s1.messages[0]["content"] == px._sub_prompt(["WATCH", "NO_SIGNAL"], "tr")
    assert s2.reference["set"] == 2 and s2.tools == [] and s2.kind == "explanation"
    assert "E1: Satir 1" in s2.messages[1]["content"]  # the other groups' lines
    assert "E11:" not in s1.messages[1]["content"]  # the first chunk holds 10 lines


def test_set_number_from_the_pickle_name():
    turns = _script("wsp4_turns")
    assert turns.set_number(Path("inputs_heldout.pkl")) == 1
    assert turns.set_number(Path("x/inputs_heldout3.pkl")) == 3


def test_read_counts_unparsed_replies_apart():
    out = _script("wsp4_turns").read_outputs(
        {2: [_item()]},
        [
            {"config": "L", "record_id": "Q01:S2:0", "reply": "duz metin"},
            {"config": "L", "record_id": "Q01:S1:0", "reply": _reply("yargi degil")},
        ],
    )
    assert out["L"]["subs"] == 1 and out["L"]["unparsed"] == 1 and out["L"]["verdicts"] == 0


def test_read_counts_a_verdict_and_not_a_restatement():
    rows = [
        {
            "config": "W",
            "record_id": "Q01:S2:0",
            "reply": _reply("Hayir, ikinci donemde zayif [E1]."),
        },
        {"config": "L", "record_id": "Q01:S2:0", "reply": _reply("Satir 1 degeri 1. [E1]")},
    ]
    out = _script("wsp4_turns").read_outputs({2: [_item()]}, rows)
    assert out["W"]["verdicts"] == 1 and out["L"]["verdicts"] == 0
    row = out["W"]["rows"][0]
    assert row["qid"] == "Q01" and row["sub"] == "S2" and row["verdict"]
    assert row["ask"].startswith("Iki donemde") and "E1" in row["evidence"]


def test_read_joins_chunks_of_one_sub_question():
    rows = [
        {"config": "W", "record_id": "Q01:S2:0", "reply": _reply("Satir 1 degeri 1. [E1]")},
        {"config": "W", "record_id": "Q01:S2:1", "reply": _reply("Evet, iki donemde de [E2].")},
    ]
    out = _script("wsp4_turns").read_outputs({2: [_item()]}, rows)
    assert out["W"]["subs"] == 1 and out["W"]["verdicts"] == 1


def test_read_cli_prints_one_line_per_config(tmp_path, capsys):
    import pickle

    turns = _script("wsp4_turns")
    pkl = tmp_path / "inputs_heldout2.pkl"
    pkl.write_bytes(pickle.dumps([_item()]))
    outputs = tmp_path / "tune.jsonl"
    outputs.write_text(
        json.dumps({"config": "L14-a2", "record_id": "Q01:S2:0", "reply": _reply("Evet [E1].")})
        + "\n",
        encoding="utf-8",
    )
    out = tmp_path / "rows.jsonl"
    assert turns.main(["read", str(outputs), "--pkl", str(pkl), "--out", str(out)]) == 0
    assert "L14-a2" in capsys.readouterr().out
    assert json.loads(out.read_text(encoding="utf-8").splitlines()[0])["config"] == "L14-a2"
