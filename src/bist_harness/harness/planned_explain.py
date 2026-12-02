"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

GENERATE_EXPLANATION on the planned path (design 2026-12-02 §7).

The model answers every sub-question of the plan in its own paragraph (``S1: ...``), from the
evidence grouped under it, then one sentence on the action label. The reply is checked by the
legacy validator (citations, numbers and dates against the committed evidence, advice
wording, company names, the fixed lines) plus a coverage check: every sub-question id once,
in plan order; a non-judgement paragraph cites its own group or is the fixed not-computed
sentence; a judgement paragraph cites something. An unanswerable sub-question's paragraph is
the harness's: the fixed sentence with the plan's reason. One retry with the problems, then the
grouped fallback (each sub-question's evidence sentences under its id).
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from bist_harness.harness import session
from bist_harness.harness import validator as v
from bist_harness.harness.actions import eligible_actions
from bist_harness.harness.evidence import DISCLAIMER, LANGUAGES, Evidence
from bist_harness.harness.plan import Plan, SubQuestion, reason_text
from bist_harness.harness.planned_evidence import LABEL_GROUP

NOT_COMPUTED = {
    "tr": "Bu alt soru mevcut araçlarla hesaplanamıyor.",
    "en": "This sub-question cannot be computed with the available tools.",
}
LABEL_HEADING = {"tr": "Etiket ve kontrol kanıtı", "en": "Label and control evidence"}
_ID_AT_LINE = re.compile(r"^[ \t]*\**(S\d+)\**[ \t]*:", re.MULTILINE)
_LABEL = re.compile(r"\bE\d+\b")


def _paragraphs(text: str) -> list[tuple[str, str]]:
    """``[(id, body), ...]`` in text order; a body runs to the next id at a line start."""
    matches = list(_ID_AT_LINE.finditer(text))
    found = []
    for n, match in enumerate(matches):
        end = matches[n + 1].start() if n + 1 < len(matches) else len(text)
        found.append((match[1], text[match.end() : end].strip()))
    return found


def _is_not_computed(body: str, language: str) -> bool:
    first = body.split("\n", 1)[0].strip()
    return first.startswith(NOT_COMPUTED[language]) or first.startswith(
        NOT_COMPUTED["en" if language == "tr" else "tr"]
    )


def coverage_problems(
    text: str, plan: Plan, groups: dict[str, list[str]], language: str = "tr"
) -> list[str]:
    """Problems of the sub-question structure of a reply; empty when it is complete."""
    problems: list[str] = []
    paragraphs = _paragraphs(text)
    ids = [sub_id for sub_id, _ in paragraphs]
    expected = [s.id for s in plan.subquestions]
    for sub_id in expected:
        count = ids.count(sub_id)
        if count == 0:
            problems.append(f"sub-question {sub_id} has no paragraph starting with '{sub_id}:'")
        elif count > 1:
            problems.append(f"sub-question {sub_id} has {count} paragraphs; write one")
    unknown = [i for i in ids if i not in expected]
    if unknown:
        problems.append(f"paragraphs for unknown sub-questions: {', '.join(unknown)}")
    present = [i for i in ids if i in expected]
    if present != sorted(present, key=expected.index):
        problems.append(f"the sub-questions are not answered in order {', '.join(expected)}")
    by_id = {s.id: s for s in plan.subquestions}
    for sub_id, body in paragraphs:
        sub = by_id.get(sub_id)
        if sub is None or sub.unanswerable or _is_not_computed(body, language):
            continue
        cited = set(_LABEL.findall(body))
        if sub.kind == "JUDGEMENT":
            if not cited:
                problems.append(f"{sub_id} (a judgement) cites no evidence item")
        elif not cited & set(groups.get(sub_id, ())):
            own = ", ".join(groups.get(sub_id, ())) or "none"
            problems.append(
                f"{sub_id} cites none of its own evidence items ({own}); cite them or write "
                f"exactly: {sub_id}: {NOT_COMPUTED[language]}"
            )
    return problems


def _for_validation(text: str, plan: Plan, language: str) -> str:
    """The reply as the legacy validator reads it: the ids and the harness-owned paragraphs
    (unanswerable ones, the fixed not-computed sentence) removed."""
    unanswerable = {s.id for s in plan.subquestions if s.unanswerable}
    paragraphs = _paragraphs(text)
    if not paragraphs:
        return text
    kept = [text[: _ID_AT_LINE.search(text).start()].strip()]
    for sub_id, body in paragraphs:
        if sub_id in unanswerable:
            # the harness writes this paragraph; keep only what follows it on later lines
            # that is not part of it (the label sentence and fixed lines stay below)
            body = body.split("\n", 1)[1] if "\n" in body else ""
        elif _is_not_computed(body, language):
            first, _, rest = body.partition("\n")
            tail = first.strip()[len(NOT_COMPUTED[language]) :].strip()
            body = "\n".join(p for p in (tail, rest) if p)
        kept.append(body)
    return "\n".join(p for p in kept if p)


def _harness_paragraphs(text: str, plan: Plan, language: str) -> str:
    """Write the harness's own paragraph for every unanswerable sub-question."""
    by_id = {s.id: s for s in plan.subquestions}

    def replace(sub: SubQuestion) -> str:
        return f"{sub.id}: {NOT_COMPUTED[language]} ({reason_text(sub, language)})"

    out: list[str] = []
    matches = list(_ID_AT_LINE.finditer(text))
    if not matches:
        return text
    out.append(text[: matches[0].start()])
    for n, match in enumerate(matches):
        end = matches[n + 1].start() if n + 1 < len(matches) else len(text)
        sub = by_id.get(match[1])
        chunk = text[match.start() : end]
        if sub is not None and sub.unanswerable:
            first, sep, rest = chunk.partition("\n")
            chunk = replace(sub) + (sep + rest if rest.strip() else sep)
        out.append(chunk)
    return "".join(out)


def _system_prompt(
    eligible: Sequence[str], language: str, defaulted: bool, bound: str | None
) -> str:
    base = v._system_prompt(eligible, language, defaulted, bound)
    fixed = NOT_COMPUTED[language]
    return "\n".join(
        [
            base,
            "Sub-question rules:",
            "A. The user message lists sub-questions S1..Sn, each followed by its evidence. "
            "Answer every sub-question in order, each in its own paragraph that starts on a "
            "new line with its id, for example 'S1: ...'.",
            f"B. If a sub-question's evidence does not answer it, its paragraph is exactly: "
            f"'S2: {fixed}' (with its own id).",
            "C. A JUDGEMENT sub-question is answered by interpreting the evidence of the "
            "other sub-questions; cite the items you interpret; add no new number.",
            "D. If a tool definition item differs from the question's wording (another event "
            "definition, another horizon, another exit day), say so in that paragraph and "
            "cite the definition item.",
            "E. A sub-question marked 'answered by the harness' gets the paragraph "
            f"'Sn: {fixed}' only.",
            "F. After the sub-questions, write one sentence on the action label citing the "
            "label and control evidence, then the fixed lines.",
        ]
    )


def _user_prompt(
    question: str, plan: Plan, groups: dict[str, list[str]], evidence: Sequence[Evidence]
) -> str:
    by_label = {e.label: e for e in evidence}
    parts = [f"Question: {question}", ""]
    for sub in plan.subquestions:
        head = f"{sub.id} ({sub.kind}): {sub.ask}"
        if sub.unanswerable:
            parts += [f"{head}  [answered by the harness: {sub.unanswerable}]", ""]
            continue
        labels = groups.get(sub.id, [])
        lines = [f"{label}: {by_label[label].sentence}" for label in labels]
        parts += [head, "Evidence:", *(lines or ["(none)"]), ""]
    label_lines = [f"{label}: {by_label[label].sentence}" for label in groups.get(LABEL_GROUP, [])]
    if label_lines:
        parts += ["Label and control evidence:", *label_lines]
    return "\n".join(parts).rstrip()


def grouped_fallback(
    evidence: Sequence[Evidence],
    groups: dict[str, list[str]],
    plan: Plan,
    language: str,
    defaulted: bool,
    bound: str | None = None,
) -> str:
    """The fallback answer: each sub-question's evidence sentences under its id."""
    by_label = {e.label: e for e in evidence}
    lines = [v.FALLBACK_ACTION]
    for sub in plan.subquestions:
        if sub.unanswerable:
            lines.append(f"{sub.id}: {NOT_COMPUTED[language]} ({reason_text(sub, language)})")
            continue
        labels = groups.get(sub.id, [])
        if sub.kind == "JUDGEMENT" or not labels:
            lines.append(f"{sub.id}: {sub.ask}")
            if not labels and sub.kind != "JUDGEMENT":
                lines.append(NOT_COMPUTED[language])
            continue
        lines.append(f"{sub.id}: {sub.ask}")
        lines += [f"{label}: {by_label[label].sentence}" for label in labels]
    if groups.get(LABEL_GROUP):
        lines.append(f"{LABEL_HEADING[language]}:")
        lines += [f"{label}: {by_label[label].sentence}" for label in groups[LABEL_GROUP]]
    if defaulted:
        lines.append(v.period_note(language, bound))
    lines.append(DISCLAIMER[language])
    return "\n".join(lines)


def planned_explanation(
    analysis,
    client,
    evidence: Sequence[Evidence],
    groups: dict[str, list[str]],
    plan: Plan,
    gate,
    label_ev: Sequence[Evidence],
) -> v.Explanation:
    """GENERATE_EXPLANATION on the planned path; the label space comes from ``label_ev``."""
    intent = analysis.intent or {}
    language = str(intent.get("language")) if intent.get("language") in LANGUAGES else "en"
    defaulted = bool(intent.get("defaulted_period"))
    bound = intent.get("defaulted_bound")
    evidence = list(evidence)
    eligible = list(eligible_actions(analysis, list(label_ev), gate))
    notes = v.harness_notes(analysis, language)
    fallback_text = v._with_note(
        grouped_fallback(evidence, groups, plan, language, defaulted, bound), notes, language
    )
    if not any(e.committed for e in evidence):
        return v.Explanation(v.FALLBACK_ACTION, fallback_text, eligible, fallback=True)
    messages = [
        {"role": "system", "content": _system_prompt(eligible, language, defaulted, bound)},
        {"role": "user", "content": _user_prompt(analysis.question, plan, groups, evidence)},
    ]
    problems: list[list[str]] = []
    for attempt in (1, 2):
        result = client.chat(
            messages,
            response_format=v.explanation_schema(eligible),
            temperature=session.TEMPERATURE,
            seed=session.SEED,
        )
        parsed = v._parse(result.content)
        if parsed is None:
            found = [v.NOT_JSON]
        else:
            action, text = parsed
            found = coverage_problems(text, plan, groups, language)
            found += v.validate_explanation(
                _for_validation(text, plan, language),
                action=action,
                eligible=eligible,
                evidence=evidence,
                question=analysis.question,
                language=language,
                defaulted_period=defaulted,
                defaulted_bound=bound,
                scenario=intent.get("scenario"),
            )
            if not found:
                shown = _harness_paragraphs(text, plan, language)
                return v.Explanation(
                    action, v._with_note(shown, notes, language), eligible, attempt, False, problems
                )
        problems.append(found)
        messages = [
            *messages,
            {"role": "assistant", "content": result.content},
            {
                "role": "user",
                "content": "Rejected: " + "; ".join(found) + ". Answer again with the JSON "
                "object and fix every problem.",
            },
        ]
    return v.Explanation(v.FALLBACK_ACTION, fallback_text, eligible, len(problems), True, problems)
