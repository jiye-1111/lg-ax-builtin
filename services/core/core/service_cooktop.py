"""인덕션과 후드 (docs/specs/cooktop-hood.md).

- 인덕션마다 후드 '후보'를 하나씩 계산해 scene_state.cooktops에 적는다. 후보는 놓은 물건이 아니다 (미리 보기만).
- '후드 추가'로 확정한 후드(배치 필드 over = 인덕션 id)는 인덕션을 옮겨도 그 자리에 남고, 맞는지만 다시 본다.
- 판정은 recommender.cooktop_install이 한다. 여기서는 장면에서 잰 값(벽까지 거리, 유리 윗면, 후드 자리)만 모아 넘긴다.
"""
from __future__ import annotations

import math

from recommender import cooktop_install as ci
from recommender.mount import hang
from recommender.pose import HOOD_GAP_M, MOUNT_SKUS, Pose, overlaps, rect

from .decor import DECOR, PREFIX, decor_product, is_decor

HOOD_SKU = {"wall": "decor:hood", "island": "decor:islandhood"}
HOOD_KIND = {v: k for k, v in HOOD_SKU.items()}
BELOW_KIND = {"dishwasher": "dishwasher", "oven": "oven"}


class CooktopMixin:
    HOOD_WALL_REACH_M = 0.35          # 인덕션 가운데가 벽 후드 가운데에서 이 안이면 그 벽에 걸 수 있다
    HOOD_WIDE_OVER_M = 0.62           # 인덕션이 이보다 넓으면 90 cm 후드
    HOOD_H_M = (0.62, 0.995)          # 벽 후드 높이 범위 (IKEA RYTMISK 60의 덕트 덮개를 가장 짧게·길게 뺐을 때)
    HOOD_D_M = {"wall": 0.471, "island": 0.6}

    @staticmethod
    def _err(kind: str, msg: str) -> Exception:
        from . import service
        return getattr(service, kind)(msg)

    def _is_cooktop(self, x: dict) -> bool:
        return bool(x.get("size_m")) and x.get("on") and self._inset(x.get("sku")) and not self._undersink(x.get("sku"))

    @staticmethod
    def _cook_setup(x: dict) -> dict:
        """배치에 적어 둔 구성·현장 값에 기본값을 채운 것. 예전에 후드를 떼어 둔 인덕션(no_hood)은 '후드 안 닮'으로 읽는다."""
        s = dict(x.get("install") or {})
        s.setdefault("config", "built_in")
        s.setdefault("hood_plan", "none" if x.get("no_hood") else "new")
        s.setdefault("values", {})
        s.setdefault("hood_checks", {})
        return s

    def _glass_top(self, x: dict) -> float:
        """유리 윗면 높이. 규칙이 있는 모델은 조리대 윗면 + 공식 4 mm (프리스탠딩 케이스면 케이스 높이를 더한다)."""
        rules = ci.rules_for(x["sku"])
        above = ci.glass_above_mm(rules)
        if above is None:
            return float(x.get("base_m") or 0) + x["size_m"][1]   # 규칙이 없는 모델: 화면 모델의 윗면
        s = x.get("install") or {}
        case = 0.0
        if s.get("config") == "freestanding_case":
            case = (rules["case_configs"]["freestanding_case"]["models"].get(s.get("case_model")) or {}).get("height_mm", 0)
        return float(x.get("base_m") or 0) + (above + case) / 1000

    def _ceiling_at(self, room, c) -> float:
        from recommender.pose import _nearest_wall, _wall_height
        return _wall_height(_nearest_wall(room, c)[0]) if room.walls else 2.4

    def _hood_candidate(self, room, p: dict, x: dict) -> dict:
        """이 인덕션 위에 달 후드 후보. 벽부형은 가까운 벽에 맞춰 정렬하고(인덕션 각도를 따라 돌지 않는다),
        걸 벽이 없으면 공중에 띄우지 않고 '방식 변경 필요'로 돌려준다."""
        c, yaw = tuple(x["center_xz"]), x["yaw_rad"]
        ceiling = self._ceiling_at(room, c)
        base = round(self._glass_top(x) + HOOD_GAP_M, 3)
        wide = 0.9 if x["size_m"][0] > self.HOOD_WIDE_OVER_M else 0.6
        faces = self._wall_faces(room, p, set(p["scene_state"].get("hidden_walls") or []))
        at = hang(faces, Pose(c, yaw), wide, self.HOOD_D_M["wall"]) if faces else None
        if at and math.dist(at.center_xz, c) > self.HOOD_WALL_REACH_M:
            at = None
        kind = x.get("hood_kind")
        if kind not in HOOD_SKU:
            kind = x["hood_kind"] = "wall" if at else "island"
        if kind == "wall":
            if at is None:
                return {"state": "needs_change", "kind": "wall", "sku": HOOD_SKU["wall"],
                        "note": "벽부형 후드를 걸 벽이 인덕션 가까이에 없어요. 장착 위치를 옮기거나 천장형으로 바꿔야 해요"}
            lo, hi = self.HOOD_H_M
            base = min(base, ceiling - lo)
            cand = {"kind": "wall", "sku": HOOD_SKU["wall"], "center_xz": [round(v, 4) for v in at.center_xz], "yaw_rad": at.yaw_rad,
                    "wall_id": at.wall_id, "size_m": [wide, round(min(max(ceiling - base, lo), hi), 3), self.HOOD_D_M["wall"]],
                    "base_m": base, "hung": True}
        else:
            base = min(base, ceiling - 0.4)
            cand = {"kind": "island", "sku": HOOD_SKU["island"], "center_xz": [round(v, 4) for v in c], "yaw_rad": yaw, "wall_id": None,
                    "size_m": [0.9, round(ceiling - base, 3), self.HOOD_D_M["island"]], "base_m": base, "float": True}
        r = self._judge(room, p, decor_product(cand["sku"], cand["size_m"]), Pose(tuple(cand["center_xz"]), cand["yaw_rad"], cand["wall_id"]),
                        base_m=cand["base_m"])
        cand["state"] = "blocked" if r.verdict.value == "no_fit" else "ok"
        if cand["state"] == "blocked":
            cand["note"] = "후보 자리에 다른 물건이 있어 달 수 없어요"
        return cand

    def _hood_facts(self, room, p: dict, x: dict, h: dict, confirmed: bool) -> dict:
        """판정에 넘길 후드 쪽 사실: 자리·높이·천장·간섭·인덕션을 덮는지. 그린 모델은 설계값일 뿐이다."""
        if h.get("state") == "needs_change":
            return {"confirmed": False, "state": "needs_change", "kind": h["kind"], "note": h.get("note")}
        kind = HOOD_KIND.get(h["sku"], "wall")
        c, base, (w, hh, d) = tuple(h["center_xz"]), float(h.get("base_m") or 0), h["size_m"]
        body = rect(c, h["yaw_rad"] - math.pi / 2, w, d)
        skip = {h.get("placement_id"), x["placement_id"]}
        cabs = []
        for y in p["scene_state"]["placements"]:
            if y.get("placement_id") in skip or not y.get("size_m") or y.get("sku") in MOUNT_SKUS or y.get("sku") in HOOD_KIND:
                continue
            y0 = float(y.get("base_m") or 0)
            if y0 + y["size_m"][1] <= base + 0.002 or y0 >= base + hh - 0.002:
                continue
            if overlaps(body, rect(tuple(y["center_xz"]), y["yaw_rad"] - math.pi / 2, y["size_m"][0], y["size_m"][2])):
                cabs.append(self._label(y))
        wins = self._hood_windows(room, p, h, base, hh) if kind == "wall" else []
        mine = rect(tuple(x["center_xz"]), x["yaw_rad"] - math.pi / 2, x["size_m"][0], x["size_m"][2])
        off = math.dist(c, x["center_xz"])
        # 벽에 붙은 후드는 깊이가 인덕션보다 얕다: 폭 방향으로 인덕션 가운데가 후드 안에 들어오면 덮는 것으로 본다
        ux, uz = math.cos(h["yaw_rad"] - math.pi / 2), math.sin(h["yaw_rad"] - math.pi / 2)
        side = abs((x["center_xz"][0] - c[0]) * ux + (x["center_xz"][1] - c[1]) * uz)
        cover = "none" if not overlaps(body, mine) else "full" if side <= max(w - x["size_m"][0], 0) / 2 + 0.05 and off <= self.HOOD_WALL_REACH_M + 0.05 else "partial"
        ceiling = self._ceiling_at(room, c)
        preset = next((q["name"] for q in (h.get("preset"),) if q), None)
        return {"confirmed": confirmed, "state": h.get("state", "ok"), "kind": kind, "mount": "ceiling" if kind == "island" else "wall",
                "wall_id": h.get("wall_id"), "model": preset, "base_m": base, "size_m": list(h["size_m"]), "ceiling_m": ceiling,
                "clash": {"cabinets": cabs, "windows": wins, "over_ceiling": base + hh > ceiling + 0.002},
                "cover": cover, "offset_mm": round(off * 1000), "note": h.get("note")}

    def _label(self, y: dict) -> str:
        if is_decor(y["sku"]):
            return DECOR.get(y["sku"][len(PREFIX):], {}).get("label", "가구")
        try:
            return self.catalog.get(y["sku"]).name
        except KeyError:
            return y["sku"]

    def _hood_windows(self, room, p: dict, h: dict, base: float, hh: float) -> list[str]:
        """후드가 걸린 벽에서 후드와 겹치는 창 (스캔한 창과 놓은 창)."""
        shut = set(p["scene_state"].get("hidden_openings") or [])
        wall = next((w for w in room.walls if w.wall_id == h.get("wall_id")), None)
        out = []
        if wall is not None:
            L = math.dist(wall.start, wall.end) or 1e-9
            ux, uz = (wall.end[0] - wall.start[0]) / L, (wall.end[1] - wall.start[1]) / L
            s = (h["center_xz"][0] - wall.start[0]) * ux + (h["center_xz"][1] - wall.start[1]) * uz
            lo, hi = s - h["size_m"][0] / 2, s + h["size_m"][0] / 2
            for o in room.openings:
                if o.type != "window" or o.wall_id != wall.wall_id or o.opening_id in shut:
                    continue
                if o.offset_m < hi - 0.002 and o.offset_m + o.width_m > lo + 0.002 and o.sill_m < base + hh - 0.002 and o.sill_m + o.height_m > base + 0.002:
                    out.append(o.opening_id)
        body = rect(tuple(h["center_xz"]), h["yaw_rad"] - math.pi / 2, h["size_m"][0], h["size_m"][2], back=0.3)
        for y in p["scene_state"]["placements"]:
            if y.get("sku") != "decor:window" or not y.get("size_m"):
                continue
            y0 = float(y.get("base_m") or 0.9)
            if y0 < base + hh - 0.002 and y0 + y["size_m"][1] > base + 0.002 and overlaps(
                    body, rect(tuple(y["center_xz"]), y["yaw_rad"] - math.pi / 2, y["size_m"][0], max(y["size_m"][2], 0.05))):
                out.append(y["placement_id"])
        return out

    def _cook_geom(self, room, p: dict, x: dict) -> dict:
        """장면에서 잰 값: 가장 가까운 벽까지(스캔한 벽 기준), 유리 윗면, 바로 아래 놓인 가전."""
        body = rect(tuple(x["center_xz"]), x["yaw_rad"] - math.pi / 2, x["size_m"][0], x["size_m"][2])
        gap = None
        for a, b, t, _ in self._wall_faces(room, p, set(p["scene_state"].get("hidden_walls") or [])):
            L = math.dist(a, b) or 1e-9
            nx, nz = -(b[1] - a[1]) / L, (b[0] - a[0]) / L
            ux, uz = (b[0] - a[0]) / L, (b[1] - a[1]) / L
            along = [(q[0] - a[0]) * ux + (q[1] - a[1]) * uz for q in body]
            if max(along) < 0 or min(along) > L:
                continue  # 이 벽 앞에 있지 않다
            d = min(abs((q[0] - a[0]) * nx + (q[1] - a[1]) * nz) for q in body) - t / 2
            gap = d if gap is None else min(gap, d)
        below = None
        bottom = self._glass_top(x) - x["size_m"][1]
        for y in p["scene_state"]["placements"]:
            if y is x or is_decor(y.get("sku")) or not y.get("size_m") or float(y.get("base_m") or 0) > 0.05:
                continue
            if not overlaps(body, rect(tuple(y["center_xz"]), y["yaw_rad"] - math.pi / 2, y["size_m"][0], y["size_m"][2])):
                continue
            try:
                cat = self.catalog.get(y["sku"]).category
            except KeyError:
                continue
            below = {"kind": BELOW_KIND.get(cat, "other"), "sku": y["sku"], "origin": "design",
                     "gap_mm": round((bottom - y["size_m"][1]) * 1000, 1)}
            break
        return {"wall_gap_mm": None if gap is None else round(max(gap, 0) * 1000), "wall_gap_origin": "scan",
                "glass_top_m": round(self._glass_top(x), 4), "below": below}

    def _sync_hoods(self, room, p: dict) -> None:
        """인덕션마다 후보와 판정을 다시 적는다. 놓은 후드는 옮기지도 지우지도 않는다 (인덕션이 빠지면 연결만 푼다)."""
        pls = p["scene_state"]["placements"]
        cooks = {x["placement_id"]: x for x in pls if self._is_cooktop(x)}
        taken = set()
        for y in pls:
            if y.get("over") and (y["over"] not in cooks or y["over"] in taken or y["sku"] not in HOOD_KIND):
                y.pop("over")   # 인덕션이 빠졌거나 한 인덕션에 둘이 물렸으면 연결만 푼다
            elif y.get("over"):
                taken.add(y["over"])
        plans = {}
        for cid, x in cooks.items():
            setup = self._cook_setup(x)
            hood = next((y for y in pls if y.get("over") == cid), None)
            cand = None if hood or setup["hood_plan"] == "none" else self._hood_candidate(room, p, x)
            if hood is None and cand is None and x.get("hood_kind") not in HOOD_SKU:
                self._hood_candidate(room, p, x)   # 방식만 정해 둔다
            mine = rect(tuple(x["center_xz"]), x["yaw_rad"] - math.pi / 2, x["size_m"][0], x["size_m"][2])
            usable = [] if hood else [y["placement_id"] for y in pls if y["sku"] in HOOD_KIND and not y.get("over") and y.get("size_m") and overlaps(
                mine, rect(tuple(y["center_xz"]), y["yaw_rad"] - math.pi / 2, y["size_m"][0], y["size_m"][2]))]
            src = hood or cand
            facts = self._hood_facts(room, p, x, src, bool(hood)) if src else None
            below = self._cook_geom(room, p, x)
            rv = ci.review(x["sku"], ci.rules_for(x["sku"]), setup, below, facts, None)
            plans[cid] = {"cooktop_id": cid, "sku": x["sku"], "hood_id": hood["placement_id"] if hood else None, "candidate": cand,
                          "hood_kind": x.get("hood_kind"), "usable_hoods": usable, "setup": setup, "review": rv,
                          "detected_below": below["below"]}
        if plans or "cooktops" in p["scene_state"]:
            p["scene_state"]["cooktops"] = plans

    def _hoodless(self, p: dict) -> dict | None:
        """후드가 연결되지 않은 인덕션."""
        pls = p["scene_state"]["placements"]
        have = {y.get("over") for y in pls}
        return next((x for x in pls if self._is_cooktop(x) and x["placement_id"] not in have), None)

    def _cooktop(self, p: dict, cook_id: str) -> dict:
        x = self._find_placement(p, cook_id)
        if not self._is_cooktop(x):
            raise self._err('NotFound', f"인덕션이 아니에요: {cook_id}")
        return x

    def hood_add(self, pid: str, cook_id: str, use: str | None = None) -> dict:
        """후보를 놓은 후드로 확정하거나(use 없음), 이미 놓여 있는 후드를 이 인덕션의 후드로 연결한다."""
        room, p = self.get_room(pid), self.get_project(pid)
        x = self._cooktop(p, cook_id)
        pls = p["scene_state"]["placements"]
        if any(y.get("over") == cook_id for y in pls):
            raise self._err('Invalid', "이 인덕션에는 이미 후드가 있어요")
        if use:
            hood = self._find_placement(p, use)
            if hood["sku"] not in HOOD_KIND:
                raise self._err('Invalid', "후드만 연결할 수 있어요")
            if hood.get("over"):
                raise self._err('Invalid', "다른 인덕션에 연결된 후드예요")
        else:
            cand = self._hood_candidate(room, p, x)
            if cand["state"] != "ok":
                raise self._err('Invalid', cand.get("note") or "후드를 달 자리가 없어요")
            r = self._judge(room, p, decor_product(cand["sku"], cand["size_m"]), Pose(tuple(cand["center_xz"]), cand["yaw_rad"], cand["wall_id"]),
                            base_m=cand["base_m"])
            hood = {"placement_id": self.db.next_id("pl"), "zone_id": None, "color": None, "hex": None, "kind": "decor", "tabletop": False, "on": None,
                    **{k: v for k, v in cand.items() if k not in ("state", "kind", "note")}, "verdict": r.verdict.value, "reasons": r.reasons}
            if x.get("combo"):
                hood["combo"] = x["combo"]
            pls.append(hood)
        hood["over"] = cook_id
        x.pop("no_hood", None)
        x.setdefault("install", {})["hood_plan"] = "new"
        x["hood_kind"] = HOOD_KIND[hood["sku"]]
        self._rejudge_all(room, p)
        self._save_project(p)
        out = self._rebuild(pid)
        out["scene_state"] = self.get_project(pid)["scene_state"]
        out["placement"] = next(y for y in out["scene_state"]["placements"] if y["placement_id"] == hood["placement_id"])
        return out

    def cooktop_install(self, pid: str, cook_id: str, changes: dict) -> dict:
        """인덕션의 구성·현장 값·후드 계획을 적는다. values와 hood_checks는 준 것만 바꾸고 None이면 지운다."""
        room, p = self.get_room(pid), self.get_project(pid)
        x = self._cooktop(p, cook_id)
        s = x.setdefault("install", {})
        rules = ci.rules_for(x["sku"])
        for k in ("config", "case_model", "below", "hood_need", "hood_need_basis", "hood_plan"):
            if k in changes:
                if changes[k] is None:
                    s.pop(k, None)
                else:
                    s[k] = changes[k]
        if "hood_need" in changes and changes["hood_need"] is None:
            s.pop("hood_need_basis", None)
        if s.get("case_model") and rules:
            known = {m for c in ("freestanding_case", "built_in_case") for m in rules["case_configs"][c]["models"]}
            if s["case_model"] not in known:
                raise self._err('Invalid', f"이 모델의 설명서에 없는 케이스예요: {s['case_model']}")
        for key in ("values", "hood_checks"):
            for k, v in (changes.get(key) or {}).items():
                if v is None:
                    s.setdefault(key, {}).pop(k, None)
                else:
                    s.setdefault(key, {})[k] = v
        if changes.get("hood_kind"):
            if any(y.get("over") == cook_id for y in p["scene_state"]["placements"]):
                raise self._err('Invalid', "이미 놓은 후드가 있어요. 방식을 바꾸려면 후드를 먼저 빼 주세요")
            x["hood_kind"] = changes["hood_kind"]
        if s.get("hood_plan") == "new":
            x.pop("no_hood", None)
        self._rejudge_all(room, p)
        self._save_project(p)
        out = self._rebuild(pid)
        out["scene_state"] = self.get_project(pid)["scene_state"]
        out["cooktop"] = out["scene_state"]["cooktops"][cook_id]
        return out
