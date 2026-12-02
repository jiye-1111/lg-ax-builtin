"""아직 배치하지 않은 필수 구성 (recommender/kitchen_req.py)."""
from recommender.kitchen_req import status


def cab(kind, preset=None, verdict=None):
    return {"kind": kind, "preset": preset, "verdict": verdict}


def missing(r):
    return [i["id"] for i in r["missing"]]


def test_full_kitchen_needs_a_sink_and_it_goes_away_once_placed():
    assert missing(status("full", False, [], [])) == ["sink"]
    r = status("full", False, [cab("sink", "sink_800")], [])
    assert missing(r) == []
    assert next(i for i in r["items"] if i["id"] == "sink")["state"] == "placed"


def test_editing_an_existing_kitchen_can_keep_the_sink_elsewhere():
    assert missing(status("edit", False, [], [])) == ["sink"]
    r = status("edit", True, [], [])
    assert missing(r) == [] and next(i for i in r["items"] if i["id"] == "sink")["state"] == "kept"


def test_fridge_only_never_asks_for_a_sink():
    assert missing(status("fridge", False, [], [])) == []


def test_cooktop_and_dishwasher_are_needed_only_when_those_appliances_are_chosen():
    assert "cooktop" not in missing(status("full", False, [], []))
    r = status("full", False, [cab("sink")], ["cooktop", "dishwasher"])
    assert missing(r) == ["cooktop", "dishwasher"]
    assert {i["need"] for i in r["missing"]} == {"conditional"}
    r = status("full", False, [cab("sink"), cab("cooktop_base"), cab("dishwasher", verdict="fit")], ["cooktop", "dishwasher"])
    assert missing(r) == []
    assert next(i for i in r["items"] if i["id"] == "dishwasher")["state"] == "checked"  # 배치됨과 설치 조건 확인됨은 다르다


def test_optional_modules_are_listed_but_never_missing():
    r = status("full", False, [cab("sink")], [])
    opt = [i for i in r["items"] if i["need"] == "optional"]
    assert {i["id"] for i in opt} == {"pantry", "glass", "over_fridge"}
    assert all(i["state"] == "missing" for i in opt) and missing(r) == []
    r = status("full", False, [cab("sink"), cab("tall", "tall_pantry"), cab("glass_wall"), cab("wall", "over_fridge")], [])
    assert {i["id"]: i["state"] for i in r["items"] if i["need"] == "optional"} == {"pantry": "placed", "glass": "placed", "over_fridge": "placed"}
