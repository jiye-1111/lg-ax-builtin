"""방 나누기: 벽으로 닫힌 칸 하나가 방 하나다. 벽지는 방마다 따로 칠한다.

벽 끝이 조금 떨어져 있어도(TOL 이내) 이어진 것으로 보고, 다른 벽 중간에 붙은 벽 끝에서는 그 벽을 나눈다.
벽 하나에는 두 면이 있다. 벽 start→end 방향으로 서서 왼쪽 면(left)과 오른쪽 면(right)이 각각 어느 방을 보는지 정한다.
긴 벽이 방 여러 개에 걸치면 구간마다 따로 적는다. 닫힌 칸에 안 들어가는 벽(끝이 떠 있는 벽)은 면 앞쪽이 들어 있는 방을 본다.
"""
from __future__ import annotations

import hashlib
import math

from .outline import MIN_AREA, TOL, _area

PROBE_M = 0.2  # 떠 있는 벽: 면에서 이만큼 앞이 어느 방인지 본다

# 방 이름 단서: 그 방에 있는 가구·가전 종류
CLUES = [
    ("욕실", {"toilet", "bathtub", "bidet"}),
    ("주방", {"refrigerator", "stove", "oven", "sink", "dishwasher", "cooktop", "range", "hood", "kimchi"}),
    ("침실", {"bed"}),
    ("거실", {"sofa", "television", "tvstand", "tv"}),
]


def _graph(walls, tol):
    nodes: list[tuple[float, float]] = []

    def nid(p) -> int:
        for i, q in enumerate(nodes):
            if math.hypot(p[0] - q[0], p[1] - q[1]) <= tol:
                return i
        nodes.append((float(p[0]), float(p[1])))
        return len(nodes) - 1

    ends = [(nid(w.start), nid(w.end)) for w in walls]
    edges: dict[tuple[int, int], int] = {}  # (작은 번호, 큰 번호) → 벽 번호
    for wi, (a, b) in enumerate(ends):
        if a == b:
            continue
        ax, ay = nodes[a]
        dx, dy = nodes[b][0] - ax, nodes[b][1] - ay
        L2 = dx * dx + dy * dy
        on = []
        for c, (cx, cy) in enumerate(nodes):
            if c in (a, b):
                continue
            t = ((cx - ax) * dx + (cy - ay) * dy) / L2
            if 0 < t < 1 and math.hypot(ax + t * dx - cx, ay + t * dy - cy) <= tol:
                on.append((t, c))
        chain = [a, *[c for _, c in sorted(on)], b]
        for u, v in zip(chain, chain[1:]):
            if u != v:
                edges.setdefault((min(u, v), max(u, v)), wi)
    return nodes, edges


def _faces(nodes, edges):
    """닫힌 칸들 (시계 반대 방향으로 도는 꼭짓점 번호). 끝이 떠 있는 벽은 먼저 뗀다."""
    adj: dict[int, set[int]] = {}
    for u, v in edges:
        adj.setdefault(u, set()).add(v)
        adj.setdefault(v, set()).add(u)
    loose = [n for n, nb in adj.items() if len(nb) < 2]
    while loose:
        n = loose.pop()
        for m in adj.pop(n, ()):
            adj[m].discard(n)
            if len(adj[m]) < 2:
                loose.append(m)
    ang = lambda a, b: math.atan2(nodes[b][1] - nodes[a][1], nodes[b][0] - nodes[a][0])
    seen, faces = set(), []
    for u in adj:
        for v in adj[u]:
            if (u, v) in seen:
                continue
            path, a, b = [], u, v
            for _ in range(4 * len(edges) + 4):
                seen.add((a, b))
                path.append(a)
                back = ang(b, a)
                # b에서 들어온 길(back)에서 시계 방향으로 가장 먼저 만나는 벽: 왼쪽 칸을 따라 돈다
                c = min(adj[b], key=lambda w: ((back - ang(b, w)) % (2 * math.pi)) or 2 * math.pi)
                a, b = b, c
                if (a, b) == (u, v):
                    break
            else:
                continue
            pts = [nodes[i] for i in path]
            signed = sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(pts, pts[1:] + pts[:1])) / 2
            if signed > 0 and signed >= MIN_AREA:
                faces.append(path)
    return faces


def _inside(p, poly) -> bool:
    x, y, c = p[0], p[1], False
    for (ax, ay), (bx, by) in zip(poly, poly[1:] + poly[:1]):
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            c = not c
    return c


