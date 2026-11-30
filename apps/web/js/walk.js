// 1인칭 둘러보기 순수 로직: 눈높이, 걷는 방향, 벽·가구·제품 충돌 (three.js 없이 계산만)
// 좌표: 평면 (x, y) = 3D (x, z). 카메라 yaw 0 = -z를 본다 (three.js 기본), 왼쪽으로 돌면 yaw가 커진다.
export const EYE_H = 1.6;     // 눈높이 (m)
export const RADIUS = 0.25;   // 몸 반지름 (m): 어깨 폭 절반쯤
export const WALK = 1.4;      // 걷는 빠르기 (m/s)
export const RUN = 2.6;       // Shift
const MAX_STEP = RADIUS / 3;  // 한 번에 이보다 길게 움직이면 잘게 나눈다 (벽 뚫기 방지)

/** 회전 상자: 가운데 c, 반폭 hw·반깊이 hd, 폭 축 u = (cos a, sin a). glb.py 회전 규칙과 같다. */
const obb = (c, w, d, a) => ({ c, hw: w / 2, hd: d / 2, u: [Math.cos(a), Math.sin(a)] });

const PASS_TYPES = new Set(["door", "opening"]);           // 지나다닐 수 있는 개구부 (창은 아니다)
const PASS_SKUS = new Set(["decor:door", "decor:glassdoor"]);  // 벽에 새로 단 문·유리문
const ON_WALL_SKUS = new Set(["decor:door", "decor:glassdoor", "decor:window"]); // 벽 속에 들어가는 것: 상자로 막지 않는다
const WALL_SKU = "decor:wall";
const FLAT_M = 0.05;      // 이보다 납작한 것(러그)은 밟고 지나간다
const JAMB_EASE = 0.08;   // 문틀에 어깨가 걸리지 않게 문 자리를 양쪽으로 조금 넓게 본다 (m)
const CORNER_GAP_M = 0.2; // 스캔한 벽은 모서리가 조금 벌어져 있기도 하다: 그 틈은 막힌 것으로 본다
const DOOR_SIDE_M = 0.6;  // 문 앞뒤로 이만큼 떨어진 곳이 둘 다 집 안이어야 지나는 문이다

/** 집 안인지: 여덟 방향 모두 벽이 가로막고 있으면 안. 현관문 밖이나 창밖은 어느 한쪽이 트여 있다 */
function enclosed(p, walls) {
  for (let i = 0; i < 8; i++) {
    const a = (i / 8) * Math.PI * 2 + 0.11, dx = Math.cos(a), dy = Math.sin(a);
    let hit = false;
    for (const w of walls) {
      const ex = w.b[0] - w.a[0], ey = w.b[1] - w.a[1], den = dx * ey - dy * ex;
      if (Math.abs(den) < 1e-9) continue;
      const qx = w.a[0] - p[0], qy = w.a[1] - p[1];
      const t = (qx * ey - qy * ex) / den, u = (qx * dy - qy * dx) / den, slack = CORNER_GAP_M / Math.hypot(ex, ey);
      if (t > 0 && u >= -slack && u <= 1 + slack) { hit = true; break; }
    }
    if (!hit) return false;
  }
  return true;
}

/** 벽에서 문 자리를 뺀 조각들. gaps = [[from, to]] (벽 start에서 잰 m) */
function cutWall(w, gaps) {
  const L = Math.hypot(w.b[0] - w.a[0], w.b[1] - w.a[1]);
  if (!gaps.length || L < 1e-6) return [w];
  const at = (s) => [w.a[0] + ((w.b[0] - w.a[0]) * s) / L, w.a[1] + ((w.b[1] - w.a[1]) * s) / L];
  const out = [];
  let from = 0;
  for (const [g0, g1] of [...gaps].sort((x, y) => x[0] - y[0])) {
    if (g0 - from > 0.02) out.push({ a: at(from), b: at(Math.min(g0, L)), t: w.t });
    from = Math.max(from, g1);
  }
  if (L - from > 0.02) out.push({ a: at(from), b: w.b, t: w.t });
  return out;
}

/** room.json + 놓은 제품 + 치운 가구 id (+ 철거한 벽·없앤 문 id) → 충돌용 세계.
 *  방 사이 문과 벽에 새로 단 문은 지나다닐 수 있게 벽에서 그 자리를 뺀다. 집 밖으로 나가는 문은 그대로 막는다. */
