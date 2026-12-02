"""주방 레이아웃 탐색·기본 조합 추천 (docs/builtin-layout/PLAN.md Phase 3). LLM 없이, 같은 집이면 같은 결과.

- 후보: 일자형(벽마다, 키큰장 양쪽) · ㄱ자(코너로 이어진 두 벽) · ㄷ자(코너 두 개로 이어진 세 벽) · 11자(마주 보는 두 벽) · 일자+아일랜드.
  방 가로·세로가 아니라 실제 벽·코너·문·창으로 판단한다 (벽마다 autofill.zones).
- 후보마다 사본에 실제로 채워 보고(AssemblyMixin._asm_fill) 판정·지표로 점수를 낸다(recommender.layout_score).
  설치 불가·막힘이 있는 후보는 추천에서 뺀다. 같은 구조(색만 다른 것 포함)는 하나만. 모자라면 있는 만큼만.
- 저장은 고른 후보를 적용할 때만 한다.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math

from recommender.assembly import RULES
from recommender.autofill import zones
from recommender.layout_score import pick, score
from recommender.runs import TIERS, WALL_GAP_MM, frame, from_s

CORNER_TOL_M = 0.3   # 두 벽 안쪽 모서리가 이만큼 안이면 코너로 잇는다
BASE_D_MM = 600      # 하부장 깊이 (프리셋)
STAND_MM = 300       # 작업 삼각형: 장 앞면에서 이만큼 앞에 선 자리
MIN_SPAN_MM = 1800   # 하부 빈 구간이 이보다 짧은 벽은 레이아웃 후보로 쓰지 않는다
LAYOUT_KO = {"straight": "일자형", "l": "ㄱ자형", "u": "ㄷ자형", "galley": "11자형", "island": "일자형 + 아일랜드", "peninsula": "반도형"}
ALL = ["tall", "sink", "dishwasher", "cooktop"]


def _d(key: str) -> float:
    return RULES["design_defaults"][key]["value"]


class LayoutMixin:
    # ---- 벽 관계 ----
    def _walls_geo(self, room, p: dict) -> dict:
        out = {}
        for w in room.walls:
            fr = frame(self._wall_info(room, w.wall_id, p))
            L = fr["L"] * 1000
            out[w.wall_id] = {"fr": fr, "L": L, "ends": {"l": from_s(fr, 0, 0), "r": from_s(fr, L, 0)}}
        return out

    @staticmethod
    def _corners(geo: dict) -> list[tuple]:
        """(벽 A, A의 코너 쪽, 벽 B, B의 코너 쪽): 안쪽 모서리가 만나고 거의 직각인 두 벽."""
        out, ids = [], sorted(geo)
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                ra, rb = geo[a]["fr"]["r"], geo[b]["fr"]["r"]
                if abs(ra[0] * rb[0] + ra[1] * rb[1]) > 0.3:
                    continue
                for sa in ("l", "r"):
                    for sb in ("l", "r"):
                        if math.dist(geo[a]["ends"][sa], geo[b]["ends"][sb]) < CORNER_TOL_M:
                            out.append((a, sa, b, sb))
        return out

    @staticmethod
    def _facing(geo: dict) -> list[tuple]:
        """(벽 A, 벽 B, 두 면 사이 거리 mm): 마주 보고(안쪽 방향이 반대) 길이가 겹치는 두 벽."""
        out, ids = [], sorted(geo)
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                fa, fb = geo[a]["fr"], geo[b]["fr"]
                if fa["v"][0] * fb["v"][0] + fa["v"][1] * fb["v"][1] > -0.95:
                    continue
                pa, o = from_s(fa, 0, 0), from_s(fb, geo[b]["L"] / 2, 0)
                dist = ((o[0] - pa[0]) * fa["v"][0] + (o[1] - pa[1]) * fa["v"][1]) * 1000
                along = [((q[0] - pa[0]) * fa["r"][0] + (q[1] - pa[1]) * fa["r"][1]) * 1000 for q in geo[b]["ends"].values()]
                overlap = min(geo[a]["L"], max(along)) - max(0.0, min(along))
                if dist > 0 and overlap >= MIN_SPAN_MM:
                    out.append((a, b, round(dist)))
        return out

    def _span_ok(self, room, p: dict, wid: str) -> bool:
        ctx, _ = self._asm_ctx(room, p, wid, {"fridges": []}, None, set(), spec={"roles": ["none"]})
        return any(b - a >= MIN_SPAN_MM for a, b in zones(ctx)["base"])

    # ---- 후보 ----
    def _layout_specs(self, room, p: dict) -> list[dict]:
        geo = self._walls_geo(room, p)
        usable = {w for w in geo if self._span_ok(room, p, w)}
        res = round(WALL_GAP_MM + BASE_D_MM + _d("counter_overhang"))  # 옆 벽 장이 코너에서 차지하는 길이 (상판 앞 끝까지)
        other = {"l": "r", "r": "l"}
        specs = []
        for w in sorted(usable):
            for side in ("l", "r"):
                specs.append({"layout": "straight", "walls": [{"wall_id": w, "roles": ALL, "tall_side": side}]})
        corners = [c for c in self._corners(geo) if c[0] in usable and c[2] in usable]
        for a, sa, b, sb in corners:
            for x, sx, y, sy in ((a, sa, b, sb), (b, sb, a, sa)):  # x: 냉장고·싱크 벽(코너까지), y: 조리 벽(코너 자리 비우고 시작)
                specs.append({"layout": "l", "walls": [
                    {"wall_id": x, "roles": ["tall", "sink", "dishwasher"], "tall_side": other[sx], "corner": {sx: 0}},
                    {"wall_id": y, "roles": ["cooktop"], "tall_side": sy, "corner": {sy: res}, "lead": True}]})
        by_mid = {}
        for a, sa, b, sb in corners:  # ㄷ자: 가운데 벽이 양쪽 코너
            for x, sx, y, sy in ((a, sa, b, sb), (b, sb, a, sa)):
                by_mid.setdefault(y, {})[sy] = (x, sx)
        for mid, sides in sorted(by_mid.items()):
            if set(sides) != {"l", "r"} or sides["l"][0] == sides["r"][0]:
                continue
            (lw, ls), (rw, rs) = sides["l"], sides["r"]
            specs.append({"layout": "u", "walls": [
                {"wall_id": lw, "roles": ["tall"], "tall_side": other[ls], "corner": {ls: 0}},
                {"wall_id": mid, "roles": ["sink", "dishwasher"], "tall_side": "l", "corner": {"l": res, "r": res}, "lead": True},
                {"wall_id": rw, "roles": ["cooktop"], "tall_side": rs, "corner": {rs: res}, "lead": True}]})
        for a, b, dist in self._facing(geo):
            if a not in usable or b not in usable:
                continue
            aisle = dist - 2 * (BASE_D_MM + WALL_GAP_MM + _d("counter_overhang"))
            if aisle >= _d("galley_aisle_min"):
                specs.append({"layout": "galley", "aisle_mm": round(aisle), "walls": [
                    {"wall_id": a, "roles": ["tall", "sink", "dishwasher"], "tall_side": None},
                    {"wall_id": b, "roles": ["cooktop"], "tall_side": None, "lead": True}]})
            need = BASE_D_MM + WALL_GAP_MM + _d("counter_overhang") + 2 * _d("island_aisle_min") + _d("island_d")
            if dist >= need:
                for x in (a, b):
                    specs.append({"layout": "island", "island": True, "walls": [{"wall_id": x, "roles": ALL, "tall_side": None}]})
            pen = min(_d("island_w"), dist - _d("island_aisle_min") - WALL_GAP_MM)
            if pen >= _d("peninsula_min_len"):  # 반도형: 줄 한쪽 끝에서 방 안쪽으로 뻗는 작업대 (맞은편 벽까지 통로가 남을 때만)
                for x in (a, b):
                    for side in ("l", "r"):
                        specs.append({"layout": "peninsula", "peninsula": {"side": side, "len": round(pen)}, "walls": [
                            {"wall_id": x, "roles": ALL, "tall_side": "r" if side == "l" else "l", "reserve": {side: round(_d("island_d"))}}]})
        for s in [s for s in specs if s["layout"] in ("straight", "l")]:  # 수납 중심: 냉장고 옆에 키큰 팬트리를 더한 후보
            specs.append({**copy.deepcopy(s), "pantry": True})
        return specs

    def _asm_peninsula(self, room, q: dict, wid: str, pen: dict) -> dict | None:
        """반도형 작업대: 줄 끝 비워 둔 자리(island_d)에 벽에 붙여 방 안쪽으로 뻗는 수납형 작업대. 판정이 막히면 None."""
        fr = frame(self._wall_info(room, wid, q))
        L, d, ln = fr["L"] * 1000, _d("island_d"), pen["len"]
        s = d / 2 if pen["side"] == "l" else L - d / 2
        cfg = self._cab_cfg({"kind": "island_storage", "outer_mm": {"w": ln, "h": 900, "d": d}, "parts": {"attach_wall": True}})
        # 앞면(수납 쪽)이 줄 쪽을 보게: 왼쪽 끝이면 오른쪽(+r), 오른쪽 끝이면 왼쪽. r은 v를 −90° 돌린 방향
        yaw = fr["yaw"] + (-math.pi / 2 if pen["side"] == "l" else math.pi / 2)
        x = {"placement_id": "asm_island", "sku": "decor:cab_island_storage", "zone_id": None, "color": None, "hex": None,
             "verdict": "unknown", "reasons": [], "on": None, "tabletop": False, "kind": "decor",
             "center_xz": from_s(fr, s, WALL_GAP_MM + ln / 2), "yaw_rad": yaw, "wall_id": None,
             "size_m": [ln / 1000, 0.9, d / 1000], "base_m": 0.0, "cab": cfg}
        q["scene_state"]["placements"].append(x)
        self._rejudge_all(room, q)
        if x.get("verdict") == "no_fit":
            q["scene_state"]["placements"].remove(x)
            return None
        return {"placement_id": "asm_island", "w": ln, "d": d, "aisle_mm": _d("island_aisle_min"), "peninsula": True}

    def _try_spec(self, room, p0: dict, spec: dict, apps: dict) -> tuple[dict, dict | None]:
        """후보 하나를 사본에 채워 본다. 돌려줌: (결과, 사본 프로젝트 | 실패면 None). spec의 tall_side는 실제 고른 쪽으로 채운다."""
        q = copy.deepcopy(p0)
        self._asm_clear(q)  # 지금 설계안(이전 조합)은 새 조합으로 바뀌니 빼고 본다. 손으로 만든 세트·가구는 그대로
        plans, reps = [], []
        for w in spec["walls"]:
            fs = {k: w[k] for k in ("roles", "corner", "lead", "reserve") if w.get(k) is not None}
            out = self._asm_fill(room, q, w["wall_id"], {**apps, "pantry": bool(spec.get("pantry"))}, w.get("tall_side"), False, fs)
            if not out["ok"]:
                return {"ok": False, "issues": out["plan"]["issues"]}, None
            w["tall_side"] = out["plan"]["tall_side"]
            plans.append((w["wall_id"], out["plan"]))
            reps.append(out["run"])
        island = None
        if spec.get("island"):
            island = self._asm_island(room, q, plans[0])
            if island is None:
                return {"ok": False, "issues": [{"code": "island_blocked", "level": "no", "label": "아일랜드 둘레 통로가 모자라거나 다른 것과 겹쳐요"}]}, None
        if spec.get("peninsula"):
            island = self._asm_peninsula(room, q, plans[0][0], spec["peninsula"])
            if island is None:
                return {"ok": False, "issues": [{"code": "peninsula_blocked", "level": "no",
                                                 "label": "반도형 작업대를 둘 통로가 모자라거나 다른 것과 겹쳐요"}]}, None
        asm = q["scene_state"]["kitchen_assembly"]
        asm["layout"] = spec["layout"]
        if island:
            asm["island"] = island
        reps = [self._run_report(room, q, next(r for r in self._runs(q) if r["run_id"] == rep["run"]["run_id"]),
                                 self._wall_info(room, wid, q), []) for (wid, _), rep in zip(plans, reps)]  # 다른 벽까지 다 놓은 뒤 다시 판정
        bad = [i["label"] for r in reps for i in r["issues"] if i["level"] == "no"]
        bad += [f"{f['label']}: {f['summary']}" for r in reps for f in r["fit"] if f["verdict"] == "no_fit"]
        return {"ok": True, "plans": plans, "reports": reps, "blocking": sorted(set(bad)), "island": island}, q

    def _asm_clear(self, q: dict) -> None:
        """설계안이 만든 세트·장·아일랜드를 장면에서 뺀다 (사본에서 다른 조합을 채워 볼 때)."""
        asm = q["scene_state"].pop("kitchen_assembly", None)
        if not asm:
            return
        rids = {r["run_id"] for r in asm.get("runs", [])}
        ids = {row["id"] for r in self._runs(q) if r["run_id"] in rids for t in TIERS for row in r["rows"][t]}
        if asm.get("island"):
            ids.add(asm["island"]["placement_id"])
        self._drop_cabs(q, ids)
        q["scene_state"]["cab_runs"] = [r for r in self._runs(q) if r["run_id"] not in rids]

    def _asm_island(self, room, q: dict, wall_plan: tuple) -> dict | None:
        """일자 줄 앞에 수납형 아일랜드: 가장 긴 작업대 가운데 맞은편에 통로(island_aisle_min)만큼 띄운다. 판정이 막히면 None."""
        wid, plan = wall_plan
        fr = frame(self._wall_info(room, wid, q))
        cts = plan["finishes"]["countertops"]
        if not cts:
            return None
        ct = max(cts, key=lambda c: c["s1"] - c["s0"])
        w = min(_d("island_w"), ct["s1"] - ct["s0"])
        if w < 2 * _d("storage_min_w"):
            return None
        d = _d("island_d")
        off = WALL_GAP_MM + BASE_D_MM + _d("counter_overhang") + _d("island_aisle_min") + d / 2
        cfg = self._cab_cfg({"kind": "island_storage", "outer_mm": {"w": w, "h": 900, "d": d}})
        x = {"placement_id": "asm_island", "sku": "decor:cab_island_storage", "zone_id": None, "color": None, "hex": None,
             "verdict": "unknown", "reasons": [], "on": None, "tabletop": False, "kind": "decor",
             "center_xz": from_s(fr, (ct["s0"] + ct["s1"]) / 2, off), "yaw_rad": fr["yaw"] + math.pi, "wall_id": None,
             "size_m": [w / 1000, 0.9, d / 1000], "base_m": 0.0, "cab": cfg}
        q["scene_state"]["placements"].append(x)
        self._rejudge_all(room, q)
        if x.get("verdict") == "no_fit":
            q["scene_state"]["placements"].remove(x)
            return None
        return {"placement_id": "asm_island", "w": w, "d": d, "aisle_mm": _d("island_aisle_min")}

    def _metrics(self, room, q: dict, res: dict) -> dict:
        pts, prep, store, fills, front = {}, 0.0, 0.0, [], True
        for (wid, plan), rep in zip(res["plans"], res["reports"]):
            fr = frame(self._wall_info(room, wid, q))
            for m in plan["modules"]:
                key = {"tall": "fridge" if m["kind"] == "fridge" else None, "sink": "sink", "cooktop": "cooktop"}.get(m["role"])
                if key and key not in pts:
                    xz = from_s(fr, m["s0"] + m["w"] / 2, WALL_GAP_MM + m["d"] + STAND_MM)
                    pts[key] = (xz[0] * 1000, xz[1] * 1000)
                if m["role"] in ("storage", "prep", "upper") or (m["role"] == "tall" and m["kind"] != "fridge"):
                    store += m["w"] * m["h"] * m["d"] / 1e6
            for ct in plan["finishes"]["countertops"]:
                used = sum(m["w"] for m in plan["modules"] if m["role"] in ("sink", "cooktop") and ct["s0"] - 0.5 <= m["s0"] < ct["s1"])
                prep += ct["s1"] - ct["s0"] - used
            fills.append((plan["fill_rate"] or {}).get("base") or 0)
            front = front and not any(i["code"] == "front_line" for i in rep["issues"])
        if res.get("island"):
            isl = res["island"]
            prep += isl["w"]
            store += isl["w"] * (900 - 30 - 80) * isl["d"] / 1e6  # 상판·다리 뺀 몸체
        return {"points": pts, "prep_mm": prep, "storage_l": store, "fill_rate": sum(fills) / len(fills) if fills else 0,
                "front_ok": front, "utilities_known": False}

    def assembly_candidates(self, pid: str, apps: dict | None = None) -> dict:
        """이 집에 맞는 기본 조합(최대 4개). 하우니·LLM 없이 규칙으로. 저장하지 않는다."""
        room, p0 = self.get_room(pid), self.get_project(pid)
        apps = apps or self._asm_default_apps()
        cands, why, specs = self._all_candidates(room, p0, apps)
        out = self._cands_out(cands, why, specs, apps, pick(cands))
        if not out["candidates"]:  # 안 되는 까닭이 벽 앞 물건이면 그렇게 알려 준다 (실제 집에서 0개일 때 다음에 할 일)
            hidden = set(p0["scene_state"].get("hidden_objects") or [])
            scanned = [o for o in room.objects if o.object_id not in hidden]
            placed = [x for x in p0["scene_state"]["placements"] if not x.get("cab")]
            if scanned or placed:
                out["note"] = (f"벽 앞을 막는 것이 있어 조합을 만들지 못했어요 (스캔한 가구 {len(scanned)}개, 놓아 둔 제품·가구 {len(placed)}개). "
                               "'가구 치우기'로 스캔 가구를 숨기거나 놓아 둔 것을 옮기면 다시 만들어요")
        return out

    def _all_candidates(self, room, p0: dict, apps: dict) -> tuple[list[dict], dict, list[dict]]:
        """이 집에서 되는 후보 전부 (점수 포함)와, 안 되는 레이아웃의 까닭. 지금 설계안은 바뀔 것이니 빼고 본다."""
        p0 = copy.deepcopy(p0)
        self._asm_clear(p0)
        specs = self._layout_specs(room, p0)
        cands, why = [], {}
        for spec in specs:
            res, q = self._try_spec(room, p0, spec, apps)
            if not res["ok"] and any(i["code"] == "no_room" for i in res["issues"]) and any("dishwasher" in w["roles"] for w in spec["walls"]):
                # 좁은 벽: 식기세척기를 빼면 들어가는지 (뺀 것은 카드에 까닭과 같이 보여 준다). 싱크·냉장고·조리기기는 빼지 않는다
                spec = {**copy.deepcopy(spec), "dropped": ["dishwasher"]}
                for w in spec["walls"]:
                    w["roles"] = [r for r in w["roles"] if r != "dishwasher"]
                res, q = self._try_spec(room, p0, spec, apps)
            if not res["ok"]:
                why.setdefault(spec["layout"], (res.get("issues") or [{}])[0].get("label"))
                continue
            sid = hashlib.sha1(json.dumps(spec, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]
            cands.append({"id": f"cand_{sid}", "spec": spec, "layout": spec["layout"], "walls": spec["walls"], "island": res["island"],
                          "pantry": bool(spec.get("pantry")),
                          "blocking": res["blocking"], "modules": sum(len(pl["modules"]) for _, pl in res["plans"]),
                          "_m": self._metrics(room, q, res), "_res": res})
        for c in cands:  # 막힌 후보도 제외 까닭으로 남긴다
            if c["blocking"]:
                why.setdefault(c["layout"], c["blocking"][0])
        if any(not c["blocking"] and not c["spec"].get("dropped") for c in cands):
            cands = [c for c in cands if not c["spec"].get("dropped")]  # 다 들어가는 조합이 있으면 식기세척기를 뺀 조합은 추천하지 않는다
        top = max((c["_m"]["storage_l"] for c in cands), default=0)
        for c in cands:
            c["score"] = score(c["_m"], {"storage_l": top})
        return cands, why, specs

    def _cands_out(self, cands: list[dict], why: dict, specs: list[dict], apps: dict, chosen: list[dict]) -> dict:
        out = []
        for c in chosen:
            res = c["_res"]
            checks = sorted({i["label"] for r in res["reports"] for i in r["issues"] if i["level"] == "check"}
                            | {f"{f['label']}: {f['summary']}" for r in res["reports"] for f in r["fit"] if f["verdict"] in ("unknown", "conditional")})
            out.append({"id": c["id"], "type": c["type"], "type_ko": c["type_ko"], "layout": c["layout"], "layout_ko": LAYOUT_KO[c["layout"]],
                        "spec": c["spec"], "score": c["score"], "checks": checks, "island": c["island"],
                        # 뺀 가전은 목록·금액에서도 뺀다 (카드에 없는 가전 값을 더하지 않게)
                        "apps": {**apps, **{k: None for k in c["spec"].get("dropped", [])}},
                        "notes": (["벽이 짧아 식기세척기 자리는 뺐어요"] if c["spec"].get("dropped") else [])
                        + (["냉장고 옆에 키큰 팬트리를 더했어요"] if c["spec"].get("pantry") else []),
                        "walls": [{"wall_id": wid, "roles": w["roles"], "fill_rate": pl["fill_rate"],
                                   "modules": [{"role": m["role"], "w": m["w"], "tier": m["tier"], "sku": m.get("sku")} for m in pl["modules"]]}
                                  for (wid, pl), w in zip(res["plans"], c["walls"])]})
        valid = len([c for c in cands if not c["blocking"]])
        return {"candidates": out, "tried": len(specs), "valid": valid,
                "valid_layouts": sorted({c["layout"] for c in cands if not c["blocking"]}),
                "excluded": [{"layout": k, "layout_ko": LAYOUT_KO[k], "why": why.get(k) or "이 집 벽 구조(코너·마주 보는 벽 거리·통로 폭)로는 만들 수 없어요"}
                             for k in LAYOUT_KO if k not in {c["layout"] for c in cands if not c["blocking"]}],
                "note": None if len(out) >= 3 else "이 집 구조로 서로 다른 조합을 3개 만들지 못했어요. 확인된 것만 보여 드려요"}

    def assembly_apply_candidate(self, pid: str, spec: dict, apps: dict | None, commit: bool) -> dict:
        """고른 조합을 장면에 적용한다. 미리보기는 사본만, 확정하면 독립 설계안으로 저장한다 (조합이 쓰지 않는 벽의 세트는 그대로)."""
        room, p0 = self.get_room(pid), self.get_project(pid)
        apps = apps or self._asm_default_apps()
        spec = copy.deepcopy(spec)
        res, q = self._try_spec(room, p0, spec, apps)
        if not res["ok"]:
            return {"ok": False, "issues": res["issues"]}
        if res["blocking"]:
            return {"ok": False, "issues": [{"code": "blocked", "level": "no", "label": x} for x in res["blocking"]]}
        if not commit:
            return {"ok": True, "preview": True, "spec": spec, "scene_state": q["scene_state"]}
        self._renumber(q)
        self._asm_remember(p0, q)  # 조합 적용도 되돌릴 수 있게
        p0["scene_state"] = q["scene_state"]
        self._save_project(p0)
        out = self._rebuild(pid)
        out["assembly_result"] = {"ok": True, "spec": spec}
        return out

    def _renumber(self, q: dict) -> None:
        """미리보기용 임시 id(run_new…, new…, asm_new, asm_island)를 저장 id로 바꾼다."""
        ss = q["scene_state"]
        ren = {x["placement_id"]: self.db.next_id("pl") for x in ss["placements"]
               if x["placement_id"].startswith("new") or x["placement_id"] == "asm_island"}
        rruns = {r["run_id"]: self.db.next_id("run") for r in ss.get("cab_runs") or [] if r["run_id"].startswith("run_new")}
        for x in ss["placements"]:
            x["placement_id"] = ren.get(x["placement_id"], x["placement_id"])
            if x.get("in_cab"):
                x["in_cab"] = ren.get(x["in_cab"], x["in_cab"])
            run = (x.get("cab") or {}).get("run")
            if run:
                run["id"] = rruns.get(run["id"], run["id"])
        for r in ss.get("cab_runs") or []:
            r["run_id"] = rruns.get(r["run_id"], r["run_id"])
            for t in TIERS:
                for row in r["rows"][t]:
                    row["id"] = ren.get(row["id"], row["id"])
        asm = ss["kitchen_assembly"]
        asm["assembly_id"] = self.db.next_id("asm")
        asm["status"] = "applied"
        if asm.get("island"):
            asm["island"]["placement_id"] = ren.get(asm["island"]["placement_id"], asm["island"]["placement_id"])
        for ar in asm["runs"]:
            ar["run_id"] = rruns.get(ar["run_id"], ar["run_id"])
            for cb in ar["cabinets"] + ar["slots"]:
                cb["placement_id"] = ren.get(cb.get("placement_id"), cb.get("placement_id"))
