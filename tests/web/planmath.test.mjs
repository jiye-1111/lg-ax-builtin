// 도면에 맞추기 자리 계산 (apps/web/js/planmath.js). 실행: node --test tests/web/*.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { apply, hull, snapDeg, startPlace, turnAbout } from "../../apps/web/js/planmath.js";

const near = (a, b, e = 1e-9) => assert.ok(Math.abs(a - b) < e, `${a} ≠ ${b}`);

test("자리는 서버와 같은 식: 도면 = 배율·회전·스캔 + 옮기기", () => {
  const p = apply({ rot_deg: 90, scale: 2, tx: 1, ty: 0 }, [1, 0]);
  near(p[0], 1); near(p[1], 2);
});

test("돌리기·키우기는 고른 점을 제자리에 두고 한다", () => {
  const pl = { rot_deg: 10, scale: 1, tx: 3, ty: -2 };
  const c = [2, 1], before = apply(pl, c);
  const next = turnAbout(pl, c, 100, 1.2);
  const after = apply(next, c);
  near(after[0], before[0]); near(after[1], before[1]);
  assert.equal(next.rot_deg, 100);
  assert.equal(next.scale, 1.2);
});

test("90°의 배수 가까이면 붙고 Alt면 안 붙는다", () => {
  assert.equal(snapDeg(92.5), 90);
  assert.equal(snapDeg(-3), 0);
  assert.equal(snapDeg(357.5), 0);
  assert.equal(snapDeg(80), 80);
  assert.equal(snapDeg(92.5, true), 92.5);
});

test("못 찾은 스캔은 도면 가운데에서 시작한다", () => {
  const scan = [{ a: [0, 0], b: [2, 0] }, { a: [2, 0], b: [2, 1] }];
  const plan = [{ a: [10, 10], b: [20, 10] }, { a: [20, 10], b: [20, 30] }];
  const pl = startPlace(scan, plan);
  const c = apply(pl, [1, 0.5]);
  near(c[0], 15); near(c[1], 20);
});

test("잡기 면은 벽 끝점의 볼록 껍질", () => {
  const h = hull([[0, 0], [2, 0], [1, 1], [2, 2], [0, 2], [1, 0.5]]);
  assert.equal(h.length, 4);
});
