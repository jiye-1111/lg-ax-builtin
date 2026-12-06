// 우리 집 정보: 온보딩 질문, 보유 가전 위치, 설비(콘센트·급수·배수) 위치 표시, 설치 전 확인 목록 (docs/specs/utility-pins.md)
// 판정은 서버(recommender/utility.py)가 한다. 여기서는 입력을 받고 결과를 보여 주기만 한다.
import { CATEGORY, CATEGORY_GROUP, api, esc, post, put, toast, guard } from "./core.js";
import { planView } from "./plan.js";

export const PIN_KIND = { power: "콘센트", water: "급수", drain: "배수" };
export const PIN_STATUS = { existing: "기존 위치 확인", estimated: "기존 위치 추정", candidate: "신설·이설 후보" };
const PIN_SHORT = { existing: "기존", estimated: "추정", candidate: "신설 후보" };
const SOURCE = { user: "직접 표시", user_confirmed: "직접 확인", measured: "실측", floorplan: "도면", scan: "스캔", estimate: "앱 추정" };
const SPACE = { kitchen: "주방", living: "거실", veranda: "베란다", other: "기타" };
const PLAN_KIND = { existing: "기존 설비 활용안", work: "별도 공사 검토안", unknown: "설비 확인 필요" };
const ST_CLS = { met: "ok", unmet: "bad", site: "site", na: "na" };
const catKo = (c) => CATEGORY[c] || c;
const PIN_ICON = { power: "M9 4v5M15 4v5M7 9h10v3a5 5 0 0 1-10 0zM12 17v3", water: "M12 3s6 7 6 11a6 6 0 0 1-12 0c0-4 6-11 6-11z", drain: "M4 8h16M7 8v4a5 5 0 0 0 10 0V8M12 17v4" };
const iconSvg = (k) => `<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="${PIN_ICON[k]}"/></svg>`;

// ---------------- 온보딩 ----------------
const LIVING_SKIP = new Set(["kitchen", "veranda"]);
/** 공간별 연결점 질문. 그 공간에 놓을 가전(보유·구매 예정)을 고르지 않았으면 null(묻지 않음).
 *  고른 가전이 전원만 쓰면 급배수 문구를 뺀다. needs·spaceCats는 서버(GET /home)가 준 표 */
export function utilityQuestion(space, cats, needs, spaceCats) {
  const inSpace = (c) => {
    if (space === "other") return true;
    if (space === "living") return ![...LIVING_SKIP].some((s) => (spaceCats[s] || []).includes(c));
    return (spaceCats[space] || []).includes(c);
  };
  const mine = cats.filter(inSpace);
  if (!mine.length) return null;
  const water = mine.some((c) => (needs[c] || ["power"]).some((k) => k !== "power"));
  return water ? "기존 전원·급배수 연결점을 그대로 사용할 예정인가요?" : "기존 콘센트를 그대로 사용할 예정인가요?";
}
const STEPS = ["people", "owned", "planned", "remodel", "spaces", "works"];

/** 새 집을 만든 뒤(또는 '우리 집 정보'를 눌렀을 때) 묻는다. 좌표·배관 길이·회로는 묻지 않는다. 안 고르면 '아직 모름'.
 *  집이 아직 없을 때(3D로 만드는 동안)는 save(답)·later()를 넘기면 서버 대신 그쪽으로 넘긴다 (makeflow.js). */
