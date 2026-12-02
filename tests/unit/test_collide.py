"""가구 밀착·충돌 막기 (docs/specs/collide.md) — 테스트 먼저.

좌표: 평면 (x, y) = 3D (x, z). yaw = 정면 방향. 폭 축 u = (sin yaw, -cos yaw), 깊이 축 v = (cos yaw, sin yaw).
UP(π/2)이면 정면이 +y, 폭 축이 +x.
"""
import json
import math
import shutil
import subprocess
from pathlib import Path

import pytest
from recommender.collide import EPS_M, bodies_from, body, penetration, sweep

ROOT = Path(__file__).resolve().parents[2]
UP = math.pi / 2


def cab(i, x, y=0.35, w=0.6, d=0.6, h=0.85, base=0.0, yaw=UP, **more):
    return {"placement_id": i, "sku": "decor:basecab", "center_xz": [x, y], "yaw_rad": yaw, "size_m": [w, h, d], "base_m": base, **more}


def b(i, x, y=0.35, w=0.6, d=0.6, y0=0.0, y1=0.85, yaw=UP):
    return {"id": i, "xz": [x, y], "yaw": yaw, "w": w, "d": d, "y0": y0, "y1": y1}


# ---- 겹침 크기 ----
def test_touching_sides_are_contact_not_overlap():
    pen, _ = penetration(b("a", 0.0), b("b", 0.6))
    assert pen == pytest.approx(0.0, abs=1e-9)
    assert pen <= EPS_M


def test_overlap_depth_and_normal_points_away_from_obstacle():
    pen, n = penetration(b("a", 0.5), b("b", 0.0))
    assert pen == pytest.approx(0.1)
    assert n[0] == pytest.approx(1.0) and n[1] == pytest.approx(0.0, abs=1e-9)


def test_upper_over_base_is_not_overlap():
    upper = b("u", 0.0, w=0.6, d=0.35, y0=1.45, y1=2.15)
    base = b("b", 0.0, y0=0.0, y1=0.85)
    pen, _ = penetration(upper, base)
    assert pen <= 0


def test_rotated_box_uses_real_shape():
    # 45° 돌린 장의 모서리가 옆 장 가까이 와도 실제로 안 닿으면 겹침이 아니다
    a = b("a", 0.0, yaw=UP + math.pi / 4)
    gap_x = 0.6 * math.sqrt(2) / 2 + 0.3 + 0.01
    pen, _ = penetration(a, b("b", gap_x))
    assert pen < 0


# ---- 밀어 붙이기 ----
def test_push_into_neighbour_stops_flush():
    r = sweep([b("a", 0.0)], (0.5, 0.0), [b("b", 0.7)])
    assert r["hit"] == "b"
    assert r["delta"][0] == pytest.approx(0.1, abs=1e-4)  # 0.0 → 0.1: 옆면이 딱 맞닿는다
    assert r["delta"][1] == pytest.approx(0.0, abs=1e-6)


def test_fast_drag_does_not_tunnel_through():
    # 한 번에 3 m를 끌어도 가운데 장을 건너뛰지 않는다
    r = sweep([b("a", 0.0)], (3.0, 0.0), [b("b", 1.0)])
    assert r["hit"] == "b"
    assert r["delta"][0] == pytest.approx(0.4, abs=1e-4)


def test_slide_along_contact_face():
    # 옆 장에 붙은 채 대각선으로 밀면 맞닿은 면을 따라 앞뒤로만 움직인다
    r = sweep([b("a", 0.0)], (0.2, 0.3), [b("b", 0.6)])
    assert r["hit"] == "b"
    assert r["delta"][0] == pytest.approx(0.0, abs=1e-4)
    assert r["delta"][1] == pytest.approx(0.3, abs=1e-4)


def test_pull_away_is_free():
    r = sweep([b("a", 0.0)], (-0.5, 0.0), [b("b", 0.6)])
    assert r["hit"] is None
    assert r["delta"] == pytest.approx([-0.5, 0.0])


def test_already_overlapping_can_be_pulled_out_not_pushed_deeper():
    stuck = [b("b", 0.5)]  # 예전에 겹친 채 저장된 장
    out = sweep([b("a", 0.0)], (-0.3, 0.0), stuck)
    assert out["hit"] is None and out["delta"][0] == pytest.approx(-0.3)
    deeper = sweep([b("a", 0.0)], (0.2, 0.0), stuck)
    assert deeper["hit"] == "b" and deeper["delta"][0] == pytest.approx(0.0, abs=1e-4)


def test_upper_cabinet_slides_over_base_cabinets():
    upper = b("u", 0.0, d=0.35, y=0.225, y0=1.45, y1=2.15)
    r = sweep([upper], (1.5, 0.0), [b("b1", 0.6), b("b2", 1.2)])
    assert r["hit"] is None and r["delta"][0] == pytest.approx(1.5)


