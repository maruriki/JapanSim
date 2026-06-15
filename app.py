"""東アジア地政学シミュレーター — Streamlit UI。

実行:
    streamlit run app.py

モックモード（デフォルト）は LLM 不要。実 LLM は環境変数:
    JAPANSIM_MOCK=0 OLLAMA_MODEL=qwen2.5:7b streamlit run app.py
"""

from __future__ import annotations

import streamlit as st

from japansim import config
from japansim.engine import process_turn_sync
from japansim.llm import get_client
from japansim.personas import PERSONAS_BY_KEY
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


def init_session() -> None:
    if "game_state" not in st.session_state:
        st.session_state.game_state = default_game_state()
    if "client" not in st.session_state:
        st.session_state.client = get_client()


def reset_game() -> None:
    st.session_state.game_state = default_game_state()


def _bar_value(value: float) -> float:
    return max(0.0, min(1.0, value / 100.0))


def render_sidebar() -> None:
    gs = st.session_state.game_state
    with st.sidebar:
        st.header("🗾 日本国 ステータス")
        st.caption(
            f"{gs['year']}年 {gs['month']}月 ／ 第 {gs['turn']} ターン"
            + ("　🧪モック" if config.use_mock() else "　🤖LLM")
        )
        st.button("🔄 ゲームをリセット", on_click=reset_game, use_container_width=True)

        p = gs["parameters"]
        # 強調表示するパラメータ（危険域で警告）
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

        st.divider()
        for category in ("political", "economic", "security"):
            label = {"political": "政治", "economic": "経済", "security": "安全保障"}[category]
            st.subheader(label)
            for cat, key, plabel, unit in PARAM_META:
                if cat != category:
                    continue
                value = p[cat][key]
                if key == "defense_budget_gdp":
                    st.write(f"{plabel}: **{value}{unit}**")
                else:
                    st.write(f"{plabel}: **{value}{unit}**")
                    st.progress(_bar_value(value))


def render_turn_record(record: dict) -> None:
    """1ターン分のやり取りを表示する。"""
    with st.chat_message("user", avatar="🎌"):
        st.markdown(f"**総理の決断（第{record['turn']}ターン）**")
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


def main() -> None:
    init_session()
    render_sidebar()
    gs = st.session_state.game_state

    st.title("東アジア地政学シミュレーター")
    st.markdown("あなたは日本国の総理大臣です。危機に対し、政策と外交方針を指示してください。")

    # 現在の危機を速報バナーで表示
    st.error(f"🚨 【速報】{gs['current_crisis']}")

    # これまでの履歴を表示
    for record in gs["history"]:
        render_turn_record(record)
        st.divider()

    # 入力
    action = st.chat_input("総理、ご決断を：")
    if action:
        with st.spinner("各方面が反応し、情勢が動いています…"):
            record = process_turn_sync(st.session_state.client, gs, action)
        render_turn_record(record)
        st.rerun()


if __name__ == "__main__":
    main()
