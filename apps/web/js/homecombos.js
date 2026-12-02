// 우리 집 추천 조합 (docs/builtin-layout/PLAN.md Phase 4): 주방 탭 맨 위. 하우니·AI 없이 서버 규칙 엔진이 만든 조합 카드.
// 카드 → 미리보기(저장 안 함, 지금 설계는 그대로) → 적용(그 조합이 쓰는 벽 세트만 바꾸고 독립 설계안으로 저장).
// 가격은 카탈로그에 있는 값만 더한다. 없으면 금액을 지어내지 않고 '가격 정보 없음'. 할인은 서버가 준 할인 시트 값만 (benefit.js).
import { sumBenefits, totalHtml } from "./benefit.js";
// core.js는 문서(document)를 바로 읽어 node 테스트에서 못 불러온다: 같은 규칙의 esc를 여기 둔다
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

const ROLE_KO = { tall: "냉장고장", sink: "싱크", dishwasher: "식기세척기", cooktop: "인덕션" };
const PART_KO = { flow: "동선", counter: "작업대", storage: "수납", keep: "구조 유지", design: "일체감" };
const won = (v) => `${Math.round(v).toLocaleString("ko-KR")}원`;

/** 서버 결과 → 카드 HTML (순수 함수, 테스트용). st: {list, busy, previewId, note, error} */
export function combosHtml(st, { nameOf = (s) => s, priceOf = () => null, benefitOf = () => null, benefitMeta = null } = {}) {
  const head = `<div class="hc-head"><h3>우리 집 추천 조합</h3><button class="ghost small" data-hc-run ${st.busy ? "disabled" : ""}>${st.list ? "다시 만들기" : "추천 받기"}</button></div>`;
  if (st.busy) return `<section class="dsec hc">${head}<p class="hint-sm">이 집 벽·창·문에 맞는 조합을 만들고 있어요…</p></section>`;
  if (st.error) return `<section class="dsec hc">${head}<p class="hint-sm">${esc(st.error)}</p></section>`;
  if (!st.list) return `<section class="dsec hc">${head}<p class="hint-sm">빈 공간에서 하나씩 놓지 않아도 돼요. 이 집 구조에 맞춘 빌트인 조합을 바로 보여 드려요.</p></section>`;
  if (!st.list.length) return `<section class="dsec hc">${head}<p class="hint-sm">이 집에서는 자동으로 만들 수 있는 조합이 없었어요. 벽 길이를 실측하거나 벽면 맞춤가구로 직접 만들어 주세요.</p></section>`;
  const cards = st.list.map((c) => {
    const apps = [...(c.apps.fridges || []), c.apps.dishwasher, c.apps.cooktop].filter((a) => a && a.sku);
    const prices = apps.map((a) => priceOf(a.sku));
    const known = prices.filter((v) => v != null);
    const price = !apps.length ? "" : known.length === apps.length ? won(known.reduce((s, v) => s + v, 0)) : known.length ? `${won(known.reduce((s, v) => s + v, 0))} + 가격 정보 없는 ${apps.length - known.length}개` : "가격 정보 없음";
    const walls = c.walls.map((w, i) => `벽 ${i + 1}: ${w.roles.map((r) => ROLE_KO[r]).join("·") || "수납"}`).join(" / ") + (c.island ? " / 아일랜드" : "");
    const why = Object.entries(c.score.parts).map(([k, v]) => `<li><b>${PART_KO[k]}</b> ${v == null ? "계산 안 함" : `${v}점`} <small>${esc(c.score.why[k] || "")}</small></li>`).join("");
    const on = st.previewId === c.id;
    return `<article class="hc-card${on ? " on" : ""}" data-hc="${esc(c.id)}">
      <header><span class="hc-type">${esc(c.type_ko)}</span><b>${esc(c.layout_ko)}</b><span class="hc-score">${c.score.total == null ? "" : `${c.score.total}점`}</span></header>
      <p class="hc-row">${esc(walls)}</p>
      <ul class="hc-apps">${apps.map((a) => `<li>${esc(nameOf(a.sku))}${a.recommended ? ` <span class="re-badge">추천 제품</span>` : ""}</li>`).join("")}</ul>
      <p class="hc-row">예상 가전 금액: ${esc(price)}${known.length ? ` <small>(판매가 기준)</small>` : ""}</p>
      ${known.length ? totalHtml(sumBenefits(apps.map((a) => ({ price: priceOf(a.sku), b: benefitOf(a.sku) })), benefitMeta), benefitMeta) || `<p class="hint-sm">이 조합 가전은 할인 정보 없음</p>` : ""}
      <details><summary>추천 이유 · 확인할 것 ${c.checks.length}개</summary><ul class="hc-why">${why}</ul>
        ${c.checks.length ? `<ul class="hc-checks">${c.checks.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}</details>
      <div class="re-acts">${on ? `<button class="primary small" data-hc-apply>이 조합 적용</button><button class="ghost small" data-hc-cancel>미리보기 끄기</button>`
        : `<button class="ghost small" data-hc-preview ${st.previewId ? "disabled" : ""}>3D로 미리보기</button>`}</div></article>`;
  }).join("");
  return `<section class="dsec hc">${head}${st.note ? `<p class="hint-sm">${esc(st.note)}</p>` : ""}<div class="hc-list">${cards}</div></section>`;
}

/** 주방 탭에 붙인다. ctx: {api, pid, nameOf, priceOf, preview(ss), restore(), applied(r), toast} */
export function mountHomeCombos(box, ctx, st) {
  const draw = () => {
    const old = box.querySelector(".hc");
    const html = combosHtml(st, ctx);
    if (old) old.outerHTML = html; else box.insertAdjacentHTML("afterbegin", html);
    wire();
  };
  const run = async () => {
    st.busy = true; st.error = null; draw();
    try {
      const r = await ctx.api(`/api/projects/${ctx.pid}/assembly/candidates`, { method: "POST", body: "{}" });
      st.list = r.candidates; st.note = r.note;
    } catch (e) { st.error = e.message || "조합을 만들지 못했어요"; }
    finally { st.busy = false; draw(); }
  };
  const wire = () => {
    const el = box.querySelector(".hc");
    if (!el) return;
    el.querySelector("[data-hc-run]")?.addEventListener("click", () => { if (st.previewId) { st.previewId = null; ctx.restore(); } run(); });
    el.querySelectorAll("[data-hc]").forEach((card) => {
      const c = st.list.find((x) => x.id === card.dataset.hc);
      card.querySelector("[data-hc-preview]")?.addEventListener("click", async () => {
        try {
          const r = await ctx.api(`/api/projects/${ctx.pid}/assembly/candidates/preview`, { method: "POST", body: JSON.stringify({ spec: c.spec }) });
          if (!r.ok) { ctx.toast((r.issues[0] || {}).label || "이 조합은 지금 미리 볼 수 없어요", true); return; }
          st.previewId = c.id; ctx.preview(r.scene_state); draw();
        } catch (e) { ctx.toast(e.message, true); }
      });
      card.querySelector("[data-hc-cancel]")?.addEventListener("click", () => { st.previewId = null; ctx.restore(); draw(); });
      card.querySelector("[data-hc-apply]")?.addEventListener("click", async () => {
        try {
          const r = await ctx.api(`/api/projects/${ctx.pid}/assembly/candidates/apply`, { method: "POST", body: JSON.stringify({ spec: c.spec }) });
          st.previewId = null;
          await ctx.applied(r);
          if (box.isConnected) draw();
          ctx.toast(`${c.type_ko} ${c.layout_ko} 조합을 적용했어요. 벽면 맞춤가구에서 장·가전을 고칠 수 있어요`);
        } catch (e) { ctx.toast(e.message, true); }
      });
    });
  };
  draw();
  if (!st.list && !st.busy && !st.error && st.auto) run(); // 처음 주방 탭을 열면 바로 만든다
}
