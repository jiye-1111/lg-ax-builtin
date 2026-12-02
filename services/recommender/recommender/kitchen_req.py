"""주방 단위 구성 점검: 아직 놓지 않은 필수 구성만 골라낸다 (docs/specs/wall-run.md '필수 구성').

설계 범위(scope)
- full: 주방 전체 설계. 싱크대가 필수.
- edit: 기존 주방 수정. 다른 벽·아일랜드의 기존 싱크대를 유지한다고 확인하면(keep_sink) 싱크대는 완료.
- fridge: 냉장고장만 편집. 싱크대를 묻지 않는다.
조건부 필수: 그 가전을 고르거나 놓았을 때만 (인덕션 → 타공 하부장, 식기세척기 → 식기세척기 자리).
선택: 팬트리·유리장·냉장고 위 수납장. 상단 목록에는 올리지 않는다.
상태: missing(안 놓음) · placed(배치됨) · checked(설치 조건 확인됨, 공식 판정 적합) · kept(기존 것 유지).
"""
from __future__ import annotations

SCOPES = ("full", "edit", "fridge")
SCOPE_KO = {"full": "주방 전체 설계", "edit": "기존 주방 수정", "fridge": "냉장고장만"}

ITEMS = (
    {"id": "sink", "label": "싱크대", "need": "required", "preset": "sink_800", "match": {"kinds": ("sink",)}},
    {"id": "cooktop", "label": "인덕션 타공 하부장", "need": "conditional", "when": "cooktop", "preset": "bay_cooktop",
     "match": {"kinds": ("cooktop_base",)}, "why": "인덕션을 골랐어요"},
    {"id": "dishwasher", "label": "식기세척기 자리", "need": "conditional", "when": "dishwasher", "preset": "bay_dishwasher",
     "match": {"kinds": ("dishwasher",)}, "why": "식기세척기를 골랐어요"},
    {"id": "pantry", "label": "팬트리", "need": "optional", "preset": "tall_pantry",
     "match": {"presets": ("tall_pantry", "tall_pullout"), "kinds": ("pantry",)}},
    {"id": "glass", "label": "유리장", "need": "optional", "preset": "wall_glass", "match": {"kinds": ("glass_wall", "glass_tall")}},
    {"id": "over_fridge", "label": "냉장고 위 수납장", "need": "optional", "preset": "over_fridge", "match": {"presets": ("over_fridge",)}},
)


def _hits(item: dict, cab: dict) -> bool:
    m = item["match"]
    return cab.get("preset") in m.get("presets", ()) or cab.get("kind") in m.get("kinds", ())


def status(scope: str, keep_sink: bool, cabs: list[dict], categories: list[str]) -> dict:
    """cabs: 집에 놓인 장 [{kind, preset, verdict(장 판정, 없으면 None)}]. categories: 고르거나 놓은 LG 가전 카테고리.
    돌려줌: {scope, items:[...전체], missing:[상단에 보일 것]}."""
    scope = scope if scope in SCOPES else "full"
    chosen = set(categories)
    items = []
    for it in ITEMS:
        need = it["need"]
        if it["id"] == "sink" and scope == "fridge":
            continue
        if need == "conditional" and (scope == "fridge" or it["when"] not in chosen):
            continue
        mine = [c for c in cabs if _hits(it, c)]
        if mine:
            state = "checked" if any(c.get("verdict") == "fit" for c in mine) else "placed"
        elif it["id"] == "sink" and scope == "edit" and keep_sink:
            state = "kept"
        else:
            state = "missing"
        items.append({"id": it["id"], "label": it["label"], "need": need, "preset": it["preset"], "state": state,
                      "count": len(mine), **({"why": it["why"]} if it.get("why") else {})})
    missing = [i for i in items if i["state"] == "missing" and i["need"] != "optional"]
    return {"scope": scope, "scope_ko": SCOPE_KO[scope], "items": items, "missing": missing}
