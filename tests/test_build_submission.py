"""The submission package builder: layout, hashes, manifest, and the address scan."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "build_submission.py"
spec = importlib.util.spec_from_file_location("build_submission", SCRIPT)
bs = importlib.util.module_from_spec(spec)
sys.modules["build_submission"] = bs
spec.loader.exec_module(bs)

FAKE_URL = "https://gateway.example.test"
CARD = {
    "tag": "bist-r16-e2",
    "base_model": "Qwen/Qwen3.5-9B",
    "base_revision": "rev123",
    "adapter_sha256": "x",
    "source": "https://huggingface.co/Qwen/Qwen3.5-9B",
    "method": {"name": "QLoRA"},
}


def _w(path: Path, text: str | bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def inputs(tmp_path):
    root = tmp_path / "in"
    repo = root / "repo"
    _w(repo / "src/pkg/mod.py", "x = 1\n")
    _w(repo / "scripts/run.py", "print('hi')\n")
    _w(repo / "README.md", "# readme\n")
    _w(repo / "configs/qlora/r16-e2.toml", "rank = 16\n")
    ft = root / "finetune"
    for name, n in (("train", 3), ("val", 2), ("test", 1)):
        _w(ft / f"{name}.jsonl", "".join(json.dumps({"i": i}) + "\n" for i in range(n)))
    _w(ft / "manifest.json", "{}")
    _w(ft / "qc.json", "{}")
    run = root / "run"
    _w(run / "run.json", json.dumps({"config": {"rank": 16, "learning_rate": 0.0002}}))
    _w(run / "loss.csv", "step,loss\n1,0.5\n")
    ad = root / "adapter"
    _w(ad / "adapter_model.safetensors", b"\x00\x01binary-weights")
    _w(ad / "adapter_config.json", "{}")
    _w(ad / "tokenizer.json", "{}")
    speech = root / "speech"
    _w(speech / "manifest.json", "{}")
    _w(speech / "transcripts/A.json", "{}")
    _w(speech / "reference/A.txt", "words")
    csv = _w(root / "approved.csv", "source_id,title\nA,Talk\n")
    ds = _w(root / "data_sources.md", "# sources\n")
    traces = root / "traces"
    _w(traces / "E-01.trace.json", "{}")
    _w(traces / "summary.md", "s")
    _w(traces / "README.md", "r")
    _w(traces / "store.sqlite", b"sqlite")
    wsp = root / "wsp"
    _w(wsp / "arm-a/edits.safetensors", b"\x00edits")
    _w(wsp / "arm-a/session.md", "notes")
    return bs.Inputs(
        repo=repo,
        code_files=["src/pkg/mod.py", "scripts/run.py", "README.md", "configs/qlora/r16-e2.toml"],
        finetune_dir=ft,
        run_dir=run,
        config_toml=repo / "configs/qlora/r16-e2.toml",
        adapter_dir=ad,
        speech_dir=speech,
        approved_csv=csv,
        kap_records=[{"ticker": "AAA", "subject": "s"}],
        data_sources_md=ds,
        traces_dir=traces,
        wsp_dir=wsp,
        card=CARD,
        commit="abc1234",
        secrets=[FAKE_URL, "gateway.example.test"],
    )


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_layout_and_hashes(inputs, tmp_path):
    out = tmp_path / "submission"
    manifest = bs.build(out, inputs)
    for rel in (
        "code/src/pkg/mod.py",
        "finetune/train.jsonl",
        "finetune/config.toml",
        "finetune/run.json",
        "adapter/adapter_model.safetensors",
        "adapter/adapter_config.json",
        "rag/speech/manifest.json",
        "rag/speech/transcripts/A.json",
        "rag/approved_videos.json",
        "rag/kap_disclosures.json",
        "traces/E-01.trace.json",
        "wsp/arm-a/edits.safetensors",
        "submission.json",
    ):
        assert (out / rel).is_file(), rel
    assert not (out / "adapter/tokenizer.json").exists()
    assert not (out / "traces/store.sqlite").exists()
    for section in ("code", "finetune", "adapter", "rag", "traces", "wsp"):
        for entry in manifest[section]["files"]:
            copied = out / entry["path"]
            assert entry["sha256"] == _sha(copied)
            assert entry["size"] == copied.stat().st_size
    assert json.loads((out / "submission.json").read_text(encoding="utf-8")) == manifest


def test_manifest_fields(inputs, tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "LARGE_BYTES", 10)
    m = bs.build(tmp_path / "submission", inputs)
    assert m["code"]["git_commit"] == "abc1234"
    assert m["finetune"]["record_counts"] == {"train": 3, "val": 2, "test": 1}
    assert m["finetune"]["hyperparameters"]["rank"] == 16
    assert m["adapter"]["base_model"] == {
        "name": "Qwen/Qwen3.5-9B",
        "revision": "rev123",
        "source": "https://huggingface.co/Qwen/Qwen3.5-9B",
    }
    adapter_file = next(
        f for f in m["adapter"]["files"] if f["path"].endswith("adapter_model.safetensors")
    )
    assert m["adapter"]["adapter_sha256"] == adapter_file["sha256"]
    assert "only" in m["adapter"]["note"].lower()
    assert m["adapter"]["large_files"]
    assert "descriptive demonstration" in m["traces"]["label"]
    assert "side experiment" in m["wsp"]["label"]
    assert "30" in m["universe_note"]
    assert m["built_at"]
    assert m["rag"]["kap_records"] == 1


def test_refuses_planted_address(inputs, tmp_path):
    _w(inputs.repo / "src/pkg/mod.py", f"URL = '{FAKE_URL}/v1'\n")
    out = tmp_path / "submission"
    with pytest.raises(bs.SubmissionRefused) as err:
        bs.build(out, inputs)
    assert "gateway.example.test" not in str(err.value)
    assert "src/pkg/mod.py" in str(err.value)
    assert not (out / "submission.json").exists()


def test_refuses_host_only_and_tailnet_and_cgnat_ip(inputs, tmp_path):
    for bad in ("GATEWAY.example.test", "box.tail1234.ts.net", "ip 100.101.102.103 here"):
        _w(inputs.repo / "scripts/run.py", bad + "\n")
        with pytest.raises(bs.SubmissionRefused):
            bs.build(tmp_path / "submission", inputs)
    _w(inputs.repo / "scripts/run.py", "ip 100.200.1.1 or 10.0.0.1\n")  # outside 100.64/10
    bs.build(tmp_path / "submission", inputs)


def test_binary_files_skipped_by_scan_but_hashed(inputs, tmp_path):
    _w(inputs.adapter_dir / "adapter_model.safetensors", FAKE_URL.encode() + b"\x00\xff")
    m = bs.build(tmp_path / "submission", inputs)
    entry = next(f for f in m["adapter"]["files"] if f["path"].endswith(".safetensors"))
    assert entry["sha256"] == _sha(tmp_path / "submission" / entry["path"])


def test_refusal_in_generated_kap_json(inputs, tmp_path):
    inputs.kap_records = [{"ticker": "AAA", "subject": f"see {FAKE_URL}"}]
    with pytest.raises(bs.SubmissionRefused):
        bs.build(tmp_path / "submission", inputs)


def test_rebuild_replaces_output_and_keeps_readme(inputs, tmp_path):
    out = tmp_path / "submission"
    _w(out / "README.md", "keep")
    _w(out / "old/stale.txt", "x")
    bs.build(out, inputs)
    assert (out / "README.md").read_text(encoding="utf-8") == "keep"
    assert not (out / "old").exists()
