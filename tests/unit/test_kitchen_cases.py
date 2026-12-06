"""하우니로 주방 만들기: 비교 케이스·가격·순위·동선 (docs/specs/hauni-kitchen.md) — 테스트 먼저."""
import math

import pytest
from recommender.kitchen_cases import (DISCOUNT_FIELDS, case_id, make_cases, price_summary, rank_cases, walk_flow)


# ---- 케이스 만들기 ----
def test_two_by_two_makes_four_distinct_cases():
    cases = make_cases({"refrigerator": ["A", "B"], "cooktop": ["X", "Y"]})
    keys = sorted(tuple((i["slot"], i["sku"]) for i in c["items"]) for c in cases)
    assert keys == [
        (("cooktop", "X"), ("refrigerator", "A")), (("cooktop", "X"), ("refrigerator", "B")),
        (("cooktop", "Y"), ("refrigerator", "A")), (("cooktop", "Y"), ("refrigerator", "B")),
    ]
    assert len({c["case_id"] for c in cases}) == 4


def test_same_slot_candidates_never_share_a_kitchen_unless_two_units():
    cases = make_cases({"refrigerator": ["A", "B"]})
    assert all(len(c["items"]) == 1 for c in cases)
    two = make_cases({"refrigerator": ["A"]}, qty={"refrigerator": 2})
    assert two[0]["items"] == [{"slot": "refrigerator", "sku": "A", "qty": 2, "options": {}}]


def test_case_id_is_stable_and_order_free():
    a = case_id([{"slot": "cooktop", "sku": "X", "qty": 1, "options": {}}, {"slot": "refrigerator", "sku": "A", "qty": 1, "options": {}}])
    b = case_id([{"slot": "refrigerator", "sku": "A", "qty": 1, "options": {}}, {"slot": "cooktop", "sku": "X", "qty": 1, "options": {}}])
    assert a == b and a.startswith("k_")
    c = case_id([{"slot": "refrigerator", "sku": "A", "qty": 2, "options": {}}])
    assert c != case_id([{"slot": "refrigerator", "sku": "A", "qty": 1, "options": {}}])


def test_empty_slot_is_skipped():
    cases = make_cases({"refrigerator": ["A"], "dishwasher": []})
    assert [i["slot"] for i in cases[0]["items"]] == ["refrigerator"]


# ---- 가격 ----
PRICES = {"A": {"price_krw": 4_150_000, "price_checked_at": "2026-11-19", "source_url": "https://www.lge.co.kr/a"},
          "X": {"price_krw": None, "price_checked_at": None, "source_url": "https://www.lge.co.kr/x"},
          "Y": {"price_krw": 900_000, "price_checked_at": "2026-11-19", "source_url": "https://www.lge.co.kr/y"}}


def items(*pairs, qty=1):
    return [{"slot": s, "sku": k, "qty": qty, "options": {}} for s, k in pairs]


def test_missing_price_makes_partial_subtotal_not_total():
    s = price_summary(items(("refrigerator", "A"), ("cooktop", "X")), PRICES, [], owned=[], today="2026-12-01")
    assert s["subtotal_krw"] == 4_150_000
    assert s["complete"] is False
    assert s["label"] == "확인된 금액 소계"
    x = next(r for r in s["rows"] if r["sku"] == "X")
    assert x["price_krw"] is None and x["status"] == "확인 필요"


def test_owned_appliance_is_not_added():
    s = price_summary(items(("refrigerator", "A"), ("cooktop", "Y")), PRICES, [], owned=["A"], today="2026-12-01")
    assert s["subtotal_krw"] == 900_000 and s["complete"] is True and s["label"] == "합계"
    assert next(r for r in s["rows"] if r["sku"] == "A")["owned"] is True


