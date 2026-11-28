"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Preview server for screenshots of the local UI (PREVIEW ONLY, not part of the product).

The REAL harness runs against the REAL data folder, but the model is replaced by
``finetune.teacher.TeacherClient``: the teacher only knows its gold answer, so the analysed
question is a generated gold question of the chip's family, and the page shows that text.
Every date stays on or before 2024-06-28.

    uv run python scripts/ui_preview.py [--port 8790] [--no-browser] [--down]

``--down``: the probe says ``down`` and every run gets a client that raises
``LLMUnavailableError`` (the page shows MODEL_UNAVAILABLE).

Hidden preview-only extra: the question text ``hardblock`` runs with a quality gate that
returns HARD_BLOCK, to show that state on screen.
"""

from __future__ import annotations

import argparse
import sys
import webbrowser

from bist_harness import demo
from bist_harness.data import snapshot
from bist_harness.eval import run_eval
from bist_harness.finetune import questions as fq
from bist_harness.finetune.teacher import TeacherClient
from bist_harness.harness import machine, session
from bist_harness.harness.gate import GateResult
from bist_harness.llm.client import LLMUnavailableError
from bist_harness.storage import db
from bist_harness.ui import labels
from bist_harness.ui import view as ui_view
from bist_harness.ui.jobs import JobRunner
from bist_harness.ui.server import make_server

TODAY = "2024-06-28"
TODAY_RANGE = ("2024-06-03", "2024-06-28")
MODEL_LABEL = "önizleme (öğretmen istemci, model değil)"
FALLBACK_FAMILY = "price_summary"
HARDBLOCK = "hardblock"
_REAL_GATE = ui_view.quality_gate  # the true gate, captured once at import

# chip order of labels.CHIPS -> gold family. The 7th chip (central bank speeches) has no
# gold family; the closest one is company news.
CHIP_FAMILIES = (
    "sector_laggard_dated",
    "calendar_pattern_dated",
    "technical_reversal_dated",
    "fundamental_reaction_dated",
    "backtest",
    "macro_context",
    "news_context",
)


def family_for(question: str) -> str:
    """The gold family for a chip text (exact match); anything else is a price summary."""
    for (_, text), family in zip(labels.CHIPS, CHIP_FAMILIES, strict=True):
        if question == text:
            return family
    return FALLBACK_FAMILY


def gold_question(family: str) -> fq.GenQuestion:
    """The first generated Turkish question of ``family`` (dates within the preview range)."""
    pool = [q for q in fq.generate(4, today_range=TODAY_RANGE) if q.family == family]
    return next((q for q in pool if q.language == "tr"), pool[0])


class _Gone:
    model = "gone"

    def chat(self, *args, **kwargs):
        raise LLMUnavailableError("the model server could not be reached")


def _hard_block(analysis, evidence):
    return GateResult("HARD_BLOCK", ("veri eksik",), ("uyarı",))


def _last_price_date() -> str | None:
    try:
        dates = [s.last_date for s in snapshot.load_manifest().series if s.rows > 0]
    except Exception:  # noqa: BLE001
        return None
    return max(dates) if dates else None


class PreviewRunner(JobRunner):
    """A ``JobRunner`` that, for ``hardblock`` only, keeps the view's gate patched.

    The view recomputes the gate after the run returns, so the patch has to last until
    ``build_view`` is done; it is undone on every path.
    """

    def _work(self, job, question):
        if question.strip() != HARDBLOCK:
            return super()._work(job, question)
        ui_view.quality_gate = _hard_block
        try:
            return super()._work(job, question)
        finally:
            ui_view.quality_gate = _REAL_GATE


def make_runner(*, down: bool = False) -> JobRunner:
    def run(question, observer):
        conn = db.connect(session._store_path())
        try:
            if down:
                return demo.run_question(
                    question,
                    client=_Gone(),
                    conn=conn,
                    call_tool=run_eval._server_call_tool,
                    today=TODAY,
                    observer=observer,
                )
            hard = question.strip() == HARDBLOCK
            q = gold_question(FALLBACK_FAMILY if hard else family_for(question))
            teacher = TeacherClient(q.gold, question_id=q.question_id)
            if not hard:
                return demo.run_question(
                    q.text,
                    client=teacher,
                    conn=conn,
                    call_tool=run_eval._server_call_tool,
                    today=TODAY,
                    observer=observer,
                )
            return machine.run_analysis(
                q.text,
                teacher,
                call_tool=run_eval._server_call_tool,
                today=TODAY,
                conn=conn,
                observer=observer,
                gate_fn=_hard_block,
            )
        finally:
            conn.close()

    return PreviewRunner(run, today=TODAY, data_until=_last_price_date())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[2])
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--down", action="store_true")
    args = parser.parse_args(argv)
    runner = make_runner(down=args.down)
    srv = make_server(
        runner=runner,
        model_label=MODEL_LABEL,
        today=TODAY,
        constrained_tools=False,
        model_probe=lambda: "down" if args.down else "ready",
        store=lambda: db.connect(session._store_path()),
        port=args.port,
    )
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    print(url)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
