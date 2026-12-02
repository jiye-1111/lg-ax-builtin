// 왼쪽 필터의 순수 로직: 적용된 조건을 칩으로 풀기, 하나씩 빼기, 금액 읽기·쓰기. 화면과 떨어져 있어 node로 테스트한다.
import { AXES, INSTALL_STEP, modelKey } from "./options.js";

export const SIZE_W = [["0-650", "폭 650 mm 이하"], ["650-850", "폭 650~850 mm"], ["850-99999", "폭 850 mm 이상"]];
export const SIZE_H = [["0-900", "높이 900 mm 이하"], ["900-1800", "높이 900~1,800 mm"], ["1800-99999", "높이 1,800 mm 이상"]];
const sizeLabel = (list, v) => list.find(([k]) => k === v)?.[1] || v;
const AXIS_ORDER = AXES.map((a) => a.key);

/** 원 → "10만원", "1,650만원", "1.3억원" */
export function wonText(v) {
  if (v >= 1e8) return `${+(v / 1e8).toFixed(1)}억원`;
  return `${Math.round(v / 1e4).toLocaleString("ko-KR")}만원`;
}
/** 가격 범위 → "200만 ~ 300만원". 한쪽이 범위 끝(atMin·atMax)이면 "300만원 이하", "200만원 이상" */
export function budgetText(b) {
  if (b.atMin && !b.atMax) return `${wonText(b.hi)} 이하`;
  if (b.atMax && !b.atMin) return `${wonText(b.lo)} 이상`;
  return `${wonText(b.lo).replace(/원$/, "")} ~ ${wonText(b.hi)}`;
}

/** 직접 넣은 금액(만 원) → 원. 범위(scale.lo~hi) 안으로 맞추고 간격(step)에 붙인다. 숫자가 아니면 null */
export function parseManwon(text, scale) {
  const digits = String(text ?? "").replace(/[,\s]/g, "");
  if (!/^\d+(\.\d+)?$/.test(digits)) return null;
  const snapped = Math.round((Number(digits) * 1e4) / scale.step) * scale.step;
  return Math.min(scale.hi, Math.max(scale.lo, snapped));
}

/** 접힌 '상세 필터' 안에서 고른 조건 수 (설치 방식·품목·가격은 밖에 늘 보이므로 세지 않는다) */
export function detailCount(st) {
  return Object.keys(st.sel || {}).filter((k) => k !== "install").length + (st.fW ? 1 : 0) + (st.fH ? 1 : 0);
}

/** 지금 어떤 조건으로 보고 있는지: [{key, label}] (화면 순서대로). names.cat = {품목 코드: 이름} */
export function appliedFilters(st, names = {}) {
  const sel = st.sel || {}, out = [];
  if (sel.install) out.push({ key: "sel:install", label: sel.install });
  if (st.cat) out.push({ key: "cat", label: names.cat?.[st.cat] || st.cat });
  if (st.budget) out.push({ key: "budget", label: budgetText(st.budget) });
  Object.keys(sel).filter((k) => k !== "install").sort((a, b) => AXIS_ORDER.indexOf(a) - AXIS_ORDER.indexOf(b))
    .forEach((k) => out.push({ key: `sel:${k}`, label: String(sel[k]) }));
  if (st.fW) out.push({ key: "fW", label: sizeLabel(SIZE_W, st.fW) });
  if (st.fH) out.push({ key: "fH", label: sizeLabel(SIZE_H, st.fH) });
  if (st.q) out.push({ key: "q", label: `“${st.q}”` });
  return out;
}

/** 조건 하나를 뺀 새 상태. 품목을 빼면 그 품목의 상세 조건도 같이 뺀다 */
export function clearFilter(st, key) {
  const sel = { ...(st.sel || {}) };
  if (key.startsWith("sel:")) { delete sel[key.slice(4)]; return { ...st, sel }; }
  if (key === "cat") return { ...st, cat: "", sel: sel.install ? { install: sel.install } : {} };
  if (key === "budget") return { ...st, budget: null };
  if (key === "fW" || key === "fH" || key === "q") return { ...st, [key]: "" };
  return { ...st };
}

/** 설치 방식별 모델 수 (빌트인 핏은 빌트인). 색만 다른 제품은 한 모델로 센다: 목록의 "N개 모델"과 같은 단위 */
export function installCounts(variants) {
  const seen = { 빌트인: new Set(), 일반: new Set() };
  for (const v of variants) seen[INSTALL_STEP[v.install_type]]?.add(modelKey(v));
  return { 빌트인: seen.빌트인.size, 일반: seen.일반.size };
}

const ROUND_L = 100; // "800"처럼 100 단위로 쓴 숫자는 800리터대로 읽는다
/** 검색어의 낱말이 모두 들어 있는지. item = { words: [이름·모델명·색상…], liters: [용량] } */
export function matchesQuery(query, item) {
  const hay = item.words.filter(Boolean).join(" ").toLowerCase();
  return String(query ?? "").toLowerCase().split(/\s+/).filter(Boolean).every((t) => {
    if (hay.includes(t)) return true;
    const n = /^\d+$/.test(t) ? Number(t) : null;
    return n != null && n >= ROUND_L && n % ROUND_L === 0 && (item.liters || []).some((l) => l >= n && l < n + ROUND_L);
  });
}

/** 품목이 속한 대분류 키. groups = [[키, 이름, [품목…]], …] (core.js CATEGORY_GROUP) */
export const groupOf = (cat, groups) => groups.find(([, , cs]) => cs.includes(cat))?.[0] || "";

/** 대분류나 품목을 바꾼 뒤의 { grp, cat }. 다른 대분류의 품목을 고르면 대분류도 따라간다 */
export function scopeAfter(prev, patch, groups) {
  if ("grp" in patch) return { grp: patch.grp, cat: "" };
  const cat = patch.cat ?? prev.cat;
  return { grp: cat ? groupOf(cat, groups) || prev.grp : prev.grp, cat };
}

/** 저장해 둔 화면 상태에서 { grp, cat } 되살리기. 둘이 어긋나면 품목 쪽을 믿는다 */
export function scopeRestore(saved, groups) {
  const cat = typeof saved.cat === "string" ? saved.cat : "";
  const grp = groups.some(([k]) => k === saved.grp) ? saved.grp : "";
  return { grp: cat ? groupOf(cat, groups) || grp : grp, cat };
}
