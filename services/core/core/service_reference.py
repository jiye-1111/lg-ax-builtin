"""레퍼런스를 우리 집에 맞게 적용 (docs/builtin-layout/PLAN.md Phase 5).

1. 레퍼런스 분석 JSON을 스키마로 검증한다 (기본 제공 = data/references, 사진 = core.ai_reference).
2. 규칙 엔진이 이 집에서 실제로 되는 후보를 모두 만든다 (하우니·LLM 없이, LayoutMixin._all_candidates).
3. 그중 레퍼런스 구조와 가장 맞는 것을 고르고, 레퍼런스 색·재질을 이 집 마감 목록에서 가장 가까운 것으로 입힌다.
4. 반영한 것 · 바꾼 것 · 뺀 것과 까닭을 돌려준다. 좌표·치수·설치 판정은 늘 규칙 엔진 결과다.
"""
from __future__ import annotations

import copy

from recommender import style_ref
from recommender.cabinet import palette

from . import ai_reference

OVEN_CATS = ("oven",)


class ReferenceMixin:
    def references(self) -> dict:
        refs = style_ref.builtin()
        return {"references": [{"id": r.referenceId, "title": r.title, "layout": r.layoutPreferences.primary,
                                "layout_ko": style_ref.LAYOUT_KO.get(r.layoutPreferences.primary, "모름"),
                                "colors": r.colorPalette, "source": r.analyzed_by.get("source"),
                                "photo_checked": bool(r.analyzed_by.get("photo_checked"))} for r in refs],
                "analyzer": ai_reference.status()}

    def _ref(self, ref_id: str | None, analysis: dict | None) -> style_ref.ReferenceAnalysis:
        if analysis is not None:
            try:
                return style_ref.validate(analysis)
            except Exception as e:
                raise self._invalid(f"레퍼런스 분석 결과가 형식에 맞지 않아요: {str(e)[:200]}") from None
        r = next((x for x in style_ref.builtin() if x.referenceId == ref_id), None)
        if r is None:
            raise self._invalid(f"없는 레퍼런스: {ref_id}")
        return r

    def _ref_oven(self) -> dict | None:
        """오븐: 카탈로그에 있는 빌트인 오븐만 (지어낸 모델 없음). 없으면 None."""
        ps = sorted((p for p in self.catalog.products if p.category in OVEN_CATS and p.install_type == "built_in" and p.on_sale
                     and p.product_dims_mm.w and p.product_dims_mm.h and p.product_dims_mm.d), key=lambda p: p.sku)
        return {"sku": ps[0].sku, "recommended": True} if ps else None

    def assembly_reference(self, pid: str, ref_id: str | None = None, analysis: dict | None = None, commit: bool = False) -> dict:
        ref = self._ref(ref_id, analysis)
        room, p0 = self.get_room(pid), self.get_project(pid)
        apps = self._asm_default_apps()
        oven = self._ref_oven() if ({"oven", "microwave"} & set(ref.tallUnitPreferences.contents)) else None
        if oven:
            apps["oven"] = oven
        cands, why, specs = self._all_candidates(room, p0, apps)
        valid = [c for c in cands if not c["blocking"]]
        oven_dropped = False
        if oven and not valid:  # 오븐장까지 넣으면 어디에도 안 들어가는 집: 오븐장을 빼고 다시 (까닭을 적는다)
            apps.pop("oven", None)
            oven, oven_dropped = None, True
            cands, why, specs = self._all_candidates(room, p0, apps)
            valid = [c for c in cands if not c["blocking"]]
        chosen, fit = style_ref.match(ref, valid)
        summary = self._cands_out(cands, why, specs, apps, [])
        if chosen is None:
            return {"ok": False, "reference": ref.model_dump(), "issues": ["이 집에서는 자동으로 만들 수 있는 조합이 없어 레퍼런스를 적용하지 못했어요"],
                    "excluded": summary["excluded"]}
        pal = palette()
        fin = style_ref.finishes_for(ref, pal)
        walls = {w["wall_id"] for w in chosen["spec"]["walls"]}
        ceil = self._wall_info(room, next(iter(walls)), p0).get("ceiling") or {}
        home = {"excluded": summary["excluded"], "windows": any(o.type == "window" and o.wall_id in walls for o in room.openings),
                "ceiling_ok": bool(ceil.get("ok")), "oven": bool(oven), "oven_dropped": oven_dropped,
                "finish": {k: v for k, v in fin.items() if k != "body"}}
        report = style_ref.explain(ref, chosen, home)
        spec = copy.deepcopy(chosen["spec"])
        res, q = self._try_spec(room, p0, spec, apps)
        if not res["ok"] or res["blocking"]:
            return {"ok": False, "reference": ref.model_dump(), "issues": [x.get("label", x) if isinstance(x, dict) else x for x in (res.get("issues") or res.get("blocking") or [])]}
        if fin:
            self._asm_set_finish(q, {k: v["id"] for k, v in fin.items()})
        asm = q["scene_state"]["kitchen_assembly"]
        asm["reference"] = {"id": ref.referenceId, "title": ref.title, "fit": fit, "report": report,
                            "source": ref.analyzed_by.get("source"), "photo_checked": bool(ref.analyzed_by.get("photo_checked"))}
        out = {"ok": True, "reference": {"id": ref.referenceId, "title": ref.title}, "layout": chosen["layout"],
               "layout_ko": style_ref.LAYOUT_KO[chosen["layout"]], "fit": fit, "report": report, "spec": spec, "apps": apps,
               "finish": {k: v["id"] for k, v in fin.items()}, "score": chosen["score"]}
        if not commit:
            return {**out, "preview": True, "scene_state": q["scene_state"]}
        self._renumber(q)
        self._asm_remember(p0, q)
        p0["scene_state"] = q["scene_state"]
        self._save_project(p0)
        res2 = self._rebuild(pid)
        res2["assembly_result"] = out
        return res2

    def analyze_reference(self, data: bytes, mime: str, ref_id: str) -> dict:
        """사진 한 장 → 검증된 분석 JSON (저장하지 않는다. 적용은 assembly_reference(analysis=...))."""
        try:
            r = ai_reference.analyze(data, mime, ref_id)
        except ai_reference.RefAIUnavailable as e:
            raise self._invalid(str(e)) from None
        except ai_reference.RefAIFailed as e:
            raise self._invalid(str(e)) from None
        return {"analysis": r.model_dump()}
