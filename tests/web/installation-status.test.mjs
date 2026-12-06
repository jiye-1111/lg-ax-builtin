import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

Object.defineProperty(globalThis, "localStorage", { value: { getItem: () => null, setItem: () => {}, removeItem: () => {} }, configurable: true });
globalThis.window = globalThis;
globalThis.location = { hash: "", origin: "http://localhost", search: "" };
globalThis.document = { getElementById: () => null, querySelector: () => null, addEventListener: () => {} };
const { shownVerdict, LABEL, VCOLOR } = await import("../../apps/web/js/core.js");
const { fitCardHtml } = await import("../../apps/web/js/guide.js");

test("conditional and unknown keep their status, wording and non-green colour", () => {
  assert.equal(shownVerdict("conditional"), "conditional");
  assert.equal(shownVerdict("unknown"), "unknown");
  assert.match(LABEL.conditional, /확인|조건/);
  assert.notEqual(VCOLOR.conditional, VCOLOR.fit);
});

test("a conditional clearance is visible and never becomes an installation promise", () => {
  const html = fitCardHtml({ verdict: "conditional", reasons: [{ code: "clearance_unknown", verdict: "conditional", label: "제품 뒤 여유를 확인해 주세요" }] });
  assert.match(html, /v-conditional/);
  assert.match(html, /제품 뒤 여유를 확인해 주세요/);
  assert.doesNotMatch(html, /설치 가능합니다|설치 가능해요|v-fit/);
});

test("unknown check and unsupported reason stay visible and escaped", () => {
  const html = fitCardHtml({ verdict: "unknown", reasons: [{ code: "new_model_rule", verdict: "unknown", label: "<img src=x>모델 기준 미확인" }] });
  assert.match(html, /v-unknown/);
  assert.match(html, /모델 기준 미확인/);
  assert.match(html, /&lt;img/);
  assert.doesNotMatch(html, /<img|설치 가능합니다/);
});

test("body fit is explicitly a space result and requires separate installation checks", () => {
  const html = fitCardHtml({ verdict: "fit", reasons: [] });
  assert.match(html, /공간|배치/);
  assert.match(html, /설치.*별도|설치.*확인/);
  assert.doesNotMatch(html, /설치 가능합니다|설치 승인/);
});

test("plan-only dimension checks and actual failures retain their reasons", () => {
  const plan = fitCardHtml({ verdict: "conditional", reasons: [{ code: "plan_only", verdict: "conditional", label: "도면 벽 실측 필요" }] });
  assert.match(plan, /도면 벽 실측 필요/);
  const blocked = fitCardHtml({ verdict: "no_fit", reasons: [{ code: "overlaps_placement", verdict: "no_fit", label: "냉장고와 겹쳐요" }] });
  assert.match(blocked, /v-no_fit/);
  assert.match(blocked, /냉장고와 겹쳐요/);
});

test("Hauni and selected-product badges do not claim overall installation approval", async () => {
  const kitchen = await readFile(new URL("../../apps/web/js/kitchenplan.js", import.meta.url), "utf8");
  const remodel = await readFile(new URL("../../apps/web/js/remodel.js", import.meta.url), "utf8");
  assert.equal(/ok:\s*\["설치 가능"/.test(kitchen), false);
  assert.equal(/conditional:\s*"배치가 가능합니다!/.test(remodel), false);
  assert.equal(remodel.includes('설치하기 어려운 자리는 없어요'), false);
  assert.equal(remodel.includes('["conditional", "unknown"].includes(x.verdict)'), true);
});

test("studio theme and 3D use amber instead of green for conditional", async () => {
  const css = await readFile(new URL("../../apps/web/studio.css", import.meta.url), "utf8");
  const viewer = await readFile(new URL("../../apps/web/js/viewer.js", import.meta.url), "utf8");
  assert.equal(/--cond:\s*#1e7a4f/i.test(css), false);
  assert.equal(/conditional:\s*0x1e7a4f/i.test(viewer), false);
});
