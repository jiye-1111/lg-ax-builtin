// 도면에 맞추기 계산: 도면 위 자리(돌리기·배율·옮기기)를 다루는 순수 함수. 화면은 planfit.js.
// 자리: 도면 좌표 = scale·R(rot_deg)·스캔 좌표 + (tx, ty)  (서버 worker/plan_place.py와 같다)
const SNAP_DEG = 4; // 90°의 배수에서 이 안이면 붙인다 (Alt를 누르면 안 붙임)

/** 놓은 자리 → 행렬 [a b c d e f] (도면 = M·스캔 + t, SVG matrix 순서) */
export function matrixOf(pl) {
  const r = (pl.rot_deg * Math.PI) / 180, k = pl.scale;
  return [k * Math.cos(r), k * Math.sin(r), -k * Math.sin(r), k * Math.cos(r), pl.tx, pl.ty];
}
export const apply = (pl, [x, y]) => { const [a, b, c, d, e, f] = matrixOf(pl); return [a * x + c * y + e, b * x + d * y + f]; };

/** 스캔 점 c가 도면에서 제자리에 있게 돌리기·배율만 바꾼다 */
export function turnAbout(pl, c, rot_deg, scale = pl.scale) {
  const at = apply(pl, c), next = { ...pl, rot_deg, scale };
  const moved = apply({ ...next, tx: 0, ty: 0 }, c);
  return { ...next, tx: at[0] - moved[0], ty: at[1] - moved[1] };
}

/** 90°의 배수 가까이면 붙인다 */
export const snapDeg = (deg, free = false) => {
  const d = ((deg % 360) + 360) % 360;
  if (free) return d;
  const n = Math.round(d / 90) * 90;
  return Math.abs(d - n) <= SNAP_DEG ? n % 360 : d;
};

/** 자리를 처음 못 찾았을 때: 스캔을 도면 가운데에 놓는다 */
export function startPlace(scan, plan) {
  const box = (ls) => { const xs = ls.flatMap((l) => [l.a[0], l.b[0]]), ys = ls.flatMap((l) => [l.a[1], l.b[1]]); return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]; };
  const s = box(scan), p = box(plan);
  return { rot_deg: 0, scale: 1, tx: (p[0] + p[2]) / 2 - (s[0] + s[2]) / 2, ty: (p[1] + p[3]) / 2 - (s[1] + s[3]) / 2 };
}

export /** 볼록 껍질 (잡기 쉬운 면) */
function hull(pts) {
  const p = [...pts].sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  if (p.length < 3) return p;
  const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const lo = [], up = [];
  for (const q of p) { while (lo.length >= 2 && cross(lo.at(-2), lo.at(-1), q) <= 0) lo.pop(); lo.push(q); }
  for (const q of p.reverse()) { while (up.length >= 2 && cross(up.at(-2), up.at(-1), q) <= 0) up.pop(); up.push(q); }
  return [...lo.slice(0, -1), ...up.slice(0, -1)];
}
