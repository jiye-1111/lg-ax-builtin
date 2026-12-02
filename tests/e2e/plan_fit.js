// 도면에 맞추기 점검: 스캔한 집에 집 전체 도면을 올리면 스캔한 곳을 찾아 벽 길이를 바로잡고,
// '도면에 맞추기'에서 빨간 평면을 끌어 옮기면 그 자리로 다시 맞춘다. 서버를 켠 뒤 실행:
//   uv run python tests/e2e/plan_fit_server.py 8011   (다른 창, AI 대신 정해 둔 도면 읽기)
//   node tests/e2e/plan_fit.js http://localhost:8011 [스크린샷 폴더]
const { chromium } = require("playwright");
const path = require("path");

const BASE = process.argv[2] || "http://localhost:8011";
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
  const openExtra = async () => {
    if (await page.isVisible("#extraPop")) return;
    for (const sel of ["#extraBtn", "#extraBtn2"]) if (await page.isVisible(sel)) { await page.click(sel); return; }
  };
  const shot = async (name) => { if (SHOTS) await page.screenshot({ path: path.join(SHOTS, name) }); };

  await page.goto(BASE + "/#/");
  await page.setInputFiles("#file", path.join(ROOT, "data/samples/synthetic_room.usdz"));
  await page.click("#go");
  await page.waitForFunction(() => location.hash.startsWith("#/c/"), null, { timeout: 60000 });
  const pid = page.url().split("#/c/")[1].split("?")[0];
  await page.waitForSelector("#libTabs", { state: "attached", timeout: 60000 });
  await page.waitForTimeout(3000);

  // 도면·실측 창에서 도면 올리기
  // 데스크톱 웹에서는 도면·실측 창이 감춰져 있어 파일 칸에 바로 넣는다 (앱에서는 창에서 올린다)
  await page.setInputFiles("#fpFile", path.join(__dirname, "out/plan_fit_plan.png"));
  await page.waitForSelector("#fpFit", { state: "attached", timeout: 60000 });
  const fp = (await get(`/api/projects/${pid}`)).floorplan;
  check("올리면 스캔한 곳을 도면에서 찾는다", fp.place?.found && fp.place.auto, JSON.stringify(fp.place));
  const room = await get(`/api/projects/${pid}/room`);
  const w1 = room.walls.find((w) => w.wall_id === "w1");
  check("겹친 도면 벽에 맞춰 길이를 바로잡는다", Math.abs((w1.measured?.length_m || 0) - 5.23) < 0.006, JSON.stringify(w1.measured));
  check("3D는 스캔한 방 그대로", room.walls.length === 4);
  const d1 = room.openings.find((o) => o.opening_id === "d1");
  check("문을 도면 자리로 옮긴다", fp.applied.openings.includes("d1") && Math.abs(d1.width_m - 0.9) < 1e-6, JSON.stringify(d1));
  check("스캔이 놓친 창을 도면대로 단다", fp.applied.added.length === 1 && room.openings.some((o) => o.opening_id === fp.applied.added[0] && o.type === "window"));
  await page.waitForSelector(".pf .pf-hit", { timeout: 30000 });
  check("도면을 처음 붙이면 맞추기 화면이 바로 열린다", await page.isVisible(".pf-stage svg"));
  check("도면 문·창도 보인다", (await page.locator(".pf-op").count()) === 2);
  await shot("0-start-open.png");
  await page.click("#pfClose");
  await page.waitForSelector("#planFitBtn:not([hidden])");
  check("도구 줄에 '도면 맞추기'가 생긴다", await page.isVisible("#planFitBtn"));
  const say = await page.textContent("#fpBox");
  check("결과를 한 문장으로", /스캔한 자리를 도면에 맞추고 벽 \d곳과 문·창 \d곳을 도면 치수로 바로잡고 스캔에 없던 문·창 1곳을 달았어요/.test(say), say.trim().slice(0, 120));
  await shot("1-uploaded.png");

  await page.click("#planFitBtn");
  await page.waitForSelector(".pf .pf-hit");
  check("겹쳐 보기 화면이 열린다", await page.isVisible(".pf-stage svg"));
  check("도면 그림이 밑에 깔린다", await page.locator(".pf-img").count() === 1);
  check("치수가 적힌 도면이면 크기 손잡이는 없다", await page.locator(".pf-scl").count() === 0);
  const inPlace = await page.evaluate(() => {
    const s = document.querySelector(".pf-scan").getBoundingClientRect(), st = document.querySelector(".pf-stage").getBoundingClientRect();
    return s.left >= st.left && s.right <= st.right && s.top >= st.top && s.bottom <= st.bottom;
  });
  check("스캔 평면이 화면 안에 보인다", inPlace);
  await shot("2-fit-open.png");

  // 빨간 평면을 끌어 옆방으로 옮긴다
  const hit = await page.locator(".pf-hit").boundingBox();
  const cx = hit.x + hit.width / 2, cy = hit.y + hit.height / 2;
  await page.mouse.move(cx, cy);
  await page.mouse.down();
  await page.mouse.move(cx + 120, cy - 60, { steps: 8 });
  await page.mouse.up();
  check("끌면 안내 문장이 바뀐다", /이 자리로 맞추기/.test(await page.textContent("#pfSay")));
  // 지예: 옮기려고 누르면 큰 검정 테두리가 생겨 도면을 가린다 (눌러서 잡은 것에 포커스 테두리가 그려지면 안 된다)
  const ring = await page.evaluate(() => { const a = document.activeElement, cs = getComputedStyle(a);
    return { el: a.getAttribute("class") || a.tagName, outline: cs.outlineStyle, width: cs.outlineWidth }; });
  check("눌러서 옮겨도 검정 테두리가 생기지 않는다", ring.outline === "none" || ring.width === "0px", JSON.stringify(ring));
  await shot("3-dragged.png");
  // 돌리기 손잡이
  const rh = await page.locator(".pf-rot").boundingBox();
  await page.mouse.move(rh.x + rh.width / 2, rh.y + rh.height / 2);
  await page.mouse.down();
  await page.mouse.move(rh.x + 160, rh.y + 140, { steps: 10 });
  await page.mouse.up();
  const t = await page.getAttribute(".pf-scan", "transform");
  check("돌리기 손잡이로 돌아간다", /matrix/.test(t || ""), t);
  await page.click("#pfSave");
  await page.waitForSelector(".pf", { state: "detached" });
  const moved = (await get(`/api/projects/${pid}`)).floorplan.place;
  check("사람이 놓은 자리를 저장한다", moved.auto === false && Math.abs(moved.tx - fp.place.tx) + Math.abs(moved.ty - fp.place.ty) > 0.5, JSON.stringify(moved));

  // 다시 자동으로
  await page.click("#planFitBtn");
  await page.waitForSelector(".pf .pf-hit");
  await page.click("#pfAuto");
  await page.waitForFunction(() => /찾았어요/.test(document.getElementById("pfSay")?.textContent || ""), null, { timeout: 30000 });
  const back = (await get(`/api/projects/${pid}`)).floorplan.place;
  check("자동으로 찾기는 처음 찾은 자리로 돌아간다", back.auto && Math.abs(back.tx - fp.place.tx) < 0.03 && Math.abs(back.ty - fp.place.ty) < 0.03, JSON.stringify(back));
  await shot("4-auto-again.png");
  await page.keyboard.press("Escape");
  check("Esc로 닫힌다", (await page.locator(".pf").count()) === 0);

  // 폰 폭
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(500);
  const phoneBtn = (await page.isVisible("#planFitBtn")) ? "#planFitBtn" : null;
  if (!phoneBtn) { await openExtra(); }
  const fitSel = phoneBtn || "#fpFit";
  if (await page.isVisible(fitSel)) {
    await page.click(fitSel);
    await page.waitForSelector(".pf .pf-hit");
    const over = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
    check("폰 폭에서 가로로 넘치지 않는다", !over);
    await shot("5-phone.png");
  }
  check("화면 오류 없음", errors.length === 0, errors.join(" | ").slice(0, 300));
  await browser.close();
  console.log(failed ? `${failed}개 실패` : "모두 통과");
  process.exit(failed ? 1 : 0);
})();
