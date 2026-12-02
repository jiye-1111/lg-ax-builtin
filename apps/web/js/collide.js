// 가구 밀착·충돌 막기 (docs/specs/collide.md). 서버 recommender/collide.py와 같은 계산이다 (tests/unit/test_collide.py가 견준다).
// 상자 = {id, xz: [x, y], yaw, w, d, y0, y1}. 폭 축 u = (sin yaw, -cos yaw), 깊이 축 v = (cos yaw, sin yaw) — snap.js와 같다.
//  - 맞닿음은 겹침이 아니다. 높이가 안 겹치면(상부장 ↔ 하부장) 평면에서 겹쳐도 된다.
//  - 처음부터 겹쳐 있던 것은 빼낼 수는 있고 더 넣을 수는 없다.
//  - 막히면 그 자리에서 맞닿은 면을 따라 남은 만큼 미끄러진다 (한 번).
export const EPS_M = 1e-6, STEP_M = 0.01;
const GAP_M = 1e-5; // 막혀 멈출 때는 이만큼 덜 가서 선다 (판정 pose.overlaps가 맞닿음으로 보게)
const MAX_STEPS = 4000, BISECT = 40, WALL_H_M = 100;

const axes = (yaw) => [[Math.sin(yaw), -Math.cos(yaw)], [Math.cos(yaw), Math.sin(yaw)]];
const r12 = (x) => Math.round(x * 1e12) / 1e12 + 0; // +0: -0을 0으로

export const body = (x) => {
  const [w, h, d] = x.size_m, y0 = Number(x.base_m || 0);
  return { id: x.placement_id, xz: [Number(x.center_xz[0]), Number(x.center_xz[1])], yaw: Number(x.yaw_rad), w: Number(w), d: Number(d), y0, y1: y0 + Number(h) };
};
const wallBody = (wl) => {
  const [sx, sy] = wl.start, [ex, ey] = wl.end, dx = ex - sx, dy = ey - sy, L = Math.hypot(dx, dy);
  if (L < 1e-6) return null;
  return { id: wl.wall_id, xz: [(sx + ex) / 2, (sy + ey) / 2], yaw: Math.atan2(dy, dx) + Math.PI / 2, w: L, d: Number(wl.thickness_m || 0.1), y0: 0, y1: WALL_H_M };
};
// 스캔 가구는 3D에서 -yaw로 돌려 그린다 (폭 = 3D x축) → 배치 yaw로는 +90°
const objectBody = (o) => {
  const bb = o.bbox_m, p = o.position;
  return { id: o.object_id, xz: [Number(p[0]), Number(p[2])], yaw: Number(o.yaw_rad || 0) + Math.PI / 2, w: Number(bb.w), d: Number(bb.d), y0: Number(p[1]) - bb.h / 2, y1: Number(p[1]) + bb.h / 2 };
};

/** 끄는 것(movers)이 부딪힐 수 있는 상자들. 빼는 규칙은 collide.py bodies_from과 같다 */
export function bodiesFrom(placements, walls, objects, movers, { flat = [], hidden = [], slot_hosts = [], scan_hosts = [] } = {}) {
  const move = new Set(movers), byId = new Map(placements.map((x) => [x.placement_id, x]));
  const linked = new Set();
  for (const i of movers) { const m = byId.get(i); if (m) for (const k of ["on", "in_cab", "host_of"]) if (m[k]) linked.add(m[k]); }
  const gone = new Set(hidden), flats = new Set(flat), hosts = new Set(slot_hosts), scans = new Set(scan_hosts);
  const out = [];
  for (const x of placements) {
    const i = x.placement_id;
    if (move.has(i) || linked.has(i) || !x.size_m || flats.has(x.sku) || x.in_cab) continue;
    if (move.has(x.on) || move.has(x.host_of)) continue;
    if (hosts.has(x.sku)) continue;
    out.push(body(x));
  }
  for (const wl of walls) { if (gone.has(wl.wall_id)) continue; const w = wallBody(wl); if (w) out.push(w); }
  for (const o of objects) { if (gone.has(o.object_id) || (hosts.size && scans.has(o.object_id))) continue; out.push(objectBody(o)); }
  return out;
}

