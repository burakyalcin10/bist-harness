"""GENERATE_EXPLANATION on the planned path: staged, one turn per sub-question (G-10)."""

import json
from types import SimpleNamespace

import pytest

from bist_harness.harness import planned_evidence as pe
from bist_harness.harness import planned_explain as px
from bist_harness.harness import validator as v
from bist_harness.harness.evidence import DISCLAIMER, Evidence
from bist_harness.harness.gate import GateResult
from bist_harness.harness.plan import UNKNOWN_TICKER, Plan, SubQuestion
from bist_harness.mcp_server import server as srv

from .synth import ohlcv
from .test_planned_evidence import _analysis, _link
from .test_planned_tools import CALLS

S1 = SubQuestion("S1", "getiri?", "RETURN", ("ASELS",), ())
S2 = SubQuestion("S2", "HEKTS getirisi?", "RETURN", (), (), UNKNOWN_TICKER, "HEKTS")
S3 = SubQuestion("S3", "yorum?", "JUDGEMENT", (), ())
S4 = SubQuestion("S4", "olaylar?", "EVENTS", ("ASELS",), ())


@pytest.fixture(autouse=True)
def offline_history(monkeypatch):
    frame = ohlcv(1200, 4)
    monkeypatch.setattr(srv, "load_history", lambda ticker: frame)


class Script:
    def __init__(self, *replies):
        self.replies, self.seen, self.kwargs = list(replies), [], []

    def chat(self, messages, **kwargs):
        self.seen.append(messages)
        self.kwargs.append(kwargs)
        reply = self.replies.pop(0)
        content = reply(messages) if callable(reply) else reply
        return SimpleNamespace(content=content)


def _reply(text, action="INVESTIGATE"):
    return json.dumps({"action": action, "explanation": text})


def _cite_first(messages):
    """A valid reply: one sentence citing the first evidence item it was given."""
    label = messages[1]["content"].split("Evidence:\n", 1)[1].split(":", 1)[0]
    return _reply(f"Kanıt bunu gösteriyor [{label}].\n{DISCLAIMER['tr']}")


def _run(*replies, plan=None):
    analysis = _analysis([CALLS[0]])
    _link(analysis, {"S1": [1]})
    plan = plan or Plan((S1, S2, S3))
    evidence, groups = pe.planned_evidence(analysis, plan, language="tr")
    label_ev = pe.label_evidence(analysis, language="tr")
    client = Script(*replies)
    out = px.planned_explanation(
        analysis, client, evidence, groups, plan, GateResult("PASS"), label_ev
    )
    return out, groups, client


def test_each_subquestion_gets_its_own_turn_and_paragraph_in_order():
    out, groups, client = _run(_cite_first, _cite_first, _cite_first)
    paragraphs = out.text.split("\n\n")
    assert [p.split(":", 1)[0] for p in paragraphs[:3]] == ["S1", "S2", "S3"]
    assert paragraphs[1].startswith("S2: " + px.NOT_COMPUTED["tr"]) and "HEKTS" in paragraphs[1]
    assert paragraphs[3].startswith(px.LABEL_HEADING["tr"])
    s1_prompt = client.seen[0][1]["content"]
    assert s1_prompt.startswith("Question: getiri?")
    cited = {line.split(":", 1)[0] for line in s1_prompt.split("Evidence:\n", 1)[1].splitlines()}
    assert cited == set(groups["S1"])  # only its own group
    # S1 and S3 (judgement); none for S2; no label turn: this run has no label evidence
    assert len(client.seen) == 2


def test_a_number_outside_the_group_is_rejected_then_its_sentences_are_shown():
    bad = _reply(f"Getiri %987,65 [E2].\n{DISCLAIMER['tr']}")
    out, groups, _ = _run(bad, bad, _cite_first, _cite_first)
    s1 = out.text.split("\n\n")[0]
    assert s1.startswith("S1: " + px.FALLBACK_HEAD["tr"])
    assert groups["S1"][0] + ":" in s1
    assert any("987" in p for rejected in out.problems for p in rejected)


def test_the_model_may_say_a_subquestion_is_not_computed():
    honest = _reply(f"{px.NOT_COMPUTED['tr']}\n{DISCLAIMER['tr']}")
    out, _, _ = _run(honest, _cite_first, _cite_first)
    assert out.text.startswith("S1: " + px.NOT_COMPUTED["tr"])


