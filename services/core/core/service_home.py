"""우리 집 정보(온보딩) · 보유 가전 위치 · 설비 핀 · 설비 판정 (docs/specs/utility-pins.md).

- 모두 scene_state.home = {pending, profile, owned, pins}에 집마다 저장한다. 예전 집(home 없음)은 '아직 모름'으로 읽는다.
- 보유 가전: 목록(종류·모델)과 도면 위 위치(place)를 따로 둔다. 위치를 모르면 자리를 막지 않고 '위치 미확인'.
  기존 위치(place)와 새 설계 위치(plan_place)도 따로 둔다. '현재 위치 유지'(keep)이고 위치를 찍은 가전은 다른 배치가 겹치지 못한다.
- 설비 핀: 콘센트·급수·배수. 신설·이설 후보(candidate)는 어떤 경우에도 기존 설비로 바뀌지 않는다.
  앱이 추정한 핀(source=estimate)은 '기존 위치 확인'으로 올릴 수 없다. 이설 후보는 원래 핀(from_pin)을 남긴다.
- 설비 판정은 recommender.utility가 한다. 여기서는 핀·배치를 모아 넘기고, 공간 판정(verdict)과 나란히 돌려준다.
"""
from __future__ import annotations

import math
import statistics

from recommender import utility as U
from recommender.pose import overlaps, rect
from recommender.runs import WALL_GAP_MM, frame, from_s

PEOPLE = ("1인", "2인", "3인", "4인 이상", "unknown")
REMODEL = ("none", "partial", "full", "unknown")
SINK = ("keep", "move", "unknown")
UTILITY = ("existing", "consider", "unknown")
SPACES = ("kitchen", "living", "veranda", "other")
PIN_KINDS = ("power", "water", "drain")
PIN_STATUS = ("existing", "estimated", "candidate")
PIN_SOURCES = ("user", "measured", "floorplan", "scan", "estimate")
PLACE_SOURCES = ("user", "measured", "floorplan", "scan")
PRECISION = ("exact", "approx")
OWNED_MAX, PINS_MAX = 30, 100

KITCHEN_CATS = frozenset({"refrigerator", "kimchi_refrigerator", "freezer", "dishwasher", "cooktop", "oven", "microwave",
                          "water_purifier", "wine_cellar"})
LAUNDRY_CATS = frozenset({"washer", "dryer", "wash_tower", "washer_dryer"})
# 스캔(RoomPlan) 물건 종류 → 보유 가전 종류. 사용자가 확인해야 위치로 쓴다
SCAN_TO_CAT = {"refrigerator": "refrigerator", "dishwasher": "dishwasher", "oven": "oven", "stove": "cooktop",
               "washer_dryer": "washer", "television": "tv"}
FALLBACK_SIZE_M = (0.6, 0.85, 0.6)   # 카탈로그에 그 종류가 없을 때만. 화면에는 '치수 미확인'
SINK_MOVED_M = 1.0                   # 배치안 싱크대가 스캔 싱크대에서 이보다 멀면 '싱크대 위치가 바뀌는 안'
CAT_KO = {"refrigerator": "냉장고", "kimchi_refrigerator": "김치냉장고", "freezer": "냉동고", "dishwasher": "식기세척기",
          "cooktop": "인덕션", "oven": "오븐", "microwave": "전자레인지", "water_purifier": "정수기", "washer": "세탁기",
          "dryer": "건조기", "tv": "TV", "air_purifier": "공기청정기", "styler": "스타일러"}


def _blank_profile() -> dict:
    return {"people": "unknown", "remodel": "unknown", "planned": [],
            "spaces": {"kitchen": {"on": False, "sink": "unknown", "utility": "unknown"},
                       **{s: {"on": False, "utility": "unknown"} for s in SPACES[1:]}}}


def new_home() -> dict:
    """새 집: 온보딩을 아직 안 했다 (pending)."""
    return {"pending": True, "profile": _blank_profile(), "owned": [], "pins": []}


