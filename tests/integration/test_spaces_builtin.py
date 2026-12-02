"""여러 크기·구조의 집에서 빌트인 조합이 실제로 달라지는지 (특정 샘플 집에 맞춘 하드코딩이 아닌지).

도면 읽기(AI) 없이 벽·문·창을 직접 넣어 집을 만든다 (tests/e2e/make_rooms_home.py와 같은 방법). 단위 mm.
그리고 모듈 편집(폭·종류·삭제·잠금), 전체 색, 되돌리기·다시 하기.
"""
import pytest
from api import main
from core.service import Service
from fastapi.testclient import TestClient
from worker.plan_room import PlanOpening, PlanRead, PlanWall


def rect(w, d, ops):
    walls = [PlanWall(x1=0, y1=0, x2=w, y2=0, exterior=True), PlanWall(x1=w, y1=0, x2=w, y2=d, exterior=True),
             PlanWall(x1=w, y1=d, x2=0, y2=d, exterior=True), PlanWall(x1=0, y1=d, x2=0, y2=0, exterior=True)]
    return PlanRead(readable=True, scale_from="dimensions", walls=walls, openings=[PlanOpening(**o) for o in ops])


SPACES = {
    # 좁은 일자형: 마주 보는 벽 사이 2 m (11자·아일랜드·반도형이 안 된다), 짧은 벽에 문
    "narrow": rect(4500, 2000, [{"type": "door", "wall": 3, "offset_mm": 500, "width_mm": 900}]),
    # 아주 작은 방: 냉장고·싱크·조리기기를 한 벽에 다 둘 자리가 없다 → 억지로 만들지 않는다
    "tiny": rect(2800, 1800, [{"type": "door", "wall": 3, "offset_mm": 450, "width_mm": 900}]),
    # 중간 주방: 3.8 × 3.0, 문은 긴 벽 끝
    "mid": rect(3800, 3000, [{"type": "door", "wall": 2, "offset_mm": 200, "width_mm": 900}]),
    # 넓은 주방: 6.0 × 4.5 (아일랜드가 들어갈 만함), 창 하나
    "wide": rect(6000, 4500, [{"type": "door", "wall": 3, "offset_mm": 300, "width_mm": 900},
                              {"type": "window", "wall": 0, "offset_mm": 2000, "width_mm": 1500}]),
    # 정사각 3.2 × 3.2, 문은 한 벽 가운데
    "square": rect(3200, 3200, [{"type": "door", "wall": 2, "offset_mm": 1150, "width_mm": 900}]),
}


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    svc = Service(storage=tmp_path_factory.mktemp("st") / "st")
    main.app.dependency_overrides[main.get_service] = lambda: svc
    c = TestClient(main.app)
    pids = {k: svc.create_project_from_plan(b"x", f"{k}.png", name=k, reader=lambda *a, plan=v: plan)["project_id"] for k, v in SPACES.items()}
    cands = {k: c.post(f"/api/projects/{pid}/assembly/candidates", json={}).json() for k, pid in pids.items()}
    yield c, pids, cands
    main.app.dependency_overrides.clear()


def test_every_space_gets_combos_without_ai(env):
    _c, _p, cands = env
    for k, r in cands.items():
        if k == "tiny":
            assert r["candidates"] == [] and r["note"]  # 안 되면 안 된다고만 (불가능한 조합을 만들지 않는다)
            continue
        assert r["candidates"], (k, r)
        assert 1 <= len(r["candidates"]) <= 4


def test_layouts_follow_the_space(env):
    _c, _p, cands = env
    narrow, wide = set(cands["narrow"]["valid_layouts"]), set(cands["wide"]["valid_layouts"])
    assert not narrow & {"island", "galley", "peninsula"}, narrow  # 좁은 집에 억지로 만들지 않는다
    assert "island" in wide, wide  # 넓은 집에서는 아일랜드가 된다
    assert len({tuple(r["valid_layouts"]) for r in cands.values()}) >= 3, {k: r["valid_layouts"] for k, r in cands.items()}
    tops = {k: [(w["wall_id"], tuple(round(m["w"]) for m in w["modules"])) for w in r["candidates"][0]["walls"]]
            for k, r in cands.items() if r["candidates"]}
    assert len({str(v) for v in tops.values()}) == len(tops)  # 첫 추천 구성도 집마다 다르다