export function openOnboarding({ pid, home, catalog, onDone, save, later }) {
  const prof = home.profile;
  const st = {
    people: prof.people, remodel: prof.remodel,
    owned: home.owned.map((o) => ({ category: o.category, sku: o.sku || null })),
    planned: (prof.planned || []).map((o) => ({ category: o.category, sku: o.sku || null })),
    spaces: JSON.parse(JSON.stringify(prof.spaces)),
  };
  let step = 0;
  const box = document.createElement("section");
  box.className = "onb";
  box.setAttribute("role", "dialog");
  box.setAttribute("aria-modal", "true");
  box.setAttribute("aria-label", "우리 집 정보");
  document.body.append(box);
  const close = () => box.remove();
  const chip = (on, attrs, label) => `<button type="button" class="onb-chip${on ? " on" : ""}" aria-pressed="${on}" ${attrs}>${label}</button>`;
  const models = (cat) => catalog.filter((p) => p.category === cat && !p.demo_only);
  const pickHtml = (key) => {
    const list = st[key];
    return CATEGORY_GROUP.map(([g, label, cats]) => `<div class="onb-grp"><h4>${esc(label)}</h4><div class="onb-chips">${cats.map((c) =>
      chip(list.some((x) => x.category === c), `data-cat="${c}"`, esc(catKo(c)))).join("")}</div></div>`).join("")
      + (list.length ? `<div class="onb-models"><h4>모델명 <span class="muted">(선택, 모르면 비워 두세요)</span></h4>${list.map((x, i) => `<label class="onb-model">
        <span>${esc(catKo(x.category))}</span><select data-model="${i}"><option value="">모델 모름</option>${models(x.category).map((p) =>
          `<option value="${esc(p.sku)}"${p.sku === x.sku ? " selected" : ""}>${esc(p.name)} · ${esc(p.sku)}</option>`).join("")}</select></label>`).join("")}</div>` : "");
  };
  const chosen = () => [...new Set([...st.owned, ...st.planned].map((x) => x.category))];
  const utilQ = (s) => utilityQuestion(s, chosen(), home.utility_needs || {}, home.space_cats || {});
  const body = () => {
    const k = STEPS[step];
    if (k === "people") return `<h2>몇 인 가구인가요?</h2><div class="onb-chips big">${["1인", "2인", "3인", "4인 이상"].map((v) => chip(st.people === v, `data-people="${v}"`, v)).join("")}</div>`;
    if (k === "owned") return `<h2>지금 쓰고 있는 가전을 골라 주세요</h2><p class="sub">종류만 골라도 돼요. 어디에 있는지는 편집기에서 표시해요.</p>${pickHtml("owned")}`;
    if (k === "planned") return `<h2>새로 살 계획인 가전이 있나요?</h2><p class="sub">고른 가전은 맞춤가구 배치안을 만들 때 미리 골라 둬요.</p>${pickHtml("planned")}`;
    if (k === "remodel") return `<h2>리모델링·인테리어 계획이 있나요?</h2><div class="onb-chips big">${[["none", "안 해요"], ["partial", "일부 공간만"], ["full", "집 전체"], ["unknown", "아직 모르겠어요"]]
      .map(([v, l]) => chip(st.remodel === v, `data-remodel="${v}"`, l)).join("")}</div>`;
    if (k === "spaces") return `<h2>어느 공간을 꾸밀 건가요?</h2><p class="sub">여러 곳을 골라도 돼요.</p><div class="onb-chips big">${Object.entries(SPACE)
      .map(([s, l]) => chip(st.spaces[s].on, `data-space="${s}"`, l)).join("")}</div>`;
    const on = Object.keys(SPACE).filter((s) => st.spaces[s].on);
    if (!on.length) return `<h2>공간별 공사 계획</h2><p class="sub">꾸밀 공간을 고르지 않았어요. 그대로 마치면 모두 '아직 모름'으로 둘게요.</p>`;
    return `<h2>공간별 공사 계획</h2><p class="sub">답하지 않은 질문은 '아직 모름'으로 둬요.</p>${on.map((s) => `<fieldset class="onb-space"><legend>${SPACE[s]}</legend>
      ${s === "kitchen" ? `<p class="q">싱크대 위치를 바꿀 계획인가요?</p><div class="onb-chips">${[["keep", "유지"], ["move", "이동 고려"], ["unknown", "아직 모르겠어요"]]
        .map(([v, l]) => chip(st.spaces[s].sink === v, `data-sink="${s}" data-v="${v}"`, l)).join("")}</div>` : ""}
      ${utilQ(s) ? `<p class="q">${utilQ(s)}</p><div class="onb-chips">${[["existing", "그대로 사용"], ["consider", "필요한 공사도 고려"], ["unknown", "아직 모르겠어요"]]
        .map(([v, l]) => chip(st.spaces[s].utility === v, `data-util="${s}" data-v="${v}"`, l)).join("")}</div>`
        : s === "kitchen" ? "" : `<p class="sub">이 공간에 놓을 가전을 고르지 않아서 연결점은 묻지 않을게요.</p>`}</fieldset>`).join("")}`;
  };
  const render = () => {
    box.innerHTML = `<div class="onb-card">
      <div class="onb-top"><ol class="onb-dots" aria-label="${step + 1} / ${STEPS.length}">${STEPS.map((_, i) => `<li class="${i <= step ? "on" : ""}"></li>`).join("")}</ol>
        <button type="button" class="linklike" id="onbSkip">나중에 할게요</button></div>
      <div class="onb-body">${body()}</div>
      <div class="onb-foot">${step ? `<button type="button" class="ghost" id="onbPrev">이전</button>` : "<span></span>"}
        <button type="button" class="primary" id="onbNext">${step === STEPS.length - 1 ? "마치기" : "다음"}</button></div></div>`;
    const toggleCat = (key, c) => {
      const i = st[key].findIndex((x) => x.category === c);
      st[key] = i >= 0 ? st[key].filter((_, j) => j !== i) : [...st[key], { category: c, sku: null }];
    };
    box.querySelectorAll("[data-people]").forEach((b) => (b.onclick = () => { st.people = st.people === b.dataset.people ? "unknown" : b.dataset.people; render(); }));
    box.querySelectorAll("[data-remodel]").forEach((b) => (b.onclick = () => { st.remodel = st.remodel === b.dataset.remodel ? "unknown" : b.dataset.remodel; render(); }));
    box.querySelectorAll("[data-cat]").forEach((b) => (b.onclick = () => { toggleCat(STEPS[step], b.dataset.cat); render(); }));
    box.querySelectorAll("[data-model]").forEach((s) => (s.onchange = () => { st[STEPS[step]][+s.dataset.model].sku = s.value || null; }));
    box.querySelectorAll("[data-space]").forEach((b) => (b.onclick = () => { const r = st.spaces[b.dataset.space]; r.on = !r.on; render(); }));
    box.querySelectorAll("[data-sink]").forEach((b) => (b.onclick = () => { const r = st.spaces[b.dataset.sink]; r.sink = r.sink === b.dataset.v ? "unknown" : b.dataset.v; render(); }));
    box.querySelectorAll("[data-util]").forEach((b) => (b.onclick = () => { const r = st.spaces[b.dataset.util]; r.utility = r.utility === b.dataset.v ? "unknown" : b.dataset.v; render(); }));
    box.querySelector("#onbPrev")?.addEventListener("click", () => { step--; render(); });
    box.querySelector("#onbSkip").onclick = guard(async () => {
      if (later) await later(); else if (home.pending) await post(`/api/projects/${pid}/home/skip`, {});
      close(); onDone?.(false);
    });
    box.querySelector("#onbNext").onclick = guard(async () => {
      if (step < STEPS.length - 1) { step++; render(); return; }
      const spaces = Object.fromEntries(Object.entries(st.spaces).map(([s, r]) => [s, s === "kitchen" ? r : { on: r.on, utility: r.utility }]));
      const answers = { people: st.people, remodel: st.remodel, owned: st.owned, planned: st.planned, spaces };
      if (save) await save(answers); else await put(`/api/projects/${pid}/home/profile`, answers);
      close();
      if (!save) toast("우리 집 정보를 저장했어요. 기존 가전과 설비 위치는 '설비·기존 가전'에서 표시할 수 있어요");
      onDone?.(true);
    });
    box.querySelector("#onbNext").focus({ preventScroll: true });
  };
  box.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.stopPropagation(); box.querySelector("#onbSkip").click(); } });
  render();
}

