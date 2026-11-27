"""Tests for scripts/wsp_evaluate.py (Task 12, EC-057): synthetic data only, CPU only.

The held-out sets are sealed while the editor sessions run; nothing here reads them.
"""

from __future__ import annotations

import dataclasses
import importlib
import json
import shutil
import sys
from pathlib import Path

import pytest

from tests.test_scripts_tables import record as harness_record
from tests.test_wsp import (
    DATES,
    _prompt,
    _xml_call,
    intent_record,
    tool_record,
)

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def _script():
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    return importlib.import_module("wsp_evaluate")


# --- arms and names ---------------------------------------------------------------------------
def test_parse_arm_and_model_names():
    ev = _script()
    assert ev.parse_arm("w2") == ("W", 2)
    assert ev.parse_arm("R3") == ("R", 3)
    assert ev.parse_arm("l") == ("L", 0)
    assert ev.parse_arm("b0") == ("B0", 0)
    assert ev.parse_arm("p1") == ("P", 1)
    for bad in ("x1", "w", "w0", "l2", ""):
        with pytest.raises(ValueError):
            ev.parse_arm(bad)
    assert ev.arm_label("W", 2) == "W2" and ev.arm_label("L", 0) == "L"
    assert ev.arm_model("defect", "W", 2) == "bist-0p8b-defect-w2"
    assert ev.arm_model("capability", "R", 1) == "bist-0p8b-capability-r1"
    assert ev.arm_model("defect", "B0", 0) == "bist-0p8b-base"
    assert ev.arm_model("defect", "L", 0) == "bist-0p8b-r16"
    # N and P do not change the weights: they run on L (P with the addendum)
    assert ev.arm_model("defect", "N", 1) == "bist-0p8b-r16"
    assert ev.arm_model("defect", "P", 1) == "bist-0p8b-r16"
    # a W trial without an edit is L
    assert ev.arm_model("defect", "W", 2, no_edit=True) == "bist-0p8b-r16"


def test_base_url_must_be_local():
    ev = _script()
    assert ev.local_base_url("http://127.0.0.1:11434/") == "http://127.0.0.1:11434"
    assert ev.local_base_url("http://localhost:11434") == "http://localhost:11434"
    for other in ("http://192.0.2.1:11434", "http://example.org:11434", "not a url"):
        with pytest.raises(ValueError, match="local"):
            ev.local_base_url(other)


# --- the 9B rule ---------------------------------------------------------------------------------
def test_nine_b_rule_boundaries():
    ev = _script()
    rule = ev.nine_b_rule
    # L has 20 defect records; mean of R is 20; three W trials
    ok = rule(
        w_defects=[16, 16, 16], l_defects=20, r_defects=[20, 20, 20], w_match=[100] * 3, l_match=100
    )
    assert ok["transfer"] is True
    assert ok["vs_l"] == 4 and ok["vs_r"] == 4 and ok["match_drop"] == 0
    # exactly 4 records better on both counts passes ("at least 4"); 3.67 does not
    near = rule(
        w_defects=[16, 16, 17], l_defects=20, r_defects=[20, 20, 20], w_match=[100] * 3, l_match=100
    )
    assert near["transfer"] is False and near["vs_l"] == pytest.approx(11 / 3)
    # better than L by 4 but not than R: no transfer
    vs_r = rule(
        w_defects=[16, 16, 16], l_defects=20, r_defects=[19, 19, 19], w_match=[100] * 3, l_match=100
    )
    assert vs_r["transfer"] is False and vs_r["vs_r"] == 3
    # better than R by 4 but not than L
    vs_l = rule(
        w_defects=[16, 16, 16], l_defects=19, r_defects=[20, 20, 20], w_match=[100] * 3, l_match=100
    )
    assert vs_l["transfer"] is False
    # outcome match: exactly 2 records below L is allowed, 2.33 is not
    two = rule(
        w_defects=[10] * 3, l_defects=20, r_defects=[20] * 3, w_match=[98, 98, 98], l_match=100
    )
    assert two["transfer"] is True and two["match_drop"] == 2
    more = rule(
        w_defects=[10] * 3, l_defects=20, r_defects=[20] * 3, w_match=[98, 98, 97], l_match=100
    )
    assert more["transfer"] is False and more["match_drop"] == pytest.approx(7 / 3)
    # float noise at the boundary does not flip the verdict
    noisy = rule(
        w_defects=[16.0, 16.0, 16.0],
        l_defects=20,
        r_defects=[20.0, 20.0, 20.0],
        w_match=[98.0, 98.0, 98.0],
        l_match=100,
    )
    assert noisy["transfer"] is True


def test_nine_b_rule_needs_three_w_trials_and_reports_missing_ones():
    ev = _script()
    short = ev.nine_b_rule(
        w_defects=[1, 1], l_defects=20, r_defects=[20] * 3, w_match=[100] * 2, l_match=100
    )
    assert short["transfer"] is None and "three" in short["reason"]
    # a trial that did not run is None: the rule is not decided
    gap = ev.nine_b_rule(
        w_defects=[1, None, 1],
        l_defects=20,
        r_defects=[20] * 3,
        w_match=[100, None, 100],
        l_match=100,
    )
    assert gap["transfer"] is None


# --- single turn --------------------------------------------------------------------------------
SECTOR_STATE = "RUN_SECTOR_RELATIVE_ANALYSIS"


def sector_prompt(i: int, ticker: str = "EKGYO"):
    call = (
        "rank_sector_relative_strength",
        {"sector": "Real Estate", "horizon_days": 20, "as_of": DATES["end"]},
    )
    return _prompt(tool_record(i, ticker, state=SECTOR_STATE, calls=[call]))


def sector_reply(prompt, sector: str) -> str:
    target = prompt.reference["target"]["tool_calls"][0]["function"]
    return _xml_call(target["name"], {**target["arguments"], "sector": sector})


class FakeModel:
    """Stands in for wsp.forward.Model: replies from a function of the prompt."""

    def __init__(self, reply):
        self.reply = reply
        self.seen: list = []

    def generate(self, prompts, *, max_new_tokens=512):
        self.seen.append(list(prompts))
        return [self.reply(p) for p in prompts]


def test_single_turn_defect_target_reports_both_wrong_argument_rates():
    ev = _script()
    sector = [sector_prompt(i) for i in range(4)]
    other = _prompt(tool_record(9))  # a LOAD_MARKET_DATA turn: not a sector turn
    prompts = [*sector, other]
    wrong = {sector[0].record_id, sector[1].record_id}

    def reply(p):
        if p.record_id == other.record_id:
            return _xml_call("get_stock_history", {"ticker": "EKGYO", **DATES}) + _xml_call(
                "get_index_history", {"index": "XU100", **DATES}
            )
        return sector_reply(p, "Steel" if p.record_id in wrong else "Real Estate")

    out = ev.evaluate_single_turn(FakeModel(reply), prompts, "defect")
    assert out["target"] == "defect" and out["turns"] == 5
    assert out["wrong_argument"] == {"count": 2, "eligible": 5, "rate": pytest.approx(0.4)}
    assert out["wrong_argument_sector"] == {"count": 2, "eligible": 4, "rate": pytest.approx(0.5)}
    assert "score" in out and set(out["defects"]) >= {"wrong_argument", "missing_call"}


def test_single_turn_chunks_prompts_and_applies_the_addendum():
    ev = _script()
    prompts = [sector_prompt(i) for i in range(5)]
    model = FakeModel(lambda p: sector_reply(p, "Real Estate"))
    ev.evaluate_single_turn(
        model, prompts, "defect", addendum="Use the sector the question names.", chunk=2
    )
    assert [len(c) for c in model.seen] == [2, 2, 1]
    sent = model.seen[0][0]
    system = sent.messages[0]["content"]
    assert system.endswith("Use the sector the question names.")
    assert prompts[0].messages[0]["content"] != system  # the input prompt is not changed


def test_single_turn_capability_target_ticker_accuracy_and_company_names():
    ev = _script()
    by_code = _prompt(intent_record(0, "EKGYO"))
    gubrf = intent_record(1, "GUBRF")
    named = _prompt(
        dataclasses.replace(
            gubrf,
            messages=[gubrf.messages[0], {"role": "user", "content": "Gübre Fabrikaları nasıl?"}],
        )
    )
    replies = {
        by_code.record_id: by_code.reference["target"]["content"],
        named.record_id: json.dumps(
            {**json.loads(named.reference["target"]["content"]), "ticker": "GUBRE"}
        ),
    }
    out = ev.evaluate_single_turn(
        FakeModel(lambda p: replies[p.record_id]), [by_code, named], "capability"
    )
    assert out["ticker"] == {"hits": 1, "n": 2, "rate": pytest.approx(0.5)}
    assert out["ticker_by_code"] == {"hits": 1, "n": 1, "rate": pytest.approx(1.0)}
    assert out["ticker_company_name"] == {"hits": 0, "n": 1, "rate": pytest.approx(0.0)}


def test_prompts_for_target_picks_the_target_kinds(tmp_path):
    ev = _script()
    from bist_harness.finetune.record import write_jsonl
    from tests.test_wsp import records

    path = tmp_path / "set.jsonl"
    write_jsonl(records(), path)
    defect = ev.prompts_for(path, "defect")
    capability = ev.prompts_for(path, "capability", limit=3)
    assert {p.kind for p in defect} == {"tool"} and len(defect) == 5
    assert {p.kind for p in capability} == {"intent"} and len(capability) == 3


