"""하우니로 주방 만들기: 비교 케이스·가격·순위·동선 (docs/specs/hauni-kitchen.md).

계산은 전부 여기(코드)가 한다. 하우니(대화)는 사용자의 말을 SKU·품목·명령으로 바꾸기만 한다.
- 케이스: 같은 품목(슬롯)의 후보는 한 주방에 같이 넣지 않는다. 슬롯마다 한 모델씩 골라 곱집합으로 만든다.
- 가격: 카탈로그 가격(LGE.COM 확인값)만. 없으면 '확인 필요'. 할인은 확인된 것만 계산에 넣는다.
- 순위: 배치 가능 → 동선 → 색상 순서로 단계별로 가른다 (가중 평균이 아니다).
- 동선: 격자 위에서 실제로 걸어가는 길 (벽·아일랜드를 가로지르는 직선이 아니다). 공식 기준이 없어 설계 비교용.
"""
from __future__ import annotations

import hashlib
import heapq
import itertools
import json
import math
from collections import Counter

# ---------------- 케이스 ----------------

def case_id(items: list[dict]) -> str:
    key = sorted((i["slot"], i["sku"], int(i.get("qty") or 1),
                  json.dumps({**(i.get("options") or {}), **({"owned_ids": sorted(i["owned_ids"])} if "owned_ids" in i else {})}, sort_keys=True)) for i in items)
    return "k_" + hashlib.sha1(json.dumps(key, ensure_ascii=False).encode()).hexdigest()[:10]


def make_cases(picks: dict[str, list[str]], qty: dict[str, int] | None = None, options: dict[str, dict] | None = None) -> list[dict]:
    """picks = {슬롯: [후보 SKU…]}. 슬롯마다 한 모델씩 → 곱집합. 같은 케이스는 한 번만."""
    qty, options = qty or {}, options or {}
    slots = [s for s in sorted(picks) if picks[s]]
    out, seen = [], set()
    for combo in itertools.product(*[list(dict.fromkeys(picks[s])) for s in slots]):
        items = [{"slot": s, "sku": k, "qty": max(1, int(qty.get(s, 1))), "options": dict(options.get(k) or {})} for s, k in zip(slots, combo)]
        cid = case_id(items)
        if cid in seen:
            continue
        seen.add(cid)
        out.append({"case_id": cid, "items": items})
    return out


# ---------------- 가격 ----------------
DISCOUNT_FIELDS = ("sku", "channel", "start", "end", "stackable", "condition", "source_url", "checked_at")


def _discount_ok(d: dict, today: str) -> bool:
    if not d.get("verified"):
        return False
    if any(d.get(k) is None or d.get(k) == "" for k in DISCOUNT_FIELDS):
        return False
    if d.get("amount_krw") is None and d.get("rate") is None:
        return False
    return str(d["start"]) <= today and (d["end"] == "상시" or today <= str(d["end"]))  # 상시 = 원문에 종료일 없음


def _discount_amount(d: dict, price: int) -> int:
    if d.get("amount_krw") is not None:
        return int(d["amount_krw"])
    return int(round(price * float(d["rate"])))


def price_summary(items: list[dict], prices: dict[str, dict], discounts: list[dict], owned: list[str], today: str) -> dict:
    """케이스 가격. 보유 가전은 신규 구매 금액에 넣지 않는다. 가격이 하나라도 없으면 '확인된 금액 소계'."""
    rows, subtotal, complete = [], 0, True
    owned = Counter(owned)
    for it in items:
        sku, q = it["sku"], int(it.get("qty") or 1)
        own_q = min(q, len(set(it["owned_ids"]))) if "owned_ids" in it else min(q, owned[sku])
        owned[sku] = max(0, owned[sku] - own_q)
        buy_q = q - own_q
        p = prices.get(sku) or {}
        price = p.get("price_krw")
        mine = [d for d in discounts if d.get("sku") == sku]
        good = [d for d in mine if price is not None and _discount_ok(d, today)
                and d.get("base_price_krw") in (None, price)]  # 할인 시트 판매가가 지금과 다르면 확인 필요
        stack = sum(_discount_amount(d, price) for d in good if d.get("stackable"))
        single = max((_discount_amount(d, price) for d in good if not d.get("stackable")), default=0)
        use = [d for d in good if d.get("stackable")] if stack >= single else [max((d for d in good if not d.get("stackable")), key=lambda d: _discount_amount(d, price))]
        per_unit = max(stack, single)
        row = {"slot": it["slot"], "sku": sku, "qty": q, "owned": buy_q == 0,
               "owned_qty": own_q, "purchase_qty": buy_q, "price_krw": price,
               "status": "보유 가전" if not buy_q else "확인됨" if price is not None else "확인 필요",
               "price_checked_at": p.get("price_checked_at"), "source_url": p.get("source_url"),
               "discounts": [{k: d.get(k) for k in (*DISCOUNT_FIELDS, "amount_krw", "rate")} for d in use if use and per_unit and buy_q],
               "discounts_unconfirmed": [{k: d.get(k) for k in (*DISCOUNT_FIELDS, "amount_krw", "rate", "verified")} for d in mine if d not in good],
               "discount_krw": per_unit * buy_q if price is not None else 0}
        row["line_krw"] = 0 if not buy_q else None if price is None else price * buy_q - row["discount_krw"]
        if not row["owned"]:
            if price is None:
                complete = False
            else:
                subtotal += row["line_krw"]
        rows.append(row)
    return {"rows": rows, "subtotal_krw": subtotal, "complete": complete, "label": "합계" if complete else "확인된 금액 소계",
            "discount_note": None if any(r["discounts"] for r in rows) else "확인된 할인 정보가 없어요 (확인 필요)"}


