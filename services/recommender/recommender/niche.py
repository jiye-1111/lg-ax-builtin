"""냉장고 자리: 벽에 놓인 냉장고와 사람이 놓은 옆 장·위 수납장·벽 사이를 공식 설치 조건으로 본다.

맞춤장 안 냉장고는 bay.py가 보고, 여기서는 장 없이 벽에 둔 냉장고 둘레(옆 팬트리·유리장, 냉장고 위 수납장)를 본다.
- 기준값은 install_rules.json schema 2 규칙(모델별)만 쓴다. 규칙이 없으면 거리는 보여 주되 판정은 '확인 필요'.
- 냉장고 크기를 줄이거나 이격을 0으로 두지 않는다. 장 앞면이 나란한 것과 설치 가능한 것은 따로 본다.
순수 계산만 한다. 단위 mm. 정면도 좌표 s는 runs.py와 같다 (방 안에서 벽을 봤을 때 왼쪽 0).
"""
from __future__ import annotations

import math

from .bay import RANK, VERDICT_KO, is_bay_rule

DEFAULT_H = 400          # 천장 높이를 모를 때 냉장고 위 수납장 시작 높이 (천장을 확인하면 다시 맞춘다)
MIN_STORE_H = 250        # 이보다 낮으면 문 달린 수납장으로 쓰기 어렵다 (마감판만 가능)
MAX_STORE_H = 900        # 이보다 높게 남으면 몸체는 900으로 두고 위는 천장 마감판
PROVISIONAL_TOP = 50     # 공식 상부 이격이 없는 모델: 임시로 띄우는 값 (판정은 확인 필요)
WALL_GAP_MM = 5          # runs.WALL_GAP_MM과 같다


def _rule(rule: dict | None) -> dict | None:
    return rule if is_bay_rule(rule) and rule.get("category") == "refrigerator" else None


def top_need(rule: dict | None) -> float | None:
    """도어 위 최소 여유 = 공식 안쪽 높이 − 제품 높이 (G646GBB341: 1,869 − 1,860 = 9)."""
    r = _rule(rule)
    if r is None:
        return None
    return r["inner"]["h"]["propose"] - r["product"]["outline_mm"]["h"]


def side_need(rule: dict | None) -> float | None:
    """본체 옆 최소 여유 = (공식 안쪽 폭 − 본체 폭) / 2 (G646GBB341: (919 − 914) / 2 = 2.5)."""
    r = _rule(rule)
    if r is None:
        return None
    return (r["inner"]["w"]["propose"] - r["product"]["outline_mm"]["w"]) / 2


def _j(word: str, pair: str) -> str:
    """받침에 맞는 조사: _j('팬트리', '과와') → '팬트리와', _j('수납장', '을를') → '수납장을'."""
    c = word.rstrip()[-1:] if word else ""
    has = c in "013678" if c.isdigit() else "가" <= c <= "힣" and (ord(c) - 0xAC00) % 28 > 0
    return word + (pair[0] if has else pair[1])


def _v(x):
    if x is None:
        return None
    return int(x) if float(x).is_integer() else round(float(x), 1)


def _it(code, label, verdict, *, need=None, have=None, note="", action=""):
    return {"code": code, "label": label, "verdict": verdict, "verdict_ko": VERDICT_KO[verdict],
            "need_mm": _v(need), "have_mm": _v(have), "note": note, "action": action}


