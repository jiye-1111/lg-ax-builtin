"""도면 기준 구조 (지예, 2026-12-02): 도면을 맞추면 집 전체 벽·문·창·바닥은 도면으로 만들고,
스캔은 가구(오브젝트)와 3D 표현에 쓴다. 치수 없는 도면은 모양만 도면, 크기는 스캔에 맞춘다.
도면을 빼면 스캔 그대로 돌아간다."""
import math

import pytest
from fastapi.testclient import TestClient

from api import main
from core.service import Service
from worker.outline import _area, floor_outline

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_api_flow import PNG_1PX, SAMPLE, _reader, _whole_plan  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("USE_BLENDER", "0")
    svc = Service(storage=tmp_path)
    main.app.dependency_overrides[main.get_service] = lambda: svc
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()


def _project(client):
    with open(SAMPLE, "rb") as f:
        return client.post("/api/projects", files={"file": ("room.usdz", f)}).json()["project_id"]


def _room(client, pid):
    return client.get(f"/api/projects/{pid}/room").json()


def _floor_area(room):
    from core.models import Room
    o = floor_outline(Room.model_validate(room).walls)
    return abs(_area(o)) if o else None


def test_matched_plan_builds_the_whole_house_and_keeps_scanned_furniture(client):
    from worker.plan_room import PlanOpening
    pid = _project(client)                       # 스캔: 5.2 × 3.6 방 하나 + 가구
    before = _room(client, pid)
    ops = [PlanOpening(type="window", wall=1, offset_mm=1200, width_mm=1500)]  # 스캔 밖 오른쪽 방 창
    _reader(client, _whole_plan(openings=ops))
    fp = client.post(f"/api/projects/{pid}/floorplan", files={"file": ("도면.png", PNG_1PX, "image/png")}).json()["floorplan"]
    assert fp["place"]["found"] and fp["applied"]["by"] == "plan"
    after = _room(client, pid)
    # 벽은 도면 집 전체 (바깥 4 + 가운데 칸막이 1), 바닥도 집 전체 (약 9.3 × 3.8)
    assert len(after["walls"]) == 5
    assert _floor_area(after) == pytest.approx((5.28 + 3.95 + 0.1) * 3.8, rel=0.03)
    assert _floor_area(after) > _floor_area(before) * 1.6
    # 스캔 밖 방의 창도 생긴다
    assert any(o["type"] == "window" for o in after["openings"] if o["opening_id"].startswith("f"))
    # 스캔 가구는 그대로 (자리·크기)
    assert after["objects"] == before["objects"]
    # 높이는 스캔 천장 높이
    assert {w["scanned"]["height_m"] for w in after["walls"]} == {before["walls"][0]["scanned"]["height_m"]}
    # 도면을 빼면 스캔 그대로
    client.delete(f"/api/projects/{pid}/floorplan")
    back = _room(client, pid)
    assert back["walls"] == before["walls"] and back["openings"] == before["openings"]


def test_scan_door_on_a_plan_wall_keeps_its_id_and_height(client):
    from worker.plan_room import PlanOpening
    pid = _project(client)  # 스캔 문 d1: 위 벽 x 0.6~1.5
    d1 = next(o for o in _room(client, pid)["openings"] if o["opening_id"] == "d1")
    # 도면: 같은 문이 x 0.7~1.6 (도면 벽 2번 = 위 바깥벽)
    _reader(client, _whole_plan(openings=[PlanOpening(type="door", wall=2, offset_mm=7630, width_mm=900)]))
    client.post(f"/api/projects/{pid}/floorplan", files={"file": ("도면.png", PNG_1PX, "image/png")})
    after = {o["opening_id"]: o for o in _room(client, pid)["openings"]}
    assert "d1" in after and after["d1"]["height_m"] == d1["height_m"] and after["d1"]["width_m"] == pytest.approx(0.9)
    assert not any(k.startswith("f") and v["type"] == "door" for k, v in after.items())  # 같은 문을 겹쳐 달지 않는다


def test_plan_without_dimensions_takes_its_size_from_the_scan(client):
    pid = _project(client)
    # 치수 없는 도면을 문 폭으로 어림했더니 실제보다 10% 크게 읽혔다 → 모양은 도면, 크기는 스캔
    big = _whole_plan(room_w=5.23)
    big = big.model_copy(update={"scale_from": "door_width", "walls": [w.model_copy(update={
        "x1": round(w.x1 * 1.1), "y1": round(w.y1 * 1.1), "x2": round(w.x2 * 1.1), "y2": round(w.y2 * 1.1)}) for w in big.walls]})
    _reader(client, big)
    fp = client.post(f"/api/projects/{pid}/floorplan", files={"file": ("도면.png", PNG_1PX, "image/png")}).json()["floorplan"]
    assert fp["place"]["found"], fp
    after = _room(client, pid)
    assert len(after["walls"]) == 5
    # 스캔 방(5.2 m)을 덮는 바깥벽 길이는 도면 그대로의 1.1배가 아니라 스캔 크기 (집 전체 9.3 m 남짓)
    longest = max(math.dist(w["start"], w["end"]) for w in after["walls"])
    assert longest == pytest.approx(9.33, abs=0.25)
