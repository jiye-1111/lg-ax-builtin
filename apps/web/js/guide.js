// 리모델링 화면 안내: 설치 적합성 검사 카드. 판정은 서버가 계산한 값만 쓴다.
import { esc, shownVerdict } from "./core.js";

const WORST = { fit: 0, conditional: 1, unknown: 2, no_fit: 3 };
const worst = (list) => list.reduce((a, v) => (WORST[v] > WORST[a] ? v : a), "fit");

// 판정 코드 → 검사 카드의 줄. 데이터가 있는 것만 검사한다.
const GROUPS = [
  { label: "놓을 공간", codes: ["dims_unknown", "outside_room", "hits_wall", "clearance_blocked", "tight", "overlaps_object", "overlaps_placement", "surface_overhang", "needs_counter", "needs_wall", "not_on_wall", "no_window_wall"] },
  { label: "제품 문 여는 공간", codes: ["front_blocked"] },
  { label: "통행 공간", codes: ["passage_narrow"] },
  // 아래는 걸릴 때만 줄을 보인다 (카드를 짧게)
  { label: "방문 여닫이", codes: ["door_blocked", "door_swing_assumed"], optional: true },
  { label: "방으로 들여오는 길", codes: ["entry_narrow"], optional: true },
  { label: "창 가림", codes: ["covers_window"], optional: true },
  { label: "천장 높이", codes: ["ceiling_low", "ceiling_tight"], optional: true },
  { label: "벽 길이", codes: ["plan_only"], optional: true }, // 도면에만 있는 벽 앞: 확인 필요 (2026-12-03)
];
// 근거가 부족한 항목도 화면에서 숨기지 않는다.
const NOTES = ["clearance_unknown", "scan_based", "front_space_assumed"];
const VERDICT = { fit: "공간 조건 충족", conditional: "확인 필요", no_fit: "부적합", unknown: "판정 불가" };

export function fitRows(placement) {
  const reasons = placement?.reasons || [];
  const rows = GROUPS.map((g) => {
    const mine = reasons.filter((r) => g.codes.includes(r.code));
    if (g.optional && !mine.length) return null;
    return { label: g.label, verdict: worst(mine.map((r) => r.verdict || placement.verdict || "unknown")), why: [...new Set(mine.map((r) => r.label))].join(" · ") };
  }).filter(Boolean);
  const grouped = new Set(GROUPS.flatMap((g) => g.codes));
  const extra = reasons.filter((r) => !grouped.has(r.code) && r.verdict !== "fit");
  if (extra.length) rows.push({ label: "추가 확인", verdict: worst(extra.map((r) => r.verdict || placement.verdict || "unknown")), why: [...new Set(extra.map((r) => r.label || r.code))].join(" · ") });
  return rows;
}

const BANNER = { fit: "공간 배치 기준 충족 · 설치 조건은 별도 확인", conditional: "추가 조건을 확인해야 해요", no_fit: "이 자리에는 배치하기 어려워요", unknown: "판정할 정보가 부족해요" };

/** 놓은 제품 하나의 설치 확인 카드. life: 서버 life-check의 그 제품 값({daylight, wifi}), 없으면 그 줄을 뺀다 */
export function fitCardHtml(placement, life = null) {
  // 공간 조건 충족과 실제 설치 확인은 다르다. 조건부·미확인 이유를 유지한다.
  let v = shownVerdict(placement.verdict in VERDICT ? placement.verdict : "unknown");
  // 도면에만 있는 벽 앞은 들어가도 '확인 필요' (스캔이 못 본 곳이라 실제 길이를 재야 확정)
  const planOnly = v === "fit" && (placement?.reasons || []).some((r) => r.code === "plan_only");
  if (planOnly) v = "conditional";
  // 이미 충족한 공간 항목은 접고 조건부·미확인·불가 이유를 보여 준다.
  const rows = fitRows(placement).map((r) => {
    if (planOnly && r.label === "벽 길이") return { ...r, verdict: "conditional", word: "확인 필요" };
    const rv = shownVerdict(r.verdict); return { ...r, verdict: rv, why: rv !== "fit" ? r.why : "", word: VERDICT[rv] };
  }).filter((r) => r.verdict !== "fit");
  // 채광·와이파이는 판정이 아니라 그 자리 정보로만 보여 준다
  for (const [k, label] of [["daylight", "채광"], ["wifi", "와이파이"]]) {
    const x = life?.[k];
    if (x) rows.push({ label, verdict: x.status === "unknown" ? "unknown" : "info", why: x.label, word: "", life: x.status === "unknown" ? k : "" });
  }
  return `<section class="fit-card v-${v}" aria-label="설치 확인 결과">
    <header><span class="mark" aria-hidden="true">${v === "fit" ? "✓" : v === "no_fit" ? "✕" : "!"}</span><h3>${planOnly ? "벽 길이를 확인해야 해요" : BANNER[v]}</h3></header>
    ${rows.length ? `<ul>${rows.map((r) => `<li class="v-${r.verdict}"><span class="dot" aria-hidden="true"></span><span class="what">${esc(r.label)}${r.why ? `<small>${esc(r.why)}</small>` : ""}</span>${r.life ? `<button class="small ghost" data-life="${r.life}">정하기</button>` : `<b>${esc(r.word)}</b>`}</li>`).join("")}</ul>` : ""}
  </section>`;
}

export const VERDICT_LABEL = VERDICT;
// 이 카드는 공간 검사이며 연결 조건은 별도 확인 목록에서 본다.
export const INSTALL_NOTE = "전원·급배수·반입 등 실제 설치 조건은 별도 확인이 필요해요";