// ---------------- 3D 표시용 ----------------
export function homeMarks(home, placements = []) {
  const linked = new Set(placements.map((p) => p.source_owned_id).filter(Boolean));
  const owned = (home?.owned || []).filter((o) => o.place && !linked.has(o.id)).map((o) => ({
    id: o.id, center_xz: o.place.center_xz, yaw_rad: o.place.yaw_rad, size_m: o.size_m, keep: o.keep, sku: o.sku || null,
    label: `보유 ${catKo(o.category)}${o.place.precision === "approx" ? " (대략)" : ""}${o.keep ? "" : " · 이동 가능"}`,
  }));
  const pins = (home?.pins || []).map((p) => ({ ...p, label: `${PIN_KIND[p.kind]} · ${PIN_SHORT[p.status]}` }));
  return { owned, pins };
}

// ---------------- 2D: 보유 가전·설비 위치 표시 ----------------
/** 큰 평면도 창. 콘센트·급수·배수 핀을 찍고 옮기고 지운다. 보유 가전을 벽에 놓고 옮기고 돌린다. 3D는 onChange로 다시 그린다. */
export function openHomePanel({ pid, room, placements, onChange }) {
  const el = document.createElement("section");
  el.className = "hp";
  el.setAttribute("role", "dialog");
  el.setAttribute("aria-label", "설비 위치·기존 가전");
  document.body.append(el);
  let home = null, tool = "select", newStatus = "existing", sel = null, placing = null, drag = null;
  const close = () => { el.remove(); document.removeEventListener("keydown", onKey); };
  const onKey = (e) => { if (e.key === "Escape" && el.isConnected) { if (placing || tool !== "select") { placing = null; tool = "select"; render(); } else close(); } };
  document.addEventListener("keydown", onKey);
  const load = async () => { home = await api(`/api/projects/${pid}/home`); };
  const changed = async () => { await load(); render(); onChange?.(); };

  // 벽에 붙여 놓기: 가장 가까운 벽, 안쪽을 보게, 몸통 절반만큼 띄워서
  const nearWall = (xz) => {
    let best = null;
    for (const w of room.walls) {
      const [ax, az] = w.start, [bx, bz] = w.end, dx = bx - ax, dz = bz - az, L2 = dx * dx + dz * dz || 1;
      const t = Math.max(0, Math.min(1, ((xz[0] - ax) * dx + (xz[1] - az) * dz) / L2));
      const px = ax + dx * t, pz = az + dz * t, d = Math.hypot(xz[0] - px, xz[1] - pz);
      if (!best || d < best.d) best = { w, px, pz, d, L: Math.sqrt(L2), dx, dz };
    }
    return best;
  };
  const center = () => {
    const pts = room.walls.flatMap((w) => [w.start, w.end]);
    return [pts.reduce((a, p) => a + p[0], 0) / pts.length, pts.reduce((a, p) => a + p[1], 0) / pts.length];
  };
  const onWall = (xz, depth) => {
    const b = nearWall(xz);
    if (!b || b.d > 0.8) return { center_xz: xz, yaw_rad: Math.PI / 2, wall_id: null };
    let nx = -b.dz / b.L, nz = b.dx / b.L;
    const c = center();
    if ((c[0] - b.px) * nx + (c[1] - b.pz) * nz < 0) { nx = -nx; nz = -nz; }
    const off = (b.w.thickness_m || 0.1) / 2 + depth / 2 + 0.02;
    return { center_xz: [+(b.px + nx * off).toFixed(3), +(b.pz + nz * off).toFixed(3)], yaw_rad: Math.atan2(nz, nx), wall_id: b.w.wall_id };
  };
  // 가구 칸에 넣기: 누른 자리가 놓은 가구(장·수납장) 안이면 그 가구 폭 안에서 가전 폭만큼 칸을 잡고 가구 방향을 따른다
  const onCell = (xz, o) => {
    for (const h of placements || []) {
      if (!h.size_m || !String(h.sku || "").startsWith("decor:")) continue;
      const [hw, , hd] = h.size_m, [cx, cz] = h.center_xz, yaw = h.yaw_rad ?? 0;
      const ux = -Math.sin(yaw), uz = Math.cos(yaw), fx = Math.cos(yaw), fz = Math.sin(yaw);
      const dx = xz[0] - cx, dz = xz[1] - cz, along = dx * ux + dz * uz, depth = dx * fx + dz * fz;
      if (Math.abs(along) > hw / 2 || Math.abs(depth) > hd / 2) continue;
      const half = Math.max(0, hw / 2 - o.size_m[0] / 2), u = Math.max(-half, Math.min(half, along));
      return { center_xz: [+(cx + ux * u).toFixed(3), +(cz + uz * u).toFixed(3)], yaw_rad: yaw, wall_id: h.wall_id || null, host_id: h.placement_id };
    }
    return null;
  };
  const spot = (xz, o) => onCell(xz, o) || { ...onWall(xz, o.size_m[2]), host_id: null };
  // 서버에 보내는 위치: 영역·공간은 서버가 자리로 다시 정한다
  const placeBody = (pl, extra) => {
    const b = { ...pl, ...extra };
    return { center_xz: b.center_xz, yaw_rad: b.yaw_rad, wall_id: b.wall_id ?? null, precision: b.precision || "exact",
      approx_label: b.approx_label ?? null, source: b.source || "user", host_id: b.host_id ?? null };
  };
  const pinOnWall = (xz) => {
    const b = nearWall(xz);
    if (!b || b.d > 0.35) return { xz, wall_id: null };
    let nx = -b.dz / b.L, nz = b.dx / b.L;
    const c = center();
    if ((c[0] - b.px) * nx + (c[1] - b.pz) * nz < 0) { nx = -nx; nz = -nz; }
    const off = (b.w.thickness_m || 0.1) / 2 + 0.03;
    return { xz: [+(b.px + nx * off).toFixed(3), +(b.pz + nz * off).toFixed(3)], wall_id: b.w.wall_id };
  };

  const overlay = (sw) => {
    let h = "";
    for (const o of home.owned.filter((q) => q.place)) {
      const [w, , d] = o.size_m, [x, y] = o.place.center_xz, deg = ((o.place.yaw_rad - Math.PI / 2) * 180) / Math.PI;
      const on = sel?.type === "owned" && sel.id === o.id;
      h += `<g class="hp-own${o.keep ? " keep" : ""}${o.place.precision === "approx" ? " approx" : ""}${on ? " sel" : ""}" data-own="${esc(o.id)}">
        <rect transform="rotate(${deg} ${x} ${y})" x="${x - w / 2}" y="${y - d / 2}" width="${w}" height="${d}" style="stroke-width:${sw(on ? 2.5 : 1.5)}px${o.place.precision === "approx" ? `;stroke-dasharray:${sw(5)} ${sw(3)}` : ""}"/>
        <text x="${x}" y="${y}" text-anchor="middle" dominant-baseline="middle" style="font-size:${sw(10)}px">기존 ${esc(catKo(o.category))}</text></g>`;
    }
    for (const p of home.pins) {
      const [x, y] = p.xz, r = sw(9), on = sel?.type === "pin" && sel.id === p.pin_id;
      const from = p.from_pin && home.pins.find((q) => q.pin_id === p.from_pin);
      if (from) h += `<line class="hp-move" x1="${from.xz[0]}" y1="${from.xz[1]}" x2="${x}" y2="${y}" style="stroke-width:${sw(1.5)}px;stroke-dasharray:${sw(4)} ${sw(3)}"/>`;
      h += `<g class="hp-pin k-${p.kind} s-${p.status}${on ? " sel" : ""}" data-pin="${esc(p.pin_id)}">
        <circle cx="${x}" cy="${y}" r="${r}" style="stroke-width:${sw(p.status === "existing" ? 2 : 1.5)}px${p.status === "candidate" ? `;stroke-dasharray:${sw(3)} ${sw(2)}` : ""}"/>
        <text x="${x}" y="${y}" text-anchor="middle" dominant-baseline="central" style="font-size:${sw(9)}px">${{ power: "콘", water: "급", drain: "배" }[p.kind]}</text>
        <text class="hp-pin-l" x="${x}" y="${y + r + sw(10)}" text-anchor="middle" style="font-size:${sw(9)}px">${PIN_SHORT[p.status]}</text></g>`;
    }
    return h;
  };

  const ownedRow = (o) => {
    const on = sel?.type === "owned" && sel.id === o.id;
    const where = !o.place ? `<span class="hp-tag warn">위치 미확인</span>`
      : `<span class="hp-tag">${o.place.precision === "approx" ? `대략 위치${o.place.approx_label ? ` · ${esc(o.place.approx_label)}` : ""}` : "위치 표시됨"}${o.place.host_id ? " · 가구 칸 안" : ""} · ${esc(SPACE[o.place.space] || "공간 미확인")} · ${esc(SOURCE[o.place.source] || o.place.source)}</span>`;
    return `<li class="hp-own-row${on ? " on" : ""}"><button type="button" class="hp-row-btn" data-pick-own="${esc(o.id)}"><b>기존 ${esc(catKo(o.category))}</b>
      <small>${o.sku ? esc(o.sku) : "모델 모름"}${o.dims_known ? "" : " · 치수 미확인 (같은 종류 평균 크기로 그려요)"}</small></button>${where}
      ${o.place ? "" : `<button type="button" class="small" data-place-own="${esc(o.id)}">${placing === o.id ? "도면을 눌러 놓기…" : "도면에 놓기"}</button>`}</li>`;
  };

  const detail = () => {
    if (!sel) return `<p class="hint-sm">핀이나 기존 가전을 누르면 여기서 고쳐요. 끌어서 옮길 수 있어요.</p>`;
    if (sel.type === "owned") {
      const o = home.owned.find((q) => q.id === sel.id);
      if (!o) return "";
      return `<h4>기존 ${esc(catKo(o.category))}</h4>
        <div class="seg2" role="group" aria-label="배치안을 만들 때"><button type="button" class="${o.keep ? "on" : ""}" data-keep="1" aria-pressed="${o.keep}">현재 위치 유지</button><button type="button" class="${o.keep ? "" : "on"}" data-keep="0" aria-pressed="${!o.keep}">이동 가능</button></div>
        <p class="hint-sm">${o.keep ? "자동 배치가 이 가전을 옮기거나 지우지 않아요. 문 여닫이·겹침 판정은 그대로 해요." : "배치안이 이 자리를 쓰면 '옮겨야 해요'로 알려 드려요."}</p>
        ${o.place ? `<label class="hp-chk"><input type="checkbox" id="hpApprox"${o.place.precision === "approx" ? " checked" : ""}> 대략 위치예요</label>
          <input id="hpApproxLabel" maxlength="40" placeholder="예: 냉장고장 왼쪽 칸" value="${esc(o.place.approx_label || "")}"${o.place.precision === "approx" ? "" : " hidden"}>
          <div class="row"><button type="button" class="small ghost" id="hpRot">90° 돌리기</button><button type="button" class="small ghost" id="hpUnplace">위치 지우기</button></div>` : ""}`;
    }
    const p = home.pins.find((q) => q.pin_id === sel.id);
    if (!p) return "";
    const from = p.from_pin && home.pins.find((q) => q.pin_id === p.from_pin);
    return `<h4>${iconSvg(p.kind)} ${PIN_KIND[p.kind]} · ${PIN_STATUS[p.status]}</h4>
      <p class="hint-sm">${esc(SPACE[p.space] || "공간 미확인")} · 출처: ${esc(SOURCE[p.source] || p.source)}${from ? ` · 원래 자리(${PIN_STATUS[from.status]})는 그대로 남아요` : ""}</p>
      ${p.status === "estimated" && p.source !== "estimate" ? `<button type="button" class="small" id="hpConfirm">직접 확인했어요 → 기존 위치 확인</button>` : ""}
      ${p.status === "estimated" && p.source === "estimate" ? `<p class="hint-sm">앱이 짐작한 자리라 '기존 위치 확인'으로 바꿀 수 없어요. 직접 확인한 자리에 새로 찍어 주세요.</p>` : ""}
      ${p.status === "candidate" ? `<p class="hint-sm">신설·이설 후보는 기존 설비로 바뀌지 않아요. 공사가 필요한 안으로 따로 보여 드려요.</p>` : ""}
      <label>높이 <span class="muted">(선택, m)</span><input id="hpH" type="number" step="0.01" min="0" max="3" value="${p.height_m ?? ""}"></label>
      ${p.kind !== "power" ? `<label>제품까지 실제 호스·배관 경로 길이 <span class="muted">(선택, 직접 잰 값, m)</span><input id="hpRoute" type="number" step="0.01" min="0.01" max="30" value="${p.route?.length_m ?? ""}"></label>
        <p class="hint-sm">직선거리로는 판정하지 않아요. 벽·장을 돌아가는 실제 길이를 적어 주세요.</p>` : ""}
      ${p.status !== "candidate" ? `<label class="hp-chk"><input type="checkbox" id="hpConn"${p.conn_checked ? " checked" : ""}> ${p.kind === "power" ? "회로·접지 같은 전원 연결 조건을 직접 확인했어요" : p.kind === "water" ? "수전·분기 같은 급수 연결 조건을 직접 확인했어요" : "배수구 높이·막힘 같은 배수 조건을 직접 확인했어요"}</label>` : ""}
      <div class="row">${p.status !== "candidate" ? `<button type="button" class="small ghost" id="hpRelocate">옮길 자리(이설 후보) 찍기</button>` : ""}
        <button type="button" class="small ghost danger" id="hpDel">지우기</button></div>`;
  };

  const sugg = () => {
    const s = home.suggestions || { owned: [], pins: [] };
    const own = s.owned.filter((c) => home.owned.some((o) => !o.place && o.category === c.category));
    const pins = s.pins.filter((c) => !home.pins.some((p) => p.kind === c.kind && Math.hypot(p.xz[0] - c.xz[0], p.xz[1] - c.xz[1]) < 0.5));
    if (!own.length && !pins.length) return "";
    return `<div class="hp-sugg"><h4>스캔에서 찾은 후보 <span class="muted">맞으면 눌러 주세요</span></h4>
      ${own.map((c, i) => `<button type="button" class="small ghost" data-sugg-own="${i}">이 ${esc(catKo(c.category))}가 우리 집 ${esc(catKo(c.category))}예요</button>`).join("")}
      ${pins.map((c, i) => `<button type="button" class="small ghost" data-sugg-pin="${i}">싱크대 근처 ${PIN_KIND[c.kind]} (추정)으로 표시</button>`).join("")}</div>`;
  };

  const render = () => {
    const unl = home.owned.filter((o) => !o.place);
    el.innerHTML = `<div class="hp-card">
      <header class="hp-head"><div><h2>설비 위치·기존 가전</h2><p class="sub">도면에 콘센트·급수·배수와 지금 쓰는 가전 자리를 표시해요. 가전은 벽이나 놓은 가구 칸 안에 놓을 수 있어요. 모르는 곳은 비워 둬도 돼요.</p></div>
        <button type="button" class="ghost small" id="hpClose">닫기</button></header>
      <div class="hp-tools" role="toolbar" aria-label="표시할 것">
        <button type="button" class="${tool === "select" ? "on" : ""}" data-tool="select">고르기·옮기기</button>
        ${Object.entries(PIN_KIND).map(([k, l]) => `<button type="button" class="${tool === k ? "on" : ""}" data-tool="${k}">${iconSvg(k)}${l}</button>`).join("")}
        <select id="hpStatus" aria-label="새로 찍을 핀 상태"${tool === "select" ? " hidden" : ""}>${Object.entries(PIN_STATUS).map(([k, l]) => `<option value="${k}"${k === newStatus ? " selected" : ""}>${l}</option>`).join("")}</select>
      </div>
      <div class="hp-main"><svg class="plan hp-plan" id="hpPlan" aria-label="평면도"></svg>
        <aside class="hp-side">
          <h3>지금 쓰는 가전 <span class="count">${home.owned.length}</span></h3>
          ${home.owned.length ? `<ul class="hp-owned">${home.owned.map(ownedRow).join("")}</ul>` : `<p class="hint-sm">'우리 집 정보'에서 쓰고 있는 가전을 고르면 여기에 나와요.</p>`}
          ${unl.length ? `<p class="hp-warn">기존 가전 위치 확인 필요: ${unl.map((o) => esc(catKo(o.category))).join(", ")}. 자리를 몰라 다른 배치와 겹치는지 아직 못 봐요 (자동으로 놓지 않아요).</p>` : ""}
          ${sugg()}
          <div class="hp-detail">${detail()}</div>
          <p class="hp-legend"><span class="lg s-existing">기존 위치 확인</span><span class="lg s-estimated">기존 위치 추정</span><span class="lg s-candidate">신설·이설 후보</span></p>
        </aside></div></div>`;
    const svg = el.querySelector("#hpPlan");
    const pv = planView(svg, room, { placements, overlay: "" });
    // 핀·보유 가전은 놓은 제품 위에 그린다 (밑에 깔리면 누를 수 없다)
    svg.insertAdjacentHTML("beforeend", `<g class="hp-top">${overlay(pv.sw)}</g>`);
    svg.classList.toggle("placing", !!placing || tool !== "select");
    el.querySelector("#hpClose").onclick = close;
    el.querySelectorAll("[data-tool]").forEach((b) => (b.onclick = () => { tool = b.dataset.tool; placing = null; render(); }));
    const ss = el.querySelector("#hpStatus");
    if (ss) ss.onchange = () => { newStatus = ss.value; };
    el.querySelectorAll("[data-pick-own]").forEach((b) => (b.onclick = () => { sel = { type: "owned", id: b.dataset.pickOwn }; render(); }));
    el.querySelectorAll("[data-place-own]").forEach((b) => (b.onclick = () => { placing = b.dataset.placeOwn; tool = "select"; sel = { type: "owned", id: placing }; render(); }));
    const s = home.suggestions || { owned: [], pins: [] };
    const sOwn = s.owned.filter((c) => home.owned.some((o) => !o.place && o.category === c.category));
    const sPin = s.pins.filter((c) => !home.pins.some((p) => p.kind === c.kind && Math.hypot(p.xz[0] - c.xz[0], p.xz[1] - c.xz[1]) < 0.5));
    el.querySelectorAll("[data-sugg-own]").forEach((b) => (b.onclick = guard(async () => {
      const c = sOwn[+b.dataset.suggOwn], o = home.owned.find((q) => !q.place && q.category === c.category);
      await api(`/api/projects/${pid}/owned/${o.id}`, { method: "PATCH", body: JSON.stringify({ place: { center_xz: c.center_xz, yaw_rad: c.yaw_rad, precision: "exact", source: "scan" } }) });
      sel = { type: "owned", id: o.id };
      await changed();
    })));
    el.querySelectorAll("[data-sugg-pin]").forEach((b) => (b.onclick = guard(async () => {
      const c = sPin[+b.dataset.suggPin];
      await post(`/api/projects/${pid}/pins`, { kind: c.kind, status: "estimated", source: "scan", xz: c.xz });
      await changed();
    })));
    wireDetail();
    wirePlan(svg, pv);
  };

  const patchOwned = (id, body) => api(`/api/projects/${pid}/owned/${id}`, { method: "PATCH", body: JSON.stringify(body) });
  const patchPin = (id, body) => api(`/api/projects/${pid}/pins/${id}`, { method: "PATCH", body: JSON.stringify(body) });
  const wireDetail = () => {
    const q = (id) => el.querySelector(id);
    if (sel?.type === "owned") {
      const o = home.owned.find((x) => x.id === sel.id);
      el.querySelectorAll("[data-keep]").forEach((b) => (b.onclick = guard(async () => { await patchOwned(o.id, { keep: b.dataset.keep === "1" }); await changed(); })));
      const ap = q("#hpApprox"), al = q("#hpApproxLabel");
      const savePrec = guard(async () => {
        await patchOwned(o.id, { place: placeBody(o.place, { precision: ap.checked ? "approx" : "exact", approx_label: ap.checked ? al.value.trim() || null : null }) });
        await changed();
      });
      if (ap) { ap.onchange = savePrec; al.onchange = savePrec; }
      q("#hpRot")?.addEventListener("click", guard(async () => { await patchOwned(o.id, { place: placeBody(o.place, { yaw_rad: o.place.yaw_rad + Math.PI / 2, host_id: null }) }); await changed(); }));
      q("#hpUnplace")?.addEventListener("click", guard(async () => { await patchOwned(o.id, { place: null }); await changed(); }));
      return;
    }
    if (sel?.type !== "pin") return;
    const p = home.pins.find((x) => x.pin_id === sel.id);
    if (!p) return;
    q("#hpConfirm")?.addEventListener("click", guard(async () => { await patchPin(p.pin_id, { status: "existing", confirm: true }); await changed(); }));
    const num = (v) => (v === "" ? null : parseFloat(v));
    const h = q("#hpH");
    if (h) h.onchange = guard(async () => { await patchPin(p.pin_id, { height_m: num(h.value) }); await changed(); });
    const r = q("#hpRoute");
    if (r) r.onchange = guard(async () => { const v = num(r.value); await patchPin(p.pin_id, { route: v ? { length_m: v } : null }); await changed(); });
    const c = q("#hpConn");
    if (c) c.onchange = guard(async () => { await patchPin(p.pin_id, { conn_checked: c.checked }); await changed(); });
    q("#hpRelocate")?.addEventListener("click", () => { tool = p.kind; newStatus = "candidate"; sel = { type: "relocate", from: p.pin_id, id: p.pin_id }; render(); toast("옮길 자리를 도면에서 눌러 주세요. 원래 자리는 그대로 남아요"); });
    q("#hpDel")?.addEventListener("click", guard(async () => { await api(`/api/projects/${pid}/pins/${p.pin_id}`, { method: "DELETE" }); sel = null; await changed(); }));
  };

  const wirePlan = (svg, pv) => {
    svg.onpointerdown = (e) => {
      const g = e.target.closest("[data-pin],[data-own]");
      if (tool === "select" && !placing && g) {
        sel = g.dataset.pin ? { type: "pin", id: g.dataset.pin } : { type: "owned", id: g.dataset.own };
        drag = { ...sel, start: pv.toWorld(e), moved: false };
        svg.setPointerCapture(e.pointerId);
      }
    };
    svg.onpointermove = (e) => {
      if (!drag) return;
      const at = pv.toWorld(e);
      if (Math.hypot(at[0] - drag.start[0], at[1] - drag.start[1]) < 0.04) return;
      drag.moved = true;
      drag.at = at;
      const node = svg.querySelector(drag.type === "pin" ? `[data-pin="${drag.id}"]` : `[data-own="${drag.id}"]`);
      if (node) node.setAttribute("transform", `translate(${at[0] - drag.start[0]} ${at[1] - drag.start[1]})`);
    };
    svg.onpointerup = guard(async (e) => {
      const d = drag;
      drag = null;
      if (d) {
        if (!d.moved) { render(); return; }
        if (d.type === "pin") { const w = pinOnWall(d.at); await patchPin(d.id, { xz: w.xz, wall_id: w.wall_id }); }
        else { const o = home.owned.find((x) => x.id === d.id); await patchOwned(o.id, { place: placeBody(o.place, spot(d.at, o)) }); }
        await changed();
        return;
      }
      const at = pv.toWorld(e);
      if (placing) {
        const o = home.owned.find((x) => x.id === placing);
        await patchOwned(o.id, { place: placeBody(spot(at, o), { precision: "exact", source: "user" }) });
        placing = null;
        await changed();
        return;
      }
      if (tool in PIN_KIND) {
        const w = pinOnWall(at), from = sel?.type === "relocate" ? sel.from : null;
        const r = await post(`/api/projects/${pid}/pins`, { kind: tool, status: from ? "candidate" : newStatus, source: "user", xz: w.xz, wall_id: w.wall_id, ...(from ? { from_pin: from } : {}) });
        sel = { type: "pin", id: r.pin.pin_id };
        tool = "select";
        await changed();
      }
    });
  };

  guard(async () => { await load(); render(); })();
  return { close };
}

