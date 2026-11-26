"""Speech features, rate-claim verification and the speech tool (EC-017b)."""

# ruff: noqa: E501

from __future__ import annotations

import json

import pandas as pd
import pytest

from bist_harness.errors import DataUnavailableError
from bist_harness.mcp_server import server
from bist_harness.speech import features, sources, verify
from bist_harness.speech.quality import LOW_QUALITY_WER
from bist_harness.tools.macro import CLAIM_GRACE_DAYS, ranges_around

from .golden_snapshot import SPEECH_SEGMENTS, speech_row, write_speech

FED = pd.DataFrame(
    {
        "effective_date": pd.to_datetime(["2024-07-27", "2024-09-19", "2024-11-08"]),
        "lower": [5.25, 4.75, 4.50],
        "upper": [5.50, 5.00, 4.75],
    }
)
POLICY = pd.DataFrame({"effective_date": pd.to_datetime(["2024-03-21"]), "rate": [50.0]})
RANGE = {
    "topic": "interest_rates",
    "unit": "percent",
    "kind": "range",
    "sentence": "we decided to lower the target range for the federal funds rate to 4-3/4 to 5 percent",
}
MEETING = "2024-09-18"


def check(claim, *, series="fed_target", table=FED, day=MEETING):
    return verify.verify_claim(claim, meeting_date=day, rate_series=series, table=table)


# --- ranges_around ---------------------------------------------------------------------
def test_ranges_around_returns_in_effect_and_within_two_days():
    assert CLAIM_GRACE_DAYS == 2
    assert ranges_around(FED, pd.Timestamp(MEETING)) == [(5.25, 5.5), (4.75, 5.0)]
    assert ranges_around(POLICY, pd.Timestamp("2024-06-01")) == [(50.0, 50.0)]
    assert ranges_around(FED.iloc[0:0], pd.Timestamp(MEETING)) == []


def test_ranges_around_edges_of_the_grace_window():
    assert ranges_around(FED, pd.Timestamp("2024-07-25")) == [(5.25, 5.5)]  # effective in 2 days
    assert ranges_around(FED, pd.Timestamp("2024-07-24")) == []  # 3 days: too far
    assert ranges_around(FED, pd.Timestamp("2024-09-19")) == [(4.75, 5.0)]  # no repeat


# --- verification ----------------------------------------------------------------------
def test_claim_matching_a_range_effective_within_two_days_is_verified():
    assert check({**RANGE, "lower": 4.75, "upper": 5.0}) == ("verified", "fed_target")


def test_claim_matching_the_range_in_effect_is_verified():  # "no change"
    assert check({**RANGE, "lower": 5.25, "upper": 5.5})[0] == "verified"


def test_claim_three_days_late_is_contradicted():
    late = FED.assign(effective_date=pd.to_datetime(["2024-07-27", "2024-09-21", "2024-11-08"]))
    assert check({**RANGE, "lower": 4.75, "upper": 5.0}, table=late) == (
        "contradicted",
        "fed_target",
    )


def test_a_projection_is_never_checked():
    claim = {
        **RANGE,
        "kind": "projection",
        "lower": 4.4,
        "upper": 4.4,
        "sentence": "the median projection for the federal funds rate is 4.4 percent",
    }
    assert check(claim) == ("unverifiable", None)


def test_non_rate_claim_is_unverifiable():
    claim = {
        "topic": "inflation",
        "unit": "percent",
        "kind": "level",
        "lower": 2.5,
        "upper": 2.5,
        "sentence": "inflation is running at 2.5 percent",
    }
    assert check(claim) == ("unverifiable", None)


def test_a_rate_sentence_without_a_rate_phrase_is_unverifiable():
    claim = {**RANGE, "lower": 4.75, "upper": 5.0, "sentence": "rates are at 4-3/4 to 5 percent"}
    assert check(claim)[0] == "unverifiable"


def test_without_the_rate_series_claims_are_unverifiable():
    claim = {**RANGE, "lower": 4.75, "upper": 5.0}
    assert check(claim, table=None) == ("unverifiable", None)
    assert check(claim, table=FED.iloc[0:0]) == ("unverifiable", None)
    assert check(claim, day="2020-01-01") == ("unverifiable", None)  # nothing known yet


def test_tcmb_claim_checks_the_policy_rate():
    claim = {
        "topic": "interest_rates",
        "unit": "percent",
        "kind": "level",
        "lower": 50.0,
        "upper": 50.0,
        "sentence": "we kept the policy rate at 50 percent",
    }
    kwargs = {"series": "policy_rate", "table": POLICY, "day": "2024-06-01"}
    assert check(claim, **kwargs) == ("verified", "policy_rate")
    assert check({**claim, "lower": 45.0, "upper": 45.0}, **kwargs)[0] == "contradicted"
    assert check({**claim, "kind": "range"}, **kwargs)[0] == "unverifiable"
    assert check(claim)[0] == "unverifiable"  # a level is not a Fed range


