// 도면과 스캔이 다를 때 (2026-12-03): 크게 다른 벽은 스캔대로 먼저 맞춰 두고,
// 3D 위 한 줄로 하나씩 알려서 '도면대로'로 되돌릴 수 있게 한다. 다른 벽은 3D에서 붉게 보인다.
import { esc } from "./core.js";

const DONE = { moved: "스캔대로 맞췄어요", added: "스캔대로 벽을 세웠어요", removed: "스캔대로 이 벽을 뺐어요" };
const KEPT = { moved: "도면대로 두었어요", added: "도면대로 벽을 세우지 않았어요", removed: "도면대로 벽을 두었어요" };

/** 아직 답하지 않은 다른 벽 */
export const openDiffs = (project) => (project?.floorplan?.diffs || []).filter((d) => !d.asked);

/** 벽 가운데 (평면 좌표). 빠진 벽은 line, 나머지는 지금 3D 벽 */
const centerOf = (d, room) => {
  const w = room?.walls?.find((q) => q.wall_id === d.wall_id);
  const [a, b] = d.line || (w ? [w.start, w.end] : [null, null]);
  return a && b ? [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2] : null;
};

/**
 * el: 3D 위 한 줄 자리. ctx = { pid, project, room, viewer, put(url, body), refresh(), toast(msg) }
 * 다른 벽이 없으면 숨기고 강조도 지운다.
 */
export function renderPlanDiff(el, ctx) {
  const { pid, project, room, viewer } = ctx;
  const list = openDiffs(project);
  const d = list[0];
  el.hidden = !d;
  if (!d) { viewer.flagWall?.(null, null); el.innerHTML = ""; return; }
  const live = d.pick === "plan";
  viewer.flagWall?.(d.kind === "removed" && !live ? null : d.wall_id, d.kind === "removed" && !live ? d.line : (d.kind === "added" && live ? d.line : null));
  const c = centerOf(d, room);
  if (c && el.dataset.shown !== d.key) { viewer.lookAt?.(c); el.dataset.shown = d.key; }
  const rest = list.length - 1;
  el.innerHTML = `<span class="diff-tag" aria-hidden="true">!</span>
    <p><b>${esc(d.text)}</b> <span>${esc(live ? KEPT[d.kind] : DONE[d.kind])}</span>${rest ? ` <small>다른 벽이 ${rest}곳 더 있어요</small>` : ""}</p>
    <button class="ghost small" data-pick="${live ? "scan" : "plan"}">${live ? "스캔대로" : "도면대로"}</button>
    <button class="primary small" data-pick="${live ? "plan" : "scan"}">${live ? "도면대로 둘게요" : "스캔대로 둘게요"}</button>
    ${rest ? `<button class="ghost small" data-all>모두 스캔대로</button>` : ""}`;
  const send = async (key, pick) => ctx.put(`/api/projects/${pid}/floorplan/choice`, { key, pick });
  el.querySelectorAll("[data-pick]").forEach((b) => (b.onclick = async () => {
    el.querySelectorAll("button").forEach((x) => (x.disabled = true));
    try { await send(d.key, b.dataset.pick); await ctx.refresh(); }
    catch (e) { ctx.toast?.(e.message || "지금은 바꾸지 못했어요. 잠시 뒤 다시 눌러 주세요", true); el.querySelectorAll("button").forEach((x) => (x.disabled = false)); }
  }));
  const all = el.querySelector("[data-all]");
  if (all) all.onclick = async () => {
    el.querySelectorAll("button").forEach((x) => (x.disabled = true));
    try { for (const x of list) await send(x.key, "scan"); await ctx.refresh(); ctx.toast?.("다른 벽을 모두 스캔대로 맞췄어요"); }
    catch (e) { ctx.toast?.(e.message || "지금은 바꾸지 못했어요. 잠시 뒤 다시 눌러 주세요", true); await ctx.refresh(); }
  };
}
