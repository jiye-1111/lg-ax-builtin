"""가전 기준 맞춤장: 이미 고른 가전의 공식 설치 조건으로 빈 칸(유효 내경)을 먼저 잡고, 그 바깥에 판재를 둔다.

규칙은 docs/specs/appliance-bay.md, 기준값은 data/catalog/install_rules.json의 schema 2 규칙 (모델별, LGE.COM 가이드).
순수 계산만 한다. 단위 mm. 장 좌표: x = 정면에서 봤을 때 오른쪽(+), 장 가운데 0 · z = 장 외경 앞면 0, 앞으로 +.

- 안쪽 치수는 cabinet.interior와 같은 식(외경 − 판재)이고, 기존 장이면 실측·도면·스캔 값을 그대로 쓴다 (덮어쓰지 않는다).
- 판재 두께는 안쪽 치수에서 이미 빠졌으니 판정에서 다시 빼지 않는다. 공식 안쪽 치수에 들어 있는 여유도 다시 더하지 않는다.
- 결과는 배치 검토용이다. 제작 치수나 최종 설치 승인이 아니다.
"""
from __future__ import annotations

import math

from .cabinet import _designed

SCHEMA = 2
OVERHANG = 20          # 하부장 문 앞면은 상판 앞 끝에서 이만큼 안 (apps/web/js/cabinet.js와 같다)
HANDLE_OUT = 30        # 옆 장 손잡이가 문 앞면에서 나오는 길이 (cabinet.js와 같다)
FRONT_TOL = 2          # 앞면이 이만큼 안으로 다르면 맞는 것으로 본다 (runs.LINE_TOL_MM와 같다)
GROUPS = (("size", "장 치수"), ("front", "전면 정렬"), ("door", "문·서랍 간섭"), ("install", "시공·설비"), ("route", "반입 동선"))
VERDICT_KO = {"fit": "적합", "conditional": "조건부", "no_fit": "불가", "unknown": "판정 불가"}
RANK = {"fit": 0, "conditional": 1, "unknown": 2, "no_fit": 3}
SOURCE_KO = {"designed": "설계값", "measured": "실측", "drawing": "도면", "scanned": "스캔"}
AXIS_KO = {"w": "폭", "h": "높이", "d": "깊이"}
SCOPE = "배치 검토용이에요. 제작 치수나 최종 설치 승인이 아니에요"


def is_bay_rule(rule: dict | None) -> bool:
    return bool(rule) and rule.get("schema") == SCHEMA


def propose_inner(rule: dict) -> dict:
    """새 장 설계에서 제안하는 안쪽 치수 (규칙의 propose)."""
    return {a: rule["inner"][a]["propose"] for a in "whd"}


def _v(x):
    if x is None:
        return None
    return int(x) if float(x).is_integer() else round(float(x), 1)


def inner_of(cfg: dict) -> dict:
    """축마다 (값, 출처). 새 장은 설계값, 기존 장은 실측 → 도면 → 스캔 순서. 없으면 None (0으로 채우지 않는다)."""
    if cfg.get("mode") != "existing":
        d = _designed(cfg)
        return {a: (d[a], "designed") for a in "whd"}
    out = {}
    for a in "whd":
        for key, src in (("measured_mm", "measured"), ("drawing_mm", "drawing"), ("scanned_mm", "scanned")):
            v = (cfg.get(key) or {}).get(a)
            if v is not None:
                out[a] = (v, src)
                break
        else:
            out[a] = (None, "measured")
    return out


def _side(p: dict, s: str) -> float:
    return p.get(f"side_{s}", 0) + p.get(f"filler_{s}", 0) + p.get(f"end_{s}", 0)


def _band(bands: list[dict], v: float) -> dict | None:
    for b in bands:  # 겹치는 끝값(at)을 먼저 본다
        if "at" in b and abs(v - b["at"]) < 0.5:
            return b
    for b in bands:
        if "at" in b:
            continue
        lo_ok = ("from" not in b or v >= b["from"]) and ("above" not in b or v > b["above"])
        hi_ok = ("to" not in b or v < b["to"]) and ("to_inc" not in b or v <= b["to_inc"])
        if lo_ok and hi_ok:
            return b
    return None


def _need_text(bands: list[dict]) -> tuple[float | None, str]:
    ok = [b for b in bands if b["verdict"] in ("fit", "conditional") and "at" not in b]
    lo = min((b.get("from", b.get("above")) for b in ok if b.get("from", b.get("above")) is not None), default=None)
    his = [b.get("to_inc", b.get("to")) for b in ok]
    hi = None if any(h is None for h in his) else max(his)
    if lo is None:
        return None, "-"
    return lo, (f"{_v(lo):,}~{_v(hi):,}" if hi is not None else f"{_v(lo):,} 이상")