def _merge(segs):
    out = []
    for t0, t1, rid in sorted(segs):
        if out and out[-1][2] == rid and t0 <= out[-1][1] + 1e-6:
            out[-1][1] = max(out[-1][1], t1)
        else:
            out.append([t0, t1, rid])
    return [[round(a, 4), round(b, 4), r] for a, b, r in out]


def find_rooms(walls, tol: float = TOL):
    """→ (rooms, sides). rooms = [{room_id, polygon [[x, y]...], area_m2, wall_ids}],
    sides = {wall_id: {"left": [[t0, t1, room_id]...], "right": [...]}}: 벽 start(0)→end(1) 사이 어디부터 어디까지 그 면이 어느 방을 보는지.
    긴 바깥벽이 방 여러 개에 걸치면 조각이 여러 개다. 방이 없는 쪽(집 밖)은 빈 목록."""
    walls = list(walls)
    nodes, edges = _graph(walls, tol)
    rooms, segs = [], {}  # segs[(벽 번호, 면)] = [[t0, t1, room_id]]
    for path in _faces(nodes, edges):
        wis = []
        for a, b in zip(path, path[1:] + path[:1]):
            wi = edges[(min(a, b), max(a, b))]
            w = walls[wi]
            dx, dy = w.end[0] - w.start[0], w.end[1] - w.start[1]
            L2 = dx * dx + dy * dy or 1
            ta, tb = (((nodes[i][0] - w.start[0]) * dx + (nodes[i][1] - w.start[1]) * dy) / L2 for i in (a, b))
            side = "left" if tb > ta else "right"  # 칸은 도는 방향의 왼쪽에 있다
            wis.append((wi, side, max(0.0, min(ta, tb)), min(1.0, max(ta, tb))))
        ids = sorted({walls[wi].wall_id for wi, *_ in wis})
        rid = "rm_" + hashlib.sha1("|".join(ids).encode()).hexdigest()[:8]
        poly = [[round(nodes[i][0], 3), round(nodes[i][1], 3)] for i in path]
        rooms.append({"room_id": rid, "polygon": poly, "area_m2": round(_area([tuple(p) for p in poly]), 3), "wall_ids": ids})
        for wi, side, t0, t1 in wis:
            segs.setdefault((wi, side), []).append([t0, t1, rid])
    sides = {}
    for wi, w in enumerate(walls):
        s = {}
        for side in ("left", "right"):
            got = segs.get((wi, side))
            if got:
                s[side] = _merge(got)
                continue
            dx, dy = w.end[0] - w.start[0], w.end[1] - w.start[1]
            L = math.hypot(dx, dy) or 1
            k = 1 if side == "left" else -1
            p = ((w.start[0] + w.end[0]) / 2 - k * dy / L * PROBE_M, (w.start[1] + w.end[1]) / 2 + k * dx / L * PROBE_M)
            hit = [r for r in rooms if _inside(p, r["polygon"])]
            s[side] = [[0.0, 1.0, min(hit, key=lambda r: r["area_m2"])["room_id"]]] if hit else []
        sides[w.wall_id] = s
    return rooms, sides


def name_rooms(rooms, things):
    """방 이름을 안에 있는 것으로 붙인다. things = [(종류, (x, y))]. 단서가 없으면 가장 큰 방이 거실, 나머지는 방."""
    got: dict[str, str] = {}
    for r in rooms:
        cats = {c for c, p in things if _inside(p, r["polygon"])}
        for name, keys in CLUES:
            if cats & keys:
                got[r["room_id"]] = name
                break
    rest = sorted((r for r in rooms if r["room_id"] not in got), key=lambda r: -r["area_m2"])
    if rest and "거실" not in got.values():
        got[rest.pop(0)["room_id"]] = "거실" if len(rooms) > 1 else "방"
    for r in rest:
        got[r["room_id"]] = "방"
    count: dict[str, int] = {}
    for n in got.values():
        count[n] = count.get(n, 0) + 1
    seen: dict[str, int] = {}
    out = []
    for r in sorted(rooms, key=lambda r: (min(p[1] for p in r["polygon"]), min(p[0] for p in r["polygon"]))):
        n = got[r["room_id"]]
        if count[n] > 1:
            seen[n] = seen.get(n, 0) + 1
            n = f"{n} {seen[n]}"
        out.append({**r, "name": n})
    order = ["거실", "주방", "침실", "욕실", "방"]
    return sorted(out, key=lambda r: (order.index(got[r["room_id"]]), r["name"]))  # 고를 때 보기 좋은 차례
