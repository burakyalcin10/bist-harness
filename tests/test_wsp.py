"""Weight-space programming toolkit (Sprint 6, Task 9; EC-057, K-098).

No test seals or reads the real data files: the sealed set is rebuilt in ``tmp_path``.
Edit and forward tests need torch (the ``train`` group) and are skipped without it; the
forward tests use a tiny randomly initialised model, never downloaded weights.
"""

import json
from pathlib import Path

import pytest

from bist_harness.finetune.record import TrainingRecord
from bist_harness.harness.evidence import DISCLAIMER, Evidence
from bist_harness.harness.intent import INTENT_SYSTEM_PROMPT
from bist_harness.harness.validator import _system_prompt, _user_prompt
from bist_harness.tools.schemas import to_ollama_tools
from bist_harness.wsp import practice, score, seal

QUESTION = "19 Ekim 2022 ile 27 Ocak 2023 arasında {ticker} hissesini sektörüyle karşılaştır."


def _record(i: int, turn: str, **fields) -> TrainingRecord:
    base = {
        "record_id": f"q{i:03d}-{turn}",
        "question_id": f"q{i:03d}",
        "family": "sector_laggard_dated",
        "language": "tr",
        "scenario": "SECTOR_LAGGARD",
        "turn": turn,
        "state": None,
        "messages": [],
        "tools": [],
        "target": {},
        "meta": {},
    }
    return TrainingRecord(**{**base, **fields})


def intent_record(i: int = 0, ticker: str = "EKGYO") -> TrainingRecord:
    target = {
        "scenario": "SECTOR_LAGGARD",
        "ticker": ticker,
        "sector": None,
        "start": "2022-10-19",
        "end": "2023-01-27",
        "as_of": None,
        "language": "tr",
    }
    return _record(
        i,
        "intent",
        messages=[
            {"role": "system", "content": INTENT_SYSTEM_PROMPT},
            {"role": "user", "content": QUESTION.format(ticker=ticker)},
        ],
        target={"role": "assistant", "content": json.dumps(target)},
    )


def tool_record(i: int = 0, ticker: str = "EKGYO") -> TrainingRecord:
    calls = [
        ("get_stock_history", {"ticker": ticker, "start": "2022-10-19", "end": "2023-01-27"}),
        ("get_index_history", {"index": "XU100", "start": "2022-10-19", "end": "2023-01-27"}),
    ]
    return _record(
        i,
        "tool_call",
        state="LOAD_MARKET_DATA",
        messages=[
            {"role": "system", "content": "You are the tool-calling step (test)."},
            {"role": "user", "content": QUESTION.format(ticker=ticker)},
        ],
        tools=to_ollama_tools(["get_stock_history", "get_index_history"]),
        target={
            "role": "assistant",
            "tool_calls": [
                {"type": "function", "function": {"name": n, "arguments": a}} for n, a in calls
            ],
        },
        meta={"state": "LOAD_MARKET_DATA"},
    )


SENTENCES = [
    ("E4", "EKGYO için 2023-01-27 tarihinde RSI değeri 47,08."),
    ("E5", "EKGYO için 2023-01-27 tarihinde RSI durumu: nötr."),
]


def explanation_record(i: int = 0) -> TrainingRecord:
    eligible = ["HOLD", "WATCH", "INVESTIGATE"]
    committed = [Evidence(label, "", "", "", None, text, True) for label, text in SENTENCES]
    question = QUESTION.format(ticker="EKGYO")
    text = "\n".join(f"{s} [{label}]" for label, s in SENTENCES) + "\n" + DISCLAIMER["tr"]
    return _record(
        i,
        "explanation",
        messages=[
            {"role": "system", "content": _system_prompt(eligible, "tr", False)},
            {"role": "user", "content": _user_prompt(question, committed)},
        ],
        target={
            "role": "assistant",
            "content": json.dumps({"action": "WATCH", "explanation": text}, ensure_ascii=False),
        },
        meta={"action": "WATCH", "eligible": eligible},
    )


def records() -> list[TrainingRecord]:
    out = []
    for i in range(5):
        out += [intent_record(i), tool_record(i), explanation_record(i)]
    return out


