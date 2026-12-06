"""Onboarding → Hauni → persisted placements: ownership is per unit, never inferred from SKU."""
import pytest
from fastapi.testclient import TestClient
from api import main
from core.service import Service
from worker.plan_room import PlanRead, PlanWall

A, X = "G646GBB341", "BEI3QKBLOE"


@pytest.fixture
def env(tmp_path):
    svc = Service(storage=tmp_path / "st")
    main.app.dependency_overrides[main.get_service] = lambda: svc
    with TestClient(main.app) as c:
        plan = PlanRead(readable=True, scale_from="dimensions", walls=[
            PlanWall(x1=0, y1=0, x2=7000, y2=0, exterior=True), PlanWall(x1=7000, y1=0, x2=7000, y2=5000, exterior=True),
            PlanWall(x1=7000, y1=5000, x2=0, y2=5000, exterior=True), PlanWall(x1=0, y1=5000, x2=0, y2=0, exterior=True)], openings=[])
        pid = svc.create_project_from_plan(b"\x89PNG\r\n\x1a\n", "inventory.png", reader=lambda *a: plan)["project_id"]
        url = f"/api/projects/{pid}"
        r = c.put(url + "/home/profile", json={"owned": [{"category": "refrigerator", "sku": A}],
                                                "planned": [{"category": "cooktop", "sku": X}]})
        assert r.status_code == 200, r.text
        yield c, url, r.json()["owned"][0]["id"], svc
    main.app.dependency_overrides.clear()


def test_onboarding_inventory_and_planned_models_reach_hauni(env):
    c, url, oid, _ = env
    k = c.get(url + "/kitchen").json()
    assert k["owned_inventory"][0]["id"] == oid
    assert k["owned_inventory"][0]["sku"] == A
    assert k["picks"] == {"cooktop": [X]}
    assert k["brief"]["need"] == ["cooktop"]
    assert k["planned_inventory"][0]["sku"] == X


def test_reuse_is_explicit_and_bad_ids_do_not_change_selection(env):
    c, url, oid, _ = env
    base = {"slot": "refrigerator", "skus": [A], "qty": 2}
    r = c.put(url + "/kitchen/picks", json={**base, "reuse": {A: [oid]}})
    assert r.status_code == 200, r.text
    assert r.json()["reuse"][A] == [oid]
    before = c.get(url + "/kitchen").json()
    for reuse in ({A: ["not-in-this-home"]}, {A: [oid, oid]}, {X: [oid]}):
        r = c.put(url + "/kitchen/picks", json={**base, "reuse": reuse})
        assert r.status_code == 422, r.text
        assert c.get(url + "/kitchen").json() == before


def test_reuse_and_purchase_units_survive_preview_apply_and_reload(env):
    c, url, oid, svc = env
    c.put(url + "/kitchen/brief", json={"need": ["refrigerator"]})
    r = c.put(url + "/kitchen/picks", json={"slot": "refrigerator", "skus": [A], "qty": 2, "reuse": {A: [oid]}})
    assert r.status_code == 200, r.text
    k = c.post(url + "/kitchen/cases").json()
    cs = k["cases"][0]
    row = cs["price"]["rows"][0]
    assert (row["owned_qty"], row["purchase_qty"]) == (1, 1)
    assert row["line_krw"] == svc.catalog.get(A).price_krw - row["discount_krw"]
    cid = cs["case_id"]
    before = c.get(url).json()["scene_state"]["placements"]
    for layout in range(len(cs["layouts"])):
        pv = c.post(url + f"/kitchen/cases/{cid}/preview", json={"layout": layout}).json()
        reused = [p for p in pv["scene_state"]["placements"] if p.get("source_owned_id") == oid]
        assert len(reused) == 1 and reused[0]["purchase_source"] == "owned"
    assert c.get(url).json()["scene_state"]["placements"] == before
    assert not cs["layouts"][0]["blocking"], cs["check"]
    r = c.post(url + f"/kitchen/cases/{cid}/apply", json={})
    assert r.status_code == 200, r.text
    got = [p for p in c.get(url).json()["scene_state"]["placements"] if p["sku"] == A]
    assert len(got) == 2
    assert sorted(p["purchase_source"] for p in got) == ["new", "owned"]
    assert sum(p.get("source_owned_id") == oid for p in got) == 1
    assert c.get(url + "/kitchen").json()["reuse"][A] == [oid]
    # Editing the cabinet with the same appliance must retain ownership.
    old = next(p for p in got if p.get("source_owned_id") == oid)
    svc.set_cabinet_appliance(url.rsplit("/", 1)[1], old["in_cab"], A)
    restored = next(p for p in c.get(url).json()["scene_state"]["placements"] if p["placement_id"] == old["placement_id"])
    assert restored["purchase_source"] == "owned" and restored["source_owned_id"] == oid


