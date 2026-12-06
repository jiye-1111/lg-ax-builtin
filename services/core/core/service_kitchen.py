"""하우니로 시작: 빌트인 주방 비교 (docs/specs/hauni-kitchen.md).

흐름: 무엇을 들일지(need) → 품목별 후보 카드 → 여러 모델 고르기(picks) → 비교 케이스(곱집합) → 케이스마다 빌트인 배치 후보·판정
→ 순위(배치 가능 → 동선 → 색상) → 미리 보기 → 이 안 적용.
- 상태는 scene_state.hauni_kitchen에 둔다 (새로 고쳐도 케이스를 다시 열 수 있게). 배치는 '적용'해야만 바뀐다.
- 빌트인 배치는 벽면 맞춤가구 세트(service_runs)를 그대로 쓴다. 판정·겹침·문 가림은 그 코드가 한다 (화면 편집과 같은 검사).
- 하우니의 말(say)은 고른 상태를 바꾸는 명령으로만 바꾼다. 가격·할인·판정·순위는 여기 코드가 계산한다.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from datetime import date

from recommender import bay
from recommender.benefits import benefit_of
from recommender.cabinet import KINDS
from recommender.collide import bodies_from
from recommender.kitchen_cases import FLOW_BASIS, case_id, make_cases, price_summary, rank_cases, walk_flow
from recommender.runs import openings_on_wall, wall_axes

from .config import ROOT
from .decor import PREFIX

SLOTS = {
    "refrigerator": {"label": "냉장고", "cats": ("refrigerator",), "preset": "bay_fridge", "words": ("냉장고",)},
    "kimchi": {"label": "김치냉장고", "cats": ("kimchi_refrigerator",), "preset": "bay_fridge", "words": ("김치냉장고", "김치 냉장고", "김냉")},
    "cooktop": {"label": "인덕션", "cats": ("cooktop",), "preset": "bay_cooktop", "words": ("인덕션", "쿡탑", "전기레인지")},
    "dishwasher": {"label": "식기세척기", "cats": ("dishwasher",), "preset": "bay_dishwasher", "words": ("식기세척기", "식세기")},
}
ORDER = ("refrigerator", "kimchi", "dishwasher", "cooktop")
MAX_CANDIDATES = 6
MAX_PICKS = 3   # 품목마다 비교할 모델 수 (케이스가 너무 많아지지 않게)
STAND_M = 0.45  # 작업 자리: 장 앞면에서 이만큼 앞 (설계 비교용)
FLOW_PAD_M = 2.5
DISCOUNTS = ROOT / "data" / "catalog" / "discounts.json"
NUM_KO = {"한": 1, "하나": 1, "1": 1, "두": 2, "둘": 2, "2": 2}


def _hash(obj) -> str:
    return hashlib.sha1(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:12]


class KitchenMixin:
    # ---- 상태 ----
    @staticmethod
    def _kit(p: dict) -> dict:
        first = "hauni_kitchen" not in p["scene_state"]
        k = p["scene_state"].setdefault("hauni_kitchen", {})
        k.setdefault("brief", {"need": [], "owned": [], "purpose": None})
        k.setdefault("picks", {})
        k.setdefault("qty", {})
        k.setdefault("cases", [])
        k.setdefault("reuse", {})
        if first:
            for row in ((p["scene_state"].get("home") or {}).get("profile") or {}).get("planned") or []:
                slot = next((s for s in ORDER if row["category"] in SLOTS[s]["cats"]), None)
                if slot:
                    if slot not in k["brief"]["need"]:
                        k["brief"]["need"].append(slot)
                    if row.get("sku"):
                        k["picks"].setdefault(slot, []).append(row["sku"])
        return k

    @staticmethod
    def _selection_key(k: dict) -> str:
        need = (k.get("brief") or {}).get("need") or []
        picks = {s: v for s, v in (k.get("picks") or {}).items() if s in need and v}
        return _hash({"brief": {**(k.get("brief") or {}), "need": sorted(picks)}, "picks": picks,
                      "qty": {s: (k.get("qty") or {}).get(s, 1) for s in picks},
                      "reuse": {sku: ids for sku, ids in (k.get("reuse") or {}).items() if any(sku in v for v in picks.values())}})

    @staticmethod
    def _home_key(p: dict) -> str:
        """미리 보기가 낡았는지 보려고: 놓인 것·치운 것·세트가 바뀌면 달라진다."""
        ss = p["scene_state"]
        return _hash({"pl": [(x.get("placement_id"), x.get("sku"), x.get("center_xz"), x.get("yaw_rad"), x.get("size_m")) for x in ss["placements"]],
                      "hid": sorted(ss.get("hidden_objects") or []), "walls": sorted(ss.get("hidden_walls") or []),
                      "inventory": ss.get("home"), "selection": KitchenMixin._selection_key(ss.get("hauni_kitchen") or {})})

    def _discount_file(self) -> dict:
        """discounts.json (할인 시트에서 받은 값). 파일이 바뀌면 다시 읽는다."""
        if not DISCOUNTS.exists():
            return {}
        mt = DISCOUNTS.stat().st_mtime
        if getattr(self, "_disc_cache", (None, None))[0] != mt:
            d = json.loads(DISCOUNTS.read_text(encoding="utf-8"))
            self._disc_cache = (mt, d if isinstance(d, dict) else {"discounts": d})
        return self._disc_cache[1]

    def _discounts(self) -> list[dict]:
        return self._discount_file().get("discounts", [])

    def benefit(self, sku: str, price_krw) -> dict | None:
        """제품 하나의 할인 (recommender/benefits.py). 할인 정보가 없으면 None."""
        b = benefit_of(self._discount_file(), sku, price_krw)
        return b if b["status"] else None

    def benefits_meta(self) -> dict:
        d = self._discount_file()
        card = {k: v for k, v in (d.get("card") or {}).items() if k != "items"}
        # 결제 수단별 할인·단짝 번들·조건부 혜택: 웹이 놓은 제품 조합에 맞춰 계산한다 (apps/web/js/benefit.js)
        return {**(d.get("snapshot") or {}), "card": card, "payments": d.get("payments") or {},
                "bundles": d.get("bundles") or [], "offers": d.get("offers") or []}

    # ---- 후보 ----
    def _install_status(self, sku: str) -> dict:
        r = self.cab_rules.get(sku)
        if r:
            return {"status": "official", "label": "공식 설치 기준 있음", "rule_id": r["id"], "source_url": r.get("source_url")}
        return {"status": "needs_check", "label": "공식 빌트인 설치 기준 확인 필요", "rule_id": None, "source_url": None}

    def _candidates(self, slot: str) -> list[dict]:
        spec = SLOTS[slot]
        prods = [p for p in self.catalog.products if p.category in spec["cats"] and p.on_sale and not p.demo_only
                 and p.product_dims_mm.w and p.product_dims_mm.h and p.product_dims_mm.d]
        rank = {"built_in": 0, "built_in_look": 1, "freestanding": 2}
        prods.sort(key=lambda p: (0 if self.cab_rules.get(p.sku) else 1, rank[p.install_type],
                                  p.price_krw is None, p.price_krw or 0, p.sku))
        out, seen = [], set()
        for p in prods:
            fam = p.lineup_family or p.sku
            if fam in seen and not self.cab_rules.get(p.sku):
                continue  # 같은 제품군은 하나만 (공식 기준이 있는 모델은 다 보여 준다)
            seen.add(fam)
            inst = self._install_status(p.sku)
            d = p.product_dims_mm
            why = [{"built_in": "빌트인 전용", "built_in_look": "빌트인처럼 붙여 넣는 핏 모델", "freestanding": "프리스탠딩"}[p.install_type]]
            if inst["status"] == "official":
                why.append("LG 공식 설치 기준으로 장 치수를 맞출 수 있어요")
            out.append({"slot": slot, "sku": p.sku, "name": p.name, "install_type": p.install_type,
                        "dims_mm": {"w": d.w, "h": d.h, "d": d.d}, "price_krw": p.price_krw, "price_checked_at": p.price_checked_at,
                        "source_url": p.source_url, "colour": (p.cmf_options[0].color if p.cmf_options else None),
                        "hex": (p.cmf_options[0].hex_approx if p.cmf_options else None),
                        "reason": " · ".join(why), "install": inst})
            if len(out) >= MAX_CANDIDATES:
                break
        return out

    def _questions(self, k: dict) -> list[dict]:
        if k["brief"]["need"]:
            return []
        return [{"id": "need", "text": "새로 들일 가전을 골라 주세요", "options": [{"id": s, "label": SLOTS[s]["label"]} for s in ORDER]}]

    def _space(self, room, p: dict) -> dict:
        walls = []
        for w in room.walls:
            if w.wall_id in (p["scene_state"].get("hidden_walls") or []):
                continue
            info = self._wall_info(room, w.wall_id)
            L = math.dist(info["start"], info["end"]) - info["inset_start_m"] - info["inset_end_m"]
            if L >= 2.0:
                walls.append({"wall_id": w.wall_id, "length_m": round(L, 2), "source": info["source"]})
        walls.sort(key=lambda x: -x["length_m"])
        sinks = [o.object_id for o in room.objects if o.category == "sink" and o.object_id not in self._blocked_off(p)]
        return {"walls": walls[:4], "sinks": sinks}

    def _kitchen_view(self, room, p: dict) -> dict:
        k = self._kit(p)
        need = [s for s in ORDER if s in k["brief"]["need"]]
        cases = k["cases"]
        home = self._home(p)
        inventory = [{**o, "name": self._prod(o.get("sku")).name if o.get("sku") and self._prod(o["sku"]) else o["category"],
                      "slot": next((s for s in ORDER if o["category"] in SLOTS[s]["cats"]), None)} for o in home["owned"]]
        candidates = [{"slot": s, "label": SLOTS[s]["label"], "items": self._candidates(s)} for s in need]
        for group in candidates:
            for o in inventory:
                prod = self._prod(o["sku"]) if o.get("sku") else None
                if o["slot"] != group["slot"] or not prod or any(x["sku"] == prod.sku for x in group["items"]):
                    continue
                d = prod.product_dims_mm
                group["items"].append({"sku": prod.sku, "name": prod.name, "dims_mm": {"w": d.w, "h": d.h, "d": d.d},
                                       "price_krw": prod.price_krw, "price_checked_at": prod.price_checked_at,
                                       "source_url": prod.source_url, "reason": "우리 집에 등록한 보유 모델", "install": self._install_status(prod.sku)})
        return {"brief": k["brief"], "picks": k["picks"], "qty": k["qty"], "reuse": k["reuse"],
                "owned_inventory": inventory, "planned_inventory": home["profile"]["planned"], "questions": self._questions(k),
                "space": self._space(room, p), "candidates": candidates,
                "cases": cases, "compare": k.get("compare") or {"top": [], "ranked": [], "needs_check": [], "blocked": []},
                "applied": k.get("applied"), "flow_basis": FLOW_BASIS, "stale": bool(cases) and k.get("home") != self._home_key(p)}

    def kitchen(self, pid: str) -> dict:
        return self._kitchen_view(self.get_room(pid), self.get_project(pid))

    def kitchen_brief(self, pid: str, need: list[str], owned: list[str] | None = None, purpose: str | None = None) -> dict:
        room, p = self.get_room(pid), self.get_project(pid)
        bad = [s for s in need if s not in SLOTS]
        if bad:
            raise self._invalid(f"모르는 품목: {', '.join(bad)}")
        for sku in owned or []:
            self.catalog.get(sku)
        k = self._kit(p)
        k["brief"] = {"need": [s for s in ORDER if s in need], "owned": list(dict.fromkeys(owned or [])), "purpose": purpose}
        k["picks"] = {s: v for s, v in k["picks"].items() if s in k["brief"]["need"]}
        self._save_project(p)
        return self._kitchen_view(room, p)

    def _validate_reuse(self, p: dict, sku: str, ids: list[str], qty: int, exclude_placement: str | None = None) -> None:
        if len(ids) > qty or len(set(ids)) != len(ids):
            raise self._invalid("재사용할 보유 가전 수는 배치 수량 이하여야 하고 중복될 수 없어요")
        inventory = {o["id"]: o for o in self._home(p)["owned"]}
        linked = {x.get("source_owned_id") for x in p["scene_state"]["placements"] if x["placement_id"] != exclude_placement}
        for oid in ids:
            o = inventory.get(oid)
            if not o or o.get("sku") != sku:
                raise self._invalid("이 집에 등록된 같은 모델의 보유 가전을 골라 주세요")
            if o.get("keep") and o.get("place"):
                raise self._invalid("위치 유지 중인 보유 가전이에요. 기존 자리에 두고 새 구매만 계획하거나, 우리 집 정보에서 이동 가능으로 바꿔 주세요")
            if oid in linked:
                raise self._invalid("이미 배치한 보유 가전이에요. 배치된 제품을 직접 편집해 주세요")

    def _set_picks(self, p: dict, slot: str, skus: list[str], qty: int | None = None, reuse: dict | None = None) -> None:
        if slot not in SLOTS:
            raise self._invalid(f"모르는 품목: {slot}")
        skus = list(dict.fromkeys(skus))
        if len(skus) > MAX_PICKS:
            raise self._invalid(f"{SLOTS[slot]['label']}는 {MAX_PICKS}개 모델까지 비교할 수 있어요")
        for sku in skus:
            prod = self.catalog.get(sku)
            if prod.category not in SLOTS[slot]["cats"]:
                raise self._invalid(f"{prod.name}은 {SLOTS[slot]['label']}가 아니에요")
        k = self._kit(p)
        q = qty if qty is not None else k["qty"].get(slot, 1)
        reuse = {s: ids for s, ids in k["reuse"].items() if s in skus} if reuse is None else reuse
        for sku, ids in reuse.items():
            if sku not in skus:
                raise self._invalid("재사용 모델은 이 품목에서 고른 후보여야 해요")
            self._validate_reuse(p, sku, ids, q)
        if skus and slot not in k["brief"]["need"]:
            k["brief"]["need"] = [s for s in ORDER if s in k["brief"]["need"] or s == slot]
        k["picks"][slot] = skus
        for sku in list(k["reuse"]):
            if self.catalog.get(sku).category in SLOTS[slot]["cats"]:
                del k["reuse"][sku]
        k["reuse"].update(reuse)
        if qty is not None:
            k["qty"][slot] = max(1, min(2, int(qty)))

    def kitchen_picks(self, pid: str, slot: str, skus: list[str], qty: int | None = None, reuse: dict | None = None) -> dict:
        room, p = self.get_room(pid), self.get_project(pid)
        self._set_picks(p, slot, skus, qty, reuse)
        self._save_project(p)
        return self._kitchen_view(room, p)

    # ---- 하우니 말 → 상태 (계산하지 않는다) ----
    def kitchen_say(self, pid: str, text: str) -> dict:
        room, p = self.get_room(pid), self.get_project(pid)
        k = self._kit(p)
        t = text.strip()
        done = []
        skus = [w for w in re.findall(r"[A-Z][A-Z0-9]{5,}", t.upper()) if self._prod(w)]
        drop = bool(re.search(r"빼|말고|취소", t))
        for sku in skus:
            prod = self._prod(sku)
            slot = next((s for s in ORDER if prod.category in SLOTS[s]["cats"]), None)
            if slot is None:
                continue
            cur = list(k["picks"].get(slot) or [])
            if drop:
                cur = [x for x in cur if x != sku]
            elif sku not in cur:
                cur.append(sku)
            self._set_picks(p, slot, cur[-MAX_PICKS:])
            done.append(f"{SLOTS[slot]['label']} {'후보에서 뺐어요' if drop else '후보에 넣었어요'}: {prod.name} ({sku})")
        for slot in sorted(SLOTS, key=lambda s: -max(len(w) for w in SLOTS[s]["words"])):
            words = SLOTS[slot]["words"]
            hit = next((w for w in words if w in t), None)
            if not hit or (slot == "refrigerator" and any(w in t for w in SLOTS["kimchi"]["words"]) and t.count("냉장고") < 2):
                continue
            m = re.search(re.escape(hit) + r"\s*(한|하나|두|둘|1|2)\s*대", t)
            if m:
                k["qty"][slot] = NUM_KO[m.group(1)]
                done.append(f"{SLOTS[slot]['label']} {k['qty'][slot]}대로 할게요")
            if not drop and slot not in k["brief"]["need"] and not skus:
                k["brief"]["need"] = [s for s in ORDER if s in k["brief"]["need"] or s == slot]
                done.append(f"{SLOTS[slot]['label']}를 넣을게요")
            elif drop and not skus and slot in k["brief"]["need"]:
                k["brief"]["need"] = [s for s in k["brief"]["need"] if s != slot]
                k["picks"].pop(slot, None)
                done.append(f"{SLOTS[slot]['label']}는 빼요")
        self._save_project(p)
        out = {"state": self._kitchen_view(room, p)}
        if re.search(r"비교|추천|케이스|조합", t) and any(k["picks"].values()):
            out["state"] = self.kitchen_cases(pid)
            done.append("고른 모델로 비교안을 만들었어요")
        out["reply"] = " ".join(done) if done else "어떤 가전을 고를지 모델명이나 품목(냉장고·인덕션·식기세척기·김치냉장고)으로 말해 주세요"
        return out

    # ---- 빌트인 배치 후보 ----
    def _base_row(self, items: list[dict], sink: bool) -> list[dict]:
        apps = {}
        for it in items:
            ids = it.get("owned_ids") or []
            apps.setdefault(it["slot"], []).extend({"sku": it["sku"], **({"owned_id": ids[i]} if i < len(ids) else {})}
                                                   for i in range(int(it.get("qty") or 1)))
        row = [{"preset": "bay_fridge", "app": a} for slot in ("refrigerator", "kimchi") for a in apps.get(slot, [])]
        row.append({"preset": "base_drawer3"})
        if sink:
            row.append({"preset": "sink_800"})
        row += [{"preset": "bay_dishwasher", "app": a} for a in apps.get("dishwasher", [])]
        row += [{"preset": "base_door"}] if not apps.get("dishwasher") else []
        row += [{"preset": "bay_cooktop", "app": a} for a in apps.get("cooktop", [])]
        row.append({"preset": "base_door"})
        return row

    def _wall_row(self, report: dict) -> list[dict]:
        """하부 줄 위에 상부장: 키큰장 위는 비우고, 인덕션 위는 후드장, 나머지는 600 mm 상부장으로 채운다."""
        out, at = [], 0.0
        top0, top1 = 1500, 1500 + 700  # 상부장·후드장이 차지하는 높이 (프리셋 기준, 넉넉히)
        shut = [(o["s0"], o["s1"]) for o in report["openings"] if min(top1, o["y1"]) - max(top0, o["y0"]) > 0]

        def free(a, b):  # 창·문을 가리지 않는 칸만
            return all(min(b, s1) - max(a, s0) <= 0 for s0, s1 in shut)
        for m in sorted((x for x in report["modules"] if x["tier"] == "base"), key=lambda x: x["s0"]):
            if KINDS[m["kind"]].get("band") == "tall":
                continue
            w = m["s1"] - m["s0"]
            if m["kind"] == "cooktop_base":
                if not free(m["s0"] + (w - 600) / 2, m["s0"] + (w + 600) / 2):
                    continue  # 창 앞 인덕션: 후드장 대신 아일랜드·벽 후드를 따로 (인덕션·후드 규칙은 후드 기능이 본다)
                gap = m["s0"] + (w - 600) / 2 - at
                out.append({"preset": "bay_hood", "gap_mm": max(0, round(gap))})
                at = m["s0"] + (w - 600) / 2 + 600
                continue
            n = int(w // 600)
            for i in range(n):
                s = m["s0"] + (w - n * 600) / 2 + i * 600
                if not free(s, s + 600):
                    continue
                out.append({"preset": "wall_door", "gap_mm": max(0, round(s - at))})
                at = s + 600
        return out

    def _starts(self, room, wall_id: str, total_mm: float) -> list[float]:
        info = self._wall_info(room, wall_id)
        _o, _r, _v, L, _f, flip = wall_axes(info["start"], info["end"], info["inward_hint"], info["thickness_m"])
        Lmm = (L - info["inset_start_m"] - info["inset_end_m"]) * 1000
        if Lmm < total_mm:
            return [0.0]
        left = info["inset_end_m"] if flip else info["inset_start_m"]
        cands = [0.0, Lmm - total_mm, 150.0, Lmm - total_mm - 150]  # 모서리에 붙인 키큰장 문이 옆 벽에 걸리면 한 뼘 띄운 자리도
        for o in openings_on_wall(info["openings"], wall_id, L, flip):
            if o["type"] == "window" and o["y0"] >= 2300:
                continue
            cands += [o["s1"] - left * 1000 + 50, o["s0"] - left * 1000 - 50 - total_mm]
        return list(dict.fromkeys(round(max(0.0, min(Lmm - total_mm, s))) for s in cands))

    def _try_layout(self, room, p: dict, wall_id: str, base: list[dict], start: float) -> tuple[dict, dict, dict]:
        spec = {"wall_id": wall_id, "room": "kitchen", "start_mm": {"base": start, "wall": start}, "rows": {"base": base, "wall": []},
                "align_front": True}
        q = copy.deepcopy(p)
        rep = self._run_apply(room, q, spec, commit=False)
        spec["rows"]["wall"] = self._wall_row(rep)  # 하부 줄 자리(절대 s)에 맞춘 틈이라 상부 줄은 0에서 센다
        spec["start_mm"]["wall"] = 0
        q = copy.deepcopy(p)
        rep = self._run_apply(room, q, spec, commit=False)
        return spec, rep, q

    @staticmethod
    def _blocking(rep: dict) -> list[str]:
        out = [i["label"] for i in rep["issues"] if i["level"] == "no"]
        out += [f"{f['label']}: {f['summary']}" for f in rep["fit"] if f["verdict"] == "no_fit"]
        return list(dict.fromkeys(out))

    @staticmethod
    def _checks(rep: dict) -> list[str]:
        out = [f"{f['label']}: {f['summary']}" for f in rep["fit"] if f["verdict"] in ("unknown", "conditional")]
        out += [i["label"] for i in rep["issues"] if i["level"] == "check"]
        return list(dict.fromkeys(out))

    def _layouts(self, room, p: dict, items: list[dict], space: dict) -> list[dict]:
        sink = not space["sinks"]
        good, bad = [], []
        for w in space["walls"]:
            for flip in (False, True):
                base = self._base_row(items, sink)
                if flip:
                    base = base[::-1]
                total = sum(self._run_cfg(m, None, (m.get("app") or {}).get("sku"))["outer_mm"]["w"] for m in base)
                for s in self._starts(room, w["wall_id"], total):
                    spec, rep, q = self._try_layout(room, p, w["wall_id"], base, s)
                    blocks = self._blocking(rep)
                    lay = {"wall_id": w["wall_id"], "mirror": flip, "start_mm": s, "spec": spec, "blocking": blocks,
                           "checks": self._checks(rep), "utilities": [u["label"] + " — " + u["detail"] for u in rep["utilities"]],
                           "notes": rep["notes"], "_q": q, "_rep": rep}
                    if not blocks:
                        good.append(lay)
                        break
                    bad.append(lay)
                if len(good) >= 2:
                    break
            if len(good) >= 2:
                break
        if good:
            return good[:2]
        bad.sort(key=lambda x: len(x["blocking"]))
        return bad[:1]

    # ---- 동선 (설계 비교용) ----
    def _flow(self, room, q: dict, rep: dict) -> dict | None:
        pls = q["scene_state"]["placements"]
        by = {x["placement_id"]: x for x in pls}
        mods = {m["id"]: m for m in rep["modules"] if m["tier"] == "base"}

        def front(m, extra=STAND_M):
            x = by[m["id"]]
            v = (math.cos(x["yaw_rad"]), math.sin(x["yaw_rad"]))
            r = x["size_m"][2] / 2 + extra
            return (x["center_xz"][0] + v[0] * r, x["center_xz"][1] + v[1] * r), v, x

        kinds = {}
        for m in mods.values():
            kinds.setdefault(m["kind"], []).append(m)
        stops = []
        if kinds.get("fridge"):
            stops.append(front(kinds["fridge"][0])[0])
        if kinds.get("sink"):
            stops.append(front(kinds["sink"][0])[0])
        else:
            o = next((o for o in room.objects if o.category == "sink" and o.object_id not in self._blocked_off(q)), None)
            if o:
                v = (math.cos(o.yaw_rad + math.pi / 2), math.sin(o.yaw_rad + math.pi / 2))
                stops.append((o.position[0] + v[0] * (o.bbox_m.d / 2 + STAND_M), o.position[2] + v[1] * (o.bbox_m.d / 2 + STAND_M)))
        if kinds.get("cooktop_base"):
            stops.append(front(kinds["cooktop_base"][0])[0])
        if len(stops) < 2:
            return None
        bodies = [b for b in bodies_from(pls, [w.model_dump() for w in room.walls], [o.model_dump() for o in room.objects], [],
                                         hidden=self._blocked_off(q)) if b["y0"] < 1.2]
        xs = [c for w in room.walls for c in (w.start[0], w.end[0])]
        zs = [c for w in room.walls for c in (w.start[1], w.end[1])]
        x0, x1 = max(min(xs), min(s[0] for s in stops) - FLOW_PAD_M), min(max(xs), max(s[0] for s in stops) + FLOW_PAD_M)
        z0, z1 = max(min(zs), min(s[1] for s in stops) - FLOW_PAD_M), min(max(zs), max(s[1] for s in stops) + FLOW_PAD_M)
        poly = [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]
        doors = []
        for kind, depth in (("fridge", None), ("dishwasher", None)):
            for m in kinds.get(kind, []):
                app = next((y for y in pls if y.get("in_cab") == m["id"]), None)
                if app is None:
                    continue
                prod = self._prod(app["sku"])
                if prod is None:
                    continue
                d = (prod.door_swing_mm or (prod.product_dims_mm.w / 2 if kind == "fridge" else prod.product_dims_mm.h)) / 1000
                c, _v, x = front(m, d / 2 - STAND_M)
                doors.append({"id": f"door-{m['id']}", "xz": list(c), "yaw": x["yaw_rad"],
                              "w": x["size_m"][0], "d": d, "y0": 0.0, "y1": 1.8})
        f = walk_flow(poly, bodies, stops, doors)
        f["stops"] = [[round(a, 3), round(b, 3)] for a, b in stops]
        return f

    @staticmethod
    def _colour(case: dict) -> dict:
        """색 비교 자리. 색·구조 참고 자료가 생기면 여기에 붙인다. 지금은 자료가 없어 동점으로 본다 (학습한 결과처럼 보이게 하지 않는다)."""
        return {"score": None, "basis": "색 비교 자료가 없어 같은 순위로 봐요"}

    def _case_eval(self, room, p: dict, case: dict, space: dict, prices: dict, discounts: list, owned: list) -> dict:
        for it in case["items"]:
            if "owned_ids" in it:
                self._validate_reuse(p, it["sku"], it["owned_ids"], it["qty"])
        lays = self._layouts(room, p, case["items"], space)
        rows = []
        for i, lay in enumerate(lays):
            flow = self._flow(room, lay["_q"], lay["_rep"]) if not lay["blocking"] else None
            rows.append({"index": i, "wall_id": lay["wall_id"], "mirror": lay["mirror"], "start_mm": lay["start_mm"], "spec": lay["spec"],
                         "blocking": lay["blocking"], "checks": lay["checks"], "utilities": lay["utilities"], "notes": lay["notes"], "flow": flow})
        if rows and not rows[0]["blocking"]:  # 동선이 나은 배치를 앞에
            rows.sort(key=lambda r: (not (r["flow"] or {}).get("reachable"), bool((r["flow"] or {}).get("door_blocks")),
                                     (r["flow"] or {}).get("length_m") or math.inf))
            for i, r in enumerate(rows):
                r["index"] = i
        best = rows[0] if rows else None
        if best is None:
            tier, reasons = "blocked", ["빌트인을 놓을 만한 2 m 넘는 벽이 없어요. 벽 길이를 실측해 넣어 주세요"]
        elif best["blocking"]:
            tier, reasons = "blocked", best["blocking"]
        elif best["checks"]:
            tier, reasons = "needs_check", best["checks"]
        else:
            tier, reasons = "ok", []
        out = {**case, "layouts": rows, "check": {"tier": tier, "reasons": reasons},
               "flow": best["flow"] if best else None, "price": price_summary(case["items"], prices, discounts, owned, date.today().isoformat())}
        out["colour"] = self._colour(out)
        out["names"] = {i["sku"]: (self._prod(i["sku"]).name if self._prod(i["sku"]) else i["sku"]) for i in case["items"]}
        return out

    def _compute(self, room, p: dict) -> None:
        k = self._kit(p)
        picks = {s: v for s, v in k["picks"].items() if v and s in k["brief"]["need"]}
        if not picks:
            raise self._invalid("비교할 모델을 먼저 골라 주세요")
        space = self._space(room, p)
        skus = {s for v in picks.values() for s in v}
        prices = {s: {"price_krw": self.catalog.get(s).price_krw, "price_checked_at": self.catalog.get(s).price_checked_at,
                      "source_url": self.catalog.get(s).source_url} for s in skus}
        disc, owned = self._discounts(), k["brief"].get("owned") or []
        cases = make_cases(picks, k["qty"])
        for c in cases:
            for it in c["items"]:
                if it["sku"] in k["reuse"]:
                    it["owned_ids"] = list(k["reuse"][it["sku"]])
            c["case_id"] = case_id(c["items"])
        cases = [self._case_eval(room, p, c, space, prices, disc, owned) for c in cases]
        r = rank_cases(cases)
        k["cases"] = cases
        k["compare"] = {key: [c["case_id"] for c in r[key]] for key in ("ranked", "top", "needs_check", "blocked")}
        k["home"] = self._home_key(p)
        k["selection"] = self._selection_key(k)

    def kitchen_cases(self, pid: str) -> dict:
        room, p = self.get_room(pid), self.get_project(pid)
        self._compute(room, p)
        self._save_project(p)
        return self._kitchen_view(room, p)

    def _case(self, p: dict, case_id: str) -> dict:
        c = next((c for c in self._kit(p)["cases"] if c["case_id"] == case_id), None)
        if c is None:
            raise self._invalid("없는 비교안이에요. 다시 비교해 주세요")
        return c

    def _fresh_case(self, room, p: dict, case_id: str) -> tuple[dict, bool]:
        """집이 바뀌었으면 그 케이스를 지금 집으로 다시 계산한다 (예전 미리 보기를 덮어쓰지 않고 바뀐 점을 알린다)."""
        k = self._kit(p)
        c = self._case(p, case_id)
        if k.get("selection") and k["selection"] != self._selection_key(k):
            raise self._invalid("모델·수량·보유 가전 선택이 바뀌었어요. 비교안을 다시 만들어 주세요")
        if k.get("home") == self._home_key(p):
            return c, False
        space = self._space(room, p)
        skus = {i["sku"] for i in c["items"]}
        prices = {s: {"price_krw": self.catalog.get(s).price_krw, "price_checked_at": self.catalog.get(s).price_checked_at,
                      "source_url": self.catalog.get(s).source_url} for s in skus}
        new = self._case_eval(room, p, {"case_id": c["case_id"], "items": c["items"]}, space, prices, self._discounts(), k["brief"].get("owned") or [])
        return new, True

    def kitchen_preview(self, pid: str, case_id: str, layout: int = 0) -> dict:
        room, p = self.get_room(pid), self.get_project(pid)
        c, stale = self._fresh_case(room, p, case_id)
        if not c["layouts"]:
            raise self._invalid("이 비교안은 놓을 자리가 없어요: " + " · ".join(c["check"]["reasons"]))
        lay = c["layouts"][min(max(0, layout), len(c["layouts"]) - 1)]
        out = self.preview_run(pid, lay["spec"])
        self._tag_kitchen_ownership(out["scene_state"], out, c)
        out["case"] = c
        out["layout"] = lay
        out["stale"] = stale
        out["note"] = "앞서 비교한 뒤 집이 바뀌어 지금 집으로 다시 계산했어요" if stale else None
        return out

    @staticmethod
    def _tag_kitchen_ownership(ss: dict, report: dict, case: dict) -> None:
        """Only appliances created in this run receive provenance; a matching SKU elsewhere stays a purchase."""
        app_ids = {m["app"]["id"] for m in report["modules"] if m.get("app")}
        for row, it in zip(case["price"]["rows"], case["items"]):
            units = [x for x in ss["placements"] if x["placement_id"] in app_ids and x["sku"] == it["sku"]]
            ids = list(it.get("owned_ids") or [])
            for index, x in enumerate(units):
                if "owned_ids" in it:
                    # A mirrored row can put the reused unit last. _run_link has
                    # already attached the correct id to that particular unit.
                    x["purchase_source"] = "owned" if x.get("source_owned_id") in ids else "new"
                    continue
                x["purchase_source"] = "owned" if index < row["owned_qty"] else "new"
                if index < len(ids):
                    x["source_owned_id"] = ids[index]

    def kitchen_apply(self, pid: str, case_id: str, layout: int = 0) -> dict:
        room, p = self.get_room(pid), self.get_project(pid)
        c, _stale = self._fresh_case(room, p, case_id)
        if not c["layouts"]:
            raise self._invalid("이 비교안은 놓을 자리가 없어요")
        lay = c["layouts"][min(max(0, layout), len(c["layouts"]) - 1)]
        if lay["blocking"]:
            raise self._invalid("놓을 수 없는 배치예요: " + " · ".join(lay["blocking"]))
        out = self.confirm_run(pid, lay["spec"])
        p = self.get_project(pid)
        self._tag_kitchen_ownership(p["scene_state"], out["run"], c)
        k = self._kit(p)
        k["applied"] = {"case_id": case_id, "layout": lay["index"], "run_id": out["run"]["run"]["run_id"]}
        k["home"] = "applied"  # 집이 바뀌었으니 남은 비교안은 미리 볼 때 지금 집으로 다시 계산한다
        self._save_project(p)
        out = self._rebuild(pid)
        out["kitchen"] = self._kitchen_view(room, p)
        return out
