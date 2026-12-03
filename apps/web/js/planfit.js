// 도면에 맞추기: 스캔한 평면(빨간 선)을 집 전체 도면 위에 겹쳐 놓는다.
// 서버가 먼저 자리를 찾아 주고, 틀리면 끌어 옮기고 돌리고(어림한 도면이면 키우고) 다시 맞춘다.
// 화면은 자리(돌리기·배율·옮기기)만 정하고, 벽 길이를 바로잡는 계산은 서버(recommender/planfit.py)가 한다.
import { api, apiUrl, guard, put, toast } from "./core.js";
import { apply, hull, matrixOf, snapDeg, startPlace, turnAbout } from "./planmath.js";

const NS = "http://www.w3.org/2000/svg";
const NUDGE_M = 0.01;   // 화살표 한 번 (Shift: 10배)

const el = (name, attrs = {}, parent) => {
  const n = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  if (parent) parent.appendChild(n);
  return n;
};

/** 같은 문장 규칙: 숫자 없이 한 문장 */
export function resultSentence(fp) {
  const a = fp?.applied;
  if (!a) return "";
  if (a.by === "plan") { // 도면 기준 구조: 집 전체 벽·문·창·바닥은 도면, 가구는 스캔
    const add = (a.added || []).length;
    const diff = (fp.diffs || []).length;
    return `도면대로 집 전체 벽·문·창을 만들고 스캔한 곳은 스캔 길이로 맞췄어요${add ? `. 스캔에 없던 문·창 ${add}곳도 달았어요` : ""}${fp.scale_from !== "dimensions" ? ". 치수가 없는 도면이라 크기는 스캔에 맞췄어요" : ""}${diff ? ". 도면과 크게 다른 벽은 3D 위에서 하나씩 알려 드려요" : ""}`;
  }
  if (a.by === "place") {
    if (fp.scale_from !== "dimensions") return "스캔한 자리를 도면에 맞췄어요. 이 도면은 치수가 없어서 벽과 문·창은 스캔 그대로예요";
    const parts = [];
    if (a.walls.length) parts.push(`벽 ${a.walls.length}곳`);
    const ops = (a.openings || []).length;
    if (ops) parts.push(`문·창 ${ops}곳`);
    const add = (a.added || []).length;
    if (!parts.length && !add) return "스캔한 자리를 도면에 맞췄어요. 벽과 문·창은 도면과 이미 같아요";
    const fixed = parts.length ? `${parts.join("과 ")}을 도면 치수로 바로잡${add ? "고" : "았어요"}` : "";
    return `스캔한 자리를 도면에 맞추고 ${fixed}${add ? `${fixed ? " " : ""}스캔에 없던 문·창 ${add}곳을 달았어요` : ""}`;
  }
  return "스캔한 곳을 도면에서 찾지 못했어요. '도면에 맞추기'에서 자리를 놓아 주세요";
}