# ---------------- 순위 ----------------
TIERS = ("ok", "needs_check", "blocked")
SIMILAR_M = 0.3  # 동선 길이가 이만큼 안이면 '비슷하다'로 보고 색으로 가른다 (설계 비교용 값)


def _flow_key(c: dict):
    f = c.get("flow") or {}
    reach = bool(f.get("reachable"))
    return (0 if reach else 1, 1 if f.get("door_blocks") else 0, f.get("length_m") if f.get("length_m") is not None else math.inf)


def _order(cases: list[dict]) -> list[dict]:
    rows = sorted(cases, key=lambda c: (_flow_key(c), c["case_id"]))
    out, i = [], 0
    while i < len(rows):  # 동선이 비슷한 것끼리 묶고, 그 안에서만 색으로 가른다
        head = _flow_key(rows[i])
        j = i + 1
        while j < len(rows):
            k = _flow_key(rows[j])
            if k[:2] != head[:2] or not (k[2] - head[2] <= SIMILAR_M):
                break
            j += 1
        grp = rows[i:j]
        grp.sort(key=lambda c: (-((c.get("colour") or {}).get("score") or 0.0), c["case_id"]))
        out += grp
        i = j
    return out


def rank_cases(cases: list[dict], top_n: int = 2) -> dict:
    by = {t: [c for c in cases if (c.get("check") or {}).get("tier") == t] for t in TIERS}
    ranked = _order(by["ok"])
    return {"ranked": ranked, "top": ranked[:top_n], "needs_check": _order(by["needs_check"]), "blocked": sorted(by["blocked"], key=lambda c: c["case_id"])}


# ---------------- 동선 ----------------
GRID_M = 0.1
PASS_M = 0.6   # 사람이 지나가는 폭으로 보는 값 (공식 기준 아님, 설계 비교용)
FLOW_BASIS = "설계 비교용 (공식 기준 없음)"


def _box_dist(px: float, py: float, b: dict) -> float:
    u = (math.sin(b["yaw"]), -math.cos(b["yaw"]))
    v = (math.cos(b["yaw"]), math.sin(b["yaw"]))
    dx, dy = px - b["xz"][0], py - b["xz"][1]
    a, c = abs(dx * u[0] + dy * u[1]) - b["w"] / 2, abs(dx * v[0] + dy * v[1]) - b["d"] / 2
    if a <= 0 and c <= 0:
        return 0.0
    return math.hypot(max(a, 0.0), max(c, 0.0))


def _seg_dist(px, py, a, b):
    ax, ay = a
    bx, by = b
    vx, vy = bx - ax, by - ay
    L2 = vx * vx + vy * vy or 1e-12
    t = max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / L2))
    return math.hypot(px - ax - t * vx, py - ay - t * vy)


def _inside(px, py, poly) -> bool:
    inside = False
    n = len(poly)
    for i in range(n):
        (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % n]
        if (y1 > py) != (y2 > py) and px < (x2 - x1) * (py - y1) / ((y2 - y1) or 1e-12) + x1:
            inside = not inside
    return inside


class _Grid:
    def __init__(self, poly, bodies):
        xs, ys = [p[0] for p in poly], [p[1] for p in poly]
        self.x0, self.y0 = min(xs), min(ys)
        self.nx = int(math.ceil((max(xs) - self.x0) / GRID_M)) + 1
        self.ny = int(math.ceil((max(ys) - self.y0) / GRID_M)) + 1
        self.poly = poly
        self.base = self._field(bodies)

    def pt(self, i, j):
        return (self.x0 + i * GRID_M, self.y0 + j * GRID_M)

    def cell(self, p):
        return (min(self.nx - 1, max(0, round((p[0] - self.x0) / GRID_M))), min(self.ny - 1, max(0, round((p[1] - self.y0) / GRID_M))))

    def _field(self, bodies, base=None):
        """칸마다 가장 가까운 벽·물건까지 거리 (방 밖은 0)."""
        f = {}
        edges = [(self.poly[i], self.poly[(i + 1) % len(self.poly)]) for i in range(len(self.poly))]
        for i in range(self.nx):
            for j in range(self.ny):
                x, y = self.pt(i, j)
                if base is not None:
                    d0 = base.get((i, j), 0.0)
                    if d0 <= 0:
                        f[(i, j)] = 0.0
                        continue
                    f[(i, j)] = min([d0] + [_box_dist(x, y, b) for b in bodies])
                    continue
                if not _inside(x, y, self.poly):
                    f[(i, j)] = 0.0
                    continue
                d = min(_seg_dist(x, y, a, b) for a, b in edges)
                for b in bodies:
                    d = min(d, _box_dist(x, y, b))
                f[(i, j)] = d
        return f

    def with_bodies(self, bodies):
        return self._field(bodies, self.base) if bodies else self.base