def test_a_subquestion_without_evidence_gets_no_turn():
    out, _, client = _run(_cite_first, plan=Plan((S4,)))
    assert out.text.startswith("S4: " + px.NOT_COMPUTED["tr"])
    assert not client.seen  # no evidence anywhere: no model turn


def test_a_label_subquestion_is_answered_by_the_label_turn(monkeypatch):
    from bist_harness.harness import validator

    label = validator.Explanation("WATCH", "Etiket metni [E1].", ["WATCH"], 1, False, [])
    monkeypatch.setattr(validator, "generate_explanation", lambda *a: label)
    s5 = SubQuestion("S5", "etiket verilebilir mi?", "LABEL", ("ASELS",), ())
    out, _, client = _run(_cite_first, plan=Plan((S1, s5)))
    paragraphs = out.text.split("\n\n")
    assert paragraphs == [paragraphs[0], "S5: Etiket metni [E1]."]
    assert out.action == "WATCH" and len(client.seen) == 1  # S1 only; S5 takes the label


def _lines(prefix, n, start=1):
    from bist_harness.harness.evidence import Evidence

    return [
        Evidence(f"E{i}", "window_stats", "r", "f", i, f"{prefix} satır {i}", True)
        for i in range(start, start + n)
    ]


def test_a_long_group_is_explained_in_chunks_each_within_the_window():
    evidence = _lines("ASELS", 2 * px.CHUNK_LINES + 3)
    labels = [e.label for e in evidence]
    plan = Plan((S1,))
    analysis = _analysis([CALLS[0]])
    client = Script(_cite_first, _cite_first, _cite_first)
    out = px.planned_explanation(
        analysis, client, evidence, {"S1": labels}, plan, GateResult("PASS"), []
    )
    assert len(client.seen) == 3  # three chunks, no label turn (no label evidence)
    shown = [
        {line.split(":", 1)[0] for line in m[1]["content"].split("Evidence:\n", 1)[1].splitlines()}
        for m in client.seen
    ]
    assert all(len(s) <= px.CHUNK_LINES for s in shown)
    assert set().union(*shown) == set(labels)
    s1 = out.text.split("\n\n")[0]
    assert s1.startswith("S1: ") and s1.count("Kanıt bunu gösteriyor") == 3


def test_a_rejected_chunk_shows_only_its_own_sentences():
    evidence = _lines("ASELS", px.CHUNK_LINES + 2)
    labels = [e.label for e in evidence]
    bad = _reply(f"Getiri %987,65 [E1].\n{DISCLAIMER['tr']}")
    analysis = _analysis([CALLS[0]])
    client = Script(bad, bad, _cite_first)
    out = px.planned_explanation(
        analysis, client, evidence, {"S1": labels}, Plan((S1,)), GateResult("PASS"), []
    )
    s1 = out.text.split("\n\n")[0]
    assert px.FALLBACK_HEAD["tr"] in s1
    assert f"E{px.CHUNK_LINES}: " in s1 and f"E{px.CHUNK_LINES + 1}: " not in s1
    assert "Kanıt bunu gösteriyor" in s1  # the second chunk validated


def test_not_computed_chunks_are_dropped_unless_all_are():
    evidence = _lines("ASELS", px.CHUNK_LINES + 2)
    labels = [e.label for e in evidence]
    honest = _reply(f"{px.NOT_COMPUTED['tr']}\n{DISCLAIMER['tr']}")
    analysis = _analysis([CALLS[0]])
    out = px.planned_explanation(
        analysis,
        Script(_cite_first, honest),
        evidence,
        {"S1": labels},
        Plan((S1,)),
        GateResult("PASS"),
        [],
    )
    s1 = out.text.split("\n\n")[0]
    assert px.NOT_COMPUTED["tr"] not in s1 and "Kanıt bunu gösteriyor" in s1
    out = px.planned_explanation(
        analysis,
        Script(honest, honest),
        evidence,
        {"S1": labels},
        Plan((S1,)),
        GateResult("PASS"),
        [],
    )
    assert out.text.split("\n\n")[0] == "S1: " + px.NOT_COMPUTED["tr"]


