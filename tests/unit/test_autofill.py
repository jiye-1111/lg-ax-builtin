"""벽면 자동 채움 (recommender/autofill.py): 일자형 한 벽을 키큰장 블록 + 하부 줄 + 상부 줄 + 마감재로 채운다.

docs/builtin-layout/RULES.md의 규칙과 맞아야 한다. 단위 mm, 정면도 좌표 s는 그 벽 왼쪽 안쪽 모서리가 0.
"""
import copy

import pytest

from recommender.assembly import RULES, finishes, rule
from recommender.autofill import fill_wall

FRIDGE = {"key": "fridge1", "preset": "bay_fridge", "kind": "fridge", "w": 958, "h": 2300, "d": 720, "sku": "G646GBB031"}
SINK = {"key": "sink", "preset": "sink_800", "kind": "sink", "w": 800, "h": 910, "d": 600}
DW = {"key": "dw", "preset": "bay_dishwasher", "kind": "dishwasher", "w": 600, "h": 910, "d": 600}
COOK = {"key": "cook", "preset": "bay_cooktop", "kind": "cooktop_base", "w": 800, "h": 910, "d": 600}


def ctx(length=4200, **kw):
    c = {"length_mm": length, "openings": [], "obstacles": [], "ends": {"l": "wall", "r": "wall"},
         "ceiling": {"mm": 2400, "ok": True}, "tall": [dict(FRIDGE)],
         "base": {"sink": dict(SINK), "dishwasher": dict(DW), "cooktop": dict(COOK)}, "tall_side": "l"}
    c.update(kw)
    return c


def row(plan, tier="base"):
    return sorted((m for m in plan["modules"] if m["tier"] == tier), key=lambda m: m["s0"])


def by_role(plan, role):
    return [m for m in plan["modules"] if m["role"] == role]


def test_rules_are_design_defaults_with_basis():
    assert RULES["schema_version"] == 1
    for k, v in RULES["design_defaults"].items():
        assert isinstance(v["value"], (int, float)) and v["basis"], k
    assert rule("prep_min_w") == 600


def test_straight_wall_is_filled_without_gaps():
    p = fill_wall(ctx())
    assert p["ok"], p["issues"]
    base = row(p)
    # 왼쪽 옆 벽에 붙는 냉장고장은 틈막이판 다음에
    assert base[0]["role"] == "filler" and base[0]["w"] == rule("side_wall_filler_w")
    assert base[1]["role"] == "tall" and base[1]["key"] == "fridge1"
    # 하부 줄은 빈틈 없이 이어지고 벽 오른쪽 끝(틈막이판 포함)까지 간다
    for a, b in zip(base, base[1:]):
        assert b["s0"] == pytest.approx(a["s0"] + a["w"], abs=0.5), (a, b)
    assert base[-1]["s0"] + base[-1]["w"] == pytest.approx(4200, abs=0.5)
    assert base[-1]["role"] == "filler"


def test_functional_zones_follow_rules():
    p = fill_wall(ctx())
    base = row(p)
    keys = [m["key"] for m in base]
    i_sink, i_dw, i_cook = keys.index("sink"), keys.index("dw"), keys.index("cook")
    assert abs(i_dw - i_sink) == 1  # 식기세척기는 싱크 바로 옆
    lo, hi = sorted((base[i_dw], base[i_cook]), key=lambda m: m["s0"])
    prep = hi["s0"] - (lo["s0"] + lo["w"])
    assert prep >= rule("prep_min_w")  # 싱크(세척존)와 조리기기 사이 손질 작업대
    for m in base:
        if m["role"] == "storage":
            assert rule("storage_min_w") <= m["w"] <= rule("storage_max_w")
            assert m["var"] is True


def test_tall_side_right_mirrors_block():
    p = fill_wall(ctx(tall_side="r"))
    base = row(p)
    assert base[-2]["key"] == "fridge1" and base[-1]["role"] == "filler"


def test_door_splits_wall_and_is_never_blocked():
    door = {"id": "d1", "type": "door", "s0": 900, "s1": 1800, "y0": 0, "y1": 2100}
    p = fill_wall(ctx(length=6000, openings=[door]))
    assert p["ok"], p["issues"]
    for m in p["modules"]:
        assert m["s0"] + m["w"] <= 900 + 0.5 or m["s0"] >= 1800 - 0.5, m
    assert p["span"][0] >= 1800  # 더 긴 쪽 (1800~6000) 하나를 쓴다
    assert p["ends"]["l"] == "open"  # 문 옆 끝은 옆 벽이 아니다 → 틈막이판 대신 측면 마감
    first = row(p)[0]
    assert first["role"] == "tall" and first.get("end_l") is True


