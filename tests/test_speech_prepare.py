"""Speech preparation (EC-017a): sources, WER, fetch, reference span, fake-Whisper ASR."""

from __future__ import annotations

import csv
import hashlib
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from bist_harness.speech import prepare, quality, sources

GOOD = {
    "source_id": "RICH-20241204",
    "title": "Will Interest Rates Remain Elevated?",
    "speaker": "Felipe Schwartzman",
    "channel": "Federal Reserve Bank of Richmond, Speaking of the Economy (podcast)",
    "page_url": "https://www.richmondfed.org/podcasts/x",
    "media_url": "https://traffic.libsyn.com/clean/secure/speakingoftheeconomy/x.mp3",
    "transcript_url": "https://www.richmondfed.org/podcasts/x",
    "published_at": "2024-12-04T08:00:00-05:00",
    "meeting_date": "2024-12-04",
    "language": "en",
    "rate_series": "fed_target",
    "segment_start_s": "60",
    "segment_end_s": "300",
    "ref_start_words": "good afternoon",
    "ref_end_words": "thank you",
}


def _write_csv(path: Path, rows: list[dict], columns=sources.APPROVED_COLUMNS) -> Path:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(columns), extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return path


class FakeWhisper:
    def __init__(self, segments):
        self._segments = segments
        self.kwargs = None
        self.audio = None

    def transcribe(self, audio, **kwargs):
        self.audio, self.kwargs = audio, kwargs
        items = [SimpleNamespace(start=a, end=b, text=t) for a, b, t in self._segments]
        return iter(items), SimpleNamespace(language=kwargs.get("language"))


def test_wer_counts_word_edits():
    assert quality.wer("The rate is 5 percent.", "the rate is 5 percent") == 0.0
    assert quality.wer("a b c d e", "a b x d e") == 0.2
    with pytest.raises(ValueError):
        quality.wer("", "anything")


def test_normalise_words_handles_quotes_dashes_and_punctuation():
    text = "It’s “4-1/4” — to 4-1/2, percent."
    assert quality.normalise_words(text) == ["it", "s", "4-1/4", "to", "4-1/2", "percent"]
    assert quality.LOW_QUALITY_WER == 0.15


def test_load_sources_accepts_a_good_row(tmp_path):
    loaded = sources.load_sources(_write_csv(tmp_path / "a.csv", [GOOD]))
    src = loaded["RICH-20241204"]
    assert src.segment_start_s == 60.0 and src.segment_end_s == 300.0
    assert src.rate_series == "fed_target"


def test_load_sources_rejects_youtube_and_foreign_hosts(tmp_path):
    for bad in (
        "https://www.youtube.com/watch?v=x",
        "https://youtu.be/x",
        "https://example.com/a.mp4",
    ):
        path = _write_csv(tmp_path / "b.csv", [{**GOOD, "media_url": bad}])
        with pytest.raises(ValueError):
            sources.load_sources(path)


def test_load_sources_rejects_structural_errors(tmp_path):
    path = _write_csv(tmp_path / "c.csv", [GOOD], columns=sources.APPROVED_COLUMNS[:-1])
    with pytest.raises(ValueError, match="missing"):
        sources.load_sources(path)
    with pytest.raises(ValueError, match="duplicate"):
        sources.load_sources(_write_csv(tmp_path / "d.csv", [GOOD, GOOD]))
    backwards = {**GOOD, "segment_end_s": "60"}
    with pytest.raises(ValueError, match="segment_end_s"):
        sources.load_sources(_write_csv(tmp_path / "e.csv", [backwards]))
    with pytest.raises(ValueError, match="rate_series"):
        sources.load_sources(_write_csv(tmp_path / "f.csv", [{**GOOD, "rate_series": "cpi"}]))


