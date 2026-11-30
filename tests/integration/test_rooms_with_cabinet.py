"""방 목록은 맞춤장·꾸미기 가구가 있어도 열린다 (카탈로그에 없는 decor: 배치 때문에 404가 나던 것)."""
from api import main
from core.service import Service
from fastapi.testclient import TestClient

REAL = main.config.ROOT / "data" / "samples" / "ugscan_2026-11-18.usdz"


def test_rooms_ok_with_cabinet(tmp_path):
    svc = Service(storage=tmp_path / "st")
    main.app.dependency_overrides[main.get_service] = lambda: svc
    try:
        c = TestClient(main.app)
        with open(REAL, "rb") as f:
            pid = c.post("/api/projects", files={"file": ("h.usdz", f)}, data={"scanned_by": "customer"}).json()["project_id"]
        assert c.post(f"/api/projects/{pid}/cabinets", json={"kind": "fridge"}).status_code == 200
        r = c.get(f"/api/projects/{pid}/rooms")
        assert r.status_code == 200, r.text
    finally:
        main.app.dependency_overrides.clear()
