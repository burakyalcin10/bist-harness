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


def test_read_skips_tool_turn_rows_of_base():
    rows = [
        {"config": "L", "record_id": "Q01:S2:0", "reply": "duz metin"},
        {"config": "L", "record_id": "Q01:LOAD_MARKET_DATA:S1", "reply": "<function=x>"},
    ]
    out = _script("wsp4_turns").read_outputs({2: [_item()]}, rows)
    assert out["L"]["subs"] == 1 and out["L"]["unparsed"] == 1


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


# --- Task 4: wsp4_steer (tiny random model) ----------------------------------------------------
import pytest  # noqa: E402

from tests.test_wsp import tiny_model as _tiny_model  # noqa: E402

tiny_model = _tiny_model  # the shared tiny random model fixture

STEER_REPLY = '{"action": "X", "explanation": "Evet, iki donemde de"}'


def _turn(record_id, user, *, judgement=True, set_no=1):
    from bist_harness.wsp.practice import TurnPrompt

    return TurnPrompt(
        record_id=record_id,
        kind="explanation",
        messages=[{"role": "system", "content": "taban"}, {"role": "user", "content": user}],
        tools=[],
        reference={
            "set": set_no,
            "judgement": judgement,
            "system_A": "kurallar A" if judgement else None,
        },
    )


def test_fit_layer_refuses_without_positions(tiny_model):
    steer_script = _script("wsp4_steer")
    judgement = [(_turn("Q:S2:0", "soru bir"), "duz metin"), (_turn("R:S2:0", "soru iki"), "yok")]
    reference = [(_turn("Q:S1:0", "baska", judgement=False), "cevap")]
    with pytest.raises(ValueError, match="no judgement turn"):
        steer_script.fit_layer(tiny_model, judgement, reference, layer=0, ridge=1e-2)


def test_fit_layer_direction_is_the_instruction_shift(tiny_model):
    from bist_harness.wsp import steer

    steer_script = _script("wsp4_steer")
    p = _turn("Q:S2:0", "soru bir")
    judgement = [(p, STEER_REPLY), (_turn("R:S2:0", "soru iki"), "duz metin")]
    reference = [(_turn("Q:S1:0", "baska bir cumle", judgement=False), "bir cevap metni")]
    fit = steer_script.fit_layer(tiny_model, judgement, reference, layer=1, ridge=1e-2)
    base_resid, base_inner = steer.capture(tiny_model, p, STEER_REPLY, [1])[1]
    a_resid, _ = steer.capture(tiny_model, steer.with_system(p, "kurallar A"), STEER_REPLY, [1])[1]
    assert fit["turns"] == 1 and fit["skipped"] == 1 and fit["positions"] == len(base_resid)
    assert torch_allclose(fit["u"], (a_resid - base_resid).mean(0))
    assert torch_allclose(fit["k"], base_inner.mean(0))
    assert float(fit["key"] @ fit["k"].double()) == pytest.approx(1.0, rel=1e-6)


def torch_allclose(a, b):
    torch = pytest.importorskip("torch")
    return torch.allclose(a.float(), b.float(), atol=1e-5)


def test_parse_config_round_trips():
    steer_script = _script("wsp4_steer")
    assert steer_script.config_name(14, 4.0) == "L14-a4"
    assert steer_script.parse_config("L14-a4") == (14, 4.0)
    assert steer_script.parse_config("L9-a0.5") == (9, 0.5)


def test_changed_calls_compares_normalised_calls():
    steer_script = _script("wsp4_steer")
    p = _turn("Q:RUN_BACKTEST:S1", "arac", judgement=False)
    base = (
        "<function=window_stats>\n<parameter=ticker>\nthyao\n</parameter>\n"
        "<parameter=horizon_days>\n20\n</parameter>\n</function>"
    )
    same = (
        "<function=window_stats>\n<parameter=horizon_days>\n20.0\n</parameter>\n"
        "<parameter=ticker>\nTHYAO.IS\n</parameter>\n</function>"
    )
    other = base.replace("20", "30")
    assert not steer_script.changed_calls(p, base, same)
    assert steer_script.changed_calls(p, base, other)


def _checkpoint(tmp_path, names):
    ckpt = tmp_path / "merged"
    ckpt.mkdir()
    (ckpt / "model.safetensors.index.json").write_text(
        json.dumps({"weight_map": dict.fromkeys(names, "model.safetensors")}), encoding="utf-8"
    )
    return ckpt


def _fit(seed=0):
    torch = pytest.importorskip("torch")
    gen = torch.Generator().manual_seed(seed)
    u = torch.randn(16, generator=gen)
    k = torch.randn(32, generator=gen)
    return {"u": u, "k": k, "key": k.double() / float(k.double() @ k.double())}


def test_save_arms_refuses_a_name_missing_from_the_checkpoint(tiny_model, tmp_path):
    steer_script = _script("wsp4_steer")
    ckpt = _checkpoint(tmp_path, ["model.layers.0.mlp.down_proj.weight"])
    with pytest.raises(KeyError, match="layers.1"):
        steer_script.save_arms(
            tiny_model, {"layer": 1, "alpha": 2.0}, _fit(), ckpt, tmp_path / "arms"
        )


