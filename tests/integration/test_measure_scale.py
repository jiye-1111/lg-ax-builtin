"""벽 하나를 재면 그 비율로 3D 집 전체를 바로잡는다 (docs/specs/fit-rules.md '기준 벽').

지예(2026-12-02): 스캔 1 m인 벽을 재 보니 1.7 m면 1.7배로 집 전체(벽·문·창·스캔 가구 자리)를 고친다.
높이는 그대로, 놓은 LG 제품은 크기 그대로 자리만 비율대로. 30% 넘게 다르면 한 번 묻는다. 여러 벽을 재면 평균.
"""
import math

import pytest
from fastapi.testclient import TestClient

from api import main
from core.service import Service

SAMPLE = main.config.ROOT / "data" / "samples" / "synthetic_room.usdz"
FRIDGE = "G646GBB031"


@pytest.fixture
def c(tmp_path, monkeypatch):
    monkeypatch.setenv("USE_BLENDER", "0")
    svc = Service(storage=tmp_path / "st")
    main.app.dependency_overrides[main.get_service] = lambda: svc
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()


@pytest.fixture
def pid(c):
    with open(SAMPLE, "rb") as f:
        return c.post("/api/projects", files={"file": ("room.usdz", f)}).json()["project_id"]


def room(c, pid):
    return c.get(f"/api/projects/{pid}/room").json()


def measure(c, pid, wid, length, **kw):
    return c.put(f"/api/projects/{pid}/walls/{wid}/measured", json={"length_m": length, "by": "customer", **kw})


def test_big_difference_asks_once_then_scales_the_whole_house(c, pid):
    r0 = room(c, pid)
    w = max(r0["walls"], key=lambda w: w["scanned"]["length_m"])
    k = 1.4
    target = round(w["scanned"]["length_m"] * k, 3)
    r = measure(c, pid, w["wall_id"], target)
    assert r.status_code == 409 and "%" in r.json()["detail"]  # 벽을 제대로 골랐는지 묻는다
    assert room(c, pid)["walls"] == r0["walls"]                 # 묻는 동안은 아무것도 안 바뀐다
    assert measure(c, pid, w["wall_id"], target, confirm=True).status_code == 200
    r1 = room(c, pid)
    for a, b in zip(r0["walls"], r1["walls"]):
        assert math.dist(b["start"], b["end"]) == pytest.approx(math.dist(a["start"], a["end"]) * k, rel=1e-3)
        assert b["scanned"]["height_m"] == a["scanned"]["height_m"]  # 높이는 그대로
    for a, b in zip(r0["openings"], r1["openings"]):
        assert b["width_m"] == pytest.approx(a["width_m"] * k, rel=1e-3) and b["height_m"] == a["height_m"]
    # 맞은편 벽까지 거리도 비율대로 (집이 통째로 커진다)
    xs0 = [p[0] for w in r0["walls"] for p in (w["start"], w["end"])]
    xs1 = [p[0] for w in r1["walls"] for p in (w["start"], w["end"])]
    assert max(xs1) - min(xs1) == pytest.approx((max(xs0) - min(xs0)) * k, rel=1e-3)


def test_small_difference_needs_no_question(c, pid):
    w = room(c, pid)["walls"][0]
    assert measure(c, pid, w["wall_id"], round(w["scanned"]["length_m"] * 1.02, 3)).status_code == 200


def test_placed_lg_product_keeps_its_size_and_follows_the_ratio(c, pid):
    r0 = room(c, pid)
    xs = [p[0] for w in r0["walls"] for p in (w["start"], w["end"])]
    zs = [p[1] for w in r0["walls"] for p in (w["start"], w["end"])]
    cx, cz = (min(xs) + max(xs)) / 2, (min(zs) + max(zs)) / 2
    at = [cx + 1.0, cz]
    pl = c.post(f"/api/projects/{pid}/placements", json={"sku": FRIDGE, "center_xz": at, "yaw_rad": 0, "snap": False}).json()["placement"]
    w = r0["walls"][0]
    assert measure(c, pid, w["wall_id"], round(w["scanned"]["length_m"] * 1.2, 3)).status_code == 200
    now = next(x for x in c.get(f"/api/projects/{pid}").json()["scene_state"]["placements"] if x["placement_id"] == pl["placement_id"])
    assert now["size_m"] == pl["size_m"]  # LG 제품 크기는 카탈로그 그대로
    assert now["center_xz"][0] == pytest.approx(cx + 1.0 * 1.2, abs=0.01)
    assert now["center_xz"][1] == pytest.approx(cz, abs=0.01)


def test_clearing_the_measurement_puts_the_house_back(c, pid):
    r0 = room(c, pid)
    w = r0["walls"][0]
    assert measure(c, pid, w["wall_id"], round(w["scanned"]["length_m"] * 1.1, 3)).status_code == 200
    assert c.delete(f"/api/projects/{pid}/walls/{w['wall_id']}/measured").status_code == 200
    r2 = room(c, pid)
    for a, b in zip(r0["walls"], r2["walls"]):
        assert b["start"] == pytest.approx(a["start"], abs=1e-3) and b["end"] == pytest.approx(a["end"], abs=1e-3)
    assert all(x["measured"] is None for x in r2["walls"])


def test_measuring_a_second_wall_averages(c, pid):
    r0 = room(c, pid)
    a, b = r0["walls"][0], r0["walls"][1]
    measure(c, pid, a["wall_id"], round(a["scanned"]["length_m"] * 1.02, 3))
    measure(c, pid, b["wall_id"], round(b["scanned"]["length_m"] * 1.04, 3))
    k = (round(a["scanned"]["length_m"] * 1.02, 3) + round(b["scanned"]["length_m"] * 1.04, 3)) / (a["scanned"]["length_m"] + b["scanned"]["length_m"])
    r1 = room(c, pid)
    w3 = r1["walls"][2]
    assert math.dist(w3["start"], w3["end"]) == pytest.approx(math.dist(r0["walls"][2]["start"], r0["walls"][2]["end"]) * k, rel=2e-3)


def test_three_times_off_is_refused(c, pid):
    w = room(c, pid)["walls"][0]
    assert measure(c, pid, w["wall_id"], round(w["scanned"]["length_m"] * 3.5, 3), confirm=True).status_code == 422
