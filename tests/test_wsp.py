"""Weight-space programming toolkit (Sprint 6, Task 9; EC-057, K-098).

No test seals or reads the real data files: the sealed set is rebuilt in ``tmp_path``.
Edit and forward tests need torch (the ``train`` group) and are skipped without it; the
forward tests use a tiny randomly initialised model, never downloaded weights.
"""

import json
import math
from pathlib import Path

import pytest

from bist_harness.finetune.record import TrainingRecord
from bist_harness.harness.evidence import DISCLAIMER, Evidence
from bist_harness.harness.intent import INTENT_SYSTEM_PROMPT, Intent
from bist_harness.harness.machine import _state_prompt
from bist_harness.harness.routes import ALLOWED_TOOLS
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


DATES = {"start": "2022-10-19", "end": "2023-01-27"}


def tool_record(
    i: int = 0,
    ticker: str = "EKGYO",
    *,
    state: str = "LOAD_MARKET_DATA",
    scenario: str = "SECTOR_LAGGARD",
    calls: list | None = None,
    question: str = QUESTION,
) -> TrainingRecord:
    if calls is None:
        calls = [
            ("get_stock_history", {"ticker": ticker, **DATES}),
            ("get_index_history", {"index": "XU100", **DATES}),
        ]
    intent = Intent(scenario, ticker, None, DATES["start"], DATES["end"], None, "tr")
    return _record(
        i,
        "tool_call",
        scenario=scenario,
        state=state,
        messages=[
            {"role": "system", "content": _state_prompt(state, intent)},
            {"role": "user", "content": question.format(ticker=ticker)},
        ],
        tools=to_ollama_tools(ALLOWED_TOOLS[state]),
        target={
            "role": "assistant",
            "tool_calls": [
                {"type": "function", "function": {"name": n, "arguments": a}} for n, a in calls
            ],
        },
        meta={"state": state},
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


REVERSAL_QUESTION = (
    "19 Ekim 2022 ile 27 Ocak 2023 arasında {ticker} hissesinin teknik olaylarını incele."
)


def reversal_record(i: int = 0) -> TrainingRecord:
    call = {"ticker": "THYAO", **DATES, "event_type": "BOLLINGER_LOWER_TOUCH"}
    return tool_record(
        i,
        "THYAO",
        state="RUN_PATTERN_AND_REVERSAL_ANALYSIS",
        scenario="TECHNICAL_REVERSAL",
        calls=[("detect_reversal_events", call)],
        question=REVERSAL_QUESTION,
    )


def test_score_turn_tool_match_uses_check_call_normalisation():
    prompt = _prompt(tool_record())
    dates = DATES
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
    # lists without order, 20 == 20.0, but True is not 1
    assert score.call_key("x", {"universe": ["tcell", "AKBNK"]}) == score.call_key(
        "x", {"universe": ["AKBNK", "TCELL"]}
    )
    assert score.call_key("x", {"horizon_days": 20.0}) == score.call_key("x", {"horizon_days": 20})
    assert score.call_key("x", {"flag": True}) != score.call_key("x", {"flag": 1})
    # an argument equal to the tool's default is the same call as one that omits it
    assert score.call_key("find_support_resistance", {"tolerance": 0.015}) == score.call_key(
        "find_support_resistance", {}
    )
    reversal = _prompt(reversal_record())
    base = {"ticker": "THYAO", **dates, "event_type": "BOLLINGER_LOWER_TOUCH"}
    with_defaults = _xml_call(
        "detect_reversal_events", {**base, "forward_days": 5, "direction": "BULLISH"}
    )
    assert score.score_turn(reversal, with_defaults) == 1.0
    other = _xml_call("detect_reversal_events", {**base, "forward_days": 10})
    assert score.score_turn(reversal, other) == 0.0


def test_argument_defaults_are_the_servers():
    import inspect

    from bist_harness.mcp_server import server
    from bist_harness.tools.schemas import ARGUMENT_DEFAULTS

    for tool, defaults in ARGUMENT_DEFAULTS.items():
        params = inspect.signature(getattr(server, tool)).parameters
        assert {k: params[k].default for k in defaults} == defaults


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
    reply = json.loads(intent.reference["target"]["content"])
    no_dates = _prompt(
        _record(
            9,
            "intent",
            messages=[
                {"role": "system", "content": INTENT_SYSTEM_PROMPT},
                {"role": "user", "content": "EKGYO hissesini sektörüyle karşılaştır."},
            ],
            target=intent.reference["target"],
        )
    )
    swapped = json.dumps({**reply, "start": reply["end"], "end": reply["start"]})
    rows = [
        (intent, swapped),
        (intent, json.dumps({**reply, "ticker": "TCELL TTKOM"})),
        (intent, json.dumps({**reply, "ticker": "Türk Hava Yolları"})),
        (intent, json.dumps({**reply, "ticker": "Ford Otosan"})),
        (intent, json.dumps({**reply, "ticker": "Eregli Demir Celik"})),
        (intent, json.dumps({**reply, "sector": "Kuantum Bilişim"})),
        (intent, intent.reference["target"]),
        (no_dates, swapped),  # the question names no dates: no swap can be told
    ]
    prompts, outputs = [p for p, _ in rows], [o for _, o in rows]
    assert set(score.DEFECTS) == {
        "unparsed",
        "wrong_tool",
        "extra_call",
        "missing_call",
        "wrong_argument",
        "ticker_merge",
        "unknown_sector",
        "date_swap",
        "invalid_explanation",
    }
    assert set(score.ELIGIBLE) == set(score.DEFECTS)
    swap = score.defect_rate(prompts, outputs, "date_swap")
    assert (swap.defect, swap.count, swap.eligible) == ("date_swap", 1, 7)
    assert swap.rate == pytest.approx(1 / 7)
    # company names are not merged codes; only universe tickers count
    merge = score.defect_rate(prompts, outputs, "ticker_merge")
    assert (merge.count, merge.eligible) == (1, 8)
    sector = score.defect_rate(prompts, outputs, "unknown_sector")
    assert (sector.count, sector.eligible) == (1, 1)  # only turns with a sector field
    # tool turns: what the harness would do with the calls
    tool = _prompt(tool_record())
    stock_only = _prompt(
        tool_record(1, calls=[("get_stock_history", {"ticker": "EKGYO", **DATES})])
    )
    stock = _xml_call("get_stock_history", {"ticker": "EKGYO", **DATES})
    index = _xml_call("get_index_history", {"index": "XU100", **DATES})
    reversal = _prompt(reversal_record())
    rev = {"ticker": "THYAO", **DATES, "event_type": "BOLLINGER_LOWER_TOUCH"}
    calls = [
        (tool, "I cannot call tools."),  # unparsed
        (tool, stock + index + _xml_call("calculate_indicators", {"ticker": "EKGYO"})),
        (stock_only, stock + index),  # extra_call: allowed, not canonical
        (tool, stock),  # missing_call: the harness tops up get_index_history
        (tool, _xml_call("get_stock_history", {"ticker": "TCELL", **DATES}) + index),
        (tool, tool.reference["target"]),
        (reversal, _xml_call("detect_reversal_events", {**rev, "forward_days": 5})),
        (reversal, _xml_call("detect_reversal_events", {**rev, "forward_days": 7})),
    ]
    tools, replies = [p for p, _ in calls], [o for _, o in calls]
    expected = {
        "unparsed": [0],
        "wrong_tool": [1],
        "extra_call": [2],
        "missing_call": [3],
        "wrong_argument": [4, 7],  # TCELL is not the intent's stock; 7 is not a forward_days
    }
    for defect, rows_with in expected.items():
        found = [k for k, (p, o) in enumerate(calls) if score.DEFECTS[defect](p, o)]
        assert found == rows_with, defect
        rate = score.defect_rate(tools, replies, defect)
        assert (rate.count, rate.eligible) == (len(rows_with), len(calls))
        assert rate.rate == pytest.approx(len(rows_with) / len(calls))
    review = score.review_calls(tool, calls[4][1])
    assert "INTENT_MISMATCH" in review.wrong_argument[0]
    explanation = _prompt(explanation_record())
    assert score.defect_rate([explanation], ["{}"], "invalid_explanation").rate == 1.0
    none = score.defect_rate([explanation], ["{}"], "date_swap")
    assert none.eligible == 0 and none.count == 0 and math.isnan(none.rate)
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
    g = torch.Generator().manual_seed(3)
    rank1 = old + 0.05 * torch.outer(torch.randn(8, generator=g), torch.randn(16, generator=g))
    edits.check_edit(layer, old, rank1)  # so does a rank-1 update
    # the norm inside a layer is not the final norm
    edits.check_edit("model.language_model.layers.0.linear_attn.norm.weight", old, changed)
    for c in (2.0, -0.5, 0.0, 1.0):
        with pytest.raises(ValueError, match="constant"):
            edits.check_edit(layer, old, old * c)
    # leaving one entry unscaled does not dodge the rule (a weight-sized tensor)
    big = torch.randn(64, 64, generator=torch.Generator().manual_seed(4))
    for c in (2.0, -0.5, 0.0):
        dodge = big * c
        dodge[0, 0] = big[0, 0]
        with pytest.raises(ValueError, match="constant"):
            edits.check_edit(layer, big, dodge)
    bf16 = old.to(torch.bfloat16)
    with pytest.raises(ValueError, match="constant"):
        edits.check_edit(layer, bf16, bf16 * 1.37)
    # checked as the parameter will hold it: a float32 scaling of a bf16 tensor
    with pytest.raises(ValueError, match="constant"):
        edits.check_edit(layer, bf16, bf16.float() * 1.37)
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


def test_random_control_keeps_count_and_norm_in_bf16():
    torch = pytest.importorskip("torch")
    from bist_harness.wsp import edits

    g = torch.Generator().manual_seed(2)
    name = "model.language_model.layers.4.mlp.down_proj.weight"
    old = (0.02 * torch.randn(256, 256, generator=g)).to(torch.bfloat16)
    # a rank-1 edit of 0.2 % of the tensor's norm: many of its entries are below one bf16
    # step, so a naive random delta of the same norm loses entries to rounding
    delta = torch.outer(torch.randn(256, generator=g), torch.randn(256, generator=g))
    delta *= 0.002 * float(old.float().norm()) / float(delta.norm())
    new = (old.float() + delta).to(torch.bfloat16)
    base, made = {name: old}, {name: new}
    wanted = edits.edit_stats(made, base)
    assert 0 < wanted["changed"] < old.numel()
    control = edits.random_control(made, base, seed=11)
    assert control[name].dtype == torch.bfloat16
    got = edits.edit_stats(control, base)
    assert got["changed"] == wanted["changed"]
    assert got["relative_frobenius"] == pytest.approx(wanted["relative_frobenius"], rel=0.01)
    edits.check_edit(name, old, control[name])


def test_random_control_redraws_values_in_place_when_the_index_pool_is_dry():
    """A dense bf16 edit changes (nearly) every entry: no untouched index is left to move a
    rounded-back entry to, so the control redraws its value in place (Task 9 carry-over)."""
    torch = pytest.importorskip("torch")
    from bist_harness.wsp import edits

    g = torch.Generator().manual_seed(3)
    name = "model.language_model.layers.3.mlp.gate_proj.weight"
    old = (0.02 * torch.randn(48, 48, generator=g)).to(torch.bfloat16)
    # every entry moves by 1-3 bf16 steps: the pool of untouched indices is empty
    step = torch.finfo(torch.bfloat16).eps * 2.0 ** torch.floor(torch.log2(old.float().abs()))
    sign = torch.where(torch.rand(48, 48, generator=g) < 0.5, -1.0, 1.0)
    mult = torch.randint(1, 4, (48, 48), generator=g).float()
    new = (old.float() + sign * mult * step).to(torch.bfloat16)
    base, made = {name: old}, {name: new}
    wanted = edits.edit_stats(made, base)
    assert wanted["changed"] == old.numel()
    control = edits.random_control(made, base, seed=5)
    got = edits.edit_stats(control, base)
    assert got["changed"] == wanted["changed"]
    assert got["relative_frobenius"] == pytest.approx(wanted["relative_frobenius"], rel=0.01)
    again = edits.random_control(made, base, seed=5)
    assert torch.equal(again[name], control[name])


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
        "data/finetune/dev_questions.jsonl",
        "data/finetune/review-sample.md",
        "data/finetune/manifest.json",
    )
    assert set(hashes) == set(seal.SEALED)
    # the SHA-256 map is written next to the archive (not secret)
    assert json.loads(seal.hash_map_path(archive).read_text(encoding="utf-8")) == hashes
    assert all(not (root / rel).exists() for rel in seal.SEALED)
    assert (root / "data" / "finetune" / "val.jsonl").exists()  # practice data stays
    seal.assert_sealed(root)
    blob = archive.read_bytes()
    assert b"s3cret-pass" not in blob and b"sealed" not in blob
    seal.unseal(root, archive, "s3cret-pass")  # the map is read from beside the archive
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


