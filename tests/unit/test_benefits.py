"""할인 시트 → discounts.json, 제품별·합계 할인 계산 (docs/catalog-sources.md '할인')."""
from recommender.benefits import benefit_of, build_snapshot, total_of

SUMMARY = [{"항목": "기준시각(KST)", "값": "2026-12-02 15:28:06 KST"}, {"항목": "수집상태", "값": "ok"}]
MASTER = [{"benefit_id": "card_7", "제목": "결제일 할인 7%", "분류": "카드·결제", "최대_할인율(%)": "7",
           "받는_조건": "대상 카드: 신한/현대/KB국민/롯데/우리카드 / 제외: 체크카드 / 결제일 할인은 카드사별로 월 100만원 한도로 할인 적용되며",
           "대표_URL": "https://www.lge.co.kr/benefits/exhibitions/detail-PE00482011", "최종_확인시각": "2026-12-02 15:28:06 KST"}]
CAT = [
    {"모델코드": "BEF3AMB4E", "판매가": "1940000", "쿠폰할인": "150000", "카드할인율(%)": "7", "카드할인액": "125300",
     "최대혜택가": "1664700", "상태": "ACTIVE", "출처_URL": "https://www.lge.co.kr/cooktop/bef3amb4e"},
    {"모델코드": "TR15WV5", "판매가": "450000", "쿠폰할인": "0", "카드할인율(%)": "0", "카드할인액": "0",
     "최대혜택가": "450000", "상태": "ACTIVE", "출처_URL": "https://www.lge.co.kr/x/tr15wv5"},
    {"모델코드": "OLD1", "판매가": "1000000", "쿠폰할인": "100000", "카드할인율(%)": "7", "카드할인액": "63000",
     "최대혜택가": "837000", "상태": "SOLD_OUT", "출처_URL": "https://www.lge.co.kr/x/old1"},
    {"모델코드": "NOTOURS", "판매가": "1000000", "쿠폰할인": "100000", "카드할인율(%)": "", "카드할인액": "",
     "최대혜택가": "900000", "상태": "ACTIVE", "출처_URL": "https://www.lge.co.kr/x/n"},
    {"모델코드": "FQ17GU1ED2", "판매가": "2250000", "쿠폰할인": "200000", "카드할인율(%)": "7", "카드할인액": "143500",
     "최대혜택가": "1906500", "상태": "ACTIVE", "출처_URL": "https://www.lge.co.kr/x/fq"},
]
OURS = {"BEF3AMB4E", "TR15WV5", "OLD1", "FQ17GU1ED2"}


def snap():
    return build_snapshot(SUMMARY, MASTER, CAT, OURS)


def test_snapshot_keeps_only_our_active_models_with_a_benefit():
    s = snap()
    skus = {d["sku"] for d in s["discounts"]}
    assert skus == {"BEF3AMB4E", "FQ17GU1ED2"}  # 할인 0원·품절·우리 카탈로그에 없는 모델은 뺀다
    assert set(s["card"]["items"]) == {"BEF3AMB4E", "FQ17GU1ED2"}
    assert s["snapshot"]["checked_at"] == "2026-12-02 15:28:06 KST"
    assert s["snapshot"]["status"] == "ok"


def test_coupon_entry_fits_existing_discount_rules():
    d = next(d for d in snap()["discounts"] if d["sku"] == "BEF3AMB4E")
    assert d["amount_krw"] == 150_000 and d["base_price_krw"] == 1_940_000
    assert d["verified"] is True and d["stackable"] is False
    assert d["channel"] == "LGE.COM" and d["end"] == "상시"
    assert d["source_url"] == "https://www.lge.co.kr/cooktop/bef3amb4e"


def test_card_rule_reads_issuers_and_monthly_cap_from_the_sheet():
    c = snap()["card"]
    assert c["issuers"] == ["신한", "현대", "KB국민", "롯데", "우리카드"]
    assert c["monthly_cap_krw"] == 1_000_000
    assert c["rate"] == 7
    assert c["items"]["BEF3AMB4E"] == {"base_price_krw": 1_940_000, "amount_krw": 125_300}


def test_benefit_when_sale_price_matches():
    b = benefit_of(snap(), "BEF3AMB4E", 1_940_000)
    assert b["status"] == "적용"
    assert b["coupon_krw"] == 150_000
    assert b["price_after_coupon_krw"] == 1_790_000
    assert b["card_krw"] == 125_300
    assert b["max_benefit_price_krw"] == 1_664_700


def test_benefit_needs_check_when_sale_price_differs():
    b = benefit_of(snap(), "FQ17GU1ED2", 2_190_000)  # 우리 판매가 219만, 시트 225만
    assert b["status"] == "확인 필요"
    assert b["coupon_krw"] == 0 and b["price_after_coupon_krw"] == 2_190_000 and b["card_krw"] == 0
    assert "판매가" in b["reason"]


def test_no_benefit_for_unknown_model_or_missing_price():
    assert benefit_of(snap(), "TR15WV5", 450_000)["status"] is None
    assert benefit_of(snap(), "BEF3AMB4E", None)["status"] is None


def test_total_sums_coupons_but_caps_card_at_monthly_limit():
    s = snap()
    s["card"]["monthly_cap_krw"] = 200_000
    t = total_of(s, [("BEF3AMB4E", 1_940_000), ("BEF3AMB4E", 1_940_000), ("FQ17GU1ED2", 2_190_000), ("X", None)])
    assert t["list_krw"] == 1_940_000 * 2 + 2_190_000
    assert t["coupon_krw"] == 300_000
    assert t["after_coupon_krw"] == t["list_krw"] - 300_000
    assert t["card_krw"] == 200_000  # 250,600원이지만 카드사별 월 한도
    assert t["card_capped"] is True
    assert t["needs_check"] == 1 and t["unknown_price"] == 1


def test_total_without_any_benefit():
    t = total_of(snap(), [("TR15WV5", 450_000)])
    assert t["coupon_krw"] == 0 and t["card_krw"] == 0 and t["card_capped"] is False
