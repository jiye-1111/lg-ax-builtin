"""벽면 맞춤가구 세트 (docs/specs/wall-run.md).

세트(run)는 한 벽을 따라 놓은 장들의 순서·틈·시작 위치만 적는다: scene_state.cab_runs.
장 하나하나는 그대로 맞춤장 배치(decor:cab_<종류>)이고 cab.run = {id, tier, idx}로 세트에 묶인다.
- 미리보기(preview)는 사본에만 적용하고 저장하지 않는다. 확정(confirm)만 저장한다. 취소는 아무것도 안 하면 된다.
- 장 하나를 패널에서 고치거나 지우면 세트를 다시 늘어놓는다 (_runs_sync). 3D에서 끌어 옮기면 세트에서 빠진다.
- 이미 놓은 가전을 장에 연결(app.id)하면 그 가전을 그대로 쓴다 (새로 만들지 않음, cab_made=False).
"""
from __future__ import annotations

import copy
import math

from recommender import bay, kitchen_req, niche
from recommender.cabinet import KINDS, normalize, suggest
from recommender.pose import Pose, _thick, room_center
from recommender.runs import (TIERS, WALL_GAP_MM, align_counter, band, fit_spots, frame, from_s, josa, layout, preset_cfg, presets,
                              to_s)

from .decor import PREFIX
from .service_home import CAT_KO

WALL_SOURCE_KO = {"technician": "실측", "customer": "실측", "floorplan": "도면", "reference": "한 벽 실측으로 보정"}
# 가전 매입부·싱크의 전기·급배수·방열: 도면·스캔으로는 알 수 없으니 확정으로 보이지 않게 한다
UTILITY_NOTES = {
    "sink": [("water", "급수·배수", "급수·배수 위치는 현장에서 확인해야 해요")],
    "dishwasher": [("water", "급수·배수", "급수·배수 위치는 현장에서 확인해야 해요"), ("power", "전원", "콘센트 위치는 현장에서 확인해야 해요")],
    "fridge": [("power", "전원", "콘센트 위치는 현장에서 확인해야 해요")],
    "oven_tall": [("power", "전원", "전용 콘센트·차단기는 현장에서 확인해야 해요"), ("heat", "방열", "모델 설치 기준의 방열 여유를 확인해야 해요")],
    "cooktop_base": [("power", "전기", "인덕션 전용 전기 공사가 필요한지 현장에서 확인해야 해요")],
    "hood_cab": [("duct", "배기", "배기 덕트 위치는 현장에서 확인해야 해요")],
    "tvwall": [("power", "전원·배선", "TV 뒤 콘센트·배선 위치는 현장에서 확인해야 해요")],
}
CORNER_M = 0.35  # 벽 끝점이 이만큼 안이면 이어진 벽으로 본다
CORNER_GAP_M = 0.02  # 옆 벽 면과 띄우는 여유 (스캔 벽이 조금 기울어도 안 닿게)
HEAT_CODES = ("rear", "heat", "vent", "side_gap", "top_gap")
FRIDGE_CATS = ("refrigerator", "kimchi_refrigerator", "freezer")
NEAR_WALL_MM = 300    # 등이 벽 면에서 이만큼 안이면 그 벽에 놓인 가전으로 본다
APP_OFF_MAX_MM = 300  # 장 안 가전을 옆으로 옮길 수 있는 끝 (판정이 측판과 겹침을 알린다)