def test_window_keeps_base_but_no_uppers_or_tall():
    win = {"id": "w1", "type": "window", "s0": 2600, "s1": 3600, "y0": 1000, "y1": 2200}
    p = fill_wall(ctx(openings=[win]))
    assert p["ok"], p["issues"]
    under = [m for m in row(p) if min(m["s0"] + m["w"], 3600) - max(m["s0"], 2600) > 0.5]
    assert under and all(m["role"] != "tall" for m in under)
    for m in row(p, "wall"):
        assert m["s0"] + m["w"] <= 2600 + 0.5 or m["s0"] >= 3600 - 0.5, m


def test_low_window_blocks_base_too():
    win = {"id": "w1", "type": "window", "s0": 2600, "s1": 3200, "y0": 800, "y1": 2000}
    p = fill_wall(ctx(length=5200, openings=[win]))
    for m in row(p):
        assert m["s0"] + m["w"] <= 2600 + 0.5 or m["s0"] >= 3200 - 0.5, m


def test_uppers_reach_ceiling_and_hood_over_cooktop():
    p = fill_wall(ctx())
    ups = row(p, "wall")
    assert ups
    hood = by_role(p, "hood")
    cook = next(m for m in p["modules"] if m["key"] == "cook")
    assert len(hood) == 1
    assert hood[0]["s0"] + hood[0]["w"] / 2 == pytest.approx(cook["s0"] + cook["w"] / 2, abs=1)
    for m in ups:
        if m["role"] == "upper":
            assert m["fill"] is True
            assert m["h"] == min(rule("upper_h_max"), 2400 - rule("upper_base_mm"))
    # 위 줄도 키큰장 위로는 가지 않는다
    tall = by_role(p, "tall")[0]
    for m in ups:
        assert m["s0"] >= tall["s0"] + tall["w"] - 0.5


def test_fillers_line_up_with_fronts_and_uppers_carry_their_own():
    p = fill_wall(ctx(length=5600))  # 조리기기 뒤에 수납장이 남는 길이 (끝이 상부장)
    base = row(p)
    assert base[0]["d"] == base[1]["d"]  # 냉장고장 옆 틈막이판은 냉장고장 앞면까지
    assert base[-1]["d"] == base[-2]["d"]
    ups = row(p, "wall")
    assert not [m for m in ups if m["role"] == "filler"]  # 벽에 거는 줄은 따로 세운 틈막이판을 두지 않는다
    last = ups[-1]
    assert last.get("filler_r") == rule("side_wall_filler_w")
    assert last["s0"] + last["w"] == pytest.approx(base[-1]["s0"] + base[-1]["w"], abs=0.5)  # 벽 끝까지
    assert any(f.get("side") == "r" and f["tier"] == "wall" for f in p["finishes"]["fillers"])


def test_corner_end_starts_after_neighbour_run_without_filler_or_panel():
    # ㄱ자의 조리 벽: 왼쪽 코너 625 mm는 옆 벽 장 자리. 코너 쪽엔 틈막이판·측면 마감 없이 첫 작업대부터
    c = ctx(length=3000, tall=[], base={"cooktop": dict(COOK)}, ends={"l": "corner", "r": "wall"}, corner_mm={"l": 625},
            obstacles=[{"s0": 0, "s1": 625, "y0": 0, "y1": 4000}], lead=True, tall_side="l")
    p = fill_wall(c)
    assert p["ok"], p["issues"]
    base = row(p)
    assert p["ends"]["l"] == "corner"
    assert base[0]["s0"] == 625 and base[0]["role"] == "storage" and not base[0].get("end_l")
    assert base[0]["w"] == rule("landing_w")
    assert base[1]["key"] == "cook"
    assert base[-1]["role"] == "filler"


def test_wall_with_only_sink():
    p = fill_wall(ctx(length=3000, tall=[], base={"sink": dict(SINK), "dishwasher": dict(DW)}, lead=True))
    assert p["ok"] and [m["key"] for m in row(p) if m["role"] in ("sink", "dishwasher")] == ["sink", "dw"]


def test_unknown_ceiling_is_provisional():
    p = fill_wall(ctx(ceiling={"mm": 2350, "ok": False}))
    assert p["ok"]
    assert p["ceiling"]["state"] == "need_ceiling"
    assert any(i["code"] == "ceiling_unknown" for i in p["issues"])
    for m in row(p, "wall"):
        if m["role"] == "upper":
            assert m["h"] == 600  # 천장을 모르면 프리셋 높이 그대로 (키우지 않는다)


def test_doors_follow_width():
    p = fill_wall(ctx(length=5600))
    for m in p["modules"]:
        if m["role"] in ("storage", "upper"):
            assert m["doors"] == (1 if m["w"] <= rule("door_max_w") else 2), m


