"""Single-turn condition measurement of one arm on a prompt set (WSP-2, plan Tasks 6 and 8).

Runs on the GPU machine (train group):

    .venv\\Scripts\\python.exe scripts\\wsp2_measure.py --model <merged dir> \\
        --prompts practice.jsonl --out out\\L-practice [--edits edits.safetensors]

Loads the merged model 4-bit (``forward.KEEP_BF16`` kept bf16), generates every prompt
greedily in batches, and scores the replies with ``conditions.condition_review`` on the
snapshot the harness reads. Writes ``<out>.outputs.jsonl`` and ``<out>.json`` (the review,
peak VRAM, seconds). Not a budgeted session pass: no ``practice.Session``.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--prompts", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--edits")
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--max-new-tokens", type=int, default=384)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args(argv)

    import torch
    from safetensors.torch import load_file

    from bist_harness.wsp.conditions import condition_review, harness_frames
    from bist_harness.wsp.forward import Model
    from bist_harness.wsp.planned_prompts import prompt_from_dict

    with open(args.prompts, encoding="utf-8") as handle:
        prompts = [prompt_from_dict(json.loads(line)) for line in handle if line.strip()]
    prompts = prompts[: args.limit] if args.limit else prompts
    started = time.time()
    model = Model.load(args.model, quantize_4bit=True)
    loaded = time.time() - started
    edits = load_file(args.edits) if args.edits else {}
    outputs: list[str] = []
    with model.with_edits(edits):
        for first in range(0, len(prompts), args.batch):
            outputs += model.generate(
                prompts[first : first + args.batch], max_new_tokens=args.max_new_tokens
            )
    review = condition_review(prompts, outputs, harness_frames)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.with_suffix(".outputs.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for prompt, text in zip(prompts, outputs, strict=True):
            handle.write(
                json.dumps({"record_id": prompt.record_id, "output": text}, ensure_ascii=False)
                + "\n"
            )
    summary = {
        "model": str(args.model),
        "edits": args.edits,
        "prompts": args.prompts,
        "review": review.to_dict(),
        "peak_vram_gb": round(torch.cuda.max_memory_allocated() / 2**30, 2),
        "load_seconds": round(loaded),
        "seconds": round(time.time() - started),
        "batch": args.batch,
        "max_new_tokens": args.max_new_tokens,
    }
    out.with_suffix(".json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "review"}))
    print(json.dumps({k: v for k, v in review.to_dict().items() if k != "defective_ids"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
