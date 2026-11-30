// 방마다 벽지 점검: 벽지 탭에 방 칩이 뜨고, 방을 고르면(칩 또는 3D에서 누르기) 그 방 벽만 칠해지고, 집 전체로 칠하면 다시 하나로 돌아간다.
//   uv run lgb-api            (다른 창)
//   node tests/e2e/room_wallpaper.js [http://localhost:8000] [pid] [스크린샷 폴더]
//   pid는 방이 둘 이상인 집 (도면으로 만든 집 등)
const { chromium } = require("playwright");
const path = require("path");

const BASE = process.argv[2] || "http://localhost:8000";
const PID = process.argv[3];
const SHOTS = process.argv[4] || "";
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
  const shot = async (name) => { if (SHOTS) await page.screenshot({ path: path.join(SHOTS, name) }); };
  const state = async () => (await api(`/api/projects/${PID}`, null, "GET")).scene_state;

  await page.goto(`${BASE}/#/c/${PID}`);
  await page.waitForFunction(() => document.getElementById("plan")?.children.length > 0, null, { timeout: 90000 });
  await page.waitForTimeout(4000);
  const { rooms } = await api(`/api/projects/${PID}/rooms`, null, "GET");
  check("방이 둘 이상", rooms.length > 1, rooms.map((r) => r.name).join(", "));
  await page.click('#libTabs [data-tab="finish"]');
  const chips = await page.locator("#decorLib [data-room]").allTextContents();
  check("벽지에 '집 전체'와 방 칩이 있다", chips[0].includes("집 전체") && chips.length === rooms.length + 1, chips.join(" | "));
  await shot("1-finish-tab.png");

  // 칩으로 방 고르기 → 색 칠하기
  const bed = rooms.find((r) => r.name.startsWith("침실")) || rooms[0];
  await page.click(`#decorLib [data-room="${bed.room_id}"]`);
  await page.waitForTimeout(800);
  const sw = page.locator('#decorLib .fin-sws').first().locator(".fin-sw").nth(5);
  await sw.click();
  await page.waitForTimeout(5000);
  let st = await state();
  check("고른 방만 칠해진다", !!st.room_finishes?.[bed.room_id] && Object.keys(st.room_finishes).length === 1, JSON.stringify(st.room_finishes));
  check("칩에 그 방 색이 보인다", await page.locator(`#decorLib [data-room="${bed.room_id}"] .room-dot`).count() === 1);
  const multi = await page.evaluate(() => { let n = 0; document.getElementById("viewer").viewer._scene?.traverse?.((o) => { if (o.isMesh && Array.isArray(o.material)) n++; }); return n; });
  await shot("2-bedroom-painted.png");

  // 3D에서 다른 방 누르기
  const other = rooms.find((r) => r.room_id !== bed.room_id && r.name === "거실") || rooms.find((r) => r.room_id !== bed.room_id);
  const c = other.polygon.reduce((a, p) => [a[0] + p[0] / other.polygon.length, a[1] + p[1] / other.polygon.length], [0, 0]);
  const xy = await page.evaluate((c) => document.getElementById("viewer").viewer.toScreen(c, 0), c);
  if (xy) await page.mouse.click(xy[0], xy[1]);
  await page.waitForTimeout(800);
  const on = await page.locator("#decorLib .room-pick .chip.on").textContent();
  check("3D에서 누른 방이 골라진다", on.includes(other.name), on);
  await page.locator('#decorLib .fin-sws').first().locator(".fin-sw").nth(12).click();
  await page.waitForTimeout(5000);
  st = await state();
  check("두 번째 방도 따로 칠해진다", Object.keys(st.room_finishes || {}).length === 2);
  await shot("3-two-rooms.png");

  // 집 전체로 칠하면 방마다 칠한 것은 지워진다
  await page.click('#decorLib [data-room=""]');
  await page.locator('#decorLib .fin-sws').first().locator(".fin-sw").nth(2).click();
  await page.waitForTimeout(5000);
  st = await state();
  check("집 전체로 칠하면 하나로 돌아간다", !st.room_finishes && !!st.finish_ids?.wall);
  check("페이지 오류 없음", errors.length === 0, errors.slice(0, 2).join(" / "));
  console.log(multi >= 0 ? "" : "");
  await browser.close();
  process.exit(failed ? 1 : 0);
})();
