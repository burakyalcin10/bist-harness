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

import dataclasses
import re
from collections.abc import Sequence
from typing import TYPE_CHECKING

from bist_harness.wsp.forward import Model, render_prompt
from bist_harness.wsp.practice import TurnPrompt

if TYPE_CHECKING:
    from torch import Tensor

__all__ = [
    "AFTER",
    "MARKER",
    "MIN_COSINE",
    "RATIO",
    "RIDGE",
    "answer_positions",
    "build_edit",
    "candidate_layers",
    "capture",
    "down_proj_name",
    "gated_key",
    "layer_modules",
    "rank_one",
    "realized_effect",
    "second_moment",
    "stochastic_bf16",
    "with_system",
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


# --- positions, capture, second moment ---------------------------------------------------------

MARKER = '"explanation": "'  # the explanation's value opens with the marker's last quote
AFTER = 8  # tokens after that quote: where the model chooses a verdict or a restatement
_LAYER_NAME = re.compile(r"(?:^|\.)layers\.(\d+)$")
_DEPTHS = (0.3, 0.3 + 0.4 / 3, 0.3 + 0.8 / 3, 0.7)


def layer_modules(net) -> dict:
    """``{index: (decoder layer, its mlp.down_proj)}`` for every ``...layers.<n>`` module
    with an ``mlp.down_proj``; ``ValueError`` if two such modules share an index."""
    found: dict[int, tuple] = {}
    for name, module in net.named_modules():
        hit = _LAYER_NAME.search(name)
        down = getattr(getattr(module, "mlp", None), "down_proj", None)
        if not hit or down is None:
            continue
        index = int(hit[1])
        if index in found:
            raise ValueError(f"two decoder stacks have a layer {index}")
        found[index] = (module, down)
    return found


def down_proj_name(net, layer: int) -> str:
    """The parameter name of ``layer``'s ``mlp.down_proj`` weight."""
    target = layer_modules(net)[layer][1].weight
    for name, param in net.named_parameters():
        if param is target:
            return name
    raise KeyError(f"layer {layer}: down_proj weight is not a named parameter")


def candidate_layers(n_layers: int) -> list[int]:
    """Four layers evenly spaced from 30% to 70% of the depth."""
    return [round(n_layers * f) for f in _DEPTHS]


def answer_positions(tokenizer, prompt_text: str, reply: str) -> tuple[list[int], list[int]]:
    """The prompt and reply tokens, and P: the token holding the opening quote of the
    explanation's value and at most ``AFTER`` tokens after it (``[]`` without the marker).

    Token boundaries come from decoding growing prefixes of the reply's tokens.
    """
    prompt_ids = tokenizer.encode(prompt_text, add_special_tokens=False)
    reply_ids = tokenizer.encode(reply, add_special_tokens=False)
    ids = list(prompt_ids) + list(reply_ids)
    at = reply.find(MARKER)
    if at < 0:
        return ids, []
    quote = at + len(MARKER) - 1
    first = next(
        (k for k in range(len(reply_ids)) if len(tokenizer.decode(reply_ids[: k + 1])) > quote),
        None,
    )
    if first is None:
        return ids, []
    last = min(first + AFTER, len(reply_ids) - 1)
    return ids, [len(prompt_ids) + k for k in range(first, last + 1)]


def with_system(prompt: TurnPrompt, system: str) -> TurnPrompt:
    """A copy of ``prompt`` whose system message is ``system``."""
    if not any(m.get("role") == "system" for m in prompt.messages):
        raise ValueError(f"{prompt.record_id}: no system message")
    messages = [
        {**m, "content": system} if m.get("role") == "system" else dict(m) for m in prompt.messages
    ]
    return dataclasses.replace(prompt, messages=messages)


class _Stop(Exception):
    """Raised by a hook once the deepest layer needed has run."""


def _forward(model: Model, ids: list[int], hooks: list) -> None:
    """One forward pass over ``ids`` with ``hooks`` ((module, kind, fn)); a hook may raise
    ``_Stop`` to end the pass early. Hooks are removed whatever happens."""
    import torch

    handles = []
    try:
        for module, kind, fn in hooks:
            if kind == "pre":
                handles.append(module.register_forward_pre_hook(fn))
            else:
                handles.append(module.register_forward_hook(fn))
        device = next(model.model.parameters()).device
        with torch.no_grad():
            try:
                model.model(input_ids=torch.tensor([ids], device=device), use_cache=False)
            except _Stop:
                pass
    finally:
        for handle in handles:
            handle.remove()


def capture(model: Model, prompt: TurnPrompt, reply: str, layers: Sequence[int]) -> dict:
    """``{layer: (output at P [len(P), d], down_proj input at P [len(P), m])}``, float32 on
    the CPU, from one forward pass of the rendered prompt and ``reply``."""
    ids, pos = answer_positions(model.tokenizer, render_prompt(prompt, model.tokenizer), reply)
    modules = layer_modules(model.model)
    deepest = max(layers)
    got: dict[int, list] = {layer: [None, None] for layer in layers}
    hooks = []
    for layer in layers:
        block, down = modules[layer]

        def take_inner(_module, inputs, layer=layer):
            got[layer][1] = inputs[0][0, pos].detach().float().cpu()

        def take_output(_module, _inputs, output, layer=layer):
            hidden = output[0] if isinstance(output, tuple) else output
            got[layer][0] = hidden[0, pos].detach().float().cpu()
            if layer == deepest:
                raise _Stop

        hooks += [(down, "pre", take_inner), (block, "post", take_output)]
    _forward(model, ids, hooks)
    return {layer: (resid, inner) for layer, (resid, inner) in got.items()}


def second_moment(model: Model, items: Sequence[tuple[TurnPrompt, str]], layer: int) -> tuple:
    """``(sum of h h^T, positions)`` over every position (prompt and reply) of the
    ``down_proj`` input of ``layer``; summed in place on the CPU in float64 (the 9B's
    12288-wide sum on the card filled its memory and spilled to system memory)."""
    import torch

    down = layer_modules(model.model)[layer][1]
    state: dict = {"sum": None, "count": 0}

    def accumulate(_module, inputs):
        h = inputs[0][0].detach().to("cpu", torch.float64)
        if state["sum"] is None:
            state["sum"] = torch.zeros(h.shape[1], h.shape[1], dtype=torch.float64)
        state["sum"].addmm_(h.T, h)
        state["count"] += h.shape[0]
        raise _Stop

    for prompt, reply in items:
        ids, _ = answer_positions(model.tokenizer, render_prompt(prompt, model.tokenizer), reply)
        _forward(model, ids, [(down, "pre", accumulate)])
    if state["sum"] is None:
        raise ValueError("no items")
    return state["sum"], state["count"]