// ---------------- 구매 모달: 제품별 판정 ----------------
const itemLi = (i) => `<li class="uc-i ${ST_CLS[i.status]}"><span class="uc-st">${esc(i.status_ko)}</span><b>${esc(i.label)}</b><small>${esc(i.why)}</small></li>`;

/** 편집기 오른쪽(배치 화면): 놓은 제품마다 설비 판정 한 줄과 아직 남은 확인 항목만. 자세한 건 구매 창에서 */
export function utilitySideHtml(chk, nameOf) {
  const list = chk?.products || [], unl = chk?.owned_unlocated || [];
  if (!list.length && !unl.length) return "";
  const open = (u) => u.items.filter((i) => i.status !== "met" && i.status !== "na");
  const water = list.some((p) => (p.utility.needs || []).some((k) => k !== "power"));
  return `<div class="uc uc-side"><p class="uc-side-h"><b>${water ? "전원·급배수 연결" : "전원 연결"}</b><small>놓은 자리 기준으로 다시 계산해요</small></p>
    ${unl.length ? `<p class="uc-warn">${unl.map((o) => esc(o.label)).join(" · ")}</p>` : ""}
    <ul class="uc-side-list">${list.map((p) => {
      const u = p.utility, left = open(u);
      return `<li data-uc-pl="${esc(p.placement_id || "")}"><b>${esc(nameOf(p.sku) || p.name)}</b><span class="uc-h">${esc(p.headline)}</span>
        ${left.length ? `<small>${left.map((i) => esc(i.label)).join(" · ")}</small>` : `<small>${esc(u.summary)}</small>`}</li>`;
    }).join("")}</ul></div>`;
}

