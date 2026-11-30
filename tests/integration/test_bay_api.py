"""가전 기준 맞춤장: 놓은 가전을 장으로 감싸기 → 미리보기 → 앞면 맞추기 → 적용·취소 → 다시 읽기 (docs/specs/appliance-bay.md).

장 치수·옆 장 구성은 테스트용 모의 배치다. 기준은 install_rules.json의 G646GBB341·DUE6BGL1E 규칙.
"""
import math

import pytest
from api import main
from core.service import Service
from fastapi.testclient import TestClient

REAL = main.config.ROOT / "data" / "samples" / "ugscan_2026-11-18.usdz"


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


def pls(c, pid):
    return c.get(f"/api/projects/{pid}").json()["scene_state"]["placements"]


def local(x, ref):
    """ref 장 기준 (오른쪽 mm, 앞 mm)."""
    yaw = ref["yaw_rad"]
    u, f = (math.cos(yaw - math.pi / 2), math.sin(yaw - math.pi / 2)), (math.cos(yaw), math.sin(yaw))
    dx, dz = x["center_xz"][0] - ref["center_xz"][0], x["center_xz"][1] - ref["center_xz"][1]
    return (dx * u[0] + dz * u[1]) * 1000, (dx * f[0] + dz * f[1]) * 1000


def placed_fridge(c, pid, sku="G646GBB341"):
    fr = c.post(f"/api/projects/{pid}/auto-place", json={"sku": sku})
    assert fr.status_code == 200, fr.text
    return fr.json()["placement"]