# --- features --------------------------------------------------------------------------
def test_parse_number_reads_fractions_and_decimals():
    assert features.parse_number("4-3/4") == 4.75
    assert features.parse_number("1/2") == 0.5
    assert features.parse_number("5") == 5.0
    assert features.parse_number("4.25") == 4.25
    assert features.parse_number("4 and 1/4") == 4.25


def test_numeric_claims_find_the_target_range_and_the_change():
    sents = [
        (
            612.0,
            "Today we decided to lower the target range for the federal funds rate by 1/2 percentage point to 4-3/4 to 5 percent.",
        )
    ]
    kinds = {(c["kind"], c["lower"], c["upper"], c["unit"]) for c in features.numeric_claims(sents)}
    assert kinds == {("range", 4.75, 5.0, "percent"), ("change", 0.5, 0.5, "percentage_point")}


def test_claim_fields_topic_and_projection():
    sents = [
        (10.0, "Inflation is running at 2.5 percent."),
        (20.0, "We raised the funds rate by 25 basis points."),
        (30.0, "The median projection for the federal funds rate is 4.4 percent."),
    ]
    inflation, bps, projection = features.numeric_claims(sents)
    assert (inflation["topic"], inflation["kind"]) == ("inflation", "level")
    assert inflation["lower"] == inflation["upper"] == 2.5
    assert (bps["topic"], bps["kind"], bps["unit"], bps["lower"]) == (
        "interest_rates",
        "change",
        "basis_points",
        25.0,
    )
    assert projection["kind"] == "projection"
    for claim in (inflation, bps, projection):
        assert set(claim) == {"at_s", "sentence", "topic", "kind", "unit", "lower", "upper"}
    long = [(1.0, "Inflation " + "x " * 300 + "is 2 percent.")]
    assert len(features.numeric_claims(long)[0]["sentence"]) <= features.SENTENCE_MAX_CHARS


def test_claim_time_is_its_segment_start():
    segments = [
        {"start_s": 5.0, "end_s": 9.0, "text": "Good evening. We lowered the rate"},
        {"start_s": 9.0, "end_s": 14.0, "text": "to 4 percent. The U.S. economy grew."},
    ]
    sents = features.sentences(segments)
    assert sents == [
        (5.0, "Good evening."),
        (5.0, "We lowered the rate to 4 percent."),
        (9.0, "The U.S. economy grew."),
    ]
    assert [c["at_s"] for c in features.numeric_claims(sents)] == [5.0]


def test_topics_count_mentions_and_first_time():
    sents = [
        (1.0, "Hello there."),
        (2.0, "Inflation is high and inflation expectations matter."),
        (3.0, "The labor market is strong."),
        (4.0, "Inflation again."),
    ]
    found = features.topics(sents)
    assert [t["topic"] for t in found] == ["inflation", "employment"]
    assert found[0] == {"topic": "inflation", "mentions": 3, "first_at_s": 2.0}
    assert list(features.TOPICS) == [
        "inflation",
        "employment",
        "interest_rates",
        "balance_sheet",
        "growth",
        "financial_stability",
    ]


def test_stance_is_labelled_heuristic():
    hawk = [(1.0, "Policy must stay restrictive and we may tighten. Easing is far off.")]
    dove = [(1.0, "We are easing and a rate cut is possible. Policy stays restrictive.")]
    flat = [(1.0, "Policy is restrictive. Easing may follow.")]
    assert features.stance(hawk)["stance"] == "hawkish"
    assert features.stance(dove)["stance"] == "dovish"
    result = features.stance(flat)
    assert (result["stance"], result["stance_method"]) == ("neutral", "heuristic lexicon")
    assert {t["term"] for t in result["hawkish_terms"]} == {"restrictive"}


def test_uncertainty_counts_terms_per_100_words():
    sents = [(1.0, "The outlook is uncertain and risks remain; it depends on data.")]
    assert features.uncertainty(sents, 50) == {
        "uncertainty_terms": 3,
        "uncertainty_per_100_words": 6.0,
    }
    assert features.uncertainty([], 0)["uncertainty_per_100_words"] == 0.0


# --- the tool --------------------------------------------------------------------------
@pytest.fixture
def speech(monkeypatch, tmp_path):
    """A speech list and transcripts under tmp; the macro series are the test frames."""
    csv_path, speech_dir = write_speech(tmp_path / "speech-data")
    monkeypatch.setattr(server, "APPROVED_VIDEOS", csv_path)
    monkeypatch.setattr(server, "SPEECH_DIR", speech_dir)
    # as in the golden snapshot: the cut to 4.75-5.00 is in force on the meeting day itself
    on_the_day = FED.assign(effective_date=pd.to_datetime(["2024-07-27", MEETING, "2024-11-08"]))
    series = {"fed_target": on_the_day, "policy_rate": POLICY}

    def load(name):
        if name not in series:
            raise DataUnavailableError(f"no {name}")
        return series[name]

    monkeypatch.setattr(server, "load_macro", load)
    return csv_path, speech_dir