# --- the P arm: a system-prompt addendum ---------------------------------------------------------
def test_with_addendum_extends_the_system_message_or_adds_one():
    ev = _script()
    msgs = [{"role": "system", "content": "S"}, {"role": "user", "content": "U"}]
    out = ev.with_addendum(msgs, "ADD")
    assert out[0]["content"] == "S\n\nADD" and msgs[0]["content"] == "S"
    bare = ev.with_addendum([{"role": "user", "content": "U"}], "ADD")
    assert bare[0] == {"role": "system", "content": "ADD"} and bare[1]["role"] == "user"
    assert ev.with_addendum(msgs, "") == msgs


def test_addendum_client_forwards_chat_with_the_addendum():
    ev = _script()

    class Inner:
        model = "m"

        def __init__(self):
            self.calls = []

        def chat(self, messages, tools=None, **kwargs):
            self.calls.append((messages, tools, kwargs))
            return "reply"

        def other(self):
            return 7

    inner = Inner()
    client = ev.AddendumClient(inner, "ADD")
    assert client.model == "m" and client.other() == 7
    assert client.chat([{"role": "system", "content": "S"}], [{"t": 1}], format="json") == "reply"
    messages, tools, kwargs = inner.calls[0]
    assert messages[0]["content"].endswith("ADD") and tools == [{"t": 1}]
    assert kwargs == {"format": "json"}


# --- harness metrics ------------------------------------------------------------------------------
def with_rejection(rec, code, *, source="model"):
    rec = json.loads(json.dumps(rec))
    rec["tool_calls"].append(
        {
            "seq": 2,
            "state": SECTOR_STATE,
            "tool": "rank_sector_relative_strength",
            "arguments": {"sector": "Steel"},
            "allowed": False,
            "source": source,
            "output": {"error": {"code": code, "message": "x"}},
        }
    )
    return rec


def test_defect_records_count_records_with_a_model_call_rejected_as_intent_mismatch():
    ev = _script()
    clean = harness_record("D", "Q1")
    mismatch = with_rejection(harness_record("D", "Q2"), "INTENT_MISMATCH")
    twice = with_rejection(
        with_rejection(harness_record("D", "Q3"), "INTENT_MISMATCH"), "INTENT_MISMATCH"
    )
    invalid = with_rejection(harness_record("D", "Q4"), "INVALID_CALL")
    harness_made = with_rejection(harness_record("D", "Q5"), "INTENT_MISMATCH", source="harness")
    recs = [clean, mismatch, twice, invalid, harness_made]
    assert ev.defect_records(recs) == 2  # a record counts once, however many calls were rejected


def test_harness_metrics_separates_the_target_scenario():
    ev = _script()
    sector_ok = harness_record("D", "Q1", outcome="HOLD")
    sector_ok["intent"] = {"scenario": "SECTOR_LAGGARD", "ticker": "TOASO"}
    sector_ok["expected"] = {"scenarios": ["SECTOR_LAGGARD"], "outcomes": ["ANALYSIS"]}
    sector_bad = with_rejection(
        harness_record("D", "Q2", outcome="REFUSED_ADVICE"), "INTENT_MISMATCH"
    )
    sector_bad["expected"] = {"scenarios": ["SECTOR_LAGGARD"], "outcomes": ["ANALYSIS"]}
    sector_bad["intent"] = {"scenario": "SECTOR_LAGGARD", "ticker": "TOASO"}
    trend = harness_record("D", "Q3", outcome="HOLD")  # scenario TREND: another scenario
    trend_fb = harness_record("D", "Q4", outcome="WATCH", answer_by="harness")
    trend_fb["trail"] = [
        {"state": "GENERATE_EXPLANATION", "status": "RAN", "detail": {"fallback": True}}
    ]
    not_d = harness_record("E", "Q9")
    out = ev.harness_metrics([sector_ok, sector_bad, trend, trend_fb, not_d])
    assert out["records"] == 4  # experiment D only
    assert out["defect_records"] == 1
    assert out["outcome_match"] == {"hits": 3, "n": 4}
    assert out["acceptance"]["accepted"] == 3 and out["acceptance"]["n"] == 4
    assert out["other_scenarios"]["records"] == 2
    assert out["other_scenarios"]["outcome_match"] == {"hits": 2, "n": 2}
    assert out["other_scenarios"]["acceptance"]["accepted"] == 1
    assert out["ticker_accuracy_raw"] is None or 0 <= out["ticker_accuracy_raw"] <= 1


# --- edits to weights -----------------------------------------------------------------------------
NAME_A = "model.language_model.layers.2.mlp.up_proj.weight"
NAME_B = "model.language_model.layers.5.mlp.down_proj.weight"
NAME_C = "model.language_model.layers.5.input_layernorm.weight"


def tiny_checkpoint(folder: Path, *, shards: int = 1):
    # the train group is not a default group: without torch these tests skip, not fail
    torch = pytest.importorskip("torch")
    save_file = pytest.importorskip("safetensors.torch").save_file

    g = torch.Generator().manual_seed(4)
    tensors = {
        NAME_A: (0.02 * torch.randn(16, 16, generator=g)).to(torch.bfloat16),
        NAME_B: (0.02 * torch.randn(16, 16, generator=g)).to(torch.bfloat16),
        NAME_C: torch.ones(16, dtype=torch.bfloat16),
    }
    folder.mkdir(parents=True)
    (folder / "config.json").write_text('{"architectures": []}', encoding="utf-8")
    (folder / "tokenizer.json").write_text("{}", encoding="utf-8")
    if shards == 1:
        save_file(tensors, folder / "model.safetensors", metadata={"format": "pt"})
        return tensors
    names = list(tensors)
    weight_map = {}
    for k in range(shards):
        part = {n: tensors[n] for n in names[k::shards]}
        file = f"model-0000{k + 1}-of-0000{shards}.safetensors"
        save_file(part, folder / file, metadata={"format": "pt"})
        weight_map.update({n: file for n in part})
    (folder / "model.safetensors.index.json").write_text(
        json.dumps({"metadata": {}, "weight_map": weight_map}), encoding="utf-8"
    )
    return tensors


def write_edit(path: Path, tensors: dict):
    torch = pytest.importorskip("torch")
    save_file = pytest.importorskip("safetensors.torch").save_file

    new = {}
    for name in (NAME_A, NAME_B):
        t = tensors[name].clone()
        t[0, :4] = t[0, :4] + torch.tensor([0.05, -0.05, 0.05, -0.05], dtype=torch.bfloat16)
        new[name] = t
    new = {NAME_A: new[NAME_A], NAME_B: new[NAME_B]}
    save_file(new, path, metadata={"format": "pt"})
    return new


@pytest.mark.parametrize("shards", [1, 2])
def test_build_arm_weights_for_w_and_r(tmp_path, shards):
    torch = pytest.importorskip("torch")
    from safetensors.torch import load_file

    ev = _script()
    merged = tmp_path / "merged"
    base = tiny_checkpoint(merged, shards=shards)
    edits_path = tmp_path / "edits.safetensors"
    made = write_edit(edits_path, base)

    w = ev.build_arm_weights(merged, tmp_path / "w1", "W", 1, edits_path)
    assert w["no_edit"] is False and w["edit_stats"]["tensors"] == 2
    assert w["edit_stats"]["changed"] == 8
    for name, tensor in ev.read_checkpoint(tmp_path / "w1").items():
        expect = made.get(name, base[name])
        assert torch.equal(tensor, expect), name
    assert (tmp_path / "w1" / "config.json").is_file()

    r = ev.build_arm_weights(merged, tmp_path / "r1", "R", 1, edits_path)
    assert r["edit_stats"]["changed"] == w["edit_stats"]["changed"]
    assert r["edit_stats"]["relative_frobenius"] == pytest.approx(
        w["edit_stats"]["relative_frobenius"], rel=0.01
    )
    control = ev.read_checkpoint(tmp_path / "r1")
    assert not torch.equal(control[NAME_A], made[NAME_A])
    assert torch.equal(control[NAME_C], base[NAME_C])
    # the same trial number gives the same control; another number another one
    ev.build_arm_weights(merged, tmp_path / "r1b", "R", 1, edits_path)
    assert torch.equal(ev.read_checkpoint(tmp_path / "r1b")[NAME_A], control[NAME_A])
    ev.build_arm_weights(merged, tmp_path / "r2", "R", 2, edits_path)
    assert not torch.equal(ev.read_checkpoint(tmp_path / "r2")[NAME_A], control[NAME_A])
    assert load_file  # (imported for the format check below)


def test_build_arm_weights_without_an_edit_is_a_no_edit_trial(tmp_path):
    ev = _script()
    merged = tmp_path / "merged"
    tiny_checkpoint(merged)
    for edits_path in (None, tmp_path / "missing.safetensors"):
        out = ev.build_arm_weights(merged, tmp_path / "w2", "W", 2, edits_path)
        assert out["no_edit"] is True and out["edit_stats"] is None
        assert not (tmp_path / "w2").exists()  # nothing written: the arm is L
    empty = tmp_path / "empty.safetensors"
    from safetensors.torch import save_file

    save_file({}, empty)
    assert ev.build_arm_weights(merged, tmp_path / "w3", "W", 3, empty)["no_edit"] is True
    # R of a no-edit W is no edit either
    assert ev.build_arm_weights(merged, tmp_path / "r3", "R", 3, empty)["no_edit"] is True


