"""가전 기준 맞춤장 판정 (recommender/bay.py, docs/specs/appliance-bay.md).

여기 나오는 장 치수·옆 장·벽 거리는 전부 테스트용 모의 값이다 (실제 집 실측이 아님).
기준값은 data/catalog/install_rules.json의 G646GBB341·DUE6BGL1E 규칙(LGE.COM 가이드에서 옮긴 값)을 그대로 쓴다.
"""
import pytest
from core.service import Service
from recommender import bay
from recommender.cabinet import normalize
from recommender.cabinet_fit import load_rules

RULES = load_rules()
FR = RULES.get("G646GBB341")
DW = RULES.get("DUE6BGL1E")


@pytest.fixture(scope="module")
def cat():
    import tempfile
    from pathlib import Path
    return Service(storage=Path(tempfile.mkdtemp()) / "st").catalog


def fridge_cab(inner=(919, 1869, 720), mode="new", measured=None, **parts):
    """모의(테스트) 냉장고장: 안쪽 치수에서 외경을 만든다 (측판 18, 위 수납장 400)."""
    p = {"side_l": 18, "side_r": 18, "upper_h": 400, **parts}
    side = p["side_l"] + p["side_r"] + p.get("filler_l", 0) + p.get("filler_r", 0) + p.get("end_l", 0) + p.get("end_r", 0)
    cfg = {"kind": "fridge", "mode": mode, "parts": p,
           "outer_mm": {"w": inner[0] + side, "h": inner[1] + p["upper_h"], "d": inner[2] + p.get("back", 0)}}
    if measured is not None:
        cfg["measured_mm"] = measured
    return normalize(cfg)


def dw_cab(inner=(603, 818, 610), mode="new", measured=None, **parts):
    """모의(테스트) 식기세척기 자리: 측판 18, 상판 30, 걸레받이 150 (앞까지 이음)."""
    p = {"side_l": 18, "side_r": 18, "counter": 30, "toe_kick": 150, "kick_across": True, **parts}
    cfg = {"kind": "dishwasher", "mode": mode, "parts": p,
           "outer_mm": {"w": inner[0] + p["side_l"] + p["side_r"], "h": inner[1] + p["counter"], "d": inner[2] + p.get("back", 0)}}
    if measured is not None:
        cfg["measured_mm"] = measured
    return normalize(cfg)


def item(rep, code):
    return next(i for g in rep["groups"] for i in g["items"] if i["code"] == code)


# ---------- 규칙 데이터 ----------
def test_rules_are_model_specific_and_keep_sources():
    assert FR["schema"] == 2 and FR["applies_to"] == ["G646GBB341"]
    assert DW["schema"] == 2 and DW["applies_to"] == ["DUE6BGL1E"]
    assert RULES.get("G646GBB031")["id"] == "fitmax-g646"  # 다른 G646 모델은 이번 규칙을 쓰지 않는다
    assert RULES.get("DUE6BGE")["id"] == "dw-builtin-du"
    for r in (FR, DW):
        for a in "whd":
            assert r["inner"][a]["datum"] and r["inner"][a]["src"] in r["sources"]
        for s in r["sources"].values():
            assert s["checked_at"] == "2026-11-30"


def test_fridge_inner_width_is_from_door_drawing_not_outline_plus_8():
    # 도면: 도어부 911 + 4 + 4 = 919. 외형 914 + 8 = 922로 확정하지 않는다
    assert bay.propose_inner(FR) == {"w": 919, "h": 1869, "d": 720}
    g = bay.geometry(FR, fridge_cab())
    assert g["inner_mm"]["w"] == 919
    assert g["gap_mm"] == {"l": 4, "r": 4}            # 문 가장자리 기준
    assert g["gap_body_mm"] == {"l": 2.5, "r": 2.5}   # 본체 914 기준 (참고)
    assert g["center_off_mm"] == 0