/** 제품마다: 공간 판정 · 설비 판정을 나눠서, 남은 확인 항목까지. 공기청정기만 있으면 급배수 이야기는 나오지 않는다. */
export function utilityOrderHtml(chk, nameOf) {
  if (!chk) return "";
  const shown = chk.products;
  const unl = chk.owned_unlocated || [];
  return `<div class="uc">${unl.length ? `<p class="uc-warn">${unl.map((o) => esc(o.label)).join(" · ")} · 자리를 몰라 겹침을 아직 못 봤어요</p>` : ""}
    <ul class="uc-list">${shown.map((p) => {
      const u = p.utility;
      return `<li class="uc-p${p.verdict === "no_fit" ? " nofit" : ""}"><details><summary><span class="nm">${esc(nameOf(p.sku) || p.name)}</span>
        <span class="uc-h">${esc(p.headline)}</span><span class="uc-s">${esc(u.summary)}</span></summary>
        <p class="uc-kind k-${u.plan_kind}">${PLAN_KIND[u.plan_kind]}${u.work_ko.length ? ` · ${esc(u.work_ko.join("·"))}` : ""}${p.default_hidden ? " · 기존 연결점 그대로 사용을 고르셔서 기본 추천은 아니에요" : ""}</p>
        <ul class="uc-items">${u.items.map(itemLi).join("")}</ul>
        ${u.missing.length ? `<p class="hint-sm">공식 자료에 아직 없는 값: ${esc(u.missing.join(", "))}</p>` : ""}
        ${(p.owned_moves || []).map((m) => `<p class="hint-sm">${esc(m.label)}</p>`).join("")}</details></li>`;
    }).join("")}</ul>
    <div class="row uc-act"><button type="button" class="ghost small" id="ucCopy">설치 전 확인 목록 복사</button><button type="button" class="linklike" id="ucShow">목록 보기</button></div>
    <pre class="uc-text" id="ucText" hidden></pre></div>`;
}

