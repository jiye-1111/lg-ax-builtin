// 우리 집 추천 조합 카드 (apps/web/js/homecombos.js). 실행: node --test tests/web/*.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { combosHtml } from "../../apps/web/js/homecombos.js";

const card = (over = {}) => ({
  id: "cand_1", type_ko: "균형형", layout_ko: "일자형", spec: {}, island: null, checks: ["천장 높이 확인"],
  apps: { fridges: [{ sku: "F1", recommended: true }], dishwasher: { sku: "D1" }, cooktop: null },
  walls: [{ wall_id: "w1", roles: ["tall", "sink", "dishwasher"] }],
  score: { total: 80, parts: { flow: 30, counter: 20, storage: 10, keep: null, design: 9 }, why: { keep: "설비 모름" } }, ...over,
});

test("가격은 카탈로그 값만 더하고 모르면 지어내지 않는다", () => {
  const all = combosHtml({ list: [card()] }, { priceOf: (s) => ({ F1: 1000000, D1: 500000 })[s] });
  assert.match(all, /1,500,000원/);
  const part = combosHtml({ list: [card()] }, { priceOf: (s) => ({ F1: 1000000 })[s] ?? null });
  assert.match(part, /가격 정보 없는 1개/);
  const none = combosHtml({ list: [card()] }, { priceOf: () => null });
  assert.match(none, /가격 정보 없음/);
  assert.doesNotMatch(none, /\d원/);
});

test("계산 안 한 점수는 점수로 보이지 않는다 · 추천 제품 표시", () => {
  const h = combosHtml({ list: [card()] });
  assert.match(h, /구조 유지<\/b> 계산 안 함/);
  assert.match(h, /추천 제품/);
});

test("미리보기 중인 카드만 적용 버튼, 나머지는 미리보기 잠금", () => {
  const h = combosHtml({ list: [card(), card({ id: "cand_2" })], previewId: "cand_1" });
  assert.equal((h.match(/data-hc-apply/g) || []).length, 1);
  assert.match(h, /data-hc-preview disabled/);
});

test("빈 결과·처음 상태 안내", () => {
  assert.match(combosHtml({ list: [] }), /자동으로 만들 수 있는 조합이 없었어요/);
  assert.match(combosHtml({}), /추천 받기/);
});

test("뺀 것·더한 것과 이 집에서 뺀 레이아웃의 까닭을 보여 준다", () => {
  const h = combosHtml({ list: [card({ notes: ["벽이 짧아 식기세척기 자리는 뺐어요"] })], excluded: [{ layout_ko: "아일랜드", why: "통로가 모자라요" }] });
  assert.match(h, /식기세척기 자리는 뺐어요/);
  assert.match(h, /이 집에서 뺀 레이아웃 1개/);
  assert.match(h, /아일랜드<\/b> 통로가 모자라요/);
  assert.match(combosHtml({ list: [], excluded: [{ layout_ko: "반도형", why: "x" }] }), /반도형/);
});
test("레퍼런스 미리보기: 반영·바꾼 것·뺀 것과 출처(사진 확인 전)를 보여 준다", async () => {
  const { refsHtml } = await import("../../apps/web/js/homecombos.js");
  const h = refsHtml({ refs: [{ id: "ref_3", title: "코너 + 아일랜드" }], refPreview: { id: "ref_3", layout_ko: "일자형", fit: 0.3,
    report: { applied: ["색·재질: 도어 그레이"], changed: ["레이아웃: 아일랜드형 → 일자형"], excluded: ["아일랜드: 통로가 모자라요"] }, source: "요청서 설명", photo_checked: false } });
  assert.match(h, /반영한 것/); assert.match(h, /바꾼 것/); assert.match(h, /뺀 것/);
  assert.match(h, /아일랜드: 통로가 모자라요/);
  assert.match(h, /사진 확인 전/);
  assert.equal(refsHtml({ refs: [] }), "");
});