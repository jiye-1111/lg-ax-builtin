"""장 앞면의 문 앞면 위치와 손잡이 자리 (가전 문 열림 판정용).

apps/web/js/cabinet.js의 layout()이 3D로 그리는 문·손잡이와 같은 자리여야 한다 (tests/unit/test_fronts.py가 두 쪽을 견준다).
단위 mm, 장 좌표: x = 정면에서 봤을 때 오른쪽(+), 장 가운데 0 · z = 장 가운데 0, 앞으로 +.
"""
from __future__ import annotations

OVERHANG = 20      # 상판이 문 앞면보다 나온 길이
HANDLE_OUT = 30    # 손잡이가 문 앞면에서 나온 길이
HANDLE_L, HANDLE_T = 160, 12
GAP = 2
BASE_KINDS = frozenset({"sink", "drawer", "dishwasher"})                  # 예전 그림: 상판이 있는 하부장
NEW_KINDS = frozenset({"base", "wall", "tall", "glass_tall", "low", "low_wall", "corner", "island_storage", "tvwall", "oven_tall",
                       "cooktop_base", "hood_cab"})
COUNTER_KINDS = frozenset({"base", "cooktop_base", "corner"})
SIMPLE_NEW = frozenset({"base", "wall", "tall", "glass_tall", "low", "low_wall", "hood_cab"})   # 문·서랍이 한 칸으로 앞면 전체


def _p(c: dict, k: str):
    return (c.get("parts") or {}).get(k) or 0


def door_front_z(cfg: dict) -> float:
    """문 앞면 z (장 가운데 기준). 상판이 있는 하부장은 상판 끝에서 20 mm 안."""
    d, k = cfg["outer_mm"]["d"], cfg["kind"]
    if k in BASE_KINDS or k in COUNTER_KINDS:
        return d / 2 - OVERHANG
    return d / 2


def handles(cfg: dict) -> dict:
    """{"z": 문 앞면, "handles": [{"x0","x1","out"}], "known": 자리를 아는지}. 푸시(손잡이 없음)면 빈 목록."""
    W, k, par = cfg["outer_mm"]["w"], cfg["kind"], cfg.get("parts") or {}
    z = door_front_z(cfg)
    if (cfg.get("finish") or {}).get("handle") == "push":
        return {"z": z, "handles": [], "known": True}
    fx0 = -W / 2 + _p(cfg, "filler_l") + _p(cfg, "end_l") + 1
    fx1 = W / 2 - _p(cfg, "filler_r") - _p(cfg, "end_r") - 1
    out: list[tuple[float, float]] = []

    def vert(x):
        out.append((x - HANDLE_T / 2, x + HANDLE_T / 2))

    def horiz(x):
        out.append((x - HANDLE_L / 2, x + HANDLE_L / 2))

    if k in ("sink", "drawer", "pantry", "glass_wall"):
        if k == "drawer":
            horiz((fx0 + fx1) / 2)
        else:  # doors(): 한 짝이면 오른쪽 끝, 두 짝이면 가운데 쪽
            n = par.get("doors") or 1
            we = (fx1 - fx0) / n
            for i in range(n):
                a, b = fx0 + i * we + GAP / 2, fx0 + (i + 1) * we - GAP / 2
                vert(b - 40 if (n == 1 or i < n / 2) else a + 40)
    elif k in SIMPLE_NEW and not (k == "tall" and par.get("style") == "homecafe"):
        style = "door" if k in ("glass_tall", "hood_cab") else (par.get("style") or "door")
        if style == "open":
            pass
        elif style in ("drawer", "pullout", "flap"):
            horiz((fx0 + fx1) / 2)
        else:  # fronts(): 한 짝이면 경첩 반대편, 두 짝 이상이면 가운데 쪽
            n = par.get("doors") or 0
            n = n if n > 0 else (2 if fx1 - fx0 > 650 else 1)
            we = (fx1 - fx0) / n
            for i in range(n):
                a, b = fx0 + i * we + GAP / 2, fx0 + (i + 1) * we - GAP / 2
                side = ("l" if par.get("hinge") == "l" else "r") if n == 1 else ("l" if i < n / 2 else "r")
                vert(b - 40 if side == "l" else a + 40)
    else:
        return {"z": z, "handles": [], "known": False}
    return {"z": z, "handles": [{"x0": round(a, 1), "x1": round(b, 1), "out": HANDLE_OUT} for a, b in out], "known": True}