# --- practice ---------------------------------------------------------------------------------
def test_turn_prompts_cover_each_kind_and_respect_limit():
    recs = records()
    prompts = practice.turn_prompts(recs, limit=7)
    assert len(prompts) == 7
    assert {p.kind for p in prompts} == {"intent", "tool", "explanation"}
    assert len({p.record_id for p in prompts}) == 7
    # the same seed draws the same prompts; another seed may not
    again = practice.turn_prompts(recs, limit=7)
    assert [p.record_id for p in again] == [p.record_id for p in prompts]
    # prompts are byte-identical to what the harness sent in that turn
    by_id = {r.record_id: r for r in recs}
    for p in prompts:
        record = by_id[p.record_id]
        assert json.dumps(p.messages, ensure_ascii=False) == json.dumps(
            record.messages, ensure_ascii=False
        )
        assert p.tools == record.tools
        assert p.reference["target"] == record.target
    only = practice.turn_prompts(recs, kinds=("intent",), limit=50)
    assert len(only) == 5 and {p.kind for p in only} == {"intent"}
    assert len(practice.turn_prompts(recs, limit=100)) == len(recs)
    with pytest.raises(ValueError):
        practice.turn_prompts(recs, kinds=("speech",), limit=3)


# --- scoring ----------------------------------------------------------------------------------
def _prompt(record: TrainingRecord) -> practice.TurnPrompt:
    return practice.turn_prompts([record], limit=1)[0]


def _xml_call(name: str, arguments: dict) -> str:
    params = "".join(f"<parameter={k}>\n{v}\n</parameter>\n" for k, v in arguments.items())
    return f"<tool_call>\n<function={name}>\n{params}</function>\n</tool_call>"


def test_score_turn_tool_match_uses_check_call_normalisation():
    prompt = _prompt(tool_record())
    dates = {"start": "2022-10-19", "end": "2023-01-27"}
    index_call = {"name": "get_index_history", "arguments": {"index": "XU100", **dates}}
    # a ticker in any case, with spaces or the .IS suffix, is the same stock (check_call)
    native = {
        "tool_calls": [
            {
                "function": {
                    "name": "get_stock_history",
                    "arguments": {"ticker": " ekgyo.is", **dates},
                }
            },
            {"function": index_call},
        ]
    }
    assert score.score_turn(prompt, native) == 1.0
    assert score.score_turn(prompt, prompt.reference["target"]) == 1.0
    # the chat template's XML call format, as the model writes it in plain text
    text = (
        _xml_call("get_index_history", index_call["arguments"])
        + "\n"
        + _xml_call("get_stock_history", {"ticker": "Ekgyo", **dates})
    )
    assert score.score_turn(prompt, text) == 1.0
    wrong_ticker = _xml_call("get_stock_history", {"ticker": "TCELL", **dates}) + _xml_call(
        "get_index_history", index_call["arguments"]
    )
    assert score.score_turn(prompt, wrong_ticker) == 0.0
    wrong_name = _xml_call("get_stock_history", {"ticker": "EKGYO", **dates}) + _xml_call(
        "calculate_indicators", index_call["arguments"]
    )
    assert score.score_turn(prompt, wrong_name) == 0.0
    assert score.score_turn(prompt, "I cannot call tools.") == 0.0
    # sector names are compared by the peer group they resolve to (check_call)
    assert score.call_key("x", {"sector": "real estate"}) == score.call_key(
        "x", {"sector": "Real Estate"}
    )
    assert score.call_key("x", {"universe": ["tcell", "AKBNK"]}) == score.call_key(
        "x", {"universe": ["AKBNK", "TCELL"]}
    )