def test_only_verified_active_discount_is_applied():
    ok = {"sku": "Y", "channel": "LGE.COM", "start": "2026-11-01", "end": "2026-12-31", "stackable": False,
          "condition": "카드 무관", "amount_krw": 100_000, "source_url": "https://www.lge.co.kr/y", "checked_at": "2026-11-30", "verified": True}
    unverified = {**ok, "amount_krw": 300_000, "verified": False}
    expired = {**ok, "amount_krw": 50_000, "end": "2026-11-15"}
    missing = {k: v for k, v in ok.items() if k != "channel"}
    s = price_summary(items(("cooktop", "Y")), PRICES, [ok, unverified, expired, missing], owned=[], today="2026-12-01")
    row = s["rows"][0]
    assert row["discount_krw"] == 100_000
    assert s["subtotal_krw"] == 800_000
    assert len(row["discounts_unconfirmed"]) == 3  # 미확인·지난·항목 빠진 할인은 계산에서 빼고 따로 보여 준다
    assert set(DISCOUNT_FIELDS) <= set(row["discounts"][0])


def test_non_stackable_discounts_take_the_bigger_one():
    base = {"sku": "Y", "channel": "LGE.COM", "start": "2026-11-01", "end": "2026-12-31", "condition": "-",
            "source_url": "u", "checked_at": "2026-11-30", "verified": True}
    s = price_summary(items(("cooktop", "Y")), PRICES,
                      [{**base, "amount_krw": 100_000, "stackable": False}, {**base, "amount_krw": 150_000, "stackable": False}],
                      owned=[], today="2026-12-01")
    assert s["rows"][0]["discount_krw"] == 150_000


def test_qty_multiplies_price():
    s = price_summary(items(("refrigerator", "A"), qty=2), PRICES, [], owned=[], today="2026-12-01")
    assert s["subtotal_krw"] == 8_300_000


def test_one_owned_and_one_new_same_model_charges_only_new_unit():
    s = price_summary(items(("refrigerator", "A"), qty=2), PRICES, [], owned=["A"], today="2026-12-01")
    assert s["subtotal_krw"] == 4_150_000
    assert s["rows"][0]["owned_qty"] == s["rows"][0]["purchase_qty"] == 1
    assert s["rows"][0]["owned"] is False  # mixed row still has a purchase


def test_explicit_purchase_overrides_legacy_owned_sku():
    row = {**items(("refrigerator", "A"))[0], "owned_ids": []}
    s = price_summary([row], PRICES, [], owned=["A"], today="2026-12-01")
    assert s["subtotal_krw"] == 4_150_000


def test_owned_without_market_price_needs_no_purchase_price():
    row = {**items(("cooktop", "X"))[0], "owned_ids": ["own1"]}
    s = price_summary([row], PRICES, [], owned=[], today="2026-12-01")
    assert s["complete"] is True and s["subtotal_krw"] == 0
    assert s["rows"][0]["line_krw"] == 0


def test_case_identity_includes_reuse_selection():
    new = {**items(("refrigerator", "A"))[0], "owned_ids": []}
    reused = {**new, "owned_ids": ["own1"]}
    assert case_id([new]) != case_id([reused])


# ---- 순위: 배치 가능 → 동선 → 색상 (가중 평균 아님) ----
def case(cid, tier, path=None, door_block=False, colour=None):
    return {"case_id": cid, "check": {"tier": tier}, "flow": None if path is None else {"length_m": path, "door_blocks": door_block, "reachable": True},
            "colour": {"score": colour}}


def test_unplaceable_never_beats_placeable_even_with_better_flow_and_colour():
    out = rank_cases([case("bad", "blocked", path=2.0, colour=1.0), case("ok", "ok", path=9.0, colour=0.0)])
    assert [c["case_id"] for c in out["top"]] == ["ok"]
    assert [c["case_id"] for c in out["blocked"]] == ["bad"]


def test_needs_check_is_kept_apart_from_passed():
    out = rank_cases([case("chk", "needs_check", path=2.0), case("ok", "ok", path=6.0)])
    assert [c["case_id"] for c in out["top"]] == ["ok"]
    assert [c["case_id"] for c in out["needs_check"]] == ["chk"]


