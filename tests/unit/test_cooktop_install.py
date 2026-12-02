"""인덕션 설치 판정 (docs/specs/cooktop-hood.md). 기준은 data/catalog/install/cooktop/<SKU>.json 값만 쓴다."""
import pytest

from recommender import cooktop_install as ci

SKUS = ("BEI3ANHLE", "BEI3ANBLE", "BEI3ANPLE")
RULES = ci.rules_for("BEI3ANHLE")


def val(mm, origin="mock"):
    return {"mm": mm, "origin": origin}


def site(**over):
    """공식값과 똑같이 낸 타공 (시험용 값)."""
    v = {"cutout_w": 560, "cutout_d": 480, "depth_below_top": 65, "countertop_t": 25, "bottom_to_support": 10}
    v.update(over)
    return {k: val(x) for k, x in v.items() if x is not None}


def setup(**over):
    s = {"config": "built_in", "below": "none", "values": site(), "hood_need": "optional", "hood_plan": "none", "hood_checks": {}}
    s.update(over)
    return s


GEOM = {"wall_gap_mm": 60, "wall_gap_origin": "scan", "glass_top_m": 0.904, "below": None}


def hood(gap_mm=700, confirmed=True, **over):
    h = {"confirmed": confirmed, "state": "ok", "kind": "wall", "mount": "wall", "wall_id": "w1", "model": None,
         "base_m": round(0.904 + gap_mm / 1000, 4), "size_m": [0.6, 0.62, 0.471], "ceiling_m": 2.4,
         "clash": {"cabinets": [], "windows": [], "over_ceiling": False}, "cover": "full", "offset_mm": 0}
    h.update(over)
    return h


def run(s=None, h=None, geom=None, hood_rules=None, sku="BEI3ANHLE"):
    return ci.review(sku, ci.rules_for(sku), s or setup(), geom or GEOM, h, hood_rules)


def item(rv, section, code):
    sec = next(x for x in rv["sections"] if x["key"] == section)
    return next(i for i in sec["items"] if i["code"] == code)


def sec(rv, key):
    return next(x for x in rv["sections"] if x["key"] == key)


# ---- 규칙 파일 ----
@pytest.mark.parametrize("sku", SKUS)
def test_each_sku_reads_its_own_rule_file(sku):
    r = ci.rules_for(sku)
    assert r["sku"] == sku and r["countertop_cutout"]["width"]["value"] == 560


def test_a_sibling_model_without_a_file_has_no_rules():
    assert ci.rules_for("BEI3ANHLOE") is None       # 이름이 비슷해도 넓혀 쓰지 않는다
    rv = ci.review("BEI3ANHLOE", None, setup(), GEOM, None)
    assert rv["verdict"] == "check" and sec(rv, "cooktop")["items"][0]["code"] == "no_rules"


def test_sources_come_with_the_review():
    rv = run()
    assert rv["sources"]["M1"]["url"].startswith("http") and rv["sources"]["PDP"]["url"].endswith("pdpType=PURCHASE")
    assert item(rv, "cooktop", "cutout_w")["source"]["id"] == "PDP+M1"


# ---- 타공: 외형과 따로, 기준면이 다른 값은 따로 ----
def test_envelope_and_cutout_are_separate_items():
    rv = run()
    env, cw, cd = item(rv, "cooktop", "envelope"), item(rv, "cooktop", "cutout_w"), item(rv, "cooktop", "cutout_d")
    assert env["verdict"] == "info" and "580" in env["official"] and "520" in env["official"]
    assert (cw["official_mm"], cd["official_mm"]) == (560, 480)


def test_depth_below_top_and_bottom_gap_are_not_the_same_dimension():
    rv = run()
    a, b = item(rv, "cooktop", "depth_below_top"), item(rv, "cooktop", "bottom_to_support")
    assert (a["official_mm"], b["official_mm"]) == (65, 10)
    assert a["surface"] != b["surface"] and "받침판" in a["surface"] and "제품 바닥" in b["surface"]


@pytest.mark.parametrize("w,verdict", [(559, "fail"), (560, "candidate"), (561, "check")])
def test_cutout_is_never_passed_just_for_being_bigger(w, verdict):
    rv = run(setup(values=site(cutout_w=w)))
    assert item(rv, "cooktop", "cutout_w")["verdict"] == verdict


def test_missing_tolerance_and_corner_radius_hold_the_overall_verdict():
    rv = run()
    assert item(rv, "cooktop", "cutout_tolerance")["verdict"] == "check"
    assert item(rv, "cooktop", "corner_radius")["verdict"] == "check"
    assert sec(rv, "cooktop")["verdict"] == "check"      # 다른 값이 다 맞아도 적합 후보로 올리지 않는다


def test_a_value_nobody_measured_is_a_check_with_a_next_step():
    rv = run(setup(values={}))
    i = item(rv, "cooktop", "cutout_w")
    assert i["verdict"] == "check" and i["used_mm"] is None and i["action"]


