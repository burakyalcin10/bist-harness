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

Each evidence sentence appears once in the answer (decision G-21): a sub-question is given
only the sentences no earlier paragraph showed (a repeated tool call gives the same sentences
under new labels), and points to the earlier paragraph for the rest; a judgement turn still
reads the other groups, and the lines of its reply that only restate a shown sentence are
left out. The label and control section shows its first ``LABEL_LINES`` cited lines and
names the rest, which stay in the record (G-22).

A group longer than ``CHUNK_LINES`` is explained in several turns of at most that many
lines (decision G-14): ``bist-r16-e2`` restates every line it is given and its reply is cut
near 4300 characters (K-153), which breaks the JSON. A chunk the model says does not answer
the question is dropped, unless every chunk says so. A judgement turn sees at most
``CHUNK_LINES`` lines, taken in turn from each other sub-question's group.
"""

from __future__ import annotations

import dataclasses
import json
import re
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
CHUNK_LINES = 10
# A sub-question whose evidence group is the same as an earlier one's (decision G-15): the
# model restates every line, so a second turn would repeat that paragraph word for word.
SAME_AS = {
    "tr": "Bu alt sorunun kanıtı {sub} ile aynı; cevabı {sub} paragrafında.",
    "en": "This sub-question has the same evidence as {sub}; its answer is in {sub}.",
}
PART_SHOWN = {
    "tr": "(Kanıtın bir kısmı {sub} paragrafında.)",
    "en": "(Part of the evidence is in {sub}.)",
}
JUDGEMENT_COPIED = {
    "tr": "Model bu soru için kanıtı tekrarladı, yeni bir okuma yazmadı; kanıt {sub} paragrafında.",
    "en": "The model restated the evidence and wrote no reading for this question; the "
    "evidence is in {sub}.",
}
LABEL_LINES = 3
LABEL_REST = {
    "tr": "Diğer {n} kontrol kanıtı satırı kayıtta: {labels}.",
    "en": "{n} more control evidence lines are in the record: {labels}.",
}
# one label or several in one bracket ("[E1]", "[E1, E6]"), at the end of a line
_CITES = re.compile(r"(\s*\[E\d+(?:,\s*E\d+)*\][,;]?)+\s*$")
_CITE = re.compile(r"\[E\d+\]")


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


# A judgement sub-question's turn (decision G-35). Variant "A" adds these rules to the
# explanation prompt; variant "B" also asks for the verdict in its own JSON field, which the
# schema makes the model fill (Ollama keeps a reply to the schema). The harness puts the
# fixed disclaimer line on in both, so the two differ only in the verdict field.
_JUDGEMENT_RULES = {
    "A": (
        "This question asks for a judgement. Write the explanation as follows:",
        "a. The first sentence answers the question directly (yes or no, which one, the same "
        "or not) and ends with the labels of the items it rests on.",
        "b. Then give at most three sentences of reasons, each with its labels. Do not restate "
        "the evidence items one by one.",
    ),
    "B": (
        "This question asks for a judgement. Fill the two fields as follows:",
        "a. verdict: one sentence that answers the question directly (yes or no, which one, "
        "the same or not) and ends with the labels of the items it rests on.",
        "b. reasons: at most three sentences of reasons, each with its labels. Do not restate "
        "the evidence items one by one.",
    ),
}
_JUDGEMENT_COMMON = (
    "c. Write only about the past (rose, fell, worked, did not work); no advice and no prediction.",
    "d. If the evidence covers only one side of a comparison, say that the comparison cannot "
    "be made and which evidence is missing.",
    "e. If the question asks for a definition or a method, answer from the 'Tool definition' "
    "items and cite them.",
)
_EXPLANATION_JSON = 'Answer with one JSON object: {"action": <label>, "explanation": <text>}.'
_VERDICT_JSON = (
    'Answer with one JSON object: {"action": <label>, "verdict": <text>, "reasons": <text>}.'
)
NOT_VERDICT = (
    "the reply is not a JSON object with a string action, a non-empty string verdict and "
    "string reasons"
)
QUESTION_VERDICT = (
    "the verdict is a question; answer it instead: yes or no, which one, the same or not, or "
    "which evidence is missing"
)
# The probe (set 1-4, 6 Dec) chose B: A gave no verdict that was not a copy (K-179, G-35).
JUDGEMENT_VARIANT = "B"


def judgement_prompt(eligible: Sequence[str], language: str, variant: str) -> str:
    """The judgement turn's system prompt: the explanation prompt and the verdict rules; in
    variant "B" the JSON line and the not-computed line name the verdict field instead."""
    base = _sub_prompt(eligible, language)
    if variant == "B":
        base = base.replace(_EXPLANATION_JSON, _VERDICT_JSON).replace(
            "the explanation is exactly:", "the verdict is exactly:"
        )
    return "\n".join([base, *_JUDGEMENT_RULES[variant], *_JUDGEMENT_COMMON])


def verdict_schema(eligible: Sequence[str]) -> dict:
    """JSON schema of a variant "B" judgement reply."""
    return {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": list(eligible)},
            "verdict": {"type": "string"},
            "reasons": {"type": "string"},
        },
        "required": ["action", "verdict", "reasons"],
    }


def _with_disclaimer(text: str, language: str) -> str:
    """The text with the disclaimer line once, at the end (harness text, not the model's)."""
    body, _ = v._strip_line(text, DISCLAIMER[language])
    lines = [line for line in body.splitlines() if line.strip()]
    return "\n".join([*lines, DISCLAIMER[language]])


def verdict_reply(content: str, language: str) -> tuple[str, str] | None:
    """``(action, text)`` of a variant "B" reply: the verdict line, the reasons, the
    disclaimer; ``None`` unless action, verdict and reasons are strings and the verdict is not
    empty."""
    try:
        data = json.loads(content)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    action, verdict, reasons = data.get("action"), data.get("verdict"), data.get("reasons")
    if not (isinstance(action, str) and isinstance(verdict, str) and isinstance(reasons, str)):
        return None
    if not verdict.strip():
        return None
    return action, _with_disclaimer(f"{verdict.strip()}\n{reasons.strip()}", language)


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
    judgement: str | None = None,
) -> tuple[str | None, list[list[str]]]:
    """One sub-question's explanation: its text without the disclaimer, or ``None`` after a
    second rejection; and the problems of the rejected replies. ``judgement`` ("A" or "B")
    makes it a judgement turn (G-35)."""
    view = _view(evidence, labels)
    committed = [e for e in view if e.committed]
    if judgement is None:
        system, schema = _sub_prompt(eligible, language), v.explanation_schema(eligible)
    else:
        system = judgement_prompt(eligible, language, judgement)
        schema = verdict_schema(eligible) if judgement == "B" else v.explanation_schema(eligible)
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": v._user_prompt(ask, committed)},
    ]
    problems: list[list[str]] = []
    for attempt in (1, 2):
        result = client.chat(
            messages,
            response_format=schema,
            temperature=session.TEMPERATURE,
            seed=session.SEED,
        )
        if judgement == "B":
            parsed = verdict_reply(result.content, language)
        else:
            parsed = v._parse(result.content)
            if parsed is not None and judgement == "A":
                parsed = parsed[0], _with_disclaimer(parsed[1], language)
        if parsed is None:
            found = [NOT_VERDICT if judgement == "B" else v.NOT_JSON]
        else:
            action, text = parsed
            body, _ = v._strip_line(text, DISCLAIMER[language])
            if body.strip().startswith(NOT_COMPUTED[language]):
                return NOT_COMPUTED[language], problems
            lines = [line for line in body.splitlines() if line.strip()]
            if judgement is not None and attempt == 1 and lines and _is_question(lines[0]):
                problems.append([QUESTION_VERDICT])
                messages = [
                    *messages,
                    {"role": "assistant", "content": result.content},
                    {"role": "user", "content": f"Rejected: {QUESTION_VERDICT}."},
                ]
                continue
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