class RunMixin:
    # ---- 데이터 ----
    def cabinet_presets(self) -> dict:
        d = presets()
        return {"note": d["note"], "sources": d["sources"], "presets": d["presets"], "starters": d["starters"]}

    @staticmethod
    def _runs(p: dict) -> list[dict]:
        return p["scene_state"].setdefault("cab_runs", [])

    def _ceiling(self, room, p: dict, wall_id: str) -> dict:
        """천장 높이: 확인한 값(입력) → 그 벽 실측 높이 → 스캔 높이. 지예 결정(2026-12-04): 처음 만드는 가구부터 천장까지 마감하므로
        스캔 높이도 바로 쓴다(ok=True). 대신 confirmed=False로 확인 전 값임을 남긴다. 높이를 모르면 ok=False(마감판 없음)."""
        w = room.wall(wall_id)
        scan = round(w.scanned.height_m * 1000) if w.scanned and w.scanned.height_m else None
        meas = round(w.measured.height_m * 1000) if w.measured and w.measured.height_m else None
        kk = p["scene_state"].get("kitchen") or {}
        if kk.get("ceiling_mm"):
            return {"mm": kk["ceiling_mm"], "ok": True, "confirmed": True, "src": "입력", "suggest_mm": meas or scan}
        if meas:
            return {"mm": meas, "ok": True, "confirmed": True, "src": "실측", "suggest_mm": meas}
        return {"mm": scan, "ok": bool(scan), "confirmed": False, "src": "스캔" if scan else None, "suggest_mm": scan}

    @staticmethod
    def _kitchen_apply(p: dict, k: dict | None) -> None:
        if not k:
            return
        kk = p["scene_state"].setdefault("kitchen", {})
        for key in ("scope", "keep_sink"):
            if k.get(key) is not None:
                kk[key] = k[key]
        if k.get("ceiling_mm"):
            kk["ceiling_mm"] = round(k["ceiling_mm"])

    def _wall_info(self, room, wall_id: str, p: dict | None = None) -> dict:
        try:
            w = room.wall(wall_id)
        except KeyError:
            raise self._invalid(f"없는 벽: {wall_id}") from None
        # 벽 길이는 가운데 선이라, 이어진 옆 벽 안쪽 면까지는 장을 놓을 수 없다 (스캔 벽은 끝점이 딱 맞지 않아 투영해서 잰다)
        L = math.dist(w.start, w.end) or 1e-9
        u = ((w.end[0] - w.start[0]) / L, (w.end[1] - w.start[1]) / L)

        def inset(p, sign):
            best = 0.0
            for o in room.walls:
                if o is w:
                    continue
                q = min((tuple(o.start), tuple(o.end)), key=lambda e: math.dist(p, e))
                if math.dist(p, q) > CORNER_M:
                    continue
                along = sign * ((q[0] - p[0]) * u[0] + (q[1] - p[1]) * u[1])  # 끝점에서 안쪽으로 얼마나 들어와 있나
                best = max(best, along + _thick(o) / 2 + CORNER_GAP_M)
            return best
        return {"wall_id": w.wall_id, "start": tuple(w.start), "end": tuple(w.end), "thickness_m": _thick(w),
                "inset_start_m": inset(tuple(w.start), 1), "inset_end_m": inset(tuple(w.end), -1),
                "inward_hint": room_center(room), "openings": [o.model_dump() for o in room.openings],
                "source": WALL_SOURCE_KO.get(w.measured.by if w.measured and w.measured.length_m else None, "스캔"),
                **({"ceiling": self._ceiling(room, p, wall_id)} if p is not None else {})}

    # ---- 모듈 설정 ----
    def _run_cfg(self, spec: dict, old: dict | None, app_sku: str | None = None) -> dict:
        """요청 모듈 → 장 설정. 같은 장이면 지금 설정 위에, 프리셋을 바꾸면(교체) 새 프리셋에 마감만 이어 받는다."""
        pre = spec.get("preset")
        if old is not None and (not pre or pre == old["cab"].get("preset")):
            cur = copy.deepcopy(old["cab"])
            cur.pop("run", None)
        elif pre:
            try:
                cur = preset_cfg(pre)
            except ValueError as e:
                raise self._invalid(str(e)) from None
            if old is not None:
                cur["finish"] = old["cab"]["finish"]
        elif spec.get("kind"):
            cur = {"kind": spec["kind"]}
        else:
            raise self._invalid("모듈에 preset이나 kind가 있어야 해요")
        for k in ("outer_mm", "parts", "finish", "measured_mm", "drawing_mm", "scanned_mm"):
            if spec.get(k):
                cur[k] = {**(cur.get(k) or {}), **spec[k]}
        for k in ("mode", "glass", "base_mm"):
            if spec.get(k) is not None:
                cur[k] = spec[k]
        if cur.get("mode") == "existing" and "measured_mm" not in cur:
            cur["measured_mm"] = {a: None for a in "whd"}
        if cur.get("mode", "new") == "new":
            for k in ("measured_mm", "drawing_mm", "scanned_mm"):
                cur.pop(k, None)
        cfg = self._cab_cfg(cur)
        app = spec.get("app") or {}
        sku = app.get("sku") or app_sku
        if sku and cfg["mode"] == "new" and not spec.get("outer_mm") and KINDS[cfg["kind"]].get("host") \
                and (app.get("sku") or bay.is_bay_rule(self.cab_rules.get(sku))):
            self._cab_category_ok(cfg["kind"], sku)
            # 공식 기준이 있는 모델만 그 치수로. 이미 놓은 가전을 감쌀 때는 가전 기준 규칙(schema 2)이 있는 모델만
            cfg = suggest(cfg["kind"], self.cab_rules.get(sku), cfg) or cfg
            if pre:
                cfg["preset"] = pre
        if spec.get("dims_by"):
            cfg["dims_by"] = spec["dims_by"]
        return cfg

    # ---- 세트 적용 ----
    def _run_apply(self, room, p: dict, spec: dict, commit: bool) -> dict:
        runs = self._runs(p)
        rid = spec.get("run_id")
        old_run = next((r for r in runs if r["run_id"] == rid), None) if rid else None
        absolute = bool(spec.get("absolute"))
        if rid and old_run is None and absolute:
            rid = None  # 장을 모두 지운 세트는 저장할 때 없어진다. 직접 조립하는 편집기는 새 세트로 이어 간다
        if rid and old_run is None:
            raise self._invalid(f"없는 세트: {rid}")
        if not rid and absolute and any(r["wall_id"] == spec["wall_id"] for r in runs):
            raise self._invalid("이 벽에는 이미 맞춤가구가 있어요. 그 벽을 다시 눌러 불러온 뒤 고쳐 주세요")
        if not rid:
            # 미리보기 id: 한 사본에 여러 벽을 채워 볼 때(ㄱ·ㄷ자 후보) 겹치지 않게 뒤에 번호를 붙인다
            rid = self.db.next_id("run") if commit else _fresh("run_new", {r["run_id"] for r in runs})
        ceil_before = (p["scene_state"].get("kitchen") or {}).get("ceiling_mm")
        self._kitchen_apply(p, spec.get("kitchen"))
        ceil_changed = (p["scene_state"].get("kitchen") or {}).get("ceiling_mm") != ceil_before
        wall = self._wall_info(room, spec["wall_id"], p)
        fr = frame(wall)
        for mv in spec.get("moves") or []:  # 냉장고만 옮긴다. 장·위 수납장은 따라가지 않는다
            self._move_app(p, fr, wall, mv)
        pls = p["scene_state"]["placements"]
        mine = {x["placement_id"]: x for x in pls if (x.get("cab") or {}).get("run", {}).get("id") == rid}
        cfgs, rows, apps, n = {}, {t: [] for t in TIERS}, {}, 0
        by_id = {x["placement_id"]: x for x in pls}
        for tier in TIERS:
            for m in (spec.get("rows") or {}).get(tier, []):
                old = mine.get(m.get("id")) if m.get("id") else None
                linked = by_id.get((m.get("app") or {}).get("id") or "")
                cfg = self._run_cfg(m, old, linked["sku"] if linked and not linked.get("cab") else None)
                if old is not None:
                    mid = old["placement_id"]
                else:
                    n += 1
                    mid = self.db.next_id("pl") if commit else _fresh(f"new{n}", by_id.keys() | cfgs.keys())
                row = {"id": mid, "gap_mm": max(0, round(float(m.get("gap_mm", 0) or 0)))}
                if absolute:
                    row["s_mm"] = None if m.get("s_mm") is None else round(float(m["s_mm"]), 1)
                    row["fill"] = True if m.get("fill") is None else bool(m["fill"])
                if m.get("over"):
                    cfg, s_over = self._over_cfg(p, fr, wall, cfg, m)
                    if row.get("s_mm") is None:
                        row["s_mm"] = s_over
                cfgs[mid] = cfg
                rows[tier].append(row)
                if "app" in m:
                    apps[mid] = m["app"]
        if absolute:
            for t in TIERS:  # 이미 놓은 가전을 감싸는 장: 장 안 가전 자리가 그 가전 가운데에 오게 (가전은 옮기지 않는다)
                for r in rows[t]:
                    y = by_id.get((apps.get(r["id"]) or {}).get("id") or "")
                    if r.get("s_mm") is None and y is not None and not y.get("cab"):
                        rule = self._bay_rule({"cab": cfgs[r["id"]]}, y["sku"])
                        x_off = bay.geometry(rule, cfgs[r["id"]])["x_mm"] if rule else 0
                        r["s_mm"] = round(to_s(fr, y["center_xz"])[0] - x_off - cfgs[r["id"]]["outer_mm"]["w"] / 2, 1)
            cands = self._auto_spots(p, fr, wall, rows, cfgs)
        else:
            cands = {}
        notes = []
        if spec.get("align"):
            ids = [r["id"] for r in rows["base"]]
            fixed, notes = align_counter([cfgs[i] for i in ids])
            cfgs.update(zip(ids, fixed))
        if spec.get("align_front"):
            notes += self._align_front(rows, cfgs, apps, by_id)
        # 감쌀 가전이 원래 있던 자리 (옮긴 만큼 알려 주려고)
        before = {a["id"]: copy.deepcopy(by_id[a["id"]]) for a in apps.values() if a and a.get("id") in by_id}
        run = {"run_id": rid, "wall_id": wall["wall_id"], "room": spec.get("room") or (old_run or {}).get("room"),
               "start_mm": {t: max(-2000, min(20000, round(float((spec.get("start_mm") or {}).get(t, 0) or 0)))) for t in TIERS},
               "rows": rows}
        # 빠진 장은 지운다. 그 장에 연결만 한 가전은 남기고, 장과 같이 만든 가전만 같이 뺀다
        keep = set(cfgs)
        gone = {i for i in mine if i not in keep}
        self._drop_cabs(p, gone)
        if old_run is not None:
            runs.remove(old_run)
        runs.append(run)
        anchor = spec.get("anchor_app")
        if anchor:
            notes += self._run_anchor(room, run, cfgs, wall, apps, by_id.get(anchor))
        self._run_place(room, p, run, cfgs, wall)
        for mid, app in apps.items():
            self._run_link(p, mid, app)
        self._auto_judge(room, p, fr, run, cfgs, cands)
        self._rejudge_all(room, p)
        notes += self._run_moved(p, apps, before)
        if ceil_changed:
            self._asm_fit_ceiling(room, p)  # 천장 높이를 확인했으면 설계안 상부장을 천장 쪽으로 키운다 (위는 마감판)
        self._asm_refresh(room, p)  # 빌트인 설계안의 세트면 연속 상판·걸레받이를 다시 맞춘다
        return self._run_report(room, p, run, wall, notes)

    # ---- 직접 조립: 빈 자리 제안 · 냉장고 위 수납장 · 냉장고만 옮기기 ----
    def _cat(self, sku: str) -> str | None:
        try:
            return self.catalog.get(sku).category
        except Exception:
            return None

    def _fridge_on(self, fr: dict, y: dict) -> dict:
        """놓인 냉장고 → 정면도 자리 {s0, s1, w, h, front_mm, back_mm} (mm)."""
        w, h, d = (v * 1000 for v in y["size_m"])
        sc, off = to_s(fr, y["center_xz"])
        return {"s0": round(sc - w / 2, 1), "s1": round(sc + w / 2, 1), "w": w, "h": h, "front_mm": round(off + d / 2, 1),
                "back_mm": round(off - d / 2, 1), "base_mm": round((y.get("base_m") or 0) * 1000)}

    def _move_app(self, p: dict, fr: dict, wall: dict, mv: dict) -> None:
        """냉장고만 옮긴다. 맞춤장 안이면 장은 그대로 두고 장 안에서 옆으로(cab_off_mm), 아니면 이 벽 앞 그 자리로 (등은 벽에서 5 mm)."""
        pls = p["scene_state"]["placements"]
        y = next((q for q in pls if q["placement_id"] == mv["id"]), None)
        if y is None or y.get("cab") or str(y.get("sku", "")).startswith(PREFIX) or self._cat(y["sku"]) not in FRIDGE_CATS:
            raise self._invalid("옮길 냉장고가 없어요")
        w, _h, d = (v * 1000 for v in y["size_m"])
        if y.get("in_cab"):
            cab = next(q for q in pls if q["placement_id"] == y["in_cab"])
            mid, _ = self._cab_slot(cab, y["size_m"], y["sku"], 0)
            off = (mv["s_mm"] + w / 2) - to_s(fr, mid)[0]
            off = max(-APP_OFF_MAX_MM, min(APP_OFF_MAX_MM, round(off, 1)))
            if abs(off) < 0.5:
                y.pop("cab_off_mm", None)
            else:
                y["cab_off_mm"] = off
            return
        y["center_xz"] = from_s(fr, mv["s_mm"] + w / 2, WALL_GAP_MM + d / 2)
        y["yaw_rad"], y["wall_id"] = fr["yaw"], wall["wall_id"]
        y.pop("slot", None)

    def _over_cfg(self, p: dict, fr: dict, wall: dict, cfg: dict, m: dict) -> tuple[dict, float]:
        """'냉장고 위 수납장 추가': 그 냉장고 위, 공식 상부 여유만큼 띄운 자리와 크기. 공간이 모자라면 놓지 않는다."""
        y = next((q for q in p["scene_state"]["placements"] if q["placement_id"] == m["over"]), None)
        if y is None or self._cat(y.get("sku", "")) not in FRIDGE_CATS:
            raise self._invalid("위에 수납장을 둘 냉장고가 없어요")
        f = self._fridge_on(fr, y)
        ceil = wall.get("ceiling") or {}
        slot = niche.over_slot(self.cab_rules.get(y["sku"]), f, ceil.get("mm") if ceil.get("ok") else None)
        if not slot["ok"]:
            raise self._invalid(slot["reason"])
        if not m.get("dims_by"):
            cur = {**cfg, "outer_mm": {"w": slot["w_mm"], "h": slot["h_mm"], "d": slot["d_mm"]}, "base_mm": slot["base_mm"]}
            pre = cfg.get("preset")
            cfg = self._cab_cfg(cur)
            if pre:
                cfg["preset"] = pre
        cfg["over"] = m["over"]
        return cfg, slot["s_mm"]

    def _wall_things(self, p: dict, fr: dict, lay: dict, skip: set) -> list[dict]:
        """이 벽 앞에 놓인 것(세트 밖): 냉장고·다른 장·가구. 정면도에 그대로 보여 주고 빈 자리에서 뺀다."""
        out = []
        # '현재 위치 유지'로 찍은 보유 가전도 그 자리를 차지한다 (배치안이 옮기거나 덮지 않게)
        for y in p["scene_state"]["placements"] + self._owned_obstacles(p):
            if y["placement_id"] in skip or not y.get("size_m") or y.get("sku") in ("decor:window", "decor:door", "decor:rug"):
                continue
            sc, off = to_s(fr, y["center_xz"])
            turn = abs(((y["yaw_rad"] - fr["yaw"] + math.pi) % (2 * math.pi)) - math.pi)
            w, h, d = (v * 1000 for v in y["size_m"])
            if turn > math.pi / 4 and turn < 3 * math.pi / 4:
                w, d = d, w
            if off - d / 2 > NEAR_WALL_MM or off < 0 or sc + w / 2 < 0 or sc - w / 2 > lay["length_mm"]:
                continue
            if y.get("owned"):
                out.append({"id": y["placement_id"], "sku": y["sku"], "label": f"기존 {CAT_KO.get(y['sku'][6:], '가전')} (그대로 둠)",
                            "s0": round(sc - w / 2, 1), "s1": round(sc + w / 2, 1), "y0": 0, "y1": round(h),
                            "front_mm": round(off + d / 2, 1), "kind": "thing", "in_cab": None})
                continue
            cat = None if str(y["sku"]).startswith(PREFIX) else self._cat(y["sku"])
            y0 = round((y.get("base_m") or 0) * 1000)
            out.append({"id": y["placement_id"], "sku": y["sku"], "label": self._thing_label(y), "s0": round(sc - w / 2, 1), "s1": round(sc + w / 2, 1),
                        "y0": y0, "y1": round(y0 + h), "front_mm": round(off + d / 2, 1),
                        "kind": "fridge" if cat in FRIDGE_CATS else "cab" if y.get("cab") else "app" if cat else "thing",
                        "in_cab": y.get("in_cab")})
        return out

    def _auto_spots(self, p: dict, fr: dict, wall: dict, rows: dict, cfgs: dict) -> dict:
        """자리를 안 정한 새 모듈(+ 가구 추가): 그 높이 구간의 빈 자리 중 가장 왼쪽을 제안한다. 다른 장은 옮기지 않는다.
        돌려줌: 모듈 id → 다른 후보 자리들 (놓아 본 뒤 스캔 가구·문 열림에 걸리면 다음 후보로, _auto_judge)."""
        todo = [(t, r) for t in TIERS for r in rows[t] if r.get("s_mm") is None]
        cands = {}
        if not todo:
            return cands
        mine = set(cfgs)
        for t, r in todo:
            placed = {tt: [x for x in rows[tt] if x.get("s_mm") is not None] for tt in TIERS}
            lay = layout(wall, {"start_mm": {"base": 0, "wall": 0}, "rows": placed}, cfgs)
            things = [x for x in self._wall_things(p, fr, lay, mine) if x["y0"] < 2000]
            c = cfgs[r["id"]]
            for x in things:  # 세트 밖 물건(냉장고 등)도 자리를 차지한다
                for tt in ("base", "wall") if x["y1"] > 1400 else ("base",):
                    lay["usage"][tt]["free"] = [seg for a, b in lay["usage"][tt]["free"] for seg in _cut((a, b), (x["s0"], x["s1"]))]
            spots = fit_spots(lay, "wall" if t == "wall" else band(c), c["outer_mm"]["w"])
            if not spots:
                raise self._invalid(f"이 벽에 {josa(self._cab_label(c), '을를')} 놓을 빈 자리가 없어요. 다른 장을 옮기거나 줄여 주세요")
            r["s_mm"] = spots[0]
            cands[r["id"]] = spots
        return cands

    # 놓자마자 '불가'가 되는 까닭: 첫 자리로 제안하지 않는다
    AUTO_HARD = frozenset({"overlaps_object", "overlaps_placement", "hits_wall", "outside_room", "door_blocked"})

    def _auto_judge(self, room, p: dict, fr: dict, run: dict, cfgs: dict, cands: dict) -> None:
        """제안한 자리에 놓아 보고, 스캔 가구·다른 제품·벽·다른 벽 문 열림에 걸리면 다음 후보로 옮긴다.
        끝까지 다 걸리면 놓지 않고 까닭을 알려 준다 (놓자마자 '불가'인 장을 보여 주지 않는다)."""
        if not cands:
            return
        by = {x["placement_id"]: x for x in p["scene_state"]["placements"]}
        rows = {r["id"]: r for t in TIERS for r in run["rows"][t]}
        for mid, spots in cands.items():
            x, r = by.get(mid), rows.get(mid)
            if x is None or r is None:
                continue
            c = cfgs[mid]
            w, d = c["outer_mm"]["w"], c["outer_mm"]["d"]
            try:
                prod = self._item(x["sku"], x["size_m"])
            except Exception:
                continue
            why = None
            for s in spots[:400]:
                xz = from_s(fr, s + w / 2, WALL_GAP_MM + d / 2)
                res = self._judge(room, p, prod, Pose(tuple(xz), x["yaw_rad"], x.get("wall_id")), mid, base_m=x.get("base_m"))
                hard = [q.get("code") for q in res.reasons if q.get("code") in self.AUTO_HARD]
                if not hard:
                    r["s_mm"], x["center_xz"] = s, xz
                    break
                why = why or hard[0]
            else:
                raise self._invalid(f"이 벽에는 {josa(self._cab_label(c), '을를')} 둘 자리가 없어요. {self.AUTO_WHY.get(why, '')}")

    DOOR_CODES = frozenset({"blocks_door", "blocks_opening", "door_blocked"})

    AUTO_WHY = {"overlaps_object": "스캔한 가구와 겹쳐요. '가구 치우기'로 치우거나 다른 벽을 골라 주세요",
                "overlaps_placement": "놓아 둔 다른 가구·제품과 겹쳐요. 그 제품을 옮기거나 다른 벽을 골라 주세요",
                "door_blocked": "어디에 두어도 문이 열리는 자리에 걸려요. 다른 벽을 골라 주세요",
                "hits_wall": "맞은편 벽까지 깊이가 모자라요. 다른 벽을 골라 주세요",
                "outside_room": "방 밖으로 나가요. 다른 벽을 골라 주세요"}

    def _fridge_checks(self, p: dict, fr: dict, wall: dict, lay: dict, cfgs: dict, things: list[dict]) -> list[dict]:
        """이 벽의 냉장고마다: 장 안이면 그 장 판정, 벽에 그냥 둔 것이면 옆 장·위 수납장·벽과의 공식 여유 (niche.check)."""
        pls = {x["placement_id"]: x for x in p["scene_state"]["placements"]}
        blocks = [{"id": m["id"], "label": self._cab_label(cfgs[m["id"]]), "s0": m["s0"], "s1": m["s1"], "y0": m["y0"],
                   "y1": m["y0"] + cfgs[m["id"]]["outer_mm"]["h"], "front_mm": WALL_GAP_MM + cfgs[m["id"]]["outer_mm"]["d"]} for m in lay["modules"]]
        blocks += [x for x in things if x["kind"] in ("cab", "thing", "app")]
        out = []
        for t in things:
            if t["kind"] != "fridge":
                continue
            y = pls[t["id"]]
            f = self._fridge_on(fr, y)
            if y.get("in_cab"):
                chk = (pls.get(y["in_cab"]) or {}).get("cab_check") or {}
                rv = chk.get("review") or {}
                items = [{k: i.get(k) for k in ("code", "label", "verdict", "verdict_ko", "need_mm", "have_mm", "note", "action")}
                         for g in rv.get("groups", []) for i in g["items"] if g["key"] in ("size", "door")]
                check = {"verdict": chk.get("verdict", "unknown"), "verdict_ko": chk.get("verdict_ko", "판정 불가"),
                         "summary": chk.get("summary", "넣을 가전의 공식 기준을 확인하지 못했어요"), "items": items, "rule_id": chk.get("rule_id")}
            else:
                low = [b for b in blocks if b["y0"] < f["h"] - 1 and b["y1"] > 1]
                lefts = [b for b in low if b["s1"] <= f["s0"] + 50 and b["s0"] < f["s0"]]
                rights = [b for b in low if b["s0"] >= f["s1"] - 50 and b["s1"] > f["s1"]]
                L = lay["length_mm"]

                def side(bs, gap_of, s_wall, edge):
                    if bs:
                        b = max(bs, key=lambda b: -gap_of(b))
                        return {"gap_mm": round(gap_of(b), 1), "kind": "cab", "label": b["label"], "front_diff": round(b["front_mm"] - f["front_mm"], 1)}
                    if edge > 0:  # 이어진 옆 벽
                        return {"gap_mm": round(s_wall, 1), "kind": "wall", "label": "옆 벽", "front_diff": None}
                    return None
                left = side(lefts, lambda b: f["s0"] - b["s1"], f["s0"], fr["left"])
                right = side(rights, lambda b: b["s0"] - f["s1"], L - f["s1"], fr["right"])
                ups = [b for b in blocks if b["y0"] >= f["h"] - 50 and min(b["s1"], f["s1"]) - max(b["s0"], f["s0"]) > 100]
                up = min(ups, key=lambda b: b["y0"]) if ups else None
                above = {"gap_mm": round(up["y0"] - f["h"] - f["base_mm"], 1), "label": up["label"]} if up else None
                check = niche.check(self.cab_rules.get(y["sku"]), f, left, right, above)
            out.append({"id": t["id"], "sku": y["sku"], "label": t["label"], "in_cab": y.get("in_cab"), "off_mm": y.get("cab_off_mm") or 0,
                        **{k: f[k] for k in ("s0", "s1", "h", "front_mm")}, "check": check})
        return out

    def _required(self, p: dict) -> dict:
        pls = p["scene_state"]["placements"]
        cabs = [{"kind": x["cab"]["kind"], "preset": x["cab"].get("preset"), "verdict": (x.get("cab_check") or {}).get("verdict")}
                for x in pls if x.get("cab")]
        cats = [c for c in (self._cat(y["sku"]) for y in pls if not str(y.get("sku", "")).startswith(PREFIX)) if c]
        kk = p["scene_state"].get("kitchen") or {}
        return kitchen_req.status(kk.get("scope", "full"), bool(kk.get("keep_sink")), cabs, cats)

    # ---- 가전 기준 맞춤장 (docs/specs/appliance-bay.md) ----
    def _run_anchor(self, room, run: dict, cfgs: dict, wall: dict, apps: dict, app: dict | None) -> list[str]:
        """감쌀 가전이 놓여 있던 자리에 가전 장을 맞춘다: 장 안 가전 자리(칸 가운데)가 원래 가전 가운데와 옆으로 같게 시작 위치를 정한다.
        벽 끝을 넘으면 벽 안으로 당기고 그만큼 옮겨진다고 알린다."""
        if app is None or app.get("cab"):
            raise self._invalid("기준으로 삼을 가전이 없어요")
        mid = next((m for m, a in apps.items() if a and a.get("id") == app["placement_id"]), None)
        if mid is None or mid not in {r["id"] for r in run["rows"]["base"]}:
            raise self._invalid("기준 가전을 넣을 장이 세트 아래 줄에 있어야 해요")
        run["start_mm"]["base"] = 0
        lay = layout(wall, run, cfgs)
        m = next(x for x in lay["modules"] if x["id"] == mid)
        rule = self._bay_rule({"cab": cfgs[mid]}, app["sku"])
        x_off = bay.geometry(rule, cfgs[mid])["x_mm"] if rule else 0
        du, _df = self._local({"center_xz": m["center_xz"], "yaw_rad": m["yaw_rad"]}, app["center_xz"])
        want = round(du - x_off)
        row = [x for x in lay["modules"] if x["tier"] == "base"]
        lo, hi = -row[0]["s0"], lay["length_mm"] - row[-1]["s1"]
        start = max(lo, min(hi, want)) if hi >= lo else want
        run["start_mm"]["base"] = max(-2000, min(20000, start))
        return [f"벽 끝 때문에 가전 장이 원래 가전 자리에서 옆으로 {abs(start - want):,} mm 옮겨져요"] if abs(start - want) > 1 else []

    def _run_moved(self, p: dict, apps: dict, before: dict) -> list[str]:
        """감싼 가전이 원래 자리에서 옮겨진 거리 (장 기준 옆·앞 mm). 미리보기에서 보여 주고, 적용해야 옮긴다."""
        notes = []
        pls = {x["placement_id"]: x for x in p["scene_state"]["placements"]}
        for mid, a in apps.items():
            y0 = before.get((a or {}).get("id"))
            cab = pls.get(mid)
            if y0 is None or cab is None or not cab.get("cab_check"):
                continue
            y1 = pls[y0["placement_id"]]
            du, df = self._local({"center_xz": y0["center_xz"], "yaw_rad": cab["yaw_rad"]}, y1["center_xz"])
            moved = {"lateral": round(du, 1), "front": round(df, 1)}
            if "review" in cab["cab_check"]:
                cab["cab_check"]["review"]["moved_mm"] = moved
            if abs(du) > 1 or abs(df) > 1:
                parts = ([f"옆으로 {abs(round(du)):,} mm"] if abs(du) > 1 else []) + ([f"{'앞' if df > 0 else '뒤'}로 {abs(round(df)):,} mm"] if abs(df) > 1 else [])
                notes.append(f"장에 맞춰 가전이 {' · '.join(parts)} 옮겨져요 (적용해야 옮겨요)")
        return notes

    def _align_front(self, rows: dict, cfgs: dict, apps: dict, by_id: dict) -> list[str]:
        """'앞면 맞추기': 새로 설계하는 옆 장 깊이를 가전 장 깊이에 맞춘다 (등은 벽에 붙어 있으니 앞면이 한 줄이 된다).
        냉장고장 옆 키큰장은 냉장고장 깊이로, 식기세척기 자리 옆 하부장은 그 깊이로. 기존 장(실측)은 바꾸지 않고 알린다."""
        notes = []
        ids = [r["id"] for r in rows["base"]]
        for i, mid in enumerate(ids):
            c = cfgs[mid]
            if c["kind"] not in ("fridge", "dishwasher") or c.get("mode") == "existing":
                continue
            a = apps.get(mid) or {}
            sku = a.get("sku") or (by_id.get(a.get("id") or "") or {}).get("sku")
            if not self._bay_rule({"cab": c}, sku):
                continue
            want_band = "tall" if c["kind"] == "fridge" else "base"
            for j in (i - 1, i + 1):
                if not 0 <= j < len(ids):
                    continue
                o = cfgs[ids[j]]
                if band(o) != want_band or KINDS[o["kind"]].get("host") or o["outer_mm"]["d"] == c["outer_mm"]["d"]:
                    continue
                label = self._cab_label(o)
                if o.get("mode") == "existing":
                    notes.append(f"{label}은 실측한 기존 장이라 깊이를 그대로 뒀어요")
                    continue
                o = copy.deepcopy(o)
                old_d = o["outer_mm"]["d"]
                o["outer_mm"]["d"] = c["outer_mm"]["d"]
                try:
                    cfgs[ids[j]] = self._cab_cfg(o)
                except Exception:
                    notes.append(f"{label} 깊이를 {c['outer_mm']['d']:,} mm로 바꿀 수 없어 그대로 뒀어요")
                    continue
                notes.append(f"{label} 깊이를 {old_d:,} → {c['outer_mm']['d']:,} mm로 바꿔 앞면을 맞췄어요. 문 열림을 다시 봐 주세요")
        return notes

    def _drop_cabs(self, p: dict, ids: set[str]) -> None:
        if not ids:
            return
        pls = p["scene_state"]["placements"]
        for y in pls:
            if y.get("in_cab") in ids and not y.get("cab_made", True):
                y.pop("in_cab")
        p["scene_state"]["placements"] = [y for y in pls if y["placement_id"] not in ids
                                          and not (y.get("in_cab") in ids and y.get("cab_made", True))]

    def _run_place(self, room, p: dict, run: dict, cfgs: dict, wall: dict | None = None) -> dict:
        """세트 순서대로 장 자리를 다시 잡는다 (없는 장은 만든다)."""
        wall = wall or self._wall_info(room, run["wall_id"], p)
        lay = layout(wall, run, cfgs)
        pls = p["scene_state"]["placements"]
        by = {x["placement_id"]: x for x in pls}
        for m in lay["modules"]:
            cfg = copy.deepcopy(cfgs[m["id"]])
            cfg["run"] = {"id": run["run_id"], "tier": m["tier"], "idx": m["idx"]}
            kind = cfg["kind"]
            x = by.get(m["id"])
            if x is None:
                x = {"placement_id": m["id"], "zone_id": None, "color": None, "hex": None, "verdict": "unknown", "reasons": [],
                     "on": None, "tabletop": False, "kind": "decor"}
                pls.append(x)
                by[m["id"]] = x
            x["sku"] = f"{PREFIX}cab_{kind}"
            x["center_xz"], x["yaw_rad"], x["wall_id"] = m["center_xz"], m["yaw_rad"], run["wall_id"]
            x["size_m"] = [cfg["outer_mm"][a] / 1000 for a in "whd"]
            cfg.pop("top_fill_mm", None)
            if m.get("top_fill_mm"):  # 천장 마감판: 몸체(size_m)와 따로 그린다
                cfg["top_fill_mm"] = m["top_fill_mm"]
            x["cab"] = cfg
            if KINDS[kind].get("hang") or m["tier"] == "wall":
                x["base_m"], x["hung"] = m["y0"] / 1000, True
            else:
                x["base_m"] = 0.0
                x.pop("hung", None)
        return lay

    def _run_link(self, p: dict, cab_id: str, app: dict | None) -> None:
        """장에 가전: {id} = 이미 놓은 가전을 연결, {sku} = 그 모델을 새로 넣기, None = 빼기."""
        pls = p["scene_state"]["placements"]
        cab = next(x for x in pls if x["placement_id"] == cab_id)
        cur = next((y for y in pls if y.get("in_cab") == cab_id), None)
        owned_id = (app or {}).get("owned_id")
        if owned_id:
            if not app.get("sku") or app.get("id"):
                raise self._invalid("보유품 재사용은 모델(sku)과 보유품(owned_id)으로 지정해 주세요")
            self._validate_reuse(p, app["sku"], [owned_id], 1, cur["placement_id"] if cur else None)
        if app and app.get("id"):
            if cur is not None and cur["placement_id"] == app["id"]:
                return
            y = next((y for y in pls if y["placement_id"] == app["id"]), None)
            if y is None or y.get("cab") or str(y.get("sku", "")).startswith(PREFIX):
                raise self._invalid("연결할 가전이 없어요")
            self._cab_category_ok(cab["cab"]["kind"], y["sku"])
            self._unlink_app(p, cur)
            y["in_cab"], y["cab_made"] = cab_id, False
            return
        if app and app.get("sku"):
            if cur is not None and cur["sku"] == app["sku"]:
                if owned_id:
                    cur.update(purchase_source="owned", source_owned_id=owned_id)
                return
            prod = self._cab_category_ok(cab["cab"]["kind"], app["sku"])
            d = prod.product_dims_mm
            if d.w is None or d.h is None or d.d is None:
                raise self._invalid("제품 치수 정보가 없어 넣을 수 없어요")
            self._unlink_app(p, cur)
            opt = self._color_option(prod, None)
            size = [d.w / 1000, d.h / 1000, d.d / 1000]
            c, yaw = self._cab_slot(cab, size, app["sku"])
            pls.append({"placement_id": self.db.next_id("pl") if not cab_id.startswith("new") else f"{cab_id}_app", "sku": app["sku"],
                        "zone_id": None, "center_xz": c, "yaw_rad": yaw, "size_m": size, "wall_id": None,
                        "color": opt.color if opt else None, "hex": opt.hex_approx if opt else None, "verdict": "unknown",
                        "reasons": [], "base_m": 0.0, "on": None, "tabletop": False, "in_cab": cab_id, "cab_made": True,
                        **({"purchase_source": "owned", "source_owned_id": owned_id} if owned_id else {})})
            return
        self._unlink_app(p, cur)

    @staticmethod
    def _unlink_app(p: dict, y: dict | None) -> None:
        if y is None:
            return
        if y.get("cab_made", True):
            p["scene_state"]["placements"].remove(y)
        else:
            y.pop("in_cab", None)

    def _runs_sync(self, room, p: dict) -> None:
        """패널에서 장을 고치거나 지운 뒤: 남은 장으로 세트를 다시 늘어놓는다."""
        runs = p["scene_state"].get("cab_runs")
        if not runs:
            return
        by = {x["placement_id"]: x for x in p["scene_state"]["placements"] if x.get("cab")}
        for run in list(runs):
            for t in TIERS:
                run["rows"][t] = [r for r in run["rows"][t] if r["id"] in by and (by[r["id"]]["cab"].get("run") or {}).get("id") == run["run_id"]]
            if not any(run["rows"][t] for t in TIERS):
                runs.remove(run)
                continue
            try:
                self._run_place(room, p, run, {r["id"]: by[r["id"]]["cab"] for t in TIERS for r in run["rows"][t]})
            except Exception:  # 벽이 없어진 집(다시 스캔 등): 세트만 풀고 장은 그 자리에 둔다
                for t in TIERS:
                    for r in run["rows"][t]:
                        by[r["id"]]["cab"].pop("run", None)
                runs.remove(run)
        self._asm_refresh(room, p)

    def _run_detach(self, p: dict, x: dict) -> None:
        """3D에서 끌어 옮긴 장은 세트에서 뺀다 (다시 늘어놓을 때 제자리로 끌려가지 않게)."""
        r = (x.get("cab") or {}).pop("run", None)
        if not r:
            return
        for run in self._runs(p):
            if run["run_id"] == r["id"]:
                for t in TIERS:
                    run["rows"][t] = [m for m in run["rows"][t] if m["id"] != x["placement_id"]]

    # ---- 결과 ----
    def _run_report(self, room, p: dict, run: dict, wall: dict, notes: list[str]) -> dict:
        pls = p["scene_state"]["placements"]
        by = {x["placement_id"]: x for x in pls}
        cfgs = {r["id"]: by[r["id"]]["cab"] for t in TIERS for r in run["rows"][t]}
        lay = layout(wall, run, cfgs)
        mods, fit, util = [], [], []
        pre = presets()["by_id"]
        for m in lay["modules"]:
            x = by[m["id"]]
            c = x["cab"]
            app = next((y for y in pls if y.get("in_cab") == x["placement_id"]), None)
            src = "실측" if c["mode"] == "existing" else ("입력값" if c.get("dims_by") == "user" else "프리셋")
            label = pre.get(c.get("preset"), {}).get("label") or KINDS[c["kind"]]["label"]
            rv = (x.get("cab_check") or {}).get("review")
            host = bool(KINDS[c["kind"]].get("host"))
            role = ("measured" if c["mode"] == "existing" else "user" if c.get("dims_by") == "user"
                    else "proposal" if rv else "start" if host else "preset")
            mods.append({**m, "label": label, "kind": c["kind"], "dims_src": src, "verdict": x.get("verdict"),
                         "reasons": x.get("reasons", []), "app": app and {"id": app["placement_id"], "sku": app["sku"],
                                                                         "cab_made": app.get("cab_made", True)},
                         "bay": rv, "dims_role": role})
            if KINDS[c["kind"]].get("host"):
                chk = x.get("cab_check")
                if chk:
                    fit.append({"id": m["id"], "label": label, "verdict": chk["verdict"], "verdict_ko": chk["verdict_ko"],
                                "summary": chk["summary"], "rule_id": chk.get("rule_id")})
                else:
                    fit.append({"id": m["id"], "label": label, "verdict": "unknown", "verdict_ko": "확인 필요",
                                "summary": "넣을 가전 모델을 고르거나, 빈 공간 치수를 실측으로 넣어 주세요. 설치 기준 확인 필요", "rule_id": None})
                for chk_line in (chk or {}).get("checks", []):
                    if chk_line["code"] in HEAT_CODES:
                        util.append({"id": m["id"], "label": f"{label} · {chk_line['label']}", "status": chk_line["status"],
                                     "detail": chk_line["detail"]})
            for code, what, detail in UTILITY_NOTES.get(c["kind"], ()):
                util.append({"id": m["id"], "label": f"{label} · {what}", "status": "site", "detail": detail, "code": code})
            if c["kind"] == "tvwall":
                pp = c["parts"]
                util.append({"id": m["id"], "label": f"{label} · 배선 통로", "status": "ok" if pp.get("cable") else "check",
                             "detail": "TV 칸 뒤에 배선 통로를 둬요" if pp.get("cable") else "배선 통로가 없어요. 선이 앞으로 드러날 수 있어요"})
                util.append({"id": m["id"], "label": f"{label} · 통풍", "status": "ok" if pp.get("vent", 0) >= 50 else "check",
                             "detail": f"TV 둘레 통풍 여유 {pp.get('vent', 0)} mm (TV 모델 설명서 값과 견줘 보세요)"})
        issues = list(lay["issues"])
        for mm in mods:  # 세트 밖 물건(가구·스캔 물건·벽)과 겹침은 배치 판정이 알려 준다
            for r in mm["reasons"]:
                if r.get("code") in ("overlaps_object", "overlaps_placement", "hits_wall", "outside_room", "door_blocked", "ceiling_low"):
                    issues.append({"code": r["code"], "level": "no" if mm["verdict"] == "no_fit" else "check", "id": mm["id"],
                                   "tier": mm["tier"], "s_mm": round(mm["s0"]), "label": f"{mm['label']}: {r['label']}"})
        sim = all(m["dims_src"] == "프리셋" for m in mods) and wall["source"] == "스캔"
        fr = frame(wall)
        things = self._wall_things(p, fr, lay, set(cfgs))
        fridges = self._fridge_checks(p, fr, wall, lay, cfgs, things)
        for f in fridges:
            if f["in_cab"] or f["check"]["verdict"] == "fit":
                continue
            bad = [i for i in f["check"]["items"] if i["verdict"] == f["check"]["verdict"]]
            issues.append({"code": "fridge_" + f["check"]["verdict"], "level": "no" if f["check"]["verdict"] == "no_fit" else "check",
                           "id": f["id"], "tier": None, "s_mm": round(f["s0"]),
                           "label": f"{f['label']}: {bad[0]['note'] if bad else f['check']['summary']}"})
        kk = p["scene_state"].get("kitchen") or {}
        scope = kk.get("scope", "full")
        kitchen = {"scope": scope, "scope_ko": kitchen_req.SCOPE_KO.get(scope, ""), "keep_sink": bool(kk.get("keep_sink")),
                   "ceiling": wall.get("ceiling") or self._ceiling(room, p, wall["wall_id"])}
        return {"run": run, "wall": {"wall_id": wall["wall_id"], "length_mm": lay["length_mm"], "source": wall["source"]},
                "modules": mods, "usage": lay["usage"], "issues": issues, "openings": lay["openings"], "fit": fit,
                "utilities": util, "notes": notes, "simulation": sim, "kitchen": kitchen, "required": self._required(p),
                "fridges": fridges, "others": [x for x in things if not x.get("in_cab")]}

    def preview_run(self, pid: str, spec: dict) -> dict:
        """저장하지 않고 세트를 놓아 본다. 사본 장면(scene_state)도 같이 돌려줘 화면이 그대로 그린다."""
        room, p = self.get_room(pid), copy.deepcopy(self.get_project(pid))
        out = self._run_apply(room, p, spec, commit=False)
        out["scene_state"] = p["scene_state"]
        out["preview"] = True
        return out

    def confirm_run(self, pid: str, spec: dict) -> dict:
        room, p = self.get_room(pid), self.get_project(pid)
        before = {(r["id"], r.get("s_mm")) for run in self._runs(p) for t in TIERS for r in run["rows"][t]}
        rep = self._run_apply(room, p, spec, commit=True)
        # 직접 조립하는 편집기: 문·통로 앞에는 새로 놓거나 옮겨 놓지 못한다 (예전에 저장한 장은 그대로 두고 문제로만 알린다)
        moved = {m["id"] for m in rep["modules"] if (m["id"], m["s0"]) not in before}
        door = spec.get("absolute") and next((i for i in rep["issues"] if i["id"] in moved and i["code"] in self.DOOR_CODES), None)
        if door:
            raise self._invalid(f"{door['label']}. 문·통로 앞에는 장을 놓을 수 없어요. 옆으로 옮겨 주세요")
        self._save_project(p)
        out = self._rebuild(pid)
        out["run"] = rep
        return out

    def delete_run(self, pid: str, run_id: str) -> dict:
        room, p = self.get_room(pid), self.get_project(pid)
        run = next((r for r in self._runs(p) if r["run_id"] == run_id), None)
        if run is None:
            raise self._invalid(f"없는 세트: {run_id}")
        self._drop_cabs(p, {r["id"] for t in TIERS for r in run["rows"][t]})
        self._runs(p).remove(run)
        self._asm_refresh(room, p)
        self._rejudge_all(room, p)
        self._save_project(p)
        return self._rebuild(pid)

    def get_run(self, pid: str, run_id: str) -> dict:
        room, p = self.get_room(pid), self.get_project(pid)
        run = next((r for r in self._runs(p) if r["run_id"] == run_id), None)
        if run is None:
            raise self._invalid(f"없는 세트: {run_id}")
        return self._run_report(room, p, run, self._wall_info(room, run["wall_id"], p), [])


def _fresh(base: str, used) -> str:
    """미리보기 id: 이미 쓴 것이면 base_2, base_3 … (처음 하나는 예전과 같은 이름)."""
    if base not in used:
        return base
    i = 2
    while f"{base}_{i}" in used:
        i += 1
    return f"{base}_{i}"


def _cut(seg: tuple, hole: tuple) -> list[list[float]]:
    """빈 구간에서 물건 자리를 뺀다."""
    a, b = seg
    out = []
    if hole[0] > a:
        out.append([a, min(b, hole[0])])
    if hole[1] < b:
        out.append([max(a, hole[1]), b])
    return [x for x in out if x[1] - x[0] > 0.5]
