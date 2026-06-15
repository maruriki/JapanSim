# 東アジア地政学シミュレーター (JapanSim)

ローカル LLM (Ollama) を活用した、ブラウザベース（Streamlit）のテキスト型・地政学シミュレーションゲーム。
プレイヤーは **日本の総理大臣** となり、東アジアの危機に対して政策・外交方針をテキストで指示する。
国内5エージェント（官房長官・野党・財界・産業界・民衆）が順番に反応し、ゲームマスター(GM) AI が
国家パラメータを更新して次の危機を生成する。

## 特徴

- **マルチエージェント逐次推論** … 5エージェントを1体ずつ順番に推論（ローカルLLMの並行リクエスト負荷を回避）。
- **GM による状態更新** … JSON 出力を頑健にパースし、国家パラメータを加減算。
- **絶対法則の防御実装** … 1ターンの変動は ±15（防衛費GDP比は ±1.0）に制限し、
  各値を境界 `[0, 100]` にクランプ（LLM が暴れても破綻しない）。
- **モックモード（デフォルト ON）** … LLM 無しで UI デバッグ・テストが可能。

## セットアップ

```bash
pip install -r requirements-dev.txt   # 実行 + テスト
# あるいは実行だけなら
pip install -r requirements.txt
```

## 実行

### モックモード（LLM 不要・デフォルト）

```bash
streamlit run app.py
```

### 実 LLM（Ollama）モード

事前に Ollama を起動しモデルを取得しておく:

```bash
ollama pull qwen3.5:9b
ollama serve   # 既に動いていれば不要
```

環境変数で実 LLM に切り替えて起動:

```bash
# bash
JAPANSIM_MOCK=0
OLLAMA_MODEL=qwen3.5:9b
streamlit run app.py
```

```powershell
# PowerShell
$env:JAPANSIM_MOCK="0"; $env:OLLAMA_MODEL="qwen3.5:9b"; streamlit run app.py
```

# OpenRouter モード（Reasoning なし）
$env:JAPANSIM_MOCK="0"
$env:OPENROUTER_API_KEY="sk-or-v1-xxxx"
$env:OPENROUTER_MODEL="google/gemma-3-27b-it:free"
streamlit run app.py

# Reasoning ON（qwen3 系など対応モデルで <think> ブロックが表示される）
$env:OPENROUTER_REASONING="1"
$env:OPENROUTER_MODEL="qwen/qwen3-30b-a3b:free"
streamlit run app.py


## 環境変数

| 変数 | 既定値 | 説明 |
|------|--------|------|
| `JAPANSIM_MOCK` | `1` (ON) | `0` で実 LLM、それ以外でモック |
| `OLLAMA_BASE_URL` | `http://localhost:11434/v1` | Ollama の OpenAI 互換 API |
| `OLLAMA_MODEL` | `qwen3.5:9b` | 使用モデル |
| `OLLAMA_API_KEY` | `ollama` | ダミーキー（Ollama は不要） |
| `JAPANSIM_TIMEOUT` | `120` | リクエストタイムアウト秒 |

## テスト

```bash
pytest -q
```

LLM 非依存（モッククライアント）なので外部サービスなしで全テストが走る。

## 構成

```
app.py                 Streamlit UI（薄い表示層）
japansim/
  config.py            環境変数設定
  state.py             game_state・変動幅制限・クランプ・ターン進行
  parsing.py           LLM 出力からの頑健な JSON 抽出
  personas.py          5エージェントのペルソナ定義
  prompts.py           エージェント／GM プロンプト生成
  llm.py               LLMClient（Mock / Ollama）
  engine.py            ゲームループ（逐次エージェント → GM → 状態更新）
tests/                 pytest テスト一式
```

## ゲームループ（1ターン）

1. **UI 表示** … 現在の危機とパラメータを表示。
2. **入力** … `st.chat_input` で総理の指示を受け取る。
3. **エージェントフェーズ** … 5エージェントに1体ずつ順番に送信し反応を取得。
4. **GM フェーズ** … 反応・状態・指示を GM に送り、変動値と次シナリオを JSON で取得。
5. **状態更新** … JSON をパースし、変動幅制限＋クランプを適用して `game_state` を更新。
6. **ターン進行** … 月を進め、次の危機へ遷移して再描画。
