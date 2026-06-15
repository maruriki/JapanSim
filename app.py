"""東アジア地政学シミュレーター — Streamlit UI。

実行:
    streamlit run app.py

モックモード（デフォルト）は LLM 不要。実 LLM は環境変数:
    JAPANSIM_MOCK=0 OLLAMA_MODEL=qwen3.5:9b streamlit run app.py
"""

from __future__ import annotations

import asyncio
import queue
import threading
import time
from typing import Any, Dict

import streamlit as st

from japansim import config
from japansim.engine import process_turn
from japansim.llm import get_client
from japansim.personas import PERSONAS, PERSONAS_BY_KEY, Persona
from japansim.state import default_game_state

st.set_page_config(page_title="東アジア地政学シミュレーター", page_icon="🗾", layout="wide")

# パラメータ表示メタdata: (カテゴリ, キー, ラベル, 単位)
PARAM_META = [
    ("political", "cabinet_approval", "内閣支持率", "%"),
    ("political", "party_unity", "与党結束度", ""),
    ("political", "nationalism", "世論ナショナリズム", ""),
    ("economic", "market_stability", "市場信頼度", ""),
    ("economic", "energy_reserve", "エネルギー備蓄", ""),
    ("economic", "supply_chain", "サプライチェーン", ""),
    ("economic", "fiscal_health", "財政余力", ""),
    ("security", "us_alliance", "日米同盟", ""),
    ("security", "defense_capability", "防衛力", ""),
    ("security", "defense_budget_gdp", "防衛費(対GDP比)", "%"),
    ("security", "regional_tension", "周辺緊張度", ""),
]

# UIポーリング間隔（秒）。小さいほど滑らか、大きいほどCPU負荷が低い。
_POLL_INTERVAL = 0.05


def init_session() -> None:
    if "game_state" not in st.session_state:
        st.session_state.game_state = default_game_state()
    if "client" not in st.session_state:
        st.session_state.client = get_client()


def reset_game() -> None:
    st.session_state.game_state = default_game_state()


def _bar_value(value: float) -> float:
    return max(0.0, min(1.0, value / 100.0))


def _val_cell(val: int) -> str:
    if val >= 70:
        return f"🟢{val}"
    if val < 30:
        return f"🔴{val}"
    return str(val)


def _render_faction_relations(gs: dict) -> None:
    """派閥間好感度を 5×5 マトリクスとしてサイドバーに表示する。

    行 = 評価する側、列 = 評価される側。
    """
    relations = gs.get("faction_relations")
    if not relations:
        return
    with st.expander("📊 派閥間好感度", expanded=False):
        col_icons = [p.icon for p in PERSONAS]
        header = "| |" + "|".join(col_icons) + "|"
        sep    = "|---|" + "---|" * len(PERSONAS)
        rows = [header, sep]
        for p_src in PERSONAS:
            cells = [f"{p_src.icon}{p_src.name[:2]}"]
            for p_tgt in PERSONAS:
                if p_src.key == p_tgt.key:
                    cells.append("─")
                else:
                    val = relations.get(p_src.key, {}).get(p_tgt.key, 50)
                    cells.append(_val_cell(val))
            rows.append("|" + "|".join(cells) + "|")
        st.markdown("\n".join(rows))
        st.caption("行 → 列 への好感度。🟢 ≥ 70 / 🔴 < 30")


