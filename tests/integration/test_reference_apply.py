"""같은 레퍼런스를 크기·구조가 다른 집에 적용하면 집마다 맞는 결과가 다르게 나오는지 (복제가 아니라 변환). AI 호출 없음."""
import importlib.util
from pathlib import Path

import pytest
from api import main
from core.service import Service
from fastapi.testclient import TestClient

# 여러 크기 집은 test_spaces_builtin.py와 같은 것을 쓴다
_spec = importlib.util.spec_from_file_location("spaces_builtin", Path(__file__).with_name("test_spaces_builtin.py"))
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
SPACES = _mod.SPACES


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    svc = Service(storage=tmp_path_factory.mktemp("st") / "st")
    main.app.dependency_overrides[main.get_service] = lambda: svc
    c = TestClient(main.app)
    pids = {k: svc.create_project_from_plan(b"x", f"{k}.png", name=k, reader=lambda *a, plan=v: plan)["project_id"]
            for k, v in SPACES.items() if k != "tiny"}
    yield c, pids
    main.app.dependency_overrides.clear()


def test_reference_list_and_analyzer_status(env):
    c, _ = env
    r = c.get("/api/references").json()
    assert len(r["references"]) == 5
    assert r["analyzer"]["chat_can_see_images"] is False
    assert "available" in r["analyzer"] and "key" not in str(r["analyzer"]).lower()


@pytest.mark.parametrize("ref", ["ref_3", "ref_2", "ref_5"])
def test_same_reference_differs_by_home_and_never_forces_island(env, ref):
    c, pids = env
    got = {}
    for k, pid in pids.items():
        r = c.post(f"/api/projects/{pid}/assembly/reference/preview", json={"reference_id": ref}).json()
        assert r["ok"], (k, r)
        got[k] = r
        if k == "narrow":
            assert r["layout"] == "straight"  # 좁은 집은 일자형으로 바꾼다
            assert not any("아일랜드" == x for x in r["report"]["applied"])
        rep = r["report"]
        assert rep["applied"] and isinstance(rep["changed"], list) and isinstance(rep["excluded"], list)
    assert len({(g["layout"], str(g["spec"]["walls"])) for g in got.values()}) >= 3  # 집마다 다른 결과


def test_island_reference_keeps_style_in_narrow_home(env):
    c, pids = env
    r = c.post(f"/api/projects/{pids['narrow']}/assembly/reference/preview", json={"reference_id": "ref_3"}).json()
    assert any(x.startswith("아일랜드") for x in r["report"]["excluded"])
    from recommender.cabinet import palette
    from recommender.style_ref import builtin, finishes_for
    want = finishes_for(next(x for x in builtin() if x.referenceId == "ref_3"), palette())["front"]["id"]
    assert r["finish"].get("front") == want  # 레퍼런스 무광 토프는 아일랜드를 빼도 그대로 가져온다
    ids = {cb["placement_id"] for run in r["scene_state"]["kitchen_assembly"]["runs"] for cb in run["cabinets"]}
    fronts = {x["cab"]["finish"]["front"] for x in r["scene_state"]["placements"] if x["placement_id"] in ids and x.get("cab")}
    assert fronts == {want}


def test_apply_saves_reference_report_and_bad_analysis_is_refused(env):
    c, pids = env
    pid = pids["wide"]
    r = c.post(f"/api/projects/{pid}/assembly/reference", json={"reference_id": "ref_4"})
    assert r.status_code == 200, r.text
    asm = c.get(f"/api/projects/{pid}/assembly").json()["assembly"]
    assert asm["reference"]["id"] == "ref_4" and asm["reference"]["report"]["applied"]
    bad = c.post(f"/api/projects/{pid}/assembly/reference/preview", json={"analysis": {"referenceId": "u", "title": "t", "width_mm": 3000}})
    assert bad.status_code == 422  # 스키마 밖 값(치수)은 받지 않는다
    # 규칙 추천은 레퍼런스·하우니와 상관없이 그대로
    assert c.post(f"/api/projects/{pid}/assembly/candidates", json={}).json()["candidates"]
