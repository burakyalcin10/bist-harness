"""Edit rules, edit statistics and the random control (EC-057).

The rules of the original setup: the embeddings, the output layer and the final norm are
not edited, and a whole tensor is not multiplied by a constant (``check_edit``).
``random_control`` builds the control arm R for one edit: the same tensors, the same number
of changed entries and the same delta norm, in a random direction at random indices.

Works on torch tensors; torch is imported inside the functions, so this module imports
without the ``train`` group.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from torch import Tensor

__all__ = ["FORBIDDEN", "check_edit", "edit_stats", "is_forbidden", "random_control"]

FORBIDDEN = ("embed_tokens", "lm_head", "model.norm")
# The final norm is "model.norm" in a text-only model and "model.language_model.norm" in
# Qwen3.5's checkpoint; a norm inside a layer ("layers.0.linear_attn.norm") is allowed.
_FINAL_NORM = re.compile(r"(?:^|\.)(?:model|language_model)\.norm\.")
_LAYER = re.compile(r"(?:^|\.)layers\.(\d+)\.")


def is_forbidden(name: str) -> bool:
    parts = name.split(".")
    return "embed_tokens" in parts or "lm_head" in parts or bool(_FINAL_NORM.search(name + "."))


def check_edit(name: str, old: Tensor, new: Tensor) -> None:
    """``ValueError`` for a forbidden tensor, a changed shape or ``new == c * old``.

    The constant test is element-wise within the rounding of the tensor's dtype, so a
    whole-tensor scaling done in bf16 is caught while a change of a single entry is not.
    A no-op (c = 1) and zeroing the tensor (c = 0) are constant multiples too.
    """
    import torch

    if is_forbidden(name):
        raise ValueError(f"{name}: a forbidden tensor ({', '.join(FORBIDDEN)})")
    if tuple(old.shape) != tuple(new.shape):
        raise ValueError(f"{name}: shape {tuple(new.shape)} is not {tuple(old.shape)}")
    a = old.detach().to("cpu", torch.float64)
    b = new.detach().to("cpu", torch.float64)
    scale = float((a * a).sum())
    c = float((a * b).sum()) / scale if scale else 0.0
    eps = max(torch.finfo(old.dtype).eps, torch.finfo(new.dtype).eps)
    if torch.allclose(b, c * a, rtol=eps, atol=torch.finfo(torch.float32).tiny):
        raise ValueError(f"{name}: the edit multiplies the whole tensor by a constant ({c:g})")


def _layer(name: str) -> int | None:
    found = _LAYER.search(name)
    return int(found[1]) if found else None


def edit_stats(edits: Mapping[str, Tensor], base: Mapping[str, Tensor]) -> dict:
    """Changed parameters, layers and the relative Frobenius norm of an edit.

    ``base`` maps names to the original tensors (a ``state_dict`` or a dict). The relative
    norm is ``||delta|| / ||base||`` over all edited tensors together.
    """
    import torch

    per_tensor: dict[str, dict] = {}
    delta_sq = base_sq = 0.0
    for name in sorted(edits):
        old = base[name].detach().to("cpu", torch.float64)
        delta = edits[name].detach().to("cpu", torch.float64) - old
        d2, b2 = float((delta * delta).sum()), float((old * old).sum())
        delta_sq, base_sq = delta_sq + d2, base_sq + b2
        per_tensor[name] = {
            "changed": int((delta != 0).sum()),
            "relative_frobenius": (d2 / b2) ** 0.5 if b2 else float("inf"),
        }
    layers = sorted({n for n in (_layer(name) for name in edits) if n is not None})
    return {
        "tensors": len(edits),
        "changed": sum(t["changed"] for t in per_tensor.values()),
        "layers": layers,
        "relative_frobenius": (delta_sq / base_sq) ** 0.5 if base_sq else 0.0,
        "per_tensor": per_tensor,
    }


def random_control(
    edits: Mapping[str, Tensor], base: Mapping[str, Tensor], *, seed: int
) -> dict[str, Tensor]:
    """The control edit: per tensor, as many changed entries and the same delta norm.

    The indices are drawn uniformly and the direction is Gaussian, both from ``seed``
    (tensors in name order), so a seed always gives the same control. The delta is built
    in float32 and added in the tensor's dtype; in bf16 the rounding can move the realised
    norm slightly.
    """
    import torch

    generator = torch.Generator().manual_seed(seed)
    out: dict[str, Tensor] = {}
    for name in sorted(edits):
        old = base[name].detach()
        delta = edits[name].detach().to(old.device, torch.float32) - old.to(torch.float32)
        count = int((delta != 0).sum())
        norm = float(delta.norm())
        flat = torch.zeros(old.numel(), dtype=torch.float32)
        if count:
            where = torch.randperm(old.numel(), generator=generator)[:count]
            direction = torch.randn(count, generator=generator, dtype=torch.float32)
            direction[direction == 0] = 1.0  # every drawn index changes
            flat[where] = direction * (norm / float(direction.norm()))
        rand = flat.view(old.shape).to(old.device)
        out[name] = (old.to(torch.float32) + rand).to(old.dtype)
    return out