def test_recommendations_differ_by_structure_not_colour(env):
    _c, _p, cands = env
    for r in cands.values():
        sigs = {(x["layout"], str([(w["wall_id"], sorted(w["roles"]), w.get("tall_side")) for w in x["spec"]["walls"]]),
                 bool(x["island"]), bool(x["spec"].get("pantry"))) for x in r["candidates"]}
        assert len(sigs) == len(r["candidates"])


def test_module_resize_replace_delete_lock_finish_undo(env):
    c, pids, cands = env
    pid = pids["wide"]
    best = cands["wide"]["candidates"][0]
    assert c.post(f"/api/projects/{pid}/assembly/candidates/apply", json={"spec": best["spec"]}).status_code == 200
    runs = c.get(f"/api/projects/{pid}/assembly").json()["assembly"]["runs"]
    ar = max(runs, key=lambda r: sum(1 for cb in r["cabinets"] if cb["tier"] == "base" and cb["variable"]))
    base = sorted((cb for cb in ar["cabinets"] if cb["tier"] == "base"), key=lambda cb: cb["s0"])
    var = [cb for cb in base if cb["variable"]]
    assert len(var) >= 2, base
    a = var[0]
    total = sum(cb["w"] for cb in base)
    want = a["w"] - 100 if a["w"] - 100 >= a["min_w"] else a["w"] + 100
    r = c.post(f"/api/projects/{pid}/assembly/module", json={"run_id": ar["run_id"], "placement_id": a["placement_id"], "action": "resize", "w": want})
    assert r.status_code == 200, r.text
    ar2 = next(r for r in c.get(f"/api/projects/{pid}/assembly").json()["assembly"]["runs"] if r["run_id"] == ar["run_id"])
    base2 = sorted((cb for cb in ar2["cabinets"] if cb["tier"] == "base"), key=lambda cb: cb["s0"])
    assert next(cb for cb in base2 if cb["placement_id"] == a["placement_id"])["w"] == pytest.approx(want)
    assert sum(cb["w"] for cb in base2) == pytest.approx(total, abs=1)  # 옆 장이 맞춰서 줄 길이 그대로
    for x, y in zip(base2, base2[1:]):
        assert y["s0"] == pytest.approx(x["s0"] + x["w"], abs=1)  # 빈틈·겹침 없음
    assert ar2["finishes"]["countertops"]
    # 잠금: 잠근 장은 고치지 않는다
    assert c.post(f"/api/projects/{pid}/assembly/module", json={"run_id": ar["run_id"], "placement_id": a["placement_id"], "action": "lock"}).status_code == 200
    r = c.post(f"/api/projects/{pid}/assembly/module", json={"run_id": ar["run_id"], "placement_id": a["placement_id"], "action": "resize", "w": a["w"]})
    assert r.status_code == 422
    # 종류 바꾸기 (폭 그대로)
    b = next(cb for cb in base2 if cb["variable"] and cb["placement_id"] != a["placement_id"])
    r = c.post(f"/api/projects/{pid}/assembly/module", json={"run_id": ar["run_id"], "placement_id": b["placement_id"], "action": "replace", "preset": "base_drawer3"})
    assert r.status_code == 200, r.text
    x = next(x for x in c.get(f"/api/projects/{pid}").json()["scene_state"]["placements"] if x["placement_id"] == b["placement_id"])
    assert x["cab"]["preset"] == "base_drawer3" and x["cab"]["outer_mm"]["w"] == pytest.approx(b["w"])
    # 전체 색
    assert c.post(f"/api/projects/{pid}/assembly/finish", json={"front": "beige_matte"}).status_code == 200
    asm = c.get(f"/api/projects/{pid}/assembly").json()["assembly"]
    ids = {cb["placement_id"] for run in asm["runs"] for cb in run["cabinets"]}
    pl = [x for x in c.get(f"/api/projects/{pid}").json()["scene_state"]["placements"] if x["placement_id"] in ids]
    assert pl and all(x["cab"]["finish"]["front"] == "beige_matte" for x in pl)
    # 삭제 후 옆 장 넓혀 채우기 (못 하면 바꾸지 않고 422)
    cur = next(r for r in asm["runs"] if r["run_id"] == ar["run_id"])
    d = next((cb for cb in sorted(cur["cabinets"], key=lambda cb: cb["s0"]) if cb["tier"] == "base" and cb["variable"]
              and cb["placement_id"] != a["placement_id"] and cb["w"] <= 600), None)
    if d:
        r = c.post(f"/api/projects/{pid}/assembly/module", json={"run_id": ar["run_id"], "placement_id": d["placement_id"], "action": "delete", "mode": "expand"})
        assert r.status_code in (200, 422), r.text
        if r.status_code == 200:
            cur2 = next(r for r in c.get(f"/api/projects/{pid}/assembly").json()["assembly"]["runs"] if r["run_id"] == ar["run_id"])
            assert d["placement_id"] not in {cb["placement_id"] for cb in cur2["cabinets"]}
            assert next(cb for cb in cur2["cabinets"] if cb["placement_id"] == a["placement_id"])["w"] == pytest.approx(want)  # 잠근 장은 그대로
    # 되돌리기 → 다시 하기
    before = [x["placement_id"] for x in c.get(f"/api/projects/{pid}").json()["scene_state"]["placements"]]
    before_ss = c.get(f"/api/projects/{pid}").json()["scene_state"]["placements"]
    assert c.post(f"/api/projects/{pid}/assembly/undo").status_code == 200
    assert c.get(f"/api/projects/{pid}").json()["scene_state"]["placements"] != before_ss
    assert c.post(f"/api/projects/{pid}/assembly/redo").status_code == 200
    assert [x["placement_id"] for x in c.get(f"/api/projects/{pid}").json()["scene_state"]["placements"]] == before


