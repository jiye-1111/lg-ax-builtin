"""가구를 밀면 다른 가구를 통과하지 않고 맞닿기 + 그룹으로 한꺼번에 옮기기 (docs/specs/collide.md)."""
import math

import pytest
from fastapi.testclient import TestClient

from api import main
from core.service import Service

REAL = main.config.ROOT / "data" / "samples" / "ugscan_2026-11-18.usdz"
UP = math.pi / 2
Y = 0.0  # 샘플 집 가운데쯤 빈 줄 (x -3 ~ -1)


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
    for o in c.get(f"/api/projects/{pid}/room").json()["objects"]:  # 스캔 가구를 치운 빈 거실에서 본다
        assert c.put(f"/api/projects/{pid}/objects/{o['object_id']}/hidden", json={"hidden": True}).status_code == 200
    return pid


def put(c, pid, x, y=Y, sku="decor:basecab", size=(0.6, 0.85, 0.6)):
    r = c.post(f"/api/projects/{pid}/placements", json={"sku": sku, "center_xz": [x, y], "yaw_rad": UP, "snap": False, "slot": False, "size_m": list(size)})
    assert r.status_code == 200, r.text
    return r.json()["placement"]["placement_id"]


def pl(c, pid, i):
    return next(x for x in c.get(f"/api/projects/{pid}").json()["scene_state"]["placements"] if x["placement_id"] == i)


def move(c, pid, i, x, y=Y):
    r = c.patch(f"/api/projects/{pid}/placements/{i}", json={"center_xz": [x, y], "snap": False, "slot": False})
    assert r.status_code == 200, r.text
    return r.json()


def test_push_base_cabinet_stops_flush_against_neighbour(c, pid):
    a, b = put(c, pid, -2.6), put(c, pid, -1.4)
    out = move(c, pid, a, -1.0)  # b를 지나 반대편까지 한 번에 끌어도
    assert out["placement"]["center_xz"][0] == pytest.approx(-2.0, abs=1e-4)  # b 왼쪽 면에 딱 붙어 멈춘다
    assert out["blocked"]["id"] == b
    assert pl(c, pid, b)["center_xz"] == pytest.approx([-1.4, Y])  # 상대 장은 밀리지 않는다
    assert pl(c, pid, a)["size_m"] == pytest.approx([0.6, 0.85, 0.6])  # 폭·깊이 그대로
    # 붙은 채 앞으로 빼는 건 된다
    out = move(c, pid, a, -2.0, Y + 0.4)
    assert "blocked" not in out
    assert out["placement"]["center_xz"] == pytest.approx([-2.0, Y + 0.4], abs=1e-4)


def test_upper_cabinet_over_base_cabinet_is_not_blocked(c, pid):
    base = put(c, pid, -1.4)
    up = put(c, pid, -2.6, sku="decor:cab_wall", size=(0.6, 0.7, 0.35))
    c.patch(f"/api/projects/{pid}/placements/{up}", json={"base_m": 1.45})
    out = move(c, pid, up, -1.4)
    assert "blocked" not in out and out["placement"]["center_xz"][0] == pytest.approx(-1.4, abs=1e-4)
    assert base


def test_group_moves_together_and_stops_together(c, pid):
    a, b, d = put(c, pid, -3.0), put(c, pid, -2.4), put(c, pid, -1.8)
    other = put(c, pid, -0.6)
    g = c.post(f"/api/projects/{pid}/groups", json={"ids": [a, b, d]})
    assert g.status_code == 200, g.text
    gid = g.json()["group"]["group_id"]
    assert c.get(f"/api/projects/{pid}").json()["scene_state"]["groups"] == [{"group_id": gid, "ids": [a, b, d]}]
    r = c.post(f"/api/projects/{pid}/groups/{gid}/move", json={"delta_xz": [1.0, 0.0]})
    assert r.status_code == 200, r.text
    assert r.json()["blocked"]["id"] == other  # d가 other에 닿으면 모두 멈춘다
    xs = [pl(c, pid, i)["center_xz"][0] for i in (a, b, d)]
    assert xs == pytest.approx([-2.4, -1.8, -1.2], abs=1e-4)  # 간격 그대로, 함께 0.6 m
    assert pl(c, pid, other)["center_xz"][0] == pytest.approx(-0.6)
    # 해제하면 그 자리·색 그대로 하나씩 옮길 수 있다
    c.patch(f"/api/projects/{pid}/placements/{b}", json={"hex": "#336699"})
    assert c.delete(f"/api/projects/{pid}/groups/{gid}").status_code == 200
    ss = c.get(f"/api/projects/{pid}").json()["scene_state"]
    assert ss["groups"] == []
    assert pl(c, pid, b)["hex"] == "#336699" and pl(c, pid, b)["center_xz"][0] == pytest.approx(-1.8, abs=1e-4)
    out = move(c, pid, a, -2.4, Y + 0.7)
    assert out["placement"]["center_xz"] == pytest.approx([-2.4, Y + 0.7], abs=1e-4)
    assert pl(c, pid, b)["center_xz"][1] == pytest.approx(Y)


def test_group_needs_two_and_drops_deleted_members(c, pid):
    a, b, d = put(c, pid, -3.0), put(c, pid, -2.4), put(c, pid, -1.8)
    assert c.post(f"/api/projects/{pid}/groups", json={"ids": [a]}).status_code == 422
    gid = c.post(f"/api/projects/{pid}/groups", json={"ids": [a, b, d]}).json()["group"]["group_id"]
    c.delete(f"/api/projects/{pid}/placements/{d}")
    assert c.get(f"/api/projects/{pid}").json()["scene_state"]["groups"] == [{"group_id": gid, "ids": [a, b]}]
    c.delete(f"/api/projects/{pid}/placements/{b}")
    assert c.get(f"/api/projects/{pid}").json()["scene_state"]["groups"] == []  # 하나만 남으면 그룹이 아니다


def test_item_joins_only_one_group(c, pid):
    a, b, d = put(c, pid, -3.0), put(c, pid, -2.4), put(c, pid, -1.8)
    c.post(f"/api/projects/{pid}/groups", json={"ids": [a, b]})
    g2 = c.post(f"/api/projects/{pid}/groups", json={"ids": [b, d]}).json()["group"]["group_id"]
    assert c.get(f"/api/projects/{pid}").json()["scene_state"]["groups"] == [{"group_id": g2, "ids": [b, d]}]


def test_locked_member_keeps_group_still(c, pid):
    a, b = put(c, pid, -3.0), put(c, pid, -2.4)
    gid = c.post(f"/api/projects/{pid}/groups", json={"ids": [a, b]}).json()["group"]["group_id"]
    assert c.put(f"/api/projects/{pid}/locked", json={"id": b, "locked": True}).status_code == 200
    r = c.post(f"/api/projects/{pid}/groups/{gid}/move", json={"delta_xz": [0.0, 0.3]})
    assert r.status_code == 422
    assert pl(c, pid, a)["center_xz"][1] == pytest.approx(Y)