def test_a_judgement_sees_a_short_round_robin_of_the_other_groups():
    a, b = _lines("A", 15), _lines("B", 15, start=100)
    groups = {"S1": [e.label for e in a], "S4": [e.label for e in b]}
    plan = Plan((S1, S4, S3))
    labels = px._judgement_labels(plan, groups, S3)
    assert len(labels) == px.CHUNK_LINES
    assert labels[:4] == ["E1", "E100", "E2", "E101"]


def test_a_subquestion_with_the_same_evidence_points_to_the_earlier_paragraph():
    evidence = _lines("ASELS", 3)
    labels = [e.label for e in evidence]
    s5 = SubQuestion("S5", "zirve tarihi?", "EXTREMES", ("ASELS",), ())
    analysis = _analysis([CALLS[0]])
    client = Script(_cite_first)
    out = px.planned_explanation(
        analysis,
        client,
        evidence,
        {"S1": labels, "S5": list(labels)},
        Plan((S1, s5)),
        GateResult("PASS"),
        [],
    )
    paragraphs = out.text.split("\n\n")
    assert paragraphs[1] == "S5: " + px.SAME_AS["tr"].format(sub="S1")
    assert len(client.seen) == 1


def _same_text(items, start):
    """Evidence items with new labels but the sentences of ``items`` (a repeated call)."""
    import dataclasses

    return [dataclasses.replace(e, label=f"E{start + i}") for i, e in enumerate(items)]


def _explain(client, evidence, groups, plan, label_ev=()):
    return px.planned_explanation(
        _analysis([CALLS[0]]), client, evidence, groups, plan, GateResult("PASS"), list(label_ev)
    )


def test_a_sentence_already_shown_is_not_given_again_under_another_label():
    first = _lines("ASELS", 3)
    again = _same_text(first, 50)  # the same call made again for S5: same sentences
    s5 = SubQuestion("S5", "düşüşler?", "EVENTS", ("ASELS",), ())
    client = Script(_cite_first)
    out = _explain(
        client,
        first + again,
        {"S1": [e.label for e in first], "S5": [e.label for e in again]},
        Plan((S1, s5)),
    )
    paragraphs = out.text.split("\n\n")
    assert paragraphs[1] == "S5: " + px.SAME_AS["tr"].format(sub="S1")
    assert len(client.seen) == 1


def test_a_partly_shown_group_gets_only_its_new_sentences_and_a_pointer():
    first = _lines("ASELS", 3)
    again = _same_text(first[:2], 50) + _lines("YENI", 2, start=60)
    s5 = SubQuestion("S5", "düşüşler?", "EVENTS", ("ASELS",), ())
    client = Script(_cite_first, _cite_first)
    out = _explain(
        client,
        first + again,
        {"S1": [e.label for e in first], "S5": [e.label for e in again]},
        Plan((S1, s5)),
    )
    given = client.seen[1][1]["content"].split("Evidence:\n", 1)[1].splitlines()
    assert [line.split(":", 1)[0] for line in given] == ["E60", "E61"]
    s5_text = out.text.split("\n\n")[1]
    assert s5_text.startswith("S5: " + px.PART_SHOWN["tr"].format(sub="S1"))


def test_a_judgement_that_only_restates_shown_sentences_says_so():
    first = _lines("ASELS", 3)
    copy = "\n".join(f"{e.sentence} [{e.label}]" for e in first)
    client = Script(_cite_first, _reply(f"{copy}\n{DISCLAIMER['tr']}"))
    out = _explain(client, first, {"S1": [e.label for e in first]}, Plan((S1, S3)))
    s3 = out.text.split("\n\n")[1]
    assert s3 == "S3: " + px.JUDGEMENT_COPIED["tr"].format(sub="S1")


def test_a_judgement_keeps_its_own_sentences_and_drops_the_copies():
    first = _lines("ASELS", 3)
    reply = f"{first[0].sentence} [E1]\nKanıt bunu gösteriyor [E2].\n{DISCLAIMER['tr']}"
    client = Script(_cite_first, _reply(reply))
    out = _explain(client, first, {"S1": [e.label for e in first]}, Plan((S1, S3)))
    assert out.text.split("\n\n")[1] == "S3: Kanıt bunu gösteriyor [E2]."