def test_wall_gap_uses_the_scanned_distance():
    assert item(run(geom={**GEOM, "wall_gap_mm": 49}), "cooktop", "wall_gap")["verdict"] == "fail"
    i = item(run(geom={**GEOM, "wall_gap_mm": 50}), "cooktop", "wall_gap")
    assert i["verdict"] == "candidate" and i["used_origin"] == "scan"


# ---- 구성에 맞는 규칙만 ----
def test_only_the_rule_for_what_is_below_applies():
    none = run()
    assert item(none, "cooktop", "below")["verdict"] == "na"
    dw = run(setup(below="dishwasher", values={**site(), "bottom_to_below": val(19)}))
    assert item(dw, "cooktop", "below")["verdict"] == "fail" and item(dw, "cooktop", "below")["official_mm"] == 20
    ov = run(setup(below="oven", values={**site(), "bottom_to_below": val(19)}))
    assert item(ov, "cooktop", "below")["verdict"] == "candidate" and item(ov, "cooktop", "below")["official_mm"] == 10
    other = run(setup(below="other"))
    assert item(other, "cooktop", "below")["verdict"] == "check"


def test_freestanding_case_needs_no_cutout_and_can_reach_candidate():
    rv = run(setup(config="freestanding_case", case_model="HZ6085AD", values={}))
    assert item(rv, "cooktop", "cutout_w")["verdict"] == "na"
    assert item(rv, "cooktop", "case")["verdict"] == "candidate"
    assert sec(rv, "cooktop")["verdict"] == "candidate"
    wrong = run(setup(config="freestanding_case", case_model="HZ6020AD", values={}))
    assert item(wrong, "cooktop", "case")["verdict"] == "check"


def test_built_in_case_stays_a_check():
    rv = run(setup(config="built_in_case", case_model="HZ6020AD"))
    assert sec(rv, "cooktop")["verdict"] == "check" and item(rv, "cooktop", "case")["verdict"] == "check"


# ---- 후드가 꼭 필요한지 ----
def test_optional_without_a_hood_makes_the_gap_not_applicable():
    rv = run(setup(hood_need="optional", hood_plan="none", config="freestanding_case", case_model="HZ6085AD", values={}))
    assert item(rv, "combo", "hood_gap")["verdict"] == "na"
    assert sec(rv, "hood")["verdict"] == "na" and rv["banner"] is None
    assert rv["verdict"] == "candidate"


def test_required_but_missing_is_flagged_at_the_top():
    rv = run(setup(hood_need="required", hood_plan="new"), hood(confirmed=False))
    assert rv["banner"] == "필수 구성: 후드 미배치"
    assert item(rv, "combo", "hood_present")["verdict"] == "fail" and rv["verdict"] == "fail"
    done = run(setup(hood_need="required", hood_plan="new"), hood(confirmed=True))
    assert done["banner"] is None and item(done, "combo", "hood_present")["verdict"] == "candidate"


def test_unknown_need_is_itself_a_check():
    rv = run(setup(hood_need=None, hood_plan="none"))
    assert item(rv, "combo", "hood_need")["verdict"] == "check" and rv["banner"] is None
    assert item(rv, "combo", "hood_gap")["verdict"] == "check"   # 필요한지 모르는데 치수 근거도 없다


def test_600_gap_alone_does_not_make_the_hood_required():
    rv = run(setup(hood_need=None))
    assert rv["need"] == "unknown"


# ---- 유리 윗면 → 후드 밑면 ----
@pytest.mark.parametrize("gap,verdict", [(599, "fail"), (600, "candidate"), (601, "candidate")])
def test_hood_gap_boundary_from_the_glass_top(gap, verdict):
    rv = run(setup(hood_plan="new"), hood(gap))
    i = item(rv, "combo", "hood_gap")
    assert i["verdict"] == verdict and i["used_mm"] == gap and i["official_mm"] == 600
    assert "유리 윗면" in i["surface"]


def test_gap_is_measured_from_the_glass_not_the_countertop():
    # 조리대 0.9 m, 유리 윗면 0.904 m. 후드 밑면 1.502 m면 조리대에서는 602지만 유리에서는 598
    rv = run(setup(hood_plan="new"), hood(base_m=1.502))
    assert item(rv, "combo", "hood_gap")["used_mm"] == 598 and item(rv, "combo", "hood_gap")["verdict"] == "fail"


def test_600_met_is_still_not_a_pass_while_the_hood_itself_is_unknown():
    rv = run(setup(hood_plan="new", config="freestanding_case", case_model="HZ6085AD", values={}), hood(600))
    assert item(rv, "combo", "hood_gap")["verdict"] == "candidate"
    assert sec(rv, "hood")["verdict"] == "check" and rv["verdict"] == "check"
    codes = {i["code"]: i["verdict"] for i in sec(rv, "hood")["items"]}
    assert codes["hood_model"] == "check" and codes["duct"] == "check" and codes["power"] == "check" and codes["support"] == "check"
    assert codes["ceiling_finish"] == "check"


def test_a_preview_hood_is_not_installation_evidence():
    rv = run(setup(hood_plan="new"), hood(700, confirmed=False))
    i = item(rv, "combo", "hood_gap")
    assert i["verdict"] == "check" and "미확정" in i["reason"]


