"""The approved speech source list (K-106), frozen before any feature extraction.

Only the publisher's own hosts are accepted; YouTube and other platforms never are.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from bist_harness.config import REPO_ROOT

APPROVED_COLUMNS = (
    "source_id",
    "title",
    "speaker",
    "channel",
    "page_url",
    "media_url",
    "transcript_url",
    "published_at",
    "meeting_date",
    "language",
    "rate_series",
    "segment_start_s",
    "segment_end_s",
    "ref_start_words",
    "ref_end_words",
)
# Publisher hosts. The Federal Reserve Board and the TCMB were the first choice; neither
# serves a direct audio or video file, so the Richmond Fed podcast (its own site for the
# episode page and official transcript, its podcast host for the RSS enclosure) is used.
ALLOWED_HOSTS = (
    "www.federalreserve.gov",
    "www.tcmb.gov.tr",
    "www.richmondfed.org",
    "traffic.libsyn.com",
    "content.libsyn.com",  # where the podcast host redirects its enclosures
)
RATE_SERIES = ("fed_target", "policy_rate")
SPEECH_DIR = REPO_ROOT / "data" / "speech"
APPROVED_PATH = REPO_ROOT / "data" / "reference" / "approved_videos.csv"
_URL_COLUMNS = ("page_url", "media_url", "transcript_url")


@dataclass(frozen=True)
class Source:
    source_id: str
    title: str
    speaker: str
    channel: str
    page_url: str
    media_url: str
    transcript_url: str
    published_at: str
    meeting_date: str
    language: str
    rate_series: str
    segment_start_s: float
    segment_end_s: float
    ref_start_words: str
    ref_end_words: str


def _check_url(source_id: str, column: str, url: str) -> None:
    lowered = url.lower()
    if "youtube" in lowered or "youtu.be" in lowered:
        raise ValueError(f"{source_id}: {column} points at YouTube, which is never allowed")
    if urlparse(url).hostname not in ALLOWED_HOSTS:
        raise ValueError(f"{source_id}: {column} host is not an approved publisher host: {url}")


def load_sources(path: Path) -> dict[str, Source]:
    """Read and validate the approved list; any violation raises ``ValueError``."""
    with Path(path).open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = [name for name in APPROVED_COLUMNS if name not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"approved list is missing columns: {', '.join(missing)}")
        rows = list(reader)
    sources: dict[str, Source] = {}
    for number, row in enumerate(rows, 2):  # the header is line 1
        if any(value is None for value in row.values()) or None in row:
            raise ValueError(f"approved list line {number}: a cell is missing or extra")
        source_id = row["source_id"]
        if source_id in sources:
            raise ValueError(f"duplicate source_id {source_id}")
        for column in _URL_COLUMNS:
            _check_url(source_id, column, row[column])
        if row["rate_series"] not in RATE_SERIES:
            raise ValueError(f"{source_id}: rate_series must be one of {RATE_SERIES}")
        start, end = float(row["segment_start_s"]), float(row["segment_end_s"])
        if end <= start:
            raise ValueError(f"{source_id}: segment_end_s must be after segment_start_s")
        values = {name: row[name] for name in APPROVED_COLUMNS}
        values["segment_start_s"], values["segment_end_s"] = start, end
        sources[source_id] = Source(**values)
    return sources
