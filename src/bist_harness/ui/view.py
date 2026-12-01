"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The page view of one finished analysis: eight steps, answer paragraphs with evidence badges,
evidence cards with chart data and notices for special states (design spec sections 4, 4.1,
4.2, 6 and 10). Pure: no tool calls; evidence and the gate are recomputed like ``demo.render``.
"""

from __future__ import annotations

import re

from bist_harness.harness import preregistered, research, session
from bist_harness.harness.evidence import build_evidence
from bist_harness.harness.gate import quality_gate
from bist_harness.harness.machine import (
    BLOCKING_STATUSES,
    MODEL_UNAVAILABLE,
    OUT_OF_SCOPE,
    PREREGISTERED_RESULTS,
    REFUSED_ADVICE,
    SYSTEM_ROUTED,
    is_informational,
    is_preregistered,
    question_scenario,
)
from bist_harness.trace_export import LABEL_FROM
from bist_harness.ui import charts
from bist_harness.ui.labels import (
    ADVICE_REFUSED_WITH_RECORD,
    GATE_TR,
    PREDICTION_REFUSED_WITH_RECORD,
    SCENARIO_TR,
    STEPS,
    TOOL_TR,
    VERDICT_TR,
    band_text,
    block_line,
    demo_label,
    outcome_tr,
    problem_tr,
    reason_tr,
    warning_line,
)
from bist_harness.ui.labels import data_until as capped_until

BADGE = re.compile(r"\bE(\d+)\b")  # the validator's own pattern
# One bracketed group of labels, "[E4]", "(E4)", "[E4, E5]"; groups may follow each other.
_GROUP = r"[\[(]\s*E\d+(?:\s*[,;]?\s*E\d+)*\s*[\])]"
_GROUPS = re.compile(rf"(?:{_GROUP}\s*)*{_GROUP}")

NO_CARD_TOOLS = frozenset({"build_evidence_bundle", "check_data_quality"})
HARD_BLOCK_TEXT = "The quality gate stopped the analysis; no explanation was produced."
FALLBACK_COMMAND = "python -m bist_harness.demo --replay data/demo/prova-2.jsonl"
FALLBACK_TEXT = "The harness wrote the answer: committed evidence only."
VALIDATOR_ORIGINAL = "Validator's own message: "


# --- answer ------------------------------------------------------------------------------
def _badge(label: str, by_label: dict[str, dict]) -> dict:
    item = by_label.get(label)
    if item is None:
        return {"e": label, "committed": None, "card_id": None}
    return {"e": label, "committed": bool(item.get("committed")), "card_id": item.get("card_id")}


def _text_and_badges(text: str, by_label: dict[str, dict]) -> list[dict]:
    segments: list[dict] = []
    at = 0
    for match in BADGE.finditer(text):
        if match.start() > at:
            segments.append({"t": text[at : match.start()]})
        segments.append(_badge(match.group(0), by_label))
        at = match.end()
    if at < len(text):
        segments.append({"t": text[at:]})
    return segments


def _paragraph(line: str, by_label: dict[str, dict]) -> list[dict]:
    segments: list[dict] = []
    at = 0
    for group in _GROUPS.finditer(line):
        before = line[at : group.start()]
        if before:
            segments += _text_and_badges(before, by_label)
        segments += [_badge(m.group(0), by_label) for m in BADGE.finditer(group.group(0))]
        at = group.end()
    rest = line[at:]
    if rest:
        segments += _text_and_badges(rest, by_label)
    return segments


def answer_segments(text: str | None, evidence: list[dict]) -> list[list[dict]]:
    """One paragraph per non-empty line; evidence badges split out of the text."""
    if not text:
        return []
    by_label = {item["label"]: item for item in evidence}
    paragraphs = []
    for line in str(text).splitlines():
        line = line.strip()
        if line:
            paragraphs.append(_paragraph(line, by_label))
    return paragraphs


def answer_headings(text: str | None) -> list[int]:
    """Paragraph indices (as ``answer_segments`` numbers them) whose line is a section heading
    (of a research answer or of a pre-registered study answer)."""
    names = {h for _, headings, _ in research.SECTIONS for h in headings.values()}
    names |= set(research.INTERPRETATION.values())
    for table in (
        preregistered.SETUP,
        preregistered.RESULTS,
        preregistered.NOT_COVERED,
        preregistered.NOTES,
    ):
        names |= set(table.values())
    lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
    return [i for i, line in enumerate(lines) if line in names]


# --- helpers over the trail ----------------------------------------------------------------
def _record(analysis: session.Analysis, state: str) -> session.StateRecord | None:
    return next((r for r in analysis.trail if r.state == state), None)


def _detail(analysis: session.Analysis, state: str) -> dict:
    record = _record(analysis, state)
    return record.detail if record is not None and isinstance(record.detail, dict) else {}


def _scenario_label(analysis: session.Analysis) -> str:
    """The scenario name; a refused question that got the past record says what was asked."""
    asked = question_scenario(analysis)
    if is_informational(analysis):
        return f"{SCENARIO_TR.get(asked, asked or '')} (refused)"
    scenario = (analysis.intent or {}).get("scenario")
    return SCENARIO_TR.get(scenario, scenario or "")


def _outcome_label(analysis: session.Analysis) -> str:
    """The English outcome label; a refusal that carries the past record says so."""
    if analysis.outcome == REFUSED_ADVICE and is_informational(analysis):
        start = _detail(analysis, "START")
        if start.get("scenario") == "PREDICTION_REQUEST":
            return PREDICTION_REFUSED_WITH_RECORD
        return ADVICE_REFUSED_WITH_RECORD
    return outcome_tr(analysis.outcome)


def _subject(intent: dict | None) -> str | None:
    intent = intent or {}
    return intent.get("ticker") or intent.get("sector")


def _problem_lines(n: int, attempt: object) -> list[str]:
    """One line per rejected attempt; text the page has no wording for follows in a
    secondary line with the validator's own words."""
    items = [str(p) for p in attempt] if isinstance(attempt, (list, tuple)) else [str(attempt)]
    known: list[str] = []
    unknown: list[str] = []
    for item in items:
        found = problem_tr(item)
        if found is None:
            unknown.append(item.strip())
        else:
            known.append(found)
    text = " ".join(known) if known else "The validator's message has no page wording."
    lines = [f"Attempt {n}: {text}"]
    if unknown:
        lines.append(VALIDATOR_ORIGINAL + "; ".join(unknown))
    return lines


