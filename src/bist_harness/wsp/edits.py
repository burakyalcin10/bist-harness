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
# a change within this share of its own size from the tensor's direction is a scaling
SCALE_RESIDUAL = 0.05
# the random control's delta norm may differ this much from the edit's (bf16 rounding)
NORM_RTOL = 0.01
CONTROL_ROUNDS = 200  # redraw-and-rescale rounds of the random control


def is_forbidden(name: str) -> bool:
    parts = name.split(".")
    return "embed_tokens" in parts or "lm_head" in parts or bool(_FINAL_NORM.search(name + "."))


def check_edit(name: str, old: Tensor, new: Tensor) -> None:
    """``ValueError`` for a forbidden tensor, a changed shape or ``new == c * old``.

    ``new`` is checked as the parameter will hold it (cast to ``old``'s dtype). Two tests
    of a constant multiple, both with ``c`` fitted by least squares over all entries:

    - element-wise within the rounding of the dtype, so a whole-tensor scaling done in
      bf16 is caught (a no-op, c = 1, and zeroing, c = 0, are constant multiples too);
    - the residual ``||new - c * old||`` is below ``SCALE_RESIDUAL`` of the change
      ``||new - old||``: the change points along the tensor itself, so scaling every entry
      but a few does not dodge the rule, while a local edit (a few entries, a rank-1
      update) is far from that direction and passes.
    """
    import torch

    if is_forbidden(name):
        raise ValueError(f"{name}: a forbidden tensor ({', '.join(FORBIDDEN)})")
    if tuple(old.shape) != tuple(new.shape):
        raise ValueError(f"{name}: shape {tuple(new.shape)} is not {tuple(old.shape)}")
    a = old.detach().to("cpu", torch.float64)
    b = new.detach().to(old.dtype).to("cpu", torch.float64)
    scale = float((a * a).sum())
    c = float((a * b).sum()) / scale if scale else 0.0
    eps = torch.finfo(old.dtype).eps
    if torch.allclose(b, c * a, rtol=eps, atol=torch.finfo(torch.float32).tiny):
        raise ValueError(f"{name}: the edit multiplies the whole tensor by a constant ({c:g})")
    change = float((b - a).norm())
    residual = float((b - c * a).norm())
    if scale and residual <= SCALE_RESIDUAL * change:
        raise ValueError(
            f"{name}: the edit is a near-constant multiple of the tensor "
            f"(c = {c:g}, residual {residual / change:.3g} of the change)"
        )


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


def _surviving_values(old: Tensor, dtype, scale: float, generator) -> Tensor:
    """Fresh unscaled values (random sign) whose scaled change is 1 to 2 steps of ``dtype``.

    ``old`` holds the entries' current values (float64); ``scale`` is what the values are
    multiplied by before they are added, so the change survives the cast to ``dtype``.
    """
    import torch

    tiny = torch.finfo(torch.float32).tiny
    step = torch.finfo(dtype).eps * 2.0 ** torch.floor(torch.log2(old.abs().clamp_min(tiny)))
    size = torch.rand(old.numel(), generator=generator, dtype=torch.float64) + 1.0
    sign = torch.where(
        torch.rand(old.numel(), generator=generator, dtype=torch.float64) < 0.5, -1.0, 1.0
    )
    return sign * size * step / scale


def random_control(
    edits: Mapping[str, Tensor], base: Mapping[str, Tensor], *, seed: int
) -> dict[str, Tensor]:
    """The control edit: per tensor, as many changed entries and the same delta norm.

    Counted as the parameters hold them: the edit ``W`` is cast to the tensor's dtype, and
    so is the control. Indices are drawn uniformly and the direction is Gaussian, both from
    ``seed`` (tensors in name order), so a seed always gives the same control. A dense edit
    leaves no untouched index to move a rounded-back entry to; its value is then redrawn in
    place, large enough to survive the cast.

    In bf16 a small entry of the delta rounds back to the old value, so a plain random delta
    of ``W``'s norm changes fewer entries than ``W``. Each round therefore scales the delta
    to the target norm, casts it, and moves every drawn entry that rounded back to a fresh
    random index with a fresh value; the target is then corrected by the realised norm.
    Like ``W``'s, the control's surviving entries are those where a change of that size is
    larger than half a step of the dtype. ``RuntimeError`` when the realised count is not
    ``W``'s or the realised norm is more than ``NORM_RTOL`` away from it.
    """
    import torch

    generator = torch.Generator().manual_seed(seed)
    out: dict[str, Tensor] = {}
    for name in sorted(edits):
        old = base[name].detach()
        dtype = old.dtype
        a = old.to("cpu", torch.float64).flatten()
        delta = edits[name].detach().to(dtype).to("cpu", torch.float64).flatten() - a
        count = int((delta != 0).sum())
        norm = float(delta.norm())
        if not count:
            out[name] = old.clone()
            continue
        order = torch.randperm(a.numel(), generator=generator)
        chosen, pool = order[:count].clone(), order[count:]
        values = torch.randn(count, generator=generator, dtype=torch.float64)
        target, used = norm, 0
        tolerance = max(torch.finfo(dtype).eps, 1e-6) * norm
        result = None
        for _ in range(CONTROL_ROUNDS):
            moved = a.clone()
            moved[chosen] += values * (target / float(values.norm()))
            new = moved.to(dtype)
            realised = new.to(torch.float64) - a
            lost = realised[chosen] == 0
            got = float(realised.norm())
            if not bool(lost.any()):
                result = (new, got)
                if abs(got - norm) <= tolerance:
                    break
                target *= norm / got
                continue
            lost_at = lost.nonzero().flatten()
            # untouched indices first; when the pool runs dry (a dense edit) the rest of the
            # lost entries keep their index and get a fresh value that survives rounding
            take = min(int(lost_at.numel()), pool.numel() - used)
            if take:
                chosen[lost_at[:take]] = pool[used : used + take]
                used += take
                values[lost_at[:take]] = torch.randn(take, generator=generator, dtype=torch.float64)
            stay = lost_at[take:]
            if stay.numel():
                values[stay] = _surviving_values(
                    a[chosen[stay]], dtype, target / float(values.norm()), generator
                )
        if result is None:
            raise RuntimeError(f"{name}: no control with {count} changed entries was found")
        new, got = result
        changed = int((new.to(torch.float64) != a).sum())
        if changed != count or abs(got - norm) > NORM_RTOL * norm:
            raise RuntimeError(
                f"{name}: the control changes {changed} entries with norm {got:.6g}; "
                f"the edit changes {count} with norm {norm:.6g}"
            )
        out[name] = new.view(old.shape).to(old.device)
    return out
