"""Build the submission package: ``submission/submission.json`` plus its attachments.

    uv run python scripts/build_submission.py [--out submission] [--traces runs/examples-<ts>]
        [--finetune-data DIR] [--adapter-dir DIR] [--run-dir DIR] [--wsp-dir DIR]

Layout: code/ (tracked source only), finetune/ (training data, config, hyperparameters),
adapter/ (the LoRA adapter only, no base weights), rag/ (knowledge-base documents and source
metadata), traces/ (the scenario Q&A records), reference/ (the recorded study results file,
runs/study-test-*.json or BIST_STUDY_RESULTS, with size and SHA-256; a real build and
`--check-only` both refuse if it is missing); the WSP side experiment is listed in submission.json
(arms with SHA-256 and size) and not shipped. Every file is copied
and hashed (SHA-256). The build is staged and scanned first; it refuses (non-zero exit, no
address printed) if a copied text file holds the configured model address, a tailnet name or
an IPv4 in 100.64.0.0/10, 10.0.0.0/8, 172.16.0.0/12 or 192.168.0.0/16
is refused. Not addresses (skipped): a dotted number after a bare `version` key
(`version = "x"`, `"version": "x"`) or after `==`, `>=`, `<=`, `~=`, `!=`; one with a fifth dotted
part; one in a wheel or sdist name (`-10.3.9.90-py3`, `-10.3.9.90.tar`); one in CIDR notation
(`/NN` not followed by more path). A number after `://` or `@` is always checked. Binary files
(safetensors, parquet, sqlite) are hashed, not scanned. `--check-only` runs the scan and
builds nothing.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import html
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
CODE_PATHS = [
    "src",
    "scripts",
    "configs",
    "pyproject.toml",
    "uv.lock",
    "README.md",
    "docs/demo.md",
    "docs/finetune.md",  # how the adapter becomes an Ollama model (export steps)
]
BINARY_SUFFIXES = {".safetensors", ".parquet", ".sqlite", ".npy", ".bin", ".gguf"}
IPV4 = re.compile(r"(?<!\d)(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?!\d)")
_AFTER_LONGER = re.compile(r"\.\d")  # a fifth dotted part: a version, not an address
_BEFORE_LONGER = re.compile(r"\d\.$")
_AFTER_CIDR = re.compile(r"/\d{1,2}(?![\w/])")
_AFTER_PACKAGE = re.compile(r"-py|-cp|\.whl|\.tar")  # wheel and sdist file names
TAILNET_SUFFIX = ".ts" + ".net"  # split so this script does not match its own scan
BLOCKED_NETS = [
    ipaddress.ip_network(n)
    for n in ("100.64.0.0/10", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
]
UNIVERSE_NOTE = (
    "The study universe is the 30 stocks of the assignment PDF (section 5). Reference peers "
    "appear inside sector rankings only and are never single-stock analysis targets."
)
TRACES_LABEL = (
    "descriptive demonstration, not the pre-registered test result "
    "(examples run with --today 2026-11-28)"
)
WSP_LABEL = "side experiment (weight-space programming), not the delivered model"
WSP_NOTE = (
    "side experiment (weight-space programming), not shipped; the edit files are not part "
    "of this package and are available on request. Listed with their SHA-256 and size."
)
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
    study_file: Path | None = None
    benchmark_file: Path | None = None
    benchmark_md: Path | None = None
    benchmark_html: Path | None = None
    code_files: list[str] | None = None
    allow_no_endpoint: bool = False
    allow_dirty: bool = False
    check_only: bool = False
    dirty_files: list[str] = field(default_factory=list)
    extra: dict = field(default_factory=dict)
    # data/: the active market-data snapshot (every layer) and its ACTIVE pointer from
    # ``data_dir``, plus the tracked data files (repo-relative ``data/...``), so the package
    # answers questions on a clean computer; the raw caches are never shipped
    data_dir: Path | None = None
    data_files: list[str] = field(default_factory=list)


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


def _git_data_files(repo: Path) -> list[str]:
    """The tracked files under data/ (reference, speech, demo, examples), repo-relative."""
    done = subprocess.run(
        ["git", "ls-files", "--", "data"],
        cwd=repo,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return [line for line in done.stdout.splitlines() if line.strip()]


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


def dirty_code_files(repo: Path) -> list[str]:
    """Tracked files under the code paths that differ from HEAD (staged or not)."""
    done = subprocess.run(
        ["git", "status", "--porcelain", "-z", "--untracked-files=no", "--", *CODE_PATHS],
        cwd=repo,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    entries = done.stdout.split("\0")
    found, i = [], 0
    while i < len(entries):
        entry = entries[i]
        i += 1
        if len(entry) < 4:
            continue
        found.append(entry[3:])  # with -z a rename lists the new path, then the old one
        if entry[0] in "RC":
            i += 1
    return found


def _git_commit(repo: Path) -> str:
    done = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


_VERSION_CONTEXT = re.compile(
    r"""(?:(?:^|[\s{,(\[])["']?version["']?\s*[:=]\s*["']?|[=!<>~]=\s*)$""", re.IGNORECASE
)


def _skipped(text: str, match: re.Match) -> bool:
    """True if a dotted quad is a version, wheel name or CIDR network, not an address."""
    line_start = text.rfind("\n", 0, match.start()) + 1
    before = text[line_start : match.start()]
    after = text[match.end() : match.end() + 12]
    if before.endswith(("://", "@")):
        return False
    if _BEFORE_LONGER.search(before) or _AFTER_LONGER.match(after):
        return True
    if before.endswith("-") and _AFTER_PACKAGE.match(after):
        return True
    if _AFTER_CIDR.match(after):
        return True
    return bool(_VERSION_CONTEXT.search(before))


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
        elif TAILNET_SUFFIX in low:
            kind = "a tailnet name"
        else:
            for match in IPV4.finditer(text):
                if _skipped(text, match):
                    continue
                try:
                    ip = ipaddress.ip_address(".".join(match.groups()))
                except ValueError:
                    continue
                if any(ip in net for net in BLOCKED_NETS):
                    kind = "a private or tailnet IPv4 address"
                    break
        if kind:
            raise SubmissionRefused(
                f"Refusing to build the submission: {rel} contains {kind}. "
                "Remove it from the source file and build again. Nothing was published."
            )


def _segments_text(segments: list[dict]) -> str:
    return " ".join(str(s.get("text", "")).strip() for s in segments if s.get("text")).strip()


def knowledge_base(inp: Inputs) -> dict:
    """The one RAG file: every knowledge-base document with its source metadata.

    ``documents``: speech transcripts (the ASR text of the approved segment), the reference
    texts they were checked against, and the KAP disclosures (subject and summary; no article
    bodies). ``sources``: where each kind comes from (ASR settings and media hashes of the
    speeches, the approved video list, the KAP origin).
    """
    with inp.approved_csv.open(encoding="utf-8", newline="") as handle:
        approved = {row["source_id"]: row for row in csv.DictReader(handle)}
    manifest = json.loads((inp.speech_dir / "manifest.json").read_text(encoding="utf-8"))
    manifest_sources = manifest.get("sources") or {}

    def speech_meta(source_id: str) -> dict:
        row = approved.get(source_id, {})
        return {
            "source_id": source_id,
            "title": row.get("title"),
            "speaker": row.get("speaker"),
            "channel": row.get("channel"),
            "source_url": row.get("page_url"),
            "published_at": row.get("published_at"),
            "meeting_date": row.get("meeting_date"),
            "language": row.get("language"),
            "rate_series": row.get("rate_series"),
        }

    documents: list[dict] = []
    for path in sorted((inp.speech_dir / "transcripts").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        source_id = data.get("source_id") or path.stem
        meta = speech_meta(source_id)
        documents.append(
            {
                "doc_id": f"{source_id}:transcript",
                "kind": "speech_transcript",
                **meta,
                "language": data.get("language") or meta["language"],
                "text": _segments_text(data.get("segments") or []),
                "segment_start_s": data.get("segment_start_s"),
                "segment_end_s": data.get("segment_end_s"),
                "word_error_rate": data.get("wer"),
                "low_quality": data.get("low_quality"),
                "transcript_source": "automatic speech recognition (faster-whisper)",
            }
        )
    for path in sorted((inp.speech_dir / "reference").glob("*.txt")):
        source_id = path.stem
        meta = speech_meta(source_id)
        transcript_url = (manifest_sources.get(source_id, {}).get("transcript") or {}).get("url")
        documents.append(
            {
                "doc_id": f"{source_id}:reference",
                "kind": "speech_reference",
                **meta,
                "source_url": transcript_url or meta["source_url"],
                "text": path.read_text(encoding="utf-8").strip(),
                "transcript_source": "the publisher's own transcript",
            }
        )
    for record in inp.kap_records:
        subject, summary = record.get("subject") or "", record.get("summary") or ""
        documents.append(
            {
                "doc_id": f"KAP:{record.get('ticker')}:{record.get('disclosure_index')}",
                "kind": "kap_disclosure",
                "title": subject,
                "text": "\n".join(part for part in (subject, summary) if part),
                "source_url": record.get("url"),
                "published_at": record.get("published_at"),
                "ticker": record.get("ticker"),
                "category": record.get("category"),
                "topic": record.get("topic"),
                "language": "tr",
            }
        )
    return {
        "description": "Knowledge-base documents of the harness with their source metadata.",
        "documents": documents,
        "sources": {
            "speech": {
                "asr": manifest.get("asr"),
                "recordings": manifest_sources,
                "approved_videos": list(approved.values()),
            },
            "kap": {
                "records": len(inp.kap_records),
                "origin": "KAP public disclosure metadata (subject and summary, no bodies)",
            },
            "notes": "rag/data_sources.md",
        },
    }


def _same_benchmark_build(bench_file: Path, docs: list[Path]) -> None:
    """Refuse unless every benchmark doc to be copied comes from the build that wrote
    ``bench_file``: the json's ``generated_at`` (new on every build) and ``run_dir`` must both
    appear in each doc's text (its "Sources" lines carry them)."""
    if not docs:
        return
    try:
        bench = json.loads(bench_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        bench = None
    stamp = bench.get("generated_at") if isinstance(bench, dict) else None
    run_dir = bench.get("run_dir") if isinstance(bench, dict) else None
    if not (isinstance(stamp, str) and stamp and isinstance(run_dir, str) and run_dir):
        raise SubmissionRefused(
            "Refusing to build the submission: the benchmark json has no generated_at and "
            "run_dir, so its docs/results md and html cannot be matched to it; run "
            "`python -m bist_harness.eval.benchmark build <run_dir> --docs`. Nothing was "
            "published."
        )
    for doc in docs:
        text = doc.read_text(encoding="utf-8", errors="replace")
        if not all(v in text or html.escape(v, quote=True) in text for v in (stamp, run_dir)):
            raise SubmissionRefused(
                f"Refusing to build the submission: the docs/results benchmark {doc.name} is "
                f"not from the build of {run_dir} generated at {stamp}, so the package would "
                "ship numbers that differ between the json and the docs; run "
                f"`python -m bist_harness.eval.benchmark build {run_dir} --docs`. Nothing was "
                "published."
            )


def _stage(stage: Path, inp: Inputs) -> dict:
    def copy(src: Path, _stage: Path, rel: str) -> None:
        # a check-only run scans text only: binaries are neither copied nor hashed
        if inp.check_only and src.suffix.lower() in BINARY_SUFFIXES:
            return
        _copy(src, _stage, rel)

    # code
    code_files = inp.code_files if inp.code_files is not None else _git_code_files(inp.repo)
    for rel in code_files:
        copy(inp.repo / rel, stage, f"code/{rel}")
    # reference: the recorded pre-registered test-period results the research answer reads
    if inp.study_file is None or not Path(inp.study_file).is_file():
        raise SubmissionRefused(
            "Refusing to build the submission: the recorded study results file "
            "(runs/study-test-*.json or BIST_STUDY_RESULTS) is missing, so the package could "
            "not reproduce the Historical Strategy Results section. Nothing was published."
        )
    _copy(Path(inp.study_file), stage, f"reference/{Path(inp.study_file).name}")
    # reference/benchmark: the model benchmark, when one exists (its absence is not an error)
    if inp.benchmark_file is not None and Path(inp.benchmark_file).is_file():
        docs = [
            (Path(src), name)
            for src, name in (
                (inp.benchmark_md, "model-benchmark.md"),
                (inp.benchmark_html, "model-benchmark.html"),
            )
            if src is not None and Path(src).is_file()
        ]
        _same_benchmark_build(Path(inp.benchmark_file), [src for src, _ in docs])
        copy(Path(inp.benchmark_file), stage, "reference/benchmark/benchmark.json")
        for src, name in docs:
            copy(src, stage, f"reference/benchmark/{name}")
    # finetune
    run = json.loads((inp.run_dir / "run.json").read_text(encoding="utf-8"))
    counts = {}
    for split in ("train", "val", "test"):
        copy(inp.finetune_dir / f"{split}.jsonl", stage, f"finetune/{split}.jsonl")
        with (inp.finetune_dir / f"{split}.jsonl").open("rb") as handle:
            counts[split] = sum(1 for line in handle if line.strip())
    for name in ("manifest.json", "qc.json"):
        copy(inp.finetune_dir / name, stage, f"finetune/{name}")
    copy(inp.config_toml, stage, "finetune/config.toml")
    copy(inp.run_dir / "run.json", stage, "finetune/run.json")
    copy(inp.run_dir / "loss.csv", stage, "finetune/loss.csv")
    template = inp.adapter_dir / "chat_template.jinja"
    if template.is_file():
        copy(template, stage, "finetune/chat_template.jinja")
    # adapter: the LoRA weights and their config, nothing else
    for name in ("adapter_model.safetensors", "adapter_config.json"):
        copy(inp.adapter_dir / name, stage, f"adapter/{name}")
    # rag
    for sub in ("transcripts", "reference"):
        for path in sorted((inp.speech_dir / sub).glob("*")):
            if path.is_file():
                copy(path, stage, f"rag/speech/{sub}/{path.name}")
    copy(inp.speech_dir / "manifest.json", stage, "rag/speech/manifest.json")
    with inp.approved_csv.open(encoding="utf-8", newline="") as handle:
        _write_json(stage, "rag/approved_videos.json", list(csv.DictReader(handle)))
    _write_json(stage, "rag/kap_disclosures.json", inp.kap_records)
    _write_json(stage, "rag/knowledge_base.json", knowledge_base(inp))
    copy(inp.data_sources_md, stage, "rag/data_sources.md")
    # traces
    for path in sorted(inp.traces_dir.glob("*")):
        if path.suffix == ".json" or path.name in ("summary.md", "README.md"):
            copy(path, stage, f"traces/{path.name}")
    # data: code/ becomes a runnable checkout, because the code reads its reference files and
    # the study file from the repository root (data/reference, data/speech, runs/): the
    # active snapshot and the tracked data files go to code/data/, the study file to code/runs/
    snapshot_id = None
    if inp.data_dir is not None:
        snapshots = Path(inp.data_dir) / "snapshots"
        snapshot_id = (snapshots / "ACTIVE").read_text(encoding="utf-8").strip()
        copy(snapshots / "ACTIVE", stage, f"{DATA_PREFIX}snapshots/ACTIVE")
        for path in sorted((snapshots / snapshot_id).rglob("*")):
            if path.is_file():
                rel = path.relative_to(snapshots).as_posix()
                copy(path, stage, f"{DATA_PREFIX}snapshots/{rel}")
        for rel in inp.data_files:
            copy(inp.repo / rel, stage, f"code/{rel}")
        _copy(Path(inp.study_file), stage, f"code/runs/{Path(inp.study_file).name}")
    if inp.check_only:
        return {}
    # wsp: listed with hashes only; the edit files are not part of the package
    wsp_arms = [
        {
            "arm": arm.name,
            "file": "edits.safetensors",
            "sha256": _sha256(arm / "edits.safetensors"),
            "size": (arm / "edits.safetensors").stat().st_size,
        }
        for arm in sorted(p for p in inp.wsp_dir.iterdir() if p.is_dir())
        if (arm / "edits.safetensors").is_file()
    ]
    sections = {s: _section_files(stage, s) for s in _SECTIONS if s != "data"}
    shipped_data = [p for p in sections["code"] if p.startswith((DATA_PREFIX, "code/runs/"))]
    sections["code"] = [p for p in sections["code"] if p not in set(shipped_data)]
    sections["data"] = shipped_data
    files = {s: _entries(stage, rels) for s, rels in sections.items()}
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
        "harness_version": card.get("harness_version"),
        "address_scan": "full" if inp.secrets else "partial",
        "code": {
            "description": "Python source: tool definitions, agent/harness code, run scripts.",
            "git_commit": inp.commit,
            "dirty": bool(inp.dirty_files),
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
                "(no article bodies), and the data-source notes. rag/knowledge_base.json is "
                "the one file with every document and its source metadata."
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
        "reference": {
            "description": (
                "The recorded pre-registered test-period strategy results (never re-run); "
                "the research answer's Historical Strategy Results section reads this file."
            ),
            "benchmark": (
                "reference/benchmark/benchmark.json"
                if any(
                    f["path"] == "reference/benchmark/benchmark.json" for f in files["reference"]
                )
                else None
            ),
            "files": files["reference"],
        },
        "data": {
            "description": (
                "Inside code/, so code/ is a runnable checkout: the active market-data snapshot "
                "(prices, fundamentals, KAP, macro layers) and its ACTIVE pointer under "
                "code/data/snapshots/, the tracked reference and speech data under code/data/, "
                "and the study file under code/runs/ (README.md, 'Running from this package')."
            ),
            "snapshot_id": snapshot_id,
            "files": files["data"],
        },
        "wsp": {
            "label": WSP_LABEL,
            "description": "Weight-space-programming arms of the side experiment.",
            "note": WSP_NOTE,
            "arms": wsp_arms,
        },
        "large_files": sorted(
            f["path"] for section in _SECTIONS for f in files[section] if f["size"] >= LARGE_BYTES
        ),
    }


_SECTIONS = ("code", "finetune", "adapter", "rag", "traces", "reference", "data")
DATA_PREFIX = "code/data/"  # the data section lives inside the runnable code/ checkout


def build(out: Path, inp: Inputs) -> dict:
    """Stage, scan, then publish into ``out`` (an existing README.md there is kept)."""
    out = Path(out)
    if not inp.secrets and not inp.allow_no_endpoint:
        raise SubmissionRefused(
            "Refusing to build the submission: no remote model endpoint is configured "
            "(BIST_LLM_BASE_URL is unset or loopback), so the address scan would be "
            "incomplete. Configure it, or pass --allow-no-endpoint to accept a partial scan."
        )
    if inp.dirty_files and not inp.allow_dirty:
        raise SubmissionRefused(
            "Refusing to build the submission: tracked code files differ from HEAD "
            f"({', '.join(inp.dirty_files[:5])}). Commit them, or pass --allow-dirty."
        )
    stage = out.parent / f"{out.name}.building"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    try:
        manifest = _stage(stage, inp)
        if inp.check_only:
            _scan(stage, inp.secrets)
            return {}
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


def newest_examples(runs: Path) -> Path | None:
    """The newest ``examples-<timestamp>`` folder under ``runs`` (the names sort by time)."""
    found = sorted(p for p in runs.glob("examples-*") if p.is_dir())
    return found[-1] if found else None


def _secrets() -> list[str]:
    from bist_harness.harness.trace import configured_secrets

    # a loopback default is public knowledge and appears in the code on purpose
    return [s for s in configured_secrets() if "127.0.0.1" not in s and "localhost" not in s]


def main(argv: list[str] | None = None) -> int:
    from bist_harness.config import Settings
    from bist_harness.data import kap, snapshot
    from bist_harness.eval import benchmark
    from bist_harness.harness import model_card
    from bist_harness.mcp_server import server

    sprint5 = ROOT.parent / "sprint-5"
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "submission")
    parser.add_argument(
        "--traces",
        type=Path,
        default=None,
        help="example run folder (default: the newest runs/examples-* folder)",
    )
    parser.add_argument("--finetune-data", type=Path, default=sprint5 / "data" / "finetune")
    parser.add_argument("--run-dir", type=Path, default=sprint5 / "runs" / "finetune-r16-e2")
    parser.add_argument("--adapter-dir", type=Path, default=None)
    parser.add_argument("--wsp-dir", type=Path, default=ROOT / "runs" / "wsp-edits")
    parser.add_argument("--allow-no-endpoint", action="store_true")
    parser.add_argument("--allow-dirty", action="store_true")
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="run the address scan over the text to be copied (staged in a temp folder, "
        "removed afterwards); builds nothing, exits 0 (clean) or 2 (refused)",
    )
    args = parser.parse_args(argv)

    traces_dir = args.traces or newest_examples(ROOT / "runs")
    if traces_dir is None:
        print("error: no runs/examples-* folder; run scripts/run_examples.py", file=sys.stderr)
        return 2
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
    benchmark_md, benchmark_html = benchmark.docs_paths()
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
        traces_dir=traces_dir,
        wsp_dir=args.wsp_dir,
        card=model_card.model_card(model_card.DEPLOYED_TAG, adapter_dir),
        study_file=server.study_results_path(),
        benchmark_file=benchmark.latest_path(ROOT / "runs"),
        benchmark_md=benchmark_md,
        benchmark_html=benchmark_html,
        commit=_git_commit(ROOT),
        secrets=_secrets(),
        allow_no_endpoint=args.allow_no_endpoint,
        allow_dirty=args.allow_dirty,
        dirty_files=dirty_code_files(ROOT),
        check_only=args.check_only,
        data_dir=Path(settings.data_dir),
        data_files=_git_data_files(ROOT),
    )
    try:
        manifest = build(args.out, inp)
    except SubmissionRefused as err:
        print(err, file=sys.stderr)
        return 2
    if args.check_only:
        print("check-only: address scan passed (nothing built)")
        return 0
    total = sum(f["size"] for s in _SECTIONS for f in manifest[s]["files"])
    print(f"submission built: {args.out} ({total / 1e6:.1f} MB)")
    for section in _SECTIONS:
        print(f"  {section}: {len(manifest[section]['files'])} files")
    print(f"  adapter sha256: {manifest['adapter']['adapter_sha256']}")
    if manifest["address_scan"] == "full":
        print("  address scan: passed")
    else:
        print("  address scan: partial (no remote endpoint configured)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
