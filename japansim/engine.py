"""ゲームループのオーケストレーション。

エージェントフェーズ（逐次・1体ずつ）→ GMフェーズ → ステータス更新 → ターン進行。
ローカルLLMの負荷を考慮し、エージェントは並行ではなく順番に推論する。
"""

from __future__ import annotations

import asyncio
import sys
from typing import Any, Callable, Dict, Optional

from . import config
from . import state as state_mod
from .llm import LLMClient
from .parsing import extract_json
from .personas import PERSONAS, Persona
from .prompts import (
    build_agent_prompt,
    build_gm_prompt,
    build_pm_prompt,
    build_summary_prompt,
    empty_gm_result,
)

# 総理AI を表示用に識別するための擬似ペルソナ（UI の on_token コールバックで使用）。
_PM_PERSONA = Persona(key="prime_minister_ai", name="総理AI", icon="🎌", system="")

# 派閥メモリに保持する1発言あたりの最大文字数。
_MEMORY_CHARS = 150
# ターミナルにトークンを表示する間隔（文字数）。
_LOG_TOKEN_INTERVAL = 20

# on_phase: フェーズ開始時に呼ばれる (label: str) -> None
OnPhaseCallback = Optional[Callable[[str], None]]
# on_token: トークン受信ごとに呼ばれる (persona, partial_text: str) -> None
OnTokenCallback = Optional[Callable[[Persona, str], None]]


def _log(msg: str) -> None:
    """ターミナルにフラッシュ付きで出力する。

    Windows 等で terminal encoding が UTF-8 未対応の場合は encode errors='replace' で安全に出力する。
    """
    try:
        print(msg, flush=True, file=sys.stderr)
    except UnicodeEncodeError:
        enc = getattr(sys.stderr, "encoding", None) or "utf-8"
        safe = msg.encode(enc, errors="replace").decode(enc)
        print(safe, flush=True, file=sys.stderr)


async def run_pm(
    client: LLMClient,
    game_state: Dict[str, Any],
    on_phase: OnPhaseCallback = None,
    on_token: OnTokenCallback = None,
) -> str:
    """総理AI に今ターンの行動を決定させ、テキストを返す。

    on_token: (persona=_PM_PERSONA, partial_text) で呼ばれる。
    """
    label = "🎌 総理AI が思案中…"
    _log(label)
    if on_phase is not None:
        on_phase(label)

    system, user = build_pm_prompt(game_state, game_state.get("summary", ""))
    text = ""
    last_logged = 0
    try:
        async for chunk in client.stream_complete(system, user):
            text += chunk
            if len(text) - last_logged >= _LOG_TOKEN_INTERVAL:
                _log(f"  PM …{text[-20:]}")
                last_logged = len(text)
            if on_token is not None:
                on_token(_PM_PERSONA, text)
    except Exception as exc:
        _log(f"  PM ERROR: {exc}")
        text = "状況を慎重に分析しながら、慎重な対応をとる。"
        if on_token is not None:
            on_token(_PM_PERSONA, text)

    _log(f"  PM 完了 ({len(text)}文字)")
    return text.strip()


async def run_agents(
    client: LLMClient,
    game_state: Dict[str, Any],
    player_action: str,
    on_token: OnTokenCallback = None,
    on_phase: OnPhaseCallback = None,
) -> Dict[str, str]:
    """5エージェントを1体ずつ逐次実行し {persona_key: comment} を返す。

    on_phase: 各エージェント開始時に "[N/5] アイコン 名前 が思考中…" で呼ばれる。
    on_token: ストリーミングトークンごとに (persona, 累積テキスト) で呼ばれる。
    """
    situation = game_state["current_crisis"]
    summary = game_state.get("summary", "")
    memory = game_state.get("agent_memory", {})

    reactions: Dict[str, str] = {}
    total = len(PERSONAS)
    for idx, persona in enumerate(PERSONAS, 1):
        phase_label = f"[{idx}/{total}] {persona.icon} {persona.name} が思考中…"
        _log(phase_label)
        if on_phase is not None:
            on_phase(phase_label)

        system, user = build_agent_prompt(
            persona, situation, player_action, summary, memory.get(persona.key, "")
        )
        text = ""
        last_logged = 0
        try:
            async for chunk in client.stream_complete(system, user):
                text += chunk
                # ターミナルには一定量ごとに末尾20文字を表示
                if len(text) - last_logged >= _LOG_TOKEN_INTERVAL:
                    _log(f"  …{text[-20:]}")
                    last_logged = len(text)
                if on_token is not None:
                    on_token(persona, text)
        except Exception as exc:
            text = f"（{persona.name}の応答取得に失敗しました: {exc}）"
            _log(f"  ERROR: {exc}")
            if on_token is not None:
                on_token(persona, text)

        _log(f"  完了 ({len(text)}文字)")
        reactions[persona.key] = text.strip()
    return reactions


