// 할인 표시 (apps/web/js/benefit.js). 실행: node --test tests/web/*.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { priceTagHtml, sumBenefits, totalHtml } from "../../apps/web/js/benefit.js";

const ON = { status: "적용", coupon_krw: 150000, price_after_coupon_krw: 1790000, card_krw: 125300, max_benefit_price_krw: 1664700 };
const CHECK = { status: "확인 필요", coupon_krw: 0, price_after_coupon_krw: 2190000, card_krw: 0, reason: "할인 시트 판매가(2,250,000원)가 지금 판매가와 달라요" };
const META = { checked_at: "2026-12-02 15:28:06 KST", notice: "최종 혜택은 결제 시점의 LGE.COM·카드사 안내가 우선이에요.", card: { monthly_cap_krw: 1000000, issuers: ["신한", "현대"] } };

test("쿠폰이 있으면 정가를 긋고 쿠폰 적용가를 보여 준다", () => {
  const h = priceTagHtml(1940000, ON);
  assert.match(h, /<s>1,940,000원<\/s>/);
  assert.match(h, /1,790,000원/);
  assert.match(h, /카드 결제 시 최대 1,664,700원/);
});

test("판매가가 달라 확인 필요면 정가만, 할인 확인 필요 표시", () => {
  const h = priceTagHtml(2190000, CHECK);
  assert.match(h, /2,190,000원/);
  assert.doesNotMatch(h, /<s>/);
  assert.match(h, /할인 확인 필요/);
});

test("할인 정보가 없으면 판매가만", () => {
  assert.equal(priceTagHtml(450000, null), `<span class="bn-now">450,000원</span>`);
  assert.equal(priceTagHtml(null, null), "");
});

test("합계: 쿠폰은 더하고 카드는 월 한도로 자른다", () => {
  const t = sumBenefits([{ price: 1940000, b: ON }, { price: 1940000, b: ON }, { price: 2190000, b: CHECK }, { price: null, b: null }], { card: { monthly_cap_krw: 200000 } });
  assert.equal(t.list, 1940000 * 2 + 2190000);
  assert.equal(t.coupon, 300000);
  assert.equal(t.after, t.list - 300000);
  assert.equal(t.card, 200000);
  assert.equal(t.capped, true);
  assert.equal(t.check, 1);
  assert.equal(t.unknown, 1);
});

test("합계 HTML: 쿠폰 적용 합계, 카드 최대 더, 기준 시각과 안내 문구", () => {
  const h = totalHtml(sumBenefits([{ price: 1940000, b: ON }], META), META);
  assert.match(h, /1,790,000원/);
  assert.match(h, /쿠폰 -150,000원/);
  assert.match(h, /최대 125,300원 더/);
  assert.match(h, /12\/2 15:28 기준/);
  assert.match(h, /결제 시점/);
});

test("합계 HTML: 할인이 하나도 없으면 아무것도 안 붙인다", () => {
  assert.equal(totalHtml(sumBenefits([{ price: 450000, b: null }], META), META), "");
});