def test_build_arm_weights_rejects_a_forbidden_edit(tmp_path):
    torch = pytest.importorskip("torch")
    from safetensors.torch import save_file

    ev = _script()
    merged = tmp_path / "merged"
    tiny_checkpoint(merged)
    bad = tmp_path / "bad.safetensors"
    save_file({NAME_C: torch.full((16,), 2.0, dtype=torch.bfloat16)}, bad)
    with pytest.raises(ValueError, match="constant"):
        ev.build_arm_weights(merged, tmp_path / "w1", "W", 1, bad)
    ghost = tmp_path / "ghost.safetensors"
    save_file({"no.such.weight": torch.zeros(2)}, ghost)
    with pytest.raises(KeyError, match="no.such.weight"):
        ev.build_arm_weights(merged, tmp_path / "w1", "W", 1, ghost)


# --- materialise: GGUF export and Ollama -------------------------------------------------------
def test_materialise_exports_q8_0_under_the_arm_name(tmp_path, monkeypatch):
    ev = _script()
    merged = tmp_path / "merged"
    base = tiny_checkpoint(merged)
    edits_path = tmp_path / "edits.safetensors"
    write_edit(edits_path, base)
    calls: list = []

    def convert(merged_dir, gguf_path, *, llama_cpp):
        calls.append(("convert", Path(merged_dir).name, Path(gguf_path).name))
        Path(gguf_path).write_bytes(b"f16")
        return Path(gguf_path)

    def quantize(f16, out, quant, *, llama_quantize):
        calls.append(("quantize", quant))
        Path(out).write_bytes(b"q8")
        return Path(out)

    def register(gguf, *, name, template_from, num_ctx):
        calls.append(("register", name, template_from, num_ctx, Path(gguf).name))
        return Path(gguf).parent / "Modelfile"

    monkeypatch.setattr(ev.export, "convert_to_gguf", convert)
    monkeypatch.setattr(ev.export, "quantize_gguf", quantize)
    monkeypatch.setattr(ev.export, "register_gguf", register)
    info = ev.materialise(
        "defect",
        "w1",
        merged_dir=merged,
        work=tmp_path / "work",
        edits_path=edits_path,
        llama_cpp=Path("llama.cpp"),
        llama_quantize=Path("quantize"),
        template_from="qwen3.5:0.8b",
        num_ctx=8192,
    )
    assert info["model"] == "bist-0p8b-defect-w1" and info["no_edit"] is False
    assert calls == [
        ("convert", "weights", "model-f16.gguf"),
        ("quantize", "q8_0"),
        ("register", "bist-0p8b-defect-w1", "qwen3.5:0.8b", 8192, "model-q8_0.gguf"),
    ]
    saved = json.loads((tmp_path / "work" / "defect" / "w1" / "arm.json").read_text("utf-8"))
    assert saved["model"] == "bist-0p8b-defect-w1" and saved["edit_stats"]["changed"] == 8
    assert saved["quant"] == "q8_0"
    # the weights stay for the single-turn stage; the f16 GGUF is deleted
    assert (tmp_path / "work" / "defect" / "w1" / "weights" / "model.safetensors").is_file()
    assert not (tmp_path / "work" / "defect" / "w1" / "model-f16.gguf").exists()


def test_materialise_n_p_and_no_edit_export_nothing(tmp_path, monkeypatch):
    ev = _script()
    merged = tmp_path / "merged"
    tiny_checkpoint(merged)

    def boom(*a, **k):
        raise AssertionError("no export expected")

    monkeypatch.setattr(ev.export, "register_gguf", boom)
    advice = tmp_path / "advice.md"
    advice.write_text("Use the sector the question names.\n", encoding="utf-8")
    kw = {
        "merged_dir": merged,
        "work": tmp_path / "work",
        "llama_cpp": Path("x"),
        "llama_quantize": Path("y"),
        "template_from": "t",
        "num_ctx": 1,
    }
    n = ev.materialise("defect", "n1", **kw)
    assert n["model"] == "bist-0p8b-r16" and n["no_edit"] is False and n["addendum"] is None
    p = ev.materialise("defect", "p1", advice_path=advice, **kw)
    assert p["model"] == "bist-0p8b-r16"
    assert p["addendum"] == "Use the sector the question names."
    w = ev.materialise("defect", "w2", edits_path=None, **kw)
    assert w["no_edit"] is True and w["model"] == "bist-0p8b-r16"


# --- harness run: the local Ollama only -----------------------------------------------------------
def test_run_harness_uses_dev60_d_two_repeats_and_the_local_url(tmp_path, monkeypatch):
    ev = _script()
    seen = {}

    def fake_run_eval(questions, client, **kwargs):
        seen.update(questions=questions, client=client, **kwargs)
        out = kwargs["out_dir"]
        out.mkdir(parents=True)
        recs = [harness_record("D", q["id"], repeat=r) for q in questions for r in (0, 1)]
        (out / "records.jsonl").write_text(
            "\n".join(json.dumps(r) for r in recs) + "\n", encoding="utf-8"
        )
        return {}

    monkeypatch.setattr(ev, "run_eval", fake_run_eval)
    monkeypatch.setattr(ev, "load_question_set", lambda path: [{"id": "A"}, {"id": "B"}])
    monkeypatch.setattr(ev.question_set, "file_sha256", lambda path: "abc")
    out = ev.run_harness(
        "bist-0p8b-defect-w1",
        questions_file=tmp_path / "dev60.jsonl",
        out_dir=tmp_path / "eval",
        base_url="http://127.0.0.1:11434",
        today="2026-11-26",
    )
    assert seen["experiments"] == ["D"] and seen["repeats"] == 2
    assert seen["client"].model == "bist-0p8b-defect-w1"
    assert seen["endpoint"] == "local Ollama on this machine"
    assert seen["question_set_sha256"] == "abc"
    assert out["records"] == 4
    with pytest.raises(ValueError, match="local"):
        ev.run_harness(
            "m",
            questions_file=tmp_path / "d.jsonl",
            out_dir=tmp_path / "e2",
            base_url="http://10.0.0.7:11434",
            today="2026-11-26",
        )
    # the P arm wraps the client with the addendum
    ev.run_harness(
        "bist-0p8b-r16",
        questions_file=tmp_path / "dev60.jsonl",
        out_dir=tmp_path / "eval-p",
        today="2026-11-26",
        addendum="ADD",
    )
    assert isinstance(seen["client"], ev.AddendumClient)


