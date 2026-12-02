"""벽면 자동 채움: 일자형 벽 하나를 키큰장 블록 + 하부 줄 + 상부 줄 + 마감재로 채운다.

docs/builtin-layout/PLAN.md §Phase 2 · RULES.md. 순수 계산만 한다 (LLM·DB 없음). 같은 입력이면 같은 결과.
- 가전 장 폭·높이·깊이는 부르는 쪽(서비스)이 모델별 공식 기준으로 계산해 넘긴다. 여기서는 가전 장을 줄이지 않는다.
- 남는 폭은 가변 수납장 폭·틈막이판으로만 맞춘다. 모자라면 억지로 만들지 않고 까닭을 돌려준다.

입력 ctx:
  length_mm, openings[{id,type,s0,s1,y0,y1}], obstacles[{s0,s1,y0,y1}], ends{l,r: wall|open}, ceiling{mm, ok},
  tall[{key,preset,kind,w,h,d,sku?}] (키큰장 블록, 벽 끝 쪽부터),
  base{sink, dishwasher?, cooktop?} (각 {key,preset,kind,w,h,d,sku?,cutout_mm?}),
  tall_side: l|r|None (None이면 둘 다 해 보고 채움률이 높은 쪽, 같으면 l)
"""
from __future__ import annotations

from .assembly import BASE_H, COUNTER_ROLES, doors_for, finishes, rule, split_width

TALL_H = 2300         # 키큰장 블록이 차지한다고 보는 높이 (창·물건 검사용)
UPPER_PRESET_H = 600  # wall_door 프리셋 외경 높이 (천장을 모를 때 그대로 쓴다)
HOOD_W, HOOD_BASE, HOOD_H = 600, 1600, 400  # bay_hood 프리셋
ROLE = {"sink": "sink", "dishwasher": "dishwasher", "cooktop_base": "cooktop"}


def _free(L: float, blocks) -> list[list[float]]:
    out, x = [], 0.0
    for a, b in sorted((max(0.0, a), min(L, b)) for a, b in blocks if b > a):
        if a > x + 0.5:
            out.append([x, a])
        x = max(x, b)
    if L > x + 0.5:
        out.append([x, L])
    return out


def _hit(y0, y1, lo, hi) -> bool:
    return min(y1, hi) - max(y0, lo) > 0.5


def zones(c: dict) -> dict:
    """높이 구간마다 장을 둘 수 있는 빈 구간: 하부(base) · 키큰장(tall) · 상부(wall)."""
    L = float(c["length_mm"])
    ops, obs = c.get("openings") or [], c.get("obstacles") or []
    ceil = c.get("ceiling") or {}
    top = ceil["mm"] if ceil.get("ok") and ceil.get("mm") else rule("upper_base_mm") + rule("upper_h_max")
    sill = rule("base_window_sill_min")
    base = [(o["s0"], o["s1"]) for o in ops if o["type"] != "window" or o["y0"] < sill]
    base += [(o["s0"], o["s1"]) for o in obs if o["y0"] < BASE_H]
    tall = [(o["s0"], o["s1"]) for o in ops] + [(o["s0"], o["s1"]) for o in obs if o["y0"] < TALL_H]
    up = rule("upper_base_mm")
    wall = [(o["s0"], o["s1"]) for o in ops + obs if _hit(o["y0"], o["y1"], up, top)]
    return {"base": _free(L, base), "tall": _free(L, tall), "wall": _free(L, wall)}


def _inside(spans, a, b) -> bool:
    return any(s0 <= a + 0.5 and b <= s1 + 0.5 for s0, s1 in spans)


def _mod(key, tier, role, preset, kind, w, h, d, **kw) -> dict:
    return {"key": key, "tier": tier, "role": role, "preset": preset, "kind": kind, "s0": 0.0, "w": float(w), "h": float(h),
            "d": float(d), "var": False, "fill": False, **kw}


