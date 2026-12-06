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
