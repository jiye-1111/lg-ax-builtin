"""할인 시트 할인이 카탈로그 응답에 붙는다 (docs/catalog-sources.md '할인')."""
import pytest
from fastapi.testclient import TestClient

from api import main
from core.service import Service

ON = "BEF3AMB4E"      # 판매가가 시트와 같다 → 쿠폰 적용
DIFF = "FQ17GU1ED2"   # 시트 판매가가 다르다 → 확인 필요
NONE = "G646GBB031"   # 시트에 할인 없음


@pytest.fixture(scope="module")
def c(tmp_path_factory):
    svc = Service(storage=tmp_path_factory.mktemp("st"))
    main.app.dependency_overrides[main.get_service] = lambda: svc
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()


def test_catalog_products_carry_their_benefit(c):
    ps = {p["sku"]: p for p in c.get("/api/catalog").json()}
    b = ps[ON]["benefit"]
    assert b["status"] == "적용" and b["price_after_coupon_krw"] == ps[ON]["price_krw"] - b["coupon_krw"] and b["coupon_krw"] > 0
    assert ps[DIFF]["benefit"]["status"] == "확인 필요"
    assert ps[NONE]["benefit"] is None


def test_family_variants_carry_the_same_benefit(c):
    vs = {v["sku"]: v for f in c.get("/api/catalog/families").json() for v in f["variants"]}
    assert vs[ON]["benefit"]["status"] == "적용"
    assert vs[NONE]["benefit"] is None


def test_benefit_meta_has_time_card_rule_and_notice(c):
    m = c.get("/api/catalog/benefits").json()
    assert m["checked_at"].endswith("KST")
    assert m["card"]["monthly_cap_krw"] == 1_000_000 and m["card"]["issuers"]
    assert "items" not in m["card"]
    assert "결제 시점" in m["notice"]
