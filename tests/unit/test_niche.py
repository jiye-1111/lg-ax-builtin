"""냉장고 자리 검사: 놓인 냉장고와 옆 장·위 수납장·벽 사이 (recommender/niche.py).

공식 값(install_rules.json schema 2)이 있는 모델만 판정한다. 없으면 확인 필요.
"""
import json
from pathlib import Path

from recommender import niche

RULES = json.loads((Path(__file__).resolve().parents[2] / "data" / "catalog" / "install_rules.json").read_text(encoding="utf-8"))["rules"]
G646 = next(r for r in RULES if r["id"] == "bay-g646gbb341-solo")


def fridge(s0=1000.0, w=914, h=1860, front=714):
    return {"s0": s0, "s1": s0 + w, "w": w, "h": h, "front_mm": front}


def by(items):
    return {i["code"]: i for i in items}


def test_official_side_and_top_gaps_come_from_the_rule_not_made_up():
    assert niche.top_need(G646) == 9                 # 1,869 − 1,860
    assert niche.side_need(G646) == 2.5             # (919 − 914) / 2, 본체 기준
    assert niche.top_need(None) is None and niche.side_need(None) is None


def test_tight_neighbours_and_low_storage_are_not_installable():
    f = fridge()
    r = niche.check(G646, f, left={"gap_mm": 1, "kind": "cab", "label": "팬트리", "front_diff": -100},
                    right={"gap_mm": 10, "kind": "cab", "label": "유리장", "front_diff": -100},
                    above={"gap_mm": 5, "label": "냉장고 위 수납장"})
    it = by(r["items"])
    assert it["side_l"]["verdict"] == "no_fit" and it["side_r"]["verdict"] == "fit"
    assert it["top"]["verdict"] == "no_fit" and it["top"]["need_mm"] == 9
    assert r["verdict"] == "no_fit"


def test_a_wall_beside_the_hinge_needs_the_official_door_clearance():
    f = fridge()
    r = niche.check(G646, f, left={"gap_mm": 50, "kind": "wall", "label": "벽", "front_diff": None},
                    right={"gap_mm": 200, "kind": "wall", "label": "벽", "front_diff": None}, above=None)
    it = by(r["items"])
    assert it["door_l"]["verdict"] == "no_fit" and it["door_l"]["need_mm"] == 135
    assert it["door_r"]["verdict"] == "fit"
    assert it["top"]["verdict"] == "fit"


def test_a_cabinet_set_back_from_the_door_does_not_block_it():
    r = niche.check(G646, fridge(), left={"gap_mm": 3, "kind": "cab", "label": "팬트리", "front_diff": -110}, right=None, above=None)
    assert by(r["items"])["door_l"]["verdict"] == "fit"


def test_without_an_official_rule_everything_is_check_needed_but_numbers_are_kept():
    r = niche.check(None, fridge(), left={"gap_mm": 3, "kind": "cab", "label": "팬트리", "front_diff": 0}, right=None,
                    above={"gap_mm": 40, "label": "냉장고 위 수납장"})
    it = by(r["items"])
    assert it["side_l"]["verdict"] == "unknown" and it["side_l"]["have_mm"] == 3
    assert it["top"]["verdict"] == "unknown" and it["top"]["have_mm"] == 40
    assert r["verdict"] == "unknown"


def test_over_fridge_storage_sits_above_the_official_gap_and_refuses_a_tiny_space():
    f = fridge(s0=1000)
    slot = niche.over_slot(G646, f, ceiling_mm=2400)
    assert slot["ok"] and slot["base_mm"] == 1869 and slot["h_mm"] == 2400 - 1869
    assert slot["w_mm"] == 919 and abs((slot["s_mm"] + slot["w_mm"] / 2) - (1000 + 914 / 2)) < 0.6
    low = niche.over_slot(G646, f, ceiling_mm=2050)
    assert not low["ok"] and "수납장" in low["reason"]
    # 공식 값이 없는 모델은 임시로 띄우고 확인 필요로 남긴다 (0으로 붙이지 않는다)
    unk = niche.over_slot(None, f, ceiling_mm=2400)
    assert unk["ok"] and unk["base_mm"] > f["h"] and unk["check"]
    # 천장 높이를 모르면 기본 높이로 두고 천장 확인을 기다린다
    no_ceil = niche.over_slot(G646, f, ceiling_mm=None)
    assert no_ceil["ok"] and no_ceil["h_mm"] == niche.DEFAULT_H


def test_particles_follow_final_consonant():
    from recommender.niche import _j
    assert _j("선반형 팬트리", "과와") == "선반형 팬트리와"
    assert _j("냉장고 위 수납장", "을를") == "냉장고 위 수납장을"
    assert _j("옆 벽", "과와") == "옆 벽과"