# --- the table --------------------------------------------------------------------------------------
def write_result(root: Path, target: str, trial: str, **parts):
    folder = root / target / trial
    folder.mkdir(parents=True)
    for name, data in parts.items():
        (folder / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")


def test_write_table_has_arms_trials_rates_and_the_rule(tmp_path):
    ev = _script()
    root = tmp_path / "results"
    rate = lambda c, e: {"count": c, "eligible": e, "rate": c / e}  # noqa: E731
    stats = {"tensors": 2, "changed": 8, "layers": [2, 5], "relative_frobenius": 0.01}

    def harness(defects, match):
        return {
            "records": 120,
            "defect_records": defects,
            "outcome_match": {"hits": match, "n": 120},
            "acceptance": {"accepted": 110, "n": 120},
            "other_scenarios": {
                "records": 80,
                "outcome_match": {"hits": 70, "n": 80},
                "acceptance": {"accepted": 75, "n": 80},
            },
            "ticker_accuracy_raw": 0.9,
        }

    def single(c, e):
        return {
            "target": "defect",
            "turns": e,
            "wrong_argument": rate(c, e),
            "wrong_argument_sector": rate(c, e),
        }

    for arm, defects in (
        ("l", 20),
        ("w1", 16),
        ("w2", 16),
        ("w3", 16),
        ("r1", 20),
        ("r2", 20),
        ("r3", 20),
        ("n1", 20),
        ("p1", 18),
    ):
        write_result(
            root,
            "defect",
            arm,
            arm={
                "arm": arm.upper(),
                "model": "m",
                "no_edit": False,
                "edit_stats": stats if arm[0] in "wr" else None,
            },
            **{
                "single-turn-practice": single(2, 85),
                "single-turn-sealed": single(3, 85),
                "harness": harness(defects, 100),
            },
        )
    write_result(
        root,
        "defect",
        "w4",
        arm={"arm": "W4", "model": "bist-0p8b-r16", "no_edit": True, "edit_stats": None},
    )
    tokens = tmp_path / "tokens.json"
    tokens.write_text(json.dumps({"defect-W1": {"tokens": 1000, "tool_uses": 3}}), encoding="utf-8")
    out = tmp_path / "docs" / "results" / "2026-11-30-wsp-experiment.md"
    ev.write_table(root, out, tokens_path=tokens, date="2026-11-30")
    text = out.read_text(encoding="utf-8")
    assert "\r" not in text
    for needle in (
        "W1",
        "R3",
        "P1",
        "N1",
        "20 / 120",
        "16 / 120",
        "9B",
        "transfer",
        "no-edit",
        "1 000",
        "0.01",
        "changed",
    ):
        assert needle in text, needle
    assert "bist-0p8b" not in text.split("## ")[0]  # the title block has no model dump
    # the rule is applied to the table's numbers: mean W 16 vs L 20 and R 20: passes
    assert "Transfer: yes" in text
    # a missing arm shows a dash rather than failing
    assert "—" in text


def test_write_table_marks_the_rule_undecided_without_three_w_trials(tmp_path):
    ev = _script()
    root = tmp_path / "results"
    write_result(
        root,
        "defect",
        "l",
        arm={"arm": "L", "model": "m", "no_edit": False, "edit_stats": None},
        harness={
            "records": 120,
            "defect_records": 20,
            "outcome_match": {"hits": 100, "n": 120},
            "acceptance": {"accepted": 1, "n": 1},
            "other_scenarios": None,
            "ticker_accuracy_raw": None,
        },
    )
    out = tmp_path / "o.md"
    ev.write_table(root, out, tokens_path=None, date="2026-11-30")
    assert "Transfer: not decided" in out.read_text(encoding="utf-8")


# --- command line -----------------------------------------------------------------------------------
def test_cli_has_the_four_stages():
    ev = _script()
    parser = ev.build_parser()
    for argv in (
        [
            "materialise",
            "--target",
            "defect",
            "--arm",
            "w1",
            "--merged",
            "m",
            "--edits",
            "e",
            "--llama-cpp",
            "l",
            "--llama-quantize",
            "q",
            "--num-ctx",
            "8192",
        ],
        [
            "single-turn",
            "--target",
            "defect",
            "--arm",
            "w1",
            "--set",
            "sealed",
            "--data",
            "t.jsonl",
            "--model-dir",
            "m",
        ],
        ["harness", "--target", "defect", "--arm", "w1", "--questions-file", "d.jsonl"],
        ["table", "--out", "o.md"],
    ):
        args = parser.parse_args(argv)
        assert callable(args.func)
    assert (
        parser.parse_args(
            ["harness", "--target", "defect", "--arm", "l", "--questions-file", "d"]
        ).base_url
        == "http://127.0.0.1:11434"
    )
    with pytest.raises(SystemExit):
        parser.parse_args(
            [
                "single-turn",
                "--target",
                "defect",
                "--arm",
                "w1",
                "--set",
                "other",
                "--data",
                "t",
                "--model-dir",
                "m",
            ]
        )


# --- round 2: resume per arm, one arm on disk at a time ----------------------------------------------
class Exporter:
    """Records the export helpers' calls and writes small stand-in GGUF files."""

    def __init__(self, ev, monkeypatch, *, fail_quantize=False):
        self.calls: list = []
        self.models: set = set()
        self.fail_quantize = fail_quantize
        self.ev = ev
        monkeypatch.setattr(ev.export, "convert_to_gguf", self.convert)
        monkeypatch.setattr(ev.export, "quantize_gguf", self.quantize)
        monkeypatch.setattr(ev.export, "register_gguf", self.register)
        monkeypatch.setattr(ev, "ollama_models", lambda: set(self.models))

    def convert(self, merged_dir, gguf_path, *, llama_cpp):
        self.calls.append("convert")
        Path(gguf_path).write_bytes(b"f16")
        return Path(gguf_path)

    def quantize(self, f16, out, quant, *, llama_quantize):
        self.calls.append("quantize")
        if self.fail_quantize:
            raise RuntimeError("quantize failed")
        Path(out).write_bytes(b"q8")
        return Path(out)

    def register(self, gguf, *, name, template_from, num_ctx):
        found = sorted(p.name for p in Path(gguf).parent.glob("*.gguf"))
        self.calls.append(("register", name, found))
        self.models.add(name)
        return Path(gguf).parent / "Modelfile"


def mat_kwargs(tmp_path, merged, **extra):
    return {
        "merged_dir": merged,
        "work": tmp_path / "work",
        "llama_cpp": Path("l"),
        "llama_quantize": Path("q"),
        "template_from": "t",
        "num_ctx": 1,
        **extra,
    }


def test_check_disk_refuses_below_the_minimum(tmp_path, capsys):
    ev = _script()

    def usage(path):
        return (100, 90, 4 * 1024**3)

    with pytest.raises(RuntimeError, match=r"4\.0 GB free.*at least 5"):
        ev.check_disk(tmp_path, usage=usage)
    ok = ev.check_disk(tmp_path / "not" / "yet", usage=lambda p: (1, 1, 17 * 1024**3))
    assert ok == pytest.approx(17.0)
    assert "17.0 GB" in capsys.readouterr().out
    ev.check_disk(tmp_path, minimum_gb=2, usage=usage)  # 4 GB is enough for a 2 GB minimum


def test_materialise_deletes_ggufs_and_resumes_only_on_the_same_inputs(tmp_path, monkeypatch):
    torch = pytest.importorskip("torch")
    from safetensors.torch import save_file

    ev = _script()
    merged = tmp_path / "merged"
    base = tiny_checkpoint(merged)
    edits_path = tmp_path / "edits.safetensors"
    write_edit(edits_path, base)
    ex = Exporter(ev, monkeypatch)
    kw = mat_kwargs(tmp_path, merged, edits_path=edits_path)
    first = ev.materialise("defect", "w1", **kw)
    expected = ["convert", "quantize", ("register", "bist-0p8b-defect-w1", ["model-q8_0.gguf"])]
    assert ex.calls == expected
    folder = tmp_path / "work" / "defect" / "w1"
    assert list(folder.glob("*.gguf")) == []  # the blob lives in the Ollama store now
    assert first["inputs"]["edits_sha256"] and first.get("skipped") is not True
    # same inputs, model present: nothing is redone
    ex.calls.clear()
    again = ev.materialise("defect", "w1", **kw)
    assert ex.calls == [] and again["skipped"] is True and again["model"] == first["model"]
    # --force redoes it
    ev.materialise("defect", "w1", force=True, **kw)
    assert ex.calls[0] == "convert"
    # the model is gone from Ollama: redone
    ex.calls.clear()
    ex.models.clear()
    ev.materialise("defect", "w1", **kw)
    assert ex.calls[0] == "convert"
    # another edit (other sha): redone
    ex.calls.clear()
    other = tmp_path / "other.safetensors"
    t = base[NAME_A].clone()
    t[1, :3] += torch.tensor([0.07, -0.07, 0.07], dtype=torch.bfloat16)
    save_file({NAME_A: t}, other)
    ev.materialise("defect", "w1", **mat_kwargs(tmp_path, merged, edits_path=other))
    assert ex.calls[0] == "convert"
    # another base checkpoint: redone
    ex.calls.clear()
    other_base = tmp_path / "merged2"
    tiny_checkpoint(other_base)
    (other_base / "extra.json").write_text("{}", encoding="utf-8")
    ev.materialise("defect", "w1", **mat_kwargs(tmp_path, other_base, edits_path=other))
    assert ex.calls[0] == "convert"


def test_materialise_without_an_export_resumes_on_the_same_inputs(tmp_path, monkeypatch):
    ev = _script()
    merged = tmp_path / "merged"
    tiny_checkpoint(merged)
    Exporter(ev, monkeypatch)
    advice = tmp_path / "advice.md"
    advice.write_text("Use the sector.\n", encoding="utf-8")
    kw = mat_kwargs(tmp_path, merged, advice_path=advice)
    assert ev.materialise("defect", "p1", **kw).get("skipped") is not True
    assert ev.materialise("defect", "p1", **kw)["skipped"] is True
    advice.write_text("Another advice.\n", encoding="utf-8")
    again = ev.materialise("defect", "p1", **kw)
    assert again.get("skipped") is not True and again["addendum"] == "Another advice."


def test_materialise_removes_the_f16_gguf_when_quantising_fails(tmp_path, monkeypatch):
    ev = _script()
    merged = tmp_path / "merged"
    base = tiny_checkpoint(merged)
    edits_path = tmp_path / "edits.safetensors"
    write_edit(edits_path, base)
    Exporter(ev, monkeypatch, fail_quantize=True)
    with pytest.raises(RuntimeError, match="quantize failed"):
        ev.materialise("defect", "w1", **mat_kwargs(tmp_path, merged, edits_path=edits_path))
    assert list((tmp_path / "work" / "defect" / "w1").glob("*.gguf")) == []


def qfile(tmp_path: Path, text: str = "question set A\n") -> Path:
    path = tmp_path / "dev60.jsonl"
    if not path.exists():
        path.write_text(text, encoding="utf-8")
    return path


def write_run_dir(folder: Path, name: str, count: int, experiment: str = "D", marker=None):
    out = folder / name
    out.mkdir(parents=True, exist_ok=True)
    rows = [harness_record(experiment, f"Q{i}") for i in range(count)]
    (out / "records.jsonl").write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8"
    )
    if marker is not None:
        (out / "marker.json").write_text(json.dumps(marker), encoding="utf-8")


def put_rows(out: Path, rows: list[dict]) -> None:
    (out / "records.jsonl").write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8"
    )


def test_a_run_of_unavailable_or_failed_records_is_not_complete(tmp_path):
    ev = _script()
    kw = {"model": "m", "inputs_hash": "h", "key": {"k": 1}}
    folder = tmp_path / "arm"
    out = folder / "eval-1"
    write_run_dir(folder, "eval-1", 4, marker=kw)
    # right count, all MODEL_UNAVAILABLE (written while the local server was down)
    put_rows(out, [harness_record("D", f"Q{i}", outcome="MODEL_UNAVAILABLE") for i in range(4)])
    assert ev.newest_complete_run(folder, 4, **kw) is None
    # one record with an error is not complete either
    rows = [harness_record("D", f"Q{i}") for i in range(4)]
    rows[2]["error"] = "RuntimeError: boom"
    put_rows(out, rows)
    assert ev.newest_complete_run(folder, 4, **kw) is None
    # clean records: complete
    rows[2]["error"] = None
    put_rows(out, rows)
    assert ev.newest_complete_run(folder, 4, **kw) == out
    # harness_valid agrees
    saved = {**kw, "run": "eval-1", "expected": 4}
    (folder / "harness.json").write_text(json.dumps(saved), encoding="utf-8")
    assert ev.harness_valid(folder, **kw)
    rows[0]["outcome"] = "MODEL_UNAVAILABLE"
    put_rows(out, rows)
    assert not ev.harness_valid(folder, **kw)


