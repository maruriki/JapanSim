"""エージェント／GM 用プロンプト生成（英語プロンプト、日本語出力）。"""

from __future__ import annotations

import json
from typing import Any, Dict, Tuple

from .personas import PERSONAS, Persona

# GM プロンプト内でのエージェント表示名（英語）
_PERSONA_EN_NAMES: Dict[str, str] = {
    "chief_cabinet_secretary": "Chief Cabinet Secretary",
    "opposition_party": "Opposition Party Leader",
    "zaikai": "Business Federation (Zaikai)",
    "industry": "Industrial Sector",
    "public_opinion": "Public Opinion / SNS",
}


def format_parameters(state: Dict[str, Any]) -> str:
    """パラメータを英語ラベルのブロックに整形する。"""
    p = state["parameters"]
    pol, eco, sec = p["political"], p["economic"], p["security"]
    return (
        f"[POLITICAL] Cabinet Approval:{pol['cabinet_approval']} / "
        f"Party Unity:{pol['party_unity']} / Nationalism:{pol['nationalism']}\n"
        f"[ECONOMIC] Market Stability:{eco['market_stability']} / "
        f"Energy Reserve:{eco['energy_reserve']} / "
        f"Supply Chain:{eco['supply_chain']} / Fiscal Health:{eco['fiscal_health']}\n"
        f"[SECURITY] US Alliance:{sec['us_alliance']} / "
        f"Defense Capability:{sec['defense_capability']} / "
        f"Defense Budget(GDP%):{sec['defense_budget_gdp']} / "
        f"Regional Tension:{sec['regional_tension']}"
    )


def build_agent_prompt(
    persona: Persona,
    situation: str,
    player_action: str,
    summary: str = "",
    memory: str = "",
) -> Tuple[str, str]:
    """エージェント1体分の (system, user) プロンプトを返す。"""
    system = persona.system
    context = ""
    if summary:
        context += f"Background context: {summary}\n"
    if memory:
        context += f"Your previous statement ({persona.name}): {memory}\n"
    user = (
        f"{context}"
        f"Current situation: {situation}\n"
        f"Prime Minister's directive: {player_action}\n\n"
        f"You are the {_PERSONA_EN_NAMES.get(persona.key, persona.name)} ({persona.key}). "
        "Respond from your role's perspective in approximately 200 Japanese characters. "
        "Maintain consistency with past context and your position. "
        "Output only the comment itself—no preamble or self-introduction. "
        "Respond in Japanese."
    )
    return system, user


# GM 出力フォーマット（JSON テンプレート）
GM_JSON_TEMPLATE = (
    "{\n"
    '  "reasoning": "<Japanese: reason for the parameter changes, ~100 chars>",\n'
    '  "parameter_changes": {\n'
    '    "political": {"cabinet_approval": 0, "party_unity": 0, "nationalism": 0},\n'
    '    "economic": {"market_stability": 0, "energy_reserve": 0, "supply_chain": 0, "fiscal_health": 0},\n'
    '    "security": {"us_alliance": 0, "defense_capability": 0, "defense_budget_gdp": 0.0, "regional_tension": 0}\n'
    "  },\n"
    '  "faction_relations_changes": {\n'
    '    "chief_cabinet_secretary": {"opposition_party": 0, "zaikai": 0, "industry": 0, "public_opinion": 0},\n'
    '    "opposition_party":        {"chief_cabinet_secretary": 0, "zaikai": 0, "industry": 0, "public_opinion": 0},\n'
    '    "zaikai":                  {"chief_cabinet_secretary": 0, "opposition_party": 0, "industry": 0, "public_opinion": 0},\n'
    '    "industry":                {"chief_cabinet_secretary": 0, "opposition_party": 0, "zaikai": 0, "public_opinion": 0},\n'
    '    "public_opinion":          {"chief_cabinet_secretary": 0, "opposition_party": 0, "zaikai": 0, "industry": 0}\n'
    "  },\n"
    '  "narrative": "<Japanese: short narrative leading to the next development, ~200 chars>",\n'
    '  "next_crisis": "<Japanese: the next crisis the player will face>"\n'
    "}"
)