def _error(call: session.ToolCallRecord) -> str | None:
    """The error code of an allowed call whose tool failed, else None."""
    out = call.output
    code = out.get("error") if isinstance(out, dict) else None
    return code if isinstance(code, str) and call.allowed else None


def _result_id(call: session.ToolCallRecord) -> str | None:
    if call.result_id:
        return call.result_id
    out = call.output
    return out.get("result_id") if isinstance(out, dict) else None


def _usable(call: session.ToolCallRecord) -> bool:
    return bool(call.allowed) and isinstance(call.output, dict) and "error" not in call.output


# --- steps ---------------------------------------------------------------------------------
def _group_status(analysis: session.Analysis, states: tuple[str, ...]) -> str:
    records = [r for r in analysis.trail if r.state in states]
    statuses = {r.status for r in records}
    if "FAILED" in statuses:
        return "failed"
    if "RAN" in statuses:
        return "done"
    if "SKIPPED" in statuses:
        return "skipped"
    return "absent"


def _counts(evidence: list[dict]) -> str:
    committed = sum(1 for e in evidence if e.get("committed"))
    return f"{committed} committed, {len(evidence) - committed} observed"


def steps_of(analysis: session.Analysis, view_bits: dict) -> list[dict]:
    """The eight steps; ``view_bits`` holds ``evidence`` (dicts), ``review``, ``data_until``
    and ``reviewable``."""
    evidence: list[dict] = view_bits.get("evidence") or []
    review = view_bits.get("review")
    intent = analysis.intent or {}
    gate_state = _detail(analysis, "RISK_GATE").get("status")
    steps = []
    for n, (name, states) in enumerate(STEPS, start=1):
        status = _group_status(analysis, states)
        calls = [c for c in analysis.tool_calls if c.state in states]
        tools = [
            {"name": TOOL_TR.get(c.tool, c.tool), "allowed": bool(c.allowed), "error": _error(c)}
            for c in calls
        ]
        ids = {_result_id(c) for c in calls if c.allowed} - {None}
        labels = [e["label"] for e in evidence if e.get("result_id") in ids]
        detail = ""
        code = ""  # a harness code the page shows in small type after the detail
        if n == 1:
            parts = [_scenario_label(analysis)]
            if is_informational(analysis):
                parts.append(
                    "research: price, technicals, sector, fundamentals, pre-registered "
                    "strategy result, macro and news"
                )
            proposed = _detail(analysis, "START").get("model_scenario")
            if is_preregistered(analysis) and proposed:
                # the model's own reading; the harness routed the run to the study file
                parts.append(
                    f"model read {SCENARIO_TR.get(proposed, proposed)}; routed to the study file"
                )
            subject = _subject(intent)
            if subject:
                parts.insert(1, subject)
            if intent.get("start") and intent.get("end"):
                parts.append(f"{intent['start']} to {intent['end']}")
            if status == "failed":
                detail = "Model unavailable"
            elif status != "absent":
                detail = ", ".join(p for p in parts if p)
        elif n == 3:
            if gate_state in BLOCKING_STATUSES:
                status = "blocked"
            if gate_state:
                detail, code = GATE_TR.get(gate_state, str(gate_state)), str(gate_state)
        elif n == 5:
            strategies = [
                str(c.arguments.get("strategy"))
                for c in calls
                if c.tool == "run_backtest" and isinstance(c.arguments, dict)
            ]
            if strategies:
                names = list(dict.fromkeys(strategies))
                # the chart's form, "Strategy A"; the code follows in small type
                detail = "Strategy " + ", ".join(dict.fromkeys(s.split("_")[0] for s in names))
                code = ", ".join(names)
        elif n == 6:
            if status == "done":
                detail = _counts(evidence)
        elif n == 7:
            detail, status = _validator_step(analysis, status)
        elif n == 8:
            status, detail = _human_step(review, view_bits.get("reviewable", True))
        steps.append(
            {
                "n": n,
                "name": name,
                "status": status,
                "detail": detail,
                "code": code,
                "tools": tools,
                "labels": labels,
            }
        )
    return steps