async def run_gm(
    client: LLMClient,
    game_state: Dict[str, Any],
    player_action: str,
    agent_reactions: Dict[str, str],
    on_phase: OnPhaseCallback = None,
    on_token: OnTokenCallback = None,
) -> Dict[str, Any]:
    """GM を実行し、パース済み結果 dict を返す（失敗時はフォールバック）。

    GM もストリーミングで受け取り、全トークン収集後に JSON パースする。
    on_phase: GM 開始時に呼ばれる。
    on_token: persona=None として (None, partial) で呼ばれる（UI が任意で表示）。
    """
    label = "⚖️ ゲームマスター が情勢を計算中…"
    _log(label)
    if on_phase is not None:
        on_phase(label)

    system, user = build_gm_prompt(
        game_state, player_action, agent_reactions, game_state.get("summary", "")
    )
    raw = ""
    last_logged = 0
    try:
        async for chunk in client.stream_complete(system, user):
            raw += chunk
            if len(raw) - last_logged >= _LOG_TOKEN_INTERVAL:
                _log(f"  GM …{raw[-20:]}")
                last_logged = len(raw)
            if on_token is not None:
                on_token(None, raw)
    except Exception:
        _log("  GM ERROR: 応答取得失敗、フォールバック使用")
        return empty_gm_result(game_state)

    _log(f"  GM 完了 ({len(raw)}文字)、JSONパース中…")
    parsed = extract_json(raw)
    if not isinstance(parsed, dict):
        _log("  GM JSONパース失敗、フォールバック使用")
        return empty_gm_result(game_state)

    fallback = empty_gm_result(game_state)
    return {
        "reasoning": parsed.get("reasoning", fallback["reasoning"]),
        "parameter_changes": parsed.get("parameter_changes")
        if isinstance(parsed.get("parameter_changes"), dict)
        else fallback["parameter_changes"],
        "faction_relations_changes": parsed.get("faction_relations_changes")
        if isinstance(parsed.get("faction_relations_changes"), dict)
        else fallback["faction_relations_changes"],
        "narrative": parsed.get("narrative", fallback["narrative"]),
        "next_crisis": parsed.get("next_crisis") or game_state["current_crisis"],
    }


async def summarize_history(
    client: LLMClient,
    game_state: Dict[str, Any],
    on_phase: OnPhaseCallback = None,
) -> str:
    """履歴をLLMで要約して返す（失敗時は既存要約を維持）。"""
    label = "📜 これまでの経緯を要約中…"
    _log(label)
    if on_phase is not None:
        on_phase(label)

    history = game_state.get("history", [])
    previous = game_state.get("summary", "")
    if not history:
        return previous
    system, user = build_summary_prompt(game_state, history, previous)
    try:
        raw = await client.complete(system, user)
    except Exception as exc:
        _log(f"  要約 ERROR: {exc}")
        return previous
    _log(f"  要約 完了 ({len(raw or '')}文字)")
    return (raw or "").strip() or previous


def _update_agent_memory(game_state: Dict[str, Any], reactions: Dict[str, str]) -> None:
    """各派閥の最新発言をメモリに記録する（次ターンの一貫性のため）。"""
    memory = game_state.setdefault("agent_memory", {})
    for key, text in reactions.items():
        memory[key] = (text or "")[:_MEMORY_CHARS]


async def process_turn(
    client: LLMClient,
    game_state: Dict[str, Any],
    player_action: Optional[str] = None,
    on_token: OnTokenCallback = None,
    on_phase: OnPhaseCallback = None,
) -> Dict[str, Any]:
    """1ターンを処理し、game_state を更新する。

    player_action が None のとき、総理AI (run_pm) が行動を自動決定する。
    Returns: UI 表示用のターン結果 dict。
    """
    crisis_before = game_state["current_crisis"]
    turn_before = game_state["turn"]
    _log(f"\n=== 第{turn_before}ターン 開始 ({game_state['year']}年{game_state['month']}月) ===")
    _log(f"危機: {crisis_before}")

    auto_pm = player_action is None
    if auto_pm:
        player_action = await run_pm(
            client, game_state, on_phase=on_phase, on_token=on_token
        )
    _log(f"総理の決断: {player_action}")

    reactions = await run_agents(
        client, game_state, player_action, on_token=on_token, on_phase=on_phase
    )
    _update_agent_memory(game_state, reactions)

    gm_result = await run_gm(
        client, game_state, player_action, reactions, on_phase=on_phase
    )

    state_mod.apply_parameter_changes(game_state, gm_result["parameter_changes"])
    state_mod.apply_faction_relations_changes(
        game_state, gm_result.get("faction_relations_changes", {})
    )
    game_over = state_mod.check_game_over(game_state)
    game_state["game_over"] = game_over

    if game_over:
        _log(f"*** GAME OVER: {game_over['title']} ***")

    turn_record = {
        "turn": turn_before,
        "player_action": player_action,
        "auto_pm": auto_pm,
        "crisis": crisis_before,
        "reactions": reactions,
        "reasoning": gm_result["reasoning"],
        "parameter_changes": gm_result["parameter_changes"],
        "narrative": gm_result["narrative"],
        "next_crisis": gm_result["next_crisis"],
        "parameters_after": state_mod.snapshot_parameters(game_state),
        "game_over": game_over,
    }
    game_state["history"].append(turn_record)

    if game_over is None:
        game_state["current_crisis"] = gm_result["next_crisis"]
        state_mod.advance_turn(game_state)

        interval = config.summary_interval()
        completed_turns = len(game_state["history"])
        if interval > 0 and completed_turns % interval == 0:
            game_state["summary"] = await summarize_history(
                client, game_state, on_phase=on_phase
            )

    _log(f"=== 第{turn_before}ターン 終了 ===\n")
    return turn_record


def process_turn_sync(
    client: LLMClient,
    game_state: Dict[str, Any],
    player_action: str,
    on_token: OnTokenCallback = None,
    on_phase: OnPhaseCallback = None,
) -> Dict[str, Any]:
    """同期ラッパー（Streamlit など同期コンテキスト用）。"""
    return asyncio.run(
        process_turn(client, game_state, player_action, on_token=on_token, on_phase=on_phase)
    )