def _it(code, group, label, verdict, *, need=None, need_text=None, have=None, source="guide", note="", action="", recheck="", ref=None, **more):
    return {"code": code, "group": group, "label": label, "verdict": verdict, "verdict_ko": VERDICT_KO[verdict],
            "need_mm": _v(need), "need_text": need_text if need_text is not None else (f"{_v(need):,}" if need is not None else "-"),
            "have_mm": _v(have), "source": source, "source_ko": SOURCE_KO.get(source, "공식 자료" if source == "guide" else source),
            "note": note, "action": action, "recheck": recheck, "ref": ref, **more}


# ---------- 자리 계산 ----------
def geometry(rule: dict, cfg: dict, offset_mm: float = 0) -> dict:
    """가전 칸과 가전 자리. 3D·평면·정면 그림이 모두 이 값으로 그린다 (화면에서 따로 계산하지 않는다).
    offset_mm: 장은 그대로 두고 가전만 옆으로 옮긴 거리 (+ 오른쪽). 왼쪽 여유가 늘고 오른쪽이 준다."""
    o, p = cfg["outer_mm"], cfg["parts"]
    prod = rule["product"]
    ow, oh, od = (prod["outline_mm"][a] for a in "whd")
    door_w = (prod.get("door_w_mm") or {}).get("v", ow)
    xl, xr = -o["w"] / 2 + _side(p, "l"), o["w"] / 2 - _side(p, "r")
    xc = (xl + xr) / 2 + offset_mm
    inner = {a: v for a, (v, _s) in inner_of(cfg).items()}
    src = {a: s for a, (_v0, s) in inner_of(cfg).items()}
    iw = inner["w"] if inner["w"] is not None else xr - xl
    idp = inner["d"] if inner["d"] is not None else _designed(cfg)["d"]
    if prod.get("align") == "door_line":  # 식기세척기: 옆 하부장 문 앞면 줄(상판 끝에서 20 mm 안)
        line = -OVERHANG
        room = idp - OVERHANG
        need = od
    else:                                 # 냉장고: 닫힌 도어 앞면 = 장 앞면. 공식 최소 깊이가 있어야 맞는다
        line = 0
        room = idp
        need = rule["inner"]["d"]["bands"][0]["to"] if rule["inner"]["d"]["bands"][0].get("verdict") == "no_fit" else od
    off = max(0, need - room)             # 깊이가 모자라면 그만큼 앞으로 나온다 (밀어 넣지 않는다)
    z_front = line + off                  # 가전 앞면 (장 앞면 기준)
    return {
        "inner_mm": {a: _v(v) for a, v in inner.items()}, "inner_src": src, "outer_mm": dict(o),
        "x_mm": _v(xc), "center_off_mm": _v(xc), "z_front_mm": _v(z_front), "front_off_mm": _v(off), "line_mm": line,
        "app_center_z_mm": _v(z_front - od / 2),  # 장 외경 앞면 기준 가전 가운데 (3D 상자 깊이 od)
        "gap_mm": {"l": _v((iw - door_w) / 2 + offset_mm), "r": _v((iw - door_w) / 2 - offset_mm)},
        "gap_body_mm": {"l": _v((iw - ow) / 2 + offset_mm), "r": _v((iw - ow) / 2 - offset_mm)},
        "offset_mm": _v(offset_mm),
        "rear_mm": _v(idp + z_front - od),        # 가전 뒷면(3D 상자)에서 장 안쪽 뒷면까지
        "top_gap_mm": None if inner["h"] is None else _v(inner["h"] - oh),
        "panels": panels(cfg),
        "door_w_mm": door_w, "outline_mm": {"w": ow, "h": oh, "d": od},
        "door_bottom_mm": None if "toe_type_mm" not in prod else _v(prod["toe_type_mm"]["v"] + (0 if inner["h"] is None else
                                                                  min(max(inner["h"] - oh, 0), prod["leg_max_mm"]["v"]))),
    }