def _near_free(field, grid, p, need):
    c = grid.cell(p)
    if field.get(c, 0) >= need:
        return c
    best, bd = None, math.inf
    r = int(0.6 / GRID_M)
    for i in range(c[0] - r, c[0] + r + 1):
        for j in range(c[1] - r, c[1] + r + 1):
            if field.get((i, j), 0) >= need:
                d = math.hypot(i - c[0], j - c[1])
                if d < bd:
                    best, bd = (i, j), d
    return best


NB = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0), (1, 1, math.sqrt(2)), (1, -1, math.sqrt(2)), (-1, 1, math.sqrt(2)), (-1, -1, math.sqrt(2))]


def _shortest(field, a, b, need):
    """field ≥ need인 칸만 밟는 가장 짧은 길. (길이 m, 지나간 칸) 또는 (None, None)."""
    dist, prev, pq = {a: 0.0}, {}, [(0.0, a)]
    while pq:
        d, c = heapq.heappop(pq)
        if c == b:
            path = [c]
            while c in prev:
                c = prev[c]
                path.append(c)
            return d * GRID_M, path[::-1]
        if d > dist.get(c, math.inf):
            continue
        for di, dj, w in NB:
            n = (c[0] + di, c[1] + dj)
            if field.get(n, 0) < need:
                continue
            nd = d + w
            if nd < dist.get(n, math.inf):
                dist[n], prev[n] = nd, c
                heapq.heappush(pq, (nd, n))
    return None, None


def _bottleneck(field, a, b):
    """a → b로 갈 수 있는 길 가운데 가장 좁은 곳이 가장 넓은 길의 그 폭 (반지름)."""
    best, pq = {a: field.get(a, 0)}, [(-field.get(a, 0), a)]
    while pq:
        w, c = heapq.heappop(pq)
        w = -w
        if c == b:
            return w
        if w < best.get(c, -1):
            continue
        for di, dj, _ in NB:
            n = (c[0] + di, c[1] + dj)
            if n not in field or field[n] <= 0:
                continue
            nw = min(w, field[n])
            if nw > best.get(n, -1):
                best[n] = nw
                heapq.heappush(pq, (-nw, n))
    return 0.0


def _legs(field, grid, stops):
    total, narrow = 0.0, math.inf
    for s, e in zip(stops, stops[1:]):
        a, b = _near_free(field, grid, s, PASS_M / 2), _near_free(field, grid, e, PASS_M / 2)
        if a is None or b is None:
            return None, 0.0
        L, _ = _shortest(field, a, b, PASS_M / 2)
        if L is None:
            return None, 0.0
        total += L
        narrow = min(narrow, _bottleneck(field, a, b))
    return total, narrow


def walk_flow(room_poly, bodies: list[dict], stops: list[tuple[float, float]], door_zones: list[dict]) -> dict:
    """stops(냉장고 앞 → 싱크 앞 → 인덕션 앞)를 차례로 실제로 걸어가는 길.
    door_zones = 냉장고·식기세척기 문을 연 자리. 열었을 때 길이 막히거나 좁아지면 door_blocks."""
    grid = _Grid(room_poly, bodies)
    L, narrow = _legs(grid.base, grid, stops)
    if L is None:
        return {"reachable": False, "length_m": None, "narrowest_m": None, "door_blocks": False, "basis": FLOW_BASIS,
                "note": "작업 자리 사이를 지나갈 길이 없어요"}
    width = round(min(2 * narrow, 9.99), 2)
    out = {"reachable": True, "length_m": round(L, 2), "narrowest_m": width, "door_blocks": False, "basis": FLOW_BASIS}
    if door_zones:
        f2 = grid.with_bodies(door_zones)
        L2, n2 = _legs(f2, grid, stops)
        if L2 is None or L2 > L + 0.5:
            out["door_blocks"] = True
            out["note"] = "냉장고·식기세척기 문을 열면 주 통로가 막혀요"
        else:
            out["note"] = "주 통로를 문이 막지 않아요"
            out["narrowest_open_m"] = round(min(2 * n2, 9.99), 2)
    else:
        out["note"] = "주 통로에 문 여는 가전이 없어요"
    return out
