"""빌트인 설계안 모듈 편집 (docs/builtin-layout/PLAN.md Phase 4): 폭 바꾸기 · 종류 바꾸기 · 지우기 · 잠금 · 전체 색 · 되돌리기.

- 편집 하나는 한 번에 적용된다(트랜잭션): 사본에서 바꿔 보고 막힘(불가)이 생기면 저장하지 않고 까닭을 돌려준다.
- 폭을 바꾸면 같은 줄의 가변 장(잠그지 않은 것)이 그만큼 줄거나 늘어 빈틈·겹침이 생기지 않게 한다. 맞출 수 없으면 바꾸지 않는다.
- 가전 장 폭은 여기서 바꾸지 않는다 (가전 교체 = assembly_swap, 모델 공식 기준).
- 상판·걸레받이·틈막이판·천장 마감은 세트를 다시 놓을 때 같이 다시 계산된다 (_run_apply → _asm_refresh).
- 설계안을 바꾸는 작업(자동 채움·조합 적용·가전 교체·모듈 편집·전체 색)은 바꾸기 전 장면을 쌓아 두어 되돌리기·다시 하기를 한다 (10번).
"""
from __future__ import annotations

import copy

from recommender.assembly import doors_for, rule
from recommender.cabinet import KINDS
from recommender.runs import TIERS, layout, presets

HIST_MAX = 10
STATE_KEYS = ("placements", "cab_runs", "kitchen_assembly", "kitchen")


