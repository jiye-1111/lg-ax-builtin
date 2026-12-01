// 걸어 보기 조작감: 세운 벽에 단 문 지나가기, 부드럽게 걷고 서기, 벽을 따라 미끄러지기, 멈칫 줄이기. 서버를 켠 뒤 실행:
//   uv run lgb-api            (다른 창)
//   node tests/e2e/walk_feel.js [http://localhost:8000] [찍은 화면을 둘 폴더]
const { chromium } = require("playwright");

const BASE = process.argv[2] || "http://localhost:8000", SHOTS = process.argv[3];
const results = [];
const check = (name, ok, info = "") => {
  results.push({ name, ok: !!ok });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${info ? "  · " + info : ""}`);
};

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1100, height: 700 } });
  await ctx.addInitScript(() => { try { localStorage.setItem("lgb.tour.v1", "1"); } catch { /* 안내만 건너뛴다 */ } });
  const page = await ctx.newPage();
  page.setDefaultTimeout(20000);
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  const wait = (ms) => page.waitForTimeout(ms);
  const viewer = (fn, ...a) => page.evaluate(([f, args]) => { const v = document.getElementById("viewer").viewer; return v[f](...args); }, [fn, a]);
  const info = () => viewer("walkInfo");
  const shot = async (name) => { if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` }); };

  // 샘플 집(7.8 m × 4.2 m)을 x = 4에서 벽으로 나누고 그 벽에 문을 단다 → 방 두 개
  await page.goto(`${BASE}/#/new`);
  await page.click("[data-sample='0']");
  await page.waitForFunction(() => location.hash.startsWith("#/c/"));
  await page.waitForSelector("#lib .prod");
  const pid = await page.evaluate(() => location.hash.match(/p_\d+/)[0]);
  const room = await (await fetch(`${BASE}/api/projects/${pid}/room`)).json();
  const ys = room.walls.flatMap((w) => [w.start[1], w.end[1]]), y0 = Math.min(...ys), y1 = Math.max(...ys), depth = y1 - y0;
  const post = (body) => fetch(`${BASE}/api/projects/${pid}/placements`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) }).then((r) => r.json());
  const X = 4.0, DOOR_Y = y0 + 1.15; // 식탁 의자와 벽 쪽 수납장 사이 빈 길
  await post({ sku: "decor:wall", center_xz: [X, (y0 + y1) / 2], yaw_rad: Math.PI, snap: false, size_m: [depth, 2.4, 0.1] });
  await page.reload();
  await page.waitForSelector("#lib .prod");
  await wait(2500);
  await page.click("#walk");
  await wait(1500);

  const lite = (on) => viewer("setLite", on); // 그래픽 카드 없는 점검 환경에서도 걸음이 제 빠르기로 나오게 가볍게 그린다
  await lite(true);
  const walkEast = async (from, ms = 3000) => {
    await viewer("walkPlace", from, -Math.PI / 2, 0); // +x 쪽을 본다
    await page.keyboard.down("KeyW");
    await wait(ms);
    await page.keyboard.up("KeyW");
    await wait(400);
    return (await info()).pos;
  };
  let p = await walkEast([2.6, DOOR_Y]);
  check("문이 없으면 방 사이 벽에 막힌다", p[0] < X, `x=${p[0]}`);

  // 문을 단다
  await page.click("#walk");
  await post({ sku: "decor:door", center_xz: [X, DOOR_Y], yaw_rad: Math.PI, snap: false });
  await page.reload();
  await page.waitForSelector("#lib .prod");
  await wait(3000);
  await page.click("#walk");
  await wait(1500);
  await lite(true);
  await viewer("walkPlace", [2.3, DOOR_Y], -Math.PI / 2, 0);
  await wait(600);
  await shot("walk-door-before");
  p = await walkEast([2.3, DOOR_Y], 1300);
  await shot("walk-door-mid");
  p = await walkEast([p[0], p[2]], 2200);
  check("문을 지나 옆방으로 걸어 들어간다", p[0] > X + 0.8 && !(await info()).blocked, `x=${p[0]}`);
  await shot("walk-door-after");
  p = await walkEast([2.6, DOOR_Y + 0.3], 3200);
  check("문에 조금 비껴 걸어도 문틀에 걸리지 않고 지나간다", p[0] > X + 0.5, `x=${p[0]}`);

  // 걷기 시작·멈춤이 부드럽다: 누르자마자 최고 빠르기가 아니고, 떼고도 아주 조금 더 간다
  await viewer("walkPlace", [1.2, DOOR_Y], -Math.PI / 2, 0);
  await wait(300);
  const run = await page.evaluate(async () => {
    const v = document.getElementById("viewer").viewer, x = () => v.walkInfo().pos[0];
    const key = (type) => document.dispatchEvent(new KeyboardEvent(type, { code: "KeyW", key: "w", bubbles: true }));
    const frames = (n) => new Promise((done) => { const out = []; const f = () => { out.push([performance.now(), x()]); if (out.length < n) requestAnimationFrame(f); else done(out); }; requestAnimationFrame(f); });
    const t0 = performance.now(), xs = x();
    key("keydown");
    const go = await frames(14);
    const x0 = x();
    key("keyup");
    const stop = await frames(10);
    const speed = (a, b) => (b[1] - a[1]) / ((b[0] - a[0]) / 1000);
    return { first: speed([t0, xs], go[1]), top: speed(go[10], go[13]), coast: stop[stop.length - 1][1] - x0, after: stop[stop.length - 1][1] - stop[stop.length - 3][1] };
  });
  // 처음 빨라지는 모양은 화면이 느린 점검 환경에서는 잴 수 없다 (tests/web/walk.test.mjs의 easeVel 테스트가 본다)
  check("그 뒤에는 제 빠르기로 걷는다 (1.4 m/s)", Math.abs(run.top - 1.4) < 0.2, `${run.top.toFixed(2)} m/s`);
  check("키를 떼면 조금 밀리다 선다", run.coast > 0.005 && run.coast < 0.25 && run.after < 0.01, `${run.coast.toFixed(3)} m`);

  // 벽에 비스듬히 걸으면 벽을 따라 간다
  await viewer("walkPlace", [1.9, y1 - 0.7], (-3 * Math.PI) / 4, 0); // 안쪽 벽을 향해 비스듬히
  await page.keyboard.down("KeyW");
  await wait(2200);
  await page.keyboard.up("KeyW");
  await wait(300);
  p = (await info()).pos;
  check("벽에 비스듬히 걸으면 벽을 따라 미끄러진다", p[0] > 3.0 && !(await info()).blocked, `x=${p[0]} z=${p[2]}`);

  // 창을 떠나면 키를 뗀 것으로 본다 (혼자 계속 걷지 않는다)
  await viewer("walkPlace", [1.2, DOOR_Y], -Math.PI / 2, 0);
  await page.keyboard.down("KeyW");
  await wait(300);
  await page.evaluate(() => window.dispatchEvent(new Event("blur")));
  await wait(500);
  const c0 = (await info()).pos[0];
  await wait(500);
  check("다른 창으로 가면 걸음을 멈춘다", Math.abs((await info()).pos[0] - c0) < 0.01);
  await page.keyboard.up("KeyW");

  // 서 있을 때는 다시 그리기를 쉰다, 걷기 시작할 때 안 보이던 것까지 미리 그려 둔다
  await lite(false);
  await wait(1500);
  const r0 = await viewer("renderInfo");
  await wait(1500);
  const r1 = await viewer("renderInfo");
  // 한 장 그리는 데 오래 걸리는 점검 환경(그래픽 카드 없음)에서는 쉴 틈이 없다
  check("가만히 서 있으면 화면을 계속 다시 그리지 않는다", r1.skipped - r0.skipped >= 3 || r1.fullMs > 100, `${r1.skipped - r0.skipped}장 쉼, 한 장 ${r1.fullMs} ms`);
  check("걷기 시작할 때 안 보이는 물건까지 미리 그려 둔다", r1.warmCount >= 1, `${r1.warmCount}번`);

  check("오류 없음", errors.length === 0, errors.join(" | "));
  await browser.close();
  const bad = results.filter((r) => !r.ok).length;
  console.log(`\n${results.length - bad}/${results.length} 통과`);
  process.exit(bad ? 1 : 0);
})();
