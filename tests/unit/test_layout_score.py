"""조합 평가·고르기 (recommender/layout_score.py): 계산할 수 있는 지표만 점수로, 같은 구조는 하나만."""
import pytest

from recommender.layout_score import pick, score, signature, triangle, weights

GOOD = {"fridge": (0, 0), "sink": (1800, 0), "cooktop": (1800, 1500)}


def test_weights_follow_rules_file():
    assert weights() == {"flow": 35, "counter": 20, "storage": 20, "keep": 15, "design": 10}


def test_triangle_needs_all_three():
    assert triangle({"fridge": (0, 0), "sink": (1000, 0)}) is None
    t = triangle(GOOD)
    assert t["legs_mm"] == [1800, 1500, 2343] and t["total_mm"] == 5643


def test_unknown_items_are_not_scored():
    s = score({"points": GOOD, "prep_mm": 2400, "storage_l": 500, "fill_rate": 1.0, "front_ok": True}, {"storage_l": 500})
    assert s["parts"]["keep"] is None  # 설비 위치를 모르면 구조 유지 점수를 만들지 않는다
    assert "keep" not in s["computed"]
    assert s["parts"]["flow"] == 35 and s["parts"]["counter"] == 20 and s["parts"]["storage"] == 20 and s["parts"]["design"] == 10
    assert s["total"] == 100.0  # 계산한 항목 만점(85) 기준으로 환산
    s2 = score({"points": {"sink": (0, 0)}, "prep_mm": 1200, "storage_l": 250, "fill_rate": 0.5, "front_ok": False}, {"storage_l": 500})
    assert s2["parts"]["flow"] is None and s2["parts"]["counter"] == 10 and s2["parts"]["storage"] == 10
    assert s2["total"] == pytest.approx(100 * (10 + 10 + 3.5) / 50, abs=0.1)


def cand(cid, layout, wall, roles, side, total, storage, counter, mods, island=False, blocking=()):
    return {"id": cid, "layout": layout, "walls": [{"wall_id": wall, "roles": roles, "tall_side": side}], "island": island,
            "modules": mods, "blocking": list(blocking),
            "score": {"total": total, "parts": {"storage": storage, "counter": counter}}}


def test_pick_gives_distinct_structures_and_skips_blocked():
    cs = [cand("a", "straight", "w1", ["tall", "sink"], "l", 90, 10, 15, 12),
          cand("a2", "straight", "w1", ["sink", "tall"], "l", 89, 20, 20, 12),  # a와 같은 구조 (색만 다른 셈)
          cand("b", "straight", "w1", ["tall", "sink"], "r", 80, 18, 10, 12),
          cand("c", "l", "w2", ["tall"], "l", 70, 5, 20, 9),
          cand("x", "island", "w3", ["tall"], "l", 99, 20, 20, 5, blocking=["통로 모자람"])]
    got = pick(cs)
    ids = [c["id"] for c in got]
    assert "x" not in ids  # 막힌 후보는 점수가 높아도 뺀다
    assert len({signature(c) for c in got}) == len(got)
    assert ids[0] == "a" and got[0]["type"] == "balanced"
    assert len(got) == 3  # 서로 다른 구조가 셋뿐이면 셋만


def test_pick_returns_what_exists():
    assert pick([]) == []
    assert len(pick([cand("a", "straight", "w1", ["tall"], "l", 50, 1, 1, 3)])) == 1