def test_harness_stage_skips_an_arm_whose_newest_run_is_complete(tmp_path, monkeypatch):
    ev = _script()
    ran = []

    def fake_run(model, **kw):
        ran.append((model, kw["out_dir"].name))
        write_run_dir(kw["out_dir"].parent, kw["out_dir"].name, 4)
        return {"records": 4, "defect_records": 0}

    monkeypatch.setattr(ev, "run_harness", fake_run)
    monkeypatch.setattr(ev, "load_question_set", lambda path: [{"id": "A"}, {"id": "B"}])
    kw = {
        "work": tmp_path / "work",
        "questions_file": qfile(tmp_path),
        "base_url": ev.DEFAULT_BASE_URL,
        "repeats": 2,
        "today": "2026-11-26",
        "timeout": 1.0,
    }
    folder = tmp_path / "work" / "defect" / "l"
    write_run_dir(folder, "eval-20260101T000000Z", 3)  # an older, incomplete run
    first = ev.harness_stage("defect", "l", **kw)
    assert len(ran) == 1 and ran[0][0] == "bist-0p8b-r16" and first["records"] == 4
    assert (folder / "harness.json").is_file()
    # the newest eval dir is complete now: no second run
    second = ev.harness_stage("defect", "l", **kw)
    assert len(ran) == 1 and second["records"] == 4
    # harness.json lost but the records are complete: rebuilt from them, no run
    (folder / "harness.json").unlink()
    third = ev.harness_stage("defect", "l", **kw)
    assert len(ran) == 1 and third["records"] == 4 and (folder / "harness.json").is_file()
    # --force runs again, into a newer dir
    ev.harness_stage("defect", "l", force=True, **kw)
    assert len(ran) == 2


def pipeline_kwargs(tmp_path, merged, **extra):
    for name in ("val.jsonl", "test.jsonl"):
        if not (tmp_path / name).exists():
            (tmp_path / name).write_text(f"synthetic {name}\n", encoding="utf-8")
    return {
        "target": "defect",
        "arm_text": "w1",
        "merged_dir": merged,
        "work": tmp_path / "work",
        "llama_cpp": Path("l"),
        "llama_quantize": Path("q"),
        "template_from": "t",
        "num_ctx": 1,
        "practice_data": tmp_path / "val.jsonl",
        "sealed_data": tmp_path / "test.jsonl",
        "questions_file": qfile(tmp_path),
        **extra,
    }


def patch_stages(ev, monkeypatch, events: list, *, valid_harness: bool = True):
    monkeypatch.setattr(ev, "check_disk", lambda *a, **k: events.append("disk") or 20.0)
    monkeypatch.setattr(ev, "ollama_rm", lambda name: events.append(("rm", name)))

    def single(target, arm_text, *, work, data, set_name, model_dir=None, **kw):
        files = sorted(p.name for p in Path(model_dir).glob("*.safetensors"))
        events.append(("single", set_name, files))
        arm, n = ev.parse_arm(arm_text)
        folder = ev.arm_dir(work, target, arm, n)
        info = ev.load_arm(work, target, arm_text)
        stamp = {"inputs_hash": info.get("inputs_hash"), "model": info["model"]}
        key = ev.single_turn_key(
            set_name, data, kw.get("limit"), kw.get("chunk", ev.CHUNK), kw.get("focus", False)
        )
        ev._write_json(folder / f"single-turn-{set_name}.json", {"turns": 1, **stamp, "key": key})
        return {"turns": 1}

    def harness(target, arm_text, *, work, **kw):
        arm, n = ev.parse_arm(arm_text)
        folder = ev.arm_dir(work, target, arm, n)
        info = ev.load_arm(work, target, arm_text)
        ggufs = sorted(p.name for p in folder.glob("*.gguf"))
        events.append(("harness", (folder / "weights").exists(), ggufs))
        stamp = {"inputs_hash": info.get("inputs_hash"), "model": info["model"]}
        key = ev.harness_key(kw["questions_file"], kw.get("repeats", 2))
        if valid_harness:
            write_run_dir(folder, "eval-0001", 4, marker={**stamp, "key": key})
        ev._write_json(
            folder / "harness.json", {"records": 4, "run": "eval-0001", **stamp, "key": key}
        )
        return {"records": 4}

    monkeypatch.setattr(ev, "single_turn_stage", single)
    monkeypatch.setattr(ev, "harness_stage", harness)


def test_pipeline_cleans_up_behind_itself_and_resumes(tmp_path, monkeypatch):
    ev = _script()
    merged = tmp_path / "merged"
    base = tiny_checkpoint(merged)
    edits_path = tmp_path / "edits.safetensors"
    write_edit(edits_path, base)
    ex = Exporter(ev, monkeypatch)
    events: list = []
    patch_stages(ev, monkeypatch, events)
    folder = tmp_path / "work" / "defect" / "w1"
    kw = pipeline_kwargs(tmp_path, merged, edits_path=edits_path, rm_model=True)
    ev.run_pipeline(**kw)
    assert events[0] == "disk"
    # single-turn ran on the arm's own weights; they were gone before the harness started
    assert events[1:3] == [
        ("single", "practice", ["model.safetensors"]),
        ("single", "sealed", ["model.safetensors"]),
    ]
    assert events[3] == ("harness", False, [])
    assert events[4] == ("rm", "bist-0p8b-defect-w1")
    assert not (folder / "weights").exists() and list(folder.glob("*.gguf")) == []
    assert (folder / "arm.json").is_file() and ex.calls[0] == "convert"
    # a second run: single-turn and harness results are on disk, nothing is rebuilt
    events.clear()
    ex.calls.clear()
    ex.models.discard("bist-0p8b-defect-w1")  # --rm-model removed it from Ollama
    ev.run_pipeline(**kw)
    assert "single" not in [e[0] for e in events if isinstance(e, tuple)]
    assert ex.calls == []


def test_pipeline_without_rm_model_keeps_the_ollama_model(tmp_path, monkeypatch):
    ev = _script()
    merged = tmp_path / "merged"
    base = tiny_checkpoint(merged)
    edits_path = tmp_path / "edits.safetensors"
    write_edit(edits_path, base)
    Exporter(ev, monkeypatch)
    events: list = []
    patch_stages(ev, monkeypatch, events)
    ev.run_pipeline(**pipeline_kwargs(tmp_path, merged, edits_path=edits_path))
    assert not [e for e in events if isinstance(e, tuple) and e[0] == "rm"]


def test_pipeline_n_arm_uses_the_merged_folder_and_removes_no_model(tmp_path, monkeypatch):
    ev = _script()
    merged = tmp_path / "merged"
    tiny_checkpoint(merged)
    Exporter(ev, monkeypatch)
    events: list = []
    patch_stages(ev, monkeypatch, events)
    ev.run_pipeline(**pipeline_kwargs(tmp_path, merged, arm_text="n1", rm_model=True))
    assert events[1] == ("single", "practice", ["model.safetensors"])
    assert not [e for e in events if isinstance(e, tuple) and e[0] == "rm"]
    assert merged.joinpath("model.safetensors").is_file()  # L's own folder is never deleted


def test_pipeline_rebuilds_deleted_weights_when_single_turn_is_missing(tmp_path, monkeypatch):
    ev = _script()
    merged = tmp_path / "merged"
    base = tiny_checkpoint(merged)
    edits_path = tmp_path / "edits.safetensors"
    write_edit(edits_path, base)
    ex = Exporter(ev, monkeypatch)
    events: list = []
    patch_stages(ev, monkeypatch, events)
    kw = pipeline_kwargs(tmp_path, merged, edits_path=edits_path)
    ev.run_pipeline(**kw)
    folder = tmp_path / "work" / "defect" / "w1"
    (folder / "single-turn-sealed.json").unlink()  # one set is missing, the weights are gone
    (folder / "harness.json").unlink()
    events.clear()
    ex.calls.clear()
    ev.run_pipeline(**kw)
    assert ("single", "sealed", ["model.safetensors"]) in events
    assert not (folder / "weights").exists()
    assert ex.calls == []  # the model still exists in Ollama: only the weights were rebuilt


def test_cli_pipeline_and_force_options():
    ev = _script()
    parser = ev.build_parser()
    args = parser.parse_args(
        ["pipeline", "--target", "defect", "--arm", "w1", "--merged", "m", "--edits", "e"]
        + ["--num-ctx", "8", "--practice-data", "v", "--sealed-data", "t"]
        + ["--questions-file", "d", "--rm-model", "--force"]
    )
    assert args.rm_model is True and args.force is True and callable(args.func)
    assert args.min_free_gb == 5
    base = ["--target", "defect", "--arm", "w1"]
    mat = parser.parse_args(["materialise", *base, "--merged", "m", "--num-ctx", "1", "--force"])
    har = parser.parse_args(["harness", *base, "--questions-file", "d", "--force"])
    assert mat.force is True and har.force is True


