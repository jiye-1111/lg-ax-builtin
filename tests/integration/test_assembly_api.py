"""빌트인 설계안 API: 벽 하나 자동 채움(미리보기·확정) → 연속 상판·걸레받이 → 가전 교체 재조정 (docs/builtin-layout/PLAN.md)."""
import math

import pytest
from api import main
from core.service import Service
from fastapi.testclient import TestClient

REAL = main.config.ROOT / "data" / "samples" / "ugscan_2026-11-18.usdz"


@pytest.fixture
def svc(tmp_path):
    return Service(storage=tmp_path / "st")


@pytest.fixture
def c(svc):
    main.app.dependency_overrides[main.get_service] = lambda: svc
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()


@pytest.fixture
def pid(c):
    with open(REAL, "rb") as f:
        pid = c.post("/api/projects", files={"file": ("home.usdz", f)}, data={"scanned_by": "customer"}).json()["project_id"]
    c.put(f"/api/projects/{pid}/objects/hidden", json={"hidden": True})
    return pid


def walls_by_length(c, pid):
    room = c.get(f"/api/projects/{pid}/room").json()
    return sorted(room["walls"], key=lambda w: -math.dist(w["start"], w["end"]))


def fill_ok(c, pid, path="/assembly/autofill/preview", **body):
    """긴 벽부터 자동 채움이 되는 벽을 찾는다 (스캔 집마다 문·창 자리가 달라서)."""
    for w in walls_by_length(c, pid):
        r = c.post(f"/api/projects/{pid}{path}", json={"wall_id": w["wall_id"], **body})
        assert r.status_code == 200, r.text
        out = r.json()
        res = out.get("assembly_result", out)
        if res["ok"]:
            return w, out
    pytest.skip("이 스캔에는 일자형 자동 채움이 되는 벽이 없어요")


def pls(c, pid):
    return c.get(f"/api/projects/{pid}").json()["scene_state"]["placements"]


def test_old_project_has_no_assembly(c, pid):
    assert c.get(f"/api/projects/{pid}/assembly").json() == {"assembly": None}


def test_preview_fills_wall_and_saves_nothing(c, pid):
    before = pls(c, pid)
    w, pv = fill_ok(c, pid)
    assert pv["preview"] is True
    assert pls(c, pid) == before
    asm = pv["assembly"]
    assert asm["schema_version"] == 1 and asm["layout"] == "straight"
    ar = asm["runs"][0]
    assert ar["wall_id"] == w["wall_id"]
    assert ar["apps"]["fridges"][0]["recommended"] is True  # 기본 가전은 카탈로그 후보, 추천 제품으로 표시
    base = sorted((m for m in pv["plan"]["modules"] if m["tier"] == "base"), key=lambda m: m["s0"])
    for a, b in zip(base, base[1:]):
        assert b["s0"] == pytest.approx(a["s0"] + a["w"], abs=0.5)
    cts = ar["finishes"]["countertops"]
    assert cts and all(ct["box"]["size_m"][0] > 0.5 for ct in cts)
    # 세트 장마다 따로 그리던 상판은 숨기고 연속 상판으로 그린다
    cabs = [x for x in pv["scene_state"]["placements"] if (x.get("cab") or {}).get("asm")]
    assert cabs and all(x["cab"]["asm"]["counter"] for x in cabs)
    assert pv["run"]["modules"]


def test_confirm_saves_assembly_and_cabinets(c, pid):
    fill_ok(c, pid, path="/assembly/autofill")
    ss = c.get(f"/api/projects/{pid}").json()["scene_state"]
    asm = ss["kitchen_assembly"]
    rid = asm["runs"][0]["run_id"]
    assert any(r["run_id"] == rid for r in ss["cab_runs"])
    ids = {x["placement_id"] for x in ss["placements"]}
    assert all(cab["placement_id"] in ids for cab in asm["runs"][0]["cabinets"])
    assert c.get(f"/api/projects/{pid}/assembly").json()["assembly"]["assembly_id"] == asm["assembly_id"]
    # 만든 그대로 세트에서도 겹치지 않는다 (가전 장 측면 마감판만큼 외경이 커지는 것까지 계산에 넣었는지)
    rep = c.get(f"/api/projects/{pid}/runs/{rid}").json()
    bad = [i for i in rep["issues"] if i["code"] in ("row_overlap", "overlap", "past_wall", "blocks_door", "blocks_window",
                                                      "overlaps_placement", "front_line")]
    assert not bad, bad
    plan = {cb["placement_id"]: cb["w"] for cb in asm["runs"][0]["cabinets"]}
    for m in rep["modules"]:
        assert m["s1"] - m["s0"] == pytest.approx(plan[m["id"]], abs=0.5)