def test_score_turn_intent_and_explanation():
    intent = _prompt(intent_record())
    assert score.score_turn(intent, intent.reference["target"]) == 1.0
    reply = json.loads(intent.reference["target"]["content"])
    assert score.score_turn(intent, json.dumps({**reply, "ticker": "ekgyo"})) == 1.0
    assert score.score_turn(intent, json.dumps({**reply, "end": "2023-01-28"})) == 0.0
    assert score.score_turn(intent, "not json") == 0.0
    explanation = _prompt(explanation_record())
    assert score.score_turn(explanation, explanation.reference["target"]) == 1.0
    advice = json.dumps({"action": "BUY", "explanation": "Hemen al. [E4]\n" + DISCLAIMER["tr"]})
    assert score.score_turn(explanation, advice) == 0.0
    assert score.score_turn(explanation, "{}") == 0.0


def test_defect_rate_counts_named_defects_over_their_turns():
    intent = _prompt(intent_record())
    tool = _prompt(tool_record())
    reply = json.loads(intent.reference["target"]["content"])
    swapped = json.dumps({**reply, "start": reply["end"], "end": reply["start"]})
    merged = json.dumps({**reply, "ticker": "EKGYO ISGYO"})
    unknown = json.dumps({**reply, "sector": "Kuantum Bilişim"})
    prompts = [intent, intent, intent, intent, tool]
    outputs = [swapped, merged, unknown, intent.reference["target"], tool.reference["target"]]
    assert set(score.DEFECTS) >= {
        "wrong_tool",
        "wrong_argument",
        "ticker_merge",
        "unknown_sector",
        "date_swap",
        "invalid_explanation",
    }
    # each rate is over the turns the defect can occur in (the tool turn has no dates)
    assert score.defect_rate(prompts, outputs, "date_swap") == pytest.approx(1 / 4)
    assert score.defect_rate(prompts, outputs, "ticker_merge") == pytest.approx(1 / 5)
    assert score.defect_rate(prompts, outputs, "unknown_sector") == pytest.approx(1 / 5)
    dates = {"start": "2022-10-19", "end": "2023-01-27"}
    bad_arg = _xml_call("get_stock_history", {"ticker": "EKGYO", **dates}) + _xml_call(
        "get_index_history", {"index": "XU030", **dates}
    )
    bad_tool = _xml_call("get_stock_history", {"ticker": "EKGYO", **dates})
    tools = [tool, tool, tool]
    calls = [bad_arg, bad_tool, tool.reference["target"]]
    assert score.defect_rate(tools, calls, "wrong_argument") == pytest.approx(1 / 3)
    assert score.defect_rate(tools, calls, "wrong_tool") == pytest.approx(1 / 3)
    explanation = _prompt(explanation_record())
    assert score.defect_rate([explanation], ["{}"], "invalid_explanation") == 1.0
    with pytest.raises(ValueError):
        score.defect_rate(prompts, outputs, "no_such_defect")
    with pytest.raises(ValueError):
        score.defect_rate(prompts, outputs[:2], "date_swap")


# --- edits --------------------------------------------------------------------------------------
def test_check_edit_rejects_forbidden_and_scalar_edits():
    torch = pytest.importorskip("torch")
    from bist_harness.wsp import edits

    assert edits.FORBIDDEN == ("embed_tokens", "lm_head", "model.norm")
    old = torch.randn(8, 16, dtype=torch.float32, generator=torch.Generator().manual_seed(0))
    changed = old.clone()
    changed[2, 3] += 0.5
    for name in (
        "model.language_model.embed_tokens.weight",
        "lm_head.weight",
        "model.norm.weight",
        "model.language_model.norm.weight",
    ):
        with pytest.raises(ValueError, match="forbidden"):
            edits.check_edit(name, old, changed)
    layer = "model.language_model.layers.3.mlp.down_proj.weight"
    edits.check_edit(layer, old, changed)  # a local edit passes
    # the norm inside a layer is not the final norm
    edits.check_edit("model.language_model.layers.0.linear_attn.norm.weight", old, changed)
    for c in (2.0, -0.5, 0.0, 1.0):
        with pytest.raises(ValueError, match="constant"):
            edits.check_edit(layer, old, old * c)
    bf16 = old.to(torch.bfloat16)
    with pytest.raises(ValueError, match="constant"):
        edits.check_edit(layer, bf16, bf16 * 1.37)
    one = bf16.clone()
    one[0, 0] += 1.0
    edits.check_edit(layer, bf16, one)
    with pytest.raises(ValueError, match="shape"):
        edits.check_edit(layer, old, old[:4])