def panels(cfg: dict) -> list[dict]:
    """판재별 치수와 자리 (가전 칸 바깥). 바닥판·뒤판은 부재 값이 있을 때만 (냉장고 밑에 공통 바닥판을 깔지 않는다)."""
    o, p, kind = cfg["outer_mm"], cfg["parts"], cfg["kind"]
    W, H, D = o["w"], o["h"], o["d"]
    out, x = [], -W / 2
    top = H - (p.get("upper_h", 0) if kind == "fridge" else p.get("counter", 0))
    for s, sign in (("l", 1), ("r", -1)):
        x = -W / 2 if s == "l" else W / 2
        for name, depth in ((f"filler_{s}", 20), (f"end_{s}", D), (f"side_{s}", D)):
            t = p.get(name, 0)
            if t <= 0:
                continue
            a, b = (x, x + t) if sign > 0 else (x - t, x)
            out.append({"name": name, "w": _v(t), "h": _v(top if name.startswith("side") else H), "d": _v(depth), "x0": _v(a), "x1": _v(b)})
            x = b if sign > 0 else a
    if kind == "fridge" and p.get("upper_h", 0) > 0:
        out.append({"name": "upper", "w": _v(W - _side(p, "l") - _side(p, "r")), "h": _v(p["upper_h"]), "d": _v(D), "y0": _v(top)})
    if kind == "dishwasher" and p.get("counter", 0) > 0:
        out.append({"name": "counter", "w": _v(W), "h": _v(p["counter"]), "d": _v(D), "y0": _v(top)})
    if p.get("back", 0) > 0:
        out.append({"name": "back", "w": _v(W - _side(p, "l") - _side(p, "r")), "h": _v(top), "d": _v(p["back"])})
    if kind == "dishwasher" and p.get("kick_across"):
        out.append({"name": "kick", "w": _v(W - p.get("side_l", 0) - p.get("side_r", 0)), "h": _v(p.get("toe_kick", 0)), "d": 18,
                    "recess": _v(p.get("toe_recess", 50))})
    return out


# ---------- 판정 ----------
def _size_items(rule: dict, cfg: dict) -> list[dict]:
    out = []
    for a, (have, src) in inner_of(cfg).items():
        spec = rule["inner"][a]
        lo, need_text = _need_text(spec["bands"])
        label = f"장 안쪽 {AXIS_KO[a]}"
        if have is None:
            out.append(_it(a, "size", label, "unknown", need=lo, need_text=need_text, source=src, basis=spec["datum"],
                           note=f"{AXIS_KO[a]} 값이 없어요 (0으로 채우지 않아요)", action=f"장 안쪽 {AXIS_KO[a]}를 줄자로 재서 넣어 주세요",
                           recheck="값을 넣으면 다시 판정해요", ref=spec["src"]))
            continue
        b = _band(spec["bands"], have)
        verdict = b["verdict"] if b else "unknown"
        note = (b or {}).get("note", "")
        if verdict == "fit" and not note:
            note = f"공식 기준 {need_text} 안이에요"
        act = ""
        if verdict == "no_fit" and lo is not None and have < lo:
            act = f"안쪽 {AXIS_KO[a]}를 {_v(lo - have):,} mm 이상 늘려야 해요"
            note = f"{note} ({_v(lo - have):,} mm 부족)".strip()
        elif verdict == "no_fit":
            act = f"안쪽 {AXIS_KO[a]}를 {need_text} 안으로 줄여야 해요"
        elif verdict == "conditional":
            act = {"boundary": "경계값이라 LG 설치 상담(1544-7777)에서 기준을 확인해요", "datum_conflict": "LG에 측면 4 mm의 기준면(도어/본체)을 확인해요",
                   "rear_handle": "후면 운반핸들을 떼고, 뒤 벽 돌출물을 확인해요 (720이면 이 조건이 없어요)", "leg": "다리를 올리고 제품 위 탑 플레이트를 떼요",
                   "protrude": "제품 앞이 나오는 것에 미리 동의를 받아요", "hose": "급·배수 호스 길과 눌림을 설치 기사와 확인해요"}.get((b or {}).get("code"), "현장에서 다시 확인해요")
        out.append(_it(a, "size", label, verdict, need=lo, need_text=need_text, have=have, source=src, basis=spec["datum"], note=note,
                       action=act, recheck="장 치수를 바꾸면 다시 판정해요" if verdict != "fit" else "", ref=spec["src"], band_code=(b or {}).get("code")))
    return out


def _offset_items(rule: dict, g: dict) -> list[dict]:
    """가전만 옆으로 옮겼을 때: 문 옆 여유를 좌우 따로 본다 (가운데면 안쪽 폭 판정이 이미 본다)."""
    if abs(g.get("offset_mm") or 0) < 0.5 or g["inner_mm"]["w"] is None or rule["category"] != "refrigerator":
        return []
    need = (rule["inner"]["w"]["propose"] - g["door_w_mm"]) / 2
    out = []
    for s, ko in (("l", "왼쪽"), ("r", "오른쪽")):
        have = g["gap_mm"][s]
        lab = f"{ko} 문 옆 여유 (가전을 옮김)"
        if have < need - 0.05:
            out.append(_it(f"gap_{s}", "size", lab, "no_fit", need=need, have=have, source="designed",
                           note=f"가전을 옮겨 {ko} 여유가 공식 {_v(need)} mm보다 {_v(need - have)} mm 모자라요",
                           action="가전을 장 가운데 쪽으로 되돌려요", recheck="가전을 옮기면 다시 판정해요"))
        else:
            out.append(_it(f"gap_{s}", "size", lab, "fit", need=need, have=have, source="designed", note=f"공식 {_v(need)} mm 이상이에요"))
    return out