# --- round 3: results are never reused across other inputs --------------------------------------
def test_harness_stage_ignores_runs_of_other_models_inputs_or_counts(tmp_path, monkeypatch):
    ev = _script()
    ran = []

    def fake_run(model, **kw):
        ran.append(kw["out_dir"].name)
        write_run_dir(kw["out_dir"].parent, kw["out_dir"].name, 4)
        return {"records": 4, "defect_records": 0}

    monkeypatch.setattr(ev, "run_harness", fake_run)
    monkeypatch.setattr(ev, "load_question_set", lambda path: [{"id": "A"}, {"id": "B"}])
    kw = {
        "work": tmp_path / "work",
        "questions_file": qfile(tmp_path),
        "repeats": 2,
        "today": "2026-11-26",
    }
    folder = tmp_path / "work" / "defect" / "l"
    folder.mkdir(parents=True)
    ev._write_json(folder / "arm.json", {"arm": "L", "model": "bist-0p8b-r16", "inputs_hash": "H1"})
    key = ev.harness_key(kw["questions_file"], 2)
    good = {"model": "bist-0p8b-r16", "inputs_hash": "H1", "key": key}
    # a complete run of another model name, one of other inputs, one with too many records,
    # one without a marker: none is accepted
    write_run_dir(folder, "eval-0001", 4, marker={**good, "model": "bist-0p8b-defect-w1"})
    write_run_dir(folder, "eval-0002", 4, marker={**good, "inputs_hash": "H0"})
    write_run_dir(folder, "eval-0003", 5, marker=good)
    write_run_dir(folder, "eval-0004", 4)
    ev.harness_stage("defect", "l", **kw)
    assert len(ran) == 1
    # now the new run (marker written by the stage) is accepted, exactly 4 records
    ev.harness_stage("defect", "l", **kw)
    assert len(ran) == 1
    marker = json.loads((folder / ran[0] / "marker.json").read_text(encoding="utf-8"))
    assert marker["model"] == "bist-0p8b-r16" and marker["inputs_hash"] == "H1"
    assert marker["key"] == key and key["experiment"] == "D" and key["repeats"] == 2
    saved = json.loads((folder / "harness.json").read_text(encoding="utf-8"))
    assert saved["inputs_hash"] == "H1" and saved["model"] == "bist-0p8b-r16"
    # the arm's inputs change: the old run is not reused
    ev._write_json(folder / "arm.json", {"arm": "L", "model": "bist-0p8b-r16", "inputs_hash": "H2"})
    ev.harness_stage("defect", "l", **kw)
    assert len(ran) == 2


def test_pipeline_discards_old_results_when_the_edit_changes(tmp_path, monkeypatch):
    torch = pytest.importorskip("torch")
    from safetensors.torch import save_file

    ev = _script()
    merged = tmp_path / "merged"
    base = tiny_checkpoint(merged)
    edits_path = tmp_path / "edits.safetensors"
    write_edit(edits_path, base)
    ex = Exporter(ev, monkeypatch)
    events: list = []
    patch_stages(ev, monkeypatch, events)
    kw = pipeline_kwargs(tmp_path, merged, edits_path=edits_path)
    ev.run_pipeline(**kw)
    folder = tmp_path / "work" / "defect" / "w1"
    first = json.loads((folder / "arm.json").read_text(encoding="utf-8"))["inputs_hash"]
    sealed = json.loads((folder / "single-turn-sealed.json").read_text(encoding="utf-8"))
    assert sealed["inputs_hash"] == first
    assert (folder / "eval-0001" / "marker.json").is_file()
    # another edit for the same arm: every old output is deleted and recomputed
    t = base[NAME_A].clone()
    t[2, :3] += torch.tensor([0.07, -0.07, 0.07], dtype=torch.bfloat16)
    save_file({NAME_A: t}, edits_path)
    events.clear()
    ex.calls.clear()
    ev.run_pipeline(**kw)
    assert ex.calls[0] == "convert"
    kinds = [e[:2] for e in events if isinstance(e, tuple)]
    assert ("single", "practice") in kinds and ("single", "sealed") in kinds
    assert any(e[0] == "harness" for e in events if isinstance(e, tuple))
    second = json.loads((folder / "arm.json").read_text(encoding="utf-8"))["inputs_hash"]
    assert second != first
    for name in ("practice", "sealed"):
        stored = json.loads((folder / f"single-turn-{name}.json").read_text(encoding="utf-8"))
        assert stored["inputs_hash"] == second
    assert (
        json.loads((folder / "harness.json").read_text(encoding="utf-8"))["inputs_hash"] == second
    )


def test_materialise_purges_outputs_of_other_inputs(tmp_path, monkeypatch):
    ev = _script()
    merged = tmp_path / "merged"
    tiny_checkpoint(merged)
    Exporter(ev, monkeypatch)
    advice = tmp_path / "advice.md"
    advice.write_text("A\n", encoding="utf-8")
    kw = mat_kwargs(tmp_path, merged, advice_path=advice)
    ev.materialise("defect", "p1", **kw)
    folder = tmp_path / "work" / "defect" / "p1"
    (folder / "single-turn-sealed.json").write_text("{}", encoding="utf-8")
    (folder / "single-turn-sealed.outputs.jsonl").write_text("", encoding="utf-8")
    (folder / "harness.json").write_text("{}", encoding="utf-8")
    write_run_dir(folder, "eval-9", 4)
    ev.materialise("defect", "p1", **kw)  # same inputs: skipped, the outputs stay
    assert (folder / "harness.json").is_file() and (folder / "eval-9").is_dir()
    advice.write_text("B\n", encoding="utf-8")
    ev.materialise("defect", "p1", **kw)
    assert not list(folder.glob("single-turn-*")) and not (folder / "harness.json").exists()
    assert not list(folder.glob("eval-*"))


def test_pipeline_reruns_a_stale_harness_and_does_not_rm_without_a_complete_run(
    tmp_path, monkeypatch
):
    ev = _script()
    merged = tmp_path / "merged"
    base = tiny_checkpoint(merged)
    edits_path = tmp_path / "edits.safetensors"
    write_edit(edits_path, base)
    ex = Exporter(ev, monkeypatch)
    events: list = []
    patch_stages(ev, monkeypatch, events)
    kw = pipeline_kwargs(tmp_path, merged, edits_path=edits_path, rm_model=True)
    ev.run_pipeline(**kw)
    folder = tmp_path / "work" / "defect" / "w1"
    # harness.json of other inputs: the harness runs again
    saved = json.loads((folder / "harness.json").read_text(encoding="utf-8"))
    ev._write_json(folder / "harness.json", {**saved, "inputs_hash": "stale"})
    events.clear()
    ev.run_pipeline(**kw)
    assert any(isinstance(e, tuple) and e[0] == "harness" for e in events)
    # harness.json fine but its eval dir is gone: not valid, no rm even if it ran badly
    shutil.rmtree(folder / "eval-0001")
    events.clear()
    ex.models.add("bist-0p8b-defect-w1")
    patch_stages(ev, monkeypatch, events, valid_harness=False)
    ev.run_pipeline(**kw)
    assert not [e for e in events if isinstance(e, tuple) and e[0] == "rm"]


# --- round 4: harness results keyed to the question set and repeats; single-turn inputs ----------
def test_harness_stage_reruns_for_another_question_file_or_repeats(tmp_path, monkeypatch):
    ev = _script()
    ran = []
    questions = {"n": 2}

    def fake_run(model, **kw):
        ran.append(kw["out_dir"].name)
        write_run_dir(kw["out_dir"].parent, kw["out_dir"].name, 4)
        return {"records": 4, "defect_records": 0}

    monkeypatch.setattr(ev, "run_harness", fake_run)
    monkeypatch.setattr(ev, "load_question_set", lambda path: [{"id": "A"}] * questions["n"])
    file = qfile(tmp_path, "aaaa\n")
    kw = {"work": tmp_path / "work", "questions_file": file, "repeats": 2, "today": "2026-11-26"}
    ev.harness_stage("defect", "l", **kw)
    ev.harness_stage("defect", "l", **kw)
    assert len(ran) == 1  # the same file and repeats: reused
    folder = tmp_path / "work" / "defect" / "l"
    marker = json.loads((folder / ran[0] / "marker.json").read_text(encoding="utf-8"))
    assert marker["key"]["questions_sha256"] and marker["key"]["repeats"] == 2
    saved = json.loads((folder / "harness.json").read_text(encoding="utf-8"))
    assert saved["key"] == marker["key"]
    # the same size, other content: not reused
    file.write_text("bbbb\n", encoding="utf-8")
    ev.harness_stage("defect", "l", **kw)
    assert len(ran) == 2
    # the same record count (1 question x 4 repeats = 2 x 2) but other repeats: not reused
    questions["n"] = 1
    ev.harness_stage("defect", "l", **{**kw, "repeats": 4})
    assert len(ran) == 3
    # a legacy marker without a key is ignored: the valid run is reused, the legacy one is not
    legacy = folder / "eval-9999"
    write_run_dir(folder, "eval-9999", 4, marker={"model": "bist-0p8b-r16", "inputs_hash": None})
    ev.harness_stage("defect", "l", **{**kw, "repeats": 4})
    assert len(ran) == 3
    assert json.loads((folder / "harness.json").read_text(encoding="utf-8"))["run"] == ran[2]
    # a question file that is not there (unhashed) matches nothing
    assert legacy.is_dir()
    gone = {**kw, "questions_file": tmp_path / "missing.jsonl"}
    ev.harness_stage("defect", "l", **gone)
    ev.harness_stage("defect", "l", **gone)
    assert len(ran) == 5


