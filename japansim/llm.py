"""LLM クライアント抽象。

- ``MockLLMClient``: 外部依存なし。プロンプト内容からエージェント/GM を判定し、
  決定的なダミー応答を返す。UI デバッグ・テスト用。
- ``OllamaLLMClient``: Ollama の OpenAI 互換 API を ``openai`` 経由で叩く。
  ``openai`` は遅延 import するため、モック利用時は未インストールでも動く。
"""

from __future__ import annotations

import abc
import json
from typing import Any, Dict

from . import config
from .personas import PERSONAS, PERSONAS_BY_KEY


class LLMClient(abc.ABC):
    """system / user プロンプトを受け取りテキストを返す非同期クライアント。"""

    @abc.abstractmethod
    async def complete(self, system: str, user: str) -> str:  # pragma: no cover
        raise NotImplementedError


# --------------------------------------------------------------------------- #
# モック
# --------------------------------------------------------------------------- #
def _detect_persona_key(system: str) -> str | None:
    """システムプロンプトから対応するペルソナを推定する。"""
    for persona in PERSONAS:
        if persona.name in system or persona.key in system:
            return persona.key
    return None


_MOCK_AGENT_LINES = {
    "chief_cabinet_secretary": (
        "総理、ご指示の方針は理解いたします。ただし関係省庁との調整と法的整合性の確認が必要です。"
        "拙速な実行は支持率にも響きかねません。手続きを踏みつつ進めるべきと考えます。"
    ),
    "opposition_party": (
        "またしても説明不足だ。平和憲法の理念に反しないのか、国民負担はどうなるのか、"
        "政府は明確に答える責任がある。我々は徹底的にこの問題を追及していく。"
    ),
    "zaikai": (
        "市場はこのニュースに神経質になっています。為替と株価の安定が最優先です。"
        "地政学リスクが長期化すれば投資環境が悪化する。冷静で予見可能な政策運営を求めます。"
    ),
    "industry": (
        "現場は逼迫しています。航路制限が続けば原材料調達と輸出に直結し、工場稼働の維持が困難に。"
        "エネルギーとサプライチェーンの確保を最優先で手当てしていただきたい。"
    ),
    "public_opinion": (
        "#総理がんばれ ／ えっ大丈夫なの…？不安しかない ／ 強気でいけ！ ／ "
        "結局ガソリン上がるんでしょ？生活が苦しい ／ 戦争だけは絶対やめて"
    ),
}


def _mock_agent_reply(persona_key: str) -> str:
    return _MOCK_AGENT_LINES.get(persona_key, "（コメントなし）")


def _mock_gm_reply() -> str:
    """妥当な範囲の GM JSON を返す（決定的）。"""
    payload = {
        "reasoning": (
            "総理の対応で国内の結束はやや高まったが、強硬姿勢により周辺緊張度が上昇。"
            "防衛関連支出で財政余力はわずかに低下した。"
        ),
        "parameter_changes": {
            "political": {"cabinet_approval": 2, "party_unity": 3, "nationalism": 5},
            "economic": {
                "market_stability": -3,
                "energy_reserve": -2,
                "supply_chain": -1,
                "fiscal_health": -2,
            },
            "security": {
                "us_alliance": 2,
                "defense_capability": 3,
                "defense_budget_gdp": 0.1,
                "regional_tension": 6,
            },
        },
        "narrative": (
            "総理の決断は内外に波紋を広げた。同盟国は一定の評価を示す一方、"
            "周辺国は対抗措置を示唆。市場と世論は固唾をのんで次の展開を見守っている。"
        ),
        "next_crisis": (
            "周辺国が日本のEEZ付近で大規模な海上演習を予告し、民間航路への影響が懸念される事態"
        ),
    }
    return json.dumps(payload, ensure_ascii=False)


class MockLLMClient(LLMClient):
    """外部依存なしの決定的クライアント。"""

    async def complete(self, system: str, user: str) -> str:
        if "ゲームマスター" in system or "GM" in system:
            return _mock_gm_reply()
        persona_key = _detect_persona_key(system)
        if persona_key:
            return _mock_agent_reply(persona_key)
        return "（モック応答）"


# --------------------------------------------------------------------------- #
# Ollama (OpenAI 互換)
# --------------------------------------------------------------------------- #
class OllamaLLMClient(LLMClient):
    """Ollama の OpenAI 互換エンドポイントを叩くクライアント。"""

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        api_key: str | None = None,
        timeout: float | None = None,
    ) -> None:
        self.base_url = base_url or config.ollama_base_url()
        self.model = model or config.ollama_model()
        self.api_key = api_key or config.ollama_api_key()
        self.timeout = timeout if timeout is not None else config.request_timeout()
        self._client = None  # 遅延生成

    def _get_client(self):
        if self._client is None:
            try:
                from openai import AsyncOpenAI
            except ImportError as exc:  # pragma: no cover - 環境依存
                raise RuntimeError(
                    "openai パッケージが必要です。`pip install openai` を実行してください。"
                ) from exc
            self._client = AsyncOpenAI(
                base_url=self.base_url,
                api_key=self.api_key,
                timeout=self.timeout,
            )
        return self._client

    async def complete(self, system: str, user: str) -> str:
        client = self._get_client()
        resp = await client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=0.7,
        )
        return resp.choices[0].message.content or ""


def get_client() -> LLMClient:
    """設定に応じてクライアントを返す。"""
    if config.use_mock():
        return MockLLMClient()
    return OllamaLLMClient()