def test_the_label_section_shows_its_first_lines_and_points_to_the_rest(monkeypatch):
    from bist_harness.harness import validator

    cited = [f"Kontrol satırı {i} [E{i}]." for i in range(1, 7)]
    note = "Fiyat verisi 2026-11-16 tarihinde bitiyor."
    text = "\n".join([*cited, note, DISCLAIMER["tr"]])
    label = validator.Explanation("WATCH", text, ["WATCH"], 1, False, [])
    monkeypatch.setattr(validator, "generate_explanation", lambda *a: label)
    out = _explain(Script(_cite_first), _lines("ASELS", 1), {"S1": ["E1"]}, Plan((S1,)))
    section = out.text.split("\n\n")[-1].splitlines()
    assert section[0] == px.LABEL_HEADING["tr"] + ":"
    assert section[1:4] == cited[:3]
    assert section[4] == px.LABEL_REST["tr"].format(n=3, labels="[E4], [E5], [E6]")
    assert section[5:] == [note, DISCLAIMER["tr"]]


def test_the_pointer_names_the_earlier_paragraphs_in_plan_order():
    a, b = _lines("A", 1), _lines("B", 1, start=10)
    late = _same_text(b, 20) + _same_text(a, 30) + _lines("C", 1, start=40)
    s5 = SubQuestion("S5", "b?", "EVENTS", ("ASELS",), ())
    s6 = SubQuestion("S6", "hepsi?", "EVENTS", ("ASELS",), ())
    out = _explain(
        Script(_cite_first, _cite_first, _cite_first),
        a + b + late,
        {"S1": ["E1"], "S5": ["E10"], "S6": [e.label for e in late]},
        Plan((S1, s5, s6)),
    )
    assert out.text.split("\n\n")[2].startswith("S6: " + px.PART_SHOWN["tr"].format(sub="S1, S5"))


# --- the judgement turn (G-35): variants A (prompt only) and B (prompt and a verdict field) ---
ELIGIBLE = ["INVESTIGATE"]


def _ev(label, sentence):
    return Evidence(label, "window_stats", "r1", "x", None, sentence, True)


JUDGE_EV = [_ev("E1", "Getiri 12,5 oldu."), _ev("E2", "Düşüş 3,1 oldu.")]


def _judge(client, judgement):
    return px._turn(
        client,
        ask="yorum?",
        labels=["E1", "E2"],
        evidence=JUDGE_EV,
        eligible=ELIGIBLE,
        language="tr",
        question="yorum?",
        scenario=None,
        judgement=judgement,
    )


def _verdict(verdict, reasons, action="INVESTIGATE"):
    return json.dumps({"action": action, "verdict": verdict, "reasons": reasons})


def test_judgement_prompt_keeps_the_rules_and_asks_for_the_answer_first():
    for variant in ("A", "B"):
        text = px.judgement_prompt(ELIGIBLE, "tr", variant)
        assert "directly" in text and "past" in text and "missing" in text
        assert "Tool definition" in text
    assert px.judgement_prompt(ELIGIBLE, "tr", "A").startswith(px._sub_prompt(ELIGIBLE, "tr"))


def test_the_b_prompt_asks_for_the_verdict_object_only():
    text = px.judgement_prompt(ELIGIBLE, "tr", "B")
    assert '"verdict"' in text and '"reasons"' in text
    assert '"explanation": <text>' not in text
    # every other line of the explanation prompt stays
    for line in px._sub_prompt(ELIGIBLE, "tr").splitlines():
        if not line.startswith("Answer with one JSON object") and "explanation is" not in line:
            assert line in text.splitlines()


def test_verdict_schema_requires_a_verdict():
    schema = px.verdict_schema(["WATCH"])
    assert schema["required"] == ["action", "verdict", "reasons"]
    assert schema["properties"]["action"]["enum"] == ["WATCH"]


def test_the_disclaimer_appears_once():
    content = _verdict("Hayır [E1].", f"Gerekçe [E2].\n{DISCLAIMER['tr']}", action="WATCH")
    action, text = px.verdict_reply(content, "tr")
    assert action == "WATCH"
    assert text == f"Hayır [E1].\nGerekçe [E2].\n{DISCLAIMER['tr']}"