def test_fetch_refuses_unknown_hosts_and_records_size_and_hash(tmp_path):
    calls = []

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        return SimpleNamespace(content=b"abc", raise_for_status=lambda: None)

    dest = tmp_path / "sub" / "a.bin"
    info = prepare.fetch(GOOD["media_url"], dest, get=fake_get)
    assert info == {
        "url": GOOD["media_url"],
        "bytes": 3,
        "sha256": hashlib.sha256(b"abc").hexdigest(),
    }
    assert dest.read_bytes() == b"abc"
    assert calls[0][1]["headers"]["User-Agent"]
    for bad in ("https://www.youtube.com/watch?v=x", "https://example.com/a.mp3"):
        with pytest.raises(ValueError):
            prepare.fetch(bad, tmp_path / "x", get=fake_get)
    assert len(calls) == 1


def test_reference_span_is_inclusive_and_drops_page_headers():
    text = (
        "Intro words here. Page 2 of 9 Transcript of Press Conference\n"
        "Good afternoon. Sablik: The committee  decided\nto hold the rate. Page 3 of 9 "
        "Transcript of Press Conference Thank you very much. Later words."
    )
    span = prepare.reference_span(
        text, "Good afternoon", "thank you very much", speakers=("Tim Sablik",)
    )
    assert span == "Good afternoon. The committee decided to hold the rate. Thank you very much."


def test_reference_span_strips_only_known_speaker_labels():
    text = "Start here. Tim Sablik: Note: rates matter. Sablik: Guest Person: ok. End here."
    span = prepare.reference_span(
        text, "start here", "end here", speakers=("Tim Sablik", "Guest Person")
    )
    assert span == "Start here. Note: rates matter. ok. End here."
    unlabelled = prepare.reference_span("Start. Note: x. End.", "start", "end")
    assert unlabelled == "Start. Note: x. End."


def test_reference_span_matches_whole_words_only():
    text = "the rates were low. rate cuts came later. the end of it"
    assert prepare.reference_span(text, "rate cuts", "end of") == "rate cuts came later. the end of"
    with pytest.raises(ValueError):
        prepare.reference_span("overrate cuts here and the end", "rate cuts", "end")
    with pytest.raises(ValueError):
        prepare.reference_span("rate cuts here and the endless", "rate cuts", "end")


def test_reference_span_missing_phrase_raises():
    with pytest.raises(ValueError):
        prepare.reference_span("alpha beta gamma", "alpha", "omega")
    with pytest.raises(ValueError):
        prepare.reference_span("alpha beta gamma", "zeta", "gamma")


def test_fetch_checks_the_final_host_and_every_redirect_hop(tmp_path):
    def response(final, hops=()):
        return SimpleNamespace(
            content=b"abc",
            url=final,
            history=[SimpleNamespace(url=h) for h in hops],
            raise_for_status=lambda: None,
        )

    ok = response("https://content.libsyn.com/p/a.mp3", ["https://traffic.libsyn.com/a.mp3"])
    assert prepare.fetch(GOOD["media_url"], tmp_path / "ok", get=lambda *a, **k: ok)["bytes"] == 3
    for bad in (
        response("https://evil.example.net/a.mp3"),
        response("https://content.libsyn.com/a.mp3", ["https://evil.example.net/x"]),
    ):
        with pytest.raises(ValueError, match="redirect"):
            prepare.fetch(GOOD["media_url"], tmp_path / "bad", get=lambda *a, _r=bad, **k: _r)
    assert not (tmp_path / "bad").exists()


def test_check_reference_hash_refuses_a_changed_reference(tmp_path):
    ref = tmp_path / "r.txt"
    ref.write_text("official text\n", encoding="utf-8", newline="\n")
    sha = hashlib.sha256(ref.read_bytes()).hexdigest()
    manifest = {"sources": {"S1": {"reference": {"sha256": sha}}}}
    assert prepare.read_reference("S1", ref, manifest) == "official text\n"
    ref.write_text("edited text\n", encoding="utf-8", newline="\n")
    with pytest.raises(ValueError, match="SHA-256"):
        prepare.read_reference("S1", ref, manifest)
    with pytest.raises(ValueError, match="SHA-256"):
        prepare.read_reference("S2", ref, manifest)


