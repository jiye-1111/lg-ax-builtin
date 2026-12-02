"""가구 밀착·충돌 막기 (docs/specs/collide.md).

끄는 가구(또는 그룹)가 다른 가구·벽을 지나가지 못하게, 이동 경로를 따라 처음 닿는 자리에서 멈춘다.
화면(apps/web/js/collide.js)과 같은 계산이다. 둘이 같은 답을 내는지 tests/unit/test_collide.py가 견준다.

상자(body) = {id, xz: [x, y], yaw, w, d, y0, y1}. 평면에서는 돌린 직사각형, 높이는 y0~y1.
폭 축 u = (sin yaw, -cos yaw), 깊이 축 v = (cos yaw, sin yaw) — snap.js와 같다.
- 맞닿음(겹친 깊이 ≤ EPS_M)은 겹침이 아니다. 높이가 겹치지 않으면(상부장 ↔ 하부장) 평면에서 겹쳐도 괜찮다.
- 처음부터 겹쳐 있던 것(예전에 저장된 자리)은 빼낼 수는 있고 더 깊이 넣을 수는 없다.
- 막히면 그 자리에서 맞닿은 면을 따라 남은 만큼 미끄러진다 (한 번).
"""
from __future__ import annotations

import math

EPS_M = 1e-6       # 이 깊이까지는 맞닿음으로 본다 (부동소수 오차)
GAP_M = 1e-5       # 막혀 멈출 때는 이만큼 덜 가서 선다 (판정 recommender.pose.overlaps가 맞닿음으로 보게)
STEP_M = 0.01      # 경로를 이 간격으로 본다 (가장 얇은 벽·장보다 훨씬 작다)
MAX_STEPS = 4000
BISECT = 40
WALL_H_M = 100.0   # 벽은 높이 제한 없이 막는다


def _axes(yaw: float):
    return (math.sin(yaw), -math.cos(yaw)), (math.cos(yaw), math.sin(yaw))


def _r(x: float) -> float:
    return round(x, 12)


def body(x: dict, kind: str = "placement") -> dict:
    """배치 하나 → 상자. base_m = 바닥에서 밑면까지 (벽에 건 장·올려 둔 가전)."""
    w, h, d = x["size_m"]
    y0 = float(x.get("base_m") or 0.0)
    return {"id": x["placement_id"], "xz": [float(x["center_xz"][0]), float(x["center_xz"][1])], "yaw": float(x["yaw_rad"]),
            "w": float(w), "d": float(d), "y0": y0, "y1": y0 + float(h)}


def _wall(wl: dict) -> dict | None:
    (sx, sy), (ex, ey) = wl["start"], wl["end"]
    dx, dy = ex - sx, ey - sy
    L = math.hypot(dx, dy)
    if L < 1e-6:
        return None
    return {"id": wl["wall_id"], "xz": [(sx + ex) / 2, (sy + ey) / 2], "yaw": math.atan2(dy, dx) + math.pi / 2,
            "w": L, "d": float(wl.get("thickness_m") or 0.1), "y0": 0.0, "y1": WALL_H_M}


def _object(o: dict) -> dict:
    # 스캔 가구는 3D에서 -yaw로 돌려 그린다 (폭 = 3D x축) → 배치 yaw로는 +90°
    bb, pos = o["bbox_m"], o["position"]
    return {"id": o["object_id"], "xz": [float(pos[0]), float(pos[2])], "yaw": float(o.get("yaw_rad") or 0.0) + math.pi / 2,
            "w": float(bb["w"]), "d": float(bb["d"]), "y0": float(pos[1]) - bb["h"] / 2, "y1": float(pos[1]) + bb["h"] / 2}


def bodies_from(placements: list[dict], walls: list[dict], objects: list[dict], movers: list[str], *,
                flat=(), hidden=(), slot_hosts=(), scan_hosts=()) -> list[dict]:
    """끄는 것(movers)이 부딪힐 수 있는 상자들.

    빼는 것: 끄는 것 자신(그룹이면 구성원 모두), 같이 움직이는 것(위에 올린 가전·장 속 가전·같이 놓은 하부장),
    장 속에 든 가전(장이 대신 막는다), 바닥에 까는 것(러그), 치운 가구·철거한 벽.
    slot_hosts가 있으면(장 칸에 끼우는 빌트인을 끄는 중) 그 장들과 스캔 하부장(scan_hosts)은 막지 않는다 — 끼우기 규칙이 따로 있다.
    """
    move = set(movers)
    by_id = {x.get("placement_id"): x for x in placements}
    me = [by_id[i] for i in movers if i in by_id]
    linked = set()
    for m in me:
        for k in ("on", "in_cab", "host_of"):
            if m.get(k):
                linked.add(m[k])
    gone, flat, hosts, scans = set(hidden), set(flat), set(slot_hosts), set(scan_hosts)
    out = []
    for x in placements:
        i = x.get("placement_id")
        if i in move or i in linked or not x.get("size_m") or x.get("sku") in flat or x.get("in_cab"):
            continue
        if any(x.get(k) in move for k in ("on", "host_of")):
            continue
        if x.get("sku") in hosts:
            continue
        out.append(body(x))
    for wl in walls:
        if wl.get("wall_id") in gone:
            continue
        w = _wall(wl)
        if w:
            out.append(w)
    for o in objects:
        if o.get("object_id") in gone or (hosts and o.get("object_id") in scans):
            continue
        out.append(_object(o))
    return out


