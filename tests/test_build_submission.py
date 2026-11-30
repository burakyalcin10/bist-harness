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
    "harness_version": "2026-11-29-research",
}
STUDY_TEXT = json.dumps({"results": [{"ticker": "AAA", "cumulative_return_pct": 1.5}]})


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
    manifest = {
        "asr": {"model": "small"},
        "sources": {
            "A": {
                "media": {"sha256": "m", "url": "https://media.example.test/a.mp3"},
                "transcript": {"sha256": "t", "url": "https://pub.example.test/a"},
            }
        },
    }
    _w(speech / "manifest.json", json.dumps(manifest))
    transcript = {
        "source_id": "A",
        "language": "en",
        "wer": 0.05,
        "low_quality": False,
        "segment_start_s": 1.0,
        "segment_end_s": 9.0,
        "segments": [
            {"start_s": 1.0, "end_s": 4.0, "text": "Inflation fell."},
            {"start_s": 4.0, "end_s": 9.0, "text": "Rates stay."},
        ],
    }
    _w(speech / "transcripts/A.json", json.dumps(transcript))
    _w(speech / "reference/A.txt", "Reference words.")
    csv = _w(
        root / "approved.csv",
        "source_id,title,speaker,channel,page_url,published_at,meeting_date,language,rate_series\n"
        "A,Talk,Jane Doe,Some Podcast,https://pub.example.test/a,2024-05-22T09:31:00-04:00,"
        "2024-05-22,en,fed_target\n",
    )
    ds = _w(root / "data_sources.md", "# sources\n")
    traces = root / "traces"
    _w(traces / "E-01.trace.json", "{}")
    _w(traces / "summary.md", "s")
    _w(traces / "README.md", "r")
    _w(traces / "store.sqlite", b"sqlite")
    wsp = root / "wsp"
    _w(wsp / "arm-a/edits.safetensors", b"\x00edits")
    _w(wsp / "arm-a/session.md", "notes")
    study = _w(root / "runs/study-test-fixture.json", STUDY_TEXT)
    return bs.Inputs(
        study_file=study,
        repo=repo,
        code_files=["src/pkg/mod.py", "scripts/run.py", "README.md", "configs/qlora/r16-e2.toml"],
        finetune_dir=ft,
        run_dir=run,
        config_toml=repo / "configs/qlora/r16-e2.toml",
        adapter_dir=ad,
        speech_dir=speech,
        approved_csv=csv,
        kap_records=[
            {
                "ticker": "AAA",
                "subject": "s",
                "summary": "sum",
                "disclosure_index": "7",
                "url": "https://kap.example.test/7",
                "published_at": "2024-01-02",
                "category": "c",
                "topic": "t",
            }
        ],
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
        "rag/knowledge_base.json",
        "submission.json",
    ):
        assert (out / rel).is_file(), rel
    assert not (out / "wsp").exists()
    assert not (out / "adapter/tokenizer.json").exists()
    assert not (out / "traces/store.sqlite").exists()
    for section in ("code", "finetune", "adapter", "rag", "traces"):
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
    assert "on request" in m["wsp"]["note"]
    assert "30" in m["universe_note"]
    assert m["built_at"]
    assert m["rag"]["kap_records"] == 1


def test_wsp_is_listed_with_hashes_and_not_copied(inputs, tmp_path):
    out = tmp_path / "submission"
    m = bs.build(out, inputs)
    edits = inputs.wsp_dir / "arm-a" / "edits.safetensors"
    assert m["wsp"]["arms"] == [
        {
            "arm": "arm-a",
            "file": "edits.safetensors",
            "sha256": _sha(edits),
            "size": edits.stat().st_size,
        }
    ]
    assert "files" not in m["wsp"]
    assert not list(out.rglob("edits.safetensors")) and not (out / "wsp").exists()


