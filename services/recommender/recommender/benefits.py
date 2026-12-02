"""LGE.COM 할인 (할인 시트 → data/catalog/discounts.json). 순수 Python.

- 쿠폰: 시트 상품_카탈로그의 '쿠폰할인'. 확정 할인으로 가격·합계에 넣는다.
- 카드 결제일 할인: 카드사 조건과 카드사별 월 한도가 있어 확정가에 넣지 않고 '최대 얼마 더'로 따로 보여 준다.
- 시트 판매가가 우리 카탈로그 판매가와 다르면 그 모델 할인은 넣지 않고 '확인 필요'.
- 금액은 시트 값 그대로 쓴다. 할인율로 금액을 새로 지어내지 않는다.
"""
from __future__ import annotations

import re

CARD_TITLE = "결제일 할인 7%"
NOTICE = "최종 혜택은 결제 시점의 LGE.COM·카드사 안내가 우선이에요."


def _int(v) -> int | None:
    s = str(v if v is not None else "").replace(",", "").strip()
    return int(float(s)) if re.fullmatch(r"\d+(\.\d+)?", s) else None


def _card_rule(master_rows: list[dict]) -> dict:
    row = next((r for r in master_rows if r.get("제목", "").strip() == CARD_TITLE), None)
    if row is None:
        return {"title": None, "issuers": [], "monthly_cap_krw": None, "rate": None, "items": {}}
    cond = row.get("받는_조건", "")
    m = re.search(r"대상 카드:\s*([^/]+(?:/[^/]+?)*?)\s*(?:/ |$)", cond)
    issuers = [x.strip() for x in m.group(1).split("/") if x.strip()] if m else []
    cap = re.search(r"월\s*(\d+)\s*만원\s*한도", cond)
    return {"benefit_id": row.get("benefit_id"), "title": CARD_TITLE, "issuers": issuers,
            "monthly_cap_krw": int(cap.group(1)) * 10_000 if cap else None,
            "rate": _int(row.get("최대_할인율(%)")), "condition": cond,
            "source_url": row.get("대표_URL"), "checked_at": row.get("최종_확인시각"), "items": {}}


def build_snapshot(summary_rows: list[dict], master_rows: list[dict], catalog_rows: list[dict], our_skus: set[str]) -> dict:
    """시트 탭(요약_현황·혜택_마스터·상품_카탈로그) 행 → discounts.json 내용."""
    meta = {r.get("항목", "").strip(): r.get("값", "").strip() for r in summary_rows}
    checked = meta.get("기준시각(KST)")
    day = (checked or "")[:10]
    card = _card_rule(master_rows)
    discounts = []
    for r in catalog_rows:
        sku = r.get("모델코드", "").strip()
        if sku not in our_skus or r.get("상태", "").strip() != "ACTIVE":
            continue
        base = _int(r.get("판매가"))
        if base is None:
            continue
        coupon, card_amt = _int(r.get("쿠폰할인")) or 0, _int(r.get("카드할인액")) or 0
        if coupon:
            discounts.append({"sku": sku, "kind": "coupon", "channel": "LGE.COM", "start": day, "end": "상시", "stackable": False,
                              "condition": "LGE.COM 상품 쿠폰", "amount_krw": coupon, "base_price_krw": base,
                              "max_benefit_price_krw": _int(r.get("최대혜택가")),
                              "source_url": r.get("출처_URL"), "checked_at": checked, "verified": True})
        if card_amt and card["title"]:
            card["items"][sku] = {"base_price_krw": base, "amount_krw": card_amt}
    return {"_note": "할인 시트(LGE.COM 수집)에서 가져온 값. 손으로 고치지 말고 scripts/import_benefits.py로 다시 받는다. "
                     "항목: sku, channel, start, end(YYYY-MM-DD 또는 상시), stackable, condition, amount_krw 또는 rate, source_url, checked_at, verified. "
                     "하나라도 비었거나 verified가 false거나 base_price_krw가 지금 판매가와 다르면 계산에 넣지 않고 '확인 필요'로 보여 준다.",
            "snapshot": {"source": "할인 시트 (LGE.COM 수집)", "checked_at": checked, "status": meta.get("수집상태"), "notice": NOTICE},
            "discounts": sorted(discounts, key=lambda d: d["sku"]), "card": card}


def benefit_of(snap: dict, sku: str, price_krw: int | None) -> dict:
    """한 제품의 할인. status: '적용' / '확인 필요'(판매가가 달라요) / None(할인 정보 없음)."""
    none = {"status": None, "coupon_krw": 0, "price_after_coupon_krw": price_krw, "card_krw": 0, "max_benefit_price_krw": None, "reason": None}
    if price_krw is None:
        return none
    coupon = next((d for d in snap.get("discounts", []) if d.get("sku") == sku and d.get("kind") == "coupon"), None)
    card = (snap.get("card") or {}).get("items", {}).get(sku)
    if coupon is None and card is None:
        return none
    base = (coupon or card)["base_price_krw"]
    if base != price_krw:
        return {**none, "status": "확인 필요", "reason": f"할인 시트 판매가({base:,}원)가 지금 판매가와 달라요"}
    c = coupon["amount_krw"] if coupon else 0
    k = card["amount_krw"] if card else 0
    return {"status": "적용", "coupon_krw": c, "price_after_coupon_krw": price_krw - c, "card_krw": k,
            "max_benefit_price_krw": price_krw - c - k, "reason": None}


def total_of(snap: dict, lines: list[tuple[str, int | None]]) -> dict:
    """여러 제품 합계. 쿠폰은 더하고, 카드 할인은 카드사별 월 한도를 넘지 않게 자른다."""
    lst = cp = card = check = unknown = 0
    for sku, price in lines:
        if price is None:
            unknown += 1
            continue
        b = benefit_of(snap, sku, price)
        lst += price
        cp += b["coupon_krw"]
        card += b["card_krw"]
        check += b["status"] == "확인 필요"
    cap = (snap.get("card") or {}).get("monthly_cap_krw")
    capped = cap is not None and card > cap
    return {"list_krw": lst, "coupon_krw": cp, "after_coupon_krw": lst - cp, "card_krw": cap if capped else card,
            "card_capped": capped, "needs_check": check, "unknown_price": unknown}
