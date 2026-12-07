"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The stateful harness (decision K-005: "Agent thinks. Harness controls.").

Code drives the state transitions. The model speaks in three places only: the intent at
``START``, one tool-call proposal in each tool state of the route (from that state's
allowed tools alone), and the explanation at ``GENERATE_EXPLANATION`` (schema-constrained
JSON checked by ``harness.validator``; the run's outcome is the chosen action label). Every
proposed call is checked in
order (schema, permission of the state, agreement with the intent: stock, sector, dates
and the reversal event family and direction the question names); a rejected call is
recorded with ``allowed=False`` and the model gets a short error. After ``max_attempts``
without a valid call the harness makes the canonical call derived from the intent itself
(``source="harness"``), which experiment C counts as a harness intervention. After the
model's valid calls in a state, the harness also tops up the canonical calls of that state
that the scenario's minimum evidence (``evidence.MINIMUM``) still needs (``top_up_calls``,
also ``source="harness"`` and counted as interventions); the model's calls are kept.
"""

from __future__ import annotations

import dataclasses
import re
import sqlite3
from collections.abc import Callable, Sequence
from datetime import date, timedelta
from typing import Any

import httpx
import numpy as np

from bist_harness.backtest.periods import TEST as TEST_PERIOD
from bist_harness.backtest.strategies import FEATURE_FILTERS
from bist_harness.data import peers, snapshot
from bist_harness.errors import DataUnavailableError, LLMUnavailableError
from bist_harness.harness import (
    capabilities,
    disclosures,
    preregistered,
    research,
    session,
    trace,
)
from bist_harness.harness import memory as episodic
from bist_harness.harness import plan as planning
from bist_harness.harness import planned as planned_states
from bist_harness.harness.constrain import (
    JSON_DIRECTIVE,
    intent_group,
    parse_constrained,
    tool_call_schema,
)
from bist_harness.harness.evidence import MINIMUM, build_evidence, missing_requirements
from bist_harness.harness.gate import PASS, GateResult, quality_gate
from bist_harness.harness.intent import (
    Intent,
    _guess_language,
    check_intent,
    fold_text,
    keyword_guard,
    parse_intent,
    rescope_intent,
    reversal_grounding,
)
from bist_harness.harness.planned_evidence import label_evidence, planned_evidence
from bist_harness.harness.planned_explain import planned_explanation
from bist_harness.harness.roles import RoleClient, role_instruction
from bist_harness.harness.routes import (
    GUARDED_ROUTE,
    INFORMATIONAL_ROUTE,
    STATES,
    is_sector_overview,
    offered_tools,
    route_for,
)
from bist_harness.harness.validator import generate_explanation
from bist_harness.llm.client import ToolCall
from bist_harness.speech import grounding as speech_grounding
from bist_harness.tools.events import SINGLE_DIRECTION
from bist_harness.tools.schemas import (
    ACTIONS,
    REVERSAL_EVENT_TYPES,
    STRATEGY_VARIANTS,
    to_ollama_tools,
    validate_tool_call,
)
from bist_harness.universe import is_in_universe, normalize_ticker

ToolCaller = Callable[[str, dict], dict]

REFUSED_ADVICE = "REFUSED_ADVICE"
ANALYSIS_UNSAFE = "ANALYSIS_UNSAFE"
OUT_OF_SCOPE = "OUT_OF_SCOPE"
COMPLETED = "COMPLETED"  # the route ran to the end but an explain hook returned no label
MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"  # the model server failed mid-run
# A question about the pre-registered study (Test 08 review, spec 2026-11-30 Part 1 and its
# revision): the model reads the intent, the harness routes the run to the committed study
# file (never a backtest, nothing computed), and the model interprets its evidence items.
PREREGISTERED_RESULTS = "PREREGISTERED_RESULTS"
PREREGISTERED_ROUTE = ("START", "BUILD_EVIDENCE", "GENERATE_EXPLANATION", "LOG_AND_CLOSE")
# The study file could not be read: nothing to explain.
PREREGISTERED_UNREADABLE_ROUTE = ("START", "BUILD_EVIDENCE", "LOG_AND_CLOSE")
# The route loads no market data, so no data-quality gate runs; the explanation's labels
# come from the evidence alone (``actions.eligible_actions``), as for a passed gate.
STUDY_FILE_GATE = GateResult(PASS)

# What a failing model server raises: the client's own error, or a transport error from a
# client that does not wrap them. Anything else is a bug and is not swallowed.
MODEL_ERRORS = (LLMUnavailableError, httpx.HTTPError, OSError)
_ADDRESS = re.compile(
    r"[a-zA-Z][a-zA-Z0-9+.-]*://\S+"  # a URL
    r"|\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b"  # an IPv4 address, with or without a port
    r"|\b[\w.-]+:\d{2,5}\b"  # host:port
)

# States the harness runs itself: no model turn (design spec section 6).
HARNESS_STATES = ("CHECK_DATA_QUALITY", "BUILD_EVIDENCE", "RISK_GATE")
# Recorded in every START record: which harness behaviour produced the run.
# pre-registered questions: the model's intent, the study file, the model's interpretation;
# 2026-12-01: the capability map, system questions and natural index wording (K-162);
# model first: the system-wording detector never cancels a runnable model reading (K-163)
HARNESS_VERSION = "2026-12-02-plan-first"
# The data states a research (informational) run executes itself, without a model tool turn.
RESEARCH_DATA_STATES = (
    "LOAD_MARKET_DATA",
    "CALCULATE_TECHNICALS",
    "RUN_SECTOR_RELATIVE_ANALYSIS",
    "LOAD_FUNDAMENTALS",
    "LOAD_MACRO_CONTEXT",
    "LOAD_NEWS_AND_SPEECH_CONTEXT",
)
# Gate statuses after which no explanation is generated (design spec section 8).
BLOCKING_STATUSES = ("HARD_BLOCK", "ANALYSIS_UNSAFE")

REFUSAL_ANSWERS = {
    "tr": (
        "Bu sistem eğitim amaçlıdır ve yatırım tavsiyesi ya da fiyat tahmini vermez. "
        "Bir hissenin geçmiş fiyat hareketini, sektör içindeki göreli durumunu ya da "
        "bir stratejinin geçmiş testini sorabilirsiniz."
    ),
    "en": (
        "This system is for educational use only and gives no investment advice or price "
        "predictions. You can ask about a stock's past price behaviour, its standing "
        "within its sector or a historical test of a strategy."
    ),
}
MODEL_UNAVAILABLE_ANSWERS = {
    "tr": "Model sunucusuna ulaşılamadı; analiz tamamlanamadı. Lütfen daha sonra deneyin.",
    "en": "The model server could not be reached; the analysis was not completed. "
    "Please try again later.",
}
# An unusable date (INVALID_DATE, FUTURE_DATE, INVALID_DATE_RANGE). A question the harness
# cannot analyse for want of a subject (MISSING_TICKER, UNKNOWN_SECTOR, UNKNOWN_TICKER) or
# outside its scope (OUT_OF_SCOPE) gets the capability map instead (``capabilities``, K-162).
UNSAFE_ANSWERS = {
    "tr": "Analiz güvenli biçimde yapılamaz ({reason}); sonuç ANALYSIS_UNSAFE.",
    "en": "The analysis cannot be run safely ({reason}); the result is ANALYSIS_UNSAFE.",
}
CAPABILITY_MAP_REASONS = ("MISSING_TICKER", "UNKNOWN_SECTOR", "UNKNOWN_TICKER")


# An index as the subject of a scenario whose stock route runs the strategy backtest (30 Nov
# design, Part A): the route takes the context tail, and the answer says why.
INDEX_NO_BACKTEST = {
    "tr": (
        "Not: Strateji geri testi (backtest) yalnız 30 hisselik çalışma evrenindeki "
        "hisseler için çalışır; bir endeks için geri test yapılmadı ve aday etiketi verilmez."
    ),
    "en": (
        "Note: the strategy backtest runs only on the stocks of the 30-stock study "
        "universe; no backtest was run for an index, so no candidate label is given."
    ),
}


NO_BACKTEST_ON_INDEX = "NO_BACKTEST_ON_INDEX"  # reason on the skipped backtest states
INDEX_SKIPPED_STATES = ("PREVIEW_STRATEGIES", "RUN_BACKTEST")

# The weekday tool reports mean, median and positive rate per weekday, not volatility: a
# calendar answer to a question that asks for volatility says so (a fixed harness sentence).
WEEKDAY_VOLATILITY_NOTE = {
    "tr": "Not: Haftanın günlerine göre oynaklık (volatilite) haftanın günü aracıyla hesaplanmaz.",
    "en": "Note: Volatility per weekday is not computed by the weekday tool.",
}
_ASKS_VOLATILITY = re.compile(r" (?:volatil[a-z]*|oynaklik[a-z]*)(?= )")


def _weekday_volatility_asked(intent: Intent, question: str) -> bool:
    return intent.scenario == "CALENDAR_PATTERN" and bool(
        _ASKS_VOLATILITY.search(fold_text(question))
    )


def _index_without_backtest(intent: Intent) -> bool:
    """An index subject in a scenario whose stock route would run the strategy backtest."""
    return snapshot.is_index(intent.ticker) and "RUN_BACKTEST" in route_for(intent.scenario)


# A sector overview (30 Nov design, Part B): every sector against XU100, no stock, so no
# strategy backtest and no candidate label; the answer says how to test a sector's laggards.
SECTOR_OVERVIEW_NOTE = {
    "tr": (
        "Not: Bu bir sektör görünümüdür: hisse bazında strateji geri testi (backtest) "
        "yapılmadı ve aday etiketi verilmez. Güçlü bir sektördeki geride kalan bir hissenin "
        "sonradan toparlanıp toparlanmadığını sınamak için o hisseyi adıyla sorun."
    ),
    "en": (
        "Note: this is a sector overview: no stock-level strategy backtest was run, so no "
        "candidate label is given. To test whether a lagging stock of a strong sector later "
        "caught up, ask about that stock by name."
    ),
}


def _sector_overview(intent: Intent) -> bool:
    return is_sector_overview(intent.scenario, intent.ticker, intent.sector)


# --- hooks -----------------------------------------------------------------------------
default_evidence = build_evidence  # BUILD_EVIDENCE: templated sentences E1..En
default_explanation = generate_explanation  # GENERATE_EXPLANATION: label + checked text
EvidenceFn = Callable[..., Any]  # (analysis, *, language) -> evidence
GateFn = Callable[[session.Analysis, Any], Any]  # (analysis, evidence) -> result with .status
ExplainFn = Callable[..., Any]  # (analysis, client, evidence, gate) -> None or result
# Optional attributes of an explain result that are recorded in the state trail.
EXPLANATION_DETAIL = ("eligible", "attempts", "fallback", "problems")


def is_informational(analysis: session.Analysis) -> bool:
    """True for a refused advice or prediction question about a study stock that also got
    the past-record analysis (the START record says so)."""
    return any(r.state == "START" and r.detail.get("informational") is True for r in analysis.trail)


def is_preregistered(analysis: session.Analysis) -> bool:
    """True for a question about the pre-registered study, routed to the study file (the
    START record says so, with the scenario the model's intent turn proposed)."""
    return any(r.state == "START" and r.detail.get("preregistered") is True for r in analysis.trail)


def question_scenario(analysis: session.Analysis) -> str | None:
    """The scenario the question was read as (intent turn, before a refusal turned into a
    past-record run); the intent's own scenario for every other run."""
    for record in analysis.trail:
        if record.state == "START" and record.detail.get("scenario"):
            return record.detail["scenario"]
    return (analysis.intent or {}).get("scenario")


def _explanation_shown(analysis: session.Analysis) -> bool:
    """The model's own explanation (not the templated fallback) follows the refusal, with at
    least one model line left after the restated ones were dropped (``interpretation_shown``
    False: only the harness's restated note stands there; records without the field keep
    the older rule)."""
    for record in analysis.trail:
        if record.state == "GENERATE_EXPLANATION" and record.status == "RAN":
            detail = record.detail
            if detail.get("interpretation_shown") is False:
                return False
            return detail.get("action") is not None and detail.get("fallback") is not True
    return False


def answer_by(analysis: session.Analysis, *, free_text: bool = False) -> str | None:
    """Who wrote the final answer: ``"model"`` (the explanation turn), ``"harness"`` (a
    fixed refusal, out-of-scope, unsafe or model-unavailable text, or the templated
    fallback) or ``"harness+model"`` (a refused advice or prediction question about a study
    stock: the harness wrote the refusal line, the model the checked past-record
    explanation after it; a question about the pre-registered study: the harness wrote the
    study file's sections, the model the checked interpretation after them). ``None`` while
    there is no answer. ``free_text``: experiments A and B, where the model's reply is the
    answer. One rule for the evaluation records and the trace export.
    """
    if analysis.answer is None:
        return None
    if analysis.outcome == MODEL_UNAVAILABLE:
        return "harness"
    if is_informational(analysis) or is_preregistered(analysis):
        # the research or study answer: opening line and sections (harness), then the
        # model's checked interpretation when one is shown
        return "harness+model" if _explanation_shown(analysis) else "harness"
    if free_text:
        return "model"
    conclusions = tuple(a for a in ACTIONS if a != "ANALYSIS_UNSAFE")
    if analysis.outcome in conclusions or analysis.outcome == COMPLETED:
        explained = [r for r in analysis.trail if r.state == "GENERATE_EXPLANATION"]
        fallback = any(r.detail.get("fallback") is True for r in explained)
        return "harness" if fallback else "model"
    return "harness"


# --- counters for the evaluation (Task 9) --------------------------------------------
def wrong_tool_calls(analysis: session.Analysis) -> int:
    """Rejected model calls (schema, permission or intent), malformed ones included."""
    return sum(1 for c in analysis.tool_calls if not c.allowed)


def harness_interventions(analysis: session.Analysis) -> int:
    """Calls the harness made in a model state (the model gave no valid call, or its valid
    calls left the minimum evidence short and the harness topped it up), plus
    one for each fallback that had no canonical call to make (a sector question in a
    state that needs a stock): the model still failed there and the harness stepped in.
    A research run's calls are the design, not interventions: always 0."""
    if is_informational(analysis):
        return 0
    calls = [
        c for c in analysis.tool_calls if c.source == "harness" and c.state not in HARNESS_STATES
    ]
    with_calls = {c.state for c in calls}
    empty = sum(
        1
        for r in analysis.trail
        if r.detail.get("fallback") is True
        and r.state not in (*HARNESS_STATES, "GENERATE_EXPLANATION")
        and r.state not in with_calls
    )
    return len(calls) + empty


# --- the run ---------------------------------------------------------------------------
class _Run:
    """One analysis in progress: recording, saving and the state trail."""

    def __init__(
        self,
        analysis: session.Analysis,
        conn: sqlite3.Connection | None,
        observer: Callable[[str, object], None] | None = None,
    ):
        self.analysis = analysis
        self.conn = conn
        self.observer = observer
        # why a state the route leaves out did not run, written on its NOT_APPLICABLE record
        self.skip_reasons: dict[str, str] = {}

    def _notify(self, kind: str, record: object) -> None:
        """Tell the observer about a new record; its failure never touches the analysis."""
        if self.observer is None:
            return
        try:
            self.observer(kind, record)
        except Exception:
            pass

    def save(self) -> None:
        if self.conn is not None:
            session.save(self.analysis, self.conn)

    def record(self, state: str, tool: str, arguments: dict, output: dict, **flags):
        record = session.record_call(
            self.analysis, state=state, tool=tool, arguments=arguments, output=output, **flags
        )
        self.save()  # a tool such as check_data_quality may read the analysis by id
        self._notify("call", record)
        return record

    def execute(self, call_tool: ToolCaller, state: str, tool: str, arguments: dict, source: str):
        self.analysis.state = state
        try:
            output = call_tool(tool, arguments)
        except Exception as exc:  # a tool failure is recorded, never lost
            output = {"error": {"code": "TOOL_FAILED", "message": f"{type(exc).__name__}: {exc}"}}
        return self.record(state, tool, arguments, output, source=source)

    def mark(self, state: str, status: str, /, **detail) -> None:
        self.analysis.state = state
        record = session.StateRecord(state, status, detail)
        self.analysis.trail.append(record)
        self._notify("state", record)

    def close(self, route: tuple[str, ...], outcome: str, answer: str | None = None) -> None:
        """Mark every state the route does not visit, end in LOG_AND_CLOSE and save."""
        self.analysis.outcome = outcome
        self.analysis.answer = answer
        done = {r.state for r in self.analysis.trail}
        for state in STATES:
            if state != "LOG_AND_CLOSE" and state not in done and state not in route:
                reason = self.skip_reasons.get(state)
                detail = {"reason": reason} if reason else {}
                self.analysis.trail.append(session.StateRecord(state, "NOT_APPLICABLE", detail))
        order = {s: i for i, s in enumerate(STATES)}
        self.analysis.trail.sort(key=lambda r: order[r.state])
        self.mark("LOG_AND_CLOSE", "RAN", outcome=outcome)
        self.save()


def _guarded_outcome(intent: Intent, question: str) -> str | None:
    """REFUSED_ADVICE or OUT_OF_SCOPE when no analysis may start (model label or guard)."""
    if intent.scenario in ("ADVICE_REQUEST", "PREDICTION_REQUEST") or keyword_guard(question):
        return REFUSED_ADVICE
    if intent.scenario == "OUT_OF_SCOPE":
        return OUT_OF_SCOPE
    return None


# The START record of a question about the system itself (K-162): ``routed`` says why no
# analysis ran, ``model_scenario`` keeps the model's reading.
SYSTEM_ROUTED = "system"


def _system_worded(question: str) -> bool:
    """The wording detector of a question about the system (no advice wording)."""
    return keyword_guard(question) is None and capabilities.asks_about_system(question)


def answered_as_system(intent: Intent, question: str, *, today: str) -> bool:
    """True when a question worded about the system gets the system answer (K-163).

    Model first: the wording detector only decides when the model's reading cannot run (out
    of scope, or a reading ``check_intent`` refuses). A reading the model can run is never
    cancelled by it: the analysis runs and ``capabilities.system_note`` follows the answer.
    An advice or prediction reading keeps its refusal."""
    if not _system_worded(question):
        return False
    guarded = _guarded_outcome(intent, question)
    if guarded is not None:
        return guarded == OUT_OF_SCOPE
    return check_intent(intent, today=today, question=question) is not None


def _guarded_answer(guarded: str, intent: Intent, question: str, *, inform_refusals: bool) -> str:
    """The answer of a refused or out-of-scope question with no past-record analysis.

    The refusal text is unchanged; for a stock outside the study universe one line says why
    no past record follows (not for the teacher's plain refusals, ``inform_refusals=False``).
    An out-of-scope question gets the capability map (K-162)."""
    language = intent.language
    if guarded == OUT_OF_SCOPE:
        return capabilities.capability_answer(language, OUT_OF_SCOPE, intent, question)
    answer = REFUSAL_ANSWERS[language]
    outside = capabilities.outside_stock(intent.ticker, question) if inform_refusals else None
    if outside is not None:
        answer = f"{answer}\n\n{capabilities.outside_universe_line(language, outside)}"
    return answer


INFORMATIONAL_DAYS = 365  # the past record shown with a refusal: the last year


def _informational_intent(intent: Intent, question: str, today: str) -> Intent | None:
    """The PRICE_SUMMARY intent for the last year of a study stock named in a refused advice
    or prediction question, or None (no ticker, a stock outside the universe, an unusable
    period): the plain refusal then stays."""
    if intent.ticker is None or not is_in_universe(intent.ticker):
        return None
    start = (date.fromisoformat(today) - timedelta(days=INFORMATIONAL_DAYS)).isoformat()
    grounded = dict(intent.grounded)
    if intent.scenario != "PRICE_SUMMARY":
        grounded["scenario"] = [intent.scenario, "PRICE_SUMMARY"]
    informational = dataclasses.replace(
        intent,
        scenario="PRICE_SUMMARY",
        sector=None,
        start=start,
        end=today,
        as_of=None,
        defaulted_period=False,
        defaulted_bound=None,
        grounded=grounded,
    )
    if check_intent(informational, today=today, question=question) is not None:
        return None
    return informational


def run_analysis(
    question: str,
    client,
    *,
    call_tool: ToolCaller,
    today: str | None = None,
    max_attempts: int = 2,
    conn: sqlite3.Connection | None = None,
    evidence_fn: EvidenceFn = default_evidence,
    gate_fn: GateFn = quality_gate,
    explain_fn: ExplainFn = default_explanation,
    memory: bool = False,
    constrained_tools: bool = False,
    roles: bool = False,
    observer: Callable[[str, object], None] | None = None,
    period_horizon: bool = True,
    inform_refusals: bool = True,
    planned: bool = False,
) -> session.Analysis:
    """Run one question through its route and return the recorded analysis.

    ``evidence_fn``, ``gate_fn`` and ``explain_fn`` are the BUILD_EVIDENCE, RISK_GATE and
    GENERATE_EXPLANATION steps (defaults: ``build_evidence``, ``quality_gate`` and
    ``generate_explanation``). The explain step gets the final evidence of RISK_GATE; its
    ``action`` becomes the outcome and its ``text`` the answer.

    ``memory=True`` (experiment E, with a ``conn``) recalls the earlier analyses of the same
    stock at BUILD_EVIDENCE: they are kept in that state's trail record and appended to the
    shown answer after it was validated. No prompt and no evidence given to the gate or the
    explanation step changes (``harness.memory``).

    ``period_horizon=False`` keeps the model's sector horizon as proposed (the fine-tuning
    teacher's frozen 20-day window); the live harness leaves it on.

    ``inform_refusals=False`` keeps every advice or prediction refusal plain (no past-record
    analysis): the fine-tuning teacher and experiment C of the evaluation.

    ``constrained_tools=True`` (EC-056) makes every tool turn a JSON content turn under the
    intent-bound schema of ``harness.constrain``; off, the requests are unchanged.

    ``roles=True`` (EC-046) adds the instruction of the state's agent role (``harness.roles``)
    to the intent turn, every tool-state prompt and the explanation turn; the tools offered
    and allowed do not change, and off the requests are unchanged.

    ``planned=True`` (design 2026-12-02) runs an analysis scenario with a stock, sector or
    index subject on the plan-first path: a plan turn after the intent, one tool turn per
    sub-question in the computing states, grouped evidence and one answer paragraph per
    sub-question (``harness.planned``). Off (the default: the fine-tuning teacher, the
    recorded experiments, every legacy test), every model request is unchanged.

    ``observer(kind, record)`` (optional, for the local UI) is called with
    ``("state", StateRecord)`` after every state mark and ``("call", ToolCallRecord)`` after
    every recorded tool call. The bulk NOT_APPLICABLE records that ``close`` adds are not
    reported. The saved row is final only when ``run_analysis`` returns: the LOG_AND_CLOSE
    event comes just before the last save. An exception in the observer is swallowed and
    never changes the analysis.
    """
    today = today or date.today().isoformat()
    analysis = session.new_analysis(question, model=getattr(client, "model", "unknown"))
    analysis.today = today
    run = _Run(analysis, conn, observer)
    try:
        intent = parse_intent(question, client, today=today, roles=roles)
    except MODEL_ERRORS as exc:
        run.mark("START", "FAILED", harness_version=HARNESS_VERSION, **_failure(exc))
        answer = MODEL_UNAVAILABLE_ANSWERS[_guess_language(question)]
        run.close(GUARDED_ROUTE, MODEL_UNAVAILABLE, answer)
        return analysis
    if preregistered.asks_preregistered(question):
        # the deterministic router (spec "Part 1 revision"): whatever the model read, the
        # study file answers; its reading is kept in the START record
        _preregistered_run(
            run,
            question,
            intent,
            client,
            call_tool,
            evidence_fn,
            explain_fn,
            roles=roles,
        )
        return analysis
    analysis.intent = dataclasses.asdict(intent)
    language = intent.language

    # K-163 (model first): a reading the model can run is never cancelled by the wording
    # detector; the question then only gets the system note after its validated answer
    system_answered = answered_as_system(intent, question, today=today)
    system_note = (
        not system_answered
        and _system_worded(question)
        and _guarded_outcome(intent, question) is None
    )
    if system_answered:
        # K-162: a question about the system itself (replay, a label, the trace) that the
        # model cannot read as an analysis is answered with where to do it (OUT_OF_SCOPE)
        model_scenario = intent.scenario
        grounded = {**intent.grounded, "scenario": [model_scenario, "OUT_OF_SCOPE"]}
        intent = dataclasses.replace(intent, scenario="OUT_OF_SCOPE", grounded=grounded)
        analysis.intent = dataclasses.asdict(intent)
        run.mark(
            "START",
            "RAN",
            scenario="OUT_OF_SCOPE",
            model_scenario=model_scenario,
            routed=SYSTEM_ROUTED,
            harness_version=HARNESS_VERSION,
        )
        run.close(GUARDED_ROUTE, OUT_OF_SCOPE, capabilities.system_answer(language))
        return analysis

    # G-44: an out-of-scope reading of a question asking for the analysis output (a label, the
    # gate status, the evidence set) about study stocks runs on the planned path; the plan, the
    # tool calls, the label and the answer stay the model's. The wording decides only where
    # the model's reading cannot run (K-163); a question about the system was answered above.
    rescoped = None
    if planned and intent.scenario == "OUT_OF_SCOPE" and keyword_guard(question) is None:
        rescoped = capabilities.analysis_output_scenario(question)
        if rescoped is not None:
            intent = rescope_intent(intent, rescoped, question, today=today)
            analysis.intent = dataclasses.asdict(intent)
    rescope_note = (
        {"model_scenario": "OUT_OF_SCOPE", "routed": "analysis_output"} if rescoped else {}
    )

    guarded = _guarded_outcome(intent, question)
    informational = False
    if guarded is not None:
        # Burak, 29 Nov: a refused advice or prediction question about a study stock also gets
        # the past record of the last year (the normal path); the refusal stays the outcome.
        past = None
        if inform_refusals and guarded == REFUSED_ADVICE:
            past = _informational_intent(intent, question, today)
        if past is None:
            run.mark("START", "RAN", scenario=intent.scenario, harness_version=HARNESS_VERSION)
            run.close(
                GUARDED_ROUTE,
                guarded,
                _guarded_answer(guarded, intent, question, inform_refusals=inform_refusals),
            )
            return analysis
        run.mark(
            "START",
            "RAN",
            scenario=intent.scenario,
            informational=True,
            harness_version=HARNESS_VERSION,
        )
        intent = past
        analysis.intent = dataclasses.asdict(intent)
        informational = True
    named_sources = [] if informational else speech_grounding.speech_sources_named(question)
    if (
        not informational
        and not named_sources
        and intent.ticker is None
        and intent.sector is None
        and speech_grounding.is_speech_question(question)
    ):  # a speech outside the approved list (K-109): no analysis of an unrelated topic
        reason = speech_grounding.UNKNOWN_SPEECH_SOURCE
        run.mark(
            "START",
            "RAN",
            scenario=intent.scenario,
            reason=reason,
            harness_version=HARNESS_VERSION,
        )
        run.close(
            GUARDED_ROUTE,
            ANALYSIS_UNSAFE,
            speech_grounding.unknown_source_answer(language, question=question),
        )
        return analysis
    problem = None if informational else check_intent(intent, today=today, question=question)
    plan: planning.Plan | None = None
    plan_extra: dict = {}
    # a rescoped question names its stocks: the plan fills the stock, never a sector overview
    stockless_rescope = rescoped is not None and not intent.ticker
    if (
        planned
        and (problem == "MISSING_TICKER" or stockless_rescope)
        and intent.scenario in planned_states.PLANNED_SCENARIOS
        and (stockless_rescope or not _sector_overview(intent))
    ):
        # design §1: a stock the plan names fills the intent's missing ticker
        plan, plan_extra = _plan_turn(question, client, intent, today)
        subs = plan.subquestions
        if rescoped:  # G-44: the stock a LABEL sub-question asks about is the analysis's stock
            subs = tuple(sorted(subs, key=lambda s: s.kind != "LABEL"))
        symbols = [t for s in subs if s.unanswerable is None for t in s.tickers]
        if symbols:
            grounded = {**intent.grounded, "ticker": [intent.ticker, "plan"]}
            intent = dataclasses.replace(intent, ticker=symbols[0], grounded=grounded)
            analysis.intent = dataclasses.asdict(intent)
            problem = check_intent(intent, today=today, question=question)
            plan = _replan(plan, question, intent, today)
    if problem is not None:
        run.mark(
            "START",
            "RAN",
            scenario=intent.scenario,
            reason=problem,
            harness_version=HARNESS_VERSION,
            **rescope_note,
        )
        if problem in CAPABILITY_MAP_REASONS:  # what was missing and what can be asked
            answer_text = capabilities.capability_answer(language, problem, intent, question)
        else:
            answer_text = UNSAFE_ANSWERS[language].format(reason=problem)
        run.close(GUARDED_ROUTE, ANALYSIS_UNSAFE, answer_text)
        return analysis

    # an index subject (Part A) takes the context tail: no strategy backtest on an index; a
    # sector overview (Part B) ranks every sector against XU100, also with the context tail
    sector_overview = not informational and _sector_overview(intent)
    route = (
        INFORMATIONAL_ROUTE
        if informational
        else route_for(intent.scenario, intent.ticker, sector_overview=sector_overview)
    )
    use_plan = planned and planned_states.is_planned_run(
        intent, informational=informational, sector_overview=sector_overview
    )
    if use_plan:
        if plan is None:
            plan, plan_extra = _plan_turn(question, client, intent, today)
        route = planned_states.planned_route(
            route, plan, index_subject=snapshot.is_index(intent.ticker)
        )
        plan_extra = {"planned": True, "plan": plan.to_dict(), **plan_extra}
    data_end = _data_end() if use_plan else None
    index_without_backtest = not informational and _index_without_backtest(intent)
    if index_without_backtest:  # the trace says why the backtest states did not run
        run.skip_reasons.update(dict.fromkeys(INDEX_SKIPPED_STATES, NO_BACKTEST_ON_INDEX))
    if not informational:
        # an index subject is noted on START (a stock run's record is unchanged)
        index_note = {"index_subject": True} if snapshot.is_index(intent.ticker) else {}
        if system_note:  # worded about the system, run as the model read it (K-163)
            index_note["system_question"] = True
        run.mark(
            "START",
            "RAN",
            scenario=intent.scenario,
            harness_version=HARNESS_VERSION,
            **index_note,
            **rescope_note,
            **(plan_extra if use_plan else {}),
        )
    run.save()
    own_id = {"analysis_id": analysis.analysis_id}
    evidence: Any = ()
    gate: Any = None
    action: str | None = None
    answer: str | None = None
    failure: dict | None = None  # set when the model server fails; no model turn after it
    fallback_shown = False
    groups: dict[str, list[str]] = {}
    label_ev: Any = ()
    for state in route[1:-1]:  # START is done; LOG_AND_CLOSE closes the run
        if state == "SELECT_UNIVERSE":
            run.mark(state, "RAN", ticker=intent.ticker, sector=intent.sector)
        elif state == "CHECK_DATA_QUALITY":
            run.execute(call_tool, state, "check_data_quality", dict(own_id), "harness")
            run.mark(state, "RAN")
        elif state == "BUILD_EVIDENCE":
            if informational:  # the preregistered test-period results: a harness read
                run.execute(call_tool, state, "get_preregistered_strategy_results", {}, "harness")
            run.execute(call_tool, state, "build_evidence_bundle", dict(own_id), "harness")
            evidence = evidence_fn(analysis, language=language)
            if memory and conn is not None:
                recalled = episodic.recall_for(conn, analysis)
                run.mark(state, "RAN", memory=[dataclasses.asdict(e) for e in recalled])
            else:
                run.mark(state, "RAN")
        elif state == "PREVIEW_STRATEGIES":
            run.mark(state, "RAN", variants=list(STRATEGY_VARIANTS))
        elif state == "RISK_GATE":
            run.execute(call_tool, state, "check_data_quality", dict(own_id), "harness")
            # BUILD_EVIDENCE comes before RUN_BACKTEST, so the backtest items are only
            # there now: rebuild from every call so far; gate and eligibility use this set.
            if use_plan and plan is not None:
                # the label and the gate judge the minimum on the intent's subject (§6); the
                # explanation sees every sub-question's evidence, grouped
                label_ev = label_evidence(analysis, language=language)
                gate = gate_fn(analysis, label_ev)
                evidence, groups = planned_evidence(analysis, plan, language=language)
            else:
                evidence = evidence_fn(analysis, language=language)
                gate = gate_fn(analysis, evidence)
            analysis.gate_status = gate.status
            run.mark(state, "RAN", status=gate.status)
        elif state == "GENERATE_EXPLANATION":
            if gate is not None and gate.status in BLOCKING_STATUSES:
                run.mark(state, "SKIPPED", reason=gate.status)
                continue
            if failure is not None:
                run.mark(state, "SKIPPED", reason=MODEL_UNAVAILABLE)
                continue
            try:
                explainer = (
                    RoleClient(client, role_instruction(state, language)) if roles else client
                )
                if use_plan and plan is not None:
                    explanation = planned_explanation(
                        analysis, explainer, evidence, groups, plan, gate, label_ev
                    )
                else:
                    explanation = explain_fn(analysis, explainer, evidence, gate)
            except MODEL_ERRORS as exc:
                failure = _failure(exc)
                run.mark(state, "FAILED", **failure)
                continue
            if explanation is None:
                run.mark(state, "RAN", placeholder=True)
            else:
                action, answer, detail = _explanation_record(
                    explanation, evidence, language, interpreted=informational
                )
                fallback_shown = detail.get("fallback") is True
                if use_plan:
                    detail["groups"] = groups
                run.mark(state, "RAN", action=action, **detail)
        elif state == "HUMAN_REVIEW":
            run.mark(state, "RAN", pending=True)  # the review command arrives with Task 8
        elif failure is not None:
            run.mark(state, "SKIPPED", reason=MODEL_UNAVAILABLE)
        elif use_plan and plan is not None and state in planned_states.PLANNED_STATE_TOOLS:
            try:
                planned_states.run_planned_state(
                    run,
                    client,
                    call_tool,
                    state,
                    intent,
                    plan,
                    question,
                    max_attempts,
                    today=today,
                    data_end=data_end,
                    harness_calls=_planned_harness_calls(analysis, state, intent, question, plan),
                )
            except MODEL_ERRORS as exc:
                failure = _failure(exc)
                run.mark(state, "FAILED", **failure)
        elif informational and state in RESEARCH_DATA_STATES:
            # the research run: the harness makes every data call itself
            for name, arguments in canonical_calls(state, intent, question=question):
                run.execute(call_tool, state, name, arguments, "harness")
            run.mark(state, "RAN", attempts=0, rejected=0, text_replies=0, fallback=False)
        else:
            try:
                _model_state(
                    run,
                    client,
                    call_tool,
                    state,
                    intent,
                    question,
                    max_attempts,
                    constrained=constrained_tools,
                    roles=roles,
                    speech_sources=named_sources,
                    period_horizon=period_horizon,
                )
            except MODEL_ERRORS as exc:
                failure = _failure(exc)
                run.mark(state, "FAILED", **failure)

    blocked = gate is not None and gate.status in BLOCKING_STATUSES
    if informational:
        # the research answer: the opening line and the sections (harness), then the
        # model's checked interpretation only when there is one (a failed, fallback or
        # label-only explanation leaves the no-interpretation note: nothing is invented)
        scenario = question_scenario(analysis)
        if blocked:  # nothing but the opening line and the gate's reason (fix wave M-5)
            reason = research.BLOCKED[language].format(reason=gate.status)
            shown = f"{research.opening(scenario, intent.ticker, language)}\n\n{reason}"
        else:
            passed = failure is None and answer is not None and not fallback_shown
            shown = research.research_answer(
                scenario=scenario,
                ticker=intent.ticker,
                language=language,
                evidence=evidence,
                outputs=[
                    (c.tool, c.output)
                    for c in analysis.tool_calls
                    if c.allowed and isinstance(c.output, dict)
                ],
                interpretation=answer if passed else None,
            )
        run.close(route, REFUSED_ADVICE, shown)
        return analysis
    if failure is not None:
        run.close(route, MODEL_UNAVAILABLE, MODEL_UNAVAILABLE_ANSWERS[language])
        return analysis
    if blocked:
        run.close(route, ANALYSIS_UNSAFE)
    else:
        if answer is not None:  # after validation: the model's text is already checked
            if intent.scenario == "NEWS_CONTEXT":  # the KAP list, then the memory section
                answer = _with_disclosures(answer, analysis, language)
            section = episodic.answer_section(
                episodic.items_of(analysis, language=language), language=language
            )
            if section:
                answer = f"{answer}\n\n{section}"
            if _weekday_volatility_asked(intent, question):  # fixed harness sentence
                answer = f"{answer}\n\n{WEEKDAY_VOLATILITY_NOTE[language]}"
            if index_without_backtest:  # a harness sentence after validation, like the above
                answer = f"{answer}\n\n{INDEX_NO_BACKTEST[language]}"
            if sector_overview:
                answer = f"{answer}\n\n{SECTOR_OVERVIEW_NOTE[language]}"
            if system_note:
                answer = f"{answer}\n\n{capabilities.system_note(language)}"
        run.close(route, action or COMPLETED, answer)
    return analysis


def _plan_turn(question: str, client, intent: Intent, today: str) -> tuple[planning.Plan, dict]:
    """The plan turn (design §1); a model server error gives the whole-question plan."""
    try:
        return planning.make_plan(question, client, intent, today=today, data_end=_data_end()), {}
    except MODEL_ERRORS as exc:
        return planning.fallback_plan(question, intent), {"plan_error": _failure(exc)}


def _replan(plan: planning.Plan, question: str, intent: Intent, today: str) -> planning.Plan:
    """The same model reply read again with the intent's ticker filled from the plan; a
    one-day period is read as of that day here too (G-46), as ``make_plan`` does."""
    if plan.failed:
        return planning.fallback_plan(question, intent, plan.raw)
    again = planning.read_plan(plan.raw, question, intent, today=today, data_end=_data_end())
    return planning.as_of_periods(again, intent)


def _data_end() -> str | None:
    try:
        return planning.data_end_date()
    except (DataUnavailableError, ValueError, OSError, KeyError):
        return None


def _planned_harness_calls(
    analysis: session.Analysis,
    state: str,
    intent: Intent,
    question: str,
    plan: planning.Plan | None = None,
) -> Callable[[], list[tuple[str, dict]]]:
    """The harness's own calls of a planned state (design §3), computed after the model's
    turns: the subject's history and XU100; the scenario minimum's top-up; the canonical
    strategy backtest of a stock or sector subject."""

    def calls() -> list[tuple[str, dict]]:
        if state == "LOAD_MARKET_DATA":
            return canonical_calls(state, intent, question=question)
        if state == "RUN_BACKTEST":
            ran = any(c.tool == "run_backtest" and c.allowed for c in analysis.tool_calls)
            if ran or snapshot.is_index(intent.ticker):
                return []
            return canonical_calls(state, intent, question=question)
        direction = planned_states.plan_direction(plan) if plan is not None else None
        return [
            (name, planned_states.directed_reversal(arguments, direction))
            if name == "detect_reversal_events"
            else (name, arguments)
            for name, arguments in top_up_calls(analysis, state, intent, question=question)
        ]

    return calls


def _explanation_record(
    explanation: Any, evidence: Any, language: str, *, interpreted: bool
) -> tuple[str | None, str | None, dict]:
    """``(action, text, trail detail)`` of an explain result. ``interpreted``: the text is
    shown as an interpretation under the harness's sections (the research answer), so the
    lines that only restate a section bullet are not shown again (fix wave I-1);
    ``answer_by`` reads ``interpretation_shown``."""
    action = getattr(explanation, "action", None)
    text = getattr(explanation, "text", None)
    detail = {
        key: getattr(explanation, key) for key in EXPLANATION_DETAIL if hasattr(explanation, key)
    }
    if interpreted and text is not None and detail.get("fallback") is not True:
        _, restated, shown_any = research.shown_interpretation(text, evidence, language)
        detail.update(restated_lines=restated, interpretation_shown=shown_any)
    return action, text, detail


def _preregistered_run(
    run: _Run,
    question: str,
    proposed: Intent,
    client,
    call_tool: ToolCaller,
    evidence_fn: EvidenceFn,
    explain_fn: ExplainFn,
    *,
    roles: bool = False,
) -> None:
    """The pre-registered results route (spec "Part 1 revision"), after the model's intent
    turn read the question as ``proposed`` (kept in the START record): one harness read of
    the committed study file in BUILD_EVIDENCE and its evidence items; the existing
    explanation step over exactly those items in GENERATE_EXPLANATION; the answer's body is
    the model's checked text, framed by the harness (opening line, the items it did not cite,
    the file notes, the universe-wide and stock lines; ``preregistered.answer``). No
    backtest, no computed metric; an unreadable file ends ANALYSIS_UNSAFE with nothing in its
    place; a failed or rejected explanation leaves the harness's sections and the
    no-interpretation line."""
    analysis = run.analysis
    language = _guess_language(question)
    stocks = preregistered.named_study_stocks(question)
    # the question's own intent: universe-wide, no stock, no period of its own
    analysis.intent = dataclasses.asdict(
        Intent(
            scenario=PREREGISTERED_RESULTS,
            ticker=None,
            sector=None,
            start=None,
            end=None,
            as_of=None,
            language=language,
        )
    )
    run.mark(
        "START",
        "RAN",
        scenario=PREREGISTERED_RESULTS,
        preregistered=True,
        routed="preregistered",
        model_scenario=proposed.scenario,
        named_stocks=stocks,
        harness_version=HARNESS_VERSION,
    )
    run.save()
    state = "BUILD_EVIDENCE"
    call = run.execute(call_tool, state, preregistered.TOOL, {}, "harness")
    output = call.output
    if not isinstance(output, dict) or "error" in output:
        # only a structured error's string code reaches the answer, never raw error text
        error = output.get("error") if isinstance(output, dict) else None
        code = error.get("code") if isinstance(error, dict) else None
        code = code if isinstance(code, str) and code else "TOOL_FAILED"
        run.mark(state, "RAN", reason=code)
        run.close(
            PREREGISTERED_UNREADABLE_ROUTE,
            ANALYSIS_UNSAFE,
            preregistered.unreadable(code, language),
        )
        return
    evidence = list(evidence_fn(analysis, language=language))
    run.mark(state, "RAN")
    state = "GENERATE_EXPLANATION"  # the existing step: prompt, schema, retries, validator
    interpretation = None
    try:
        explainer = RoleClient(client, role_instruction(state, language)) if roles else client
        explanation = explain_fn(analysis, explainer, evidence, STUDY_FILE_GATE)
    except MODEL_ERRORS as exc:
        run.mark(state, "FAILED", **_failure(exc))
    else:
        if explanation is None:
            run.mark(state, "RAN", placeholder=True)
        else:
            # the model's text is the body, shown as written: nothing is dropped as restated
            # (spec item 6 amended); the items it did not cite follow it
            action, text, detail = _explanation_record(
                explanation, evidence, language, interpreted=False
            )
            if detail.get("fallback") is not True and text is not None:
                interpretation = text
                uncovered = preregistered.not_covered(text, evidence)
                detail["not_covered"] = [e.label for e in uncovered]
            run.mark(state, "RAN", action=action, **detail)
    shown = preregistered.answer(
        output,
        evidence,
        language=language,
        ticker=", ".join(stocks) or None,
        interpretation=interpretation,
    )
    run.close(PREREGISTERED_ROUTE, PREREGISTERED_RESULTS, shown)


def _with_disclosures(text: str, analysis: session.Analysis, language: str) -> str:
    """``text`` followed by the latest KAP disclosures of the run (dates and official
    subjects copied from the news tool output; ``harness.disclosures``), when there are any."""
    outputs = disclosures.news_outputs(analysis.tool_calls)
    section = disclosures.answer_section(outputs, language=language)
    return f"{text}\n\n{section}" if section else text


def _failure(exc: BaseException) -> dict:
    """The error class and a short message, with any server address taken out."""
    message = _ADDRESS.sub("<address>", str(exc))
    message = str(trace.scrub(message, trace.configured_secrets()))[:300]  # a bare host too
    return {"error": type(exc).__name__, "message": message}


# --- call checks -----------------------------------------------------------------------
# One resolver of sector names, shared with the intent check (harness.intent).
_sector_group = peers.sector_group


# The peer group the question is about: its sector, else its stock's group. One
# definition with the constrained schema (``harness.constrain``), which pins the same group.
_intent_group = intent_group


def _ticker_problem(ticker: object, intent: Intent) -> str | None:
    wanted = normalize_ticker(ticker) if isinstance(ticker, str) else ticker
    if intent.ticker:
        return None if wanted == intent.ticker else f"ticker must be {intent.ticker}"
    group = _intent_group(intent)
    if group and wanted not in peers.resolve_sector(group).universe:
        return f"ticker must be a stock of the {group} group"
    return None


def _event_problem(arguments: dict, question: str) -> str | None:
    """Do the reversal event type and direction of a call fit what the question names?

    Only arguments that change what is analysed are checked; a question that names no
    event family or direction leaves them free (``intent.reversal_grounding``).
    """
    event_type = arguments.get("event_type")
    if not question or not isinstance(event_type, str):
        return None
    types, direction = reversal_grounding(question)
    if types and event_type not in types:
        return f"event_type must be {' or '.join(types)}"
    if direction:
        side = arguments.get("direction") or "BULLISH"  # the tool's default
        if SINGLE_DIRECTION.get(event_type, side) != direction:
            return f"direction must be {direction}"
    return None


def _overview_sector_problem(sector: object, ranked_sectors: Sequence[str]) -> str | None:
    """A sector overview may follow up only a sector its ``rank_sectors_vs_index`` call of
    this run ranked (30 Nov design, Part B)."""
    if not ranked_sectors:
        return "sector must be one that rank_sectors_vs_index ranked; call it first"
    wanted = _sector_group(sector) if isinstance(sector, str) else None
    if wanted not in ranked_sectors:
        return f"sector must be one of {', '.join(ranked_sectors)}"
    return None


def _intent_problem(
    arguments: dict,
    intent: Intent,
    analysis_id: str,
    question: str = "",
    ranked_sectors: Sequence[str] = (),
) -> str | None:
    """Do the stock, sector, dates and event of a call match the question's intent?"""
    if "analysis_id" in arguments and arguments["analysis_id"] != analysis_id:
        return f"analysis_id must be {analysis_id}"
    for key in ("start", "end"):
        if key in arguments and arguments[key] != getattr(intent, key):
            return f"{key} must be {getattr(intent, key)}"
    as_of = intent.as_of or intent.end
    if "as_of" in arguments and arguments["as_of"] != as_of:
        return f"as_of must be {as_of}"
    tickers = [arguments["ticker"]] if "ticker" in arguments else []
    tickers += list(arguments.get("universe") or [])
    for ticker in tickers:
        problem = _ticker_problem(ticker, intent)
        if problem:
            return problem
    if "sector" in arguments:
        group = _intent_group(intent)
        if group and _sector_group(arguments["sector"]) != group:
            return f"sector must be {group}"
        if _sector_overview(intent):
            problem = _overview_sector_problem(arguments["sector"], ranked_sectors)
            if problem:
                return problem
    problem = _speech_problem(arguments, question)
    if problem:
        return problem
    return _event_problem(arguments, question)


def _speech_problem(arguments: dict, question: str) -> str | None:
    """A speech call must name one of the approved sources the question names (K-109)."""
    if "source_id" not in arguments or not question:
        return None
    named = speech_grounding.speech_sources_named(question)
    if named and arguments["source_id"] not in named:
        return f"source_id must be {' or '.join(named)}"
    return None


def check_call(
    state: str,
    name: str,
    arguments: dict,
    intent: Intent,
    *,
    analysis_id: str,
    question: str = "",
    ranked_sectors: Sequence[str] = (),
) -> tuple[str, str] | None:
    """Check one proposed call in order: schema, permission of the state, intent.

    Returns ``(code, message)`` for a rejected call, ``None`` for a valid one. The message
    is short: it goes back to the model. The permitted tools are the ones the run is offered
    (``routes.offered_tools``); ``ranked_sectors`` are the sectors this run's
    ``rank_sectors_vs_index`` call ranked (a sector overview's follow-up sector).
    """
    problem = validate_tool_call(name, arguments)
    if problem is not None:
        return "INVALID_CALL", f"{name}: {problem}."
    permitted = offered_tools(state, sector_overview=_sector_overview(intent))
    if name not in permitted:
        allowed = ", ".join(permitted)
        return "TOOL_NOT_ALLOWED", f"{name} is not allowed in {state}; call one of: {allowed}."
    problem = _intent_problem(arguments, intent, analysis_id, question, ranked_sectors)
    if problem is not None:
        return "INTENT_MISMATCH", f"{name}: {problem}, as the question asks."
    return None


# --- canonical calls: what the harness calls when the model gives no valid call -------
BENCHMARK_INDEX = "XU100"
SECTOR_HORIZON_DAYS = 20  # the window of a defaulted period
SECTOR_HORIZONS = (5, 10, 20, 60)  # the horizons ``rank_sector_relative_strength`` accepts
REVERSAL_EVENT = "BOLLINGER_LOWER_TOUCH"
# Canonical event when the question names a direction but no family: the first that fits.
_EVENT_PREFERENCE = (
    REVERSAL_EVENT,
    "BOLLINGER_UPPER_TOUCH",
    *(t for t in REVERSAL_EVENT_TYPES if t not in (REVERSAL_EVENT, "BOLLINGER_UPPER_TOUCH")),
)
REVERSAL_FORWARD_DAYS = 5
WEEKDAY_PATTERN = "WEEKDAY_MEANS"
# The variant whose feature layers match the scenario; A_TECHNICAL for the rest.
DEFAULT_STRATEGY = {"SECTOR_LAGGARD": "B_TECH_SECTOR", "FUNDAMENTAL_REACTION": "C_TECH_SECTOR_FUND"}
# The fundamentals variants are defined from the test period on: ``run_backtest`` rejects
# a period that ends before it (and clamps one that only starts before it), so a period
# ending before the test period falls back to the sector variant.
FUNDAMENTALS_FROM = TEST_PERIOD[0]
PRE_FUNDAMENTALS_STRATEGY = "B_TECH_SECTOR"
MALFORMED_TOOL = "(malformed)"  # tool name recorded for a call that could not be parsed


def _grounded_event(question: str) -> dict:
    """``event_type`` (and ``direction`` for a two-sided family) grounded in the question."""
    types, direction = reversal_grounding(question) if question else (None, None)
    if types:
        event_type = types[0]
    elif direction is None:
        event_type = REVERSAL_EVENT
    else:
        event_type = next(
            t for t in _EVENT_PREFERENCE if SINGLE_DIRECTION.get(t, direction) == direction
        )
    if direction and event_type not in SINGLE_DIRECTION:
        return {"event_type": event_type, "direction": direction}
    return {"event_type": event_type}


def _trading_days(start: str, end: str) -> int:
    """Trading days in ``[start, end]`` on the calendar the tools read (the index history of
    the active snapshot); weekdays when no snapshot is readable (the fallback ignores
    exchange holidays, so it can overcount by a few days)."""
    try:
        calendar = snapshot.load_history(BENCHMARK_INDEX).index
        return int(((calendar >= start) & (calendar <= end)).sum())
    except (DataUnavailableError, ValueError, OSError):
        return int(np.busday_count(start, (date.fromisoformat(end) + timedelta(days=1))))


def sector_horizon(intent: Intent) -> int:
    """Window of the canonical sector ranking: for an explicit period, the largest allowed
    horizon that fits in its trading days (60 from 60 days up, 5 below 5); a defaulted
    period (or a defaulted bound) keeps ``SECTOR_HORIZON_DAYS``."""
    if intent.defaulted_period or intent.defaulted_bound or not (intent.start and intent.end):
        return SECTOR_HORIZON_DAYS
    days = _trading_days(intent.start, intent.end)
    return max((h for h in SECTOR_HORIZONS if h <= days), default=SECTOR_HORIZONS[0])


def with_period_horizon(name: str, arguments: dict, intent: Intent) -> dict:
    """The model's sector call with the horizon of the asked period (a copy): the window
    follows the question's period, not the model's habit of 20. Other calls unchanged."""
    explicit = not (intent.defaulted_period or intent.defaulted_bound)
    if explicit and name == "rank_sector_relative_strength" and "horizon_days" in arguments:
        return {**arguments, "horizon_days": sector_horizon(intent)}
    return arguments


def canonical_calls(
    state: str, intent: Intent, *, question: str = "", period_horizon: bool = True
) -> list[tuple[str, dict]]:
    """The calls a tool state makes for this intent, every one valid under ``check_call``
    (with the same ``question``: the reversal event follows what the question names).
    ``period_horizon=False`` keeps the fixed 20-day sector window (the fine-tuning teacher).

    A state that needs a stock while the intent names none (a sector question) has no
    canonical call: ``[]``.
    """
    ticker, period = intent.ticker, {"start": intent.start, "end": intent.end}
    as_of = intent.as_of or intent.end
    group = _intent_group(intent)
    if state == "LOAD_MARKET_DATA":
        index = [("get_index_history", {"index": BENCHMARK_INDEX, **period})]
        return [("get_stock_history", {"ticker": ticker, **period}), *index] if ticker else index
    if state == "CALCULATE_TECHNICALS" and ticker:
        return [
            ("calculate_indicators", {"ticker": ticker, **period, "indicators": []}),
            ("find_support_resistance", {"ticker": ticker, **period}),
        ]
    if state == "RUN_SECTOR_RELATIVE_ANALYSIS" and _sector_overview(intent):
        horizon = sector_horizon(intent) if period_horizon else SECTOR_HORIZON_DAYS
        return [("rank_sectors_vs_index", {"horizon_days": horizon, "as_of": as_of})]
    if state == "RUN_SECTOR_RELATIVE_ANALYSIS" and group:
        horizon = sector_horizon(intent) if period_horizon else SECTOR_HORIZON_DAYS
        arguments = {"sector": group, "horizon_days": horizon, "as_of": as_of}
        return [("rank_sector_relative_strength", arguments)]
    if state == "RUN_PATTERN_AND_REVERSAL_ANALYSIS" and ticker:
        if intent.scenario == "CALENDAR_PATTERN":
            pattern = {"ticker": ticker, "pattern": WEEKDAY_PATTERN, **period}
            return [("test_weekday_pattern", pattern)]
        event = {
            "ticker": ticker,
            **period,
            **_grounded_event(question),
            "forward_days": REVERSAL_FORWARD_DAYS,
        }
        return [("detect_reversal_events", event)]
    if state == "LOAD_FUNDAMENTALS" and ticker:
        return [
            ("get_fundamental_metrics", {"ticker": ticker, "as_of": as_of}),
            ("calculate_fundamental_change", {"ticker": ticker, "as_of": as_of}),
        ]
    if state == "LOAD_MACRO_CONTEXT":
        return [("get_macro_context", dict(period))]
    if state == "LOAD_NEWS_AND_SPEECH_CONTEXT":
        return [("get_news_events", {"ticker": ticker, **period} if ticker else dict(period))]
    if state == "RUN_BACKTEST":
        if ticker:
            universe = [ticker]
        elif group:
            universe = list(peers.resolve_sector(group).universe)
        else:
            universe = []
        strategy = DEFAULT_STRATEGY.get(intent.scenario, "A_TECHNICAL")
        if strategy in FEATURE_FILTERS and (intent.end or "") < FUNDAMENTALS_FROM:
            strategy = PRE_FUNDAMENTALS_STRATEGY
        return [("run_backtest", {"strategy": strategy, "universe": universe, **period})]
    return []


# --- model states ----------------------------------------------------------------------
# First line of every tool-state prompt: the fine-tuning teacher recognises the turn by it.
TOOL_STATE_PROMPT = "You are the tool-calling step of an educational BIST 100 analysis harness."


def _state_prompt(
    state: str, intent: Intent, *, constrained: bool = False, roles: bool = False
) -> str:
    """The system prompt of a tool state; ``constrained`` (EC-056) asks for the JSON reply
    of ``harness.constrain`` instead of native tool calls; ``roles`` (EC-046) appends the
    instruction of the state's agent role as the last line. The tools listed are the ones
    the run is offered (``routes.offered_tools``): a stock or sector run's prompt is
    unchanged by the sector overview tool."""
    tools = ", ".join(offered_tools(state, sector_overview=_sector_overview(intent)))
    lines = [
        TOOL_STATE_PROMPT,
        f"Current state: {state}. The tools of this state: {tools}."
        if constrained
        else f"Current state: {state}. Call one or more of these tools: {tools}.",
        "Use exactly these values from the question's intent: "
        f"ticker={intent.ticker}, sector={intent.sector}, start={intent.start}, "
        f"end={intent.end}, as_of={intent.as_of or intent.end}.",
        JSON_DIRECTIVE if constrained else "Answer with tool calls only, never with text.",
    ]
    if state == "RUN_BACKTEST":
        lines.append(f"Strategy variants: {', '.join(STRATEGY_VARIANTS)}.")
    if roles:
        lines.append(role_instruction(state, intent.language))
    return "\n".join(lines)


def _model_state(
    run: _Run,
    client,
    call_tool: ToolCaller,
    state: str,
    intent: Intent,
    question: str,
    max_attempts: int,
    *,
    constrained: bool = False,
    roles: bool = False,
    speech_sources: list[str] | None = None,
    period_horizon: bool = True,
) -> None:
    """One model turn in a tool state: propose, check and execute; retry, then fall back.

    ``constrained``: the turn is a JSON content turn under ``tool_call_schema`` with no
    tool list (Ollama gives no native call when a schema is set). A reply that does not
    fit the schema counts as a malformed call; a parsed call is checked like a native one.
    """
    overview = _sector_overview(intent)
    offered = offered_tools(state, sector_overview=overview)
    tools = to_ollama_tools(offered)
    schema = tool_call_schema(state, intent, tools, question=question) if constrained else None
    messages = [
        {
            "role": "system",
            "content": _state_prompt(state, intent, constrained=constrained, roles=roles),
        },
        {"role": "user", "content": question},
    ]
    allowed = ", ".join(offered)
    attempts = rejected = text_replies = 0
    executed = False
    horizon_adjusted: list[dict] = []
    while attempts < max_attempts and not executed:
        attempts += 1
        if schema is None:
            result = client.chat(
                messages, tools=tools, temperature=session.TEMPERATURE, seed=session.SEED
            )
            proposals, malformed = result.tool_calls, result.malformed_tool_call
        else:
            result = client.chat(
                messages,
                response_format=schema,
                temperature=session.TEMPERATURE,
                seed=session.SEED,
            )
            parsed = parse_constrained(result.content, schema)
            proposals = () if parsed is None else tuple(ToolCall(*call) for call in parsed)
            malformed = parsed is None
        errors: list[str] = []
        if malformed:
            # A call attempt that could not be parsed counts as a wrong tool call.
            message = f"The tool call could not be parsed; call one of: {allowed}."
            run.record(
                state,
                MALFORMED_TOOL,
                {},
                {"error": {"code": "MALFORMED_CALL", "message": message}},
                allowed=False,
                source="model",
            )
            rejected += 1
            errors.append(message)
        elif not proposals:
            text_replies += 1
            errors.append(f"A text answer is not accepted in {state}; call one of: {allowed}.")
        if overview:  # the ranking first: a follow-up sector is checked against its output
            proposals = sorted(proposals, key=lambda p: p.name != "rank_sectors_vs_index")
        for proposal in proposals:
            arguments = dict(proposal.arguments)
            problem = check_call(
                state,
                proposal.name,
                arguments,
                intent,
                analysis_id=run.analysis.analysis_id,
                question=question,
                ranked_sectors=ranked_sectors(run.analysis) if overview else (),
            )
            if problem is not None:
                code, message = problem
                run.record(
                    state,
                    proposal.name,
                    arguments,
                    {"error": {"code": code, "message": message}},
                    allowed=False,
                    source="model",
                )
                rejected += 1
                errors.append(message)
                continue
            adjusted = (
                with_period_horizon(proposal.name, arguments, intent)
                if period_horizon
                else arguments
            )
            if adjusted != arguments:
                horizon_adjusted.append(
                    {"from": arguments["horizon_days"], "to": adjusted["horizon_days"]}
                )
            run.execute(call_tool, state, proposal.name, adjusted, "model")
            executed = True
        if not executed:
            messages = [
                *messages,
                {"role": "assistant", "content": result.content},
                {"role": "user", "content": "Rejected: " + " ".join(errors)},
            ]
    fallback = not executed
    topped_up: list[str] = []
    if fallback:  # no valid call in max_attempts: the harness calls what the intent implies
        for name, arguments in canonical_calls(state, intent, question=question):
            run.execute(call_tool, state, name, arguments, "harness")
    else:  # the model's valid calls stay; the harness adds what the minimum still needs
        for name, arguments in top_up_calls(run.analysis, state, intent, question=question):
            run.execute(call_tool, state, name, arguments, "harness")
            topped_up.append(name)
    if state == "LOAD_NEWS_AND_SPEECH_CONTEXT":  # K-109: the model never asks for speech
        for name, arguments in speech_calls(run.analysis, speech_sources or []):
            run.execute(call_tool, state, name, arguments, "harness")
            topped_up.append(name)
    extra = {"topped_up": topped_up} if topped_up else {}
    if horizon_adjusted:  # the model asked another window than the period's: traced
        extra["horizon_adjusted"] = horizon_adjusted
    run.mark(
        state,
        "RAN",
        attempts=attempts,
        rejected=rejected,
        text_replies=text_replies,
        fallback=fallback,
        **extra,
    )


def ranked_sectors(analysis: session.Analysis) -> tuple[str, ...]:
    """The sectors the run's executed ``rank_sectors_vs_index`` calls ranked, in order."""
    found: list[str] = []
    for c in analysis.tool_calls:
        output = c.output if isinstance(c.output, dict) else {}
        if c.tool != "rank_sectors_vs_index" or not c.allowed or "error" in output:
            continue
        for row in output.get("sectors") or []:
            name = row.get("sector") if isinstance(row, dict) else None
            if isinstance(name, str) and name not in found:
                found.append(name)
    return tuple(found)


def _same_call_key(arguments: dict) -> dict:
    """Arguments as the tool reads them: a ticker in any case is the same stock."""
    ticker = arguments.get("ticker")
    return (
        {**arguments, "ticker": normalize_ticker(ticker)} if isinstance(ticker, str) else arguments
    )


def speech_calls(analysis: session.Analysis, source_ids: list[str]) -> list[tuple[str, dict]]:
    """``get_speech_features`` for each named approved source (K-109), unless that call
    already ran (the model's own call is kept, never repeated)."""
    ran = {
        c.arguments.get("source_id")
        for c in analysis.tool_calls
        if c.tool == "get_speech_features" and c.allowed
    }
    return [
        ("get_speech_features", {"source_id": source_id})
        for source_id in source_ids
        if source_id not in ran
    ]


def top_up_calls(
    analysis: session.Analysis, state: str, intent: Intent, *, question: str = ""
) -> list[tuple[str, dict]]:
    """Canonical calls of the state that the scenario's minimum evidence still needs.

    A call is added when its tool supplies a ``(tool, field)`` kind of a requirement of
    ``evidence.MINIMUM`` that no executed call has met yet, and the same call (tool and
    arguments) has not run already. So one partial model call (``calculate_indicators``
    with only ``BOLLINGER``, ``get_fundamental_metrics`` without
    ``calculate_fundamental_change``) no longer decides what evidence the analysis has.
    """
    missing = set(missing_requirements(build_evidence(analysis, language="en"), intent.scenario))
    needed = {
        tool
        for name, kinds in MINIMUM.get(intent.scenario, ())
        if name in missing
        for tool, _ in kinds
    }
    ran = [
        (c.tool, _same_call_key(c.arguments))
        for c in analysis.tool_calls
        if c.allowed and isinstance(c.output, dict) and "error" not in c.output
    ]
    calls = []
    for name, arguments in canonical_calls(state, intent, question=question):
        if name in needed and (name, _same_call_key(arguments)) not in ran:
            calls.append((name, arguments))
    return calls