# ---------- 냉장고: 정렬 가능 / 깊이 부족 / 문 막힘 ----------
def test_fridge_aligned_case(cat):
    """정렬 가능한 경우: 문 앞면이 장 앞면과 옆 키큰장 문 앞면에 맞는다."""
    cab = fridge_cab()
    ctx = {"neighbours": {"l": {"kind": "tall", "label": "키큰 팬트리장", "front_mm": 0, "handles_mm": [], "has_side": True}},
           "walls": {"l": None, "r": None}, "front": []}
    rep = bay.review(FR, cat.get("G646GBB341"), cab, ctx)
    f = item(rep, "front_line")
    assert f["verdict"] == "fit" and f["have_mm"] == 0
    assert item(rep, "door_l")["verdict"] == "fit" and item(rep, "door_r")["verdict"] == "fit"
    assert item(rep, "d")["verdict"] == "fit"
    # 치수는 맞아도 측면 기준면·키트·바닥 수평·반입이 남아 있으면 '적합'으로 올리지 않는다
    assert rep["verdict"] == "conditional"
    assert item(rep, "w")["code"] == "w" and item(rep, "w")["verdict"] == "conditional"
    assert "배치 검토용" in rep["scope"] and "제작" in rep["scope"]
    assert rep["model"] == "G646GBB341"


def test_fridge_short_depth_protrudes_with_reason(cat):
    """깊이 부족: 장 안쪽 680이면 문이 20 mm 튀어나오고 불가."""
    cab = fridge_cab(inner=(919, 1869, 680))
    g = bay.geometry(FR, cab)
    assert g["front_off_mm"] == 20
    rep = bay.review(FR, cat.get("G646GBB341"), cab, {})
    d = item(rep, "d")
    assert d["verdict"] == "no_fit" and d["need_mm"] == 700 and d["have_mm"] == 680
    f = item(rep, "front_line")
    assert f["verdict"] == "no_fit" and f["have_mm"] == 20 and "튀어나" in f["note"]
    assert rep["verdict"] == "no_fit"


def test_fridge_700_needs_rear_handle_removal(cat):
    rep = bay.review(FR, cat.get("G646GBB341"), fridge_cab(inner=(919, 1869, 700)), {})
    d = item(rep, "d")
    assert d["verdict"] == "conditional" and "핸들" in d["note"]
    assert item(rep, "front_line")["have_mm"] == 0


def test_fridge_pantry_handle_blocks_door_even_though_it_fits(cat):
    """겉으로는 들어가도 옆 팬트리 손잡이가 110° 열림 범위(측면 135) 안이면 막힌다."""
    cab = fridge_cab()
    # 모의: 오른쪽 팬트리 앞면이 냉장고 문 앞면과 같고, 손잡이가 장 바깥 가장자리에서 42 mm 안쪽, 30 mm 튀어나옴
    nb = {"r": {"kind": "tall", "label": "키큰 팬트리장", "front_mm": 0, "handles_mm": [{"from_edge": 36, "to_edge": 48, "out": 30}], "has_side": True}}
    rep = bay.review(FR, cat.get("G646GBB341"), cab, {"neighbours": nb, "walls": {}, "front": []})
    door = item(rep, "door_r")
    assert door["verdict"] == "no_fit"
    assert door["need_mm"] == 135 and door["have_mm"] == 4 + 18 + 36
    assert "손잡이" in door["note"] and door["action"]
    assert item(rep, "w")["verdict"] != "no_fit"   # 치수는 들어간다
    assert rep["verdict"] == "no_fit"


def test_fridge_filler_to_wall_blocks_door(cat):
    """벽 쪽 틈을 필러로 메워도 벽이 문 열림 범위 안이면 막힌다 (필러는 가전 칸 밖, 안쪽 폭은 그대로)."""
    cab = fridge_cab(filler_l=50)
    assert bay.geometry(FR, cab)["inner_mm"]["w"] == 919
    rep = bay.review(FR, cat.get("G646GBB341"), cab, {"walls": {"l": 0}, "neighbours": {}, "front": []})
    door = item(rep, "door_l")
    assert door["verdict"] == "no_fit" and door["have_mm"] == 4 + 18 + 50
    assert "필러" in door["action"] and "63" in door["action"]