def test_speech_tool_returns_metadata_topics_claims_stance_quality(speech):
    output = server.get_speech_features("VID-001")
    assert "error" not in output, output
    keys = (
        "source_id title speaker channel page_url media_url published_at meeting_date language "
        "segment_start_s segment_end_s words asr_wer asr_wer_threshold asr_low_quality stance "
        "stance_method hawkish_terms dovish_terms uncertainty_terms uncertainty_per_100_words "
        "context_only speech_id topics claims warnings snapshot_id adjustments_id layers_id "
        "data_source result_id"
    )
    for key in keys.split():
        assert key in output, key
    assert output["context_only"] is True
    assert output["asr_wer_threshold"] == LOW_QUALITY_WER
    assert output["asr_low_quality"] is False and output["warnings"] == []
    assert output["stance_method"] == "heuristic lexicon"
    assert len(output["speech_id"]) == 8
    claims = output["claims"]
    assert claims and all(c["verification"] for c in claims)
    status = {(c["lower"], c["upper"]): c["verification"] for c in claims if c["kind"] == "range"}
    assert status == {(4.75, 5.0): "verified", (5.25, 5.5): "contradicted"}
    inflation = [c for c in claims if c["topic"] == "inflation"]
    assert inflation[0]["verification"] == "unverifiable"
    assert inflation[0]["checked_against"] is None
    assert output["words"] == sum(len(s["text"].split()) for s in SPEECH_SEGMENTS)


def test_speech_output_is_deterministic(speech):
    first, second = server.get_speech_features("VID-001"), server.get_speech_features("VID-001")
    assert first == second and first["result_id"] == second["result_id"]


def test_without_the_fed_series_the_tool_warns_and_claims_are_unverifiable(speech, monkeypatch):
    def none(name):
        raise DataUnavailableError("no series")

    monkeypatch.setattr(server, "load_macro", none)
    output = server.get_speech_features("VID-001")
    assert {c["verification"] for c in output["claims"]} == {"unverifiable"}
    assert any(
        w.startswith("NO_RATE_SERIES:") and w.endswith("unverifiable.") for w in output["warnings"]
    )


def test_low_wer_adds_the_warning_exactly(speech):
    _, speech_dir = speech
    path = speech_dir / "transcripts" / "VID-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**data, "wer": 0.2, "low_quality": True}), encoding="utf-8")
    output = server.get_speech_features("VID-001")
    assert output["asr_low_quality"] is True
    assert output["warnings"] == [
        "LOW_TRANSCRIPT_QUALITY: Video transcript quality is low (WER 0.20 > 0.15 against the official transcript)."
    ]


def test_listed_source_without_transcript_is_data_unavailable(speech):
    csv_path, speech_dir = speech
    write_speech(
        csv_path.parent,
        rows=[speech_row(), speech_row("VID-002")],
        transcripts={"VID-001": {"segments": [], "wer": 0.0}},
    )
    assert server.get_speech_features("VID-002")["error"]["code"] == "DATA_UNAVAILABLE"
    path = speech_dir / "transcripts" / "VID-001.json"
    path.write_text("{not json", encoding="utf-8")
    assert server.get_speech_features("VID-001")["error"]["code"] == "DATA_UNAVAILABLE"
    path.write_text(json.dumps({"wer": 0.1}), encoding="utf-8")
    assert server.get_speech_features("VID-001")["error"]["code"] == "DATA_UNAVAILABLE"
    assert server.get_speech_features("VID-404")["error"]["code"] == "UNKNOWN_SOURCE"


def test_missing_empty_or_incomplete_list_is_data_unavailable(speech, tmp_path):
    csv_path, _ = speech
    expected = ("DATA_UNAVAILABLE", server.SPEECH_LIST_UNAVAILABLE)

    def error():
        out = server.get_speech_features("VID-001")["error"]
        return out["code"], out["message"]

    csv_path.write_text("source_id,title,speaker\nVID-001,a,b\n", encoding="utf-8")
    assert error() == expected  # the Task 2 columns are missing
    write_speech(tmp_path / "speech-data", rows=[])
    assert error() == expected  # header only
    csv_path.unlink()
    assert error() == expected  # no file


def test_tests_never_read_the_repo_speech_files():
    assert server.APPROVED_VIDEOS != sources.APPROVED_PATH
    assert server.SPEECH_DIR != sources.SPEECH_DIR
    assert sources.SPEECH_DIR not in server.SPEECH_DIR.parents
