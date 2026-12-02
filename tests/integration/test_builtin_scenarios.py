"""Phase 6 고객 시나리오 A~F (docs/builtin-layout/PROGRESS.md 최종 검증). 고객이 누르는 순서대로 API를 부른다. AI 호출 없음.

A 좁은 일자형 → 기본 추천 → 고르기 → 냉장고 교체 → 장·상판 재조정
B ㄱ자형 → 천장까지 → 팬트리 → 유리장 → 전체 색 → 상판·코너 유지
C 아일랜드 레퍼런스 → 좁은 주방 → 구조 변환, 아일랜드 제외, 디자인 유지
D 설치 공간이 모자란 냉장고 → 여유 공간 유지, 불가/확인 필요 표시
E 추천 적용 → 직접 수정 → 다른 조합 미리보기 → 수정 유지 → 다시 읽기
F AI 키 없음 → 기본 추천·직접 편집·기본 레퍼런스 정상
"""
import importlib.util
from pathlib import Path

import pytest
from api import main
from core.service import Service
from fastapi.testclient import TestClient

_spec = importlib.util.spec_from_file_location("spaces_builtin", Path(__file__).with_name("test_spaces_builtin.py"))
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
SPACES = _mod.SPACES


@pytest.fixture
def env(tmp_path):
    svc = Service(storage=tmp_path / "st")
    main.app.dependency_overrides[main.get_service] = lambda: svc
    c = TestClient(main.app)

    def home(name):
        return svc.create_project_from_plan(b"x", f"{name}.png", name=name, reader=lambda *a, plan=SPACES[name]: plan)["project_id"]
    yield c, home
    main.app.dependency_overrides.clear()


def asm(c, pid):
    return c.get(f"/api/projects/{pid}/assembly").json()["assembly"]


def base_row(run):
    return sorted((cb for cb in run["cabinets"] if cb["tier"] == "base"), key=lambda cb: cb["s0"])


def contiguous(run):
    row = base_row(run)
    return all(abs(b["s0"] - (a["s0"] + a["w"])) <= 1 for a, b in zip(row, row[1:]))


def test_A_narrow_straight_pick_and_swap_fridge(env):
    c, home = env
    pid = home("narrow")
    r = c.post(f"/api/projects/{pid}/assembly/candidates", json={}).json()
    assert r["candidates"] and all(x["layout"] == "straight" for x in r["candidates"])
    assert c.post(f"/api/projects/{pid}/assembly/candidates/apply", json={"spec": r["candidates"][0]["spec"]}).status_code == 200
    run = asm(c, pid)["runs"][0]
    before_ct = run["finishes"]["countertops"]
    fr = next(cb for cb in run["cabinets"] if cb["module_id"] == "fridge1")
    out = c.post(f"/api/projects/{pid}/assembly/swap", json={"run_id": run["run_id"], "slot_id": "slot_fridge1", "sku": "Z386GBB281"})
    assert out.status_code == 200 and out.json()["assembly_result"]["ok"], out.text
    run2 = asm(c, pid)["runs"][0]
    fr2 = next(cb for cb in run2["cabinets"] if cb["module_id"] == "fridge1")
    assert fr2["w"] < fr["w"]  # 새 모델 공식 기준 폭
    assert contiguous(run2)  # 빈틈 없이 옆 장이 맞춤
    ct2 = run2["finishes"]["countertops"]
    assert sum(x["s1"] - x["s0"] for x in ct2) > sum(x["s1"] - x["s0"] for x in before_ct)  # 냉장고가 좁아진 만큼 상판이 길어짐
    assert out.json()["assembly_result"]["changed"]


