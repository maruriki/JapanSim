"""ゲーム状態（game_state）の管理。

LLM 非依存の純粋ロジック。仕様書の「絶対法則」のうち Python 側で
保証すべき2点をここで実装する:

1. 変動幅制限: 1ターンの各パラメータ変動は最大 ±15（防衛費GDP比のみ ±1.0）。
   ただし cabinet_approval（内閣支持率）はデルタ制限なし（値の境界クランプのみ）。
2. クリッピング: 更新後の値は各パラメータの境界 [lo, hi] にクランプ。
"""

from __future__ import annotations

import copy
from typing import Any, Dict, Optional, Tuple

from .personas import PERSONAS

Number = float

# 各パラメータの境界 (lo, hi)。基本は 0–100、防衛費GDP比のみ別スケール。
PARAM_BOUNDS: Dict[str, Dict[str, Tuple[Number, Number]]] = {
    "political": {
        "cabinet_approval": (0, 100),
        "party_unity": (0, 100),
        "nationalism": (0, 100),
    },
    "economic": {
        "market_stability": (0, 100),
        "energy_reserve": (0, 100),
        "supply_chain": (0, 100),
        "fiscal_health": (0, 100),
    },
    "security": {
        "us_alliance": (0, 100),
        "defense_capability": (0, 100),
        "defense_budget_gdp": (0.0, 15.0),
        "regional_tension": (0, 100),
    },
}

# 1ターンあたりの最大変動幅。
MAX_DELTA: Number = 15
# 防衛費GDP比は急変しないため別枠で制限。
MAX_DELTA_BUDGET: Number = 1.0
_BUDGET_KEY = "defense_budget_gdp"
# デルタ制限を適用しないパラメータ（値の境界クランプのみ）。
_UNCAPPED_KEYS = {"cabinet_approval"}
# 派閥間好感度の1ターン最大変動幅。
_MAX_RELATION_DELTA: Number = 10


def default_game_state() -> Dict[str, Any]:
    """仕様書の初期状態を返す。"""
    return {
        "turn": 1,
        "year": 2026,
        "month": 4,
        "current_crisis": (
            "南シナ海で外国商船が臨検され、日本のLNGタンカーの航路が制限される兆候"
        ),
        "parameters": {
            "political": {
                "cabinet_approval": 45,
                "party_unity": 70,
                "nationalism": 30,
            },
            "economic": {
                "market_stability": 80,
                "energy_reserve": 90,
                "supply_chain": 85,
                "fiscal_health": 60,
            },
            "security": {
                "us_alliance": 75,
                "defense_capability": 65,
                "defense_budget_gdp": 1.2,
                "regional_tension": 40,
            },
        },
        "history": [],
        # 数ターンごとにLLMで更新する「これまでの経緯」要約。
        "summary": "",
        # 各派閥(エージェント)が自分の前回発言を記憶するための領域。
        "agent_memory": {p.key: "" for p in PERSONAS},
        # ゲームオーバー情報（None なら継続中）。
        "game_over": None,
        # 派閥間好感度 {src_key: {tgt_key: 0-100}}。初期値 50（中立）。
        "faction_relations": {
            p.key: {q.key: 50 for q in PERSONAS if q.key != p.key}
            for p in PERSONAS
        },
    }


# ゲームオーバー判定条件。(カテゴリ, キー, 比較演算, しきい値, 結果dict) の順で評価。
def check_game_over(state: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """終了条件に該当すれば終了情報を返す。継続中なら None。"""
    p = state["parameters"]
    if p["political"]["cabinet_approval"] <= 0:
        return {
            "type": "resignation",
            "title": "内閣総辞職",
            "message": (
                "内閣支持率が地に落ち、与党内からも見放された総理は退陣を表明。"
                "あなたの政権はここに幕を閉じた。"
            ),
        }
    if p["security"]["regional_tension"] >= 100:
        return {
            "type": "war",
            "title": "有事突入",
            "message": (
                "周辺緊張度が限界に達し、東アジアはついに武力衝突の段階へ。"
                "シミュレーションは最悪のシナリオを迎えた。"
            ),
        }
    return None


def clamp(value: Number, lo: Number, hi: Number) -> Number:
    """value を [lo, hi] に収める。"""
    return max(lo, min(hi, value))


def _limit_delta(delta: Number, key: str) -> Number:
    """1ターンの変動幅を制限する。_UNCAPPED_KEYS は制限なし（境界クランプのみ）。"""
    if key in _UNCAPPED_KEYS:
        return delta
    cap = MAX_DELTA_BUDGET if key == _BUDGET_KEY else MAX_DELTA
    return clamp(delta, -cap, cap)


def _coerce_number(raw: Any) -> Number:
    """LLM が文字列や None を返しても安全に数値化する。"""
    if raw is None:
        return 0
    if isinstance(raw, bool):  # bool は int のサブクラスなので先に除外
        return 0
    if isinstance(raw, (int, float)):
        return raw
    try:
        return float(str(raw).strip())
    except (ValueError, TypeError):
        return 0


def apply_parameter_changes(
    state: Dict[str, Any], changes: Dict[str, Any]
) -> Dict[str, Any]:
    """GM が返した変動値を state に適用する（破壊的更新）。

    - 未知のカテゴリ/キーは無視。
    - 変動値は ±MAX_DELTA（防衛費は ±MAX_DELTA_BUDGET）に制限。
    - 適用後は各境界にクランプ。整数系パラメータは int に丸める。

    Returns: 更新後の state（同一オブジェクト）。
    """
    changes = changes or {}
    params = state["parameters"]
    for category, bounds in PARAM_BOUNDS.items():
        cat_changes = changes.get(category) or {}
        if not isinstance(cat_changes, dict):
            continue
        for key, (lo, hi) in bounds.items():
            if key not in cat_changes:
                continue
            delta = _limit_delta(_coerce_number(cat_changes[key]), key)
            new_value = clamp(params[category][key] + delta, lo, hi)
            # 防衛費GDP比は小数1桁、その他は整数。
            if key == _BUDGET_KEY:
                new_value = round(float(new_value), 1)
            else:
                new_value = int(round(new_value))
            params[category][key] = new_value
    return state


def apply_faction_relations_changes(
    state: Dict[str, Any], changes: Dict[str, Any]
) -> Dict[str, Any]:
    """派閥間好感度を更新する（±_MAX_RELATION_DELTA 制限、[0,100] クランプ）。"""
    relations = state.setdefault(
        "faction_relations",
        {p.key: {q.key: 50 for q in PERSONAS if q.key != p.key} for p in PERSONAS},
    )
    if not changes or not isinstance(changes, dict):
        return state
    for src_key, targets in changes.items():
        if src_key not in relations or not isinstance(targets, dict):
            continue
        for tgt_key, delta in targets.items():
            if tgt_key not in relations[src_key]:
                continue
            d = clamp(_coerce_number(delta), -_MAX_RELATION_DELTA, _MAX_RELATION_DELTA)
            relations[src_key][tgt_key] = int(clamp(relations[src_key][tgt_key] + d, 0, 100))
    return state


def advance_turn(state: Dict[str, Any]) -> Dict[str, Any]:
    """月を1つ進め、ターン数を加算する（12月→翌年1月）。"""
    state["month"] += 1
    if state["month"] > 12:
        state["month"] = 1
        state["year"] += 1
    state["turn"] += 1
    return state


def snapshot_parameters(state: Dict[str, Any]) -> Dict[str, Any]:
    """パラメータの深いコピーを返す（履歴保存用）。"""
    return copy.deepcopy(state["parameters"])