def test_fridge_island_in_front_blocks_door_sweep(cat):
    """문 앞 물건: 문짝이 쓸고 나가는 반경(문 폭·두께로 계산) 안에 아일랜드가 있으면 막힌다."""
    rep = bay.review(FR, cat.get("G646GBB341"), fridge_cab(), {"front": [{"label": "아일랜드", "dist_mm": 300}]})
    f = item(rep, "door_front")
    assert f["verdict"] == "no_fit" and f["have_mm"] == 300 and f["need_mm"] == 447
    assert "아일랜드" in f["note"] and "계산" in f["need_basis"]
    assert item(rep, "door_l")["verdict"] == "fit"     # 옆 열림과 따로 본다
    far = bay.review(FR, cat.get("G646GBB341"), fridge_cab(), {"front": [{"label": "아일랜드", "dist_mm": 1200}]})
    assert item(far, "door_front")["verdict"] == "fit"


def test_fridge_pair_install_is_not_supported(cat):
    rep = bay.review(FR, cat.get("G646GBB341"), fridge_cab(), {"pair": True})
    assert rep["verdict"] == "unknown" and rep["propose_mm"] is None
    assert "페어" in item(rep, "mode")["note"]


def test_existing_cabinet_keeps_measured_and_missing_is_not_zero(cat):
    cab = fridge_cab(mode="existing", measured={"w": 925, "h": 1880, "d": None})
    rep = bay.review(FR, cat.get("G646GBB341"), cab, {})
    d = item(rep, "d")
    assert d["verdict"] == "unknown" and d["have_mm"] is None and d["source"] == "measured"
    assert item(rep, "w")["verdict"] == "fit" and item(rep, "w")["have_mm"] == 925
    assert rep["verdict"] == "unknown" and "깊이" in rep["summary"]
    assert rep["propose_mm"] is None   # 기존 장은 치수를 제안하지 않는다
    assert cab["measured_mm"] == {"w": 925, "h": 1880, "d": None}


def test_scanned_value_is_kept_separately_and_labelled(cat):
    cab = normalize({**fridge_cab(mode="existing", measured={"w": None, "h": 1880, "d": 720}), "scanned_mm": {"w": 930}})
    rep = bay.review(FR, cat.get("G646GBB341"), cab, {})
    w = item(rep, "w")
    assert w["have_mm"] == 930 and w["source"] == "scanned" and w["source_ko"] == "스캔"
    assert cab["measured_mm"]["w"] is None and cab["scanned_mm"]["w"] == 930


# ---------- 식기세척기 ----------
@pytest.mark.parametrize("w, verdict, code", [
    (597, "no_fit", None), (598, "conditional", None), (599, "conditional", None),
    (600, "conditional", "boundary"),
    (601, "fit", None), (605, "fit", None), (606, "no_fit", None),
])
def test_dishwasher_width_band_edges(cat, w, verdict, code):
    rep = bay.review(DW, cat.get("DUE6BGL1E"), dw_cab(inner=(w, 818, 610)), {})
    it = item(rep, "w")
    assert it["verdict"] == verdict, (w, it)
    if code:
        assert it["band_code"] == code and "경계" in it["note"]


@pytest.mark.parametrize("h, verdict", [(814, "no_fit"), (815, "fit"), (819, "fit"), (820, "conditional"), (821, "conditional"), (880, "conditional"), (881, "no_fit")])
def test_dishwasher_height_band_edges(cat, h, verdict):
    assert item(bay.review(DW, cat.get("DUE6BGL1E"), dw_cab(inner=(603, h, 610)), {}), "h")["verdict"] == verdict


def test_dishwasher_low_toe_kick_is_wrong_type(cat):
    """걸레받이 80 mm (IKEA식 다리 높이)는 DU(150 mm 타입) 대상이 아니다."""
    rep = bay.review(DW, cat.get("DUE6BGL1E"), dw_cab(toe_kick=80), {})
    k = item(rep, "toe_kick")
    assert k["verdict"] == "no_fit" and k["have_mm"] == 80 and "DE" in k["note"]


