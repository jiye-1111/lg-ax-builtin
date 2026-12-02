"""잰 벽을 기준으로 집 전체 배율을 구한다 (docs/specs/fit-rules.md '기준 벽').

지예(2026-12-02): 스캔 1 m인 벽을 재 보니 1.7 m면, 그 비율(1.7)로 집 전체를 바로잡는다. 여러 벽을 재면 평균.
"""
import pytest

from core.models import MeasuredDims, ScannedDims, Wall
from recommender.reference import estimate, needs_confirm, refused


def wall(wid, start, end, measured=None, by="customer", scan=None):
    import math
    L = scan if scan is not None else math.dist(start, end)
    m = MeasuredDims(length_m=measured, by=by) if measured is not None else None
    return Wall(wall_id=wid, start=start, end=end, scanned=ScannedDims(length_m=L, height_m=2.4), measured=m)


def rect(w=5.0, d=4.0, **measured):
    """w1 아래, w2 오른쪽, w3 위, w4 왼쪽"""
    pts = {"w1": ((0, 0), (w, 0)), "w2": ((w, 0), (w, d)), "w3": ((w, d), (0, d)), "w4": ((0, d), (0, 0))}
    return [wall(k, a, b, measured.get(k)) for k, (a, b) in pts.items()]


def test_nothing_measured_gives_nothing():
    e = estimate(rect())
    assert e.lengths == {} and e.used == [] and e.scale == 1.0


def test_one_wall_sets_the_ratio_for_the_whole_house():
    e = estimate(rect(w1=5.05))
    assert e.used == ["w1"] and e.scale == pytest.approx(1.01)
    assert e.lengths["w2"] == pytest.approx(4.04, abs=1e-3)
    assert "w1" not in e.lengths  # 잰 벽은 잰 값 그대로


def test_big_difference_still_scales_everything():
    # 스캔 1 m → 실제 1.7 m: 그 비율 그대로
    walls = [wall("a", (0, 0), (1, 0), measured=1.7), wall("b", (1, 0), (1, 3))]
    e = estimate(walls)
    assert e.scale == pytest.approx(1.7) and e.lengths["b"] == pytest.approx(5.1)


def test_more_measured_walls_are_averaged_by_length():
    e = estimate(rect(w1=5.05, w2=4.08))
    assert set(e.used) == {"w1", "w2"}
    assert e.scale == pytest.approx((5.05 + 4.08) / 9, abs=1e-4)


def test_one_wall_far_off_from_the_rest_fixes_only_that_wall():
    # 세 벽 중 하나만 크게 다르면 그 벽을 스캔이 잘못 잡은 것: 배율에는 쓰지 않는다
    e = estimate(rect(w1=5.05, w2=4.04, w3=5.6))
    assert e.skipped == ["w3"] and set(e.used) == {"w1", "w2"}
    assert e.scale == pytest.approx(1.01, abs=1e-4)


def test_opposite_wall_takes_the_measured_length():
    e = estimate(rect(w1=5.05))
    assert e.lengths["w3"] == pytest.approx(5.05)


def test_floorplan_and_old_estimates_are_not_measurements():
    walls = rect()
    walls[0].measured = MeasuredDims(length_m=5.05, by="floorplan")
    walls[1].measured = MeasuredDims(length_m=4.2, by="reference")
    e = estimate(walls)
    assert e.used == [] and e.lengths == {}


def test_floorplan_wall_keeps_its_plan_length():
    walls = rect(w1=5.05)
    walls[1].measured = MeasuredDims(length_m=4.0, by="floorplan")
    e = estimate(walls)
    assert "w2" not in e.lengths and "w4" in e.lengths


def test_plan_home_uses_the_same_ratio():
    e = estimate(rect(w1=5.6), plan=True)
    assert e.scale == pytest.approx(1.12) and e.lengths["w2"] == pytest.approx(4.48, abs=1e-3)


def test_more_than_30_percent_asks_once_and_3x_is_refused():
    assert not needs_confirm(5.0, 5.05) and not needs_confirm(1.0, 1.3)
    assert needs_confirm(1.0, 1.7) and needs_confirm(1.0, 0.6)
    assert refused(1.0, 3.5) and refused(1.0, 0.3) and not refused(1.0, 1.7)