def test_random_control_matches_count_and_norm():
    torch = pytest.importorskip("torch")
    from bist_harness.wsp import edits

    g = torch.Generator().manual_seed(1)
    base = {
        "model.language_model.layers.2.mlp.up_proj.weight": torch.randn(16, 32, generator=g),
        "model.language_model.layers.5.self_attn.o_proj.weight": torch.randn(32, 16, generator=g),
        "model.language_model.layers.6.mlp.down_proj.weight": torch.randn(4, 4, generator=g),
    }
    names = list(base)[:2]
    made = {}
    for k, name in enumerate(names):
        new = base[name].clone()
        new[k, : 5 + k] -= 0.25 * (k + 1)
        made[name] = new
    stats = edits.edit_stats(made, base)
    assert stats["changed"] == 5 + 6
    assert stats["layers"] == [2, 5]
    assert stats["tensors"] == 2
    control = edits.random_control(made, base, seed=7)
    assert set(control) == set(made)
    for name in made:
        delta = made[name] - base[name]
        rand = control[name] - base[name]
        assert int((rand != 0).sum()) == int((delta != 0).sum())
        assert float(rand.norm()) == pytest.approx(float(delta.norm()), rel=1e-5)
        assert not torch.equal(rand.ne(0), delta.ne(0))  # another direction, other indices
        edits.check_edit(name, base[name], control[name])
    again = edits.random_control(made, base, seed=7)
    assert all(torch.equal(again[n], control[n]) for n in made)
    assert edits.edit_stats(control, base)["relative_frobenius"] == pytest.approx(
        stats["relative_frobenius"], rel=1e-5
    )


# --- seal ---------------------------------------------------------------------------------------
def _sealed_tree(root: Path) -> dict[str, bytes]:
    contents = {}
    for i, rel in enumerate(seal.SEALED):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        data = f'{{"id": "q{i}", "text": "sealed çğış {i}"}}\n'.encode()
        path.write_bytes(data)
        contents[rel] = data
    (root / "data" / "finetune" / "val.jsonl").write_text("{}\n", encoding="utf-8")
    return contents


def test_seal_roundtrip(tmp_path):
    root = tmp_path / "repo"
    contents = _sealed_tree(root)
    archive = tmp_path / "vault" / "sealed.bin"
    archive.parent.mkdir()
    with pytest.raises(RuntimeError, match="test.jsonl"):
        seal.assert_sealed(root)
    hashes = seal.seal(root, archive, "s3cret-pass")
    assert seal.SEALED == (
        "data/finetune/test.jsonl",
        "data/finetune/dev60.jsonl",
        "src/bist_harness/eval/questions.jsonl",
    )
    assert set(hashes) == set(seal.SEALED)
    assert all(not (root / rel).exists() for rel in seal.SEALED)
    assert (root / "data" / "finetune" / "val.jsonl").exists()  # practice data stays
    seal.assert_sealed(root)
    blob = archive.read_bytes()
    assert b"s3cret-pass" not in blob and b"sealed" not in blob
    seal.unseal(root, archive, "s3cret-pass", hashes)
    for rel, data in contents.items():
        assert (root / rel).read_bytes() == data
    with pytest.raises(RuntimeError):
        seal.assert_sealed(root)


def test_unseal_rejects_changed_file(tmp_path):
    root = tmp_path / "repo"
    _sealed_tree(root)
    archive = tmp_path / "sealed.bin"
    hashes = seal.seal(root, archive, "pw-1")
    # the archive now holds a changed test.jsonl, sealed again with the same password
    _sealed_tree(root)
    (root / seal.SEALED[0]).write_text('{"id": "q0", "text": "changed"}\n', encoding="utf-8")
    seal.seal(root, archive, "pw-1")
    with pytest.raises(RuntimeError, match="SHA-256"):
        seal.unseal(root, archive, "pw-1", hashes)
    assert all(not (root / rel).exists() for rel in seal.SEALED)  # nothing partial left
    assert not list(root.rglob("*.tmp"))
    with pytest.raises(RuntimeError):
        seal.unseal(root, archive, "wrong password", hashes)
    assert all(not (root / rel).exists() for rel in seal.SEALED)


