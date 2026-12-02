"""인테리어 레퍼런스 분석 결과(구조화 JSON) 검증 · 우리 집 구조에 맞게 바꾸기 (docs/builtin-layout/PLAN.md Phase 5).

- 분석 결과는 이 스키마(ReferenceAnalysis)를 통과한 것만 설계 엔진에 넘긴다. 모르는 값은 null/unknown, 사진 속 치수·모델명은 받지 않는다.
- 레퍼런스를 복제하지 않는다. 이 집에서 실제로 되는 후보(규칙 엔진이 만든 것) 중에서 레퍼런스 특징과 가장 맞는 것을 고르고,
  반영한 것 · 바꾼 것 · 뺀 것과 그 까닭을 나눠 돌려준다. 좌표·치수는 늘 규칙 엔진이 정한다.
- 순수 계산만 한다 (LLM 호출 없음).
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

SCHEMA_VERSION = 1
REF_DIR = Path(__file__).resolve().parents[3] / "data" / "references"
LAYOUT_KO = {"straight": "일자형", "l": "ㄱ자형", "u": "ㄷ자형", "galley": "11자형", "island": "아일랜드형", "peninsula": "반도형"}
Tri = Optional[bool]  # 모르면 None
Layout = Literal["straight", "l", "u", "galley", "island", "peninsula"]
Kind = Literal["wood", "matte", "gloss", "mirror", "glass", "stone", "unknown"]


def _hex(v):
    if v is None:
        return v
    if not (isinstance(v, str) and len(v) == 7 and v[0] == "#" and all(c in "0123456789abcdefABCDEF" for c in v[1:])):
        raise ValueError("색은 #rrggbb")
    return v.lower()


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LayoutPref(_M):
    primary: Literal["straight", "l", "u", "galley", "island", "peninsula", "unknown"] = "unknown"
    alternatives: list[Layout] = Field(default_factory=list, max_length=5)  # 사진만으로 하나로 정할 수 없을 때 함께 두는 가설
    confidence: float = Field(0.0, ge=0, le=1)


class WallFill(_M):
    to_ceiling: Tri = None             # 천장까지 이어진 가구 면
    continuous_front: Tri = None       # 가구 전면이 한 면처럼 이어짐
    appliances_integrated: Tri = None  # 가전이 장 안에 들어가 가구와 한 면


class TallUnits(_M):
    block: Tri = None                  # 냉장고·오븐을 모은 키큰장 블록
    contents: list[Literal["fridge", "kimchi", "oven", "microwave", "pantry", "storage"]] = Field(default_factory=list, max_length=8)
    position: Literal["run_end", "side_wall", "unknown"] = "unknown"


class CabinetRules(_M):
    upper: Literal["to_ceiling", "standard", "none", "open_shelf", "unknown"] = "unknown"
    lower: Literal["drawers", "doors", "mixed", "unknown"] = "unknown"
    door_style: Literal["flat", "shaker", "glass", "mixed", "unknown"] = "unknown"
    handle: Literal["handleless", "bar", "knob", "unknown"] = "unknown"


class Zones(_M):
    sink_at_window: Tri = None
    cooktop_own_wall: Tri = None
    island_role: Literal["prep", "storage", "sink", "cooktop", "dining", "none", "unknown"] = "unknown"


class Counter(_M):
    continuous: Tri = None
    corner_joined: Tri = None


class Materials(_M):
    """색은 #rrggbb. 실제 마감 id는 이 집 마감 목록에서 가장 가까운 것으로 고른다 (지어낸 재질 id는 받지 않는다)."""
    upper: Optional[str] = None
    lower: Optional[str] = None
    tall: Optional[str] = None
    counter: Optional[str] = None
    backsplash: Optional[str] = None
    floor: Optional[str] = None
    upper_kind: Kind = "unknown"
    lower_kind: Kind = "unknown"
    tall_kind: Kind = "unknown"
    counter_kind: Literal["stone", "wood", "steel", "unknown"] = "unknown"

    @field_validator("upper", "lower", "tall", "counter", "backsplash", "floor")
    @classmethod
    def _v(cls, v):
        return _hex(v)


class Finish(_M):
    matte: Tri = None
    indirect_light: Tri = None
    notes: list[str] = Field(default_factory=list, max_length=6)


