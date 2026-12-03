"""스캔한 부분이 도면의 어디인지 찾는 계산 (docs/specs/fit-rules.md '도면에 겹쳐 맞추기')."""
import math

import pytest

from core.models import Room, ScannedDims, Wall
from worker.plan_place import Place, place


def W(wid, a, b, t=None):
    return Wall(wall_id=wid, start=a, end=b, thickness_m=t, scanned=ScannedDims(length_m=math.dist(a, b), height_m=2.4))


def plan_home(k=1.0):
    """9 × 6 m 집(바깥벽 중심선, 두께 0.2). x=4 칸막이(0.1)로 왼쪽 방 A, 오른쪽은 y=3 칸막이로 B(위)·C(아래).
    A 안에는 붙박이장 벽 (0, 2) → (1.2, 2)이 있어 A는 위아래가 다르다. k: 도면 축척을 잘못 읽은 배율"""
    s = lambda p: (p[0] * k, p[1] * k)
    walls = [((0, 0), (9, 0), 0.2), ((9, 0), (9, 6), 0.2), ((9, 6), (0, 6), 0.2), ((0, 6), (0, 0), 0.2),
             ((4, 0), (4, 6), 0.1), ((4, 3), (9, 3), 0.1), ((0, 2), (1.2, 2), 0.1)]
    return Room(source="floorplan_image", walls=[W(f"w{i}", s(a), s(b), t * k) for i, (a, b, t) in enumerate(walls, 1)])


def room_a():
    """A 방을 안쪽 면으로 스캔한 벽 (도면 좌표 그대로). 붙박이장 벽은 아래쪽 면만 잡혔다"""
    pts = [(0.1, 0.1), (3.95, 0.1), (3.95, 5.9), (0.1, 5.9)]
    walls = [W(f"s{i}", pts[i], pts[(i + 1) % 4]) for i in range(4)]
    walls.append(W("s5", (0.1, 2.05), (1.2, 2.05)))
    return walls


def moved(walls, deg, t):
    """도면 좌표의 벽을 스캔 앱 좌표로 옮긴다 (돌리고 옮기기)"""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    f = lambda p: (round(c * p[0] - s * p[1] + t[0], 4), round(s * p[0] + c * p[1] + t[1], 4))
    return [W(w.wall_id, f(w.start), f(w.end)) for w in walls]


def apply(pl: Place, p):
    c, s = math.cos(math.radians(pl.rot_deg)), math.sin(math.radians(pl.rot_deg))
    return (pl.scale * (c * p[0] - s * p[1]) + pl.tx, pl.scale * (s * p[0] + c * p[1]) + pl.ty)


def off(pl, scan, truth):
    return max(math.dist(apply(pl, q), p) for w, tw in zip(scan, truth) for q, p in ((w.start, tw.start), (w.end, tw.end)))


@pytest.mark.parametrize("deg", [0, 90, 180, 270, 33])
def test_finds_the_scanned_room_in_the_whole_plan(deg):
    truth = room_a()
    scan = moved(truth, deg, (7.3, -2.1))
    pl = place(scan, plan_home(), free_scale=False)
    assert pl.found
    assert off(pl, scan, truth) < 0.03
    assert pl.scale == pytest.approx(1.0, abs=0.01)


def test_plan_read_at_the_wrong_scale_gets_the_scale_from_the_scan():
    # 치수가 없어 방문 폭으로 어림한 도면이 15% 크게 읽혔다 → 스캔을 1.15배 해야 도면에 겹친다
    truth = room_a()
    scan = moved(truth, 90, (2, 2))
    pl = place(scan, plan_home(1.15), free_scale=True)
    assert pl.found and pl.scale == pytest.approx(1.15, abs=0.02)
    assert off(pl, scan, [W(w.wall_id, (w.start[0] * 1.15, w.start[1] * 1.15), (w.end[0] * 1.15, w.end[1] * 1.15)) for w in truth]) < 0.05


