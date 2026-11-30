// 가전 기준 맞춤장 검토 카드 (docs/specs/appliance-bay.md).
// 숫자·판정은 서버(recommender.bay.review)가 낸 값만 쓴다. 정면·평면 그림도 서버 geometry 그대로 그린다 (3D와 같은 수).
import { esc } from "./core.js";

const V_KO = { fit: "적합", conditional: "조건부", no_fit: "불가", unknown: "판정 불가" };
const MARK = { fit: "✓", conditional: "!", no_fit: "✕", unknown: "?" };
const mm = (v) => (v == null ? "?" : Math.round(v).toLocaleString("ko-KR"));
const SRC_NAME = { guide: "설치 가이드", page: "제품 페이지", model3d: "3D 모델" };

/** 정면 그림: 장 외경, 판재(측판·필러·마감판·위 수납·상판), 가전 칸, 가전 외형 */
function frontSvg(g, kind) {
  const { w: W, h: H } = g.outer_mm, o = g.outline_mm;
  const pad = 70, top = g.panels.find((p) => p.name === "upper" || p.name === "counter");
  const ty = top ? H - top.h : H;
  const panels = g.panels.filter((p) => p.x0 != null).map((p) => `<rect class="bc-pan${p.name.startsWith("filler") ? " fill" : ""}" x="${p.x0}" y="${-p.h}" width="${p.w}" height="${p.h}"/>`).join("");
  const upper = top ? `<rect class="bc-pan" x="${-W / 2}" y="${-H}" width="${W}" height="${top.h}"/>` : "";
  const ax = g.x_mm - o.w / 2, aw = o.w;
  const inW = g.inner_mm.w ?? 0;
  const cav = `<rect class="bc-cav" x="${g.x_mm - inW / 2}" y="${-ty}" width="${inW}" height="${ty}"/>`;
  const app = `<rect class="bc-app" x="${ax}" y="${-o.h}" width="${aw}" height="${o.h}" rx="10"/>`;
  const split = kind === "fridge" ? `<path class="bc-split" d="M${g.x_mm} ${-o.h + 20}V-20"/>` : `<path class="bc-split" d="M${ax + 30} ${-o.h + 90}H${ax + aw - 30}"/>`;
  return `<svg class="bc-svg" viewBox="${-W / 2 - pad} ${-H - pad} ${W + 2 * pad} ${H + 2 * pad}" role="img" aria-label="정면 그림">
    <path class="bc-floor" d="M${-W / 2 - pad} 0H${W / 2 + pad}"/>${upper}${panels}${cav}${app}${split}</svg>`;
}

/** 평면 그림 (위에서, 뒤 벽이 위): 뒤 벽, 장 외경, 장 앞면 줄(빨간 점선), 가전 몸통과 닫힌 문 앞면(굵은 선) */
function planSvg(g) {
  const { w: W, d: D } = g.outer_mm, o = g.outline_mm, pad = 60;
  const zf = g.z_front_mm, zb = zf - o.d; // 가전 앞·뒤 (장 앞면 0)
  const y = (z) => z + D;               // 뒤 벽 0, 앞이 아래
  const top = Math.min(0, y(zb)), bot = Math.max(D, y(zf));
  return `<svg class="bc-svg" viewBox="${-W / 2 - pad} ${top - pad} ${W + 2 * pad} ${bot - top + 2 * pad}" role="img" aria-label="평면 그림">
    <rect class="bc-cab" x="${-W / 2}" y="0" width="${W}" height="${D}"/>
    <rect class="bc-body" x="${g.x_mm - o.w / 2}" y="${y(zb)}" width="${o.w}" height="${o.d}"/>
    <path class="bc-door" d="M${g.x_mm - o.w / 2} ${y(zf)}H${g.x_mm + o.w / 2}"/>
    <path class="bc-line" d="M${-W / 2 - pad} ${y(g.line_mm)}H${W / 2 + pad}"/>
    <path class="bc-wall" d="M${-W / 2 - pad} 0H${W / 2 + pad}"/></svg>`;
}

const row = (i) => `<tr class="v-${i.verdict}"><th scope="row">${esc(i.label)}</th><td>${esc(i.need_text)}</td>
  <td>${i.have_mm == null ? (i.verdict === "unknown" ? "?" : "–") : mm(i.have_mm)}<small>${esc(i.have_mm == null && i.verdict !== "unknown" ? "" : i.source_ko || "")}</small></td>
  <td><b>${V_KO[i.verdict]}</b></td></tr>`;

