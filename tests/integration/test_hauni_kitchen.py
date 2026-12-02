"""하우니로 시작: 가전 후보 → 여러 모델 비교 케이스 → 가격 → 빌트인 미리 보기 → 적용 (docs/specs/hauni-kitchen.md)."""
import pytest
from fastapi.testclient import TestClient

from api import main
from core.service import Service

REAL = main.config.ROOT / "data" / "samples" / "ugscan_2026-11-18.usdz"
A, B = "G646GBB341", "G646GBB031"  # 냉장고 두 모델 (둘 다 공식 설치 기준 있음)
X, Y = "BEI3QKBLOE", "BEF3AMB4E"   # 인덕션 두 모델


@pytest.fixture(scope="module")
def svc(tmp_path_factory):
    return Service(storage=tmp_path_factory.mktemp("st"))


@pytest.fixture(scope="module")
def c(svc):
    main.app.dependency_overrides[main.get_service] = lambda: svc
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()


@pytest.fixture(scope="module")
def pid(c):
    with open(REAL, "rb") as f:
        pid = c.post("/api/projects", files={"file": ("home.usdz", f)}, data={"scanned_by": "customer"}).json()["project_id"]
    return pid


def kit(c, pid):
    r = c.get(f"/api/projects/{pid}/kitchen")
    assert r.status_code == 200, r.text
    return r.json()


def test_asks_only_what_is_missing(c, pid):
    k = kit(c, pid)
    assert [q["id"] for q in k["questions"]] == ["need"]  # 공간·벽은 집에서 읽고, 무엇을 들일지만 묻는다
    assert k["space"]["walls"]  # 빌트인을 놓을 만한 벽을 집에서 읽었다


def test_brief_gives_real_catalog_candidates_per_slot(c, pid, svc):
    r = c.put(f"/api/projects/{pid}/kitchen/brief", json={"need": ["refrigerator", "cooktop"]})
    assert r.status_code == 200, r.text
    k = r.json()
    assert k["questions"] == []
    slots = {s["slot"]: s for s in k["candidates"]}
    assert set(slots) == {"refrigerator", "cooktop"}
    for s in slots.values():
        assert 1 <= len(s["items"]) <= 8
        for it in s["items"]:
            prod = svc.catalog.get(it["sku"])  # 카탈로그에 있는 진짜 모델만
            assert prod.on_sale and it["name"] == prod.name
            assert it["reason"] and it["install"]["status"] in ("official", "needs_check")
    assert slots["refrigerator"]["items"][0]["install"]["status"] == "official"  # 공식 설치 기준이 있는 모델이 앞


def test_card_and_chat_pick_reach_the_same_state(c, pid):
    a = c.put(f"/api/projects/{pid}/kitchen/picks", json={"slot": "refrigerator", "skus": [A]}).json()
    c.put(f"/api/projects/{pid}/kitchen/picks", json={"slot": "refrigerator", "skus": []})
    b = c.post(f"/api/projects/{pid}/kitchen/say", json={"text": f"냉장고는 {A}로 할래"}).json()
    assert a["picks"] == b["state"]["picks"] == {"refrigerator": [A]}
    assert b["reply"]


def test_two_by_two_makes_four_cases_that_survive_refresh(c, pid):
    c.put(f"/api/projects/{pid}/kitchen/picks", json={"slot": "refrigerator", "skus": [A, B]})
    c.put(f"/api/projects/{pid}/kitchen/picks", json={"slot": "cooktop", "skus": [X, Y]})
    r = c.post(f"/api/projects/{pid}/kitchen/cases")
    assert r.status_code == 200, r.text
    out = r.json()
    cases = out["cases"]
    combos = sorted(tuple(sorted((i["slot"], i["sku"]) for i in cs["items"])) for cs in cases)
    assert combos == sorted([(("cooktop", x), ("refrigerator", f)) for f in (A, B) for x in (X, Y)])
    assert len({cs["case_id"] for cs in cases}) == 4
    for cs in cases:
        assert all(i["qty"] == 1 for i in cs["items"])  # 같은 품목 후보는 한 주방에 같이 넣지 않는다
        assert cs["check"]["tier"] in ("ok", "needs_check", "blocked")
        assert cs["price"]["label"] in ("합계", "확인된 금액 소계")
        if cs["check"]["tier"] != "ok":
            assert cs["check"]["reasons"]
    again = kit(c, pid)  # 새로 고쳐도 그대로
    assert sorted(x["case_id"] for x in again["cases"]) == sorted(x["case_id"] for x in cases)
    assert again["compare"]["top"] == out["compare"]["top"]