def test_session_refuses_when_unsealed(tmp_path):
    root = tmp_path / "repo"
    _sealed_tree(root)
    with pytest.raises(RuntimeError, match="sealed"):
        practice.Session(root)
    seal.seal(root, tmp_path / "sealed.bin", "pw")
    session = practice.Session(root, passes=2)
    session.spend(64)
    with pytest.raises(ValueError, match="64"):
        session.spend(65)
    session.spend(1)
    assert session.remaining == 0
    with pytest.raises(RuntimeError, match="budget"):
        session.spend(1)
    # a session also refuses once a sealed file reappears in plain form
    (root / seal.SEALED[1]).write_text("{}\n", encoding="utf-8")
    with pytest.raises(RuntimeError):
        practice.Session(root)


# --- forward (train group only; a tiny random model, no download) ------------------------------
class TinyTokenizer:
    """Characters as token ids; enough of the tokenizer API for ``forward.Model``."""

    eos_token_id = 1
    pad_token_id = 0

    def apply_chat_template(self, messages, tools=None, **kwargs):
        assert kwargs == {
            "add_generation_prompt": True,
            "tokenize": False,
            "enable_thinking": False,
        }
        return "".join(m["content"] for m in messages)[-12:]

    def encode(self, text, add_special_tokens=False):
        return [2 + ord(c) % 60 for c in text]

    def decode(self, ids, skip_special_tokens=False):
        return "".join(chr(ord("a") + (i % 26)) for i in ids)


@pytest.fixture
def tiny_model():
    torch = pytest.importorskip("torch")
    transformers = pytest.importorskip("transformers")
    from bist_harness.wsp import forward

    torch.manual_seed(0)
    config = transformers.LlamaConfig(
        vocab_size=64,
        hidden_size=16,
        intermediate_size=32,
        num_hidden_layers=2,
        num_attention_heads=2,
        num_key_value_heads=1,
        max_position_embeddings=128,
        tie_word_embeddings=False,
    )
    net = transformers.AutoModelForCausalLM.from_config(config).eval()
    return forward.Model(net, TinyTokenizer())


def test_forward_generate_and_edits_restore(tiny_model):
    import torch

    prompts = practice.turn_prompts(records(), limit=3)
    out = tiny_model.generate(prompts, max_new_tokens=4)
    assert len(out) == 3 and all(isinstance(t, str) for t in out)
    assert tiny_model.generate(prompts, max_new_tokens=4) == out  # greedy
    with pytest.raises(ValueError, match="64"):
        tiny_model.generate(prompts * 22, max_new_tokens=1)
    name = "model.layers.1.mlp.down_proj.weight"
    params = dict(tiny_model.model.named_parameters())
    before = params[name].detach().clone()
    new = before.clone()
    new[:, :4] += 3.0
    with tiny_model.with_edits({name: new}):
        assert torch.equal(params[name].detach(), new)
    assert torch.equal(params[name].detach(), before)
    with pytest.raises(ValueError, match="forbidden"):
        with tiny_model.with_edits(
            {"model.embed_tokens.weight": params["model.embed_tokens.weight"] + 1}
        ):
            pass
    pairs = tiny_model.side_by_side(prompts, {name: new}, max_new_tokens=4)
    assert [p["record_id"] for p in pairs] == [p.record_id for p in prompts]
    assert [p["base"] for p in pairs] == out
    assert torch.equal(params[name].detach(), before)


def test_forward_counts_passes_against_the_session(tiny_model, tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    tiny_model.session = practice.Session(root, passes=2)
    prompts = practice.turn_prompts(records(), limit=2)
    tiny_model.generate(prompts, max_new_tokens=2)
    tiny_model.side_by_side(prompts, {}, max_new_tokens=2)  # one pass, though it generates twice
    with pytest.raises(RuntimeError, match="budget"):
        tiny_model.generate(prompts, max_new_tokens=2)