export function checklistText(chk, nameOf) {
  const L = ["[설치 전 확인 목록]", ""];
  for (const o of chk.owned_unlocated || []) L.push(`- ${o.label}`);
  for (const p of chk.products) {
    const u = p.utility;
    L.push(`■ ${nameOf(p.sku) || p.name} (${p.sku})`, `  ${p.headline}`, `  ${u.summary} · ${PLAN_KIND[u.plan_kind]}${u.work_ko.length ? ` (${u.work_ko.join("·")})` : ""}`);
    for (const i of u.items) L.push(`  - [${i.status_ko}] ${i.label}: ${i.why}`);
    if (u.missing.length) L.push(`  - 공식 기준 추가 확인 필요: ${u.missing.join(", ")}`);
    L.push("");
  }
  L.push("※ 판정은 표시한 위치와 공식 자료 기준이에요. 공사 여부와 비용은 현장 확인 뒤 정해져요.");
  return L.join("\n");
}

export function wireUtilityOrder(root, chk, nameOf) {
  const pre = root.querySelector("#ucText");
  if (!pre) return;
  const text = checklistText(chk, nameOf);
  root.querySelector("#ucShow").onclick = () => { pre.textContent = text; pre.hidden = !pre.hidden; };
  root.querySelector("#ucCopy").onclick = async () => {
    pre.textContent = text;
    try { await navigator.clipboard.writeText(text); toast("설치 전 확인 목록을 복사했어요"); }
    catch { pre.hidden = false; toast("복사가 막혀 있어요. 아래 목록을 직접 골라 복사해 주세요", true); }
  };
}