def test_transcribe_uses_the_fixed_settings():
    fake = FakeWhisper(segments=[(0.0, 2.5, " Good afternoon.")])
    out = prepare.transcribe(Path("a.wav"), language="en", model=fake)
    assert fake.kwargs == {
        "language": "en",
        "beam_size": 5,
        "temperature": 0.0,
        "vad_filter": False,
    }
    assert out == [{"start_s": 0.0, "end_s": 2.5, "text": "Good afternoon."}]
    assert prepare.ASR_SETTINGS["device"] == "cpu"
    assert prepare.ASR_SETTINGS["compute_type"] == "int8"


def _source(**overrides) -> sources.Source:
    values = {**GOOD, **overrides}
    values["segment_start_s"] = float(values["segment_start_s"])
    values["segment_end_s"] = float(values["segment_end_s"])
    return sources.Source(**values)


def test_transcript_record_uses_absolute_times_and_flags_low_quality():
    source = _source(segment_start_s="600", segment_end_s="900")
    reference = " ".join(f"w{i}" for i in range(20))
    asr = {"model": "small"}

    def record(wrong: int):
        words = ["x" if i < wrong else f"w{i}" for i in range(20)]
        segs = [{"start_s": 0.0, "end_s": 2.5, "text": " ".join(words)}]
        return prepare.transcript_record(source, segs, reference=reference, asr=asr)

    four = record(4)  # WER 0.20
    assert four["segments"][0]["start_s"] == 600.0
    assert four["segments"][0]["end_s"] == 602.5
    assert four["wer"] == 0.2 and four["low_quality"] is True
    three = record(3)  # WER 0.15: the threshold itself is not low quality
    assert three["wer"] == 0.15 and three["low_quality"] is False
    assert three["reference_words"] == 20
    assert three["segment_start_s"] == 600.0 and three["segment_end_s"] == 900.0
    assert three["asr"] == asr and three["source_id"] == "RICH-20241204"


def test_model_revision_reads_the_snapshot_folder(tmp_path):
    snap = tmp_path / "models--Systran--faster-whisper-small" / "snapshots" / "abc123"
    snap.mkdir(parents=True)
    assert prepare.model_revision(tmp_path) == "abc123"
    assert prepare.model_revision(tmp_path / "nowhere") is None


def test_cut_audio_builds_a_16khz_mono_ffmpeg_call(tmp_path, monkeypatch):
    seen = {}

    def fake_run(cmd, **kwargs):
        seen["cmd"] = cmd
        Path(cmd[-1]).write_bytes(b"RIFF")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(prepare.subprocess, "run", fake_run)
    out = prepare.cut_audio(tmp_path / "a.mp3", tmp_path / "o" / "a.wav", 60.0, 300.0)
    cmd = seen["cmd"]
    assert out.exists() and cmd[0] == "ffmpeg"
    assert cmd[cmd.index("-ar") + 1] == "16000" and cmd[cmd.index("-ac") + 1] == "1"
    assert cmd[cmd.index("-ss") + 1] == "60.0" and cmd[cmd.index("-t") + 1] == "240.0"


def test_importing_speech_loads_no_asr_library():
    code = (
        "import sys, bist_harness.speech.prepare, bist_harness.speech.sources;"
        "bad = [m for m in ('faster_whisper', 'ctranslate2', 'pypdf') if m in sys.modules];"
        "sys.exit(1 if bad else 0)"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_reference_text_reads_an_episode_page_transcript(tmp_path):
    page = tmp_path / "ep.html"
    page.write_text(
        "<html><script>var Transcript = 1;</script><nav><a>Transcript</a></nav>"
        "<h2>Transcript</h2><p>Tim Sablik: Hello there.</p><p>Guest: Rates &amp; more.</p>"
        "<div>Topics Trade</div><footer>Subscribe to Email Alerts</footer></html>",
        encoding="utf-8",
    )
    text = prepare.reference_text(page)
    assert text == "Tim Sablik: Hello there. Guest: Rates & more."
    page.write_text("<p>nothing here</p>", encoding="utf-8")
    with pytest.raises(ValueError):
        prepare.reference_text(page)