def test_scan_that_is_not_in_the_plan_is_not_found():
    scan = [W("s1", (0, 0), (2.3, 0)), W("s2", (2.3, 0), (2.3, 1.1)), W("s3", (2.3, 1.1), (0.7, 2.9)),
            W("s4", (0.7, 2.9), (0, 2.9)), W("s5", (0, 2.9), (0, 0))]
    pl = place(scan, plan_home(), free_scale=False)
    assert not pl.found


def test_place_round_trips_as_a_dict():
    pl = place(moved(room_a(), 90, (1, 1)), plan_home(), free_scale=False)
    assert Place(**pl.as_dict()) == pl


def test_does_not_stretch_onto_the_far_face_of_a_thin_wall():
    # 스캔이 2 cm 짧게 잡힌 A 방: 칸막이(두께 0.1) 이쪽 면 3.95에 붙어야지, 건너편 면 4.05까지 늘이면 안 된다
    pts = [(0.1, 0.1), (3.93, 0.1), (3.93, 5.9), (0.1, 5.9)]
    truth = [W(f"s{i}", pts[i], pts[(i + 1) % 4]) for i in range(4)] + [W("s5", (0.1, 2.05), (1.2, 2.05))]
    scan = moved(truth, 90, (3, 3))
    pl = place(scan, plan_home(), free_scale=False)
    right = apply(pl, scan[1].start)[0]
    assert pl.found and abs(pl.scale - 1) < 0.01
    assert right < 4.0, right


def test_doors_break_the_tie_of_a_plain_rectangle_room():
    # 네모난 방은 180° 돌려도 벽이 똑같이 겹친다 → 문이 도면 문과 겹치는 쪽을 고른다
    from core.models import Opening
    pts = [(0.1, 0.1), (3.95, 0.1), (3.95, 5.9), (0.1, 5.9)]
    truth = [W(f"s{i}", pts[i], pts[(i + 1) % 4]) for i in range(4)]
    plan = plan_home()
    plan.walls.pop()  # 붙박이장 벽을 빼서 A 방을 위아래 같은 네모로
    # 도면: A 방 아래 바깥벽(w1, (0,0)→(9,0))에 문 x 1.0~1.9
    plan = plan.model_copy(update={"openings": [Opening(opening_id="d1", type="door", wall_id="w1", offset_m=1.0, width_m=0.9, height_m=2.1)]})
    scan_door = [Opening(opening_id="d1", type="door", wall_id="s0", offset_m=0.9, width_m=0.9, height_m=2.1)]
    for deg in (0, 180):
        scan = moved(truth, deg, (5, 5))
        pl = place(scan, plan, free_scale=False, scan_openings=scan_door)
        assert off(pl, scan, truth) < 0.03, deg


@pytest.mark.parametrize("gap", [0.2, 0.3, 0.5])
def test_finds_the_room_even_when_one_wall_differs_from_the_plan(gap):
    # 도면과 스캔이 다를 때 (지예, 2026-12-03): 오른쪽 벽이 도면보다 gap만큼 안쪽이어도 자리는 찾는다.
    # 다른 벽은 plandiff가 맞추고 알린다.
    truth = room_a()
    truth[1] = W("s1", (3.95 - gap, 0.1), (3.95 - gap, 5.9))
    truth[0] = W("s0", (0.1, 0.1), (3.95 - gap, 0.1))
    truth[2] = W("s2", (3.95 - gap, 5.9), (0.1, 5.9))
    scan = moved(truth, 90, (7.3, -2.1))
    pl = place(scan, plan_home(), free_scale=False)
    assert pl.found and pl.fit < 0.8
    good = [w for w in range(len(scan)) if w != 1]
    assert off(pl, [scan[i] for i in good], [truth[i] for i in good]) < 0.05
    assert pl.scale == pytest.approx(1.0, abs=0.01)