def test_save_arms_writes_w_and_a_matching_control(tiny_model, tmp_path):
    from safetensors.torch import load_file

    steer_script = _script("wsp4_steer")
    name = "model.layers.1.mlp.down_proj.weight"
    ckpt = _checkpoint(tmp_path, [name])
    out = tmp_path / "arms"
    report = steer_script.save_arms(tiny_model, {"layer": 1, "alpha": 2.0}, _fit(), ckpt, out)
    assert report["name"] == name and report["rounding"]["rounding"] == "nearest"
    assert report["W"]["stats"]["changed"] == report["R"]["stats"]["changed"]
    w, r = load_file(str(out / "W.safetensors")), load_file(str(out / "R.safetensors"))
    assert list(w) == [name] and list(r) == [name] and not w[name].equal(r[name])
    assert json.loads((out / "arms.json").read_text(encoding="utf-8"))["W"]["sha256"]


def test_save_arms_refuses_an_arm_that_check_edit_rejects(tiny_model, tmp_path, monkeypatch):
    steer_script = _script("wsp4_steer")
    name = "model.layers.1.mlp.down_proj.weight"
    ckpt = _checkpoint(tmp_path, [name])
    out = tmp_path / "arms"
    monkeypatch.setattr(
        steer_script, "random_control", lambda edits, base, seed: {n: 2 * base[n] for n in base}
    )
    with pytest.raises(ValueError, match="constant"):
        steer_script.save_arms(tiny_model, {"layer": 1, "alpha": 2.0}, _fit(), ckpt, out)
    assert not (out / "R.safetensors").exists() and not (out / "W.safetensors").exists()


def test_steps_run_end_to_end_on_the_tiny_model(tiny_model, tmp_path, monkeypatch):
    import argparse

    from bist_harness.wsp.planned_prompts import prompt_to_dict
    from bist_harness.wsp.practice import TurnPrompt

    steer_script = _script("wsp4_steer")
    monkeypatch.setattr(steer_script, "MAX_NEW_TOKENS", 4)
    turns = [
        _turn("H01:S2:0", "yargi bir", set_no=1),
        _turn("N01:S2:0", "yargi iki", set_no=2),
        _turn("H01:S1:0", "tanim bir", judgement=False, set_no=1),
        _turn("T01:S2:0", "yargi uc", set_no=3),
        _turn("T01:S1:0", "tanim uc", judgement=False, set_no=3),
    ]
    tools = [
        TurnPrompt(
            "H01:RUN_BACKTEST:S1", "tool", [{"role": "user", "content": "arac bir"}], [], {}
        ),
        TurnPrompt("T01:RUN_BACKTEST:S1", "tool", [{"role": "user", "content": "arac uc"}], [], {}),
    ]
    work = tmp_path / "work"
    work.mkdir()
    turns_path, tools_path = tmp_path / "turns.jsonl", tmp_path / "practice.jsonl"
    turns_path.write_text("".join(json.dumps(prompt_to_dict(t)) + "\n" for t in turns))
    tools_path.write_text("".join(json.dumps(prompt_to_dict(t)) + "\n" for t in tools))
    (work / "base.jsonl").write_text(
        "".join(
            json.dumps({"config": "L", "record_id": p.record_id, "reply": STEER_REPLY}) + "\n"
            for p in turns + tools
        )
    )
    args = argparse.Namespace(
        work=work,
        turns=turns_path,
        tools=tools_path,
        layers=["1"],
        ridge=1e-2,
        alphas=[2.0],
        configs=["L1-a2"],
        config="L1-a2",
        checkpoint=_checkpoint(tmp_path, ["model.layers.1.mlp.down_proj.weight"]),
    )
    assert steer_script._base(tiny_model, args)["new"] == 0
    fit = steer_script._fit(tiny_model, args)
    assert fit["L1"]["turns"] == 2 and set(fit["L1"]["selectivity"]) == {
        "judgement_3_4",
        "explanation_3_4",
        "tools_3_4",
    }
    assert "L1-a2" in steer_script._tune(tiny_model, args)
    tuned = [json.loads(x) for x in (work / "tune.jsonl").read_text().splitlines()]
    assert [r["record_id"] for r in tuned] == ["T01:S2:0"] and tuned[0]["config"] == "L1-a2"
    assert steer_script._guard(tiny_model, args)["L1-a2"]["of"] == 1
    assert steer_script._save(tiny_model, args)["W"]["sha256"]


# --- Task 5: wsp4_blind and wsp4_export ---------------------------------------------------------
def _blind_item(qid, text):
    return {
        "qid": qid,
        "sub": "S2",
        "ask": "Ayni mi?",
        "evidence": {"E1": "Satir 1."},
        "text": text,
    }


