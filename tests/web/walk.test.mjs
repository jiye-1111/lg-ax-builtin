// 1인칭 둘러보기 순수 로직 (apps/web/js/walk.js). 실행: node --test tests/web/
// 좌표: 평면 (x, y) = 3D (x, z). 카메라 yaw 0 = -z(평면 -y)를 본다 (three.js 기본).
import test from "node:test";
import assert from "node:assert/strict";
import { EYE_H, RADIUS, buildWorld, moveVector, step, isBlocked, spawnPoint } from "../../apps/web/js/walk.js";

const near = (a, b, eps = 1e-6) => Math.abs(a - b) <= eps;

// 4 m × 3 m 방: 벽 두께 0.1, 가운데 (2, 1.5)
const ROOM = {
  walls: [
    { wall_id: "w1", start: [0, 0], end: [4, 0], thickness_m: 0.1 },
    { wall_id: "w2", start: [4, 0], end: [4, 3], thickness_m: 0.1 },
    { wall_id: "w3", start: [4, 3], end: [0, 3], thickness_m: 0.1 },
    { wall_id: "w4", start: [0, 3], end: [0, 0], thickness_m: 0.1 },
  ],
  objects: [
    { object_id: "o1", category: "table", position: [3, 0.37, 2], bbox_m: { w: 1.0, h: 0.74, d: 0.5 }, yaw_rad: 0 },
    { object_id: "o2", category: "chair", position: [1, 0.4, 2.5], bbox_m: { w: 0.5, h: 0.8, d: 0.5 }, yaw_rad: 0 },
  ],
};

test("눈높이는 1.6 m, 몸 반지름은 사람 어깨 정도", () => {
  assert.equal(EYE_H, 1.6);
  assert.ok(RADIUS >= 0.2 && RADIUS <= 0.35);
});

test("W는 보는 쪽으로, D는 오른쪽으로, 대각선은 빨라지지 않는다", () => {
  const [fx, fz] = moveVector(0, { f: true }, 1.4, 1);
  assert.ok(near(fx, 0) && near(fz, -1.4));
  const [rx, rz] = moveVector(0, { r: true }, 1.4, 1);
  assert.ok(near(rx, 1.4) && near(rz, 0));
  const [tx, tz] = moveVector(Math.PI / 2, { f: true }, 1, 1); // 왼쪽으로 90° 돌면 -x를 본다
  assert.ok(near(tx, -1) && near(tz, 0));
  const [dx, dz] = moveVector(0, { f: true, r: true }, 1, 1);
  assert.ok(near(Math.hypot(dx, dz), 1));
  assert.deepEqual(moveVector(0, { f: true, b: true }, 1, 1).map((v) => Math.abs(v)), [0, 0]);
});

test("벽 가까이는 못 간다 (벽 두께 반 + 몸 반지름)", () => {
  const w = buildWorld(ROOM, [], []);
  assert.equal(isBlocked([2, 0.1], w), true);
  assert.equal(isBlocked([2, 0.05 + RADIUS + 0.02], w), false);
  assert.equal(isBlocked([2, 1.5], w), false);
});

test("벽으로 비스듬히 걸으면 벽을 따라 미끄러진다", () => {
  const w = buildWorld(ROOM, [], []);
  const p = step([2, 0.5], [0.3, -0.6], w); // 아래(벽 쪽)·오른쪽으로
  assert.ok(p[1] >= 0.05 + RADIUS - 1e-6, "벽을 넘지 않음");
  assert.ok(p[0] > 2.2, "벽을 따라 옆으로는 움직임");
});

test("한 번에 크게 움직여도 벽을 뚫고 방 밖으로 나가지 않는다", () => {
  const w = buildWorld(ROOM, [], []);
  const p = step([2, 1.5], [0, -10], w);
  assert.ok(p[1] > 0 && p[1] < 3);
  const q = step([2, 1.5], [10, 0], w);
  assert.ok(q[0] < 4);
});

test("스캔 가구와 부딪힌다 (돌아간 가구도)", () => {
  const w = buildWorld(ROOM, [], []);
  assert.equal(isBlocked([3, 2], w), true); // 테이블 가운데
  assert.equal(isBlocked([3.5 + RADIUS - 0.05, 2], w), true); // 테이블 끝 + 반지름 안
  assert.equal(isBlocked([3, 2 - 0.25 - RADIUS - 0.05], w), false); // 테이블 앞
  const turned = buildWorld({ ...ROOM, objects: [{ ...ROOM.objects[0], yaw_rad: Math.PI / 2 }] }, [], []);
  assert.equal(isBlocked([3, 2 - 0.4], turned), true); // 90° 돌아 깊이 방향으로 길어짐
  assert.equal(isBlocked([3 + 0.25 + RADIUS + 0.05, 2], turned), false); // 이제 x 쪽은 반깊이 0.25만
});

