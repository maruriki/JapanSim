"""engine モジュールのテスト（モッククライアント使用、外部依存なし）。"""

import pytest

from japansim import state as S
from japansim.engine import (
    process_turn,
    run_agents,
    run_gm,
    run_pm,
    summarize_history,
)
from japansim.llm import LLMClient, MockLLMClient
from japansim.personas import PERSONAS


async def test_run_agents_runs_sequentially_and_in_order():
    """エージェントが1体ずつ順番に呼ばれること（並行ではない）。"""
    import asyncio

    class RecordingClient(LLMClient):
        def __init__(self):
            self.active = 0
            self.max_active = 0
            self.order = []

        async def complete(self, system, user):
            return "コメント"  # 基底クラスの stream_complete に委譲される

        async def stream_complete(self, system, user):
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            await asyncio.sleep(0)  # 並行なら他がここで割り込む
            for p in PERSONAS:
                if p.key in user:  # 英語プロンプトでは key が user に含まれる
                    self.order.append(p.key)
                    break
            self.active -= 1
            yield "コメント"

    client = RecordingClient()
    gs = S.default_game_state()
    await run_agents(client, gs, "test")
    # 同時実行数が常に1（逐次）であること
    assert client.max_active == 1
    # 定義順に呼ばれていること
    assert client.order == [p.key for p in PERSONAS]


async def test_run_agents_returns_all_personas():
    client = MockLLMClient()
    gs = S.default_game_state()
    reactions = await run_agents(client, gs, "防衛体制を強化する")
    assert set(reactions.keys()) == {p.key for p in PERSONAS}
    assert all(isinstance(v, str) and v for v in reactions.values())


async def test_on_token_called_for_each_persona():
    """on_token コールバックが全5派閥について呼ばれ、最終的に完全なテキストを受け取ること。"""
    client = MockLLMClient()
    gs = S.default_game_state()
    events = []

    def on_token(persona, partial):
        events.append((persona.key, partial))

    reactions = await run_agents(client, gs, "test", on_token=on_token)

    seen_keys = {e[0] for e in events}
    assert seen_keys == {p.key for p in PERSONAS}
    # 各派閥の最終コールバックテキストが reactions と一致すること
    final_per_key = {}
    for key, partial in events:
        final_per_key[key] = partial
    for key, text in reactions.items():
        assert final_per_key[key].strip() == text


async def test_mock_gives_distinct_reply_per_persona():
    """モックが5派閥それぞれに固有の応答を返すこと（汎用応答に落ちない）。"""
    client = MockLLMClient()
    gs = S.default_game_state()
    reactions = await run_agents(client, gs, "test")
    assert "（モック応答）" not in reactions.values()
    assert len(set(reactions.values())) == len(PERSONAS)


async def test_run_gm_returns_valid_structure():
    client = MockLLMClient()
    gs = S.default_game_state()
    result = await run_gm(client, gs, "強硬策", {})
    assert "parameter_changes" in result
    assert "next_crisis" in result and result["next_crisis"]
    assert isinstance(result["parameter_changes"], dict)
    assert "faction_relations_changes" in result
    assert isinstance(result["faction_relations_changes"], dict)


async def test_process_turn_updates_faction_relations():
    """ターン後に派閥間好感度が更新されること。"""
    client = MockLLMClient()
    gs = S.default_game_state()
    before = gs["faction_relations"]["opposition_party"]["chief_cabinet_secretary"]
    await process_turn(client, gs, "test")
    after = gs["faction_relations"]["opposition_party"]["chief_cabinet_secretary"]
    # モック GM は -3 を返すので 50-3=47 になるはず
    assert after == before - 3


async def test_process_turn_advances_and_updates():
    client = MockLLMClient()
    gs = S.default_game_state()
    record = await process_turn(client, gs, "エネルギー確保を最優先する")

    # ターンが進んでいる
    assert gs["turn"] == 2
    assert gs["month"] == 5
    # 履歴が追加されている
    assert len(gs["history"]) == 1
    assert record["turn"] == 1
    # 危機が次のものに遷移
    assert gs["current_crisis"] == record["next_crisis"]
    # 全パラメータが境界内
    for cat, bounds in S.PARAM_BOUNDS.items():
        for key, (lo, hi) in bounds.items():
            assert lo <= gs["parameters"][cat][key] <= hi


async def test_process_turn_respects_delta_cap_with_extreme_gm():
    """GM が極端な値を返してもクランプされること。
    cabinet_approval はデルタ制限なし（値の境界のみ）、party_unity は ±15 制限あり。
    """

    class ExtremeGM(LLMClient):
        async def complete(self, system, user):
            if "Game Master" in system:
                return (
                    '{"reasoning":"x","parameter_changes":'
                    '{"political":{"cabinet_approval":1000,"party_unity":1000},'
                    '"economic":{},"security":{}},'
                    '"narrative":"y","next_crisis":"次の危機"}'
                )
            return "コメント"

    gs = S.default_game_state()
    before_unity = gs["parameters"]["political"]["party_unity"]  # 70
    await process_turn(ExtremeGM(), gs, "test")
    # cabinet_approval: デルタ制限なし → 値の上限 100 にクリップ
    assert gs["parameters"]["political"]["cabinet_approval"] == 100
    # party_unity: ±15 制限 → 70+15=85
    assert gs["parameters"]["political"]["party_unity"] == before_unity + 15