def wrap(c, pid, fr, left=(), right=(), confirm=False, **more):
    rows = {"base": [*({"preset": p} for p in left), {"preset": "bay_fridge", "app": {"id": fr["placement_id"]}},
                     *({"preset": p} for p in right)], "wall": []}
    body = {"wall_id": fr["wall_id"], "room": "kitchen", "rows": rows, "anchor_app": fr["placement_id"], **more}
    r = c.post(f"/api/projects/{pid}/runs" if confirm else f"/api/projects/{pid}/runs/preview", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def bay_of(ss):
    cab = next(x for x in ss["placements"] if (x.get("cab") or {}).get("kind") == "fridge")
    app = next(x for x in ss["placements"] if x.get("in_cab") == cab["placement_id"])
    return cab, app


def test_wrap_keeps_one_fridge_inner_from_rule_and_flush_front(c, pid):
    fr = placed_fridge(c, pid)
    rep = wrap(c, pid, fr)
    cab, app = bay_of(rep["scene_state"])
    assert sum(1 for x in rep["scene_state"]["placements"] if x["sku"] == "G646GBB341") == 1
    assert app["placement_id"] == fr["placement_id"] and app["size_m"] == pytest.approx([0.914, 1.86, 0.709])  # 크기는 그대로
    chk = cab["cab_check"]
    rv = chk["review"]
    assert rv["model"] == "G646GBB341" and rv["geometry"]["inner_mm"] == {"w": 919, "h": 1869, "d": 720}
    assert cab["cab"]["outer_mm"] == {"w": 955, "h": 2269, "d": 720}   # 919 + 18 + 18 · 1869 + 위 400
    # 3D 자리 = 판정 그림 값: 가운데, 닫힌 도어 앞면이 장 앞면과 같다
    du, df = local(app, cab)
    assert du == pytest.approx(0, abs=0.5)
    assert df + 709 / 2 == pytest.approx(720 / 2, abs=0.5)
    # 원래 놓은 자리에서 옆으로는 안 움직이고(기준 가전), 앞뒤로 움직인 만큼 알려 준다
    mv = rv["moved_mm"]
    assert abs(mv["lateral"]) <= 1 and mv["front"] is not None
    mod = next(m for m in rep["modules"] if m["kind"] == "fridge")
    assert mod["bay"]["verdict"] == chk["verdict"] == "conditional"
    # 미리보기는 저장하지 않는다 (취소하면 원래 배치)
    saved = next(x for x in pls(c, pid) if x["placement_id"] == fr["placement_id"])
    assert not saved.get("in_cab") and saved["center_xz"] == fr["center_xz"]


def test_confirm_and_reload_keeps_dims_link_and_finish(c, pid):
    fr = placed_fridge(c, pid)
    rows_fin = {"front": "sage_matte"}
    rep = wrap(c, pid, fr, right=("tall_pantry",), confirm=True)
    rid = rep["run"]["run"]["run_id"]
    again = c.get(f"/api/projects/{pid}/runs/{rid}").json()
    mod = next(m for m in again["modules"] if m["kind"] == "fridge")
    assert mod["app"]["id"] == fr["placement_id"] and mod["app"]["cab_made"] is False
    assert mod["bay"]["geometry"]["inner_mm"]["w"] == 919
    # 장 마감을 바꿔도 연결·치수가 그대로
    cab = next(x for x in pls(c, pid) if x["placement_id"] == mod["id"])
    r = c.patch(f"/api/projects/{pid}/cabinets/{cab['placement_id']}", json={"finish": rows_fin})
    assert r.status_code == 200, r.text
    cab2, app2 = bay_of(c.get(f"/api/projects/{pid}").json()["scene_state"])
    assert cab2["cab"]["finish"]["front"] == "sage_matte" and app2["placement_id"] == fr["placement_id"]
    assert cab2["cab"]["outer_mm"]["w"] == 955


def test_align_front_then_pantry_handle_blocks_door(c, pid):
    fr = placed_fridge(c, pid)
    plain = wrap(c, pid, fr, right=("tall_pantry",))
    cab, _ = bay_of(plain["scene_state"])
    items = {i["code"]: i for g in cab["cab_check"]["review"]["groups"] for i in g["items"]}
    assert items["front_r"]["verdict"] == "conditional" and items["front_r"]["have_mm"] == -120  # 팬트리 600 깊이
    assert items["door_r"]["verdict"] == "fit"   # 팬트리 손잡이가 문 앞면 뒤에 있다
    al = wrap(c, pid, fr, right=("tall_pantry",), align_front=True)
    cab, _ = bay_of(al["scene_state"])
    items = {i["code"]: i for g in cab["cab_check"]["review"]["groups"] for i in g["items"]}
    assert items["front_r"]["verdict"] == "fit"
    # 앞면을 맞추니 팬트리 손잡이(왼쪽 끝에서 40 mm)가 110° 열림 범위(135 mm) 안에 들어온다
    assert items["door_r"]["verdict"] == "no_fit" and "손잡이" in items["door_r"]["note"]
    assert any("앞면" in n for n in al["notes"])
    pantry = next(x for x in al["scene_state"]["placements"] if (x.get("cab") or {}).get("kind") == "tall")
    assert pantry["cab"]["outer_mm"]["d"] == 720


def test_existing_cabinet_measured_values_survive_appliance_change(c, pid):
    fr = placed_fridge(c, pid)
    rows = {"base": [{"preset": "bay_fridge", "mode": "existing", "measured_mm": {"w": 925, "h": 1880, "d": None},
                      "app": {"id": fr["placement_id"]}}], "wall": []}
    r = c.post(f"/api/projects/{pid}/runs", json={"wall_id": fr["wall_id"], "rows": rows, "anchor_app": fr["placement_id"]})
    assert r.status_code == 200, r.text
    cab, _ = bay_of(c.get(f"/api/projects/{pid}").json()["scene_state"])
    rv = cab["cab_check"]["review"]
    assert rv["verdict"] == "unknown" and rv["propose_mm"] is None
    # 가전을 다른 모델로 바꿔도 실측은 그대로 (규칙 없는 모델은 공식 판정 없음)
    r = c.put(f"/api/projects/{pid}/cabinets/{cab['placement_id']}/appliance", json={"sku": "G646GBB031", "resize": True})
    assert r.status_code == 200, r.text
    cab2 = r.json()["placement"]
    assert cab2["cab"]["measured_mm"] == {"w": 925, "h": 1880, "d": None}


def test_unsupported_model_gets_no_build_dims(c, pid):
    fr = placed_fridge(c, pid, sku="G646SVV091")   # 이 모델은 schema 2 규칙이 없다
    rep = wrap(c, pid, fr)
    mod = next(m for m in rep["modules"] if m["kind"] == "fridge")
    assert mod["bay"] is None
    assert mod["dims_role"] == "start"   # 시작값일 뿐, 제작 치수 제안이 아니다
    assert rep["fit"][0]["verdict"] == "unknown"


def test_dishwasher_in_ikea_style_run_flags_low_toe_kick(c, pid):
    room = c.get(f"/api/projects/{pid}/room").json()
    w = max(room["walls"], key=lambda w: math.dist(w["start"], w["end"]))
    rows = {"base": [{"preset": "sink_800"}, {"preset": "bay_dishwasher", "app": {"sku": "DUE6BGL1E"}}, {"preset": "base_door"}], "wall": []}
    r = c.post(f"/api/projects/{pid}/runs/preview", json={"wall_id": w["wall_id"], "rows": rows})
    assert r.status_code == 200, r.text
    rep = r.json()
    dw = next(x for x in rep["scene_state"]["placements"] if (x.get("cab") or {}).get("kind") == "dishwasher")
    rv = dw["cab_check"]["review"]
    items = {i["code"]: i for g in rv["groups"] for i in g["items"]}
    assert rv["geometry"]["inner_mm"]["w"] == 603
    assert items["toe_kick"]["verdict"] == "no_fit" and items["toe_kick"]["have_mm"] == 80   # 옆 하부장 걸레받이 80
    assert items["side_fix"]["verdict"] == "fit"
    assert rv["verdict"] == "no_fit"
