"""WSP-4 steering edit (plan 2026-12-06-wsp4, Tasks 1-2): key, rank-one edit, bf16 rounding.

Pure tensor tests; the model tests use ``tests/test_wsp.py``'s tiny random model.
"""

import pytest

torch = pytest.importorskip("torch")

from bist_harness.wsp import steer  # noqa: E402


def test_gated_key_meets_its_key_with_one():
    gen = torch.Generator().manual_seed(0)
    rows = torch.randn(50, 6, generator=gen, dtype=torch.float64)
    moment = rows.T @ rows
    k = torch.randn(6, generator=gen, dtype=torch.float64)
    key = steer.gated_key(k, moment, count=50)
    assert key.dtype == torch.float64
    assert float(key @ k) == pytest.approx(1.0, rel=1e-9)


def test_gated_key_is_quiet_on_the_reference_directions():
    gen = torch.Generator().manual_seed(1)
    n, m = 200, 8
    e = torch.eye(m, dtype=torch.float64)
    big = torch.randn(n, 2, generator=gen, dtype=torch.float64) * 10.0
    rows = big[:, :1] * e[0] + big[:, 1:] * e[1]
    rows = rows + 0.1 * torch.randn(n, m, generator=gen, dtype=torch.float64)
    k = e[0] + e[2]
    key = steer.gated_key(k, rows.T @ rows, count=n)
    assert abs(float(key @ e[0])) < 0.1 * abs(float(key @ k))


def test_rank_one_adds_alpha_u_on_the_key():
    gen = torch.Generator().manual_seed(2)
    w = torch.randn(4, 6, generator=gen)
    u = torch.randn(4, generator=gen)
    k = torch.randn(6, generator=gen)
    key = k.double() / float(k.double() @ k.double())
    new = steer.rank_one(w, u, key, alpha=4.0)
    assert new.dtype == torch.float64
    assert torch.allclose((new - w.double()) @ k.double(), 4.0 * u.double(), atol=1e-9)


def test_stochastic_bf16_is_unbiased_between_neighbours():
    x = 1.0 + 0.3 * 0.0078125  # between the bf16 neighbours 1.0 and 1.0078125
    gen = torch.Generator().manual_seed(3)
    values = steer.stochastic_bf16(torch.full((4000,), x, dtype=torch.float64), gen)
    assert values.dtype == torch.bfloat16
    assert set(values.float().unique().tolist()) <= {1.0, 1.0078125}
    assert float(values.double().mean()) == pytest.approx(x, abs=5e-4)


def test_realized_effect_of_an_exact_edit():
    old = torch.zeros(3, 4, dtype=torch.float64)
    k = torch.tensor([1.0, 0.0, 0.0, 0.0], dtype=torch.float64)
    new = old.clone()
    new[:, 0] = torch.tensor([1.0, 2.0, 3.0], dtype=torch.float64)
    report = steer.realized_effect(old, new, k, torch.tensor([2.0, 4.0, 6.0]))
    assert report["cosine"] == pytest.approx(1.0)
    assert report["ratio"] == pytest.approx(0.5)


def test_build_edit_keeps_nearest_rounding_when_it_survives():
    gen = torch.Generator().manual_seed(4)
    w = (torch.randn(4, 16, generator=gen) * 0.01).to(torch.bfloat16)
    u = torch.randn(4, generator=gen)
    k = torch.randn(16, generator=gen)
    key = k.double() / float(k.double() @ k.double())
    new, report = steer.build_edit(w, u, k, key, alpha=8.0, seed=0)
    assert report["rounding"] == "nearest" and report["cosine"] >= 0.95
    assert report["alpha"] == 8.0 and new.dtype == torch.bfloat16


def test_build_edit_falls_back_to_stochastic_rounding():
    # weights at 1.0 (bf16 step above: 0.0078); delta entries ~1e-3 vanish when rounded
    w = torch.ones(8, 4096, dtype=torch.bfloat16)
    u = torch.linspace(0.5, 1.0, 8)
    k = torch.ones(4096)
    key = k.double() / float(k.double() @ k.double())
    nearest = steer.rank_one(w, u, key, alpha=4.0).to(torch.bfloat16)
    assert torch.equal(nearest, w)  # the premise: plain rounding loses the edit
    new, report = steer.build_edit(w, u, k, key, alpha=4.0, seed=0)
    assert report["rounding"] == "stochastic"
    assert 0.8 <= report["ratio"] <= 1.2 and report["cosine"] >= 0.95
    assert new.dtype == torch.bfloat16


def test_build_edit_refuses_when_no_rounding_keeps_the_edit():
    w = torch.ones(2, 4, dtype=torch.float32)
    u = torch.tensor([1e-12, 1e-12])
    k = torch.ones(4)
    key = k.double() / 4.0
    with pytest.raises(ValueError, match="rounding"):
        steer.build_edit(w, u, k, key, alpha=1.0, seed=0)


# --- Task 2: positions, capture, second moment (tiny random model) -----------------------------
from bist_harness.wsp import forward  # noqa: E402
from bist_harness.wsp.practice import TurnPrompt  # noqa: E402
from tests.test_wsp import tiny_model as _tiny_model  # noqa: E402

