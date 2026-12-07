"""The answer report (``cli.report``): plain text to paste and a short print page / PDF, both
built from the stored view of one analysis without rewriting its text."""

from __future__ import annotations

import json
from pathlib import Path

from bist_harness.cli import report

VIEW = {
    "analysis_id": "AN-abc123",
    "question": "10.06.2026 itibarıyla ASELS için kanıt setini ver.",
    "today": "2026-11-28",
    "data_until": "2026-11-13",
    "model": "bist-r16-e2",
    "outcome": "WATCH",
    "intent": {"ticker": "ASELS", "language": "tr"},
    "answer": [
        [
            {"t": "S1: ASELS getirisi %12,50 oldu. "},
            {"e": "E2", "committed": True, "card_id": None},
        ],
        [
            {"t": "S2: Yargı satırı "},
            {"e": "E5", "committed": True, "card_id": None},
            {"e": "E1", "committed": True, "card_id": None},
        ],
        [{"t": "Yalnızca geçmiş veriye dayalı kanıt; gelecekteki getiri için garanti yoktur."}],
    ],
    "gate": {
        "status": "PASS_WITH_WARNINGS",
        "warnings": ["Few trades: the result is not reliable."],
        "blocks": [],
    },
    "evidence": [
        {"label": "E1", "committed": True, "sentence": "Birinci cümle.", "tool": "window_stats"},
        {"label": "E2", "committed": True, "sentence": "İkinci cümle.", "tool": "window_stats"},
        {
            "label": "E3",
            "committed": False,
            "sentence": "Atıfsız cümle.",
            "tool": "indicator_values",
        },
        {"label": "E5", "committed": True, "sentence": "Beşinci cümle.", "tool": "scan_events"},
    ],
}


def test_the_text_keeps_the_answer_word_for_word_without_the_terminal_frame():
    text = report.report_text(VIEW)
    assert "S1: ASELS getirisi %12,50 oldu. [E2]" in text
    assert "Yalnızca geçmiş veriye dayalı kanıt; gelecekteki getiri için garanti yoktur." in text
    assert "│" not in text and "┌" not in text


def test_badges_next_to_each_other_read_as_one_citation():
    assert "S2: Yargı satırı [E5, E1]" in report.report_text(VIEW)


def test_the_text_names_the_outcome_gate_warnings_model_and_analysis_id():
    text = report.report_text(VIEW)
    for part in ("WATCH", "ASELS", "PASS_WITH_WARNINGS", "Few trades", "bist-r16-e2", "AN-abc123"):
        assert part in text
    assert VIEW["question"] in text


def test_only_cited_evidence_is_listed_in_citation_order_and_the_rest_is_counted():
    text = report.report_text(VIEW)
    e2, e5, e1 = (text.index(f"E{n} · ") for n in (2, 5, 1))
    assert e2 < e5 < e1
    assert "Atıfsız cümle." not in text
    assert "1 kanıt satırı daha kayıtta" in text.split("E1 · ", 1)[1]  # after the list


def test_an_english_view_gets_english_headings():
    view = {**VIEW, "intent": {"ticker": "ASELS", "language": "en"}}
    text = report.report_text(view)
    assert "Question" in text and "Soru" not in text


def test_a_view_without_gate_or_evidence_still_reports_its_answer():
    view = {
        "analysis_id": "AN-oos",
        "question": "Who runs THYAO?",
        "model": "bist-r16-e2",
        "outcome": "OUT_OF_SCOPE",
        "intent": {"language": "en"},
        "answer": [[{"t": "This question is outside the system's scope."}]],
        "gate": {"status": "not applicable", "warnings": [], "blocks": []},
        "evidence": [],
    }
    text = report.report_text(view)
    assert "outside the system's scope" in text and "OUT_OF_SCOPE" in text
    assert "not applicable" not in text


def test_the_print_page_escapes_model_text_and_runs_no_script():
    view = {**VIEW, "answer": [[{"t": "S1: <script>alert(1)</script> & bitti"}]]}
    page = report.report_html(view)
    assert "<script" not in page.lower()
    assert "&lt;script&gt;alert(1)&lt;/script&gt; &amp; bitti" in page
    assert "@page" in page