def test_pipeline_reruns_single_turn_for_other_limit_chunk_or_data(tmp_path, monkeypatch):
    ev = _script()
    merged = tmp_path / "merged"
    tiny_checkpoint(merged)
    Exporter(ev, monkeypatch)
    events: list = []
    patch_stages(ev, monkeypatch, events)
    kw = pipeline_kwargs(tmp_path, merged, arm_text="n1")

    def singles():
        found = [e[1] for e in events if isinstance(e, tuple) and e[0] == "single"]
        events.clear()
        return found

    ev.run_pipeline(**kw)
    assert singles() == ["practice", "sealed"]
    ev.run_pipeline(**kw)
    assert singles() == []
    ev.run_pipeline(**kw, limit=100)  # another practice limit: only the practice set
    assert singles() == ["practice"]
    ev.run_pipeline(**kw, limit=100)
    assert singles() == []
    ev.run_pipeline(**kw, limit=100, chunk=4)
    assert singles() == ["practice", "sealed"]
    (tmp_path / "test.jsonl").write_text("synthetic TEST.jsonl\n", encoding="utf-8")  # same size
    ev.run_pipeline(**kw, limit=100, chunk=4)
    assert singles() == ["sealed"]
    # a result without a key (legacy) never matches
    folder = tmp_path / "work" / "defect" / "n1"
    saved = json.loads((folder / "single-turn-practice.json").read_text(encoding="utf-8"))
    saved.pop("key")
    ev._write_json(folder / "single-turn-practice.json", saved)
    ev.run_pipeline(**kw, limit=100, chunk=4)
    assert singles() == ["practice"]


# --- round 5: --focus runs only the target's eligible single-turn prompts ------------------------------
def focus_records(tmp_path: Path) -> Path:
    from bist_harness.finetune.record import write_jsonl

    gubrf = intent_record(1, "GUBRF")
    named = dataclasses.replace(
        gubrf,
        messages=[gubrf.messages[0], {"role": "user", "content": "Gübre Fabrikaları nasıl?"}],
    )
    call = (
        "rank_sector_relative_strength",
        {"sector": "Real Estate", "horizon_days": 20, "as_of": DATES["end"]},
    )
    rows = [
        intent_record(0, "EKGYO"),  # the code is in the question
        named,  # the company name only
        tool_record(2, state=SECTOR_STATE, calls=[call]),
        tool_record(3, state=SECTOR_STATE, calls=[call]),
        tool_record(4),  # a LOAD_MARKET_DATA tool turn
    ]
    path = tmp_path / "set.jsonl"
    write_jsonl(rows, path)
    return path


def test_focus_selects_the_eligible_prompts_only(tmp_path):
    ev = _script()
    path = focus_records(tmp_path)
    defect = ev.prompts_for(path, "defect", focus=True)
    assert len(defect) == 2 and {p.reference["state"] for p in defect} == {SECTOR_STATE}
    capability = ev.prompts_for(path, "capability", focus=True)
    assert len(capability) == 1 and "Gübre" in capability[0].messages[-1]["content"]
    # no limit in focus mode, whatever is asked; all kinds (practice) give the same subset
    assert len(ev.prompts_for(path, "defect", focus=True, limit=1, all_kinds=True)) == 2
    # without focus nothing changes
    assert len(ev.prompts_for(path, "defect")) == 3
    assert len(ev.prompts_for(path, "capability")) == 2
    assert ev.is_focus_prompt(defect[0], "defect") and not ev.is_focus_prompt(
        defect[0], "capability"
    )
    assert ev.is_focus_prompt(capability[0], "capability")


def test_focus_is_part_of_the_single_turn_key(tmp_path):
    ev = _script()
    data = tmp_path / "d.jsonl"
    data.write_text("x\n", encoding="utf-8")
    plain = ev.single_turn_key("practice", data, None, 16)
    focus = ev.single_turn_key("practice", data, None, 16, True)
    assert plain["focus"] is False and focus["focus"] is True and plain != focus
    assert focus["limit"] is None  # no limit applies in focus mode
    assert ev.single_turn_key("practice", data, 100, 16, True) == focus
    assert ev.key_matches(focus, focus) and not ev.key_matches(plain, focus)
    legacy = {k: v for k, v in plain.items() if k != "focus"}
    assert not ev.key_matches(legacy, plain)


def test_pipeline_focus_never_mixes_with_full_results(tmp_path, monkeypatch):
    ev = _script()
    merged = tmp_path / "merged"
    tiny_checkpoint(merged)
    Exporter(ev, monkeypatch)
    events: list = []
    patch_stages(ev, monkeypatch, events)
    kw = pipeline_kwargs(tmp_path, merged, arm_text="n1")

    def singles():
        found = [e[1] for e in events if isinstance(e, tuple) and e[0] == "single"]
        events.clear()
        return found

    ev.run_pipeline(**kw)
    assert singles() == ["practice", "sealed"]
    ev.run_pipeline(**kw, focus=True)  # full results are not reused for focus
    assert singles() == ["practice", "sealed"]
    ev.run_pipeline(**kw, focus=True)
    assert singles() == []
    ev.run_pipeline(**kw)  # and back
    assert singles() == ["practice", "sealed"]


def test_table_states_the_single_turn_mode_of_each_column(tmp_path):
    ev = _script()
    root = tmp_path / "results"

    def single(focus):
        rate = {"count": 1, "eligible": 4, "rate": 0.25}
        return {
            "target": "defect",
            "turns": 4,
            "focus": focus,
            "wrong_argument": rate,
            "wrong_argument_sector": rate,
        }

    write_result(
        root,
        "defect",
        "l",
        arm={"arm": "L", "model": "m", "no_edit": False, "edit_stats": None},
        **{"single-turn-practice": single(True), "single-turn-sealed": single(False)},
    )
    write_result(
        root,
        "defect",
        "w1",
        arm={"arm": "W1", "model": "m", "no_edit": False, "edit_stats": None},
        **{"single-turn-practice": single(True), "single-turn-sealed": single(True)},
    )
    out = tmp_path / "o.md"
    text = ev.write_table(root, out, tokens_path=None, date="2026-11-30")
    header = next(line for line in text.splitlines() if line.startswith("| Arm |"))
    assert "Practice wrong_argument (sector tool turns, focus)" in header
    assert "eligible prompts only" not in header and "all tool turns" not in header.split("|")[2]
    assert "Sealed single-turn wrong_argument" in header and "[mixed focus and full]" in header
    # a result without the field (written before --focus) is the full set
    write_result(
        root,
        "capability",
        "l",
        arm={"arm": "L", "model": "m", "no_edit": False, "edit_stats": None},
        **{
            "single-turn-sealed": {
                "target": "capability",
                "turns": 2,
                "ticker": {"hits": 1, "n": 2, "rate": 0.5},
                "ticker_company_name": {"hits": 0, "n": 1, "rate": 0.0},
            }
        },
    )
    text = ev.write_table(root, out, tokens_path=None, date="2026-11-30")
    cap = [line for line in text.splitlines() if line.startswith("| Arm |")][1]
    assert "[full set]" in cap


def test_cli_focus_option_defaults_off():
    ev = _script()
    parser = ev.build_parser()
    single = [
        "single-turn",
        "--target",
        "defect",
        "--arm",
        "l",
        "--set",
        "sealed",
        "--data",
        "t",
        "--model-dir",
        "m",
    ]
    assert parser.parse_args(single).focus is False
    assert parser.parse_args([*single, "--focus"]).focus is True
    pipe = [
        "pipeline",
        "--target",
        "defect",
        "--arm",
        "l",
        "--merged",
        "m",
        "--num-ctx",
        "1",
        "--practice-data",
        "v",
        "--sealed-data",
        "t",
        "--questions-file",
        "d",
    ]
    assert parser.parse_args(pipe).focus is False
    assert parser.parse_args([*pipe, "--focus"]).focus is True


# --- final review: tokens (I1), failure modes (I2), generated text (I4) -----------------------
REAL_TOKENS = {
    "defect-W1": {"tokens": 157913, "tool_uses": 34, "duration_s": 1879, "model": "opus"},
    "defect-N1": {"tokens": 180712, "tool_uses": 31, "duration_s": 1444, "model": "opus"},
    "capability-W1": {"tokens": 185652, "tool_uses": 40, "duration_s": 1200, "model": "opus"},
}


def harness_json(records=120, repeats=2, **extra):
    return {
        "records": records,
        "expected": records,
        "key": {"repeats": repeats, "experiment": "D", "questions_sha256": "x"},
        "defect_records": 5,
        "outcome_match": {"hits": records - 5, "n": records},
        "acceptance": {"accepted": 50, "n": records},
        "other_scenarios": None,
        "ticker_accuracy_raw": None,
        **extra,
    }


