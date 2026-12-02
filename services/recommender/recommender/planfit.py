"""도면에 겹쳐 맞추기: 스캔 평면을 도면 위에 겹쳐 놓고 벽선을 도면 벽에 붙인 결과로 벽 길이를 고친다. 순수 계산.

화면에서는 스캔 평면 전체를 옮기고·돌리고·키워 도면에 겹친 뒤, 어긋난 벽을 도면 벽선으로 민다(벽마다 법선 방향 거리).
겹치는 데 쓴 옮기기·돌리기·키우기는 길이를 바꾸지 않는다. 길이를 바꾸는 것은
1) 벽을 민 거리: 끝이 붙은 이웃 벽이 그만큼 늘거나 준다 (끝 = 민 두 벽선이 만나는 점)
2) 치수가 적힌 도면이면 겹치려고 키운 배율: 스캔 전체 배율 오차를 도면 치수로 바로잡는다.
규칙은 docs/specs/fit-rules.md '도면에 겹쳐 맞추기'와 같아야 한다.
"""
from __future__ import annotations

import math

JOIN_M = 0.15        # 벽 끝끼리 이만큼 가까우면 붙은 모서리로 본다
PARALLEL_SIN = 0.05  # 두 벽이 이보다 나란하면 만나는 점을 구하지 않는다 (약 3°)
MAX_SHIFT_M = 0.5    # 벽 하나를 이보다 멀리 밀면 다른 벽에 붙인 것
SAME_M = 0.003       # 이보다 작게 바뀐 벽은 고치지 않는다
MIN_SCALE, MAX_SCALE = 0.7, 1.3
SNAP_M = 0.15        # 스캔 벽에서 이 안쪽에 나란한 도면 벽 면이 있으면 그 면에 붙인다
SNAP_SIN = 0.05      # 이보다 나란해야 같은 벽 (약 3°)
SNAP_OVERLAP = 0.5   # 스캔 벽 길이의 이만큼은 도면 면과 겹쳐야 같은 벽
DEFAULT_THICK_M = 0.1  # 도면 치수로 정한 배율이 이 밖이면 벽을 잘못 골랐거나 치수를 잘못 넣은 것


class PlanFitError(ValueError):
    """화면에 그대로 보여 줄 수 있는 이유"""


def _dir(w):
    dx, dy = w.end[0] - w.start[0], w.end[1] - w.start[1]
    L = math.hypot(dx, dy)
    return (dx / L, dy / L) if L > 1e-9 else (0.0, 0.0)


def _normal(w):
    ux, uy = _dir(w)
    return (-uy, ux)  # 왼쪽 법선


def _shifted(w, d):
    nx, ny = _normal(w)
    return ((w.start[0] + nx * d, w.start[1] + ny * d), (w.end[0] + nx * d, w.end[1] + ny * d))


def _cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def _meet(p, u, q, v):
    """선 p + t·u 와 q + s·v 가 만나는 점. 나란하면 None"""
    den = _cross(u, v)
    if abs(den) < PARALLEL_SIN:
        return None
    t = _cross((q[0] - p[0], q[1] - p[1]), v) / den
    return (p[0] + u[0] * t, p[1] + u[1] * t)


def _partner(walls, i, end):
    """walls[i]의 start(end=0)·end(end=1)에 붙은 다른 벽 (가장 가까운 하나)"""
    pt = walls[i].end if end else walls[i].start
    best, best_d = None, JOIN_M
    for j, o in enumerate(walls):
        if j == i:
            continue
        for q in (o.start, o.end):
            dd = math.dist(pt, q)
            if dd <= best_d:
                best, best_d = j, dd
    return best


def outline(walls, shifts: dict[str, float]) -> dict[str, tuple[tuple[float, float], tuple[float, float]]]:
    """벽을 민 뒤의 벽선 {wall_id: (start, end)}. 붙은 모서리는 두 벽선이 만나는 점으로 옮긴다."""
    lines = {w.wall_id: _shifted(w, shifts.get(w.wall_id, 0.0)) for w in walls}
    out = {}
    for i, w in enumerate(walls):
        s, e = lines[w.wall_id]
        u = _dir(w)
        ends = []
        for k, p in ((0, s), (1, e)):
            j = _partner(walls, i, k)
            hit = None
            if j is not None:
                o = walls[j]
                hit = _meet(p, u, lines[o.wall_id][0], _dir(o))
            ends.append(hit or p)
        out[w.wall_id] = (ends[0], ends[1])
    return out