def test_editing_run_rebuilds_countertop(c, pid):
    w, _ = fill_ok(c, pid, path="/assembly/autofill")
    ss = c.get(f"/api/projects/{pid}").json()["scene_state"]
    ar = ss["kitchen_assembly"]["runs"][0]
    run = next(r for r in ss["cab_runs"] if r["run_id"] == ar["run_id"])
    store = [cb for cb in ar["cabinets"] if cb["type"] in ("storage", "prep") and cb["tier"] == "base"]
    if not store:
        pytest.skip("수납장이 없는 배치")
    gone = store[0]["placement_id"]
    rows = {t: [{"id": r["id"], "s_mm": r["s_mm"], "fill": r.get("fill", True)} for r in run["rows"][t] if r["id"] != gone]
            for t in ("base", "wall")}
    r = c.post(f"/api/projects/{pid}/runs", json={"run_id": run["run_id"], "wall_id": w["wall_id"], "absolute": True, "rows": rows})
    assert r.status_code == 200, r.text
    ar2 = c.get(f"/api/projects/{pid}/assembly").json()["assembly"]["runs"][0]
    assert gone not in {cb["placement_id"] for cb in ar2["cabinets"]}
    before = sum(ct["s1"] - ct["s0"] for ct in ar["finishes"]["countertops"])
    after = sum(ct["s1"] - ct["s0"] for ct in ar2["finishes"]["countertops"])
    assert after == pytest.approx(before - store[0]["w"], abs=1)  # 빠진 장만큼 상판이 끊긴다


def test_swap_smaller_fridge_readjusts_neighbours(c, pid):
    apps = {"fridges": [{"sku": "G646GBB031"}], "dishwasher": {"sku": "DUE6BGE"}, "cooktop": None}
    fill_ok(c, pid, path="/assembly/autofill", apps=apps, tall_side="l")
    ar = c.get(f"/api/projects/{pid}/assembly").json()["assembly"]["runs"][0]
    fr = next(cb for cb in ar["cabinets"] if cb["module_id"] == "fridge1")
    body = {"run_id": ar["run_id"], "slot_id": "slot_fridge1", "sku": "Z386GBB281"}
    pv = c.post(f"/api/projects/{pid}/assembly/swap/preview", json=body).json()
    assert pv["ok"], pv
    new = next(m for m in pv["plan"]["modules"] if m["key"] == "fridge1")
    assert new["w"] < fr["w"]  # 새 모델 공식 기준 폭으로
    assert "fridge1" in pv["changed"]

    def order(keys):
        return [k for k in keys if not k.startswith(("st", "fl", "up"))]
    assert order(m["key"] for m in sorted(pv["plan"]["modules"], key=lambda m: (m["tier"], m["s0"]))) == \
        order(cb["module_id"] for cb in sorted(ar["cabinets"], key=lambda m: (m["tier"], m["s0"])))  # 조합 순서는 그대로
    assert c.get(f"/api/projects/{pid}/assembly").json()["assembly"]["runs"][0]["apps"]["fridges"][0]["sku"] == "G646GBB031"
    done = c.post(f"/api/projects/{pid}/assembly/swap", json=body)
    assert done.status_code == 200, done.text
    ar2 = c.get(f"/api/projects/{pid}/assembly").json()["assembly"]["runs"][0]
    assert ar2["apps"]["fridges"][0]["sku"] == "Z386GBB281"
    app = [x for x in pls(c, pid) if x.get("sku") == "Z386GBB281"]
    assert len(app) == 1 and app[0].get("in_cab")
    assert not [x for x in pls(c, pid) if x.get("sku") == "G646GBB031"]  # 장과 같이 만든 예전 냉장고는 빠진다


def test_swap_rejects_wrong_category(c, pid):
    fill_ok(c, pid, path="/assembly/autofill")
    ar = c.get(f"/api/projects/{pid}/assembly").json()["assembly"]["runs"][0]
    r = c.post(f"/api/projects/{pid}/assembly/swap/preview",
               json={"run_id": ar["run_id"], "slot_id": "slot_fridge1", "sku": "DUE6BGE"})
    assert r.status_code == 422  # 이 앱의 잘못된 요청(Invalid)은 422


def test_failed_fill_changes_nothing(c, pid):
    before = pls(c, pid)
    for w in walls_by_length(c, pid)[::-1]:
        out = c.post(f"/api/projects/{pid}/assembly/autofill", json={"wall_id": w["wall_id"]}).json()
        if out.get("ok") is False:
            assert out["plan"]["issues"]
            assert pls(c, pid) == before
            return
        break