def test_tokens_column_reads_the_committed_tokens_file_shape(tmp_path):
    ev = _script()
    root = tmp_path / "results"
    arm = {"arm": "W1", "model": "m", "no_edit": False, "edit_stats": None}
    write_result(root, "defect", "w1", arm=arm, harness=harness_json())
    write_result(root, "capability", "w1", arm=arm, harness=harness_json())
    tokens = tmp_path / "tokens.json"
    tokens.write_text(json.dumps(REAL_TOKENS), encoding="utf-8")
    text = ev.write_table(root, tmp_path / "o.md", tokens_path=tokens, date="2026-11-30")
    rows = [line for line in text.splitlines() if line.startswith("| W1")]
    assert len(rows) == 2
    assert "157 913 tokens" in rows[0] and "34 tool uses" in rows[0] and "31 min" in rows[0]
    assert "185 652 tokens" in rows[1]
    # a session without an arm folder (N1: evaluated as L, K-111) still gets its cost row
    n1 = [line for line in text.splitlines() if line.startswith("| N1")]
    assert len(n1) == 1 and "180 712 tokens" in n1[0] and "not evaluated" in n1[0]
    # an arm without a token entry shows a dash, not zeros
    write_result(root, "defect", "w2", arm={**arm, "arm": "W2"}, harness=harness_json())
    text = ev.write_table(root, tmp_path / "o.md", tokens_path=tokens, date="2026-11-30")
    w2 = next(line for line in text.splitlines() if line.startswith("| W2"))
    assert w2.rstrip().endswith("— |") and "0 tokens" not in w2


def test_harness_metrics_counts_failure_modes_beside_the_defect_records():
    ev = _script()
    mismatch = with_rejection(harness_record("D", "Q1"), "INTENT_MISMATCH")
    malformed = with_rejection(harness_record("D", "Q2"), "MALFORMED_CALL")
    invalid = with_rejection(
        with_rejection(harness_record("D", "Q3"), "INVALID_CALL"), "INVALID_CALL"
    )
    not_allowed = with_rejection(harness_record("D", "Q4"), "TOOL_NOT_ALLOWED")
    by_harness = with_rejection(harness_record("D", "Q5"), "MALFORMED_CALL", source="harness")
    texty = harness_record("D", "Q6")
    texty["trail"] = [
        {
            "state": "RUN_SECTOR_RELATIVE_ANALYSIS",
            "status": "RAN",
            "detail": {"attempts": 2, "rejected": 0, "text_replies": 2, "fallback": True},
        },
        {"state": "GENERATE_EXPLANATION", "status": "RAN", "detail": {"fallback": True}},
    ]
    out = ev.harness_metrics([mismatch, malformed, invalid, not_allowed, by_harness, texty])
    modes = out["failure_modes"]
    assert modes["rejected_records"] == {
        "INTENT_MISMATCH": 1,
        "MALFORMED_CALL": 1,  # the harness-sourced rejection does not count
        "INVALID_CALL": 1,
        "TOOL_NOT_ALLOWED": 1,
    }
    assert modes["text_reply_records"] == 1
    assert modes["fallback_records"] == 1  # a tool-state fallback; the explanation one is not
    assert out["defect_records"] == 1  # the pre-registered number is unchanged


def test_harness_metrics_without_a_target_scenario_has_no_other_scenarios():
    ev = _script()
    sector = harness_record("D", "Q1")
    sector["intent"] = {"scenario": "SECTOR_LAGGARD", "ticker": "TOASO"}
    sector["expected"] = {"scenarios": ["SECTOR_LAGGARD"], "outcomes": ["ANALYSIS"]}
    out = ev.harness_metrics([sector, harness_record("D", "Q2")], target_scenario=None)
    assert out["records"] == 2 and out["other_scenarios"] is None
    assert (
        ev.harness_metrics([sector, harness_record("D", "Q2")])["other_scenarios"]["records"] == 1
    )


def test_harness_stage_scopes_other_scenarios_to_the_defect_target_only(tmp_path, monkeypatch):
    ev = _script()
    seen = []

    def fake_run(model, **kw):
        seen.append(kw.get("target_scenario", "missing"))
        write_run_dir(kw["out_dir"].parent, kw["out_dir"].name, 4)
        return {"records": 4, "defect_records": 0}

    monkeypatch.setattr(ev, "run_harness", fake_run)
    monkeypatch.setattr(ev, "load_question_set", lambda path: [{"id": "A"}, {"id": "B"}])
    kw = {
        "work": tmp_path / "work",
        "questions_file": qfile(tmp_path),
        "repeats": 2,
        "today": "2026-11-26",
    }
    ev.harness_stage("defect", "l", **kw)
    ev.harness_stage("capability", "l", **kw)
    assert seen == [ev.TARGET_SCENARIO, None]
    # recomputed from kept records (the skip path) the capability arm has no other scenarios
    out = ev.harness_stage("capability", "l", **kw)
    assert len(seen) == 2 and out["other_scenarios"] is None
    assert "failure_modes" in out


def test_table_shows_failure_modes_and_unparsed_beside_the_defect_numbers(tmp_path):
    ev = _script()
    root = tmp_path / "results"
    rate = lambda c, e: {"count": c, "eligible": e, "rate": c / e}  # noqa: E731
    single = {
        "target": "defect",
        "turns": 30,
        "score": 0.5,
        "wrong_argument": rate(3, 30),
        "wrong_argument_sector": rate(3, 30),
        "defects": {"unparsed": rate(7, 30), "missing_call": rate(2, 30)},
    }
    modes = {
        "rejected_records": {
            "INTENT_MISMATCH": 5,
            "MALFORMED_CALL": 9,
            "INVALID_CALL": 1,
            "TOOL_NOT_ALLOWED": 0,
        },
        "text_reply_records": 4,
        "fallback_records": 11,
    }
    write_result(
        root,
        "defect",
        "l",
        arm={"arm": "L", "model": "m", "no_edit": False, "edit_stats": None},
        harness=harness_json(failure_modes=modes),
        **{"single-turn-sealed": single},
    )
    text = ev.write_table(root, tmp_path / "o.md", tokens_path=None, date="2026-11-30")
    row = next(line for line in text.splitlines() if line.startswith("| L"))
    for needle in (
        "MALFORMED_CALL 9",
        "INVALID_CALL 1",
        "text replies 4",
        "fallback 11",
        "unparsed 7 / 30",
        "missing_call 2 / 30",
        "score 0.50",
    ):
        assert needle in row, needle
    assert "W win" in text and "not a fix" in text  # the reading note beside the rule


def test_table_text_follows_the_repeats_and_focus_of_the_results(tmp_path):
    ev = _script()
    root = tmp_path / "results"
    arm = {"arm": "L", "model": "m", "no_edit": False, "edit_stats": None}
    write_result(root, "capability", "l", arm=arm, harness=harness_json(records=60, repeats=1))
    text = ev.write_table(root, tmp_path / "o.md", tokens_path=None, date="2026-11-30")
    assert "60 per arm (dev60, experiment D, 1 repeat)" in text
    assert "120 per arm" not in text
    root2 = tmp_path / "results2"
    write_result(root2, "defect", "l", arm=arm, harness=harness_json(records=120, repeats=2))
    text2 = ev.write_table(root2, tmp_path / "o2.md", tokens_path=None, date="2026-11-30")
    assert "120 per arm (dev60, experiment D, 2 repeats)" in text2


def test_harness_json_records_the_day_and_the_code_version(tmp_path, monkeypatch):
    ev = _script()

    def fake_run(model, **kw):
        write_run_dir(kw["out_dir"].parent, kw["out_dir"].name, 4)
        return {"records": 4, "defect_records": 0}

    monkeypatch.setattr(ev, "run_harness", fake_run)
    monkeypatch.setattr(ev, "_code_version", lambda: "abc1234")
    monkeypatch.setattr(ev, "load_question_set", lambda path: [{"id": "A"}, {"id": "B"}])
    out = ev.harness_stage(
        "defect",
        "l",
        work=tmp_path / "work",
        questions_file=qfile(tmp_path),
        repeats=2,
        today="2026-11-26",
    )
    saved = json.loads((tmp_path / "work" / "defect" / "l" / "harness.json").read_text("utf-8"))
    assert out["today"] == saved["today"] == "2026-11-26"
    assert saved["code"] == "abc1234"


def test_materialise_re_registers_a_removed_model_without_deleting_its_results(
    tmp_path, monkeypatch
):
    # 27 Nov: the chain ran with --rm-model, so every evaluated arm's model was gone from
    # Ollama. Materialising defect W2 again (same inputs) for a template check rebuilt the
    # model and also deleted its evaluation records. Results belong to the inputs, not to
    # the Ollama model: only other inputs (or --force) may purge them.
    ev = _script()
    merged = tmp_path / "merged"
    base = tiny_checkpoint(merged)
    edits_path = tmp_path / "edits.safetensors"
    write_edit(edits_path, base)
    ex = Exporter(ev, monkeypatch)
    kw = mat_kwargs(tmp_path, merged, edits_path=edits_path)
    ev.materialise("defect", "w2", **kw)
    folder = tmp_path / "work" / "defect" / "w2"
    (folder / "single-turn-sealed.json").write_text("{}", encoding="utf-8")
    (folder / "harness.json").write_text("{}", encoding="utf-8")
    write_run_dir(folder, "eval-9", 4)
    ex.calls.clear()
    ex.models.clear()  # removed by --rm-model
    ev.materialise("defect", "w2", **kw)
    assert ex.calls[0] == "convert"  # the model is rebuilt
    assert (folder / "harness.json").is_file() and (folder / "eval-9").is_dir()
    assert (folder / "single-turn-sealed.json").is_file()
