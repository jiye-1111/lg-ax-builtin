"""빌트인 주방 설계 데이터: KitchenAssembly → WallRun → CabinetModule · ApplianceSlot · FinishComponent.

docs/builtin-layout/PLAN.md §데이터. 순수 계산만 한다 (LLM·DB 없음). 같은 입력이면 같은 결과.
- 설계의 기준은 이 데이터다. 3D 장(placement)은 기존 벽면 세트(scene_state.cab_runs)로 만들고, 연속 상판·걸레받이는 여기 값으로 그린다.
- 단위 mm. 정면도 좌표 s: 방 안에서 그 벽을 봤을 때 왼쪽 안쪽 모서리가 0 (runs.py와 같다).
- 설계 기본값은 data/rules/builtin_layout.json. 제조사 설치 기준은 여기 넣지 않는다 (data/catalog/install_rules.json).
"""
from __future__ import annotations

import json
import math
from pathlib import Path

RULES_PATH = Path(__file__).resolve().parents[3] / "data" / "rules" / "builtin_layout.json"
RULES: dict = json.loads(RULES_PATH.read_text(encoding="utf-8"))
SCHEMA_VERSION = 1

BASE_H = 910  # 하부장 외경 높이 (프리셋 몸체 800 + 다리 80 + 상판 30)
COUNTER_ROLES = ("storage", "prep", "sink", "dishwasher", "cooktop")
# 장 종류 → 모듈 역할 (벽면 세트의 장을 읽어 올 때)
ROLE_OF_KIND = {"sink": "sink", "dishwasher": "dishwasher", "cooktop_base": "cooktop", "fridge": "tall", "oven_tall": "tall",
                "tall": "tall", "pantry": "tall", "glass_tall": "tall", "base": "storage", "drawer": "storage", "corner": "storage",
                "wall": "upper", "glass_wall": "upper", "hood_cab": "hood", "filler": "filler", "end_panel": "end_panel"}
HOST_KINDS = ("fridge", "dishwasher", "cooktop_base", "oven_tall")


def rule(key: str) -> float:
    return RULES["design_defaults"][key]["value"]


def doors_for(w: float) -> int:
    """폭이 바뀌면 문짝 수도 다시 정한다 (한 짝 최대 폭을 넘으면 두 짝)."""
    return 1 if w <= rule("door_max_w") else 2


def split_width(G: float) -> list[float]:
    """수납 구간 G를 같은 폭 모듈로 나눈다 (최소·최대 제작 폭 안). 최소 폭보다 좁으면 []."""
    lo, hi = rule("storage_min_w"), rule("storage_max_w")
    if G < lo - 0.5:
        return []
    n = max(1, math.ceil(G / hi - 1e-9))
    while n > 1 and G / n < lo:
        n -= 1
    w = math.floor(G / n)
    ws = [float(w)] * n
    ws[-1] = round(G - w * (n - 1), 1)
    return ws


def module_params(role: str, w: float) -> dict:
    """가변 모듈의 부재: 폭에 맞춰 문짝 수를 다시 계산한다 (가전 장은 손대지 않는다)."""
    if role in ("storage", "upper"):
        return {"doors": doors_for(w)}
    return {}