# 영역 용도 → 온보딩 공간. 목록에 없는 용도는 '기타'
PURPOSE_SPACE = {"kitchen": "kitchen", "dining": "kitchen", "living": "living", "veranda": "veranda", "laundry": "veranda",
                 "utility": "veranda"}


def _in_poly(pt, poly) -> bool:
    x, z = pt
    inside = False
    for (ax, az), (bx, bz) in zip(poly, poly[1:] + poly[:1]):
        if (az > z) != (bz > z) and x < (bx - ax) * (z - az) / (bz - az) + ax:
            inside = not inside
    return inside


def _xz(v) -> list[float]:
    if not isinstance(v, (list, tuple)) or len(v) != 2 or not all(isinstance(a, (int, float)) and math.isfinite(a) for a in v):
        raise ValueError("위치는 [x, z] 숫자 두 개여야 해요")
    return [float(v[0]), float(v[1])]


class HomeMixin:
    # ---- 읽기 ----
    def _home(self, p: dict) -> dict:
        """scene_state.home을 빈 값까지 채워서. 예전 집은 pending=False, 값은 모두 '아직 모름'."""
        h = p["scene_state"].get("home") or {"pending": False}
        prof = _blank_profile()
        got = h.get("profile") or {}
        for k in ("people", "remodel", "planned"):
            if k in got:
                prof[k] = got[k]
        for s in SPACES:
            prof["spaces"][s].update((got.get("spaces") or {}).get(s) or {})
        return {"pending": bool(h.get("pending")), "profile": prof, "owned": list(h.get("owned") or []),
                "pins": list(h.get("pins") or [])}

    def _home_store(self, p: dict, h: dict) -> dict:
        p["scene_state"]["home"] = h
        return self._save_project(p)

    def home_template(self) -> dict:
        """집을 만들기 전에 띄우는 설문용 빈 답안과 질문 표. 답은 집이 생긴 뒤 put_home_profile로 넣는다."""
        needs = {c: list(r["needs"]) for c, r in U._table()["categories"].items()}
        return {**new_home(), "suggestions": {"owned": [], "pins": []}, "utility_needs": needs,
                "space_cats": {"kitchen": sorted(KITCHEN_CATS), "veranda": sorted(LAUNDRY_CATS)}}

    def get_home(self, pid: str) -> dict:
        p = self.get_project(pid)
        h = self._home(p)
        # 온보딩이 '관련 가전을 고른 공간'에만 연결점을 묻고, 전원만 필요하면 급배수 문구를 빼는 데 쓴다 (판정은 아니다)
        needs = {c: list(r["needs"]) for c, r in U._table()["categories"].items()}
        return {**h, "suggestions": self._home_suggestions(pid, h), "utility_needs": needs,
                "space_cats": {"kitchen": sorted(KITCHEN_CATS), "veranda": sorted(LAUNDRY_CATS)}}

    def _home_suggestions(self, pid: str, h: dict) -> dict:
        """스캔에서 찾은 가전·싱크대 후보. 사용자가 확인해야 위치나 핀이 된다 (자동으로 넣지 않는다)."""
        try:
            room = self.get_room(pid)
        except Exception:
            return {"owned": [], "pins": []}
        owned, pins = [], []
        for o in room.objects:
            xz = [round(o.position[0], 4), round(o.position[2], 4)]
            cat = SCAN_TO_CAT.get(o.category)
            if cat:
                owned.append({"object_id": o.object_id, "category": cat, "center_xz": xz, "yaw_rad": o.yaw_rad,
                              "size_m": [o.bbox_m.w, o.bbox_m.h, o.bbox_m.d], "source": "scan"})
            if o.category == "sink":
                for kind in ("water", "drain"):
                    pins.append({"kind": kind, "status": "estimated", "source": "scan", "xz": xz,
                                 "why": "스캔한 싱크대 자리라서 급배수가 근처에 있을 것 같아요 (추정)"})
        return {"owned": owned, "pins": pins}

    # ---- 온보딩 ----
    def _cats(self) -> set[str]:
        return {x.category for x in self.catalog.products} | set(U._table()["categories"])

    def _check_list(self, rows, what: str) -> list[dict]:
        if rows is None:
            return []
        if not isinstance(rows, list) or len(rows) > OWNED_MAX:
            raise self._bad(f"{what}은 {OWNED_MAX}개까지 고를 수 있어요")
        cats, out = self._cats(), []
        for r in rows:
            cat, sku = (r or {}).get("category"), (r or {}).get("sku")
            if cat not in cats:
                raise self._bad(f"모르는 가전 종류예요: {cat}")
            if sku:
                try:
                    prod = self.catalog.get(sku)
                except KeyError:
                    raise self._bad(f"카탈로그에 없는 모델이에요: {sku}") from None
                if prod.category != cat:
                    raise self._bad(f"{sku}는 {CAT_KO.get(cat, cat)} 모델이 아니에요")
            out.append({"category": cat, "sku": sku or None})
        return out

    def _bad(self, msg: str):
        from .service import Invalid
        return Invalid(msg)

    def put_home_profile(self, pid: str, body: dict) -> dict:
        p = self.get_project(pid)
        h = self._home(p)
        prof = _blank_profile()
        prof["people"] = body.get("people") or "unknown"
        prof["remodel"] = body.get("remodel") or "unknown"
        if prof["people"] not in PEOPLE or prof["remodel"] not in REMODEL:
            raise self._bad("가구 인원·공사 계획 값이 올바르지 않아요")
        prof["planned"] = self._check_list(body.get("planned"), "구매 예정 가전")
        for s, v in (body.get("spaces") or {}).items():
            if s not in SPACES or not isinstance(v, dict):
                raise self._bad(f"모르는 공간이에요: {s}")
            row = prof["spaces"][s]
            row["on"] = bool(v.get("on"))
            row["utility"] = v.get("utility") or "unknown"
            if row["utility"] not in UTILITY:
                raise self._bad("전원·급배수 사용 계획 값이 올바르지 않아요")
            if s == "kitchen":
                row["sink"] = v.get("sink") or "unknown"
                if row["sink"] not in SINK:
                    raise self._bad("싱크대 위치 계획 값이 올바르지 않아요")
        if "owned" in body:
            h["owned"] = self._merge_owned(h["owned"], self._check_list(body.get("owned"), "보유 가전"))
        h.update(profile=prof, pending=False)
        self._home_store(p, h)
        if "owned" in body:
            self._owned_changed(pid)
        return self.get_home(pid)

    def skip_home(self, pid: str) -> dict:
        p = self.get_project(pid)
        h = self._home(p)
        h["pending"] = False
        self._home_store(p, h)
        return self.get_home(pid)

    # ---- 보유 가전 ----
    def _owned_size(self, cat: str, sku: str | None) -> tuple[list[float], bool]:
        """모델을 알면 카탈로그 치수, 모르면 그 종류 카탈로그 치수의 가운데 값 (dims_known=False)."""
        if sku:
            d = self.catalog.get(sku).product_dims_mm
            if d.w and d.h and d.d:
                return [d.w / 1000, d.h / 1000, d.d / 1000], True
        dims = [x.product_dims_mm for x in self.catalog.products if x.category == cat and x.product_dims_mm.w
                and x.product_dims_mm.h and x.product_dims_mm.d]
        if not dims:
            return list(FALLBACK_SIZE_M), False
        return [round(statistics.median(getattr(d, k) for d in dims) / 1000, 3) for k in ("w", "h", "d")], False

    def _merge_owned(self, old: list[dict], rows: list[dict]) -> list[dict]:
        """다시 고른 목록에 같은 종류·모델이 있으면 찍어 둔 위치를 그대로 둔다."""
        left, out = list(old), []
        for r in rows:
            same = next((o for o in left if o["category"] == r["category"] and (o.get("sku") or None) == r["sku"]), None)
            if same:
                left.remove(same)
                out.append(same)
                continue
            size, known = self._owned_size(r["category"], r["sku"])
            out.append({"id": self.db.next_id("own"), "category": r["category"], "sku": r["sku"], "keep": True,
                        "place": None, "plan_place": None, "size_m": size, "dims_known": known})
        return out

    def _check_place(self, v: dict | None, full: bool) -> dict | None:
        if v is None:
            return None
        if not isinstance(v, dict):
            raise self._bad("위치 값이 올바르지 않아요")
        try:
            out = {"center_xz": _xz(v.get("center_xz")), "yaw_rad": float(v.get("yaw_rad") or 0.0)}
        except (TypeError, ValueError) as e:
            raise self._bad(str(e)) from None
        if not full:
            return out
        if v.get("space") is not None and v["space"] not in SPACES:
            raise self._bad("공간 값이 올바르지 않아요")
        prec, src = v.get("precision") or "exact", v.get("source") or "user"
        if prec not in PRECISION or src not in PLACE_SOURCES:
            raise self._bad("위치 정확도·출처 값이 올바르지 않아요")
        label = (v.get("approx_label") or "").strip()[:40] or None
        if prec == "approx" and not label:
            label = "대략 위치"
        return {**out, "wall_id": v.get("wall_id"), "precision": prec, "approx_label": label if prec == "approx" else None,
                "source": src, "host_id": v.get("host_id") or None, "space": v.get("space")}

    def _where(self, pid: str, xz: list[float], space: str | None, keep: str | None = None) -> dict:
        """찍은 자리가 어느 영역·공간인지. 알려 준 공간 > 영역 용도 > 전에 알려 준 공간(keep, 영역 밖일 때만) > 모름(None)."""
        if space is not None and space not in SPACES:
            raise self._bad("공간 값이 올바르지 않아요")
        z = next((z for z in self.list_zones(pid) if len(z.get("polygon_m") or []) >= 3
                  and _in_poly(xz, [tuple(q) for q in z["polygon_m"]])), None)
        if z is None:
            return {"zone_id": None, "space": space or keep}
        return {"zone_id": z["zone_id"], "space": space or PURPOSE_SPACE.get(z["purpose"], "other")}

    def _check_host(self, p: dict, host_id: str | None) -> None:
        """가구 칸에 넣은 보유 가전: 그 가구가 이 집에 있어야 한다."""
        if host_id and not any(x.get("placement_id") == host_id for x in p["scene_state"].get("placements") or []):
            raise self._bad("고른 가구를 찾지 못했어요. 가구를 다시 골라 주세요")

    def patch_owned(self, pid: str, oid: str, body: dict) -> dict:
        p = self.get_project(pid)
        h = self._home(p)
        it = next((o for o in h["owned"] if o["id"] == oid), None)
        if it is None:
            from .service import NotFound
            raise NotFound(f"없는 보유 가전: {oid}")
        if "place" in body:
            it["place"] = self._check_place(body["place"], True)
            if it["place"]:
                self._check_host(p, it["place"]["host_id"])
                it["place"].update(self._where(pid, it["place"]["center_xz"], it["place"].pop("space")))
        if "plan_place" in body:
            it["plan_place"] = self._check_place(body["plan_place"], False)
        if "keep" in body:
            it["keep"] = bool(body["keep"])
        self._home_store(p, h)
        self._owned_changed(pid)
        return {"item": next(o for o in self._home(self.get_project(pid))["owned"] if o["id"] == oid)}

    def _owned_changed(self, pid: str) -> None:
        """보유 가전이 움직이면 다른 배치 판정도 다시 (예전 결과가 남지 않게)."""
        p = self.get_project(pid)
        if p["scene_state"].get("placements"):
            self._rejudge_all(self.get_room(pid), p)
            self._save_project(p)

    def _owned_obstacles(self, p: dict, exclude: str | None = None) -> list[dict]:
        """'현재 위치 유지' + 위치를 찍은 보유 가전 → 겹침을 보는 장애물. 옮길 수 있는 가전은 막지 않는다."""
        out = []
        linked = {x.get("source_owned_id") for x in p["scene_state"]["placements"]}
        for o in (p["scene_state"].get("home") or {}).get("owned") or []:
            if not o.get("keep") or not o.get("place") or o["id"] == exclude or o["id"] in linked:
                continue
            out.append({"placement_id": o["id"], "sku": f"owned:{o['category']}", "center_xz": o["place"]["center_xz"],
                        "yaw_rad": o["place"]["yaw_rad"], "size_m": o.get("size_m") or list(FALLBACK_SIZE_M), "base_m": 0.0,
                        "owned": True, "model_sku": o.get("sku")})  # 모델을 알면 그 모델의 공식 옆 여유를 틈 판정에 쓴다
        return out

    # ---- 설비 핀 ----
    def _check_pin(self, b: dict) -> dict:
        kind, status, source = b.get("kind"), b.get("status"), b.get("source") or "user"
        if kind not in PIN_KINDS:
            raise self._bad("설비 종류는 콘센트·급수·배수만 있어요")
        if status not in PIN_STATUS or source not in PIN_SOURCES:
            raise self._bad("설비 상태·출처 값이 올바르지 않아요")
        if status == "existing" and source == "estimate":
            raise self._bad("앱이 추정한 위치는 '기존 위치 확인'으로 저장할 수 없어요")
        return {"kind": kind, "status": status, "source": source}

    def _pin_fields(self, b: dict, pin: dict) -> None:
        try:
            if "xz" in b:
                pin["xz"] = _xz(b["xz"])
            if "height_m" in b:
                hm = b["height_m"]
                pin["height_m"] = None if hm is None else float(hm)
                if pin["height_m"] is not None and not 0 <= pin["height_m"] <= 3:
                    raise ValueError("높이는 0~3 m로 적어 주세요")
            if "route" in b:
                r = b["route"]
                if r is not None:
                    ln = r.get("length_m")
                    if ln is not None and (not isinstance(ln, (int, float)) or not 0 < ln <= 30):
                        raise ValueError("실제 경로 길이는 0~30 m로 적어 주세요")
                    r = {"length_m": ln, "note": (r.get("note") or "")[:80] or None}
                pin["route"] = r
        except (TypeError, ValueError, AttributeError) as e:
            raise self._bad(str(e)) from None
        for k in ("wall_id", "for_id"):
            if k in b:
                pin[k] = b[k] or None
        if "space" in b:
            pin["space_given"] = b["space"] or None
        if "conn_checked" in b:
            pin["conn_checked"] = bool(b["conn_checked"])

    def add_pin(self, pid: str, body: dict) -> dict:
        p = self.get_project(pid)
        h = self._home(p)
        if len(h["pins"]) >= PINS_MAX:
            raise self._bad(f"설비 위치는 {PINS_MAX}개까지 표시할 수 있어요")
        pin = {"pin_id": self.db.next_id("pin"), **self._check_pin(body), "xz": None, "wall_id": None, "height_m": None,
               "route": None, "conn_checked": False, "for_id": None, "from_pin": None}
        if "xz" not in body:
            raise self._bad("설비 위치를 찍어 주세요")
        self._pin_fields(body, pin)
        pin.update(self._where(pid, pin["xz"], pin.pop("space_given", None)))
        if body.get("from_pin"):
            src = next((x for x in h["pins"] if x["pin_id"] == body["from_pin"]), None)
            if src is None or pin["status"] != "candidate":
                raise self._bad("이설 후보는 원래 설비 위치에서만 만들 수 있어요")
            pin["from_pin"] = src["pin_id"]
        h["pins"].append(pin)
        self._home_store(p, h)
        return {"pin": pin}

    def patch_pin(self, pid: str, pin_id: str, body: dict) -> dict:
        p = self.get_project(pid)
        h = self._home(p)
        pin = self._find_pin(h, pin_id)
        want = body.get("status")
        if want and want != pin["status"]:
            if want not in PIN_STATUS:
                raise self._bad("설비 상태 값이 올바르지 않아요")
            if pin["status"] == "candidate" or want == "candidate":
                raise self._bad("신설·이설 후보는 기존 설비와 따로 둬요. 새 위치는 후보 핀을 따로 찍어 주세요")
            if want == "existing":
                if pin["source"] == "estimate":
                    raise self._bad("앱이 추정한 위치는 '기존 위치 확인'으로 바꿀 수 없어요. 직접 확인한 자리에 새로 찍어 주세요")
                if not body.get("confirm"):
                    raise self._bad("직접 확인했을 때만 '기존 위치 확인'으로 바꿀 수 있어요")
                pin["source"] = "user_confirmed"
            pin["status"] = want
        self._pin_fields(body, pin)
        if "xz" in body or "space_given" in pin:
            keep = pin.get("space") if pin.get("zone_id") is None else None  # 영역 밖에서 직접 고른 공간은 옮겨도 남긴다
            pin.update(self._where(pid, pin["xz"], pin.pop("space_given", None), keep))
        self._home_store(p, h)
        return {"pin": pin}

    def delete_pin(self, pid: str, pin_id: str) -> dict:
        p = self.get_project(pid)
        h = self._home(p)
        self._find_pin(h, pin_id)
        if any(x.get("from_pin") == pin_id for x in h["pins"]):
            raise self._bad("이 설비에서 옮길 후보가 있어요. 후보를 먼저 지워 주세요")
        h["pins"] = [x for x in h["pins"] if x["pin_id"] != pin_id]
        self._home_store(p, h)
        return {"ok": True}

    @staticmethod
    def _find_pin(h: dict, pin_id: str) -> dict:
        pin = next((x for x in h["pins"] if x["pin_id"] == pin_id), None)
        if pin is None:
            from .service import NotFound
            raise NotFound(f"없는 설비 위치: {pin_id}")
        return pin

    # ---- 설비 판정 ----
    def _space_of(self, cat: str | None) -> str:
        return "kitchen" if cat in KITCHEN_CATS else "veranda" if cat in LAUNDRY_CATS else "living"

    def _owned_overlaps(self, h: dict, at: dict) -> list[dict]:
        """이 자리와 겹치는 보유 가전 (위치를 찍은 것만)."""
        me = rect(tuple(at["center_xz"]), at.get("yaw_rad", 0.0) - math.pi / 2, at["size_m"][0], at["size_m"][2])
        out = []
        for o in h["owned"]:
            if not o.get("place"):
                continue
            s = o.get("size_m") or FALLBACK_SIZE_M
            if overlaps(me, rect(tuple(o["place"]["center_xz"]), o["place"]["yaw_rad"] - math.pi / 2, s[0], s[2])):
                out.append(o)
        return out

    def utility_check(self, pid: str) -> dict:
        """놓은 LG 제품마다 공간 판정과 설비 판정을 따로. 보유 가전(구매 안 함)은 넣지 않는다."""
        p = self.get_project(pid)
        h = self._home(p)
        out = []
        for x in p["scene_state"].get("placements") or []:
            sku = x.get("sku") or ""
            if ":" in sku or not x.get("size_m"):
                continue
            try:
                prod = self.catalog.get(sku)
            except KeyError:
                continue
            r = U.judge({"sku": sku, "category": prod.category, "name": prod.name},
                        {"placement_id": x["placement_id"], "center_xz": x["center_xz"], "yaw_rad": x.get("yaw_rad", 0.0),
                         "size_m": x["size_m"]}, h["pins"])
            space = self._space_of(prod.category)
            moves = [o for o in self._owned_overlaps(h, x) if not o.get("keep")]
            out.append({"placement_id": x["placement_id"], "sku": sku, "name": prod.name, "category": prod.category,
                        "space": space, "verdict": x.get("verdict"), "headline": U.headline(x.get("verdict"), r), "utility": r,
                        "default_hidden": U.default_hidden(r, h["profile"]["spaces"][space]),
                        "owned_moves": [{"id": o["id"], "category": o["category"],
                                         "label": f"기존 {CAT_KO.get(o['category'], o['category'])}를 옮겨야 해요"} for o in moves]})
        return {"products": out, "owned_unlocated": self._unlocated(h),
                "profile": h["profile"], "pins": len(h["pins"])}

    @staticmethod
    def _unlocated(h: dict, kitchen_only: bool = False) -> list[dict]:
        return [{"id": o["id"], "category": o["category"], "sku": o.get("sku"),
                 "label": f"기존 {CAT_KO.get(o['category'], o['category'])} 위치 확인 필요"}
                for o in h["owned"] if not o.get("place") and (not kitchen_only or o["category"] in KITCHEN_CATS)]

    # ---- 배치안에 설비·보유 가전 표시 (service_plans가 부른다) ----
    def _plan_home_notes(self, room, p: dict, c: dict) -> tuple[list[str], bool, bool]:
        """배치안 하나 → (덧붙일 문구, 기본 추천에서 뺄지, 유지 가전과 겹치는지)."""
        h = self._home(p)
        prof = h["profile"]["spaces"]["kitchen"]
        notes, kinds, works, lines, blocked = [], [], [], [], False
        res = c["_res"]
        sinks = [o for o in room.objects if o.category == "sink"]
        for (wid, plan) in res["plans"]:
            fr = frame(self._wall_info(room, wid, p))
            for m in plan["modules"]:
                if not m.get("sku") and m["role"] != "sink":
                    continue
                at = {"center_xz": from_s(fr, m["s0"] + m["w"] / 2, WALL_GAP_MM + m["d"] / 2), "yaw_rad": fr["yaw"],
                      "size_m": [m["w"] / 1000, m["h"] / 1000, m["d"] / 1000]}
                for o in self._owned_overlaps(h, at):
                    ko = CAT_KO.get(o["category"], o["category"])
                    if o.get("keep"):
                        blocked = True
                        notes.append(f"현재 위치를 유지하는 기존 {ko}와 겹쳐요")
                    else:
                        notes.append(f"기존 {ko}를 옮겨야 이 안을 쓸 수 있어요")
                if m["role"] == "sink":
                    if sinks and min(math.dist(at["center_xz"], (s.position[0], s.position[2])) for s in sinks) > SINK_MOVED_M:
                        works.append("싱크대 위치 변경")
                    continue
                try:
                    prod = self.catalog.get(m["sku"])
                except KeyError:
                    continue
                r = U.judge({"sku": m["sku"], "category": prod.category, "name": prod.name}, at, h["pins"])
                kinds.append(r["plan_kind"])
                works += r["work_ko"]
                lines.append(f"{CAT_KO.get(prod.category, prod.name)}: {U.headline('fit', r)}")  # 가전마다 공간 판정 · 설비 판정
        if works:
            notes.append("별도 공사 검토안: " + "·".join(dict.fromkeys(works)) + " (공사 여부는 현장 확인 뒤 정해요)")
            kind = "work"
        elif kinds and all(k == "existing" for k in kinds):
            notes.append("기존 설비 활용안: 표시한 기존 콘센트·급배수를 써요 (연결 조건은 확인 목록에서)")
            kind = "existing"
        else:
            notes.append("설비 확인 필요: 이 안에 쓸 콘센트·급배수 위치를 아직 다 표시하지 않았어요")
            kind = "unknown"
        unl = self._unlocated(h, kitchen_only=True)
        if unl:
            notes.append("기존 가전 위치 확인 필요: " + ", ".join(CAT_KO.get(o["category"], o["category"]) for o in unl)
                         + " 자리를 몰라 이 안과 겹치는지 아직 못 봤어요")
        notes += lines
        hidden = kind == "work" and (prof.get("utility") == "existing" or (prof.get("sink") == "keep" and "싱크대 위치 변경" in works))
        return list(dict.fromkeys(notes)), hidden, blocked
