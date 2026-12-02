"""스캔 평면을 도면에 겹쳐 직접 맞춘 결과로 벽 길이를 고치는 계산 (docs/specs/fit-rules.md '도면에 겹쳐 맞추기')."""
import math

import pytest

from core.models import ScannedDims, Wall
from recommender.planfit import MAX_SHIFT_M, PlanFitError, fit_lengths


def wall(wid, start, end):
    return Wall(wall_id=wid, start=start, end=end, scanned=ScannedDims(length_m=math.dist(start, end), height_m=2.4))


def rect(w=5.0, d=4.0):
    """w1 아래, w2 오른쪽, w3 위, w4 왼쪽 (반시계). 왼쪽 법선은 방 안쪽"""
    pts = {"w1": ((0, 0), (w, 0)), "w2": ((w, 0), (w, d)), "w3": ((w, d), (0, d)), "w4": ((0, d), (0, 0))}
    return [wall(k, a, b) for k, (a, b) in pts.items()]


def test_no_shift_keeps_every_length():
    assert fit_lengths(rect(), {}) == {}


def test_moving_one_wall_stretches_its_two_neighbours():
    # 오른쪽 벽(w2)을 바깥으로 5 cm 밀면(안쪽 법선 반대) 아래·위 벽이 5 cm 길어지고 w2 자신은 그대로
    out = fit_lengths(rect(), {"w2": -0.05})
    assert out == {"w1": pytest.approx(5.05), "w3": pytest.approx(5.05)}


def test_moving_opposite_walls_inwards_shortens_the_cross_walls():
    out = fit_lengths(rect(), {"w1": 0.02, "w3": 0.03})
    assert out["w2"] == pytest.approx(3.95) and out["w4"] == pytest.approx(3.95)
    assert "w1" not in out and "w3" not in out


def test_free_end_just_slides_with_the_wall():
    # 끝이 다른 벽에 붙지 않은 벽(칸막이)은 옮겨도 길이가 그대로다
    walls = rect() + [wall("w5", (2, 0), (2, 1.5))]
    out = fit_lengths(walls, {"w5": 0.1})
    assert "w5" not in out
    # 칸막이는 w1 가운데에 닿을 뿐 끝끼리 붙은 게 아니라 w1 길이도 그대로
    assert "w1" not in out


def test_scanned_length_is_the_base_not_the_drawn_line():
    # 스캔 길이가 그린 선과 조금 달라도 고친 길이는 스캔 길이 기준 비율로 낸다
    walls = rect()
    walls[0] = walls[0].model_copy(update={"scanned": ScannedDims(length_m=5.02, height_m=2.4)})
    out = fit_lengths(walls, {"w2": -0.05})
    assert out["w1"] == pytest.approx(5.02 * 5.05 / 5.0)


def test_rejects_unknown_wall_and_too_big_shift():
    with pytest.raises(PlanFitError):
        fit_lengths(rect(), {"w9": 0.01})
    with pytest.raises(PlanFitError):
        fit_lengths(rect(), {"w1": MAX_SHIFT_M + 0.01})
    with pytest.raises(PlanFitError):
        fit_lengths(rect(), {}, scale=1.5)


def test_tiny_changes_are_not_reported():
    assert fit_lengths(rect(), {"w2": -0.001}) == {}


# ---------- 도면 벽 면에 붙이기 ----------
from recommender.planfit import SNAP_M, snap_shifts  # noqa: E402


def plan_box(w=5.2, d=4.2, t=0.2):
    """중심선 사각형 (두께 0.2) → 안쪽 면은 0.1 m 안쪽"""
    pts = [(0, 0), (w, 0), (w, d), (0, d)]
    return [Wall(wall_id=f"p{i}", start=pts[i], end=pts[(i + 1) % 4], thickness_m=t,
                 scanned=ScannedDims(length_m=math.dist(pts[i], pts[(i + 1) % 4]), height_m=2.4)) for i in range(4)]


def test_scan_walls_snap_onto_the_inner_faces_of_the_plan():
    # 안쪽 면은 0.1~5.1 × 0.1~4.1 (5.0 × 4.0). 스캔은 오른쪽 벽만 4 cm 안쪽으로 잡혔다 (4.96 m)
    scan = [wall("w1", (0.1, 0.1), (5.06, 0.1)), wall("w2", (5.06, 0.1), (5.06, 4.1)),
            wall("w3", (5.06, 4.1), (0.1, 4.1)), wall("w4", (0.1, 4.1), (0.1, 0.1))]
    shifts = snap_shifts(scan, plan_box(), 0, 1, 0, 0)
    assert shifts == {"w2": pytest.approx(-0.04, abs=1e-6)}
    assert fit_lengths(scan, shifts) == {"w1": pytest.approx(5.0, abs=1e-3), "w3": pytest.approx(5.0, abs=1e-3)}


def test_snap_works_through_the_place_transform():
    # 같은 스캔을 90° 돌려 (3, 1)로 옮긴 좌표계에 있다 → 자리(돌리기·옮기기)를 거꾸로 풀어 같은 결과
    def f(p):
        return (round(-p[1] + 3, 6), round(p[0] + 1, 6))  # 스캔 = R(90)·도면 + (3, 1)
    raw = [((0.1, 0.1), (5.06, 0.1)), ((5.06, 0.1), (5.06, 4.1)), ((5.06, 4.1), (0.1, 4.1)), ((0.1, 4.1), (0.1, 0.1))]
    scan = [wall(f"w{i}", f(a), f(b)) for i, (a, b) in enumerate(raw, 1)]
    # 도면 = R(-90)·(스캔 − (3, 1)) → rot -90, t = R(-90)·(−3, −1) = (−1, 3)
    shifts = snap_shifts(scan, plan_box(), -90, 1, -1, 3)
    assert shifts == {"w2": pytest.approx(-0.04, abs=1e-6)}


def test_walls_far_from_any_plan_face_are_left_alone():
    scan = [wall("w1", (0.1, 0.1 + SNAP_M + 0.05), (5.1, 0.1 + SNAP_M + 0.05))]
    assert snap_shifts(scan, plan_box(), 0, 1, 0, 0) == {}


def test_plan_scale_turns_into_real_lengths():
    # 스캔이 2% 작게 잡혔다: 도면에 놓으려면 1.02배 → 고친 길이도 1.02배
    out = fit_lengths(rect(), {}, scale=1.02)
    assert out["w1"] == pytest.approx(5.1) and out["w2"] == pytest.approx(4.08)