def check(rule: dict | None, fridge: dict, left: dict | None, right: dict | None, above: dict | None) -> dict:
    """fridge: {s0, s1, w, h, front_mm}. left/right: {gap_mm(본체 옆면에서), kind: cab|wall, label, front_diff(+면 옆이 문보다 앞)} | None.
    above: {gap_mm(냉장고 위에서 그 장 밑면까지), label} | None."""
    r = _rule(rule)
    items = []
    sn = side_need(r)
    for s, side, ko in (("l", left, "왼쪽"), ("r", right, "오른쪽")):
        if side is None:
            continue
        have = side["gap_mm"]
        lab = f"{ko} {_j(side['label'], '과와')} 옆 여유"
        if sn is None:
            items.append(_it(f"side_{s}", lab, "unknown", have=have, note="이 모델은 공식 옆 여유 값을 확인하지 못했어요 · 확인 필요",
                             action="설치 설명서의 옆 여유를 확인해요"))
        elif have < sn - 0.05:
            items.append(_it(f"side_{s}", lab, "no_fit", need=sn, have=have, note=f"공식 {_v(sn)} mm보다 {_v(sn - have)} mm 모자라요",
                             action=f"냉장고나 {_j(side['label'], '을를')} {_v(math.ceil((sn - have) * 2) / 2)} mm 띄워요"))
        else:
            items.append(_it(f"side_{s}", lab, "fit", need=sn, have=have, note=f"공식 {_v(sn)} mm 이상이에요"))
    tn = top_need(r)
    if above is None:
        items.append(_it("top", "냉장고 위 여유", "fit", note="위에 놓은 장이 없어요"))
    elif tn is None:
        items.append(_it("top", f"냉장고 위 여유 ({above['label']})", "unknown", have=above["gap_mm"],
                         note="이 모델은 공식 상부 여유·환기 값을 확인하지 못했어요. 위 수납장·마감판을 설치 가능으로 보지 않아요 · 확인 필요",
                         action="설치 설명서의 상부 여유를 확인해요"))
    elif above["gap_mm"] < tn - 0.05:
        items.append(_it("top", f"냉장고 위 여유 ({above['label']})", "no_fit", need=tn, have=above["gap_mm"],
                         note=f"공식 {_v(tn)} mm보다 {_v(tn - above['gap_mm'])} mm 모자라요", action=f"{_j(above['label'], '을를')} 올리거나 낮춰요"))
    else:
        items.append(_it("top", f"냉장고 위 여유 ({above['label']})", "fit", need=tn, have=above["gap_mm"], note=f"공식 {_v(tn)} mm 이상이에요"))
    items += _doors(r, fridge, left, right)
    verdict = max((i["verdict"] for i in items), key=RANK.get, default="unknown")
    if verdict == "fit" and r is None:
        verdict = "unknown"
    bad = [i for i in items if i["verdict"] == verdict]
    summary = {"fit": "검사한 범위에서는 공식 기준 안이에요", "no_fit": bad[0]["note"] if bad else "",
               "unknown": "공식 값이 없어 판정할 수 없어요 · 확인 필요", "conditional": "조치하면 들어가요"}[verdict]
    return {"verdict": verdict, "verdict_ko": VERDICT_KO[verdict], "summary": summary, "items": items,
            "rule_id": r["id"] if r else None, "source_url": r["source_url"] if r else None}


def _doors(r: dict | None, fridge: dict, left: dict | None, right: dict | None) -> list[dict]:
    """문을 공식 각도(G646: 110°)까지 열 때 옆에 걸리는 것: 벽, 또는 냉장고 문보다 앞으로 나온 옆 장."""
    if r is None:
        return [_it("door", "문 열림", "unknown", note="이 모델은 공식 문 열림 여유를 확인하지 못했어요 · 확인 필요")]
    dr = r["product"]["door"]
    need = dr["side_clear_mm"]
    ow, door_w = r["product"]["outline_mm"]["w"], r["product"]["door_w_mm"]["v"]
    out = []
    for s in sorted({lf["hinge"] for lf in dr["leaves"]}):
        side, ko = (left, "왼쪽") if s == "l" else (right, "오른쪽")
        lab = f"{ko} 문 {dr['open_deg']}° 열림"
        hit = side is not None and (side["kind"] == "wall" or (side.get("front_diff") is not None and side["front_diff"] > 1))
        if not hit:
            out.append(_it(f"door_{s}", lab, "fit", need=need, note="열리는 범위에 걸리는 것이 없어요"))
            continue
        dist = side["gap_mm"] + (ow - door_w) / 2
        if dist >= need:
            out.append(_it(f"door_{s}", lab, "fit", need=need, have=dist, note=f"{side['label']}까지 {_v(dist)} mm"))
        else:
            out.append(_it(f"door_{s}", lab, "no_fit", need=need, have=dist, note=f"문을 열면 {side['label']}에 걸려요 ({need} mm 필요)",
                           action=f"{_j(side['label'], '과와')} {_v(need - dist)} mm 더 띄우거나 옆 장 앞면을 냉장고 문보다 뒤로 둬요"))
    return out


def over_slot(rule: dict | None, fridge: dict, ceiling_mm: float | None) -> dict:
    """'냉장고 위 수납장 추가'가 처음 보여 줄 자리. 냉장고 가운데 위, 공식 상부 여유만큼 띄운다.
    돌려줌: {ok, s_mm, w_mm, base_mm, h_mm, d_mm, check(공식 값 없음), reason}."""
    r = _rule(rule)
    tn = top_need(r)
    base = fridge["h"] + (tn if tn is not None else PROVISIONAL_TOP)
    w = r["inner"]["w"]["propose"] if r else math.ceil(fridge["w"] / 10) * 10
    s = fridge["s0"] + fridge["w"] / 2 - w / 2
    d = max(300, min(750, round(fridge["front_mm"] - WALL_GAP_MM)))
    out = {"s_mm": _v(round(s, 1)), "w_mm": _v(w), "base_mm": _v(base), "d_mm": d, "check": tn is None, "ok": True, "reason": ""}
    if ceiling_mm is None:
        out["h_mm"] = DEFAULT_H
        return out
    room = ceiling_mm - base
    if room < MIN_STORE_H:
        out.update(ok=False, h_mm=None, reason=f"냉장고 위 공간이 {_v(max(0, room))} mm라 문 달린 수납장을 넣을 수 없어요. 마감판만 둘 수 있어요"
                   + ("" if tn is not None else " (상부 환기 기준을 확인하기 전에는 마감판도 설치 가능으로 보지 않아요)"))
        return out
    out["h_mm"] = _v(min(MAX_STORE_H, room))
    return out
