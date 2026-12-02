"""벽면 맞춤가구를 하나씩 조립하기: 빈 벽 → 모듈 하나씩 추가, 천장까지 마감, 냉장고 위 수납장, 냉장고만 이동, 필수 구성.

실제 스캔 집(ugscan 샘플)의 가장 긴 벽을 쓴다. 치수는 테스트용 값이다.
"""
import math

import pytest
from api import main
from core.service import Service
from fastapi.testclient import TestClient

REAL = main.config.ROOT / "data" / "samples" / "ugscan_2026-11-18.usdz"
FRIDGE = "G646GBB341"
X0 = 1200  # 이 벽 왼쪽 끝에는 문(약 150~1,060 mm)이 있다. 장은 문 옆에서부터 놓는다


@pytest.fixture
def c(tmp_path):
    svc = Service(storage=tmp_path / "st")
    main.app.dependency_overrides[main.get_service] = lambda: svc
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()


@pytest.fixture
def pid(c):
    with open(REAL, "rb") as f:
        pid = c.post("/api/projects", files={"file": ("home.usdz", f)}, data={"scanned_by": "customer"}).json()["project_id"]
    c.put(f"/api/projects/{pid}/objects/hidden", json={"hidden": True})
    return pid


@pytest.fixture
def wid(c, pid):
    room = c.get(f"/api/projects/{pid}/room").json()
    return max(room["walls"], key=lambda w: math.dist(w["start"], w["end"]))["wall_id"]


def pls(c, pid):
    return c.get(f"/api/projects/{pid}").json()["scene_state"]["placements"]


def body(wid, base=(), wall=(), **kw):
    return {"wall_id": wid, "absolute": True, "rows": {"base": list(base), "wall": list(wall)}, **kw}


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def test_empty_wall_makes_nothing_and_asks_only_for_the_sink(c, pid, wid):
    before = pls(c, pid)
    pv = ok(c.post(f"/api/projects/{pid}/runs/preview", json=body(wid)))
    assert pv["modules"] == [] and pls(c, pid) == before
    assert [i["id"] for i in pv["required"]["missing"]] == ["sink"]
    # '+ 추가'는 자리를 제안만 한다 (s_mm 없이 보내면 빈 자리 중 가장 왼쪽)
    pv = ok(c.post(f"/api/projects/{pid}/runs/preview", json=body(wid, [{"preset": "sink_800"}])))
    assert len(pv["modules"]) == 1 and pv["modules"][0]["s0"] >= 0
    assert pls(c, pid) == before
    r = ok(c.post(f"/api/projects/{pid}/runs", json=body(wid, [{"preset": "sink_800", "s_mm": pv["modules"][0]["s0"]}])))
    assert sum(1 for x in pls(c, pid) if x.get("cab")) == 1
    assert r["run"]["required"]["missing"] == []
    # 지우면 다시 나타난다
    rid = r["run"]["run"]["run_id"]
    r = ok(c.post(f"/api/projects/{pid}/runs", json=body(wid, run_id=rid)))
    assert [i["id"] for i in r["run"]["required"]["missing"]] == ["sink"]
    assert not any(x.get("cab") for x in pls(c, pid))


def test_editing_one_module_never_moves_the_others(c, pid, wid):
    r = ok(c.post(f"/api/projects/{pid}/runs", json=body(wid, [{"preset": "tall_pantry", "s_mm": X0}, {"preset": "sink_800", "s_mm": X0 + 1500}])))
    rid = r["run"]["run"]["run_id"]
    a, b = (m["id"] for m in r["run"]["modules"])
    r = ok(c.post(f"/api/projects/{pid}/runs", json=body(wid, [{"id": a, "s_mm": X0, "outer_mm": {"w": 1000}, "dims_by": "user"},
                                                             {"id": b, "s_mm": X0 + 1500}], run_id=rid)))
    sink = next(m for m in r["run"]["modules"] if m["id"] == b)
    assert sink["s0"] == X0 + 1500
    # 패널에서 넓혀도 옆 장을 밀지 않는다
    ok(c.patch(f"/api/projects/{pid}/cabinets/{a}", json={"outer_mm": {"w": 1700}}))
    rep = ok(c.get(f"/api/projects/{pid}/runs/{rid}"))
    assert next(m for m in rep["modules"] if m["id"] == b)["s0"] == X0 + 1500
    assert any(i["code"] == "row_overlap" for i in rep["issues"])
    # 같은 벽에 세트를 하나 더 만들면 기존 장을 덮어쓰거나 복제할 수 있으니 막는다
    r = c.post(f"/api/projects/{pid}/runs", json=body(wid, [{"preset": "base_door", "s_mm": X0 + 3000}]))
    assert r.status_code in (400, 422)