def finishes(mods: list[dict], ctx: dict | None = None) -> dict:
    """연속 상판·걸레받이: 하부 줄에서 상판이 있는 장들이 빈틈 없이 이어진 구간마다 하나. 키큰장·빈 곳에서 끊는다.
    상판이 한 장 최대 길이를 넘으면 장 경계에서 이음부를 둔다(하나의 부재로 보지 않는다).
    조리기기 타공은 공식 치수가 있을 때만 확정, 싱크볼 타공은 늘 확인 필요."""
    base = sorted((m for m in mods if m["tier"] == "base" and m.get("counter")), key=lambda m: m["s0"])
    groups: list[list[dict]] = []
    for m in base:
        if groups and abs(m["s0"] - (groups[-1][-1]["s0"] + groups[-1][-1]["w"])) <= 0.5:
            groups[-1].append(m)
        else:
            groups.append([m])
    slab, thk, over = rule("counter_slab_max"), rule("counter_thk"), rule("counter_overhang")
    counters, plinths = [], []
    for i, g in enumerate(groups):
        s0, s1 = g[0]["s0"], g[-1]["s0"] + g[-1]["w"]
        joints, start = [], s0
        for m in g[1:]:
            if m["s0"] + m["w"] - start > slab + 0.5:
                joints.append(m["s0"])
                start = m["s0"]
        cuts = []
        for m in g:
            if m["role"] == "cooktop":
                cm = m.get("cutout_mm") or {}
                cuts.append({"for": m["key"], "kind": "cooktop", "w": cm.get("w"), "d": cm.get("d"),
                             "state": "ok" if cm.get("w") and cm.get("d") else "check"})
            elif m["role"] == "sink":
                cuts.append({"for": m["key"], "kind": "sink", "w": None, "d": None, "state": "check"})
        counters.append({"id": f"ct{i + 1}", "s0": s0, "s1": s1, "thk": thk, "overhang": over,
                         "depth": max(m["d"] for m in g) + over, "y0": BASE_H - thk, "joints": joints, "cutouts": cuts})
        cur = None  # 걸레받이: 식기세척기 앞은 제품 쪽 걸레받이라 구간을 나눈다
        for m in g:
            own = m["role"] == "dishwasher"
            if cur is None or own or cur["appliance"]:
                cur = {"id": f"pl{len(plinths) + 1}", "s0": m["s0"], "s1": m["s0"] + m["w"], "appliance": own,
                       "state": "check" if own else "ok"}
                plinths.append(cur)
            else:
                cur["s1"] = m["s0"] + m["w"]
    fillers = [{"key": m["key"], "tier": m["tier"], "s0": m["s0"], "w": m["w"]} for m in mods if m["role"] == "filler"]
    # 벽에 거는 상부장은 틈막이판을 그 장의 부재로 둔다 (filler_l/filler_r)
    fillers += [{"key": m["key"], "tier": m["tier"], "side": s, "w": m[f"filler_{s}"]} for m in mods for s in ("l", "r")
                if m["role"] != "filler" and m.get(f"filler_{s}")]
    ends = [{"key": m["key"], "side": s} for m in mods for s in ("l", "r") if m.get(f"end_{s}")]
    tops = [{"key": m["key"]} for m in mods if m.get("fill")]
    return {"countertops": counters, "plinths": plinths, "fillers": fillers, "end_panels": ends, "ceiling_fills": tops}


def wall_run(run_id: str, wall_id: str, plan: dict, keys: dict | None = None) -> dict:
    """자동 채움 결과(또는 벽면 세트를 읽은 모듈 목록) → WallRun. keys: 모듈 key → 장 placement id."""
    keys = keys or {}
    mods = plan["modules"]
    cabinets, slots = [], []
    for m in mods:
        pid = keys.get(m["key"])
        cabinets.append({"module_id": m["key"], "placement_id": pid, "type": m["role"], "kind": m["kind"], "preset": m.get("preset"),
                         "tier": m["tier"], "s0": m["s0"], "w": m["w"], "h": m["h"], "d": m["d"], "variable": bool(m.get("var")),
                         "min_w": rule("storage_min_w") if m.get("var") else m["w"], "max_w": rule("storage_max_w") if m.get("var") else m["w"],
                         "doors": m.get("doors"), "locked": bool(m.get("locked")), "fill": bool(m.get("fill"))})
        if m["kind"] in HOST_KINDS:
            slots.append({"slot_id": f"slot_{m['key']}", "module_id": m["key"], "placement_id": pid, "appliance": m["kind"],
                          "sku": m.get("sku"), "recommended": bool(m.get("recommended")),
                          "required_space_mm": {"w": m["w"], "h": m["h"], "d": m["d"]},
                          "status": m.get("status", "check")})
    return {"run_id": run_id, "wall_id": wall_id, "tall_side": plan.get("tall_side"), "span_mm": plan.get("span"),
            "ends": plan.get("ends"), "ceiling": plan.get("ceiling"), "fill_rate": plan.get("fill_rate"),
            "cabinets": cabinets, "slots": slots, "finishes": plan.get("finishes") or finishes(mods), "issues": plan.get("issues", [])}


def new_assembly(assembly_id: str) -> dict:
    return {"schema_version": SCHEMA_VERSION, "assembly_id": assembly_id, "layout": "straight", "style": None,
            "runs": [], "locks": [], "status": "draft"}


def migrate(data: dict | None) -> dict | None:
    """저장된 KitchenAssembly를 지금 스키마로. 예전 저장본(없음)은 None 그대로 (기존 세트는 손대지 않는다)."""
    if not data:
        return None
    v = data.get("schema_version", 0)
    if v > SCHEMA_VERSION:
        raise ValueError(f"더 새 버전의 빌트인 설계 데이터예요 (v{v})")
    out = dict(data)
    out.setdefault("layout", "straight")
    out.setdefault("runs", [])
    out.setdefault("locks", [])
    out.setdefault("status", "draft")
    out["schema_version"] = SCHEMA_VERSION
    return out
