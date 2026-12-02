"""시연 시나리오 1~10 (기획 §4) 통합 테스트 — 가상 카탈로그 사용."""
import pytest
from fastapi.testclient import TestClient

from api import main
from core.service import Service

SAMPLE = main.config.ROOT / "data" / "samples" / "synthetic_room.usdz"
KITCHEN = [[0, 0], [3.0, 0], [3.0, 1.6], [0, 1.6]]
LIVING = [[0, 1.6], [5.2, 1.6], [5.2, 3.6], [0, 3.6]]


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("USE_BLENDER", "0")
    svc = Service(storage=tmp_path)
    main.app.dependency_overrides[main.get_service] = lambda: svc
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()


def test_full_demo_flow(client):
    c = client
    # 1 상담 요청
    r = c.post("/api/requests", json={"name": "시연 고객", "contact": "010-0000-0000", "address": "시연 주소",
                                      "preferred_at": "2026-12-01T10:00:00+09:00"})
    assert r.status_code == 201
    rid = r.json()["request_id"]

    # 3 스캔 등록 → 4 3D 생성
    with open(SAMPLE, "rb") as f:
        r = c.post("/api/projects", files={"file": ("room.usdz", f, "model/vnd.usdz+zip")}, data={"request_id": rid})
    assert r.status_code == 201, r.text
    p = r.json()
    pid = p["project_id"]
    assert p["scene"]["glb"] and "/#/c/" in p["customer_url"]
    assert c.get(f"/api/projects/{pid}/files/scene.glb").content[:4] == b"glTF"
    room = c.get(f"/api/projects/{pid}/room").json()
    assert len(room["walls"]) == 4
    kitchen_wall = next(w for w in room["walls"] if abs(w["start"][1]) < 1e-6 and abs(w["end"][1]) < 1e-6)

    # 5 영역 지정
    z = c.post(f"/api/projects/{pid}/zones", json={"purpose": "kitchen", "polygon_m": KITCHEN, "name": "주방"}).json()
    assert kitchen_wall["wall_id"] in z["auto_wall_ids"]
    zl = c.post(f"/api/projects/{pid}/zones", json={"purpose": "living", "polygon_m": LIVING}).json()

    # 6 스타일 (Claude/Codex가 MCP로 호출하는 것과 같은 서비스)
    v0 = c.get(f"/api/projects/{pid}/version").json()["version"]
    r = c.put(f"/api/projects/{pid}/style", json={"prompt": "화이트 우드 톤 미니멀", "palette": ["#F2EFEA", "#C8A27A"],
                                                 "materials": ["wood", "matte"]})
    assert r.status_code == 200
    assert c.get(f"/api/projects/{pid}/version").json()["version"] > v0

    # 8 추천: 스캔값만으로도 여유가 크면 '적합'
    rec = c.get(f"/api/projects/{pid}/zones/{z['zone_id']}/recommendations").json()["items"]
    assert rec and all(i["product"]["zone_fit"] == ["kitchen"] or "kitchen" in i["product"]["zone_fit"] for i in rec)
    assert "fit" in {i["fit"]["verdict"] for i in rec}
    # 기존 하부장(0~1.2m) 때문에 가용 폭은 1.2~3.0 = 1.8m
    col = next(i for i in rec if i["product"]["sku"] == "DEMO-RF-01")
    assert col["fit"]["dims"]["width"]["available_mm"] == pytest.approx(1800, abs=1)
    assert col["cmf"][0]["score"] >= col["cmf"][-1]["score"]

    # F3 실측 보정 → 적합 가능
    r = c.put(f"/api/projects/{pid}/walls/{kitchen_wall['wall_id']}/measured",
              json={"length_m": 5.195, "height_m": 2.395, "depth_m": 1.6})
    assert r.status_code == 200 and r.json()["scanned"]["length_m"] == pytest.approx(5.2)
    rec = c.get(f"/api/projects/{pid}/zones/{z['zone_id']}/recommendations").json()["items"]
    col = next(i for i in rec if i["product"]["sku"] == "DEMO-RF-01")
    assert col["fit"]["verdict"] == "fit"
    assert col["fit"]["dims"]["width"]["source"] == "measured"
    big = next(i for i in rec if i["product"]["sku"] == "DEMO-RF-02")
    assert big["fit"]["verdict"] == "fit"  # 1.8m에 912+10 → 적합

    # 7 디자인 조작 + 9 배치 미리보기 + 렌더
    assert c.post(f"/api/projects/{pid}/materials", json={"target": "wall", "hex_color": "#F2EFEA", "finish": "matte"}).status_code == 200
    r = c.post(f"/api/projects/{pid}/placements", json={"zone_id": z["zone_id"], "sku": "DEMO-RF-01"})
    assert r.status_code == 200, r.text
    assert r.json()["scene_state"]["placements"][0]["sku"] == "DEMO-RF-01"
    r = c.post(f"/api/projects/{pid}/render")
    assert c.get(f"/api/projects/{pid}/files/render.png").content[:4] == b"\x89PNG"

    # 10 결과 화면
    res = c.get(f"/api/projects/{pid}/results").json()
    assert {zz["zone_id"] for zz in res["zones"]} == {z["zone_id"], zl["zone_id"]}
    assert res["project"]["status"] == "designed"


