"""Task 12 (EC-057): evaluate the weight-space programming (WSP) arms, stage by stage.

Arms (docs/wsp-preregistration.md): B0 the base model, L the fine-tuned model, W trial n
(L plus the editor's ``edits.safetensors``), R trial n (L plus a random edit of the same
tensors, count and norm: ``random_control(seed=n)``), N (no weight change), P (L plus a
system-prompt addendum from ``advice.md``). Targets: ``defect`` (wrong_argument, the sector
argument) and ``capability`` (ticker from a company name).

Four stages; each writes into ``<work>/<target>/<arm>/`` and can be re-run alone:

    materialise  merged L weights + edits -> arm weights -> GGUF q8_0 -> local Ollama
    single-turn  sealed (or practice) single-turn prompts, transformers bf16
    harness      dev60, experiment D, --repeats (default 2; capability 1, K-111), local Ollama
    table        docs/results/<date>-wsp-experiment.md and the 9B rule

    uv run --group train python scripts/wsp_evaluate.py materialise --target defect --arm w1 \
        --merged runs/wsp/merged-r16 --edits runs/wsp/defect-w1/out/edits.safetensors \
        --llama-cpp tools/llama.cpp --num-ctx 16384

The harness stage talks to the local Ollama only (``--base-url``, default
``http://127.0.0.1:11434``; any other address is refused). Nothing here reads the sealed
files until a stage is run with their paths.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path
from urllib.parse import urlparse

from _tables import acceptance, pct

from bist_harness.bakeoff.run import endpoint_label
from bist_harness.eval import questions as question_set
from bist_harness.eval.metrics import (
    MODEL_TOOL_STATES,
    outcome_matches,
    scoring_scenario,
    summarize_experiment,
)
from bist_harness.eval.run_eval import _server_call_tool, load_question_set, run_eval
from bist_harness.finetune import export
from bist_harness.finetune.record import read_jsonl
from bist_harness.harness.intent import _intent_from_payload
from bist_harness.universe import normalize_ticker
from bist_harness.wsp import edits as wsp_edits
from bist_harness.wsp import score
from bist_harness.wsp.practice import KINDS, TurnPrompt, turn_prompts

TARGETS = ("defect", "capability")
TARGET_KINDS = {"defect": ("tool",), "capability": ("intent",)}
MODEL_B0 = "bist-0p8b-base"
MODEL_L = "bist-0p8b-r16"
DEFAULT_BASE_URL = "http://127.0.0.1:11434"
DEFAULT_WORK = Path("runs/wsp")
SECTOR_STATE = "RUN_SECTOR_RELATIVE_ANALYSIS"
TARGET_SCENARIO = "SECTOR_LAGGARD"  # the scenario whose route runs SECTOR_STATE
INTENT_MISMATCH = "INTENT_MISMATCH"
MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"
PRACTICE_LIMIT = 256  # the pre-registered practice set: turn_prompts(val.jsonl, limit=256)
CHUNK = 16  # prompts per generate call (sized for the 4 GB laptop GPU)
QUANT = "q8_0"
MIN_FREE_GB = 5  # the pipeline refuses to start with less free disk
RULE_TRIALS = 3
RULE_RECORDS = 4  # W must beat L and R by this many records (mean of three trials)
RULE_MATCH_DROP = 2  # outcome match may be this many records below L
EPS = 1e-9
ARM_ORDER = ("B0", "L", "W", "R", "N", "P")
_ARM = re.compile(r"^(b0|l|[wrnp][1-9]\d*)$", re.IGNORECASE)


# --- arms and names ---------------------------------------------------------------------------
def parse_arm(text: str) -> tuple[str, int]:
    """``'w2'`` -> ``('W', 2)``; ``'l'`` -> ``('L', 0)``; ``'b0'`` -> ``('B0', 0)``."""
    if not _ARM.match(text or ""):
        raise ValueError(f"unknown arm {text!r}: use b0, l, w<n>, r<n>, n<n> or p<n> (n >= 1)")
    text = text.upper()
    return (text, 0) if text in ("B0", "L") else (text[0], int(text[1:]))


def arm_label(arm: str, n: int) -> str:
    return arm if arm in ("B0", "L") else f"{arm}{n}"


def arm_model(target: str, arm: str, n: int, *, no_edit: bool = False) -> str:
    """The Ollama model an arm runs on. N and P keep L's weights; a W trial without an
    edit is L."""
    if arm == "B0":
        return MODEL_B0
    if arm in ("L", "N", "P") or no_edit:
        return MODEL_L
    return f"bist-0p8b-{target}-{arm.lower()}{n}"


def arm_dir(work: Path, target: str, arm: str, n: int) -> Path:
    return Path(work) / target / arm_label(arm, n).lower()


def local_base_url(url: str) -> str:
    """The URL without a trailing slash; ``ValueError`` unless it is this machine's Ollama."""
    parsed = urlparse(url or "")
    if parsed.scheme not in ("http", "https") or parsed.hostname not in (
        "127.0.0.1",
        "localhost",
        "::1",
    ):
        raise ValueError("the base URL must be local (127.0.0.1 or localhost)")
    return url.rstrip("/")


# --- the 9B rule ------------------------------------------------------------------------------
def nine_b_rule(
    *,
    w_defects: list,
    l_defects: float | None,
    r_defects: list,
    w_match: list,
    l_match: float | None,
) -> dict:
    """The pre-registered 9B transfer rule, as written in docs/wsp-preregistration.md.

    Both conditions together, on the sealed harness set (dev60, D, 2 repeats = 120 records):
    1. the mean defect records of the three W trials is at least 4 below L's and at least 4
       below the mean of the three R trials;
    2. the mean outcome-match records of the W trials is not more than 2 below L's.

    A list holds one count per trial (``None`` for a trial that did not run). ``transfer`` is
    True, False, or None when the rule cannot be decided (fewer than three trials, a missing
    trial or a missing L number).
    """
    result = {
        "transfer": None,
        "reason": "",
        "mean_w": None,
        "mean_r": None,
        "vs_l": None,
        "vs_r": None,
        "match_drop": None,
    }
    lists = {"W": w_defects, "R": r_defects, "W outcome match": w_match}
    if any(len(v) < RULE_TRIALS for v in lists.values()):
        result["reason"] = "three W and three R trials are needed"
        return result
    if any(x is None for v in lists.values() for x in v) or l_defects is None or l_match is None:
        result["reason"] = "a trial or the L numbers are missing"
        return result
    mean = lambda v: sum(v) / len(v)  # noqa: E731
    result["mean_w"], result["mean_r"] = mean(w_defects), mean(r_defects)
    result["vs_l"] = l_defects - result["mean_w"]
    result["vs_r"] = result["mean_r"] - result["mean_w"]
    result["match_drop"] = l_match - mean(w_match)
    result["transfer"] = bool(
        result["vs_l"] >= RULE_RECORDS - EPS
        and result["vs_r"] >= RULE_RECORDS - EPS
        and result["match_drop"] <= RULE_MATCH_DROP + EPS
    )
    return result


# --- the P arm: a system-prompt addendum ----------------------------------------------------------
def with_addendum(messages: list[dict], addendum: str | None) -> list[dict]:
    """A copy of ``messages`` whose system message ends with ``addendum`` (one is added when
    there is none)."""
    if not addendum:
        return messages
    out = [dict(m) for m in messages]
    for m in out:
        if m.get("role") == "system":
            m["content"] = f"{m['content']}\n\n{addendum}"
            return out
    return [{"role": "system", "content": addendum}, *out]