def test_a_measured_gap_wins_over_the_drawn_hood():
    rv = run(setup(hood_plan="new", values={**site(), "hood_gap": val(599, "measured")}), hood(700))
    i = item(rv, "combo", "hood_gap")
    assert i["used_mm"] == 599 and i["used_origin"] == "measured" and i["verdict"] == "fail"


def test_hood_manual_range_is_intersected_with_the_cooktop_rule():
    hr = {"model": "TEST-HOOD", "height_above_cooktop": {"min": 650, "max": 750, "surface": "조리면 ~ 후드 밑면"},
          "source": {"title": "시험용 규칙", "url": None}}
    low = run(setup(hood_plan="new"), hood(620), hood_rules=hr)
    assert item(low, "combo", "hood_gap")["verdict"] == "fail" and "650" in item(low, "combo", "hood_gap")["official"]
    ok = run(setup(hood_plan="new"), hood(700), hood_rules=hr)
    assert item(ok, "combo", "hood_gap")["verdict"] == "candidate"
    high = run(setup(hood_plan="new"), hood(760), hood_rules=hr)
    assert item(high, "combo", "hood_gap")["verdict"] == "fail"
    other = {**hr, "height_above_cooktop": {"min": 650, "max": 750, "surface": "조리대 윗면 ~ 후드 밑면", "from": "countertop"}}
    # 기준면이 조리대면 유리 두께 4 mm만큼 옮겨 같은 면으로 맞춘다: 유리에서 646 ~ 746
    edge = run(setup(hood_plan="new"), hood(646), hood_rules=other)
    assert item(edge, "combo", "hood_gap")["verdict"] == "candidate"


# ---- 후드 쪽 조건 ----
def test_each_hood_reason_is_listed_on_its_own():
    h = hood(700, clash={"cabinets": ["상부장"], "windows": ["op_2"], "over_ceiling": False})
    rv = run(setup(hood_plan="new"), h)
    codes = {i["code"]: i for i in sec(rv, "hood")["items"]}
    assert codes["upper_cabinet"]["verdict"] == "fail" and codes["window"]["verdict"] == "fail"
    assert sec(rv, "hood")["verdict"] == "fail"


def test_site_answers_turn_checks_into_candidates_or_failures():
    checks = {"support": {"state": "ok", "origin": "measured"}, "duct": {"state": "bad", "origin": "measured"}, "power": {"state": "ok", "origin": "mock"}}
    rv = run(setup(hood_plan="new", hood_checks=checks), hood(700))
    codes = {i["code"]: i for i in sec(rv, "hood")["items"]}
    assert codes["support"]["verdict"] == "candidate" and codes["duct"]["verdict"] == "fail" and codes["power"]["verdict"] == "candidate"
    assert codes["power"]["used_origin"] == "mock" and rv["mock"] is True


def test_recirculating_needs_the_hood_model_to_allow_it():
    checks = {"duct": {"state": "recirc", "origin": "measured"}}
    rv = run(setup(hood_plan="new", hood_checks=checks), hood(700))
    assert next(i for i in sec(rv, "hood")["items"] if i["code"] == "duct")["verdict"] == "check"
    hr = {"model": "TEST-HOOD", "recirculation": True, "source": {"title": "시험용 규칙", "url": None}}
    rv = run(setup(hood_plan="new", hood_checks=checks), hood(700), hood_rules=hr)
    assert next(i for i in sec(rv, "hood")["items"] if i["code"] == "duct")["verdict"] == "candidate"


def test_a_wall_hood_with_no_wall_asks_for_a_change_instead_of_floating():
    h = {"confirmed": False, "state": "needs_change", "kind": "wall", "note": "벽이 없어요"}
    rv = run(setup(hood_plan="new"), h)
    m = next(i for i in sec(rv, "hood")["items"] if i["code"] == "mount")
    assert m["verdict"] == "check" and "방식" in m["action"]
    assert item(rv, "combo", "hood_gap")["verdict"] == "check" and item(rv, "combo", "hood_gap")["used_mm"] is None


def test_an_old_hood_that_no_longer_covers_the_cooktop_fails_the_pair():
    rv = run(setup(hood_plan="new"), hood(700, cover="none", offset_mm=1200))
    assert item(rv, "combo", "hood_cover")["verdict"] == "fail"
    rv = run(setup(hood_plan="new"), hood(700, cover="partial", offset_mm=180))
    assert item(rv, "combo", "hood_cover")["verdict"] == "check"


def test_every_item_says_what_it_used_and_what_to_do_next():
    rv = run(setup(hood_plan="new", values=site(cutout_w=559)), hood(599))
    for s in rv["sections"]:
        for i in s["items"]:
            assert i["label"] and i["verdict"] in ("fail", "check", "candidate", "na", "info")
            if i["verdict"] in ("fail", "check"):
                assert i["reason"] and i["action"], i
    assert rv["mock"] is True and "설치 승인이 아니" in rv["note"]