def render_sidebar() -> None:
    gs = st.session_state.game_state
    with st.sidebar:
        st.header("🗾 日本国 ステータス")
        if config.use_mock():
            mode_label = "🧪モック"
        elif config.use_openrouter():
            mode_label = f"🌐OpenRouter ({config.openrouter_model().split('/')[-1][:18]})"
        else:
            mode_label = f"🤖Ollama ({config.ollama_model()[:18]})"
        st.caption(f"{gs['year']}年 {gs['month']}月 ／ 第 {gs['turn']} ターン　{mode_label}")
        st.button("🔄 ゲームをリセット", on_click=reset_game, use_container_width=True)

        p = gs["parameters"]
        approval = p["political"]["cabinet_approval"]
        tension = p["security"]["regional_tension"]
        energy = p["economic"]["energy_reserve"]

        c1, c2, c3 = st.columns(3)
        c1.metric("内閣支持率", f"{approval}%",
                  delta="危険" if approval < 30 else None,
                  delta_color="inverse")
        c2.metric("緊張度", f"{tension}",
                  delta="高" if tension >= 70 else None,
                  delta_color="inverse")
        c3.metric("エネルギー", f"{energy}",
                  delta="逼迫" if energy < 30 else None,
                  delta_color="inverse")

        if approval < 30:
            st.error("⚠️ 内閣支持率が危険水域です。退陣圧力が高まっています。")
        if tension >= 70:
            st.error("⚠️ 周辺緊張度が極めて高い。軍事衝突のリスク。")
        if energy < 30:
            st.warning("⚠️ エネルギー備蓄が逼迫しています。")

        summary = gs.get("summary")
        if summary:
            with st.expander("📜 これまでの経緯（要約）", expanded=False):
                st.write(summary)

        _render_faction_relations(gs)
        st.divider()
        for category in ("political", "economic", "security"):
            label = {"political": "政治", "economic": "経済", "security": "安全保障"}[category]
            st.subheader(label)
            for cat, key, plabel, unit in PARAM_META:
                if cat != category:
                    continue
                value = p[cat][key]
                st.write(f"{plabel}: **{value}{unit}**")
                if key != "defense_budget_gdp":
                    st.progress(_bar_value(value))


def render_turn_record(record: dict) -> None:
    """1ターン分のやり取りを表示する。"""
    if record.get("auto_pm"):
        avatar, label = "🤖", f"**総理AI の決断（第{record['turn']}ターン）**"
    else:
        avatar, label = "🎌", f"**総理の決断（第{record['turn']}ターン）**"
    with st.chat_message("user", avatar=avatar):
        st.markdown(label)
        st.write(record["player_action"])

    for key, text in record["reactions"].items():
        persona = PERSONAS_BY_KEY.get(key)
        icon = persona.icon if persona else "💬"
        name = persona.name if persona else key
        with st.chat_message("assistant", avatar=icon):
            st.markdown(f"**{name}**")
            st.write(text)

    with st.chat_message("assistant", avatar="⚖️"):
        st.markdown("**ゲームマスター（情勢の推移）**")
        st.caption(f"判定根拠: {record['reasoning']}")
        st.write(record["narrative"])
        st.info(f"🆕 次の危機: {record['next_crisis']}")


# --------------------------------------------------------------------------- #
# バックグラウンドスレッドでターンを実行し、進捗をキューで受け取る
# --------------------------------------------------------------------------- #

def _run_turn_thread(
    client, game_state: Dict[str, Any], player_action: str,
    progress_q: queue.Queue, result_q: queue.Queue,
) -> None:
    """別スレッドで非同期ターン処理を実行する。

    asyncio.run() を Streamlit のメインスレッド外で呼ぶことで、
    メインスレッドがキューをポーリングしながら UI を更新できる。
    """
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    def on_phase(label: str) -> None:
        progress_q.put(("phase", None, label))

    def on_token(persona: Persona | None, partial: str) -> None:
        progress_q.put(("token", persona, partial))

    try:
        record = loop.run_until_complete(
            process_turn(client, game_state, player_action,
                         on_token=on_token, on_phase=on_phase)
        )
        result_q.put(("ok", record))
    except Exception as exc:
        result_q.put(("error", exc))
    finally:
        loop.close()


