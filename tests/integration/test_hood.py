"""인덕션 위 후드 (docs/specs/cooktop-hood.md): 인덕션을 놓으면 후드 '후보'만 생기고, 옮기면 후보 자리가 다시 계산된다.
'후드 추가'로 확정한 후드는 인덕션을 옮겨도 그 자리에 남는다. 아일랜드 식탁도 조리대·받침으로 쓴다."""
import json
import math

import pytest
from fastapi.testclient import TestClient

from api import main
from core.service import Service

APT = main.config.ROOT / "data" / "samples" / "apt_living_kitchen.usdz"
BARE = main.config.ROOT / "data" / "samples" / "ugscan_2026-11-18.usdz"
CAT = json.loads((main.config.ROOT / "data/catalog/products.json").read_text(encoding="utf-8"))["products"]
SELL = [p for p in CAT if p.get("sale_status") == "ACTIVE" and p.get("price_krw")]
COOKTOP = "BEI3ANHLE"   # 설치 규칙 파일이 있는 모델
OTHER_COOKTOP = next(p["sku"] for p in SELL if p["category"] == "cooktop" and not p["sku"].startswith("BEI3AN"))
GLASS = 0.004           # 조리대 윗면 ~ 유리 윗면 (59 − 55)
MICRO = next(p["sku"] for p in SELL if p["category"] == "microwave")
HOODS = ("decor:hood", "decor:islandhood")


@pytest.fixture
def c(tmp_path):
    svc = Service(storage=tmp_path / "st")
    main.app.dependency_overrides[main.get_service] = lambda: svc
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()


def home(c, path=BARE, clear=True):
    with open(path, "rb") as f:
        pid = c.post("/api/projects", files={"file": ("home.usdz", f)}, data={"scanned_by": "customer"}).json()["project_id"]
    if clear:
        c.put(f"/api/projects/{pid}/objects/hidden", json={"hidden": True})
    return pid


def placements(c, pid):
    return c.get(f"/api/projects/{pid}").json()["scene_state"]["placements"]


def hoods(c, pid):
    return [x for x in placements(c, pid) if x["sku"] in HOODS]


def middle(c, pid):
    room = c.get(f"/api/projects/{pid}/room").json()
    xs = [v for w in room["walls"] for v in (w["start"][0], w["end"][0])]
    zs = [v for w in room["walls"] for v in (w["start"][1], w["end"][1])]
    return [(min(xs) + max(xs)) / 2, (min(zs) + max(zs)) / 2]


def plans(c, pid):
    return c.get(f"/api/projects/{pid}").json()["scene_state"].get("cooktops") or {}


def plan(c, pid, x):
    return plans(c, pid)[x["placement_id"]]


def item(rv, section, code):
    sec = next(s for s in rv["sections"] if s["key"] == section)
    return next(i for i in sec["items"] if i["code"] == code)


def by_wall(c, pid, sku=COOKTOP):
    return c.post(f"/api/projects/{pid}/auto-place", json={"sku": sku}).json()["placement"]


def on_island(c, pid, off=(0.0, 0.0), sku=COOKTOP):
    mid = middle(c, pid)
    at = [mid[0] + off[0], mid[1] + off[1]]
    isl = c.post(f"/api/projects/{pid}/placements", json={"sku": "decor:islandtable", "center_xz": at, "yaw_rad": 0, "snap": False}).json()["placement"]
    x = c.post(f"/api/projects/{pid}/placements", json={"sku": sku, "center_xz": at, "yaw_rad": 0, "snap": False}).json()["placement"]
    assert x["on"] == isl["placement_id"]
    return isl, x


def add_hood(c, pid, x, **body):
    r = c.post(f"/api/projects/{pid}/cooktops/{x['placement_id']}/hood", json=body)
    assert r.status_code == 200, r.text
    return r.json()["placement"]


def setup(c, pid, x, **body):
    r = c.patch(f"/api/projects/{pid}/cooktops/{x['placement_id']}/install", json=body)
    assert r.status_code == 200, r.text
    return r.json()["cooktop"]