def test_swap_on_multi_wall_layout_keeps_wall_roles(env):
    """ㄷ자·ㄱ자 조합의 냉장고 벽에서 냉장고를 바꿔도 그 벽은 냉장고 줄로 남는다 (벽별 역할·코너 설정을 잃지 않는다)."""
    c, pids, cands = env
    pid = pids["square"]
    multi = next((x for x in cands["square"]["candidates"] if x["layout"] in ("u", "l")), None)
    if multi is None:
        pytest.skip("여러 벽 조합이 없어요")
    assert c.post(f"/api/projects/{pid}/assembly/candidates/apply", json={"spec": multi["spec"]}).status_code == 200
    runs = c.get(f"/api/projects/{pid}/assembly").json()["assembly"]["runs"]
    fr = next(r for r in runs if any(s["slot_id"] == "slot_fridge1" for s in r["slots"]))
    assert fr["fill_spec"]["roles"] == next(w for w in multi["spec"]["walls"] if w["wall_id"] == fr["wall_id"])["roles"]
    pv = c.post(f"/api/projects/{pid}/assembly/swap/preview", json={"run_id": fr["run_id"], "slot_id": "slot_fridge1", "sku": "Z386GBB281"}).json()
    assert pv["ok"], pv.get("plan", {}).get("issues")
    roles = {m["role"] for m in pv["plan"]["modules"] if m["tier"] == "base"}
    assert "sink" not in roles and "cooktop" not in roles  # 냉장고 벽은 그대로 냉장고 벽


def test_candidates_still_work_after_a_design_is_applied(env):
    """조합을 하나 적용한 집에서 다시 추천을 받아도, 지금 설계안을 장애물로 보지 않고 다시 만든다."""
    c, pids, cands = env
    pid = pids["mid"]
    assert c.post(f"/api/projects/{pid}/assembly/candidates/apply", json={"spec": cands["mid"]["candidates"][0]["spec"]}).status_code == 200
    again = c.post(f"/api/projects/{pid}/assembly/candidates", json={}).json()
    assert again["candidates"], again
    assert [x["id"] for x in again["candidates"]] == [x["id"] for x in cands["mid"]["candidates"]]  # 같은 집이면 같은 추천


def test_storage_candidate_adds_pantry_next_to_fridge(env):
    _c, _p, cands = env
    with_pantry = [x for r in cands.values() for x in r["candidates"] if x["spec"].get("pantry")]
    if not with_pantry:
        pytest.skip("어느 집에서도 팬트리 후보가 고르지 않았어요")
    roles = [m["role"] for w in with_pantry[0]["walls"] for m in w["modules"] if m["tier"] == "base"]
    assert roles.count("tall") >= 2  # 냉장고장 + 팬트리