def test_wall_stops_cabinet():
    wall = bodies_from([], [{"wall_id": "w1", "start": [2.0, -1.0], "end": [2.0, 3.0], "thickness_m": 0.1}], [], [])
    r = sweep([b("a", 0.0)], (3.0, 0.0), wall)
    assert r["hit"] == "w1"
    assert r["delta"][0] == pytest.approx(2.0 - 0.05 - 0.3, abs=1e-4)


# ---- 그룹 ----
def test_group_stops_as_one_when_any_member_hits():
    members = [b("a", 0.0), b("b", 0.6), b("c", 1.2)]  # 서로 맞닿은 세 장
    r = sweep(members, (2.0, 0.0), [b("x", 2.4, y=0.35)])
    assert r["hit"] == "x"
    assert r["delta"][0] == pytest.approx(0.6, abs=1e-4)  # 맨 오른쪽 장 c(1.2)가 x(2.4)에 닿는 자리
    assert r["by"] == "c"


def test_group_members_touching_each_other_are_not_obstacles():
    pls = [cab("a", 0.0), cab("b", 0.6), cab("c", 1.2)]
    obs = bodies_from(pls, [], [], ["a", "b", "c"])
    assert obs == []


# ---- 무엇을 장애물로 보나 ----
def test_bodies_skip_related_and_inside_items():
    pls = [
        cab("isl", 0.0),
        {"placement_id": "mw", "sku": "LG-MW", "center_xz": [0.0, 0.35], "yaw_rad": UP, "size_m": [0.5, 0.3, 0.4], "base_m": 0.85, "on": "isl"},
        {"placement_id": "fr", "sku": "LG-FR", "center_xz": [3.0, 0.35], "yaw_rad": UP, "size_m": [0.9, 1.8, 0.7], "in_cab": "fc"},
        {"placement_id": "rug", "sku": "decor:rug", "center_xz": [5.0, 3.0], "yaw_rad": UP, "size_m": [2.0, 0.01, 1.4]},
        cab("other", 1.0),
    ]
    ids = {x["id"] for x in bodies_from(pls, [], [], ["isl"], flat=["decor:rug"])}
    assert ids == {"other"}  # 올려 둔 전자레인지(같이 움직임)·장 속 냉장고·러그는 빼고


def test_slot_in_appliance_skips_cabinet_hosts():
    pls = [cab("base", 1.0), {"placement_id": "dw", "sku": "LG-DW", "center_xz": [0, 0.35], "yaw_rad": UP, "size_m": [0.6, 0.8, 0.57]}]
    assert [x["id"] for x in bodies_from(pls, [], [], ["dw"], slot_hosts=["decor:basecab"])] == []
    assert [x["id"] for x in bodies_from(pls, [], [], ["dw"])] == ["base"]


def test_scanned_objects_hidden_walls_and_objects():
    walls = [{"wall_id": "w1", "start": [0, 0], "end": [4, 0], "thickness_m": 0.1},
             {"wall_id": "w2", "start": [4, 0], "end": [4, 4], "thickness_m": 0.1}]
    objs = [{"object_id": "o1", "category": "table", "position": [2.0, 0.375, 2.0], "yaw_rad": 0.0, "bbox_m": {"w": 1.2, "h": 0.75, "d": 0.8}},
            {"object_id": "o2", "category": "sofa", "position": [1.0, 0.4, 3.0], "yaw_rad": 0.0, "bbox_m": {"w": 2.0, "h": 0.8, "d": 0.9}}]
    got = bodies_from([], walls, objs, [], hidden=["w2", "o2"])
    assert sorted(x["id"] for x in got) == ["o1", "w1"]
    o1 = next(x for x in got if x["id"] == "o1")
    # 스캔 가구는 폭이 3D x축(yaw 0): 판정 상자로 바꾸면 폭 축 u = (1, 0)
    u = (math.sin(o1["yaw"]), -math.cos(o1["yaw"]))
    assert u[0] == pytest.approx(1.0) and o1["w"] == 1.2 and o1["y0"] == pytest.approx(0.0)


def test_body_of_hung_placement_uses_base_height():
    x = body({"placement_id": "u", "center_xz": [0, 0], "yaw_rad": UP, "size_m": [0.6, 0.7, 0.35], "base_m": 1.45, "hung": True})
    assert (x["y0"], x["y1"]) == pytest.approx((1.45, 2.15))


