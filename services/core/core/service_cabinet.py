"""빌트인 주방 맞춤장: 장 배치·부재 수정·가전 넣기·마감 (docs/specs/builtin-kitchen.md).

장은 꾸미기 가구 배치(decor:cab_<종류>)이고, 외경은 size_m, 부재·모드·실측·마감은 배치의 cab에 둔다.
장에 넣은 LG 가전은 보통 배치와 같지만 in_cab에 장 id를 적는다. 자리는 장 안쪽 빈 공간에서 계산하고(장을 옮기면 같이 간다),
판정은 장 안쪽 치수와 LGE.COM 공식 설치 기준(recommender.cabinet_fit)으로 한다. 가전 모델 크기는 바꾸지 않는다.
"""
from __future__ import annotations

import copy
import math

from recommender import bay
from recommender.cabinet import KINDS, cavity_floor_mm, leg_lift_mm, kinds_list, normalize, palette, suggest
from recommender.cabinet_fit import judge, load_rules
from recommender.fronts import door_front_z, handles

from .decor import PREFIX, cab_kind

SIDE_TOUCH_M = 0.012   # 옆 장과 이만큼 안이면 붙어 있다고 본다 (좌우 고정면·싱크 옆 안내)
SAME_YAW_RAD = math.radians(5)
SINKS = frozenset({"decor:cab_sink", "decor:sink"})
BAY_SIDE_M = 0.15      # 가전 장 옆으로 이 안의 장은 문 열림·앞면 판정에서 옆 장으로 본다
BAY_WALL_M = 1.0       # 옆 벽은 이 안까지만 찾는다
BAY_FRONT_M = 1.2      # 문 앞 물건은 이 안까지만 찾는다


def _uf(yaw: float):
    """폭 축(정면에서 봤을 때 오른쪽)과 정면 방향."""
    return (math.cos(yaw - math.pi / 2), math.sin(yaw - math.pi / 2)), (math.cos(yaw), math.sin(yaw))


