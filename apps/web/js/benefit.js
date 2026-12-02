// 할인 표시. 제품별 할인은 서버가 계산해 /api/catalog 각 제품의 benefit으로 준다 (services/recommender/recommender/benefits.py).
// 쿠폰은 확정 할인이라 가격·합계에 넣고, 카드 결제일 할인은 카드사 조건·월 한도가 있어 '최대 얼마 더'로 따로 보여 준다.
// core.js는 문서(document)를 바로 읽어 node 테스트에서 못 불러온다: 같은 규칙의 esc를 여기 둔다
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const won = (v) => `${Math.round(v).toLocaleString("ko-KR")}원`;

/** 판매가가 바뀌어 할인을 넣지 못한 제품 (이유는 b.reason) */
export const needsCheck = (b) => b?.status === "확인 필요";

/** 제품 가격 한 줄. b: 서버 benefit (없으면 null) */
export function priceTagHtml(price, b) {
  if (typeof price !== "number") return "";
  if (b?.status === "적용" && b.coupon_krw > 0) {
    return `<span class="bn-was"><s>${won(price)}</s></span> <span class="bn-now">${won(b.price_after_coupon_krw)}</span> <small class="bn-tag">쿠폰 -${won(b.coupon_krw)}</small>`
      + (b.card_krw > 0 ? `<small class="bn-card">카드 결제 시 최대 ${won(b.max_benefit_price_krw)}</small>` : "");
  }
  if (b?.status === "적용" && b.card_krw > 0) return `<span class="bn-now">${won(price)}</span> <small class="bn-card">카드 결제 시 최대 ${won(b.max_benefit_price_krw)}</small>`;
  if (b?.status === "확인 필요") return `<span class="bn-now">${won(price)}</span> <small class="bn-check" title="${esc(b.reason)}">할인 확인 필요</small>`;
  return `<span class="bn-now">${won(price)}</span>`;
}

/** 여러 제품 합계. lines: [{price, b}], meta: /api/catalog/benefits */
export function sumBenefits(lines, meta) {
  const t = { list: 0, coupon: 0, card: 0, check: 0, unknown: 0 };
  for (const { price, b } of lines) {
    if (typeof price !== "number") { t.unknown += 1; continue; }
    t.list += price;
    if (b?.status === "적용") { t.coupon += b.coupon_krw || 0; t.card += b.card_krw || 0; }
    if (b?.status === "확인 필요") t.check += 1;
  }
  const cap = meta?.card?.monthly_cap_krw;
  t.capped = typeof cap === "number" && t.card > cap;
  if (t.capped) t.card = cap;
  t.after = t.list - t.coupon;
  return t;
}

const when = (s) => { const m = /^\d{4}-(\d{2})-(\d{2}) (\d{2}:\d{2})/.exec(s || ""); return m ? `${+m[1]}/${+m[2]} ${m[3]} 기준` : ""; };

/** 합계 아래 붙는 할인 줄. 할인도 확인 필요도 없으면 빈 문자열 */
export function totalHtml(t, meta) {
  if (!t.coupon && !t.card && !t.check) return "";
  const rows = [];
  if (t.coupon) rows.push(`<span class="bn-row"><span>쿠폰 적용 합계</span><b>${won(t.after)}</b> <small>쿠폰 -${won(t.coupon)}</small></span>`);
  if (t.card) rows.push(`<span class="bn-row bn-card"><span>카드 결제일 할인</span><b>최대 ${won(t.card)} 더</b> <small>${esc((meta?.card?.issuers || []).join("·"))}${t.capped ? " · 카드사별 월 한도까지" : " · 카드사별 월 한도 있음"}</small></span>`);
  if (t.check) rows.push(`<span class="bn-row bn-check"><small>${t.check}개는 판매가가 바뀌어 할인 확인 필요</small></span>`);
  rows.push(`<span class="bn-note">${esc(when(meta?.checked_at))}${meta?.notice ? ` · ${esc(meta.notice)}` : ""}</span>`);
  return `<span class="bn-total">${rows.join("")}</span>`; // <p> 안에도 들어가도록 span
}
