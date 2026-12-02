// 인덕션 설치 조건 · 후드 설치 조건 · 조합 결과 카드 (docs/specs/cooktop-hood.md).
// 숫자·판정은 서버(recommender.cooktop_install.review)가 낸 값만 쓴다. 여기서는 보여 주고 고른 값을 서버로 넘기기만 한다.
import { esc } from "./core.js";

const CLS = { fail: "no_fit", check: "conditional", candidate: "fit", na: "unknown", info: "unknown" };
const MARK = { fail: "✕", check: "!", candidate: "✓", na: "–" };
const ORIGIN = [["measured", "실측"], ["design", "설계값"], ["mock", "모의 입력"]];
const VALUES = [["cutout_w", "타공 폭"], ["cutout_d", "타공 깊이"], ["depth_below_top", "조리대 윗면 ~ 받침판 윗면"],
  ["bottom_to_support", "제품 바닥 ~ 받침판 윗면"], ["countertop_t", "조리대 두께"]];
const CONFIG = [["built_in", "조리대에 타공해 넣기"], ["freestanding_case", "프리스탠딩 케이스"], ["built_in_case", "빌트인 케이스"]];
const BELOW = [["", "고르기"], ["none", "없음"], ["oven", "오븐"], ["dishwasher", "식기세척기"], ["other", "다른 제품"]];
const CASES = { freestanding_case: ["HZ6085AD", "HZ6150AD"], built_in_case: ["HZ6020AD", "HZ6060AD"] };
const CHECKS = [["support", "장착면이 버티는지"], ["duct", "배기 경로"], ["power", "전원 위치"]];
const num = (v) => (v == null ? "" : Number(v).toLocaleString("ko-KR"));
const opt = (list, cur) => list.map(([v, t]) => `<option value="${v}"${v === (cur ?? "") ? " selected" : ""}>${t}</option>`).join("");

function itemHtml(i) {
  const used = i.used_mm != null ? `${num(i.used_mm)} mm` : i.used_text || "";
  const nums = [i.official ? `기준 ${esc(i.official)}` : "", used ? `쓴 값 ${esc(used)}${i.used_origin_ko ? ` <i class="hc-org o-${esc(i.used_origin)}">${esc(i.used_origin_ko)}</i>` : ""}` : ""].filter(Boolean).join(" · ");
  const links = (i.source?.links || []).map((l) => `<a href="${esc(l.url)}" target="_blank" rel="noopener">${esc(l.title)} ↗</a>`).join(" · ");
  const src = [i.surface ? `기준면: ${esc(i.surface)}` : "", links, i.source?.locator ? esc(i.source.locator) : ""].filter(Boolean).join(" · ");
  return `<li class="v-${CLS[i.verdict]}" data-code="${esc(i.code)}" data-verdict="${esc(i.verdict)}"><span class="bc-tag">${esc(i.verdict_ko)}</span>
    <div><b>${esc(i.label)}</b>${nums ? `<p class="hc-nums">${nums}</p>` : ""}${i.reason ? `<p>${esc(i.reason)}</p>` : ""}
    ${i.action ? `<p class="bc-act">${esc(i.action)}</p>` : ""}${src ? `<p class="hc-src">${src}</p>` : ""}</div></li>`;
}

function cooktopInputs(plan) {
  const s = plan.setup, cfg = s.config;
  const below = s.below || "";
  const seen = plan.detected_below ? ` <span class="muted">아래에 ${plan.detected_below.kind === "dishwasher" ? "식기세척기" : plan.detected_below.kind === "oven" ? "오븐" : "다른 제품"}이 놓여 있어요</span>` : "";
  const vals = cfg === "built_in" ? [...VALUES, ...(["oven", "dishwasher"].includes(below || plan.detected_below?.kind) ? [["bottom_to_below", "제품 바닥 ~ 아래 제품"]] : [])] : [];
  return `<div class="hc-form">
    <label>설치 구성<select data-set="config">${opt(CONFIG, cfg)}</select></label>
    ${CASES[cfg] ? `<label>케이스 모델<select data-set="case_model">${opt([["", "고르기"], ...CASES[cfg].map((m) => [m, m])], s.case_model)}</select></label>` : ""}
    ${cfg === "built_in" ? `<label>인덕션 아래${seen}<select data-set="below">${opt(BELOW, below)}</select></label>` : ""}
    ${vals.length ? `<fieldset><legend>현장에서 잰 값 (mm)</legend>
      ${vals.map(([k, t]) => `<label class="hc-val">${t}<input type="number" inputmode="numeric" min="0" max="5000" step="1" data-val="${k}" value="${s.values?.[k]?.mm ?? ""}" placeholder="–"></label>`).join("")}
      <label class="hc-origin">넣는 값의 출처<select data-origin="values">${opt(ORIGIN, "measured")}</select></label></fieldset>` : ""}
  </div>`;
}