def test_validation_errors(client):
    c = client
    assert c.post("/api/projects", files={"file": ("x.txt", b"hello")}).status_code == 422
    assert c.get("/api/projects/p_999").status_code == 404
    with open(SAMPLE, "rb") as f:
        pid = c.post("/api/projects", files={"file": ("room.usdz", f)}).json()["project_id"]
    assert c.put(f"/api/projects/{pid}/walls/w1/measured", json={"length_m": 999}).status_code == 422
    assert c.put(f"/api/projects/{pid}/walls/nope/measured", json={"length_m": 3}).status_code == 404
    assert c.put(f"/api/projects/{pid}/style", json={"palette": ["red"]}).status_code == 422
    assert c.post(f"/api/projects/{pid}/materials", json={"target": "roof", "hex_color": "#FFFFFF"}).status_code == 422


def test_real_ugscan_upload_builds_scene(client):
    real = main.config.ROOT / "data" / "samples" / "ugscan_2026-11-18.usdz"
    with open(real, "rb") as f:
        r = client.post("/api/projects", files={"file": ("ugscan.usdz", f, "model/vnd.usdz+zip")})
    assert r.status_code == 201, r.text
    pid = r.json()["project_id"]
    room = client.get(f"/api/projects/{pid}/room").json()
    assert len(room["walls"]) == 8 and len(room["openings"]) == 5
    assert client.get(f"/api/projects/{pid}/files/scene.glb").status_code == 200


PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
)


def _project(client):
    with open(SAMPLE, "rb") as f:
        return client.post("/api/projects", files={"file": ("room.usdz", f)}).json()["project_id"]


def test_optional_floorplan_upload(client):
    pid = _project(client)
    assert client.get(f"/api/projects/{pid}").json().get("floorplan") is None
    r = client.post(f"/api/projects/{pid}/floorplan", files={"file": ("우리집 도면.png", PNG_1PX, "image/png")})
    assert r.status_code == 201, r.text
    fp = client.get(f"/api/projects/{pid}").json()["floorplan"]
    assert fp["name"] == "우리집 도면.png" and fp["content_type"] == "image/png"
    assert client.get(f"/api/projects/{pid}/files/floorplan").content == PNG_1PX
    # 이미지·PDF만
    assert client.post(f"/api/projects/{pid}/floorplan", files={"file": ("a.exe", b"MZ")}).status_code == 422
    assert client.delete(f"/api/projects/{pid}/floorplan").status_code == 200
    assert client.get(f"/api/projects/{pid}").json().get("floorplan") is None
    assert client.get(f"/api/projects/{pid}/files/floorplan").status_code == 404


def test_customer_can_enter_measurement(client):
    pid = _project(client)
    r = client.put(f"/api/projects/{pid}/walls/w1/measured", json={"length_m": 5.21, "by": "customer"})
    assert r.status_code == 200, r.text
    assert r.json()["measured"]["by"] == "customer"
    assert client.put(f"/api/projects/{pid}/walls/w1/measured", json={"length_m": 5.21, "by": "robot"}).status_code == 422