def _front_items(rule: dict, cfg: dict, g: dict, ctx: dict, d_item: dict) -> list[dict]:
    off = g["front_off_mm"]
    src = g["inner_src"]["d"]
    if g["inner_mm"]["d"] is None:
        main = _it("front_line", "front", "가전 문 앞면 ↔ 장 앞면", "unknown", need=0, have=None, source=src,
                   note="장 깊이를 몰라 앞면이 맞는지 알 수 없어요", action="장 안쪽 깊이를 재서 넣어 주세요")
    elif off <= FRONT_TOL:
        main = _it("front_line", "front", "가전 문 앞면 ↔ 장 앞면", "fit", need=0, need_text="0 (±2)", have=off, source=src,
                   note="닫힌 도어 앞면이 장 앞면 줄에 맞아요" + (" (손잡이는 문 사이 홈이라 앞으로 나오지 않아요)"
                                                       if (rule["product"].get("handle_out_mm") or {}).get("v") == 0 else ""))
    else:
        main = _it("front_line", "front", "가전 문 앞면 ↔ 장 앞면", d_item["verdict"] if d_item["verdict"] != "fit" else "conditional",
                   need=0, need_text="0 (±2)", have=off, source=src,
                   note=f"깊이가 모자라 문이 장 앞면보다 {off:,} mm 튀어나와요. 무리하게 밀어 넣지 않았어요",
                   action=d_item["action"] or "장 깊이를 늘려요", recheck="깊이를 바꾸면 다시 판정해요")
    out = [main]
    for s, side_ko in (("l", "왼쪽"), ("r", "오른쪽")):
        nb = (ctx.get("neighbours") or {}).get(s)
        if not nb or nb.get("front_mm") is None:
            continue
        diff = _v(nb["front_mm"] - off)  # 옆 장 문 앞면 − 가전 문 앞면 (+ 옆 장이 더 나옴)
        lab = f"{side_ko} {nb.get('label') or '옆 장'} 문 앞면 ↔ 가전 문 앞면"
        if abs(diff) <= FRONT_TOL:
            out.append(_it(f"front_{s}", "front", lab, "fit", need=0, need_text="0 (±2)", have=diff, source="designed", note="앞면이 한 줄로 맞아요"))
        else:
            fixed = nb.get("mode") == "existing"
            mine = "tall" if rule["category"] == "refrigerator" else "base"
            cross = nb.get("band") not in (None, mine)
            out.append(_it(f"front_{s}", "front", lab, "conditional", need=0, need_text="0 (±2)", have=diff, source="measured" if fixed else "designed",
                           note=f"옆 장 문이 {abs(diff):,} mm {'앞으로 나와' if diff > 0 else '뒤로 들어가'} 있어요",
                           action="실측한 기존 장이라 크기를 바꾸지 않았어요. 가전 쪽 깊이를 맞출지 정해 주세요" if fixed
                           else "상판이 있는 하부장과 키큰 가전장은 앞면 줄이 원래 달라요. 하부장 깊이를 바꿀지 정해 주세요" if cross
                           else "'앞면 맞추기'를 누르면 옆 장 깊이를 맞춰 미리 보여 줘요", recheck="앞면을 맞추면 문 열림을 다시 봐요"))
    return out


def _fridge_doors(rule: dict, cfg: dict, g: dict, ctx: dict) -> list[dict]:
    dr = rule["product"]["door"]
    need = dr["side_clear_mm"]
    p = cfg["parts"]
    out = [_door_sweep(rule, g, ctx)]
    for lf in dr["leaves"]:
        s = lf["hinge"]
        side_ko = "왼쪽" if s == "l" else "오른쪽"
        to_edge = g["gap_mm"][s] + _side(p, s)    # 문 가장자리 → 장 바깥 가장자리
        hits = []
        wall = (ctx.get("walls") or {}).get(s)
        if wall is not None:
            hits.append((to_edge + wall, "벽", "wall"))
        nb = (ctx.get("neighbours") or {}).get(s)
        if nb:
            front = (nb.get("front_mm") or 0) - g["front_off_mm"]
            if front > 1:  # 옆 장 몸이 문 앞면보다 나와 있으면 그 가장자리에서 걸린다
                hits.append((to_edge, nb.get("label") or "옆 장", "panel"))
            for h in nb.get("handles_mm") or []:
                if front + h.get("out", HANDLE_OUT) > 1:
                    hits.append((to_edge + h["from_edge"], f"{nb.get('label') or '옆 장'} 손잡이", "handle"))
        lab = f"{side_ko} 문 110° 열림 (측면 {need} mm)"
        if not hits:
            out.append(_it(f"door_{s}", "door", lab, "fit", need=need, have=None, need_text=f"{need} 이상", source="guide",
                           note="공식 도면의 110° 열림 범위에 걸리는 것이 없어요", ref=dr["src"]))
            continue
        dist, what, kind = min(hits)
        if dist >= need:
            out.append(_it(f"door_{s}", "door", lab, "fit", need=need, have=dist, need_text=f"{need} 이상", source="designed",
                           note=f"가장 가까운 {what}까지 {dist:,} mm", ref=dr["src"]))
            continue
        more = _v(need - dist)
        act = {"wall": f"필러를 {more} mm 더 넓히거나 냉장고장을 벽에서 {more} mm 더 띄워요 (필러는 가전 칸 밖이라 안쪽 폭은 그대로예요)",
               "handle": f"옆 장과 {more} mm 띄우거나, 옆 장 손잡이를 푸시(손잡이 없음)로 바꿔요",
               "panel": f"옆 장 깊이를 줄여 앞면을 맞추거나 {more} mm 띄워요"}[kind]
        out.append(_it(f"door_{s}", "door", lab, "no_fit", need=need, have=dist, need_text=f"{need} 이상", source="designed",
                       note=f"문을 110°까지 열면 {what}에 걸려요 ({need} mm 필요, {dist:,} mm)", action=act,
                       recheck="자리·필러·손잡이를 바꾸면 다시 봐요", ref=dr["src"]))
    return out