def penetration(a: dict, b: dict):
    """a가 b에 들어간 깊이와 b → a 방향(빼내는 쪽). 음수면 떨어져 있다. 높이가 안 겹치면 (-1, None)."""
    if min(a["y1"], b["y1"]) - max(a["y0"], b["y0"]) <= EPS_M:
        return -1.0, None
    ua, va = _axes(a["yaw"])
    ub, vb = _axes(b["yaw"])
    dx, dy = a["xz"][0] - b["xz"][0], a["xz"][1] - b["xz"][1]
    best, normal = math.inf, None
    for ax in (ua, va, ub, vb):
        ra = a["w"] / 2 * abs(ua[0] * ax[0] + ua[1] * ax[1]) + a["d"] / 2 * abs(va[0] * ax[0] + va[1] * ax[1])
        rb = b["w"] / 2 * abs(ub[0] * ax[0] + ub[1] * ax[1]) + b["d"] / 2 * abs(vb[0] * ax[0] + vb[1] * ax[1])
        dist = dx * ax[0] + dy * ax[1]
        ov = ra + rb - abs(dist)
        if ov < best:
            best = ov
            normal = (ax[0], ax[1]) if dist >= 0 else (-ax[0], -ax[1])
    return best, normal


def _at(bx: dict, dx: float, dy: float) -> dict:
    return {**bx, "xz": [bx["xz"][0] + dx, bx["xz"][1] + dy]}


def _near(movers, delta, obstacles):
    """경로 근처에 있는 것만 본다 (빠르게)."""
    out = []
    L = math.hypot(*delta)
    for o in obstacles:
        ro = math.hypot(o["w"], o["d"]) / 2
        for m in movers:
            rm = math.hypot(m["w"], m["d"]) / 2
            mid = (m["xz"][0] + delta[0] / 2, m["xz"][1] + delta[1] / 2)
            if math.dist(mid, o["xz"]) <= rm + ro + L / 2 + 1e-6:
                out.append(o)
                break
    return out


def _first_hit(movers, base, obstacles, dx, dy, tol=EPS_M):
    for m in movers:
        for o in obstacles:
            pen, _ = penetration(_at(m, dx, dy), o)
            if pen > base[(m["id"], o["id"])] + tol:
                return m, o
    return None


def _run(movers, delta, obstacles, base):
    """경로를 따라 처음 막히는 자리까지. (갈 수 있는 이동, 막은 것 (mover, obstacle) 또는 None)"""
    L = math.hypot(*delta)
    if L < 1e-9:
        return (0.0, 0.0), None
    n = min(MAX_STEPS, max(1, math.ceil(L / STEP_M)))
    lo = 0.0
    for i in range(1, n + 1):
        t = i / n
        hit = _first_hit(movers, base, obstacles, delta[0] * t, delta[1] * t)
        if hit:
            hi = t
            for _ in range(BISECT):
                mid = (lo + hi) / 2
                h2 = _first_hit(movers, base, obstacles, delta[0] * mid, delta[1] * mid, -GAP_M)
                if h2:
                    hi, hit = mid, h2
                else:
                    lo = mid
            return (delta[0] * lo, delta[1] * lo), hit
        lo = t
    return (delta[0], delta[1]), None


def fits(movers: list[dict], delta, obstacles: list[dict]) -> bool:
    """delta만큼 옮긴 자리에서 더 겹치는 것이 없는지 (경로는 안 본다 — 화면이 이미 경로를 검사해 온 자리를 저장할 때)."""
    for m in movers:
        moved = _at(m, float(delta[0]), float(delta[1]))
        for o in obstacles:
            if penetration(moved, o)[0] > max(0.0, penetration(m, o)[0]) + EPS_M:
                return False
    return True


def sweep(movers: list[dict], delta, obstacles: list[dict]) -> dict:
    """movers(같이 움직이는 상자들)를 delta만큼 옮길 때 실제로 갈 수 있는 이동.

    돌려주는 것: {delta: [dx, dy], hit: 막은 것 id 또는 None, by: 부딪힌 구성원 id, normal: 빼내는 쪽}
    """
    delta = (float(delta[0]), float(delta[1]))
    obs = _near(movers, delta, obstacles)
    base = {}
    for m in movers:
        for o in obs:
            base[(m["id"], o["id"])] = max(0.0, penetration(m, o)[0])
    (dx, dy), hit = _run(movers, delta, obs, base)
    if not hit:
        return {"delta": [_r(dx), _r(dy)], "hit": None, "by": None, "normal": None}
    m, o = hit
    # 맞닿은 면의 방향: 막힌 바로 다음 자리에서 본다
    t_over = 1e-4 / max(math.hypot(*delta), 1e-9)
    _, n = penetration(_at(m, dx + delta[0] * t_over, dy + delta[1] * t_over), o)
    if n:
        rx, ry = delta[0] - dx, delta[1] - dy
        along = rx * n[0] + ry * n[1]
        tx, ty = rx - along * n[0], ry - along * n[1]
        if math.hypot(tx, ty) > 1e-6:
            moved = [_at(mm, dx, dy) for mm in movers]
            (sx, sy), _ = _run(moved, (tx, ty), obs, base)
            dx, dy = dx + sx, dy + sy
    return {"delta": [_r(dx), _r(dy)], "hit": o["id"], "by": m["id"], "normal": [_r(n[0]), _r(n[1])] if n else None}
