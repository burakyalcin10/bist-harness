"""WSP-4: a computed rank-one edit of one ``mlp.down_proj`` (design 2026-12-06-wsp4).

The edit is ``W' = W + alpha * u key^T`` (ROME's form):

- ``k`` is the mean ``down_proj`` input where the judgement turn's explanation begins;
- ``key = C^-1 k / (k^T C^-1 k)`` with ``C`` the second moment of ``down_proj`` inputs over a
  reference sample (tool turns, other explanation turns) plus a ridge: the rank-one edit
  whose output on ``k`` is ``alpha * u`` and whose mean squared output on the reference
  sample is the smallest;
- ``u`` is the shift of the layer's output that the judgement rules (G-35's variant A)
  cause; ``alpha = 1`` reproduces their mean effect.

The weights are stored in bf16, where a small entry of a rank-one delta rounds back to the
old value; ``build_edit`` checks what survives and, if too little does, rounds the delta
stochastically (unbiased) instead.

torch is imported inside the functions, as in ``edits.py``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from torch import Tensor

__all__ = [
    "MIN_COSINE",
    "RATIO",
    "RIDGE",
    "build_edit",
    "gated_key",
    "rank_one",
    "realized_effect",
    "stochastic_bf16",
]

MIN_COSINE = 0.95  # the realised effect on k must point along the intended one
RATIO = (0.8, 1.2)  # and keep this share of its size
RIDGE = 1e-2  # ridge of C, relative to its mean eigenvalue tr(C) / m


def gated_key(k: Tensor, moment: Tensor, count: int, ridge: float = RIDGE) -> Tensor:
    """``C^-1 k / (k^T C^-1 k)`` with ``C = moment / count + ridge * tr(C) / m * I`` (float64)."""
    import torch

    c = moment.detach().to("cpu", torch.float64) / count
    m = c.shape[0]
    c = c + (ridge * float(torch.trace(c)) / m) * torch.eye(m, dtype=torch.float64)
    k64 = k.detach().to("cpu", torch.float64)
    solved = torch.linalg.solve(c, k64)
    return solved / float(k64 @ solved)


def rank_one(weight: Tensor, u: Tensor, key: Tensor, alpha: float) -> Tensor:
    """``weight + alpha * outer(u, key)`` in float64; ``weight`` is ``[d, m]`` (out, in)."""
    import torch

    w = weight.detach().to("cpu", torch.float64)
    return w + alpha * torch.outer(
        u.detach().to("cpu", torch.float64), key.detach().to("cpu", torch.float64)
    )


def stochastic_bf16(x: Tensor, generator) -> Tensor:
    """Round to bf16 up or down at random, with the probability of each neighbour falling
    with its distance (so the mean is ``x``): 16 random bits are added below the bf16 part
    of the float32 bits, which are then cut off."""
    import torch

    bits = x.detach().to("cpu", torch.float32).contiguous().view(torch.int32)
    noise = torch.randint(0, 1 << 16, bits.shape, generator=generator, dtype=torch.int32)
    cut = (bits + noise) & torch.tensor(-65536, dtype=torch.int32)  # 0xFFFF0000
    return cut.view(torch.float32).to(torch.bfloat16)


def realized_effect(old: Tensor, new: Tensor, k: Tensor, target: Tensor) -> dict:
    """``(new - old) @ k`` against ``target``: their cosine and the ratio of their norms."""
    import torch

    effect = (new.detach().to("cpu", torch.float64) - old.detach().to("cpu", torch.float64)) @ (
        k.detach().to("cpu", torch.float64)
    )
    t = target.detach().to("cpu", torch.float64)
    en, tn = float(effect.norm()), float(t.norm())
    cosine = float(effect @ t) / (en * tn) if en and tn else 0.0
    return {"cosine": cosine, "ratio": en / tn if tn else 0.0}


def _holds(report: dict) -> bool:
    return report["cosine"] >= MIN_COSINE and RATIO[0] <= report["ratio"] <= RATIO[1]


def build_edit(
    weight: Tensor, u: Tensor, k: Tensor, key: Tensor, alpha: float, *, seed: int
) -> tuple[Tensor, dict]:
    """The edited weight in ``weight``'s dtype and a report of how much of the edit survived.

    Nearest rounding first; if the realised effect on ``k`` misses ``MIN_COSINE`` or
    ``RATIO``, a bf16 weight is rounded stochastically (seeded). ``ValueError`` when
    neither keeps the edit.
    """
    import torch

    exact = rank_one(weight, u, key, alpha)
    target = (exact - weight.detach().to("cpu", torch.float64)) @ k.detach().to(
        "cpu", torch.float64
    )
    new = exact.to(weight.dtype)
    report = {"rounding": "nearest", **realized_effect(weight, new, k, target), "alpha": alpha}
    if _holds(report):
        return new, report
    if weight.dtype == torch.bfloat16:
        generator = torch.Generator().manual_seed(seed)
        new = stochastic_bf16(exact, generator)
        report = {
            "rounding": "stochastic",
            **realized_effect(weight, new, k, target),
            "alpha": alpha,
        }
        if _holds(report):
            return new, report
    raise ValueError(
        f"no rounding keeps the edit (cosine {report['cosine']:.3f}, ratio {report['ratio']:.3f})"
    )