tiny_model = _tiny_model  # the shared tiny random model fixture

REPLY = '{"action": "X", "explanation": "Evet, cunku iki donemde de ayni"}'


def _prompt(user="soru metni", system="sistem"):
    return TurnPrompt(
        record_id="Q01:S2:0",
        kind="explanation",
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        tools=[],
        reference={},
    )


def test_answer_positions_start_at_the_opening_quote(tiny_model):
    ids, pos = steer.answer_positions(tiny_model.tokenizer, "istem", REPLY)
    q = len("istem") + REPLY.index(steer.MARKER) + len(steer.MARKER) - 1
    assert pos == list(range(q, q + 1 + steer.AFTER))
    assert len(ids) == len("istem") + len(REPLY)


def test_answer_positions_stop_at_the_reply_end(tiny_model):
    reply = '{"action": "X", "explanation": "Ev'
    _, pos = steer.answer_positions(tiny_model.tokenizer, "istem", reply)
    assert pos[-1] == len("istem") + len(reply) - 1 and len(pos) == 3


def test_answer_positions_without_marker_is_empty(tiny_model):
    assert steer.answer_positions(tiny_model.tokenizer, "istem", "duz metin")[1] == []


def test_candidate_layers_of_32():
    assert steer.candidate_layers(32) == [10, 14, 18, 22]


def test_layer_modules_and_down_proj_name(tiny_model):
    layers = steer.layer_modules(tiny_model.model)
    assert sorted(layers) == [0, 1]
    assert layers[1][1] is tiny_model.model.model.layers[1].mlp.down_proj
    name = steer.down_proj_name(tiny_model.model, 1)
    assert name == "model.layers.1.mlp.down_proj.weight"


def test_with_system_replaces_only_the_system_message():
    p = steer.with_system(_prompt(), "kurallar")
    assert p.messages[0]["content"] == "kurallar"
    assert p.messages[1] == _prompt().messages[1]
    assert _prompt().messages[0]["content"] == "sistem"


def test_capture_matches_hidden_states(tiny_model):
    p = _prompt()
    text = forward.render_prompt(p, tiny_model.tokenizer)
    ids, pos = steer.answer_positions(tiny_model.tokenizer, text, REPLY)
    got = steer.capture(tiny_model, p, REPLY, [0])
    resid, inner = got[0]
    assert resid.shape == (len(pos), 16) and inner.shape == (len(pos), 32)
    with torch.no_grad():
        out = tiny_model.model(input_ids=torch.tensor([ids]), output_hidden_states=True)
    assert torch.allclose(resid, out.hidden_states[1][0, pos].float(), atol=1e-5)


def test_edit_moves_the_layer_output_by_the_gate(tiny_model):
    p = _prompt()
    resid0, inner0 = steer.capture(tiny_model, p, REPLY, [0])[0]
    gen = torch.Generator().manual_seed(5)
    u = torch.randn(16, generator=gen)
    key = torch.randn(32, generator=gen, dtype=torch.float64)
    name = steer.down_proj_name(tiny_model.model, 0)
    weight = dict(tiny_model.model.named_parameters())[name].detach()
    new = steer.rank_one(weight, u, key, alpha=2.0).float()
    with tiny_model.with_edits({name: new}):
        resid1, _ = steer.capture(tiny_model, p, REPLY, [0])[0]
    expected = torch.outer((inner0.double() @ key).float(), 2.0 * u)
    assert torch.allclose(resid1 - resid0, expected, atol=1e-4)


def test_second_moment_counts_every_position(tiny_model):
    p1, p2 = _prompt(), _prompt(user="baska soru")
    r1, r2 = REPLY, '{"action": "Y", "explanation": "Hayir"}'
    tok = tiny_model.tokenizer
    n1 = len(steer.answer_positions(tok, forward.render_prompt(p1, tok), r1)[0])
    n2 = len(steer.answer_positions(tok, forward.render_prompt(p2, tok), r2)[0])
    moment, count = steer.second_moment(tiny_model, [(p1, r1), (p2, r2)], layer=1)
    assert count == n1 + n2 and moment.shape == (32, 32)
    assert moment.dtype == torch.float64
    assert torch.allclose(moment, moment.T)


def test_second_moment_sums_in_float64_over_every_position(tiny_model):
    """The 9B's 12288-wide moment is summed on the CPU in float64: a float32 sum on the card
    filled its memory (6 Dec). The result is the float64 sum of h h^T over every position."""
    items = [(_prompt(), REPLY), (_prompt(user="baska soru"), '{"action": "Y", "explanation": "Hayir"}')]
    tok = tiny_model.tokenizer
    down = steer.layer_modules(tiny_model.model)[1][1]
    rows = []

    def take(_module, inputs):
        rows.append(inputs[0][0].detach().to("cpu", torch.float64))
        raise steer._Stop

    for prompt, reply in items:
        ids, _ = steer.answer_positions(tok, forward.render_prompt(prompt, tok), reply)
        steer._forward(tiny_model, ids, [(down, "pre", take)])
    h = torch.cat(rows)
    moment, count = steer.second_moment(tiny_model, items, layer=1)
    assert count == h.shape[0]
    assert torch.allclose(moment, h.T @ h, rtol=1e-12, atol=1e-12)
