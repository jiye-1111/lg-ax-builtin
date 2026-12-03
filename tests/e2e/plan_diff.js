// 도면과 스캔이 다를 때 점검: 도면 방이 스캔보다 30 cm 넓으면 스캔대로 먼저 맞추고,
// 3D 위 한 줄로 그 벽을 알려 '도면대로'로 되돌릴 수 있다. 서버를 켠 뒤 실행:
//   PLAN_ROOM_W=5.5 uv run python tests/e2e/plan_fit_server.py 8012   (다른 창)
//   node tests/e2e/plan_diff.js http://localhost:8012 [스크린샷 폴더]
const { chromium } = require("playwright");
const path = require("path");

const BASE = process.argv[2] || "http://localhost:8012";
const SHOTS = process.argv[3];
const ROOT = path.resolve(__dirname, "../..");
let failed = 0;
const check = (name, ok, info = "") => { if (!ok) failed += 1; console.log(`${ok ? "PASS" : "FAIL"}  ${name}${info ? "  · " + info : ""}`); };

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: SHOTS ? 2 : 1 });
  await ctx.addInitScript(() => { try { localStorage.setItem("lgb.tour.v1", "1"); } catch { /* 안내만 건너뛴다 */ } });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e.stack || e)));
  const get = (url) => page.evaluate(async (u) => (await fetch(u)).json(), url);
  const shot = async (name) => { if (SHOTS) await page.screenshot({ path: path.join(SHOTS, name) }); };

  await page.goto(BASE + "/#/");
  await page.setInputFiles("#file", path.join(ROOT, "data/samples/synthetic_room.usdz"));
  await page.click("#go");
  await page.waitForFunction(() => location.hash.startsWith("#/c/"), null, { timeout: 60000 });
  const pid = page.url().split("#/c/")[1].split("?")[0];
  await page.waitForSelector("#libTabs", { state: "attached", timeout: 60000 });
  await page.waitForTimeout(2000);
  await page.setInputFiles("#fpFile", path.join(__dirname, "out/plan_fit_plan.png"));
  await page.waitForFunction(async (p) => (await (await fetch(`/api/projects/${p}`)).json()).floorplan?.diffs, pid, { timeout: 60000 });
  // 맞추기 화면이 처음에 열리면 닫는다
  await page.waitForTimeout(1500);
  try { await page.waitForSelector("#pfClose", { state: "visible", timeout: 15000 }); await page.click("#pfClose"); } catch { /* 맞추기 화면이 안 열렸으면 그대로 */ }
  await page.keyboard.press("Escape");
  const fp = (await get(`/api/projects/${pid}`)).floorplan;
  check("벽 하나가 30 cm 달라도 도면에서 자리를 찾는다", fp.place?.found, JSON.stringify(fp.place));
  const d = (fp.diffs || []).find((x) => x.kind === "moved");
  check("다른 벽을 알린다", d && d.cm >= 25 && d.cm <= 35 && d.pick === "scan", JSON.stringify(fp.diffs));
  await page.waitForSelector("#diffBar:not([hidden])", { timeout: 15000 });
  const text = await page.textContent("#diffBar");
  check("3D 위 한 줄로 한 문장", /도면보다 \d+cm (안쪽|바깥쪽)에 있어요/.test(text) && text.includes("스캔대로 맞췄어요"), text);
  await page.waitForTimeout(2500);
  await shot("1-diff-bar.png");
  const before = (await get(`/api/projects/${pid}/room`)).walls.find((w) => w.wall_id === d.wall_id);
  await page.click('#diffBar [data-pick="plan"]');
  await page.waitForFunction(() => document.getElementById("diffBar").hidden, null, { timeout: 30000 });
  const after = (await get(`/api/projects/${pid}/room`)).walls.find((w) => w.wall_id === d.wall_id);
  const moved = Math.hypot(after.start[0] - before.start[0], after.start[1] - before.start[1]);
  check("도면대로를 누르면 그 벽이 도면 자리로", Math.abs(moved - d.cm / 100) < 0.03, moved.toFixed(3));
  const fp2 = (await get(`/api/projects/${pid}`)).floorplan;
  check("고른 벽은 다시 묻지 않는다", fp2.diffs.every((x) => x.asked), JSON.stringify(fp2.diffs));
  await page.waitForTimeout(2000);
  await shot("2-plan-kept.png");

  // 도면에만 있는 벽 앞에 놓은 가전은 확인 필요
  const room = await get(`/api/projects/${pid}/room`);
  const only = room.walls.find((w) => w.seen_m && w.seen_m[1] - w.seen_m[0] < 0.01 && Math.hypot(w.end[0] - w.start[0], w.end[1] - w.start[1]) > 2);
  check("스캔이 못 본 도면 벽이 있다", !!only);
  const cat = await get("/api/catalog");
  const list = Array.isArray(cat) ? cat : cat.products;
  const fr = list.find((p) => p.category === "air_purifier" && p.product_dims_mm?.w) || list.find((p) => p.product_dims_mm?.w && p.install_type === "freestanding");
  const [ax, az] = only.start, [bx, bz] = only.end, L = Math.hypot(bx - ax, bz - az);
  const ux = (bx - ax) / L, uz = (bz - az) / L;
  // 벽 가운데에서 집 안쪽(왼쪽 법선 또는 오른쪽 법선 가운데 집 가운데 쪽)으로 40 cm
  const xs = room.walls.flatMap((w) => [w.start[0], w.end[0]]), zs = room.walls.flatMap((w) => [w.start[1], w.end[1]]);
  const cx = (Math.min(...xs) + Math.max(...xs)) / 2, cz = (Math.min(...zs) + Math.max(...zs)) / 2;
  let nx = -uz, nz = ux;
  const mx = (ax + bx) / 2, mz = (az + bz) / 2;
  if ((cx - mx) * nx + (cz - mz) * nz < 0) { nx = -nx; nz = -nz; }
  const res = await page.evaluate(async ([p, body]) => (await fetch(`/api/projects/${p}/placements`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })).json(),
    [pid, { sku: fr.sku, center_xz: [mx + nx * 0.45, mz + nz * 0.45], yaw_rad: Math.atan2(nx, nz), snap: false }]);
  const pl = (res.scene_state?.placements || []).find((x) => x.sku === fr.sku);
  check("도면에만 있는 벽 앞은 확인 필요", pl && pl.reasons.some((r) => r.code === "plan_only"), JSON.stringify(pl?.reasons));
  await page.evaluate(() => location.reload());
  await page.waitForSelector("#chkBox .chk-head.need", { state: "attached", timeout: 30000 });
  check("오른쪽에 확인이 필요한 제품으로 보인다", (await page.textContent("#chkBox")).includes("도면 값"));
  await page.waitForTimeout(2500);
  await shot("3-need-check.png");
  check("화면 오류 없음", !errors.length, errors.join(" | "));
  await browser.close();
  console.log(failed ? `${failed}개 실패` : "모두 통과");
  process.exit(failed ? 1 : 0);
})();