def _door_sweep(rule: dict, g: dict, ctx: dict) -> dict:
    """냉장고 문 앞: 문짝이 쓸고 나가는 반경 안에 물건(아일랜드·가구)이 있으면 막힌다. 반경은 문 폭·두께로 계산한 값."""
    dr = rule["product"]["door"]
    reach = _v(round(max(math.hypot(lf["w"], dr["thick_mm"]) for lf in dr["leaves"])))
    basis = f"문 폭 {max(lf['w'] for lf in dr['leaves'])} mm·두께 {dr['thick_mm']} mm로 계산한 반경 (공식 값 아님)"
    obs = [ob for ob in ctx.get("front") or [] if ob.get("dist_mm") is not None]
    near = min(obs, key=lambda ob: ob["dist_mm"]) if obs else None
    if near is None or near["dist_mm"] - g["front_off_mm"] >= reach:
        return _it("door_front", "door", "문 앞 열림 공간", "fit", need=reach, need_text=f"{reach} 이상", have=near and _v(near["dist_mm"] - g["front_off_mm"]),
                   source="designed", need_basis=basis, note="문이 쓸고 나가는 범위 안에 물건이 없어요", ref=dr["src"])
    have = _v(near["dist_mm"] - g["front_off_mm"])
    return _it("door_front", "door", "문 앞 열림 공간", "no_fit", need=reach, need_text=f"{reach} 이상", have=have, source="designed", need_basis=basis,
               note=f"문을 열면 {near['label']}에 닿아요 ({reach} mm 필요, {have:,} mm)", action=f"{near['label']}을 {_v(reach - have)} mm 더 떨어뜨려요",
               recheck="물건을 옮기면 다시 봐요", ref=dr["src"])


