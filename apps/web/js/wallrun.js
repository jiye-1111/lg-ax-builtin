// 벽면 맞춤가구 편집기: 벽을 고르면 그 벽만 정하고, 장은 하나씩 골라 '미리보기 → 여기에 놓기'로 넣는다 (docs/specs/wall-run.md).
// 고칠 때마다 서버 미리보기(/runs/preview)를 받아 3D에 그대로 보여 준다. 장을 놓거나 '저장'을 눌러야 저장된다.
// 자리·사용 폭·문제·판정·필수 구성은 서버가 계산한다. 여기서는 그리고, 고친 값을 모아 보낸다.
import { bayCardHtml } from "./baycard.js";
import { esc } from "./core.js";
import { addSku, dropSku, findPlan, flowHtml, newFlow, planRequest, samePlanRequest, setScope, setWall, toggleClear, toggleWall } from "./planflow.js";
import { requestPlans } from "./planclient.js";
import { josa, nextState, placeable, placementErrors, snapS, swapKinds } from "./wallbuild.js";

const TIERS = ["base", "wall"];
const TIER_KO = { base: "하부·키큰장", wall: "상부장" };
const LEVEL_MARK = { no: "✕", check: "!", info: "i" };
const VERDICT_KO = { fit: "적합", conditional: "조건부", no_fit: "불가", unknown: "확인 필요" };
const STATUS_KO = { ok: "맞음", check: "확인 필요", site: "현장 확인", blocked: "불가", none: "공식 자료 없음" };
const STYLE_KO = { door: "여닫이", drawer: "서랍", open: "오픈", pullout: "인출", flap: "플랩", homecafe: "홈카페 칸" };
const ROOM_KO = { kitchen: "주방", living: "거실" };
const n0 = (v) => Math.round(v).toLocaleString("ko-KR");
let uidSeq = 0;
const uid = () => `m${++uidSeq}`;

/** 정면도 왼쪽 끝 기준 s(mm) ↔ 세계 좌표. 서버 runs.wall_axes와 같은 규칙 */
export function wallAxes(w, center) {
  const dx = w.end[0] - w.start[0], dz = w.end[1] - w.start[1], L = Math.hypot(dx, dz) || 1e-9;
  const u = [dx / L, dz / L];
  let v = [-u[1], u[0]];
  const mid = [w.start[0] + dx / 2, w.start[1] + dz / 2];
  if (v[0] * (center[0] - mid[0]) + v[1] * (center[1] - mid[1]) < 0) v = [-v[0], -v[1]];
  const r = [v[1], -v[0]];
  const flip = u[0] * r[0] + u[1] * r[1] < 0;
  const origin = flip ? w.end : w.start;
  return { origin, r, v, L, flip, sOf: (p) => ((p[0] - origin[0]) * r[0] + (p[1] - origin[1]) * r[1]) * 1000,
    dist: (p) => Math.abs((p[0] - origin[0]) * v[0] + (p[1] - origin[1]) * v[1]) };
}
export function roomCenter(room) {
  const m = room.walls.map((w) => [(w.start[0] + w.end[0]) / 2, (w.start[1] + w.end[1]) / 2]);
  return [m.reduce((a, p) => a + p[0], 0) / m.length, m.reduce((a, p) => a + p[1], 0) / m.length];
}
/** 그 자리에서 가장 가까운 벽 (놓인 가전을 장으로 감쌀 때) */
export function nearestWall(room, xz) {
  const c = roomCenter(room);
  let best = null;
  for (const w of room.walls) {
    const ax = wallAxes(w, c), s = ax.sOf(xz) / 1000;
    if (s < -0.2 || s > ax.L + 0.2) continue;
    const d = ax.dist(xz);
    if (!best || d < best.d) best = { w, d, ax };
  }
  return best;
}

/** 그 자리 가까이(0.8 m 안) 있는 벽들, 가까운 순서 */
export function nearWalls(room, xz, within = 0.8) {
  const c = roomCenter(room), out = [];
  for (const w of room.walls) {
    const ax = wallAxes(w, c), s = ax.sOf(xz) / 1000;
    if (s < -0.2 || s > ax.L + 0.2) continue;
    const d = ax.dist(xz);
    if (d <= within) out.push({ w, d, ax });
  }
  return out.sort((a, b) => a.d - b.d);
}

/** 프리셋 → 정면도 모듈(보낼 값). over: 고친 값 */
export function moduleFrom(preset, over = {}) {
  return { uid: uid(), preset: preset.id, gap_mm: 0, ...over };
}

// ---------- 정면도 ----------
const WALL_GAP = 5; // 장 등과 벽 면 사이 (서버 runs.WALL_GAP_MM)
function elevationSvg(rep, st, cabs, palette, H, ceil) {
  const L = rep.wall.length_mm, pad = 120;
  const fs = Math.round(Math.max(80, L / 58)); // 글자 크기 (정면도 mm 단위). 긴 벽도 읽히게
  const hexOf = (id) => palette.panel?.find((f) => f.id === id)?.hex || "#eee";
  const bad = new Set(rep.issues.filter((i) => i.level === "no").map((i) => i.id));
  const selMod = st.sel?.type === "mod" ? st.rows.base.concat(st.rows.wall).find((m) => m.uid === st.sel.uid)?._pid : null;
  const pend = st.pending ? st.rows.base.concat(st.rows.wall).find((m) => m.uid === st.pending)?._pid : null;
  const ops = rep.openings.map((o) => {
    const w = o.s1 - o.s0, h = o.y1 - o.y0;
    if (o.type === "window") return `<g class="el-win"><rect x="${o.s0}" y="${-o.y1}" width="${w}" height="${h}"/><path d="M${o.s0 + w / 2} ${-o.y1}v${h}M${o.s0} ${-o.y0 - h / 2}h${w}"/><text x="${o.s0 + w / 2}" y="${-o.y1 - 30}">창</text></g>`;
    return `<g class="el-door"><rect x="${o.s0}" y="${-o.y1}" width="${w}" height="${h}"/><path d="M${o.s0} 0 A ${w} ${w} 0 0 1 ${o.s0 + w} ${-w}"/><text x="${o.s0 + w / 2}" y="${-o.y1 - 30}">${o.type === "door" ? "문" : "통로"}</text></g>`;
  }).join("");
  // 놓을 수 있는 구간: 빈 벽이거나 장을 고르는 중일 때만 (바닥 띠 = 하부·키큰장, 위 띠 = 상부장)
  const showFree = !rep.modules.length || st.adding || st.pending;
  const free = showFree ? [["base", -40], ["wall", -1500]].flatMap(([b, y]) => placeable(rep, b).map(([a, c]) =>
    `<g class="el-free"><path d="M${a + 12} ${y}H${c - 12}"/>${c - a > 900 ? `<text x="${(a + c) / 2}" y="${y - 30}">${b === "base" ? "하부·키큰장" : "상부장"} 놓을 수 있어요</text>` : ""}</g>`)).join("") : "";
  const others = (rep.others || []).filter((x) => x.kind !== "fridge").map((x) => `<g class="el-other"><rect x="${x.s0}" y="${-x.y1}" width="${x.s1 - x.s0}" height="${x.y1 - x.y0}" rx="6"/>${x.s1 - x.s0 > 6 * fs ? `<text x="${(x.s0 + x.s1) / 2}" y="${-x.y1 + Math.min(260, (x.y1 - x.y0) / 2)}">${esc(x.label)}</text>` : ""}</g>`).join("");
  const mods = rep.modules.map((m) => {
    const c = cabs[m.id];
    if (!c) return "";
    const w = m.s1 - m.s0, h = c.outer_mm.h, y = -(m.y0 + h);
    const isGlass = !!c.glass;
    const open = c.parts?.style === "open";
    const name = m.label.replace(/ (\d+)$/, "");
    const txt = w > (name.length * 0.95 + 0.6) * fs ? `<text x="${m.s0 + w / 2}" y="${y + Math.min(h / 2, 260)}">${esc(name)}</text>` : "";
    const cav = m.kind === "fridge" || m.kind === "dishwasher" ? `<rect class="el-cav" x="${m.s0 + 24}" y="${y + (m.kind === "fridge" ? (c.parts.upper_h || 0) : (c.parts.counter || 0))}" width="${w - 48}" height="${h - (m.kind === "fridge" ? (c.parts.upper_h || 0) : (c.parts.counter || 0))}"/>` : "";
    const tvCav = m.kind === "tvwall" ? `<rect class="el-cav" x="${m.s0 + c.parts.side_w}" y="${y + c.parts.upper_h}" width="${w - 2 * c.parts.side_w}" height="${h - c.parts.upper_h - c.parts.media_h}"/>` : "";
    // 천장 마감판: 몸체와 따로, 결이 다른 판으로. 천장을 확인하기 전에는 점선으로 자리만
    const fill = m.top_fill_mm > 0 ? `<rect class="el-fill" x="${m.s0}" y="${y - m.top_fill_mm}" width="${w}" height="${m.top_fill_mm}" style="fill:${hexOf(c.finish?.front)}"/><rect class="el-fill-hatch" x="${m.s0}" y="${y - m.top_fill_mm}" width="${w}" height="${m.top_fill_mm}"/>`
      : m.fill_state === "need_ceiling" && ceil > -y ? `<rect class="el-fill-wait" x="${m.s0}" y="${-ceil}" width="${w}" height="${ceil + y}"/>` : "";
    const cls = `${m.id === selMod ? " on" : ""}${m.id === pend ? " pend" : ""}${bad.has(m.id) ? " bad" : ""}`;
    return `<g class="el-mod${cls}" data-mid="${esc(m.id)}" tabindex="0" role="button" aria-label="${esc(m.label)}">
      ${fill}<rect class="el-body" x="${m.s0}" y="${y}" width="${w}" height="${h}" rx="6" style="fill:${isGlass ? "#dfeaf0" : open ? "#f7f4ee" : hexOf(c.finish?.front)}"/>${cav}${tvCav}${txt}</g>`;
  }).join("");
  const fridges = (rep.fridges || []).map((f) => {
    const on = st.sel?.type === "fridge" && st.sel.id === f.id;
    const v = f.check?.verdict;
    return `<g class="el-fr${on ? " on" : ""}${v === "no_fit" ? " bad" : ""}" data-fid="${esc(f.id)}" tabindex="0" role="button" aria-label="${esc(f.label)}">
      <rect x="${f.s0}" y="${-f.h}" width="${f.s1 - f.s0}" height="${f.h}" rx="10"/><path d="M${(f.s0 + f.s1) / 2} ${-f.h + 40}V-60"/>
      ${f.s1 - f.s0 > 5 * fs ? `<text x="${(f.s0 + f.s1) / 2}" y="${-f.h / 2}">냉장고</text>` : ""}</g>`;
  }).join("");
  const ceilLine = `<g class="el-ceil${st.ceilOk ? "" : " unsure"}"><path d="M${-pad} ${-ceil}H${L + pad}"/><text x="${L + pad - 10}" y="${-ceil - 0.45 * fs}">${st.ceilOk ? `천장 ${n0(ceil)}` : "천장 확인 전"}</text></g>`;
  return `<svg class="el-svg" id="elSvg" viewBox="${-pad} ${-ceil - pad - fs} ${L + 2 * pad} ${ceil + 2 * pad + 2.4 * fs + fs}" preserveAspectRatio="xMidYMid meet" aria-label="벽 정면도" style="font-size:${fs}px">
    <defs><pattern id="elHatch" width="60" height="60" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><path d="M0 0V60" class="el-hatch"/></pattern></defs>
    <rect class="el-wall" x="0" y="${-ceil}" width="${L}" height="${ceil}"/>
    ${ops}${free}${others}${fridges}${mods}${ceilLine}
    <path class="el-floor" d="M${-pad} 0H${L + pad}"/>
    <g class="el-dim"><path d="M0 ${0.6 * fs}v${0.8 * fs}M${L} ${0.6 * fs}v${0.8 * fs}M0 ${fs}H${L}"/><text x="${L / 2}" y="${2.1 * fs}">벽 ${n0(L)} mm</text></g>
  </svg>`;
}