def test_fixed_or_removed_owned_item_cannot_be_silently_reused(env):
    c, url, oid, _ = env
    r = c.patch(url + f"/owned/{oid}", json={"place": {"center_xz": [1.0, 1.0]}})
    assert r.status_code == 200, r.text
    before = c.get(url).json()["scene_state"]["placements"]
    body = {"slot": "refrigerator", "skus": [A], "reuse": {A: [oid]}}
    assert c.put(url + "/kitchen/picks", json=body).status_code == 422
    c.patch(url + f"/owned/{oid}", json={"keep": False})
    assert c.put(url + "/kitchen/picks", json=body).status_code == 200
    cid = c.post(url + "/kitchen/cases").json()["cases"][0]["case_id"]
    c.put(url + "/home/profile", json={"owned": []})
    assert c.post(url + f"/kitchen/cases/{cid}/apply", json={}).status_code == 422
    assert c.get(url).json()["scene_state"]["placements"] == before


def test_same_sku_can_be_explicitly_bought_again(env):
    c, url, oid, _ = env
    c.put(url + "/kitchen/brief", json={"need": ["refrigerator"], "owned": [A]})
    c.put(url + "/kitchen/picks", json={"slot": "refrigerator", "skus": [A], "reuse": {A: []}})
    cs = c.post(url + "/kitchen/cases").json()["cases"][0]
    assert cs["price"]["rows"][0]["purchase_qty"] == 1
    assert cs["price"]["subtotal_krw"] > 0


def test_edit_before_apply_keeps_owned_provenance(env):
    c, url, oid, _ = env
    c.put(url + "/kitchen/brief", json={"need": ["refrigerator"]})
    c.put(url + "/kitchen/picks", json={"slot": "refrigerator", "skus": [A], "reuse": {A: [oid]}})
    cs = c.post(url + "/kitchen/cases").json()["cases"][0]
    spec = cs["layouts"][0]["spec"]
    assert any((m.get("app") or {}).get("owned_id") == oid for m in spec["rows"]["base"])
    # This is the same path as '장 고쳐 보기' → confirm in the manual run editor.
    r = c.post(url + "/runs", json=spec)
    assert r.status_code == 200, r.text
    app = next(p for p in r.json()["scene_state"]["placements"] if p["sku"] == A)
    assert app["source_owned_id"] == oid and app["purchase_source"] == "owned"


def test_changed_quantity_invalidates_old_case_before_apply(env):
    c, url, oid, _ = env
    c.put(url + "/kitchen/brief", json={"need": ["refrigerator"]})
    c.put(url + "/kitchen/picks", json={"slot": "refrigerator", "skus": [A], "reuse": {A: [oid]}})
    cid = c.post(url + "/kitchen/cases").json()["cases"][0]["case_id"]
    c.put(url + "/kitchen/picks", json={"slot": "refrigerator", "skus": [A], "qty": 2})
    before = c.get(url).json()["scene_state"]
    r = c.post(url + f"/kitchen/cases/{cid}/apply", json={})
    assert r.status_code == 422, r.text
    assert c.get(url).json()["scene_state"] == before