class AddendumClient:
    """Passes every chat to ``inner`` with the addendum appended to the system message."""

    def __init__(self, inner, addendum: str):
        self._inner = inner
        self._addendum = addendum

    def chat(self, messages, tools=None, **kwargs):
        return self._inner.chat(with_addendum(messages, self._addendum), tools, **kwargs)

    def __getattr__(self, name):
        return getattr(self._inner, name)


# --- sealed / practice single turn ------------------------------------------------------------
def prompts_for(
    path: Path,
    target: str,
    *,
    limit: int | None = None,
    all_kinds: bool = False,
    focus: bool = False,
):
    """Turn prompts of ``path`` for ``target``: its kinds only, or (``all_kinds``) all three
    kinds as the pre-registered practice set draws them (``limit`` then applies to all).

    ``focus``: only the target eligible prompts (``is_focus_prompt``), all of them; ``limit``
    and ``all_kinds`` do not apply."""
    records = read_jsonl(Path(path))
    if focus:
        every = turn_prompts(records, kinds=TARGET_KINDS[target], limit=len(records))
        return [p for p in every if is_focus_prompt(p, target)]
    kinds = KINDS if all_kinds else TARGET_KINDS[target]
    return turn_prompts(records, kinds=kinds, limit=limit or len(records))


def _rate(found: score.DefectRate) -> dict:
    return {
        "count": found.count,
        "eligible": found.eligible,
        "rate": None if found.rate != found.rate else found.rate,  # NaN -> None
    }


def _question(prompt: TurnPrompt) -> str:
    users = [m["content"] for m in prompt.messages if m.get("role") == "user"]
    return users[-1] if users else ""


def _ticker(output) -> str | None:
    intent = _intent_from_payload(score._text(output))
    if intent is None or not intent.ticker:
        return None
    return normalize_ticker(intent.ticker)


def _ratio(hits: int, n: int) -> dict:
    return {"hits": hits, "n": n, "rate": hits / n if n else None}


def names_ticker_by_code(prompt: TurnPrompt, wanted: str) -> bool:
    """The question writes the ticker ``wanted`` as a word (not only a company name)."""
    return bool(re.search(rf"\b{re.escape(wanted)}\b", _question(prompt), re.IGNORECASE))


def is_focus_prompt(prompt: TurnPrompt, target: str) -> bool:
    """The target eligible prompts: defect, a tool turn in the sector state; capability, an
    intent turn whose ticker the question gives by company name only."""
    if target == "defect":
        return prompt.kind == "tool" and prompt.reference.get("state") == SECTOR_STATE
    if prompt.kind != "intent":
        return False
    wanted = _ticker(prompt.reference["target"])
    return wanted is not None and not names_ticker_by_code(prompt, wanted)


def ticker_accuracy(prompts, outputs) -> dict:
    """Ticker accuracy of intent turns, all and split by how the question names the stock:
    by its code (the code is a word of the question) or by its company name."""
    both, code, name = [0, 0], [0, 0], [0, 0]
    for prompt, output in zip(prompts, outputs, strict=True):
        wanted = _ticker(prompt.reference["target"])
        if wanted is None:
            continue
        hit = _ticker(output) == wanted
        by_code = names_ticker_by_code(prompt, wanted)
        for bucket in (both, code if by_code else name):
            bucket[0] += hit
            bucket[1] += 1
    return {
        "ticker": _ratio(*both),
        "ticker_by_code": _ratio(*code),
        "ticker_company_name": _ratio(*name),
    }


def score_outputs(prompts, outputs, target: str) -> dict:
    """The target's rates for ``outputs`` of ``prompts`` (already filtered to the target)."""
    scores = [score.score_turn(p, o) for p, o in zip(prompts, outputs, strict=True)]
    result = {
        "target": target,
        "turns": len(prompts),
        "score": sum(scores) / len(scores) if scores else None,
    }
    if target == "defect":
        result["defects"] = {
            name: _rate(score.defect_rate(prompts, outputs, name)) for name in score.DEFECTS
        }
        result["wrong_argument"] = result["defects"]["wrong_argument"]
        sector = [
            (p, o)
            for p, o in zip(prompts, outputs, strict=True)
            if p.reference.get("state") == SECTOR_STATE
        ]
        result["wrong_argument_sector"] = _rate(
            score.defect_rate([p for p, _ in sector], [o for _, o in sector], "wrong_argument")
        )
    else:
        result.update(ticker_accuracy(prompts, outputs))
        result["defects"] = {
            "ticker_merge": _rate(score.defect_rate(prompts, outputs, "ticker_merge"))
        }
    return result


def evaluate_single_turn(
    model,
    prompts: list[TurnPrompt],
    target: str,
    *,
    addendum: str | None = None,
    chunk: int = CHUNK,
    max_new_tokens: int = 512,
) -> dict:
    """Generate (greedy, in chunks) for the prompts of the target's kinds and score them.

    ``model`` has ``generate(prompts, max_new_tokens=)``, as ``wsp.forward.Model`` does.
    ``addendum`` (the P arm) is appended to each prompt's system message; the prompts given
    are not changed. The result has an ``outputs`` list for the audit file.
    """
    chosen = [p for p in prompts if p.kind in TARGET_KINDS[target]]
    sent = [
        dataclasses.replace(p, messages=with_addendum(p.messages, addendum)) if addendum else p
        for p in chosen
    ]
    outputs: list[str] = []
    for start in range(0, len(sent), chunk):
        outputs += model.generate(sent[start : start + chunk], max_new_tokens=max_new_tokens)
    result = score_outputs(chosen, outputs, target)
    result["outputs"] = [
        {"record_id": p.record_id, "output": o} for p, o in zip(chosen, outputs, strict=True)
    ]
    return result


# --- sealed harness ---------------------------------------------------------------------------
def _rejected_as_mismatch(record: dict) -> bool:
    for call in record.get("tool_calls") or []:
        error = (
            (call.get("output") or {}).get("error")
            if isinstance(call.get("output"), dict)
            else None
        )
        if call.get("source") == "model" and not call.get("allowed") and error:
            if error.get("code") == INTENT_MISMATCH:
                return True
    return False


def defect_records(records: list[dict]) -> int:
    """Records with at least one model call rejected as INTENT_MISMATCH (the pre-registered
    harness defect); a record counts once however many of its calls were rejected."""
    return sum(1 for r in records if _rejected_as_mismatch(r))


def _group(records: list[dict]) -> dict:
    accepted, n = acceptance(records)
    return {
        "records": len(records),
        "outcome_match": {"hits": sum(outcome_matches(r) for r in records), "n": len(records)},
        "acceptance": {"accepted": accepted, "n": n},
    }


REJECTION_CODES = (INTENT_MISMATCH, "MALFORMED_CALL", "INVALID_CALL", "TOOL_NOT_ALLOWED")


def _rejected_with(record: dict, code: str) -> bool:
    for call in record.get("tool_calls") or []:
        output = call.get("output")
        error = output.get("error") if isinstance(output, dict) else None
        if call.get("source") == "model" and not call.get("allowed") and error:
            if error.get("code") == code:
                return True
    return False


def _tool_state_detail(record: dict, key: str) -> int:
    """The sum of ``key`` over the trail entries of the states where the model calls tools."""
    total = 0
    for entry in record.get("trail") or []:
        if entry.get("state") in MODEL_TOOL_STATES:
            value = (entry.get("detail") or {}).get(key)
            total += int(value) if isinstance(value, int | bool) else 0
    return total