def _dw_items(rule: dict, cfg: dict, g: dict, ctx: dict) -> list[dict]:
    p = cfg["parts"]
    prod = rule["product"]
    inner = inner_of(cfg)
    out = []
    # 문 앞 공간
    need = prod["door"]["front_clear_mm"]
    obs = [ob for ob in ctx.get("front") or [] if ob.get("dist_mm") is not None]
    near = min(obs, key=lambda ob: ob["dist_mm"]) if obs else None
    if near and near["dist_mm"] - g["front_off_mm"] < need:
        have = _v(near["dist_mm"] - g["front_off_mm"])
        out.append(_it("door_front", "door", "문 내림 공간 (앞)", "no_fit", need=need, have=have, need_text=f"{need} 이상", source="designed",
                       note=f"문을 내리면 {near['label']}에 걸려요", action=f"{near['label']}을 {_v(need - have)} mm 더 떨어뜨려요", ref="guide"))
    else:
        out.append(_it("door_front", "door", "문 내림 공간 (앞)", "fit", need=need, have=near and _v(near["dist_mm"]), need_text=f"{need} 이상",
                       source="designed", note="문 앞 590 mm 안에 걸리는 것이 없어요", ref="guide"))
    # 걸레받이 높이 (DU = 121~150, 다리를 올린 만큼 기준이 올라간다)
    toe_type, leg = prod["toe_type_mm"]["v"], prod["leg_max_mm"]["v"]
    kick, kick_src = (ctx.get("toe") or {}).get("h"), (ctx.get("toe") or {}).get("src", "designed")
    recess = (ctx.get("toe") or {}).get("recess")
    if kick is None and p.get("kick_across"):
        kick, recess = p.get("toe_kick"), p.get("toe_recess", 50)
    h = inner["h"][0]
    if kick is None:
        out.append(_it("toe_kick", "door", "걸레받이 높이 (문 아래)", "unknown", need=121, need_text="121~150", source=kick_src,
                       note="앞에 이어지는 걸레받이 높이를 몰라요", action="옆 하부장 걸레받이 높이를 재요", ref="guide"))
    elif kick <= 120:
        out.append(_it("toe_kick", "door", "걸레받이 높이 (문 아래)", "no_fit", need=121, need_text="121~150", have=kick, source=kick_src,
                       note=f"걸레받이 {_v(kick)} mm는 120 이하라 DU(일반 150 mm용)가 아닌 DE(낮은 걸레받이용) 모델 대상이에요",
                       action="걸레받이를 121~150 mm로 하거나 DE 모델을 골라요", ref="guide"))
    elif kick <= toe_type:
        out.append(_it("toe_kick", "door", "걸레받이 높이 (문 아래)", "fit", need=121, need_text="121~150", have=kick, source=kick_src,
                       note="이 모델이 맞는 걸레받이 높이예요", ref="page"))
    else:
        lift = kick - toe_type
        ok = lift <= leg and h is not None and h >= rule["inner"]["h"]["bands"][1]["from"] + lift
        out.append(_it("toe_kick", "door", "걸레받이 높이 (문 아래)", "conditional" if ok else "no_fit", need=121, need_text=f"121~{toe_type} (+다리 최대 {leg})",
                       have=kick, source=kick_src,
                       note=f"다리를 {_v(lift)} mm 올려야 문이 걸레받이에 안 닿아요" + ("" if ok else " (다리 한도나 상판 높이가 모자라요)"),
                       action="다리 높이 조정을 설치 기사와 정해요" if ok else "걸레받이를 150 mm 이하로 낮춰요", ref="guide"))
    # 걸레받이 깊이 그림 (그림을 읽은 값)
    ch = rule["toe_chart"]
    if kick is None or recess is None:
        out.append(_it("toe_depth", "door", "걸레받이 깊이·절단", "unknown", source=kick_src, note="걸레받이 깊이를 몰라요", action="걸레받이가 앞면에서 들어간 깊이를 재요", ref=ch["src"]))
    elif not (ch["depths"][0] <= recess <= ch["depths"][1]) or kick < ch["heights"][0]:
        out.append(_it("toe_depth", "door", "걸레받이 깊이·절단", "unknown", need=ch["depths"][0], need_text=f"{ch['depths'][0]}~{ch['depths'][1]}",
                       have=recess, source=kick_src, note=f"가이드 그림 범위(깊이 {ch['depths'][0]}~{ch['depths'][1]} mm) 밖이라 절단이 필요한지 근거가 없어요",
                       action="설치 기사에게 걸레받이 절단 여부를 물어요", ref=ch["src"]))
    else:
        cut = next((c for c in ch["cut"] if c["depth_from"] <= recess < c["depth_to"] and kick > c["above_h"]), None)
        col = next((c for c in ch["cut"] if c["depth_from"] <= recess < c["depth_to"]), None)
        edge = any(abs(recess - c[k]) < 0.5 for c in ch["cut"] for k in ("depth_from", "depth_to")) or bool(col and abs(kick - col["above_h"]) < 0.5)
        if cut:
            out.append(_it("toe_depth", "door", "걸레받이 깊이·절단", "conditional", need_text=f"높이 {cut['above_h']} 이하", have=kick, source=kick_src,
                           note=f"걸레받이 깊이 {_v(recess)} mm에 높이 {_v(kick)} mm면 걸레받이 절단이 필요해요 (가이드 그림)", action="걸레받이 절단을 설치 기사와 정해요", ref=ch["src"]))
        elif edge:
            out.append(_it("toe_depth", "door", "걸레받이 깊이·절단", "conditional", have=recess, source=kick_src,
                           note="가이드 그림의 칸 경계에 있는 값이에요. 그림을 읽은 값이라 경계에서는 확인이 필요해요", action="설치 기사에게 절단 여부를 물어요", ref=ch["src"]))
        else:
            out.append(_it("toe_depth", "door", "걸레받이 깊이·절단", "fit", have=recess, source=kick_src,
                           note="가이드 그림에서 절단 없이 설치되는 칸이에요 (그림을 읽은 값)", ref=ch["src"]))
    return out


