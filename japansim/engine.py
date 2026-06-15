"""ゲームループのオーケストレーション。

エージェントフェーズ（並列）→ GMフェーズ → ステータス更新 → ターン進行。
"""

from __future__ import annotations

import asyncio
from typing import Any, Dict

from . import state as state_mod
from .llm import LLMClient
from .parsing import extract_json
from .personas import PERSONAS
from .prompts import build_agent_prompt, build_gm_prompt, empty_gm_result


async def run_agents(
    client: LLMClient, game_state: Dict[str, Any], player_action: str
) -> Dict[str, str]:
    """5エージェントを並列実行し {persona_key: comment} を返す。"""
    situation = game_state["current_crisis"]

    async def _one(persona):
        system, user = build_agent_prompt(persona, situation, player_action)
        try:
            text = await client.complete(system, user)
        except Exception as exc:  # 1体の失敗で全体を止めない
            text = f"（{persona.name}の応答取得に失敗しました: {exc}）"
        return persona.key, (text or "").strip()

    results = await asyncio.gather(*(_one(p) for p in PERSONAS))
    return dict(results)


async def run_gm(
    client: LLMClient,
    game_state: Dict[str, Any],
    player_action: str,
    agent_reactions: Dict[str, str],
) -> Dict[str, Any]:
    """GM を実行し、パース済み結果 dict を返す（失敗時はフォールバック）。"""
    system, user = build_gm_prompt(game_state, player_action, agent_reactions)
    try:
        raw = await client.complete(system, user)
    except Exception:
        return empty_gm_result(game_state)

    parsed = extract_json(raw)
    if not isinstance(parsed, dict):
        return empty_gm_result(game_state)

    # 欠損キーを補完して安全な形に整える。
    fallback = empty_gm_result(game_state)
    return {
        "reasoning": parsed.get("reasoning", fallback["reasoning"]),
        "parameter_changes": parsed.get("parameter_changes")
        if isinstance(parsed.get("parameter_changes"), dict)
        else fallback["parameter_changes"],
        "narrative": parsed.get("narrative", fallback["narrative"]),
        "next_crisis": parsed.get("next_crisis") or game_state["current_crisis"],
    }


async def process_turn(
    client: LLMClient, game_state: Dict[str, Any], player_action: str
) -> Dict[str, Any]:
    """1ターンを処理し、game_state を更新する。

    Returns: UI 表示用のターン結果
        {
            "turn": <処理したターン番号>,
            "player_action": str,
            "crisis": <このターンの危機>,
            "reactions": {persona_key: text},
            "reasoning": str,
            "parameter_changes": dict,
            "narrative": str,
            "next_crisis": str,
        }
    """
    crisis_before = game_state["current_crisis"]
    turn_before = game_state["turn"]

    reactions = await run_agents(client, game_state, player_action)
    gm_result = await run_gm(client, game_state, player_action, reactions)

    # ステータス更新（変動幅制限＋クリッピングは state 側で保証）。
    state_mod.apply_parameter_changes(game_state, gm_result["parameter_changes"])

    turn_record = {
        "turn": turn_before,
        "player_action": player_action,
        "crisis": crisis_before,
        "reactions": reactions,
        "reasoning": gm_result["reasoning"],
        "parameter_changes": gm_result["parameter_changes"],
        "narrative": gm_result["narrative"],
        "next_crisis": gm_result["next_crisis"],
        "parameters_after": state_mod.snapshot_parameters(game_state),
    }

    # 次の危機へ遷移し、ターンを進める。
    game_state["current_crisis"] = gm_result["next_crisis"]
    game_state["history"].append(turn_record)
    state_mod.advance_turn(game_state)

    return turn_record


def process_turn_sync(
    client: LLMClient, game_state: Dict[str, Any], player_action: str
) -> Dict[str, Any]:
    """同期ラッパー（Streamlit など同期コンテキスト用）。"""
    return asyncio.run(process_turn(client, game_state, player_action))
