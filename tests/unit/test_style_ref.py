"""레퍼런스 분석 JSON 검증·우리 집에 맞추기 (recommender/style_ref.py)."""
import pytest

from recommender.style_ref import builtin, explain, finishes_for, match, nearest_finish, validate

PAL = {"panel": [{"id": "walnut", "label": "월넛", "hex": "#6E4C34", "kind": "wood"}, {"id": "grey_matte", "label": "그레이", "hex": "#B9BBBD", "kind": "matte"},
                 {"id": "charcoal_gloss", "label": "차콜 유광", "hex": "#3A3A39", "kind": "gloss"}],
       "top": [{"id": "stone_white", "label": "화이트 스톤", "hex": "#EEEDE9", "kind": "stone"}]}


def test_builtin_references_pass_schema():
    refs = builtin()
    assert [r.referenceId for r in refs] == ["ref_1", "ref_2", "ref_3", "ref_4", "ref_5"]
    for r in refs:
        assert r.analyzed_by["photo_checked"] is True and r.analyzed_by["source"]  # 사진을 보고 분석한 것과 출처
        assert "dimensions" in r.unknownFields  # 사진 속 치수는 받지 않는다


def test_schema_rejects_made_up_fields_and_bad_colours():
    base = {"referenceId": "x", "title": "t"}
    assert validate(base).layoutPreferences.primary == "unknown"
    with pytest.raises(Exception):
        validate({**base, "dimensions_mm": {"w": 3000}})  # 치수 같은 필드는 스키마에 없다
    with pytest.raises(Exception):
        validate({**base, "colorPalette": ["red"]})
    with pytest.raises(Exception):
        validate({**base, "layoutPreferences": {"primary": "spiral"}})


def test_nearest_finish_prefers_same_kind():
    assert nearest_finish("#5b4636", PAL["panel"], "wood")["id"] == "walnut"
    assert nearest_finish("#5b4636", PAL["panel"], "matte")["id"] == "grey_matte"
    assert nearest_finish(None, PAL["panel"]) is None


def test_finishes_for_maps_lower_and_counter():
    r = validate({"referenceId": "x", "title": "t", "materialPreferences": {"lower": "#6e4c34", "lower_kind": "wood", "counter": "#ffffff"}})
    f = finishes_for(r, PAL)
    assert f["front"]["id"] == "walnut" and f["top"]["id"] == "stone_white"


def cand(cid, layout, island=False, pantry=False, total=50):
    return {"id": cid, "layout": layout, "island": island, "score": {"total": total},
            "spec": {"layout": layout, "pantry": pantry, "walls": [{"wall_id": "w1", "roles": ["tall", "sink"]}]}}


def test_match_prefers_reference_layout_but_only_among_valid():
    ref = validate({"referenceId": "x", "title": "t", "layoutPreferences": {"primary": "island", "alternatives": ["l"]},
                    "functionalZonePreferences": {"island_role": "prep"}})
    got, _fit = match(ref, [cand("a", "straight", total=90), cand("b", "l", total=60)])
    assert got["id"] == "b"  # 아일랜드가 안 되는 집이면 가설(ㄱ자)로
    got2, _ = match(ref, [cand("a", "straight"), cand("c", "island", island=True)])
    assert got2["id"] == "c"
    assert match(ref, []) == (None, 0.0)


def test_explain_says_what_was_kept_changed_or_dropped():
    ref = builtin()[2]  # ref_3: 코너형 + 아일랜드 + 무광 그레이
    rep = explain(ref, cand("a", "straight"), {"excluded": [{"layout": "island", "why": "통로가 모자라요"}], "windows": False,
                                               "ceiling_ok": False, "oven": False, "finish": {"front": {"id": "grey_matte", "label": "그레이"}}})
    assert any("아일랜드: 통로가 모자라요" in x for x in rep["excluded"])
    assert any("레이아웃" in x and "일자형" in x for x in rep["changed"])
    assert any("그레이" in x for x in rep["applied"])
    assert any("오븐장" in x for x in rep["excluded"])