def test_countertop_and_plinth_are_continuous_and_split_at_tall():
    p = fill_wall(ctx(length=5600))
    f = p["finishes"]
    tall = by_role(p, "tall")[0]
    counters = f["countertops"]
    assert len(counters) == 1
    c = counters[0]
    base_ctr = [m for m in row(p) if m["role"] in ("storage", "sink", "dishwasher", "cooktop")]
    assert c["s0"] == pytest.approx(min(m["s0"] for m in base_ctr), abs=0.5)
    assert c["s1"] == pytest.approx(max(m["s0"] + m["w"] for m in base_ctr), abs=0.5)
    assert c["s0"] >= tall["s0"] + tall["w"] - 0.5  # 키큰장 위로 상판이 지나가지 않는다
    assert c["thk"] == rule("counter_thk") and c["overhang"] == rule("counter_overhang")
    # 상판 한 장 길이를 넘으면 장 경계에서 잇는다 (하나의 부재로 보지 않는다)
    if c["s1"] - c["s0"] > rule("counter_slab_max"):
        assert c["joints"]
        edges = {round(m["s0"]) for m in base_ctr}
        assert all(round(j) in edges for j in c["joints"])
    cut = [x for x in c["cutouts"] if x["for"] == "cook"]
    assert cut and cut[0]["state"] == "check"  # 공식 타공 치수를 모르면 확인 필요
    plinths = f["plinths"]
    assert plinths and all(pl["s0"] >= tall["s0"] + tall["w"] - 0.5 for pl in plinths)
    assert sum(pl["s1"] - pl["s0"] for pl in plinths) == pytest.approx(c["s1"] - c["s0"], abs=1)


def test_known_cutout_is_used():
    cook = {**COOK, "cutout_mm": {"w": 560, "d": 480}}
    p = fill_wall(ctx(base={"sink": dict(SINK), "dishwasher": dict(DW), "cooktop": cook}))
    cut = next(x for x in p["finishes"]["countertops"][0]["cutouts"] if x["for"] == "cook")
    assert cut["state"] == "ok" and cut["w"] == 560


def test_fill_rate_counts_only_target_span():
    door = {"id": "d1", "type": "door", "s0": 0, "s1": 900, "y0": 0, "y1": 2100}
    p = fill_wall(ctx(length=5100, openings=[door]))
    fr = p["fill_rate"]
    assert fr["target_mm"] == pytest.approx(5100 - 900, abs=1)
    assert 0.95 <= fr["base"] <= 1.0


def test_same_input_same_output():
    a, b = fill_wall(ctx()), fill_wall(ctx())
    assert a == b


def test_auto_side_picks_a_valid_side():
    p = fill_wall(ctx(tall_side=None))
    assert p["ok"] and p["tall_side"] in ("l", "r")


def test_swap_bigger_fridge_readjusts_neighbours_only():
    before = fill_wall(ctx(length=5600))
    big = {**FRIDGE, "w": 1018, "sku": "BIG"}
    after = fill_wall(ctx(length=5600, tall=[big]))
    assert after["ok"]
    order_b = [m["key"] for m in row(before) if m["role"] not in ("storage", "filler")]
    order_a = [m["key"] for m in row(after) if m["role"] not in ("storage", "filler")]
    assert order_a == order_b  # 조합(순서)은 그대로
    fa = next(m for m in after["modules"] if m["key"] == "fridge1")
    assert fa["w"] == 1018  # 가전 장은 새 규격 그대로 (줄이지 않는다)
    base = row(after)
    for a, b in zip(base, base[1:]):
        assert b["s0"] == pytest.approx(a["s0"] + a["w"], abs=0.5)


def test_not_enough_room_is_reported_not_forced():
    p = fill_wall(ctx(length=2200))
    assert p["ok"] is False
    assert any(i["code"] == "no_room" for i in p["issues"])
    assert p["modules"] == []


def test_obstacle_on_wall_is_avoided():
    obs = {"s0": 4000, "s1": 4600, "y0": 0, "y1": 800}
    p = fill_wall(ctx(length=4600, obstacles=[obs]))
    for m in row(p):
        assert m["s0"] + m["w"] <= 4000 + 0.5, m


def test_finishes_from_existing_modules():
    mods = [{"key": "a", "tier": "base", "role": "storage", "kind": "base", "s0": 0, "w": 600, "d": 600, "counter": True},
            {"key": "b", "tier": "base", "role": "storage", "kind": "base", "s0": 600, "w": 600, "d": 600, "counter": True},
            {"key": "t", "tier": "base", "role": "tall", "kind": "tall", "s0": 1200, "w": 600, "d": 600, "counter": False},
            {"key": "c", "tier": "base", "role": "storage", "kind": "base", "s0": 1800, "w": 600, "d": 600, "counter": True}]
    f = finishes(copy.deepcopy(mods), {})
    assert [(c["s0"], c["s1"]) for c in f["countertops"]] == [(0, 1200), (1800, 2400)]