test("치운 가구는 안 막는다", () => {
  const w = buildWorld(ROOM, [], ["o1"]);
  assert.equal(isBlocked([3, 2], w), false);
});

test("놓은 제품과 부딪힌다 (제품 yaw는 벽 안쪽 법선: 상자는 yaw-90°)", () => {
  // 폭 2 m·깊이 0.6 m 냉장고, yaw 90°(+y를 봄) → 상자 회전 0 → 폭이 x 방향
  const pl = [{ placement_id: "p1", center_xz: [2, 0.5], size_m: [2.0, 1.8, 0.6], yaw_rad: Math.PI / 2 }];
  const w = buildWorld({ ...ROOM, objects: [] }, pl, []);
  assert.equal(isBlocked([2.9, 0.5], w), true);
  assert.equal(isBlocked([2, 0.5 + 0.3 + RADIUS + 0.05], w), false);
});

test("시작 자리는 방 안의 빈 곳", () => {
  const w = buildWorld(ROOM, [], []);
  const s = spawnPoint(w);
  assert.equal(isBlocked(s, w), false);
  assert.ok(s[0] > 0 && s[0] < 4 && s[1] > 0 && s[1] < 3);
  const crowded = buildWorld({ ...ROOM, objects: [{ object_id: "big", category: "table", position: [2, 0.4, 1.5], bbox_m: { w: 1.5, h: 0.8, d: 1.2 }, yaw_rad: 0 }] }, [], []);
  assert.equal(isBlocked(spawnPoint(crowded), crowded), false); // 가운데가 막혀 있으면 옆 빈 곳
});

test("시작 자리는 가구·제품 코앞이 아니라 둘레가 트인 곳 (첫 화면이 냉장고 옆면으로 가득 차지 않게)", () => {
  // 가운데 바로 옆에 키 큰 제품이 있다: 가운데는 비어 있지만 25 cm 앞이 제품
  const fridge = { placement_id: "p1", center_xz: [2.75, 1.5], yaw_rad: 0, size_m: [0.9, 1.8, 0.7] };
  const w = buildWorld({ ...ROOM, objects: [] }, [fridge], []);
  const s = spawnPoint(w);
  assert.equal(isBlocked(s, w), false);
  assert.equal(isBlocked(s, w, 0.6), false, `제품·벽에서 0.6 m 안: ${s}`);
});

test("둘러보기: 화면을 끝에서 끝까지 끌어도 시야각의 절반도 안 돈다 (휙 돌지 않는다)", async () => {
  const { lookRadPerPx, LOOK_RATIO } = await import("../../apps/web/js/walk.js");
  assert.ok(Math.abs(lookRadPerPx(60, 600) * 600 - LOOK_RATIO * Math.PI / 3) < 1e-9);
  assert.ok(LOOK_RATIO < 0.5);
  assert.ok(lookRadPerPx(70, 420) < 0.0016, "마우스를 잠그던 예전(픽셀당 0.0016)보다 천천히");
  assert.ok(Number.isFinite(lookRadPerPx(60, 0)));
});

// ---- 방 사이로 넘어가기: 두 방 (왼쪽 0~3, 오른쪽 3~6) 가운데 칸막이 벽 w5에 문 d1 (y 1.0~1.9) ----
const TWO = {
  walls: [
    { wall_id: "w1", start: [0, 0], end: [6, 0], thickness_m: 0.2 },
    { wall_id: "w2", start: [6, 0], end: [6, 3], thickness_m: 0.2 },
    { wall_id: "w3", start: [6, 3], end: [0, 3], thickness_m: 0.2 },
    { wall_id: "w4", start: [0, 3], end: [0, 0], thickness_m: 0.2 },
    { wall_id: "w5", start: [3, 0], end: [3, 3], thickness_m: 0.1 },
  ],
  openings: [{ opening_id: "d1", type: "door", wall_id: "w5", offset_m: 1.0, width_m: 0.9, height_m: 2.1, sill_m: 0 }],
  objects: [],
};
const walkTo = (p, goal, w, secs = 8) => {
  for (let i = 0; i < secs * 60; i++) {
    const dx = goal[0] - p[0], dz = goal[1] - p[1], n = Math.hypot(dx, dz);
    if (n < 0.05) break;
    p = step(p, [(dx / n) * WALK_DT, (dz / n) * WALK_DT], w);
  }
  return p;
};
const WALK_DT = 1.4 / 60;
const inRight = (p) => p[0] > 3.3;