def test_B_l_shape_ceiling_pantry_to_glass_colour_keeps_counter_and_corner(env):
    c, home = env
    pid = home("mid")
    r = c.post(f"/api/projects/{pid}/assembly/candidates", json={}).json()
    lspec = next(x["spec"] for x in r["candidates"] if x["layout"] == "l")
    res = c.post(f"/api/projects/{pid}/assembly/candidates/apply", json={"spec": {**lspec, "pantry": True}})
    assert res.status_code == 200, res.text
    # 편집기에서 '천장 2,400 mm가 맞아요'를 누르고 저장 (고객 순서 그대로): 설계안 상부장이 천장까지 다시 맞춰진다
    a0 = asm(c, pid)
    run0 = next(x for x in c.get(f"/api/projects/{pid}").json()["scene_state"]["cab_runs"] if x["run_id"] == a0["runs"][0]["run_id"])
    rows = {t: [{"id": rw["id"], "s_mm": rw["s_mm"], "fill": rw.get("fill", True)} for rw in run0["rows"][t]] for t in ("base", "wall")}
    ok = c.post(f"/api/projects/{pid}/runs", json={"run_id": run0["run_id"], "wall_id": run0["wall_id"], "absolute": True,
                                                   "kitchen": {"ceiling_mm": 2400}, "rows": rows})
    assert ok.status_code == 200, ok.text
    a = asm(c, pid)
    assert a["layout"] == "l" and len(a["runs"]) == 2
    ss = c.get(f"/api/projects/{pid}").json()["scene_state"]
    by = {x["placement_id"]: x for x in ss["placements"]}
    ups = [by[cb["placement_id"]] for r_ in a["runs"] for cb in r_["cabinets"] if cb["type"] == "upper"]
    assert ups and all(x["cab"]["outer_mm"]["h"] + x["cab"]["base_mm"] + (x["cab"].get("top_fill_mm") or 0) == pytest.approx(2400, abs=1)
                       for x in ups)  # 천장까지 (장 + 마감판)
    pantry = next(cb for r_ in a["runs"] for cb in r_["cabinets"] if cb.get("preset") == "tall_pantry")
    runp = next(r_ for r_ in a["runs"] if any(cb["placement_id"] == pantry["placement_id"] for cb in r_["cabinets"]))
    fridge_h = next(by[cb["placement_id"]]["cab"]["outer_mm"]["h"] for cb in runp["cabinets"] if cb["kind"] == "fridge")
    assert by[pantry["placement_id"]]["cab"]["outer_mm"]["h"] == pytest.approx(fridge_h)  # 키큰장 블록 윗면도 한 줄 (배포 사이트: 팬트리 2,280·냉장고장 2,269)
    out = c.post(f"/api/projects/{pid}/assembly/module", json={"run_id": runp["run_id"], "placement_id": pantry["placement_id"],
                                                                "action": "replace", "preset": "tall_glass"})
    assert out.status_code == 200, out.text
    assert c.post(f"/api/projects/{pid}/assembly/finish", json={"front": "walnut", "body": "walnut"}).status_code == 200
    a2 = asm(c, pid)
    by2 = {x["placement_id"]: x for x in c.get(f"/api/projects/{pid}").json()["scene_state"]["placements"]}
    assert by2[pantry["placement_id"]]["cab"]["kind"] == "glass_tall"
    fridge_d = next(by2[cb["placement_id"]]["cab"]["outer_mm"]["d"] for r_ in a2["runs"] for cb in r_["cabinets"] if cb["kind"] == "fridge")
    assert by2[pantry["placement_id"]]["cab"]["outer_mm"]["d"] == pytest.approx(fridge_d)  # 키큰장 블록 앞면 한 줄 (바꾼 뒤에도)
    assert by2[pantry["placement_id"]]["cab"]["outer_mm"]["h"] == pytest.approx(fridge_h)  # 유리장(기본 2,080)으로 바꿔도 높이 그대로
    assert all(by2[cb["placement_id"]]["cab"]["finish"]["front"] == "walnut" for r_ in a2["runs"] for cb in r_["cabinets"])
    for r_ in a2["runs"]:
        assert r_["finishes"]["countertops"], r_["wall_id"]  # 상판 유지
        assert contiguous(r_)
    cook = next(r_ for r_ in a2["runs"] if "cooktop" in r_["fill_spec"]["roles"])
    side, res_mm = next(iter(cook["fill_spec"]["corner"].items()))
    ct = sorted(cook["finishes"]["countertops"], key=lambda x: x["s0"])
    if side == "l":
        assert ct[0]["s0"] == pytest.approx(res_mm, abs=1)  # 코너: 옆 벽 상판 끝에서 바로 이어진다
    fridge_run = next(r_ for r_ in a2["runs"] if r_ is not cook)
    assert fridge_run["fill_spec"]["corner"]  # 냉장고 벽 줄은 코너까지 (틈막이판·측면 마감 없이)


def test_C_island_reference_on_narrow_home(env):
    c, home = env
    pid = home("narrow")
    r = c.post(f"/api/projects/{pid}/assembly/reference/preview", json={"reference_id": "ref_3"}).json()
    assert r["ok"] and r["layout"] == "straight"
    rep = r["report"]
    assert any(x.startswith("아일랜드") for x in rep["excluded"])
    assert any("레이아웃" in x for x in rep["changed"])
    assert any("천장까지" in x for x in rep["applied"]) and any("키큰장 블록" in x for x in rep["applied"])
    assert r["finish"]["front"].endswith("_matte")
    assert not r["scene_state"]["kitchen_assembly"].get("island")