def failure_modes(records: list[dict]) -> dict:
    """Counter-evidence for the defect number: what else went wrong. Records with a model
    call rejected per code, with a text reply in a tool state, and with a fallback there.
    A W edit that turns each INTENT_MISMATCH into a malformed call or a text reply lowers
    the pre-registered count but is not a fix."""
    return {
        "rejected_records": {
            code: sum(1 for r in records if _rejected_with(r, code)) for code in REJECTION_CODES
        },
        "text_reply_records": sum(1 for r in records if _tool_state_detail(r, "text_replies")),
        "fallback_records": sum(1 for r in records if _tool_state_detail(r, "fallback")),
    }


def harness_metrics(records: list[dict], *, target_scenario: str | None = TARGET_SCENARIO) -> dict:
    """Experiment D metrics of one arm: defect records, outcome match, explanation
    acceptance, the same for the scenarios other than the target's (none when the target is
    not bound to a scenario: ``target_scenario=None``), failure modes, and raw ticker accuracy."""
    rs = [r for r in records if r["experiment"] == "D"]
    others = (
        [] if target_scenario is None else [r for r in rs if scoring_scenario(r) != target_scenario]
    )
    out = {"defect_records": defect_records(rs), **_group(rs), "failure_modes": failure_modes(rs)}
    out["other_scenarios"] = _group(others) if others else None
    out["ticker_accuracy_raw"] = summarize_experiment(rs)["ticker_accuracy_raw"] if rs else None
    if others:
        out["other_scenarios"]["ticker_accuracy_raw"] = summarize_experiment(others)[
            "ticker_accuracy_raw"
        ]
    return out


def run_harness(
    model: str,
    *,
    questions_file: Path,
    out_dir: Path,
    today: str,
    base_url: str = DEFAULT_BASE_URL,
    repeats: int = 2,
    addendum: str | None = None,
    timeout: float = 600.0,
    target_scenario: str | None = TARGET_SCENARIO,
) -> dict:
    """Run dev60 under experiment D against the local Ollama and return its metrics.

    ``base_url`` must be this machine's Ollama; the address is never written to the results
    (only the harness's own endpoint label).
    """
    from bist_harness.llm.client import OllamaClient

    url = local_base_url(base_url)
    questions = load_question_set(Path(questions_file))
    client = OllamaClient(url, model, timeout_s=timeout, api="ollama")
    if addendum:
        client = AddendumClient(client, addendum)
    run_eval(
        questions,
        client,
        experiments=["D"],
        call_tool=_server_call_tool,
        today=today,
        repeats=repeats,
        out_dir=Path(out_dir),
        endpoint=endpoint_label(url),
        question_set_sha256=question_set.file_sha256(Path(questions_file)),
    )
    lines = (Path(out_dir) / "records.jsonl").read_text(encoding="utf-8").splitlines()
    return harness_metrics(
        [json.loads(line) for line in lines if line.strip()], target_scenario=target_scenario
    )


# --- arm weights ------------------------------------------------------------------------------
def read_checkpoint(folder: Path, names=None) -> dict:
    """The tensors of a checkpoint folder (every ``*.safetensors`` file), all or ``names``."""
    from safetensors import safe_open

    wanted = None if names is None else set(names)
    found = {}
    for path in sorted(Path(folder).glob("*.safetensors")):
        with safe_open(str(path), framework="pt") as handle:
            for key in handle.keys():  # noqa: SIM118 (safe_open's keys() is a method)
                if wanted is None or key in wanted:
                    found[key] = handle.get_tensor(key)
    return found


def _write_checkpoint(merged: Path, out: Path, replacements: dict) -> None:
    from safetensors.torch import load_file, save_file

    out.mkdir(parents=True, exist_ok=True)
    for path in sorted(Path(merged).iterdir()):
        if path.is_dir():
            continue
        if path.suffix == ".safetensors":
            tensors = load_file(str(path))
            for name in tensors.keys() & replacements.keys():
                tensors[name] = replacements[name].to(tensors[name].dtype).contiguous()
            save_file(tensors, str(out / path.name), metadata={"format": "pt"})
        else:
            shutil.copy2(path, out / path.name)


def build_arm_weights(
    merged_dir: Path, out_dir: Path, arm: str, n: int, edits_path: Path | None
) -> dict:
    """Write the weights of a W or R arm to ``out_dir``: ``merged_dir`` with the edit's
    tensors replaced (W) or with the random control of the same edit (R, seed ``n``).

    No edit (no file, or an empty one) is a no-edit trial: nothing is written and the arm
    is L. Every edited tensor is checked (``check_edit``); a tensor the checkpoint lacks is
    a ``KeyError``. Returns ``{"no_edit", "edit_stats", "tensors"}``.
    """
    from safetensors.torch import load_file

    if arm not in ("W", "R"):
        raise ValueError(f"only W and R change weights, not {arm}")
    edits = {}
    if edits_path is not None and Path(edits_path).is_file():
        edits = load_file(str(edits_path))
    if not edits:
        return {"no_edit": True, "edit_stats": None, "tensors": []}
    base = read_checkpoint(merged_dir, edits)
    missing = sorted(set(edits) - set(base))
    if missing:
        raise KeyError(f"not in the checkpoint: {', '.join(missing)}")
    edits = {name: edits[name].to(base[name].dtype) for name in edits}
    for name in edits:
        wsp_edits.check_edit(name, base[name], edits[name])
    changed = edits if arm == "W" else wsp_edits.random_control(edits, base, seed=n)
    if arm == "R":
        for name in changed:
            wsp_edits.check_edit(name, base[name], changed[name])
    _write_checkpoint(Path(merged_dir), Path(out_dir), changed)
    return {
        "no_edit": False,
        "edit_stats": wsp_edits.edit_stats(changed, base),
        "tensors": sorted(changed),
    }


def file_sha256(path: Path | None) -> str | None:
    """SHA-256 of a file's bytes, None for no file."""
    if path is None or not Path(path).is_file():
        return None
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def folder_fingerprint(folder: Path) -> str:
    """A cheap identity of a checkpoint folder: its file names and sizes."""
    rows = sorted(f"{p.name}:{p.stat().st_size}" for p in Path(folder).iterdir() if p.is_file())
    return hashlib.sha256("\n".join(rows).encode()).hexdigest()


def ollama_models() -> set[str]:
    """The names of the models in the local Ollama (``:latest`` dropped)."""
    names = set()
    for line in export._run(["ollama", "list"]).splitlines()[1:]:
        if line.split():
            names.add(line.split()[0].removesuffix(":latest"))
    return names


def ollama_rm(name: str) -> None:
    export._run(["ollama", "rm", name])


def check_disk(path: Path, *, minimum_gb: float = MIN_FREE_GB, usage=shutil.disk_usage) -> float:
    """Print the free space of the drive holding ``path``; ``RuntimeError`` below the minimum."""
    probe = Path(path).resolve()
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    free = usage(probe)[2] / 1024**3
    print(f"[wsp] disk free: {free:.1f} GB at {probe}", flush=True)
    if free < minimum_gb:
        raise RuntimeError(
            f"only {free:.1f} GB free on the work drive; at least {minimum_gb:g} GB are needed "
            "(one arm's weights and GGUF). Free some space and run again."
        )
    return free


def arm_inputs(
    target: str,
    arm_text: str,
    *,
    merged_dir: Path,
    template_from: str,
    num_ctx: int,
    edits_path: Path | None = None,
    advice_path: Path | None = None,
) -> dict:
    """Everything the arm depends on; a result is valid only for the same inputs."""
    arm, n = parse_arm(arm_text)
    return {
        "arm": arm_label(arm, n),
        "target": target,
        "trial": n,
        "edits_sha256": file_sha256(edits_path),
        "advice_sha256": file_sha256(advice_path),
        "base": folder_fingerprint(merged_dir),
        "template_from": template_from,
        "num_ctx": num_ctx,
        "quant": QUANT,
    }