test("문이 있는 칸막이 벽은 문 자리로 지나간다", () => {
  const w = buildWorld(TWO, [], []);
  assert.equal(isBlocked([3, 1.45], w), false, "문 가운데에 설 수 있다");
  assert.equal(isBlocked([3, 0.5], w), true, "문 없는 곳은 벽");
  const p = walkTo([1.5, 1.45], [4.5, 1.45], w);
  assert.ok(inRight(p), `오른쪽 방으로 넘어감: ${p}`);
});

test("문 쪽으로 비스듬히 걸어도 문틀에 걸려 멈추지 않는다", () => {
  const w = buildWorld(TWO, [], []);
  // 문보다 아래쪽에서 출발해 오른쪽 방 위쪽을 향해 간다: 문틀 모서리에 먼저 닿는다
  let p = walkTo([2.5, 0.75], [3.6, 1.45], w, 3);
  p = walkTo(p, [4.5, 1.45], w, 3);
  assert.ok(inRight(p), `문틀을 따라 미끄러져 들어감: ${p}`);
});

test("좁은 문(70 cm)도 지나간다", () => {
  const narrow = { ...TWO, openings: [{ ...TWO.openings[0], width_m: 0.7 }] };
  const w = buildWorld(narrow, [], []);
  const p = walkTo([1.5, 1.35], [4.5, 1.35], w);
  assert.ok(inRight(p), `${p}`);
});

test("벽 끝 문짝 없이 뚫린 곳(opening)과 바닥까지 내려온 유리문도 지나간다", () => {
  const open = { ...TWO, openings: [{ ...TWO.openings[0], type: "opening" }] };
  assert.ok(inRight(walkTo([1.5, 1.45], [4.5, 1.45], buildWorld(open, [], []))));
  const glass = { ...TWO, openings: [{ ...TWO.openings[0], type: "window", sill_m: 0, height_m: 2.1 }] };
  assert.ok(inRight(walkTo([1.5, 1.45], [4.5, 1.45], buildWorld(glass, [], []))));
  const win = { ...TWO, openings: [{ ...TWO.openings[0], type: "window", sill_m: 0.9, height_m: 1.2 }] };
  assert.equal(inRight(walkTo([1.5, 1.45], [4.5, 1.45], buildWorld(win, [], []))), false, "허리 높이 창은 못 넘는다");
});

test("없앤 문은 벽, 없앤 벽은 지나간다, 옮긴 스캔 가구는 옮긴 자리에서 부딪힌다", () => {
  const shut = buildWorld(TWO, [], [], { hidden_openings: ["d1"] });
  assert.equal(isBlocked([3, 1.45], shut), true);
  const gone = buildWorld(TWO, [], [], { hidden_walls: ["w5"], hidden_openings: ["d1"] });
  assert.equal(isBlocked([3, 0.5], gone), false);
  const room = { ...ROOM, objects: [ROOM.objects[0]] };
  const moved = buildWorld(room, [], [], { object_poses: { o1: { center_xz: [1, 1], yaw_rad: 0 } } });
  assert.equal(isBlocked([3, 2], moved), false, "원래 자리는 비었다");
  assert.equal(isBlocked([1, 1], moved), true, "옮긴 자리에서 막힌다");
});

test("꾸미기로 단 문(decor:door)은 그 벽에 길을 낸다, 문짝 상자로 막지 않는다", () => {
  const noDoor = { ...TWO, openings: [] };
  const pl = [{ placement_id: "p9", sku: "decor:door", center_xz: [3, 1.45], size_m: [0.9, 2.1, 0.05], yaw_rad: 0 }];
  const w = buildWorld(noDoor, pl, []);
  assert.equal(isBlocked([3, 1.45], w), false);
  assert.ok(inRight(walkTo([1.5, 1.45], [4.5, 1.45], w)));
  assert.equal(isBlocked([3, 0.5], w), true, "문 옆 벽은 그대로");
});

test("방이 여러 개라 벽이 한 줄로 안 이어져도 집 밖으로는 못 나간다", () => {
  const w = buildWorld(TWO, [], []);
  assert.equal(isBlocked([-0.5, 1.5], w), true);
  assert.equal(isBlocked([7, 1.5], w), true);
});

