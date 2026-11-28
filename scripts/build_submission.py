"""Build the submission package: ``submission/submission.json`` plus its attachments.

    uv run python scripts/build_submission.py [--out submission] [--traces runs/examples-<ts>]
        [--finetune-data DIR] [--adapter-dir DIR] [--run-dir DIR] [--wsp-dir DIR]

Layout: code/ (tracked source only), finetune/ (training data, config, hyperparameters),
adapter/ (the LoRA adapter only, no base weights), rag/ (knowledge-base documents and source
metadata), traces/ (the scenario Q&A records), wsp/ (side experiment). Every file is copied
and hashed (SHA-256). The build is staged and scanned first; it refuses (non-zero exit, no
address printed) if a copied text file holds the configured model address, a tailnet name or
an IPv4 in 100.64.0.0/10. Binary files (safetensors, parquet, sqlite) are hashed, not scanned.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import ipaddress
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

LARGE_BYTES = 10 * 1024 * 1024
CODE_PATHS = ["src", "scripts", "configs", "pyproject.toml", "uv.lock", "README.md", "docs/demo.md"]
BINARY_SUFFIXES = {".safetensors", ".parquet", ".sqlite", ".npy", ".bin", ".gguf"}
IPV4 = re.compile(r"(?<![\d.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?![\d.])")
CGNAT = ipaddress.ip_network("100.64.0.0/10")
UNIVERSE_NOTE = (
    "The study universe is the 30 stocks of the assignment PDF (section 5). Reference peers "
    "appear inside sector rankings only and are never single-stock analysis targets."
)
TRACES_LABEL = (
    "descriptive demonstration, not the pre-registered test result "
    "(examples run with --today 2026-11-28)"
)
WSP_LABEL = "side experiment (weight-space programming), not the delivered model"
ADAPTER_NOTE = (
    "Only the LoRA adapter is shipped (adapter_model.safetensors, plus its config). No base "
    "model weights are included: download the base model from the source and revision below."
)


class SubmissionRefused(RuntimeError):
    """The package must not be finished (an address would leak)."""


@dataclass
class Inputs:
    repo: Path
    finetune_dir: Path
    run_dir: Path
    config_toml: Path
    adapter_dir: Path
    speech_dir: Path
    approved_csv: Path
    kap_records: list[dict]
    data_sources_md: Path
    traces_dir: Path
    wsp_dir: Path
    card: dict
    commit: str
    secrets: list[str]
    code_files: list[str] | None = None
    extra: dict = field(default_factory=dict)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _copy(src: Path, stage: Path, rel: str) -> None:
    if not src.is_file():
        raise FileNotFoundError(f"input file missing: {src}")
    dest = stage / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)


def _write_json(stage: Path, rel: str, payload) -> None:
    dest = stage / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _entries(stage: Path, rels: list[str]) -> list[dict]:
    out = []
    for rel in sorted(rels):
        path = stage / rel
        out.append({"path": rel, "size": path.stat().st_size, "sha256": _sha256(path)})
    return out


def _section_files(stage: Path, prefix: str) -> list[str]:
    base = stage / prefix
    return [p.relative_to(stage).as_posix() for p in base.rglob("*") if p.is_file()]


def _git_code_files(repo: Path) -> list[str]:
    done = subprocess.run(
        ["git", "ls-files", "--", *CODE_PATHS],
        cwd=repo,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return [line for line in done.stdout.splitlines() if line.strip()]


def _git_commit(repo: Path) -> str:
    done = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def _text_of(path: Path) -> str | None:
    """File text for the scan, or ``None`` for a binary file."""
    if path.suffix.lower() in BINARY_SUFFIXES:
        return None
    data = path.read_bytes()
    if b"\x00" in data[:8192]:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _scan(stage: Path, secrets: list[str]) -> None:
    """Raise ``SubmissionRefused`` naming the file and the kind of hit, never the address."""
    secrets = [s.lower() for s in secrets if s and s.strip()]
    for path in sorted(p for p in stage.rglob("*") if p.is_file()):
        text = _text_of(path)
        if text is None:
            continue
        rel = path.relative_to(stage).as_posix()
        low = text.lower()
        kind = None
        if any(s in low for s in secrets):
            kind = "the configured model endpoint address"
        elif ".ts.net" in low:
            kind = "a tailnet name"
        else:
            for match in IPV4.finditer(text):
                try:
                    ip = ipaddress.ip_address(".".join(match.groups()))
                except ValueError:
                    continue
                if ip in CGNAT:
                    kind = "an IPv4 address in 100.64.0.0/10"
                    break
        if kind:
            raise SubmissionRefused(
                f"Refusing to build the submission: {rel} contains {kind}. "
                "Remove it from the source file and build again. Nothing was published."
            )


def _stage(stage: Path, inp: Inputs) -> dict:
    # code
    code_files = inp.code_files if inp.code_files is not None else _git_code_files(inp.repo)
    for rel in code_files:
        _copy(inp.repo / rel, stage, f"code/{rel}")
    # finetune
    run = json.loads((inp.run_dir / "run.json").read_text(encoding="utf-8"))
    counts = {}
    for split in ("train", "val", "test"):
        _copy(inp.finetune_dir / f"{split}.jsonl", stage, f"finetune/{split}.jsonl")
        with (inp.finetune_dir / f"{split}.jsonl").open("rb") as handle:
            counts[split] = sum(1 for line in handle if line.strip())
    for name in ("manifest.json", "qc.json"):
        _copy(inp.finetune_dir / name, stage, f"finetune/{name}")
    _copy(inp.config_toml, stage, "finetune/config.toml")
    _copy(inp.run_dir / "run.json", stage, "finetune/run.json")
    _copy(inp.run_dir / "loss.csv", stage, "finetune/loss.csv")
    template = inp.adapter_dir / "chat_template.jinja"
    if template.is_file():
        _copy(template, stage, "finetune/chat_template.jinja")
    # adapter: the LoRA weights and their config, nothing else
    for name in ("adapter_model.safetensors", "adapter_config.json"):
        _copy(inp.adapter_dir / name, stage, f"adapter/{name}")
    # rag
    for sub in ("transcripts", "reference"):
        for path in sorted((inp.speech_dir / sub).glob("*")):
            if path.is_file():
                _copy(path, stage, f"rag/speech/{sub}/{path.name}")
    _copy(inp.speech_dir / "manifest.json", stage, "rag/speech/manifest.json")
    with inp.approved_csv.open(encoding="utf-8", newline="") as handle:
        _write_json(stage, "rag/approved_videos.json", list(csv.DictReader(handle)))
    _write_json(stage, "rag/kap_disclosures.json", inp.kap_records)
    _copy(inp.data_sources_md, stage, "rag/data_sources.md")
    # traces
    for path in sorted(inp.traces_dir.glob("*")):
        if path.suffix == ".json" or path.name in ("summary.md", "README.md"):
            _copy(path, stage, f"traces/{path.name}")
    # wsp
    for arm in sorted(p for p in inp.wsp_dir.iterdir() if p.is_dir()):
        for name in ("edits.safetensors", "session.md"):
            if (arm / name).is_file():
                _copy(arm / name, stage, f"wsp/{arm.name}/{name}")

    files = {s: _entries(stage, _section_files(stage, s)) for s in _SECTIONS}
    adapter_sha = next(
        f["sha256"] for f in files["adapter"] if f["path"].endswith("adapter_model.safetensors")
    )
    card = inp.card

    def large(section: str) -> list[str]:
        return [f["path"] for f in files[section] if f["size"] >= LARGE_BYTES]

    trace_ids = sorted(f["path"] for f in files["traces"] if f["path"].endswith(".trace.json"))
    return {
        "manifest_version": 1,
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "universe_note": UNIVERSE_NOTE,
        "model_tag": card.get("tag"),
        "code": {
            "description": "Python source: tool definitions, agent/harness code, run scripts.",
            "git_commit": inp.commit,
            "files": files["code"],
        },
        "finetune": {
            "description": "Fine-tuning data (JSONL), configuration and hyperparameters.",
            "method": card.get("method"),
            "hyperparameters": run.get("config", {}),
            "record_counts": counts,
            "files": files["finetune"],
        },
        "adapter": {
            "description": "The delivered model's LoRA adapter (safetensors).",
            "note": ADAPTER_NOTE,
            "base_model": {
                "name": card.get("base_model"),
                "revision": card.get("base_revision"),
                "source": card.get("source"),
            },
            "adapter_sha256": adapter_sha,
            "files": files["adapter"],
            "large_files": large("adapter"),
        },
        "rag": {
            "description": (
                "Knowledge-base documents and source metadata: speech transcripts and "
                "reference texts, the approved video list, KAP disclosure metadata "
                "(no article bodies), and the data-source notes."
            ),
            "kap_records": len(inp.kap_records),
            "files": files["rag"],
            "large_files": large("rag"),
        },
        "traces": {
            "description": "Q&A records (full traces) of the scenario example runs.",
            "label": TRACES_LABEL,
            "trace_files": trace_ids,
            "files": files["traces"],
        },
        "wsp": {
            "label": WSP_LABEL,
            "description": "Weight-space-programming edit files, one per arm.",
            "files": files["wsp"],
            "large_files": large("wsp"),
        },
        "large_files": sorted(
            f["path"] for section in _SECTIONS for f in files[section] if f["size"] >= LARGE_BYTES
        ),
    }


_SECTIONS = ("code", "finetune", "adapter", "rag", "traces", "wsp")


def build(out: Path, inp: Inputs) -> dict:
    """Stage, scan, then publish into ``out`` (an existing README.md there is kept)."""
    out = Path(out)
    stage = out.parent / f"{out.name}.building"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    try:
        manifest = _stage(stage, inp)
        _write_json(stage, "submission.json", manifest)
        _scan(stage, inp.secrets)
        out.mkdir(parents=True, exist_ok=True)
        for child in out.iterdir():
            if child.name == "README.md":
                continue
            shutil.rmtree(child) if child.is_dir() else child.unlink()
        for child in stage.iterdir():
            shutil.move(str(child), str(out / child.name))
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return manifest


def _secrets() -> list[str]:
    from bist_harness.harness.trace import configured_secrets

    # a loopback default is public knowledge and appears in the code on purpose
    return [s for s in configured_secrets() if "127.0.0.1" not in s and "localhost" not in s]


def main(argv: list[str] | None = None) -> int:
    from bist_harness.config import Settings
    from bist_harness.data import kap, snapshot
    from bist_harness.harness import model_card

    sprint5 = ROOT.parent / "sprint-5"
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "submission")
    parser.add_argument("--traces", type=Path, default=ROOT / "runs" / "examples-20261128T184221Z")
    parser.add_argument("--finetune-data", type=Path, default=sprint5 / "data" / "finetune")
    parser.add_argument("--run-dir", type=Path, default=sprint5 / "runs" / "finetune-r16-e2")
    parser.add_argument("--adapter-dir", type=Path, default=None)
    parser.add_argument("--wsp-dir", type=Path, default=ROOT / "runs" / "wsp-edits")
    args = parser.parse_args(argv)

    settings = Settings.from_env()
    adapter_dir = args.adapter_dir or (
        Path(settings.adapter_dir) if settings.adapter_dir else args.run_dir / "adapter"
    )
    snap_id = snapshot.active_snapshot_id()
    table = kap.load_disclosures(snapshot_id=snap_id)
    fields = [
        "ticker",
        "published_at",
        "category",
        "subject",
        "summary",
        "disclosure_index",
        "url",
        "topic",
    ]
    records = []
    for row in table.sort_values(["ticker", "published_at"]).to_dict("records"):
        record = {}
        for name in fields:
            value = row.get(name)
            record[name] = None if value is None or value != value else str(value)
        records.append(record)
    inp = Inputs(
        repo=ROOT,
        finetune_dir=args.finetune_data,
        run_dir=args.run_dir,
        config_toml=ROOT / "configs" / "qlora" / "r16-e2.toml",
        adapter_dir=adapter_dir,
        speech_dir=ROOT / "data" / "speech",
        approved_csv=ROOT / "data" / "reference" / "approved_videos.csv",
        kap_records=records,
        data_sources_md=ROOT / "docs" / "data_sources.md",
        traces_dir=args.traces,
        wsp_dir=args.wsp_dir,
        card=model_card.model_card(model_card.DEPLOYED_TAG, adapter_dir),
        commit=_git_commit(ROOT),
        secrets=_secrets(),
    )
    try:
        manifest = build(args.out, inp)
    except SubmissionRefused as err:
        print(err, file=sys.stderr)
        return 2
    total = sum(f["size"] for s in _SECTIONS for f in manifest[s]["files"])
    print(f"submission built: {args.out} ({total / 1e6:.1f} MB)")
    for section in _SECTIONS:
        print(f"  {section}: {len(manifest[section]['files'])} files")
    print(f"  adapter sha256: {manifest['adapter']['adapter_sha256']}")
    print("  address scan: passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