export function buildWorld(room, placements = [], hidden = [], gone = {}) {
  const off = new Set(hidden || []), noWall = new Set(gone.walls || []), noOpening = new Set(gone.openings || []);
  const standing = (room.walls || []).filter((w) => !noWall.has(w.wall_id));
  const full = standing.map((w) => ({ id: w.wall_id, a: w.start, b: w.end, t: w.thickness_m || 0.1 }));
  const boxes = [], doors = [];
  for (const o of room.objects || []) {
    if (off.has(o.object_id)) continue;
    boxes.push({ id: o.object_id, h: o.bbox_m.h, ...obb([o.position[0], o.position[2]], o.bbox_m.w, o.bbox_m.d, o.yaw_rad || 0) });
  }
  for (const p of placements || []) {
    if (!p.size_m || !p.center_xz) continue;
    // 제품 yaw는 벽 안쪽 법선 방향 → 상자 회전은 yaw - 90° (glb.py와 같음)
    const a = (p.yaw_rad || 0) - Math.PI / 2, [w, h, d] = p.size_m, c = p.center_xz;
    if (p.sku === WALL_SKU) { // 세운 벽: 스캔 벽과 똑같이 다룬다 (문을 달 수 있다)
      const ux = (Math.cos(a) * w) / 2, uy = (Math.sin(a) * w) / 2;
      full.push({ id: p.placement_id, a: [c[0] - ux, c[1] - uy], b: [c[0] + ux, c[1] + uy], t: d });
    } else if (ON_WALL_SKUS.has(p.sku)) {
      if (PASS_SKUS.has(p.sku)) doors.push({ c, w, u: [Math.cos(a), Math.sin(a)] });
    } else if (h >= FLAT_M && !((p.base_m || 0) > EYE_H + 0.3)) { // 머리 위에 단 것(후드·벽걸이 에어컨) 밑은 지나간다
      boxes.push({ id: p.placement_id, h, ...obb(c, w, d, a) });
    }
  }
  // 문 자리: 벽마다 [from, to]
  const gaps = new Map(full.map((w) => [w, []])), passable = [];
  const open = (w, s0, s1) => {
    const L = Math.hypot(w.b[0] - w.a[0], w.b[1] - w.a[1]) || 1e-9, m = (s0 + s1) / 2;
    const ex = (w.b[0] - w.a[0]) / L, ey = (w.b[1] - w.a[1]) / L, mx = w.a[0] + ex * m, my = w.a[1] + ey * m, r = w.t / 2 + DOOR_SIDE_M;
    if (!enclosed([mx - ey * r, my + ex * r], full) || !enclosed([mx + ey * r, my - ex * r], full)) return; // 집 밖으로 나가는 문
    gaps.get(w).push([s0 - JAMB_EASE, s1 + JAMB_EASE]);
    passable.push([mx, my]);
  };
  for (const o of room.openings || []) {
    if (!PASS_TYPES.has(o.type) || noOpening.has(o.opening_id) || (o.sill_m || 0) > 0.3) continue;
    const w = full.find((x) => x.id === o.wall_id);
    if (w) open(w, o.offset_m, o.offset_m + o.width_m);
  }
  for (const d of doors) {
    for (const w of full) { // 문이 놓인 벽: 문 가운데가 벽 위에 있고 방향이 나란한 벽
      const L = Math.hypot(w.b[0] - w.a[0], w.b[1] - w.a[1]);
      if (L < 0.1) continue;
      const ex = (w.b[0] - w.a[0]) / L, ey = (w.b[1] - w.a[1]) / L;
      if (Math.abs(ex * d.u[0] + ey * d.u[1]) < 0.95) continue;
      const s = (d.c[0] - w.a[0]) * ex + (d.c[1] - w.a[1]) * ey;
      if (s < 0 || s > L || segDist(d.c, w.a, w.b) > w.t / 2 + 0.15) continue;
      open(w, s - d.w / 2, s + d.w / 2);
    }
  }
  const walls = full.flatMap((w) => cutWall(w, gaps.get(w)));
  const xs = full.flatMap((w) => [w.a[0], w.b[0]]), ys = full.flatMap((w) => [w.a[1], w.b[1]]);
  const bounds = xs.length ? [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)] : [-5, -5, 5, 5];
  return { walls, boxes, bounds, poly: outline(standing), doors: passable }; // doors = 지나다닐 수 있는 문 가운데
}

