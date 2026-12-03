"""도면과 스캔이 다를 때 맞추기. 순수 계산 (지예, 2026-12-03).

도면은 뼈대(방 배치, 문, 스캔 안 한 곳), 스캔은 스캔한 곳의 실측 길이를 맡는다.
도면 기준 구조(planfit.plan_structure)로 만든 벽을 스캔 벽에 견줘서
- 스캔 벽과 같은 도면 벽은 그 면이 스캔 벽 위에 오도록 민다. QUIET_M 안쪽이면 묻지 않는다.
  더 크게 다르면 스캔대로 먼저 맞추고 '다른 벽'으로 알린다(도면대로를 고르면 그 벽은 도면 그대로).
- 스캔에만 있는 벽은 새로 단다(id 's' + 스캔 id). 스캔한 곳 안을 지나는데 스캔에 없는 도면 벽은 뺀다.
- 민 벽에 이어진 벽(모서리·T자)은 끝을 새 벽선과 만나는 점으로 옮겨 따라 늘고 준다.
- 벽마다 스캔이 실제로 본 구간(seen_m)을 적는다. 판정은 스캔이 못 본 구간을 '확인 필요'로 본다.
규칙은 docs/specs/fit-rules.md '도면과 스캔이 다를 때'와 같아야 한다.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

QUIET_M = 0.05     # 이 안쪽 차이는 묻지 않고 스캔에 맞춘다
MATCH_M = 0.6      # 스캔 벽에서 이 안쪽의 나란한 도면 벽 면이면 같은 벽 (넘으면 스캔에만 있는 벽)
PARALLEL_SIN = 0.05
OVERLAP = 0.5      # 스캔 벽 길이의 이만큼은 도면 벽과 겹쳐야 같은 벽
MIN_SCAN_M = 0.5   # 이보다 짧은 스캔 벽은 견주지 않는다
JOIN_M = 0.15      # 벽 끝이 다른 벽(두께 반 포함)에서 이 안이면 이어진 벽
CLEAR_M = 0.3      # 스캔 벽에서 이만큼 떨어져 스캔 바닥 안을 지나는 도면 벽은 스캔에 없는 벽
DEFAULT_THICK_M = 0.1


@dataclass
class Result:
    walls: list
    openings: list
    diffs: list = field(default_factory=list)


def _dir(a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy)
    return (dx / L, dy / L) if L > 1e-9 else (0.0, 0.0)


def _cross(u, v):
    return u[0] * v[1] - u[1] * v[0]


def _meet(p, u, q, v):
    den = _cross(u, v)
    if abs(den) < PARALLEL_SIN:
        return None
    t = _cross((q[0] - p[0], q[1] - p[1]), v) / den
    return (p[0] + u[0] * t, p[1] + u[1] * t)


def _seg_dist(p, a, b):
    L2 = (b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2
    t = 0.0 if L2 < 1e-12 else max(0.0, min(1.0, ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / L2))
    return math.dist(p, (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))


def _inside(p, poly):
    hit = False
    for i in range(len(poly)):
        (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % len(poly)]
        if (y1 > p[1]) != (y2 > p[1]) and p[0] < x1 + (p[1] - y1) * (x2 - x1) / (y2 - y1):
            hit = not hit
    return hit


def _r(p):
    return (round(p[0], 4), round(p[1], 4))


def _match(sw, plan_walls, center):
    """스캔 벽 sw와 같은 도면 벽과, 그 벽을 왼쪽 법선 방향으로 밀 거리 (벽, 민 거리). 없으면 (None, None)"""
    su = _dir(sw.start, sw.end)
    sL = math.dist(sw.start, sw.end)
    mid = ((sw.start[0] + sw.end[0]) / 2, (sw.start[1] + sw.end[1]) / 2)
    best = (None, None)
    for w in plan_walls:
        u = _dir(w.start, w.end)
        if abs(_cross(u, su)) > PARALLEL_SIN:
            continue
        L = math.dist(w.start, w.end)
        t0 = (sw.start[0] - w.start[0]) * u[0] + (sw.start[1] - w.start[1]) * u[1]
        t1 = (sw.end[0] - w.start[0]) * u[0] + (sw.end[1] - w.start[1]) * u[1]
        if min(max(t0, t1), L) - max(min(t0, t1), 0.0) < OVERLAP * sL:
            continue
        n = (-u[1], u[0])
        dc = (mid[0] - w.start[0]) * n[0] + (mid[1] - w.start[1]) * n[1]  # 스캔 면이 도면 중심선에서 떨어진 거리
        h = (w.thickness_m or DEFAULT_THICK_M) / 2
        side = 1 if (center[0] - w.start[0]) * n[0] + (center[1] - w.start[1]) * n[1] >= 0 else -1
        s = dc - side * h  # 스캔 방 쪽 면이 스캔 면에 오도록 민 거리
        if abs(s) <= MATCH_M and (best[1] is None or abs(s) < abs(best[1])):
            best = (w, s)
    return best


def reconcile(scan_walls, walls, openings, scan_floor, choices: dict[str, str]) -> Result:
    """walls·openings: 도면 기준 구조(스캔 좌표). scan_floor: 스캔 바닥 테두리(없으면 None).
    choices: 다른 벽 key → 'scan' | 'plan' (사람이 고른 것, 없으면 스캔대로)."""
    from core.models import ScannedDims, Wall

    pick = lambda key: "plan" if choices.get(key) == "plan" else "scan"  # noqa: E731
    xs = [q for w in scan_walls for q in (w.start, w.end)] or [(0.0, 0.0)]
    center = (sum(p[0] for p in xs) / len(xs), sum(p[1] for p in xs) / len(xs))
    seen: dict[str, list] = {}
    pushes: dict[str, list] = {}
    added = []
    for sw in scan_walls:
        if math.dist(sw.start, sw.end) < MIN_SCAN_M:
            continue
        w, s = _match(sw, walls, center)
        if w is None:
            added.append(sw)
            continue
        pushes.setdefault(w.wall_id, []).append((s, math.dist(sw.start, sw.end)))
        seen.setdefault(w.wall_id, []).append(sw)

    diffs, shift = [], {}
    for w in walls:
        ps = pushes.get(w.wall_id)
        if not ps:
            continue
        s = sum(a * b for a, b in ps) / sum(b for _, b in ps)
        if abs(s) < 1e-4:
            continue
        if abs(s) > QUIET_M:
            u = _dir(w.start, w.end)
            n = (-u[1], u[0])
            mid = ((w.start[0] + w.end[0]) / 2, (w.start[1] + w.end[1]) / 2)
            inward = ((center[0] - mid[0]) * n[0] + (center[1] - mid[1]) * n[1]) * s > 0
            cm = round(abs(s) * 100)
            p = pick(w.wall_id)
            diffs.append({"key": w.wall_id, "kind": "moved", "wall_id": w.wall_id, "cm": cm, "inward": inward, "pick": p,
                          "text": f"스캔해 보니 이 벽이 도면보다 {cm}cm {'안쪽' if inward else '바깥쪽'}에 있어요"})
            if p == "plan":
                continue
        shift[w.wall_id] = s

    removed = set()
    if scan_floor:
        for w in walls:
            if w.wall_id in pushes:
                continue
            pts = [(w.start[0] + (w.end[0] - w.start[0]) * k, w.start[1] + (w.end[1] - w.start[1]) * k) for k in (0.1, 0.3, 0.5, 0.7, 0.9)]
            inner = sum(1 for p in pts if _inside(p, scan_floor) and all(_seg_dist(p, sw.start, sw.end) > CLEAR_M for sw in scan_walls))
            if inner >= 3:
                p = pick(w.wall_id)
                diffs.append({"key": w.wall_id, "kind": "removed", "wall_id": w.wall_id, "cm": None, "inward": None, "pick": p,
                              "line": [[round(v, 4) for v in w.start], [round(v, 4) for v in w.end]],
                              "text": "도면에 있는 벽이 스캔에는 없어요"})
                if p == "scan":
                    removed.add(w.wall_id)

    out = [w for w in walls if w.wall_id not in removed]
    thick_default = sorted(w.thickness_m or DEFAULT_THICK_M for w in walls)[len(walls) // 2] if walls else DEFAULT_THICK_M
    moved = set(shift)
    for sw in added:  # 스캔에만 있는 벽: 스캔 면에서 바깥(스캔 방 반대쪽)으로 두께 반만큼 옮긴 중심선
        key = "s" + sw.wall_id
        p = pick(key)
        u = _dir(sw.start, sw.end)
        n = (-u[1], u[0])
        mid = ((sw.start[0] + sw.end[0]) / 2, (sw.start[1] + sw.end[1]) / 2)
        out_sign = -1 if (center[0] - mid[0]) * n[0] + (center[1] - mid[1]) * n[1] > 0 else 1
        h = thick_default / 2 * out_sign
        a, b = (sw.start[0] + n[0] * h, sw.start[1] + n[1] * h), (sw.end[0] + n[0] * h, sw.end[1] + n[1] * h)
        diffs.append({"key": key, "kind": "added", "wall_id": key, "cm": None, "inward": None, "pick": p,
                      "line": [[round(v, 4) for v in a], [round(v, 4) for v in b]], "text": "도면에 없는 벽이 스캔에 있어요"})
        if p == "scan":
            out.append(Wall(wall_id=key, start=_r(a), end=_r(b), thickness_m=thick_default,
                            scanned=ScannedDims(length_m=round(math.dist(a, b), 3), height_m=sw.scanned.height_m)))
            moved.add(key)
            seen[key] = [sw]

    # 민 벽선, 그리고 이어진 벽 끝을 새 벽선끼리 만나는 점으로
    def line(w):
        s = shift.get(w.wall_id, 0.0)
        u = _dir(w.start, w.end)
        n = (-u[1], u[0])
        return (w.start[0] + n[0] * s, w.start[1] + n[1] * s), u
    lines = {w.wall_id: line(w) for w in out}
    final = []
    for w in out:
        p0, u = lines[w.wall_id]
        L = math.dist(w.start, w.end)
        ends = [p0, (p0[0] + u[0] * L, p0[1] + u[1] * L)]
        for k, pt in enumerate((w.start, w.end)):
            best = None
            for o in out:
                if o is w or (w.wall_id not in moved and o.wall_id not in moved):
                    continue
                ou = _dir(o.start, o.end)
                if abs(_cross(u, ou)) < PARALLEL_SIN:
                    continue
                d = _seg_dist(pt, o.start, o.end)
                if d <= JOIN_M + (o.thickness_m or DEFAULT_THICK_M) / 2 and (best is None or d < best[0]):
                    best = (d, o)
            if best is not None:
                q, qu = lines[best[1].wall_id]
                hit = _meet(lines[w.wall_id][0], u, q, qu)
                if hit is not None:
                    ends[k] = hit
        a, b = _r(ends[0]), _r(ends[1])
        if (a, b) == (tuple(w.start), tuple(w.end)):
            final.append(w)
        else:
            final.append(w.model_copy(update={"start": a, "end": b,
                                               "scanned": w.scanned.model_copy(update={"length_m": round(math.dist(a, b), 3)})}))

    # 스캔이 실제로 본 구간
    walls_out = []
    for w in final:
        L = math.dist(w.start, w.end)
        u = _dir(w.start, w.end)
        span = (0.0, 0.0)
        ts = [(p[0] - w.start[0]) * u[0] + (p[1] - w.start[1]) * u[1] for sw in seen.get(w.wall_id, []) for p in (sw.start, sw.end)]
        if ts:
            span = (round(max(0.0, min(ts)), 3), round(min(L, max(ts)), 3))
        walls_out.append(w.model_copy(update={"seen_m": span}))

    # 문·창: 벽이 옮겨져도 제자리에, 뺀 벽의 것은 같이 뺀다
    old = {w.wall_id: w for w in walls}
    new = {w.wall_id: w for w in walls_out}
    ops = []
    for o in openings:
        if o.wall_id in removed:
            continue
        a, b = old.get(o.wall_id), new.get(o.wall_id)
        if a is not None and b is not None and (a.start, a.end) != (b.start, b.end):
            ua, ub = _dir(a.start, a.end), _dir(b.start, b.end)
            c = o.offset_m + o.width_m / 2
            p = (a.start[0] + ua[0] * c, a.start[1] + ua[1] * c)
            t = (p[0] - b.start[0]) * ub[0] + (p[1] - b.start[1]) * ub[1]
            L1 = math.dist(b.start, b.end)
            o = o.model_copy(update={"offset_m": round(min(max(t - o.width_m / 2, 0.0), max(L1 - o.width_m, 0.0)), 4)})
        ops.append(o)
    return Result(walls_out, ops, diffs)