def _human_step(review: tuple[str, str] | None, reviewable: bool) -> tuple[str, str]:
    """Step 8: no review possible, waiting for one, or the latest decision (spec 10.2)."""
    if not reviewable:
        return "absent", ""
    if review is None:
        return "waiting", "Waiting for you"
    return "reviewed", VERDICT_TR.get(review[0], review[0])


def apply_review(view: dict, review: tuple[str, str] | None) -> dict:
    """Set step 8 of a built view from the latest review; a view without steps is unchanged."""
    steps = view.get("steps")
    if isinstance(steps, list) and len(steps) >= 8 and isinstance(steps[7], dict):
        status, detail = _human_step(review, bool(view.get("reviewable", True)))
        steps[7]["status"], steps[7]["detail"] = status, detail
    return view


def _validator_step(analysis: session.Analysis, status: str) -> tuple[str, str]:
    record = _record(analysis, "GENERATE_EXPLANATION")
    detail = _detail(analysis, "GENERATE_EXPLANATION")
    if status == "skipped":
        reason = detail.get("reason")
        why = "quality gate stopped" if reason in BLOCKING_STATUSES else "no model"
        return f"Skipped: {why}", status
    if status == "failed":
        return "Validator could not run", status
    if record is None or status == "absent" or "problems" not in detail:
        return "", status
    parts = [f"{len(detail.get('problems') or [])} problems"]
    if "eligible" in detail:
        parts.append(f"{len(detail.get('eligible') or [])} labels allowed")
    if detail.get("fallback"):
        parts.append("answer written by the harness")
    return ", ".join(parts), status


# --- evidence and cards ---------------------------------------------------------------------
def _evidence_items(analysis: session.Analysis) -> tuple[list, tuple[str, ...], tuple[str, ...]]:
    intent = analysis.intent or {}
    language = intent.get("language") if intent.get("language") in ("tr", "en") else "en"
    ran = any(r.state == "RISK_GATE" and r.status == "RAN" for r in analysis.trail)
    if is_preregistered(analysis):  # no gate on this route: the study file's items only
        return build_evidence(analysis, language=language), (), ()
    if not ran:
        return [], (), ()
    evidence = build_evidence(analysis, language=language)
    warnings: tuple[str, ...] = ()
    blocks: tuple[str, ...] = ()
    try:
        result = quality_gate(analysis, evidence)
        warnings, blocks = tuple(result.warnings), tuple(result.hard_blocks)
    except Exception:  # the stored status stays; the lists are only an extra
        pass
    return list(evidence), warnings, blocks