def test_dishwasher_toe_kick_depth_chart(cat):
    ok = bay.review(DW, cat.get("DUE6BGL1E"), dw_cab(toe_kick=140, toe_recess=85), {})
    assert item(ok, "toe_depth")["verdict"] == "fit"
    cut = bay.review(DW, cat.get("DUE6BGL1E"), dw_cab(toe_kick=145, toe_recess=65), {})
    assert item(cut, "toe_depth")["verdict"] == "conditional" and "절단" in item(cut, "toe_depth")["note"]
    out = bay.review(DW, cat.get("DUE6BGL1E"), dw_cab(toe_kick=150, toe_recess=50), {})
    assert item(out, "toe_depth")["verdict"] == "unknown"   # 그림 범위(60~90) 밖


def test_dishwasher_hose_space_short(cat):
    rep = bay.review(DW, cat.get("DUE6BGL1E"), dw_cab(inner=(603, 818, 575)), {})
    assert item(rep, "d")["verdict"] == "conditional" and "호스" in item(rep, "d")["note"]
    hose = item(rep, "hose")
    assert hose["verdict"] == "conditional" and hose["have_mm"] == 8   # 575 - 567
    back = bay.review(DW, cat.get("DUE6BGL1E"), dw_cab(inner=(603, 818, 610), back=9), {})
    assert "뒤판" in item(back, "hose")["note"]


def test_dishwasher_unmeasured_height_and_depth(cat):
    cab = dw_cab(mode="existing", measured={"w": 602, "h": None, "d": None})
    rep = bay.review(DW, cat.get("DUE6BGL1E"), cab, {})
    assert item(rep, "h")["verdict"] == "unknown" and item(rep, "d")["verdict"] == "unknown"
    assert item(rep, "h")["have_mm"] is None
    assert rep["verdict"] == "unknown"


def test_dishwasher_needs_screw_surfaces_and_front_clearance(cat):
    rep = bay.review(DW, cat.get("DUE6BGL1E"), dw_cab(side_l=0, side_r=0), {"neighbours": {"l": {"kind": "sink", "has_side": True}}})
    fix = item(rep, "side_fix")
    assert fix["verdict"] == "no_fit" and "오른쪽" in fix["note"]
    blocked = bay.review(DW, cat.get("DUE6BGL1E"), dw_cab(), {"front": [{"label": "아일랜드", "dist_mm": 450}]})
    assert item(blocked, "door_front")["verdict"] == "no_fit" and item(blocked, "door_front")["have_mm"] == 450


def test_dishwasher_front_alignment_to_neighbour_door_line(cat):
    g = bay.geometry(DW, dw_cab(inner=(603, 818, 610)))
    assert g["front_off_mm"] == 0            # 옆 하부장 문 앞면 줄(상판 끝에서 20 mm 안)에 맞춘다
    g2 = bay.geometry(DW, dw_cab(inner=(603, 818, 560)))
    assert g2["front_off_mm"] == 567 - (560 - 20)


def test_moving_only_the_fridge_inside_its_cabinet_changes_side_gaps_not_the_cabinet(cat):
    """냉장고장 안에서 냉장고만 옆으로 옮기면 장 치수는 그대로, 좌우 여유와 문 결과만 바뀐다."""
    prod = cat.get("G646GBB341")
    cfg = fridge_cab()
    g0 = bay.geometry(FR, cfg)
    g1 = bay.geometry(FR, cfg, offset_mm=3)
    assert g1["inner_mm"] == g0["inner_mm"] and g1["outer_mm"] == g0["outer_mm"]
    assert g1["x_mm"] == g0["x_mm"] + 3
    assert (g1["gap_mm"]["l"], g1["gap_mm"]["r"]) == (g0["gap_mm"]["l"] + 3, g0["gap_mm"]["r"] - 3)
    rep = bay.review(FR, prod, cfg, {"offset_mm": 6})
    side = item(rep, "gap_r")
    assert side["verdict"] == "no_fit" and side["have_mm"] == -2   # 문 옆 4 mm 중 6 mm를 옮겨 측판을 넘음
    assert rep["verdict"] == "no_fit"
    centred = bay.review(FR, prod, cfg, {"offset_mm": 0})
    assert not any(i["code"] == "gap_r" for g in centred["groups"] for i in g["items"])  # 가운데면 따로 적지 않는다