def test_D_fridge_without_room_keeps_clearance_and_says_so(env):
    c, home = env
    pid = home("narrow")
    r = c.post(f"/api/projects/{pid}/assembly/candidates", json={}).json()
    c.post(f"/api/projects/{pid}/assembly/candidates/apply", json={"spec": r["candidates"][0]["spec"]})
    run = asm(c, pid)["runs"][0]
    ss = c.get(f"/api/projects/{pid}").json()["scene_state"]
    fid = next(cb["placement_id"] for cb in run["cabinets"] if cb["module_id"] == "fridge1")
    fr = next(x for x in ss["placements"] if x["placement_id"] == fid)
    app = next(x for x in ss["placements"] if x.get("in_cab") == fid)
    assert fr["cab"]["outer_mm"]["w"] > app["size_m"][0] * 1000 + 30  # 장이 제품에 딱 붙지 않는다 (측판 + 공식 여유)
    rep = c.get(f"/api/projects/{pid}/runs/{run['run_id']}").json()
    assert next(f for f in rep["fit"] if f["id"] == fid)["verdict"] == "fit"  # 공식 기준 있는 모델
    big = "M622MGB352S"  # 공식 매입 기준이 없는 빌트인 타입 냉장고
    out = c.post(f"/api/projects/{pid}/assembly/swap", json={"run_id": run["run_id"], "slot_id": "slot_fridge1", "sku": big}).json()
    res = out.get("assembly_result", out)
    if res["ok"]:
        run2 = asm(c, pid)["runs"][0]
        rep2 = c.get(f"/api/projects/{pid}/runs/{run2['run_id']}").json()
        fid2 = next(cb["placement_id"] for cb in run2["cabinets"] if cb["module_id"] == "fridge1")
        assert next(f for f in rep2["fit"] if f["id"] == fid2)["verdict"] in ("unknown", "no_fit", "conditional")  # 통과로 보이지 않는다
        # 기준 없는 모델로 바꿔도 장은 설계안 폭 그대로 다시 만들어져 옆 장과 겹치지 않는다 (배포 사이트에서 994 장이 남아 옆 장과 36 mm 겹쳤다)
        by = {x["placement_id"]: x for x in c.get(f"/api/projects/{pid}").json()["scene_state"]["placements"]}
        fmod = next(cb for cb in run2["cabinets"] if cb["module_id"] == "fridge1")
        assert by[fid2]["cab"]["outer_mm"]["w"] == pytest.approx(fmod["w"]) and fmod["min_w"] == pytest.approx(fmod["w"])
        assert by[fid2]["cab"]["outer_mm"]["w"] > 914 + 30  # 그래도 제품(914)보다 넓다
        assert not [x for x in by[fid2]["reasons"] if x["code"] == "overlaps_placement"]
        assert contiguous(run2)
    else:
        assert res["kept"] and res["plan"]["issues"]  # 안 들어가면 바꾸지 않고 까닭
        assert asm(c, pid)["runs"][0]["apps"]["fridges"][0]["sku"] != big


def test_E_edit_then_preview_other_then_reload(env):
    c, home = env
    pid = home("wide")
    r = c.post(f"/api/projects/{pid}/assembly/candidates", json={}).json()
    assert c.post(f"/api/projects/{pid}/assembly/candidates/apply", json={"spec": r["candidates"][0]["spec"]}).status_code == 200
    run = max(asm(c, pid)["runs"], key=lambda x: sum(1 for cb in x["cabinets"] if cb["variable"] and cb["tier"] == "base"))
    v = next(cb for cb in base_row(run) if cb["variable"])
    want = v["w"] - 100 if v["w"] - 100 >= v["min_w"] else v["w"] + 100
    assert c.post(f"/api/projects/{pid}/assembly/module", json={"run_id": run["run_id"], "placement_id": v["placement_id"],
                                                               "action": "resize", "w": want}).status_code == 200
    saved = c.get(f"/api/projects/{pid}").json()["scene_state"]
    pv = c.post(f"/api/projects/{pid}/assembly/candidates/preview", json={"spec": r["candidates"][1]["spec"]}).json()
    assert pv["ok"]
    assert c.get(f"/api/projects/{pid}").json()["scene_state"] == saved  # 미리보기는 저장된 수정을 건드리지 않는다
    r2 = next(x for x in asm(c, pid)["runs"] if x["run_id"] == run["run_id"])
    assert next(cb for cb in r2["cabinets"] if cb["placement_id"] == v["placement_id"])["w"] == pytest.approx(want)


def test_F_without_ai_keys(env, monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "REF_AI_PROVIDER"):
        monkeypatch.delenv(k, raising=False)
    c, home = env
    pid = home("square")
    assert c.get("/api/references").json()["analyzer"]["available"] is False
    up = c.post("/api/references/analyze", files={"file": ("k.png", b"\x89PNG....", "image/png")})
    assert up.status_code == 422 and "설정되지 않았어요" in up.text
    r = c.post(f"/api/projects/{pid}/assembly/candidates", json={}).json()
    assert r["candidates"]
    assert c.post(f"/api/projects/{pid}/assembly/candidates/apply", json={"spec": r["candidates"][0]["spec"]}).status_code == 200
    run = asm(c, pid)["runs"][0]
    v = next((cb for cb in base_row(run) if cb["variable"]), None)
    if v:
        assert c.post(f"/api/projects/{pid}/assembly/module", json={"run_id": run["run_id"], "placement_id": v["placement_id"],
                                                                   "action": "lock"}).status_code == 200
    assert c.post(f"/api/projects/{pid}/assembly/reference/preview", json={"reference_id": "ref_5"}).json()["ok"]