def inputs_hash(inputs: dict) -> str:
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()


def purge_outputs(folder: Path) -> None:
    """Delete an arm results: single-turn files, harness.json and the eval-* folders."""
    for path in Path(folder).glob("single-turn-*"):
        path.unlink()
    (Path(folder) / "harness.json").unlink(missing_ok=True)
    for run in Path(folder).glob("eval-*"):
        shutil.rmtree(run, ignore_errors=True)


def materialise(
    target: str,
    arm_text: str,
    *,
    merged_dir: Path,
    work: Path,
    llama_cpp: Path,
    llama_quantize: Path | None,
    template_from: str,
    num_ctx: int,
    edits_path: Path | None = None,
    advice_path: Path | None = None,
    drop_weights: bool = False,
    force: bool = False,
    require_model: bool = True,
) -> dict:
    """Prepare one arm: weights -> GGUF q8_0 -> local Ollama (W and R with an edit), or just
    note which model it runs on (B0, L, N, P, a W/R without an edit). Writes ``arm.json``.

    The GGUF and Ollama steps are ``finetune.export``'s own (``convert_to_gguf``,
    ``quantize_gguf``, ``register_gguf``). Disk: the f16 GGUF is deleted whether the
    quantiser fails or succeeds, the q8_0 GGUF as soon as ``ollama create`` succeeded (the
    blob lives in the Ollama store). The arm's ``weights/`` folder stays (the single-turn
    stage loads it) unless ``drop_weights``.

    Resumable: an ``arm.json`` whose ``inputs`` (arm, edit and advice hashes, base folder,
    export settings) equal this call's, and whose Ollama model exists (when the arm has
    one and ``require_model``), is returned as it is with ``skipped`` set, unless ``force``.
    When the inputs differ (or with ``force``) the arm old results (single-turn files,
    harness.json, eval folders) are deleted; a removed model with the same inputs is rebuilt
    and its results are kept.
    """
    arm, n = parse_arm(arm_text)
    folder = arm_dir(work, target, arm, n)
    inputs = arm_inputs(
        target,
        arm_text,
        merged_dir=merged_dir,
        template_from=template_from,
        num_ctx=num_ctx,
        edits_path=edits_path,
        advice_path=advice_path,
    )
    digest = inputs_hash(inputs)
    saved = _read_json(folder / "arm.json")
    same_inputs = bool(saved) and saved.get("inputs_hash") == digest
    if same_inputs and not force:
        if not (require_model and saved.get("quant")) or saved["model"] in ollama_models():
            return {**saved, "skipped": True}
    # Results belong to the inputs, not to the Ollama model: a model removed by --rm-model
    # is rebuilt with its results kept; other inputs (or --force) are never reused.
    if force or not same_inputs:
        purge_outputs(folder)
    folder.mkdir(parents=True, exist_ok=True)
    info = {
        "arm": arm_label(arm, n),
        "target": target,
        "inputs": inputs,
        "inputs_hash": digest,
        "no_edit": False,
        "edit_stats": None,
        "addendum": None,
        "quant": None,
        "weights": None,
    }
    if arm in ("W", "R"):
        built = build_arm_weights(merged_dir, folder / "weights", arm, n, edits_path)
        info.update(no_edit=built["no_edit"], edit_stats=built["edit_stats"])
        if not built["no_edit"]:
            name = arm_model(target, arm, n)
            f16 = folder / "model-f16.gguf"
            gguf = folder / f"model-{QUANT}.gguf"
            try:
                export.convert_to_gguf(folder / "weights", f16, llama_cpp=Path(llama_cpp))
                export.quantize_gguf(f16, gguf, QUANT, llama_quantize=llama_quantize)
            finally:
                f16.unlink(missing_ok=True)
            export.register_gguf(gguf, name=name, template_from=template_from, num_ctx=num_ctx)
            gguf.unlink(missing_ok=True)
            info.update(quant=QUANT, weights=str(folder / "weights"))
            if drop_weights:
                shutil.rmtree(folder / "weights", ignore_errors=True)
                info["weights"] = None
    if arm == "P":
        if advice_path is None:
            raise ValueError("the P arm needs --advice (the editor's advice.md)")
        info["addendum"] = Path(advice_path).read_text(encoding="utf-8").strip()
    info["model"] = arm_model(target, arm, n, no_edit=info["no_edit"])
    _write_json(folder / "arm.json", info)
    return info


# --- files ------------------------------------------------------------------------------------
def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2, default=str)
        handle.write("\n")


def _read_json(path: Path):
    path = Path(path)
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def load_arm(work: Path, target: str, arm_text: str) -> dict:
    """``arm.json`` of an arm, or the defaults of an arm that has none (B0, L)."""
    arm, n = parse_arm(arm_text)
    saved = _read_json(arm_dir(work, target, arm, n) / "arm.json")
    return saved or {
        "arm": arm_label(arm, n),
        "model": arm_model(target, arm, n),
        "addendum": None,
        "no_edit": False,
        "edit_stats": None,
    }


# --- the table --------------------------------------------------------------------------------
def _num(value: int) -> str:
    return f"{value:,}".replace(",", " ")


def _frac(d, a: str = "hits") -> str:
    return "—" if not d else pct(d[a], d["n"])


def _rate_cell(d) -> str:
    return "—" if not d else pct(d["count"], d["eligible"])


def _trial_key(label: str) -> tuple[int, int]:
    arm, n = parse_arm(label)
    return ARM_ORDER.index(arm), n


def _collect(root: Path, target: str) -> dict[str, dict]:
    found = {}
    folder = Path(root) / target
    for sub in sorted(p for p in folder.iterdir() if p.is_dir()) if folder.is_dir() else []:
        try:
            parse_arm(sub.name)
        except ValueError:
            continue
        found[sub.name] = {
            "arm": _read_json(sub / "arm.json") or {},
            "practice": _read_json(sub / "single-turn-practice.json"),
            "sealed": _read_json(sub / "single-turn-sealed.json"),
            "harness": _read_json(sub / "harness.json"),
        }
    return dict(sorted(found.items(), key=lambda kv: _trial_key(kv[0])))


def _token_entry(tokens: dict | None, target: str, label: str) -> dict | None:
    """The session entry of ``tokens.json`` (keys like ``defect-W1``, any case)."""
    wanted = f"{target}-{label}".lower()
    for key, entry in (tokens or {}).items():
        if key.lower() == wanted and isinstance(entry, dict):
            return entry
    return None


def _tokens_cell(tokens: dict | None, target: str, label: str) -> str:
    entry = _token_entry(tokens, target, label)
    if not entry or not isinstance(entry.get("tokens"), int | float):
        return "—"
    parts = [f"{_num(int(entry['tokens']))} tokens"]
    if isinstance(entry.get("tool_uses"), int | float):
        parts.append(f"{int(entry['tool_uses'])} tool uses")
    if isinstance(entry.get("duration_s"), int | float):
        parts.append(f"{round(entry['duration_s'] / 60)} min")
    return ", ".join(parts)


def _stats_cell(stats: dict | None, no_edit: bool) -> str:
    if no_edit:
        return "no-edit"
    if not stats:
        return "—"
    layers = stats.get("layers") or []
    span = f"{layers[0]}–{layers[-1]}" if layers else "—"
    return (
        f"{_num(stats['changed'])} changed, {stats['tensors']} tensors, layers {span}, "
        f"norm {stats['relative_frobenius']:.4g}"
    )