/** a가 b에 들어간 깊이와 b → a 방향. 음수면 떨어져 있다. 높이가 안 겹치면 [-1, null] */
export function penetration(a, b) {
  if (Math.min(a.y1, b.y1) - Math.max(a.y0, b.y0) <= EPS_M) return [-1, null];
  const [ua, va] = axes(a.yaw), [ub, vb] = axes(b.yaw);
  const dx = a.xz[0] - b.xz[0], dy = a.xz[1] - b.xz[1];
  let best = Infinity, normal = null;
  for (const ax of [ua, va, ub, vb]) {
    const ra = (a.w / 2) * Math.abs(ua[0] * ax[0] + ua[1] * ax[1]) + (a.d / 2) * Math.abs(va[0] * ax[0] + va[1] * ax[1]);
    const rb = (b.w / 2) * Math.abs(ub[0] * ax[0] + ub[1] * ax[1]) + (b.d / 2) * Math.abs(vb[0] * ax[0] + vb[1] * ax[1]);
    const dist = dx * ax[0] + dy * ax[1], ov = ra + rb - Math.abs(dist);
    if (ov < best) { best = ov; normal = dist >= 0 ? [ax[0], ax[1]] : [-ax[0], -ax[1]]; }
  }
  return [best, normal];
}

const at = (b, dx, dy) => ({ ...b, xz: [b.xz[0] + dx, b.xz[1] + dy] });

function near(movers, delta, obstacles) {
  const L = Math.hypot(delta[0], delta[1]), out = [];
  for (const o of obstacles) {
    const ro = Math.hypot(o.w, o.d) / 2;
    for (const m of movers) {
      const rm = Math.hypot(m.w, m.d) / 2, mid = [m.xz[0] + delta[0] / 2, m.xz[1] + delta[1] / 2];
      if (Math.hypot(mid[0] - o.xz[0], mid[1] - o.xz[1]) <= rm + ro + L / 2 + 1e-6) { out.push(o); break; }
    }
  }
  return out;
}

function firstHit(movers, base, obstacles, dx, dy, tol = EPS_M) {
  for (const m of movers) for (const o of obstacles) {
    const [pen] = penetration(at(m, dx, dy), o);
    if (pen > base.get(m.id + "\u0000" + o.id) + tol) return [m, o];
  }
  return null;
}

function run(movers, delta, obstacles, base) {
  const L = Math.hypot(delta[0], delta[1]);
  if (L < 1e-9) return [[0, 0], null];
  const n = Math.min(MAX_STEPS, Math.max(1, Math.ceil(L / STEP_M)));
  let lo = 0;
  for (let i = 1; i <= n; i++) {
    const t = i / n;
    let hit = firstHit(movers, base, obstacles, delta[0] * t, delta[1] * t);
    if (hit) {
      let hi = t;
      for (let k = 0; k < BISECT; k++) {
        const mid = (lo + hi) / 2, h2 = firstHit(movers, base, obstacles, delta[0] * mid, delta[1] * mid, -GAP_M);
        if (h2) { hi = mid; hit = h2; } else lo = mid;
      }
      return [[delta[0] * lo, delta[1] * lo], hit];
    }
    lo = t;
  }
  return [[delta[0], delta[1]], null];
}

/** movers를 delta만큼 옮길 때 실제로 갈 수 있는 이동 {delta, hit, by, normal} */
export function sweep(movers, delta, obstacles) {
  delta = [Number(delta[0]), Number(delta[1])];
  const obs = near(movers, delta, obstacles), base = new Map();
  for (const m of movers) for (const o of obs) base.set(m.id + "\u0000" + o.id, Math.max(0, penetration(m, o)[0]));
  let [[dx, dy], hit] = run(movers, delta, obs, base);
  if (!hit) return { delta: [r12(dx), r12(dy)], hit: null, by: null, normal: null };
  const [m, o] = hit;
  const tOver = 1e-4 / Math.max(Math.hypot(delta[0], delta[1]), 1e-9);
  const [, n] = penetration(at(m, dx + delta[0] * tOver, dy + delta[1] * tOver), o);
  if (n) {
    const rx = delta[0] - dx, ry = delta[1] - dy, along = rx * n[0] + ry * n[1];
    const tx = rx - along * n[0], ty = ry - along * n[1];
    if (Math.hypot(tx, ty) > 1e-6) {
      const [[sx, sy]] = run(movers.map((mm) => at(mm, dx, dy)), [tx, ty], obs, base);
      dx += sx; dy += sy;
    }
  }
  return { delta: [r12(dx), r12(dy)], hit: o.id, by: m.id, normal: n ? [r12(n[0]), r12(n[1])] : null };
}