def test_an_empty_verdict_is_not_a_reply():
    assert px.verdict_reply(_verdict(" ", "x [E1]."), "tr") is None
    assert px.verdict_reply(json.dumps({"action": "WATCH", "verdict": "Evet [E1]."}), "tr") is None
    assert px.verdict_reply(_verdict("Evet [E1].", ["x"]), "tr") is None
    assert px.verdict_reply("not json", "tr") is None


def test_turn_b_sends_the_verdict_schema_and_validates_the_joined_text():
    client = Script(_verdict("Evet, getiri düşüşten büyüktü [E1, E2].", "Getiri 12,5 oldu [E1]."))
    text, problems = _judge(client, "B")
    assert text == "Evet, getiri düşüşten büyüktü [E1, E2].\nGetiri 12,5 oldu [E1]."
    assert problems == []
    assert client.kwargs[0]["response_format"] == px.verdict_schema(ELIGIBLE)
    assert client.seen[0][0]["content"] == px.judgement_prompt(ELIGIBLE, "tr", "B")


def test_turn_b_rejects_an_empty_verdict_and_says_why():
    client = Script(_verdict("", "Getiri 12,5 oldu [E1]."), _verdict("Evet [E1].", ""))
    text, problems = _judge(client, "B")
    assert text == "Evet [E1]."
    assert problems == [[px.NOT_VERDICT]]


def test_turn_b_still_rejects_a_number_outside_the_evidence():
    bad = _verdict("Evet, getiri 98,7 oldu [E1].", "")
    text, problems = _judge(Script(bad, bad), "B")
    assert text is None and any("98" in p for p in problems[0])


def test_turn_a_adds_the_disclaimer_the_model_left_out():
    client = Script(_reply("Evet, getiri büyüktü [E1]."))
    text, problems = _judge(client, "A")
    assert (text, problems) == ("Evet, getiri büyüktü [E1].", [])
    assert client.kwargs[0]["response_format"] == v.explanation_schema(ELIGIBLE)
    assert client.seen[0][0]["content"] == px.judgement_prompt(ELIGIBLE, "tr", "A")


def test_turn_without_judgement_is_unchanged():
    client = Script(
        _reply("Getiri 12,5 oldu [E1]."), _reply(f"Getiri 12,5 oldu [E1].\n{DISCLAIMER['tr']}")
    )
    text, problems = _judge(client, None)
    assert text == "Getiri 12,5 oldu [E1]."
    assert len(problems) == 1 and "disclaimer" in problems[0][0]
    assert client.seen[0][0]["content"] == px._sub_prompt(ELIGIBLE, "tr")
    assert client.kwargs[0]["response_format"] == v.explanation_schema(ELIGIBLE)


# --- 7 Dec (G-42): a judgement paragraph copies no line that another paragraph shows -------
def _by_ask(copy_for):
    """A reply that copies ``copy_for[ask]`` for that sub-question, else cites its first line
    (independent of the order of the turns)."""

    def reply(messages):
        ask = messages[1]["content"].split("\n", 1)[0].removeprefix("Question: ")
        if ask in copy_for:
            return _reply("\n".join(copy_for[ask]) + "\n" + DISCLAIMER["tr"])
        return _cite_first(messages)

    return reply


def test_a_judgement_before_a_data_paragraph_does_not_copy_its_lines():
    a, b = _lines("A", 2), _lines("B", 2, start=10)
    copies = [f"{e.sentence} [{e.label}]" for e in b]
    client = Script(*[_by_ask({"yorum?": copies})] * 3)
    groups = {"S1": [e.label for e in a], "S4": [e.label for e in b]}
    out = _explain(client, a + b, groups, Plan((S1, S3, S4)))
    paragraphs = out.text.split("\n\n")
    assert paragraphs[1] == "S3: " + px.JUDGEMENT_COPIED["tr"].format(sub="S4")
    assert paragraphs[2].startswith("S4: ")


def test_a_judgement_copy_with_joined_citations_is_recognised():
    first = _lines("ASELS", 2)
    client = Script(*[_by_ask({"yorum?": [f"{first[0].sentence} [E1, E2]"]})] * 2)
    out = _explain(client, first, {"S1": [e.label for e in first]}, Plan((S1, S3)))
    assert out.text.split("\n\n")[1] == "S3: " + px.JUDGEMENT_COPIED["tr"].format(sub="S1")