// ---------- 편집기 ----------
/**
 * mount: 편집기를 그릴 곳. ctx: {
 *   pid, room, presets, finishes, kinds, api(path, opt), placed(): 지금 저장된 배치, runs(): 저장된 세트,
 *   preview(scene_state), restore(end), saved(resp): 하나 놓거나 저장한 뒤, confirmed(resp, msg): 닫기,
 *   doors(scene_state) → [{id, label, clear, hits}], candidates(kind) → [{sku,name,rule}], toast(msg, bad), wallPick(on), lookWall(wid), look(xz) }
 * start: {run?: 저장된 세트, wall_id?, room?, rows?: 처음 놓아 볼 모듈(상세의 '맞춤장 만들기'), note?}
 */
export function openRunEditor(mount, ctx, start = {}) {
  const P = ctx.presets, byId = Object.fromEntries(P.presets.map((p) => [p.id, p]));
  const st = {
    run_id: null, wall_id: null, room: start.room || start.run?.room || null, rows: { base: [], wall: [] },
    pending: null, sel: null, moves: {}, kitchen: {}, rep: null, cabs: {}, busy: false, seq: 0, picking: false,
    adding: false, palRoom: start.room === "living" ? "living" : "kitchen", note: start.note || "", dirty: false, savedAny: false,
    leaving: false, ceilOk: false, folded: false, targetId: null, checking: false, previewError: null,
    // 범위 → 벽 → 가전 → 배치안 (planflow.js). 패널을 그냥 열면 여기서 시작한다. 특정 벽·장으로 열면(제품 상세 '맞춤장 만들기' 등) 바로 편집기
    flow: start.wall_id || start.run || start.rows ? null : newFlow(ctx.planned?.()), flowKeep: null,
  };
  let first = start.rows ? TIERS.flatMap((t) => (start.rows[t] || []).map((m) => ({ t, m }))) : [];
  const all = () => TIERS.flatMap((t) => st.rows[t].map((m, i) => ({ m, t, i })));
  const find = (u) => all().find((q) => q.m.uid === u);
  const modOf = (mid) => all().find((q) => q.m.id === mid || q.m._pid === mid);
  const fridgeOf = (id) => st.rep?.fridges?.find((f) => f.id === id);
  const selectFridge = (id) => {
    if (!fridgeOf(id)) return;
    if (st.pending) { ctx.toast("미리보는 장을 적용하거나 취소한 뒤 기준 제품을 바꿔 주세요"); return; }
    st.targetId = id; st.sel = { type: "fridge", id }; st.adding = false; render();
  };
  const labelOf = (m) => byId[m.preset || st.cabs[m._pid]?.preset]?.label || ctx.kinds[st.cabs[m._pid]?.kind]?.label || "장";
  const spec = () => ({
    ...(st.run_id ? { run_id: st.run_id } : {}), wall_id: st.wall_id, absolute: true, ...(st.room ? { room: st.room } : {}),
    ...(Object.keys(st.kitchen).length ? { kitchen: st.kitchen } : {}),
    moves: Object.entries(st.moves).map(([id, s]) => ({ id, s_mm: s })),
    rows: Object.fromEntries(TIERS.map((t) => [t, st.rows[t].map(({ uid: _u, _pid, ...m }) => m)])),
  });

  // 미리보기: 고칠 때마다 (0.15초 모아서)
  let timer = null;
  const refresh = () => { clearTimeout(timer); ++st.seq; st.checking = !!st.wall_id; st.previewError = null; timer = setTimeout(run, 150); };
  const run = async () => {
    if (!st.wall_id) { st.rep = null; st.checking = false; ctx.restore(); render(); return; }
    const seq = st.seq;
    try {
      const r = await ctx.api(`/api/projects/${ctx.pid}/runs/preview`, { method: "POST", body: JSON.stringify(spec()) });
      if (seq !== st.seq) return;
      st.rep = r;
      if (!st.targetId && r.fridges?.length === 1) st.targetId = r.fridges[0].id;
      if (st.targetId && !st.sel && r.fridges?.some((f) => f.id === st.targetId)) st.sel = { type: "fridge", id: st.targetId };
      for (const t of TIERS) st.rows[t].forEach((m, i) => {
        const q = r.modules.find((x) => x.tier === t && x.idx === i);
        if (!q) return;
        m._pid = q.id;
        if (m.s_mm == null) m.s_mm = q.s0; // 서버가 제안한 빈 자리 (놓기 전까지는 미리보기)
      });
      st.cabs = Object.fromEntries(r.scene_state.placements.filter((x) => x.cab).map((x) => [x.placement_id, x.cab]));
      st.ceilOk = !!r.kitchen?.ceiling?.ok;
      ctx.preview(r.scene_state);
      st.doors = ctx.doors(r.scene_state) || [];
      st.checking = false;
    } catch (e) {
      if (seq !== st.seq) return;
      st.checking = false; st.previewError = e.message || "미리보기를 다시 확인해 주세요";
      ctx.toast(e.message || "미리보기를 못 했어요", true);
      if (st.pending) { dropPending(); return; } // 놓을 수 없는 모듈(냉장고 위 공간 부족 등)은 넣지 않는다
    }
    render();
    mount.dataset.ver = String(seq); // 미리보기를 받아 다시 그린 횟수 (브라우저 점검이 기다린다)
  };

  // ---------- 되돌리기 (이 벽 편집 전체, 50번까지) ----------
  // 고치기 전 모습을 쌓아 둔다. 미리보기 중인 장은 아직 놓은 것이 아니라 넣지 않는다.
  // 되돌린 모습이 마지막 저장과 다르면 '저장 안 됨'이 되고, 저장을 눌러야 반영된다
  const HIST_MAX = 50;
  const hist = { past: [], future: [], saved: "" };
  const core = (o) => JSON.stringify({ rows: o.rows, moves: o.moves, kitchen: o.kitchen });
  const CFG_KEYS = ["preset", "kind", "outer_mm", "parts", "finish", "glass", "base_mm", "mode", "measured_mm"];
  const snap = () => {
    const rows = {}, cfg = {};
    for (const t of TIERS) {
      rows[t] = st.rows[t].filter((m) => m.uid !== st.pending).map(({ _pid, uid: _u, ...m }) => m);
      // 지운 뒤 저장한 장을 되살릴 때 쓸 설정 (그 번호의 장이 이미 없으면 이 값으로 새로 만든다)
      for (const m of st.rows[t]) { const c = m.id && st.cabs[m._pid]; if (c) cfg[m.id] = Object.fromEntries(CFG_KEYS.filter((k) => c[k] != null).map((k) => [k, c[k]])); }
    }
    return JSON.stringify({ rows, moves: st.moves, kitchen: st.kitchen, cfg });
  };
  const histSync = () => ctx.onHist?.();
  const remember = () => {
    const now = snap();
    if (hist.past[hist.past.length - 1] === now) return;
    hist.past.push(now);
    if (hist.past.length > HIST_MAX) hist.past.shift();
    hist.future.length = 0;
    histSync();
  };
  const histReset = () => { hist.past.length = 0; hist.future.length = 0; hist.saved = core(JSON.parse(snap())); histSync(); };
  const restoreSnap = (txt) => {
    const o = JSON.parse(txt);
    const alive = new Set(ctx.placed().map((x) => x.placement_id));
    const back = (m) => (m.id && !alive.has(m.id) && o.cfg?.[m.id] ? { ...o.cfg[m.id], ...m, id: undefined, uid: uid() } : { ...m, uid: uid() });
    st.rows = { base: (o.rows.base || []).map(back), wall: (o.rows.wall || []).map(back) };
    st.moves = o.moves || {}; st.kitchen = o.kitchen || {};
    st.pending = null; st.sel = null; st.adding = false; st.leaving = false;
    st.dirty = core(o) !== hist.saved;
    refresh(); render(); histSync();
  };
  const travel = (from, to, msg) => {
    if (st.busy || !st.wall_id) return;
    if (st.pending && from === hist.past) { dropPending(); ctx.toast("미리보기를 취소했어요"); return; }
    const txt = from.pop();
    if (txt == null) { histSync(); return; }
    if (st.pending) dropPending(false);
    to.push(snap());
    if (to.length > HIST_MAX) to.shift();
    restoreSnap(txt);
    ctx.toast(st.dirty ? `${msg}. 저장을 눌러야 반영돼요` : msg);
  };

  // ---------- 바꾸기 ----------
  const change = (fn, dirty = true) => { if (dirty) remember(); fn(); if (dirty) st.dirty = true; refresh(); render(); };
  const tierOf = (p) => (ctx.kinds[p.kind]?.band === "wall" ? "wall" : "base");
  /** 카탈로그에서 고른 모듈을 미리보기로만 넣는다 (취소하면 아무것도 안 남음) */
  const startAdd = (pid, extra = {}) => {
    const p = byId[pid];
    if (!p) return;
    if (st.pending) dropPending(false);
    const m = { uid: uid(), preset: p.id, s_mm: null, fill: true, ...extra };
    st.rows[tierOf(p)].push(m);
    st.pending = m.uid; st.sel = { type: "mod", uid: m.uid }; st.adding = false;
    if (!st.room && p.room) st.room = p.room;
    refresh(); render(); ctx.onHist?.();
  };
  const dropPending = (redo = true) => {
    const q = st.pending && find(st.pending);
    if (q) st.rows[q.t].splice(q.i, 1);
    st.pending = null; st.sel = null;
    if (redo) { refresh(); render(); }
    ctx.onHist?.();
  };
  const patch = (u, fn) => change(() => { const q = find(u); if (q) fn(q.m, q); });
  const cfgOf = (m) => st.cabs[m._pid] || null;
  const saveErrors = () => st.checking ? ["치수와 설치 조건을 확인하고 있어요"] : st.previewError ? [st.previewError] : placementErrors(st.rep, st.cabs);

  // ---------- 저장 ----------
  const save = async (msg) => {
    if (st.busy || !st.wall_id) return null;
    const errors = saveErrors();
    if (errors.length) { ctx.toast(errors[0], true); return null; }
    st.busy = true; render();
    const placing = st.pending && find(st.pending);
    const before = snap();
    try {
      const r = await ctx.api(`/api/projects/${ctx.pid}/runs`, { method: "POST", body: JSON.stringify(spec()) });
      const run = r.run.run;
      st.run_id = r.run.modules.length ? run.run_id : null;
      const keep = placing ? { t: placing.t, i: placing.i } : st.sel?.type === "mod" ? find(st.sel.uid) : null;
      for (const t of TIERS) st.rows[t] = (run.rows[t] || []).map((x) => ({ uid: uid(), id: x.id, s_mm: x.s_mm, fill: x.fill }));
      st.pending = null; st.moves = {}; st.kitchen = {}; st.dirty = false; st.savedAny = true;
      if (placing) { // 놓기도 되돌릴 수 있게: 놓기 전 모습을 쌓는다
        hist.past.push(before); if (hist.past.length > HIST_MAX) hist.past.shift(); hist.future.length = 0;
      }
      // 저장 뒤 장 번호가 생긴다: 쌓아 둔 모습의 같은 자리 장에도 그 번호를 붙여 되돌릴 때 새로 만들지 않게
      hist.saved = core(JSON.parse(snap())); histSync();
      if (keep && st.rows[keep.t][keep.i]) st.sel = { type: "mod", uid: st.rows[keep.t][keep.i].uid };
      else if (st.sel?.type === "mod") st.sel = null;
      ctx.saved(r);
      if (msg) ctx.toast(msg);
      return r;
    } catch (e) { ctx.toast(e.message, true); return null; }
    finally { st.busy = false; refresh(); render(); }
  };

  // ---------- 그리기 ----------
  const li = (i) => `<li class="lv-${i.level}" data-goto="${esc(i.id || "")}"><b aria-hidden="true">${LEVEL_MARK[i.level]}</b><span>${esc(i.label)}${i.sub ? `<small>${esc(i.sub)}</small>` : ""}</span></li>`;
  // 막는 문제는 바로, 마감판·틈막이 같은 안내는 접어 둔다. 같은 까닭(창문을 가려요 등)은 한 줄로 묶는다
  const BLOCK_KO = { blocks_window: "창문을 가려요", blocks_door: "문을 막아요" };
  const grouped = (hard) => {
    const out = [], seen = {};
    for (const i of hard) {
      let what = BLOCK_KO[i.code] || (i.code?.startsWith("blocks_") ? "열린 통로를 막아요" : null), nm;
      if (what) nm = i.label.endsWith(what) ? i.label.slice(0, -what.length).replace(/[이가]\s*$/, "").trim() : i.label;
      else { out.push(i); continue; }
      const key = `${i.code}|${what}`;
      const g = seen[key] || (seen[key] = out[out.push({ ...i, what, names: [] }) - 1]);
      g.names.push(nm);
    }
    return out.map((g) => (g.names?.length > 1 ? { ...g, label: `장 ${g.names.length}개가 ${g.what}`, sub: g.names.join(" · ") } : g));
  };
  const issueHtml = (list, notes = []) => {
    const hard = grouped(list.filter((i) => i.level !== "info" && i.code !== "ceiling_unknown")),
      soft = [...list.filter((i) => i.level === "info"), ...notes.map((n) => ({ level: "info", label: n }))];
    const top = hard.slice(0, 2), more = hard.slice(2);
    if (!hard.length && !soft.length) return st.rep.modules.length ? `<p class="re-ok">겹치거나 막는 곳이 없어요</p>` : "";
    return `${top.length ? `<ul class="re-issues">${top.map(li).join("")}</ul>` : ""}
      ${more.length || soft.length ? `<details class="re-more"><summary>${more.length ? `문제 ${more.length}개 더` : ""}${more.length && soft.length ? " · " : ""}${soft.length ? `안내 ${soft.length}개` : ""}</summary><ul class="re-issues">${[...more, ...soft].map(li).join("")}</ul></details>` : ""}`;
  };
  const usageText = (rep) => {
    const u = rep.usage, L = rep.wall.length_mm;
    if (!rep.modules.length) return `벽 ${n0(L)} mm · 아직 놓은 장이 없어요`;
    const one = (t) => `${TIER_KO[t]} ${n0(u[t].used_mm)} mm 사용`;
    return `벽 ${n0(L)} mm 중 ${one("base")}${u.wall.used_mm ? ` · ${one("wall")}` : ""}`;
  };
  const sourceText = (rep) => (rep.simulation && rep.modules.length ? `<p class="re-src">스캔 길이와 기본 크기로 본 배치예요. 만들기 전에 현장 실측이 필요해요</p>` : "");
  const NEED_KO = { required: "필수", conditional: "조건부 필수" };
  // 상단 고정: 아직 배치하지 않은 필수 구성 (설계 범위에 따라)
  // 미리보기 중인 장은 아직 놓은 것이 아니다: 서버는 미리보기 장면으로 세니, 그 장 하나뿐이면 '아직 없음'으로 되돌린다
  const required = (rep) => {
    const q = st.pending && find(st.pending);
    const pre = q?.m.preset;
    if (!pre) return rep.required;
    const items = rep.required.items.map((i) => (i.preset === pre && i.count === 1 && i.state !== "kept" ? { ...i, state: "missing", pending: true } : i));
    return { ...rep.required, items, missing: items.filter((i) => i.state === "missing" && i.need !== "optional") };
  };
  const reqHtml = (rep) => {
    const req = required(rep), k = rep.kitchen;
    const scope = st.kitchen.scope || k.scope;
    const keep = st.kitchen.keep_sink ?? k.keep_sink;
    // 범위는 패널 처음(배치안 흐름)에서 정한다. 여기서는 보여 주기만 (예전 '기존 주방 수정'·'냉장고장만'으로 저장된 집도 그대로 읽는다)
    const seg = `<span class="re-scope-t">${esc(k.scope_ko || "")}</span>`;
    const sinkKeep = scope === "edit" && (req.missing.some((i) => i.id === "sink") || keep)
      ? `<label class="re-keep"><input type="checkbox" id="reKeepSink" ${keep ? "checked" : ""}> 다른 벽이나 아일랜드의 기존 싱크대를 그대로 써요</label>` : "";
    const chips = req.missing.map((i) => `<span class="re-need"><i class="re-badge ${i.need}">${NEED_KO[i.need]}</i><b>${esc(i.label)}</b>${i.why ? `<small>${esc(i.why)}</small>` : ""}${i.pending ? `<small class="re-pending">미리보는 중</small>` : `<button class="re-add-s" data-need="${esc(i.preset)}">+ 추가</button>`}</span>`).join("");
    return `<div class="re-req" role="region" aria-label="아직 배치하지 않은 필수 구성">
      <div class="re-req-l"><span class="re-req-t">${req.missing.length ? "아직 배치하지 않은 필수 구성" : "빠진 필수 구성이 없어요"}</span>${chips}${sinkKeep}</div>${seg}</div>`;
  };
  const ceilHtml = (rep) => {
    const c = rep.kitchen.ceiling;
    // 천장까지 마감할 장이 있을 때만 묻는다 (싱크대만 있는 벽에서는 안 띄운다)
    // 스캔 높이로 먼저 마감한 경우(confirmed false)에도 확인 전 값이라고 보여 주고 바꿀 수 있게 한다
    const scanOnly = c.ok && c.confirmed === false && rep.modules.some((m) => m.fill_state === "on");
    if (!st.ceilEdit && !scanOnly && (c.ok || !rep.modules.some((m) => m.fill_state === "need_ceiling"))) return "";
    const say = scanOnly ? "스캔한 천장 높이로 천장까지 마감했어요. 보·단차가 있으면 바꿔 주세요"
      : c.ok ? "천장 높이를 바꿔요" : "천장까지 마감하려면 천장 높이를 넣어 주세요";
    return `<div class="re-ceil" role="group" aria-label="천장 높이">
      <span>${say}${c.suggest_mm ? ` <small>${c.src === "입력" ? "스캔" : esc(c.src || "스캔")} ${n0(c.suggest_mm)} mm</small>` : ""}</span>
      ${c.suggest_mm && (!c.ok || scanOnly) ? `<button class="ghost small" id="reCeilOk">${n0(c.suggest_mm)} mm가 맞아요</button>` : ""}
      <label class="cab-num"><span>직접 입력</span><input type="number" inputmode="numeric" min="1800" max="4000" step="10" id="reCeilIn" placeholder="${c.mm ? n0(c.mm).replace(/,/g, "") : "2400"}"><i>mm</i></label>
      ${st.ceilEdit ? `<button class="ghost small" id="reCeilClose">닫기</button>` : ""}</div>`;
  };
  const resultHtml = (rep) => {
    const frs = (rep.fridges || []).map((f) => `<li class="v-${f.check.verdict}" data-gofr="${esc(f.id)}"><span>${esc(f.label)} 자리<small>${esc(f.check.summary)}</small></span><b>${VERDICT_KO[f.check.verdict] || f.check.verdict_ko}</b></li>`);
    const fit = [...rep.fit.map((f) => `<li class="v-${f.verdict}"><span>${esc(f.label)}<small>${esc(f.summary)}</small></span><b>${VERDICT_KO[f.verdict] || f.verdict_ko}</b></li>`), ...frs].join("")
      || `<li class="v-none"><span>가전을 넣는 장이 없어요</span></li>`;
    const doors = st.doors?.length ? st.doors.map((d) => `<li class="${d.clear ? "v-fit" : "v-no_fit"}"><span>${esc(d.label)}<small>${d.clear ? "끝까지 열어도 걸리는 것이 없어요" : esc(d.hits.map((h) => `${h.label} (${h.fromDeg}°부터)`).join(", "))}</small></span><b>${d.clear ? "열려요" : "걸려요"}</b></li>`).join("")
      : `<li class="v-none"><span>열어 볼 가전 문이 없어요</span></li>`;
    const util = rep.utilities.length ? rep.utilities.map((u) => `<li class="s-${u.status}"><span>${esc(u.label)}<small>${esc(u.detail)}</small></span><b>${STATUS_KO[u.status] || u.status}</b></li>`).join("")
      : `<li class="v-none"><span>전기·물을 쓰는 장이 없어요</span></li>`;
    const parts = required(rep).items.filter((i) => i.need !== "optional" || i.state !== "missing").map((i) => `<li class="st-${i.state}"><span>${esc(i.label)}<small>${NEED_KO[i.need] || "선택"}</small></span><b>${nextState(i.state)}</b></li>`).join("");
    return `<div class="re-results">
      <section><h4>구성</h4><ul>${parts || `<li class="v-none"><span>이 범위에서 꼭 넣을 장이 없어요</span></li>`}</ul></section>
      <section><h4>들어가요?</h4><ul>${fit}</ul></section>
      <section><h4>문·서랍이 열려요?</h4><ul>${doors}</ul></section>
      <section><h4>전기·급배수·방열</h4><ul>${util}</ul></section></div>`;
  };
  const palette = () => {
    const room = st.palRoom;
    const groups = {};
    for (const p of P.presets) if (p.room === room) (groups[p.group] ||= []).push(p);
    return `<div class="re-pal" id="rePal">
      <div class="re-palhead"><div class="seg2 re-palroom" role="group" aria-label="가구 종류">${Object.entries(ROOM_KO).map(([k, v]) => `<button data-palroom="${k}" class="${room === k ? "on" : ""}" aria-pressed="${room === k}">${v}</button>`).join("")}</div>
        <button class="ghost small" id="rePalClose">닫기</button></div>
      ${Object.entries(groups).map(([g, list]) => `<div class="re-pgrp"><span>${esc(g)}</span><div>${list.map((p) => `<button class="re-chip" data-add="${esc(p.id)}" title="${esc(p.label)}${P.sources[p.source]?.label ? ` · ${esc(P.sources[p.source].label)}` : ""}">${esc(p.label)}</button>`).join("")}</div></div>`).join("")}
    </div>`;
  };
  const pendHtml = () => {
    const q = st.pending && find(st.pending);
    if (!q) return "";
    return `<div class="re-pend" role="group" aria-label="놓을 자리 미리보기">
      <span><b>${esc(labelOf(q.m))}</b> 놓을 자리를 미리 보고 있어요</span>
      ${posHtml(q.m.s_mm, "rePos")}
      <button class="primary small" id="rePlace" ${st.busy || q.m.s_mm == null || saveErrors().length ? "disabled" : ""}>${st.checking ? "치수 확인 중…" : "이 장 적용"}</button>
      <button class="ghost small" id="rePendCancel">취소</button>
      ${saveErrors().length ? `<p class="re-validation" role="status">${esc(saveErrors()[0])}</p>` : ""}</div>`;
  };
  const posHtml = (s, id) => `<span class="re-pos"><button class="icon-btn sm" data-nudge="-50" title="왼쪽으로 50 mm" aria-label="왼쪽으로 50 mm">‹</button>
    <label class="cab-num"><span>왼쪽 벽에서</span><input type="number" inputmode="numeric" step="10" id="${id}" value="${s == null ? "" : Math.round(s)}"><i>mm</i></label>
    <button class="icon-btn sm" data-nudge="50" title="오른쪽으로 50 mm" aria-label="오른쪽으로 50 mm">›</button></span>`;
  const fridgeHtml = () => {
    const f = st.sel?.type === "fridge" && fridgeOf(st.sel.id);
    if (!f) return "";
    const s = st.moves[f.id] ?? f.s0;
    const above = st.rep.modules.some((m) => m.y0 >= f.h - 50 && Math.min(m.s1, f.s1) - Math.max(m.s0, f.s0) > 100);
    const items = (f.check.items || []).map((i) => `<li class="v-${i.verdict}"><span>${esc(i.label)}<small>${esc(i.note || "")}${i.action ? ` · ${esc(i.action)}` : ""}</small></span><b>${i.have_mm != null ? `${n0(i.have_mm)} mm · ` : ""}${VERDICT_KO[i.verdict] || i.verdict_ko}</b></li>`).join("");
    return `<div class="re-props"><div class="re-ph"><div><span class="cab-kicker">${f.in_cab ? "냉장고장 안 냉장고" : "벽에 둔 냉장고"}</span><h3>${esc(f.label)}</h3>
      <small>냉장고만 옮겨요. 장과 위 수납장은 그대로 두고 여유·문 결과만 다시 봐요</small></div></div>
      <div class="re-row"><span>위치</span>${posHtml(s, "reFrPos")}</div>
      <div class="re-results"><ul>${items}</ul></div>
      ${f.in_cab ? "" : above ? `<p class="hint-sm">위에 수납장이 있어요</p>` : `<button class="ghost small" id="reOverAdd">냉장고 위 수납장 추가</button>`}
      ${f.check.rule_id ? "" : `<p class="hint-sm">이 모델은 LG 공식 설치 여유를 확인하지 못했어요. 숫자는 보여 주지만 판정은 확인 필요예요</p>`}</div>`;
  };
  const targetHtml = (rep) => {
    const fs = rep.fridges || [];
    if (!fs.length) return "";
    const f = fridgeOf(st.targetId);
    const over = f && rep.modules.some((m) => m.y0 >= f.h - 50 && Math.min(m.s1, f.s1) - Math.max(m.s0, f.s0) > 100);
    return `<section class="re-target" aria-label="장을 맞출 기준 냉장고"><label for="reTarget"><b>어느 냉장고에 맞출까요?</b></label>
      <select id="reTarget"><option value="">기준 냉장고 선택 (${fs.length}대)</option>${fs.map((x, i) => `<option value="${esc(x.id)}"${x.id === st.targetId ? " selected" : ""}>${i + 1}. ${esc(x.label)} · 왼쪽 ${n0(x.s0)} mm</option>`).join("")}</select>
      ${f ? `<p>${esc(f.label)} · 제품 폭 ${n0(f.s1 - f.s0)} × 높이 ${n0(f.h)} mm</p><div class="re-target-acts">
      ${!f.in_cab && P.presets.some((p) => p.kind === "fridge") ? `<button class="primary small" id="reTargetCab"${st.pending || st.busy || st.checking ? " disabled" : ""}>이 냉장고에 맞는 장</button>` : ""}
      ${!f.in_cab && !over && byId.over_fridge ? `<button class="ghost small" id="reTargetOver"${st.pending || st.busy || st.checking ? " disabled" : ""}>위 수납장만 추가</button>` : ""}
      <button class="ghost small" id="reTargetInspect"${st.pending ? " disabled" : ""}>냉장고 위치·여유</button></div>
      <small>제품 치수와 설치 여유를 따로 확인해요. 공식 자료가 없는 항목은 확인 필요로 남아요.</small>` : `<p>같은 모델도 놓인 위치별로 골라요. 제품을 선택하면 만들 장을 고를 수 있어요.</p>`}</section>`;
  };
  const propsHtml = () => {
    const q = st.sel?.type === "mod" && find(st.sel.uid);
    if (!q) return "";
    const { m } = q, c = cfgOf(m), pr = byId[m.preset || c?.preset] || null;
    if (!c) return `<div class="re-props"><p>불러오는 중…</p></div>`;
    const k = ctx.kinds[c.kind] || {};
    const label = pr?.label || k.label || c.kind;
    const opts = pr?.options || {};
    const mod = st.rep?.modules.find((x) => x.id === m._pid);
    const chips = (name, list, cur, unit = "") => list?.length ? `<div class="re-chips" role="group" aria-label="${name}">${list.map((v) => `<button data-${name}="${v}" class="${Math.round(cur) === v ? "on" : ""}">${n0(v)}${unit}</button>`).join("")}</div>` : "";
    const sw = (part) => `<div class="cab-sws" role="radiogroup" aria-label="${part === "front" ? "도어 색" : "몸통 색"}">${(ctx.finishes.panel || []).map((f) => `<button class="cab-sw k-${esc(f.kind)}${c.finish?.[part] === f.id ? " on" : ""}" data-sw="${part}" data-fin="${esc(f.id)}" title="${esc(f.label)}" aria-label="${esc(f.label)}" style="--sw:${esc(f.hex)}"><i></i></button>`).join("")}</div>`;
    const styles = k.styles?.length ? `<label class="re-sel"><span>문짝</span><select id="reStyle">${k.styles.map((s) => `<option value="${s}" ${c.parts.style === s ? "selected" : ""}>${STYLE_KO[s]}</option>`).join("")}</select></label>` : "";
    const hinge = "hinge" in c.parts && (c.parts.style || "door") === "door" && (c.parts.doors || 1) === 1 ? `<label class="re-sel"><span>여는 쪽</span><select id="reHinge"><option value="r" ${c.parts.hinge === "r" ? "selected" : ""}>오른쪽 경첩</option><option value="l" ${c.parts.hinge === "l" ? "selected" : ""}>왼쪽 경첩</option></select></label>` : "";
    const glass = c.glass ? `<label class="re-sel"><span>유리</span><select id="reGlass">${(ctx.finishes.glass || []).map((g) => `<option value="${esc(g.id)}" ${c.glass === g.id ? "selected" : ""}>${esc(g.label)}</option>`).join("")}</select></label>` : "";
    const hung = q.t === "wall" || "base_mm" in c;
    const app = k.host?.length ? appPicker(m, c, k) + bayHtml(m, c) : "";
    const num = (id, v, lab) => `<label class="cab-num"><span>${lab}</span><input type="number" inputmode="numeric" min="0" step="10" id="${id}" value="${v ?? ""}"><i>mm</i></label>`;
    const fillable = mod && mod.fill_state !== "none";
    const fillNote = { on: `장 위 ${n0(mod?.top_fill_mm || 0)} mm는 마감판이에요 (수납 아님)`, need_ceiling: "천장 높이를 확인하면 마감판을 그려요",
      blocked_opening: "위에 창·문이 있어 마감판을 두지 않았어요", above_ceiling: "장이 천장보다 높아요", off: "장 위를 비워 둬요" }[mod?.fill_state] || "";
    const isNew = st.pending === m.uid;
    return `<div class="re-props">
      <div class="re-ph"><div><span class="cab-kicker">${esc(TIER_KO[q.t])}${isNew ? " · 미리보기" : ""}</span><h3>${esc(label)}</h3>
        <small>${pr ? esc(P.sources[pr.source]?.label || "") : "직접 만든 장"}</small></div>
        ${isNew ? "" : `<div class="re-acts" role="group" aria-label="장 다루기"><button class="ghost small" data-act="snapl">왼쪽에 붙이기</button><button class="ghost small" data-act="snapr">오른쪽에 붙이기</button><button class="ghost small" data-act="front">옆 장과 앞면 맞추기</button><button class="ghost small danger" data-act="del">삭제</button></div>`}</div>
      ${isNew ? "" : `<div class="re-row"><span>위치</span>${posHtml(m.s_mm, "rePosSel")}</div>`}
      ${app}
      <div class="re-row"><span>폭</span>${chips("w", opts.w, c.outer_mm.w)}${num("reW", c.outer_mm.w, "직접")}</div>
      <div class="re-grid">${num("reH", c.outer_mm.h, "높이")}${num("reD", c.outer_mm.d, "깊이")}${hung ? num("reBase", c.base_mm, "바닥에서 밑면") : ""}</div>
      ${fillable ? `<label class="re-tog"><input type="checkbox" id="reFill" ${m.fill !== false ? "checked" : ""}> 천장까지 마감 <small>${esc(fillNote)}</small></label>` : ""}
      <div class="re-grid">${styles}${hinge}${glass}</div>
      <div class="re-fin"><span>도어</span>${sw("front")}</div>
      <div class="re-fin"><span>몸통</span>${sw("body")}</div>
      <button class="ghost small" id="reFinAll">이 색을 이 벽 장 전체에</button>
    </div>`;
  };
  // 가전 기준 맞춤장: 새 장 설계 / 기존 장에 맞추기 + 검토 카드 (규칙이 있는 모델만)
  const bayHtml = (m, c) => {
    const mod = st.rep?.modules.find((q) => q.id === m._pid);
    if (!mod?.app) return "";
    const ex = c.mode === "existing", ms = c.measured_mm || {};
    const inp = (a, lab) => `<label class="cab-num"><span>${lab}</span><input type="number" inputmode="numeric" min="0" step="1" data-bm="${a}" value="${ms[a] ?? ""}" placeholder="?"><i>mm</i></label>`;
    const role = { proposal: "공식 조건으로 잡은 제안 치수예요 (배치 검토용)", start: "공식 설치 기준을 확인하지 않은 모델이라 시작값일 뿐이에요. 제작 치수로 쓰지 마세요",
      measured: "줄자로 잰 기존 장 값을 그대로 써요. 가전을 바꿔도 바꾸지 않아요", user: "직접 넣은 치수예요" }[mod.dims_role] || "";
    return `<div class="re-bay">
      <div class="seg2 cab-mode" role="group" aria-label="장 만드는 방법"><button data-bmode="new" class="${ex ? "" : "on"}" aria-pressed="${!ex}">새 장 설계</button><button data-bmode="existing" class="${ex ? "on" : ""}" aria-pressed="${ex}">기존 장에 맞추기</button></div>
      ${role ? `<p class="hint-sm">${esc(role)}</p>` : ""}
      ${ex ? `<p class="cab-sub">기존 장 안쪽 실측 <span class="muted">비워 두면 판정 불가 (0으로 채우지 않아요)</span></p><div class="re-grid">${inp("w", "안쪽 폭")}${inp("h", "안쪽 높이")}${inp("d", "안쪽 깊이")}</div>` : ""}
      ${mod.bay ? bayCardHtml(mod.bay, c.kind, { align: true }) : ""}
      <button class="ghost small" data-selfr="${esc(mod.app.id)}">안의 냉장고만 옮기기</button></div>`;
  };
  const appPicker = (m, c, k) => {
    const placed = ctx.placed().filter((x) => !x.cab && !String(x.sku).startsWith("decor:") && k.host.includes(ctx.category(x.sku)));
    const cand = ctx.candidates(c.kind);
    const curId = m.app?.id, curSku = m.app?.sku;
    const inCab = st.rep?.modules.find((q) => q.id === m._pid)?.app;
    const label = inCab ? ctx.nameOf(inCab.sku) : null;
    return `<div class="re-app"><span>넣을 가전</span>
      ${label ? `<b>${esc(label)}</b><small>${inCab.cab_made === false ? "이미 놓은 가전을 연결했어요" : "이 장과 같이 놓아요"}</small>` : `<small>가전을 고르지 않으면 빈 공간 치수로만 보고, 설치 기준은 확인 필요로 나와요</small>`}
      <select id="reApp" aria-label="넣을 가전 고르기"><option value="">${label ? "다른 가전으로 바꾸기" : "가전 고르기"}</option>
        ${placed.length ? `<optgroup label="이미 놓은 가전 연결">${placed.map((x) => `<option value="id:${esc(x.placement_id)}" ${curId === x.placement_id ? "selected" : ""}>${esc(ctx.nameOf(x.sku))}</option>`).join("")}</optgroup>` : ""}
        <optgroup label="LG 공식 설치 기준 있음">${cand.filter((q) => q.rule).map((q) => `<option value="sku:${esc(q.sku)}" ${curSku === q.sku ? "selected" : ""}>${esc(q.name)} · ${esc(q.sku)}</option>`).join("")}</optgroup>
        <optgroup label="공식 기준 없음 · 판정 불가">${cand.filter((q) => !q.rule).map((q) => `<option value="sku:${esc(q.sku)}" ${curSku === q.sku ? "selected" : ""}>${esc(q.name)} · ${esc(q.sku)}</option>`).join("")}</optgroup>
        ${label ? `<option value="none">가전 빼기</option>` : ""}</select></div>`;
  };
  // 벽은 3D에서 누른다 (커서를 올린 벽이 옅게 물든다). 벽을 눌러도 장은 생기지 않는다
  const wallStep = () => `<div class="re-step"><h3>어느 벽을 직접 고칠까요?</h3><p>3D에서 벽을 누르면 그 벽을 편집해요. 장은 생기지 않고, 이미 놓은 장과 냉장고는 그대로 불러와요.</p>
    <p class="pfl-manual"><button class="link" id="reToPlans">가전을 골라 배치안부터 볼래요</button></p></div>`;
  // ---------- 범위 → 벽 → 가전 → 배치안 (planflow.js) ----------
  const flowH = {
    nameOf: (s) => ctx.nameOf(s), wallNo: (w) => ctx.room.walls.findIndex((q) => q.wall_id === w) + 1,
    allWalls: () => ctx.room.walls.map((w) => w.wall_id),
    products: (cat) => ctx.planProducts?.([cat]) || [], product: (s) => (ctx.planProducts?.(["refrigerator", "kimchi_refrigerator", "freezer", "dishwasher", "cooktop"]) || []).find((p) => p.sku === s),
    placed: () => ctx.placed().filter((p) => !p.cab && ["refrigerator", "kimchi_refrigerator", "freezer"].includes(ctx.category(p.sku))).map((p) => {
      const xz = p.center_xz;
      const near = Array.isArray(xz) && nearWalls(ctx.room, xz)[0];
      return near ? { id: p.placement_id, sku: p.sku, name: ctx.nameOf(p.sku), wall_id: near.w.wall_id, wallNo: ctx.room.walls.indexOf(near.w) + 1, s: near.ax.sOf(xz) } : null;
    }).filter(Boolean),
  };
  const flowOff = () => { if (st.flow?.previewId) { st.flow.previewId = null; ctx.restore(); } };
  const flowRun = async () => {
    const fs = st.flow;
    if (!fs?.skus.length || !fs.scope || !fs.wall_id || fs.busy) return;
    flowOff();
    const seq = fs.requestSeq = (fs.requestSeq || 0) + 1;
    fs.busy = true; fs.error = null; render();
    const req = planRequest(fs);
    try {
      const r = await requestPlans(ctx.api, ctx.pid, req, { product: sku => ({ ...flowH.product(sku), category: ctx.category(sku) }) });
      if (st.flow !== fs || fs.requestSeq !== seq || !samePlanRequest(fs, req)) return;
      fs.plans = r;
      console.info("[배치안]", req, `전체 ${r.candidates.length}개 · 일부 ${r.partial.length}개 · 시도 ${r.tried}개`, r.excluded); // 개발 로그: 막힌 까닭
    } catch (e) {
      if (st.flow === fs && fs.requestSeq === seq) fs.error = [401, 403].includes(e.status)
        ? "집 정보를 볼 수 있는 로그인·공유 권한을 확인해 주세요" : `선택 조건을 확인해 주세요: ${e.message || e}`;
    }
    finally { if (fs.requestSeq === seq) fs.busy = false; render(); }
  };
  const flowPreview = async (id) => {
    const fs = st.flow, c = findPlan(fs, id);
    if (!c || fs.busy || c.can_preview === false) return;
    if (fs.previewId === id) return;
    const seq = fs.requestSeq, req = planRequest(fs);
    try {
      const r = await ctx.api(`/api/projects/${ctx.pid}/assembly/candidates/preview`, { method: "POST", body: JSON.stringify({ spec: c.spec, apps: c.apps }) });
      if (st.flow !== fs || fs.requestSeq !== seq || !samePlanRequest(fs, req)) return;
      if (!r.ok) { ctx.toast((r.issues || [])[0]?.label || "이 배치안은 지금 미리 볼 수 없어요", true); return; }
      fs.previewId = id; ctx.preview(r.scene_state); render();
    } catch (e) { ctx.toast(e.message, true); }
  };
  const flowApply = async (id) => {
    const fs = st.flow, c = findPlan(fs, id);
    if (!c || c.can_apply === false || fs.busy || fs.previewId !== id) return;
    st.busy = true;
    try {
      const r = await ctx.api(`/api/projects/${ctx.pid}/assembly/candidates/apply`, { method: "POST", body: JSON.stringify({ spec: c.spec, apps: c.apps }) });
      ctx.saved(r); st.savedAny = true;
      fs.previewId = null; fs.plans = null;
      st.flowKeep = fs; st.flow = null; ctx.markWall?.(null);
      ctx.toast(`${c.layout_ko} 배치안을 적용했어요. 이제 장·가전을 하나씩 고칠 수 있어요`);
      await loadWall(fs.wall_id);
    } catch (e) { ctx.toast(e.message, true); }
    finally { st.busy = false; render(); }
  };
  const flowWire = () => {
    const fs = st.flow;
    mount.querySelectorAll("[data-pf-existing]").forEach((b) => b.addEventListener("click", async () => {
      const p = flowH.placed().find((x) => x.id === b.dataset.pfExisting);
      if (!p || fs.busy) return;
      flowOff(); st.flowKeep = fs; st.flow = null; ctx.markWall?.(null);
      await loadWall(p.wall_id, p.id);
    }));
    mount.querySelectorAll("[data-pf-scope]").forEach((b) => b.addEventListener("click", () => { flowOff(); if (setScope(fs, b.dataset.pfScope)) render(); }));
    mount.querySelectorAll("[data-pf-cat]").forEach((b) => b.addEventListener("click", () => { fs.cat = b.dataset.pfCat; render(); }));
    mount.querySelector("#pfQ")?.addEventListener("input", (e) => {
      fs.q = e.target.value;
      const pos = e.target.selectionStart;
      render();
      const el = mount.querySelector("#pfQ"); el?.focus(); el?.setSelectionRange(pos, pos);
    });
    mount.querySelectorAll("[data-pf-add]").forEach((b) => b.addEventListener("click", () => { flowOff(); if (addSku(fs, b.dataset.pfAdd)) render(); }));
    mount.querySelectorAll("[data-pf-drop]").forEach((b) => b.addEventListener("click", () => { flowOff(); if (dropSku(fs, b.dataset.pfDrop)) render(); }));
    mount.querySelector("[data-pf-run]")?.addEventListener("click", flowRun);
    // 주방 전체: 쓸 벽·벽 앞 가구를 바꾸면 바로 다시 계산한다 (치우기는 적용할 때 숨기기로 저장)
    mount.querySelectorAll("[data-pf-wall-toggle]").forEach((b) => b.addEventListener("click", () => { flowOff(); if (toggleWall(fs, b.dataset.pfWallToggle)) flowRun(); }));
    mount.querySelectorAll("[data-pf-clear]").forEach((b) => b.addEventListener("click", () => { flowOff(); if (toggleClear(fs, b.dataset.pfClear)) flowRun(); }));
    mount.querySelectorAll("[data-pf-card]").forEach((el) => {
      el.addEventListener("click", (e) => { if (e.target.closest("button, summary, a")) return; flowPreview(el.dataset.pfCard); });
      el.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && e.target === el) { e.preventDefault(); flowPreview(el.dataset.pfCard); } });
    });
    mount.querySelectorAll("[data-pf-apply]").forEach((b) => b.addEventListener("click", () => flowApply(b.dataset.pfApply)));
    mount.querySelector("[data-pf-off]")?.addEventListener("click", () => { flowOff(); render(); });
    mount.querySelector("[data-pf-manual]")?.addEventListener("click", () => { flowOff(); st.flowKeep = fs; st.flow = null; ctx.markWall?.(null); render(); });
  };
  const leaveHtml = () => (st.leaving ? `<div class="re-leave" role="alertdialog" aria-label="저장하지 않은 변경"><span>저장하지 않은 변경이 있어요</span>
    <button class="primary small" id="reLeaveSave">저장하고 닫기</button><button class="ghost small" id="reLeaveDrop">저장하지 않고 닫기</button><button class="ghost small" id="reLeaveBack">계속 고치기</button></div>` : "");

  // ---------- 이 벽 자동 채우기 (빌트인 설계안, docs/builtin-layout/PLAN.md) ----------
  // 미리보기(저장 안 함) → 적용하면 그 벽 세트를 설계안대로 바꾼다. 가전은 고른 게 없으면 카탈로그 후보(추천 표시)
  const asmRun = () => (ctx.assembly?.()?.runs || []).find((r) => r.run_id === st.run_id && r.wall_id === st.wall_id) || null;
  const autoPreview = async (body) => {
    if (st.busy) return;
    if (st.dirty) { ctx.toast("저장하지 않은 변경이 있어요. 저장하거나 되돌린 뒤 자동 채우기를 해 주세요", true); return; }
    st.busy = true; render();
    try {
      const r = await ctx.api(`/api/projects/${ctx.pid}/assembly/autofill/preview`, { method: "POST", body: JSON.stringify({ wall_id: st.wall_id, ...body }) });
      if (!r.ok) { ctx.toast((r.plan.issues[0] || {}).label || "이 벽은 자동으로 채울 수 없어요", true); return; }
      st.auto = { body: { ...body, tall_side: r.plan.tall_side, apps: r.apps }, res: r };
      st.swap = null; st.sel = null; st.adding = false;
      ctx.preview(r.scene_state);
    } catch (e) { ctx.toast(e.message, true); }
    finally { st.busy = false; render(); }
  };
  const afterSave = async (r, msg) => {
    st.auto = null; st.swap = null; st.savedAny = true;
    ctx.saved(r);
    ctx.toast(msg);
    st.busy = false;
    await loadWall(st.wall_id);
  };
  const autoApply = async () => {
    if (!st.auto || st.busy) return;
    st.busy = true; render();
    try {
      const r = await ctx.api(`/api/projects/${ctx.pid}/assembly/autofill`, { method: "POST", body: JSON.stringify({ wall_id: st.wall_id, ...st.auto.body }) });
      await afterSave(r, "이 벽을 빌트인 조합으로 채웠어요");
    } catch (e) { ctx.toast(e.message, true); }
    finally { st.busy = false; render(); }
  };
  const autoCancel = () => { st.auto = null; st.swap = null; ctx.restore(); refresh(); render(); };
  const swapPreview = async (slot, sku) => {
    const ar = asmRun();
    if (!ar || st.busy) return;
    st.busy = true; render();
    try {
      const body = { run_id: ar.run_id, slot_id: slot, sku };
      const r = await ctx.api(`/api/projects/${ctx.pid}/assembly/swap/preview`, { method: "POST", body: JSON.stringify(body) });
      if (!r.ok) {
        ctx.toast(`${(r.plan.issues[0] || {}).label || "이 모델로는 지금 조합을 맞출 수 없어요"}${r.alternative ? " · 키큰장을 반대쪽에 두면 들어가요" : ""}. 지금 설계는 그대로 둬요`, true);
        return;
      }
      st.swap = { body, res: r };
      ctx.preview(r.scene_state);
    } catch (e) { ctx.toast(e.message, true); }
    finally { st.busy = false; render(); }
  };
  const swapApply = async () => {
    if (!st.swap || st.busy) return;
    st.busy = true; render();
    try {
      const r = await ctx.api(`/api/projects/${ctx.pid}/assembly/swap`, { method: "POST", body: JSON.stringify(st.swap.body) });
      await afterSave(r, "가전을 바꾸고 옆 장과 상판을 다시 맞췄어요");
    } catch (e) { ctx.toast(e.message, true); }
    finally { st.busy = false; render(); }
  };
  const ROLE_KO = { tall: "키큰장", storage: "수납장", prep: "손질 작업대", sink: "싱크", dishwasher: "식기세척기", cooktop: "인덕션",
    upper: "상부장", hood: "후드장", filler: "틈막이판" };
  const SLOT_KO = { fridge: "냉장고", dishwasher: "식기세척기", cooktop_base: "인덕션" };
  const autoHtml = () => {
    const a = st.auto, p = a.res.plan, f = p.finishes, apps = a.res.apps || {};
    const app = (x, what) => (x?.sku ? `<li>${esc(what)}: <b>${esc(ctx.nameOf(x.sku))}</b> ${x.recommended ? `<span class="re-badge">추천 제품 · 바꿀 수 있어요</span>` : ""}</li>` : "");
    const base = p.modules.filter((m) => m.tier === "base").sort((x, y) => x.s0 - y.s0).map((m) => `${ROLE_KO[m.role] || m.role} ${n0(m.w)}`).join(" · ");
    const cut = f.countertops.flatMap((c) => c.cutouts).filter((c) => c.state !== "ok").length;
    const joints = f.countertops.reduce((s, c) => s + c.joints.length, 0);
    return `<div class="re-auto" role="region" aria-label="자동 채우기 미리보기"><h3>자동 채우기 미리보기 <small>아직 저장 안 됨</small></h3>
      <ul class="re-auto-list">${(apps.fridges || []).map((x) => app(x, "냉장고")).join("")}${app(apps.dishwasher, "식기세척기")}${app(apps.cooktop, "인덕션")}</ul>
      <p class="re-auto-row">하부 (mm): ${esc(base)}</p>
      <p class="re-auto-row">연속 상판 ${f.countertops.length}개${joints ? ` (이음부 ${joints}곳)` : ""} · 걸레받이 ${f.plinths.length}구간 · 틈막이판 ${f.fillers.length}개 · 채움률 ${Math.round((p.fill_rate?.base || 0) * 100)}%</p>
      <p class="re-auto-row">${p.ceiling.state === "ok" ? `천장 ${n0(p.ceiling.mm)} mm까지 마감` : "천장 높이를 확인하지 않아 가설계예요 (천장 마감은 확인한 뒤에)"}${cut ? ` · 상판 타공 ${cut}곳 확인 필요` : ""}</p>
      ${p.issues.filter((i) => i.code !== "ceiling_unknown").length ? `<ul class="re-auto-issues">${p.issues.filter((i) => i.code !== "ceiling_unknown").map((i) => `<li class="lv-${esc(i.level)}">${esc(i.label)}</li>`).join("")}</ul>` : ""}
      <div class="re-acts"><button class="primary small" id="reAutoOk" ${st.busy ? "disabled" : ""}>이대로 적용</button>
        <button class="ghost small" id="reAutoFlip" ${st.busy ? "disabled" : ""}>키큰장을 ${p.tall_side === "l" ? "오른쪽" : "왼쪽"}으로</button>
        <button class="ghost small" id="reAutoCancel">취소</button></div></div>`;
  };
  const asmHtml = () => {
    const ar = asmRun();
    if (!ar) return "";
    if (st.swap) {
      const ch = (st.swap.res.changed || []).map((k) => ar.cabinets.find((c) => c.module_id === k)).filter(Boolean);
      return `<div class="re-auto" role="region" aria-label="가전 바꾸기 미리보기"><h3>가전 바꾸기 미리보기 <small>아직 저장 안 됨</small></h3>
        <p class="re-auto-row">${esc(ctx.nameOf(st.swap.body.sku))}로 바꾸면 폭이 바뀌는 장: ${ch.length ? esc(Object.entries(ch.reduce((o, c) => { const k = ROLE_KO[c.type] || c.type; o[k] = (o[k] || 0) + 1; return o; }, {})).map(([k, n]) => (n > 1 ? `${k} ${n}개` : k)).join(", ")) : "없음"}</p>
        <div class="re-acts"><button class="primary small" id="reSwapOk" ${st.busy ? "disabled" : ""}>적용</button><button class="ghost small" id="reAutoCancel">취소</button></div></div>`;
    }
    const rows = ar.slots.map((s) => {
      const cand = ctx.candidates(s.appliance) || [];
      return `<li><span>${esc(SLOT_KO[s.appliance] || s.appliance)}</span>
        <select data-swap="${esc(s.slot_id)}" aria-label="${esc(SLOT_KO[s.appliance] || "가전")} 바꾸기"><option value="">${s.sku ? esc(ctx.nameOf(s.sku)) : "모델 고르기"}</option>
        ${cand.filter((q) => q.sku !== s.sku).map((q) => `<option value="${esc(q.sku)}">${esc(q.name)} · ${esc(q.sku)}${q.rule ? "" : " (공식 기준 없음)"}</option>`).join("")}</select></li>`;
    }).join("");
    const q = st.sel?.type === "mod" && find(st.sel.uid);
    const cab = q && ar.cabinets.find((c) => c.placement_id === q.m._pid);
    const host = cab && ["fridge", "dishwasher", "cooktop_base", "oven_tall"].includes(cab.kind);
    const kinds = cab && swapKinds(P.presets, ctx.kinds, cab); // 키큰장은 키큰장끼리(팬트리 ↔ 유리장), 하부장은 하부장끼리
    const mod = !cab ? "" : cab.type === "filler" ? `<p class="hint-sm">틈막이판은 옆 장·벽에 맞춰 자동으로 정해져요</p>` : `<div class="re-asm-mod"><h4>고른 장 <small>${esc(ROLE_KO[cab.type] || cab.type)} · ${n0(cab.w)} mm${cab.locked ? " · 잠김" : ""}</small></h4>
      ${host ? `<p class="hint-sm">가전 장 폭은 가전 모델 기준으로 정해져요. 위에서 가전을 바꿔 주세요</p>` : `
      <label class="re-sel"><span>폭 (mm)</span><input type="number" id="reAsmW" value="${Math.round(cab.w)}" min="${Math.round(cab.min_w)}" max="${Math.round(cab.max_w)}" step="10" ${cab.locked ? "disabled" : ""}><button class="ghost small" id="reAsmWOk" ${cab.locked ? "disabled" : ""}>폭 바꾸기</button></label>
      <label class="re-sel"><span>종류</span><select id="reAsmKind" ${cab.locked ? "disabled" : ""}><option value="">바꿀 종류 고르기</option>${kinds.filter((p) => p.id !== cab.preset).map((p) => `<option value="${esc(p.id)}">${esc(p.label)}</option>`).join("")}</select></label>
      <div class="re-acts" role="group" aria-label="장 지우기"><span class="hint-sm">지우기:</span><button class="ghost small" data-asm-del="gap" ${cab.locked ? "disabled" : ""}>비워 두기</button><button class="ghost small" data-asm-del="expand" ${cab.locked ? "disabled" : ""}>옆 장 넓히기</button><button class="ghost small" data-asm-del="storage" ${cab.locked ? "disabled" : ""}>수납장으로</button></div>`}
      <button class="ghost small" id="reAsmLock">${cab.locked ? "잠금 풀기" : "이 장 잠그기"}</button></div>`;
    const fin = `<div class="re-asm-fin"><h4>설계안 전체 색 <small>장 하나씩 고르지 않아도 돼요</small></h4>
      <div class="cab-sws" role="radiogroup" aria-label="전체 도어 색">${(ctx.finishes.panel || []).map((f) => `<button class="cab-sw k-${esc(f.kind)}" data-asm-fin="front" data-fin="${esc(f.id)}" title="도어 ${esc(f.label)}" aria-label="도어 ${esc(f.label)}" style="--sw:${esc(f.hex)}"><i></i></button>`).join("")}</div>
      <label class="re-sel"><span>상판</span><select id="reAsmTop"><option value="">상판 재질 고르기</option>${(ctx.finishes.top || []).map((f) => `<option value="${esc(f.id)}">${esc(f.label)}</option>`).join("")}</select></label></div>`;
    return `<div class="re-asm"><h4>빌트인 조합 가전 <small>바꾸면 옆 장·상판을 다시 맞춰요</small></h4><ul>${rows}</ul>
      ${mod}${fin}
      <div class="re-acts"><button class="ghost small" id="reAsmUndo" ${st.busy ? "disabled" : ""}>설계안 되돌리기</button><button class="ghost small" id="reAsmRedo" ${st.busy ? "disabled" : ""}>다시 하기</button></div></div>`;
  };
  const asmPost = async (path, body, msg) => {
    if (st.busy) return;
    st.busy = true; render();
    try {
      const r = await ctx.api(`/api/projects/${ctx.pid}/assembly/${path}`, { method: "POST", body: JSON.stringify(body || {}) });
      if (r.ok === false) { ctx.toast((r.issues || [])[0] || "바꾸지 못했어요", true); return; }
      await afterSave(r, (r.assembly_result?.notes || [])[0] || msg);
    } catch (e) { ctx.toast(e.message, true); }
    finally { st.busy = false; render(); }
  };
  const asmMod = (action, extra = {}) => {
    const ar = asmRun(), q = st.sel?.type === "mod" && find(st.sel.uid);
    if (!ar || !q) return;
    asmPost("module", { run_id: ar.run_id, placement_id: q.m._pid, action, ...extra }, "바꿨어요");
  };

  const FOLD_IC = (open) => `<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="${open ? "m9 6 6 6-6 6" : "m15 6-6 6 6 6"}"/></svg>`;
  const render = () => {
    const rep = st.rep;
    mount.hidden = false;
    mount.classList.toggle("compact", !st.wall_id && !st.flow);
    mount.classList.toggle("folded", !!st.folded);
    const pickOn = st.flow ? !!st.flow.scope : !st.wall_id; // 배치안 흐름: 범위를 고른 뒤에만 벽을 고른다
    if (pickOn !== st.picking) { st.picking = pickOn; ctx.wallPick(pickOn); }
    const wn = st.wall_id ? ctx.room.walls.findIndex((w) => w.wall_id === st.wall_id) + 1 : 0;
    if (st.folded) { // 접은 패널: 3D를 넓게 보고, 띠를 누르면 다시 펼친다
      mount.innerHTML = `<button class="ghost re-fold" id="reUnfold" aria-expanded="false" aria-label="벽면 맞춤가구 펼치기" title="펼치기">${FOLD_IC(false)}</button>
        <span class="re-flabel">벽면 맞춤가구<small> · ${st.flow ? "배치안" : st.wall_id ? `벽 ${wn}${st.dirty ? " · 저장 안 됨" : ""}` : "벽 고르기"}</small></span>`;
      mount.onclick = () => { st.folded = false; mount.onclick = null; render(); ctx.resized?.(); };
      return;
    }
    mount.onclick = null;
    const empty = rep && !rep.modules.length && !st.pending;
    const ceil = rep ? (rep.kitchen.ceiling.mm || rep.kitchen.ceiling.suggest_mm || 2400) : 2400;
    mount.innerHTML = `<div class="re-head"><div><span class="cab-kicker">벽면 맞춤가구</span><h2>${st.flow ? "배치안 만들기" : st.wall_id ? `벽 ${wn}` : "벽 고르기"}${st.dirty ? ` <small class="re-dirty">저장 안 됨</small>` : ""}</h2></div>
        <div class="re-headbtn"><button class="ghost re-fold" id="reFold" aria-expanded="true" aria-label="패널 접기" title="패널 접기 (3D를 넓게)">${FOLD_IC(true)}</button>${st.wall_id && !st.flow ? `<button class="ghost small" id="rePlans">배치안</button><button class="ghost small" id="reWall">다른 벽</button>` : ""}
        ${st.wall_id && rep && !st.flow ? `<button class="ghost small" id="reCeilEdit">${rep.kitchen.ceiling.ok ? `천장 ${n0(rep.kitchen.ceiling.mm)} mm` : "천장 높이"}</button>` : ""}
        <button class="ghost small" id="reCancel">닫기</button>
        ${st.wall_id && !st.flow ? `<button class="primary small" id="reOk" ${!st.dirty || st.pending || st.busy || saveErrors().length ? "disabled" : ""}>변경 저장</button>` : ""}</div></div>
      ${leaveHtml()}
      ${st.note && !rep?.modules.length ? `<p class="re-note">${esc(st.note)}</p>` : ""}
      ${st.flow ? flowHtml(st.flow, flowH) : !st.wall_id ? wallStep() : `
      ${rep ? reqHtml(rep) + ceilHtml(rep) : ""}
      <div class="re-body">
        ${rep ? targetHtml(rep) : ""}
        <div class="re-main">
          ${st.auto ? autoHtml() : asmHtml()}
          <div class="re-tools">${rep ? `<p class="re-usage">${usageText(rep)}</p>` : ""}${st.auto || st.swap ? "" : `<button class="${empty ? "primary" : "ghost"} small" id="reAuto" ${st.busy ? "disabled" : ""}>이 벽 자동 채우기</button>`}<button class="${empty ? "primary" : "ghost"} small" id="reAddBtn" aria-expanded="${st.adding}">+ 가구 추가</button></div>
          ${pendHtml()}
          <div class="re-el">${rep ? elevationSvg(rep, st, st.cabs, ctx.finishes, H(), ceil) : `<p class="re-wait">불러오는 중…</p>`}
            ${empty && !st.adding && !rep.fridges?.length ? `<div class="re-empty"><p>넣을 장을 하나씩 골라요</p><button class="primary" id="reAddBig">+ 가구 추가</button></div>` : ""}</div>
        </div>
        <div class="re-side">
          ${propsHtml()}${fridgeHtml()}
          ${st.adding ? palette() : ""}
          ${rep ? issueHtml(rep.issues, rep.notes || []) + sourceText(rep) + `<details class="re-checks"><summary>설치 조건 자세히 확인</summary>${resultHtml(rep)}</details>` : ""}
        </div>
      </div>`}`;
    if (st.busy) mount.querySelectorAll("input, select, button").forEach((el) => { el.disabled = true; });
    wire();
  };
  const H = () => 2400;

  // ---------- 연결 ----------
  const wire = () => {
    const $ = (s) => mount.querySelector(s);
    const num = (el) => (el.value === "" ? null : Number(el.value));
    if (st.flow) { flowWire(); return; }
    $("#reTarget")?.addEventListener("change", (e) => {
      if (st.pending) { ctx.toast("미리보는 장을 적용하거나 취소한 뒤 기준 제품을 바꿔 주세요"); render(); return; }
      st.targetId = e.target.value || null; st.sel = st.targetId ? { type: "fridge", id: st.targetId } : null; st.adding = false; render();
    });
    $("#reTargetInspect")?.addEventListener("click", () => { st.sel = { type: "fridge", id: st.targetId }; st.adding = false; render(); });
    $("#reTargetOver")?.addEventListener("click", () => startAdd("over_fridge", { over: st.targetId }));
    $("#reTargetCab")?.addEventListener("click", () => { const p = P.presets.find((x) => x.kind === "fridge"); if (p && fridgeOf(st.targetId) && !st.pending) startAdd(p.id, { app: { id: st.targetId } }); });
    $("#reToPlans")?.addEventListener("click", () => { st.flow = st.flowKeep || newFlow(); st.flowKeep = null; if (st.flow.wall_id) ctx.markWall?.(st.flow.wall_id); render(); });
    $("#rePlans")?.addEventListener("click", async () => {
      if (st.pending) dropPending(false);
      if (st.dirty && !(await save("변경을 저장했어요"))) return;
      st.flow = st.flowKeep || newFlow(); st.flowKeep = null;
      st.wall_id = null; st.run_id = null; st.rows = { base: [], wall: [] }; st.sel = null; st.rep = null; st.adding = false;
      if (st.flow.wall_id) ctx.markWall?.(st.flow.wall_id);
      ctx.restore(); render();
    });
    $("#reAuto")?.addEventListener("click", () => autoPreview({}));
    $("#reAutoOk")?.addEventListener("click", autoApply);
    $("#reAutoFlip")?.addEventListener("click", () => { const b = st.auto.body; st.auto = null; autoPreview({ apps: b.apps, tall_side: b.tall_side === "l" ? "r" : "l" }); });
    $("#reAutoCancel")?.addEventListener("click", autoCancel);
    $("#reSwapOk")?.addEventListener("click", swapApply);
    mount.querySelectorAll("[data-swap]").forEach((s) => s.addEventListener("change", (e) => { if (e.target.value) swapPreview(s.dataset.swap, e.target.value); }));
    $("#reAsmWOk")?.addEventListener("click", () => { const v = Number($("#reAsmW").value); if (v) asmMod("resize", { w: v }); });
    $("#reAsmKind")?.addEventListener("change", (e) => { if (e.target.value) asmMod("replace", { preset: e.target.value }); });
    mount.querySelectorAll("[data-asm-del]").forEach((b) => b.addEventListener("click", () => { st.sel = null; asmMod("delete", { mode: b.dataset.asmDel }); }));
    $("#reAsmLock")?.addEventListener("click", () => { const ar = asmRun(), q = st.sel?.type === "mod" && find(st.sel.uid); const c = ar && q && ar.cabinets.find((x) => x.placement_id === q.m._pid); if (c) asmMod(c.locked ? "unlock" : "lock"); });
    mount.querySelectorAll("[data-asm-fin]").forEach((b) => b.addEventListener("click", () => asmPost("finish", { [b.dataset.asmFin]: b.dataset.fin }, "설계안 전체 색을 바꿨어요")));
    $("#reAsmTop")?.addEventListener("change", (e) => { if (e.target.value) asmPost("finish", { top: e.target.value }, "상판 재질을 바꿨어요"); });
    $("#reAsmUndo")?.addEventListener("click", () => asmPost("undo", {}, "설계안을 되돌렸어요"));
    $("#reAsmRedo")?.addEventListener("click", () => asmPost("redo", {}, "다시 했어요"));
    $("#reFold")?.addEventListener("click", (e) => { e.stopPropagation(); st.folded = true; render(); ctx.resized?.(); });
    $("#reCancel")?.addEventListener("click", () => (st.dirty || st.pending ? (st.pending && !st.dirty ? (dropPending(false), close()) : (st.leaving = true, render())) : close()));
    $("#reLeaveSave")?.addEventListener("click", async () => { if (st.pending) dropPending(false); if (await save()) close(); });
    $("#reLeaveDrop")?.addEventListener("click", () => close());
    $("#reLeaveBack")?.addEventListener("click", () => { st.leaving = false; render(); });
    $("#reOk")?.addEventListener("click", () => save("저장했어요"));
    $("#reWall")?.addEventListener("click", async () => {
      if (st.pending) dropPending(false);
      if (st.dirty && !(await save(`벽 ${ctx.room.walls.findIndex((w) => w.wall_id === st.wall_id) + 1} 변경을 저장했어요`))) return;
      st.wall_id = null; st.run_id = null; st.rows = { base: [], wall: [] }; st.sel = null; st.rep = null; st.adding = false;
      ctx.restore(); render();
    });
    $("#reCeilEdit")?.addEventListener("click", () => { st.ceilEdit = true; render(); });
    $("#reCeilClose")?.addEventListener("click", () => { st.ceilEdit = false; render(); });
    $("#reCeilOk")?.addEventListener("click", () => change(() => { st.kitchen.ceiling_mm = st.rep.kitchen.ceiling.suggest_mm; }));
    $("#reCeilIn")?.addEventListener("change", (e) => { const v = num(e.target); if (v == null || v < 1800 || v > 4000) { ctx.toast("천장 높이는 1,800~4,000 mm로 넣어 주세요", true); return; } change(() => { st.kitchen.ceiling_mm = v; st.ceilEdit = false; }); });
    $("#reKeepSink")?.addEventListener("change", (e) => change(() => { st.kitchen.keep_sink = e.target.checked; }));
    mount.querySelectorAll("[data-need]").forEach((b) => b.addEventListener("click", () => startAdd(b.dataset.need)));
    const toggleAdd = () => { st.adding = !st.adding; if (st.adding) st.sel = st.pending ? st.sel : null; render(); };
    $("#reAddBtn")?.addEventListener("click", toggleAdd);
    $("#reAddBig")?.addEventListener("click", toggleAdd);
    $("#rePalClose")?.addEventListener("click", () => { st.adding = false; render(); });
    mount.querySelectorAll("[data-palroom]").forEach((b) => b.addEventListener("click", () => { st.palRoom = b.dataset.palroom; render(); }));
    mount.querySelectorAll("[data-add]").forEach((b) => b.addEventListener("click", () => startAdd(b.dataset.add)));
    $("#rePlace")?.addEventListener("click", () => { const q = find(st.pending); save(q ? `${josa(labelOf(q.m), "을를")} 놓았어요` : ""); });
    $("#rePendCancel")?.addEventListener("click", () => dropPending());
    mount.querySelectorAll("[data-goto]").forEach((li) => li.addEventListener("click", () => {
      const q = modOf(li.dataset.goto);
      if (q) { st.sel = { type: "mod", uid: q.m.uid }; render(); } else selectFridge(li.dataset.goto);
    }));
    mount.querySelectorAll("[data-gofr]").forEach((li) => li.addEventListener("click", () => selectFridge(li.dataset.gofr)));
    mount.querySelectorAll("[data-selfr]").forEach((b) => b.addEventListener("click", () => selectFridge(b.dataset.selfr)));
    // 위치 숫자·‹ ›: 미리보기 모듈, 고른 장, 고른 냉장고
    const moveSel = (fn) => {
      if (st.sel?.type === "fridge") { const f = fridgeOf(st.sel.id); if (f) change(() => { st.moves[f.id] = Math.round(fn(st.moves[f.id] ?? f.s0)); }); return; }
      const q = st.sel?.type === "mod" && find(st.sel.uid);
      if (q) patch(q.m.uid, (m) => { m.s_mm = Math.round(fn(m.s_mm ?? 0)); });
    };
    mount.querySelectorAll("[data-nudge]").forEach((b) => b.addEventListener("click", () => moveSel((s) => s + Number(b.dataset.nudge))));
    for (const id of ["#rePos", "#rePosSel", "#reFrPos"]) $(id)?.addEventListener("change", (e) => { const v = num(e.target); if (v != null) moveSel(() => v); });
    // 정면도: 누르면 고르고, 옆으로 끌면 그 자리로 (옆 장 모서리 가까이면 붙는다). 다른 장은 움직이지 않는다
    const svg = $("#elSvg");
    if (svg) {
      const toMm = (e) => { const pt = svg.createSVGPoint(); pt.x = e.clientX; pt.y = e.clientY; return pt.matrixTransform(svg.getScreenCTM().inverse()).x; };
      const L = st.rep.wall.length_mm;
      const spans = (skip, tier) => [...st.rep.modules.filter((x) => x.id !== skip && (tier == null || x.tier === tier || x.band === "tall")).map((x) => [x.s0, x.s1]),
        ...(st.rep.fridges || []).filter((f) => f.id !== skip && !f.in_cab).map((f) => [f.s0, f.s1])];
      const drag = (g, key, pick, onDrop) => g.addEventListener("pointerdown", (e) => {
        const x0 = toMm(e);
        let moved = false;
        try { g.setPointerCapture(e.pointerId); } catch { /* 잡을 수 없는 포인터 */ }
        const mv = (ev) => { const dx = toMm(ev) - x0; if (Math.abs(dx) > 25) moved = true; g.style.transform = moved ? `translate(${dx}px,0)` : ""; g.classList.toggle("drag", moved); };
        const up = (ev) => {
          g.removeEventListener("pointermove", mv); g.removeEventListener("pointerup", up);
          if (!moved) { pick(); return; }
          onDrop(toMm(ev) - x0);
        };
        g.addEventListener("pointermove", mv); g.addEventListener("pointerup", up);
      });
      svg.querySelectorAll(".el-mod").forEach((g) => {
        const q = modOf(g.dataset.mid);
        if (!q) return;
        const sel = () => { st.sel = { type: "mod", uid: q.m.uid }; st.adding = false; render(); };
        drag(g, g.dataset.mid, sel, (dx) => {
          const mod = st.rep.modules.find((x) => x.id === g.dataset.mid);
          const w = mod.s1 - mod.s0;
          patch(q.m.uid, (m) => { m.s_mm = snapS(mod.s0 + dx, w, spans(mod.id, q.t), L); });
          st.sel = { type: "mod", uid: q.m.uid };
        });
        g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") sel(); });
      });
      svg.querySelectorAll(".el-fr").forEach((g) => {
        const f = fridgeOf(g.dataset.fid);
        if (!f) return;
        const sel = () => selectFridge(f.id);
        drag(g, f.id, sel, (dx) => { change(() => { st.moves[f.id] = f.in_cab ? Math.round(f.s0 + dx) : snapS(f.s0 + dx, f.s1 - f.s0, spans(f.id, "base"), L); st.sel = { type: "fridge", id: f.id }; }); });
        g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") sel(); });
      });
    }
    $("#reOverAdd")?.addEventListener("click", () => startAdd("over_fridge", { over: st.sel.id }));
    // 고른 장
    const q = st.sel?.type === "mod" && find(st.sel.uid);
    if (!q) return;
    const c = cfgOf(q.m);
    mount.querySelectorAll("[data-act]").forEach((b) => b.addEventListener("click", () => {
      const a = b.dataset.act, row = st.rows[q.t];
      const mod = st.rep.modules.find((x) => x.id === q.m._pid);
      if (!mod) return;
      const others = st.rep.modules.filter((x) => x.id !== mod.id && (x.tier === q.t || x.band === "tall"));
      const frs = (st.rep.fridges || []).filter((f) => !f.in_cab && q.t === "base");
      if (a === "snapl") { // 왼쪽 가장 가까운 장(또는 벽)에 붙인다. 누를 때만
        const left = Math.max(0, ...[...others, ...frs].filter((x) => x.s1 <= mod.s0 + 1).map((x) => x.s1));
        patch(q.m.uid, (m) => { m.s_mm = left; });
      }
      if (a === "snapr") {
        const right = Math.min(st.rep.wall.length_mm, ...[...others, ...frs].filter((x) => x.s0 >= mod.s1 - 1).map((x) => x.s0));
        patch(q.m.uid, (m) => { m.s_mm = right - (mod.s1 - mod.s0); });
      }
      if (a === "front") { // 바로 옆 장·냉장고 앞면에 맞춰 깊이를 바꾼다 (등은 벽에 붙어 있으니)
        const near = [...others.map((x) => ({ s0: x.s0, s1: x.s1, front: WALL_GAP + st.cabs[x.id].outer_mm.d })), ...frs.map((f) => ({ s0: f.s0, s1: f.s1, front: f.front_mm }))]
          .map((x) => ({ ...x, gap: Math.max(x.s0 - mod.s1, mod.s0 - x.s1) })).filter((x) => x.gap < 60).sort((a2, b2) => a2.gap - b2.gap)[0];
        if (!near) { ctx.toast("붙어 있는 옆 장이 없어요"); return; }
        const d = Math.round(near.front - WALL_GAP);
        if (d === c.outer_mm.d) { ctx.toast("앞면이 이미 맞아요"); return; }
        patch(q.m.uid, (m) => { m.outer_mm = { ...(m.outer_mm || {}), d }; m.dims_by = "user"; });
        ctx.toast(`깊이를 ${n0(d)} mm로 바꿔 앞면을 맞췄어요`);
      }
      if (a === "del") change(() => { row.splice(q.i, 1); st.sel = null; });
    }));
    const setOuter = (k, v) => patch(q.m.uid, (m) => { m.outer_mm = { ...(m.outer_mm || {}), [k]: v }; m.dims_by = "user"; });
    mount.querySelectorAll("[data-w]").forEach((b) => b.addEventListener("click", () => setOuter("w", Number(b.dataset.w))));
    const bindNum = (id, fn) => $(id)?.addEventListener("change", (e) => {
      const v = num(e.target), min = id === "#reBase" ? 0 : 1;
      if (!Number.isFinite(v) || v < min) { ctx.toast(min ? "치수를 0보다 큰 mm 값으로 넣어 주세요" : "높이는 0 mm 이상으로 넣어 주세요", true); render(); return; }
      fn(v);
    });
    bindNum("#reW", (v) => setOuter("w", v));
    bindNum("#reH", (v) => setOuter("h", v));
    bindNum("#reD", (v) => setOuter("d", v));
    bindNum("#reBase", (v) => patch(q.m.uid, (m) => { m.base_mm = v; }));
    $("#reFill")?.addEventListener("change", (e) => patch(q.m.uid, (m) => { m.fill = e.target.checked; }));
    $("#reStyle")?.addEventListener("change", (e) => patch(q.m.uid, (m) => { m.parts = { ...(m.parts || {}), style: e.target.value }; }));
    $("#reHinge")?.addEventListener("change", (e) => patch(q.m.uid, (m) => { m.parts = { ...(m.parts || {}), hinge: e.target.value }; }));
    $("#reGlass")?.addEventListener("change", (e) => patch(q.m.uid, (m) => { m.glass = e.target.value; }));
    mount.querySelectorAll("[data-bmode]").forEach((b) => b.addEventListener("click", () => {
      if (b.dataset.bmode === (c.mode || "new")) return;
      patch(q.m.uid, (m) => {
        m.mode = b.dataset.bmode;
        if (m.mode === "existing") { m.measured_mm = { w: null, h: null, d: null, ...(m.measured_mm || {}) }; m.outer_mm = { ...c.outer_mm }; m.dims_by = "user"; }
        else delete m.measured_mm;
      });
    }));
    mount.querySelectorAll("[data-bm]").forEach((el) => el.addEventListener("change", () => {
      const v = num(el);
      if (v != null && !(v >= 0)) { el.value = ""; return; }
      patch(q.m.uid, (m) => { m.measured_mm = { ...(m.measured_mm || {}), [el.dataset.bm]: v }; });
    }));
    $("#bayAlign")?.addEventListener("click", alignFront);
    mount.querySelectorAll("[data-sw]").forEach((b) => b.addEventListener("click", () => patch(q.m.uid, (m) => { m.finish = { ...(m.finish || {}), [b.dataset.sw]: b.dataset.fin }; })));
    $("#reFinAll")?.addEventListener("click", () => change(() => {
      const fin = { front: c.finish.front, body: c.finish.body };
      for (const t of TIERS) for (const m of st.rows[t]) m.finish = { ...(m.finish || {}), ...fin };
      ctx.toast("이 벽 장 전체에 같은 색을 입혔어요");
    }));
    $("#reApp")?.addEventListener("change", (e) => {
      const v = e.target.value;
      if (!v) return;
      patch(q.m.uid, (m) => {
        if (v === "none") m.app = null;
        else if (v.startsWith("id:")) m.app = { id: v.slice(3) };
        else m.app = { sku: v.slice(4) };
        if (m.app && !m.dims_by) delete m.outer_mm; // 공식 기준이 있는 모델이면 서버가 그 치수로 맞춘다
      });
    });
  };

  // '앞면 맞추기'(가전 장 검토 카드): 서버가 옆 장 깊이를 가전 장에 맞춘 값을 미리 받아 모듈 값으로 옮긴다 (저장 전까지 미리보기)
  const alignFront = async () => {
    remember();
    try {
      const r = await ctx.api(`/api/projects/${ctx.pid}/runs/preview`, { method: "POST", body: JSON.stringify({ ...spec(), align_front: true }) });
      for (const m of r.modules) {
        const q = all().find((x) => x.t === m.tier && x.i === m.idx);
        const cab = r.scene_state.placements.find((x) => x.placement_id === m.id)?.cab;
        const old = q && st.cabs[q.m._pid];
        if (!cab || !old || old.outer_mm.d === cab.outer_mm.d) continue;
        q.m.outer_mm = { ...(q.m.outer_mm || {}), d: cab.outer_mm.d };
        q.m.dims_by = "user";
      }
      const msg = (r.notes || []).filter((n) => /깊이/.test(n));
      ctx.toast(msg.length ? msg.join(" · ") : "앞면을 맞출 옆 장이 없어요");
      st.dirty = true; refresh();
    } catch (e) { ctx.toast(e.message, true); }
  };

  /** 벽 고르기: 그 벽만 정한다. 저장된 장·냉장고는 그대로 불러오고, 새 장은 만들지 않는다 */
  const loadWall = async (wid, targetId = null) => {
    st.wall_id = wid; st.folded = false; st.sel = null; st.pending = null; st.moves = {}; st.adding = false; st.rep = null; st.dirty = false;
    st.targetId = targetId; st.kitchen = {};
    const saved = (ctx.runs() || []).find((r) => r.wall_id === wid);
    if (targetId && !saved) st.kitchen.scope = "fridge";
    st.run_id = saved?.run_id || null;
    st.rows = { base: [], wall: [] };
    if (saved) {
      let s0 = null;
      if (TIERS.some((t) => saved.rows[t].some((r) => r.s_mm == null))) { // 예전 세트(줄+틈): 지금 자리를 그대로 절대값으로
        try { s0 = Object.fromEntries((await ctx.api(`/api/projects/${ctx.pid}/runs/${saved.run_id}`)).modules.map((m) => [m.id, m.s0])); } catch { s0 = {}; }
      }
      for (const t of TIERS) st.rows[t] = saved.rows[t].map((r) => ({ uid: uid(), id: r.id, s_mm: r.s_mm ?? s0?.[r.id] ?? 0, fill: r.fill ?? false }));
    }
    const proposal = first.length && start.proposal_positions?.length;
    if (proposal) { // 하우니의 전체 설계안: 모든 장과 서버가 계산한 자리를 함께 전달한다.
      const indices = { base: 0, wall: 0 };
      for (const { t, m } of first) {
        const idx = indices[t]++, pos = start.proposal_positions.find((p) => p.tier === t && p.idx === idx);
        if (!pos || !Number.isFinite(pos.s0)) throw new Error("설계안의 장 위치가 없어요. 비교안을 다시 만들어 주세요");
        st.rows[t].push({ ...m, uid: uid(), s_mm: pos.s0, fill: true });
      }
      first = [];
    } else if (first.length) { // 상세의 '맞춤장 만들기': 그 장을 미리보기로 (놓기 전까지 저장 안 함)
      const { t, m } = first[0];
      const pm = { uid: uid(), preset: m.preset, s_mm: null, fill: true, ...(m.app ? { app: m.app } : {}) };
      st.rows[t].push(pm);
      st.pending = pm.uid; st.sel = { type: "mod", uid: pm.uid };
      first = [];
    }
    ctx.lookWall?.(wid);
    histReset();
    if (proposal) st.dirty = true;
    refresh(); render();
  };
  const pickWall = (wid) => {
    if (!ctx.room.walls.some((w) => w.wall_id === wid) || st.busy) return;
    if (st.flow) { // 배치안 흐름: 벽만 정하고 표시한다. 장을 만들거나 옮기지 않는다
      flowOff();
      if (setWall(st.flow, wid)) { ctx.markWall?.(wid); render(); }
      return;
    }
    if (wid === st.wall_id) return;
    loadWall(wid);
  };
  let closed = false;
  const close = () => {
    if (closed) return;
    closed = true;
    clearTimeout(timer);
    st.seq++;
    ctx.wallPick(false);
    mount.hidden = true;
    mount.innerHTML = "";
    const miss = st.rep ? required(st.rep).missing : [];
    if (st.savedAny) ctx.confirmed(null, miss.length ? `저장했어요. 아직 없는 필수 구성: ${miss.map((i) => i.label).join(", ")}` : "맞춤가구를 저장했어요");
    else ctx.restore(true);
  };

  const wid0 = start.wall_id || start.run?.wall_id;
  render();
  if (wid0) loadWall(wid0);
  return {
    pickWall,
    select: (pid) => {
      const q = modOf(pid);
      if (q) { st.sel = { type: "mod", uid: q.m.uid }; st.adding = false; render(); return; }
      if (fridgeOf(pid)) selectFridge(pid);
    },
    picking: () => st.picking,
    has: (pid) => !!modOf(pid) || !!fridgeOf(pid),
    cancel: () => close(),
    redraw: () => { if (st.rep) { st.doors = ctx.doors(st.rep.scene_state) || []; render(); } },
    undo: () => travel(hist.past, hist.future, "되돌렸어요"),
    redo: () => travel(hist.future, hist.past, "다시 했어요"),
    hist: () => ({ undo: !!st.wall_id && (hist.past.length > 0 || !!st.pending), redo: !!st.wall_id && hist.future.length > 0 }),
  };
}
