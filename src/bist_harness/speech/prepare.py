"""Prepare the speech layer (EC-017a): download, reference text and local ASR.

    uv run --group speech python -m bist_harness.speech.prepare download [source_id ...]
    uv run --group speech python -m bist_harness.speech.prepare reference [source_id ...]
    uv run --group speech python -m bist_harness.speech.prepare transcribe [source_id ...]

Audio and transcript sources stay out of git (``data/speech/audio``, ``data/speech/pdf``);
the manifest (URL, bytes, SHA-256), the reference texts and the transcript JSONs are
committed. ASR is always local, on the CPU, with fixed settings (section 8.5). Nothing here
runs at question time and ``faster_whisper`` / ``pypdf`` are imported only inside the
functions that need them.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import httpx

from bist_harness.config import REPO_ROOT
from bist_harness.data.macro import USER_AGENT
from bist_harness.speech import quality, sources
from bist_harness.speech.sources import ALLOWED_HOSTS, SPEECH_DIR, Source

ASR_SETTINGS = {
    "model": "small",
    "device": "cpu",
    "compute_type": "int8",
    "beam_size": 5,
    "temperature": 0.0,
    "vad_filter": False,
    "cpu_threads": 4,
}
MODEL_DIR = REPO_ROOT / "models" / "faster-whisper"
AUDIO_DIR = SPEECH_DIR / "audio"
SOURCE_DIR = SPEECH_DIR / "pdf"  # the transcript as published (PDF or HTML); git-ignored
REFERENCE_DIR = SPEECH_DIR / "reference"
TRANSCRIPT_DIR = SPEECH_DIR / "transcripts"
MANIFEST_PATH = SPEECH_DIR / "manifest.json"

_PAGE_HEADER = re.compile(r"Page \d+ of \d+(?: Transcript of Press Conference)?")
_SPEAKER_LABEL = re.compile(r"(?<![\w.])[A-Z][A-Za-z.'-]+(?: [A-Z][A-Za-z.'-]+)?: ")


def fetch(url: str, dest: Path, *, get=httpx.get) -> dict:
    """Download one approved URL to ``dest``; return its URL, byte count and SHA-256."""
    host = urlparse(url).hostname
    lowered = url.lower()
    if "youtube" in lowered or "youtu.be" in lowered or host not in ALLOWED_HOSTS:
        raise ValueError(f"refusing to download from a host that is not approved: {url}")
    response = get(url, headers={"User-Agent": USER_AGENT}, timeout=120, follow_redirects=True)
    response.raise_for_status()
    data = response.content
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return {"url": url, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def cut_audio(src: Path, dest: Path, start_s: float, end_s: float) -> Path:
    """Cut ``[start_s, end_s]`` out of ``src`` as 16 kHz mono WAV with ffmpeg."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-ss", str(float(start_s)), "-t", str(float(end_s) - float(start_s)),
        "-i", str(src), "-ac", "1", "-ar", "16000", str(dest),
    ]  # fmt: skip
    subprocess.run(cmd, check=True)
    return dest


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def reference_span(text: str, start_words: str, end_words: str) -> str:
    """The official text from ``start_words`` to ``end_words``, both included.

    Page headers and speaker labels are removed and white space is collapsed first.
    """
    cleaned = _squash(_SPEAKER_LABEL.sub(" ", _PAGE_HEADER.sub(" ", _squash(text))))
    lowered = cleaned.lower()
    start = lowered.find(_squash(start_words).lower())
    if start < 0:
        raise ValueError(f"start phrase not found in the reference text: {start_words!r}")
    needle = _squash(end_words).lower()
    end = lowered.find(needle, start)
    if end < 0:
        raise ValueError(f"end phrase not found after the start phrase: {end_words!r}")
    return cleaned[start : end + len(needle)]


def reference_text(path: Path) -> str:
    """Plain text of a published transcript: a PDF (pypdf) or an HTML episode page."""
    path = Path(path)
    if path.suffix.lower() == ".pdf":
        from pypdf import PdfReader

        return _squash(" ".join(page.extract_text() or "" for page in PdfReader(path).pages))
    raw = path.read_text(encoding="utf-8", errors="replace")
    raw = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", raw)
    text = _squash(html.unescape(re.sub(r"<[^>]+>", " ", raw)))
    start = text.rfind("Transcript ")
    if start < 0:
        raise ValueError(f"no transcript heading found in {path.name}")
    start += len("Transcript ")
    end = text.find(" Topics ", start)
    if end < 0:
        end = text.find("Subscribe to Email Alerts", start)
    if end < 0:
        end = len(text)
    return text[start:end]


def model_revision(root: Path = MODEL_DIR) -> str | None:
    """Folder name under ``snapshots/`` of the downloaded model (its Hugging Face revision)."""
    snapshots = sorted(Path(root).glob("models--*/snapshots/*"))
    return snapshots[-1].name if snapshots else None


def load_model():
    """The WhisperModel built from ``ASR_SETTINGS`` (downloads into ``models/`` once)."""
    from faster_whisper import WhisperModel

    return WhisperModel(
        ASR_SETTINGS["model"],
        device=ASR_SETTINGS["device"],
        compute_type=ASR_SETTINGS["compute_type"],
        cpu_threads=ASR_SETTINGS["cpu_threads"],
        download_root=str(MODEL_DIR),
    )