/** 벽이 한 줄로 이어져 한 바퀴 도는 집(방 하나)의 외곽 다각형. 방 사이 벽이 있거나 못 이으면 null (그때는 벽이 막는다) */
function outline(walls) {
  if (walls.length < 3) return null;
  const left = walls.map((w) => [w.start, w.end]);
  const pts = [left[0][0], left[0][1]];
  left.splice(0, 1);
  const same = (p, q) => Math.hypot(p[0] - q[0], p[1] - q[1]) < 0.05;
  while (left.length) {
    const last = pts[pts.length - 1];
    const next = left.filter(([s, e]) => same(s, last) || same(e, last));
    if (next.length !== 1) return null; // 갈림길(방 사이 벽)이나 끊긴 곳
    const [s, e] = left.splice(left.indexOf(next[0]), 1)[0];
    pts.push(same(s, last) ? e : s);
  }
  if (!same(pts[0], pts[pts.length - 1])) return null;
  return pts.slice(0, -1);
}

function insidePoly([x, y], poly) {
  let c = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [x1, y1] = poly[i], [x2, y2] = poly[j];
    if ((y1 > y) !== (y2 > y) && x < ((x2 - x1) * (y - y1)) / (y2 - y1) + x1) c = !c;
  }
  return c;
}

const segDist = ([px, py], [ax, ay], [bx, by]) => {
  const dx = bx - ax, dy = by - ay, L = dx * dx + dy * dy || 1e-9;
  const t = Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / L));
  return Math.hypot(px - (ax + t * dx), py - (ay + t * dy));
};

/** 상자 가장자리까지 거리 (안이면 0) */
const boxDist = ([px, py], b) => {
  const rx = px - b.c[0], ry = py - b.c[1];
  const lu = rx * b.u[0] + ry * b.u[1], lv = -rx * b.u[1] + ry * b.u[0];
  const ex = Math.max(0, Math.abs(lu) - b.hw), ey = Math.max(0, Math.abs(lv) - b.hd);
  return Math.hypot(ex, ey);
};

/** 그 자리에 서 있을 수 없으면 true: 벽·가구·제품과 몸 반지름 안, 또는 방 밖.
 *  minH를 주면 그보다 낮은 가구·제품은 없는 셈 친다 (시야를 가리는지 볼 때) */
export function isBlocked(p, world, r = RADIUS, minH = 0) {
  const [x0, y0, x1, y1] = world.bounds;
  if (p[0] < x0 || p[0] > x1 || p[1] < y0 || p[1] > y1) return true;
  if (world.poly && !insidePoly(p, world.poly)) return true;
  for (const w of world.walls) if (segDist(p, w.a, w.b) < w.t / 2 + r) return true;
  for (const b of world.boxes) if ((b.h ?? Infinity) >= minH && boxDist(p, b) < r) return true;
  return false;
}

/** 보는 방향 yaw와 누른 키 {f, b, l, r} → 이번 프레임 이동 [dx, dz] (대각선도 같은 빠르기) */
export function moveVector(yaw, keys, speed, dt) {
  const fwd = (keys.f ? 1 : 0) - (keys.b ? 1 : 0), side = (keys.r ? 1 : 0) - (keys.l ? 1 : 0);
  if (!fwd && !side) return [0, 0];
  const f = [-Math.sin(yaw), -Math.cos(yaw)], s = [Math.cos(yaw), -Math.sin(yaw)];
  let x = f[0] * fwd + s[0] * side, z = f[1] * fwd + s[1] * side;
  const n = Math.hypot(x, z);
  x = (x / n) * speed * dt;
  z = (z / n) * speed * dt;
  return [x + 0, z + 0]; // -0 → 0
}

