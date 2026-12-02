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
