"""GENERATE_EXPLANATION on the planned path: staged, one turn per sub-question (G-10)."""

import json
from types import SimpleNamespace

import pytest

from bist_harness.harness import planned_evidence as pe
from bist_harness.harness import planned_explain as px
from bist_harness.harness.evidence import DISCLAIMER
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
        self.replies, self.seen = list(replies), []

    def chat(self, messages, **kwargs):
        self.seen.append(messages)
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