def test_the_print_page_carries_the_same_answer_and_cited_evidence():
    page = report.report_html(VIEW)
    assert "ASELS getirisi %12,50 oldu." in page and "Beşinci cümle." in page
    assert "Atıfsız cümle." not in page and "AN-abc123" in page


def test_print_pdf_runs_the_browser_headless_to_the_target(tmp_path):
    seen = []

    def run(args, **kwargs):
        seen.append(args)
        Path(next(a for a in args if a.startswith("--print-to-pdf=")).split("=", 1)[1]).write_bytes(
            b"%PDF-1.4"
        )

        class Done:
            returncode = 0

        return Done()

    page = tmp_path / "r.html"
    page.write_text("<html></html>", encoding="utf-8")
    pdf = tmp_path / "r.pdf"
    assert report.print_pdf(page, pdf, browser=Path("C:/edge/msedge.exe"), run=run)
    args = seen[0]
    assert args[0] == str(Path("C:/edge/msedge.exe"))
    assert "--headless=new" in args and "--no-pdf-header-footer" in args
    assert f"--print-to-pdf={pdf}" in args and args[-1] == page.resolve().as_uri()
    # a throwaway profile: never the one an open Edge holds
    profile = next(a for a in args if a.startswith("--user-data-dir="))
    assert not Path(profile.split("=", 1)[1]).exists()  # removed afterwards


def test_a_browser_that_writes_no_pdf_is_a_failure(tmp_path):
    def run(args, **kwargs):
        class Done:
            returncode = 0

        return Done()

    page = tmp_path / "r.html"
    page.write_text("<html></html>", encoding="utf-8")
    assert not report.print_pdf(page, tmp_path / "r.pdf", browser=Path("x.exe"), run=run)


def test_without_a_browser_the_text_and_the_page_are_still_written(tmp_path):
    files = report.write(VIEW, tmp_path, browser=None)
    assert files.pdf is None
    assert files.text.read_text(encoding="utf-8") == report.report_text(VIEW)
    assert files.html.is_file() and files.text.name == "AN-abc123.txt"


def test_an_answer_the_harness_wrote_says_so_in_text_and_page():
    view = {**VIEW, "validator": {"eligible": [], "problems": [], "fallback": True}}
    assert "harness yazdı" in report.report_text(view)
    assert "harness yazdı" in report.report_html(view)
    assert "harness yazdı" not in report.report_text(VIEW)


def _quoted_view() -> dict:
    """An answer whose lines are the evidence sentences themselves (the planned path)."""
    rows = [
        {"label": f"E{n}", "committed": True, "sentence": f"Satır {n}.", "tool": "window_stats"}
        for n in (20, 21, 22, 24)
    ] + [{"label": "E7", "committed": True, "sentence": "Yorum satırı.", "tool": "scan_events"}]
    answer = [
        [{"t": f"Satır {n}. "}, {"e": f"E{n}", "committed": True, "card_id": None}]
        for n in (20, 21, 22, 24)
    ] + [[{"t": "S2: Özet "}, {"e": "E7", "committed": True, "card_id": None}]]
    return {**VIEW, "answer": answer, "evidence": rows}


def test_a_cited_sentence_the_answer_already_quotes_is_not_printed_twice():
    text = report.report_text(_quoted_view())
    assert text.count("Satır 20.") == 1
    assert "E7 · Yorum satırı. · scan_events" in text
    page = report.report_html(_quoted_view())
    assert page.count("Satır 20.") == 1 and "Yorum satırı." in page


def test_each_tool_is_named_with_the_labels_it_gave_runs_as_ranges():
    text = report.report_text(_quoted_view())
    assert "window_stats: E20–E22, E24" in text
    assert "scan_events: E7" in text
    assert "window_stats" in report.report_html(_quoted_view())


def test_a_given_page_is_written_as_the_report_page_and_printed_as_the_pdf(tmp_path):
    seen = []

    def run(args, **kwargs):
        seen.append(args)
        Path(next(a for a in args if a.startswith("--print-to-pdf=")).split("=", 1)[1]).write_bytes(
            b"%PDF-1.4"
        )

        class Done:
            returncode = 0

        return Done()

    page = "<!doctype html><p>the answer page</p>"
    files = report.write(
        VIEW, tmp_path, page_html=page, browser=Path("C:/edge/msedge.exe"), run=run
    )
    assert files.html.read_text(encoding="utf-8") == page
    assert seen[0][-1] == files.html.resolve().as_uri()  # the PDF is that page, printed
    assert files.pdf is not None
    assert files.text.read_text(encoding="utf-8") == report.report_text(VIEW)