def test_ceiling_fill_waits_for_a_confirmed_height(c, pid, wid):
    pv = ok(c.post(f"/api/projects/{pid}/runs/preview", json=body(wid, [{"preset": "tall_pantry", "s_mm": X0}])))
    assert pv["modules"][0]["fill_state"] == "need_ceiling" and pv["kitchen"]["ceiling"]["ok"] is False
    assert pv["kitchen"]["ceiling"]["suggest_mm"]  # 스캔 높이를 보여 주고 확인을 받는다
    pv = ok(c.post(f"/api/projects/{pid}/runs", json=body(wid, [{"preset": "tall_pantry", "s_mm": X0}], kitchen={"ceiling_mm": 2400})))
    m = pv["run"]["modules"][0]
    assert m["fill_state"] == "on" and m["top_fill_mm"] == 120
    cab = next(x for x in pls(c, pid) if x.get("cab"))
    assert cab["cab"]["top_fill_mm"] == 120 and cab["size_m"][1] == pytest.approx(2.28)  # 몸체는 그대로, 마감판은 따로
    assert ok(c.get(f"/api/projects/{pid}"))["scene_state"]["kitchen"]["ceiling_mm"] == 2400


def test_fridge_first_then_storage_above_and_pantry_beside_then_move_only_the_fridge(c, pid, wid):
    fid = ok(c.post(f"/api/projects/{pid}/auto-place", json={"sku": FRIDGE}))["placement"]["placement_id"]
    k = {"ceiling_mm": 2400}
    # 냉장고를 이 벽 1,000 mm 자리로 (냉장고만 옮긴다)
    r = ok(c.post(f"/api/projects/{pid}/runs", json=body(wid, kitchen=k, moves=[{"id": fid, "s_mm": X0 + 1000}])))
    rid = r["run"]["run"]["run_id"]
    fr = next(f for f in r["run"]["fridges"] if f["id"] == fid)
    assert fr["s0"] == pytest.approx(X0 + 1000, abs=1) and not fr["in_cab"]
    # 냉장고 위 수납장: 공식 상부 여유(9 mm) 위에, 천장까지
    pv = ok(c.post(f"/api/projects/{pid}/runs/preview", json=body(wid, [], [{"preset": "over_fridge", "over": fid}], kitchen=k, run_id=rid)))
    over = pv["modules"][0]
    assert over["y0"] == 1869 and over["s1"] - over["s0"] == 919
    rows_w = [{"preset": "over_fridge", "s_mm": over["s0"], "base_mm": 1869, "outer_mm": {"w": 919, "h": 531, "d": 709}, "dims_by": "user"}]
    rows_b = [{"preset": "tall_pantry", "s_mm": X0 + 1000 - 3 - 600}]
    r = ok(c.post(f"/api/projects/{pid}/runs", json=body(wid, rows_b, rows_w, kitchen=k, run_id=rid)))
    rid = r["run"]["run"]["run_id"]  # 장이 없던 세트는 저장할 때 없어져 새 세트가 된다
    fr = next(f for f in r["run"]["fridges"] if f["id"] == fid)
    items = {i["code"]: i for i in fr["check"]["items"]}
    assert items["top"]["verdict"] == "fit" and items["top"]["have_mm"] == 9
    assert items["side_l"]["have_mm"] == pytest.approx(3, abs=0.6) and items["side_l"]["verdict"] == "fit"
    cabs_before = {x["placement_id"]: (x["center_xz"], x["cab"]["outer_mm"]) for x in pls(c, pid) if x.get("cab")}
    ids = {m["tier"]: m["id"] for m in r["run"]["modules"]}
    # 냉장고만 옮긴다: 장 자리·치수는 그대로, 여유·문 결과만 바뀐다
    r = ok(c.post(f"/api/projects/{pid}/runs", json=body(wid, [{"id": ids["base"], "s_mm": X0 + 397}],
                                                           [{"id": ids["wall"], "s_mm": over["s0"]}], kitchen=k, run_id=rid,
                                                           moves=[{"id": fid, "s_mm": X0 + 1100}])))
    after = {x["placement_id"]: (x["center_xz"], x["cab"]["outer_mm"]) for x in pls(c, pid) if x.get("cab")}
    assert after == cabs_before
    fr = next(f for f in r["run"]["fridges"] if f["id"] == fid)
    assert {i["code"]: i for i in fr["check"]["items"]}["side_l"]["have_mm"] == pytest.approx(103, abs=0.6)


