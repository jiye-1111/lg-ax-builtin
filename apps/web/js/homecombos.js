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
  const ex = (st.excluded || []).length ? `<details class="hc-ex"><summary>이 집에서 뺀 레이아웃 ${st.excluded.length}개</summary><ul>${st.excluded.map((x) => `<li><b>${esc(x.layout_ko)}</b> ${esc(x.why)}</li>`).join("")}</ul></details>` : "";
  if (st.busy) return `<section class="dsec hc">${head}<p class="hint-sm">이 집 벽·창·문에 맞는 조합을 만들고 있어요…</p></section>`;
  if (st.error) return `<section class="dsec hc">${head}<p class="hint-sm">${esc(st.error)}</p></section>`;
  if (!st.list) return `<section class="dsec hc">${head}<p class="hint-sm">빈 공간에서 하나씩 놓지 않아도 돼요. 이 집 구조에 맞춘 빌트인 조합을 바로 보여 드려요.</p></section>`;
  if (!st.list.length) return `<section class="dsec hc">${head}<p class="hint-sm">${esc(st.note || "이 집에서는 자동으로 만들 수 있는 조합이 없었어요. 벽 길이를 실측하거나 벽면 맞춤가구로 직접 만들어 주세요.")}</p>${ex}${refsHtml(st)}</section>`;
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
      ${(c.notes || []).map((n) => `<p class="hc-row hc-note">${esc(n)}</p>`).join("")}
      <ul class="hc-apps">${apps.map((a) => `<li>${esc(nameOf(a.sku))}${a.recommended ? ` <span class="re-badge">추천 제품</span>` : ""}</li>`).join("")}</ul>
      <p class="hc-row">예상 가전 금액: ${esc(price)}${known.length ? ` <small>(판매가 기준)</small>` : ""}</p>
      ${known.length ? totalHtml(sumBenefits(apps.map((a) => ({ price: priceOf(a.sku), b: benefitOf(a.sku) })), benefitMeta), benefitMeta) || `<p class="hint-sm">이 조합 가전은 할인 정보 없음</p>` : ""}
      <details><summary>추천 이유 · 확인할 것 ${c.checks.length}개</summary><ul class="hc-why">${why}</ul>
        ${c.checks.length ? `<ul class="hc-checks">${c.checks.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}</details>
      <div class="re-acts">${on ? `<button class="primary small" data-hc-apply>이 조합 적용</button><button class="ghost small" data-hc-cancel>미리보기 끄기</button>`
        : `<button class="ghost small" data-hc-preview ${st.previewId || st.refPreview ? "disabled" : ""}>3D로 미리보기</button>`}</div></article>`;
  }).join("");
  return `<section class="dsec hc">${head}${st.note ? `<p class="hint-sm">${esc(st.note)}</p>` : ""}<div class="hc-list">${cards}</div>${ex}${refsHtml(st)}</section>`;
}

/** 레퍼런스로 만들기: 기본 레퍼런스(미리 분석한 JSON)를 이 집 구조에 맞게 바꾼 결과 + 반영·변경·제외와 까닭 */
export function refsHtml(st) {
  if (!st.refs || !st.refs.length) return "";
  const p = st.refPreview;
  const list = (title, xs, cls) => (xs && xs.length ? `<div class="hc-rep ${cls}"><b>${title}</b><ul>${xs.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : "");
  const chips = st.refs.map((r) => `<button class="re-chip${p?.id === r.id ? " on" : ""}" data-ref="${esc(r.id)}" ${st.previewId || st.refBusy ? "disabled" : ""} title="${esc(r.title)}">${esc(r.title)}</button>`).join("");
  const rep = p ? `<div class="hc-card on"><header><span class="hc-type">레퍼런스</span><b>${esc(p.layout_ko)}</b><span class="hc-score">맞춤 ${Math.round((p.fit || 0) * 100)}%</span></header>
      ${list("반영한 것", p.report.applied, "ok")}${list("바꾼 것", p.report.changed, "chg")}${list("뺀 것", p.report.excluded, "ex")}
      ${p.source ? `<p class="hint-sm">분석 출처: ${esc(p.source)}${p.photo_checked ? "" : " (사진 확인 전)"}</p>` : ""}
      <div class="re-acts"><button class="primary small" data-ref-apply>이 레퍼런스로 적용</button><button class="ghost small" data-ref-cancel>미리보기 끄기</button></div></div>` : "";
  return `<div class="hc-refs"><h4>레퍼런스로 만들기 <small>구조·색은 따르고 이 집에 안 맞는 건 바꿔요</small></h4><div class="re-chips">${chips}</div>${st.refBusy ? `<p class="hint-sm">이 집에 맞추는 중…</p>` : ""}${rep}</div>`;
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
      st.list = r.candidates; st.note = r.note; st.excluded = r.excluded || [];
      if (!st.refs) st.refs = (await ctx.api("/api/references")).references;
    } catch (e) { st.error = e.message || "조합을 만들지 못했어요"; }
    finally { st.busy = false; draw(); }
  };
  const wire = () => {
    const el = box.querySelector(".hc");
    if (!el) return;
    el.querySelectorAll("[data-ref]").forEach((b) => b.addEventListener("click", async () => {
      st.refBusy = true; draw();
      try {
        const r = await ctx.api(`/api/projects/${ctx.pid}/assembly/reference/preview`, { method: "POST", body: JSON.stringify({ reference_id: b.dataset.ref }) });
        if (!r.ok) { ctx.toast((r.issues || [])[0] || "이 레퍼런스는 이 집에 적용할 수 없어요", true); return; }
        const ref = st.refs.find((x) => x.id === b.dataset.ref) || {};
        st.refPreview = { id: b.dataset.ref, layout_ko: r.layout_ko, fit: r.fit, report: r.report, source: ref.source, photo_checked: ref.photo_checked };
        ctx.preview(r.scene_state);
      } catch (e) { ctx.toast(e.message, true); }
      finally { st.refBusy = false; draw(); }
    }));
    el.querySelector("[data-ref-cancel]")?.addEventListener("click", () => { st.refPreview = null; ctx.restore(); draw(); });
    el.querySelector("[data-ref-apply]")?.addEventListener("click", async () => {
      try {
        const id = st.refPreview.id;
        const r = await ctx.api(`/api/projects/${ctx.pid}/assembly/reference`, { method: "POST", body: JSON.stringify({ reference_id: id }) });
        st.refPreview = null;
        await ctx.applied(r);
        if (box.isConnected) draw();
        ctx.toast("레퍼런스를 이 집에 맞춰 적용했어요. 반영·변경·제외 내용은 설계안에 같이 저장했어요");
      } catch (e) { ctx.toast(e.message, true); }
    });
    el.querySelector("[data-hc-run]")?.addEventListener("click", () => { if (st.previewId || st.refPreview) { st.previewId = null; st.refPreview = null; ctx.restore(); } run(); });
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