class CabinetMixin:
    _rules = None

    @property
    def cab_rules(self):
        if CabinetMixin._rules is None:
            CabinetMixin._rules = load_rules()
        return CabinetMixin._rules

    def cabinet_kinds(self) -> dict:
        """장 종류·마감 목록·공식 기준이 있는 모델."""
        rules = [{"id": r["id"], "title": r["title"], "skus": r["applies_to"], "source_url": r["source_url"], "bay": bay.is_bay_rule(r),
                  "recommend_mm": bay.propose_inner(r) if bay.is_bay_rule(r) else {a: r["axes"][a]["recommend"] for a in "whd"}}
                 for r in self.cab_rules.all()]
        return {"kinds": kinds_list(), "finishes": palette(), "rules": rules}

    # ---- 장 안 가전 자리 ----
    def _bay_rule(self, cab: dict, sku: str | None) -> dict | None:
        """가전 기준 맞춤장 규칙 (schema 2). 이 모델·이 장 종류에 맞는 것만."""
        r = self.cab_rules.get(sku) if sku else None
        if not bay.is_bay_rule(r) or cab["cab"]["kind"] not in ("fridge", "dishwasher"):
            return None
        return r if {"fridge": "refrigerator", "dishwasher": "dishwasher"}[cab["cab"]["kind"]] == r["category"] else None

    def _cab_slot(self, cab: dict, size_m, sku: str | None = None, off_mm: float = 0) -> tuple[list[float], float]:
        """장 안쪽 빈 공간 안의 가전 가운데 (바닥 기준). off_mm: 장은 두고 가전만 옆으로 옮긴 거리 (+ 오른쪽).
        가전 기준 규칙이 있는 모델은 bay.geometry 값 그대로 (판정 그림과 3D가 같은 수): 칸 가운데, 문 앞면을 기준 줄에.
        그 밖에는 옆은 좌우 부재 사이 가운데, 등은 안쪽 뒷면에 붙인다."""
        c = cab["cab"]
        p, o = c["parts"], c["outer_mm"]
        rule = self._bay_rule(cab, sku)
        if rule is not None:
            g = bay.geometry(rule, c, off_mm)
            du, df = g["x_mm"] / 1000, (o["d"] / 2 + g["app_center_z_mm"]) / 1000
        else:
            left = p.get("side_l", 0) + p.get("filler_l", 0) + p.get("end_l", 0)
            right = p.get("side_r", 0) + p.get("filler_r", 0) + p.get("end_r", 0)
            if c["kind"] == "tvwall":  # TV 칸은 좌우 키큰 수납 사이 가운데
                left = right = p.get("side_w", 0)
            du = (left - right) / 2 / 1000 + off_mm / 1000
            df = (-o["d"] / 2 + p.get("back", 0)) / 1000 + size_m[2] / 2
        u, f = _uf(cab["yaw_rad"])
        x, z = cab["center_xz"]
        return [x + u[0] * du + f[0] * df, z + u[1] * du + f[1] * df], cab["yaw_rad"]

    @staticmethod
    def _local(cab: dict, xz) -> tuple[float, float]:
        """세계 (x, z) m → 장 기준 (오른쪽 mm, 앞 mm), 장 가운데 0."""
        u, f = _uf(cab["yaw_rad"])
        dx, dz = xz[0] - cab["center_xz"][0], xz[1] - cab["center_xz"][1]
        return (dx * u[0] + dz * u[1]) * 1000, (dx * f[0] + dz * f[1]) * 1000

    def _bay_ctx(self, p: dict, cab: dict, rule: dict, room=None) -> dict:
        """가전 기준 판정에 넣을 주변: 좌우 옆 장(문 앞면·손잡이·측판), 옆 벽, 문 앞 물건, 이어지는 걸레받이, 조합 설치."""
        c = cab["cab"]
        W, D = c["outer_mm"]["w"], c["outer_mm"]["d"]
        line = bay.geometry(rule, c)["line_mm"]
        pls = p["scene_state"]["placements"]
        nbs, pair, front = {}, False, []
        mine = {cab["placement_id"]} | {y["placement_id"] for y in pls if y.get("in_cab") == cab["placement_id"]}
        for y in pls:
            if y["placement_id"] in mine or not y.get("size_m") or y.get("in_cab"):
                continue
            du, df = self._local(cab, y["center_xz"])
            same = abs(((y["yaw_rad"] - cab["yaw_rad"] + math.pi) % (2 * math.pi)) - math.pi) <= SAME_YAW_RAD
            yw, yd = y["size_m"][0] * 1000, y["size_m"][2] * 1000
            gap = abs(du) - (yw + W) / 2
            if same and y.get("cab") and not y.get("hung") and -12 <= gap <= BAY_SIDE_M * 1000 and abs(df) < (yd + D) / 2:
                s = "r" if du > 0 else "l"
                if s in nbs and nbs[s]["_gap"] <= gap:
                    continue
                yc = y["cab"]
                fz = df + door_front_z(yc) - D / 2 - line       # 옆 장 문 앞면 − 가전 기준 줄 (+ 옆 장이 더 나옴)
                hs = handles(yc)
                near = (lambda h: h["x0"] + yw / 2) if s == "r" else (lambda h: yw / 2 - h["x1"])
                lab = self._cab_label(yc)
                kick = yc["parts"].get("toe_kick") if "toe_kick" in yc["parts"] and KINDS[yc["kind"]].get("band") == "base" else None
                nbs[s] = {"kind": yc["kind"], "label": lab, "band": KINDS[yc["kind"]].get("band"), "mode": yc.get("mode", "new"), "_gap": gap,
                          "front_mm": round(fz), "handles_known": hs["known"],
                          "handles_mm": [{"from_edge": round(max(0.0, gap) + near(h)), "out": h["out"]} for h in hs["handles"]],
                          "has_side": yc["parts"].get("side_l" if s == "r" else "side_r", 0) > 0 or yc["kind"] in ("filler", "end_panel"),
                          "toe": None if kick is None else {"h": kick, "recess": yc["parts"].get("toe_recess", 50),
                                                             "src": "measured" if yc.get("mode") == "existing" else "designed"}}
                if yc["kind"] == "fridge" and any(z.get("in_cab") == y["placement_id"] for z in pls):
                    pair = True
                continue
            if (y.get("base_m") or 0) > 1.0 or y.get("sku") in ("decor:rug", "decor:window"):
                continue
            # 문 앞 물건: 장 폭 안에 걸치고 장 앞면보다 앞에 있는 것 (회전한 상자의 네 모서리로 본다)
            yaw = y["yaw_rad"]
            uu, ff = _uf(yaw)
            pts = [self._local(cab, (y["center_xz"][0] + (uu[0] * a + ff[0] * b) / 1000, y["center_xz"][1] + (uu[1] * a + ff[1] * b) / 1000))
                   for a in (-yw / 2, yw / 2) for b in (-yd / 2, yd / 2)]
            xs, zs = [q[0] for q in pts], [q[1] - D / 2 for q in pts]
            if max(xs) < -W / 2 or min(xs) > W / 2 or min(zs) < 0 or min(zs) > BAY_FRONT_M * 1000:
                continue
            front.append({"label": self._thing_label(y), "dist_mm": round(min(zs) - line, 1), "id": y["placement_id"]})
        walls = self._bay_walls(room, p, cab) if room is not None else {"l": None, "r": None}
        toe = None
        if c["kind"] == "dishwasher":
            toe = next((nbs[s]["toe"] for s in ("l", "r") if s in nbs and nbs[s]["toe"]), None)
        for v in nbs.values():
            v.pop("_gap", None)
        return {"neighbours": nbs, "walls": walls, "front": front, "toe": toe, "pair": pair}

    def _bay_walls(self, room, p: dict, cab: dict) -> dict:
        """장 바깥 가장자리에서 옆 벽 면까지 (mm). 문이 열리는 높이·앞면 바로 앞에서 옆으로 잰다. 없으면 None."""
        from recommender.pose import _thick
        gone = set(p["scene_state"].get("hidden_walls") or [])
        u, f = _uf(cab["yaw_rad"])
        W, D = cab["cab"]["outer_mm"]["w"], cab["cab"]["outer_mm"]["d"]
        out = {}
        for s, sign in (("l", -1), ("r", 1)):
            best = None
            for zoff in (30, 300):  # 문 앞면 바로 앞과 문이 열린 자리
                ox, oz = self._world(cab, sign * W / 2, D / 2 + zoff)
                d = (sign * u[0], sign * u[1])
                for w in room.walls:
                    if w.wall_id in gone:
                        continue
                    t = _ray_seg((ox, oz), d, tuple(w.start), tuple(w.end))
                    if t is None or t > BAY_WALL_M:
                        continue
                    t = max(0.0, t - _thick(w) / 2)
                    best = t if best is None else min(best, t)
            out[s] = None if best is None else round(best * 1000, 1)
        return out

    @staticmethod
    def _world(cab: dict, a: float, b: float) -> tuple[float, float]:
        u, f = _uf(cab["yaw_rad"])
        return cab["center_xz"][0] + (u[0] * a + f[0] * b) / 1000, cab["center_xz"][1] + (u[1] * a + f[1] * b) / 1000

    def _cab_label(self, c: dict) -> str:
        from recommender.runs import presets
        return presets()["by_id"].get(c.get("preset"), {}).get("label") or KINDS[c["kind"]]["label"]

    def _thing_label(self, y: dict) -> str:
        if y.get("cab"):
            return "아일랜드" if y["cab"]["kind"] == "island_storage" else self._cab_label(y["cab"])
        if y.get("sku") in ("decor:island", "decor:islandtable"):
            return "아일랜드"
        try:
            return self._item(y["sku"], y.get("size_m")).name
        except Exception:
            return "가구"

    def _cab_neighbours(self, p: dict, cab: dict) -> dict:
        u, f = _uf(cab["yaw_rad"])
        out = {"left": False, "right": False, "sink": False}
        for y in p["scene_state"]["placements"]:
            if y is cab or not y.get("size_m") or not str(y.get("sku", "")).startswith(PREFIX) or y.get("in_cab"):
                continue
            if abs(((y["yaw_rad"] - cab["yaw_rad"] + math.pi) % (2 * math.pi)) - math.pi) > SAME_YAW_RAD:
                continue
            dx, dz = y["center_xz"][0] - cab["center_xz"][0], y["center_xz"][1] - cab["center_xz"][1]
            du, df = dx * u[0] + dz * u[1], dx * f[0] + dz * f[1]
            gap = abs(du) - (y["size_m"][0] + cab["size_m"][0]) / 2
            if gap > SIDE_TOUCH_M or abs(df) > (y["size_m"][2] + cab["size_m"][2]) / 2 or (y.get("base_m") or 0) > 0.3:
                continue
            out["right" if du > 0 else "left"] = True
            if y["sku"] in SINKS:
                out["sink"] = True
        return out

    def _cab_judge(self, p: dict, cab: dict, room=None) -> dict | None:
        c = cab["cab"]
        app = next((y for y in p["scene_state"]["placements"] if y.get("in_cab") == cab["placement_id"]), None)
        if app is None:
            return None
        prod = self.catalog.get(app["sku"])
        rule = self._bay_rule(cab, prod.sku)
        if rule is not None:  # 가전 기준 맞춤장 (docs/specs/appliance-bay.md)
            ctx = {**self._bay_ctx(p, cab, rule, room), "offset_mm": app.get("cab_off_mm") or 0}
            return bay.as_check(bay.review(rule, prod, c, ctx), prod)
        return judge(prod, c, self.cab_rules.get(prod.sku), self._cab_neighbours(p, cab))

    def _cabinets_sync(self, p: dict, room=None) -> None:
        """장 안 가전을 장 자리로 옮기고 장 판정을 다시 한다. 장이 없어진 가전은 끈을 푼다."""
        pls = p["scene_state"]["placements"]
        for x in pls:  # 목록에서 그냥 놓은 장(되돌리기·MCP)도 그 종류의 기본 부재로 장이 된다
            k = cab_kind(x.get("sku"))
            if k in KINDS and KINDS[k]["stage"] == 1 and not x.get("cab") and x.get("size_m"):
                x["cab"] = normalize({"kind": k, "outer_mm": {a: round(v * 1000) for a, v in zip("whd", x["size_m"])}})
        cabs = {x["placement_id"]: x for x in pls if x.get("cab")}
        for y in pls:
            host = cabs.get(y.get("in_cab"))
            if y.get("in_cab") and host is None:
                y.pop("in_cab", None)
                continue
            if host is not None:
                y["center_xz"], y["yaw_rad"] = self._cab_slot(host, y["size_m"], y["sku"], y.get("cab_off_mm") or 0)
                # 오븐 칸·TV 칸은 그 칸 밑에, 식기세척기는 공식 범위 안에서 다리만 올린다 (본체 치수는 그대로)
                lift = leg_lift_mm(host["cab"], self.cab_rules.get(y.get("sku")))
                y["base_m"] = round((host.get("base_m") or 0) + (cavity_floor_mm(host["cab"]) + lift) / 1000, 3)
                if lift:
                    y["leg_lift_mm"] = lift
                else:
                    y.pop("leg_lift_mm", None)
                y["on"], y["wall_id"], y["zone_id"] = None, None, None
                y.pop("slot", None)
        for cab in cabs.values():
            r = self._cab_judge(p, cab, room)
            cab["cab"].pop("appliance", None)
            if r is None:
                cab.pop("cab_check", None)
                continue
            cab["cab_check"] = r
            app = next(y for y in pls if y.get("in_cab") == cab["placement_id"])
            cab["cab"]["appliance"] = app["placement_id"]
            # 장 안 가전의 판정은 장 판정(공식 기준). 3D 문 열림 근사는 화면이 따로 본다
            app["verdict"] = r["verdict"]
            app["reasons"] = [{"code": "cabinet", "label": r["summary"], "ref": cab["placement_id"], "verdict": r["verdict"]}]

    def _cab_others_skip(self, p: dict, exclude: str | None) -> set[str]:
        """겹침을 볼 때 빼는 것: 장과 그 안 가전은 서로 겹쳐도 된다."""
        if not exclude:
            return set()
        me = next((x for x in p["scene_state"]["placements"] if x.get("placement_id") == exclude), None)
        skip = {x["placement_id"] for x in p["scene_state"]["placements"] if x.get("in_cab") == exclude}
        if me and me.get("in_cab"):
            skip.add(me["in_cab"])
        return skip

    # ---- 장 놓기·고치기 ----
    def _cab_category_ok(self, kind: str, sku: str):
        prod = self.catalog.get(sku)
        if prod.category not in KINDS[kind].get("host", ()):
            raise self._invalid(f"{KINDS[kind]['label']}에는 {prod.name}을 넣을 수 없어요")
        return prod

    @staticmethod
    def _invalid(msg: str):
        from .service import Invalid
        return Invalid(msg)

    def _cab_cfg(self, cfg: dict) -> dict:
        try:
            return normalize(cfg)
        except ValueError as e:
            raise self._invalid(str(e)) from None

    def add_cabinet(self, pid: str, kind: str, mode: str = "new", sku: str | None = None, center_xz=None, yaw_rad: float = 0.0,
                    outer_mm: dict | None = None, measured_mm: dict | None = None, parts: dict | None = None,
                    finish: dict | None = None, glass: str | None = None) -> dict:
        """맞춤장을 놓는다. 새 장 설계에 공식 기준이 있는 가전을 고르면 안쪽 권장 치수에 맞춰 외경을 정한다."""
        if kind not in KINDS or KINDS[kind]["stage"] != 1:
            raise self._invalid(f"놓을 수 없는 장: {kind}")
        if sku:
            self._cab_category_ok(kind, sku)
        base = {"kind": kind, "mode": mode, "parts": parts or {}, "finish": finish or {}}
        if outer_mm:
            base["outer_mm"] = outer_mm
        if measured_mm is not None:
            base["measured_mm"] = measured_mm
        if glass:
            base["glass"] = glass
        cfg = self._cab_cfg(base)
        if mode == "new" and sku and not outer_mm:
            cfg = suggest(kind, self.cab_rules.get(sku), cfg) or cfg
        size = [cfg["outer_mm"][a] / 1000 for a in "whd"]
        sku_cab = f"{PREFIX}cab_{kind}"
        base_m = cfg["base_mm"] / 1000 if "base_mm" in cfg else None
        if center_xz is None:
            out = self.auto_place(pid, sku_cab, size_m=size)
        else:
            out = self.place_at(pid, sku_cab, center_xz, yaw_rad, snap=True, size_m=size, base_m=base_m, slot=False)
        cab_id = out["placement"]["placement_id"]
        p = self.get_project(pid)
        x = self._find_placement(p, cab_id)
        x["cab"] = cfg
        if kind == "counter" and base_m is not None:
            x["base_m"], x["float"] = base_m, True
        self._save_project(p)
        if sku:
            return self.set_cabinet_appliance(pid, cab_id, sku, resize=False)
        return self._cab_done(pid, cab_id)

    def set_cabinet(self, pid: str, placement_id: str, patch: dict) -> dict:
        """부재·외경·모드·실측·마감·유리를 바꾼다. 새 장은 안쪽을 다시 계산하고, 기존 장은 실측값을 그대로 쓴다."""
        room, p = self.get_room(pid), self.get_project(pid)
        x = self._find_placement(p, placement_id)
        if not x.get("cab"):
            raise self._invalid("맞춤장이 아니에요")
        cur = copy.deepcopy(x["cab"])
        for k in ("outer_mm", "parts", "measured_mm", "finish"):
            if patch.get(k) is not None:
                cur[k] = {**(cur.get(k) or {}), **patch[k]}
        for k in ("mode", "glass", "base_mm"):
            if patch.get(k) is not None:
                cur[k] = patch[k]
        if cur.get("mode") == "existing" and "measured_mm" not in cur:
            cur["measured_mm"] = {a: None for a in "whd"}  # 기존 장으로 바꾸면 실측을 새로 넣는다
        if cur.get("mode") == "new":
            cur.pop("measured_mm", None)
        cfg = self._cab_cfg(cur)
        x["cab"] = cfg
        x["size_m"] = [cfg["outer_mm"][a] / 1000 for a in "whd"]
        if "base_mm" in cfg and x.get("hung"):
            x["base_m"] = cfg["base_mm"] / 1000
        self._rejudge_all(room, p)
        self._save_project(p)
        return self._cab_done(pid, placement_id)

    def set_cabinet_appliance(self, pid: str, placement_id: str, sku: str | None, resize: bool = False) -> dict:
        """장에 가전을 넣거나 바꾸거나 뺀다(sku=None). 기존 장은 크기를 그대로 두고,
        새 장은 resize=True일 때만 그 모델의 공식 권장 안쪽 치수로 다시 맞춘다 (기준이 없으면 그대로)."""
        room, p = self.get_room(pid), self.get_project(pid)
        cab = self._find_placement(p, placement_id)
        if not cab.get("cab"):
            raise self._invalid("맞춤장이 아니에요")
        kind = cab["cab"]["kind"]
        pls = p["scene_state"]["placements"]
        old = next((y for y in pls if y.get("in_cab") == placement_id), None)
        if old is not None:
            pls.remove(old)
        if sku:
            prod = self._cab_category_ok(kind, sku)
            if resize and cab["cab"]["mode"] == "new":
                cfg = suggest(kind, self.cab_rules.get(sku), cab["cab"])
                if cfg:
                    cab["cab"], cab["size_m"] = cfg, [cfg["outer_mm"][a] / 1000 for a in "whd"]
            d = prod.product_dims_mm
            if d.w is None or d.h is None or d.d is None:
                raise self._invalid("제품 치수 정보가 없어 넣을 수 없어요")
            opt = self._color_option(prod, None)
            size = [d.w / 1000, d.h / 1000, d.d / 1000]  # 가전 모델은 늘이거나 줄이지 않는다
            c, yaw = self._cab_slot(cab, size, sku)
            pls.append({"placement_id": old["placement_id"] if old else self.db.next_id("pl"), "sku": sku, "zone_id": None,
                        "center_xz": c, "yaw_rad": yaw, "size_m": size, "wall_id": None,
                        "color": opt.color if opt else None, "hex": opt.hex_approx if opt else None,
                        "verdict": "unknown", "reasons": [], "base_m": 0.0, "on": None, "tabletop": False, "in_cab": placement_id,
                        **({k: old[k] for k in ("purchase_source", "source_owned_id") if k in old} if old and old["sku"] == sku else {})})
        self._rejudge_all(room, p)
        self._save_project(p)
        return self._cab_done(pid, placement_id)

    def cabinet_finish(self, pid: str, ids: list[str], part: str, finish: str) -> dict:
        """고른 장 여러 개에 같은 마감을 한 번에."""
        room, p = self.get_room(pid), self.get_project(pid)
        cabs = [self._find_placement(p, i) for i in ids]
        if not cabs or any(not x.get("cab") for x in cabs):
            raise self._invalid("맞춤장만 마감을 한 번에 바꿀 수 있어요")
        for x in cabs:
            if part == "glass":
                x["cab"] = self._cab_cfg({**x["cab"], "glass": finish}) if "glass" in x["cab"] else x["cab"]
            else:
                x["cab"] = self._cab_cfg({**x["cab"], "finish": {**x["cab"]["finish"], part: finish}})
        self._save_project(p)
        out = self._rebuild(pid)
        out["placements"] = [self._find_placement(self.get_project(pid), i) for i in ids]
        return out

    def _cab_done(self, pid: str, placement_id: str) -> dict:
        out = self._rebuild(pid)
        q = self.get_project(pid)
        out["placement"] = self._find_placement(q, placement_id)
        out["scene_state"] = q["scene_state"]
        return out


def _ray_seg(o, d, a, b) -> float | None:
    """반직선 o + t·d (t ≥ 0)가 선분 ab와 만나는 t (m). 안 만나면 None."""
    ex, ez = b[0] - a[0], b[1] - a[1]
    den = d[0] * ez - d[1] * ex
    if abs(den) < 1e-9:
        return None
    wx, wz = a[0] - o[0], a[1] - o[1]
    t = (wx * ez - wz * ex) / den
    s = (wx * d[1] - wz * d[0]) / den
    return t if t >= 0 and -1e-6 <= s <= 1 + 1e-6 else None


def is_cab(sku: str | None) -> bool:
    return cab_kind(sku) is not None