/** 카드 HTML. opts.align = '앞면 맞추기' 단추를 보일지 (세트 편집기 안에서만) */
export function bayCardHtml(rv, kind, opts = {}) {
  const items = rv.groups.flatMap((g) => g.items);
  // 바로 정할 것(치수·앞면·문, 불가·판정 불가)과 현장에서 확인할 것(키트·수평·설비·반입)을 나눠 보여 준다
  const site = (i) => i.verdict === "conditional" && (i.group === "route" || (i.group === "install" && i.status));
  const todo = items.filter((i) => i.verdict !== "fit" && !site(i));
  const later = items.filter(site);
  const g = rv.geometry;
  const moved = rv.moved_mm && (Math.abs(rv.moved_mm.lateral) > 1 || Math.abs(rv.moved_mm.front) > 1)
    ? `<p class="bc-moved">장에 맞추면 가전이 ${[Math.abs(rv.moved_mm.lateral) > 1 ? `옆으로 ${mm(Math.abs(rv.moved_mm.lateral))} mm` : "", Math.abs(rv.moved_mm.front) > 1 ? `${rv.moved_mm.front > 0 ? "앞" : "뒤"}로 ${mm(Math.abs(rv.moved_mm.front))} mm` : ""].filter(Boolean).join(" · ")} 옮겨져요. 적용해야 옮겨요</p>` : "";
  const frontFix = opts.align && items.some((i) => /^front_[lr]$/.test(i.code) && i.verdict === "conditional" && /앞면 맞추기/.test(i.action));
  const todoHtml = todo.length ? `<ol class="bc-todo">${todo.map((i) => `<li class="v-${i.verdict}"><span class="bc-tag">${V_KO[i.verdict]}</span>
      <div><b>${esc(i.label)}</b><p>${esc(i.note)}</p>${i.action ? `<p class="bc-act">${esc(i.action)}</p>` : ""}</div></li>`).join("")}</ol>` : "";
  const srcs = Object.entries(rv.sources || {}).map(([k, s]) => `<li>${s.url ? `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(SRC_NAME[k] || s.title)} ↗</a>` : esc(s.title || SRC_NAME[k])} <span class="muted">${esc(s.checked_at || "")} 확인</span></li>`).join("");
  return `<section class="cab-verdict bay-card v-${rv.verdict}" aria-label="가전 기준 맞춤장 검토">
    <header><span class="mark" aria-hidden="true">${MARK[rv.verdict]}</span><div>
      <h3>${esc(rv.model_name)} · ${V_KO[rv.verdict]}</h3><p>${esc(rv.summary)}</p></div></header>
    <p class="bc-scope">${esc(rv.scope)}</p>
    <div class="bc-figs"><figure>${frontSvg(g, kind)}<figcaption>정면</figcaption></figure><figure>${planSvg(g)}<figcaption>위에서</figcaption></figure></div>
    <p class="bc-sum">가전 칸 안쪽 ${mm(g.inner_mm.w)} × ${mm(g.inner_mm.h)} × ${mm(g.inner_mm.d)} mm <span class="muted">${esc([...new Set(Object.values(g.inner_src))].map((s) => ({ designed: "설계값", measured: "실측", drawing: "도면", scanned: "스캔" })[s]).join("·"))}</span>
      · 좌우 틈 ${mm(g.gap_mm.l)} / ${mm(g.gap_mm.r)} mm · 앞면 ${g.front_off_mm > 2 ? `${mm(g.front_off_mm)} mm 나옴` : "맞음"}</p>
    ${moved}
    ${todoHtml}
    ${later.length ? `<details class="bc-site"><summary>현장에서 확인할 것 ${later.length}개</summary><ul>${later.map((i) => `<li><b>${esc(i.label)}</b> ${esc(i.action || i.note)}</li>`).join("")}</ul></details>` : ""}
    ${frontFix ? `<button class="ghost small bc-align" id="bayAlign">앞면 맞추기 미리 보기</button>` : ""}
    <details class="cab-basis bc-all"><summary>항목별 기준 보기</summary>
      ${rv.groups.map((gr) => `<h4 class="bc-gh v-${gr.verdict}">${esc(gr.label)} <span>${V_KO[gr.verdict]}</span></h4>
        <table class="cab-tbl"><thead><tr><th></th><th>기준 mm</th><th>비교 mm</th><th></th></tr></thead><tbody>${gr.items.map(row).join("")}</tbody></table>`).join("")}
      <p class="bc-note">기준이 없는 값은 0으로 채우지 않고 ‘?’로 둬요. ${esc(rv.rule_title)}</p>
      <ul class="bc-src">${srcs}</ul></details>
  </section>`;
}
