// 하우니로 시작 → 여러 모델 고르기 → 가격·비교안 → 빌트인 미리 보기 → 이 안 적용 (실제 화면에서)
//   uv run lgb-api            (다른 창)
//   node tests/e2e/hauni_kitchen.js [http://localhost:8000]
// 1) 첫 화면 '최근에 만든 집'의 '하우니로 시작' → 편집기가 열리고 하우니가 무엇을 들일지 묻는다
// 2) 냉장고·인덕션 → 후보 카드에서 냉장고 2개·인덕션 2개를 고른다 → 비교안 4개
// 3) 새로 고쳐도 비교안 4개가 그대로 (다른 비교안 펼치기 포함)
// 4) 미리 보기는 저장하지 않고, '이 안 적용'해야 장·가전이 저장된다. 적용 뒤 장 하나를 옮길 수 있다
const { chromium } = require("playwright");
const path = require("path");

const BASE = process.argv[2] || "http://localhost:8000";
const ROOT = path.resolve(__dirname, "../..");
const SHOT = process.env.SHOT_DIR || "";
let failed = 0;
const check = (name, ok, info = "") => { if (!ok) failed += 1; console.log(`${ok ? "PASS" : "FAIL"}  ${name}${info ? "  · " + info : ""}`); };
const A = "G646GBB341", B = "G646GBB031";

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  await ctx.addInitScript(() => { try { localStorage.setItem("lgb.tour.v1", "1"); } catch { /* 안내만 건너뛴다 */ } });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e.stack || e).split("\n").slice(0, 3).join(" ")));
  const api = (url, body, method = "POST") => page.evaluate(async ([u, b, m]) =>
    (await fetch(u, { method: m, headers: { "Content-Type": "application/json" }, body: b ? JSON.stringify(b) : undefined })).json(), [url, body, method]);
  const shot = async (n) => { if (SHOT) await page.screenshot({ path: path.join(SHOT, `${n}.png`) }); };

  // 집을 하나 만들고 첫 화면으로 돌아온다
  await page.goto(BASE + "/#/");
  await page.setInputFiles("#file", path.join(ROOT, "data/samples/ugscan_2026-11-18.usdz"));
  await page.click("#go");
  await page.waitForFunction(() => location.hash.startsWith("#/c/"), null, { timeout: 60000 });
  const pid = page.url().split("#/c/")[1].split("?")[0];
  await page.waitForSelector("#libTabs", { state: "attached", timeout: 60000 });
  // 집을 다 열어야 '최근에 만든 집'에 남는다
  await page.waitForFunction((id) => (localStorage.getItem("lgb.homes") || "").includes(id), pid, { timeout: 60000 });
  await page.goto(BASE + "/#/new"); // 연 집이 있으면 첫 화면은 '새로 만들기'에서 (#/는 마지막 집으로 간다)
  await page.waitForSelector("#hauniStart:not([hidden])", { timeout: 30000 });
  check("카드에는 하우니 버튼이 없다", (await page.locator(".proj .proj-hauni").count()) === 0);
  await shot("k1-home");
  await page.click("#hauniStart");
  if (await page.locator(".recent.picking").count()) { // 집이 여럿이면 고르기
    check("고르기 안내가 뜬다", await page.locator("#pickNote").isVisible());
    await shot("k1-pick");
    await page.click(`.proj > a[data-pid="${pid}"]`);
  }
  await page.waitForSelector(".msg.kit [data-need]", { timeout: 60000 });
  check("첫 화면 '하우니로 시작' → 하우니가 무엇을 들일지 묻는다", await page.isVisible("#botPanel"));
  check("주소에서 start를 지운다 (새로 고침해도 다시 묻지 않게)", !page.url().includes("start=hauni"));
  await shot("k2-ask");

  await page.click('[data-need="refrigerator"]');
  await page.click('[data-need="cooktop"]');
  await page.click("[data-need-go]");
  await page.waitForSelector(".kit-cand", { timeout: 30000 });
  const cards = await page.$$eval(".kit-cand", (bs) => bs.map((b) => ({ slot: b.dataset.slot, sku: b.dataset.sku })));
  check("품목마다 실제 카탈로그 후보 카드", new Set(cards.map((c) => c.slot)).size === 2, `${cards.length}장`);
  const tops = (slot) => cards.filter((c) => c.slot === slot).map((c) => c.sku);
  const [X, Y] = tops("cooktop");
  for (const sku of [A, B]) {
    await page.click(`.kit-cand[data-sku="${sku}"]`);
    await page.waitForSelector(`.kit-cand[data-sku="${sku}"][aria-pressed="true"]`);
  }
  // 인덕션 하나는 카드로, 하나는 말로 고른다 → 같은 상태
  await page.click(`.kit-cand[data-sku="${X}"]`);
  await page.waitForSelector(`.kit-cand[data-sku="${X}"][aria-pressed="true"]`);
  await page.fill("#botIn", `인덕션은 ${Y}도 볼래`);
  await page.press("#botIn", "Enter");
  await page.waitForSelector(`.kit-cand[data-sku="${Y}"][aria-pressed="true"]`, { timeout: 15000 });
  const picks = (await api(`/api/projects/${pid}/kitchen`, null, "GET")).picks;
  check("카드로 고른 것과 말로 고른 것이 같은 상태", JSON.stringify(picks.refrigerator) === JSON.stringify([A, B]) && picks.cooktop.includes(X) && picks.cooktop.includes(Y));
  const label = await page.textContent("[data-cases]");
  check("비교안 4개 만들기 버튼", /4개/.test(label), label);
  await shot("k3-cands");
  await page.click("[data-cases]");
  await page.waitForSelector(".kit-case", { timeout: 120000 });
  await shot("k4-compare");
  const k = await api(`/api/projects/${pid}/kitchen`, null, "GET");
  check("A·B × X·Y = 서로 다른 비교안 4개", k.cases.length === 4 && new Set(k.cases.map((c) => c.case_id)).size === 4);
  check("놓을 수 없거나 확인이 필요한 안은 추천 칸에 없다", k.compare.top.every((id) => k.cases.find((c) => c.case_id === id).check.tier === "ok"));
  check("가격은 카탈로그 값, 할인 자료가 없으면 '확인 필요'", k.cases.every((c) => c.price.rows.length && c.price.discount_note));
  const shownTop = await page.$$eval(".msg.kit > .kit-case", (a) => a.length);
  check("화면에는 위 1~2개만, 나머지는 '다른 비교안'에", shownTop >= 1 && shownTop <= 2 && (await page.$$eval(".kit-more .kit-case", (a) => a.length)) === 4 - shownTop);

  // 새로 고침 → 하우니 주방을 다시 열면 비교안 그대로
  await page.reload();
  await page.waitForSelector("#libTabs", { state: "attached", timeout: 60000 });
  await page.click("#botBtn");
  await page.click('[data-act="kitchen"]');
  await page.waitForSelector(".kit-case", { timeout: 30000 });
  await page.click(".kit-more > summary");
  const ids = await page.$$eval(".kit-case", (a) => a.map((x) => x.dataset.case));
  check("새로 고쳐도 비교안 4개를 다시 열 수 있다", new Set(ids).size === 4);

  // 미리 보기 → 저장 안 됨 → 이 안 적용
  const before = (await api(`/api/projects/${pid}`, null, "GET")).scene_state.placements.length;
  const first = await page.$eval(".msg.kit > .kit-case", (a) => a.dataset.case);
  await page.click(`.msg.kit > .kit-case [data-pv="${first}"]`);
  await page.waitForSelector("#kitBar:not([hidden])", { timeout: 60000 });
  await page.waitForTimeout(2500);
  await shot("k5-preview");
  const shown = await page.evaluate(() => window.__lgbScene().length);
  const saved = (await api(`/api/projects/${pid}`, null, "GET")).scene_state.placements.length;
  check("미리 보기는 3D에만 (저장 안 됨)", shown > before && saved === before, `화면 ${shown} · 저장 ${saved}`);
  const canApply = await page.$("#kitBar [data-apply]");
  if (canApply) {
    await page.click("#kitBar [data-apply]");
    await page.waitForSelector("#kitBar", { state: "hidden", timeout: 60000 });
    await page.waitForTimeout(2000);
    const after = (await api(`/api/projects/${pid}`, null, "GET")).scene_state;
    const kc = k.cases.find((c) => c.case_id === first);
    check("이 안 적용 → 장·가전 저장", kc.items.every((i) => after.placements.some((x) => x.sku === i.sku)) && after.placements.some((x) => x.cab));
    // 적용 뒤에는 장 하나를 그냥 옮길 수 있다 (하나씩 고치기)
    const cab = after.placements.find((x) => x.cab && x.cab.kind === "base");
    const moved = await api(`/api/projects/${pid}/placements/${cab.placement_id}`, { center_xz: [cab.center_xz[0], cab.center_xz[1] + 0.3], snap: false, slot: false }, "PATCH");
    check("적용한 장을 하나씩 옮길 수 있다", !!moved.scene_state, moved.detail || "");
    await shot("k6-applied");
  } else {
    check("이 안 적용 버튼 (놓을 수 있는 안)", false, "첫 비교안이 놓을 수 없는 안");
  }
  check("화면 오류 없음", !errors.length, errors.join(" | "));
  await browser.close();
  console.log(failed ? `${failed} FAILED` : "ALL PASS");
  process.exit(failed ? 1 : 0);
})();
