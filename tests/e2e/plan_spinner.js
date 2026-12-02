// 도면 치수로 맞출 때 예상 시간 문구 대신 도는 원이 뜨는지 본다. 서버를 켠 뒤 실행:
//   uv run lgb-api            (다른 창)
//   node tests/e2e/plan_spinner.js <도면 그림> [http://localhost:8000] [스크린샷 폴더]
// 도면 읽기는 AI 키가 없어도 되게 응답을 가로채서 몇 초 늦게 돌려준다.
const { chromium } = require("playwright");
const path = require("path");

const PLAN = process.argv[2];
const BASE = process.argv[3] || "http://localhost:8000";
const SHOTS = process.argv[4];
const ROOT = path.resolve(__dirname, "../..");
let failed = 0;
const check = (name, ok, info = "") => { if (!ok) failed += 1; console.log(`${ok ? "PASS" : "FAIL"}  ${name}${info ? "  · " + info : ""}`); };
const NO_TIME = /\d+\s*(초|분)\s*쯤|걸려요/;

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: SHOTS ? 2 : 1 });
  await ctx.addInitScript(() => { try { localStorage.setItem("lgb.tour.v1", "1"); } catch { /* 안내만 건너뛴다 */ } });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e.stack || e)));
  let release;
  await page.route(/\/api\/projects\/[^/]+\/floorplan$/, async (route) => {
    await new Promise((r) => { release = r; });
    await route.fulfill({ status: 201, contentType: "application/json", body: JSON.stringify({ floorplan: { applied: { walls: [] } } }) });
  });

  await page.goto(BASE + "/#/");
  await page.setInputFiles("#file", path.join(ROOT, "data/samples/synthetic_room.usdz"));
  await page.setInputFiles("#fp", PLAN);
  await page.click("#go");
  await page.waitForFunction(() => document.querySelector("#go")?.textContent.includes("도면 치수로 맞추는 중"), null, { timeout: 60000 });
  const go = await page.evaluate(() => {
    const b = document.querySelector("#go"), s = b.querySelector(".spin");
    const cs = s && getComputedStyle(s);
    return { text: b.textContent, spin: !!s, anim: cs?.animationName, top: cs?.borderTopColor, opacity: getComputedStyle(b).opacity };
  });
  check("도면 치수로 맞추는 동안 버튼에 도는 원이 있다", go.spin && go.anim === "spin", JSON.stringify(go));
  check("예상 시간 문구가 없다", !NO_TIME.test(go.text), go.text);
  check("기다리는 동안 버튼이 흐려지지 않는다", go.opacity === "1", go.opacity);
  if (SHOTS) await page.locator("#go").screenshot({ path: path.join(SHOTS, "go-spinner.png") });
  if (SHOTS) { await page.mouse.move(5, 5); await page.locator("#go").locator("xpath=../..").screenshot({ path: path.join(SHOTS, "upload-card.png") }); }
  release();
  await page.waitForFunction(() => location.hash.startsWith("#/c/"), null, { timeout: 30000 });

  check("집 화면으로 넘어간다", page.url().includes("#/c/"));

  // 집 화면에서 도면을 올릴 때: 읽는 동안 화면이 새로 그려져도(자동 저장 등) 도는 원이 남아 있어야 한다
  await page.unroute(/\/api\/projects\/[^/]+\/floorplan$/);
  await page.route(/\/api\/projects\/[^/]+\/floorplan$/, async (route) => {
    await new Promise((r) => { release = r; });
    await route.fulfill({ status: 201, contentType: "application/json", body: JSON.stringify({ floorplan: { applied: { walls: [] } } }) });
  });
  await page.waitForSelector("#fpBox #fpFile", { state: "attached", timeout: 60000 });
  await page.setInputFiles("#fpBox #fpFile", PLAN);
  await page.waitForTimeout(300);
  const pid = page.url().split("#/c/")[1].split("?")[0];
  const redrawn = await page.evaluate(async (p) => {
    const { floorplanBox } = await import("./js/pages.js");
    const box = document.getElementById("fpBox");
    floorplanBox(box, p, { floorplan: { name: "a.png", content_type: "image/png" }, scan: {} }, () => {});
    return { text: box.innerText.trim(), spin: !!box.querySelector(".spin") };
  }, pid);
  check("집 화면: 읽는 동안 다시 그려도 도는 원이 남는다", redrawn.spin && redrawn.text === "도면을 읽는 중", JSON.stringify(redrawn));
  check("집 화면: 예상 시간 문구가 없다", !NO_TIME.test(redrawn.text), redrawn.text);
  release();
  await page.waitForFunction(() => !document.querySelector("#fpBox .spin"), null, { timeout: 30000 });
  check("다 읽으면 도는 원이 사라진다", true);
  check("화면 오류 없음", errors.length === 0, errors.join(" | "));
  await browser.close();
  process.exit(failed ? 1 : 0);
})();
