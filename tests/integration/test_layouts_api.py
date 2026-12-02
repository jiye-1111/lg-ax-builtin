"""기본 조합 추천 API (docs/builtin-layout/PLAN.md Phase 3): AI 없이 후보 생성 → 미리보기(저장 안 함) → 적용(독립 저장)."""
import pytest
from api import main
from core.service import Service
from fastapi.testclient import TestClient
from recommender.layout_score import signature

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


@pytest.fixture
def cands(c, pid):
    r = c.post(f"/api/projects/{pid}/assembly/candidates", json={})
    assert r.status_code == 200, r.text
    return r.json()


def pls(c, pid):
    return c.get(f"/api/projects/{pid}").json()["scene_state"]["placements"]


def test_candidates_without_ai_are_distinct_and_valid(c, pid, cands):
    got = cands["candidates"]
    assert 1 <= len(got) <= 4
    assert cands["valid"] >= len(got)
    if len(got) < 3:
        assert cands["note"]  # 모자라면 있는 만큼만, 그렇다고 알린다
    assert len({signature(x["spec"]) for x in got}) == len(got)  # 같은 구조 중복 없음
    for x in got:
        assert x["score"]["parts"]["keep"] is None  # 설비를 모르면 구조 유지 점수 없음
        assert x["score"]["total"] is not None and 0 <= x["score"]["total"] <= 100
        assert x["type_ko"] and x["layout_ko"]
    assert {x["type"] for x in got} <= {"balanced", "storage", "counter", "open"}
    again = c.post(f"/api/projects/{pid}/assembly/candidates", json={}).json()
    assert [x["id"] for x in again["candidates"]] == [x["id"] for x in got]  # 같은 집이면 같은 결과


def test_no_combo_because_of_scanned_furniture_says_what_to_do(c):
    with open(REAL, "rb") as f:  # 스캔 가구를 숨기지 않은 집 (고객이 처음 여는 그대로)
        pid = c.post("/api/projects", files={"file": ("home.usdz", f)}, data={"scanned_by": "customer"}).json()["project_id"]
    r = c.post(f"/api/projects/{pid}/assembly/candidates", json={}).json()
    if r["candidates"]:
        pytest.skip("이 스캔은 가구가 있어도 조합이 나와요")
    assert "가구 치우기" in r["note"]


def test_preview_saves_nothing_and_apply_saves_independent_design(c, pid, cands):
    best = cands["candidates"][0]
    before = pls(c, pid)
    pv = c.post(f"/api/projects/{pid}/assembly/candidates/preview", json={"spec": best["spec"]})
    assert pv.status_code == 200, pv.text
    assert pv.json()["ok"] and pv.json()["preview"]
    assert pls(c, pid) == before
    r = c.post(f"/api/projects/{pid}/assembly/candidates/apply", json={"spec": best["spec"]})
    assert r.status_code == 200, r.text
    ss = c.get(f"/api/projects/{pid}").json()["scene_state"]
    asm = ss["kitchen_assembly"]
    assert asm["layout"] == best["layout"] and asm["status"] == "applied"
    assert len(asm["runs"]) == len(best["spec"]["walls"])
    ids = {x["placement_id"] for x in ss["placements"]}
    assert not any(i.startswith("new") or i == "asm_island" for i in ids)  # 임시 id가 남지 않는다
    assert not any(r["run_id"].startswith("run_new") for r in ss["cab_runs"])
    for ar in asm["runs"]:
        assert all(cb["placement_id"] in ids for cb in ar["cabinets"])
        rep = c.get(f"/api/projects/{pid}/runs/{ar['run_id']}").json()
        assert not [i for i in rep["issues"] if i["level"] == "no"]


def test_multi_wall_layout_when_house_allows(c, pid, cands):
    multi = [x for x in cands["candidates"] if x["layout"] in ("l", "u", "galley")]
    if not multi:
        pytest.skip("이 스캔에서는 여러 벽 조합이 유효하지 않았어요")
    pv = c.post(f"/api/projects/{pid}/assembly/candidates/preview", json={"spec": multi[0]["spec"]}).json()
    runs = pv["scene_state"]["cab_runs"]
    assert len({r["run_id"] for r in runs}) == len(runs)  # 벽마다 다른 세트 (미리보기 id가 겹치지 않는다)
