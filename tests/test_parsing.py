"""parsing モジュールのテスト。"""

from japansim.parsing import extract_json


def test_plain_json():
    assert extract_json('{"a": 1}') == {"a": 1}


def test_json_with_code_fence():
    text = '```json\n{"a": 1, "b": 2}\n```'
    assert extract_json(text) == {"a": 1, "b": 2}


def test_json_with_surrounding_text():
    text = 'はい、こちらが結果です:\n{"reasoning": "ok", "n": 3} 以上です。'
    assert extract_json(text) == {"reasoning": "ok", "n": 3}


def test_nested_json():
    text = 'ノイズ {"x": {"y": {"z": 1}}, "w": 2} ノイズ'
    assert extract_json(text) == {"x": {"y": {"z": 1}}, "w": 2}


def test_braces_inside_string_not_confused():
    text = '{"msg": "これは } 閉じ括弧 { を含む文字列です", "ok": true}'
    assert extract_json(text) == {"msg": "これは } 閉じ括弧 { を含む文字列です", "ok": True}


def test_invalid_json_returns_none():
    assert extract_json("これはJSONではありません") is None


def test_empty_returns_none():
    assert extract_json("") is None
    assert extract_json(None) is None


def test_unbalanced_returns_none():
    assert extract_json('{"a": 1') is None