function hoodInputs(plan) {
  const c = plan.setup.hood_checks || {};
  const seg = (k) => [["", "모름"], ["ok", "확인함"], ["bad", "안 됨"], ...(k === "duct" ? [["recirc", "순환식"]] : [])]
    .map(([v, t]) => `<button type="button" class="${(c[k]?.state || "") === v ? "on" : ""}" data-check="${k}" data-state="${v}" aria-pressed="${(c[k]?.state || "") === v}">${t}</button>`).join("");
  return `<div class="hc-form"><fieldset><legend>현장에서 확인한 것</legend>
    ${CHECKS.map(([k, t]) => `<div class="hc-check"><span>${t}</span><div class="seg hc-seg" role="group" aria-label="${t}">${seg(k)}</div></div>`).join("")}
    <label class="hc-origin">답의 출처<select data-origin="checks">${opt([["measured", "현장 확인"], ["mock", "모의 입력"]], "measured")}</select></label></fieldset></div>`;
}

function comboInputs(plan) {
  return `<div class="hc-form"><fieldset><legend>현장에서 잰 값 (mm)</legend>
    <label class="hc-val">유리 윗면 ~ 후드 밑면<input type="number" inputmode="numeric" min="0" max="5000" step="1" data-val="hood_gap" value="${plan.setup.values?.hood_gap?.mm ?? ""}" placeholder="–"></label>
    <label class="hc-origin">넣는 값의 출처<select data-origin="values">${opt(ORIGIN, "measured")}</select></label></fieldset></div>`;
}

function hoodStrip(plan, hidden) {
  const c = plan.candidate, s = plan.setup;
  if (plan.hood_id) return `<div class="hc-strip"><p><b>놓은 후드</b> · 인덕션을 옮겨도 이 후드는 그대로 있어요</p>
    <div class="hc-btns"><button class="ghost small" data-act="look-hood">후드 보기</button></div></div>`;
  if (s.hood_plan === "none") return `<div class="hc-strip"><p><b>후드를 달지 않는 구성</b></p>
    <div class="hc-btns"><button class="ghost small" data-act="plan-new">후드 후보 보기</button></div></div>`;
  const use = plan.usable_hoods?.length ? `<button class="ghost small" data-act="use" data-id="${esc(plan.usable_hoods[0])}">위에 있는 후드 쓰기</button>` : "";
  const other = c?.kind === "wall" ? ["island", "천장형으로"] : ["wall", "벽부형으로"];
  if (c?.state === "ok") return `<div class="hc-strip cand"><p><b>후드 후보 · 미확정</b> ${c.kind === "wall" ? "벽에 거는 후드" : "천장에서 내려오는 후드"} · 점선은 미리 보기예요</p>
    <div class="hc-btns"><button class="primary small" data-act="add">후드 추가</button>${use}
      <button class="ghost small" data-act="kind" data-kind="${other[0]}">${other[1]}</button>
</div>
    <p class="hc-links"><button class="linklike" data-act="hide" aria-pressed="${hidden}">${hidden ? "미리 보기 켜기" : "미리 보기 숨기기"}</button><button class="linklike" data-act="plan-none">후드 안 달기</button></p></div>`;
  return `<div class="hc-strip warn"><p><b>후드 후보 · 미확정</b> ${esc(c?.note || "달 자리를 찾지 못했어요")}</p>
    <div class="hc-btns">${use}<button class="primary small" data-act="kind" data-kind="${other[0]}">${other[1]} 바꾸기</button></div>
    <p class="hc-links"><button class="linklike" data-act="plan-none">후드 안 달기</button></p></div>`;
}

