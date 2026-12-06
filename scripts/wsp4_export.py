"""Export one WSP-4 arm to Ollama (plan 2026-12-06-wsp4, Task 5; WSP-2 runbook step 7).

Runs on the GPU machine with the train group:

    .venv\\Scripts\\python.exe scripts\\wsp4_export.py --merged <merged dir> \\
        [--edits arms\\W.safetensors] --work <dir> --name bist-r16-e2wsp4 \\
        --llama-cpp <llama.cpp dir> --llama-quantize <llama-quantize.exe>

The edited tensors are written into a copy of the merged checkpoint (``apply_edits``; no
edits: the merged model itself, the L* arm), converted to an f16 GGUF, quantized to Q4_K_M
with ``ffn_down`` at q8_0 (``EDIT_TENSOR_TYPES``) and registered with the delivered
model's template and a 4096-token context. The checkpoint copy and the f16 GGUF are
removed once the model is registered (each is ~18 GB); the Q4_K_M file stays.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from bist_harness.finetune import export as ex

TEMPLATE_FROM = "bist-r16-e2"
NUM_CTX = 4096
QUANT = "Q4_K_M"


def export_arm(
    merged: Path,
    edits: Path | None,
    work: Path,
    name: str,
    *,
    llama_cpp: Path,
    llama_quantize: Path,
) -> dict:
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    source, applied = Path(merged), None
    if edits is not None:
        source = work / "merged"
        applied = ex.apply_edits(Path(merged), Path(edits), source)
    f16 = ex.convert_to_gguf(source, work / "model-f16.gguf", llama_cpp=Path(llama_cpp))
    gguf = ex.quantize_gguf(
        f16,
        work / f"{name}.gguf",
        QUANT,
        llama_quantize=Path(llama_quantize),
        tensor_types=ex.EDIT_TENSOR_TYPES,
    )
    modelfile = ex.register_gguf(gguf, name=name, template_from=TEMPLATE_FROM, num_ctx=NUM_CTX)
    Path(f16).unlink(missing_ok=True)
    if edits is not None:
        shutil.rmtree(source, ignore_errors=True)
    return {"name": name, "gguf": str(gguf), "modelfile": str(modelfile), "applied": applied}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--merged", type=Path, required=True)
    parser.add_argument("--edits", type=Path)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--llama-cpp", type=Path, required=True)
    parser.add_argument("--llama-quantize", type=Path, required=True)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    report = export_arm(
        args.merged,
        args.edits,
        args.work,
        args.name,
        llama_cpp=args.llama_cpp,
        llama_quantize=args.llama_quantize,
    )
    (Path(args.work) / "export.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
