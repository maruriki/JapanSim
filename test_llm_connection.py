"""Ollama LLM 接続テスト（ゲームロジック不要）。

使い方:
    # 非ストリーミング
    python test_llm_connection.py

    # ストリーミング
    python test_llm_connection.py --stream

    # モデル指定
    python test_llm_connection.py --model qwen3:8b --stream
"""

import argparse
import asyncio
import os
import sys
import time


async def test_simple(model: str, stream: bool) -> None:
    try:
        from openai import AsyncOpenAI
    except ImportError:
        print("ERROR: openai パッケージが見つかりません。`pip install openai` を実行してください。")
        sys.exit(1)

    base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")
    api_key = os.getenv("OLLAMA_API_KEY", "ollama")
    timeout = float(os.getenv("JAPANSIM_TIMEOUT", "120"))

    client = AsyncOpenAI(base_url=base_url, api_key=api_key, timeout=timeout)
    messages = [
        {"role": "system", "content": "あなたは日本語で答えるアシスタントです。"},
        {"role": "user", "content": "「こんにちは」と一言だけ答えてください。"},
    ]

    print(f"[設定] base_url={base_url}  model={model}  stream={stream}")
    print("[送信] 「こんにちは」と一言だけ答えてください。")
    print("-" * 40)

    t0 = time.perf_counter()

    if stream:
        resp = await client.chat.completions.create(
            model=model, messages=messages, stream=True
        )
        tokens = 0
        async for chunk in resp:
            delta = chunk.choices[0].delta.content or ""
            print(delta, end="", flush=True)
            tokens += len(delta)
        print()
        elapsed = time.perf_counter() - t0
        print("-" * 40)
        print(f"[完了] {tokens} 文字 / {elapsed:.1f} 秒")
    else:
        resp = await client.chat.completions.create(
            model=model, messages=messages, stream=False
        )
        elapsed = time.perf_counter() - t0
        text = resp.choices[0].message.content or ""
        print(text)
        print("-" * 40)
        print(f"[完了] {len(text)} 文字 / {elapsed:.1f} 秒")


def main() -> None:
    parser = argparse.ArgumentParser(description="Ollama LLM 接続テスト")
    parser.add_argument("--model", default=os.getenv("OLLAMA_MODEL", "qwen3.5:9b"))
    parser.add_argument("--stream", action="store_true")
    args = parser.parse_args()

    try:
        asyncio.run(test_simple(args.model, args.stream))
    except KeyboardInterrupt:
        print("\n中断されました")
    except Exception as e:
        print(f"\nERROR: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