def _plan_side(c: dict, z: dict, a: float, b: float, side: str, ends: dict) -> dict:
    issues = []
    fw = rule("side_wall_filler_w")
    talls = [dict(t) for t in c.get("tall") or []]
    bs = c.get("base") or {}
    near, far = ("l", "r") if side == "l" else ("r", "l")
    # 키큰장 쪽 끝부터: [벽 틈막이판] 키큰장… [첫 작업대] 싱크 식기세척기 [손질 작업대] 조리기기 [나머지 수납] [벽 틈막이판]
    seq = []
    if ends[near] == "wall":
        seq.append(_mod(f"fl_base_{near}", "base", "filler", None, "filler", fw, talls[0]["h"] if talls else BASE_H, 20))
    dmax = max((t["d"] for t in talls), default=0)
    hosts_h = [t["h"] for t in talls if t["kind"] in ("fridge", "oven_tall")]
    hh = max(hosts_h) if hosts_h else None
    for t in talls:  # 키큰장 블록 앞면·윗면을 한 줄로: 가전 장이 아닌 키큰장(팬트리 등)은 가장 깊은 장 깊이, 가전 장 높이에 맞춘다
        host = t["kind"] in ("fridge", "oven_tall")
        h = t["h"] if host or hh is None else hh
        seq.append(_mod(t["key"], "base", "tall", t["preset"], t["kind"], t["w"], h, t["d"] if host else dmax, sku=t.get("sku"), fill=True,
                        recommended=bool(t.get("recommended")), align_d=not host and dmax > t["d"], align_h=not host and abs(h - t["h"]) > 0.5))
    core = [_mod(it["key"], "base", ROLE[it["kind"]], it["preset"], it["kind"], it["w"], it.get("h", BASE_H), it.get("d", 600),
                 sku=it.get("sku"), recommended=bool(it.get("recommended")))
            for it in (bs.get("sink"), bs.get("dishwasher")) if it]
    ck = bs.get("cooktop")
    cook = _mod(ck["key"], "base", "cooktop", ck["preset"], ck["kind"], ck["w"], ck.get("h", BASE_H), ck.get("d", 600),
                sku=ck.get("sku"), cutout_mm=ck.get("cutout_mm"), recommended=bool(ck.get("recommended"))) if ck else None
    tail_fill = ends[far] == "wall"
    fixed = sum(m["w"] for m in seq + core) + (cook["w"] if cook else 0) + (fw if tail_fill else 0)
    prep_min = rule("prep_min_w") if cook and core else 0
    rem = (b - a) - fixed - prep_min
    if rem < -0.5:
        return {"ok": False, "issues": [{"code": "no_room", "level": "no",
                                         "label": f"이 벽 빈 구간({round(b - a):,} mm)에 키큰장·싱크·조리기기·작업대를 다 놓으려면 {round(-rem):,} mm가 더 필요해요"}]}
    smin = rule("storage_min_w")
    # 키큰장 옆, 또는 코너에서 시작하는 줄(lead)은 첫 작업대를 먼저 둔다 (코너 바로 옆에 조리기기·싱크를 붙이지 않게)
    landing = min(rule("landing_w"), rem) if (talls or c.get("lead")) and rem >= smin else 0.0
    tail = rem - landing
    prep = prep_min
    if 0.5 < tail < smin:  # 짧은 나머지는 손질 작업대(없으면 첫 작업대)를 넓힌다
        if prep_min:
            prep, tail = prep + tail, 0.0
        elif landing:
            landing, tail = landing + tail, 0.0
    n = [0]

    def storage(G, role="storage"):
        out = []
        for w in split_width(G):
            n[0] += 1
            out.append(_mod(f"st{n[0]}", "base", role, "base_door" if role == "storage" else "base_drawer3", "base", w, BASE_H, 600,
                            var=True, doors=doors_for(w)))
        if G > 0.5 and not out:
            issues.append({"code": "dead_space", "level": "info", "label": f"{round(G)} mm는 수납장을 두기에 좁아 비워 둬요"})
        return out
    seq += storage(landing)
    seq += core
    if cook:
        seq += storage(prep, "prep") if core else []
        seq.append(cook)
    seq += storage(tail)
    if tail_fill:
        seq.append(_mod(f"fl_base_{far}", "base", "filler", None, "filler", fw, BASE_H, 20))
    if side == "r":
        seq.reverse()
    for i, m in enumerate(seq):  # 틈막이판은 옆 장 앞면까지 (앞선이 한 줄로)
        if m["role"] == "filler":
            nb = seq[i + 1] if i + 1 < len(seq) else seq[i - 1]
            m["d"] = nb["d"]
    x = a
    for m in seq:
        m["s0"] = round(x, 1)
        x += m["w"]
    for m in seq:  # 키큰장은 창·물건이 없는 곳에만
        if m["role"] == "tall" and not _inside(z["tall"], m["s0"], m["s0"] + m["w"]):
            return {"ok": False, "issues": [{"code": "tall_blocked", "level": "no",
                                             "label": "키큰장 자리 위에 창이나 물건이 있어 이쪽 끝에는 둘 수 없어요"}]}
    # 측면 마감: 옆 벽이 아닌 끝, 하부 줄 쪽으로 드러나는 키큰장 옆면
    if ends["l"] == "open" and seq[0]["role"] != "filler":
        seq[0]["end_l"] = True
    if ends["r"] == "open" and seq[-1]["role"] != "filler":
        seq[-1]["end_r"] = True
    for i, m in enumerate(seq):
        if m["role"] != "tall":
            continue
        if i + 1 < len(seq) and seq[i + 1]["role"] not in ("tall", "filler"):
            m["end_r"] = True
        if i > 0 and seq[i - 1]["role"] not in ("tall", "filler"):
            m["end_l"] = True
    return {"ok": True, "tall_side": side, "modules": seq + _uppers(c, z, seq, ends, issues), "issues": issues}


