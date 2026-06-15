"""engine モジュールのテスト（モッククライアント使用、外部依存なし）。"""

import pytest

from japansim import state as S
from japansim.engine import process_turn, run_agents, run_gm
from japansim.llm import LLMClient, MockLLMClient
from japansim.personas import PERSONAS


async def test_run_agents_returns_all_personas():
    client = MockLLMClient()
    gs = S.default_game_state()
    reactions = await run_agents(client, gs, "防衛体制を強化する")
    assert set(reactions.keys()) == {p.key for p in PERSONAS}
    assert all(isinstance(v, str) and v for v in reactions.values())


async def test_run_gm_returns_valid_structure():
    client = MockLLMClient()
    gs = S.default_game_state()
    result = await run_gm(client, gs, "強硬策", {})
    assert "parameter_changes" in result
    assert "next_crisis" in result and result["next_crisis"]
    assert isinstance(result["parameter_changes"], dict)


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
    """GM が極端な値を返してもクランプされること。"""

    class ExtremeGM(LLMClient):
        async def complete(self, system, user):
            if "ゲームマスター" in system:
                return (
                    '{"reasoning":"x","parameter_changes":'
                    '{"political":{"cabinet_approval":1000},'
                    '"economic":{},"security":{}},'
                    '"narrative":"y","next_crisis":"次の危機"}'
                )
            return "コメント"

    gs = S.default_game_state()
    before = gs["parameters"]["political"]["cabinet_approval"]  # 45
    await process_turn(ExtremeGM(), gs, "test")
    # ±15 制限 → 60 を超えない
    assert gs["parameters"]["political"]["cabinet_approval"] == before + 15


async def test_process_turn_handles_garbage_gm_output():
    """GM がJSONでない出力を返してもフォールバックで進行すること。"""

    class GarbageGM(LLMClient):
        async def complete(self, system, user):
            if "ゲームマスター" in system:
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
            if "野党党首" in system:
                raise RuntimeError("接続失敗")
            if "ゲームマスター" in system:
                return '{"reasoning":"x","parameter_changes":{},"narrative":"y","next_crisis":"z"}'
            return "コメント"

    gs = S.default_game_state()
    record = await process_turn(FlakyClient(), gs, "test")
    assert "opposition_party" in record["reactions"]
    assert "失敗" in record["reactions"]["opposition_party"]
    assert gs["turn"] == 2
