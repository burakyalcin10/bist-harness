"""GENERATE_EXPLANATION on the planned path (design 2026-12-02 §7)."""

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

FIXED = px.NOT_COMPUTED["tr"]
S1 = SubQuestion("S1", "getiri?", "RETURN", ("ASELS",), ())
S2 = SubQuestion("S2", "HEKTS getirisi?", "RETURN", (), (), UNKNOWN_TICKER, "HEKTS")
S3 = SubQuestion("S3", "yorum?", "JUDGEMENT", (), ())


@pytest.fixture(autouse=True)
def offline_history(monkeypatch):
    frame = ohlcv(1200, 4)
    monkeypatch.setattr(srv, "load_history", lambda ticker: frame)


def test_coverage_problems():
    plan = Plan((S1, S3))
    groups = {"S1": ["E1", "E2"], "S3": []}
    good = "S1: Getiri yüksek [E2].\nS3: Yorum [E2].\n"
    assert px.coverage_problems(good, plan, groups) == []
    assert any("S3" in p for p in px.coverage_problems("S1: x [E2].", plan, groups))
    swapped = "S3: Yorum [E2].\nS1: Getiri [E2].\n"
    assert any("order" in p for p in px.coverage_problems(swapped, plan, groups))
    foreign = "S1: Getiri [E9].\nS3: Yorum [E2].\n"
    assert any("own evidence" in p for p in px.coverage_problems(foreign, plan, groups))
    bare = "S1: Getiri [E1].\nS3: Yorum.\n"
    assert any("judgement" in p for p in px.coverage_problems(bare, plan, groups))
    honest = f"S1: {FIXED}\nS3: Yorum [E1].\n"
    assert px.coverage_problems(honest, plan, groups) == []


class Script:
    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def chat(self, messages, **kwargs):
        self.seen.append(messages)
        return SimpleNamespace(content=self.replies.pop(0))


def _run(*replies, plan=None):
    analysis = _analysis([CALLS[0]])
    _link(analysis, {"S1": [1]})
    plan = plan or Plan((S1, S2, S3))
    evidence, groups = pe.planned_evidence(analysis, plan, language="tr")
    label_ev = pe.label_evidence(analysis, language="tr")
    gate = GateResult("PASS")
    client = Script(*replies)
    out = px.planned_explanation(analysis, client, evidence, groups, plan, gate, label_ev)
    return out, groups, client


def _reply(text, action="INVESTIGATE"):
    return json.dumps({"action": action, "explanation": text})


def test_unanswerable_paragraph_is_harness_text():
    text = (
        f"S1: Getiri tablosu [E2].\nS2: {FIXED}\nS3: Yorum [E2].\nEtiket [E2].\n{DISCLAIMER['tr']}"
    )
    out, groups, client = _run(_reply(text))
    assert not out.fallback, out.problems
    assert "S2: " + FIXED + " (" in out.text and "HEKTS" in out.text
    prompt = client.seen[0][1]["content"]
    assert "S1 (RETURN): getiri?" in prompt and "answered by the harness" in prompt


def test_a_number_outside_the_evidence_is_rejected_then_fallback():
    text = f"S1: Getiri %987,65 oldu [E2].\nS2: {FIXED}\nS3: Yorum [E2].\n{DISCLAIMER['tr']}"
    out, groups, _ = _run(_reply(text), _reply(text))
    assert out.fallback and out.attempts == 2
    assert any("987" in p for p in out.problems[0])
    lines = out.text.split("\n")
    assert lines[0] == "INVESTIGATE"
    s1 = lines.index("S1: getiri?")
    assert lines[s1 + 1].startswith(groups["S1"][0] + ":")
    assert any(line.startswith("S2: " + FIXED) for line in lines)
    assert lines[-1] == DISCLAIMER["tr"]
