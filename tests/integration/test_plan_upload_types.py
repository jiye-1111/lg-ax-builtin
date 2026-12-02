"""도면은 png·jpg·jpeg·jfif·webp·pdf로 올릴 수 있다 (윈도에서 받은 사진은 .jfif로 저장되기도 한다)."""
import pytest
from fastapi.testclient import TestClient

from api import main
from core.service import Service

JPG = b"\xff\xd8\xff\xe0" + b"\0" * 16


@pytest.fixture
def client(tmp_path):
    svc = Service(storage=tmp_path / "st")
    main.app.dependency_overrides[main.get_service] = lambda: svc
    yield TestClient(main.app), svc
    main.app.dependency_overrides.clear()


@pytest.mark.parametrize("name", ["도면.jfif", "도면.JFIF"])
def test_jfif_is_a_jpg_plan(client, name):
    from core.plan_read import PlanReadError
    c, svc = client
    svc.plan_reader = lambda *a: (_ for _ in ()).throw(PlanReadError("읽지 못함"))
    with open(main.config.ROOT / "data" / "samples" / "synthetic_room.usdz", "rb") as f:
        pid = c.post("/api/projects", files={"file": ("home.usdz", f)}, data={"scanned_by": "customer"}).json()["project_id"]
    r = c.post(f"/api/projects/{pid}/floorplan", files={"file": (name, JPG, "image/jpeg")})
    assert r.status_code == 201, r.text
    assert r.json()["floorplan"]["content_type"] == "image/jpeg"
