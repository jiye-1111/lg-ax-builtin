"""가구 밀착·충돌 막기와 그룹 (docs/specs/collide.md).

- 옮기기(화면·하우니 모두 move_placement를 거친다)는 recommender.collide.sweep으로 경로를 검사해, 처음 닿는 자리에서 멈춘다.
  화면은 같은 계산(apps/web/js/collide.js)으로 끄는 동안 미리 멈추고, 서버는 저장할 때 다시 검사한다 → 저장 자리 = 미리 보기 자리.
- 그룹 = scene_state.groups [{group_id, ids}]. 형상을 합치지 않고 가구 id만 묶는다. 한 가구는 한 그룹에만.
  그룹 이동은 구성원 모두를 같은 만큼 옮기고, 하나라도 막히면 다 같이 그 자리에서 멈춘다 (일부만 저장되지 않게 한 번에 검사).
"""
from __future__ import annotations

import secrets

from recommender.collide import body, bodies_from, fits, sweep
from recommender.slot import DOOR_BACK_M as SLOT_HOSTS, slotable

from .decor import DECOR, PREFIX, is_decor, is_flat

OBJECT_KO = {"sofa": "소파", "table": "탁자", "chair": "의자", "bed": "침대", "storage": "수납장", "refrigerator": "냉장고",
             "stove": "가스레인지", "sink": "싱크대", "washerDryer": "세탁기", "oven": "오븐", "dishwasher": "식기세척기",
             "television": "TV", "toilet": "변기", "bathtub": "욕조", "fireplace": "벽난로", "stairs": "계단"}


def _gid() -> str:
    return "g_" + secrets.token_hex(4)