def test_knowledge_base_json_has_documents_and_sources(inputs, tmp_path):
    out = tmp_path / "submission"
    m = bs.build(out, inputs)
    kb = json.loads((out / "rag/knowledge_base.json").read_text(encoding="utf-8"))
    docs = {d["doc_id"]: d for d in kb["documents"]}
    assert set(docs) == {"A:transcript", "A:reference", "KAP:AAA:7"}
    talk = docs["A:transcript"]
    assert talk["kind"] == "speech_transcript" and talk["text"] == "Inflation fell. Rates stay."
    assert talk["speaker"] == "Jane Doe" and talk["channel"] == "Some Podcast"
    assert talk["source_url"] == "https://pub.example.test/a" and talk["language"] == "en"
    assert talk["published_at"].startswith("2024-05-22")
    ref = docs["A:reference"]
    assert ref["kind"] == "speech_reference" and ref["text"] == "Reference words."
    kap = docs["KAP:AAA:7"]
    assert kap["kind"] == "kap_disclosure" and kap["text"] == "s\nsum"
    assert kap["source_url"] == "https://kap.example.test/7"
    assert kap["published_at"] == "2024-01-02"
    assert kb["sources"]["speech"]["asr"] == {"model": "small"}
    assert kb["sources"]["speech"]["recordings"]["A"]["media"]["sha256"] == "m"
    assert kb["sources"]["kap"]["records"] == 1
    entry = next(f for f in m["rag"]["files"] if f["path"] == "rag/knowledge_base.json")
    assert entry["sha256"] == _sha(out / "rag/knowledge_base.json")
    assert (out / "rag/kap_disclosures.json").is_file()  # the older files stay


def test_newest_examples_picks_the_latest_folder_by_name(tmp_path):
    runs = tmp_path / "runs"
    assert bs.newest_examples(runs) is None
    for name in ("examples-20261128T184221Z", "examples-20261129T010101Z", "other-1"):
        (runs / name).mkdir(parents=True)
    (runs / "examples-20261130T000000Z").write_text("a file, not a folder")
    assert bs.newest_examples(runs).name == "examples-20261129T010101Z"


def test_refuses_planted_address(inputs, tmp_path):
    _w(inputs.repo / "src/pkg/mod.py", f"URL = '{FAKE_URL}/v1'\n")
    out = tmp_path / "submission"
    with pytest.raises(bs.SubmissionRefused) as err:
        bs.build(out, inputs)
    assert "gateway.example.test" not in str(err.value)
    assert "src/pkg/mod.py" in str(err.value)
    assert not (out / "submission.json").exists()


def test_refuses_host_only_and_tailnet_and_cgnat_ip(inputs, tmp_path):
    for bad in (
        "GATEWAY.example.test",
        "box.tail1234" + bs.TAILNET_SUFFIX,
        "ip 100.101.102.103 here",
    ):
        _w(inputs.repo / "scripts/run.py", bad + "\n")
        with pytest.raises(bs.SubmissionRefused):
            bs.build(tmp_path / "submission", inputs)
    _w(inputs.repo / "scripts/run.py", "ip 100.200.1.1 or 8.8.8.8\n")  # outside 100.64/10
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


def test_refuses_private_ipv4_ranges(inputs, tmp_path):
    for bad in ("192.168.1.20", "10.1.2.3", "172.20.0.5"):
        _w(inputs.repo / "scripts/run.py", f"host = '{bad}'\n")
        with pytest.raises(bs.SubmissionRefused):
            bs.build(tmp_path / "submission", inputs)
    _w(inputs.repo / "scripts/run.py", "host = '127.0.0.1'\n")
    bs.build(tmp_path / "submission", inputs)


def test_no_endpoint_fails_closed_unless_allowed(inputs, tmp_path):
    inputs.secrets = []
    with pytest.raises(bs.SubmissionRefused) as err:
        bs.build(tmp_path / "submission", inputs)
    assert "--allow-no-endpoint" in str(err.value)
    assert not (tmp_path / "submission" / "submission.json").exists()
    inputs.allow_no_endpoint = True
    assert bs.build(tmp_path / "submission", inputs)["address_scan"] == "partial"


def test_full_scan_recorded(inputs, tmp_path):
    assert bs.build(tmp_path / "submission", inputs)["address_scan"] == "full"


def test_dirty_tree_refused_unless_allowed(inputs, tmp_path):
    inputs.dirty_files = ["src/pkg/mod.py"]
    with pytest.raises(bs.SubmissionRefused) as err:
        bs.build(tmp_path / "submission", inputs)
    assert "--allow-dirty" in str(err.value)
    inputs.allow_dirty = True
    assert bs.build(tmp_path / "submission", inputs)["code"]["dirty"] is True
    inputs.dirty_files = []
    assert bs.build(tmp_path / "submission", inputs)["code"]["dirty"] is False


def test_dirty_code_files_sees_tracked_changes_only(tmp_path):
    import subprocess

    repo = tmp_path / "r"
    _w(repo / "src/a.py", "1\n")
    _w(repo / "notes.txt", "n\n")

    def git(*args):
        base = ["git", "-c", "user.email=t@t", "-c", "user.name=t"]
        subprocess.run([*base, *args], cwd=repo, check=True, capture_output=True)

    git("init", "-q")
    git("add", ".")
    git("commit", "-q", "-m", "x")
    assert bs.dirty_code_files(repo) == []
    _w(repo / "notes.txt", "changed\n")
    _w(repo / "src/new.py", "untracked\n")
    assert bs.dirty_code_files(repo) == []
    _w(repo / "src/a.py", "2\n")
    assert bs.dirty_code_files(repo) == ["src/a.py"]


