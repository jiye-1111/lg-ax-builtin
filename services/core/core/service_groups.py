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
        from .service import NotFound
        g = next((g for g in self._groups(self.get_project(pid)) if g["group_id"] == group_id), None)
        if not g:
            raise NotFound(f"그룹 없음: {group_id}")
        return self.move_many(pid, g["ids"], delta_xz, end_only, what="그룹")

    def move_many(self, pid: str, ids: list[str], delta_xz, end_only: bool = False, what: str = "고른 것") -> dict:
        """여러 개(그룹이든 Ctrl·Shift로 고른 것이든)를 같은 만큼. 하나라도 막히면 다 같이 그 자리에서 멈춘다."""
        from .service import Invalid, NotFound
        room, p = self.get_room(pid), self.get_project(pid)
        ids = list(dict.fromkeys(ids))
        pls = {x["placement_id"]: x for x in p["scene_state"]["placements"]}
        missing = [i for i in ids if i not in pls]
        if missing:
            raise NotFound(f"없는 가구: {', '.join(missing)}")
        if set(p["scene_state"].get("locked") or []) & set(ids):
            raise Invalid(f"{what} 안에 고정한 가구가 있어요. 고정을 풀어야 같이 옮길 수 있어요")
        members = [pls[i] for i in ids if pls[i].get("size_m")]
        movers, obs, delta = [body(x) for x in members], self._obstacles(room, p, ids), (float(delta_xz[0]), float(delta_xz[1]))
        if end_only and fits(movers, delta, obs):
            r = {"delta": list(delta), "hit": None, "by": None}
        else:
            r = sweep(movers, delta, obs)
        dx, dz = r["delta"]
        hit = self._thing(room, p, r["hit"]) if r["hit"] else None
        if abs(dx) > 1e-9 or abs(dz) > 1e-9:
            moving = set(ids)  # 정수기·하부장 둘 다 같이 옮기면 각자 한 번씩만 (따라가기로 두 번 옮기지 않게)
            for x in members:
                both = bool({x.get("host_of"), *(q["placement_id"] for q in pls.values() if q.get("host_of") == x["placement_id"])} & moving - {None})
                self.move_placement(pid, x["placement_id"], [x["center_xz"][0] + dx, x["center_xz"][1] + dz], None,
                                    snap=False, slot=False, check=False, carry=not both)
        out = self._rebuild(pid)
        out["moved_xz"] = [dx, dz]
        if hit:
            out["blocked"] = {**hit, "by": r["by"]}
        return out

    # ---- 가구 치우기: 모두 치우기 / 되돌리기 ----
    # 치우는 것: 스캔 가구 전부 + 놓은 꾸미기 가구(가구·수납·소품). 남기는 것: LG 가전, 벽·문·창·파티션(집 구조),
    # 빌트인 주방 맞춤장과 벽면 맞춤가구 세트, 가전에 딸린 장(host_of), 고정한 것.
    # 치운 것은 scene_state.cleared에 그대로 넣어 두었다가 되돌리기에서 같은 번호·색·그룹으로 돌려놓는다.
    CLEAR_KEEP = 10

    @staticmethod
    def _clearable(x: dict, locked: set) -> bool:
        sku = x.get("sku") or ""
        if not is_decor(sku) or x.get("placement_id") in locked or x.get("cab") or x.get("run") or x.get("host_of") or x.get("in_cab"):
            return False
        return (DECOR.get(sku[len(PREFIX):]) or {}).get("group") in {"furniture", "storage", "decor"}

    def clear_furniture(self, pid: str) -> dict:
        from .service import Invalid
        room, p = self.get_room(pid), self.get_project(pid)
        ss = p["scene_state"]
        locked = set(ss.get("locked") or [])
        # 가전이 올라앉은 장·아일랜드·스캔 가구는 남긴다 (치우면 가전이 바닥으로 떨어진다)
        hosts = {x["on"] for x in ss["placements"] if x.get("on") and not is_decor(x.get("sku") or "")}
        gone = [x for x in ss["placements"] if self._clearable(x, locked) and x["placement_id"] not in hosts]
        hs = self._hidden(p)
        objs = [o.object_id for o in room.objects if o.object_id not in hs and o.object_id not in locked and o.object_id not in hosts]
        if not gone and not objs:
            raise Invalid("치울 가구가 없어요")
        ids = {x["placement_id"] for x in gone}
        token = "c_" + secrets.token_hex(4)
        stash = {"token": token, "placements": gone, "objects": objs, "groups": [g for g in self._groups(p) if set(g["ids"]) & ids]}
        ss["cleared"] = (ss.get("cleared") or [])[-(self.CLEAR_KEEP - 1):] + [stash]
        ss["placements"] = [x for x in ss["placements"] if x["placement_id"] not in ids]
        hs.extend(objs)
        self._tidy_groups(p)
        self._rejudge_all(room, p)
        self._save_project(p)
        out = self._rebuild(pid)
        out["cleared"] = {"token": token, "placements": len(gone), "objects": len(objs)}
        return out

    def restore_cleared(self, pid: str, token: str) -> dict:
        from .service import NotFound
        room, p = self.get_room(pid), self.get_project(pid)
        ss = p["scene_state"]
        stash = next((c for c in ss.get("cleared") or [] if c["token"] == token), None)
        if not stash:
            raise NotFound(f"되돌릴 치우기 없음: {token}")
        have = {x["placement_id"] for x in ss["placements"]}
        ss["placements"].extend(x for x in stash["placements"] if x["placement_id"] not in have)
        ss["hidden_objects"] = [i for i in self._hidden(p) if i not in stash["objects"]]
        alive = {x["placement_id"] for x in ss["placements"]}
        taken = {i for g in self._groups(p) for i in g["ids"]}
        for g in stash["groups"]:
            ids = [i for i in g["ids"] if i in alive and i not in taken]
            if len(ids) >= 2 and not any(q["group_id"] == g["group_id"] for q in ss["groups"]):
                ss["groups"].append({"group_id": g["group_id"], "ids": ids})
        ss["cleared"] = [c for c in ss["cleared"] if c["token"] != token]
        self._rejudge_all(room, p)
        self._save_project(p)
        return self._rebuild(pid)
