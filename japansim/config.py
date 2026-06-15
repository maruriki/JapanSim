"""環境変数ベースの設定。

すべて環境変数で上書き可能。LLM を持たない環境でも UI/テストを動かせるよう、
モックモードはデフォルトで ON。
"""

from __future__ import annotations

import os


def _env_flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def use_mock() -> bool:
    """モックモードか否か。

    ``JAPANSIM_MOCK`` 未設定時は True（=モック）。
    実 LLM を使うときは ``JAPANSIM_MOCK=0`` を明示する。
    """
    return _env_flag("JAPANSIM_MOCK", default=True)


def ollama_base_url() -> str:
    return os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1")


def ollama_model() -> str:
    return os.environ.get("OLLAMA_MODEL", "qwen3.5:9b")


def ollama_api_key() -> str:
    # Ollama の OpenAI 互換 API はキー不要だが openai クライアントが要求するためダミー。
    return os.environ.get("OLLAMA_API_KEY", "ollama")


def request_timeout() -> float:
    return float(os.environ.get("JAPANSIM_TIMEOUT", "120"))


def summary_interval() -> int:
    """履歴をLLM要約する間隔（ターン数）。0 以下で無効。"""
    try:
        return int(os.environ.get("JAPANSIM_SUMMARY_INTERVAL", "3"))
    except ValueError:
        return 3


# --------------------------------------------------------------------------- #
# OpenRouter
# --------------------------------------------------------------------------- #

def openrouter_api_key() -> str:
    return os.environ.get("OPENROUTER_API_KEY", "")


def openrouter_model() -> str:
    return os.environ.get("OPENROUTER_MODEL", "google/gemma-3-27b-it:free")


def openrouter_reasoning() -> bool:
    """Reasoning (thinking) を有効にするか。OPENROUTER_REASONING=1 で ON。"""
    return _env_flag("OPENROUTER_REASONING", default=False)


def use_openrouter() -> bool:
    return bool(openrouter_api_key())