def test_blocked_or_unchecked_case_is_never_top(c, pid):
    k = kit(c, pid)
    by = {x["case_id"]: x for x in k["cases"]}
    for cid in k["compare"]["top"]:
        assert by[cid]["check"]["tier"] == "ok"
    for cid in k["compare"]["blocked"]:
        assert by[cid]["check"]["tier"] == "blocked"


def test_prices_are_catalog_values_and_only_sheet_coupons_are_discounted(c, pid, svc):
    k = kit(c, pid)
    for cs in k["cases"]:
        for row in cs["price"]["rows"]:
            assert row["price_krw"] == svc.catalog.get(row["sku"]).price_krw  # 하우니가 지어낸 가격이 아니다
            got = svc.benefit(row["sku"], row["price_krw"])
            assert row["discount_krw"] == (got["coupon_krw"] if got and got["status"] == "적용" else 0)  # 할인 시트 쿠폰만


def test_owned_appliance_is_not_counted(c, pid):
    k = c.put(f"/api/projects/{pid}/kitchen/brief", json={"need": ["refrigerator", "cooktop"], "owned": [A]}).json()
    k = c.post(f"/api/projects/{pid}/kitchen/cases").json()
    for cs in k["cases"]:
        row = next((r for r in cs["price"]["rows"] if r["sku"] == A), None)
        if row:
            assert row["owned"] is True
            assert cs["price"]["subtotal_krw"] == sum(r["line_krw"] or 0 for r in cs["price"]["rows"] if not r["owned"])
    c.put(f"/api/projects/{pid}/kitchen/brief", json={"need": ["refrigerator", "cooktop"], "owned": []})
    c.post(f"/api/projects/{pid}/kitchen/cases")


def test_two_units_only_when_asked(c, pid):
    out = c.post(f"/api/projects/{pid}/kitchen/say", json={"text": "김치냉장고 두 대 넣어줘"}).json()
    assert out["state"]["qty"].get("kimchi") == 2
    assert "kimchi" in out["state"]["brief"]["need"]
    c.put(f"/api/projects/{pid}/kitchen/brief", json={"need": ["refrigerator", "cooktop"]})
    c.post(f"/api/projects/{pid}/kitchen/say", json={"text": "김치냉장고 한 대"})


def test_preview_does_not_change_project_and_apply_does(c, pid):
    k = kit(c, pid)
    pick = (k["compare"]["top"] or k["compare"]["needs_check"])[0]
    before = c.get(f"/api/projects/{pid}").json()["scene_state"]["placements"]
    r = c.post(f"/api/projects/{pid}/kitchen/cases/{pick}/preview", json={"layout": 0})
    assert r.status_code == 200, r.text
    pv = r.json()
    assert pv["preview"] is True
    skus = {x["sku"] for x in pv["scene_state"]["placements"]}
    case = next(x for x in k["cases"] if x["case_id"] == pick)
    assert {i["sku"] for i in case["items"]} <= skus
    assert c.get(f"/api/projects/{pid}").json()["scene_state"]["placements"] == before  # 미리 보기는 저장하지 않는다
    r = c.post(f"/api/projects/{pid}/kitchen/cases/{pick}/apply", json={"layout": 0})
    assert r.status_code == 200, r.text
    after = c.get(f"/api/projects/{pid}").json()["scene_state"]
    got = {x["placement_id"]: x for x in after["placements"]}
    assert {i["sku"] for i in case["items"]} <= {x["sku"] for x in got.values()}
    # 적용한 뒤 장은 하나씩 고칠 수 있는 맞춤장
    cabs = [x for x in got.values() if x.get("cab")]
    assert cabs and all(x["sku"].startswith("decor:cab_") for x in cabs)
    assert kit(c, pid)["applied"]["case_id"] == pick


def test_preview_after_home_changed_is_recomputed(c, pid):
    k = kit(c, pid)
    cid = k["cases"][0]["case_id"]
    pv = c.post(f"/api/projects/{pid}/kitchen/cases/{cid}/preview", json={"layout": 0}).json()
    assert pv["stale"] is True  # 앞에서 적용해 집이 바뀌었으니 다시 계산했다고 알린다
    assert pv["note"]