TRACE = {
    "analysis_id": "AN-abc123",
    "question": "ASELS <b>kanıt</b> sorusu",
    "question_scenario": "PRICE_SUMMARY",
    "harness_version": "2026-12-02-plan-first",
    "model": {
        "tag": "bist-r16-e2",
        "base_model": "Qwen/Qwen3.5-9B",
        "base_revision": "c2022362",
        "adapter_sha256": "c7c88b42",
        "method": {"name": "QLoRA", "rank": 16, "alpha": 32, "learning_rate": 0.0002, "epochs": 2},
    },
    "plan": {
        "subquestions": [
            {
                "id": "S1",
                "ask": "ASELS getirisi",
                "kind": "RETURN",
                "tickers": ["ASELS"],
                "periods": [{"label": "p1", "start": "2026-01-02", "end": "2026-06-10"}],
            }
        ],
        "failed": False,
        "raw": "{}",
        "notes": [],
    },
    "system_prompts": ["You turn one question into a JSON intent." + chr(10) + "More lines."],
    "calls": [
        {
            "t_start": "2026-12-07T17:28:45.505+00:00",
            "t_end": "2026-12-07T17:28:46.993+00:00",
            "model": "bist-r16-e2",
            "params": {"temperature": 0.0, "seed": 42},
            "messages": [],
            "tools": ["window_stats"],
            "response": {
                "content": "",
                "tool_calls": [
                    {
                        "name": "window_stats",
                        "arguments": {
                            "ticker": "ASELS",
                            "start": "2026-01-02",
                            "end": "2026-06-10",
                        },
                    }
                ],
            },
            "tokens": {"prompt": 309, "completion": 68},
        }
    ],
    "tool_calls": [
        {
            "seq": 1,
            "state": "RUN_PLANNED",
            "tool": "window_stats",
            "arguments": {"ticker": "ASELS", "start": "2026-01-02", "end": "2026-06-10"},
            "output": {"ticker": "ASELS", "return_pct": 12.5, "rows": [1, 2, 3]},
            "allowed": True,
            "source": "model",
            "t": "2026-12-07T17:28:47.000+00:00",
        }
    ],
    "trail": [{"state": "START", "status": "RAN", "detail": {}}],
    "final_answer": "S1: ASELS getirisi %12,50 oldu. [E2]",
    "answer_by": "model",
    "outcome": "WATCH",
    "timestamps": {
        "analysis_start": "2026-12-07T17:28:45+00:00",
        "analysis_end": "2026-12-07T17:31:01.117+00:00",
    },
    "temperature": 0.0,
    "seed": 42,
    "observed": {"temperature": [0.0], "seed": [42]},
    "today": "2026-11-28",
    "snapshot_id": "20261117-0722",
    "label": "descriptive demonstration",
}


def test_the_trace_section_names_model_sampling_prompts_and_every_tool_call():
    html = report.trace_section_html(TRACE, file_name="AN-abc123.trace.json", sha256="ab" * 32)
    for piece in (
        "bist-r16-e2",
        "Qwen/Qwen3.5-9B",
        "c7c88b42",
        "QLoRA",
        "20261117-0722",
        "2026-12-02-plan-first",
        "window_stats",
        "2026-01-02",
        "2026-06-10",
        "AN-abc123.trace.json",
        "ab" * 32,
        "S1",
        "START",
        "309",
    ):
        assert piece in html
    assert "temperature 0.0" in html and "seed 42" in html
    assert "You turn one question into a JSON intent." in html  # the system prompt's first line
    assert "<b>kanıt</b>" not in html and "&lt;b&gt;kanıt&lt;/b&gt;" in html  # text is escaped


def test_the_trace_json_is_written_next_to_the_report_as_given(tmp_path):
    text = report.trace_json(TRACE)
    files = report.write(VIEW, tmp_path, trace_text=text, browser=None)
    assert files.trace == tmp_path / "AN-abc123.trace.json"
    assert files.trace.read_text(encoding="utf-8") == text
    assert json.loads(text) == TRACE
