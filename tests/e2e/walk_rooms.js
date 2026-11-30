// 걸어 보기에서 방 사이로 넘어가는지 점검. 문 있는 집을 먼저 만들고 서버를 켠 뒤 실행:
//   uv run python tests/e2e/make_rooms_home.py      → p_xxx 토큰
//   uv run lgb-api                                   (다른 창)
//   node tests/e2e/walk_rooms.js http://localhost:8000 p_xxx 토큰 [스크린샷 폴더]
const { chromium } = require("playwright");

const [BASE = "http://localhost:8000", PID, TOKEN, SHOTS] = process.argv.slice(2);
const results = [];
const check = (name, ok, info = "") => {
  results.push({ name, ok: !!ok });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${info ? "  · " + info : ""}`);
};

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  await ctx.addInitScript(() => { try { localStorage.setItem("lgb.tour.v1", "1"); } catch { /* 안내만 건너뛴다 */ } });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  const wait = (ms) => page.waitForTimeout(ms);
  const V = "document.getElementById('viewer').viewer";
  const info = () => page.evaluate(`${V}.walkInfo()`);
  const place = (x, z, yaw) => page.evaluate(`${V}.walkPlace([${x}, ${z}], ${yaw}, -0.05)`);
  const hold = async (key, ms) => { await page.keyboard.down(key); await wait(ms); await page.keyboard.up(key); await wait(200); };
  const shot = async (name) => { if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` }); };

  await page.goto(`${BASE}/#/c/${PID}?t=${TOKEN}`);
  await page.waitForSelector("#lib .prod");
  await wait(2500);
  await page.click("#walk");
  await wait(1500);

  // 거실(x < 5)에서 위쪽 방(x > 5, z < 3) 문(z 1.0~1.9)을 보고 W로 걷는다. yaw -90° = +x를 본다
  await place(2.2, 1.45, -Math.PI / 2);
  await wait(1200);
  await shot("0-door-shut-far");
  await place(3.6, 1.45, -Math.PI / 2);
  await wait(1200);
  await shot("1-door-open-near");
  await hold("KeyW", 2600);
  let p = (await info()).pos;
  check("W로 문을 지나 위쪽 방에 들어간다", p[0] > 5.4 && p[2] < 3, JSON.stringify(p));
  await shot("2-in-room");
  await place(6.5, 1.45, Math.PI / 2); // 방 안에서 거실 쪽을 돌아본다
  await wait(1200);
  await shot("2b-look-back");

  // 문보다 한참 아래에서 비스듬히 걸어도 문틀을 따라 들어간다
  await place(3.8, 2.4, -Math.PI / 2 + 0.35); // +x로 가면서 문 쪽(-z)으로 비스듬히 (열린 문짝 반대쪽에서)
  await hold("KeyW", 3500);
  p = (await info()).pos;
  check("비스듬히 걸어도 문틀에 걸려 멈추지 않는다", p[0] > 5.3, JSON.stringify(p));

  // 문 없는 칸막이 벽은 그대로 막는다
  await place(3.8, 2.6, -Math.PI / 2);
  await hold("KeyW", 2500);
  p = (await info()).pos;
  check("문 없는 벽은 못 지나간다", p[0] < 5 && !(await info()).blocked, JSON.stringify(p));

  // 아래쪽 방 문 (z 4.2~5.1)도 같은 규칙으로 열리고 지나간다
  await place(3.4, 4.65, -Math.PI / 2);
  await wait(300);
  await hold("KeyW", 900);
  await wait(900);
  await shot("4-lower-door");
  await hold("KeyW", 2000);
  p = (await info()).pos;
  check("아래쪽 방에도 들어간다", p[0] > 5.4 && p[2] > 3, JSON.stringify(p));

  // 아래쪽 방(z > 3)으로: 작은 도면을 누르면 길을 찾아 걸어간다 (문으로 돌아 들어감)
  await place(2.5, 3.0, 0);
  await page.evaluate(`${V}.walkStop()`);
  const r = await page.evaluate(() => {
    const svg = document.querySelector("#minimap svg") || document.querySelector("#minimap");
    return svg.getBoundingClientRect().toJSON();
  });
  check("작은 도면이 보인다", r.width > 50, JSON.stringify(r));
  await shot("3-before-minimap");
  console.log(errors.length ? `페이지 오류: ${errors.join(" | ")}` : "페이지 오류 없음");
  await browser.close();
  const bad = results.filter((x) => !x.ok).length;
  console.log(`${results.length - bad}/${results.length} 통과`);
  process.exit(bad || errors.length ? 1 : 0);
})();