def wall_normal(room, wall_id, at):
    w = next(q for q in room["walls"] if q["wall_id"] == wall_id)
    L = math.dist(w["start"], w["end"])
    ux, uz = (w["end"][0] - w["start"][0]) / L, (w["end"][1] - w["start"][1]) / L
    side = -(at[0] - w["start"][0]) * uz + (at[1] - w["start"][1]) * ux
    n = (-uz, ux) if side >= 0 else (uz, -ux)
    return math.atan2(n[1], n[0])


def same_angle(a, b):
    return abs(math.atan2(math.sin(a - b), math.cos(a - b))) < 0.02


# ---- 후보: 확정한 물건이 아니다 ----
def test_cooktop_by_the_wall_gets_only_a_wall_hood_candidate(c):
    pid = home(c)
    x = by_wall(c, pid)
    assert hoods(c, pid) == []                                  # 놓은 물건으로는 생기지 않는다
    cand = plan(c, pid, x)["candidate"]
    assert cand["state"] == "ok" and cand["kind"] == "wall" and cand["sku"] == "decor:hood" and cand["wall_id"]
    assert cand["base_m"] == pytest.approx(x["base_m"] + GLASS + 0.7, abs=0.002)   # 유리 윗면에서 700
    assert math.dist(cand["center_xz"], x["center_xz"]) < 0.35
    room = c.get(f"/api/projects/{pid}/room").json()
    assert same_angle(cand["yaw_rad"], wall_normal(room, cand["wall_id"], x["center_xz"]))
    assert x["verdict"] != "no_fit"


def test_cooktop_on_an_island_gets_a_ceiling_hood_candidate(c):
    pid = home(c)
    _, x = on_island(c, pid)
    assert not [y for y in placements(c, pid) if y["sku"] == "decor:basecab"]
    cand = plan(c, pid, x)["candidate"]
    assert cand["kind"] == "island" and cand["sku"] == "decor:islandhood" and cand["state"] == "ok"
    assert cand["center_xz"] == pytest.approx(x["center_xz"], abs=0.01)
    assert hoods(c, pid) == []


def test_candidate_is_recomputed_when_the_cooktop_moves(c):
    pid = home(c)
    isl, x = on_island(c, pid)
    to = [x["center_xz"][0] + 0.2, x["center_xz"][1]]
    now = c.patch(f"/api/projects/{pid}/placements/{x['placement_id']}", json={"center_xz": to, "yaw_rad": 0, "snap": False}).json()["placement"]
    assert plan(c, pid, x)["candidate"]["center_xz"] == pytest.approx(now["center_xz"], abs=0.01)
    far = [isl["center_xz"][0] + 0.5, isl["center_xz"][1] + 0.3]        # 밑의 아일랜드를 옮겨도 후보는 다시 계산된다
    c.patch(f"/api/projects/{pid}/placements/{isl['placement_id']}", json={"center_xz": far, "yaw_rad": 0, "snap": False})
    moved = next(q for q in placements(c, pid) if q["placement_id"] == x["placement_id"])
    assert plan(c, pid, x)["candidate"]["center_xz"] == pytest.approx(moved["center_xz"], abs=0.01)
    assert len(plans(c, pid)) == 1 and hoods(c, pid) == []


def test_wall_candidate_stays_square_to_the_wall_when_the_cooktop_turns(c):
    pid = home(c)
    x = by_wall(c, pid)
    before = plan(c, pid, x)["candidate"]
    c.patch(f"/api/projects/{pid}/placements/{x['placement_id']}", json={"yaw_rad": x["yaw_rad"] + math.pi / 2, "snap": False})
    after = plan(c, pid, x)["candidate"]
    assert after["state"] == "ok" and after["kind"] == "wall" and after["wall_id"] == before["wall_id"]
    assert same_angle(after["yaw_rad"], before["yaw_rad"])      # 인덕션 각도를 따라 돌지 않는다


def test_wall_candidate_does_not_fly_to_the_island(c):
    pid = home(c)
    x = by_wall(c, pid)
    mid = middle(c, pid)
    c.post(f"/api/projects/{pid}/placements", json={"sku": "decor:islandtable", "center_xz": mid, "yaw_rad": 0, "snap": False})
    c.patch(f"/api/projects/{pid}/placements/{x['placement_id']}", json={"center_xz": mid, "yaw_rad": 0, "snap": False})
    pl = plan(c, pid, x)
    cand = pl["candidate"]
    assert cand["state"] == "needs_change" and cand["kind"] == "wall" and "center_xz" not in cand
    m = item(pl["review"], "hood", "mount")
    assert m["verdict"] == "check" and "방식" in m["action"]
    assert c.post(f"/api/projects/{pid}/cooktops/{x['placement_id']}/hood", json={}).status_code == 422   # 이대로는 확정할 수 없다
    out = setup(c, pid, x, hood_kind="island")                 # 방식을 바꾸면 천장형 후보가 나온다
    assert out["candidate"]["state"] == "ok" and out["candidate"]["kind"] == "island"


