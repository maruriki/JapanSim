"""東アジア地政学シミュレーター (JapanSim) コアパッケージ。

LLM 非依存のコアロジック（状態管理・JSON パース・プロンプト生成）と、
LLM クライアント / エンジンを提供する。
"""

__all__ = ["state", "parsing", "personas", "prompts", "llm", "engine", "config"]
