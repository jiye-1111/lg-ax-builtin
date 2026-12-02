// 보이는 자리 = 놓이는 자리 점검: 들고 옮기는 동안 물건이 바닥에 붙어 있고, 놓으면 보던 그 자리에 놓인다
//   uv run lgb-api            (다른 창)
//   node tests/e2e/hold_settle.js [http://localhost:8000] [스크린샷 폴더]
// 1) 냉장고를 끄는 동안 바닥에서 뜨지 않는다 (전에는 12 cm 떠 있어서 비스듬히 보면 다른 자리처럼 보였다)
// 2) 놓은 자리가 끄는 동안 보이던 자리와 같다
// 3) 소품(화분)을 들고 벽 가까이에서 누르면 보이던 자리 그대로 놓인다 (전에는 서버가 다시 벽에 붙였다)
const { chromium } = require("playwright");
const path = require("path");

const BASE = process.argv[2] || "http://localhost:8000";
const SHOTS = process.argv[3] || "";
const ROOT = path.resolve(__dirname, "../..");
const FRIDGE = "G646GBB031";
let failed = 0;
const check = (name, ok, info = "") => { if (!ok) failed += 1; console.log(`${ok ? "PASS" : "FAIL"}  ${name}${info ? "  · " + info : ""}`); };

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: SHOTS ? 2 : 1 });
  await ctx.addInitScript(() => { try { localStorage.setItem("lgb.tour.v1", "1"); } catch { /* 안내만 건너뛴다 */ } });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e.stack || e)));
  const api = (url, body, method = "POST") => page.evaluate(async ([u, b, m]) =>
    (await fetch(u, { method: m, headers: { "Content-Type": "application/json" }, body: b ? JSON.stringify(b) : undefined })).json(), [url, body, method]);
  const viewer = (fn, arg) => page.evaluate(([f, a]) => new Function("v", "a", `return (${f})(v, a)`)(document.getElementById("viewer").viewer, a), [fn.toString(), arg]);
  const toScreen = (c, y = 0) => viewer((v, a) => v.toScreen(a[0], a[1]), [c, y]);
  const until = async (fn, ms = 25000) => { for (const t0 = Date.now(); Date.now() - t0 < ms;) { if (await fn()) return true; await page.waitForTimeout(500); } return false; };
  const picked = () => page.evaluate(() => !document.getElementById("actBar").hidden);

  await page.goto(BASE + "/#/");
  await page.setInputFiles("#file", path.join(ROOT, "data/samples/ugscan_2026-11-18.usdz"));
  await page.click("#go");
  await page.waitForFunction(() => location.hash.startsWith("#/c/"), null, { timeout: 60000 });
  const pid = page.url().split("#/c/")[1].split("?")[0];
  const room = await api(`/api/projects/${pid}/room`, null, "GET");
  await api(`/api/projects/${pid}/objects/hidden`, { hidden: true, object_ids: room.objects.map((o) => o.object_id) }, "PUT"); // 빈 방에서
  const pts = room.walls.flatMap((w) => [w.start, w.end]);
  const mid = [pts.reduce((a, p) => a + p[0], 0) / pts.length, pts.reduce((a, p) => a + p[1], 0) / pts.length];
  const fr = (await api(`/api/projects/${pid}/placements`, { sku: FRIDGE, center_xz: mid, yaw_rad: Math.PI / 2, snap: false })).placement;
  const get = async (id) => (await api(`/api/projects/${pid}`, null, "GET")).scene_state.placements.find((q) => q.placement_id === id);
  await page.reload();
  await page.waitForFunction(() => !!document.querySelector("#lib [data-sku]"), null, { timeout: 60000 });
  await until(() => page.evaluate(() => document.getElementById("viewer").viewer.stats().products > 0));
  // 비스듬히 내려다보는 시점 (뜬 물건이 다른 자리처럼 보이는 각도)
  await viewer((v, m) => v.setCamera({ pos: [m[0], 3.4, m[1] + 4.2], target: [m[0], 0, m[1]] }), mid);
  await page.waitForTimeout(2500);

  // 1·2) 냉장고 끌기
  for (let i = 0; i < 10 && !(await picked()); i++) { await page.mouse.click(...(await toScreen(mid, 1.0))); await page.waitForTimeout(700); }
  check("냉장고가 골라진다", await picked());
  const from = await toScreen(mid, 1.0), to = await toScreen([mid[0] + 0.8, mid[1] + 0.4], 1.0);
  await page.mouse.move(...from); await page.mouse.down();
  for (let i = 1; i <= 12; i++) { await page.mouse.move(from[0] + ((to[0] - from[0]) * i) / 12, from[1] + ((to[1] - from[1]) * i) / 12); await page.waitForTimeout(40); }
  await page.waitForTimeout(800); // 들어 올리는 효과가 있으면 다 올라갈 시간
  const h = await viewer((v) => v.held());
  check("들고 있다", !!h && h.id === fr.placement_id);
  check("끄는 동안 바닥에 붙어 있다", h && Math.abs(h.y) < 1e-3, `높이 ${h && h.y.toFixed(3)} m`);
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, "1202-hold-on-floor.png") });
  await page.mouse.up(); await page.waitForTimeout(2500);
  const x = await get(fr.placement_id);
  const moved = Math.hypot(x.center_xz[0] - h.xz[0], x.center_xz[1] - h.xz[1]);
  check("보이던 자리에 그대로 놓인다", moved < 0.002, `차이 ${(moved * 100).toFixed(1)} cm`);
  check("바닥 높이 그대로", !(x.base_m > 0), `base ${x.base_m}`);
  await page.keyboard.press("Escape"); await page.waitForTimeout(800);

  // 3) 화분: 벽에서 45 cm 안쪽을 가리키고 누르기
  const w = room.walls.reduce((a, b) => (Math.hypot(b.end[0] - b.start[0], b.end[1] - b.start[1]) > Math.hypot(a.end[0] - a.start[0], a.end[1] - a.start[1]) ? b : a));
  const wm = [(w.start[0] + w.end[0]) / 2, (w.start[1] + w.end[1]) / 2];
  const toMid = [mid[0] - wm[0], mid[1] - wm[1]], n = Math.hypot(...toMid);
  const r5 = (v) => Math.round(v / 0.05) * 0.05;
  const target = [r5(wm[0] + (toMid[0] / n) * 0.45), r5(wm[1] + (toMid[1] / n) * 0.45)];
  await viewer((v, t) => v.setCamera({ pos: [t[0] + 0.3, 4.0, t[1] + 2.5], target: [t[0], 0, t[1]] }), target);
  await page.waitForTimeout(2000);
  await page.click('#libTabs [data-tab="decor"]'); await page.waitForTimeout(500);
  const before = new Set((await api(`/api/projects/${pid}`, null, "GET")).scene_state.placements.map((q) => q.placement_id));
  await page.click('[data-decor="decor:plant"]'); await page.waitForTimeout(500);
  const at = await toScreen(target, 0);
  await page.mouse.move(at[0] - 20, at[1] - 10); await page.waitForTimeout(300);
  await page.mouse.move(...at, { steps: 4 }); await page.waitForTimeout(1500);
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, "1202-plant-ghost.png") });
  await page.mouse.click(...at); await page.waitForTimeout(2500);
  const plant = (await api(`/api/projects/${pid}`, null, "GET")).scene_state.placements.find((q) => !before.has(q.placement_id) && q.sku === "decor:plant");
  check("화분이 놓였다", !!plant);
  const off = plant ? Math.hypot(plant.center_xz[0] - target[0], plant.center_xz[1] - target[1]) : 9;
  check("화분이 가리킨 자리 그대로 놓인다 (벽으로 끌려가지 않는다)", off < 0.03, `차이 ${(off * 100).toFixed(1)} cm`);

  check("화면 오류 없음", errors.length === 0, errors.slice(0, 2).join(" | "));
  await browser.close();
  console.log(failed ? `\n${failed}개 실패` : "\n모두 통과");
  process.exit(failed ? 1 : 0);
})();