# ---- 확정한 후드는 고정 ----
def test_adding_the_hood_makes_one_fixed_hood_linked_to_the_cooktop(c):
    pid = home(c)
    x = by_wall(c, pid)
    cand = plan(c, pid, x)["candidate"]
    h = add_hood(c, pid, x)
    assert h["sku"] == "decor:hood" and h["over"] == x["placement_id"] and h["hung"] is True
    assert h["center_xz"] == pytest.approx(cand["center_xz"], abs=0.001) and h["base_m"] == pytest.approx(cand["base_m"], abs=0.001)
    pl = plan(c, pid, x)
    assert pl["candidate"] is None and pl["hood_id"] == h["placement_id"] and len(hoods(c, pid)) == 1
    assert c.post(f"/api/projects/{pid}/cooktops/{x['placement_id']}/hood", json={}).status_code == 422   # 인덕션 하나에 후드 하나


def test_a_fixed_hood_stays_put_when_the_cooktop_moves_turns_or_leaves(c):
    pid = home(c)
    x = by_wall(c, pid)
    h = add_hood(c, pid, x)
    cx, cz = x["center_xz"]
    u = x["yaw_rad"] - math.pi / 2
    c.patch(f"/api/projects/{pid}/placements/{x['placement_id']}",
            json={"center_xz": [cx + 0.1 * math.cos(u), cz + 0.1 * math.sin(u)], "yaw_rad": x["yaw_rad"], "snap": False})
    c.patch(f"/api/projects/{pid}/placements/{x['placement_id']}", json={"yaw_rad": x["yaw_rad"] + math.pi / 2, "snap": False})
    same = hoods(c, pid)
    assert len(same) == 1 and same[0]["center_xz"] == h["center_xz"] and same[0]["yaw_rad"] == h["yaw_rad"] and same[0]["base_m"] == h["base_m"]
    assert plan(c, pid, x)["hood_id"] == h["placement_id"]     # 연결은 그대로, 맞는지만 다시 본다
    c.delete(f"/api/projects/{pid}/placements/{x['placement_id']}")
    left = hoods(c, pid)
    assert len(left) == 1 and left[0]["center_xz"] == h["center_xz"] and not left[0].get("over")
    assert plans(c, pid) == {}


def test_a_fixed_hood_is_rechecked_against_the_moved_cooktop(c):
    pid = home(c)
    x = by_wall(c, pid)
    add_hood(c, pid, x)
    assert item(plan(c, pid, x)["review"], "combo", "hood_cover")["verdict"] == "candidate"
    mid = middle(c, pid)
    c.post(f"/api/projects/{pid}/placements", json={"sku": "decor:islandtable", "center_xz": mid, "yaw_rad": 0, "snap": False})
    c.patch(f"/api/projects/{pid}/placements/{x['placement_id']}", json={"center_xz": mid, "yaw_rad": 0, "snap": False})
    i = item(plan(c, pid, x)["review"], "combo", "hood_cover")
    assert i["verdict"] == "fail" and i["used_mm"] > 500


def test_deleting_the_cooktop_drops_only_the_unconfirmed_candidate(c):
    pid = home(c)
    x = by_wall(c, pid)
    assert plan(c, pid, x)["candidate"]
    n = len(placements(c, pid))
    c.delete(f"/api/projects/{pid}/placements/{x['placement_id']}")
    assert plans(c, pid) == {} and hoods(c, pid) == []
    assert len(placements(c, pid)) < n