GM_SYSTEM = (
    "You are the strict Game Master (GM) of an East Asia geopolitical simulator.\n"
    "Evaluate [CURRENT STATUS], [PLAYER ACTION], and [AGENT REACTIONS], "
    "then calculate Japan's parameter changes and the next development.\n"
    "Follow these ABSOLUTE RULES:\n"
    "1. Delta limit: Each parameter may change by at most ±15 per turn "
    "(defense_budget_gdp: ±1.0 max). "
    "Exception: cabinet_approval has no delta limit — it can swing freely within [0, 100].\n"
    "2. Trade-offs: Raising defense capability worsens fiscal health. "
    "A hardline stance raises nationalism but also increases regional tension.\n"
    "3. Approval linkage: If economic parameters are declining, "
    "cabinet approval cannot increase.\n"
    "4. Faction relations: Fill faction_relations_changes with integer deltas (±10 max). "
    "Reflect how each faction's reaction this turn affects their view of the others "
    "(e.g., opposition_party is naturally hostile to chief_cabinet_secretary and zaikai; "
    "zaikai and industry tend to align; public_opinion shifts with outcomes).\n"
    "OUTPUT FORMAT: Output ONLY the following JSON. "
    "No markdown fences (```json etc.), no explanatory text.\n"
    f"{GM_JSON_TEMPLATE}"
)


def build_gm_prompt(
    state: Dict[str, Any],
    player_action: str,
    agent_reactions: Dict[str, str],
    summary: str = "",
) -> Tuple[str, str]:
    """GM 用の (system, user) プロンプトを返す。"""
    reactions_parts = []
    for persona in PERSONAS:
        en_name = _PERSONA_EN_NAMES.get(persona.key, persona.key)
        text = agent_reactions.get(persona.key, "(no response)")
        reactions_parts.append(f"- {en_name}: {text}")
    reactions_text = "\n".join(reactions_parts)

    summary_block = f"[BACKGROUND CONTEXT]\n{summary}\n\n" if summary else ""
    user = (
        f"{summary_block}"
        f"[CURRENT STATUS] (Date: {state['year']}/{state['month']}, Turn {state['turn']})\n"
        f"Current crisis: {state['current_crisis']}\n"
        f"{format_parameters(state)}\n\n"
        f"[PLAYER ACTION]\n{player_action}\n\n"
        f"[AGENT REACTIONS]\n{reactions_text}\n\n"
        "Apply the Absolute Rules and output only the specified JSON."
    )
    return GM_SYSTEM, user


SUMMARY_SYSTEM = (
    "You are a calm geopolitical analyst. "
    "Briefly summarize the course of events in a Japan geopolitical simulation "
    "(with the Prime Minister as protagonist), for use as reference material for subsequent decisions. "
    "Focus on facts and the flow of the situation. No exaggeration or fabrication. "
    "Always respond in Japanese."
)


def build_summary_prompt(
    state: Dict[str, Any],
    history: list,
    previous_summary: str = "",
    max_records: int = 6,
) -> Tuple[str, str]:
    """履歴をLLMで要約するための (system, user) プロンプトを返す。"""
    recent = history[-max_records:] if max_records > 0 else history
    lines = []
    for rec in recent:
        lines.append(
            f"Turn {rec.get('turn')} | Crisis: {rec.get('crisis', '')} | "
            f"PM's decision: {rec.get('player_action', '')} | "
            f"Outcome: {rec.get('narrative', '')}"
        )
    body = "\n".join(lines) if lines else "(no events yet)"
    user = (
        f"Previous summary: {previous_summary or 'None'}\n\n"
        f"Recent events:\n{body}\n\n"
        "Based on the above, summarize the current flow of the situation and "
        "the Prime Minister's policy tendencies in approximately 300 Japanese characters. "
        "Output only the summary text—no bullet points or preamble. "
        "Respond in Japanese."
    )
    return SUMMARY_SYSTEM, user


PM_SYSTEM = (
    "You are the Prime Minister of Japan in a geopolitical simulation. "
    "Your goal: maintain cabinet approval, strengthen security, and stabilize the economy. "
    "Analyze the current situation and decide a single, concrete policy directive. "
    "Output only the directive in Japanese (~100 chars). No preamble, no explanation — the directive itself only."
)


def build_pm_prompt(state: Dict[str, Any], summary: str = "") -> Tuple[str, str]:
    """総理AI が行動を決定するための (system, user) プロンプトを返す。"""
    context = f"Background: {summary}\n\n" if summary else ""
    user = (
        f"{context}"
        f"Current crisis: {state['current_crisis']}\n"
        f"{format_parameters(state)}\n\n"
        "As Prime Minister, state your policy directive for this turn in Japanese (~100 chars)."
    )
    return PM_SYSTEM, user


def empty_gm_result(state: Dict[str, Any]) -> Dict[str, Any]:
    """GM 応答のパース失敗時に使うフォールバック（変動なし）。"""
    return {
        "reasoning": "GM応答の解析に失敗したため、今回はパラメータを据え置きました。",
        "parameter_changes": {
            "political": {},
            "economic": {},
            "security": {},
        },
        "faction_relations_changes": {},
        "narrative": "状況に大きな変化はなく、各方面が次の一手を見極めている。",
        "next_crisis": state.get("current_crisis", ""),
    }
