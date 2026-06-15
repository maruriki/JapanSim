"""app.py のヘルパー関数テスト（Streamlit 不要）。"""

import sys, types

# Streamlit をインポートせずにヘルパーだけテストするため、
# app モジュールの import 前にダミーモジュールを差し込む。
_st = types.ModuleType("streamlit")
for _attr in ("set_page_config", "session_state", "sidebar", "status", "empty",
              "chat_input", "chat_message", "title", "markdown", "write", "error",
              "warning", "info", "caption", "divider", "progress", "metric",
              "button", "expander", "columns", "spinner", "stop", "rerun", "exception"):
    setattr(_st, _attr, lambda *a, **kw: None)
sys.modules.setdefault("streamlit", _st)

from app import _format_token_line  # noqa: E402
from japansim.personas import PERSONAS  # noqa: E402


def _persona(key):
    from japansim.personas import PERSONAS_BY_KEY
    return PERSONAS_BY_KEY[key]


def test_format_token_normal():
    line = _format_token_line(_persona("opposition_party"), "これは通常の応答テキストです")
    assert "Thinking" not in line
    assert "通常の" in line or "テキスト" in line or "…" in line


def test_format_token_in_think_block():
    partial = "<think>" + "A" * 100  # </think> がまだ来ていない
    line = _format_token_line(_persona("chief_cabinet_secretary"), partial)
    assert "Thinking" in line
    # len("<think>") + 100 = 107 文字分が表示される
    assert "107 トークン" in line


def test_format_token_after_think_block():
    partial = "<think>内部思考</think>\n実際の回答がここに来る"
    line = _format_token_line(_persona("zaikai"), partial)
    assert "Thinking" not in line
    assert "回答" in line or "…" in line


def test_format_token_gm_no_persona():
    line = _format_token_line(None, '{"reasoning": "計算中')
    assert "GM" in line
    assert "⚖️" in line