def transcribe(audio: Path, *, language: str, model=None) -> list[dict]:
    """Local faster-whisper run with the fixed settings; times are within the audio."""
    if model is None:
        model = load_model()
    pieces, _info = model.transcribe(
        str(audio),
        language=language,
        beam_size=ASR_SETTINGS["beam_size"],
        temperature=ASR_SETTINGS["temperature"],
        vad_filter=ASR_SETTINGS["vad_filter"],
    )
    return [
        {"start_s": round(p.start, 2), "end_s": round(p.end, 2), "text": p.text.strip()}
        for p in pieces
    ]


def asr_info() -> dict:
    """The ASR settings plus the library version and model revision that produced a run."""
    from importlib.metadata import version

    return {
        **ASR_SETTINGS,
        "faster_whisper": version("faster-whisper"),
        "model_revision": model_revision(),
    }


def transcript_record(source: Source, segments: list[dict], *, reference: str, asr: dict) -> dict:
    """The committed transcript JSON: absolute video seconds, WER and the quality flag."""
    offset = source.segment_start_s
    absolute = [
        {
            "start_s": round(offset + s["start_s"], 2),
            "end_s": round(offset + s["end_s"], 2),
            "text": s["text"],
        }
        for s in segments
    ]
    score = quality.wer(reference, " ".join(s["text"] for s in segments))
    return {
        "source_id": source.source_id,
        "language": source.language,
        "segment_start_s": source.segment_start_s,
        "segment_end_s": source.segment_end_s,
        "segments": absolute,
        "wer": round(score, 4),
        "reference_words": len(quality.normalise_words(reference)),
        "low_quality": score > quality.LOW_QUALITY_WER,
        "asr": asr,
    }


def _dump(path: Path, payload) -> None:
    text = json.dumps(payload, indent=1, sort_keys=True, ensure_ascii=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _load_manifest() -> dict:
    if MANIFEST_PATH.is_file():
        return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    return {"sources": {}}


def _suffix(url: str, default: str) -> str:
    return Path(urlparse(url).path).suffix or default


def _select(all_sources: dict[str, Source], ids: list[str]) -> list[Source]:
    unknown = [i for i in ids if i not in all_sources]
    if unknown:
        raise SystemExit(f"unknown source_id: {', '.join(unknown)}")
    return [all_sources[i] for i in ids] if ids else list(all_sources.values())


def _audio_path(source: Source) -> Path:
    return AUDIO_DIR / f"{source.source_id}{_suffix(source.media_url, '.mp3')}"


def _transcript_source_path(source: Source) -> Path:
    return SOURCE_DIR / f"{source.source_id}{_suffix(source.transcript_url, '.html')}"


def _cmd_download(chosen: list[Source]) -> None:
    manifest = _load_manifest()
    for source in chosen:
        entry = manifest["sources"].setdefault(source.source_id, {})
        entry["media"] = fetch(source.media_url, _audio_path(source))
        entry["transcript"] = fetch(source.transcript_url, _transcript_source_path(source))
        entry["downloaded_on"] = date.today().isoformat()
        print(f"{source.source_id}: {entry['media']['bytes']} audio bytes")
    _dump(MANIFEST_PATH, manifest)


def _cmd_reference(chosen: list[Source]) -> None:
    manifest = _load_manifest()
    for source in chosen:
        text = reference_text(_transcript_source_path(source))
        path = REFERENCE_DIR / f"{source.source_id}.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8", newline="\n")
        span = reference_span(text, source.ref_start_words, source.ref_end_words)
        manifest["sources"].setdefault(source.source_id, {})["reference"] = {
            "words_total": len(quality.normalise_words(text)),
            "words_in_segment": len(quality.normalise_words(span)),
        }
        print(f"{source.source_id}: {len(span.split())} words in the segment")
    _dump(MANIFEST_PATH, manifest)


def _cmd_transcribe(chosen: list[Source]) -> None:
    model = load_model()
    asr = asr_info()
    manifest = _load_manifest()
    manifest["asr"] = asr
    for source in chosen:
        wav = AUDIO_DIR / f"{source.source_id}.wav"
        cut_audio(_audio_path(source), wav, source.segment_start_s, source.segment_end_s)
        segments = transcribe(wav, language=source.language, model=model)
        reference = reference_span(
            (REFERENCE_DIR / f"{source.source_id}.txt").read_text(encoding="utf-8"),
            source.ref_start_words,
            source.ref_end_words,
        )
        record = transcript_record(source, segments, reference=reference, asr=asr)
        _dump(TRANSCRIPT_DIR / f"{source.source_id}.json", record)
        flag = "LOW QUALITY" if record["low_quality"] else "ok"
        print(f"{source.source_id}: WER {record['wer']:.4f} ({flag}), {len(segments)} segments")
    _dump(MANIFEST_PATH, manifest)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    commands = {
        "download": _cmd_download,
        "reference": _cmd_reference,
        "transcribe": _cmd_transcribe,
    }
    if not args or args[0] not in commands:
        print("usage: prepare.py download|reference|transcribe [source_id ...]", file=sys.stderr)
        return 2
    chosen = _select(sources.load_sources(sources.APPROVED_PATH), args[1:])
    commands[args[0]](chosen)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