def fit_lengths(walls, shifts: dict[str, float], scale: float = 1.0) -> dict[str, float]:
    """민 거리(m, 왼쪽 법선 +)와 배율로 고친 벽 길이 {wall_id: m}.

    배율: 스캔을 도면에 겹치려고 키운 배율. 치수가 적힌 도면이면 도면 축척이 맞으니 스캔 길이에 이 배율을 곱한다.
    바뀌지 않은 벽은 빠진다. 길이는 스캔 길이 × (민 뒤 벽선 길이 / 스캔 벽선 길이) × 배율.
    """
    if not (math.isfinite(scale) and MIN_SCALE <= scale <= MAX_SCALE):
        raise PlanFitError("도면과 스캔 크기가 너무 달라요. 도면에 맞추기에서 크기를 다시 맞춰 주세요")
    ids = {w.wall_id for w in walls}
    for wid, d in shifts.items():
        if wid not in ids:
            raise PlanFitError(f"없는 벽이에요: {wid}")
        if not math.isfinite(d) or abs(d) > MAX_SHIFT_M:
            raise PlanFitError("벽 하나를 너무 멀리 옮겼어요. 옆 벽에 붙인 건 아닌지 확인해 주세요")
    lines = outline(walls, shifts)
    moved = {}
    for w in walls:
        drawn = math.dist(w.start, w.end)
        now = math.dist(*lines[w.wall_id])
        moved[w.wall_id] = w.scanned.length_m * (now / drawn if drawn > 1e-9 else 1.0)
    out = {}
    for w in walls:
        L = moved[w.wall_id] * scale
        if abs(L - w.scanned.length_m) >= SAME_M:
            out[w.wall_id] = round(L, 4)
    return out


def _to_scan(p, rot_deg, scale, tx, ty):
    """도면 좌표 → 스캔 좌표 (도면 = scale·R·스캔 + t 를 거꾸로)"""
    c, s = math.cos(math.radians(rot_deg)), math.sin(math.radians(rot_deg))
    x, y = (p[0] - tx) / scale, (p[1] - ty) / scale
    return (c * x + s * y, -s * x + c * y)


def snap_shifts(scan_walls, plan_walls, rot_deg: float, scale: float, tx: float, ty: float) -> dict[str, float]:
    """스캔 벽마다, 겹쳐 놓은 도면 벽의 가까운 면까지 민 거리 {wall_id: m(왼쪽 법선 +)}.

    스캔 벽은 벽 안쪽 면이고 도면 벽은 중심선과 두께라서 도면 벽의 양쪽 면 가운데 가까운 쪽에 붙인다.
    나란하고, 반 넘게 겹치고, SNAP_M 안쪽인 면만 본다. 붙일 면이 없는 벽은 그대로 둔다.
    """
    faces = []
    for w in plan_walls:
        a, b = _to_scan(w.start, rot_deg, scale, tx, ty), _to_scan(w.end, rot_deg, scale, tx, ty)
        L = math.dist(a, b)
        if L < 1e-6:
            continue
        nx, ny = -(b[1] - a[1]) / L, (b[0] - a[0]) / L
        h = (w.thickness_m or DEFAULT_THICK_M) / 2 / scale
        faces += [((a[0] + nx * h, a[1] + ny * h), (b[0] + nx * h, b[1] + ny * h)),
                  ((a[0] - nx * h, a[1] - ny * h), (b[0] - nx * h, b[1] - ny * h))]
    out = {}
    for w in scan_walls:
        L = math.dist(w.start, w.end)
        if L < 0.2:
            continue
        ux, uy = _dir(w)
        nx, ny = -uy, ux
        best = None
        for a, b in faces:
            fl = math.dist(a, b)
            fx, fy = (b[0] - a[0]) / fl, (b[1] - a[1]) / fl
            if abs(ux * fy - uy * fx) > SNAP_SIN:
                continue
            t0 = (a[0] - w.start[0]) * ux + (a[1] - w.start[1]) * uy
            t1 = (b[0] - w.start[0]) * ux + (b[1] - w.start[1]) * uy
            if min(max(t0, t1), L) - max(min(t0, t1), 0.0) < SNAP_OVERLAP * L:
                continue
            # 면 위 스캔 벽 가운데에 가장 가까운 점까지 법선 방향 거리
            mx, my = (w.start[0] + w.end[0]) / 2, (w.start[1] + w.end[1]) / 2
            d = (a[0] - mx) * nx + (a[1] - my) * ny
            if abs(d) <= SNAP_M and (best is None or abs(d) < abs(best)):
                best = d
        if best is not None and abs(best) >= 0.001:
            out[w.wall_id] = round(best, 4)
    return out


