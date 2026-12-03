"""도면과 스캔이 다를 때 (지예, 2026-12-03): 도면은 뼈대, 스캔한 곳의 길이는 스캔.

- 5 cm 안쪽 차이는 묻지 않고 스캔에 맞춘다.
- 더 크게 다르면 스캔대로 먼저 맞추고 '다른 벽'으로 알린다. 도면대로를 고르면 도면 그대로.
- 스캔에만 있는 벽은 새로 달고, 스캔한 곳 안에 있는데 스캔에 없는 도면 벽은 뺀다.
- 옮긴 벽에 이어진 도면 벽은 따라 늘고 준다.
"""
import math

import pytest

from core.models import Opening, ScannedDims, Wall
from recommender.plandiff import QUIET_M, reconcile


def wall(wid, a, b, t=None):
    return Wall(wall_id=wid, start=a, end=b, thickness_m=t, scanned=ScannedDims(length_m=math.dist(a, b), height_m=2.4))


def plan_house(extra=()):
    """도면 집 0~8 × 0~4 (벽 두께 0.2, 중심선), x=5 칸막이. 왼쪽 방(안쪽 0.1~4.9 × 0.1~3.9)을 스캔했다."""
    ws = [wall("f1", (0, 0), (8, 0), 0.2), wall("f2", (8, 0), (8, 4), 0.2), wall("f3", (8, 4), (0, 4), 0.2),
          wall("f4", (0, 4), (0, 0), 0.2), wall("f5", (5, 0), (5, 4), 0.2)]
    return ws + list(extra)


def scan_room(x0=0.1, x1=4.9, y0=0.1, y1=3.9):
    return [wall("w1", (x0, y0), (x1, y0)), wall("w2", (x1, y0), (x1, y1)),
            wall("w3", (x1, y1), (x0, y1)), wall("w4", (x0, y1), (x0, y0))]


def floor(ws):
    return [w.start for w in ws]


def run(scan, plan=None, openings=(), choices=None):
    plan = plan or plan_house()
    return reconcile(scan, plan, list(openings), floor(scan), choices or {})


def by_id(ws):
    return {w.wall_id: w for w in ws}


def test_matching_scan_changes_nothing_and_asks_nothing():
    r = run(scan_room())
    assert r.diffs == []
    for w0, w1 in zip(plan_house(), r.walls):
        assert w1.start == pytest.approx(w0.start, abs=1e-3) and w1.end == pytest.approx(w0.end, abs=1e-3)


def test_small_difference_follows_the_scan_without_asking():
    r = run(scan_room(x0=0.13))           # 왼쪽 벽이 도면보다 3 cm 안쪽
    assert 0.03 < QUIET_M + 1e-9 and r.diffs == []
    w = by_id(r.walls)
    assert w["f4"].start[0] == pytest.approx(0.03, abs=1e-3)
    assert w["f1"].start == pytest.approx((0.03, 0), abs=1e-3)   # 이어진 아래 벽이 따라 준다


def test_big_difference_follows_the_scan_and_is_reported():
    r = run(scan_room(x0=0.5))            # 40 cm 안쪽
    assert len(r.diffs) == 1
    d = r.diffs[0]
    assert d["kind"] == "moved" and d["key"] == "f4" and d["cm"] == 40 and d["inward"] and d["pick"] == "scan"
    assert d["text"] == "스캔해 보니 이 벽이 도면보다 40cm 안쪽에 있어요"
    w = by_id(r.walls)
    assert w["f4"].start[0] == pytest.approx(0.4, abs=1e-3) and w["f4"].end[0] == pytest.approx(0.4, abs=1e-3)
    # 이어진 위·아래 바깥벽이 따라 줄어 모서리가 붙어 있다
    assert w["f1"].start == pytest.approx((0.4, 0), abs=1e-3)
    assert w["f3"].end == pytest.approx((0.4, 4), abs=1e-3)
    assert w["f1"].scanned.length_m == pytest.approx(7.6, abs=1e-3)