def _uppers(c: dict, z: dict, base: list[dict], ends: dict, issues: list) -> list[dict]:
    """하부 줄(키큰장 빼고) 위에 상부장. 조리기기 위는 후드장, 창 앞은 비운다. 천장을 알면 상부장을 천장 쪽으로 키운다."""
    low = [m for m in base if m["role"] not in ("tall", "filler")]
    if not low:
        return []
    x0, x1 = low[0]["s0"], low[-1]["s0"] + low[-1]["w"]
    ceil = c.get("ceiling") or {}
    ub = rule("upper_base_mm")
    if ceil.get("ok") and ceil.get("mm"):
        h = min(rule("upper_h_max"), ceil["mm"] - ub)
        if h < rule("storage_min_w"):
            issues.append({"code": "upper_low", "level": "info", "label": "천장이 낮아 상부장을 두지 않았어요"})
            return []
    else:
        h = UPPER_PRESET_H
    out, holes = [], []
    cook = next((m for m in base if m["role"] == "cooktop"), None)
    if cook:
        hs = cook["s0"] + (cook["w"] - HOOD_W) / 2
        if _inside(z["wall"], hs, hs + HOOD_W):
            out.append({**_mod("hood", "wall", "hood", "bay_hood", "hood_cab", HOOD_W, HOOD_H, 350), "s0": round(hs, 1), "base_mm": HOOD_BASE})
            holes.append((hs, hs + HOOD_W))
        else:
            issues.append({"code": "hood_window", "level": "check", "label": "조리기기 위가 창이라 후드장을 두지 않았어요. 후드 자리를 따로 정해 주세요"})
    segs = []
    for s0, s1 in z["wall"]:
        a, b = max(s0, x0), min(s1, x1)
        if b - a <= 0.5:
            continue
        x = a
        for h0, h1 in sorted(hh for hh in holes if hh[0] < b and hh[1] > a):
            if h0 - x > 0.5:
                segs.append((x, h0))
            x = max(x, h1)
        if b - x > 0.5:
            segs.append((x, b))
    n = 0
    for a, b in segs:
        x = a
        for w in split_width(b - a):
            n += 1
            out.append({**_mod(f"up{n}", "wall", "upper", "wall_door", "wall", w, h, 370, var=True, fill=True, doors=doors_for(w)),
                        "s0": round(x, 1), "base_mm": ub})
            x += w
    # 옆 벽에 닿는 상부장: 아래 줄처럼 벽 쪽 틈막이판을 둔다. 상부장은 벽에 걸리니 따로 세우지 않고 그 장의 틈막이 부재로 (외경에 포함)
    fw = rule("side_wall_filler_w")
    for side, edge in (("l", x0), ("r", x1)):
        m = next((m for m in out if m["role"] == "upper" and abs((m["s0"] if side == "l" else m["s0"] + m["w"]) - edge) < 0.5), None)
        wall_next = any(b["role"] == "filler" and abs((b["s0"] + b["w"] if side == "l" else b["s0"]) - edge) < 0.5 for b in base)
        if m and wall_next and ends[side] == "wall":
            m["w"] += fw
            m[f"filler_{side}"] = fw
            if side == "l":
                m["s0"] = round(m["s0"] - fw, 1)
    return sorted(out, key=lambda m: m["s0"])