def test_two_cooktops_keep_their_own_candidates_and_hoods(c):
    pid = home(c)
    a = by_wall(c, pid)
    _, b = on_island(c, pid)
    ps = plans(c, pid)
    assert set(ps) == {a["placement_id"], b["placement_id"]}
    assert ps[a["placement_id"]]["candidate"]["kind"] == "wall" and ps[b["placement_id"]]["candidate"]["kind"] == "island"
    ha = add_hood(c, pid, a)
    ps = plans(c, pid)
    assert ps[a["placement_id"]]["hood_id"] == ha["placement_id"] and ps[b["placement_id"]]["hood_id"] is None
    assert ps[b["placement_id"]]["candidate"]["center_xz"] == pytest.approx(b["center_xz"], abs=0.01)
    to = [b["center_xz"][0] + 0.15, b["center_xz"][1]]
    c.patch(f"/api/projects/{pid}/placements/{b['placement_id']}", json={"center_xz": to, "yaw_rad": 0, "snap": False})
    ps = plans(c, pid)
    assert len(hoods(c, pid)) == 1 and hoods(c, pid)[0]["center_xz"] == ha["center_xz"]
    assert ps[a["placement_id"]]["hood_id"] == ha["placement_id"] and ps[b["placement_id"]]["candidate"]["kind"] == "island"


def test_removing_the_hood_brings_the_candidate_back(c):
    pid = home(c)
    x = by_wall(c, pid)
    h = add_hood(c, pid, x)
    c.delete(f"/api/projects/{pid}/placements/{h['placement_id']}")
    pl = plan(c, pid, x)
    assert hoods(c, pid) == [] and pl["hood_id"] is None and pl["candidate"]["state"] == "ok"


def test_hood_from_the_furniture_list_goes_over_the_cooktop_without_one(c):
    pid = home(c)
    x = by_wall(c, pid)
    r = c.post(f"/api/projects/{pid}/auto-place", json={"sku": "decor:hood"})
    assert r.status_code == 200, r.text
    assert r.json()["placement"]["over"] == x["placement_id"] and len(hoods(c, pid)) == 1


def test_an_existing_hood_can_be_linked_instead_of_a_new_one(c):
    pid = home(c)
    x = by_wall(c, pid)
    cand = plan(c, pid, x)["candidate"]
    old = c.post(f"/api/projects/{pid}/placements", json={"sku": "decor:hood", "center_xz": cand["center_xz"], "yaw_rad": cand["yaw_rad"]}).json()["placement"]
    assert not old.get("over")
    assert plan(c, pid, x)["usable_hoods"] == [old["placement_id"]]
    h = add_hood(c, pid, x, use=old["placement_id"])
    assert h["placement_id"] == old["placement_id"] and h["center_xz"] == old["center_xz"] and len(hoods(c, pid)) == 1
    assert plan(c, pid, x)["hood_id"] == old["placement_id"]


def test_links_and_counts_survive_save_and_restore(c):
    a = c.post("/api/auth/signup", json={"email": "hood@example.com", "password": "pass-word-1", "name": "홍길동", "role": "customer"}).json()
    hd = {"Authorization": f"Bearer {a['token']}"}
    with open(BARE, "rb") as f:
        pid = c.post("/api/projects", files={"file": ("home.usdz", f)}, data={"scanned_by": "customer"}, headers=hd).json()["project_id"]
    c.put(f"/api/projects/{pid}/objects/hidden", json={"hidden": True})
    x = by_wall(c, pid)
    _, y = on_island(c, pid)
    h = add_hood(c, pid, x)
    setup(c, pid, y, hood_need="required")
    before = c.get(f"/api/projects/{pid}").json()["scene_state"]
    sid = c.post(f"/api/projects/{pid}/saves", json={"kind": "manual"}, headers=hd).json()["save_id"]
    c.delete(f"/api/projects/{pid}/placements/{h['placement_id']}")
    c.delete(f"/api/projects/{pid}/placements/{y['placement_id']}")
    assert c.post(f"/api/projects/{pid}/saves/{sid}/restore", headers=hd).status_code == 200
    after = c.get(f"/api/projects/{pid}").json()["scene_state"]
    assert len(after["placements"]) == len(before["placements"])
    assert [q["placement_id"] for q in after["placements"] if q["sku"] in HOODS] == [h["placement_id"]]
    assert after["cooktops"][x["placement_id"]]["hood_id"] == h["placement_id"]
    assert after["cooktops"][y["placement_id"]]["candidate"]["kind"] == "island"
    assert after["cooktops"][y["placement_id"]]["review"]["banner"] == "필수 구성: 후드 미배치"