class GroupMixin:
    # ---- 충돌 ----
    def _prod(self, sku: str):
        try:
            return self.catalog.get(sku)
        except KeyError:
            return None

    def _obstacles(self, room, p: dict, movers: list[str]) -> list[dict]:
        pls = p["scene_state"]["placements"]
        me = [x for x in pls if x.get("placement_id") in movers]
        slot_in = any(not is_decor(x["sku"]) and (prod := self._prod(x["sku"])) is not None and slotable(prod) for x in me)
        return bodies_from(
            pls,
            [w.model_dump() for w in room.walls],
            [o.model_dump() for o in room.objects],
            movers,
            flat=sorted({x["sku"] for x in pls if is_flat(x.get("sku"))}),
            hidden=self._blocked_off(p),
            slot_hosts=list(SLOT_HOSTS) if slot_in else [],
            scan_hosts=[c["placement_id"] for c in p["scene_state"].get("scan_hosts") or []],
        )

    def _thing(self, room, p: dict, thing_id: str) -> dict:
        """막은 것의 종류와 이름 (화면·하우니 안내용)."""
        x = next((y for y in p["scene_state"]["placements"] if y.get("placement_id") == thing_id), None)
        if x:
            sku = x["sku"]
            if is_decor(sku):
                label = (DECOR.get(sku[len(PREFIX):]) or {}).get("label") or "가구"
            else:
                prod = self._prod(sku)
                label = prod.name if prod else sku
            return {"id": thing_id, "kind": "placement", "label": label}
        if any(w.wall_id == thing_id for w in room.walls):
            return {"id": thing_id, "kind": "wall", "label": "벽"}
        o = next((o for o in room.objects if o.object_id == thing_id), None)
        return {"id": thing_id, "kind": "object", "label": OBJECT_KO.get(getattr(o, "category", ""), "기존 가구")}

    def _sweep_move(self, room, p: dict, x: dict, to_xz, yaw: float, end_only: bool = False):
        """x를 지금 자리에서 to_xz로(방향 yaw) 옮길 때 갈 수 있는 자리와 막은 것.
        end_only: 화면이 끄는 동안 같은 계산으로 길을 이미 검사해 온 자리 → 도착 자리만 다시 본다
        (돌아서 온 길을 직선으로 다시 재면 저장 자리가 미리 보기와 달라진다). 도착 자리가 겹치면 직선 경로로 다시 잰다."""
        start = body({**x, "yaw_rad": yaw})
        delta = (to_xz[0] - start["xz"][0], to_xz[1] - start["xz"][1])
        obs = self._obstacles(room, p, [x["placement_id"]])
        if end_only and fits([start], delta, obs):
            return tuple(to_xz), None
        r = sweep([start], delta, obs)
        at = (start["xz"][0] + r["delta"][0], start["xz"][1] + r["delta"][1])
        return at, (self._thing(room, p, r["hit"]) if r["hit"] else None)

    # ---- 그룹 ----
    @staticmethod
    def _groups(p: dict) -> list[dict]:
        return p["scene_state"].setdefault("groups", [])

    @staticmethod
    def _tidy_groups(p: dict) -> None:
        """지운 가구는 그룹에서 빼고, 하나만 남은 그룹은 없앤다."""
        ss = p.get("scene_state") or {}
        if "groups" not in ss:
            return
        alive = {x.get("placement_id") for x in ss.get("placements") or []}
        out = []
        for g in ss["groups"]:
            ids = [i for i in g["ids"] if i in alive]
            if len(ids) >= 2:
                out.append({"group_id": g["group_id"], "ids": ids})
        ss["groups"] = out

    def create_group(self, pid: str, ids: list[str]) -> dict:
        from .service import Invalid  # 순환 import 피하기
        p = self.get_project(pid)
        alive = {x["placement_id"] for x in p["scene_state"]["placements"]}
        ids = list(dict.fromkeys(ids))
        missing = [i for i in ids if i not in alive]
        if missing:
            raise Invalid(f"없는 가구: {', '.join(missing)}")
        if len(ids) < 2:
            raise Invalid("그룹은 가구를 두 개 이상 골라야 만들 수 있어요")
        groups = [{**g, "ids": [i for i in g["ids"] if i not in ids]} for g in self._groups(p)]
        g = {"group_id": _gid(), "ids": ids}
        p["scene_state"]["groups"] = [x for x in groups if len(x["ids"]) >= 2] + [g]
        self._save_project(p)
        return {**self._rebuild(pid), "group": g}

    def ungroup(self, pid: str, group_id: str) -> dict:
        from .service import NotFound
        p = self.get_project(pid)
        groups = self._groups(p)
        if not any(g["group_id"] == group_id for g in groups):
            raise NotFound(f"그룹 없음: {group_id}")
        p["scene_state"]["groups"] = [g for g in groups if g["group_id"] != group_id]
        self._save_project(p)
        return self._rebuild(pid)

    def move_group(self, pid: str, group_id: str, delta_xz, end_only: bool = False) -> dict:
        """그룹을 delta만큼. 구성원 각자의 실제 형상으로 바깥 물체만 검사하고, 막히면 다 같이 멈춘다."""
        from .service import Invalid, NotFound
        room, p = self.get_room(pid), self.get_project(pid)
        g = next((g for g in self._groups(p) if g["group_id"] == group_id), None)
        if not g:
            raise NotFound(f"그룹 없음: {group_id}")
        locked = set(p["scene_state"].get("locked") or []) & set(g["ids"])
        if locked:
            raise Invalid("그룹 안에 고정한 가구가 있어요. 고정을 풀어야 같이 옮길 수 있어요")
        pls = {x["placement_id"]: x for x in p["scene_state"]["placements"]}
        members = [pls[i] for i in g["ids"] if i in pls and pls[i].get("size_m")]
        movers, obs, delta = [body(x) for x in members], self._obstacles(room, p, g["ids"]), (float(delta_xz[0]), float(delta_xz[1]))
        if end_only and fits(movers, delta, obs):
            r = {"delta": list(delta), "hit": None, "by": None}
        else:
            r = sweep(movers, delta, obs)
        dx, dz = r["delta"]
        hit = self._thing(room, p, r["hit"]) if r["hit"] else None
        if abs(dx) > 1e-9 or abs(dz) > 1e-9:
            for x in members:
                ids = set(g["ids"])  # 정수기·하부장 둘 다 그룹에 있으면 각자 한 번씩만 (따라가기로 두 번 옮기지 않게)
                both = bool({x.get("host_of"), *(q["placement_id"] for q in pls.values() if q.get("host_of") == x["placement_id"])} & ids - {None})
                self.move_placement(pid, x["placement_id"], [x["center_xz"][0] + dx, x["center_xz"][1] + dz], None,
                                    snap=False, slot=False, check=False, carry=not both)
        out = self._rebuild(pid)
        out["moved_xz"] = [dx, dz]
        if hit:
            out["blocked"] = {**hit, "by": r["by"]}
        return out