def _format_token_line(persona: Persona | None, partial: str) -> str:
    """ストリーミング中のトークン行を整形する。

    qwen3 等は <think>...</think> ブロックで長い内部思考を出力するため、
    思考中かどうかを検出して表示を切り替える。
    """
    icon = persona.icon if persona else "⚖️"
    name = persona.name if persona else "GM"
    prefix = f"{icon} **{name}**："

    think_open = partial.count("<think>")
    think_close = partial.count("</think>")
    in_think = think_open > think_close

    if in_think:
        # 思考ブロック内 → トークン数で進捗を示す
        token_count = len(partial)
        return f"{prefix} 🤔 Thinking… `{token_count} トークン`"

    # 思考終了後（または思考なし）→ 実際の出力末尾20文字
    if "</think>" in partial:
        actual = partial.split("</think>")[-1].strip()
    else:
        actual = partial
    tail = actual[-20:] if len(actual) > 20 else actual
    return f"{prefix} `…{tail}`"


def run_turn_with_live_log(
    client, game_state: Dict[str, Any], player_action: str
) -> Dict[str, Any]:
    """バックグラウンドスレッドでターンを実行し、st.status でライブログを表示する。"""
    progress_q: queue.Queue = queue.Queue()
    result_q: queue.Queue = queue.Queue()

    thread = threading.Thread(
        target=_run_turn_thread,
        args=(client, game_state, player_action, progress_q, result_q),
        daemon=True,
    )
    thread.start()

    log_lines: list[str] = []
    # 現在ストリーミング中のログ行インデックス（-1 = なし）
    streaming_idx: list[int] = [-1]

    with st.status("各方面が反応し、情勢が動いています…", expanded=True) as status_box:
        log_area = st.empty()

        while True:
            # キューのイベントをまとめて消費してからまとめて描画する。
            updated = False
            while True:
                try:
                    event = progress_q.get_nowait()
                except queue.Empty:
                    break

                kind, persona, text = event
                if kind == "phase":
                    log_lines.append(text)
                    streaming_idx[0] = len(log_lines) - 1
                    updated = True
                elif kind == "token":
                    line = _format_token_line(persona, text)
                    if streaming_idx[0] >= 0:
                        log_lines[streaming_idx[0]] = line
                    else:
                        log_lines.append(line)
                        streaming_idx[0] = len(log_lines) - 1
                    updated = True

            if updated:
                log_area.markdown("\n\n".join(log_lines))

            # 完了チェック
            if not result_q.empty():
                break
            if not thread.is_alive():
                break

            time.sleep(_POLL_INTERVAL)

        # 結果回収
        thread.join(timeout=5)
        result = result_q.get()
        if result[0] == "error":
            status_box.update(label="エラーが発生しました", state="error", expanded=True)
            st.exception(result[1])
            st.stop()

        status_box.update(label="完了 ✓", state="complete", expanded=False)
        return result[1]


# --------------------------------------------------------------------------- #
# メイン
# --------------------------------------------------------------------------- #

def main() -> None:
    init_session()
    render_sidebar()
    gs = st.session_state.game_state

    st.title("東アジア地政学シミュレーター")
    st.markdown("あなたは日本国の総理大臣です。危機に対し、政策と外交方針を指示してください。")

    game_over = gs.get("game_over")

    if not game_over:
        st.error(f"🚨 【速報】{gs['current_crisis']}")

    for record in gs["history"]:
        render_turn_record(record)
        st.divider()

    if game_over:
        icon = "🏳️" if game_over["type"] == "resignation" else "💥"
        st.error(f"{icon} **GAME OVER ── {game_over['title']}**")
        st.write(game_over["message"])
        st.caption(f"在任: 第{gs['turn']}ターン / {gs['year']}年{gs['month']}月まで")
        st.button("🔄 もう一度プレイする", on_click=reset_game,
                  use_container_width=True, type="primary")
        return

    col_input, col_auto = st.columns([4, 1])
    with col_input:
        action = st.chat_input("総理、ご決断を：")
    with col_auto:
        auto_clicked = st.button(
            "🤖 総理AIに決断させる", use_container_width=True, help="LLMが行動を自動決定します"
        )

    if action:
        record = run_turn_with_live_log(st.session_state.client, gs, action)
        render_turn_record(record)
        st.rerun()
    elif auto_clicked:
        record = run_turn_with_live_log(st.session_state.client, gs, None)
        render_turn_record(record)
        st.rerun()


if __name__ == "__main__":
    main()