def test_real_scan_sample_is_downloadable(client):
    r = client.get("/api/samples/ugscan_2026-11-18.usdz")
    assert r.status_code == 200 and len(r.content) > 100_000
    assert client.get("/api/samples/../../.env").status_code == 404


# ---------- 도면으로 집 만들기 · 스캔 보정 ----------
def _plan(w=5200, d=3600, **kw):
    from worker.plan_room import PlanOpening, PlanRead, PlanWall
    walls = [PlanWall(x1=0, y1=0, x2=w, y2=0), PlanWall(x1=w, y1=0, x2=w, y2=d),
             PlanWall(x1=w, y1=d, x2=0, y2=d), PlanWall(x1=0, y1=d, x2=0, y2=0)]
    return PlanRead(readable=True, scale_from="dimensions", walls=walls,
                    openings=[PlanOpening(type="door", wall=2, offset_mm=600, width_mm=900)], **kw)


def _reader(client, plan):
    svc = main.app.dependency_overrides[main.get_service]()
    svc.plan_reader = (lambda data, content_type, name: plan) if not isinstance(plan, Exception) else _raise(plan)


def _raise(e):
    def f(*a):
        raise e
    return f


def test_plan_alone_makes_a_home(client):
    _reader(client, _plan())
    r = client.post("/api/projects/from-plan", files={"file": ("우리집.png", PNG_1PX, "image/png")})
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["name"] == "우리집" and p["scan"]["source"] == "floorplan_image" and p["scan"]["usdz"] is None
    assert p["scan"]["scale_from"] == "dimensions"
    assert p["floorplan"]["name"] == "우리집.png" and p["scene"]["glb"]
    room = client.get(f"/api/projects/{p['project_id']}/room").json()
    assert [w["scanned"]["length_m"] for w in room["walls"]] == [5.2, 3.6, 5.2, 3.6]
    assert room["openings"][0]["type"] == "door" and room["objects"] == []
    # 만든 집에 제품을 놓을 수 있다
    sku = client.get("/api/catalog").json()["products"][0]["sku"] if isinstance(client.get("/api/catalog").json(), dict) else client.get("/api/catalog").json()[0]["sku"]
    assert client.post(f"/api/projects/{p['project_id']}/placements", json={"sku": sku, "center_xz": [2.6, 1.8], "yaw_rad": 1.57, "snap": False}).status_code == 200


def test_unreadable_plan_says_why_and_makes_nothing(client):
    from core.plan_read import PlanReadError
    before = len(client.get("/api/projects").json())
    _reader(client, PlanReadError("도면을 읽지 못했어요. 벽이 또렷하게 보이는 도면을 올려 주세요"))
    r = client.post("/api/projects/from-plan", files={"file": ("a.png", PNG_1PX, "image/png")})
    assert r.status_code == 422 and "또렷" in r.text
    _reader(client, _plan(w=90000))
    assert "크기" in client.post("/api/projects/from-plan", files={"file": ("a.png", PNG_1PX, "image/png")}).text
    assert client.post("/api/projects/from-plan", files={"file": ("a.exe", b"MZ")}).status_code == 422
    assert len(client.get("/api/projects").json()) == before


def test_plan_with_scan_corrects_wall_lengths(client):
    pid = _project(client)
    walls = client.get(f"/api/projects/{pid}/room").json()["walls"]
    long = max(walls, key=lambda w: w["scanned"]["length_m"])
    target = round(long["scanned"]["length_m"] + 0.03, 3)
    _reader(client, _plan(w=target * 1000, d=target * 1000 + 900))
    r = client.post(f"/api/projects/{pid}/floorplan", files={"file": ("도면.png", PNG_1PX, "image/png")})
    assert r.status_code == 201, r.text
    assert long["wall_id"] in r.json()["floorplan"]["applied"]["walls"]
    after = {w["wall_id"]: w for w in client.get(f"/api/projects/{pid}/room").json()["walls"]}
    assert after[long["wall_id"]]["measured"] == {**after[long["wall_id"]]["measured"], "length_m": target, "by": "floorplan"}
    # 도면을 빼면 보정도 되돌아간다
    client.delete(f"/api/projects/{pid}/floorplan")
    assert all(w["measured"] is None for w in client.get(f"/api/projects/{pid}/room").json()["walls"])


