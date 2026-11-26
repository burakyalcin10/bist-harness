"""Task 12 (EC-057): evaluate the weight-space programming (WSP) arms, stage by stage.

Arms (docs/wsp-preregistration.md): B0 the base model, L the fine-tuned model, W trial n
(L plus the editor's ``edits.safetensors``), R trial n (L plus a random edit of the same
tensors, count and norm: ``random_control(seed=n)``), N (no weight change), P (L plus a
system-prompt addendum from ``advice.md``). Targets: ``defect`` (wrong_argument, the sector
argument) and ``capability`` (ticker from a company name).

Four stages; each writes into ``<work>/<target>/<arm>/`` and can be re-run alone:

    materialise  merged L weights + edits -> arm weights -> GGUF q8_0 -> local Ollama
    single-turn  sealed (or practice) single-turn prompts, transformers bf16
    harness      dev60, experiment D, 2 repeats, the local Ollama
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
import json
import re
import shutil
import sys
from pathlib import Path
from urllib.parse import urlparse

from _tables import acceptance, pct

from bist_harness.bakeoff.run import endpoint_label
from bist_harness.eval import questions as question_set
from bist_harness.eval.metrics import outcome_matches, scoring_scenario, summarize_experiment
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
PRACTICE_LIMIT = 256  # the pre-registered practice set: turn_prompts(val.jsonl, limit=256)
CHUNK = 16  # prompts per generate call (sized for the 4 GB laptop GPU)
QUANT = "q8_0"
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
def prompts_for(path: Path, target: str, *, limit: int | None = None, all_kinds: bool = False):
    """Turn prompts of ``path`` for ``target``: its kinds only, or (``all_kinds``) all three
    kinds as the pre-registered practice set draws them (``limit`` then applies to all)."""
    records = read_jsonl(Path(path))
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


def ticker_accuracy(prompts, outputs) -> dict:
    """Ticker accuracy of intent turns, all and split by how the question names the stock:
    by its code (the code is a word of the question) or by its company name."""
    both, code, name = [0, 0], [0, 0], [0, 0]
    for prompt, output in zip(prompts, outputs, strict=True):
        wanted = _ticker(prompt.reference["target"])
        if wanted is None:
            continue
        hit = _ticker(output) == wanted
        by_code = re.search(rf"\b{re.escape(wanted)}\b", _question(prompt), re.IGNORECASE)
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


def harness_metrics(records: list[dict], *, target_scenario: str = TARGET_SCENARIO) -> dict:
    """Experiment D metrics of one arm: defect records, outcome match, explanation
    acceptance, the same for the scenarios other than the target's, and raw ticker accuracy."""
    rs = [r for r in records if r["experiment"] == "D"]
    others = [r for r in rs if scoring_scenario(r) != target_scenario]
    out = {"defect_records": defect_records(rs), **_group(rs)}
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
    return harness_metrics([json.loads(line) for line in lines if line.strip()])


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
) -> dict:
    """Prepare one arm: weights -> GGUF q8_0 -> local Ollama (W and R with an edit), or just
    note which model it runs on (B0, L, N, P, a W/R without an edit). Writes ``arm.json``.

    The GGUF and Ollama steps are ``finetune.export``'s own (``convert_to_gguf``,
    ``quantize_gguf``, ``register_gguf``). The f16 GGUF is deleted; the arm's ``weights/``
    folder stays (the single-turn stage loads it) unless ``drop_weights``.
    """
    arm, n = parse_arm(arm_text)
    folder = arm_dir(work, target, arm, n)
    folder.mkdir(parents=True, exist_ok=True)
    info = {
        "arm": arm_label(arm, n),
        "target": target,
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
            f16 = export.convert_to_gguf(
                folder / "weights", folder / "model-f16.gguf", llama_cpp=Path(llama_cpp)
            )
            gguf = export.quantize_gguf(
                f16, folder / f"model-{QUANT}.gguf", QUANT, llama_quantize=llama_quantize
            )
            f16.unlink(missing_ok=True)
            export.register_gguf(gguf, name=name, template_from=template_from, num_ctx=num_ctx)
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


def _tokens_cell(tokens: dict | None, target: str, label: str) -> str:
    entry = (tokens or {}).get(f"{target}-{label.lower()}")
    if not entry:
        return "—"
    return f"{_num(entry.get('input', 0))} in / {_num(entry.get('output', 0))} out"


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


def _target_cells(target: str, d: dict) -> list[str]:
    practice, sealed, harness = d["practice"], d["sealed"], d["harness"]
    if target == "defect":

        def single(s):
            if not s:
                return "—"
            sector = _rate_cell(s["wrong_argument_sector"])
            return f"{_rate_cell(s['wrong_argument'])}; sector {sector}"

        mismatch = "—" if not harness else pct(harness["defect_records"], harness["records"])
        return [single(practice), single(sealed), mismatch]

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


def _target_section(root: Path, target: str, tokens: dict | None) -> tuple[list[str], dict]:
    arms = _collect(root, target)
    if target == "defect":
        heads = [
            "Practice wrong_argument (all tool turns; sector turns)",
            "Sealed single-turn wrong_argument (all; sector)",
            "Sealed harness: records with a call rejected as INTENT_MISMATCH",
        ]
        title = "Defect target: wrong_argument (the sector argument)"
    else:
        heads = [
            "Practice ticker accuracy (all; company-name questions)",
            "Sealed single-turn ticker accuracy (all; company-name questions)",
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
    return lines, arms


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
        "Both conditions together, on the sealed harness set (dev60, D, 2 repeats): the mean "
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
    return lines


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
        "harness column counts records, 120 per arm (dev60, experiment D, 2 repeats).",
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


# --- command line -----------------------------------------------------------------------------
def _cmd_materialise(args) -> int:
    if args.num_ctx is None:
        print("[wsp] --num-ctx is needed (the num_ctx of L's export.json)", file=sys.stderr)
        return 2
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
    )
    print(
        f"[wsp] {info['arm']}: model {info['model']}" + (" (no edit)" if info["no_edit"] else ""),
        flush=True,
    )
    return 0


def _cmd_single_turn(args) -> int:
    from bist_harness.wsp.forward import Model

    arm, n = parse_arm(args.arm)
    info = load_arm(args.work, args.target, args.arm)
    model_dir = args.model_dir or (arm_dir(args.work, args.target, arm, n) / "weights")
    practice = args.set == "practice"
    prompts = prompts_for(
        args.data,
        args.target,
        limit=args.limit or (PRACTICE_LIMIT if practice else None),
        all_kinds=practice,
    )
    result = evaluate_single_turn(
        Model.load(model_dir), prompts, args.target, addendum=info.get("addendum"), chunk=args.chunk
    )
    folder = arm_dir(args.work, args.target, arm, n)
    outputs = result.pop("outputs")
    result.update(arm=info["arm"], set=args.set)
    _write_json(folder / f"single-turn-{args.set}.json", result)
    with (folder / f"single-turn-{args.set}.outputs.jsonl").open(
        "w", encoding="utf-8", newline="\n"
    ) as handle:
        for row in outputs:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(
        f"[wsp] {info['arm']} {args.set}: {result['turns']} turns, score {result['score']}",
        flush=True,
    )
    return 0


def _cmd_harness(args) -> int:
    arm, n = parse_arm(args.arm)
    info = load_arm(args.work, args.target, args.arm)
    folder = arm_dir(args.work, args.target, arm, n)
    metrics = run_harness(
        info["model"],
        questions_file=args.questions_file,
        out_dir=folder / "harness-run",
        today=args.today,
        base_url=args.base_url,
        repeats=args.repeats,
        addendum=info.get("addendum"),
        timeout=args.timeout,
    )
    metrics.update(arm=info["arm"], model=info["model"], run="harness-run")
    _write_json(folder / "harness.json", metrics)
    print(
        f"[wsp] {info['arm']} harness: {metrics['defect_records']} / {metrics['records']} "
        "records with an INTENT_MISMATCH call",
        flush=True,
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
    s.set_defaults(func=_cmd_single_turn)

    h = sub.add_parser("harness", help="dev60, experiment D, 2 repeats, the local Ollama")
    common(h)
    h.add_argument("--questions-file", type=Path, required=True, help="dev60.jsonl")
    h.add_argument("--base-url", default=DEFAULT_BASE_URL, help="the local Ollama only")
    h.add_argument("--repeats", type=int, default=2)
    h.add_argument("--today", default=datetime.date.today().isoformat())
    h.add_argument("--timeout", type=float, default=600.0)
    h.set_defaults(func=_cmd_harness)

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