def test_blind_sheet_hides_the_arms():
    blind = _script("wsp4_blind")
    arms = {
        "W": [_blind_item("Q01", "Evet [E1].")],
        "R": [_blind_item("Q02", "Hayir [E1].")],
        "Lstar": [_blind_item("Q03", "Belki.")],
    }
    sheet, key = blind.blind_sheet(arms, seed=7)
    assert "Lstar" not in sheet and "W" not in sheet.split("J0")[0] and len(key) == 3
    assert sorted(key) == ["J001", "J002", "J003"] and sorted(key.values()) == ["Lstar", "R", "W"]
    assert blind.blind_sheet(arms, seed=7) == (sheet, key)  # seeded
    assert "E1: Satir 1." in sheet and "Ayni mi?" in sheet


def test_tally_needs_every_mark():
    with pytest.raises(ValueError, match="J002"):
        _script("wsp4_blind").tally({"J001": "W", "J002": "R"}, {"J001": "dogru"})


def test_tally_refuses_an_unknown_mark():
    with pytest.raises(ValueError, match="belki"):
        _script("wsp4_blind").tally({"J001": "W"}, {"J001": "belki"})


def test_tally_counts_net_per_arm():
    key = {f"J00{i}": "W" for i in range(1, 6)} | {"J006": "R"}
    marks = {"J001": "dogru", "J002": "dogru", "J003": "dogru", "J004": "yanlis"}
    marks |= {"J005": "cevap_degil", "J006": "yanlis"}
    result = _script("wsp4_blind").tally(key, marks)
    assert result["W"] == {"dogru": 3, "yanlis": 1, "cevap_degil": 1, "net": 2}
    assert result["R"]["net"] == -1


def test_harness_items_keep_only_counted_verdicts():
    blind = _script("wsp4_blind")
    record = {
        "id": "Q01",
        "answer": "S1: Satir 1. [E1]\n\nS2: Hayir, ikinci donem zayif [E1].\n\nS3: Satir 1. [E1]",
        "evidence": {"E1": "Satir 1."},
        "plan": {
            "subquestions": [
                {"id": "S1", "kind": "RETURN", "ask": "Getiri?"},
                {"id": "S2", "kind": "JUDGEMENT", "ask": "Ayni mi?"},
                {"id": "S3", "kind": "JUDGEMENT", "ask": "Guclu mu?"},
            ]
        },
    }
    items = blind.harness_items([record])
    assert [(i["qid"], i["sub"]) for i in items] == [("Q01", "S2")]
    assert items[0]["evidence"] == {"E1": "Satir 1."} and items[0]["ask"] == "Ayni mi?"


def test_rows_items_keep_verdict_rows_of_one_config():
    blind = _script("wsp4_blind")
    rows = [
        {
            "config": "L14-a2",
            "qid": "T01",
            "sub": "S2",
            "ask": "a",
            "evidence": {},
            "text": "x",
            "verdict": True,
        },
        {
            "config": "L14-a2",
            "qid": "T02",
            "sub": "S2",
            "ask": "a",
            "evidence": {},
            "text": "y",
            "verdict": False,
        },
        {
            "config": "L",
            "qid": "T01",
            "sub": "S2",
            "ask": "a",
            "evidence": {},
            "text": "z",
            "verdict": True,
        },
    ]
    assert [i["text"] for i in blind.rows_items(rows, config="L14-a2")] == ["x"]


def test_export_calls_in_order_and_skips_apply_without_edits(monkeypatch, tmp_path):
    exporter = _script("wsp4_export")
    calls = []

    def fake(name, result):
        def call(*args, **kwargs):
            calls.append((name, args, kwargs))
            if name == "apply_edits":
                Path(args[2]).mkdir(parents=True, exist_ok=True)
            return result(*args) if callable(result) else result

        return call

    monkeypatch.setattr(exporter.ex, "apply_edits", fake("apply_edits", {"tensors": 1}))
    monkeypatch.setattr(exporter.ex, "convert_to_gguf", fake("convert", lambda m, g: Path(g)))
    monkeypatch.setattr(exporter.ex, "quantize_gguf", fake("quantize", lambda f, o, q: Path(o)))
    monkeypatch.setattr(exporter.ex, "register_gguf", fake("register", tmp_path / "Modelfile"))
    merged = tmp_path / "merged"
    exporter.export_arm(
        merged, None, tmp_path / "L", "bist-r16-e2l", llama_cpp=tmp_path, llama_quantize=tmp_path
    )
    assert [c[0] for c in calls] == ["convert", "quantize", "register"]
    assert calls[0][1][0] == merged
    assert calls[1][1][2] == "Q4_K_M" and calls[1][2]["tensor_types"] == {"ffn_down": "q8_0"}
    assert calls[2][2] == {"name": "bist-r16-e2l", "template_from": "bist-r16-e2", "num_ctx": 4096}
    calls.clear()
    exporter.export_arm(
        merged,
        tmp_path / "W.safetensors",
        tmp_path / "W",
        "bist-r16-e2wsp4",
        llama_cpp=tmp_path,
        llama_quantize=tmp_path,
    )
    assert [c[0] for c in calls] == ["apply_edits", "convert", "quantize", "register"]
    assert calls[1][1][0] == tmp_path / "W" / "merged"
    assert not (tmp_path / "W" / "merged").exists()  # the edited copy is removed after use