class AsmEditMixin:
    # ---- 되돌리기 ----
    @staticmethod
    def _asm_snap(ss: dict) -> dict:
        return copy.deepcopy({k: ss.get(k) for k in STATE_KEYS})

    def _asm_remember(self, p_before: dict, p_after: dict) -> None:
        """설계안 작업을 저장할 때: 바꾸기 전 장면을 되돌리기 목록에 쌓고 다시 하기 목록은 비운다."""
        h = copy.deepcopy(p_before["scene_state"].get("asm_history") or {"past": [], "future": []})
        h["past"] = (h["past"] + [self._asm_snap(p_before["scene_state"])])[-HIST_MAX:]
        h["future"] = []
        p_after["scene_state"]["asm_history"] = h

    def assembly_undo(self, pid: str, redo: bool = False) -> dict:
        room, p = self.get_room(pid), self.get_project(pid)
        ss = p["scene_state"]
        h = ss.get("asm_history") or {"past": [], "future": []}
        src, dst = ("future", "past") if redo else ("past", "future")
        if not h[src]:
            raise self._invalid("다시 할 것이 없어요" if redo else "되돌릴 것이 없어요")
        snap = h[src].pop()
        h[dst] = (h[dst] + [self._asm_snap(ss)])[-HIST_MAX:]
        for k in STATE_KEYS:
            if snap.get(k) is None:
                ss.pop(k, None)
            else:
                ss[k] = snap[k]
        ss["asm_history"] = h
        self._rejudge_all(room, p)
        self._save_project(p)
        out = self._rebuild(pid)
        out["history"] = {"undo": len(h["past"]), "redo": len(h["future"])}
        return out

    # ---- 모듈 편집 ----
    def _asm_run(self, p: dict, run_id: str) -> tuple[dict, dict]:
        asm = self._asm(p)
        ar = next((r for r in (asm or {}).get("runs", []) if r["run_id"] == run_id), None)
        run = next((r for r in self._runs(p) if r["run_id"] == run_id), None)
        if ar is None or run is None:
            raise self._invalid(f"설계안에 없는 벽면 세트: {run_id}")
        return ar, run

    def assembly_module(self, pid: str, body: dict, commit: bool) -> dict:
        """body: {run_id, placement_id, action: resize|replace|delete|lock|unlock, w?, preset?, mode?: gap|expand|storage}"""
        room, p0 = self.get_room(pid), self.get_project(pid)
        p = copy.deepcopy(p0)
        ar, run = self._asm_run(p, body["run_id"])
        act, mid = body["action"], body["placement_id"]
        cab = next((c for c in ar["cabinets"] if c["placement_id"] == mid), None)
        if cab is None:
            raise self._invalid("설계안에 없는 장이에요")
        if act in ("lock", "unlock"):
            cab["locked"] = act == "lock"
            return self._asm_commit(pid, room, p0, p, ar, commit, [f"{'잠갔어요' if act == 'lock' else '잠금을 풀었어요'}"])
        if cab.get("locked"):
            raise self._invalid("잠근 장이에요. 잠금을 풀고 고쳐 주세요")
        by = {x["placement_id"]: x for x in p["scene_state"]["placements"]}
        wall = self._wall_info(room, run["wall_id"], p)
        cfgs = {r["id"]: by[r["id"]]["cab"] for t in TIERS for r in run["rows"][t]}
        lay = layout(wall, run, cfgs)
        mods = {m["id"]: m for m in lay["modules"]}
        tier = mods[mid]["tier"]
        rows = run["rows"][tier]
        widths = {r["id"]: cfgs[r["id"]]["outer_mm"]["w"] for r in rows}
        pos = {r["id"]: mods[r["id"]]["s0"] for r in rows}
        notes = []
        info = {c["placement_id"]: c for c in ar["cabinets"]}
        host = bool(KINDS[cfgs[mid]["kind"]].get("host"))
        if act == "resize":
            if host:
                raise self._invalid("가전 장 폭은 가전 모델 기준으로 정해져요. 가전을 바꿔 주세요")
            want = float(body["w"])
            lo, hi = (rule("storage_min_w"), rule("storage_max_w")) if cab.get("variable") else (want, want)
            if not lo - 0.5 <= want <= hi + 0.5:
                raise self._invalid(f"이 장은 {round(lo):,}~{round(hi):,} mm로만 만들 수 있어요")
            delta = want - widths[mid]
            take = self._absorb(rows, mid, -delta, widths, pos, info)
            if take is None:
                raise self._invalid("옆 장이 모두 잠겼거나 더 줄일·늘릴 수 없어 폭을 바꾸지 않았어요")
            widths[mid] = want
            for k, v in take.items():
                widths[k] += v
            notes.append(f"폭을 {round(want):,} mm로 바꾸고 옆 장 {len(take)}개를 맞췄어요")
        elif act == "replace":
            pre = presets()["by_id"].get(body.get("preset") or "")
            if pre is None:
                raise self._invalid("없는 장 종류예요")
            band = KINDS[pre["kind"]].get("band") or "base"
            if (band == "wall") != (tier == "wall") or KINDS[pre["kind"]].get("host") or host:
                raise self._invalid("같은 줄에 둘 수 있는 수납장 종류로만 바꿀 수 있어요")
            for r in rows:
                if r["id"] == mid:
                    r["_preset"] = pre["id"]
            notes.append(f"{pre['label']}(으)로 바꿨어요")
        elif act == "delete":
            mode = body.get("mode") or "gap"
            if mode == "storage":
                for r in rows:
                    if r["id"] == mid:
                        r["_preset"] = "wall_door" if tier == "wall" else "base_door"
                notes.append("그 자리를 수납장으로 바꿨어요")
            else:
                w = widths.pop(mid)
                rows[:] = [r for r in rows if r["id"] != mid]
                if mode == "expand":
                    take = self._absorb(rows, mid, w, widths, pos, info, removed=pos[mid])
                    if take is None:
                        raise self._invalid("옆 장을 넓혀 채울 수 없어요 (최대 폭·잠금). 비워 두거나 수납장으로 바꿔 주세요")
                    for k, v in take.items():
                        widths[k] += v
                    notes.append("옆 장을 넓혀 채웠어요")
                else:
                    notes.append("그 자리를 비워 뒀어요")
        else:
            raise self._invalid("모르는 편집이에요")
        # 같은 줄 장 자리를 다시 늘어놓는다: 원래 왼쪽 끝부터 폭 순서대로 (비워 둔 자리는 그대로 비운다)
        order = sorted(rows, key=lambda r: pos[r["id"]])
        if act == "delete" and (body.get("mode") or "gap") == "gap":
            new_pos = {r["id"]: pos[r["id"]] for r in order}
        else:
            x, new_pos = (min(pos[r["id"]] for r in order) if order else 0), {}
            if act == "delete" and order and pos[mid] < min(pos[r["id"]] for r in order):
                x = pos[mid]
            for r in order:
                new_pos[r["id"]] = x
                x += widths[r["id"]]
        spec_rows = {t: [] for t in TIERS}
        for t in TIERS:
            for r in sorted(run["rows"][t] if t != tier else order, key=lambda r: (new_pos.get(r["id"]) if t == tier else mods[r["id"]]["s0"])):
                row = {"id": r["id"], "s_mm": new_pos[r["id"]] if t == tier else mods[r["id"]]["s0"], "fill": r.get("fill", True), "gap_mm": 0}
                if t == tier and r["id"] in widths and abs(widths[r["id"]] - cfgs[r["id"]]["outer_mm"]["w"]) > 0.5:
                    row["outer_mm"] = {"w": widths[r["id"]]}
                    if "doors" in cfgs[r["id"]]["parts"] and not KINDS[cfgs[r["id"]]["kind"]].get("host"):
                        row["parts"] = {"doors": doors_for(widths[r["id"]])}
                if r.get("_preset"):
                    row["preset"] = r["_preset"]
                    row["outer_mm"] = {"w": widths.get(r["id"], cfgs[r["id"]]["outer_mm"]["w"])}
                    if (KINDS[cfgs[r["id"]]["kind"]].get("band") or "base") == "tall":  # 키큰장끼리 바꾸면 앞면(깊이)·윗면(높이)은 그대로
                        row["outer_mm"]["d"] = cfgs[r["id"]]["outer_mm"]["d"]
                        row["outer_mm"]["h"] = cfgs[r["id"]]["outer_mm"]["h"]
                spec_rows[t].append(row)
        rep = self._run_apply(room, p, {"run_id": run["run_id"], "wall_id": run["wall_id"], "absolute": True, "rows": spec_rows}, True)
        bad = [i["label"] for i in rep["issues"] if i["level"] == "no"]
        if bad:
            return {"ok": False, "kept": True, "issues": bad}
        return self._asm_commit(pid, room, p0, p, ar, commit, notes)

    @staticmethod
    def _absorb(rows: list[dict], mid: str, need: float, widths: dict, pos: dict, info: dict, removed: float | None = None) -> dict | None:
        """같은 줄 가변 장들이 need(mm, +면 넓힘·−면 좁힘)를 나눠 가진다. 가까운 장부터, 잠근 장·가전 장은 빼고. 못 하면 None."""
        if abs(need) < 0.5:
            return {}
        at = pos.get(mid, removed or 0)
        cands = sorted((r["id"] for r in rows if r["id"] != mid and info.get(r["id"], {}).get("variable") and not info.get(r["id"], {}).get("locked")),
                       key=lambda i: abs(pos[i] - at))
        out, left = {}, need
        for i in cands:
            lo, hi = info[i].get("min_w", rule("storage_min_w")), info[i].get("max_w", rule("storage_max_w"))
            room_ = (hi - widths[i]) if left > 0 else (lo - widths[i])
            step = min(left, room_) if left > 0 else max(left, room_)
            if abs(step) > 0.5:
                out[i] = step
                left -= step
            if abs(left) < 0.5:
                return out
        return None

    def _asm_commit(self, pid: str, room, p0: dict, p: dict, ar: dict, commit: bool, notes: list[str]) -> dict:
        self._asm_refresh(room, p)
        if not commit:
            return {"ok": True, "preview": True, "notes": notes, "scene_state": p["scene_state"]}
        self._asm_remember(p0, p)
        p0["scene_state"] = p["scene_state"]
        self._save_project(p0)
        out = self._rebuild(pid)
        out["assembly_result"] = {"ok": True, "notes": notes}
        return out

    # ---- 천장 높이 확인 뒤 ----
    def _asm_fit_ceiling(self, room, p: dict) -> None:
        """천장 높이를 확인하면: 설계안 상부장(가변)을 min(최대 높이, 천장 − 밑면)으로 키우고, 남는 곳은 천장 마감판(_fills)이 채운다."""
        asm = self._asm(p)
        if not asm:
            return
        ceil = (p["scene_state"].get("kitchen") or {}).get("ceiling_mm")
        if not ceil:
            return
        by = {x["placement_id"]: x for x in p["scene_state"]["placements"]}
        for ar in asm["runs"]:
            for cb in ar["cabinets"]:
                x = by.get(cb.get("placement_id"))
                if not x or cb.get("type") != "upper" or cb.get("locked") or not x.get("cab"):
                    continue
                base = x["cab"].get("base_mm") or rule("upper_base_mm")
                h = min(rule("upper_h_max"), ceil - base)
                if h < rule("storage_min_w") or abs(h - x["cab"]["outer_mm"]["h"]) < 0.5:
                    continue
                cur = {**x["cab"], "outer_mm": {**x["cab"]["outer_mm"], "h": h}}
                cfg = self._cab_cfg(cur)
                for k in ("run", "asm", "preset", "dims_by"):
                    if k in x["cab"]:
                        cfg[k] = x["cab"][k]
                x["cab"] = cfg
                x["size_m"] = [cfg["outer_mm"][a] / 1000 for a in "whd"]
        self._runs_sync(room, p)

    # ---- 전체 색 ----
    def assembly_finish(self, pid: str, finish: dict) -> dict:
        """설계안의 모든 장(아일랜드 포함) 마감을 한 번에: front·body·top·handle 중 준 것만. 장 하나씩 고를 필요가 없다."""
        room, p0 = self.get_room(pid), self.get_project(pid)
        p = copy.deepcopy(p0)
        n = self._asm_set_finish(p, finish)
        return self._asm_commit(pid, room, p0, p, self._asm(p), True, [f"장 {n}개 마감을 바꿨어요"])

    def _asm_set_finish(self, p: dict, finish: dict) -> int:
        """설계안 장 전부(아일랜드 포함)에 마감을 입힌다. 돌려줌: 바꾼 장 수."""
        asm = self._asm(p)
        if not asm:
            raise self._invalid("빌트인 설계안이 없어요")
        ids = {c["placement_id"] for r in asm["runs"] for c in r["cabinets"] if c.get("placement_id")}
        if asm.get("island"):
            ids.add(asm["island"]["placement_id"])
        n = 0
        for x in p["scene_state"]["placements"]:
            if x["placement_id"] in ids and x.get("cab"):
                cur = {**x["cab"], "finish": {**x["cab"]["finish"], **finish}}
                try:
                    cfg = self._cab_cfg(cur)
                except Exception as e:
                    raise self._invalid(str(e)) from None
                for k in ("run", "asm", "top_fill_mm", "preset", "over", "dims_by"):
                    if k in x["cab"]:
                        cfg[k] = x["cab"][k]
                x["cab"] = cfg
                n += 1
        asm["style"] = {**(asm.get("style") or {}), **finish}
        return n
