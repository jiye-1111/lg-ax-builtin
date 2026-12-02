"""기준 벽: 줄자로 잰 벽 길이로 집 전체 배율을 구한다. 순수 계산.

폰 라이다는 집 전체를 같은 비율로 크게·작게 잡는 일이 많다. 벽 하나를 재면 잰 길이 ÷ 스캔 길이를
집 전체 배율로 쓴다(스캔 1 m → 실제 1.7 m면 1.7배). 여러 벽을 재면 길이로 무게를 둔 평균.
규칙은 docs/specs/fit-rules.md '기준 벽'과 같아야 한다.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field


TWIN_M = 0.03          # 스캔 길이가 이 안쪽으로 같고 마주 보면 같은 길이의 맞은편 벽
TWIN_DEG = 3.0
MEASURED_BY = ("technician", "customer")
ESTIMATED_BY = "reference"


@dataclass
class Estimate:
    scale: float = 1.0
    lengths: dict[str, float] = field(default_factory=dict)  # 바로잡은 벽 {wall_id: 길이 m}. 잰 벽·도면 벽은 없다
    used: list[str] = field(default_factory=list)            # 배율에 쓴 잰 벽
    skipped: list[str] = field(default_factory=list)         # 스캔과 너무 달라 그 벽만 고친 벽


def is_measured(wall) -> bool:
    m = wall.measured
    return m is not None and m.length_m is not None and m.by in MEASURED_BY


def _facing(a, b) -> bool:
    """나란하고, 떨어져 있고, 서로 마주 보는 구간이 있다"""
    ax, ay = a.end[0] - a.start[0], a.end[1] - a.start[1]
    bx, by = b.end[0] - b.start[0], b.end[1] - b.start[1]
    la, lb = math.hypot(ax, ay), math.hypot(bx, by)
    if la < 1e-6 or lb < 1e-6:
        return False
    if abs(ax * by - ay * bx) / (la * lb) > math.sin(math.radians(TWIN_DEG)):
        return False
    ux, uy = ax / la, ay / la
    ts = sorted(((p[0] - a.start[0]) * ux + (p[1] - a.start[1]) * uy) for p in (b.start, b.end))
    apart = abs((b.start[0] - a.start[0]) * uy - (b.start[1] - a.start[1]) * ux)
    return apart > 0.05 and min(ts[1], la) - max(ts[0], 0.0) > 0.5 * min(la, lb)


CONFIRM_RATIO = 0.30   # 스캔과 이만큼 넘게 다르면 벽을 제대로 골랐는지 한 번 묻는다
REFUSE_RATIO = 3.0     # 세 배 넘게(또는 1/3 아래로) 다르면 받지 않는다
OUTLIER_RATIO = 0.05   # 잰 벽이 둘 이상일 때 배율 가운데값에서 이만큼 넘게 벗어난 벽은 그 벽만 고친다
SAME_RATIO = 0.0005    # 1 m에 0.5 mm보다 작게 다르면 배율 1로 본다


def needs_confirm(scan_m: float, measured_m: float) -> bool:
    return round(abs(measured_m / scan_m - 1), 6) > CONFIRM_RATIO


def refused(scan_m: float, measured_m: float) -> bool:
    r = measured_m / scan_m
    return r > REFUSE_RATIO or r < 1 / REFUSE_RATIO


def _refs(measured):
    """배율 가운데값에서 크게 벗어난 벽은 뺀다 (그 벽만 스캔이 잘못 잡았다)"""
    if len(measured) < 2:
        return list(measured)
    ratios = sorted(w.measured.length_m / w.scanned.length_m for w in measured)
    mid = ratios[(len(ratios) - 1) // 2]
    return [w for w in measured if abs(w.measured.length_m / w.scanned.length_m - mid) <= OUTLIER_RATIO * mid]


def estimate(walls, plan: bool = False) -> Estimate:
    """plan은 예전 호출과 맞추려고 받는다: 도면 집도 같은 비율을 쓴다"""
    out = Estimate()
    measured = [w for w in walls if is_measured(w)]
    refs = _refs(measured)
    out.used = [w.wall_id for w in refs]
    out.skipped = [w.wall_id for w in measured if w.wall_id not in out.used]
    if not refs:
        return out
    out.scale = round(sum(w.measured.length_m for w in refs) / sum(w.scanned.length_m for w in refs), 5)
    if abs(out.scale - 1) < SAME_RATIO:  # 줄자로도 못 가르는 차이: 스캔이 맞은 것
        out.scale = 1.0
    for w in walls:
        m = w.measured
        if m is not None and m.length_m is not None and m.by != ESTIMATED_BY:
            continue  # 잰 벽, 도면으로 맞춘 벽은 그대로
        L = w.scanned.length_m
        twin = next((r for r in refs if abs(r.scanned.length_m - L) <= TWIN_M and _facing(r, w)), None)
        out.lengths[w.wall_id] = round(twin.measured.length_m if twin else L * out.scale, 3)
    return out