# A line about one day, one event or one trade (``episodes[2022-01-10]``, ``values[...]``,
# a divergence pivot): detail that a judgement over the summaries does not need first.
_DETAIL = re.compile(r"\[\d{4}-\d{2}-\d{2}|^checked\[")


def _tier(item: Evidence | None) -> int:
    if item is None:
        return 0
    if item.field == "definition":
        return 1
    return 2 if _DETAIL.search(item.field) else 0


def _judgement_labels(
    plan: Plan,
    groups: dict[str, list[str]],
    sub: SubQuestion,
    evidence: Sequence[Evidence] = (),
) -> list[str]:
    """The other groups' lines in turn (each group's first line, then each second line...),
    at most ``CHUNK_LINES``. With the evidence, every group's summary lines come first, then
    the tool definitions, then the per-day lines (G-35: the probe's N03 S4 saw one period's
    events and not the other period's summary), and a sentence is taken once."""
    by_label = {e.label: e for e in evidence}
    others = [
        list(groups.get(other.id, []))
        for other in plan.subquestions
        if other.id != sub.id and other.kind != "JUDGEMENT"
    ]
    labels: list[str] = []
    seen: set[str] = set()
    for tier in (0, 1, 2):
        queues = [[label for label in q if _tier(by_label.get(label)) == tier] for q in others]
        while any(queues) and len(labels) < CHUNK_LINES:
            for queue in queues:
                while queue and len(labels) < CHUNK_LINES:
                    label = queue.pop(0)
                    item = by_label.get(label)
                    sentence = item.sentence if item else label
                    if label in labels or sentence in seen:
                        continue
                    labels.append(label)
                    seen.add(sentence)
                    break
    return labels