class ReferenceAnalysis(_M):
    schema_version: Literal[1] = 1
    referenceId: str = Field(max_length=40)
    title: str = Field(max_length=60)
    analyzed_by: dict = Field(default_factory=dict)     # {source, model?, prompt_version?, photo_checked}
    layoutPreferences: LayoutPref = Field(default_factory=LayoutPref)
    wallFill: WallFill = Field(default_factory=WallFill)
    tallUnitPreferences: TallUnits = Field(default_factory=TallUnits)
    cabinetRules: CabinetRules = Field(default_factory=CabinetRules)
    appliancePreferences: list[Literal["fridge", "kimchi", "oven", "microwave", "dishwasher", "cooktop", "hood", "sink"]] = Field(default_factory=list, max_length=10)
    functionalZonePreferences: Zones = Field(default_factory=Zones)
    counter: Counter = Field(default_factory=Counter)
    materialPreferences: Materials = Field(default_factory=Materials)
    colorPalette: list[str] = Field(default_factory=list, max_length=8)
    finishPreferences: Finish = Field(default_factory=Finish)
    adaptationRules: list[str] = Field(default_factory=list, max_length=10)
    confidence: float = Field(0.0, ge=0, le=1)
    unknownFields: list[str] = Field(default_factory=list, max_length=40)

    @field_validator("colorPalette")
    @classmethod
    def _p(cls, v):
        return [_hex(x) for x in v]


def validate(data: dict) -> ReferenceAnalysis:
    """스키마 검증. 맞지 않으면 ValueError (설계 엔진에 넘기지 않는다)."""
    return ReferenceAnalysis.model_validate(data)


def builtin() -> list[ReferenceAnalysis]:
    """기본 제공 레퍼런스: data/references/ref_*.json (미리 분석해 둔 것). 스키마를 통과한 것만."""
    return [validate(json.loads(f.read_text(encoding="utf-8"))) for f in sorted(REF_DIR.glob("ref_*.json"))]


def _rgb(h: str) -> tuple[int, int, int]:
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


def nearest_finish(hex_: str | None, options: list[dict], kind: str | None = None) -> dict | None:
    """가장 가까운 마감 (색 거리. 같은 재질 종류가 있으면 그중에서). options: [{id, label, hex, kind}]."""
    if not hex_ or not options:
        return None
    pool = [o for o in options if kind and kind != "unknown" and o.get("kind") == kind] or options
    r = _rgb(hex_)

    def far(o):  # RGB 거리 + 채도 차이 (회색을 녹색·베이지로 잘못 고르지 않게)
        q = _rgb(o["hex"])
        return math.dist(r, q) + 2 * abs((max(r) - min(r)) - (max(q) - min(q)))
    return min(pool, key=lambda o: (far(o) if o.get("hex") else 1e9, o["id"]))


def finishes_for(ref: ReferenceAnalysis, palette: dict) -> dict:
    """레퍼런스 색·재질 → 이 집 마감 목록 id. 하부장 색은 도어(front), 상판은 top. 모르면 넣지 않는다."""
    m, out = ref.materialPreferences, {}
    kind = lambda k: {"mirror": "gloss", "glass": "gloss"}.get(k, k)  # noqa: E731 (거울·유리 도어 마감은 없다)
    front = nearest_finish(m.lower or m.tall or m.upper, palette.get("panel", []), kind(m.lower_kind if m.lower else m.tall_kind if m.tall else m.upper_kind))
    if front:
        out["front"] = front
        out["body"] = front
    top = nearest_finish(m.counter, palette.get("top", []), m.counter_kind)
    if top:
        out["top"] = top
    return out


def match(ref: ReferenceAnalysis, cands: list[dict]) -> tuple[dict | None, float]:
    """이 집에서 되는 후보 중 레퍼런스 구조와 가장 맞는 것 (같으면 총점이 높은 것). 돌려줌: (후보, 맞춤 정도 0~1)."""
    if not cands:
        return None, 0.0
    lp = ref.layoutPreferences
    want_island = lp.primary == "island" or ref.functionalZonePreferences.island_role not in ("none", "unknown")
    want_pantry = "pantry" in ref.tallUnitPreferences.contents

    def fit(c):
        s = 0.0
        if c["layout"] == lp.primary:
            s += 0.5
        elif c["layout"] in lp.alternatives:
            s += 0.3
        if want_island and c.get("island"):
            s += 0.2
        if want_pantry == bool(c["spec"].get("pantry")):
            s += 0.1
        if ref.tallUnitPreferences.block and any("tall" in w["roles"] for w in c["spec"]["walls"]):
            s += 0.1
        if c["spec"].get("dropped"):
            s -= 0.2
        return s
    best = max(cands, key=lambda c: (fit(c), c["score"]["total"] or 0, c["id"]))
    return best, round(max(0.0, min(1.0, fit(best))), 2)