def _rate(mods: list[dict], a: float, b: float) -> dict:
    """채움률: 벽 전체가 아니라 장을 두기로 한 구간(문·창 밖 가장 긴 빈 구간) 기준."""
    target = b - a
    cov = {"base": 0.0, "wall": 0.0}
    for m in mods:
        lo, hi = max(a, m["s0"]), min(b, m["s0"] + m["w"])
        if hi > lo:
            cov[m["tier"]] += hi - lo
    return {"target_mm": round(target, 1), "base": round(min(1.0, cov["base"] / target), 4) if target else 0.0,
            "wall": round(min(1.0, cov["wall"] / target), 4) if target else 0.0}


def fill_wall(c: dict) -> dict:
    z = zones(c)
    L = float(c["length_mm"])
    ceil = c.get("ceiling") or {}
    cstate = {"state": "ok" if ceil.get("ok") and ceil.get("mm") else "need_ceiling", "mm": ceil.get("mm")}
    empty = {"ok": False, "modules": [], "ceiling": cstate, "finishes": finishes([]), "fill_rate": None, "tall_side": None}
    if not z["base"]:
        return {**empty, "span": None, "ends": None, "issues": [{"code": "no_room", "level": "no", "label": "이 벽에는 장을 둘 빈 구간이 없어요"}]}
    a, b = max(z["base"], key=lambda s: (s[1] - s[0], -s[0]))
    # 끝: wall(옆 벽 → 틈막이판) · corner(옆 벽 장과 이어지는 코너 → 아무것도 안 붙임) · open(문·창 쪽 → 측면 마감판)
    # 코너 쪽은 옆 벽 장 깊이만큼 비워 둔 채(corner_mm, 부르는 쪽이 장애물로 넣는다) 그 자리에서 시작한다
    want, cm = c.get("ends") or {}, c.get("corner_mm") or {}
    ends = {"l": want.get("l", "wall") if a <= cm.get("l", 0) + 0.5 else "open",
            "r": want.get("r", "wall") if b >= L - cm.get("r", 0) - 0.5 else "open"}
    sides = [c["tall_side"]] if c.get("tall_side") in ("l", "r") else ["l", "r"]
    best, fails = None, []
    for side in sides:
        p = _plan_side(c, z, a, b, side, ends)
        if not p["ok"]:
            fails += p["issues"]
            continue
        rate = _rate(p["modules"], a, b)
        if best is None or rate["base"] > best["fill_rate"]["base"] + 1e-9:
            best = {**p, "fill_rate": rate}
    if best is None:
        return {**empty, "span": [a, b], "ends": ends, "issues": list({i["label"]: i for i in fails}.values())}
    issues = list(best["issues"])
    if cstate["state"] != "ok":
        issues.append({"code": "ceiling_unknown", "level": "check",
                       "label": "천장 높이를 확인하지 않아 가설계예요. 천장까지 마감은 높이를 확인한 뒤에 만들어요"})
    mods = best["modules"]
    for m in mods:
        m["counter"] = m["tier"] == "base" and m["role"] in COUNTER_ROLES
    return {"ok": True, "tall_side": best["tall_side"], "span": [a, b], "ends": ends, "modules": mods, "issues": issues,
            "ceiling": cstate, "finishes": finishes(mods), "fill_rate": best["fill_rate"]}