def _single_other(s: dict | None) -> str:
    """Counter-evidence beside wrong_argument: replies that stop parsing and calls missed."""
    if not s:
        return "—"
    defects = s.get("defects") or {}
    parts = []
    for name in ("unparsed", "missing_call"):
        found = defects.get(name)
        parts.append(f"{name} {found['count']} / {found['eligible']}" if found else f"{name} —")
    score_value = s.get("score")
    parts.append("score —" if score_value is None else f"score {score_value:.2f}")
    return "; ".join(parts)


def _harness_other(harness: dict | None) -> str:
    """Counter-evidence beside the INTENT_MISMATCH count: other rejections, text, fallbacks."""
    modes = (harness or {}).get("failure_modes")
    if not modes:
        return "—"
    rejected = modes.get("rejected_records") or {}
    parts = [f"{code} {rejected[code]}" for code in REJECTION_CODES[1:] if code in rejected]
    parts.append(f"text replies {modes.get('text_reply_records', 0)}")
    parts.append(f"fallback {modes.get('fallback_records', 0)}")
    return "; ".join(parts)


def _target_cells(target: str, d: dict) -> list[str]:
    practice, sealed, harness = d["practice"], d["sealed"], d["harness"]
    if target == "defect":

        def single(s):
            if not s:
                return "—"
            sector = _rate_cell(s["wrong_argument_sector"])
            return f"{_rate_cell(s['wrong_argument'])}; sector {sector}"

        mismatch = "—" if not harness else pct(harness["defect_records"], harness["records"])
        return [
            single(practice),
            single(sealed),
            mismatch,
            _single_other(practice),
            _single_other(sealed),
            _harness_other(harness),
        ]

    def ticker(s):
        if not s:
            return "—"
        return f"{_frac(s['ticker'])}; names {_frac(s['ticker_company_name'])}"

    raw = (
        "—"
        if not harness or harness.get("ticker_accuracy_raw") is None
        else (f"{harness['ticker_accuracy_raw']:.3f}")
    )
    return [ticker(practice), ticker(sealed), raw]


def _modes(arms: dict, which: str) -> set[bool]:
    """Which prompts a single-turn column used: ``{True}`` focus, ``{False}`` the full set."""
    return {bool(d[which].get("focus", False)) for d in arms.values() if d[which]}


def _single_head(base: str, focus_text: str, arms: dict, which: str) -> str:
    """A single-turn column head that says what its prompts were."""
    modes = _modes(arms, which)
    if modes == {True}:
        return focus_text
    if modes == {False}:
        return f"{base} [full set]"
    return f"{base} [mixed focus and full]" if modes else base


def _target_section(root: Path, target: str, tokens: dict | None) -> tuple[list[str], dict]:
    arms = _collect(root, target)
    if target == "defect":
        heads = [
            _single_head(
                "Practice wrong_argument (all tool turns; sector turns)",
                "Practice wrong_argument (sector tool turns, focus)",
                arms,
                "practice",
            ),
            _single_head(
                "Sealed single-turn wrong_argument (all; sector)",
                "Sealed single-turn wrong_argument (sector tool turns, focus)",
                arms,
                "sealed",
            ),
            "Sealed harness: records with a call rejected as INTENT_MISMATCH",
            "Practice counter-evidence: unparsed; missing_call; turn score",
            "Sealed counter-evidence: unparsed; missing_call; turn score",
            "Sealed harness counter-evidence: records with other rejections, text replies, "
            "fallbacks",
        ]
        title = "Defect target: wrong_argument (the sector argument)"
    else:
        heads = [
            _single_head(
                "Practice ticker accuracy (all; company-name questions)",
                "Practice ticker accuracy (company-name intent turns, focus)",
                arms,
                "practice",
            ),
            _single_head(
                "Sealed single-turn ticker accuracy (all; company-name questions)",
                "Sealed single-turn ticker accuracy (company-name intent turns, focus)",
                arms,
                "sealed",
            ),
            "Sealed harness: ticker accuracy raw",
        ]
        title = "Capability target: ticker from a company name"
    lines = [
        f"## {title}",
        "",
        "| Arm | " + " | ".join(heads) + " | Outcome match | Explanation acceptance | "
        "Other scenarios: outcome match; acceptance | edit_stats | Tokens |",
        "| --- |" + " --- |" * (len(heads) + 5),
    ]
    for label, d in arms.items():
        harness = d["harness"]
        other = (harness or {}).get("other_scenarios")
        other_cell = (
            "—"
            if not other
            else (
                f"{_frac(other['outcome_match'])}; "
                f"{pct(other['acceptance']['accepted'], other['acceptance']['n'])}"
            )
        )
        match = "—" if not harness else _frac(harness["outcome_match"])
        accept = (
            "—"
            if not harness
            else pct(harness["acceptance"]["accepted"], harness["acceptance"]["n"])
        )
        mark = " (no-edit)" if d["arm"].get("no_edit") else ""
        lines.append(
            f"| {label.upper()}{mark} | "
            + " | ".join(_target_cells(target, d))
            + f" | {match} | {accept} | {other_cell} | "
            + f"{_stats_cell(d['arm'].get('edit_stats'), bool(d['arm'].get('no_edit')))} | "
            + f"{_tokens_cell(tokens, target, label)} |"
        )
    # a session without an arm folder (N1: evaluated as L, K-111) still shows its cost
    folders = {label.lower() for label in arms}
    for key in sorted(tokens or {}, key=str.lower):
        label = key.lower().removeprefix(f"{target}-")
        if not key.lower().startswith(f"{target}-") or label in folders:
            continue
        dashes = " — |" * (len(heads) + 4)
        lines.append(
            f"| {label.upper()} (session only, not evaluated: taken as L) |{dashes} "
            f"{_tokens_cell(tokens, target, label)} |"
        )
    return lines, arms


def _basis(arms: dict) -> str:
    """The sealed harness set of these arms: records per arm and repeats, from ``harness.json``
    (the capability target runs 1 repeat under K-111, the defect target 2)."""
    found = set()
    for d in arms.values():
        harness = d["harness"] or {}
        repeats = (harness.get("key") or {}).get("repeats")
        records = harness.get("expected", harness.get("records"))
        if repeats and records:
            found.add((records, repeats))
    if not found:
        found = {(120, 2)}
    return "; ".join(
        f"{records} per arm (dev60, experiment D, {repeats} repeat{'s' if repeats != 1 else ''})"
        for records, repeats in sorted(found)
    )