async def test_process_turn_handles_garbage_gm_output():
    """GM がJSONでない出力を返してもフォールバックで進行すること。"""

    class GarbageGM(LLMClient):
        async def complete(self, system, user):
            if "Game Master" in system:
                return "申し訳ありませんが計算できませんでした。"
            return "コメント"

    gs = S.default_game_state()
    record = await process_turn(GarbageGM(), gs, "test")
    # 例外なく進行し、危機は据え置き（フォールバック）
    assert gs["turn"] == 2
    assert record["next_crisis"]


async def test_agent_failure_does_not_break_turn():
    """1エージェントが例外を投げても処理が継続すること。"""

    class FlakyClient(LLMClient):
        async def complete(self, system, user):
            if "opposition" in system.lower():  # 英語システムプロンプトで検出
                raise RuntimeError("接続失敗")
            if "Game Master" in system:
                return '{"reasoning":"x","parameter_changes":{},"narrative":"y","next_crisis":"z"}'
            return "コメント"

    gs = S.default_game_state()
    record = await process_turn(FlakyClient(), gs, "test")
    assert "opposition_party" in record["reactions"]
    assert "失敗" in record["reactions"]["opposition_party"]
    assert gs["turn"] == 2


async def test_on_phase_called_for_all_phases():
    """on_phase がエージェント5体+GM分の計6回呼ばれること。"""
    client = MockLLMClient()
    gs = S.default_game_state()
    phases = []
    await process_turn(client, gs, "test", on_phase=phases.append)
    # [1/5]…[5/5] + GM = 6回以上（要約はインターバル未到達なので呼ばれない）
    agent_phases = [p for p in phases if "/5]" in p]
    gm_phases = [p for p in phases if "ゲームマスター" in p]  # phase ラベルは日本語のまま
    assert len(agent_phases) == 5
    assert len(gm_phases) == 1


async def test_on_phase_summary_called_at_interval(monkeypatch):
    monkeypatch.setenv("JAPANSIM_SUMMARY_INTERVAL", "1")
    client = MockLLMClient()
    gs = S.default_game_state()
    phases = []
    await process_turn(client, gs, "test", on_phase=phases.append)
    assert any("要約" in p for p in phases)


async def test_agent_memory_recorded_after_turn():
    client = MockLLMClient()
    gs = S.default_game_state()
    await process_turn(client, gs, "防衛強化")
    # 各派閥のメモリに前回発言が記録されている
    assert all(gs["agent_memory"][p.key] for p in PERSONAS)


async def test_run_pm_returns_text():
    """run_pm がモックで日本語テキストを返すこと。"""
    client = MockLLMClient()
    gs = S.default_game_state()
    action = await run_pm(client, gs)
    assert isinstance(action, str) and action


async def test_process_turn_auto_pm():
    """player_action=None で総理AI が行動を決定し、ターンが正常に進むこと。"""
    client = MockLLMClient()
    gs = S.default_game_state()
    record = await process_turn(client, gs, player_action=None)
    assert record["auto_pm"] is True
    assert isinstance(record["player_action"], str) and record["player_action"]
    assert gs["turn"] == 2  # ターンが進んでいる


async def test_process_turn_manual_pm():
    """player_action を渡した場合は auto_pm=False になること。"""
    client = MockLLMClient()
    gs = S.default_game_state()
    record = await process_turn(client, gs, player_action="外交交渉を最優先する")
    assert record["auto_pm"] is False
    assert record["player_action"] == "外交交渉を最優先する"


async def test_summarize_history_returns_text():
    client = MockLLMClient()
    gs = S.default_game_state()
    await process_turn(client, gs, "一手目")
    summary = await summarize_history(client, gs)
    assert isinstance(summary, str) and summary


async def test_summary_updated_at_interval(monkeypatch):
    monkeypatch.setenv("JAPANSIM_SUMMARY_INTERVAL", "1")
    client = MockLLMClient()
    gs = S.default_game_state()
    await process_turn(client, gs, "一手目")
    # interval=1 なので1ターン後に要約が入る
    assert gs["summary"]


async def test_summary_not_updated_before_interval(monkeypatch):
    monkeypatch.setenv("JAPANSIM_SUMMARY_INTERVAL", "5")
    client = MockLLMClient()
    gs = S.default_game_state()
    await process_turn(client, gs, "一手目")
    # 5ターン未満では要約は空のまま
    assert gs["summary"] == ""


async def test_game_over_stops_turn_progression():
    """支持率が0に落ちると総辞職でターンが進まないこと。"""

    class CrashApproval(LLMClient):
        async def complete(self, system, user):
            if "Game Master" in system:  # 英語プロンプトに合わせた検出
                return (
                    '{"reasoning":"x","parameter_changes":'
                    '{"political":{"cabinet_approval":-15},"economic":{},"security":{}},'
                    '"narrative":"y","next_crisis":"次の危機"}'
                )
            return "コメント"

    gs = S.default_game_state()
    gs["parameters"]["political"]["cabinet_approval"] = 5  # -15で0へ
    record = await process_turn(CrashApproval(), gs, "失策")
    assert gs["game_over"] is not None
    assert gs["game_over"]["type"] == "resignation"
    assert record["game_over"]["type"] == "resignation"
    # ターンは進行しない（在任終了）
    assert gs["turn"] == 1