def test_better_flow_comes_first_then_colour_only_when_flow_similar():
    out = rank_cases([case("a", "ok", path=5.0, colour=1.0), case("b", "ok", path=3.0, colour=0.0), case("c", "ok", path=3.1, colour=0.8)])
    assert [c["case_id"] for c in out["ranked"]] == ["c", "b", "a"]  # b·c는 동선이 비슷 → 색이 가른다. a는 색이 좋아도 동선이 길다


def test_door_blocking_flow_ranks_lower():
    out = rank_cases([case("blocks", "ok", path=3.0, door_block=True), case("clear", "ok", path=4.0)])
    assert out["ranked"][0]["case_id"] == "clear"


def test_missing_colour_data_is_a_tie():
    out = rank_cases([case("b", "ok", path=3.0), case("a", "ok", path=3.0)])
    assert [c["case_id"] for c in out["ranked"]] == ["a", "b"]  # 동점이면 id 순 (같은 결과가 늘 같은 순서)


def test_all_blocked_has_no_top():
    out = rank_cases([case("x", "blocked"), case("y", "blocked")])
    assert out["top"] == [] and len(out["blocked"]) == 2


# ---- 동선: 벽·아일랜드를 가로지르지 않고 실제로 걸어가는 길 ----
ROOM = [(0.0, 0.0), (6.0, 0.0), (6.0, 4.0), (0.0, 4.0)]


def box(i, x, y, w, d, yaw=math.pi / 2):
    return {"id": i, "xz": [x, y], "yaw": yaw, "w": w, "d": d, "y0": 0.0, "y1": 0.9}


def test_walk_goes_around_island_not_through_it():
    island = box("isl", 3.0, 2.0, 2.4, 1.0)
    f = walk_flow(ROOM, [island], [(1.0, 2.0), (5.0, 2.0)], door_zones=[])
    assert f["reachable"] is True
    assert f["length_m"] > 4.2  # 직선 4 m가 아니라 돌아간다
    assert f["narrowest_m"] is not None and f["narrowest_m"] >= 0.9


def test_walk_unreachable_when_blocked():
    wall = box("w", 3.0, 2.0, 4.0, 0.2, yaw=0.0)  # 방을 가로지르는 칸막이 (yaw 0 → 폭 축이 y)
    f = walk_flow(ROOM, [wall], [(1.0, 2.0), (5.0, 2.0)], door_zones=[])
    assert f["reachable"] is False


def test_open_door_blocking_passage_is_reported():
    # 좁은 통로(0.8 m)에서 냉장고 문을 열면 길이 막힌다
    a = box("a", 3.0, 0.5, 6.0, 1.0)
    b = box("b", 3.0, 3.1, 6.0, 1.8)
    door = box("fridge-door", 2.0, 1.4, 0.9, 0.8)
    f = walk_flow(ROOM, [a, b], [(0.3, 1.4), (5.7, 1.4)], door_zones=[door])
    assert f["reachable"] is True and f["door_blocks"] is True
    assert "문" in f["note"]


def test_sheet_coupon_applies_without_end_date_only_on_same_sale_price():
    """할인 시트의 쿠폰: 종료일이 '상시'여도 계산에 넣고, 시트 판매가가 우리 판매가와 다르면 확인 필요로 뺀다."""
    base = {"sku": "Y", "channel": "LGE.COM", "start": "2026-12-02", "end": "상시", "stackable": False, "condition": "LGE.COM 상품 쿠폰",
            "source_url": "u", "checked_at": "2026-12-02 15:28:06 KST", "verified": True, "kind": "coupon"}
    same = price_summary(items(("cooktop", "Y")), PRICES, [{**base, "amount_krw": 70_000, "base_price_krw": 900_000}], owned=[], today="2026-12-20")
    assert same["rows"][0]["discount_krw"] == 70_000
    other = price_summary(items(("cooktop", "Y")), PRICES, [{**base, "amount_krw": 70_000, "base_price_krw": 950_000}], owned=[], today="2026-12-20")
    assert other["rows"][0]["discount_krw"] == 0 and len(other["rows"][0]["discounts_unconfirmed"]) == 1