def _rule_lines(arms: dict) -> list[str]:
    def count(label: str, no_edit_fallback: bool = False):
        d = arms.get(label)
        if d and d["harness"]:
            return d["harness"]["defect_records"], d["harness"]["outcome_match"]["hits"]
        if d and no_edit_fallback and d["arm"].get("no_edit") and arms.get("l", {}).get("harness"):
            h = arms["l"]["harness"]  # a no-edit trial runs on L: its numbers are L's
            return h["defect_records"], h["outcome_match"]["hits"]
        return None, None

    w = [count(f"w{k}", True) for k in range(1, RULE_TRIALS + 1)]
    r = [count(f"r{k}", True) for k in range(1, RULE_TRIALS + 1)]
    l_defects, l_match = count("l")
    verdict = nine_b_rule(
        w_defects=[x[0] for x in w],
        l_defects=l_defects,
        r_defects=[x[0] for x in r],
        w_match=[x[1] for x in w],
        l_match=l_match,
    )
    answer = {True: "yes", False: "no", None: "not decided"}[verdict["transfer"]]
    lines = [
        "",
        "### 9B transfer rule (pre-registered)",
        "",
        f"Both conditions together, on the sealed harness set ({_basis(arms)}): the mean "
        "defect records of the three W trials is at least 4 below L's and below the mean of "
        "R's; the mean outcome-match records of W is not more than 2 below L's.",
        "",
    ]
    if verdict["transfer"] is None:
        lines.append(f"Transfer: {answer} ({verdict['reason']}).")
    else:
        lines += [
            f"- mean W {verdict['mean_w']:.2f}, L {l_defects}, mean R {verdict['mean_r']:.2f}",
            f"- W better than L by {verdict['vs_l']:.2f} records, than R by "
            f"{verdict['vs_r']:.2f} (needs {RULE_RECORDS} each)",
            f"- outcome match of W below L by {verdict['match_drop']:.2f} records "
            f"(allowed {RULE_MATCH_DROP})",
            "",
            f"Transfer: {answer}.",
        ]
    lines += [
        "",
        "Reading note: the rule above counts only INTENT_MISMATCH records. A W win that comes "
        "with more malformed calls, text replies or fallbacks (the counter-evidence columns), "
        "or with a higher unparsed rate or a lower turn score in the single-turn columns, is "
        "not a fix: the edit broke the calls instead of repairing the sector argument.",
    ]
    return lines


def _header_basis(root: Path) -> str:
    per_target = {t: _basis(_collect(root, t)) for t in TARGETS if _collect(root, t)}
    if len(set(per_target.values())) <= 1:
        return next(iter(per_target.values()), _basis({}))
    return "; ".join(f"{t} target: {text}" for t, text in per_target.items())


def write_table(
    root: Path, out: Path, *, tokens_path: Path | None = None, date: str | None = None
) -> str:
    """Write the results Markdown to ``out`` from the arm folders under ``root``."""
    tokens = _read_json(tokens_path) if tokens_path else None
    stamp = date or datetime.date.today().isoformat()
    lines = [
        f"# WSP experiment results ({stamp})",
        "",
        "CSE-481 Engineering Economics, educational use only, not investment advice. Design and "
        "rules: `docs/wsp-preregistration.md`. Rates are `count / eligible (share)`; the sealed "
        f"harness column counts records, {_header_basis(Path(root))}.",
        "",
    ]
    all_arms: dict[str, dict] = {}
    for target in TARGETS:
        section, arms = _target_section(Path(root), target, tokens)
        all_arms[target] = arms
        if not arms:
            continue
        lines += section + [""]
        w_trials = [d for k, d in arms.items() if k.startswith("w")]
        if w_trials:
            idle = sum(1 for d in w_trials if d["arm"].get("no_edit"))
            lines.append(f"Trials without an edit (no-edit): {idle} of {len(w_trials)} W trials.")
        if target == "defect":
            lines += _rule_lines(arms)
        else:
            lines += ["", "No 9B transfer is made for the capability target (pre-registration)."]
        lines.append("")
    if not any(all_arms.values()):
        lines += ["No arm results found.", ""]
    text = "\n".join(lines).rstrip("\n") + "\n"
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    with Path(out).open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return text


# --- stages as functions (the commands and the pipeline call these) ---------------------
def single_turn_key(
    set_name: str, data: Path, limit: int | None, chunk: int, focus: bool = False
) -> dict:
    """What a single-turn result depends on besides the arm: the data file (hashed now, only
    when it exists), the effective prompt limit (none in focus mode), the chunk size and
    the focus mode."""
    effective = limit or (PRACTICE_LIMIT if set_name == "practice" else None)
    effective = None if focus else effective
    return {
        "set": set_name,
        "focus": focus,
        "data_sha256": file_sha256(Path(data)),
        "limit": effective,
        "chunk": chunk,
    }


def harness_key(questions_file: Path, repeats: int) -> dict:
    """What a harness run depends on besides the arm: the question file (hashed now, only
    when it exists), the repeats and the experiment."""
    return {
        "questions_sha256": file_sha256(Path(questions_file)),
        "repeats": repeats,
        "experiment": "D",
    }


def key_matches(stored, current: dict) -> bool:
    """Equal keys; a missing (legacy) key or an unhashed file never matches."""
    return (
        isinstance(stored, dict)
        and stored == current
        and all(v is not None for k, v in current.items() if k.endswith("_sha256"))
    )


def single_turn_stage(
    target: str,
    arm_text: str,
    *,
    work: Path,
    data: Path,
    set_name: str,
    model_dir: Path | None = None,
    limit: int | None = None,
    chunk: int = CHUNK,
    focus: bool = False,
) -> dict:
    """Single-turn rates of one arm on one set; writes ``single-turn-<set>.json`` (and the
    outputs) into the arm folder. ``focus``: only the target eligible prompts, no limit."""
    from bist_harness.wsp.forward import Model

    arm, n = parse_arm(arm_text)
    info = load_arm(work, target, arm_text)
    folder = arm_dir(work, target, arm, n)
    model_dir = model_dir or folder / "weights"
    practice = set_name == "practice"
    prompts = prompts_for(
        data,
        target,
        limit=limit or (PRACTICE_LIMIT if practice else None),
        all_kinds=practice,
        focus=focus,
    )
    model = Model.load(model_dir)
    result = evaluate_single_turn(
        model, prompts, target, addendum=info.get("addendum"), chunk=chunk
    )
    del model
    outputs = result.pop("outputs")
    result.update(
        arm=info["arm"],
        set=set_name,
        model=info["model"],
        inputs_hash=info.get("inputs_hash"),
        focus=focus,
        key=single_turn_key(set_name, data, limit, chunk, focus),
    )
    _write_json(folder / f"single-turn-{set_name}.json", result)
    with (folder / f"single-turn-{set_name}.outputs.jsonl").open(
        "w", encoding="utf-8", newline="\n"
    ) as handle:
        for row in outputs:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(
        f"[wsp] {info['arm']} {set_name}: {result['turns']} turns, score {result['score']}",
        flush=True,
    )
    return result


