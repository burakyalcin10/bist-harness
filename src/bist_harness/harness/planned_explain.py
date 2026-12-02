"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

GENERATE_EXPLANATION on the planned path (design 2026-12-02 §7, staged; decision G-10).

The answer is assembled by the harness, one paragraph per sub-question in plan order
(``S1: ...``), so no sub-question can be skipped, merged or invented:

* an answerable sub-question gets its own explanation turn — the legacy explanation prompt
  and validator (citations, numbers and dates, advice wording, company names), over its own
  evidence group only, with the sub-question as the question;
* a ``JUDGEMENT`` sub-question gets a turn over the other sub-questions' evidence;
* an unanswerable one gets the fixed sentence with the plan's reason (harness text);
* the action label comes from the legacy explanation turn over the label evidence (the
  scenario minimum on the intent's subject, §6): the answer of a ``LABEL`` sub-question,
  else shown last under its own heading.

A turn rejected twice shows its evidence sentences instead (marked as the fallback).
"""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence

from bist_harness.harness import session
from bist_harness.harness import validator as v
from bist_harness.harness.actions import eligible_actions
from bist_harness.harness.evidence import DISCLAIMER, LANGUAGES, Evidence
from bist_harness.harness.plan import Plan, SubQuestion, reason_text

NOT_COMPUTED = {
    "tr": "Bu alt soru mevcut araçlarla hesaplanamıyor.",
    "en": "This sub-question cannot be computed with the available tools.",
}
LABEL_HEADING = {"tr": "Etiket ve kontrol kanıtı", "en": "Label and control evidence"}
FALLBACK_HEAD = {
    "tr": "(model açıklaması doğrulanamadı; kanıt cümleleri)",
    "en": "(the model's explanation did not validate; the evidence sentences)",
}
MAX_JUDGEMENT_LINES = 40


def _sub_prompt(eligible: Sequence[str], language: str) -> str:
    base = v._system_prompt(eligible, language, False, None)
    return "\n".join(
        [
            base,
            "Answer only the question of the user message, from its evidence.",
            "If a 'Tool definition' item differs from the question's wording (another event "
            "definition, horizon or exit day), say so and cite it.",
            f"If the evidence does not answer the question, the explanation is exactly: "
            f"{NOT_COMPUTED[language]}",
        ]
    )


def _view(evidence: Sequence[Evidence], labels: Sequence[str]) -> list[Evidence]:
    keep = set(labels)
    return [dataclasses.replace(e, committed=e.label in keep) for e in evidence]


def _turn(
    client,
    *,
    ask: str,
    labels: Sequence[str],
    evidence: Sequence[Evidence],
    eligible: Sequence[str],
    language: str,
    question: str,
    scenario: str | None,
) -> tuple[str | None, list[list[str]]]:
    """One sub-question's explanation: its text without the disclaimer, or ``None`` after a
    second rejection; and the problems of the rejected replies."""
    view = _view(evidence, labels)
    committed = [e for e in view if e.committed]
    messages = [
        {"role": "system", "content": _sub_prompt(eligible, language)},
        {"role": "user", "content": v._user_prompt(ask, committed)},
    ]
    problems: list[list[str]] = []
    for _ in (1, 2):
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
            body, _ = v._strip_line(text, DISCLAIMER[language])
            if body.strip().startswith(NOT_COMPUTED[language]):
                return NOT_COMPUTED[language], problems
            found = v.validate_explanation(
                text,
                action=action,
                eligible=eligible,
                evidence=view,
                question=question,
                language=language,
                scenario=scenario,
            )
            if not found:
                return body.strip(), problems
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
    return None, problems


def _sentences(evidence: Sequence[Evidence], labels: Sequence[str]) -> list[str]:
    by_label = {e.label: e for e in evidence}
    return [f"{label}: {by_label[label].sentence}" for label in labels if label in by_label]


def _judgement_labels(plan: Plan, groups: dict[str, list[str]], sub: SubQuestion) -> list[str]:
    labels: list[str] = []
    for other in plan.subquestions:
        if other.id == sub.id or other.kind == "JUDGEMENT":
            continue
        labels += [label for label in groups.get(other.id, []) if label not in labels]
    return labels[:MAX_JUDGEMENT_LINES]


def planned_explanation(
    analysis,
    client,
    evidence: Sequence[Evidence],
    groups: dict[str, list[str]],
    plan: Plan,
    gate,
    label_ev: Sequence[Evidence],
) -> v.Explanation:
    """GENERATE_EXPLANATION on the planned path: the paragraphs per sub-question, then the
    label turn; the label space comes from ``label_ev``."""
    intent = analysis.intent or {}
    language = str(intent.get("language")) if intent.get("language") in LANGUAGES else "en"
    scenario = intent.get("scenario")
    evidence = list(evidence)
    eligible = list(eligible_actions(analysis, list(label_ev), gate))
    paragraphs: list[str] = []
    problems: list[list[str]] = []
    attempts = 0
    label_subs = [s.id for s in plan.subquestions if s.kind == "LABEL" and not s.unanswerable]
    for sub in plan.subquestions:
        if sub.unanswerable:
            paragraphs.append(f"{sub.id}: {NOT_COMPUTED[language]} ({reason_text(sub, language)})")
            continue
        if sub.id in label_subs:
            paragraphs.append(sub.id)  # the label turn's text, filled in below
            continue
        if sub.kind == "JUDGEMENT":
            labels = _judgement_labels(plan, groups, sub)
        else:
            labels = groups.get(sub.id, [])
        if not labels:
            paragraphs.append(f"{sub.id}: {NOT_COMPUTED[language]}")
            continue
        text, found = _turn(
            client,
            ask=sub.ask,
            labels=labels,
            evidence=evidence,
            eligible=eligible,
            language=language,
            question=analysis.question,
            scenario=scenario,
        )
        attempts += len(found) + (0 if text is None else 1)
        problems += [[f"{sub.id}: {p}" for p in rejected] for rejected in found]
        if text is None:
            shown = "\n".join([FALLBACK_HEAD[language], *_sentences(evidence, labels)])
            paragraphs.append(f"{sub.id}: {shown}")
        else:
            paragraphs.append(f"{sub.id}: {text}")
    label = v.generate_explanation(analysis, client, list(label_ev), gate)
    attempts += label.attempts
    problems += [[f"LABEL: {p}" for p in rejected] for rejected in label.problems]
    if label_subs:  # a sub-question about the label is answered by the label turn (§7)
        paragraphs = [f"{p}: {label.text}" if p in label_subs else p for p in paragraphs]
    else:
        paragraphs.append(f"{LABEL_HEADING[language]}:\n{label.text}")
    text = "\n\n".join(paragraphs)
    return v.Explanation(label.action, text, label.eligible, attempts, label.fallback, problems)