def test_seal_restores_files_when_a_delete_fails(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    contents = _sealed_tree(root)
    real_unlink = Path.unlink

    def unlink(self, *args, **kwargs):
        if self.name == "dev60.jsonl":
            raise PermissionError("file in use")
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink)
    with pytest.raises(RuntimeError, match="dev60.jsonl"):
        seal.seal(root, tmp_path / "sealed.bin", "pw")
    for rel, data in contents.items():
        assert (root / rel).read_bytes() == data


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


def test_micro_batch_generates_one_prompt_at_a_time(tiny_model):
    """A pass of many prompts on the 4-bit 9B overruns the card as one padded batch; with
    ``micro_batch`` it runs the prompts in slices, one pass for the budget all the same."""
    prompts = practice.turn_prompts(records(), limit=3)
    alone = [tiny_model.generate([p], max_new_tokens=4)[0] for p in prompts]
    sizes = []
    real = tiny_model.model.generate

    def counting(**kwargs):
        sizes.append(kwargs["input_ids"].shape[0])
        return real(**kwargs)

    tiny_model.model.generate = counting
    tiny_model.micro_batch = 1
    assert tiny_model.generate(prompts, max_new_tokens=4) == alone
    assert sizes == [1, 1, 1]


def test_forward_counts_passes_against_the_session(tiny_model, tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    tiny_model.session = practice.Session(root, passes=2)
    prompts = practice.turn_prompts(records(), limit=2)
    tiny_model.generate(prompts, max_new_tokens=2)
    tiny_model.side_by_side(prompts, {}, max_new_tokens=2)  # one pass, though it generates twice
    with pytest.raises(RuntimeError, match="budget"):
        tiny_model.generate(prompts, max_new_tokens=2)


# --- 4-bit loading (WSP-2, plan Task 3) ---------------------------------------------------------
def _quantize_one(tiny_model, name):
    """Stand in a 4-bit packed weight (uint8, as bitsandbytes stores it) for ``name``."""
    import torch

    module_name, _, attr = name.rpartition(".")
    module = tiny_model.model.get_submodule(module_name)
    packed = torch.zeros(8, dtype=torch.uint8)
    setattr(module, attr, torch.nn.Parameter(packed, requires_grad=False))
    return packed


def test_with_edits_refuses_quantized_parameters(tiny_model):
    import torch

    name = "model.layers.0.mlp.up_proj.weight"
    packed = _quantize_one(tiny_model, name)
    with pytest.raises(TypeError, match="4-bit"):
        with tiny_model.with_edits({name: torch.ones(8)}):
            pass
    assert torch.equal(dict(tiny_model.model.named_parameters())[name].detach(), packed)


def test_editable_lists_only_floating_parameters(tiny_model):
    _quantize_one(tiny_model, "model.layers.0.mlp.up_proj.weight")
    names = tiny_model.editable()
    assert "model.layers.0.mlp.up_proj.weight" not in names
    assert "model.layers.1.mlp.down_proj.weight" in names
    assert not any(n.startswith(("model.embed_tokens", "lm_head", "model.norm")) for n in names)


def test_load_passes_skip_modules_to_the_quant_config(monkeypatch):
    pytest.importorskip("torch")
    transformers = pytest.importorskip("transformers")
    from transformers.integrations import sdpa_attention

    from bist_harness.wsp import forward

    monkeypatch.setattr(sdpa_attention, "use_gqa_in_sdpa", sdpa_attention.use_gqa_in_sdpa)
    seen = {}

    class Net:
        def eval(self):
            return self

        def to(self, device):
            raise AssertionError("a 4-bit model is placed by device_map, not .to()")

    def model_from(path, **kwargs):
        seen.update(kwargs)
        return Net()

    config = type("C", (), {"architectures": ["Qwen3_5ForCausalLM"]})()
    monkeypatch.setattr(transformers.AutoConfig, "from_pretrained", lambda *a, **k: config)
    monkeypatch.setattr(transformers.AutoModelForCausalLM, "from_pretrained", model_from)
    monkeypatch.setattr(transformers.AutoTokenizer, "from_pretrained", lambda *a, **k: object())
    assert forward.Model.load("merged", quantize_4bit=True).micro_batch == 1
    quant = seen["quantization_config"]
    assert quant.load_in_4bit and quant.bnb_4bit_quant_type == "nf4"
    assert quant.llm_int8_skip_modules == list(forward.KEEP_BF16)
    assert forward.KEEP_BF16 == ("lm_head", "mlp.down_proj")
    assert seen["device_map"] == {"": 0}
    forward.Model.load("merged", quantize_4bit=True, keep_bf16=["lm_head", "layers.9.mlp"])
    assert seen["quantization_config"].llm_int8_skip_modules == ["lm_head", "layers.9.mlp"]


def test_load_turns_off_sdpa_gqa(monkeypatch):
    """Without flash attention (Windows wheels) SDPA's enable_gqa path runs the fp32 math
    kernel: a 3.7k-token prefill took 21 s instead of 2 s. Loading repeats the K/V heads."""
    torch = pytest.importorskip("torch")
    transformers = pytest.importorskip("transformers")
    from transformers.integrations import sdpa_attention

    from bist_harness.wsp import forward

    monkeypatch.setattr(sdpa_attention, "use_gqa_in_sdpa", lambda *a, **k: True)
    key = torch.zeros(1, 4, 8, 64)

    class Net:
        def eval(self):
            return self

    config = type("C", (), {"architectures": ["Qwen3_5ForCausalLM"]})()
    monkeypatch.setattr(transformers.AutoConfig, "from_pretrained", lambda *a, **k: config)
    monkeypatch.setattr(transformers.AutoModelForCausalLM, "from_pretrained", lambda *a, **k: Net())
    monkeypatch.setattr(transformers.AutoTokenizer, "from_pretrained", lambda *a, **k: object())
    forward.Model.load("merged", quantize_4bit=True)
    assert not sdpa_attention.use_gqa_in_sdpa(None, key, key)


def test_go_escape_touches_only_the_tool_json_lines():
    """Ollama marshals tool schemas with Go's encoder, which writes < > & as backslash-u
    escapes (planned conditions: "RSI_14 <= 30"); the template's own tags stay as they are."""
    from bist_harness.wsp.forward import go_escape_tools

    text = (
        "<|im_start|>system\n# Tools\n<tools>\n"
        '{"type": "function", "function": {"description": "LOW <= BB_LOWER & x > 1"}}\n'
        '{"name": "b"}\n'
        "</tools>\nCall <tool_call> tags.<|im_end|>\n<|im_start|>user\nRSI < 30?<|im_end|>\n"
    )
    out = go_escape_tools(text)
    assert r'"LOW \u003c= BB_LOWER \u0026 x \u003e 1"' in out
    assert out.count("<tools>") == 1 and out.count("</tools>") == 1
    assert "Call <tool_call> tags." in out and "RSI < 30?" in out
    assert go_escape_tools("no tools here <b>") == "no tools here <b>"


def test_render_prompt_renders_tools_with_angle_brackets():
    from bist_harness.wsp.forward import render_prompt

    class Template:
        def apply_chat_template(self, messages, tools=None, **kwargs):
            lines = "\n".join(json.dumps(t, ensure_ascii=False) for t in tools or [])
            return f"<tools>\n{lines}\n</tools>\n" + messages[-1]["content"]

    tool = {
        "type": "function",
        "function": {
            "name": "scan_events",
            "description": "series op value, e.g. RSI_14 <= 30",
            "parameters": {"type": "object", "properties": {}},
        },
    }
    prompt = practice.TurnPrompt("r", "tool", [{"role": "user", "content": "x < y"}], [tool], {})
    text = render_prompt(prompt, Template())
    assert r"RSI_14 \u003c= 30" in text and text.endswith("x < y")