/** 벽·가구에 파고든 만큼 밖으로 밀어낸 자리. 빠져나올 수 없으면 null */
function pushOut(p, world) {
  let [x, y] = p;
  for (let k = 0; k < 4; k++) {
    let moved = false;
    for (const w of world.walls) {
      const dx = w.b[0] - w.a[0], dy = w.b[1] - w.a[1], L = dx * dx + dy * dy || 1e-9;
      const t = Math.max(0, Math.min(1, ((x - w.a[0]) * dx + (y - w.a[1]) * dy) / L));
      const nx = x - (w.a[0] + t * dx), ny = y - (w.a[1] + t * dy), dist = Math.hypot(nx, ny), need = w.t / 2 + RADIUS;
      if (dist >= need) continue;
      if (dist < 1e-6) return null;
      x += (nx / dist) * (need - dist + 1e-4); y += (ny / dist) * (need - dist + 1e-4); moved = true;
    }
    for (const b of world.boxes) {
      const rx = x - b.c[0], ry = y - b.c[1];
      const lu = rx * b.u[0] + ry * b.u[1], lv = -rx * b.u[1] + ry * b.u[0];
      const ex = Math.max(0, Math.abs(lu) - b.hw), ey = Math.max(0, Math.abs(lv) - b.hd), dist = Math.hypot(ex, ey);
      if (dist >= RADIUS) continue;
      if (dist < 1e-6) return null; // 상자 안
      const k2 = (RADIUS - dist + 1e-4) / dist, pu = Math.sign(lu) * ex * k2, pv = Math.sign(lv) * ey * k2;
      x += pu * b.u[0] - pv * b.u[1]; y += pu * b.u[1] + pv * b.u[0]; moved = true;
    }
    if (!moved) break;
  }
  return isBlocked([x, y], world) ? null : [x, y];
}

/** p에서 d만큼 걷는다. 벽·가구에 닿으면 멈춰 서지 않고 그 면을 따라 미끄러진다 (비스듬한 벽, 문틀 모서리도). 길면 잘게 나눈다. */
export function step(p, d, world) {
  const n = Math.max(1, Math.ceil(Math.hypot(d[0], d[1]) / MAX_STEP));
  let [x, z] = p;
  const sx = d[0] / n, sz = d[1] / n;
  for (let i = 0; i < n; i++) {
    const to = [x + sx, z + sz];
    const q = isBlocked(to, world) ? pushOut(to, world) : to;
    if (q && Math.hypot(q[0] - x, q[1] - z) <= MAX_STEP * 1.5) { [x, z] = q; continue; }
    if (sx && !isBlocked([x + sx, z], world)) x += sx;
    else if (sz && !isBlocked([x, z + sz], world)) z += sz;
    else break; // 막다른 곳
  }
  return [x, z];
}

const ACCEL_TAU = 0.11, BRAKE_TAU = 0.07, STILL = 0.02; // 빨라지고 서는 데 걸리는 시간(초), 이보다 느리면 선 것으로

/** 걷는 빠르기 [vx, vz]를 원하는 빠르기 쪽으로 부드럽게. 화면이 느려도(dt가 커도) 같은 시간에 같은 만큼 변한다 */
export function easeVel(v, want, dt) {
  const stopping = !want[0] && !want[1];
  const k = 1 - Math.exp(-dt / (stopping ? BRAKE_TAU : ACCEL_TAU));
  const x = v[0] + (want[0] - v[0]) * k, z = v[1] + (want[1] - v[1]) * k;
  if (stopping && Math.hypot(x, z) < STILL) return [0, 0];
  return [x, z];
}

const ROOMY = [0.8, 0.5, RADIUS]; // 처음 설 때 둘레에 두고 싶은 빈 거리 (m): 넓은 곳부터 찾고, 없으면 좁혀 간다
const SPAWN_GRID = 0.2;

/** 처음 서는 자리: 둘레가 트인 곳 가운데 방 가운데에서 가장 가까운 곳 (가구·제품 코앞에 서지 않는다) */
export function spawnPoint(world) {
  const [x0, y0, x1, y1] = world.bounds;
  const c = [(x0 + x1) / 2, (y0 + y1) / 2];
  for (const r of ROOMY) {
    if (!isBlocked(c, world, r)) return c;
    let best = null, bd = Infinity;
    for (let x = x0 + SPAWN_GRID; x < x1; x += SPAWN_GRID) {
      for (let y = y0 + SPAWN_GRID; y < y1; y += SPAWN_GRID) {
        if (isBlocked([x, y], world, r)) continue;
        const d = Math.hypot(x - c[0], y - c[1]);
        if (d < bd) { bd = d; best = [x, y]; }
      }
    }
    if (best) return best;
  }
  return c;
}

/** 화면에 보이는 것보다 얼마나 천천히 돌지. 1이면 화면 높이만큼 끌 때 세로 시야각만큼 돈다. */
export const LOOK_RATIO = 0.4;
/** 둘러보기에서 화면을 끌 때 1픽셀에 도는 각도(rad). 화면 크기에 맞춰 정해서 큰 화면에서도 휙 돌지 않는다. */
export const lookRadPerPx = (fovDeg, heightPx) => (LOOK_RATIO * fovDeg * Math.PI) / 180 / Math.max(1, heightPx);