OPENING_SNAP_M = 0.3   # 도면 문·창(중심선 위)이 스캔 벽 면에서 이 안이면 그 벽의 문·창 (두꺼운 바깥벽 반 + 여유)
OPENING_MATCH_M = 0.3  # 스캔 문·창과 도면 문·창이 겹치거나 사이가 이 안쪽이어야 같은 것
SAME_KIND = {"door": "door", "window": "window", "opening": "window"}  # 베란다 유리문은 창 (fit-rules.md)


def _plan_opening_line(o, plan_walls, place):
    """도면 문·창 → 스캔 좌표의 양 끝"""
    w = next((q for q in plan_walls if q.wall_id == o.wall_id), None)
    if w is None:
        return None
    L = math.dist(w.start, w.end)
    if L < 1e-9:
        return None
    ux, uy = (w.end[0] - w.start[0]) / L, (w.end[1] - w.start[1]) / L
    a = (w.start[0] + ux * o.offset_m, w.start[1] + uy * o.offset_m)
    b = (a[0] + ux * o.width_m, a[1] + uy * o.width_m)
    return _to_scan(a, *place), _to_scan(b, *place)


def fit_openings(walls, openings, plan_walls, plan_openings, place, add_missing: bool = True):
    """문·창을 도면에 맞춘다. place = (rot_deg, scale, tx, ty), walls = 스캔 벽(이미 도면 벽에 붙인 자리).

    도면 문·창마다 나란하고 가까운(OPENING_SNAP_M) 스캔 벽을 찾는다. 그 벽에 같은 종류(문↔문, 창↔창)이고
    자리가 겹치는 스캔 문·창이 있으면 도면 자리·폭으로 옮기고(높이·창턱은 도면에 없어 스캔 그대로),
    없으면 add_missing일 때 도면 문·창을 새로 단다(id는 fp로 시작). 스캔 밖 벽의 도면 문·창은 쓰지 않는다.
    돌려주는 것: (새 문·창 목록, 고친 id, 새로 단 id)
    """
    out = {o.opening_id: o for o in openings}
    changed, added, used = [], [], set()
    for po in plan_openings:
        line = _plan_opening_line(po, plan_walls, place)
        if line is None:
            continue
        (ax, ay), (bx, by) = line
        cx, cy = (ax + bx) / 2, (ay + by) / 2
        width = po.width_m  # 도면 치수 그대로 (m)
        host, best = None, None
        for w in walls:
            L = math.dist(w.start, w.end)
            if L < 0.2:
                continue
            ux, uy = _dir(w)
            fx, fy = bx - ax, by - ay
            fl = math.hypot(fx, fy) or 1.0
            if abs(ux * fy / fl - uy * fx / fl) > SNAP_SIN:
                continue
            t = (cx - w.start[0]) * ux + (cy - w.start[1]) * uy
            d = abs((cx - w.start[0]) * -uy + (cy - w.start[1]) * ux)
            if d <= OPENING_SNAP_M and 0 <= t <= L and (best is None or d < best):
                host, best = (w, t, L), d
        if host is None:
            continue
        w, t, L = host
        width = min(width, L)
        offset = round(min(max(t - width / 2, 0.0), L - width), 4)
        kind = SAME_KIND.get(po.type, po.type)
        # 같은 벽, 같은 종류, 자리가 겹치는 스캔 문·창
        match = None
        for o in openings:
            if o.opening_id in used or o.wall_id != w.wall_id or SAME_KIND.get(o.type, o.type) != kind:
                continue
            oc = o.offset_m + o.width_m / 2
            gap = abs(oc - t) - (o.width_m + width) / 2
            if gap <= OPENING_MATCH_M:  # 겹치거나 사이가 이만큼 안쪽
                if match is None or abs(oc - t) < abs(match.offset_m + match.width_m / 2 - t):
                    match = o
        if match is not None:
            used.add(match.opening_id)
            new = match.model_copy(update={"offset_m": offset, "width_m": round(width, 4)})
            if new != match:
                out[match.opening_id] = new
                changed.append(match.opening_id)
        elif add_missing and not any(
                o.wall_id == w.wall_id and abs(o.offset_m + o.width_m / 2 - t) < (o.width_m + width) / 2 for o in out.values()):
            # 다른 종류라도 이미 그 자리에 문·창이 있으면 겹쳐 달지 않는다 (스캔이 베란다 문을 창으로 읽은 경우 등)
            n = len(added) + 1
            oid = f"fp{'d' if po.type == 'door' else 'win'}{n}"
            out[oid] = po.model_copy(update={"opening_id": oid, "wall_id": w.wall_id, "offset_m": offset, "width_m": round(width, 4)})
            added.append(oid)
    return list(out.values()), changed, added
