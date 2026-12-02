"""구글 로그인: 처음이면 가입, 같은 이메일이면 기존 계정에 연결, 기사는 정보 받고 승인 대기."""
import pytest
from fastapi.testclient import TestClient

from api import main
from core import google_auth
from core.service import Service

CLIENT_ID = "test-client.apps.googleusercontent.com"
ADMIN = ("admin@housetwin.test", "admin-pass-1234")


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("USE_BLENDER", "0")
    monkeypatch.setenv("ADMIN_EMAIL", ADMIN[0])
    monkeypatch.setenv("ADMIN_PASSWORD", ADMIN[1])
    monkeypatch.setenv("GOOGLE_CLIENT_ID", CLIENT_ID)
    svc = Service(storage=tmp_path)
    main.app.dependency_overrides[main.get_service] = lambda: svc
    main.reset_login_limits()
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()


def fake_google(monkeypatch, **over):
    """구글 tokeninfo 응답 흉내. credential 문자열이 곧 이메일."""
    def info(credential):
        if credential == "broken-token":
            raise google_auth.GoogleError("구글 확인 실패")
        base = {"aud": CLIENT_ID, "iss": "https://accounts.google.com", "sub": "sub-" + credential.lower(),  # 진짜 구글 sub는 대소문자와 상관없이 그대로
                "email": credential, "email_verified": "true", "name": "구글 사람", "exp": "9999999999"}
        base.update(over)
        return base
    monkeypatch.setattr(google_auth, "fetch_tokeninfo", info)


def g(c, cred, **body):
    return c.post("/api/auth/google", json={"credential": cred, **body})


def bearer(tok):
    return {"Authorization": f"Bearer {tok}"}


def test_config_gives_client_id(client):
    assert client.get("/api/auth/google/config").json() == {"client_id": CLIENT_ID}


def test_config_empty_when_not_set(client, monkeypatch):
    monkeypatch.delenv("GOOGLE_CLIENT_ID")
    assert client.get("/api/auth/google/config").json() == {"client_id": None}
    assert g(client, "a@gmail.com").status_code == 503


def test_first_google_login_makes_customer(client, monkeypatch):
    fake_google(monkeypatch)
    r = g(client, "New@Gmail.com")
    assert r.status_code == 200, r.text
    u = r.json()["user"]
    assert u["role"] == "customer" and u["status"] == "active"
    assert u["email"] == "new@gmail.com" and u["name"] == "구글 사람" and u["google"] is True
    assert "google_sub" not in u and "pw" not in u
    assert client.get("/api/auth/me", headers=bearer(r.json()["token"])).json()["user_id"] == u["user_id"]
    # 두 번째도 같은 계정
    assert g(client, "new@gmail.com").json()["user"]["user_id"] == u["user_id"]
    # 비밀번호가 없으니 비밀번호 로그인은 안 됨
    assert client.post("/api/auth/login", json={"email": "new@gmail.com", "password": "x"}).status_code == 401


def test_same_email_links_existing_account(client, monkeypatch):
    fake_google(monkeypatch)
    s = client.post("/api/auth/signup", json={"email": "kim@gmail.com", "password": "pass-word-1",
                                              "name": "김지예", "role": "customer"}).json()
    r = g(client, "kim@gmail.com")
    assert r.status_code == 200
    u = r.json()["user"]
    assert u["user_id"] == s["user"]["user_id"] and u["name"] == "김지예" and u["google"] is True
    # 남이 내 이메일로 먼저 비밀번호 가입해 뒀을 수 있어서, 구글로 처음 연결하면 그 비밀번호는 끈다
    assert client.post("/api/auth/login", json={"email": "kim@gmail.com", "password": "pass-word-1"}).status_code == 401
    assert g(client, "kim@gmail.com").json()["user"]["user_id"] == s["user"]["user_id"]


def test_other_google_account_with_same_email_refused(client, monkeypatch):
    fake_google(monkeypatch)
    first = g(client, "lee@gmail.com").json()["user"]
    fake_google(monkeypatch, sub="sub-someone-else")
    assert g(client, "lee@gmail.com").status_code in (401, 403)
    fake_google(monkeypatch)
    assert g(client, "lee@gmail.com").json()["user"]["user_id"] == first["user_id"]


def test_unverified_email_refused(client, monkeypatch):
    fake_google(monkeypatch, email_verified="false")
    assert g(client, "x@gmail.com").status_code == 401


def test_wrong_audience_refused(client, monkeypatch):
    fake_google(monkeypatch, aud="someone-else")
    assert g(client, "x@gmail.com").status_code == 401


def test_wrong_issuer_refused(client, monkeypatch):
    fake_google(monkeypatch, iss="https://evil.example")
    assert g(client, "x@gmail.com").status_code == 401


def test_google_failure_is_401(client, monkeypatch):
    fake_google(monkeypatch)
    assert g(client, "broken-token").status_code == 401


def test_technician_needs_info_then_pending(client, monkeypatch):
    fake_google(monkeypatch)
    r = g(client, "tech@gmail.com", role="technician")
    assert r.status_code == 428
    r = g(client, "tech@gmail.com", role="technician", phone="010-1", center="강남", employee_no="A1")
    assert r.status_code == 200, r.text
    u = r.json()["user"]
    assert u["role"] == "technician" and u["status"] == "pending" and u["center"] == "강남"


def test_suspended_blocked(client, monkeypatch):
    fake_google(monkeypatch)
    uid = g(client, "t@gmail.com", role="technician", phone="1", center="c", employee_no="n").json()["user"]["user_id"]
    adm = client.post("/api/auth/login", json={"email": ADMIN[0], "password": ADMIN[1]}).json()["token"]
    client.patch(f"/api/admin/technicians/{uid}", json={"status": "suspended"}, headers=bearer(adm))
    assert g(client, "t@gmail.com").status_code == 403


def test_admin_email_not_linked(client, monkeypatch):
    fake_google(monkeypatch)
    assert g(client, ADMIN[0]).status_code == 403


def test_extra_fields_refused(client, monkeypatch):
    fake_google(monkeypatch)
    assert g(client, "a@gmail.com", role="admin").status_code == 422
