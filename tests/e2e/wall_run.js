// 벽면 맞춤가구 편집기 점검 (docs/specs/wall-run.md 완료 조건, 하나씩 조립하는 흐름):
// 1. 빈 벽을 골라도 장이 0개. '아직 배치하지 않은 필수 구성'의 싱크대 + 추가 → 미리보기 → 놓기로 싱크대 하나만
// 2. 냉장고를 먼저 두고, 냉장고 위 수납장과 옆 팬트리를 따로 놓는다. 정면도에서 장 윗면 + 마감판이 천장에 맞고, 창·문을 막지 않는다
// 3. 냉장고만 옮기면 장 자리·크기는 그대로, 냉장고 결과만 바뀐다. 냉장고 위 공간이 모자라면 수납장을 억지로 넣지 않는다
// 4. 지우면 필수 목록에 다시 뜨고, '기존 싱크대 유지'는 유지로. 저장 → 새로고침 후에도 순서·위치·마감·냉장고 자리가 그대로
//   uv run lgb-api            (다른 창)
//   node tests/e2e/wall_run.js [http://localhost:8000] [스크린샷 폴더]
const { chromium } = require("playwright");
const path = require("path");

const BASE = process.argv[2] || "http://localhost:8000";
const SHOTS = process.argv[3] || "";
const ROOT = path.resolve(__dirname, "../..");
const FRIDGE = "G646GBB341"; // LG 공식 설치 조건(schema 2)이 있는 모델
let failed = 0;
const T0 = Date.now();
const check = (name, ok, info = "") => {
  if (!ok) failed += 1;
  console.log(`${ok ? "PASS" : "FAIL"}  [${Math.round((Date.now() - T0) / 1000)}s] ${name}${info ? "  · " + info : ""}`);
};

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: SHOTS ? 2 : 1 });
  await ctx.addInitScript(() => { try { localStorage.setItem("lgb.tour.v1", "1"); } catch { /* 안내만 건너뛴다 */ } });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => console.log("PAGEERR", String(e.stack || e).slice(0, 300)) || errors.push(String(e.stack || e).split("\n").slice(0, 3).join(" ")));
  page.on("console", (m) => { if (m.type() === "error" && !/422|400/.test(m.text())) errors.push(m.text()); });
  const wait = (ms) => page.waitForTimeout(ms);
  const api = (url, body, method = "POST") => page.evaluate(async ([u, b, m]) => {
    const r = await fetch(u, { method: m, headers: { "Content-Type": "application/json" }, body: b ? JSON.stringify(b) : undefined });
    return r.json();
  }, [url, body, method]);
  const shot = async (name) => { if (SHOTS) await page.screenshot({ path: path.join(SHOTS, name) }); };
  const project = (pid) => api(`/api/projects/${pid}`, null, "GET");
  const loaded = async () => {
    await page.reload();
    await page.waitForSelector("#libTabs", { state: "attached", timeout: 60000 });
    await wait(4000);
  };
  // 미리보기가 다시 올 때까지: 정면도를 표시해 두고 새로 그려지길 기다린다
  let ver = "";
  const mark = async () => { ver = await page.evaluate(() => document.getElementById("runEd")?.dataset.ver || ""); };
  const fresh = () => page.waitForFunction((v) => { const e = document.getElementById("runEd"); return e && e.dataset.ver && e.dataset.ver !== v; }, ver, { timeout: 45000 }).catch(() => {});
  const act = async (fn) => { await mark(); await fn(); await fresh(); await wait(500); };
  const click = (sel) => act(() => page.$eval(sel, (b) => b.click()));
  const setNum = (sel, v) => act(() => page.$eval(sel, (el, x) => { el.value = String(x); el.dispatchEvent(new Event("change", { bubbles: true })); }, v));
  const tap = async (sel) => { await page.$eval(sel, (g) => { g.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, pointerId: 1 })); g.dispatchEvent(new PointerEvent("pointerup", { bubbles: true, pointerId: 1 })); }); await wait(500); };
  const mods = () => page.evaluate(() => [...document.querySelectorAll(".el-mod")].map((g) => ({ label: g.getAttribute("aria-label"), pend: g.classList.contains("pend") })));
  const missing = () => page.evaluate(() => [...document.querySelectorAll(".re-need b")].map((b) => b.textContent));
  const savedCabs = async (pid) => (await project(pid)).scene_state.placements.filter((x) => x.cab);
  const openEditor = async () => {
    await page.$eval('#libTabs [data-tab="furniture"]', (b) => b.click()); await wait(400);
    for (let i = 0; i < 10; i++) { // 맞춤가구 목록을 다 불러오기 전에 누르면 안 열린다
      await page.$eval("[data-run-new]", (b) => b.click()).catch(() => {});
      if (await page.waitForSelector(".run-ed.compact .re-step", { timeout: 3000 }).catch(() => null)) return;
      await page.$eval('#libTabs [data-tab="furniture"]', (b) => b.click()).catch(() => {});
    }
  };
  // 3D에서 벽을 눌러 고른다 (목록 없음). 그 벽이 맨 앞에 보이는 화면 점을 받아 실제로 클릭한다
  const clickWall = async (wid) => {
    await page.waitForSelector(".run-ed.compact .re-step", { timeout: 15000 });
    await wait(600);
    const at = await page.evaluate((id) => window.__lgbWallSpot?.(id), wid);
    if (!at) { check(`3D에서 벽 ${wid}이 보인다`, false); return; }
    await page.mouse.move(at[0], at[1]); await wait(150);
    await mark();
    await page.mouse.click(at[0], at[1]);
    const want = `벽 ${room.walls.findIndex((w) => w.wall_id === wid) + 1}`;
    await page.waitForFunction((t) => (document.querySelector(".re-head h2")?.textContent || "").startsWith(t), want, { timeout: 15000 }).catch(() => {});
    const got = await page.$eval(".re-head h2", (e) => e.textContent).catch(() => "");
    check(`벽을 누르면 그 벽(${want})이 골라진다`, got.startsWith(want), got);
    await page.waitForSelector("#elSvg", { timeout: 60000 }).catch(() => {}); await fresh(); await wait(800);
  };
  const otherWall = async (wid) => { await page.$eval("#reWall", (b) => b.click()); await wait(800); await clickWall(wid); };
  const closeEd = async () => { await page.$eval("#reCancel", (b) => b.click()); await page.waitForSelector("#runEd[hidden]", { state: "attached", timeout: 60000 }).catch(() => {}); await wait(2500); };

  await page.goto(BASE + "/#/");
  await page.setInputFiles("#file", path.join(ROOT, "data/samples/ugscan_2026-11-18.usdz"));
  await page.click("#go");
  await page.waitForFunction(() => location.hash.startsWith("#/c/"), null, { timeout: 60000 });
  const pid = page.url().split("#/c/")[1].split("?")[0];
  await api(`/api/projects/${pid}/objects/hidden`, { hidden: true }, "PUT"); // 빈 방에서 본다
  const room = await api(`/api/projects/${pid}/room`, null, "GET");
  const len = (w) => Math.hypot(w.end[0] - w.start[0], w.end[1] - w.start[1]);
  const ops = (w) => room.openings.filter((o) => o.wall_id === w.wall_id);
  const byLen = [...room.walls].sort((a, b) => len(b) - len(a));
  const segD = (p, w) => {
    const [ax, az] = w.start, [bx, bz] = w.end, dx = bx - ax, dz = bz - az;
    const t = Math.max(0, Math.min(1, ((p[0] - ax) * dx + (p[1] - az) * dz) / (dx * dx + dz * dz)));
    return Math.hypot(p[0] - ax - t * dx, p[1] - az - t * dz);
  };

  // 냉장고는 미리 벽에 둔다 (2번에서 쓴다)
  const fr = await api(`/api/projects/${pid}/auto-place`, { sku: FRIDGE });
  const fid = fr.placement?.placement_id;
  const FWALL = [...room.walls].sort((a, b) => segD(fr.placement.center_xz, a) - segD(fr.placement.center_xz, b))[0];
  const sinkWall = byLen.find((w) => w !== FWALL && len(w) > 2.4) || byLen[0];
  await loaded();

  // ---- 1. 빈 벽 → 장 0개 → 싱크대 하나 ----
  await openEditor();
  await clickWall(sinkWall.wall_id);
  let m = await mods();
  check("빈 벽을 골라도 장이 생기지 않는다 (0개)", m.length === 0 && (await savedCabs(pid)).length === 0, `${m.length}개`);
  const emptyCta = await page.$("#reAddBig");
  check("빈 벽에는 '+ 가구 추가'와 놓을 수 있는 구간이 보인다", !!emptyCta && (await page.$$(".el-free")).length > 0);
  let miss = await missing();
  check("상단 '아직 배치하지 않은 필수 구성'에 싱크대 (필수)", miss.includes("싱크대") && (await page.$eval(".re-need", (e) => e.textContent)).includes("필수"), miss.join(","));
  await shot("run_empty.png");
  await click('[data-need="sink_800"]');
  m = await mods();
  check("+ 추가는 바로 놓지 않고 미리보기만 (저장 0개)", m.length === 1 && m[0].pend && (await savedCabs(pid)).length === 0, m.map((x) => x.label).join(","));
  const chip = await page.$eval(".re-req", (e) => e.textContent);
  check("미리보기 중에는 싱크대가 필수 목록에 '미리보는 중'으로 남는다", chip.includes("싱크대") && chip.includes("미리보는 중"));
  await shot("run_sink_preview.png");
  await click("#rePlace");
  let cabs = await savedCabs(pid);
  m = await mods();
  check("'여기에 놓기'로 싱크대 하나만 저장", cabs.length === 1 && cabs[0].cab.kind === "sink" && m.length === 1 && !m[0].pend, `${cabs.length}개`);
  miss = await missing();
  check("놓으면 필수 목록에서 싱크대가 빠진다", !miss.includes("싱크대"), miss.join(",") || "없음");
  // 취소하면 아무것도 안 남는다
  await page.$eval("#reAddBtn", (b) => b.click()); await wait(300);
  await click('[data-add="base_drawer3"]').catch(() => click("[data-add]"));
  await click("#rePendCancel");
  check("미리보기에서 취소하면 아무것도 추가되지 않는다", (await mods()).length === 1 && (await savedCabs(pid)).length === 1);
  // 벽을 바꿨다 다시 골라도 지우거나 겹치지 않는다
  await otherWall(FWALL.wall_id);
  await otherWall(sinkWall.wall_id);
  m = await mods();
  check("벽을 바꿨다 다시 골라도 싱크대는 그대로 하나", m.length === 1 && (await savedCabs(pid)).length === 1, `${m.length}개`);

  // ---- 2. 냉장고 → 위 수납장 → 옆 팬트리 ----
  await otherWall(FWALL.wall_id);
  check("냉장고가 정면도에 보인다 (장이 아니라 냉장고로)", !!(await page.$(`.el-fr[data-fid="${fid}"]`)) && (await mods()).length === 0);
  // 천장 높이 확인 (스캔 값 그대로 / 없으면 2,400 입력)
  if (!(await page.$("#reCeilOk"))) { await page.$eval("#reCeilEdit", (b) => b.click()); await wait(400); }
  if (await page.$("#reCeilOk")) await click("#reCeilOk");
  else if (await page.$("#reCeilIn")) await setNum("#reCeilIn", 2400);
  const ceil = await page.evaluate(() => { const t = document.querySelector(".el-ceil text")?.textContent || ""; return Number(t.replace(/[^\d]/g, "")) || null; });
  check("천장 높이를 확인하면 정면도에 천장선", !!ceil, `${ceil} mm`);
  await tap(`.el-fr[data-fid="${fid}"]`);
  const frTxt = await page.$eval(".re-props", (e) => e.textContent).catch(() => "");
  check("냉장고를 고르면 옆·위 여유와 문 열림을 공식 기준으로 보여 준다", /냉장고 위 여유/.test(frTxt) && /문 \d+° 열림/.test(frTxt), frTxt.slice(0, 80));
  await click("#reOverAdd");
  m = await mods();
  check("'냉장고 위 수납장 추가'는 미리보기로 하나", m.length === 1 && m[0].pend && m[0].label.startsWith("냉장고 위 수납장"), m.map((x) => x.label).join(","));
  await click("#rePlace");
  await page.$eval("#reAddBtn", (b) => b.click()); await wait(300);
  await click('[data-add="tall_pantry"]');
  await shot("run_pantry_preview.png");
  await click("#rePlace");
  cabs = (await savedCabs(pid)).filter((x) => x.wall_id === FWALL.wall_id || x.cab?.run);
  const over = cabs.find((x) => x.cab.preset === "over_fridge"), pantry = cabs.find((x) => x.cab.preset === "tall_pantry");
  check("냉장고 위 수납장과 팬트리가 따로 저장된다", !!over && !!pantry, cabs.map((x) => x.cab.preset).join(","));
  // 정면도: 장 윗면 + 마감판 = 천장
  const tops = await page.evaluate(() => [...document.querySelectorAll(".el-mod")].map((g) => {
    const f = g.querySelector(".el-fill"), b = g.querySelector(".el-body");
    return { label: g.getAttribute("aria-label"), top: -Number((f || b).getAttribute("y")), fill: f ? Number(f.getAttribute("height")) : 0 };
  }));
  check("정면도: 팬트리·냉장고 위 수납장 윗면 + 마감판이 천장에 맞는다", tops.length === 2 && tops.every((t) => Math.abs(t.top - ceil) <= 1), tops.map((t) => `${t.label} ${Math.round(t.top)} (마감 ${Math.round(t.fill)})`).join(" · "));
  check("3D에도 천장 마감판이 따로 있다", (over.cab.top_fill_mm || 0) + (pantry.cab.top_fill_mm || 0) > 0, `위 수납장 ${over.cab.top_fill_mm} · 팬트리 ${pantry.cab.top_fill_mm}`);
  const sideTxt = await page.$eval(".re-side", (e) => e.textContent);
  check("창·문·작업 공간을 막지 않는다", !/창문을 가려요|문을 막아요|통로를 막아요|겹쳐요/.test(sideTxt), (sideTxt.match(/[^.]{0,30}(가려요|막아요|겹쳐요)/) || ["문제 없음"])[0]);
  await shot("run_fridge_wall.png");

  // ---- 3. 냉장고만 옮기기 ----
  const before = Object.fromEntries((await savedCabs(pid)).map((x) => [x.placement_id, JSON.stringify([x.center_xz, x.cab.outer_mm, x.cab.base_mm])]));
  const fr0 = (await project(pid)).scene_state.placements.find((x) => x.placement_id === fid);
  await tap(`.el-fr[data-fid="${fid}"]`);
  const res0 = await page.$eval(".re-props .re-results", (e) => e.textContent).catch(() => "");
  const s0 = Number(await page.$eval("#reFrPos", (e) => e.value));
  await setNum("#reFrPos", s0 - 120);
  const res1 = await page.$eval(".re-props .re-results", (e) => e.textContent).catch(() => "");
  check("냉장고를 옮기면 여유·문 결과가 다시 계산된다", res0 !== res1, res1.slice(0, 90));
  await click("#reOk");
  const after = Object.fromEntries((await savedCabs(pid)).map((x) => [x.placement_id, JSON.stringify([x.center_xz, x.cab.outer_mm, x.cab.base_mm])]));
  const fr1 = (await project(pid)).scene_state.placements.find((x) => x.placement_id === fid);
  check("냉장고만 움직이고 장 위치·크기는 그대로", JSON.stringify(before) === JSON.stringify(after) && JSON.stringify(fr0.center_xz) !== JSON.stringify(fr1.center_xz),
    `냉장고 ${fr0.center_xz.map((v) => v.toFixed(2))} → ${fr1.center_xz.map((v) => v.toFixed(2))}`);
  check("냉장고 크기는 줄이지 않는다", JSON.stringify(fr0.size_m) === JSON.stringify(fr1.size_m));
  await shot("run_fridge_moved.png");
  // 냉장고 위 공간이 모자라면: 위 수납장을 지우고 천장을 2,000 mm로 두면 추가가 거절된다
  const overMid = await page.evaluate(() => [...document.querySelectorAll(".el-mod")].find((g) => g.getAttribute("aria-label").startsWith("냉장고 위"))?.dataset.mid);
  await tap(`.el-mod[data-mid="${overMid}"]`);
  await click('[data-act="del"]');
  await page.$eval("#reCeilEdit", (b) => b.click()).catch(() => {}); await wait(300);
  await setNum("#reCeilIn", 2000);
  await tap(`.el-fr[data-fid="${fid}"]`);
  await click("#reOverAdd");
  await wait(800);
  const toast = await page.evaluate(() => document.getElementById("toast")?.textContent || document.body.innerText.match(/냉장고 위 공간이[^\n]*/)?.[0] || "");
  m = await mods();
  check("냉장고 위 공간이 모자라면 수납장을 넣지 않고 까닭을 알린다", !m.some((x) => x.label.startsWith("냉장고 위")) && /냉장고 위 공간/.test(toast), toast.slice(0, 70));
  // 천장은 다시 원래대로, 위 수납장 삭제는 저장하지 않는다
  await setNum("#reCeilIn", ceil).catch(() => {});

  // ---- 4. 필수 목록: 지우기 · 유지 · 저장 후 새로고침 ----
  // 저장 안 한 변경(위 수납장 삭제)은 버리고 닫는다
  await page.$eval("#reCancel", (b) => b.click()); await wait(400);
  if (await page.$("#reLeaveDrop")) await page.$eval("#reLeaveDrop", (b) => b.click());
  await page.waitForSelector("#runEd[hidden]", { state: "attached", timeout: 60000 }).catch(() => {}); await wait(2500);
  check("저장하지 않고 닫으면 지운 위 수납장이 남아 있다", (await savedCabs(pid)).some((x) => x.cab.preset === "over_fridge"));
  await openEditor();
  await clickWall(sinkWall.wall_id);
  const sinkMid = await page.evaluate(() => document.querySelector(".el-mod")?.dataset.mid);
  await tap(`.el-mod[data-mid="${sinkMid}"]`);
  await click('[data-act="del"]');
  miss = await missing();
  check("싱크대를 지우면 필수 목록에 다시 뜬다", miss.includes("싱크대"), miss.join(","));
  await click('[data-scope="edit"]');
  await act(() => page.$eval("#reKeepSink", (el) => { el.checked = true; el.dispatchEvent(new Event("change", { bubbles: true })); }));
  miss = await missing();
  const kept = await page.$eval(".re-results", (e) => e.textContent).catch(() => "");
  check("'기존 주방 수정' + 기존 싱크대 유지 → 싱크대는 '기존 것 유지'", !miss.includes("싱크대") && kept.includes("기존 것 유지"), miss.join(",") || "빠진 것 없음");
  await click("#reOk");
  await page.$eval("#reAddBtn", (b) => b.click()); await wait(300);
  await click('[data-add="base_drawer3"]');
  await click("#rePlace");
  await click('[data-sw="front"][data-fin="walnut"]');
  await click("#reOk");
  await shot("run_required.png");
  const snap = async () => {
    const ss = (await project(pid)).scene_state;
    return JSON.stringify({ runs: ss.cab_runs.map((r) => [r.wall_id, r.rows]), cabs: ss.placements.filter((x) => x.cab).map((x) => [x.placement_id, x.center_xz, x.cab.outer_mm, x.cab.finish, x.cab.top_fill_mm]).sort(),
      fridge: ss.placements.find((x) => x.placement_id === fid)?.center_xz, kitchen: ss.kitchen });
  };
  const s1 = await snap();
  await closeEd();
  await loaded();
  const s2 = await snap();
  check("저장 → 새로고침 후에도 순서·위치·마감·냉장고 자리·범위가 그대로", s1 === s2 && /walnut/.test(s2) && /"scope":"edit"/.test(s2));
  await openEditor();
  await clickWall(FWALL.wall_id);
  m = await mods();
  check("다시 열어도 같은 장을 그대로 불러온다 (새로 만들지 않음)", m.length === 2 && !!(await page.$(`.el-fr[data-fid="${fid}"]`)), m.map((x) => x.label).join(","));
  await shot("run_reopen.png");
  await closeEd();
  check("화면 오류 없음", errors.length === 0, errors.slice(0, 3).join(" | "));
  await browser.close();
  console.log(failed ? `\n${failed}개 실패` : "\n모두 통과");
  process.exit(failed ? 1 : 0);
})();