def _install_items(rule: dict, cfg: dict, g: dict, ctx: dict) -> list[dict]:
    p = cfg["parts"]
    out = []
    if rule["category"] == "dishwasher":
        nb = ctx.get("neighbours") or {}
        miss = [ko for s, ko in (("l", "왼쪽"), ("r", "오른쪽")) if p.get(f"side_{s}", 0) <= 0 and not (nb.get(s) or {}).get("has_side")]
        if miss:
            out.append(_it("side_fix", "install", "좌우 나사 고정면", "no_fit", note=f"{'·'.join(miss)}에 나사로 고정할 면이 없어요 (가이드: 좌·우 고정이 될 때만 설치)",
                           action="측판을 두거나 옆 장을 붙여요", ref="guide"))
        else:
            out.append(_it("side_fix", "install", "좌우 나사 고정면", "fit", note="좌우에 측판이나 옆 장이 있어요", ref="guide"))
        d = inner_of(cfg)["d"][0]
        od = rule["product"]["outline_mm"]["d"]
        if d is None:
            out.append(_it("hose", "install", "뒤쪽 호스 공간", "unknown", note="깊이를 몰라 호스 공간을 볼 수 없어요", action="장 안쪽 깊이를 재요", ref="guide"))
        else:
            rear = _v(d - od)
            if p.get("back", 0) > 0:
                out.append(_it("hose", "install", "뒤쪽 호스 공간", "conditional", have=rear, source=g["inner_src"]["d"],
                               note=f"뒤판({_v(p['back'])} mm)이 급·배수 호스 자리를 막아요", action="식기세척기 자리 뒤판을 없애요", ref="guide"))
            elif d < 600 or abs(d - 600) < 0.5:
                out.append(_it("hose", "install", "뒤쪽 호스 공간", "conditional", need_text="깊이 600 초과", have=rear, source=g["inner_src"]["d"],
                               note=f"제품 뒤 여유가 {rear} mm라 급·배수 호스가 눌릴 수 있어요 (가이드: 567~600 주의)",
                               action="급수 밸브·배수구 위치를 보고 호스 길을 정해요", ref="guide"))
            else:
                out.append(_it("hose", "install", "뒤쪽 호스 공간", "fit", have=rear, source=g["inner_src"]["d"], note="깊이 600 초과 (가이드 표준)", ref="guide"))
        h = inner_of(cfg)["h"][0]
        if h is not None and h > 820:
            out.append(_it("top_plate", "install", "제품 탑 플레이트", "conditional", have=h, source=g["inner_src"]["h"],
                           note="상판 아래가 820보다 높아 제품 위 탑 플레이트를 떼고 다리를 올려요", action="설치 기사에게 알려요", ref="guide"))
    for s in rule.get("site", []):
        if s["group"] != "install":
            continue
        out.append(_it(s["code"], "install", s["label"], "conditional", note=s["detail"], action=s["action"],
                       recheck="현장에서 확인하면 이 항목만 다시 봐요", status=s["status"], ref="guide"))
    return out


def review(rule: dict, product, cfg: dict, ctx: dict | None = None) -> dict:
    """가전 기준 맞춤장 판정. ctx: {neighbours: {l|r: {kind,label,front_mm,handles_mm:[{from_edge,to_edge,out}],has_side,mode}},
    walls: {l|r: 장 바깥 가장자리에서 옆 벽까지 mm | None}, front: [{label, dist_mm, side?}], toe: {h, recess, src}, pair, moved_mm}."""
    ctx = ctx or {}
    g = geometry(rule, cfg, ctx.get("offset_mm") or 0)
    items = []
    mode_note = None
    if ctx.get("pair"):
        mode_note = rule["unsupported"].get("pair", "이 설치 방식은 지원하지 않아요")
    elif ctx.get("panel"):
        mode_note = rule["unsupported"].get("panel", "패널 부착형은 지원하지 않아요")
    if mode_note:
        items.append(_it("mode", "size", "설치 방식", "unknown", note=mode_note + ". 단독 설치 규칙을 다시 쓰지 않아요",
                         action="냉장고 하나만 단독으로 두거나, 조합 설치는 LG 상담으로 확인해요"))
    size = _size_items(rule, cfg) + _offset_items(rule, g)
    items += size
    d_item = next(i for i in size if i["code"] == "d")
    items += _front_items(rule, cfg, g, ctx, d_item)
    if rule["product"]["door"]["type"] == "side":
        items += _fridge_doors(rule, cfg, g, ctx)
    else:
        items += _dw_items(rule, cfg, g, ctx)
    items += _install_items(rule, cfg, g, ctx)
    for s in rule.get("site", []):
        if s["group"] == "route":
            items.append(_it(s["code"], "route", s["label"], "conditional", note=s["detail"], action=s["action"], status=s["status"], ref="guide"))
    groups = []
    for key, label in GROUPS:
        its = [i for i in items if i["group"] == key]
        if its:
            groups.append({"key": key, "label": label, "verdict": max((i["verdict"] for i in its), key=RANK.get), "items": its})
    core = [gr for gr in groups if gr["key"] != "route"]
    verdict = max((gr["verdict"] for gr in core), key=RANK.get, default="unknown")
    if verdict == "fit" and any(i["verdict"] != "fit" for i in items):
        verdict = "conditional"  # 치수가 맞아도 확인하지 않은 필수 조건이 있으면 '적합'으로 올리지 않는다
    if mode_note:
        verdict = "unknown"
    bad = [i for i in items if i["verdict"] == verdict]
    if verdict == "no_fit":
        summary = bad[0]["note"]
    elif verdict == "unknown":
        miss = [i for i in items if i["verdict"] == "unknown"]
        summary = mode_note or "근거가 모자라 판정할 수 없어요: " + ", ".join(i["label"] for i in miss)
    elif verdict == "conditional":
        acts = [i for i in items if i["verdict"] == "conditional"]
        summary = f"조치하면 들어가요. 남은 일 {len(acts)}개: " + ", ".join(i["label"] for i in acts[:3]) + (" …" if len(acts) > 3 else "")
    else:
        summary = "검사한 범위에서는 공식 기준 안이에요"
    moved = ctx.get("moved_mm")
    return {"schema": SCHEMA, "model": product.sku, "model_name": product.name, "rule_id": rule["id"], "rule_title": rule["title"],
            "mode": cfg.get("mode", "new"), "verdict": verdict, "verdict_ko": VERDICT_KO[verdict], "summary": summary, "scope": SCOPE,
            "groups": groups, "geometry": g, "propose_mm": None if (mode_note or cfg.get("mode") == "existing") else propose_inner(rule),
            "sources": rule["sources"], "moved_mm": moved, "checked_at": rule["checked_at"]}