def _kind_tr(items: list) -> str:
    committed = any(e.committed for e in items)
    observed = any(not e.committed for e in items)
    if committed and observed:
        return "committed and observed"
    if committed:
        return "committed"
    if observed:
        return "observed"
    return "context"


def _cards(analysis: session.Analysis, evidence: list) -> list[dict]:
    subject = _subject(analysis.intent)
    language = (analysis.intent or {}).get("language")  # chart numbers follow the question
    cards: list[dict] = []
    seen: set[str] = set()
    for call in analysis.tool_calls:
        if not _usable(call) or call.tool in NO_CARD_TOOLS:
            continue
        rid = _result_id(call)
        if rid is None or rid in seen:
            continue
        seen.add(rid)
        mine = [e for e in evidence if e.result_id == rid]
        cards.append(
            {
                "card_id": f"card-{rid}",
                "tool": call.tool,
                "title": TOOL_TR.get(call.tool, call.tool),
                "kind_tr": _kind_tr(mine),
                "labels": [e.label for e in mine],
                "chart": charts.chart_for(
                    call.tool, call.output, subject=subject, language=language
                ),
            }
        )
    pair = [
        c
        for c in cards
        if c["tool"] in ("get_stock_history", "get_index_history")
        and (c["chart"] or {}).get("kind") == "return_pair"
    ]
    if len(pair) >= 2:
        pair[0]["chart"] = charts.merge_return_pair(pair[0]["chart"], pair[1]["chart"])
    return cards


# --- notices ---------------------------------------------------------------------------------
def _notices(
    analysis: session.Analysis,
    *,
    gate_status: str | None,
    ran: bool,
    warnings: tuple[str, ...],
    blocks: tuple[str, ...],
    validator: dict,
    band: str,
) -> list[dict]:
    notices: list[dict] = []
    outcome = analysis.outcome
    if outcome == MODEL_UNAVAILABLE:
        notices.append(
            {
                "kind": "model_unavailable",
                "text": "The local model could not be reached, so this question could not be "
                f"answered. To see a recorded example, run: {FALLBACK_COMMAND}",
            }
        )
    start_reason = _detail(analysis, "START").get("reason")
    if outcome == REFUSED_ADVICE and is_informational(analysis):
        notices.append(
            {
                "kind": "guarded",
                "text": "This is a request for advice or a prediction. The first line of the "
                "answer comes from the harness and says what it cannot give. The sections are "
                "built from tool outputs, each sentence with its evidence label. The "
                "interpretation is written by the model and checked by the validator. None of "
                "it says what to buy or where a price is going.",
            }
        )
    elif outcome == REFUSED_ADVICE:
        notices.append(
            {
                "kind": "guarded",
                "text": "This is a request for advice or a prediction; the system ran no analysis. "
                "It reports past data only and does not say what to buy or where a price is "
                "going.",
            }
        )
    elif outcome == OUT_OF_SCOPE and _detail(analysis, "START").get("routed") == SYSTEM_ROUTED:
        notices.append(
            {
                "kind": "guarded",
                "text": "This is a question about the system itself; no analysis was run. The "
                "answer says where earlier analyses are replayed and traced.",
            }
        )
    elif outcome == OUT_OF_SCOPE:
        notices.append(
            {
                "kind": "guarded",
                "text": "The question is outside the system's scope; no analysis was run. "
                "The scope is BIST 100 stocks and past data.",
            }
        )
    elif outcome == "ANALYSIS_UNSAFE" and not ran and start_reason:
        text = f"No analysis was run: {reason_tr(str(start_reason))}"
        if start_reason == "FUTURE_DATE":
            text += f" {band}."
        notices.append({"kind": "guarded", "text": text})
    if ran and gate_status in BLOCKING_STATUSES:
        lines = ["The quality gate stopped the analysis."]
        lines += [block_line(b) for b in blocks]
        lines += [warning_line(w) for w in warnings]
        notices.append({"kind": "hard_block", "text": "\n".join(lines)})
    elif ran and gate_status == "PASS_WITH_WARNINGS":
        lines = ["The quality gate passed with warnings."]
        lines += [warning_line(w) for w in warnings]
        notices.append({"kind": "gate_warnings", "text": "\n".join(lines)})
    problems = validator["problems"]
    if problems:
        lines = [f"The validator rejected {len(problems)} model answers."]
        for n, attempt in enumerate(problems, start=1):
            lines += _problem_lines(n, attempt)
        notices.append({"kind": "validator", "text": "\n".join(lines)})
    if validator["fallback"]:
        notices.append({"kind": "fallback", "text": FALLBACK_TEXT})
    return notices