def test_version_strings_are_not_addresses_but_hosts_are(inputs, tmp_path):
    ok = ['version = "10.3.9.90"', '"version": "10.3.9.90"', "pkg==10.3.9.90", "x>=192.168.1.20"]
    _w(inputs.repo / "scripts/run.py", "\n".join(ok) + "\n")
    bs.build(tmp_path / "submission", inputs)
    for bad in ('host = "10.3.9.90"', "host=10.3.9.90", "see 10.3.9.90 (version = 1)"):
        _w(inputs.repo / "scripts/run.py", bad + "\n")
        with pytest.raises(bs.SubmissionRefused):
            bs.build(tmp_path / "submission", inputs)


def test_check_only_builds_nothing(inputs, tmp_path):
    out = tmp_path / "submission"
    inputs.check_only = True
    assert bs.build(out, inputs) == {}
    assert not out.exists()
    assert not (tmp_path / "submission.building").exists()
    _w(inputs.repo / "scripts/run.py", "host = '192.168.1.20'\n")
    with pytest.raises(bs.SubmissionRefused):
        bs.build(out, inputs)
    assert not out.exists()


def test_dirty_code_files_takes_new_path_of_a_rename(tmp_path):
    import subprocess

    repo = tmp_path / "r"
    _w(repo / "src/old.py", "1\n")

    def git(*args):
        base = ["git", "-c", "user.email=t@t", "-c", "user.name=t"]
        subprocess.run([*base, *args], cwd=repo, check=True, capture_output=True)

    git("init", "-q")
    git("add", ".")
    git("commit", "-q", "-m", "x")
    git("mv", "src/old.py", "src/new.py")
    assert bs.dirty_code_files(repo) == ["src/new.py"]


def test_cidr_notation_is_not_an_address(inputs, tmp_path):
    _w(inputs.repo / "scripts/run.py", 'NETS = ("100.64.0.0/10", "192.168.0.0/16")\n')
    bs.build(tmp_path / "submission", inputs)


def test_wheel_file_names_are_not_addresses(inputs, tmp_path):
    _w(inputs.repo / "scripts/run.py", "url = 'x/nvidia_curand_cu12-10.3.9.90-py3-none.whl'\n")
    bs.build(tmp_path / "submission", inputs)


CAUGHT = [
    "http://10.1.2.3/v1/chat",
    "user@10.1.2.3/",
    "host is 100.101.102.103.",
    'api_version = "100.101.102.103"',
    "endpoint_version: 100.101.102.103",
    "node-10.1.2.3",
    "x-10.1.2.3",
    "BASE_IP_10.1.2.3",
    "http://10.1.2.3:11434/api",
    "host=10.1.2.3",
    "'10.1.2.3'",
    "100.101.102.103 is the box",
    "ip=10.1.2.3/24/extra",
    "see http://192.168.1.20/24",
    "foo.10.1.2.3",
]
NOT_CAUGHT = [
    'version = "10.3.9.90"',
    '"version": "10.3.9.90"',
    "pkg==10.3.9.90",
    "pkg>=10.3.9.90",
    "pkg~=10.3.9.90",
    "nvidia_curand_cu12-10.3.9.90-py3-none-win_amd64.whl",
    "nvidia_curand_cu12-10.3.9.90.tar.gz",
    "ip=10.1.2.3/24",
    '"100.64.0.0/10"',
    "host = '127.0.0.1'",
    "build 10.1.2.3.4",
    "v 8.8.8.8 and 100.200.1.1",
]


@pytest.mark.parametrize("line", CAUGHT)
def test_scan_catches(line, tmp_path):
    _w(tmp_path / "f.txt", f"prefix\n{line}\nsuffix\n")
    with pytest.raises(bs.SubmissionRefused):
        bs._scan(tmp_path, ["gateway.example.test"])


@pytest.mark.parametrize("line", NOT_CAUGHT)
def test_scan_lets_through(line, tmp_path):
    _w(tmp_path / "f.txt", f"prefix\n{line}\nsuffix\n")
    bs._scan(tmp_path, ["gateway.example.test"])


