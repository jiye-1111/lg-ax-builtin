"""조합 평가: 계산할 수 있는 지표로만 점수를 낸다 (docs/builtin-layout/RULES.md §평가).

가중치(동선 35 · 작업대 20 · 수납 20 · 구조 유지 15 · 디자인 10)는 data/rules/builtin_layout.json의 시작값이다.
계산할 수 없는 항목은 None으로 두고 합계에서 뺀다 (임의 점수를 만들지 않는다). 합계는 계산한 항목의 만점 기준 100점으로 환산한다.
순수 계산만 한다. 단위 mm.
"""
from __future__ import annotations

import math

from .assembly import RULES


def weights() -> dict:
    return {k: v["value"] for k, v in RULES["score_weights"].items()}


def _d(key: str) -> float:
    return RULES["design_defaults"][key]["value"]


def triangle(points: dict) -> dict | None:
    """작업 삼각형: 냉장고·싱크·조리기기 앞 자리(mm, 평면) 사이 세 변. 하나라도 없으면 None."""
    if any(points.get(k) is None for k in ("fridge", "sink", "cooktop")):
        return None
    legs = [math.dist(points[a], points[b]) for a, b in (("fridge", "sink"), ("sink", "cooktop"), ("cooktop", "fridge"))]
    return {"legs_mm": [round(x) for x in legs], "total_mm": round(sum(legs))}


def score(m: dict, maxima: dict) -> dict:
    """m: {points{fridge,sink,cooktop}, prep_mm, storage_l, fill_rate, front_ok, utilities_known, keep_ratio}
    maxima: 이 집 후보들 중 가장 큰 수납(storage_l). 수납은 같은 집 후보끼리 견준다."""
    w = weights()
    out, why = {}, {}
    tri = triangle(m.get("points") or {})
    if tri:
        ok = sum(1 for x in tri["legs_mm"] if _d("triangle_leg_min") <= x <= _d("triangle_leg_max")) / 3
        out["flow"] = round(w["flow"] * (0.8 * ok + 0.2 * (1 if tri["total_mm"] <= _d("triangle_total_max") else 0)), 1)
        why["flow"] = f"냉장고·싱크·조리기기 사이 {' · '.join(f'{x / 1000:.1f}' for x in tri['legs_mm'])} m (합 {tri['total_mm'] / 1000:.1f} m)"
    else:
        out["flow"], why["flow"] = None, "냉장고·싱크·조리기기 중 빠진 것이 있어 동선은 계산하지 않았어요"
    prep = m.get("prep_mm") or 0
    out["counter"] = round(w["counter"] * min(1.0, prep / _d("prep_target")), 1)
    why["counter"] = f"싱크·조리기기 밖 작업대 {prep / 1000:.2f} m"
    top = maxima.get("storage_l") or 0
    if top > 0:
        out["storage"] = round(w["storage"] * (m.get("storage_l") or 0) / top, 1)
        why["storage"] = f"수납장 부피 약 {round(m.get('storage_l') or 0):,} L (이 집 후보 중 가장 큰 것 기준)"
    else:
        out["storage"], why["storage"] = None, "수납장이 없어요"
    if m.get("utilities_known"):
        out["keep"] = round(w["keep"] * (m.get("keep_ratio") or 0), 1)
        why["keep"] = "확인된 설비 자리를 그대로 쓰는 정도"
    else:
        out["keep"], why["keep"] = None, "급배수·전기 위치를 확인하지 않아 구조 유지 점수는 계산하지 않았어요"
    fill = m.get("fill_rate") or 0
    out["design"] = round(w["design"] * (0.7 * fill + 0.3 * (1 if m.get("front_ok") else 0)), 1)
    why["design"] = f"벽면 채움률 {round(fill * 100)}%, 앞선 {'한 줄' if m.get('front_ok') else '어긋남'}"
    got = {k: v for k, v in out.items() if v is not None}
    full = sum(w[k] for k in got)
    total = round(100 * sum(got.values()) / full, 1) if full else None
    return {"parts": out, "why": why, "total": total, "computed": sorted(got), "triangle": tri}


def signature(c: dict) -> tuple:
    """후보 구조 서명: 레이아웃 · 쓰는 벽 · 벽마다 맡은 기능 · 키큰장 쪽 · 아일랜드 · 팬트리. 색만 다른 조합은 같은 서명이다."""
    walls = tuple(sorted((w["wall_id"], tuple(sorted(w["roles"])), w.get("tall_side") if "tall" in w["roles"] else None)
                         for w in c["walls"]))
    return (c["layout"], walls, bool(c.get("island")), bool(c.get("pantry")))


PICK = (("balanced", "균형형", lambda c: (c["score"]["total"] or 0,)),
        ("storage", "수납 중심형", lambda c: (c["score"]["parts"].get("storage") or 0, c["score"]["total"] or 0)),
        ("counter", "작업 공간 중심형", lambda c: (c["score"]["parts"].get("counter") or 0, c["score"]["total"] or 0)),
        ("open", "개방감 중심형", lambda c: (-c["modules"] - (10 if c.get("island") else 0), c["score"]["total"] or 0)))


def pick(cands: list[dict], n: int = 4) -> list[dict]:
    """서로 다른 기본 조합: 균형 · 수납 · 작업대 · 개방감(장 수가 적은 것) 순으로, 앞에서 고른 것과 구조가 같으면 다음 후보.
    막힌(설치 불가) 후보는 빼고, 유효 후보가 모자라면 있는 만큼만 돌려준다 (억지로 채우지 않는다)."""
    ok = [c for c in cands if not c.get("blocking")]
    seen, out = set(), []
    for kind, label, key in PICK:
        used = {c["layout"] for c in out}
        # 점수가 같으면(좌우만 바꾼 후보 등) 아직 안 고른 레이아웃을 먼저
        for c in sorted(ok, key=lambda c: (key(c), c["layout"] not in used, c["id"]), reverse=True):
            sig = signature(c)
            if sig not in seen:
                seen.add(sig)
                out.append({**c, "type": kind, "type_ko": label})
                break
        if len(out) >= n:
            break
    return out