def propose_outer(rule: dict, cfg: dict) -> dict:
    """새 장 설계: 제안 안쪽 치수 + 판재 = 외경 (필러·마감판도 칸 바깥이라 안쪽은 그대로)."""
    p = cfg["parts"]
    want = propose_inner(rule)
    top = p.get("upper_h", 0) if cfg["kind"] == "fridge" else p.get("counter", 0)
    return {"w": _v(want["w"] + _side(p, "l") + _side(p, "r")), "h": _v(want["h"] + top), "d": _v(want["d"] + p.get("back", 0))}


_STATUS = {"fit": "ok", "conditional": "check", "no_fit": "blocked", "unknown": "none"}


def as_check(rv: dict, product) -> dict:
    """장 판정(cab_check) 자리에 넣는 모양. 예전 판정 화면·세트 보고가 읽는 칸을 채우고, 전체 검토는 review에 둔다."""
    g = rv["geometry"]
    items = [i for gr in rv["groups"] for i in gr["items"]]
    axes = []
    for i in items:
        if i["code"] not in ("w", "h", "d"):
            continue
        short = None if i["have_mm"] is None else (_v(i["need_mm"] - i["have_mm"]) if i["need_mm"] is not None and i["have_mm"] < i["need_mm"] else 0)
        axes.append({"axis": i["code"], "label": AXIS_KO[i["code"]], "need_mm": i["need_mm"], "need_text": i["need_text"], "recommend_mm": (rv["propose_mm"] or {}).get(i["code"]),
                     "have_mm": i["have_mm"], "short_mm": short, "over_mm": 0, "source": i["source"], "source_ko": i["source_ko"],
                     "basis": i.get("basis", ""), "note": i["note"], "verdict": i["verdict"]})
    checks = [{"code": i["code"], "label": i["label"], "status": _STATUS[i["verdict"]], "detail": i["note"]}
              for i in items if i["code"] not in ("w", "h", "d")]
    off = g["front_off_mm"]
    out = {"sku": product.sku, "mode": rv["mode"], "inside_mm": {**g["inner_mm"], "source": g["inner_src"]["w"]},
           "outline": {a: {"product_mm": g["outline_mm"][a], "have_mm": g["inner_mm"][a],
                           "fits": None if g["inner_mm"][a] is None else g["inner_mm"][a] >= g["outline_mm"][a]} for a in "whd"},
           "front": None if g["inner_mm"]["d"] is None else {"offset_mm": off, "state": "flush" if off <= FRONT_TOL else "protrudes"},
           "verdict": rv["verdict"], "verdict_ko": rv["verdict_ko"], "rule_id": rv["rule_id"], "rule_title": rv["rule_title"],
           "axes": axes, "checks": checks, "source_url": rv["sources"]["guide"]["url"], "source_title": rv["rule_title"], "checked_at": rv["checked_at"],
           "scope": rv["scope"], "summary": rv["summary"], "review": rv}
    if g.get("door_bottom_mm") is not None:  # 3D 문 열림 근사용 (식기세척기 문 밑 높이)
        out["door_bottom_mm"] = g["door_bottom_mm"]
    return out
