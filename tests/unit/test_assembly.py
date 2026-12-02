"""빌트인 주방 설계 데이터 (recommender/assembly.py): WallRun·모듈·슬롯·마감재 구조와 파라메트릭 모듈 규칙."""
import pytest

from recommender.assembly import (RULES, SCHEMA_VERSION, doors_for, finishes, migrate, module_params, new_assembly, rule,
                                  split_width, wall_run)


def test_every_rule_value_has_a_basis():
    assert RULES["schema_version"] == 1
    for k, v in RULES["design_defaults"].items():
        assert isinstance(v["value"], (int, float)) and v["basis"], k


@pytest.mark.parametrize("G,want", [(600, [600]), (900, [900]), (1200, [600, 600]), (1142, [571, 571]), (2000, [666, 666, 668])])
def test_split_width_keeps_modules_in_range(G, want):
    ws = split_width(G)
    assert ws == want and sum(ws) == pytest.approx(G)
    assert all(rule("storage_min_w") <= w <= rule("storage_max_w") for w in ws)


def test_split_width_refuses_too_narrow():
    assert split_width(250) == []


def test_doors_follow_width():
    assert doors_for(450) == 1 and doors_for(600) == 1 and doors_for(601) == 2
    assert module_params("storage", 800) == {"doors": 2}
    assert module_params("tall", 958) == {}  # 가전 장은 손대지 않는다


def test_finishes_split_at_tall_and_gaps():
    mods = [{"key": "a", "tier": "base", "role": "storage", "s0": 0, "w": 600, "d": 600, "counter": True},
            {"key": "b", "tier": "base", "role": "dishwasher", "s0": 600, "w": 600, "d": 600, "counter": True},
            {"key": "t", "tier": "base", "role": "tall", "s0": 1200, "w": 600, "d": 600, "counter": False},
            {"key": "c", "tier": "base", "role": "storage", "s0": 1800, "w": 600, "d": 600, "counter": True},
            {"key": "d", "tier": "base", "role": "storage", "s0": 2500, "w": 600, "d": 600, "counter": True}]
    f = finishes(mods)
    assert [(c["s0"], c["s1"]) for c in f["countertops"]] == [(0, 1200), (1800, 2400), (2500, 3100)]
    assert f["countertops"][0]["depth"] == 600 + rule("counter_overhang")
    # 식기세척기 앞 걸레받이는 제품 쪽 구간으로 따로 (확인 필요)
    pl = [(p["s0"], p["s1"], p["appliance"]) for p in f["plinths"]]
    assert pl[:2] == [(0, 600, False), (600, 1200, True)]


def test_wall_run_maps_modules_slots_and_finishes():
    plan = {"tall_side": "l", "span": [0, 3000], "ends": {"l": "wall", "r": "wall"}, "ceiling": {"state": "ok", "mm": 2400},
            "fill_rate": {"base": 1.0}, "issues": [],
            "modules": [{"key": "f", "tier": "base", "role": "tall", "kind": "fridge", "preset": "bay_fridge", "s0": 0, "w": 958,
                         "h": 2300, "d": 720, "sku": "X", "fill": True},
                        {"key": "s1", "tier": "base", "role": "storage", "kind": "base", "preset": "base_door", "s0": 958, "w": 600,
                         "h": 910, "d": 600, "var": True, "doors": 1, "counter": True}]}
    wr = wall_run("run1", "w3", plan, {"f": "pl9"})
    assert wr["cabinets"][0]["placement_id"] == "pl9" and wr["cabinets"][1]["variable"] is True
    assert wr["cabinets"][1]["min_w"] == rule("storage_min_w")
    assert [s["slot_id"] for s in wr["slots"]] == ["slot_f"] and wr["slots"][0]["sku"] == "X"
    assert wr["finishes"]["countertops"][0]["s0"] == 958


def test_new_and_migrated_assembly_have_schema_version():
    a = new_assembly("asm1")
    assert a["schema_version"] == SCHEMA_VERSION and a["runs"] == []
    assert migrate(None) is None
    old = migrate({"assembly_id": "x", "runs": []})
    assert old["schema_version"] == SCHEMA_VERSION and old["locks"] == []
    with pytest.raises(ValueError):
        migrate({"schema_version": SCHEMA_VERSION + 1})