def test_no_room_above_the_fridge_refuses_the_storage(c, pid, wid):
    fid = ok(c.post(f"/api/projects/{pid}/auto-place", json={"sku": FRIDGE}))["placement"]["placement_id"]
    r = c.post(f"/api/projects/{pid}/runs/preview", json=body(wid, [], [{"preset": "over_fridge", "over": fid}],
                                                                kitchen={"ceiling_mm": 2050}, moves=[{"id": fid, "s_mm": 1000}]))
    assert r.status_code in (400, 422) and "수납장" in r.json()["detail"]


def test_scope_and_kept_sink_change_the_required_list_and_survive_reload(c, pid, wid):
    pv = ok(c.post(f"/api/projects/{pid}/runs/preview", json=body(wid, kitchen={"scope": "fridge"})))
    assert pv["required"]["missing"] == []
    r = ok(c.post(f"/api/projects/{pid}/runs", json=body(wid, [{"preset": "tall_pantry", "s_mm": X0, "finish": {"front": "lightoak"}}],
                                                       kitchen={"scope": "edit", "keep_sink": True})))
    assert r["run"]["required"]["missing"] == []
    rid = r["run"]["run"]["run_id"]
    rep = ok(c.get(f"/api/projects/{pid}/runs/{rid}"))
    assert rep["kitchen"]["scope"] == "edit" and rep["kitchen"]["keep_sink"] is True
    assert rep["run"]["rows"]["base"][0]["s_mm"] == X0
    cab = next(x for x in pls(c, pid) if x.get("cab"))
    assert cab["cab"]["finish"]["front"] == "lightoak"


HARD = {"overlaps_object", "overlaps_placement", "hits_wall", "outside_room", "door_blocked"}


@pytest.fixture
def pid_scan(c):
    """스캔 가구를 그대로 둔 집 (고객이 처음 여는 그대로)"""
    with open(REAL, "rb") as f:
        return c.post("/api/projects", files={"file": ("home.usdz", f)}, data={"scanned_by": "customer"}).json()["project_id"]


def test_new_module_first_spot_avoids_scanned_furniture_and_doors(c, pid_scan):
    """'+ 가구 추가'로 처음 보여 주는 자리는 놓자마자 빨간 '불가'가 뜨지 않는 곳이어야 한다 (스캔 가구·문 열림·벽)."""
    room = c.get(f"/api/projects/{pid_scan}/room").json()
    checked = 0
    for w in room["walls"]:
        for pre, tier in (("tall_pantry", "base"), ("base_door", "base"), ("wall_door", "wall")):
            r = c.post(f"/api/projects/{pid_scan}/runs/preview", json=body(w["wall_id"], **{tier: [{"preset": pre}]}))
            if r.status_code != 200:
                assert "자리가 없어요" in r.json()["detail"] and "팬트리을" not in r.json()["detail"]  # 조사도 받침에 맞게, 까닭과 함께
                continue
            pv = r.json()
            bad = [i for i in pv["issues"] if i["code"] in HARD and i["level"] == "no"]
            assert not bad, (w["wall_id"], pre, bad)
            checked += 1
    assert checked >= 6


def test_placing_a_module_in_front_of_a_door_is_refused(c, pid):
    room = c.get(f"/api/projects/{pid}/room").json()
    d = next(o for o in room["openings"] if o["type"] == "door")
    pv = ok(c.post(f"/api/projects/{pid}/runs/preview", json=body(d["wall_id"])))
    door = next(o for o in pv["openings"] if o["id"] == d["opening_id"])
    r = c.post(f"/api/projects/{pid}/runs", json=body(d["wall_id"], [{"preset": "base_door", "s_mm": door["s0"]}]))
    assert r.status_code in (400, 422) and "문" in r.json()["detail"]
    assert not any(x.get("cab") for x in pls(c, pid))
