// 가전 기준 맞춤장 화면 점검 (docs/specs/appliance-bay.md 완료 조건):
// 1. 놓은 G646GBB341 상세 → '맞춤장 만들기': 냉장고는 하나, 장 안쪽 919, 문 앞면이 장 앞면에, 검토 카드(배치 검토용)
// 2. 오른쪽에 팬트리 → 앞면 120 mm 차이 → '앞면 맞추기 미리 보기' → 앞면은 맞지만 팬트리 손잡이가 문 열림을 막는다고 알린다
// 3. 취소하면 원래 배치 그대로. 다시 열어 확정하고 새로고침해도 장·연결·치수가 남는다
//   uv run lgb-api            (다른 창)
//   node tests/e2e/appliance_bay.js [http://localhost:8000] [스크린샷 폴더]
const { chromium } = require("playwright");
const path = require("path");

const BASE = process.argv[2] || "http://localhost:8000";
const SHOTS = process.argv[3] || "";
const ROOT = path.resolve(__dirname, "../..");
const FRIDGE = "G646GBB341";
let failed = 0;
const check = (name, ok, info = "") => {
  if (!ok) failed += 1;
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${info ? "  · " + info : ""}`);
};

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: SHOTS ? 2 : 1 });
  await ctx.addInitScript(() => { try { localStorage.setItem("lgb.tour.v1", "1"); } catch { /* 안내만 건너뛴다 */ } });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e.stack || e).split("\n").slice(0, 3).join(" ")));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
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
  let ver = "";
  const mark = async () => { ver = await page.evaluate(() => document.getElementById("runEd")?.dataset.ver || ""); };
  const fresh = () => page.waitForFunction((v) => { const e = document.getElementById("runEd"); return e && e.dataset.ver && e.dataset.ver !== v && document.getElementById("elSvg"); }, ver, { timeout: 45000 }).catch(() => {});
  const scene = () => page.evaluate(() => window.__lgbScene?.() || []);
  const selectFridgeModule = async () => {
    await page.evaluate(() => { const g = [...document.querySelectorAll(".el-mod")].find((x) => /냉장고/.test(x.getAttribute("aria-label"))); g?.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true })); });
    await page.waitForSelector(".re-props .bay-card", { timeout: 15000 }).catch(() => {});
  };
  const openFromCard = async () => {
    await page.$eval('#libTabs [data-tab="lg"]', (b) => b.click()); await wait(400);
    await page.evaluate((sku) => (document.querySelector(`[data-sku="${sku}"]`) || document.querySelector(`[data-sugg="${sku}"]`))?.click(), FRIDGE);
    await page.waitForSelector("#pdCab", { timeout: 15000 }).catch(() => {});
    await mark();
    await page.$eval("#pdCab", (b) => b.click()).catch(() => {});
    await page.waitForSelector("#elSvg", { timeout: 60000 }).catch(() => {});
    await fresh(); await wait(1200);
  };

  await page.goto(BASE + "/#/");
  await page.setInputFiles("#file", path.join(ROOT, "data/samples/ugscan_2026-11-18.usdz"));
  await page.click("#go");
  await page.waitForFunction(() => location.hash.startsWith("#/c/"), null, { timeout: 60000 });
  const pid = page.url().split("#/c/")[1].split("?")[0];
  await api(`/api/projects/${pid}/objects/hidden`, { hidden: true }, "PUT");
  const fr = (await api(`/api/projects/${pid}/auto-place`, { sku: FRIDGE })).placement;
  await loaded();

  // ---- 1. 감싸기 ----
  await openFromCard();
  let pls = await scene();
  const cab = pls.find((x) => x.cab?.kind === "fridge");
  check("미리보기: 냉장고는 하나, 원래 냉장고가 장 안", pls.filter((x) => x.sku === FRIDGE).length === 1 && pls.find((x) => x.placement_id === fr.placement_id)?.in_cab === cab?.placement_id);
  const rv = cab?.cab_check?.review;
  check("장 안쪽은 공식 조건 919 × 1869 × 720 (외형 + 8 아님)", rv && rv.geometry.inner_mm.w === 919 && rv.geometry.inner_mm.h === 1869 && rv.geometry.inner_mm.d === 720, JSON.stringify(rv?.geometry.inner_mm));
  check("닫힌 문 앞면이 장 앞면에", rv?.geometry.front_off_mm === 0);
  await selectFridgeModule();
  const card = await page.$eval(".re-props .bay-card", (e) => e.textContent).catch(() => "");
  check("검토 카드: 모델·배치 검토용·다음 행동", card.includes("배치 검토용") && card.includes("FM-KIT1") && /조건부|적합|불가/.test(card), card.slice(0, 90));
  check("정면·평면 그림", (await page.$$(".re-props .bc-svg")).length === 2);
  await shot("bay_preview.png");
  if (SHOTS) await (await page.$(".re-props .bay-card"))?.screenshot({ path: path.join(SHOTS, "bay_card.png") });

  // ---- 2. 팬트리 → 앞면 맞추기 → 손잡이 걸림 ----
  await mark();
  await page.$eval('[data-add="tall_pantry"]', (b) => b.click());
  await fresh(); await wait(800);
  await selectFridgeModule();
  pls = await scene();
  let items = Object.fromEntries((pls.find((x) => x.cab?.kind === "fridge")?.cab_check?.review.groups || []).flatMap((g) => g.items).map((i) => [i.code, i]));
  check("팬트리가 120 mm 뒤에 있다고 알린다", items.front_r?.have_mm === -120 && items.front_r?.verdict === "conditional", JSON.stringify(items.front_r?.have_mm));
  check("'앞면 맞추기 미리 보기' 단추", !!(await page.$("#bayAlign")));
  await mark();
  await page.$eval("#bayAlign", (b) => b.click()).catch(() => {});
  await fresh(); await wait(800);
  await selectFridgeModule();
  pls = await scene();
  items = Object.fromEntries((pls.find((x) => x.cab?.kind === "fridge")?.cab_check?.review.groups || []).flatMap((g) => g.items).map((i) => [i.code, i]));
  check("앞면을 맞추면 한 줄", items.front_r?.verdict === "fit");
  check("그 대신 팬트리 손잡이가 오른쪽 문 열림을 막는다 (들어가도 문이 막힘)", items.door_r?.verdict === "no_fit" && /손잡이/.test(items.door_r?.note || ""), items.door_r?.note);
  await shot("bay_align_front.png");
  if (SHOTS) await (await page.$(".re-props .bay-card"))?.screenshot({ path: path.join(SHOTS, "bay_card_align.png") });

  // ---- 3. 취소 → 그대로 / 확정 → 새로고침 ----
  await page.$eval("#reCancel", (b) => b.click()); await wait(1500);
  const after = (await scene()).find((x) => x.placement_id === fr.placement_id);
  check("취소: 원래 냉장고 자리 그대로, 장 없음", !after?.in_cab && after?.center_xz[0] === fr.center_xz[0] && !(await scene()).some((x) => x.cab));
  await openFromCard();
  await page.$eval("#reOk", (b) => b.click());
  await page.waitForSelector("#runEd[hidden]", { state: "attached", timeout: 60000 }).catch(() => {});
  await wait(2000);
  await loaded();
  const st = (await project(pid)).scene_state;
  const c2 = st.placements.find((x) => x.cab?.kind === "fridge"), a2 = st.placements.find((x) => x.placement_id === fr.placement_id);
  check("확정 후 새로고침: 장 955 × 2269 × 720, 원래 냉장고 연결", c2?.cab.outer_mm.w === 955 && c2?.cab.outer_mm.h === 2269 && a2?.in_cab === c2?.placement_id && a2?.cab_made === false);
  await page.waitForFunction(() => window.__lgbScene?.().some((x) => x.cab?.kind === "fridge"), null, { timeout: 60000 }).catch(() => {});
  await page.evaluate((id) => window.__lgbSelect?.(id), c2?.placement_id); await wait(1500);
  const insp = await page.$eval("#insp", (e) => e.innerHTML.slice(0, 300)).catch((e) => String(e));
  check("장을 고르면 패널에도 같은 검토 카드", !!(await page.$(".cab-panel .bay-card")), insp);
  await shot("bay_saved_panel.png");
  check("화면 오류 없음", errors.length === 0, errors.slice(0, 3).join(" | "));
  await browser.close();
  console.log(failed ? `\n${failed}개 실패` : "\n모두 통과");
  process.exit(failed ? 1 : 0);
})();