def _whole_plan(room_w=5.23, openings=()):
    """스캔한 방(안쪽 5.2 × 3.6)이 왼쪽 방인 집 전체 도면. 도면에서는 왼쪽 방 폭이 room_w,
    오른쪽 방(3.9 m)이 붙어 있다. 그림 기준으로 90° 돌아가 있다 (도면 (x, y) = (10 − y, x))."""
    from worker.plan_room import PlanRead, PlanWall
    f = lambda x, y: (round((10 - y) * 1000), round(x * 1000))
    mid = room_w + 0.05
    lines = [((-0.1, -0.1), (mid + 3.95, -0.1), True), ((mid + 3.95, -0.1), (mid + 3.95, 3.7), True),
             ((mid + 3.95, 3.7), (-0.1, 3.7), True), ((-0.1, 3.7), (-0.1, -0.1), True), ((mid, -0.1), (mid, 3.7), False)]
    walls = [PlanWall(x1=f(*a)[0], y1=f(*a)[1], x2=f(*b)[0], y2=f(*b)[1], exterior=e) for a, b, e in lines]
    return PlanRead(readable=True, scale_from="dimensions", walls=walls, openings=list(openings))


def test_plan_finds_where_the_scan_is_and_fixes_that_part(client):
    pid = _project(client)  # 5.2 × 3.6 방 하나
    _reader(client, _whole_plan())
    r = client.post(f"/api/projects/{pid}/floorplan", files={"file": ("도면.png", PNG_1PX, "image/png")})
    assert r.status_code == 201, r.text
    fp = r.json()["floorplan"]
    assert fp["place"]["found"] and fp["place"]["auto"] and fp["applied"]["by"] == "place"
    assert fp["place"]["fit"] > 0.9
    walls = {w["wall_id"]: w for w in client.get(f"/api/projects/{pid}/room").json()["walls"]}
    # 3D는 스캔한 방 그대로 (벽 4개), 가로 벽은 도면 폭 5.23 m로
    assert len(walls) == 4
    assert walls["w1"]["measured"]["length_m"] == pytest.approx(5.23, abs=0.006)
    assert walls["w1"]["measured"]["by"] == "floorplan"
    assert 3.59 <= (walls["w2"]["measured"] or {"length_m": 3.6})["length_m"] <= 3.62
    # 화면에 그릴 것
    view = client.get(f"/api/projects/{pid}/floorplan/place").json()
    assert len(view["scan"]) == 4 and len(view["plan"]["walls"]) == 5 and view["place"]["found"]


def test_person_can_move_the_scan_on_the_plan(client):
    pid = _project(client)
    _reader(client, _whole_plan())
    client.post(f"/api/projects/{pid}/floorplan", files={"file": ("도면.png", PNG_1PX, "image/png")})
    auto = client.get(f"/api/projects/{pid}/floorplan/place").json()["place"]
    # 오른쪽 방 자리로 옮겨 놓았다 → 사람이 놓은 자리로 다시 맞춘다
    moved = {**{k: auto[k] for k in ("rot_deg", "scale", "tx", "ty")}, "ty": auto["ty"] + 5.28}
    r = client.put(f"/api/projects/{pid}/floorplan/place", json=moved)
    assert r.status_code == 200, r.text
    pl = r.json()["floorplan"]["place"]
    assert pl["auto"] is False and pl["ty"] == pytest.approx(moved["ty"])
    # 다시 자동으로
    back = client.put(f"/api/projects/{pid}/floorplan/place", json={"auto": True}).json()["floorplan"]["place"]
    assert back["auto"] and back["ty"] == pytest.approx(auto["ty"], abs=0.02)
    assert client.put(f"/api/projects/{pid}/floorplan/place", json={"rot_deg": 0}).status_code == 422