/** 카드 HTML. plan = scene_state.cooktops[id], opts.hidden = 후보 미리 보기를 숨겼는지 */
export function hoodCardHtml(plan, opts = {}) {
  const rv = plan.review, all = rv.sections.flatMap((s) => s.items.filter((i) => i.counts));
  const bad = all.filter((i) => i.verdict === "fail").length, chk = all.filter((i) => i.verdict === "check").length;
  const sum = rv.banner ? "후드가 꼭 필요한 설계인데 아직 놓지 않았어요"
    : bad ? `고칠 것 ${bad}개${chk ? ` · 확인할 것 ${chk}개` : ""}` : chk ? `확인할 것 ${chk}개가 남았어요` : "검사한 조건은 모두 맞아요. 설치 승인은 아니에요";
  const need = [["required", "필수"], ["optional", "선택"], ["unknown", "확인 필요"]]
    .map(([v, t]) => `<button type="button" class="${rv.need === v ? "on" : ""}" data-need="${v}" aria-pressed="${rv.need === v}">${t}</button>`).join("");
  const inputs = { cooktop: rv.rule_file ? cooktopInputs(plan) : "", hood: rv.hood_state === "none" ? "" : hoodInputs(plan), combo: rv.hood_state === "none" ? "" : comboInputs(plan) };
  const secs = rv.sections.map((s) => {
    const n = s.items.filter((i) => i.counts && (i.verdict === "fail" || i.verdict === "check")).length;
    return `<details class="hc-sec v-${CLS[s.verdict]}" data-sec="${s.key}"><summary><b>${esc(s.label)}</b><span class="hc-chip">${esc(s.verdict_ko)}${n ? ` · ${n}` : ""}</span></summary>
      ${s.items.length ? `<ul class="bc-todo">${s.items.map(itemHtml).join("")}</ul>` : `<p class="hc-empty">${esc(s.empty || "")}</p>`}${inputs[s.key]}</details>`;
  }).join("");
  const srcs = Object.values(rv.sources || {}).filter((s) => s.url).map((s) => `<li><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title)} ↗</a> <span class="muted">${esc(s.checked_at || "")} 확인</span></li>`).join("");
  return `<section class="cab-verdict hood-card v-${CLS[rv.verdict]}" aria-label="인덕션·후드 설치 판정" data-verdict="${esc(rv.verdict)}">
    <header><span class="mark" aria-hidden="true">${MARK[rv.verdict] || "?"}</span><div><h3>조합 결과 · ${esc(rv.verdict_ko)}</h3><p>${esc(sum)}</p></div></header>
    ${rv.mock ? `<p class="hc-mock">모의 입력이 들어 있어요. 현장 검수 결과가 아니에요</p>` : ""}
    ${hoodStrip(plan, !!opts.hidden)}
    <div class="hc-need"><span>후드가 꼭 필요한가요?</span><div class="seg hc-seg" role="group" aria-label="후드 필요 여부">${need}</div></div>
    ${secs}
    <p class="bc-note">${esc(rv.note)}${rv.rule_file ? ` 기준: ${esc(rv.sku)} 전달본 규칙 (${esc(rv.rule_checked_at || "")} 확인)` : ""}</p>
    ${srcs ? `<ul class="bc-src">${srcs}</ul>` : ""}
  </section>`;
}

/** 단추·입력을 잇는다. h = { patch(body), add(useId), hide(), look(id) } */
export function wireHoodCard(box, plan, h) {
  const card = box.querySelector(".hood-card");
  if (!card) return;
  const origin = (el, kind) => el.closest("fieldset")?.querySelector(`[data-origin="${kind}"]`)?.value || "measured";
  card.querySelectorAll("[data-act]").forEach((b) => (b.onclick = () => {
    const a = b.dataset.act;
    if (a === "add") h.add(null);
    else if (a === "use") h.add(b.dataset.id);
    else if (a === "kind") h.patch({ hood_kind: b.dataset.kind, hood_plan: "new" });
    else if (a === "hide") h.hide();
    else if (a === "plan-none") h.patch({ hood_plan: "none" });
    else if (a === "plan-new") h.patch({ hood_plan: "new" });
    else if (a === "look-hood") h.look(plan.hood_id);
  }));
  card.querySelectorAll("[data-need]").forEach((b) => (b.onclick = () => h.patch({ hood_need: b.dataset.need === "unknown" ? null : b.dataset.need })));
  card.querySelectorAll("[data-set]").forEach((el) => (el.onchange = () => h.patch({ [el.dataset.set]: el.value || null })));
  card.querySelectorAll("[data-val]").forEach((el) => (el.onchange = () => {
    const v = el.value.trim();
    h.patch({ values: { [el.dataset.val]: v === "" ? null : { mm: Number(v), origin: origin(el, "values") } } });
  }));
  card.querySelectorAll("[data-check]").forEach((b) => (b.onclick = () => {
    const o = origin(b, "checks");
    h.patch({ hood_checks: { [b.dataset.check]: b.dataset.state ? { state: b.dataset.state, origin: o === "mock" ? "mock" : "measured" } : null } });
  }));
}