# ---- 화면(JS)과 서버(Python)가 같은 답을 내는지 ----
CASES = [
    {"movers": [b("a", 0.0)], "delta": [0.5, 0.0], "obs": [b("b", 0.7)]},
    {"movers": [b("a", 0.0)], "delta": [3.0, 0.0], "obs": [b("b", 1.0)]},
    {"movers": [b("a", 0.0)], "delta": [0.2, 0.3], "obs": [b("b", 0.6)]},
    {"movers": [b("a", 0.0)], "delta": [0.2, 0.0], "obs": [b("b", 0.5)]},
    {"movers": [b("a", 0.0), b("b", 0.6), b("c", 1.2)], "delta": [2.0, 0.1], "obs": [b("x", 2.4)]},
    {"movers": [b("a", 0.0, yaw=UP + 0.6)], "delta": [1.5, -0.4], "obs": [b("x", 1.2, y=0.1, yaw=0.3)]},
    {"movers": [b("u", 0.0, d=0.35, y0=1.45, y1=2.15)], "delta": [1.5, 0.0], "obs": [b("b1", 0.6), b("b2", 1.2)]},
]
JS = """
import { sweep } from "%s";
const cases = JSON.parse(process.argv[2]);
console.log(JSON.stringify(cases.map((c) => sweep(c.movers, c.delta, c.obs))));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node가 없어요")
def test_js_and_python_agree(tmp_path):
    js = tmp_path / "c.mjs"
    js.write_text(JS % (ROOT / "apps/web/js/collide.js").as_uri(), encoding="utf-8")
    got = json.loads(subprocess.run(["node", str(js), json.dumps(CASES)], capture_output=True, text=True, check=True).stdout)
    for c, g in zip(CASES, got):
        mine = sweep(c["movers"], tuple(c["delta"]), c["obs"])
        assert g["hit"] == mine["hit"]
        assert g["by"] == mine["by"]
        assert g["delta"] == pytest.approx(mine["delta"], abs=1e-6)


BODIES_JS = """
import { bodiesFrom } from "%s";
const c = JSON.parse(process.argv[2]);
console.log(JSON.stringify(bodiesFrom(c.pls, c.walls, c.objs, c.movers, c.opts)));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node가 없어요")
def test_js_and_python_pick_same_obstacles(tmp_path):
    c = {
        "pls": [cab("a", 0.0), cab("b", 0.6, on=None), cab("c", 1.2, in_cab="k"),
                {"placement_id": "mw", "sku": "LG-MW", "center_xz": [0.0, 0.35], "yaw_rad": UP, "size_m": [0.5, 0.3, 0.4], "base_m": 0.85, "on": "a"},
                {"placement_id": "rug", "sku": "decor:rug", "center_xz": [5.0, 3.0], "yaw_rad": UP, "size_m": [2.0, 0.01, 1.4]}],
        "walls": [{"wall_id": "w1", "start": [0, 0], "end": [4, 0], "thickness_m": 0.1}, {"wall_id": "w2", "start": [4, 0], "end": [4, 4]}],
        "objs": [{"object_id": "o1", "category": "table", "position": [2.0, 0.375, 2.0], "yaw_rad": 0.4, "bbox_m": {"w": 1.2, "h": 0.75, "d": 0.8}}],
        "movers": ["a"],
        "opts": {"flat": ["decor:rug"], "hidden": [], "slot_hosts": [], "scan_hosts": []},
    }
    js = tmp_path / "b.mjs"
    js.write_text(BODIES_JS % (ROOT / "apps/web/js/collide.js").as_uri(), encoding="utf-8")
    got = json.loads(subprocess.run(["node", str(js), json.dumps(c)], capture_output=True, text=True, check=True).stdout)
    mine = bodies_from(c["pls"], c["walls"], c["objs"], c["movers"], **c["opts"])
    assert [g["id"] for g in got] == [m["id"] for m in mine]
    for g, m in zip(got, mine):
        for k in ("w", "d", "y0", "y1", "yaw"):
            assert g[k] == pytest.approx(m[k], abs=1e-9), (g["id"], k)
        assert g["xz"] == pytest.approx(m["xz"])


def test_stop_against_slanted_wall_is_not_a_wall_hit_for_fit_check():
    # 스캔 벽은 조금 비스듬하다. 밀어 붙여 멈춘 자리를 판정(pose.overlaps)도 '벽 뚫음'으로 보지 않아야 한다
    from core.models import Wall
    from recommender.pose import overlaps, rect, wall_rect
    wl = {"wall_id": "w8", "start": [-5.7773, -6.7348], "end": [-5.4273, 4.1268], "thickness_m": 0.16}
    me = b("d", -3.8, y=0.0)
    r = sweep([me], (-6.0, 0.1), bodies_from([], [wl], [], []))
    assert r["hit"] == "w8"
    c = (me["xz"][0] + r["delta"][0], me["xz"][1] + r["delta"][1])
    w = Wall.model_validate({**wl, "scanned": {"length_m": 10.87, "height_m": 2.4}})
    assert not overlaps(rect(c, UP - math.pi / 2, 0.6, 0.6), wall_rect(w))
