"""인덕션 설치 조건 · 후드 설치 조건 · 둘의 조합을 따로 판정한다 (docs/specs/cooktop-hood.md).

- 인덕션 기준은 data/catalog/install/cooktop/<SKU>.json에 그 모델로 적힌 값만 쓴다. 파일이 없는 모델은 판정하지 않는다.
- 결과는 fail 부적합 · check 확인 필요 · candidate 적합 후보 · na 해당 없음 · info 참고. '적합'(설치 승인)은 내지 않는다.
- 기준면이 다른 값(타공 깊이 65, 제품 바닥~받침판 10 등)은 항목을 따로 두고 서로 더하지 않는다.
- 타공은 공식 허용 범위가 없어서 공식값보다 크다고 통과시키지 않는다.
- 화면에 그린 후드(미리 보기·꾸미기 모델)는 설계값일 뿐이다. 지지·배기·전원은 현장 답이 있을 때만 확정한다.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

RULES_DIR = Path(__file__).resolve().parents[3] / "data" / "catalog" / "install" / "cooktop"
FAIL, CHECK, OK, NA, INFO = "fail", "check", "candidate", "na", "info"
VERDICT_KO = {FAIL: "부적합", CHECK: "확인 필요", OK: "적합 후보", NA: "해당 없음", INFO: "참고"}
ORIGIN_KO = {"measured": "실측", "scan": "스캔", "design": "설계값", "mock": "모의 입력"}
CONFIGS = ("built_in", "freestanding_case", "built_in_case")
BELOW = ("none", "oven", "dishwasher", "other")
VALUE_KEYS = ("cutout_w", "cutout_d", "depth_below_top", "countertop_t", "bottom_to_support", "bottom_to_below", "hood_gap")
HOOD_CHECKS = {"support": ("ok", "bad"), "duct": ("ok", "bad", "recirc"), "power": ("ok", "bad")}
NOTE = "공식 수치와 견준 결과일 뿐 설치 승인이 아니에요. 마지막 확인은 설치 기사가 현장에서 해요."
BANNER = "필수 구성: 후드 미배치"
_RANK = {FAIL: 0, CHECK: 1, OK: 2}


@lru_cache(maxsize=None)
def rules_for(sku: str | None) -> dict | None:
    """그 SKU 이름으로 된 규칙 파일만 읽는다 (비슷한 모델 것으로 넓히지 않는다)."""
    if not sku or not sku.isalnum():
        return None
    path = RULES_DIR / f"{sku}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


@lru_cache(maxsize=1)
def sources() -> dict:
    return json.loads((RULES_DIR / "sources.json").read_text(encoding="utf-8"))


def glass_above_mm(rules: dict | None) -> float | None:
    """조리대 윗면에서 유리 윗면까지 (제품 높이 − 매립 깊이, 공식값 계산)."""
    v = ((rules or {}).get("product_envelope") or {}).get("above_counter_height") or {}
    return v.get("value")


def _worst(items: list[dict]) -> str:
    seen = [i["verdict"] for i in items if i["verdict"] in _RANK and i.get("counts", True)]
    return min(seen, key=_RANK.get) if seen else NA


def _src(rule: dict | None, sku: str | None = None) -> dict | None:
    if not rule or not rule.get("source"):
        return None
    ids, urls = rule["source"], []
    for k in ids.replace(";", "+").split("+"):
        s = sources().get(k.strip().split(" ")[0])
        if not s:
            continue
        url = s.get("url") or (s.get("urls") or {}).get(sku)
        if url:
            urls.append({"id": k.strip().split(" ")[0], "title": s["kind"], "url": url})
    return {"id": ids, "locator": rule.get("locator"), "basis": rule.get("basis"), "links": urls}


def _item(code, label, verdict, *, official=None, official_mm=None, used=None, surface=None, rule=None, sku=None,
          reason="", action="", counts=True) -> dict:
    used = used or {}
    return {"code": code, "label": label, "verdict": verdict, "verdict_ko": VERDICT_KO[verdict],
            "official": official, "official_mm": official_mm,
            "used_mm": used.get("mm"), "used_origin": used.get("origin"), "used_origin_ko": ORIGIN_KO.get(used.get("origin")),
            "used_text": used.get("text"), "surface": surface or (rule or {}).get("reference_surface"),
            "source": _src(rule, sku), "reason": reason, "action": action, "counts": counts}


def _usable(rule: dict | None) -> bool:
    return bool(rule) and rule.get("value") is not None and rule.get("status") != "확인 필요"


def _min_item(code, label, rule, used, sku, *, action_low, action_none, surface=None) -> dict:
    """공식 최소값과 견준다."""
    kw = {"rule": rule, "sku": sku, "surface": surface}
    if not _usable(rule):
        return _item(code, label, CHECK, used=used, reason="공식 자료에 쓸 수 있는 값이 없어요", action="설치 기사에게 확인해 주세요", **kw)
    need = rule["value"]
    kw.update(official=f"{need} mm 이상", official_mm=need)
    if not used or used.get("mm") is None:
        return _item(code, label, CHECK, reason="비교할 현장 값이 없어요", action=action_none, **kw)
    if used["mm"] < need:
        return _item(code, label, FAIL, used=used, reason=f"{_n(used['mm'])} mm로 공식 최소 {need} mm보다 {_n(need - used['mm'])} mm 모자라요", action=action_low, **kw)
    return _item(code, label, OK, used=used, **kw)


def _n(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else f"{v:.1f}"


def _cutout_item(code, label, rule, used, sku) -> dict:
    """타공: 작으면 부적합, 같으면 적합 후보, 크면 허용 범위가 없어 확인 필요."""
    kw = {"rule": rule, "sku": sku, "surface": "조리대 타공 (제품 외형과 다른 치수)"}
    if not _usable(rule):
        return _item(code, label, CHECK, used=used, reason="공식 타공 치수가 없어요", action="설치 기사에게 확인해 주세요", **kw)
    need = rule["value"]
    kw.update(official=f"{need} mm", official_mm=need)
    if not used or used.get("mm") is None:
        return _item(code, label, CHECK, reason="타공을 잰 값이 없어요", action="조리대 타공을 재서 넣어 주세요", **kw)
    if used["mm"] < need:
        return _item(code, label, FAIL, used=used, reason=f"타공 {_n(used['mm'])} mm가 공식 {need} mm보다 작아요", action=f"타공을 {need} mm로 넓혀야 해요", **kw)
    if used["mm"] > need:
        return _item(code, label, CHECK, used=used, reason=f"타공 {_n(used['mm'])} mm가 공식 {need} mm보다 큰데, 공식 자료에 허용 범위가 없어요",
                     action="이만큼 커도 되는지 설치 기사에게 확인해 주세요", **kw)
    return _item(code, label, OK, used=used, **kw)


def _cooktop_items(sku: str, rules: dict, setup: dict, geom: dict) -> list[dict]:
    env, cut, under, clr = rules["product_envelope"], rules["countertop_cutout"], rules["under_space"], rules["clearances"]
    vals = setup.get("values") or {}
    cfg = setup.get("config") or "built_in"
    out = [_item("envelope", "제품 외형", INFO, rule=env["width"], sku=sku, counts=False,
                 official=f"폭 {env['width']['value']} × 깊이 {env['depth']['value']} × 높이 {env['height']['value']} mm",
                 surface="제품 겉 치수 (타공 치수가 아니에요)")]
    wall = {"mm": geom.get("wall_gap_mm"), "origin": geom.get("wall_gap_origin") or "scan"} if geom.get("wall_gap_mm") is not None else None
    wall_item = _min_item("wall_gap", "벽과 간격", clr["front_side_back_from_wall_min"], wall, sku, surface="제품 가장자리 ~ 가장 가까운 벽",
                          action_low="인덕션을 벽에서 더 떼어 주세요", action_none="벽까지 거리를 재서 확인해 주세요")
    if cfg == "freestanding_case":
        fc = rules["case_configs"]["freestanding_case"]
        model = setup.get("case_model")
        out += [_item(c, l, NA, reason="프리스탠딩 케이스는 타공이 필요 없어요", counts=False)
                for c, l in (("cutout_w", "타공 폭"), ("cutout_d", "타공 깊이"), ("depth_below_top", "조리대 윗면 ~ 받침판 윗면"),
                             ("bottom_to_support", "제품 바닥 ~ 받침판 윗면"), ("below", "아래 제품과 간격"))]
        if model in fc["models"]:
            out.append(_item("case", "케이스", OK, rule=fc, sku=sku, official=fc["models"][model]["raw"], used={"text": model}))
        else:
            out.append(_item("case", "케이스", CHECK, rule=fc, sku=sku, official=" · ".join(fc["models"]), used={"text": model} if model else None,
                             reason="이 모델용 프리스탠딩 케이스로 적힌 모델이 아니에요" if model else "케이스 모델을 고르지 않았어요",
                             action=f"{' 또는 '.join(fc['models'])} 가운데 쓰는 케이스를 골라 주세요"))
        out.append(wall_item)
        return out
    if cfg == "built_in_case":
        bc = rules["case_configs"]["built_in_case"]
        out.append(_item("case", "빌트인 케이스", CHECK, rule=bc["rule_text"], sku=sku, official=bc["rule_text"]["text"],
                         used={"text": setup.get("case_model")} if setup.get("case_model") else None,
                         reason="공식 문서끼리 케이스 치수의 단위와 적용 모델이 달라요: " + " / ".join(bc["conflicts"]),
                         action="빌트인 케이스 조건은 설치 기사에게 확인해 주세요"))
        out.append(wall_item)
        return out
    out += [
        _cutout_item("cutout_w", "타공 폭", cut["width"], vals.get("cutout_w"), sku),
        _cutout_item("cutout_d", "타공 깊이", cut["depth"], vals.get("cutout_d"), sku),
        _min_item("depth_below_top", "조리대 윗면 ~ 받침판 윗면", cut["required_depth_below_top"], vals.get("depth_below_top"), sku,
                  action_low="받침판을 더 낮춰야 해요", action_none="조리대 윗면에서 받침판 윗면까지 재서 넣어 주세요"),
        _min_item("bottom_to_support", "제품 바닥 ~ 받침판 윗면", under["product_bottom_to_support_min"], vals.get("bottom_to_support"), sku,
                  action_low="제품 바닥과 받침판 사이를 더 띄워야 해요", action_none="제품 바닥에서 받침판 윗면까지 재서 넣어 주세요"),
        _min_item("countertop_t", "조리대 두께", cut["countertop_thickness_min"], vals.get("countertop_t"), sku,
                  action_low="더 두꺼운 조리대가 필요해요", action_none="조리대 두께를 재서 넣어 주세요"),
    ]
    below = setup.get("below") or (geom.get("below") or {}).get("kind")
    gap = vals.get("bottom_to_below") or ({"mm": geom["below"]["gap_mm"], "origin": geom["below"].get("origin", "design")}
                                           if (geom.get("below") or {}).get("gap_mm") is not None else None)
    if below == "dishwasher":
        out.append(_min_item("below", "제품 바닥 ~ 식기세척기", under["with_dishwasher_below"], gap, sku,
                             action_low="식기세척기와 20 mm 이상 띄워야 해요", action_none="제품 바닥에서 식기세척기 윗면까지 재서 넣어 주세요"))
    elif below == "oven":
        out.append(_min_item("below", "제품 바닥 ~ 오븐 윗면", under["with_oven_below"], gap, sku,
                             action_low="오븐 윗면과 10 mm 이상 띄워야 해요", action_none="제품 바닥에서 오븐 윗면까지 재서 넣어 주세요"))
    elif below == "other":
        out.append(_item("below", "아래 제품과 간격", CHECK, reason=under["with_other_appliance_below"]["reason"],
                         action="아래에 두는 제품과의 조합은 설치 기사에게 확인해 주세요"))
    elif below == "none":
        out.append(_item("below", "아래 제품과 간격", NA, reason="아래에 다른 제품이 없어요", counts=False))
    else:
        out.append(_item("below", "아래 제품과 간격", CHECK, reason="인덕션 아래에 무엇이 있는지 정하지 않았어요",
                         action="아래에 오븐·식기세척기가 있는지 골라 주세요"))
    out.append(wall_item)
    for code, label, key in (("cutout_tolerance", "타공 허용 범위", "tolerance"), ("corner_radius", "타공 모서리 반경", "corner_radius")):
        out.append(_item(code, label, CHECK, reason=cut[key]["reason"], action="설치 기사에게 확인해 주세요"))
    for code, label, rule in (("front_edge", "조리대 앞 끝 ~ 타공", cut["front_edge_min"]), ("underside_gap", "조리대 아랫면 틈", under["counter_underside_gap_min"])):
        out.append(_item(code, label, INFO, rule=rule, sku=sku, official=f"그림에 '최소 {rule['value']}'", counts=False,
                         reason="그림에만 있고 무엇 사이인지 글 설명이 없어 판정에 쓰지 않아요"))
    return out


def _site_item(code, label, ans, *, unknown, ok, bad, action) -> dict:
    """현장에서만 알 수 있는 것: 답이 없으면 확인 필요."""
    state = (ans or {}).get("state")
    used = {"text": {"ok": "확인함", "bad": "안 됨", "recirc": "순환식"}.get(state), "origin": (ans or {}).get("origin")} if state else None
    if state == "ok":
        return _item(code, label, OK, used=used, reason=ok)
    if state == "bad":
        return _item(code, label, FAIL, used=used, reason=bad, action=action)
    return _item(code, label, CHECK, used=used, reason=unknown, action=action)


def _hood_items(setup: dict, hood: dict, hood_rules: dict | None) -> list[dict]:
    checks = setup.get("hood_checks") or {}
    out = []
    if hood_rules:
        out.append(_item("hood_model", "후드 모델", OK, used={"text": hood_rules.get("model")}, official=(hood_rules.get("source") or {}).get("title")))
    else:
        out.append(_item("hood_model", "후드 모델과 설치 설명서", CHECK, used={"text": hood.get("model")} if hood.get("model") else None,
                         reason="후드 모델의 설치 설명서가 연결되지 않아 높이·배기·고정 조건을 확인하지 못했어요",
                         action="달 후드 모델을 정하고 설치 설명서로 확인해 주세요"))
    if hood.get("state") == "needs_change":
        out.append(_item("mount", "장착면", CHECK, reason=hood.get("note") or "지금 방식으로는 달 자리가 없어요",
                         action="장착 위치를 옮기거나 후드 방식을 바꿔 주세요"))
        return out
    where = "천장" if hood.get("mount") == "ceiling" else "상부장" if hood.get("mount") == "cabinet" else "벽"
    out.append(_item("mount", "장착면", INFO, used={"text": where, "origin": "scan"}, counts=False,
                     reason="스캔에서 찾은 면이에요. 버티는 힘은 아래 항목에서 따로 봐요"))
    out.append(_site_item("support", f"{where} 지지", checks.get("support"), unknown=f"{where}이 후드 무게를 버티는지 확인되지 않았어요",
                          ok=f"{where}에 고정할 수 있다고 확인했어요", bad=f"{where}에 고정할 수 없다고 확인됐어요",
                          action="보강이 되어 있는지 현장에서 확인해 주세요"))
    clash = hood.get("clash") or {}
    top = (hood.get("base_m") or 0) + (hood.get("size_m") or [0, 0, 0])[1]
    room = {"mm": round((hood.get("ceiling_m", 0) - (hood.get("base_m") or 0)) * 1000), "origin": "scan"} if hood.get("ceiling_m") else None
    if hood.get("state") == "blocked" or clash.get("over_ceiling") or (hood.get("ceiling_m") and top > hood["ceiling_m"] + 0.002):
        out.append(_item("space", "고정할 공간", FAIL, used=room, reason=hood.get("note") or "후드가 천장보다 높아 들어가지 않아요",
                         action="후드 높이나 자리를 바꿔 주세요"))
    else:
        out.append(_item("space", "고정할 공간", OK, used=room, surface="후드 밑면 ~ 천장 (스캔한 천장 높이)"))
    cabs = clash.get("cabinets") or []
    out.append(_item("upper_cabinet", "상부장 간섭", FAIL, used={"text": ", ".join(cabs), "origin": "design"},
                     reason=f"{', '.join(cabs)}와 겹쳐요", action="후드나 상부장 자리를 옮겨 주세요") if cabs
               else _item("upper_cabinet", "상부장 간섭", OK, used={"text": "겹치는 장 없음", "origin": "design"}))
    wins = clash.get("windows") or []
    out.append(_item("window", "창문 간섭", FAIL, used={"text": f"창 {len(wins)}곳", "origin": "scan"},
                     reason="후드가 창을 가려요", action="창이 없는 쪽으로 옮겨 주세요") if wins
               else _item("window", "창문 간섭", OK, used={"text": "겹치는 창 없음", "origin": "scan"}))
    out.append(_item("ceiling_finish", "천장 마감 · 보", CHECK, reason="천장 마감 두께와 보 위치는 스캔에 없어요",
                     action="천장 안쪽과 보 위치를 현장에서 확인해 주세요"))
    duct = checks.get("duct") or {}
    spec = (hood_rules or {}).get("duct_mm")
    if duct.get("state") == "recirc":
        allowed = (hood_rules or {}).get("recirculation")
        used = {"text": "순환식", "origin": duct.get("origin")}
        out.append(_item("duct", "배기 경로", OK, used=used, reason="이 후드 모델은 순환식으로 쓸 수 있어요") if allowed
                   else _item("duct", "배기 경로", FAIL if allowed is False else CHECK, used=used,
                              reason="이 후드 모델은 순환식으로 쓸 수 없어요" if allowed is False else "이 후드 모델이 순환식을 지원하는지 확인되지 않았어요",
                              action="후드 설치 설명서에서 순환식 적용 여부를 확인해 주세요"))
    else:
        i = _site_item("duct", "배기 경로", duct, unknown="밖으로 나가는 배기 경로가 확인되지 않았어요",
                       ok="배기 경로를 확인했어요", bad="배기 경로를 낼 수 없다고 확인됐어요",
                       action="배기구 위치와 덕트 길을 현장에서 확인해 주세요")
        if spec:
            i["official"] = f"배기구 지름 {spec} mm"
        out.append(i)
    out.append(_site_item("power", "전원 위치", checks.get("power"), unknown="후드 전원(콘센트) 위치가 확인되지 않았어요",
                          ok="전원 위치를 확인했어요", bad="가까운 전원이 없다고 확인됐어요", action="후드 가까이에 콘센트가 있는지 확인해 주세요"))
    return out


def _gap_item(sku, rules, setup, geom, hood, hood_rules, need) -> dict:
    label = "유리 윗면 ~ 후드 밑면"
    rule = ((rules or {}).get("clearances") or {}).get("hood_above_min")
    surface = "인덕션 유리 윗면 ~ 후드 밑면 (조리대 윗면 기준이 아니에요)"
    kw = {"rule": rule, "sku": sku, "surface": surface}
    if hood is None:
        if need == "optional":
            return _item("hood_gap", label, NA, reason="후드를 달지 않는 구성이라 볼 간격이 없어요", counts=False, **kw)
        return _item("hood_gap", label, CHECK, reason="후드를 달 계획이 없어 잴 간격이 없어요" if need == "required" else "후드가 필요한지 모르는데 간격을 볼 후드도 없어요",
                     action="후드 필요 여부를 먼저 정해 주세요" if need != "required" else "후드를 추가해 주세요", **kw)
    if not _usable(rule):
        return _item("hood_gap", label, CHECK, reason="이 인덕션의 공식 후드 간격이 없어요", action="인덕션 설치 설명서를 확인해 주세요", **kw)
    lo, hi, texts = float(rule["value"]), None, [f"인덕션: {rule['value']} mm 이상"]
    hr = (hood_rules or {}).get("height_above_cooktop")
    if hr:  # 후드 설명서의 범위를 같은 기준면(유리 윗면)으로 옮겨 겹치는 구간만 남긴다
        shift = (glass_above_mm(rules) or 0) if hr.get("from") == "countertop" else 0
        if hr.get("min") is not None:
            lo = max(lo, hr["min"] - shift)
        if hr.get("max") is not None:
            hi = hr["max"] - shift
        texts.append(f"후드: {hr.get('min', '?')} ~ {hr.get('max', '?')} mm ({hr.get('surface', '기준면 미상')})")
    official = " · ".join(texts) + (f" → 둘 다 맞는 구간 {_n(lo)} ~ {_n(hi)} mm" if hi is not None else "")
    kw.update(official=official, official_mm=rule["value"])
    measured = (setup.get("values") or {}).get("hood_gap")
    if measured and measured.get("mm") is not None:
        used = measured
    elif hood.get("base_m") is not None and geom.get("glass_top_m") is not None:
        used = {"mm": round((hood["base_m"] - geom["glass_top_m"]) * 1000, 1), "origin": "design"}
    else:
        return _item("hood_gap", label, CHECK, reason="후드 자리가 정해지지 않아 간격을 잴 수 없어요", action="후드 방식이나 자리를 먼저 정해 주세요", **kw)
    if used["mm"] == int(used["mm"]):
        used = {**used, "mm": int(used["mm"])}
    if hi is not None and lo > hi:
        return _item("hood_gap", label, FAIL, used=used, reason="인덕션과 후드 설명서의 높이 조건이 겹치는 구간이 없어요", action="다른 후드 모델을 골라 주세요", **kw)
    if used["mm"] < lo:
        return _item("hood_gap", label, FAIL, used=used, reason=f"{_n(used['mm'])} mm로 최소 {_n(lo)} mm보다 {_n(lo - used['mm'])} mm 모자라요", action="후드를 더 높이 달아 주세요", **kw)
    if hi is not None and used["mm"] > hi:
        return _item("hood_gap", label, FAIL, used=used, reason=f"{_n(used['mm'])} mm로 후드 설명서의 최대 {_n(hi)} mm를 넘어요", action="후드를 더 낮게 달아 주세요", **kw)
    if not hood.get("confirmed") and used.get("origin") == "design":
        return _item("hood_gap", label, CHECK, used=used, reason="후보 자리로 잰 값이라 미확정이에요", action="‘후드 추가’로 자리를 확정해 주세요", **kw)
    return _item("hood_gap", label, OK, used=used, **kw)


def review(sku: str, rules: dict | None, setup: dict, geom: dict, hood: dict | None, hood_rules: dict | None = None) -> dict:
    """setup: 배치에 적어 둔 구성·현장 값, geom: 장면에서 잰 값, hood: 연결한 후드나 후보 (없으면 None)."""
    setup = setup or {}
    need = setup.get("hood_need") if setup.get("hood_need") in ("required", "optional") else "unknown"
    planned = hood is not None and setup.get("hood_plan") != "none" or bool(hood and hood.get("confirmed"))
    hood = hood if planned else None
    if rules is None:
        cook = [_item("no_rules", "공식 설치 규칙", CHECK, reason="이 모델로 확인한 공식 설치 규칙이 아직 연결되지 않았어요",
                      action="제품 설치 설명서로 타공·이격을 확인해 주세요")]
    else:
        cook = _cooktop_items(sku, rules, setup, geom)
    hood_items = _hood_items(setup, hood, hood_rules) if hood else []
    confirmed = bool(hood and hood.get("confirmed"))
    need_ko = {"required": "필수", "optional": "선택", "unknown": "확인 필요"}[need]
    basis = {"site": "현장 확인", "official": "공식 문서"}.get(setup.get("hood_need_basis"), "직접 고름") if need != "unknown" else None
    combo = [_item("hood_need", "후드 필요 여부", CHECK if need == "unknown" else INFO, used={"text": need_ko + (f" ({basis})" if basis else "")},
                   counts=need == "unknown",
                   reason="전달받은 설치 규칙에는 후드를 달 때의 간격만 있고, 꼭 달아야 하는지는 없어요" if need == "unknown" else "",
                   action="환기 방식과 현장 요구사항을 확인해 필수·선택을 골라 주세요" if need == "unknown" else "")]
    if need == "required":
        combo.append(_item("hood_present", "후드 배치", OK, used={"text": "확정한 후드 있음", "origin": "design"}) if confirmed
                     else _item("hood_present", "후드 배치", FAIL, reason="후드가 필요한 설계인데 확정한 후드가 없어요", action="‘후드 추가’로 후드를 놓아 주세요"))
    combo.append(_gap_item(sku, rules, setup, geom, hood, hood_rules, need))
    if hood and hood.get("cover"):
        off = {"mm": hood.get("offset_mm"), "origin": "design"}
        cover = hood["cover"]
        combo.append(_item("hood_cover", "후드가 인덕션 위에 있는지", OK, used=off, surface="인덕션 가운데 ~ 후드 가운데 (위에서 본 거리)") if cover == "full"
                     else _item("hood_cover", "후드가 인덕션 위에 있는지", FAIL if cover == "none" else CHECK, used=off,
                                surface="인덕션 가운데 ~ 후드 가운데 (위에서 본 거리)",
                                reason="후드가 인덕션 위에 있지 않아요" if cover == "none" else "후드가 인덕션을 다 덮지 못해요",
                                action="후드를 옮기거나 새 후드 후보를 써 주세요"))
    secs = [{"key": "cooktop", "label": "인덕션 설치 조건", "verdict": _worst(cook), "items": cook},
            {"key": "hood", "label": "후드 설치 조건", "verdict": _worst(hood_items) if hood else NA, "items": hood_items,
             "empty": None if hood else ("후드를 달지 않는 구성이에요" if setup.get("hood_plan") == "none" else "볼 후드가 없어요")},
            {"key": "combo", "label": "조합 결과", "verdict": NA, "items": combo}]
    overall = _worst(cook + hood_items + combo)
    secs[2]["verdict"] = overall
    for s in secs:
        s["verdict_ko"] = VERDICT_KO[s["verdict"]]
    used = [i.get("used_origin") for s in secs for i in s["items"]]
    used_src = sorted({(i["source"] or {}).get("id") for s in secs for i in s["items"] if i.get("source")} - {None})
    keys = {k.strip().split(" ")[0] for ids in used_src for k in ids.replace(";", "+").split("+")} | ({"M1", "PDP"} if rules else set())
    src = {}
    for k in sorted(keys):
        s = sources().get(k)
        if s:
            src[k] = {"title": s["kind"], "url": s.get("url") or (s.get("urls") or {}).get(sku), "checked_at": s.get("checked_at"),
                      "document": s.get("document")}
    return {"sku": sku, "verdict": overall, "verdict_ko": VERDICT_KO[overall], "need": need, "need_ko": need_ko,
            "banner": BANNER if need == "required" and not confirmed else None,
            "hood_state": "confirmed" if confirmed else ("candidate" if hood else "none"),
            "config": setup.get("config") or "built_in", "sections": secs, "sources": src,
            "rule_file": f"data/catalog/install/cooktop/{sku}.json" if rules else None,
            "rule_checked_at": (rules or {}).get("checked_at"),
            "mock": "mock" in used, "note": NOTE}