def test_plan_moves_doors_and_adds_missing_windows_then_undoes(client):
    from worker.plan_room import PlanOpening
    pid = _project(client)  # 문 d1: 위 벽 x 0.6~1.5, 창 win1: 오른쪽 벽
    before = client.get(f"/api/projects/{pid}/room").json()
    # 도면: 같은 문이 x 0.7~1.6 (10 cm 옆), 아래 벽에 스캔이 놓친 창 x 1.0~2.5
    ops = [PlanOpening(type="door", wall=2, offset_mm=7630, width_mm=900),
           PlanOpening(type="window", wall=0, offset_mm=1100, width_mm=1500)]
    _reader(client, _whole_plan(openings=ops))
    fp = client.post(f"/api/projects/{pid}/floorplan", files={"file": ("도면.png", PNG_1PX, "image/png")}).json()["floorplan"]
    assert fp["applied"]["openings"] == ["d1"] and len(fp["applied"]["added"]) == 1
    room = client.get(f"/api/projects/{pid}/room").json()
    ops_now = {o["opening_id"]: o for o in room["openings"]}
    walls = {w["wall_id"]: w for w in room["walls"]}
    d1, w3 = ops_now["d1"], walls["w3"]
    x0 = min(w3["start"][0], w3["end"][0])
    assert d1["offset_m"] + x0 == pytest.approx(0.7, abs=0.02) and d1["width_m"] == pytest.approx(0.9)
    added = ops_now[fp["applied"]["added"][0]]
    assert added["type"] == "window" and added["wall_id"] == "w1" and added["width_m"] == pytest.approx(1.5)
    # 3D 벽선도 도면 벽 면으로 옮겨졌다 (오른쪽 벽이 바깥으로 조금, 길이는 도면 치수)
    assert max(walls["w2"]["start"][0], walls["w2"]["end"][0]) > 5.203
    assert walls["w1"]["measured"]["length_m"] == pytest.approx(5.23, abs=0.006)
    # 도면을 빼면 스캔 그대로
    client.delete(f"/api/projects/{pid}/floorplan")
    after = client.get(f"/api/projects/{pid}/room").json()
    assert after["openings"] == before["openings"]
    assert [(w["start"], w["end"]) for w in after["walls"]] == [(w["start"], w["end"]) for w in before["walls"]]


def test_replacing_with_an_unreadable_plan_goes_back_to_the_scan(client):
    # 맞춘 도면을 못 읽는 도면으로 바꾸면 예전 도면의 벽선·문·창이 3D에 남아 있으면 안 된다
    from core.plan_read import PlanReadError
    from worker.plan_room import PlanOpening
    pid = _project(client)
    before = client.get(f"/api/projects/{pid}/room").json()
    _reader(client, _whole_plan(openings=[PlanOpening(type="window", wall=0, offset_mm=1100, width_mm=1500)]))
    fp = client.post(f"/api/projects/{pid}/floorplan", files={"file": ("도면.png", PNG_1PX, "image/png")}).json()["floorplan"]
    assert fp["applied"]["added"]
    _reader(client, PlanReadError("도면을 읽지 못했어요"))
    r = client.post(f"/api/projects/{pid}/floorplan", files={"file": ("다른 도면.png", PNG_1PX, "image/png")})
    assert r.status_code == 201 and r.json()["floorplan"]["applied"] is None
    after = client.get(f"/api/projects/{pid}/room").json()
    assert after["openings"] == before["openings"]
    assert [(w["start"], w["end"]) for w in after["walls"]] == [(w["start"], w["end"]) for w in before["walls"]]
    assert all(not w["measured"] or w["measured"].get("by") != "floorplan" for w in after["walls"])


def test_place_needs_a_plan(client):
    pid = _project(client)
    assert client.get(f"/api/projects/{pid}/floorplan/place").status_code == 404


def test_plan_that_cannot_be_read_is_still_attached(client):
    from core.plan_read import PlanReadError
    pid = _project(client)
    _reader(client, PlanReadError("도면을 읽지 못했어요"))
    r = client.post(f"/api/projects/{pid}/floorplan", files={"file": ("도면.png", PNG_1PX, "image/png")})
    assert r.status_code == 201 and r.json()["floorplan"]["applied"] is None and "읽지" in r.json()["floorplan"]["note"]


def _walls(client, pid):
    return {w["wall_id"]: w for w in client.get(f"/api/projects/{pid}/room").json()["walls"]}


