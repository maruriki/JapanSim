"""LLM クライアント抽象。

- ``MockLLMClient``: 外部依存なし。プロンプト内容からエージェント/GM を判定し、
  決定的なダミー応答を返す。UI デバッグ・テスト用。
- ``OllamaLLMClient``: Ollama の OpenAI 互換 API を ``openai`` 経由で叩く。
  ``openai`` は遅延 import するため、モック利用時は未インストールでも動く。
"""

from __future__ import annotations

import abc
import asyncio
import json
from typing import Any, AsyncGenerator, Dict

from . import config
from .personas import PERSONAS, PERSONAS_BY_KEY


class LLMClient(abc.ABC):
    """system / user プロンプトを受け取りテキストを返す非同期クライアント。"""

    @abc.abstractmethod
    async def complete(self, system: str, user: str) -> str:  # pragma: no cover
        raise NotImplementedError

    async def stream_complete(
        self, system: str, user: str
    ) -> AsyncGenerator[str, None]:
        """テキストをチャンク単位で逐次 yield するデフォルト実装。

        サブクラスでオーバーライドしてネイティブストリーミングを提供できる。
        デフォルトは complete() を呼んで結果を一括 yield する。
        """
        yield await self.complete(system, user)


# --------------------------------------------------------------------------- #
# モック
# --------------------------------------------------------------------------- #
def _detect_persona_key(text: str) -> str | None:
    """プロンプト本文から対応するペルソナを推定する。"""
    for persona in PERSONAS:
        if persona.name in text or persona.key in text:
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


def _mock_pm_reply() -> str:
    return (
        "日米同盟を軸に関係国と外交協議を加速し、エネルギー備蓄の緊急補充を閣議決定する。"
        "国民には冷静な対応を求め、過度な緊張の高まりを抑制する。"
    )


def _mock_summary_reply() -> str:
    return (
        "（要約）日本はLNG航路の安全確保を巡る一連の危機に直面し、総理は外交と防衛の両面で"
        "対応を重ねてきた。国内では支持率と世論ナショナリズム、周辺緊張度が揺れ動き、"
        "財界・産業界は経済とサプライチェーンへの影響を強く懸念している。情勢は依然として流動的である。"
    )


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
        "faction_relations_changes": {
            "chief_cabinet_secretary": {
                "opposition_party": -2, "zaikai": 2, "industry": 1, "public_opinion": 1,
            },
            "opposition_party": {
                "chief_cabinet_secretary": -3, "zaikai": -2, "industry": -1, "public_opinion": 3,
            },
            "zaikai": {
                "chief_cabinet_secretary": 2, "opposition_party": -3, "industry": 2, "public_opinion": -1,
            },
            "industry": {
                "chief_cabinet_secretary": 1, "opposition_party": -2, "zaikai": 2, "public_opinion": 0,
            },
            "public_opinion": {
                "chief_cabinet_secretary": 1, "opposition_party": 2, "zaikai": -1, "industry": 0,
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
        if "Game Master" in system or "GM" in system:
            return _mock_gm_reply()
        if "geopolitical analyst" in system or "アナリスト" in system:
            return _mock_summary_reply()
        if "Prime Minister" in system:
            return _mock_pm_reply()
        # 派閥名は user 側（「あなた（財界代表）の立場から」）に必ず含まれるため両方を見る。
        persona_key = _detect_persona_key(f"{system}\n{user}")
        if persona_key:
            return _mock_agent_reply(persona_key)
        return "（モック応答）"

    async def stream_complete(
        self, system: str, user: str
    ) -> AsyncGenerator[str, None]:
        """ストリーミングを模倣して5文字ずつ yield する。"""
        full = await self.complete(system, user)
        chunk_size = 5
        for i in range(0, len(full), chunk_size):
            yield full[i : i + chunk_size]
            await asyncio.sleep(0)  # イベントループへ制御を返す


# --------------------------------------------------------------------------- #
# OpenRouter
# --------------------------------------------------------------------------- #
class OpenRouterLLMClient(LLMClient):
    """OpenRouter API クライアント。

    Reasoning 対応: reasoning チャンクを <think>…</think> に変換して
    既存の UI 表示ロジック (_format_token_line) と互換にする。
    """

    _BASE_URL = "https://openrouter.ai/api/v1"

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        reasoning: bool | None = None,
        timeout: float | None = None,
    ) -> None:
        self.api_key = api_key or config.openrouter_api_key()
        self.model = model or config.openrouter_model()
        self.reasoning = reasoning if reasoning is not None else config.openrouter_reasoning()
        self.timeout = timeout if timeout is not None else config.request_timeout()
        self._client = None

    def _get_client(self):
        if self._client is None:
            try:
                from openai import AsyncOpenAI
            except ImportError as exc:  # pragma: no cover
                raise RuntimeError(
                    "openai パッケージが必要です。`pip install openai` を実行してください。"
                ) from exc
            self._client = AsyncOpenAI(
                base_url=self._BASE_URL,
                api_key=self.api_key,
                timeout=self.timeout,
            )
        return self._client

    def _extra_body(self) -> dict | None:
        return {"reasoning": {"enabled": True}} if self.reasoning else None

    async def complete(self, system: str, user: str) -> str:
        client = self._get_client()
        kwargs: dict[str, Any] = dict(
            model=self.model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=0.7,
        )
        if self.reasoning:
            kwargs["extra_body"] = self._extra_body()
        resp = await client.chat.completions.create(**kwargs)
        return resp.choices[0].message.content or ""

    async def stream_complete(
        self, system: str, user: str
    ) -> AsyncGenerator[str, None]:
        client = self._get_client()
        kwargs: dict[str, Any] = dict(
            model=self.model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=0.7,
            stream=True,
        )
        if self.reasoning:
            kwargs["extra_body"] = self._extra_body()

        stream = await client.chat.completions.create(**kwargs)
        in_reasoning = False
        async for chunk in stream:
            delta = chunk.choices[0].delta

            # reasoning チャンク（OpenRouter 拡張フィールド）
            reasoning_text = getattr(delta, "reasoning", None)
            if reasoning_text is None and hasattr(delta, "model_extra"):
                reasoning_text = (delta.model_extra or {}).get("reasoning")
            if reasoning_text:
                if not in_reasoning:
                    yield "<think>"
                    in_reasoning = True
                yield reasoning_text

            # content チャンク
            if delta.content:
                if in_reasoning:
                    yield "</think>"
                    in_reasoning = False
                yield delta.content

        if in_reasoning:
            yield "</think>"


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

    async def stream_complete(
        self, system: str, user: str
    ) -> AsyncGenerator[str, None]:
        client = self._get_client()
        stream = await client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=0.7,
            stream=True,
        )
        async for chunk in stream:
            delta = chunk.choices[0].delta.content
            if delta:
                yield delta


def get_client() -> LLMClient:
    """設定に応じてクライアントを返す。優先順位: Mock > OpenRouter > Ollama。"""
    if config.use_mock():
        return MockLLMClient()
    if config.use_openrouter():
        return OpenRouterLLMClient()
    return OllamaLLMClient()
