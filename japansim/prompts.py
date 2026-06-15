"""エージェント／GM 用プロンプト生成。"""

from __future__ import annotations

import json
from typing import Any, Dict, Tuple

from .personas import PERSONAS, Persona


def format_parameters(state: Dict[str, Any]) -> str:
    """パラメータを人間が読める日本語ブロックに整形する。"""
    p = state["parameters"]
    pol, eco, sec = p["political"], p["economic"], p["security"]
    return (
        f"【政治】内閣支持率:{pol['cabinet_approval']} / 与党結束:{pol['party_unity']} / "
        f"世論ナショナリズム:{pol['nationalism']}\n"
        f"【経済】市場信頼:{eco['market_stability']} / エネルギー備蓄:{eco['energy_reserve']} / "
        f"サプライチェーン:{eco['supply_chain']} / 財政余力:{eco['fiscal_health']}\n"
        f"【安全保障】日米同盟:{sec['us_alliance']} / 防衛力:{sec['defense_capability']} / "
        f"防衛費GDP比:{sec['defense_budget_gdp']}% / 周辺緊張度:{sec['regional_tension']}"
    )


def build_agent_prompt(
    persona: Persona, situation: str, player_action: str
) -> Tuple[str, str]:
    """エージェント1体分の (system, user) プロンプトを返す。"""
    system = persona.system
    user = (
        f"現在の状況: {situation}\n"
        f"総理の指示: {player_action}\n\n"
        f"あなた（{persona.name}）の立場から、この指示に対するコメントを200字程度で述べてください。"
        "前置きや自己紹介は不要で、コメント本文のみを出力してください。"
    )
    return system, user


# GM 出力フォーマット（JSON テンプレート）。
GM_JSON_TEMPLATE = (
    "{\n"
    '  "reasoning": "なぜそのように変動したかの根拠（100字）",\n'
    '  "parameter_changes": {\n'
    '    "political": {"cabinet_approval": 0, "party_unity": 0, "nationalism": 0},\n'
    '    "economic": {"market_stability": 0, "energy_reserve": 0, "supply_chain": 0, "fiscal_health": 0},\n'
    '    "security": {"us_alliance": 0, "defense_capability": 0, "defense_budget_gdp": 0.0, "regional_tension": 0}\n'
    "  },\n"
    '  "narrative": "次の展開へ繋がる短い情景描写（200字）",\n'
    '  "next_crisis": "次ターンで直面する新たな危機"\n'
    "}"
)

GM_SYSTEM = (
    "あなたは東アジア地政学シミュレーターの厳格なゲームマスター(GM)です。\n"
    "【現在のステータス】【プレイヤーの行動】【国内各エージェントの反応】を評価し、"
    "日本のステータス変化と次の展開を計算してください。\n"
    "変動の際は以下の「絶対法則」に従うこと:\n"
    "1. 変動幅制限: 1ターンの各パラメータ変動は最大で ±15 まで（防衛費GDP比は ±1.0 まで）。\n"
    "2. トレードオフ: 防衛力を上げれば財政は悪化する。強硬策はナショナリズムを上げるが周辺緊張度も上げる。\n"
    "3. 支持率連動: 経済パラメータが下落している場合、内閣支持率は上がらない。\n"
    "【出力フォーマット】必ず以下のJSONのみを出力すること。"
    "マークダウンの装飾(```json等)や説明文は一切付けないこと。\n"
    f"{GM_JSON_TEMPLATE}"
)


def build_gm_prompt(
    state: Dict[str, Any],
    player_action: str,
    agent_reactions: Dict[str, str],
) -> Tuple[str, str]:
    """GM 用の (system, user) プロンプトを返す。"""
    reactions_text_parts = []
    for persona in PERSONAS:
        text = agent_reactions.get(persona.key, "（反応なし）")
        reactions_text_parts.append(f"- {persona.name}: {text}")
    reactions_text = "\n".join(reactions_text_parts)

    user = (
        f"【現在のステータス】(年月: {state['year']}年{state['month']}月 / 第{state['turn']}ターン)\n"
        f"現在の危機: {state['current_crisis']}\n"
        f"{format_parameters(state)}\n\n"
        f"【プレイヤー（総理）の行動】\n{player_action}\n\n"
        f"【国内各エージェントの反応】\n{reactions_text}\n\n"
        "上記を踏まえ、絶対法則に従って指定のJSONのみを出力してください。"
    )
    return GM_SYSTEM, user


def empty_gm_result(state: Dict[str, Any]) -> Dict[str, Any]:
    """GM 応答のパース失敗時に使うフォールバック（変動なし）。"""
    return {
        "reasoning": "GM応答の解析に失敗したため、今回はパラメータを据え置きました。",
        "parameter_changes": {
            "political": {},
            "economic": {},
            "security": {},
        },
        "narrative": "状況に大きな変化はなく、各方面が次の一手を見極めている。",
        "next_crisis": state.get("current_crisis", ""),
    }