def explain(ref: ReferenceAnalysis, chosen: dict, home: dict) -> dict:
    """반영한 것 · 바꾼 것 · 뺀 것과 그 까닭.
    home: {excluded: [{layout, why}], windows: bool, ceiling_ok: bool, oven: bool, finish: {front|top: {id, label}}}"""
    applied, changed, excluded = [], [], []
    lp = ref.layoutPreferences
    lay = chosen["layout"]
    why_ex = {x["layout"]: x["why"] for x in home.get("excluded", [])}
    if lp.primary != "unknown":
        if lay == lp.primary:
            applied.append(f"레이아웃: {LAYOUT_KO[lay]}")
        else:
            changed.append(f"레이아웃: 레퍼런스 {LAYOUT_KO[lp.primary]} → 이 집 {LAYOUT_KO[lay]} "
                           f"({why_ex.get(lp.primary) or '이 집 벽 구조로는 그 레이아웃이 안 돼요'})")
    if lp.primary == "island" or ref.functionalZonePreferences.island_role not in ("none", "unknown"):
        if chosen.get("island"):
            applied.append("아일랜드")
            role = ref.functionalZonePreferences.island_role
            if role in ("cooktop", "sink"):
                changed.append(f"아일랜드의 {'조리기기' if role == 'cooktop' else '싱크'}: 지금 아일랜드는 수납형이라 "
                               f"{'조리기기' if role == 'cooktop' else '싱크'}는 벽 쪽 줄에 뒀어요")
        else:
            excluded.append(f"아일랜드: {why_ex.get('island') or '이 집에서는 아일랜드를 둘 통로가 모자라요'}")
    t = ref.tallUnitPreferences
    if t.block:
        applied.append("냉장고 중심 키큰장 블록 (줄 끝)")
    if "pantry" in t.contents:
        if chosen["spec"].get("pantry"):
            applied.append("냉장고 옆 팬트리")
        else:
            excluded.append("냉장고 옆 팬트리: 이 집 벽 길이로는 작업대가 모자라져 뺐어요")
    if "oven" in t.contents or "microwave" in t.contents:
        if home.get("oven"):
            applied.append("오븐장 (키큰장 블록)")
        elif home.get("oven_dropped"):
            excluded.append("오븐장: 이 집 벽 길이로는 냉장고 옆에 같이 둘 자리가 없어 뺐어요")
        else:
            excluded.append("오븐장: 카탈로그에 빌트인 오븐 장 기준이 있는 모델이 없어 넣지 않았어요")
    if ref.wallFill.to_ceiling:
        applied.append("천장까지 이어지는 상부장·키큰장" + ("" if home.get("ceiling_ok") else " (천장 높이 확인 전이라 가설계)"))
    if ref.wallFill.continuous_front or ref.counter.continuous:
        applied.append("연속된 가구 전면 · 연속 상판 · 걸레받이")
    if ref.counter.corner_joined and lay in ("l", "u"):
        applied.append("코너에서 이어지는 상판")
    if ref.functionalZonePreferences.sink_at_window:
        excluded.append("창 앞 싱크: 싱크 자리는 작업 순서로 정해요 (창 위치는 아직 반영하지 않아요)" if home.get("windows")
                        else "창 앞 싱크: 이 집 주방 벽에는 창이 없어 창을 만들지 않았어요")
    if ref.cabinetRules.handle == "handleless":
        changed.append("손잡이 없는 플랫 도어: 손잡이 모양은 아직 고를 수 없어 기본 손잡이로 두었어요")
    if ref.materialPreferences.upper_kind == "mirror":
        changed.append("미러 상부장: 거울 마감이 없어 가장 가까운 색으로 바꿨어요")
    fin = home.get("finish") or {}
    if fin:
        applied.append("색·재질: " + ", ".join(f"{ {'front': '도어', 'body': '몸통', 'top': '상판'}[k] } {v['label']}" for k, v in fin.items()))
    if ref.materialPreferences.upper and ref.materialPreferences.lower and ref.materialPreferences.upper != ref.materialPreferences.lower:
        changed.append("상부·하부 다른 색: 지금은 설계안 전체 색 하나로 맞췄어요 (하부 색 기준)")
    if ref.materialPreferences.backsplash:
        excluded.append("백스플래시 색: 벽 타일 색은 아직 따로 바꾸지 않아요")
    if ref.materialPreferences.floor:
        excluded.append("바닥 재질: 바닥은 벽지·바닥 탭에서 따로 바꿔요")
    if ref.finishPreferences.indirect_light:
        excluded.append("간접조명: 조명은 아직 만들지 않아요")
    return {"applied": applied, "changed": changed, "excluded": excluded, "unknown": list(ref.unknownFields)}