def _is_question(line: str) -> bool:
    return _CITES.sub("", line).strip().endswith("?")


def _drop_questions(text: str) -> str:
    """A judgement reply without the lines that are questions (the model's copy of the
    question it was asked; G-35 probe)."""
    return "\n".join(line for line in text.splitlines() if not _is_question(line)).strip()


def _new_labels(
    labels: Sequence[str], sentence_of: dict[str, str], shown: dict[str, str]
) -> tuple[list[str], list[str]]:
    """The labels whose sentence no earlier paragraph showed (once each), and the
    sub-questions that showed the others, in plan order."""
    new: list[str] = []
    seen: set[str] = set()
    earlier: list[str] = []
    for label in labels:
        sentence = sentence_of.get(label, label)
        if sentence in shown:
            if shown[sentence] not in earlier:
                earlier.append(shown[sentence])
        elif sentence not in seen:
            seen.add(sentence)
            new.append(label)
    return new, earlier


def _drop_restated(text: str, shown: dict[str, str]) -> tuple[str, list[str]]:
    """A judgement reply without the lines that only restate a shown sentence."""
    kept: list[str] = []
    earlier: list[str] = []
    for line in text.splitlines():
        sentence = _CITES.sub("", line).strip()
        if sentence in shown:
            if shown[sentence] not in earlier:
                earlier.append(shown[sentence])
            continue
        kept.append(line)
    return "\n".join(kept).strip(), earlier


def _short_label_section(text: str, language: str) -> str:
    """The label turn's first cited lines and a pointer to the rest; the uncited lines (the
    harness's notes, the disclaimer) stay."""
    cited = [line for line in text.splitlines() if _CITE.search(line)]
    if len(cited) <= LABEL_LINES:
        return text
    rest = set(cited[LABEL_LINES:])
    labels = ", ".join(
        dict.fromkeys(m for line in cited[LABEL_LINES:] for m in _CITE.findall(line))
    )
    lines: list[str] = []
    pointed = False
    for line in text.splitlines():
        if line in rest:
            if not pointed:
                lines.append(LABEL_REST[language].format(n=len(cited) - LABEL_LINES, labels=labels))
                pointed = True
            continue
        lines.append(line)
    return "\n".join(lines)


