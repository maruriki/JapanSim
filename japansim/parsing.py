"""ローカル LLM の出力から JSON を頑健に抽出する。

ローカル LLM は JSON の前後に説明文や ```json フェンスを付けることがあるため、
最初の `{` から対応する `}` までを括弧の対応を数えて抽出し、json.loads する。
失敗時は None を返し、呼び出し側でフォールバックする。
"""

from __future__ import annotations

import json
from typing import Any, Optional


def _strip_code_fence(text: str) -> str:
    """```json ... ``` のようなマークダウンフェンスを除去する。"""
    t = text.strip()
    if t.startswith("```"):
        # 先頭フェンス行（```json / ``` 等）を落とす
        first_newline = t.find("\n")
        if first_newline != -1:
            t = t[first_newline + 1 :]
        # 末尾フェンスを落とす
        if t.rstrip().endswith("```"):
            t = t.rstrip()[: -3]
    return t


def _find_balanced_object(text: str) -> Optional[str]:
    """文字列中の最初のバランスした {...} を返す（文字列リテラル内の波括弧は無視）。"""
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    in_string = False
    escape = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    return None


def extract_json(text: str) -> Optional[Any]:
    """text から JSON オブジェクトを抽出してパースする。失敗時 None。"""
    if not text:
        return None
    cleaned = _strip_code_fence(text)

    # まず素直に全体をパース
    try:
        return json.loads(cleaned)
    except (json.JSONDecodeError, ValueError):
        pass

    # バランスした {...} を抜き出してパース
    candidate = _find_balanced_object(cleaned)
    if candidate is None:
        return None
    try:
        return json.loads(candidate)
    except (json.JSONDecodeError, ValueError):
        return None