def test_one_measured_wall_corrects_the_other_walls(client):
    pid = _project(client)
    before = _walls(client, pid)
    long = max(before.values(), key=lambda w: w["scanned"]["length_m"])
    scan = long["scanned"]["length_m"]
    target = round(scan * 1.01, 3)
    r = client.put(f"/api/projects/{pid}/walls/{long['wall_id']}/measured", json={"length_m": target, "by": "customer"})
    assert r.status_code == 200, r.text
    after = _walls(client, pid)
    assert after[long["wall_id"]]["measured"]["by"] == "customer"
    others = [w for k, w in after.items() if k != long["wall_id"]]
    assert all(w["measured"]["by"] == "reference" for w in others)
    for w in others:
        s = w["scanned"]["length_m"]
        assert s < w["measured"]["length_m"] <= round(s * 1.01, 3) + 1e-9
    # 길이가 같은 맞은편 벽은 잰 값과 똑같아진다
    twin = next(w for w in others if abs(w["scanned"]["length_m"] - scan) < 0.01)
    assert twin["measured"]["length_m"] == target
    # 잰 값을 지우면 바로잡은 값도 같이 사라진다
    assert client.delete(f"/api/projects/{pid}/walls/{long['wall_id']}/measured").status_code == 200
    assert all(w["measured"] is None for w in _walls(client, pid).values())


def test_height_only_measurement_does_not_touch_other_walls(client):
    pid = _project(client)
    client.put(f"/api/projects/{pid}/walls/w1/measured", json={"height_m": 2.35, "by": "customer"})
    after = _walls(client, pid)
    assert after["w1"]["measured"]["height_m"] == 2.35
    assert all(w["measured"] is None for k, w in after.items() if k != "w1")


def test_reference_keeps_other_measured_values_of_a_wall(client):
    pid = _project(client)
    client.put(f"/api/projects/{pid}/walls/w2/measured", json={"height_m": 2.35, "by": "technician"})
    walls = _walls(client, pid)
    scan = walls["w1"]["scanned"]["length_m"]
    client.put(f"/api/projects/{pid}/walls/w1/measured", json={"length_m": round(scan * 1.01, 3), "by": "customer"})
    w2 = _walls(client, pid)["w2"]["measured"]
    assert w2["height_m"] == 2.35 and w2["by"] == "reference" and w2["length_m"] > _walls(client, pid)["w2"]["scanned"]["length_m"]
    client.delete(f"/api/projects/{pid}/walls/w1/measured")
    w2 = _walls(client, pid)["w2"]["measured"]
    assert w2["height_m"] == 2.35 and w2["length_m"] is None


def test_measurement_far_from_the_scan_is_refused(client):
    pid = _project(client)
    scan = _walls(client, pid)["w1"]["scanned"]["length_m"]
    r = client.put(f"/api/projects/{pid}/walls/w1/measured", json={"length_m": round(scan * 1.5, 3), "by": "customer"})
    assert r.status_code == 422
    assert "다시" in r.json()["detail"]


def test_plan_home_is_corrected_from_one_measured_wall(client):
    # 치수 없는 도면을 방문 폭으로 어림해 5.2 m로 읽은 벽이 실제로는 5.8 m (12% 길다)
    _reader(client, _plan().model_copy(update={"scale_from": "door_width"}))
    pid = client.post("/api/projects/from-plan", files={"file": ("우리집.png", PNG_1PX, "image/png")}).json()["project_id"]
    walls = _walls(client, pid)
    long = max(walls.values(), key=lambda w: w["scanned"]["length_m"])
    target = round(long["scanned"]["length_m"] * 1.12, 3)
    r = client.put(f"/api/projects/{pid}/walls/{long['wall_id']}/measured", json={"length_m": target, "by": "customer"})
    assert r.status_code == 200, r.text
    after = _walls(client, pid)
    short = min(after.values(), key=lambda w: w["scanned"]["length_m"])
    assert short["measured"]["by"] == "reference"
    assert short["measured"]["length_m"] == pytest.approx(short["scanned"]["length_m"] * 1.12, rel=0.01)
    # 도면 집도 말이 안 되게 다른 값은 받지 않는다
    assert client.put(f"/api/projects/{pid}/walls/{long['wall_id']}/measured",
                      json={"length_m": round(long["scanned"]["length_m"] * 3, 3), "by": "customer"}).status_code == 422