def test_choosing_the_plan_keeps_the_plan_wall():
    r = run(scan_room(x0=0.5), choices={"f4": "plan"})
    assert r.diffs[0]["pick"] == "plan"
    assert by_id(r.walls)["f4"].start[0] == pytest.approx(0.0, abs=1e-3)


def test_outward_difference_says_bakkat():
    plan = plan_house()
    plan[3] = wall("f4", (0.4, 4), (0.4, 0), 0.2)
    plan[0] = wall("f1", (0.4, 0), (8, 0), 0.2)
    plan[2] = wall("f3", (8, 4), (0.4, 4), 0.2)
    r = run(scan_room(), plan=plan)       # 스캔 벽이 도면보다 40 cm 바깥
    assert r.diffs[0]["text"] == "스캔해 보니 이 벽이 도면보다 40cm 바깥쪽에 있어요"
    assert not r.diffs[0]["inward"]


def test_wall_only_in_the_scan_is_added():
    r = run(scan_room(x1=2.9))            # 도면에는 x=5 칸막이뿐인데 스캔 방은 2.9에서 끝난다
    added = [d for d in r.diffs if d["kind"] == "added"]
    assert len(added) == 1 and added[0]["text"] == "도면에 없는 벽이 스캔에 있어요"
    new = by_id(r.walls)[added[0]["wall_id"]]
    assert new.start[0] == pytest.approx(new.end[0]) and 2.9 < new.start[0] < 3.1   # 스캔 면 바깥으로 두께 반
    assert by_id(run(scan_room(x1=2.9), choices={added[0]["key"]: "plan"}).walls).get(added[0]["wall_id"]) is None


def test_plan_wall_inside_the_scanned_room_is_removed():
    plan = plan_house(extra=[wall("f6", (2.5, 0), (2.5, 4), 0.1)])  # 스캔한 방 한가운데를 지나는 도면 벽
    r = run(scan_room(), plan=plan)
    gone = [d for d in r.diffs if d["kind"] == "removed"]
    assert [d["key"] for d in gone] == ["f6"] and gone[0]["text"] == "도면에 있는 벽이 스캔에는 없어요"
    assert gone[0]["line"] == [[2.5, 0], [2.5, 4]]
    assert "f6" not in by_id(r.walls)
    assert "f6" in by_id(run(scan_room(), plan=plan, choices={"f6": "plan"}).walls)


def test_door_on_a_moved_wall_stays_where_it_is():
    door = Opening(opening_id="d1", type="door", wall_id="f1", offset_m=1.0, width_m=0.9, height_m=2.1)
    r = run(scan_room(x0=0.5), openings=[door])
    d = next(o for o in r.openings if o.opening_id == "d1")
    assert d.offset_m == pytest.approx(0.6, abs=1e-3)    # 벽 시작이 0.4 옮겨져도 문은 x 1.0 그대로


def test_door_on_a_removed_wall_goes_with_it():
    plan = plan_house(extra=[wall("f6", (2.5, 0), (2.5, 4), 0.1)])
    door = Opening(opening_id="fd", type="door", wall_id="f6", offset_m=1.0, width_m=0.9, height_m=2.1)
    assert not run(scan_room(), plan=plan, openings=[door]).openings


def test_seen_span_marks_what_the_scan_actually_saw():
    w = by_id(run(scan_room()).walls)
    assert w["f2"].seen_m == (0.0, 0.0)                       # 오른쪽 방 바깥벽: 스캔이 못 봄
    a, b = w["f1"].seen_m                                       # 아래 바깥벽: 왼쪽 방 부분만
    assert a == pytest.approx(0.1, abs=0.01) and b == pytest.approx(4.9, abs=0.01)
    assert w["f5"].seen_m is not None and w["f5"].seen_m[1] - w["f5"].seen_m[0] > 3.5
