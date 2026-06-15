"""state モジュールのテスト。"""

from japansim import state as S


def test_default_state_shape():
    gs = S.default_game_state()
    assert gs["turn"] == 1
    assert gs["year"] == 2026 and gs["month"] == 4
    assert set(gs["parameters"]) == {"political", "economic", "security"}
    assert gs["parameters"]["political"]["cabinet_approval"] == 45


def test_clamp_basic():
    assert S.clamp(150, 0, 100) == 100
    assert S.clamp(-5, 0, 100) == 0
    assert S.clamp(50, 0, 100) == 50


def test_apply_changes_within_bounds():
    gs = S.default_game_state()
    S.apply_parameter_changes(gs, {"political": {"cabinet_approval": 10}})
    assert gs["parameters"]["political"]["cabinet_approval"] == 55


def test_apply_changes_clips_to_max():
    gs = S.default_game_state()
    gs["parameters"]["economic"]["energy_reserve"] = 95
    # +15 制限後でも 95+15=110 → 100 にクリップ
    S.apply_parameter_changes(gs, {"economic": {"energy_reserve": 999}})
    assert gs["parameters"]["economic"]["energy_reserve"] == 100


def test_apply_changes_clips_to_zero():
    gs = S.default_game_state()
    gs["parameters"]["political"]["nationalism"] = 5
    S.apply_parameter_changes(gs, {"political": {"nationalism": -999}})
    assert gs["parameters"]["political"]["nationalism"] == 0


def test_delta_capped_at_15():
    gs = S.default_game_state()
    before = gs["parameters"]["security"]["defense_capability"]  # 65
    S.apply_parameter_changes(gs, {"security": {"defense_capability": 100}})
    # 1ターン±15制限 → 65+15=80
    assert gs["parameters"]["security"]["defense_capability"] == before + 15


def test_defense_budget_gdp_separate_scale():
    gs = S.default_game_state()
    before = gs["parameters"]["security"]["defense_budget_gdp"]  # 1.2
    S.apply_parameter_changes(gs, {"security": {"defense_budget_gdp": 5}})
    # ±1.0 制限 → 1.2 + 1.0 = 2.2、小数1桁
    assert gs["parameters"]["security"]["defense_budget_gdp"] == round(before + 1.0, 1)


def test_unknown_keys_ignored():
    gs = S.default_game_state()
    S.apply_parameter_changes(
        gs, {"bogus": {"x": 5}, "political": {"unknown_param": 10}}
    )
    # 既存値が変わっていないこと
    assert gs["parameters"]["political"]["cabinet_approval"] == 45


def test_non_numeric_delta_treated_as_zero():
    gs = S.default_game_state()
    S.apply_parameter_changes(gs, {"political": {"party_unity": "abc"}})
    assert gs["parameters"]["political"]["party_unity"] == 70


def test_string_numeric_delta_parsed():
    gs = S.default_game_state()
    S.apply_parameter_changes(gs, {"political": {"party_unity": "5"}})
    assert gs["parameters"]["political"]["party_unity"] == 75


def test_advance_turn_normal():
    gs = S.default_game_state()
    S.advance_turn(gs)
    assert gs["turn"] == 2 and gs["month"] == 5 and gs["year"] == 2026


def test_advance_turn_year_rollover():
    gs = S.default_game_state()
    gs["month"] = 12
    S.advance_turn(gs)
    assert gs["month"] == 1 and gs["year"] == 2027


def test_apply_changes_handles_none():
    gs = S.default_game_state()
    # 例外を出さずに済むこと
    S.apply_parameter_changes(gs, None)
    assert gs["parameters"]["political"]["cabinet_approval"] == 45


def test_default_state_has_new_fields():
    gs = S.default_game_state()
    assert gs["summary"] == ""
    assert gs["game_over"] is None
    assert set(gs["agent_memory"]) == {
        "chief_cabinet_secretary",
        "opposition_party",
        "zaikai",
        "industry",
        "public_opinion",
    }


def test_default_state_has_faction_relations():
    gs = S.default_game_state()
    rel = gs["faction_relations"]
    from japansim.personas import PERSONAS
    keys = {p.key for p in PERSONAS}
    assert set(rel.keys()) == keys
    for src_key, targets in rel.items():
        assert src_key not in targets          # 自己評価なし
        assert set(targets.keys()) == keys - {src_key}
        assert all(v == 50 for v in targets.values())  # 初期値50


def test_faction_relations_delta_capped():
    gs = S.default_game_state()
    S.apply_faction_relations_changes(gs, {"chief_cabinet_secretary": {"opposition_party": 100}})
    # 50 + 10（上限）= 60
    assert gs["faction_relations"]["chief_cabinet_secretary"]["opposition_party"] == 60


def test_faction_relations_clamped_to_zero():
    gs = S.default_game_state()
    gs["faction_relations"]["opposition_party"]["zaikai"] = 5
    S.apply_faction_relations_changes(gs, {"opposition_party": {"zaikai": -100}})
    # 5 - 10 → clamp(0) = 0
    assert gs["faction_relations"]["opposition_party"]["zaikai"] == 0


def test_faction_relations_self_key_ignored():
    gs = S.default_game_state()
    S.apply_faction_relations_changes(gs, {"chief_cabinet_secretary": {"chief_cabinet_secretary": 10}})
    # 自己評価キーは存在しないので無視
    assert "chief_cabinet_secretary" not in gs["faction_relations"]["chief_cabinet_secretary"]


def test_game_over_none_at_start():
    assert S.check_game_over(S.default_game_state()) is None


def test_game_over_resignation_on_zero_approval():
    gs = S.default_game_state()
    gs["parameters"]["political"]["cabinet_approval"] = 0
    result = S.check_game_over(gs)
    assert result is not None and result["type"] == "resignation"


def test_game_over_war_on_max_tension():
    gs = S.default_game_state()
    gs["parameters"]["security"]["regional_tension"] = 100
    result = S.check_game_over(gs)
    assert result is not None and result["type"] == "war"