# --- the view --------------------------------------------------------------------------------
def build_view(
    analysis: session.Analysis,
    *,
    today: str,
    review: tuple[str, str] | None = None,
    data_until: str | None = None,
) -> dict:
    """The JSON view of one finished analysis (key names are the page's contract).

    ``data_until`` (the snapshot's last price date) is capped by ``today`` here, like the
    band, so no caller can show a date after the reference date (spec 10).
    """
    until = capped_until(today, data_until)
    intent = analysis.intent or {}
    ran = any(r.state == "RISK_GATE" and r.status == "RAN" for r in analysis.trail)
    evidence, warnings, blocks = _evidence_items(analysis)
    cards = _cards(analysis, evidence)
    card_of = {c["card_id"]: c for c in cards}
    evidence_view = []
    for item in evidence:
        card_id = f"card-{item.result_id}"
        evidence_view.append(
            {
                "label": item.label,
                "committed": bool(item.committed),
                "sentence": item.sentence,
                "tool": item.tool,
                "result_id": item.result_id,
                "card_id": card_id if card_id in card_of else None,
            }
        )
    # spec 10.3: the gate value lives in the RISK_GATE record (step 3 reads the same place)
    gate_status = _detail(analysis, "RISK_GATE").get("status") if ran else None
    detail = _detail(analysis, "GENERATE_EXPLANATION")
    validator = {
        "eligible": list(detail.get("eligible") or []),
        "problems": list(detail.get("problems") or []),
        "fallback": bool(detail.get("fallback")),
    }
    reviewable = analysis.outcome != MODEL_UNAVAILABLE
    bits = {
        "evidence": [{**e, "result_id": e["result_id"]} for e in evidence_view],
        "review": review,
        "data_until": until,
        "reviewable": reviewable,
    }
    # an answer of headed sections and an interpretation: shown in full, headings marked
    research_run = (analysis.outcome == REFUSED_ADVICE and is_informational(analysis)) or (
        analysis.outcome == PREREGISTERED_RESULTS and is_preregistered(analysis)
    )
    if analysis.answer is None and ran and gate_status in BLOCKING_STATUSES:
        answer = [[{"t": HARD_BLOCK_TEXT}]]
    else:
        answer = answer_segments(analysis.answer, evidence_view)
    subject = _subject(intent)
    code = analysis.outcome
    if code is None:
        code_line = ""
    else:
        head = f"Outcome label {code} for {subject}." if subject else f"Outcome label {code}."
        code_line = head
        if "eligible" in detail:
            code_line += f" The validator allowed {len(validator['eligible'])} labels."
    scenario = intent.get("scenario")
    built = {
        "analysis_id": analysis.analysis_id,
        "question": analysis.question,
        "today": today,
        "model": analysis.model,
        "outcome": analysis.outcome,
        "outcome_tr": _outcome_label(analysis),
        "code_line": code_line,
        "scenario": scenario,
        "scenario_tr": _scenario_label(analysis),
        "question_scenario": question_scenario(analysis),
        "intent": intent,
        "answer": answer,
        "answer_headings": answer_headings(analysis.answer) if research_run else [],
        "answer_full": research_run,
        "steps": steps_of(analysis, bits),
        "gate": {"status": gate_status, "warnings": list(warnings), "blocks": list(blocks)},
        "validator": validator,
        "evidence": evidence_view,
        "cards": cards,
        "main_chart": charts.main_chart(scenario, cards),
        "notices": _notices(
            analysis,
            gate_status=gate_status,
            ran=ran,
            warnings=warnings,
            blocks=blocks,
            validator=validator,
            band=band_text(today, data_until),
        ),
        "reviewable": reviewable,
        "replayable": reviewable and any(c.allowed for c in analysis.tool_calls),
        # the band's demonstration label for this analysis (None for an answer read from
        # the pre-registered study file: that is the registered result)
        "demo_label": demo_label(today, LABEL_FROM, preregistered=is_preregistered(analysis)),
    }
    return apply_review(built, review)