def test_manifest_has_harness_version_and_reference_section(inputs, tmp_path):
    out = tmp_path / "submission"
    m = bs.build(out, inputs)
    assert m["harness_version"] == "2026-11-29-research"
    shipped = out / "reference" / "study-test-fixture.json"
    assert shipped.read_text(encoding="utf-8") == STUDY_TEXT
    assert m["reference"]["files"] == [
        {
            "path": "reference/study-test-fixture.json",
            "size": shipped.stat().st_size,
            "sha256": _sha(shipped),
        }
    ]
    assert json.loads((out / "submission.json").read_text(encoding="utf-8")) == m


def test_missing_study_file_refuses(inputs, tmp_path):
    out = tmp_path / "submission"
    inputs.study_file = tmp_path / "nope.json"
    with pytest.raises(bs.SubmissionRefused) as err:
        bs.build(out, inputs)
    assert "study" in str(err.value).lower()
    assert not (out / "submission.json").exists()
    inputs.study_file = None
    with pytest.raises(bs.SubmissionRefused):
        bs.build(out, inputs)
    inputs.check_only = True
    with pytest.raises(bs.SubmissionRefused):
        bs.build(out, inputs)


def test_scan_covers_the_study_file(inputs, tmp_path):
    _w(inputs.study_file, json.dumps({"note": f"see {FAKE_URL}"}))
    with pytest.raises(bs.SubmissionRefused) as err:
        bs.build(tmp_path / "submission", inputs)
    assert "reference/study-test-fixture.json" in str(err.value)
    assert "gateway.example.test" not in str(err.value)
    _w(inputs.study_file, json.dumps({"host": "192.168.1.20"}))
    with pytest.raises(bs.SubmissionRefused):
        bs.build(tmp_path / "submission", inputs)


BENCH_AT, BENCH_RUN = "2026-11-29T20:00:00+00:00", "runs/benchmark-x"


def _bench_doc(at: str = BENCH_AT, run: str = BENCH_RUN) -> str:
    return f"# benchmark\n- Run directory: {run}; experiment D.\n- Generated at {at}.\n"


def _benchmark_inputs(inputs, tmp_path):
    bench = {"groups": [], "generated_at": BENCH_AT, "run_dir": BENCH_RUN}
    inputs.benchmark_file = _w(tmp_path / "runs/benchmark-x/benchmark.json", json.dumps(bench))
    inputs.benchmark_md = _w(tmp_path / "docs/model-benchmark.md", _bench_doc())
    inputs.benchmark_html = _w(
        tmp_path / "docs/model-benchmark.html", f"<h1>benchmark</h1>\n<ul>{_bench_doc()}</ul>"
    )


@pytest.mark.parametrize(
    ("which", "doc"),
    [
        ("benchmark_md", _bench_doc(at="2026-11-29T18:00:00+00:00")),  # an older build
        ("benchmark_html", _bench_doc(at="2026-11-29T18:00:00+00:00")),
        ("benchmark_md", _bench_doc(run="runs/benchmark-other")),  # another run dir
        ("benchmark_html", _bench_doc(run="runs/benchmark-other")),
    ],
)
def test_benchmark_docs_of_another_build_refuse(inputs, tmp_path, which, doc):
    _benchmark_inputs(inputs, tmp_path)
    _w(getattr(inputs, which), doc)
    out = tmp_path / "submission"
    with pytest.raises(bs.SubmissionRefused) as err:
        bs.build(out, inputs)
    assert "--docs" in str(err.value) and BENCH_RUN in str(err.value)
    assert not (out / "submission.json").exists()
    inputs.check_only = True
    with pytest.raises(bs.SubmissionRefused):
        bs.build(out, inputs)


def test_benchmark_json_without_its_fingerprint_refuses(inputs, tmp_path):
    _benchmark_inputs(inputs, tmp_path)
    for bad in ('{"groups": []}', "[1, 2]", "{not json"):
        _w(inputs.benchmark_file, bad)
        with pytest.raises(bs.SubmissionRefused) as err:
            bs.build(tmp_path / "submission", inputs)
        assert "--docs" in str(err.value)


def test_submission_copies_benchmark_when_present(inputs, tmp_path):
    _benchmark_inputs(inputs, tmp_path)
    out = tmp_path / "submission"
    m = bs.build(out, inputs)
    names = ("benchmark.json", "model-benchmark.md", "model-benchmark.html")
    listed = {f["path"]: f for f in m["reference"]["files"]}
    for name in names:
        shipped = out / "reference" / "benchmark" / name
        assert shipped.is_file()
        entry = listed[f"reference/benchmark/{name}"]
        assert entry["sha256"] == _sha(shipped)
        assert entry["size"] == shipped.stat().st_size
    assert m["reference"]["benchmark"] == "reference/benchmark/benchmark.json"
    # the copies pass through the address scan
    _w(inputs.benchmark_md, _bench_doc() + f"see {FAKE_URL}")
    with pytest.raises(bs.SubmissionRefused) as err:
        bs.build(tmp_path / "submission2", inputs)
    assert "reference/benchmark/model-benchmark.md" in str(err.value)


