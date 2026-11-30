"""방 나누기: 벽으로 닫힌 칸마다 방 하나. 벽 양쪽 면이 어느 방을 보는지도 정한다."""
from types import SimpleNamespace as W

from worker.rooms import find_rooms, name_rooms


def walls(*segs):
    return [W(wall_id=f"w{i + 1}", start=a, end=b) for i, (a, b) in enumerate(segs)]


BOX = [((0, 0), (8, 0)), ((8, 0), (8, 5)), ((8, 5), (0, 5)), ((0, 5), (0, 0))]


def test_one_room_owns_every_inside_face():
    rooms, sides = find_rooms(walls(*BOX))
    assert len(rooms) == 1 and abs(rooms[0]["area_m2"] - 40) < 1e-6
    rid = rooms[0]["room_id"]
    # 시계 반대로 도는 벽: 방은 벽 왼쪽에 있다
    assert all(sides[w] == {"left": [[0, 1, rid]], "right": []} for w in ("w1", "w2", "w3", "w4"))


def test_inner_wall_splits_into_two_rooms_and_each_face_looks_at_its_own_room():
    rooms, sides = find_rooms(walls(*BOX, ((3, 0), (3, 5))))  # 바깥벽 중간에 붙는 칸막이
    assert sorted(round(r["area_m2"]) for r in rooms) == [15, 25]
    small = next(r["room_id"] for r in rooms if round(r["area_m2"]) == 15)
    big = next(r["room_id"] for r in rooms if round(r["area_m2"]) == 25)
    assert sides["w5"] == {"left": [[0, 1, small]], "right": [[0, 1, big]]}  # (3,0)→(3,5): 왼쪽이 x<3
    assert sides["w1"]["left"] == [[0, 0.375, small], [0.375, 1, big]]   # 긴 바깥벽은 방마다 구간을 나눈다
    assert sides["w3"]["left"] == [[0, 0.625, big], [0.625, 1, small]]   # (8,5)→(0,5)
    assert sides["w4"]["left"] == [[0, 1, small]]


def test_room_ids_do_not_depend_on_wall_order():
    a, _ = find_rooms(walls(*BOX, ((3, 0), (3, 5))))
    b, _ = find_rooms(walls(((3, 5), (3, 0)), *BOX[::-1]))
    # 벽 번호가 바뀌면 id도 바뀌는 게 맞으니, 같은 번호로 순서만 섞어 본다
    ws = walls(*BOX, ((3, 0), (3, 5)))
    c, _ = find_rooms(ws[::-1])
    assert sorted(r["room_id"] for r in a) == sorted(r["room_id"] for r in c)
    assert len(b) == 2


def test_small_gaps_and_dangling_walls():
    ws = walls(((0, 0), (5, 0.04)), ((5.06, 0), (5, 3)), ((5, 3.05), (0, 3)), ((0.03, 3), (0, 0)), ((1, 1), (2, 1)))
    rooms, sides = find_rooms(ws)
    assert len(rooms) == 1 and abs(rooms[0]["area_m2"] - 15) < 0.5
    rid = rooms[0]["room_id"]
    assert sides["w5"] == {"left": [[0, 1, rid]], "right": [[0, 1, rid]]}  # 방 가운데 떠 있는 벽은 두 면 다 그 방


def test_open_walls_make_no_room():
    rooms, sides = find_rooms(walls(((0, 0), (5, 0)), ((5, 0), (5, 3))))
    assert rooms == [] and sides["w1"] == {"left": [], "right": []}


def test_names_come_from_what_is_inside():
    rooms, _ = find_rooms(walls(*BOX, ((3, 0), (3, 5)), ((3, 2.5), (8, 2.5))))
    things = [("bed", (1.5, 2.5)), ("sofa", (5, 1)), ("refrigerator", (5, 4))]
    names = {r["room_id"]: r["name"] for r in name_rooms(rooms, things)}
    at = lambda x, y: next(r["room_id"] for r in rooms if _inside((x, y), r["polygon"]))
    assert names[at(1.5, 2.5)] == "침실" and names[at(5, 1)] == "거실" and names[at(5, 4)] == "주방"


def test_unknown_rooms_get_plain_names_without_clashing():
    rooms, _ = find_rooms(walls(*BOX, ((3, 0), (3, 5)), ((6, 0), (6, 5))))
    names = sorted(r["name"] for r in name_rooms(rooms, [("bed", (1, 1)), ("bed", (7, 1))]))
    assert names == ["거실", "침실 1", "침실 2"]  # 단서가 없으면 가장 큰 방이 거실


def _inside(p, poly):
    x, y, c = p[0], p[1], False
    for (ax, ay), (bx, by) in zip(poly, poly[1:] + poly[:1]):
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            c = not c
    return c
