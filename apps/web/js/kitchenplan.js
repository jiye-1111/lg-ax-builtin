// 하우니로 주방 만들기 (docs/specs/hauni-kitchen.md)
// 무엇을 들일지 → 품목별 후보 카드(여러 개 골라 비교) → 비교안(케이스) → 미리 보기 → 이 안 적용.
// 판정·순위·가격·동선은 서버가 계산한 값만 보여 준다. 여기서는 고른 것을 보내고 받은 결과를 그리기만 한다.
import { esc, CATEGORY } from "./core.js";

const TIER = { ok: ["배치 기준 충족", "ok"], needs_check: ["확인 필요", "check"], blocked: ["현재 배치 불가", "no"] };
const won = (v) => `${Math.round(v).toLocaleString("ko-KR")}원`;
const MAX_PICK = 3;

/**
 * ctx: { pid, api(path, opt), say(cls, html) → 말풍선 요소, log, thumb(sku), toast(msg, bad),
 *        preview(scene_state), restore(), applied(resp), openRun(start), closeBot(), openBot(), bar }
 */
export function kitchenFlow(ctx) {
  let st = null, box = null, pv = null; // pv = 지금 미리 보는 {case_id, layout}
  const call = (path, method = "GET", body) => ctx.api(`/api/projects/${ctx.pid}/kitchen${path}`,
    method === "GET" ? {} : { method, body: JSON.stringify(body ?? {}) });

  const title = (c) => c.items.map((i) => `${c.names?.[i.sku] ? shortName(c.names[i.sku]) : i.sku}${i.qty > 1 ? ` ×${i.qty}` : ""}`).join(" + ");
  const shortName = (n) => n.replace(/^LG\s*/, "").replace(/\s*\(.*\)$/, "");
  const inventoryHtml = () => `<section class="kit-inventory"><h4>우리 집 보유 가전 · 구매 금액 제외</h4>
    ${(st.owned_inventory || []).length ? `<ul>${st.owned_inventory.map((o) => `<li>${esc(CATEGORY[o.category] || o.category)} · ${esc(o.sku || "모델 미등록")}
      <small>${o.place ? o.keep ? "현재 위치 유지" : "이동 가능" : "위치 미등록"}${o.slot ? "" : " · 주방 비교 대상 외"}</small></li>`).join("")}</ul>` : `<p>등록한 보유 가전이 없어요.</p>`}
    <p class="kit-note">기존 자리에 둘 가전은 새 구매 후보에 넣지 않아도 돼요. 옮겨 사용할 때는 모델을 고른 뒤 ‘보유품 재사용’을 선택해 주세요. 같은 모델을 추가 구매할 수도 있어요.</p>
    ${(st.planned_inventory || []).length ? `<button class="small ghost" data-import-planned>우리 집 구매 예정 목록 가져오기</button>` : ""}</section>`;

  // ---- 1. 무엇을 들일지 ----
  const needHtml = (q) => `<p>${esc(q.text)}. 공간과 벽은 이 집에서 읽어 둘게요.</p>
    <div class="chips kit-need">${q.options.map((o) => `<button type="button" class="chip" data-need="${o.id}" aria-pressed="false">${esc(o.label)}</button>`).join("")}</div>
    <button class="primary small" data-need-go disabled>후보 보기</button>`;

  // ---- 2. 후보 카드 (품목마다 여러 개 골라 비교) ----
  const candHtml = () => {
    const picks = st.picks || {};
    const n = Object.values(picks).reduce((a, v) => a * (v.length || 1), 1);
    const any = Object.values(picks).some((v) => v.length);
    return `<p>품목마다 비교해 볼 모델을 골라 주세요. 같은 품목은 한 주방에 같이 넣지 않고, 고른 모델끼리 짝을 지어 비교해요.</p>
      ${st.candidates.map((s) => `<section class="kit-slot"><h4>${esc(s.label)} <label>배치 수량 <select data-qty="${s.slot}" aria-label="${esc(s.label)} 배치 수량">${[1, 2].map((q) => `<option value="${q}" ${(st.qty?.[s.slot] || 1) === q ? "selected" : ""}>${q}대</option>`).join("")}</select></label>
          <small>${(picks[s.slot] || []).length}/${MAX_PICK}</small></h4>
        <ul class="kit-cands">${s.items.map((it) => {
          const on = (picks[s.slot] || []).includes(it.sku), th = ctx.thumb(it.sku);
          const owned = (st.owned_inventory || []).filter((o) => o.sku === it.sku);
          return `<li><button type="button" class="kit-cand" data-slot="${s.slot}" data-sku="${esc(it.sku)}" aria-pressed="${on}">
            <span class="ph">${th ? `<img src="${esc(th)}" alt="" loading="lazy">` : ""}</span>
            <span class="nm"><b>${esc(shortName(it.name))}</b><small>${esc(it.sku)} · ${it.price_krw != null ? won(it.price_krw) : "가격 확인 필요"}</small>
              <small>${esc(it.reason)}</small></span>
            <span class="kit-tag ${it.install.status === "official" ? "ok" : "check"}">${it.install.status === "official" ? "공식 기준" : "기준 확인"}</span>
            <span class="kit-tick" aria-hidden="true"></span></button>
            ${on ? `<div class="kit-reuse"><small>총 ${st.qty?.[s.slot] || 1}대 중 보유품 재사용 ${st.reuse?.[it.sku]?.length || 0}대 · 나머지는 새 구매</small>
              ${owned.map((o, i) => `<label><input type="checkbox" data-reuse="${esc(it.sku)}" data-owned="${esc(o.id)}" data-slot="${s.slot}" ${st.reuse?.[it.sku]?.includes(o.id) ? "checked" : ""} ${o.keep && o.place ? "disabled" : ""}>보유품 ${i + 1} 재사용${o.keep && o.place ? " (위치 유지 중 · 우리 집 정보에서 이동 가능으로 변경)" : ""}</label>`).join("")}</div>` : owned.length ? `<small>우리 집 보유 ${owned.length}대 · 모델을 고르면 재사용 여부를 선택할 수 있어요</small>` : ""}</li>`;
        }).join("")}</ul></section>`).join("")}
      <button class="primary small" data-cases ${any ? "" : "disabled"}>${any ? `비교안 ${n}개 만들기` : "모델을 골라 주세요"}</button>`;
  };

  // ---- 3. 비교안 ----
  const flowLine = (f) => !f ? "" : !f.reachable ? `<li class="no">${esc(f.note)}</li>`
    : `<li>${esc(f.note)} · 작업 동선 ${f.length_m} m · 가장 좁은 곳 ${f.narrowest_m} m <small>(${esc(st.flow_basis)})</small></li>`;
  const priceHtml = (p) => `<div class="kit-price"><span>${esc(p.label)}</span><b>${won(p.subtotal_krw)}</b></div>
    <ul class="kit-rows">${p.rows.map((r) => `<li><span>${esc(r.sku)}${r.qty > 1 ? ` ×${r.qty}` : ""}</span>
      <span>${r.owned_qty ? `보유 ${r.owned_qty}대 제외 · ` : ""}${r.owned ? "새 구매 없음" : `새 구매 ${r.purchase_qty ?? r.qty}대 · ${r.price_krw == null ? "가격 확인 필요" : won(r.line_krw)}`}${r.discount_krw ? ` <small>할인 ${won(r.discount_krw)}</small>` : ""}</span></li>`).join("")}</ul>
    ${p.discount_note ? `<p class="kit-note">${esc(p.discount_note)}</p>` : ""}`;
  const caseHtml = (c, rank, lead = false) => {
    const [tl, tc] = TIER[c.check.tier], lay = c.layouts?.[0];
    const can = lay && !lay.blocking.length;
    return `<article class="kit-case ${tc}" data-case="${c.case_id}">
      <header>${rank ? `<span class="kit-rank">${rank}</span>` : ""}<b>${esc(title(c))}</b><span class="kit-tag ${tc}">${tl}</span></header>
      <ul class="kit-why">${flowLine(c.flow)}${c.check.reasons.slice(0, 3).map((r) => `<li class="${tc}">${esc(r)}</li>`).join("")}
        ${c.check.reasons.length > 3 ? `<li class="muted">그 밖에 ${c.check.reasons.length - 3}가지</li>` : ""}</ul>
      ${priceHtml(c.price)}
      <div class="kit-acts">${lay ? `<button class="small ${can && lead ? "primary" : "ghost"}" data-pv="${c.case_id}">미리 보기</button>` : ""}
        ${(c.layouts || []).length > 1 ? `<button class="small ghost" data-pv="${c.case_id}" data-lay="1">다른 배치</button>` : ""}</div>
    </article>`;
  };
  const compareHtml = () => {
    const by = Object.fromEntries(st.cases.map((c) => [c.case_id, c]));
    const cmp = st.compare, top = cmp.top.map((i) => by[i]);
    const checkTop = !top.length ? cmp.needs_check.slice(0, 2).map((i) => by[i]) : [];
    const shown = new Set([...top, ...checkTop].map((c) => c.case_id));
    const rest = st.cases.filter((c) => !shown.has(c.case_id))
      .sort((a, b) => ["ok", "needs_check", "blocked"].indexOf(a.check.tier) - ["ok", "needs_check", "blocked"].indexOf(b.check.tier));
    const lead = top.length ? `비교안 ${st.cases.length}개 가운데 배치 기준을 충족하고 동선이 좋은 순서로 골랐어요. 실제 설치 조건은 별도 확인이 필요해요.`
      : cmp.needs_check.length ? `공식 기준으로 바로 '설치 가능'이라 할 수 있는 안은 없어요. 아래는 실측·설치 확인이 필요한 대안이에요.`
        : `고른 모델로는 이 집에 놓을 수 있는 안이 없어요. 까닭을 보고 모델이나 벽을 바꿔 주세요.`;
    return `<p>${lead}</p>${st.stale ? `<p class="kit-note">비교한 뒤 집이 바뀌었어요. 미리 보기를 누르면 지금 집으로 다시 계산해요.</p>` : ""}
      ${top.map((c, i) => caseHtml(c, i + 1, i === 0)).join("")}${checkTop.map((c, i) => caseHtml(c, 0, !top.length && i === 0)).join("")}
      ${rest.length ? `<details class="kit-more"><summary>다른 비교안 ${rest.length}개 (놓을 수 없는 안 포함)</summary>${rest.map((c) => caseHtml(c, 0)).join("")}</details>` : ""}
      <div class="chips"><button class="chip" data-repick>모델 다시 고르기</button></div>`;
  };

  // ---- 그리기 ----
  const render = () => {
    if (!box || !st) return;
    const content = st.questions.length ? needHtml(st.questions[0]) : st.cases.length && !box.dataset.repick ? compareHtml() : candHtml();
    box.innerHTML = inventoryHtml() + content;
    bind();
    ctx.log.scrollTop = ctx.log.scrollHeight;
  };
  const busy = async (fn) => {
    box.classList.add("busy");
    try { await fn(); } catch (e) { ctx.toast(e.message || "잠시 뒤 다시 해 주세요", true); } finally { box.classList.remove("busy"); }
  };
  const bind = () => {
    const importPlanned = box.querySelector("[data-import-planned]");
    if (importPlanned) importPlanned.onclick = () => busy(async () => {
      const slots = { refrigerator: "refrigerator", kimchi_refrigerator: "kimchi", dishwasher: "dishwasher", cooktop: "cooktop" };
      const rows = (st.planned_inventory || []).filter((o) => slots[o.category]);
      if (!rows.length) { ctx.toast("구매 예정 목록에 주방 비교 품목이 없어요"); return; }
      st = await call("/brief", "PUT", { ...st.brief, need: [...new Set([...st.brief.need, ...rows.map((o) => slots[o.category])])] });
      for (const slot of new Set(rows.map((o) => slots[o.category]))) {
        const skus = [...new Set([...(st.picks[slot] || []), ...rows.filter((o) => slots[o.category] === slot && o.sku).map((o) => o.sku)])].slice(0, MAX_PICK);
        if (skus.length) st = await call("/picks", "PUT", { slot, skus });
      }
      box.dataset.repick = "1"; render();
    });
    box.querySelectorAll("[data-qty]").forEach((el) => (el.onchange = () => busy(async () => {
      try { st = await call("/picks", "PUT", { slot: el.dataset.qty, skus: st.picks[el.dataset.qty] || [], qty: +el.value }); } finally { render(); }
    })));
    box.querySelectorAll("[data-reuse]").forEach((el) => (el.onchange = () => busy(async () => {
      const slot = el.dataset.slot, reuse = {};
      for (const sku of st.picks[slot] || []) reuse[sku] = [...(st.reuse?.[sku] || [])];
      reuse[el.dataset.reuse] = [...box.querySelectorAll("[data-reuse]:checked")].filter((x) => x.dataset.reuse === el.dataset.reuse).map((x) => x.dataset.owned);
      try { st = await call("/picks", "PUT", { slot, skus: st.picks[slot], reuse }); } finally { render(); }
    })));
    const need = new Set();
    box.querySelectorAll("[data-need]").forEach((b) => (b.onclick = () => {
      const k = b.dataset.need;
      need.has(k) ? need.delete(k) : need.add(k);
      b.setAttribute("aria-pressed", need.has(k));
      box.querySelector("[data-need-go]").disabled = !need.size;
    }));
    const go = box.querySelector("[data-need-go]");
    if (go) go.onclick = () => busy(async () => { st = await call("/brief", "PUT", { need: [...need], owned: st.brief.owned || [] }); render(); });
    box.querySelectorAll(".kit-cand").forEach((b) => (b.onclick = () => busy(async () => {
      const slot = b.dataset.slot, sku = b.dataset.sku, cur = new Set(st.picks[slot] || []);
      if (cur.has(sku)) cur.delete(sku);
      else if (cur.size >= MAX_PICK) { ctx.toast(`한 품목은 ${MAX_PICK}개 모델까지 비교할 수 있어요`, true); return; }
      else cur.add(sku);
      const reuse = Object.fromEntries([...cur].map((s) => [s, st.reuse?.[s] || []]));
      st = await call("/picks", "PUT", { slot, skus: [...cur], reuse });
      render();
    })));
    const mk = box.querySelector("[data-cases]");
    if (mk) mk.onclick = () => busy(async () => {
      mk.textContent = "비교안을 계산하는 중…";
      st = await call("/cases", "POST");
      delete box.dataset.repick;
      render();
    });
    const re = box.querySelector("[data-repick]");
    if (re) re.onclick = () => { box.dataset.repick = "1"; render(); };
    box.querySelectorAll("[data-pv]").forEach((b) => (b.onclick = () => busy(() => preview(b.dataset.pv, +(b.dataset.lay || 0)))));
  };

  // ---- 미리 보기 → 이 안 적용 ----
  const bar = ctx.bar;
  const endPreview = () => { pv = null; bar.hidden = true; bar.innerHTML = ""; ctx.restore(); };
  const preview = async (cid, layout) => {
    const r = await call(`/cases/${cid}/preview`, "POST", { layout });
    pv = { case_id: cid, layout: r.layout.index, spec: r.layout.spec, modules: r.modules, can: !r.layout.blocking.length };
    ctx.preview(r.scene_state);
    ctx.closeBot();
    ctx.look?.(r.layout.wall_id); // 주방 벽이 잘 보이게
    const c = r.case, [tl, tc] = TIER[c.check.tier];
    const editNeedsApply = c.price.rows.some((row) => row.owned_qty && !c.items.find((i) => i.sku === row.sku)?.owned_ids?.length);
    bar.hidden = false;
    bar.innerHTML = `<div class="kit-bar-t"><b>미리 보는 중 · ${esc(title(c))}</b><span class="kit-tag ${tc}">${tl}</span>
        ${r.note ? `<small>${esc(r.note)}</small>` : ""}${!pv.can ? `<small class="no">${esc(r.layout.blocking[0])}</small>` : ""}</div>
      <div class="kit-bar-a">${pv.can ? `<button class="primary small" data-apply>이 안 적용</button>` : ""}
        <button class="ghost small" data-edit ${editNeedsApply ? "disabled" : ""}>장 고쳐 보기</button><button class="ghost small" data-back>그만 보기</button></div>
      ${editNeedsApply ? `<small>보유 가전 연결을 유지하려면 먼저 이 안을 적용한 뒤 장을 편집해 주세요.</small>` : ""}`;
    bar.querySelector("[data-back]").onclick = () => { endPreview(); ctx.openBot(); };
    bar.querySelector("[data-edit]").onclick = () => {
      // 벽면 맞춤가구 편집기로: 미리 보기는 그대로 두고 편집기가 고칠 때마다 다시 미리 본다 (확정해야 저장)
      const s = pv.spec, positions = pv.modules;
      endPreview();
      ctx.openRun({ wall_id: s.wall_id, room: "kitchen", start_mm: s.start_mm,
        proposal_positions: positions,
        rows: Object.fromEntries(Object.entries(s.rows).map(([t, rows]) => [t, rows.map((m, i) => ({ uid: `k${t}${i}`, ...m }))])),
        note: "하우니가 만든 배치예요. 장을 고치면 바로 다시 보여 주고, 확정해야 저장해요" });
    };
    const ap = bar.querySelector("[data-apply]");
    if (ap) ap.onclick = async () => {
      ap.disabled = true; ap.textContent = "적용하는 중…";
      try {
        const resp = await call(`/cases/${pv.case_id}/apply`, "POST", { layout: pv.layout });
        pv = null; bar.hidden = true; bar.innerHTML = "";
        st = resp.kitchen;
        await ctx.applied(resp);
        ctx.toast("이 안을 적용했어요. 장과 가전은 하나씩 옮기거나 색을 바꿀 수 있어요");
      } catch (e) { ap.disabled = false; ap.textContent = "이 안 적용"; ctx.toast(e.message || "적용하지 못했어요", true); }
    };
  };

  return {
    /** 하우니 대화에 주방 만들기 카드를 연다 (이미 고른 것·비교안이 있으면 그대로 이어서) */
    async start() {
      box = ctx.say("hb", `<span class="dots" aria-label="불러오는 중"><i></i><i></i><i></i></span>`);
      box.classList.add("kit");
      try { st = await call(""); render(); } catch { box.innerHTML = `<p>앗, 지금은 주방 정보를 못 불러왔어요. 잠시 뒤 다시 눌러 주세요.</p>`; }
    },
    /** 대화로 고르기: 카드로 고른 것과 같은 상태가 된다 */
    async say(text) {
      const r = await call("/say", "POST", { text });
      st = r.state;
      if (!box || !box.isConnected) { box = ctx.say("hb", ""); box.classList.add("kit"); }
      ctx.say("hb", `<p>${esc(r.reply)}</p>`);
      if (st.cases.length && /비교|추천|케이스|조합/.test(text)) delete box.dataset.repick; else if (st.cases.length) box.dataset.repick = "1";
      render();
    },
    active: () => !!box,
    previewing: () => !!pv,
    cancel: () => { if (pv) endPreview(); },
  };
}

/** 하우니에게 주방 이야기를 한 건지 (모델명·품목) */
export const kitchenTalk = (t) => /냉장고|김치|인덕션|쿡탑|식기세척기|식세기|비교|[A-Z]{1,4}\d[A-Z0-9]{4,}/i.test(t);