def test_submission_without_benchmark_still_builds(inputs, tmp_path):
    out = tmp_path / "submission"
    m = bs.build(out, inputs)
    assert m["reference"]["benchmark"] is None
    assert not (out / "reference" / "benchmark").exists()
    inputs.benchmark_file = tmp_path / "missing.json"
    assert bs.build(tmp_path / "s2", inputs)["reference"]["benchmark"] is None


def test_benchmark_docs_optional(inputs, tmp_path):
    _benchmark_inputs(inputs, tmp_path)
    inputs.benchmark_md = tmp_path / "nope.md"
    inputs.benchmark_html = None
    out = tmp_path / "submission"
    m = bs.build(out, inputs)
    paths = [f["path"] for f in m["reference"]["files"]]
    assert "reference/benchmark/benchmark.json" in paths
    assert not any(p.endswith((".md", ".html")) for p in paths)


def _data_inputs(inputs, tmp_path):
    data = tmp_path / "data"
    _w(data / "snapshots/ACTIVE", "20261117-0722\n")
    _w(data / "snapshots/20261117-0722/THYAO.parquet", b"\x00prices")
    _w(data / "snapshots/20261117-0722/macro/policy.parquet", b"\x00macro")
    _w(data / "snapshots/20261117-0722/manifest.json", "{}")
    _w(data / "snapshots/old-snapshot/X.parquet", b"\x00old")  # not the active one
    _w(data / "cache/kap_reports/r.pdf", b"%PDF raw")  # the raw cache is never shipped
    _w(inputs.repo / "data/reference/universe.csv", "ticker\nTHYAO\n")  # tracked: in the repo
    inputs.data_dir = data
    inputs.data_files = ["data/reference/universe.csv"]
    return data


def test_the_active_snapshot_and_tracked_data_are_shipped(inputs, tmp_path):
    """A clean computer can answer questions from the package: code/ is a runnable checkout
    holding the active snapshot (every layer), its ACTIVE pointer and the tracked data files
    under code/data/, and the study file under code/runs/ (the code reads them from its root)."""
    _data_inputs(inputs, tmp_path)
    out = tmp_path / "submission"
    m = bs.build(out, inputs)
    code = out / "code"
    assert (code / "data/snapshots/ACTIVE").read_text(encoding="utf-8").strip() == "20261117-0722"
    assert (code / "data/snapshots/20261117-0722/THYAO.parquet").read_bytes() == b"\x00prices"
    assert (code / "data/snapshots/20261117-0722/macro/policy.parquet").is_file()
    assert (code / "data/reference/universe.csv").is_file()
    assert (code / "runs" / inputs.study_file.name).read_text(encoding="utf-8") == STUDY_TEXT
    assert not (code / "data/snapshots/old-snapshot").exists()
    assert not (code / "data/cache").exists()
    assert m["data"]["snapshot_id"] == "20261117-0722"
    paths = [f["path"] for f in m["data"]["files"]]
    assert "code/data/snapshots/20261117-0722/THYAO.parquet" in paths
    assert "code/data/snapshots/ACTIVE" in paths
    assert not any(f["path"].startswith("code/data/") for f in m["code"]["files"])


def test_without_a_data_dir_the_package_has_no_data_section(inputs, tmp_path):
    m = bs.build(tmp_path / "submission", inputs)
    assert m["data"]["files"] == [] and m["data"]["snapshot_id"] is None
    assert not (tmp_path / "submission" / "code" / "data").exists()


def test_no_shipped_code_file_holds_the_tailnet_suffix():
    """Every file the submission copies as code (``CODE_PATHS``: src/, scripts/, ...) is free
    of the tailnet suffix, which the address scan refuses; code that checks for it builds the
    string split (``TAILNET_SUFFIX``)."""
    needle = ".ts" + ".net"  # split so this test file does not hold it either
    assert bs.TAILNET_SUFFIX == needle
    hits = []
    for rel in bs.CODE_PATHS:
        base = bs.ROOT / rel
        files = [base] if base.is_file() else sorted(p for p in base.rglob("*") if p.is_file())
        for path in files:
            if "__pycache__" in path.parts or path.suffix.lower() in bs.BINARY_SUFFIXES:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            for number, line in enumerate(text.splitlines(), 1):
                if needle in line.lower():
                    hits.append(f"{path.relative_to(bs.ROOT).as_posix()}:{number}")
    assert hits == []
