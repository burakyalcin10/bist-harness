"""Agent roles as state-group prompts (EC-046, K-099).

The six roles of the design (4.4) are groups of states of the one state machine, not
separate agents. With ``roles`` on, a state's prompt (and the intent and explanation
turns) gains the instruction of its role: what the role is responsible for and what it
leaves to the others. Roles change neither the tools offered nor the tools allowed:
``role_tools`` is the union of the allowed tools of the role's states, which is what the
per-state filter already permits. Off, no prompt changes.
"""

from __future__ import annotations

from bist_harness.harness.routes import ALLOWED_TOOLS

ORCHESTRATOR = "Financial Orchestrator"
MARKET = "Market & Relative-Value"
FUNDAMENTAL = "Fundamental & Macro"
NEWS = "News & Speech Intelligence"
STRATEGY = "Strategy & Backtest"
RISK = "Risk & Data Quality"

INTENT_TURN = "INTENT"  # the question-to-intent turn, before the state machine starts

# START and LOG_AND_CLOSE are not in the design table; they go to the Orchestrator.
ROLE_OF_STATE: dict[str, str] = {
    INTENT_TURN: ORCHESTRATOR,
    "START": ORCHESTRATOR,
    "GENERATE_EXPLANATION": ORCHESTRATOR,
    "HUMAN_REVIEW": ORCHESTRATOR,
    "LOG_AND_CLOSE": ORCHESTRATOR,
    "SELECT_UNIVERSE": MARKET,
    "LOAD_MARKET_DATA": MARKET,
    "CALCULATE_TECHNICALS": MARKET,
    "RUN_SECTOR_RELATIVE_ANALYSIS": MARKET,
    "RUN_PATTERN_AND_REVERSAL_ANALYSIS": MARKET,
    "LOAD_FUNDAMENTALS": FUNDAMENTAL,
    "LOAD_MACRO_CONTEXT": FUNDAMENTAL,
    "LOAD_NEWS_AND_SPEECH_CONTEXT": NEWS,
    "PREVIEW_STRATEGIES": STRATEGY,
    "RUN_BACKTEST": STRATEGY,
    "CHECK_DATA_QUALITY": RISK,
    "BUILD_EVIDENCE": RISK,
    "RISK_GATE": RISK,
}

ROLE_PROMPTS: dict[str, dict[str, str]] = {
    ORCHESTRATOR: {
        "en": "You coordinate the analysis: you read the question, keep to its stock, sector "
        "and period, and report only what the recorded evidence shows. Data loading, "
        "indicators and checks belong to the other roles.",
        "tr": "Analizi koordine edersin: soruyu okur, hisse, sektör ve dönem sınırında "
        "kalır, yalnızca kayıtlı kanıtın gösterdiğini aktarırsın. Veri yükleme, gösterge "
        "ve kontroller diğer rollerin işidir.",
    },
    MARKET: {
        "en": "You handle market data and relative value: prices, indices, technical "
        "indicators, sector comparisons and reversal or weekday patterns. Fundamentals, "
        "news and risk checks belong to the other roles.",
        "tr": "Piyasa verisi ve göreli değerle ilgilenirsin: fiyatlar, endeksler, teknik "
        "göstergeler, sektör karşılaştırmaları ile dönüş ve haftanın günü örüntüleri. "
        "Temel veriler, haberler ve risk kontrolleri diğer rollerin işidir.",
    },
    FUNDAMENTAL: {
        "en": "You handle company financial statements and macro series: reported metrics, "
        "their change between periods and the macro context of the period. Prices, news "
        "and backtests belong to the other roles.",
        "tr": "Şirket finansal tabloları ve makro serilerle ilgilenirsin: açıklanan "
        "metrikler, dönemler arası değişimleri ve dönemin makro bağlamı. Fiyatlar, "
        "haberler ve geriye dönük testler diğer rollerin işidir.",
    },
    NEWS: {
        "en": "You handle news events and speech features: what was published in the "
        "period and how the text is characterised. Prices, fundamentals and backtests "
        "belong to the other roles.",
        "tr": "Haber olayları ve konuşma özellikleriyle ilgilenirsin: dönemde neler "
        "yayımlandığı ve metnin nasıl nitelendiği. Fiyatlar, temel veriler ve geriye "
        "dönük testler diğer rollerin işidir.",
    },
    STRATEGY: {
        "en": "You handle strategy previews and backtests: you run the listed strategy "
        "variants over the stated period and report their recorded results. Data "
        "loading and risk checks belong to the other roles.",
        "tr": "Strateji önizlemeleri ve geriye dönük testlerle ilgilenirsin: listelenen "
        "strateji varyantlarını belirtilen dönemde çalıştırır, kayıtlı sonuçlarını "
        "aktarırsın. Veri yükleme ve risk kontrolleri diğer rollerin işidir.",
    },
    RISK: {
        "en": "You handle data quality, the evidence bundle and the risk gate: you check "
        "that the data is complete and consistent and that the evidence is traceable. "
        "Analysis and explanation belong to the other roles.",
        "tr": "Veri kalitesi, kanıt paketi ve risk kapısıyla ilgilenirsin: verinin eksiksiz "
        "ve tutarlı, kanıtın izlenebilir olduğunu denetlersin. Analiz ve açıklama diğer "
        "rollerin işidir.",
    },
}


def role_tools(role: str) -> tuple[str, ...]:
    """The union of the allowed tools of the states of ``role``, in state order."""
    tools: list[str] = []
    for state, owner in ROLE_OF_STATE.items():
        if owner == role:
            tools.extend(t for t in ALLOWED_TOOLS.get(state, ()) if t not in tools)
    return tuple(tools)


def role_instruction(state: str, language: str) -> str:
    """The role line added to the prompt of ``state`` (``INTENT`` for the intent turn)."""
    role = ROLE_OF_STATE[state]
    prompts = ROLE_PROMPTS[role]
    return f"Role: {role}. {prompts.get(language, prompts['en'])}"


class RoleClient:
    """Wraps a chat client: the instruction is appended to the system message of every
    request; everything else, including attribute access, passes through."""

    def __init__(self, client, instruction: str):
        self._client = client
        self._instruction = instruction

    def __getattr__(self, name):
        return getattr(self._client, name)

    def chat(self, messages, *args, **kwargs):
        first, *rest = messages
        if first.get("role") == "system":
            first = {**first, "content": f"{first['content']}\n{self._instruction}"}
        return self._client.chat([first, *rest], *args, **kwargs)