def test_hoods_made_before_this_change_become_fixed_hoods(c):
    """예전에 자동으로 달린 후드(over만 있는 배치)는 지우지 않고 고정 후드로 본다."""
    pid = home(c)
    x = by_wall(c, pid)
    h = add_hood(c, pid, x)
    svc = main.app.dependency_overrides[main.get_service]()
    p = svc.get_project(pid)
    p["scene_state"].pop("cooktops")
    for q in p["scene_state"]["placements"]:
        q.pop("hood_kind", None), q.pop("install", None)
    svc._save_project(p)
    cx, cz = x["center_xz"]
    u = x["yaw_rad"] - math.pi / 2
    c.patch(f"/api/projects/{pid}/placements/{x['placement_id']}",
            json={"center_xz": [cx + 0.05 * math.cos(u), cz + 0.05 * math.sin(u)], "yaw_rad": x["yaw_rad"], "snap": False})
    assert [q["center_xz"] for q in hoods(c, pid)] == [h["center_xz"]]
    assert plan(c, pid, x)["hood_id"] == h["placement_id"]


# ---- 판정: 인덕션 / 후드 / 조합 ----
def test_review_comes_from_the_rule_file_of_that_exact_sku(c):
    pid = home(c)
    x = by_wall(c, pid, "BEI3ANPLE")
    rv = plan(c, pid, x)["review"]
    assert rv["sku"] == "BEI3ANPLE" and rv["rule_file"].endswith("cooktop/BEI3ANPLE.json")
    assert [s["key"] for s in rv["sections"]] == ["cooktop", "hood", "combo"]
    assert item(rv, "cooktop", "cutout_w")["official_mm"] == 560 and item(rv, "cooktop", "cutout_d")["official_mm"] == 480
    assert item(rv, "cooktop", "depth_below_top")["official_mm"] == 65 and item(rv, "cooktop", "bottom_to_support")["official_mm"] == 10
    assert rv["sources"]["PDP"]["url"].endswith("bei3anple?modelId=MD10630831&pdpType=PURCHASE")
    wall = item(rv, "cooktop", "wall_gap")
    assert wall["used_origin"] == "scan" and wall["used_mm"] is not None
    assert rv["need"] == "unknown" and rv["verdict"] == "check"


def test_a_cooktop_without_a_rule_file_says_so(c):
    pid = home(c)
    x = by_wall(c, pid, OTHER_COOKTOP)
    rv = plan(c, pid, x)["review"]
    assert rv["rule_file"] is None and rv["sections"][0]["items"][0]["code"] == "no_rules"


@pytest.mark.parametrize("gap,verdict", [(599, "fail"), (600, "candidate"), (601, "candidate")])
def test_gap_from_the_glass_top_at_the_boundary_in_the_real_scene(c, gap, verdict):
    pid = home(c)
    x = by_wall(c, pid)
    h = add_hood(c, pid, x)
    r = c.patch(f"/api/projects/{pid}/placements/{h['placement_id']}", json={"base_m": x["base_m"] + GLASS + gap / 1000})
    assert r.status_code == 200, r.text
    rv = plan(c, pid, x)["review"]
    i = item(rv, "combo", "hood_gap")
    assert i["used_mm"] == gap and i["verdict"] == verdict and i["used_origin"] == "design"
    assert rv["verdict"] != "candidate"                       # 후드 쪽 조건이 미확인이라 전체 적합 후보가 아니다
    assert plan(c, pid, x)["hood_id"] == h["placement_id"]    # 높이를 바꿔도 연결은 남는다


def test_required_without_a_hood_and_optional_without_a_hood(c):
    pid = home(c)
    x = by_wall(c, pid)
    out = setup(c, pid, x, hood_need="required")
    assert out["review"]["banner"] == "필수 구성: 후드 미배치" and out["review"]["verdict"] == "fail"
    add_hood(c, pid, x)
    assert plan(c, pid, x)["review"]["banner"] is None
    _, y = on_island(c, pid)
    out = setup(c, pid, y, hood_need="optional", hood_plan="none")
    assert out["candidate"] is None and out["review"]["banner"] is None
    assert item(out["review"], "combo", "hood_gap")["verdict"] == "na"
    assert next(s for s in out["review"]["sections"] if s["key"] == "hood")["verdict"] == "na"


