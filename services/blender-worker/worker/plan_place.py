"""스캔한 부분이 도면의 어디인지 찾는다. 순수 계산 (numpy).

스캔은 집 일부(방 하나, 거실과 주방 등)만 담고, 도면은 집 전체다. 스캔 벽은 벽의 안쪽 면이고 도면 벽은 중심선과 두께라서
도면 벽의 양쪽 면을 선으로 펴 놓고, 스캔 벽이 그 면들 위에 가장 잘 올라가는 자리(돌리기·크기·옮기기)를 찾는다.

    도면 좌표 = scale · R(rot_deg) · 스캔 좌표 + (tx, ty)

1) 벽 방향으로 돌릴 각도 후보 4개를 정하고, 스캔 모서리 하나를 도면 면 모서리 하나에 대 보는 자리를 모두 점수 매긴다.
2) 점수가 좋은 몇 곳을 점-선 최소제곱(ICP)으로 다듬어 가장 잘 맞는 곳을 고른다.
3) 스캔 벽의 대부분이 도면 면 위에 올라가야 찾은 것으로 본다. 아니면 found=False (사람이 화면에서 직접 놓는다).
규칙은 docs/specs/fit-rules.md '도면에 겹쳐 맞추기'와 같아야 한다.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np

DEFAULT_THICK_M = 0.1
CELL_M = 0.03          # 거리 지도 칸 크기
CLAMP_M = 0.3          # 이보다 멀면 똑같이 '안 맞음'
MARGIN_M = 1.5
COARSE_STEP_M, FINE_STEP_M = 0.25, 0.05
NEAR_M = 0.05          # 도면 면에서 이 안이면 '올라간' 점
FOUND_SHARE = 0.8      # 스캔 벽 길이의 이만큼 넘게 도면 면 위에 올라가야 찾은 것
STRETCH_COST = 3.0     # 위에서: 배율이 1에서 1% 멀어질 때마다 올라간 몫 3%를 덜 친다
INSIDE_COST = 1.0      # 스캔 방 안을 지나는 도면 면 길이(스캔 둘레 대비)만큼 덜 친다
INNER_CLEAR_M = 0.15   # 스캔 벽에서 이만큼 떨어져야 '방 안을 지나는' 면
FACE_STEP_M = 0.1
EXT_BONUS = 0.02       # 바깥벽 면에 올라간 몫에 주는 작은 가산점 (비슷할 때만 갈린다)
PARTIAL_SHARE = 0.65   # 벽 일부가 도면과 다를 때: 다듬지 않고 이만큼 넘게 그대로 올라가면 찾은 것 (다른 벽은 plandiff가 알린다)
FIXED_SCALES = np.array([1.0])                # 치수가 적힌 도면: 축척이 맞으니 1에서 시작해
FIXED_RANGE = (0.97, 1.03)                     # 다듬을 때 스캔 오차(1~1.5%) 넉넉히 이만큼만 움직인다
SCALE_COST_M = 0.5                             # 배율이 1에서 1% 멀어질 때마다 5 mm 덜 맞는 것으로 친다 (얇은 벽 건너편 면에 늘여 붙는 것 막기)
FREE_SCALES = np.arange(0.6, 1.6001, 0.03)    # 방문 폭으로 어림한 도면: 축척이 크게 틀릴 수 있다
PARALLEL_DEG = 10.0                            # 다듬을 때 스캔 벽과 이 안으로 나란한 도면 면에만 붙인다
KEEP = 12              # (각도, 배율)마다 남길 자리
REFINE = 40            # 다듬어 볼 자리
OPENING_NEAR_M = 0.35  # 스캔 문·창 점이 도면 문·창에서 이 안이면 겹친 것 (중심선과 벽 면 사이 + 스캔 오차)
OPENING_BONUS_M = 0.03  # 문·창이 다 겹치면 벽이 3 cm 더 잘 맞는 것으로 친다 (벽이 비슷하게 맞을 때만 갈린다, 거리 지도 칸 크기만큼)
NUDGE_TOP, NUDGES = 4, (-0.3, -0.15, -0.05, 0.0, 0.05, 0.15, 0.3)  # 가장 좋은 몇 곳 둘레를 이만큼씩 비켜 다시 다듬는다
ICP_ROUNDS = 12


@dataclass(frozen=True)
class Place:
    rot_deg: float
    scale: float
    tx: float
    ty: float
    found: bool = True
    fit: float = 1.0        # 스캔 벽 길이 가운데 도면 면 위에 올라간 몫 (0~1)
    auto: bool = True       # 코드가 찾은 자리인지, 사람이 놓은 자리인지

    def as_dict(self) -> dict:
        return asdict(self)

    def matrix(self) -> tuple[np.ndarray, np.ndarray]:
        c, s = math.cos(math.radians(self.rot_deg)), math.sin(math.radians(self.rot_deg))
        return self.scale * np.array([[c, -s], [s, c]]), np.array([self.tx, self.ty])


def faces(plan_walls) -> np.ndarray:
    """도면 벽 중심선을 양쪽 면 두 줄로: (N, 2, 2) [선분][끝][xy]"""
    out = []
    for w in plan_walls:
        a, b = np.array(w.start, float), np.array(w.end, float)
        d = b - a
        L = float(np.hypot(*d))
        if L < 1e-6:
            continue
        n = np.array([-d[1], d[0]]) / L
        h = (w.thickness_m or DEFAULT_THICK_M) / 2
        out += [(a + n * h, b + n * h), (a - n * h, b - n * h)]
    return np.array(out, float).reshape(-1, 2, 2)


def _seg_dist(p: np.ndarray, segs: np.ndarray) -> np.ndarray:
    """점들 (P, 2) → 가장 가까운 선분까지 거리 (P,)"""
    a, b = segs[:, 0], segs[:, 1]
    ab = b - a
    ll = np.maximum((ab ** 2).sum(1), 1e-12)
    out = np.full(len(p), np.inf)
    for i in range(0, len(p), 4096):
        q = p[i:i + 4096, None, :]
        t = np.clip(((q - a) * ab).sum(2) / ll, 0, 1)
        out[i:i + 4096] = np.sqrt(((q - (a + t[..., None] * ab)) ** 2).sum(2)).min(1)
    return out


class _Field:
    """도면 면까지 거리 지도 (CLAMP_M에서 자름). 면을 방향(대표 각도에 나란한 쪽·수직인 쪽) 둘로 나눠 따로 만든다:
    스캔 벽은 자기와 나란한 도면 면에만 올라가야 하니까."""

    def __init__(self, segs: np.ndarray, main_deg: float):
        lo, hi = segs.reshape(-1, 2).min(0) - MARGIN_M, segs.reshape(-1, 2).max(0) + MARGIN_M
        nx, ny = (np.ceil((hi - lo) / CELL_M)).astype(int) + 1
        self.lo, self.shape, self.main = lo, (ny, nx), main_deg
        g = _group(np.degrees(np.arctan2(*(segs[:, 1] - segs[:, 0])[:, ::-1].T)), main_deg)
        self.d = [np.full((ny, nx), CLAMP_M) for _ in (0, 1)]
        r = int(math.ceil(CLAMP_M / CELL_M))
        for seg, k in zip(segs, g):  # 선분 둘레 CLAMP_M 안쪽 칸만 계산한다
            (i0, j0), (i1, j1) = np.floor((seg.min(0) - lo) / CELL_M).astype(int) - r, np.ceil((seg.max(0) - lo) / CELL_M).astype(int) + r
            i0, j0, i1, j1 = max(i0, 0), max(j0, 0), min(i1, nx - 1), min(j1, ny - 1)
            xs, ys = lo[0] + np.arange(i0, i1 + 1) * CELL_M, lo[1] + np.arange(j0, j1 + 1) * CELL_M
            grid = np.stack(np.meshgrid(xs, ys, indexing="xy"), -1).reshape(-1, 2)
            d = _seg_dist(grid, seg[None]).reshape(len(ys), len(xs))
            view = self.d[k][j0:j1 + 1, i0:i1 + 1]
            np.minimum(view, d, out=view)

    def __call__(self, p: np.ndarray, g: np.ndarray) -> np.ndarray:
        """p (..., P, 2), g (P,) 점마다 방향 묶음"""
        ij = np.rint((p - self.lo) / CELL_M).astype(int)
        ok = (ij[..., 0] >= 0) & (ij[..., 0] < self.shape[1]) & (ij[..., 1] >= 0) & (ij[..., 1] < self.shape[0])
        gg = np.broadcast_to(g, p.shape[:-1])
        out = np.full(p.shape[:-1], CLAMP_M)
        for k in (0, 1):
            m = ok & (gg == k)
            out[m] = self.d[k][ij[..., 1][m], ij[..., 0][m]]
        return out


def _group(deg, main_deg: float) -> np.ndarray:
    """벽 방향이 대표 각도와 나란하면 0, 수직에 가까우면 1"""
    r = (np.asarray(deg) - main_deg) % 180
    return ((r > 45) & (r < 135)).astype(int)


def _samples(walls, step: float) -> tuple[np.ndarray, np.ndarray]:
    """벽 위 점들과 그 점의 벽 방향(도)"""
    pts, dirs = [], []
    for w in walls:
        a, b = np.array(w.start, float), np.array(w.end, float)
        n = max(2, int(math.dist(w.start, w.end) / step) + 1)
        pts.append(a + (b - a) * ((np.arange(n) + 0.5) / n)[:, None])
        dirs.append(np.full(n, math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))))
    return np.concatenate(pts), np.concatenate(dirs)


def _main_angle(segs: np.ndarray) -> float:
    """벽 방향의 대표 각도 (0~90°, 길이로 무게)"""
    d = segs[:, 1] - segs[:, 0]
    L = np.hypot(d[:, 0], d[:, 1])
    a = np.arctan2(d[:, 1], d[:, 0]) * 4
    return math.degrees(math.atan2((L * np.sin(a)).sum(), (L * np.cos(a)).sum()) / 4)


def _rot(deg: float) -> np.ndarray:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[c, -s], [s, c]])


def _face_points(segs: np.ndarray) -> np.ndarray:
    """도면 면 위에 FACE_STEP_M 간격으로 찍은 점"""
    pts = []
    for a, b in segs:
        n = max(1, int(np.hypot(*(b - a)) / FACE_STEP_M))
        k = (np.arange(n) + 0.5) / n
        pts.append(a + k[:, None] * (b - a))
    return np.concatenate(pts) if pts else np.zeros((0, 2))


def _scan_outline(scan_walls):
    from .outline import floor_outline
    o = floor_outline(scan_walls)
    return None if not o or len(o) < 3 else np.array(o, float)


def _in_poly(p: np.ndarray, poly: np.ndarray) -> np.ndarray:
    x, y = p[:, 0], p[:, 1]
    hit = np.zeros(len(p), bool)
    for i in range(len(poly)):
        (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % len(poly)]
        if y1 == y2:
            continue
        cross = ((y1 > y) != (y2 > y)) & (x < x1 + (y - y1) * (x2 - x1) / (y2 - y1))
        hit ^= cross
    return hit


def _perimeter(segs: np.ndarray) -> float:
    return float(np.hypot(*(segs[:, 1] - segs[:, 0]).T).sum())


def _face_meets(segs: np.ndarray) -> np.ndarray:
    """도면 면끼리 만나는 점 (방 안쪽 모서리). 면은 벽 끝에서 끝까지라 면 끝만으로는 안쪽 모서리가 안 나온다"""
    out = [np.zeros((0, 2))]
    A, B = segs[:, 0], segs[:, 1]
    d = B - A
    L = np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-9)
    for i in range(len(segs)):
        den = d[i, 0] * d[:, 1] - d[i, 1] * d[:, 0]
        ok = np.abs(den) > 0.05 * L[i] * L
        w = A - A[i]
        ti = np.where(ok, (w[:, 0] * d[:, 1] - w[:, 1] * d[:, 0]) / np.where(ok, den, 1), np.nan)
        tj = np.where(ok, (w[:, 0] * d[i, 1] - w[:, 1] * d[i, 0]) / np.where(ok, den, 1), np.nan)
        slack_i, slack_j = 0.2 / L[i], 0.2 / L
        hit = ok & (ti >= -slack_i) & (ti <= 1 + slack_i) & (tj >= -slack_j) & (tj <= 1 + slack_j)
        out.append(A[i] + ti[hit, None] * d[i])
    return np.concatenate(out)


def _icp_trim(pts: np.ndarray, dirs: np.ndarray, segs: np.ndarray, M: np.ndarray, t: np.ndarray):
    """축척은 그대로 두고, 도면 면에서 NEAR_M 안쪽에 있는 점만으로 옮기기·돌리기를 다듬는다 (크게 다른 벽은 빼고)"""
    k = math.hypot(M[0, 0], M[1, 0])
    A0, B0 = segs[:, 0], segs[:, 1]
    ab = B0 - A0
    ll = np.maximum((ab ** 2).sum(1), 1e-12)
    seg_deg = np.degrees(np.arctan2(ab[:, 1], ab[:, 0]))
    for _ in range(ICP_ROUNDS):
        q = pts @ M.T + t
        rot = math.degrees(math.atan2(M[1, 0], M[0, 0]))
        diff = np.abs(((dirs + rot)[:, None] - seg_deg[None, :] + 90) % 180 - 90)
        tt = np.clip(((q[:, None] - A0) * ab).sum(2) / ll, 0, 1)
        dist = np.sqrt(((q[:, None] - (A0 + tt[..., None] * ab)) ** 2).sum(2))
        dist[diff > PARALLEL_DEG] = np.inf
        j = dist.argmin(1)
        near = dist[np.arange(len(q)), j] < NEAR_M * 1.5
        if near.sum() < 6:
            break
        d = ab[j[near]]
        n = np.stack([-d[:, 1], d[:, 0]], 1) / np.sqrt(ll[j[near]])[:, None]
        c = (n * A0[j[near]]).sum(1) - (n * (q[near])).sum(1)  # 남은 거리
        # 작은 돌림 θ와 옮김 (dx, dy): n·(θ·perp(q − m) + d) = c
        m = q[near].mean(0)
        r = q[near] - m
        rows = np.stack([n[:, 0] * -r[:, 1] + n[:, 1] * r[:, 0], n[:, 0], n[:, 1]], 1)
        sol, _, rank, _ = np.linalg.lstsq(rows, c, rcond=None)
        if rank < 3:
            break
        th, dx, dy = sol
        R = _rot(math.degrees(th))
        M = R @ M
        t = R @ (t - m) + m + np.array([dx, dy])
        if abs(th) + abs(dx) + abs(dy) < 1e-6:
            break
    return k / math.hypot(M[0, 0], M[1, 0]) * M, t


def _icp(pts: np.ndarray, dirs: np.ndarray, segs: np.ndarray, M: np.ndarray, t: np.ndarray, fixed_scale: bool):
    """점-선 거리 최소제곱으로 자리를 다듬는다. 닮음 변환 [a -b; b a]·p + t 는 a, b, tx, ty에 대해 선형이다.
    점은 자기 벽과 나란한 도면 면(PARALLEL_DEG 안)에만 붙인다."""
    a_, b_ = M[0, 0], M[1, 0]
    A0, B0 = segs[:, 0], segs[:, 1]
    ab = B0 - A0
    ll = np.maximum((ab ** 2).sum(1), 1e-12)
    seg_deg = np.degrees(np.arctan2(ab[:, 1], ab[:, 0]))
    for r in range(ICP_ROUNDS):
        q = pts @ np.array([[a_, b_], [-b_, a_]]) + np.array([t[0], t[1]])
        rot = math.degrees(math.atan2(b_, a_))
        diff = np.abs(((dirs + rot)[:, None] - seg_deg[None, :] + 90) % 180 - 90)
        tt = np.clip(((q[:, None] - A0) * ab).sum(2) / ll, 0, 1)
        foot = A0 + tt[..., None] * ab
        dist = np.sqrt(((q[:, None] - foot) ** 2).sum(2))
        dist[diff > PARALLEL_DEG] = np.inf
        j = dist.argmin(1)
        near = dist[np.arange(len(q)), j] < (0.3 if r < 4 else 0.15)  # 처음엔 넓게 잡아 끌어오고, 다음엔 좁혀 다듬는다
        if near.sum() < 6:
            break
        d = ab[j[near]]
        n = np.stack([-d[:, 1], d[:, 0]], 1) / np.sqrt(ll[j[near]])[:, None]
        c = (n * A0[j[near]]).sum(1)
        p = pts[near]
        # n·([a -b; b a] p + t) = c
        rows = np.stack([n[:, 0] * p[:, 0] + n[:, 1] * p[:, 1], -n[:, 0] * p[:, 1] + n[:, 1] * p[:, 0], n[:, 0], n[:, 1]], 1)
        sol, _, rank, _ = np.linalg.lstsq(rows, c, rcond=None)
        if rank < 4:  # 붙은 점이 모두 나란한 벽 위면 돌림·크기를 정할 수 없다: 지금 자리를 둔다
            break
        moved = abs(sol[0] - a_) + abs(sol[1] - b_) + abs(sol[2] - t[0]) + abs(sol[3] - t[1])
        a_, b_, tx, ty = sol
        if fixed_scale:
            k = math.hypot(a_, b_)
            if not FIXED_RANGE[0] <= k <= FIXED_RANGE[1]:
                f = min(max(k, FIXED_RANGE[0]), FIXED_RANGE[1]) / k
                a_, b_ = a_ * f, b_ * f
        t = np.array([tx, ty])
        if moved < 1e-5:  # 더 움직이지 않으면 그만
            break
    return np.array([[a_, -b_], [b_, a_]]), t


def _score(field: _Field, pts, dirs, M, t):
    rot = math.degrees(math.atan2(M[1, 0], M[0, 0]))
    return field(pts @ M.T + t, _group(dirs + rot, field.main))


def opening_points(walls, openings, step: float = 0.1) -> dict[str, np.ndarray]:
    """문·창을 벽 위 점들로: {"door": (P, 2), "window": (Q, 2)}"""
    ws = {w.wall_id: w for w in walls}
    out = {"door": [], "window": []}
    for o in openings or []:
        w = ws.get(o.wall_id)
        if w is None:
            continue
        a, b = np.array(w.start, float), np.array(w.end, float)
        L = float(np.hypot(*(b - a)))
        if L < 1e-6:
            continue
        u = (b - a) / L
        n = max(2, int(o.width_m / step) + 1)
        t = o.offset_m + o.width_m * (np.arange(n) + 0.5) / n
        out["window" if o.type == "window" else "door"].append(a + u * t[:, None])
    return {k: np.concatenate(v) if v else np.zeros((0, 2)) for k, v in out.items()}


def _door_share(scan_ops, plan_ops, M, t) -> float:
    """스캔 문·창 점 가운데 도면의 같은 종류 문·창에서 OPENING_NEAR_M 안에 놓인 몫"""
    hit = tot = 0
    for k, p in scan_ops.items():
        if not len(p):
            continue
        tot += len(p)
        q = plan_ops.get(k)
        if q is None or not len(q):
            continue
        d = np.sqrt((((p @ M.T + t)[:, None, :] - q[None, :, :]) ** 2).sum(2)).min(1)
        hit += int((d < OPENING_NEAR_M).sum())
    return hit / tot if tot else 0.0


def place(scan_walls, plan_room, free_scale: bool, scan_openings=None) -> Place:
    """스캔 벽(스캔 좌표, m)이 도면 집(Room, m)의 어디에 놓이는지. free_scale: 도면 축척을 믿을 수 없을 때.
    scan_openings: 스캔 문·창. 벽만으로는 똑같이 잘 겹치는 자리(네모난 방을 180° 돌린 것 등)에서 문·창이 도면 문·창과 겹치는 쪽을 고른다."""
    segs = faces(plan_room.walls)
    scan = [w for w in scan_walls if math.dist(w.start, w.end) > 0.2]
    if len(segs) < 2 or len(scan) < 2:
        return Place(0, 1, 0, 0, found=False, fit=0.0)
    main = _main_angle(segs)
    field = _Field(segs, main)
    (coarse, cdir), (fine, fdir) = _samples(scan, COARSE_STEP_M), _samples(scan, FINE_STEP_M)
    scan_segs = np.array([(w.start, w.end) for w in scan], float)
    corners = np.unique(np.round(scan_segs.reshape(-1, 2), 2), axis=0)
    plan_corners = np.unique(np.round(np.concatenate([segs.reshape(-1, 2), _face_meets(segs)]), 2), axis=0)
    base = main - _main_angle(scan_segs)
    scales = FREE_SCALES if free_scale else FIXED_SCALES

    cands = []  # (점수, 각도, 배율, t)
    corner_fits = []  # (그대로 올라간 몫, 각도, 배율, t)
    for m in range(4):
        deg = base + 90 * m
        R = _rot(deg)
        g = _group(cdir + deg, main)
        for k in scales:
            M = k * R
            q = corners @ M.T
            ts = (plan_corners[None, :, :] - q[:, None, :]).reshape(-1, 2)
            ts = np.unique(np.round(ts / 0.05) * 0.05, axis=0)
            p = coarse @ M.T
            dist = np.concatenate([field(p[None] + ts[i:i + 512, None, :], g) for i in range(0, len(ts), 512)])
            score = dist.mean(1)
            on = (dist < NEAR_M).mean(1)  # 그대로 올라간 몫: 벽 하나가 크게 다를 때 쓴다
            for i in np.argsort(-on)[:KEEP]:
                corner_fits.append((float(on[i]), deg, float(k), ts[i]))
            for i in np.argsort(score)[:KEEP]:
                cands.append((float(score[i]), deg, float(k), ts[i]))
    cands.sort(key=lambda c: c[0])
    picked = []
    for c in cands:  # 서로 다른 자리만 다듬는다
        if all(abs(c[1] - o[1]) > 1 or abs(c[2] - o[2]) > 0.03 or np.hypot(*(c[3] - o[3])) > 0.3 for o in picked):
            picked.append(c)
        if len(picked) >= REFINE:
            break

    scan_ops = opening_points(scan, scan_openings)
    plan_ops = opening_points(plan_room.walls, plan_room.openings)

    def cost(M, tv):
        mean = float(_score(field, fine, fdir, M, tv).mean())
        mean -= OPENING_BONUS_M * _door_share(scan_ops, plan_ops, M, tv)
        return mean + (0.0 if free_scale else SCALE_COST_M * abs(math.hypot(M[0, 0], M[1, 0]) - 1))

    tried = []
    for _, deg, k, t in picked:
        M, tv = _icp(fine, fdir, segs, k * _rot(deg), t, fixed_scale=not free_scale)
        tried.append((cost(M, tv), M, tv))
    tried.sort(key=lambda c: c[0])
    # 얇은 칸막이는 두 면이 10 cm 안쪽이라 엉뚱한 면에 늘여 붙기 쉽다: 좋은 자리 몇 곳 둘레에서 다시 다듬어 본다
    best = tried[0]
    for _, M0, t0 in tried[:NUDGE_TOP]:
        for dx in NUDGES:
            for dy in NUDGES:
                if dx == dy == 0:
                    continue
                M, tv = _icp(fine, fdir, segs, M0 / math.hypot(M0[0, 0], M0[1, 0]), t0 + (dx, dy), fixed_scale=not free_scale) \
                    if not free_scale else _icp(fine, fdir, segs, M0, t0 + (dx, dy), fixed_scale=False)
                c = cost(M, tv)
                if c < best[0]:
                    best = (c, M, tv)
    _, M, t = best
    share = float((_score(field, fine, fdir, M, t) < NEAR_M).mean())
    if share < FOUND_SHARE:
        # 벽 하나가 도면과 크게 다르면(확장·리모델링) 다듬기가 그 벽까지 끌어당겨 다 어긋난다.
        # 그때는 다듬기 전 모서리를 댄 자리를 포함해 가장 많은 벽이 그대로 올라가는 자리를 고른다 (지예, 2026-12-03)
        corner_fits.sort(key=lambda c: -c[0])
        # 치수가 적힌 도면은 늘여서 겨우 붙인 자리보다 축척 그대로 벽 몇 개가 딱 붙는 자리를 고른다
        stretch = (lambda Mx: 0.0) if free_scale else (lambda Mx: STRETCH_COST * abs(math.hypot(Mx[0, 0], Mx[1, 0]) - 1))
        # 스캔 방 한가운데를 도면 벽이 지나가는 자리는 덜 친다. 비슷하면 바깥벽(두꺼운 벽)에 붙은 자리를 고른다 (구조벽은 잘 안 바뀐다)
        inner_pts = _face_points(segs)
        outline = _scan_outline(scan)
        thick = max((w.thickness_m or DEFAULT_THICK_M) for w in plan_room.walls)
        ext_segs = faces([w for w in plan_room.walls if (w.thickness_m or DEFAULT_THICK_M) >= thick - 1e-6])
        ext_field = _Field(ext_segs, main) if len(ext_segs) >= 2 else None

        def extra(Mx, tx_):
            v = 0.0
            if outline is not None and len(inner_pts):
                inv = np.linalg.inv(Mx)
                q = (inner_pts - tx_) @ inv.T  # 도면 → 스캔 좌표
                inside = _in_poly(q, outline) & (_seg_dist(q, scan_segs) > INNER_CLEAR_M)
                v -= INSIDE_COST * float(inside.sum()) * FACE_STEP_M / max(_perimeter(scan_segs), 1e-6)
            if ext_field is not None:
                v += EXT_BONUS * float((_score(ext_field, fine, fdir, Mx, tx_) < NEAR_M).mean())
            return v

        gain = share - stretch(M) + extra(M, t)
        pool = [(c[1], c[2], c[3]) for c in picked[:NUDGE_TOP]] + [(c[1], c[2], c[3]) for c in corner_fits[:REFINE]]
        for deg, k0, t0 in pool:
            M0 = k0 * _rot(deg)
            M1, t1 = _icp_trim(fine, fdir, segs, M0, np.asarray(t0, float))
            for Mx, tx_ in ((M0, np.asarray(t0, float)), (M1, t1)):
                sh = float((_score(field, fine, fdir, Mx, tx_) < NEAR_M).mean())
                gx = sh - stretch(Mx) + extra(Mx, tx_)
                if gx > gain + 1e-9:
                    gain, share, M, t = gx, sh, Mx, tx_
        found = share >= PARTIAL_SHARE
    else:
        found = True
    k = math.hypot(M[0, 0], M[1, 0])
    rot = math.degrees(math.atan2(M[1, 0], M[0, 0])) % 360
    return Place(rot_deg=round(rot, 3), scale=round(k, 5), tx=round(float(t[0]), 4), ty=round(float(t[1]), 4),
                 found=found, fit=round(share, 3))


def share_on_plan(scan_walls, plan_room, pl: Place) -> float:
    """사람이 놓은 자리에서 스캔 벽이 도면 면 위에 올라간 몫"""
    segs = faces(plan_room.walls)
    scan = [w for w in scan_walls if math.dist(w.start, w.end) > 0.2] or list(scan_walls)
    if not len(segs) or not scan:
        return 0.0
    M, t = pl.matrix()
    pts, _ = _samples(scan, FINE_STEP_M)
    return round(float((_seg_dist(pts @ M.T + t, segs) < NEAR_M).mean()), 3)