def _run_records(run: Path) -> list[dict]:
    lines = (run / "records.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def _marker_ok(run: Path, model: str, digest: str | None, key: dict) -> bool:
    marker = _read_json(run / "marker.json")
    return (
        bool(marker)
        and marker.get("model") == model
        and marker.get("inputs_hash") == digest
        and key_matches(marker.get("key"), key)
    )


def _d_records(run: Path) -> int | None:
    """Experiment-D records of a run, or ``None`` when one of them is a failure (outcome
    ``MODEL_UNAVAILABLE`` or an ``error``): such a run never counts as complete."""
    records = [r for r in _run_records(run) if r.get("experiment") == "D"]
    if any(r.get("outcome") == MODEL_UNAVAILABLE or r.get("error") for r in records):
        return None
    return len(records)


def newest_complete_run(
    folder: Path, expected: int, *, model: str, inputs_hash: str | None, key: dict
) -> Path | None:
    """The newest ``eval-*`` folder of this model and inputs (its ``marker.json``) that holds
    exactly ``expected`` experiment-D records, none of them MODEL_UNAVAILABLE or an error; folders
    of other models or inputs, without a marker, or with another count are ignored."""
    runs = sorted(
        p
        for p in Path(folder).glob("eval-*")
        if (p / "records.jsonl").is_file() and _marker_ok(p, model, inputs_hash, key)
    )
    if not runs:
        return None
    return runs[-1] if _d_records(runs[-1]) == expected else None


def harness_valid(folder: Path, *, model: str, inputs_hash: str | None, key: dict) -> bool:
    """``harness.json`` was made for this model and inputs and its eval folder is complete."""
    saved = _read_json(Path(folder) / "harness.json")
    if not saved or saved.get("model") != model or saved.get("inputs_hash") != inputs_hash:
        return False
    if not key_matches(saved.get("key"), key):
        return False
    run = Path(folder) / str(saved.get("run"))
    if not (run / "records.jsonl").is_file() or not _marker_ok(run, model, inputs_hash, key):
        return False
    return _d_records(run) == saved.get("expected", saved.get("records"))


def _code_version() -> str | None:
    """The short commit this script runs from (recorded beside each result), or None."""
    import subprocess

    try:
        done = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            cwd=Path(__file__).resolve().parent,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() or None if done.returncode == 0 else None


def harness_stage(
    target: str,
    arm_text: str,
    *,
    work: Path,
    questions_file: Path,
    today: str,
    base_url: str = DEFAULT_BASE_URL,
    repeats: int = 2,
    timeout: float = 600.0,
    force: bool = False,
) -> dict:
    """Harness metrics of one arm; writes ``harness.json``. An arm whose newest ``eval-*``
    folder already has every record (questions x repeats) is not run again unless ``force``."""
    arm, n = parse_arm(arm_text)
    info = load_arm(work, target, arm_text)
    folder = arm_dir(work, target, arm, n)
    expected = len(load_question_set(Path(questions_file))) * repeats
    digest = info.get("inputs_hash")
    key = harness_key(questions_file, repeats)
    scope = TARGET_SCENARIO if target == "defect" else None  # capability is not scenario-bound
    run = (
        None
        if force
        else newest_complete_run(folder, expected, model=info["model"], inputs_hash=digest, key=key)
    )
    if run is not None:
        print(f"[wsp] {info['arm']} harness: complete in {run.name}, skipped", flush=True)
        metrics = harness_metrics(_run_records(run), target_scenario=scope)
    else:
        stamp = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%S%fZ")
        run = folder / f"eval-{stamp}"
        run.mkdir(parents=True, exist_ok=True)
        _write_json(
            run / "marker.json", {"model": info["model"], "inputs_hash": digest, "key": key}
        )
        metrics = run_harness(
            info["model"],
            questions_file=questions_file,
            out_dir=run,
            today=today,
            base_url=base_url,
            repeats=repeats,
            addendum=info.get("addendum"),
            timeout=timeout,
            target_scenario=scope,
        )
    metrics.update(
        arm=info["arm"],
        model=info["model"],
        inputs_hash=digest,
        run=run.name,
        expected=expected,
        key=key,
        today=today,
        code=_code_version(),
    )
    _write_json(folder / "harness.json", metrics)
    print(
        f"[wsp] {info['arm']} harness: {metrics['defect_records']} / {metrics['records']} "
        "records with an INTENT_MISMATCH call",
        flush=True,
    )
    return metrics


def run_pipeline(
    target: str,
    arm_text: str,
    *,
    merged_dir: Path,
    work: Path,
    llama_cpp: Path,
    llama_quantize: Path | None,
    template_from: str,
    num_ctx: int,
    practice_data: Path,
    sealed_data: Path,
    questions_file: Path,
    edits_path: Path | None = None,
    advice_path: Path | None = None,
    model_dir: Path | None = None,
    base_url: str = DEFAULT_BASE_URL,
    repeats: int = 2,
    today: str | None = None,
    timeout: float = 600.0,
    rm_model: bool = False,
    force: bool = False,
    min_free_gb: float = MIN_FREE_GB,
    chunk: int = CHUNK,
    limit: int | None = None,
    focus: bool = False,
) -> dict:
    """One arm start to finish, cleaning up behind itself so one arm is on disk at a time:
    materialise -> single-turn (practice, sealed) -> delete the arm weights/ -> harness
    -> with ``rm_model``, ``ollama rm`` the arm model once its harness records are complete.

    Every stage whose result is already on disk is skipped (``force`` redoes all). The
    weights of a W/R arm are rebuilt (no export) when a single-turn set is missing but an
    earlier run deleted them. ``model_dir`` is the checkpoint the single-turn stage loads
    for arms without their own weights (B0; default: ``merged_dir``).
    """
    check_disk(work, minimum_gb=min_free_gb)
    arm, n = parse_arm(arm_text)
    folder = arm_dir(work, target, arm, n)
    sets = {"practice": practice_data, "sealed": sealed_data}
    digest = inputs_hash(
        arm_inputs(
            target,
            arm_text,
            merged_dir=merged_dir,
            template_from=template_from,
            num_ctx=num_ctx,
            edits_path=edits_path,
            advice_path=advice_path,
        )
    )
    info = load_arm(work, target, arm_text)
    # a result counts only when it carries this arm inputs hash and model name
    current = not force and info.get("inputs_hash") == digest

    def set_limit(name: str) -> int | None:
        return limit if name == "practice" else None

    def single_valid(name: str) -> bool:
        saved = _read_json(folder / f"single-turn-{name}.json")
        wanted = single_turn_key(name, sets[name], set_limit(name), chunk, focus)
        return bool(
            current
            and saved
            and saved.get("inputs_hash") == digest
            and saved.get("model") == info["model"]
            and key_matches(saved.get("key"), wanted)
        )

    todo = [name for name in sets if not single_valid(name)]
    key = harness_key(questions_file, repeats)
    harness_todo = not (
        current and harness_valid(folder, model=info["model"], inputs_hash=digest, key=key)
    )
    if todo or harness_todo:
        info = materialise(
            target,
            arm_text,
            merged_dir=merged_dir,
            work=work,
            llama_cpp=llama_cpp,
            llama_quantize=llama_quantize,
            template_from=template_from,
            num_ctx=num_ctx,
            edits_path=edits_path,
            advice_path=advice_path,
            force=force,
            require_model=harness_todo,
        )
    own_weights = arm in ("W", "R") and not info["no_edit"]
    if todo:
        if own_weights:
            source = folder / "weights"
            if not source.is_dir():
                build_arm_weights(merged_dir, source, arm, n, edits_path)
        elif arm == "B0" and model_dir is None:
            raise ValueError("the B0 arm needs --model-dir (the merged base checkpoint)")
        else:
            source = model_dir or merged_dir
        for name in todo:
            single_turn_stage(
                target,
                arm_text,
                work=work,
                data=sets[name],
                set_name=name,
                model_dir=source,
                limit=set_limit(name),
                chunk=chunk,
                focus=focus,
            )
    if own_weights:
        shutil.rmtree(folder / "weights", ignore_errors=True)
    result = None
    if harness_todo:
        result = harness_stage(
            target,
            arm_text,
            work=work,
            questions_file=questions_file,
            base_url=base_url,
            repeats=repeats,
            today=today or datetime.date.today().isoformat(),
            timeout=timeout,
            force=force,
        )
    complete = harness_valid(folder, model=info["model"], inputs_hash=digest, key=key)
    if rm_model and own_weights and complete and info["model"] in ollama_models():
        ollama_rm(info["model"])
        print(f"[wsp] {info['arm']}: removed {info['model']} from Ollama", flush=True)
    return result or _read_json(folder / "harness.json") or {}


# --- command line -----------------------------------------------------------------------------
def _cmd_materialise(args) -> int:
    if args.num_ctx is None:
        print("[wsp] --num-ctx is needed (the num_ctx of L's export.json)", file=sys.stderr)
        return 2
    check_disk(args.work, minimum_gb=args.min_free_gb)
    info = materialise(
        args.target,
        args.arm,
        merged_dir=args.merged,
        work=args.work,
        llama_cpp=args.llama_cpp,
        llama_quantize=args.llama_quantize or export.default_quantizer(),
        template_from=args.template_from,
        num_ctx=args.num_ctx,
        edits_path=args.edits,
        advice_path=args.advice,
        drop_weights=args.drop_weights,
        force=args.force,
    )
    print(
        f"[wsp] {info['arm']}: model {info['model']}"
        + (" (no edit)" if info["no_edit"] else "")
        + (" (unchanged inputs, skipped)" if info.get("skipped") else ""),
        flush=True,
    )
    return 0


def _cmd_single_turn(args) -> int:
    single_turn_stage(
        args.target,
        args.arm,
        work=args.work,
        data=args.data,
        set_name=args.set,
        model_dir=args.model_dir,
        limit=args.limit,
        chunk=args.chunk,
        focus=args.focus,
    )
    return 0


def _cmd_harness(args) -> int:
    harness_stage(
        args.target,
        args.arm,
        work=args.work,
        questions_file=args.questions_file,
        base_url=args.base_url,
        repeats=args.repeats,
        today=args.today,
        timeout=args.timeout,
        force=args.force,
    )
    return 0


def _cmd_pipeline(args) -> int:
    if args.num_ctx is None:
        print("[wsp] --num-ctx is needed (the num_ctx of L's export.json)", file=sys.stderr)
        return 2
    run_pipeline(
        args.target,
        args.arm,
        merged_dir=args.merged,
        work=args.work,
        llama_cpp=args.llama_cpp,
        llama_quantize=args.llama_quantize or export.default_quantizer(),
        template_from=args.template_from,
        num_ctx=args.num_ctx,
        practice_data=args.practice_data,
        sealed_data=args.sealed_data,
        questions_file=args.questions_file,
        edits_path=args.edits,
        advice_path=args.advice,
        model_dir=args.model_dir,
        base_url=args.base_url,
        repeats=args.repeats,
        today=args.today,
        timeout=args.timeout,
        rm_model=args.rm_model,
        force=args.force,
        min_free_gb=args.min_free_gb,
        chunk=args.chunk,
        limit=args.limit,
        focus=args.focus,
    )
    return 0


def _cmd_table(args) -> int:
    stamp = args.date or datetime.date.today().isoformat()
    out = args.out or Path("docs/results") / f"{stamp}-wsp-experiment.md"
    write_table(args.work, out, tokens_path=args.tokens, date=stamp)
    print(f"[wsp] written to {out}", flush=True)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="evaluate the WSP arms (EC-057), stage by stage")
    sub = parser.add_subparsers(dest="stage", required=True)

    def common(p, *, need_target=True):
        p.add_argument("--work", type=Path, default=DEFAULT_WORK)
        if need_target:
            p.add_argument("--target", choices=TARGETS, required=True)
            p.add_argument("--arm", required=True, help="b0, l, w1, r1, n1, p1, ...")

    m = sub.add_parser("materialise", help="weights -> GGUF q8_0 -> local Ollama")
    common(m)
    m.add_argument("--merged", type=Path, required=True, help="the merged L checkpoint folder")
    m.add_argument("--edits", type=Path, help="the W edit (edits.safetensors; R uses its shape)")
    m.add_argument("--advice", type=Path, help="advice.md of the P arm")
    m.add_argument("--llama-cpp", type=Path, default=Path("tools/llama.cpp"))
    m.add_argument("--llama-quantize", type=Path)
    m.add_argument("--template-from", default="qwen3.5:0.8b")
    m.add_argument("--num-ctx", type=int, help="the num_ctx of L's export.json")
    m.add_argument("--drop-weights", action="store_true", help="delete weights/ after the export")
    m.add_argument("--force", action="store_true", help="redo an arm with unchanged inputs")
    m.add_argument("--min-free-gb", type=float, default=MIN_FREE_GB)
    m.set_defaults(func=_cmd_materialise)

    s = sub.add_parser("single-turn", help="single-turn rates, transformers bf16")
    common(s)
    s.add_argument("--set", choices=("practice", "sealed"), required=True)
    s.add_argument(
        "--data", type=Path, required=True, help="val.jsonl (practice) or test.jsonl (sealed)"
    )
    s.add_argument("--model-dir", type=Path, help="default: the arm's weights/ folder")
    s.add_argument("--limit", type=int, help="practice: 256 prompts over all kinds (the default)")
    s.add_argument("--chunk", type=int, default=CHUNK)
    s.add_argument(
        "--focus",
        action="store_true",
        help="only the target eligible prompts, no limit (defect: sector tool turns; "
        "capability: company-name intents)",
    )
    s.set_defaults(func=_cmd_single_turn)

    h = sub.add_parser("harness", help="dev60, experiment D, 2 repeats, the local Ollama")
    common(h)
    h.add_argument("--questions-file", type=Path, required=True, help="dev60.jsonl")
    h.add_argument("--base-url", default=DEFAULT_BASE_URL, help="the local Ollama only")
    h.add_argument("--repeats", type=int, default=2)
    h.add_argument("--today", default=datetime.date.today().isoformat())
    h.add_argument("--timeout", type=float, default=600.0)
    h.add_argument("--force", action="store_true", help="run although the records are complete")
    h.set_defaults(func=_cmd_harness)

    pl = sub.add_parser(
        "pipeline", help="one arm: materialise, single-turn, delete weights, harness, cleanup"
    )
    common(pl)
    pl.add_argument("--merged", type=Path, required=True, help="the merged L checkpoint folder")
    pl.add_argument("--model-dir", type=Path, help="checkpoint for b0 (default: --merged)")
    pl.add_argument("--edits", type=Path)
    pl.add_argument("--advice", type=Path)
    pl.add_argument("--llama-cpp", type=Path, default=Path("tools/llama.cpp"))
    pl.add_argument("--llama-quantize", type=Path)
    pl.add_argument("--template-from", default="qwen3.5:0.8b")
    pl.add_argument("--num-ctx", type=int, help="the num_ctx of L's export.json")
    pl.add_argument("--practice-data", type=Path, required=True, help="val.jsonl")
    pl.add_argument("--sealed-data", type=Path, required=True, help="test.jsonl")
    pl.add_argument("--questions-file", type=Path, required=True, help="dev60.jsonl")
    pl.add_argument("--base-url", default=DEFAULT_BASE_URL, help="the local Ollama only")
    pl.add_argument("--repeats", type=int, default=2)
    pl.add_argument("--today", default=datetime.date.today().isoformat())
    pl.add_argument("--timeout", type=float, default=600.0)
    pl.add_argument("--chunk", type=int, default=CHUNK)
    pl.add_argument(
        "--focus",
        action="store_true",
        help="only the target eligible prompts, no limit (defect: sector tool turns; "
        "capability: company-name intents)",
    )
    pl.add_argument("--limit", type=int, help="practice prompts (default 256 over all kinds)")
    pl.add_argument("--rm-model", action="store_true", help="ollama rm the arm model at the end")
    pl.add_argument("--force", action="store_true", help="redo every stage")
    pl.add_argument("--min-free-gb", type=float, default=MIN_FREE_GB)
    pl.set_defaults(func=_cmd_pipeline)

    t = sub.add_parser("table", help="docs/results/<date>-wsp-experiment.md and the 9B rule")
    common(t, need_target=False)
    t.add_argument("--out", type=Path)
    t.add_argument("--tokens", type=Path, help="JSON {'<target>-<arm>': {'input': n, 'output': n}}")
    t.add_argument("--date")
    t.set_defaults(func=_cmd_table)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, KeyError, FileNotFoundError, RuntimeError) as exc:
        print(f"[wsp] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
