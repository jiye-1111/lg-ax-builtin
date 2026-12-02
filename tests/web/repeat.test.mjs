// 파티션 살처럼 같은 간격으로 늘어선 부품: 늘려도 간격은 그대로, 개수가 는다
import test from "node:test";
import assert from "node:assert/strict";
import { rowXs } from "../../apps/web/js/repeat.js";

const REF = Array.from({ length: 12 }, (_, i) => -0.575 + i * (1.15 / 11)); // partition.glb 살 12개 (폭 1.2 m)
const near = (a, b, tol = 1e-6) => assert.ok(Math.abs(a - b) <= tol, `${a} ≉ ${b}`);
const pitch = (xs) => xs[1] - xs[0];

test("기준 폭이면 그대로", () => {
  const xs = rowXs(REF, 1.2, 1.2);
  assert.equal(xs.length, 12);
  xs.forEach((x, i) => near(x, REF[i]));
});

test("세 배로 늘리면 살 간격은 거의 그대로, 개수가 는다", () => {
  const xs = rowXs(REF, 1.2, 3.6);
  assert.ok(xs.length >= 33 && xs.length <= 35, `${xs.length}개`);
  near(pitch(xs), pitch(REF), 0.005);
  near(xs[0], -1.775); near(xs.at(-1), 1.775); // 양 끝 여유(2.5 cm)도 그대로
});

test("간격은 모두 같다", () => {
  const xs = rowXs(REF, 1.2, 2.37);
  for (let i = 2; i < xs.length; i++) near(xs[i] - xs[i - 1], pitch(xs));
});

test("줄이면 개수가 줄고, 아주 좁아도 양 끝 두 개는 남는다", () => {
  near(pitch(rowXs(REF, 1.2, 0.6)), pitch(REF), 0.01);
  const xs = rowXs(REF, 1.2, 0.08);
  assert.equal(xs.length, 2);
  near(xs[0], -0.015); near(xs[1], 0.015);
});

test("하나뿐이거나 비어 있으면 늘리기만 한다", () => {
  assert.deepEqual(rowXs([], 1.2, 2.4), []);
  near(rowXs([0.3], 1.2, 2.4)[0], 0.6);
});