/** 맞추기 화면을 연다. onDone(project): 자리를 저장한 뒤 */
export async function openPlanFit(pid, onDone) {
  if (document.querySelector(".pf")) return null; // 이미 열려 있다
  const view = await api(`/api/projects/${pid}/floorplan/place`);
  const free = view.scale_from !== "dimensions"; // 치수가 적힌 도면은 축척이 맞으니 키우기 손잡이를 감춘다
  const auto = view.place;
  let pl = auto && auto.found ? { ...auto } : { ...startPlace(view.scan, view.plan.walls), auto: false };
  let dirty = false;

  const root = document.createElement("div");
  root.className = "pf";
  root.setAttribute("role", "dialog");
  root.setAttribute("aria-modal", "true");
  root.setAttribute("aria-label", "도면에 맞추기");
  root.innerHTML = `
    <header class="pf-head">
      <div><b>도면에 맞추기</b><p class="pf-say" id="pfSay"></p></div>
      <button class="ghost small" id="pfClose">닫기</button>
    </header>
    <div class="pf-stage" id="pfStage"><svg id="pfSvg" aria-label="도면 위 스캔 평면"></svg>
      <div class="pf-legend"><span class="sw-scan"></span>스캔한 곳<span class="sw-plan"></span>도면 벽</div>
    </div>
    <footer class="pf-foot">
      <button class="ghost small" id="pfAuto">자동으로 찾기</button>
      <button class="ghost small" id="pfTurn">90° 돌리기</button>
      <span class="pf-keys">끌기 옮기기 · 둥근 손잡이 돌리기${free ? " · 네모 손잡이 크기" : ""} · 휠 확대</span>
      <span class="spacer"></span>
      <button class="ghost" id="pfCancel">취소</button>
      <button class="primary" id="pfSave">이 자리로 맞추기</button>
    </footer>`;
  document.body.appendChild(root);
  const say = root.querySelector("#pfSay");
  const svg = root.querySelector("#pfSvg");
  const stage = root.querySelector("#pfStage");

  const setSay = () => {
    say.textContent = dirty ? "빨간 선이 도면 벽선에 겹치면 '이 자리로 맞추기'를 눌러 주세요"
      : auto?.found ? "스캔한 곳을 도면에서 찾았어요. 자리가 다르면 빨간 평면을 끌어 옮겨 주세요"
        : "스캔한 곳을 도면에서 찾지 못했어요. 빨간 평면을 끌어 스캔한 자리에 놓아 주세요";
  };
  setSay();

  // ---- 그리기 ----
  const all = [...view.plan.walls.flatMap((w) => [w.a, w.b])];
  const img = view.image;
  let vb; // [x, y, w, h] 도면 좌표 (m)
  const fitView = () => {
    const pts = [...all, ...view.scan.flatMap((w) => [apply(pl, w.a), apply(pl, w.b)])];
    const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
    const pad = 0.8;
    vb = [Math.min(...xs) - pad, Math.min(...ys) - pad, Math.max(...xs) - Math.min(...xs) + 2 * pad, Math.max(...ys) - Math.min(...ys) + 2 * pad];
  };
  fitView();
  const base = el("g", {}, svg);
  if (img) {
    el("image", { href: apiUrl(`/api/projects/${pid}/files/floorplan`), x: -img.ox / img.px_per_m, y: -img.oy / img.px_per_m,
      width: img.w / img.px_per_m, height: img.h / img.px_per_m, class: "pf-img", preserveAspectRatio: "none" }, base);
  }
  for (const w of view.plan.walls) el("line", { x1: w.a[0], y1: w.a[1], x2: w.b[0], y2: w.b[1], class: "pf-plan", "stroke-width": w.t || 0.1 }, base);
  // 도면 문·창: 벽을 끊고 얇은 선 (도면 그리는 방식)
  for (const o of view.plan.openings || []) {
    el("line", { x1: o.a[0], y1: o.a[1], x2: o.b[0], y2: o.b[1], class: "pf-gap" }, base);
    el("line", { x1: o.a[0], y1: o.a[1], x2: o.b[0], y2: o.b[1], class: `pf-op ${o.type}` }, base);
  }
  const scanG = el("g", { class: "pf-scan", tabindex: "0", role: "img", "aria-label": "스캔한 평면" }, svg);
  const hit = el("polygon", { class: "pf-hit" }, scanG); // 잡기 쉬운 면 (벽 둘레 볼록 껍질)
  for (const w of view.scan) el("line", { x1: w.a[0], y1: w.a[1], x2: w.b[0], y2: w.b[1] }, scanG);
  for (const o of view.scan_openings || []) el("line", { x1: o.a[0], y1: o.a[1], x2: o.b[0], y2: o.b[1], class: `pf-sop ${o.type}` }, scanG);
  const ui = el("g", { class: "pf-ui" }, svg);
  const frame = el("polygon", { class: "pf-frame" }, ui);
  const stem = el("line", { class: "pf-stem" }, ui);
  const rotH = el("circle", { class: "pf-rot", r: 1 }, ui);
  const sclH = free ? el("rect", { class: "pf-scl" }, ui) : null;

  const scanPts = view.scan.flatMap((w) => [w.a, w.b]);
  const sx = scanPts.map((p) => p[0]), sy = scanPts.map((p) => p[1]);
  const box = [Math.min(...sx), Math.min(...sy), Math.max(...sx), Math.max(...sy)];
  const centre = [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2];
  hit.setAttribute("points", hull(scanPts).map((p) => p.join(",")).join(" "));

  const unit = () => vb[2] / Math.max(stage.clientWidth, 1); // 화면 1px = 몇 m
  const draw = () => {
    svg.setAttribute("viewBox", vb.join(" "));
    scanG.setAttribute("transform", `matrix(${matrixOf(pl).join(" ")})`);
    const u = unit();
    const c4 = [[box[0], box[1]], [box[2], box[1]], [box[2], box[3]], [box[0], box[3]]].map((p) => apply(pl, p));
    frame.setAttribute("points", c4.map((p) => p.join(",")).join(" "));
    // 돌리기 손잡이: 위 변 가운데에서 바깥으로
    const top = apply(pl, [centre[0], box[1]]), c = apply(pl, centre);
    const dx = top[0] - c[0], dy = top[1] - c[1], L = Math.hypot(dx, dy) || 1;
    const hp = [top[0] + (dx / L) * 28 * u, top[1] + (dy / L) * 28 * u];
    stem.setAttribute("x1", top[0]); stem.setAttribute("y1", top[1]); stem.setAttribute("x2", hp[0]); stem.setAttribute("y2", hp[1]);
    rotH.setAttribute("cx", hp[0]); rotH.setAttribute("cy", hp[1]); rotH.setAttribute("r", 8 * u);
    if (sclH) { const s = 12 * u; sclH.setAttribute("x", c4[2][0] - s / 2); sclH.setAttribute("y", c4[2][1] - s / 2); sclH.setAttribute("width", s); sclH.setAttribute("height", s); }
  };
  draw();
  const ro = new ResizeObserver(draw);
  ro.observe(stage);

  // ---- 끌기 ----
  const toPlan = (e) => { const r = svg.getBoundingClientRect(), k = vb[2] / r.width; return [vb[0] + (e.clientX - r.left) * k, vb[1] + (e.clientY - r.top) * (vb[3] / r.height)]; };
  let drag = null;
  const touch = () => { dirty = true; pl.auto = false; setSay(); draw(); };
  svg.addEventListener("pointerdown", (e) => {
    const p = toPlan(e), t = e.target;
    const c = apply(pl, centre);
    if (t === rotH) drag = { kind: "rot", start: Math.atan2(p[1] - c[1], p[0] - c[0]), from: { ...pl } };
    else if (t === sclH) drag = { kind: "scl", start: Math.hypot(p[0] - c[0], p[1] - c[1]), from: { ...pl } };
    else if (scanG.contains(t)) drag = { kind: "move", p, from: { ...pl } };
    else drag = { kind: "pan", p: [e.clientX, e.clientY], vb: [...vb] };
    svg.setPointerCapture(e.pointerId);
    root.classList.toggle("grabbing", drag.kind !== "pan");
  });
  svg.addEventListener("pointermove", (e) => {
    if (!drag) return;
    if (drag.kind === "pan") {
      const k = vb[2] / svg.getBoundingClientRect().width;
      vb[0] = drag.vb[0] - (e.clientX - drag.p[0]) * k; vb[1] = drag.vb[1] - (e.clientY - drag.p[1]) * k;
      draw(); return;
    }
    const p = toPlan(e), c = apply(drag.from, centre);
    if (drag.kind === "move") pl = { ...drag.from, tx: drag.from.tx + p[0] - drag.p[0], ty: drag.from.ty + p[1] - drag.p[1] };
    else if (drag.kind === "rot") {
      const a = Math.atan2(p[1] - c[1], p[0] - c[0]);
      pl = turnAbout(drag.from, centre, snapDeg(drag.from.rot_deg + ((a - drag.start) * 180) / Math.PI, e.altKey));
    } else {
      const k = Math.min(3, Math.max(0.3, drag.from.scale * (Math.hypot(p[0] - c[0], p[1] - c[1]) / (drag.start || 1))));
      pl = turnAbout(drag.from, centre, drag.from.rot_deg, k);
    }
    touch();
  });
  const end = () => { drag = null; root.classList.remove("grabbing"); };
  svg.addEventListener("pointerup", end);
  svg.addEventListener("pointercancel", end);
  svg.addEventListener("wheel", (e) => {
    e.preventDefault();
    const p = toPlan(e), f = Math.exp(e.deltaY * 0.0015);
    const w = Math.min(Math.max(vb[2] * f, 1), 200), k = w / vb[2];
    vb = [p[0] - (p[0] - vb[0]) * k, p[1] - (p[1] - vb[1]) * k, w, vb[3] * k];
    draw();
  }, { passive: false });

  const turn90 = () => { pl = turnAbout(pl, centre, snapDeg(pl.rot_deg + 90)); touch(); };
  const onKey = (e) => {
    if (e.key === "Escape") { close(); return; }
    const step = (e.shiftKey ? 10 : 1) * NUDGE_M;
    const mv = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[e.key];
    if (mv) { e.preventDefault(); pl = { ...pl, tx: pl.tx + mv[0], ty: pl.ty + mv[1] }; touch(); }
    else if (e.key === "r" || e.key === "R") turn90();
  };
  document.addEventListener("keydown", onKey);
  const close = () => { ro.disconnect(); document.removeEventListener("keydown", onKey); root.remove(); };

  root.querySelector("#pfTurn").onclick = turn90;
  root.querySelector("#pfClose").onclick = close;
  root.querySelector("#pfCancel").onclick = close;
  const busy = (b) => root.querySelectorAll("footer button").forEach((x) => { x.disabled = b; });
  root.querySelector("#pfAuto").onclick = guard(async () => {
    busy(true);
    try {
      const p = await put(`/api/projects/${pid}/floorplan/place`, { auto: true });
      const got = p.floorplan.place;
      if (!got.found) { toast("도면에서 스캔한 곳을 찾지 못했어요. 끌어서 직접 놓아 주세요", true); return; }
      pl = { ...got }; dirty = false; setSay(); fitView(); draw();
      onDone?.(p, false);
      toast(resultSentence(p.floorplan));
    } finally { busy(false); }
  });
  root.querySelector("#pfSave").onclick = guard(async () => {
    busy(true);
    try {
      const p = await put(`/api/projects/${pid}/floorplan/place`, { rot_deg: pl.rot_deg, scale: pl.scale, tx: pl.tx, ty: pl.ty });
      toast(resultSentence(p.floorplan));
      close();
      onDone?.(p, true);
    } finally { busy(false); }
  });
  root.querySelector("#pfSave").focus();
  return { close, root, get place() { return pl; } };
}
