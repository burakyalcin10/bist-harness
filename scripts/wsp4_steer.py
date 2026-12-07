"""WSP-4 proxy steps on the GPU machine (plan 2026-12-06-wsp4, Task 4).

Runs with the train group on the merged bf16 model, loaded 4-bit (``forward.KEEP_BF16``
keeps ``mlp.down_proj`` editable):

    .venv\\Scripts\\python.exe scripts\\wsp4_steer.py <step> --model <merged dir> --work <dir> ...

Steps, in order (each writes ``<work>/<step>.json`` with its seconds and peak VRAM):

- ``base --turns T --tools P``: the greedy reply to every explanation turn of ``T``
  (``wsp4_turns.py build``) and to the H/N/T/U tool turns of ``P`` (WSP-2's
  ``practice.jsonl``) -> ``base.jsonl`` (config ``L``); resumes where it stopped.
- ``fit --turns T --tools P [--layers auto|n ...] [--ridge r]``: per layer, u and k from the
  set 1-2 judgement turns (A rules against the base prompt, both forced with the base
  reply), C from the set 1-2 other explanation turns and the H/N tool turns ->
  ``fit-L<l>.pt``; the gate's selectivity on set 3-4 -> ``fit-L<l>.json``.
- ``tune --turns T [--alphas 1 2 4 8]``: every (layer, alpha) edit on the set 3-4 judgement
  turns -> ``tune.jsonl`` (``{"config", "record_id", "reply", "rounding"}``).
- ``guard --tools P --configs L<l>-a<alpha> ...``: the edited replies to the T/U tool turns
  against ``base.jsonl`` -> ``guard.json`` (changed calls per config).
- ``save --config L<l>-a<alpha> --checkpoint <merged dir>``: ``arms/W.safetensors``,
  ``arms/R.safetensors`` (``random_control(seed=1)``) and ``arms/arms.json``.

Not a budgeted editor session (no ``practice.Session``): the edit is computed, not searched.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from bist_harness.wsp import steer
from bist_harness.wsp.edits import check_edit, edit_stats, random_control
from bist_harness.wsp.forward import Model, render_prompt
from bist_harness.wsp.planned_prompts import prompt_from_dict
from bist_harness.wsp.practice import TurnPrompt
from bist_harness.wsp.score import call_key, reply_calls

TOOL_SETS = {"H": 1, "N": 2, "T": 3, "U": 4}  # practice.jsonl record ids start with the set
MAX_NEW_TOKENS = 384
CONTROL_SEED = 1
_CONFIG = re.compile(r"^L(\d+)-a([0-9.]+)$")


def config_name(layer: int, alpha: float) -> str:
    return f"L{layer}-a{alpha:g}"


def parse_config(name: str) -> tuple[int, float]:
    found = _CONFIG.match(name)
    if not found:
        raise ValueError(f"not a config name: {name}")
    return int(found[1]), float(found[2])


def fit_layer(
    model: Model,
    judgement: Sequence[tuple[TurnPrompt, str]],
    reference: Sequence[tuple[TurnPrompt, str]],
    layer: int,
    ridge: float,
) -> dict:
    """u, k and the gated key of ``layer``; turns whose reply has no explanation marker are
    skipped. ``ValueError`` when no judgement turn is left."""
    import torch

    shifts, inners, skipped = [], [], 0
    for prompt, reply in judgement:
        base_resid, base_inner = steer.capture(model, prompt, reply, [layer])[layer]
        if not len(base_resid):
            skipped += 1
            continue
        ruled = steer.with_system(prompt, prompt.reference["system_A"])
        a_resid, _ = steer.capture(model, ruled, reply, [layer])[layer]
        shifts.append(a_resid - base_resid)
        inners.append(base_inner)
    if not shifts:
        raise ValueError(f"layer {layer}: no judgement turn has an explanation marker")
    u = torch.cat(shifts).mean(0)
    k = torch.cat(inners).mean(0)
    moment, count = steer.second_moment(model, reference, layer)
    return {
        "u": u,
        "k": k,
        "key": steer.gated_key(k, moment, count, ridge),
        "turns": len(shifts),
        "skipped": skipped,
        "positions": sum(len(s) for s in shifts),
        "reference_positions": count,
        "ridge": ridge,
    }


def _gates(model: Model, prompt: TurnPrompt, reply: str, layer: int, key, answer: bool):
    """|key . h| at the answer positions (``answer``) or at every position; None when the
    answer positions are empty."""
    import torch

    ids, pos = steer.answer_positions(
        model.tokenizer, render_prompt(prompt, model.tokenizer), reply
    )
    if answer and not pos:
        return None
    down = steer.layer_modules(model.model)[layer][1]
    got = {}

    def take(_module, inputs):
        h = inputs[0][0].detach().to(torch.float64)
        if answer:
            h = h[pos]
        got["gates"] = (h @ key.to(h.device, torch.float64)).abs().cpu()
        raise steer._Stop

    steer._forward(model, ids, [(down, "pre", take)])
    return got["gates"]


def selectivity(
    model: Model,
    key,
    layer: int,
    groups: dict[str, list[tuple[TurnPrompt, str]]],
    judgement_groups: set[str],
) -> dict[str, float]:
    """Mean |key . h| per group: at the answer positions in a judgement group, at every
    position elsewhere."""
    import torch

    result = {}
    for name, items in groups.items():
        values = [
            g
            for prompt, reply in items
            if (g := _gates(model, prompt, reply, layer, key, name in judgement_groups)) is not None
        ]
        result[name] = float(torch.cat(values).mean()) if values else float("nan")
    return result


def changed_calls(prompt: TurnPrompt, base: str, edited: str) -> bool:
    """Whether the two replies make different calls, as the harness tells calls apart."""

    def keys(text: str) -> Counter:
        return Counter(call_key(c.name, c.arguments) for c in reply_calls(prompt, text))

    return keys(base) != keys(edited)


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save_arms(model: Model, config: dict, fit: dict, checkpoint_dir: Path, out_dir: Path) -> dict:
    """Write W (the edit as the weights will hold it), R (its random control) and
    ``arms.json``; ``KeyError`` when the edited tensor is not in the checkpoint,
    ``ValueError`` (``check_edit``) for an arm the rules forbid, before anything is written."""
    from safetensors.torch import save_file

    name = steer.down_proj_name(model.model, config["layer"])
    index = json.loads(
        (Path(checkpoint_dir) / "model.safetensors.index.json").read_text(encoding="utf-8")
    )
    if name not in index.get("weight_map", {}):
        raise KeyError(f"{name} is not in the checkpoint's weight_map")
    weight = dict(model.model.named_parameters())[name].detach().cpu()
    new, rounding = steer.build_edit(
        weight, fit["u"], fit["k"], fit["key"], config["alpha"], seed=0
    )
    control = random_control({name: new}, {name: weight}, seed=CONTROL_SEED)[name]
    for tensor in (new, control):
        check_edit(name, weight, tensor)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {"name": name, "config": config, "rounding": rounding}
    for arm, tensor in (("W", new), ("R", control)):
        path = out_dir / f"{arm}.safetensors"
        save_file({name: tensor.contiguous()}, str(path))
        report[arm] = {
            "stats": edit_stats({name: tensor}, {name: weight}),
            "sha256": _sha256(path),
        }
    (out_dir / "arms.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


# --- the CLI -----------------------------------------------------------------------------------


def _read_jsonl(path: Path) -> list[dict]:
    if not Path(path).exists():
        return []
    return [
        json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line
    ]


def _turns(path: Path) -> list[TurnPrompt]:
    return [prompt_from_dict(row) for row in _read_jsonl(path)]


def _tools(path: Path, sets: set[int]) -> list[TurnPrompt]:
    return [
        p
        for p in (prompt_from_dict(row) for row in _read_jsonl(path))
        if p.kind == "tool" and TOOL_SETS.get(p.record_id[:1]) in sets
    ]


def _replies(work: Path, name: str = "base.jsonl") -> dict[str, str]:
    return {row["record_id"]: row["reply"] for row in _read_jsonl(work / name)}


def _paired(prompts: Sequence[TurnPrompt], replies: dict[str, str]) -> list[tuple]:
    return [(p, replies[p.record_id]) for p in prompts if p.record_id in replies]


def _append(path: Path, row: dict) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def _explanations(turns: Sequence[TurnPrompt], sets: set[int], judgement: bool) -> list:
    return [
        t
        for t in turns
        if t.reference["set"] in sets and bool(t.reference["judgement"]) == judgement
    ]


def _edit_for(model: Model, work: Path, name: str):
    import torch

    layer, alpha = parse_config(name)
    fit = torch.load(work / f"fit-L{layer}.pt", weights_only=True)
    pname = steer.down_proj_name(model.model, layer)
    weight = dict(model.model.named_parameters())[pname].detach().cpu()
    new, rounding = steer.build_edit(weight, fit["u"], fit["k"], fit["key"], alpha, seed=0)
    return {pname: new}, rounding


def _base(model: Model, args) -> dict:
    out = args.work / "base.jsonl"
    done = set(_replies(args.work))
    prompts = _turns(args.turns) + _tools(args.tools, set(TOOL_SETS.values()))
    for prompt in prompts:
        if prompt.record_id in done:
            continue
        reply = model.generate([prompt], max_new_tokens=MAX_NEW_TOKENS)[0]
        _append(out, {"config": "L", "record_id": prompt.record_id, "reply": reply})
    return {
        "prompts": len(prompts),
        "new": len(prompts) - len(done & {p.record_id for p in prompts}),
    }


def _fit(model: Model, args) -> dict:
    import torch

    turns, replies = _turns(args.turns), _replies(args.work)
    judgement = _paired(_explanations(turns, {1, 2}, True), replies)
    reference = _paired(_explanations(turns, {1, 2}, False), replies) + _paired(
        _tools(args.tools, {1, 2}), replies
    )
    groups = {
        "judgement_3_4": _paired(_explanations(turns, {3, 4}, True), replies),
        "explanation_3_4": _paired(_explanations(turns, {3, 4}, False), replies),
        "tools_3_4": _paired(_tools(args.tools, {3, 4}), replies),
    }
    n_layers = len(steer.layer_modules(model.model))
    layers = (
        steer.candidate_layers(n_layers)
        if args.layers == ["auto"]
        else [int(x) for x in args.layers]
    )
    summary = {"layers": layers, "n_layers": n_layers}
    for layer in layers:
        fit = fit_layer(model, judgement, reference, layer, args.ridge)
        torch.save(fit, args.work / f"fit-L{layer}.pt")
        report = {
            k: fit[k] for k in ("turns", "skipped", "positions", "reference_positions", "ridge")
        }
        report["u_norm"] = float(fit["u"].norm())
        report["selectivity"] = selectivity(model, fit["key"], layer, groups, {"judgement_3_4"})
        (args.work / f"fit-L{layer}.json").write_text(
            json.dumps(report, indent=2), encoding="utf-8"
        )
        summary[f"L{layer}"] = report
    return summary


def _tune(model: Model, args) -> dict:
    out = args.work / "tune.jsonl"
    done = {(r["config"], r["record_id"]) for r in _read_jsonl(out)}
    prompts = _explanations(_turns(args.turns), {3, 4}, True)
    summary = {}
    for fit_path in sorted(args.work.glob("fit-L*.pt")):
        layer = int(fit_path.stem.split("L")[1])
        for alpha in args.alphas:
            name = config_name(layer, alpha)
            try:
                edits, rounding = _edit_for(model, args.work, name)
            except ValueError as error:
                summary[name] = {"error": str(error)}
                continue
            summary[name] = rounding
            with model.with_edits(edits):
                for prompt in prompts:
                    if (name, prompt.record_id) in done:
                        continue
                    reply = model.generate([prompt], max_new_tokens=MAX_NEW_TOKENS)[0]
                    _append(
                        out,
                        {
                            "config": name,
                            "record_id": prompt.record_id,
                            "reply": reply,
                            "rounding": rounding["rounding"],
                        },
                    )
    return summary


def _guard(model: Model, args) -> dict:
    prompts = _tools(args.tools, {3, 4})
    base = _replies(args.work)
    result = {}
    for name in args.configs:
        edits, _ = _edit_for(model, args.work, name)
        changed = []
        with model.with_edits(edits):
            for prompt in prompts:
                edited = model.generate([prompt], max_new_tokens=MAX_NEW_TOKENS)[0]
                if changed_calls(prompt, base[prompt.record_id], edited):
                    changed.append(prompt.record_id)
        result[name] = {"changed": len(changed), "of": len(prompts), "changed_ids": changed}
    (args.work / "guard.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def _save(model: Model, args) -> dict:
    import torch

    layer, alpha = parse_config(args.config)
    fit = torch.load(args.work / f"fit-L{layer}.pt", weights_only=True)
    return save_arms(
        model, {"layer": layer, "alpha": alpha}, fit, args.checkpoint, args.work / "arms"
    )


STEPS = {"base": _base, "fit": _fit, "tune": _tune, "guard": _guard, "save": _save}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=sorted(STEPS))
    parser.add_argument("--model", required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--turns", type=Path)
    parser.add_argument("--tools", type=Path)
    parser.add_argument("--layers", nargs="+", default=["auto"])
    parser.add_argument("--ridge", type=float, default=steer.RIDGE)
    parser.add_argument("--alphas", nargs="+", type=float, default=[1.0, 2.0, 4.0, 8.0])
    parser.add_argument("--configs", nargs="+", default=[])
    parser.add_argument("--config")
    parser.add_argument("--checkpoint", type=Path)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    import torch

    args.work.mkdir(parents=True, exist_ok=True)
    started = time.time()
    model = Model.load(args.model, quantize_4bit=True)
    if torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()
    result = STEPS[args.step](model, args)
    report = {
        "step": args.step,
        "seconds": round(time.time() - started, 1),
        "peak_vram_gb": (
            round(torch.cuda.max_memory_allocated() / 2**30, 2)
            if torch.cuda.is_available()
            else None
        ),
        "result": result,
    }
    (args.work / f"{args.step}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("step", "seconds", "peak_vram_gb")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
