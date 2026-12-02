"""Ctrl·Shift로 여러 개 골라 같이 옮기기 + 가구 치우기 '모두 치우기'와 되돌리기."""
import math

import pytest
from fastapi.testclient import TestClient

from api import main
from core.service import Service

REAL = main.config.ROOT / "data" / "samples" / "ugscan_2026-11-18.usdz"
UP = math.pi / 2
Y = 0.0


@pytest.fixture
def c(tmp_path):
    svc = Service(storage=tmp_path / "st")
    main.app.dependency_overrides[main.get_service] = lambda: svc
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()


@pytest.fixture
def pid(c):
    with open(REAL, "rb") as f:
        return c.post("/api/projects", files={"file": ("home.usdz", f)}, data={"scanned_by": "customer"}).json()["project_id"]


def hide_scan(c, pid):
    for o in c.get(f"/api/projects/{pid}/room").json()["objects"]:
        c.put(f"/api/projects/{pid}/objects/{o['object_id']}/hidden", json={"hidden": True})


def put(c, pid, x, y=Y, sku="decor:basecab", size=(0.6, 0.85, 0.6)):
    r = c.post(f"/api/projects/{pid}/placements", json={"sku": sku, "center_xz": [x, y], "yaw_rad": UP, "snap": False, "slot": False, "size_m": list(size)})
    assert r.status_code == 200, r.text
    return r.json()["placement"]["placement_id"]


def ss(c, pid):
    return c.get(f"/api/projects/{pid}").json()["scene_state"]


def pl(c, pid, i):
    return next(x for x in ss(c, pid)["placements"] if x["placement_id"] == i)


# ---- 여러 개 골라 같이 옮기기 (그룹으로 묶지 않아도) ----
def test_move_many_moves_all_by_same_delta_and_stops_together(c, pid):
    hide_scan(c, pid)
    a, b = put(c, pid, -3.0), put(c, pid, -2.4)
    other = put(c, pid, -1.2)
    r = c.post(f"/api/projects/{pid}/move-many", json={"ids": [a, b], "delta_xz": [1.0, 0.0]})
    assert r.status_code == 200, r.text
    assert r.json()["blocked"]["id"] == other  # b가 other에 닿으면 둘 다 멈춘다
    assert [pl(c, pid, i)["center_xz"][0] for i in (a, b)] == pytest.approx([-2.4, -1.8], abs=1e-4)
    assert not ss(c, pid).get("groups")  # 묶지는 않는다


def test_move_many_free_path_and_locked_refused(c, pid):
    hide_scan(c, pid)
    a, b = put(c, pid, -3.0), put(c, pid, -2.4)
    r = c.post(f"/api/projects/{pid}/move-many", json={"ids": [a, b], "delta_xz": [0.0, 0.5], "check": "end"})
    assert r.status_code == 200 and "blocked" not in r.json()
    assert pl(c, pid, a)["center_xz"] == pytest.approx([-3.0, 0.5], abs=1e-4)
    c.put(f"/api/projects/{pid}/locked", json={"id": b, "locked": True})
    assert c.post(f"/api/projects/{pid}/move-many", json={"ids": [a, b], "delta_xz": [0.0, 0.3]}).status_code == 422
    assert c.post(f"/api/projects/{pid}/move-many", json={"ids": [a, "nope"], "delta_xz": [0.0, 0.3]}).status_code == 404


# ---- 모두 치우기 ----
def test_clear_furniture_removes_furniture_only_and_restores_exactly(c, pid):
    room_objs = [o["object_id"] for o in c.get(f"/api/projects/{pid}/room").json()["objects"]]
    assert room_objs
    kept_hidden = room_objs[0]  # 미리 치워 둔 스캔 가구는 되돌려도 치운 채로
    c.put(f"/api/projects/{pid}/objects/{kept_hidden}/hidden", json={"hidden": True})
    sofa = put(c, pid, -2.5, sku="decor:sofa", size=(2.0, 0.85, 0.9))
    lamp, plant = put(c, pid, 1.0, 1.0, sku="decor:lamp", size=(0.4, 1.6, 0.4)), put(c, pid, 1.0, -1.0, sku="decor:plant", size=(0.5, 1.2, 0.5))
    c.patch(f"/api/projects/{pid}/placements/{sofa}", json={"hex": "#445566"})
    wall = put(c, pid, 0.0, 2.0, sku="decor:partition", size=(1.2, 2.1, 0.05))  # 벽·문·창·파티션은 집 구조라 남긴다
    locked = put(c, pid, 2.0, 0.0, sku="decor:chair", size=(0.5, 0.85, 0.52))
    c.put(f"/api/projects/{pid}/locked", json={"id": locked, "locked": True})  # 고정한 것은 남긴다
    gid = c.post(f"/api/projects/{pid}/groups", json={"ids": [lamp, plant]}).json()["group"]["group_id"]

    r = c.post(f"/api/projects/{pid}/furniture/clear")
    assert r.status_code == 200, r.text
    out = r.json()["cleared"]
    assert out["placements"] == 3 and out["objects"] == len(room_objs) - 1
    now = ss(c, pid)
    ids = {x["placement_id"] for x in now["placements"]}
    assert ids == {wall, locked}
    assert set(now["hidden_objects"]) == set(room_objs) and now["groups"] == []

    r = c.post(f"/api/projects/{pid}/furniture/restore", json={"token": out["token"]})
    assert r.status_code == 200, r.text
    back = ss(c, pid)
    assert {x["placement_id"] for x in back["placements"]} == {sofa, lamp, plant, wall, locked}  # 같은 번호 그대로
    assert pl(c, pid, sofa)["hex"] == "#445566" and pl(c, pid, sofa)["center_xz"] == pytest.approx([-2.5, Y], abs=1e-4)
    assert back["hidden_objects"] == [kept_hidden]
    assert back["groups"] == [{"group_id": gid, "ids": [lamp, plant]}]
    assert c.post(f"/api/projects/{pid}/furniture/restore", json={"token": out["token"]}).status_code == 404  # 한 번만


def test_clear_with_nothing_left_is_refused(c, pid):
    hide_scan(c, pid)
    assert c.post(f"/api/projects/{pid}/furniture/clear").status_code == 422


def test_clear_keeps_the_cabinet_an_lg_appliance_sits_on(c, pid):
    # 모두 치우기가 전자레인지 밑 아일랜드까지 치우면 가전이 바닥으로 떨어진다
    import json as _json
    cat = _json.loads((main.config.ROOT / "data/catalog/products.json").read_text(encoding="utf-8"))["products"]
    micro = next(p["sku"] for p in cat if p["category"] == "microwave" and p.get("sale_status") == "ACTIVE")
    hide_scan(c, pid)
    isl = c.post(f"/api/projects/{pid}/auto-place", json={"sku": "decor:island"}).json()["placement"]
    m = c.post(f"/api/projects/{pid}/placements", json={"sku": micro, "center_xz": isl["center_xz"], "yaw_rad": isl["yaw_rad"], "snap": False}).json()["placement"]
    assert m["on"] == isl["placement_id"]
    sofa = put(c, pid, -2.5, sku="decor:sofa", size=(2.0, 0.85, 0.9))
    r = c.post(f"/api/projects/{pid}/furniture/clear")
    assert r.status_code == 200, r.text
    ids = {x["placement_id"] for x in ss(c, pid)["placements"]}
    assert sofa not in ids and isl["placement_id"] in ids
    assert pl(c, pid, m["placement_id"])["on"] == isl["placement_id"]
