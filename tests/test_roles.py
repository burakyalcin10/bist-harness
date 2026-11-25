"""Agent roles as state-group prompts behind a flag (EC-046, K-099)."""

import json

from bist_harness.harness import intent as intent_module
from bist_harness.harness import machine, roles
from bist_harness.harness.routes import ALLOWED_TOOLS, STATES
from bist_harness.harness.validator import advice_language
from bist_harness.llm.client import ChatResult

TODAY = "2026-11-17"


def test_every_state_has_a_role():
    assert set(roles.ROLE_OF_STATE) == set(STATES) | {"INTENT"}
    assert set(roles.ROLE_OF_STATE.values()) == set(roles.ROLE_PROMPTS)
    assert roles.ROLE_OF_STATE["INTENT"] == roles.ORCHESTRATOR


def test_role_tools_are_the_union_of_its_states_allowed_tools():
    for role in roles.ROLE_PROMPTS:
        expected = {
            tool
            for state, owner in roles.ROLE_OF_STATE.items()
            if owner == role
            for tool in ALLOWED_TOOLS.get(state, ())
        }
        assert set(roles.role_tools(role)) == expected
    all_tools = {t for tools in ALLOWED_TOOLS.values() for t in tools}
    assert {t for r in roles.ROLE_PROMPTS for t in roles.role_tools(r)} == all_tools


def _intent(language="en"):
    return intent_module.Intent(
        scenario="PRICE_SUMMARY",
        ticker="THYAO",
        sector=None,
        start="2025-01-02",
        end="2025-06-30",
        as_of=None,
        language=language,
    )


def test_role_prompt_only_when_flag_on():
    intent = _intent()
    plain = machine._state_prompt("LOAD_MARKET_DATA", intent)
    assert machine._state_prompt("LOAD_MARKET_DATA", intent, roles=False) == plain
    assert "Role:" not in plain
    on = machine._state_prompt("LOAD_MARKET_DATA", intent, roles=True)
    assert on.startswith(plain + "\n")  # the base prompt and its tool list are untouched
    assert "Role: Market & Relative-Value." in on
    tr = machine._state_prompt("LOAD_MARKET_DATA", _intent("tr"), roles=True)
    assert roles.ROLE_PROMPTS[roles.MARKET]["tr"] in tr


class IntentClient:
    def __init__(self):
        self.requests = []

    def chat(self, messages, tools=None, **kwargs):
        self.requests.append({"messages": [dict(m) for m in messages], **kwargs})
        payload = {
            "scenario": "PRICE_SUMMARY",
            "ticker": "THYAO",
            "sector": None,
            "start": None,
            "end": None,
            "as_of": None,
            "language": "en",
        }
        return ChatResult(
            content=json.dumps(payload),
            tool_calls=(),
            prompt_tokens=0,
            completion_tokens=0,
            total_duration_s=0.0,
            eval_tokens_per_s=None,
            raw={},
        )


def test_flag_off_intent_request_is_byte_identical():
    question = "How did THYAO move?"
    default, off, on = IntentClient(), IntentClient(), IntentClient()
    intent_module.parse_intent(question, default, today=TODAY)
    intent_module.parse_intent(question, off, today=TODAY, roles=False)
    intent_module.parse_intent(question, on, today=TODAY, roles=True)
    assert off.requests == default.requests
    assert default.requests[0]["messages"][0]["content"] == intent_module.INTENT_SYSTEM_PROMPT
    system = on.requests[0]["messages"][0]["content"]
    assert system.startswith(intent_module.INTENT_SYSTEM_PROMPT + "\n")
    assert "Role: Financial Orchestrator." in system


def test_role_client_adds_the_instruction_to_the_system_message_only():
    inner = IntentClient()
    wrapped = roles.RoleClient(inner, "Role: X.")
    wrapped.chat([{"role": "system", "content": "S"}, {"role": "user", "content": "Q"}], seed=1)
    assert inner.requests[0]["messages"] == [
        {"role": "system", "content": "S\nRole: X."},
        {"role": "user", "content": "Q"},
    ]
    assert inner.requests[0]["seed"] == 1


def test_role_prompts_carry_no_advice_language():
    for role, by_language in roles.ROLE_PROMPTS.items():
        assert set(by_language) == {"tr", "en"}
        for language, text in by_language.items():
            assert 2 <= text.count(".") <= 3, (role, language)
            assert advice_language(text) == [], (role, language)
            assert advice_language(roles.role_instruction("INTENT", language)) == []