test("열린 문짝: 평면도처럼 문 시작 쪽 경첩에서 집 가운데 쪽으로 90° 열린 자리, 그 문짝에도 부딪힌다", async () => {
  const { doorLeaves } = await import("../../apps/web/js/walk.js");
  const [leaf] = doorLeaves(TWO);
  assert.equal(leaf.id, "d1");
  assert.deepEqual(leaf.hinge, [3, 1]);
  assert.ok(Math.abs(Math.abs(leaf.tip[0] - 3) - 0.9) < 1e-9 && Math.abs(leaf.tip[1] - 1) < 1e-9, `${leaf.tip}`);
  const w = buildWorld(TWO, [], []);
  const side = Math.sign(leaf.tip[0] - 3);
  assert.equal(isBlocked([3 + side * 0.5, 1.05], w), true, "문짝 바로 옆");
  assert.equal(isBlocked([3 + side * 0.5, 1.45], w), false, "문 가운데 줄은 비었다");
  assert.equal(doorLeaves(TWO, ["d1"]).length, 0, "없앤 문은 문짝도 없다");
  const open = { ...TWO, openings: [{ ...TWO.openings[0], type: "opening" }] };
  assert.equal(doorLeaves(open).length, 0, "문짝 없이 뚫린 곳");
});

// 조작감: 비스듬한 벽 미끄러짐, 러그, 부드러운 가속
const wallOf = (id, a, b, t = 0.1) => ({ wall_id: id, start: a, end: b, thickness_m: t });

test("비스듬한 벽도 따라 미끄러진다 (멈춰 서지 않는다)", () => {
  // 방을 45°로 가로지르는 벽
  const room = { ...ROOM, objects: [], walls: [...ROOM.walls, wallOf("d", [1, 3], [4, 0])] };
  const w = buildWorld(room, [], []);
  const p = step([1, 1], [1.5, 0], w); // 오른쪽으로 → 벽을 만나면 벽을 따라 아래(-y)로
  assert.ok(Math.hypot(p[0] - 1, p[1] - 1) > 1.0, `벽을 타고 계속 움직인다: ${p}`);
  assert.equal(isBlocked(p, w), false);
});

test("러그처럼 납작한 것은 밟고 지나간다", () => {
  const rug = { placement_id: "r", sku: "decor:rug", center_xz: [2, 1.5], size_m: [2, 0.012, 1.4], yaw_rad: 0 };
  assert.equal(isBlocked([2, 1.5], buildWorld({ ...ROOM, objects: [] }, [rug], [])), false);
});

test("걷기 시작·멈춤은 부드럽게, 화면이 느려도 같은 빠르기로", async () => {
  const { easeVel } = await import("../../apps/web/js/walk.js");
  let a = [0, 0], b = [0, 0];
  a = easeVel(a, [1.4, 0], 0.1);
  for (let i = 0; i < 10; i++) b = easeVel(b, [1.4, 0], 0.01);
  assert.ok(Math.abs(a[0] - b[0]) < 1e-9, "한 번에 0.1초나 0.01초 열 번이나 같다");
  assert.ok(a[0] > 0.5 && a[0] < 1.3, `0.1초 뒤에는 아직 다 빨라지지 않았다: ${a[0]}`);
  for (let i = 0; i < 60; i++) a = easeVel(a, [1.4, 0], 1 / 60);
  assert.ok(Math.abs(a[0] - 1.4) < 0.01);
  for (let i = 0; i < 30; i++) a = easeVel(a, [0, 0], 1 / 60);
  assert.deepEqual(a, [0, 0], "멈추면 곧 완전히 선다 (계속 밀리지 않는다)");
});

test("세운 벽은 벽처럼 막고, 거기에 단 문으로는 지나간다", () => {
  // x = 2에 세운 벽 (길이 3 m): 폭 축이 y 방향이 되게 yaw = 180° (상자 회전 90°)
  const room = { ...ROOM, objects: [] };
  const built = { placement_id: "pw", sku: "decor:wall", center_xz: [2, 1.5], size_m: [3, 2.4, 0.1], yaw_rad: Math.PI };
  assert.ok(step([1, 1.5], [2, 0], buildWorld(room, [built], []))[0] < 2);
  const door = { placement_id: "pd", sku: "decor:door", center_xz: [2, 1.5], size_m: [0.9, 2.1, 0.12], yaw_rad: Math.PI };
  const w = buildWorld(room, [built, door], []);
  assert.ok(step([1, 1.5], [2, 0], w)[0] > 3, "문을 지나 건너편으로");
  for (const y of [1.25, 1.75]) assert.ok(step([1, y], [2, 0], w)[0] > 2.5, `문에 조금 비껴도 문틀을 타고 지나간다 (y=${y})`);
});