def test_site_values_are_stored_with_where_they_came_from(c):
    pid = home(c)
    x = by_wall(c, pid)
    out = setup(c, pid, x, below="none", values={"cutout_w": {"mm": 561, "origin": "mock"}, "cutout_d": {"mm": 480, "origin": "measured"}},
                hood_checks={"power": {"state": "ok", "origin": "mock"}})
    rv = out["review"]
    assert item(rv, "cooktop", "cutout_w")["verdict"] == "check" and item(rv, "cooktop", "cutout_w")["used_origin"] == "mock"
    assert item(rv, "cooktop", "cutout_d")["verdict"] == "candidate" and rv["mock"] is True
    assert item(rv, "hood", "power")["verdict"] == "candidate"
    out = setup(c, pid, x, values={"cutout_w": None})            # 지우기
    assert item(out["review"], "cooktop", "cutout_w")["used_mm"] is None
    assert item(out["review"], "cooktop", "cutout_d")["used_mm"] == 480
    bad = c.patch(f"/api/projects/{pid}/cooktops/{x['placement_id']}/install", json={"values": {"cutout_x": {"mm": 1, "origin": "mock"}}})
    assert bad.status_code == 422
    assert c.patch(f"/api/projects/{pid}/cooktops/{x['placement_id']}/install", json={"config": "floating"}).status_code == 422


def test_hood_reasons_show_up_one_by_one(c):
    pid = home(c)
    x = by_wall(c, pid)
    rv = plan(c, pid, x)["review"]
    codes = {i["code"]: i["verdict"] for i in next(s for s in rv["sections"] if s["key"] == "hood")["items"]}
    assert codes["duct"] == "check" and codes["power"] == "check" and codes["support"] == "check" and codes["ceiling_finish"] == "check"
    assert codes["upper_cabinet"] == "candidate" and codes["window"] == "candidate"
    assert item(rv, "combo", "hood_gap")["verdict"] == "check"   # 후보 자리 기준이라 미확정


def test_an_upper_cabinet_in_the_way_is_reported(c):
    pid = home(c)
    x = by_wall(c, pid)
    h = add_hood(c, pid, x)
    r = c.post(f"/api/projects/{pid}/placements", json={"sku": "decor:cab_wall", "center_xz": h["center_xz"], "yaw_rad": h["yaw_rad"], "snap": False,
                                                        "base_m": h["base_m"]})
    assert r.status_code in (200, 201), r.text
    i = item(plan(c, pid, x)["review"], "hood", "upper_cabinet")
    assert i["verdict"] == "fail" and i["used_origin"] == "design"


def test_hood_put_on_a_wall_by_hand_hangs_at_cooking_height(c):
    pid = home(c)
    room = c.get(f"/api/projects/{pid}/room").json()
    w = max(room["walls"], key=lambda q: math.dist(q["start"], q["end"]))
    at = [(w["start"][0] + w["end"][0]) / 2, (w["start"][1] + w["end"][1]) / 2]
    x = c.post(f"/api/projects/{pid}/placements", json={"sku": "decor:hood", "center_xz": at, "yaw_rad": 0}).json()["placement"]
    assert x["hung"] is True and x["base_m"] > 1.4 and x["verdict"] != "no_fit" and not x.get("over")
    x2 = c.patch(f"/api/projects/{pid}/placements/{x['placement_id']}", json={"base_m": 1.8}).json()["placement"]
    assert x2["base_m"] == pytest.approx(1.8, abs=0.3)
    assert plans(c, pid) == {}                               # 인덕션이 없으면 후보도 없다


def test_island_table_holds_small_appliances_like_a_table(c):
    pid = home(c)
    mid = middle(c, pid)
    isl = c.post(f"/api/projects/{pid}/placements", json={"sku": "decor:islandtable", "center_xz": mid, "yaw_rad": 0, "snap": False}).json()["placement"]
    m = c.post(f"/api/projects/{pid}/placements", json={"sku": MICRO, "center_xz": mid, "yaw_rad": 0, "snap": False}).json()["placement"]
    assert m["on"] == isl["placement_id"] and m["base_m"] == pytest.approx(isl["size_m"][1], abs=0.001)