def _chunks(labels: Sequence[str]) -> list[list[str]]:
    return [list(labels[i : i + CHUNK_LINES]) for i in range(0, len(labels), CHUNK_LINES)]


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
    sentence_of = {e.label: e.sentence for e in evidence}
    shown: dict[str, str] = {}  # evidence sentence -> the paragraph that showed it
    order = {s.id: i for i, s in enumerate(plan.subquestions)}

    def named(subs: Sequence[str]) -> str:
        return ", ".join(sorted(subs, key=lambda s: order.get(s, len(order))))

    label_subs = [s.id for s in plan.subquestions if s.kind == "LABEL" and not s.unanswerable]
    for sub in plan.subquestions:
        if sub.unanswerable:
            paragraphs.append(f"{sub.id}: {NOT_COMPUTED[language]} ({reason_text(sub, language)})")
            continue
        if sub.id in label_subs:
            paragraphs.append(sub.id)  # the label turn's text, filled in below
            continue
        if sub.kind == "JUDGEMENT":
            labels = _judgement_labels(plan, groups, sub, evidence)
        else:
            labels = groups.get(sub.id, [])
        if not labels:
            paragraphs.append(f"{sub.id}: {NOT_COMPUTED[language]}")
            continue
        prefix = ""
        if sub.kind != "JUDGEMENT":  # a judgement asks for a reading, not the data again
            labels, earlier = _new_labels(labels, sentence_of, shown)
            if not labels:
                paragraphs.append(f"{sub.id}: " + SAME_AS[language].format(sub=named(earlier)))
                continue
            if earlier:
                prefix = PART_SHOWN[language].format(sub=named(earlier)) + "\n"
        parts: list[str] = []
        for chunk in _chunks(labels):
            text, found = _turn(
                client,
                ask=sub.ask,
                labels=chunk,
                evidence=evidence,
                eligible=eligible,
                language=language,
                question=analysis.question,
                scenario=scenario,
                judgement=JUDGEMENT_VARIANT if sub.kind == "JUDGEMENT" else None,
            )
            attempts += len(found) + (0 if text is None else 1)
            problems += [[f"{sub.id}: {p}" for p in rejected] for rejected in found]
            if text is None:
                parts.append("\n".join([FALLBACK_HEAD[language], *_sentences(evidence, chunk)]))
            elif text != NOT_COMPUTED[language]:
                if sub.kind == "JUDGEMENT":
                    text, earlier = _drop_restated(_drop_questions(text), shown)
                    text = text or JUDGEMENT_COPIED[language].format(sub=named(earlier))
                parts.append(text)
            else:
                continue
            if sub.kind != "JUDGEMENT":
                for label in chunk:
                    shown.setdefault(sentence_of.get(label, label), sub.id)
        body = "\n".join(parts) or NOT_COMPUTED[language]
        paragraphs.append(f"{sub.id}: " + (prefix + body if parts else body))
    label = v.generate_explanation(analysis, client, list(label_ev), gate)
    attempts += label.attempts
    problems += [[f"LABEL: {p}" for p in rejected] for rejected in label.problems]
    if label_subs:  # a sub-question about the label is answered by the label turn (§7)
        paragraphs = [f"{p}: {label.text}" if p in label_subs else p for p in paragraphs]
    else:
        paragraphs.append(
            f"{LABEL_HEADING[language]}:\n{_short_label_section(label.text, language)}"
        )
    text = "\n\n".join(paragraphs)
    return v.Explanation(label.action, text, label.eligible, attempts, label.fallback, problems)
